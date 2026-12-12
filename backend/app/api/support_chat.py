from datetime import UTC, datetime, timedelta
from hashlib import sha256
from math import ceil
from pathlib import PureWindowsPath
from typing import Annotated, Literal
from urllib.parse import unquote
from uuid import UUID, uuid4

from fastapi import APIRouter, Body, Depends, Header, Query, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.orm import aliased
from starlette.concurrency import run_in_threadpool

from app.core.exceptions import AppError
from app.core.policy import UserContext, get_current_user_context, scope_not_found
from app.models.account import Account, AccountRole
from app.models.building import Building
from app.models.platform import Attachment
from app.models.service import ServiceRequest
from app.models.support_call import SupportCall
from app.models.support_chat import SupportChat, SupportChatDuty, SupportChatMessage
from app.models.unit import Unit
from app.services.evidence_photo_quality import can_decode_evidence_photo
from app.services.private_storage import verified_private_path, write_private_bytes
from app.services.r2 import (
    ImageEvidenceError,
    MAX_EVIDENCE_BYTES,
    audit,
    idempotency_replay,
    lock_idempotency_key,
    remember_idempotency,
    scoped_service_request,
    validate_idempotency_key,
    validate_image_evidence,
)
from app.services.realtime_events import RealtimeEvent, queue_realtime_event
from app.services.repair_appointments import appointment_views_by_request
from app.services.request_triage_vision import IMAGE_FORMATS
from app.services.resident_portal import resident, scope_values, staff_conditions, unit_for
from app.services.support_calls import (
    active_call_chat_ids,
    expire_calls,
    finish_calls,
    incoming_chat_ids,
    lock_conversation_scope,
    lock_support_scope,
    sweep_expired_calls_if_needed,
)

router = APIRouter(prefix="/support-chat", tags=["Direct resident support"])
Context = Annotated[UserContext, Depends(get_current_user_context)]
Side = Literal["resident", "staff"]
MESSAGE_PAGE_SIZE = 50
SHIFT_DURATION = timedelta(minutes=4)
STAFF_CAPACITY = 2
MESSAGE_RATE_LIMIT = 20
MESSAGE_RATE_WINDOW = timedelta(seconds=60)
NEW_CHAT_RATE_LIMIT = 5
NEW_CHAT_RATE_WINDOW = timedelta(minutes=10)
SUPERVISOR_ROLES = ("director", "admin")
STAFF_READ_ROLES = ("cskh", "director", "admin")
PRIVATE_HEADERS = {"Cache-Control": "private, no-store"}
INVALID_CHAT_IMAGE = "Chọn ảnh bằng chứng JPEG hoặc PNG hợp lệ, tối đa 10 MB."
RESIDENT_IMAGE_OP = "support_chat.resident_image"
STAFF_IMAGE_OP = "support_chat.staff_image"
LINK_SERVICE_REQUEST_OP = "support_chat.link_service_request"


class MessageInput(BaseModel):
    client_message_id: UUID
    body: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class ResidentMessageInput(MessageInput):
    unit_id: UUID
    chat_id: UUID | None = None


class ReadMessagesInput(BaseModel):
    sequence: int | None = Field(default=None, ge=0)


class ReleaseChatInput(BaseModel):
    reason: Annotated[str | None, StringConstraints(strip_whitespace=True, max_length=300)] = None


class LinkServiceRequestInput(BaseModel):
    service_request_id: UUID
    image_sequences: list[Annotated[int, Field(ge=1)]] = Field(default_factory=list, max_length=10)


class ChatCsatInput(BaseModel):
    score: int = Field(..., ge=1, le=5)
    comment: Annotated[str | None, StringConstraints(strip_whitespace=True, max_length=500)] = None


def queue_chat_realtime_event(
    session,
    request: Request,
    chat: SupportChat,
    action: str,
    *,
    actor_side: Side | None = None,
    staff_account_id: UUID | None = None,
    broadcast_building: bool | None = None,
) -> None:
    resolved_staff_id = staff_account_id or chat.staff_id
    should_broadcast = (
        broadcast_building
        if broadcast_building is not None
        else (chat.staff_id is None or action in {"claimed", "released", "closed", "duty_stop"})
    )
    queue_realtime_event(
        session,
        request,
        RealtimeEvent(
            kind="support_chat",
            tenant_id=chat.tenant_id,
            site_id=chat.site_id,
            action=action,
            actor_side=actor_side,
            building_id=chat.building_id,
            unit_id=chat.unit_id,
            chat_id=chat.id,
            resident_account_id=chat.account_id,
            staff_account_id=resolved_staff_id,
            supervisor_building_id=chat.building_id,
            broadcast_support_building_id=chat.building_id if should_broadcast else None,
        ),
    )


def lock_chat_changes(session, context):
    lock_support_scope(session, context.tenant_id, context.assert_active_site())


def lock_single_chat_changes(session, context, chat_id: UUID):
    lock_conversation_scope(session, context.tenant_id, context.assert_active_site(), chat_id)


def escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def has_cskh_role(context: UserContext) -> bool:
    return any(grant.role == "cskh" and grant.building_id is not None for grant in context.role_grants)


def has_supervisor_role(context: UserContext) -> bool:
    return context.is_admin() or any(grant.role in SUPERVISOR_ROLES for grant in context.role_grants)


def has_building_supervisor_role(context: UserContext, building_id: UUID) -> bool:
    return bool(context.matching_grants(frozenset(SUPERVISOR_ROLES), building_id))


def resident_scope(context):
    if not resident(context):
        raise AppError("ERR-FORBIDDEN", "Cổng cư dân sử dụng tài khoản cư dân.", 403)
    return (
        *context.scope_conditions(SupportChat),
        SupportChat.account_id == context.account_id,
        SupportChat.unit_id.in_(context.resident_units_for("requests")),
    )


def staff_scope(context):
    return (*context.scope_conditions(SupportChat), *staff_conditions(context, SupportChat, ("cskh",)))


def staff_read_scope(context):
    return (*context.scope_conditions(SupportChat), *staff_conditions(context, SupportChat, STAFF_READ_ROLES))


def current_duty(session, context):
    return session.scalar(select(SupportChatDuty).where(
        *context.scope_conditions(SupportChatDuty),
        SupportChatDuty.account_id == context.account_id,
    ))


def is_on_duty(duty, now):
    return duty is not None and duty.available_until > now


def require_duty(session, context, now):
    if not is_on_duty(current_duty(session, context), now):
        raise AppError("ERR-SUPPORT-DUTY", "Hãy bắt đầu ca trực để tiếp nhận và trả lời.", 409)


def valid_assignment(now):
    return (
        select(SupportChatDuty.id)
        .join(Account, Account.id == SupportChatDuty.account_id)
        .join(AccountRole, AccountRole.account_id == Account.id)
        .where(
            SupportChatDuty.tenant_id == SupportChat.tenant_id,
            SupportChatDuty.site_id == SupportChat.site_id,
            SupportChatDuty.account_id == SupportChat.staff_id,
            SupportChatDuty.available_until > now,
            Account.tenant_id == SupportChat.tenant_id,
            Account.is_active.is_(True),
            Account.must_change_password.is_(False),
            AccountRole.role == "cskh",
            AccountRole.site_id == SupportChat.site_id,
            AccountRole.building_id == SupportChat.building_id,
            AccountRole.effective_at(now),
        )
        .correlate(SupportChat)
        .exists()
    )


def count_on_duty_cskh(session, tenant_id: UUID, site_id: UUID, now: datetime, building_ids: tuple[UUID, ...] | None = None) -> int:
    conditions = [
        SupportChatDuty.tenant_id == tenant_id,
        SupportChatDuty.site_id == site_id,
        SupportChatDuty.available_until > now,
        Account.tenant_id == tenant_id,
        Account.is_active.is_(True),
        Account.must_change_password.is_(False),
        AccountRole.role == "cskh",
        AccountRole.site_id == site_id,
        AccountRole.building_id.is_not(None),
        AccountRole.effective_at(now),
    ]
    if building_ids is not None:
        if not building_ids:
            return 0
        conditions.append(AccountRole.building_id.in_(building_ids))
    return int(session.scalar(
        select(func.count(func.distinct(SupportChatDuty.account_id)))
        .select_from(SupportChatDuty)
        .join(Account, Account.id == SupportChatDuty.account_id)
        .join(AccountRole, AccountRole.account_id == Account.id)
        .where(*conditions)
    ) or 0)


def enforce_message_rate_limit(session, account_id: UUID, now: datetime) -> None:
    window_start = now - MESSAGE_RATE_WINDOW
    timestamps = session.scalars(
        select(SupportChatMessage.created_at)
        .where(
            SupportChatMessage.sender_id == account_id,
            SupportChatMessage.message_kind.in_(("text", "image")),
            SupportChatMessage.created_at > window_start,
        )
        .order_by(SupportChatMessage.created_at.asc())
    ).all()
    if len(timestamps) >= MESSAGE_RATE_LIMIT:
        retry_after = max(1, ceil((timestamps[0] + MESSAGE_RATE_WINDOW - now).total_seconds()))
        raise AppError(
            "ERR-SUPPORT-RATE-LIMIT",
            "Bạn đang gửi tin nhắn quá nhanh. Vui lòng đợi ít giây rồi thử lại.",
            429,
            headers={"Retry-After": str(retry_after)},
        )


def enforce_new_chat_rate_limit(session, context: UserContext, now: datetime) -> None:
    window_start = now - NEW_CHAT_RATE_WINDOW
    timestamps = session.scalars(
        select(SupportChat.created_at)
        .where(
            *context.scope_conditions(SupportChat),
            SupportChat.account_id == context.account_id,
            SupportChat.created_at > window_start,
        )
        .order_by(SupportChat.created_at.asc())
    ).all()
    if len(timestamps) >= NEW_CHAT_RATE_LIMIT:
        retry_after = max(1, ceil((timestamps[0] + NEW_CHAT_RATE_WINDOW - now).total_seconds()))
        raise AppError(
            "ERR-SUPPORT-RATE-LIMIT",
            "Bạn đã tạo quá nhiều cuộc trò chuyện mới trong thời gian ngắn. Vui lòng thử lại sau.",
            429,
            headers={"Retry-After": str(retry_after)},
        )


def unread_for_side(chat: SupportChat, side: Side) -> int:
    read_seq = chat.resident_read_sequence if side == "resident" else chat.staff_read_sequence
    return max(0, (chat.last_sequence or 0) - (read_seq or 0))


def queue_position_for_chat(session, chat: SupportChat, now: datetime) -> int:
    return int(session.scalar(
        select(func.count())
        .select_from(SupportChat)
        .where(
            SupportChat.tenant_id == chat.tenant_id,
            SupportChat.site_id == chat.site_id,
            SupportChat.building_id == chat.building_id,
            SupportChat.closed_at.is_(None),
            ~valid_assignment(now),
            or_(
                SupportChat.created_at < chat.created_at,
                and_(SupportChat.created_at == chat.created_at, SupportChat.id <= chat.id),
            ),
        )
    ) or 1)


def chat_summaries(session, context, rows, side: Side, now: datetime, voice_enabled: bool):
    site_id = context.assert_active_site()
    assigned_ids = [item["chat"].id for item in rows if item["assigned"] and item["chat"].closed_at is None]
    incoming = (
        incoming_chat_ids(session, context.tenant_id, site_id, assigned_ids, side, now)
        if voice_enabled else set()
    )
    live_calls = (
        active_call_chat_ids(session, context.tenant_id, site_id, assigned_ids, now)
        if voice_enabled else set()
    )
    linked_request_ids = list({
        item["chat"].linked_service_request_id
        for item in rows
        if item["chat"].linked_service_request_id is not None
    })
    linked_requests: dict[UUID, ServiceRequest] = {}
    linked_appointments = {}
    if linked_request_ids:
        request_rows = session.scalars(select(ServiceRequest).where(
            ServiceRequest.id.in_(linked_request_ids),
            ServiceRequest.tenant_id == context.tenant_id,
            ServiceRequest.site_id == site_id,
        )).all()
        linked_requests = {row.id: row for row in request_rows}
        if linked_requests:
            linked_appointments = appointment_views_by_request(
                session,
                context.tenant_id,
                site_id,
                list(linked_requests.keys()),
                include_resident_identity=True,
            )
    summaries = []
    for item in rows:
        chat: SupportChat = item["chat"]
        assigned: bool = item["assigned"]
        status = "closed" if chat.closed_at else "assigned" if assigned else "queued"
        linked_summary = None
        if chat.linked_service_request_id is not None:
            sr = linked_requests.get(chat.linked_service_request_id)
            if sr is not None and sr.building_id == chat.building_id and sr.unit_id == chat.unit_id:
                appt = linked_appointments.get(sr.id)
                active_appt = appt if appt is not None and appt.status != "CANCELLED" else None
                linked_summary = {
                    "id": sr.id,
                    "code": sr.code,
                    "title": sr.title,
                    "status": sr.status,
                    "priority": sr.priority,
                    "appointment_status": active_appt.status if active_appt is not None else None,
                    "appointment_starts_at": active_appt.starts_at if active_appt is not None else None,
                    "appointment_ends_at": active_appt.ends_at if active_appt is not None else None,
                }
        entry = {
            "id": chat.id,
            "unit_id": chat.unit_id,
            "unit_number": item["unit_number"],
            "building_id": chat.building_id,
            "building_code": item["building_code"],
            "building_name": item["building_name"],
            "status": status,
            "assigned_staff_name": item["staff_name"] if status == "assigned" else None,
            "unread_count": unread_for_side(chat, side),
            "last_sequence": chat.last_sequence or 0,
            "read_sequence": chat.resident_read_sequence if side == "resident" else chat.staff_read_sequence,
            "last_message_preview": chat.last_message_preview,
            "last_message_at": chat.last_message_at,
            "last_sender": chat.last_sender_kind,
            "created_at": chat.created_at,
            "updated_at": chat.updated_at,
            "incoming_call": chat.id in incoming,
            "active_call": chat.id in live_calls,
            "linked_service_request": linked_summary,
            "csat_score": chat.csat_score,
            "csat_comment": chat.csat_comment,
            "csat_submitted_at": chat.csat_submitted_at,
        }
        if side == "resident":
            entry["queue_position"] = queue_position_for_chat(session, chat, now) if status == "queued" else None
        else:
            entry["resident_name"] = item["resident_name"]
            entry["assigned_staff_id"] = chat.staff_id if status == "assigned" or chat.closed_at else None
        summaries.append(entry)
    return summaries


def chat_for(session, context, side: Side, chat_id: UUID):
    if side == "resident":
        conditions = resident_scope(context)
    else:
        conditions = (*staff_scope(context), SupportChat.staff_id == context.account_id)
    chat = session.scalar(select(SupportChat).where(SupportChat.id == chat_id, *conditions))
    if chat is None:
        raise scope_not_found()
    if side == "staff":
        context.assert_building_role(chat.building_id, "cskh")
        if chat.closed_at is None:
            require_duty(session, context, datetime.now(UTC))
    return chat


def chat_for_read(session, context: UserContext, side: Side, chat_id: UUID):
    if side == "resident":
        chat = session.scalar(select(SupportChat).where(SupportChat.id == chat_id, *resident_scope(context)))
        if chat is None:
            raise scope_not_found()
        return chat
    chat = session.scalar(select(SupportChat).where(SupportChat.id == chat_id, *staff_read_scope(context)))
    if chat is None:
        raise scope_not_found()
    context.assert_building_role(chat.building_id, *STAFF_READ_ROLES)
    if chat.closed_at is None:
        if has_building_supervisor_role(context, chat.building_id):
            if chat.staff_id == context.account_id and context.matching_grants(frozenset({"cskh"}), chat.building_id):
                if not is_on_duty(current_duty(session, context), datetime.now(UTC)):
                    return chat
            return chat
        context.assert_building_role(chat.building_id, "cskh")
        if chat.staff_id != context.account_id:
            raise scope_not_found()
        require_duty(session, context, datetime.now(UTC))
    return chat


def append_message(session, context, chat: SupportChat, side: Side, values: MessageInput, now: datetime):
    previous = session.scalar(select(SupportChatMessage).where(
        SupportChatMessage.chat_id == chat.id,
        SupportChatMessage.sender_id == context.account_id,
        SupportChatMessage.client_message_id == values.client_message_id,
    ))
    if previous is not None:
        if previous.message_kind != "text" or previous.body != values.body:
            raise AppError("ERR-CONFLICT", "Mã gửi đã được dùng cho tin nhắn khác.", 409)
        return {"chat_id": chat.id, "sequence": previous.sequence}
    if chat.closed_at is not None:
        raise AppError("ERR-SUPPORT-CLOSED", "Cuộc trò chuyện đã kết thúc.", 409)
    enforce_message_rate_limit(session, context.account_id, now)
    last = max(
        chat.last_sequence or 0,
        session.scalar(select(func.max(SupportChatMessage.sequence)).where(
            SupportChatMessage.chat_id == chat.id,
        )) or 0,
    )
    next_seq = last + 1
    message = SupportChatMessage(
        chat_id=chat.id,
        sender_id=context.account_id,
        sender_kind=side,
        message_kind="text",
        client_message_id=values.client_message_id,
        sequence=next_seq,
        body=values.body,
    )
    chat.last_sequence = next_seq
    chat.last_message_at = now
    chat.last_message_preview = values.body[:240]
    chat.last_sender_kind = side
    if side == "resident":
        chat.resident_read_sequence = next_seq
    else:
        chat.staff_read_sequence = next_seq
        if chat.first_staff_reply_at is None:
            chat.first_staff_reply_at = now
    chat.version += 1
    session.add(message)
    return {"chat_id": chat.id, "sequence": message.sequence}


def append_system_message(session, chat: SupportChat, actor_id: UUID, actor_side: Side, body: str, now: datetime) -> int:
    last = max(
        chat.last_sequence or 0,
        session.scalar(select(func.max(SupportChatMessage.sequence)).where(
            SupportChatMessage.chat_id == chat.id,
        )) or 0,
    )
    next_seq = last + 1
    session.add(SupportChatMessage(
        chat_id=chat.id,
        sender_id=actor_id,
        sender_kind=actor_side,
        message_kind="system",
        client_message_id=uuid4(),
        sequence=next_seq,
        body=body,
    ))
    if actor_side == "staff" and chat.staff_read_sequence >= last:
        chat.staff_read_sequence = next_seq
    elif actor_side == "resident" and chat.resident_read_sequence >= last:
        chat.resident_read_sequence = next_seq
    chat.last_sequence = next_seq
    chat.last_message_at = now
    chat.last_message_preview = body[:240]
    chat.last_sender_kind = "system"
    chat.version += 1
    return next_seq


def parse_upload_headers(
    mime_type_header: str | None,
    file_name_header: str | None,
    caption_header: str | None,
) -> tuple[str, str, str, str]:
    mime_type = (mime_type_header or "").split(";", 1)[0].strip().lower()
    if mime_type not in IMAGE_FORMATS:
        raise AppError("ERR-FILE-REJECTED", INVALID_CHAT_IMAGE, 415)
    extension = ".png" if mime_type == "image/png" else ".jpg"
    try:
        name = unquote(file_name_header, errors="strict").strip() if file_name_header else f"hinh-anh-ho-tro{extension}"
        if (
            not 1 <= len(name) <= 255
            or name in {".", ".."}
            or PureWindowsPath(name).name != name
            or any(ord(char) < 32 or ord(char) == 127 for char in name)
        ):
            raise ValueError("Invalid file name")
    except ValueError:
        raise AppError("ERR-FILE-REJECTED", "Tên tệp ảnh không hợp lệ.", 422) from None
    try:
        caption = unquote(caption_header, errors="strict").strip() if caption_header else ""
    except ValueError:
        raise AppError("ERR-VALIDATION", "Nội dung chú thích ảnh không hợp lệ.", 422) from None
    if len(caption) > 4000 or "\0" in caption:
        raise AppError("ERR-VALIDATION", "Chú thích ảnh vượt quá 4000 ký tự cho phép.", 422)
    return mime_type, extension, name, caption


async def read_bounded_image_stream(request: Request) -> bytes:
    buffered = bytearray()
    async for chunk in request.stream():
        if len(buffered) + len(chunk) > MAX_EVIDENCE_BYTES:
            raise AppError("ERR-FILE-REJECTED", INVALID_CHAT_IMAGE, 413)
        buffered.extend(chunk)
    return bytes(buffered)


def validate_chat_image_bytes(content: bytes, mime_type: str) -> str:
    try:
        validate_image_evidence(content, mime_type)
    except ImageEvidenceError:
        raise AppError("ERR-FILE-REJECTED", INVALID_CHAT_IMAGE, 422) from None
    if not can_decode_evidence_photo(content, mime_type):
        raise AppError("ERR-FILE-REJECTED", INVALID_CHAT_IMAGE, 422)
    return sha256(content).hexdigest()


def append_image_message(
    session,
    actor: UserContext,
    request: Request,
    chat: SupportChat,
    side: Side,
    *,
    client_message_id: UUID,
    caption: str,
    name: str,
    mime_type: str,
    extension: str,
    content: bytes,
    digest: str,
    now: datetime,
) -> tuple[dict, object | None]:
    previous = session.scalar(select(SupportChatMessage).where(
        SupportChatMessage.chat_id == chat.id,
        SupportChatMessage.sender_id == actor.account_id,
        SupportChatMessage.client_message_id == client_message_id,
    ))
    if previous is not None:
        if (
            previous.message_kind != "image"
            or previous.attachment_sha256 != digest
            or previous.body != caption
        ):
            raise AppError("ERR-CONFLICT", "Mã gửi đã được dùng cho tin nhắn khác.", 409)
        return {
            "chat_id": str(chat.id),
            "sequence": previous.sequence,
            "attachment": {
                "original_name": previous.attachment_name,
                "mime_type": previous.attachment_mime_type,
                "size_bytes": previous.attachment_size_bytes,
            },
        }, None
    if chat.closed_at is not None:
        raise AppError("ERR-SUPPORT-CLOSED", "Cuộc trò chuyện đã kết thúc.", 409)
    enforce_message_rate_limit(session, actor.account_id, now)
    last = max(
        chat.last_sequence or 0,
        session.scalar(select(func.max(SupportChatMessage.sequence)).where(
            SupportChatMessage.chat_id == chat.id,
        )) or 0,
    )
    next_seq = last + 1
    storage_key = f"support-chat/{chat.tenant_id}/{chat.site_id}/{chat.id}/{uuid4().hex}{extension}"
    written_path = write_private_bytes(request.app.state.settings.private_storage_path, storage_key, content)
    message = SupportChatMessage(
        chat_id=chat.id,
        sender_id=actor.account_id,
        sender_kind=side,
        message_kind="image",
        client_message_id=client_message_id,
        sequence=next_seq,
        body=caption,
        attachment_name=name,
        attachment_storage_key=storage_key,
        attachment_mime_type=mime_type,
        attachment_size_bytes=len(content),
        attachment_sha256=digest,
    )
    preview = f"[Hình ảnh] {caption}".strip()[:240]
    chat.last_sequence = next_seq
    chat.last_message_at = now
    chat.last_message_preview = preview
    chat.last_sender_kind = side
    if side == "resident":
        chat.resident_read_sequence = next_seq
    else:
        chat.staff_read_sequence = next_seq
        if chat.first_staff_reply_at is None:
            chat.first_staff_reply_at = now
    chat.version += 1
    session.add(message)
    session.flush()
    audit(
        session,
        actor,
        request,
        event_type="SupportChatImageUploaded",
        action="upload_image",
        resource_type="support_chat_message",
        resource_id=message.id,
        building_id=chat.building_id,
        after={
            "chat_id": str(chat.id),
            "sequence": next_seq,
            "sender_side": side,
            "mime_type": mime_type,
            "size_bytes": len(content),
            "sha256": digest,
        },
        occurred_at=now,
    )
    return {
        "chat_id": str(chat.id),
        "sequence": message.sequence,
        "attachment": {
            "original_name": name,
            "mime_type": mime_type,
            "size_bytes": len(content),
        },
    }, written_path


@router.get("/resident/{unit_id}")
def resident_inbox(unit_id: UUID, request: Request, context: Context):
    conditions = resident_scope(context)
    voice_enabled = request.app.state.settings.support_calls_enabled
    site_id = context.assert_active_site()
    with request.app.state.database.get_session() as session:
        unit = unit_for(session, context, unit_id, "requests")
        building = session.get(Building, unit.building_id)
        now = datetime.now(UTC)
        if voice_enabled and sweep_expired_calls_if_needed(
            session,
            context.tenant_id,
            site_id,
            now,
            SupportCall.tenant_id == context.tenant_id,
            SupportCall.site_id == site_id,
            SupportCall.resident_id == context.account_id,
        ):
            session.commit()
        staff_account = aliased(Account)
        rows = session.execute(
            select(SupportChat, valid_assignment(now), staff_account.full_name)
            .outerjoin(staff_account, staff_account.id == SupportChat.staff_id)
            .where(*conditions, SupportChat.unit_id == unit.id)
            .order_by(SupportChat.closed_at.is_not(None), SupportChat.updated_at.desc(), SupportChat.id)
            .limit(20)
        ).all()
        formatted = [
            {
                "chat": chat,
                "unit_number": unit.unit_number,
                "building_code": building.code if building else "",
                "building_name": building.name if building else "",
                "staff_name": staff_name,
                "assigned": bool(assigned),
            }
            for chat, assigned, staff_name in rows
        ]
        chats = chat_summaries(session, context, formatted, "resident", now, voice_enabled)
        on_duty_count = count_on_duty_cskh(session, context.tenant_id, site_id, now, (unit.building_id,))
        unread_total = sum(item["unread_count"] for item in chats)
        return {
            "voice_enabled": voice_enabled,
            "staff_on_duty_count": on_duty_count,
            "has_staff_on_duty": on_duty_count > 0,
            "unread_total": unread_total,
            "chats": chats,
        }


@router.post("/resident/messages")
def resident_send(values: ResidentMessageInput, request: Request, context: Context):
    conditions = resident_scope(context)
    with request.app.state.database.get_session() as session:
        lock_chat_changes(session, context)
        now = datetime.now(UTC)
        unit = unit_for(session, context, values.unit_id, "requests")
        scoped = select(SupportChat).where(*conditions, SupportChat.unit_id == unit.id)
        if values.chat_id is not None:
            lock_single_chat_changes(session, context, values.chat_id)
            chat = session.scalar(scoped.where(SupportChat.id == values.chat_id))
            if chat is None:
                raise scope_not_found()
        else:
            chat = session.scalar(scoped.join(SupportChatMessage, SupportChatMessage.chat_id == SupportChat.id)
                .where(SupportChatMessage.sender_id == context.account_id,
                       SupportChatMessage.client_message_id == values.client_message_id).limit(1))
            if chat is None:
                chat = session.scalar(scoped.where(SupportChat.closed_at.is_(None)))
            if chat is None:
                enforce_new_chat_rate_limit(session, context, now)
                chat = SupportChat(**scope_values(context, unit))
                session.add(chat)
                session.flush()
                lock_single_chat_changes(session, context, chat.id)
            else:
                lock_single_chat_changes(session, context, chat.id)
                session.refresh(chat)
        result = append_message(session, context, chat, "resident", values, now)
        queue_chat_realtime_event(session, request, chat, "message", actor_side="resident")
        session.commit()
        return result


@router.get("/staff/inbox")
def staff_inbox(
    request: Request,
    context: Context,
    status_filter: Annotated[Literal["all", "open", "closed"], Query(alias="status")] = "all",
    scope: Literal["mine", "supervision", "unit"] = "mine",
    unit_id: UUID | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
):
    read_conditions = staff_read_scope(context)
    voice_enabled = request.app.state.settings.support_calls_enabled
    site_id = context.assert_active_site()
    can_handle = has_cskh_role(context)
    is_supervisor = has_supervisor_role(context)
    if scope == "supervision" and not is_supervisor:
        raise AppError("ERR-FORBIDDEN", "Chỉ cấp quản lý mới có quyền giám sát toàn bộ hội thoại.", 403)
    effective_scope = "supervision" if scope == "mine" and not can_handle and is_supervisor else scope
    now = datetime.now(UTC)
    with request.app.state.database.get_session() as session:
        if voice_enabled and sweep_expired_calls_if_needed(
            session,
            context.tenant_id,
            site_id,
            now,
            SupportCall.tenant_id == context.tenant_id,
            SupportCall.site_id == site_id,
        ):
            session.commit()
        duty = current_duty(session, context) if can_handle else None
        on_duty = is_on_duty(duty, now)
        active = valid_assignment(now)
        queue_conditions = staff_scope(context) if can_handle else read_conditions
        waiting = int(session.scalar(select(func.count()).select_from(SupportChat).where(
            *queue_conditions, SupportChat.closed_at.is_(None), ~active,
        )) or 0)

        building_scope_ids = context.building_ids_for(*STAFF_READ_ROLES)
        on_duty_count = count_on_duty_cskh(session, context.tenant_id, site_id, now, building_scope_ids)

        resident_account = aliased(Account)
        staff_account = aliased(Account)
        filters = list(read_conditions)

        if effective_scope == "unit":
            if unit_id is None:
                raise AppError("ERR-VALIDATION", "Cần chọn căn hộ để tra cứu lịch sử hội thoại.", 422)
            target_unit = session.scalar(
                select(Unit)
                .join(Building, Building.id == Unit.building_id)
                .where(Unit.id == unit_id, Building.site_id == site_id)
            )
            if target_unit is None:
                raise scope_not_found()
            context.assert_building_role(target_unit.building_id, *STAFF_READ_ROLES)
            filters.append(SupportChat.unit_id == target_unit.id)
            if not is_supervisor:
                filters.append(or_(
                    SupportChat.closed_at.is_not(None),
                    and_(SupportChat.staff_id == context.account_id, active),
                ))
        elif effective_scope == "mine":
            cskh_filters = staff_scope(context)
            filters = [
                *cskh_filters,
                SupportChat.staff_id == context.account_id,
                (SupportChat.closed_at.is_not(None) | active),
            ]

        if status_filter == "open":
            filters.append(SupportChat.closed_at.is_(None))
        elif status_filter == "closed":
            filters.append(SupportChat.closed_at.is_not(None))

        search_term = (q or "").strip()
        if search_term:
            pattern = f"%{escape_like(search_term)}%"
            filters.append(or_(
                Unit.unit_number.ilike(pattern, escape="\\"),
                resident_account.full_name.ilike(pattern, escape="\\"),
                Building.code.ilike(pattern, escape="\\"),
                Building.name.ilike(pattern, escape="\\"),
            ))

        rows = session.execute(
            select(
                SupportChat,
                Unit.unit_number,
                Building.code,
                Building.name,
                resident_account.full_name,
                staff_account.full_name,
                active,
            )
            .join(Unit, Unit.id == SupportChat.unit_id)
            .join(Building, Building.id == SupportChat.building_id)
            .join(resident_account, resident_account.id == SupportChat.account_id)
            .outerjoin(staff_account, staff_account.id == SupportChat.staff_id)
            .where(*filters)
            .order_by(SupportChat.closed_at.is_not(None), SupportChat.updated_at.desc(), SupportChat.id)
            .limit(50 if effective_scope == "supervision" else 30)
        ).all()

        formatted = [
            {
                "chat": chat,
                "unit_number": unit_number,
                "building_code": building_code,
                "building_name": building_name,
                "resident_name": resident_name,
                "staff_name": staff_name,
                "assigned": True if effective_scope == "mine" else bool(is_assigned),
            }
            for chat, unit_number, building_code, building_name, resident_name, staff_name, is_assigned in rows
        ]
        chats = chat_summaries(session, context, formatted, "staff", now, voice_enabled)

        active_assigned_count = 0
        unread_total = 0
        if can_handle and on_duty:
            own_open = session.scalars(select(SupportChat).where(
                *staff_scope(context),
                SupportChat.staff_id == context.account_id,
                SupportChat.closed_at.is_(None),
                active,
            )).all()
            active_assigned_count = len(own_open)
            unread_total = sum(unread_for_side(chat, "staff") for chat in own_open)

        return {
            "on_duty": on_duty,
            "available_until": duty.available_until if on_duty and duty is not None else None,
            "can_handle_chats": can_handle,
            "is_supervisor": is_supervisor,
            "scope": effective_scope,
            "waiting": waiting,
            "staff_on_duty_count": on_duty_count,
            "active_assigned_count": active_assigned_count,
            "unread_total": unread_total,
            "capacity": STAFF_CAPACITY,
            "voice_enabled": voice_enabled,
            "chats": chats,
        }


@router.post("/staff/duty/{action}")
def change_duty(action: Literal["start", "heartbeat", "stop"], request: Request, context: Context):
    conditions = staff_scope(context)
    with request.app.state.database.get_session() as session:
        lock_chat_changes(session, context)
        now = datetime.now(UTC)
        duty = current_duty(session, context)
        active = is_on_duty(duty, now)
        if action == "heartbeat" and not active:
            return {"on_duty": False, "available_until": None}
        releasing = action == "stop" or (action == "start" and not active)
        if request.app.state.settings.support_calls_enabled:
            assigned_chats = select(SupportChat.id).where(
                *conditions, SupportChat.staff_id == context.account_id, SupportChat.closed_at.is_(None),
            )
            call_scope = (*context.scope_conditions(SupportCall), SupportCall.staff_id == context.account_id,
                          SupportCall.chat_id.in_(assigned_chats))
            if releasing:
                finish_calls(session, now, *call_scope)
            else:
                expire_calls(session, now, *call_scope)
        if releasing:
            session.execute(update(SupportChat).where(
                *conditions, SupportChat.staff_id == context.account_id, SupportChat.closed_at.is_(None),
            ).values(staff_id=None, version=SupportChat.version + 1))
        if duty is None and action == "start":
            duty = SupportChatDuty(
                tenant_id=context.tenant_id, site_id=context.assert_active_site(), account_id=context.account_id,
                available_until=now + SHIFT_DURATION,
            )
            session.add(duty)
            session.flush()
        if duty is not None:
            duty.available_until = now if action == "stop" else now + SHIFT_DURATION
            if action in ("start", "stop"):
                audit(
                    session,
                    context,
                    request,
                    event_type="SupportDutyStarted" if action == "start" else "SupportDutyStopped",
                    action=action,
                    resource_type="support_chat_duty",
                    resource_id=duty.id,
                    after={"on_duty": action != "stop", "available_until": duty.available_until.isoformat()},
                    occurred_at=now,
                )
                for building_id in {grant.building_id for grant in context.role_grants if grant.role == "cskh" and grant.building_id is not None}:
                    queue_realtime_event(
                        session,
                        request,
                        RealtimeEvent(
                            kind="support_chat",
                            tenant_id=context.tenant_id,
                            site_id=context.assert_active_site(),
                            action=f"duty_{action}",
                            actor_side="staff",
                            building_id=building_id,
                            broadcast_support_building_id=building_id,
                        ),
                    )
                if action == "stop":
                    affected_chats = session.scalars(select(SupportChat).where(
                        *context.scope_conditions(SupportChat),
                        SupportChat.staff_id == context.account_id,
                        SupportChat.closed_at.is_(None),
                    )).all()
                    for affected_chat in affected_chats:
                        queue_chat_realtime_event(session, request, affected_chat, "duty_stop", actor_side="staff")
        session.commit()
        return {
            "on_duty": action != "stop",
            "available_until": duty.available_until if action != "stop" and duty is not None else None,
        }


@router.post("/staff/claim")
def take_next_chat(
    request: Request,
    context: Context,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
):
    conditions = staff_scope(context)
    payload_fingerprint = {"action": "claim"}
    with request.app.state.database.get_session() as session:
        safe_key = None
        if idempotency_key is not None:
            safe_key = lock_idempotency_key(
                session, context, operation="support_chat.claim", key=idempotency_key,
            )
            existing = idempotency_replay(
                session, context, operation="support_chat.claim", key=safe_key, payload=payload_fingerprint,
            )
            if existing is not None and existing.response_body is not None:
                claimed_raw = existing.response_body.get("chat_id")
                if claimed_raw is not None:
                    claimed_chat = session.scalar(select(SupportChat).where(
                        SupportChat.id == UUID(str(claimed_raw)),
                        *context.scope_conditions(SupportChat),
                    ))
                    if claimed_chat is None:
                        raise scope_not_found()
                    context.assert_building_role(claimed_chat.building_id, "cskh")
                return existing.response_body
        lock_chat_changes(session, context)
        now = datetime.now(UTC)
        require_duty(session, context, now)
        active = int(session.scalar(select(func.count()).select_from(SupportChat).where(
            *conditions, SupportChat.staff_id == context.account_id, SupportChat.closed_at.is_(None),
        )) or 0)
        if active >= STAFF_CAPACITY:
            raise AppError("ERR-SUPPORT-CAPACITY", "Bạn đã nhận đủ số cuộc trò chuyện trong ca.", 409)
        chat = session.scalar(select(SupportChat).where(
            *conditions, SupportChat.closed_at.is_(None), ~valid_assignment(now),
        ).order_by(SupportChat.created_at, SupportChat.id).limit(1))
        if chat is None:
            body = {"chat_id": None}
            if safe_key is not None:
                remember_idempotency(
                    session,
                    context,
                    operation="support_chat.claim",
                    key=safe_key,
                    payload=payload_fingerprint,
                    resource_type="support_chat_claim",
                    resource_id=context.account_id,
                    response_status=200,
                    response_body=body,
                )
                session.commit()
            return body
        context.assert_building_role(chat.building_id, "cskh")
        if request.app.state.settings.support_calls_enabled:
            finish_calls(session, now, *context.scope_conditions(SupportCall), SupportCall.chat_id == chat.id)
        chat.staff_id = context.account_id
        chat.version += 1
        chat_id = chat.id
        body = {"chat_id": str(chat_id)}
        audit(
            session,
            context,
            request,
            event_type="SupportChatClaimed",
            action="claim",
            resource_type="support_chat",
            resource_id=chat_id,
            building_id=chat.building_id,
            after={"staff_id": str(context.account_id), "unit_id": str(chat.unit_id)},
            occurred_at=now,
        )
        if safe_key is not None:
            remember_idempotency(
                session,
                context,
                operation="support_chat.claim",
                key=safe_key,
                payload=payload_fingerprint,
                resource_type="support_chat",
                resource_id=chat_id,
                response_status=200,
                response_body=body,
            )
        queue_chat_realtime_event(session, request, chat, "claimed")
        session.commit()
        return {"chat_id": chat_id}


@router.post("/staff/conversations/{chat_id}/release")
def release_conversation(
    chat_id: UUID,
    request: Request,
    context: Context,
    values: Annotated[ReleaseChatInput | None, Body()] = None,
):
    staff_scope(context)
    reason = values.reason if values and values.reason else None
    with request.app.state.database.get_session() as session:
        lock_chat_changes(session, context)
        lock_single_chat_changes(session, context, chat_id)
        now = datetime.now(UTC)
        chat = chat_for(session, context, "staff", chat_id)
        if chat.closed_at is not None:
            raise AppError("ERR-SUPPORT-CLOSED", "Cuộc trò chuyện đã kết thúc.", 409)
        if request.app.state.settings.support_calls_enabled:
            finish_calls(session, now, *context.scope_conditions(SupportCall), SupportCall.chat_id == chat.id)
        notice = "Cuộc trò chuyện đã được chuyển lại hàng chờ để nhân viên tiếp theo hỗ trợ."
        append_system_message(session, chat, context.account_id, "staff", notice, now)
        previous_staff_id = chat.staff_id
        chat.staff_id = None
        chat.version += 1
        audit(
            session,
            context,
            request,
            event_type="SupportChatReleased",
            action="release",
            resource_type="support_chat",
            resource_id=chat.id,
            building_id=chat.building_id,
            before={"staff_id": str(context.account_id)},
            after={"staff_id": None, "status": "queued"},
            reason=reason,
            occurred_at=now,
        )
        queue_chat_realtime_event(session, request, chat, "released", staff_account_id=previous_staff_id)
        session.commit()
        return {"chat_id": chat.id, "status": "queued"}


@router.post("/staff/conversations/{chat_id}/messages")
def staff_send(chat_id: UUID, values: MessageInput, request: Request, context: Context):
    staff_scope(context)
    with request.app.state.database.get_session() as session:
        lock_single_chat_changes(session, context, chat_id)
        now = datetime.now(UTC)
        chat = chat_for(session, context, "staff", chat_id)
        result = append_message(session, context, chat, "staff", values, now)
        queue_chat_realtime_event(session, request, chat, "message", actor_side="staff")
        session.commit()
        return result


@router.post("/resident/attachments", status_code=201)
async def resident_upload_image(
    request: Request,
    response: Response,
    context: Context,
    unit_id: UUID = Query(...),
    client_message_id: UUID = Query(...),
    chat_id: UUID | None = Query(default=None),
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    file_name: str | None = Header(default=None, alias="X-File-Name", max_length=3200),
    caption_header: str | None = Header(default=None, alias="X-Message-Caption", max_length=16000),
):
    safe_key = validate_idempotency_key(idempotency_key)
    database = request.app.state.database

    def preauthorize():
        conditions = resident_scope(context)
        with database.get_session() as session:
            unit = unit_for(session, context, unit_id, "requests")
            if chat_id is not None:
                existing_chat = session.scalar(
                    select(SupportChat).where(*conditions, SupportChat.unit_id == unit.id, SupportChat.id == chat_id)
                )
                if existing_chat is None:
                    raise scope_not_found()

    await run_in_threadpool(preauthorize)
    mime_type, extension, name, caption = parse_upload_headers(
        request.headers.get("content-type"), file_name, caption_header,
    )
    content = await read_bounded_image_stream(request)

    def persist():
        digest = validate_chat_image_bytes(content, mime_type)
        payload_fingerprint = {
            "unit_id": str(unit_id),
            "chat_id": str(chat_id) if chat_id else None,
            "client_message_id": str(client_message_id),
            "caption": caption,
            "mime_type": mime_type,
            "sha256": digest,
        }
        actor = get_current_user_context(request, request.headers.get("Authorization"))
        conditions = resident_scope(actor)
        with database.get_session() as session:
            lock_idempotency_key(session, actor, operation=RESIDENT_IMAGE_OP, key=safe_key)
            unit = unit_for(session, actor, unit_id, "requests")
            scoped = select(SupportChat).where(*conditions, SupportChat.unit_id == unit.id)
            replay = idempotency_replay(
                session, actor, operation=RESIDENT_IMAGE_OP, key=safe_key, payload=payload_fingerprint,
            )
            if replay is not None and replay.response_body is not None:
                replayed_chat_id = UUID(str(replay.response_body["chat_id"]))
                replayed_chat = session.scalar(scoped.where(SupportChat.id == replayed_chat_id))
                if replayed_chat is None:
                    raise scope_not_found()
                return replay.response_body
            lock_chat_changes(session, actor)
            now = datetime.now(UTC)
            if chat_id is not None:
                lock_single_chat_changes(session, actor, chat_id)
                chat = session.scalar(scoped.where(SupportChat.id == chat_id))
                if chat is None:
                    raise scope_not_found()
            else:
                chat = session.scalar(
                    scoped.join(SupportChatMessage, SupportChatMessage.chat_id == SupportChat.id)
                    .where(
                        SupportChatMessage.sender_id == actor.account_id,
                        SupportChatMessage.client_message_id == client_message_id,
                    )
                    .limit(1)
                )
                if chat is None:
                    chat = session.scalar(scoped.where(SupportChat.closed_at.is_(None)))
                if chat is None:
                    enforce_new_chat_rate_limit(session, actor, now)
                    chat = SupportChat(**scope_values(actor, unit))
                    session.add(chat)
                    session.flush()
                    lock_single_chat_changes(session, actor, chat.id)
                else:
                    lock_single_chat_changes(session, actor, chat.id)
                    session.refresh(chat)
            written_path = None
            try:
                body, written_path = append_image_message(
                    session,
                    actor,
                    request,
                    chat,
                    "resident",
                    client_message_id=client_message_id,
                    caption=caption,
                    name=name,
                    mime_type=mime_type,
                    extension=extension,
                    content=content,
                    digest=digest,
                    now=now,
                )
                remember_idempotency(
                    session,
                    actor,
                    operation=RESIDENT_IMAGE_OP,
                    key=safe_key,
                    payload=payload_fingerprint,
                    resource_type="support_chat",
                    resource_id=chat.id,
                    response_status=201,
                    response_body=body,
                )
                queue_chat_realtime_event(session, request, chat, "message", actor_side="resident")
                session.commit()
                return body
            except Exception:
                if written_path is not None:
                    written_path.unlink(missing_ok=True)
                raise

    response.headers.update(PRIVATE_HEADERS)
    return await run_in_threadpool(persist)


@router.post("/staff/conversations/{chat_id}/attachments", status_code=201)
async def staff_upload_image(
    chat_id: UUID,
    request: Request,
    response: Response,
    context: Context,
    client_message_id: UUID = Query(...),
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    file_name: str | None = Header(default=None, alias="X-File-Name", max_length=3200),
    caption_header: str | None = Header(default=None, alias="X-Message-Caption", max_length=16000),
):
    safe_key = validate_idempotency_key(idempotency_key)
    database = request.app.state.database

    def preauthorize():
        staff_scope(context)
        with database.get_session() as session:
            chat_for(session, context, "staff", chat_id)

    await run_in_threadpool(preauthorize)
    mime_type, extension, name, caption = parse_upload_headers(
        request.headers.get("content-type"), file_name, caption_header,
    )
    content = await read_bounded_image_stream(request)

    def persist():
        digest = validate_chat_image_bytes(content, mime_type)
        payload_fingerprint = {
            "chat_id": str(chat_id),
            "client_message_id": str(client_message_id),
            "caption": caption,
            "mime_type": mime_type,
            "sha256": digest,
        }
        actor = get_current_user_context(request, request.headers.get("Authorization"))
        staff_scope(actor)
        with database.get_session() as session:
            lock_idempotency_key(session, actor, operation=STAFF_IMAGE_OP, key=safe_key)
            lock_single_chat_changes(session, actor, chat_id)
            chat = chat_for(session, actor, "staff", chat_id)
            replay = idempotency_replay(
                session, actor, operation=STAFF_IMAGE_OP, key=safe_key, payload=payload_fingerprint,
            )
            if replay is not None and replay.response_body is not None:
                return replay.response_body
            now = datetime.now(UTC)
            written_path = None
            try:
                body, written_path = append_image_message(
                    session,
                    actor,
                    request,
                    chat,
                    "staff",
                    client_message_id=client_message_id,
                    caption=caption,
                    name=name,
                    mime_type=mime_type,
                    extension=extension,
                    content=content,
                    digest=digest,
                    now=now,
                )
                remember_idempotency(
                    session,
                    actor,
                    operation=STAFF_IMAGE_OP,
                    key=safe_key,
                    payload=payload_fingerprint,
                    resource_type="support_chat",
                    resource_id=chat.id,
                    response_status=201,
                    response_body=body,
                )
                queue_chat_realtime_event(session, request, chat, "message", actor_side="staff")
                session.commit()
                return body
            except Exception:
                if written_path is not None:
                    written_path.unlink(missing_ok=True)
                raise

    response.headers.update(PRIVATE_HEADERS)
    return await run_in_threadpool(persist)


@router.get("/{side}/conversations/{chat_id}/messages/{sequence}/attachment", response_class=FileResponse)
def download_message_attachment(
    side: Side,
    chat_id: UUID,
    sequence: int,
    request: Request,
    context: Context,
):
    if sequence < 1:
        raise scope_not_found()
    with request.app.state.database.get_session() as session:
        chat = chat_for_read(session, context, side, chat_id)
        row = session.scalar(
            select(SupportChatMessage).where(
                SupportChatMessage.chat_id == chat.id,
                SupportChatMessage.sequence == sequence,
                SupportChatMessage.message_kind == "image",
            )
        )
        if row is None or not row.attachment_storage_key or not row.attachment_sha256:
            raise scope_not_found()
        path = verified_private_path(
            request.app.state.settings.private_storage_path,
            row.attachment_storage_key,
            row.attachment_sha256,
            row.attachment_size_bytes,
        )
        if path is None:
            raise scope_not_found()
        return FileResponse(
            path,
            media_type=row.attachment_mime_type or "application/octet-stream",
            filename=row.attachment_name or "hinh-anh",
            headers={
                **PRIVATE_HEADERS,
                "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": "default-src 'none'; img-src 'self'",
            },
        )


@router.get("/{side}/conversations/{chat_id}/messages")
def read_messages(
    side: Side,
    chat_id: UUID,
    request: Request,
    context: Context,
    before: Annotated[int | None, Query(ge=1)] = None,
    after: Annotated[int | None, Query(ge=0)] = None,
):
    if before is not None and after is not None:
        raise AppError("ERR-VALIDATION", "Chỉ dùng một trong hai tham số phân trang before hoặc after.", 422)
    with request.app.state.database.get_session() as session:
        chat = chat_for_read(session, context, side, chat_id)
        statement = (
            select(SupportChatMessage, Account.full_name)
            .join(Account, Account.id == SupportChatMessage.sender_id)
            .where(SupportChatMessage.chat_id == chat.id)
        )
        if after is not None:
            rows = session.execute(
                statement.where(SupportChatMessage.sequence > after)
                .order_by(SupportChatMessage.sequence.asc())
                .limit(MESSAGE_PAGE_SIZE + 1)
            ).all()
            page = rows[:MESSAGE_PAGE_SIZE]
            ordered = page
            next_before = None
            has_more_after = len(rows) > MESSAGE_PAGE_SIZE
        else:
            if before is not None:
                statement = statement.where(SupportChatMessage.sequence < before)
            rows = session.execute(
                statement.order_by(SupportChatMessage.sequence.desc())
                .limit(MESSAGE_PAGE_SIZE + 1)
            ).all()
            page = rows[:MESSAGE_PAGE_SIZE]
            ordered = list(reversed(page))
            next_before = page[-1][0].sequence if len(rows) > MESSAGE_PAGE_SIZE else None
            has_more_after = False
        read_seq = chat.resident_read_sequence if side == "resident" else chat.staff_read_sequence
        return {
            "items": [
                {
                    "sequence": row.sequence,
                    "sender": row.sender_kind,
                    "sender_name": sender_name,
                    "is_own": row.sender_id == context.account_id,
                    "message_kind": row.message_kind,
                    "body": row.body,
                    "attachment": (
                        {
                            "original_name": row.attachment_name,
                            "mime_type": row.attachment_mime_type,
                            "size_bytes": row.attachment_size_bytes,
                        }
                        if row.message_kind == "image" and row.attachment_name
                        else None
                    ),
                    "created_at": row.created_at,
                }
                for row, sender_name in ordered
            ],
            "before": next_before,
            "has_more_after": has_more_after,
            "last_sequence": chat.last_sequence or 0,
            "read_sequence": read_seq or 0,
        }


@router.post("/{side}/conversations/{chat_id}/read")
def mark_messages_read(
    side: Side,
    chat_id: UUID,
    request: Request,
    context: Context,
    values: Annotated[ReadMessagesInput | None, Body()] = None,
):
    with request.app.state.database.get_session() as session:
        lock_single_chat_changes(session, context, chat_id)
        chat = chat_for_read(session, context, side, chat_id)
        last_seq = chat.last_sequence or 0
        requested = last_seq if values is None or values.sequence is None else min(last_seq, values.sequence)
        if side == "resident":
            if requested > (chat.resident_read_sequence or 0):
                chat.resident_read_sequence = requested
            current_read = chat.resident_read_sequence or 0
        else:
            is_assigned_cskh = (
                chat.staff_id == context.account_id
                and bool(context.matching_grants(frozenset({"cskh"}), chat.building_id))
            )
            if is_assigned_cskh and requested > (chat.staff_read_sequence or 0):
                chat.staff_read_sequence = requested
            current_read = chat.staff_read_sequence or 0
        queue_chat_realtime_event(session, request, chat, "read")
        session.commit()
        return {
            "chat_id": chat.id,
            "read_sequence": current_read,
            "last_sequence": last_seq,
            "unread_count": max(0, last_seq - current_read),
        }


@router.post("/{side}/conversations/{chat_id}/close")
def close_conversation(side: Side, chat_id: UUID, request: Request, context: Context):
    with request.app.state.database.get_session() as session:
        lock_chat_changes(session, context)
        lock_single_chat_changes(session, context, chat_id)
        chat = chat_for(session, context, side, chat_id)
        if chat.closed_at is None:
            now = datetime.now(UTC)
            chat.closed_at = now
            chat.version += 1
            if request.app.state.settings.support_calls_enabled:
                finish_calls(session, now, *context.scope_conditions(SupportCall), SupportCall.chat_id == chat.id)
            audit(
                session,
                context,
                request,
                event_type="SupportChatClosed",
                action="close",
                resource_type="support_chat",
                resource_id=chat.id,
                building_id=chat.building_id,
                after={"closed_by_side": side, "closed_at": now.isoformat()},
                occurred_at=now,
            )
            queue_chat_realtime_event(session, request, chat, "closed")
        session.commit()
        return {"chat_id": chat_id}


@router.post("/staff/conversations/{chat_id}/link-service-request")
def link_service_request_from_chat(
    chat_id: UUID,
    values: LinkServiceRequestInput,
    request: Request,
    context: Context,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
):
    safe_key = validate_idempotency_key(idempotency_key)
    staff_scope(context)
    unique_sequences = list(dict.fromkeys(values.image_sequences))
    payload_fingerprint = {
        "chat_id": str(chat_id),
        "service_request_id": str(values.service_request_id),
        "image_sequences": unique_sequences,
    }
    with request.app.state.database.get_session() as session:
        lock_idempotency_key(session, context, operation=LINK_SERVICE_REQUEST_OP, key=safe_key)
        lock_single_chat_changes(session, context, chat_id)
        chat = chat_for(session, context, "staff", chat_id)
        service_request = scoped_service_request(session, context, values.service_request_id, lock=True)
        context.assert_building_role(service_request.building_id, "cskh")
        if service_request.building_id != chat.building_id or service_request.unit_id != chat.unit_id:
            raise scope_not_found()
        replay = idempotency_replay(
            session,
            context,
            operation=LINK_SERVICE_REQUEST_OP,
            key=safe_key,
            payload=payload_fingerprint,
        )
        if replay is not None and replay.response_body is not None:
            return replay.response_body
        if chat.linked_service_request_id is not None and chat.linked_service_request_id != service_request.id:
            raise AppError(
                "ERR-SUPPORT-ALREADY-LINKED",
                "Cuộc trò chuyện này đã được liên kết với một yêu cầu dịch vụ khác.",
                409,
            )
        selected_messages: list[SupportChatMessage] = []
        if unique_sequences:
            found_rows = session.scalars(select(SupportChatMessage).where(
                SupportChatMessage.chat_id == chat.id,
                SupportChatMessage.message_kind == "image",
                SupportChatMessage.sequence.in_(unique_sequences),
            )).all()
            by_seq = {row.sequence: row for row in found_rows}
            if len(by_seq) != len(unique_sequences):
                raise scope_not_found()
            selected_messages = [by_seq[seq] for seq in unique_sequences]

        existing_digests = set(session.scalars(select(Attachment.sha256).where(
            Attachment.service_request_id == service_request.id,
            Attachment.tenant_id == service_request.tenant_id,
            Attachment.site_id == service_request.site_id,
            Attachment.is_quarantined.is_(False),
        )).all())
        now = datetime.now(UTC)
        storage_root = request.app.state.settings.private_storage_path
        written_paths = []
        attachment_ids: list[str] = []
        try:
            for msg in selected_messages:
                if not msg.attachment_storage_key or not msg.attachment_sha256 or not msg.attachment_mime_type:
                    raise scope_not_found()
                source_path = verified_private_path(
                    storage_root,
                    msg.attachment_storage_key,
                    msg.attachment_sha256,
                    msg.attachment_size_bytes,
                )
                if source_path is None:
                    raise AppError("ERR-FILE-NOTFOUND", "Không thể đọc ảnh nguồn từ cuộc trò chuyện.", 409)
                raw_bytes = source_path.read_bytes()
                digest = validate_chat_image_bytes(raw_bytes, msg.attachment_mime_type)
                if digest in existing_digests:
                    continue
                extension = ".png" if msg.attachment_mime_type == "image/png" else ".jpg"
                target_key = f"resident/{service_request.tenant_id}/{service_request.site_id}/{uuid4().hex}{extension}"
                written_path = write_private_bytes(storage_root, target_key, raw_bytes)
                written_paths.append(written_path)
                attachment = Attachment(
                    tenant_id=service_request.tenant_id,
                    site_id=service_request.site_id,
                    building_id=service_request.building_id,
                    service_request_id=service_request.id,
                    uploaded_by_id=context.account_id,
                    original_name=msg.attachment_name or f"anh-ho-tro{extension}",
                    storage_key=target_key,
                    mime_type=msg.attachment_mime_type,
                    size_bytes=len(raw_bytes),
                    sha256=digest,
                    is_quarantined=False,
                )
                session.add(attachment)
                session.flush()
                existing_digests.add(digest)
                attachment_ids.append(str(attachment.id))

            newly_linked = chat.linked_service_request_id != service_request.id
            chat.linked_service_request_id = service_request.id
            if newly_linked:
                notice = (
                    f"Đã tạo yêu cầu dịch vụ {service_request.code} kèm {len(attachment_ids)} ảnh từ cuộc trò chuyện."
                    if attachment_ids
                    else f"Đã tạo yêu cầu dịch vụ {service_request.code} từ cuộc trò chuyện này."
                )
                append_system_message(session, chat, context.account_id, "staff", notice, now)
            elif attachment_ids:
                notice = f"Đã chuyển thêm {len(attachment_ids)} ảnh từ cuộc trò chuyện sang yêu cầu {service_request.code}."
                append_system_message(session, chat, context.account_id, "staff", notice, now)
            else:
                chat.version += 1

            body = {
                "chat_id": str(chat.id),
                "service_request_id": str(service_request.id),
                "service_request_code": service_request.code,
                "transferred_count": len(attachment_ids),
                "attachment_ids": attachment_ids,
            }
            audit(
                session,
                context,
                request,
                event_type="SupportChatServiceRequestLinked",
                action="link_service_request",
                resource_type="support_chat",
                resource_id=chat.id,
                building_id=chat.building_id,
                after={
                    "service_request_id": str(service_request.id),
                    "service_request_code": service_request.code,
                    "transferred_count": len(attachment_ids),
                    "image_sequences": unique_sequences,
                },
                occurred_at=now,
            )
            remember_idempotency(
                session,
                context,
                operation=LINK_SERVICE_REQUEST_OP,
                key=safe_key,
                payload=payload_fingerprint,
                resource_type="support_chat",
                resource_id=chat.id,
                response_status=200,
                response_body=body,
            )
            queue_chat_realtime_event(session, request, chat, "linked_request")
            session.commit()
            return body
        except Exception:
            for written_path in written_paths:
                written_path.unlink(missing_ok=True)
            raise


@router.post("/resident/conversations/{chat_id}/csat")
def submit_support_chat_csat(
    chat_id: UUID,
    values: ChatCsatInput,
    request: Request,
    context: Context,
):
    resident_scope(context)
    clean_comment = values.comment or None
    with request.app.state.database.get_session() as session:
        lock_single_chat_changes(session, context, chat_id)
        chat = chat_for(session, context, "resident", chat_id)
        if chat.closed_at is None:
            raise AppError(
                "ERR-SUPPORT-NOT-CLOSED",
                "Chỉ đánh giá mức độ hài lòng sau khi cuộc trò chuyện đã kết thúc.",
                409,
            )
        if chat.csat_score is not None:
            if chat.csat_score == values.score and (chat.csat_comment or None) == clean_comment:
                return {
                    "chat_id": chat.id,
                    "csat_score": chat.csat_score,
                    "csat_comment": chat.csat_comment,
                    "csat_submitted_at": chat.csat_submitted_at,
                }
            raise AppError(
                "ERR-CSAT-ALREADY-SUBMITTED",
                "Cuộc trò chuyện này đã được đánh giá trước đó.",
                409,
            )
        now = datetime.now(UTC)
        chat.csat_score = values.score
        chat.csat_comment = clean_comment
        chat.csat_submitted_at = now
        chat.version += 1
        audit(
            session,
            context,
            request,
            event_type="SupportChatCsatSubmitted",
            action="rate",
            resource_type="support_chat",
            resource_id=chat.id,
            building_id=chat.building_id,
            after={
                "csat_score": values.score,
                "has_comment": bool(clean_comment),
            },
            occurred_at=now,
        )
        queue_chat_realtime_event(session, request, chat, "csat")
        session.commit()
        return {
            "chat_id": chat.id,
            "csat_score": chat.csat_score,
            "csat_comment": chat.csat_comment,
            "csat_submitted_at": chat.csat_submitted_at,
        }
