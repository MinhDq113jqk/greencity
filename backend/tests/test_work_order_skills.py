"""Exercise qualification settings and the resident work order lifecycle on PostgreSQL."""
import os
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.models.building import Building
from app.models.maintenance import Asset, MaintenanceOccurrence, MaintenancePlan
from app.models.operational_control import OperationsRecord
from app.models.platform import AuditEvent
from app.models.service import WorkOrder
from sad_assignment_support import prepare_worker
from test_r2_integration import create_request, create_work_order, r2_case, with_key


pytestmark = [pytest.mark.integration, pytest.mark.skipif(
    os.getenv("GREENCITY_ISOLATED_SECURITY_TESTS") != "1",
    reason="Skill rules require disposable PostgreSQL",
)]


def test_resident_work_order_skill_is_checked_at_preview_assignment_and_acknowledgement(r2_case):
    case = r2_case
    client, people, auth = case["client"], case["accounts"], case["auth"]
    site, building = case["sites"][0], case["buildings"][0]
    category = case["categories"][0]
    for worker in ("tech", "tech_other", "maker"):
        prepare_worker(case, people[worker], building.id, "repair")

    original_skill = "  Điện dân dụng  "
    with case["database"].get_session() as session:
        category = session.merge(category)
        category.building_id = None  # One category may be used by multiple buildings.
        second_building = Building(site_id=site.id, code="SKILLS-B2", name="Other building")
        session.add_all([second_building, OperationsRecord(
            tenant_id=case["tenant"].id, site_id=site.id, building_id=building.id,
            account_id=people["director"].id, kind="MASTER_DATA", title="Synthetic qualifications", status="APPROVED",
            data={"catalog": "SKILL", "valid_from": "2025-01-01", "valid_to": None, "entries": [
                {"code": "ELECTRIC", "name": "Điện", "active": True},
                {"code": "WATER", "name": "Cấp nước", "active": True},
                {"code": "RETIRED", "name": "Mã ngừng dùng", "active": False},
            ]},
        )])
        profiles = {item.data["account_id"]: item for item in session.scalars(
            select(OperationsRecord).where(OperationsRecord.kind == "STAFF", OperationsRecord.building_id == building.id)
        )}
        profile = profiles[str(people["maker"].id)]
        profile.data = {**profile.data, "skills": ["repair", original_skill]}
        canonical = profiles[str(people["tech"].id)]
        canonical.data = {**canonical.data, "skills": ["repair", "ELECTRIC", "WATER"]}
        session.commit()

    settings_path = "/api/v1/portal/operations/work-order-skills"
    rule_path = f"{settings_path}/{building.id}/categories/{category.id}"
    request = create_request(case, "skills")
    order = create_work_order(case, request["id"], "skills")
    order_path = f"/api/v1/work-orders/{order['id']}"

    def settings(building_id=building.id, actor="director"):
        return client.get(settings_path, headers=auth[actor], params={"building_id": str(building_id)})

    def update_rule(version, code, *, path=rule_path, actor="director"):
        return client.post(path, headers=auth[actor], json={
            "expected_version": version, "skill_code": code, "reason": "Rà soát yêu cầu công việc.",
        })

    def map_skill(version, code):
        return client.post(f"{settings_path}/staff/{profile.id}", headers=auth["director"], json={
            "expected_version": version, "original_skill": original_skill, "skill_code": code,
            "reason": "Đối chiếu chuyên môn trong hồ sơ.",
        })

    def candidates():
        response = client.get(f"{order_path}/assignees", headers=auth["lead"], params={"include_eligibility": True})
        assert response.status_code == 200, response.text
        return {item["id"]: item for item in response.json()}

    def assign(worker, work_version, rule_version):
        return client.post(f"{order_path}/assign", headers=auth["lead"], json={
            "assignee_id": str(people[worker].id), "expected_version": work_version,
            "expected_skill_rule_version": rule_version,
        })

    def pending_assignment():
        with case["database"].get_session() as session:
            return session.scalar(select(OperationsRecord).where(
                OperationsRecord.kind == "WORK_ASSIGNMENT", OperationsRecord.status == "APPROVED",
                OperationsRecord.data["target_id"].as_string() == order["id"],
            ))

    def acknowledge(assignment, worker):
        return client.post(f"/api/v1/portal/operations/my-work/{assignment.id}/acknowledge",
                           headers=with_key(case, worker, f"skill-ack-{uuid4().hex}"), json={
                               "action": "ACCEPT_TECHNICAL_WORK", "expected_version": assignment.version,
                               "reason": "Xác nhận nhận phiếu kỹ thuật.",
                           })

    def check_error(response, status, code):
        assert response.status_code == status, response.text
        assert response.json()["error"]["code"] == code

    assert order["assignment_skill_requirement"] == {"version": 0, "code": None, "name": None}
    assert candidates()[str(people["tech_other"].id)]["eligible"]
    listed = settings().json()
    assert {item["code"] for item in listed["skills"]} == {"ELECTRIC", "WATER"}
    assert any(item["original_skill"] == original_skill and item["mapped_code"] is None
               for item in listed["staff_skill_review"])
    assert settings(actor="lead").status_code == 200
    assert settings(case["buildings"][1].id, actor="lead").status_code == 404
    assert settings(case["buildings"][1].id).status_code == 404
    for denied in ("cskh", "tech", "accountant"):
        assert settings(actor=denied).status_code == 403, denied
        assert update_rule(0, "ELECTRIC", actor=denied).status_code == 403, denied
    check_error(update_rule(0, "RETIRED"), 422, "ERR-WORK-SKILL-CATALOG")
    assert update_rule(0, "ELECTRIC").json() == {"version": 1, "code": "ELECTRIC", "name": "Điện"}
    assert settings(second_building.id).json()["categories"][0]["requirement"]["version"] == 0
    check_error(update_rule(0, "WATER"), 409, "ERR-CONFLICT")
    check_error(assign("tech", order["version"], 0), 409, "ERR-CONFLICT")

    first_preview = candidates()
    assert first_preview[str(people["tech"].id)]["eligible"]
    for worker in ("tech_other", "maker"):
        missing = first_preview[str(people[worker].id)]
        assert not missing["eligible"] and "Điện (ELECTRIC)" in missing["reason"]
        assert "recommendation" not in missing
    check_error(assign("tech_other", order["version"], 1), 409, "ERR-WORK-SKILL-REQUIRED")
    assert map_skill(profile.version, "ELECTRIC").json()["version"] == profile.version + 1
    assert candidates()[str(people["maker"].id)]["eligible"]
    issued = assign("maker", order["version"], 1)
    assert issued.status_code == 200, issued.text
    first = pending_assignment()
    assert first.data["work_order_skill_requirement"]["code"] == "ELECTRIC"
    assert issued.json()["assignment_pending"]
    assert map_skill(profile.version + 1, None).status_code == 200
    check_error(acknowledge(first, "maker"), 409, "ERR-WORK-SKILL-REQUIRED")
    blocked = client.get(order_path, headers=auth["lead"]).json()
    assert blocked["assigned_to_id"] is None
    assert blocked["assignment_needs_redispatch"] and not blocked["assignment_pending"]
    pending = client.get("/api/v1/staff/overview/queues/my_pending_offers", headers=auth["maker"],
                         params={"role": "technician"}).json()
    assert str(first.id) not in {item["id"] for item in pending["items"]}

    assert update_rule(1, "WATER").json()["version"] == 2
    check_error(acknowledge(first, "tech_other"), 404, "ERR-SCOPE-NOTFOUND")
    check_error(acknowledge(first, "maker"), 409, "ERR-WORK-SKILL-RULE-STALE")
    check_error(assign("tech", issued.json()["version"], 1), 409, "ERR-CONFLICT")
    replacement = assign("tech", issued.json()["version"], 2)
    assert replacement.status_code == 200, replacement.text
    second = pending_assignment()
    assert second.id != first.id and second.data["work_order_skill_requirement"]["version"] == 2
    accepted = acknowledge(second, "tech")
    assert accepted.status_code == 200 and accepted.json()["status"] == "COMPLETED", accepted.text
    assert update_rule(2, None).json() == {"version": 3, "code": None, "name": None}
    current = client.get(order_path, headers=auth["tech"]).json()
    assert current["assigned_to_id"] == str(people["tech"].id)
    started = client.post(f"{order_path}/start", headers=auth["tech"], json={"expected_version": current["version"]})
    assert started.status_code == 200, started.text

    with case["database"].get_session() as session:
        assert session.get(OperationsRecord, first.id).status == "CANCELLED"
        assert session.get(OperationsRecord, second.id).data["work_order_skill_requirement"]["code"] == "WATER"
        changes = session.scalars(select(AuditEvent).where(
            AuditEvent.event_type == "ServiceCategorySkillRuleChanged", AuditEvent.building_id == building.id,
            AuditEvent.after_data["category_id"].as_string() == str(category.id),
        )).all()
        assert sorted(row.after_data["version"] for row in changes) == [1, 2, 3]


def test_maintenance_skill_follows_approved_asset_type_and_rejects_stale_offers(r2_case):
    case = r2_case
    client, people, auth = case["client"], case["accounts"], case["auth"]
    building = case["buildings"][0]
    for worker in ("tech", "tech_other"):
        prepare_worker(case, people[worker], building.id, "repair")
    scope = dict(tenant_id=case["tenant"].id, site_id=case["sites"][0].id, building_id=building.id)
    maker = dict(created_by_id=people["lead"].id, updated_by_id=people["lead"].id)
    due = datetime.now(UTC) - timedelta(minutes=10)
    with case["database"].get_session() as session:
        for catalog, entries in (("ASSET_CATEGORY", ("PUMP", "LIFT")), ("SKILL", ("PUMP_SKILL", "LIFT_SKILL"))):
            session.add(OperationsRecord(**scope, account_id=people["director"].id, kind="MASTER_DATA",
                title=f"AI-04 {catalog}", status="APPROVED", data={"catalog": catalog, "valid_from": "2025-01-01",
                    "entries": [{"code": code, "name": code, "active": True} for code in entries]}))
        profiles = session.scalars(select(OperationsRecord).where(
            OperationsRecord.kind == "STAFF", OperationsRecord.building_id == building.id,
            OperationsRecord.data["account_id"].as_string() == str(people["tech"].id))).all()
        assert len(profiles) == 1
        profiles[0].data = {**profiles[0].data, "skills": ["repair", "PUMP_SKILL"]}
        asset = Asset(**scope, **maker, code="AI04-PUMP", name="Bơm thử nghiệm", status="ACTIVE")
        session.add(asset)
        session.flush()
        plan = MaintenancePlan(**scope, **maker, asset_id=asset.id, code="AI04-PLAN", title="Bảo trì bơm",
                               next_due_at=due, interval_days=7, checklist_template=[])
        session.add(plan)
        session.flush()
        occurrence = MaintenanceOccurrence(**scope, **maker, plan_id=plan.id, due_at=due, status="WO_CREATED")
        session.add(occurrence)
        session.flush()
        order = WorkOrder(**scope, **maker, maintenance_occurrence_id=occurrence.id, asset_id=asset.id,
                          code="AI04-PUMP-ORDER", title="Bảo trì bơm", description="Kiểm thử", status="DRAFT")
        session.add(order)
        session.commit()

    settings = "/api/v1/portal/operations/work-order-skills"
    base = f"/api/v1/work-orders/{order.id}"
    for kind in ("PUMP", "LIFT"):
        response = client.post(f"{settings}/{building.id}/asset-types", headers=auth["director"], json={
            "asset_type_code": kind, "skill_code": f"{kind}_SKILL", "expected_version": 0,
            "reason": "Cấu hình chuyên môn theo loại thiết bị.",
        })
        assert response.status_code == 200 and response.json()["version"] == 1, response.text

    def classify(version, kind):
        return client.post(f"{settings}/assets/{asset.id}/type", headers=auth["director"], json={
            "asset_type_code": kind, "expected_version": version, "reason": "Xác minh loại thiết bị.",
        })

    def assign(view, worker):
        return client.post(f"{base}/assign", headers=auth["lead"], json={
            "assignee_id": str(people[worker].id), "expected_version": view["version"],
            "expected_skill_rule_version": view["assignment_skill_requirement"]["version"],
            "expected_skill_source": view["assignment_skill_source"],
        })

    assert classify(1, "UNKNOWN").status_code == 422
    assert classify(1, "PUMP").status_code == 200
    pump = client.get(base, headers=auth["lead"]).json()
    assert pump["assignment_skill_requirement"]["code"] == "PUMP_SKILL"
    rejected = assign(pump, "tech_other")
    assert rejected.status_code == 409 and rejected.json()["error"]["code"] == "ERR-WORK-SKILL-REQUIRED"
    issued = assign(pump, "tech")
    assert issued.status_code == 200, issued.text
    with case["database"].get_session() as session:
        offer = session.scalar(select(OperationsRecord).where(OperationsRecord.kind == "WORK_ASSIGNMENT",
            OperationsRecord.status == "APPROVED", OperationsRecord.data["target_id"].as_string() == str(order.id)))
    assert classify(2, "LIFT").status_code == 200
    lift = client.get(base, headers=auth["lead"]).json()
    assert lift["assignment_skill_requirement"]["version"] == pump["assignment_skill_requirement"]["version"]
    assert lift["assignment_skill_source"] != pump["assignment_skill_source"]
    assert lift["assignment_needs_redispatch"] and not lift["assignment_pending"]
    stale = assign(issued.json(), "tech")
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "ERR-CONFLICT"
    ack = client.post(f"/api/v1/portal/operations/my-work/{offer.id}/acknowledge",
                      headers=with_key(case, "tech", f"asset-offer-{uuid4().hex}"), json={
                          "action": "ACCEPT_TECHNICAL_WORK", "expected_version": offer.version,
                          "reason": "Xác nhận phiếu bảo trì.",
                      })
    assert ack.status_code == 409 and ack.json()["error"]["code"] == "ERR-WORK-SKILL-RULE-STALE"
