"""Priority 1 regression tests: initial owner onboarding, CSKH person creation, demographics persistence, verified email sync, and structured handover."""
from datetime import date
from decimal import Decimal
import os
import secrets
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select

from app.core.security import hash_password
from app.models.account import Account, AccountRole
from app.models.account_parking import AccountEmailChange
from app.models.billing import BillingAccount
from app.models.building import Building
from app.models.person import Person, UnitPersonRelationship
from app.models.property import UnitProfileEpisode
from app.models.unit import Unit
from app.services.account_control import token_digest
from app.services.r2 import utc_now
from auth_test_support import mint_session_token
from test_portal_workflows import action, post
from test_resident_registration_integration import (
    PASSWORD,
    ROOT as REGISTRATIONS,
    activate,
    decide,
    expect,
    location,
)
from test_step1_fee_proration import concurrent_case  # noqa: F401 - pytest fixture dependency of controlled_case
from test_steps2_3 import approve_dossier, controlled_case, dossier

pytestmark = pytest.mark.skipif(
    os.getenv("GREENCITY_ISOLATED_SECURITY_TESTS") != "1",
    reason="Disposable PostgreSQL required",
)


def _upload_evidence(case, unit_id, dossier_id, actor):
    proof = case["client"].post(
        "/api/v1/portal/documents",
        params={"unit_id": str(unit_id), "dossier_id": str(dossier_id), "title": "Priority 1 evidence"},
        content=b"%PDF-1.4\nsynthetic-priority1\n%%EOF",
        headers={
            **case["auth"][actor],
            "Idempotency-Key": uuid4().hex,
            "Content-Type": "application/pdf",
            "X-File-Name": "evidence.pdf",
        },
    )
    assert proof.status_code == 201, proof.text


def test_new_unit_initial_owner_onboarding_co_owners_billing_and_cskh_person_creation(controlled_case):
    case = controlled_case
    client = case["client"]

    # Create a pure CSKH account scoped to the active building (without admin/director role).
    cskh_password = secrets.token_urlsafe(24)
    cskh_username = "cskh_p1_" + uuid4().hex[:10]
    with case["database"].get_session() as session:
        cskh_account = Account(
            tenant_id=case["tenant"].id,
            username=cskh_username,
            full_name="Synthetic CSKH P1",
            hashed_password=hash_password(cskh_password),
        )
        session.add(cskh_account)
        session.flush()
        session.add(AccountRole(
            account_id=cskh_account.id,
            role="cskh",
            site_id=case["site"].id,
            building_id=case["building"].id,
        ))
        session.commit()
    case = {
        **case,
        "auth": {
            **case["auth"],
            "pure_cskh": {
                "Authorization": "Bearer " + mint_session_token(
                    case["database"],
                    cskh_account.id,
                    case["settings"].auth_secret(),
                    claims={"active_site_id": str(case["site"].id)},
                )
            },
        },
    }

    # 1. Pure CSKH creates two persons: an individual with CCCD & no email, and an organization with TAX_ID.
    owner_a_res = post(
        case,
        "/property/persons",
        {
            "full_name": "Nguyễn Văn Chủ A",
            "phone": "0911223344",
            "birth_date": "1985-05-20",
            "identity_type": "CCCD",
            "identity_number": "001085012345",
            "nationality": "Việt Nam",
            "residency_type": "PERMANENT",
            "emergency_contact": "Nguyễn Thị B - 0911223355",
        },
        "pure_cskh",
    )
    assert owner_a_res.status_code == 201, owner_a_res.text
    owner_a = owner_a_res.json()
    assert "phone" not in owner_a and "email" not in owner_a
    assert "identity_hash" not in owner_a
    assert owner_a["phone_masked"] == "***3344"
    assert owner_a["email_masked"] == ""
    assert owner_a["identity_type"] == "CCCD"
    assert owner_a["identity_suffix"] == "2345"
    assert owner_a["birth_date"] == "1985-05-20"
    assert owner_a["nationality"] == "Việt Nam"
    assert owner_a["residency_type"] == "PERMANENT"

    # Duplicate national ID in same tenant must be rejected.
    dup_res = post(
        case,
        "/property/persons",
        {
            "full_name": "Người trùng CCCD",
            "phone": "0988776655",
            "identity_type": "CCCD",
            "identity_number": "001085012345",
        },
        "pure_cskh",
    )
    assert dup_res.status_code == 409, dup_res.text
    assert dup_res.json()["error"]["code"] == "ERR-PERSON-DUPLICATE-IDENTITY"

    # Organization co-owner with TAX_ID and shared phone triggers non-blocking duplicate_contact_count.
    owner_b_res = post(
        case,
        "/property/persons",
        {
            "entity_type": "ORGANIZATION",
            "full_name": "Công ty TNHH Đầu tư Xanh",
            "phone": "0911223344",
            "email": "invest@example.invalid",
            "identity_type": "TAX_ID",
            "identity_number": "0102030405",
        },
        "pure_cskh",
    )
    assert owner_b_res.status_code == 201, owner_b_res.text
    owner_b = owner_b_res.json()
    assert owner_b["entity_type"] == "ORGANIZATION"
    assert owner_b["identity_type"] == "TAX_ID"
    assert owner_b["identity_suffix"] == "0405"
    assert owner_b["duplicate_contact_count"] >= 1

    # Pure CSKH can immediately look up newly created unlinked person via /persons/search.
    search = post(case, "/property/persons/search", {"method": "code", "value": owner_a["id"]}, "pure_cskh")
    assert search.status_code == 200, search.text
    found = search.json()["items"]
    assert len(found) == 1 and found[0]["id"] == owner_a["id"]
    assert found[0]["identity_suffix"] == "2345"
    assert "phone" not in found[0] and "identity_hash" not in found[0]

    # 2. Create a brand new Zone -> Floor -> Unit (no owner, no profile episode, no billing account).
    zone_code = "Z" + uuid4().hex[:6].upper()
    zone_res = post(
        case,
        "/property/nodes",
        {"kind": "ZONE", "code": zone_code, "name": "Phân khu mới P1", "data": {}},
        "checker",
    )
    assert zone_res.status_code == 201, zone_res.text
    zone_id = zone_res.json()["id"]
    with case["database"].get_session() as session:
        b = session.get(Building, case["building"].id)
        b.zone_id = UUID(zone_id)
        session.commit()

    floor_code = "FL" + uuid4().hex[:6].upper()
    floor_res = post(
        case,
        "/property/nodes",
        {
            "kind": "FLOOR",
            "building_id": str(case["building"].id),
            "parent_id": zone_id,
            "code": floor_code,
            "name": "Tầng 12 P1",
            "data": {"floor_number": 12},
        },
        "pure_cskh",
    )
    assert floor_res.status_code == 201, floor_res.text
    floor_id = floor_res.json()["id"]

    unit_number = "P1-" + uuid4().hex[:5].upper()
    new_unit_res = post(
        case,
        "/property/units",
        {"floor_node_id": floor_id, "unit_number": unit_number, "area_m2": 88.5},
        "pure_cskh",
    )
    assert new_unit_res.status_code == 201, new_unit_res.text
    new_unit_id = new_unit_res.json()["id"]

    # BQL can adjust UNIT_STATUS to 'reserved' on a brand new unowned unit.
    status_dossier = post(
        case,
        "/dossiers",
        {
            "unit_id": new_unit_id,
            "person_id": owner_a["id"],
            "kind": "UNIT_STATUS",
            "title": "Đặt giữ chỗ căn mới",
            "valid_from": "2026-09-01",
            "data": {"operating_status": "reserved", "evidence_reference": "BOOK-P1-01"},
        },
        "pure_cskh",
    )
    assert status_dossier.status_code == 201, status_dossier.text
    status_row = status_dossier.json()
    _upload_evidence(case, new_unit_id, status_row["id"], "pure_cskh")
    approve_dossier(case, status_row)
    with case["database"].get_session() as session:
        assert session.get(Unit, UUID(new_unit_id)).status == "reserved"

    # Resident cannot create INITIAL_OWNER (403).
    assert post(
        case,
        "/dossiers",
        {
            "unit_id": str(case["unit"].id),
            "kind": "INITIAL_OWNER",
            "title": "Resident forbidden initial owner",
            "valid_from": "2026-09-05",
            "data": {"ownership_ratio": "1.0000", "evidence_reference": "HDMB-NO"},
        },
        "resident",
    ).status_code == 403

    # Invalid ratio sum (!= 1) is rejected with 422.
    assert post(
        case,
        "/dossiers",
        {
            "unit_id": new_unit_id,
            "person_id": owner_a["id"],
            "kind": "INITIAL_OWNER",
            "title": "Tỷ lệ sai",
            "valid_from": "2026-09-05",
            "data": {
                "ownership_ratio": "0.6000",
                "co_owners": [{"person_id": owner_b["id"], "ownership_ratio": "0.3000"}],
                "evidence_reference": "HDMB-BAD",
            },
        },
        "pure_cskh",
    ).status_code == 422

    # 3. Submit and approve INITIAL_OWNER with co-owners (60% / 40%), area baseline, and auto-open BillingAccount.
    init_res = post(
        case,
        "/dossiers",
        {
            "unit_id": new_unit_id,
            "person_id": owner_a["id"],
            "kind": "INITIAL_OWNER",
            "title": "Ghi nhận chủ sở hữu ban đầu căn mới",
            "valid_from": "2026-09-05",
            "data": {
                "ownership_ratio": "0.6000",
                "co_owners": [{"person_id": owner_b["id"], "ownership_ratio": "0.4000"}],
                "area_m2": "88.50",
                "net_area_m2": "82.00",
                "gross_area_m2": "91.00",
                "use_purpose": "Căn hộ để ở",
                "operating_status": "occupied",
                "open_billing_account": True,
                "evidence_reference": "HDMB-2026-001",
            },
        },
        "pure_cskh",
    )
    assert init_res.status_code == 201, init_res.text
    init_row = init_res.json()
    _upload_evidence(case, new_unit_id, init_row["id"], "pure_cskh")
    approve_dossier(case, init_row)

    with case["database"].get_session() as session:
        owners = session.scalars(
            select(UnitPersonRelationship)
            .where(
                UnitPersonRelationship.unit_id == UUID(new_unit_id),
                UnitPersonRelationship.relationship_type == "owner",
            )
            .order_by(UnitPersonRelationship.ownership_ratio.desc())
        ).all()
        assert len(owners) == 2
        assert {o.person_id: o.ownership_ratio for o in owners} == {
            UUID(owner_a["id"]): Decimal("0.6000"),
            UUID(owner_b["id"]): Decimal("0.4000"),
        }
        ba = session.scalar(select(BillingAccount).where(BillingAccount.unit_id == UUID(new_unit_id)))
        assert ba is not None and ba.status == "ACTIVE" and ba.account_number.startswith("BA-")
        unit_obj = session.get(Unit, UUID(new_unit_id))
        assert unit_obj.status == "occupied"
        episodes = session.scalars(select(UnitProfileEpisode).where(UnitProfileEpisode.unit_id == UUID(new_unit_id))).all()
        assert any(ep.net_area_m2 == Decimal("82.00") and ep.use_purpose == "Căn hộ để ở" for ep in episodes)

    # Second INITIAL_OWNER on the already-owned unit must fail with 409.
    second_init = post(
        case,
        "/dossiers",
        {
            "unit_id": new_unit_id,
            "person_id": owner_a["id"],
            "kind": "INITIAL_OWNER",
            "title": "Ghi nhận trùng chủ sở hữu ban đầu",
            "valid_from": "2026-09-10",
            "data": {"ownership_ratio": "1.0000", "evidence_reference": "HDMB-DUP"},
        },
        "pure_cskh",
    )
    assert second_init.status_code == 201, second_init.text
    _upload_evidence(case, new_unit_id, second_init.json()["id"], "pure_cskh")
    conflict = action(case, f"/dossiers/{second_init.json()['id']}/actions", second_init.json(), "APPROVE", "checker")
    assert conflict.status_code == 409, conflict.text
    assert conflict.json()["error"]["code"] == "ERR-INITIAL-OWNER-EXISTS"

    # Unit 360 reflects both onboarded owners with identity & entity metadata.
    u360 = client.get(
        f"/api/v1/units/{new_unit_id}/360",
        params={"as_of": "2026-09-20"},
        headers=case["auth"]["checker"],
    )
    assert u360.status_code == 200, u360.text
    u360_data = u360.json()
    assert u360_data["status"] == "occupied"
    residents_by_id = {r["person_id"]: r for r in u360_data["residents"]}
    assert residents_by_id[owner_a["id"]]["identity_suffix"] == "2345"
    assert residents_by_id[owner_a["id"]]["residency_type"] == "PERMANENT"
    assert residents_by_id[owner_b["id"]]["entity_type"] == "ORGANIZATION"
    assert residents_by_id[owner_b["id"]]["identity_type"] == "TAX_ID"

    # Subsequent LEASE dossier now succeeds on the newly onboarded unit!
    lease_res = post(
        case,
        "/dossiers",
        {
            "unit_id": new_unit_id,
            "person_id": owner_a["id"],
            "kind": "LEASE",
            "title": "Cho thuê căn mới sau khi có chủ sở hữu",
            "valid_from": "2026-09-15",
            "valid_to": "2027-09-15",
            "data": {
                "target_person_id": str(case["payer"].id),
                "contract_reference": "HDT-P1-001",
                "terms": {"summary": "Thuê 12 tháng"},
            },
        },
        "pure_cskh",
    )
    assert lease_res.status_code == 201, lease_res.text
    _upload_evidence(case, new_unit_id, lease_res.json()["id"], "pure_cskh")
    approve_dossier(case, lease_res.json())


def test_structured_handover_supports_dieu4_fields_and_disputed_items(controlled_case):
    case = controlled_case

    # Disputed item without followup_owner -> 422.
    bad_no_followup = post(
        case,
        "/dossiers",
        {
            "unit_id": str(case["unit"].id),
            "person_id": str(case["owner"].id),
            "kind": "HANDOVER",
            "title": "Bàn giao thiếu đầu mối xử lý bất đồng",
            "valid_from": "2026-09-01",
            "data": {
                "reference": "BB-BAD-1",
                "checklist": ["Chìa khóa", "Cửa ban công"],
                "accepted_items": ["Chìa khóa"],
                "disputed_items": ["Cửa ban công"],
                "evidence_reference": "EV-BAD-1",
            },
        },
        "checker",
    )
    assert bad_no_followup.status_code == 422

    # Overlapping accepted and disputed item -> 422.
    bad_overlap = post(
        case,
        "/dossiers",
        {
            "unit_id": str(case["unit"].id),
            "person_id": str(case["owner"].id),
            "kind": "HANDOVER",
            "title": "Bàn giao trùng mục nghiệm thu và bất đồng",
            "valid_from": "2026-09-01",
            "data": {
                "reference": "BB-BAD-2",
                "checklist": ["Chìa khóa"],
                "accepted_items": ["Chìa khóa"],
                "disputed_items": ["Chìa khóa"],
                "followup_owner": "Kỹ thuật tòa nhà",
                "evidence_reference": "EV-BAD-2",
            },
        },
        "checker",
    )
    assert bad_overlap.status_code == 422

    # Valid Điều 4 handover with meters, keys, disputed item + followup owner -> 201 & HANDED_OVER.
    handover_data = {
        "reference": "BBBG-2026-01",
        "handover_from": "Chủ đầu tư GreenCity",
        "handover_to": "Chủ sở hữu căn hộ",
        "electricity_meter_code": "EM-101-A",
        "electricity_reading": "125.50",
        "water_meter_code": "WM-101-A",
        "water_reading": "14.20",
        "keys_count": 3,
        "access_cards_count": 4,
        "checklist": ["Chìa khóa", "Công tơ điện", "Đồng hồ nước", "Cửa kính ban công"],
        "accepted_items": ["Chìa khóa", "Công tơ điện", "Đồng hồ nước"],
        "disputed_items": ["Cửa kính ban công"],
        "defects": ["Cửa kính ban công xước nhẹ góc phải"],
        "followup_owner": "Tổ kỹ thuật bảo hành tòa A",
        "evidence_reference": "BBBG-PDF-01",
    }
    row = dossier(case, "HANDOVER", handover_data, start="2026-09-02", actor="accountant")
    approved = approve_dossier(case, row)
    assert approved["data"]["electricity_meter_code"] == "EM-101-A"
    assert approved["data"]["keys_count"] == 3
    assert approved["data"]["disputed_items"] == ["Cửa kính ban công"]
    assert approved["data"]["followup_owner"] == "Tổ kỹ thuật bảo hành tòa A"
    with case["database"].get_session() as session:
        assert session.get(Unit, case["unit"].id).status == "HANDED_OVER"


def test_passport_registration_persists_demographics_and_verified_email_syncs_person(controlled_case):
    case = controlled_case
    client = case["client"]

    # 1. Submit registration with PASSPORT instead of 12-digit CCCD.
    body = {
        **location(case),
        "full_name": "Alex Foreign Resident",
        "birth_date": "1991-08-19",
        "identity_type": "PASSPORT",
        "identity_number": "P9876543",
        "phone": "+84901234567",
        "email": "alex.initial@example.invalid",
        "relationship_type": "tenant",
        "residency_type": "TEMPORARY",
    }
    submitted = expect(client.post(REGISTRATIONS, json=body), 201)
    assert submitted["status"] == "SUBMITTED"

    # Review queue surfaces identity_type & suffix without exposing identity_hash.
    queue = expect(
        client.get(
            f"{REGISTRATIONS}/review",
            params={"registration_id": submitted["id"]},
            headers=case["auth"]["checker"],
        )
    )
    item = queue["items"][0]
    assert item["identity_type"] == "PASSPORT"
    assert item["identity_suffix"] == "6543"
    assert "identity_hash" not in item

    # Approve verifying lowercase passport ('p9876543') and issue COUNTER token.
    approved = expect(
        client.post(
            f"{REGISTRATIONS}/review/{submitted['id']}/decision",
            headers=case["auth"]["checker"],
            json={
                "expected_version": submitted["version"],
                "action": "APPROVE",
                "reason": "Passport verified at counter",
                "evidence_reference": "PASSPORT-COUNTER-01",
                "identity_number": "p9876543",
                "activation_channel": "COUNTER",
            },
        )
    )
    assert approved["delivery"] == "COUNTER"

    # Activate and confirm Person persisted all demographic & identity fields!
    activated = expect(activate(client, submitted, approved["token"]))
    assert activated["status"] == "ACTIVATED"

    with case["database"].get_session() as session:
        account = session.scalar(select(Account).where(Account.username == activated["username"]))
        assert account is not None and account.person_id is not None
        person = session.get(Person, account.person_id)
        assert person.birth_date == date(1991, 8, 19)
        assert person.identity_type == "PASSPORT"
        assert person.identity_suffix == "6543"
        assert person.identity_hash is not None
        assert person.residency_type == "TEMPORARY"
        person_id = person.id
        account_id = account.id

    # Log in as the newly activated resident and verify GET /portal/profile exposes demographics cleanly.
    login = expect(client.post("/api/v1/auth/login", json={"username": activated["username"], "password": PASSWORD}))
    resident_headers = {
        "Authorization": "Bearer " + login["access_token"],
        "X-Site-Id": str(case["site"].id),
    }
    profile_res = expect(client.get("/api/v1/portal/profile", headers=resident_headers))
    p = profile_res["person"]
    assert p["birth_date"] == "1991-08-19"
    assert p["identity_type"] == "PASSPORT"
    assert p["identity_suffix"] == "6543"
    assert p["residency_type"] == "TEMPORARY"
    assert "identity_hash" not in p

    # 2. Resident submits PROFILE_CHANGE updating ONLY emergency_contact and nationality (no full_name).
    change_res = client.post(
        "/api/v1/portal/dossiers",
        headers={**resident_headers, "Idempotency-Key": uuid4().hex},
        json={
            "unit_id": str(case["unit"].id),
            "kind": "PROFILE_CHANGE",
            "title": "Bổ sung quốc tịch và liên hệ khẩn cấp",
            "valid_from": str(date.today()),
            "data": {"nationality": "Singapore", "emergency_contact": "Embassy +842438489168"},
        },
    )
    assert change_res.status_code == 201, change_res.text
    approve_dossier(case, change_res.json())
    with case["database"].get_session() as session:
        person = session.get(Person, person_id)
        assert person.nationality == "Singapore"
        assert person.emergency_contact == "Embassy +842438489168"

    # 3. Confirming verified account email via /account-profile/email/confirm also syncs Person.email & email_masked.
    raw_token = secrets.token_urlsafe(32)
    with case["database"].get_session() as session:
        acc = session.get(Account, account_id)
        req_row = AccountEmailChange(
            account_id=acc.id,
            email="alex.verified@example.invalid",
            session_version=acc.session_version,
            profile_version=acc.profile_version,
            expires_at=utc_now().replace(year=utc_now().year + 1),
        )
        session.add(req_row)
        session.flush()
        req_row.token_hash = token_digest("email-change", req_row.id, raw_token)
        req_id = str(req_row.id)
        session.commit()

    confirm_res = client.post(
        "/api/v1/portal/account-profile/email/confirm",
        headers=resident_headers,
        json={"request_id": req_id, "token": raw_token},
    )
    assert confirm_res.status_code == 200, confirm_res.text
    with case["database"].get_session() as session:
        acc = session.get(Account, account_id)
        person = session.get(Person, person_id)
        assert acc.email == "alex.verified@example.invalid"
        assert acc.email_verified_at is not None
        assert person.email == "alex.verified@example.invalid"
        assert person.email_masked == "a***@example.invalid"


def test_new_unit_initial_owner_then_owner_self_registration_links_and_backfills(controlled_case):
    case = controlled_case
    client = case["client"]

    # 1. Create a brand new unit and a pre-onboarded owner Person (with CCCD, without birth_date or email).
    zone_res = post(
        case,
        "/property/nodes",
        {"kind": "ZONE", "code": "ZL" + uuid4().hex[:6].upper(), "name": "Phân khu liên kết", "data": {}},
        "checker",
    )
    assert zone_res.status_code == 201, zone_res.text
    zone_id = zone_res.json()["id"]
    with case["database"].get_session() as session:
        b = session.get(Building, case["building"].id)
        b.zone_id = UUID(zone_id)
        session.commit()

    floor_res = post(
        case,
        "/property/nodes",
        {
            "kind": "FLOOR",
            "building_id": str(case["building"].id),
            "parent_id": zone_id,
            "code": "FLL" + uuid4().hex[:5].upper(),
            "name": "Tầng 15",
            "data": {"floor_number": 15},
        },
        "checker",
    )
    assert floor_res.status_code == 201, floor_res.text

    unit_number = "L15-" + uuid4().hex[:4].upper()
    unit_res = post(
        case,
        "/property/units",
        {"floor_node_id": floor_res.json()["id"], "unit_number": unit_number, "area_m2": 72.0},
        "checker",
    )
    assert unit_res.status_code == 201, unit_res.text
    new_unit_id = unit_res.json()["id"]

    cccd = "079092005678"
    person_res = post(
        case,
        "/property/persons",
        {
            "full_name": "Trần Minh Chủ Mới",
            "phone": "0909888777",
            "identity_type": "CCCD",
            "identity_number": cccd,
        },
        "checker",
    )
    assert person_res.status_code == 201, person_res.text
    owner_person_id = person_res.json()["id"]

    # Pure accountant (without admin/director/cskh) must be rejected on INITIAL_OWNER -> 403!
    with case["database"].get_session() as session:
        pure_acc = Account(
            tenant_id=case["tenant"].id,
            username="acc_only_" + uuid4().hex[:8],
            full_name="Pure Accountant",
            hashed_password=hash_password(secrets.token_urlsafe(24)),
        )
        cskh_acc = Account(
            tenant_id=case["tenant"].id,
            username="cskh_link_" + uuid4().hex[:8],
            full_name="CSKH Link",
            hashed_password=hash_password(secrets.token_urlsafe(24)),
        )
        session.add_all([pure_acc, cskh_acc])
        session.flush()
        session.add_all([
            AccountRole(account_id=pure_acc.id, role="accountant", site_id=case["site"].id, building_id=None),
            AccountRole(account_id=cskh_acc.id, role="cskh", site_id=case["site"].id, building_id=case["building"].id),
        ])
        session.commit()
    case = {
        **case,
        "auth": {
            **case["auth"],
            "pure_accountant": {
                "Authorization": "Bearer " + mint_session_token(
                    case["database"],
                    pure_acc.id,
                    case["settings"].auth_secret(),
                    claims={"active_site_id": str(case["site"].id)},
                )
            },
            "cskh_maker": {
                "Authorization": "Bearer " + mint_session_token(
                    case["database"],
                    cskh_acc.id,
                    case["settings"].auth_secret(),
                    claims={"active_site_id": str(case["site"].id)},
                )
            },
        },
    }

    assert post(
        case,
        "/dossiers",
        {
            "unit_id": new_unit_id,
            "person_id": owner_person_id,
            "kind": "INITIAL_OWNER",
            "title": "Kế toán không được lập chủ sở hữu ban đầu",
            "valid_from": "2026-09-01",
            "data": {"ownership_ratio": "1.0000", "evidence_reference": "HDMB-LINK-01"},
        },
        "pure_accountant",
    ).status_code == 403

    init_res = post(
        case,
        "/dossiers",
        {
            "unit_id": new_unit_id,
            "person_id": owner_person_id,
            "kind": "INITIAL_OWNER",
            "title": "Ghi nhận chủ sở hữu ban đầu để tự đăng ký",
            "valid_from": "2026-09-01",
            "data": {"ownership_ratio": "1.0000", "evidence_reference": "HDMB-LINK-01"},
        },
        "cskh_maker",
    )
    assert init_res.status_code == 201, init_res.text
    _upload_evidence(case, new_unit_id, init_res.json()["id"], "cskh_maker")
    approve_dossier(case, init_res.json())

    # 3. Owner self-registers for the new unit with CCCD + birth_date + email; matched by identity_hash even with slightly different name!
    reg_body = {
        "site_code": case["site"].code,
        "building_code": case["building"].code,
        "unit_number": unit_number,
        "relationship_type": "owner",
        "residency_type": "PERMANENT",
        "tracking_code": uuid4().hex + uuid4().hex,
        "full_name": "Tran Minh Chu Moi",
        "birth_date": "1992-11-05",
        "identity_type": "CCCD",
        "identity_number": cccd,
        "phone": "0909888777",
        "email": "owner.new@example.invalid",
    }
    reg = expect(client.post(REGISTRATIONS, json=reg_body), 201)

    queue = expect(
        client.get(
            f"{REGISTRATIONS}/review",
            params={"registration_id": reg["id"]},
            headers=case["auth"]["checker"],
        )
    )
    matched_ids = [p["id"] for p in queue["items"][0]["matching_people"]]
    assert owner_person_id in matched_ids

    approved = expect(
        client.post(
            f"{REGISTRATIONS}/review/{reg['id']}/decision",
            headers=case["auth"]["checker"],
            json={
                "expected_version": reg["version"],
                "action": "APPROVE",
                "reason": "Matched pre-onboarded owner by CCCD",
                "evidence_reference": "CCCD-MATCH-01",
                "identity_number": cccd,
                "person_id": owner_person_id,
                "activation_channel": "COUNTER",
            },
        )
    )
    activated = expect(activate(client, reg, approved["token"]))
    assert activated["status"] == "ACTIVATED"

    # Existing Person is linked (not duplicated!) and backfilled with birth_date, email, and residency_type.
    with case["database"].get_session() as session:
        acc = session.scalar(select(Account).where(Account.username == activated["username"]))
        assert str(acc.person_id) == owner_person_id
        person = session.get(Person, UUID(owner_person_id))
        assert person.birth_date == date(1992, 11, 5)
        assert person.email == "owner.new@example.invalid"
        assert person.email_masked == "o***@example.invalid"
        assert person.residency_type == "PERMANENT"

