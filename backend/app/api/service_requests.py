from app.services.sad_completion import capture_sla, end_sla_pauses, sla_deadline, sla_is_paused
from app.services.sad_work import next_code, prepare_direct_assignment, work_order_assignment_pending
import hashlib
from datetime import date, timedelta
from pathlib import Path
from typing import Literal, get_args
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from fastapi.responses import FileResponse
from sqlalchemy import ARRAY, Uuid, and_, any_, case, false, func, literal, or_, select, true

from app.core.exceptions import AppError
from app.core.policy import RESIDENT_READ_ROLES, UserContext, get_current_user_context, scope_not_found
from app.core.security import create_token, decode_token
from app.models.account import Account, AccountRole
from app.models.building import Building
from app.models.operational_control import OperationsRecord
from app.models.platform import Attachment, AuditEvent
from app.models.service import (
    CaseRecord,
    CostLine,
    InvoiceItem,
    PendingCharge,
    ServiceCategory,
    ServiceRequest,
    ServiceRequestAppointment,
    WorkOrder,
    WorkOrderChecklistItem,
)
from app.models.site import Site
from app.models.unit import Unit
from app.schemas.r2 import (
    AttachmentView,
    ChargeDecision,
    ChargePost,
    ChecklistItemView,
    ChecklistUpdate,
    CostLineCreate,
    CostLineView,
    DepartmentActionRequest,
    DuplicateLinkCommand,
    DuplicateSuggestions,
    PendingChargeView,
    ReasonCommand,
    RoutingDepartment,
    ServiceRequestClose,
    ServiceRequestAttachmentView,
    ServiceRequestCreate,
    ServiceRequestFormBuilding,
    ServiceRequestFormCategory,
    ServiceRequestFormOptions,
    ServiceRequestFormUnit,
    ServiceRequestListItem,
    ServiceRequestListResponse,
    ServiceRequestStatus,
    ServiceRequestView,
    SignedAttachmentLink,
    SlaRun,
    SlaRunView,
    TriageRequest,
    VersionCommand,
    WorkOrderAccept,
    WorkOrderAssigneeView,
    WorkOrderAssign,
    WorkOrderClose,
    WorkOrderCreate,
    WorkOrderSubmit,
    WorkOrderView,
    WorkflowEventView,
)
from app.services.r2 import (
    ImageEvidenceError,
    MAX_EVIDENCE_BYTES,
    audit,
    complete_maintenance,
    emit,
    idempotency_replay,
    lock_idempotency_key,
    lock_work_order_and_request,
    recalculate_request_state,
    remember_idempotency,
    reopen_service_request,
    require_version,
    reverse_posted_charges,
    scoped_service_request,
    scoped_work_order,
    utc_now,
    validate_image_evidence,
)
from app.services.private_storage import verified_private_path, write_private_bytes
from app.services.cleaning_request_evidence import cleaning_request_photos
from app.services.request_attention import request_attention_rows
from app.services.request_routing import (
    DEPARTMENT_EXECUTION_ROLES,
    NON_TECHNICAL_DEPARTMENTS,
    ROUTING_DEPARTMENTS,
    can_technical_lead_view_request,
    compatible_duplicate_routes,
    department_staff_request_condition,
    extract_routing,
    has_work_order_expr,
    reset_routed_result,
    routing_department_expr,
    technical_lead_request_condition,
)
from app.services.request_triage_vision import IMAGE_FORMATS, category_scope
from app.services.evidence_photo_quality import PhotoAssessment, assess_evidence_photo, evidence_photo_snapshot
from app.services.request_duplicates import (
    OPEN_REQUEST_STATES, can_mark_as_duplicate, has_duplicate_children, ranked_suggestions,
)
from app.services.resident_request_followup import (
    REDISPATCH_NOTICE, RECHECK_EVENT, RESULT_NOTICE, ensure_no_pending_recheck, notify_request_followup, open_request_complaints,
    published_request_result, resident_recheck_view, result_photo, work_order_recheck_source,
)
from app.services.work_order_inbox import (
    OFFER,
    REWORK,
    notify_reviewers,
    notify_technical_work,
    work_order_offer_fields,
    work_order_offer_fields_batch,
)
from app.services.work_order_dispatch import (
    add_dispatch_recommendations, dispatch_decision_evidence, dispatch_metrics, displayed_recommendations,
    make_dispatch_preview, work_deadline, work_order_context_query,
)
from app.schemas.repair_appointments import (
    AppointmentAvailabilityResponse,
    AppointmentCancelInput,
    AppointmentProposeInput,
    AppointmentView,
)
from app.services.repair_appointments import (
    APPOINTMENT_AUDIT_LABELS,
    appointment_view_for_request,
    appointment_views_by_request,
    assert_staff_can_manage_appointment,
    build_appointment_availability,
    cancel_appointment,
    propose_or_update_appointment,
)
from app.services.work_order_skills import SKILL_SNAPSHOT, SKILL_SOURCE, current_work_order_skill, work_order_skill_fields

router = APIRouter(tags=["R2 service and work orders"])

REQUEST_SITE_WIDE_ROLES = frozenset({"director"})
REQUEST_BUILDING_ROLES = frozenset({"cskh", "technical_lead"})
REQUEST_DEPARTMENT_ROLES = frozenset({"cleaning", "security"})
REQUEST_LIST_ROLES = REQUEST_SITE_WIDE_ROLES | REQUEST_BUILDING_ROLES | REQUEST_DEPARTMENT_ROLES | {"technician"}

WORKFLOW_AUDIT_EVENT_LABELS = {
    "ResidentServiceRequestCreated": "Cư dân gửi yêu cầu dịch vụ",
    "ServiceRequestCreated": "Tiếp nhận và tạo yêu cầu dịch vụ",
    "ResidentServiceRequestUpdated": "Cư dân cập nhật thông tin yêu cầu",
    "ServiceRequestTriaged": "CSKH hoàn tất tiếp nhận và phân loại",
    "ServiceRequestDuplicateLinkChanged": "Cập nhật liên kết phản ánh trùng",
    "ServiceRequestDepartmentStarted": "Bộ phận phụ trách bắt đầu xử lý",
    "ServiceRequestDirectResolved": "CSKH hoàn tất xử lý trực tiếp",
    "ServiceRequestDepartmentResolved": "Bộ phận phụ trách gửi kết quả xử lý",
    "ServiceRequestDepartmentReworkRequested": "CSKH yêu cầu bộ phận xử lý lại",
    "WorkOrderCreated": "Lập phiếu giao việc kỹ thuật",
    "WorkOrderAssigned": "Trưởng kỹ thuật phân công xử lý",
    "WorkOrderStarted": "Kỹ thuật viên bắt đầu xử lý",
    "WorkOrderSubmitted": "Kỹ thuật viên gửi kết quả nghiệm thu",
    "WorkOrderCompleted": "Hoàn tất nghiệm thu phiếu công việc",
    "WorkOrderReworkRequested": "Yêu cầu làm lại phiếu công việc",
    "WorkOrderCancelled": "Hủy phiếu công việc",
    "WorkOrderReopened": "Mở lại phiếu công việc",
    "WorkOrderClosed": "Đóng phiếu công việc",
    "ServiceRequestClosed": "Công bố kết quả và đóng yêu cầu",
    **APPOINTMENT_AUDIT_LABELS,
}
WORKFLOW_SAFE_REASON_EVENTS = frozenset({
    "WorkOrderReworkRequested",
    "WorkOrderCancelled",
    "WorkOrderReopened",
    "ServiceRequestDuplicateLinkChanged",
    "ServiceRequestDepartmentReworkRequested",
    "RepairAppointmentProposed",
    "RepairAppointmentUpdated",
    "RepairAppointmentRescheduleRequested",
    "RepairAppointmentCancelled",
})
WORK_ORDER_PRIORITY_RANK = {
    "ON_HOLD": 0,
    "IN_PROGRESS": 1,
    "ASSIGNED": 2,
    "DRAFT": 3,
    "WAITING_ACCEPTANCE": 4,
    "COMPLETED": 5,
    "CLOSED": 6,
    "CANCELLED": 7,
}


def _can_read_resident_identity(context: UserContext) -> bool:
    return bool(set(context.roles) & RESIDENT_READ_ROLES)


def _account_directory(session, tenant_id: UUID, account_ids) -> dict[UUID, tuple[str, bool]]:
    ids = {account_id for account_id in account_ids if account_id is not None}
    if not ids:
        return {}
    rows = session.execute(select(Account.id, Account.full_name, Account.person_id).where(
        Account.tenant_id == tenant_id,
        Account.id.in_(ids),
    )).all()
    return {row.id: (row.full_name, row.person_id is not None) for row in rows}


def _visible_owner_name(record: ServiceRequest, directory: dict[UUID, tuple[str, bool]]) -> str | None:
    entry = directory.get(record.owner_account_id)
    if entry is None:
        return None
    full_name, is_resident = entry
    if record.status == "NEW" and record.owner_account_id == record.created_by_id and is_resident:
        return None
    return full_name


def _visible_creator_name(
    record: ServiceRequest,
    directory: dict[UUID, tuple[str, bool]],
    can_read_resident: bool,
) -> str | None:
    entry = directory.get(record.created_by_id)
    if entry is None:
        return None
    full_name, is_resident = entry
    if is_resident and not can_read_resident:
        return None
    return full_name


def _request_workflow_events(session, context: UserContext, record: ServiceRequest) -> list[WorkflowEventView]:
    wo_statement = select(WorkOrder.id).where(
        WorkOrder.service_request_id == record.id,
        *context.scope_conditions(WorkOrder),
        WorkOrder.building_id == record.building_id,
    )
    if "technician" in context.roles and not set(context.roles).intersection(
        REQUEST_SITE_WIDE_ROLES | REQUEST_BUILDING_ROLES,
    ):
        wo_statement = wo_statement.where(WorkOrder.assigned_to_id == context.account_id)
    wo_ids = session.scalars(wo_statement).all()
    resource_match = (AuditEvent.resource_type == "ServiceRequest") & (AuditEvent.resource_id == record.id)
    if wo_ids:
        resource_match = or_(
            resource_match,
            (AuditEvent.resource_type == "WorkOrder") & (AuditEvent.resource_id.in_(wo_ids)),
        )
    events = session.scalars(select(AuditEvent).where(
        *context.scope_conditions(AuditEvent),
        AuditEvent.event_type.in_(WORKFLOW_AUDIT_EVENT_LABELS),
        resource_match,
    ).order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc()).limit(20)).all()
    if not events:
        return []
    directory = _account_directory(session, record.tenant_id, [event.actor_account_id for event in events])
    can_read_resident = _can_read_resident_identity(context)
    result: list[WorkflowEventView] = []
    for event in events:
        actor_name = None
        if event.actor_account_id in directory:
            full_name, is_resident = directory[event.actor_account_id]
            if (is_resident or event.event_type.startswith("Resident")) and not can_read_resident:
                actor_name = "Cư dân"
            else:
                actor_name = full_name
        result.append(WorkflowEventView(
            id=event.id,
            event_type=event.event_type,
            action=event.action,
            resource_type=event.resource_type,
            actor_name=actor_name,
            summary=WORKFLOW_AUDIT_EVENT_LABELS[event.event_type],
            reason=event.reason if event.event_type in WORKFLOW_SAFE_REASON_EVENTS else None,
            created_at=event.created_at,
        ))
    return result


def _request_view(
    record: ServiceRequest,
    category: ServiceCategory | None = None,
    *,
    owner_name: str | None = None,
    created_by_name: str | None = None,
    building_name: str | None = None,
    unit_number: str | None = None,
    workflow_events: list[WorkflowEventView] | None = None,
) -> ServiceRequestView:
    return ServiceRequestView(
        id=record.id,
        code=record.code,
        tenant_id=record.tenant_id,
        site_id=record.site_id,
        building_id=record.building_id,
        unit_id=record.unit_id,
        category_id=record.category_id,
        category_code=category.code if category else None,
        category_name=category.name if category else None,
        linked_request_id=record.linked_request_id,
        link_type=record.link_type,
        link_reason=record.link_reason,
        title=record.title,
        description=record.description,
        priority=record.priority,
        status=record.status,
        created_at=record.created_at,
        sla_started_at=record.sla_started_at,
        sla_duration_minutes=record.sla_duration_minutes,
        sla_deadline=sla_deadline(record),
        sla_breached_at=record.sla_breached_at,
        sla_paused=sla_is_paused(record),
        owner_account_id=record.owner_account_id,
        owner_name=owner_name,
        created_by_name=created_by_name,
        building_name=building_name,
        unit_number=unit_number,
        resolved_at=record.resolved_at,
        closed_at=record.closed_at,
        csat_score=record.csat_score,
        version=record.version,
        workflow_events=workflow_events or [],
        **extract_routing(record),
    )


def _request_list_visibility(context: UserContext):
    context.assert_role(*REQUEST_LIST_ROLES)
    conditions = []
    for grant in context.role_grants:
        if grant.role in REQUEST_SITE_WIDE_ROLES:
            if grant.building_id is None:
                conditions.append(true())
            else:
                conditions.append(ServiceRequest.building_id == grant.building_id)
        elif grant.role == "cskh" and grant.building_id is not None:
            conditions.append(ServiceRequest.building_id == grant.building_id)
        elif grant.role == "technical_lead" and grant.building_id is not None:
            conditions.append(technical_lead_request_condition(context, grant.building_id))
        elif grant.role == "cleaning":
            conditions.append(department_staff_request_condition(grant.building_id, "CLEANING"))
        elif grant.role == "security" and grant.building_id is not None:
            conditions.append(department_staff_request_condition(grant.building_id, "SECURITY"))
    if "technician" in context.roles:
        department = routing_department_expr()
        conditions.append(or_(department.is_(None), department.not_in(NON_TECHNICAL_DEPARTMENTS)) & select(WorkOrder.id).where(
            WorkOrder.service_request_id == ServiceRequest.id,
            WorkOrder.tenant_id == ServiceRequest.tenant_id,
            WorkOrder.site_id == ServiceRequest.site_id,
            WorkOrder.building_id == ServiceRequest.building_id,
            WorkOrder.assigned_to_id == context.account_id,
        ).exists())
    return or_(*conditions) if conditions else false()


def _work_order_location(session, record: WorkOrder) -> dict:
    appointment = ServiceRequestAppointment
    details = session.execute(select(
        Building.name.label("building_name"), Unit.unit_number, ServiceRequest.priority,
        appointment.status.label("repair_appointment_status"),
        appointment.starts_at.label("repair_appointment_starts_at"),
        appointment.ends_at.label("repair_appointment_ends_at"),
    ).select_from(Building).join(Site, Site.id == Building.site_id).outerjoin(ServiceRequest, and_(
        ServiceRequest.id == record.service_request_id, ServiceRequest.tenant_id == Site.tenant_id,
        ServiceRequest.site_id == Building.site_id, ServiceRequest.building_id == Building.id,
    )).outerjoin(Unit, and_(
        Unit.id == ServiceRequest.unit_id, Unit.building_id == Building.id,
    )).outerjoin(appointment, and_(
        appointment.service_request_id == ServiceRequest.id, appointment.unit_id == Unit.id,
        appointment.tenant_id == Site.tenant_id, appointment.site_id == Building.site_id,
        appointment.building_id == Building.id, appointment.assigned_staff_id == record.assigned_to_id,
        or_(appointment.work_order_id.is_(None), appointment.work_order_id == record.id),
        appointment.status.in_(("PROPOSED", "CONFIRMED")),
    )).where(Building.id == record.building_id, Site.tenant_id == record.tenant_id,
             Building.site_id == record.site_id)).mappings().one_or_none()
    return dict(details or {})


def _work_order_view(session, record: WorkOrder) -> WorkOrderView:
    recheck_source = work_order_recheck_source(session, record) if record.service_request_id else {}
    checklist = session.scalars(select(WorkOrderChecklistItem).where(
        WorkOrderChecklistItem.work_order_id == record.id,
    ).order_by(WorkOrderChecklistItem.position)).all()
    evidence_count = session.scalar(select(func.count(Attachment.id)).where(
        Attachment.work_order_id == record.id,
        Attachment.is_quarantined.is_(False),
        Attachment.mime_type.in_(("image/png", "image/jpeg")),
    )) or 0
    rework = session.execute(select(AuditEvent.event_type, AuditEvent.reason).where(
        AuditEvent.resource_type == "WorkOrder", AuditEvent.resource_id == record.id,
        AuditEvent.tenant_id == record.tenant_id, AuditEvent.site_id == record.site_id,
        AuditEvent.event_type.in_(("WorkOrderReworkRequested", "WorkOrderReopened")),
    ).order_by(AuditEvent.after_data["version"].as_integer().desc().nulls_last(),
               AuditEvent.created_at.desc(), AuditEvent.id.desc()).limit(1)).first() if record.status == "IN_PROGRESS" else None
    names = _account_directory(session, record.tenant_id, (record.assigned_to_id, record.accepted_by_id))
    return WorkOrderView(
        **_work_order_location(session, record),
        id=record.id,
        code=record.code,
        tenant_id=record.tenant_id,
        site_id=record.site_id,
        building_id=record.building_id,
        service_request_id=record.service_request_id,
        maintenance_occurrence_id=record.maintenance_occurrence_id,
        asset_id=record.asset_id,
        asset_snapshot=record.asset_snapshot,
        title=record.title,
        description=record.description,
        status=record.status,
        assigned_to_id=record.assigned_to_id,
        assigned_to_name=names[record.assigned_to_id][0] if record.assigned_to_id in names else None,
        accepted_by_name=names[record.accepted_by_id][0] if record.accepted_by_id in names else None,
        **work_order_offer_fields(session, record, utc_now()),
        **work_order_skill_fields(session, record),
        acceptance_mode=record.acceptance_mode,
        acceptance_reason=record.acceptance_reason,
        acceptance_evidence_id=record.acceptance_evidence_id,
        result_summary=record.result_summary,
        rework_reason=rework.reason if rework and rework.event_type == "WorkOrderReworkRequested" else None,
        created_at=record.created_at,
        updated_at=record.updated_at,
        completed_at=record.completed_at,
        closed_at=record.closed_at,
        version=record.version,
        checklist=[ChecklistItemView.model_validate(item) for item in checklist],
        evidence_count=evidence_count,
        resident_recheck_photo_id=recheck_source.get('resident_recheck_photo_id'),
        resident_recheck_id=recheck_source.get('resident_recheck_id'),
        cancelled_reason=record.cancelled_reason,
    )


def _assert_request_view(session, context: UserContext, record: ServiceRequest) -> None:
    context.assert_active_site()
    context.assert_role(*REQUEST_LIST_ROLES)
    if context.matching_grants(frozenset({"director", "cskh"}), record.building_id):
        return
    if context.matching_grants(frozenset({"technical_lead"}), record.building_id):
        if can_technical_lead_view_request(session, context, record):
            return
    routing_dept = extract_routing(record)["routing_department"]
    if routing_dept == "CLEANING" and context.matching_grants(frozenset({"cleaning"}), record.building_id):
        return
    if routing_dept == "SECURITY" and context.matching_grants(frozenset({"security"}), record.building_id):
        return
    if "technician" in context.roles and routing_dept not in NON_TECHNICAL_DEPARTMENTS:
        assigned = session.scalar(select(WorkOrder.id).where(
            WorkOrder.service_request_id == record.id,
            WorkOrder.assigned_to_id == context.account_id,
        ).limit(1))
        if assigned is not None:
            return
    raise scope_not_found()


def _assert_work_order_view(context: UserContext, record: WorkOrder) -> None:
    if "technician" in context.roles and record.assigned_to_id == context.account_id:
        return
    allowed_managers = ("director", "technical_lead") if record.service_request_id is None else ("director", "cskh", "technical_lead")
    if "technician" in context.roles and not set(context.roles).intersection(allowed_managers):
        raise scope_not_found()
    context.assert_building_role(record.building_id, *allowed_managers)


def _assert_technician(record: WorkOrder, context: UserContext) -> None:
    context.assert_role("technician")
    if record.assigned_to_id != context.account_id:
        raise scope_not_found()


def _load_attachment(session, context: UserContext, attachment_id: UUID, work_order_id: UUID | None = None) -> Attachment:
    statement = select(Attachment).where(
        Attachment.id == attachment_id,
        *context.scope_conditions(Attachment),
        Attachment.is_quarantined.is_(False),
    )
    if work_order_id is not None:
        statement = statement.where(Attachment.work_order_id == work_order_id)
    attachment = session.scalar(statement)
    if attachment is None:
        raise scope_not_found()
    return attachment


def _authorized_attachment(session, context: UserContext, attachment_id: UUID) -> tuple[Attachment, WorkOrder]:
    attachment = session.scalar(select(Attachment).where(
        Attachment.id == attachment_id,
        *context.scope_conditions(Attachment),
    ))
    if attachment is None:
        raise scope_not_found()
    # Other attachment parents have their own download routes and scope checks.
    if attachment.work_order_id is None:
        raise scope_not_found()
    work_order = scoped_work_order(session, context, attachment.work_order_id)
    _assert_work_order_view(context, work_order)
    if attachment.is_quarantined:
        raise AppError("ERR-FILE-QUARANTINED", "Tệp không an toàn và đã bị chặn.", 423)
    return attachment, work_order


def _assert_signed_attachment_token(
    request: Request,
    token: str,
    attachment: Attachment,
    work_order: WorkOrder,
    context: UserContext,
) -> None:
    claims = decode_token(
        token,
        request.app.state.settings.auth_secret(),
        expired_code="ERR-LINK-EXPIRED",
        expired_message="Liên kết đã hết hạn. Tải lại trang.",
        expired_status=410,
    )
    expected = {
        "purpose": "attachment-download",
        "sub": str(context.account_id),
        "tenant_id": str(context.tenant_id),
        "active_site_id": str(context.assert_active_site()),
        "building_id": str(work_order.building_id),
        "attachment_id": str(attachment.id),
    }
    if any(claims.get(key) != value for key, value in expected.items()):
        raise scope_not_found()


def _department_work_ordering(session, conditions, now):
    active = ServiceRequest.status.in_(("TRIAGED", "IN_PROGRESS", "WAITING_INFO"))
    rework = ServiceRequest.handoff["routing_status"].as_string() == "REWORK"
    earliest = ServiceRequest.sla_started_at + ServiceRequest.sla_duration_minutes * timedelta(minutes=1)
    overdue = active & (earliest <= now)
    policy = ServiceRequest.sla_policy_snapshot
    adjusted = session.execute(select(
        ServiceRequest.id, ServiceRequest.status, ServiceRequest.sla_started_at,
        ServiceRequest.sla_duration_minutes, policy, ServiceRequest.sla_pauses,
    ).where(*conditions, overdue, or_(
        func.json_array_length(ServiceRequest.sla_pauses) > 0,
        policy["weekdays"].as_string().is_not(None),
        policy["opens_minute"].as_string().is_not(None),
        policy["closes_minute"].as_string().is_not(None),
    )))
    deferred = [row.id for row in adjusted if sla_is_paused(row) or sla_deadline(row, as_of=now) > now]
    if deferred:
        overdue = overdue & ~(ServiceRequest.id == any_(literal(deferred, type_=ARRAY(Uuid()))))
    return [
        case((active & rework, 0), (overdue, 1), (active, 2), (ServiceRequest.status == "RESOLVED", 3), else_=4),
        case((active, ServiceRequest.created_at)).asc().nulls_last(),
    ]


@router.get("/service-requests", response_model=ServiceRequestListResponse)
def list_service_requests(
    request: Request,
    status: ServiceRequestStatus | None = Query(default=None),
    building_id: UUID | None = Query(default=None),
    unit_id: UUID | None = Query(default=None),
    department: RoutingDepartment | None = Query(default=None),
    work_first: bool = Query(default=False),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: UserContext = Depends(get_current_user_context),
):
    visibility = _request_list_visibility(current_user)
    base_conditions = [*current_user.scope_conditions(ServiceRequest), visibility]
    if building_id is not None: base_conditions.append(ServiceRequest.building_id == building_id)
    if unit_id is not None: base_conditions.append(ServiceRequest.unit_id == unit_id)
    if department is not None:
        dept_expr = routing_department_expr()
        if department == "TECHNICAL":
            base_conditions.append(or_(
                dept_expr == "TECHNICAL",
                dept_expr.is_(None) & has_work_order_expr(),
            ))
        else:
            base_conditions.append(dept_expr == department)
    conditions = [*base_conditions]
    if status is not None:
        conditions.append(ServiceRequest.status == status)

    with request.app.state.database.get_session() as session:
        count_rows = session.execute(
            select(ServiceRequest.status, func.count(ServiceRequest.id))
            .where(*base_conditions)
            .group_by(ServiceRequest.status)
        ).all()
        counts_by_status = dict.fromkeys(get_args(ServiceRequestStatus), 0)
        counts_by_status.update(count_rows)
        status_counts = {"all": sum(counts_by_status.values()), **counts_by_status}
        total = status_counts[status or "all"]
        now = utc_now()
        ordering = [ServiceRequest.created_at.desc(), ServiceRequest.id.desc()]
        if work_first and department in {"CLEANING", "SECURITY"}:
            ordering = [*_department_work_ordering(session, conditions, now), *ordering]
        rows = session.execute(
            select(ServiceRequest, Building, Unit, ServiceCategory)
            .join(Building, (Building.id == ServiceRequest.building_id)
                  & (Building.site_id == ServiceRequest.site_id))
            .outerjoin(Unit, (Unit.id == ServiceRequest.unit_id)
                       & (Unit.building_id == ServiceRequest.building_id))
            .outerjoin(ServiceCategory, (ServiceCategory.id == ServiceRequest.category_id)
                       & (ServiceCategory.site_id == ServiceRequest.site_id))
            .where(*conditions)
            .order_by(*ordering)
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).all()

        request_ids = [record.id for record, _, _, _ in rows]
        owner_directory = _account_directory(
            session,
            current_user.tenant_id,
            [record.owner_account_id for record, _, _, _ in rows],
        )
        orders_by_request: dict[UUID, list[WorkOrder]] = {}
        rework_wo_ids: set[UUID] = set()
        if request_ids:
            wo_query = select(WorkOrder).where(
                *current_user.scope_conditions(WorkOrder),
                WorkOrder.service_request_id.in_(request_ids),
            )
            if "technician" in current_user.roles and not set(current_user.roles).intersection(
                REQUEST_SITE_WIDE_ROLES | REQUEST_BUILDING_ROLES,
            ):
                wo_query = wo_query.where(WorkOrder.assigned_to_id == current_user.account_id)
            page_orders = session.scalars(wo_query.order_by(WorkOrder.created_at.desc(), WorkOrder.id.desc())).all()
            in_progress_ids = [order.id for order in page_orders if order.status == "IN_PROGRESS"]
            if in_progress_ids:
                rework_events = session.execute(select(
                    AuditEvent.resource_id, AuditEvent.event_type,
                ).where(
                    AuditEvent.resource_type == "WorkOrder",
                    AuditEvent.resource_id.in_(in_progress_ids),
                    *current_user.scope_conditions(AuditEvent),
                    AuditEvent.event_type.in_(("WorkOrderReworkRequested", "WorkOrderReopened")),
                ).order_by(
                    AuditEvent.resource_id,
                    AuditEvent.after_data["version"].as_integer().desc().nulls_last(),
                    AuditEvent.created_at.desc(),
                    AuditEvent.id.desc(),
                )).all()
                seen_wo: set[UUID] = set()
                for wo_id, event_type in rework_events:
                    if wo_id in seen_wo:
                        continue
                    seen_wo.add(wo_id)
                    if event_type == "WorkOrderReworkRequested":
                        rework_wo_ids.add(wo_id)
            for order in page_orders:
                if order.service_request_id is not None:
                    orders_by_request.setdefault(order.service_request_id, []).append(order)
            offers_by_order_id = work_order_offer_fields_batch(session, page_orders, now)
        else:
            offers_by_order_id = {}

        default_offer = {"assignment_pending": False, "assignment_needs_redispatch": False}
        appointments_by_request = appointment_views_by_request(
            session,
            current_user.tenant_id,
            current_user.assert_active_site(),
            [record.id for record, _, _, _ in rows],
            include_resident_identity=_can_read_resident_identity(current_user),
        )
        items = []
        for record, building, unit, category in rows:
            req_orders = orders_by_request.get(record.id, [])
            primary_order = None
            primary_offer = default_offer
            if req_orders:
                scored = []
                for order in req_orders:
                    offer = (
                        offers_by_order_id.get(order.id, default_offer)
                        if order.status in ("DRAFT", "ASSIGNED")
                        else default_offer
                    )
                    has_rework = order.id in rework_wo_ids
                    rank = WORK_ORDER_PRIORITY_RANK.get(order.status, 9)
                    if has_rework or offer.get("assignment_needs_redispatch"):
                        rank = -1
                    scored.append((rank, order, offer))
                scored.sort(key=lambda item: item[0])
                _, primary_order, primary_offer = scored[0]
            routing = extract_routing(record)
            appointment = appointments_by_request.get(record.id)
            items.append(ServiceRequestListItem(
                id=record.id,
                code=record.code,
                title=record.title,
                unit_id=record.unit_id,
                unit_number=unit.unit_number if unit is not None else None,
                building_id=record.building_id,
                building_code=building.code,
                building_name=building.name,
                status=record.status,
                priority=record.priority,
                sla_deadline=sla_deadline(record, as_of=now),
                sla_paused=sla_is_paused(record),
                created_at=record.created_at,
                category_code=category.code if category is not None else None,
                category_name=category.name if category is not None else None,
                owner_name=_visible_owner_name(record, owner_directory),
                work_order_count=len(req_orders),
                active_work_order_status=primary_order.status if primary_order is not None else None,
                active_work_order_assignment_pending=bool(primary_offer.get("assignment_pending")),
                active_work_order_needs_redispatch=bool(primary_offer.get("assignment_needs_redispatch")),
                active_work_order_has_rework=primary_order.id in rework_wo_ids if primary_order is not None else False,
                routing_department=routing["routing_department"],
                routing_status=routing["routing_status"],
                routing_assignee_name=routing["routing_assignee_name"],
                is_routing_assignee=routing["routing_assignee_id"] == current_user.account_id,
                routing_note=routing["routing_note"],
                routing_result_summary=routing["routing_result_summary"],
                routing_rework_reason=routing["routing_rework_reason"],
                repair_appointment_status=appointment.status if appointment is not None else None,
                repair_appointment_starts_at=appointment.starts_at if appointment is not None else None,
                repair_appointment_ends_at=appointment.ends_at if appointment is not None else None,
                version=record.version,
            ))

        return ServiceRequestListResponse(
            items=items,
            page=page,
            page_size=page_size,
            total=total,
            status_counts=status_counts,
        )


@router.get("/service-request-form-options", response_model=ServiceRequestFormOptions)
def get_service_request_form_options(
    request: Request,
    building_id: UUID | None = Query(default=None),
    current_user: UserContext = Depends(get_current_user_context),
):
    """Return only CSKH form choices already authorized by the current session."""
    current_user.assert_role("cskh")
    active_site_id = current_user.assert_active_site()
    building_ids = {
        grant.building_id for grant in current_user.role_grants
        if grant.role == "cskh" and grant.building_id is not None
    }

    with request.app.state.database.get_session() as session:
        buildings = session.scalars(select(Building).where(
            Building.site_id == active_site_id,
            Building.id.in_(building_ids),
        ).order_by(Building.code, Building.id)).all() if building_ids else []
        building_views = [ServiceRequestFormBuilding(
            id=building.id, code=building.code, name=building.name,
        ) for building in buildings]
        if building_id is None:
            return ServiceRequestFormOptions(
                buildings=building_views, categories=[], units=[],
            )

        # A selected ID is never a scope grant. Recheck the session before
        # loading dependent choices, even though the UI received its list above.
        current_user.assert_building_role(building_id, "cskh")
        building = session.scalar(select(Building).where(
            Building.id == building_id,
            Building.site_id == active_site_id,
        ))
        if building is None:
            raise scope_not_found()
        categories = session.scalars(select(ServiceCategory).where(
            *category_scope(current_user, building.id),
        ).order_by(ServiceCategory.name, ServiceCategory.id)).all()
        units = session.scalars(select(Unit).where(
            Unit.building_id == building.id,
        ).order_by(Unit.unit_number, Unit.id)).all()
        return ServiceRequestFormOptions(
            buildings=building_views,
            categories=[ServiceRequestFormCategory(
                id=category.id,
                code=category.code,
                name=category.name,
                building_id=category.building_id,
            ) for category in categories],
            units=[ServiceRequestFormUnit(
                id=unit.id,
                unit_number=unit.unit_number,
                building_id=unit.building_id,
            ) for unit in units],
        )


@router.post("/service-requests", response_model=ServiceRequestView, status_code=201)
def create_service_request(
    request: Request,
    body: ServiceRequestCreate,
    current_user: UserContext = Depends(get_current_user_context),
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
):
    current_user.assert_building_role(body.building_id, "cskh")
    payload = body.model_dump(mode="json")
    with request.app.state.database.get_session() as session:
        replay = idempotency_replay(session, current_user, operation="service-request.create",
                                    key=idempotency_key, payload=payload)
        if replay:
            return _request_view(scoped_service_request(session, current_user, replay.resource_id))
        category = session.scalar(select(ServiceCategory).where(
            ServiceCategory.id == body.category_id,
            *current_user.scope_conditions(ServiceCategory),
            ServiceCategory.is_active.is_(True),
            (ServiceCategory.building_id.is_(None) | (ServiceCategory.building_id == body.building_id)),
        ))
        if category is None:
            raise scope_not_found()
        if body.unit_id is not None and session.scalar(select(Unit.id).where(
            Unit.id == body.unit_id, Unit.building_id == body.building_id,
        )) is None:
            raise scope_not_found()
        if body.linked_request_id is not None:
            linked = scoped_service_request(session, current_user, body.linked_request_id,
                                            lock=body.link_type == "DUPLICATE")
            if linked.building_id != body.building_id:
                raise scope_not_found()
            if body.link_type == "DUPLICATE" and (linked.linked_request_id is not None
                                                  or linked.status not in OPEN_REQUEST_STATES):
                raise AppError("ERR-DUPLICATE-TARGET-STATE", "Chọn phản ánh gốc còn đang mở.", 409)
        now = utc_now()
        record = ServiceRequest(
            tenant_id=current_user.tenant_id,
            site_id=current_user.assert_active_site(),
            building_id=body.building_id,
            unit_id=body.unit_id,
            category_id=category.id,
            linked_request_id=body.linked_request_id,
            link_type=body.link_type,
            link_reason=body.link_reason,
            code=f"SR-{uuid4().hex[:12].upper()}",
            title=body.title.strip(),
            description=body.description.strip(),
            priority=body.priority,
            status="NEW",
            sla_started_at=now,
            sla_duration_minutes=category.sla_minutes,
            owner_account_id=current_user.account_id,
            created_by_id=current_user.account_id,
            updated_by_id=current_user.account_id,
        )
        capture_sla(session, record)
        session.add(record)
        session.flush()
        audit(session, current_user, request, event_type="ServiceRequestCreated", action="create",
              resource_type="ServiceRequest", resource_id=record.id, building_id=record.building_id,
              after={"status": record.status, "priority": record.priority})
        emit(session, current_user, request, event_type="ServiceRequestCreated",
             resource_type="ServiceRequest", resource_id=record.id,
             payload={"code": record.code})
        remember_idempotency(session, current_user, operation="service-request.create",
                             key=idempotency_key, payload=payload,
                             resource_type="ServiceRequest", resource_id=record.id, response_status=201)
        session.commit()
        return _request_view(record)


@router.get("/service-requests/{request_id}", response_model=ServiceRequestView)
def get_service_request(request: Request, request_id: UUID,
                        current_user: UserContext = Depends(get_current_user_context)):
    with request.app.state.database.get_session() as session:
        record = scoped_service_request(session, current_user, request_id)
        _assert_request_view(session, current_user, record)
        category = session.scalar(select(ServiceCategory).where(
            ServiceCategory.id == record.category_id, *current_user.scope_conditions(ServiceCategory),
        ))
        building = session.scalar(select(Building).where(
            Building.id == record.building_id, Building.site_id == record.site_id,
        ))
        unit = session.scalar(select(Unit).where(
            Unit.id == record.unit_id, Unit.building_id == record.building_id,
        )) if record.unit_id is not None else None
        directory = _account_directory(session, record.tenant_id, (record.owner_account_id, record.created_by_id))
        result = _request_view(
            record,
            category,
            owner_name=_visible_owner_name(record, directory),
            created_by_name=_visible_creator_name(record, directory, _can_read_resident_identity(current_user)),
            building_name=building.name if building is not None else None,
            unit_number=unit.unit_number if unit is not None else None,
            workflow_events=_request_workflow_events(session, current_user, record),
        )
        can_manage = current_user.matching_grants(frozenset({"cskh"}), record.building_id)
        if record.linked_request_id and current_user.matching_grants(
            frozenset({"cskh", "technical_lead"}), record.building_id,
        ):
            linked = session.scalar(select(ServiceRequest).where(
                ServiceRequest.id == record.linked_request_id, *current_user.scope_conditions(ServiceRequest),
                ServiceRequest.building_id == record.building_id,
            ))
            if linked is not None:
                result.linked_request_code = linked.code
                if record.link_type == "DUPLICATE":
                    result.linked_request_status = linked.status
                    if can_manage:
                        result.linked_request_version = linked.version
                        published = published_request_result(session, current_user, linked)
                        result.linked_request_result = published["summary"] if published else None
        if can_manage:
            result.has_cleaning_evidence = bool(session.scalar(select(cleaning_request_photos(record).exists())))
            result.copilot_enabled = request.app.state.settings.assistant_copilot_enabled
            result.resident_recheck = resident_recheck_view(session, current_user, record)
            result.complaint_open = bool(session.scalar(select(open_request_complaints(record).exists())))
            scope = (*current_user.scope_conditions(ServiceRequest), ServiceRequest.id == record.id)
            result.attention_signals = next(
                (signals for _, _, signals in request_attention_rows(session, scope, utc_now())), [],
            )
            if result.resident_recheck:
                result.request_location = _request_location(session, record)
        result.repair_appointment = appointment_view_for_request(
            session,
            record,
            include_resident_identity=_can_read_resident_identity(current_user),
        )
        return result


@router.get("/service-requests/{request_id}/appointment-availability", response_model=AppointmentAvailabilityResponse)
def get_service_request_appointment_availability(
    request: Request,
    response: Response,
    request_id: UUID,
    day: date = Query(...),
    staff_id: UUID | None = Query(default=None),
    current_user: UserContext = Depends(get_current_user_context),
):
    with request.app.state.database.get_session() as session:
        record = scoped_service_request(session, current_user, request_id)
        _assert_request_view(session, current_user, record)
        result = build_appointment_availability(session, current_user, record, day=day, staff_id=staff_id)
    response.headers["Cache-Control"] = "private, no-store"
    return result


@router.post("/service-requests/{request_id}/appointment", response_model=AppointmentView)
def propose_service_request_appointment(
    request: Request,
    request_id: UUID,
    body: AppointmentProposeInput,
    current_user: UserContext = Depends(get_current_user_context),
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
):
    payload = {"request_id": str(request_id), **body.model_dump(mode="json")}
    with request.app.state.database.get_session() as session:
        safe_key = lock_idempotency_key(
            session, current_user, operation="service-request.appointment.propose", key=idempotency_key,
        )
        replay = idempotency_replay(
            session, current_user, operation="service-request.appointment.propose", key=safe_key, payload=payload,
        )
        if replay is not None:
            record = scoped_service_request(session, current_user, request_id)
            assert_staff_can_manage_appointment(
                session, current_user, record, assigned_staff_id=body.assigned_staff_id,
            )
            view = appointment_view_for_request(
                session, record, include_resident_identity=_can_read_resident_identity(current_user),
            )
            if view is None:
                raise scope_not_found()
            return view
        record = scoped_service_request(session, current_user, request_id, lock=True)
        appointment = propose_or_update_appointment(
            session,
            current_user,
            request,
            record,
            assigned_staff_id=body.assigned_staff_id,
            starts_at=body.starts_at,
            ends_at=body.ends_at,
            work_order_id=body.work_order_id,
            note=body.note,
            expected_version=body.expected_version,
        )
        remember_idempotency(
            session,
            current_user,
            operation="service-request.appointment.propose",
            key=safe_key,
            payload=payload,
            resource_type="ServiceRequestAppointment",
            resource_id=appointment.id,
            response_status=200,
        )
        session.commit()
        view = appointment_view_for_request(
            session, record, include_resident_identity=_can_read_resident_identity(current_user),
        )
        if view is None:
            raise scope_not_found()
        return view


@router.post("/service-requests/{request_id}/appointment/cancel", response_model=AppointmentView)
def cancel_service_request_appointment(
    request: Request,
    request_id: UUID,
    body: AppointmentCancelInput,
    current_user: UserContext = Depends(get_current_user_context),
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
):
    payload = {"request_id": str(request_id), **body.model_dump(mode="json")}
    with request.app.state.database.get_session() as session:
        safe_key = lock_idempotency_key(
            session, current_user, operation="service-request.appointment.cancel", key=idempotency_key,
        )
        replay = idempotency_replay(
            session, current_user, operation="service-request.appointment.cancel", key=safe_key, payload=payload,
        )
        if replay is not None:
            record = scoped_service_request(session, current_user, request_id)
            assert_staff_can_manage_appointment(session, current_user, record)
            view = appointment_view_for_request(
                session, record, include_resident_identity=_can_read_resident_identity(current_user),
            )
            if view is None:
                raise scope_not_found()
            return view
        record = scoped_service_request(session, current_user, request_id, lock=True)
        appointment = cancel_appointment(
            session,
            current_user,
            request,
            record,
            expected_version=body.expected_version,
            reason=body.reason,
        )
        remember_idempotency(
            session,
            current_user,
            operation="service-request.appointment.cancel",
            key=safe_key,
            payload=payload,
            resource_type="ServiceRequestAppointment",
            resource_id=appointment.id,
            response_status=200,
        )
        session.commit()
        view = appointment_view_for_request(
            session, record, include_resident_identity=_can_read_resident_identity(current_user),
        )
        if view is None:
            raise scope_not_found()
        return view


@router.get("/service-requests/{request_id}/duplicate-suggestions", response_model=DuplicateSuggestions)
def get_duplicate_suggestions(
    request: Request, response: Response, request_id: UUID,
    current_user: UserContext = Depends(get_current_user_context),
):
    current_user.assert_role("cskh")
    response.headers["Cache-Control"] = "private, no-store"
    with request.app.state.database.get_session() as session:
        record = scoped_service_request(session, current_user, request_id)
        current_user.assert_building_role(record.building_id, "cskh")
        return DuplicateSuggestions(request_version=record.version,
                                    items=ranked_suggestions(session, current_user, record, utc_now()))


def _lock_request_records(session, context, building_id, ids):
    # Use one lock order for both linking and closing duplicate reports.
    locked = {record.id: record for record in session.scalars(select(ServiceRequest).where(
        ServiceRequest.id.in_(ids), *context.scope_conditions(ServiceRequest),
        ServiceRequest.building_id == building_id,
    ).order_by(ServiceRequest.id).with_for_update().execution_options(populate_existing=True))}
    if len(locked) != len(ids):
        raise scope_not_found()
    return locked


@router.put("/service-requests/{request_id}/duplicate-link", response_model=ServiceRequestView)
def set_duplicate_link(
    request: Request, request_id: UUID, body: DuplicateLinkCommand,
    current_user: UserContext = Depends(get_current_user_context),
):
    current_user.assert_role("cskh")
    with request.app.state.database.get_session() as session:
        visible = scoped_service_request(session, current_user, request_id)
        current_user.assert_building_role(visible.building_id, "cskh")
        if body.linked_request_id == request_id:
            raise AppError("ERR-DUPLICATE-SELF", "Không thể liên kết một phản ánh với chính nó.", 422)
        ids = [request_id, body.linked_request_id] if body.linked_request_id else [request_id]
        locked = _lock_request_records(session, current_user, visible.building_id, ids)
        source = locked[request_id]
        require_version(source.version, body.expected_version)
        if not can_mark_as_duplicate(session, source):
            raise AppError("ERR-DUPLICATE-SOURCE-STATE", "Chỉ chỉnh liên kết trước khi lập phiếu giao việc.", 409)
        before = {"linked_request_id": str(source.linked_request_id) if source.linked_request_id else None,
                  "link_type": source.link_type, "link_reason": source.link_reason}
        target = locked.get(body.linked_request_id)
        if target:
            require_version(target.version, body.expected_linked_version)
            if not compatible_duplicate_routes(source, target):
                raise AppError("ERR-DUPLICATE-ROUTING", "Hai phản ánh đang do hai bộ phận khác nhau xử lý.", 409)
            if source.linked_request_id or target.linked_request_id or target.status not in OPEN_REQUEST_STATES:
                raise AppError("ERR-DUPLICATE-TARGET-STATE", "Chọn phản ánh gốc còn mở và chưa được liên kết.", 409)
            if has_duplicate_children(session, current_user, source):
                raise AppError("ERR-DUPLICATE-SOURCE-STATE", "Phản ánh này đang là hồ sơ gốc của phản ánh khác.", 409)
            source.linked_request_id, source.link_type, source.link_reason = target.id, "DUPLICATE", body.reason
        else:
            if source.link_type != "DUPLICATE":
                raise AppError("ERR-DUPLICATE-SOURCE-STATE", "Phản ánh chưa có liên kết trùng để gỡ.", 409)
            source.linked_request_id = source.link_type = source.link_reason = None
        source.updated_by_id = current_user.account_id
        source.version += 1
        audit(session, current_user, request, event_type="ServiceRequestDuplicateLinkChanged",
              action="link" if target else "unlink", resource_type="ServiceRequest",
              resource_id=source.id, building_id=source.building_id, before=before,
              after={"linked_request_id": str(source.linked_request_id) if source.linked_request_id else None,
                     "link_type": source.link_type, "link_reason": source.link_reason, "version": source.version},
              reason=body.reason)
        session.commit()
        result = _request_view(source)
        result.linked_request_code = target.code if target else None
        return result


def _request_location(session, row):
    building = session.get(Building, row.building_id)
    unit = session.get(Unit, row.unit_id) if row.unit_id else None
    if unit and unit.building_id == row.building_id:
        return f"{building.name} · Căn {unit.unit_number}"
    return building.name


@router.get("/service-requests/{request_id}/recheck-photo/{attachment_id}", response_class=FileResponse)
def get_recheck_photo(request: Request, request_id: UUID, attachment_id: UUID,
                      current_user: UserContext = Depends(get_current_user_context)):
    current_user.assert_role("cskh")
    with request.app.state.database.get_session() as session:
        row = scoped_service_request(session, current_user, request_id)
        current_user.assert_building_role(row.building_id, "cskh")
        recheck = resident_recheck_view(session, current_user, row)
        if recheck is None or recheck.photo_id != attachment_id:
            raise scope_not_found()
        return _recheck_photo_response(session, current_user, request, row.id, row.building_id, attachment_id)


@router.get("/service-requests/{request_id}/evidence", response_model=list[ServiceRequestAttachmentView])
def list_service_request_evidence(
    request: Request,
    request_id: UUID,
    current_user: UserContext = Depends(get_current_user_context),
):
    with request.app.state.database.get_session() as session:
        record = scoped_service_request(session, current_user, request_id)
        _assert_request_view(session, current_user, record)
        attachments = session.scalars(select(Attachment).where(
            Attachment.service_request_id == record.id,
            *current_user.scope_conditions(Attachment),
            Attachment.building_id == record.building_id,
            Attachment.is_quarantined.is_(False),
            Attachment.mime_type.in_(("image/png", "image/jpeg")),
        ).order_by(Attachment.created_at.asc(), Attachment.id.asc())).all()
        return [ServiceRequestAttachmentView.model_validate(attachment) for attachment in attachments]


@router.get("/service-requests/{request_id}/evidence/{attachment_id}/content", response_class=FileResponse)
def download_service_request_evidence(
    request: Request,
    request_id: UUID,
    attachment_id: UUID,
    current_user: UserContext = Depends(get_current_user_context),
):
    with request.app.state.database.get_session() as session:
        record = scoped_service_request(session, current_user, request_id)
        _assert_request_view(session, current_user, record)
        return _recheck_photo_response(session, current_user, request, record.id, record.building_id, attachment_id)


def _recheck_photo_response(session, context, request, request_id, building_id, attachment_id):
    photo = session.scalar(select(Attachment).where(
        Attachment.id == attachment_id, *context.scope_conditions(Attachment),
        Attachment.building_id == building_id, Attachment.service_request_id == request_id,
        Attachment.mime_type.in_(("image/png", "image/jpeg")), Attachment.is_quarantined.is_(False),
    ))
    if photo is None:
        raise scope_not_found()
    target = verified_private_path(request.app.state.settings.private_storage_path, photo.storage_key,
                                   photo.sha256, photo.size_bytes)
    if target is None:
        raise scope_not_found()
    return FileResponse(target, media_type=photo.mime_type, filename=photo.original_name,
                        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


@router.get("/service-requests/{request_id}/work-orders", response_model=list[WorkOrderView])
def list_request_work_orders(
    request: Request,
    request_id: UUID,
    current_user: UserContext = Depends(get_current_user_context),
):
    with request.app.state.database.get_session() as session:
        service_request = scoped_service_request(session, current_user, request_id)
        _assert_request_view(session, current_user, service_request)
        if extract_routing(service_request)["routing_department"] in NON_TECHNICAL_DEPARTMENTS and not current_user.matching_grants(
            frozenset({"director", "cskh"}), service_request.building_id,
        ):
            return []
        statement = select(WorkOrder).where(
            WorkOrder.service_request_id == service_request.id,
            WorkOrder.tenant_id == current_user.tenant_id,
            WorkOrder.site_id == current_user.assert_active_site(),
            WorkOrder.building_id == service_request.building_id,
        )
        if "technician" in current_user.roles and not set(current_user.roles).intersection(
            {"director", "cskh", "technical_lead"},
        ):
            statement = statement.where(WorkOrder.assigned_to_id == current_user.account_id)
        records = session.scalars(statement.order_by(WorkOrder.created_at, WorkOrder.id)).all()
        return [_work_order_view(session, record) for record in records]


@router.get("/service-requests/{request_id}/assignees", response_model=list[WorkOrderAssigneeView],
            response_model_exclude_unset=True)
def list_service_request_assignees(
    request: Request,
    request_id: UUID,
    purpose: str = Query(..., pattern="^(triage|work_order|cleaning|security)$"),
    current_user: UserContext = Depends(get_current_user_context),
):
    with request.app.state.database.get_session() as session:
        service_request = scoped_service_request(session, current_user, request_id)
        if purpose == "triage":
            roles = ("cskh", "technical_lead")
            required_actor = "cskh"
        elif purpose == "work_order":
            roles = ("technician",)
            required_actor = "technical_lead"
        else:
            roles = (purpose,)
            required_actor = "cskh"
        current_user.assert_building_role(service_request.building_id, required_actor)
        statement = (
            select(Account.id, Account.full_name, AccountRole.role)
            .join(AccountRole, AccountRole.account_id == Account.id)
            .where(
                Account.tenant_id == current_user.tenant_id,
                Account.is_active.is_(True),
                AccountRole.site_id == current_user.assert_active_site(),
                AccountRole.effective_at(), AccountRole.role.in_(roles),
            )
            .order_by(Account.full_name, Account.id, AccountRole.role)
        )
        if purpose in {"triage", "security"}:
            statement = statement.where(AccountRole.building_id == service_request.building_id)
        elif purpose == "cleaning":
            statement = statement.where(
                or_(AccountRole.building_id.is_(None), AccountRole.building_id == service_request.building_id),
            )
        records = session.execute(statement.distinct()).all()
        return [WorkOrderAssigneeView(id=record.id, full_name=record.full_name, role=record.role) for record in records]


@router.post("/service-requests/{request_id}/triage", response_model=ServiceRequestView)
def triage_service_request(request: Request, request_id: UUID, body: TriageRequest,
                           current_user: UserContext = Depends(get_current_user_context)):
    current_user.assert_role("cskh")
    with request.app.state.database.get_session() as session:
        visible = scoped_service_request(session, current_user, request_id)
        current_user.assert_building_role(visible.building_id, "cskh")
        related = visible.linked_request_id if visible.link_type == "DUPLICATE" else None
        locked = _lock_request_records(session, current_user, visible.building_id, {request_id, related} if related else {request_id})
        record = locked[request_id]
        require_version(record.version, body.expected_version)
        if record.status not in {"NEW", "TRIAGED"}:
            raise AppError("ERR-STATE-TRANSITION", "Yêu cầu không còn ở trạng thái có thể phân loại.", 409)
        existing_handoff = dict(record.handoff) if isinstance(record.handoff, dict) else {}
        previous_department = extract_routing(record)["routing_department"]
        target_department = body.routing_department or previous_department or "TECHNICAL"
        if target_department != previous_department:
            linked = locked.get(related)
            linked_department = extract_routing(linked)["routing_department"] if linked is not None else None
            other_department = routing_department_expr().in_(ROUTING_DEPARTMENTS - {target_department})
            conflicting_child = session.scalar(select(ServiceRequest.id).where(
                *current_user.scope_conditions(ServiceRequest), ServiceRequest.building_id == record.building_id,
                ServiceRequest.link_type == "DUPLICATE", ServiceRequest.linked_request_id == record.id, other_department,
            ).limit(1))
            if (linked_department and linked_department != target_department) or conflicting_child is not None:
                raise AppError("ERR-DUPLICATE-ROUTING", "Gỡ liên kết trùng khác bộ phận trước khi đổi bộ phận xử lý.", 409)
        owner_roles = ("cskh",) if target_department in NON_TECHNICAL_DEPARTMENTS else ("cskh", "technical_lead")
        owner = session.scalar(select(Account).join(AccountRole).where(
            Account.id == body.owner_account_id,
            Account.tenant_id == current_user.tenant_id,
            Account.is_active.is_(True),
            AccountRole.site_id == current_user.assert_active_site(),
            AccountRole.effective_at(), AccountRole.role.in_(owner_roles),
            AccountRole.building_id == record.building_id,
        ))
        if owner is None:
            raise scope_not_found()
        if target_department in NON_TECHNICAL_DEPARTMENTS:
            active_wo = session.scalar(select(WorkOrder.id).where(
                WorkOrder.service_request_id == record.id,
                *current_user.scope_conditions(WorkOrder),
                WorkOrder.status != "CANCELLED",
            ).limit(1))
            if active_wo is not None:
                raise AppError(
                    "ERR-ROUTING-WORK-ORDER-ACTIVE",
                    "Yêu cầu đã có phiếu công việc kỹ thuật đang mở; không thể chuyển sang luồng phi kỹ thuật.",
                    409,
                )
        routing_assignee_id = None
        routing_assignee_name = None
        if target_department in {"CLEANING", "SECURITY"} and body.routing_assignee_id is not None:
            dept_role = "cleaning" if target_department == "CLEANING" else "security"
            building_filter = (
                or_(AccountRole.building_id.is_(None), AccountRole.building_id == record.building_id)
                if dept_role == "cleaning"
                else AccountRole.building_id == record.building_id
            )
            assignee = session.scalar(select(Account).join(AccountRole).where(
                Account.id == body.routing_assignee_id,
                Account.tenant_id == current_user.tenant_id,
                Account.is_active.is_(True),
                AccountRole.site_id == current_user.assert_active_site(),
                AccountRole.effective_at(),
                AccountRole.role == dept_role,
                building_filter,
            ))
            if assignee is None:
                raise scope_not_found()
            routing_assignee_id = str(assignee.id)
            routing_assignee_name = assignee.full_name
        before = {
            "status": record.status,
            "priority": record.priority,
            "owner_account_id": str(record.owner_account_id),
            "routing_department": existing_handoff.get("routing_department"),
        }
        if body.category_id is not None:
            category_id = session.scalar(select(ServiceCategory.id).where(
                ServiceCategory.id == body.category_id, *category_scope(current_user, record.building_id),
            ).with_for_update(read=True))
            if category_id is None:
                raise scope_not_found()
            before["category_id"] = str(record.category_id)
            record.category_id = category_id
        record.status = "TRIAGED"
        record.priority = body.priority
        record.owner_account_id = owner.id
        updated_handoff = {
            **existing_handoff,
            "routing_department": target_department,
            "routing_status": "ROUTED",
            "routing_assignee_id": routing_assignee_id,
            "routing_assignee_name": routing_assignee_name,
            "routing_note": ((body.routing_note or "").strip() or None) if body.routing_note is not None
                            else existing_handoff.get("routing_note") if target_department == previous_department else None,
            "routing_rework_reason": None,
        }
        if target_department != previous_department:
            updated_handoff["routing_started_at"] = None
            updated_handoff["routing_resolved_at"] = None
            updated_handoff["routing_result_summary"] = None
            updated_handoff["routing_resolved_by_id"] = None
            updated_handoff["routing_resolved_by_name"] = None
        record.handoff = updated_handoff
        record.updated_by_id = current_user.account_id
        record.version += 1
        after = {
            "status": record.status,
            "priority": record.priority,
            "owner_account_id": str(owner.id),
            "routing_department": target_department,
        }
        if body.category_id is not None:
            after["category_id"] = str(record.category_id)
        audit(session, current_user, request, event_type="ServiceRequestTriaged", action="triage",
              resource_type="ServiceRequest", resource_id=record.id, building_id=record.building_id,
              before=before, after=after)
        session.commit()
        return _request_view(record, owner_name=owner.full_name)


@router.post("/service-requests/{request_id}/department-action", response_model=ServiceRequestView)
def perform_service_request_department_action(
    request: Request,
    request_id: UUID,
    body: DepartmentActionRequest,
    current_user: UserContext = Depends(get_current_user_context),
):
    with request.app.state.database.get_session() as session:
        record = scoped_service_request(session, current_user, request_id, lock=True)
        routing = extract_routing(record)
        dept = routing["routing_department"]
        if dept not in NON_TECHNICAL_DEPARTMENTS:
            raise AppError(
                "ERR-ROUTING-DEPARTMENT",
                "Thao tác này chỉ áp dụng cho yêu cầu CSKH xử lý trực tiếp hoặc đã chuyển sang Vệ sinh / An ninh.",
                409,
            )
        if body.action == "REQUEST_REWORK":
            current_user.assert_building_role(record.building_id, "cskh")
            if dept not in {"CLEANING", "SECURITY"} or record.status != "RESOLVED":
                raise AppError("ERR-STATE-TRANSITION", "Chỉ yêu cầu bộ phận làm lại khi đã có kết quả chờ kiểm tra.", 409)
        else:
            allowed_roles = DEPARTMENT_EXECUTION_ROLES[dept]
            current_user.assert_building_role(record.building_id, *allowed_roles)
            if (
                routing["routing_assignee_id"] is not None
                and routing["routing_assignee_id"] != current_user.account_id
                and not current_user.matching_grants(frozenset({"director"}), record.building_id)
            ):
                raise AppError("ERR-FORBIDDEN", "Yêu cầu này đã được phân công cho nhân sự khác xử lý.", 403)
            if record.link_type == "DUPLICATE":
                raise AppError("ERR-DUPLICATE-RESOLVE", "Phản ánh trùng được xử lý theo phản ánh gốc.", 409)
            if body.action == "START":
                if dept not in {"CLEANING", "SECURITY"}:
                    raise AppError("ERR-STATE-TRANSITION", "Yêu cầu CSKH xử lý trực tiếp không cần bước bắt đầu riêng.", 409)
                if record.status not in {"TRIAGED", "IN_PROGRESS"} or routing["routing_status"] not in {"ROUTED", "REWORK", None}:
                    raise AppError("ERR-STATE-TRANSITION", "Yêu cầu không ở trạng thái chờ bộ phận bắt đầu xử lý.", 409)
            elif body.action == "RESOLVE":
                if record.status not in {"TRIAGED", "IN_PROGRESS", "WAITING_INFO"}:
                    raise AppError("ERR-STATE-TRANSITION", "Yêu cầu không còn ở trạng thái có thể ghi nhận kết quả.", 409)

        require_version(record.version, body.expected_version)
        now = utc_now()
        existing_handoff = dict(record.handoff) if isinstance(record.handoff, dict) else {}
        before = {"status": record.status, "routing_status": existing_handoff.get("routing_status")}

        if body.action == "START":
            record.status = "IN_PROGRESS"
            updated_handoff = {
                **existing_handoff,
                "routing_status": "IN_PROGRESS",
                "routing_started_at": now.isoformat(),
                "routing_rework_reason": None,
                "routing_assignee_id": existing_handoff.get("routing_assignee_id") or str(current_user.account_id),
                "routing_assignee_name": existing_handoff.get("routing_assignee_name") or current_user.full_name,
            }
            event_type = "ServiceRequestDepartmentStarted"
            action_name = "department_start"
            audit_reason = None
        elif body.action == "RESOLVE":
            record.status = "RESOLVED"
            record.resolved_at = now
            end_sla_pauses(record, now)
            updated_handoff = {
                **existing_handoff,
                "routing_status": "RESOLVED",
                "routing_resolved_at": now.isoformat(),
                "routing_result_summary": body.result_summary.strip(),
                "routing_resolved_by_id": str(current_user.account_id),
                "routing_resolved_by_name": current_user.full_name,
                "routing_rework_reason": None,
                "routing_assignee_id": existing_handoff.get("routing_assignee_id") or str(current_user.account_id),
                "routing_assignee_name": existing_handoff.get("routing_assignee_name") or current_user.full_name,
            }
            event_type = "ServiceRequestDirectResolved" if dept == "CSKH_DIRECT" else "ServiceRequestDepartmentResolved"
            action_name = "direct_resolve" if dept == "CSKH_DIRECT" else "department_resolve"
            audit_reason = None
        else:
            reopen_service_request(session, current_user, request, record)
            updated_handoff = reset_routed_result(existing_handoff, body.reason.strip())
            event_type = "ServiceRequestDepartmentReworkRequested"
            action_name = "department_rework"
            audit_reason = body.reason.strip()

        record.handoff = updated_handoff
        record.updated_by_id = current_user.account_id
        record.version += 1
        audit(
            session, current_user, request,
            event_type=event_type,
            action=action_name,
            resource_type="ServiceRequest",
            resource_id=record.id,
            building_id=record.building_id,
            before=before,
            after={"status": record.status, "routing_department": dept, "routing_status": updated_handoff["routing_status"]},
            reason=audit_reason,
            occurred_at=now if body.action == "REQUEST_REWORK" else None,
        )
        session.commit()
        category = session.scalar(select(ServiceCategory).where(
            ServiceCategory.id == record.category_id, *current_user.scope_conditions(ServiceCategory),
        ))
        building = session.scalar(select(Building).where(
            Building.id == record.building_id, Building.site_id == record.site_id,
        ))
        unit = session.scalar(select(Unit).where(
            Unit.id == record.unit_id, Unit.building_id == record.building_id,
        )) if record.unit_id is not None else None
        directory = _account_directory(session, record.tenant_id, (record.owner_account_id, record.created_by_id))
        return _request_view(
            record,
            category,
            owner_name=_visible_owner_name(record, directory),
            created_by_name=_visible_creator_name(record, directory, _can_read_resident_identity(current_user)),
            building_name=building.name if building is not None else None,
            unit_number=unit.unit_number if unit is not None else None,
            workflow_events=_request_workflow_events(session, current_user, record),
        )


@router.post("/service-requests/{request_id}/work-orders", response_model=WorkOrderView, status_code=201)
def create_work_order(
    request: Request,
    request_id: UUID,
    body: WorkOrderCreate,
    current_user: UserContext = Depends(get_current_user_context),
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
):
    current_user.assert_role("cskh", "technical_lead")
    payload = body.model_dump(mode="json", exclude_none=True) | {"service_request_id": str(request_id)}
    with request.app.state.database.get_session() as session:
        service_request = scoped_service_request(session, current_user, request_id, lock=True)
        current_user.assert_building_role(service_request.building_id, "cskh", "technical_lead")
        if body.recheck_id:
            current_user.assert_building_role(service_request.building_id, "cskh")
        if not current_user.matching_grants(frozenset({"cskh"}), service_request.building_id):
            if not can_technical_lead_view_request(session, current_user, service_request):
                raise scope_not_found()
        replay = idempotency_replay(session, current_user, operation="work-order.create",
                                    key=idempotency_key, payload=payload)
        if replay:
            record = scoped_work_order(session, current_user, replay.resource_id)
            _assert_work_order_view(current_user, record)
            return _work_order_view(session, record)
        routing_dept = extract_routing(service_request)["routing_department"]
        if routing_dept in NON_TECHNICAL_DEPARTMENTS:
            raise AppError(
                "ERR-NON-TECHNICAL-ROUTING",
                "Yêu cầu này đang chuyển bộ phận khác hoặc CSKH xử lý trực tiếp. Hãy đổi phân loại sang Kỹ thuật trước khi lập phiếu kỹ thuật.",
                409,
            )
        if service_request.link_type == "DUPLICATE" and not body.recheck_id:
            raise AppError("ERR-DUPLICATE-WORK-ORDER", "Lập phiếu giao việc trên phản ánh gốc đã liên kết.", 409)
        if routing_dept is None:
            existing_handoff = dict(service_request.handoff) if isinstance(service_request.handoff, dict) else {}
            service_request.handoff = {**existing_handoff, "routing_department": "TECHNICAL", "routing_status": "ROUTED"}
        recheck = None
        description = body.description
        if body.recheck_id:
            recheck = resident_recheck_view(session, current_user, service_request)
            if not recheck or recheck.id != body.recheck_id:
                raise AppError("ERR-STATE-TRANSITION", "Lượt xem lại này chưa sẵn sàng chuyển kỹ thuật.", 409)
            if recheck.work_order_id and recheck.state != "REDISPATCH":
                raise AppError("ERR-RECHECK-ALREADY-DISPATCHED", "Lượt xem lại đã có phiếu kiểm tra. Tải lại hồ sơ để xem phiếu.", 409)
            if (recheck.state not in {"ACCEPTED", "REDISPATCH"}
                or (service_request.status != "IN_PROGRESS" and recheck.state != "REDISPATCH")
                or recheck.work_order_id != body.replaces_work_order_id):
                raise AppError("ERR-STATE-TRANSITION", "Phiếu hoặc lượt xem lại đã thay đổi. Tải lại hồ sơ để tiếp tục.", 409)
            description = f"{_request_location(session, service_request)}\n\n{body.description}"
        elif service_request.status in {"RESOLVED", "CLOSED", "CANCELLED"}:
            raise AppError("ERR-STATE-TRANSITION", "Yêu cầu phải được mở lại trước khi tạo công việc.", 409)
        record = WorkOrder(
            tenant_id=service_request.tenant_id,
            site_id=service_request.site_id,
            building_id=service_request.building_id,
            service_request_id=service_request.id,
            code=next_code(session, service_request.site_id, 'WO-' + utc_now().strftime('%Y%m')),
            title=body.title.strip(),
            description=description,
            status="DRAFT",
            created_by_id=current_user.account_id,
            updated_by_id=current_user.account_id,
        )
        session.add(record)
        session.flush()
        session.add_all(WorkOrderChecklistItem(
            work_order_id=record.id,
            position=position,
            label=item.label.strip(),
            is_required=item.required,
        ) for position, item in enumerate(body.checklist, 1))
        if recheck:
            reopen_service_request(session, current_user, request, service_request)
        else:
            service_request.status = "IN_PROGRESS"
        service_request.updated_by_id = current_user.account_id
        service_request.version += 1
        source = {}
        if recheck:
            source = {"resident_recheck_id": str(recheck.id),
                      "resident_recheck_photo_id": str(recheck.photo_id) if recheck.photo_id else None}
            if body.replaces_work_order_id:
                source["replaces_work_order_id"] = str(body.replaces_work_order_id)
            audit(session, current_user, request, event_type=RECHECK_EVENT, action="dispatch_recheck",
                  resource_type="ServiceRequest", resource_id=service_request.id, building_id=record.building_id,
                  after={"status": service_request.status, "version": service_request.version, "state": "ACCEPTED",
                         "message_id": str(recheck.id), "photo_id": source["resident_recheck_photo_id"],
                         "work_order_id": str(record.id), "replaces_work_order_id": source.get("replaces_work_order_id")},
                  reason=recheck.review_note)
        audit(session, current_user, request, event_type="WorkOrderCreated", action="dispatch_recheck" if recheck else "create",
              resource_type="WorkOrder", resource_id=record.id, building_id=record.building_id,
              after={"status": record.status, "service_request_id": str(service_request.id), **source})
        remember_idempotency(session, current_user, operation="work-order.create",
                             key=idempotency_key, payload=payload,
                             resource_type="WorkOrder", resource_id=record.id, response_status=201)
        session.commit()
        return _work_order_view(session, record)


@router.get("/work-orders/{work_order_id}", response_model=WorkOrderView)
def get_work_order(request: Request, work_order_id: UUID,
                   current_user: UserContext = Depends(get_current_user_context)):
    with request.app.state.database.get_session() as session:
        record = scoped_work_order(session, current_user, work_order_id)
        _assert_work_order_view(current_user, record)
        return _work_order_view(session, record)


@router.get("/work-orders/{work_order_id}/resident-recheck-photo", response_class=FileResponse)
def get_work_order_recheck_photo(request: Request, work_order_id: UUID,
                                 current_user: UserContext = Depends(get_current_user_context)):
    current_user.assert_role("cskh", "technical_lead", "technician")
    with request.app.state.database.get_session() as session:
        order = scoped_work_order(session, current_user, work_order_id)
        if not current_user.matching_grants(frozenset({"cskh", "technical_lead"}), order.building_id):
            _assert_technician(order, current_user)
        photo_id = work_order_recheck_source(session, order).get("resident_recheck_photo_id")
        if not photo_id or not order.service_request_id:
            raise scope_not_found()
        return _recheck_photo_response(session, current_user, request, order.service_request_id,
                                       order.building_id, UUID(photo_id))


@router.get("/work-orders/{work_order_id}/offers/{assignment_id}")
def get_technical_offer(request: Request, work_order_id: UUID, assignment_id: UUID,
                        current_user: UserContext = Depends(get_current_user_context)):
    from app.services.sad_work import assignment_candidate, record_ref

    current_user.assert_role("technician")
    with request.app.state.database.get_session() as session:
        order = scoped_work_order(session, current_user, work_order_id)
        current_user.assert_building_role(order.building_id, "technician")
        row = session.scalar(select(OperationsRecord).where(
            *current_user.scope_conditions(OperationsRecord), OperationsRecord.id == assignment_id,
            OperationsRecord.building_id == order.building_id, OperationsRecord.kind == "WORK_ASSIGNMENT",
            OperationsRecord.data["target_type"].as_string() == "WORK_ORDER",
            OperationsRecord.data["target_id"].as_string() == str(order.id),
            OperationsRecord.status == "APPROVED",
        ))
        if row is None:
            raise scope_not_found()
        roster = record_ref(session, current_user, row, row.data["roster_id"], "ROSTER",
                            ("APPROVED", "IN_PROGRESS"), lock=False)
        staff = record_ref(session, current_user, row, roster.data["staff_id"], "STAFF", lock=False)
        if staff.data["account_id"] != str(current_user.account_id):
            raise scope_not_found()
        assignment_candidate(session, current_user, row, lock=False)
        return {"id": row.id, "version": row.version, "code": order.code,
                "title": order.title, "description": order.description,
                "shift_ends_at": roster.data["ends_at"],
                "assignment_skill_requirement": row.data.get(SKILL_SNAPSHOT)}


def work_order_candidates(session, context, record, checked_at, *, include_eligibility):
    statement = select(Account.id, Account.full_name).join(AccountRole, AccountRole.account_id == Account.id).where(
        Account.tenant_id == context.tenant_id, Account.is_active.is_(True),
        AccountRole.site_id == context.assert_active_site(),
        AccountRole.effective_at(), AccountRole.role == "technician",
    ).distinct().order_by(Account.full_name, Account.id)
    if include_eligibility:
        if record.status not in {"DRAFT", "ASSIGNED"}:
            raise AppError("ERR-STATE-TRANSITION", "Công việc không thể phân công ở trạng thái hiện tại.", 409)
        statement = statement.where(or_(AccountRole.building_id.is_(None), AccountRole.building_id == record.building_id))
    candidates = []
    for person in session.execute(statement).all():
        identity = {"id": person.id, "full_name": person.full_name, "role": "technician"}
        if not include_eligibility:
            candidates.append(WorkOrderAssigneeView(**identity))
            continue
        try:
            _, roster = prepare_direct_assignment(session, context, record, person.id, "WORK_ORDER", as_of=checked_at)
        except AppError as error:
            reason = error.message if error.status_code == 409 else "Hồ sơ hoặc quyền tại tòa nhà đã thay đổi."
            candidates.append(WorkOrderAssigneeView(**identity, eligible=False, reason=reason))
        else:
            candidates.append(WorkOrderAssigneeView(**identity, eligible=True, shift_ends_at=roster.data["ends_at"]))
    return candidates


def is_unassigned_for_dispatch(session, record):
    return record.status == "DRAFT" and record.assigned_to_id is None and not session.scalar(
        select(work_order_assignment_pending()).select_from(WorkOrder).where(WorkOrder.id == record.id),
    )


@router.get("/work-orders/{work_order_id}/assignees", response_model=list[WorkOrderAssigneeView],
            response_model_exclude_unset=True)
def list_work_order_assignees(
    request: Request, response: Response, work_order_id: UUID, include_eligibility: bool = False,
    current_user: UserContext = Depends(get_current_user_context),
):
    response.headers["Cache-Control"] = "private, no-store"
    with request.app.state.database.get_session() as session:
        record = scoped_work_order(session, current_user, work_order_id)
        current_user.assert_building_role(record.building_id, "technical_lead")
        checked_at = utc_now()
        candidates = work_order_candidates(session, current_user, record, checked_at, include_eligibility=include_eligibility)
        if include_eligibility and request.app.state.settings.ai_dispatch_enabled and is_unassigned_for_dispatch(session, record):
            add_dispatch_recommendations(session, current_user, record, candidates, checked_at)
            token = make_dispatch_preview(current_user, record, candidates, request.app.state.settings.auth_secret())
            if token:
                next(person for person in candidates if person.recommendation is not None
                     and person.recommendation.rank == 1).dispatch_preview = token
        return candidates


@router.post("/ai/work-orders/{work_order_id}/recommend-assignees")
def recommend_assignees(
    request: Request, response: Response, work_order_id: UUID,
    current_user: UserContext = Depends(get_current_user_context),
):
    response.headers["Cache-Control"] = "private, no-store"
    with request.app.state.database.get_session() as session:
        record = scoped_work_order(session, current_user, work_order_id)
        current_user.assert_building_role(record.building_id, "technical_lead", "director", "admin")
        now = utc_now()
        target_context = session.execute(work_order_context_query().where(WorkOrder.id == record.id)).one()
        deadline = work_deadline(target_context, now)
        enabled = request.app.state.settings.ai_dispatch_enabled
        candidates = []
        if enabled and is_unassigned_for_dispatch(session, record):
            candidates = work_order_candidates(session, current_user, record, now, include_eligibility=True)
            add_dispatch_recommendations(session, current_user, record, candidates, now, target_context=target_context)
        ranked = sorted((person for person in candidates if person.recommendation), key=lambda person: person.recommendation.rank)
        return {"work_order_id": record.id, "enabled": enabled,
                "sla_remaining_minutes": int((deadline - now).total_seconds() // 60) if deadline else None,
                "dispatch_preview": make_dispatch_preview(current_user, record, ranked, request.app.state.settings.auth_secret()),
                "recommendations": [{
                    "account_id": person.id, "full_name": person.full_name, "shift_ends_at": person.shift_ends_at,
                    **person.recommendation.model_dump(),
                } for person in ranked]}


@router.get("/ai/work-orders/dispatch-metrics")
def get_dispatch_metrics(
    request: Request, response: Response, building_id: UUID, period_days: int = Query(30, ge=1, le=90),
    current_user: UserContext = Depends(get_current_user_context),
):
    from app.services.operational_control import building_scope

    response.headers["Cache-Control"] = "private, no-store"
    with request.app.state.database.get_session() as session:
        building_scope(session, current_user, building_id, ("admin", "director", "technical_lead"))
        return dispatch_metrics(session, current_user, building_id, utc_now(), period_days)


@router.get("/work-orders/{work_order_id}/evidence", response_model=list[AttachmentView])
def list_work_order_evidence(
    request: Request,
    work_order_id: UUID,
    current_user: UserContext = Depends(get_current_user_context),
):
    with request.app.state.database.get_session() as session:
        record = scoped_work_order(session, current_user, work_order_id)
        _assert_work_order_view(current_user, record)
        attachments = session.scalars(select(Attachment).where(
            Attachment.work_order_id == record.id,
            Attachment.is_quarantined.is_(False),
            Attachment.mime_type.in_(("image/png", "image/jpeg")),
        ).order_by(Attachment.created_at, Attachment.id)).all()
        return [AttachmentView.model_validate(attachment) for attachment in attachments]


def _can_check_evidence_photo(context: UserContext, order: WorkOrder) -> bool:
    if order.status == "IN_PROGRESS":
        return order.assigned_to_id == context.account_id and bool(
            context.matching_grants(frozenset({"technician"}), order.building_id)
        )
    return (
        order.status == "WAITING_ACCEPTANCE"
        and order.assigned_to_id != context.account_id
        and bool(context.matching_grants(frozenset({"technical_lead", "cskh"}), order.building_id))
    )


@router.get("/work-orders/{work_order_id}/evidence/quality")
def work_order_photo_check_options(
    request: Request, response: Response, work_order_id: UUID,
    current_user: UserContext = Depends(get_current_user_context),
) -> dict[str, bool]:
    current_user.assert_role("director", "cskh", "technical_lead", "technician")
    response.headers["Cache-Control"] = "private, no-store"
    with request.app.state.database.get_session() as session:
        order = scoped_work_order(session, current_user, work_order_id)
        _assert_work_order_view(current_user, order)
        return {"enabled": request.app.state.settings.ai_evidence_photo_check_enabled
                and _can_check_evidence_photo(current_user, order)}


@router.post("/work-orders/{work_order_id}/evidence/{attachment_id}/quality", response_model=PhotoAssessment)
def work_order_photo_check(
    request: Request, response: Response, work_order_id: UUID, attachment_id: UUID, body: VersionCommand,
    current_user: UserContext = Depends(get_current_user_context),
):
    current_user.assert_role("director", "cskh", "technical_lead", "technician")
    from app.api.assistant import consume_request_budget

    settings = request.app.state.settings
    database = request.app.state.database

    def load_source(session, context):
        order = scoped_work_order(session, context, work_order_id)
        _assert_work_order_view(context, order)
        require_version(order.version, body.expected_version)
        if not _can_check_evidence_photo(context, order):
            raise scope_not_found()
        if not settings.ai_evidence_photo_check_enabled:
            raise AppError("ERR-EVIDENCE-PHOTO-CHECK-DISABLED", "Tính năng kiểm tra ảnh chưa được bật.", 503)
        photo_query = select(Attachment).where(
            Attachment.work_order_id == order.id, Attachment.tenant_id == order.tenant_id,
            Attachment.site_id == order.site_id, Attachment.building_id == order.building_id,
            Attachment.is_quarantined.is_(False), Attachment.mime_type.in_(tuple(IMAGE_FORMATS)),
            Attachment.size_bytes.between(1, MAX_EVIDENCE_BYTES),
        )
        return evidence_photo_snapshot(session, photo_query, attachment_id)

    with database.get_session() as session:
        snapshot = load_source(session, current_user)
        consume_request_budget(session, current_user.account_id)
    assessment = assess_evidence_photo(settings.private_storage_path, *snapshot)
    current_scope = get_current_user_context(request, request.headers.get("Authorization"))
    with database.get_session() as session:
        if load_source(session, current_scope) != snapshot:
            raise AppError("ERR-CONFLICT", "Ảnh đã thay đổi. Hãy tải lại phiếu để kiểm tra.", 409)
    response.headers["Cache-Control"] = "private, no-store"
    return assessment


@router.get("/work-orders/{work_order_id}/cost-lines", response_model=list[CostLineView])
def list_work_order_cost_lines(
    request: Request,
    work_order_id: UUID,
    current_user: UserContext = Depends(get_current_user_context),
):
    with request.app.state.database.get_session() as session:
        record = scoped_work_order(session, current_user, work_order_id)
        if not current_user.matching_grants(frozenset({"accountant"}), record.building_id):
            _assert_work_order_view(current_user, record)
        lines = session.scalars(select(CostLine).where(
            CostLine.work_order_id == record.id,
        ).order_by(CostLine.created_at, CostLine.id)).all()
        return [CostLineView.model_validate(line) for line in lines]


@router.post("/work-orders/{work_order_id}/assign", response_model=WorkOrderView)
def assign_work_order(request: Request, work_order_id: UUID, body: WorkOrderAssign,
                      current_user: UserContext = Depends(get_current_user_context)):
    current_user.assert_role("technical_lead")
    with request.app.state.database.get_session() as session:
        from app.services.operational_control import financial_lock
        financial_lock(session, current_user)
        record = scoped_work_order(session, current_user, work_order_id, lock=True)
        current_user.assert_building_role(record.building_id, "technical_lead")
        require_version(record.version, body.expected_version)
        if record.status not in {"DRAFT", "ASSIGNED"}:
            raise AppError("ERR-STATE-TRANSITION", "Công việc không thể phân công ở trạng thái hiện tại.", 409)
        if body.expected_skill_rule_version is not None:
            required, source = current_work_order_skill(session, record)
            require_version(required.version if required else 0, body.expected_skill_rule_version)
            if "expected_skill_source" in body.model_fields_set and source != body.expected_skill_source:
                raise AppError("ERR-CONFLICT", "Loại thiết bị của phiếu đã thay đổi. Hãy tải lại rồi thử lại.", 409)
        assignee = session.scalar(select(Account).join(AccountRole).where(
            Account.id == body.assignee_id,
            Account.tenant_id == current_user.tenant_id,
            Account.is_active.is_(True),
            AccountRole.site_id == current_user.assert_active_site(),
            AccountRole.effective_at(), AccountRole.role == "technician",
        ))
        if assignee is None:
            raise scope_not_found()
        evaluation = None
        if is_unassigned_for_dispatch(session, record):
            now = utc_now()
            enabled = request.app.state.settings.ai_dispatch_enabled
            candidates = work_order_candidates(session, current_user, record, now, include_eligibility=True)
            workloads = add_dispatch_recommendations(session, current_user, record, candidates, now, rank_enabled=False)
            ids = displayed_recommendations(current_user, record, body.dispatch_preview,
                                             request.app.state.settings.auth_secret()) if enabled else []
            evaluation = dispatch_decision_evidence(record, ids, workloads, assignee.id, now, enabled)
        from app.services.sad_work import queue_direct_assignment
        assignment = queue_direct_assignment(session, current_user, record, assignee.id, 'WORK_ORDER')
        before = {"status": record.status, "assigned_to_id": str(record.assigned_to_id) if record.assigned_to_id else None}
        # The coordinator keeps ownership until the candidate accepts the dossier.
        record.updated_by_id = current_user.account_id
        record.version += 1
        assignment.data = {**assignment.data, 'target_version': record.version}
        audit(session, current_user, request, event_type="WorkOrderAssigned", action="assign",
              resource_type="WorkOrder", resource_id=record.id, building_id=record.building_id,
              before=before, after={"status": record.status, "assigned_to_id": before['assigned_to_id'],
                                    "pending_assignee_id": str(assignee.id),
                                    SKILL_SNAPSHOT: assignment.data.get(SKILL_SNAPSHOT),
                                    SKILL_SOURCE: assignment.data.get(SKILL_SOURCE),
                                    "dispatch_evaluation": evaluation})
        emit(session, current_user, request, event_type="WorkOrderAssigned",
             resource_type="WorkOrder", resource_id=record.id,
             payload={"pending_assignee_id": str(assignee.id), "acceptance_status": "PENDING"})
        notify_technical_work(session, current_user, request, record, OFFER, assignee.id, assignment=assignment)
        session.commit()
        return _work_order_view(session, record)


@router.post("/work-orders/{work_order_id}/start", response_model=WorkOrderView)
def start_work_order(request: Request, work_order_id: UUID, body: VersionCommand,
                     current_user: UserContext = Depends(get_current_user_context)):
    with request.app.state.database.get_session() as session:
        from app.services.operational_control import financial_lock
        financial_lock(session, current_user)
        record = scoped_work_order(session, current_user, work_order_id, lock=True)
        _assert_technician(record, current_user)
        from app.services.sad_work import require_work_ack
        require_work_ack(session, record, current_user, 'WORK_ORDER')
        require_version(record.version, body.expected_version)
        if record.status not in {"ASSIGNED", "ON_HOLD"}:
            raise AppError("ERR-STATE-TRANSITION", "Công việc chưa sẵn sàng để bắt đầu.", 409)
        record.status = "IN_PROGRESS"
        record.updated_by_id = current_user.account_id
        record.version += 1
        if record.maintenance_occurrence_id:
            from app.models.maintenance import MaintenanceOccurrence
            occurrence = session.get(MaintenanceOccurrence, record.maintenance_occurrence_id)
            occurrence.status = "IN_PROGRESS"
            occurrence.updated_by_id = current_user.account_id
            occurrence.version += 1
        audit(session, current_user, request, event_type="WorkOrderStarted", action="start",
              resource_type="WorkOrder", resource_id=record.id, building_id=record.building_id,
              after={"status": record.status})
        session.commit()
        return _work_order_view(session, record)


@router.patch("/work-orders/{work_order_id}/checklist/{item_id}", response_model=ChecklistItemView)
def update_checklist_item(request: Request, work_order_id: UUID, item_id: UUID,
                          body: ChecklistUpdate,
                          current_user: UserContext = Depends(get_current_user_context)):
    with request.app.state.database.get_session() as session:
        record = scoped_work_order(session, current_user, work_order_id, lock=True)
        _assert_technician(record, current_user)
        if record.status != "IN_PROGRESS":
            raise AppError("ERR-STATE-TRANSITION", "Checklist chỉ cập nhật khi công việc đang thực hiện.", 409)
        item = session.scalar(select(WorkOrderChecklistItem).where(
            WorkOrderChecklistItem.id == item_id,
            WorkOrderChecklistItem.work_order_id == record.id,
        ).with_for_update())
        if item is None:
            raise scope_not_found()
        require_version(item.version, body.expected_version)
        before_item = {"is_completed": item.is_completed, "result": item.result}
        item.is_completed = body.is_completed
        item.result = body.result.strip() if body.result else None
        item.completed_by_id = current_user.account_id if body.is_completed else None
        item.completed_at = utc_now() if body.is_completed else None
        item.version += 1
        record.updated_by_id = current_user.account_id
        record.version += 1
        audit(session, current_user, request, event_type="WorkOrderChecklistUpdated",
              action="checklist-update", resource_type="WorkOrderChecklistItem",
              resource_id=item.id, building_id=record.building_id,
              before=before_item,
              after={"is_completed": item.is_completed, "result": item.result})
        session.commit()
        return ChecklistItemView.model_validate(item)


@router.post("/work-orders/{work_order_id}/evidence", response_model=AttachmentView, status_code=201)
async def upload_work_order_evidence(
    request: Request,
    work_order_id: UUID,
    current_user: UserContext = Depends(get_current_user_context),
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    file_name: str | None = Header(None, alias="X-File-Name"),
    evidence_stage: Literal["BEFORE", "AFTER", "GENERAL"] = Header("GENERAL", alias="X-Evidence-Stage"),
):
    # Authorize the target before spending work on untrusted file content.
    with request.app.state.database.get_session() as session:
        record = scoped_work_order(session, current_user, work_order_id)
        _assert_technician(record, current_user)
        if record.status != "IN_PROGRESS":
            raise AppError("ERR-STATE-TRANSITION", "Chỉ tải bằng chứng khi công việc đang thực hiện.", 409)

    buffered = bytearray()
    async for chunk in request.stream():
        if len(buffered) + len(chunk) > MAX_EVIDENCE_BYTES:
            raise AppError("ERR-FILE-REJECTED", "Ảnh không đúng loại, nội dung hoặc giới hạn kích thước.", 422)
        buffered.extend(chunk)
    content = bytes(buffered)
    claimed_mime = (request.headers.get("content-type") or "").split(";", 1)[0].lower()
    safe_name = Path(file_name or "evidence").name
    rejection_reason = None
    if safe_name != (file_name or "evidence") or safe_name in {"", ".", ".."}:
        safe_name = "rejected-evidence.bin"
        rejection_reason = "unsafe-file-name"
    try:
        detected_mime = validate_image_evidence(content, claimed_mime)
    except ImageEvidenceError:
        detected_mime = None
        rejection_reason = rejection_reason or "content-or-mime-not-allowed"
    digest = hashlib.sha256(content).hexdigest()
    payload = {
        "work_order_id": str(work_order_id),
        "sha256": digest,
        "mime_type": detected_mime or claimed_mime,
    }
    if evidence_stage != "GENERAL":
        payload["evidence_stage"] = evidence_stage
    current_user = get_current_user_context(request, request.headers.get("Authorization"))
    with request.app.state.database.get_session() as session:
        lock_idempotency_key(session, current_user, operation="work-order.evidence", key=idempotency_key)
        record = scoped_work_order(session, current_user, work_order_id, lock=True)
        _assert_technician(record, current_user)
        replay = idempotency_replay(session, current_user, operation="work-order.evidence",
                                    key=idempotency_key, payload=payload)
        if replay:
            if replay.response_status == 422:
                raise AppError("ERR-FILE-QUARANTINED", "Tệp không an toàn và đã bị chặn.", 422)
            return AttachmentView.model_validate(_load_attachment(session, current_user, replay.resource_id, record.id))
        if record.status != "IN_PROGRESS":
            raise AppError("ERR-STATE-TRANSITION", "Chỉ tải bằng chứng khi công việc đang thực hiện.", 409)
        is_quarantined = rejection_reason is not None
        if is_quarantined:
            storage_key = f"quarantine/{record.tenant_id}/{record.site_id}/{uuid4().hex}.bin"
            stored_mime = "application/octet-stream"
        else:
            extension = ".png" if detected_mime == "image/png" else ".jpg"
            storage_key = f"{record.tenant_id}/{record.site_id}/{uuid4().hex}{extension}"
            stored_mime = detected_mime
        target = write_private_bytes(request.app.state.settings.private_storage_path, storage_key, content)
        try:
            attachment = Attachment(
                tenant_id=record.tenant_id,
                site_id=record.site_id,
                building_id=record.building_id,
                work_order_id=record.id,
                evidence_stage=evidence_stage,
                uploaded_by_id=current_user.account_id,
                original_name=safe_name,
                storage_key=storage_key,
                mime_type=stored_mime,
                size_bytes=len(content),
                sha256=digest,
                is_quarantined=is_quarantined,
            )
            session.add(attachment)
            session.flush()
            event_type = "AttachmentQuarantined" if is_quarantined else "WorkOrderEvidenceAdded"
            audit(session, current_user, request, event_type=event_type,
                  action="quarantine" if is_quarantined else "upload",
                  resource_type="Attachment", resource_id=attachment.id,
                  building_id=record.building_id,
                  after={
                      "mime_type": attachment.mime_type,
                      "size_bytes": attachment.size_bytes,
                      "sha256": attachment.sha256,
                      "quarantine_reason": rejection_reason,
                  })
            if is_quarantined:
                emit(session, current_user, request, event_type="AttachmentQuarantined",
                     resource_type="Attachment", resource_id=attachment.id,
                     payload={"reason": rejection_reason, "work_order_id": str(record.id)})
            remember_idempotency(session, current_user, operation="work-order.evidence",
                                 key=idempotency_key, payload=payload,
                                 resource_type="Attachment", resource_id=attachment.id,
                                 response_status=422 if is_quarantined else 201)
            session.commit()
        except Exception:
            target.unlink(missing_ok=True)
            raise
        if is_quarantined:
            raise AppError("ERR-FILE-QUARANTINED", "Tệp không an toàn và đã bị chặn.", 422)
        return AttachmentView.model_validate(attachment)


@router.get("/attachments/{attachment_id}/signed-link", response_model=SignedAttachmentLink)
def create_attachment_signed_link(
    request: Request,
    attachment_id: UUID,
    current_user: UserContext = Depends(get_current_user_context),
):
    with request.app.state.database.get_session() as session:
        attachment, work_order = _authorized_attachment(session, current_user, attachment_id)
        ttl = request.app.state.settings.attachment_link_ttl_seconds
        token = create_token({
            "sub": str(current_user.account_id),
            "active_site_id": str(current_user.assert_active_site()),
            "purpose": "attachment-download",
            "attachment_id": str(attachment.id),
            "tenant_id": str(current_user.tenant_id),
            "building_id": str(work_order.building_id),
        }, request.app.state.settings.auth_secret(), expires_in_seconds=ttl)
        expires_at = utc_now() + timedelta(seconds=ttl)
        audit(session, current_user, request, event_type="AttachmentSignedLinkIssued",
              action="signed-link", resource_type="Attachment", resource_id=attachment.id,
              building_id=work_order.building_id,
              after={"expires_at": expires_at.isoformat()})
        session.commit()
        return SignedAttachmentLink(
            url=f"/api/v1/attachments/{attachment.id}/content?signed_token={token}",
            expires_at=expires_at,
        )


@router.get("/attachments/{attachment_id}/content")
def download_attachment(
    request: Request,
    attachment_id: UUID,
    signed_token: str = Query(..., min_length=1, max_length=16384),
    current_user: UserContext = Depends(get_current_user_context),
):
    with request.app.state.database.get_session() as session:
        attachment, work_order = _authorized_attachment(session, current_user, attachment_id)
        _assert_signed_attachment_token(
            request, signed_token, attachment, work_order, current_user,
        )
        target = verified_private_path(
            request.app.state.settings.private_storage_path, attachment.storage_key,
            attachment.sha256, attachment.size_bytes,
        )
        if target is None:
            raise scope_not_found()
        audit(session, current_user, request, event_type="AttachmentDownloaded", action="download",
              resource_type="Attachment", resource_id=attachment.id,
              building_id=work_order.building_id)
        session.commit()
        return FileResponse(target, media_type=attachment.mime_type,
                            filename=attachment.original_name,
                            headers={"Cache-Control": "private, no-store"})


@router.post("/work-orders/{work_order_id}/cost-lines", response_model=CostLineView, status_code=201)
def create_cost_line(
    request: Request,
    work_order_id: UUID,
    body: CostLineCreate,
    current_user: UserContext = Depends(get_current_user_context),
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
):
    payload = body.model_dump(mode="json") | {"work_order_id": str(work_order_id)}
    with request.app.state.database.get_session() as session:
        replay = idempotency_replay(session, current_user, operation="cost-line.create",
                                    key=idempotency_key, payload=payload)
        if replay:
            line = session.get(CostLine, replay.resource_id)
            charge_id = session.scalar(select(PendingCharge.id).where(PendingCharge.cost_line_id == line.id))
            return CostLineView.model_validate(line).model_copy(update={"pending_charge_id": charge_id})
        record = scoped_work_order(session, current_user, work_order_id)
        if "technician" in current_user.roles and record.assigned_to_id == current_user.account_id:
            pass
        else:
            current_user.assert_building_role(record.building_id, "technical_lead")
        if record.status not in {"IN_PROGRESS", "WAITING_ACCEPTANCE"}:
            raise AppError("ERR-STATE-TRANSITION", "Chi phí chỉ ghi nhận khi công việc đang thực hiện.", 409)
        from app.models.maintenance import Asset, MaintenanceOccurrence, MaintenancePlan
        asset_id = record.asset_id
        if not asset_id and record.maintenance_occurrence_id:
            asset_id = session.scalar(select(MaintenancePlan.asset_id).join(MaintenanceOccurrence, MaintenanceOccurrence.plan_id == MaintenancePlan.id).where(MaintenanceOccurrence.id == record.maintenance_occurrence_id))
        asset = session.get(Asset, asset_id) if asset_id else None
        if asset and asset.warranty_until and utc_now().date() <= asset.warranty_until:
            decision = (record.asset_snapshot or {}).get('decision', {})
            if not decision.get('evidence_reference') or decision.get('warranty_decision') not in ('PROVIDER', 'MANAGEMENT'):
                raise AppError('ERR-ASSET-WARRANTY-DECISION', 'Tài sản còn bảo hành; cần quyết định trách nhiệm trước ghi chi phí.', 409)
            if decision['warranty_decision'] == 'PROVIDER' and body.cost_bearer == 'RESIDENT':
                raise AppError('ERR-ASSET-WARRANTY-BEARER', 'Không chuyển khoản thuộc bảo hành NCC sang cư dân.', 409)
        if body.cost_bearer == "RESIDENT":
            if body.evidence_attachment_id is None:
                raise AppError("ERR-CHECKLIST-INCOMPLETE", "Chi phí cư dân cần bằng chứng.", 422)
            _load_attachment(session, current_user, body.evidence_attachment_id, record.id)
        line = CostLine(
            work_order_id=record.id,
            description=body.description.strip(),
            amount_vnd=body.amount_vnd,
            cost_bearer=body.cost_bearer,
            status="SUBMITTED",
            evidence_attachment_id=body.evidence_attachment_id,
            created_by_id=current_user.account_id,
            updated_by_id=current_user.account_id,
        )
        session.add(line)
        session.flush()
        charge = None
        if line.cost_bearer == "RESIDENT":
            charge = PendingCharge(cost_line_id=line.id, status="SUBMITTED",
                                    submitted_by_id=current_user.account_id)
            session.add(charge)
            session.flush()
        audit(session, current_user, request, event_type="CostLineSubmitted", action="submit",
              resource_type="CostLine", resource_id=line.id, building_id=record.building_id,
              after={"cost_bearer": line.cost_bearer, "amount_vnd": line.amount_vnd})
        emit(session, current_user, request, event_type="CostLineSubmitted",
             resource_type="CostLine", resource_id=line.id,
             payload={"pending_charge_id": str(charge.id) if charge else None})
        remember_idempotency(session, current_user, operation="cost-line.create",
                             key=idempotency_key, payload=payload,
                             resource_type="CostLine", resource_id=line.id, response_status=201)
        session.commit()
        return CostLineView.model_validate(line).model_copy(
            update={"pending_charge_id": charge.id if charge else None},
        )


def _scoped_charge(session, context: UserContext, charge_id: UUID, *, lock: bool = False):
    statement = select(PendingCharge, CostLine, WorkOrder).join(
        CostLine, PendingCharge.cost_line_id == CostLine.id,
    ).join(WorkOrder, CostLine.work_order_id == WorkOrder.id).where(
        PendingCharge.id == charge_id,
        *context.scope_conditions(WorkOrder),
    )
    if lock:
        statement = statement.with_for_update()
    result = session.execute(statement).one_or_none()
    if result is None:
        raise scope_not_found()
    return result


@router.post("/pending-charges/{charge_id}/decision", response_model=PendingChargeView)
def decide_pending_charge(request: Request, charge_id: UUID, body: ChargeDecision,
                          current_user: UserContext = Depends(get_current_user_context)):
    current_user.assert_role("accountant")
    with request.app.state.database.get_session() as session:
        charge, _, work_order = _scoped_charge(session, current_user, charge_id, lock=True)
        current_user.assert_building_role(work_order.building_id, "accountant")
        require_version(charge.version, body.expected_version)
        if charge.submitted_by_id == current_user.account_id:
            audit(session, current_user, request, event_type="PermissionDenied", action="approve",
                  resource_type="PendingCharge", resource_id=charge.id,
                  building_id=work_order.building_id, before={"status": charge.status},
                  reason="self-approval blocked")
            session.commit()
            raise AppError("ERR-SOD-SELF-APPROVE", "Người tạo không thể tự duyệt.", 403)
        if charge.status != "SUBMITTED":
            raise AppError("ERR-STATE-TRANSITION", "Khoản phí không ở trạng thái chờ duyệt.", 409)
        before = {"status": charge.status}
        charge.status = "APPROVED" if body.decision == "APPROVE" else "REJECTED"
        charge.reviewed_by_id = current_user.account_id
        charge.reviewed_at = utc_now()
        charge.review_reason = body.reason.strip() if body.reason else None
        charge.version += 1
        audit(session, current_user, request,
              event_type="PendingChargeApproved" if charge.status == "APPROVED" else "PendingChargeRejected",
              action=body.decision.lower(), resource_type="PendingCharge", resource_id=charge.id,
              building_id=work_order.building_id, before=before, after={"status": charge.status},
              reason=charge.review_reason)
        emit(session, current_user, request,
             event_type="PendingChargeApproved" if charge.status == "APPROVED" else "PendingChargeRejected",
             resource_type="PendingCharge", resource_id=charge.id, payload={"status": charge.status})
        session.commit()
        return PendingChargeView.model_validate(charge)


@router.post("/pending-charges/{charge_id}/post", response_model=PendingChargeView)
def post_pending_charge(request: Request, charge_id: UUID, body: ChargePost,
                        current_user: UserContext = Depends(get_current_user_context),
                        idempotency_key: str = Header(..., alias="Idempotency-Key")):
    current_user.assert_role("accountant")
    payload = body.model_dump(mode="json") | {"charge_id": str(charge_id)}
    with request.app.state.database.get_session() as session:
        replay = idempotency_replay(session, current_user, operation="pending-charge.post",
                                    key=idempotency_key, payload=payload)
        if replay:
            charge, _, _ = _scoped_charge(session, current_user, replay.resource_id)
            return PendingChargeView.model_validate(charge)
        charge, line, work_order = _scoped_charge(session, current_user, charge_id, lock=True)
        current_user.assert_building_role(work_order.building_id, "accountant")
        require_version(charge.version, body.expected_version)
        if charge.status != "APPROVED":
            raise AppError("ERR-STATE-TRANSITION", "Chỉ khoản đã duyệt mới được ghi nhận posting.", 409)
        session.add(InvoiceItem(
            tenant_id=work_order.tenant_id,
            site_id=work_order.site_id,
            pending_charge_id=charge.id,
            posting_reference=body.posting_reference.strip(),
            amount_vnd=line.amount_vnd,
            created_by_id=current_user.account_id,
        ))
        charge.status = "POSTED"
        charge.posted_at = utc_now()
        charge.version += 1
        audit(session, current_user, request, event_type="PendingChargePosted", action="post-anchor",
              resource_type="PendingCharge", resource_id=charge.id, building_id=work_order.building_id,
              before={"status": "APPROVED"}, after={"status": charge.status,
                                                    "posting_reference": body.posting_reference})
        emit(session, current_user, request, event_type="PendingChargePosted",
             resource_type="PendingCharge", resource_id=charge.id,
             payload={"posting_reference": body.posting_reference})
        remember_idempotency(session, current_user, operation="pending-charge.post",
                             key=idempotency_key, payload=payload,
                             resource_type="PendingCharge", resource_id=charge.id,
                             response_status=200)
        session.commit()
        return PendingChargeView.model_validate(charge)


@router.post("/work-orders/{work_order_id}/submit", response_model=WorkOrderView)
def submit_work_order(request: Request, work_order_id: UUID, body: WorkOrderSubmit,
                      current_user: UserContext = Depends(get_current_user_context)):
    with request.app.state.database.get_session() as session:
        record = scoped_work_order(session, current_user, work_order_id, lock=True)
        _assert_technician(record, current_user)
        require_version(record.version, body.expected_version)
        if record.status != "IN_PROGRESS":
            raise AppError("ERR-STATE-TRANSITION", "Công việc chưa ở trạng thái có thể gửi nghiệm thu.", 409)
        incomplete = session.scalar(select(func.count(WorkOrderChecklistItem.id)).where(
            WorkOrderChecklistItem.work_order_id == record.id,
            WorkOrderChecklistItem.is_required.is_(True),
            WorkOrderChecklistItem.is_completed.is_(False),
        )) or 0
        evidence = session.scalar(select(func.count(Attachment.id)).where(
            Attachment.work_order_id == record.id,
            Attachment.is_quarantined.is_(False),
            Attachment.mime_type.in_(("image/png", "image/jpeg")),
        )) or 0
        evidence_required = True
        if record.maintenance_occurrence_id:
            from app.models.maintenance import MaintenanceOccurrence, MaintenancePlan
            evidence_required = session.scalar(select(MaintenancePlan.evidence_required).join(
                MaintenanceOccurrence, MaintenanceOccurrence.plan_id == MaintenancePlan.id,
            ).where(MaintenanceOccurrence.id == record.maintenance_occurrence_id))
            if evidence_required is None:
                raise AppError("ERR-MNT-INTEGRITY", "Công việc bảo trì thiếu liên kết hợp lệ.", 409)
        if incomplete or (evidence_required and not evidence):
            raise AppError("ERR-CHECKLIST-INCOMPLETE",
                           "Hãy hoàn thành checklist và thêm ảnh trước khi gửi nghiệm thu.", 422)
        record.status = "WAITING_ACCEPTANCE"
        record.result_summary = body.result_summary.strip()
        record.updated_by_id = current_user.account_id
        record.version += 1
        audit(session, current_user, request, event_type="WorkOrderSubmitted", action="submit",
              resource_type="WorkOrder", resource_id=record.id, building_id=record.building_id,
              before={"status": "IN_PROGRESS"}, after={"status": record.status, "version": record.version})
        notify_reviewers(session, current_user, request, record)
        session.commit()
        return _work_order_view(session, record)


@router.post("/work-orders/{work_order_id}/accept", response_model=WorkOrderView)
def accept_work_order(request: Request, work_order_id: UUID, body: WorkOrderAccept,
                      current_user: UserContext = Depends(get_current_user_context)):
    with request.app.state.database.get_session() as session:
        record, parent = lock_work_order_and_request(session, current_user, work_order_id)
        require_version(record.version, body.expected_version)
        if record.status != "WAITING_ACCEPTANCE":
            raise AppError("ERR-STATE-TRANSITION", "Công việc chưa chờ nghiệm thu.", 409)
        if record.assigned_to_id == current_user.account_id:
            raise AppError("ERR-SOD-SELF-APPROVE", "Người thực hiện không thể tự nghiệm thu.", 403)
        if body.mode == "PROXY":
            current_user.assert_building_role(record.building_id, "cskh")
            if parent is None:
                raise AppError("ERR-FORBIDDEN", "CSKH chỉ nghiệm thu hộ công việc từ yêu cầu cư dân.", 403)
            _load_attachment(session, current_user, body.evidence_id, record.id)
        else:
            current_user.assert_building_role(record.building_id, "technical_lead")
            if body.evidence_id is not None:
                _load_attachment(session, current_user, body.evidence_id, record.id)
        record.status = "COMPLETED"
        record.accepted_by_id = current_user.account_id
        record.acceptance_mode = body.mode
        record.acceptance_reason = body.reason.strip() if body.reason else None
        record.acceptance_evidence_id = body.evidence_id
        record.completed_at = utc_now()
        record.updated_by_id = current_user.account_id
        record.version += 1
        if parent is not None:
            recalculate_request_state(session, parent, current_user, request)
        else:
            from app.models.maintenance import MaintenanceOccurrence
            occurrence = session.scalar(select(MaintenanceOccurrence).where(
                MaintenanceOccurrence.id == record.maintenance_occurrence_id,
            ).with_for_update())
            complete_maintenance(session, occurrence, record,
                                 performed_by_id=record.assigned_to_id,
                                 accepted_by_id=current_user.account_id)
            emit(session, current_user, request, event_type="MaintenanceCompleted",
                 resource_type="MaintenanceOccurrence", resource_id=occurrence.id,
                 payload={"work_order_id": str(record.id)})
        audit(session, current_user, request, event_type="WorkOrderCompleted", action="accept",
              resource_type="WorkOrder", resource_id=record.id, building_id=record.building_id,
              before={"status": "WAITING_ACCEPTANCE"},
              after={"status": record.status, "acceptance_mode": body.mode},
              reason=record.acceptance_reason)
        emit(session, current_user, request, event_type="WorkOrderCompleted",
             resource_type="WorkOrder", resource_id=record.id,
             payload={"acceptance_mode": body.mode})
        session.commit()
        return _work_order_view(session, record)


@router.post("/work-orders/{work_order_id}/request-rework", response_model=WorkOrderView)
def request_work_order_rework(request: Request, work_order_id: UUID, body: ReasonCommand,
                              current_user: UserContext = Depends(get_current_user_context)):
    reason = body.reason.strip()
    if len(reason) < 3:
        raise AppError("ERR-VALIDATION", "Ghi rõ nội dung cần làm lại.", 422)
    with request.app.state.database.get_session() as session:
        record = scoped_work_order(session, current_user, work_order_id, lock=True)
        current_user.assert_building_role(record.building_id, "technical_lead")
        require_version(record.version, body.expected_version)
        if record.status != "WAITING_ACCEPTANCE":
            raise AppError("ERR-STATE-TRANSITION", "Công việc chưa chờ nghiệm thu.", 409)
        if record.assigned_to_id == current_user.account_id:
            raise AppError("ERR-SOD-SELF-APPROVE", "Người thực hiện không thể tự yêu cầu làm lại.", 403)
        record.status = "IN_PROGRESS"
        record.updated_by_id = current_user.account_id
        record.version += 1
        audit(session, current_user, request, event_type="WorkOrderReworkRequested", action="request-rework",
              resource_type="WorkOrder", resource_id=record.id, building_id=record.building_id,
              before={"status": "WAITING_ACCEPTANCE"}, after={"status": record.status, "version": record.version},
              reason=reason)
        recipient = session.scalar(select(Account.id).where(
            Account.id == record.assigned_to_id, Account.tenant_id == record.tenant_id, Account.is_active.is_(True)))
        if recipient is not None:
            notify_technical_work(session, current_user, request, record, REWORK, recipient, reason=reason)
        session.commit()
        return _work_order_view(session, record)


@router.post("/work-orders/{work_order_id}/cancel", response_model=WorkOrderView)
def cancel_work_order(request: Request, work_order_id: UUID, body: ReasonCommand,
                      current_user: UserContext = Depends(get_current_user_context)):
    current_user.assert_role("technical_lead")
    with request.app.state.database.get_session() as session:
        record, parent = lock_work_order_and_request(session, current_user, work_order_id)
        current_user.assert_building_role(record.building_id, "technical_lead")
        require_version(record.version, body.expected_version)
        if record.status in {"CLOSED", "CANCELLED"}:
            raise AppError("ERR-STATE-TRANSITION", "Công việc đã ở trạng thái kết thúc.", 409)
        before = record.status
        reverse_posted_charges(session, current_user, request, record, body.reason.strip())
        for charge in session.scalars(select(PendingCharge).join(CostLine).where(
            CostLine.work_order_id == record.id,
            PendingCharge.status.in_(("SUBMITTED", "APPROVED", "REJECTED")),
        ).with_for_update()):
            charge.status = "CANCELLED"
            charge.version += 1
        for line in session.scalars(select(CostLine).where(
            CostLine.work_order_id == record.id,
            CostLine.status.in_(("DRAFT", "SUBMITTED")),
        ).with_for_update()):
            line.status = "CANCELLED"
            line.updated_by_id = current_user.account_id
            line.version += 1
        record.status = "CANCELLED"
        record.cancelled_reason = body.reason.strip()
        record.updated_by_id = current_user.account_id
        record.version += 1
        if parent is not None:
            recalculate_request_state(session, parent, current_user, request)
        audit(session, current_user, request, event_type="WorkOrderCancelled", action="cancel",
              resource_type="WorkOrder", resource_id=record.id, building_id=record.building_id,
              before={"status": before}, after={"status": record.status},
              reason=record.cancelled_reason)
        if parent is not None:
            recheck = resident_recheck_view(session, current_user, parent)
            if recheck and recheck.state == "REDISPATCH" and recheck.work_order_id == record.id:
                notify_request_followup(session, current_user, request, parent, REDISPATCH_NOTICE)
        session.commit()
        return _work_order_view(session, record)


@router.post("/work-orders/{work_order_id}/reopen", response_model=WorkOrderView)
def reopen_work_order(request: Request, work_order_id: UUID, body: ReasonCommand,
                      current_user: UserContext = Depends(get_current_user_context)):
    current_user.assert_role("technical_lead")
    with request.app.state.database.get_session() as session:
        record, parent = lock_work_order_and_request(session, current_user, work_order_id)
        current_user.assert_building_role(record.building_id, "technical_lead")
        require_version(record.version, body.expected_version)
        if record.status not in {"COMPLETED", "CLOSED", "CANCELLED"}:
            raise AppError("ERR-STATE-TRANSITION", "Chỉ công việc đã kết thúc mới được mở lại.", 409)
        if record.maintenance_occurrence_id:
            raise AppError("ERR-MNT-REOPEN", "Bảo trì đã nghiệm thu cần tạo occurrence điều chỉnh mới.", 409)
        if parent is not None:
            ensure_no_pending_recheck(session, current_user, parent)
            if record.status == "CANCELLED" and work_order_recheck_source(session, record):
                raise AppError("ERR-RECHECK-REDISPATCH", "Chuyển phiếu thay thế từ hồ sơ gốc để giữ lịch sử kiểm tra lại.", 409)
        before = record.status
        reverse_posted_charges(session, current_user, request, record, body.reason.strip())
        record.status = "IN_PROGRESS"
        record.accepted_by_id = None
        record.acceptance_mode = None
        record.acceptance_reason = None
        record.acceptance_evidence_id = None
        record.completed_at = None
        record.closed_at = None
        record.cancelled_reason = None
        record.updated_by_id = current_user.account_id
        record.version += 1
        if parent is not None:
            recalculate_request_state(session, parent, current_user, request)
        audit(session, current_user, request, event_type="WorkOrderReopened", action="reopen",
              resource_type="WorkOrder", resource_id=record.id, building_id=record.building_id,
              before={"status": before}, after={"status": record.status, "version": record.version},
              reason=body.reason.strip())
        session.commit()
        return _work_order_view(session, record)


@router.post("/work-orders/{work_order_id}/close", response_model=WorkOrderView)
def close_work_order(request: Request, work_order_id: UUID, body: WorkOrderClose,
                     current_user: UserContext = Depends(get_current_user_context)):
    with request.app.state.database.get_session() as session:
        record, parent = lock_work_order_and_request(session, current_user, work_order_id)
        if parent is None:
            current_user.assert_building_role(record.building_id, "technical_lead")
        else:
            current_user.assert_building_role(record.building_id, "technical_lead", "cskh")
        require_version(record.version, body.expected_version)
        if record.status != "COMPLETED":
            raise AppError("ERR-STATE-TRANSITION", "Chỉ công việc đã nghiệm thu mới được đóng.", 409)
        record.status = "CLOSED"
        record.closed_at = utc_now()
        record.updated_by_id = current_user.account_id
        record.version += 1
        if parent is not None:
            recalculate_request_state(session, parent, current_user, request)
            if body.csat_score is not None:
                current_user.assert_building_role(record.building_id, "cskh")
                parent.csat_score = body.csat_score
        audit(session, current_user, request, event_type="WorkOrderClosed", action="close",
              resource_type="WorkOrder", resource_id=record.id, building_id=record.building_id,
              before={"status": "COMPLETED"}, after={"status": record.status})
        session.commit()
        return _work_order_view(session, record)


def _duplicate_close_records(session, context, request_id, body):
    visible = scoped_service_request(session, context, request_id)
    context.assert_building_role(visible.building_id, "cskh")
    linked_id = visible.linked_request_id
    ids = {request_id, linked_id} if linked_id else {request_id}
    locked = _lock_request_records(session, context, visible.building_id, ids)
    record = locked[request_id]
    require_version(record.version, body.expected_version)
    linked = locked.get(linked_id)
    if (record.link_type != "DUPLICATE" or linked is None or linked.id == record.id
            or record.linked_request_id != linked.id or linked.linked_request_id is not None
            or not can_mark_as_duplicate(session, record)):
        raise AppError("ERR-DUPLICATE-CLOSE-STATE", "Phản ánh này không còn đủ điều kiện để đóng theo liên kết trùng.", 409)
    require_version(linked.version, body.expected_linked_version)
    if linked.status != "CLOSED":
        raise AppError("ERR-DUPLICATE-ROOT-OPEN", "Chỉ được đóng phản ánh trùng sau khi phản ánh gốc đã đóng.", 409)
    if session.scalar(select(open_request_complaints(record).exists())):
        raise AppError("ERR-DUPLICATE-CLOSE-STATE", "Cần giải quyết khiếu nại trước khi đóng phản ánh trùng.", 409)
    return record, linked


@router.post("/service-requests/{request_id}/close", response_model=ServiceRequestView)
def close_service_request(request: Request, request_id: UUID, body: ServiceRequestClose,
                          current_user: UserContext = Depends(get_current_user_context)):
    current_user.assert_role("cskh")
    with request.app.state.database.get_session() as session:
        linked = None
        if body.expected_linked_version is not None:
            record, linked = _duplicate_close_records(session, current_user, request_id, body)
        else:
            record = scoped_service_request(session, current_user, request_id, lock=True)
            current_user.assert_building_role(record.building_id, "cskh")
            require_version(record.version, body.expected_version)
            if record.status != "RESOLVED":
                raise AppError("ERR-STATE-TRANSITION", "Chỉ yêu cầu đã giải quyết mới được đóng.", 409)
        ensure_no_pending_recheck(session, current_user, record)
        summary = (body.resident_result or "").strip()
        if linked is not None and record.unit_id is not None and len(summary) < 3:
            raise AppError("ERR-DUPLICATE-RESULT", "Nhập kết quả riêng gửi cư dân của phản ánh trùng.", 422)
        recheck = resident_recheck_view(session, current_user, record)
        if recheck and recheck.state == "REDISPATCH":
            raise AppError("ERR-RECHECK-REDISPATCH", "Chuyển phiếu thay thế trước khi công bố kết quả.", 409)
        if recheck and recheck.state == "ACCEPTED":
            routing = extract_routing(record)
            routed_result = routing["routing_department"] in NON_TECHNICAL_DEPARTMENTS
            ready = routing["routing_status"] == "RESOLVED" if routed_result else bool(recheck.work_order_id)
            if not ready or len(summary) < 3:
                raise AppError("ERR-RECHECK-RESULT", "Cần kết quả kiểm tra lại và nội dung công bố cho cư dân.", 422)
        if body.resident_photo_id is not None:
            photo = result_photo(session, current_user, record, body.resident_photo_id) if record.unit_id else None
            if photo is None or (photo.cleaning_request_id is not None and verified_private_path(
                request.app.state.settings.private_storage_path, photo.storage_key, photo.sha256, photo.size_bytes,
            ) is None):
                raise AppError('ERR-RESULT-PHOTO', 'Chọn ảnh hợp lệ thuộc kết quả hiện tại của yêu cầu này.', 422)
        previous_status = record.status
        record.status = "CLOSED"
        record.closed_at = utc_now()
        end_sla_pauses(record, record.closed_at)
        if linked is not None:
            record.resolved_at = record.resolved_at or record.closed_at
        record.csat_score = body.csat_score
        record.updated_by_id = current_user.account_id
        record.version += 1
        audit(session, current_user, request, event_type="ServiceRequestClosed", action="close",
              resource_type="ServiceRequest", resource_id=record.id, building_id=record.building_id,
              before={"status": previous_status}, after={"status": record.status,
                  "csat_score": record.csat_score, "closed_at": record.closed_at.isoformat(),
                  "resident_result": summary or None,
                     "resident_photo_id": str(body.resident_photo_id) if body.resident_photo_id else None}
              | ({"linked_request_id": str(linked.id), "linked_request_version": linked.version} if linked else {}))
        notify_request_followup(session, current_user, request, record, RESULT_NOTICE)
        session.commit()
        return _request_view(record)


@router.post("/service-requests/sla/run", response_model=SlaRunView)
def run_sla_scan(request: Request, body: SlaRun,
                 current_user: UserContext = Depends(get_current_user_context)):
    current_user.assert_role("admin", "director")
    from app.services.sad_completion import scan_sla
    with request.app.state.database.get_session() as session:
        breached = scan_sla(session, current_user, request, body.as_of)
        session.commit()
    return SlaRunView(breached_request_ids=breached)
