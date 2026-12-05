"""Verify migration 0043 upgrade, repeat, backfill, data-preservation guard, and re-upgrade."""

from datetime import UTC, date, datetime, timedelta
import json
import os
import subprocess
import sys
from uuid import uuid4

from sqlalchemy import inspect, text
from sqlalchemy.engine import make_url

from app.core.config import Settings
from app.core.database import Database
from app.models.account import Account
from app.models.billing import AccountingPeriod, BillingAccount, BillingInvoice, BillingRun, FeePolicy, FeePolicyVersion
from app.models.building import Building
from app.models.resident_portal import PortalPaymentIntent
from app.models.site import Site
from app.models.tenant import Tenant
from app.models.unit import Unit
from scripts.test_migration_0018 import _assert_isolated
from scripts.test_migration_0020 import add_legacy
from scripts.test_migration_0023 import _migrate


def _columns(engine, table_name):
    return {col["name"] for col in inspect(engine).get_columns(table_name, schema="greencity")}


def main():
    original = os.environ["DATABASE_URL"]
    _assert_isolated(original)
    control = Database(Settings())
    name = "gc_pay_0043_" + uuid4().hex[:12]
    with control.engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.execute(text(f'CREATE DATABASE "{name}"'))
    os.environ["DATABASE_URL"] = make_url(original).set(database=name).render_as_string(hide_password=False)
    database = Database(Settings())
    try:
        _migrate("upgrade", "0042")
        assert "invoice_ids" not in _columns(database.engine, "portal_payment_intents")
        assert "allow_partial" not in _columns(database.engine, "portal_payment_intents")

        with database.get_session() as session:
            tenant = Tenant(name="Mig 0043 " + uuid4().hex)
            session.add(tenant); session.flush()
            site = Site(tenant_id=tenant.id, code="M43-" + uuid4().hex[:8], name="Mig 43", address="Mig 43")
            session.add(site); session.flush()
            building = Building(site_id=site.id, code="B43", name="Mig Building")
            session.add(building); session.flush()
            unit = Unit(building_id=building.id, unit_number="4301", floor=4, area_m2=60, status="occupied")
            actor = Account(tenant_id=tenant.id, username="mig43_" + uuid4().hex[:8],
                            full_name="Mig 43", hashed_password="token-only-test-account")
            session.add_all([unit, actor]); session.flush()
            scope = dict(tenant_id=tenant.id, site_id=site.id, building_id=building.id)
            account = BillingAccount(**scope, unit_id=unit.id, account_number="BA43-" + uuid4().hex[:6], opened_on=date(2026, 1, 1))
            policy = FeePolicy(**scope, code="M43", name="Mig Policy")
            period = AccountingPeriod(**scope, period_key="2026-10", period_start=date(2026, 10, 1), period_end=date(2026, 10, 31))
            session.add_all([account, policy, period]); session.flush()
            version = add_legacy(session, FeePolicyVersion, **scope, fee_policy_id=policy.id, version_number=1,
                                 effective_from=date(2026, 1, 1), unit_rate_vnd=10000, basis="FIXED_UNIT", rounding_unit_vnd=1)
            session.flush()
            run = BillingRun(**scope, accounting_period_id=period.id, fee_policy_version_id=version.id,
                             run_key="M43-RUN", status="POSTED", initiated_by_id=actor.id)
            session.add(run); session.flush()
            inv1 = add_legacy(session, BillingInvoice, **scope, billing_account_id=account.id, billing_run_id=run.id,
                              accounting_period_id=period.id, invoice_number="INV-43-1", status="ISSUED",
                              total_vnd=150000, outstanding_vnd=150000)
            inv2 = add_legacy(session, BillingInvoice, **scope, billing_account_id=account.id, billing_run_id=run.id,
                              accounting_period_id=period.id, invoice_number="INV-43-2", supplemental=True, status="ISSUED",
                              total_vnd=80000, outstanding_vnd=80000)
            intent = add_legacy(session, PortalPaymentIntent, **scope, unit_id=unit.id, account_id=actor.id,
                                invoice_id=inv1.id, reference="REF43SINGLE", provider="VIETQR",
                                amount_vnd=150000, status="PENDING", expires_at=datetime.now(UTC) + timedelta(minutes=15))
            session.commit()
            intent_id = intent.id
            inv1_id = str(inv1.id)
            inv2_id = str(inv2.id)

        for _ in range(2):
            _migrate("upgrade", "0043")
            _migrate("upgrade", "0043")
            assert {"invoice_ids", "allow_partial"} <= _columns(database.engine, "portal_payment_intents")
            with database.engine.connect() as conn:
                row = conn.execute(
                    text("SELECT invoice_ids, allow_partial FROM greencity.portal_payment_intents WHERE id = :id"),
                    {"id": intent_id},
                ).one()
                assert list(row[0]) == [inv1_id]
                assert row[1] is False

            _migrate("downgrade", "0042")
            assert "invoice_ids" not in _columns(database.engine, "portal_payment_intents")
            assert "allow_partial" not in _columns(database.engine, "portal_payment_intents")

        # Verify downgrade guard refuses to drop multi-invoice or partial intents
        _migrate("upgrade", "0043")
        with database.engine.begin() as conn:
            conn.execute(
                text("UPDATE greencity.portal_payment_intents SET invoice_ids = CAST(:ids AS json) WHERE id = :id"),
                {"id": intent_id, "ids": json.dumps([inv1_id, inv2_id])},
            )
        blocked_multi = subprocess.run(
            [sys.executable, "-m", "scripts.migrate", "downgrade", "0042"],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
        )
        assert blocked_multi.returncode != 0, "Expected downgrade 0042 to fail when multi-invoice intent exists"

        with database.engine.begin() as conn:
            conn.execute(
                text("UPDATE greencity.portal_payment_intents SET invoice_ids = CAST(:ids AS json), allow_partial = true WHERE id = :id"),
                {"id": intent_id, "ids": json.dumps([inv1_id])},
            )
        blocked_partial = subprocess.run(
            [sys.executable, "-m", "scripts.migrate", "downgrade", "0042"],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
        )
        assert blocked_partial.returncode != 0, "Expected downgrade 0042 to fail when partial payment intent exists"

        with database.engine.begin() as conn:
            conn.execute(
                text("UPDATE greencity.portal_payment_intents SET allow_partial = false WHERE id = :id"),
                {"id": intent_id},
            )
        _migrate("downgrade", "0042")
        _migrate("upgrade", "0043")
        print("0043 migration upgrade/repeat/backfill/downgrade/guard/re-upgrade: PASS")
        return 0
    finally:
        database.close()
        os.environ["DATABASE_URL"] = original
        with control.engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            conn.execute(text(f'DROP DATABASE "{name}"'))
        control.close()


if __name__ == "__main__":
    raise SystemExit(main())
