from app.services.sad_completion import sla_deadline
from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import and_, case, func, or_, select, text
from starlette.concurrency import run_in_threadpool

from app.api.assistant import consume_request_budget
from app.core.exceptions import AppError
from app.core.policy import UserContext, get_current_user_context, scope_not_found
from app.models.platform import AuditEvent, DomainEvent, NotificationReadModel
from app.models.billing import ArLedgerEntry, BillingAccount
from app.models.financial_control import FinanceCommand
from app.models.building import Building
from app.models.maintenance import MaintenanceOccurrence, MaintenancePlan
from app.models.operations import CleaningArea, CleaningRouteStop, CleaningTask, SecurityIncident
from app.models.service import ServiceCategory, ServiceRequest, WorkOrder
from app.schemas.r5 import (
    AuditEventListResponse,
    AuditEventView,
    DashboardDrillDownItem,
    DashboardDrillDownResponse,
    DashboardMetric,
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
from app.services.billing_review_inbox import active_billing_review_notifications
from app.services.finance_command_inbox import active_finance_command_notifications
from app.services.utility_bill_alerts import UTILITY_ALERT_NOTICE, visible_utility_notices
from app.services.staff_overview import (
    OverviewPeriod, OverviewRole, StaffOverview, StaffQueue, build_staff_overview, build_staff_queue,
)
from app.services.staff_dispatch_queue import DispatchStaffRole, RecommendedQueue, build_recommended_queue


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


def _inactive_requests_at(session, context: UserContext, as_of: datetime, request_ids: list[UUID]) -> set[UUID]:
    if not request_ids:
        return set()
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
    archived = {(event.request_id, event.correlation_id) for event in events
                if event.event_type == SERVICE_REQUEST_REOPENED}
    inactive = set()
    closed_at = {}
    for event in events:
        identifier = event.request_id
        before = event.before_data or {}
        after = event.after_data or {}
        if event.event_type == SERVICE_REQUEST_REOPENED:
            start = datetime.fromisoformat(before["inactive_since"])
            end = datetime.fromisoformat(after["reopened_at"])
            if start <= as_of < end:
                inactive.add(identifier)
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
            if was_closed and start is not None and start <= as_of < event.created_at:
                inactive.add(identifier)
    return inactive


def _open_dashboard_requests(session, context: UserContext, as_of: datetime, building_id=None) -> list[ServiceRequest]:
    records = session.scalars(select(ServiceRequest).where(
        *_dashboard_scope(context, ServiceRequest, building_id),
        ServiceRequest.sla_started_at <= as_of,
        or_(ServiceRequest.resolved_at.is_(None), ServiceRequest.resolved_at > as_of),
        or_(ServiceRequest.closed_at.is_(None), ServiceRequest.closed_at > as_of),
    )).all()
    inactive = _inactive_requests_at(session, context, as_of, [record.id for record in records])
    return [record for record in records if record.id not in inactive]


def _dashboard_requests(session, context: UserContext, as_of: datetime, building_id=None) -> list[ServiceRequest]:
    return [record for record in _open_dashboard_requests(session, context, as_of, building_id)
            if sla_deadline(record, as_of=as_of) <= as_of]


def _dashboard_maintenance(session, context: UserContext, as_of: datetime, building_id=None):
    return session.execute(select(MaintenanceOccurrence, MaintenancePlan).join(
        MaintenancePlan, MaintenancePlan.id == MaintenanceOccurrence.plan_id,
    ).where(
        *_dashboard_scope(context, MaintenanceOccurrence, building_id),
        MaintenancePlan.created_at <= as_of,
        MaintenanceOccurrence.created_at <= as_of,
        MaintenanceOccurrence.due_at <= as_of,
        or_(MaintenanceOccurrence.completed_at.is_(None), MaintenanceOccurrence.completed_at > as_of),
    ).order_by(MaintenanceOccurrence.due_at, MaintenanceOccurrence.id)).all()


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


def _dashboard_incidents(session, context: UserContext, as_of: datetime, building_id=None) -> list[SecurityIncident]:
    return session.scalars(select(SecurityIncident).where(
        *_dashboard_scope(context, SecurityIncident, building_id),
        SecurityIncident.created_at <= as_of,
        or_(SecurityIncident.resolved_at.is_(None), SecurityIncident.resolved_at > as_of),
        or_(SecurityIncident.closed_at.is_(None), SecurityIncident.closed_at > as_of),
    ).order_by(SecurityIncident.occurred_at, SecurityIncident.id)).all()


def _dashboard_debt(session, context: UserContext, as_of: datetime, building_id=None):
    balance = func.sum(ArLedgerEntry.debit_vnd - ArLedgerEntry.credit_vnd).label("balance_vnd")
    return session.execute(select(BillingAccount, balance).join(
        ArLedgerEntry, ArLedgerEntry.billing_account_id == BillingAccount.id,
    ).where(
        *_dashboard_scope(context, ArLedgerEntry, building_id),
        ArLedgerEntry.effective_at <= as_of,
    ).group_by(BillingAccount.id).having(balance > 0).order_by(
        BillingAccount.account_number, BillingAccount.id,
    )).all()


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
    current_user: UserContext = Depends(get_current_user_context),
):
    with request.app.state.database.get_session() as session:
        return build_staff_overview(session, current_user, role, datetime.now(UTC), int(period))


@router.get("/staff/overview/queues/{key}", response_model=StaffQueue)
def get_staff_overview_queue(
    request: Request,
    key: str,
    role: OverviewRole,
    page: int = Query(default=1, ge=1, le=10000),
    page_size: int = Query(default=5, ge=1, le=20),
    current_user: UserContext = Depends(get_current_user_context),
):
    with request.app.state.database.get_session() as session:
        return build_staff_queue(session, current_user, role, key, page, page_size, datetime.now(UTC))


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


@router.get("/dashboard", response_model=DashboardView)
def get_dashboard(
    request: Request,
    as_of: datetime = Query(...),
    current_user: UserContext = Depends(get_current_user_context),
):
    """Read-only R5 CAP-BI summary; all values share the same cutoff."""
    current_user.assert_role(*DASHBOARD_READ_ROLES)
    as_of = _as_of_utc(as_of)
    with request.app.state.database.get_session() as session:
        requests = _dashboard_requests(session, current_user, as_of)
        maintenance = _dashboard_maintenance(session, current_user, as_of)
        cleaning = _dashboard_cleaning(session, current_user, as_of)
        incidents = _dashboard_incidents(session, current_user, as_of)
        debt = _dashboard_debt(session, current_user, as_of)
        return DashboardView(
            as_of=as_of,
            sla_overdue_count=len(requests),
            maintenance_due_count=len(maintenance),
            cleaning_rework_count=len(cleaning),
            open_incident_count=len(incidents),
            ar_debt_vnd=sum(int(row.balance_vnd) for row in debt),
        )


@router.get("/dashboard/drill-down/{metric}", response_model=DashboardDrillDownResponse)
def get_dashboard_drill_down(
    request: Request,
    metric: DashboardMetric,
    as_of: datetime = Query(...),
    current_user: UserContext = Depends(get_current_user_context),
    building_id: UUID | None = None,
    category_id: UUID | None = None,
):
    """Return source rows that reconcile exactly to one dashboard KPI."""
    current_user.assert_role(*DASHBOARD_READ_ROLES)
    as_of = _as_of_utc(as_of)
    numerator = denominator = None
    with request.app.state.database.get_session() as session:
        if building_id is not None:
            building_scope(session, current_user, building_id, DASHBOARD_READ_ROLES)
        if metric == "sla_overdue":
            items = [DashboardDrillDownItem(
                metric=metric, resource_type="ServiceRequest", resource_id=record.id,
                building_id=record.building_id, reference=record.code, title=record.title,
                status=record.status,
                occurred_at=sla_deadline(record, as_of=as_of),
            ) for record in _dashboard_requests(session, current_user, as_of, building_id)]
        elif metric in {"sla_overdue_rate", "weekly_request_increase"}:
            if metric == "sla_overdue_rate":
                records = _open_dashboard_requests(session, current_user, as_of, building_id)
                numerator = str(sum(sla_deadline(record, as_of=as_of) <= as_of for record in records))
                denominator = str(len(records))
            else:
                if category_id is None:
                    raise AppError("ERR-VALIDATION", "Chọn nhóm phản ánh để đối chiếu.", 422)
                records = session.scalars(_weekly_requests(current_user, as_of, building_id).where(
                    ServiceRequest.category_id == category_id).order_by(ServiceRequest.created_at, ServiceRequest.id))
            items = [DashboardDrillDownItem(
                metric=metric, resource_type="ServiceRequest", resource_id=record.id, building_id=record.building_id,
                reference=record.code, title=record.title, status=record.status if metric == "weekly_request_increase"
                else ("OVERDUE" if sla_deadline(record, as_of=as_of) <= as_of else "WITHIN_LIMIT"),
                occurred_at=record.created_at if metric == "weekly_request_increase" else sla_deadline(record, as_of=as_of),
            ) for record in records]
        elif metric == "maintenance_due":
            items = [DashboardDrillDownItem(
                metric=metric, resource_type="MaintenanceOccurrence", resource_id=occurrence.id,
                building_id=occurrence.building_id, reference=plan.code, title=plan.title,
                status=occurrence.status, occurred_at=occurrence.due_at,
            ) for occurrence, plan in _dashboard_maintenance(session, current_user, as_of, building_id)]
        elif metric == "cleaning_rework":
            items = [DashboardDrillDownItem(
                metric=metric, resource_type="CleaningTask", resource_id=task.id,
                building_id=task.building_id, reference=str(task.id), title="Cleaning rework required",
                status=task.status, occurred_at=task.submitted_at,
            ) for task in _dashboard_cleaning(session, current_user, as_of, building_id)]
        elif metric == "weekly_cleaning_task_rework":
            query = _weekly_cleaning_task_rework(current_user, as_of, building_id).add_columns(CleaningArea.name).outerjoin(
                CleaningRouteStop, CleaningRouteStop.id == CleaningTask.route_stop_id,
            ).outerjoin(CleaningArea, and_(
                CleaningArea.id == CleaningRouteStop.cleaning_area_id, CleaningArea.tenant_id == CleaningTask.tenant_id,
                CleaningArea.site_id == CleaningTask.site_id, CleaningArea.building_id == CleaningTask.building_id,
            ))
            items = [DashboardDrillDownItem(
                metric=metric, resource_type="CleaningTask", resource_id=task.id, building_id=task.building_id,
                reference=str(task.id), title=area_name or "Công việc Vệ sinh theo ca", status=task.status,
                occurred_at=task.submitted_at,
            ) for task, area_name in session.execute(query.order_by(CleaningTask.submitted_at, CleaningTask.id))]
        elif metric == "weekly_cleaning_request_rework":
            query = _weekly_cleaning_request_rework(current_user, as_of, building_id)
            items = [DashboardDrillDownItem(
                metric=metric, resource_type="ServiceRequest", resource_id=record.id, building_id=record.building_id,
                reference=record.code, title=record.title, status="REWORK", occurred_at=occurred_at,
            ) for record, occurred_at in session.execute(query.order_by(query.selected_columns.occurred_at, ServiceRequest.id))]
        elif metric in {"open_incidents", "weekly_high_incidents"}:
            incidents = (_dashboard_incidents(session, current_user, as_of, building_id) if metric == "open_incidents"
                else session.scalars(_weekly_high_incidents(current_user, as_of, building_id)
                                     .order_by(SecurityIncident.occurred_at, SecurityIncident.id)))
            items = [DashboardDrillDownItem(
                metric=metric, resource_type="SecurityIncident", resource_id=incident.id,
                building_id=incident.building_id, reference=incident.code, title=incident.title,
                status=incident.severity if metric == "weekly_high_incidents" else incident.status,
                occurred_at=incident.occurred_at,
            ) for incident in incidents]
        elif metric == "weekly_debt_recovery":
            account_rows = list(_weekly_debt_recovery(session, current_user, as_of, building_id))
            numerator, denominator = str(sum(row[1] for row in account_rows)), str(sum(row[2] for row in account_rows))
            items = [DashboardDrillDownItem(metric=metric, resource_type="BillingAccount", resource_id=account.id,
                building_id=account.building_id, reference=account.account_number,
                title="Tài khoản phí", status=account.status, occurred_at=as_of, amount_vnd=paid,
            ) for account, paid, _ in account_rows]
        else:
            items = [DashboardDrillDownItem(
                metric=metric, resource_type="BillingAccount", resource_id=account.id,
                building_id=account.building_id, reference=account.account_number,
                title=f"AR debt {account.account_number}", status=account.status,
                occurred_at=as_of, amount_vnd=int(balance_vnd),
            ) for account, balance_vnd in _dashboard_debt(session, current_user, as_of, building_id)]
        return DashboardDrillDownResponse(as_of=as_of, metric=metric, items=items, numerator=numerator, denominator=denominator)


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


def _brief_counts(session, context, cutoff, building_id):
    task_reworks = _weekly_cleaning_task_rework(context, cutoff, building_id)
    request_reworks = _weekly_cleaning_request_rework(context, cutoff, building_id)
    open_requests = _open_dashboard_requests(session, context, cutoff, building_id)
    overdue = sum(sla_deadline(record, as_of=cutoff) <= cutoff for record in open_requests)
    recovery = list(_weekly_debt_recovery(session, context, cutoff, building_id))
    return {
        "sla_overdue": overdue,
        "sla_overdue_rate": _ratio_basis_points(overdue, len(open_requests)),
        "maintenance_due": len(_dashboard_maintenance(session, context, cutoff, building_id)),
        "open_incidents": len(_dashboard_incidents(session, context, cutoff, building_id)),
        "ar_debt": sum(int(row.balance_vnd) for row in _dashboard_debt(session, context, cutoff, building_id)),
        "weekly_cleaning_task_rework": session.scalar(select(func.count()).select_from(task_reworks.subquery())),
        "weekly_cleaning_request_rework": session.scalar(select(func.count()).select_from(request_reworks.subquery())),
        "weekly_high_incidents": session.scalar(select(func.count()).select_from(_weekly_high_incidents(context, cutoff, building_id).subquery())),
        "weekly_debt_recovery": _ratio_basis_points(sum(row[1] for row in recovery), sum(row[2] for row in recovery)),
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
            current = _brief_counts(session, current_user, cutoff, building.id)
            previous = _brief_counts(session, current_user, previous_cutoff, building.id)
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
        )).all()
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
