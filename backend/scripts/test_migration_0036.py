"""Verify migration 0036 upgrade, repeat, clean downgrade, data-preservation guard, and re-upgrade."""
import os
import subprocess
import sys
from uuid import uuid4

from sqlalchemy import inspect, text
from sqlalchemy.engine import make_url

from app.core.config import Settings
from app.core.database import Database
from scripts.test_migration_0018 import _assert_isolated
from scripts.test_migration_0023 import _migrate

ADDED_PERSON_COLUMNS = {
    "entity_type",
    "birth_date",
    "identity_type",
    "identity_hash",
    "identity_suffix",
    "nationality",
    "residency_type",
    "emergency_contact",
}


def _columns(engine, table_name):
    return {col["name"] for col in inspect(engine).get_columns(table_name, schema="greencity")}


def _indexes(engine, table_name):
    return {idx["name"] for idx in inspect(engine).get_indexes(table_name, schema="greencity")}


def _dossier_kind_check(engine):
    with engine.connect() as conn:
        return conn.scalar(text(
            "SELECT pg_get_constraintdef(c.oid) "
            "FROM pg_constraint c "
            "JOIN pg_class t ON t.oid = c.conrelid "
            "JOIN pg_namespace n ON n.oid = t.relnamespace "
            "WHERE n.nspname = 'greencity' AND t.relname = 'portal_dossiers' "
            "AND c.conname = 'ck_portal_dossiers_portal_dossiers_kind'"
        ))


def main():
    original = os.environ["DATABASE_URL"]
    _assert_isolated(original)
    control = Database(Settings())
    name = "gc_profile_0036_" + uuid4().hex[:12]
    with control.engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.execute(text(f'CREATE DATABASE "{name}"'))
    os.environ["DATABASE_URL"] = make_url(original).set(database=name).render_as_string(hide_password=False)
    database = Database(Settings())
    try:
        _migrate("upgrade", "0035")
        base_person_cols = _columns(database.engine, "persons")
        base_reg_cols = _columns(database.engine, "resident_registrations")
        base_person_idx = _indexes(database.engine, "persons")
        assert "INITIAL_OWNER" not in (_dossier_kind_check(database.engine) or "")

        for _ in range(2):
            _migrate("upgrade", "0036")
            _migrate("upgrade", "0036")
            assert _columns(database.engine, "persons") - base_person_cols == ADDED_PERSON_COLUMNS
            assert _columns(database.engine, "resident_registrations") - base_reg_cols == {"identity_type"}
            assert "ix_greencity_persons_identity_hash" in _indexes(database.engine, "persons")
            assert "INITIAL_OWNER" in (_dossier_kind_check(database.engine) or "")

            _migrate("downgrade", "0035")
            assert _columns(database.engine, "persons") == base_person_cols
            assert _columns(database.engine, "resident_registrations") == base_reg_cols
            assert _indexes(database.engine, "persons") == base_person_idx
            assert "INITIAL_OWNER" not in (_dossier_kind_check(database.engine) or "")

        # Verify downgrade refuses to drop populated 0036 demographic/identity data.
        _migrate("upgrade", "0036")
        tenant_id = uuid4()
        person_id = uuid4()
        with database.engine.begin() as conn:
            conn.execute(
                text("INSERT INTO greencity.tenants (id, name) VALUES (:tid, 'Guard 0036')"),
                {"tid": tenant_id},
            )
            conn.execute(
                text(
                    "INSERT INTO greencity.persons "
                    "(id, tenant_id, full_name, phone_masked, email_masked, entity_type, identity_type, identity_suffix) "
                    "VALUES (:pid, :tid, 'Guard Person', '***0001', '', 'INDIVIDUAL', 'PASSPORT', '6543')"
                ),
                {"pid": person_id, "tid": tenant_id},
            )
        blocked = subprocess.run(
            [sys.executable, "-m", "scripts.migrate", "downgrade", "0035"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
        )
        assert blocked.returncode != 0, "Expected downgrade 0035 to fail while 0036 person data exists"

        with database.engine.begin() as conn:
            conn.execute(text("DELETE FROM greencity.persons WHERE id = :pid"), {"pid": person_id})
            conn.execute(text("DELETE FROM greencity.tenants WHERE id = :tid"), {"tid": tenant_id})

        _migrate("downgrade", "0035")
        _migrate("upgrade", "0036")
        print("0036 migration upgrade/repeat/downgrade/guard/re-upgrade: PASS")
        return 0
    finally:
        database.close()
        os.environ["DATABASE_URL"] = original
        with control.engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            conn.execute(text(f'DROP DATABASE "{name}"'))
        control.close()


if __name__ == "__main__":
    raise SystemExit(main())
