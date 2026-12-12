from app.services.sad_completion import sla_deadline
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta, timezone
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import and_, case, func, literal, or_, select, text, union_all
from starlette.concurrency import run_in_threadpool

from app.api.assistant import consume_request_budget
from app.core.exceptions import AppError
from app.core.policy import UserContext, get_current_user_context, scope_not_found
from app.models.platform import AuditEvent, DomainEvent, NotificationReadModel
from app.models.billing import ArLedgerEntry, BillingAccount, BillingInvoice, Payment, PaymentAllocation
from app.models.financial_control import FinanceCommand
from app.models.building import Building
from app.models.maintenance import MaintenanceOccurrence, MaintenancePlan
from app.models.operations import CleaningArea, CleaningRouteStop, CleaningTask, SecurityIncident
from app.models.service import ServiceCategory, ServiceRequest, ServiceRequestAppointment, WorkOrder
from app.models.support_call import SupportCall
from app.models.support_chat import SupportChat
from app.schemas.r5 import (
    AuditEventListResponse,
    AuditEventView,
    DashboardBuildingOption,
    DashboardDrillDownItem,
    DashboardDrillDownResponse,
    DashboardMetric,
    DashboardPreviousSnapshot,
    DashboardSupportCareSummary,
    DashboardTrendPoint,
    DashboardView,
    DeliveryStatus,
    NotificationListResponse,
    NotificationView,
    OutboxEventListResponse,
    OutboxEventView,
)
from app.services.r2 import SERVICE_REQUEST_REOPENED, audit
from app.services.executive_briefing import (
    METRICS, BriefBuilding, BriefFact, BriefInput, BriefOptions, ExecutiveBrief,
    briefing_cutoffs, current_week, needs_attention, select_priorities, week_start_at,
)
from app.services.operational_control import building_scope
from app.services.work_order_inbox import active_technical_notifications
from app.services.repair_appointments import active_repair_appointment_notifications
from app.services.billing_review_inbox import active_billing_review_notifications
from app.services.finance_command_inbox import active_finance_command_notifications
from app.services.utility_bill_alerts import UTILITY_ALERT_NOTICE, visible_utility_notices
from app.services.staff_overview import (
    OverviewPeriod, OverviewRole, StaffOverview, StaffQueue, build_staff_overview, build_staff_queue,
)
from app.services.staff_dispatch_queue import DispatchStaffRole, RecommendedQueue, build_recommended_queue
from app.services.summary_cache import user_scope_cache_prefix


router = APIRouter(tags=["R5 control and audit"])

AUDIT_READ_ROLES = frozenset({"admin", "director", "accountant"})
DASHBOARD_READ_ROLES = frozenset({"admin", "director"})
OUTBOX_OPERATOR_ROLES = frozenset({"admin", "director"})
FINANCIAL_AUDIT_RESOURCE_TYPES = frozenset({
    "AccountingPeriod", "BillingAccount", "BillingInvoice", "BillingRun",
    "FeePolicy", "FeePolicyVersion", "OverpaymentCredit", "Payment",
    "PaymentAllocation", "UnmatchedPayment", "BillingReview", "FinanceCommand",
    "FinancePolicy", "ArCase", "PortalPaymentIntent", "PortalDeposit",
    "PortalFinancialAdjustment", "PortalFeeSource", "TreasuryAccount",
    "TreasuryMovement", "Expense", "CommercialLedger", "PendingCharge",
    "UtilityBillAlertSetting",
})


def _building_visibility_conditions(context: UserContext, model, roles: frozenset[str]):
    context.assert_active_site()
    grants = tuple(grant for grant in context.role_grants if grant.role in roles)
    if any(grant.building_id is None for grant in grants):
        return ()
    building_ids = [grant.building_id for grant in grants if grant.building_id is not None]
    if not building_ids:
        raise scope_not_found()
    return (model.building_id.in_(building_ids),)


def _assert_site_wide_outbox_operator(context: UserContext) -> None:
    context.assert_role(*OUTBOX_OPERATOR_ROLES)
    context.assert_active_site()
    if not any(grant.role in OUTBOX_OPERATOR_ROLES and grant.building_id is None
               for grant in context.role_grants):
        raise scope_not_found()


def _audit_view(event: AuditEvent) -> AuditEventView:
    return AuditEventView.model_validate(event)


def _as_of_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise AppError("ERR-VALIDATION", "as_of phải có timezone.", 422)
    return value.astimezone(UTC)


def _dashboard_scope(context, model, building_id):
    conditions = (*context.scope_conditions(model), *_building_visibility_conditions(context, model, DASHBOARD_READ_ROLES))
    return (*conditions, model.building_id == building_id) if building_id is not None else conditions


@dataclass(slots=True, frozen=True)
class _LightDashboardRequest:
    id: UUID
    building_id: UUID | None
    code: str | None
    title: str | None
    status: str
    closed_at: datetime | None
    sla_started_at: datetime
    sla_duration_minutes: int
    sla_policy_snapshot: dict[str, Any] | None
    sla_pauses: list[dict[str, Any]] | None


def _inactive_requests_multi(
    session,
    context: UserContext,
    cutoffs: tuple[datetime, ...],
    request_ids: list[UUID],
) -> list[set[UUID]]:
    if not request_ids or not cutoffs:
        return [set() for _ in cutoffs]
    event_fields = (AuditEvent.id, AuditEvent.event_type, AuditEvent.action, AuditEvent.before_data,
                    AuditEvent.after_data, AuditEvent.created_at, AuditEvent.correlation_id)
    event_scope = context.scope_conditions(AuditEvent)
    request_events = select(AuditEvent.resource_id.label("request_id"), *event_fields).where(
        *event_scope,
        AuditEvent.resource_type == "ServiceRequest",
        AuditEvent.resource_id.in_(request_ids),
        or_(AuditEvent.event_type.in_((SERVICE_REQUEST_REOPENED, "ServiceRequestClosed")),
            (AuditEvent.event_type == "ResidentConversationUpdated")
            & AuditEvent.action.in_(("confirm", "accept_recheck"))),
    )
    work_events = select(WorkOrder.service_request_id.label("request_id"), *event_fields).select_from(WorkOrder).join(
        AuditEvent, AuditEvent.resource_id == WorkOrder.id,
    ).where(
        *event_scope, *context.scope_conditions(WorkOrder),
        AuditEvent.resource_type == "WorkOrder", AuditEvent.event_type == "WorkOrderReopened",
        WorkOrder.service_request_id.in_(request_ids),
    )
    history = request_events.union_all(work_events).subquery()
    events = session.execute(select(history).order_by(history.c.created_at, history.c.id)).all()
    if not events:
        return [set() for _ in cutoffs]
    archived = {(event.request_id, event.correlation_id) for event in events
                if event.event_type == SERVICE_REQUEST_REOPENED}
    inactive_sets = [set() for _ in cutoffs]
    closed_at = {}
    for event in events:
        identifier = event.request_id
        before = event.before_data or {}
        after = event.after_data or {}
        if event.event_type == SERVICE_REQUEST_REOPENED:
            start = datetime.fromisoformat(before["inactive_since"])
            end = datetime.fromisoformat(after["reopened_at"])
            for idx, cutoff in enumerate(cutoffs):
                if start <= cutoff < end:
                    inactive_sets[idx].add(identifier)
            closed_at.pop(identifier, None)
        elif event.event_type == "ServiceRequestClosed" or (
            event.action == "confirm" and before.get("status") == "RESOLVED" and after.get("status") == "CLOSED"
        ):
            closed_at[identifier] = (datetime.fromisoformat(after["closed_at"])
                                     if after.get("closed_at") else event.created_at)
        elif (event.action == "accept_recheck" or event.event_type == "WorkOrderReopened") and (
            identifier, event.correlation_id
        ) not in archived:
            # Older reopen operations only recorded the state change. Recover the interval
            # from an actual preceding close when that event is available.
            start = closed_at.pop(identifier, None)
            was_closed = event.event_type == "WorkOrderReopened" or before.get("status") == "CLOSED"
            if was_closed and start is not None:
                for idx, cutoff in enumerate(cutoffs):
                    if start <= cutoff < event.created_at:
                        inactive_sets[idx].add(identifier)
    return inactive_sets


def _inactive_requests_at(session, context: UserContext, as_of: datetime, request_ids: list[UUID]) -> set[UUID]:
    return _inactive_requests_multi(session, context, (as_of,), request_ids)[0]


def _open_dashboard_requests(session, context: UserContext, as_of: datetime, building_id=None) -> list[_LightDashboardRequest]:
    raw_rows = session.execute(
        select(
            ServiceRequest.id,
            ServiceRequest.building_id,
            ServiceRequest.code,
            ServiceRequest.title,
            ServiceRequest.status,
            ServiceRequest.closed_at,
            ServiceRequest.sla_started_at,
            ServiceRequest.sla_duration_minutes,
            ServiceRequest.sla_policy_snapshot,
            ServiceRequest.sla_pauses,
        ).where(
            *_dashboard_scope(context, ServiceRequest, building_id),
            ServiceRequest.sla_started_at <= as_of,
            or_(ServiceRequest.resolved_at.is_(None), ServiceRequest.resolved_at > as_of),
            or_(ServiceRequest.closed_at.is_(None), ServiceRequest.closed_at > as_of),
        )
    ).all()
    if not raw_rows:
        return []
    records = [_LightDashboardRequest(*row) for row in raw_rows]
    inactive = _inactive_requests_at(session, context, as_of, [record.id for record in records])
    return [record for record in records if record.id not in inactive]


def _open_dashboard_request_count(session, context: UserContext, as_of: datetime, building_id=None) -> int:
    request_ids = list(session.scalars(select(ServiceRequest.id).where(
        *_dashboard_scope(context, ServiceRequest, building_id),
        ServiceRequest.sla_started_at <= as_of,
        or_(ServiceRequest.resolved_at.is_(None), ServiceRequest.resolved_at > as_of),
        or_(ServiceRequest.closed_at.is_(None), ServiceRequest.closed_at > as_of),
    )).all())
    if not request_ids:
        return 0
    inactive = _inactive_requests_at(session, context, as_of, request_ids)
    return len(request_ids) - len(inactive)


def _dashboard_requests(session, context: UserContext, as_of: datetime, building_id=None) -> list[_LightDashboardRequest]:
    # Mathematical lower bound: sla_deadline(record) >= sla_started_at + sla_duration_minutes
    # because working hours <= 24h/day and pauses only extend the deadline.
    min_elapsed_deadline = ServiceRequest.sla_started_at + func.make_interval(
        0, 0, 0, 0, 0, ServiceRequest.sla_duration_minutes,
    )
    raw_rows = session.execute(
        select(
            ServiceRequest.id,
            ServiceRequest.building_id,
            ServiceRequest.code,
            ServiceRequest.title,
            ServiceRequest.status,
            ServiceRequest.closed_at,
            ServiceRequest.sla_started_at,
            ServiceRequest.sla_duration_minutes,
            ServiceRequest.sla_policy_snapshot,
            ServiceRequest.sla_pauses,
        ).where(
            *_dashboard_scope(context, ServiceRequest, building_id),
            ServiceRequest.sla_started_at <= as_of,
            min_elapsed_deadline <= as_of,
            or_(ServiceRequest.resolved_at.is_(None), ServiceRequest.resolved_at > as_of),
            or_(ServiceRequest.closed_at.is_(None), ServiceRequest.closed_at > as_of),
        )
    ).all()
    if not raw_rows:
        return []
    candidates = [_LightDashboardRequest(*row) for row in raw_rows]
    inactive = _inactive_requests_at(session, context, as_of, [record.id for record in candidates])
    return [
        record for record in candidates
        if record.id not in inactive and sla_deadline(record, as_of=as_of) <= as_of
    ]


def _dashboard_request_two_window_counts(
    session,
    context: UserContext,
    as_of: datetime,
    previous_as_of: datetime,
    building_id=None,
) -> tuple[int, int, int, int]:
    """Single-pass lightweight computation of (sla_overdue_curr, open_curr, sla_overdue_prev, open_prev)."""
    rows = session.execute(
        select(
            ServiceRequest.id,
            ServiceRequest.status,
            ServiceRequest.resolved_at,
            ServiceRequest.closed_at,
            ServiceRequest.sla_started_at,
            ServiceRequest.sla_duration_minutes,
            ServiceRequest.sla_policy_snapshot,
            ServiceRequest.sla_pauses,
        ).where(
            *_dashboard_scope(context, ServiceRequest, building_id),
            ServiceRequest.sla_started_at <= as_of,
            or_(ServiceRequest.resolved_at.is_(None), ServiceRequest.resolved_at > previous_as_of),
            or_(ServiceRequest.closed_at.is_(None), ServiceRequest.closed_at > previous_as_of),
        )
    ).all()
    if not rows:
        return 0, 0, 0, 0

    all_ids = [r[0] for r in rows]
    inactive_curr, inactive_prev = _inactive_requests_multi(session, context, (as_of, previous_as_of), all_ids)

    open_curr = 0
    overdue_curr = 0
    open_prev = 0
    overdue_prev = 0

    for req_id, st, resolved_at, closed_at, started_at, dur_mins, pol, pauses in rows:
        min_deadline = started_at + timedelta(minutes=dur_mins)
        light_rec: _LightDashboardRequest | None = None

        # Current cutoff (as_of)
        if (
            (resolved_at is None or resolved_at > as_of)
            and (closed_at is None or closed_at > as_of)
            and req_id not in inactive_curr
        ):
            open_curr += 1
            if min_deadline <= as_of:
                if not pauses and not pol:
                    overdue_curr += 1
                else:
                    light_rec = _LightDashboardRequest(
                        req_id, None, None, None, st, closed_at, started_at, dur_mins, pol, pauses
                    )
                    if sla_deadline(light_rec, as_of=as_of) <= as_of:
                        overdue_curr += 1

        # Previous cutoff (previous_as_of); resolved_at > previous_as_of and closed_at > previous_as_of hold via SQL WHERE
        if started_at <= previous_as_of and req_id not in inactive_prev:
            open_prev += 1
            if min_deadline <= previous_as_of:
                if not pauses and not pol:
                    overdue_prev += 1
                else:
                    if light_rec is None:
                        light_rec = _LightDashboardRequest(
                            req_id, None, None, None, st, closed_at, started_at, dur_mins, pol, pauses
                        )
                    if sla_deadline(light_rec, as_of=previous_as_of) <= previous_as_of:
                        overdue_prev += 1

    return overdue_curr, open_curr, overdue_prev, open_prev


def _dashboard_request_window_counts(
    session,
    context: UserContext,
    as_of: datetime,
    previous_as_of: datetime,
    building_id=None,
) -> tuple[int, int, int]:
    """Single-pass lightweight computation of (sla_overdue_count, open_request_count, prev_sla_overdue)."""
    overdue_curr, open_curr, overdue_prev, _ = _dashboard_request_two_window_counts(
        session, context, as_of, previous_as_of, building_id,
    )
    return overdue_curr, open_curr, overdue_prev


def _dashboard_maintenance_query(context: UserContext, as_of: datetime, building_id=None):
    return select(MaintenanceOccurrence, MaintenancePlan).join(
        MaintenancePlan, MaintenancePlan.id == MaintenanceOccurrence.plan_id,
    ).where(
        *_dashboard_scope(context, MaintenanceOccurrence, building_id),
        MaintenancePlan.created_at <= as_of,
        MaintenanceOccurrence.created_at <= as_of,
        MaintenanceOccurrence.due_at <= as_of,
        or_(MaintenanceOccurrence.completed_at.is_(None), MaintenanceOccurrence.completed_at > as_of),
    ).order_by(MaintenanceOccurrence.due_at, MaintenanceOccurrence.id)


def _dashboard_maintenance(session, context: UserContext, as_of: datetime, building_id=None):
    return session.execute(_dashboard_maintenance_query(context, as_of, building_id)).all()


def _cleaning_rework_query(context: UserContext, as_of: datetime, building_id):
    # REWORK_REQUIRED is terminal. submitted_at is written in the same
    # transition that records the failed checklist, so it is a stable cutoff.
    return select(CleaningTask).where(
        *_dashboard_scope(context, CleaningTask, building_id),
        CleaningTask.status == "REWORK_REQUIRED",
        CleaningTask.submitted_at.is_not(None),
        CleaningTask.submitted_at <= as_of,
    )


def _dashboard_cleaning(session, context: UserContext, as_of: datetime, building_id=None) -> list[CleaningTask]:
    query = _cleaning_rework_query(context, as_of, building_id)
    return session.scalars(query.order_by(CleaningTask.submitted_at, CleaningTask.id)).all()


def _weekly_cleaning_task_rework(context, cutoff, building_id):
    return _cleaning_rework_query(context, cutoff, building_id).where(CleaningTask.submitted_at >= week_start_at(cutoff))


def _weekly_cleaning_request_rework(context, cutoff, building_id):
    # Use the department saved at the time of rework and count each request once per week.
    reworks = select(AuditEvent.resource_id, AuditEvent.building_id,
                     func.min(AuditEvent.created_at).label("occurred_at")).where(
        *_dashboard_scope(context, AuditEvent, building_id),
        AuditEvent.resource_type == "ServiceRequest",
        AuditEvent.event_type == "ServiceRequestDepartmentReworkRequested",
        AuditEvent.after_data["routing_department"].as_string() == "CLEANING",
        AuditEvent.created_at >= week_start_at(cutoff), AuditEvent.created_at <= cutoff,
    ).group_by(AuditEvent.resource_id, AuditEvent.building_id).subquery()
    return select(ServiceRequest, reworks.c.occurred_at).join(reworks, and_(
        ServiceRequest.id == reworks.c.resource_id, ServiceRequest.building_id == reworks.c.building_id,
    )).where(*_dashboard_scope(context, ServiceRequest, building_id))


def _dashboard_incidents_query(context: UserContext, as_of: datetime, building_id=None):
    return select(SecurityIncident).where(
        *_dashboard_scope(context, SecurityIncident, building_id),
        SecurityIncident.created_at <= as_of,
        or_(SecurityIncident.resolved_at.is_(None), SecurityIncident.resolved_at > as_of),
        or_(SecurityIncident.closed_at.is_(None), SecurityIncident.closed_at > as_of),
    ).order_by(SecurityIncident.occurred_at, SecurityIncident.id)


def _dashboard_incidents(session, context: UserContext, as_of: datetime, building_id=None) -> list[SecurityIncident]:
    return session.scalars(_dashboard_incidents_query(context, as_of, building_id)).all()


def _dashboard_debt_query(context: UserContext, as_of: datetime, building_id=None):
    balance = func.sum(ArLedgerEntry.debit_vnd - ArLedgerEntry.credit_vnd).label("balance_vnd")
    return select(BillingAccount, balance).join(
        ArLedgerEntry, ArLedgerEntry.billing_account_id == BillingAccount.id,
    ).where(
        *_dashboard_scope(context, ArLedgerEntry, building_id),
        ArLedgerEntry.effective_at <= as_of,
    ).group_by(BillingAccount.id).having(balance > 0).order_by(
        BillingAccount.account_number, BillingAccount.id,
    )


def _dashboard_debt(session, context: UserContext, as_of: datetime, building_id=None):
    return session.execute(_dashboard_debt_query(context, as_of, building_id)).all()


VN_DASHBOARD_TZ = timezone(timedelta(hours=7))


def _dashboard_maintenance_count(session, context: UserContext, as_of: datetime, building_id=None) -> int:
    return int(session.scalar(select(func.count(MaintenanceOccurrence.id)).join(
        MaintenancePlan, MaintenancePlan.id == MaintenanceOccurrence.plan_id,
    ).where(
        *_dashboard_scope(context, MaintenanceOccurrence, building_id),
        MaintenancePlan.created_at <= as_of,
        MaintenanceOccurrence.created_at <= as_of,
        MaintenanceOccurrence.due_at <= as_of,
        or_(MaintenanceOccurrence.completed_at.is_(None), MaintenanceOccurrence.completed_at > as_of),
    )) or 0)


def _dashboard_maintenance_pair_counts(
    session, context: UserContext, as_of: datetime, prev_as_of: datetime, building_id=None,
) -> tuple[int, int]:
    curr_cond = or_(MaintenanceOccurrence.completed_at.is_(None), MaintenanceOccurrence.completed_at > as_of)
    prev_cond = and_(
        MaintenancePlan.created_at <= prev_as_of,
        MaintenanceOccurrence.created_at <= prev_as_of,
        MaintenanceOccurrence.due_at <= prev_as_of,
        or_(MaintenanceOccurrence.completed_at.is_(None), MaintenanceOccurrence.completed_at > prev_as_of),
    )
    curr, prev = session.execute(
        select(
            func.count(MaintenanceOccurrence.id).filter(curr_cond),
            func.count(MaintenanceOccurrence.id).filter(prev_cond),
        )
        .join(MaintenancePlan, MaintenancePlan.id == MaintenanceOccurrence.plan_id)
        .where(
            *_dashboard_scope(context, MaintenanceOccurrence, building_id),
            MaintenancePlan.created_at <= as_of,
            MaintenanceOccurrence.created_at <= as_of,
            MaintenanceOccurrence.due_at <= as_of,
            or_(MaintenanceOccurrence.completed_at.is_(None), MaintenanceOccurrence.completed_at > prev_as_of),
        )
    ).one()
    return int(curr or 0), int(prev or 0)


def _dashboard_cleaning_count(session, context: UserContext, as_of: datetime, building_id=None) -> int:
    return int(session.scalar(
        select(func.count()).select_from(_cleaning_rework_query(context, as_of, building_id).subquery())
    ) or 0)


def _dashboard_cleaning_pair_counts(
    session, context: UserContext, as_of: datetime, prev_as_of: datetime, building_id=None,
) -> tuple[int, int]:
    curr, prev = session.execute(
        _cleaning_rework_query(context, as_of, building_id).with_only_columns(
            func.count(CleaningTask.id),
            func.count(CleaningTask.id).filter(CleaningTask.submitted_at <= prev_as_of),
        )
    ).one()
    return int(curr or 0), int(prev or 0)


def _dashboard_incidents_counts(session, context: UserContext, as_of: datetime, building_id=None) -> tuple[int, int]:
    total, high = session.execute(select(
        func.count(SecurityIncident.id),
        func.count(SecurityIncident.id).filter(SecurityIncident.severity.in_(("HIGH", "CRITICAL"))),
    ).where(
        *_dashboard_scope(context, SecurityIncident, building_id),
        SecurityIncident.created_at <= as_of,
        or_(SecurityIncident.resolved_at.is_(None), SecurityIncident.resolved_at > as_of),
        or_(SecurityIncident.closed_at.is_(None), SecurityIncident.closed_at > as_of),
    )).one()
    return int(total or 0), int(high or 0)


def _dashboard_incidents_pair_counts(
    session, context: UserContext, as_of: datetime, prev_as_of: datetime, building_id=None,
) -> tuple[int, int, int]:
    curr_open = and_(
        or_(SecurityIncident.resolved_at.is_(None), SecurityIncident.resolved_at > as_of),
        or_(SecurityIncident.closed_at.is_(None), SecurityIncident.closed_at > as_of),
    )
    prev_open = and_(
        SecurityIncident.created_at <= prev_as_of,
        or_(SecurityIncident.resolved_at.is_(None), SecurityIncident.resolved_at > prev_as_of),
        or_(SecurityIncident.closed_at.is_(None), SecurityIncident.closed_at > prev_as_of),
    )
    total, high, prev_total = session.execute(
        select(
            func.count(SecurityIncident.id).filter(curr_open),
            func.count(SecurityIncident.id).filter(and_(curr_open, SecurityIncident.severity.in_(("HIGH", "CRITICAL")))),
            func.count(SecurityIncident.id).filter(prev_open),
        ).where(
            *_dashboard_scope(context, SecurityIncident, building_id),
            SecurityIncident.created_at <= as_of,
            or_(SecurityIncident.resolved_at.is_(None), SecurityIncident.resolved_at > prev_as_of),
            or_(SecurityIncident.closed_at.is_(None), SecurityIncident.closed_at > prev_as_of),
        )
    ).one()
    return int(total or 0), int(high or 0), int(prev_total or 0)


def _dashboard_debt_summary(session, context: UserContext, as_of: datetime, building_id=None) -> tuple[int, int]:
    balance = func.sum(ArLedgerEntry.debit_vnd - ArLedgerEntry.credit_vnd).label("balance_vnd")
    debt_sub = select(balance).where(
        *_dashboard_scope(context, ArLedgerEntry, building_id),
        ArLedgerEntry.effective_at <= as_of,
    ).group_by(ArLedgerEntry.billing_account_id).having(balance > 0).subquery()
    total_vnd, account_count = session.execute(
        select(func.coalesce(func.sum(debt_sub.c.balance_vnd), 0), func.count()).select_from(debt_sub)
    ).one()
    return int(total_vnd or 0), int(account_count or 0)


def _dashboard_debt_pair_summary(
    session, context: UserContext, as_of: datetime, prev_as_of: datetime, building_id=None,
) -> tuple[int, int, int]:
    curr_bal = func.sum(ArLedgerEntry.debit_vnd - ArLedgerEntry.credit_vnd).label("curr_bal")
    prev_bal = func.coalesce(
        func.sum(ArLedgerEntry.debit_vnd - ArLedgerEntry.credit_vnd).filter(ArLedgerEntry.effective_at <= prev_as_of),
        0,
    ).label("prev_bal")
    acct_sub = (
        select(curr_bal, prev_bal)
        .where(*_dashboard_scope(context, ArLedgerEntry, building_id), ArLedgerEntry.effective_at <= as_of)
        .group_by(ArLedgerEntry.billing_account_id)
        .subquery()
    )
    curr_vnd, curr_count, prev_vnd = session.execute(
        select(
            func.coalesce(func.sum(case((acct_sub.c.curr_bal > 0, acct_sub.c.curr_bal), else_=0)), 0),
            func.count().filter(acct_sub.c.curr_bal > 0),
            func.coalesce(func.sum(case((acct_sub.c.prev_bal > 0, acct_sub.c.prev_bal), else_=0)), 0),
        ).select_from(acct_sub)
    ).one()
    return int(curr_vnd or 0), int(curr_count or 0), int(prev_vnd or 0)


def _overdue_invoice_allocations_subquery(context: UserContext, as_of: datetime):
    return (
        select(
            PaymentAllocation.billing_invoice_id.label("billing_invoice_id"),
            func.sum(PaymentAllocation.amount_vnd).label("allocated_vnd"),
        )
        .select_from(PaymentAllocation)
        .join(Payment, Payment.id == PaymentAllocation.payment_id)
        .where(
            *context.scope_conditions(PaymentAllocation),
            PaymentAllocation.created_at <= as_of,
            Payment.status != "REVERSED",
        )
        .group_by(PaymentAllocation.billing_invoice_id)
        .subquery()
    )


def _dashboard_overdue_invoices_query(context: UserContext, as_of: datetime, building_id=None):
    cutoff_date = as_of.astimezone(VN_DASHBOARD_TZ).date()
    alloc_sub = _overdue_invoice_allocations_subquery(context, as_of)
    allocated = func.coalesce(alloc_sub.c.allocated_vnd, 0)
    unpaid_vnd = (BillingInvoice.total_vnd - allocated).label("unpaid_vnd")
    return (
        select(BillingInvoice, unpaid_vnd)
        .outerjoin(alloc_sub, alloc_sub.c.billing_invoice_id == BillingInvoice.id)
        .where(
            *_dashboard_scope(context, BillingInvoice, building_id),
            BillingInvoice.created_at <= as_of,
            BillingInvoice.status != "DRAFT",
            or_(BillingInvoice.voided_at.is_(None), BillingInvoice.voided_at > as_of),
            BillingInvoice.issued_on.is_not(None),
            BillingInvoice.issued_on <= cutoff_date,
            BillingInvoice.due_on.is_not(None),
            BillingInvoice.due_on < cutoff_date,
            BillingInvoice.total_vnd > allocated,
        )
        .order_by(BillingInvoice.due_on, BillingInvoice.invoice_number, BillingInvoice.id)
    )


def _dashboard_overdue_invoices_summary(
    session, context: UserContext, as_of: datetime, building_id=None,
) -> tuple[int, int]:
    cutoff_date = as_of.astimezone(VN_DASHBOARD_TZ).date()
    alloc_sub = _overdue_invoice_allocations_subquery(context, as_of)
    allocated = func.coalesce(alloc_sub.c.allocated_vnd, 0)
    total_vnd, inv_count = session.execute(
        select(
            func.coalesce(func.sum(BillingInvoice.total_vnd - allocated), 0),
            func.count(BillingInvoice.id),
        )
        .select_from(BillingInvoice)
        .outerjoin(alloc_sub, alloc_sub.c.billing_invoice_id == BillingInvoice.id)
        .where(
            *_dashboard_scope(context, BillingInvoice, building_id),
            BillingInvoice.created_at <= as_of,
            BillingInvoice.status != "DRAFT",
            or_(BillingInvoice.voided_at.is_(None), BillingInvoice.voided_at > as_of),
            BillingInvoice.issued_on.is_not(None),
            BillingInvoice.issued_on <= cutoff_date,
            BillingInvoice.due_on.is_not(None),
            BillingInvoice.due_on < cutoff_date,
            BillingInvoice.total_vnd > allocated,
        )
    ).one()
    return int(total_vnd or 0), int(inv_count or 0)


def _vn_day_expr(column):
    return func.date(func.timezone("Asia/Ho_Chi_Minh", column))


def _dashboard_7d_trend(
    session, context: UserContext, as_of: datetime, building_id=None,
) -> list[DashboardTrendPoint]:
    end_day = as_of.astimezone(VN_DASHBOARD_TZ).date()
    days = [end_day - timedelta(days=offset) for offset in range(6, -1, -1)]
    window_start = datetime.combine(days[0], time.min, tzinfo=VN_DASHBOARD_TZ).astimezone(UTC)

    opened_day = _vn_day_expr(ServiceRequest.created_at)
    b_opened = (
        select(literal("opened").label("kind"), opened_day.label("day"), func.count(ServiceRequest.id).label("cnt"))
        .where(
            *_dashboard_scope(context, ServiceRequest, building_id),
            ServiceRequest.created_at >= window_start,
            ServiceRequest.created_at <= as_of,
        )
        .group_by(opened_day)
    )

    resolved_day = _vn_day_expr(ServiceRequest.resolved_at)
    b_resolved = (
        select(literal("resolved").label("kind"), resolved_day.label("day"), func.count(ServiceRequest.id).label("cnt"))
        .where(
            *_dashboard_scope(context, ServiceRequest, building_id),
            ServiceRequest.created_at <= as_of,
            ServiceRequest.resolved_at.is_not(None),
            ServiceRequest.resolved_at >= window_start,
            ServiceRequest.resolved_at <= as_of,
        )
        .group_by(resolved_day)
    )

    incident_day = _vn_day_expr(SecurityIncident.occurred_at)
    b_incident = (
        select(literal("incident").label("kind"), incident_day.label("day"), func.count(SecurityIncident.id).label("cnt"))
        .where(
            *_dashboard_scope(context, SecurityIncident, building_id),
            SecurityIncident.created_at <= as_of,
            SecurityIncident.occurred_at >= window_start,
            SecurityIncident.occurred_at <= as_of,
        )
        .group_by(incident_day)
    )

    rework_day = _vn_day_expr(CleaningTask.submitted_at)
    b_rework = (
        _cleaning_rework_query(context, as_of, building_id)
        .where(CleaningTask.submitted_at >= window_start)
        .with_only_columns(literal("rework").label("kind"), rework_day.label("day"), func.count(CleaningTask.id).label("cnt"))
        .group_by(rework_day)
    )

    maps: dict[str, dict] = {"opened": {}, "resolved": {}, "incident": {}, "rework": {}}
    for kind, day_val, cnt_val in session.execute(union_all(b_opened, b_resolved, b_incident, b_rework)):
        maps[kind][day_val] = int(cnt_val or 0)

    return [
        DashboardTrendPoint(
            date=day,
            requests_opened=maps["opened"].get(day, 0),
            requests_resolved=maps["resolved"].get(day, 0),
            incidents_opened=maps["incident"].get(day, 0),
            cleaning_reworks=maps["rework"].get(day, 0),
        )
        for day in days
    ]


def _dashboard_support_care_summary(
    session,
    context: UserContext,
    as_of: datetime,
    building_id=None,
    window_days: int = 30,
) -> DashboardSupportCareSummary:
    window_start = as_of - timedelta(days=window_days)
    in_window = and_(SupportChat.created_at >= window_start, SupportChat.created_at <= as_of)
    open_at_cutoff = and_(
        SupportChat.created_at <= as_of,
        or_(SupportChat.closed_at.is_(None), SupportChat.closed_at > as_of),
    )
    closed_in_window = and_(in_window, SupportChat.closed_at.is_not(None), SupportChat.closed_at <= as_of)
    converted_in_window = and_(in_window, SupportChat.linked_service_request_id.is_not(None))
    replied_in_window = and_(
        in_window,
        SupportChat.first_staff_reply_at.is_not(None),
        SupportChat.first_staff_reply_at <= as_of,
    )
    csat_in_window = and_(
        SupportChat.csat_score.is_not(None),
        SupportChat.csat_submitted_at.is_not(None),
        SupportChat.csat_submitted_at >= window_start,
        SupportChat.csat_submitted_at <= as_of,
    )
    reply_minutes = func.greatest(
        0.0,
        func.extract("epoch", SupportChat.first_staff_reply_at - SupportChat.created_at) / 60.0,
    )
    chat_row = session.execute(
        select(
            func.count(SupportChat.id).filter(in_window),
            func.count(SupportChat.id).filter(open_at_cutoff),
            func.count(SupportChat.id).filter(closed_in_window),
            func.avg(reply_minutes).filter(replied_in_window),
            func.count(SupportChat.id).filter(converted_in_window),
            func.count(SupportChat.id).filter(csat_in_window),
            func.avg(SupportChat.csat_score).filter(csat_in_window),
        ).where(
            *_dashboard_scope(context, SupportChat, building_id),
            SupportChat.created_at <= as_of,
        )
    ).one()
    total_chats = int(chat_row[0] or 0)
    open_chats = int(chat_row[1] or 0)
    closed_chats = int(chat_row[2] or 0)
    avg_first_response = round(float(chat_row[3]), 1) if chat_row[3] is not None else None
    converted_requests = int(chat_row[4] or 0)
    csat_count = int(chat_row[5] or 0)
    avg_csat = round(float(chat_row[6]), 2) if chat_row[6] is not None else None
    conversion_rate_pct = round((converted_requests * 100.0) / total_chats, 1) if total_chats > 0 else None

    call_row = session.execute(
        select(
            func.count(SupportCall.id),
            func.count(SupportCall.id).filter(
                and_(
                    SupportCall.end_reason == "missed",
                    or_(SupportCall.ended_at.is_(None), SupportCall.ended_at <= as_of),
                )
            ),
        )
        .select_from(SupportCall)
        .join(
            SupportChat,
            and_(
                SupportChat.id == SupportCall.chat_id,
                SupportChat.tenant_id == SupportCall.tenant_id,
                SupportChat.site_id == SupportCall.site_id,
            ),
        )
        .where(
            *_dashboard_scope(context, SupportChat, building_id),
            SupportCall.created_at >= window_start,
            SupportCall.created_at <= as_of,
        )
    ).one()
    total_calls = int(call_row[0] or 0)
    missed_calls = int(call_row[1] or 0)

    appt_row = session.execute(
        select(
            func.count(ServiceRequestAppointment.id).filter(
                and_(
                    ServiceRequestAppointment.status == "CONFIRMED",
                    ServiceRequestAppointment.created_at >= window_start,
                )
            ),
            func.count(ServiceRequestAppointment.id).filter(
                ServiceRequestAppointment.status.in_(("PROPOSED", "RESCHEDULE_REQUESTED"))
            ),
        ).where(
            *_dashboard_scope(context, ServiceRequestAppointment, building_id),
            ServiceRequestAppointment.created_at <= as_of,
        )
    ).one()

    return DashboardSupportCareSummary(
        window_days=window_days,
        total_chats=total_chats,
        open_chats=open_chats,
        closed_chats=closed_chats,
        avg_first_response_minutes=avg_first_response,
        converted_request_count=converted_requests,
        conversion_rate_pct=conversion_rate_pct,
        total_calls=total_calls,
        missed_calls=missed_calls,
        csat_count=csat_count,
        avg_csat_score=avg_csat,
        confirmed_appointments_count=int(appt_row[0] or 0),
        pending_appointments_count=int(appt_row[1] or 0),
    )


def _paginate_select(session, stmt, offset: int, page_size: int) -> tuple[int, list]:
    total = int(session.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0)
    rows = session.execute(stmt.offset(offset).limit(page_size)).all() if offset < total else []
    return total, rows


def _weekly_requests(context, cutoff, building_id):
    return select(ServiceRequest).where(*_dashboard_scope(context, ServiceRequest, building_id),
        ServiceRequest.created_at >= week_start_at(cutoff), ServiceRequest.created_at <= cutoff)


def _category_counts(session, context, cutoff, building_id):
    return dict(session.execute(_weekly_requests(context, cutoff, building_id).with_only_columns(
        ServiceRequest.category_id, func.count()).group_by(ServiceRequest.category_id)).all())


def _weekly_high_incidents(context, cutoff, building_id):
    return select(SecurityIncident).where(*_dashboard_scope(context, SecurityIncident, building_id),
        SecurityIncident.severity.in_(("HIGH", "CRITICAL")), SecurityIncident.created_at <= cutoff,
        SecurityIncident.occurred_at >= week_start_at(cutoff), SecurityIncident.occurred_at <= cutoff)


def _weekly_debt_recovery(session, context, cutoff, building_id):
    entry = ArLedgerEntry
    start = week_start_at(cutoff)
    opening = func.sum(case((entry.effective_at < start, entry.debit_vnd - entry.credit_vnd), else_=0))
    in_week = entry.effective_at >= start
    issued = func.sum(case((and_(in_week, entry.entry_type == "INVOICE_ISSUED"), entry.debit_vnd),
        (and_(in_week, entry.entry_type == "REVERSAL", or_(entry.source_type == "INVOICE",
            FinanceCommand.kind == "INVOICE_VOID")), -entry.credit_vnd), else_=0))
    paid = func.sum(case((and_(in_week, entry.entry_type == "PAYMENT_RECEIVED"), entry.credit_vnd),
        (and_(in_week, entry.entry_type == "REVERSAL", FinanceCommand.kind == "PAYMENT_REVERSE"), -entry.debit_vnd), else_=0))
    rows = session.execute(select(BillingAccount, opening, issued, paid).join(
        entry, entry.billing_account_id == BillingAccount.id,
    ).outerjoin(FinanceCommand, and_(FinanceCommand.id == entry.source_id, entry.source_type == "FINANCE_COMMAND",
        FinanceCommand.building_id == entry.building_id, FinanceCommand.site_id == entry.site_id)).where(
        *_dashboard_scope(context, entry, building_id), entry.effective_at <= cutoff,
    ).group_by(BillingAccount.id).order_by(BillingAccount.account_number, BillingAccount.id))
    for account, starting_debt, weekly_issued, weekly_paid in rows:
        due = max(0, max(0, int(starting_debt)) + int(weekly_issued))
        if due:
            yield account, max(0, min(due, int(weekly_paid))), due


def _ratio_basis_points(numerator, denominator):
    return (2 * numerator * 10000 + denominator) // (2 * denominator) if denominator else "—"


@router.get("/staff/overview", response_model=StaffOverview)
def get_staff_overview(
    request: Request,
    role: OverviewRole,
    period: OverviewPeriod = "7",
    chart_only: bool = False,
    building_id: UUID | None = None,
    current_user: UserContext = Depends(get_current_user_context),
):
    current_user.assert_role(role)
    current_user.assert_active_site()
    ttl = request.app.state.settings.summary_cache_ttl_seconds
    cache = getattr(request.app.state, "summary_cache", None)
    cache_key = None
    if ttl > 0 and cache is not None:
        cache_key = (
            "staff_overview",
            *user_scope_cache_prefix(current_user),
            role,
            int(period),
            chart_only,
            str(building_id) if building_id else "",
        )
        cached = cache.get(cache_key)
        if cached is not None:
            return cached
    with request.app.state.database.get_session() as session:
        result = build_staff_overview(
            session,
            current_user,
            role,
            datetime.now(UTC),
            int(period),
            chart_only=chart_only,
            building_id=building_id,
        )
    if ttl > 0 and cache is not None and cache_key is not None:
        cache.set(cache_key, result, ttl)
    return result


@router.get("/staff/overview/queues/{key}", response_model=StaffQueue)
def get_staff_overview_queue(
    request: Request,
    key: str,
    role: OverviewRole,
    page: int = Query(default=1, ge=1, le=10000),
    page_size: int = Query(default=5, ge=1, le=20),
    building_id: UUID | None = None,
    current_user: UserContext = Depends(get_current_user_context),
):
    with request.app.state.database.get_session() as session:
        return build_staff_queue(
            session, current_user, role, key, page, page_size, datetime.now(UTC), building_id=building_id,
        )


@router.get("/ai/staff/recommended-queue", response_model=RecommendedQueue)
def get_recommended_queue(
    request: Request, response: Response, role: DispatchStaffRole, limit: int = Query(10, ge=1, le=20),
    current_user: UserContext = Depends(get_current_user_context),
):
    response.headers["Cache-Control"] = "private, no-store"
    current_user.assert_role(role)
    current_user.assert_active_site()
    now = datetime.now(UTC)
    if not request.app.state.settings.ai_dispatch_enabled:
        return RecommendedQueue(role=role, enabled=False, as_of=now, total=0, items=[])
    with request.app.state.database.get_session() as session:
        return build_recommended_queue(session, current_user, role, now, limit)


@router.get("/dashboard", response_model=DashboardView, response_model_exclude_none=True)
def get_dashboard(
    request: Request,
    as_of: datetime = Query(...),
    building_id: UUID | None = None,
    include_context: bool = False,
    current_user: UserContext = Depends(get_current_user_context),
):
    """Read-only R5 CAP-BI summary; all values share the same cutoff."""
    current_user.assert_role(*DASHBOARD_READ_ROLES)
    as_of = _as_of_utc(as_of)
    ttl = request.app.state.settings.summary_cache_ttl_seconds
    cache = getattr(request.app.state, "summary_cache", None)
    cache_key = None
    if ttl > 0 and cache is not None:
        cache_key = (
            "dashboard",
            *user_scope_cache_prefix(current_user),
            str(building_id) if building_id else "",
            include_context,
            as_of.isoformat(),
        )
        cached = cache.get(cache_key)
        if cached is not None:
            return cached
    with request.app.state.database.get_session() as session:
        if building_id is not None:
            building_scope(session, current_user, building_id, DASHBOARD_READ_ROLES)

        if not include_context:
            sla_overdue_count = len(_dashboard_requests(session, current_user, as_of, building_id))
            maintenance_due_count = _dashboard_maintenance_count(session, current_user, as_of, building_id)
            cleaning_rework_count = _dashboard_cleaning_count(session, current_user, as_of, building_id)
            open_incident_count, _ = _dashboard_incidents_counts(session, current_user, as_of, building_id)
            ar_debt_vnd, _ = _dashboard_debt_summary(session, current_user, as_of, building_id)
            result = DashboardView(
                as_of=as_of,
                sla_overdue_count=sla_overdue_count,
                maintenance_due_count=maintenance_due_count,
                cleaning_rework_count=cleaning_rework_count,
                open_incident_count=open_incident_count,
                ar_debt_vnd=ar_debt_vnd,
                building_id=building_id,
            )
            if ttl > 0 and cache is not None and cache_key is not None:
                cache.set(cache_key, result, ttl)
            return result

        previous_as_of = as_of - timedelta(days=7)
        sla_overdue_count, open_request_count, prev_sla_overdue = _dashboard_request_window_counts(
            session, current_user, as_of, previous_as_of, building_id,
        )
        maintenance_due_count, prev_maintenance = _dashboard_maintenance_pair_counts(
            session, current_user, as_of, previous_as_of, building_id,
        )
        cleaning_rework_count, prev_cleaning = _dashboard_cleaning_pair_counts(
            session, current_user, as_of, previous_as_of, building_id,
        )
        open_incident_count, high_incident_count, prev_incidents = _dashboard_incidents_pair_counts(
            session, current_user, as_of, previous_as_of, building_id,
        )
        ar_debt_vnd, debtor_account_count, prev_debt = _dashboard_debt_pair_summary(
            session, current_user, as_of, previous_as_of, building_id,
        )
        overdue_invoice_debt_vnd, overdue_invoice_count = _dashboard_overdue_invoices_summary(
            session, current_user, as_of, building_id,
        )
        trend = _dashboard_7d_trend(session, current_user, as_of, building_id)
        support_care = _dashboard_support_care_summary(session, current_user, as_of, building_id)
        site_id = current_user.assert_active_site()
        building_rows = session.scalars(select(Building).where(Building.site_id == site_id).order_by(Building.code, Building.id))
        buildings = [
            DashboardBuildingOption(id=row.id, code=row.code, name=row.name)
            for row in building_rows
            if current_user.matching_grants(DASHBOARD_READ_ROLES, row.id)
        ]

        result = DashboardView(
            as_of=as_of,
            building_id=building_id,
            sla_overdue_count=sla_overdue_count,
            maintenance_due_count=maintenance_due_count,
            cleaning_rework_count=cleaning_rework_count,
            open_incident_count=open_incident_count,
            ar_debt_vnd=ar_debt_vnd,
            previous_as_of=previous_as_of,
            previous=DashboardPreviousSnapshot(
                sla_overdue_count=prev_sla_overdue,
                maintenance_due_count=prev_maintenance,
                cleaning_rework_count=prev_cleaning,
                open_incident_count=prev_incidents,
                ar_debt_vnd=prev_debt,
            ),
            open_request_count=open_request_count,
            high_incident_count=high_incident_count,
            debtor_account_count=debtor_account_count,
            overdue_invoice_debt_vnd=overdue_invoice_debt_vnd,
            overdue_invoice_count=overdue_invoice_count,
            buildings=buildings,
            trend=trend,
            support_care=support_care,
        )
    if ttl > 0 and cache is not None and cache_key is not None:
        cache.set(cache_key, result, ttl)
    return result


@router.get("/dashboard/drill-down/{metric}", response_model=DashboardDrillDownResponse, response_model_exclude_none=True)
def get_dashboard_drill_down(
    request: Request,
    metric: DashboardMetric,
    as_of: datetime = Query(...),
    current_user: UserContext = Depends(get_current_user_context),
    building_id: UUID | None = None,
    category_id: UUID | None = None,
    page: int = Query(default=1, ge=1, le=10000),
    page_size: int = Query(default=100, ge=1, le=200),
):
    """Return source rows that reconcile exactly to one dashboard KPI."""
    current_user.assert_role(*DASHBOARD_READ_ROLES)
    as_of = _as_of_utc(as_of)
    numerator = denominator = None
    offset = (page - 1) * page_size
    with request.app.state.database.get_session() as session:
        if building_id is not None:
            building_scope(session, current_user, building_id, DASHBOARD_READ_ROLES)
        if metric == "sla_overdue":
            all_items = [DashboardDrillDownItem(
                metric=metric, resource_type="ServiceRequest", resource_id=record.id,
                building_id=record.building_id, reference=record.code, title=record.title,
                status=record.status,
                occurred_at=sla_deadline(record, as_of=as_of),
            ) for record in _dashboard_requests(session, current_user, as_of, building_id)]
            total = len(all_items)
            paged_items = all_items[offset:offset + page_size]
        elif metric == "sla_overdue_rate":
            records = _open_dashboard_requests(session, current_user, as_of, building_id)
            record_deadlines = [(record, sla_deadline(record, as_of=as_of)) for record in records]
            numerator = str(sum(dl <= as_of for _, dl in record_deadlines))
            denominator = str(len(record_deadlines))
            all_items = [DashboardDrillDownItem(
                metric=metric, resource_type="ServiceRequest", resource_id=record.id, building_id=record.building_id,
                reference=record.code, title=record.title,
                status="OVERDUE" if dl <= as_of else "WITHIN_LIMIT",
                occurred_at=dl,
            ) for record, dl in record_deadlines]
            total = len(all_items)
            paged_items = all_items[offset:offset + page_size]
        elif metric == "weekly_request_increase":
            if category_id is None:
                raise AppError("ERR-VALIDATION", "Chọn nhóm phản ánh để đối chiếu.", 422)
            stmt = _weekly_requests(current_user, as_of, building_id).where(
                ServiceRequest.category_id == category_id
            ).order_by(ServiceRequest.created_at, ServiceRequest.id)
            total, rows = _paginate_select(session, stmt, offset, page_size)
            paged_items = [DashboardDrillDownItem(
                metric=metric, resource_type="ServiceRequest", resource_id=record.id, building_id=record.building_id,
                reference=record.code, title=record.title, status=record.status, occurred_at=record.created_at,
            ) for (record,) in rows]
        elif metric == "maintenance_due":
            total, rows = _paginate_select(
                session, _dashboard_maintenance_query(current_user, as_of, building_id), offset, page_size,
            )
            paged_items = [DashboardDrillDownItem(
                metric=metric, resource_type="MaintenanceOccurrence", resource_id=occurrence.id,
                building_id=occurrence.building_id, reference=plan.code, title=plan.title,
                status=occurrence.status, occurred_at=occurrence.due_at,
            ) for occurrence, plan in rows]
        elif metric == "cleaning_rework":
            stmt = _cleaning_rework_query(current_user, as_of, building_id).order_by(
                CleaningTask.submitted_at, CleaningTask.id,
            )
            total, rows = _paginate_select(session, stmt, offset, page_size)
            paged_items = [DashboardDrillDownItem(
                metric=metric, resource_type="CleaningTask", resource_id=task.id,
                building_id=task.building_id, reference=str(task.id), title="Công việc vệ sinh cần làm lại",
                status=task.status, occurred_at=task.submitted_at,
            ) for (task,) in rows]
        elif metric == "weekly_cleaning_task_rework":
            query = _weekly_cleaning_task_rework(current_user, as_of, building_id).add_columns(CleaningArea.name).outerjoin(
                CleaningRouteStop, CleaningRouteStop.id == CleaningTask.route_stop_id,
            ).outerjoin(CleaningArea, and_(
                CleaningArea.id == CleaningRouteStop.cleaning_area_id, CleaningArea.tenant_id == CleaningTask.tenant_id,
                CleaningArea.site_id == CleaningTask.site_id, CleaningArea.building_id == CleaningTask.building_id,
            )).order_by(CleaningTask.submitted_at, CleaningTask.id)
            total, rows = _paginate_select(session, query, offset, page_size)
            paged_items = [DashboardDrillDownItem(
                metric=metric, resource_type="CleaningTask", resource_id=task.id, building_id=task.building_id,
                reference=str(task.id), title=area_name or "Công việc Vệ sinh theo ca", status=task.status,
                occurred_at=task.submitted_at,
            ) for task, area_name in rows]
        elif metric == "weekly_cleaning_request_rework":
            query = _weekly_cleaning_request_rework(current_user, as_of, building_id)
            stmt = query.order_by(query.selected_columns.occurred_at, ServiceRequest.id)
            total, rows = _paginate_select(session, stmt, offset, page_size)
            paged_items = [DashboardDrillDownItem(
                metric=metric, resource_type="ServiceRequest", resource_id=record.id, building_id=record.building_id,
                reference=record.code, title=record.title, status="REWORK", occurred_at=occurred_at,
            ) for record, occurred_at in rows]
        elif metric in {"open_incidents", "weekly_high_incidents"}:
            stmt = (
                _dashboard_incidents_query(current_user, as_of, building_id)
                if metric == "open_incidents"
                else _weekly_high_incidents(current_user, as_of, building_id).order_by(
                    SecurityIncident.occurred_at, SecurityIncident.id,
                )
            )
            total, rows = _paginate_select(session, stmt, offset, page_size)
            paged_items = [DashboardDrillDownItem(
                metric=metric, resource_type="SecurityIncident", resource_id=incident.id,
                building_id=incident.building_id, reference=incident.code, title=incident.title,
                status=incident.severity if metric == "weekly_high_incidents" else incident.status,
                occurred_at=incident.occurred_at,
            ) for (incident,) in rows]
        elif metric == "weekly_debt_recovery":
            account_rows = list(_weekly_debt_recovery(session, current_user, as_of, building_id))
            numerator, denominator = str(sum(row[1] for row in account_rows)), str(sum(row[2] for row in account_rows))
            all_items = [DashboardDrillDownItem(metric=metric, resource_type="BillingAccount", resource_id=account.id,
                building_id=account.building_id, reference=account.account_number,
                title="Tài khoản phí", status=account.status, occurred_at=as_of, amount_vnd=paid,
            ) for account, paid, _ in account_rows]
            total = len(all_items)
            paged_items = all_items[offset:offset + page_size]
        elif metric == "ar_overdue":
            total, rows = _paginate_select(
                session, _dashboard_overdue_invoices_query(current_user, as_of, building_id), offset, page_size,
            )
            paged_items = [DashboardDrillDownItem(
                metric=metric, resource_type="BillingInvoice", resource_id=invoice.id,
                building_id=invoice.building_id, reference=invoice.invoice_number,
                title=f"Hóa đơn quá hạn hạn {invoice.due_on}", status=invoice.status,
                occurred_at=datetime.combine(invoice.due_on, datetime.min.time(), tzinfo=VN_DASHBOARD_TZ).astimezone(UTC),
                amount_vnd=max(0, int(unpaid_vnd)),
            ) for invoice, unpaid_vnd in rows]
        else:
            total, rows = _paginate_select(
                session, _dashboard_debt_query(current_user, as_of, building_id), offset, page_size,
            )
            paged_items = [DashboardDrillDownItem(
                metric=metric, resource_type="BillingAccount", resource_id=account.id,
                building_id=account.building_id, reference=account.account_number,
                title=f"Tài khoản phí {account.account_number}", status=account.status,
                occurred_at=as_of, amount_vnd=int(balance_vnd),
            ) for account, balance_vnd in rows]
        return DashboardDrillDownResponse(
            as_of=as_of,
            metric=metric,
            items=paged_items,
            numerator=numerator,
            denominator=denominator,
            total=total,
            page=page,
            page_size=page_size,
            has_more=offset + len(paged_items) < total,
        )


@router.get("/ai/reports/executive-briefing", response_model=BriefOptions)
def get_briefing_options(request: Request, response: Response,
                         current_user: UserContext = Depends(get_current_user_context)):
    current_user.assert_role(*DASHBOARD_READ_ROLES)
    site_id = current_user.assert_active_site()
    enabled = request.app.state.settings.ai_executive_brief_enabled
    buildings = []
    if enabled:
        with request.app.state.database.get_session() as session:
            rows = session.scalars(select(Building).where(Building.site_id == site_id).order_by(Building.code, Building.id))
            buildings = [BriefBuilding(id=row.id, code=row.code, name=row.name) for row in rows
                         if current_user.matching_grants(DASHBOARD_READ_ROLES, row.id)]
    response.headers["Cache-Control"] = "private, no-store"
    return BriefOptions(enabled=enabled, current_week_start=current_week(datetime.now(UTC)), buildings=buildings)


def _brief_weekly_window_counts(session, context, cutoff, building_id):
    task_reworks = _weekly_cleaning_task_rework(context, cutoff, building_id)
    request_reworks = _weekly_cleaning_request_rework(context, cutoff, building_id)
    recovery = list(_weekly_debt_recovery(session, context, cutoff, building_id))
    return {
        "weekly_cleaning_task_rework": session.scalar(select(func.count()).select_from(task_reworks.subquery())),
        "weekly_cleaning_request_rework": session.scalar(select(func.count()).select_from(request_reworks.subquery())),
        "weekly_high_incidents": session.scalar(
            select(func.count()).select_from(_weekly_high_incidents(context, cutoff, building_id).subquery())
        ),
        "weekly_debt_recovery": _ratio_basis_points(sum(row[1] for row in recovery), sum(row[2] for row in recovery)),
    }


def _brief_pair_counts(session, context, cutoff, previous_cutoff, building_id):
    curr_overdue, curr_open, prev_overdue, prev_open = _dashboard_request_two_window_counts(
        session, context, cutoff, previous_cutoff, building_id,
    )
    curr_maint, prev_maint = _dashboard_maintenance_pair_counts(
        session, context, cutoff, previous_cutoff, building_id,
    )
    curr_inc, _, prev_inc = _dashboard_incidents_pair_counts(
        session, context, cutoff, previous_cutoff, building_id,
    )
    curr_debt, _, prev_debt = _dashboard_debt_pair_summary(
        session, context, cutoff, previous_cutoff, building_id,
    )
    curr_weekly = _brief_weekly_window_counts(session, context, cutoff, building_id)
    prev_weekly = _brief_weekly_window_counts(session, context, previous_cutoff, building_id)
    current = {
        "sla_overdue": curr_overdue,
        "sla_overdue_rate": _ratio_basis_points(curr_overdue, curr_open),
        "maintenance_due": curr_maint,
        "open_incidents": curr_inc,
        "ar_debt": curr_debt,
        **curr_weekly,
    }
    previous = {
        "sla_overdue": prev_overdue,
        "sla_overdue_rate": _ratio_basis_points(prev_overdue, prev_open),
        "maintenance_due": prev_maint,
        "open_incidents": prev_inc,
        "ar_debt": prev_debt,
        **prev_weekly,
    }
    return current, previous


def _brief_counts(session, context, cutoff, building_id):
    open_requests = _open_dashboard_requests(session, context, cutoff, building_id)
    overdue = sum(sla_deadline(record, as_of=cutoff) <= cutoff for record in open_requests)
    return {
        "sla_overdue": overdue,
        "sla_overdue_rate": _ratio_basis_points(overdue, len(open_requests)),
        "maintenance_due": _dashboard_maintenance_count(session, context, cutoff, building_id),
        "open_incidents": _dashboard_incidents_counts(session, context, cutoff, building_id)[0],
        "ar_debt": _dashboard_debt_summary(session, context, cutoff, building_id)[0],
        **_brief_weekly_window_counts(session, context, cutoff, building_id),
    }


@router.post("/ai/reports/executive-briefing", response_model=ExecutiveBrief, response_model_exclude_none=True)
async def generate_executive_brief(
    body: BriefInput, request: Request, response: Response,
    current_user: UserContext = Depends(get_current_user_context),
):
    current_user.assert_role(*DASHBOARD_READ_ROLES)
    database = request.app.state.database
    cutoff, previous_cutoff = briefing_cutoffs(body.week_start, datetime.now(UTC))

    def collect():
        with database.get_session() as session:
            session.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
            building = building_scope(session, current_user, body.building_id, DASHBOARD_READ_ROLES)
            if not request.app.state.settings.ai_executive_brief_enabled:
                raise AppError("ERR-BRIEF-DISABLED", "Tính năng bản tin điều hành chưa được bật.", 503)
            current, previous = _brief_pair_counts(session, current_user, cutoff, previous_cutoff, building.id)
            this_week = _category_counts(session, current_user, cutoff, building.id)
            last_week = _category_counts(session, current_user, previous_cutoff, building.id)
            winner = min((identifier for identifier, count in this_week.items() if count > last_week.get(identifier, 0)),
                         key=lambda identifier: (last_week.get(identifier, 0) - this_week[identifier], identifier), default=None)
            category = session.get(ServiceCategory, winner) if winner else None
            current["weekly_request_increase"] = this_week[winner] if winner else 0
            previous["weekly_request_increase"] = last_week.get(winner, 0) if winner else 0
            facts = [BriefFact(metric=key, current=str(current[key]), previous=str(previous[key]),
                               category_id=winner if key == "weekly_request_increase" else None,
                               category_name=category.name if category and key == "weekly_request_increase" else None)
                     for key in METRICS]
            return BriefBuilding(id=building.id, code=building.code, name=building.name), facts

    building, facts = await run_in_threadpool(collect)
    client = getattr(request.app.state, "local_assistant_client", None)
    if client is not None and any(needs_attention(fact) for fact in facts):
        def reserve():
            with database.get_session() as session:
                consume_request_budget(session, current_user.account_id)

        try:
            await run_in_threadpool(reserve)
        except AppError as failure:
            if failure.code != "ERR-ASSISTANT-THROTTLED":
                raise
            client = None
    priorities, mode = await select_priorities(client, facts, getattr(request.state, "correlation_id", None))
    response.headers["Cache-Control"] = "private, no-store"
    return ExecutiveBrief(
        building=building, week_start=body.week_start, week_end=body.week_start + timedelta(days=6),
        as_of=cutoff, previous_as_of=previous_cutoff, facts=facts, priorities=priorities, mode=mode,
    )


@router.get("/audit-events", response_model=AuditEventListResponse)
def list_audit_events(
    request: Request,
    correlation_id: UUID | None = None,
    resource_type: str | None = Query(default=None, min_length=1, max_length=80),
    resource_id: UUID | None = None,
    as_of: datetime | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: UserContext = Depends(get_current_user_context),
):
    current_user.assert_role(*AUDIT_READ_ROLES)
    if as_of is not None:
        as_of = _as_of_utc(as_of)
    with request.app.state.database.get_session() as session:
        full_grants = [g for g in current_user.role_grants if g.role in {"admin", "director"}]
        fin_grants = [g for g in current_user.role_grants if g.role == "accountant"]
        branches = []
        if full_grants:
            if any(g.building_id is None for g in full_grants):
                branches.append(text("true"))
            else:
                branches.append(AuditEvent.building_id.in_([g.building_id for g in full_grants if g.building_id is not None]))
        if fin_grants:
            fin_scope = (
                AuditEvent.resource_type.in_(FINANCIAL_AUDIT_RESOURCE_TYPES)
                if any(g.building_id is None for g in fin_grants)
                else and_(
                    AuditEvent.resource_type.in_(FINANCIAL_AUDIT_RESOURCE_TYPES),
                    or_(AuditEvent.building_id.is_(None), AuditEvent.building_id.in_([g.building_id for g in fin_grants if g.building_id is not None])),
                )
            )
            branches.append(fin_scope)
        if not branches:
            raise scope_not_found()
        statement = select(AuditEvent).where(
            *current_user.scope_conditions(AuditEvent),
            or_(*branches),
        )
        if correlation_id is not None:
            statement = statement.where(AuditEvent.correlation_id == correlation_id)
        if resource_type is not None:
            statement = statement.where(AuditEvent.resource_type == resource_type)
        if resource_id is not None:
            statement = statement.where(AuditEvent.resource_id == resource_id)
        if as_of is not None:
            statement = statement.where(AuditEvent.created_at <= as_of)
        records = session.scalars(statement.order_by(
            AuditEvent.created_at.desc(), AuditEvent.id.desc(),
        ).offset(offset).limit(limit)).all()
        return AuditEventListResponse(items=[_audit_view(record) for record in records])


@router.get("/notifications", response_model=NotificationListResponse)
def list_notifications(
    request: Request,
    include_read: bool = False,
    as_of: datetime | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=200),
    current_user: UserContext = Depends(get_current_user_context),
):
    if as_of is not None:
        as_of = _as_of_utc(as_of)
    with request.app.state.database.get_session() as session:
        statement = select(NotificationReadModel).where(
            NotificationReadModel.tenant_id == current_user.tenant_id,
            NotificationReadModel.site_id == current_user.assert_active_site(),
            NotificationReadModel.recipient_account_id == current_user.account_id,
        )
        if not include_read:
            statement = statement.where(NotificationReadModel.read_at.is_(None))
        if as_of is not None:
            statement = statement.where(NotificationReadModel.created_at <= as_of)
        records = session.scalars(statement.order_by(
            NotificationReadModel.created_at.desc(), NotificationReadModel.id.desc(),
        ).limit(limit)).all()
        from app.services.resident_portal import resident as is_pure_resident
        if is_pure_resident(current_user):
            from app.api.resident_notifications import FOLLOWUP_CODES, _visible_followup_request_ids
            visible_reqs = _visible_followup_request_ids(session, current_user, records)
            records = [
                r for r in records
                if r.template_code not in FOLLOWUP_CODES
                or (isinstance(r.template_snapshot, dict) and r.template_snapshot.get("request_id") in visible_reqs)
            ]
        utility = visible_utility_notices(session, current_user, records)
        active = (active_technical_notifications(session, current_user, records)
                  | active_repair_appointment_notifications(session, current_user, records)
                  | active_billing_review_notifications(session, current_user, records)
                  | active_finance_command_notifications(session, current_user, records))
        return NotificationListResponse(items=[
            NotificationView.model_validate(record).model_copy(update={
                "requires_work": record.id in active,
                "template_snapshot": {**record.template_snapshot, **utility.get(record.id, {})},
            })
            for record in records if record.template_code != UTILITY_ALERT_NOTICE or record.id in utility
        ], as_of=as_of)


@router.post("/notifications/{notification_id}/read", response_model=NotificationView)
def mark_notification_read(
    request: Request,
    notification_id: UUID,
    current_user: UserContext = Depends(get_current_user_context),
):
    with request.app.state.database.get_session() as session:
        record = session.scalar(select(NotificationReadModel).where(
            NotificationReadModel.id == notification_id,
            NotificationReadModel.tenant_id == current_user.tenant_id,
            NotificationReadModel.site_id == current_user.assert_active_site(),
            NotificationReadModel.recipient_account_id == current_user.account_id,
        ).with_for_update())
        if record is None:
            raise scope_not_found()
        utility = visible_utility_notices(session, current_user, [record])
        if record.template_code == UTILITY_ALERT_NOTICE and record.id not in utility:
            raise scope_not_found()
        if record.read_at is None:
            record.read_at = datetime.now(UTC)
            audit(
                session,
                current_user,
                request,
                event_type="NotificationRead",
                action="read",
                resource_type="Notification",
                resource_id=record.id,
                building_id=None,
                after={"domain_event_id": str(record.domain_event_id)},
            )
            session.commit()
        return NotificationView.model_validate(record).model_copy(update={
            "template_snapshot": {**record.template_snapshot, **utility.get(record.id, {})},
        })


@router.get("/outbox/events", response_model=OutboxEventListResponse)
def list_outbox_events(
    request: Request,
    delivery_status: DeliveryStatus | None = None,
    as_of: datetime | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: UserContext = Depends(get_current_user_context),
):
    _assert_site_wide_outbox_operator(current_user)
    if as_of is not None:
        as_of = _as_of_utc(as_of)
    with request.app.state.database.get_session() as session:
        statement = select(DomainEvent).where(
            DomainEvent.tenant_id == current_user.tenant_id,
            DomainEvent.site_id == current_user.assert_active_site(),
        )
        if delivery_status is not None:
            statement = statement.where(DomainEvent.delivery_status == delivery_status)
        if as_of is not None:
            statement = statement.where(DomainEvent.created_at <= as_of)
        records = session.scalars(statement.order_by(
            DomainEvent.created_at.desc(), DomainEvent.id.desc(),
        ).offset(offset).limit(limit)).all()
        return OutboxEventListResponse(items=[OutboxEventView.model_validate(record) for record in records], as_of=as_of)


@router.post("/outbox/events/{event_id}/retry", response_model=OutboxEventView)
def retry_outbox_event(
    request: Request,
    event_id: UUID,
    current_user: UserContext = Depends(get_current_user_context),
):
    _assert_site_wide_outbox_operator(current_user)
    with request.app.state.database.get_session() as session:
        event = session.scalar(select(DomainEvent).where(
            DomainEvent.id == event_id,
            DomainEvent.tenant_id == current_user.tenant_id,
            DomainEvent.site_id == current_user.assert_active_site(),
        ).with_for_update())
        if event is None:
            raise scope_not_found()
        if event.delivery_status in {"RETRY_SCHEDULED", "DEAD_LETTER"}:
            before = {"delivery_status": event.delivery_status, "attempt_count": event.attempt_count}
            event.delivery_status = "PENDING"
            event.attempt_count = 0
            event.next_attempt_at = datetime.now(UTC)
            event.last_error = None
            event.delivery_lock_id = None
            event.locked_until = None
            notification = session.scalar(select(NotificationReadModel).where(
                NotificationReadModel.domain_event_id == event.id,
            ).with_for_update())
            if notification is not None:
                notification.delivery_status = "PENDING"
                notification.last_error = None
            audit(
                session,
                current_user,
                request,
                event_type="OutboxDeliveryRetryRequested",
                action="retry",
                resource_type="DomainEvent",
                resource_id=event.id,
                building_id=None,
                before=before,
                after={"delivery_status": event.delivery_status, "attempt_count": event.attempt_count},
            )
            session.commit()
        return OutboxEventView.model_validate(event)
