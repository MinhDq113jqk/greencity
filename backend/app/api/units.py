from collections import defaultdict
from datetime import date
import csv
from io import StringIO
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request
from fastapi.responses import Response
from sqlalchemy import exists, func, or_, select
from sqlalchemy.orm import selectinload, with_loader_criteria

from app.core.database import Database
from app.core.policy import RESIDENT_READ_ROLES, UserContext, get_current_user_context, scope_not_found
from app.models.billing import BillingAccount, BillingInvoice
from app.models.building import Building
from app.models.operational_control import Meter
from app.models.person import Person, UnitPersonRelationship
from app.models.property import LeaseContract
from app.models.resident_portal import ResidentCredential, VehicleRegistration
from app.models.service import ServiceRequest
from app.models.unit import Unit
from app.schemas.unit import (
    ResidentInfo,
    Unit360Response,
    UnitBillingSummary,
    UnitImportRequest,
    UnitImportResponse,
    UnitLeaseSummary,
    UnitOperationsSummary,
)
from app.services.r2 import audit
from app.services.import_runs import resolve_import_building
from app.services.spreadsheet import safe_csv_cell
from app.services.unit_import import import_units

router = APIRouter(prefix="/units", tags=["units"])


@router.get("/export")
def export_units_csv(
    request: Request,
    building_code: str = Query(..., min_length=1, max_length=50),
    current_user: UserContext = Depends(get_current_user_context),
):
    """Export only the fixed Unit import schema inside a granted building."""
    with request.app.state.database.get_session() as session:
        building = resolve_import_building(session, current_user, building_code)
        units = session.scalars(select(Unit).where(
            Unit.building_id == building.id,
        ).order_by(Unit.unit_number, Unit.id)).all()
        stream = StringIO(newline="")
        writer = csv.writer(stream)
        writer.writerow(("unit_number", "floor", "area_m2", "status"))
        for unit in units:
            writer.writerow((
                safe_csv_cell(unit.unit_number),
                unit.floor,
                unit.area_m2,
                safe_csv_cell(unit.status),
            ))
        audit(
            session,
            current_user,
            request,
            event_type="UnitCsvExported",
            action="export",
            resource_type="UnitCollection",
            resource_id=building.id,
            building_id=building.id,
            after={"row_count": len(units), "columns": ["unit_number", "floor", "area_m2", "status"]},
        )
        session.commit()
        return Response(
            stream.getvalue(),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="unit-export.csv"', "Cache-Control": "private, no-store"},
        )


@router.post("/import", response_model=UnitImportResponse)
def import_unit_batch(
    request: Request,
    body: UnitImportRequest,
    current_user: UserContext = Depends(get_current_user_context),
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
):
    """Apply the bounded, server-scoped Unit JSON import evidence slice."""
    database: Database = request.app.state.database
    with database.get_session() as session:
        execution = import_units(session, current_user, request, body, idempotency_key)
        if not execution.replayed:
            session.commit()
        return execution.response


@router.get("/search")
def search_units(
    request: Request,
    response: Response,
    code: str | None = Query(default=None, max_length=50),
    building_id: UUID | None = None,
    building_code: str | None = Query(default=None, max_length=50),
    status: str | None = Query(default=None, max_length=50),
    floor: int | None = Query(default=None),
    has_owner: bool | None = Query(default=None),
    include_summary: bool = False,
    prefix: bool = False,
    page: int = Query(default=1, ge=1, le=1000),
    page_size: int = Query(default=5, ge=1, le=100),
    current_user: UserContext = Depends(get_current_user_context),
):
    if has_owner is not None:
        current_user.assert_role(*RESIDENT_READ_ROLES)
    if status and status.strip():
        current_user.assert_role("admin", "director", "cskh", "accountant", "technical_lead", "technician")
    statement = current_user.units_query().with_only_columns(
        Unit.id, Unit.unit_number, Unit.floor, Unit.building_id, Unit.status, Unit.area_m2,
        Building.code.label("building_code"), Building.name.label("building_name"),
    )
    if has_owner is not None:
        resident_grants = [g for g in current_user.unit_grants if g.role in RESIDENT_READ_ROLES]
        if not any(g.building_id is None for g in resident_grants):
            statement = statement.where(Unit.building_id.in_([g.building_id for g in resident_grants]))
    if status and status.strip():
        detail_grants = [g for g in current_user.unit_grants if g.role != "security"]
        if not any(g.building_id is None for g in detail_grants):
            statement = statement.where(Unit.building_id.in_([g.building_id for g in detail_grants]))
    if code and code.strip():
        cleaned = code.strip().lower()
        if prefix:
            escaped = cleaned.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            statement = statement.where(Unit.unit_number_normalized.like(f"{escaped}%", escape="\\"))
        else:
            statement = statement.where(Unit.unit_number_normalized == cleaned)
    if building_id is not None:
        statement = statement.where(Unit.building_id == building_id)
    if building_code:
        statement = statement.where(func.lower(Building.code) == building_code.strip().lower())
    if status and status.strip():
        statement = statement.where(func.upper(Unit.status) == status.strip().upper())
    if floor is not None:
        statement = statement.where(Unit.floor == floor)
    if has_owner is not None:
        today = date.today()
        owner_exists = exists(
            select(UnitPersonRelationship.id).where(
                UnitPersonRelationship.unit_id == Unit.id,
                UnitPersonRelationship.tenant_id == current_user.tenant_id,
                UnitPersonRelationship.relationship_type == "owner",
                UnitPersonRelationship.valid_from <= today,
                or_(UnitPersonRelationship.valid_to.is_(None), UnitPersonRelationship.valid_to > today),
            )
        )
        statement = statement.where(owner_exists if has_owner else ~owner_exists)
    response.headers["Cache-Control"] = "private, no-store"
    with request.app.state.database.get_session() as session:
        total = session.scalar(select(func.count()).select_from(statement.subquery())) or 0
        rows = session.execute(
            statement.order_by(Building.code, Unit.unit_number, Unit.id)
            .offset((page - 1) * page_size)
            .limit(page_size + 1)
        ).mappings().all()
        page_rows = rows[:page_size]
        summary_unit_ids = [
            row.id for row in page_rows
            if include_summary and current_user.unit_projection(row.building_id)[0]
        ]
        owner_counts: dict[UUID, int] = defaultdict(int)
        resident_counts: dict[UUID, int] = defaultdict(int)
        billing_units: set[UUID] = set()
        if summary_unit_ids:
            today = date.today()
            for uid, rel_type, cnt in session.execute(
                select(
                    UnitPersonRelationship.unit_id,
                    UnitPersonRelationship.relationship_type,
                    func.count(UnitPersonRelationship.id),
                )
                .where(
                    UnitPersonRelationship.tenant_id == current_user.tenant_id,
                    UnitPersonRelationship.unit_id.in_(summary_unit_ids),
                    UnitPersonRelationship.valid_from <= today,
                    or_(UnitPersonRelationship.valid_to.is_(None), UnitPersonRelationship.valid_to > today),
                )
                .group_by(UnitPersonRelationship.unit_id, UnitPersonRelationship.relationship_type)
            ).all():
                resident_counts[uid] += cnt
                if rel_type == "owner":
                    owner_counts[uid] += cnt
            billing_units = set(session.scalars(
                select(BillingAccount.unit_id).where(
                    BillingAccount.tenant_id == current_user.tenant_id,
                    BillingAccount.unit_id.in_(summary_unit_ids),
                    BillingAccount.status == "ACTIVE",
                )
            ).all())
        items = []
        for row in page_rows:
            item = dict(row)
            residents_visible, full_details = current_user.unit_projection(row.building_id)
            if not full_details:
                item.update(status=None, area_m2=None)
            if include_summary:
                if residents_visible:
                    item["active_owner_count"] = owner_counts.get(row.id, 0)
                    item["active_resident_count"] = resident_counts.get(row.id, 0)
                    item["has_billing_account"] = row.id in billing_units
                else:
                    item["active_owner_count"] = None
                    item["active_resident_count"] = None
                    item["has_billing_account"] = None
            items.append(item)
        return {
            "items": items,
            "has_more": len(rows) > page_size,
            "page": page,
            "page_size": page_size,
            "total": total,
        }


@router.get("/{unit_id}/360", response_model=Unit360Response)
def get_unit_360(
    unit_id: UUID,
    request: Request,
    as_of: date = Query(default_factory=date.today),
    current_user: UserContext = Depends(get_current_user_context),
):
    database: Database = request.app.state.database
    with database.get_session() as session:
        unit = session.execute(
            current_user.units_query()
            .where(Unit.id == unit_id)
            .options(
                selectinload(Unit.building).selectinload(Building.site),
            )
        ).scalar_one_or_none()

        if unit is None:
            raise scope_not_found()

        residents_visible, full_details = current_user.unit_projection(unit.building_id)
        # Do not even load household identity/relations for restricted projections.
        if residents_visible:
            loaded = session.execute(current_user.units_query().where(Unit.id == unit.id).options(
                selectinload(Unit.relationships).selectinload(UnitPersonRelationship.person),
                with_loader_criteria(Person, Person.tenant_id == current_user.tenant_id),
            )).scalar_one_or_none()
            if loaded is None:
                raise scope_not_found()

        residents = [
            ResidentInfo(
                person_id=rel.person.id,
                full_name=rel.person.full_name,
                phone_masked=rel.person.phone_masked,
                email_masked=rel.person.email_masked,
                relationship_type=rel.relationship_type,
                is_active=rel.valid_from <= as_of and (rel.valid_to is None or rel.valid_to > as_of),
                ownership_ratio=rel.ownership_ratio,
                valid_from=rel.valid_from,
                valid_to=rel.valid_to,
                entity_type=rel.person.entity_type,
                identity_type=rel.person.identity_type,
                identity_suffix=rel.person.identity_suffix,
                residency_type=rel.person.residency_type,
            )
            for rel in (unit.relationships if residents_visible else [])
            if rel.person is not None
            and rel.valid_from <= as_of
            and (rel.valid_to is None or rel.valid_to > as_of)
        ]

        active_lease = None
        billing_summary = None
        operations_summary = None
        if residents_visible:
            lease_row = session.scalar(
                select(LeaseContract)
                .where(
                    LeaseContract.tenant_id == current_user.tenant_id,
                    LeaseContract.unit_id == unit.id,
                    LeaseContract.status == "ACTIVE",
                    LeaseContract.valid_from <= as_of,
                    LeaseContract.valid_to >= as_of,
                )
                .order_by(LeaseContract.valid_from.desc(), LeaseContract.id)
                .limit(1)
            )
            if lease_row is not None:
                active_lease = UnitLeaseSummary(
                    id=lease_row.id,
                    reference=lease_row.reference,
                    status=lease_row.status,
                    valid_from=lease_row.valid_from,
                    valid_to=lease_row.valid_to,
                )
            if current_user.matching_grants(frozenset({"director", "accountant"}), unit.building_id):
                ba = session.scalar(
                    select(BillingAccount).where(
                        BillingAccount.tenant_id == current_user.tenant_id,
                        BillingAccount.unit_id == unit.id,
                    ).limit(1)
                )
                if ba is not None:
                    open_count, outstanding_sum = session.execute(
                        select(
                            func.count(BillingInvoice.id),
                            func.coalesce(func.sum(BillingInvoice.outstanding_vnd), 0),
                        ).where(
                            BillingInvoice.tenant_id == current_user.tenant_id,
                            BillingInvoice.billing_account_id == ba.id,
                            BillingInvoice.status.in_(("ISSUED", "PARTIALLY_PAID")),
                        )
                    ).one()
                    billing_summary = UnitBillingSummary(
                        account_number=ba.account_number,
                        status=ba.status,
                        open_invoice_count=int(open_count or 0),
                        outstanding_vnd=int(outstanding_sum or 0),
                    )
        if full_details and set(current_user.roles).difference({"accountant"}):
            vehicles_cnt = session.scalar(
                select(func.count(VehicleRegistration.id)).where(
                    VehicleRegistration.tenant_id == current_user.tenant_id,
                    VehicleRegistration.unit_id == unit.id,
                    VehicleRegistration.status.in_(("ACTIVE", "PAUSED")),
                )
            ) or 0
            creds_cnt = session.scalar(
                select(func.count(ResidentCredential.id)).where(
                    ResidentCredential.tenant_id == current_user.tenant_id,
                    ResidentCredential.unit_id == unit.id,
                    ResidentCredential.status == "ACTIVE",
                )
            ) or 0
            meters_cnt = session.scalar(
                select(func.count(Meter.id)).where(
                    Meter.tenant_id == current_user.tenant_id,
                    Meter.unit_id == unit.id,
                    Meter.status == "ACTIVE",
                )
            ) or 0
            open_sr_cnt = session.scalar(
                select(func.count(ServiceRequest.id)).where(
                    ServiceRequest.tenant_id == current_user.tenant_id,
                    ServiceRequest.unit_id == unit.id,
                    ServiceRequest.status.in_(("NEW", "TRIAGED", "IN_PROGRESS", "WAITING_INFO")),
                )
            ) or 0
            operations_summary = UnitOperationsSummary(
                active_vehicles_count=int(vehicles_cnt),
                active_credentials_count=int(creds_cnt),
                active_meters_count=int(meters_cnt),
                open_service_requests_count=int(open_sr_cnt),
            )

        return Unit360Response(
            id=unit.id,
            unit_number=unit.unit_number,
            floor=unit.floor,
            area_m2=unit.area_m2 if full_details else None,
            status=unit.status if full_details else None,
            version=unit.version,
            building_id=unit.building.id,
            building_code=unit.building.code,
            building_name=unit.building.name,
            site_id=unit.building.site.id,
            site_code=unit.building.site.code,
            site_name=unit.building.site.name,
            residents=residents,
            residents_visible=residents_visible,
            active_lease=active_lease,
            billing_summary=billing_summary,
            operations_summary=operations_summary,
        )
