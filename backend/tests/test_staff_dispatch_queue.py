"""Verify the AI-04 current-shift queue through each role's normal API."""
import os
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select

from app.models.account import AccountRole
from app.models.operational_control import OperationsRecord
from app.models.operations import (
    CleaningArea, CleaningRoute, CleaningRouteStop, CleaningShift, CleaningTask, PatrolPoint, PatrolWindow, SecurityShift,
)
from app.models.service import ServiceRequest, WorkOrder
from app.services.staff_dispatch_queue import RecommendedTask, order_tasks
from sad_assignment_support import prepare_worker
from test_r2_integration import create_request, create_work_order, r2_case


def test_queue_groups_nearby_tasks_only_within_a_deadline_and_priority_band():
    now = datetime.now(UTC)
    building_id = uuid4()

    def task(title, minutes, priority, place):
        item_id = uuid4()
        return RecommendedTask(id=item_id, target_id=item_id, title=title, building_id=building_id,
                               due_at=now + timedelta(minutes=minutes), priority=priority,
                               position_key=place, status="ASSIGNED")

    tasks = [task("A First", 5, "URGENT", "A"), task("A Nearby", 9, "URGENT", "A"),
             task("B Similar", 8, "URGENT", "B"), task("A Later", 20, "URGENT", "A"),
             task("B Overdue", -1, "LOW", "B"), task("A Lower", 4, "MEDIUM", "A")]
    items = order_tasks(tasks, now, 20)
    assert [item.title for item in items] == ["B Overdue", "A First", "A Nearby", "B Similar", "A Lower", "A Later"]
    assert "OVERDUE" in items[0].reason_codes and "SAME_AREA" in items[2].reason_codes


@pytest.mark.integration
@pytest.mark.skipif(os.getenv("GREENCITY_ISOLATED_SECURITY_TESTS") != "1", reason="Disposable PostgreSQL required")
def test_current_shift_recommendations_cover_three_roles_and_keep_personal_scope(r2_case, monkeypatch):
    case = r2_case
    client, auth, accounts = case["client"], case["auth"], case["accounts"]
    now = datetime.now(UTC)
    worker, other = accounts["tech"], accounts["tech_other"]
    site, building = case["sites"][0], case["buildings"][0]
    scope = dict(tenant_id=case["tenant"].id, site_id=site.id, building_id=building.id)
    prepare_worker(case, worker, building.id, "repair")
    request = create_request(case, "recommended-queue")
    order = create_work_order(case, request["id"], "recommended-queue")
    other_order = create_work_order(case, request["id"], "recommended-queue-other")
    with case["database"].get_session() as session:
        session.add_all([AccountRole(account_id=worker.id, site_id=site.id, building_id=building.id, role=role)
                         for role in ("cleaning", "security")])
        resident_request = session.get(ServiceRequest, UUID(request["id"]))
        resident_request.priority = "URGENT"
        for assignment, person in ((order, worker), (other_order, other)):
            record = session.get(WorkOrder, UUID(assignment["id"]))
            record.assigned_to_id, record.status = person.id, "ASSIGNED"

        area = CleaningArea(**scope, code="AI04-CLEAN", name="Sảnh vệ sinh")
        route = CleaningRoute(**scope, code="AI04-ROUTE", name="Tuyến kiểm thử")
        point = PatrolPoint(**scope, code="AI04-PATROL", name="Sảnh an ninh")
        guard = SecurityShift(**scope, assigned_to_id=worker.id, status="IN_PROGRESS",
                              scheduled_start_at=now-timedelta(hours=1), scheduled_end_at=now+timedelta(hours=1))
        session.add_all([area, route, point, guard])
        session.flush()
        stop = CleaningRouteStop(**scope, route_id=route.id, cleaning_area_id=area.id,
                                 position=1, checklist_template=[])
        shift = CleaningShift(**scope, route_id=route.id, status="PLANNED",
                              scheduled_start_at=now-timedelta(hours=1), scheduled_end_at=now+timedelta(hours=1))
        session.add_all([stop, shift])
        session.flush()
        clean = CleaningTask(**scope, shift_id=shift.id, route_stop_id=stop.id, assigned_to_id=worker.id, status="ASSIGNED")
        patrol = PatrolWindow(**scope, security_shift_id=guard.id, patrol_point_id=point.id,
                              window_start_at=now-timedelta(minutes=5), window_end_at=now+timedelta(minutes=20))
        future = PatrolWindow(**scope, security_shift_id=guard.id, patrol_point_id=point.id,
                              window_start_at=now+timedelta(minutes=30), window_end_at=now+timedelta(minutes=50))
        session.add_all([clean, patrol, future])
        session.commit()

    def queue(role, actor="tech"):
        return client.get("/api/v1/ai/staff/recommended-queue", headers=auth[actor], params={"role": role})

    assert queue("technician").json()["items"] == []
    assert queue("cleaning").json()["items"] == []
    with case["database"].get_session() as session:
        profile = session.scalar(select(OperationsRecord).where(
            OperationsRecord.kind == "STAFF", OperationsRecord.building_id == building.id,
            OperationsRecord.data["account_id"].as_string() == str(worker.id),
        ))
        roster = session.scalar(select(OperationsRecord).where(
            OperationsRecord.kind == "ROSTER", OperationsRecord.building_id == building.id,
            OperationsRecord.data["staff_id"].as_string() == str(profile.id),
        ))
        for target_type, target_id in (("WORK_ORDER", order["id"]), ("CLEANING", clean.id)):
            session.add(OperationsRecord(**scope, account_id=worker.id, kind="WORK_ASSIGNMENT",
                title="Đã nhận việc kiểm thử", status="COMPLETED", data={
                    "target_type": target_type, "target_id": str(target_id), "roster_id": str(roster.id),
                    "required_skill": "repair",
                }))
        session.commit()

    for role, expected_id in (("technician", order["id"]), ("cleaning", str(clean.id)), ("security", str(patrol.id))):
        response = queue(role)
        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["enabled"] and payload["total"] == 1
        assert [item["id"] for item in payload["items"]] == [expected_id]
        assert payload["items"][0]["reason_codes"]
    assert queue("security", "tech_other").status_code == 403
    assert queue("technician", "tech_other").json()["items"] == []
    assert queue("security").json()["items"][0]["target_id"] == str(guard.id)
    with case["database"].get_session() as session:
        roster = session.get(OperationsRecord, roster.id)
        roster.data = {**roster.data, "ends_at": (now - timedelta(minutes=1)).isoformat()}
        session.commit()
    assert queue("technician").json()["items"] == []
    assert queue("cleaning").json()["items"] == []
    monkeypatch.setattr(client.app.state.settings, "ai_dispatch_enabled", False)
    assert queue("technician").json()["enabled"] is False
