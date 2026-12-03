from app.services.sad_completion import capture_sla, sla_deadline
from app.services.sad_work import next_code, prepare_direct_assignment, work_order_assignment_pending
import hashlib
from datetime import timedelta
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from fastapi.responses import FileResponse
from sqlalchemy import false, func, or_, select, true, tuple_

from app.core.exceptions import AppError
from app.core.policy import UserContext, get_current_user_context, scope_not_found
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
    WorkOrder,
    WorkOrderChecklistItem,
)
from app.models.unit import Unit
from app.schemas.r2 import (
    AttachmentView,
    ChargeDecision,
    ChargePost,
    ChecklistItemView,
    ChecklistUpdate,
    CostLineCreate,
    CostLineView,
    PendingChargeView,
    ReasonCommand,
    ServiceRequestClose,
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
)
from app.services.r2 import (
    ImageEvidenceError,
    MAX_EVIDENCE_BYTES,
    audit,
    complete_maintenance,
    emit,
    idempotency_replay,
    lock_work_order_and_request,
    recalculate_request_state,
    remember_idempotency,
    require_version,
    reverse_posted_charges,
    scoped_service_request,
    scoped_work_order,
    utc_now,
    validate_image_evidence,
)
from app.services.evidence_photo_quality import NEAR_DUPLICATE_LOOKBACK, PhotoAssessment, assess_evidence_photo
from app.services.photo_images import IMAGE_FORMATS, ImageSource
from app.services.private_storage import verified_private_path, write_private_bytes
from app.services.resident_request_followup import (
    REDISPATCH_NOTICE, RECHECK_EVENT, RESULT_NOTICE, ensure_no_pending_recheck, notify_request_followup, open_request_complaints,
    resident_recheck_view, result_photo, work_order_recheck_source,
)
from app.services.work_order_inbox import OFFER, REWORK, notify_reviewers, notify_technical_work

router = APIRouter(tags=["R2 service and work orders"])

REQUEST_SITE_WIDE_ROLES = frozenset({"admin", "director", "accountant"})
REQUEST_BUILDING_ROLES = frozenset({"cskh", "technical_lead"})
REQUEST_LIST_ROLES = REQUEST_SITE_WIDE_ROLES | REQUEST_BUILDING_ROLES | {"technician"}


def _request_view(record: ServiceRequest, category: ServiceCategory | None = None) -> ServiceRequestView:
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
        sla_started_at=record.sla_started_at,
        sla_duration_minutes=record.sla_duration_minutes,
        sla_deadline=sla_deadline(record),
        sla_breached_at=record.sla_breached_at,
        owner_account_id=record.owner_account_id,
        resolved_at=record.resolved_at,
        closed_at=record.closed_at,
        csat_score=record.csat_score,
        version=record.version,
    )


def _request_list_visibility(context: UserContext):
    context.assert_role(*REQUEST_LIST_ROLES)
    conditions = []
    for grant in context.role_grants:
        if grant.role not in REQUEST_SITE_WIDE_ROLES | REQUEST_BUILDING_ROLES:
            continue
        if grant.building_id is None:
            if grant.role in REQUEST_SITE_WIDE_ROLES:
                conditions.append(true())
        else:
            conditions.append(ServiceRequest.building_id == grant.building_id)
    if "technician" in context.roles:
        conditions.append(select(WorkOrder.id).where(
            WorkOrder.service_request_id == ServiceRequest.id,
            WorkOrder.tenant_id == ServiceRequest.tenant_id,
            WorkOrder.site_id == ServiceRequest.site_id,
            WorkOrder.building_id == ServiceRequest.building_id,
            WorkOrder.assigned_to_id == context.account_id,
        ).exists())
    return or_(*conditions) if conditions else false()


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
    assignment_pending = record.status in ("DRAFT", "ASSIGNED") and bool(session.scalar(
        select(work_order_assignment_pending()).select_from(WorkOrder).where(WorkOrder.id == record.id),
    ))
    rework = session.execute(select(AuditEvent.event_type, AuditEvent.reason).where(
        AuditEvent.resource_type == "WorkOrder", AuditEvent.resource_id == record.id,
        AuditEvent.tenant_id == record.tenant_id, AuditEvent.site_id == record.site_id,
        AuditEvent.event_type.in_(("WorkOrderReworkRequested", "WorkOrderReopened")),
    ).order_by(AuditEvent.after_data["version"].as_integer().desc().nulls_last(),
               AuditEvent.created_at.desc(), AuditEvent.id.desc()).limit(1)).first() if record.status == "IN_PROGRESS" else None
    return WorkOrderView(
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
        assignment_pending=assignment_pending,
        acceptance_mode=record.acceptance_mode,
        acceptance_reason=record.acceptance_reason,
        acceptance_evidence_id=record.acceptance_evidence_id,
        result_summary=record.result_summary,
        rework_reason=rework.reason if rework and rework.event_type == "WorkOrderReworkRequested" else None,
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
    if "technician" in context.roles:
        assigned = session.scalar(select(WorkOrder.id).where(
            WorkOrder.service_request_id == record.id,
            WorkOrder.assigned_to_id == context.account_id,
        ).limit(1))
        if assigned is not None:
            return
        if not set(context.roles).intersection({
            "admin", "director", "cskh", "accountant", "technical_lead",
        }):
            raise scope_not_found()
    context.assert_building_role(
        record.building_id, "admin", "director", "cskh", "accountant", "technical_lead",
    )


def _assert_work_order_view(context: UserContext, record: WorkOrder) -> None:
    if "technician" in context.roles and record.assigned_to_id == context.account_id:
        return
    if "technician" in context.roles and not set(context.roles).intersection({
        "admin", "director", "cskh", "accountant", "technical_lead",
    }):
        raise scope_not_found()
    context.assert_building_role(
        record.building_id, "admin", "director", "cskh", "accountant", "technical_lead",
    )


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
    # Shared Attachment now also supports parcel evidence; keep the legacy
    # work-order download route fail-closed for that different parent type.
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


@router.get("/service-requests", response_model=ServiceRequestListResponse)
def list_service_requests(
    request: Request,
    status: ServiceRequestStatus | None = Query(default=None),
    building_id: UUID | None = Query(default=None),
    unit_id: UUID | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: UserContext = Depends(get_current_user_context),
):
    visibility = _request_list_visibility(current_user)
    conditions = [*current_user.scope_conditions(ServiceRequest), visibility]
    if building_id is not None: conditions.append(ServiceRequest.building_id == building_id)
    if unit_id is not None: conditions.append(ServiceRequest.unit_id == unit_id)
    if status is not None:
        conditions.append(ServiceRequest.status == status)

    with request.app.state.database.get_session() as session:
        total = session.scalar(select(func.count(ServiceRequest.id)).where(*conditions)) or 0
        rows = session.execute(
            select(ServiceRequest, Building, Unit)
            .join(Building, (Building.id == ServiceRequest.building_id)
                  & (Building.site_id == ServiceRequest.site_id))
            .outerjoin(Unit, (Unit.id == ServiceRequest.unit_id)
                       & (Unit.building_id == ServiceRequest.building_id))
            .where(*conditions)
            .order_by(ServiceRequest.created_at.desc(), ServiceRequest.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).all()

        return ServiceRequestListResponse(
            items=[ServiceRequestListItem(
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
                sla_deadline=sla_deadline(record),
                created_at=record.created_at,
            ) for record, building, unit in rows],
            page=page,
            page_size=page_size,
            total=total,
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
            *current_user.scope_conditions(ServiceCategory),
            ServiceCategory.is_active.is_(True),
            (ServiceCategory.building_id.is_(None)
             | (ServiceCategory.building_id == building.id)),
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
            linked = scoped_service_request(session, current_user, body.linked_request_id)
            if linked.building_id != body.building_id:
                raise scope_not_found()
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
        result = _request_view(record, category)
        if current_user.matching_grants(frozenset({"cskh"}), record.building_id):
            result.resident_recheck = resident_recheck_view(session, current_user, record)
            result.complaint_open = bool(session.scalar(select(open_request_complaints(record).exists())))
            if result.resident_recheck:
                result.request_location = _request_location(session, record)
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
        statement = select(WorkOrder).where(
            WorkOrder.service_request_id == service_request.id,
            WorkOrder.tenant_id == current_user.tenant_id,
            WorkOrder.site_id == current_user.assert_active_site(),
            WorkOrder.building_id == service_request.building_id,
        )
        if "technician" in current_user.roles and not set(current_user.roles).intersection(
            {"admin", "director", "cskh", "accountant", "technical_lead"},
        ):
            statement = statement.where(WorkOrder.assigned_to_id == current_user.account_id)
        records = session.scalars(statement.order_by(WorkOrder.created_at, WorkOrder.id)).all()
        return [_work_order_view(session, record) for record in records]


@router.get("/service-requests/{request_id}/assignees", response_model=list[WorkOrderAssigneeView],
            response_model_exclude_unset=True)
def list_service_request_assignees(
    request: Request,
    request_id: UUID,
    purpose: str = Query(..., pattern="^(triage|work_order)$"),
    current_user: UserContext = Depends(get_current_user_context),
):
    with request.app.state.database.get_session() as session:
        service_request = scoped_service_request(session, current_user, request_id)
        roles = ("cskh", "technical_lead") if purpose == "triage" else ("technician",)
        required_actor = "cskh" if purpose == "triage" else "technical_lead"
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
        if purpose == "triage":
            statement = statement.where(AccountRole.building_id == service_request.building_id)
        records = session.execute(statement).all()
        return [WorkOrderAssigneeView(id=record.id, full_name=record.full_name, role=record.role) for record in records]


@router.post("/service-requests/{request_id}/triage", response_model=ServiceRequestView)
def triage_service_request(request: Request, request_id: UUID, body: TriageRequest,
                           current_user: UserContext = Depends(get_current_user_context)):
    current_user.assert_role("cskh")
    with request.app.state.database.get_session() as session:
        record = scoped_service_request(session, current_user, request_id, lock=True)
        current_user.assert_building_role(record.building_id, "cskh")
        require_version(record.version, body.expected_version)
        if record.status not in {"NEW", "TRIAGED"}:
            raise AppError("ERR-STATE-TRANSITION", "Yêu cầu không còn ở trạng thái có thể phân loại.", 409)
        owner = session.scalar(select(Account).join(AccountRole).where(
            Account.id == body.owner_account_id,
            Account.tenant_id == current_user.tenant_id,
            Account.is_active.is_(True),
            AccountRole.site_id == current_user.assert_active_site(),
            AccountRole.effective_at(), AccountRole.role.in_(("cskh", "technical_lead")),
            AccountRole.building_id == record.building_id,
        ))
        if owner is None:
            raise scope_not_found()
        before = {"status": record.status, "priority": record.priority, "owner_account_id": str(record.owner_account_id)}
        record.status = "TRIAGED"
        record.priority = body.priority
        record.owner_account_id = owner.id
        record.updated_by_id = current_user.account_id
        record.version += 1
        audit(session, current_user, request, event_type="ServiceRequestTriaged", action="triage",
              resource_type="ServiceRequest", resource_id=record.id, building_id=record.building_id,
              before=before, after={"status": record.status, "priority": record.priority,
                                    "owner_account_id": str(record.owner_account_id)})
        session.commit()
        return _request_view(record)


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
        replay = idempotency_replay(session, current_user, operation="work-order.create",
                                    key=idempotency_key, payload=payload)
        if replay:
            record = scoped_work_order(session, current_user, replay.resource_id)
            _assert_work_order_view(current_user, record)
            return _work_order_view(session, record)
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
        service_request.status = "IN_PROGRESS"
        if recheck:
            service_request.resolved_at = None
            service_request.closed_at = None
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
                "shift_ends_at": roster.data["ends_at"]}


@router.get("/work-orders/{work_order_id}/assignees", response_model=list[WorkOrderAssigneeView],
            response_model_exclude_unset=True)
def list_work_order_assignees(
    request: Request,
    response: Response,
    work_order_id: UUID,
    include_eligibility: bool = False,
    current_user: UserContext = Depends(get_current_user_context),
):
    response.headers["Cache-Control"] = "private, no-store"
    with request.app.state.database.get_session() as session:
        record = scoped_work_order(session, current_user, work_order_id)
        current_user.assert_building_role(record.building_id, "technical_lead")
        statement = (
            select(Account.id, Account.full_name)
            .join(AccountRole, AccountRole.account_id == Account.id)
            .where(
                Account.tenant_id == current_user.tenant_id,
                Account.is_active.is_(True),
                AccountRole.site_id == current_user.assert_active_site(),
                AccountRole.effective_at(), AccountRole.role == "technician",
            )
            .distinct()
            .order_by(Account.full_name, Account.id)
        )
        if include_eligibility:
            if record.status not in {"DRAFT", "ASSIGNED"}:
                raise AppError("ERR-STATE-TRANSITION", "Công việc không thể phân công ở trạng thái hiện tại.", 409)
            statement = statement.where(AccountRole.building_id == record.building_id)
        checked_at = utc_now()
        people = session.execute(statement).all()
        candidates = []
        for person in people:
            identity = {"id": person.id, "full_name": person.full_name, "role": "technician"}
            if not include_eligibility:
                candidates.append(WorkOrderAssigneeView(**identity))
                continue
            try:
                _, roster = prepare_direct_assignment(session, current_user, record, person.id, "WORK_ORDER",
                                                      as_of=checked_at)
            except AppError as error:
                reason = error.message if error.status_code == 409 else "Hồ sơ hoặc quyền tại tòa nhà đã thay đổi."
                candidates.append(WorkOrderAssigneeView(**identity, eligible=False, reason=reason))
            else:
                candidates.append(WorkOrderAssigneeView(**identity, eligible=True, shift_ends_at=roster.data["ends_at"]))
        return candidates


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
        attachment = session.scalar(photo_query.where(Attachment.id == attachment_id))
        if attachment is None:
            raise scope_not_found()
        previous = session.scalars(photo_query.where(
            tuple_(Attachment.created_at, Attachment.id) < (attachment.created_at, attachment.id),
        ).order_by(
            (Attachment.sha256 == attachment.sha256).desc(), Attachment.created_at.desc(), Attachment.id.desc(),
        ).limit(NEAR_DUPLICATE_LOOKBACK)).all()

        def photo_source(row):
            return ImageSource(row.id, row.version, row.storage_key, row.mime_type, row.size_bytes, row.sha256)

        return photo_source(attachment), tuple(map(photo_source, previous))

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
        assignee = session.scalar(select(Account).join(AccountRole).where(
            Account.id == body.assignee_id,
            Account.tenant_id == current_user.tenant_id,
            Account.is_active.is_(True),
            AccountRole.site_id == current_user.assert_active_site(),
            AccountRole.effective_at(), AccountRole.role == "technician",
        ))
        if assignee is None:
            raise scope_not_found()
        from app.services.sad_work import queue_direct_assignment
        assignment = queue_direct_assignment(session, current_user, record, assignee.id, 'WORK_ORDER')
        before = {"status": record.status, "assigned_to_id": str(record.assigned_to_id) if record.assigned_to_id else None}
        # The coordinator keeps ownership until the candidate accepts the dossier.
        record.updated_by_id = current_user.account_id
        record.version += 1
        assignment.data = {**assignment.data, 'target_version': record.version}
        audit(session, current_user, request, event_type="WorkOrderAssigned", action="assign",
              resource_type="WorkOrder", resource_id=record.id, building_id=record.building_id,
              before=before, after={"status": record.status, "assigned_to_id": before['assigned_to_id'], "pending_assignee_id": str(assignee.id)})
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
    with request.app.state.database.get_session() as session:
        replay = idempotency_replay(session, current_user, operation="work-order.evidence",
                                    key=idempotency_key, payload=payload)
        if replay:
            if replay.response_status == 422:
                raise AppError("ERR-FILE-QUARANTINED", "Tệp không an toàn và đã bị chặn.", 422)
            return AttachmentView.model_validate(_load_attachment(session, current_user, replay.resource_id))
        record = scoped_work_order(session, current_user, work_order_id, lock=True)
        _assert_technician(record, current_user)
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
            recalculate_request_state(session, parent, current_user)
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
            recalculate_request_state(session, parent, current_user)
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
            recalculate_request_state(session, parent, current_user)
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
        current_user.assert_building_role(record.building_id, "technical_lead", "cskh")
        require_version(record.version, body.expected_version)
        if record.status != "COMPLETED":
            raise AppError("ERR-STATE-TRANSITION", "Chỉ công việc đã nghiệm thu mới được đóng.", 409)
        record.status = "CLOSED"
        record.closed_at = utc_now()
        record.updated_by_id = current_user.account_id
        record.version += 1
        if parent is not None:
            recalculate_request_state(session, parent, current_user)
            if body.csat_score is not None:
                parent.csat_score = body.csat_score
        audit(session, current_user, request, event_type="WorkOrderClosed", action="close",
              resource_type="WorkOrder", resource_id=record.id, building_id=record.building_id,
              before={"status": "COMPLETED"}, after={"status": record.status})
        session.commit()
        return _work_order_view(session, record)


@router.post("/service-requests/{request_id}/close", response_model=ServiceRequestView)
def close_service_request(request: Request, request_id: UUID, body: ServiceRequestClose,
                          current_user: UserContext = Depends(get_current_user_context)):
    current_user.assert_role("cskh")
    with request.app.state.database.get_session() as session:
        record = scoped_service_request(session, current_user, request_id, lock=True)
        current_user.assert_building_role(record.building_id, "cskh")
        require_version(record.version, body.expected_version)
        if record.status != "RESOLVED":
            raise AppError("ERR-STATE-TRANSITION", "Chỉ yêu cầu đã giải quyết mới được đóng.", 409)
        ensure_no_pending_recheck(session, current_user, record)
        summary = (body.resident_result or "").strip()
        recheck = resident_recheck_view(session, current_user, record)
        if recheck and recheck.state == "REDISPATCH":
            raise AppError("ERR-RECHECK-REDISPATCH", "Chuyển phiếu thay thế trước khi công bố kết quả.", 409)
        if recheck and recheck.state == "ACCEPTED" and (not recheck.work_order_id or len(summary) < 3):
            raise AppError("ERR-RECHECK-RESULT", "Cần nghiệm thu phiếu kiểm tra lại và nhập kết quả gửi cư dân.", 422)
        if body.resident_photo_id is not None and (record.unit_id is None or not result_photo(session, current_user, record, body.resident_photo_id)):
            raise AppError('ERR-RESULT-PHOTO', 'Chọn ảnh hợp lệ từ công việc đã nghiệm thu của yêu cầu này.', 422)
        record.status = "CLOSED"
        record.closed_at = utc_now()
        record.csat_score = body.csat_score
        record.updated_by_id = current_user.account_id
        record.version += 1
        audit(session, current_user, request, event_type="ServiceRequestClosed", action="close",
              resource_type="ServiceRequest", resource_id=record.id, building_id=record.building_id,
              before={"status": "RESOLVED"}, after={"status": record.status,
                  "csat_score": record.csat_score, "closed_at": record.closed_at.isoformat(),
                  "resident_result": summary or None,
                  "resident_photo_id": str(body.resident_photo_id) if body.resident_photo_id else None})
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
