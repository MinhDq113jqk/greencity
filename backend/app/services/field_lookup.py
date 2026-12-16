import re
from typing import Annotated
from uuid import UUID

from fastapi import Query
from sqlalchemy import func, literal_column, select

from app.core.exceptions import AppError
from app.models.operational_control import VisitorParking
from app.models.resident_portal import ResidentCredential
from app.services.resident_portal import staff_conditions, view


def normalized_identifier(column):
    return func.lower(func.regexp_replace(
        column, literal_column("'[^a-zA-Z0-9]'"), literal_column("''"), literal_column("'g'")))


def field_query(value):
    return re.sub("[^a-zA-Z0-9]", "", value or "").lower()


class FieldLookup:
    def __init__(self, q: Annotated[str | None, Query(max_length=100)] = None,
                 building_id: UUID | None = None, limit: Annotated[int, Query(ge=1, le=200)] = 200,
                 suffix: bool = False):
        self.query = field_query(q)
        if q is not None and not self.query:
            raise AppError("ERR-FIELD-SEARCH", "Nhập biển số hoặc mã thẻ hợp lệ.", 422)
        self.building_id = building_id
        self.limit = limit
        self.suffix = suffix
        if suffix and len(self.query) < 4:
            raise AppError("ERR-FIELD-SEARCH", "Nhập ít nhất 4 ký tự cuối để tra cứu.", 422)

    def results(self, session, context, model, conditions, *, access_only=False):
        stmt = select(model).where(*conditions)
        if self.building_id is not None:
            stmt = stmt.where(model.building_id == self.building_id)
        if access_only:
            stmt = stmt.where(ResidentCredential.vehicle_id.is_(None))
        if self.query:
            column = model.code if model is ResidentCredential else model.plate
            normalized = normalized_identifier(column)
            if self.suffix:
                stmt = stmt.where(*staff_conditions(context, model, ("security",)), normalized.endswith(self.query))
                stmt = stmt.order_by((normalized == self.query).desc())
            else:
                stmt = stmt.where(normalized == self.query)
            if model is VisitorParking:
                stmt = stmt.order_by((VisitorParking.status == "ENTERED").desc())
        rows = session.scalars(stmt.order_by(model.created_at.desc(), model.id).limit(self.limit))
        items = []
        for row in rows:
            data = view(row)
            if context.matching_grants({"security"}, row.building_id) and not context.matching_grants(
                    {"admin", "director", "cskh"}, row.building_id):
                for key in ("account_id", "authorization_record_id", "policy_snapshot", "tenant_id", "site_id"):
                    data.pop(key, None)
            items.append(data)
        return {"items": items}
