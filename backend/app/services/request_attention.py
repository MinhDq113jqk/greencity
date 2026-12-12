"""Follow-up signals derived from the existing request, complaint and review records."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import String, Uuid, and_, cast, func, or_, select

from app.models.building import Building
from app.models.resident_portal import PortalRequestMessage
from app.models.service import CaseRecord, ServiceRequest, WorkOrder
from app.schemas.r2 import RequestAttentionSignal
from app.services.resident_request_followup import (
    has_open_request_complaint,
    latest_recheck_subquery,
    recheck_needs_staff,
)
from app.services.sad_completion import sla_deadline, sla_is_paused


SLA_ACTIVE = ("NEW", "TRIAGED", "IN_PROGRESS", "WAITING_INFO")


@dataclass(slots=True, frozen=True)
class LightAttentionRequest:
    id: UUID
    code: str
    title: str
    building_id: UUID
    status: str
    priority: str
    created_at: datetime
    closed_at: datetime | None
    sla_started_at: datetime
    sla_duration_minutes: int
    sla_policy_snapshot: dict[str, Any] | None
    sla_pauses: list[dict[str, Any]] | None


def attention_candidates(now, *, tenant_id: UUID | None = None, site_id: UUID | None = None):
    # A calendar or a pause can move the deadline later than this lower bound.
    earliest_deadline = ServiceRequest.sla_started_at + func.make_interval(
        0, 0, 0, 0, 0, ServiceRequest.sla_duration_minutes,
    )
    return or_(
        and_(ServiceRequest.status.in_(SLA_ACTIVE), earliest_deadline <= now),
        has_open_request_complaint(ServiceRequest, tenant_id=tenant_id, site_id=site_id),
        recheck_needs_staff(tenant_id=tenant_id, site_id=site_id),
    )


def request_attention_rows(session, scope, now, *, tenant_id: UUID | None = None, site_id: UUID | None = None):
    """Load one row per scoped request, with its current sources and verified signals."""
    complaint_conds = [
        CaseRecord.status != "CLOSED",
        CaseRecord.source_service_request_id.is_not(None),
        CaseRecord.building_id.is_not(None),
    ]
    if tenant_id is not None:
        complaint_conds.append(CaseRecord.tenant_id == tenant_id)
    if site_id is not None:
        complaint_conds.append(CaseRecord.site_id == site_id)
    earliest_complaint = (
        select(
            CaseRecord.source_service_request_id.label("sr_id"),
            CaseRecord.tenant_id.label("tenant_id"),
            CaseRecord.site_id.label("site_id"),
            CaseRecord.building_id.label("building_id"),
            CaseRecord.id.label("case_id"),
            CaseRecord.created_at.label("case_at"),
            func.left(CaseRecord.reason, 240).label("case_reason"),
        )
        .where(*complaint_conds)
        .distinct(
            CaseRecord.source_service_request_id,
            CaseRecord.tenant_id,
            CaseRecord.site_id,
            CaseRecord.building_id,
        )
        .order_by(
            CaseRecord.source_service_request_id,
            CaseRecord.tenant_id,
            CaseRecord.site_id,
            CaseRecord.building_id,
            CaseRecord.created_at,
            CaseRecord.id,
        )
        .subquery()
    )
    lr = latest_recheck_subquery(tenant_id=tenant_id, site_id=site_id)
    recheck_active = or_(
        lr.c.action == "request_recheck",
        and_(lr.c.action == "accept_recheck", ServiceRequest.status == "IN_PROGRESS"),
        and_(
            ServiceRequest.status.in_(("IN_PROGRESS", "RESOLVED")),
            lr.c.work_order_id_str.is_not(None),
            select(WorkOrder.id)
            .where(
                WorkOrder.service_request_id == ServiceRequest.id,
                WorkOrder.tenant_id == ServiceRequest.tenant_id,
                WorkOrder.site_id == ServiceRequest.site_id,
                WorkOrder.building_id == ServiceRequest.building_id,
                cast(WorkOrder.id, String) == lr.c.work_order_id_str,
                WorkOrder.status == "CANCELLED",
            )
            .correlate(ServiceRequest, lr)
            .exists(),
        ),
    )
    statement = (
        select(
            ServiceRequest.id,
            ServiceRequest.code,
            ServiceRequest.title,
            ServiceRequest.building_id,
            ServiceRequest.status,
            ServiceRequest.priority,
            ServiceRequest.created_at,
            ServiceRequest.closed_at,
            ServiceRequest.sla_started_at,
            ServiceRequest.sla_duration_minutes,
            ServiceRequest.sla_policy_snapshot,
            ServiceRequest.sla_pauses,
            Building.name,
            earliest_complaint.c.case_id,
            earliest_complaint.c.case_at,
            earliest_complaint.c.case_reason,
            PortalRequestMessage.id,
            PortalRequestMessage.created_at,
            func.left(PortalRequestMessage.message, 240),
        )
        .select_from(ServiceRequest)
        .join(Building, (Building.id == ServiceRequest.building_id) & (Building.site_id == ServiceRequest.site_id))
        .outerjoin(
            earliest_complaint,
            and_(
                earliest_complaint.c.sr_id == ServiceRequest.id,
                earliest_complaint.c.tenant_id == ServiceRequest.tenant_id,
                earliest_complaint.c.site_id == ServiceRequest.site_id,
                earliest_complaint.c.building_id == ServiceRequest.building_id,
            ),
        )
        .outerjoin(
            lr,
            and_(
                lr.c.sr_id == ServiceRequest.id,
                lr.c.tenant_id == ServiceRequest.tenant_id,
                lr.c.site_id == ServiceRequest.site_id,
            ),
        )
        .outerjoin(
            PortalRequestMessage,
            and_(
                lr.c.message_id_str.is_not(None),
                PortalRequestMessage.id == cast(lr.c.message_id_str, Uuid),
                PortalRequestMessage.tenant_id == ServiceRequest.tenant_id,
                PortalRequestMessage.site_id == ServiceRequest.site_id,
                PortalRequestMessage.building_id == ServiceRequest.building_id,
                PortalRequestMessage.service_request_id == ServiceRequest.id,
                recheck_active,
            ),
        )
        .where(*scope)
    )
    for (
        req_id,
        req_code,
        req_title,
        req_building_id,
        req_status,
        req_priority,
        req_created_at,
        req_closed_at,
        req_sla_started_at,
        req_sla_duration_minutes,
        req_sla_policy,
        req_sla_pauses,
        building,
        case_id,
        case_at,
        case_reason,
        message_id,
        message_at,
        message_reason,
    ) in session.execute(statement):
        request = LightAttentionRequest(
            id=req_id,
            code=req_code,
            title=req_title,
            building_id=req_building_id,
            status=req_status,
            priority=req_priority,
            created_at=req_created_at,
            closed_at=req_closed_at,
            sla_started_at=req_sla_started_at,
            sla_duration_minutes=req_sla_duration_minutes,
            sla_policy_snapshot=req_sla_policy,
            sla_pauses=req_sla_pauses,
        )
        signals = []
        if req_status in SLA_ACTIVE and not sla_is_paused(request):
            deadline = sla_deadline(request, as_of=now)
            if deadline <= now:
                signals.append(RequestAttentionSignal(code="SLA_OVERDUE", since=deadline, source_id=req_id))
        if case_id is not None:
            signals.append(RequestAttentionSignal(
                code="COMPLAINT_OPEN", since=case_at, source_id=case_id, reason=case_reason,
            ))
        if message_id is not None:
            signals.append(RequestAttentionSignal(
                code="RECHECK_PENDING", since=message_at, source_id=message_id, reason=message_reason,
            ))
        if signals:
            yield request, building, signals
