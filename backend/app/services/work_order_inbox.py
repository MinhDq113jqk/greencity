from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import Date, DateTime, String, cast, func, or_, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import aliased

from app.models.account import Account, AccountRole
from app.models.operational_control import OperationsRecord
from app.models.platform import AuditEvent
from app.models.service import WorkOrder
from app.services.outbox import enqueue_notification
from app.services.work_order_skills import (
    SKILL_SNAPSHOT, active_maintenance_deferral, maintenance_deferral, pending_skill_matches, same_work_scope,
)


OFFER = "TECHNICAL_ASSIGNMENT"
REVIEW = "TECHNICAL_ACCEPTANCE"
REWORK = "TECHNICAL_REWORK"
TEMPLATES = frozenset((OFFER, REVIEW, REWORK))
ACTIVE_TECHNICAL_ORDERS = ("ASSIGNED", "IN_PROGRESS", "ON_HOLD")


def issued_work_order_offer(assignment):
    version = assignment.data["target_version"].as_integer()
    return (
        *same_work_scope(assignment, WorkOrder), assignment.kind == "WORK_ASSIGNMENT",
        assignment.status == "APPROVED", assignment.data["target_type"].as_string() == "WORK_ORDER",
        assignment.data["target_id"].as_string() == cast(WorkOrder.id, String),
        or_(version.is_(None), version == WorkOrder.version),
    )


def technical_offer_query(now):
    assignment = OperationsRecord
    roster, profile = aliased(OperationsRecord), aliased(OperationsRecord)
    recipient = profile.data["account_id"].as_string()
    profile_skills = cast(profile.data["skills"], JSONB)
    required = assignment.data[SKILL_SNAPSHOT]["code"].as_string()
    mappings = func.jsonb_each_text(cast(profile.data["work_order_skill_mappings"], JSONB)).table_valued("key", "value")
    mapped = select(1).select_from(mappings).where(mappings.c.value == required,
        profile_skills.has_key(mappings.c.key)).correlate(profile, assignment).exists()
    expires = profile.data["certificate_expires_on"].as_string()
    sop_id = assignment.data["sop_id"].as_string()
    shift_date = cast(func.left(roster.data["starts_at"].as_string(), 10), Date)
    sop, training = aliased(OperationsRecord), aliased(OperationsRecord)
    trained = select(training.id).where(
        *same_work_scope(training, assignment), training.kind == "TRAINING",
        training.status.in_(("APPROVED", "COMPLETED")), training.data["sop_id"].as_string() == sop_id,
        cast(training.data["acknowledgements"], JSONB).has_key(cast(profile.id, String)),
    ).correlate(assignment, profile).exists()
    sop_valid = select(sop.id).where(
        *same_work_scope(sop, assignment), cast(sop.id, String) == sop_id,
        sop.kind == "SOP", sop.status == "APPROVED",
        cast(sop.data["valid_from"].as_string(), Date) <= shift_date,
        or_(sop.data["valid_to"].as_string().is_(None), cast(sop.data["valid_to"].as_string(), Date) > shift_date),
    ).correlate(assignment, roster).exists()
    active_account = select(Account.id).join(AccountRole, AccountRole.account_id == Account.id).where(
        cast(Account.id, String) == recipient, Account.tenant_id == assignment.tenant_id, Account.is_active.is_(True),
        AccountRole.site_id == assignment.site_id,
        or_(AccountRole.building_id.is_(None), AccountRole.building_id == assignment.building_id),
        AccountRole.role == "technician", AccountRole.effective_at(now),
    ).correlate(assignment, profile).exists()
    return select(
        assignment.id, WorkOrder.id.label("work_order_id"),
        WorkOrder.assigned_to_id, recipient.label("recipient_id"),
    ).select_from(assignment).join(
        roster, (cast(roster.id, String) == assignment.data["roster_id"].as_string())
        & (roster.building_id == assignment.building_id),
    ).join(
        profile, (cast(profile.id, String) == roster.data["staff_id"].as_string())
        & (profile.building_id == assignment.building_id),
    ).where(
        *issued_work_order_offer(assignment), *same_work_scope(roster, assignment), *same_work_scope(profile, assignment),
        roster.kind == "ROSTER", roster.status.in_(("APPROVED", "IN_PROGRESS")),
        cast(roster.data["starts_at"].as_string(), DateTime(timezone=True)) <= now,
        cast(roster.data["ends_at"].as_string(), DateTime(timezone=True)) > now,
        profile.kind == "STAFF", profile.status == "APPROVED",
        active_account, profile_skills.has_key(assignment.data["required_skill"].as_string()),
        profile_skills.has_key(roster.data["required_skill"].as_string()),
        or_(expires.is_(None), cast(expires, Date) >= cast(func.left(roster.data["ends_at"].as_string(), 10), Date)),
        or_(required.is_(None), profile_skills.has_key(required), mapped),
        or_(sop_id.is_(None), sop_valid & trained),
        ~active_maintenance_deferral(WorkOrder, now), pending_skill_matches(assignment),
        WorkOrder.status.in_(("DRAFT", "ASSIGNED")),
    )


def technical_offers(context, now, *, buildings, recipients):
    query = technical_offer_query(now)
    bldg_filter = () if buildings is None else (WorkOrder.building_id.in_(buildings),)
    return query.join_from(
        OperationsRecord, WorkOrder, cast(WorkOrder.id, String) == OperationsRecord.data["target_id"].as_string(),
    ).where(*context.scope_conditions(WorkOrder), *bldg_filter,
            query.selected_columns.recipient_id.element.in_([str(account_id) for account_id in recipients]))


def work_order_assignment_pending(now=None):
    return technical_offer_query(now or datetime.now(UTC)).with_only_columns(
        OperationsRecord.id).correlate(WorkOrder).exists()


def work_order_offer_fields(session, order, now):
    if order.status not in ("DRAFT", "ASSIGNED"):
        return {}
    issued = select(OperationsRecord.id).where(
        *issued_work_order_offer(OperationsRecord)).correlate(WorkOrder).exists()
    row = session.execute(select(
        issued, work_order_assignment_pending(now), maintenance_deferral(WorkOrder, now).scalar_subquery(),
    ).select_from(WorkOrder).where(WorkOrder.id == order.id)).one()
    return {"assignment_pending": row[1], "assignment_needs_redispatch": row[0] and not row[1] and row[2] is None,
            "maintenance_deferred_until": row[2]}


def work_order_offer_fields_batch(session, orders, now) -> dict[UUID, dict]:
    candidate_ids = [o.id for o in orders if o.status in ("DRAFT", "ASSIGNED")]
    if not candidate_ids:
        return {}
    issued = select(OperationsRecord.id).where(
        *issued_work_order_offer(OperationsRecord)).correlate(WorkOrder).exists()
    rows = session.execute(select(
        WorkOrder.id,
        issued,
        work_order_assignment_pending(now),
        maintenance_deferral(WorkOrder, now).scalar_subquery(),
    ).select_from(WorkOrder).where(WorkOrder.id.in_(candidate_ids))).all()
    return {
        wo_id: {
            "assignment_pending": bool(pending),
            "assignment_needs_redispatch": bool(has_issued and not pending and deferred_until is None),
            "maintenance_deferred_until": deferred_until,
        }
        for wo_id, has_issued, pending, deferred_until in rows
    }


def own_technical_offer_ids(context, now):
    site_wide = any(grant.role == "technician" and grant.building_id is None for grant in context.role_grants)
    buildings = None if site_wide else [grant.building_id for grant in context.role_grants
                                        if grant.role == "technician" and grant.building_id is not None]
    return technical_offers(context, now, buildings=buildings, recipients=[context.account_id]).with_only_columns(
        OperationsRecord.id,
    )


def notify_technical_work(session, context, request, order, template, recipient, *, assignment=None, reason=None):
    titles = {OFFER: "Phiếu kỹ thuật mới được giao", REVIEW: "Phiếu kỹ thuật chờ nghiệm thu",
              REWORK: "Phiếu kỹ thuật cần làm lại"}
    snapshot = {
        "title": titles[template],
        "body": f"{order.code} · {order.title}",
        "work_order_id": str(order.id),
        "work_order_version": order.version,
    }
    if assignment is not None:
        snapshot["assignment_id"] = str(assignment.id)
    if reason is not None:
        snapshot["rework_reason"] = reason
    enqueue_notification(
        session, context, request, event_type="TechnicalWorkNotification",
        resource_type="WorkOrder", resource_id=order.id, recipient_account_id=recipient,
        template_code=template, template_snapshot=snapshot,
    )


def notify_reviewers(session, context, request, order):
    recipients = session.scalars(select(Account.id).join(AccountRole, AccountRole.account_id == Account.id).where(
        Account.tenant_id == order.tenant_id, Account.is_active.is_(True), Account.id != context.account_id,
        AccountRole.site_id == order.site_id, AccountRole.building_id == order.building_id,
        AccountRole.role == "technical_lead", AccountRole.effective_at(),
    ).distinct()).all()
    for recipient in recipients:
        notify_technical_work(session, context, request, order, REVIEW, recipient)


def _snapshot_id(snapshot, key):
    try:
        return UUID(str(snapshot.get(key)))
    except (ValueError, TypeError):
        return None


def active_technical_notifications(session, context, notifications):
    candidates = [row for row in notifications if row.template_code in TEMPLATES]
    if not candidates:
        return set()
    order_ids = {_snapshot_id(row.template_snapshot, "work_order_id") for row in candidates} - {None}
    orders = {row.id: row for row in session.scalars(select(WorkOrder).where(
        *context.scope_conditions(WorkOrder), WorkOrder.id.in_(order_ids),
    ))}
    assignment_ids = {_snapshot_id(row.template_snapshot, "assignment_id") for row in candidates
                      if row.template_code == OFFER} - {None}
    active_offers = set(session.scalars(own_technical_offer_ids(context, datetime.now(UTC)).where(
        OperationsRecord.id.in_(assignment_ids),
    ))) if assignment_ids else set()
    rework_ids = {_snapshot_id(row.template_snapshot, "work_order_id") for row in candidates
                  if row.template_code == REWORK} - {None}
    rework_states = dict(session.execute(select(AuditEvent.resource_id, AuditEvent.event_type).where(
        *context.scope_conditions(AuditEvent), AuditEvent.resource_type == "WorkOrder",
        AuditEvent.resource_id.in_(rework_ids),
        AuditEvent.event_type.in_(("WorkOrderReworkRequested", "WorkOrderReopened", "WorkOrderSubmitted")),
    ).distinct(AuditEvent.resource_id).order_by(
        AuditEvent.resource_id, AuditEvent.after_data["version"].as_integer().desc().nulls_last(),
        AuditEvent.created_at.desc(), AuditEvent.id.desc(),
    )).all()) if rework_ids else {}

    active = set()
    latest_events = set()
    for notice in candidates:
        order = orders.get(_snapshot_id(notice.template_snapshot, "work_order_id"))
        if order is None:
            continue
        key = (notice.template_code, order.id)
        if key in latest_events:
            continue
        latest_events.add(key)
        technician = context.matching_grants(frozenset(("technician",)), order.building_id)
        leader = context.matching_grants(frozenset(("technical_lead",)), order.building_id)
        if notice.template_code == OFFER:
            needed = _snapshot_id(notice.template_snapshot, "assignment_id") in active_offers
        elif notice.template_code == REVIEW:
            needed = (leader and order.assigned_to_id != context.account_id
                      and order.status == "WAITING_ACCEPTANCE"
                      and notice.template_snapshot.get("work_order_version") == order.version)
        else:
            needed = (technician and order.assigned_to_id == context.account_id and order.status == "IN_PROGRESS"
                      and rework_states.get(order.id) == "WorkOrderReworkRequested")
        if needed:
            active.add(notice.id)
    return active
