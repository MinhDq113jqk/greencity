"""AI-06 scoping, incident deduplication and read-only evidence on disposable PostgreSQL."""
from datetime import UTC, datetime, timedelta
import os
from uuid import uuid4

import pytest

from app.api import maintenance
from app.models.building import Building
from app.models.maintenance import Asset, MaintenanceHistory, MaintenanceOccurrence, MaintenancePlan
from app.models.service import ServiceRequest, WorkOrder
from test_r2_integration import r2_case

pytestmark = pytest.mark.skipif(
    os.getenv("GREENCITY_ISOLATED_SECURITY_TESTS") != "1", reason="Disposable PostgreSQL only",
)
RISK = "/api/v1/ai/maintenance/risk-insights"


@pytest.mark.parametrize("r2_case", ["independent_sessions"], indirect=True)
def test_maintenance_risk_counts_distinct_scoped_incidents_and_links_to_evidence(r2_case, monkeypatch):
    case = r2_case
    client = case["client"]
    now = datetime(2026, 12, 3, 4, tzinfo=UTC)
    lead = case["auth"]["lead"]
    building, other_site_building = case["buildings"]
    actor = case["accounts"]["cskh"].id
    scope = dict(tenant_id=case["tenant"].id, site_id=case["sites"][0].id, building_id=building.id)
    owners = dict(created_by_id=actor, updated_by_id=actor)
    monkeypatch.setattr("app.api.maintenance.utc_now", lambda: now)
    monkeypatch.setattr(case["settings"], "ai_predictive_maint_enabled", False)
    monkeypatch.setattr(case["settings"], "ai_maintenance_repeat_min_incidents", 3)

    def read(headers=lead, **params):
        return client.get(RISK, headers=headers, params={"building_id": str(building.id), **params})

    disabled = read()
    assert disabled.status_code == 200 and disabled.json()["enabled"] is False
    assert disabled.headers["cache-control"] == "private, no-store"
    assert read(case["auth"]["tech"]).status_code == 403
    assert read(building_id=str(other_site_building.id)).status_code == 404

    with case["database"].get_session() as session:
        other_building = Building(site_id=scope["site_id"], name="Synthetic restricted building", code="AI06-B")
        session.add(other_building)
        session.flush()

        def asset(code, status="ACTIVE", building_id=building.id):
            record = Asset(**{**scope, "building_id": building_id}, **owners, code=code, name=code, status=status)
            session.add(record)
            session.flush()
            return record

        first, second, empty, retired = (
            asset("AI06-PUMP"), asset("AI06-FAN"), asset("AI06-EMPTY"), asset("AI06-RETIRED", "RETIRED")
        )
        outside = asset("AI06-OUTSIDE", building_id=other_building.id)

        def request(days, *, parent=None, status="RESOLVED", cause=None):
            opened = now - timedelta(days=days)
            record = ServiceRequest(
                **scope, **owners, code=f"AI06-R-{uuid4().hex[:10]}", title="Synthetic technical incident",
                description="Synthetic fixture", category_id=case["categories"][0].id, owner_account_id=actor,
                created_at=opened, sla_started_at=opened, sla_duration_minutes=60, status=status,
                linked_request_id=parent.id if parent else None, link_type="DUPLICATE" if parent else None,
                link_reason="Synthetic duplicate" if parent else None, repeat_cause=cause,
            )
            session.add(record)
            session.flush()
            return record

        def order(source, device=None, *, status="COMPLETED", minutes=1, occurrence=None):
            record = WorkOrder(
                **scope, **owners, code=f"AI06-W-{uuid4().hex[:10]}", title="Synthetic work",
                description="Synthetic fixture", asset_id=device.id if device else None, status=status,
                service_request_id=source.id if source else None,
                maintenance_occurrence_id=occurrence.id if occurrence else None,
                created_at=(source.created_at if source else now - timedelta(days=10)) + timedelta(minutes=minutes),
            )
            session.add(record)
            session.flush()
            return record

        primary = request(2, cause="Phớt bơm đã mòn")
        order(primary, first)
        latest_order = order(primary, first, minutes=2)
        order(primary)
        order(request(40), first)
        order(request(90), first)
        order(request(91), first)
        order(request(-1), first)
        order(request(3, parent=primary), first)
        order(request(3, status="CANCELLED"), first)
        order(request(4), first, status="DRAFT")
        order(request(4), first, status="CANCELLED")
        order(request(6), second)
        order(request(21), second)
        order(request(7), retired)
        order(request(8))

        due = now + timedelta(days=8)
        plan = MaintenancePlan(**scope, **owners, asset_id=first.id, code="AI06-PLAN", title="Synthetic plan",
                               interval_days=30, next_due_at=due, checklist_template=[])
        session.add(plan)
        session.flush()
        occurrence = MaintenanceOccurrence(**scope, **owners, plan_id=plan.id, due_at=now - timedelta(days=10))
        session.add(occurrence)
        session.flush()
        scheduled_work = order(None, first, occurrence=occurrence)
        last_completed = now - timedelta(days=9)
        session.add(MaintenanceHistory(
            tenant_id=scope["tenant_id"], site_id=scope["site_id"], asset_id=first.id,
            occurrence_id=occurrence.id, work_order_id=scheduled_work.id, performed_by_id=actor,
            accepted_by_id=actor, result_summary="Synthetic maintenance", completed_at=last_completed,
        ))
        session.commit()

    detail = f"{RISK}/{first.id}/incidents"
    disabled_detail = client.get(detail, headers=lead)
    assert disabled_detail.status_code == 200 and disabled_detail.json()["status"] == "DISABLED"
    assert disabled_detail.json()["items"] == []
    monkeypatch.setattr(case["settings"], "ai_predictive_maint_enabled", True)
    report = read()
    assert report.status_code == 200, report.text
    data = report.json()
    assert (data["active_assets"], data["assets_with_incidents"], data["unlinked_request_count"], data["total"]) == (3, 2, 1, 1)
    alert, = data["items"]
    assert alert["asset_id"] == str(first.id) and alert["incident_count"] == 3
    assert datetime.fromisoformat(alert["next_plan_due_at"]) == due
    assert datetime.fromisoformat(alert["last_maintenance_at"]) == last_completed
    assert datetime.fromisoformat(alert["latest_incident_at"]) == primary.created_at
    assert read(case["auth"]["director"]).status_code == 200
    assert read(building_id=str(other_building.id)).status_code == 404

    evidence = client.get(detail, headers=lead, params={"page_size": 1}).json()
    assert evidence["total"] == 3
    assert evidence["items"] == [{
        "work_order_id": str(latest_order.id), "work_order_code": latest_order.code,
        "request_code": primary.code, "occurred_at": evidence["items"][0]["occurred_at"],
        "recorded_cause": "Phớt bơm đã mòn",
    }]
    other_page = client.get(detail, headers=lead, params={"page_size": 1, "page": 2}).json()
    assert other_page["items"][0]["recorded_cause"] is None
    last_page = client.get(detail, headers=lead, params={"page_size": 1, "page": 4}).json()
    assert last_page["page"] == 3 and len(last_page["items"]) == 1
    assert client.get(f"{RISK}/{outside.id}/incidents", headers=lead).status_code == 404
    assert client.get(detail, headers=case["auth"]["tech"]).status_code == 403
    empty_page = client.get(f"{RISK}/{empty.id}/incidents", headers=lead, params={"page": 2}).json()
    assert empty_page["page"] == 1 and empty_page["items"] == []
    assert client.get(f"/api/v1/work-orders/{latest_order.id}", headers=lead).status_code == 200
    with case["database"].get_session() as session:
        assert session.get(WorkOrder, latest_order.id).version == 1

    monkeypatch.setattr(case["settings"], "ai_maintenance_repeat_min_incidents", 2)
    ranked = read(page=2, page_size=1).json()
    assert ranked["total"] == 2 and ranked["items"][0]["asset_id"] == str(second.id)

    # A concurrent edit after the scope check is visible on the next request only.
    building_scope = maintenance.building_scope

    def cancel_during_read(session, context, building_id, roles):
        record = building_scope(session, context, building_id, roles)
        with case["database"].get_session() as writer:
            writer.get(ServiceRequest, primary.id).status = "CANCELLED"
            writer.commit()
        return record

    monkeypatch.setattr(case["settings"], "ai_maintenance_repeat_min_incidents", 3)
    with monkeypatch.context() as patch:
        patch.setattr(maintenance, "building_scope", cancel_during_read)
        existing_snapshot = read().json()
    assert existing_snapshot["total"] == 1 and existing_snapshot["items"][0]["incident_count"] == 3
    refreshed = read(page=2, page_size=1).json()
    assert refreshed["page"] == 1 and refreshed["total"] == 0 and refreshed["items"] == []
