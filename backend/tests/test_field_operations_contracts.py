import os
from datetime import UTC, date, datetime, timedelta
from io import BytesIO
from uuid import UUID, uuid4

import pytest
from PIL import Image
from sqlalchemy import delete, select

from app.models.account import Account, AccountRole
from app.models.building import Building
from app.models.operational_control import VisitorParking
from app.models.operations import SecurityIncident
from app.models.person import UnitPersonRelationship
from app.models.platform import Attachment
from app.models.resident_portal import ResidentCredential, VehicleRegistration
from app.models.service import ServiceRequestAppointment
from app.services.r2 import MAX_EVIDENCE_BYTES
from auth_test_support import mint_session_token
from test_portal_workflows import action, post, resource
from test_r2_integration import assign_and_start, create_request, create_work_order, r2_case
from test_r3_security_integration import security_case
from test_step1_fee_proration import concurrent_case
from test_steps2_3 import controlled_case
from test_steps4_5 import approve, record


pytestmark = [pytest.mark.integration, pytest.mark.skipif(
    os.getenv("GREENCITY_ISOLATED_SECURITY_TESTS") != "1", reason="Disposable PostgreSQL required")]
RECORDS = "/operations/records"
PORTAL = "/api/v1/portal"


def image_bytes(fmt="PNG"):
    stream = BytesIO()
    Image.new("RGB", (64, 64), "green").save(stream, format=fmt)
    return stream.getvalue()


def upload(case, path, actor, key=None, data=None, mime="image/png", **headers):
    return case["client"].post(path, content=image_bytes() if data is None else data, headers={
        **case["auth"][actor], "Idempotency-Key": key or uuid4().hex,
        "Content-Type": mime, **headers})


def expect(response, status=200):
    assert response.status_code == status, response.text[:500]
    return response.json()


@pytest.fixture
def field_case(controlled_case):
    case = controlled_case
    with case["database"].get_session() as session:
        other = Building(site_id=case["site"].id, code="B2", name="Synthetic field building")
        session.add(other)
        session.flush()
        agents = {}
        for label, role, building in (
            ("guard", "security", case["building"]), ("second", "security", case["building"]),
            ("desk", "cskh", case["building"]), ("outside", "security", other),
            ("unassigned", "security", None),
        ):
            agent = Account(tenant_id=case["tenant"].id, username="field_" + uuid4().hex,
                            full_name="Synthetic " + label, hashed_password="token-only-test-account")
            session.add(agent)
            session.flush()
            session.add(AccountRole(account_id=agent.id, site_id=case["site"].id, role=role,
                                    building_id=building.id if building else None))
            agents[label] = agent.id
        subject = session.scalar(select(Account.id).where(Account.person_id == case["owner"].id))
        session.commit()
    for label, identifier in agents.items():
        token = mint_session_token(case["database"], identifier, case["settings"].auth_secret(),
                                   claims={"active_site_id": str(case["site"].id)})
        case["auth"][label] = {"Authorization": "Bearer " + token}
    return {**case, "subject": str(subject), "agents": agents, "other_building": other.id}


def rule(case, **fields):
    return approve(case, record(case, "RULE", {"code": uuid4().hex, "revision": 1,
        "valid_from": "2020-01-01", "body": "Synthetic rule", "confirmed_rule_reference": "SYNTHETIC", **fields}))


def draft(case, source, key=None):
    return post(case, RECORDS, {
        "kind": "VIOLATION", "building_id": str(case["building"].id), "unit_id": str(case["unit"].id),
        "title": "Synthetic field violation", "data": {"rule_id": source["id"],
        "occurred_on": date.today().isoformat(), "description": "Synthetic field observation"}}, "guard", key)


def test_violation_review_photo_visibility_and_revocation(field_case):
    c = field_case
    client = c["client"]
    valid = rule(c)
    expired = rule(c, valid_to="2020-02-01")
    assert draft(c, expired).status_code == 409
    for actor in ("guard", "desk"):
        items = expect(client.get(PORTAL + RECORDS, params={"kind": "RULE"}, headers=c["auth"][actor]))["items"]
        assert {item["id"] for item in items} == {valid["id"]}
        options = expect(client.get(PORTAL + "/operations/options", headers=c["auth"][actor]))
        assert {item["id"] for item in options["operations_records"] if item["kind"] == "RULE"} == {valid["id"]}
        if actor == "guard":
            assert c["subject"] not in {item["id"] for item in options["accounts"]}
    row = expect(draft(c, valid), 201)
    actions = f"{RECORDS}/{row['id']}/actions"
    base = f"{RECORDS}/{row['id']}/evidence"
    photos = PORTAL + base
    for actor in ("second", "outside"):
        assert action(c, actions, row, "CANCEL", actor).status_code == 404
        assert upload(c, photos, actor).status_code == 404
        assert not expect(client.get(PORTAL + RECORDS, params={"kind": "VIOLATION"}, headers=c["auth"][actor]))["items"]
    assert action(c, actions, row, "SUBMIT", "guard").status_code == 422
    for verb in ("VERIFY", "APPROVE", "REJECT", "EXPLAIN", "APPEAL", "DECIDE", "CORRECTIVE_COMPLETE"):
        assert action(c, actions, row, verb, "guard").status_code == 403
    key = uuid4().hex
    photo = expect(upload(c, photos, "guard", key), 201)
    assert expect(upload(c, photos, "guard", key), 201)["id"] == photo["id"]
    hidden = expect(upload(c, photos, "guard"), 201)
    link = f"{photos}/{photo['id']}/content"
    publish = f"{base}/{photo['id']}/actions"
    assert action(c, publish, photo, "PUBLISH", "guard").status_code == 403
    assert client.get(photos, headers=c["auth"]["resident"]).status_code == 404
    row = expect(action(c, actions, row, "SUBMIT", "guard"))
    assert upload(c, photos, "guard").status_code == 409
    assert action(c, publish, photo, "PUBLISH", "desk").status_code == 409
    assert action(c, actions, row, "APPROVE", "content_director").status_code == 409
    assert action(c, actions, row, "VERIFY", "desk", {"subject_account_id": str(uuid4())}).status_code == 422
    row = expect(action(c, actions, row, "VERIFY", "desk", {"subject_account_id": c["subject"]}))
    assert row["data"]["verification"]["actor_id"] == str(c["agents"]["desk"])
    assert row["status"] == "SUBMITTED"
    photo = expect(action(c, publish, photo, "PUBLISH", "desk"))
    assert client.get(link, headers=c["auth"]["resident"]).status_code == 404
    resident_rows = PORTAL + "/operations/resident-records"
    params = {"unit_id": str(c["unit"].id)}
    assert not expect(client.get(resident_rows, params=params, headers=c["auth"]["resident"]))["items"]
    assert action(c, actions, row, "APPROVE", "desk").status_code == 403
    row = expect(action(c, actions, row, "APPROVE", "content_director"))
    assert row["status"] == "APPROVED"
    visible = expect(client.get(resident_rows, params=params, headers=c["auth"]["resident"]))["items"]
    assert visible[0]["id"] == row["id"] and "verification" not in visible[0]["data"]
    guard_rows = expect(client.get(PORTAL + RECORDS, params={"kind": "VIOLATION"}, headers=c["auth"]["guard"]))
    assert c["subject"] not in str(guard_rows)
    assert [item["id"] for item in expect(client.get(photos, headers=c["auth"]["resident"]))["items"]] == [photo["id"]]
    assert client.get(f"{photos}/{hidden['id']}/content", headers=c["auth"]["resident"]).status_code == 404
    assert client.get(link, headers=c["auth"]["resident"]).content == image_bytes()
    photo = expect(action(c, publish, photo, "UNPUBLISH", "desk"))
    assert client.get(link, headers=c["auth"]["resident"]).status_code == 404
    photo = expect(action(c, publish, photo, "PUBLISH", "desk"))
    key = uuid4().hex
    revoked = expect(action(c, publish, photo, "REVOKE", "desk", key=key))
    assert expect(action(c, publish, photo, "REVOKE", "desk", key=key)) == revoked
    assert action(c, publish, revoked, "PUBLISH", "desk").status_code == 409
    assert client.get(link, headers=c["auth"]["resident"]).status_code == 404
    assert client.get(link, headers=c["auth"]["desk"]).status_code == 404
    row = expect(action(c, actions, row, "DECIDE", "content_director", {"confirmed_process_reference": "SYN-TEST"}))
    assert action(c, actions, row, "CORRECTIVE_COMPLETE", "desk").status_code == 403
    assert expect(action(c, actions, row, "CORRECTIVE_COMPLETE", "content_director"))["status"] == "COMPLETED"


def test_publication_expires_on_reassignment_or_rejection(field_case):
    c = field_case
    with c["database"].get_session() as session:
        other = Account(tenant_id=c["tenant"].id, person_id=c["payer"].id, username="resident_" + uuid4().hex,
                        full_name="Synthetic occupant", hashed_password="token-only-test-account")
        session.add(other)
        session.flush()
        session.add(AccountRole(account_id=other.id, site_id=c["site"].id, role="resident",
                                building_id=c["building"].id))
        session.add(UnitPersonRelationship(tenant_id=c["tenant"].id, site_id=c["site"].id,
            building_id=c["building"].id, unit_id=c["unit"].id, person_id=c["payer"].id,
            relationship_type="family_member", valid_from=date(2025, 1, 1)))
        session.commit()
        other_id = str(other.id)
    token = mint_session_token(c["database"], UUID(other_id), c["settings"].auth_secret(),
                               claims={"active_site_id": str(c["site"].id)})
    other_headers = {"Authorization": "Bearer " + token}
    row = expect(draft(c, rule(c)), 201)
    actions = f"{RECORDS}/{row['id']}/actions"
    base = f"{RECORDS}/{row['id']}/evidence"
    photo = expect(upload(c, PORTAL + base, "guard", data=image_bytes("JPEG"), mime="image/jpeg"), 201)
    publish = f"{base}/{photo['id']}/actions"
    row = expect(action(c, actions, row, "SUBMIT", "guard"))
    subjects = f"{PORTAL}{RECORDS}/{row['id']}/subjects"
    choices = expect(c["client"].get(subjects, headers=c["auth"]["desk"]))["items"]
    assert {c["subject"], other_id} <= {str(choice["id"]) for choice in choices}
    assert all(set(choice) == {"id", "label"} for choice in choices)
    for role in ("resident", "guard", "outside"):
        assert c["client"].get(subjects, headers=c["auth"][role]).status_code in (403, 404)
    for subject in (c["subject"], other_id):
        row = expect(action(c, actions, row, "VERIFY", "desk", {"subject_account_id": subject}))
        if subject == other_id:
            assert action(c, publish, photo, "PUBLISH", "desk").status_code == 409
            photo = expect(c["client"].get(PORTAL + base, headers=c["auth"]["desk"]))["items"][0]
            assert not photo["published_to_resident"]
        photo = expect(action(c, publish, photo, "PUBLISH", "desk"))
    row = expect(action(c, actions, row, "REJECT", "content_director"))
    row = expect(action(c, actions, row, "SUBMIT", "guard"))
    assert action(c, actions, row, "APPROVE", "checker").status_code == 409
    row = expect(action(c, actions, row, "VERIFY", "desk", {"subject_account_id": c["subject"]}))
    expect(action(c, actions, row, "APPROVE", "checker"))
    assert not expect(c["client"].get(PORTAL + base, headers=c["auth"]["resident"]))["items"]
    assert c["client"].get(PORTAL + base, headers=other_headers).status_code == 404


def test_independent_violation_approval_and_corrective_completion(field_case):
    c = field_case
    row = record(c, "VIOLATION", {"rule_id": rule(c)["id"], "occurred_on": date.today().isoformat(),
        "description": "Synthetic violation", "evidence_reference": "SYN-REFERENCE",
        "subject_account_id": c["subject"]}, unit=True)
    path = f"{RECORDS}/{row['id']}/actions"
    row = expect(action(c, path, row, "SUBMIT"))
    for verb in ("APPROVE", "REJECT"):
        response = action(c, path, row, verb)
        assert response.status_code == 403 and "ERR-INDEPENDENT-CHECKER" in response.text
    row = expect(action(c, path, row, "APPROVE", "checker"))
    process = {"confirmed_process_reference": "SYN-PROCESS"}
    assert action(c, path, row, "DECIDE", "cskh", process).status_code == 403
    row = expect(action(c, path, row, "DECIDE", "checker", process))
    assert action(c, path, row, "CORRECTIVE_COMPLETE", "cskh").status_code == 403
    assert expect(action(c, path, row, "CORRECTIVE_COMPLETE", "checker"))["status"] == "COMPLETED"


def test_private_upload_rollback_and_quarantine(field_case, monkeypatch, tmp_path):
    c = field_case
    row = expect(draft(c, rule(c)), 201)
    base = f"{PORTAL}{RECORDS}/{row['id']}/evidence"
    monkeypatch.setattr(c["settings"], "private_storage_path", tmp_path)

    def fail(*args, **kwargs):
        raise RuntimeError("Synthetic transaction failure")

    with monkeypatch.context() as patch:
        patch.setattr("app.api.field_evidence.remember_idempotency", fail)
        response = upload(c, base, "guard")
        assert response.status_code == 500 and "Synthetic transaction failure" not in response.text
    assert not [path for path in tmp_path.rglob("*") if path.is_file()]
    assert not expect(c["client"].get(base, headers=c["auth"]["guard"]))["items"]
    photo = expect(upload(c, base, "guard"), 201)
    with c["database"].get_session() as session:
        session.get(Attachment, UUID(photo["id"])).is_quarantined = True
        session.commit()
    assert action(c, f"{RECORDS}/{row['id']}/actions", row, "SUBMIT", "guard").status_code == 422
    assert not expect(c["client"].get(base, headers=c["auth"]["desk"]))["items"]
    assert c["client"].get(f"{base}/{photo['id']}/content", headers=c["auth"]["desk"]).status_code == 404


def test_guard_draft_ownership_and_replay_after_revocation(field_case):
    c = field_case
    active = rule(c)
    for kind in ("RULE", "VIOLATION"):
        assert c["client"].get(PORTAL + RECORDS, params={"kind": kind},
                               headers=c["auth"]["unassigned"]).status_code == 404
    key = uuid4().hex
    row = expect(draft(c, active, key), 201)
    path = f"{RECORDS}/{row['id']}/actions"
    photos = f"{PORTAL}{RECORDS}/{row['id']}/evidence"
    photo_key = uuid4().hex
    photo = expect(upload(c, photos, "guard", photo_key), 201)
    url = f"{photos}/{photo['id']}/content"
    assert c["client"].get(url, headers=c["auth"]["second"]).status_code == 404
    assert c["client"].get(url, headers=c["auth"]["unassigned"]).status_code == 404
    second_row = expect(draft(c, active), 201)
    wrong_link = url.replace(row["id"], second_row["id"])
    assert c["client"].get(wrong_link, headers=c["auth"]["guard"]).status_code == 404
    fields = {**row["data"], "evidence_reference": "SYN-123"}
    assert action(c, path, row, "EDIT", "guard", {**fields, "subject_account_id": c["subject"]}).status_code == 403
    row = expect(action(c, path, row, "EDIT", "guard", fields))
    assert expect(action(c, path, row, "CANCEL", "guard"))["status"] == "CANCELLED"
    with c["database"].get_session() as session:
        session.execute(delete(AccountRole).where(AccountRole.account_id == c["agents"]["guard"]))
        session.commit()
    assert draft(c, active, key).status_code in (401, 403, 404)
    assert upload(c, photos, "guard", photo_key).status_code in (401, 403, 404)
    assert c["client"].get(url, headers=c["auth"]["guard"]).status_code in (401, 403, 404)


def test_security_photo_contract_and_isolation(security_case):
    c = security_case
    client = c["client"]
    ids = [uuid4(), uuid4()]
    with c["database"].get_session() as session:
        for ident in ids:
            session.add(SecurityIncident(id=ident, tenant_id=c["tenant"].id, site_id=c["sites"][0].id,
                building_id=c["buildings"][0].id, code="INC-" + uuid4().hex[:12], incident_type="SECURITY",
                severity="LOW", status="NEW", title="Synthetic incident", description="Synthetic field note",
                occurred_at=datetime.now(UTC), reported_by_id=c["guards"]["guard_a"].id))
        session.commit()
    base = f"/api/v1/security/incidents/{ids[0]}/evidence"
    url = base + "/photo"
    assert upload(c, url, "guard_b").status_code == 404
    assert upload(c, url, "foreign_guard").status_code == 404
    assert upload(c, url, "guard_a", mime="text/plain").status_code == 415
    assert upload(c, url, "guard_a", data=b"x" * (MAX_EVIDENCE_BYTES + 1)).status_code == 413
    assert upload(c, url, "guard_a", data=b"invalid").status_code == 422
    assert upload(c, url, "guard_a", **{"X-File-Name": "..%2Fimg.png"}).status_code == 422
    assert upload(c, url, "guard_a", **{"X-File-Name": "img.png%0D"}).status_code == 422
    assert upload(c, url, "guard_a", **{"X-Evidence-Description": "bad%0Aline"}).status_code == 422
    key = uuid4().hex
    info = {"X-Evidence-Description": "%E1%BA%A2nh%20s%E1%BA%A3nh"}
    photo = expect(upload(c, url, "guard_a", key, **info), 201)
    assert photo["attachment_id"] and photo["description"] == "Ảnh sảnh"
    assert expect(upload(c, url, "guard_a", key, **info), 201) == photo
    assert upload(c, url, "guard_a", key).status_code == 409
    link = f"{base}/{photo['id']}/content"
    response = client.get(link, headers=c["auth"]["director"])
    assert response.content == image_bytes()
    assert response.headers["cache-control"] == "private, no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert client.get(link.replace(str(ids[0]), str(ids[1])), headers=c["auth"]["guard_a"]).status_code == 404
    assert client.get(link, headers=c["auth"]["guard_b"]).status_code == 404
    with c["database"].get_session() as session:
        session.get(Attachment, UUID(photo["attachment_id"])).is_quarantined = True
        session.commit()
    assert client.get(link, headers=c["auth"]["guard_a"]).status_code == 404
    assert upload(c, url, "guard_a", key, **info).status_code == 404


def test_technical_photo_stages_and_legacy_replay(r2_case):
    c = r2_case
    req = create_request(c, "field-stage")
    work = assign_and_start(c, create_work_order(c, req["id"], "field-stage"))
    assert work["building_name"] and work["priority"] == req["priority"]
    assert work["repair_appointment_starts_at"] is None
    assert work["unit_number"] == c["units"][0].unit_number
    start = datetime.now(UTC) + timedelta(days=1)
    with c["database"].get_session() as session:
        appointment = ServiceRequestAppointment(
            tenant_id=UUID(work["tenant_id"]), site_id=UUID(work["site_id"]), building_id=UUID(work["building_id"]),
            unit_id=UUID(req["unit_id"]), service_request_id=UUID(req["id"]), work_order_id=UUID(work["id"]),
            assigned_staff_id=c["accounts"]["tech"].id, proposed_by_id=c["accounts"]["cskh"].id,
            updated_by_id=c["accounts"]["cskh"].id, status="CONFIRMED",
            starts_at=start, ends_at=start + timedelta(hours=1))
        session.add(appointment)
        session.commit()
        detail = f"/api/v1/work-orders/{work['id']}"
        scheduled = expect(c["client"].get(detail, headers=c["auth"]["tech"]))
        assert scheduled["repair_appointment_status"] == "CONFIRMED"
        assert datetime.fromisoformat(scheduled["repair_appointment_starts_at"]) == start
        calendar = expect(c["client"].get(
            "/api/v1/portal/operations/my-schedule",
            params={"day": date.today().isoformat()},
            headers=c["auth"]["tech"],
        ))
        order_entry = next(item for item in calendar["unscheduled"] if item["id"] == work["id"])
        assert order_entry["building_name"] == work["building_name"]
        assert order_entry["unit_number"] == c["units"][0].unit_number
        assert order_entry["priority"] == req["priority"]
        assert order_entry["is_maintenance"] is False
        appt_entry = next(item for item in calendar["items"] if item["kind"] == "REPAIR_APPOINTMENT")
        assert appt_entry["work_order_id"] == work["id"]
        appointment.status = "CANCELLED"
        session.commit()
        assert expect(c["client"].get(detail, headers=c["auth"]["tech"]))["repair_appointment_status"] is None
    path = f"/api/v1/work-orders/{work['id']}/evidence"
    key = uuid4().hex
    legacy = expect(upload(c, path, "tech", key), 201)
    assert legacy["evidence_stage"] == "GENERAL"
    assert datetime.fromisoformat(legacy["created_at"]).tzinfo is not None
    assert expect(upload(c, path, "tech", key, **{"X-Evidence-Stage": "GENERAL"}), 201) == legacy
    assert upload(c, path, "tech", key, **{"X-Evidence-Stage": "AFTER"}).status_code == 409
    assert upload(c, path, "tech", **{"X-Evidence-Stage": "ACCEPTANCE"}).status_code == 422
    for stage in ("BEFORE", "AFTER"):
        assert expect(upload(c, path, "tech", **{"X-Evidence-Stage": stage}), 201)["evidence_stage"] == stage
    rows = expect(c["client"].get(path, headers=c["auth"]["lead"]))
    assert {row["evidence_stage"] for row in rows} == {"GENERAL", "BEFORE", "AFTER"}
    assert all(row["created_at"] for row in rows)


def test_parking_duplicate_plate_replay_and_exit(field_case):
    c = field_case
    path = "/control/visitor-parking"
    lot = resource(c, "PARKING", capacity=5)
    start = datetime.now(UTC) - timedelta(minutes=10)
    key = uuid4().hex
    body = {"resource_id": lot["id"], "plate": "51C-002.11", "vehicle_type": "CAR",
            "rate_vnd": 15000, "entered_at": start.isoformat()}
    first = expect(post(c, path, body, "guard", key), 201)
    assert expect(post(c, path, body, "guard", key), 201)["id"] == first["id"]
    assert post(c, path, body, "outside").status_code in (403, 404)
    assert post(c, path, {**body, "plate": " -- "}, "guard").status_code == 422
    duplicate = post(c, path, {**body, "plate": "51c002 11"}, "second")
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "ERR-VISITOR-ALREADY-ENTERED"
    action_path = f"{path}/{first['id']}/actions"
    leave = {"action": "EXIT", "expected_version": first["version"], "reason": "Synthetic exit",
             "data": {"exited_at": datetime.now(UTC).isoformat()}}
    assert post(c, action_path, leave, "outside").status_code in (403, 404)
    result = expect(post(c, action_path, leave, "guard"))
    assert result["status"] == "EXITED" and result["fee_vnd"] == 15000
    again = expect(post(c, path, {**body, "entered_at": datetime.now(UTC).isoformat()}, "second"), 201)
    assert again["id"] != first["id"]
    listing = expect(c["client"].get(PORTAL + path, params={"q": "51C00211"}, headers=c["auth"]["guard"]))
    assert [row["status"] for row in listing["items"]] == ["ENTERED", "EXITED"]
    future = (datetime.now(UTC) + timedelta(minutes=5)).isoformat()
    mobile = {**body, "plate": "51C-003.11", "entered_at": "SERVER_NOW"}
    assert post(c, path, {**mobile, "entered_at": future}, "guard").status_code == 422
    key = uuid4().hex
    entry = expect(post(c, path, mobile, "guard", key), 201)
    assert expect(post(c, path, mobile, "guard", key), 201)["entered_at"] == entry["entered_at"]
    endpoint = f"{path}/{entry['id']}/actions"
    assert post(c, endpoint, {**leave, "data": {"exited_at": future}}, "guard").status_code == 422
    leave["data"]["exited_at"] = "SERVER_NOW"
    key = uuid4().hex
    exit_row = expect(post(c, endpoint, leave, "guard", key))
    assert expect(post(c, endpoint, leave, "guard", key))["exited_at"] == exit_row["exited_at"]
    assert datetime.fromisoformat(exit_row["exited_at"]) >= datetime.fromisoformat(entry["entered_at"])


def test_lookup_before_limit_and_building_scope(field_case):
    c = field_case
    parking = UUID(resource(c, "PARKING", capacity=300)["id"])
    scope = dict(tenant_id=c["tenant"].id, site_id=c["site"].id, building_id=c["building"].id,
                 account_id=UUID(c["subject"]), unit_id=c["unit"].id)
    with c["database"].get_session() as session:
        for index in range(205):
            created = datetime.now(UTC) - timedelta(hours=206 - index)
            vehicle = VehicleRegistration(**scope, created_at=created, resource_id=parking, vehicle_type="CAR",
                                          plate=f"30A-{index:05d}", status="ACTIVE", policy_snapshot={})
            session.add(vehicle)
            session.add(ResidentCredential(**scope, created_at=created, code=f"CARD-{index:05d}",
                                            status="LOCKED", valid_to=date.today() + timedelta(days=60)))
            session.add(VisitorParking(**scope, created_at=created, resource_id=parking, plate=f"51C-{index:05d}",
                                       vehicle_type="CAR", entered_at=created, rate_vnd=1000))
        session.commit()
    for endpoint, query, field in (
        ("vehicles", "30a 000.00", "plate"), ("credentials", "card 00000", "code"),
        ("control/access-cards", "CARD00000", "code"), ("control/visitor-parking", "51c.00000", "plate"),
    ):
        url = PORTAL + "/" + endpoint
        def lookup(actor="guard", **params):
            return c["client"].get(url, headers=c["auth"][actor], params=params)
        listed = expect(lookup())["items"]
        assert len(listed) == 200
        assert all(not item[field].endswith("00000") for item in listed)
        matches = expect(lookup(q=query, building_id=str(c["building"].id), limit=1))["items"]
        assert len(matches) == 1 and matches[0][field].endswith("00000")
        assert "account_id" not in matches[0] and "policy_snapshot" not in matches[0]
        assert lookup("unassigned", q=query).status_code == 404
        if endpoint in ("vehicles", "credentials"):
            own = expect(lookup("resident", q=query, unit_id=str(c["unit"].id)))["items"]
            assert len(own) == 1 and own[0]["account_id"] == c["subject"]
            assert lookup("resident", q="0000", suffix=True, unit_id=str(c["unit"].id)).status_code == 403
        if endpoint == "credentials":
            assert expect(lookup(q="0000", suffix=True, vehicle_only=True))["items"] == []
        assert not expect(lookup("outside", q=query))["items"]
        assert not expect(lookup(q=query, building_id=str(c["other_building"])))["items"]
        assert lookup(q="---").status_code == 422
        assert lookup(q="000", suffix=True).status_code == 422
        assert expect(lookup(q="0000", suffix=True))["items"] == matches
        assert not expect(lookup("outside", q="0000", suffix=True))["items"]
        assert not expect(lookup(q="0000", suffix=True, building_id=str(c["other_building"])))["items"]
        assert not expect(lookup(q="0000"))["items"]
        assert lookup(limit=201).status_code == 422
