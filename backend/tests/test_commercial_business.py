"""PostgreSQL behavioral integration tests for the Commercial Business & Resident Amenity Ecosystem.

Covers all 6 mandatory behavioral verification groups from Implementation Plan v2.5 Section 7:
1. Counter invitation concurrency (`accept` vs `accept` and `REISSUE` vs `accept`) under canonical lock order.
2. Lease space/party mismatch rejection, same-entity rep change vs new-lessee `CommercialLedger.contract_id` isolation,
   fit-out deposit SoD (`commercial_manager` + `technical_lead` + `accountant` + `director`), and `max_staff_cards` quota lock.
3. `BUSINESS_LICENSE_EXPIRY` 30d/7d reminders + `JobEffect` deduplication, 2 permits expiring same day -> 1 `OPEN`
   `CommercialComplianceTask`, and `409 ERR-PERMIT-ALREADY-RENEWED` on stale `SUSPEND` after renewal verification.
4. Instant read-time directory compliance gate (expired between job runs, future `effective_from`, `REVOKE_LICENSE`,
   quarantined `CommercialDocument`, and uninterrupted visibility during `PENDING` early renewal).
5. Activity-based permits (`BEAUTY_SPA` non-invasive vs invasive `CLINIC`) and policy cutoff (`v1` -> `v2` at `APPROVE`
   returning `409 ERR-POLICY-VERSION-CHANGED` and rebasing to `WAITING_INFO` while preserving `VERIFIED` permits).
6. Atomic first household vote (`1 căn hộ = 1 phiếu`), duplicate same-unit block, `limited_access` & wrong-building blocks,
   and `"X căn hộ ủng hộ, mốc khảo sát 20 căn hộ"` progress label.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
import hashlib
import os
import secrets
from threading import Barrier
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.core.database import Database
from app.core.security import hash_password
from app.main import create_app
from app.models.account import Account, AccountRole
from app.models.auth_session import AuthSession
from app.models.building import Building
from app.models.commercial_business import (
    CommercialAmenityProposal,
    CommercialAmenityVote,
    CommercialBusiness,
    CommercialBusinessEvent,
    CommercialBusinessLicense,
    CommercialCategoryPolicy,
    CommercialComplianceTask,
    CommercialDocument,
    CommercialFitoutRequest,
    CommercialStaffCard,
)
from app.models.operational_control import AccountInvitation, ControlEvent, JobRun, JobSchedule, OperationsRecord
from app.models.person import Person, UnitPersonRelationship
from app.models.property import PropertyNode
from app.models.resident_portal import PortalDossier, ResidentDelegation
from app.models.sad_completion import JobEffect
from app.models.sad_extensions import CommercialLedger
from app.models.site import Site
from app.models.tenant import Tenant
from app.models.unit import Unit
from app.services.commercial_business import business_date
from app.services.r2 import utc_now
from auth_test_support import mint_session_token

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("GREENCITY_ISOLATED_SECURITY_TESTS") != "1",
        reason="Run scripts.test_isolated on disposable PostgreSQL cluster",
    ),
]

MINIMAL_PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


def _headers(token: str, *, idem: str | None = None) -> dict[str, str]:
    h = {"Authorization": f"Bearer {token}"}
    if idem:
        h["Idempotency-Key"] = idem
    return h


@pytest.fixture
def commercial_env():
    settings = Settings()
    assert settings.app_env == "test"
    assert settings.sqlalchemy_url().host == "127.0.0.1"
    database = Database(settings)
    connection = database.engine.connect()
    outer_tx = connection.begin()
    database.sessions = sessionmaker(
        bind=connection,
        expire_on_commit=False,
        join_transaction_mode="create_savepoint",
    )
    pwd = secrets.token_urlsafe(24)
    secret = settings.auth_secret()

    with database.get_session() as s:
        tenant = Tenant(name=f"Commercial Suite {uuid4().hex[:8]}")
        s.add(tenant)
        s.flush()
        site = Site(tenant_id=tenant.id, code="GC-CM", name="Commercial Test Site", address="Test")
        s.add(site)
        s.flush()
        b1 = Building(site_id=site.id, code="B1", name="Tower B1")
        b2 = Building(site_id=site.id, code="B2", name="Tower B2")
        s.add_all([b1, b2])
        s.flush()

        u1 = Unit(building_id=b1.id, unit_number="B1-101", floor=1, area_m2=75, status="occupied")
        u2 = Unit(building_id=b1.id, unit_number="B1-102", floor=1, area_m2=80, status="occupied")
        u3_b2 = Unit(building_id=b2.id, unit_number="B2-201", floor=2, area_m2=70, status="occupied")
        s.add_all([u1, u2, u3_b2])
        s.flush()

        def mk_staff(role_name: str, b_id: UUID | None = b1.id) -> Account:
            acc = Account(
                tenant_id=tenant.id,
                username=f"{role_name}_{uuid4().hex[:6]}",
                full_name=f"Staff {role_name}",
                hashed_password=hash_password(pwd),
                is_active=True,
            )
            s.add(acc)
            s.flush()
            s.add(AccountRole(account_id=acc.id, role=role_name, site_id=site.id, building_id=b_id))
            return acc

        admin = mk_staff("admin", None)
        director = mk_staff("director", b1.id)
        comm_mgr = mk_staff("commercial_manager", b1.id)
        tech_lead = mk_staff("technical_lead", b1.id)
        accountant = mk_staff("accountant", b1.id)
        security = mk_staff("security", b1.id)
        cskh = mk_staff("cskh", b1.id)

        def mk_resident(label: str) -> tuple[Person, Account]:
            p = Person(
                tenant_id=tenant.id,
                full_name=label,
                phone_masked="090***1111",
                email_masked="r***@example.invalid",
            )
            s.add(p)
            s.flush()
            acc = Account(
                tenant_id=tenant.id,
                username=f"res_{uuid4().hex[:6]}",
                full_name=label,
                person_id=p.id,
                hashed_password=hash_password(pwd),
                is_active=True,
            )
            s.add(acc)
            s.flush()
            s.add(AccountRole(account_id=acc.id, role="resident", site_id=site.id, building_id=None))
            return p, acc

        p_owner1, res_owner1 = mk_resident("Owner Unit 1")
        p_coowner1, res_coowner1 = mk_resident("CoOwner Unit 1")
        p_owner2, res_owner2 = mk_resident("Owner Unit 2")
        p_tenant2, res_tenant2 = mk_resident("Tenant Unit 2")
        p_limited2, res_limited2 = mk_resident("Limited Tenant Unit 2")
        p_delegate2, res_delegate2 = mk_resident("Delegate Unit 2")
        p_owner_b2, res_owner_b2 = mk_resident("Owner Building 2")

        today = business_date()
        s.add_all(
            [
                UnitPersonRelationship(
                    tenant_id=tenant.id,
                    site_id=site.id,
                    building_id=b1.id,
                    unit_id=u1.id,
                    person_id=p_owner1.id,
                    relationship_type="owner",
                    ownership_ratio=Decimal("0.5000"),
                    valid_from=date(2025, 1, 1),
                ),
                UnitPersonRelationship(
                    tenant_id=tenant.id,
                    site_id=site.id,
                    building_id=b1.id,
                    unit_id=u1.id,
                    person_id=p_coowner1.id,
                    relationship_type="owner",
                    ownership_ratio=Decimal("0.5000"),
                    valid_from=date(2025, 1, 1),
                ),
                UnitPersonRelationship(
                    tenant_id=tenant.id,
                    site_id=site.id,
                    building_id=b1.id,
                    unit_id=u2.id,
                    person_id=p_owner2.id,
                    relationship_type="owner",
                    ownership_ratio=Decimal("1.0000"),
                    valid_from=date(2025, 1, 1),
                ),
                UnitPersonRelationship(
                    tenant_id=tenant.id,
                    site_id=site.id,
                    building_id=b1.id,
                    unit_id=u2.id,
                    person_id=p_tenant2.id,
                    relationship_type="tenant",
                    valid_from=date(2025, 1, 1),
                    limited_access=False,
                ),
                UnitPersonRelationship(
                    tenant_id=tenant.id,
                    site_id=site.id,
                    building_id=b1.id,
                    unit_id=u2.id,
                    person_id=p_limited2.id,
                    relationship_type="tenant",
                    valid_from=date(2025, 1, 1),
                    limited_access=True,
                ),
                UnitPersonRelationship(
                    tenant_id=tenant.id,
                    site_id=site.id,
                    building_id=b2.id,
                    unit_id=u3_b2.id,
                    person_id=p_owner_b2.id,
                    relationship_type="owner",
                    ownership_ratio=Decimal("0.5000"),
                    valid_from=date(2025, 1, 1),
                ),
                # Multi-unit grant: res_owner1 also co-owns u3_b2 in Building B2 for building-mismatch test
                UnitPersonRelationship(
                    tenant_id=tenant.id,
                    site_id=site.id,
                    building_id=b2.id,
                    unit_id=u3_b2.id,
                    person_id=p_owner1.id,
                    relationship_type="owner",
                    ownership_ratio=Decimal("0.5000"),
                    valid_from=date(2025, 1, 1),
                ),
            ]
        )
        s.flush()

        del_dossier = PortalDossier(
            tenant_id=tenant.id,
            site_id=site.id,
            building_id=b1.id,
            unit_id=u2.id,
            account_id=res_owner2.id,
            person_id=p_owner2.id,
            kind="DELEGATION",
            title="Delegate requests on U2",
            data={},
            status="APPROVED",
            valid_from=today - timedelta(days=10),
            valid_to=today + timedelta(days=90),
        )
        s.add(del_dossier)
        s.flush()
        s.add(
            ResidentDelegation(
                tenant_id=tenant.id,
                site_id=site.id,
                building_id=b1.id,
                unit_id=u2.id,
                account_id=res_owner2.id,
                dossier_id=del_dossier.id,
                delegate_person_id=p_delegate2.id,
                permissions=["requests"],
                valid_from=today - timedelta(days=10),
                valid_to=today + timedelta(days=90),
            )
        )

        node_shop1 = PropertyNode(
            tenant_id=tenant.id,
            site_id=site.id,
            building_id=b1.id,
            account_id=comm_mgr.id,
            kind="COMMERCIAL_SPACE",
            code="SHOP-B1-01",
            name="Shophouse B1-01",
            status="ACTIVE",
            data={"area_m2": 120},
        )
        node_shop2 = PropertyNode(
            tenant_id=tenant.id,
            site_id=site.id,
            building_id=b1.id,
            account_id=comm_mgr.id,
            kind="COMMERCIAL_SPACE",
            code="SHOP-B1-02",
            name="Shophouse B1-02",
            status="ACTIVE",
            data={"area_m2": 100},
        )
        s.add_all([node_shop1, node_shop2])
        s.flush()
        s.commit()

    def tok(acc: Account) -> str:
        return mint_session_token(database, acc.id, secret, claims={"active_site_id": str(site.id)})

    app = create_app(settings=settings, database=database)
    try:
        with TestClient(app) as client:
            yield {
                "client": client,
                "db": database,
                "settings": settings,
                "secret": secret,
                "tenant": tenant,
                "site": site,
                "b1": b1,
                "b2": b2,
                "u1": u1,
                "u2": u2,
                "u3_b2": u3_b2,
                "node_shop1": node_shop1,
                "node_shop2": node_shop2,
                "admin": admin,
                "director": director,
                "comm_mgr": comm_mgr,
                "tech_lead": tech_lead,
                "accountant": accountant,
                "security": security,
                "cskh": cskh,
                "tok_admin": tok(admin),
                "tok_director": tok(director),
                "tok_comm": tok(comm_mgr),
                "tok_tech": tok(tech_lead),
                "tok_acc": tok(accountant),
                "tok_sec": tok(security),
                "tok_cskh": tok(cskh),
                "tok_res_u1_a": tok(res_owner1),
                "tok_res_u1_b": tok(res_coowner1),
                "tok_res_u2_owner": tok(res_owner2),
                "tok_res_u2_tenant": tok(res_tenant2),
                "tok_res_u2_limited": tok(res_limited2),
                "tok_res_u2_delegate": tok(res_delegate2),
                "tok_res_b2": tok(res_owner_b2),
            }
    finally:
        outer_tx.rollback()
        connection.close()
        database.close()


def _create_approved_lease(
    s,
    *,
    tenant_id: UUID,
    site_id: UUID,
    building_id: UUID,
    maker_id: UUID,
    checker_id: UUID,
    property_node_id: UUID,
    legal_reference: str,
    contract_number: str,
    rent_vnd: int = 30_000_000,
) -> tuple[OperationsRecord, CommercialLedger]:
    space_rec = OperationsRecord(
        tenant_id=tenant_id,
        site_id=site_id,
        building_id=building_id,
        account_id=maker_id,
        approved_by_id=checker_id,
        kind="COMMERCIAL_SPACE",
        title=f"Space {contract_number}",
        status="APPROVED",
        data={
            "property_node_id": str(property_node_id),
            "use_purpose": "Kinh doanh thương mại",
            "area_m2": "120.00",
            "asking_rent_vnd": rent_vnd,
            "operating_conditions": "Theo nội quy BQL",
            "evidence_reference": "REF-SPACE",
        },
    )
    s.add(space_rec)
    s.flush()

    agreement = {
        "space_id": str(space_rec.id),
        "party_kind": "ORGANIZATION",
        "party_name": f"Lessee {legal_reference}",
        "legal_reference": legal_reference,
        "contact": "0901234567",
        "purpose": "Kinh doanh",
        "operating_plan": "06:00-22:00",
        "starts_on": "2026-01-01",
        "ends_on": "2028-01-01",
        "rent_vnd": rent_vnd,
        "service_vnd": 3_000_000,
        "deposit_vnd": rent_vnd * 2,
        "evidence_reference": "REF-PROP",
    }
    lease_rec = OperationsRecord(
        tenant_id=tenant_id,
        site_id=site_id,
        building_id=building_id,
        account_id=maker_id,
        approved_by_id=checker_id,
        kind="COMMERCIAL_LEASE",
        title=f"Lease {contract_number}",
        status="APPROVED",
        data={
            "contract_number": contract_number,
            "rent_cycle": "MONTH",
            "agreement": agreement,
            "agreement_version": 1,
        },
    )
    s.add(lease_rec)
    s.flush()

    ledger_row = CommercialLedger(
        tenant_id=tenant_id,
        site_id=site_id,
        building_id=building_id,
        account_id=maker_id,
        contract_id=lease_rec.id,
        source_record_id=lease_rec.id,
        kind="RENT",
        starts_on=date(2026, 5, 1),
        ends_on=date(2026, 6, 1),
        due_on=date(2026, 5, 10),
        amount_vnd=rent_vnd,
        received_vnd=10_000_000,
        status="PARTIAL",
        snapshot={"contract_number": contract_number},
    )
    s.add(ledger_row)
    s.flush()
    return lease_rec, ledger_row


# ---------------------------------------------------------------------------
# Group 1: Counter Invitation Concurrency (`accept` vs `accept` & `REISSUE` vs `accept`)
# ---------------------------------------------------------------------------
def test_invitation_concurrency_and_reissue_vs_accept_race():
    settings = Settings()
    db = Database(settings)
    secret = settings.auth_secret()
    app = create_app(settings=settings, database=db)

    tenant_id = None
    created_account_ids: list[UUID] = []
    try:
        with db.get_session() as s:
            tenant = Tenant(name=f"Concurrent Invite {uuid4().hex[:8]}")
            s.add(tenant)
            s.flush()
            tenant_id = tenant.id
            site = Site(
                tenant_id=tenant.id,
                code=f"CC-{uuid4().hex[:5].upper()}",
                name="Concurrency Site",
                address="Test",
            )
            s.add(site)
            s.flush()
            bldg = Building(site_id=site.id, code="C1", name="Tower C1")
            s.add(bldg)
            s.flush()
            comm = Account(
                tenant_id=tenant.id,
                username=f"cm_race_{uuid4().hex[:6]}",
                full_name="Commercial Race",
                hashed_password=hash_password(secrets.token_urlsafe(24)),
                is_active=True,
            )
            s.add(comm)
            s.flush()
            created_account_ids.append(comm.id)
            s.add(AccountRole(account_id=comm.id, role="commercial_manager", site_id=site.id, building_id=bldg.id))

            node1 = PropertyNode(
                tenant_id=tenant.id,
                site_id=site.id,
                building_id=bldg.id,
                account_id=comm.id,
                kind="COMMERCIAL_SPACE",
                code="SHOP-C1-01",
                name="Shop C1-01",
                status="ACTIVE",
                data={},
            )
            node2 = PropertyNode(
                tenant_id=tenant.id,
                site_id=site.id,
                building_id=bldg.id,
                account_id=comm.id,
                kind="COMMERCIAL_SPACE",
                code="SHOP-C1-02",
                name="Shop C1-02",
                status="ACTIVE",
                data={},
            )
            s.add_all([node1, node2])
            s.commit()
            site_id, bldg_id, node1_id, node2_id, comm_id = site.id, bldg.id, node1.id, node2.id, comm.id

        tok_comm = mint_session_token(db, comm_id, secret, claims={"active_site_id": str(site_id)})

        with TestClient(app) as main_client:
            # Subcase 1A: 2 concurrent `accept_invitation` calls on the same counter code
            r_biz1 = main_client.post(
                "/api/v1/commercial/businesses",
                headers=_headers(tok_comm),
                json={
                    "building_id": str(bldg_id),
                    "property_node_id": str(node1_id),
                    "representative_name": "Rep Race 1",
                    "representative_phone": "0912345678",
                    "identity_type": "TAX_ID",
                    "identity_reference": "0101112223",
                    "brand_name": "Race Mart 1",
                    "legal_name": "Race Mart 1 Co",
                    "tax_code": "0101112223",
                    "category": "RETAIL",
                    "area_m2": "85.00",
                },
            )
            assert r_biz1.status_code == 201, r_biz1.text
            biz1_id = r_biz1.json()["id"]

            r_inv1 = main_client.post(
                f"/api/v1/commercial/businesses/{biz1_id}/invitations",
                headers=_headers(tok_comm),
                json={
                    "username": f"mer_race1_{uuid4().hex[:6]}",
                    "verification_reference": "FM-0404-RACE-1",
                },
            )
            assert r_inv1.status_code == 201, r_inv1.text
            inv1_id = r_inv1.json()["invitation"]["id"]
            created_account_ids.append(UUID(r_inv1.json()["invitation"]["target_account_id"]))
            raw_token1 = r_inv1.json()["activation_token"]

            barrier_1 = Barrier(2)

            def _accept_worker(pw_suffix: str):
                with TestClient(app) as worker_client:
                    barrier_1.wait(timeout=10)
                    return worker_client.post(
                        f"/api/v1/portal/invitations/{inv1_id}/accept",
                        json={"token": raw_token1, "password": f"StrongPass!2026#{pw_suffix}"},
                    )

            with ThreadPoolExecutor(max_workers=2) as pool:
                f1 = pool.submit(_accept_worker, "A")
                f2 = pool.submit(_accept_worker, "B")
                res1, res2 = f1.result(), f2.result()

            statuses = sorted([res1.status_code, res2.status_code])
            assert statuses == [200, 422], f"Expected [200, 422], got {[res1.status_code, res2.status_code]}"
            detail1 = main_client.get(f"/api/v1/commercial/businesses/{biz1_id}", headers=_headers(tok_comm)).json()
            assert detail1["owner_account_id"] == r_inv1.json()["invitation"]["target_account_id"]

            # Subcase 1B: Concurrent `REISSUE` vs `accept_invitation` -> zero deadlock under canonical lock order
            r_biz2 = main_client.post(
                "/api/v1/commercial/businesses",
                headers=_headers(tok_comm),
                json={
                    "building_id": str(bldg_id),
                    "property_node_id": str(node2_id),
                    "representative_name": "Rep Race 2",
                    "representative_phone": "0987654321",
                    "identity_type": "TAX_ID",
                    "identity_reference": "0104445556",
                    "brand_name": "Race Mart 2",
                    "legal_name": "Race Mart 2 Co",
                    "tax_code": "0104445556",
                    "category": "RETAIL",
                    "area_m2": "90.00",
                },
            )
            assert r_biz2.status_code == 201
            biz2_id = r_biz2.json()["id"]

            r_inv2 = main_client.post(
                f"/api/v1/commercial/businesses/{biz2_id}/invitations",
                headers=_headers(tok_comm),
                json={
                    "username": f"mer_race2_{uuid4().hex[:6]}",
                    "verification_reference": "FM-0404-RACE-2",
                },
            )
            assert r_inv2.status_code == 201
            inv2_data = r_inv2.json()
            inv2_id = inv2_data["invitation"]["id"]
            inv2_ver = inv2_data["invitation"]["version"]
            created_account_ids.append(UUID(inv2_data["invitation"]["target_account_id"]))
            old_token2 = inv2_data["activation_token"]

            barrier_2 = Barrier(2)

            def _reissue_worker():
                with TestClient(app) as wc:
                    barrier_2.wait(timeout=10)
                    return wc.post(
                        f"/api/v1/commercial/businesses/{biz2_id}/invitations/{inv2_id}/actions",
                        headers=_headers(tok_comm),
                        json={"action": "REISSUE", "expected_version": inv2_ver, "reason": "Cấp lại mã tại quầy"},
                    )

            def _accept_race_worker():
                with TestClient(app) as wc:
                    barrier_2.wait(timeout=10)
                    return wc.post(
                        f"/api/v1/portal/invitations/{inv2_id}/accept",
                        json={"token": old_token2, "password": "StrongPass!2026#Race2"},
                    )

            with ThreadPoolExecutor(max_workers=2) as pool:
                fr = pool.submit(_reissue_worker)
                fa = pool.submit(_accept_race_worker)
                r_reissue, r_accept = fr.result(), fa.result()

            assert 500 not in (r_reissue.status_code, r_accept.status_code)
            if r_accept.status_code == 200:
                # accept won first -> REISSUE must be blocked with 409 ERR-INVITATION-ALREADY-ACCEPTED
                assert r_reissue.status_code == 409
                assert r_reissue.json()["error"]["code"] == "ERR-INVITATION-ALREADY-ACCEPTED"
            else:
                # REISSUE won first -> old token rejected 422, new token succeeds 200!
                assert r_reissue.status_code == 200
                assert r_accept.status_code == 422
                new_token2 = r_reissue.json()["activation_token"]
                r_acc2 = main_client.post(
                    f"/api/v1/portal/invitations/{inv2_id}/accept",
                    json={"token": new_token2, "password": "StrongPass!2026#NewToken"},
                )
                assert r_acc2.status_code == 200, r_acc2.text

            detail2 = main_client.get(f"/api/v1/commercial/businesses/{biz2_id}", headers=_headers(tok_comm)).json()
            assert detail2["owner_account_id"] == inv2_data["invitation"]["target_account_id"]
    finally:
        # `audit_events` are append-only by DB trigger; isolated disposable PG cluster is destroyed after run.
        db.close()


# ---------------------------------------------------------------------------
# Group 2: Lease/Ledger Isolation, Rep Change vs New Lessee, Fit-out Deposit SoD & Card Quota
# ---------------------------------------------------------------------------
def test_lease_ledger_isolation_fitout_sod_and_staff_card_quota(commercial_env):
    c = commercial_env["client"]
    db = commercial_env["db"]
    secret = commercial_env["secret"]
    tenant = commercial_env["tenant"]
    site = commercial_env["site"]
    b1 = commercial_env["b1"]
    node1 = commercial_env["node_shop1"]
    node2 = commercial_env["node_shop2"]
    tok_comm = commercial_env["tok_comm"]
    tok_dir = commercial_env["tok_director"]
    tok_tech = commercial_env["tok_tech"]
    tok_acc = commercial_env["tok_acc"]
    tok_sec = commercial_env["tok_sec"]

    with db.get_session() as s:
        lease_a, ledger_a = _create_approved_lease(
            s,
            tenant_id=tenant.id,
            site_id=site.id,
            building_id=b1.id,
            maker_id=commercial_env["comm_mgr"].id,
            checker_id=commercial_env["director"].id,
            property_node_id=node1.id,
            legal_reference="0108880001",
            contract_number="HD-SHOP1-A",
            rent_vnd=45_000_000,
        )
        lease_other_space, _ = _create_approved_lease(
            s,
            tenant_id=tenant.id,
            site_id=site.id,
            building_id=b1.id,
            maker_id=commercial_env["comm_mgr"].id,
            checker_id=commercial_env["director"].id,
            property_node_id=node2.id,
            legal_reference="0108880001",
            contract_number="HD-SHOP2-X",
        )
        s.commit()
        lease_a_id, ledger_a_id, lease_other_id = lease_a.id, ledger_a.id, lease_other_space.id

    # 2A: Space mismatch -> 409 ERR-LEASE-SPACE-MISMATCH
    bad_space = c.post(
        "/api/v1/commercial/businesses",
        headers=_headers(tok_comm),
        json={
            "building_id": str(b1.id),
            "property_node_id": str(node1.id),
            "commercial_lease_id": str(lease_other_id),
            "representative_name": "Rep A",
            "representative_phone": "0911000111",
            "identity_reference": "0108880001",
            "brand_name": "Alpha Supermarket",
            "legal_name": "Alpha Co",
            "tax_code": "0108880001",
            "category": "SUPERMARKET",
            "area_m2": "120.00",
        },
    )
    assert bad_space.status_code == 409
    assert bad_space.json()["error"]["code"] == "ERR-LEASE-SPACE-MISMATCH"

    # 2A: Party mismatch -> 409 ERR-LEASE-PARTY-MISMATCH
    bad_party = c.post(
        "/api/v1/commercial/businesses",
        headers=_headers(tok_comm),
        json={
            "building_id": str(b1.id),
            "property_node_id": str(node1.id),
            "commercial_lease_id": str(lease_a_id),
            "representative_name": "Rep Wrong Tax",
            "representative_phone": "0911000111",
            "identity_reference": "9999999999",
            "brand_name": "Wrong Lessee",
            "legal_name": "Wrong Co",
            "tax_code": "9999999999",
            "category": "SUPERMARKET",
            "area_m2": "120.00",
        },
    )
    assert bad_party.status_code == 409
    assert bad_party.json()["error"]["code"] == "ERR-LEASE-PARTY-MISMATCH"

    # Valid creation + counter activation for Lessee A (`max_staff_cards=2`)
    ok_biz_a = c.post(
        "/api/v1/commercial/businesses",
        headers=_headers(tok_comm),
        json={
            "building_id": str(b1.id),
            "property_node_id": str(node1.id),
            "commercial_lease_id": str(lease_a_id),
            "representative_name": "Rep A1",
            "representative_phone": "0911000111",
            "identity_reference": "0108880001",
            "brand_name": "Alpha Market",
            "legal_name": "Alpha Retail JSC",
            "tax_code": "0108880001",
            "category": "RETAIL",
            "operation_profile": {"packaged_food_only": True},
            "area_m2": "120.00",
            "max_staff_cards": 2,
        },
    )
    assert ok_biz_a.status_code == 201, ok_biz_a.text
    biz_a = ok_biz_a.json()
    biz_a_id = biz_a["id"]

    inv_a1 = c.post(
        f"/api/v1/commercial/businesses/{biz_a_id}/invitations",
        headers=_headers(tok_comm),
        json={"username": f"mer_a1_{uuid4().hex[:5]}", "verification_reference": "FM-0404-A1"},
    ).json()
    r_acc_a1 = c.post(
        f"/api/v1/portal/invitations/{inv_a1['invitation']['id']}/accept",
        json={"token": inv_a1["activation_token"], "password": "StrongPass!2026#A1"},
    )
    assert r_acc_a1.status_code == 200, r_acc_a1.text
    tok_mer_a1 = mint_session_token(
        db,
        UUID(inv_a1["invitation"]["target_account_id"]),
        secret,
        claims={"active_site_id": str(site.id)},
    )

    # Merchant A1 reads own lease & CommercialLedger via contract_id
    ll_a1 = c.get(f"/api/v1/commercial/businesses/{biz_a_id}/lease-ledger", headers=_headers(tok_mer_a1))
    assert ll_a1.status_code == 200
    assert ll_a1.json()["lease"]["contract_number"] == "HD-SHOP1-A"
    assert [i["id"] for i in ll_a1.json()["ledger_items"]] == [str(ledger_a_id)]
    assert ll_a1.json()["totals"]["outstanding_vnd"] == 35_000_000

    # Upload isolated commercial document & verify cross-portal isolation
    up_doc = c.post(
        f"/api/v1/commercial/businesses/{biz_a_id}/documents?title=Giay%20DKKD&doc_category=PERMIT",
        headers={**_headers(tok_mer_a1), "Content-Type": "application/pdf", "X-File-Name": "dkkd.pdf"},
        content=MINIMAL_PDF,
    )
    assert up_doc.status_code == 201, up_doc.text
    doc_a_id = up_doc.json()["id"]
    # Resident cannot request signed-link for commercial document
    assert (
        c.get(
            f"/api/v1/commercial/documents/{doc_a_id}/signed-link",
            headers=_headers(commercial_env["tok_res_u1_a"]),
        ).status_code
        == 403
    )

    # 2C: Fit-out workflow + Accountant deposit confirmation SoD
    r_fit = c.post(
        f"/api/v1/commercial/businesses/{biz_a_id}/fitouts",
        headers=_headers(tok_mer_a1),
        json={
            "work_type": "FITOUT",
            "title": "Thi công quầy kệ & bảng hiệu Alpha",
            "scope_summary": "Lắp kệ siêu thị và đèn bảng hiệu mặt tiền",
            "contractor_name": "Nhà thầu Nội thất X",
            "contractor_contact": "0909888777",
            "starts_on": "2026-06-01",
            "ends_on": "2026-06-15",
            "deposit_required_vnd": 20_000_000,
            "document_ids": [doc_a_id],
        },
    )
    assert r_fit.status_code == 201, r_fit.text
    fit = r_fit.json()
    fit_id = fit["id"]

    # Director cannot approve before commercial + technical review
    r_premature = c.post(
        f"/api/v1/commercial/fitouts/{fit_id}/actions",
        headers=_headers(tok_dir),
        json={"action": "APPROVE", "expected_version": fit["version"], "reason": "Duyệt sớm"},
    )
    assert r_premature.status_code == 409
    assert r_premature.json()["error"]["code"] == "ERR-FITOUT-PREREQUISITES"

    fit = c.post(
        f"/api/v1/commercial/fitouts/{fit_id}/actions",
        headers=_headers(tok_comm),
        json={"action": "COMMERCIAL_REVIEW", "expected_version": fit["version"], "reason": "Đúng quy chuẩn bảng hiệu"},
    ).json()
    fit = c.post(
        f"/api/v1/commercial/fitouts/{fit_id}/actions",
        headers=_headers(tok_tech),
        json={"action": "TECH_APPROVE", "expected_version": fit["version"], "reason": "Đạt an toàn điện & Sprinkler"},
    ).json()

    # Director STILL blocked because Accountant has NOT confirmed deposit!
    r_no_dep = c.post(
        f"/api/v1/commercial/fitouts/{fit_id}/actions",
        headers=_headers(tok_dir),
        json={"action": "APPROVE", "expected_version": fit["version"], "reason": "Chưa thu cọc"},
    )
    assert r_no_dep.status_code == 409
    assert r_no_dep.json()["error"]["code"] == "ERR-FITOUT-DEPOSIT-REQUIRED"

    # Accountant confirms deposit -> Director approves -> Tech completes -> Accountant settles deposit
    fit = c.post(
        f"/api/v1/commercial/fitouts/{fit_id}/actions",
        headers=_headers(tok_acc),
        json={
            "action": "CONFIRM_DEPOSIT",
            "expected_version": fit["version"],
            "deposit_paid_vnd": 20_000_000,
            "deposit_reference": "UNC-FIT-001",
            "reason": "Đã nhận đủ 20tr cọc thi công",
        },
    ).json()
    fit = c.post(
        f"/api/v1/commercial/fitouts/{fit_id}/actions",
        headers=_headers(tok_dir),
        json={"action": "APPROVE", "expected_version": fit["version"], "reason": "Đủ điều kiện khởi công"},
    ).json()
    assert fit["status"] == "APPROVED"

    # Security can inspect approved fit-out schedule
    sec_fits = c.get("/api/v1/commercial/fitouts", headers=_headers(tok_sec)).json()["items"]
    assert any(f["id"] == fit_id for f in sec_fits)

    fit = c.post(
        f"/api/v1/commercial/fitouts/{fit_id}/actions",
        headers=_headers(tok_tech),
        json={"action": "COMPLETE", "expected_version": fit["version"], "reason": "Nghiệm thu hoàn công đạt"},
    ).json()
    fit = c.post(
        f"/api/v1/commercial/fitouts/{fit_id}/actions",
        headers=_headers(tok_acc),
        json={
            "action": "SETTLE_DEPOSIT",
            "expected_version": fit["version"],
            "deposit_refunded_vnd": 18_000_000,
            "deposit_deducted_vnd": 2_000_000,
            "deposit_reference": "PC-FIT-001",
            "reason": "Hoàn cọc sau khi trừ phí vệ sinh phế thải",
        },
    ).json()
    assert fit["status"] == "DEPOSIT_SETTLED"

    # 2D: Staff card quota (`max_staff_cards = 2`) under `SELECT ... FOR UPDATE`
    today = business_date()
    card_ids = []
    for i in range(3):
        rc = c.post(
            f"/api/v1/commercial/businesses/{biz_a_id}/staff-cards",
            headers=_headers(tok_mer_a1),
            json={
                "staff_full_name": f"Nhân viên Alpha {i+1}",
                "staff_role_title": "Thu ngân",
                "phone": f"090300011{i}",
                "identity_reference": f"00109900011{i}",
                "access_areas": ["LOBBY_G", "LOADING_BAY"],
                "valid_from": today.isoformat(),
                "valid_to": (today + timedelta(days=180)).isoformat(),
            },
        )
        assert rc.status_code == 201
        card_ids.append(rc.json())

    for i in range(2):
        r_ok = c.post(
            f"/api/v1/commercial/staff-cards/{card_ids[i]['id']}/actions",
            headers=_headers(tok_comm),
            json={"action": "APPROVE", "expected_version": card_ids[i]["version"], "reason": "Trong hạn mức"},
        )
        assert r_ok.status_code == 200

    # 3rd card blocked for commercial_manager due to max_staff_cards=2
    r_quota = c.post(
        f"/api/v1/commercial/staff-cards/{card_ids[2]['id']}/actions",
        headers=_headers(tok_comm),
        json={"action": "APPROVE", "expected_version": card_ids[2]["version"], "reason": "Vượt hạn mức"},
    )
    assert r_quota.status_code == 409
    assert r_quota.json()["error"]["code"] == "ERR-STAFF-CARD-QUOTA"

    # Director can override quota explicitly; Security can verify card by code
    r_override = c.post(
        f"/api/v1/commercial/staff-cards/{card_ids[2]['id']}/actions",
        headers=_headers(tok_dir),
        json={"action": "OVERRIDE_QUOTA_APPROVE", "expected_version": card_ids[2]["version"], "reason": "Duyệt ngoại lệ lễ"},
    )
    assert r_override.status_code == 200
    sec_lookup = c.get(
        f"/api/v1/commercial/staff-cards?q={card_ids[0]['card_code']}",
        headers=_headers(tok_sec),
    ).json()["items"]
    assert len(sec_lookup) == 1 and sec_lookup[0]["status"] == "ACTIVE"

    # 2B: Same-entity representative change vs New-lessee turnover isolation
    biz_cur = c.get(f"/api/v1/commercial/businesses/{biz_a_id}", headers=_headers(tok_comm)).json()
    # Reject changing tax_code in change-representative
    r_wrong_entity = c.post(
        f"/api/v1/commercial/businesses/{biz_a_id}/change-representative",
        headers=_headers(tok_dir),
        json={
            "expected_version": biz_cur["version"],
            "new_representative_name": "Other Company Rep",
            "new_representative_phone": "0912000222",
            "identity_type": "CCCD",
            "identity_reference": "001200009999",
            "new_username": f"other_{uuid4().hex[:5]}",
            "tax_code": "0109999999",
            "verification_reference": "FM-0404-BAD",
            "reason": "Đổi sang pháp nhân khác",
        },
    )
    assert r_wrong_entity.status_code == 409
    assert r_wrong_entity.json()["error"]["code"] == "ERR-NEW-LESSEE-REQUIRES-TURNOVER"

    # Valid same-entity representative change revokes A1 session and lets A2 read same entity's ledger
    r_rep = c.post(
        f"/api/v1/commercial/businesses/{biz_a_id}/change-representative",
        headers=_headers(tok_dir),
        json={
            "expected_version": biz_cur["version"],
            "new_representative_name": "Rep A2 Same Entity",
            "new_representative_phone": "0912000333",
            "identity_type": "CCCD",
            "identity_reference": "001200003333",
            "new_username": f"mer_a2_{uuid4().hex[:5]}",
            "verification_reference": "FM-0404-REP-A2",
            "reason": "Đổi cửa hàng trưởng cùng Công ty Alpha",
        },
    )
    assert r_rep.status_code == 200, r_rep.text
    # Old representative token is immediately invalidated (401)
    assert c.get("/api/v1/commercial/businesses", headers=_headers(tok_mer_a1)).status_code == 401

    rep_inv = r_rep.json()["invitation"]
    r_acc_a2 = c.post(
        f"/api/v1/portal/invitations/{rep_inv['id']}/accept",
        json={"token": r_rep.json()["activation_token"], "password": "StrongPass!2026#A2"},
    )
    assert r_acc_a2.status_code == 200, r_acc_a2.text
    tok_mer_a2 = mint_session_token(
        db,
        UUID(rep_inv["target_account_id"]),
        secret,
        claims={"active_site_id": str(site.id)},
    )
    assert c.get(f"/api/v1/commercial/businesses/{biz_a_id}/lease-ledger", headers=_headers(tok_mer_a2)).status_code == 200

    # Now close Business A and onboard New Lessee B on the SAME Shophouse node1 with Lease B
    biz_cur = c.get(f"/api/v1/commercial/businesses/{biz_a_id}", headers=_headers(tok_comm)).json()
    r_close = c.post(
        f"/api/v1/commercial/businesses/{biz_a_id}/actions",
        headers=_headers(tok_dir),
        json={"action": "CLOSE", "expected_version": biz_cur["version"], "reason": "Thanh lý bàn giao mặt bằng"},
    )
    assert r_close.status_code == 200

    with db.get_session() as s:
        lease_b, ledger_b = _create_approved_lease(
            s,
            tenant_id=tenant.id,
            site_id=site.id,
            building_id=b1.id,
            maker_id=commercial_env["comm_mgr"].id,
            checker_id=commercial_env["director"].id,
            property_node_id=node1.id,
            legal_reference="0107770002",
            contract_number="HD-SHOP1-B",
            rent_vnd=52_000_000,
        )
        s.commit()
        lease_b_id, ledger_b_id = lease_b.id, ledger_b.id

    biz_b = c.post(
        "/api/v1/commercial/businesses",
        headers=_headers(tok_comm),
        json={
            "building_id": str(b1.id),
            "property_node_id": str(node1.id),
            "commercial_lease_id": str(lease_b_id),
            "representative_name": "Rep Lessee B",
            "representative_phone": "0933000222",
            "identity_reference": "0107770002",
            "brand_name": "Beta Organic Mart",
            "legal_name": "Beta Organic Co",
            "tax_code": "0107770002",
            "category": "RETAIL",
            "area_m2": "120.00",
        },
    ).json()
    inv_b = c.post(
        f"/api/v1/commercial/businesses/{biz_b['id']}/invitations",
        headers=_headers(tok_comm),
        json={"username": f"mer_b_{uuid4().hex[:5]}", "verification_reference": "FM-0404-B1"},
    ).json()
    r_acc_b = c.post(
        f"/api/v1/portal/invitations/{inv_b['invitation']['id']}/accept",
        json={"token": inv_b["activation_token"], "password": "StrongPass!2026#B1"},
    )
    assert r_acc_b.status_code == 200, r_acc_b.text
    tok_mer_b = mint_session_token(
        db,
        UUID(inv_b["invitation"]["target_account_id"]),
        secret,
        claims={"active_site_id": str(site.id)},
    )

    # New Lessee B sees ONLY Lease B / Ledger B and gets 404 on Business A & Document A!
    ll_b = c.get(f"/api/v1/commercial/businesses/{biz_b['id']}/lease-ledger", headers=_headers(tok_mer_b)).json()
    assert [i["id"] for i in ll_b["ledger_items"]] == [str(ledger_b_id)]
    assert str(ledger_a_id) not in [i["id"] for i in ll_b["ledger_items"]]
    assert c.get(f"/api/v1/commercial/businesses/{biz_a_id}/lease-ledger", headers=_headers(tok_mer_b)).status_code == 404
    assert c.get(f"/api/v1/commercial/documents/{doc_a_id}/signed-link", headers=_headers(tok_mer_b)).status_code == 404


# ---------------------------------------------------------------------------
# Group 3 & 4: Read-Time Directory Compliance Gate, 30d/7d Reminders,
# 2-Permits-Same-Day -> 1 Compliance Task, and Stale `SUSPEND` Guard
# ---------------------------------------------------------------------------
def test_read_time_directory_gate_expiry_job_and_stale_suspend_guard(commercial_env):
    c = commercial_env["client"]
    db = commercial_env["db"]
    b1 = commercial_env["b1"]
    node1 = commercial_env["node_shop1"]
    tok_comm = commercial_env["tok_comm"]
    tok_dir = commercial_env["tok_director"]
    tok_tech = commercial_env["tok_tech"]
    tok_res = commercial_env["tok_res_u1_a"]
    today = business_date()

    # Create F&B business requiring BUSINESS_REGISTRATION + FOOD_SAFETY_CERT + FIRE_SAFETY_DOSSIER + tech review
    biz = c.post(
        "/api/v1/commercial/businesses",
        headers=_headers(tok_comm),
        json={
            "building_id": str(b1.id),
            "property_node_id": str(node1.id),
            "representative_name": "Chef Minh",
            "representative_phone": "0944111222",
            "identity_reference": "0105556667",
            "brand_name": "Bếp Xanh Bistro",
            "legal_name": "Công ty TNHH Ẩm thực Bếp Xanh",
            "tax_code": "0105556667",
            "category": "FNB",
            "operation_profile": {"has_heat_cooking": True},
            "resident_perk": "Giảm 10% hóa đơn bữa sáng cho cư dân tòa B1",
            "operating_hours": {"daily": "06:30-21:30"},
            "area_m2": "110.00",
        },
    ).json()
    biz_id = biz["id"]
    assert set(biz["required_permits_snapshot"]) == {
        "BUSINESS_REGISTRATION",
        "FOOD_SAFETY_CERT",
        "FIRE_SAFETY_DOSSIER",
    }

    # Upload backing documents for each permit (P1-2 requires evidence before VERIFY)
    doc_reg = c.post(
        f"/api/v1/commercial/businesses/{biz_id}/documents?title=Giay%20DKKD&doc_category=PERMIT",
        headers={**_headers(tok_comm), "Content-Type": "application/pdf", "X-File-Name": "dkkd.pdf"},
        content=MINIMAL_PDF,
    ).json()
    doc_food = c.post(
        f"/api/v1/commercial/businesses/{biz_id}/documents?title=Giay%20ATTP&doc_category=PERMIT",
        headers={**_headers(tok_comm), "Content-Type": "application/pdf", "X-File-Name": "attp.pdf"},
        content=MINIMAL_PDF,
    ).json()
    doc_fire = c.post(
        f"/api/v1/commercial/businesses/{biz_id}/documents?title=Ho%20so%20PCCC&doc_category=PERMIT",
        headers={**_headers(tok_comm), "Content-Type": "application/pdf", "X-File-Name": "pccc.pdf"},
        content=MINIMAL_PDF,
    ).json()

    # Create & VERIFY all 3 required permits (FOOD_SAFETY_CERT due in 25d -> 30d reminder; FIRE due in 5d -> 7d reminder)
    lic_reg = c.post(
        f"/api/v1/commercial/businesses/{biz_id}/licenses",
        headers=_headers(tok_comm),
        json={
            "license_type": "BUSINESS_REGISTRATION",
            "license_number": "0105556667",
            "issuing_authority": "Sở Tài chính",
            "issued_on": "2025-01-01",
            "effective_from": "2025-01-01",
            "expires_on": None,
            "commercial_document_id": doc_reg["id"],
        },
    ).json()
    lic_food = c.post(
        f"/api/v1/commercial/businesses/{biz_id}/licenses",
        headers=_headers(tok_comm),
        json={
            "license_type": "FOOD_SAFETY_CERT",
            "license_number": "ATTP-2026-01",
            "issuing_authority": "Chi cục ATTP",
            "issued_on": "2025-06-01",
            "effective_from": "2025-06-01",
            "expires_on": (today + timedelta(days=25)).isoformat(),
            "commercial_document_id": doc_food["id"],
        },
    ).json()
    lic_fire = c.post(
        f"/api/v1/commercial/businesses/{biz_id}/licenses",
        headers=_headers(tok_comm),
        json={
            "license_type": "FIRE_SAFETY_DOSSIER",
            "license_number": "PCCC-2026-01",
            "issuing_authority": "Công an PCCC",
            "issued_on": "2025-06-01",
            "effective_from": "2025-06-01",
            "expires_on": (today + timedelta(days=5)).isoformat(),
            "commercial_document_id": doc_fire["id"],
        },
    ).json()

    for lic in (lic_reg, lic_food, lic_fire):
        r_v = c.post(
            f"/api/v1/commercial/licenses/{lic['id']}/actions",
            headers=_headers(tok_dir),
            json={"action": "VERIFY", "expected_version": lic["version"], "reason": "Đối chiếu bản gốc đạt"},
        )
        assert r_v.status_code == 200, r_v.text

    # Submit -> Commercial Review -> Tech Approve -> Director Independent Approve -> ACTIVE
    biz = c.post(
        f"/api/v1/commercial/businesses/{biz_id}/actions",
        headers=_headers(tok_comm),
        json={"action": "SUBMIT", "expected_version": biz["version"], "reason": "Nộp hồ sơ"},
    ).json()
    biz = c.post(
        f"/api/v1/commercial/businesses/{biz_id}/actions",
        headers=_headers(tok_comm),
        json={"action": "COMMERCIAL_REVIEW", "expected_version": biz["version"], "reason": "Đủ giấy phép"},
    ).json()
    biz = c.post(
        f"/api/v1/commercial/businesses/{biz_id}/actions",
        headers=_headers(tok_tech),
        json={"action": "TECH_APPROVE", "expected_version": biz["version"], "reason": "Đạt bẫy mỡ & hút khói"},
    ).json()
    biz = c.post(
        f"/api/v1/commercial/businesses/{biz_id}/actions",
        headers=_headers(tok_dir),
        json={"action": "APPROVE", "expected_version": biz["version"], "reason": "Phê duyệt đưa vào hoạt động"},
    ).json()
    assert biz["status"] == "ACTIVE"

    # 4A: Resident sees business in directory with verified_badge=True and zero private fields
    dir_items = c.get("/api/v1/resident/businesses", headers=_headers(tok_res)).json()["items"]
    hit = next((x for x in dir_items if x["id"] == biz_id), None)
    assert hit is not None
    assert hit["verified_badge"] is True
    assert "tax_code" not in hit and "commercial_lease_id" not in hit

    # 4B: Submitting an early PENDING renewal does NOT hide the business while current permit is valid
    pending_ren = c.post(
        f"/api/v1/commercial/businesses/{biz_id}/licenses",
        headers=_headers(tok_comm),
        json={
            "license_type": "FIRE_SAFETY_DOSSIER",
            "license_number": "PCCC-2027-RENEW",
            "issuing_authority": "Công an PCCC",
            "issued_on": today.isoformat(),
            "effective_from": (today + timedelta(days=5)).isoformat(),
            "expires_on": (today + timedelta(days=370)).isoformat(),
            "commercial_document_id": doc_fire["id"],
            "replaces_license_id": lic_fire["id"],
        },
    )
    assert pending_ren.status_code == 201
    dir_items_during_pending = c.get("/api/v1/resident/businesses", headers=_headers(tok_res)).json()["items"]
    assert any(x["id"] == biz_id for x in dir_items_during_pending)

    # 3A: Run BUSINESS_LICENSE_EXPIRY job -> sends 30d reminder for FOOD and 7d reminder for FIRE once!
    r_sched = c.post(
        "/api/v1/portal/control/jobs",
        headers=_headers(tok_dir, idem=f"job-{uuid4().hex}"),
        json={
            "building_id": str(b1.id),
            "name": "Quét hạn giấy phép thương mại B1",
            "kind": "BUSINESS_LICENSE_EXPIRY",
            "interval_minutes": 60,
            "next_run_at": (utc_now() - timedelta(minutes=5)).isoformat(),
        },
    )
    assert r_sched.status_code == 201, r_sched.text
    sched = r_sched.json()

    r_run1 = c.post(
        f"/api/v1/portal/control/jobs/{sched['id']}/actions",
        headers=_headers(tok_dir, idem=f"run1-{uuid4().hex}"),
        json={"action": "RUN", "expected_version": sched["version"], "reason": "Chạy quét nhắc hạn"},
    )
    assert r_run1.status_code == 200, r_run1.text
    subtypes_1 = {it["subtype"] for it in r_run1.json()["result"]["items"]}
    assert {"EXPIRING_30D", "EXPIRING_7D"}.issubset(subtypes_1)

    # 4D: Quarantining the backing document IMMEDIATELY hides business from resident directory & blocks signed-link
    docs_now = c.get(f"/api/v1/commercial/businesses/{biz_id}", headers=_headers(tok_comm)).json()["documents"]
    doc_cur = next(d for d in docs_now if d["id"] == doc_fire["id"])
    r_quar = c.post(
        f"/api/v1/commercial/documents/{doc_fire['id']}/actions",
        headers=_headers(tok_comm),
        json={"action": "QUARANTINE", "expected_version": doc_cur["version"], "reason": "Nghi ngờ tệp scan lỗi"},
    )
    assert r_quar.status_code == 200
    assert c.get(f"/api/v1/commercial/documents/{doc_fire['id']}/signed-link", headers=_headers(tok_comm)).status_code == 423
    assert all(x["id"] != biz_id for x in c.get("/api/v1/resident/businesses", headers=_headers(tok_res)).json()["items"])
    assert c.get(f"/api/v1/resident/businesses/{biz_id}", headers=_headers(tok_res)).status_code == 404

    # Unquarantine by Director restores immediate directory visibility
    r_unquar = c.post(
        f"/api/v1/commercial/documents/{doc_fire['id']}/actions",
        headers=_headers(tok_dir),
        json={"action": "UNQUARANTINE", "expected_version": r_quar.json()["version"], "reason": "Đã kiểm tra an toàn"},
    )
    assert r_unquar.status_code == 200
    assert any(x["id"] == biz_id for x in c.get("/api/v1/resident/businesses", headers=_headers(tok_res)).json()["items"])

    # 4C: Future `effective_from > today` on a permit hides business immediately
    with db.get_session() as s:
        l_food_row = s.get(CommercialBusinessLicense, UUID(lic_food["id"]))
        l_food_row.effective_from = today + timedelta(days=2)
        s.commit()
    assert all(x["id"] != biz_id for x in c.get("/api/v1/resident/businesses", headers=_headers(tok_res)).json()["items"])

    # 4C & 3B: Set BOTH FOOD_SAFETY_CERT and FIRE_SAFETY_DOSSIER to expire yesterday (mid-interval BEFORE job runs!)
    yesterday = today - timedelta(days=1)
    with db.get_session() as s:
        for lid in (lic_food["id"], lic_fire["id"]):
            lr = s.get(CommercialBusinessLicense, UUID(lid))
            lr.issued_on = date(2025, 1, 1)
            lr.effective_from = date(2025, 1, 1)
            lr.expires_on = yesterday
            lr.verification_status = "VERIFIED"
        # Also move job next_run_at due so we can run the sweep
        js = s.get(JobSchedule, UUID(sched["id"]))
        js.next_run_at = utc_now() - timedelta(minutes=2)
        js_ver = js.version
        s.commit()

    # Even BEFORE job runs (`verification_status` still 'VERIFIED', `status` still 'ACTIVE'), directory hides it!
    assert all(x["id"] != biz_id for x in c.get("/api/v1/resident/businesses", headers=_headers(tok_res)).json()["items"])

    # Now run BUSINESS_LICENSE_EXPIRY -> 2 permits expired same day must produce ONLY ONE OPEN compliance task!
    r_run2 = c.post(
        f"/api/v1/portal/control/jobs/{sched['id']}/actions",
        headers=_headers(tok_dir, idem=f"run2-{uuid4().hex}"),
        json={"action": "RUN", "expected_version": js_ver, "reason": "Quét giấy phép quá hạn"},
    )
    assert r_run2.status_code == 200, r_run2.text
    open_tasks = [
        t
        for t in c.get("/api/v1/commercial/compliance-tasks?status=OPEN", headers=_headers(tok_dir)).json()["items"]
        if t["business_id"] == biz_id
    ]
    assert len(open_tasks) == 1
    task = open_tasks[0]
    assert set(task["trigger_license_ids"]) == {lic_food["id"], lic_fire["id"]}

    # 3C: Suppose renewals are verified BEFORE Director clicks SUSPEND on stale screen -> 409 ERR-PERMIT-ALREADY-RENEWED!
    # First verify both renewals (note: auto_resolve marks task RESOLVED_RENEWED; we also test direct SUSPEND on business!)
    ren_food = c.post(
        f"/api/v1/commercial/businesses/{biz_id}/licenses",
        headers=_headers(tok_comm),
        json={
            "license_type": "FOOD_SAFETY_CERT",
            "license_number": "ATTP-2027-RENEW",
            "issuing_authority": "Chi cục ATTP",
            "issued_on": today.isoformat(),
            "effective_from": today.isoformat(),
            "expires_on": (today + timedelta(days=365)).isoformat(),
            "commercial_document_id": doc_food["id"],
            "replaces_license_id": lic_food["id"],
        },
    ).json()
    # Adjust pending_ren effective_from to today and verify both with independent checker
    assert (
        c.post(
            f"/api/v1/commercial/licenses/{ren_food['id']}/actions",
            headers=_headers(tok_dir),
            json={"action": "VERIFY", "expected_version": ren_food["version"], "reason": "Gia hạn ATTP hợp lệ"},
        ).status_code
        == 200
    )
    assert (
        c.post(
            f"/api/v1/commercial/licenses/{pending_ren.json()['id']}/actions",
            headers=_headers(tok_dir),
            json={
                "action": "VERIFY",
                "expected_version": pending_ren.json()["version"],
                "effective_from": today.isoformat(),
                "reason": "Gia hạn PCCC hợp lệ",
            },
        ).status_code
        == 200
    )

    biz_now = c.get(f"/api/v1/commercial/businesses/{biz_id}", headers=_headers(tok_dir)).json()
    r_stale_suspend = c.post(
        f"/api/v1/commercial/businesses/{biz_id}/actions",
        headers=_headers(tok_dir),
        json={
            "action": "SUSPEND",
            "expected_version": biz_now["version"],
            "reason_code": "EXPIRED_PERMIT",
            "reason": "Đình chỉ theo danh sách cũ",
        },
    )
    assert r_stale_suspend.status_code == 409
    assert r_stale_suspend.json()["error"]["code"] == "ERR-PERMIT-ALREADY-RENEWED"
    # And business is immediately back in the resident directory!
    assert any(x["id"] == biz_id for x in c.get("/api/v1/resident/businesses", headers=_headers(tok_res)).json()["items"])


# ---------------------------------------------------------------------------
# Group 5: Activity-Based Permits (Spa vs Invasive Clinic) & Policy Cutoff v1 -> v2
# ---------------------------------------------------------------------------
def test_activity_permits_and_policy_version_cutoff_on_approve(commercial_env):
    c = commercial_env["client"]
    b1 = commercial_env["b1"]
    node1 = commercial_env["node_shop1"]
    node2 = commercial_env["node_shop2"]
    tok_comm = commercial_env["tok_comm"]
    tok_dir = commercial_env["tok_director"]
    tok_tech = commercial_env["tok_tech"]
    today = business_date()

    # Create & approve BEAUTY_SPA policy v1
    p_v1 = c.post(
        "/api/v1/commercial/policies",
        headers=_headers(tok_comm),
        json={
            "building_id": str(b1.id),
            "category": "BEAUTY_SPA",
            "policy_version": 1,
            "effective_from": "2025-01-01",
            "legal_basis": "Nghị định 96/2023/NĐ-CP; Luật PCCC & CNCH 55/2024/QH15",
            "activity_permit_rules": {"base_permits": ["BUSINESS_REGISTRATION", "FIRE_SAFETY_DOSSIER"]},
        },
    ).json()
    p_v1 = c.post(
        f"/api/v1/commercial/policies/{p_v1['id']}/actions",
        headers=_headers(tok_dir),
        json={"action": "APPROVE", "expected_version": p_v1["version"], "reason": "Ban hành v1"},
    ).json()

    # Non-invasive Spa does NOT require MEDICAL_PRACTICE_LICENSE
    spa_non_inv = c.post(
        "/api/v1/commercial/businesses",
        headers=_headers(tok_comm),
        json={
            "building_id": str(b1.id),
            "property_node_id": str(node1.id),
            "representative_name": "Spa Owner",
            "representative_phone": "0977111222",
            "identity_reference": "0102223334",
            "brand_name": "Lotus Relax Spa",
            "legal_name": "Lotus Spa Co",
            "tax_code": "0102223334",
            "category": "BEAUTY_SPA",
            "operation_profile": {"has_invasive_procedure": False},
            "area_m2": "95.00",
        },
    ).json()
    assert "MEDICAL_PRACTICE_LICENSE" not in spa_non_inv["required_permits_snapshot"]

    # Invasive Aesthetic Clinic DOES require MEDICAL_PRACTICE_LICENSE + MEDICAL_WASTE_CONTRACT
    clinic_inv = c.post(
        "/api/v1/commercial/businesses",
        headers=_headers(tok_comm),
        json={
            "building_id": str(b1.id),
            "property_node_id": str(node2.id),
            "representative_name": "Dr Lan",
            "representative_phone": "0977333444",
            "identity_reference": "0102229999",
            "brand_name": "DermaMed Clinic",
            "legal_name": "DermaMed Co",
            "tax_code": "0102229999",
            "category": "BEAUTY_SPA",
            "operation_profile": {"has_invasive_procedure": True},
            "area_m2": "100.00",
        },
    ).json()
    assert {"MEDICAL_PRACTICE_LICENSE", "MEDICAL_WASTE_CONTRACT"}.issubset(
        set(clinic_inv["required_permits_snapshot"])
    )

    # Submit non-invasive Spa under v1, attach proof doc, verify its v1 permits via independent checker, pass commercial & tech review
    spa_id = spa_non_inv["id"]
    doc_spa = c.post(
        f"/api/v1/commercial/businesses/{spa_id}/documents?title=Ho%20so%20Spa&doc_category=PERMIT",
        headers={**_headers(tok_comm), "Content-Type": "application/pdf", "X-File-Name": "spa-permits.pdf"},
        content=MINIMAL_PDF,
    ).json()
    for ltype in ("BUSINESS_REGISTRATION", "FIRE_SAFETY_DOSSIER"):
        lic = c.post(
            f"/api/v1/commercial/businesses/{spa_id}/licenses",
            headers=_headers(tok_comm),
            json={
                "license_type": ltype,
                "license_number": f"{ltype}-01",
                "issuing_authority": "Cơ quan cấp phép",
                "issued_on": "2026-01-01",
                "effective_from": "2026-01-01",
                "expires_on": (today + timedelta(days=365)).isoformat(),
                "commercial_document_id": doc_spa["id"],
            },
        ).json()
        r_v = c.post(
            f"/api/v1/commercial/licenses/{lic['id']}/actions",
            headers=_headers(tok_dir),
            json={"action": "VERIFY", "expected_version": lic["version"], "reason": "Đạt v1"},
        )
        assert r_v.status_code == 200, r_v.text

    spa = c.post(
        f"/api/v1/commercial/businesses/{spa_id}/actions",
        headers=_headers(tok_comm),
        json={"action": "SUBMIT", "expected_version": spa_non_inv["version"], "reason": "Nộp theo v1"},
    ).json()
    assert spa["submitted_policy_id"] == p_v1["id"]
    spa = c.post(
        f"/api/v1/commercial/businesses/{spa_id}/actions",
        headers=_headers(tok_comm),
        json={"action": "COMMERCIAL_REVIEW", "expected_version": spa["version"], "reason": "Đạt v1"},
    ).json()
    spa = c.post(
        f"/api/v1/commercial/businesses/{spa_id}/actions",
        headers=_headers(tok_tech),
        json={"action": "TECH_APPROVE", "expected_version": spa["version"], "reason": "Đạt thông gió"},
    ).json()

    # Before Director approves, Policy v2 takes effect requiring ENVIRONMENTAL commitment
    p_v2 = c.post(
        "/api/v1/commercial/policies",
        headers=_headers(tok_comm),
        json={
            "building_id": str(b1.id),
            "category": "BEAUTY_SPA",
            "policy_version": 2,
            "effective_from": today.isoformat(),
            "legal_basis": "Cập nhật tiêu chuẩn môi trường v2",
            "activity_permit_rules": {
                "base_permits": ["BUSINESS_REGISTRATION", "FIRE_SAFETY_DOSSIER", "ENVIRONMENTAL"]
            },
        },
    ).json()
    p_v2 = c.post(
        f"/api/v1/commercial/policies/{p_v2['id']}/actions",
        headers=_headers(tok_dir),
        json={"action": "APPROVE", "expected_version": p_v2["version"], "reason": "Ban hành v2"},
    ).json()

    # Director clicks APPROVE -> 409 ERR-POLICY-VERSION-CHANGED, business rebased to WAITING_INFO preserving VERIFIED v1 permits!
    r_app_v1 = c.post(
        f"/api/v1/commercial/businesses/{spa_id}/actions",
        headers=_headers(tok_dir),
        json={"action": "APPROVE", "expected_version": spa["version"], "reason": "Duyệt hồ sơ"},
    )
    assert r_app_v1.status_code == 409
    assert r_app_v1.json()["error"]["code"] == "ERR-POLICY-VERSION-CHANGED"

    rebased = c.get(f"/api/v1/commercial/businesses/{spa_id}", headers=_headers(tok_comm)).json()
    assert rebased["status"] == "WAITING_INFO"
    assert "ENVIRONMENTAL" in rebased["required_permits_snapshot"]
    assert sum(1 for l in rebased["licenses"] if l["verification_status"] == "VERIFIED") == 2

    # Supplement ENVIRONMENTAL -> resubmit -> review -> Director APPROVE succeeds with applied_policy_id == v2
    lic_env = c.post(
        f"/api/v1/commercial/businesses/{spa_id}/licenses",
        headers=_headers(tok_comm),
        json={
            "license_type": "ENVIRONMENTAL",
            "license_number": "ENV-SPA-01",
            "issuing_authority": "UBND Phường",
            "issued_on": today.isoformat(),
            "effective_from": today.isoformat(),
            "expires_on": (today + timedelta(days=365)).isoformat(),
            "commercial_document_id": doc_spa["id"],
        },
    ).json()
    assert (
        c.post(
            f"/api/v1/commercial/licenses/{lic_env['id']}/actions",
            headers=_headers(tok_dir),
            json={"action": "VERIFY", "expected_version": lic_env["version"], "reason": "Đã bổ sung cam kết môi trường"},
        ).status_code
        == 200
    )
    rebased = c.post(
        f"/api/v1/commercial/businesses/{spa_id}/actions",
        headers=_headers(tok_comm),
        json={"action": "SUBMIT", "expected_version": rebased["version"], "reason": "Nộp lại theo v2"},
    ).json()
    rebased = c.post(
        f"/api/v1/commercial/businesses/{spa_id}/actions",
        headers=_headers(tok_comm),
        json={"action": "COMMERCIAL_REVIEW", "expected_version": rebased["version"], "reason": "Đủ 3 giấy phép v2"},
    ).json()
    approved_spa = c.post(
        f"/api/v1/commercial/businesses/{spa_id}/actions",
        headers=_headers(tok_dir),
        json={"action": "APPROVE", "expected_version": rebased["version"], "reason": "Duyệt theo v2"},
    )
    assert approved_spa.status_code == 200, approved_spa.text
    assert approved_spa.json()["status"] == "ACTIVE"
    assert approved_spa.json()["applied_policy_id"] == p_v2["id"]


# ---------------------------------------------------------------------------
# Group 6: Household Amenity Voting (`1 căn hộ = 1 phiếu`) & Unit/Building Guards
# ---------------------------------------------------------------------------
def test_household_amenity_voting_and_unit_permissions(commercial_env):
    c = commercial_env["client"]
    b1 = commercial_env["b1"]
    u1 = commercial_env["u1"]
    u2 = commercial_env["u2"]
    u3_b2 = commercial_env["u3_b2"]
    tok_u1_a = commercial_env["tok_res_u1_a"]
    tok_u1_b = commercial_env["tok_res_u1_b"]
    tok_u2_tenant = commercial_env["tok_res_u2_tenant"]
    tok_u2_limited = commercial_env["tok_res_u2_limited"]
    tok_u2_delegate = commercial_env["tok_res_u2_delegate"]
    tok_b2 = commercial_env["tok_res_b2"]

    # Create proposal for Building B1 from Unit 1 -> atomic first vote recorded in same transaction!
    r_prop = c.post(
        "/api/v1/resident/amenity-proposals",
        headers=_headers(tok_u1_a),
        json={
            "unit_id": str(u1.id),
            "target_building_id": str(b1.id),
            "category": "CLINIC",
            "title": "Đề xuất mở Nhà thuốc GPP mở cửa tới 22h tại Tòa B1",
            "description": "Các hộ gia đình có trẻ nhỏ tại Tòa B1 rất cần nhà thuốc đạt chuẩn GPP nội khu.",
            "preferred_hours_note": "07:00 - 22:00",
        },
    )
    assert r_prop.status_code == 201, r_prop.text
    prop = r_prop.json()
    prop_id = prop["id"]
    assert prop["supported_units_count"] == 1
    assert prop["viewer_unit_supported"] is True
    assert prop["progress_label"] == "1 căn hộ ủng hộ, mốc khảo sát 20 căn hộ"

    # Second account (`co-owner`) of the SAME Unit 1 cannot add a second vote (`409 ERR-UNIT-ALREADY-VOTED`)
    r_dup = c.post(
        f"/api/v1/resident/amenity-proposals/{prop_id}/votes",
        headers=_headers(tok_u1_b),
        json={"unit_id": str(u1.id)},
    )
    assert r_dup.status_code == 409
    assert r_dup.json()["error"]["code"] == "ERR-UNIT-ALREADY-VOTED"

    # Co-owner of Unit 1 withdrawing household vote brings count cleanly from 1 -> 0 (never negative/drifted!)
    r_with = c.post(
        f"/api/v1/resident/amenity-proposals/{prop_id}/votes/withdraw",
        headers=_headers(tok_u1_b),
        json={"unit_id": str(u1.id)},
    )
    assert r_with.status_code == 200
    assert r_with.json()["supported_units_count"] == 0
    assert r_with.json()["progress_label"] == "0 căn hộ ủng hộ, mốc khảo sát 20 căn hộ"

    # Re-cast Unit 1 vote -> 1
    r_recast = c.post(
        f"/api/v1/resident/amenity-proposals/{prop_id}/votes",
        headers=_headers(tok_u1_a),
        json={"unit_id": str(u1.id)},
    )
    assert r_recast.status_code == 200 and r_recast.json()["supported_units_count"] == 1

    # Limited-access tenant on Unit 2 is blocked (`403 ERR-AMENITY-VOTE-PERMISSION`)
    r_lim = c.post(
        f"/api/v1/resident/amenity-proposals/{prop_id}/votes",
        headers=_headers(tok_u2_limited),
        json={"unit_id": str(u2.id)},
    )
    assert r_lim.status_code == 403
    assert r_lim.json()["error"]["code"] == "ERR-AMENITY-VOTE-PERMISSION"

    # Authorized delegate on Unit 2 CAN vote -> count becomes 2 (`2 căn hộ ủng hộ, mốc khảo sát 20 căn hộ`)
    r_del = c.post(
        f"/api/v1/resident/amenity-proposals/{prop_id}/votes",
        headers=_headers(tok_u2_delegate),
        json={"unit_id": str(u2.id)},
    )
    assert r_del.status_code == 200
    assert r_del.json()["supported_units_count"] == 2
    assert r_del.json()["progress_label"] == "2 căn hộ ủng hộ, mốc khảo sát 20 căn hộ"

    # Unrestricted tenant on Unit 2 trying to vote again for Unit 2 is blocked (`1 căn hộ = 1 phiếu`)
    assert (
        c.post(
            f"/api/v1/resident/amenity-proposals/{prop_id}/votes",
            headers=_headers(tok_u2_tenant),
            json={"unit_id": str(u2.id)},
        ).status_code
        == 409
    )

    # Multi-unit owner (`tok_u1_a` also owns `u3_b2` in Building B2) trying to vote with `u3_b2` on B1 proposal is blocked (`403 ERR-AMENITY-BUILDING-MISMATCH`)
    r_wrong_bldg = c.post(
        f"/api/v1/resident/amenity-proposals/{prop_id}/votes",
        headers=_headers(tok_u1_a),
        json={"unit_id": str(u3_b2.id)},
    )
    assert r_wrong_bldg.status_code == 403
    assert r_wrong_bldg.json()["error"]["code"] == "ERR-AMENITY-BUILDING-MISMATCH"
    assert (
        c.post(
            f"/api/v1/resident/amenity-proposals/{prop_id}/votes",
            headers=_headers(tok_b2),
            json={"unit_id": str(u3_b2.id)},
        ).status_code
        == 403
    )


# ---------------------------------------------------------------------------
# Group 7 (Phase 4): Commercial AI Services Offline Continuity, RBAC & HITL Gate
# ---------------------------------------------------------------------------
def test_commercial_ai_services_offline_continuity_and_rbac(commercial_env):
    c = commercial_env["client"]
    db = commercial_env["db"]
    secret = commercial_env["secret"]
    site = commercial_env["site"]
    b1 = commercial_env["b1"]
    u1 = commercial_env["u1"]
    node1 = commercial_env["node_shop1"]
    tok_comm = commercial_env["tok_comm"]
    tok_dir = commercial_env["tok_director"]
    tok_res = commercial_env["tok_res_u1_a"]
    today = business_date()

    # Force local LLM/Vision client offline to prove HTTP 200 deterministic continuity!
    c.app.state.local_assistant_client = None
    c.app.state.settings.ai_translation_enabled = True
    c.app.state.settings.ai_workflow_agent_enabled = True
    c.app.state.settings.ai_stateful_graph_enabled = True
    c.app.state.settings.assistant_copilot_enabled = True
    c.app.state.settings.ai_community_summary_enabled = True

    biz = c.post(
        "/api/v1/commercial/businesses",
        headers=_headers(tok_comm),
        json={
            "building_id": str(b1.id),
            "property_node_id": str(node1.id),
            "representative_name": "Rep AI",
            "representative_phone": "0905111222",
            "identity_reference": "0106667778",
            "brand_name": "GreenCare Pharmacy",
            "legal_name": "GreenCare Pharma Co",
            "tax_code": "0106667778",
            "category": "CLINIC",
            "operation_profile": {"is_pharmacy": True},
            "resident_perk": "Giảm 10% thực phẩm chức năng cho cư dân Tòa B1",
            "operating_hours": {"daily": "00:00-23:59"},
            "area_m2": "80.00",
        },
    ).json()
    biz_id = biz["id"]

    inv = c.post(
        f"/api/v1/commercial/businesses/{biz_id}/invitations",
        headers=_headers(tok_comm),
        json={"username": f"mer_ai_{uuid4().hex[:5]}", "verification_reference": "FM-0404-AI"},
    ).json()
    assert (
        c.post(
            f"/api/v1/portal/invitations/{inv['invitation']['id']}/accept",
            json={"token": inv["activation_token"], "password": "StrongPass!2026#AI"},
        ).status_code
        == 200
    )
    tok_mer = mint_session_token(
        db,
        UUID(inv["invitation"]["target_account_id"]),
        secret,
        claims={"active_site_id": str(site.id)},
    )

    # AI-1: License preflight returns HTTP 200 UNAVAILABLE_MANUAL_REVIEW on PDF / offline Vision and NEVER sets VERIFIED
    doc = c.post(
        f"/api/v1/commercial/businesses/{biz_id}/documents?title=GPP&doc_category=PERMIT",
        headers={**_headers(tok_mer), "Content-Type": "application/pdf", "X-File-Name": "gpp.pdf"},
        content=MINIMAL_PDF,
    ).json()
    lic_gpp = c.post(
        f"/api/v1/commercial/businesses/{biz_id}/licenses",
        headers=_headers(tok_mer),
        json={
            "license_type": "PHARMACY_ELIGIBILITY_GPP",
            "license_number": "GPP-2026-88",
            "issuing_authority": "Sở Y tế",
            "issued_on": "2026-01-01",
            "effective_from": "2026-01-01",
            "expires_on": (today + timedelta(days=365)).isoformat(),
            "commercial_document_id": doc["id"],
        },
    ).json()
    r_pf = c.post(f"/api/v1/commercial/licenses/{lic_gpp['id']}/preflight", headers=_headers(tok_mer))
    assert r_pf.status_code == 200
    assert r_pf.json()["status"] == "UNAVAILABLE_MANUAL_REVIEW"
    assert r_pf.json()["verification_status"] == "PENDING"

    # AI-2: Business Copilot returns HTTP 200 with deterministic `mode="RULES"` when LLM is offline; blocked for merchant!
    assert c.post(f"/api/v1/commercial/businesses/{biz_id}/ai-copilot", headers=_headers(tok_mer)).status_code == 403
    r_cop = c.post(f"/api/v1/commercial/businesses/{biz_id}/ai-copilot", headers=_headers(tok_comm))
    assert r_cop.status_code == 200
    assert r_cop.json()["mode"] == "RULES"
    assert r_cop.json()["ready_for_director_approval"] is False

    # Verify remaining permits (submitted by merchant with backing doc -> verified independently by commercial_manager)
    for ltype in biz["required_permits_snapshot"]:
        if ltype == "PHARMACY_ELIGIBILITY_GPP":
            lid, lver = lic_gpp["id"], lic_gpp["version"]
        else:
            created_l = c.post(
                f"/api/v1/commercial/businesses/{biz_id}/licenses",
                headers=_headers(tok_mer),
                json={
                    "license_type": ltype,
                    "license_number": f"{ltype}-AI",
                    "issuing_authority": "Cơ quan cấp phép",
                    "issued_on": "2026-01-01",
                    "effective_from": "2026-01-01",
                    "expires_on": (today + timedelta(days=365)).isoformat(),
                    "commercial_document_id": doc["id"],
                },
            ).json()
            lid, lver = created_l["id"], created_l["version"]
        r_v = c.post(
            f"/api/v1/commercial/licenses/{lid}/actions",
            headers=_headers(tok_comm),
            json={"action": "VERIFY", "expected_version": lver, "reason": "Đạt"},
        )
        assert r_v.status_code == 200, r_v.text

    biz = c.get(f"/api/v1/commercial/businesses/{biz_id}", headers=_headers(tok_comm)).json()
    biz = c.post(
        f"/api/v1/commercial/businesses/{biz_id}/actions",
        headers=_headers(tok_comm),
        json={"action": "SUBMIT", "expected_version": biz["version"], "reason": "Nộp"},
    ).json()
    biz = c.post(
        f"/api/v1/commercial/businesses/{biz_id}/actions",
        headers=_headers(tok_comm),
        json={"action": "COMMERCIAL_REVIEW", "expected_version": biz["version"], "reason": "Đạt"},
    ).json()
    if biz["technical_review_required"]:
        biz = c.post(
            f"/api/v1/commercial/businesses/{biz_id}/actions",
            headers=_headers(commercial_env["tok_tech"]),
            json={"action": "TECH_APPROVE", "expected_version": biz["version"], "reason": "Đạt"},
        ).json()
    biz = c.post(
        f"/api/v1/commercial/businesses/{biz_id}/actions",
        headers=_headers(tok_dir),
        json={"action": "APPROVE", "expected_version": biz["version"], "reason": "Duyệt"},
    ).json()
    assert biz["status"] == "ACTIVE"

    # AI-3: Resident contextual recommendations include compliant same-building store, then drop it immediately if expired!
    r_rec = c.get(f"/api/v1/resident/businesses/recommendations?unit_id={u1.id}", headers=_headers(tok_res))
    assert r_rec.status_code == 200
    assert any(it["id"] == biz_id for it in r_rec.json()["items"])

    # AI-5: Resident workflow CREATE_AMENITY_PROPOSAL -> pauses at AWAITING_APPROVAL -> resume APPROVE creates proposal + 1st vote!
    r_wf = c.post(
        "/api/v1/portal/assistant/workflow",
        headers=_headers(tok_res),
        json={
            "query": "Đề xuất mở thêm siêu thị thực phẩm tươi sống organic tại Tòa B1",
            "unit_id": str(u1.id),
        },
    )
    assert r_wf.status_code == 200, r_wf.text
    wf_body = r_wf.json()
    assert wf_body["checkpoint"]["status"] == "AWAITING_APPROVAL"
    assert wf_body["checkpoint"]["action_kind"] == "CREATE_AMENITY_PROPOSAL"

    r_res = c.post(
        "/api/v1/portal/assistant/workflow/resume",
        headers=_headers(tok_res, idem=f"idem-prop-{uuid4().hex[:8]}"),
        json={
            "conversation_id": wf_body["conversation_id"],
            "expected_version": wf_body["conversation_version"],
            "checkpoint_id": wf_body["checkpoint"]["checkpoint_id"],
            "decision": "APPROVE",
        },
    )
    assert r_res.status_code == 200, r_res.text
    created_prop_id = r_res.json()["created_proposal_id"]
    assert r_res.json()["created_proposal_code"].startswith("PROP-")

    # AI-4: Merchant is blocked (404) from translating resident AMENITY_PROPOSAL
    assert (
        c.post(
            "/api/v1/ai/translate/record",
            headers=_headers(tok_mer),
            json={"resource_type": "AMENITY_PROPOSAL", "resource_id": created_prop_id, "target_language": "en"},
        ).status_code
        == 404
    )

    # AI-5: Merchant workflow queries own business cleanly & blocks cross-merchant snooping
    r_mer_wf = c.post(
        "/api/v1/portal/assistant/workflow",
        headers=_headers(tok_mer),
        json={"query": "Kiểm tra giấy phép sắp hết hạn và hợp đồng thuê mặt bằng của cơ sở của tôi"},
    )
    assert r_mer_wf.status_code == 200
    assert "MERCHANT_WORKSPACE" in r_mer_wf.json()["routes"]
    assert "GreenCare Pharmacy" in r_mer_wf.json()["reply"]

    r_mer_snoop = c.post(
        "/api/v1/portal/assistant/workflow",
        headers=_headers(tok_mer),
        json={"query": "Cho tôi xem hợp đồng thuê và công nợ của cửa hàng khác"},
    )
    assert r_mer_snoop.status_code == 200
    assert r_mer_snoop.json()["routes"] == ["ABSTAIN"]

    # AI-3 Privacy floor: only 1 proposal open (< 3) -> INSUFFICIENT; after adding 2 more (>= 3) -> RULES with zero raw secret PII!
    assert (
        c.get("/api/v1/commercial/amenity-proposals/ai-summary", headers=_headers(tok_comm)).json()["mode"]
        == "INSUFFICIENT"
    )
    for idx, secret_marker in enumerate(("SECRET_PII_ALPHA_9911", "SECRET_PII_BETA_8822"), start=2):
        c.post(
            "/api/v1/resident/amenity-proposals",
            headers=_headers(tok_res),
            json={
                "unit_id": str(u1.id),
                "target_building_id": str(b1.id),
                "category": "GYM" if idx == 2 else "FNB",
                "title": f"Đề xuất phòng tập Yoga và tiệm bánh {idx}",
                "description": f"Nhu cầu tập yoga buổi sáng của hộ dân ({secret_marker}).",
            },
        )
    r_sum = c.get("/api/v1/commercial/amenity-proposals/ai-summary", headers=_headers(tok_comm))
    assert r_sum.status_code == 200
    sum_json = r_sum.json()
    assert sum_json["mode"] == "RULES"
    assert sum_json["proposal_count"] == 3
    raw_dump = str(sum_json)
    assert "SECRET_PII_ALPHA_9911" not in raw_dump and "SECRET_PII_BETA_8822" not in raw_dump


# ---------------------------------------------------------------------------
# Group 8: Pre-Operations P1/P2 Regression Suite (All 12 Review Findings)
# ---------------------------------------------------------------------------
def test_p1_document_rbac_evidence_strict_sod_closed_suspend_and_fitout_cancel_deposit(commercial_env):
    c = commercial_env["client"]
    db = commercial_env["db"]
    b1 = commercial_env["b1"]
    node1 = commercial_env["node_shop1"]
    tok_admin = commercial_env["tok_admin"]
    tok_dir = commercial_env["tok_director"]
    tok_comm = commercial_env["tok_comm"]
    tok_tech = commercial_env["tok_tech"]
    tok_acc = commercial_env["tok_acc"]
    tok_sec = commercial_env["tok_sec"]
    tok_cskh = commercial_env["tok_cskh"]
    today = business_date()

    # Create FNB business
    biz = c.post(
        "/api/v1/commercial/businesses",
        headers=_headers(tok_comm),
        json={
            "building_id": str(b1.id),
            "property_node_id": str(node1.id),
            "representative_name": "Rep Review",
            "representative_phone": "0912333444",
            "identity_reference": "0103334445",
            "brand_name": "Review Coffee",
            "legal_name": "Review Coffee Co",
            "tax_code": "0103334445",
            "category": "RETAIL",
            "operation_profile": {"packaged_food_only": False},
            "area_m2": "65.00",
        },
    ).json()
    biz_id = biz["id"]

    # Upload 4 distinct document categories to test P1-1 strict role-category matrix
    docs = {}
    for cat in ("PERMIT", "COUNTER_MEMO", "FITOUT_DRAWING", "LEASE_SUPPORT"):
        r_up = c.post(
            f"/api/v1/commercial/businesses/{biz_id}/documents?title=Doc%20{cat}&doc_category={cat}",
            headers={**_headers(tok_comm), "Content-Type": "application/pdf", "X-File-Name": f"{cat.lower()}.pdf"},
            content=MINIMAL_PDF,
        )
        assert r_up.status_code == 201, r_up.text
        docs[cat] = r_up.json()

    # P1-1: cskh and security are completely blocked from listing & downloading commercial documents
    for tok_denied in (tok_cskh, tok_sec):
        assert c.get(f"/api/v1/commercial/businesses/{biz_id}/documents", headers=_headers(tok_denied)).status_code == 403
        assert c.get(f"/api/v1/commercial/documents/{docs['PERMIT']['id']}/signed-link", headers=_headers(tok_denied)).status_code == 403
        assert c.get(f"/api/v1/commercial/businesses/{biz_id}", headers=_headers(tok_denied)).json()["documents"] == []

    # P1-1: technical_lead sees ONLY PERMIT & FITOUT_DRAWING; blocked from COUNTER_MEMO & LEASE_SUPPORT
    tech_cats = {d["doc_category"] for d in c.get(f"/api/v1/commercial/businesses/{biz_id}/documents", headers=_headers(tok_tech)).json()["items"]}
    assert tech_cats == {"PERMIT", "FITOUT_DRAWING"}
    assert c.get(f"/api/v1/commercial/documents/{docs['FITOUT_DRAWING']['id']}/signed-link", headers=_headers(tok_tech)).status_code == 200
    assert c.get(f"/api/v1/commercial/documents/{docs['COUNTER_MEMO']['id']}/signed-link", headers=_headers(tok_tech)).status_code == 403
    assert c.get(f"/api/v1/commercial/documents/{docs['LEASE_SUPPORT']['id']}/signed-link", headers=_headers(tok_tech)).status_code == 403

    # P1-1: accountant sees ONLY LEASE_SUPPORT & FITOUT_DRAWING; blocked from PERMIT & COUNTER_MEMO
    acc_cats = {d["doc_category"] for d in c.get(f"/api/v1/commercial/businesses/{biz_id}/documents", headers=_headers(tok_acc)).json()["items"]}
    assert acc_cats == {"LEASE_SUPPORT", "FITOUT_DRAWING"}
    assert c.get(f"/api/v1/commercial/documents/{docs['LEASE_SUPPORT']['id']}/signed-link", headers=_headers(tok_acc)).status_code == 200
    assert c.get(f"/api/v1/commercial/documents/{docs['PERMIT']['id']}/signed-link", headers=_headers(tok_acc)).status_code == 403
    assert c.get(f"/api/v1/commercial/documents/{docs['COUNTER_MEMO']['id']}/signed-link", headers=_headers(tok_acc)).status_code == 403

    # P1-2: License WITHOUT commercial_document_id CANNOT be verified (409 ERR-DOCUMENT-EVIDENCE)
    lic_no_doc = c.post(
        f"/api/v1/commercial/businesses/{biz_id}/licenses",
        headers=_headers(tok_comm),
        json={
            "license_type": "BUSINESS_REGISTRATION",
            "license_number": "NO-DOC-01",
            "issuing_authority": "Sở Tài chính",
            "issued_on": "2025-01-01",
            "effective_from": "2025-01-01",
            "expires_on": (today + timedelta(days=365)).isoformat(),
        },
    ).json()
    r_no_doc = c.post(
        f"/api/v1/commercial/licenses/{lic_no_doc['id']}/actions",
        headers=_headers(tok_dir),
        json={"action": "VERIFY", "expected_version": lic_no_doc["version"], "reason": "Thử duyệt thiếu chứng từ"},
    )
    assert r_no_doc.status_code == 409
    assert r_no_doc.json()["error"]["code"] == "ERR-DOCUMENT-EVIDENCE"

    # P2-1 (round 3): System IT admin CANNOT create or verify commercial licenses (403 ERR-FORBIDDEN)
    assert (
        c.post(
            f"/api/v1/commercial/businesses/{biz_id}/licenses",
            headers=_headers(tok_admin),
            json={
                "license_type": "BUSINESS_REGISTRATION",
                "license_number": "ADMIN-BLOCK-01",
                "issuing_authority": "Sở Tài chính",
                "issued_on": "2025-01-01",
                "effective_from": "2025-01-01",
                "expires_on": (today + timedelta(days=365)).isoformat(),
                "commercial_document_id": docs["PERMIT"]["id"],
            },
        ).status_code
        == 403
    )

    # P1-3: License creator CANNOT self-verify (403 ERR-INDEPENDENT-CHECKER)
    lic_with_doc = c.post(
        f"/api/v1/commercial/businesses/{biz_id}/licenses",
        headers=_headers(tok_comm),
        json={
            "license_type": "BUSINESS_REGISTRATION",
            "license_number": "DOC-OK-01",
            "issuing_authority": "Sở Tài chính",
            "issued_on": "2025-01-01",
            "effective_from": "2025-01-01",
            "expires_on": (today + timedelta(days=365)).isoformat(),
            "commercial_document_id": docs["PERMIT"]["id"],
        },
    ).json()
    r_self_ver = c.post(
        f"/api/v1/commercial/licenses/{lic_with_doc['id']}/actions",
        headers=_headers(tok_comm),
        json={"action": "VERIFY", "expected_version": lic_with_doc["version"], "reason": "Tự xác minh"},
    )
    assert r_self_ver.status_code == 403
    assert r_self_ver.json()["error"]["code"] == "ERR-INDEPENDENT-CHECKER"

    # Admin also blocked from verifying licenses (P2-1)
    assert (
        c.post(
            f"/api/v1/commercial/licenses/{lic_with_doc['id']}/actions",
            headers=_headers(tok_admin),
            json={"action": "VERIFY", "expected_version": lic_with_doc["version"], "reason": "Admin xác minh"},
        ).status_code
        == 403
    )

    # Independent checker verifies the license cleanly
    assert (
        c.post(
            f"/api/v1/commercial/licenses/{lic_with_doc['id']}/actions",
            headers=_headers(tok_dir),
            json={"action": "VERIFY", "expected_version": lic_with_doc["version"], "reason": "Kiểm tra độc lập đạt"},
        ).status_code
        == 200
    )

    # P1-1 (round 2) & P2-1 (round 3): Admin CANNOT create OR approve policies (403 ERR-FORBIDDEN),
    # and Director who drafted a policy CANNOT self-approve (403 ERR-INDEPENDENT-CHECKER)!
    assert (
        c.post(
            "/api/v1/commercial/policies",
            headers=_headers(tok_admin),
            json={
                "building_id": str(b1.id),
                "category": "OTHER",
                "policy_version": 9,
                "effective_from": today.isoformat(),
                "legal_basis": "Quy chế nội bộ BQL v9",
            },
        ).status_code
        == 403
    )

    pol_comm = c.post(
        "/api/v1/commercial/policies",
        headers=_headers(tok_comm),
        json={
            "building_id": str(b1.id),
            "category": "OTHER",
            "policy_version": 9,
            "effective_from": today.isoformat(),
            "legal_basis": "Quy chế nội bộ BQL v9",
        },
    ).json()
    r_pol_admin = c.post(
        f"/api/v1/commercial/policies/{pol_comm['id']}/actions",
        headers=_headers(tok_admin),
        json={"action": "APPROVE", "expected_version": pol_comm["version"], "reason": "Admin duyệt thay"},
    )
    assert r_pol_admin.status_code == 403
    assert r_pol_admin.json()["error"]["code"] == "ERR-FORBIDDEN"

    pol_dir = c.post(
        "/api/v1/commercial/policies",
        headers=_headers(tok_dir),
        json={
            "building_id": str(b1.id),
            "category": "OTHER",
            "policy_version": 10,
            "effective_from": today.isoformat(),
            "legal_basis": "Quy chế nội bộ BQL v10",
        },
    ).json()
    r_pol_self = c.post(
        f"/api/v1/commercial/policies/{pol_dir['id']}/actions",
        headers=_headers(tok_dir),
        json={"action": "APPROVE", "expected_version": pol_dir["version"], "reason": "Giám đốc tự duyệt"},
    )
    assert r_pol_self.status_code == 403
    assert r_pol_self.json()["error"]["code"] == "ERR-INDEPENDENT-CHECKER"

    # P1-3: Director/Admin CANNOT execute TECH_APPROVE (strict technical_lead role separation)
    biz = c.post(
        f"/api/v1/commercial/businesses/{biz_id}/actions",
        headers=_headers(tok_comm),
        json={"action": "SUBMIT", "expected_version": biz["version"], "reason": "Nộp hồ sơ"},
    ).json()
    assert (
        c.post(
            f"/api/v1/commercial/businesses/{biz_id}/actions",
            headers=_headers(tok_dir),
            json={"action": "TECH_APPROVE", "expected_version": biz["version"], "reason": "Giám đốc duyệt thay kỹ thuật"},
        ).status_code
        == 403
    )
    assert (
        c.post(
            f"/api/v1/commercial/businesses/{biz_id}/actions",
            headers=_headers(tok_admin),
            json={"action": "TECH_APPROVE", "expected_version": biz["version"], "reason": "Admin duyệt thay kỹ thuật"},
        ).status_code
        == 403
    )

    # P1-1 (round 2): Admin CANNOT perform final business APPROVE (strict director-only!)
    biz = c.post(
        f"/api/v1/commercial/businesses/{biz_id}/actions",
        headers=_headers(tok_comm),
        json={"action": "COMMERCIAL_REVIEW", "expected_version": biz["version"], "reason": "Thẩm định thương mại"},
    ).json()
    r_admin_app = c.post(
        f"/api/v1/commercial/businesses/{biz_id}/actions",
        headers=_headers(tok_admin),
        json={"action": "APPROVE", "expected_version": biz["version"], "reason": "Admin duyệt thay Giám đốc"},
    )
    assert r_admin_app.status_code == 403
    assert r_admin_app.json()["error"]["code"] == "ERR-FORBIDDEN"

    # Independent Director approves -> ACTIVE
    biz = c.post(
        f"/api/v1/commercial/businesses/{biz_id}/actions",
        headers=_headers(tok_dir),
        json={"action": "APPROVE", "expected_version": biz["version"], "reason": "Giám đốc phê duyệt độc lập"},
    ).json()
    assert biz["status"] == "ACTIVE"

    # P1-7: Fit-out deposit SoD (Director/Admin blocked from CONFIRM_DEPOSIT) + CANCEL with paid deposit -> SETTLE_DEPOSIT
    fit = c.post(
        f"/api/v1/commercial/businesses/{biz_id}/fitouts",
        headers=_headers(tok_comm),
        json={
            "work_type": "SIGNAGE",
            "title": "Lắp bảng hiệu Review Coffee",
            "scope_summary": "Lắp bảng hiệu mặt tiền tiêu chuẩn",
            "contractor_name": "Nhà thầu Bảng hiệu Z",
            "contractor_contact": "0908111222",
            "starts_on": "2026-07-01",
            "ends_on": "2026-07-05",
            "deposit_required_vnd": 15_000_000,
            "document_ids": [docs["FITOUT_DRAWING"]["id"]],
        },
    ).json()
    assert (
        c.post(
            f"/api/v1/commercial/fitouts/{fit['id']}/actions",
            headers=_headers(tok_dir),
            json={"action": "CONFIRM_DEPOSIT", "expected_version": fit["version"], "deposit_paid_vnd": 15_000_000, "reason": "Giám đốc xác nhận thay kế toán"},
        ).status_code
        == 403
    )
    fit = c.post(
        f"/api/v1/commercial/fitouts/{fit['id']}/actions",
        headers=_headers(tok_acc),
        json={"action": "CONFIRM_DEPOSIT", "expected_version": fit["version"], "deposit_paid_vnd": 15_000_000, "deposit_reference": "UNC-CAN-01", "reason": "Đã thu cọc"},
    ).json()
    fit = c.post(
        f"/api/v1/commercial/fitouts/{fit['id']}/actions",
        headers=_headers(tok_comm),
        json={"action": "CANCEL", "expected_version": fit["version"], "reason": "Đơn vị kinh doanh hủy kế hoạch thi công"},
    ).json()
    assert fit["status"] == "CANCELLED"
    assert fit["deposit_paid_vnd"] == 15_000_000

    # Accountant MUST be able to settle & refund the paid deposit on a CANCELLED fit-out!
    fit = c.post(
        f"/api/v1/commercial/fitouts/{fit['id']}/actions",
        headers=_headers(tok_acc),
        json={
            "action": "SETTLE_DEPOSIT",
            "expected_version": fit["version"],
            "deposit_refunded_vnd": 15_000_000,
            "deposit_deducted_vnd": 0,
            "deposit_reference": "PC-HOAN-01",
            "reason": "Hoàn trả 100% tiền cọc do hủy thi công trước khởi công",
        },
    ).json()
    assert fit["status"] == "DEPOSIT_SETTLED"
    assert fit["deposit_refunded_vnd"] == 15_000_000

    # P1-5: Closing a business auto-cancels open compliance tasks AND direct SUSPEND_BUSINESS on CLOSED business is rejected (409)!
    with db.get_session() as s:
        task_open = CommercialComplianceTask(
            tenant_id=commercial_env["tenant"].id,
            site_id=commercial_env["site"].id,
            building_id=b1.id,
            account_id=commercial_env["comm_mgr"].id,
            business_id=UUID(biz_id),
            kind="SUSPEND_EXPIRED_PERMIT",
            trigger_date=today,
            trigger_license_ids=[lic_with_doc["id"]],
            assigned_role="director",
            due_at=utc_now() + timedelta(hours=24),
            status="OPEN",
        )
        s.add(task_open)
        s.commit()
        task_open_id = task_open.id

    biz_now = c.get(f"/api/v1/commercial/businesses/{biz_id}", headers=_headers(tok_dir)).json()
    closed = c.post(
        f"/api/v1/commercial/businesses/{biz_id}/actions",
        headers=_headers(tok_dir),
        json={"action": "CLOSE", "expected_version": biz_now["version"], "reason": "Thanh lý đóng cơ sở"},
    ).json()
    assert closed["status"] == "CLOSED"

    with db.get_session() as s:
        assert s.get(CommercialComplianceTask, task_open_id).status == "CANCELLED"
        # Simulate a stale/orphaned OPEN compliance task referencing the CLOSED business -> SUSPEND_BUSINESS must fail 409!
        orphan_task = CommercialComplianceTask(
            tenant_id=commercial_env["tenant"].id,
            site_id=commercial_env["site"].id,
            building_id=b1.id,
            account_id=commercial_env["comm_mgr"].id,
            business_id=UUID(biz_id),
            kind="REVIEW_QUARANTINED_PERMIT",
            trigger_date=today,
            trigger_license_ids=[lic_with_doc["id"]],
            assigned_role="director",
            due_at=utc_now() + timedelta(hours=24),
            status="OPEN",
        )
        s.add(orphan_task)
        s.commit()
        orphan_id, orphan_ver = orphan_task.id, orphan_task.version

    r_resurrect = c.post(
        f"/api/v1/commercial/compliance-tasks/{orphan_id}/actions",
        headers=_headers(tok_dir),
        json={"action": "SUSPEND_BUSINESS", "expected_version": orphan_ver, "reason": "Thử đình chỉ cơ sở đã đóng"},
    )
    assert r_resurrect.status_code == 409
    assert r_resurrect.json()["error"]["code"] == "ERR-STATE-TRANSITION"
    assert c.get(f"/api/v1/commercial/businesses/{biz_id}", headers=_headers(tok_dir)).json()["status"] == "CLOSED"


def test_p2_idempotency_vote_withdraw_guard_and_non_contiguous_renewal_reminders(commercial_env):
    c = commercial_env["client"]
    db = commercial_env["db"]
    b1 = commercial_env["b1"]
    u2 = commercial_env["u2"]
    node1 = commercial_env["node_shop1"]
    tok_dir = commercial_env["tok_director"]
    tok_comm = commercial_env["tok_comm"]
    tok_u2_owner = commercial_env["tok_res_u2_owner"]
    tok_u2_tenant = commercial_env["tok_res_u2_tenant"]
    tok_u2_delegate = commercial_env["tok_res_u2_delegate"]
    today = business_date()

    # P2-2: Idempotency-Key deduplicates retried POST /commercial/businesses and rejects mismatched payload (409)
    idem_biz = f"biz-idem-{uuid4().hex[:12]}"
    biz_payload = {
        "building_id": str(b1.id),
        "property_node_id": str(node1.id),
        "representative_name": "Rep Idem",
        "representative_phone": "0912888999",
        "identity_reference": "0108889991",
        "brand_name": "Idem Bakery",
        "legal_name": "Idem Bakery Co",
        "tax_code": "0108889991",
        "category": "RETAIL",
        "area_m2": "55.00",
    }
    r1 = c.post("/api/v1/commercial/businesses", headers=_headers(tok_comm, idem=idem_biz), json=biz_payload)
    assert r1.status_code == 201, r1.text
    r2 = c.post("/api/v1/commercial/businesses", headers=_headers(tok_comm, idem=idem_biz), json=biz_payload)
    assert r2.status_code == 201, r2.text
    assert r2.json()["id"] == r1.json()["id"]
    r_mismatch = c.post(
        "/api/v1/commercial/businesses",
        headers=_headers(tok_comm, idem=idem_biz),
        json={**biz_payload, "brand_name": "Different Brand"},
    )
    assert r_mismatch.status_code == 409
    biz_id = r1.json()["id"]

    # P2-2: Document upload idempotency deduplicates file & DB row
    idem_doc = f"doc-idem-{uuid4().hex[:12]}"
    d1 = c.post(
        f"/api/v1/commercial/businesses/{biz_id}/documents?title=Giay%20phep&doc_category=PERMIT",
        headers={**_headers(tok_comm, idem=idem_doc), "Content-Type": "application/pdf", "X-File-Name": "permit.pdf"},
        content=MINIMAL_PDF,
    )
    d2 = c.post(
        f"/api/v1/commercial/businesses/{biz_id}/documents?title=Giay%20phep&doc_category=PERMIT",
        headers={**_headers(tok_comm, idem=idem_doc), "Content-Type": "application/pdf", "X-File-Name": "permit.pdf"},
        content=MINIMAL_PDF,
    )
    assert d1.status_code == 201 and d2.status_code == 201
    assert d1.json()["id"] == d2.json()["id"]
    doc_id = d1.json()["id"]

    # P2-3: Vote withdrawal permission check — tenant/delegate CANNOT withdraw another person's vote on same unit!
    idem_prop = f"prop-idem-{uuid4().hex[:12]}"
    prop_payload = {
        "unit_id": str(u2.id),
        "target_building_id": str(b1.id),
        "category": "RETAIL",
        "title": "Đề xuất mở Tiệm giặt là 24/7 tại Tòa B1",
        "description": "Cư dân tòa B1 cần dịch vụ giặt sấy nhanh trong khuôn viên.",
    }
    p1 = c.post("/api/v1/resident/amenity-proposals", headers=_headers(tok_u2_owner, idem=idem_prop), json=prop_payload)
    p2 = c.post("/api/v1/resident/amenity-proposals", headers=_headers(tok_u2_owner, idem=idem_prop), json=prop_payload)
    assert p1.status_code == 201 and p2.status_code == 201 and p1.json()["id"] == p2.json()["id"]
    prop_id = p1.json()["id"]

    # Tenant & delegate trying to withdraw owner's vote -> 403 ERR-VOTE-WITHDRAW-FORBIDDEN!
    for tok_other in (tok_u2_tenant, tok_u2_delegate):
        r_bad_w = c.post(
            f"/api/v1/resident/amenity-proposals/{prop_id}/votes/withdraw",
            headers=_headers(tok_other),
            json={"unit_id": str(u2.id)},
        )
        assert r_bad_w.status_code == 403
        assert r_bad_w.json()["error"]["code"] == "ERR-VOTE-WITHDRAW-FORBIDDEN"

    # Owner withdraws own vote -> Delegate casts vote -> Tenant still blocked from withdrawing Delegate's vote -> Owner CAN override!
    assert (
        c.post(
            f"/api/v1/resident/amenity-proposals/{prop_id}/votes/withdraw",
            headers=_headers(tok_u2_owner),
            json={"unit_id": str(u2.id)},
        ).status_code
        == 200
    )
    assert (
        c.post(
            f"/api/v1/resident/amenity-proposals/{prop_id}/votes",
            headers=_headers(tok_u2_delegate),
            json={"unit_id": str(u2.id)},
        ).status_code
        == 200
    )
    assert (
        c.post(
            f"/api/v1/resident/amenity-proposals/{prop_id}/votes/withdraw",
            headers=_headers(tok_u2_tenant),
            json={"unit_id": str(u2.id)},
        ).status_code
        == 403
    )
    assert (
        c.post(
            f"/api/v1/resident/amenity-proposals/{prop_id}/votes/withdraw",
            headers=_headers(tok_u2_owner),
            json={"unit_id": str(u2.id)},
        ).status_code
        == 200
    )

    # P2-4: Non-contiguous VERIFIED renewal (gap > 1 day) MUST NOT suppress EXPIRING_7D reminder!
    lic_old = c.post(
        f"/api/v1/commercial/businesses/{biz_id}/licenses",
        headers=_headers(tok_comm),
        json={
            "license_type": "BUSINESS_REGISTRATION",
            "license_number": "OLD-GAP-01",
            "issuing_authority": "Sở Tài chính",
            "issued_on": (today - timedelta(days=300)).isoformat(),
            "effective_from": (today - timedelta(days=300)).isoformat(),
            "expires_on": (today + timedelta(days=5)).isoformat(),
            "commercial_document_id": doc_id,
        },
    ).json()
    assert (
        c.post(
            f"/api/v1/commercial/licenses/{lic_old['id']}/actions",
            headers=_headers(tok_dir),
            json={"action": "VERIFY", "expected_version": lic_old["version"], "reason": "Xác minh bản cũ"},
        ).status_code
        == 200
    )
    # Renewal with a 5-day GAP (`effective_from = expires_on + 6 days`)
    lic_gapped = c.post(
        f"/api/v1/commercial/businesses/{biz_id}/licenses",
        headers=_headers(tok_comm),
        json={
            "license_type": "BUSINESS_REGISTRATION",
            "license_number": "GAP-RENEW-02",
            "issuing_authority": "Sở Tài chính",
            "issued_on": today.isoformat(),
            "effective_from": (today + timedelta(days=11)).isoformat(),
            "expires_on": (today + timedelta(days=375)).isoformat(),
            "commercial_document_id": doc_id,
            "replaces_license_id": lic_old["id"],
        },
    ).json()
    assert (
        c.post(
            f"/api/v1/commercial/licenses/{lic_gapped['id']}/actions",
            headers=_headers(tok_dir),
            json={"action": "VERIFY", "expected_version": lic_gapped["version"], "reason": "Xác minh bản có khoảng hở"},
        ).status_code
        == 200
    )

    sched = c.post(
        "/api/v1/portal/control/jobs",
        headers=_headers(tok_dir, idem=f"gap-job-{uuid4().hex}"),
        json={
            "building_id": str(b1.id),
            "name": "Quét kiểm tra khoảng hở gia hạn",
            "kind": "BUSINESS_LICENSE_EXPIRY",
            "interval_minutes": 60,
            "next_run_at": (utc_now() - timedelta(minutes=5)).isoformat(),
        },
    ).json()
    r_run = c.post(
        f"/api/v1/portal/control/jobs/{sched['id']}/actions",
        headers=_headers(tok_dir, idem=f"gap-run-{uuid4().hex}"),
        json={"action": "RUN", "expected_version": sched["version"], "reason": "Quét khoảng hở"},
    )
    assert r_run.status_code == 200, r_run.text
    items = r_run.json()["result"]["items"]
    assert any(it["source_id"] == lic_old["id"] and it["subtype"] == "EXPIRING_7D" for it in items)

    # Now add a contiguous renewal (`effective_from = expires_on + 1 day`) and verify reminders ARE suppressed on a fresh expiring permit
    lic_old2 = c.post(
        f"/api/v1/commercial/businesses/{biz_id}/licenses",
        headers=_headers(tok_comm),
        json={
            "license_type": "FIRE_SAFETY_DOSSIER",
            "license_number": "OLD-CONTIG-01",
            "issuing_authority": "Công an PCCC",
            "issued_on": (today - timedelta(days=300)).isoformat(),
            "effective_from": (today - timedelta(days=300)).isoformat(),
            "expires_on": (today + timedelta(days=5)).isoformat(),
            "commercial_document_id": doc_id,
        },
    ).json()
    assert (
        c.post(
            f"/api/v1/commercial/licenses/{lic_old2['id']}/actions",
            headers=_headers(tok_dir),
            json={"action": "VERIFY", "expected_version": lic_old2["version"], "reason": "Xác minh PCCC cũ"},
        ).status_code
        == 200
    )
    lic_contig = c.post(
        f"/api/v1/commercial/businesses/{biz_id}/licenses",
        headers=_headers(tok_comm),
        json={
            "license_type": "FIRE_SAFETY_DOSSIER",
            "license_number": "CONTIG-RENEW-02",
            "issuing_authority": "Công an PCCC",
            "issued_on": today.isoformat(),
            "effective_from": (today + timedelta(days=6)).isoformat(),
            "expires_on": (today + timedelta(days=370)).isoformat(),
            "commercial_document_id": doc_id,
            "replaces_license_id": lic_old2["id"],
        },
    ).json()
    assert (
        c.post(
            f"/api/v1/commercial/licenses/{lic_contig['id']}/actions",
            headers=_headers(tok_dir),
            json={"action": "VERIFY", "expected_version": lic_contig["version"], "reason": "Xác minh gia hạn nối tiếp"},
        ).status_code
        == 200
    )
    with db.get_session() as s:
        js = s.get(JobSchedule, UUID(sched["id"]))
        js.next_run_at = utc_now() - timedelta(minutes=2)
        js_ver = js.version
        s.commit()
    r_run2 = c.post(
        f"/api/v1/portal/control/jobs/{sched['id']}/actions",
        headers=_headers(tok_dir, idem=f"contig-run-{uuid4().hex}"),
        json={"action": "RUN", "expected_version": js_ver, "reason": "Quét nối tiếp"},
    )
    assert r_run2.status_code == 200, r_run2.text
    assert all(it["source_id"] != lic_old2["id"] for it in r_run2.json()["result"]["items"])


def test_p1_p2_real_pg_concurrency_lock_order_and_category_quota():
    """Real multi-threaded PostgreSQL test for P1-6 canonical lock order and P2-1 atomic max_active_count enforcement."""
    settings = Settings()
    db = Database(settings)
    secret = settings.auth_secret()
    app = create_app(settings=settings, database=db)
    today = business_date()

    try:
        with db.get_session() as s:
            tenant = Tenant(name=f"Quota Race {uuid4().hex[:8]}")
            s.add(tenant)
            s.flush()
            site = Site(tenant_id=tenant.id, code=f"QR-{uuid4().hex[:5].upper()}", name="Quota Site", address="Test")
            s.add(site)
            s.flush()
            bldg = Building(site_id=site.id, code="Q1", name="Tower Q1")
            s.add(bldg)
            s.flush()

            def _mk(role_name: str) -> Account:
                acc = Account(
                    tenant_id=tenant.id,
                    username=f"{role_name}_{uuid4().hex[:6]}",
                    full_name=f"Race {role_name}",
                    hashed_password=hash_password(secrets.token_urlsafe(24)),
                    is_active=True,
                )
                s.add(acc)
                s.flush()
                s.add(AccountRole(account_id=acc.id, role=role_name, site_id=site.id, building_id=bldg.id))
                return acc

            comm = _mk("commercial_manager")
            director = _mk("director")
            node1 = PropertyNode(
                tenant_id=tenant.id, site_id=site.id, building_id=bldg.id, account_id=comm.id,
                kind="COMMERCIAL_SPACE", code="SHOP-Q1-01", name="Shop Q1-01", status="ACTIVE", data={},
            )
            node2 = PropertyNode(
                tenant_id=tenant.id, site_id=site.id, building_id=bldg.id, account_id=comm.id,
                kind="COMMERCIAL_SPACE", code="SHOP-Q1-02", name="Shop Q1-02", status="ACTIVE", data={},
            )
            s.add_all([node1, node2])
            s.commit()
            site_id, bldg_id, node1_id, node2_id = site.id, bldg.id, node1.id, node2.id
            comm_id, dir_id = comm.id, director.id

        tok_comm = mint_session_token(db, comm_id, secret, claims={"active_site_id": str(site_id)})
        tok_dir = mint_session_token(db, dir_id, secret, claims={"active_site_id": str(site_id)})

        with TestClient(app) as main_client:
            # Approve RETAIL category policy with max_active_count = 1
            pol = main_client.post(
                "/api/v1/commercial/policies",
                headers=_headers(tok_comm),
                json={
                    "building_id": str(bldg_id),
                    "category": "RETAIL",
                    "policy_version": 1,
                    "effective_from": (today - timedelta(days=1)).isoformat(),
                    "legal_basis": "Quy hoạch mật độ ngành hàng Q1",
                    "max_active_count": 1,
                    "activity_permit_rules": {"base_permits": ["BUSINESS_REGISTRATION"]},
                },
            ).json()
            assert (
                main_client.post(
                    f"/api/v1/commercial/policies/{pol['id']}/actions",
                    headers=_headers(tok_dir),
                    json={"action": "APPROVE", "expected_version": pol["version"], "reason": "Ban hành hạn mức 1 cơ sở"},
                ).status_code
                == 200
            )

            # Prepare 2 fully-reviewed RETAIL businesses ready for Director APPROVE
            ready_bizzes = []
            for idx, nid in enumerate((node1_id, node2_id), start=1):
                b = main_client.post(
                    "/api/v1/commercial/businesses",
                    headers=_headers(tok_comm),
                    json={
                        "building_id": str(bldg_id),
                        "property_node_id": str(nid),
                        "representative_name": f"Rep Q{idx}",
                        "representative_phone": f"091100000{idx}",
                        "identity_reference": f"010100000{idx}",
                        "brand_name": f"Quota Shop {idx}",
                        "legal_name": f"Quota Shop {idx} Co",
                        "tax_code": f"010100000{idx}",
                        "category": "RETAIL",
                        "area_m2": "50.00",
                    },
                ).json()
                doc = main_client.post(
                    f"/api/v1/commercial/businesses/{b['id']}/documents?title=DKKD&doc_category=PERMIT",
                    headers={**_headers(tok_comm), "Content-Type": "application/pdf", "X-File-Name": f"q{idx}.pdf"},
                    content=MINIMAL_PDF,
                ).json()
                lic = main_client.post(
                    f"/api/v1/commercial/businesses/{b['id']}/licenses",
                    headers=_headers(tok_comm),
                    json={
                        "license_type": "BUSINESS_REGISTRATION",
                        "license_number": f"Q-DKKD-{idx}",
                        "issuing_authority": "Sở Tài chính",
                        "issued_on": "2026-01-01",
                        "effective_from": "2026-01-01",
                        "expires_on": (today + timedelta(days=365)).isoformat(),
                        "commercial_document_id": doc["id"],
                    },
                ).json()
                assert (
                    main_client.post(
                        f"/api/v1/commercial/licenses/{lic['id']}/actions",
                        headers=_headers(tok_dir),
                        json={"action": "VERIFY", "expected_version": lic["version"], "reason": "Xác minh đạt"},
                    ).status_code
                    == 200
                )
                b = main_client.post(
                    f"/api/v1/commercial/businesses/{b['id']}/actions",
                    headers=_headers(tok_comm),
                    json={"action": "SUBMIT", "expected_version": b["version"], "reason": "Nộp"},
                ).json()
                b = main_client.post(
                    f"/api/v1/commercial/businesses/{b['id']}/actions",
                    headers=_headers(tok_comm),
                    json={"action": "COMMERCIAL_REVIEW", "expected_version": b["version"], "reason": "Thẩm định đạt"},
                ).json()
                ready_bizzes.append((b, lic, doc))

            # P2-1: Concurrent APPROVE of both businesses -> EXACTLY 1 succeeds (200), 1 fails (409 ERR-CATEGORY-QUOTA-EXCEEDED)!
            barrier_q = Barrier(2)

            def _approve_worker(biz_obj):
                with TestClient(app) as wc:
                    barrier_q.wait(timeout=10)
                    return wc.post(
                        f"/api/v1/commercial/businesses/{biz_obj['id']}/actions",
                        headers=_headers(tok_dir),
                        json={"action": "APPROVE", "expected_version": biz_obj["version"], "reason": "Phê duyệt đồng thời"},
                    )

            with ThreadPoolExecutor(max_workers=2) as pool:
                f1 = pool.submit(_approve_worker, ready_bizzes[0][0])
                f2 = pool.submit(_approve_worker, ready_bizzes[1][0])
                r_a, r_b = f1.result(), f2.result()

            assert sorted([r_a.status_code, r_b.status_code]) == [200, 409], (r_a.text, r_b.text)
            loser = r_a if r_a.status_code == 409 else r_b
            assert loser.json()["error"]["code"] == "ERR-CATEGORY-QUOTA-EXCEEDED"

            # P1-6: Concurrent transition_license (REVOKE_LICENSE) vs transition_document (QUARANTINE) on the winner -> ZERO deadlock!
            winner_biz_id = r_a.json()["id"] if r_a.status_code == 200 else r_b.json()["id"]
            _, w_lic, w_doc = next(t for t in ready_bizzes if t[0]["id"] == winner_biz_id)
            w_detail = main_client.get(f"/api/v1/commercial/businesses/{winner_biz_id}", headers=_headers(tok_dir)).json()
            lic_ver = next(l["version"] for l in w_detail["licenses"] if l["id"] == w_lic["id"])
            doc_ver = next(d["version"] for d in w_detail["documents"] if d["id"] == w_doc["id"])

            barrier_lock = Barrier(2)

            def _revoke_lic():
                with TestClient(app) as wc:
                    barrier_lock.wait(timeout=10)
                    return wc.post(
                        f"/api/v1/commercial/licenses/{w_lic['id']}/actions",
                        headers=_headers(tok_dir),
                        json={"action": "REVOKE_LICENSE", "expected_version": lic_ver, "reason": "Thu hồi đồng thời"},
                    )

            def _quarantine_doc():
                with TestClient(app) as wc:
                    barrier_lock.wait(timeout=10)
                    return wc.post(
                        f"/api/v1/commercial/documents/{w_doc['id']}/actions",
                        headers=_headers(tok_comm),
                        json={"action": "QUARANTINE", "expected_version": doc_ver, "reason": "Cách ly đồng thời"},
                    )

            with ThreadPoolExecutor(max_workers=2) as pool:
                fl = pool.submit(_revoke_lic)
                fd = pool.submit(_quarantine_doc)
                rl, rd = fl.result(), fd.result()

            assert rl.status_code == 200, rl.text
            assert rd.status_code == 200, rd.text
    finally:
        db.close()


def test_round2_director_only_payload_scoping_missing_doc_and_renewal_commit(commercial_env):
    """Covers Round-2 review fixes: P1-1 director-only approvals, P1-2 get_business_detail scoping,
    P1-3 exclude verified permit missing file from directory, and P2-2 persist RESOLVED_RENEWED on 409."""
    c = commercial_env["client"]
    db = commercial_env["db"]
    b1 = commercial_env["b1"]
    node1 = commercial_env["node_shop1"]
    tok_admin = commercial_env["tok_admin"]
    tok_dir = commercial_env["tok_director"]
    tok_comm = commercial_env["tok_comm"]
    tok_tech = commercial_env["tok_tech"]
    tok_acc = commercial_env["tok_acc"]
    tok_sec = commercial_env["tok_sec"]
    tok_cskh = commercial_env["tok_cskh"]
    tok_res = commercial_env["tok_res_u1_a"]
    today = business_date()

    # Create RETAIL business + active counter invitation + docs + license + fitout + staff card + open compliance task
    biz = c.post(
        "/api/v1/commercial/businesses",
        headers=_headers(tok_comm),
        json={
            "building_id": str(b1.id),
            "property_node_id": str(node1.id),
            "representative_name": "Rep Scope",
            "representative_phone": "0912444555",
            "representative_email": "rep.scope@example.invalid",
            "identity_reference": "0104445557",
            "brand_name": "Scoped Market",
            "legal_name": "Scoped Market Co",
            "tax_code": "0104445557",
            "category": "RETAIL",
            "area_m2": "70.00",
        },
    ).json()
    biz_id = biz["id"]

    inv = c.post(
        f"/api/v1/commercial/businesses/{biz_id}/invitations",
        headers=_headers(tok_comm),
        json={"username": f"mer_scope_{uuid4().hex[:5]}", "verification_reference": "FM-0404-SCOPE"},
    ).json()
    assert inv["invitation"]["status"] == "SENT"

    doc_permit = c.post(
        f"/api/v1/commercial/businesses/{biz_id}/documents?title=DKKD&doc_category=PERMIT",
        headers={**_headers(tok_comm), "Content-Type": "application/pdf", "X-File-Name": "dkkd.pdf"},
        content=MINIMAL_PDF,
    ).json()
    doc_fit = c.post(
        f"/api/v1/commercial/businesses/{biz_id}/documents?title=Fitout&doc_category=FITOUT_DRAWING",
        headers={**_headers(tok_comm), "Content-Type": "application/pdf", "X-File-Name": "fit.pdf"},
        content=MINIMAL_PDF,
    ).json()

    lic = c.post(
        f"/api/v1/commercial/businesses/{biz_id}/licenses",
        headers=_headers(tok_comm),
        json={
            "license_type": "BUSINESS_REGISTRATION",
            "license_number": "SCOPE-DKKD-01",
            "issuing_authority": "Sở Tài chính",
            "issued_on": "2025-01-01",
            "effective_from": "2025-01-01",
            "expires_on": (today + timedelta(days=365)).isoformat(),
            "commercial_document_id": doc_permit["id"],
        },
    ).json()
    assert (
        c.post(
            f"/api/v1/commercial/licenses/{lic['id']}/actions",
            headers=_headers(tok_dir),
            json={"action": "VERIFY", "expected_version": lic["version"], "reason": "Đạt"},
        ).status_code
        == 200
    )

    biz = c.post(
        f"/api/v1/commercial/businesses/{biz_id}/actions",
        headers=_headers(tok_comm),
        json={"action": "SUBMIT", "expected_version": biz["version"], "reason": "Nộp"},
    ).json()
    biz = c.post(
        f"/api/v1/commercial/businesses/{biz_id}/actions",
        headers=_headers(tok_comm),
        json={"action": "COMMERCIAL_REVIEW", "expected_version": biz["version"], "reason": "Đạt"},
    ).json()
    biz = c.post(
        f"/api/v1/commercial/businesses/{biz_id}/actions",
        headers=_headers(tok_dir),
        json={"action": "APPROVE", "expected_version": biz["version"], "reason": "Giám đốc duyệt"},
    ).json()
    assert biz["status"] == "ACTIVE"

    # Create 2 fitouts: 1 SUBMITTED (hidden from security) and 1 APPROVED (visible to security without deposit money!)
    fit_draft = c.post(
        f"/api/v1/commercial/businesses/{biz_id}/fitouts",
        headers=_headers(tok_comm),
        json={
            "work_type": "SIGNAGE",
            "title": "Fitout nháp ẩn với an ninh",
            "scope_summary": "Lắp bảng hiệu chưa duyệt",
            "contractor_name": "Nhà thầu A",
            "contractor_contact": "0901111222",
            "starts_on": "2026-08-01",
            "ends_on": "2026-08-05",
            "deposit_required_vnd": 10_000_000,
            "document_ids": [doc_fit["id"]],
        },
    ).json()
    fit_ok = c.post(
        f"/api/v1/commercial/businesses/{biz_id}/fitouts",
        headers=_headers(tok_comm),
        json={
            "work_type": "FITOUT",
            "title": "Fitout đã duyệt cho an ninh giám sát",
            "scope_summary": "Lắp đặt quầy kệ đã duyệt",
            "contractor_name": "Nhà thầu B",
            "contractor_contact": "0902222333",
            "starts_on": "2026-08-10",
            "ends_on": "2026-08-15",
            "deposit_required_vnd": 12_000_000,
            "document_ids": [doc_fit["id"]],
        },
    ).json()
    fit_ok = c.post(
        f"/api/v1/commercial/fitouts/{fit_ok['id']}/actions",
        headers=_headers(tok_comm),
        json={"action": "COMMERCIAL_REVIEW", "expected_version": fit_ok["version"], "reason": "Đạt"},
    ).json()
    fit_ok = c.post(
        f"/api/v1/commercial/fitouts/{fit_ok['id']}/actions",
        headers=_headers(tok_tech),
        json={"action": "TECH_APPROVE", "expected_version": fit_ok["version"], "reason": "Đạt"},
    ).json()
    fit_ok = c.post(
        f"/api/v1/commercial/fitouts/{fit_ok['id']}/actions",
        headers=_headers(tok_acc),
        json={
            "action": "CONFIRM_DEPOSIT",
            "expected_version": fit_ok["version"],
            "deposit_paid_vnd": 12_000_000,
            "deposit_reference": "UNC-FIT-R2",
            "reason": "Đã thu",
        },
    ).json()
    # P1-1: Admin cannot approve fitout either (403 ERR-FORBIDDEN)
    assert (
        c.post(
            f"/api/v1/commercial/fitouts/{fit_ok['id']}/actions",
            headers=_headers(tok_admin),
            json={"action": "APPROVE", "expected_version": fit_ok["version"], "reason": "Admin duyệt thay"},
        ).status_code
        == 403
    )
    fit_ok = c.post(
        f"/api/v1/commercial/fitouts/{fit_ok['id']}/actions",
        headers=_headers(tok_dir),
        json={"action": "APPROVE", "expected_version": fit_ok["version"], "reason": "Giám đốc duyệt"},
    ).json()
    assert fit_ok["status"] == "APPROVED"

    card = c.post(
        f"/api/v1/commercial/businesses/{biz_id}/staff-cards",
        headers=_headers(tok_comm),
        json={
            "staff_full_name": "Nhân viên Scope",
            "staff_role_title": "Thu ngân",
            "phone": "0905000111",
            "identity_reference": "001099111222",
            "access_areas": ["LOBBY_G"],
            "valid_from": today.isoformat(),
            "valid_to": (today + timedelta(days=90)).isoformat(),
        },
    ).json()

    # P1-2: Strict payload & sub-resource scoping in GET /commercial/businesses/{id} and /licenses
    d_cskh = c.get(f"/api/v1/commercial/businesses/{biz_id}", headers=_headers(tok_cskh)).json()
    assert "identity_hash" not in d_cskh
    assert d_cskh["active_invitation"] is None
    assert d_cskh["tax_code"] is None and d_cskh["representative_email"] is None
    assert d_cskh["licenses"] == [] and d_cskh["documents"] == [] and d_cskh["fitouts"] == []
    assert d_cskh["staff_cards"] == [] and d_cskh["compliance_tasks"] == [] and d_cskh["events"] == []
    assert c.get(f"/api/v1/commercial/businesses/{biz_id}/licenses", headers=_headers(tok_cskh)).status_code == 403

    d_sec = c.get(f"/api/v1/commercial/businesses/{biz_id}", headers=_headers(tok_sec)).json()
    assert "identity_hash" not in d_sec and d_sec["active_invitation"] is None and d_sec["tax_code"] is None
    assert d_sec["licenses"] == [] and d_sec["documents"] == [] and d_sec["compliance_tasks"] == [] and d_sec["events"] == []
    assert [sc["id"] for sc in d_sec["staff_cards"]] == [card["id"]]
    assert [f["id"] for f in d_sec["fitouts"]] == [fit_ok["id"]]
    assert d_sec["fitouts"][0]["deposit_paid_vnd"] is None and d_sec["fitouts"][0]["deposit_required_vnd"] is None
    assert c.get(f"/api/v1/commercial/businesses/{biz_id}/licenses", headers=_headers(tok_sec)).status_code == 403

    d_acc = c.get(f"/api/v1/commercial/businesses/{biz_id}", headers=_headers(tok_acc)).json()
    assert d_acc["licenses"] == [] and d_acc["staff_cards"] == [] and d_acc["compliance_tasks"] == [] and d_acc["events"] == []
    assert d_acc["active_invitation"] is None and d_acc["tax_code"] == "0104445557"
    assert len(d_acc["fitouts"]) == 2 and any(f["id"] == fit_ok["id"] and f["deposit_paid_vnd"] == 12_000_000 for f in d_acc["fitouts"])
    assert c.get(f"/api/v1/commercial/businesses/{biz_id}/licenses", headers=_headers(tok_acc)).status_code == 403

    d_tech = c.get(f"/api/v1/commercial/businesses/{biz_id}", headers=_headers(tok_tech)).json()
    assert len(d_tech["licenses"]) == 1 and len(d_tech["fitouts"]) == 2
    assert d_tech["staff_cards"] == [] and d_tech["compliance_tasks"] == [] and d_tech["events"] == []
    assert d_tech["active_invitation"] is None and d_tech["tax_code"] is None

    d_comm = c.get(f"/api/v1/commercial/businesses/{biz_id}", headers=_headers(tok_comm)).json()
    assert "identity_hash" not in d_comm and d_comm["active_invitation"] is not None and len(d_comm["events"]) >= 1

    # P1-3: Verified license with NULL commercial_document_id is IMMEDIATELY excluded from resident directory!
    assert any(x["id"] == biz_id for x in c.get("/api/v1/resident/businesses", headers=_headers(tok_res)).json()["items"])
    with db.get_session() as s:
        lic_row = s.get(CommercialBusinessLicense, UUID(lic["id"]))
        lic_row.commercial_document_id = None
        s.commit()
    assert all(x["id"] != biz_id for x in c.get("/api/v1/resident/businesses", headers=_headers(tok_res)).json()["items"])
    assert c.get(f"/api/v1/resident/businesses/{biz_id}", headers=_headers(tok_res)).status_code == 404

    # Restore document link so business is compliant again, then verify P2-2:
    # A stale OPEN compliance task must be PERSISTENTLY committed as RESOLVED_RENEWED when SUSPEND_BUSINESS returns 409!
    with db.get_session() as s:
        lic_row = s.get(CommercialBusinessLicense, UUID(lic["id"]))
        lic_row.commercial_document_id = UUID(doc_permit["id"])
        biz_row = s.get(CommercialBusiness, UUID(biz_id))
        biz_row.compliance_status = "EXPIRED_PERMIT_PENDING_SUSPENSION"
        stale_task = CommercialComplianceTask(
            tenant_id=commercial_env["tenant"].id,
            site_id=commercial_env["site"].id,
            building_id=b1.id,
            account_id=commercial_env["comm_mgr"].id,
            business_id=UUID(biz_id),
            kind="SUSPEND_EXPIRED_PERMIT",
            trigger_date=today - timedelta(days=1),
            trigger_license_ids=[lic["id"]],
            assigned_role="director",
            due_at=utc_now() + timedelta(hours=12),
            status="OPEN",
        )
        s.add(stale_task)
        s.commit()
        stale_task_id, stale_task_ver = stale_task.id, stale_task.version

    # Admin blocked on compliance task (P1-1)
    assert (
        c.post(
            f"/api/v1/commercial/compliance-tasks/{stale_task_id}/actions",
            headers=_headers(tok_admin),
            json={"action": "SUSPEND_BUSINESS", "expected_version": stale_task_ver, "reason": "Admin thử đình chỉ"},
        ).status_code
        == 403
    )

    r_renewed = c.post(
        f"/api/v1/commercial/compliance-tasks/{stale_task_id}/actions",
        headers=_headers(tok_dir),
        json={"action": "SUSPEND_BUSINESS", "expected_version": stale_task_ver, "reason": "Thử đình chỉ khi gia hạn đã có hiệu lực"},
    )
    assert r_renewed.status_code == 409
    assert r_renewed.json()["error"]["code"] == "ERR-PERMIT-ALREADY-RENEWED"

    # Verify DB ACTUALLY COMMITTED RESOLVED_RENEWED & COMPLIANT (NOT rolled back by 409!)
    with db.get_session() as s:
        persisted_task = s.get(CommercialComplianceTask, stale_task_id)
        persisted_biz = s.get(CommercialBusiness, UUID(biz_id))
        assert persisted_task.status == "RESOLVED_RENEWED"
        assert persisted_biz.compliance_status == "COMPLIANT"
        assert persisted_biz.status == "ACTIVE"


def test_round3_acceptance_fixes_rbac_per_building_evidence_voucher_and_seed_pdf(commercial_env, tmp_path):
    """Regression suite for all Round-3 acceptance findings (P1-2, P1-3, P1-4, P2-1, P2-2)."""
    from scripts.seed import DEMO_ACCOUNT_USERNAMES, SEED_GREENFIT_PDF_BYTES, seed_database

    c = commercial_env["client"]
    db = commercial_env["db"]
    tenant = commercial_env["tenant"]
    site = commercial_env["site"]
    b1 = commercial_env["b1"]
    b2 = commercial_env["b2"]
    node1 = commercial_env["node_shop1"]
    secret = commercial_env["secret"]
    tok_admin = commercial_env["tok_admin"]
    tok_comm = commercial_env["tok_comm"]
    tok_dir = commercial_env["tok_director"]
    tok_tech = commercial_env["tok_tech"]
    tok_acc = commercial_env["tok_acc"]
    today = business_date()

    # Provision a Shophouse in Building B2 + dual-role user (accountant on B1, security on B2) + technical_lead on B2
    with db.get_session() as s:
        node_b2 = PropertyNode(
            tenant_id=tenant.id,
            site_id=site.id,
            building_id=b2.id,
            account_id=commercial_env["comm_mgr"].id,
            kind="COMMERCIAL_SPACE",
            code="SHOP-B2-01",
            name="Shophouse B2-01",
            status="ACTIVE",
            data={"area_m2": 95},
        )
        dual_staff = Account(
            tenant_id=tenant.id,
            username=f"dual_acc_sec_{uuid4().hex[:6]}",
            full_name="Dual Accountant B1 Security B2",
            hashed_password=hash_password("StrongPass!2026#Dual"),
            is_active=True,
        )
        comm_b2 = Account(
            tenant_id=tenant.id,
            username=f"comm_b2_{uuid4().hex[:6]}",
            full_name="Commercial Manager B2",
            hashed_password=hash_password("StrongPass!2026#Comm2"),
            is_active=True,
        )
        tech_b2 = Account(
            tenant_id=tenant.id,
            username=f"tech_b2_{uuid4().hex[:6]}",
            full_name="Tech Lead B2",
            hashed_password=hash_password("StrongPass!2026#Tech2"),
            is_active=True,
        )
        acc_b2 = Account(
            tenant_id=tenant.id,
            username=f"acc_b2_{uuid4().hex[:6]}",
            full_name="Accountant B2",
            hashed_password=hash_password("StrongPass!2026#Acc2"),
            is_active=True,
        )
        dir_b2 = Account(
            tenant_id=tenant.id,
            username=f"dir_b2_{uuid4().hex[:6]}",
            full_name="Director B2",
            hashed_password=hash_password("StrongPass!2026#Dir2"),
            is_active=True,
        )
        s.add_all([node_b2, dual_staff, comm_b2, tech_b2, acc_b2, dir_b2])
        s.flush()
        s.add_all(
            [
                AccountRole(account_id=dual_staff.id, role="accountant", site_id=site.id, building_id=b1.id),
                AccountRole(account_id=dual_staff.id, role="security", site_id=site.id, building_id=b2.id),
                AccountRole(account_id=comm_b2.id, role="commercial_manager", site_id=site.id, building_id=b2.id),
                AccountRole(account_id=tech_b2.id, role="technical_lead", site_id=site.id, building_id=b2.id),
                AccountRole(account_id=acc_b2.id, role="accountant", site_id=site.id, building_id=b2.id),
                AccountRole(account_id=dir_b2.id, role="director", site_id=site.id, building_id=b2.id),
            ]
        )
        s.commit()
        node_b2_id = node_b2.id
        dual_staff_id = dual_staff.id
        comm_b2_id = comm_b2.id
        tech_b2_id = tech_b2.id
        acc_b2_id = acc_b2.id
        dir_b2_id = dir_b2.id

    tok_dual = mint_session_token(db, dual_staff_id, secret, claims={"active_site_id": str(site.id)})
    tok_comm_b2 = mint_session_token(db, comm_b2_id, secret, claims={"active_site_id": str(site.id)})
    tok_tech_b2 = mint_session_token(db, tech_b2_id, secret, claims={"active_site_id": str(site.id)})
    tok_acc_b2 = mint_session_token(db, acc_b2_id, secret, claims={"active_site_id": str(site.id)})
    tok_dir_b2 = mint_session_token(db, dir_b2_id, secret, claims={"active_site_id": str(site.id)})

    # P2-1: Admin is strictly blocked from creating commercial businesses or running operational vetting!
    r_admin_create = c.post(
        "/api/v1/commercial/businesses",
        headers=_headers(tok_admin),
        json={
            "building_id": str(b1.id),
            "property_node_id": str(node1.id),
            "representative_name": "Admin Attempt",
            "representative_phone": "0901000222",
            "identity_reference": "0109998811",
            "brand_name": "Blocked Admin Store",
            "legal_name": "Blocked Admin Co",
            "tax_code": "0109998811",
            "category": "RETAIL",
            "area_m2": "50.00",
        },
    )
    assert r_admin_create.status_code == 403
    assert r_admin_create.json()["error"]["code"] == "ERR-FORBIDDEN"

    # Create businesses in B1 and B2 via commercial_manager
    biz_b1 = c.post(
        "/api/v1/commercial/businesses",
        headers=_headers(tok_comm),
        json={
            "building_id": str(b1.id),
            "property_node_id": str(node1.id),
            "representative_name": "Rep B1",
            "representative_phone": "0912333444",
            "identity_reference": "0103334441",
            "brand_name": "B1 Mart",
            "legal_name": "B1 Mart LLC",
            "tax_code": "0103334441",
            "category": "RETAIL",
            "area_m2": "80.00",
        },
    ).json()
    r_biz_b2 = c.post(
        "/api/v1/commercial/businesses",
        headers=_headers(tok_comm_b2),
        json={
            "building_id": str(b2.id),
            "property_node_id": str(node_b2_id),
            "representative_name": "Rep B2",
            "representative_phone": "0912555666",
            "identity_reference": "0105556662",
            "brand_name": "B2 Cafe",
            "legal_name": "B2 Cafe LLC",
            "tax_code": "0105556662",
            "category": "RETAIL",
            "area_m2": "95.00",
        },
    )
    assert r_biz_b2.status_code == 201, r_biz_b2.text
    biz_b2 = r_biz_b2.json()

    # Bind merchant account to B1 business to test P1-2 (merchant missing-document rejection)
    inv_b1 = c.post(
        f"/api/v1/commercial/businesses/{biz_b1['id']}/invitations",
        headers=_headers(tok_comm),
        json={"username": f"mer_r3_{uuid4().hex[:6]}", "verification_reference": "FM-0404-R3"},
    ).json()
    assert (
        c.post(
            f"/api/v1/portal/invitations/{inv_b1['invitation']['id']}/accept",
            json={"token": inv_b1["activation_token"], "password": "StrongPass!2026#R3"},
        ).status_code
        == 200
    )
    tok_mer = mint_session_token(
        db,
        UUID(inv_b1["invitation"]["target_account_id"]),
        secret,
        claims={"active_site_id": str(site.id)},
    )

    # P1-2: Merchant submitting license WITHOUT commercial_document_id is rejected (409 ERR-DOCUMENT-EVIDENCE)
    r_mer_nodoc = c.post(
        f"/api/v1/commercial/businesses/{biz_b1['id']}/licenses",
        headers=_headers(tok_mer),
        json={
            "license_type": "BUSINESS_REGISTRATION",
            "license_number": "MER-NODOC-01",
            "issuing_authority": "Sở Tài chính",
            "issued_on": "2025-01-01",
            "effective_from": "2025-01-01",
            "expires_on": (today + timedelta(days=365)).isoformat(),
        },
    )
    assert r_mer_nodoc.status_code == 409
    assert r_mer_nodoc.json()["error"]["code"] == "ERR-DOCUMENT-EVIDENCE"

    # Upload valid doc, create initial license, then verify renewal WITHOUT document is rejected even for staff!
    doc_b1 = c.post(
        f"/api/v1/commercial/businesses/{biz_b1['id']}/documents?title=Giay%20DKKD%20B1&doc_category=PERMIT",
        headers={**_headers(tok_mer), "Content-Type": "application/pdf", "X-File-Name": "dkkd-b1.pdf"},
        content=MINIMAL_PDF,
    ).json()
    lic_b1 = c.post(
        f"/api/v1/commercial/businesses/{biz_b1['id']}/licenses",
        headers=_headers(tok_mer),
        json={
            "license_type": "BUSINESS_REGISTRATION",
            "license_number": "MER-DOC-01",
            "issuing_authority": "Sở Tài chính",
            "issued_on": "2025-01-01",
            "effective_from": "2025-01-01",
            "expires_on": (today + timedelta(days=15)).isoformat(),
            "commercial_document_id": doc_b1["id"],
        },
    ).json()
    r_ren_nodoc = c.post(
        f"/api/v1/commercial/businesses/{biz_b1['id']}/licenses",
        headers=_headers(tok_comm),
        json={
            "license_type": "BUSINESS_REGISTRATION",
            "license_number": "MER-REN-NODOC",
            "issuing_authority": "Sở Tài chính",
            "issued_on": today.isoformat(),
            "effective_from": today.isoformat(),
            "expires_on": (today + timedelta(days=365)).isoformat(),
            "replaces_license_id": lic_b1["id"],
        },
    )
    assert r_ren_nodoc.status_code == 409
    assert r_ren_nodoc.json()["error"]["code"] == "ERR-DOCUMENT-EVIDENCE"

    # P2-1: Admin also blocked from COMMERCIAL_REVIEW and business AI copilot (403 ERR-FORBIDDEN)
    assert (
        c.post(
            f"/api/v1/commercial/businesses/{biz_b1['id']}/actions",
            headers=_headers(tok_admin),
            json={"action": "COMMERCIAL_REVIEW", "expected_version": biz_b1["version"], "reason": "Admin review"},
        ).status_code
        == 403
    )
    assert (
        c.post(
            f"/api/v1/commercial/businesses/{biz_b1['id']}/ai-copilot",
            headers=_headers(tok_admin),
        ).status_code
        == 403
    )

    # P1-3 + P1-4: Fit-outs in B1 and B2
    fit_b1 = c.post(
        f"/api/v1/commercial/businesses/{biz_b1['id']}/fitouts",
        headers=_headers(tok_comm),
        json={
            "work_type": "SIGNAGE",
            "title": "Fitout B1 Submitted",
            "scope_summary": "Lắp bảng hiệu B1",
            "contractor_name": "Nhà thầu B1",
            "contractor_contact": "0901112233",
            "starts_on": today.isoformat(),
            "ends_on": (today + timedelta(days=10)).isoformat(),
            "deposit_required_vnd": 10_000_000,
        },
    ).json()
    # P1-3: CONFIRM_DEPOSIT without real voucher code -> 422 ERR-FITOUT-DEPOSIT
    r_bad_confirm = c.post(
        f"/api/v1/commercial/fitouts/{fit_b1['id']}/actions",
        headers=_headers(tok_acc),
        json={
            "action": "CONFIRM_DEPOSIT",
            "expected_version": fit_b1["version"],
            "deposit_paid_vnd": 10_000_000,
            "deposit_reference": "  ",
            "reason": "Thiếu mã chứng từ",
        },
    )
    assert r_bad_confirm.status_code == 422
    assert r_bad_confirm.json()["error"]["code"] == "ERR-FITOUT-DEPOSIT"

    fit_b1_paid = c.post(
        f"/api/v1/commercial/fitouts/{fit_b1['id']}/actions",
        headers=_headers(tok_acc),
        json={
            "action": "CONFIRM_DEPOSIT",
            "expected_version": fit_b1["version"],
            "deposit_paid_vnd": 10_000_000,
            "deposit_reference": "UNC-B1-001",
            "reason": "Đã thu cọc B1",
        },
    ).json()
    fit_b1_cancelled = c.post(
        f"/api/v1/commercial/fitouts/{fit_b1_paid['id']}/actions",
        headers=_headers(tok_comm),
        json={"action": "CANCEL", "expected_version": fit_b1_paid["version"], "reason": "Hủy trước khởi công"},
    ).json()
    # P1-3: SETTLE_DEPOSIT without real voucher code (None or < 3 chars) -> 422 ERR-FITOUT-DEPOSIT
    for bad_ref in (None, "", "PC"):
        r_bad_settle = c.post(
            f"/api/v1/commercial/fitouts/{fit_b1_cancelled['id']}/actions",
            headers=_headers(tok_acc),
            json={
                "action": "SETTLE_DEPOSIT",
                "expected_version": fit_b1_cancelled["version"],
                "deposit_refunded_vnd": 10_000_000,
                "deposit_deducted_vnd": 0,
                "deposit_reference": bad_ref,
                "reason": "Thiếu mã phiếu chi",
            },
        )
        assert r_bad_settle.status_code == 422
        assert r_bad_settle.json()["error"]["code"] == "ERR-FITOUT-DEPOSIT"

    # Building B2: one SUBMITTED fitout (must be hidden from security@B2) and one APPROVED fitout (must redact deposit!)
    fit_b2_sub = c.post(
        f"/api/v1/commercial/businesses/{biz_b2['id']}/fitouts",
        headers=_headers(tok_comm_b2),
        json={
            "work_type": "SIGNAGE",
            "title": "Fitout B2 Submitted Secret",
            "scope_summary": "Hồ sơ chưa duyệt tại B2",
            "contractor_name": "Nhà thầu B2A",
            "contractor_contact": "0902223344",
            "starts_on": today.isoformat(),
            "ends_on": (today + timedelta(days=5)).isoformat(),
            "deposit_required_vnd": 8_000_000,
        },
    ).json()
    fit_b2_app = c.post(
        f"/api/v1/commercial/businesses/{biz_b2['id']}/fitouts",
        headers=_headers(tok_comm_b2),
        json={
            "work_type": "FITOUT",
            "title": "Fitout B2 Approved",
            "scope_summary": "Thi công đã duyệt tại B2",
            "contractor_name": "Nhà thầu B2B",
            "contractor_contact": "0902223355",
            "starts_on": today.isoformat(),
            "ends_on": (today + timedelta(days=12)).isoformat(),
            "deposit_required_vnd": 12_000_000,
        },
    ).json()
    fit_b2_app = c.post(
        f"/api/v1/commercial/fitouts/{fit_b2_app['id']}/actions",
        headers=_headers(tok_comm_b2),
        json={"action": "COMMERCIAL_REVIEW", "expected_version": fit_b2_app["version"], "reason": "Đạt thương mại"},
    ).json()
    fit_b2_app = c.post(
        f"/api/v1/commercial/fitouts/{fit_b2_app['id']}/actions",
        headers=_headers(tok_tech_b2),
        json={"action": "TECH_APPROVE", "expected_version": fit_b2_app["version"], "reason": "Đạt kỹ thuật"},
    ).json()
    fit_b2_app = c.post(
        f"/api/v1/commercial/fitouts/{fit_b2_app['id']}/actions",
        headers=_headers(tok_acc_b2),
        json={
            "action": "CONFIRM_DEPOSIT",
            "expected_version": fit_b2_app["version"],
            "deposit_paid_vnd": 12_000_000,
            "deposit_reference": "UNC-B2-001",
            "reason": "Đã thu cọc B2",
        },
    ).json()
    fit_b2_app = c.post(
        f"/api/v1/commercial/fitouts/{fit_b2_app['id']}/actions",
        headers=_headers(tok_dir_b2),
        json={"action": "APPROVE", "expected_version": fit_b2_app["version"], "reason": "Duyệt khởi công B2"},
    ).json()

    # P1-4: Dual-role staff (accountant on B1, security on B2) sees full deposit on B1,
    # NEVER sees SUBMITTED fitout on B2, and sees APPROVED fitout on B2 with REDACTED deposit fields!
    dual_fitouts = c.get("/api/v1/commercial/fitouts", headers=_headers(tok_dual)).json()["items"]
    dual_by_id = {f["id"]: f for f in dual_fitouts}
    assert fit_b1_cancelled["id"] in dual_by_id
    assert dual_by_id[fit_b1_cancelled["id"]]["deposit_paid_vnd"] == 10_000_000
    assert dual_by_id[fit_b1_cancelled["id"]]["deposit_reference"] == "UNC-B1-001"
    assert fit_b2_sub["id"] not in dual_by_id
    assert fit_b2_app["id"] in dual_by_id
    assert dual_by_id[fit_b2_app["id"]]["deposit_required_vnd"] is None
    assert dual_by_id[fit_b2_app["id"]]["deposit_paid_vnd"] is None
    assert dual_by_id[fit_b2_app["id"]]["deposit_reference"] is None

    # Technical lead on B2 also gets redacted deposit amounts on both list & detail endpoints
    tech_b2_fitouts = {f["id"]: f for f in c.get("/api/v1/commercial/fitouts", headers=_headers(tok_tech_b2)).json()["items"]}
    assert fit_b2_app["id"] in tech_b2_fitouts
    assert tech_b2_fitouts[fit_b2_app["id"]]["deposit_paid_vnd"] is None
    tech_b2_detail = c.get(f"/api/v1/commercial/businesses/{biz_b2['id']}", headers=_headers(tok_tech_b2)).json()
    assert all(f["deposit_paid_vnd"] is None for f in tech_b2_detail["fitouts"])

    # P2-2: Seeded GreenFit CommercialDocument has an actual PDF file on disk matching SHA-256 and downloads cleanly!
    seed_creds = {u: f"SeedPass!2026#{idx:02d}_{u}" for idx, u in enumerate(DEMO_ACCOUNT_USERNAMES)}
    seed_storage = commercial_env["settings"].private_storage_path
    with db.get_session() as s:
        seed_database(s, seed_creds, private_storage_path=seed_storage)
        seed_doc = s.scalar(
            select(CommercialDocument).where(CommercialDocument.original_name == "greenfit-permits-seed.pdf")
        )
        assert seed_doc is not None
        seed_doc_id = seed_doc.id
        seed_storage_key = seed_doc.storage_key
        seed_sha = seed_doc.sha256
        comm_west = s.scalar(select(Account).where(Account.username == "commercial_west"))
        comm_west.must_change_password = False
        site_west_id = seed_doc.site_id
        s.commit()

    tok_comm_west = mint_session_token(db, comm_west.id, secret, claims={"active_site_id": str(site_west_id)})
    r_link = c.get(f"/api/v1/commercial/documents/{seed_doc_id}/signed-link", headers=_headers(tok_comm_west))
    assert r_link.status_code == 200, r_link.text
    link_payload = r_link.json()
    r_dl = c.get(
        link_payload["url"],
        params={"token": link_payload["token"]},
        headers=_headers(tok_comm_west),
    )
    assert r_dl.status_code == 200, r_dl.text
    assert r_dl.headers["content-type"].startswith("application/pdf")
    assert r_dl.content == SEED_GREENFIT_PDF_BYTES

    # Idempotent self-heal check: deleting the file on disk and re-running seed_database restores it!
    disk_file = (seed_storage / seed_storage_key).resolve()
    disk_file.unlink()
    assert not disk_file.exists()
    with db.get_session() as s:
        seed_database(s, seed_creds, private_storage_path=seed_storage)
    assert disk_file.exists() and disk_file.read_bytes() == SEED_GREENFIT_PDF_BYTES
    assert hashlib.sha256(disk_file.read_bytes()).hexdigest() == seed_sha




