"""Verify migration 0037 upgrade, repeat, clean downgrade, data-preservation guard, and re-upgrade."""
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

EXPECTED_INDEXES = {
    "import_runs": {"ix_import_runs_scope_kind"},
    "persons": {
        "ix_greencity_persons_tenant_name_id",
        "ix_greencity_persons_tenant_name_norm",
        "ix_greencity_persons_tenant_phone_norm",
        "ix_greencity_persons_tenant_email_norm",
        "ix_greencity_persons_tenant_id_suffix",
    },
    "unit_person_relationships": {"ix_unit_person_rel_unit_type_valid"},
    "units": {"ix_greencity_units_building_status", "ix_greencity_units_building_unit_norm"},
    "portal_dossiers": {"ix_portal_dossiers_scope_kind_created"},
    "person_merges": {"ix_person_merges_tenant_source", "ix_person_merges_tenant_target"},
}


def _columns(engine, table_name):
    return {col["name"] for col in inspect(engine).get_columns(table_name, schema="greencity")}


def _indexes(engine, table_name):
    return {idx["name"] for idx in inspect(engine).get_indexes(table_name, schema="greencity")}


def main():
    original = os.environ["DATABASE_URL"]
    _assert_isolated(original)
    control = Database(Settings())
    name = "gc_scale_0037_" + uuid4().hex[:12]
    with control.engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.execute(text(f'CREATE DATABASE "{name}"'))
    os.environ["DATABASE_URL"] = make_url(original).set(database=name).render_as_string(hide_password=False)
    database = Database(Settings())
    try:
        _migrate("upgrade", "0036")
        base_import_cols = _columns(database.engine, "import_runs")
        base_person_cols = _columns(database.engine, "persons")
        base_unit_cols = _columns(database.engine, "units")
        base_indexes = {t: _indexes(database.engine, t) for t in EXPECTED_INDEXES}
        assert "target_kind" not in base_import_cols
        assert "phone_normalized" not in base_person_cols
        assert "unit_number_normalized" not in base_unit_cols

        # Seed pre-0037 rows to verify deterministic SQL backfill on upgrade.
        seed_ids = {k: uuid4() for k in ("tenant", "site", "building", "unit", "person")}
        with database.engine.begin() as conn:
            conn.execute(text("INSERT INTO greencity.tenants (id, name) VALUES (:tenant, 'Backfill 0037')"), seed_ids)
            conn.execute(text("INSERT INTO greencity.sites (id, tenant_id, code, name, address) VALUES (:site, :tenant, 'BF37', 'Backfill', 'Addr')"), seed_ids)
            conn.execute(text("INSERT INTO greencity.buildings (id, site_id, code, name, floors_count) VALUES (:building, :site, 'B0', 'B0', 5)"), seed_ids)
            conn.execute(text("INSERT INTO greencity.units (id, building_id, unit_number, floor, area_m2, status, version) VALUES (:unit, :building, 'A-1201', 12, 75.0, 'vacant', 1)"), seed_ids)
            conn.execute(text(
                "INSERT INTO greencity.persons (id, tenant_id, full_name, phone, phone_masked, email, email_masked) "
                "VALUES (:person, :tenant, '  NGUYỄN   VĂN ĐẠT ', '+84 90-123-4567', '***4567', 'DAT@Example.Invalid', 'd***@example.invalid')"
            ), seed_ids)

        for _ in range(2):
            _migrate("upgrade", "0037")
            _migrate("upgrade", "0037")
            assert "target_kind" in _columns(database.engine, "import_runs")
            assert {"full_name_normalized", "phone_normalized", "email_normalized"} <= _columns(database.engine, "persons")
            assert "unit_number_normalized" in _columns(database.engine, "units")
            for table, expected in EXPECTED_INDEXES.items():
                assert expected <= _indexes(database.engine, table), (table, expected)
            with database.engine.connect() as conn:
                p_row = conn.execute(text(
                    "SELECT full_name_normalized, phone_normalized, email_normalized FROM greencity.persons WHERE id = :person"
                ), seed_ids).one()
                assert p_row == ("nguyễn văn đạt", "0901234567", "dat@example.invalid"), p_row
                u_norm = conn.execute(text(
                    "SELECT unit_number_normalized FROM greencity.units WHERE id = :unit"
                ), seed_ids).scalar_one()
                assert u_norm == "a-1201", u_norm

            _migrate("downgrade", "0036")
            assert _columns(database.engine, "import_runs") == base_import_cols
            assert _columns(database.engine, "persons") == base_person_cols
            assert _columns(database.engine, "units") == base_unit_cols
            for table, expected in base_indexes.items():
                assert _indexes(database.engine, table) == expected

        with database.engine.begin() as conn:
            conn.execute(text("DELETE FROM greencity.persons WHERE id = :person"), seed_ids)
            conn.execute(text("DELETE FROM greencity.units WHERE id = :unit"), seed_ids)
            conn.execute(text("DELETE FROM greencity.buildings WHERE id = :building"), seed_ids)
            conn.execute(text("DELETE FROM greencity.sites WHERE id = :site"), seed_ids)
            conn.execute(text("DELETE FROM greencity.tenants WHERE id = :tenant"), seed_ids)

        # Verify downgrade refuses to drop RESIDENTS import_runs data.
        _migrate("upgrade", "0037")
        ids = {k: uuid4() for k in ("tenant", "site", "building", "account", "run")}
        with database.engine.begin() as conn:
            conn.execute(text("INSERT INTO greencity.tenants (id, name) VALUES (:tenant, 'Guard 0037')"), ids)
            conn.execute(text("INSERT INTO greencity.sites (id, tenant_id, code, name, address) VALUES (:site, :tenant, 'G37', 'Guard', 'Addr')"), ids)
            conn.execute(text("INSERT INTO greencity.buildings (id, site_id, code, name, floors_count) VALUES (:building, :site, 'B1', 'B1', 5)"), ids)
            conn.execute(text("INSERT INTO greencity.accounts (id, tenant_id, username, full_name, hashed_password, is_active, must_change_password, session_version) VALUES (:account, :tenant, 'guard37', 'Guard', 'hash', true, false, 1)"), ids)
            conn.execute(text(
                "INSERT INTO greencity.import_runs "
                "(id, tenant_id, site_id, building_id, created_by_id, target_kind, mode, status, "
                "source_filename, source_storage_key, source_mime_type, source_size_bytes, source_sha256, "
                "source_is_quarantined, total_rows, valid_rows, warning_rows, error_rows, skipped_rows, applied_rows, version) "
                "VALUES (:run, :tenant, :site, :building, :account, 'RESIDENTS', 'PARTIAL', 'UPLOADED', "
                "'res.csv', 'guard/key.csv', 'text/csv', 10, repeat('a', 64), false, 0, 0, 0, 0, 0, 0, 1)"
            ), ids)
        blocked = subprocess.run(
            [sys.executable, "-m", "scripts.migrate", "downgrade", "0036"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
        )
        assert blocked.returncode != 0, "Expected downgrade 0036 to fail while RESIDENTS import run exists"

        with database.engine.begin() as conn:
            conn.execute(text("DELETE FROM greencity.import_runs WHERE id = :run"), ids)
            conn.execute(text("DELETE FROM greencity.accounts WHERE id = :account"), ids)
            conn.execute(text("DELETE FROM greencity.buildings WHERE id = :building"), ids)
            conn.execute(text("DELETE FROM greencity.sites WHERE id = :site"), ids)
            conn.execute(text("DELETE FROM greencity.tenants WHERE id = :tenant"), ids)

        _migrate("downgrade", "0036")
        _migrate("upgrade", "0037")
        print("0037 migration upgrade/repeat/downgrade/guard/re-upgrade: PASS")
        return 0
    finally:
        database.close()
        os.environ["DATABASE_URL"] = original
        with control.engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            conn.execute(text(f'DROP DATABASE "{name}"'))
        control.close()


if __name__ == "__main__":
    raise SystemExit(main())
