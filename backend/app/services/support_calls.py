from hashlib import sha256
from sqlalchemy import func, or_, select

from app.models.support_call import SupportCall
from app.models.support_chat import SupportChat, SupportChatMessage


def lock_support_scope(session, tenant_id, site_id):
    scope = f"support-chat:{tenant_id}:{site_id}"
    key = int.from_bytes(sha256(scope.encode()).digest()[:8], "big", signed=True)
    session.execute(select(func.pg_advisory_xact_lock(key)))


def lock_conversation_scope(session, tenant_id, site_id, chat_id):
    scope = f"support-chat-conv:{tenant_id}:{site_id}:{chat_id}"
    key = int.from_bytes(sha256(scope.encode()).digest()[:8], "big", signed=True)
    session.execute(select(func.pg_advisory_xact_lock(key)))


def calls_expired(now):
    return or_(
        SupportCall.expires_at <= now,
        SupportCall.accepted_at.is_not(None)
        & or_(
            SupportCall.resident_until.is_(None),
            SupportCall.staff_until.is_(None),
            SupportCall.resident_until <= now,
            SupportCall.staff_until <= now,
        ),
    )


def format_duration_mmss(duration_seconds: int) -> str:
    minutes, seconds = divmod(max(0, duration_seconds), 60)
    hours, minutes = divmod(minutes, 60)
    if hours > 0:
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
    return f"{minutes:02d}:{seconds:02d}"


def call_event_text(reason: str, duration_seconds: int | None, was_accepted: bool = False) -> str:
    if reason == "ended":
        if not was_accepted:
            return "Đã hủy lời mời gọi thoại."
        if duration_seconds is not None:
            return f"Cuộc gọi thoại đã kết thúc ({format_duration_mmss(duration_seconds)})."
        return "Cuộc gọi thoại đã kết thúc."
    if reason == "declined":
        return "Lời mời gọi thoại đã bị từ chối."
    if reason == "missed":
        return "Cuộc gọi thoại nhỡ."
    if duration_seconds is not None:
        return f"Cuộc gọi thoại bị gián đoạn ({format_duration_mmss(duration_seconds)})."
    return "Cuộc gọi thoại bị gián đoạn."


def record_call_timeline_event(session, chat: SupportChat, call: SupportCall, now) -> None:
    if call.event_logged:
        return
    sender_id = call.resident_id if call.caller_side == "resident" else call.staff_id
    existing = session.scalar(select(SupportChatMessage.id).where(
        SupportChatMessage.chat_id == chat.id,
        SupportChatMessage.sender_id == sender_id,
        SupportChatMessage.client_message_id == call.id,
    ))
    if existing is not None:
        call.event_logged = True
        return
    previous_seq = max(
        chat.last_sequence or 0,
        session.scalar(select(func.max(SupportChatMessage.sequence)).where(
            SupportChatMessage.chat_id == chat.id,
        )) or 0,
    )
    next_seq = previous_seq + 1
    body = call_event_text(
        call.end_reason or "ended",
        call.duration_seconds,
        was_accepted=call.accepted_at is not None,
    )
    session.add(SupportChatMessage(
        chat_id=chat.id,
        sender_id=sender_id,
        client_message_id=call.id,
        sequence=next_seq,
        sender_kind=call.caller_side,
        message_kind="call_event",
        body=body,
    ))
    if call.end_reason == "ended":
        if chat.resident_read_sequence >= previous_seq:
            chat.resident_read_sequence = next_seq
        if chat.staff_read_sequence >= previous_seq:
            chat.staff_read_sequence = next_seq
    elif call.end_reason == "missed":
        if call.caller_side == "resident" and chat.resident_read_sequence >= previous_seq:
            chat.resident_read_sequence = next_seq
        elif call.caller_side == "staff" and chat.staff_read_sequence >= previous_seq:
            chat.staff_read_sequence = next_seq
    elif call.end_reason == "declined":
        if call.caller_side == "resident" and chat.staff_read_sequence >= previous_seq:
            chat.staff_read_sequence = next_seq
        elif call.caller_side == "staff" and chat.resident_read_sequence >= previous_seq:
            chat.resident_read_sequence = next_seq
    chat.last_sequence = next_seq
    chat.last_message_at = now
    chat.last_message_preview = body[:240]
    chat.last_sender_kind = call.caller_side
    chat.version += 1
    call.event_logged = True


def finalize_call_row(session, call: SupportCall, now, reason: str, chat: SupportChat | None = None) -> None:
    if call.ended_at is None:
        deadlines = [now, call.expires_at]
        if call.accepted_at is not None:
            deadlines.extend((call.resident_until, call.staff_until))
        call.ended_at = min(deadline for deadline in deadlines if deadline is not None)
        call.end_reason = reason
    if call.accepted_at is not None and call.duration_seconds is None:
        call.duration_seconds = max(0, int((call.ended_at - call.accepted_at).total_seconds()))
    call.offer = None
    call.answer = None
    target_chat = chat or session.get(SupportChat, call.chat_id)
    if target_chat is not None:
        record_call_timeline_event(session, target_chat, call, now)


def finish_calls(session, now, *conditions, reason="interrupted"):
    open_calls = session.scalars(select(SupportCall).where(
        SupportCall.ended_at.is_(None), *conditions,
    )).all()
    if not open_calls:
        return []
    scopes = sorted(
        {(call.tenant_id, call.site_id, call.chat_id) for call in open_calls},
        key=lambda item: (str(item[0]), str(item[1]), str(item[2])),
    )
    for tenant_id, site_id, chat_id in scopes:
        lock_conversation_scope(session, tenant_id, site_id, chat_id)
    chats_by_id = {
        row.id: row
        for row in session.scalars(select(SupportChat).where(
            SupportChat.id.in_([call.chat_id for call in open_calls]),
        )).all()
    }
    for row in chats_by_id.values():
        session.refresh(row)
    finished = []
    for call in open_calls:
        session.refresh(call)
        if call.ended_at is not None:
            continue
        resolved = reason(call) if callable(reason) else reason
        if resolved is None:
            continue
        finalize_call_row(session, call, now, resolved, chat=chats_by_id.get(call.chat_id))
        finished.append(call)
    return finished


def expired_call_reason(call, now):
    if call.expires_at <= now:
        return "missed" if call.accepted_at is None else "interrupted"
    if call.accepted_at is not None and any(
        deadline is None or deadline <= now for deadline in (call.resident_until, call.staff_until)
    ):
        return "interrupted"
    return None


def expire_calls(session, now, *conditions):
    return finish_calls(
        session,
        now,
        *conditions,
        calls_expired(now),
        reason=lambda call: expired_call_reason(call, now),
    )


def has_expired_open_calls(session, now, *conditions) -> bool:
    return session.scalar(select(SupportCall.id).where(
        SupportCall.ended_at.is_(None),
        calls_expired(now),
        *conditions,
    ).limit(1)) is not None


def sweep_expired_calls_if_needed(session, tenant_id, site_id, now, *conditions, chat_id=None) -> bool:
    if not has_expired_open_calls(session, now, *conditions):
        return False
    if chat_id is not None:
        lock_conversation_scope(session, tenant_id, site_id, chat_id)
    else:
        lock_support_scope(session, tenant_id, site_id)
    expired = expire_calls(session, now, *conditions)
    if expired:
        session.flush()
    return bool(expired)


def incoming_chat_ids(session, tenant_id, site_id, chat_ids, side, now):
    if not chat_ids:
        return set()
    return set(session.scalars(select(SupportCall.chat_id).where(
        SupportCall.tenant_id == tenant_id, SupportCall.site_id == site_id,
        SupportCall.chat_id.in_(chat_ids), SupportCall.ended_at.is_(None),
        SupportCall.accepted_at.is_(None), SupportCall.caller_side != side,
        SupportCall.expires_at > now,
    )))


def active_call_chat_ids(session, tenant_id, site_id, chat_ids, now):
    if not chat_ids:
        return set()
    return set(session.scalars(select(SupportCall.chat_id).where(
        SupportCall.tenant_id == tenant_id, SupportCall.site_id == site_id,
        SupportCall.chat_id.in_(chat_ids), SupportCall.ended_at.is_(None),
        SupportCall.accepted_at.is_not(None), ~calls_expired(now),
    )))
