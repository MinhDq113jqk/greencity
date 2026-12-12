"""End-to-end PostgreSQL acceptance verification for Parts 1, 2, and 3 of the GreenCity Plan.

Covers:
- Part 1: Three schema 0044 upgrade paths (fresh -> 0044, 0042 -> 0043 -> 0044, idempotent repeat on 0044),
  Alembic schema drift check, /api/v1/readiness == 0044, and 2-building role authentication matrix.
- Part 2: All 7 invoice payment scenarios with exact reconciliation figures and restart verification.
- Part 3: All 6 internal commercial business scenarios including cross-building RBAC and real PG concurrency.
"""

from __future__ import annotations

from base64 import b64encode
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
from threading import Barrier
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
import httpx
from pydantic import SecretStr
import pytest
from sqlalchemy import func, inspect, select, text
from sqlalchemy.engine import make_url

from app.api.health import EXPECTED_SCHEMA_REVISION
from app.core.config import Settings
from app.core.database import Database
from app.core.security import hash_password
from app.main import create_app
from app.models.account import Account, AccountRole
from app.models.billing import (
    AccountingPeriod,
    ArLedgerEntry,
    BillingAccount,
    BillingInvoice,
    BillingRun,
    FeePolicy,
    FeePolicyVersion,
    OverpaymentCredit,
    Payment,
    PaymentAllocation,
    UnmatchedPayment,
)
from app.models.building import Building
from app.models.commercial_business import (
    CommercialBusiness,
    CommercialBusinessEvent,
    CommercialBusinessLicense,
    CommercialComplianceTask,
)
from app.models.person import Person, UnitPersonRelationship
from app.models.property import PropertyNode
from app.models.resident_portal import PortalPaymentIntent
from app.models.site import Site
from app.models.tenant import Tenant
from app.models.unit import Unit
from app.services import vietqr, vnpay
from app.services.commercial_business import business_date
from app.services.r2 import utc_now
from auth_test_support import mint_session_token
from scripts.test_migration_0018 import _assert_isolated
from scripts.migration_fixtures import add_legacy
from scripts.test_migration_0023 import _migrate
from test_portal_workflows import post
from test_step1_fee_proration import concurrent_case
from test_steps2_3 import controlled_case, draft, execute, finance, issue, payment as cash_payment

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("GREENCITY_ISOLATED_SECURITY_TESTS") != "1",
        reason="Run via scripts/test_isolated.py on disposable PostgreSQL cluster",
    ),
]

MINIMAL_PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


def _record_evidence(section: str, payload: dict) -> None:
    report_path = os.getenv("ACCEPTANCE_EVIDENCE_PATH")
    if not report_path:
        return
    target = Path(report_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    current = {}
    if target.is_file():
        try:
            current = json.loads(target.read_text(encoding="utf-8"))
        except Exception:
            current = {}
    current[section] = payload
    target.write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")


def _headers(token: str, *, idem: str | None = None) -> dict[str, str]:
    out = {"Authorization": f"Bearer {token}"}
    if idem:
        out["Idempotency-Key"] = idem
    return out


def test_part1_three_migration_paths_drift_readiness_and_role_logins():
    """Part 1: Verify fresh->0044, 0042->0043->0044, 0044->0044 repeat, drift check, readiness & role logins."""
    original_url = os.environ["DATABASE_URL"]
    _assert_isolated(original_url)
    control = Database(Settings())
    db_fresh = f"gc_acc_fresh_{uuid4().hex[:10]}"
    db_step = f"gc_acc_step_{uuid4().hex[:10]}"

    with control.engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.execute(text(f'CREATE DATABASE "{db_fresh}"'))
        conn.execute(text(f'CREATE DATABASE "{db_step}"'))

    evidence: dict = {"migration_paths": {}, "role_logins": []}
    try:
        # Path A & C: Fresh empty DB -> 0044 -> repeat upgrade head on 0044 + drift check
        os.environ["DATABASE_URL"] = make_url(original_url).set(database=db_fresh).render_as_string(hide_password=False)
        _migrate("upgrade", "0044")
        fresh_db = Database(Settings())
        try:
            rev_after_fresh = fresh_db.current_revision()
            assert rev_after_fresh == "0044"
            _migrate("upgrade", "0044")
            rev_after_repeat = fresh_db.current_revision()
            assert rev_after_repeat == "0044"
            for _ in range(2):
                _migrate("upgrade", "head")
                assert fresh_db.current_revision() == EXPECTED_SCHEMA_REVISION
            drift = subprocess.run(
                [sys.executable, "-m", "scripts.migrate", "check"],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                check=False,
            )
            assert drift.returncode == 0, drift.stdout
            evidence["migration_paths"]["fresh_to_0044"] = {
                "status": "PASS",
                "revision": rev_after_fresh,
            }
            evidence["migration_paths"]["repeat_on_0044"] = {
                "status": "PASS",
                "revision": rev_after_repeat,
            }
            evidence["migration_paths"]["repeat_on_head"] = {
                "status": "PASS",
                "revision": fresh_db.current_revision(),
                "drift_check": drift.stdout.strip(),
            }
        finally:
            fresh_db.close()

        # Path B: Sequential 0042 -> 0043 -> 0044 with synthetic records across upgrades
        os.environ["DATABASE_URL"] = make_url(original_url).set(database=db_step).render_as_string(hide_password=False)
        _migrate("upgrade", "0042")
        step_db = Database(Settings())
        try:
            assert step_db.current_revision() == "0042"
            with step_db.get_session() as s:
                t = Tenant(name="Step Tenant " + uuid4().hex[:6])
                s.add(t)
                s.flush()
                site = Site(tenant_id=t.id, code="ST-" + uuid4().hex[:6].upper(), name="Step Site", address="HN")
                s.add(site)
                s.flush()
                b1 = Building(site_id=site.id, code="TW-A", name="Tòa A")
                b2 = Building(site_id=site.id, code="TW-B", name="Tòa B")
                s.add_all([b1, b2])
                s.flush()
                u_a = Unit(building_id=b1.id, unit_number="A-101", floor=1, area_m2=70, status="occupied")
                u_b = Unit(building_id=b2.id, unit_number="B-201", floor=2, area_m2=75, status="occupied")
                actor = Account(
                    tenant_id=t.id,
                    username="step_actor_" + uuid4().hex[:6],
                    full_name="Step Actor",
                    hashed_password="token-only-test-account",
                )
                s.add_all([u_a, u_b, actor])
                s.flush()
                scope_a = dict(tenant_id=t.id, site_id=site.id, building_id=b1.id)
                ba = BillingAccount(**scope_a, unit_id=u_a.id, account_number="BA-STEP-01", opened_on=date(2026, 1, 1))
                pol = FeePolicy(**scope_a, code="FP-STEP", name="Step Fee Policy")
                per = AccountingPeriod(
                    **scope_a, period_key="2026-12", period_start=date(2026, 12, 1), period_end=date(2026, 12, 31)
                )
                s.add_all([ba, pol, per])
                s.flush()
                ver = add_legacy(
                    s, FeePolicyVersion, **scope_a, fee_policy_id=pol.id, version_number=1,
                    effective_from=date(2026, 1, 1), unit_rate_vnd=10000, basis="FIXED_UNIT", rounding_unit_vnd=1,
                )
                s.flush()
                run = BillingRun(
                    **scope_a, accounting_period_id=per.id, fee_policy_version_id=ver.id,
                    run_key="RUN-STEP", status="POSTED", initiated_by_id=actor.id,
                )
                s.add(run)
                s.flush()
                inv = add_legacy(
                    s, BillingInvoice, **scope_a, billing_account_id=ba.id, billing_run_id=run.id,
                    accounting_period_id=per.id, invoice_number="INV-STEP-0042", status="ISSUED",
                    total_vnd=500_000, outstanding_vnd=500_000,
                )
                intent = add_legacy(
                    s, PortalPaymentIntent, **scope_a, unit_id=u_a.id, account_id=actor.id,
                    invoice_id=inv.id, reference="REFSTEP0042", provider="VIETQR",
                    amount_vnd=500_000, status="PENDING", expires_at=datetime.now(UTC) + timedelta(minutes=15),
                )
                s.commit()
                intent_id, inv_id_str = intent.id, str(inv.id)
                tenant_id, site_id, b1_id, b2_id, u_a_id, u_b_id = t.id, site.id, b1.id, b2.id, u_a.id, u_b.id

            _migrate("upgrade", "0043")
            assert step_db.current_revision() == "0043"
            with step_db.engine.connect() as conn:
                backfilled = conn.execute(
                    text("SELECT invoice_ids, allow_partial FROM greencity.portal_payment_intents WHERE id = :id"),
                    {"id": intent_id},
                ).one()
                assert list(backfilled[0]) == [inv_id_str] and backfilled[1] is False

            _migrate("upgrade", "0044")
            assert step_db.current_revision() == "0044"
            tables_0044 = set(inspect(step_db.engine).get_table_names(schema="greencity"))
            assert "commercial_businesses" in tables_0044 and "commercial_compliance_tasks" in tables_0044
            evidence["migration_paths"]["step_0042_0043_0044"] = {
                "status": "PASS",
                "backfilled_intent_invoice_ids": [inv_id_str],
                "final_revision": "0044",
                "commercial_tables_present": True,
            }

            _migrate("upgrade", "head")
            assert step_db.current_revision() == EXPECTED_SCHEMA_REVISION

            # Verify /api/v1/readiness and real /api/v1/auth/login across all required roles & 2 buildings
            shared_pw = secrets.token_urlsafe(28) + "aA1!"
            pw_hash = hash_password(shared_pw)
            role_accounts: list[tuple[str, str]] = []
            with step_db.get_session() as s:
                def mk_staff(uname: str, role_name: str, b_id: UUID | None):
                    acc = Account(
                        tenant_id=tenant_id, username=uname, full_name=f"Role {uname}",
                        hashed_password=pw_hash, is_active=True,
                    )
                    s.add(acc)
                    s.flush()
                    s.add(AccountRole(account_id=acc.id, role=role_name, site_id=site_id, building_id=b_id))
                    role_accounts.append((uname, role_name))
                    return acc

                def mk_resident(uname: str, b_id: UUID, u_id: UUID):
                    p = Person(tenant_id=tenant_id, full_name=f"Res {uname}", phone_masked="090***0000", email_masked="r@e.invalid")
                    s.add(p)
                    s.flush()
                    acc = Account(
                        tenant_id=tenant_id, username=uname, full_name=f"Res {uname}",
                        person_id=p.id, hashed_password=pw_hash, is_active=True,
                    )
                    s.add(acc)
                    s.flush()
                    s.add(AccountRole(account_id=acc.id, role="resident", site_id=site_id, building_id=None))
                    s.add(UnitPersonRelationship(
                        tenant_id=tenant_id, site_id=site_id, building_id=b_id, unit_id=u_id,
                        person_id=p.id, relationship_type="owner", ownership_ratio=Decimal("1.0000"),
                        valid_from=date(2025, 1, 1),
                    ))
                    role_accounts.append((uname, "resident"))
                    return acc

                comm_a = mk_staff("acc_comm_a", "commercial_manager", b1_id)
                mk_staff("acc_accountant_a", "accountant", b1_id)
                mk_staff("acc_director_site", "director", None)
                mk_resident("acc_resident_a", b1_id, u_a_id)
                mk_resident("acc_resident_b", b2_id, u_b_id)
                shop_node = PropertyNode(
                    tenant_id=tenant_id, site_id=site_id, building_id=b1_id, account_id=comm_a.id,
                    kind="COMMERCIAL_SPACE", code="SHOP-A-01", name="Shop A-01", status="ACTIVE", data={},
                )
                s.add(shop_node)
                s.commit()
                shop_node_id = shop_node.id

            settings = Settings()
            app = create_app(settings=settings, database=step_db)
            with TestClient(app) as client:
                readiness = client.get("/api/v1/readiness")
                assert readiness.status_code == 200
                assert readiness.json() == {
                    "status": "ready",
                    "database": "connected",
                    "schema_revision": EXPECTED_SCHEMA_REVISION,
                }
                evidence["readiness"] = readiness.json()

                # Provision merchant via real counter invitation and login all 6 role accounts
                comm_login = client.post("/api/v1/auth/login", json={"username": "acc_comm_a", "password": shared_pw})
                assert comm_login.status_code == 200, comm_login.text
                comm_tok = comm_login.json()["access_token"]

                biz = client.post(
                    "/api/v1/commercial/businesses",
                    headers=_headers(comm_tok),
                    json={
                        "building_id": str(b1_id),
                        "property_node_id": str(shop_node_id),
                        "representative_name": "Đại diện Mẫu",
                        "representative_phone": "0912345000",
                        "identity_reference": "0109998887",
                        "brand_name": "Cửa hàng Mẫu Tòa A",
                        "legal_name": "Công ty TNHH Mẫu Tòa A",
                        "tax_code": "0109998887",
                        "category": "RETAIL",
                        "area_m2": "60.00",
                    },
                )
                assert biz.status_code == 201, biz.text
                inv_resp = client.post(
                    f"/api/v1/commercial/businesses/{biz.json()['id']}/invitations",
                    headers=_headers(comm_tok),
                    json={"username": "acc_merchant_a", "verification_reference": "FM-0404-STEP"},
                )
                assert inv_resp.status_code == 201, inv_resp.text
                acc_inv = client.post(
                    f"/api/v1/portal/invitations/{inv_resp.json()['invitation']['id']}/accept",
                    json={"token": inv_resp.json()["activation_token"], "password": shared_pw},
                )
                assert acc_inv.status_code == 200, acc_inv.text
                role_accounts.append(("acc_merchant_a", "merchant"))

                for uname, expected_role in role_accounts:
                    lg = client.post("/api/v1/auth/login", json={"username": uname, "password": shared_pw})
                    assert lg.status_code == 200, f"{uname}: {lg.text}"
                    me = client.get("/api/v1/auth/me", headers=_headers(lg.json()["access_token"]))
                    assert me.status_code == 200
                    assert expected_role in me.json()["roles"]
                    evidence["role_logins"].append({
                        "username": uname,
                        "expected_role": expected_role,
                        "verified_roles": me.json()["roles"],
                        "active_site_id": me.json()["active_site_id"],
                    })
        finally:
            step_db.close()
    finally:
        os.environ["DATABASE_URL"] = original_url
        with control.engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{db_fresh}"'))
            conn.execute(text(f'DROP DATABASE IF EXISTS "{db_step}"'))
        control.close()

    _record_evidence("part1", evidence)


def test_part2_all_seven_invoice_payment_scenarios(controlled_case, monkeypatch):
    """Part 2: Verify all 7 invoice payment & reconciliation scenarios with exact plan amounts."""
    case = controlled_case
    settings = case["settings"]
    settings.vietqr_enabled = True
    settings.vietqr_tenant_id = case["tenant"].id
    settings.vietqr_service_account_id = case["maker"].id
    settings.vietqr_api_username = "synthetic-merchant"
    settings.vietqr_api_password = SecretStr(secrets.token_urlsafe(32))
    settings.vietqr_bank_code = "MB"
    settings.vietqr_bank_account = SecretStr("0000123456")
    settings.vietqr_bank_name_on_account = "SYNTHETIC GREEN CITY"
    settings.vietqr_callback_username = "synthetic-vietqr"
    settings.vietqr_callback_password = SecretStr(secrets.token_urlsafe(32))
    settings.vietqr_callback_signing_key = SecretStr(secrets.token_urlsafe(32))

    vendor_token = secrets.token_urlsafe(32)
    real_client = httpx.Client

    def vendor(request):
        if request.url.path == "/vqr/api/token_generate":
            return httpx.Response(200, json={"access_token": vendor_token})
        body = json.loads(request.content)
        return httpx.Response(200, json={**body, "qrCode": "000201" + ("0123456789" * 12)})

    monkeypatch.setattr(vietqr.httpx, "Client", lambda **kw: real_client(transport=httpx.MockTransport(vendor), **kw))

    base_invoice_id = issue(case, draft(case))["issued_invoice_ids"][0]
    now = datetime.now(UTC)
    today = now.astimezone(vnpay.VN_TIMEZONE).date()

    with case["database"].get_session() as s:
        base_inv = s.get(BillingInvoice, UUID(base_invoice_id))
        run_id = base_inv.billing_run_id
        # Ensure today's date falls in an OPEN AccountingPeriod for Building 1
        if not (case["period"].period_start <= today <= case["period"].period_end):
            active_period = AccountingPeriod(
                tenant_id=case["tenant"].id, site_id=case["site"].id, building_id=case["building"].id,
                period_key=today.isoformat(), period_start=today, period_end=today, cutoff_at=now + timedelta(days=1),
            )
            s.add(active_period)
            s.flush()
            active_period_id = active_period.id
        else:
            active_period_id = case["period"].id

        inv_period_id = case["period"].id

        def mk_invoice(code: str, amount: int, due_offset: int, *, b_id=case["building"].id, ba_id=case["billing_account"].id, p_id=inv_period_id) -> BillingInvoice:
            inv = BillingInvoice(
                tenant_id=case["tenant"].id,
                site_id=case["site"].id,
                building_id=b_id,
                billing_account_id=ba_id,
                billing_run_id=run_id,
                accounting_period_id=p_id,
                invoice_number=code,
                supplemental=True,
                issued_on=today - timedelta(days=10),
                due_on=today + timedelta(days=due_offset),
                status="ISSUED",
                total_vnd=amount,
                outstanding_vnd=amount,
                responsibility_snapshot=base_inv.responsibility_snapshot,
            )
            s.add(inv)
            s.flush()
            s.add(ArLedgerEntry(
                tenant_id=case["tenant"].id, site_id=case["site"].id, building_id=b_id,
                billing_account_id=ba_id, accounting_period_id=p_id,
                entry_type="INVOICE_ISSUED", source_type="INVOICE", source_id=inv.id,
                debit_vnd=amount, credit_vnd=0, effective_at=now, created_by_id=case["maker"].id,
            ))
            return inv

        inv_1m = mk_invoice("INV-PLAN-1000K", 1_000_000, 5)
        inv_350k = mk_invoice("INV-PLAN-350K", 350_000, 3)
        inv_650k = mk_invoice("INV-PLAN-650K", 650_000, 7)
        inv_mismatch = mk_invoice("INV-PLAN-MISMATCH", 500_000, 6)
        inv_late = mk_invoice("INV-PLAN-AFTER-SETTLE", 450_000, 4)

        # Building 2 setup with its own resident, accountant, unit, and invoice
        b2 = Building(site_id=case["site"].id, code="TW-B2", name="Tòa B2 Đối Chứng")
        s.add(b2)
        s.flush()
        u_b2 = Unit(building_id=b2.id, unit_number="B2-808", floor=8, area_m2=68, status="occupied")
        p_b2 = Person(tenant_id=case["tenant"].id, full_name="Cư dân Tòa B2", phone_masked="091***2222", email_masked="b2@e.invalid")
        s.add_all([u_b2, p_b2])
        s.flush()
        res_b2 = Account(tenant_id=case["tenant"].id, username="res_b2_" + uuid4().hex[:6], full_name="Cư dân Tòa B2", person_id=p_b2.id, hashed_password="token-only-test-account", is_active=True)
        acc_b2 = Account(tenant_id=case["tenant"].id, username="acc_b2_" + uuid4().hex[:6], full_name="Kế toán Tòa B2", hashed_password="token-only-test-account", is_active=True)
        s.add_all([res_b2, acc_b2])
        s.flush()
        s.add_all([
            AccountRole(account_id=res_b2.id, site_id=case["site"].id, role="resident", building_id=None),
            AccountRole(account_id=acc_b2.id, site_id=case["site"].id, role="accountant", building_id=b2.id),
            UnitPersonRelationship(
                tenant_id=case["tenant"].id, site_id=case["site"].id, building_id=b2.id, unit_id=u_b2.id,
                person_id=p_b2.id, relationship_type="owner", ownership_ratio=Decimal("1.0000"), valid_from=date(2025, 1, 1),
            ),
        ])
        s.commit()

        inv_1m_id = str(inv_1m.id)
        inv_350k_id = str(inv_350k.id)
        inv_650k_id = str(inv_650k.id)
        inv_mismatch_id = str(inv_mismatch.id)
        inv_late_id = str(inv_late.id)
        res_b2_id, acc_b2_id, u_b2_id = res_b2.id, acc_b2.id, str(u_b2.id)
        active_period_str = str(active_period_id)

    client = case["client"]
    unit_id = str(case["unit"].id)
    res_b2_headers = {"Authorization": "Bearer " + mint_session_token(
        case["database"], res_b2_id, settings.auth_secret(), claims={"active_site_id": str(case["site"].id)}
    )}
    acc_b2_headers = {"Authorization": "Bearer " + mint_session_token(
        case["database"], acc_b2_id, settings.auth_secret(), claims={"active_site_id": str(case["site"].id)}
    )}

    basic = b64encode(f"{settings.vietqr_callback_username}:{settings.vietqr_callback_password.get_secret_value()}".encode())
    cb_token = client.post(
        "/api/v1/portal/payments/vietqr/api/token_generate",
        headers={"Authorization": "Basic " + basic.decode()},
    ).json()["access_token"]
    cb_auth = {"Authorization": "Bearer " + cb_token}
    sync_url = "/api/v1/portal/payments/vietqr/bank/api/transaction-sync"
    bank_acc = settings.vietqr_bank_account.get_secret_value()

    evidence: dict = {"scenarios": []}

    # --- Scenario 2.1: Thanh toán một phần (1.000.000 -> trả 400.000, còn 600.000) ---
    r_p1 = post(case, "/payment-intents", {
        "unit_id": unit_id,
        "invoice_ids": [inv_1m_id],
        "provider": "VIETQR",
        "expected_amount_vnd": 1_000_000,
        "amount_vnd": 400_000,
    })
    assert r_p1.status_code == 201, r_p1.text
    intent_p1 = r_p1.json()
    tx_p1 = f"TX-PARTIAL-{uuid4().hex[:8].upper()}"
    ts_p1 = int(datetime.now(UTC).timestamp() * 1000)
    cb_p1 = client.post(sync_url, headers=cb_auth, json={
        "bankaccount": bank_acc, "amount": 400_000, "transType": "C",
        "orderId": intent_p1["reference"], "transactionid": tx_p1, "transactiontime": ts_p1,
    })
    assert cb_p1.status_code == 200, cb_p1.text
    with case["database"].get_session() as s:
        row_1m = s.get(BillingInvoice, UUID(inv_1m_id))
        pay_p1 = s.scalars(select(Payment).where(Payment.source_reference == f"VIETQR:{tx_p1}")).all()
        assert len(pay_p1) == 1 and pay_p1[0].amount_vnd == 400_000
        assert row_1m.status == "PARTIALLY_PAID" and row_1m.outstanding_vnd == 600_000
    evidence["scenarios"].append({
        "scenario": "2.1 Thanh toán một phần",
        "invoice": "INV-PLAN-1000K",
        "transaction_id": tx_p1,
        "before_vnd": 1_000_000,
        "paid_vnd": 400_000,
        "after_vnd": 600_000,
        "status": "PARTIALLY_PAID",
        "result": "PASS",
    })

    # --- Scenario 2.2: Thanh toán gộp (350.000 + 650.000 = 1.000.000) ---
    r_bundle = post(case, "/payment-intents", {
        "unit_id": unit_id,
        "invoice_ids": [inv_350k_id, inv_650k_id],
        "provider": "VIETQR",
        "expected_amount_vnd": 1_000_000,
        "amount_vnd": 1_000_000,
    })
    assert r_bundle.status_code == 201, r_bundle.text
    intent_bundle = r_bundle.json()
    tx_bundle = f"TX-BUNDLE-{uuid4().hex[:8].upper()}"
    ts_bundle = int(datetime.now(UTC).timestamp() * 1000)
    cb_bundle = client.post(sync_url, headers=cb_auth, json={
        "bankaccount": bank_acc, "amount": 1_000_000, "transType": "C",
        "orderId": intent_bundle["reference"], "transactionid": tx_bundle, "transactiontime": ts_bundle,
    })
    assert cb_bundle.status_code == 200, cb_bundle.text
    with case["database"].get_session() as s:
        r350 = s.get(BillingInvoice, UUID(inv_350k_id))
        r650 = s.get(BillingInvoice, UUID(inv_650k_id))
        pay_b = s.scalar(select(Payment).where(Payment.source_reference == f"VIETQR:{tx_bundle}"))
        allocs_b = s.scalars(select(PaymentAllocation).where(PaymentAllocation.payment_id == pay_b.id)).all()
        assert r350.status == "PAID" and r350.outstanding_vnd == 0
        assert r650.status == "PAID" and r650.outstanding_vnd == 0
        assert sum(a.amount_vnd for a in allocs_b) == pay_b.amount_vnd == 1_000_000
        alloc_map = {str(a.billing_invoice_id): a.amount_vnd for a in allocs_b}
        assert alloc_map == {inv_350k_id: 350_000, inv_650k_id: 650_000}
    evidence["scenarios"].append({
        "scenario": "2.2 Thanh toán gộp",
        "invoices": ["INV-PLAN-350K", "INV-PLAN-650K"],
        "transaction_id": tx_bundle,
        "paid_vnd": 1_000_000,
        "allocations_vnd": [350_000, 650_000],
        "after_vnd": [0, 0],
        "result": "PASS",
    })

    # --- Scenario 2.3: Gửi lại cùng giao dịch & kiểm tra sau khởi động lại dịch vụ ---
    replay_1 = client.post(sync_url, headers=cb_auth, json={
        "bankaccount": bank_acc, "amount": 1_000_000, "transType": "C",
        "orderId": intent_bundle["reference"], "transactionid": tx_bundle, "transactiontime": ts_bundle,
    })
    assert replay_1.status_code == 200 and replay_1.json() == cb_bundle.json()
    # Simulate service restart with a fresh FastAPI application bound to the same database
    restarted_app = create_app(settings=settings, database=case["database"])
    with TestClient(restarted_app) as restarted_client:
        replay_after_restart = restarted_client.post(sync_url, headers=cb_auth, json={
            "bankaccount": bank_acc, "amount": 1_000_000, "transType": "C",
            "orderId": intent_bundle["reference"], "transactionid": tx_bundle, "transactiontime": ts_bundle,
        })
        assert replay_after_restart.status_code == 200
    with case["database"].get_session() as s:
        pays_after = s.scalars(select(Payment).where(Payment.source_reference == f"VIETQR:{tx_bundle}")).all()
        allocs_after = s.scalars(select(PaymentAllocation).where(PaymentAllocation.payment_id == pays_after[0].id)).all()
        assert len(pays_after) == 1 and len(allocs_after) == 2
        assert s.get(BillingInvoice, UUID(inv_350k_id)).outstanding_vnd == 0
        assert s.get(BillingInvoice, UUID(inv_650k_id)).outstanding_vnd == 0
    evidence["scenarios"].append({
        "scenario": "2.3 Gửi lại cùng giao dịch (kèm khởi động lại ứng dụng)",
        "transaction_id": tx_bundle,
        "receipt_count_after_3_deliveries": 1,
        "allocation_count_after_3_deliveries": 2,
        "result": "PASS",
    })

    # --- Scenario 2.4: Số tiền hoặc mã tham chiếu lệch ---
    r_mis = post(case, "/payment-intents", {
        "unit_id": unit_id, "invoice_id": inv_mismatch_id, "provider": "VIETQR", "expected_amount_vnd": 500_000,
    })
    assert r_mis.status_code == 201
    intent_mis = r_mis.json()
    # Bad orderId rejected without mutating invoice
    bad_ref_cb = client.post(sync_url, headers=cb_auth, json={
        "bankaccount": bank_acc, "amount": 500_000, "transType": "C",
        "orderId": "UNKNOWNREF999", "transactionid": f"TX-BADREF-{uuid4().hex[:6]}",
        "transactiontime": int(datetime.now(UTC).timestamp() * 1000),
    })
    assert bad_ref_cb.status_code == 400
    # Amount mismatch (320.000 vs 500.000) -> enters RECONCILIATION queue; invoice still 500.000!
    tx_mis = f"TX-MISMATCH-{uuid4().hex[:8].upper()}"
    mis_cb = client.post(sync_url, headers=cb_auth, json={
        "bankaccount": bank_acc, "amount": 320_000, "transType": "C",
        "orderId": intent_mis["reference"], "transactionid": tx_mis,
        "transactiontime": int(datetime.now(UTC).timestamp() * 1000),
    })
    assert mis_cb.status_code == 200
    intent_mis_state = client.get(f"/api/v1/portal/payment-intents/{intent_mis['id']}", headers=case["auth"]["resident"]).json()
    assert intent_mis_state["status"] == "RECONCILIATION"
    with case["database"].get_session() as s:
        assert s.get(BillingInvoice, UUID(inv_mismatch_id)).outstanding_vnd == 500_000
    # Accountant reconciles the 320.000 transfer -> invoice drops cleanly to 180.000
    rec_resp = client.post(
        f"/api/v1/portal/payment-intents/{intent_mis['id']}/reconcile",
        headers={**case["auth"]["accountant"], "Idempotency-Key": f"rec-mis-{uuid4().hex}"},
        json={
            "action": "RECONCILE",
            "reason": "Đối soát xác nhận khoản chuyển thiếu 320.000 đồng",
            "expected_version": intent_mis_state["version"],
            "data": {"period_id": active_period_str},
        },
    )
    assert rec_resp.status_code == 200, rec_resp.text
    with case["database"].get_session() as s:
        assert s.get(BillingInvoice, UUID(inv_mismatch_id)).outstanding_vnd == 180_000
    evidence["scenarios"].append({
        "scenario": "2.4 Số tiền hoặc mã tham chiếu lệch",
        "invoice": "INV-PLAN-MISMATCH",
        "expected_vnd": 500_000,
        "received_vnd": 320_000,
        "balance_before_reconcile_vnd": 500_000,
        "balance_after_reconcile_vnd": 180_000,
        "result": "PASS",
    })

    # --- Scenario 2.5: Thu phần còn lại tại quầy (400.000 CK + 600.000 tiền mặt tại quầy = 1.000.000) ---
    cash_600 = cash_payment(case, 600_000, source="CASH")
    execute(case, finance(case, "ALLOCATE", cash_600["id"], 600_000, {
        "allocations": [{"invoice_id": inv_1m_id, "amount_vnd": 600_000}],
    }))
    with case["database"].get_session() as s:
        settled_1m = s.get(BillingInvoice, UUID(inv_1m_id))
        assert settled_1m.status == "PAID" and settled_1m.outstanding_vnd == 0
        alloc_rows = s.execute(
            select(Payment.payment_source, Payment.amount_vnd, PaymentAllocation.amount_vnd)
            .join(PaymentAllocation, PaymentAllocation.payment_id == Payment.id)
            .where(PaymentAllocation.billing_invoice_id == UUID(inv_1m_id))
            .order_by(Payment.created_at)
        ).all()
        assert [(r[0], r[2]) for r in alloc_rows] == [("GATEWAY", 400_000), ("CASH", 600_000)]
        assert sum(r[2] for r in alloc_rows) == 1_000_000
    evidence["scenarios"].append({
        "scenario": "2.5 Thu phần còn lại tại quầy",
        "invoice": "INV-PLAN-1000K",
        "channels": [{"source": "GATEWAY", "amount_vnd": 400_000}, {"source": "CASH", "amount_vnd": 600_000}],
        "total_collected_vnd": 1_000_000,
        "final_outstanding_vnd": 0,
        "status": "PAID",
        "result": "PASS",
    })

    # --- Scenario 2.6: Chứng từ sau tất toán & phân quyền tòa ---
    dl_owner = client.get(f"/api/v1/portal/invoices/{inv_1m_id}/download", params={"unit_id": unit_id}, headers=case["auth"]["resident"])
    assert dl_owner.status_code == 200 and len(dl_owner.content) > 50
    dl_other_res = client.get(f"/api/v1/portal/invoices/{inv_1m_id}/download", params={"unit_id": u_b2_id}, headers=res_b2_headers)
    assert dl_other_res.status_code == 404
    ar_other_acc = client.get("/api/v1/portal/finance/ar", params={"building_id": str(case["building"].id)}, headers=acc_b2_headers)
    assert ar_other_acc.status_code == 404
    evidence["scenarios"].append({
        "scenario": "2.6 Chứng từ sau tất toán & phân quyền tòa",
        "invoice": "INV-PLAN-1000K",
        "owner_download_status": dl_owner.status_code,
        "other_building_resident_status": dl_other_res.status_code,
        "other_building_accountant_status": ar_other_acc.status_code,
        "result": "PASS",
    })

    # --- Scenario 2.7: Giao dịch đến sau tất toán -> Ghi nhận vào số dư có của căn hộ ---
    r_late_intent = post(case, "/payment-intents", {
        "unit_id": unit_id, "invoice_id": inv_late_id, "provider": "VIETQR", "expected_amount_vnd": 450_000,
    })
    assert r_late_intent.status_code == 201
    late_intent = r_late_intent.json()
    # Settle INV-PLAN-AFTER-SETTLE at counter first
    cash_450 = cash_payment(case, 450_000, source="CASH")
    execute(case, finance(case, "ALLOCATE", cash_450["id"], 450_000, {
        "allocations": [{"invoice_id": inv_late_id, "amount_vnd": 450_000}],
    }))
    # Now bank transfer with new transaction code arrives using the payment reference of the settled invoice
    tx_late = f"TX-AFTER-SETTLE-{uuid4().hex[:8].upper()}"
    cb_late = client.post(sync_url, headers=cb_auth, json={
        "bankaccount": bank_acc, "amount": 450_000, "transType": "C",
        "orderId": late_intent["reference"], "transactionid": tx_late,
        "transactiontime": int(datetime.now(UTC).timestamp() * 1000),
    })
    assert cb_late.status_code == 200
    with case["database"].get_session() as s:
        pay_late = s.scalar(select(Payment).where(Payment.source_reference == f"VIETQR:{tx_late}"))
        assert pay_late is not None and pay_late.status == "OVERPAID"
        credit = s.scalar(select(OverpaymentCredit).where(OverpaymentCredit.payment_id == pay_late.id))
        assert credit is not None and credit.status == "OPEN" and credit.remaining_vnd == 450_000
    ar_view = client.get(
        "/api/v1/portal/finance/ar",
        params={"building_id": str(case["building"].id)},
        headers=case["auth"]["accountant"],
    ).json()
    assert ar_view["open_credits_vnd"] >= 450_000
    evidence["scenarios"].append({
        "scenario": "2.7 Giao dịch đến sau tất toán",
        "invoice": "INV-PLAN-AFTER-SETTLE",
        "transaction_id": tx_late,
        "payment_status": "OVERPAID",
        "overpayment_credit_vnd": 450_000,
        "apartment_open_credits_vnd": ar_view["open_credits_vnd"],
        "result": "PASS",
    })

    _record_evidence("part2", evidence)


def test_part3_all_six_commercial_business_scenarios():
    """Part 3: Verify all 6 internal commercial business scenarios including cross-building RBAC & concurrency."""
    settings = Settings()
    db = Database(settings)
    secret = settings.auth_secret()
    app = create_app(settings=settings, database=db)
    today = business_date()
    shared_pw = "CommAccept!2026#Safe"
    pw_hash = hash_password(shared_pw)
    evidence: dict = {"scenarios": []}

    try:
        with db.get_session() as s:
            tenant = Tenant(name=f"Comm Acceptance {uuid4().hex[:8]}")
            s.add(tenant)
            s.flush()
            site = Site(tenant_id=tenant.id, code=f"CA-{uuid4().hex[:5].upper()}", name="GreenCity Acceptance", address="HN")
            s.add(site)
            s.flush()
            b1 = Building(site_id=site.id, code="TW-W1", name="Tòa Tháp W1")
            b2 = Building(site_id=site.id, code="TW-W2", name="Tòa Tháp W2")
            s.add_all([b1, b2])
            s.flush()
            u1 = Unit(building_id=b1.id, unit_number="W1-501", floor=5, area_m2=72, status="occupied")
            u2 = Unit(building_id=b2.id, unit_number="W2-601", floor=6, area_m2=72, status="occupied")
            s.add_all([u1, u2])
            s.flush()

            def mk_staff(role_name: str, b_id: UUID | None) -> Account:
                acc = Account(
                    tenant_id=tenant.id, username=f"{role_name}_{uuid4().hex[:6]}",
                    full_name=f"Staff {role_name}", hashed_password=pw_hash, is_active=True,
                )
                s.add(acc)
                s.flush()
                s.add(AccountRole(account_id=acc.id, role=role_name, site_id=site.id, building_id=b_id))
                return acc

            comm_b1 = mk_staff("commercial_manager", b1.id)
            tech_b1 = mk_staff("technical_lead", b1.id)
            dir_b1 = mk_staff("director", b1.id)
            comm_b2 = mk_staff("commercial_manager", b2.id)
            dir_b2 = mk_staff("director", b2.id)

            p_res = Person(tenant_id=tenant.id, full_name="Cư dân W1", phone_masked="090***8888", email_masked="w1@e.invalid")
            s.add(p_res)
            s.flush()
            res_w1 = Account(
                tenant_id=tenant.id, username=f"res_w1_{uuid4().hex[:6]}", full_name="Cư dân W1",
                person_id=p_res.id, hashed_password=pw_hash, is_active=True,
            )
            s.add(res_w1)
            s.flush()
            s.add_all([
                AccountRole(account_id=res_w1.id, role="resident", site_id=site.id, building_id=None),
                UnitPersonRelationship(
                    tenant_id=tenant.id, site_id=site.id, building_id=b1.id, unit_id=u1.id,
                    person_id=p_res.id, relationship_type="owner", ownership_ratio=Decimal("1.0000"),
                    valid_from=date(2025, 1, 1),
                ),
            ])

            nodes = [
                PropertyNode(
                    tenant_id=tenant.id, site_id=site.id, building_id=b1.id, account_id=comm_b1.id,
                    kind="COMMERCIAL_SPACE", code=f"SHOP-W1-0{i}", name=f"Shop W1-0{i}", status="ACTIVE", data={},
                )
                for i in range(1, 5)
            ]
            s.add_all(nodes)
            s.commit()
            site_id, b1_id = site.id, b1.id
            node_ids = [n.id for n in nodes]
            tok_comm_b1 = mint_session_token(db, comm_b1.id, secret, claims={"active_site_id": str(site_id)})
            tok_tech_b1 = mint_session_token(db, tech_b1.id, secret, claims={"active_site_id": str(site_id)})
            tok_dir_b1 = mint_session_token(db, dir_b1.id, secret, claims={"active_site_id": str(site_id)})
            tok_comm_b2 = mint_session_token(db, comm_b2.id, secret, claims={"active_site_id": str(site_id)})
            tok_dir_b2 = mint_session_token(db, dir_b2.id, secret, claims={"active_site_id": str(site_id)})
            tok_res_w1 = mint_session_token(db, res_w1.id, secret, claims={"active_site_id": str(site_id)})

        with TestClient(app) as c:
            # --- Scenario 3.1: Mời và kích hoạt đại diện + chặn dùng lại lời mời ---
            biz1 = c.post(
                "/api/v1/commercial/businesses",
                headers=_headers(tok_comm_b1),
                json={
                    "building_id": str(b1_id),
                    "property_node_id": str(node_ids[0]),
                    "representative_name": "Nguyễn Đại Diện",
                    "representative_phone": "0918111222",
                    "identity_reference": "0107778881",
                    "brand_name": "GreenMart W1",
                    "legal_name": "Công ty TNHH GreenMart W1",
                    "tax_code": "0107778881",
                    "category": "SUPERMARKET",
                    "resident_perk": "Giảm 5% thực phẩm tươi sống cho cư dân W1",
                    "directory_visible": True,
                    "area_m2": "120.00",
                },
            )
            assert biz1.status_code == 201, biz1.text
            biz1_obj = biz1.json()
            biz1_id = biz1_obj["id"]

            mer_username = f"merchant_gm_{uuid4().hex[:6]}"
            inv = c.post(
                f"/api/v1/commercial/businesses/{biz1_id}/invitations",
                headers=_headers(tok_comm_b1),
                json={"username": mer_username, "verification_reference": "FM-0404-ACCEPT-1"},
            )
            assert inv.status_code == 201, inv.text
            inv_id = inv.json()["invitation"]["id"]
            raw_tok = inv.json()["activation_token"]

            acc_ok = c.post(
                f"/api/v1/portal/invitations/{inv_id}/accept",
                json={"token": raw_tok, "password": shared_pw},
            )
            assert acc_ok.status_code == 200, acc_ok.text
            acc_reuse = c.post(
                f"/api/v1/portal/invitations/{inv_id}/accept",
                json={"token": raw_tok, "password": "AnotherPassword!2026"},
            )
            assert acc_reuse.status_code in (409, 422)

            mer_login = c.post("/api/v1/auth/login", json={"username": mer_username, "password": shared_pw})
            assert mer_login.status_code == 200
            tok_merchant = mer_login.json()["access_token"]
            mer_list = c.get("/api/v1/commercial/businesses", headers=_headers(tok_merchant))
            assert mer_list.status_code == 200
            assert [b["id"] for b in mer_list.json()["items"]] == [biz1_id]
            evidence["scenarios"].append({
                "scenario": "3.1 Mời và kích hoạt đại diện",
                "business_code": biz1_obj["code"],
                "accept_first_status": acc_ok.status_code,
                "accept_reuse_status": acc_reuse.status_code,
                "merchant_scoped_business_count": len(mer_list.json()["items"]),
                "result": "PASS",
            })

            # --- Scenario 3.2: Nộp và duyệt giấy phép (chặn thiếu tệp, duyệt đủ SoD + lưu lịch sử) ---
            missing_doc_lic = c.post(
                f"/api/v1/commercial/businesses/{biz1_id}/licenses",
                headers=_headers(tok_merchant),
                json={
                    "license_type": "BUSINESS_REGISTRATION",
                    "license_number": "DKKD-NO-DOC",
                    "issuing_authority": "Sở Tài chính",
                    "issued_on": "2026-01-01",
                    "effective_from": "2026-01-01",
                    "expires_on": (today + timedelta(days=365)).isoformat(),
                },
            )
            # Even if created without doc or blocked at create/verify, submitting/verifying without document MUST be blocked!
            if missing_doc_lic.status_code == 201:
                bad_lic_id = missing_doc_lic.json()["id"]
                verify_no_doc = c.post(
                    f"/api/v1/commercial/licenses/{bad_lic_id}/actions",
                    headers=_headers(tok_comm_b1),
                    json={"action": "VERIFY", "expected_version": 1, "reason": "Thử xác minh thiếu tệp"},
                )
                assert verify_no_doc.status_code in (409, 422)
                blocked_missing_status = verify_no_doc.status_code
            else:
                assert missing_doc_lic.status_code in (400, 409, 422)
                blocked_missing_status = missing_doc_lic.status_code

            # Attach readable PDF evidence for each required permit & approve through full SoD chain
            req_permits = list(biz1_obj["required_permits_snapshot"])
            verified_lic_ids = []
            primary_doc_id = None
            expiring_lic_id = None
            for idx, p_code in enumerate(req_permits, start=1):
                doc_r = c.post(
                    f"/api/v1/commercial/businesses/{biz1_id}/documents?title={p_code}&doc_category=PERMIT",
                    headers={**_headers(tok_merchant), "Content-Type": "application/pdf", "X-File-Name": f"permit_{idx}.pdf"},
                    content=MINIMAL_PDF,
                )
                assert doc_r.status_code == 201, doc_r.text
                doc_id = doc_r.json()["id"]
                if primary_doc_id is None:
                    primary_doc_id = doc_id
                lic_r = c.post(
                    f"/api/v1/commercial/businesses/{biz1_id}/licenses",
                    headers=_headers(tok_merchant),
                    json={
                        "license_type": p_code,
                        "license_number": f"LIC-GM-{idx}",
                        "issuing_authority": "Cơ quan cấp phép",
                        "issued_on": "2026-01-01",
                        "effective_from": "2026-01-01",
                        "expires_on": (today + timedelta(days=90)).isoformat(),
                        "commercial_document_id": doc_id,
                    },
                )
                assert lic_r.status_code == 201, lic_r.text
                lic_obj = lic_r.json()
                expiring_lic_id = lic_obj["id"]
                ver_r = c.post(
                    f"/api/v1/commercial/licenses/{lic_obj['id']}/actions",
                    headers=_headers(tok_comm_b1),
                    json={"action": "VERIFY", "expected_version": lic_obj["version"], "reason": "Đủ bản scan PDF hợp lệ"},
                )
                assert ver_r.status_code == 200, ver_r.text
                verified_lic_ids.append(lic_obj["id"])

            cur = c.get(f"/api/v1/commercial/businesses/{biz1_id}", headers=_headers(tok_comm_b1)).json()
            cur = c.post(
                f"/api/v1/commercial/businesses/{biz1_id}/actions",
                headers=_headers(tok_comm_b1),
                json={"action": "SUBMIT", "expected_version": cur["version"], "reason": "Nộp hồ sơ thẩm định"},
            ).json()
            cur = c.post(
                f"/api/v1/commercial/businesses/{biz1_id}/actions",
                headers=_headers(tok_comm_b1),
                json={"action": "COMMERCIAL_REVIEW", "expected_version": cur["version"], "reason": "Đạt điều kiện thương mại"},
            ).json()
            if cur.get("technical_review_required"):
                cur = c.post(
                    f"/api/v1/commercial/businesses/{biz1_id}/actions",
                    headers=_headers(tok_tech_b1),
                    json={"action": "TECH_APPROVE", "expected_version": cur["version"], "reason": "Đạt kỹ thuật MEP/PCCC"},
                ).json()

            # Cross-building Scenario 3.5 pre-check BEFORE final approve: Building 2 director CANNOT approve Building 1 dossier!
            cross_approve = c.post(
                f"/api/v1/commercial/businesses/{biz1_id}/actions",
                headers=_headers(tok_dir_b2),
                json={"action": "APPROVE", "expected_version": cur["version"], "reason": "Thử duyệt trái tòa"},
            )
            assert cross_approve.status_code == 404

            cur = c.post(
                f"/api/v1/commercial/businesses/{biz1_id}/actions",
                headers=_headers(tok_dir_b1),
                json={"action": "APPROVE", "expected_version": cur["version"], "reason": "Giám đốc phê duyệt độc lập"},
            ).json()
            assert cur["status"] == "ACTIVE"

            with db.get_session() as s:
                ev_count = s.scalar(
                    select(func.count()).select_from(CommercialBusinessEvent).where(
                        CommercialBusinessEvent.business_id == UUID(biz1_id)
                    )
                )
                assert ev_count >= 3
            evidence["scenarios"].append({
                "scenario": "3.2 Nộp và duyệt giấy phép",
                "business_code": biz1_obj["code"],
                "missing_file_rejected_status": blocked_missing_status,
                "verified_license_count": len(verified_lic_ids),
                "final_status": cur["status"],
                "approval_event_count": ev_count,
                "result": "PASS",
            })

            # --- Scenario 3.3: Công bố danh bạ (hồ sơ đủ điều kiện hiển thị, hồ sơ đang chờ ở nội bộ) ---
            pending_biz = c.post(
                "/api/v1/commercial/businesses",
                headers=_headers(tok_comm_b1),
                json={
                    "building_id": str(b1_id),
                    "property_node_id": str(node_ids[1]),
                    "representative_name": "Trần Chờ Duyệt",
                    "representative_phone": "0918333444",
                    "identity_reference": "0107778882",
                    "brand_name": "Pending Cafe W1",
                    "legal_name": "Công ty TNHH Pending Cafe",
                    "tax_code": "0107778882",
                    "category": "FNB",
                    "directory_visible": True,
                    "area_m2": "55.00",
                },
            ).json()

            res_dir = c.get("/api/v1/resident/businesses", headers=_headers(tok_res_w1))
            assert res_dir.status_code == 200
            dir_ids = [item["id"] for item in res_dir.json()["items"]]
            assert biz1_id in dir_ids
            assert pending_biz["id"] not in dir_ids
            pub_entry = next(item for item in res_dir.json()["items"] if item["id"] == biz1_id)
            assert "tax_code" not in pub_entry and "commercial_lease_id" not in pub_entry
            evidence["scenarios"].append({
                "scenario": "3.3 Công bố danh bạ",
                "published_business": biz1_obj["code"],
                "pending_internal_business": pending_biz["code"],
                "visible_in_resident_directory": True,
                "pending_hidden_from_resident": True,
                "result": "PASS",
            })

            # --- Scenario 3.5: Tòa và vai trò khác (kiểm tra xem hồ sơ, tải giấy phép, phê duyệt) ---
            cross_view = c.get(f"/api/v1/commercial/businesses/{biz1_id}", headers=_headers(tok_comm_b2))
            cross_dl = c.get(f"/api/v1/commercial/documents/{primary_doc_id}/signed-link", headers=_headers(tok_comm_b2))
            assert cross_view.status_code == 404 and cross_dl.status_code == 404

            valid_sl = c.get(f"/api/v1/commercial/documents/{primary_doc_id}/signed-link", headers=_headers(tok_comm_b1))
            assert valid_sl.status_code == 200
            sl_body = valid_sl.json()
            pdf_dl = c.get(sl_body["url"], params={"token": sl_body["token"]}, headers=_headers(tok_comm_b1))
            assert pdf_dl.status_code == 200 and pdf_dl.content.startswith(b"%PDF-1.4")
            evidence["scenarios"].append({
                "scenario": "3.5 Tòa và vai trò khác",
                "other_building_view_status": cross_view.status_code,
                "other_building_download_status": cross_dl.status_code,
                "other_building_approve_status": cross_approve.status_code,
                "authorized_pdf_download_status": pdf_dl.status_code,
                "result": "PASS",
            })

            # --- Scenario 3.4: Giấy phép hết hạn -> ẩn tức thời tại thời điểm đọc & tạo việc xử lý ---
            with db.get_session() as s:
                lic_row = s.get(CommercialBusinessLicense, UUID(expiring_lic_id))
                lic_row.issued_on = date(2025, 1, 1)
                lic_row.effective_from = date(2025, 1, 1)
                lic_row.expires_on = today - timedelta(days=1)
                s.commit()

            # Read-time gate BEFORE job runs: immediately disappears from resident directory!
            res_dir_expired = c.get("/api/v1/resident/businesses", headers=_headers(tok_res_w1)).json()["items"]
            assert all(item["id"] != biz1_id for item in res_dir_expired)

            sched = c.post(
                "/api/v1/portal/control/jobs",
                headers=_headers(tok_dir_b1, idem=f"exp-job-{uuid4().hex}"),
                json={
                    "building_id": str(b1_id),
                    "name": "Rà soát giấy phép hết hạn W1",
                    "kind": "BUSINESS_LICENSE_EXPIRY",
                    "interval_minutes": 60,
                    "next_run_at": (utc_now() - timedelta(minutes=2)).isoformat(),
                },
            ).json()
            job_run = c.post(
                f"/api/v1/portal/control/jobs/{sched['id']}/actions",
                headers=_headers(tok_dir_b1, idem=f"exp-run-{uuid4().hex}"),
                json={"action": "RUN", "expected_version": sched["version"], "reason": "Chạy rà soát giấy phép hết hạn"},
            )
            assert job_run.status_code == 200, job_run.text
            with db.get_session() as s:
                open_tasks = s.scalars(
                    select(CommercialComplianceTask).where(
                        CommercialComplianceTask.business_id == UUID(biz1_id),
                        CommercialComplianceTask.status == "OPEN",
                    )
                ).all()
                assert len(open_tasks) == 1
            evidence["scenarios"].append({
                "scenario": "3.4 Giấy phép hết hạn",
                "business_code": biz1_obj["code"],
                "hidden_at_read_time_before_job": True,
                "compliance_task_created_count": 1,
                "compliance_task_kind": open_tasks[0].kind,
                "result": "PASS",
            })

            # --- Scenario 3.6: Hai yêu cầu đồng thời tranh 1 suất cuối cùng theo chính sách ---
            pol = c.post(
                "/api/v1/commercial/policies",
                headers=_headers(tok_comm_b1),
                json={
                    "building_id": str(b1_id),
                    "category": "RETAIL",
                    "policy_version": 1,
                    "effective_from": (today - timedelta(days=1)).isoformat(),
                    "legal_basis": "Quy hoạch mật độ ngành hàng lẻ W1",
                    "max_active_count": 1,
                    "activity_permit_rules": {"base_permits": ["BUSINESS_REGISTRATION"]},
                },
            ).json()
            assert c.post(
                f"/api/v1/commercial/policies/{pol['id']}/actions",
                headers=_headers(tok_dir_b1),
                json={"action": "APPROVE", "expected_version": pol["version"], "reason": "Chốt trần 1 suất RETAIL"},
            ).status_code == 200

            contenders = []
            for idx, nid in enumerate((node_ids[2], node_ids[3]), start=1):
                b = c.post(
                    "/api/v1/commercial/businesses",
                    headers=_headers(tok_comm_b1),
                    json={
                        "building_id": str(b1_id),
                        "property_node_id": str(nid),
                        "representative_name": f"Ứng viên Suất Cuối {idx}",
                        "representative_phone": f"091900011{idx}",
                        "identity_reference": f"010888999{idx}",
                        "brand_name": f"Retail Slot {idx}",
                        "legal_name": f"Công ty Retail Slot {idx}",
                        "tax_code": f"010888999{idx}",
                        "category": "RETAIL",
                        "area_m2": "48.00",
                    },
                ).json()
                doc = c.post(
                    f"/api/v1/commercial/businesses/{b['id']}/documents?title=DKKD&doc_category=PERMIT",
                    headers={**_headers(tok_comm_b1), "Content-Type": "application/pdf", "X-File-Name": f"slot_{idx}.pdf"},
                    content=MINIMAL_PDF,
                ).json()
                lic = c.post(
                    f"/api/v1/commercial/businesses/{b['id']}/licenses",
                    headers=_headers(tok_comm_b1),
                    json={
                        "license_type": "BUSINESS_REGISTRATION",
                        "license_number": f"SLOT-DKKD-{idx}",
                        "issuing_authority": "Sở Tài chính",
                        "issued_on": "2026-01-01",
                        "effective_from": "2026-01-01",
                        "expires_on": (today + timedelta(days=365)).isoformat(),
                        "commercial_document_id": doc["id"],
                    },
                ).json()
                assert c.post(
                    f"/api/v1/commercial/licenses/{lic['id']}/actions",
                    headers=_headers(tok_dir_b1),
                    json={"action": "VERIFY", "expected_version": lic["version"], "reason": "Đạt"},
                ).status_code == 200
                b = c.post(
                    f"/api/v1/commercial/businesses/{b['id']}/actions",
                    headers=_headers(tok_comm_b1),
                    json={"action": "SUBMIT", "expected_version": b["version"], "reason": "Nộp"},
                ).json()
                b = c.post(
                    f"/api/v1/commercial/businesses/{b['id']}/actions",
                    headers=_headers(tok_comm_b1),
                    json={"action": "COMMERCIAL_REVIEW", "expected_version": b["version"], "reason": "Thẩm định đạt"},
                ).json()
                contenders.append(b)

            race_barrier = Barrier(2)

            def approve_race(target_biz):
                with TestClient(app) as wc:
                    race_barrier.wait(timeout=10)
                    return wc.post(
                        f"/api/v1/commercial/businesses/{target_biz['id']}/actions",
                        headers=_headers(tok_dir_b1),
                        json={"action": "APPROVE", "expected_version": target_biz["version"], "reason": "Kích hoạt đồng thời"},
                    )

            with ThreadPoolExecutor(max_workers=2) as pool:
                f_a = pool.submit(approve_race, contenders[0])
                f_b = pool.submit(approve_race, contenders[1])
                r_a, r_b = f_a.result(), f_b.result()

            assert sorted([r_a.status_code, r_b.status_code]) == [200, 409], (r_a.text, r_b.text)
            winner_resp = r_a if r_a.status_code == 200 else r_b
            loser_resp = r_b if r_a.status_code == 200 else r_a
            assert loser_resp.json()["error"]["code"] == "ERR-CATEGORY-QUOTA-EXCEEDED"
            evidence["scenarios"].append({
                "scenario": "3.6 Hai yêu cầu đồng thời (1 suất cuối)",
                "contenders": [contenders[0]["code"], contenders[1]["code"]],
                "winner_code": winner_resp.json()["code"],
                "winner_http_status": 200,
                "loser_http_status": 409,
                "loser_error_code": loser_resp.json()["error"]["code"],
                "result": "PASS",
            })
    finally:
        db.close()

    _record_evidence("part3", evidence)
