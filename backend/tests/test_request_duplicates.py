from datetime import UTC, datetime, timedelta
import os

import pytest
from sqlalchemy import select

from app.models.building import Building
from app.models.platform import AuditEvent
from app.models.unit import Unit
from app.services.request_duplicates import incident_features, match_incidents
from test_r2_integration import insert_request, r2_case, with_key


@pytest.mark.parametrize(("a", "b", "same_unit", "matched"), [
    ("Mất điện hành lang tầng 3", "Cup dien hanh lang tang 3", False, True),
    ("Mất điện hành lang tầng ba", "Cup dien hanh lang tang 3", False, True),
    ("Mất điện hành lang tầng 3", "Mất điện hành lang tầng 4", True, False),
    ("Đèn phòng tắm không sáng", "Đèn phòng tắm không sáng", False, False),
    ("Mất nước toàn tòa", "Nước không chảy cả tòa nhà", False, True),
    ("Mất nước toàn tòa", "Rò nước toàn tòa", False, False),
    ("Thang máy số 1 bị kẹt", "Thang máy số 2 bị kẹt", True, False),
    ("Nhờ kiểm tra giúp", "Nhờ hỗ trợ kiểm tra giúp", True, False),
    ("Hành lang tầng 3 có mùi khét cạnh tủ điện", "Hành lang tầng 3 có mùi khét từ thùng rác", False, False),
    ("Sảnh chính có khói từ ổ cắm điện", "Sảnh chính có khói từ chậu cây", False, False),
    ("Van dưới chậu rửa bếp bị rò nước", "Nước rỉ liên tục ở chân van bồn rửa nhà bếp", True, True),
    ("Cửa thang máy không đóng được ở tầng 5", "Cửa thang máy số 2 tầng năm không khép được", False, True),
    ("Thang máy 04 kẹt ở tầng 2", "Thang máy số bốn bị kẹt ở tầng hai", False, True),
    ("Hành lang tầng 3 thấm nước từ căn W1-0301", "Hành lang tầng 3 thấm nước từ căn W1-0302", False, False),
    ("Nước rò ở trần bãi xe tầng hầm B1", "Nước rỉ ở trần bãi xe hầm 1", False, True),
    ("Mất điện hành lang tầng ١", "Cúp điện hành lang tầng ١", True, True),
])
def test_incident_matching_requires_both_content_and_location(a, b, same_unit, matched):
    assert bool(match_incidents(incident_features(a, ""), incident_features(b, ""), same_unit)) is matched


@pytest.mark.integration
@pytest.mark.skipif(os.getenv("GREENCITY_ISOLATED_SECURITY_TESTS") != "1", reason="Requires disposable PostgreSQL")
def test_request_duplicate_review_scope_and_versioned_link(r2_case):
    case = r2_case
    client, auth = case["client"], case["auth"]
    now = datetime.now(UTC)
    title = "Mất điện hành lang tầng 3"
    with case["database"].get_session() as session:
        building, site = case["buildings"][0], case["sites"][0]
        other_building = Building(site_id=site.id, code="DUP-OTHER", name="Ngoài phạm vi")
        other_unit = Unit(building_id=building.id, unit_number="DUP-302", floor=3, area_m2=60, status="occupied")
        session.add_all([other_building, other_unit])
        session.flush()
        category = session.merge(case["categories"][0])
        category.building_id = None

        def report(suffix, *, headline=title, status="NEW", created=now, location=building, unit=other_unit):
            request = insert_request(session, tenant=case["tenant"], site=site, building=location, unit=unit,
                                     category=category, actor=case["accounts"]["cskh"], suffix=suffix,
                                     status=status, created_at=created)
            request.title, request.description = headline, "Đèn trần mất điện hành lang"
            return request

        source = report("DUP-SOURCE", unit=case["units"][0])
        good = [report(f"DUP-YES-{i}", headline=title + (" synthetic@example.test" if i == 0 else ""),
                       created=now-timedelta(minutes=i+1)) for i in range(6)]
        weaker = report("DUP-WEAKER", headline="Cúp điện hành lang tầng ba khi các thiết bị đang hoạt động")
        wrong_floor = report("DUP-FLOOR", headline="Mất điện hành lang tầng 4")
        wrong_building = report("DUP-BUILDING", location=other_building, unit=None)
        old = report("DUP-OLD", created=now-timedelta(hours=49))
        closed = report("DUP-CLOSED", status="CLOSED")
        session.commit()

    base = f"/api/v1/service-requests/{source.id}"
    found = client.get(f"{base}/duplicate-suggestions", headers=auth["cskh"])
    assert found.status_code == 200, found.text
    assert found.headers["Cache-Control"] == "private, no-store"
    assert found.json()["request_version"] == source.version
    items = found.json()["items"]
    assert [item["id"] for item in items] == [str(record.id) for record in good[:5]]
    assert items[0]["reason_codes"] == ["SIMILAR_DESCRIPTION", "SAME_REPORTED_AREA"]
    assert "synthetic@example.test" not in items[0]["title"]
    assert not {"description", "unit_id"} & items[0].keys()
    assert not {str(other.id) for other in (wrong_floor, wrong_building, old, closed)} & {item["id"] for item in items}
    assert str(weaker.id) not in {item["id"] for item in items}
    assert client.get(f"{base}/duplicate-suggestions", headers=auth["cskh_other"]).status_code == 404
    assert client.get(f"{base}/duplicate-suggestions", headers=auth["lead"]).status_code == 403

    target = good[0]
    command = {"linked_request_id": str(target.id), "expected_version": source.version,
               "expected_linked_version": target.version, "reason": "Xác nhận cùng sự cố hành lang tầng ba."}
    assert client.put(f"{base}/duplicate-link", headers=auth["cskh"], json=command | {
        "linked_request_id": str(wrong_building.id),
    }).status_code == 404
    assert client.put(f"{base}/duplicate-link", headers=auth["cskh"], json=command | {
        "linked_request_id": str(source.id),
    }).status_code == 422
    assert client.put(f"{base}/duplicate-link", headers=auth["cskh"], json=command | {
        "linked_request_id": str(closed.id),
    }).status_code == 409
    stale = client.put(f"{base}/duplicate-link", headers=auth["cskh"], json=command | {
        "expected_linked_version": target.version + 1,
    })
    assert stale.status_code == 409

    linked = client.put(f"{base}/duplicate-link", headers=auth["cskh"], json=command)
    assert linked.status_code == 200, linked.text
    assert linked.json()["link_type"] == "DUPLICATE"
    assert linked.json()["status"] == "NEW" and linked.json()["version"] == source.version + 1
    assert client.get(base, headers=auth["cskh"]).json()["linked_request_code"] == target.code
    assert client.get(f"{base}/duplicate-suggestions", headers=auth["cskh"]).json()["items"] == []
    close_command = {"expected_version": linked.json()["version"], "expected_linked_version": target.version,
                     "resident_result": "Đã kiểm tra và khôi phục nguồn điện hành lang."}
    assert client.post(f"{base}/close", headers=auth["cskh_other"], json=close_command).status_code == 404
    forbidden_chain = client.put(f"/api/v1/service-requests/{target.id}/duplicate-link", headers=auth["cskh"],
                                 json=command | {"linked_request_id": str(good[1].id)})
    assert forbidden_chain.status_code == 409

    create_order = {"title": "Kiểm tra đèn", "description": "Kiểm tra hành lang tầng ba",
                    "checklist": [{"label": "Xác nhận nguồn điện"}]}
    blocked = client.post(f"{base}/work-orders", headers=with_key(case, "cskh", "duplicate-work-order"), json=create_order)
    assert blocked.status_code == 409 and blocked.json()["error"]["code"] == "ERR-DUPLICATE-WORK-ORDER"

    removed = client.put(f"{base}/duplicate-link", headers=auth["cskh"], json={
        "linked_request_id": None, "expected_version": linked.json()["version"], "reason": "Đã xác minh sự cố riêng.",
    })
    assert removed.status_code == 200, removed.text
    assert removed.json()["linked_request_id"] is None
    stale_close = client.post(f"{base}/close", headers=auth["cskh"], json=close_command)
    assert stale_close.status_code == 409 and stale_close.json()["error"]["code"] == "ERR-CONFLICT"
    unlinked_close = client.post(f"{base}/close", headers=auth["cskh"], json=close_command | {
        "expected_version": removed.json()["version"],
    })
    assert unlinked_close.status_code == 409 and unlinked_close.json()["error"]["code"] == "ERR-DUPLICATE-CLOSE-STATE"
    assert client.post(f"{base}/work-orders", headers=with_key(case, "cskh", "duplicate-work-order"), json=create_order).status_code == 201
    assert client.put(f"{base}/duplicate-link", headers=auth["cskh"], json=command | {
        "expected_version": removed.json()["version"] + 1,
    }).status_code == 409
    with case["database"].get_session() as session:
        events = session.scalars(select(AuditEvent).where(
            AuditEvent.resource_id == source.id, AuditEvent.event_type == "ServiceRequestDuplicateLinkChanged",
        )).all()
        assert {event.action: event.reason for event in events} == {
            "link": command["reason"], "unlink": "Đã xác minh sự cố riêng.",
        }
