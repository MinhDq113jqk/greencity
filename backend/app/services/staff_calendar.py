from datetime import date, datetime, time, timedelta, timezone
from uuid import UUID

from sqlalchemy import or_, select

from app.models.building import Building
from app.models.maintenance import MaintenanceOccurrence
from app.models.operational_control import OperationsRecord, StaffCalendarEntry
from app.models.operations import CleaningRoute, CleaningShift, CleaningTask, SecurityShift
from app.models.platform import AuditEvent
from app.models.service import ServiceRequest, ServiceRequestAppointment, WorkOrder
from app.models.unit import Unit
from app.services.resident_portal import staff_conditions
from app.services.sad_completion import sla_deadline

WORKFORCE = ('admin', 'director', 'cskh', 'accountant', 'technical_lead', 'technician', 'cleaning', 'security')
CALENDAR_ZONE = timezone(timedelta(hours=7))


def personal_conditions(context):
    return (*context.scope_conditions(StaffCalendarEntry), StaffCalendarEntry.account_id == context.account_id)


def _calendar_timestamp(value):
    parsed = datetime.fromisoformat(value)
    return parsed if parsed.utcoffset() is not None else parsed.replace(tzinfo=CALENDAR_ZONE)


def staff_calendar(session, context, day: date):
    start = datetime.combine(day, time.min, CALENDAR_ZONE)
    end = start + timedelta(days=7)

    def scoped(model):
        return (*context.scope_conditions(model), *staff_conditions(context, model, WORKFORCE))

    def overlaps(starts_at, ends_at):
        return starts_at < end, ends_at > start

    items = []
    backlog = []

    def schedule(row, kind, title, starts_at, ends_at=None, extra=None):
        if starts_at < end and (ends_at > start if ends_at is not None else starts_at >= start):
            entry = {
                "id": row.id, "kind": kind, "title": title, "status": row.status,
                "starts_at": starts_at, "ends_at": ends_at, "version": row.version if kind == "PERSONAL" else None,
            }
            if extra:
                entry.update(extra)
            items.append(entry)

    def pending_work(row, kind, title, due_at=None, waiting=False, extra=None):
        entry = {
            "id": row.id, "kind": kind, "title": title,
            "status": "WAITING_ACK" if waiting else row.status, "due_at": due_at,
        }
        if extra:
            entry.update(extra)
        backlog.append(entry)

    personal = session.scalars(select(StaffCalendarEntry).where(
        *personal_conditions(context), StaffCalendarEntry.status == "PLANNED",
        *overlaps(StaffCalendarEntry.starts_at, StaffCalendarEntry.ends_at),
    ))
    for row in personal:
        schedule(row, "PERSONAL", row.title, row.starts_at, row.ends_at)

    operations = select(OperationsRecord).where(*scoped(OperationsRecord))
    profiles = {str(identifier) for identifier in session.scalars(operations.with_only_columns(
        OperationsRecord.id,
    ).where(OperationsRecord.kind == "STAFF", OperationsRecord.status == "APPROVED",
            OperationsRecord.data["account_id"].as_string() == str(context.account_id)))}

    active_rosters = set()
    if profiles:
        rosters = session.scalars(operations.where(
            OperationsRecord.kind == "ROSTER", OperationsRecord.data["staff_id"].as_string().in_(profiles),
            OperationsRecord.status.in_(("APPROVED", "IN_PROGRESS", "COMPLETED")),
        ))
        for roster in rosters:
            schedule(roster, "ROSTER", roster.data["task"], _calendar_timestamp(roster.data["starts_at"]),
                     _calendar_timestamp(roster.data["ends_at"]))
            if roster.status != "COMPLETED":
                active_rosters.add(str(roster.id))
        for training in session.scalars(operations.where(
            OperationsRecord.kind == "TRAINING", OperationsRecord.status.in_(("APPROVED", "COMPLETED")),
        )):
            if profiles.intersection(training.data["staff_ids"]):
                schedule(training, "TRAINING", training.title, _calendar_timestamp(training.data["scheduled_at"]))

    assigned = {"WORK_ORDER": set(), "CLEANING": set(), "SECURITY": set()}
    if active_rosters:
        for data in session.scalars(operations.with_only_columns(OperationsRecord.data).where(
            OperationsRecord.kind == "WORK_ASSIGNMENT", OperationsRecord.status == "APPROVED",
            OperationsRecord.data["roster_id"].as_string().in_(active_rosters),
        )):
            assigned[data["target_type"]].add(UUID(data["target_id"]))

    def ownership(model, kind):
        return or_(model.assigned_to_id == context.account_id, model.id.in_(assigned[kind]))

    work_orders = session.execute(select(
        WorkOrder, MaintenanceOccurrence.due_at, ServiceRequest, Building.name, Unit.unit_number,
    ).join(
        Building, (Building.id == WorkOrder.building_id) & (Building.site_id == WorkOrder.site_id),
    ).outerjoin(
        MaintenanceOccurrence, MaintenanceOccurrence.id == WorkOrder.maintenance_occurrence_id,
    ).outerjoin(
        ServiceRequest, (ServiceRequest.id == WorkOrder.service_request_id)
        & (ServiceRequest.building_id == WorkOrder.building_id) & (ServiceRequest.site_id == WorkOrder.site_id),
    ).outerjoin(
        Unit, (Unit.id == ServiceRequest.unit_id) & (Unit.building_id == WorkOrder.building_id),
    ).where(*scoped(WorkOrder), ownership(WorkOrder, "WORK_ORDER"),
            WorkOrder.status.not_in(("COMPLETED", "CLOSED", "CANCELLED"))).order_by(
        WorkOrder.updated_at.desc(), WorkOrder.id,
    )).all()
    in_progress_ids = [row.id for row, *_ in work_orders if row.status == "IN_PROGRESS"]
    rework_ids = set(session.scalars(select(AuditEvent.resource_id).where(
        AuditEvent.resource_type == "WorkOrder",
        AuditEvent.resource_id.in_(in_progress_ids),
        AuditEvent.tenant_id == context.tenant_id,
        AuditEvent.site_id == context.assert_active_site(),
        AuditEvent.event_type.in_(("WorkOrderReworkRequested", "WorkOrderReopened")),
    ))) if in_progress_ids else set()
    owned_work_order_ids = set()
    order_by_request = {}
    for row, due, request, building_name, unit_number in work_orders:
        owned_work_order_ids.add(row.id)
        if row.service_request_id and row.service_request_id not in order_by_request:
            order_by_request[row.service_request_id] = row.id
        pending_work(
            row, "WORK_ORDER", row.title, sla_deadline(request) if request else due,
            row.id in assigned["WORK_ORDER"],
            extra={
                "code": row.code,
                "building_id": row.building_id,
                "building_name": building_name,
                "unit_number": unit_number,
                "priority": request.priority if request else None,
                "needs_rework": row.id in rework_ids,
                "is_maintenance": row.maintenance_occurrence_id is not None,
            },
        )

    shifts = session.scalars(select(SecurityShift).where(
        *scoped(SecurityShift), ownership(SecurityShift, "SECURITY"), SecurityShift.status != "CANCELLED",
        *overlaps(SecurityShift.scheduled_start_at, SecurityShift.scheduled_end_at),
    ))
    for shift in shifts:
        schedule(shift, "SECURITY", "Ca trực an ninh", shift.scheduled_start_at, shift.scheduled_end_at)

    cleaning_shifts = session.execute(select(CleaningShift, CleaningRoute.name).join(
        CleaningRoute, CleaningRoute.id == CleaningShift.route_id,
    ).join(CleaningTask, CleaningTask.shift_id == CleaningShift.id).where(
        *scoped(CleaningShift), ownership(CleaningTask, "CLEANING"), CleaningShift.status != "CANCELLED",
        CleaningTask.status != "CANCELLED", *overlaps(CleaningShift.scheduled_start_at, CleaningShift.scheduled_end_at),
    )).unique()
    for shift, route in cleaning_shifts:
        schedule(shift, "CLEANING", route, shift.scheduled_start_at, shift.scheduled_end_at)

    appointments = session.execute(select(ServiceRequestAppointment, ServiceRequest, Unit).join(
        ServiceRequest,
        (ServiceRequest.id == ServiceRequestAppointment.service_request_id)
        & (ServiceRequest.tenant_id == ServiceRequestAppointment.tenant_id)
        & (ServiceRequest.site_id == ServiceRequestAppointment.site_id),
    ).join(
        Unit,
        (Unit.id == ServiceRequestAppointment.unit_id)
        & (Unit.building_id == ServiceRequestAppointment.building_id),
    ).where(
        *context.scope_conditions(ServiceRequestAppointment),
        ServiceRequestAppointment.assigned_staff_id == context.account_id,
        ServiceRequestAppointment.status.in_(("CONFIRMED", "PROPOSED")),
        *overlaps(ServiceRequestAppointment.starts_at, ServiceRequestAppointment.ends_at),
    )).all()
    for appointment, service_request, unit in appointments:
        linked_order = (
            appointment.work_order_id
            if appointment.work_order_id in owned_work_order_ids
            else order_by_request.get(service_request.id)
        )
        schedule(
            appointment,
            "REPAIR_APPOINTMENT",
            f"Hẹn sửa chữa · Căn {unit.unit_number} · {service_request.code}",
            appointment.starts_at,
            appointment.ends_at,
            extra={
                "service_request_id": service_request.id,
                "work_order_id": linked_order,
                "code": service_request.code,
                "unit_number": unit.unit_number,
            },
        )

    requests = session.scalars(select(ServiceRequest).where(
        *scoped(ServiceRequest), ServiceRequest.owner_account_id == context.account_id,
        ServiceRequest.status.not_in(("CLOSED", "CANCELLED")),
    ))
    for row in requests:
        due = None if row.status == "RESOLVED" else sla_deadline(row)
        pending_work(row, "SERVICE_REQUEST", row.title, due)

    items.sort(key=lambda item: (item["starts_at"], item["title"], item["id"]))
    backlog.sort(key=lambda item: (item["due_at"] or datetime.max.replace(tzinfo=timezone.utc), item["title"], item["id"]))
    return {"day": day, "starts_at": start, "ends_at": end, "items": items, "unscheduled": backlog}
