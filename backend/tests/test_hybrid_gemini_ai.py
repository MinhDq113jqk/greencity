from __future__ import annotations

import base64
from io import BytesIO
import json
import secrets
from uuid import uuid4

import httpx
from PIL import Image, ImageDraw
import pytest

from app.ai.clients.gemini_client import GeminiClient
from app.ai.clients.hybrid_llm_client import HybridAssistantClient
from app.ai.clients.llm_client import LocalAssistantError
from app.ai.clients.qdrant_store import probe_rag_infrastructure_status
from app.ai.ingestion.parsers import parse_uploaded_knowledge_file
from app.core.config import Settings

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


def _sample_jpeg_bytes() -> bytes:
    img = Image.new("RGB", (320, 100), "white")
    ImageDraw.Draw(img).text((12, 32), "NOI QUY HO BOI 06:00 - 21:00", fill="black")
    buf = BytesIO()
    img.save(buf, format="JPEG")
    return buf.getvalue()


async def test_hybrid_local_first_fails_over_to_gemini_when_local_offline():
    local_calls = []
    cloud_calls = []

    def local_handler(request: httpx.Request) -> httpx.Response:
        local_calls.append(str(request.url))
        raise httpx.ConnectError("local offline", request=request)

    def cloud_handler(request: httpx.Request) -> httpx.Response:
        cloud_calls.append((str(request.url), json.loads(request.content)))
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [{"text": '{"answerable":true,"passage_ids":[1]}'}]
                        }
                    }
                ]
            },
        )

    schema = {
        "type": "object",
        "properties": {
            "answerable": {"type": "boolean"},
            "passage_ids": {"type": "array", "items": {"type": "integer"}},
        },
        "required": ["answerable", "passage_ids"],
    }

    async with (
        httpx.AsyncClient(transport=httpx.MockTransport(local_handler), trust_env=False) as local_http,
        httpx.AsyncClient(transport=httpx.MockTransport(cloud_handler)) as cloud_http,
    ):
        gemini = GeminiClient(cloud_http, model="gemini-3.1-flash-lite", api_key="test-valid-gemini-key")
        hybrid = HybridAssistantClient(
            local_http,
            provider_mode="hybrid_local_first",
            gemini_client=gemini,
            fallback_gemini_model="gemini-3.5-flash-lite",
        )
        assert hybrid.is_known_offline_for_text() is False
        raw = await hybrid.generate_content(
            "Phí gửi xe máy bao nhiêu?",
            system_instruction="Chọn đoạn phù hợp.",
            response_schema=schema,
            correlation_id=uuid4(),
            schema_name="knowledge_passages",
        )
        assert json.loads(raw) == {"answerable": True, "passage_ids": [1]}
        assert len(local_calls) == 1
        assert len(cloud_calls) == 1
        status = hybrid.runtime_status()
        assert status["active_engine"] == "CLOUD_GEMINI"
        assert status["text_online"] is True
        assert status["cloud_gemini"]["failovers_to_cloud"] == 1


async def test_hybrid_local_first_prefers_local_when_online():
    cloud_calls = []

    def local_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {"content": '{"summary":"Từ Qwen3-4B cục bộ"}'},
                    }
                ]
            },
        )

    def cloud_handler(request: httpx.Request) -> httpx.Response:
        cloud_calls.append(str(request.url))
        raise AssertionError("Gemini should not be called when local model succeeds")

    async with (
        httpx.AsyncClient(transport=httpx.MockTransport(local_handler), trust_env=False) as local_http,
        httpx.AsyncClient(transport=httpx.MockTransport(cloud_handler)) as cloud_http,
    ):
        gemini = GeminiClient(cloud_http, model="gemini-3.1-flash-lite", api_key="test-valid-gemini-key")
        hybrid = HybridAssistantClient(
            local_http,
            provider_mode="hybrid_local_first",
            gemini_client=gemini,
        )
        out = await hybrid.generate_content(
            "Kiểm tra",
            system_instruction="Tóm tắt",
            response_schema={"type": "object", "properties": {"summary": {"type": "string"}}},
            correlation_id=uuid4(),
        )
        assert json.loads(out)["summary"] == "Từ Qwen3-4B cục bộ"
        assert cloud_calls == []
        assert hybrid.runtime_status()["active_engine"] == "LOCAL_QWEN"


async def test_gemini_multi_model_failover_on_503_and_multimodal_ocr():
    seen_models = []
    seen_payloads = []

    def cloud_handler(request: httpx.Request) -> httpx.Response:
        seen_models.append(request.url.path)
        body = json.loads(request.content)
        seen_payloads.append(body)
        if "gemini-3.1-flash-lite" in request.url.path:
            return httpx.Response(503, json={"error": {"code": 503, "status": "UNAVAILABLE"}})
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": json.dumps(
                                        {
                                            "title": "Nội quy hồ bơi",
                                            "extracted_text": "Hồ bơi mở cửa 06:00 và đóng cửa 21:00 hằng ngày.",
                                            "has_unreadable_parts": False,
                                        },
                                        ensure_ascii=False,
                                    )
                                }
                            ]
                        }
                    }
                ]
            },
        )

    def local_handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("gemini_only mode must not call local server")

    jpeg_bytes = _sample_jpeg_bytes()

    async with (
        httpx.AsyncClient(transport=httpx.MockTransport(local_handler), trust_env=False) as local_http,
        httpx.AsyncClient(transport=httpx.MockTransport(cloud_handler)) as cloud_http,
    ):
        gemini = GeminiClient(cloud_http, model="gemini-3.1-flash-lite", api_key="test-valid-gemini-key")
        hybrid = HybridAssistantClient(
            local_http,
            provider_mode="gemini_only",
            gemini_client=gemini,
            fallback_gemini_model="gemini-3.5-flash-lite",
        )
        parsed_doc = await parse_uploaded_knowledge_file(
            content=jpeg_bytes,
            filename="noi_quy_ho_boi.jpg",
            mime_type="image/jpeg",
            local_vision_client=hybrid,
            correlation_id=str(uuid4()),
        )

    assert len(seen_models) == 2
    assert seen_models[0].endswith("/models/gemini-3.1-flash-lite:generateContent")
    assert seen_models[1].endswith("/models/gemini-3.5-flash-lite:generateContent")
    parts = seen_payloads[1]["contents"][0]["parts"]
    assert len(parts) == 2
    assert parts[1]["inlineData"]["mimeType"] == "image/jpeg"
    assert base64.b64decode(parts[1]["inlineData"]["data"])[:2] == b"\xff\xd8"
    assert seen_payloads[1]["generationConfig"]["thinkingConfig"] == {"thinkingLevel": "MINIMAL"}
    assert parsed_doc["ocr_status"] == "OCR_COMPLETED"
    assert "06:00" in parsed_doc["body"]


async def test_hybrid_cloud_first_falls_back_to_local_and_raises_when_both_fail():
    def failing_cloud(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"error": {"code": 503}})

    local_online = True

    def toggle_local(request: httpx.Request) -> httpx.Response:
        if not local_online:
            raise httpx.ConnectError("offline", request=request)
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {"content": '{"ok":true}'},
                    }
                ]
            },
        )

    async with (
        httpx.AsyncClient(transport=httpx.MockTransport(toggle_local), trust_env=False) as local_http,
        httpx.AsyncClient(transport=httpx.MockTransport(failing_cloud)) as cloud_http,
    ):
        gemini = GeminiClient(cloud_http, model="gemini-3.1-flash-lite", api_key="test-valid-gemini-key")
        hybrid = HybridAssistantClient(
            local_http,
            provider_mode="hybrid_cloud_first",
            gemini_client=gemini,
            fallback_gemini_model="gemini-3.5-flash-lite",
        )
        res = await hybrid.generate_content(
            "Ping",
            system_instruction="Trả JSON",
            response_schema={"type": "object", "properties": {"ok": {"type": "boolean"}}},
            correlation_id=uuid4(),
        )
        assert json.loads(res) == {"ok": True}
        assert hybrid.runtime_status()["active_engine"] == "LOCAL_QWEN"

        local_online = False
        with pytest.raises(LocalAssistantError):
            await hybrid.generate_content(
                "Ping",
                system_instruction="Trả JSON",
                response_schema={"type": "object", "properties": {"ok": {"type": "boolean"}}},
                correlation_id=uuid4(),
            )


def test_probe_infrastructure_reports_cloud_gemini_ready_when_local_ports_closed():
    settings = Settings(
        _env_file=None,
        app_env="test",
        database_url="postgresql://fixture@db.invalid/fixture",
        secret_key=secrets.token_urlsafe(32),
        gemini_api_key="test-valid-server-key",
        ai_provider_mode="gemini_only",
        ai_local_text_port=65431,
        assistant_vision_port=65432,
    )
    infra = probe_rag_infrastructure_status(settings, None)
    assert infra["llm"]["provider_mode"] == "gemini_only"
    assert infra["llm"]["active_engine"] == "CLOUD_GEMINI"
    assert infra["llm"]["text_online"] is True
    assert infra["llm"]["vision_online"] is True
    assert infra["llm"]["cloud_gemini"]["online"] is True


async def test_sudden_mid_stream_crash_circuit_breaker_and_auto_recovery():
    local_state = {"mode": "healthy", "attempts": 0}
    cloud_attempts = 0

    def local_handler(request: httpx.Request) -> httpx.Response:
        local_state["attempts"] += 1
        if local_state["mode"] == "healthy":
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "finish_reason": "stop",
                            "message": {"content": '{"reply":"Local đang chạy"}'},
                        }
                    ]
                },
            )
        if local_state["mode"] == "mid_stream_crash":
            raise httpx.RemoteProtocolError("Server disconnected without sending a response.", request=request)
        raise httpx.ReadTimeout("GPU frozen", request=request)

    def cloud_handler(request: httpx.Request) -> httpx.Response:
        nonlocal cloud_attempts
        cloud_attempts += 1
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [{"text": '{"reply":"Gemini tiếp ứng tức thì"}'}]
                        }
                    }
                ]
            },
        )

    schema = {"type": "object", "properties": {"reply": {"type": "string"}}, "required": ["reply"]}

    async with (
        httpx.AsyncClient(transport=httpx.MockTransport(local_handler), trust_env=False) as local_http,
        httpx.AsyncClient(transport=httpx.MockTransport(cloud_handler)) as cloud_http,
    ):
        gemini = GeminiClient(cloud_http, model="gemini-3.1-flash-lite", api_key="test-valid-gemini-key")
        hybrid = HybridAssistantClient(
            local_http,
            provider_mode="hybrid_local_first",
            gemini_client=gemini,
        )

        r1 = await hybrid.generate_content(
            "Câu 1",
            system_instruction="Trả JSON",
            response_schema=schema,
            correlation_id=uuid4(),
        )
        assert json.loads(r1)["reply"] == "Local đang chạy"
        assert local_state["attempts"] == 1
        assert cloud_attempts == 0

        local_state["mode"] = "mid_stream_crash"
        r2 = await hybrid.generate_content(
            "Câu 2 ngay lúc máy chủ AI sập ngang",
            system_instruction="Trả JSON",
            response_schema=schema,
            correlation_id=uuid4(),
        )
        assert json.loads(r2)["reply"] == "Gemini tiếp ứng tức thì"
        assert local_state["attempts"] == 2
        assert cloud_attempts == 1

        r3 = await hybrid.generate_content(
            "Câu 3 ngay sau khi sập",
            system_instruction="Trả JSON",
            response_schema=schema,
            correlation_id=uuid4(),
        )
        assert json.loads(r3)["reply"] == "Gemini tiếp ứng tức thì"
        assert local_state["attempts"] == 2
        assert cloud_attempts == 2

        hybrid._offline_until.clear()
        local_state["mode"] = "healthy"
        r4 = await hybrid.generate_content(
            "Câu 4 sau khi máy chủ Local hồi phục",
            system_instruction="Trả JSON",
            response_schema=schema,
            correlation_id=uuid4(),
        )
        assert json.loads(r4)["reply"] == "Local đang chạy"
        assert local_state["attempts"] == 3
        assert hybrid.runtime_status()["active_engine"] == "LOCAL_QWEN"
