"""Follow-up signals derived from the existing request, complaint and review records."""

from sqlalchemy import Uuid, and_, cast, func, or_, select
from sqlalchemy.orm import load_only

from app.models.building import Building
from app.models.platform import AuditEvent
from app.models.resident_portal import PortalRequestMessage
from app.models.service import CaseRecord, ServiceRequest
from app.schemas.r2 import RequestAttentionSignal
from app.services.resident_request_followup import latest_recheck_value, open_request_complaints, recheck_needs_staff
from app.services.sad_completion import sla_deadline, sla_is_paused


SLA_ACTIVE = ("NEW", "TRIAGED", "IN_PROGRESS", "WAITING_INFO")


def attention_candidates(now):
    # A calendar or a pause can move the deadline later than this lower bound.
    earliest_deadline = ServiceRequest.sla_started_at + func.make_interval(
        0, 0, 0, 0, 0, ServiceRequest.sla_duration_minutes,
    )
    return or_(
        and_(ServiceRequest.status.in_(SLA_ACTIVE), earliest_deadline <= now),
        open_request_complaints(ServiceRequest).correlate(ServiceRequest).exists(),
        recheck_needs_staff(),
    )


def request_attention_rows(session, scope, now):
    """Load one row per scoped request, with its current sources and verified signals."""
    complaint = open_request_complaints(ServiceRequest).with_only_columns(CaseRecord.id).order_by(
        CaseRecord.created_at, CaseRecord.id,
    ).limit(1).correlate(ServiceRequest).scalar_subquery()
    recheck = cast(latest_recheck_value(AuditEvent.after_data["message_id"].as_string()), Uuid)
    statement = select(
        ServiceRequest, Building.name, CaseRecord.id, CaseRecord.created_at, func.left(CaseRecord.reason, 240),
        PortalRequestMessage.id, PortalRequestMessage.created_at, func.left(PortalRequestMessage.message, 240),
    ).select_from(ServiceRequest).options(load_only(
        ServiceRequest.id, ServiceRequest.code, ServiceRequest.title, ServiceRequest.building_id,
        ServiceRequest.status, ServiceRequest.priority, ServiceRequest.created_at, ServiceRequest.sla_started_at,
        ServiceRequest.sla_duration_minutes, ServiceRequest.sla_policy_snapshot, ServiceRequest.sla_pauses,
    )).join(Building, (Building.id == ServiceRequest.building_id) & (Building.site_id == ServiceRequest.site_id)
    ).outerjoin(CaseRecord, CaseRecord.id == complaint
    ).outerjoin(PortalRequestMessage, and_(
        PortalRequestMessage.id == recheck,
        PortalRequestMessage.tenant_id == ServiceRequest.tenant_id,
        PortalRequestMessage.site_id == ServiceRequest.site_id,
        PortalRequestMessage.building_id == ServiceRequest.building_id,
        PortalRequestMessage.service_request_id == ServiceRequest.id,
        recheck_needs_staff(),
    )).where(*scope)
    for request, building, case_id, case_at, case_reason, message_id, message_at, message_reason in session.execute(statement):
        signals = []
        if request.status in SLA_ACTIVE and not sla_is_paused(request):
            deadline = sla_deadline(request, as_of=now)
            if deadline <= now:
                signals.append(RequestAttentionSignal(code="SLA_OVERDUE", since=deadline, source_id=request.id))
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
