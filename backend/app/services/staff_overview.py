from datetime import UTC, date, datetime, time, timedelta, timezone
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field
from sqlalchemy import String, case, cast, false, func, select, true, tuple_

from app.core.policy import UserContext, scope_not_found
from app.models.account import Account
from app.models.billing import AccountingPeriod, ArLedgerEntry, Payment, UnmatchedPayment
from app.models.building import Building
from app.models.financial_control import BillingReview, FinanceCommand, FinanceEvent
from app.models.operational_control import ControlEvent, OperationsRecord
from app.models.operations import CleaningArea, CleaningRouteStop, CleaningShift, CleaningTask, PatrolPoint, PatrolWindow, SecurityShift
from app.models.platform import AuditEvent
from app.models.resident_registration import ResidentRegistration
from app.models.service import ServiceRequest, WorkOrder
from app.models.unit import Unit
from app.schemas.r2 import RequestAttentionSignal
from app.services.request_attention import attention_candidates, request_attention_rows
from app.services.resident_request_followup import latest_recheck_value, open_request_complaints, recheck_needs_staff, recheck_redispatch_needed
from app.services.request_routing import NON_TECHNICAL_DEPARTMENTS, extract_routing
from app.services.sad_completion import sla_deadline
from app.services.sad_work import work_order_assignment_pending
from app.services.work_order_inbox import ACTIVE_TECHNICAL_ORDERS, own_technical_offer_ids


OverviewRole = Literal[
    "admin", "director", "accountant", "cskh", "technical_lead",
    "technician", "cleaning", "security",
]
VIETNAM_TIME = timezone(timedelta(hours=7))
OverviewPeriod = Literal["7", "14", "30"]
REQUEST_URGENCY = {"URGENT": 0, "HIGH": 1, "MEDIUM": 2}


class ProductivityDay(BaseModel):
    date: date
    counts: dict[str, int]


class TeamWorkload(BaseModel):
    id: UUID
    name: str
    active_orders: int
    assigned: int = 0
    in_progress: int = 0
    on_hold: int = 0
    waiting_acceptance: int = 0


class OrderPreview(BaseModel):
    id: UUID
    code: str
    title: str


class StaffOverview(BaseModel):
    role: OverviewRole
    queues: dict[str, int]
    productivity: list[ProductivityDay]
    previous_productivity: dict[str, int]
    team: list[TeamWorkload]
    orders: dict[str, list[OrderPreview]]
    as_of: datetime


class QueueItem(BaseModel):
    id: UUID
    target_id: UUID
    title: str | None = None
    reference: str | None = None
    building: str | None = None
    building_id: UUID | None = None
    status: str
    since: datetime
    starts_at: datetime | None = None
    due_at: datetime | None = None
    priority: str | None = None
    amount_vnd: int | None = None
    assignee: str | None = None
    kind: str | None = None
    attention_signals: list[RequestAttentionSignal] = Field(default_factory=list)


class StaffQueue(BaseModel):
    key: str
    items: list[QueueItem]
    total: int
    page: int
    page_size: int


def building_scope(context, model, role):
    grants = [grant.building_id for grant in context.role_grants if grant.role == role]
    if None in grants and role in ("admin", "director", "accountant", "technician", "cleaning"):
        return true()
    buildings = [building for building in grants if building is not None]
    return model.building_id.in_(buildings) if buildings else false()


def queue_definitions(context, role, now):
    def scoped(model, *conditions, assignee=False):
        visibility = (model.assigned_to_id == context.account_id if assignee
                      else building_scope(context, model, role))
        if assignee or model is SecurityShift:
            conditions = (*conditions, building_scope(context, model, role))
        return model, (*context.scope_conditions(model), visibility, *conditions)

    def records(kind):
        return scoped(OperationsRecord, OperationsRecord.kind == kind,
                      OperationsRecord.status == "SUBMITTED", OperationsRecord.account_id != context.account_id)

    def orders(*conditions):
        return scoped(WorkOrder, WorkOrder.cleaning_task_id.is_(None), *conditions,
                      assignee=role == "technician")

    resident_review = scoped(ResidentRegistration, ResidentRegistration.status == "SUBMITTED")
    if role == "admin":
        return {"staff_review": records("STAFF"), "rules_review": records("RULE"),
                "resident_review": resident_review}
    if role == "director":
        return {
            "billing_review": scoped(BillingReview, BillingReview.status == "SUBMITTED",
                                     BillingReview.account_id != context.account_id),
            "finance_review": scoped(FinanceCommand, FinanceCommand.status == "SUBMITTED",
                                     FinanceCommand.account_id != context.account_id),
            "fee_publication": records("FEE_PUBLICATION"),
        }
    if role == "accountant":
        return {
            "payment_match": scoped(UnmatchedPayment, UnmatchedPayment.status == "OPEN"),
            "billing_followup": scoped(BillingReview, BillingReview.status.in_(("WAITING_INFO", "APPROVED")),
                                       BillingReview.account_id == context.account_id),
            "finance_followup": scoped(FinanceCommand,
                                       FinanceCommand.status.in_(("WAITING_INFO", "APPROVED", "RECONCILIATION")),
                                       FinanceCommand.account_id == context.account_id),
        }
    if role == "cskh":
        return {"request_attention": scoped(ServiceRequest, attention_candidates(now)),
                "request_recheck": scoped(ServiceRequest, recheck_needs_staff()),
                "request_complaint": scoped(ServiceRequest, open_request_complaints(ServiceRequest).exists()),
                "new_requests": scoped(ServiceRequest, ServiceRequest.status == "NEW"),
                "resident_review": resident_review,
                "request_followup": scoped(ServiceRequest, ServiceRequest.status == "WAITING_INFO")}
    if role == "technical_lead":
        pending = work_order_assignment_pending(now)
        return {
            "unassigned_orders": orders(WorkOrder.status == "DRAFT", ~pending),
            "assignments_pending": orders(WorkOrder.status.in_(("DRAFT", "ASSIGNED")), pending),
            "pending_acceptance": orders(WorkOrder.status == "WAITING_ACCEPTANCE"),
            "team_orders": orders(WorkOrder.status.in_(ACTIVE_TECHNICAL_ORDERS)),
        }
    if role == "technician":
        return {"my_pending_offers": (OperationsRecord, (OperationsRecord.id.in_(own_technical_offer_ids(context, now)),)),
                "assigned_orders": orders(WorkOrder.status == "ASSIGNED"),
                "active_orders": orders(WorkOrder.status.in_(("IN_PROGRESS", "ON_HOLD"))),
                "submitted_orders": orders(WorkOrder.status == "WAITING_ACCEPTANCE")}
    if role == "cleaning":
        return {
            "cleaning_active": scoped(CleaningTask, CleaningTask.status == "IN_PROGRESS", assignee=True),
            "cleaning_assigned": scoped(CleaningTask, CleaningTask.status == "ASSIGNED", assignee=True),
            "cleaning_submitted": scoped(CleaningTask, CleaningTask.status == "SUBMITTED", assignee=True),
        }
    own_active_shift = select(SecurityShift.id).where(
        SecurityShift.id == PatrolWindow.security_shift_id, *context.scope_conditions(SecurityShift),
        SecurityShift.building_id == PatrolWindow.building_id, building_scope(context, SecurityShift, role),
        SecurityShift.assigned_to_id == context.account_id, SecurityShift.status == "IN_PROGRESS",
    ).exists()
    return {
        "patrol_waiting": (PatrolWindow, (*context.scope_conditions(PatrolWindow), own_active_shift,
                                         PatrolWindow.status == "SCHEDULED")),
        "security_active": scoped(SecurityShift, SecurityShift.status == "IN_PROGRESS", assignee=True),
        "security_planned": scoped(SecurityShift, SecurityShift.status == "PLANNED",
                                   SecurityShift.scheduled_end_at > now, assignee=True),
    }


def queue_count(session, model, scope):
    return session.scalar(select(func.count()).select_from(model).where(*scope))


def queues_and_team(session, context, role, now):
    definitions = queue_definitions(context, role, now)
    queues = {
        key: sum(1 for _ in request_attention_rows(session, scope, now))
        if key == "request_attention" else queue_count(session, model, scope)
        for key, (model, scope) in definitions.items()
    }
    team, orders = [], {}
    if role == "director":
        ledger = ArLedgerEntry
        balance = func.sum(ledger.debit_vnd - ledger.credit_vnd).label("balance")
        debt = select(balance).where(
            *context.scope_conditions(ledger), building_scope(context, ledger, role),
            ledger.effective_at <= now,
        ).group_by(ledger.billing_account_id).having(balance > 0).subquery()
        queues["outstanding_debt"], queues["debtor_accounts"] = session.execute(
            select(func.coalesce(func.sum(debt.c.balance), 0), func.count()).select_from(debt)
        ).one()
        queues["outstanding_debt"] = int(queues["outstanding_debt"])
    if role == "technical_lead":
        active = func.count(WorkOrder.id).filter(WorkOrder.status.in_(ACTIVE_TECHNICAL_ORDERS))
        status_totals = [func.count(WorkOrder.id).filter(WorkOrder.status == status)
                         for status in (*ACTIVE_TECHNICAL_ORDERS, "WAITING_ACCEPTANCE")]
        team = [TeamWorkload(id=identifier, name=name, active_orders=total, assigned=assigned,
                             in_progress=progress, on_hold=paused, waiting_acceptance=waiting)
                for identifier, name, total, assigned, progress, paused, waiting in session.execute(
            select(Account.id, Account.full_name, active, *status_totals).select_from(WorkOrder)
            .join(Account, Account.id == WorkOrder.assigned_to_id).where(
                *context.scope_conditions(WorkOrder), building_scope(context, WorkOrder, role),
                WorkOrder.cleaning_task_id.is_(None),
                WorkOrder.status.in_((*ACTIVE_TECHNICAL_ORDERS, "WAITING_ACCEPTANCE")), Account.tenant_id == context.tenant_id,
            ).group_by(Account.id, Account.full_name).order_by(active.desc(), Account.full_name, Account.id)
        )]
    for key, (model, scope) in definitions.items():
        if model is WorkOrder and queues[key]:
            orders[key] = [OrderPreview(id=row.id, code=row.code, title=row.title) for row in session.execute(
                select(WorkOrder.id, WorkOrder.code, WorkOrder.title).where(*scope)
                .order_by(WorkOrder.created_at, WorkOrder.id).limit(6)
            )]
        elif model is WorkOrder:
            orders[key] = []
    return queues, team, orders


def build_attention_queue(session, scope, page, page_size, now):
    rows = sorted(
        request_attention_rows(session, scope, now),
        key=lambda row: (REQUEST_URGENCY.get(row[0].priority, 3), min(signal.since for signal in row[2]), row[0].id),
    )
    offset = (page - 1) * page_size
    items = [
        QueueItem(
            id=request.id, target_id=request.id, title=request.title, reference=request.code,
            building=building, building_id=request.building_id, status=request.status, priority=request.priority,
            since=min(signal.since for signal in signals), attention_signals=signals,
        )
        for request, building, signals in rows[offset:offset + page_size]
    ]
    return StaffQueue(key="request_attention", items=items, total=len(rows), page=page, page_size=page_size)


def build_staff_queue(session, context, role, key, page, page_size, now):
    context.assert_role(role)
    context.assert_active_site()
    definition = queue_definitions(context, role, now).get(key)
    if definition is None:
        raise scope_not_found()
    model, scope = definition
    if key == "request_attention":
        return build_attention_queue(session, scope, page, page_size, now)
    query = select(model, Building.name.label("building")).outerjoin(
        Building, (Building.id == model.building_id) & (Building.site_id == model.site_id),
    ).where(*scope)
    order = model.created_at
    if model is ServiceRequest:
        urgency = case(REQUEST_URGENCY, value=model.priority, else_=3)
        query = query.order_by(urgency)
        if key == "request_recheck":
            order = func.coalesce(latest_recheck_value(AuditEvent.created_at), model.updated_at)
            query = query.add_columns(order.label("recheck_since"), recheck_redispatch_needed().label("redispatch"))
    elif model is WorkOrder:
        query = query.add_columns(Account.full_name.label("assignee")).outerjoin(
            Account, (Account.id == model.assigned_to_id) & (Account.tenant_id == model.tenant_id))
    elif model is ResidentRegistration:
        query = query.add_columns(Unit.unit_number.label("unit")).join(
            Unit, (Unit.id == model.unit_id) & (Unit.building_id == model.building_id))
    elif model in (BillingReview, FinanceCommand):
        query = query.add_columns(AccountingPeriod.period_key.label("period")).outerjoin(
            AccountingPeriod, (AccountingPeriod.id == model.period_id)
            & (AccountingPeriod.site_id == model.site_id) & (AccountingPeriod.tenant_id == model.tenant_id))
    elif model is UnmatchedPayment:
        query = query.add_columns(Payment.receipt_number.label("receipt")).join(
            Payment, (Payment.id == model.payment_id) & (Payment.building_id == model.building_id))
    elif model is CleaningTask:
        order = CleaningShift.scheduled_end_at
        query = query.add_columns(CleaningArea.name.label("area"), CleaningArea.code.label("area_code"),
                                  CleaningShift.scheduled_start_at.label("shift_start"), order.label("shift_end")
                                  ).join(CleaningShift, CleaningShift.id == model.shift_id
                                         ).join(CleaningRouteStop, CleaningRouteStop.id == model.route_stop_id
                                                ).join(CleaningArea, CleaningArea.id == CleaningRouteStop.cleaning_area_id)
    elif model is SecurityShift:
        order = model.scheduled_start_at
    elif model is PatrolWindow:
        order = model.window_end_at
        query = query.add_columns(PatrolPoint.name.label("point"), PatrolPoint.code.label("point_code")).join(
            PatrolPoint, (PatrolPoint.id == model.patrol_point_id) & (PatrolPoint.building_id == model.building_id))
    elif key == "my_pending_offers":
        query = query.add_columns(WorkOrder.id.label("order_id"), WorkOrder.title.label("order_title"),
                                  WorkOrder.code.label("order_code")).join(
            WorkOrder, (cast(WorkOrder.id, String) == model.data["target_id"].as_string())
            & (WorkOrder.building_id == model.building_id) & (WorkOrder.site_id == model.site_id),
        )

    total = queue_count(session, model, scope)
    query = query.order_by(order, model.id).offset((page - 1) * page_size).limit(page_size)
    rows = session.execute(query).all()
    attention = {}
    if model is ServiceRequest and rows:
        page_scope = (
            *context.scope_conditions(ServiceRequest), building_scope(context, ServiceRequest, role),
            ServiceRequest.id.in_([row[0].id for row in rows]),
        )
        attention = {record.id: signals for record, _, signals in request_attention_rows(session, page_scope, now)}
    items = []
    for row in rows:
        record = row[0]
        item = QueueItem(id=record.id, target_id=record.id, building=row.building, building_id=record.building_id,
                         status=record.status, since=record.created_at)
        if key == "my_pending_offers":
            item.title, item.reference, item.target_id = row.order_title, row.order_code, row.order_id
        elif model in (WorkOrder, ServiceRequest, OperationsRecord):
            item.title = record.title
        if model in (WorkOrder, ServiceRequest):
            item.reference = record.code
        if model is WorkOrder and role == "technical_lead":
            item.assignee = row.assignee
        elif model is ServiceRequest:
            if key == "request_recheck":
                department = extract_routing(record)["routing_department"]
                item.status = ("RECHECK_REDISPATCH" if row.redispatch else "RECHECK_PENDING" if record.status != "IN_PROGRESS"
                               else "RECHECK_WITH_DEPARTMENT" if department in NON_TECHNICAL_DEPARTMENTS else "RECHECK_TO_DISPATCH")
                item.since = record.updated_at if row.redispatch else row.recheck_since
            elif key == "request_complaint":
                item.status = "COMPLAINT_OPEN"
            item.priority = record.priority
            item.due_at = sla_deadline(record, as_of=now)
            item.attention_signals = attention.get(record.id, [])
        elif model is ResidentRegistration:
            item.reference = row.unit
        elif model in (BillingReview, FinanceCommand):
            item.reference = row.period
            if model is FinanceCommand:
                item.kind, item.amount_vnd = record.kind, record.amount_vnd
            else:
                item.kind = "PERIODIC_BILLING" if record.billing_run_id else "SERVICE_BILLING"
        elif model is UnmatchedPayment:
            item.reference, item.amount_vnd = row.receipt, record.amount_vnd
        elif model is CleaningTask:
            item.title, item.reference = row.area, row.area_code
            item.starts_at, item.due_at = row.shift_start, row.shift_end
        elif model is SecurityShift:
            item.starts_at, item.due_at = record.scheduled_start_at, record.scheduled_end_at
        elif model is PatrolWindow:
            item.target_id = record.security_shift_id
            item.title, item.reference = row.point, row.point_code
            item.starts_at, item.due_at = record.window_start_at, record.window_end_at
        items.append(item)
    return StaffQueue(key=key, items=items, total=total, page=page, page_size=page_size)

AUDIT_OUTCOMES = {
    "admin": {"department_authority": (("StaffProvisioningAuthority", "designate"),),
              "resident_decisions": (("ResidentRegistration", "approve"), ("ResidentRegistration", "reject"))},
    "accountant": {"payments_processed": (("PaymentMatched", "match"), ("PaymentAllocated", "allocate"))},
    "cskh": {"requests_triaged": (("ServiceRequestTriaged", "triage"),),
             "resident_decisions": (("ResidentRegistration", "approve"), ("ResidentRegistration", "reject"))},
    "technical_lead": {"orders_assigned": (("WorkOrderAssigned", "assign"),),
                       "orders_accepted": (("WorkOrderCompleted", "accept"),)},
    "technician": {"orders_submitted": (("WorkOrderSubmitted", "submit"),)},
    "cleaning": {"cleaning_results": (("CleaningTaskSubmitted", "submit"),)},
    "security": {"patrols_completed": (("PatrolWindowCompleted", "complete"),)},
}


def outcome_queries(context, role, start, now):
    audit = AuditEvent
    for category, events in AUDIT_OUTCOMES.get(role, {}).items():
        # Matching and allocation refer to different resources. Keep them as
        # distinct milestones, rather than treating either as a payment count.
        yield category, select(audit.resource_type.label("kind"), audit.resource_id.label("record_id"),
                               audit.created_at.label("occurred_at")).where(
            *context.scope_conditions(audit), audit.actor_account_id == context.account_id,
            audit.created_at >= start, audit.created_at <= now,
            tuple_(audit.event_type, audit.action).in_(events),
        )

    if role in ("director", "accountant"):
        event = FinanceEvent
        actions = ("APPROVE", "REJECT") if role == "director" else ("ISSUE", "EXECUTE", "CONFIRM_EXECUTION")
        for category, model in (("billing_outcomes", BillingReview), ("finance_outcomes", FinanceCommand)):
            yield category, select(event.resource_type.label("kind"), event.resource_id.label("record_id"),
                                   event.created_at.label("occurred_at")).join(
                model, event.resource_id == model.id,
            ).where(*context.scope_conditions(model), event.resource_type == model.__name__,
                    event.actor_id == context.account_id, event.action.in_(actions),
                    event.created_at >= start, event.created_at <= now)

    control_categories = {
        "admin": (("staff_decisions", "STAFF"), ("rule_decisions", "RULE")),
        "director": (("fee_decisions", "FEE_PUBLICATION"),),
    }
    for category, kind in control_categories.get(role, ()):
        event = ControlEvent
        yield category, select(event.parent_type.label("kind"), event.parent_id.label("record_id"),
                               event.created_at.label("occurred_at")).join(
            OperationsRecord, event.parent_id == OperationsRecord.id,
        ).where(*context.scope_conditions(event), *context.scope_conditions(OperationsRecord),
                event.account_id == context.account_id, event.parent_type == OperationsRecord.__tablename__,
                OperationsRecord.kind == kind, event.action.in_(("APPROVE", "REJECT")),
                event.created_at >= start, event.created_at <= now)


def personal_productivity(session, context, role, now, period_days=7):
    today = now.astimezone(VIETNAM_TIME).date()
    first_day = today - timedelta(days=period_days - 1)
    start = datetime.combine(first_day, time.min, VIETNAM_TIME).astimezone(UTC)
    days = {first_day + timedelta(days=index): {} for index in range(period_days)}

    # Aggregate in the database and count each record once per outcome type
    # using the day of the latest matching action within the displayed period.
    for category, query in outcome_queries(context, role, start, now):
        for counts in days.values():
            counts[category] = 0
        outcomes = query.subquery()
        latest = select(func.max(outcomes.c.occurred_at).label("last_at")).group_by(
            outcomes.c.kind, outcomes.c.record_id,
        ).subquery()
        day = func.date(func.timezone("Asia/Ho_Chi_Minh", latest.c.last_at))
        for date_key, count in session.execute(select(day, func.count()).group_by(day)):
            days[date_key][category] = count

    return [ProductivityDay(date=day, counts=counts) for day, counts in days.items()]


def build_staff_overview(session, context: UserContext, role: OverviewRole,
                         now: datetime, period_days: int = 7) -> StaffOverview:
    context.assert_role(role)
    context.assert_active_site()
    queues, team, orders = queues_and_team(session, context, role, now)
    days = personal_productivity(session, context, role, now, period_days)
    previous_days = personal_productivity(session, context, role, now - timedelta(days=period_days), period_days)
    previous = {key: sum(day.counts[key] for day in previous_days) for key in previous_days[0].counts}
    return StaffOverview(role=role, queues=queues, productivity=days, previous_productivity=previous,
                         team=team, orders=orders, as_of=now)
