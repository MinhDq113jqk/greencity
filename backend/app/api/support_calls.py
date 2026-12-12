from base64 import b64encode
from datetime import UTC, datetime, timedelta
from hmac import digest
from secrets import token_hex
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import AfterValidator, BaseModel, StringConstraints
from sqlalchemy import or_, select

from app.api.support_chat import Context, Side, chat_for, lock_chat_changes, lock_single_chat_changes, valid_assignment
from app.core.exceptions import AppError
from app.core.policy import scope_not_found
from app.models.support_call import SupportCall
from app.models.support_chat import SupportChat
from app.services.r2 import audit
from app.services.realtime_events import RealtimeEvent, queue_realtime_event
from app.services.support_calls import (
    calls_expired,
    expire_calls,
    expired_call_reason,
    finalize_call_row,
    record_call_timeline_event,
    sweep_expired_calls_if_needed,
)

router = APIRouter(prefix="/support-chat", tags=["Resident voice calls"])
CALL_PATH = "/{side}/conversations/{chat_id}/call"
RING_TIME = timedelta(seconds=45)
MEDIA_LEASE = timedelta(seconds=42)
MAX_CALL_TIME = timedelta(minutes=50)


def voice_settings(request: Request):
    settings = request.app.state.settings
    if not settings.support_calls_enabled:
        raise scope_not_found()
    return settings


def validate_audio_sdp(sdp):
    lines = sdp.splitlines()
    media = [line for line in lines if line.startswith("m=")]
    if (
        not lines or lines[0] != "v=0" or "\0" in sdp or len(media) != 1
        or not media[0].startswith("m=audio ")
        or not any(line.startswith("a=fingerprint:") for line in lines)
    ):
        raise ValueError("Expected an audio-only WebRTC description")
    return sdp


AudioDescription = Annotated[str, StringConstraints(max_length=24_000), AfterValidator(validate_audio_sdp)]


class CallStart(BaseModel):
    call_id: UUID
    sdp: AudioDescription


class CallAction(BaseModel):
    action: Literal["accept", "decline", "hangup", "heartbeat", "failed"]
    sdp: AudioDescription | None = None


def assigned(session, context, chat, now):
    return chat.closed_at is None and session.scalar(select(SupportChat.id).where(
        *context.scope_conditions(SupportChat), SupportChat.id == chat.id, valid_assignment(now),
    )) is not None


def require_assignment(session, context, chat, now):
    if not assigned(session, context, chat, now):
        raise AppError("ERR-SUPPORT-CALL-UNAVAILABLE", "Cần nhân viên đang phụ trách để gọi thoại.", 409)


def call_conditions(context, chat, side):
    participant = SupportCall.resident_id if side == "resident" else SupportCall.staff_id
    return (*context.scope_conditions(SupportCall), SupportCall.chat_id == chat.id,
            participant == context.account_id)


def computed_end_reason(call: SupportCall, chat: SupportChat, available: bool, now: datetime) -> str | None:
    if call.end_reason is not None:
        return call.end_reason
    if not available or call.staff_id != chat.staff_id:
        return "interrupted"
    return expired_call_reason(call, now)


def call_view(call, chat, side, available, now):
    if call is None:
        return {"available": available, "call": None}
    reason = computed_end_reason(call, chat, available, now)
    state = "ended" if reason else "accepted" if call.accepted_at else "ringing"
    return {"available": available, "call": {
        "id": call.id, "state": state, "caller": call.caller_side,
        "accepted_at": call.accepted_at, "reason": reason,
        "duration_seconds": call.duration_seconds,
        "offer": call.offer if state == "ringing" and call.caller_side != side else None,
        "answer": call.answer if state == "accepted" and call.caller_side == side else None,
    }}


@router.get(CALL_PATH)
def current_call(side: Side, chat_id: UUID, request: Request, context: Context):
    voice_settings(request)
    site_id = context.assert_active_site()
    with request.app.state.database.get_session() as session:
        chat = chat_for(session, context, side, chat_id)
        now = datetime.now(UTC)
        changed = sweep_expired_calls_if_needed(
            session,
            context.tenant_id,
            site_id,
            now,
            *context.scope_conditions(SupportCall),
            SupportCall.chat_id == chat.id,
            chat_id=chat.id,
        )
        available = assigned(session, context, chat, now)
        call = session.scalar(select(SupportCall).where(*call_conditions(context, chat, side)).order_by(
            SupportCall.ended_at.is_not(None), SupportCall.created_at.desc(), SupportCall.id.desc(),
        ).limit(1))
        if call is not None and call.ended_at is None:
            reason = computed_end_reason(call, chat, available, now)
            if reason is not None:
                lock_single_chat_changes(session, context, chat.id)
                session.refresh(chat)
                session.refresh(call)
                available = assigned(session, context, chat, now)
                reason = computed_end_reason(call, chat, available, now)
                if call.ended_at is None and reason is not None:
                    finalize_call_row(session, call, now, reason, chat=chat)
                    changed = True
        if changed:
            session.commit()
        return call_view(call, chat, side, available, now)


@router.get(CALL_PATH + "/ice")
def ice_configuration(side: Side, chat_id: UUID, request: Request, context: Context):
    settings = voice_settings(request)
    now = datetime.now(UTC)
    with request.app.state.database.get_session() as session:
        chat = chat_for(session, context, side, chat_id)
        require_assignment(session, context, chat, now)
    stun = [url for url in settings.support_call_stun_urls if url.startswith(("stun:", "stuns:"))]
    turn = [url for url in settings.support_call_turn_urls if url.startswith(("turn:", "turns:"))]
    servers = [{"urls": stun}] if stun else []
    secret = settings.support_call_turn_secret
    if turn and secret and secret.get_secret_value():
        expires = int((now + timedelta(hours=1)).timestamp())
        username = f"{expires}:{token_hex(12)}"
        credential = b64encode(digest(secret.get_secret_value().encode(), username.encode(), "sha1")).decode()
        servers.append({"urls": turn, "username": username, "credential": credential})
    return {"ice_servers": servers}


@router.post(CALL_PATH)
def start_call(side: Side, chat_id: UUID, values: CallStart, request: Request, context: Context):
    voice_settings(request)
    with request.app.state.database.get_session() as session:
        lock_chat_changes(session, context)
        chat = chat_for(session, context, side, chat_id)
        now = datetime.now(UTC)
        require_assignment(session, context, chat, now)
        scope = context.scope_conditions(SupportCall)
        expire_calls(
            session,
            now,
            *scope,
            or_(
                SupportCall.chat_id == chat.id,
                SupportCall.resident_id == chat.account_id,
                SupportCall.staff_id == chat.staff_id,
            ),
        )
        existing = session.scalar(select(SupportCall).where(
            *call_conditions(context, chat, side), SupportCall.id == values.call_id,
            SupportCall.caller_side == side,
        ))
        if existing is not None:
            result = call_view(existing, chat, side, True, now)
            session.commit()
            return result
        busy = session.scalar(select(SupportCall.id).join(SupportChat, SupportChat.id == SupportCall.chat_id).where(
            *scope, SupportCall.ended_at.is_(None), ~calls_expired(now),
            SupportChat.closed_at.is_(None), SupportChat.staff_id == SupportCall.staff_id,
            valid_assignment(now),
            or_(SupportCall.resident_id == chat.account_id, SupportCall.staff_id == chat.staff_id),
        ).limit(1))
        if busy is not None:
            raise AppError("ERR-SUPPORT-CALL-BUSY", "Đang có cuộc gọi khác. Hãy tiếp tục nhắn tin hoặc thử lại sau.", 409)
        call = SupportCall(
            id=values.call_id, chat_id=chat.id, tenant_id=chat.tenant_id, site_id=chat.site_id,
            resident_id=chat.account_id, staff_id=chat.staff_id, caller_side=side,
            expires_at=now + RING_TIME, offer=values.sdp,
        )
        session.add(call)
        session.flush()
        audit(
            session,
            context,
            request,
            event_type="SupportCallStarted",
            action="start",
            resource_type="support_call",
            resource_id=call.id,
            building_id=chat.building_id,
            after={"chat_id": str(chat.id), "caller_side": side},
            occurred_at=now,
        )
        result = call_view(call, chat, side, True, now)
        queue_realtime_event(
            session,
            request,
            RealtimeEvent(
                kind="support_call",
                tenant_id=chat.tenant_id,
                site_id=chat.site_id,
                action="ringing",
                actor_side=side,
                building_id=chat.building_id,
                unit_id=chat.unit_id,
                chat_id=chat.id,
                resident_account_id=chat.account_id,
                staff_account_id=chat.staff_id,
                supervisor_building_id=chat.building_id,
            ),
        )
        session.commit()
        return result


@router.post(CALL_PATH + "/{call_id}/actions")
def update_call(side: Side, chat_id: UUID, call_id: UUID, values: CallAction, request: Request, context: Context):
    voice_settings(request)
    with request.app.state.database.get_session() as session:
        lock_single_chat_changes(session, context, chat_id)
        chat = chat_for(session, context, side, chat_id)
        now = datetime.now(UTC)
        available = assigned(session, context, chat, now)
        call = session.scalar(select(SupportCall).where(
            *call_conditions(context, chat, side), SupportCall.id == call_id,
        ))
        if call is None:
            raise scope_not_found()
        state = call_view(call, chat, side, available, now)["call"]
        if state["state"] == "ended":
            if call.ended_at is None:
                finalize_call_row(session, call, now, state["reason"], chat=chat)
            elif not call.event_logged:
                record_call_timeline_event(session, chat, call, now)
        elif values.action == "accept":
            if state["state"] != "ringing" or call.caller_side == side or values.sdp is None:
                raise AppError("ERR-SUPPORT-CALL-STATE", "Lời mời gọi không còn hiệu lực.", 409)
            call.accepted_at, call.expires_at = now, now + MAX_CALL_TIME
            call.resident_until = call.staff_until = now + MEDIA_LEASE
            call.answer, call.offer = values.sdp, None
            audit(
                session,
                context,
                request,
                event_type="SupportCallAccepted",
                action="accept",
                resource_type="support_call",
                resource_id=call.id,
                building_id=chat.building_id,
                after={"chat_id": str(chat.id), "accepted_by_side": side},
                occurred_at=now,
            )
        elif values.action == "heartbeat":
            if call.accepted_at is not None:
                if side == "resident":
                    call.resident_until = now + MEDIA_LEASE
                else:
                    call.staff_until = now + MEDIA_LEASE
                if call.caller_side == side:
                    call.answer = None
        else:
            if values.action == "decline" and (call.accepted_at is not None or call.caller_side == side):
                raise AppError("ERR-SUPPORT-CALL-STATE", "Lời mời gọi không còn hiệu lực.", 409)
            reason = {"decline": "declined", "failed": "interrupted", "hangup": "ended"}[values.action]
            finalize_call_row(session, call, now, reason, chat=chat)
            audit(
                session,
                context,
                request,
                event_type="SupportCallEnded",
                action=values.action,
                resource_type="support_call",
                resource_id=call.id,
                building_id=chat.building_id,
                after={
                    "chat_id": str(chat.id),
                    "ended_by_side": side,
                    "end_reason": call.end_reason,
                    "duration_seconds": call.duration_seconds,
                },
                occurred_at=now,
            )
        result = call_view(call, chat, side, available, now)
        if values.action != "heartbeat":
            queue_realtime_event(
                session,
                request,
                RealtimeEvent(
                    kind="support_call",
                    tenant_id=chat.tenant_id,
                    site_id=chat.site_id,
                    action=values.action,
                    actor_side=side,
                    building_id=chat.building_id,
                    unit_id=chat.unit_id,
                    chat_id=chat.id,
                    resident_account_id=chat.account_id,
                    staff_account_id=chat.staff_id,
                    supervisor_building_id=chat.building_id,
                ),
            )
        session.commit()
        return result
