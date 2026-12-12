import hashlib
from datetime import UTC, date, datetime, time, timedelta, timezone
from uuid import UUID, uuid4

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.core.policy import UserContext, context_for_account, scope_not_found
from app.models.account import Account, AccountRole
from app.models.operational_control import OperationsRecord, StaffCalendarEntry
from app.models.operations import CleaningShift, CleaningTask, SecurityShift
from app.models.platform import AuditEvent, DomainEvent, NotificationReadModel
from app.models.resident_portal import ResidentDelegation
from app.models.service import ServiceRequest, ServiceRequestAppointment, WorkOrder
from app.models.support_chat import SupportChat
from app.models.unit import Unit
from app.schemas.repair_appointments import (
    AppointmentAvailabilityResponse,
    AppointmentBusySlot,
    AppointmentShiftWindow,
    AppointmentStaffCandidate,
    AppointmentTimeSlot,
    AppointmentView,
)
from app.services.outbox import enqueue_notification
from app.services.r2 import audit, emit, require_version, utc_now
from app.services.realtime_events import RealtimeEvent, queue_realtime_event
from app.services.request_routing import NON_TECHNICAL_DEPARTMENTS, can_technical_lead_view_request, extract_routing


VIETNAM_TZ = timezone(timedelta(hours=7))
MIN_APPOINTMENT_MINUTES = 15
MAX_APPOINTMENT_MINUTES = 480
MAX_APPOINTMENT_ADVANCE_DAYS = 90
DEFAULT_SLOT_MINUTES = 60
TRAINING_BLOCK_MINUTES = 60
BLOCKING_APPOINTMENT_STATUSES = ("PROPOSED", "CONFIRMED")
MANAGER_ROLES = frozenset({"director", "cskh", "technical_lead"})
ALL_APPOINTMENT_STAFF_ROLES = frozenset({"director", "cskh", "technical_lead", "technician"})

APPOINTMENT_PROPOSED_NOTICE = "REPAIR_APPOINTMENT_PROPOSED"
APPOINTMENT_UPDATED_NOTICE = "REPAIR_APPOINTMENT_UPDATED"
APPOINTMENT_CANCELLED_NOTICE = "REPAIR_APPOINTMENT_CANCELLED"
APPOINTMENT_REMINDER_RESIDENT_NOTICE = "REPAIR_APPOINTMENT_REMINDER"
RESIDENT_APPOINTMENT_NOTICES = (
    APPOINTMENT_PROPOSED_NOTICE,
    APPOINTMENT_UPDATED_NOTICE,
    APPOINTMENT_CANCELLED_NOTICE,
    APPOINTMENT_REMINDER_RESIDENT_NOTICE,
)

APPOINTMENT_CONFIRMED_STAFF_NOTICE = "REPAIR_APPOINTMENT_CONFIRMED"
APPOINTMENT_RESCHEDULE_STAFF_NOTICE = "REPAIR_APPOINTMENT_RESCHEDULE_REQUESTED"
APPOINTMENT_ASSIGNED_STAFF_NOTICE = "REPAIR_APPOINTMENT_STAFF_ASSIGNED"
APPOINTMENT_CANCELLED_STAFF_NOTICE = "REPAIR_APPOINTMENT_CANCELLED_STAFF"
APPOINTMENT_REMINDER_STAFF_NOTICE = "REPAIR_APPOINTMENT_REMINDER_STAFF"
STAFF_APPOINTMENT_NOTICES = frozenset({
    APPOINTMENT_CONFIRMED_STAFF_NOTICE,
    APPOINTMENT_RESCHEDULE_STAFF_NOTICE,
    APPOINTMENT_ASSIGNED_STAFF_NOTICE,
    APPOINTMENT_CANCELLED_STAFF_NOTICE,
    APPOINTMENT_REMINDER_STAFF_NOTICE,
})

APPOINTMENT_AUDIT_LABELS = {
    "RepairAppointmentProposed": "Đề xuất lịch hẹn sửa chữa tại căn hộ",
    "RepairAppointmentUpdated": "Cập nhật khung giờ hẹn sửa chữa",
    "RepairAppointmentConfirmed": "Cư dân xác nhận lịch hẹn sửa chữa",
    "RepairAppointmentRescheduleRequested": "Cư dân đề nghị đổi giờ sửa chữa",
    "RepairAppointmentCancelled": "Hủy lịch hẹn sửa chữa",
    "RepairAppointmentReminderSent": "Nhắc lịch hẹn sửa chữa sắp tới",
}


def format_vn_window(starts_at: datetime, ends_at: datetime) -> str:
    local_start = starts_at.astimezone(VIETNAM_TZ)
    local_end = ends_at.astimezone(VIETNAM_TZ)
    if local_start.date() == local_end.date():
        return f"{local_start:%H:%M}–{local_end:%H:%M} ngày {local_start:%d/%m/%Y}"
    return f"{local_start:%H:%M %d/%m/%Y} – {local_end:%H:%M %d/%m/%Y}"


def _parse_iso_timestamp(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    return parsed if parsed.utcoffset() is not None else parsed.replace(tzinfo=VIETNAM_TZ)


def _advisory_lock_key(material: str) -> int:
    return int.from_bytes(hashlib.sha256(material.encode("utf-8")).digest()[:8], "big", signed=True)


def lock_appointment_slots(
    session: Session,
    *,
    tenant_id: UUID,
    site_id: UUID,
    staff_ids: set[UUID],
    unit_id: UUID,
) -> None:
    keys = [
        *(f"repair-appt:staff:{tenant_id}:{site_id}:{staff_id}" for staff_id in staff_ids),
        f"repair-appt:unit:{tenant_id}:{site_id}:{unit_id}",
    ]
    for lock_key in sorted({_advisory_lock_key(item) for item in keys}):
        session.execute(select(func.pg_advisory_xact_lock(lock_key)))


def validate_appointment_window(starts_at: datetime, ends_at: datetime, *, now: datetime | None = None) -> tuple[datetime, datetime]:
    if starts_at.tzinfo is None or ends_at.tzinfo is None:
        raise AppError("ERR-APPOINTMENT-TIME", "Khung giờ hẹn phải có múi giờ hợp lệ.", 422)
    start_utc = starts_at.astimezone(UTC)
    end_utc = ends_at.astimezone(UTC)
    if end_utc <= start_utc:
        raise AppError("ERR-APPOINTMENT-TIME", "Giờ kết thúc phải sau giờ bắt đầu.", 422)
    duration_minutes = (end_utc - start_utc).total_seconds() / 60
    if duration_minutes < MIN_APPOINTMENT_MINUTES or duration_minutes > MAX_APPOINTMENT_MINUTES:
        raise AppError(
            "ERR-APPOINTMENT-DURATION",
            "Thời lượng lịch hẹn sửa chữa cần từ 15 phút đến 8 giờ.",
            422,
        )
    reference = now or utc_now()
    if end_utc <= reference:
        raise AppError("ERR-APPOINTMENT-TIME", "Khung giờ hẹn phải ở thời điểm hiện tại hoặc sắp tới.", 422)
    if start_utc > reference + timedelta(days=MAX_APPOINTMENT_ADVANCE_DAYS):
        raise AppError("ERR-APPOINTMENT-TIME", "Chỉ hỗ trợ hẹn lịch trong vòng 90 ngày tới.", 422)
    return start_utc, end_utc


def ensure_appointment_eligible_request(service_request: ServiceRequest, *, require_open: bool = True) -> None:
    if service_request.unit_id is None:
        raise AppError(
            "ERR-APPOINTMENT-UNIT-REQUIRED",
            "Chỉ áp dụng hẹn lịch cho phản ánh sửa chữa cần vào căn hộ.",
            422,
        )
    routing_dept = extract_routing(service_request)["routing_department"]
    if routing_dept in NON_TECHNICAL_DEPARTMENTS:
        raise AppError(
            "ERR-APPOINTMENT-TECHNICAL-ONLY",
            "Tính năng hẹn lịch hiện chỉ áp dụng cho sửa chữa kỹ thuật vào căn hộ.",
            422,
        )
    if service_request.link_type == "DUPLICATE":
        raise AppError("ERR-STATE-TRANSITION", "Phản ánh trùng không hỗ trợ hẹn lịch riêng.", 409)
    if require_open and service_request.status in ("CLOSED", "CANCELLED"):
        raise AppError(
            "ERR-STATE-TRANSITION",
            "Phản ánh đã đóng hoặc đã hủy, không thể cập nhật lịch hẹn.",
            409,
        )


def _active_assigned_work_orders(session: Session, service_request: ServiceRequest) -> list[WorkOrder]:
    return list(session.scalars(select(WorkOrder).where(
        WorkOrder.service_request_id == service_request.id,
        WorkOrder.tenant_id == service_request.tenant_id,
        WorkOrder.site_id == service_request.site_id,
        WorkOrder.building_id == service_request.building_id,
        WorkOrder.status.not_in(("CANCELLED", "CLOSED")),
    ).order_by(WorkOrder.created_at.desc(), WorkOrder.id.desc())).all())


def assert_staff_can_manage_appointment(
    session: Session,
    context: UserContext,
    service_request: ServiceRequest,
    *,
    assigned_staff_id: UUID | None = None,
) -> bool:
    context.assert_active_site()
    context.assert_role(*ALL_APPOINTMENT_STAFF_ROLES)
    if context.matching_grants(frozenset({"director", "cskh"}), service_request.building_id):
        return True
    if context.matching_grants(frozenset({"technical_lead"}), service_request.building_id):
        if can_technical_lead_view_request(session, context, service_request):
            return True
    if "technician" in context.roles:
        assigned_order = session.scalar(select(WorkOrder.id).where(
            WorkOrder.service_request_id == service_request.id,
            WorkOrder.tenant_id == service_request.tenant_id,
            WorkOrder.site_id == service_request.site_id,
            WorkOrder.building_id == service_request.building_id,
            WorkOrder.assigned_to_id == context.account_id,
            WorkOrder.status.not_in(("CANCELLED", "CLOSED")),
        ).limit(1))
        if assigned_order is not None:
            if assigned_staff_id is not None and assigned_staff_id != context.account_id:
                raise AppError(
                    "ERR-FORBIDDEN",
                    "Kỹ thuật viên chỉ có thể hẹn lịch sửa chữa trên lịch cá nhân của chính mình.",
                    403,
                )
            return False
    raise scope_not_found()


def list_appointment_staff_candidates(
    session: Session,
    context: UserContext,
    service_request: ServiceRequest,
) -> list[AppointmentStaffCandidate]:
    active_orders = _active_assigned_work_orders(session, service_request)
    primary_ids = {order.assigned_to_id for order in active_orders if order.assigned_to_id is not None}
    is_manager = bool(
        context.matching_grants(frozenset({"director", "cskh"}), service_request.building_id)
        or (
            context.matching_grants(frozenset({"technical_lead"}), service_request.building_id)
            and can_technical_lead_view_request(session, context, service_request)
        )
    )
    if not is_manager:
        if context.account_id in primary_ids:
            return [AppointmentStaffCandidate(
                id=context.account_id,
                full_name=context.full_name,
                role="technician",
                is_primary_assignee=True,
            )]
        return []

    rows = session.execute(
        select(Account.id, Account.full_name, AccountRole.role)
        .join(AccountRole, AccountRole.account_id == Account.id)
        .where(
            Account.tenant_id == service_request.tenant_id,
            Account.is_active.is_(True),
            Account.person_id.is_(None),
            AccountRole.site_id == service_request.site_id,
            AccountRole.effective_at(),
            or_(
                and_(
                    AccountRole.role == "technician",
                    or_(AccountRole.building_id.is_(None), AccountRole.building_id == service_request.building_id),
                ),
                and_(
                    AccountRole.role == "technical_lead",
                    AccountRole.building_id == service_request.building_id,
                ),
            ),
        )
        .order_by(Account.full_name, Account.id, AccountRole.role)
    ).all()
    seen: dict[UUID, AppointmentStaffCandidate] = {}
    role_priority = {"technician": 0, "technical_lead": 1}
    for account_id, full_name, role in rows:
        existing = seen.get(account_id)
        if existing is None or role_priority.get(role, 9) < role_priority.get(existing.role, 9):
            seen[account_id] = AppointmentStaffCandidate(
                id=account_id,
                full_name=full_name,
                role=role,
                is_primary_assignee=account_id in primary_ids,
            )
    candidates = list(seen.values())
    candidates.sort(key=lambda item: (not item.is_primary_assignee, role_priority.get(item.role, 9), item.full_name, str(item.id)))
    return candidates


def assert_valid_assigned_staff(
    session: Session,
    context: UserContext,
    service_request: ServiceRequest,
    assigned_staff_id: UUID,
) -> AppointmentStaffCandidate:
    candidates = list_appointment_staff_candidates(session, context, service_request)
    for candidate in candidates:
        if candidate.id == assigned_staff_id:
            return candidate
    raise AppError(
        "ERR-APPOINTMENT-STAFF-INVALID",
        "Nhân viên được chọn không thuộc nhóm kỹ thuật phụ trách tòa nhà của phản ánh này.",
        422,
    )


def _staff_schedule_intervals(
    session: Session,
    *,
    tenant_id: UUID,
    site_id: UUID,
    staff_id: UUID,
    window_start: datetime,
    window_end: datetime,
    viewer_account_id: UUID | None = None,
    exclude_appointment_id: UUID | None = None,
) -> tuple[list[AppointmentShiftWindow], list[AppointmentBusySlot]]:
    shifts: list[AppointmentShiftWindow] = []
    busy: list[AppointmentBusySlot] = []
    is_self = viewer_account_id == staff_id

    personal_rows = session.scalars(select(StaffCalendarEntry).where(
        StaffCalendarEntry.tenant_id == tenant_id,
        StaffCalendarEntry.site_id == site_id,
        StaffCalendarEntry.account_id == staff_id,
        StaffCalendarEntry.status == "PLANNED",
        StaffCalendarEntry.starts_at < window_end,
        StaffCalendarEntry.ends_at > window_start,
    )).all()
    for row in personal_rows:
        busy.append(AppointmentBusySlot(
            starts_at=row.starts_at,
            ends_at=row.ends_at,
            kind="PERSONAL",
            label=row.title if is_self else "Lịch cá nhân bận",
        ))

    profile_ids = {
        str(identifier)
        for identifier in session.scalars(select(OperationsRecord.id).where(
            OperationsRecord.tenant_id == tenant_id,
            OperationsRecord.site_id == site_id,
            OperationsRecord.kind == "STAFF",
            OperationsRecord.status == "APPROVED",
            OperationsRecord.data["account_id"].as_string() == str(staff_id),
        )).all()
    }
    if profile_ids:
        roster_rows = session.scalars(select(OperationsRecord).where(
            OperationsRecord.tenant_id == tenant_id,
            OperationsRecord.site_id == site_id,
            OperationsRecord.kind == "ROSTER",
            OperationsRecord.status.in_(("APPROVED", "IN_PROGRESS", "COMPLETED")),
            OperationsRecord.data["staff_id"].as_string().in_(profile_ids),
        )).all()
        for roster in roster_rows:
            roster_start = _parse_iso_timestamp(roster.data["starts_at"])
            roster_end = _parse_iso_timestamp(roster.data["ends_at"])
            if roster_start < window_end and roster_end > window_start:
                shifts.append(AppointmentShiftWindow(
                    starts_at=roster_start,
                    ends_at=roster_end,
                    label=str(roster.data.get("task") or "Ca làm việc"),
                ))

        training_rows = session.scalars(select(OperationsRecord).where(
            OperationsRecord.tenant_id == tenant_id,
            OperationsRecord.site_id == site_id,
            OperationsRecord.kind == "TRAINING",
            OperationsRecord.status.in_(("APPROVED", "COMPLETED")),
        )).all()
        for training in training_rows:
            if profile_ids.intersection(training.data.get("staff_ids") or ()):
                training_start = _parse_iso_timestamp(training.data["scheduled_at"])
                training_end = training_start + timedelta(minutes=TRAINING_BLOCK_MINUTES)
                if training_start < window_end and training_end > window_start:
                    busy.append(AppointmentBusySlot(
                        starts_at=training_start,
                        ends_at=training_end,
                        kind="TRAINING",
                        label=training.title if is_self else "Lịch đào tạo",
                    ))

    security_rows = session.scalars(select(SecurityShift).where(
        SecurityShift.tenant_id == tenant_id,
        SecurityShift.site_id == site_id,
        SecurityShift.assigned_to_id == staff_id,
        SecurityShift.status != "CANCELLED",
        SecurityShift.scheduled_start_at < window_end,
        SecurityShift.scheduled_end_at > window_start,
    )).all()
    for shift in security_rows:
        busy.append(AppointmentBusySlot(
            starts_at=shift.scheduled_start_at,
            ends_at=shift.scheduled_end_at,
            kind="SECURITY",
            label="Ca trực an ninh",
        ))

    cleaning_rows = session.scalars(select(CleaningShift).join(
        CleaningTask, CleaningTask.shift_id == CleaningShift.id,
    ).where(
        CleaningShift.tenant_id == tenant_id,
        CleaningShift.site_id == site_id,
        CleaningTask.assigned_to_id == staff_id,
        CleaningShift.status != "CANCELLED",
        CleaningTask.status != "CANCELLED",
        CleaningShift.scheduled_start_at < window_end,
        CleaningShift.scheduled_end_at > window_start,
    )).unique().all()
    for shift in cleaning_rows:
        busy.append(AppointmentBusySlot(
            starts_at=shift.scheduled_start_at,
            ends_at=shift.scheduled_end_at,
            kind="CLEANING",
            label="Ca vệ sinh",
        ))

    appointment_statement = select(ServiceRequestAppointment).where(
        ServiceRequestAppointment.tenant_id == tenant_id,
        ServiceRequestAppointment.site_id == site_id,
        ServiceRequestAppointment.assigned_staff_id == staff_id,
        ServiceRequestAppointment.status.in_(BLOCKING_APPOINTMENT_STATUSES),
        ServiceRequestAppointment.starts_at < window_end,
        ServiceRequestAppointment.ends_at > window_start,
    )
    if exclude_appointment_id is not None:
        appointment_statement = appointment_statement.where(ServiceRequestAppointment.id != exclude_appointment_id)
    for item in session.scalars(appointment_statement).all():
        busy.append(AppointmentBusySlot(
            starts_at=item.starts_at,
            ends_at=item.ends_at,
            kind="REPAIR_APPOINTMENT",
            label="Đã có lịch hẹn sửa chữa khác",
        ))

    shifts.sort(key=lambda item: (item.starts_at, item.ends_at))
    busy.sort(key=lambda item: (item.starts_at, item.ends_at))
    return shifts, busy


def _unit_busy_intervals(
    session: Session,
    *,
    tenant_id: UUID,
    site_id: UUID,
    unit_id: UUID,
    window_start: datetime,
    window_end: datetime,
    exclude_request_id: UUID,
) -> list[AppointmentBusySlot]:
    rows = session.scalars(select(ServiceRequestAppointment).where(
        ServiceRequestAppointment.tenant_id == tenant_id,
        ServiceRequestAppointment.site_id == site_id,
        ServiceRequestAppointment.unit_id == unit_id,
        ServiceRequestAppointment.service_request_id != exclude_request_id,
        ServiceRequestAppointment.status.in_(BLOCKING_APPOINTMENT_STATUSES),
        ServiceRequestAppointment.starts_at < window_end,
        ServiceRequestAppointment.ends_at > window_start,
    )).all()
    return [
        AppointmentBusySlot(
            starts_at=row.starts_at,
            ends_at=row.ends_at,
            kind="UNIT_APPOINTMENT",
            label="Căn hộ đã có lịch hẹn sửa chữa khác",
        )
        for row in rows
    ]


def assert_no_appointment_conflict(
    session: Session,
    *,
    service_request: ServiceRequest,
    assigned_staff_id: UUID,
    starts_at: datetime,
    ends_at: datetime,
    exclude_appointment_id: UUID | None = None,
) -> None:
    _, staff_busy = _staff_schedule_intervals(
        session,
        tenant_id=service_request.tenant_id,
        site_id=service_request.site_id,
        staff_id=assigned_staff_id,
        window_start=starts_at,
        window_end=ends_at,
        exclude_appointment_id=exclude_appointment_id,
    )
    if staff_busy:
        conflict = staff_busy[0]
        raise AppError(
            "ERR-APPOINTMENT-CONFLICT",
            f"Nhân viên đã có lịch bận ({conflict.label}) trong khung {format_vn_window(conflict.starts_at, conflict.ends_at)}. Vui lòng chọn khung giờ khác.",
            409,
        )
    if service_request.unit_id is not None:
        unit_busy = _unit_busy_intervals(
            session,
            tenant_id=service_request.tenant_id,
            site_id=service_request.site_id,
            unit_id=service_request.unit_id,
            window_start=starts_at,
            window_end=ends_at,
            exclude_request_id=service_request.id,
        )
        if unit_busy:
            conflict = unit_busy[0]
            raise AppError(
                "ERR-APPOINTMENT-UNIT-CONFLICT",
                f"Căn hộ đã có lịch hẹn sửa chữa khác trong khung {format_vn_window(conflict.starts_at, conflict.ends_at)}. Vui lòng chọn khung giờ khác.",
                409,
            )


def _compute_suggested_slots(
    day: date,
    shifts: list[AppointmentShiftWindow],
    busy: list[AppointmentBusySlot],
    *,
    now: datetime,
) -> list[AppointmentTimeSlot]:
    day_start = datetime.combine(day, time.min, VIETNAM_TZ)
    day_end = day_start + timedelta(days=1)
    if shifts:
        windows = [
            (max(item.starts_at.astimezone(VIETNAM_TZ), day_start), min(item.ends_at.astimezone(VIETNAM_TZ), day_end))
            for item in shifts
        ]
        windows = [(start, end) for start, end in windows if end > start]
    else:
        windows = [
            (datetime.combine(day, time(8, 0), VIETNAM_TZ), datetime.combine(day, time(12, 0), VIETNAM_TZ)),
            (datetime.combine(day, time(13, 30), VIETNAM_TZ), datetime.combine(day, time(17, 30), VIETNAM_TZ)),
        ]
    suggestions: list[AppointmentTimeSlot] = []
    step = timedelta(minutes=DEFAULT_SLOT_MINUTES)
    now_utc = now.astimezone(UTC)
    for win_start, win_end in windows:
        cursor = win_start
        while cursor + step <= win_end:
            slot_end = cursor + step
            slot_start_utc = cursor.astimezone(UTC)
            slot_end_utc = slot_end.astimezone(UTC)
            if slot_start_utc >= now_utc:
                clashes = any(
                    item.starts_at.astimezone(UTC) < slot_end_utc and item.ends_at.astimezone(UTC) > slot_start_utc
                    for item in busy
                )
                if not clashes:
                    suggestions.append(AppointmentTimeSlot(starts_at=cursor, ends_at=slot_end))
            cursor = slot_end
    return suggestions


def build_appointment_availability(
    session: Session,
    context: UserContext,
    service_request: ServiceRequest,
    *,
    day: date,
    staff_id: UUID | None = None,
) -> AppointmentAvailabilityResponse:
    ensure_appointment_eligible_request(service_request, require_open=False)
    candidates = list_appointment_staff_candidates(session, context, service_request)
    if not candidates:
        raise AppError("ERR-APPOINTMENT-STAFF-INVALID", "Chưa có nhân sự kỹ thuật khả dụng cho tòa nhà này.", 422)
    selected = None
    if staff_id is not None:
        selected = next((item for item in candidates if item.id == staff_id), None)
        if selected is None:
            raise AppError(
                "ERR-APPOINTMENT-STAFF-INVALID",
                "Nhân viên được chọn không thuộc nhóm kỹ thuật phụ trách tòa nhà của phản ánh này.",
                422,
            )
    else:
        current_appointment = load_request_appointment(session, service_request)
        if current_appointment is not None:
            selected = next((item for item in candidates if item.id == current_appointment.assigned_staff_id), None)
        if selected is None:
            selected = candidates[0]

    day_start = datetime.combine(day, time.min, VIETNAM_TZ)
    day_end = day_start + timedelta(days=1)
    existing = load_request_appointment(session, service_request)
    shifts, staff_busy = _staff_schedule_intervals(
        session,
        tenant_id=service_request.tenant_id,
        site_id=service_request.site_id,
        staff_id=selected.id,
        window_start=day_start,
        window_end=day_end,
        viewer_account_id=context.account_id,
        exclude_appointment_id=existing.id if existing else None,
    )
    unit_busy = _unit_busy_intervals(
        session,
        tenant_id=service_request.tenant_id,
        site_id=service_request.site_id,
        unit_id=service_request.unit_id,
        window_start=day_start,
        window_end=day_end,
        exclude_request_id=service_request.id,
    ) if service_request.unit_id else []
    combined_busy = sorted([*staff_busy, *unit_busy], key=lambda item: (item.starts_at, item.ends_at))
    suggested = _compute_suggested_slots(day, shifts, combined_busy, now=utc_now())
    return AppointmentAvailabilityResponse(
        day=day,
        staff_id=selected.id,
        staff_name=selected.full_name,
        has_roster_shifts=bool(shifts),
        shifts=shifts,
        busy_slots=combined_busy,
        suggested_slots=suggested,
        candidates=candidates,
    )


def load_request_appointment(
    session: Session,
    service_request: ServiceRequest,
    *,
    lock: bool = False,
) -> ServiceRequestAppointment | None:
    statement = select(ServiceRequestAppointment).where(
        ServiceRequestAppointment.service_request_id == service_request.id,
        ServiceRequestAppointment.tenant_id == service_request.tenant_id,
        ServiceRequestAppointment.site_id == service_request.site_id,
        ServiceRequestAppointment.building_id == service_request.building_id,
    )
    if lock:
        statement = statement.with_for_update()
    return session.scalar(statement)


def appointment_views_by_request(
    session: Session,
    tenant_id: UUID,
    site_id: UUID,
    request_ids: list[UUID],
    *,
    include_resident_identity: bool = True,
) -> dict[UUID, AppointmentView]:
    if not request_ids:
        return {}
    rows = session.scalars(select(ServiceRequestAppointment).where(
        ServiceRequestAppointment.tenant_id == tenant_id,
        ServiceRequestAppointment.site_id == site_id,
        ServiceRequestAppointment.service_request_id.in_(request_ids),
    )).all()
    if not rows:
        return {}
    account_ids = {
        identifier
        for row in rows
        for identifier in (row.assigned_staff_id, row.proposed_by_id, row.confirmed_by_id)
        if identifier is not None
    }
    account_rows = session.execute(select(Account.id, Account.full_name, Account.person_id).where(
        Account.tenant_id == tenant_id,
        Account.id.in_(account_ids),
    )).all()
    names = {row.id: (row.full_name, row.person_id is not None) for row in account_rows}
    unit_ids = {row.unit_id for row in rows}
    unit_numbers = dict(session.execute(select(Unit.id, Unit.unit_number).where(Unit.id.in_(unit_ids))).all())

    def display_name(account_id: UUID | None) -> str | None:
        if account_id is None or account_id not in names:
            return None
        full_name, is_resident = names[account_id]
        if is_resident and not include_resident_identity:
            return "Cư dân"
        return full_name

    result: dict[UUID, AppointmentView] = {}
    for row in rows:
        result[row.service_request_id] = AppointmentView(
            id=row.id,
            service_request_id=row.service_request_id,
            unit_id=row.unit_id,
            unit_number=unit_numbers.get(row.unit_id),
            building_id=row.building_id,
            work_order_id=row.work_order_id,
            assigned_staff_id=row.assigned_staff_id,
            assigned_staff_name=display_name(row.assigned_staff_id),
            proposed_by_id=row.proposed_by_id,
            proposed_by_name=display_name(row.proposed_by_id),
            starts_at=row.starts_at,
            ends_at=row.ends_at,
            status=row.status,
            staff_note=row.staff_note,
            resident_requested_starts_at=row.resident_requested_starts_at,
            resident_requested_ends_at=row.resident_requested_ends_at,
            resident_note=row.resident_note,
            confirmed_by_name=display_name(row.confirmed_by_id),
            confirmed_at=row.confirmed_at,
            cancelled_at=row.cancelled_at,
            cancel_reason=row.cancel_reason,
            version=row.version,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )
    return result


def appointment_view_for_request(
    session: Session,
    service_request: ServiceRequest,
    *,
    include_resident_identity: bool = True,
) -> AppointmentView | None:
    return appointment_views_by_request(
        session,
        service_request.tenant_id,
        service_request.site_id,
        [service_request.id],
        include_resident_identity=include_resident_identity,
    ).get(service_request.id)


def _resident_recipients(
    session: Session,
    service_request: ServiceRequest,
    extra_account_ids: set[UUID] | None = None,
) -> list[Account]:
    if service_request.unit_id is None:
        return []
    linked_chat_accounts = set(session.scalars(select(SupportChat.account_id).where(
        SupportChat.linked_service_request_id == service_request.id,
        SupportChat.tenant_id == service_request.tenant_id,
        SupportChat.site_id == service_request.site_id,
        SupportChat.building_id == service_request.building_id,
        SupportChat.unit_id == service_request.unit_id,
    )).all())
    grantor_account_ids = {service_request.owner_account_id, *linked_chat_accounts}
    candidate_ids = {
        identifier
        for identifier in (
            service_request.owner_account_id,
            service_request.created_by_id,
            *linked_chat_accounts,
            *(extra_account_ids or ()),
        )
        if identifier is not None
    }
    today = utc_now().date()
    delegate_person_ids = session.scalars(select(ResidentDelegation.delegate_person_id).where(
        ResidentDelegation.tenant_id == service_request.tenant_id,
        ResidentDelegation.site_id == service_request.site_id,
        ResidentDelegation.unit_id == service_request.unit_id,
        ResidentDelegation.account_id.in_(grantor_account_ids),
        ResidentDelegation.revoked_at.is_(None),
        ResidentDelegation.valid_from <= today,
        ResidentDelegation.valid_to > today,
    )).all()
    if delegate_person_ids:
        delegate_accounts = session.scalars(select(Account.id).where(
            Account.tenant_id == service_request.tenant_id,
            Account.is_active.is_(True),
            Account.person_id.in_(delegate_person_ids),
        )).all()
        candidate_ids.update(delegate_accounts)
    if not candidate_ids:
        return []
    accounts = session.scalars(select(Account).where(
        Account.tenant_id == service_request.tenant_id,
        Account.is_active.is_(True),
        Account.id.in_(candidate_ids),
    )).all()
    recipients: list[Account] = []
    for account in accounts:
        try:
            recipient = context_for_account(session, account, service_request.site_id)
        except AppError:
            continue
        if recipient.resident_person_id is None or service_request.unit_id not in recipient.resident_units_for("requests"):
            continue
        is_owner = account.id in (service_request.owner_account_id, service_request.created_by_id) or account.id in linked_chat_accounts
        is_delegate = any(
            unit_id == service_request.unit_id
            and grantor in grantor_account_ids
            and "requests" in permissions
            for unit_id, grantor, permissions in recipient.resident_delegation_grantors
        )
        if not (is_owner or is_delegate):
            continue
        recipients.append(account)
    return recipients


def _notify_residents(
    session: Session,
    context: UserContext,
    request,
    service_request: ServiceRequest,
    appointment: ServiceRequestAppointment,
    *,
    template_code: str,
    title: str,
    body: str,
) -> None:
    recipients = _resident_recipients(
        session,
        service_request,
        {appointment.confirmed_by_id} if appointment.confirmed_by_id else None,
    )
    snapshot = {
        "title": title,
        "body": body,
        "service_request_id": str(service_request.id),
        "unit_id": str(service_request.unit_id),
        "appointment_id": str(appointment.id),
        "appointment_status": appointment.status,
        "starts_at": appointment.starts_at.isoformat(),
        "ends_at": appointment.ends_at.isoformat(),
    }
    for account in recipients:
        if account.id == context.account_id:
            continue
        enqueue_notification(
            session,
            context,
            request,
            event_type="RepairAppointmentNotification",
            resource_type="ServiceRequest",
            resource_id=service_request.id,
            recipient_account_id=account.id,
            template_code=template_code,
            template_snapshot=snapshot,
        )


def _notify_staff(
    session: Session,
    context: UserContext,
    request,
    service_request: ServiceRequest,
    appointment: ServiceRequestAppointment,
    *,
    recipient_ids: set[UUID],
    template_code: str,
    title: str,
    body: str,
) -> None:
    targets = {identifier for identifier in recipient_ids if identifier is not None and identifier != context.account_id}
    if not targets:
        return
    accounts = session.scalars(select(Account).where(
        Account.tenant_id == service_request.tenant_id,
        Account.is_active.is_(True),
        Account.person_id.is_(None),
        Account.id.in_(targets),
    )).all()
    snapshot = {
        "title": title,
        "body": body,
        "task_id": str(service_request.id),
        "service_request_id": str(service_request.id),
        "code": service_request.code,
        "unit_id": str(service_request.unit_id),
        "appointment_id": str(appointment.id),
        "appointment_status": appointment.status,
        "starts_at": appointment.starts_at.isoformat(),
        "ends_at": appointment.ends_at.isoformat(),
    }
    for account in accounts:
        try:
            recipient = context_for_account(session, account, service_request.site_id)
        except AppError:
            continue
        if not any(role in ALL_APPOINTMENT_STAFF_ROLES for role in recipient.roles):
            continue
        has_building_grant = bool(
            recipient.matching_grants(frozenset({"director", "cskh", "technical_lead"}), service_request.building_id)
            or recipient.matching_grants(frozenset({"technician"}), service_request.building_id)
        )
        if not has_building_grant:
            continue
        enqueue_notification(
            session,
            context,
            request,
            event_type="RepairAppointmentNotification",
            resource_type="ServiceRequest",
            resource_id=service_request.id,
            recipient_account_id=account.id,
            template_code=template_code,
            template_snapshot=snapshot,
        )


def propose_or_update_appointment(
    session: Session,
    context: UserContext,
    request,
    service_request: ServiceRequest,
    *,
    assigned_staff_id: UUID,
    starts_at: datetime,
    ends_at: datetime,
    work_order_id: UUID | None = None,
    note: str | None = None,
    expected_version: int | None = None,
) -> ServiceRequestAppointment:
    ensure_appointment_eligible_request(service_request, require_open=True)
    assert_staff_can_manage_appointment(session, context, service_request, assigned_staff_id=assigned_staff_id)
    assert_valid_assigned_staff(session, context, service_request, assigned_staff_id)
    start_utc, end_utc = validate_appointment_window(starts_at, ends_at)

    resolved_work_order_id = None
    if work_order_id is not None:
        order = session.scalar(select(WorkOrder).where(
            WorkOrder.id == work_order_id,
            WorkOrder.service_request_id == service_request.id,
            WorkOrder.tenant_id == service_request.tenant_id,
            WorkOrder.site_id == service_request.site_id,
            WorkOrder.building_id == service_request.building_id,
            WorkOrder.status != "CANCELLED",
        ))
        if order is None:
            raise scope_not_found()
        resolved_work_order_id = order.id
    else:
        active_orders = _active_assigned_work_orders(session, service_request)
        if active_orders:
            resolved_work_order_id = active_orders[0].id

    existing = load_request_appointment(session, service_request, lock=True)
    lock_staff_ids = {assigned_staff_id}
    if existing is not None:
        lock_staff_ids.add(existing.assigned_staff_id)
    lock_appointment_slots(
        session,
        tenant_id=service_request.tenant_id,
        site_id=service_request.site_id,
        staff_ids=lock_staff_ids,
        unit_id=service_request.unit_id,
    )
    assert_no_appointment_conflict(
        session,
        service_request=service_request,
        assigned_staff_id=assigned_staff_id,
        starts_at=start_utc,
        ends_at=end_utc,
        exclude_appointment_id=existing.id if existing else None,
    )

    clean_note = note.strip() if note else None
    is_update = existing is not None
    if existing is None:
        if expected_version is not None:
            raise AppError("ERR-CONFLICT", "Chưa có lịch hẹn hiện có để đối chiếu phiên bản.", 409)
        appointment = ServiceRequestAppointment(
            tenant_id=service_request.tenant_id,
            site_id=service_request.site_id,
            building_id=service_request.building_id,
            unit_id=service_request.unit_id,
            service_request_id=service_request.id,
            work_order_id=resolved_work_order_id,
            assigned_staff_id=assigned_staff_id,
            proposed_by_id=context.account_id,
            starts_at=start_utc,
            ends_at=end_utc,
            status="PROPOSED",
            staff_note=clean_note,
            updated_by_id=context.account_id,
            version=1,
        )
        session.add(appointment)
        session.flush()
        before = None
        event_type = "RepairAppointmentProposed"
        action = "propose"
        resident_template = APPOINTMENT_PROPOSED_NOTICE
        resident_title = "Đề xuất lịch hẹn sửa chữa"
        resident_body = f"Yêu cầu {service_request.code}: đề xuất vào căn hộ khung {format_vn_window(start_utc, end_utc)}. Vui lòng xác nhận hoặc đề nghị đổi giờ."
    else:
        if expected_version is not None:
            require_version(existing.version, expected_version)
        before = {
            "status": existing.status,
            "starts_at": existing.starts_at.isoformat(),
            "ends_at": existing.ends_at.isoformat(),
            "assigned_staff_id": str(existing.assigned_staff_id),
            "version": existing.version,
        }
        previous_staff_id = existing.assigned_staff_id
        existing.work_order_id = resolved_work_order_id or existing.work_order_id
        existing.assigned_staff_id = assigned_staff_id
        existing.proposed_by_id = context.account_id
        existing.starts_at = start_utc
        existing.ends_at = end_utc
        existing.status = "PROPOSED"
        existing.staff_note = clean_note
        existing.resident_requested_starts_at = None
        existing.resident_requested_ends_at = None
        existing.resident_note = None
        existing.confirmed_by_id = None
        existing.confirmed_at = None
        existing.cancelled_by_id = None
        existing.cancelled_at = None
        existing.cancel_reason = None
        existing.reminder_sent_at = None
        existing.updated_by_id = context.account_id
        existing.version += 1
        appointment = existing
        event_type = "RepairAppointmentUpdated"
        action = "update"
        resident_template = APPOINTMENT_UPDATED_NOTICE
        resident_title = "Lịch hẹn sửa chữa đã thay đổi"
        resident_body = f"Yêu cầu {service_request.code}: khung giờ hẹn mới là {format_vn_window(start_utc, end_utc)}. Vui lòng xác nhận lại."
        if previous_staff_id != assigned_staff_id:
            _notify_staff(
                session,
                context,
                request,
                service_request,
                appointment,
                recipient_ids={previous_staff_id},
                template_code=APPOINTMENT_CANCELLED_STAFF_NOTICE,
                title="Lịch hẹn sửa chữa đã chuyển nhân sự",
                body=f"Yêu cầu {service_request.code}: lịch hẹn khung {format_vn_window(start_utc, end_utc)} đã chuyển cho nhân sự khác.",
            )

    audit(
        session,
        context,
        request,
        event_type=event_type,
        action=action,
        resource_type="ServiceRequest",
        resource_id=service_request.id,
        building_id=service_request.building_id,
        before=before,
        after={
            "appointment_id": str(appointment.id),
            "status": appointment.status,
            "starts_at": appointment.starts_at.isoformat(),
            "ends_at": appointment.ends_at.isoformat(),
            "assigned_staff_id": str(appointment.assigned_staff_id),
            "version": appointment.version,
        },
        reason=clean_note,
    )
    emit(
        session,
        context,
        request,
        event_type=event_type,
        resource_type="ServiceRequest",
        resource_id=service_request.id,
        payload={
            "appointment_id": str(appointment.id),
            "status": appointment.status,
            "starts_at": appointment.starts_at.isoformat(),
            "ends_at": appointment.ends_at.isoformat(),
        },
    )
    _notify_residents(
        session,
        context,
        request,
        service_request,
        appointment,
        template_code=resident_template,
        title=resident_title,
        body=resident_body,
    )
    _notify_staff(
        session,
        context,
        request,
        service_request,
        appointment,
        recipient_ids={assigned_staff_id},
        template_code=APPOINTMENT_ASSIGNED_STAFF_NOTICE,
        title="Lịch hẹn sửa chữa dự kiến đã cập nhật" if is_update else "Có lịch hẹn sửa chữa dự kiến",
        body=f"Yêu cầu {service_request.code}: đề xuất vào căn hộ khung {format_vn_window(start_utc, end_utc)} (chờ cư dân xác nhận).",
    )
    return appointment


def cancel_appointment(
    session: Session,
    context: UserContext,
    request,
    service_request: ServiceRequest,
    *,
    expected_version: int,
    reason: str,
) -> ServiceRequestAppointment:
    ensure_appointment_eligible_request(service_request, require_open=True)
    appointment = load_request_appointment(session, service_request, lock=True)
    if appointment is None:
        raise scope_not_found()
    assert_staff_can_manage_appointment(
        session,
        context,
        service_request,
        assigned_staff_id=appointment.assigned_staff_id,
    )
    require_version(appointment.version, expected_version)
    if appointment.status == "CANCELLED":
        raise AppError("ERR-STATE-TRANSITION", "Lịch hẹn sửa chữa đã được hủy trước đó.", 409)

    before = {
        "status": appointment.status,
        "starts_at": appointment.starts_at.isoformat(),
        "ends_at": appointment.ends_at.isoformat(),
        "version": appointment.version,
    }
    appointment.status = "CANCELLED"
    appointment.cancelled_by_id = context.account_id
    appointment.cancelled_at = utc_now()
    appointment.cancel_reason = reason.strip()
    appointment.confirmed_by_id = None
    appointment.confirmed_at = None
    appointment.reminder_sent_at = None
    appointment.updated_by_id = context.account_id
    appointment.version += 1

    audit(
        session,
        context,
        request,
        event_type="RepairAppointmentCancelled",
        action="cancel",
        resource_type="ServiceRequest",
        resource_id=service_request.id,
        building_id=service_request.building_id,
        before=before,
        after={"appointment_id": str(appointment.id), "status": appointment.status, "version": appointment.version},
        reason=appointment.cancel_reason,
    )
    emit(
        session,
        context,
        request,
        event_type="RepairAppointmentCancelled",
        resource_type="ServiceRequest",
        resource_id=service_request.id,
        payload={"appointment_id": str(appointment.id), "status": appointment.status},
    )
    _notify_residents(
        session,
        context,
        request,
        service_request,
        appointment,
        template_code=APPOINTMENT_CANCELLED_NOTICE,
        title="Lịch hẹn sửa chữa đã hủy",
        body=f"Yêu cầu {service_request.code}: lịch hẹn khung {format_vn_window(appointment.starts_at, appointment.ends_at)} đã hủy. Lý do: {appointment.cancel_reason}",
    )
    _notify_staff(
        session,
        context,
        request,
        service_request,
        appointment,
        recipient_ids={appointment.assigned_staff_id, appointment.proposed_by_id, service_request.owner_account_id},
        template_code=APPOINTMENT_CANCELLED_STAFF_NOTICE,
        title="Lịch hẹn sửa chữa đã hủy",
        body=f"Yêu cầu {service_request.code}: lịch hẹn khung {format_vn_window(appointment.starts_at, appointment.ends_at)} đã hủy.",
    )
    return appointment


def confirm_resident_appointment(
    session: Session,
    context: UserContext,
    request,
    service_request: ServiceRequest,
    *,
    expected_version: int,
    note: str | None = None,
) -> ServiceRequestAppointment:
    ensure_appointment_eligible_request(service_request, require_open=True)
    appointment = load_request_appointment(session, service_request, lock=True)
    if appointment is None:
        raise scope_not_found()
    require_version(appointment.version, expected_version)
    if appointment.status != "PROPOSED":
        raise AppError(
            "ERR-STATE-TRANSITION",
            "Chỉ có thể xác nhận khi Ban quản lý đang đề xuất một khung giờ chờ xác nhận.",
            409,
        )
    validate_appointment_window(appointment.starts_at, appointment.ends_at)

    lock_appointment_slots(
        session,
        tenant_id=service_request.tenant_id,
        site_id=service_request.site_id,
        staff_ids={appointment.assigned_staff_id},
        unit_id=service_request.unit_id,
    )
    assert_no_appointment_conflict(
        session,
        service_request=service_request,
        assigned_staff_id=appointment.assigned_staff_id,
        starts_at=appointment.starts_at,
        ends_at=appointment.ends_at,
        exclude_appointment_id=appointment.id,
    )

    before = {"status": appointment.status, "version": appointment.version}
    clean_note = note.strip() if note else None
    appointment.status = "CONFIRMED"
    appointment.confirmed_by_id = context.account_id
    appointment.confirmed_at = utc_now()
    appointment.reminder_sent_at = None
    appointment.resident_requested_starts_at = None
    appointment.resident_requested_ends_at = None
    if clean_note is not None:
        appointment.resident_note = clean_note
    appointment.updated_by_id = context.account_id
    appointment.version += 1

    audit(
        session,
        context,
        request,
        event_type="RepairAppointmentConfirmed",
        action="confirm",
        resource_type="ServiceRequest",
        resource_id=service_request.id,
        building_id=service_request.building_id,
        before=before,
        after={
            "appointment_id": str(appointment.id),
            "status": appointment.status,
            "starts_at": appointment.starts_at.isoformat(),
            "ends_at": appointment.ends_at.isoformat(),
            "version": appointment.version,
        },
        reason=clean_note,
    )
    emit(
        session,
        context,
        request,
        event_type="RepairAppointmentConfirmed",
        resource_type="ServiceRequest",
        resource_id=service_request.id,
        payload={
            "appointment_id": str(appointment.id),
            "status": appointment.status,
            "starts_at": appointment.starts_at.isoformat(),
            "ends_at": appointment.ends_at.isoformat(),
        },
    )
    _notify_staff(
        session,
        context,
        request,
        service_request,
        appointment,
        recipient_ids={appointment.assigned_staff_id, appointment.proposed_by_id, service_request.owner_account_id},
        template_code=APPOINTMENT_CONFIRMED_STAFF_NOTICE,
        title="Cư dân đã xác nhận lịch hẹn sửa chữa",
        body=f"Yêu cầu {service_request.code}: cư dân đã xác nhận mốc hẹn {format_vn_window(appointment.starts_at, appointment.ends_at)}.",
    )
    return appointment


def request_resident_reschedule(
    session: Session,
    context: UserContext,
    request,
    service_request: ServiceRequest,
    *,
    expected_version: int,
    preferred_starts_at: datetime,
    preferred_ends_at: datetime,
    reason: str,
) -> ServiceRequestAppointment:
    ensure_appointment_eligible_request(service_request, require_open=True)
    appointment = load_request_appointment(session, service_request, lock=True)
    if appointment is None:
        raise scope_not_found()
    require_version(appointment.version, expected_version)
    if appointment.status not in ("PROPOSED", "CONFIRMED", "RESCHEDULE_REQUESTED"):
        raise AppError("ERR-STATE-TRANSITION", "Không thể đề nghị đổi giờ cho lịch hẹn đã hủy.", 409)
    preferred_start_utc, preferred_end_utc = validate_appointment_window(preferred_starts_at, preferred_ends_at)

    before = {
        "status": appointment.status,
        "starts_at": appointment.starts_at.isoformat(),
        "ends_at": appointment.ends_at.isoformat(),
        "version": appointment.version,
    }
    appointment.status = "RESCHEDULE_REQUESTED"
    appointment.resident_requested_starts_at = preferred_start_utc
    appointment.resident_requested_ends_at = preferred_end_utc
    appointment.resident_note = reason.strip()
    appointment.confirmed_by_id = None
    appointment.confirmed_at = None
    appointment.reminder_sent_at = None
    appointment.updated_by_id = context.account_id
    appointment.version += 1

    audit(
        session,
        context,
        request,
        event_type="RepairAppointmentRescheduleRequested",
        action="reschedule",
        resource_type="ServiceRequest",
        resource_id=service_request.id,
        building_id=service_request.building_id,
        before=before,
        after={
            "appointment_id": str(appointment.id),
            "status": appointment.status,
            "resident_requested_starts_at": preferred_start_utc.isoformat(),
            "resident_requested_ends_at": preferred_end_utc.isoformat(),
            "version": appointment.version,
        },
        reason=appointment.resident_note,
    )
    emit(
        session,
        context,
        request,
        event_type="RepairAppointmentRescheduleRequested",
        resource_type="ServiceRequest",
        resource_id=service_request.id,
        payload={
            "appointment_id": str(appointment.id),
            "status": appointment.status,
            "resident_requested_starts_at": preferred_start_utc.isoformat(),
            "resident_requested_ends_at": preferred_end_utc.isoformat(),
        },
    )
    _notify_staff(
        session,
        context,
        request,
        service_request,
        appointment,
        recipient_ids={appointment.assigned_staff_id, appointment.proposed_by_id, service_request.owner_account_id},
        template_code=APPOINTMENT_RESCHEDULE_STAFF_NOTICE,
        title="Cư dân đề nghị đổi giờ sửa chữa",
        body=f"Yêu cầu {service_request.code}: cư dân đề nghị đổi sang {format_vn_window(preferred_start_utc, preferred_end_utc)}. Lý do: {appointment.resident_note}",
    )
    return appointment


def active_repair_appointment_notifications(session: Session, context: UserContext, notifications) -> set[UUID]:
    candidates = [row for row in notifications if row.template_code == APPOINTMENT_RESCHEDULE_STAFF_NOTICE]
    if not candidates:
        return set()
    appointment_ids = set()
    for row in candidates:
        raw = row.template_snapshot.get("appointment_id") if isinstance(row.template_snapshot, dict) else None
        try:
            if raw:
                appointment_ids.add(UUID(str(raw)))
        except (ValueError, TypeError):
            continue
    if not appointment_ids:
        return set()
    active_ids = set(session.scalars(select(ServiceRequestAppointment.id).where(
        *context.scope_conditions(ServiceRequestAppointment),
        ServiceRequestAppointment.id.in_(appointment_ids),
        ServiceRequestAppointment.status == "RESCHEDULE_REQUESTED",
    )).all())
    seen_appointments: set[UUID] = set()
    result: set[UUID] = set()
    for notice in candidates:
        raw = notice.template_snapshot.get("appointment_id") if isinstance(notice.template_snapshot, dict) else None
        try:
            appt_id = UUID(str(raw)) if raw else None
        except (ValueError, TypeError):
            appt_id = None
        if appt_id in active_ids and appt_id not in seen_appointments:
            seen_appointments.add(appt_id)
            result.add(notice.id)
    return result


def _enqueue_reminder_notification(
    session: Session,
    *,
    tenant_id: UUID,
    site_id: UUID,
    actor_account_id: UUID | None,
    correlation_id: UUID,
    resource_id: UUID,
    recipient_account_id: UUID,
    template_code: str,
    template_snapshot: dict,
    created_at: datetime,
    request=None,
) -> None:
    payload = {
        "notification": {
            "recipient_account_id": str(recipient_account_id),
            "template_code": template_code,
            "template_snapshot": template_snapshot,
        },
    }
    event = DomainEvent(
        tenant_id=tenant_id,
        site_id=site_id,
        actor_account_id=actor_account_id,
        event_type="RepairAppointmentReminder",
        resource_type="ServiceRequest",
        resource_id=resource_id,
        correlation_id=correlation_id,
        payload=payload,
        created_at=created_at,
        next_attempt_at=created_at,
    )
    session.add(event)
    session.flush()
    session.add(NotificationReadModel(
        tenant_id=tenant_id,
        site_id=site_id,
        recipient_account_id=recipient_account_id,
        domain_event_id=event.id,
        template_code=template_code,
        template_snapshot=template_snapshot,
        created_at=created_at,
    ))
    queue_realtime_event(
        session,
        request,
        RealtimeEvent(
            kind="notification",
            tenant_id=tenant_id,
            site_id=site_id,
            recipient_account_id=recipient_account_id,
            action=template_code,
        ),
    )


def dispatch_due_appointment_reminders(
    session: Session,
    *,
    now: datetime | None = None,
    lead_minutes: int = 60,
    context: UserContext | None = None,
    request=None,
    limit: int = 100,
) -> int:
    reference = now or utc_now()
    horizon = reference + timedelta(minutes=max(5, int(lead_minutes)))
    conditions = [
        ServiceRequestAppointment.status == "CONFIRMED",
        ServiceRequestAppointment.reminder_sent_at.is_(None),
        ServiceRequestAppointment.starts_at > reference,
        ServiceRequestAppointment.starts_at <= horizon,
        ServiceRequest.status.not_in(("CLOSED", "CANCELLED")),
    ]
    if context is not None:
        conditions.extend(context.scope_conditions(ServiceRequestAppointment))
        if not any(grant.building_id is None and grant.role in {"admin", "director"} for grant in context.role_grants):
            allowed_buildings = {
                grant.building_id
                for grant in context.role_grants
                if grant.building_id is not None and grant.role in {"admin", "director"}
            }
            if not allowed_buildings:
                return 0
            conditions.append(ServiceRequestAppointment.building_id.in_(allowed_buildings))

    rows = session.execute(
        select(ServiceRequestAppointment, ServiceRequest, Unit.unit_number)
        .join(ServiceRequest, ServiceRequest.id == ServiceRequestAppointment.service_request_id)
        .join(Unit, Unit.id == ServiceRequestAppointment.unit_id)
        .where(*conditions)
        .order_by(ServiceRequestAppointment.starts_at, ServiceRequestAppointment.id)
        .limit(limit)
        .with_for_update(of=ServiceRequestAppointment, skip_locked=True)
    ).all()
    if not rows:
        return 0

    try:
        correlation_id = UUID(str(getattr(getattr(request, "state", None), "correlation_id", None)))
    except (TypeError, ValueError):
        correlation_id = uuid4()
    actor_account_id = context.account_id if context is not None else None
    sent_count = 0

    for appointment, service_request, unit_number in rows:
        minutes_left = max(1, int(round((appointment.starts_at - reference).total_seconds() / 60)))
        window_text = format_vn_window(appointment.starts_at, appointment.ends_at)
        appointment.reminder_sent_at = reference
        appointment.version += 1

        resident_snapshot = {
            "title": "Nhắc lịch hẹn sửa chữa sắp tới",
            "body": f"Yêu cầu {service_request.code}: kỹ thuật viên sẽ đến Căn hộ {unit_number} trong khoảng {minutes_left} phút nữa (khung {window_text}).",
            "service_request_id": str(service_request.id),
            "unit_id": str(service_request.unit_id),
            "appointment_id": str(appointment.id),
            "appointment_status": appointment.status,
            "starts_at": appointment.starts_at.isoformat(),
            "ends_at": appointment.ends_at.isoformat(),
        }
        resident_accounts = _resident_recipients(
            session,
            service_request,
            {appointment.confirmed_by_id} if appointment.confirmed_by_id else None,
        )
        notified_residents = 0
        for account in resident_accounts:
            _enqueue_reminder_notification(
                session,
                tenant_id=service_request.tenant_id,
                site_id=service_request.site_id,
                actor_account_id=actor_account_id,
                correlation_id=correlation_id,
                resource_id=service_request.id,
                recipient_account_id=account.id,
                template_code=APPOINTMENT_REMINDER_RESIDENT_NOTICE,
                template_snapshot=resident_snapshot,
                created_at=reference,
                request=request,
            )
            notified_residents += 1

        staff_account = session.scalar(select(Account).where(
            Account.id == appointment.assigned_staff_id,
            Account.tenant_id == service_request.tenant_id,
            Account.is_active.is_(True),
            Account.person_id.is_(None),
        ))
        notified_staff = 0
        if staff_account is not None:
            staff_eligible = False
            try:
                staff_ctx = context_for_account(session, staff_account, service_request.site_id)
                staff_eligible = bool(
                    any(role in ALL_APPOINTMENT_STAFF_ROLES for role in staff_ctx.roles)
                    and (
                        staff_ctx.matching_grants(frozenset({"director", "cskh", "technical_lead"}), service_request.building_id)
                        or staff_ctx.matching_grants(frozenset({"technician"}), service_request.building_id)
                    )
                )
            except AppError:
                staff_eligible = False
            if staff_eligible:
                staff_snapshot = {
                    "title": "Nhắc lịch hẹn sửa chữa sắp tới",
                    "body": f"Yêu cầu {service_request.code} · Căn hộ {unit_number}: lịch hẹn vào căn hộ bắt đầu sau khoảng {minutes_left} phút (khung {window_text}).",
                    "task_id": str(service_request.id),
                    "service_request_id": str(service_request.id),
                    "code": service_request.code,
                    "unit_id": str(service_request.unit_id),
                    "appointment_id": str(appointment.id),
                    "appointment_status": appointment.status,
                    "starts_at": appointment.starts_at.isoformat(),
                    "ends_at": appointment.ends_at.isoformat(),
                }
                _enqueue_reminder_notification(
                    session,
                    tenant_id=service_request.tenant_id,
                    site_id=service_request.site_id,
                    actor_account_id=actor_account_id,
                    correlation_id=correlation_id,
                    resource_id=service_request.id,
                    recipient_account_id=staff_account.id,
                    template_code=APPOINTMENT_REMINDER_STAFF_NOTICE,
                    template_snapshot=staff_snapshot,
                    created_at=reference,
                    request=request,
                )
                notified_staff = 1

        session.add(AuditEvent(
            tenant_id=service_request.tenant_id,
            site_id=service_request.site_id,
            building_id=service_request.building_id,
            actor_account_id=actor_account_id,
            event_type="RepairAppointmentReminderSent",
            action="remind",
            resource_type="ServiceRequest",
            resource_id=service_request.id,
            after_data={
                "appointment_id": str(appointment.id),
                "starts_at": appointment.starts_at.isoformat(),
                "reminder_sent_at": reference.isoformat(),
                "notified_residents": notified_residents,
                "notified_staff": notified_staff,
            },
            correlation_id=correlation_id,
            created_at=reference,
        ))
        sent_count += 1

    return sent_count
