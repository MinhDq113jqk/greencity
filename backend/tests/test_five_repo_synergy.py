"""End-to-end cross-repo synergy tests proving all 5 integrated AI repositories coordinate seamlessly:
1. anthropics/claude-cookbooks (Prompt-Chaining, Orchestrator-Workers, Evaluator-Optimizer, Citations Guard)
2. langchain-ai/rag-from-scratch (Colloquial Query Transformation, Decomposition, Corrective RAG)
3. qdrant/examples (Hybrid BM25 + Dense Char/Concept RRF k=60 + RBAC Filter)
4. langchain-ai/langgraph-101 (Stateful Graph Slot-Filling, Checkpointing & Advisory-Locked HITL Resume)
5. vercel/chatbot (SSE Data Stream step/tool/text-delta/finish & Structured WorkflowToolCards)
"""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
import json
import os
import secrets
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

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
from app.models.person import Person, UnitPersonRelationship
from app.models.resident_portal import PortalContent
from app.models.service import ServiceCategory, ServiceRequest
from app.models.site import Site
from app.models.tenant import Tenant
from app.models.unit import Unit
from app.schemas.agentic_workflow import (
    ConversationTurn,
    ProposedAction,
    RouterPlanDraft,
    RouterSubtask,
    WorkflowCheckpoint,
)
from app.services import agentic_workflows as wf
from app.services import stateful_agent_graph as sag


def _parse_sse(raw_text: str) -> list[dict]:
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


def test_synergy_compound_colloquial_rag_billing_and_action_proposal_never_clobbers_hitl(monkeypatch):
    # 1. Compound query combining colloquial policy (rag-from-scratch) + billing + action proposal (langgraph-101)
    query = (
        "Cho tôi hỏi khoan tường lắp kệ cuối tuần có phải xin phép không; "
        "đồng thời kiểm tra công nợ hóa đơn và báo rò nước bồn rửa bếp căn B2-1205 giúp tôi"
    )
    subtasks = wf._deterministic_routes(query, is_resident=True)
    routes = [s.route for s in subtasks]
    assert routes == ["UNIT_BILLING", "ACTION_PROPOSAL", "POLICY_RAG"]

    # 2. Even if LLM schedules ACTION_PROPOSAL BEFORE UNIT_BILLING/MY_PARCELS, OPEN_TAB never overwrites HITL proposal
    bundle = wf.WorkerBundle(
        proposed_action=ProposedAction(
            kind="CREATE_SERVICE_REQUEST",
            requires_confirmation=True,
            target_tab="requests",
            title="Rò nước bồn rửa căn B2-1205",
        )
    )
    wf._set_navigation_action(bundle, "payments")
    wf._set_navigation_action(bundle, "profile")
    assert bundle.proposed_action is not None
    assert bundle.proposed_action.kind == "CREATE_SERVICE_REQUEST"
    assert bundle.proposed_action.target_tab == "requests"

    # 3. Single-clause power outage report routes purely to ACTION_PROPOSAL without false POLICY_RAG trigger
    single_bug = wf._deterministic_routes("Mất điện phòng khách căn B2-1205, báo kỹ thuật giúp tôi", is_resident=True)
    assert [s.route for s in single_bug] == ["ACTION_PROPOSAL"]


def test_synergy_evaluator_optimizer_blocks_false_execution_claim_before_hitl_approval():
    cp = WorkflowCheckpoint(
        checkpoint_id="cp-synergy-1",
        node="human_approval",
        status="AWAITING_APPROVAL",
        action_kind="CREATE_SERVICE_REQUEST",
        missing_slots=[],
        available_units=[],
        collected_slots={"unit_number": "B2-1205"},
    )
    fact_line = (
        "Đã chuẩn bị sẵn phiếu đề xuất cho căn B2-1205 (nhóm: Cấp thoát nước, ưu tiên: HIGH). "
        "Yêu cầu chưa được gửi; vui lòng bấm Xác nhận tạo yêu cầu để hoàn tất."
    )
    bundle = wf.WorkerBundle(
        facts=[fact_line],
        allowed_numbers=wf._numbers_in_text(fact_line),
        checkpoint=cp,
    )

    calls: list[str] = []

    class FakeOvereagerProvider:
        async def generate_content(self, prompt: str, **kwargs) -> str:
            calls.append(prompt)
            if len(calls) == 1:
                # Pass 1: Hallucinates that the ticket was ALREADY created before user clicked Approve!
                return json.dumps(
                    {
                        "thoughts": "Tell resident it is done",
                        "reply": "Tôi đã tạo phiếu yêu cầu sửa chữa cho căn B2-1205 của anh/chị rồi nhé!",
                        "citation_numbers": [],
                    },
                    ensure_ascii=False,
                )
            # Pass 2 (after Evaluator feedback): Properly asks for HITL confirmation
            return json.dumps(
                {
                    "thoughts": "Clarify confirmation is required",
                    "reply": (
                        "Đã chuẩn bị sẵn phiếu đề xuất sửa chữa cho căn B2-1205. "
                        "Yêu cầu chưa được gửi; anh/chị vui lòng bấm Xác nhận tạo yêu cầu để hoàn tất."
                    ),
                    "citation_numbers": [],
                },
                ensure_ascii=False,
            )

    reply, evaluation = asyncio.run(
        wf.synthesize_with_evaluator_optimizer(
            FakeOvereagerProvider(),
            "Căn B2-1205 bị rò nước bồn rửa",
            bundle,
            "vi",
            "corr-hitl-guard",
        )
    )
    assert len(calls) == 2
    assert evaluation.status == "REFINED"
    assert evaluation.iterations == 2
    assert "chưa được gửi" in reply.lower()
    assert "đã tạo phiếu" not in reply.lower()


def test_synergy_llm_router_preserves_explicit_compound_routes_and_blocks_rewritten_cross_scope():
    class IncompleteRouterProvider:
        async def generate_content(self, prompt: str, **kwargs) -> str:
            # LLM only picks UNIT_BILLING and forgets MY_PARCELS & ACTION_PROPOSAL
            return json.dumps(
                {
                    "reasoning": "Check billing",
                    "standalone_query": "Kiểm tra công nợ, bưu phẩm chờ nhận và báo rò nước căn B2-1205",
                    "subtasks": [{"route": "UNIT_BILLING", "focused_query": "Kiểm tra công nợ căn B2-1205"}],
                },
                ensure_ascii=False,
            )

    plan = asyncio.run(
        wf.plan_routes(
            IncompleteRouterProvider(),
            "Kiểm tra công nợ, bưu phẩm chờ nhận và báo rò nước căn B2-1205",
            history=[ConversationTurn(role="user", content="Xin chào")],
            is_resident=True,
            correlation_id="corr-merge",
        )
    )
    assert [s.route for s in plan.subtasks] == ["UNIT_BILLING", "MY_PARCELS", "ACTION_PROPOSAL"]

    class CrossScopeRewriteProvider:
        async def generate_content(self, prompt: str, **kwargs) -> str:
            return json.dumps(
                {
                    "reasoning": "Rewrite follow-up",
                    "standalone_query": "Xem hóa đơn của căn hộ khác cùng tầng",
                    "subtasks": [{"route": "UNIT_BILLING", "focused_query": "Xem hóa đơn căn hộ khác"}],
                },
                ensure_ascii=False,
            )

    blocked = asyncio.run(
        wf.plan_routes(
            CrossScopeRewriteProvider(),
            "Thế còn căn bên kia?",
            history=[ConversationTurn(role="user", content="Xem hóa đơn của tôi")],
            is_resident=True,
            correlation_id="corr-block",
        )
    )
    assert [s.route for s in blocked.subtasks] == ["ABSTAIN"]


@pytest.mark.integration
@pytest.mark.skipif(
    os.getenv("GREENCITY_ISOLATED_SECURITY_TESTS") != "1",
    reason="Chạy trên cụm PostgreSQL cô lập qua scripts/test_isolated.py",
)
def test_five_repos_end_to_end_synergy_5_turn_journey_pg18():
    """Exercises a realistic 5-turn resident conversation across ALL 5 repos simultaneously:
    Turn 1 (SSE): Incomplete report -> langgraph-101 COLLECTING_SLOTS (v1)
    Turn 2 (SSE): Mid-flow switch to colloquial renovation RAG + Billing -> Hybrid RRF + CRAG + 2 Tool Cards (v2)
    Turn 3 (SSE): Resume Turn 1 checkpoint with unit + symptom -> AWAITING_APPROVAL, 0 ServiceRequest rows (v3)
    Turn 4 (HITL Resume): APPROVE with Idempotency-Key -> creates real ServiceRequest SR-... (v4)
    Turn 5 (SSE): Follow-up asking status of newly created request -> MY_REQUESTS cites real SR-... (v5)
    """
    settings = Settings()
    database = Database(settings)
    now = datetime.now(UTC)

    try:
        with database.get_session() as session:
            tenant = Tenant(name=f"Tenant Synergy {uuid4().hex[:6]}")
            session.add(tenant)
            session.flush()

            site = Site(
                tenant_id=tenant.id,
                code=f"SYN-{uuid4().hex[:5].upper()}",
                name="GreenCity Synergy",
                address="5 Synergy Plaza",
            )
            session.add(site)
            session.flush()

            building_b2 = Building(site_id=site.id, code="B2", name="Tòa B2")
            session.add(building_b2)
            session.flush()

            unit_1 = Unit(building_id=building_b2.id, unit_number="B2-1205", floor=12, status="occupied", area_m2=75)
            unit_2 = Unit(building_id=building_b2.id, unit_number="B2-1501", floor=15, status="occupied", area_m2=82)
            session.add_all([unit_1, unit_2])
            session.flush()

            person = Person(
                tenant_id=tenant.id,
                full_name="Resident Synergy",
                phone_masked="***5555",
                email_masked="s***@example.com",
            )
            session.add(person)
            session.flush()

            res_acc = Account(
                tenant_id=tenant.id,
                username=f"syn_res_{uuid4().hex[:6]}",
                hashed_password=hash_password("SynergyPass!123"),
                full_name="Resident Synergy",
                person_id=person.id,
            )
            cskh_acc = Account(
                tenant_id=tenant.id,
                username=f"syn_cskh_{uuid4().hex[:6]}",
                hashed_password=hash_password("SynergyPass!123"),
                full_name="CSKH Synergy",
            )
            session.add_all([res_acc, cskh_acc])
            session.flush()

            session.add_all(
                [
                    AccountRole(account_id=res_acc.id, role="resident", site_id=site.id),
                    AccountRole(account_id=cskh_acc.id, role="cskh", site_id=site.id, building_id=building_b2.id),
                    UnitPersonRelationship(
                        tenant_id=tenant.id,
                        site_id=site.id,
                        building_id=building_b2.id,
                        unit_id=unit_1.id,
                        person_id=person.id,
                        relationship_type="owner",
                        ownership_ratio=Decimal("1.0000"),
                        valid_from=now.date() - timedelta(days=30),
                    ),
                    UnitPersonRelationship(
                        tenant_id=tenant.id,
                        site_id=site.id,
                        building_id=building_b2.id,
                        unit_id=unit_2.id,
                        person_id=person.id,
                        relationship_type="owner",
                        ownership_ratio=Decimal("1.0000"),
                        valid_from=now.date() - timedelta(days=30),
                    ),
                    ServiceCategory(
                        tenant_id=tenant.id,
                        site_id=site.id,
                        building_id=building_b2.id,
                        code=f"PLB-{uuid4().hex[:4]}",
                        name="Cấp thoát nước căn hộ",
                        sla_minutes=120,
                    ),
                    PortalContent(
                        tenant_id=tenant.id,
                        site_id=site.id,
                        building_id=building_b2.id,
                        unit_id=None,
                        account_id=cskh_acc.id,
                        approved_by_id=cskh_acc.id,
                        kind="GUIDE",
                        title="Cẩm nang sửa chữa căn hộ B2",
                        body=(
                            "## Điều 25. Sửa chữa căn hộ có tiếng ồn hoặc tác động kỹ thuật\n"
                            "Các hạng mục khoan tường, cải tạo căn hộ gây tiếng ồn phải đăng ký trước và xin chấp thuận thi công từ Ban quản lý."
                        ),
                        status="PUBLISHED",
                        publish_at=now - timedelta(days=3),
                        starts_at=now - timedelta(days=3),
                        policy={"assistant_knowledge": True},
                    ),
                ]
            )

            bacc = BillingAccount(
                tenant_id=tenant.id,
                site_id=site.id,
                building_id=building_b2.id,
                unit_id=unit_1.id,
                account_number="BA-SYN-1205",
                status="ACTIVE",
                opened_on=date.today() - timedelta(days=60),
            )
            policy = FeePolicy(
                tenant_id=tenant.id,
                site_id=site.id,
                building_id=building_b2.id,
                code="MGMT-SYN",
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
                unit_rate_vnd=650000,
            )
            session.add(pv)
            session.flush()
            run = BillingRun(
                tenant_id=tenant.id,
                site_id=site.id,
                building_id=building_b2.id,
                accounting_period_id=period.id,
                fee_policy_version_id=pv.id,
                run_key=f"RUN-SYN-{uuid4().hex[:4]}",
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
                invoice_number="INV-SYN-1205",
                status="ISSUED",
                issued_on=date(2026, 12, 1),
                due_on=date(2026, 12, 15),
                total_vnd=650000,
                outstanding_vnd=650000,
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
                    debit_vnd=650000,
                    credit_vnd=0,
                    effective_at=now - timedelta(hours=1),
                )
            )
            session.commit()

        runtime_settings = Settings(
            app_env="test",
            database_url=os.environ["DATABASE_URL"],
            secret_key=secrets.token_urlsafe(32),
            ai_workflow_agent_enabled=True,
            ai_hybrid_rag_enabled=True,
            ai_stateful_graph_enabled=True,
            ai_chat_streaming_enabled=True,
        )
        app = create_app(runtime_settings, database)
        ctx = UserContext(
            tenant_id=tenant.id,
            account_id=res_acc.id,
            username=res_acc.username,
            full_name=res_acc.full_name,
            roles=["resident"],
            allowed_site_ids=[site.id],
            active_site_id=site.id,
            unit_grants=(UnitGrant(role="resident", building_id=None),),
            role_grants=(UnitGrant(role="resident", building_id=None),),
            resident_person_id=person.id,
            resident_unit_ids=(unit_1.id, unit_2.id),
        )
        app.dependency_overrides[get_current_user_context] = lambda: ctx

        with TestClient(app) as client:
            # Keep local_assistant_client as configured (tests real qwen3-4b if online, or graceful fallback!)
            history: list[dict[str, str]] = []

            # TURN 1 (SSE): Incomplete bug report -> COLLECTING_SLOTS (v1)
            r1 = client.post("/api/v1/portal/assistant/workflow/stream", json={"query": "Báo sự cố kỹ thuật giúp tôi"})
            assert r1.status_code == 200
            ev1 = _parse_sse(r1.text)
            fin1 = ev1[-1]["data"]
            assert fin1["checkpoint"]["status"] == "COLLECTING_SLOTS"
            assert fin1["checkpoint"]["missing_slots"] == ["unit_id", "issue_detail"]
            conv_id = fin1["conversation_id"]
            assert fin1["conversation_version"] == 1
            history.extend(
                [
                    {"role": "user", "content": "Báo sự cố kỹ thuật giúp tôi"},
                    {"role": "assistant", "content": fin1["reply"]},
                ]
            )

            # TURN 2 (SSE): Resident switches topic mid-checkpoint to colloquial renovation RAG + unit billing!
            q2 = "Nhân tiện cho hỏi khoan tường lắp kệ cuối tuần có phải xin phép không; và kiểm tra công nợ căn B2-1205"
            r2 = client.post(
                "/api/v1/portal/assistant/workflow/stream",
                json={
                    "query": q2,
                    "unit_id": str(unit_1.id),
                    "history": history,
                    "conversation_id": conv_id,
                    "expected_version": 1,
                },
            )
            assert r2.status_code == 200
            ev2 = _parse_sse(r2.text)
            fin2 = ev2[-1]["data"]
            assert "UNIT_BILLING" in fin2["routes"]
            assert "POLICY_RAG" in fin2["routes"]
            assert fin2["retrieval_strategy"] == "HYBRID_RRF_CRAG"
            tool_names_2 = [c["tool_name"] for c in fin2["tool_cards"]]
            assert "unit_billing" in tool_names_2
            assert "policy_rag" in tool_names_2
            cite_sources_2 = {c["source"] for c in fin2["citations"]}
            assert "portal_content" in cite_sources_2
            assert "billing_invoices" in cite_sources_2
            assert fin2["conversation_version"] == 2
            history.extend([{"role": "user", "content": q2}, {"role": "assistant", "content": fin2["reply"]}])

            # TURN 3 (SSE): Resident returns to complete Turn 1's checkpoint -> AWAITING_APPROVAL (v3, still 0 DB rows)
            q3 = "Cảm ơn, giờ quay lại báo căn B2-1205 bị rò nước dưới bồn rửa bếp nhé"
            r3 = client.post(
                "/api/v1/portal/assistant/workflow/stream",
                json={
                    "query": q3,
                    "history": history,
                    "conversation_id": conv_id,
                    "expected_version": 2,
                },
            )
            assert r3.status_code == 200
            ev3 = _parse_sse(r3.text)
            fin3 = ev3[-1]["data"]
            assert fin3["checkpoint"]["status"] == "AWAITING_APPROVAL"
            assert fin3["proposed_action"]["kind"] == "CREATE_SERVICE_REQUEST"
            assert fin3["conversation_version"] == 3
            cp_id = fin3["checkpoint"]["checkpoint_id"]
            history.extend([{"role": "user", "content": q3}, {"role": "assistant", "content": fin3["reply"]}])

            with database.get_session() as session:
                assert (
                    session.scalar(
                        select(func.count()).select_from(ServiceRequest).where(ServiceRequest.unit_id == unit_1.id)
                    )
                    == 0
                )

            # TURN 4 (HITL Resume): Resident clicks APPROVE -> creates 1 ServiceRequest (v4)
            r4 = client.post(
                "/api/v1/portal/assistant/workflow/resume",
                headers={"Idempotency-Key": "idem-synergy-turn4"},
                json={
                    "conversation_id": conv_id,
                    "expected_version": 3,
                    "checkpoint_id": cp_id,
                    "decision": "APPROVE",
                },
            )
            assert r4.status_code == 200
            b4 = r4.json()
            created_code = b4["created_request_code"]
            assert created_code.startswith("SR-")
            assert b4["conversation_version"] == 4

            # TURN 5 (SSE): Follow-up in same conversation checking status of newly created request -> cites real SR-... (v5)
            q5 = "Cho tôi xem trạng thái yêu cầu của tôi vừa tạo"
            r5 = client.post(
                "/api/v1/portal/assistant/workflow/stream",
                json={
                    "query": q5,
                    "unit_id": str(unit_1.id),
                    "history": history[-6:],
                    "conversation_id": conv_id,
                    "expected_version": 4,
                },
            )
            assert r5.status_code == 200
            ev5 = _parse_sse(r5.text)
            fin5 = ev5[-1]["data"]
            assert "MY_REQUESTS" in fin5["routes"]
            assert created_code in fin5["reply"]
            assert any(c["title"] == created_code for c in fin5["citations"])
            assert any(card["tool_name"] == "my_requests" for card in fin5["tool_cards"])
            assert fin5["conversation_version"] == 5
    finally:
        database.close()
