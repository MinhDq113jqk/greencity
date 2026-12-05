"""Verify migration 0042 upgrade, repeat, clean downgrade, data-preservation guard, and re-upgrade."""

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


def _columns(engine, table_name):
    return {col["name"] for col in inspect(engine).get_columns(table_name, schema="greencity")}


def _tables(engine):
    return set(inspect(engine).get_table_names(schema="greencity"))


def main():
    original = os.environ["DATABASE_URL"]
    _assert_isolated(original)
    control = Database(Settings())
    name = "gc_ai01_0042_" + uuid4().hex[:12]
    with control.engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.execute(text(f'CREATE DATABASE "{name}"'))
    os.environ["DATABASE_URL"] = make_url(original).set(database=name).render_as_string(hide_password=False)
    database = Database(Settings())
    try:
        _migrate("upgrade", "0041")
        assert "preferred_language" not in _columns(database.engine, "accounts")
        assert "ai_translations" not in _tables(database.engine)

        ids = {k: uuid4() for k in ("tenant", "account")}
        with database.engine.begin() as conn:
            conn.execute(text("INSERT INTO greencity.tenants (id, name) VALUES (:tenant, 'Mig 0042')"), ids)
            conn.execute(text(
                "INSERT INTO greencity.accounts "
                "(id, tenant_id, username, full_name, hashed_password, is_active, must_change_password, session_version) "
                "VALUES (:account, :tenant, 'mig42', 'Mig 42', 'hash', true, false, 1)"
            ), ids)

        for _ in range(2):
            _migrate("upgrade", "0042")
            _migrate("upgrade", "0042")
            assert "preferred_language" in _columns(database.engine, "accounts")
            assert "ai_translations" in _tables(database.engine)
            with database.engine.connect() as conn:
                lang = conn.execute(
                    text("SELECT preferred_language FROM greencity.accounts WHERE id = :account"), ids
                ).scalar_one()
                assert lang == "vi"

            _migrate("downgrade", "0041")
            assert "preferred_language" not in _columns(database.engine, "accounts")
            assert "ai_translations" not in _tables(database.engine)

        # Verify downgrade guard refuses to silently drop non-default preferred_language
        _migrate("upgrade", "0042")
        with database.engine.begin() as conn:
            conn.execute(
                text("UPDATE greencity.accounts SET preferred_language = 'ko' WHERE id = :account"), ids
            )
        blocked = subprocess.run(
            [sys.executable, "-m", "scripts.migrate", "downgrade", "0041"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
        )
        assert blocked.returncode != 0, "Expected downgrade 0041 to fail when preferred_language <> 'vi'"

        with database.engine.begin() as conn:
            conn.execute(
                text("UPDATE greencity.accounts SET preferred_language = 'vi' WHERE id = :account"), ids
            )
        _migrate("downgrade", "0041")
        _migrate("upgrade", "0042")
        print("0042 migration upgrade/repeat/downgrade/guard/re-upgrade: PASS")
        return 0
    finally:
        database.close()
        os.environ["DATABASE_URL"] = original
        with control.engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            conn.execute(text(f'DROP DATABASE "{name}"'))
        control.close()


if __name__ == "__main__":
    raise SystemExit(main())
