"""Rank eligible technicians and describe the evidence used for each score."""

from collections import Counter, defaultdict
from datetime import timedelta
from statistics import mean, pstdev

from sqlalchemy import String, and_, cast, func, or_, select

from app.core.exceptions import AppError
from app.core.security import create_token, decode_token
from app.models.maintenance import Asset, MaintenanceOccurrence, MaintenancePlan
from app.models.platform import AuditEvent
from app.models.service import ServiceRequest, WorkOrder
from app.models.unit import Unit
from app.schemas.r2 import WorkOrderDispatchRecommendation
from app.services.sad_completion import sla_deadline
from app.services.work_order_inbox import ACTIVE_TECHNICAL_ORDERS, technical_offers
from app.services.work_order_skills import current_work_order_skill, same_work_scope

WEIGHTS = {"skill": .35, "workload": .30, "history": .20, "proximity": .15}


def work_order_context_query():
    return (
        select(WorkOrder, ServiceRequest, MaintenanceOccurrence, Asset, Unit.floor)
        .outerjoin(ServiceRequest, (ServiceRequest.id == WorkOrder.service_request_id)
                   & (ServiceRequest.building_id == WorkOrder.building_id)
                   & (ServiceRequest.site_id == WorkOrder.site_id)
                   & (ServiceRequest.tenant_id == WorkOrder.tenant_id))
        .outerjoin(MaintenanceOccurrence, (MaintenanceOccurrence.id == WorkOrder.maintenance_occurrence_id)
                   & (MaintenanceOccurrence.building_id == WorkOrder.building_id)
                   & (MaintenanceOccurrence.site_id == WorkOrder.site_id)
                   & (MaintenanceOccurrence.tenant_id == WorkOrder.tenant_id))
        .outerjoin(MaintenancePlan, (MaintenancePlan.id == MaintenanceOccurrence.plan_id)
                   & (MaintenancePlan.building_id == WorkOrder.building_id)
                   & (MaintenancePlan.site_id == WorkOrder.site_id)
                   & (MaintenancePlan.tenant_id == WorkOrder.tenant_id))
        .outerjoin(Asset, (Asset.id == func.coalesce(MaintenancePlan.asset_id, WorkOrder.asset_id))
                   & (Asset.building_id == WorkOrder.building_id) & (Asset.site_id == WorkOrder.site_id)
                   & (Asset.tenant_id == WorkOrder.tenant_id))
        .outerjoin(Unit, (Unit.id == func.coalesce(ServiceRequest.unit_id, Asset.unit_id))
                   & (Unit.building_id == WorkOrder.building_id))
    )


def work_group(row):
    _, request, occurrence, asset, _ = row
    if request is not None:
        return "request", request.category_id
    if occurrence is not None and asset is not None and asset.asset_type_code:
        return "maintenance", asset.asset_type_code
    return None


def work_area(row):
    _, _, _, asset, floor = row
    if floor is not None:
        return "floor", floor
    if asset is not None and asset.location and asset.location.strip():
        return "location", " ".join(asset.location.split()).casefold()
    return None


def work_deadline(row, now):
    _, request, occurrence, _, _ = row
    if request is not None:
        return sla_deadline(request, as_of=now)
    if occurrence is None:
        return None
    return max(occurrence.due_at, occurrence.defer_until) if occurrence.defer_until else occurrence.due_at


def score_candidate(*, qualified, load, urgent, samples, same_area):
    # Sparse history starts at 50 with two neutral observations.
    history = (sum(samples) + 100) / (len(samples) + 2)
    breakdown = {
        "skill": 100 if qualified else 50,
        "workload": max(0, 100 - 25 * load - 20 * urgent),
        "history": round(history, 2),
        "proximity": 100 if same_area else 50,
    }
    return round(sum(breakdown[key] * weight for key, weight in WEIGHTS.items()), 2), breakdown


def add_dispatch_recommendations(session, context, target, candidates, now, *, target_context=None, rank_enabled=True):
    eligible = [person for person in candidates if person.eligible and person.shift_ends_at is not None]
    if not eligible:
        return {}
    target_context = target_context if target_context is not None else session.execute(
        work_order_context_query().where(WorkOrder.id == target.id, *same_work_scope(WorkOrder, target)),
    ).one()
    required, _ = current_work_order_skill(session, target)
    account_ids = [person.id for person in eligible]
    history_start = now - timedelta(days=90)
    recent_start = now - timedelta(days=1)
    records = session.execute(work_order_context_query().where(
        *context.scope_conditions(WorkOrder), WorkOrder.building_id == target.building_id,
        WorkOrder.assigned_to_id.in_(account_ids), WorkOrder.id != target.id,
        WorkOrder.cleaning_task_id.is_(None),
        or_(WorkOrder.status.in_(ACTIVE_TECHNICAL_ORDERS),
            and_(rank_enabled, WorkOrder.status.in_(("COMPLETED", "CLOSED")),
                 WorkOrder.completed_at >= history_start, WorkOrder.completed_at <= now)),
    )).all()
    group = work_group(target_context)
    area = work_area(target_context)
    observed = [row for row in records
                if row[0].status in ("COMPLETED", "CLOSED") and group is not None and work_group(row) == group]
    reworked = set(session.scalars(select(AuditEvent.resource_id).where(
        *context.scope_conditions(AuditEvent), AuditEvent.building_id == target.building_id,
        AuditEvent.resource_type == "WorkOrder", AuditEvent.event_type == "WorkOrderReworkRequested",
        AuditEvent.resource_id.in_([row[0].id for row in observed]), AuditEvent.created_at <= now,
    ))) if observed else set()
    samples = defaultdict(list)
    for row in observed:
        order = row[0]
        deadline = work_deadline(row, order.completed_at)
        if deadline is not None:
            samples[order.assigned_to_id].append(50 * (order.completed_at <= deadline) + 50 * (order.id not in reworked))

    active = Counter()
    urgent = Counter()
    nearby = set()
    for row in records:
        order, request, *_ = row
        account_id = order.assigned_to_id
        is_active = order.status in ACTIVE_TECHNICAL_ORDERS
        if is_active:
            active[account_id] += 1
            urgent[account_id] += int(request is not None and request.priority == "URGENT")
        if area is not None and work_area(row) == area and (is_active or order.completed_at >= recent_start):
            nearby.add(account_id)

    offers = technical_offers(context, now, buildings=[target.building_id], recipients=account_ids).where(
        WorkOrder.id != target.id, WorkOrder.cleaning_task_id.is_(None),
    ).subquery()
    pending = dict(session.execute(select(offers.c.recipient_id, func.count(func.distinct(offers.c.work_order_id))).where(
        cast(offers.c.assigned_to_id, String).is_distinct_from(offers.c.recipient_id),
    ).group_by(offers.c.recipient_id)).all())

    loads = {person.id: active[person.id] + pending.get(str(person.id), 0) for person in eligible}
    if not rank_enabled:
        return loads
    scored = []
    for person in eligible:
        account_id = person.id
        pending_count = pending.get(str(account_id), 0)
        score, breakdown = score_candidate(qualified=bool(required and required.code),
            load=active[account_id] + pending_count, urgent=urgent[account_id],
            samples=samples[account_id], same_area=account_id in nearby)
        key = (-score, active[account_id] + pending_count, -person.shift_ends_at.timestamp(),
               person.full_name.casefold(), account_id)
        scored.append((key, person, breakdown, pending_count))

    for rank, (key, person, breakdown, pending_count) in enumerate(sorted(scored, key=lambda row: row[0])[:3], 1):
        reasons = [f"Đang phụ trách {active[person.id]} phiếu, {pending_count} phiếu chờ nhận."]
        if required and required.code:
            reasons.append(f"Đủ chuyên môn {required.name}.")
        if samples[person.id]:
            reasons.append(f"Có {len(samples[person.id])} phiếu cùng nhóm trong 90 ngày.")
        if person.id in nearby:
            reasons.append("Có công việc tại cùng tầng hoặc khu vực.")
        person.recommendation = WorkOrderDispatchRecommendation(
            rank=rank, active_orders=active[person.id], pending_offers=pending_count, score=-key[0],
            breakdown=breakdown, history_samples=len(samples[person.id]), same_area=person.id in nearby,
            urgent_orders=urgent[person.id], rationale=" ".join(reasons),
        )
    return loads


def preview_identity(context, target):
    return {"sub": str(context.account_id), "active_site_id": str(target.site_id),
            "order_id": str(target.id), "version": target.version}


def make_dispatch_preview(context, target, candidates, secret):
    ranked = sorted((candidate for candidate in candidates if candidate.recommendation),
                    key=lambda candidate: candidate.recommendation.rank)
    if not ranked:
        return None
    return create_token({**preview_identity(context, target), "ids": [str(item.id) for item in ranked]},
                        secret + ":dispatch-preview-v1", expires_in_seconds=1800)


def displayed_recommendations(context, target, token, secret):
    if not token:
        return []
    try:
        claims = decode_token(token, secret + ":dispatch-preview-v1")
    except AppError:
        return []
    identity = preview_identity(context, target)
    return claims["ids"] if all(claims.get(key) == value for key, value in identity.items()) else []


def dispatch_decision_evidence(target, ids, workloads, assignee_id, now, enabled):
    return {
        "mode": "suggested" if enabled else "baseline",
        "recommended_ids": ids,
        "selected_from_top_three": str(assignee_id) in ids if ids else None,
        "assignment_seconds": round(max(0, (now - target.created_at).total_seconds())),
        "eligible_count": len(workloads),
        "workload_stddev_before": round(pstdev(workloads.values()), 4) if len(workloads) > 1 else None,
        "workload_stddev_after": round(pstdev([load + (account_id == assignee_id)
            for account_id, load in workloads.items()]), 4) if len(workloads) > 1 and assignee_id in workloads else None,
    }


def dispatch_metrics(session, context, building_id, now, period_days):
    start = now - timedelta(days=period_days)
    rows = session.execute(select(AuditEvent.resource_id, AuditEvent.created_at, AuditEvent.after_data).where(
        *context.scope_conditions(AuditEvent), AuditEvent.building_id == building_id,
        AuditEvent.resource_type == "WorkOrder", AuditEvent.event_type == "WorkOrderAssigned",
        AuditEvent.after_data["dispatch_evaluation"]["mode"].as_string().in_(("suggested", "baseline")),
        AuditEvent.created_at <= now,
    ).distinct(AuditEvent.resource_id).order_by(
        AuditEvent.resource_id, AuditEvent.created_at, AuditEvent.id,
    ))
    cohorts = {"suggested": [], "baseline": []}
    enabled_without_preview = 0
    for _, created, data in rows:
        if created >= start:
            sample = data["dispatch_evaluation"]
            if sample["mode"] == "suggested" and sample["selected_from_top_three"] is None:
                enabled_without_preview += 1
                continue
            cohorts[sample["mode"]].append(sample)

    def summarize(samples):
        taken = [sample["selected_from_top_three"] for sample in samples
                 if sample["selected_from_top_three"] is not None]
        before = [sample["workload_stddev_before"] for sample in samples
                  if sample["workload_stddev_after"] is not None]
        after = [sample["workload_stddev_after"] for sample in samples
                 if sample["workload_stddev_after"] is not None]
        return {
            "assignments": len(samples), "with_recommendations": len(taken),
            "top_three_acceptance_percent": round(100 * mean(taken), 2) if taken else None,
            "mean_assignment_seconds": round(mean(sample["assignment_seconds"] for sample in samples), 2) if samples else None,
            "mean_workload_stddev_before": round(mean(before), 4) if before else None,
            "mean_workload_stddev_after": round(mean(after), 4) if after else None,
            "workload_samples": len(after),
        }

    suggested, baseline = (summarize(cohorts[key]) for key in ("suggested", "baseline"))
    before, after = baseline["mean_assignment_seconds"], suggested["mean_assignment_seconds"]
    return {"from": start, "as_of": now, "suggested": suggested, "baseline": baseline,
            "enabled_without_preview": enabled_without_preview,
            "assignment_time_improvement_percent": round((before - after) * 100 / before, 2)
            if before and after is not None else None}
