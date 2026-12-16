from __future__ import annotations

import logging
from pathlib import Path
from typing import Any
from urllib.parse import quote
from uuid import UUID, uuid4

import httpx
from anyio import to_thread
from dotenv import dotenv_values

logger = logging.getLogger("greencity")

BACKEND_ROOT = Path(__file__).resolve().parents[3]
ENV_FILE = BACKEND_ROOT / ".env"
LOCAL_ENV_FILE = BACKEND_ROOT / ".local" / "application.env"
GEMINI_API_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
DEFAULT_MODEL = "gemini-3.1-flash-lite"
FALLBACK_MODEL = "gemini-3.5-flash-lite"
DEFAULT_TIMEOUT = httpx.Timeout(14.0, connect=4.0, pool=4.0)
PLACEHOLDER_PREFIXES = ("your_", "replace_", "change_me", "greencity-default-")


class GeminiClientError(RuntimeError):
    code = "ERR-GEMINI"

    def __init__(
        self,
        message: str,
        *,
        correlation_id: str,
        status_code: int | None = None,
    ) -> None:
        super().__init__(message)
        self.correlation_id = correlation_id
        self.status_code = status_code


class GeminiRequestError(GeminiClientError):
    code = "ERR-GEMINI-REQUEST"


class GeminiConfigurationError(GeminiClientError):
    code = "ERR-GEMINI-CONFIG"


class GeminiTimeoutError(GeminiClientError):
    code = "ERR-GEMINI-TIMEOUT"


class GeminiTransportError(GeminiClientError):
    code = "ERR-GEMINI-TRANSPORT"


class GeminiAPIError(GeminiClientError):
    code = "ERR-GEMINI-API"


class GeminiResponseError(GeminiClientError):
    code = "ERR-GEMINI-RESPONSE"


def _normalize_correlation_id(value: str | UUID | None) -> str:
    try:
        return str(UUID(str(value)))
    except (AttributeError, TypeError, ValueError):
        return str(uuid4())


def _is_usable_key(raw_key: str | None) -> bool:
    if not isinstance(raw_key, str):
        return False
    cleaned = raw_key.strip()
    if not cleaned:
        return False
    return not cleaned.lower().startswith(PLACEHOLDER_PREFIXES)


def has_configured_api_key(explicit_api_key: str | None = None) -> bool:
    if _is_usable_key(explicit_api_key):
        return True
    for candidate in (ENV_FILE, LOCAL_ENV_FILE):
        try:
            if candidate.exists():
                values = dotenv_values(candidate, interpolate=False)
                raw = values.get("GEMINI_API_KEY")
                if _is_usable_key(raw):
                    return True
        except OSError:
            continue
    return False


def _load_api_key(correlation_id: str, explicit_api_key: str | None = None) -> str:
    if _is_usable_key(explicit_api_key):
        return explicit_api_key.strip()
    try:
        values = dotenv_values(ENV_FILE, interpolate=False)
    except OSError as exc:
        raise GeminiConfigurationError(
            "GEMINI_API_KEY could not be read from backend/.env.",
            correlation_id=correlation_id,
        ) from exc

    raw_key = values.get("GEMINI_API_KEY")
    api_key = raw_key.strip() if isinstance(raw_key, str) else ""
    if not _is_usable_key(api_key):
        raise GeminiConfigurationError(
            "GEMINI_API_KEY is missing from backend/.env.",
            correlation_id=correlation_id,
        )
    return api_key


def _parse_image_part(image_value: str) -> dict[str, Any] | None:
    if not isinstance(image_value, str):
        return None
    stripped = image_value.strip()
    if not stripped:
        return None
    mime_type = "image/jpeg"
    b64_data = stripped
    if stripped.startswith("data:"):
        header, sep, payload = stripped.partition(",")
        if not sep or not payload.strip():
            return None
        meta = header[5:].split(";")[0].strip()
        if meta:
            mime_type = meta
        b64_data = payload.strip()
    return {"inlineData": {"mimeType": mime_type, "data": b64_data}}


def _response_text(payload: Any, correlation_id: str) -> str:
    if not isinstance(payload, dict):
        raise GeminiResponseError(
            "Gemini returned an invalid response.",
            correlation_id=correlation_id,
        )

    candidates = payload.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        raise GeminiResponseError(
            "Gemini returned no candidate content.",
            correlation_id=correlation_id,
        )

    candidate = candidates[0]
    content = candidate.get("content") if isinstance(candidate, dict) else None
    parts = content.get("parts") if isinstance(content, dict) else None
    text = "".join(
        part.get("text", "")
        for part in (parts if isinstance(parts, list) else [])
        if isinstance(part, dict) and not part.get("thought") and isinstance(part.get("text", ""), str)
    )
    if not text.strip():
        raise GeminiResponseError(
            "Gemini returned no text content.",
            correlation_id=correlation_id,
        )
    return text


class GeminiClient:
    def __init__(
        self,
        client: httpx.AsyncClient,
        *,
        model: str = DEFAULT_MODEL,
        timeout: httpx.Timeout | float = DEFAULT_TIMEOUT,
        api_key: str | None = None,
    ) -> None:
        if not model.strip():
            raise ValueError("model must not be empty")
        self.client = client
        self.model = model.strip()
        self.timeout = timeout
        self.api_key = api_key.strip() if _is_usable_key(api_key) else None

    async def generate_content(
        self,
        prompt: str,
        *,
        system_instruction: str | None = None,
        correlation_id: str | UUID | None = None,
        model: str | None = None,
        response_schema: dict[str, Any] | None = None,
        images: tuple[str, ...] = (),
        max_output_tokens: int | None = None,
        thinking_level: str | None = None,
    ) -> str:
        request_correlation_id = _normalize_correlation_id(correlation_id)
        if not isinstance(prompt, str) or not prompt.strip():
            raise GeminiRequestError(
                "prompt must be a non-empty string.",
                correlation_id=request_correlation_id,
            )

        api_key = await to_thread.run_sync(_load_api_key, request_correlation_id, self.api_key)
        target_model = (model or self.model).strip()
        url = (
            f"{GEMINI_API_BASE_URL}/models/"
            f"{quote(target_model, safe='')}:generateContent"
        )
        headers = {
            "Content-Type": "application/json",
            "X-Correlation-ID": request_correlation_id,
            "x-goog-api-key": api_key,
        }
        parts: list[dict[str, Any]] = [{"text": prompt}]
        for image_item in images:
            parsed_part = _parse_image_part(image_item)
            if parsed_part is not None:
                parts.append(parsed_part)

        payload: dict[str, Any] = {"contents": [{"parts": parts}]}
        if system_instruction is not None:
            payload["contents"][0]["role"] = "user"
            payload["systemInstruction"] = {"parts": [{"text": system_instruction}]}
        if response_schema is not None:
            gen_config: dict[str, Any] = {
                "responseMimeType": "application/json",
                "responseJsonSchema": response_schema,
                "maxOutputTokens": max_output_tokens if max_output_tokens is not None else 768,
            }
            if thinking_level:
                gen_config["thinkingConfig"] = {"thinkingLevel": thinking_level}
            payload["generationConfig"] = gen_config
        elif max_output_tokens is not None or thinking_level:
            gen_config = {}
            if max_output_tokens is not None:
                gen_config["maxOutputTokens"] = max_output_tokens
            if thinking_level:
                gen_config["thinkingConfig"] = {"thinkingLevel": thinking_level}
            payload["generationConfig"] = gen_config

        try:
            response = await self.client.post(
                url,
                headers=headers,
                json=payload,
                timeout=self.timeout,
            )
        except httpx.TimeoutException:
            logger.warning("gemini_timeout correlation_id=%s", request_correlation_id)
            raise GeminiTimeoutError(
                "Gemini request timed out.",
                correlation_id=request_correlation_id,
            ) from None
        except httpx.RequestError:
            logger.warning("gemini_transport_error correlation_id=%s", request_correlation_id)
            raise GeminiTransportError(
                "Gemini request could not be completed.",
                correlation_id=request_correlation_id,
            ) from None

        if not 200 <= response.status_code < 300:
            logger.warning(
                "gemini_api_error status_code=%s correlation_id=%s",
                response.status_code,
                request_correlation_id,
            )
            raise GeminiAPIError(
                "Gemini returned an error response.",
                correlation_id=request_correlation_id,
                status_code=response.status_code,
            )

        try:
            response_payload = response.json()
        except ValueError as exc:
            logger.warning("gemini_invalid_json correlation_id=%s", request_correlation_id)
            raise GeminiResponseError(
                "Gemini returned invalid JSON.",
                correlation_id=request_correlation_id,
            ) from exc

        try:
            return _response_text(response_payload, request_correlation_id)
        except GeminiResponseError:
            logger.warning("gemini_invalid_payload correlation_id=%s", request_correlation_id)
            raise


__all__ = [
    "DEFAULT_MODEL",
    "FALLBACK_MODEL",
    "GeminiAPIError",
    "GeminiClient",
    "GeminiClientError",
    "GeminiConfigurationError",
    "GeminiRequestError",
    "GeminiResponseError",
    "GeminiTimeoutError",
    "GeminiTransportError",
    "has_configured_api_key",
]
