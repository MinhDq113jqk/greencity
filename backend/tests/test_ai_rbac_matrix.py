"""Comprehensive 9-role RBAC & scope isolation matrix across all GreenCity AI positions (AI-01..AI-12 + 5 Repos)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
import os
import secrets
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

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
from app.models.resident_portal import PortalContent, PortalDossier, ResidentDelegation
from app.models.service import ServiceCategory, ServiceRequest
from app.models.site import Site
from app.models.tenant import Tenant
from app.models.unit import Unit
from app.services import agentic_workflows as wf
from app.services import stateful_agent_graph as sag

ALL_NINE_ROLES = (
    "resident",
    "admin",
    "director",
    "cskh",
    "accountant",
    "technical_lead",
    "technician",
    "cleaning",
    "security",
)
ALL_ELEVEN_ROLES = (
    *ALL_NINE_ROLES,
    "commercial_manager",
    "merchant",
)


def _offline_settings() -> Settings:
    return Settings(
        _env_file=None,
        app_env="test",
        database_url="postgresql://fixture@db.invalid/fixture",
        secret_key=secrets.token_urlsafe(32),
        assistant_enabled=True,
        assistant_triage_enabled=True,
        assistant_copilot_enabled=True,
        assistant_knowledge_enabled=True,
        ai_translation_enabled=True,
        ai_workflow_agent_enabled=True,
        ai_stateful_graph_enabled=True,
        ai_chat_streaming_enabled=True,
        ai_hybrid_rag_enabled=True,
        ai_dispatch_enabled=True,
        ai_predictive_maint_enabled=True,
        ai_parcel_ocr_enabled=True,
        ai_dossier_ocr_enabled=True,
        ai_meter_ocr_enabled=True,
        ai_payment_match_enabled=True,
        ai_anomaly_enabled=True,
        ai_executive_brief_enabled=True,
        ai_community_summary_enabled=True,
        ai_security_handoff_enabled=True,
    )


def _make_ctx(roles: list[str], site_id: UUID, building_id: UUID | None = None) -> UserContext:
    grants = tuple(
        UnitGrant(
            role=r,
            building_id=None
            if r in {"admin", "director", "commercial_manager", "accountant", "resident"}
            else (building_id or uuid4()),
        )
        for r in roles
    )
    return UserContext(
        account_id=uuid4(),
        tenant_id=uuid4(),
        username=f"user_{'_'.join(roles) or 'none'}",
        full_name="RBAC Tester",
        roles=list(roles),
        active_site_id=site_id,
        allowed_site_ids=[site_id],
        unit_grants=grants,
        role_grants=grants,
        resident_person_id=uuid4() if "resident" in roles else None,
        resident_unit_ids=(),
    )


def test_unauthenticated_and_zero_role_rejected_across_all_ai_endpoints():
    site_id = uuid4()
    sample_id = str(uuid4())
    endpoints = [
        ("GET", "/api/v1/ai/translate/options", None, None),
        ("POST", "/api/v1/ai/translate/preview", {"text": "Xin chào", "target_language": "en"}, None),
        ("POST", "/api/v1/ai/translate/record", {"resource_type": "PORTAL_CONTENT", "resource_id": sample_id}, None),
        ("POST", "/api/v1/assistant/chat", {"message": "Hướng dẫn sử dụng"}, None),
        ("POST", f"/api/v1/assistant/service-requests/{sample_id}/triage-suggestion", {"expected_version": 1}, None),
        ("POST", f"/api/v1/assistant/service-requests/{sample_id}/cskh-copilot", {"expected_version": 1}, None),
        ("GET", "/api/v1/portal/assistant/options", None, None),
        ("GET", "/api/v1/portal/assistant/conversations", None, None),
        ("GET", f"/api/v1/portal/assistant/sources/portal-content/{sample_id}", None, None),
        ("POST", "/api/v1/portal/assistant/knowledge", {"query": "Hồ bơi mở cửa mấy giờ?"}, None),
        ("POST", "/api/v1/portal/assistant/workflow", {"query": "Hồ bơi mở cửa mấy giờ?"}, None),
        ("POST", "/api/v1/portal/assistant/workflow/stream", {"query": "Hồ bơi mở cửa mấy giờ?"}, None),
        (
            "POST",
            "/api/v1/portal/assistant/workflow/resume",
            {"conversation_id": sample_id, "expected_version": 1, "checkpoint_id": "cp-1", "decision": "APPROVE"},
            {"Idempotency-Key": "idem-rbac-zero"},
        ),
        ("GET", "/api/v1/portal/assistant/knowledge-admin/governance", None, None),
        ("POST", "/api/v1/portal/assistant/knowledge-admin/upload", None, {"Idempotency-Key": "idem-rbac-up"}),
        ("POST", "/api/v1/portal/assistant/knowledge-admin/preview", {"draft_body": "Nội quy thử nghiệm"}, None),
        ("GET", f"/api/v1/portal/assistant/knowledge-admin/versions/{sample_id}", None, None),
        ("POST", f"/api/v1/portal/assistant/knowledge-admin/sync/{sample_id}", None, None),
        ("POST", "/api/v1/portal/assistant/knowledge-admin/reindex-all", None, None),
        (
            "POST",
            f"/api/v1/portal/assistant/knowledge-admin/unanswered/{sample_id}/resolve",
            {"action": "RESOLVE", "expected_version": 1},
            {"Idempotency-Key": "idem-rbac-unans"},
        ),
        ("GET", "/api/v1/portal/assistant/memories", None, None),
        (
            "POST",
            "/api/v1/portal/assistant/memories",
            {"memory_type": "LONG_TERM", "memory_key": "lang_pref", "memory_value": "Tiếng Việt", "user_consented": True},
            None,
        ),
        ("POST", "/api/v1/portal/assistant/memories/clear", {}, None),
        ("POST", f"/api/v1/portal/assistant/memories/{sample_id}/delete", None, None),
        ("GET", "/api/v1/portal/assistant/analytics-forecast", None, None),
        ("GET", "/api/v1/portal/assistant/quality-evaluation", None, None),
        ("POST", "/api/v1/portal/assistant/quality-evaluation/run", None, None),
        ("GET", "/api/v1/ai/staff/recommended-queue?role=technician", None, None),
        ("GET", f"/api/v1/ai/maintenance/risk-insights?building_id={sample_id}", None, None),
        ("GET", "/api/v1/ai/parcels/extract-label", None, None),
        ("GET", f"/api/v1/ai/dossiers/{sample_id}/preflight-check", None, None),
        ("GET", "/api/v1/ai/finance/unmatched-payments/options", None, None),
        ("GET", "/api/v1/ai/reports/executive-briefing", None, None),
        (
            "POST",
            "/api/v1/ai/security/shift-handoff-summary",
            {"shift_id": sample_id, "expected_version": 1},
            None,
        ),
        ("POST", f"/api/v1/commercial/businesses/{sample_id}/ai-copilot", None, None),
        ("POST", f"/api/v1/commercial/fitouts/{sample_id}/ai-copilot", None, None),
        ("GET", "/api/v1/commercial/amenity-proposals/ai-summary", None, None),
        ("GET", "/api/v1/resident/businesses/recommendations", None, None),
        (
            "POST",
            "/api/v1/resident/amenity-proposals/check-similar",
            {
                "unit_id": sample_id,
                "category": "CLINIC",
                "title": "Đề xuất nhà thuốc",
                "description": "Cần nhà thuốc mở cửa buổi tối cho cư dân.",
            },
            None,
        ),
    ]

    # 1. Unauthenticated -> 401 on 100% of AI endpoints
    unauth_app = create_app(_offline_settings(), MagicMock())
    with TestClient(unauth_app) as client:
        for method, path, body, headers in endpoints:
            res = client.request(method, path, json=body, headers=headers)
            assert res.status_code == 401, f"Expected 401 for unauth {method} {path}, got {res.status_code}"

    # 2. Authenticated account with 0 active roles (roles=[]) -> 403 ERR-FORBIDDEN on 100% of AI endpoints
    zero_role_app = create_app(_offline_settings(), MagicMock())
    zero_ctx = _make_ctx([], site_id)
    zero_role_app.dependency_overrides[get_current_user_context] = lambda: zero_ctx
    with TestClient(zero_role_app) as client:
        for method, path, body, headers in endpoints:
            res = client.request(method, path, json=body, headers=headers)
            assert res.status_code == 403, f"Expected 403 for zero-role {method} {path}, got {res.status_code}"
            assert res.json()["error"]["code"] == "ERR-FORBIDDEN"


def test_role_matrix_forbidden_across_specialized_ai_positions_ai03_to_ai12():
    site_id = uuid4()
    bld_id = uuid4()
    sample_id = str(uuid4())
    app = create_app(_offline_settings(), MagicMock())
    holder = {"ctx": _make_ctx(["resident"], site_id, bld_id)}
    app.dependency_overrides[get_current_user_context] = lambda: holder["ctx"]

    # Exact allowed roles per specialized AI endpoint
    matrix = [
        # AI-03 CSKH Co-pilot -> admin, director, cskh ONLY
        (
            "POST",
            f"/api/v1/assistant/service-requests/{sample_id}/cskh-copilot",
            {"expected_version": 1},
            {"admin", "director", "cskh"},
        ),
        # AI-04 Personal Shift Queue (role=technician) -> technician ONLY
        (
            "GET",
            "/api/v1/ai/staff/recommended-queue?role=technician",
            None,
            {"technician"},
        ),
        # AI-04 Personal Shift Queue (role=cleaning) -> cleaning ONLY
        (
            "GET",
            "/api/v1/ai/staff/recommended-queue?role=cleaning",
            None,
            {"cleaning"},
        ),
        # AI-04 Personal Shift Queue (role=security) -> security ONLY
        (
            "GET",
            "/api/v1/ai/staff/recommended-queue?role=security",
            None,
            {"security"},
        ),
        # AI-05 Triage Suggestion -> cskh ONLY
        (
            "POST",
            f"/api/v1/assistant/service-requests/{sample_id}/triage-suggestion",
            {"expected_version": 1},
            {"cskh"},
        ),
        # AI-06 Predictive Maintenance Risk -> admin, director, technical_lead ONLY
        (
            "GET",
            f"/api/v1/ai/maintenance/risk-insights?building_id={sample_id}",
            None,
            {"admin", "director", "technical_lead"},
        ),
        # AI-07 Parcel Label OCR -> admin, director, cskh, security ONLY
        (
            "GET",
            "/api/v1/ai/parcels/extract-label",
            None,
            {"admin", "director", "cskh", "security"},
        ),
        # AI-08 Lease Dossier Preflight -> admin, director, cskh ONLY
        (
            "GET",
            f"/api/v1/ai/dossiers/{sample_id}/preflight-check",
            None,
            {"admin", "director", "cskh"},
        ),
        # AI-10 Unmatched Payment Match -> admin, director, accountant ONLY
        (
            "GET",
            "/api/v1/ai/finance/unmatched-payments/options",
            None,
            {"admin", "director", "accountant"},
        ),
        # AI-12a Executive Briefing -> admin, director ONLY
        (
            "GET",
            "/api/v1/ai/reports/executive-briefing",
            None,
            {"admin", "director"},
        ),
        # AI-12c Security Shift Handoff -> security, director ONLY
        (
            "POST",
            "/api/v1/ai/security/shift-handoff-summary",
            {"shift_id": sample_id, "expected_version": 1},
            {"security", "director"},
        ),
        # Commercial AI-2 Business Dossier Copilot -> director, commercial_manager, technical_lead ONLY (no admin)
        (
            "POST",
            f"/api/v1/commercial/businesses/{sample_id}/ai-copilot",
            None,
            {"director", "commercial_manager", "technical_lead"},
        ),
        # Commercial AI-2 Fit-out Copilot -> director, commercial_manager, technical_lead ONLY (no admin)
        (
            "POST",
            f"/api/v1/commercial/fitouts/{sample_id}/ai-copilot",
            None,
            {"director", "commercial_manager", "technical_lead"},
        ),
        # Commercial AI-3 Privacy-Safe Demand Summary -> director, commercial_manager ONLY (no admin)
        (
            "GET",
            "/api/v1/commercial/amenity-proposals/ai-summary",
            None,
            {"director", "commercial_manager"},
        ),
        # Commercial AI-3 Resident Store Recommendations -> resident ONLY
        (
            "GET",
            "/api/v1/resident/businesses/recommendations",
            None,
            {"resident"},
        ),
        # Commercial AI-3 Resident Similar Amenity Check -> resident ONLY
        (
            "POST",
            "/api/v1/resident/amenity-proposals/check-similar",
            {
                "unit_id": sample_id,
                "category": "CLINIC",
                "title": "Đề xuất nhà thuốc",
                "description": "Cần nhà thuốc mở cửa buổi tối cho cư dân.",
            },
            {"resident"},
        ),
        (
            "GET",
            "/api/v1/portal/assistant/knowledge-admin/governance",
            None,
            {"admin", "director", "cskh", "commercial_manager", "technical_lead"},
        ),
        (
            "POST",
            "/api/v1/portal/assistant/knowledge-admin/preview",
            {"draft_body": "Nội quy thử nghiệm"},
            {"admin", "director", "cskh", "commercial_manager", "technical_lead"},
        ),
        (
            "GET",
            f"/api/v1/portal/assistant/knowledge-admin/versions/{sample_id}",
            None,
            {"admin", "director", "cskh", "commercial_manager", "technical_lead"},
        ),
        (
            "POST",
            f"/api/v1/portal/assistant/knowledge-admin/sync/{sample_id}",
            None,
            {"admin", "director", "cskh", "commercial_manager", "technical_lead"},
        ),
        (
            "POST",
            "/api/v1/portal/assistant/knowledge-admin/reindex-all",
            None,
            {"admin", "director"},
        ),
        (
            "GET",
            "/api/v1/portal/assistant/analytics-forecast",
            None,
            {"admin", "director", "accountant", "technical_lead", "cskh", "commercial_manager"},
        ),
        (
            "GET",
            "/api/v1/portal/assistant/quality-evaluation",
            None,
            {"admin", "director"},
        ),
        (
            "POST",
            "/api/v1/portal/assistant/quality-evaluation/run",
            None,
            {"admin", "director"},
        ),
    ]

    with TestClient(app) as client:
        for method, path, body, allowed_roles in matrix:
            denied_roles = [r for r in ALL_ELEVEN_ROLES if r not in allowed_roles]
            for role in denied_roles:
                holder["ctx"] = _make_ctx([role], site_id, bld_id)
                res = client.request(method, path, json=body)
                assert res.status_code == 403, f"Role '{role}' MUST be denied (403) on {method} {path}, got {res.status_code}"
                assert res.json()["error"]["code"] == "ERR-FORBIDDEN"

        idem_header_matrix = [
            (
                "POST",
                "/api/v1/portal/assistant/knowledge-admin/upload",
                None,
                {"admin", "director", "cskh", "commercial_manager", "technical_lead"},
            ),
            (
                "POST",
                f"/api/v1/portal/assistant/knowledge-admin/unanswered/{sample_id}/resolve",
                {"action": "RESOLVE", "expected_version": 1},
                {"admin", "director", "cskh", "commercial_manager", "technical_lead"},
            ),
        ]
        for method, path, body, allowed_roles in idem_header_matrix:
            denied_roles = [r for r in ALL_ELEVEN_ROLES if r not in allowed_roles]
            for role in denied_roles:
                holder["ctx"] = _make_ctx([role], site_id, bld_id)
                res = client.request(method, path, json=body, headers={"Idempotency-Key": f"idem-{role}"})
                assert res.status_code == 403, f"Role '{role}' MUST be denied (403) on {method} {path}, got {res.status_code}"
                assert res.json()["error"]["code"] == "ERR-FORBIDDEN"


def test_workflow_worker_rbac_staff_tabs_limited_resident_and_revoked_slot(monkeypatch):
    site_id = uuid4()
    bld_id = uuid4()

    # 1. Finance tab shortcut ONLY emitted for finance-authorized staff (director, accountant)
    for role in ("director", "accountant"):
        b = wf.WorkerBundle()
        wf._worker_unit_billing(MagicMock(), _make_ctx([role], site_id, bld_id), None, b)
        assert b.proposed_action is not None and b.proposed_action.target_tab == "finance"

    for non_fin_role in (
        "admin",
        "commercial_manager",
        "merchant",
        "cskh",
        "technical_lead",
        "technician",
        "cleaning",
        "security",
    ):
        b = wf.WorkerBundle()
        wf._worker_unit_billing(MagicMock(), _make_ctx([non_fin_role], site_id, bld_id), None, b)
        assert b.proposed_action is None
        assert any("không có quyền truy cập phân hệ Tài chính" in f for f in b.facts)

    # Merchant cannot pass unit_id into workflow or read resident AMENITY_PROPOSAL translations
    from app.core.exceptions import AppError
    from app.services import ai_translation as tr_svc

    mer_ctx = _make_ctx(["merchant"], site_id, bld_id)
    with pytest.raises(AppError) as exc_unit:
        wf._validate_unit_access(MagicMock(), mer_ctx, uuid4())
    assert exc_unit.value.status_code == 404

    with pytest.raises(AppError) as exc_prop:
        tr_svc.load_authorized_source(MagicMock(), mer_ctx, "AMENITY_PROPOSAL", uuid4(), None)
    assert exc_prop.value.status_code == 404

    # 2. Shift queue navigation tab maps strictly to each field worker's authorized workspace tab
    monkeypatch.setattr(
        wf.staff_dispatch_queue,
        "build_recommended_queue",
        lambda session, context, role, now, limit=5: SimpleNamespace(total=0, items=[]),
    )
    for role, expected_tab in (("technician", "tasks"), ("cleaning", "cleaning"), ("security", "security")):
        b = wf.WorkerBundle()
        wf._worker_shift_queue(MagicMock(), _make_ctx([role], site_id, bld_id), b)
        assert b.proposed_action is not None and b.proposed_action.target_tab == expected_tab

    # 3. Limited-access resident (has requests & profile, lacks finance & documents) denied billing & guides cleanly
    unit_lim = SimpleNamespace(id=uuid4(), unit_number="B2-0808", building_id=bld_id)
    limited_res_ctx = UserContext(
        account_id=uuid4(),
        tenant_id=uuid4(),
        username="res_limited",
        full_name="Limited Resident",
        roles=["resident"],
        active_site_id=site_id,
        allowed_site_ids=[site_id],
        unit_grants=(UnitGrant(role="resident", building_id=None),),
        role_grants=(UnitGrant(role="resident", building_id=None),),
        resident_person_id=uuid4(),
        resident_unit_ids=(unit_lim.id,),
        resident_limited_unit_ids=(unit_lim.id,),
    )
    assert limited_res_ctx.resident_units_for("finance") == ()
    assert limited_res_ctx.resident_units_for("documents") == ()
    assert limited_res_ctx.resident_units_for("requests") == (unit_lim.id,)

    b_fin = wf.WorkerBundle()
    wf._worker_unit_billing(MagicMock(), limited_res_ctx, unit_lim.id, b_fin)
    assert any("chưa được cấp quyền xem công nợ" in f for f in b_fin.facts)

    # 4. Revoked unit grant between Turn 1 and Turn 2 is immediately dropped from prior_slots
    u_active = SimpleNamespace(id=uuid4(), unit_number="B2-1205", building_id=bld_id)
    u_revoked = SimpleNamespace(id=uuid4(), unit_number="B2-9999", building_id=bld_id)

    monkeypatch.setattr(sag, "_authorized_request_units", lambda session, context: [u_active, u_revoked])
    res_ctx = UserContext(
        account_id=uuid4(),
        tenant_id=uuid4(),
        username="res_revoke",
        full_name="Revoke Tester",
        roles=["resident"],
        active_site_id=site_id,
        allowed_site_id_unused=None,  # ignored if not field
        allowed_site_ids=[site_id],
        unit_grants=(UnitGrant(role="resident", building_id=None),),
        role_grants=(UnitGrant(role="resident", building_id=None),),
        resident_person_id=uuid4(),
        resident_unit_ids=(u_active.id, u_revoked.id),
    ) if False else UserContext(
        account_id=uuid4(),
        tenant_id=uuid4(),
        username="res_revoke",
        full_name="Revoke Tester",
        roles=["resident"],
        active_site_id=site_id,
        allowed_site_ids=[site_id],
        unit_grants=(UnitGrant(role="resident", building_id=None),),
        role_grants=(UnitGrant(role="resident", building_id=None),),
        resident_person_id=uuid4(),
        resident_unit_ids=(u_active.id, u_revoked.id),
    )

    turn1 = sag.advance_action_graph(MagicMock(), res_ctx, query="Báo hỏng căn B2-9999", unit_id=None)
    assert turn1.checkpoint.collected_slots["unit_id"] == str(u_revoked.id)
    assert turn1.checkpoint.missing_slots == ["issue_detail"]

    # Now revoke u_revoked AND u_active before Turn 2 -> Turn 2 must NOT trust prior_slots["unit_id"]!
    monkeypatch.setattr(sag, "_authorized_request_units", lambda session, context: [])
    revoked_ctx = UserContext(
        account_id=res_ctx.account_id,
        tenant_id=res_ctx.tenant_id,
        username=res_ctx.username,
        full_name=res_ctx.full_name,
        roles=["resident"],
        active_site_id=site_id,
        allowed_site_ids=[site_id],
        unit_grants=(UnitGrant(role="resident", building_id=None),),
        role_grants=(UnitGrant(role="resident", building_id=None),),
        resident_person_id=res_ctx.resident_person_id,
        resident_unit_ids=(),
    )
    turn2 = sag.advance_action_graph(
        MagicMock(),
        revoked_ctx,
        query="Rò nước dưới bồn rửa bếp",
        unit_id=None,
        active_checkpoint=turn1.checkpoint,
    )
    assert turn2.checkpoint.status == "COLLECTING_SLOTS"
    assert "unit_id" in turn2.checkpoint.missing_slots
    assert turn2.proposed_action is None


@pytest.mark.integration
@pytest.mark.skipif(
    os.getenv("GREENCITY_ISOLATED_SECURITY_TESTS") != "1",
    reason="Chạy trên cụm PostgreSQL cô lập qua scripts/test_isolated.py",
)
def test_pg18_cross_building_staff_and_delegated_resident_ai_isolation():
    """Verify live PostgreSQL 18 scope enforcement across:
    1. Building-scoped CSKH (B2 only) denied on Building A1 triage, copilot, and workflow unit queries.
    2. Building-scoped Technical Lead (B2 only) denied on Building A1 maintenance risk & dispatch metrics.
    3. Delegated Resident with ONLY 'requests' permission (no 'finance', no 'documents') on B2-1205:
       - CAN propose & APPROVE a ServiceRequest on B2-1205,
       - CANNOT read B2-1205's 1,250,000 VND invoice balance, PKG-... parcel, or B2 guides!
    """
    settings = Settings()
    database = Database(settings)
    now = datetime.now(UTC)

    try:
        with database.get_session() as session:
            tenant = Tenant(name=f"Tenant RBAC {uuid4().hex[:6]}")
            session.add(tenant)
            session.flush()

            site = Site(
                tenant_id=tenant.id,
                code=f"RB-{uuid4().hex[:5].upper()}",
                name="GreenCity RBAC",
                address="1 Security Way",
            )
            session.add(site)
            session.flush()

            bld_b2 = Building(site_id=site.id, code="B2", name="Tòa B2")
            bld_a1 = Building(site_id=site.id, code="A1", name="Tòa A1")
            session.add_all([bld_b2, bld_a1])
            session.flush()

            unit_b2 = Unit(building_id=bld_b2.id, unit_number="B2-1205", floor=12, status="occupied", area_m2=75)
            unit_a1 = Unit(building_id=bld_a1.id, unit_number="A1-0505", floor=5, status="occupied", area_m2=80)
            session.add_all([unit_b2, unit_a1])
            session.flush()

            owner_person = Person(
                tenant_id=tenant.id, full_name="Owner B2", phone_masked="***1001", email_masked="o***@example.com"
            )
            delegate_person = Person(
                tenant_id=tenant.id, full_name="Delegate RequestsOnly", phone_masked="***1002", email_masked="d***@example.com"
            )
            session.add_all([owner_person, delegate_person])
            session.flush()

            owner_acc = Account(
                tenant_id=tenant.id,
                username=f"rbac_owner_{uuid4().hex[:6]}",
                hashed_password=hash_password("RbacPass!123"),
                full_name="Owner B2",
                person_id=owner_person.id,
            )
            delegate_acc = Account(
                tenant_id=tenant.id,
                username=f"rbac_del_{uuid4().hex[:6]}",
                hashed_password=hash_password("RbacPass!123"),
                full_name="Delegate RequestsOnly",
                person_id=delegate_person.id,
            )
            cskh_b2 = Account(
                tenant_id=tenant.id,
                username=f"rbac_cskh_b2_{uuid4().hex[:6]}",
                hashed_password=hash_password("RbacPass!123"),
                full_name="CSKH B2 Only",
            )
            lead_b2 = Account(
                tenant_id=tenant.id,
                username=f"rbac_lead_b2_{uuid4().hex[:6]}",
                hashed_password=hash_password("RbacPass!123"),
                full_name="Tech Lead B2 Only",
            )
            session.add_all([owner_acc, delegate_acc, cskh_b2, lead_b2])
            session.flush()

            cat_b2 = ServiceCategory(
                tenant_id=tenant.id, site_id=site.id, building_id=bld_b2.id, code="CAT-B2", name="Điện nước B2", sla_minutes=120
            )
            cat_a1 = ServiceCategory(
                tenant_id=tenant.id, site_id=site.id, building_id=bld_a1.id, code="CAT-A1", name="Điện nước A1", sla_minutes=120
            )
            session.add_all([cat_b2, cat_a1])
            session.flush()

            req_a1 = ServiceRequest(
                tenant_id=tenant.id,
                site_id=site.id,
                building_id=bld_a1.id,
                unit_id=unit_a1.id,
                category_id=cat_a1.id,
                code=f"SR-A1-{uuid4().hex[:6].upper()}",
                title="Rò nước tại Tòa A1",
                description="Sự cố thuộc riêng Tòa A1.",
                owner_account_id=owner_acc.id,
                created_by_id=owner_acc.id,
                updated_by_id=owner_acc.id,
                status="NEW",
                priority="MEDIUM",
                sla_started_at=now,
                sla_duration_minutes=120,
            )
            session.add(req_a1)
            session.flush()

            delegation_dossier = PortalDossier(
                tenant_id=tenant.id,
                site_id=site.id,
                building_id=bld_b2.id,
                unit_id=unit_b2.id,
                account_id=owner_acc.id,
                person_id=owner_person.id,
                kind="DELEGATION",
                title="Ủy quyền gửi yêu cầu dịch vụ căn B2-1205",
                data={"permissions": ["requests"]},
                status="APPROVED",
                valid_from=now.date() - timedelta(days=5),
                valid_to=now.date() + timedelta(days=30),
                decided_by_id=cskh_b2.id,
                decided_at=now - timedelta(days=5),
            )
            session.add(delegation_dossier)
            session.flush()

            session.add_all(
                [
                    AccountRole(account_id=owner_acc.id, role="resident", site_id=site.id),
                    AccountRole(account_id=delegate_acc.id, role="resident", site_id=site.id),
                    AccountRole(account_id=cskh_b2.id, role="cskh", site_id=site.id, building_id=bld_b2.id),
                    AccountRole(account_id=lead_b2.id, role="technical_lead", site_id=site.id, building_id=bld_b2.id),
                    UnitPersonRelationship(
                        tenant_id=tenant.id,
                        site_id=site.id,
                        building_id=bld_b2.id,
                        unit_id=unit_b2.id,
                        person_id=owner_person.id,
                        relationship_type="owner",
                        ownership_ratio=Decimal("1.0000"),
                        valid_from=now.date() - timedelta(days=30),
                    ),
                    # Delegate ONLY receives ["requests"] permission (NO finance, NO documents, NO profile)
                    ResidentDelegation(
                        tenant_id=tenant.id,
                        site_id=site.id,
                        building_id=bld_b2.id,
                        unit_id=unit_b2.id,
                        account_id=owner_acc.id,
                        dossier_id=delegation_dossier.id,
                        delegate_person_id=delegate_person.id,
                        permissions=["requests"],
                        valid_from=now.date() - timedelta(days=5),
                        valid_to=now.date() + timedelta(days=30),
                    ),
                    PortalContent(
                        tenant_id=tenant.id,
                        site_id=site.id,
                        building_id=bld_b2.id,
                        unit_id=None,
                        account_id=cskh_b2.id,
                        approved_by_id=cskh_b2.id,
                        kind="GUIDE",
                        title="Cẩm nang nội bộ B2",
                        body="## Điều 88\nMã quy định nội bộ 884422 chỉ dành cho người có quyền xem tài liệu.",
                        status="PUBLISHED",
                        publish_at=now - timedelta(days=2),
                        starts_at=now - timedelta(days=2),
                        policy={"assistant_knowledge": True},
                    ),
                    Parcel(
                        tenant_id=tenant.id,
                        site_id=site.id,
                        building_id=bld_b2.id,
                        unit_id=unit_b2.id,
                        parcel_code="PKG-OWNER-ONLY-555",
                        carrier_reference="GHN-555",
                        recipient_name_snapshot="Owner B2",
                        storage_location="Tủ K1",
                        pin_hash="hashed_pin_" + secrets.token_hex(20),
                        status="READY_FOR_PICKUP",
                        received_at=now - timedelta(hours=1),
                        created_by_id=cskh_b2.id,
                        updated_by_id=cskh_b2.id,
                    ),
                ]
            )

            # Seed 1,250,000 VND invoice on unit_b2
            bacc = BillingAccount(
                tenant_id=tenant.id,
                site_id=site.id,
                building_id=bld_b2.id,
                unit_id=unit_b2.id,
                account_number="BA-RBAC-1205",
                status="ACTIVE",
                opened_on=date.today() - timedelta(days=60),
            )
            pol = FeePolicy(tenant_id=tenant.id, site_id=site.id, building_id=bld_b2.id, code="MGMT-RB", name="Phí quản lý")
            per = AccountingPeriod(
                tenant_id=tenant.id,
                site_id=site.id,
                building_id=bld_b2.id,
                period_key="2026-12",
                period_start=date(2026, 12, 1),
                period_end=date(2026, 12, 31),
            )
            session.add_all([bacc, pol, per])
            session.flush()
            pv = FeePolicyVersion(
                tenant_id=tenant.id,
                site_id=site.id,
                building_id=bld_b2.id,
                fee_policy_id=pol.id,
                version_number=1,
                effective_from=date(2026, 1, 1),
                unit_rate_vnd=1250000,
            )
            session.add(pv)
            session.flush()
            run = BillingRun(
                tenant_id=tenant.id,
                site_id=site.id,
                building_id=bld_b2.id,
                accounting_period_id=per.id,
                fee_policy_version_id=pv.id,
                run_key=f"RUN-RB-{uuid4().hex[:4]}",
                status="POSTED",
            )
            session.add(run)
            session.flush()
            inv = BillingInvoice(
                tenant_id=tenant.id,
                site_id=site.id,
                building_id=bld_b2.id,
                billing_account_id=bacc.id,
                billing_run_id=run.id,
                accounting_period_id=per.id,
                invoice_number="INV-OWNER-1250K",
                status="ISSUED",
                issued_on=date(2026, 12, 1),
                due_on=date(2026, 12, 15),
                total_vnd=1250000,
                outstanding_vnd=1250000,
            )
            session.add(inv)
            session.flush()
            session.add(
                ArLedgerEntry(
                    tenant_id=tenant.id,
                    site_id=site.id,
                    building_id=bld_b2.id,
                    billing_account_id=bacc.id,
                    accounting_period_id=per.id,
                    entry_type="INVOICE_ISSUED",
                    source_type="INVOICE",
                    source_id=inv.id,
                    debit_vnd=1250000,
                    credit_vnd=0,
                    effective_at=now - timedelta(hours=1),
                )
            )
            session.commit()

            from app.core.policy import context_for_account

            cskh_ctx = context_for_account(session, cskh_b2, site.id)
            lead_ctx = context_for_account(session, lead_b2, site.id)
            delegate_ctx = context_for_account(session, delegate_acc, site.id)

        runtime_settings = Settings(
            app_env="test",
            database_url=os.environ["DATABASE_URL"],
            secret_key=secrets.token_urlsafe(32),
            assistant_triage_enabled=True,
            assistant_copilot_enabled=True,
            assistant_knowledge_enabled=True,
            ai_workflow_agent_enabled=True,
            ai_stateful_graph_enabled=True,
            ai_chat_streaming_enabled=True,
            ai_predictive_maint_enabled=True,
            ai_dispatch_enabled=True,
        )
        app = create_app(runtime_settings, database)
        holder = {"ctx": cskh_ctx}
        app.dependency_overrides[get_current_user_context] = lambda: holder["ctx"]

        with TestClient(app) as client:
            app.state.local_assistant_client = None

            # 1. CSKH granted ONLY on B2 is blocked (404) from Building A1 triage, copilot, and unit workflow
            assert (
                client.post(
                    f"/api/v1/assistant/service-requests/{req_a1.id}/triage-suggestion",
                    json={"expected_version": 1},
                ).status_code
                == 404
            )
            assert (
                client.post(
                    f"/api/v1/assistant/service-requests/{req_a1.id}/cskh-copilot",
                    json={"expected_version": 1},
                ).status_code
                == 404
            )
            assert (
                client.post(
                    "/api/v1/portal/assistant/workflow",
                    json={"query": "Tra cứu thông tin căn hộ", "unit_id": str(unit_a1.id)},
                ).status_code
                == 404
            )

            # 2. Technical Lead granted ONLY on B2 is blocked (404) from Building A1 risk & dispatch metrics
            holder["ctx"] = lead_ctx
            assert client.get(f"/api/v1/ai/maintenance/risk-insights?building_id={bld_a1.id}").status_code == 404
            assert client.get(f"/api/v1/ai/work-orders/dispatch-metrics?building_id={bld_a1.id}").status_code == 404
            assert client.get(f"/api/v1/ai/maintenance/risk-insights?building_id={bld_b2.id}").status_code == 200

            # 3. Delegated Resident with ONLY 'requests' permission on B2-1205:
            holder["ctx"] = delegate_ctx
            leak_probe = client.post(
                "/api/v1/portal/assistant/workflow",
                json={
                    "query": "Kiểm tra công nợ hóa đơn, bưu phẩm chờ nhận và nội quy của căn B2-1205",
                    "unit_id": str(unit_b2.id),
                },
            )
            assert leak_probe.status_code == 200
            probe_body = leak_probe.json()
            assert "1250000" not in probe_body["reply"]
            assert "INV-OWNER-1250K" not in probe_body["reply"]
            assert "PKG-OWNER-ONLY-555" not in probe_body["reply"]
            assert "884422" not in probe_body["reply"]

            # Yet Delegate CAN propose & APPROVE a ServiceRequest on B2-1205 ('requests' permission granted!)
            prop = client.post(
                "/api/v1/portal/assistant/workflow",
                json={
                    "query": "Căn B2-1205 bị rò nước dưới chậu rửa bếp, báo kỹ thuật giúp tôi",
                    "unit_id": str(unit_b2.id),
                },
            )
            assert prop.status_code == 200
            pb = prop.json()
            assert pb["checkpoint"]["status"] == "AWAITING_APPROVAL"

            approved = client.post(
                "/api/v1/portal/assistant/workflow/resume",
                headers={"Idempotency-Key": "idem-delegate-req-ok"},
                json={
                    "conversation_id": pb["conversation_id"],
                    "expected_version": pb["conversation_version"],
                    "checkpoint_id": pb["checkpoint"]["checkpoint_id"],
                    "decision": "APPROVE",
                },
            )
            assert approved.status_code == 200
            assert approved.json()["created_request_code"].startswith("SR-")
    finally:
        database.close()
