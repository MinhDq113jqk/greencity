"""Read-only dispatch suggestions verified on an isolated PostgreSQL database."""

from datetime import UTC, datetime, timedelta
import os
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select

from app.models.account import Account, AccountRole
from app.models.building import Building
from app.models.operational_control import OperationsRecord
from app.models.service import ServiceRequest, WorkOrder
from sad_assignment_support import prepare_worker
from test_r2_integration import create_request, create_work_order, r2_case


pytestmark = [pytest.mark.integration, pytest.mark.skipif(
    os.getenv("GREENCITY_ISOLATED_SECURITY_TESTS") != "1",
    reason="Dispatch suggestions require disposable PostgreSQL",
)]


def test_dispatch_suggestions_rank_current_workload_and_shift_without_assigning(r2_case, monkeypatch):
    case = r2_case
    site, building = case["sites"][0], case["buildings"][0]
    requester = case["accounts"]["cskh"]
    now = datetime.now(UTC)
    site_scope = dict(tenant_id=case["tenant"].id, site_id=site.id)
    with case["database"].get_session() as session:
        outsider_building = Building(site_id=site.id, code="DISPATCH-OTHER", name="Tòa ngoài phạm vi")
        session.add(outsider_building)
        session.flush()
        for label, building_id in (("busy", building.id), ("off_shift", building.id), ("outside", outsider_building.id)):
            person = Account(tenant_id=case["tenant"].id, username=f"dispatch_{uuid4().hex}",
                             full_name=label, hashed_password="test-only")
            session.add(person)
            session.flush()
            session.add(AccountRole(account_id=person.id, site_id=site.id, building_id=building_id, role="technician"))
            case["accounts"][label] = person
        session.commit()
    people = case["accounts"]
    shift_hours = {"maker": 6, "tech_other": 2, "tech": 7, "busy": 8, "off_shift": -1}
    for label in shift_hours:
        prepare_worker(case, people[label], building.id, "repair")

    request = create_request(case, "dispatch")
    target = create_work_order(case, request["id"], "dispatch")
    offered = create_work_order(case, request["id"], "dispatch-pending")
    stale = create_work_order(case, request["id"], "dispatch-stale")
    with case["database"].get_session() as session:
        profiles = {
            item.data["account_id"]: str(item.id) for item in session.scalars(select(OperationsRecord).where(
                OperationsRecord.kind == "STAFF", OperationsRecord.building_id == building.id,
            ))
        }
        by_profile = {profiles[str(people[label].id)]: label for label in shift_hours}
        for roster in session.scalars(select(OperationsRecord).where(
            OperationsRecord.kind == "ROSTER", OperationsRecord.building_id == building.id,
            OperationsRecord.data["staff_id"].as_string().in_(by_profile),
        )):
            label = by_profile[roster.data["staff_id"]]
            roster.data = {**roster.data, "ends_at": (now + timedelta(hours=shift_hours[label])).isoformat()}
        for label, statuses in (("busy", ["ASSIGNED", "IN_PROGRESS"]), ("maker", ["WAITING_ACCEPTANCE"])):
            for status in statuses:
                session.add(WorkOrder(
                    **site_scope, building_id=building.id, service_request_id=UUID(request["id"]),
                    code=f"WO-LOAD-{uuid4().hex[:8]}", title="Tải công việc giả lập", description="Kiểm thử",
                    status=status, assigned_to_id=people[label].id, created_by_id=requester.id, updated_by_id=requester.id,
                ))
        session.commit()

    client, lead = case["client"], case["auth"]["lead"]

    def assign(order, worker, token=None):
        return client.post(f"/api/v1/work-orders/{order['id']}/assign", headers=lead, json={
            "assignee_id": str(people[worker].id), "expected_version": order["version"],
            "dispatch_preview": token,
        })

    assert assign(offered, "tech").status_code == 200
    assert assign(stale, "tech_other").status_code == 200
    with case["database"].get_session() as session:
        session.get(WorkOrder, UUID(stale["id"])).version += 1
        session.commit()

    path = f"/api/v1/work-orders/{target['id']}"
    candidates_path = f"{path}/assignees"
    preview = client.get(candidates_path, headers=lead, params={"include_eligibility": True})
    assert preview.status_code == 200, preview.text
    candidates = {person["id"]: person for person in preview.json()}
    proposed = sorted((item for item in candidates.values() if item.get("recommendation")),
                      key=lambda item: item["recommendation"]["rank"])
    assert [item["id"] for item in proposed] == [str(people[label].id) for label in ("maker", "tech_other", "tech")]
    assert [{key: item["recommendation"][key] for key in ("rank", "active_orders", "pending_offers")}
            for item in proposed] == [
        {"rank": 1, "active_orders": 0, "pending_offers": 0},
        {"rank": 2, "active_orders": 0, "pending_offers": 0},
        {"rank": 3, "active_orders": 0, "pending_offers": 1},
    ]
    assert candidates[str(people["busy"].id)]["eligible"] and "recommendation" not in candidates[str(people["busy"].id)]
    assert not candidates[str(people["off_shift"].id)]["eligible"]
    assert proposed[0]["recommendation"]["score"] == 65
    assert proposed[0]["recommendation"]["history_samples"] == 0
    report = client.post(f"/api/v1/ai/work-orders/{target['id']}/recommend-assignees", headers=case["auth"]["director"])
    assert report.status_code == 200, report.text
    assert [item["account_id"] for item in report.json()["recommendations"]] == [item["id"] for item in proposed]
    assert client.post(f"/api/v1/ai/work-orders/{target['id']}/recommend-assignees",
                       headers=case["auth"]["cskh"]).status_code == 403
    assert str(people["outside"].id) not in candidates
    assert client.get(candidates_path, headers=case["auth"]["cskh"], params={"include_eligibility": True}).status_code == 403
    assert all("recommendation" not in item for item in client.get(candidates_path, headers=lead).json())
    after_preview = client.get(path, headers=lead).json()
    assert after_preview["version"] == target["version"] and not after_preview["assignment_pending"]

    # Valid same-group history and work on the same floor change the ranking.
    with case["database"].get_session() as session:
        request_row = session.get(ServiceRequest, UUID(request["id"]))
        for index in range(3):
            session.add(WorkOrder(**site_scope, building_id=building.id, service_request_id=request_row.id,
                code=f"WO-HISTORY-{uuid4().hex[:8]}", title="Đã xử lý cùng nhóm", description="Synthetic",
                status="COMPLETED", completed_at=now-timedelta(minutes=index+1),
                assigned_to_id=people["tech_other"].id, created_by_id=requester.id, updated_by_id=requester.id))
        session.commit()
    historical_preview = client.get(candidates_path, headers=lead, params={"include_eligibility": True}).json()
    ranked_first = next(item for item in historical_preview if item.get("dispatch_preview"))
    assert ranked_first["id"] == str(people["tech_other"].id)
    assert ranked_first["recommendation"]["history_samples"] == 3
    assert ranked_first["recommendation"]["same_area"]

    # A previously recommended technician must pass the same checks again on save.
    with case["database"].get_session() as session:
        roster = session.scalar(select(OperationsRecord).where(
            OperationsRecord.kind == "ROSTER",
            OperationsRecord.data["staff_id"].as_string() == profiles[str(people["maker"].id)],
        ))
        roster.data = {**roster.data, "ends_at": (now - timedelta(minutes=1)).isoformat()}
        session.commit()
    assert assign(target, "maker").status_code == 409
    accepted = assign(target, "tech_other", ranked_first["dispatch_preview"])
    assert accepted.status_code == 200 and accepted.json()["assignment_pending"]
    remaining = client.get(candidates_path, headers=lead, params={"include_eligibility": True})
    assert remaining.status_code == 200
    assert all("recommendation" not in item for item in remaining.json())

    baseline = create_work_order(case, request["id"], "dispatch-baseline")
    with case["database"].get_session() as session:
        session.get(WorkOrder, UUID(baseline["id"])).created_at = now - timedelta(minutes=5)
        session.commit()
    monkeypatch.setattr(client.app.state.settings, "ai_dispatch_enabled", False)
    assert assign(baseline, "tech_other").status_code == 200
    metrics = client.get("/api/v1/ai/work-orders/dispatch-metrics", headers=lead,
                         params={"building_id": str(building.id)}).json()
    assert metrics["suggested"]["with_recommendations"] == 1
    assert metrics["suggested"]["assignments"] == 1
    assert metrics["enabled_without_preview"] == 2
    assert metrics["suggested"]["top_three_acceptance_percent"] == 100
    assert metrics["baseline"]["assignments"] == 1
    assert metrics["assignment_time_improvement_percent"] is not None
    assert metrics["suggested"]["workload_samples"] >= 1
