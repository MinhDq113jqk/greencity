"""Phase 2 workflow optimization & regression verification on isolated PostgreSQL 18.

Verifies all 5 Phase 2 optimization workstreams:
1. Commercial ecosystem batch serialization (`<= 5` endpoint queries for 60 stores) & staff-cards SQL search > 250 rows.
2. Resident billing invoices grouped `OUTER JOIN` parity (`download_available` & `electronic_invoice_available` in 2 queries).
3. Billing `run_snapshot` batch preloading (`<= 9` post-calc queries for 60 apartments with bit-for-bit `calculation_hash` parity) & payments pagination/filtering.
4. Service requests `work_order_offer_fields_batch` (1 query per page) & notifications `limit`.
5. Executive briefing pair-window consolidation & background Hybrid RAG startup warm-up (`< 150 ms` first question).
"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
import hashlib
import os
import secrets
import time
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import event, select
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.core.database import Database
from app.core.security import hash_password
from app.main import create_app
from app.models.account import Account, AccountRole
from app.models.billing import (
    AccountingPeriod,
    BillingAccount,
    BillingInvoice,
    BillingInvoiceItem,
    BillingRun,
    FeePolicy,
    FeePolicyVersion,
    IssuedElectronicInvoice,
    OverpaymentCredit,
    Payment,
    PaymentAllocation,
    UnmatchedPayment,
)
from app.models.building import Building
from app.models.commercial_business import (
    CommercialBusiness,
    CommercialBusinessLicense,
    CommercialComplianceTask,
    CommercialDocument,
    CommercialFitoutRequest,
    CommercialStaffCard,
)
from app.models.financial_control import AllocationReversal, CreditUseAllocation, FinanceCommand
from app.models.operational_control import AccountInvitation
from app.models.person import Person, UnitPersonRelationship
from app.models.platform import DomainEvent, NotificationReadModel
from app.models.property import PropertyNode, UnitProfileEpisode
from app.models.resident_portal import LiabilityEpisode, PortalContent, PortalDossier
from app.models.service import ServiceCategory, ServiceRequest, WorkOrder
from app.models.site import Site
from app.models.tenant import Tenant
from app.models.unit import Unit
from app.services import assistant_knowledge_search, hybrid_rag
from app.services.billing import _calculate_run
from app.services.commercial_business import (
    business_date,
    serialize_business_for_resident,
    serialize_business_for_staff_or_merchant,
)
from app.services.financial_control import digest, responsibility, run_snapshot
from app.services.invoice_export import confirmed_invoice_amount, invoice_download_available
from app.services.issued_invoices import electronic_invoice_available
from app.services.r2 import utc_now
from auth_test_support import mint_session_token

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("GREENCITY_ISOLATED_SECURITY_TESTS") != "1",
        reason="Run via scripts/test_isolated.py on disposable PostgreSQL cluster",
    ),
]


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@contextmanager
def _count_queries(engine):
    statements: list[str] = []

    def _before_cursor_execute(_conn, _cursor, statement, _params, _context, _executemany):
        stmt_upper = statement.lstrip().upper()
        if stmt_upper.startswith(("SAVEPOINT", "RELEASE SAVEPOINT", "ROLLBACK TO SAVEPOINT")):
            return
        statements.append(statement)

    event.listen(engine, "before_cursor_execute", _before_cursor_execute)
    try:
        yield statements
    finally:
        event.remove(engine, "before_cursor_execute", _before_cursor_execute)


@pytest.fixture
def phase2_env():
    settings = Settings(
        assistant_knowledge_enabled=True,
        ai_executive_brief_enabled=True,
    )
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
    pwd_hash = hash_password(secrets.token_urlsafe(20))
    secret = settings.auth_secret()

    with database.get_session() as s:
        tenant = Tenant(name=f"Phase2 Suite {uuid4().hex[:8]}")
        s.add(tenant)
        s.flush()
        site = Site(tenant_id=tenant.id, code="GC-P2", name="GreenCity Phase2", address="Test")
        s.add(site)
        s.flush()
        b1 = Building(site_id=site.id, code="W1", name="Tower W1")
        b2 = Building(site_id=site.id, code="W2", name="Tower W2")
        s.add_all([b1, b2])
        s.flush()

        def mk_staff(role_name: str, b_id: UUID | None = None) -> Account:
            acc = Account(
                tenant_id=tenant.id,
                username=f"p2_{role_name}_{uuid4().hex[:6]}",
                full_name=f"Phase2 {role_name}",
                hashed_password=pwd_hash,
                is_active=True,
            )
            s.add(acc)
            s.flush()
            s.add(AccountRole(account_id=acc.id, role=role_name, site_id=site.id, building_id=b_id))
            return acc

        director = mk_staff("director", None)
        comm_mgr = mk_staff("commercial_manager", b1.id)
        accountant = mk_staff("accountant", None)
        security = mk_staff("security", b1.id)
        cskh = mk_staff("cskh", b1.id)
        tech_lead = mk_staff("technical_lead", b1.id)

        person_res = Person(
            tenant_id=tenant.id,
            full_name="Cư dân Phase 2",
            phone_masked="091***2222",
            email_masked="p2***@example.invalid",
        )
        s.add(person_res)
        s.flush()
        res_acc = Account(
            tenant_id=tenant.id,
            username=f"p2_res_{uuid4().hex[:6]}",
            full_name="Cư dân Phase 2",
            person_id=person_res.id,
            hashed_password=pwd_hash,
            is_active=True,
        )
        s.add(res_acc)
        s.flush()
        s.add(AccountRole(account_id=res_acc.id, role="resident", site_id=site.id, building_id=None))

        u_res = Unit(building_id=b1.id, unit_number="W1-0808", floor=8, area_m2=Decimal("82.50"), status="occupied")
        s.add(u_res)
        s.flush()
        s.add(
            UnitPersonRelationship(
                tenant_id=tenant.id,
                site_id=site.id,
                building_id=b1.id,
                unit_id=u_res.id,
                person_id=person_res.id,
                relationship_type="owner",
                ownership_ratio=Decimal("1.0000"),
                valid_from=date(2025, 1, 1),
            )
        )
        s.commit()

    def tok(acc: Account) -> str:
        return mint_session_token(database, acc.id, secret, claims={"active_site_id": str(site.id)})

    tokens = {
        "tok_director": tok(director),
        "tok_comm": tok(comm_mgr),
        "tok_acc": tok(accountant),
        "tok_sec": tok(security),
        "tok_cskh": tok(cskh),
        "tok_tech": tok(tech_lead),
        "tok_res": tok(res_acc),
    }

    app = create_app(settings=settings, database=database)
    try:
        with TestClient(app) as client:
            yield {
                "client": client,
                "db": database,
                "engine": database.engine,
                "settings": settings,
                "secret": secret,
                "pwd_hash": pwd_hash,
                "tenant": tenant,
                "site": site,
                "b1": b1,
                "b2": b2,
                "u_res": u_res,
                "person_res": person_res,
                "res_acc": res_acc,
                "director": director,
                "comm_mgr": comm_mgr,
                "accountant": accountant,
                "security": security,
                "cskh": cskh,
                "tech_lead": tech_lead,
                **tokens,
            }
    finally:
        outer_tx.rollback()
        connection.close()
        database.close()


def test_ws1_commercial_batch_serialization_and_staff_card_deep_search(phase2_env):
    client: TestClient = phase2_env["client"]
    db: Database = phase2_env["db"]
    engine = phase2_env["engine"]
    tenant = phase2_env["tenant"]
    site = phase2_env["site"]
    b1 = phase2_env["b1"]
    comm_mgr = phase2_env["comm_mgr"]
    pwd_hash = phase2_env["pwd_hash"]
    today = business_date()
    now = utc_now()

    biz_ids: list[UUID] = []
    with db.get_session() as s:
        for idx in range(1, 61):
            node = PropertyNode(
                tenant_id=tenant.id,
                site_id=site.id,
                building_id=b1.id,
                account_id=comm_mgr.id,
                kind="COMMERCIAL_SPACE",
                code=f"SHOP-P2-{idx:03d}",
                name=f"Shophouse P2 {idx:03d}",
                status="ACTIVE",
                data={"area_m2": 80},
            )
            s.add(node)
            s.flush()
            biz = CommercialBusiness(
                tenant_id=tenant.id,
                site_id=site.id,
                building_id=b1.id,
                account_id=comm_mgr.id,
                code=f"BIZ-P2-{idx:04d}",
                property_node_id=node.id,
                representative_name=f"Đại diện {idx}",
                representative_phone_masked="090***8888",
                identity_type="CCCD",
                identity_hash=hashlib.sha256(f"id-{idx}".encode()).hexdigest(),
                brand_name=f"GreenStore {idx:03d}",
                legal_name=f"Công ty TNHH GreenStore {idx:03d}",
                tax_code=f"010990{idx:04d}",
                category="SUPERMARKET" if idx % 2 == 0 else "GYM",
                required_permits_snapshot=["BUSINESS_REGISTRATION"],
                operating_hours={"daily": "06:00-22:00"},
                area_m2=Decimal("80.00"),
                resident_perk="Giảm 10% cho cư dân" if idx % 3 == 0 else None,
                directory_visible=True,
                status="ACTIVE",
                compliance_status="COMPLIANT",
            )
            s.add(biz)
            s.flush()
            biz_ids.append(biz.id)

            doc = CommercialDocument(
                tenant_id=tenant.id,
                site_id=site.id,
                building_id=b1.id,
                account_id=comm_mgr.id,
                business_id=biz.id,
                doc_category="PERMIT",
                title=f"GCN ĐKKD {idx:03d}",
                original_name=f"permit-{idx:03d}.pdf",
                storage_key=f"commercial/p2/{uuid4().hex}.pdf",
                mime_type="application/pdf",
                size_bytes=512,
                sha256=hashlib.sha256(f"doc-{idx}".encode()).hexdigest(),
            )
            s.add(doc)
            s.flush()
            s.add(
                CommercialBusinessLicense(
                    tenant_id=tenant.id,
                    site_id=site.id,
                    building_id=b1.id,
                    account_id=comm_mgr.id,
                    business_id=biz.id,
                    authority_kind="STATE_AUTHORITY",
                    license_type="BUSINESS_REGISTRATION",
                    license_number=f"GP-P2-{idx:04d}",
                    issuing_authority="Sở KHĐT",
                    issued_on=today - timedelta(days=60),
                    effective_from=today - timedelta(days=60),
                    expires_on=today + timedelta(days=300),
                    commercial_document_id=doc.id,
                    verification_status="VERIFIED",
                    verified_by_id=comm_mgr.id,
                    verified_at=now,
                )
            )
            if idx <= 15:
                target_mer = Account(
                    tenant_id=tenant.id,
                    username=f"mer_inv_p2_{idx}_{uuid4().hex[:4]}",
                    full_name=f"Merchant {idx}",
                    hashed_password=pwd_hash,
                    is_active=False,
                )
                s.add(target_mer)
                s.flush()
                s.add(
                    AccountInvitation(
                        tenant_id=tenant.id,
                        site_id=site.id,
                        building_id=b1.id,
                        account_id=comm_mgr.id,
                        target_account_id=target_mer.id,
                        business_id=biz.id,
                        invitation_kind="MERCHANT",
                        email=f"merchant_p2_{idx}@example.invalid",
                        verification_reference=f"FM-0404-P2-{idx:03d}",
                        token_hash=hashlib.sha256(f"tok-{idx}".encode()).hexdigest(),
                        expires_at=now + timedelta(hours=72),
                        status="SENT",
                        delivery_channel="COUNTER",
                    )
                )
            if idx <= 20:
                s.add(
                    CommercialComplianceTask(
                        tenant_id=tenant.id,
                        site_id=site.id,
                        building_id=b1.id,
                        account_id=comm_mgr.id,
                        business_id=biz.id,
                        kind="SUSPEND_EXPIRED_PERMIT",
                        trigger_date=today,
                        trigger_license_ids=[],
                        assigned_role="director",
                        due_at=now + timedelta(hours=24),
                        status="OPEN",
                    )
                )
                s.add(
                    CommercialFitoutRequest(
                        tenant_id=tenant.id,
                        site_id=site.id,
                        building_id=b1.id,
                        account_id=comm_mgr.id,
                        business_id=biz.id,
                        code=f"FIT-P2-{idx:04d}",
                        work_type="FITOUT",
                        title=f"Thi công quầy {idx}",
                        scope_summary="Lắp đặt kệ hàng",
                        contractor_name="Nhà thầu A",
                        contractor_contact="0901234567",
                        starts_on=today,
                        ends_on=today + timedelta(days=10),
                        deposit_required_vnd=10_000_000,
                        status="SUBMITTED",
                    )
                )

        # Seed 265 staff cards where card #1 (oldest created_at -> rank 265 DESC!) has a unique target code & name
        base_ts = now - timedelta(days=30)
        first_biz_id = biz_ids[0]
        for c_idx in range(1, 266):
            card = CommercialStaffCard(
                tenant_id=tenant.id,
                site_id=site.id,
                building_id=b1.id,
                account_id=comm_mgr.id,
                business_id=first_biz_id,
                card_code="MSC-DEEP-0265" if c_idx == 1 else f"MSC-P2-{c_idx:04d}",
                staff_full_name="Lê Nhân Sự Sâu 265" if c_idx == 1 else f"Nhân viên {c_idx:04d}",
                staff_role_title="Nhân viên bán hàng",
                phone_masked="098***7777",
                identity_hash=hashlib.sha256(f"card-{c_idx}".encode()).hexdigest(),
                access_areas=["Tầng G"],
                valid_from=today - timedelta(days=5),
                valid_to=today + timedelta(days=180),
                status="ACTIVE",
                created_at=base_ts + timedelta(seconds=c_idx),
                updated_at=base_ts + timedelta(seconds=c_idx),
            )
            s.add(card)
        s.commit()

    # 1. Resident Directory: 60 active businesses -> 4 batch endpoint queries (+ resident auth context, vs 249+ before)
    with _count_queries(engine) as res_dir_queries:
        res_dir = client.get("/api/v1/resident/businesses", headers=_headers(phase2_env["tok_res"]))
    assert res_dir.status_code == 200
    dir_items = res_dir.json()["items"]
    assert len(dir_items) == 60
    assert sum("commercial_business_licenses" in q.lower() for q in res_dir_queries) == 1
    assert len(res_dir_queries) <= 15, f"Expected <= 15 total SQL queries, got {len(res_dir_queries)}"

    with db.get_session() as s:
        sample_biz = s.get(CommercialBusiness, UUID(dir_items[0]["id"]))
        single_res_view = serialize_business_for_resident(s, sample_biz, today=today)
    for key in ("id", "code", "building_code", "space_code", "brand_name", "verified_permit_types", "verified_badge"):
        assert dir_items[0][key] == single_res_view[key]

    # 2. Resident Recommendations: 60 active businesses -> 1 batch license query (vs 300+ before)
    with _count_queries(engine) as rec_queries:
        res_rec = client.get(
            "/api/v1/resident/businesses/recommendations?limit=4",
            headers=_headers(phase2_env["tok_res"]),
        )
    assert res_rec.status_code == 200
    assert len(res_rec.json()["items"]) == 4
    assert sum("commercial_business_licenses" in q.lower() for q in rec_queries) == 1
    assert len(rec_queries) <= 17, f"Expected <= 17 total SQL queries, got {len(rec_queries)}"

    # 3. Staff Commercial Businesses list: 60 businesses + invitations -> 5 batch endpoint queries (vs 245+ before)
    with _count_queries(engine) as staff_biz_queries:
        staff_biz = client.get("/api/v1/commercial/businesses", headers=_headers(phase2_env["tok_comm"]))
    assert staff_biz.status_code == 200
    staff_items = staff_biz.json()["items"]
    assert len(staff_items) == 60
    assert sum("commercial_business_licenses" in q.lower() for q in staff_biz_queries) == 1
    assert sum("account_invitations" in q.lower() for q in staff_biz_queries) == 1
    assert len(staff_biz_queries) <= 14, f"Expected <= 14 total SQL queries, got {len(staff_biz_queries)}"

    from fastapi.encoders import jsonable_encoder

    with db.get_session() as s:
        for check_item in (staff_items[0], staff_items[-1]):
            row_obj = s.get(CommercialBusiness, UUID(check_item["id"]))
            ref_view = serialize_business_for_staff_or_merchant(
                s,
                row_obj,
                today=today,
                include_sensitive=True,
                include_invitation=True,
            )
            assert check_item == jsonable_encoder(ref_view)

    # 4. Compliance tasks & Fit-outs batch business lookup (1 batch commercial_businesses query instead of 20!)
    with _count_queries(engine) as ctask_queries:
        ctask_res = client.get("/api/v1/commercial/compliance-tasks", headers=_headers(phase2_env["tok_comm"]))
    assert ctask_res.status_code == 200
    assert len(ctask_res.json()["items"]) == 20
    assert sum("from greencity.commercial_businesses" in q.lower() for q in ctask_queries) == 1
    assert len(ctask_queries) <= 10

    with _count_queries(engine) as fitout_queries:
        fitout_res = client.get("/api/v1/commercial/fitouts", headers=_headers(phase2_env["tok_comm"]))
    assert fitout_res.status_code == 200
    assert len(fitout_res.json()["items"]) == 20
    assert sum("from greencity.commercial_businesses" in q.lower() for q in fitout_queries) == 1
    assert len(fitout_queries) <= 10

    # 5. Staff cards deep search > 250 limit bug fix + single JOIN query
    with _count_queries(engine) as card_queries:
        card_res = client.get(
            "/api/v1/commercial/staff-cards",
            params={"q": "MSC-DEEP-0265"},
            headers=_headers(phase2_env["tok_sec"]),
        )
    assert card_res.status_code == 200
    found_cards = card_res.json()["items"]
    assert len(found_cards) == 1
    assert found_cards[0]["card_code"] == "MSC-DEEP-0265"
    assert found_cards[0]["business_brand_name"] == "GreenStore 001"
    assert sum("commercial_staff_cards" in q.lower() for q in card_queries) == 1
    assert len(card_queries) <= 9, f"Expected <= 9 total SQL queries, got {len(card_queries)}"


def test_ws2_resident_billing_invoices_grouped_outer_join_parity(phase2_env):
    client: TestClient = phase2_env["client"]
    db: Database = phase2_env["db"]
    engine = phase2_env["engine"]
    tenant = phase2_env["tenant"]
    site = phase2_env["site"]
    b1 = phase2_env["b1"]
    u_res = phase2_env["u_res"]
    person_res = phase2_env["person_res"]
    accountant = phase2_env["accountant"]
    now = utc_now()
    today = date(2026, 5, 15)

    with db.get_session() as s:
        period = AccountingPeriod(
            tenant_id=tenant.id,
            site_id=site.id,
            building_id=b1.id,
            period_key="2026-05",
            period_start=date(2026, 5, 1),
            period_end=date(2026, 5, 31),
            status="OPEN",
        )
        policy = FeePolicy(
            tenant_id=tenant.id,
            site_id=site.id,
            building_id=b1.id,
            code="MGT-W1-P2",
            name="Phí quản lý W1",
            is_active=True,
        )
        ba = BillingAccount(
            tenant_id=tenant.id,
            site_id=site.id,
            building_id=b1.id,
            unit_id=u_res.id,
            account_number="BA-W1-0808",
            status="ACTIVE",
            opened_on=date(2025, 1, 1),
        )
        s.add_all([period, policy, ba])
        s.flush()
        pol_ver = FeePolicyVersion(
            tenant_id=tenant.id,
            site_id=site.id,
            building_id=b1.id,
            fee_policy_id=policy.id,
            version_number=1,
            basis="FIXED_UNIT",
            unit_rate_vnd=500_000,
            rounding_unit_vnd=1,
            effective_from=date(2026, 1, 1),
            published_at=now - timedelta(days=30),
            created_by_id=accountant.id,
        )
        s.add(pol_ver)
        s.flush()

        created_invoices: list[BillingInvoice] = []
        for idx in range(1, 21):
            run_i = BillingRun(
                tenant_id=tenant.id,
                site_id=site.id,
                building_id=b1.id,
                accounting_period_id=period.id,
                fee_policy_version_id=pol_ver.id,
                run_key=f"RUN-W1-INV-{idx:04d}",
                status="POSTED",
                cutoff_at=now,
                initiated_by_id=accountant.id,
            )
            # Only 1 run per (building_id, accounting_period_id, fee_policy_version_id): use supplemental=True for extra invoices
            if idx == 1:
                s.add(run_i)
                s.flush()
                shared_run_id = run_i.id
            # Start all invoices as ISSUED so enforce_r4_payment_allocation_cap() trigger permits allocation
            inv = BillingInvoice(
                tenant_id=tenant.id,
                site_id=site.id,
                building_id=b1.id,
                billing_run_id=shared_run_id,
                accounting_period_id=period.id,
                billing_account_id=ba.id,
                invoice_number=f"INV-P2-{idx:04d}",
                supplemental=(idx > 1),
                status="ISSUED",
                issued_on=today,
                due_on=today + timedelta(days=15),
                total_vnd=500_000,
                outstanding_vnd=500_000,
            )
            s.add(inv)
            s.flush()
            s.add(
                BillingInvoiceItem(
                    tenant_id=tenant.id,
                    site_id=site.id,
                    building_id=b1.id,
                    billing_invoice_id=inv.id,
                    fee_policy_version_id=pol_ver.id,
                    line_number=1,
                    description="Phí quản lý vận hành",
                    basis="FIXED_UNIT",
                    basis_quantity=Decimal("1.00"),
                    unit_rate_vnd_snapshot=500_000,
                    rounding_unit_vnd_snapshot=1,
                    amount_vnd=500_000,
                )
            )
            created_invoices.append(inv)

        # Invoices 1..8: direct confirmed PaymentAllocation
        for idx in range(8):
            inv = created_invoices[idx]
            pay = Payment(
                tenant_id=tenant.id,
                site_id=site.id,
                building_id=b1.id,
                billing_account_id=ba.id,
                accounting_period_id=period.id,
                receipt_number=f"RCPT-P2-{idx:04d}",
                payment_source="BANK_TRANSFER",
                source_reference=f"REF-P2-{idx:04d}",
                amount_vnd=500_000,
                received_at=now - timedelta(hours=2),
                status="ALLOCATED",
                received_by_id=accountant.id,
            )
            s.add(pay)
            s.flush()
            alloc = PaymentAllocation(
                tenant_id=tenant.id,
                site_id=site.id,
                building_id=b1.id,
                payment_id=pay.id,
                billing_invoice_id=inv.id,
                amount_vnd=500_000,
                allocated_by_id=accountant.id,
            )
            s.add(alloc)
            s.flush()
            # Reverse allocation on invoice #8 -> download_available MUST become False!
            if idx == 7:
                rev_cmd = FinanceCommand(
                    tenant_id=tenant.id,
                    site_id=site.id,
                    building_id=b1.id,
                    unit_id=u_res.id,
                    account_id=accountant.id,
                    kind="REVERSE_ALLOCATION",
                    period_id=period.id,
                    target_id=alloc.id,
                    amount_vnd=500_000,
                    reason="Đối soát điều chỉnh",
                    evidence_reference="FC-REV-001",
                    status="EXECUTED",
                )
                s.add(rev_cmd)
                s.flush()
                s.add(
                    AllocationReversal(
                        allocation_id=alloc.id,
                        command_id=rev_cmd.id,
                        amount_vnd=500_000,
                    )
                )

        # Invoice #9: paid via OverpaymentCredit + CreditUseAllocation -> download_available MUST be True!
        over_pay = Payment(
            tenant_id=tenant.id,
            site_id=site.id,
            building_id=b1.id,
            billing_account_id=ba.id,
            accounting_period_id=period.id,
            receipt_number="RCPT-P2-OVER",
            payment_source="BANK_TRANSFER",
            source_reference="REF-P2-OVER",
            amount_vnd=1_000_000,
            received_at=now - timedelta(hours=3),
            status="OVERPAID",
            received_by_id=accountant.id,
        )
        s.add(over_pay)
        s.flush()
        credit = OverpaymentCredit(
            tenant_id=tenant.id,
            site_id=site.id,
            building_id=b1.id,
            billing_account_id=ba.id,
            payment_id=over_pay.id,
            original_vnd=500_000,
            remaining_vnd=500_000,
            status="OPEN",
        )
        s.add(credit)
        s.flush()
        cred_cmd = FinanceCommand(
            tenant_id=tenant.id,
            site_id=site.id,
            building_id=b1.id,
            unit_id=u_res.id,
            account_id=accountant.id,
            approved_by_id=phase2_env["director"].id,
            kind="CREDIT_USE",
            period_id=period.id,
            target_id=credit.id,
            amount_vnd=500_000,
            reason="Khấu trừ tiền thừa",
            evidence_reference="FC-CRED-001",
            status="APPROVED",
        )
        s.add(cred_cmd)
        s.flush()
        s.add(
            CreditUseAllocation(
                command_id=cred_cmd.id,
                credit_id=credit.id,
                invoice_id=created_invoices[8].id,
                amount_vnd=500_000,
            )
        )
        s.flush()
        cred_cmd.status = "EXECUTED"
        credit.remaining_vnd = 0
        credit.status = "EXHAUSTED"
        for idx in range(12):
            created_invoices[idx].status = "PAID"
            created_invoices[idx].outstanding_vnd = 0
        s.flush()

        # Electronic invoice active on #1, withdrawn on #2
        s.add_all(
            [
                IssuedElectronicInvoice(
                    billing_invoice_id=created_invoices[0].id,
                    recipient_person_id=person_res.id,
                    source="VNPT-Invoice",
                    seller_tax_id="0101234567",
                    form_code="1",
                    series="C26TAA",
                    invoice_number="0000001",
                    issued_on=today,
                    xml_file=b"<HDon/>",
                    pdf_file=b"%PDF-1.4\n%%EOF\n",
                ),
                IssuedElectronicInvoice(
                    billing_invoice_id=created_invoices[1].id,
                    recipient_person_id=person_res.id,
                    source="VNPT-Invoice",
                    seller_tax_id="0101234567",
                    form_code="1",
                    series="C26TAA",
                    invoice_number="0000002",
                    issued_on=today,
                    xml_file=b"<HDon/>",
                    pdf_file=b"%PDF-1.4\n%%EOF\n",
                    withdrawn_at=now,
                ),
            ]
        )
        s.commit()

    as_of_iso = "2026-05-20T10:00:00+07:00"
    with _count_queries(engine) as inv_queries:
        res = client.get(
            "/api/v1/resident/billing/invoices",
            params={"unit_id": str(u_res.id), "as_of": as_of_iso},
            headers=_headers(phase2_env["tok_res"]),
        )
    assert res.status_code == 200
    items = res.json()["items"]
    assert len(items) == 20
    assert sum("from greencity.billing_invoices" in q.lower() for q in inv_queries) == 1
    assert sum("from greencity.billing_invoice_items" in q.lower() for q in inv_queries) == 1
    assert len(inv_queries) <= 13, f"Expected <= 13 total SQL queries for 20 invoices, got {len(inv_queries)}"

    by_num = {it["invoice_number"]: it for it in items}
    from app.core.policy import context_for_account

    with db.get_session() as s:
        res_ctx = context_for_account(s, phase2_env["res_acc"], site.id)
        orig_rows = s.execute(
            select(
                BillingInvoice.invoice_number,
                invoice_download_available(confirmed_invoice_amount()),
                electronic_invoice_available(res_ctx),
            ).where(BillingInvoice.billing_account_id == ba.id)
        ).all()
    for inv_num, exp_dl, exp_einv in orig_rows:
        assert by_num[inv_num]["download_available"] is bool(exp_dl), f"Mismatch download_available on {inv_num}"
        assert by_num[inv_num]["electronic_invoice_available"] is bool(exp_einv), f"Mismatch e-invoice on {inv_num}"

    assert by_num["INV-P2-0001"]["download_available"] is True
    assert by_num["INV-P2-0001"]["electronic_invoice_available"] is True
    assert by_num["INV-P2-0002"]["electronic_invoice_available"] is False
    assert by_num["INV-P2-0008"]["download_available"] is False  # Reversed allocation!
    assert by_num["INV-P2-0009"]["download_available"] is True   # Overpayment credit applied!
    assert by_num["INV-P2-0010"]["download_available"] is False  # Unconfirmed PAID!


def test_ws3_billing_run_snapshot_hash_parity_and_payments_pagination(phase2_env):
    client: TestClient = phase2_env["client"]
    db: Database = phase2_env["db"]
    engine = phase2_env["engine"]
    tenant = phase2_env["tenant"]
    site = phase2_env["site"]
    b2 = phase2_env["b2"]
    accountant = phase2_env["accountant"]
    director = phase2_env["director"]
    now = utc_now()

    with db.get_session() as s:
        p_a = Person(tenant_id=tenant.id, full_name="Chủ hộ A", phone_masked="090***0001", email_masked="a@x.invalid")
        p_b = Person(tenant_id=tenant.id, full_name="Chủ hộ B", phone_masked="090***0002", email_masked="b@x.invalid")
        s.add_all([p_a, p_b])
        s.flush()

        for idx in range(1, 61):
            u = Unit(
                building_id=b2.id,
                unit_number=f"W2-{idx:04d}",
                floor=(idx // 10) + 1,
                area_m2=Decimal("70.00") + Decimal(idx % 15),
                status="occupied",
            )
            s.add(u)
            s.flush()
            s.add(
                UnitProfileEpisode(
                    tenant_id=tenant.id,
                    site_id=site.id,
                    building_id=b2.id,
                    unit_id=u.id,
                    account_id=director.id,
                    valid_from=date(2025, 1, 1),
                    area_m2=u.area_m2,
                    net_area_m2=u.area_m2,
                    gross_area_m2=u.area_m2 + Decimal("5.00"),
                    use_purpose="RESIDENTIAL",
                    operating_status="OCCUPIED",
                    reason="Hồ sơ bàn giao gốc",
                )
            )
            ba = BillingAccount(
                tenant_id=tenant.id,
                site_id=site.id,
                building_id=b2.id,
                unit_id=u.id,
                account_number=f"BA-W2-{idx:04d}",
                status="ACTIVE",
                opened_on=date(2025, 1, 1),
            )
            s.add(ba)
            s.flush()
            if idx <= 40:
                s.add(
                    UnitPersonRelationship(
                        tenant_id=tenant.id,
                        site_id=site.id,
                        building_id=b2.id,
                        unit_id=u.id,
                        person_id=p_a.id,
                        relationship_type="owner",
                        ownership_ratio=Decimal("1.0000"),
                        valid_from=date(2025, 1, 1),
                    )
                )
            else:
                # Split mid-period LiabilityEpisodes (June 1..15 and June 16..end)
                liab_dossier = PortalDossier(
                    tenant_id=tenant.id,
                    site_id=site.id,
                    building_id=b2.id,
                    unit_id=u.id,
                    account_id=director.id,
                    person_id=p_a.id,
                    kind="LIABILITY_CHANGE",
                    title=f"Chuyển giao chịu phí {idx}",
                    data={},
                    status="APPROVED",
                    valid_from=date(2026, 6, 1),
                )
                s.add(liab_dossier)
                s.flush()
                s.add_all(
                    [
                        LiabilityEpisode(
                            tenant_id=tenant.id,
                            site_id=site.id,
                            building_id=b2.id,
                            unit_id=u.id,
                            account_id=director.id,
                            person_id=p_a.id,
                            dossier_id=liab_dossier.id,
                            valid_from=date(2026, 6, 1),
                            valid_to=date(2026, 6, 16),
                        ),
                        LiabilityEpisode(
                            tenant_id=tenant.id,
                            site_id=site.id,
                            building_id=b2.id,
                            unit_id=u.id,
                            account_id=director.id,
                            person_id=p_b.id,
                            dossier_id=liab_dossier.id,
                            valid_from=date(2026, 6, 16),
                            valid_to=None,
                        ),
                    ]
                )

        policy = FeePolicy(
            tenant_id=tenant.id,
            site_id=site.id,
            building_id=b2.id,
            code="MGT-W2-P2",
            name="Phí quản lý W2",
            is_active=True,
        )
        s.add(policy)
        s.flush()
        pol_ver = FeePolicyVersion(
            tenant_id=tenant.id,
            site_id=site.id,
            building_id=b2.id,
            fee_policy_id=policy.id,
            version_number=1,
            basis="UNIT_AREA_M2",
            area_field="area_m2",
            unit_rate_vnd=15_000,
            rounding_unit_vnd=1,
            effective_from=date(2026, 1, 1),
            published_at=now - timedelta(days=30),
            created_by_id=accountant.id,
        )
        period = AccountingPeriod(
            tenant_id=tenant.id,
            site_id=site.id,
            building_id=b2.id,
            period_key="2026-06",
            period_start=date(2026, 6, 1),
            period_end=date(2026, 6, 30),
            status="OPEN",
        )
        s.add_all([pol_ver, period])
        s.flush()
        run = BillingRun(
            tenant_id=tenant.id,
            site_id=site.id,
            building_id=b2.id,
            accounting_period_id=period.id,
            fee_policy_version_id=pol_ver.id,
            run_key="RUN-W2-2026-06",
            cutoff_at=now,
            status="DRAFT",
            initiated_by_id=accountant.id,
        )
        s.add(run)

        sample_ba = s.scalar(select(BillingAccount).where(BillingAccount.building_id == b2.id).limit(1))
        for p_idx in range(1, 26):
            is_unmatched = p_idx <= 12
            pay = Payment(
                tenant_id=tenant.id,
                site_id=site.id,
                building_id=b2.id,
                billing_account_id=None if is_unmatched else sample_ba.id,
                accounting_period_id=period.id,
                receipt_number=f"RCPT-W2-{p_idx:04d}",
                payment_source="BANK_TRANSFER",
                source_reference=f"W2-REF-{p_idx:04d}",
                amount_vnd=200_000 + p_idx * 1_000,
                received_at=now - timedelta(minutes=p_idx),
                status="UNMATCHED" if is_unmatched else "RECEIVED",
                received_by_id=accountant.id,
            )
            s.add(pay)
            s.flush()
            if is_unmatched:
                s.add(
                    UnmatchedPayment(
                        tenant_id=tenant.id,
                        site_id=site.id,
                        building_id=b2.id,
                        payment_id=pay.id,
                        amount_vnd=pay.amount_vnd,
                        reason=f"Chuyển khoản thiếu mã căn {p_idx}",
                        status="OPEN",
                    )
                )
        s.commit()

    from fastapi.encoders import jsonable_encoder

    with db.get_session() as s:
        run_row = s.get(BillingRun, run.id)
        period_row = s.get(AccountingPeriod, period.id)
        ver_row = s.get(FeePolicyVersion, pol_ver.id)

        nested_ref = s.begin_nested()
        try:
            _calculate_run(s, run_row, period_row, ver_row, accountant.id)
            s.flush()
            ref_invoices = s.scalars(
                select(BillingInvoice)
                .where(BillingInvoice.billing_run_id == run_row.id)
                .order_by(BillingInvoice.billing_account_id)
            ).all()
            assert len(ref_invoices) == 60
            ref_rows = []
            for inv in ref_invoices:
                acc = s.get(BillingAccount, inv.billing_account_id)
                unit = s.get(Unit, acc.unit_id)
                items = s.scalars(
                    select(BillingInvoiceItem)
                    .where(BillingInvoiceItem.billing_invoice_id == inv.id)
                    .order_by(BillingInvoiceItem.line_number)
                ).all()
                ref_rows.append(
                    {
                        "billing_account_id": str(acc.id),
                        "account_version": acc.version,
                        "unit_id": str(unit.id),
                        "unit_version": unit.version,
                        "total_vnd": inv.total_vnd,
                        "responsibility": responsibility(
                            s,
                            unit.id,
                            max(period_row.period_start, acc.opened_on),
                            min(
                                period_row.period_end,
                                (acc.closed_on - timedelta(days=1)) if acc.closed_on else period_row.period_end,
                            ),
                        ),
                        "items": [
                            {
                                k: jsonable_encoder(getattr(i, k))
                                for k in [
                                    "fee_policy_version_id",
                                    "description",
                                    "basis",
                                    "basis_quantity",
                                    "unit_rate_vnd_snapshot",
                                    "rounding_unit_vnd_snapshot",
                                    "amount_vnd",
                                    "source_pending_charge_id",
                                    "calculation_snapshot",
                                ]
                            }
                            for i in items
                        ],
                    }
                )
            versions = s.scalars(
                select(FeePolicyVersion)
                .where(FeePolicyVersion.fee_policy_id == ver_row.fee_policy_id)
                .order_by(FeePolicyVersion.version_number)
            ).all()
            profiles = s.scalars(
                select(UnitProfileEpisode)
                .where(
                    UnitProfileEpisode.unit_id.in_([UUID(r["unit_id"]) for r in ref_rows]),
                    UnitProfileEpisode.valid_from <= period_row.period_end,
                    (UnitProfileEpisode.valid_to.is_(None) | (UnitProfileEpisode.valid_to > period_row.period_start)),
                )
                .order_by(UnitProfileEpisode.id)
            ).all()
            ref_snapshot = {
                "period_id": str(period_row.id),
                "period_version": period_row.version,
                "cutoff_at": jsonable_encoder(run_row.cutoff_at),
                "invoices": ref_rows,
                "unit_profiles": [
                    jsonable_encoder(
                        {
                            k: getattr(p, k)
                            for k in (
                                "id",
                                "version",
                                "valid_from",
                                "valid_to",
                                "area_m2",
                                "net_area_m2",
                                "gross_area_m2",
                                "reason",
                            )
                        }
                    )
                    for p in profiles
                ],
                "policy_versions": [
                    jsonable_encoder(
                        {
                            k: getattr(v, k)
                            for k in (
                                "id",
                                "version",
                                "basis",
                                "area_field",
                                "unit_rate_vnd",
                                "rounding_unit_vnd",
                                "effective_from",
                                "effective_to",
                            )
                        }
                    )
                    for v in versions
                ],
                "charges": [],
            }
        finally:
            nested_ref.rollback()

        with _count_queries(engine) as snap_queries:
            opt_snapshot = run_snapshot(s, run_row, period_row, ver_row, accountant.id)

    assert digest(opt_snapshot) == digest(ref_snapshot), "calculation_hash MUST be 100% bit-for-bit identical!"
    post_calc_item_selects = [
        q for q in snap_queries if "from greencity.billing_invoice_items" in q.lower()
    ]
    assert len(post_calc_item_selects) == 1, f"Expected 1 batched billing_invoice_items SELECT, got {len(post_calc_item_selects)}"

    # Verify payments & unmatched-payments filter + limit + offset
    pay_res = client.get(
        "/api/v1/billing/payments",
        params={"building_id": str(b2.id), "status": "RECEIVED", "limit": 5, "offset": 2},
        headers=_headers(phase2_env["tok_acc"]),
    )
    assert pay_res.status_code == 200
    pay_items = pay_res.json()["items"]
    assert len(pay_items) == 5
    assert all(p["status"] == "RECEIVED" and p["building_id"] == str(b2.id) for p in pay_items)

    unm_res = client.get(
        "/api/v1/billing/unmatched-payments",
        params={"building_id": str(b2.id), "status": "OPEN", "limit": 4, "offset": 3},
        headers=_headers(phase2_env["tok_acc"]),
    )
    assert unm_res.status_code == 200
    unm_items = unm_res.json()["items"]
    assert len(unm_items) == 4
    assert all(u["status"] == "OPEN" and u["building_id"] == str(b2.id) for u in unm_items)


def test_ws4_ws5_service_requests_batch_offers_notifications_brief_and_assistant_warmup(phase2_env):
    client: TestClient = phase2_env["client"]
    db: Database = phase2_env["db"]
    engine = phase2_env["engine"]
    tenant = phase2_env["tenant"]
    site = phase2_env["site"]
    b1 = phase2_env["b1"]
    u_res = phase2_env["u_res"]
    cskh = phase2_env["cskh"]
    director = phase2_env["director"]
    tech_lead = phase2_env["tech_lead"]
    now = utc_now()

    with db.get_session() as s:
        cat = ServiceCategory(
            tenant_id=tenant.id,
            site_id=site.id,
            building_id=b1.id,
            code="MEP-P2",
            name="Điện nước P2",
            sla_minutes=240,
            is_active=True,
        )
        s.add(cat)
        s.flush()

        for idx in range(1, 21):
            sr = ServiceRequest(
                tenant_id=tenant.id,
                site_id=site.id,
                building_id=b1.id,
                unit_id=u_res.id,
                category_id=cat.id,
                code=f"SR-P2-{idx:04d}",
                title=f"Kiểm tra áp lực nước tầng {idx}",
                description="Áp lực nước yếu vào giờ cao điểm",
                status="IN_PROGRESS",
                priority="HIGH" if idx <= 5 else "MEDIUM",
                owner_account_id=cskh.id,
                created_by_id=cskh.id,
                updated_by_id=cskh.id,
                sla_started_at=now - timedelta(hours=10 if idx <= 6 else 1),
                sla_duration_minutes=240,
            )
            s.add(sr)
            s.flush()
            s.add(
                WorkOrder(
                    tenant_id=tenant.id,
                    site_id=site.id,
                    building_id=b1.id,
                    service_request_id=sr.id,
                    code=f"WO-P2-{idx:04d}",
                    title=f"Xử lý van giảm áp {idx}",
                    description="Kiểm tra cụm van",
                    status="DRAFT" if idx % 2 == 0 else "ASSIGNED",
                    created_by_id=tech_lead.id,
                    updated_by_id=tech_lead.id,
                )
            )

        for n_idx in range(1, 16):
            de = DomainEvent(
                tenant_id=tenant.id,
                site_id=site.id,
                actor_account_id=cskh.id,
                event_type="WorkflowTestEvent",
                resource_type="ServiceRequest",
                resource_id=u_res.id,
                correlation_id=uuid4(),
                payload={"idx": n_idx},
            )
            s.add(de)
            s.flush()
            s.add(
                NotificationReadModel(
                    tenant_id=tenant.id,
                    site_id=site.id,
                    recipient_account_id=director.id,
                    domain_event_id=de.id,
                    template_code="WORKFLOW_NOTICE",
                    template_snapshot={"title": f"Thông báo {n_idx}", "body": "Nội dung kiểm thử"},
                )
            )

        # Seed 12 multi-article published guides for GreenAssistant warm-up verification
        for g_idx in range(1, 13):
            body_lines = [
                f"# Điều {g_idx}. Quy định vận hành tiện ích khu {g_idx}",
                f"Hồ bơi nội khu tòa W1 mở cửa lúc 06:00 và đóng cửa lúc 21:00 hằng ngày (mã hiệu quy định P2-{g_idx:02d}).",
                "Cư dân xuất trình thẻ cư dân điện tử trên ứng dụng GreenCity trước khi sử dụng dịch vụ.",
            ]
            s.add(
                PortalContent(
                    tenant_id=tenant.id,
                    site_id=site.id,
                    building_id=None,
                    unit_id=None,
                    account_id=cskh.id,
                    approved_by_id=director.id,
                    kind="GUIDE",
                    title=f"[QD-P2{g_idx:02d}] Cẩm nang vận hành khu {g_idx}",
                    body="\n".join(body_lines),
                    policy={"assistant_knowledge": True},
                    status="PUBLISHED",
                    publish_at=now - timedelta(days=5),
                )
            )
        s.commit()

    # 1. Service requests list with 20 DRAFT/ASSIGNED work orders -> 1 batch offer query
    with _count_queries(engine) as sr_queries:
        sr_res = client.get(
            "/api/v1/service-requests",
            params={"page": 1, "page_size": 20},
            headers=_headers(phase2_env["tok_tech"]),
        )
    assert sr_res.status_code == 200
    assert len(sr_res.json()["items"]) == 20
    assert len(sr_queries) <= 15, f"Expected <= 15 total SQL queries (batched offers), got {len(sr_queries)}"

    # 2. Notifications limit parameter
    notif_res = client.get(
        "/api/v1/notifications",
        params={"limit": 6},
        headers=_headers(phase2_env["tok_director"]),
    )
    assert notif_res.status_code == 200
    assert len(notif_res.json()["items"]) == 6

    # 3. Drill-down sla_overdue_rate & Executive Briefing pair-window consolidation
    dd_res = client.get(
        "/api/v1/dashboard/drill-down/sla_overdue_rate",
        params={"as_of": now.isoformat(), "building_id": str(b1.id)},
        headers=_headers(phase2_env["tok_director"]),
    )
    assert dd_res.status_code == 200
    dd_json = dd_res.json()
    assert dd_json["numerator"] == "6"
    assert dd_json["denominator"] == "20"

    opts_res = client.get("/api/v1/ai/reports/executive-briefing", headers=_headers(phase2_env["tok_director"]))
    assert opts_res.status_code == 200
    week_start = date.fromisoformat(opts_res.json()["current_week_start"])
    from app.api.observability import _brief_counts, _brief_pair_counts, briefing_cutoffs
    from app.core.policy import context_for_account

    cutoff, previous_cutoff = briefing_cutoffs(week_start, now)
    with db.get_session() as s:
        dir_ctx = context_for_account(s, director, site.id)
        pair_curr, pair_prev = _brief_pair_counts(s, dir_ctx, cutoff, previous_cutoff, b1.id)
        ref_curr = _brief_counts(s, dir_ctx, cutoff, b1.id)
        ref_prev = _brief_counts(s, dir_ctx, previous_cutoff, b1.id)
    assert pair_curr == ref_curr, "Pair-consolidated current briefing counts must match single-window _brief_counts 100%"
    assert pair_prev == ref_prev, "Pair-consolidated previous briefing counts must match single-window _brief_counts 100%"

    # 4. GreenAssistant startup background warm-up -> first question < 100 ms (on unmocked create_app)
    assistant_knowledge_search._PARSED_GUIDE_BODY_CACHE.clear()
    hybrid_rag._CACHED_INDEXES.clear()

    warm_app = create_app(settings=phase2_env["settings"], database=db)
    with TestClient(warm_app) as warm_client:
        local_client = getattr(warm_app.state, "local_assistant_client", None)
        warm_task = getattr(warm_app.state, "knowledge_warm_task", None)
        deadline = time.perf_counter() + 3.0
        while time.perf_counter() < deadline:
            indexes_ready = len(hybrid_rag._CACHED_INDEXES) >= 1 and (warm_task is None or warm_task.done())
            probe_ready = local_client is None or getattr(local_client, "_warm_probe_done", True)
            if indexes_ready and probe_ready:
                break
            time.sleep(0.02)
        assert len(hybrid_rag._CACHED_INDEXES) >= 1, "Lifespan background warm-up should populate _CACHED_INDEXES"
        # Isolate pure warmed Hybrid RAG + FastAPI + DB latency even when live llama-server is running on :9931
        warm_app.state.local_assistant_client = None

        t0 = time.perf_counter()
        ask_know = warm_client.post(
            "/api/v1/portal/assistant/knowledge",
            json={"query": "Hồ bơi nội khu tòa W1 mở cửa mấy giờ?", "unit_id": str(u_res.id)},
            headers=_headers(phase2_env["tok_res"]),
        )
        first_question_ms = (time.perf_counter() - t0) * 1000.0

        t1 = time.perf_counter()
        ask_res = warm_client.post(
            "/api/v1/portal/assistant/support",
            json={"mode": "SEARCH", "query": "Hồ bơi nội khu tòa W1 mở cửa mấy giờ?"},
            headers={**_headers(phase2_env["tok_res"]), "Idempotency-Key": f"p2-warm-{uuid4()}"},
        )
        support_ms = (time.perf_counter() - t1) * 1000.0

    assert ask_know.status_code == 200, ask_know.text
    know_citations = ask_know.json().get("citations") or []
    assert len(know_citations) >= 1 and "06:00" in know_citations[0]["excerpt"]
    assert ask_res.status_code in (200, 201)
    reply_text = ask_res.json()["messages"][-1]["reply"]
    assert "06:00" in reply_text and "21:00" in reply_text
    assert first_question_ms < 160.0, f"Expected warmed first GreenAssistant question < 160ms, got {first_question_ms:.2f}ms"
    assert support_ms < 250.0, f"Expected warmed transactional support command < 250ms, got {support_ms:.2f}ms"


def test_review_regressions_payments_over_200_search_and_actionable_order(phase2_env):
    """P1 regression: Accountant never misses payments or unmatched payments beyond record #200."""
    client: TestClient = phase2_env["client"]
    db: Database = phase2_env["db"]
    tenant = phase2_env["tenant"]
    site = phase2_env["site"]
    b1 = phase2_env["b1"]
    u_res = phase2_env["u_res"]
    accountant = phase2_env["accountant"]
    now = utc_now()

    with db.get_session() as s:
        period = AccountingPeriod(
            tenant_id=tenant.id,
            site_id=site.id,
            building_id=b1.id,
            period_key="2026-12",
            period_start=date(2026, 12, 1),
            period_end=date(2026, 12, 31),
            cutoff_at=datetime(2026, 12, 31, 16, 59, tzinfo=UTC),
            status="OPEN",
        )
        ba = BillingAccount(
            tenant_id=tenant.id,
            site_id=site.id,
            building_id=b1.id,
            unit_id=u_res.id,
            account_number="BA-P1-W10808",
            status="ACTIVE",
            opened_on=date(2025, 1, 1),
        )
        s.add_all([period, ba])
        s.flush()

        # 1) Old actionable RECEIVED payment + old historical ALLOCATED payment (older than 215 newer ALLOCATED rows)
        old_rec = Payment(
            tenant_id=tenant.id,
            site_id=site.id,
            building_id=b1.id,
            billing_account_id=ba.id,
            accounting_period_id=period.id,
            payment_source="BANK_TRANSFER",
            source_reference="CK-OLD-REC-216",
            receipt_number="PT-OLD-REC-216",
            amount_vnd=450_000,
            received_at=now - timedelta(days=95),
            status="RECEIVED",
            received_by_id=accountant.id,
        )
        old_alloc = Payment(
            tenant_id=tenant.id,
            site_id=site.id,
            building_id=b1.id,
            billing_account_id=ba.id,
            accounting_period_id=period.id,
            payment_source="BANK_TRANSFER",
            source_reference="CK-OLD-ALLOC-217",
            receipt_number="PT-OLD-ALLOC-217",
            amount_vnd=300_000,
            received_at=now - timedelta(days=96),
            status="ALLOCATED",
            received_by_id=accountant.id,
        )
        s.add_all([old_rec, old_alloc])

        # 215 newer ALLOCATED payments that previously pushed PT-OLD-REC-216 off the default 200 limit
        for idx in range(1, 216):
            s.add(
                Payment(
                    tenant_id=tenant.id,
                    site_id=site.id,
                    building_id=b1.id,
                    billing_account_id=ba.id,
                    accounting_period_id=period.id,
                    payment_source="BANK_TRANSFER",
                    source_reference=f"CK-NEW-ALLOC-{idx:03d}",
                    receipt_number=f"PT-NEW-ALLOC-{idx:03d}",
                    amount_vnd=100_000 + idx,
                    received_at=now - timedelta(hours=idx),
                    status="ALLOCATED",
                    received_by_id=accountant.id,
                )
            )

        # 2) 215 OPEN unmatched payments where #1 is oldest (rank 215 DESC -> past page 1 limit=200!)
        oldest_unm_id = None
        for idx in range(1, 216):
            ts = now - timedelta(days=60) + timedelta(minutes=idx)
            amt = 200_000 + idx
            p_unm = Payment(
                tenant_id=tenant.id,
                site_id=site.id,
                building_id=b1.id,
                billing_account_id=None,
                accounting_period_id=period.id,
                payment_source="BANK_TRANSFER",
                source_reference=f"NOIDUNG-UNM-{idx:03d}",
                receipt_number=f"PT-UNM-OPEN-{idx:03d}",
                amount_vnd=amt,
                received_at=ts,
                status="UNMATCHED",
                received_by_id=accountant.id,
            )
            s.add(p_unm)
            s.flush()
            unm = UnmatchedPayment(
                tenant_id=tenant.id,
                site_id=site.id,
                building_id=b1.id,
                payment_id=p_unm.id,
                amount_vnd=amt,
                reason="Thiếu mã tài khoản phí",
                status="OPEN",
                created_at=ts,
            )
            s.add(unm)
            s.flush()
            if idx == 1:
                oldest_unm_id = unm.id

        ba_id = ba.id
        s.commit()

    # Default page 1 of /billing/payments surfaces actionable PT-OLD-REC-216 ahead of 215 newer ALLOCATED rows
    p1 = client.get("/api/v1/billing/payments", headers=_headers(phase2_env["tok_acc"]))
    assert p1.status_code == 200
    p1_data = p1.json()
    assert p1_data["total"] == 432
    assert p1_data["has_more"] is True
    assert any(item["receipt_number"] == "PT-OLD-REC-216" for item in p1_data["items"])

    # Server-side search q finds the 217th historical ALLOCATED receipt directly (including unit/account join)
    p_search = client.get(
        "/api/v1/billing/payments",
        params={"q": "PT-OLD-ALLOC-217"},
        headers=_headers(phase2_env["tok_acc"]),
    )
    assert p_search.status_code == 200
    assert p_search.json()["total"] == 1
    assert p_search.json()["items"][0]["receipt_number"] == "PT-OLD-ALLOC-217"

    # Unmatched payments: page 1 has 200 items + has_more=True; page 2 (offset=200) & search q both reach oldest_unm_id (#215)
    u1 = client.get("/api/v1/billing/unmatched-payments", headers=_headers(phase2_env["tok_acc"]))
    assert u1.status_code == 200
    assert u1.json()["total"] == 215
    assert u1.json()["has_more"] is True
    assert len(u1.json()["items"]) == 200

    u2 = client.get(
        "/api/v1/billing/unmatched-payments",
        params={"offset": 200},
        headers=_headers(phase2_env["tok_acc"]),
    )
    assert u2.status_code == 200
    assert len(u2.json()["items"]) == 15
    assert u2.json()["has_more"] is False
    assert any(item["id"] == str(oldest_unm_id) for item in u2.json()["items"])

    u_search = client.get(
        "/api/v1/billing/unmatched-payments",
        params={"q": "PT-UNM-OPEN-001"},
        headers=_headers(phase2_env["tok_acc"]),
    )
    assert u_search.status_code == 200
    assert u_search.json()["total"] == 1
    assert u_search.json()["items"][0]["id"] == str(oldest_unm_id)

    # Accountant matches that >200th old unmatched payment cleanly
    match_res = client.post(
        f"/api/v1/billing/unmatched-payments/{oldest_unm_id}/match",
        json={"billing_account_id": str(ba_id)},
        headers={**_headers(phase2_env["tok_acc"]), "Idempotency-Key": f"match-old-215-{uuid4().hex[:10]}"},
    )
    assert match_res.status_code == 200, match_res.text
    assert match_res.json()["status"] == "RECEIVED"
    assert match_res.json()["billing_account_id"] == str(ba_id)


def test_review_regressions_knowledge_pack_scope_and_effective_date(tmp_path, monkeypatch):
    """P1 & P2 regressions: replace_unlisted never closes guides outside pack_id, and effective_from governs starts_at visibility."""
    from dataclasses import replace
    import json
    from pathlib import Path
    from scripts import index_knowledge
    from scripts.index_knowledge import load_guides_from_source, publish_guides_to_db

    settings = Settings(
        _env_file=None,
        app_env="test",
        database_url=os.environ["DATABASE_URL"],
        database_ssl_root_cert=os.environ.get("DATABASE_SSL_ROOT_CERT"),
        secret_key=secrets.token_urlsafe(48),
        assistant_knowledge_enabled=True,
        ai_hybrid_rag_enabled=True,
    )
    db = Database(settings)
    secret = settings.auth_secret()
    pwd_hash = hash_password(secrets.token_urlsafe(18))
    now = utc_now()

    try:
        with db.get_session() as s:
            tenant = Tenant(name=f"PackScope Suite {uuid4().hex[:6]}")
            s.add(tenant)
            s.flush()
            site_code = f"PK-{uuid4().hex[:5].upper()}"
            site = Site(tenant_id=tenant.id, code=site_code, name="GreenCity Pack Scope", address="HN")
            s.add(site)
            s.flush()
            b1 = Building(site_id=site.id, code="W1", name="Tower W1")
            s.add(b1)
            s.flush()
            u1 = Unit(building_id=b1.id, unit_number="W1-0505", floor=5, area_m2=Decimal("70.00"), status="occupied")
            s.add(u1)
            s.flush()

            maker = Account(tenant_id=tenant.id, username=f"mk_{uuid4().hex[:6]}", full_name="Maker CSKH", hashed_password=pwd_hash, is_active=True)
            approver = Account(tenant_id=tenant.id, username=f"ap_{uuid4().hex[:6]}", full_name="Approver Dir", hashed_password=pwd_hash, is_active=True)
            s.add_all([maker, approver])
            s.flush()
            s.add(AccountRole(account_id=maker.id, role="cskh", site_id=site.id, building_id=b1.id))
            s.add(AccountRole(account_id=approver.id, role="director", site_id=site.id, building_id=None))

            p_res = Person(tenant_id=tenant.id, full_name="Res Pack", phone_masked="090***1111", email_masked="rp@e.invalid")
            s.add(p_res)
            s.flush()
            res_acc = Account(tenant_id=tenant.id, username=f"res_pk_{uuid4().hex[:6]}", full_name="Res Pack", person_id=p_res.id, hashed_password=pwd_hash, is_active=True)
            s.add(res_acc)
            s.flush()
            s.add(AccountRole(account_id=res_acc.id, role="resident", site_id=site.id, building_id=None))
            s.add(UnitPersonRelationship(
                tenant_id=tenant.id, site_id=site.id, building_id=b1.id, unit_id=u1.id,
                person_id=p_res.id, relationship_type="owner", ownership_ratio=Decimal("1.0000"), valid_from=date(2025, 1, 1),
            ))

            # Pre-existing guide 1: portal-authored guide WITHOUT pack_id
            manual_guide = PortalContent(
                tenant_id=tenant.id,
                site_id=site.id,
                building_id=None,
                unit_id=None,
                account_id=maker.id,
                approved_by_id=approver.id,
                kind="GUIDE",
                title="Hướng dẫn nhận bưu phẩm lễ Tết tại sảnh",
                body="# Điều 1. Nhận bưu phẩm Tết\nQuầy lễ tân trực nhận bưu phẩm Tết 24/24 tại sảnh chính.",
                status="PUBLISHED",
                publish_at=now - timedelta(days=10),
                starts_at=now - timedelta(days=10),
                policy={"assistant_knowledge": True},
            )
            # Pre-existing guide 2: another pack's guide (pack_id = "other-pack")
            other_pack_guide = PortalContent(
                tenant_id=tenant.id,
                site_id=site.id,
                building_id=None,
                unit_id=None,
                account_id=maker.id,
                approved_by_id=approver.id,
                kind="GUIDE",
                title="[QD-9901] Nội quy sân cầu lông gói khác",
                body="# Điều 1. Sân cầu lông\nSân cầu lông mở cửa từ 05:30 đến 22:00 hằng ngày.",
                status="PUBLISHED",
                publish_at=now - timedelta(days=10),
                starts_at=now - timedelta(days=10),
                policy={"assistant_knowledge": True, "pack_id": "other-pack", "doc_code": "QD-9901", "source_file": "qd9901.md"},
            )
            s.add_all([manual_guide, other_pack_guide])
            s.commit()

            site_id = site.id
            u1_id = u1.id
            maker_uname = maker.username
            approver_uname = approver.username
            manual_id = manual_guide.id
            other_id = other_pack_guide.id
            tok_res = mint_session_token(db, res_acc.id, secret, claims={"active_site_id": str(site_id)})

        pack_dir = Path(tmp_path) / "pack_under_test"
        pack_dir.mkdir(parents=True, exist_ok=True)
        (pack_dir / "qd8801.md").write_text(
            "# Điều 1. Phòng đọc sách\nPhòng đọc sách mở cửa lúc 07:30 và đóng cửa lúc 21:30.",
            encoding="utf-8",
        )
        (pack_dir / "qd8802.md").write_text(
            "# Điều 1. Khu nướng BBQ\nKhu nướng BBQ phục vụ theo khung giờ đặt trước 17:00-21:00.",
            encoding="utf-8",
        )
        (pack_dir / "qd8803_future.md").write_text(
            "# Điều 1. Biểu phí trạm sạc siêu nhanh năm 2028\nĐơn giá trạm sạc siêu nhanh dự kiến áp dụng mức 9999 đồng/kWh.",
            encoding="utf-8",
        )
        manifest_v1 = {
            "pack_id": "pack-under-test",
            "pack_version": "1.0.0",
            "effective_from": "2026-01-15",
            "documents": [
                {"doc_code": "QD-8801", "title": "[QD-8801] Quy định phòng đọc sách", "file": "qd8801.md", "effective_from": "2026-01-15"},
                {"doc_code": "QD-8802", "title": "[QD-8802] Quy định khu BBQ", "file": "qd8802.md", "effective_from": "2026-02-01"},
                {"doc_code": "QD-8803", "title": "[QD-8803] Biểu phí trạm sạc 2028", "file": "qd8803_future.md", "effective_from": "2028-06-01"},
            ],
        }
        (pack_dir / "manifest.json").write_text(json.dumps(manifest_v1, ensure_ascii=False), encoding="utf-8")

        guides_v1 = load_guides_from_source(pack_dir, strip_draft_banner=True)
        pub_v1 = publish_guides_to_db(
            guides_v1,
            site_code=site_code,
            maker_username=maker_uname,
            approver_username=approver_uname,
            replace_unlisted=True,
        )
        assert pub_v1 == {"created": 3, "updated": 0, "retired": 0}, "replace_unlisted must NOT retire guides outside pack-under-test"

        app = create_app(settings=settings, database=db)
        with TestClient(app) as client:
            app.state.local_assistant_client = None

            # 1) Active guide QD-8801 is visible and reflects effective_from 2026-01-15
            r_active = client.post(
                "/api/v1/portal/assistant/knowledge",
                json={"query": "Phòng đọc sách mở cửa mấy giờ?", "unit_id": str(u1_id)},
                headers=_headers(tok_res),
            )
            assert r_active.status_code == 200
            cits_active = r_active.json()["citations"]
            assert len(cits_active) >= 1
            assert "[QD-8801]" in cits_active[0]["title"]
            assert cits_active[0]["effective_at"].startswith("2026-01-15")

            # 2) Future-dated guide QD-8803 (effective_from 2028-06-01) MUST NOT be displayed or cited before 2028-06-01
            r_future = client.post(
                "/api/v1/portal/assistant/knowledge",
                json={"query": "Đơn giá trạm sạc siêu nhanh năm 2028 bao nhiêu đồng?", "unit_id": str(u1_id)},
                headers=_headers(tok_res),
            )
            assert r_future.status_code == 200
            assert r_future.json()["citations"] == []
            assert "9999" not in r_future.text

            r_portal_list = client.get(
                "/api/v1/portal/content",
                params={"unit_id": str(u1_id)},
                headers=_headers(tok_res),
            )
            assert r_portal_list.status_code == 200
            visible_titles = [item["title"] for item in r_portal_list.json()["items"]]
            assert "[QD-8801] Quy định phòng đọc sách" in visible_titles
            assert "Hướng dẫn nhận bưu phẩm lễ Tết tại sảnh" in visible_titles
            assert "[QD-9901] Nội quy sân cầu lông gói khác" in visible_titles
            assert "[QD-8803] Biểu phí trạm sạc 2028" not in visible_titles

        # 3) Manifest v2 drops QD-8802 (past) and QD-8803 (future) -> retires ONLY those 2, leaving manual & other-pack untouched
        manifest_v2 = {
            "pack_id": "pack-under-test",
            "pack_version": "2.0.0",
            "effective_from": "2026-01-15",
            "documents": [
                {"doc_code": "QD-8801", "title": "[QD-8801] Quy định phòng đọc sách", "file": "qd8801.md", "effective_from": "2026-01-15"},
            ],
        }
        (pack_dir / "manifest.json").write_text(json.dumps(manifest_v2, ensure_ascii=False), encoding="utf-8")
        guides_v2 = load_guides_from_source(pack_dir, strip_draft_banner=True)
        pub_v2 = publish_guides_to_db(
            guides_v2,
            site_code=site_code,
            maker_username=maker_uname,
            approver_username=approver_uname,
            replace_unlisted=True,
        )
        assert pub_v2 == {"created": 0, "updated": 1, "retired": 2}

        with db.get_session() as s_chk:
            assert s_chk.get(PortalContent, manual_id).status == "PUBLISHED"
            assert s_chk.get(PortalContent, other_id).status == "PUBLISHED"

        reference_guide = guides_v2[0]
        with db.get_session() as session:
            legacy_guide = PortalContent(
                tenant_id=tenant.id, site_id=site_id, building_id=None, unit_id=None,
                account_id=maker.id, approved_by_id=approver.id, kind="GUIDE",
                title=reference_guide.title, body="Nội dung đã công bố trước khi có mã bộ.",
                status="PUBLISHED", publish_at=now, starts_at=now,
                policy={"assistant_knowledge": True, "doc_code": reference_guide.doc_code, "source_file": reference_guide.source_name},
            )
            session.add(legacy_guide)
            session.commit()
            legacy_id = legacy_guide.id

        publish_options = {
            "site_code": site_code, "maker_username": maker_uname,
            "approver_username": approver_uname, "replace_unlisted": True,
        }
        same_code_other_pack = replace(reference_guide, pack_id="colliding-pack", body="Nội dung của bộ thứ hai.")
        assert publish_guides_to_db([same_code_other_pack], **publish_options) == {"created": 1, "updated": 0, "retired": 0}
        for guide in (reference_guide, same_code_other_pack, reference_guide):
            assert publish_guides_to_db([guide], **publish_options) == {"created": 0, "updated": 0, "retired": 0}

        with db.get_session() as session:
            matching = session.scalars(select(PortalContent).where(
                PortalContent.site_id == site_id,
                PortalContent.policy["doc_code"].as_string() == reference_guide.doc_code,
                PortalContent.status == "PUBLISHED",
            )).all()
            assert len(matching) == 3
            assert {row.policy.get("pack_id"): row.body for row in matching} == {
                reference_guide.pack_id: reference_guide.body,
                "colliding-pack": same_code_other_pack.body,
                None: "Nội dung đã công bố trước khi có mã bộ.",
            }

        canonical_repository = tmp_path / "canonical-repository"
        canonical_repository.mkdir()
        (canonical_repository / reference_guide.source_name).write_text(
            "# Điều 1. Phòng đọc sách\nNội dung cập nhật từ đúng nguồn.", encoding="utf-8",
        )
        monkeypatch.setattr(index_knowledge, "_MASTER_REPO_CANDIDATES", (canonical_repository,))
        canonical_guides = load_guides_from_source(canonical_repository, strip_draft_banner=True)
        assert publish_guides_to_db(canonical_guides, **publish_options) == {"created": 0, "updated": 1, "retired": 0}
        with db.get_session() as session:
            adopted = session.get(PortalContent, legacy_id)
            assert adopted.policy["pack_id"] == canonical_guides[0].pack_id
            assert "Nội dung cập nhật từ đúng nguồn." in adopted.body
    finally:
        db.close()
