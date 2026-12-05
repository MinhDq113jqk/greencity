"""Unit and isolated PostgreSQL 18 integration tests for langgraph-101 & vercel/chatbot integration."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
import json
import os
import secrets
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core.config import Settings
from app.core.database import Database
from app.core.policy import UnitGrant, UserContext, get_current_user_context
from app.core.security import hash_password
from app.main import create_app
from app.models.account import Account, AccountRole
from app.models.billing import (
    AccountingPeriod,
    ArLedgerEntry,
    BillingAccount,
    BillingInvoice,
    BillingRun,
    FeePolicy,
    FeePolicyVersion,
)
from app.models.building import Building
from app.models.parcel import Parcel
from app.models.person import Person, UnitPersonRelationship
from app.models.service import ServiceCategory, ServiceRequest
from app.models.site import Site
from app.models.tenant import Tenant
from app.models.unit import Unit
from app.services import agentic_workflows as wf
from app.services import stateful_agent_graph as sag


def _offline_settings(**overrides) -> Settings:
    base = dict(
        _env_file=None,
        app_env="test",
        database_url="postgresql://fixture@db.invalid/fixture",
        secret_key=secrets.token_urlsafe(32),
        ai_workflow_agent_enabled=True,
        ai_stateful_graph_enabled=True,
        ai_chat_streaming_enabled=True,
    )
    base.update(overrides)
    return Settings(**base)


def _parse_sse_payload(raw_text: str) -> list[dict]:
    events: list[dict] = []
    for block in raw_text.replace("\r\n", "\n").split("\n\n"):
        lines = [ln for ln in block.split("\n") if ln.strip()]
        if not lines:
            continue
        evt_name = "message"
        data_lines: list[str] = []
        for ln in lines:
            if ln.startswith("event:"):
                evt_name = ln[6:].strip()
            elif ln.startswith("data:"):
                data_lines.append(ln[5:].strip())
        if data_lines:
            events.append({"event": evt_name, "data": json.loads("\n".join(data_lines))})
    return events


def test_sse_chunking_and_format_preserves_utf8_and_newlines():
    sample = (
        "Chào anh/chị cư dân Tòa B2,\n"
        "- Dư nợ kỳ 2026-12 là 1.250.000 VND [1].\n"
        "- Bưu phẩm PKG-B2-001 đang chờ tại Quầy lễ tân [2].\n"
        "한국어 안내 및 Tiếng Việt đầy đủ dấu."
    )
    chunks = wf.chunk_reply_for_stream(sample, max_chars=28)
    assert len(chunks) >= 4
    assert "".join(chunks) == sample

    wire = "".join(wf.format_sse_event("text-delta", {"delta": ch}) for ch in chunks)
    parsed = _parse_sse_payload(wire)
    assert len(parsed) == len(chunks)
    assert "".join(item["data"]["delta"] for item in parsed) == sample


def test_stateful_graph_slot_filling_unit_choice_pii_masking_and_cancel(monkeypatch):
    u1 = SimpleNamespace(id=uuid4(), unit_number="B2-1205", building_id=uuid4())
    u2 = SimpleNamespace(id=uuid4(), unit_number="B2-1501", building_id=u1.building_id)
    cat = SimpleNamespace(id=uuid4(), name="Điện nước căn hộ")

    monkeypatch.setattr(sag, "_authorized_request_units", lambda session, context: [u1, u2])
    monkeypatch.setattr(
        sag,
        "_match_category_and_priority",
        lambda session, context, building_id, detail_text: (cat, "HIGH"),
    )

    site_id = uuid4()
    ctx = UserContext(
        tenant_id=uuid4(),
        account_id=uuid4(),
        username="res_slot",
        full_name="Resident Slot",
        roles=["resident"],
        allowed_site_ids=[site_id],
        active_site_id=site_id,
        unit_grants=(UnitGrant(role="resident", building_id=None),),
        role_grants=(UnitGrant(role="resident", building_id=None),),
        resident_person_id=uuid4(),
        resident_unit_ids=(u1.id, u2.id),
    )

    # Turn 1: generic trigger without unit or concrete symptom -> COLLECTING_SLOTS (both missing)
    step1 = sag.advance_action_graph(MagicMock(), ctx, query="Báo sự cố kỹ thuật giúp tôi", unit_id=None)
    assert step1.checkpoint.status == "COLLECTING_SLOTS"
    assert step1.checkpoint.missing_slots == ["unit_id", "issue_detail"]
    assert len(step1.checkpoint.available_units) == 2
    assert step1.proposed_action is None

    # Turn 2: user picks unit only -> still needs issue_detail
    step2 = sag.advance_action_graph(
        MagicMock(), ctx, query="Căn B2-1205", unit_id=None, active_checkpoint=step1.checkpoint
    )
    assert step2.checkpoint.status == "COLLECTING_SLOTS"
    assert step2.checkpoint.missing_slots == ["issue_detail"]
    assert step2.checkpoint.collected_slots["unit_number"] == "B2-1205"

    # Turn 3: user gives issue detail (with phone/CCCD that must be redacted) -> AWAITING_APPROVAL
    step3 = sag.advance_action_graph(
        MagicMock(),
        ctx,
        query="Ống nước dưới bồn rửa bếp rò rỉ mạnh, gọi 0909123456 hoặc CCCD 079095001234",
        unit_id=None,
        active_checkpoint=step2.checkpoint,
    )
    assert step3.checkpoint.status == "AWAITING_APPROVAL"
    assert step3.checkpoint.missing_slots == []
    assert step3.proposed_action is not None
    assert step3.proposed_action.unit_id == u1.id
    assert "0909123456" not in (step3.proposed_action.description or "")
    assert "079095001234" not in (step3.proposed_action.description or "")

    # Turn 4 (optional natural-language cancel): -> CANCELLED
    step4 = sag.advance_action_graph(
        MagicMock(), ctx, query="Hủy đề xuất", unit_id=None, active_checkpoint=step3.checkpoint
    )
    assert step4.checkpoint.status == "CANCELLED"
    assert step4.proposed_action is None


def test_streaming_and_resume_endpoints_fail_closed():
    disabled_app = create_app(
        _offline_settings(ai_chat_streaming_enabled=False, ai_stateful_graph_enabled=False),
        MagicMock(),
    )
    site_id = uuid4()
    dummy_ctx = UserContext(
        tenant_id=uuid4(),
        account_id=uuid4(),
        username="res_test",
        full_name="Resident Test",
        roles=["resident"],
        allowed_site_ids=[site_id],
        active_site_id=site_id,
        unit_grants=(UnitGrant(role="resident", building_id=None),),
        role_grants=(UnitGrant(role="resident", building_id=None),),
        resident_person_id=uuid4(),
        resident_unit_ids=(),
    )
    disabled_app.dependency_overrides[get_current_user_context] = lambda: dummy_ctx
    with TestClient(disabled_app) as client:
        s_res = client.post("/api/v1/portal/assistant/workflow/stream", json={"query": "Hồ bơi mở cửa mấy giờ?"})
        assert s_res.status_code == 503
        assert s_res.json()["error"]["code"] == "ERR-ASSISTANT-WORKFLOW-DISABLED"

        r_res = client.post(
            "/api/v1/portal/assistant/workflow/resume",
            headers={"Idempotency-Key": "idem-disabled-1"},
            json={
                "conversation_id": str(uuid4()),
                "expected_version": 1,
                "checkpoint_id": "cp-test",
                "decision": "APPROVE",
            },
        )
        assert r_res.status_code == 503
        assert r_res.json()["error"]["code"] == "ERR-ASSISTANT-WORKFLOW-DISABLED"

    auth_app = create_app(_offline_settings(), MagicMock())
    with TestClient(auth_app) as unauth_client:
        u_stream = unauth_client.post("/api/v1/portal/assistant/workflow/stream", json={"query": "Xin chào"})
        assert u_stream.status_code == 401
        u_resume = unauth_client.post(
            "/api/v1/portal/assistant/workflow/resume",
            headers={"Idempotency-Key": "idem-unauth-1"},
            json={
                "conversation_id": str(uuid4()),
                "expected_version": 1,
                "checkpoint_id": "cp-test",
                "decision": "APPROVE",
            },
        )
        assert u_resume.status_code == 401


@pytest.mark.integration
@pytest.mark.skipif(
    os.getenv("GREENCITY_ISOLATED_SECURITY_TESTS") != "1",
    reason="Chạy trên cụm PostgreSQL cô lập qua scripts/test_isolated.py",
)
def test_stateful_hitl_checkpoint_resume_idempotency_and_sse_stream_pg18():
    settings = Settings()
    database = Database(settings)
    now = datetime.now(UTC)

    try:
        with database.get_session() as session:
            tenant = Tenant(name=f"Tenant HITL {uuid4().hex[:6]}")
            session.add(tenant)
            session.flush()

            site = Site(
                tenant_id=tenant.id,
                code=f"HL-{uuid4().hex[:6].upper()}",
                name="GreenCity HITL",
                address="99 Stream Way",
            )
            session.add(site)
            session.flush()

            building_b2 = Building(site_id=site.id, code="B2", name="Tòa B2")
            building_a1 = Building(site_id=site.id, code="A1", name="Tòa A1")
            session.add_all([building_b2, building_a1])
            session.flush()

            unit_a1 = Unit(building_id=building_b2.id, unit_number="B2-1205", floor=12, status="occupied", area_m2=75)
            unit_a2 = Unit(building_id=building_b2.id, unit_number="B2-1501", floor=15, status="occupied", area_m2=82)
            unit_other = Unit(building_id=building_a1.id, unit_number="A1-0909", floor=9, status="occupied", area_m2=80)
            session.add_all([unit_a1, unit_a2, unit_other])
            session.flush()

            person_a = Person(
                tenant_id=tenant.id,
                full_name="Resident MultiUnit",
                phone_masked="***3333",
                email_masked="m***@example.com",
            )
            person_b = Person(
                tenant_id=tenant.id,
                full_name="Resident Other",
                phone_masked="***4444",
                email_masked="o***@example.com",
            )
            session.add_all([person_a, person_b])
            session.flush()

            res_a = Account(
                tenant_id=tenant.id,
                username=f"hitl_res_a_{uuid4().hex[:6]}",
                hashed_password=hash_password("HitlPass!123"),
                full_name="Resident MultiUnit",
                person_id=person_a.id,
            )
            res_b = Account(
                tenant_id=tenant.id,
                username=f"hitl_res_b_{uuid4().hex[:6]}",
                hashed_password=hash_password("HitlPass!123"),
                full_name="Resident Other",
                person_id=person_b.id,
            )
            cskh = Account(
                tenant_id=tenant.id,
                username=f"hitl_cskh_{uuid4().hex[:6]}",
                hashed_password=hash_password("HitlPass!123"),
                full_name="CSKH HITL",
            )
            session.add_all([res_a, res_b, cskh])
            session.flush()

            session.add_all(
                [
                    AccountRole(account_id=res_a.id, role="resident", site_id=site.id),
                    AccountRole(account_id=res_b.id, role="resident", site_id=site.id),
                    AccountRole(account_id=cskh.id, role="cskh", site_id=site.id, building_id=building_b2.id),
                    UnitPersonRelationship(
                        tenant_id=tenant.id,
                        site_id=site.id,
                        building_id=building_b2.id,
                        unit_id=unit_a1.id,
                        person_id=person_a.id,
                        relationship_type="owner",
                        ownership_ratio=Decimal("1.0000"),
                        valid_from=now.date() - timedelta(days=30),
                    ),
                    UnitPersonRelationship(
                        tenant_id=tenant.id,
                        site_id=site.id,
                        building_id=building_b2.id,
                        unit_id=unit_a2.id,
                        person_id=person_a.id,
                        relationship_type="owner",
                        ownership_ratio=Decimal("1.0000"),
                        valid_from=now.date() - timedelta(days=30),
                    ),
                    UnitPersonRelationship(
                        tenant_id=tenant.id,
                        site_id=site.id,
                        building_id=building_a1.id,
                        unit_id=unit_other.id,
                        person_id=person_b.id,
                        relationship_type="owner",
                        ownership_ratio=Decimal("1.0000"),
                        valid_from=now.date() - timedelta(days=30),
                    ),
                    ServiceCategory(
                        tenant_id=tenant.id,
                        site_id=site.id,
                        building_id=building_b2.id,
                        code=f"PLUMB-{uuid4().hex[:4]}",
                        name="Cấp thoát nước căn hộ",
                        sla_minutes=120,
                    ),
                ]
            )

            # Seed billing + parcel on unit_a1 for SSE stream + tool cards check
            bacc = BillingAccount(
                tenant_id=tenant.id,
                site_id=site.id,
                building_id=building_b2.id,
                unit_id=unit_a1.id,
                account_number="BA-B2-1205",
                status="ACTIVE",
                opened_on=date.today() - timedelta(days=60),
            )
            policy = FeePolicy(
                tenant_id=tenant.id,
                site_id=site.id,
                building_id=building_b2.id,
                code="MGMT-B2",
                name="Phí quản lý",
            )
            period = AccountingPeriod(
                tenant_id=tenant.id,
                site_id=site.id,
                building_id=building_b2.id,
                period_key="2026-12",
                period_start=date(2026, 12, 1),
                period_end=date(2026, 12, 31),
            )
            session.add_all([bacc, policy, period])
            session.flush()
            pv = FeePolicyVersion(
                tenant_id=tenant.id,
                site_id=site.id,
                building_id=building_b2.id,
                fee_policy_id=policy.id,
                version_number=1,
                effective_from=date(2026, 1, 1),
                unit_rate_vnd=880000,
            )
            session.add(pv)
            session.flush()
            run = BillingRun(
                tenant_id=tenant.id,
                site_id=site.id,
                building_id=building_b2.id,
                accounting_period_id=period.id,
                fee_policy_version_id=pv.id,
                run_key=f"RUN-HITL-{uuid4().hex[:4]}",
                status="POSTED",
            )
            session.add(run)
            session.flush()
            inv = BillingInvoice(
                tenant_id=tenant.id,
                site_id=site.id,
                building_id=building_b2.id,
                billing_account_id=bacc.id,
                billing_run_id=run.id,
                accounting_period_id=period.id,
                invoice_number=f"INV-HL-{uuid4().hex[:4]}",
                status="ISSUED",
                issued_on=date(2026, 12, 1),
                due_on=date(2026, 12, 15),
                total_vnd=880000,
                outstanding_vnd=880000,
            )
            session.add(inv)
            session.flush()
            session.add(
                ArLedgerEntry(
                    tenant_id=tenant.id,
                    site_id=site.id,
                    building_id=building_b2.id,
                    billing_account_id=bacc.id,
                    accounting_period_id=period.id,
                    entry_type="INVOICE_ISSUED",
                    source_type="INVOICE",
                    source_id=inv.id,
                    debit_vnd=880000,
                    credit_vnd=0,
                    effective_at=now - timedelta(hours=1),
                )
            )
            secret_pin_hash = "secret_pin_" + secrets.token_hex(16)
            session.add(
                Parcel(
                    tenant_id=tenant.id,
                    site_id=site.id,
                    building_id=building_b2.id,
                    unit_id=unit_a1.id,
                    parcel_code="PKG-SSE-777",
                    carrier_reference="SPX-777",
                    recipient_name_snapshot="Resident MultiUnit",
                    storage_location="Tủ S1",
                    pin_hash=secret_pin_hash,
                    status="READY_FOR_PICKUP",
                    received_at=now - timedelta(hours=2),
                    created_by_id=cskh.id,
                    updated_by_id=cskh.id,
                )
            )
            session.commit()

        runtime_settings = Settings(
            app_env="test",
            database_url=os.environ["DATABASE_URL"],
            secret_key=secrets.token_urlsafe(32),
            ai_workflow_agent_enabled=True,
            ai_stateful_graph_enabled=True,
            ai_chat_streaming_enabled=True,
        )
        app = create_app(runtime_settings, database)

        ctx_a = UserContext(
            tenant_id=tenant.id,
            account_id=res_a.id,
            username=res_a.username,
            full_name=res_a.full_name,
            roles=["resident"],
            allowed_site_ids=[site.id],
            active_site_id=site.id,
            unit_grants=(UnitGrant(role="resident", building_id=None),),
            role_grants=(UnitGrant(role="resident", building_id=None),),
            resident_person_id=person_a.id,
            resident_unit_ids=(unit_a1.id, unit_a2.id),
        )
        ctx_b = UserContext(
            tenant_id=tenant.id,
            account_id=res_b.id,
            username=res_b.username,
            full_name=res_b.full_name,
            roles=["resident"],
            allowed_site_ids=[site.id],
            active_site_id=site.id,
            unit_grants=(UnitGrant(role="resident", building_id=None),),
            role_grants=(UnitGrant(role="resident", building_id=None),),
            resident_person_id=person_b.id,
            resident_unit_ids=(unit_other.id,),
        )
        active_holder = {"ctx": ctx_a}
        app.dependency_overrides[get_current_user_context] = lambda: active_holder["ctx"]

        with TestClient(app) as client:
            app.state.local_assistant_client = None

            opts = client.get("/api/v1/portal/assistant/options")
            assert opts.status_code == 200
            assert opts.json()["stateful_graph_enabled"] is True
            assert opts.json()["streaming_enabled"] is True

            # 1. Turn 1: Multi-unit resident asks to report issue without unit or symptom -> COLLECTING_SLOTS
            t1 = client.post(
                "/api/v1/portal/assistant/workflow",
                json={"query": "Báo sự cố kỹ thuật giúp tôi"},
            )
            assert t1.status_code == 200, t1.text
            b1 = t1.json()
            assert b1["checkpoint"]["status"] == "COLLECTING_SLOTS"
            assert b1["checkpoint"]["missing_slots"] == ["unit_id", "issue_detail"]
            assert len(b1["checkpoint"]["available_units"]) == 2
            conv_id = b1["conversation_id"]
            conv_ver = b1["conversation_version"]
            assert conv_id is not None and conv_ver == 1

            # 2. Turn 2: Supplies unit code + concrete water leak symptom -> AWAITING_APPROVAL (still 0 DB rows)
            t2 = client.post(
                "/api/v1/portal/assistant/workflow",
                json={
                    "query": "Căn B2-1205 bị rò nước dưới bồn rửa bếp",
                    "conversation_id": conv_id,
                    "expected_version": conv_ver,
                },
            )
            assert t2.status_code == 200, t2.text
            b2 = t2.json()
            assert b2["checkpoint"]["status"] == "AWAITING_APPROVAL"
            cp_id = b2["checkpoint"]["checkpoint_id"]
            conv_ver_2 = b2["conversation_version"]
            assert conv_ver_2 == 2

            with database.get_session() as session:
                assert (
                    session.scalar(
                        select(func.count()).select_from(ServiceRequest).where(ServiceRequest.unit_id == unit_a1.id)
                    )
                    == 0
                )

            # 3. Cross-account isolation: Resident B cannot resume Resident A's checkpoint
            active_holder["ctx"] = ctx_b
            cross_resume = client.post(
                "/api/v1/portal/assistant/workflow/resume",
                headers={"Idempotency-Key": "idem-cross-attack-1"},
                json={
                    "conversation_id": conv_id,
                    "expected_version": conv_ver_2,
                    "checkpoint_id": cp_id,
                    "decision": "APPROVE",
                },
            )
            assert cross_resume.status_code == 404
            assert cross_resume.json()["error"]["code"] == "ERR-SCOPE-NOTFOUND"

            # 4. Resident A approves -> creates exactly 1 ServiceRequest; idempotent replay returns identical code
            active_holder["ctx"] = ctx_a
            approve_1 = client.post(
                "/api/v1/portal/assistant/workflow/resume",
                headers={"Idempotency-Key": "idem-approve-b2-1205"},
                json={
                    "conversation_id": conv_id,
                    "expected_version": conv_ver_2,
                    "checkpoint_id": cp_id,
                    "decision": "APPROVE",
                },
            )
            assert approve_1.status_code == 200, approve_1.text
            ab1 = approve_1.json()
            assert ab1["checkpoint"]["status"] == "EXECUTED"
            assert ab1["created_request_code"].startswith("SR-")

            approve_replay = client.post(
                "/api/v1/portal/assistant/workflow/resume",
                headers={"Idempotency-Key": "idem-approve-b2-1205"},
                json={
                    "conversation_id": conv_id,
                    "expected_version": conv_ver_2,
                    "checkpoint_id": cp_id,
                    "decision": "APPROVE",
                },
            )
            assert approve_replay.status_code == 200
            assert approve_replay.json()["created_request_id"] == ab1["created_request_id"]
            assert approve_replay.json()["created_request_code"] == ab1["created_request_code"]

            with database.get_session() as session:
                assert (
                    session.scalar(
                        select(func.count()).select_from(ServiceRequest).where(ServiceRequest.unit_id == unit_a1.id)
                    )
                    == 1
                )

            # New Idempotency-Key on already-executed checkpoint -> 409 ERR-ASSISTANT-CHECKPOINT-STALE
            stale_res = client.post(
                "/api/v1/portal/assistant/workflow/resume",
                headers={"Idempotency-Key": "idem-approve-stale-new"},
                json={
                    "conversation_id": conv_id,
                    "expected_version": ab1["conversation_version"],
                    "checkpoint_id": cp_id,
                    "decision": "APPROVE",
                },
            )
            assert stale_res.status_code == 409
            assert stale_res.json()["error"]["code"] == "ERR-ASSISTANT-CHECKPOINT-STALE"

            # 5. Separate conversation: CANCEL decision creates 0 additional ServiceRequest rows
            c1 = client.post(
                "/api/v1/portal/assistant/workflow",
                json={"query": "Đèn ban công căn B2-1501 bị chập chờn, tạo phiếu giúp tôi"},
            )
            assert c1.status_code == 200
            cb1 = c1.json()
            assert cb1["checkpoint"]["status"] == "AWAITING_APPROVAL"
            cancel_res = client.post(
                "/api/v1/portal/assistant/workflow/resume",
                headers={"Idempotency-Key": "idem-cancel-b2-1501"},
                json={
                    "conversation_id": cb1["conversation_id"],
                    "expected_version": cb1["conversation_version"],
                    "checkpoint_id": cb1["checkpoint"]["checkpoint_id"],
                    "decision": "CANCEL",
                },
            )
            assert cancel_res.status_code == 200
            assert cancel_res.json()["checkpoint"]["status"] == "CANCELLED"
            with database.get_session() as session:
                assert (
                    session.scalar(
                        select(func.count()).select_from(ServiceRequest).where(ServiceRequest.unit_id == unit_a2.id)
                    )
                    == 0
                )

            # 6. Live SSE stream endpoint: step -> tool -> text-delta -> finish with zero pin_hash leak
            sse_res = client.post(
                "/api/v1/portal/assistant/workflow/stream",
                json={
                    "query": "Kiểm tra công nợ và bưu phẩm chờ nhận của căn B2-1205",
                    "unit_id": str(unit_a1.id),
                },
            )
            assert sse_res.status_code == 200
            assert sse_res.headers["content-type"].startswith("text/event-stream")
            assert "no-store" in sse_res.headers.get("cache-control", "")
            assert secret_pin_hash not in sse_res.text

            events = _parse_sse_payload(sse_res.text)
            event_types = [e["event"] for e in events]
            assert "step" in event_types
            assert "tool" in event_types
            assert "text-delta" in event_types
            assert event_types[-1] == "finish"

            streamed_text = "".join(e["data"]["delta"] for e in events if e["event"] == "text-delta")
            finish_payload = events[-1]["data"]
            assert streamed_text == finish_payload["reply"]
            assert "880.000" in finish_payload["reply"]
            assert "PKG-SSE-777" in finish_payload["reply"]
            tool_names = [e["data"]["tool_name"] for e in events if e["event"] == "tool"]
            assert "unit_billing" in tool_names
            assert "my_parcels" in tool_names
    finally:
        database.close()
