import json
import secrets
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api import assistant as assistant_api
from app.core.config import Settings
from app.core.database import Database
from app.core.policy import UnitGrant, UserContext, get_current_user_context
from app.main import create_app
from app.services.gemini_client import GeminiClientError
from app.services.local_assistant_client import LocalAssistantClient


def _settings() -> Settings:
    return Settings(
        _env_file=None,
        app_env="test",
        database_url="postgresql://fixture@db.invalid/fixture",
        secret_key=secrets.token_urlsafe(32),
        assistant_enabled=True,
    )


@pytest.fixture
def assistant_case():
    tenant_id, site_id, building_id = uuid4(), uuid4(), uuid4()
    database = MagicMock(spec=Database)
    session = MagicMock()
    database.get_session.return_value.__enter__.return_value = session
    budgets = defaultdict(lambda: SimpleNamespace(requests=[]))
    session.get.side_effect = lambda model, account_id, **kwargs: budgets[account_id]
    session.scalar.return_value = datetime(2026, 11, 21, tzinfo=UTC)
    app = create_app(_settings(), database)
    context = UserContext(
        account_id=uuid4(),
        tenant_id=tenant_id,
        username="assistant-user",
        full_name="Assistant User",
        roles=["cskh"],
        active_site_id=site_id,
        allowed_site_ids=[site_id],
        unit_grants=(UnitGrant("cskh", building_id),),
        role_grants=(UnitGrant("cskh", building_id),),
    )
    app.dependency_overrides[get_current_user_context] = lambda: context
    calls = []

    class FakeGeminiClient:
        async def generate_content(self, prompt, *, system_instruction, correlation_id):
            assert database.get_session.return_value.__exit__.called
            calls.append((prompt, system_instruction, correlation_id))
            return "Câu trả lời từ Gemini"

    with TestClient(app) as client:
        app.state.gemini_client = FakeGeminiClient()
        yield client, context, building_id, calls, session


def test_assistant_chat_requires_login():
    app = create_app(_settings(), MagicMock(spec=Database))
    with TestClient(app) as client:
        response = client.post("/api/v1/assistant/chat", json={"message": "Xin chào"})

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "ERR-UNAUTHORIZED"
    UUID(response.headers["x-correlation-id"])
    assert response.headers["cache-control"] == "private, no-store"


def test_assistant_disabled_does_not_call_provider():
    settings = _settings().model_copy(update={"assistant_enabled": False})
    app = create_app(settings, MagicMock(spec=Database))
    context = UserContext(
        account_id=uuid4(), tenant_id=uuid4(), username="assistant-user",
        full_name="Assistant User", roles=["cskh"], active_site_id=uuid4(),
        allowed_site_ids=[], unit_grants=(), role_grants=(),
    )
    app.dependency_overrides[get_current_user_context] = lambda: context
    calls = []

    class ShouldNotCallGemini:
        async def generate_content(self, prompt, *, system_instruction, correlation_id):
            calls.append(prompt)
            raise AssertionError("disabled assistant reached Gemini")

    with TestClient(app) as client:
        app.state.gemini_client = ShouldNotCallGemini()
        response = client.post("/api/v1/assistant/chat", json={"message": "Xin chào"})

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "ERR-ASSISTANT-DISABLED"
    assert response.headers["cache-control"] == "private, no-store"
    assert calls == []


def test_assistant_enabled_defaults_to_false():
    settings = Settings(
        _env_file=None,
        app_env="test",
        database_url="postgresql://fixture@db.invalid/fixture",
        secret_key=secrets.token_urlsafe(32),
    )
    assert settings.assistant_enabled is False


def test_gemini_pool_closes_on_application_shutdown():
    app = create_app(_settings(), MagicMock(spec=Database))
    with TestClient(app):
        pool = app.state.gemini_client.client
        assert not pool.is_closed
    assert pool.is_closed


def test_triage_only_configuration_initializes_provider_and_requires_login():
    settings = _settings().model_copy(update={"assistant_enabled": False, "assistant_triage_enabled": True})
    app = create_app(settings, MagicMock(spec=Database))
    with TestClient(app) as client:
        assert not app.state.local_assistant_client.client.is_closed
        response = client.post(
            f"/api/v1/assistant/service-requests/{uuid4()}/triage-suggestion", json={"expected_version": 1},
        )

    assert response.status_code == 401


def test_local_triage_opens_and_closes_its_own_pool():
    settings = _settings().model_copy(update={
        "assistant_enabled": False,
        "assistant_triage_enabled": True,
    })
    app = create_app(settings, MagicMock(spec=Database))
    with TestClient(app):
        local_http = app.state.local_assistant_client.client
        assert not local_http.is_closed
        assert not local_http.trust_env
        assert not hasattr(app.state, "gemini_client")
    assert local_http.is_closed


def test_assistant_chat_sends_general_guidance_without_account_identifiers(assistant_case):
    client, context, building_id, calls, _ = assistant_case
    correlation_id = str(uuid4())

    response = client.post(
        "/api/v1/assistant/chat",
        headers={"X-Correlation-ID": correlation_id},
        json={"message": "Tôi có thể xem công việc nào?"},
    )

    assert response.status_code == 200, response.text
    assert response.json() == {"reply": "Câu trả lời từ Gemini"}
    assert response.headers["x-correlation-id"] == correlation_id
    assert response.headers["cache-control"] == "private, no-store"
    assert len(calls) == 1
    prompt, instruction, sent_correlation_id = calls[0]
    assert prompt == "Tôi có thể xem công việc nào?"
    assert instruction == assistant_api.SYSTEM_INSTRUCTION
    for identifier in (context.tenant_id, context.active_site_id, context.account_id, building_id):
        assert str(identifier) not in instruction
    assert sent_correlation_id == correlation_id


def test_assistant_chat_respects_rolling_request_budget(assistant_case):
    client, _, _, calls, session = assistant_case
    path = "/api/v1/assistant/chat"
    message = {"message": "Tôi có thể xem công việc nào?"}
    for _ in range(10):
        assert client.post(path, json=message).status_code == 200
    blocked = client.post(path, json=message)
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "ERR-ASSISTANT-THROTTLED"
    assert blocked.headers["retry-after"] == "60"
    assert len(calls) == 10
    session.scalar.return_value += timedelta(minutes=1)
    assert client.post(path, json=message).status_code == 200
    assert len(calls) == 11


def test_assistant_chat_rejects_client_scope_fields(assistant_case):
    client, _, _, calls, _ = assistant_case

    response = client.post(
        "/api/v1/assistant/chat",
        json={
            "message": "Xin chào",
            "tenant_id": str(uuid4()),
            "site_id": str(uuid4()),
            "building_id": str(uuid4()),
            "role": "admin",
        },
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "ERR-VALIDATION"
    assert response.headers["cache-control"] == "private, no-store"
    assert calls == []


def test_assistant_chat_hides_gemini_failure(assistant_case, monkeypatch):
    client, _, _, _, _ = assistant_case
    private_detail = "server-only-gemini-key"

    async def fail(prompt, *, system_instruction, correlation_id):
        raise GeminiClientError(private_detail, correlation_id=correlation_id)

    monkeypatch.setattr(client.app.state.gemini_client, "generate_content", fail)
    response = client.post("/api/v1/assistant/chat", json={"message": "Xin chào"})

    assert response.status_code == 503
    assert private_detail not in response.text
    assert response.json()["error"]["message"] == "Trợ lý tạm thời không khả dụng."
    assert response.headers["cache-control"] == "private, no-store"


@pytest.fixture
def triage_case(assistant_case, monkeypatch):
    client, _, building_id, _, session = assistant_case
    record = SimpleNamespace(
        building_id=building_id, version=3, status="NEW", title="Nước rò ở hành lang",
        description="Sàn tầng 8 đã ướt. Liên hệ 0912 345 678 hoặc resident@example.test.",
    )
    session.scalar.side_effect = [record, datetime(2026, 11, 21, tzinfo=UTC)]
    client.app.state.settings.assistant_triage_enabled = True
    provider = FakeTriageProvider()
    monkeypatch.setattr(client.app.state, "local_assistant_client", provider, raising=False)
    return client, record, provider, f"/api/v1/assistant/service-requests/{uuid4()}/triage-suggestion"


class FakeTriageProvider:
    response = json.dumps({
        "summary": "Sàn hành lang tầng 8 đã ướt.",
        "priority": "HIGH",
        "evidence": "Sàn tầng 8 đã ướt.",
        "follow_up_question": None,
    })

    def __init__(self):
        self.calls = []

    async def generate_content(self, prompt, **options):
        self.calls.append((json.loads(prompt), options))
        return self.response


def test_triage_suggestion_uses_scoped_record_and_masks_contact_details(triage_case):
    client, record, provider, path = triage_case
    response = client.post(path, json={"expected_version": 3})

    assert response.status_code == 200, response.text
    assert response.json() == json.loads(provider.response)
    assert response.headers["cache-control"] == "private, no-store"
    (prompt, options), = provider.calls
    assert prompt == {
        "title": record.title,
        "description": "Sàn tầng 8 đã ướt. Liên hệ [đã ẩn thông tin liên hệ] hoặc [đã ẩn thông tin liên hệ].",
    }
    assert set(options["response_schema"]["required"]) == {"summary", "priority", "evidence", "follow_up_question"}
    assert record.status == "NEW"
    assert record.version == 3


@pytest.mark.parametrize("outcome", ["success", "offline", "truncated", "other_building", "wrong_role"])
def test_local_triage_uses_loopback_and_preserves_manual_workflow(triage_case, assistant_case, outcome):
    client, record, fake_provider, path = triage_case
    _, user_context, _, gemini_calls, _ = assistant_case
    calls = []
    if outcome == "other_building":
        record.building_id = uuid4()
    elif outcome == "wrong_role":
        client.app.dependency_overrides[get_current_user_context] = lambda: SimpleNamespace(
            assert_role=lambda role: user_context.assert_role("resident")
        )

    def handler(request):
        calls.append(request)
        if outcome == "offline":
            raise httpx.ConnectError("Private transport detail", request=request)
        return httpx.Response(200, json={"choices": [{
            "finish_reason": "length" if outcome == "truncated" else "stop",
            "message": {"content": fake_provider.response},
        }]})

    local_http = httpx.AsyncClient(transport=httpx.MockTransport(handler), trust_env=False)
    client.app.state.local_assistant_client = LocalAssistantClient(local_http)
    try:
        response = client.post(path, json={"expected_version": 3})
    finally:
        client.portal.call(local_http.aclose)

    assert not gemini_calls
    assert (record.status, record.version) == ("NEW", 3)
    assert response.headers["cache-control"] == "private, no-store"
    if outcome in {"other_building", "wrong_role"}:
        assert response.status_code == (404 if outcome == "other_building" else 403)
        assert not calls
        return

    (local_request,) = calls
    assert str(local_request.url) == "http://127.0.0.1:9931/v1/chat/completions"
    payload = json.loads(local_request.content)
    assert payload["model"] == "qwen3-4b"
    assert payload["response_format"]["json_schema"]["schema"] == assistant_api.TRIAGE_SCHEMA
    assert "resident@example.test" not in payload["messages"][1]["content"]
    assert "0912 345 678" not in payload["messages"][1]["content"]
    if outcome == "success":
        assert response.status_code == 200, response.text
        assert response.json() == json.loads(fake_provider.response)
    else:
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "ERR-TRIAGE-SUGGESTION-UNAVAILABLE"
        assert "phân loại yêu cầu thủ công" in response.json()["error"]["message"]
        assert "Private transport detail" not in response.text


@pytest.mark.parametrize("change, status", [("version", 409), ("status", 409), ("building", 404), ("disabled", 503)])
def test_ineligible_triage_requests_do_not_reach_model(triage_case, change, status):
    client, record, provider, path = triage_case
    if change == "version":
        record.version += 1
    elif change == "status":
        record.status = "CLOSED"
    elif change == "building":
        record.building_id = uuid4()
    else:
        client.app.state.settings.assistant_triage_enabled = False

    response = client.post(path, json={"expected_version": 3})

    assert response.status_code == status, response.text
    assert provider.calls == []


def test_triage_rejects_provider_output_outside_allowed_priorities(triage_case):
    client, _, provider, path = triage_case
    provider.response = json.dumps({**json.loads(provider.response), "priority": "IMMEDIATE"})

    response = client.post(path, json={"expected_version": 3})

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "ERR-TRIAGE-SUGGESTION-UNAVAILABLE"
    assert "IMMEDIATE" not in response.text


@pytest.mark.parametrize("priority, evidence", [
    ("HIGH", "Sàn tầng 8 bị ngập sâu."),
    ("HIGH", "Nước rò ở hành lang"),
    ("HIGH", "0912 345 678"),
    ("HIGH", "Liên hệ [đã ẩn thông tin liên hệ]"),
    (None, "Sàn tầng 8 đã ướt."),
])
def test_triage_omits_unverified_or_inapplicable_evidence(triage_case, priority, evidence):
    client, _, provider, path = triage_case
    provider.response = json.dumps({**json.loads(provider.response), "priority": priority, "evidence": evidence})

    response = client.post(path, json={"expected_version": 3})

    assert response.status_code == 200, response.text
    assert response.json()["priority"] == priority
    assert response.json()["evidence"] is None
    assert evidence not in response.text
