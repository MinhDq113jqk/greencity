from datetime import UTC, date, datetime, time, timedelta, timezone
import heapq
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field
from sqlalchemy import String, and_, case, cast, false, func, literal, or_, select, true, tuple_, union_all
from sqlalchemy.orm import aliased

from app.core.policy import UserContext, scope_not_found
from app.models.account import Account, AccountRole
from app.models.account_parking import AccessReview, ParkingDiscrepancy
from app.models.billing import AccountingPeriod, ArLedgerEntry, Payment, UnmatchedPayment
from app.models.building import Building
from app.models.commercial_business import (
    CommercialAmenityProposal,
    CommercialBusiness,
    CommercialBusinessLicense,
    CommercialCategoryPolicy,
    CommercialComplianceTask,
    CommercialFitoutRequest,
    CommercialStaffCard,
)
from app.models.financial_control import BillingReview, FinanceCommand, FinanceEvent
from app.models.maintenance import MaintenanceOccurrence, MaintenancePlan
from app.models.operational_control import ControlEvent, OperationsRecord
from app.models.operations import (
    CleaningArea,
    CleaningRouteStop,
    CleaningShift,
    CleaningTask,
    PatrolPoint,
    PatrolWindow,
    SecurityIncident,
    SecurityShift,
)
from app.models.parcel import Parcel
from app.models.platform import AuditEvent
from app.models.resident_portal import (
    AccountRecovery,
    FacilityBooking,
    PortalContent,
    PortalDeposit,
    PortalDossier,
    PortalPaymentIntent,
    PortalResource,
    ServiceEnrollment,
    VehicleRegistration,
)
from app.models.resident_registration import ResidentRegistration
from app.models.service import ServiceRequest, WorkOrder
from app.models.unit import Unit
from app.schemas.r2 import RequestAttentionSignal
from app.services.request_attention import attention_candidates, request_attention_rows
from app.services.resident_request_followup import (
    has_open_request_complaint,
    latest_recheck_value,
    open_request_complaints,
    recheck_needs_staff,
    recheck_redispatch_needed,
)
from app.services.request_routing import NON_TECHNICAL_DEPARTMENTS, extract_routing
from app.services.sad_completion import sla_deadline
from app.services.sad_work import work_order_assignment_pending
from app.services.work_order_inbox import ACTIVE_TECHNICAL_ORDERS, own_technical_offer_ids


OverviewRole = Literal[
    "admin", "director", "commercial_manager", "accountant", "cskh", "technical_lead",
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


class PriorityWorkItem(BaseModel):
    id: UUID
    target_id: UUID
    queue_key: str
    title: str | None = None
    reference: str | None = None
    building: str | None = None
    building_id: UUID | None = None
    status: str
    reason: str
    urgency: Literal["critical", "high", "normal"] = "normal"
    since: datetime
    due_at: datetime | None = None
    priority: str | None = None
    kind: str | None = None
    amount_vnd: int | None = None


class OverviewBuildingOption(BaseModel):
    id: UUID
    code: str
    name: str


class StaffOverview(BaseModel):
    role: OverviewRole
    queues: dict[str, int]
    productivity: list[ProductivityDay]
    previous_productivity: dict[str, int]
    team: list[TeamWorkload]
    orders: dict[str, list[OrderPreview]]
    priority_items: list[PriorityWorkItem] = Field(default_factory=list)
    buildings: list[OverviewBuildingOption] = Field(default_factory=list)
    building_id: UUID | None = None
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


def _allowed_role_buildings(context, role):
    grants = [grant.building_id for grant in context.role_grants if grant.role == role]
    site_wide = None in grants and role in (
        "admin", "director", "commercial_manager", "accountant", "technician", "cleaning",
    )
    explicit = [building for building in grants if building is not None]
    return site_wide, explicit


def _overview_buildings(session, context, role) -> list[OverviewBuildingOption]:
    site_id = context.assert_active_site()
    site_wide, explicit = _allowed_role_buildings(context, role)
    if not site_wide and not explicit:
        return []
    stmt = select(Building).where(Building.site_id == site_id)
    if not site_wide:
        stmt = stmt.where(Building.id.in_(explicit))
    rows = session.scalars(stmt.order_by(Building.code, Building.id)).all()
    return [OverviewBuildingOption(id=row.id, code=row.code, name=row.name) for row in rows]


def _validate_overview_building(session, context, role, building_id: UUID | None) -> None:
    if building_id is None:
        return
    allowed_ids = {row.id for row in _overview_buildings(session, context, role)}
    if building_id not in allowed_ids:
        raise scope_not_found()


def building_scope(context, model, role, building_id: UUID | None = None):
    site_wide, buildings = _allowed_role_buildings(context, role)
    if building_id is not None:
        if site_wide or building_id in buildings:
            return model.building_id == building_id
        return false()
    if site_wide:
        return true()
    return model.building_id.in_(buildings) if buildings else false()


def queue_definitions(context, role, now, building_id: UUID | None = None):
    def scoped(model, *conditions, assignee=False):
        visibility = (model.assigned_to_id == context.account_id if assignee
                      else building_scope(context, model, role, building_id))
        if assignee or model is SecurityShift:
            conditions = (*conditions, building_scope(context, model, role, building_id))
        return model, (*context.scope_conditions(model), visibility, *conditions)

    def records(kind):
        return scoped(OperationsRecord, OperationsRecord.kind == kind,
                      OperationsRecord.status == "SUBMITTED", OperationsRecord.account_id != context.account_id)

    def orders(*conditions):
        return scoped(WorkOrder, WorkOrder.cleaning_task_id.is_(None), *conditions,
                      assignee=role == "technician")

    resident_review = scoped(ResidentRegistration, ResidentRegistration.status == "SUBMITTED")
    active_site = context.assert_active_site()
    has_site_grant = any(grant.role == role and grant.building_id is None for grant in context.role_grants)
    is_tenant_admin_expr = select(AccountRole.id).where(
        AccountRole.account_id == context.account_id,
        AccountRole.role == "admin",
        AccountRole.effective_at(),
        AccountRole.site_id.is_(None),
        AccountRole.building_id.is_(None),
    ).correlate().exists()
    target_account = aliased(Account)
    target_active = select(target_account.id).where(
        target_account.id == AccountRecovery.account_id,
        target_account.tenant_id == context.tenant_id,
        target_account.is_active.is_(True),
    ).correlate(AccountRecovery).exists()
    target_has_role = select(AccountRole.id).where(
        AccountRole.account_id == AccountRecovery.account_id,
        AccountRole.effective_at(),
    ).correlate(AccountRecovery).exists()
    target_is_privileged_or_external = select(AccountRole.id).where(
        AccountRole.account_id == AccountRecovery.account_id,
        AccountRole.effective_at(),
        or_(
            AccountRole.role.in_(("admin", "director", "accountant")),
            AccountRole.site_id.is_(None),
            AccountRole.site_id != active_site,
        ),
    ).correlate(AccountRecovery).exists()
    recovery_authority_expr = (
        or_(
            and_(is_tenant_admin_expr, or_(AccountRecovery.site_id == active_site, AccountRecovery.site_id.is_(None))),
            and_(true() if has_site_grant else false(), AccountRecovery.site_id == active_site, ~target_is_privileged_or_external),
        )
        if role == "admin"
        else and_(true() if has_site_grant else false(), AccountRecovery.site_id == active_site, ~target_is_privileged_or_external)
    )
    recovery_queue = (
        AccountRecovery,
        (
            AccountRecovery.tenant_id == context.tenant_id,
            AccountRecovery.status == "PENDING",
            AccountRecovery.account_id != context.account_id,
            target_active,
            target_has_role,
            recovery_authority_expr,
        ),
    )
    content_review = scoped(
        PortalContent,
        PortalContent.status == "SUBMITTED",
        PortalContent.account_id != context.account_id,
    )
    if role == "admin":
        return {
            "staff_review": records("STAFF"),
            "rules_review": records("RULE"),
            "resident_review": resident_review,
            "account_recovery": recovery_queue,
            "access_reviews": scoped(
                AccessReview,
                AccessReview.status == "OPEN",
                AccessReview.account_id != context.account_id,
                AccessReview.target_account_id != context.account_id,
                is_tenant_admin_expr,
            ),
            "content_review": content_review,
        }
    if role == "director":
        return {
            "billing_review": scoped(BillingReview, BillingReview.status == "SUBMITTED",
                                     BillingReview.account_id != context.account_id),
            "finance_review": scoped(FinanceCommand, FinanceCommand.status == "SUBMITTED",
                                     FinanceCommand.account_id != context.account_id),
            "fee_publication": records("FEE_PUBLICATION"),
            "commercial_compliance": scoped(CommercialComplianceTask, CommercialComplianceTask.status == "OPEN"),
            "commercial_approval": scoped(
                CommercialBusiness,
                or_(
                    CommercialBusiness.status == "TECH_APPROVED",
                    and_(
                        CommercialBusiness.status == "UNDER_REVIEW",
                        CommercialBusiness.technical_review_required.is_(False),
                        CommercialBusiness.commercial_reviewed_by_id.is_not(None),
                    ),
                ),
                CommercialBusiness.account_id != context.account_id,
                or_(CommercialBusiness.submitted_by_id.is_(None), CommercialBusiness.submitted_by_id != context.account_id),
                or_(CommercialBusiness.commercial_reviewed_by_id.is_(None), CommercialBusiness.commercial_reviewed_by_id != context.account_id),
                or_(CommercialBusiness.technical_reviewed_by_id.is_(None), CommercialBusiness.technical_reviewed_by_id != context.account_id),
            ),
            "commercial_fitout_approval": scoped(
                CommercialFitoutRequest,
                CommercialFitoutRequest.status.in_(("COMMERCIAL_REVIEWED", "TECH_APPROVED")),
                CommercialFitoutRequest.commercial_reviewed_by_id.is_not(None),
                CommercialFitoutRequest.technical_approved_by_id.is_not(None),
                or_(
                    CommercialFitoutRequest.deposit_required_vnd == 0,
                    and_(
                        CommercialFitoutRequest.deposit_confirmed_by_id.is_not(None),
                        CommercialFitoutRequest.deposit_paid_vnd >= CommercialFitoutRequest.deposit_required_vnd,
                    ),
                ),
                CommercialFitoutRequest.account_id != context.account_id,
                CommercialFitoutRequest.commercial_reviewed_by_id != context.account_id,
                CommercialFitoutRequest.technical_approved_by_id != context.account_id,
                or_(
                    CommercialFitoutRequest.deposit_confirmed_by_id.is_(None),
                    CommercialFitoutRequest.deposit_confirmed_by_id != context.account_id,
                ),
            ),
            "commercial_policy_draft": scoped(
                CommercialCategoryPolicy,
                CommercialCategoryPolicy.status == "DRAFT",
                CommercialCategoryPolicy.account_id != context.account_id,
            ),
            "portal_dossiers": scoped(
                PortalDossier,
                PortalDossier.status == "SUBMITTED",
                PortalDossier.account_id != context.account_id,
            ),
            "content_review": content_review,
            "account_recovery": recovery_queue,
            "security_incidents_open": scoped(SecurityIncident, SecurityIncident.status.in_(("NEW", "TRIAGED", "IN_PROGRESS"))),
        }
    if role == "commercial_manager":
        return {
            "commercial_submitted": scoped(CommercialBusiness, CommercialBusiness.status.in_(("SUBMITTED", "WAITING_INFO"))),
            "license_pending": scoped(CommercialBusinessLicense, CommercialBusinessLicense.verification_status == "PENDING"),
            "fitout_pending": scoped(CommercialFitoutRequest, CommercialFitoutRequest.status == "SUBMITTED"),
            "staff_cards_pending": scoped(CommercialStaffCard, CommercialStaffCard.status == "PENDING"),
            "commercial_compliance": scoped(CommercialComplianceTask, CommercialComplianceTask.status == "OPEN"),
            "amenity_proposals_open": scoped(CommercialAmenityProposal, CommercialAmenityProposal.status == "OPEN"),
        }
    if role == "accountant":
        return {
            "payment_match": scoped(UnmatchedPayment, UnmatchedPayment.status == "OPEN"),
            "billing_followup": scoped(BillingReview, BillingReview.status.in_(("WAITING_INFO", "APPROVED")),
                                       BillingReview.account_id == context.account_id),
            "finance_followup": scoped(FinanceCommand,
                                       FinanceCommand.status.in_(("WAITING_INFO", "APPROVED", "RECONCILIATION")),
                                       FinanceCommand.account_id == context.account_id),
            "commercial_fitout_deposit": scoped(
                CommercialFitoutRequest,
                or_(
                    and_(
                        CommercialFitoutRequest.status.in_(("SUBMITTED", "COMMERCIAL_REVIEWED", "TECH_APPROVED")),
                        CommercialFitoutRequest.deposit_required_vnd > 0,
                        CommercialFitoutRequest.deposit_confirmed_by_id.is_(None),
                    ),
                    and_(
                        CommercialFitoutRequest.deposit_settled_by_id.is_(None),
                        or_(
                            CommercialFitoutRequest.status == "COMPLETED",
                            and_(
                                CommercialFitoutRequest.status.in_(("CANCELLED", "REJECTED")),
                                CommercialFitoutRequest.deposit_paid_vnd > 0,
                            ),
                        ),
                    ),
                ),
            ),
            "portal_deposits": scoped(PortalDeposit, PortalDeposit.status.in_(("AWAITING_FUNDS", "RELEASED"))),
            "payment_reconciliation": scoped(PortalPaymentIntent, PortalPaymentIntent.status == "RECONCILIATION"),
        }
    if role == "cskh":
        return {
            "request_attention": scoped(
                ServiceRequest,
                attention_candidates(now, tenant_id=context.tenant_id, site_id=active_site),
            ),
            "request_recheck": scoped(
                ServiceRequest,
                recheck_needs_staff(tenant_id=context.tenant_id, site_id=active_site),
            ),
            "request_complaint": scoped(
                ServiceRequest,
                has_open_request_complaint(ServiceRequest, tenant_id=context.tenant_id, site_id=active_site),
            ),
            "new_requests": scoped(ServiceRequest, ServiceRequest.status == "NEW"),
            "resident_review": resident_review,
            "request_followup": scoped(ServiceRequest, ServiceRequest.status == "WAITING_INFO"),
            "portal_dossiers": scoped(
                PortalDossier,
                PortalDossier.status.in_(("SUBMITTED", "WAITING_INFO")),
                PortalDossier.kind != "LIABILITY_CHANGE",
            ),
            "vehicle_registrations": scoped(VehicleRegistration, VehicleRegistration.status.in_(("PENDING", "WAITING"))),
            "facility_bookings": scoped(
                FacilityBooking,
                FacilityBooking.status.in_(("WAITING", "AWAITING_DEPOSIT", "CONFIRMED")),
                FacilityBooking.ends_at >= now,
            ),
            "service_enrollments": scoped(ServiceEnrollment, ServiceEnrollment.status == "PENDING"),
            "parcels_pending": scoped(Parcel, Parcel.status.in_(("RECEIVED", "READY_FOR_PICKUP"))),
            "parking_discrepancies": scoped(ParkingDiscrepancy, ParkingDiscrepancy.status == "OPEN"),
        }
    if role == "technical_lead":
        pending = work_order_assignment_pending(now)
        return {
            "unassigned_orders": orders(WorkOrder.status == "DRAFT", ~pending),
            "assignments_pending": orders(WorkOrder.status.in_(("DRAFT", "ASSIGNED")), pending),
            "pending_acceptance": orders(WorkOrder.status == "WAITING_ACCEPTANCE"),
            "team_orders": orders(WorkOrder.status.in_(ACTIVE_TECHNICAL_ORDERS)),
            "commercial_tech_review": scoped(
                CommercialBusiness,
                CommercialBusiness.technical_review_required.is_(True),
                CommercialBusiness.technical_review_status == "PENDING",
                CommercialBusiness.status.in_(("SUBMITTED", "UNDER_REVIEW")),
            ),
            "commercial_fitout_tech": scoped(
                CommercialFitoutRequest,
                or_(
                    and_(
                        CommercialFitoutRequest.status.in_(("SUBMITTED", "COMMERCIAL_REVIEWED")),
                        CommercialFitoutRequest.technical_approved_by_id.is_(None),
                    ),
                    CommercialFitoutRequest.status.in_(("APPROVED", "IN_PROGRESS")),
                ),
            ),
            "maintenance_due": scoped(
                MaintenanceOccurrence,
                MaintenanceOccurrence.status == "DUE",
                MaintenanceOccurrence.due_at <= now,
            ),
        }
    if role == "technician":
        offer_conds = (
            (OperationsRecord.id.in_(own_technical_offer_ids(context, now)), OperationsRecord.building_id == building_id)
            if building_id is not None
            else (OperationsRecord.id.in_(own_technical_offer_ids(context, now)),)
        )
        return {"my_pending_offers": (OperationsRecord, offer_conds),
                "assigned_orders": orders(WorkOrder.status == "ASSIGNED"),
                "active_orders": orders(WorkOrder.status.in_(("IN_PROGRESS", "ON_HOLD"))),
                "submitted_orders": orders(WorkOrder.status == "WAITING_ACCEPTANCE")}
    if role == "cleaning":
        return {
            "cleaning_rework": scoped(CleaningTask, CleaningTask.status == "REWORK_REQUIRED", assignee=True),
            "cleaning_active": scoped(CleaningTask, CleaningTask.status == "IN_PROGRESS", assignee=True),
            "cleaning_assigned": scoped(CleaningTask, CleaningTask.status == "ASSIGNED", assignee=True),
            "cleaning_submitted": scoped(CleaningTask, CleaningTask.status == "SUBMITTED", assignee=True),
        }
    own_active_shift = select(SecurityShift.id).where(
        SecurityShift.id == PatrolWindow.security_shift_id, *context.scope_conditions(SecurityShift),
        SecurityShift.building_id == PatrolWindow.building_id, building_scope(context, SecurityShift, role, building_id),
        SecurityShift.assigned_to_id == context.account_id, SecurityShift.status == "IN_PROGRESS",
    ).exists()
    return {
        "patrol_waiting": (PatrolWindow, (*context.scope_conditions(PatrolWindow), own_active_shift,
                                         PatrolWindow.status == "SCHEDULED")),
        "security_active": scoped(SecurityShift, SecurityShift.status == "IN_PROGRESS", assignee=True),
        "security_planned": scoped(SecurityShift, SecurityShift.status == "PLANNED",
                                   SecurityShift.scheduled_end_at > now, assignee=True),
        "security_incidents_open": scoped(SecurityIncident, SecurityIncident.status.in_(("NEW", "TRIAGED", "IN_PROGRESS"))),
        "parcels_pending": scoped(Parcel, Parcel.status.in_(("RECEIVED", "READY_FOR_PICKUP"))),
        "commercial_fitout_active": scoped(CommercialFitoutRequest, CommercialFitoutRequest.status.in_(("APPROVED", "IN_PROGRESS"))),
    }


def queue_count(session, model, scope):
    return session.scalar(select(func.count()).select_from(model).where(*scope))


def queues_and_team(
    session,
    context,
    role,
    now,
    building_id: UUID | None = None,
    *,
    return_attention_rows: bool = False,
):
    active_site = context.assert_active_site()
    definitions = queue_definitions(context, role, now, building_id)
    queues: dict[str, int] = {key: 0 for key in definitions}
    attention_rows = None

    by_model: dict[object, list[tuple[str, tuple]]] = {}
    scalar_keys: list[str] = []
    scalar_exprs = []
    # Semi-join predicates (`IN (SELECT ...)`) degrade into per-row SubPlans inside `COUNT(*) FILTER (...)`,
    # whereas standalone scalar subqueries let PostgreSQL plan O(1) Hash Semi-Joins in a single round-trip.
    semi_join_queue_keys = frozenset({"request_recheck", "request_complaint"})

    for key, (model, scope) in definitions.items():
        if key == "request_attention":
            attention_rows = list(
                request_attention_rows(
                    session, scope, now, tenant_id=context.tenant_id, site_id=active_site
                )
            )
            queues[key] = len(attention_rows)
        elif key in semi_join_queue_keys:
            scalar_keys.append(key)
            scalar_exprs.append(
                select(func.count()).select_from(model).where(*scope).scalar_subquery().label(key)
            )
        else:
            by_model.setdefault(model, []).append((key, scope))

    for model, entries in by_model.items():
        if len(entries) == 1:
            k, sc = entries[0]
            scalar_keys.append(k)
            scalar_exprs.append(
                select(func.count()).select_from(model).where(*sc).scalar_subquery().label(k)
            )
        else:
            base_conds = [model.tenant_id == context.tenant_id] if hasattr(model, "tenant_id") else []
            if model is not AccountRecovery and hasattr(model, "site_id"):
                base_conds.append(model.site_id == active_site)
            counts_row = session.execute(
                select(*(func.count().filter(and_(*sc)) for _, sc in entries))
                .select_from(model)
                .where(*base_conds)
            ).one()
            for (k, _), cnt in zip(entries, counts_row):
                queues[k] = int(cnt or 0)

    if scalar_exprs:
        scalar_row = session.execute(select(*scalar_exprs)).one()
        for k, cnt in zip(scalar_keys, scalar_row):
            queues[k] = int(cnt or 0)

    team, orders = [], {}
    if role == "director":
        ledger = ArLedgerEntry
        balance = func.sum(ledger.debit_vnd - ledger.credit_vnd).label("balance")
        debt = select(balance).where(
            *context.scope_conditions(ledger), building_scope(context, ledger, role, building_id),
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
                *context.scope_conditions(WorkOrder), building_scope(context, WorkOrder, role, building_id),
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
    if return_attention_rows:
        return queues, team, orders, attention_rows
    return queues, team, orders


def build_attention_queue(session, scope, page, page_size, now, *, precomputed_rows=None):
    source_rows = precomputed_rows if precomputed_rows is not None else list(request_attention_rows(session, scope, now))
    total = len(source_rows)
    offset = (page - 1) * page_size
    sort_key = lambda row: (
        REQUEST_URGENCY.get(row[0].priority, 3),
        min(signal.since for signal in row[2]),
        row[0].id,
    )
    if offset >= total:
        page_rows = []
    elif offset + page_size <= 10 and total > 32:
        page_rows = heapq.nsmallest(offset + page_size, source_rows, key=sort_key)[offset : offset + page_size]
    else:
        page_rows = sorted(source_rows, key=sort_key)[offset : offset + page_size]
    items = [
        QueueItem(
            id=request.id, target_id=request.id, title=request.title, reference=request.code,
            building=building, building_id=request.building_id, status=request.status, priority=request.priority,
            since=min(signal.since for signal in signals), attention_signals=signals,
        )
        for request, building, signals in page_rows
    ]
    return StaffQueue(key="request_attention", items=items, total=total, page=page, page_size=page_size)


def build_staff_queue(
    session,
    context,
    role,
    key,
    page,
    page_size,
    now,
    *,
    building_id: UUID | None = None,
    _known_total: int | None = None,
    _skip_building_validation: bool = False,
    _precomputed_attention=None,
):
    context.assert_role(role)
    context.assert_active_site()
    if not _skip_building_validation:
        _validate_overview_building(session, context, role, building_id)
    definition = queue_definitions(context, role, now, building_id).get(key)
    if definition is None:
        raise scope_not_found()
    model, scope = definition
    if key == "request_attention":
        return build_attention_queue(
            session, scope, page, page_size, now, precomputed_rows=_precomputed_attention
        )
    if model is AccountRecovery:
        query = (
            select(model, Account.username.label("username"), Account.full_name.label("account_name"))
            .join(Account, Account.id == model.account_id)
            .where(*scope)
        )
    else:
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
    elif model in (PortalDossier, VehicleRegistration, Parcel, PortalDeposit, PortalPaymentIntent):
        query = query.add_columns(Unit.unit_number.label("unit")).outerjoin(
            Unit, (Unit.id == model.unit_id) & (Unit.building_id == model.building_id))
        if model is Parcel:
            order = model.received_at
    elif model in (FacilityBooking, ServiceEnrollment):
        query = (
            query.add_columns(Unit.unit_number.label("unit"), PortalResource.name.label("resource_name"))
            .outerjoin(Unit, (Unit.id == model.unit_id) & (Unit.building_id == model.building_id))
            .join(PortalResource, PortalResource.id == model.resource_id)
        )
        if model is FacilityBooking:
            order = model.starts_at
    elif model is ParkingDiscrepancy:
        query = query.add_columns(PortalResource.name.label("resource_name")).join(
            PortalResource, PortalResource.id == model.resource_id)
    elif model is MaintenanceOccurrence:
        order = model.due_at
        query = query.add_columns(MaintenancePlan.code.label("plan_code"), MaintenancePlan.title.label("plan_title")).join(
            MaintenancePlan, MaintenancePlan.id == model.plan_id)
    elif model is SecurityIncident:
        order = model.occurred_at
    elif model in (CommercialBusinessLicense, CommercialComplianceTask, CommercialStaffCard):
        query = query.add_columns(
            CommercialBusiness.code.label("business_code"),
            CommercialBusiness.brand_name.label("business_name"),
        ).join(CommercialBusiness, CommercialBusiness.id == model.business_id)
        if model is CommercialComplianceTask:
            order = model.due_at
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

    total = _known_total if _known_total is not None else int(queue_count(session, model, scope) or 0)
    query = query.order_by(order, model.id).offset((page - 1) * page_size).limit(page_size)
    rows = session.execute(query).all() if (page - 1) * page_size < total else []
    attention = {}
    if model is ServiceRequest and rows:
        if _precomputed_attention is not None:
            by_id = {rec.id: sigs for rec, _, sigs in _precomputed_attention}
            attention = {row[0].id: by_id[row[0].id] for row in rows if row[0].id in by_id}
        else:
            page_scope = (
                *context.scope_conditions(ServiceRequest), building_scope(context, ServiceRequest, role, building_id),
                ServiceRequest.id.in_([row[0].id for row in rows]),
            )
            attention = {record.id: signals for record, _, signals in request_attention_rows(session, page_scope, now)}
    items = []
    for row in rows:
        record = row[0]
        raw_status = getattr(record, "status", None) or getattr(record, "verification_status", "PENDING")
        item = QueueItem(
            id=record.id,
            target_id=record.id,
            building=None if model is AccountRecovery else row.building,
            building_id=getattr(record, "building_id", None),
            status=raw_status,
            since=record.created_at,
        )
        if key == "my_pending_offers":
            item.title, item.reference, item.target_id = row.order_title, row.order_code, row.order_id
        elif model in (WorkOrder, ServiceRequest, OperationsRecord, PortalContent):
            item.title = record.title
            if model is PortalContent:
                item.kind = record.kind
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
        elif model is PortalDossier:
            item.title, item.reference, item.kind = record.title, row.unit, record.kind
        elif model is VehicleRegistration:
            item.title = f"{record.plate} · {record.vehicle_type}"
            item.reference, item.kind = row.unit, record.vehicle_type
        elif model is FacilityBooking:
            item.title, item.reference = row.resource_name, row.unit
            item.starts_at, item.due_at = record.starts_at, record.ends_at
        elif model is ServiceEnrollment:
            item.title, item.reference = row.resource_name, row.unit
        elif model is Parcel:
            unit_label = f"Căn {row.unit} · " if row.unit else ""
            item.title = f"{unit_label}{record.recipient_name_snapshot}"
            item.reference, item.since = record.parcel_code, record.received_at
        elif model is ParkingDiscrepancy:
            item.title, item.reference, item.kind = row.resource_name, record.code, record.code
        elif model is PortalDeposit:
            item.title = f"Hồ sơ cọc {record.source_kind}"
            item.reference, item.kind = row.unit, record.source_kind
            item.amount_vnd = record.required_vnd if record.status == "AWAITING_FUNDS" else record.refundable_vnd
        elif model is PortalPaymentIntent:
            item.title = f"Thanh toán {record.provider}"
            item.reference, item.amount_vnd = record.reference, record.amount_vnd
        elif model is AccountRecovery:
            item.title, item.reference = row.account_name or row.username, row.username
        elif model is AccessReview:
            item.title = (record.description or "")[:120]
            item.reference = record.evidence_reference
        elif model is MaintenanceOccurrence:
            item.title, item.reference, item.due_at = row.plan_title, row.plan_code, record.due_at
        elif model is SecurityIncident:
            item.title, item.reference = record.title, record.code
            item.priority, item.kind, item.since = record.severity, record.incident_type, record.occurred_at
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
        elif model is CommercialBusiness:
            item.title, item.reference, item.kind = record.brand_name, record.code, record.category
        elif model is CommercialBusinessLicense:
            item.target_id = record.business_id
            item.title, item.reference, item.kind = f"{row.business_name} · {record.license_type}", record.license_number, record.authority_kind
        elif model is CommercialFitoutRequest:
            item.title, item.reference, item.kind = record.title, record.code, record.work_type
            if role in ("accountant", "director", "commercial_manager"):
                item.amount_vnd = (
                    record.deposit_required_vnd
                    if record.deposit_confirmed_by_id is None
                    else record.deposit_paid_vnd
                )
        elif model is CommercialComplianceTask:
            item.target_id = record.business_id
            item.title, item.reference, item.kind, item.due_at = row.business_name, row.business_code, record.kind, record.due_at
        elif model is CommercialStaffCard:
            item.target_id = record.business_id
            item.title = f"{record.staff_full_name} ({row.business_name})"
            item.reference = record.card_code
        elif model is CommercialCategoryPolicy:
            item.title, item.reference, item.kind = f"{record.category} · v{record.policy_version}", f"v{record.policy_version}", record.category
        elif model is CommercialAmenityProposal:
            item.title, item.reference, item.kind = record.title, record.code, record.category
        items.append(item)
    return StaffQueue(key=key, items=items, total=total, page=page, page_size=page_size)

AUDIT_OUTCOMES = {
    "admin": {"department_authority": (("StaffProvisioningAuthority", "designate"),),
              "resident_decisions": (("ResidentRegistration", "approve"), ("ResidentRegistration", "reject"))},
    "commercial_manager": {
        "commercial_reviews": (
            ("CommercialBusinessReviewed", "commercial_review"),
            ("CommercialLicenseVerified", "verify_license"),
        ),
    },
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


def _personal_productivity_pair(session, context, role, now, period_days=7):
    today = now.astimezone(VIETNAM_TIME).date()
    first_day = today - timedelta(days=period_days - 1)
    curr_start = datetime.combine(first_day, time.min, VIETNAM_TIME).astimezone(UTC)

    prev_now = now - timedelta(days=period_days)
    prev_today = prev_now.astimezone(VIETNAM_TIME).date()
    prev_first_day = prev_today - timedelta(days=period_days - 1)
    prev_start = datetime.combine(prev_first_day, time.min, VIETNAM_TIME).astimezone(UTC)

    curr_queries = list(outcome_queries(context, role, curr_start, now))
    prev_queries = list(outcome_queries(context, role, prev_start, prev_now))
    categories = [cat for cat, _ in curr_queries]

    days = {first_day + timedelta(days=index): {cat: 0 for cat in categories} for index in range(period_days)}
    previous_totals = {cat: 0 for cat in categories}
    if not categories:
        return [ProductivityDay(date=d, counts=c) for d, c in days.items()], previous_totals

    branches = []
    for cat, q in curr_queries:
        branches.append(q.add_columns(literal(cat).label("category"), literal(1).label("bucket")))
    for cat, q in prev_queries:
        branches.append(q.add_columns(literal(cat).label("category"), literal(0).label("bucket")))

    outcomes = union_all(*branches).subquery()
    latest = (
        select(
            outcomes.c.category,
            outcomes.c.bucket,
            func.max(outcomes.c.occurred_at).label("last_at"),
        )
        .group_by(outcomes.c.category, outcomes.c.bucket, outcomes.c.kind, outcomes.c.record_id)
        .subquery()
    )
    day_col = func.date(func.timezone("Asia/Ho_Chi_Minh", latest.c.last_at))
    for cat, bucket, date_key, count in session.execute(
        select(latest.c.category, latest.c.bucket, day_col, func.count()).group_by(
            latest.c.category, latest.c.bucket, day_col
        )
    ):
        cnt_int = int(count or 0)
        if bucket == 1 and date_key in days:
            days[date_key][cat] = cnt_int
        elif bucket == 0 and prev_first_day <= date_key <= prev_today:
            previous_totals[cat] += cnt_int

    return [ProductivityDay(date=d, counts=c) for d, c in days.items()], previous_totals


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


INFORMATIONAL_OVERVIEW_QUEUES = frozenset({
    "outstanding_debt",
    "debtor_accounts",
    "team_orders",
    "security_active",
    "security_planned",
    "commercial_fitout_active",
})

QUEUE_PRIORITY_REASONS = {
    "request_attention": "Quá hạn SLA hoặc có tín hiệu cần can thiệp",
    "request_complaint": "Khiếu nại cư dân đang mở",
    "request_recheck": "Cư dân yêu cầu kiểm tra lại kết quả",
    "cleaning_rework": "Công việc vệ sinh cần làm lại",
    "security_incidents_open": "Sự cố an ninh / PCCC chưa đóng",
    "maintenance_due": "Hạng mục bảo trì định kỳ đã đến hạn",
    "commercial_compliance": "Cơ sở kinh doanh vi phạm / quá hạn giấy phép",
    "account_recovery": "Yêu cầu khôi phục tài khoản chờ xác minh",
    "access_reviews": "Hồ sơ rà soát quyền truy cập đang mở",
    "parking_discrepancies": "Sai lệch đối soát bãi xe chờ xử lý",
    "payment_reconciliation": "Giao dịch thanh toán lệch đối soát",
    "my_pending_offers": "Phân công mới đang chờ bạn nhận việc",
    "patrol_waiting": "Cửa sổ tuần tra trong ca đang chờ hoàn thành",
    "unassigned_orders": "Phiếu kỹ thuật chưa có người phụ trách",
}


def build_priority_items(
    session,
    context: UserContext,
    role: OverviewRole,
    queues: dict[str, int],
    now: datetime,
    limit: int = 4,
    *,
    building_id: UUID | None = None,
    _skip_building_validation: bool = False,
    _precomputed_attention=None,
) -> list[PriorityWorkItem]:
    active_keys = [
        key for key, count in queues.items()
        if key not in INFORMATIONAL_OVERVIEW_QUEUES and int(count or 0) > 0
    ]
    if not active_keys:
        return []

    def key_rank(key: str) -> int:
        if key in ("request_attention", "cleaning_rework", "security_incidents_open", "commercial_compliance", "maintenance_due"):
            return 0
        if key in ("request_complaint", "request_recheck", "account_recovery", "access_reviews", "parking_discrepancies", "payment_reconciliation", "my_pending_offers", "patrol_waiting", "unassigned_orders"):
            return 1
        return 2

    ordered_keys = sorted(active_keys, key=key_rank)[:5]
    candidates: list[tuple[tuple[int, datetime], PriorityWorkItem]] = []
    seen: set[tuple[str, UUID]] = set()
    for key in ordered_keys:
        queue = build_staff_queue(
            session,
            context,
            role,
            key,
            1,
            3,
            now,
            building_id=building_id,
            _known_total=int(queues[key] or 0),
            _skip_building_validation=_skip_building_validation,
            _precomputed_attention=_precomputed_attention,
        )
        for item in queue.items:
            dedup = (key, item.target_id)
            if dedup in seen:
                continue
            seen.add(dedup)
            overdue = bool(item.due_at and item.due_at <= now) or any(
                sig.code == "SLA_OVERDUE" for sig in item.attention_signals
            )
            if item.attention_signals and item.attention_signals[0].reason:
                reason = item.attention_signals[0].reason
            elif overdue:
                reason = "Đã quá hạn xử lý cam kết"
            elif item.priority in ("CRITICAL", "URGENT"):
                reason = "Mức độ khẩn cấp cần xử lý ngay"
            elif item.priority == "HIGH":
                reason = "Mức ưu tiên cao"
            else:
                reason = QUEUE_PRIORITY_REASONS.get(key, "Hồ sơ tạo trước đang chờ xử lý")

            if overdue or item.priority in ("CRITICAL", "URGENT") or key in ("cleaning_rework", "commercial_compliance", "maintenance_due"):
                tier, urgency = 0, "critical"
            elif key_rank(key) <= 1 or item.priority == "HIGH":
                tier, urgency = 1, "high"
            else:
                tier, urgency = 2, "normal"
            anchor = item.due_at or item.since
            candidates.append((
                (tier, anchor),
                PriorityWorkItem(
                    id=item.id,
                    target_id=item.target_id,
                    queue_key=key,
                    title=item.title,
                    reference=item.reference,
                    building=item.building,
                    building_id=item.building_id,
                    status=item.status,
                    reason=reason,
                    urgency=urgency,
                    since=item.since,
                    due_at=item.due_at,
                    priority=item.priority,
                    kind=item.kind,
                    amount_vnd=item.amount_vnd,
                ),
            ))
    candidates.sort(key=lambda pair: pair[0])
    return [entry for _, entry in candidates[:limit]]


def build_staff_overview(
    session,
    context: UserContext,
    role: OverviewRole,
    now: datetime,
    period_days: int = 7,
    *,
    chart_only: bool = False,
    building_id: UUID | None = None,
) -> StaffOverview:
    context.assert_role(role)
    context.assert_active_site()
    if chart_only:
        if building_id is not None:
            _validate_overview_building(session, context, role, building_id)
        queues, team, orders, priority_items, buildings = {}, [], {}, [], []
    else:
        buildings = _overview_buildings(session, context, role)
        if building_id is not None and all(b.id != building_id for b in buildings):
            raise scope_not_found()
        queues, team, orders, attention_rows = queues_and_team(
            session, context, role, now, building_id, return_attention_rows=True
        )
        priority_items = build_priority_items(
            session,
            context,
            role,
            queues,
            now,
            building_id=building_id,
            _skip_building_validation=True,
            _precomputed_attention=attention_rows,
        )
    days, previous = _personal_productivity_pair(session, context, role, now, period_days)
    return StaffOverview(
        role=role,
        queues=queues,
        productivity=days,
        previous_productivity=previous,
        team=team,
        orders=orders,
        priority_items=priority_items,
        buildings=buildings,
        building_id=building_id,
        as_of=now,
    )
