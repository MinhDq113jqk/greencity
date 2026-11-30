"""Department authority, scoped invitations and one-time employee activation."""
from datetime import timedelta
import os
from urllib.parse import parse_qs, urlsplit
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select

from app.models.account import Account, AccountRole
from app.models.building import Building
from app.models.operational_control import AccountInvitation, OperationsRecord
from app.services.r2 import utc_now
from auth_test_support import mint_session_token
from test_r6_resident_service_requests_integration import resident_request_case

pytestmark = [pytest.mark.integration, pytest.mark.skipif(
    os.getenv("GREENCITY_ISOLATED_SECURITY_TESTS") != "1", reason="Disposable PostgreSQL required",
)]
ROOT = "/api/v1/portal"
PASSWORD = "Synthetic employee activation passphrase!"


@pytest.fixture
def case(resident_request_case):
    case = {**resident_request_case, "auth": resident_request_case["auth"].copy()}
    with case["database"].get_session() as session:
        accounts = {}
        grants = {}
        second = Building(site_id=case["site"].id, code=uuid4().hex[:8], name="Synthetic second building")
        session.add(second)
        session.flush()
        for label, role, building_id in [
            ("head", "technical_lead", case["building"].id),
            ("worker", "technician", case["building"].id),
            ("director", "director", None),
            ("security", "security", case["building"].id),
            ("foreignhead", "technical_lead", second.id),
        ]:
            account = Account(tenant_id=case["tenant"].id, username="staff_test_" + uuid4().hex,
                              full_name="Synthetic " + label, hashed_password="unused-for-synthetic-session")
            session.add(account)
            session.flush()
            grant = AccountRole(account_id=account.id, role=role, site_id=case["site"].id, building_id=building_id)
            session.add(grant)
            session.flush()
            accounts[label], grants[label] = account, grant
        session.commit()
    for label, account in accounts.items():
        token = mint_session_token(case["database"], account.id, case["settings"].auth_secret(),
                                   claims={"active_site_id": str(case["site"].id)})
        case["auth"][label] = {"Authorization": "Bearer " + token}
    return {**case, "staff_accounts": accounts, "grants": grants, "second_building": second}


def post(case, path, body, actor="head", key=None):
    return case["client"].post(ROOT + path, headers={**case["auth"][actor], "Idempotency-Key": key or uuid4().hex}, json=body)


def expect(response, status=200):
    assert response.status_code == status, response.text
    return response.json()


def invitation_body(case, **overrides):
    return {"building_id": str(case["building"].id), "username": "synthetic_" + uuid4().hex,
            "full_name": "Synthetic New Employee", "role": "technician", "email": "employee@example.invalid",
            "verification_reference": "SYNTHETIC-ONBOARDING", **overrides}


def counter(case, row, actor="head"):
    return post(case, f"/staff-provisioning/invitations/{row['id']}/counter", {
        "expected_version": row["version"], "reason": "Verified employee at counter",
        "verification_reference": "SYNTHETIC-HANDOVER",
    }, actor)


def accept(case, row, token):
    return case["client"].post(ROOT + f"/invitations/{row['id']}/accept", json={"token": token, "password": PASSWORD})


def test_head_scope_idempotency_activation_and_no_delegation(case):
    options = expect(case["client"].get(ROOT + "/staff-provisioning/options", headers=case["auth"]["head"]))
    assert options["scopes"] == [{"building_id": str(case["building"].id),
                                   "building_name": case["building"].name, "roles": ["technician"]}]
    body = invitation_body(case)
    for actor in ("worker", "cskh", "resident", "security", "foreignhead"):
        assert post(case, "/control/invitations", body, actor).status_code == 403
    for role in ("admin", "director", "technical_lead", "accountant", "security", "resident"):
        assert post(case, "/control/invitations", {**body, "role": role}).status_code == 403
    assert post(case, "/control/invitations", {**body, "building_id": str(case["second_building"].id)}).status_code == 403
    assert post(case, "/control/invitations", {**body, "building_id": str(case["other_building"].id)}).status_code == 404
    key = uuid4().hex
    row = expect(post(case, "/control/invitations", body, key=key), 201)
    assert expect(post(case, "/control/invitations", body, key=key), 201)["id"] == row["id"]
    assert post(case, "/control/invitations", body).status_code == 409
    with case["database"].get_session() as session:
        account = session.get(Account, UUID(row["target_account_id"]))
        assert not account.is_active
        grant = session.scalar(select(AccountRole).where(AccountRole.account_id == account.id))
        assert not grant.can_provision_staff and grant.role == "technician"
        assert session.scalar(select(func.count()).select_from(Account).where(Account.username == body["username"])) == 1
    assert case["client"].post("/api/v1/auth/login", json={"username": body["username"], "password": PASSWORD}).status_code == 401
    assert counter(case, row, "foreignhead").status_code == 403
    issued = expect(counter(case, row))
    assert "token_hash" not in issued
    with case["database"].get_session() as session:
        stored = session.get(AccountInvitation, UUID(row["id"]))
        assert stored.token_hash != issued["token"] and stored.delivery_channel == "COUNTER"
    assert expect(accept(case, row, issued["token"]))["username"] == body["username"]
    assert accept(case, row, issued["token"]).status_code == 422
    login = expect(case["client"].post("/api/v1/auth/login", json={"username": body["username"], "password": PASSWORD}))
    headers = {"Authorization": "Bearer " + login["access_token"]}
    user = expect(case["client"].get("/api/v1/auth/me", headers=headers))
    assert user["roles"] == ["technician"]
    assert expect(case["client"].get(ROOT + "/staff-provisioning/options", headers=headers))["scopes"] == []
    with case["database"].get_session() as session:
        assert session.get(Account, UUID(row["target_account_id"])).email_verified_at is None


def test_designated_head_is_checked_live_and_pending_tokens_can_be_reissued(case):
    user = case["staff_accounts"]["security"]
    response = case["client"].get(ROOT + "/staff-provisioning/heads", params={"username": user.username}, headers=case["auth"]["director"])
    head = expect(response)["items"][0]
    assert not head["can_provision_staff"]
    path = "/staff-provisioning/heads/" + head["id"]
    assert post(case, path, {"enabled": True, "reason": "Synthetic appointment"}, "security").status_code == 403
    expect(post(case, path, {"enabled": True, "reason": "Synthetic appointment"}, "director"))
    row = expect(post(case, "/control/invitations", invitation_body(case, role="security"), "security"), 201)
    issued = expect(counter(case, row, "security"))
    expect(post(case, path, {"enabled": False, "reason": "Synthetic revocation"}, "director"))
    assert accept(case, row, issued["token"]).status_code == 409
    assert post(case, "/control/invitations", invitation_body(case, role="security"), "security").status_code == 403
    reissued = expect(counter(case, {**row, "version": issued["version"]}, "director"))
    assert accept(case, row, issued["token"]).status_code == 422
    expect(accept(case, row, reissued["token"]))


def test_expiry_revocation_and_email_delivery(case, monkeypatch):
    row = expect(post(case, "/control/invitations", invitation_body(case)), 201)
    issued = expect(counter(case, row))
    with case["database"].get_session() as session:
        session.get(AccountInvitation, UUID(row["id"])).expires_at = utc_now() - timedelta(seconds=1)
        session.commit()
    assert accept(case, row, issued["token"]).status_code == 422
    queue = expect(case["client"].get(ROOT + "/staff-provisioning/invitations", headers=case["auth"]["foreignhead"]))
    assert row["id"] not in {item["id"] for item in queue["items"]}
    assert post(case, f"/control/invitations/{row['id']}/send", {"expected_version": issued["version"], "action": "SEND", "reason": "Synthetic email"}).status_code == 503
    monkeypatch.setattr("app.services.portal_mail.require_smtp", lambda settings: None)
    messages = []
    monkeypatch.setattr("app.services.portal_mail.send_message", lambda *args: messages.append(args))
    sent = expect(post(case, f"/control/invitations/{row['id']}/send", {
        "expected_version": issued["version"], "action": "SEND", "reason": "Synthetic email",
    }))
    assert sent["delivery_status"] == "SENT" and "token_hash" not in sent
    link = next(line for line in messages[-1][3].splitlines() if "#/staff-activation?" in line)
    params = parse_qs(urlsplit(link).fragment.split("?", 1)[1])
    assert params["invitation"] == [row["id"]]
    expect(accept(case, row, params["token"][0]))
    with case["database"].get_session() as session:
        account = session.get(Account, UUID(row["target_account_id"]))
        assert account.email == "employee@example.invalid" and account.email_verified_at is not None
    another = expect(post(case, "/control/invitations", invitation_body(case)), 201)
    another_code = expect(counter(case, another))
    expect(post(case, f"/staff-provisioning/invitations/{another['id']}/revoke", {
        "expected_version": another_code["version"], "reason": "Synthetic cancellation",
    }))
    assert accept(case, another, another_code["token"]).status_code == 422


@pytest.mark.parametrize("role", ["cskh", "accountant", "cleaning"])
def test_each_department_requires_explicit_designation(case, role):
    with case["database"].get_session() as session:
        session.get(AccountRole, case["grants"]["security"].id).role = role
        session.commit()
    body = invitation_body(case, role=role)
    assert post(case, "/control/invitations", body, "security").status_code == 403
    expect(post(case, "/staff-provisioning/heads/" + str(case["grants"]["security"].id), {
        "enabled": True, "reason": "Synthetic department appointment",
    }, "director"))
    row = expect(post(case, "/control/invitations", body, "security"), 201)
    issued = expect(counter(case, row, "security"))
    expect(accept(case, row, issued["token"]))
    with case["database"].get_session() as session:
        target = session.scalar(select(AccountRole).where(AccountRole.account_id == UUID(row["target_account_id"])))
        assert target.role == role and not target.can_provision_staff


def test_failed_email_and_expired_issuer_cannot_activate(case, monkeypatch):
    row = expect(post(case, "/control/invitations", invitation_body(case)), 201)
    monkeypatch.setattr("app.services.portal_mail.require_smtp", lambda settings: None)
    tokens = []

    def fail_send(settings, email, identifier, token, expiry):
        tokens.append(token)
        raise OSError("Synthetic mail failure")

    monkeypatch.setattr("app.services.portal_mail.send_invitation", fail_send)
    failed = expect(post(case, f"/control/invitations/{row['id']}/send", {
        "expected_version": row["version"], "action": "SEND", "reason": "Synthetic delivery failure",
    }))
    assert failed["delivery_status"] == "FAILED"
    assert accept(case, row, tokens[0]).status_code == 422
    issued = expect(counter(case, failed))
    with case["database"].get_session() as session:
        session.get(AccountRole, case["grants"]["head"].id).valid_to = utc_now() - timedelta(seconds=1)
        session.commit()
    assert accept(case, row, issued["token"]).status_code == 409
    assert post(case, "/control/invitations", invitation_body(case)).status_code == 404


def test_activated_invitation_onboards_existing_workforce_records(case):
    client, auth = case["client"], case["auth"]
    body = invitation_body(case)
    row = expect(post(case, "/control/invitations", body), 201)
    path = f"/staff-provisioning/invitations/{row['id']}/onboarding"
    assert client.get(ROOT + path, headers=auth["head"]).status_code == 409
    expect(accept(case, row, expect(counter(case, row))["token"]))
    queue = expect(client.get(ROOT + "/staff-provisioning/invitations", headers=auth["head"], params={"username": body["username"]}))
    assert queue["items"][0]["can_onboard"]
    for actor in ("worker", "foreignhead", "security"):
        assert client.get(ROOT + path, headers=auth[actor]).status_code == 403

    profile_body = {"team": "TECH", "position": "TECHNICIAN", "territory": "TOWER", "skills": ["Lighting"]}
    assert post(case, path, {**profile_body, "account_id": str(case["staff_accounts"]["worker"].id)}).status_code == 422
    assert post(case, path, profile_body).status_code == 422
    with case["database"].get_session() as session:
        for kind, code in zip(("TEAM", "POSITION", "TERRITORY"), ("TECH", "TECHNICIAN", "TOWER")):
            session.add(OperationsRecord(tenant_id=case["tenant"].id, site_id=case["site"].id,
                building_id=case["building"].id, account_id=case["staff_accounts"]["director"].id,
                kind="MASTER_DATA", status="APPROVED", title=kind,
                data={"catalog": kind, "valid_from": "2025-01-01", "entries": [{"code": code, "name": code, "active": True}]}))
        session.commit()

    profile = expect(post(case, path, profile_body))
    assert profile["status"] == "SUBMITTED" and expect(post(case, path, profile_body))["id"] == profile["id"]
    with case["database"].get_session() as session:
        stored = session.get(OperationsRecord, UUID(profile["id"]))
        assert stored.data["account_id"] == row["target_account_id"] and stored.building_id == case["building"].id

    starts_at = utc_now() + timedelta(days=1)
    shift_body = {"starts_at": starts_at.isoformat(), "ends_at": (starts_at + timedelta(hours=4)).isoformat(),
                  "required_skill": "Lighting", "task": "Synthetic inspection shift"}
    assert post(case, path + "/shift", shift_body).status_code == 409

    def approve(record):
        return expect(post(case, f"/operations/records/{record['id']}/actions", {
            "action": "APPROVE", "expected_version": record["version"], "reason": "Independent review",
        }, "director"))

    assert approve(profile)["status"] == "APPROVED"
    assert post(case, path + "/shift", {**shift_body, "required_skill": "Unqualified"}).status_code == 409
    shift = expect(post(case, path + "/shift", shift_body))
    assert shift["status"] == "SUBMITTED" and expect(post(case, path + "/shift", shift_body))["id"] == shift["id"]
    assert post(case, path + "/shift", {**shift_body, "task": "Overlapping roster"}).status_code == 409

    login = expect(client.post("/api/v1/auth/login", json={"username": body["username"], "password": PASSWORD}))
    employee = {"Authorization": "Bearer " + login["access_token"]}
    work_url = ROOT + "/operations/my-work"
    assert expect(client.get(work_url, headers=employee))["shifts"] == []
    assert approve(shift)["status"] == "APPROVED"
    assert [item["id"] for item in expect(client.get(work_url, headers=employee))["shifts"]] == [shift["id"]]
    assert expect(client.get(work_url, headers=auth["worker"]))["shifts"] == []
