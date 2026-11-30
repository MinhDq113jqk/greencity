import json

import httpx
import pytest

from app.services import gemini_client
from app.services.gemini_client import (
    GeminiAPIError,
    GeminiClient,
    GeminiConfigurationError,
    GeminiResponseError,
    GeminiTimeoutError,
)

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


def _file_key(monkeypatch, value="file-key"):
    monkeypatch.setenv("GEMINI_API_KEY", "process-key")
    monkeypatch.setattr(
        gemini_client,
        "dotenv_values",
        lambda path, **kwargs: {"GEMINI_API_KEY": value},
    )


async def test_generate_content_reads_key_from_backend_env_and_sends_correlation(monkeypatch):
    _file_key(monkeypatch)
    seen = {}

    def fake_post(request):
        seen.update(url=str(request.url), headers=request.headers, json=json.loads(request.content),
                    timeout=request.extensions["timeout"])
        return httpx.Response(200, json={
            "candidates": [{"content": {"parts": [{"text": "Xin chào"}]}}],
        })

    correlation_id = "2f7e9b1a-9f47-4c17-9d8c-9b2c4e2c0f11"

    async with httpx.AsyncClient(transport=httpx.MockTransport(fake_post)) as http:
        result = await GeminiClient(http, model="gemini-test", timeout=7.5).generate_content(
            "Viết lời chào ngắn.", system_instruction="Trả lời bằng tiếng Việt.", correlation_id=correlation_id,
        )

    assert result == "Xin chào"
    assert seen["url"].endswith("/models/gemini-test:generateContent")
    assert seen["headers"]["x-goog-api-key"] == "file-key"
    assert seen["headers"]["X-Correlation-ID"] == correlation_id
    assert seen["json"] == {
        "contents": [{"role": "user", "parts": [{"text": "Viết lời chào ngắn."}]}],
        "systemInstruction": {"parts": [{"text": "Trả lời bằng tiếng Việt."}]},
    }
    assert seen["timeout"] == dict.fromkeys(("connect", "read", "write", "pool"), 7.5)


async def test_structured_request_uses_selected_model_and_ignores_thought_parts(monkeypatch):
    _file_key(monkeypatch)
    schema = {"type": "object", "properties": {"summary": {"type": "string"}}, "required": ["summary"]}
    answer = '{"summary":"Nước rò ở hành lang."}'

    def fake_post(request):
        assert request.url.path.endswith("/models/gemini-3.5-flash-lite:generateContent")
        generation_config = json.loads(request.content)["generationConfig"]
        assert generation_config["responseMimeType"] == "application/json"
        assert generation_config["responseJsonSchema"] == schema
        return httpx.Response(200, json={
            "candidates": [{"content": {"parts": [{"thought": True, "text": "thought"}, {"text": answer}]}}],
        })

    async with httpx.AsyncClient(transport=httpx.MockTransport(fake_post)) as http:
        result = await GeminiClient(http).generate_content(
            "Rò nước ở hành lang.", model="gemini-3.5-flash-lite", response_schema=schema,
        )
    assert result == answer


async def test_timeout_is_wrapped_with_correlation_id(monkeypatch):
    _file_key(monkeypatch)

    def fake_post(request):
        raise httpx.ReadTimeout("timed out")

    async with httpx.AsyncClient(transport=httpx.MockTransport(fake_post)) as http:
        with pytest.raises(GeminiTimeoutError) as exc_info:
            await GeminiClient(http).generate_content("hello", correlation_id="not-a-uuid")

    assert exc_info.value.correlation_id
    assert str(exc_info.value) == "Gemini request timed out."
    assert "ReadTimeout" not in str(exc_info.value)


async def test_http_error_is_wrapped_without_response_body(monkeypatch):
    _file_key(monkeypatch)
    transport = httpx.MockTransport(lambda request: httpx.Response(429, text="private upstream detail"))
    async with httpx.AsyncClient(transport=transport) as http:
        with pytest.raises(GeminiAPIError) as exc_info:
            await GeminiClient(http).generate_content("hello")

    assert exc_info.value.status_code == 429
    assert "private upstream detail" not in str(exc_info.value)
    assert exc_info.value.correlation_id


async def test_invalid_response_is_reported(monkeypatch):
    _file_key(monkeypatch)
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json={"candidates": []}))
    async with httpx.AsyncClient(transport=transport) as http:
        with pytest.raises(GeminiResponseError) as exc_info:
            await GeminiClient(http).generate_content("hello")

    assert exc_info.value.correlation_id


async def test_missing_file_key_fails_before_http_call(monkeypatch):
    monkeypatch.setattr(gemini_client, "dotenv_values", lambda path, **kwargs: {})
    called = False

    def fake_post(request):
        nonlocal called
        called = True
        return httpx.Response(200, json={})

    async with httpx.AsyncClient(transport=httpx.MockTransport(fake_post)) as http:
        with pytest.raises(GeminiConfigurationError) as exc_info:
            await GeminiClient(http).generate_content("hello")

    assert called is False
    assert exc_info.value.correlation_id
