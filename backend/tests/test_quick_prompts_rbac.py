from __future__ import annotations

from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from app.ai.agents.orchestrator import WorkerBundle, _worker_policy_rag
from app.ai.agents.quick_prompts import (
    ADMIN_PROMPTS,
    CLEANING_PROMPTS,
    COMMERCIAL_MANAGER_PROMPTS,
    CSKH_PROMPTS,
    EXECUTIVE_PROMPTS,
    FINANCE_PROMPTS,
    MERCHANT_PROMPTS,
    SECURITY_PROMPTS,
    STAFF_DOMAIN_CATALOG,
    TECHNICAL_LEAD_PROMPTS,
    TECHNICIAN_PROMPTS,
    build_role_scoped_quick_prompts,
)
from app.ai.agents.router import WORKSPACE_GUIDE_RULES, plan_routes
from app.core.policy import UnitGrant, UserContext


def _ctx(
    roles: list[str],
    *,
    building_scoped: bool = False,
    missing_building_grant: bool = False,
    resident_units: tuple = (),
    limited_units: tuple = (),
    delegations: tuple = (),
    is_resident_person: bool = False,
) -> UserContext:
    site_id = uuid4()
    bldg_id = uuid4()
    grants = []
    for r in roles:
        if r in {"resident", "merchant"}:
            continue
        if missing_building_grant:
            grants.append(UnitGrant(role=r, building_id=None))
        elif building_scoped or r in {"cskh", "technical_lead", "security"}:
            grants.append(UnitGrant(role=r, building_id=bldg_id))
        else:
            grants.append(UnitGrant(role=r, building_id=None))
    return UserContext(
        account_id=uuid4(),
        tenant_id=uuid4(),
        username="quick_prompt_actor",
        full_name="Quick Prompt Tester",
        roles=roles,
        active_site_id=site_id,
        allowed_site_ids=[site_id],
        role_grants=tuple(grants),
        unit_grants=tuple(grants),
        resident_person_id=uuid4() if is_resident_person else None,
        resident_unit_ids=resident_units,
        resident_limited_unit_ids=limited_units,
        resident_delegations=delegations,
    )


def test_every_domain_catalog_has_ten_unique_questions() -> None:
    catalogs = [
        MERCHANT_PROMPTS,
        EXECUTIVE_PROMPTS,
        ADMIN_PROMPTS,
        CSKH_PROMPTS,
        FINANCE_PROMPTS,
        TECHNICAL_LEAD_PROMPTS,
        TECHNICIAN_PROMPTS,
        SECURITY_PROMPTS,
        CLEANING_PROMPTS,
        COMMERCIAL_MANAGER_PROMPTS,
    ]
    for prompts in catalogs:
        assert len(prompts) == 10
        assert len(set(prompts)) == 10

    unit_id = uuid4()
    res_ctx = _ctx(["resident"], resident_units=(unit_id,), is_resident_person=True)
    res_payload = build_role_scoped_quick_prompts(res_ctx, unit_id=unit_id)
    assert res_payload["active_domain_code"] == "RESIDENT"
    assert len(res_payload["suggested_prompts"]) == 10
    assert len(set(res_payload["suggested_prompts"])) == 10


def test_strict_rbac_isolation_across_merchant_resident_and_staff_roles() -> None:
    merchant_ctx = _ctx(["merchant"])
    m_res = build_role_scoped_quick_prompts(merchant_ctx)
    assert m_res["active_domain_code"] == "MERCHANT"
    assert [g["code"] for g in m_res["prompt_groups"]] == ["MERCHANT"]
    assert all("căn hộ" not in p.lower() for p in m_res["suggested_prompts"])
    assert all("nhân sự chờ duyệt" not in p.lower() for p in m_res["suggested_prompts"])

    owned_unit = uuid4()
    delegated_requests_only_unit = uuid4()
    res_ctx = _ctx(
        ["resident"],
        resident_units=(owned_unit,),
        delegations=((delegated_requests_only_unit, ("requests",)),),
        is_resident_person=True,
    )
    owned_prompts = build_role_scoped_quick_prompts(res_ctx, unit_id=owned_unit)["suggested_prompts"]
    assert len(owned_prompts) == 10
    assert any("công nợ" in p.lower() for p in owned_prompts)
    assert any("tiền điện" in p.lower() for p in owned_prompts)

    restricted_prompts = build_role_scoped_quick_prompts(
        res_ctx, unit_id=delegated_requests_only_unit
    )["suggested_prompts"]
    for p in restricted_prompts:
        low = p.lower()
        assert "công nợ" not in low
        assert "tiền điện" not in low
        assert "thanh toán" not in low
        assert "đặt lịch tiện ích" not in low
        assert "bưu phẩm nào đang chờ" not in low
        assert "hồ bơi" not in low

    for bldg_role in ("cskh", "technical_lead", "security"):
        unscoped_ctx = _ctx([bldg_role], missing_building_grant=True)
        unscoped_res = build_role_scoped_quick_prompts(unscoped_ctx)
        assert unscoped_res["active_domain_code"] == "NONE"
        assert unscoped_res["prompt_groups"] == []
        assert unscoped_res["suggested_prompts"] == []

    for single_role, expected_code in (
        ("accountant", "FINANCE"),
        ("cskh", "CSKH"),
        ("technical_lead", "TECHNICAL_LEAD"),
        ("technician", "TECHNICIAN"),
        ("security", "SECURITY"),
        ("cleaning", "CLEANING"),
        ("commercial_manager", "COMMERCIAL_MANAGER"),
        ("admin", "ADMIN"),
    ):
        s_ctx = _ctx([single_role])
        s_res = build_role_scoped_quick_prompts(s_ctx)
        assert s_res["active_domain_code"] == expected_code
        assert [g["code"] for g in s_res["prompt_groups"]] == [expected_code]
        assert len(s_res["suggested_prompts"]) == 10

    for field_role in ("technician", "cleaning", "security"):
        f_prompts = build_role_scoped_quick_prompts(_ctx([field_role]))["suggested_prompts"]
        for p in f_prompts:
            low = p.lower()
            assert "phân hệ tài chính" not in low
            assert "duyệt hồ sơ nhân sự" not in low
            assert "báo cáo điều hành" not in low

    admin_prompts = build_role_scoped_quick_prompts(_ctx(["admin"]))["suggested_prompts"]
    assert all("phân hệ tài chính" not in p.lower() for p in admin_prompts)
    assert all("mở danh sách yêu cầu dịch vụ" not in p.lower() for p in admin_prompts)

    director_res = build_role_scoped_quick_prompts(_ctx(["director"]))
    assert director_res["active_domain_code"] == "EXECUTIVE"
    assert [g["code"] for g in director_res["prompt_groups"]] == [
        "EXECUTIVE",
        "FINANCE",
        "CSKH",
        "TECHNICAL_LEAD",
        "SECURITY",
        "COMMERCIAL_MANAGER",
    ]

    multi_res = build_role_scoped_quick_prompts(_ctx(["cskh", "commercial_manager"]))
    assert [g["code"] for g in multi_res["prompt_groups"]] == ["CSKH", "COMMERCIAL_MANAGER"]


@pytest.mark.anyio
async def test_all_110_quick_prompts_route_deterministically_without_llm_router_and_match_tab_rbac() -> None:
    class ForbiddenRouterLLM:
        async def generate_content(self, *args, **kwargs):
            raise AssertionError("Quick prompts must route deterministically in <1ms without calling Router LLM")

    forbidden_provider = ForbiddenRouterLLM()

    allowed_tabs_by_role = {
        "merchant": {"overview", "permits", "fitouts", "staff-cards", "settings"},
        "resident": {"dossiers", "billing", "payments", "requests", "vehicles", "bookings", "content", "commercial", "assistant", "profile", "notifications"},
        "director": {"settings", "workforce", "overview", "executive-report", "schedule", "tasks", "maintenance", "cleaning", "security", "parcels", "residents", "commercial", "finance", "imports", "notifications", "portal", "assistant", "support-chat"},
        "admin": {"settings", "workforce", "overview", "executive-report", "schedule", "residents", "imports", "notifications", "portal", "assistant", "support-chat"},
        "cskh": {"settings", "workforce", "overview", "schedule", "tasks", "parcels", "commercial", "residents", "imports", "notifications", "portal", "assistant", "support-chat"},
        "accountant": {"settings", "workforce", "overview", "schedule", "commercial", "finance", "residents", "notifications", "assistant"},
        "technical_lead": {"settings", "workforce", "overview", "schedule", "tasks", "maintenance", "commercial", "residents", "notifications", "assistant"},
        "technician": {"settings", "workforce", "overview", "schedule", "tasks", "maintenance", "notifications", "assistant"},
        "security": {"settings", "workforce", "overview", "schedule", "security", "parcels", "commercial", "residents", "notifications", "assistant"},
        "cleaning": {"settings", "workforce", "overview", "schedule", "cleaning", "commercial", "notifications", "assistant"},
        "commercial_manager": {"settings", "workforce", "overview", "schedule", "commercial", "notifications", "assistant"},
    }

    role_cases = [
        ("merchant", _ctx(["merchant"]), None),
        ("resident", _ctx(["resident"], resident_units=(uuid4(),), is_resident_person=True), None),
        *[(role, _ctx([role]), None) for role, *_ in STAFF_DOMAIN_CATALOG],
    ]

    total_checked = 0
    for role_name, ctx, uid in role_cases:
        unit_arg = ctx.resident_unit_ids[0] if role_name == "resident" else uid
        payload = build_role_scoped_quick_prompts(ctx, unit_id=unit_arg)
        prompts = payload["suggested_prompts"]
        assert len(prompts) == 10
        for prompt in prompts:
            total_checked += 1
            plan = await plan_routes(
                forbidden_provider,
                prompt,
                [],
                is_resident=(role_name == "resident"),
                is_merchant=(role_name == "merchant"),
                correlation_id="quick-prompt-check",
            )
            routes = [s.route for s in plan.subtasks]
            assert routes, f"Empty routes for {role_name}: {prompt}"
            assert "ABSTAIN" not in routes, f"Unexpected ABSTAIN for {role_name}: {prompt}"
            assert "ASSISTANT_HELP" not in routes, f"Unexpected greeting hijack for {role_name}: {prompt}"

            if any(rule.search(prompt) for rule, *_ in WORKSPACE_GUIDE_RULES):
                bundle = WorkerBundle()
                mock_session = MagicMock()
                _worker_policy_rag(mock_session, ctx, unit_arg, prompt, bundle, use_hybrid_rag=False)
                if bundle.proposed_action and bundle.proposed_action.kind == "OPEN_TAB":
                    assert bundle.proposed_action.target_tab in allowed_tabs_by_role[role_name], (
                        f"Role {role_name} routed to unauthorized tab {bundle.proposed_action.target_tab} on prompt: {prompt}"
                    )

    assert total_checked == 110
