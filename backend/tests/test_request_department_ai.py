"""Verify that assistant reads and recommendations follow the routed request."""

from datetime import UTC, datetime, time, timedelta, timezone
import json
import os
from uuid import UUID, uuid4

import pytest

from app.models.account import AccountRole
from app.models.platform import AuditEvent
from app.models.resident_portal import PortalRequestMessage
from app.models.service import ServiceRequest
from app.services.request_routing import suggested_department
from app.services.request_copilot import assess_sentiment_and_escalation, detect_resident_language
from test_r2_integration import create_request, insert_request, r2_case, with_key


@pytest.mark.parametrize(("title", "department"), [
    ("Cần quét dọn sảnh", "CLEANING"), ("Có dấu hiệu trộm cắp", "SECURITY"),
    ("Hỏi thủ tục đăng ký thẻ", "CSKH_DIRECT"), ("Thang máy kẹt", "TECHNICAL"),
    ("Rò nước và cần lau sàn", None), ("Cần hỗ trợ", None),
])
def test_routing_hints_abstain_without_a_single_clear_department(title, department):
    assert suggested_department(title, "") == department


@pytest.mark.parametrize(("messages", "expected"), [
    (["엘리베이터 문이 닫히지 않습니다.", "👍", "[đã ẩn thông tin liên hệ]"], "ko"),
    (["엘리베이터 문이 닫히지 않습니다.", "Tôi đã bổ sung hình ảnh."], "vi"),
    (["👍", "123"], "vi"),
])
def test_copilot_prefers_recent_informative_resident_language(messages, expected):
    assert detect_resident_language(messages) == expected


def test_copilot_sentiment_and_escalation_assessment_is_grounded_in_signals():
    calm, low, sigs = assess_sentiment_and_escalation(
        priority="MEDIUM", sla_overdue=False, complaint_open=False,
        recheck_requested=False, rework_active=False,
        resident_texts=["Nhờ ban quản lý kiểm tra bóng đèn hành lang."],
    )
    assert (calm, low, sigs) == ("CALM", "LOW", [])

    frustrated, high, sigs_ko = assess_sentiment_and_escalation(
        priority="HIGH", sla_overdue=True, complaint_open=False,
        recheck_requested=False, rework_active=False,
        resident_texts=["어젯밤부터 아직도 계속 새고 있습니다. 불만입니다."],
    )
    assert frustrated == "FRUSTRATED"
    assert high == "HIGH"
    assert len(sigs_ko) == 2

    angry, high2, sigs_en = assess_sentiment_and_escalation(
        priority="MEDIUM", sla_overdue=False, complaint_open=True,
        recheck_requested=True, rework_active=True,
        resident_texts=["This terrible service is unacceptable!"],
    )
    assert angry == "ANGRY"
    assert high2 == "HIGH"
    assert len(sigs_en) == 4


@pytest.mark.skipif(os.getenv("GREENCITY_ISOLATED_SECURITY_TESTS") != "1", reason="Disposable PostgreSQL required")
def test_routed_requests_reach_only_the_right_assistant_and_return_for_review(r2_case, monkeypatch):
    case = r2_case
    client, auth, accounts = case["client"], case["auth"], case["accounts"]
    building, site = case["buildings"][0], case["sites"][0]
    cleaner, guard = accounts["tech"], accounts["tech_other"]
    with case["database"].get_session() as session:
        session.add_all([AccountRole(account_id=worker.id, site_id=site.id, building_id=building.id, role=role)
                         for worker, role in ((cleaner, "cleaning"), (guard, "security"))])
        session.commit()

    def checked(response, status=200):
        assert response.status_code == status, response.text
        return response.json()

    def route_to(row, department, worker, owner):
        return client.post(f"/api/v1/service-requests/{row['id']}/triage", headers=auth["cskh"],
                           json={"routing_department": department, "routing_assignee_id": str(worker.id),
                                 "owner_account_id": str(owner.id), "priority": "HIGH", "expected_version": row["version"]})

    pending = create_request(case, "department-ai-cleaning")
    checked(route_to(pending, "CLEANING", cleaner, accounts["lead"]), 404)
    clean = checked(route_to(pending, "CLEANING", cleaner, accounts["cskh"]))
    security = checked(route_to(create_request(case, "department-ai-security"), "SECURITY", guard, accounts["cskh"]))
    base = f"/api/v1/service-requests/{clean['id']}"
    assistant = "/api/v1/portal/assistant"

    with case["database"].get_session() as session:
        clean_row = session.get(ServiceRequest, UUID(clean["id"]))
        clean_row.sla_started_at = datetime.now(UTC) - timedelta(days=2)
        # A staff member's earlier authorship does not override the current routed department.
        session.get(ServiceRequest, UUID(security["id"])).created_by_id = cleaner.id
        message = PortalRequestMessage(service_request_id=clean_row.id, tenant_id=clean_row.tenant_id,
            site_id=site.id, building_id=building.id, unit_id=clean_row.unit_id, account_id=accounts["cskh"].id,
            actor_id=accounts["cskh"].id, action="REPLY", message="Synthetic resident conversation")
        session.add(message)
        session.flush()
        message_id = str(message.id)
        session.commit()

    clean_queue = checked(client.get("/api/v1/ai/staff/recommended-queue", headers=auth["tech"], params={"role": "cleaning"}))
    assert [(item["target_id"], item["target_kind"]) for item in clean_queue["items"]] == [(clean["id"], "service_request")]
    guard_queue = checked(client.get("/api/v1/ai/staff/recommended-queue", headers=auth["tech_other"], params={"role": "security"}))
    assert [item["target_id"] for item in guard_queue["items"]] == [security["id"]]
    checked(client.get(f"{assistant}/sources/service-requests/{clean['id']}", headers=auth["tech"]))
    checked(client.get(f"{assistant}/sources/service-requests/{security['id']}", headers=auth["tech"]), 404)
    checked(client.get(f"{assistant}/sources/resident-request-messages/{message_id}", headers=auth["tech"]), 404)
    checked(client.get(f"{assistant}/sources/resident-request-messages/{message_id}", headers=auth["cskh"]))
    incompatible = checked(client.put(f"{base}/duplicate-link", headers=auth["cskh"], json={
        "linked_request_id": security["id"], "expected_version": clean["version"],
        "expected_linked_version": security["version"], "reason": "Synthetic incompatible routes",
    }), 409)
    assert incompatible["error"]["code"] == "ERR-DUPLICATE-ROUTING"
    duplicate = checked(route_to(create_request(case, "department-ai-duplicate"), "CLEANING", cleaner, accounts["cskh"]))
    duplicate = checked(client.put(f"/api/v1/service-requests/{duplicate['id']}/duplicate-link", headers=auth["cskh"], json={
        "linked_request_id": clean["id"], "expected_version": duplicate["version"],
        "expected_linked_version": clean["version"], "reason": "Synthetic confirmed duplicate",
    }))
    for routed in (clean, duplicate):
        blocked = checked(route_to(routed, "SECURITY", guard, accounts["cskh"]), 409)
        assert blocked["error"]["code"] == "ERR-DUPLICATE-ROUTING"
    queue = checked(client.get("/api/v1/ai/staff/recommended-queue", headers=auth["tech"], params={"role": "cleaning"}))
    assert [item["target_id"] for item in queue["items"]] == [clean["id"]]

    def act(row, actor, action, **data):
        return checked(client.post(f"{base}/department-action", headers=auth[actor],
                                   json={"action": action, "expected_version": row["version"], **data}))

    active = act(clean, "tech", "START")
    resolved = act(active, "tech", "RESOLVE", result_summary="Đã dọn sạch sảnh.")
    monkeypatch.setattr(client.app.state.settings, "assistant_copilot_enabled", True)
    prompts = []

    class DraftProvider:
        async def generate_content(self, prompt, **kwargs):
            prompts.append(json.loads(prompt))
            return json.dumps({"summary": ["Đã ghi nhận diễn biến."],
                               "draft_reply": "Ban quản lý đã tiếp nhận phản ánh.", "source_numbers": [1]})

    monkeypatch.setattr(client.app.state, "local_assistant_client", DraftProvider(), raising=False)
    reply = checked(client.post(f"/api/v1/assistant{base.removeprefix('/api/v1')}/cskh-copilot", headers=auth["cskh"],
                                json={"expected_version": resolved["version"]}))
    assert "Thời điểm hoàn tất" not in reply["draft_reply"]
    assert "Vệ sinh" in prompts[-1]["sources"][0]["text"] and "Đã dọn sạch sảnh." in prompts[-1]["sources"][0]["text"]

    local_time = timezone(timedelta(hours=7))
    resolved_day = datetime.fromisoformat(resolved["resolved_at"]).astimezone(local_time).date()
    next_monday = resolved_day + timedelta(days=7 - resolved_day.weekday())
    rework_at = datetime.combine(next_monday, time.min, local_time).astimezone(UTC)
    # The database transaction starts earlier. The recorded transition belongs to the new week.
    with monkeypatch.context() as clock:
        clock.setattr("app.api.service_requests.utc_now", lambda: rework_at)
        rework = act(resolved, "cskh", "REQUEST_REWORK", reason="Cần kiểm tra lại sảnh.")
    assert rework["routing_result_summary"] is None and rework["routing_status"] == "REWORK"
    weekly_source = "/api/v1/dashboard/drill-down/weekly_cleaning_request_rework"
    for cutoff, included in ((rework_at - timedelta(microseconds=1), False), (rework_at, True)):
        rows = checked(client.get(weekly_source, headers=auth["director"],
                                 params={"as_of": cutoff.isoformat(), "building_id": str(building.id)}))["items"]
        matching = [row for row in rows if row["resource_id"] == clean["id"]]
        assert bool(matching) is included
        if included:
            assert datetime.fromisoformat(matching[0]["occurred_at"]) == rework_at
    old_source = checked(client.get("/api/v1/dashboard/drill-down/sla_overdue", headers=auth["director"],
                                    params={"as_of": resolved["resolved_at"], "building_id": str(building.id)}))
    assert clean["id"] not in {row["resource_id"] for row in old_source["items"]}
    resolved_again = act(act(rework, "tech", "START"), "tech", "RESOLVE", result_summary="Đã kiểm tra lại sảnh.")
    closed = checked(client.post(f"{base}/close", headers=auth["cskh"],
                                 json={"expected_version": resolved_again["version"],
                                       "resident_result": "Đã hoàn tất kiểm tra sảnh."}))
    with case["database"].get_session() as session:
        request_row = session.get(ServiceRequest, UUID(clean["id"]))
        note = PortalRequestMessage(service_request_id=request_row.id, tenant_id=request_row.tenant_id,
            site_id=site.id, building_id=building.id, unit_id=request_row.unit_id, account_id=accounts["cskh"].id,
            actor_id=accounts["cskh"].id, action="REQUEST_RECHECK", message="Synthetic private recheck message")
        session.add(note)
        session.flush()
        session.add(AuditEvent(tenant_id=request_row.tenant_id, site_id=site.id, building_id=building.id,
            resource_type="ServiceRequest", resource_id=request_row.id, event_type="ResidentRequestRecheck",
            action="request_recheck", correlation_id=uuid4(), after_data={"version": request_row.version,
                "state": "PENDING", "message_id": str(note.id)}))
        session.commit()
    checked(client.post(f"/api/v1/portal/requests/{clean['id']}/messages", headers=with_key(case, "cskh", str(uuid4())),
                        json={"action": "ACCEPT_RECHECK", "expected_version": closed["version"],
                              "reason": "Cần tiếp tục xử lý", "data": {}}))
    reopened = checked(client.get(base, headers=auth["cskh"]))
    assert reopened["routing_department"] == "CLEANING" and reopened["routing_status"] == "REWORK"
    assert reopened["routing_result_summary"] is None and "private" not in reopened["routing_rework_reason"]
    latest = act(act(reopened, "tech", "START"), "tech", "RESOLVE", result_summary="Đã xử lý lại khu vực sảnh.")
    checked(client.post(f"{base}/close", headers=auth["cskh"],
                        json={"expected_version": latest["version"], "resident_result": "Đã xử lý lại khu vực sảnh."}))


@pytest.mark.integration
@pytest.mark.skipif(os.getenv("GREENCITY_ISOLATED_SECURITY_TESTS") != "1", reason="Disposable PostgreSQL required")
@pytest.mark.parametrize("r2_case", ["department_priority"], indirect=True)
@pytest.mark.parametrize("department, actor", [("CLEANING", "tech"), ("SECURITY", "tech_other")])
def test_department_prioritizes_overdue_across_pages_with_pauses_and_calendars(r2_case, department, actor):
    case = r2_case
    now = datetime.now(UTC)
    site, building = case["sites"][0], case["buildings"][0]
    worker = case["accounts"][actor]
    with case["database"].get_session() as session:
        session.add(AccountRole(role=department.lower(), account_id=worker.id,
                                site_id=site.id, building_id=building.id))
        for index in range(21):
            row = insert_request(
                session, tenant=case["tenant"], site=site, building=building, unit=case["units"][0],
                category=case["categories"][0], actor=case["accounts"]["cskh"],
                suffix=f"Q{index}", status="TRIAGED",
                created_at=now - timedelta(minutes=180 - index),
            )
            row.handoff = {"routing_department": department, "routing_status": "ROUTED",
                           "routing_assignee_id": str(worker.id)}
            row.sla_duration_minutes = 1440
            if index == 0:
                row.sla_duration_minutes = 30
                row.sla_pauses = [{"started_at": row.sla_started_at.isoformat()}]
            if index == 1:
                row.sla_duration_minutes = 30
                row.sla_policy_snapshot = {"opens_minute": 0, "closes_minute": 1}
            if index == 20:
                row.sla_duration_minutes = 30
                overdue_id = str(row.id)
        session.commit()

    pages = []
    for page in (1, 2):
        response = case["client"].get("/api/v1/service-requests", headers=case["auth"][actor], params={
            "page": page, "page_size": 20, "department": department, "work_first": True,
        })
        assert response.status_code == 200
        data = response.json()
        assert data["total"] == data["status_counts"]["TRIAGED"] == 21
        pages.append([item["id"] for item in data["items"]])
    assert pages[0][0] == overdue_id
    assert len(pages[0]) == 20 and len(pages[1]) == 1
    assert len(set(pages[0] + pages[1])) == 21
