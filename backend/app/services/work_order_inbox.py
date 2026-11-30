from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import DateTime, String, cast, or_, select
from sqlalchemy.orm import aliased

from app.models.account import Account, AccountRole
from app.models.operational_control import OperationsRecord
from app.models.platform import AuditEvent
from app.models.service import WorkOrder
from app.services.outbox import enqueue_notification


OFFER = "TECHNICAL_ASSIGNMENT"
REVIEW = "TECHNICAL_ACCEPTANCE"
REWORK = "TECHNICAL_REWORK"
TEMPLATES = frozenset((OFFER, REVIEW, REWORK))


def own_technical_offer_ids(context, now):
    assignment = OperationsRecord
    roster, profile = aliased(OperationsRecord), aliased(OperationsRecord)
    buildings = [grant.building_id for grant in context.role_grants
                 if grant.role == "technician" and grant.building_id is not None]
    version = assignment.data["target_version"].as_integer()
    return select(assignment.id).join(
        roster, (cast(roster.id, String) == assignment.data["roster_id"].as_string())
        & (roster.building_id == assignment.building_id),
    ).join(
        profile, (cast(profile.id, String) == roster.data["staff_id"].as_string())
        & (profile.building_id == assignment.building_id),
    ).join(
        WorkOrder, (cast(WorkOrder.id, String) == assignment.data["target_id"].as_string())
        & (WorkOrder.building_id == assignment.building_id),
    ).where(
        *context.scope_conditions(assignment), *context.scope_conditions(roster),
        *context.scope_conditions(profile), *context.scope_conditions(WorkOrder),
        assignment.building_id.in_(buildings), assignment.kind == "WORK_ASSIGNMENT",
        assignment.status == "APPROVED", assignment.data["target_type"].as_string() == "WORK_ORDER",
        roster.kind == "ROSTER", roster.status.in_(("APPROVED", "IN_PROGRESS")),
        cast(roster.data["starts_at"].as_string(), DateTime(timezone=True)) <= now,
        cast(roster.data["ends_at"].as_string(), DateTime(timezone=True)) > now,
        profile.kind == "STAFF", profile.status == "APPROVED",
        profile.data["account_id"].as_string() == str(context.account_id),
        WorkOrder.status.in_(("DRAFT", "ASSIGNED")), or_(version.is_(None), version == WorkOrder.version),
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
