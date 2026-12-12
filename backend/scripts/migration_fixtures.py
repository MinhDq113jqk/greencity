"""Use revision-compatible SQL fixtures in migration path tests."""
from types import SimpleNamespace
from uuid import uuid4

from sqlalchemy import MetaData, Table, text


def add_legacy_account(session, *, tenant_id, username: str, full_name: str,
                      person_id=None):
    account_id = uuid4()
    session.execute(text(
        """INSERT INTO greencity.accounts
           (id, tenant_id, username, hashed_password, full_name, is_active, person_id)
           VALUES (:id, :tenant_id, :username, :password, :full_name, TRUE, :person_id)"""
    ), {
        "id": account_id,
        "tenant_id": tenant_id,
        "username": username,
        "password": "migration-fixture-placeholder",
        "full_name": full_name,
        "person_id": person_id,
    })
    return account_id


def add_legacy(session, model, **values):
    table = Table(model.__tablename__, MetaData(), schema='greencity', autoload_with=session.connection(), resolve_fks=False)
    for column in model.__table__.columns:
        if column.name in table.c and column.name not in values and column.default is not None:
            values[column.name] = column.default.arg(None) if column.default.is_callable else column.default.arg
    values = {k: v for k, v in values.items() if k in table.c}
    session.execute(table.insert().values(**values))
    return SimpleNamespace(**values)
