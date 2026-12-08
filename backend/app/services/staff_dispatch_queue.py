"""Read-only ordering of personal work that can be performed in the current shift."""
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import load_only

from app.core.exceptions import AppError
from app.models.building import Building
from app.models.operational_control import OperationsRecord
from app.models.operations import (
    CleaningArea, CleaningRouteStop, CleaningShift, CleaningTask, PatrolPoint, PatrolWindow, SecurityShift,
)
from app.models.service import ServiceRequest, WorkOrder
from app.services.request_routing import department_staff_request_condition, extract_routing
from app.services.sad_completion import sla_deadline, sla_is_paused
from app.services.sad_work import require_work_ack
from app.services.staff_overview import building_scope
from app.services.work_order_dispatch import work_area, work_deadline, work_order_context_query
from app.services.work_order_skills import active_maintenance_deferral, same_work_scope

DispatchStaffRole = Literal["technician", "cleaning", "security"]
PRIORITY = {"URGENT": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}


class RecommendedTask(BaseModel):
    id: UUID
    target_id: UUID
    target_kind: Literal["service_request"] | None = None
    title: str
    building_id: UUID
    building: str | None = None
    location: str | None = None
    position_key: str | None = None
    due_at: datetime | None = None
    priority: str | None = None
    status: str
    reason_codes: list[str] = Field(default_factory=list)


class RecommendedQueue(BaseModel):
    role: DispatchStaffRole
    enabled: bool = True
    as_of: datetime
    total: int
    items: list[RecommendedTask]


def _acked_target_ids(session, context, tasks, target_type: str) -> set[str]:
    if not tasks:
        return set()
    target_id_strs = [str(t.id) for t in tasks]
    target_id_col = OperationsRecord.data["target_id"].as_string()
    rows = session.execute(
        select(target_id_col, OperationsRecord.status)
        .where(
            OperationsRecord.kind == "WORK_ASSIGNMENT",
            OperationsRecord.status.in_(("APPROVED", "COMPLETED")),
            OperationsRecord.tenant_id == context.tenant_id,
            OperationsRecord.site_id == context.assert_active_site(),
            OperationsRecord.data["target_type"].as_string() == target_type,
            target_id_col.in_(target_id_strs),
        )
        .distinct(target_id_col)
        .order_by(
            target_id_col,
            OperationsRecord.created_at.desc(),
            OperationsRecord.data["target_version"].as_integer().desc().nulls_last(),
            OperationsRecord.id.desc(),
        )
    ).all()
    return {tid for tid, st in rows if st == "COMPLETED"}


def can_perform_in_shift(session, context, task, target_type, now):
    try:
        require_work_ack(session, task, context, target_type, lock=False, as_of=now)
    except AppError as error:
        if error.status_code not in {403, 404, 409}:
            raise
        return False
    return True


def technical_tasks(session, context, now):
    rows = session.execute(work_order_context_query().where(
        *context.scope_conditions(WorkOrder), building_scope(context, WorkOrder, "technician"),
        WorkOrder.assigned_to_id == context.account_id, WorkOrder.cleaning_task_id.is_(None),
        WorkOrder.status.in_(("ASSIGNED", "IN_PROGRESS")), ~active_maintenance_deferral(WorkOrder, now),
    )).all()
    acked_ids = _acked_target_ids(session, context, [row[0] for row in rows], "WORK_ORDER")
    items = []
    for row in rows:
        order, request, _, asset, _ = row
        if str(order.id) not in acked_ids or not can_perform_in_shift(session, context, order, "WORK_ORDER", now):
            continue
        area = work_area(row)
        items.append(RecommendedTask(id=order.id, target_id=order.id, title=f"{order.code} · {order.title}",
            building_id=order.building_id, due_at=work_deadline(row, now), status=order.status,
            priority=request.priority if request else None, position_key=f"{area[0]}:{area[1]}" if area else None,
            location=asset.location if asset else None))
    return items


def cleaning_tasks(session, context, now):
    rows = session.execute(select(CleaningTask, CleaningShift.scheduled_end_at, CleaningArea)
        .join(CleaningShift, CleaningShift.id == CleaningTask.shift_id)
        .join(CleaningRouteStop, CleaningRouteStop.id == CleaningTask.route_stop_id)
        .join(CleaningArea, CleaningArea.id == CleaningRouteStop.cleaning_area_id)
        .where(*context.scope_conditions(CleaningTask), *same_work_scope(CleaningShift, CleaningTask),
               *same_work_scope(CleaningArea, CleaningTask), *same_work_scope(CleaningRouteStop, CleaningTask),
               building_scope(context, CleaningTask, "cleaning"),
               CleaningTask.assigned_to_id == context.account_id, CleaningTask.status.in_(("ASSIGNED", "IN_PROGRESS")),
               CleaningShift.status.in_(("PLANNED", "IN_PROGRESS")), CleaningShift.scheduled_start_at <= now,
               CleaningShift.scheduled_end_at > now)).all()
    acked_ids = _acked_target_ids(session, context, [task for task, _, _ in rows], "CLEANING")
    return [RecommendedTask(id=task.id, target_id=task.id, title=area.name,
                building_id=task.building_id, location=area.name, position_key=str(area.id),
                due_at=end, status=task.status) for task, end, area in rows
            if str(task.id) in acked_ids and can_perform_in_shift(session, context, task, "CLEANING", now)]


def patrol_tasks(session, context, now):
    rows = session.execute(select(PatrolWindow, PatrolPoint)
        .join(SecurityShift, SecurityShift.id == PatrolWindow.security_shift_id)
        .join(PatrolPoint, PatrolPoint.id == PatrolWindow.patrol_point_id)
        .where(*context.scope_conditions(PatrolWindow), *same_work_scope(SecurityShift, PatrolWindow),
               *same_work_scope(PatrolPoint, PatrolWindow), building_scope(context, PatrolWindow, "security"),
               SecurityShift.assigned_to_id == context.account_id, SecurityShift.status == "IN_PROGRESS",
               SecurityShift.scheduled_start_at <= now, SecurityShift.scheduled_end_at > now,
               PatrolWindow.status == "SCHEDULED", PatrolPoint.is_active.is_(True),
               PatrolWindow.window_start_at <= now, PatrolWindow.window_end_at > now))
    return [RecommendedTask(id=window.id, target_id=window.security_shift_id, title=point.name,
                building_id=window.building_id, location=point.name, position_key=str(point.id),
                due_at=window.window_end_at, status=window.status) for window, point in rows]


def routed_requests(session, context, role, now):
    department = {"cleaning": "CLEANING", "security": "SECURITY"}[role]
    grants = [grant for grant in context.role_grants if grant.role == role
              and (grant.building_id is not None or role == "cleaning")]
    if not grants:
        return []
    records = session.scalars(select(ServiceRequest).options(
        load_only(
            ServiceRequest.id,
            ServiceRequest.code,
            ServiceRequest.title,
            ServiceRequest.building_id,
            ServiceRequest.status,
            ServiceRequest.priority,
            ServiceRequest.handoff,
            ServiceRequest.link_type,
            ServiceRequest.closed_at,
            ServiceRequest.sla_started_at,
            ServiceRequest.sla_duration_minutes,
            ServiceRequest.sla_policy_snapshot,
            ServiceRequest.sla_pauses,
        )
    ).where(
        *context.scope_conditions(ServiceRequest),
        or_(*(department_staff_request_condition(grant.building_id, department) for grant in grants)),
        ServiceRequest.handoff["routing_assignee_id"].as_string() == str(context.account_id),
        ServiceRequest.status.in_(("TRIAGED", "IN_PROGRESS")),
        or_(ServiceRequest.link_type.is_(None), ServiceRequest.link_type != "DUPLICATE"),
    ))
    return [RecommendedTask(id=record.id, target_id=record.id, target_kind="service_request",
                            title=f"{record.code} · {record.title}", building_id=record.building_id,
                            due_at=None if sla_is_paused(record) else sla_deadline(record, as_of=now),
                            priority=record.priority, status=extract_routing(record)["routing_status"] or record.status,
                            reason_codes=["DEPARTMENT_ROUTED"]) for record in records]


def deadline_band(task, now):
    if task.due_at is None:
        return float("inf")
    seconds = (task.due_at - now).total_seconds()
    return -1 if seconds <= 0 else int((seconds - 1e-6) // 900)


def order_tasks(tasks, now, limit):
    def place(task):
        return (task.building_id, task.position_key) if task.position_key else None

    def group(task):
        return deadline_band(task, now), PRIORITY.get(task.priority, 3)

    sorted_tasks = sorted(tasks, key=lambda task: (
        *group(task), task.due_at or now, task.status != "IN_PROGRESS", str(task.id),
    ))
    selected = []
    previous = None
    while sorted_tasks and len(selected) < limit:
        index = next((i for i, item in enumerate(sorted_tasks)
                      if previous is not None and place(item) is not None
                      and (place(item), group(item)) == previous and group(item) == group(sorted_tasks[0])), 0)
        task = sorted_tasks.pop(index)
        reasons = list(task.reason_codes)
        if task.status == "REWORK":
            reasons.append("REWORK")
        band = deadline_band(task, now)
        if task.due_at is not None:
            reasons.append("OVERDUE" if band == -1 else "DUE_SOON" if band <= 1 else "EARLIEST_DEADLINE")
        if task.priority == "URGENT":
            reasons.append("URGENT")
        elif task.priority == "HIGH":
            reasons.append("HIGH_PRIORITY")
        if place(task) is not None and (place(task), group(task)) == previous:
            reasons.append("SAME_AREA")
        if task.status == "IN_PROGRESS":
            reasons.append("IN_PROGRESS")
        selected.append(task.model_copy(update={"reason_codes": reasons or ["READY"]}))
        previous = (place(task), group(task))
    return selected


def build_recommended_queue(session, context, role, now, limit):
    context.assert_role(role)
    site_id = context.assert_active_site()
    loaders = {"technician": technical_tasks, "cleaning": cleaning_tasks, "security": patrol_tasks}
    tasks = loaders[role](session, context, now)
    if role != "technician":
        tasks.extend(routed_requests(session, context, role, now))
    items = order_tasks(tasks, now, limit)
    buildings = dict(session.execute(select(Building.id, Building.name).where(
        Building.site_id == site_id, Building.id.in_([task.building_id for task in items]),
    )).all()) if items else {}
    for item in items:
        item.building = buildings.get(item.building_id)
    return RecommendedQueue(role=role, as_of=now, total=len(tasks), items=items)
