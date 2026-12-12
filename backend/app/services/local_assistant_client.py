"""Structured responses from the local llama.cpp server."""

import asyncio
import logging
import re
import time
from urllib.parse import urlparse
from uuid import UUID

import httpx


logger = logging.getLogger(__name__)
COMPLETIONS_URL = "http://127.0.0.1:9931/v1/chat/completions"
MODEL = "qwen3-4b"
TIMEOUT_SECONDS = 15
VISION_TIMEOUT_SECONDS = 35
OFFLINE_COOLDOWN_SECONDS = 120.0
TCP_PROBE_TIMEOUT_SECONDS = 0.18
CONTACT_REDACTION = "[đã ẩn thông tin liên hệ]"
CONTACT_DETAILS = re.compile(
    r"[\w.+%-]+@[\w.-]+\.[a-z]{2,}|(?<!\w)(?:\+84|0)(?:[ .-]?\d){9}(?!\w)",
    re.IGNORECASE,
)


class LocalAssistantError(RuntimeError):
    pass


class LocalAssistantClient:
    def __init__(self, client: httpx.AsyncClient, *, vision_port: int = 9932,
                 vision_model: str = "greencity-vision", vision_timeout: int = VISION_TIMEOUT_SECONDS) -> None:
        self.client = client
        self.vision_url = f"http://127.0.0.1:{vision_port}/v1/chat/completions"
        self.vision_model = vision_model
        self.vision_timeout = vision_timeout
        self._offline_until: dict[str, float] = {}
        self._verified_until: dict[str, float] = {}
        self._warm_probe_done: bool = False

    def is_known_offline_for_text(self) -> bool:
        return (
            "generate_content" not in self.__dict__
            and time.monotonic() < self._offline_until.get(COMPLETIONS_URL, 0.0)
        )

    async def warm_probe(self) -> None:
        """Non-blocking parallel startup probe so the first user query never waits on loopback SYN timeout."""
        async def _probe_one(url: str) -> None:
            if time.monotonic() < self._offline_until.get(url, 0.0):
                return
            try:
                await self._ensure_loopback_reachable(url, "startup-warmup")
            except (LocalAssistantError, asyncio.CancelledError, Exception):
                pass

        try:
            await asyncio.gather(_probe_one(COMPLETIONS_URL), _probe_one(self.vision_url))
        finally:
            self._warm_probe_done = True

    async def _ensure_loopback_reachable(self, url: str, correlation_id: str | UUID | None) -> None:
        transport = getattr(self.client, "_transport", None)
        if not isinstance(transport, httpx.AsyncHTTPTransport):
            return
        now = time.monotonic()
        if now < self._verified_until.get(url, 0.0):
            return
        parsed = urlparse(url)
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or 9931
        try:
            _, writer = await asyncio.wait_for(
                asyncio.open_connection(host, port), timeout=TCP_PROBE_TIMEOUT_SECONDS
            )
            writer.close()
            try:
                await writer.wait_closed()
            except Exception:
                pass
            self._verified_until[url] = time.monotonic() + 30.0
        except (OSError, TimeoutError) as error:
            self._offline_until[url] = time.monotonic() + OFFLINE_COOLDOWN_SECONDS
            logger.warning("local_assistant_failed correlation_id=%s error=%s", correlation_id, type(error).__name__)
            raise LocalAssistantError("Local assistant is unavailable") from None

    async def generate_content(
        self, prompt: str, *, system_instruction: str, response_schema: dict,
        correlation_id: str | UUID | None, schema_name: str = "triage_suggestion",
        images: tuple[str, ...] = (), translation_retry: bool = False,
    ) -> str:
        user_content = prompt
        if images:
            user_content = [{"type": "text", "text": prompt}, *(
                {"type": "image_url", "image_url": {"url": image}} for image in images
            )]
        url = self.vision_url if images else COMPLETIONS_URL
        if time.monotonic() < self._offline_until.get(url, 0.0):
            raise LocalAssistantError("Local assistant is unavailable")
        await self._ensure_loopback_reachable(url, correlation_id)
        timeout = self.vision_timeout if images else TIMEOUT_SECONDS
        translation = not images and schema_name == "greencity_translation"
        token_budget = (
            min(2560, max(1536 if translation_retry else 768, len(prompt) + 256))
            if translation
            else (1024 if images else 768)
        )
        payload = {
            "model": self.vision_model if images else MODEL,
            "messages": [
                {"role": "system", "content": system_instruction},
                {"role": "user", "content": user_content},
            ],
            "temperature": 0,
            "max_tokens": token_budget,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": schema_name, "strict": True, "schema": response_schema},
            },
        }
        if translation:
            payload["chat_template_kwargs"] = {"enable_thinking": translation_retry}
        try:
            request_timeout = httpx.Timeout(timeout, connect=min(0.25, float(timeout)))
            async with asyncio.timeout(timeout):
                response = await self.client.post(
                    url, json=payload, timeout=request_timeout, follow_redirects=False,
                )
            self._offline_until.pop(url, None)
            response.raise_for_status()
            choice = response.json()["choices"][0]
            content = choice["message"]["content"]
            if choice.get("finish_reason") != "stop" or not isinstance(content, str) or not content.strip():
                raise ValueError("Incomplete local assistant response")
        except (httpx.ConnectError, httpx.ConnectTimeout) as error:
            self._offline_until[url] = time.monotonic() + OFFLINE_COOLDOWN_SECONDS
            logger.warning("local_assistant_failed correlation_id=%s error=%s", correlation_id, type(error).__name__)
            raise LocalAssistantError("Local assistant is unavailable") from None
        except (httpx.HTTPError, TimeoutError, ValueError, KeyError, IndexError, TypeError) as error:
            logger.warning("local_assistant_failed correlation_id=%s error=%s", correlation_id, type(error).__name__)
            raise LocalAssistantError("Local assistant is unavailable") from None
        return content
