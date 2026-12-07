"""Verify migration 0044 upgrade, repeat, downgrade, data-preservation guards, and re-upgrade."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
import os
import subprocess
import sys
from uuid import uuid4

from sqlalchemy import inspect, text
from sqlalchemy.engine import make_url

from app.core.config import Settings
from app.core.database import Database
from app.models.account import Account, AccountRole
from app.models.building import Building
from app.models.property import PropertyNode
from app.models.site import Site
from app.models.tenant import Tenant
from app.models.unit import Unit
from scripts.test_migration_0018 import _assert_isolated
from scripts.test_migration_0023 import _migrate

EXPECTED_NEW_TABLES = {
    "commercial_category_policies",
    "commercial_businesses",
    "commercial_documents",
    "commercial_business_licenses",
    "commercial_compliance_tasks",
    "commercial_fitout_requests",
    "commercial_staff_cards",
    "commercial_amenity_proposals",
    "commercial_amenity_votes",
    "commercial_business_events",
}


def _tables(engine):
    return set(inspect(engine).get_table_names(schema="greencity"))


def _columns(engine, table_name):
    return {col["name"] for col in inspect(engine).get_columns(table_name, schema="greencity")}


def main():
    original = os.environ["DATABASE_URL"]
    _assert_isolated(original)
    control = Database(Settings())
    name = "gc_com_0044_" + uuid4().hex[:12]
    with control.engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.execute(text(f'CREATE DATABASE "{name}"'))
    os.environ["DATABASE_URL"] = make_url(original).set(database=name).render_as_string(hide_password=False)
    database = Database(Settings())
    try:
        _migrate("upgrade", "0043")
        assert not (EXPECTED_NEW_TABLES & _tables(database.engine))
        assert "business_id" not in _columns(database.engine, "account_invitations")

        with database.get_session() as session:
            tenant = Tenant(name="Mig 0044 " + uuid4().hex)
            session.add(tenant); session.flush()
            site = Site(tenant_id=tenant.id, code="M44-" + uuid4().hex[:8], name="Mig 44", address="Mig 44")
            session.add(site); session.flush()
            building = Building(site_id=site.id, code="B44", name="Mig 44 Building")
            session.add(building); session.flush()
            unit = Unit(building_id=building.id, unit_number="4401", floor=4, area_m2=65, status="occupied")
            actor = Account(
                tenant_id=tenant.id,
                username="mig44_" + uuid4().hex[:8],
                full_name="Mig 44 Actor",
                hashed_password="token-only-test-account",
            )
            session.add_all([unit, actor]); session.flush()
            node = PropertyNode(
                tenant_id=tenant.id,
                site_id=site.id,
                building_id=building.id,
                account_id=actor.id,
                kind="COMMERCIAL_SPACE",
                code="SHOP-44",
                name="Shop 44",
                status="ACTIVE",
                data={},
            )
            session.add(node); session.commit()
            tenant_id, site_id, building_id, unit_id, actor_id, node_id = (
                tenant.id, site.id, building.id, unit.id, actor.id, node.id
            )

        for _ in range(2):
            _migrate("upgrade", "0044")
            _migrate("upgrade", "0044")
            assert EXPECTED_NEW_TABLES <= _tables(database.engine)
            assert {"business_id", "invitation_kind"} <= _columns(database.engine, "account_invitations")

            _migrate("downgrade", "0043")
            assert not (EXPECTED_NEW_TABLES & _tables(database.engine))
            assert "business_id" not in _columns(database.engine, "account_invitations")

        # Verify downgrade guard refuses to drop commercial business rows or new roles
        _migrate("upgrade", "0044")
        biz_id = uuid4()
        with database.engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO greencity.commercial_businesses "
                    "(id, tenant_id, site_id, building_id, account_id, code, property_node_id, "
                    "representative_name, representative_phone_masked, identity_hash, brand_name, "
                    "legal_name, tax_code, category, area_m2) "
                    "VALUES (:id, :tenant_id, :site_id, :building_id, :account_id, 'BIZ-44-1', :node_id, "
                    "'Rep 44', '090***4444', :ihash, 'Brand 44', 'Legal 44', '0104444444', 'GYM', :area)"
                ),
                {
                    "id": biz_id,
                    "tenant_id": tenant_id,
                    "site_id": site_id,
                    "building_id": building_id,
                    "account_id": actor_id,
                    "node_id": node_id,
                    "ihash": "a" * 64,
                    "area": Decimal("100.00"),
                },
            )
        blocked_biz = subprocess.run(
            [sys.executable, "-m", "scripts.migrate", "downgrade", "0043"],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
        )
        assert blocked_biz.returncode != 0, "Expected downgrade 0043 to fail when commercial_businesses rows exist"

        with database.engine.begin() as conn:
            conn.execute(text("DELETE FROM greencity.commercial_businesses WHERE id = :id"), {"id": biz_id})
            role_id = uuid4()
            conn.execute(
                text(
                    "INSERT INTO greencity.account_roles (id, account_id, role, site_id, building_id) "
                    "VALUES (:id, :account_id, 'commercial_manager', :site_id, :building_id)"
                ),
                {"id": role_id, "account_id": actor_id, "site_id": site_id, "building_id": building_id},
            )
        blocked_role = subprocess.run(
            [sys.executable, "-m", "scripts.migrate", "downgrade", "0043"],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
        )
        assert blocked_role.returncode != 0, "Expected downgrade 0043 to fail when commercial_manager role grant exists"

        with database.engine.begin() as conn:
            conn.execute(text("DELETE FROM greencity.account_roles WHERE role = 'commercial_manager'"))
        _migrate("downgrade", "0043")
        _migrate("upgrade", "0044")
        print("0044 migration upgrade/repeat/downgrade/guard/re-upgrade: PASS")
        return 0
    finally:
        database.close()
        os.environ["DATABASE_URL"] = original
        with control.engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            conn.execute(text(f'DROP DATABASE "{name}"'))
        control.close()


if __name__ == "__main__":
    raise SystemExit(main())
