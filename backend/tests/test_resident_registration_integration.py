"""Exercise resident registration against the disposable PostgreSQL database."""
from datetime import date, timedelta
from urllib.parse import parse_qs, urlsplit
from uuid import UUID, uuid4

from sqlalchemy import func, select

from app.core.security import create_token
from app.models.account import Account, AccountRole
from app.models.property import LeaseContract
from app.models.resident_registration import ResidentRegistration
from app.models.resident_portal import PortalDossier
from app.services.r2 import utc_now
from test_r6_resident_service_requests_integration import pytestmark, resident_request_case


ROOT = "/api/v1/portal/resident-registrations"
PASSWORD = "Synthetic registration test passphrase!"


def location(case, *, other=False):
    prefix = "other_" if other else ""
    return {
        "site_code": case[prefix + "site"].code,
        "building_code": case[prefix + "building"].code,
        "unit_number": case[prefix + "unit"].unit_number,
        "relationship_type": "family_member", "residency_type": "TEMPORARY",
        "tracking_code": uuid4().hex + uuid4().hex,
    }


def applicant(case, identity, *, email=None):
    return {**location(case), "full_name": "Synthetic Applicant " + identity[-1],
            "identity_number": identity, "birth_date": "1995-06-15",
            "phone": "0900000000", "email": email}


def expect(response, status=200):
    assert response.status_code == status, response.text
    return response.json()


def decide(case, row, **fields):
    return case["client"].post(f"{ROOT}/review/{row['id']}/decision", headers=case["auth"]["cskh"], json={
        "expected_version": row["version"], "action": "APPROVE", "reason": "Synthetic evidence reviewed", **fields,
    })


def delivery(case, row, **fields):
    return expect(case["client"].post(f"{ROOT}/review/{row['id']}/activation", headers=case["auth"]["cskh"], json={
        "expected_version": row["version"], **fields,
    }))


def activate(client, row, token):
    return client.post(f"{ROOT}/{row['id']}/activate", json={"token": token, "password": PASSWORD})


def test_two_residents_same_apartment_can_activate_after_independent_review(resident_request_case, monkeypatch):
    case = resident_request_case
    client, auth, database = case["client"], case["auth"], case["database"]
    first = applicant(case, "000000000001", email="counter@example.invalid")
    second = applicant(case, "000000000002", email="email@example.invalid")
    first_row = expect(client.post(ROOT, json=first), 201)
    second_row = expect(client.post(ROOT, json=second), 201)
    assert first_row["status"] == second_row["status"] == "SUBMITTED"
    assert first_row["next_action"] == "CONTACT_OWNER"
    assert first_row["id"] != second_row["id"]
    assert expect(client.post(ROOT, json=first), 201) == first_row
    assert client.post(f"{ROOT}/{first_row['id']}/status", json={"tracking_code": second["tracking_code"]}).status_code == 404

    owner_path = f"{ROOT}/owner/{first_row['id']}/confirm"
    assert client.post(owner_path, headers=auth["housemate"]).status_code == 403
    assert client.get(f"{ROOT}/review", headers=auth["housemate"]).status_code == 403
    assert decide(case, first_row, identity_number=first["identity_number"]).status_code == 422
    confirmed = expect(client.post(owner_path, headers=auth["resident"]))
    assert confirmed["owner_confirmed"]
    track_path = f"{ROOT}/{first_row['id']}/status"
    track_body = {"tracking_code": first["tracking_code"]}
    assert expect(client.post(track_path, json=track_body))["next_action"] == "WAIT_STAFF"
    assert decide(case, first_row, identity_number=first["identity_number"]).status_code == 409
    first_row = {**first_row, "version": confirmed["version"]}
    assert decide(case, first_row, identity_number=second["identity_number"]).status_code == 422
    assert decide(case, first_row, identity_number=first["identity_number"], activation_channel="COUNTER").status_code == 422
    assert expect(client.post(track_path, json=track_body))["status"] == "SUBMITTED"
    approval = decide(case, first_row, identity_number=first["identity_number"], activation_channel="COUNTER",
                      evidence_reference="COUNTER-TEST-01")
    approved = expect(approval)
    assert "no-store" in approval.headers["Cache-Control"]
    assert approved["delivery"] == "COUNTER"
    assert decide(case, first_row, identity_number=first["identity_number"], activation_channel="COUNTER",
                  evidence_reference="COUNTER-TEST-01").status_code == 409

    waiting = expect(decide(case, second_row, action="SUPPLEMENT"))
    assert waiting["next_action"] == "WAITING_INFO"
    second_row = expect(client.post(f"{ROOT}/{second_row['id']}/supplement", json={
        "tracking_code": second["tracking_code"], "expected_version": waiting["version"], "note": "Synthetic supplement",
    }))
    def fail_delivery(*args):
        raise OSError("Synthetic email transport failure")

    monkeypatch.setattr("app.services.portal_mail.send_message", fail_delivery)
    second_approved = expect(decide(case, second_row, identity_number=second["identity_number"],
                                    evidence_reference="COUNTER-TEST-02", activation_channel="EMAIL"))
    assert approved["status"] == second_approved["status"] == "APPROVED"
    assert second_approved["delivery"] == "EMAIL_FAILED" and "token" not in second_approved
    second_track = f"{ROOT}/{second_row['id']}/status"
    second_tracking = {"tracking_code": second["tracking_code"]}
    assert expect(client.post(second_track, json=second_tracking))["next_action"] == "EMAIL_FAILED"
    with database.get_session() as session:
        pending = session.get(ResidentRegistration, UUID(first_row["id"]))
        assert pending.account_id is None and pending.person_id is None
        assert pending.identity_hash != first["identity_number"] and pending.identity_suffix == "0001"
        assert pending.activation_hash != approved["token"]
        assert session.get(ResidentRegistration, UUID(second_row["id"])).activation_hash is None

    assert expect(client.post(track_path, json=track_body))["next_action"] == "COUNTER"
    with database.get_session() as session:
        session.get(ResidentRegistration, UUID(first_row["id"])).activation_until = utc_now() - timedelta(seconds=1)
        session.commit()
    assert activate(client, approved, approved["token"]).status_code == 422
    assert expect(client.post(track_path, json=track_body))["next_action"] == "ACTIVATION_EXPIRED"
    fresh = delivery(case, approved, channel="COUNTER", evidence_reference="COUNTER-TEST-01")
    activated = expect(activate(client, approved, fresh["token"]))
    assert activated["status"] == "ACTIVATED"
    assert activated["next_action"] == "ACTIVATED"
    assert activate(client, approved, fresh["token"]).status_code == 422
    assert expect(client.post(f"{ROOT}/{first_row['id']}/status", json={"tracking_code": first["tracking_code"]}))["username"] == activated["username"]

    messages = []
    monkeypatch.setattr("app.services.portal_mail.require_smtp", lambda settings: None)
    monkeypatch.setattr("app.services.portal_mail.send_message", lambda *args: messages.append(args))
    email_delivery = delivery(case, second_approved, channel="EMAIL")
    assert email_delivery["delivery"] == "EMAIL" and "token" not in email_delivery
    assert expect(client.post(f"{ROOT}/{second_row['id']}/status", json={"tracking_code": second["tracking_code"]}))["next_action"] == "EMAIL"
    assert len(messages) == 1 and messages[0][1] == second["email"]
    fragment = urlsplit(messages[0][3].splitlines()[1]).fragment
    route, query = fragment.split("?", 1)
    params = parse_qs(query)
    assert route == "/resident-activation" and params["registration"] == [second_row["id"]]
    second_activated = expect(activate(client, second_approved, params["token"][0]))
    assert second_activated["username"] != activated["username"]

    unit_id = str(case["unit"].id)
    for item, verified in [(activated, False), (second_activated, True)]:
        with database.get_session() as session:
            account = session.scalar(select(Account).where(Account.username == item["username"]))
            assert (account.email_verified_at is not None) == verified
            owner_account, owner_person = case["residents"]["resident"]
            scope = {f"{key}_id": case[key].id for key in ("tenant", "site", "building", "unit")}
            dossier = PortalDossier(**scope, account_id=owner_account.id, person_id=owner_person.id,
                                    kind="LEASE", title="Synthetic lease", data={}, valid_from=date.today())
            session.add(dossier)
            session.flush()
            session.add(LeaseContract(**scope, account_id=owner_account.id, dossier_id=dossier.id,
                                      lessor_person_id=owner_person.id, lessee_person_id=account.person_id,
                                      reference="SYNTHETIC-LEASE", terms={}, valid_from=date.today(),
                                      valid_to=date.today() + timedelta(days=30)))
            session.commit()
        login = expect(client.post("/api/v1/auth/login", json={"username": item["username"], "password": PASSWORD}))
        headers = {"Authorization": "Bearer " + login["access_token"]}
        profile = expect(client.get("/api/v1/portal/profile", headers=headers))
        assert profile["units"][0]["id"] == unit_id
        assert set(profile["units"][0]["permissions"]) == {"profile", "requests", "parking", "booking"}
        assert client.get("/api/v1/resident/billing/invoices", headers=headers, params={
            "unit_id": unit_id, "as_of": utc_now().isoformat(),
        }).status_code == 404
        assert client.get("/api/v1/portal/documents", headers=headers, params={"unit_id": unit_id}).status_code == 404
        leases_path = "/api/v1/portal/property/leases"
        assert expect(client.get(leases_path, headers=auth["resident"], params={"unit_id": unit_id}))["items"]
        assert expect(client.get(leases_path, headers=headers, params={"unit_id": unit_id}))["items"] == []
        history = expect(client.get(f"/api/v1/portal/property/units/{unit_id}/history", headers=headers))
        assert history["leases"] == []


def test_apartment_link_only_prefills_scoped_location(resident_request_case, monkeypatch):
    case = resident_request_case
    client, auth = case["client"], case["auth"]
    body = {"unit_id": str(case["unit"].id)}
    issue_path = ROOT + "/owner/apartment-links"
    resolve_path = ROOT + "/apartment-links/resolve"
    assert client.post(issue_path, json=body).status_code == 401
    assert client.post(issue_path, json=body, headers=auth["housemate"]).status_code == 403
    assert client.post(issue_path, json={"unit_id": str(case["other_unit"].id)}, headers=auth["resident"]).status_code == 404
    issued = expect(client.post(issue_path, json=body, headers=auth["resident"]))
    preview = expect(client.post(resolve_path, json={"code": issued["code"]}))
    assert preview == {key: location(case)[key] for key in ("site_code", "building_code", "unit_number")}
    assert client.post(resolve_path, json={"code": issued["code"] + "x"}).status_code == 422
    assert client.post(resolve_path, json={"code": auth["resident"]["Authorization"].split()[1]}).status_code == 422
    candidate = {**applicant(case, "000000000004"), **preview}
    registration = expect(client.post(ROOT, json=candidate), 201)
    assert registration["next_action"] == "CONTACT_OWNER"
    assert decide(case, registration, identity_number=candidate["identity_number"]).status_code == 422
    expiry_secret = []

    def capture_token(payload, secret, lifetime):
        expiry_secret.append(secret)
        return create_token(payload, secret, lifetime)

    monkeypatch.setattr("app.api.resident_registration.create_token", capture_token)
    expect(client.post(issue_path, json=body, headers=auth["resident"]))
    expired = create_token({"sub": body["unit_id"]}, expiry_secret[0], -1)
    assert client.post(resolve_path, json={"code": expired}).status_code == 422


def test_existing_resident_links_another_apartment_with_review_at_target_site(resident_request_case):
    case = resident_request_case
    client, auth, database = case["client"], case["auth"], case["database"]
    body = location(case, other=True)
    row = expect(client.post(f"{ROOT}/link", headers=auth["housemate"], json=body), 201)
    assert expect(client.get(f"{ROOT}/review", headers=auth["cskh"], params={"registration_id": row["id"]}))["items"] == []
    assert decide(case, row, evidence_reference="NO-SITE-ACCESS").status_code == 404

    with database.get_session() as session:
        session.add(AccountRole(account_id=case["staff"].id, role="cskh", site_id=case["other_site"].id,
                                building_id=case["other_building"].id))
        before = session.scalar(select(func.count()).select_from(Account))
        session.commit()
    switch = expect(client.post("/api/v1/auth/switch-site", headers=auth["cskh"], json={"site_id": str(case["other_site"].id)}))
    headers = {"Authorization": "Bearer " + switch["access_token"]}
    linked = expect(client.post(f"{ROOT}/review/{row['id']}/decision", headers=headers, json={
        "expected_version": row["version"], "action": "APPROVE", "reason": "Verified at counter", "evidence_reference": "LINK-TEST-01",
    }))
    assert linked["status"] == "LINKED"
    switch = expect(client.post("/api/v1/auth/switch-site", headers=auth["housemate"], json={"site_id": str(case["other_site"].id)}))
    profile = expect(client.get("/api/v1/portal/profile", headers={"Authorization": "Bearer " + switch["access_token"]}))
    assert profile["units"][0]["id"] == str(case["other_unit"].id)
    with database.get_session() as session:
        assert session.scalar(select(func.count()).select_from(Account)) == before
