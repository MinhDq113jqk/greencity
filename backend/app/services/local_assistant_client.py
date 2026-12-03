"""Structured responses from the local llama.cpp server."""

import asyncio
import logging
from uuid import UUID

import httpx


logger = logging.getLogger(__name__)
COMPLETIONS_URL = "http://127.0.0.1:9931/v1/chat/completions"
MODEL = "qwen3-4b"
TIMEOUT_SECONDS = 15
VISION_TIMEOUT_SECONDS = 35


class LocalAssistantError(RuntimeError):
    pass


class LocalAssistantClient:
    def __init__(self, client: httpx.AsyncClient, *, vision_port: int = 9932,
                 vision_model: str = "greencity-vision", vision_timeout: int = VISION_TIMEOUT_SECONDS) -> None:
        self.client = client
        self.vision_url = f"http://127.0.0.1:{vision_port}/v1/chat/completions"
        self.vision_model = vision_model
        self.vision_timeout = vision_timeout

    async def generate_content(
        self, prompt: str, *, system_instruction: str, response_schema: dict,
        correlation_id: str | UUID | None, schema_name: str = "triage_suggestion",
        images: tuple[str, ...] = (),
    ) -> str:
        user_content = prompt
        if images:
            user_content = [{"type": "text", "text": prompt}, *(
                {"type": "image_url", "image_url": {"url": image}} for image in images
            )]
        url = self.vision_url if images else COMPLETIONS_URL
        timeout = self.vision_timeout if images else TIMEOUT_SECONDS
        payload = {
            "model": self.vision_model if images else MODEL,
            "messages": [
                {"role": "system", "content": system_instruction},
                {"role": "user", "content": user_content},
            ],
            "temperature": 0,
            "max_tokens": 1024 if images else 768,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": schema_name, "strict": True, "schema": response_schema},
            },
        }
        try:
            async with asyncio.timeout(timeout):
                response = await self.client.post(url, json=payload, timeout=timeout, follow_redirects=False)
            response.raise_for_status()
            choice = response.json()["choices"][0]
            content = choice["message"]["content"]
            if choice.get("finish_reason") != "stop" or not isinstance(content, str) or not content.strip():
                raise ValueError("Incomplete local assistant response")
        except (httpx.HTTPError, TimeoutError, ValueError, KeyError, IndexError, TypeError) as error:
            logger.warning("local_assistant_failed correlation_id=%s error=%s", correlation_id, type(error).__name__)
            raise LocalAssistantError("Local assistant is unavailable") from None
        return content
