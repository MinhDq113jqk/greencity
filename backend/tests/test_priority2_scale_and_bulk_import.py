"""Priority 2 regression tests: scale pagination, prefix search, O(1) identity lookup, SQL duplicates, and bulk resident CSV import."""
from decimal import Decimal
import os
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select

from app.models.billing import BillingAccount
from app.models.person import Person, UnitPersonRelationship
from app.models.property import PersonMerge
from app.models.resident_portal import PortalDossier
from app.models.unit import Unit
from app.services.person_contacts import identity_digest
from test_portal_workflows import post
from test_step1_fee_proration import concurrent_case  # noqa: F401
from test_steps2_3 import controlled_case

pytestmark = pytest.mark.skipif(
    os.getenv("GREENCITY_ISOLATED_SECURITY_TESTS") != "1",
    reason="Disposable PostgreSQL required",
)


def test_bounded_portal_options_prefix_unit_search_and_paginated_lists(controlled_case):
    case = controlled_case
    client = case["client"]
    headers = case["auth"]["checker"]

    with case["database"].get_session() as session:
        for i in range(1, 13):
            session.add(Unit(
                building_id=case["building"].id,
                unit_number=f"S2-{i:02d}",
                floor=1,
                area_m2=65.0,
                status="vacant",
            ))
        passport_hash, passport_suffix = identity_digest(
            case["settings"].auth_secret(), case["tenant"].id, "PASSPORT", "P55443322"
        )
        for i in range(1, 13):
            p = Person(
                tenant_id=case["tenant"].id,
                full_name=f"ScalePerson {i:02d}",
                phone=f"0912000{i:03d}",
                phone_masked=f"***0{i:03d}",
                email=f"scale{i}@example.invalid",
                email_masked="s***@example.invalid",
                identity_type="PASSPORT" if i == 5 else None,
                identity_hash=passport_hash if i == 5 else None,
                identity_suffix=passport_suffix if i == 5 else None,
            )
            session.add(p)
            session.flush()
            if i == 5:
                passport_person_id = str(p.id)
                session.add(UnitPersonRelationship(
                    tenant_id=case["tenant"].id,
                    site_id=case["site"].id,
                    building_id=case["building"].id,
                    unit_id=case["unit"].id,
                    person_id=p.id,
                    relationship_type="tenant",
                ))
        for i in range(1, 7):
            session.add(PortalDossier(
                tenant_id=case["tenant"].id,
                site_id=case["site"].id,
                building_id=case["building"].id,
                unit_id=case["unit"].id,
                account_id=case["checker"].id,
                person_id=case["owner"].id,
                kind="PROFILE_CHANGE",
                title=f"Batch Dossier {i}",
                data={"nationality": "VN"},
                valid_from="2026-09-01",
            ))
        session.commit()

    # 1. Bounded /portal/options
    opt_limited = client.get("/api/v1/portal/options", params={"unit_limit": 5}, headers=headers)
    assert opt_limited.status_code == 200, opt_limited.text
    d = opt_limited.json()
    assert len(d["units"]) == 5
    assert d["units_total"] >= 13
    assert d["units_truncated"] is True
    assert d["buildings"][0]["code"] == case["building"].code

    opt_no_units = client.get("/api/v1/portal/options", params={"include_units": False}, headers=headers).json()
    assert opt_no_units["units"] == [] and opt_no_units["units_total"] >= 13 and opt_no_units["units_truncated"] is True

    opt_filtered = client.get("/api/v1/portal/options", params={"unit_q": "S2-1"}, headers=headers).json()
    assert {u["unit_number"] for u in opt_filtered["units"]} == {"S2-10", "S2-11", "S2-12"}
    assert opt_filtered["units_truncated"] is False

    # 2. Prefix unit search vs exact unit search
    exact = client.get("/api/v1/units/search", params={"code": "S2-1"}, headers=headers).json()
    assert exact["items"] == []
    pref = client.get("/api/v1/units/search", params={"code": "S2-1", "prefix": True, "page_size": 2}, headers=headers).json()
    assert len(pref["items"]) == 2 and pref["has_more"] is True
    pref_p2 = client.get("/api/v1/units/search", params={"code": "S2-1", "prefix": True, "page": 2, "page_size": 2}, headers=headers).json()
    assert len(pref_p2["items"]) == 1 and pref_p2["has_more"] is False

    # 3. Paginated /portal/dossiers with kind & q search
    dos_p1 = client.get(
        "/api/v1/portal/dossiers",
        params={"building_id": str(case["building"].id), "kind": "PROFILE_CHANGE", "q": "Batch Dossier", "page": 1, "page_size": 3},
        headers=headers,
    ).json()
    assert len(dos_p1["items"]) == 3 and dos_p1["total"] == 6 and dos_p1["has_more"] is True
    dos_p2 = client.get(
        "/api/v1/portal/dossiers",
        params={"building_id": str(case["building"].id), "kind": "PROFILE_CHANGE", "q": "Batch Dossier", "page": 2, "page_size": 3},
        headers=headers,
    ).json()
    assert len(dos_p2["items"]) == 3 and dos_p2["has_more"] is False

    # 4. Paginated /portal/property/persons with q search
    per_p1 = client.get(
        "/api/v1/portal/property/persons",
        params={"q": "ScalePerson", "page": 1, "page_size": 5},
        headers=headers,
    ).json()
    assert len(per_p1["items"]) == 5 and per_p1["total"] == 12 and per_p1["has_more"] is True

    # 5. Indexed identity lookup (case-insensitive passport) with batched units
    id_lookup = post(
        case,
        "/property/persons/search",
        {"method": "identity", "identity_type": "PASSPORT", "value": "p55443322"},
        "checker",
    )
    assert id_lookup.status_code == 200, id_lookup.text
    matches = id_lookup.json()["items"]
    assert len(matches) == 1
    assert matches[0]["id"] == passport_person_id
    assert matches[0]["identity_suffix"] == "3322"
    assert matches[0]["units"][0]["id"] == str(case["unit"].id)
    assert "identity_hash" not in matches[0] and "phone" not in matches[0]


def test_sql_duplicates_detects_phone_and_name_and_excludes_merged(controlled_case):
    case = controlled_case
    client = case["client"]
    headers = case["auth"]["checker"]

    with case["database"].get_session() as session:
        p1 = Person(tenant_id=case["tenant"].id, full_name="Nguyễn Trùng Tên", phone="0933445566", phone_masked="***5566", email_masked="")
        p2 = Person(tenant_id=case["tenant"].id, full_name="NGUYỄN   TRÙNG TÊN", phone="0933445577", phone_masked="***5577", email_masked="")
        p3 = Person(tenant_id=case["tenant"].id, full_name="Khác Tên Cùng SĐT", phone="0933445566", phone_masked="***5566", email_masked="")
        p_merged = Person(tenant_id=case["tenant"].id, full_name="Nguyễn Trùng Tên", phone="0933445588", phone_masked="***5588", email_masked="")
        session.add_all([p1, p2, p3, p_merged])
        session.flush()
        dummy_dossier = PortalDossier(
            tenant_id=case["tenant"].id,
            site_id=case["site"].id,
            building_id=case["building"].id,
            unit_id=case["unit"].id,
            account_id=case["checker"].id,
            person_id=case["owner"].id,
            kind="PERSON_MERGE",
            title="Already merged",
            data={"source_person_id": str(p_merged.id), "target_person_id": str(p1.id), "evidence_reference": "MERGE-REF-0001"},
            valid_from="2026-09-01",
            status="APPROVED",
        )
        session.add(dummy_dossier)
        session.flush()
        session.add(PersonMerge(
            tenant_id=case["tenant"].id,
            site_id=case["site"].id,
            building_id=case["building"].id,
            unit_id=case["unit"].id,
            account_id=case["checker"].id,
            dossier_id=dummy_dossier.id,
            source_person_id=p_merged.id,
            target_person_id=p1.id,
            evidence_reference="MERGE-REF-0001",
        ))
        merged_id = str(p_merged.id)
        session.commit()

    all_dups = client.get("/api/v1/portal/property/duplicates", headers=headers)
    assert all_dups.status_code == 200, all_dups.text
    payload = all_dups.json()
    assert payload["automatic_merge"] is False
    bases = {item["basis"] for item in payload["items"]}
    assert "PHONE_MATCH_REQUIRES_EVIDENCE" in bases
    assert "NAME_MATCH_REQUIRES_EVIDENCE" in bases
    assert all(item["source_person_id"] != merged_id for item in payload["items"])
    assert "0933445566" not in all_dups.text

    phone_only = client.get("/api/v1/portal/property/duplicates", params={"basis": "PHONE"}, headers=headers).json()
    assert phone_only["items"] and all(i["basis"] == "PHONE_MATCH_REQUIRES_EVIDENCE" for i in phone_only["items"])


def test_bulk_resident_csv_import_owners_co_owners_dedup_billing_and_all_or_nothing(controlled_case):
    case = controlled_case
    client = case["client"]
    headers = case["auth"]["checker"]
    bcode = case["building"].code

    # 1. Download resident CSV template
    tpl = client.get("/api/v1/import-runs/template", params={"target_kind": "RESIDENTS"}, headers=headers)
    assert tpl.status_code == 200
    assert "resident-import-template.csv" in tpl.headers["content-disposition"]
    assert "relationship_type" in tpl.text and "identity_number" in tpl.text

    # 2. Seed empty units R-101..R-104 (no owners, no billing accounts)
    with case["database"].get_session() as session:
        new_units = {}
        for code in ("R-101", "R-102", "R-103", "R-104"):
            u = Unit(building_id=case["building"].id, unit_number=code, floor=1, area_m2=80.0, status="vacant")
            session.add(u)
            session.flush()
            new_units[code] = u.id
        session.commit()

    investor_cccd = "001090099901"
    org_tax = "0312345678"
    tenant_passport = "P7766554"

    csv_body = (
        "unit_number,full_name,relationship_type,phone,email,ownership_ratio,entity_type,"
        "birth_date,identity_type,identity_number,nationality,residency_type,emergency_contact,"
        "valid_from,open_billing_account\r\n"
        # Row 1: Single 100% owner on R-101
        f"R-101,Le Minh Nha Dau Tu,owner,0901112233,investor@example.invalid,1.0000,INDIVIDUAL,1988-04-10,CCCD,{investor_cccd},Viet Nam,PERMANENT,Vo 0901112244,2026-09-01,true\r\n"
        # Row 2 & 3: Co-owners on R-102 (60% same investor + 40% org)
        f"R-102,Le Minh Nha Dau Tu,owner,0901112233,investor@example.invalid,0.6000,INDIVIDUAL,1988-04-10,CCCD,{investor_cccd},Viet Nam,PERMANENT,,2026-09-01,true\r\n"
        f"R-102,Cong Ty Bat Dong San Xanh,owner,02838889999,bds@example.invalid,0.4000,ORGANIZATION,,TAX_ID,{org_tax},Viet Nam,,,2026-09-01,true\r\n"
        # Row 4: R-103 invalid ownership sum (0.5000 only -> ERR-OWNERSHIP-SUM)
        "R-103,Chu So Huu Thieu Ty Le,owner,0902223344,,0.5000,INDIVIDUAL,,CCCD,001090099902,,,,2026-09-01,true\r\n"
        # Row 5: Missing unit R-999 -> ERR-UNIT-NOT-FOUND
        "R-999,Nguoi Can Khong Ton Tai,owner,0903334455,,1.0000,INDIVIDUAL,,,,,,,,\r\n"
        # Row 6: Existing owned unit 0101 owner -> SKIPPED (WARN-OWNER-EXISTS)
        f"{case['unit'].unit_number},Chu Ghi De,owner,0904445566,,1.0000,INDIVIDUAL,,,,,,,,\r\n"
        # Row 7: Existing owned unit 0101 tenant with Passport -> VALID
        f"{case['unit'].unit_number},John Passport Tenant,tenant,+84905556677,john@example.invalid,,INDIVIDUAL,1993-02-20,PASSPORT,{tenant_passport},UK,TEMPORARY,,2026-09-01,false\r\n"
    ).encode("utf-8")

    # 3. Upload -> Preview -> Check error CSV hygiene -> Apply (PARTIAL)
    up = client.post(
        "/api/v1/import-runs",
        params={"building_code": bcode, "mode": "PARTIAL", "target_kind": "RESIDENTS"},
        headers={**headers, "Idempotency-Key": "res-up-" + uuid4().hex[:12], "Content-Type": "text/csv", "X-File-Name": "residents.csv"},
        content=csv_body,
    )
    assert up.status_code == 201, up.text
    run = up.json()
    assert run["target_kind"] == "RESIDENTS" and run["status"] == "UPLOADED"

    mapping = {
        "unit_number": "unit_number",
        "full_name": "full_name",
        "relationship_type": "relationship_type",
        "phone": "phone",
        "email": "email",
        "ownership_ratio": "ownership_ratio",
        "entity_type": "entity_type",
        "birth_date": "birth_date",
        "identity_type": "identity_type",
        "identity_number": "identity_number",
        "nationality": "nationality",
        "residency_type": "residency_type",
        "emergency_contact": "emergency_contact",
        "valid_from": "valid_from",
        "open_billing_account": "open_billing_account",
    }
    prev = client.post(
        f"/api/v1/import-runs/{run['id']}/preview",
        headers={**headers, "Idempotency-Key": "res-prev-" + uuid4().hex[:12]},
        json={"expected_version": run["version"], "mapping": mapping},
    )
    assert prev.status_code == 200, prev.text
    previewed = prev.json()
    assert previewed["status"] == "PREVIEWED"
    assert previewed["valid_rows"] == 4
    assert previewed["error_rows"] == 2
    assert previewed["skipped_rows"] == 1
    assert previewed["error_file_available"] is True

    # Signed error CSV MUST NOT leak plaintext CCCD/Passport/Tax ID!
    link = client.get(f"/api/v1/import-runs/{run['id']}/error-file/signed-link", headers=headers).json()
    err_csv = client.get(link["url"], headers=headers)
    assert err_csv.status_code == 200
    assert "ERR-OWNERSHIP-SUM" in err_csv.text
    assert "ERR-UNIT-NOT-FOUND" in err_csv.text
    assert "WARN-OWNER-EXISTS" in err_csv.text
    assert "001090099902" not in err_csv.text and investor_cccd not in err_csv.text

    applied = client.post(
        f"/api/v1/import-runs/{run['id']}/apply",
        headers={**headers, "Idempotency-Key": "res-app-" + uuid4().hex[:12]},
        json={"expected_version": previewed["version"]},
    )
    assert applied.status_code == 200, applied.text
    done = applied.json()
    assert done["status"] == "APPLIED" and done["applied_rows"] == 4

    # Verify DB state: single deduplicated Person for investor across R-101 & R-102, co-owners, BillingAccounts, and Passport tenant!
    with case["database"].get_session() as session:
        inv_hash, _ = identity_digest(case["settings"].auth_secret(), case["tenant"].id, "CCCD", investor_cccd)
        investors = session.scalars(select(Person).where(Person.tenant_id == case["tenant"].id, Person.identity_hash == inv_hash)).all()
        assert len(investors) == 1
        inv = investors[0]
        assert inv.identity_suffix == "9901" and inv.nationality == "Viet Nam"

        r101_owners = session.scalars(select(UnitPersonRelationship).where(UnitPersonRelationship.unit_id == new_units["R-101"], UnitPersonRelationship.relationship_type == "owner")).all()
        assert len(r101_owners) == 1 and r101_owners[0].person_id == inv.id and r101_owners[0].ownership_ratio == Decimal("1.0000")

        r102_owners = session.scalars(select(UnitPersonRelationship).where(UnitPersonRelationship.unit_id == new_units["R-102"], UnitPersonRelationship.relationship_type == "owner")).all()
        assert len(r102_owners) == 2 and sum(o.ownership_ratio for o in r102_owners) == Decimal("1.0000")

        ba_101 = session.scalar(select(BillingAccount).where(BillingAccount.unit_id == new_units["R-101"]))
        ba_102 = session.scalar(select(BillingAccount).where(BillingAccount.unit_id == new_units["R-102"]))
        assert ba_101 is not None and ba_101.account_number == f"BA-{bcode}-R-101"
        assert ba_102 is not None and ba_102.account_number == f"BA-{bcode}-R-102"

        tenants = session.scalars(select(UnitPersonRelationship).where(UnitPersonRelationship.unit_id == case["unit"].id, UnitPersonRelationship.relationship_type == "tenant")).all()
        assert len(tenants) == 1

    # 4. Second CSV links existing investor (by identity_hash) to R-104 without duplicating Person!
    csv_second = (
        "unit_number,full_name,relationship_type,phone,identity_type,identity_number\r\n"
        f"R-104,Le Minh Nha Dau Tu,owner,0901112233,CCCD,{investor_cccd}\r\n"
    ).encode("utf-8")
    up2 = client.post(
        "/api/v1/import-runs",
        params={"building_code": bcode, "mode": "ALL_OR_NOTHING", "target_kind": "RESIDENTS"},
        headers={**headers, "Idempotency-Key": "res-up2-" + uuid4().hex[:12], "Content-Type": "text/csv", "X-File-Name": "res2.csv"},
        content=csv_second,
    ).json()
    prev2 = client.post(
        f"/api/v1/import-runs/{up2['id']}/preview",
        headers={**headers, "Idempotency-Key": "res-prev2-" + uuid4().hex[:12]},
        json={
            "expected_version": up2["version"],
            "mapping": {
                "unit_number": "unit_number",
                "full_name": "full_name",
                "relationship_type": "relationship_type",
                "phone": "phone",
                "identity_type": "identity_type",
                "identity_number": "identity_number",
            },
        },
    ).json()
    assert prev2["valid_rows"] == 1 and prev2["warning_rows"] == 1 and prev2["error_rows"] == 0
    rows2 = client.get(f"/api/v1/import-runs/{up2['id']}/rows", headers=headers).json()["items"]
    assert rows2[0]["issues"][0]["code"] == "WARN-EXISTING-PERSON"
    app2 = client.post(
        f"/api/v1/import-runs/{up2['id']}/apply",
        headers={**headers, "Idempotency-Key": "res-app2-" + uuid4().hex[:12]},
        json={"expected_version": prev2["version"]},
    ).json()
    assert app2["status"] == "APPLIED" and app2["applied_rows"] == 1
    with case["database"].get_session() as session:
        inv_hash, _ = identity_digest(case["settings"].auth_secret(), case["tenant"].id, "CCCD", investor_cccd)
        assert session.scalar(select(func.count(Person.id)).where(Person.tenant_id == case["tenant"].id, Person.identity_hash == inv_hash)) == 1
        assert session.scalar(select(BillingAccount).where(BillingAccount.unit_id == new_units["R-104"])) is not None

    # 5. ALL_OR_NOTHING rejects batch cleanly when ownership sum is invalid (zero DB writes on R-103)
    csv_bad = (
        "unit_number,full_name,relationship_type,phone,ownership_ratio\r\n"
        "R-103,Bad Ratio Only,owner,0907778899,0.7000\r\n"
    ).encode("utf-8")
    up3 = client.post(
        "/api/v1/import-runs",
        params={"building_code": bcode, "mode": "ALL_OR_NOTHING", "target_kind": "RESIDENTS"},
        headers={**headers, "Idempotency-Key": "res-up3-" + uuid4().hex[:12], "Content-Type": "text/csv", "X-File-Name": "res3.csv"},
        content=csv_bad,
    ).json()
    prev3 = client.post(
        f"/api/v1/import-runs/{up3['id']}/preview",
        headers={**headers, "Idempotency-Key": "res-prev3-" + uuid4().hex[:12]},
        json={
            "expected_version": up3["version"],
            "mapping": {
                "unit_number": "unit_number",
                "full_name": "full_name",
                "relationship_type": "relationship_type",
                "phone": "phone",
                "ownership_ratio": "ownership_ratio",
            },
        },
    ).json()
    app3 = client.post(
        f"/api/v1/import-runs/{up3['id']}/apply",
        headers={**headers, "Idempotency-Key": "res-app3-" + uuid4().hex[:12]},
        json={"expected_version": prev3["version"]},
    ).json()
    assert app3["status"] == "FAILED" and app3["applied_rows"] == 0
    with case["database"].get_session() as session:
        assert session.scalar(select(func.count(UnitPersonRelationship.id)).where(UnitPersonRelationship.unit_id == new_units["R-103"])) == 0



def test_unit_for_reads_do_not_acquire_row_locks_and_normalized_fields_never_leak(controlled_case):
    from sqlalchemy import event

    case = controlled_case
    client = case["client"]
    headers = case["auth"]["checker"]
    unit_id = str(case["unit"].id)

    executed_sql: list[str] = []

    def capture(_conn, _cursor, statement, _parameters, _context, _executemany):
        executed_sql.append(statement)

    engine = case["database"].engine
    event.listen(engine, "before_cursor_execute", capture)
    try:
        for url, params in (
            ("/api/v1/portal/dossiers", {"unit_id": unit_id}),
            (f"/api/v1/portal/property/units/{unit_id}/history", None),
            ("/api/v1/portal/property/leases", {"unit_id": unit_id}),
        ):
            executed_sql.clear()
            res = client.get(url, params=params, headers=headers)
            assert res.status_code == 200, res.text
            assert not any("FOR UPDATE" in sql.upper() for sql in executed_sql), (url, executed_sql)
            if url.endswith("/history"):
                assert "unit_number_normalized" not in res.json()["unit"]
    finally:
        event.remove(engine, "before_cursor_execute", capture)

    # Privacy check: normalized search columns never leak on person API responses
    # (and a pure building-scoped CSKH account also never sees raw phone/email).
    from app.models.account import Account, AccountRole
    from auth_test_support import mint_session_token
    with case["database"].get_session() as session:
        cskh_only = Account(
            tenant_id=case["tenant"].id,
            username="cskh_priv_" + uuid4().hex[:8],
            full_name="CSKH Privacy Check",
            hashed_password="token-only-test-account",
        )
        session.add(cskh_only)
        session.flush()
        session.add(AccountRole(
            account_id=cskh_only.id,
            role="cskh",
            site_id=case["site"].id,
            building_id=case["building"].id,
        ))
        session.commit()
        cskh_only_id = cskh_only.id
    cskh_headers = {
        "Authorization": "Bearer " + mint_session_token(
            case["database"], cskh_only_id, case["settings"].auth_secret(),
            claims={"active_site_id": str(case["site"].id)},
        )
    }
    persons_masked = client.get("/api/v1/portal/property/persons", headers=cskh_headers)
    assert persons_masked.status_code == 200
    for item in persons_masked.json()["items"]:
        for forbidden in ("phone_normalized", "email_normalized", "full_name_normalized", "phone", "email"):
            assert forbidden not in item
    persons_admin = client.get("/api/v1/portal/property/persons", headers=headers)
    assert persons_admin.status_code == 200
    for item in persons_admin.json()["items"]:
        for forbidden in ("phone_normalized", "email_normalized", "full_name_normalized"):
            assert forbidden not in item


def test_normalized_phone_duplicates_recursive_person_family_and_bounded_endpoints(controlled_case):
    from datetime import date
    from app.models.property import PersonMerge
    from app.models.resident_portal import PortalDossier
    from app.services.property import person_family, resolve_canonical_persons

    case = controlled_case
    client = case["client"]
    headers = case["auth"]["checker"]
    tid = case["tenant"].id

    # 1. Phone duplicates detect 090... vs +84 90... via phone_normalized index
    with case["database"].get_session() as session:
        p_vn1 = Person(tenant_id=tid, full_name="  Nguyễn Văn   Bình ", phone="0909887766", phone_masked="***7766", email="Binh@Example.Invalid", email_masked="b***@example.invalid")
        p_vn2 = Person(tenant_id=tid, full_name="NGUYỄN VĂN BÌNH", phone="+84 90-988-7766", phone_masked="***7766", email="", email_masked="")
        # Multi-hop merge chain A -> B -> C and unrelated X -> Y
        pa = Person(tenant_id=tid, full_name="Chain A", phone_masked="***0001", email_masked="")
        pb = Person(tenant_id=tid, full_name="Chain B", phone_masked="***0002", email_masked="")
        pc = Person(tenant_id=tid, full_name="Chain C", phone_masked="***0003", email_masked="")
        px = Person(tenant_id=tid, full_name="Other X", phone_masked="***0004", email_masked="")
        py = Person(tenant_id=tid, full_name="Other Y", phone_masked="***0005", email_masked="")
        session.add_all([p_vn1, p_vn2, pa, pb, pc, px, py])
        session.flush()
        assert p_vn1.phone_normalized == "0909887766" and p_vn2.phone_normalized == "0909887766"
        assert p_vn1.full_name_normalized == "nguyễn văn bình" and p_vn2.full_name_normalized == "nguyễn văn bình"
        assert p_vn1.email_normalized == "binh@example.invalid"

        scope = dict(tenant_id=tid, site_id=case["site"].id, building_id=case["building"].id, unit_id=case["unit"].id, account_id=case["checker"].id)
        d1 = PortalDossier(**scope, person_id=pc.id, kind="PERSON_MERGE", title="M1", data={}, valid_from=date.today(), status="APPROVED")
        d2 = PortalDossier(**scope, person_id=pc.id, kind="PERSON_MERGE", title="M2", data={}, valid_from=date.today(), status="APPROVED")
        d3 = PortalDossier(**scope, person_id=py.id, kind="PERSON_MERGE", title="M3", data={}, valid_from=date.today(), status="APPROVED")
        session.add_all([d1, d2, d3])
        session.flush()
        session.add_all([
            PersonMerge(**scope, dossier_id=d1.id, source_person_id=pa.id, target_person_id=pb.id, evidence_reference="E1"),
            PersonMerge(**scope, dossier_id=d2.id, source_person_id=pb.id, target_person_id=pc.id, evidence_reference="E2"),
            PersonMerge(**scope, dossier_id=d3.id, source_person_id=px.id, target_person_id=py.id, evidence_reference="E3"),
        ])
        session.commit()
        chain_ids = {pa.id, pb.id, pc.id}
        assert person_family(session, tid, pa.id) == chain_ids
        assert person_family(session, tid, pb.id) == chain_ids
        assert person_family(session, tid, pc.id) == chain_ids
        assert px.id not in person_family(session, tid, pa.id)
        resolved = resolve_canonical_persons(session, tid, [pa.id, pb.id, pc.id, px.id])
        assert resolved == {pa.id: pc.id, pb.id: pc.id, pc.id: pc.id, px.id: py.id}

    dup_phone = client.get("/api/v1/portal/property/duplicates", params={"basis": "PHONE"}, headers=headers)
    assert dup_phone.status_code == 200
    assert any(item["basis"] == "PHONE_MATCH_REQUIRES_EVIDENCE" and item["name"].strip().lower().startswith("nguy") for item in dup_phone.json()["items"])

    # 2. Bounded /portal/property/buildings
    with case["database"].get_session() as session:
        for i in range(1, 6):
            session.add(Unit(building_id=case["building"].id, unit_number=f"BLD-{i:03d}", floor=1, area_m2=60.0, status="vacant"))
        session.commit()
    b_res = client.get(
        "/api/v1/portal/property/buildings",
        params={"building_id": str(case["building"].id), "unit_q": "BLD-", "unit_limit": 2},
        headers=headers,
    )
    assert b_res.status_code == 200
    b_body = b_res.json()
    assert len(b_body["units"]) == 2 and b_body["units_total"] == 5 and b_body["units_truncated"] is True

    # 3. Paginated /portal/control/accounts without N+1 (requires tenant-wide admin grant)
    from app.models.account import AccountRole
    with case["database"].get_session() as session:
        session.add(AccountRole(account_id=case["checker"].id, role="admin", site_id=None, building_id=None))
        session.commit()
    acc_res = client.get("/api/v1/portal/control/accounts", params={"page": 1, "page_size": 2}, headers=headers)
    assert acc_res.status_code == 200, acc_res.text
    acc_body = acc_res.json()
    assert acc_body["page"] == 1 and acc_body["page_size"] == 2 and acc_body["total"] >= 2
    assert len(acc_body["items"]) == 2
    assert all("roles" in item for item in acc_body["items"])


def test_bulk_resident_csv_resolves_merged_person_to_canonical_target(controlled_case):
    from datetime import date
    from app.models.property import PersonMerge
    from app.models.resident_portal import PortalDossier

    case = controlled_case
    client = case["client"]
    headers = case["auth"]["checker"]
    tid = case["tenant"].id
    merged_cccd = "001090088801"
    merged_hash, merged_suffix = identity_digest(case["settings"].auth_secret(), tid, "CCCD", merged_cccd)

    with case["database"].get_session() as session:
        u_target = Unit(building_id=case["building"].id, unit_number="M-501", floor=5, area_m2=75.0, status="vacant")
        p_source = Person(
            tenant_id=tid, full_name="Ho So Cu Da Gop", phone="0906667788", phone_masked="***7788",
            email_masked="", identity_type="CCCD", identity_hash=merged_hash, identity_suffix=merged_suffix,
        )
        p_canonical = Person(
            tenant_id=tid, full_name="Ho So Chinh Hien Hanh", phone="0906667799", phone_masked="***7799", email_masked="",
        )
        session.add_all([u_target, p_source, p_canonical])
        session.flush()
        scope = dict(tenant_id=tid, site_id=case["site"].id, building_id=case["building"].id, unit_id=case["unit"].id, account_id=case["checker"].id)
        d = PortalDossier(**scope, person_id=p_canonical.id, kind="PERSON_MERGE", title="Merge old", data={}, valid_from=date.today(), status="APPROVED")
        session.add(d)
        session.flush()
        session.add(PersonMerge(**scope, dossier_id=d.id, source_person_id=p_source.id, target_person_id=p_canonical.id, evidence_reference="E-MERGE"))
        session.commit()
        u_target_id, p_canonical_id, p_source_id = u_target.id, p_canonical.id, p_source.id

    csv_merge = (
        "unit_number,full_name,relationship_type,phone,identity_type,identity_number\r\n"
        f"M-501,Ho So Cu Da Gop,owner,0906667788,CCCD,{merged_cccd}\r\n"
    ).encode("utf-8")
    up = client.post(
        "/api/v1/import-runs",
        params={"building_code": case["building"].code, "mode": "PARTIAL", "target_kind": "RESIDENTS"},
        headers={**headers, "Idempotency-Key": "res-m-up-" + uuid4().hex[:12], "Content-Type": "text/csv", "X-File-Name": "merge.csv"},
        content=csv_merge,
    ).json()
    prev = client.post(
        f"/api/v1/import-runs/{up['id']}/preview",
        headers={**headers, "Idempotency-Key": "res-m-prev-" + uuid4().hex[:12]},
        json={
            "expected_version": up["version"],
            "mapping": {
                "unit_number": "unit_number",
                "full_name": "full_name",
                "relationship_type": "relationship_type",
                "phone": "phone",
                "identity_type": "identity_type",
                "identity_number": "identity_number",
            },
        },
    ).json()
    assert prev["valid_rows"] == 1 and prev["warning_rows"] == 1
    app_res = client.post(
        f"/api/v1/import-runs/{up['id']}/apply",
        headers={**headers, "Idempotency-Key": "res-m-app-" + uuid4().hex[:12]},
        json={"expected_version": prev["version"]},
    ).json()
    assert app_res["status"] == "APPLIED" and app_res["applied_rows"] == 1
    with case["database"].get_session() as session:
        rel = session.scalar(select(UnitPersonRelationship).where(UnitPersonRelationship.unit_id == u_target_id))
        assert rel is not None
        assert rel.person_id == p_canonical_id and rel.person_id != p_source_id



def test_unit_and_person_directory_filters_and_unit360_enrichment(controlled_case):
    from datetime import date, timedelta
    from app.models.account import Account, AccountRole
    from app.models.property import LeaseContract
    from app.models.resident_portal import PortalDossier
    from auth_test_support import mint_session_token

    case = controlled_case
    client = case["client"]
    headers = case["auth"]["checker"]
    tid = case["tenant"].id
    today = date.today()

    with case["database"].get_session() as session:
        u_empty = Unit(building_id=case["building"].id, unit_number="DIR-901", floor=9, area_m2=68.5, status="vacant")
        p_org = Person(
            tenant_id=tid, full_name="Cong Ty Directory Test", entity_type="ORGANIZATION",
            phone="02839991122", phone_masked="***1122", email="dir@org.invalid", email_masked="d***@org.invalid",
            identity_type="TAX_ID", identity_suffix="6789", residency_type="UNSPECIFIED",
        )
        p_temp = Person(
            tenant_id=tid, full_name="Nguyen Tam Tru Dir", entity_type="INDIVIDUAL",
            phone="0908111222", phone_masked="***1222", email_masked="", residency_type="TEMPORARY",
        )
        sec_acc = Account(
            tenant_id=tid, username="sec_dir_" + uuid4().hex[:8], full_name="Security Guard",
            hashed_password="token-only-test-account",
        )
        session.add_all([u_empty, p_org, p_temp, sec_acc])
        session.flush()
        session.add(AccountRole(account_id=sec_acc.id, role="security", site_id=case["site"].id, building_id=case["building"].id))
        session.add(UnitPersonRelationship(
            tenant_id=tid, site_id=case["site"].id, building_id=case["building"].id,
            unit_id=case["unit"].id, person_id=p_temp.id, relationship_type="tenant",
            valid_from=today - timedelta(days=5), valid_to=None,
        ))
        lease_dossier = PortalDossier(
            tenant_id=tid, site_id=case["site"].id, building_id=case["building"].id,
            unit_id=case["unit"].id, account_id=case["checker"].id, person_id=case["owner"].id,
            kind="LEASE", title="Active dir lease", data={}, valid_from=today - timedelta(days=5),
            valid_to=today + timedelta(days=180), status="APPROVED",
        )
        session.add(lease_dossier)
        session.flush()
        session.add(LeaseContract(
            tenant_id=tid, site_id=case["site"].id, building_id=case["building"].id,
            unit_id=case["unit"].id, account_id=case["checker"].id, dossier_id=lease_dossier.id,
            lessor_person_id=case["owner"].id, lessee_person_id=p_temp.id,
            reference="HD-DIR-2026", terms={}, valid_from=today - timedelta(days=5),
            valid_to=today + timedelta(days=180), status="ACTIVE",
        ))
        session.commit()
        u_empty_id, sec_id = u_empty.id, sec_acc.id

    sec_headers = {
        "Authorization": "Bearer " + mint_session_token(
            case["database"], sec_id, case["settings"].auth_secret(),
            claims={"active_site_id": str(case["site"].id)},
        )
    }

    # 1. Unit directory without `code`, with filters + batched summary
    no_owner = client.get(
        "/api/v1/units/search",
        params={"building_id": str(case["building"].id), "status": "VACANT", "floor": 9, "has_owner": "false", "include_summary": "true", "page_size": 25},
        headers=headers,
    )
    assert no_owner.status_code == 200, no_owner.text
    body = no_owner.json()
    assert body["total"] == 1 and len(body["items"]) == 1
    assert body["items"][0]["id"] == str(u_empty_id)
    assert body["items"][0]["active_owner_count"] == 0 and body["items"][0]["has_billing_account"] is False

    owned = client.get(
        "/api/v1/units/search",
        params={"building_id": str(case["building"].id), "has_owner": "true", "include_summary": "true", "page_size": 25},
        headers=headers,
    ).json()
    owned_row = next(item for item in owned["items"] if item["id"] == str(case["unit"].id))
    assert owned_row["active_owner_count"] >= 1 and owned_row["has_billing_account"] is True

    # Security role cannot probe has_owner/status and gets redacted summary
    assert client.get("/api/v1/units/search", params={"has_owner": "true"}, headers=sec_headers).status_code == 403
    assert client.get("/api/v1/units/search", params={"status": "VACANT"}, headers=sec_headers).status_code == 403
    sec_list = client.get("/api/v1/units/search", params={"include_summary": "true", "page_size": 10}, headers=sec_headers)
    assert sec_list.status_code == 200
    assert all(item["status"] is None and item["active_owner_count"] is None for item in sec_list.json()["items"])

    # 2. Enriched Unit 360 (lease + billing + operations) vs Security redaction
    u360 = client.get(f"/api/v1/units/{case['unit'].id}/360", headers=headers)
    assert u360.status_code == 200, u360.text
    u360_data = u360.json()
    assert u360_data["active_lease"]["reference"] == "HD-DIR-2026"
    assert u360_data["billing_summary"] is None  # admin does not receive finance summary (SoD)
    assert u360_data["operations_summary"]["active_vehicles_count"] == 0

    acct_360 = client.get(f"/api/v1/units/{case['unit'].id}/360", headers=case["auth"]["accountant"])
    assert acct_360.status_code == 200, acct_360.text
    assert acct_360.json()["billing_summary"]["account_number"] == case["billing_account"].account_number

    sec_360 = client.get(f"/api/v1/units/{case['unit'].id}/360", headers=sec_headers).json()
    assert sec_360["residents_visible"] is False
    assert sec_360["active_lease"] is None and sec_360["billing_summary"] is None and sec_360["operations_summary"] is None

    # 3. Person directory filters (entity_type, residency_type, has_unit, include_units)
    orgs = client.get(
        "/api/v1/portal/property/persons",
        params={"entity_type": "ORGANIZATION", "has_unit": "false", "include_units": "true"},
        headers=headers,
    )
    assert orgs.status_code == 200, orgs.text
    org_items = orgs.json()["items"]
    assert len(org_items) == 1 and org_items[0]["full_name"] == "Cong Ty Directory Test" and org_items[0]["units"] == []

    temps = client.get(
        "/api/v1/portal/property/persons",
        params={"residency_type": "TEMPORARY", "has_unit": "true", "include_units": "true"},
        headers=headers,
    ).json()["items"]
    assert any(item["full_name"] == "Nguyen Tam Tru Dir" and len(item["units"]) == 1 and item["units"][0]["unit_number"] == case["unit"].unit_number for item in temps)
