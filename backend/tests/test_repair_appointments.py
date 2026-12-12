from datetime import UTC, date, datetime, time, timedelta, timezone
import os
import secrets
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.core.database import Database
from app.core.security import hash_password
from app.main import create_app
from app.models.account import Account, AccountRole
from app.models.building import Building
from app.models.operational_control import StaffCalendarEntry
from app.models.person import Person, UnitPersonRelationship
from app.models.service import ServiceCategory, ServiceRequest, WorkOrder
from app.models.site import Site
from app.models.tenant import Tenant
from app.models.unit import Unit
from auth_test_support import mint_session_token


pytestmark = [pytest.mark.integration, pytest.mark.skipif(
    os.getenv("GREENCITY_ISOLATED_SECURITY_TESTS") != "1",
    reason="Run scripts.test_isolated; repair appointment tests require disposable PostgreSQL",
)]

VN_TZ = timezone(timedelta(hours=7))


def _iso_vn(day_value: date, hour: int, minute: int = 0) -> str:
    return datetime.combine(day_value, time(hour, minute), VN_TZ).isoformat()


def _headers(case, actor: str, key: str | None = None) -> dict[str, str]:
    headers = case["auth"][actor].copy()
    if key is not None:
        headers["Idempotency-Key"] = key
    return headers


@pytest.fixture(scope="module")
def appointment_case():
    settings = Settings()
    assert settings.app_env == "test"
    assert settings.sqlalchemy_url().host == "127.0.0.1"
    database = Database(settings)
    connection = database.engine.connect()
    transaction = connection.begin()
    database.sessions = sessionmaker(
        bind=connection, expire_on_commit=False, join_transaction_mode="create_savepoint",
    )
    password = secrets.token_urlsafe(24)
    with database.get_session() as session:
        tenant = Tenant(name=f"Repair Appt {uuid4()}")
        session.add(tenant)
        session.flush()

        site = Site(tenant_id=tenant.id, code=f"APPT-{uuid4().hex[:6]}", name="GreenCity West", address="Synthetic")
        session.add(site)
        session.flush()

        b1 = Building(site_id=site.id, code="B1", name="Tòa B1")
        b2 = Building(site_id=site.id, code="B2", name="Tòa B2")
        session.add_all((b1, b2))
        session.flush()

        unit_a = Unit(building_id=b1.id, unit_number="B1-0501", floor=5, area_m2=72, status="occupied")
        unit_b = Unit(building_id=b1.id, unit_number="B1-0502", floor=5, area_m2=68, status="occupied")
        category = ServiceCategory(
            tenant_id=tenant.id, site_id=site.id, building_id=b1.id,
            code="APPT-TECH", name="Sửa chữa điện nước", sla_minutes=240,
        )
        session.add_all((unit_a, unit_b, category))
        session.flush()

        def make_staff(prefix: str, full_name: str, role: str, building_id):
            account = Account(
                tenant_id=tenant.id,
                username=f"{prefix}_{uuid4().hex[:8]}",
                full_name=full_name,
                hashed_password=hash_password(password),
            )
            session.add(account)
            session.flush()
            session.add(AccountRole(account_id=account.id, role=role, site_id=site.id, building_id=building_id))
            return account

        cskh = make_staff("cskh", "Lê CSKH", "cskh", b1.id)
        cskh_b2 = make_staff("cskh_b2", "Trần CSKH B2", "cskh", b2.id)
        tech_lead = make_staff("lead", "Phạm Trưởng Kỹ Thuật", "technical_lead", b1.id)
        tech1 = make_staff("tech1", "Nguyễn Kỹ Thuật 1", "technician", b1.id)
        tech2 = make_staff("tech2", "Đỗ Kỹ Thuật 2", "technician", b1.id)
        accountant = make_staff("acc", "Vũ Kế Toán", "accountant", None)
        director = make_staff("dir", "Giám Đốc Vận Hành", "director", None)

        def make_resident(prefix: str, full_name: str, unit_obj: Unit):
            person = Person(
                tenant_id=tenant.id,
                full_name=full_name,
                phone_masked="090***",
                email_masked=f"{prefix}@example.invalid",
            )
            session.add(person)
            session.flush()
            account = Account(
                tenant_id=tenant.id,
                username=f"{prefix}_{uuid4().hex[:8]}",
                full_name=full_name,
                hashed_password=hash_password(password),
                person_id=person.id,
            )
            session.add(account)
            session.flush()
            session.add(AccountRole(account_id=account.id, role="resident", site_id=site.id, building_id=unit_obj.building_id))
            rel = UnitPersonRelationship(
                tenant_id=tenant.id,
                site_id=site.id,
                unit_id=unit_obj.id,
                person_id=person.id,
                relationship_type="owner",
                valid_from=date.today() - timedelta(days=30),
                valid_to=None,
            )
            session.add(rel)
            return account, rel

        resident_a, rel_a = make_resident("res_a", "Chủ hộ 0501", unit_a)
        resident_b, _ = make_resident("res_b", "Chủ hộ 0502", unit_b)
        session.commit()

    secret = settings.auth_secret()
    actors = {
        "cskh": cskh,
        "cskh_b2": cskh_b2,
        "lead": tech_lead,
        "tech1": tech1,
        "tech2": tech2,
        "accountant": accountant,
        "director": director,
        "resident_a": resident_a,
        "resident_b": resident_b,
    }
    auth = {
        name: {"Authorization": f"Bearer {mint_session_token(database, acc.id, secret, claims={'active_site_id': str(site.id)})}"}
        for name, acc in actors.items()
    }
    app = create_app(settings=settings, database=database)
    with TestClient(app) as client:
        yield {
            "client": client,
            "database": database,
            "tenant": tenant,
            "site": site,
            "b1": b1,
            "b2": b2,
            "unit_a": unit_a,
            "unit_b": unit_b,
            "category": category,
            "actors": actors,
            "rel_a": rel_a,
            "auth": auth,
        }
    transaction.rollback()
    connection.close()
    database.close()


def test_repair_appointment_end_to_end_conflicts_calendar_and_notifications(appointment_case):
    client = appointment_case["client"]
    actors = appointment_case["actors"]
    tomorrow = date.today() + timedelta(days=1)

    create_resp = client.post(
        "/api/v1/resident/service-requests",
        headers=_headers(appointment_case, "resident_a", f"sr-appt-a-{uuid4().hex[:8]}"),
        json={
            "unit_id": str(appointment_case["unit_a"].id),
            "category_id": str(appointment_case["category"].id),
            "title": "Rò rỉ ống nước nhà tắm",
            "description": "Cần thợ vào kiểm tra van khóa dưới bồn rửa.",
            "priority": "HIGH",
        },
    )
    assert create_resp.status_code == 201, create_resp.text
    sr_a = create_resp.json()

    cal_resp = client.post(
        "/api/v1/portal/operations/my-schedule/entries",
        headers=_headers(appointment_case, "tech1", f"cal-busy-{uuid4().hex[:8]}"),
        json={
            "title": "Khám sức khỏe cá nhân riêng tư",
            "starts_at": _iso_vn(tomorrow, 9, 0),
            "ends_at": _iso_vn(tomorrow, 10, 0),
        },
    )
    assert cal_resp.status_code == 201, cal_resp.text

    avail_resp = client.get(
        f"/api/v1/service-requests/{sr_a['id']}/appointment-availability",
        params={"day": tomorrow.isoformat(), "staff_id": str(actors["tech1"].id)},
        headers=_headers(appointment_case, "cskh"),
    )
    assert avail_resp.status_code == 200, avail_resp.text
    avail = avail_resp.json()
    assert avail["staff_id"] == str(actors["tech1"].id)
    assert len(avail["busy_slots"]) == 1
    assert avail["busy_slots"][0]["kind"] == "PERSONAL"
    assert avail["busy_slots"][0]["label"] == "Lịch cá nhân bận"
    assert "Khám sức khỏe" not in avail["busy_slots"][0]["label"]
    suggested_starts = {datetime.fromisoformat(slot["starts_at"]).astimezone(VN_TZ).hour for slot in avail["suggested_slots"]}
    assert 9 not in suggested_starts
    assert 10 in suggested_starts

    conflict_resp = client.post(
        f"/api/v1/service-requests/{sr_a['id']}/appointment",
        headers=_headers(appointment_case, "cskh", f"appt-clash-{uuid4().hex[:8]}"),
        json={
            "assigned_staff_id": str(actors["tech1"].id),
            "starts_at": _iso_vn(tomorrow, 9, 15),
            "ends_at": _iso_vn(tomorrow, 10, 15),
            "note": "Thử đặt giờ trùng lịch cá nhân",
        },
    )
    assert conflict_resp.status_code == 409, conflict_resp.text
    assert conflict_resp.json()["error"]["code"] == "ERR-APPOINTMENT-CONFLICT"

    propose_key = f"appt-prop-{uuid4().hex[:8]}"
    propose_resp = client.post(
        f"/api/v1/service-requests/{sr_a['id']}/appointment",
        headers=_headers(appointment_case, "cskh", propose_key),
        json={
            "assigned_staff_id": str(actors["tech1"].id),
            "starts_at": _iso_vn(tomorrow, 10, 0),
            "ends_at": _iso_vn(tomorrow, 11, 0),
            "note": "Nhờ cư dân mở cửa trước 5 phút.",
        },
    )
    assert propose_resp.status_code == 200, propose_resp.text
    appt = propose_resp.json()
    assert appt["status"] == "PROPOSED"
    assert appt["version"] == 1

    replay_propose = client.post(
        f"/api/v1/service-requests/{sr_a['id']}/appointment",
        headers=_headers(appointment_case, "cskh", propose_key),
        json={
            "assigned_staff_id": str(actors["tech1"].id),
            "starts_at": _iso_vn(tomorrow, 10, 0),
            "ends_at": _iso_vn(tomorrow, 11, 0),
            "note": "Nhờ cư dân mở cửa trước 5 phút.",
        },
    )
    assert replay_propose.status_code == 200
    assert replay_propose.json()["id"] == appt["id"]
    assert replay_propose.json()["version"] == 1

    res_notices = client.get(
        "/api/v1/resident/notifications",
        params={"include_read": "true"},
        headers=_headers(appointment_case, "resident_a"),
    )
    assert res_notices.status_code == 200
    assert any(item["template_code"] == "REPAIR_APPOINTMENT_PROPOSED" for item in res_notices.json()["items"])

    reschedule_resp = client.post(
        f"/api/v1/resident/service-requests/{sr_a['id']}/appointment/reschedule",
        headers=_headers(appointment_case, "resident_a", f"appt-resch-{uuid4().hex[:8]}"),
        json={
            "expected_version": 1,
            "preferred_starts_at": _iso_vn(tomorrow, 14, 0),
            "preferred_ends_at": _iso_vn(tomorrow, 15, 0),
            "reason": "Buổi sáng tôi đi làm, nhờ chuyển sang 14h chiều.",
        },
    )
    assert reschedule_resp.status_code == 200, reschedule_resp.text
    appt = reschedule_resp.json()
    assert appt["status"] == "RESCHEDULE_REQUESTED"
    assert appt["version"] == 2
    assert appt["resident_note"] == "Buổi sáng tôi đi làm, nhờ chuyển sang 14h chiều."

    staff_notices = client.get(
        "/api/v1/notifications",
        params={"include_read": "true"},
        headers=_headers(appointment_case, "cskh"),
    )
    assert staff_notices.status_code == 200
    resch_notice = next(
        (item for item in staff_notices.json()["items"] if item["template_code"] == "REPAIR_APPOINTMENT_RESCHEDULE_REQUESTED"),
        None,
    )
    assert resch_notice is not None
    assert resch_notice["requires_work"] is True

    update_resp = client.post(
        f"/api/v1/service-requests/{sr_a['id']}/appointment",
        headers=_headers(appointment_case, "cskh", f"appt-upd-{uuid4().hex[:8]}"),
        json={
            "assigned_staff_id": str(actors["tech1"].id),
            "starts_at": _iso_vn(tomorrow, 14, 0),
            "ends_at": _iso_vn(tomorrow, 15, 0),
            "note": "Đã đổi theo khung chiều cư dân đề nghị.",
            "expected_version": 2,
        },
    )
    assert update_resp.status_code == 200, update_resp.text
    appt = update_resp.json()
    assert appt["status"] == "PROPOSED"
    assert appt["version"] == 3

    staff_notices_after = client.get(
        "/api/v1/notifications",
        params={"include_read": "true"},
        headers=_headers(appointment_case, "cskh"),
    ).json()["items"]
    assert all(
        not item["requires_work"]
        for item in staff_notices_after
        if item["template_code"] == "REPAIR_APPOINTMENT_RESCHEDULE_REQUESTED"
    )

    confirm_key = f"appt-confirm-{uuid4().hex[:8]}"
    confirm_resp = client.post(
        f"/api/v1/resident/service-requests/{sr_a['id']}/appointment/confirm",
        headers=_headers(appointment_case, "resident_a", confirm_key),
        json={"expected_version": 3, "note": "Tôi sẽ có mặt ở nhà."},
    )
    assert confirm_resp.status_code == 200, confirm_resp.text
    confirmed = confirm_resp.json()
    assert confirmed["status"] == "CONFIRMED"
    assert confirmed["version"] == 4
    assert confirmed["confirmed_at"] is not None

    staff_detail = client.get(
        f"/api/v1/service-requests/{sr_a['id']}",
        headers=_headers(appointment_case, "cskh"),
    ).json()
    resident_detail = client.get(
        f"/api/v1/resident/service-requests/{sr_a['id']}",
        headers=_headers(appointment_case, "resident_a"),
    ).json()
    assert staff_detail["repair_appointment"]["id"] == resident_detail["repair_appointment"]["id"]
    assert staff_detail["repair_appointment"]["starts_at"] == resident_detail["repair_appointment"]["starts_at"]
    assert staff_detail["repair_appointment"]["ends_at"] == resident_detail["repair_appointment"]["ends_at"]
    assert staff_detail["repair_appointment"]["status"] == "CONFIRMED"

    monday = tomorrow - timedelta(days=tomorrow.weekday())
    schedule_resp = client.get(
        "/api/v1/portal/operations/my-schedule",
        params={"day": monday.isoformat()},
        headers=_headers(appointment_case, "tech1"),
    )
    assert schedule_resp.status_code == 200, schedule_resp.text
    appt_items = [item for item in schedule_resp.json()["items"] if item["kind"] == "REPAIR_APPOINTMENT"]
    assert len(appt_items) == 1
    assert appt_items[0]["status"] == "CONFIRMED"
    assert appointment_case["unit_a"].unit_number in appt_items[0]["title"]

    tech_notices = client.get(
        "/api/v1/notifications",
        params={"include_read": "true"},
        headers=_headers(appointment_case, "tech1"),
    ).json()["items"]
    assert any(item["template_code"] == "REPAIR_APPOINTMENT_CONFIRMED" for item in tech_notices)

    sr_b = client.post(
        "/api/v1/resident/service-requests",
        headers=_headers(appointment_case, "resident_b", f"sr-appt-b-{uuid4().hex[:8]}"),
        json={
            "unit_id": str(appointment_case["unit_b"].id),
            "category_id": str(appointment_case["category"].id),
            "title": "Hỏng công tắc phòng khách",
            "description": "Đèn phòng khách không bật được.",
            "priority": "MEDIUM",
        },
    ).json()

    staff_clash = client.post(
        f"/api/v1/service-requests/{sr_b['id']}/appointment",
        headers=_headers(appointment_case, "cskh", f"appt-b-clash-{uuid4().hex[:8]}"),
        json={
            "assigned_staff_id": str(actors["tech1"].id),
            "starts_at": _iso_vn(tomorrow, 14, 30),
            "ends_at": _iso_vn(tomorrow, 15, 30),
        },
    )
    assert staff_clash.status_code == 409
    assert staff_clash.json()["error"]["code"] == "ERR-APPOINTMENT-CONFLICT"

    sr_a2 = client.post(
        "/api/v1/resident/service-requests",
        headers=_headers(appointment_case, "resident_a", f"sr-appt-a2-{uuid4().hex[:8]}"),
        json={
            "unit_id": str(appointment_case["unit_a"].id),
            "category_id": str(appointment_case["category"].id),
            "title": "Cửa ban công kẹt chốt",
            "description": "Khó đóng mở cửa ban công.",
            "priority": "MEDIUM",
        },
    ).json()

    unit_clash = client.post(
        f"/api/v1/service-requests/{sr_a2['id']}/appointment",
        headers=_headers(appointment_case, "cskh", f"appt-unit-clash-{uuid4().hex[:8]}"),
        json={
            "assigned_staff_id": str(actors["tech2"].id),
            "starts_at": _iso_vn(tomorrow, 14, 0),
            "ends_at": _iso_vn(tomorrow, 15, 0),
        },
    )
    assert unit_clash.status_code == 409
    assert unit_clash.json()["error"]["code"] == "ERR-APPOINTMENT-UNIT-CONFLICT"

    cancel_resp = client.post(
        f"/api/v1/service-requests/{sr_a['id']}/appointment/cancel",
        headers=_headers(appointment_case, "cskh", f"appt-cancel-{uuid4().hex[:8]}"),
        json={"expected_version": 4, "reason": "Kỹ thuật viên điều động xử lý sự cố khẩn."},
    )
    assert cancel_resp.status_code == 200, cancel_resp.text
    assert cancel_resp.json()["status"] == "CANCELLED"

    after_cancel_slot = client.post(
        f"/api/v1/service-requests/{sr_b['id']}/appointment",
        headers=_headers(appointment_case, "cskh", f"appt-b-ok-{uuid4().hex[:8]}"),
        json={
            "assigned_staff_id": str(actors["tech1"].id),
            "starts_at": _iso_vn(tomorrow, 14, 0),
            "ends_at": _iso_vn(tomorrow, 15, 0),
        },
    )
    assert after_cancel_slot.status_code == 200


def test_repair_appointment_scope_permissions_and_in_unit_boundaries(appointment_case):
    client = appointment_case["client"]
    actors = appointment_case["actors"]
    database = appointment_case["database"]
    day_after = date.today() + timedelta(days=2)

    common_sr = client.post(
        "/api/v1/service-requests",
        headers=_headers(appointment_case, "cskh", f"sr-common-{uuid4().hex[:8]}"),
        json={
            "category_id": str(appointment_case["category"].id),
            "building_id": str(appointment_case["b1"].id),
            "unit_id": None,
            "title": "Đèn hành lang tầng 5 nhấp nháy",
            "description": "Bóng đèn hành lang chung bị chập chờn.",
            "priority": "MEDIUM",
        },
    )
    assert common_sr.status_code == 201, common_sr.text
    common_id = common_sr.json()["id"]

    no_unit_resp = client.post(
        f"/api/v1/service-requests/{common_id}/appointment",
        headers=_headers(appointment_case, "cskh", f"appt-nounit-{uuid4().hex[:8]}"),
        json={
            "assigned_staff_id": str(actors["tech1"].id),
            "starts_at": _iso_vn(day_after, 9, 0),
            "ends_at": _iso_vn(day_after, 10, 0),
        },
    )
    assert no_unit_resp.status_code == 422
    assert no_unit_resp.json()["error"]["code"] == "ERR-APPOINTMENT-UNIT-REQUIRED"

    sr_a = client.post(
        "/api/v1/resident/service-requests",
        headers=_headers(appointment_case, "resident_a", f"sr-perm-{uuid4().hex[:8]}"),
        json={
            "unit_id": str(appointment_case["unit_a"].id),
            "category_id": str(appointment_case["category"].id),
            "title": "Kiểm tra điều hòa phòng ngủ",
            "description": "Điều hòa không mát.",
            "priority": "HIGH",
        },
    ).json()

    other_bldg = client.post(
        f"/api/v1/service-requests/{sr_a['id']}/appointment",
        headers=_headers(appointment_case, "cskh_b2", f"appt-b2-{uuid4().hex[:8]}"),
        json={
            "assigned_staff_id": str(actors["tech1"].id),
            "starts_at": _iso_vn(day_after, 9, 0),
            "ends_at": _iso_vn(day_after, 10, 0),
        },
    )
    assert other_bldg.status_code == 404

    acc_denied = client.post(
        f"/api/v1/service-requests/{sr_a['id']}/appointment",
        headers=_headers(appointment_case, "accountant", f"appt-acc-{uuid4().hex[:8]}"),
        json={
            "assigned_staff_id": str(actors["tech1"].id),
            "starts_at": _iso_vn(day_after, 9, 0),
            "ends_at": _iso_vn(day_after, 10, 0),
        },
    )
    assert acc_denied.status_code == 403

    unassigned_tech = client.post(
        f"/api/v1/service-requests/{sr_a['id']}/appointment",
        headers=_headers(appointment_case, "tech2", f"appt-unassigned-{uuid4().hex[:8]}"),
        json={
            "assigned_staff_id": str(actors["tech2"].id),
            "starts_at": _iso_vn(day_after, 9, 0),
            "ends_at": _iso_vn(day_after, 10, 0),
        },
    )
    assert unassigned_tech.status_code == 404

    with database.get_session() as session:
        wo = WorkOrder(
            tenant_id=appointment_case["tenant"].id,
            site_id=appointment_case["site"].id,
            building_id=appointment_case["b1"].id,
            service_request_id=sr_a["id"],
            code=f"WO-{uuid4().hex[:8].upper()}",
            title="Kiểm tra điều hòa",
            description="Kiểm tra cục nóng và gas",
            status="ASSIGNED",
            assigned_to_id=actors["tech1"].id,
            created_by_id=actors["lead"].id,
            updated_by_id=actors["lead"].id,
        )
        session.add(wo)
        session.commit()

    tech_for_other = client.post(
        f"/api/v1/service-requests/{sr_a['id']}/appointment",
        headers=_headers(appointment_case, "tech1", f"appt-tech-other-{uuid4().hex[:8]}"),
        json={
            "assigned_staff_id": str(actors["tech2"].id),
            "starts_at": _iso_vn(day_after, 9, 0),
            "ends_at": _iso_vn(day_after, 10, 0),
        },
    )
    assert tech_for_other.status_code == 403

    tech_self = client.post(
        f"/api/v1/service-requests/{sr_a['id']}/appointment",
        headers=_headers(appointment_case, "tech1", f"appt-tech-self-{uuid4().hex[:8]}"),
        json={
            "assigned_staff_id": str(actors["tech1"].id),
            "starts_at": _iso_vn(day_after, 10, 0),
            "ends_at": _iso_vn(day_after, 11, 0),
        },
    )
    assert tech_self.status_code == 200, tech_self.text

    other_resident_confirm = client.post(
        f"/api/v1/resident/service-requests/{sr_a['id']}/appointment/confirm",
        headers=_headers(appointment_case, "resident_b", f"appt-other-res-{uuid4().hex[:8]}"),
        json={"expected_version": 1},
    )
    assert other_resident_confirm.status_code == 404

    other_res_notices = client.get(
        "/api/v1/resident/notifications",
        params={"include_read": "true"},
        headers=_headers(appointment_case, "resident_b"),
    ).json()["items"]
    assert not any(
        item.get("template_snapshot", {}).get("service_request_id") == sr_a["id"]
        for item in other_res_notices
    )

    confirm_key = f"appt-replay-revoke-{uuid4().hex[:8]}"
    first_confirm = client.post(
        f"/api/v1/resident/service-requests/{sr_a['id']}/appointment/confirm",
        headers=_headers(appointment_case, "resident_a", confirm_key),
        json={"expected_version": 1},
    )
    assert first_confirm.status_code == 200

    with database.get_session() as session:
        rel = session.get(UnitPersonRelationship, appointment_case["rel_a"].id)
        rel.valid_to = date.today() - timedelta(days=1)
        session.commit()

    revoked_replay = client.post(
        f"/api/v1/resident/service-requests/{sr_a['id']}/appointment/confirm",
        headers=_headers(appointment_case, "resident_a", confirm_key),
        json={"expected_version": 1},
    )
    assert revoked_replay.status_code == 404
    assert revoked_replay.json()["error"]["code"] == "ERR-SCOPE-NOTFOUND"

    with database.get_session() as session:
        rel = session.get(UnitPersonRelationship, appointment_case["rel_a"].id)
        rel.valid_to = None
        session.commit()


def test_repair_appointment_automatic_reminders_idempotent_and_reschedule_rearm(appointment_case):
    from app.models.platform import AuditEvent
    from app.models.service import ServiceRequestAppointment
    from app.services.repair_appointments import dispatch_due_appointment_reminders

    client = appointment_case["client"]
    actors = appointment_case["actors"]
    database = appointment_case["database"]

    sr = client.post(
        "/api/v1/resident/service-requests",
        headers=_headers(appointment_case, "resident_a", f"sr-rem-{uuid4().hex[:8]}"),
        json={
            "unit_id": str(appointment_case["unit_a"].id),
            "category_id": str(appointment_case["category"].id),
            "title": "Kiểm tra công tắc phòng khách",
            "description": "Công tắc đèn chập chờn cần kiểm tra theo lịch hẹn.",
            "priority": "MEDIUM",
        },
    ).json()

    now_utc = datetime.now(UTC)
    soon_start = (now_utc + timedelta(minutes=35)).replace(second=0, microsecond=0)
    soon_end = soon_start + timedelta(minutes=60)

    proposed = client.post(
        f"/api/v1/service-requests/{sr['id']}/appointment",
        headers=_headers(appointment_case, "cskh", f"appt-rem-prop-{uuid4().hex[:8]}"),
        json={
            "assigned_staff_id": str(actors["tech1"].id),
            "starts_at": soon_start.isoformat(),
            "ends_at": soon_end.isoformat(),
            "note": "Kỹ thuật viên mang thiết bị đo kiểm tra.",
        },
    )
    assert proposed.status_code == 200, proposed.text

    with database.get_session() as session:
        unconfirmed_sent = dispatch_due_appointment_reminders(session, now=now_utc, lead_minutes=60)
        session.commit()
    assert unconfirmed_sent == 0

    confirmed = client.post(
        f"/api/v1/resident/service-requests/{sr['id']}/appointment/confirm",
        headers=_headers(appointment_case, "resident_a", f"appt-rem-confirm-{uuid4().hex[:8]}"),
        json={"expected_version": 1},
    )
    assert confirmed.status_code == 200, confirmed.text

    tick_resp = client.post(
        "/api/v1/portal/jobs/tick",
        headers=_headers(appointment_case, "director"),
    )
    assert tick_resp.status_code == 200, tick_resp.text
    assert tick_resp.json()["appointment_reminders"] >= 1

    res_notices = client.get(
        "/api/v1/resident/notifications",
        params={"include_read": "true"},
        headers=_headers(appointment_case, "resident_a"),
    ).json()["items"]
    res_reminders = [
        item for item in res_notices
        if item["template_code"] == "REPAIR_APPOINTMENT_REMINDER"
        and item.get("template_snapshot", {}).get("service_request_id") == sr["id"]
    ]
    assert len(res_reminders) == 1

    tech_notices = client.get(
        "/api/v1/notifications",
        params={"include_read": "true"},
        headers=_headers(appointment_case, "tech1"),
    ).json()["items"]
    tech_reminders = [
        item for item in tech_notices
        if item["template_code"] == "REPAIR_APPOINTMENT_REMINDER_STAFF"
        and item.get("template_snapshot", {}).get("service_request_id") == sr["id"]
    ]
    assert len(tech_reminders) == 1

    second_tick = client.post(
        "/api/v1/portal/jobs/tick",
        headers=_headers(appointment_case, "director"),
    )
    assert second_tick.status_code == 200
    assert second_tick.json()["appointment_reminders"] == 0

    with database.get_session() as session:
        appt_row = session.scalar(
            select(ServiceRequestAppointment).where(ServiceRequestAppointment.service_request_id == sr["id"])
        )
        assert appt_row is not None and appt_row.reminder_sent_at is not None
        audit_row = session.scalar(
            select(AuditEvent).where(
                AuditEvent.resource_id == sr["id"],
                AuditEvent.event_type == "RepairAppointmentReminderSent",
            )
        )
        assert audit_row is not None

    later_start = (now_utc + timedelta(hours=4)).replace(second=0, microsecond=0)
    later_end = later_start + timedelta(minutes=60)
    updated = client.post(
        f"/api/v1/service-requests/{sr['id']}/appointment",
        headers=_headers(appointment_case, "cskh", f"appt-rem-upd-{uuid4().hex[:8]}"),
        json={
            "assigned_staff_id": str(actors["tech1"].id),
            "starts_at": later_start.isoformat(),
            "ends_at": later_end.isoformat(),
            "expected_version": 3,
        },
    )
    assert updated.status_code == 200, updated.text
    reconfirmed = client.post(
        f"/api/v1/resident/service-requests/{sr['id']}/appointment/confirm",
        headers=_headers(appointment_case, "resident_a", f"appt-rem-reconf-{uuid4().hex[:8]}"),
        json={"expected_version": 4},
    )
    assert reconfirmed.status_code == 200, reconfirmed.text

    with database.get_session() as session:
        too_early = dispatch_due_appointment_reminders(session, now=now_utc, lead_minutes=60)
        assert too_early == 0
        near_later = dispatch_due_appointment_reminders(
            session,
            now=later_start - timedelta(minutes=45),
            lead_minutes=60,
        )
        session.commit()
    assert near_later == 1

    revoked_start = (now_utc + timedelta(hours=7)).replace(second=0, microsecond=0)
    revoked_end = revoked_start + timedelta(minutes=60)
    assert client.post(
        f"/api/v1/service-requests/{sr['id']}/appointment",
        headers=_headers(appointment_case, "cskh", f"appt-rem-rev-{uuid4().hex[:8]}"),
        json={
            "assigned_staff_id": str(actors["tech1"].id),
            "starts_at": revoked_start.isoformat(),
            "ends_at": revoked_end.isoformat(),
            "expected_version": 6,
        },
    ).status_code == 200
    assert client.post(
        f"/api/v1/resident/service-requests/{sr['id']}/appointment/confirm",
        headers=_headers(appointment_case, "resident_a", f"appt-rem-rev-conf-{uuid4().hex[:8]}"),
        json={"expected_version": 7},
    ).status_code == 200

    with database.get_session() as session:
        tech_role = session.scalar(
            select(AccountRole).where(
                AccountRole.account_id == actors["tech1"].id,
                AccountRole.building_id == appointment_case["b1"].id,
            )
        )
        assert tech_role is not None
        tech_role.building_id = appointment_case["b2"].id
        session.commit()
        sent_after_revoke = dispatch_due_appointment_reminders(
            session,
            now=revoked_start - timedelta(minutes=30),
            lead_minutes=60,
        )
        session.commit()
        tech_role = session.scalar(select(AccountRole).where(AccountRole.account_id == actors["tech1"].id))
        tech_role.building_id = appointment_case["b1"].id
        session.commit()

    assert sent_after_revoke == 1
    tech_notices_after = client.get(
        "/api/v1/notifications",
        params={"include_read": "true"},
        headers=_headers(appointment_case, "tech1"),
    ).json()["items"]
    tech_reminders_after = [
        item for item in tech_notices_after
        if item["template_code"] == "REPAIR_APPOINTMENT_REMINDER_STAFF"
        and item.get("template_snapshot", {}).get("service_request_id") == sr["id"]
    ]
    assert len(tech_reminders_after) == 2
