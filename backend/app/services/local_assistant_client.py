"""Structured responses from the local llama.cpp server."""

import asyncio
import logging
from uuid import UUID

import httpx


logger = logging.getLogger(__name__)
COMPLETIONS_URL = "http://127.0.0.1:9931/v1/chat/completions"
MODEL = "qwen3-4b"
TIMEOUT_SECONDS = 15


class LocalAssistantError(RuntimeError):
    pass


class LocalAssistantClient:
    def __init__(self, client: httpx.AsyncClient) -> None:
        self.client = client

    async def generate_content(
        self, prompt: str, *, system_instruction: str, response_schema: dict,
        correlation_id: str | UUID | None, schema_name: str = "triage_suggestion",
    ) -> str:
        payload = {
            "model": MODEL,
            "messages": [
                {"role": "system", "content": system_instruction},
                {"role": "user", "content": prompt},
            ],
            "temperature": 0,
            "max_tokens": 768,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": schema_name, "strict": True, "schema": response_schema},
            },
        }
        try:
            async with asyncio.timeout(TIMEOUT_SECONDS):
                response = await self.client.post(COMPLETIONS_URL, json=payload, timeout=TIMEOUT_SECONDS)
            response.raise_for_status()
            choice = response.json()["choices"][0]
            content = choice["message"]["content"]
            if choice.get("finish_reason") != "stop" or not isinstance(content, str) or not content.strip():
                raise ValueError("Incomplete local assistant response")
        except (httpx.HTTPError, TimeoutError, ValueError, KeyError, IndexError, TypeError) as error:
            logger.warning("local_assistant_failed correlation_id=%s error=%s", correlation_id, type(error).__name__)
            raise LocalAssistantError("Local assistant is unavailable") from None
        return content
