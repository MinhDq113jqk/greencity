from __future__ import annotations

import asyncio
import logging
import time
from typing import Literal
from uuid import UUID

import httpx

from app.ai.clients.gemini_client import (
    DEFAULT_MODEL as DEFAULT_GEMINI_MODEL,
    FALLBACK_MODEL as FALLBACK_GEMINI_MODEL,
    GeminiAPIError,
    GeminiClient,
    GeminiClientError,
    GeminiConfigurationError,
    GeminiTimeoutError,
    GeminiTransportError,
    has_configured_api_key,
)
from app.ai.clients.llm_client import (
    MODEL as DEFAULT_LOCAL_MODEL,
    VISION_TIMEOUT_SECONDS,
    LocalAssistantClient,
    LocalAssistantError,
)

logger = logging.getLogger("greencity")

ProviderMode = Literal[
    "hybrid_local_first",
    "hybrid_cloud_first",
    "gemini_only",
    "local_only",
]

CLOUD_RETRYABLE_STATUS_CODES = frozenset({404, 408, 429, 500, 502, 503, 504})
CLOUD_COOLDOWN_SECONDS = 8.0
CLOUD_CONFIG_COOLDOWN_SECONDS = 60.0


class HybridAssistantClient(LocalAssistantClient):
    def __init__(
        self,
        client: httpx.AsyncClient,
        *,
        text_port: int = 9931,
        text_model: str = DEFAULT_LOCAL_MODEL,
        vision_port: int = 9932,
        vision_model: str = "greencity-vision",
        vision_timeout: int = VISION_TIMEOUT_SECONDS,
        provider_mode: ProviderMode = "hybrid_local_first",
        gemini_client: GeminiClient | None = None,
        fallback_gemini_model: str = FALLBACK_GEMINI_MODEL,
    ) -> None:
        super().__init__(
            client,
            text_port=text_port,
            text_model=text_model,
            vision_port=vision_port,
            vision_model=vision_model,
            vision_timeout=vision_timeout,
        )
        self.provider_mode: ProviderMode = provider_mode
        self.gemini_client = gemini_client
        primary_cloud = gemini_client.model if gemini_client is not None else DEFAULT_GEMINI_MODEL
        candidates = [primary_cloud]
        if fallback_gemini_model and fallback_gemini_model.strip() and fallback_gemini_model.strip() != primary_cloud:
            candidates.append(fallback_gemini_model.strip())
        self.cloud_models: tuple[str, ...] = tuple(candidates)
        self._cloud_offline_until: float = 0.0
        self._last_active_provider: str | None = None
        self._last_cloud_model: str | None = None
        self._local_calls: int = 0
        self._cloud_calls: int = 0
        self._cloud_failovers: int = 0

    @property
    def cloud_configured(self) -> bool:
        if self.gemini_client is None or self.provider_mode == "local_only":
            return False
        return has_configured_api_key(self.gemini_client.api_key)

    @property
    def cloud_available(self) -> bool:
        if "generate_content" in self.__dict__:
            return False
        return self.cloud_configured and time.monotonic() >= self._cloud_offline_until

    def is_known_offline_for_text(self) -> bool:
        if "generate_content" in self.__dict__:
            return False
        local_offline = super().is_known_offline_for_text()
        if self.provider_mode == "local_only":
            return local_offline
        if self.provider_mode == "gemini_only":
            return not self.cloud_available
        return local_offline and not self.cloud_available

    async def warm_probe(self) -> None:
        if self.provider_mode == "gemini_only":
            self._warm_probe_done = True
            return
        await super().warm_probe()

    def runtime_status(self) -> dict[str, object]:
        base = super().runtime_status()
        local_text_online = bool(base.get("text_online"))
        local_vision_online = bool(base.get("vision_online"))
        cloud_conf = self.cloud_configured
        cloud_ready = cloud_conf and time.monotonic() >= self._cloud_offline_until

        if self.provider_mode == "local_only":
            effective_text = local_text_online
            effective_vision = local_vision_online
        elif self.provider_mode == "gemini_only":
            effective_text = cloud_ready
            effective_vision = cloud_ready
        else:
            effective_text = local_text_online or cloud_ready
            effective_vision = local_vision_online or cloud_ready

        if self._last_active_provider:
            active_engine = self._last_active_provider
        elif self.provider_mode in ("gemini_only", "hybrid_cloud_first") and cloud_ready:
            active_engine = "CLOUD_GEMINI"
        elif local_text_online:
            active_engine = "LOCAL_QWEN"
        elif cloud_ready:
            active_engine = "CLOUD_GEMINI"
        else:
            active_engine = "DETERMINISTIC_RULES"

        return {
            **base,
            "provider_mode": self.provider_mode,
            "active_engine": active_engine,
            "local_text_online": local_text_online,
            "local_vision_online": local_vision_online,
            "text_online": effective_text,
            "vision_online": effective_vision,
            "cloud_gemini": {
                "configured": cloud_conf,
                "online": cloud_ready,
                "primary_model": self.cloud_models[0] if self.cloud_models else DEFAULT_GEMINI_MODEL,
                "fallback_model": self.cloud_models[1] if len(self.cloud_models) > 1 else None,
                "last_used_model": self._last_cloud_model,
                "cloud_calls": self._cloud_calls,
                "local_calls": self._local_calls,
                "failovers_to_cloud": self._cloud_failovers,
            },
        }

    def _cloud_max_tokens(self, prompt: str, *, schema_name: str, images: tuple[str, ...], translation_retry: bool) -> int:
        if not images and schema_name == "greencity_translation":
            return min(3072, max(1536 if translation_retry else 1024, len(prompt) + 384))
        if images:
            return 2560
        return 1536

    async def _generate_via_gemini(
        self,
        prompt: str,
        *,
        system_instruction: str,
        response_schema: dict,
        correlation_id: str | UUID | None,
        schema_name: str,
        images: tuple[str, ...],
        translation_retry: bool,
    ) -> str:
        if self.gemini_client is None or not self.cloud_available:
            raise LocalAssistantError("Cloud Gemini assistant is unavailable")

        max_tokens = self._cloud_max_tokens(
            prompt,
            schema_name=schema_name,
            images=images,
            translation_retry=translation_retry,
        )
        attempt_models: tuple[str, ...] = (
            (*self.cloud_models, self.cloud_models[0])
            if len(self.cloud_models) >= 2
            else self.cloud_models
        )
        last_error: Exception | None = None
        for idx, candidate_model in enumerate(attempt_models):
            thinking_level = "MINIMAL" if "3.5" in candidate_model and not translation_retry else None
            try:
                content = await self.gemini_client.generate_content(
                    prompt,
                    system_instruction=system_instruction,
                    correlation_id=correlation_id,
                    model=candidate_model,
                    response_schema=response_schema,
                    images=images,
                    max_output_tokens=max_tokens,
                    thinking_level=thinking_level,
                )
                self._cloud_offline_until = 0.0
                self._cloud_calls += 1
                self._last_active_provider = "CLOUD_GEMINI"
                self._last_cloud_model = candidate_model
                return content
            except GeminiConfigurationError as exc:
                self._cloud_offline_until = time.monotonic() + CLOUD_CONFIG_COOLDOWN_SECONDS
                last_error = exc
                break
            except GeminiAPIError as exc:
                last_error = exc
                if exc.status_code in CLOUD_RETRYABLE_STATUS_CODES and idx + 1 < len(attempt_models):
                    await asyncio.sleep(0.25 if idx == 0 else 0.5)
                    continue
                if exc.status_code in {401, 403}:
                    self._cloud_offline_until = time.monotonic() + CLOUD_CONFIG_COOLDOWN_SECONDS
                break
            except (GeminiTimeoutError, GeminiTransportError) as exc:
                last_error = exc
                if idx + 1 < len(attempt_models):
                    await asyncio.sleep(0.2 if idx == 0 else 0.45)
                    continue
                if isinstance(exc, GeminiTransportError):
                    self._cloud_offline_until = time.monotonic() + CLOUD_COOLDOWN_SECONDS
                break
            except GeminiClientError as exc:
                last_error = exc
                break

        logger.warning(
            "hybrid_gemini_failed correlation_id=%s error=%s",
            correlation_id,
            type(last_error).__name__ if last_error is not None else "Unknown",
        )
        raise LocalAssistantError("Cloud Gemini assistant is unavailable") from None

    async def generate_content(
        self,
        prompt: str,
        *,
        system_instruction: str,
        response_schema: dict,
        correlation_id: str | UUID | None,
        schema_name: str = "triage_suggestion",
        images: tuple[str, ...] = (),
        translation_retry: bool = False,
    ) -> str:
        if self.provider_mode == "local_only":
            result = await super().generate_content(
                prompt,
                system_instruction=system_instruction,
                response_schema=response_schema,
                correlation_id=correlation_id,
                schema_name=schema_name,
                images=images,
                translation_retry=translation_retry,
            )
            self._local_calls += 1
            self._last_active_provider = "LOCAL_QWEN"
            return result

        if self.provider_mode == "gemini_only":
            return await self._generate_via_gemini(
                prompt,
                system_instruction=system_instruction,
                response_schema=response_schema,
                correlation_id=correlation_id,
                schema_name=schema_name,
                images=images,
                translation_retry=translation_retry,
            )

        if self.provider_mode == "hybrid_cloud_first":
            if self.cloud_available:
                try:
                    return await self._generate_via_gemini(
                        prompt,
                        system_instruction=system_instruction,
                        response_schema=response_schema,
                        correlation_id=correlation_id,
                        schema_name=schema_name,
                        images=images,
                        translation_retry=translation_retry,
                    )
                except LocalAssistantError:
                    pass
            result = await super().generate_content(
                prompt,
                system_instruction=system_instruction,
                response_schema=response_schema,
                correlation_id=correlation_id,
                schema_name=schema_name,
                images=images,
                translation_retry=translation_retry,
            )
            self._local_calls += 1
            self._last_active_provider = "LOCAL_QWEN"
            return result

        try:
            result = await super().generate_content(
                prompt,
                system_instruction=system_instruction,
                response_schema=response_schema,
                correlation_id=correlation_id,
                schema_name=schema_name,
                images=images,
                translation_retry=translation_retry,
            )
            self._local_calls += 1
            self._last_active_provider = "LOCAL_QWEN"
            return result
        except LocalAssistantError:
            if not self.cloud_available:
                raise
            self._cloud_failovers += 1
            return await self._generate_via_gemini(
                prompt,
                system_instruction=system_instruction,
                response_schema=response_schema,
                correlation_id=correlation_id,
                schema_name=schema_name,
                images=images,
                translation_retry=translation_retry,
            )
