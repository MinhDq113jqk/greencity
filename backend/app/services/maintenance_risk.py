"""Summarize repeated recorded incidents in one authorized building."""
from datetime import datetime, timedelta
from typing import Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import func, select

from app.models.maintenance import Asset, MaintenanceHistory, MaintenancePlan
from app.models.service import ServiceRequest, WorkOrder

WINDOW_DAYS = 90
RISK_ROLES = ("technical_lead", "director", "admin")
COUNTED_ORDER_STATES = ("ASSIGNED", "IN_PROGRESS", "ON_HOLD", "WAITING_ACCEPTANCE", "COMPLETED", "CLOSED")


class AssetRisk(BaseModel):
    asset_id: UUID
    code: str
    name: str
    incident_count: int
    latest_incident_at: datetime
    last_maintenance_at: datetime | None
    next_plan_due_at: datetime | None


class MaintenanceRiskView(BaseModel):
    enabled: bool
    as_of: datetime
    window_days: int = WINDOW_DAYS
    minimum_incidents: int
    active_assets: int = 0
    assets_with_incidents: int = 0
    unlinked_request_count: int = 0
    total: int = 0
    page: int
    page_size: int
    items: list[AssetRisk] = []


class MaintenanceIncident(BaseModel):
    work_order_id: UUID
    work_order_code: str
    request_code: str
    occurred_at: datetime
    recorded_cause: str | None


class MaintenanceIncidentsView(BaseModel):
    status: Literal["AVAILABLE", "DISABLED"]
    as_of: datetime
    total: int = 0
    page: int
    page_size: int
    items: list[MaintenanceIncident] = []


def incident_query(context, building_id, as_of):
    # Count a request only once per device. Linked child requests share or subdivide
    # a known incident and are omitted. The most recent qualifying order is its evidence.
    return (
        select(
            WorkOrder.asset_id, ServiceRequest.id.label("request_id"),
            ServiceRequest.code.label("request_code"), ServiceRequest.created_at.label("occurred_at"),
            ServiceRequest.repeat_cause.label("recorded_cause"), WorkOrder.id.label("work_order_id"),
            WorkOrder.code.label("work_order_code"),
        )
        .select_from(WorkOrder)
        .join(ServiceRequest, ServiceRequest.id == WorkOrder.service_request_id)
        .where(
            *context.scope_conditions(WorkOrder), *context.scope_conditions(ServiceRequest),
            WorkOrder.building_id == building_id, ServiceRequest.building_id == building_id,
            WorkOrder.status.in_(COUNTED_ORDER_STATES), WorkOrder.created_at <= as_of,
            ServiceRequest.status != "CANCELLED", ServiceRequest.linked_request_id.is_(None),
            ServiceRequest.created_at.between(as_of - timedelta(days=WINDOW_DAYS), as_of),
        )
        .distinct(WorkOrder.asset_id, ServiceRequest.id)
        .order_by(WorkOrder.asset_id, ServiceRequest.id, WorkOrder.created_at.desc(), WorkOrder.id.desc())
    )


def building_risks(session, context, building_id, as_of, minimum, page, page_size):
    asset_scope = (*context.scope_conditions(Asset), Asset.building_id == building_id, Asset.status == "ACTIVE")
    active_assets = session.scalar(select(func.count(Asset.id)).where(*asset_scope))
    incidents = incident_query(context, building_id, as_of).subquery()

    linked_requests = select(incidents.c.request_id).where(incidents.c.asset_id.is_not(None))
    unlinked = session.scalar(select(func.count(incidents.c.request_id)).where(
        incidents.c.asset_id.is_(None), ~incidents.c.request_id.in_(linked_requests),
    ))

    summary = (
        select(
            Asset.id.label("asset_id"), Asset.code, Asset.name,
            func.count(incidents.c.request_id).label("incident_count"),
            func.max(incidents.c.occurred_at).label("latest_incident_at"),
        )
        .join(incidents, incidents.c.asset_id == Asset.id)
        .where(*asset_scope)
        .group_by(Asset.id)
        .subquery()
    )
    assets_with_incidents, total = session.execute(select(
        func.count(), func.count().filter(summary.c.incident_count >= minimum),
    ).select_from(summary)).one()
    page = min(page, max(1, (total + page_size - 1) // page_size))

    last_maintenance = select(func.max(MaintenanceHistory.completed_at)).where(
        *context.scope_conditions(MaintenanceHistory), MaintenanceHistory.asset_id == summary.c.asset_id,
        MaintenanceHistory.completed_at <= as_of,
    ).correlate(summary).scalar_subquery()
    next_due = select(func.min(MaintenancePlan.next_due_at)).where(
        *context.scope_conditions(MaintenancePlan), MaintenancePlan.building_id == building_id,
        MaintenancePlan.asset_id == summary.c.asset_id, MaintenancePlan.is_active.is_(True),
    ).correlate(summary).scalar_subquery()
    rows = session.execute(select(
        summary, last_maintenance.label("last_maintenance_at"), next_due.label("next_plan_due_at"),
    ).where(summary.c.incident_count >= minimum).order_by(
        summary.c.incident_count.desc(), summary.c.latest_incident_at.desc(), summary.c.code, summary.c.asset_id,
    ).offset((page - 1) * page_size).limit(page_size))
    return MaintenanceRiskView(
        enabled=True, as_of=as_of, minimum_incidents=minimum, page=page, page_size=page_size,
        active_assets=active_assets, assets_with_incidents=assets_with_incidents,
        unlinked_request_count=unlinked, total=total,
        items=[AssetRisk.model_validate(row._mapping) for row in rows],
    )


def asset_incidents(session, context, asset, as_of, page, page_size):
    records = incident_query(context, asset.building_id, as_of).where(WorkOrder.asset_id == asset.id).subquery()
    total = session.scalar(select(func.count()).select_from(records))
    page = min(page, max(1, (total + page_size - 1) // page_size))
    rows = session.execute(select(records).order_by(
        records.c.occurred_at.desc(), records.c.request_id,
    ).offset((page - 1) * page_size).limit(page_size))
    return MaintenanceIncidentsView(
        status="AVAILABLE", as_of=as_of, total=total, page=page, page_size=page_size,
        items=[MaintenanceIncident.model_validate(row._mapping) for row in rows],
    )
