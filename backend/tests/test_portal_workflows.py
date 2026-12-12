from billing_review_support import finish_review
"""Automatic tests on a disposable database, without browser/provider/device traffic."""
from datetime import UTC, date, datetime, timedelta
from io import BytesIO
from types import SimpleNamespace
from uuid import UUID, uuid4
from xml.etree import ElementTree
from zipfile import ZipFile
import os
import secrets
import pytest
from pydantic import SecretStr
from sqlalchemy import func, select
from app.core.exceptions import AppError
from app.models.account import AccountRole
from app.models.billing import AccountingPeriod, BillingAccount, BillingInvoice, Payment, ArLedgerEntry
from app.models.resident_portal import PortalFeeSource, PortalPaymentIntent
from app.schemas.resident_portal import RecoveryVerify
from app.services.issued_invoices import record_issued_invoice, withdraw_issued_invoice
from app.services.resident_portal import available_booking_capacity, deposit_movement
from app.services import vnpay
from test_r6_resident_service_requests_integration import resident_request_case


def test_interval_peak_and_adjacent_bookings():
    start = datetime(2026, 1, 1, tzinfo=UTC)
    assert available_booking_capacity(2, [(start, start + timedelta(hours=1), 1),
        (start + timedelta(hours=1), start + timedelta(hours=2), 1)], start, start + timedelta(hours=2)) == 1
    assert available_booking_capacity(2, [(start, start + timedelta(hours=2), 2)], start, start + timedelta(hours=1)) == 0


def test_deposit_cannot_deduct_released_or_refund_unreleased_funds():
    row = SimpleNamespace(balance_vnd=100, refundable_vnd=0, required_vnd=100, status='HELD', version=1)
    deposit_movement(row, 'RELEASE', 60)
    with pytest.raises(AppError):
        deposit_movement(row, 'DEDUCT', 41)
    with pytest.raises(AppError):
        deposit_movement(row, 'REFUND', 61)
    deposit_movement(row, 'REFUND', 60)
    assert row.balance_vnd == 40 and row.refundable_vnd == 0


def test_vnpay_signing_tamper_and_email_injection():
    params = {'vnp_TxnRef': 'synthetic', 'vnp_Amount': '12300', 'vnp_OrderInfo': 'Hoa don A B'}
    key = secrets.token_urlsafe(32)
    params['vnp_SecureHash'] = vnpay.sign(params, key)
    assert vnpay.verify(params, key)
    assert not vnpay.verify({**params, 'vnp_Amount': '12400'}, key)
    assert vnpay.canonical_parameters(params).endswith('vnp_TxnRef=synthetic')
    for email in ('a@example.invalid\r\nBcc:b@example.invalid', 'a,b@example.invalid', 'a;b@example.invalid'):
        with pytest.raises(ValueError):
            RecoveryVerify(reference='synthetic proof', current_password='synthetic', verified_email=email)
    assert RecoveryVerify(reference='synthetic proof', current_password='synthetic', verified_email='person@example.invalid').verified_email == 'person@example.invalid'


isolated = pytest.mark.skipif(os.getenv('GREENCITY_ISOLATED_SECURITY_TESTS') != '1', reason='Disposable PostgreSQL runner required')


@pytest.fixture
def portal_case(resident_request_case):
    case = resident_request_case
    with case['database'].get_session() as session:
        role = session.scalar(select(AccountRole.id).where(AccountRole.account_id == case['staff'].id, AccountRole.role == 'admin'))
        if not role:
            session.add(AccountRole(account_id=case['staff'].id, role='admin', site_id=case['site'].id, building_id=None))
            session.commit()
    return case


def post(case, path, body, actor='resident', key=None):
    return case['client'].post('/api/v1/portal' + path, json=body,
        headers={**case['auth'][actor], 'Idempotency-Key': key or 'portal-' + uuid4().hex})


def action(case, path, row, name, actor='cskh', data=None, key=None):
    return post(case, path, {'action': name, 'expected_version': row['version'], 'reason': 'Synthetic workflow decision', 'data': data or {}}, actor, key)


def resource(case, kind, capacity=1, deposit=0):
    policy = {'quota_per_unit': 1, 'offer_minutes': 10, 'credential_days': 30} if kind == 'PARKING' else {'slot_minutes': 30, 'max_duration_minutes': 120, 'cancel_before_minutes': 60, 'cancel_fee_vnd': 100, 'no_show_fee_vnd': 100} if kind == 'FACILITY' else {'recurring': True}
    response = post(case, '/resources', {'kind': kind, 'building_id': str(case['building'].id), 'name': 'Synthetic ' + kind,
        'capacity': capacity, 'fee_vnd': 1000, 'deposit_vnd': deposit, 'description': '', 'policy': policy}, 'cskh')
    assert response.status_code == 201, response.text
    return response.json()


@isolated
def test_person_contact_create_preserves_full_values_and_legacy_clients(portal_case):
    case = portal_case
    path = '/property/persons'
    body = {'full_name': 'Synthetic new profile', 'phone': '+1 202 555 0100', 'email': 'new-contact@example.invalid'}
    assert post(case, path, body).status_code == 403
    assert post(case, path, {**body, 'phone': '***0100'}, 'cskh').status_code == 422
    key = 'person-' + uuid4().hex
    created = post(case, path, body, 'cskh', key=key)
    assert created.status_code == 201
    person = created.json()
    assert person['phone'] == body['phone'] and person['email'] == body['email']
    assert person['phone_masked'] == '***0100' and person['email_masked'] == 'n***@example.invalid'
    assert post(case, path, body, 'cskh', key=key).json()['id'] == person['id']
    legacy = post(case, path, {'full_name': 'Synthetic legacy profile',
        'phone_masked': '***0101', 'email_masked': 'o***@example.invalid'}, 'cskh')
    assert legacy.status_code == 201
    assert legacy.json()['phone'] is None and legacy.json()['email'] is None
    roster = case['client'].get('/api/v1/portal' + path, headers=case['auth']['cskh']).json()['items']
    assert next(row for row in roster if row['id'] == person['id'])['email'] == body['email']
    assert case['client'].get('/api/v1/portal' + path, headers=case['auth']['resident']).status_code == 403


@isolated
def test_person_lookup_requires_identifier_caps_results_and_respects_unit_grants(resident_request_case):
    from app.core.security import hash_password
    from app.models.account import Account
    from app.models.person import Person, UnitPersonRelationship
    case = resident_request_case
    name = "Tra cứu người thuê kiểm thử"
    password = secrets.token_urlsafe(24)
    username = "synthetic_lookup_" + uuid4().hex
    with case["database"].get_session() as session:
        staff = Account(tenant_id=case["tenant"].id, username=username, full_name="Synthetic lookup staff",
                        hashed_password=hash_password(password))
        session.add(staff)
        session.flush()
        session.add(AccountRole(account_id=staff.id, role="cskh", site_id=case["site"].id,
                                building_id=case["building"].id))
        for index in range(8):
            outside = index == 7
            person = Person(tenant_id=case["tenant"].id, full_name=name.upper() if index % 2 else name,
                            phone_masked="+84 912 340 123" if index == 0 else "***0123",
                            email_masked="tenant@example.invalid" if index == 0 else "t***@example.invalid", phone="+84 912 340 123",
                            email="tenant@example.invalid")
            session.add(person)
            session.flush()
            if index == 0:
                legacy_contact_id = str(person.id)
            session.add(UnitPersonRelationship(
                tenant_id=case["tenant"].id, person_id=person.id,
                site_id=case["other_site" if outside else "site"].id,
                building_id=case["other_building" if outside else "building"].id,
                unit_id=case["other_unit" if outside else "unit"].id,
                relationship_type="family_member", valid_from=date(2025, 1, 1)))
        outside_id = str(person.id)
        session.commit()
    login = case["client"].post("/api/v1/auth/login", json={"username": username, "password": password})
    assert login.status_code == 200
    headers = {"Authorization": "Bearer " + login.json()["access_token"]}
    case = {**case, "auth": {**case["auth"], "lookup_staff": headers}}
    roster = case["client"].get("/api/v1/portal/property/persons", headers=headers)
    assert roster.status_code == 200
    people = {item["id"]: item for item in roster.json()["items"]}
    assert outside_id not in people
    legacy = people[legacy_contact_id]
    assert "phone" not in legacy and "email" not in legacy
    assert legacy["phone_masked"] == "***0123" and legacy["email_masked"] == "t***@example.invalid"
    path = "/property/persons/search"
    assert post(case, path, {"method": "name", "value": name}, "lookup_staff").status_code == 422
    assert post(case, path, {"method": "phone", "value": "0912340123"}).status_code == 403
    result = post(case, path, {"method": "phone", "value": "0912-340-123"}, "lookup_staff")
    assert result.status_code == 200, result.text
    assert "no-store" in result.headers["cache-control"]
    matches = result.json()
    assert len(matches["items"]) == 5 and matches["has_more"]
    for row in matches["items"]:
        assert row["id"] != outside_id
        assert "phone" not in row and "email" not in row
        assert row["phone_masked"] == "***0123"
        assert [unit["id"] for unit in row["units"]] == [str(case["unit"].id)]
    selected_id = matches["items"][1]["id"]
    assert [row["id"] for row in post(case, path, {"method": "code", "value": selected_id}, "lookup_staff").json()["items"]] == [selected_id]
    assert post(case, path, {"method": "code", "value": outside_id}, "lookup_staff").json() == {"items": [], "has_more": False}
    email = post(case, path, {"method": "email", "value": "RESIDENT@EXAMPLE.INVALID"}, "lookup_staff").json()["items"]
    assert [row["id"] for row in email] == [str(case["residents"]["resident"][1].id)]
    assert email[0]["email_masked"] == "r***@example.invalid"
    params = {"method": "name", "value": name.upper(), "unit_id": str(case["unit"].id)}
    assert post(case, path, params, "lookup_staff").json()["has_more"]
    history = case["client"].get(f'/api/v1/portal/property/units/{case["unit"].id}/history',
                                 params={"person_id": selected_id}, headers=headers).json()
    assert {row["person_id"] for row in history["relationships"]} == {selected_id}
    assert "invoices" not in history


@isolated
def test_location_lookup_returns_only_matching_units_and_spaces(resident_request_case):
    from app.models.property import PropertyNode
    case = resident_request_case
    with case["database"].get_session() as session:
        for key, status in (("", "ACTIVE"), ("", "INACTIVE"), ("other_", "ACTIVE")):
            session.add(PropertyNode(
                tenant_id=case["tenant"].id, site_id=case[key + "site"].id,
                building_id=case[key + "building"].id, account_id=case["staff"].id,
                code="SPACE-" + key + status, name="TẦNG TRA CỨU", kind="FLOOR",
                status=status, data={"floor_number": 1},
            ))
        session.commit()
    client = case["client"]
    headers = case["auth"]["cskh"]
    code = case["unit"].unit_number.lower()
    unit_path = "/api/v1/units/search"
    response = client.get(unit_path, params={"code": code, "building_code": "b1"}, headers=headers)
    assert response.status_code == 200, response.text
    data = response.json()
    assert [item["id"] for item in data["items"]] == [str(case["unit"].id)]
    assert "residents" not in data["items"][0]
    assert client.get(unit_path, params={"code": case["other_unit"].unit_number}, headers=headers).json()["items"] == []
    directory = client.get(unit_path, headers=headers)
    assert directory.status_code == 200, directory.text
    assert [item["id"] for item in directory.json()["items"]] == [str(case["unit"].id)]
    assert client.get(unit_path, params={"page_size": 0}, headers=headers).status_code == 422

    nodes_path = "/api/v1/portal/property/nodes/search"
    response = client.get(nodes_path, params={
        "value": "tầng tra cứu", "building_id": str(case["building"].id), "kind": "FLOOR", "active_only": True,
    }, headers=headers)
    assert response.status_code == 200, response.text
    assert [(row["code"], row["can_manage"]) for row in response.json()["items"]] == [("SPACE-ACTIVE", True)]
    matches = client.get(nodes_path, params={"value": "tầng tra cứu"}, headers=headers).json()["items"]
    assert {row["code"] for row in matches} == {"SPACE-ACTIVE", "SPACE-INACTIVE"}
    buildings = client.get("/api/v1/portal/property/buildings", params={"include_units": False}, headers=headers).json()
    assert len(buildings["items"]) == 1 and buildings["units"] == []


@isolated
def test_person_history_keeps_invoices_with_the_recorded_payer(portal_case):
    from app.models.billing import BillingRun, FeePolicy, FeePolicyVersion
    from app.models.resident_portal import LiabilityEpisode, PortalDossier, PortalDossierEvent
    case = portal_case
    scope = {field + "_id": case[field].id for field in ("tenant", "site", "building")}
    former = str(case["residents"]["resident"][1].id)
    current = str(case["residents"]["housemate"][1].id)
    with case["database"].get_session() as session:
        account_id = case["residents"]["resident"][0].id
        personal_scope = {**scope, "unit_id": case["unit"].id, "account_id": account_id}
        dossiers = {}
        for person_id in (former, current):
            dossier = PortalDossier(**personal_scope, person_id=UUID(person_id), kind="LIABILITY_CHANGE",
                                    title="Synthetic liability dossier", data={}, valid_from=date(2026, 1, 1))
            session.add(dossier)
            session.flush()
            dossiers[person_id] = str(dossier.id)
            session.add(LiabilityEpisode(**personal_scope, person_id=UUID(person_id), dossier_id=dossier.id,
                                         valid_from=date(2026, 1, 1)))
            session.add(PortalDossierEvent(dossier_id=dossier.id, actor_id=account_id, action="SUBMIT",
                                           message="Synthetic recorded event", snapshot={}))
        account = BillingAccount(**scope, unit_id=case["unit"].id, account_number="TEST-LOOKUP",
                                 opened_on=date(2026, 1, 1))
        policy = FeePolicy(**scope, code="TEST-LOOKUP", name="Synthetic fees")
        session.add_all([account, policy])
        session.flush()
        version = FeePolicyVersion(**scope, fee_policy_id=policy.id, version_number=1,
                                   effective_from=date(2026, 1, 1), unit_rate_vnd=100)
        session.add(version)
        session.flush()
        for month, payers in enumerate(([former], [current], [former, current], []), start=1):
            period = AccountingPeriod(**scope, period_key=f"2026-{month:02}", period_start=date(2026, month, 1),
                                      period_end=date(2026, month, 28))
            session.add(period)
            session.flush()
            run = BillingRun(**scope, accounting_period_id=period.id, fee_policy_version_id=version.id,
                             run_key=f"synthetic-{month}", status="POSTED")
            session.add(run)
            session.flush()
            session.add(BillingInvoice(**scope, billing_account_id=account.id, accounting_period_id=period.id,
                billing_run_id=run.id, invoice_number=f"TEST-INVOICE-{month}", status="ISSUED", issued_on=period.period_end,
                total_vnd=100, outstanding_vnd=100,
                responsibility_snapshot={"episodes": [{"person_id": person_id} for person_id in payers]}))
        session.commit()
    path = f'/api/v1/portal/property/units/{case["unit"].id}/history'
    response = case["client"].get(path, params={"person_id": former}, headers=case["auth"]["cskh"])
    assert response.status_code == 200, response.text
    invoices = {row["invoice_number"]: row for row in response.json()["invoices"]}
    assert set(invoices) == {"TEST-INVOICE-1", "TEST-INVOICE-3"}
    assert invoices["TEST-INVOICE-1"]["outstanding_vnd"] == 100
    assert invoices["TEST-INVOICE-3"]["shared_responsibility"]
    assert invoices["TEST-INVOICE-3"]["outstanding_vnd"] is None
    assert case["client"].get(path, params={"person_id": former}, headers=case["auth"]["resident"]).status_code == 403
    personal = case["client"].get(path, headers=case["auth"]["resident"])
    assert personal.status_code == 200
    history = personal.json()
    assert {row["person_id"] for row in history["relationships"]} == {former}
    assert {row["person_id"] for row in history["liabilities"]} == {former}
    assert {row["id"] for row in history["dossiers"]} == {dossiers[former]}
    assert {row["dossier_id"] for row in history["events"]} == {dossiers[former]}
    assert "invoices" not in history


@isolated
@pytest.mark.parametrize('kind, data', [
    ('PROFILE_CHANGE', {'email': 'updated-contact@example.invalid'}),
    ('MOVE_IN', {'full_name': 'Synthetic new occupant'}),
    ('MOVE_OUT', {}),
])
def test_staff_member_cannot_approve_their_own_dossier(resident_request_case, kind, data):
    case = resident_request_case
    occupant = case['residents']['resident'][1]
    created = post(case, '/dossiers', {
        'unit_id': str(case['unit'].id), 'person_id': str(occupant.id), 'kind': kind,
        'title': 'Synthetic dossier', 'data': data, 'valid_from': str(date.today()),
    }, 'cskh')
    assert created.status_code == 201, created.text
    row = created.json()
    denied = action(case, f"/dossiers/{row['id']}/actions", row, 'APPROVE', 'cskh')
    assert denied.status_code == 409
    assert denied.json()['error']['code'] == 'ERR-MAKER-CHECKER'
    fetched = case['client'].get(f"/api/v1/portal/dossiers/{row['id']}", headers=case['auth']['cskh'])
    assert fetched.json()['status'] == 'SUBMITTED'


@isolated
def test_staff_member_who_supplemented_dossier_cannot_approve(resident_request_case):
    from app.models.resident_portal import PortalDossierEvent

    case = resident_request_case
    created = post(case, '/dossiers', {
        'unit_id': str(case['unit'].id), 'kind': 'PROFILE_CHANGE', 'title': 'Synthetic dossier',
        'data': {'full_name': 'Synthetic updated name'}, 'valid_from': str(date.today()),
    })
    assert created.status_code == 201, created.text
    row = created.json()
    with case['database'].get_session() as session:
        session.add(PortalDossierEvent(dossier_id=UUID(row['id']), actor_id=case['staff'].id,
                    action='SUPPLEMENT', message='Synthetic supplement', snapshot={'status': 'SUBMITTED'}))
        session.commit()
    denied = action(case, f"/dossiers/{row['id']}/actions", row, 'APPROVE', 'cskh')
    assert denied.status_code == 409
    assert denied.json()['error']['code'] == 'ERR-MAKER-CHECKER'


@isolated
def test_dossier_scope_replay_approval_and_proof_download(portal_case):
    from app.models.account import Account
    from app.models.resident_portal import PortalDossierEvent
    case = portal_case
    account_id = case['residents']['resident'][0].id
    verified_email = 'verified-account@example.invalid'
    verified_at = datetime.now(UTC)
    with case['database'].get_session() as session:
        account = session.get(Account, account_id)
        account.email = verified_email
        account.email_verified_at = verified_at
        session.commit()
    contacts = {'phone': '+1 202 555 0102', 'email': 'approved-contact@example.invalid'}
    body = {'unit_id': str(case['unit'].id), 'kind': 'PROFILE_CHANGE', 'title': 'Update synthetic profile', 'data': {'full_name': 'Synthetic updated resident', **contacts}, 'valid_from': str(date.today())}
    denied = post(case, '/dossiers', {**body, 'unit_id': str(case['other_unit'].id)})
    assert denied.status_code == 404
    key = 'dossier-' + uuid4().hex
    created = post(case, '/dossiers', body, key=key)
    assert created.status_code == 201, created.text
    row = created.json()
    replay = post(case, '/dossiers', body, key=key)
    assert replay.json()['id'] == row['id']
    assert action(case, f"/dossiers/{row['id']}/actions", row, 'APPROVE', actor='resident').status_code == 403
    approved = action(case, f"/dossiers/{row['id']}/actions", row, 'APPROVE')
    assert approved.status_code == 200, approved.text
    with case['database'].get_session() as session:
        account = session.get(Account, account_id)
        assert account.email == verified_email
        assert account.email_verified_at == verified_at
    profile = case['client'].get('/api/v1/portal/profile', headers=case['auth']['resident']).json()['person']
    assert {field: profile[field] for field in body['data']} == body['data']
    housemate = case['client'].get('/api/v1/portal/profile', headers=case['auth']['housemate']).json()['person']
    assert housemate['id'] != profile['id'] and housemate['email'] != contacts['email']
    unit = case['client'].get(f"/api/v1/units/{case['unit'].id}/360", headers=case['auth']['cskh']).json()
    projected = next(row for row in unit['residents'] if row['person_id'] == profile['id'])
    assert not contacts.keys() & projected.keys()
    assert projected['phone_masked'] == '***0102' and projected['email_masked'] == 'a***@example.invalid'
    with case['database'].get_session() as session:
        event = session.scalar(select(PortalDossierEvent).where(
            PortalDossierEvent.dossier_id == row['id'], PortalDossierEvent.action == 'PROFILE_APPLIED'))
        assert event is not None
        assert not any(contacts.keys() & event.snapshot[key].keys() for key in ('before', 'after'))
    stale = action(case, f"/dossiers/{row['id']}/actions", row, 'REJECT')
    assert stale.status_code == 409
    uploaded = case['client'].post('/api/v1/portal/documents', params={'unit_id': str(case['unit'].id), 'title': 'Synthetic proof'}, content=b'%PDF-1.4\nsynthetic\n%%EOF',
        headers={**case['auth']['resident'], 'Idempotency-Key': 'proof-' + uuid4().hex, 'Content-Type': 'application/pdf', 'X-File-Name': 'proof.pdf'})
    assert uploaded.status_code == 201, uploaded.text
    identifier = uploaded.json()['id']
    link = case['client'].get(f'/api/v1/portal/documents/{identifier}/signed-link', params={'unit_id': str(case['unit'].id)}, headers=case['auth']['resident'])
    assert link.status_code == 200, link.text
    foreign = case['client'].get(f'/api/v1/portal/documents/{identifier}/download', params={'token': link.json()['token'], 'unit_id': str(case['other_unit'].id)}, headers=case['auth']['resident'])
    assert foreign.status_code == 404


@isolated
def test_vehicle_quota_and_booking_capacity_deposit(portal_case):
    case = portal_case; park = resource(case, 'PARKING')
    row = post(case, '/vehicles', {'unit_id': str(case['unit'].id), 'resource_id': park['id'], 'plate': 'SYN-' + uuid4().hex[:8], 'vehicle_type': 'CAR'}).json()
    approved = action(case, f"/vehicles/{row['id']}/actions", row, 'APPROVE')
    assert approved.status_code == 200, approved.text
    assert approved.json()['status'] == 'ACTIVE'
    second = post(case, '/vehicles', {'unit_id': str(case['unit'].id), 'resource_id': park['id'], 'plate': 'SYN-' + uuid4().hex[:8], 'vehicle_type': 'CAR'}).json()
    assert action(case, f"/vehicles/{second['id']}/actions", second, 'APPROVE').json()['status'] == 'WAITING'
    card = action(case, f"/vehicles/{row['id']}/credential", approved.json(), 'ISSUE')
    assert card.status_code == 201, card.text
    assert action(case, f"/credentials/{card.json()['id']}/actions", card.json(), 'LOST', 'resident').json()['status'] == 'LOST'
    facility = resource(case, 'FACILITY', deposit=500)
    start = datetime.now(UTC) + timedelta(days=1)
    body = {'unit_id': str(case['unit'].id), 'resource_id': facility['id'], 'starts_at': start.isoformat(), 'ends_at': (start + timedelta(hours=1)).isoformat(), 'quantity': 1}
    booking = post(case, '/bookings', body)
    assert booking.status_code == 201, booking.text
    assert booking.json()['status'] == 'AWAITING_DEPOSIT'
    assert post(case, '/bookings', body).json()['status'] == 'WAITING'
    assert action(case, f"/bookings/{booking.json()['id']}/actions", booking.json(), 'CONFIRM', 'resident').status_code == 409
    with case['database'].get_session() as session:
        assert session.scalar(select(PortalFeeSource.id).where(PortalFeeSource.source_kind == 'BOOKING', PortalFeeSource.source_id == booking.json()['id'])) is None


@isolated
@pytest.mark.parametrize('refund_status', ['00', '09'])
def test_supplemental_fee_signed_ipn_credit_and_refund(portal_case, monkeypatch, refund_status):
    from decimal import Decimal
    from app.models.unit import Unit
    from app.models.person import UnitPersonRelationship
    case = dict(portal_case)
    with case['database'].get_session() as session:
        unit = Unit(building_id=case['building'].id, unit_number='ZZ-FIN-' + uuid4().hex[:8], floor=1, area_m2=50, status='occupied')
        session.add(unit); session.flush()
        session.add(UnitPersonRelationship(tenant_id=case['tenant'].id, site_id=case['site'].id,
            building_id=case['building'].id, unit_id=unit.id, person_id=case['residents']['resident'][1].id,
            relationship_type='owner', ownership_ratio=Decimal('1'), valid_from=date(2025, 1, 1)))
        session.commit()
    case['unit'] = unit
    service = resource(case, 'SERVICE')
    registration = post(case, '/enrollments', {'unit_id': str(case['unit'].id), 'resource_id': service['id']})
    assert registration.status_code == 201, registration.text
    approved = action(case, f"/enrollments/{registration.json()['id']}/actions", registration.json(), 'APPROVE')
    assert approved.status_code == 200, approved.text
    with case['database'].get_session() as session:
        account = BillingAccount(tenant_id=case['tenant'].id, site_id=case['site'].id, building_id=case['building'].id, unit_id=case['unit'].id, account_number='SYN-' + uuid4().hex, opened_on=date.today())
        today = date.today()
        period = session.scalar(select(AccountingPeriod).where(AccountingPeriod.tenant_id == case['tenant'].id,
            AccountingPeriod.building_id == case['building'].id, AccountingPeriod.period_start == today,
            AccountingPeriod.period_end == today, AccountingPeriod.status == 'OPEN'))
        if period is None:
            period = AccountingPeriod(tenant_id=case['tenant'].id, site_id=case['site'].id, building_id=case['building'].id,
                period_key='SYN-' + uuid4().hex[:8], period_start=today, period_end=today, status='OPEN')
        session.add_all((account, period)); session.commit()
        source = session.scalar(select(PortalFeeSource).where(PortalFeeSource.source_kind == 'SERVICE', PortalFeeSource.source_id == registration.json()['id']))
        source_id, source_version, period_id = str(source.id), source.version, str(period.id)
    posted = post(case, f'/fee-sources/{source_id}/post', {'period_id': period_id, 'expected_version': source_version}, 'cskh')
    assert posted.status_code == 200, posted.text
    finish_review(case, posted.json(), maker='cskh')
    invoice = case['client'].get('/api/v1/portal/invoices', params={'unit_id': str(case['unit'].id)}, headers=case['auth']['resident']).json()['items'][0]
    invoice_params = {'unit_id': str(case['unit'].id)}
    invoice_download = f"/api/v1/portal/invoices/{invoice['id']}/download"
    assert not invoice['download_available']
    assert invoice['document_details'] == {
        'issuer': case['tenant'].name, 'site': case['site'].name, 'building': case['building'].name,
        'unit_number': case['unit'].unit_number, 'period_start': today.isoformat(),
        'period_end': today.isoformat(), 'paid_vnd': 0,
    }
    assert invoice['items'][0]['amount_vnd'] == invoice['total_vnd']
    assert case['client'].get(invoice_download, params=invoice_params, headers=case['auth']['resident']).status_code == 409
    assert not invoice['electronic_invoice_available']
    assert case['client'].get(invoice_download, params={**invoice_params, 'file_format': 'pdf'},
                              headers=case['auth']['resident']).status_code == 404
    xml_file = f"""<HDon><DLHDon><TTChung><KHMSHDon>1</KHMSHDon><KHHDon>C26TST</KHHDon>
        <SHDon>{uuid4().int % (10 ** 16)}</SHDon><NLap>{today}</NLap><DVTTe>VND</DVTTe></TTChung>
        <NDHDon><NBan><MST>0000000000</MST></NBan>
        <TToan><TgTTTBSo>{invoice['total_vnd']}</TgTTTBSo></TToan></NDHDon></DLHDon></HDon>""".encode()
    pdf_file = b"%PDF-1.4\n% Synthetically supplied file bytes\n%%EOF\n"
    record = dict(billing_number=invoice['invoice_number'], recipient_person_id=case['residents']['resident'][1].id,
                  source='Synthetic provider', seller_tax_id='0000000000', xml_file=xml_file, pdf_file=pdf_file)
    invoice_id = UUID(invoice['id'])
    with case['database'].get_session() as session:
        with pytest.raises(ValueError, match='Mã số thuế'):
            record_issued_invoice(session, invoice_id, **{**record, 'seller_tax_id': '9999999999'})
        record_issued_invoice(session, invoice_id, **record)
        session.flush()
        record_issued_invoice(session, invoice_id, **record)
        session.commit()
    for file_format, content, media_type in [('pdf', pdf_file, 'application/pdf'), ('xml', xml_file, 'application/xml')]:
        file_params = {**invoice_params, 'file_format': file_format}
        downloaded = case['client'].get(invoice_download, params=file_params, headers=case['auth']['resident'])
        assert downloaded.status_code == 200
        assert downloaded.content == content
        assert downloaded.headers['content-type'] == media_type
        assert downloaded.headers['content-disposition'].endswith('.' + file_format)
        assert downloaded.headers['cache-control'] == 'private, no-store'
        assert case['client'].get(invoice_download, params=file_params, headers=case['auth']['housemate']).status_code == 404
        wrong_unit_params = {**file_params, 'unit_id': str(case['foreign_unit'].id)}
        assert case['client'].get(invoice_download, params=wrong_unit_params, headers=case['auth']['resident']).status_code == 404
    settings = case['settings']; settings.vnpay_enabled = True; settings.vnpay_tmn_code = 'SYNTHETC'
    settings.vnpay_hash_secret = SecretStr(secrets.token_urlsafe(32)); settings.vnpay_tenant_id = case['tenant'].id
    settings.vnpay_service_account_id = case['staff'].id; settings.vnpay_return_url = 'http://localhost/api/v1/portal/payments/vnpay/return'
    intent = post(case, '/payment-intents', {'unit_id': str(case['unit'].id), 'invoice_id': invoice['id']})
    assert intent.status_code == 201, intent.text
    assert case['client'].get(invoice_download, params=invoice_params, headers=case['auth']['resident']).status_code == 409
    params = {'vnp_TmnCode': settings.vnpay_tmn_code, 'vnp_TxnRef': intent.json()['reference'], 'vnp_Amount': '100000',
        'vnp_ResponseCode': '00', 'vnp_TransactionStatus': '00', 'vnp_TransactionNo': str(int(uuid4().hex[:10], 16)), 'vnp_PayDate': datetime.now(vnpay.VN_TIMEZONE).strftime('%Y%m%d%H%M%S')}
    url = '/api/v1/portal/payments/vnpay/ipn'
    assert case['client'].get(url, params=params).json()['RspCode'] == '97'
    params['vnp_SecureHash'] = vnpay.sign(params, settings.vnpay_hash_secret.get_secret_value())
    first = case['client'].get(url, params=params)
    assert first.json()['RspCode'] == '00', first.text
    assert case['client'].get(url, params=params).json()['RspCode'] == '02'
    with case['database'].get_session() as session:
        assert session.scalar(select(func.count(Payment.id)).where(Payment.source_reference == 'VNPAY:' + params['vnp_TransactionNo'])) == 1
        assert session.get(BillingInvoice, invoice['id']).outstanding_vnd == 0
    resident_headers = case['auth']['resident']
    listing = case['client'].get('/api/v1/portal/invoices', params=invoice_params, headers=resident_headers)
    confirmed = next(row for row in listing.json()['items'] if row['id'] == invoice['id'])
    assert confirmed['download_available']
    assert confirmed['electronic_invoice_available']
    assert confirmed['document_details']['paid_vnd'] == invoice['total_vnd']
    assert confirmed['outstanding_vnd'] == 0
    assert listing.headers['cache-control'] == 'private, no-store'
    billing_listing = case['client'].get('/api/v1/resident/billing/invoices',
        params={**invoice_params, 'as_of': (datetime.now(UTC) + timedelta(days=1)).isoformat()}, headers=resident_headers)
    resident_invoice = next(row for row in billing_listing.json()['items'] if row['id'] == invoice['id'])
    assert resident_invoice['download_available']
    assert resident_invoice['electronic_invoice_available']
    assert case['client'].get(invoice_download, params={'unit_id': str(case['foreign_unit'].id)}, headers=resident_headers).status_code == 404
    assert case['client'].get(invoice_download, params=invoice_params, headers=case['auth']['revoked']).status_code == 404
    result = case['client'].get(invoice_download, params=invoice_params, headers=resident_headers)
    assert result.status_code == 200, result.text if result.status_code != 200 else ''
    assert result.headers['content-disposition'].endswith('.docx')
    assert result.headers['cache-control'] == 'private, no-store'
    with ZipFile(BytesIO(result.content)) as document:
        contents = ''.join(ElementTree.fromstring(document.read('word/document.xml')).itertext())
    assert invoice['invoice_number'] in contents
    assert 'BẢNG ĐỐI CHIẾU THANH TOÁN' in contents
    assert case['unit'].unit_number in contents
    assert 'Tiền đã thanh toán và phân bổ  1.000 đồng' in contents
    assert 'Trạng thái  Đã tất toán' in contents
    with case['database'].get_session() as session:
        withdraw_issued_invoice(session, invoice_id, billing_number=invoice['invoice_number'])
        session.commit()
    assert case['client'].get(invoice_download, params={**invoice_params, 'file_format': 'xml'},
                              headers=resident_headers).status_code == 404
    from app.models.account import Account
    from app.core.security import hash_password
    from auth_test_support import mint_session_token
    with case['database'].get_session() as session:
        checker = Account(tenant_id=case['tenant'].id, username='synthetic_checker_' + uuid4().hex,
            full_name='Synthetic checker', hashed_password=hash_password(secrets.token_urlsafe(24)))
        acct_checker = Account(tenant_id=case['tenant'].id, username='synthetic_acct_' + uuid4().hex,
            full_name='Synthetic accountant', hashed_password=hash_password(secrets.token_urlsafe(24)))
        session.add_all([checker, acct_checker]); session.flush()
        session.add(AccountRole(account_id=checker.id, role='director', site_id=case['site'].id, building_id=None))
        session.add(AccountRole(account_id=acct_checker.id, role='accountant', site_id=case['site'].id, building_id=None))
        session.commit()
    checker_header = {'Authorization': 'Bearer ' + mint_session_token(case['database'], checker.id, settings.auth_secret(), claims={'active_site_id': str(case['site'].id)})}
    acct_checker_header = {'Authorization': 'Bearer ' + mint_session_token(case['database'], acct_checker.id, settings.auth_secret(), claims={'active_site_id': str(case['site'].id)})}
    case['auth']['checker'] = checker_header
    case['auth']['acct_checker'] = acct_checker_header
    credit = post(case, '/adjustments', {'unit_id': str(case['unit'].id), 'kind': 'CREDIT', 'invoice_id': invoice['id'], 'amount_vnd': 1000, 'reason': 'Synthetic approved cancellation'}, 'cskh')
    assert credit.status_code == 201, credit.text
    assert action(case, f"/adjustments/{credit.json()['id']}/actions", credit.json(), 'APPROVE', data={'period_id': period_id}).status_code == 403
    no_delegation = action(case, f"/adjustments/{credit.json()['id']}/actions", credit.json(), 'APPROVE', 'acct_checker', {'period_id': period_id})
    assert no_delegation.status_code == 403 and no_delegation.json()['error']['code'] == 'ERR-APPROVAL-POLICY'
    credited = action(case, f"/adjustments/{credit.json()['id']}/actions", credit.json(), 'APPROVE', 'checker', {'period_id': period_id})
    assert credited.status_code == 200, credited.text
    refund = post(case, '/adjustments', {'unit_id': str(case['unit'].id), 'kind': 'REFUND', 'invoice_id': invoice['id'],
        'payment_intent_id': intent.json()['id'], 'amount_vnd': 1000, 'reason': 'Synthetic refund decision'}, 'cskh')
    assert refund.status_code == 201, refund.text
    refund = action(case, f"/adjustments/{refund.json()['id']}/actions", refund.json(), 'APPROVE', 'checker', {'period_id': period_id})
    assert refund.status_code == 200, refund.text
    calls = []
    def provider(config, payload):
        calls.append(payload)
        response = {'vnp_ResponseId': uuid4().hex, 'vnp_Command': payload['vnp_Command'], 'vnp_ResponseCode': '00',
            'vnp_Message': 'Synthetic fixture', 'vnp_TmnCode': settings.vnpay_tmn_code, 'vnp_TxnRef': intent.json()['reference'],
            'vnp_Amount': '100000', 'vnp_BankCode': 'SYN', 'vnp_PayDate': params['vnp_PayDate'], 'vnp_TransactionNo': '912345678',
            'vnp_TransactionType': '02', 'vnp_TransactionStatus': '05' if payload['vnp_Command'] == 'refund' else refund_status, 'vnp_OrderInfo': 'Synthetic fixture'}
        fields = ['vnp_ResponseId', 'vnp_Command', 'vnp_ResponseCode', 'vnp_Message', 'vnp_TmnCode', 'vnp_TxnRef', 'vnp_Amount',
            'vnp_BankCode', 'vnp_PayDate', 'vnp_TransactionNo', 'vnp_TransactionType', 'vnp_TransactionStatus', 'vnp_OrderInfo']
        if payload['vnp_Command'] == 'querydr':
            fields += ['vnp_PromotionCode', 'vnp_PromotionAmount']
        response['vnp_SecureHash'] = vnpay.pipe_sign(response, fields, settings.vnpay_hash_secret.get_secret_value())
        return response
    monkeypatch.setattr(vnpay, 'call_transaction', provider)
    pending = action(case, f"/adjustments/{refund.json()['id']}/provider", refund.json(), 'SEND')
    assert pending.status_code == 200, pending.text
    assert pending.json()['status'] == 'RECONCILIATION'
    duplicate = action(case, f"/adjustments/{refund.json()['id']}/provider", refund.json(), 'SEND')
    assert duplicate.status_code == 200 and len(calls) == 1
    assert action(case, f"/adjustments/{refund.json()['id']}/actions", pending.json(), 'RELEASE_REFUND', 'checker', {'period_id': period_id}).status_code == 409
    completed = action(case, f"/adjustments/{refund.json()['id']}/provider", pending.json(), 'CHECK')
    assert completed.status_code == 200, completed.text
    assert len(calls) == 2
    if refund_status == '00':
        assert completed.json()['status'] == 'COMPLETED'
    else:
        assert completed.json()['status'] == 'RECONCILIATION'
        assert action(case, f"/adjustments/{refund.json()['id']}/actions", completed.json(), 'RELEASE_REFUND', 'cskh', {'period_id': period_id}).status_code == 403
        released = action(case, f"/adjustments/{refund.json()['id']}/actions", completed.json(), 'RELEASE_REFUND', 'checker', {'period_id': period_id})
        assert released.status_code == 200, released.text
        assert released.json()['status'] == 'REJECTED'
        assert action(case, f"/adjustments/{refund.json()['id']}/actions", released.json(), 'RELEASE_REFUND', 'checker', {'period_id': period_id}).status_code == 409
        with case['database'].get_session() as session:
            assert session.scalar(select(func.sum(ArLedgerEntry.debit_vnd - ArLedgerEntry.credit_vnd)).where(ArLedgerEntry.billing_account_id == account.id)) == -1000


@isolated
def test_recovery_smtp_without_provider_connection(portal_case, monkeypatch):
    from app.models.account import Account

    case = portal_case; captured = {}
    target = case['residents']['housemate'][0]
    verified_email = 'resident@example.invalid'
    with case['database'].get_session() as session:
        account = session.get(Account, target.id)
        account.email = verified_email
        account.email_verified_at = datetime.now(UTC)
        session.commit()
    def deliver(settings, email, request_id, token, expires_at):
        assert email == verified_email
        captured.update(request_id=str(request_id), token=token)
    monkeypatch.setattr('app.api.portal_accounts.send_recovery', deliver)
    settings = case['settings']; settings.smtp_enabled = True; settings.smtp_host = 'smtp.example.invalid'; settings.smtp_from_email = 'greencity@example.invalid'
    response = case['client'].post('/api/v1/auth/recovery/request', json={'username': target.username})
    assert response.status_code == 200, response.text
    requests = case['client'].get('/api/v1/portal/recovery-requests', headers=case['auth']['cskh']).json()['items']
    selected = next(r for r in requests if r['username'] == target.username)
    verified = case['client'].post(f"/api/v1/portal/recovery-requests/{selected['id']}/verify", headers=case['auth']['cskh'],
        json={'reference': 'Synthetic identity evidence', 'current_password': 'invalid', 'verified_email': 'resident@example.invalid'})
    assert verified.status_code == 403
    # Reauthentication logic is exercised above; replace only password verification for synthetic setup.
    monkeypatch.setattr('app.api.portal_accounts.verify_password', lambda *args: True)
    verified = case['client'].post(f"/api/v1/portal/recovery-requests/{selected['id']}/verify", headers=case['auth']['cskh'],
        json={'reference': 'Synthetic identity evidence', 'current_password': 'synthetic'})
    assert verified.status_code == 200, verified.text
    assert 'token' not in verified.json() and captured['request_id'] == selected['id']
    monkeypatch.setattr('app.api.portal_accounts.verify_password', lambda *args: False)
    body = {**captured, 'new_password': secrets.token_urlsafe(24)}
    completed = case['client'].post('/api/v1/auth/recovery/complete', json=body)
    assert completed.status_code == 200, completed.text
    assert case['client'].post('/api/v1/auth/recovery/complete', json=body).status_code == 400


def proof(case, dossier_id):
    response = case['client'].post('/api/v1/portal/documents', params={'unit_id': str(case['unit'].id), 'dossier_id': dossier_id, 'title': 'Synthetic evidence'},
        content=b'%PDF-1.4\nsynthetic\n%%EOF', headers={**case['auth']['resident'], 'Idempotency-Key': 'proof-' + uuid4().hex, 'Content-Type': 'application/pdf', 'X-File-Name': 'synthetic.pdf'})
    assert response.status_code == 201, response.text


@isolated
def test_delegation_reauthorizes_each_permission_and_revocation(portal_case):
    from app.models.account import Account
    from app.models.person import Person
    from app.core.security import hash_password
    from auth_test_support import mint_session_token
    case = portal_case
    with case['database'].get_session() as session:
        person = Person(tenant_id=case['tenant'].id, full_name='Synthetic delegate', phone_masked='***', email_masked='***')
        session.add(person); session.flush()
        account = Account(tenant_id=case['tenant'].id, person_id=person.id, username='synthetic_delegate_' + uuid4().hex,
            full_name='Synthetic delegate', hashed_password=hash_password(secrets.token_urlsafe(24)))
        session.add(account); session.commit()
    created = post(case, '/dossiers', {'unit_id': str(case['unit'].id), 'kind': 'DELEGATION', 'title': 'Synthetic limited delegation',
        'valid_from': str(date.today()), 'valid_to': str(date.today() + timedelta(days=14)),
        'data': {'delegate_username': account.username, 'permissions': ['parking', 'requests']}})
    assert created.status_code == 201, created.text
    proof(case, created.json()['id'])
    approved = action(case, f"/dossiers/{created.json()['id']}/actions", created.json(), 'APPROVE')
    assert approved.status_code == 200, approved.text
    auth = {'Authorization': 'Bearer ' + mint_session_token(case['database'], account.id, case['settings'].auth_secret(), claims={'active_site_id': str(case['site'].id)})}
    profile = case['client'].get('/api/v1/portal/profile', headers=auth)
    assert profile.status_code == 200, profile.text
    assert set(profile.json()['units'][0]['permissions']) == {'parking', 'requests'}
    assert case['client'].get('/api/v1/portal/vehicles', params={'unit_id': str(case['unit'].id)}, headers=auth).status_code == 200
    assert case['client'].get('/api/v1/portal/invoices', params={'unit_id': str(case['unit'].id)}, headers=auth).status_code == 404
    completed = action(case, f"/dossiers/{created.json()['id']}/actions", approved.json(), 'COMPLETE')
    assert completed.status_code == 200, completed.text
    assert case['client'].get('/api/v1/portal/vehicles', params={'unit_id': str(case['unit'].id)}, headers=auth).status_code == 200
    revoked = action(case, f"/dossiers/{created.json()['id']}/actions", completed.json(), 'REVOKE')
    assert revoked.status_code == 200, revoked.text
    assert case['client'].get('/api/v1/portal/vehicles', params={'unit_id': str(case['unit'].id)}, headers=auth).status_code == 404


@isolated
def test_closure_cancels_conflicts_and_worker_notifies_once(portal_case):
    from app.models.resident_portal import FacilityBooking
    from app.models.platform import DomainEvent
    case = portal_case; facility = resource(case, 'FACILITY')
    start = datetime.now(UTC) + timedelta(days=2)
    booking = post(case, '/bookings', {'unit_id': str(case['unit'].id), 'resource_id': facility['id'], 'starts_at': start.isoformat(), 'ends_at': (start + timedelta(hours=1)).isoformat()})
    assert booking.status_code == 201, booking.text
    closure = post(case, f"/resources/{facility['id']}/closures", {'expected_version': facility['version'], 'starts_at': start.isoformat(),
        'ends_at': (start + timedelta(hours=2)).isoformat(), 'reason': 'Synthetic maintenance interval'}, 'cskh')
    assert closure.status_code == 201, closure.text
    with case['database'].get_session() as session:
        assert session.get(FacilityBooking, booking.json()['id']).status == 'CANCELLED'
    conflict = post(case, '/bookings', {'unit_id': str(case['unit'].id), 'resource_id': facility['id'], 'starts_at': start.isoformat(), 'ends_at': (start + timedelta(hours=1)).isoformat()})
    assert conflict.status_code == 409
    content = post(case, '/content', {'unit_id': str(case['unit'].id), 'kind': 'GUIDE', 'title': 'Synthetic notice', 'body': 'Synthetic content', 'publish_at': (datetime.now(UTC) - timedelta(minutes=1)).isoformat()}, 'cskh')
    assert content.status_code == 201, content.text
    draft = content.json()
    assert action(case, f"/content/{draft['id']}/actions", draft, 'PUBLISH').status_code == 409
    submitted = action(case, f"/content/{draft['id']}/actions", draft, 'SUBMIT').json()
    from app.models.account import Account
    from auth_test_support import mint_session_token
    with case['database'].get_session() as session:
        checker = Account(tenant_id=case['tenant'].id, username='content_'+uuid4().hex, full_name='Synthetic checker', hashed_password='token-only-test-account')
        session.add(checker); session.flush()
        session.add(AccountRole(account_id=checker.id, role='director', site_id=case['site'].id, building_id=None)); session.commit()
    case['auth']['content_checker'] = {'Authorization': 'Bearer ' + mint_session_token(case['database'], checker.id, case['settings'].auth_secret(), claims={'active_site_id': str(case['site'].id)})}
    approved = action(case, f"/content/{draft['id']}/actions", submitted, 'APPROVE', 'content_checker')
    assert approved.status_code == 200, approved.text
    published = action(case, f"/content/{draft['id']}/actions", approved.json(), 'PUBLISH')
    assert published.status_code == 200, published.text
    tick = post(case, '/jobs/tick', {}, 'cskh')
    assert tick.status_code == 200, tick.text
    with case['database'].get_session() as session:
        count = session.scalar(select(func.count(DomainEvent.id)).where(DomainEvent.event_type == 'PortalContentPublished', DomainEvent.resource_id == content.json()['id']))
        assert count > 0
    assert post(case, '/jobs/tick', {}, 'cskh').status_code == 200
    with case['database'].get_session() as session:
        assert session.scalar(select(func.count(DomainEvent.id)).where(DomainEvent.event_type == 'PortalContentPublished', DomainEvent.resource_id == content.json()['id'])) == count


@isolated
def test_partial_transfer_preserves_total_and_owner_history(portal_case):
    from decimal import Decimal
    from app.models.person import UnitPersonRelationship
    from app.models.unit import Unit
    case = dict(portal_case)
    owner = case['residents']['resident'][1]
    target = case['residents']['housemate'][1]
    with case['database'].get_session() as session:
        unit = Unit(building_id=case['building'].id, unit_number='ZZ-' + uuid4().hex[:8],
                    floor=1, area_m2=50, status='occupied')
        session.add(unit); session.flush()
        session.add(UnitPersonRelationship(tenant_id=case['tenant'].id, site_id=case['site'].id,
            building_id=case['building'].id, unit_id=unit.id, person_id=owner.id,
            relationship_type='owner', ownership_ratio=Decimal('1'), valid_from=date(2025, 1, 1)))
        session.commit()
    case['unit'] = unit
    effective = date.today() + timedelta(days=1)
    dossier = post(case, '/dossiers', {'unit_id': str(unit.id), 'kind': 'TRANSFER', 'title': 'Synthetic partial transfer',
        'valid_from': str(effective), 'data': {'target_person_id': str(target.id), 'ownership_ratio': '0.3000'}})
    assert dossier.status_code == 201, dossier.text
    proof(case, dossier.json()['id'])
    approved = action(case, f"/dossiers/{dossier.json()['id']}/actions", dossier.json(), 'APPROVE')
    assert approved.status_code == 200, approved.text
    with case['database'].get_session() as session:
        episodes = session.scalars(select(UnitPersonRelationship).where(
            UnitPersonRelationship.unit_id == unit.id, UnitPersonRelationship.relationship_type == 'owner')).all()
        active = [r for r in episodes if r.valid_from <= effective and (r.valid_to is None or r.valid_to > effective)]
        assert sum(r.ownership_ratio for r in active) == Decimal('1')
        assert {r.person_id: r.ownership_ratio for r in active} == {owner.id: Decimal('0.7'), target.id: Decimal('0.3')}
        assert any(r.person_id == owner.id and r.ownership_ratio == Decimal('1') and r.valid_to == effective for r in episodes)


@isolated
def test_future_profile_applies_once_on_due_date(portal_case, monkeypatch):
    from app.models.resident_portal import PortalDossier, PortalDossierEvent
    import app.services.portal_jobs as jobs
    case = portal_case
    current = case['client'].get('/api/v1/portal/profile', headers=case['auth']['resident']).json()['person']['full_name']
    due = date.today() + timedelta(days=1)
    row = post(case, '/dossiers', {'unit_id': str(case['unit'].id), 'kind': 'PROFILE_CHANGE',
        'title': 'Synthetic scheduled profile', 'valid_from': str(due), 'data': {'full_name': 'Synthetic future name'}})
    assert row.status_code == 201, row.text
    approved = action(case, f"/dossiers/{row.json()['id']}/actions", row.json(), 'APPROVE')
    assert approved.status_code == 200, approved.text
    with case['database'].get_session() as session:
        staff_id = case['staff'].id
        legacy = PortalDossier(
            tenant_id=case['tenant'].id, site_id=case['site'].id, building_id=case['building'].id,
            unit_id=case['unit'].id, account_id=staff_id, person_id=case['residents']['resident'][1].id,
            kind='PROFILE_CHANGE', title='Synthetic legacy dossier', valid_from=due,
            status='APPROVED', data={'full_name': 'Synthetic unreviewed name'}, decided_by_id=staff_id,
        )
        session.add(legacy)
        session.flush()
        session.add(PortalDossierEvent(dossier_id=legacy.id, actor_id=staff_id, action='APPROVE',
                    message='Synthetic legacy decision', snapshot={'status': 'APPROVED'}))
        legacy_id = legacy.id
        session.commit()
    assert case['client'].get('/api/v1/portal/profile', headers=case['auth']['resident']).json()['person']['full_name'] == current
    class DueDate(date):
        @classmethod
        def today(cls):
            return due
    monkeypatch.setattr(jobs, 'date', DueDate)
    assert post(case, '/jobs/tick', {}, 'cskh').status_code == 200
    assert case['client'].get('/api/v1/portal/profile', headers=case['auth']['resident']).json()['person']['full_name'] == 'Synthetic future name'
    assert post(case, '/jobs/tick', {}, 'cskh').status_code == 200
    with case['database'].get_session() as session:
        assert session.scalar(select(func.count(PortalDossierEvent.id)).where(
            PortalDossierEvent.dossier_id == legacy_id, PortalDossierEvent.action == 'APPLY',
        )) == 0
        assert session.scalar(select(func.count(PortalDossierEvent.id)).where(
            PortalDossierEvent.dossier_id == row.json()['id'], PortalDossierEvent.action == 'APPLY')) == 1


@isolated
def test_upload_rollback_removes_uncommitted_file(portal_case, monkeypatch, tmp_path):
    case = portal_case
    monkeypatch.setattr(case['settings'], 'private_storage_path', tmp_path)
    def fail(*args, **kwargs):
        raise RuntimeError('Synthetic transaction failure')
    monkeypatch.setattr('app.services.resident_portal.remember_idempotency', fail)
    response = case['client'].post('/api/v1/portal/documents', params={'unit_id': str(case['unit'].id), 'title': 'Synthetic rollback'},
        content=b'%PDF-1.4\nsynthetic\n%%EOF', headers={**case['auth']['resident'], 'Idempotency-Key': 'rollback-' + uuid4().hex,
        'Content-Type': 'application/pdf', 'X-File-Name': 'synthetic.pdf'})
    assert response.status_code == 500
    assert not [p for p in tmp_path.rglob('*') if p.is_file()]


@isolated
def test_request_conversation_confirmation_complaint_and_single_rating(portal_case):
    from app.models.service import ServiceRequest, CaseRecord
    case = portal_case
    created = case['client'].post('/api/v1/resident/service-requests', json={
        'unit_id': str(case['unit'].id), 'category_id': str(case['category'].id),
        'title': 'Synthetic conversation', 'description': 'Synthetic request details', 'priority': 'MEDIUM'},
        headers={**case['auth']['resident'], 'Idempotency-Key': 'conversation-' + uuid4().hex})
    assert created.status_code == 201, created.text
    identifier = created.json()['id']
    path = f'/requests/{identifier}/messages'
    def snapshot():
        return case['client'].get('/api/v1/portal' + path, headers=case['auth']['resident']).json()
    waiting = action(case, path, snapshot(), 'REQUEST_INFO')
    assert waiting.status_code == 200, waiting.text
    assert snapshot()['status'] == 'WAITING_INFO'
    assert action(case, path, snapshot(), 'REPLY', 'resident').status_code == 200
    assert snapshot()['status'] == 'TRIAGED'
    with case['database'].get_session() as session:
        row = session.get(ServiceRequest, identifier); row.status = 'RESOLVED'; session.commit()
    assert action(case, path, snapshot(), 'COMPLAINT', 'resident').status_code == 200
    with case['database'].get_session() as session:
        assert session.scalar(select(CaseRecord.id).where(CaseRecord.source_service_request_id == identifier)) is not None
    assert action(case, path, snapshot(), 'RESOLVE_COMPLAINT').status_code == 200
    with case['database'].get_session() as session:
        row = session.get(ServiceRequest, identifier); row.status = 'RESOLVED'; session.commit()
    assert action(case, path, snapshot(), 'CONFIRM', 'resident').status_code == 200
    assert action(case, path, snapshot(), 'REPLY', 'resident').status_code == 409
    assert action(case, path, snapshot(), 'RATE', 'resident', {'score': 4}).status_code == 200
    assert action(case, path, snapshot(), 'RATE', 'resident', {'score': 5}).status_code == 409
