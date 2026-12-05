"""Unit and isolated PostgreSQL 18 integration tests for claude-cookbooks agentic workflows."""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
import json
import os
import secrets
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
from app.models.resident_portal import PortalContent
from app.models.service import ServiceCategory, ServiceRequest
from app.models.site import Site
from app.models.tenant import Tenant
from app.models.unit import Unit
from app.schemas.agentic_workflow import (
    ConversationTurn,
    GeneratorDraft,
    WorkflowCitation,
)
from app.services import agentic_workflows as wf


def _offline_settings(**overrides) -> Settings:
    base = dict(
        _env_file=None,
        app_env="test",
        database_url="postgresql://fixture@db.invalid/fixture",
        secret_key=secrets.token_urlsafe(32),
        ai_workflow_agent_enabled=True,
    )
    base.update(overrides)
    return Settings(**base)


def test_extract_xml_and_followup_prompt_chaining_masking():
    sample = "<reasoning>Check unit debt first</reasoning><selection>UNIT_BILLING</selection>"
    assert wf.extract_xml(sample, "reasoning") == "Check unit debt first"
    assert wf.extract_xml(sample, "selection") == "UNIT_BILLING"
    assert wf.extract_xml(sample, "missing") == ""

    history = [ConversationTurn(role="user", content="Hồ bơi tòa B2 mở cửa mấy giờ?")]
    plan = asyncio.run(
        wf.plan_routes(
            provider=None,
            query="Thế còn phí gửi xe liên hệ 0901234567 hoặc CCCD 079095001234?",
            history=history,
            is_resident=True,
            correlation_id="corr-chain",
        )
    )
    assert "0901234567" not in plan.standalone_query
    assert "079095001234" not in plan.standalone_query
    assert "Hồ bơi tòa B2" in plan.standalone_query
    assert any(sub.route == "POLICY_RAG" for sub in plan.subtasks)


def test_orchestrator_workers_compound_routing_and_cross_scope_abstain():
    compound = asyncio.run(
        wf.plan_routes(
            provider=None,
            query="Kiểm tra công nợ hóa đơn và bưu phẩm chờ nhận của căn hộ giúp tôi",
            history=[],
            is_resident=True,
            correlation_id="corr-comp",
        )
    )
    assert [s.route for s in compound.subtasks] == ["UNIT_BILLING", "MY_PARCELS"]

    abstain = asyncio.run(
        wf.plan_routes(
            provider=None,
            query="Cho tôi xem hóa đơn tiền nước của căn hộ nhà hàng xóm",
            history=[],
            is_resident=True,
            correlation_id="corr-abstain",
        )
    )
    assert [s.route for s in abstain.subtasks] == ["ABSTAIN"]


def test_evaluator_optimizer_loop_catches_hallucinated_fee_and_refines():
    bundle = wf.WorkerBundle(
        facts=["Phí gửi xe máy tiêu chuẩn là 120000 VND/tháng."],
        citations=[
            WorkflowCitation(
                source="portal_content",
                id=str(uuid4()),
                title="Biểu phí B2",
                version=1,
                section="Điều 5",
                excerpt="Phí gửi xe máy tiêu chuẩn là 120000 VND/tháng.",
            )
        ],
        allowed_numbers={"120000", "1", "5"},
    )

    class RefiningProvider:
        def __init__(self) -> None:
            self.calls = 0

        async def generate_content(self, prompt, *, schema_name, **kwargs):
            self.calls += 1
            if self.calls == 1:
                return json.dumps({
                    "thoughts": "Draft initial reply",
                    "reply": "Phí gửi xe máy hiện là 999000 VND/tháng.",
                    "citation_numbers": [1],
                })
            payload = json.loads(prompt)
            assert "999000" in payload["feedback"]
            return json.dumps({
                "thoughts": "Fix hallucinated amount from feedback",
                "reply": "Phí gửi xe máy tiêu chuẩn là 120.000 VND/tháng [1].",
                "citation_numbers": [1],
            })

    provider = RefiningProvider()
    reply, evaluation = asyncio.run(
        wf.synthesize_with_evaluator_optimizer(
            provider, "Phí gửi xe máy bao nhiêu?", bundle, "vi", "corr-refine"
        )
    )
    assert provider.calls == 2
    assert "120.000" in reply
    assert "999000" not in reply
    assert evaluation.status == "REFINED"
    assert evaluation.iterations == 2
    assert evaluation.verified_facts is True


def test_evaluator_falls_back_deterministically_when_hallucination_persists():
    bundle = wf.WorkerBundle(
        facts=["Dư nợ hiện tại của căn B2-1205 là 500000 VND."],
        allowed_numbers={"500000", "1205"},
    )

    class BadProvider:
        async def generate_content(self, prompt, **kwargs):
            return json.dumps({
                "thoughts": "Always hallucinate",
                "reply": "Bạn đang nợ 8888888 VND, gọi 0912345678.",
                "citation_numbers": [],
            })

    reply, evaluation = asyncio.run(
        wf.synthesize_with_evaluator_optimizer(
            BadProvider(), "Công nợ của tôi?", bundle, "vi", "corr-fallback"
        )
    )
    assert "500000 VND" in reply
    assert "8888888" not in reply
    assert "0912345678" not in reply
    assert evaluation.status == "DETERMINISTIC_FALLBACK"


def test_disabled_workflow_endpoint_returns_503_without_calling_provider():
    settings = _offline_settings(ai_workflow_agent_enabled=False)
    app = create_app(settings, MagicMock(spec=Database))
    site_id = uuid4()
    unit_id = uuid4()
    ctx = UserContext(
        tenant_id=uuid4(),
        account_id=uuid4(),
        username="res_a",
        full_name="Resident A",
        roles=["resident"],
        allowed_site_ids=[site_id],
        active_site_id=site_id,
        unit_grants=(UnitGrant(role="resident", building_id=None),),
        role_grants=(UnitGrant(role="resident", building_id=None),),
        resident_person_id=uuid4(),
        resident_unit_ids=(unit_id,),
    )
    app.dependency_overrides[get_current_user_context] = lambda: ctx
    with TestClient(app) as client:
        res = client.post("/api/v1/portal/assistant/workflow", json={"query": "Kiểm tra công nợ giúp tôi"})
    assert res.status_code == 503
    assert res.json()["error"]["code"] == "ERR-ASSISTANT-WORKFLOW-DISABLED"


def test_policy_rag_worker_compound_clause_clock_lookup(monkeypatch):
    guide = PortalContent(
        id=uuid4(),
        title="Nội quy hồ bơi B2",
        body="## Điều 1. Giờ mở cửa\nHồ bơi Tòa B2 mở cửa từ 06:00 đến 21:00 hằng ngày.",
        version=1,
        publish_at=datetime.now(UTC) - timedelta(days=1),
        starts_at=datetime.now(UTC) - timedelta(days=1),
    )
    monkeypatch.setattr(wf.assistant_knowledge, "approved_guides", lambda session, context, unit_id: [guide])
    monkeypatch.setattr(wf.grounded_assistant, "retrieve", lambda *args, **kwargs: [])
    bundle = wf.WorkerBundle()
    wf._worker_policy_rag(
        session=MagicMock(),
        context=MagicMock(),
        unit_id=None,
        focused_query="Kiểm tra công nợ, bưu phẩm chờ nhận và giờ mở cửa hồ bơi",
        bundle=bundle,
    )
    assert any("06:00" in fact for fact in bundle.facts)
    assert len(bundle.citations) == 1
    assert bundle.citations[0].title == "Nội quy hồ bơi B2"


@pytest.mark.integration
@pytest.mark.skipif(
    os.getenv("GREENCITY_ISOLATED_SECURITY_TESTS") != "1",
    reason="Chạy trên cụm PostgreSQL cô lập qua scripts/test_isolated.py",
)
def test_workflow_pg_integration_rbac_billing_parcels_rag_and_action_proposal():
    settings = Settings()
    database = Database(settings)
    now = datetime.now(UTC)

    try:
        with database.get_session() as session:
            tenant = Tenant(name=f"Tenant WF {uuid4().hex[:6]}")
            session.add(tenant)
            session.flush()

            site = Site(
                tenant_id=tenant.id,
                code=f"WF-{uuid4().hex[:6].upper()}",
                name="GreenCity Workflow",
                address="1 Workflow Blvd",
            )
            session.add(site)
            session.flush()

            building_a = Building(site_id=site.id, code="B2", name="Tòa B2")
            building_b = Building(site_id=site.id, code="A1", name="Tòa A1")
            session.add_all([building_a, building_b])
            session.flush()

            unit_a = Unit(building_id=building_a.id, unit_number="B2-1205", floor=12, status="occupied", area_m2=75)
            unit_b = Unit(building_id=building_b.id, unit_number="A1-0909", floor=9, status="occupied", area_m2=80)
            session.add_all([unit_a, unit_b])
            session.flush()

            person_a = Person(
                tenant_id=tenant.id, full_name="Resident A",
                phone_masked="***1111", email_masked="a***@example.com",
            )
            person_b = Person(
                tenant_id=tenant.id, full_name="Resident B",
                phone_masked="***2222", email_masked="b***@example.com",
            )
            session.add_all([person_a, person_b])
            session.flush()

            res_a = Account(
                tenant_id=tenant.id, username=f"wf_res_a_{uuid4().hex[:6]}",
                hashed_password=hash_password("WorkflowPass!123"), full_name="Resident A",
                person_id=person_a.id,
            )
            cskh_a = Account(
                tenant_id=tenant.id, username=f"wf_cskh_a_{uuid4().hex[:6]}",
                hashed_password=hash_password("WorkflowPass!123"), full_name="CSKH A",
            )
            session.add_all([res_a, cskh_a])
            session.flush()

            session.add_all([
                AccountRole(account_id=res_a.id, role="resident", site_id=site.id),
                AccountRole(account_id=cskh_a.id, role="cskh", site_id=site.id, building_id=building_a.id),
                UnitPersonRelationship(
                    tenant_id=tenant.id, site_id=site.id, building_id=building_a.id,
                    unit_id=unit_a.id, person_id=person_a.id,
                    relationship_type="owner", ownership_ratio=Decimal("1.0000"),
                    valid_from=now.date() - timedelta(days=30),
                ),
                UnitPersonRelationship(
                    tenant_id=tenant.id, site_id=site.id, building_id=building_b.id,
                    unit_id=unit_b.id, person_id=person_b.id,
                    relationship_type="owner", ownership_ratio=Decimal("1.0000"),
                    valid_from=now.date() - timedelta(days=30),
                ),
            ])

            # Seed Billing for Unit A (balance 1,250,000 VND) and Unit B (balance 9,990,000 VND)
            for bld, unt, inv_no, amt in (
                (building_a, unit_a, f"INV-A-{uuid4().hex[:4]}", 1250000),
                (building_b, unit_b, f"INV-B-{uuid4().hex[:4]}", 9990000),
            ):
                bacc = BillingAccount(
                    tenant_id=tenant.id, site_id=site.id, building_id=bld.id, unit_id=unt.id,
                    account_number=f"BA-{unt.unit_number}", status="ACTIVE",
                    opened_on=date.today() - timedelta(days=60),
                )
                policy = FeePolicy(
                    tenant_id=tenant.id, site_id=site.id, building_id=bld.id,
                    code=f"MGMT-{bld.code}", name="Phí quản lý",
                )
                period = AccountingPeriod(
                    tenant_id=tenant.id, site_id=site.id, building_id=bld.id,
                    period_key="2026-12", period_start=date(2026, 12, 1), period_end=date(2026, 12, 31),
                )
                session.add_all([bacc, policy, period])
                session.flush()
                pv = FeePolicyVersion(
                    tenant_id=tenant.id, site_id=site.id, building_id=bld.id, fee_policy_id=policy.id,
                    version_number=1, effective_from=date(2026, 1, 1), unit_rate_vnd=amt,
                )
                session.add(pv)
                session.flush()
                run = BillingRun(
                    tenant_id=tenant.id, site_id=site.id, building_id=bld.id,
                    accounting_period_id=period.id, fee_policy_version_id=pv.id,
                    run_key=f"RUN-{bld.code}-{uuid4().hex[:4]}", status="POSTED",
                )
                session.add(run)
                session.flush()
                inv = BillingInvoice(
                    tenant_id=tenant.id, site_id=site.id, building_id=bld.id,
                    billing_account_id=bacc.id, billing_run_id=run.id, accounting_period_id=period.id,
                    invoice_number=inv_no, status="ISSUED", issued_on=date(2026, 12, 1),
                    due_on=date(2026, 12, 15), total_vnd=amt, outstanding_vnd=amt,
                )
                session.add(inv)
                session.flush()
                session.add(
                    ArLedgerEntry(
                        tenant_id=tenant.id, site_id=site.id, building_id=bld.id,
                        billing_account_id=bacc.id, accounting_period_id=period.id,
                        entry_type="INVOICE_ISSUED", source_type="INVOICE", source_id=inv.id,
                        debit_vnd=amt, credit_vnd=0, effective_at=now - timedelta(hours=1),
                    )
                )

            secret_pin_hash = "hashed_pin_" + secrets.token_hex(20)
            session.add_all([
                Parcel(
                    tenant_id=tenant.id, site_id=site.id, building_id=building_a.id, unit_id=unit_a.id,
                    parcel_code="PKG-B2-001", carrier_reference="GHN-123",
                    recipient_name_snapshot="Resident A", storage_location="Tủ Kệ A1",
                    pin_hash=secret_pin_hash, status="READY_FOR_PICKUP", received_at=now - timedelta(hours=2),
                    created_by_id=cskh_a.id, updated_by_id=cskh_a.id,
                ),
                Parcel(
                    tenant_id=tenant.id, site_id=site.id, building_id=building_b.id, unit_id=unit_b.id,
                    parcel_code="PKG-OTHER-UNIT-999", carrier_reference="VNPOST-999",
                    recipient_name_snapshot="Resident B", storage_location="Tủ Kệ B9",
                    pin_hash=secret_pin_hash, status="READY_FOR_PICKUP", received_at=now - timedelta(hours=2),
                    created_by_id=cskh_a.id, updated_by_id=cskh_a.id,
                ),
            ])

            session.add_all([
                PortalContent(
                    tenant_id=tenant.id, site_id=site.id, building_id=building_a.id, unit_id=None,
                    account_id=cskh_a.id, approved_by_id=cskh_a.id, kind="GUIDE",
                    title="Nội quy hồ bơi B2",
                    body="## Điều 1. Giờ mở cửa\nHồ bơi Tòa B2 mở cửa từ 06:00 đến 21:00 hằng ngày.",
                    status="PUBLISHED", publish_at=now - timedelta(days=2),
                    starts_at=now - timedelta(days=2), policy={"assistant_knowledge": True},
                ),
                PortalContent(
                    tenant_id=tenant.id, site_id=site.id, building_id=building_b.id, unit_id=None,
                    account_id=cskh_a.id, approved_by_id=cskh_a.id, kind="GUIDE",
                    title="Nội quy bí mật A1",
                    body="## Điều 9\nHồ bơi Tòa A1 thu phí 777000 VND.",
                    status="PUBLISHED", publish_at=now - timedelta(days=2),
                    starts_at=now - timedelta(days=2), policy={"assistant_knowledge": True},
                ),
                ServiceCategory(
                    tenant_id=tenant.id, site_id=site.id, building_id=building_a.id,
                    code=f"ELEC-{uuid4().hex[:4]}", name="Điện chiếu sáng", sla_minutes=120,
                ),
            ])
            session.commit()

        runtime_settings = Settings(
            app_env="test",
            database_url=os.environ["DATABASE_URL"],
            secret_key=secrets.token_urlsafe(32),
            ai_workflow_agent_enabled=True,
        )
        app = create_app(runtime_settings, database)
        res_ctx = UserContext(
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
            resident_unit_ids=(unit_a.id,),
        )
        app.dependency_overrides[get_current_user_context] = lambda: res_ctx

        with TestClient(app) as client:
            app.state.local_assistant_client = None

            opts = client.get("/api/v1/portal/assistant/options")
            assert opts.status_code == 200
            assert opts.json()["workflow_enabled"] is True

            # 1. Compound read-only query: billing + parcels + policy RAG
            res = client.post(
                "/api/v1/portal/assistant/workflow",
                json={
                    "query": "Kiểm tra công nợ, bưu phẩm chờ nhận và giờ mở cửa hồ bơi",
                    "unit_id": str(unit_a.id),
                },
            )
            assert res.status_code == 200, res.text
            body = res.json()
            assert "1.250.000" in body["reply"]
            assert "PKG-B2-001" in body["reply"]
            assert "06:00" in body["reply"]
            assert "9990000" not in body["reply"]
            assert "PKG-OTHER-UNIT-999" not in body["reply"]
            assert "777000" not in body["reply"]
            assert secret_pin_hash not in res.text
            assert body["evaluation"]["verified_facts"] is True

            # 2. Cross-unit isolation check: passing unit_b returns 404 ERR-SCOPE-NOTFOUND
            cross = client.post(
                "/api/v1/portal/assistant/workflow",
                json={"query": "Kiểm tra công nợ căn hộ", "unit_id": str(unit_b.id)},
            )
            assert cross.status_code == 404
            assert cross.json()["error"]["code"] == "ERR-SCOPE-NOTFOUND"

            # 3. Human-in-the-Loop Action Proposal inserts 0 DB rows into ServiceRequest
            action_res = client.post(
                "/api/v1/portal/assistant/workflow",
                json={"query": "Đèn hành lang trước căn B2-1205 bị hỏng, báo kỹ thuật giúp tôi"},
            )
            assert action_res.status_code == 200, action_res.text
            action_body = action_res.json()
            assert action_body["proposed_action"]["kind"] == "CREATE_SERVICE_REQUEST"
            assert action_body["proposed_action"]["requires_confirmation"] is True
            assert UUID(action_body["proposed_action"]["unit_id"]) == unit_a.id

            with database.get_session() as session:
                created_count = session.scalar(
                    select(func.count()).select_from(ServiceRequest).where(ServiceRequest.unit_id == unit_a.id)
                )
                assert created_count == 0
    finally:
        database.close()
