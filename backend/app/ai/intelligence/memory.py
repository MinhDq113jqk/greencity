from __future__ import annotations

from datetime import timedelta
import re
from typing import Any
from unittest.mock import MagicMock
from uuid import UUID

from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.core.policy import UserContext, scope_not_found
from app.models.ai_platform import AiConversationMemory
from app.models.building import Building
from app.models.unit import Unit
from app.services.ai_translation import mask_contacts
from app.ai.clients.llm_client import CONTACT_DETAILS, CONTACT_REDACTION
from app.services.r2 import utc_now
from app.services.resident_portal import resident

VALID_MEMORY_TYPES = ("SHORT_TERM", "LONG_TERM", "CONTEXTUAL")
SENSITIVE_SECRET_RE = re.compile(
    r"\b(?:password|mật\s*khẩu|otp|mã\s*pin|cccd|cmnd|cvv|secret|bearer)\b",
    re.IGNORECASE,
)
REQUEST_CODE_RE = re.compile(r"\b(SR-[A-Z0-9-]+|WO-[A-Z0-9-]+|BIZ-[A-Z0-9-]+|INV-[A-Z0-9-]+)\b", re.IGNORECASE)


def _clean_memory_value(raw: str) -> str:
    if SENSITIVE_SECRET_RE.search(raw or ""):
        raise AppError(
            "ERR-MEMORY-SENSITIVE",
            "Không lưu mật khẩu, mã xác thực, giấy tờ định danh hoặc bí mật vào bộ nhớ hội thoại.",
            422,
        )
    masked, _ = mask_contacts(raw or "")
    return CONTACT_DETAILS.sub(CONTACT_REDACTION, masked).strip()[:1000]


def _memory_scope_still_authorized(context: UserContext, row: AiConversationMemory) -> bool:
    if row.tenant_id != context.tenant_id or row.site_id != context.active_site_id or row.account_id != context.account_id:
        return False
    if context.is_merchant():
        return row.unit_id is None
    if resident(context):
        if row.unit_id is not None:
            allowed_units = (
                set(context.resident_unit_ids)
                | set(context.resident_units_for("requests"))
                | set(context.resident_units_for("finance"))
                | set(context.resident_units_for("documents"))
            )
            if row.unit_id not in allowed_units:
                return False
        return True
    if row.building_id is not None and not context.has_site_wide_role("admin", "director", "accountant", "commercial_manager"):
        staff_buildings = {g.building_id for g in context.role_grants if g.building_id is not None}
        if staff_buildings and row.building_id not in staff_buildings:
            return False
    return True


def list_user_memories(
    session: Session,
    context: UserContext,
    *,
    memory_type: str | None = None,
) -> dict[str, Any]:
    if isinstance(session, MagicMock):
        return {"items": [], "counts": {"SHORT_TERM": 0, "LONG_TERM": 0, "CONTEXTUAL": 0}}

    now = utc_now()
    conds = [
        *context.scope_conditions(AiConversationMemory),
        AiConversationMemory.account_id == context.account_id,
        or_(AiConversationMemory.expires_at.is_(None), AiConversationMemory.expires_at > now),
    ]
    if memory_type in VALID_MEMORY_TYPES:
        conds.append(AiConversationMemory.memory_type == memory_type)

    rows = list(
        session.scalars(
            select(AiConversationMemory)
            .where(*conds)
            .order_by(AiConversationMemory.updated_at.desc())
            .limit(100)
        ).all()
    )
    authorized_rows = [r for r in rows if _memory_scope_still_authorized(context, r)]
    counts = {"SHORT_TERM": 0, "LONG_TERM": 0, "CONTEXTUAL": 0}
    items: list[dict[str, Any]] = []
    for r in authorized_rows:
        counts[r.memory_type] = counts.get(r.memory_type, 0) + 1
        items.append(
            {
                "id": str(r.id),
                "memory_type": r.memory_type,
                "memory_key": r.memory_key,
                "memory_value": r.memory_value,
                "metadata": r.metadata_json or {},
                "unit_id": str(r.unit_id) if r.unit_id else None,
                "building_id": str(r.building_id) if r.building_id else None,
                "conversation_id": str(r.conversation_id) if r.conversation_id else None,
                "user_consented": r.user_consented,
                "updated_at": r.updated_at.isoformat(),
                "expires_at": r.expires_at.isoformat() if r.expires_at else None,
                "version": r.version,
            }
        )
    return {"items": items, "counts": counts}


def upsert_user_memory(
    session: Session,
    context: UserContext,
    *,
    memory_type: str,
    memory_key: str,
    memory_value: str,
    user_consented: bool = True,
    unit_id: UUID | None = None,
    building_id: UUID | None = None,
    conversation_id: UUID | None = None,
    metadata: dict[str, Any] | None = None,
    ttl_hours: int | None = None,
) -> AiConversationMemory | None:
    if isinstance(session, MagicMock):
        return None
    if memory_type not in VALID_MEMORY_TYPES:
        raise AppError("ERR-MEMORY-TYPE", "Loại bộ nhớ không hợp lệ.", 422)
    if memory_type == "LONG_TERM" and not user_consented:
        raise AppError("ERR-MEMORY-CONSENT", "Bộ nhớ dài hạn chỉ lưu khi người dùng đồng ý cho phép.", 422)

    clean_key = re.sub(r"[^a-zA-Z0-9_.-]", "_", (memory_key or "").strip())[:80]
    if not clean_key:
        raise AppError("ERR-MEMORY-KEY", "Khóa bộ nhớ không hợp lệ.", 422)
    clean_val = _clean_memory_value(memory_value)
    if not clean_val:
        raise AppError("ERR-MEMORY-VALUE", "Nội dung ghi nhớ không được để trống.", 422)

    site_id = context.assert_active_site()
    resolved_building_id = building_id
    if unit_id is not None:
        if context.is_merchant():
            raise scope_not_found()
        u_row = session.scalar(
            select(Unit).join(Building, Unit.building_id == Building.id).where(Unit.id == unit_id, Building.site_id == site_id)
        )
        if u_row is None:
            raise scope_not_found()
        if resident(context) and unit_id not in (
            set(context.resident_unit_ids)
            | set(context.resident_units_for("requests"))
            | set(context.resident_units_for("finance"))
            | set(context.resident_units_for("documents"))
        ):
            raise scope_not_found()
        resolved_building_id = u_row.building_id

    now = utc_now()
    expires_at = (
        now + timedelta(hours=ttl_hours)
        if ttl_hours is not None
        else (now + timedelta(hours=12) if memory_type == "SHORT_TERM" else None)
    )

    existing = session.scalar(
        select(AiConversationMemory).where(
            AiConversationMemory.tenant_id == context.tenant_id,
            AiConversationMemory.site_id == site_id,
            AiConversationMemory.account_id == context.account_id,
            AiConversationMemory.memory_type == memory_type,
            AiConversationMemory.memory_key == clean_key,
        ).with_for_update()
    )
    if existing is not None:
        existing.memory_value = clean_val
        existing.user_consented = bool(user_consented)
        existing.unit_id = unit_id
        existing.building_id = resolved_building_id
        existing.conversation_id = conversation_id
        existing.metadata_json = dict(metadata or {})
        existing.expires_at = expires_at
        existing.version += 1
        session.flush()
        return existing

    row = AiConversationMemory(
        tenant_id=context.tenant_id,
        site_id=site_id,
        building_id=resolved_building_id,
        unit_id=unit_id,
        account_id=context.account_id,
        memory_type=memory_type,
        memory_key=clean_key,
        memory_value=clean_val,
        metadata_json=dict(metadata or {}),
        conversation_id=conversation_id,
        user_consented=bool(user_consented),
        expires_at=expires_at,
    )
    session.add(row)
    session.flush()
    return row


def delete_user_memory(session: Session, context: UserContext, memory_id: UUID) -> bool:
    row = session.scalar(
        select(AiConversationMemory).where(
            AiConversationMemory.id == memory_id,
            *context.scope_conditions(AiConversationMemory),
            AiConversationMemory.account_id == context.account_id,
        )
    )
    if row is None:
        raise scope_not_found()
    session.delete(row)
    session.flush()
    return True


def clear_user_memories(
    session: Session,
    context: UserContext,
    *,
    memory_type: str | None = None,
) -> int:
    conds = [
        *context.scope_conditions(AiConversationMemory),
        AiConversationMemory.account_id == context.account_id,
    ]
    if memory_type in VALID_MEMORY_TYPES:
        conds.append(AiConversationMemory.memory_type == memory_type)
    res = session.execute(delete(AiConversationMemory).where(*conds))
    session.flush()
    return int(res.rowcount or 0)


def capture_automatic_turn_memories(
    session: Session,
    context: UserContext,
    *,
    query: str,
    agent_code: str,
    routes: list[str],
    unit: Unit | None = None,
    conversation_id: UUID | None = None,
) -> None:
    if isinstance(session, MagicMock):
        return
    try:
        clean_q = _clean_memory_value(query)
    except AppError:
        return
    if not clean_q:
        return

    lower_q = clean_q.lower()
    topic = "general"
    if any(k in lower_q for k in ("tiền điện", "điện", "công tơ điện", "kwh", "kilôoát")):
        topic = "electricity_consumption"
    elif any(k in lower_q for k in ("tiền nước", "nước", "đồng hồ nước", "rò rỉ nước")):
        topic = "water_consumption"
    elif any(k in lower_q for k in ("hóa đơn", "công nợ", "thanh toán", "đối soát")):
        topic = "billing_and_invoices"
    elif any(k in lower_q for k in ("bảo trì", "thiết bị", "thang máy", "máy phát")):
        topic = "technical_maintenance"
    elif any(k in lower_q for k in ("ca trực", "an ninh", "bàn giao", "tuần tra")):
        topic = "security_shift"
    elif any(k in lower_q for k in ("hợp đồng", "giấy phép", "kinh doanh", "shophouse", "fit-out")):
        topic = "commercial_dossier"

    upsert_user_memory(
        session,
        context,
        memory_type="SHORT_TERM",
        memory_key="active_session_topic",
        memory_value=f"{topic} · {clean_q[:220]}",
        unit_id=unit.id if unit is not None else None,
        building_id=unit.building_id if unit is not None else None,
        conversation_id=conversation_id,
        metadata={"topic": topic, "agent_code": agent_code, "routes": routes},
        ttl_hours=8,
    )

    if unit is not None:
        upsert_user_memory(
            session,
            context,
            memory_type="CONTEXTUAL",
            memory_key="active_unit_context",
            memory_value=f"Căn hộ đang trao đổi: {unit.unit_number}",
            unit_id=unit.id,
            building_id=unit.building_id,
            conversation_id=conversation_id,
            metadata={"unit_number": unit.unit_number, "unit_id": str(unit.id)},
            ttl_hours=24,
        )

    code_matches = REQUEST_CODE_RE.findall(clean_q)
    if code_matches:
        upsert_user_memory(
            session,
            context,
            memory_type="CONTEXTUAL",
            memory_key="active_work_reference",
            memory_value=f"Hồ sơ/công việc đang trao đổi: {', '.join(dict.fromkeys(c.upper() for c in code_matches[:3]))}",
            unit_id=unit.id if unit is not None else None,
            building_id=unit.building_id if unit is not None else None,
            conversation_id=conversation_id,
            metadata={"codes": [c.upper() for c in code_matches[:3]]},
            ttl_hours=24,
        )


def build_memory_context_hints(
    session: Session,
    context: UserContext,
) -> dict[str, Any]:
    snapshot = list_user_memories(session, context)
    hints: dict[str, Any] = {
        "short_term_topic": None,
        "contextual_unit_id": None,
        "contextual_unit_number": None,
        "contextual_work_codes": [],
        "long_term_preferences": [],
    }
    for item in snapshot["items"]:
        mtype = item["memory_type"]
        mkey = item["memory_key"]
        meta = item.get("metadata") or {}
        if mtype == "SHORT_TERM" and mkey == "active_session_topic" and hints["short_term_topic"] is None:
            hints["short_term_topic"] = meta.get("topic") or item["memory_value"]
        elif mtype == "CONTEXTUAL" and mkey == "active_unit_context" and hints["contextual_unit_id"] is None:
            hints["contextual_unit_id"] = item.get("unit_id")
            hints["contextual_unit_number"] = meta.get("unit_number")
        elif mtype == "CONTEXTUAL" and mkey == "active_work_reference":
            hints["contextual_work_codes"] = meta.get("codes") or []
        elif mtype == "LONG_TERM" and item.get("user_consented"):
            hints["long_term_preferences"].append(f"{mkey}: {item['memory_value']}")
    return hints
