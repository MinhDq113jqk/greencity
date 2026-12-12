from datetime import UTC
from uuid import UUID

from sqlalchemy import and_, cast, or_, select, String, tuple_
from sqlalchemy.orm import aliased

from app.core.exceptions import AppError
from app.core.policy import context_for_account
from app.models.account import Account
from app.models.platform import Attachment, AuditEvent
from app.models.resident_portal import PortalRequestMessage
from app.models.service import CaseRecord, ServiceRequest, WorkOrder
from app.models.support_chat import SupportChat
from app.schemas.r2 import ResidentRecheckView
from app.schemas.resident_service_requests import PreviousRequestResult
from app.services.cleaning_request_evidence import cleaning_result_photo
from app.services.outbox import enqueue_notification
from app.services.repair_appointments import RESIDENT_APPOINTMENT_NOTICES


REQUEST_INFO_NOTICE = 'RESIDENT_REQUEST_NEEDS_INFO'
RESULT_NOTICE = 'RESIDENT_REQUEST_RESULT'
RECHECK_NOTICE = 'RESIDENT_REQUEST_RECHECK_REVIEWED'
REDISPATCH_NOTICE = 'RESIDENT_REQUEST_RECHECK_REDISPATCH'
COMPLAINT_NOTICE = 'RESIDENT_REQUEST_COMPLAINT_RESOLVED'
FOLLOWUP_CODES = (
    REQUEST_INFO_NOTICE,
    RESULT_NOTICE,
    RECHECK_NOTICE,
    REDISPATCH_NOTICE,
    COMPLAINT_NOTICE,
    *RESIDENT_APPOINTMENT_NOTICES,
)


def resident_request_ownership(context):
    linked_chat_owner = (
        select(SupportChat.id)
        .where(
            SupportChat.linked_service_request_id == ServiceRequest.id,
            SupportChat.tenant_id == ServiceRequest.tenant_id,
            SupportChat.site_id == ServiceRequest.site_id,
            SupportChat.building_id == ServiceRequest.building_id,
            SupportChat.unit_id == ServiceRequest.unit_id,
            or_(
                SupportChat.account_id == context.account_id,
                *(
                    and_(SupportChat.unit_id == unit_id, SupportChat.account_id == grantor)
                    for unit_id, grantor, permissions in context.resident_delegation_grantors
                    if "requests" in permissions
                ),
            ),
        )
        .correlate(ServiceRequest)
        .exists()
    )
    return or_(
        ServiceRequest.owner_account_id == context.account_id,
        ServiceRequest.created_by_id == context.account_id,
        linked_chat_owner,
        *(
            and_(ServiceRequest.unit_id == unit_id, ServiceRequest.owner_account_id == grantor)
            for unit_id, grantor, permissions in context.resident_delegation_grantors if 'requests' in permissions
        ),
    )


def notify_request_followup(session, context, request, row, template, *, requested_by=None):
    if row.unit_id is None:
        return
    title = {
        REQUEST_INFO_NOTICE: 'Phản ánh cần bổ sung thông tin', RESULT_NOTICE: 'Phản ánh đã xử lý xong',
        RECHECK_NOTICE: 'Đã xem lại phản ánh của bạn',
        REDISPATCH_NOTICE: 'Đang điều phối lại phiếu kiểm tra',
        COMPLAINT_NOTICE: 'Đã có phản hồi về khiếu nại',
    }[template]
    linked_chat_accounts = session.scalars(select(SupportChat.account_id).where(
        SupportChat.linked_service_request_id == row.id,
        SupportChat.tenant_id == row.tenant_id,
        SupportChat.site_id == row.site_id,
        SupportChat.building_id == row.building_id,
        SupportChat.unit_id == row.unit_id,
    )).all()
    candidate_ids = {
        account_id
        for account_id in (row.owner_account_id, row.created_by_id, requested_by, *linked_chat_accounts)
        if account_id is not None
    }
    accounts = session.scalars(select(Account).where(Account.tenant_id == row.tenant_id,
        Account.is_active.is_(True), Account.id.in_(candidate_ids))).all()
    for account in accounts:
        try:
            recipient = context_for_account(session, account, row.site_id)
        except AppError:
            continue
        if recipient.resident_person_id is None or row.unit_id not in recipient.resident_units_for('requests'):
            continue
        enqueue_notification(session, context, request, event_type='ResidentRequestFollowUp',
            resource_type='ServiceRequest', resource_id=row.id, recipient_account_id=account.id,
            template_code=template, template_snapshot={'title': title, 'body': f'Yêu cầu {row.code}',
                'service_request_id': str(row.id), 'unit_id': str(row.unit_id)})


def result_photo(session, context, row, attachment_id, *, published=False):
    photo = session.scalar(select(Attachment).join(WorkOrder, WorkOrder.id == Attachment.work_order_id).where(
        Attachment.id == attachment_id, *context.scope_conditions(Attachment), Attachment.building_id == row.building_id,
        Attachment.mime_type.in_(('image/png', 'image/jpeg')), Attachment.is_quarantined.is_(False),
        *context.scope_conditions(WorkOrder), WorkOrder.building_id == row.building_id,
        WorkOrder.service_request_id == row.id, WorkOrder.status.in_(('COMPLETED', 'CLOSED'))))
    return photo if photo is not None else cleaning_result_photo(session, row, attachment_id, current_only=not published)


def result_publications(context, row):
    return select(AuditEvent).where(*context.scope_conditions(AuditEvent),
        AuditEvent.resource_type == 'ServiceRequest', AuditEvent.resource_id == row.id,
        AuditEvent.event_type == 'ServiceRequestClosed')


def published_request_result(session, context, row):
    if row.status != 'CLOSED' or row.closed_at is None:
        return None
    event = session.scalar(result_publications(context, row).where(
        AuditEvent.after_data['closed_at'].as_string() == row.closed_at.astimezone(UTC).isoformat(),
    ).order_by(AuditEvent.created_at.desc(), AuditEvent.id).limit(1))
    if event is None:
        return None
    saved = event.after_data
    photo_id = saved.get('resident_photo_id')
    photo = result_photo(session, context, row, UUID(photo_id), published=True) if photo_id else None
    summary = saved.get('resident_result')
    if not (summary or photo):
        return None
    return {'summary': summary, 'photo_id': photo.id if photo else None}


def previous_request_results(session, context, row):
    current = row.closed_at.astimezone(UTC).isoformat() if row.status == 'CLOSED' and row.closed_at else None
    results = []
    for event in session.scalars(result_publications(context, row).order_by(AuditEvent.created_at.desc(), AuditEvent.id)):
        summary = event.after_data.get('resident_result')
        photo_id = event.after_data.get('resident_photo_id')
        if event.after_data.get('closed_at') == current or not (summary or photo_id):
            continue
        photo = result_photo(session, context, row, UUID(photo_id), published=True) if photo_id else None
        if summary or photo:
            results.append(PreviousRequestResult(id=event.id, published_at=event.created_at,
                                                 summary=summary, photo_id=photo.id if photo else None))
    return results


def published_result_photo(session, context, row, attachment_id):
    published = session.scalar(result_publications(context, row).where(
        AuditEvent.after_data['resident_photo_id'].as_string() == str(attachment_id),
    ).limit(1))
    return result_photo(session, context, row, attachment_id, published=True) if published else None


RECHECK_EVENT = 'ResidentRequestRecheck'
RECHECK_REVIEW_ACTIONS = {'ACCEPT_RECHECK': 'ACCEPTED', 'CLOSE_RECHECK': 'CLOSED'}


def ensure_no_pending_recheck(session, context, row):
    current = resident_recheck_view(session, context, row)
    if current and current.state == 'PENDING':
        raise AppError('ERR-RECHECK-PENDING', 'Chăm sóc khách hàng cần xem lại phản ánh trước.', 409)


def recheck_events():
    return (AuditEvent.event_type == RECHECK_EVENT, AuditEvent.resource_type == 'ServiceRequest',
            AuditEvent.resource_id == ServiceRequest.id, AuditEvent.tenant_id == ServiceRequest.tenant_id,
            AuditEvent.site_id == ServiceRequest.site_id)


def latest_recheck_value(value):
    return select(value).where(*recheck_events()).order_by(
        AuditEvent.after_data['version'].as_integer().desc(), AuditEvent.id).limit(1).correlate(ServiceRequest).scalar_subquery()


def open_request_complaints(row):
    return select(CaseRecord).where(
        CaseRecord.source_service_request_id == row.id, CaseRecord.tenant_id == row.tenant_id,
        CaseRecord.site_id == row.site_id, CaseRecord.building_id == row.building_id, CaseRecord.status != 'CLOSED',
    )


def has_open_request_complaint(model=ServiceRequest, *, tenant_id: UUID | None = None, site_id: UUID | None = None):
    conds = [
        CaseRecord.status != 'CLOSED',
        CaseRecord.source_service_request_id.is_not(None),
        CaseRecord.building_id.is_not(None),
    ]
    if tenant_id is not None:
        conds.append(CaseRecord.tenant_id == tenant_id)
    if site_id is not None:
        conds.append(CaseRecord.site_id == site_id)
    return tuple_(
        model.id,
        model.tenant_id,
        model.site_id,
        model.building_id,
    ).in_(
        select(
            CaseRecord.source_service_request_id,
            CaseRecord.tenant_id,
            CaseRecord.site_id,
            CaseRecord.building_id,
        ).where(*conds)
    )


def latest_recheck_subquery(*, tenant_id: UUID | None = None, site_id: UUID | None = None):
    conds = [
        AuditEvent.event_type == RECHECK_EVENT,
        AuditEvent.resource_type == 'ServiceRequest',
        AuditEvent.resource_id.is_not(None),
        AuditEvent.site_id.is_not(None),
    ]
    if tenant_id is not None:
        conds.append(AuditEvent.tenant_id == tenant_id)
    if site_id is not None:
        conds.append(AuditEvent.site_id == site_id)
    return (
        select(
            AuditEvent.tenant_id.label('tenant_id'),
            AuditEvent.site_id.label('site_id'),
            AuditEvent.resource_id.label('sr_id'),
            AuditEvent.action.label('action'),
            AuditEvent.created_at.label('created_at'),
            AuditEvent.after_data['message_id'].as_string().label('message_id_str'),
            AuditEvent.after_data['work_order_id'].as_string().label('work_order_id_str'),
        )
        .where(*conds)
        .distinct(AuditEvent.tenant_id, AuditEvent.site_id, AuditEvent.resource_id)
        .order_by(
            AuditEvent.tenant_id,
            AuditEvent.site_id,
            AuditEvent.resource_id,
            AuditEvent.after_data['version'].as_integer().desc(),
            AuditEvent.id,
        )
        .subquery()
    )


def recheck_redispatch_needed():
    linked_order = latest_recheck_value(AuditEvent.after_data['work_order_id'].as_string())
    return and_(
        ServiceRequest.status.in_(('IN_PROGRESS', 'RESOLVED')),
        select(WorkOrder.id).where(
            WorkOrder.service_request_id == ServiceRequest.id,
            WorkOrder.tenant_id == ServiceRequest.tenant_id, WorkOrder.site_id == ServiceRequest.site_id,
            WorkOrder.building_id == ServiceRequest.building_id,
            cast(WorkOrder.id, String) == linked_order, WorkOrder.status == 'CANCELLED',
        ).exists(),
    )


def recheck_needs_staff(*, tenant_id: UUID | None = None, site_id: UUID | None = None):
    sr_sub = aliased(ServiceRequest)
    lr = latest_recheck_subquery(tenant_id=tenant_id, site_id=site_id)
    wo_cancelled = (
        select(WorkOrder.id)
        .where(
            WorkOrder.service_request_id == sr_sub.id,
            WorkOrder.tenant_id == sr_sub.tenant_id,
            WorkOrder.site_id == sr_sub.site_id,
            WorkOrder.building_id == sr_sub.building_id,
            cast(WorkOrder.id, String) == lr.c.work_order_id_str,
            WorkOrder.status == 'CANCELLED',
        )
        .correlate(sr_sub, lr)
        .exists()
    )
    matching = (
        select(sr_sub.id, sr_sub.tenant_id, sr_sub.site_id)
        .select_from(lr)
        .join(
            sr_sub,
            and_(
                sr_sub.id == lr.c.sr_id,
                sr_sub.tenant_id == lr.c.tenant_id,
                sr_sub.site_id == lr.c.site_id,
            ),
        )
        .where(
            or_(
                lr.c.action == 'request_recheck',
                and_(lr.c.action == 'accept_recheck', sr_sub.status == 'IN_PROGRESS'),
                and_(
                    sr_sub.status.in_(('IN_PROGRESS', 'RESOLVED')),
                    lr.c.work_order_id_str.is_not(None),
                    wo_cancelled,
                ),
            )
        )
    )
    return tuple_(ServiceRequest.id, ServiceRequest.tenant_id, ServiceRequest.site_id).in_(matching)


def resident_recheck_view(session, context, row):
    event = session.scalar(select(AuditEvent).where(*context.scope_conditions(AuditEvent),
        AuditEvent.event_type == RECHECK_EVENT, AuditEvent.resource_type == 'ServiceRequest', AuditEvent.resource_id == row.id,
    ).order_by(AuditEvent.after_data['version'].as_integer().desc(), AuditEvent.id).limit(1))
    if event is None:
        return None
    details = event.after_data
    message = session.scalar(select(PortalRequestMessage).where(*context.scope_conditions(PortalRequestMessage),
        PortalRequestMessage.id == UUID(details['message_id']), PortalRequestMessage.service_request_id == row.id))
    if message is None:
        return None
    photo = details.get('photo_id')
    state = details['state']
    order_id = details.get('work_order_id')
    if state == 'ACCEPTED' and order_id and row.status in ('IN_PROGRESS', 'RESOLVED'):
        status = session.scalar(select(WorkOrder.status).where(
            *context.scope_conditions(WorkOrder), WorkOrder.building_id == row.building_id,
            WorkOrder.service_request_id == row.id, WorkOrder.id == UUID(order_id),
        ))
        if status == 'CANCELLED':
            state = 'REDISPATCH'
    return ResidentRecheckView(id=message.id, state=state, message=message.message,
        requested_at=message.created_at, photo_id=UUID(photo) if photo else None,
        review_note=event.reason if details['state'] != 'PENDING' else None,
        work_order_id=order_id)


def work_order_recheck_source(session, row):
    return session.scalar(select(AuditEvent.after_data).where(
        AuditEvent.tenant_id == row.tenant_id, AuditEvent.site_id == row.site_id,
        AuditEvent.resource_type == 'WorkOrder', AuditEvent.resource_id == row.id,
        AuditEvent.event_type == 'WorkOrderCreated', AuditEvent.action == 'dispatch_recheck',
    ).limit(1)) or {}
