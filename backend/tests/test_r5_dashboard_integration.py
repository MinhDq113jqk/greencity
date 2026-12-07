"""R5 CAP-BI dashboard and audit-explorer acceptance tests on isolated PostgreSQL."""
from datetime import UTC, date, datetime, timedelta
import os
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select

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
from app.models.maintenance import Asset, MaintenanceOccurrence, MaintenancePlan
from app.models.operations import (
    CleaningArea,
    CleaningRoute,
    CleaningRouteStop,
    CleaningShift,
    CleaningTask,
    SecurityIncident,
)
from app.models.platform import AuditEvent
from app.models.service import CaseRecord, ServiceRequest
from decimal import Decimal
import hashlib

from app.models.account_parking import AccessReview, ParkingDiscrepancy, ParkingReconciliation
from app.models.commercial_business import (
    CommercialAmenityProposal,
    CommercialBusiness,
    CommercialBusinessLicense,
    CommercialCategoryPolicy,
    CommercialComplianceTask,
    CommercialFitoutRequest,
    CommercialStaffCard,
)
from app.models.parcel import Parcel
from app.models.person import Person
from app.models.property import PropertyNode
from app.models.resident_portal import (
    AccountRecovery,
    FacilityBooking,
    PortalContent,
    PortalDeposit,
    PortalDossier,
    PortalResource,
    ServiceEnrollment,
    VehicleRegistration,
)
from app.models.unit import Unit
from auth_test_support import mint_session_token
from app.services.staff_overview import build_staff_overview, personal_productivity
from app.core.policy import context_for_account
from test_r2_integration import create_request, create_work_order, insert_request, r2_case


pytestmark = [pytest.mark.integration, pytest.mark.skipif(
    os.getenv("GREENCITY_ISOLATED_SECURITY_TESTS") != "1",
    reason="Run scripts.test_isolated; R5 dashboard tests require its disposable PostgreSQL cluster",
)]


AS_OF = datetime(2026, 5, 15, 12, 0, tzinfo=UTC)


def _restricted_director_auth(case, building_id):
    with case["database"].get_session() as session:
        account = Account(
            tenant_id=case["tenant"].id,
            username=f"r5_dashboard_director_{uuid4().hex}",
            full_name="R5 building dashboard director",
            hashed_password=case["accounts"]["director"].hashed_password,
        )
        session.add(account)
        session.flush()
        session.add(AccountRole(
            account_id=account.id,
            role="director",
            site_id=case["sites"][0].id,
            building_id=building_id,
        ))
        session.commit()
    token = mint_session_token(
        case["database"], account.id, case["settings"].auth_secret(),
        claims={"active_site_id": str(case["sites"][0].id)},
    )
    return {"Authorization": f"Bearer {token}"}


def _seed_fixed_oracle(case):
    """Create rows whose current state changes after AS_OF where supported."""
    correlation_id = uuid4()
    with case["database"].get_session() as session:
        tenant = case["tenant"]
        site = case["sites"][0]
        building = case["buildings"][0]
        unit = case["units"][0]
        category = case["categories"][0]
        actor = case["accounts"]["director"]

        overdue = ServiceRequest(
            tenant_id=tenant.id, site_id=site.id, building_id=building.id, unit_id=unit.id,
            category_id=category.id, code=f"R5-SLA-{uuid4().hex[:8]}", title="Overdue at cutoff",
            description="fixed oracle", priority="HIGH", status="RESOLVED",
            sla_started_at=AS_OF - timedelta(hours=5), sla_duration_minutes=60,
            owner_account_id=actor.id, created_by_id=actor.id, updated_by_id=actor.id,
            resolved_at=AS_OF + timedelta(hours=1), created_at=AS_OF - timedelta(hours=5),
        )
        resolved_before = ServiceRequest(
            tenant_id=tenant.id, site_id=site.id, building_id=building.id, unit_id=unit.id,
            category_id=category.id, code=f"R5-SLA-CLOSED-{uuid4().hex[:8]}", title="Resolved before cutoff",
            description="fixed oracle", priority="HIGH", status="RESOLVED",
            sla_started_at=AS_OF - timedelta(hours=5), sla_duration_minutes=60,
            owner_account_id=actor.id, created_by_id=actor.id, updated_by_id=actor.id,
            resolved_at=AS_OF - timedelta(hours=2), created_at=AS_OF - timedelta(hours=5),
        )
        session.add_all((overdue, resolved_before))

        asset = Asset(
            tenant_id=tenant.id, site_id=site.id, building_id=building.id, unit_id=unit.id,
            code=f"R5-ASSET-{uuid4().hex[:8]}", name="Dashboard pump", description="fixed oracle",
            created_by_id=actor.id, updated_by_id=actor.id,
        )
        session.add(asset)
        session.flush()
        plan = MaintenancePlan(
            tenant_id=tenant.id, site_id=site.id, building_id=building.id, asset_id=asset.id,
            code=f"R5-PLAN-{uuid4().hex[:8]}", title="Pump maintenance", interval_days=30,
            next_due_at=AS_OF + timedelta(days=30), checklist_template=[],
            created_by_id=actor.id, updated_by_id=actor.id, created_at=AS_OF - timedelta(days=4),
        )
        session.add(plan)
        session.flush()
        due_at_cutoff = MaintenanceOccurrence(
            tenant_id=tenant.id, site_id=site.id, building_id=building.id, plan_id=plan.id,
            due_at=AS_OF - timedelta(days=1), status="COMPLETED",
            completed_at=AS_OF + timedelta(hours=2), created_by_id=actor.id,
            updated_by_id=actor.id, created_at=AS_OF - timedelta(days=2),
        )
        completed_before = MaintenanceOccurrence(
            tenant_id=tenant.id, site_id=site.id, building_id=building.id, plan_id=plan.id,
            due_at=AS_OF - timedelta(days=2), status="COMPLETED",
            completed_at=AS_OF - timedelta(days=1), created_by_id=actor.id,
            updated_by_id=actor.id, created_at=AS_OF - timedelta(days=3),
        )
        session.add_all((due_at_cutoff, completed_before))

        route = CleaningRoute(
            tenant_id=tenant.id, site_id=site.id, building_id=building.id,
            code=f"R5-ROUTE-{uuid4().hex[:8]}", name="Dashboard route",
            created_by_id=actor.id, updated_by_id=actor.id,
        )
        area = CleaningArea(
            tenant_id=tenant.id, site_id=site.id, building_id=building.id,
            code=f"R5-AREA-{uuid4().hex[:8]}", name="Dashboard area",
            created_by_id=actor.id, updated_by_id=actor.id,
        )
        session.add_all((route, area))
        session.flush()
        stop = CleaningRouteStop(
            tenant_id=tenant.id, site_id=site.id, building_id=building.id,
            route_id=route.id, cleaning_area_id=area.id, position=1, checklist_template=[],
        )
        shift = CleaningShift(
            tenant_id=tenant.id, site_id=site.id, building_id=building.id, route_id=route.id,
            scheduled_start_at=AS_OF - timedelta(hours=3), scheduled_end_at=AS_OF - timedelta(hours=1),
            created_by_id=actor.id, updated_by_id=actor.id,
        )
        session.add_all((stop, shift))
        session.flush()
        rework = CleaningTask(
            tenant_id=tenant.id, site_id=site.id, building_id=building.id, shift_id=shift.id,
            route_stop_id=stop.id, status="REWORK_REQUIRED", submitted_at=AS_OF - timedelta(hours=1),
            created_by_id=actor.id, updated_by_id=actor.id, created_at=AS_OF - timedelta(hours=3),
        )
        session.add(rework)

        open_at_cutoff = SecurityIncident(
            tenant_id=tenant.id, site_id=site.id, building_id=building.id,
            code=f"R5-INC-{uuid4().hex[:8]}", incident_type="SECURITY", severity="HIGH",
            status="CLOSED", title="Open at cutoff", description="fixed oracle",
            occurred_at=AS_OF - timedelta(hours=2), reported_by_id=actor.id,
            created_by_id=actor.id, updated_by_id=actor.id, closed_at=AS_OF + timedelta(hours=2),
            created_at=AS_OF - timedelta(hours=2),
        )
        closed_before = SecurityIncident(
            tenant_id=tenant.id, site_id=site.id, building_id=building.id,
            code=f"R5-INC-CLOSED-{uuid4().hex[:8]}", incident_type="FIRE", severity="LOW",
            status="CLOSED", title="Closed before cutoff", description="fixed oracle",
            occurred_at=AS_OF - timedelta(hours=3), reported_by_id=actor.id,
            created_by_id=actor.id, updated_by_id=actor.id, closed_at=AS_OF - timedelta(hours=1),
            created_at=AS_OF - timedelta(hours=3),
        )
        session.add_all((open_at_cutoff, closed_before))

        debt_unit = Unit(
            building_id=building.id, unit_number=f"R5-AR-{uuid4().hex[:8]}", floor=90,
            area_m2=50, status="occupied",
        )
        session.add(debt_unit)
        session.flush()
        billing_account = BillingAccount(
            tenant_id=tenant.id, site_id=site.id, building_id=building.id, unit_id=debt_unit.id,
            account_number=f"R5-AR-{uuid4().hex[:8]}", opened_on=date(2026, 1, 1),
        )
        period = AccountingPeriod(
            tenant_id=tenant.id, site_id=site.id, building_id=building.id,
            period_key=f"R5-2026-05-{uuid4().hex[:6]}", period_start=date(2026, 5, 1),
            period_end=date(2026, 5, 31), cutoff_at=AS_OF,
        )
        session.add_all((billing_account, period))
        session.flush()
        entries = [
            ArLedgerEntry(
                tenant_id=tenant.id, site_id=site.id, building_id=building.id,
                billing_account_id=billing_account.id, accounting_period_id=period.id,
                entry_type="INVOICE_ISSUED", source_type="R5_ORACLE", source_id=uuid4(),
                debit_vnd=500_000, credit_vnd=0, effective_at=AS_OF - timedelta(days=1),
                created_by_id=actor.id,
            ),
            ArLedgerEntry(
                tenant_id=tenant.id, site_id=site.id, building_id=building.id,
                billing_account_id=billing_account.id, accounting_period_id=period.id,
                entry_type="PAYMENT_RECEIVED", source_type="R5_ORACLE", source_id=uuid4(),
                debit_vnd=0, credit_vnd=200_000, effective_at=AS_OF - timedelta(hours=1),
                created_by_id=actor.id,
            ),
            ArLedgerEntry(
                tenant_id=tenant.id, site_id=site.id, building_id=building.id,
                billing_account_id=billing_account.id, accounting_period_id=period.id,
                entry_type="INVOICE_ISSUED", source_type="R5_ORACLE", source_id=uuid4(),
                debit_vnd=900_000, credit_vnd=0, effective_at=AS_OF + timedelta(days=1),
                created_by_id=actor.id,
            ),
        ]
        session.add_all(entries)
        session.flush()
        session.add_all((
            AuditEvent(
                tenant_id=tenant.id, site_id=site.id, building_id=building.id, actor_account_id=actor.id,
                event_type="R5DashboardOraclePrepared", action="create", resource_type="BillingAccount",
                resource_id=billing_account.id, after_data={"amount_vnd": 300_000},
                correlation_id=correlation_id, created_at=AS_OF - timedelta(minutes=1),
            ),
            AuditEvent(
                tenant_id=tenant.id, site_id=site.id, building_id=building.id, actor_account_id=actor.id,
                event_type="R5DashboardOracleUpdatedAfterCutoff", action="update", resource_type="BillingAccount",
                resource_id=billing_account.id, after_data={"amount_vnd": 1_200_000},
                correlation_id=uuid4(), created_at=AS_OF + timedelta(minutes=1),
            ),
        ))
        session.commit()
        return {
            "correlation_id": correlation_id,
            "building_id": building.id,
            "overdue_id": overdue.id,
            "debt_account_id": billing_account.id,
        }


def _dashboard(case, headers):
    response = case["client"].get("/api/v1/dashboard", params={"as_of": AS_OF.isoformat()}, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


@pytest.fixture(scope="module")
def dashboard_case(r2_case):
    return r2_case | {"dashboard_seed": _seed_fixed_oracle(r2_case)}


def test_ac25_fixed_oracle_dashboard_and_drill_down_reconcile(dashboard_case):
    case = dashboard_case
    seeded = case["dashboard_seed"]
    dashboard = _dashboard(case, case["auth"]["director"])
    assert datetime.fromisoformat(dashboard.pop("as_of").replace("Z", "+00:00")) == AS_OF
    assert dashboard == {
        "sla_overdue_count": 1,
        "maintenance_due_count": 1,
        "cleaning_rework_count": 1,
        "open_incident_count": 1,
        "ar_debt_vnd": 300_000,
    }

    expected_counts = {
        "sla_overdue": dashboard["sla_overdue_count"],
        "maintenance_due": dashboard["maintenance_due_count"],
        "cleaning_rework": dashboard["cleaning_rework_count"],
        "open_incidents": dashboard["open_incident_count"],
    }
    for metric, count in expected_counts.items():
        response = case["client"].get(
            f"/api/v1/dashboard/drill-down/{metric}",
            params={"as_of": AS_OF.isoformat()}, headers=case["auth"]["director"],
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["metric"] == metric and len(body["items"]) == count
    debt = case["client"].get(
        "/api/v1/dashboard/drill-down/ar_debt",
        params={"as_of": AS_OF.isoformat()}, headers=case["auth"]["director"],
    )
    assert debt.status_code == 200
    assert sum(item["amount_vnd"] for item in debt.json()["items"]) == dashboard["ar_debt_vnd"]
    assert debt.json()["items"][0]["resource_id"] == str(seeded["debt_account_id"])

    audit = case["client"].get(
        "/api/v1/audit-events", params={
            "resource_type": "BillingAccount",
            "resource_id": str(seeded["debt_account_id"]),
            "as_of": AS_OF.isoformat(),
        },
        headers=case["auth"]["director"],
    )
    assert audit.status_code == 200, audit.text
    assert [(item["resource_id"], item["resource_type"], item["event_type"]) for item in audit.json()["items"]] == [
        (str(seeded["debt_account_id"]), "BillingAccount", "R5DashboardOraclePrepared"),
    ]


def test_dashboard_is_server_scoped_and_requires_a_timezone_aware_cutoff(dashboard_case):
    case = dashboard_case
    seeded = case["dashboard_seed"]
    restricted = _restricted_director_auth(case, seeded["building_id"])
    assert _dashboard(case, restricted)["sla_overdue_count"] == 1

    assert case["client"].get(
        "/api/v1/dashboard", params={"as_of": AS_OF.isoformat()}, headers=case["auth"]["cskh"],
    ).status_code == 403
    naive = case["client"].get(
        "/api/v1/dashboard", params={"as_of": "2026-05-15T12:00:00"}, headers=restricted,
    )
    assert naive.status_code == 422 and naive.json()["error"]["code"] == "ERR-VALIDATION"
    missing = case["client"].get("/api/v1/dashboard", headers=restricted)
    assert missing.status_code == 422 and missing.json()["error"]["code"] == "ERR-VALIDATION"

    with case["database"].get_session() as session:
        assert session.scalar(select(ServiceRequest.id).where(ServiceRequest.id == seeded["overdue_id"])) is not None


def test_staff_overview_uses_assigned_role_and_private_outcomes(r2_case):
    case = r2_case
    now = datetime(2026, 11, 26, 18, 0, tzinfo=UTC)
    actor = case["accounts"]["cskh"]
    other = case["accounts"]["cskh_other"]
    duplicate = uuid4()
    with case["database"].get_session() as session:
        def event(account, site, resource, created_at, action="triage"):
            return AuditEvent(tenant_id=case["tenant"].id, site_id=site.id,
                              actor_account_id=account.id, event_type="ServiceRequestTriaged",
                              action=action, resource_type="ServiceRequest", resource_id=resource,
                              correlation_id=uuid4(), created_at=created_at)

        west, east = case["sites"]
        session.add_all([
            event(actor, west, duplicate, now - timedelta(hours=2)),
            event(actor, west, duplicate, now - timedelta(minutes=30)),
            event(actor, west, uuid4(), now - timedelta(hours=1, minutes=1)),
            event(other, west, uuid4(), now),
            event(actor, east, uuid4(), now),
            event(actor, west, uuid4(), now - timedelta(days=7)),
            event(actor, west, uuid4(), now + timedelta(minutes=1)),
            event(actor, west, uuid4(), now, "read"),
        ])
        session.flush()
        context = context_for_account(session, actor, west.id)
        days = personal_productivity(session, context, "cskh", now)
        assert [day.counts["requests_triaged"] for day in days] == [0, 0, 0, 0, 0, 1, 1]
        assert days[-1].date == date(2026, 11, 27)
        overview = build_staff_overview(session, context, "cskh", now)
        assert overview.previous_productivity["requests_triaged"] == 1
        assert len(personal_productivity(session, context, "cskh", now, 30)) == 30

    endpoint = "/api/v1/staff/overview"
    for role, account in (("cskh", "cskh"), ("director", "director"), ("accountant", "maker"),
                          ("technical_lead", "lead"), ("technician", "maker")):
        response = case["client"].get(endpoint, params={"role": role}, headers=case["auth"][account])
        assert response.status_code == 200, response.text
        assert response.json()["role"] == role
        assert len(response.json()["productivity"]) == 7
    assert case["client"].get(endpoint, params={"role": "admin"}, headers=case["auth"]["cskh"]).status_code == 403
    assert case["client"].get(endpoint, params={"role": "cskh"}).status_code == 401
    longer = case["client"].get(endpoint, params={"role": "cskh", "period": "30"}, headers=case["auth"]["cskh"])
    assert longer.status_code == 200 and len(longer.json()["productivity"]) == 30
    assert case["client"].get(endpoint, params={"role": "cskh", "period": "31"},
                              headers=case["auth"]["cskh"]).status_code == 422


def test_staff_overview_technical_lead_sees_queue_and_member_sees_only_own_orders(r2_case):
    case = r2_case
    request = create_request(case, "overview")
    order = create_work_order(case, request["id"], "overview")
    endpoint = "/api/v1/staff/overview"
    def overview(role, account):
        response = case["client"].get(endpoint, params={"role": role}, headers=case["auth"][account])
        assert response.status_code == 200, response.text
        return response.json()

    leader = overview("technical_lead", "lead")
    assert leader["queues"]["unassigned_orders"] == 1
    assert leader["orders"]["unassigned_orders"][0]["id"] == order["id"]
    assert overview("technician", "tech")["orders"]["assigned_orders"] == []
    leader_queue = case["client"].get(f"{endpoint}/queues/unassigned_orders", params={"role": "technical_lead"},
                                     headers=case["auth"]["lead"])
    assert leader_queue.status_code == 200, leader_queue.text
    assert leader_queue.json()["items"][0]["target_id"] == order["id"]
    assert case["client"].get(f"{endpoint}/queues/unassigned_orders", params={"role": "technician"},
                              headers=case["auth"]["tech"]).status_code == 404
    assert case["client"].get(f"{endpoint}/queues/unassigned_orders", params={"role": "technical_lead"},
                              headers=case["auth"]["tech"]).status_code == 403


def test_staff_queue_prioritizes_urgent_requests_and_does_not_mix_sites(r2_case):
    case = r2_case
    first = create_request(case, "first")
    urgent = create_request(case, "urgent")
    with case["database"].get_session() as session:
        session.get(ServiceRequest, UUID(urgent["id"])).priority = "URGENT"
        session.commit()
    endpoint = "/api/v1/staff/overview/queues/new_requests"
    for page, expected_id in ((1, urgent["id"]), (2, first["id"])):
        response = case["client"].get(endpoint, params={"role": "cskh", "page": page, "page_size": 1},
                                      headers=case["auth"]["cskh"])
        assert response.status_code == 200, response.text
        assert response.json()["total"] == 2
        assert response.json()["items"][0]["target_id"] == expected_id
        assert response.json()["items"][0]["due_at"]
    other_site = case["client"].get(endpoint, params={"role": "cskh"}, headers=case["auth"]["cskh_other"])
    assert other_site.status_code == 200 and other_site.json()["items"] == []


def test_attention_queue_uses_actual_deadlines_and_groups_signals(r2_case):
    case = r2_case
    now = datetime.now(UTC).replace(microsecond=0)
    records = {name: create_request(case, f"attention-{name}") for name in (
        "older", "urgent", "paused", "resumed", "calendar", "closed",
    )}
    with case["database"].get_session() as session:
        rows = {name: session.get(ServiceRequest, UUID(item["id"])) for name, item in records.items()}
        for row in rows.values():
            row.status = "IN_PROGRESS"
            row.sla_started_at = now - timedelta(hours=2)
            row.sla_duration_minutes = 60
            row.sla_policy_snapshot = {}
        rows["older"].sla_started_at = now - timedelta(hours=4)
        rows["urgent"].priority = "URGENT"
        rows["urgent"].sla_pauses = [{
            "started_at": (now - timedelta(minutes=105)).isoformat(),
            "ended_at": (now - timedelta(minutes=75)).isoformat(),
        }]
        rows["paused"].sla_pauses = [{"started_at": (now - timedelta(minutes=20)).isoformat()}]
        rows["resumed"].sla_pauses = [{
            "started_at": (now - timedelta(minutes=110)).isoformat(),
            "ended_at": (now - timedelta(minutes=20)).isoformat(),
        }]
        rows["calendar"].sla_policy_snapshot = {
            "weekdays": [(now.isoweekday() + 3) % 7 + 1], "opens_minute": 480, "closes_minute": 1020,
        }
        rows["closed"].status = "CLOSED"
        urgent = rows["urgent"]
        complaint = CaseRecord(
            tenant_id=urgent.tenant_id, site_id=urgent.site_id, building_id=urgent.building_id,
            source_service_request_id=urgent.id, reason="Cần xác minh cách tiếp nhận.",
            created_by_id=urgent.created_by_id, updated_by_id=urgent.updated_by_id,
        )
        outside = Building(site_id=urgent.site_id, name="Tòa ngoài phạm vi", code="QA-OTHER")
        session.add_all([complaint, outside])
        session.flush()
        outside_request = insert_request(
            session, tenant=case["tenant"], site=case["sites"][0], building=outside, unit=None,
            category=case["categories"][0], actor=case["accounts"]["director"], suffix="attention-outside",
            created_at=now - timedelta(days=2),
        )
        outside_id, complaint_id = str(outside_request.id), str(complaint.id)
        session.commit()

    client, headers = case["client"], case["auth"]["cskh"]
    overview_path = "/api/v1/staff/overview"
    path = f"{overview_path}/queues/request_attention"
    stats = client.get(overview_path, params={"role": "cskh"}, headers=headers)
    assert stats.status_code == 200, stats.text
    assert stats.json()["queues"]["request_attention"] == 2
    for page, name in ((1, "urgent"), (2, "older")):
        response = client.get(path, params={"role": "cskh", "page": page, "page_size": 1}, headers=headers)
        assert response.status_code == 200, response.text
        assert response.json()["total"] == 2
        (item,) = response.json()["items"]
        assert item["target_id"] == records[name]["id"] and item["target_id"] != outside_id
    response = client.get(path, params={"role": "cskh"}, headers=headers)
    signals = response.json()["items"][0]["attention_signals"]
    assert [signal["code"] for signal in signals] == ["SLA_OVERDUE", "COMPLAINT_OPEN"]
    assert datetime.fromisoformat(signals[0]["since"]) == now - timedelta(minutes=30)
    assert signals[1]["source_id"] == complaint_id and signals[1]["reason"] == "Cần xác minh cách tiếp nhận."
    detail_path = f'/api/v1/service-requests/{records["urgent"]["id"]}'
    assert client.get(detail_path, headers=headers).json()["attention_signals"] == signals
    assert client.get(path, params={"role": "technical_lead"}, headers=case["auth"]["lead"]).status_code == 404


def test_staff_overview_surfaces_all_operational_queues_across_roles(r2_case):
    """Every staff dashboard surfaces all pending operational queues within RBAC & building scope."""
    case = r2_case
    now = datetime.now(UTC).replace(microsecond=0)
    today = date.today()
    secret = case["settings"].auth_secret()

    def mk_account(role_name: str, *, site_id, building_id):
        with case["database"].get_session() as session:
            acc = Account(
                tenant_id=case["tenant"].id,
                username=f"ov_{role_name}_{uuid4().hex[:8]}",
                full_name=f"Overview {role_name}",
                hashed_password=case["accounts"]["director"].hashed_password,
                is_active=True,
            )
            session.add(acc)
            session.flush()
            session.add(AccountRole(
                account_id=acc.id,
                role=role_name,
                site_id=site_id,
                building_id=building_id,
            ))
            session.commit()
        token = mint_session_token(
            case["database"],
            acc.id,
            secret,
            claims={"active_site_id": str(case["sites"][0].id)},
        )
        return acc, {"Authorization": f"Bearer {token}"}

    admin_acc, admin_headers = mk_account("admin", site_id=None, building_id=None)
    comm_acc, comm_headers = mk_account("commercial_manager", site_id=case["sites"][0].id, building_id=None)
    cleaner_acc, cleaner_headers = mk_account("cleaning", site_id=case["sites"][0].id, building_id=case["buildings"][0].id)
    security_acc, security_headers = mk_account("security", site_id=case["sites"][0].id, building_id=case["buildings"][0].id)
    resident_acc, _ = mk_account("resident", site_id=case["sites"][0].id, building_id=case["buildings"][0].id)

    with case["database"].get_session() as session:
        tenant = case["tenant"]
        site = case["sites"][0]
        building = case["buildings"][0]
        unit = case["units"][0]
        cskh = case["accounts"]["cskh"]
        director = case["accounts"]["director"]
        lead = case["accounts"]["lead"]
        accountant = case["accounts"]["accountant"]

        person = Person(
            tenant_id=tenant.id,
            full_name="Resident Overview Check",
            phone_masked="090***0001",
            email_masked="ov***@example.com",
        )
        session.add(person)
        session.flush()

        # CSKH & Director portal queues
        dossier_move = PortalDossier(
            tenant_id=tenant.id, site_id=site.id, building_id=building.id, unit_id=unit.id,
            account_id=resident_acc.id, person_id=person.id, kind="MOVE_IN",
            title="Hồ sơ nhận nhà căn R2-0101", data={}, status="SUBMITTED", valid_from=today,
        )
        dossier_liability = PortalDossier(
            tenant_id=tenant.id, site_id=site.id, building_id=building.id, unit_id=unit.id,
            account_id=resident_acc.id, person_id=person.id, kind="LIABILITY_CHANGE",
            title="Thay đổi chủ thể công nợ", data={}, status="SUBMITTED", valid_from=today,
        )
        session.add_all([dossier_move, dossier_liability])

        parking_res = PortalResource(
            tenant_id=tenant.id, site_id=site.id, building_id=building.id, account_id=cskh.id,
            kind="PARKING", name="Hầm xe B1", capacity=50, fee_vnd=120_000, deposit_vnd=0, policy={},
        )
        facility_res = PortalResource(
            tenant_id=tenant.id, site_id=site.id, building_id=building.id, account_id=cskh.id,
            kind="FACILITY", name="Sân BBQ tầng mái", capacity=2, fee_vnd=200_000, deposit_vnd=500_000, policy={},
        )
        service_res = PortalResource(
            tenant_id=tenant.id, site_id=site.id, building_id=building.id, account_id=cskh.id,
            kind="SERVICE", name="Gói tập Gym cư dân", capacity=30, fee_vnd=300_000, deposit_vnd=0, policy={},
        )
        session.add_all([parking_res, facility_res, service_res])
        session.flush()

        vehicle = VehicleRegistration(
            tenant_id=tenant.id, site_id=site.id, building_id=building.id, unit_id=unit.id,
            account_id=resident_acc.id, resource_id=parking_res.id,
            plate=f"30K-{uuid4().hex[:5].upper()}", vehicle_type="CAR", status="PENDING", policy_snapshot={},
        )
        booking = FacilityBooking(
            tenant_id=tenant.id, site_id=site.id, building_id=building.id, unit_id=unit.id,
            account_id=resident_acc.id, resource_id=facility_res.id,
            starts_at=now + timedelta(hours=3), ends_at=now + timedelta(hours=5),
            quantity=1, status="CONFIRMED", policy_snapshot={},
        )
        enrollment = ServiceEnrollment(
            tenant_id=tenant.id, site_id=site.id, building_id=building.id, unit_id=unit.id,
            account_id=resident_acc.id, resource_id=service_res.id, status="PENDING", policy_snapshot={},
        )
        parcel = Parcel(
            tenant_id=tenant.id, site_id=site.id, building_id=building.id, unit_id=unit.id,
            recipient_person_id=person.id, parcel_code=f"BP-{uuid4().hex[:6].upper()}",
            recipient_name_snapshot="Nguyen Van C", pin_hash="0" * 64, status="READY_FOR_PICKUP",
            received_at=now - timedelta(hours=1), created_by_id=cskh.id, updated_by_id=cskh.id,
        )
        reconcile = ParkingReconciliation(
            tenant_id=tenant.id, site_id=site.id, building_id=building.id, account_id=cskh.id,
            resource_id=parking_res.id, as_of=now, starts_at=now - timedelta(days=1), ends_at=now,
            policy_reference="POL-PK-1", require_slots=False, digest=hashlib.sha256(uuid4().bytes).hexdigest(),
            snapshot={},
        )
        session.add_all([vehicle, booking, enrollment, parcel, reconcile])
        session.flush()
        discrepancy = ParkingDiscrepancy(
            tenant_id=tenant.id, site_id=site.id, building_id=building.id, account_id=cskh.id,
            resource_id=parking_res.id, report_id=reconcile.id,
            fingerprint=hashlib.sha256(uuid4().bytes).hexdigest(),
            code="UNREGISTERED_PLATE", source={"plate": "30A-99999"}, status="OPEN",
        )
        content = PortalContent(
            tenant_id=tenant.id, site_id=site.id, building_id=building.id, account_id=cskh.id,
            kind="NOTICE", title="Thông báo bảo trì thang máy", body="Bảo trì định kỳ",
            status="SUBMITTED", publish_at=now + timedelta(hours=2),
        )
        rec_resident = AccountRecovery(
            tenant_id=tenant.id, account_id=resident_acc.id, site_id=site.id, status="PENDING",
        )
        rec_privileged = AccountRecovery(
            tenant_id=tenant.id, account_id=accountant.id, site_id=site.id, status="PENDING",
        )
        access_rev = AccessReview(
            tenant_id=tenant.id, site_id=site.id, building_id=None, account_id=director.id,
            target_account_id=resident_acc.id, evidence_reference="SEC-REV-01",
            description="Kiểm tra quyền truy cập cư dân bất thường", target_version=1, status="OPEN",
        )
        portal_dep = PortalDeposit(
            tenant_id=tenant.id, site_id=site.id, building_id=building.id, unit_id=unit.id,
            account_id=resident_acc.id, source_kind="BOOKING", source_id=booking.id,
            required_vnd=500_000, balance_vnd=0, refundable_vnd=0, status="AWAITING_FUNDS",
        )
        session.add_all([discrepancy, content, rec_resident, rec_privileged, access_rev, portal_dep])

        # Commercial ecosystem queues across commercial_manager / director / technical_lead / accountant / security
        node_a = PropertyNode(
            tenant_id=tenant.id, site_id=site.id, building_id=building.id, account_id=comm_acc.id,
            kind="COMMERCIAL_SPACE", code=f"OV-SH-{uuid4().hex[:6]}", name="Shophouse OV-01",
            status="ACTIVE", data={"area_m2": 90},
        )
        node_b = PropertyNode(
            tenant_id=tenant.id, site_id=site.id, building_id=building.id, account_id=comm_acc.id,
            kind="COMMERCIAL_SPACE", code=f"OV-SH-{uuid4().hex[:6]}", name="Shophouse OV-02",
            status="ACTIVE", data={"area_m2": 110},
        )
        session.add_all([node_a, node_b])
        session.flush()

        biz_submitted = CommercialBusiness(
            tenant_id=tenant.id, site_id=site.id, building_id=building.id, account_id=comm_acc.id,
            code=f"BIZ-SUB-{uuid4().hex[:5].upper()}", property_node_id=node_a.id,
            representative_name="Le Minh", representative_phone_masked="091***1111",
            identity_type="TAX_ID", identity_hash=hashlib.sha256(b"tax-sub").hexdigest(),
            brand_name="GreenCoffee Submitted", legal_name="Cong ty GreenCoffee", tax_code="0101234567",
            category="FNB", area_m2=Decimal("90.00"), status="SUBMITTED",
            technical_review_required=True, technical_review_status="PENDING",
            submitted_by_id=comm_acc.id,
        )
        biz_ready_director = CommercialBusiness(
            tenant_id=tenant.id, site_id=site.id, building_id=building.id, account_id=comm_acc.id,
            code=f"BIZ-DIR-{uuid4().hex[:5].upper()}", property_node_id=node_b.id,
            representative_name="Tran Hoa", representative_phone_masked="092***2222",
            identity_type="TAX_ID", identity_hash=hashlib.sha256(b"tax-dir").hexdigest(),
            brand_name="GreenGym TechApproved", legal_name="Cong ty GreenGym", tax_code="0107654321",
            category="GYM", area_m2=Decimal("110.00"), status="TECH_APPROVED",
            technical_review_required=True, technical_review_status="APPROVED",
            submitted_by_id=comm_acc.id, commercial_reviewed_by_id=comm_acc.id, technical_reviewed_by_id=lead.id,
        )
        session.add_all([biz_submitted, biz_ready_director])
        session.flush()

        lic_pending = CommercialBusinessLicense(
            tenant_id=tenant.id, site_id=site.id, building_id=building.id, account_id=comm_acc.id,
            business_id=biz_submitted.id, authority_kind="STATE_AUTHORITY",
            license_type="FOOD_SAFETY_CERT", license_number=f"VSATTP-{uuid4().hex[:5]}",
            issuing_authority="Sở ATTP", issued_on=today, effective_from=today,
            expires_on=today + timedelta(days=365), verification_status="PENDING",
        )
        fitout_pending = CommercialFitoutRequest(
            tenant_id=tenant.id, site_id=site.id, building_id=building.id, account_id=comm_acc.id,
            business_id=biz_submitted.id, code=f"FO-SUB-{uuid4().hex[:5].upper()}",
            work_type="FITOUT", title="Thi công quầy bar", scope_summary="Lắp đặt điện nước quầy bar",
            contractor_name="Nhà thầu A", contractor_contact="0901234567",
            starts_on=today, ends_on=today + timedelta(days=10),
            deposit_required_vnd=15_000_000, deposit_paid_vnd=0, status="SUBMITTED",
        )
        fitout_ready_dir = CommercialFitoutRequest(
            tenant_id=tenant.id, site_id=site.id, building_id=building.id, account_id=comm_acc.id,
            business_id=biz_ready_director.id, code=f"FO-DIR-{uuid4().hex[:5].upper()}",
            work_type="SIGNAGE", title="Lắp biển hiệu mặt tiền", scope_summary="Biển hiệu đèn LED",
            contractor_name="Nhà thầu B", contractor_contact="0907654321",
            starts_on=today, ends_on=today + timedelta(days=5),
            deposit_required_vnd=8_000_000, deposit_paid_vnd=8_000_000, status="TECH_APPROVED",
            commercial_reviewed_by_id=comm_acc.id, technical_approved_by_id=lead.id,
            deposit_confirmed_by_id=accountant.id,
        )
        fitout_active = CommercialFitoutRequest(
            tenant_id=tenant.id, site_id=site.id, building_id=building.id, account_id=comm_acc.id,
            business_id=biz_ready_director.id, code=f"FO-ACT-{uuid4().hex[:5].upper()}",
            work_type="RENOVATION", title="Cải tạo phòng tập", scope_summary="Sơn sửa tường",
            contractor_name="Nhà thầu C", contractor_contact="0908888888",
            starts_on=today, ends_on=today + timedelta(days=7),
            deposit_required_vnd=10_000_000, deposit_paid_vnd=10_000_000, status="IN_PROGRESS",
            commercial_reviewed_by_id=comm_acc.id, technical_approved_by_id=lead.id,
            deposit_confirmed_by_id=accountant.id, approved_by_id=director.id,
        )
        staff_card = CommercialStaffCard(
            tenant_id=tenant.id, site_id=site.id, building_id=building.id, account_id=comm_acc.id,
            business_id=biz_ready_director.id, card_code=f"CARD-{uuid4().hex[:5].upper()}",
            staff_full_name="Pham Thi Nhan Vien", staff_role_title="HLV",
            phone_masked="093***3333", identity_hash=hashlib.sha256(b"card-1").hexdigest(),
            valid_from=today, valid_to=today + timedelta(days=180), status="PENDING",
        )
        compliance_task = CommercialComplianceTask(
            tenant_id=tenant.id, site_id=site.id, building_id=building.id, account_id=comm_acc.id,
            business_id=biz_ready_director.id, kind="SUSPEND_EXPIRED_PERMIT",
            trigger_date=today, due_at=now + timedelta(days=2), status="OPEN",
        )
        policy_draft = CommercialCategoryPolicy(
            tenant_id=tenant.id, site_id=site.id, building_id=building.id, account_id=comm_acc.id,
            category="BEAUTY_SPA", policy_version=1, effective_from=today,
            legal_basis="Quy chế vận hành 2026", status="DRAFT",
        )
        proposal = CommercialAmenityProposal(
            tenant_id=tenant.id, site_id=site.id, building_id=building.id, unit_id=unit.id,
            account_id=resident_acc.id, proposed_by_id=resident_acc.id,
            code=f"PROP-{uuid4().hex[:5].upper()}", category="CLINIC",
            title="Đề xuất nhà thuốc nội khu", description="Mở nhà thuốc trực 24/7", status="OPEN",
        )
        session.add_all([
            lic_pending, fitout_pending, fitout_ready_dir, fitout_active,
            staff_card, compliance_task, policy_draft, proposal,
        ])

        # Technical maintenance due, Cleaning rework, Security incident
        asset = Asset(
            tenant_id=tenant.id, site_id=site.id, building_id=building.id, unit_id=unit.id,
            code=f"OV-AS-{uuid4().hex[:5]}", name="Máy phát điện dự phòng", description="Overview test",
            created_by_id=lead.id, updated_by_id=lead.id,
        )
        session.add(asset)
        session.flush()
        plan = MaintenancePlan(
            tenant_id=tenant.id, site_id=site.id, building_id=building.id, asset_id=asset.id,
            code=f"OV-PL-{uuid4().hex[:5]}", title="Bảo dưỡng máy phát điện", interval_days=30,
            next_due_at=now + timedelta(days=30), checklist_template=[],
            created_by_id=lead.id, updated_by_id=lead.id,
        )
        session.add(plan)
        session.flush()
        occ_due = MaintenanceOccurrence(
            tenant_id=tenant.id, site_id=site.id, building_id=building.id, plan_id=plan.id,
            due_at=now - timedelta(hours=2), status="DUE", created_by_id=lead.id, updated_by_id=lead.id,
        )

        route = CleaningRoute(
            tenant_id=tenant.id, site_id=site.id, building_id=building.id,
            code=f"OV-RT-{uuid4().hex[:5]}", name="Tuyến sảnh B1", created_by_id=lead.id, updated_by_id=lead.id,
        )
        area = CleaningArea(
            tenant_id=tenant.id, site_id=site.id, building_id=building.id,
            code=f"OV-AR-{uuid4().hex[:5]}", name="Sảnh chính tầng 1", created_by_id=lead.id, updated_by_id=lead.id,
        )
        session.add_all([route, area, occ_due])
        session.flush()
        stop = CleaningRouteStop(
            tenant_id=tenant.id, site_id=site.id, building_id=building.id,
            route_id=route.id, cleaning_area_id=area.id, position=1, checklist_template=[],
        )
        shift = CleaningShift(
            tenant_id=tenant.id, site_id=site.id, building_id=building.id, route_id=route.id,
            scheduled_start_at=now - timedelta(hours=2), scheduled_end_at=now + timedelta(hours=2),
            created_by_id=lead.id, updated_by_id=lead.id,
        )
        session.add_all([stop, shift])
        session.flush()
        rework_task = CleaningTask(
            tenant_id=tenant.id, site_id=site.id, building_id=building.id, shift_id=shift.id,
            route_stop_id=stop.id, assigned_to_id=cleaner_acc.id, status="REWORK_REQUIRED",
            created_by_id=lead.id, updated_by_id=lead.id,
        )
        incident = SecurityIncident(
            tenant_id=tenant.id, site_id=site.id, building_id=building.id,
            code=f"OV-INC-{uuid4().hex[:5]}", incident_type="SECURITY", severity="HIGH",
            status="NEW", title="Cảnh báo cửa thoát hiểm tầng hầm", description="Mở quá 5 phút",
            occurred_at=now - timedelta(minutes=20), reported_by_id=security_acc.id,
            created_by_id=security_acc.id, updated_by_id=security_acc.id,
        )
        session.add_all([rework_task, incident])
        occ_due_id = occ_due.id
        session.commit()

    client = case["client"]

    def check_queue(role_name, headers, queue_key, min_count=1):
        ov = client.get("/api/v1/staff/overview", params={"role": role_name}, headers=headers)
        assert ov.status_code == 200, ov.text
        assert ov.json()["queues"][queue_key] >= min_count, (role_name, queue_key, ov.json()["queues"])
        q = client.get(f"/api/v1/staff/overview/queues/{queue_key}", params={"role": role_name}, headers=headers)
        assert q.status_code == 200, (role_name, queue_key, q.text)
        data = q.json()
        assert data["total"] == ov.json()["queues"][queue_key]
        assert len(data["items"]) >= min_count
        return data["items"]

    # 1. CSKH sees all resident-service & parcel queues, excluding finance-only LIABILITY_CHANGE dossiers
    cskh_dossiers = check_queue("cskh", case["auth"]["cskh"], "portal_dossiers")
    assert all(item["kind"] != "LIABILITY_CHANGE" for item in cskh_dossiers)
    assert any(item["title"] == "Hồ sơ nhận nhà căn R2-0101" for item in cskh_dossiers)
    check_queue("cskh", case["auth"]["cskh"], "vehicle_registrations")
    check_queue("cskh", case["auth"]["cskh"], "facility_bookings")
    check_queue("cskh", case["auth"]["cskh"], "service_enrollments")
    check_queue("cskh", case["auth"]["cskh"], "parcels_pending")
    check_queue("cskh", case["auth"]["cskh"], "parking_discrepancies")

    # 2. Admin (tenant admin) sees both privileged & resident recoveries, access reviews, content review
    admin_recoveries = check_queue("admin", admin_headers, "account_recovery", min_count=2)
    assert {item["reference"] for item in admin_recoveries} >= {resident_acc.username, case["accounts"]["accountant"].username}
    check_queue("admin", admin_headers, "access_reviews")
    check_queue("admin", admin_headers, "content_review")

    # 3. Director sees commercial approvals, fitout approval, draft policies, dossiers, content, incidents, and non-privileged recovery ONLY
    check_queue("director", case["auth"]["director"], "commercial_approval")
    check_queue("director", case["auth"]["director"], "commercial_fitout_approval")
    check_queue("director", case["auth"]["director"], "commercial_policy_draft")
    check_queue("director", case["auth"]["director"], "commercial_compliance")
    dir_dossiers = check_queue("director", case["auth"]["director"], "portal_dossiers", min_count=2)
    assert any(item["kind"] == "LIABILITY_CHANGE" for item in dir_dossiers)
    check_queue("director", case["auth"]["director"], "content_review")
    check_queue("director", case["auth"]["director"], "security_incidents_open")
    dir_recoveries = check_queue("director", case["auth"]["director"], "account_recovery", min_count=1)
    assert all(item["reference"] != case["accounts"]["accountant"].username for item in dir_recoveries)

    # 4. Commercial Manager sees submitted businesses, pending licenses (uses verification_status!), fitouts, staff cards, compliance, proposals
    check_queue("commercial_manager", comm_headers, "commercial_submitted")
    lic_items = check_queue("commercial_manager", comm_headers, "license_pending")
    assert lic_items[0]["status"] == "PENDING"
    check_queue("commercial_manager", comm_headers, "fitout_pending")
    check_queue("commercial_manager", comm_headers, "staff_cards_pending")
    check_queue("commercial_manager", comm_headers, "commercial_compliance")
    check_queue("commercial_manager", comm_headers, "amenity_proposals_open")

    # 5. Accountant sees commercial fit-out deposit (with amount_vnd) & portal deposits
    acc_fitouts = check_queue("accountant", case["auth"]["accountant"], "commercial_fitout_deposit")
    assert any(item["amount_vnd"] == 15_000_000 for item in acc_fitouts)
    acc_deps = check_queue("accountant", case["auth"]["accountant"], "portal_deposits")
    assert any(item["amount_vnd"] == 500_000 for item in acc_deps)

    # 6. Technical Lead sees commercial tech review, fitout tech (NO amount_vnd!), maintenance due
    check_queue("technical_lead", case["auth"]["lead"], "commercial_tech_review")
    tech_fitouts = check_queue("technical_lead", case["auth"]["lead"], "commercial_fitout_tech")
    assert all(item["amount_vnd"] is None for item in tech_fitouts)
    check_queue("technical_lead", case["auth"]["lead"], "maintenance_due")

    # 7. Cleaning sees rework task assigned to self
    check_queue("cleaning", cleaner_headers, "cleaning_rework")

    # 8. Security sees incidents, parcels, and active commercial fitouts (NO amount_vnd!)
    check_queue("security", security_headers, "security_incidents_open")
    check_queue("security", security_headers, "parcels_pending")
    sec_fitouts = check_queue("security", security_headers, "commercial_fitout_active")
    assert all(item["amount_vnd"] is None for item in sec_fitouts)

    # 9. Priority items surface at top of StaffOverview + maintenance occurrence deep-link enforces RBAC
    lead_ov = client.get("/api/v1/staff/overview", params={"role": "technical_lead"}, headers=case["auth"]["lead"]).json()
    assert any(item["queue_key"] == "maintenance_due" and item["urgency"] == "critical" for item in lead_ov["priority_items"])
    occ_resp = client.get(f"/api/v1/maintenance/occurrences/{occ_due_id}", headers=case["auth"]["lead"])
    assert occ_resp.status_code == 200, occ_resp.text
    assert occ_resp.json()["id"] == str(occ_due_id)
    assert client.get(f"/api/v1/maintenance/occurrences/{occ_due_id}", headers=case["auth"]["cskh"]).status_code == 403

    # 10. Executive Dashboard include_context=true separates total AR receivable from overdue invoices + drill-down pagination
    with case["database"].get_session() as session:
        tenant = case["tenant"]
        site = case["sites"][0]
        building = case["buildings"][0]
        director = case["accounts"]["director"]
        ar_unit_1 = Unit(building_id=building.id, unit_number=f"OV-U1-{uuid4().hex[:5]}", floor=20, area_m2=60, status="occupied")
        ar_unit_2 = Unit(building_id=building.id, unit_number=f"OV-U2-{uuid4().hex[:5]}", floor=21, area_m2=60, status="occupied")
        session.add_all([ar_unit_1, ar_unit_2])
        session.flush()
        ba1 = BillingAccount(tenant_id=tenant.id, site_id=site.id, building_id=building.id, unit_id=ar_unit_1.id, account_number=f"BA-OV1-{uuid4().hex[:5]}", opened_on=today - timedelta(days=60))
        ba2 = BillingAccount(tenant_id=tenant.id, site_id=site.id, building_id=building.id, unit_id=ar_unit_2.id, account_number=f"BA-OV2-{uuid4().hex[:5]}", opened_on=today - timedelta(days=60))
        pol = FeePolicy(tenant_id=tenant.id, site_id=site.id, building_id=building.id, code=f"FP-{uuid4().hex[:5]}", name="Management Fee")
        period = AccountingPeriod(
            tenant_id=tenant.id, site_id=site.id, building_id=building.id,
            period_key=f"OV-{uuid4().hex[:6]}", period_start=today - timedelta(days=30), period_end=today, cutoff_at=now,
        )
        session.add_all([ba1, ba2, pol, period])
        session.flush()
        pol_ver = FeePolicyVersion(
            tenant_id=tenant.id, site_id=site.id, building_id=building.id, fee_policy_id=pol.id,
            version_number=1, effective_from=today - timedelta(days=60), unit_rate_vnd=5_000,
        )
        session.add(pol_ver)
        session.flush()
        run = BillingRun(
            tenant_id=tenant.id, site_id=site.id, building_id=building.id,
            accounting_period_id=period.id, fee_policy_version_id=pol_ver.id,
            run_key=f"RUN-{uuid4().hex[:6]}", status="POSTED", cutoff_at=now,
        )
        session.add(run)
        session.flush()
        inv_overdue = BillingInvoice(
            tenant_id=tenant.id, site_id=site.id, building_id=building.id,
            billing_account_id=ba1.id, billing_run_id=run.id, accounting_period_id=period.id,
            invoice_number=f"INV-OD-{uuid4().hex[:5]}", issued_on=today - timedelta(days=20),
            due_on=today - timedelta(days=5), status="ISSUED", total_vnd=200_000, outstanding_vnd=200_000,
            created_at=now - timedelta(days=20),
        )
        inv_in_term = BillingInvoice(
            tenant_id=tenant.id, site_id=site.id, building_id=building.id,
            billing_account_id=ba2.id, billing_run_id=run.id, accounting_period_id=period.id,
            invoice_number=f"INV-OK-{uuid4().hex[:5]}", issued_on=today - timedelta(days=2),
            due_on=today + timedelta(days=10), status="ISSUED", total_vnd=350_000, outstanding_vnd=350_000,
            created_at=now - timedelta(days=2),
        )
        session.add_all([
            inv_overdue,
            inv_in_term,
            ArLedgerEntry(
                tenant_id=tenant.id, site_id=site.id, building_id=building.id,
                billing_account_id=ba1.id, accounting_period_id=period.id,
                entry_type="INVOICE_ISSUED", source_type="INVOICE", source_id=uuid4(),
                debit_vnd=200_000, credit_vnd=0, effective_at=now - timedelta(days=20), created_by_id=director.id,
            ),
            ArLedgerEntry(
                tenant_id=tenant.id, site_id=site.id, building_id=building.id,
                billing_account_id=ba2.id, accounting_period_id=period.id,
                entry_type="INVOICE_ISSUED", source_type="INVOICE", source_id=uuid4(),
                debit_vnd=350_000, credit_vnd=0, effective_at=now - timedelta(days=2), created_by_id=director.id,
            ),
        ])
        inv_overdue_number = inv_overdue.invoice_number
        session.commit()

    exec_cutoff = (now + timedelta(minutes=1)).isoformat()
    ctx_resp = client.get(
        "/api/v1/dashboard",
        params={"as_of": exec_cutoff, "include_context": "true"},
        headers=case["auth"]["director"],
    )
    assert ctx_resp.status_code == 200, ctx_resp.text
    ctx_body = ctx_resp.json()
    assert ctx_body["ar_debt_vnd"] >= 550_000
    assert ctx_body["overdue_invoice_debt_vnd"] == 200_000
    assert ctx_body["overdue_invoice_count"] == 1
    assert "previous" in ctx_body and isinstance(ctx_body["buildings"], list)
    assert len(ctx_body["trend"]) == 7
    assert all(
        {"date", "requests_opened", "requests_resolved", "incidents_opened", "cleaning_reworks"} <= set(point.keys())
        for point in ctx_body["trend"]
    )

    od_drill = client.get(
        "/api/v1/dashboard/drill-down/ar_overdue",
        params={"as_of": exec_cutoff, "page": 1, "page_size": 1},
        headers=case["auth"]["director"],
    )
    assert od_drill.status_code == 200, od_drill.text
    od_json = od_drill.json()
    assert od_json["total"] == 1 and od_json["items"][0]["reference"] == inv_overdue_number
    assert od_json["items"][0]["amount_vnd"] == 200_000

    debt_page = client.get(
        "/api/v1/dashboard/drill-down/ar_debt",
        params={"as_of": exec_cutoff, "page": 1, "page_size": 1},
        headers=case["auth"]["director"],
    )
    assert debt_page.status_code == 200, debt_page.text
    debt_page_json = debt_page.json()
    assert debt_page_json["total"] >= 2
    assert len(debt_page_json["items"]) == 1 and debt_page_json["has_more"] is True

    chart_only = client.get(
        "/api/v1/staff/overview",
        params={"role": "director", "period": "30", "chart_only": "true"},
        headers=case["auth"]["director"],
    )
    assert chart_only.status_code == 200, chart_only.text
    chart_json = chart_only.json()
    assert len(chart_json["productivity"]) == 30
    assert chart_json["queues"] == {} and chart_json["priority_items"] == []

    bldg_filtered = client.get(
        "/api/v1/staff/overview",
        params={"role": "director", "building_id": str(building.id)},
        headers=case["auth"]["director"],
    )
    assert bldg_filtered.status_code == 200, bldg_filtered.text
    bldg_json = bldg_filtered.json()
    assert bldg_json["building_id"] == str(building.id)
    assert any(opt["id"] == str(building.id) for opt in bldg_json["buildings"])
    assert bldg_json["queues"]["outstanding_debt"] >= 550_000

    ungranted_bldg = client.get(
        "/api/v1/staff/overview",
        params={"role": "director", "building_id": str(uuid4())},
        headers=case["auth"]["director"],
    )
    assert ungranted_bldg.status_code == 404
