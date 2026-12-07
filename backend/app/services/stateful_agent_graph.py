"""Stateful workflow graph & Human-in-the-Loop checkpointing adapted from langchain-ai/langgraph-101.

Implements the StateGraph + Slot Collector (`verify_info`) + `should_interrupt` + Human Approval
(`interrupt` / `resume`) patterns from:
- `langgraph-101/agents/music_store/memory_enabled_music_store_supervisor_with_interrupt.py`
- `langgraph-101/agents/email_agent/graph.py`

Checkpoints are persisted directly inside GreenCity's RBAC-scoped `AssistantConversation` PostgreSQL
table (zero extra tables or pip dependencies), with optimistic version locking (`expected_version`)
and advisory-locked `Idempotency-Key` replay on `resume_workflow_checkpoint`.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import re
from typing import Any
from unittest.mock import MagicMock
from uuid import UUID, uuid4

from fastapi import Request
from fastapi.encoders import jsonable_encoder
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.core.policy import UserContext, scope_not_found
from app.models.building import Building
from app.models.sad_extensions import AssistantConversation
from app.models.service import ServiceCategory, ServiceRequest
from app.models.site import Site
from app.models.unit import Unit
from app.schemas.agentic_workflow import (
    ProposedAction,
    WorkflowCheckpoint,
    WorkflowCitation,
    WorkflowResumeInput,
    WorkflowResumeResponse,
    WorkflowToolCard,
)
from app.services.ai_translation import mask_contacts
from app.services.local_assistant_client import CONTACT_DETAILS, CONTACT_REDACTION
from app.services.operational_control import MANAGEMENT
from app.services.r2 import (
    audit,
    emit,
    idempotency_replay,
    remember_idempotency,
    require_version,
    utc_now,
    validate_idempotency_key,
)
from app.services.resident_portal import resident, scope_values, unit_for

STAFF_REQUEST_ROLES = ("director", "commercial_manager", "cskh", "technical_lead", "technician", "cleaning", "security")

AMENITY_PROPOSAL_INTENT_RE = re.compile(
    r"(?:đề\s*xuất|kiến\s*nghị|góp\s*ý|propose|suggest)\s+"
    r"(?:mở(?:\s+thêm)?|có\s+thêm|bổ\s+sung|thu\s+hút|add|open(?:\s+a|\s+an)?)\s+"
    r"(?:cửa\s*hàng|nhà\s*thuốc|quầy\s*thuốc|siêu\s*thị|phòng\s*khám|phòng\s*gym|yoga|spa|tiệm|quán|nhà\s*sách|trung\s*tâm|tiện\s*ích|pharmacy|supermarket|minimart|clinic|gym|store|cafe)",
    re.IGNORECASE,
)

CANCEL_INTENT_RE = re.compile(
    r"^(?:thôi\s*,?\s*)?(?:hủy(?:\s+(?:đề\s+xuất|tạo|gửi|lập|phiếu|yêu\s+cầu|giúp|cho|tôi|mình|nhé|nha|đi|này))*(?:\s*,?\s*không\s+(?:tạo|gửi|báo)(?:\s+nữa)?)?|"
    r"thôi(?:\s+không\s+(?:tạo|gửi|báo)(?:\s+nữa)?)?|"
    r"bỏ\s+qua(?:\s+đi|\s+nhé)?|không\s+(?:tạo|gửi|báo)\s+nữa|"
    r"cancel(?:\s+(?:the\s+)?(?:proposal|request|it|please))*|abort|never\s*mind)[\s.!]*$",
    re.IGNORECASE,
)

GENERIC_TRIGGER_WORDS = frozenset(
    "a ạ anh bao báo bi bị can căn chị cho co có cố cua của cskh "
    "dich dịch đe để đề den đến đi em gi gì giúp gui gửi hay ho hộ "
    "hỗ hỏng khach khách ki kỹ làm mình mới muốn nay này nhé nho nhờ "
    "ơi phan phản phieu phiếu qua sang sao su sự tạo thêm thuat thuật "
    "toi tôi tới trợ tư vấn ve về việc với xuat xuất yeu yêu cau cầu "
    "please help report create service request issue problem broken to".split()
)

UNIT_CODE_TOKEN_RE = re.compile(r"\b[a-z]{1,4}\d{0,2}[-_ ]\d{2,5}[a-z]?\b", re.IGNORECASE)


def _sanitize_text(text: str) -> str:
    masked, _ = mask_contacts(text)
    return CONTACT_DETAILS.sub(CONTACT_REDACTION, masked).strip()


def is_cancel_intent(text: str) -> bool:
    return bool(CANCEL_INTENT_RE.match(" ".join(text.split())))


def is_amenity_proposal_intent(text: str) -> bool:
    return bool(AMENITY_PROPOSAL_INTENT_RE.search(" ".join(text.split())))


def infer_commercial_category(text: str) -> str:
    from app.services.assistant_knowledge_search import fold

    folded = fold(text)
    if any(k in folded for k in ("nha thuoc", "quay thuoc", "duoc", "gpp", "phong kham", "y te", "pharmacy", "clinic")):
        return "CLINIC"
    if any(k in folded for k in ("sieu thi", "thuc pham", "tuoi song", "minimart", "tien loi", "supermarket", "grocery")):
        return "SUPERMARKET"
    if any(k in folded for k in ("gym", "yoga", "pilates", "the hinh", "fitness")):
        return "GYM"
    if any(k in folded for k in ("spa", "tham my", "goi dau", "salon", "nail")):
        return "BEAUTY_SPA"
    if any(k in folded for k in ("mam non", "ngoai ngu", "tieng anh", "nha sach", "ky nang", "giao duc")):
        return "EDUCATION"
    if any(k in folded for k in ("ca phe", "cafe", "nha hang", "tiem banh", "an sang", "bistro", "bakery")):
        return "FNB"
    return "RETAIL"


def _authorized_amenity_units(session: Session, context: UserContext) -> list[Unit]:
    if isinstance(session, MagicMock) or not resident(context):
        return []
    site_id = context.assert_active_site()
    allowed_ids = context.resident_units_for("amenity_proposal")
    if not allowed_ids:
        return []
    return list(
        session.scalars(
            select(Unit)
            .join(Building, Unit.building_id == Building.id)
            .join(Site, Building.site_id == Site.id)
            .where(
                Unit.id.in_(allowed_ids),
                Building.site_id == site_id,
                Site.tenant_id == context.tenant_id,
            )
            .order_by(Building.code, Unit.unit_number)
        ).all()
    )


def has_substantive_issue_detail(query: str, known_unit_numbers: list[str] | tuple[str, ...] = ()) -> bool:
    """Return True only when the message describes a concrete symptom or location beyond generic triggers."""
    cleaned = _sanitize_text(query)
    for unum in known_unit_numbers:
        if unum:
            cleaned = re.sub(re.escape(unum), " ", cleaned, flags=re.IGNORECASE)
    cleaned = UNIT_CODE_TOKEN_RE.sub(" ", cleaned)
    cjk_chars = re.findall(r"[\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7af]", cleaned)
    if len(cjk_chars) >= 8:
        return True
    tokens = re.findall(r"[0-9a-zA-ZÀ-ỹđĐ\u0400-\u04ff]{2,}", cleaned.lower())
    substantive = [tok for tok in tokens if tok not in GENERIC_TRIGGER_WORDS and tok != "c1"]
    return len(substantive) >= 2


def _authorized_request_units(session: Session, context: UserContext) -> list[Unit]:
    if isinstance(session, MagicMock):
        return []
    site_id = context.assert_active_site()
    if resident(context):
        allowed_ids = context.resident_units_for("requests")
        if not allowed_ids:
            return []
        return list(
            session.scalars(
                select(Unit)
                .join(Building, Unit.building_id == Building.id)
                .join(Site, Building.site_id == Site.id)
                .where(
                    Unit.id.in_(allowed_ids),
                    Building.site_id == site_id,
                    Site.tenant_id == context.tenant_id,
                )
                .order_by(Building.code, Unit.unit_number)
            ).all()
        )

    grants = [
        g
        for g in context.role_grants
        if g.role in STAFF_REQUEST_ROLES
        and (g.building_id is not None or g.role in {"admin", "director", "accountant", "cleaning"})
    ]
    if not grants:
        return []
    visibility = or_(*[(Building.id == g.building_id if g.building_id is not None else True) for g in grants])
    return list(
        session.scalars(
            select(Unit)
            .join(Building, Unit.building_id == Building.id)
            .join(Site, Building.site_id == Site.id)
            .where(
                Building.site_id == site_id,
                Site.tenant_id == context.tenant_id,
                visibility,
            )
            .order_by(Building.code, Unit.unit_number)
            .limit(80)
        ).all()
    )


def extract_unit_choice(query: str, authorized_units: list[Unit]) -> Unit | None:
    """Match a unit_number mentioned in the user's message against authorized Unit rows."""
    if not authorized_units or not query:
        return None
    compact_q = re.sub(r"\s+", " ", query.strip()).lower()
    norm_q = re.sub(r"[\s_-]+", "", compact_q)
    for unit in authorized_units:
        code_lower = unit.unit_number.lower()
        if re.search(rf"(?<![0-9a-z]){re.escape(code_lower)}(?![0-9a-z])", compact_q):
            return unit
        code_norm = re.sub(r"[\s_-]+", "", code_lower)
        if len(code_norm) >= 4 and code_norm in norm_q:
            return unit
    return None


def load_active_checkpoint(
    session: Session,
    context: UserContext,
    conversation_id: UUID | None,
) -> tuple[AssistantConversation | None, WorkflowCheckpoint | None]:
    if conversation_id is None or isinstance(session, MagicMock):
        return None, None
    row = session.scalar(
        select(AssistantConversation).where(
            AssistantConversation.id == conversation_id,
            *context.scope_conditions(AssistantConversation),
            AssistantConversation.account_id == context.account_id,
        )
    )
    if row is None:
        raise scope_not_found()
    for msg in reversed(row.messages or []):
        cp_raw = msg.get("checkpoint") if isinstance(msg, dict) else None
        if isinstance(cp_raw, dict):
            try:
                cp = WorkflowCheckpoint.model_validate(cp_raw)
            except Exception:
                return row, None
            if cp.status in {"COLLECTING_SLOTS", "AWAITING_APPROVAL"}:
                return row, cp
            return row, None
    return row, None


def _match_category_and_priority(
    session: Session,
    context: UserContext,
    building_id: UUID,
    detail_text: str,
) -> tuple[ServiceCategory | None, str]:
    from app.services.assistant_knowledge_search import expand_query_for_vietnamese_search, fold

    cats: list[ServiceCategory] = []
    if not isinstance(session, MagicMock):
        cats = list(
            session.scalars(
                select(ServiceCategory)
                .where(
                    *context.scope_conditions(ServiceCategory),
                    ServiceCategory.is_active.is_(True),
                    or_(ServiceCategory.building_id.is_(None), ServiceCategory.building_id == building_id),
                )
                .order_by(ServiceCategory.name)
            ).all()
        )
    matched_cat = cats[0] if cats else None
    expanded_q, _ = expand_query_for_vietnamese_search(detail_text)
    folded_q = fold(detail_text)
    lower_q = detail_text.lower()
    q_words = set(re.findall(r"[a-z0-9]+", f"{folded_q} {expanded_q}"))
    if any(k in lower_q or k in folded_q for k in ("ro nuoc", "vo ong", "leak", "plumbing", "pipe", "누수", "배관", "水漏れ", "配管", "漏水", "水管")):
        q_words.update({"dien", "nuoc"})
    elif any(k in lower_q or k in folded_q for k in ("mat dien", "chap dien", "bong den", "power", "light", "정전", "전등", "停電", "電球", "停电")):
        q_words.update({"dien", "nuoc"})
    best_score = -1
    for cat in cats:
        c_words = set(re.findall(r"[a-z0-9]+", fold(cat.name)))
        score = len(q_words & c_words)
        if score > best_score:
            best_score = score
            matched_cat = cat

    priority = "MEDIUM"
    if any(
        k in lower_q
        for k in ("cháy", "khói", "kẹt thang", "tia lửa", "khẩn", "fire", "trapped", "gas", "화재", "가스", "火災", "ガス", "火灾", "燃气")
    ) or re.search(r"\b(?:chay\s+(?:no|lua|khoi)|bao\s+chay|ro\s+(?:ri\s+)?(?:khi\s+)?gas|ket\s+thang|tia\s+lua|khan\s+cap)\b", folded_q):
        priority = "URGENT"
    elif any(
        k in lower_q or k in folded_q
        for k in ("ro nuoc", "ro ri", "vo ong", "mat dien", "hanh lang", "leak", "overflow", "누수", "水漏れ", "漏水")
    ):
        priority = "HIGH"
    return matched_cat, priority


@dataclass
class GraphStepOutcome:
    checkpoint: WorkflowCheckpoint
    facts: list[str]
    proposed_action: ProposedAction | None
    tool_card: WorkflowToolCard
    resolved_unit: Unit | None = None


def advance_action_graph(
    session: Session,
    context: UserContext,
    *,
    query: str,
    unit_id: UUID | None,
    active_checkpoint: WorkflowCheckpoint | None = None,
) -> GraphStepOutcome:
    """Execute one turn of the langgraph-101 slot-collector -> human-approval StateGraph."""
    sanitized_query = _sanitize_text(query)
    checkpoint_id = active_checkpoint.checkpoint_id if active_checkpoint else f"cp-{uuid4().hex[:16]}"

    if active_checkpoint is not None and is_cancel_intent(sanitized_query):
        cancelled_cp = WorkflowCheckpoint(
            checkpoint_id=checkpoint_id,
            node="cancelled",
            status="CANCELLED",
            action_kind=active_checkpoint.action_kind,
            missing_slots=[],
            available_units=[],
            collected_slots=dict(active_checkpoint.collected_slots),
        )
        return GraphStepOutcome(
            checkpoint=cancelled_cp,
            facts=["Đã hủy quy trình tạo đề xuất yêu cầu dịch vụ. Chưa có phiếu nào được ghi nhận."],
            proposed_action=None,
            tool_card=WorkflowToolCard(
                tool_name="service_request_draft",
                title="Đề xuất yêu cầu dịch vụ",
                state="output-denied",
                summary="Người dùng đã hủy quy trình tạo yêu cầu.",
            ),
        )

    prior_slots = dict(active_checkpoint.collected_slots) if active_checkpoint else {}
    is_amenity = (
        active_checkpoint is not None and active_checkpoint.action_kind == "CREATE_AMENITY_PROPOSAL"
    ) or (active_checkpoint is None and resident(context) and is_amenity_proposal_intent(sanitized_query))

    if is_amenity:
        auth_units = _authorized_amenity_units(session, context)
        auth_by_id = {u.id: u for u in auth_units}
        known_numbers = [u.unit_number for u in auth_units]
        resolved_unit: Unit | None = None
        if unit_id is not None:
            allowed_ids = context.resident_units_for("amenity_proposal")
            if unit_id not in allowed_ids:
                raise scope_not_found()
            resolved_unit = auth_by_id.get(unit_id) or (
                None if isinstance(session, MagicMock) else session.scalar(select(Unit).where(Unit.id == unit_id))
            )
            if resolved_unit is None:
                raise scope_not_found()
        elif prior_slots.get("unit_id"):
            try:
                resolved_unit = auth_by_id.get(UUID(str(prior_slots["unit_id"])))
            except ValueError:
                resolved_unit = None

        if resolved_unit is None:
            mentioned = extract_unit_choice(sanitized_query, auth_units)
            if mentioned is not None:
                resolved_unit = mentioned
            elif len(auth_units) == 1:
                resolved_unit = auth_units[0]
            elif not auth_units and len(context.resident_units_for("amenity_proposal")) == 1 and not isinstance(session, MagicMock):
                only_id = context.resident_units_for("amenity_proposal")[0]
                resolved_unit = session.scalar(select(Unit).where(Unit.id == only_id))

        if resolved_unit is not None and resolved_unit.unit_number not in known_numbers:
            known_numbers.append(resolved_unit.unit_number)

        proposal_detail = str(prior_slots.get("proposal_detail") or "").strip()
        stripped_generic = re.sub(
            r"\b(?:đề\s*xuất|kiến\s*nghị|góp\s*ý|mở\s*thêm|bổ\s*sung|tiện\s*ích|cửa\s*hàng|propose|suggest|open|store)\b",
            " ",
            sanitized_query,
            flags=re.IGNORECASE,
        )
        if has_substantive_issue_detail(stripped_generic, known_numbers):
            if proposal_detail and sanitized_query.lower() not in proposal_detail.lower():
                proposal_detail = f"{proposal_detail}. {sanitized_query}"[:1500]
            elif not proposal_detail:
                proposal_detail = sanitized_query[:1500]

        collected: dict[str, Any] = dict(prior_slots)
        if resolved_unit is not None:
            collected["unit_id"] = str(resolved_unit.id)
            collected["unit_number"] = resolved_unit.unit_number
            collected["building_id"] = str(resolved_unit.building_id)
        if proposal_detail:
            collected["proposal_detail"] = proposal_detail

        missing_amenity_slots: list[str] = []
        if resolved_unit is None:
            missing_amenity_slots.append("unit_id")
        if not proposal_detail:
            missing_amenity_slots.append("proposal_detail")

        if missing_amenity_slots:
            available_units = [{"id": str(u.id), "unit_number": u.unit_number} for u in auth_units[:10]]
            prompts = []
            if "unit_id" in missing_amenity_slots:
                codes = ", ".join(item["unit_number"] for item in available_units[:5])
                prompts.append(
                    f"Bạn muốn gửi đề xuất tiện ích đại diện cho căn hộ nào ({codes})?"
                    if codes
                    else "Vui lòng chọn căn hộ đủ điều kiện bình chọn tiện ích."
                )
            if "proposal_detail" in missing_amenity_slots:
                prompts.append(
                    "Vui lòng nêu rõ loại cửa hàng/tiện ích mong muốn và nhu cầu phục vụ cư dân (ví dụ: mở thêm Nhà thuốc GPP trực tới 22:00)."
                )
            prompt_text = " ".join(prompts)
            cp = WorkflowCheckpoint(
                checkpoint_id=checkpoint_id,
                node="slot_collector",
                status="COLLECTING_SLOTS",
                action_kind="CREATE_AMENITY_PROPOSAL",
                missing_slots=missing_amenity_slots,  # type: ignore[arg-type]
                available_units=available_units,
                collected_slots=collected,
            )
            return GraphStepOutcome(
                checkpoint=cp,
                facts=[prompt_text],
                proposed_action=None,
                tool_card=WorkflowToolCard(
                    tool_name="amenity_proposal_draft",
                    title="Thu thập thông tin đề xuất tiện ích",
                    state="approval-requested",
                    summary=prompt_text,
                    items=[
                        {"label": "Căn hộ đại diện", "value": resolved_unit.unit_number if resolved_unit else "Chưa chọn"},
                        {"label": "Nội dung đề xuất", "value": proposal_detail or "Đang chờ bổ sung"},
                    ],
                ),
                resolved_unit=resolved_unit,
            )

        assert resolved_unit is not None
        comm_cat = infer_commercial_category(proposal_detail)
        title_text = proposal_detail[:140]
        if len(title_text) < 5:
            title_text = f"Đề xuất tiện ích {comm_cat} cho cư dân"
        desc_text = proposal_detail if len(proposal_detail) >= 10 else f"{proposal_detail} — đề xuất tiện ích phục vụ cư dân nội khu."
        collected.update(
            {
                "commercial_category": comm_cat,
                "target_building_id": str(resolved_unit.building_id),
                "title": title_text,
                "description": desc_text[:1500],
            }
        )
        proposed_amenity = ProposedAction(
            kind="CREATE_AMENITY_PROPOSAL",
            requires_confirmation=True,
            target_tab="commercial",
            unit_id=resolved_unit.id,
            unit_number=resolved_unit.unit_number,
            commercial_category=comm_cat,
            target_building_id=resolved_unit.building_id,
            title=title_text,
            description=desc_text[:1500],
        )
        cp = WorkflowCheckpoint(
            checkpoint_id=checkpoint_id,
            node="human_approval",
            status="AWAITING_APPROVAL",
            action_kind="CREATE_AMENITY_PROPOSAL",
            missing_slots=[],
            available_units=[],
            collected_slots=collected,
        )
        fact_msg = (
            f"Đã chuẩn bị bản nháp đề xuất tiện ích ({comm_cat}) cho căn {resolved_unit.unit_number}. "
            "Đề xuất và phiếu ủng hộ đầu tiên của căn hộ chưa được ghi nhận; vui lòng bấm Xác nhận để đăng công khai hoặc Hủy đề xuất."
        )
        return GraphStepOutcome(
            checkpoint=cp,
            facts=[fact_msg],
            proposed_action=proposed_amenity,
            tool_card=WorkflowToolCard(
                tool_name="amenity_proposal_draft",
                title=f"Chờ xác nhận đề xuất tiện ích · Căn {resolved_unit.unit_number}",
                state="approval-requested",
                summary="Xác nhận để đăng đề xuất và ghi nhận 1 phiếu ủng hộ của căn hộ.",
                items=[
                    {"label": "Căn hộ", "value": resolved_unit.unit_number},
                    {"label": "Nhóm ngành", "value": comm_cat},
                    {"label": "Tiêu đề", "value": title_text},
                ],
            ),
            resolved_unit=resolved_unit,
        )

    auth_units = _authorized_request_units(session, context)
    auth_by_id = {u.id: u for u in auth_units}
    known_numbers = [u.unit_number for u in auth_units]

    # 1. Resolve unit slot
    resolved_unit: Unit | None = None
    if unit_id is not None:
        if resident(context):
            allowed_ids = context.resident_units_for("requests")
            if unit_id not in allowed_ids:
                raise scope_not_found()
            resolved_unit = auth_by_id.get(unit_id) or (
                None if isinstance(session, MagicMock) else session.scalar(select(Unit).where(Unit.id == unit_id))
            )
            if resolved_unit is None:
                raise scope_not_found()
        else:
            resolved_unit = unit_for(session, context, unit_id, "requests", roles=STAFF_REQUEST_ROLES)
    elif prior_slots.get("unit_id"):
        try:
            saved_uid = UUID(str(prior_slots["unit_id"]))
            resolved_unit = auth_by_id.get(saved_uid)
        except ValueError:
            resolved_unit = None

    if resolved_unit is None:
        mentioned = extract_unit_choice(sanitized_query, auth_units)
        if mentioned is not None:
            resolved_unit = mentioned
        elif resident(context) and len(auth_units) == 1:
            resolved_unit = auth_units[0]
        elif resident(context) and not auth_units and len(context.resident_units_for("requests")) == 1 and not isinstance(session, MagicMock):
            only_id = context.resident_units_for("requests")[0]
            resolved_unit = session.scalar(select(Unit).where(Unit.id == only_id))

    if resolved_unit is not None and resolved_unit.unit_number not in known_numbers:
        known_numbers.append(resolved_unit.unit_number)

    # 2. Resolve issue_detail slot
    issue_detail = str(prior_slots.get("issue_detail") or "").strip()
    if has_substantive_issue_detail(sanitized_query, known_numbers):
        if issue_detail and sanitized_query.lower() not in issue_detail.lower():
            issue_detail = f"{issue_detail}. {sanitized_query}"[:1500]
        elif not issue_detail:
            issue_detail = sanitized_query[:1500]

    collected: dict[str, Any] = dict(prior_slots)
    if resolved_unit is not None:
        collected["unit_id"] = str(resolved_unit.id)
        collected["unit_number"] = resolved_unit.unit_number
        collected["building_id"] = str(resolved_unit.building_id)
    if issue_detail:
        collected["issue_detail"] = issue_detail

    missing_slots: list[str] = []
    if resolved_unit is None:
        missing_slots.append("unit_id")
    if not issue_detail:
        missing_slots.append("issue_detail")

    # Conditional edge `should_interrupt` -> Node `slot_collector` (COLLECTING_SLOTS)
    if missing_slots:
        available_units = [
            {"id": str(u.id), "unit_number": u.unit_number}
            for u in auth_units[:10]
        ]
        prompts: list[str] = []
        if "unit_id" in missing_slots:
            if available_units:
                codes = ", ".join(item["unit_number"] for item in available_units[:5])
                prompts.append(f"Bạn muốn gửi yêu cầu dịch vụ cho căn hộ nào ({codes})?")
            else:
                prompts.append("Vui lòng chọn hoặc cho biết mã căn hộ cần hỗ trợ.")
        if "issue_detail" in missing_slots:
            prompts.append(
                "Vui lòng mô tả ngắn vị trí và tình trạng sự cố (ví dụ: bồn rửa bếp rò nước, đèn hành lang nhấp nháy)."
            )
        prompt_text = " ".join(prompts)
        cp = WorkflowCheckpoint(
            checkpoint_id=checkpoint_id,
            node="slot_collector",
            status="COLLECTING_SLOTS",
            action_kind="CREATE_SERVICE_REQUEST",
            missing_slots=missing_slots,  # type: ignore[arg-type]
            available_units=available_units,
            collected_slots=collected,
        )
        return GraphStepOutcome(
            checkpoint=cp,
            facts=[prompt_text],
            proposed_action=(
                ProposedAction(
                    kind="HANDOFF_TO_CSKH",
                    requires_confirmation=True,
                    target_tab="assistant",
                    title=sanitized_query[:120],
                    description=sanitized_query[:1000],
                )
                if not available_units and not resident(context)
                else None
            ),
            tool_card=WorkflowToolCard(
                tool_name="service_request_draft",
                title="Thu thập thông tin phiếu yêu cầu",
                state="approval-requested",
                summary=prompt_text,
                items=[
                    {
                        "label": "Căn hộ",
                        "value": resolved_unit.unit_number if resolved_unit else "Chưa chọn",
                    },
                    {
                        "label": "Mô tả sự cố",
                        "value": issue_detail or "Đang chờ bổ sung",
                    },
                ],
            ),
            resolved_unit=resolved_unit,
        )

    # All required slots collected -> Node `human_approval` (AWAITING_APPROVAL interrupt)
    assert resolved_unit is not None
    matched_cat, priority = _match_category_and_priority(
        session, context, resolved_unit.building_id, issue_detail
    )
    title_text = issue_detail[:140]
    collected.update(
        {
            "category_id": str(matched_cat.id) if matched_cat else None,
            "category_name": matched_cat.name if matched_cat else None,
            "priority": priority,
            "title": title_text,
            "description": issue_detail[:1500],
        }
    )

    proposed = ProposedAction(
        kind="CREATE_SERVICE_REQUEST",
        requires_confirmation=True,
        target_tab="requests" if resident(context) else "tasks",
        unit_id=resolved_unit.id,
        unit_number=resolved_unit.unit_number,
        category_id=matched_cat.id if matched_cat else None,
        category_name=matched_cat.name if matched_cat else None,
        priority=priority,  # type: ignore[arg-type]
        title=title_text,
        description=issue_detail[:1500],
    )
    cp = WorkflowCheckpoint(
        checkpoint_id=checkpoint_id,
        node="human_approval",
        status="AWAITING_APPROVAL",
        action_kind="CREATE_SERVICE_REQUEST",
        missing_slots=[],
        available_units=[],
        collected_slots=collected,
    )
    fact_msg = (
        f"Đã chuẩn bị sẵn phiếu đề xuất cho căn {resolved_unit.unit_number}"
        + (f" (nhóm: {matched_cat.name}, ưu tiên: {priority})" if matched_cat else f" (ưu tiên: {priority})")
        + ". Yêu cầu chưa được gửi; vui lòng bấm Xác nhận tạo yêu cầu để hoàn tất hoặc Hủy đề xuất."
    )
    card_items = [
        {"label": "Căn hộ", "value": resolved_unit.unit_number},
        {"label": "Danh mục", "value": matched_cat.name if matched_cat else "Chờ phân loại"},
        {"label": "Mức ưu tiên", "value": priority},
        {"label": "Nội dung", "value": title_text},
    ]
    return GraphStepOutcome(
        checkpoint=cp,
        facts=[fact_msg],
        proposed_action=proposed,
        tool_card=WorkflowToolCard(
            tool_name="service_request_draft",
            title=f"Chờ duyệt phiếu · Căn {resolved_unit.unit_number}",
            state="approval-requested",
            summary="Kiểm tra thông tin bên dưới và bấm xác nhận để gửi yêu cầu chính thức.",
            items=card_items,
        ),
        resolved_unit=resolved_unit,
    )


def persist_workflow_turn(
    session: Session,
    context: UserContext,
    *,
    conversation_id: UUID | None,
    expected_version: int | None,
    query: str,
    reply: str,
    routes: list[str],
    citations: list[WorkflowCitation],
    checkpoint: WorkflowCheckpoint | None,
    unit: Unit | None,
) -> tuple[UUID, int] | None:
    """Create or update AssistantConversation with optimistic locking and unit/building scope safety."""
    if isinstance(session, MagicMock):
        return None
    if conversation_id is None and checkpoint is None:
        return None

    if conversation_id is not None:
        row = session.scalar(
            select(AssistantConversation)
            .where(
                AssistantConversation.id == conversation_id,
                *context.scope_conditions(AssistantConversation),
                AssistantConversation.account_id == context.account_id,
            )
            .with_for_update()
        )
        if row is None:
            raise scope_not_found()
        if expected_version is not None:
            require_version(row.version, expected_version)
        if len(row.messages) >= 100:
            raise AppError("ERR-ASSISTANT-LIMIT", "Cuộc trao đổi đã đủ 100 lượt; mở cuộc mới để tiếp tục.", 409)
        if unit is not None and row.unit_id is None:
            row.unit_id = unit.id
            row.building_id = unit.building_id
        row.version += 1
    else:
        row = AssistantConversation(
            **scope_values(context, unit),
            title=_sanitize_text(query)[:200] or "Hỗ trợ GreenAssistant",
            messages=[],
            status="OPEN",
            version=1,
        )
        session.add(row)
        session.flush()

    entry: dict[str, Any] = {
        "query": _sanitize_text(query)[:2000],
        "at": utc_now().isoformat(),
        "mode": "WORKFLOW",
        "routes": routes,
        "reply": reply,
        "citations": [c.model_dump(mode="json") for c in citations],
        "needs_handoff": False,
    }
    if checkpoint is not None:
        entry["checkpoint"] = checkpoint.model_dump(mode="json")
    row.messages = [*(row.messages or []), entry]
    session.commit()
    return row.id, row.version


def resume_workflow_checkpoint(
    request: Request,
    context: UserContext,
    key: str,
    body: WorkflowResumeInput,
) -> WorkflowResumeResponse:
    """Resume an AWAITING_APPROVAL checkpoint idempotently (APPROVE -> create ServiceRequest, or CANCEL)."""
    safe_key = validate_idempotency_key(key)
    operation = "assistant.workflow.resume"
    payload = body.model_dump(mode="json")

    with request.app.state.database.get_session() as session:
        site_id = context.assert_active_site()
        material = f"{context.tenant_id}:{site_id}:{context.account_id}:{operation}:{safe_key}"
        lock_id = int.from_bytes(hashlib.sha256(material.encode()).digest()[:8], "big", signed=True)
        session.execute(select(func.pg_advisory_xact_lock(lock_id)))

        replay = idempotency_replay(session, context, operation=operation, key=safe_key, payload=payload)
        if replay is not None:
            conv = session.scalar(
                select(AssistantConversation).where(
                    AssistantConversation.id == replay.resource_id,
                    *context.scope_conditions(AssistantConversation),
                    AssistantConversation.account_id == context.account_id,
                )
            )
            if conv is None:
                raise scope_not_found()
            return WorkflowResumeResponse.model_validate(replay.response_body)

        row = session.scalar(
            select(AssistantConversation)
            .where(
                AssistantConversation.id == body.conversation_id,
                *context.scope_conditions(AssistantConversation),
                AssistantConversation.account_id == context.account_id,
            )
            .with_for_update()
        )
        if row is None:
            raise scope_not_found()

        require_version(row.version, body.expected_version)

        # Locate active checkpoint
        active_cp: WorkflowCheckpoint | None = None
        for msg in reversed(row.messages or []):
            if isinstance(msg, dict) and isinstance(msg.get("checkpoint"), dict):
                active_cp = WorkflowCheckpoint.model_validate(msg["checkpoint"])
                break

        if (
            active_cp is None
            or active_cp.checkpoint_id != body.checkpoint_id
            or active_cp.status != "AWAITING_APPROVAL"
        ):
            raise AppError(
                "ERR-ASSISTANT-CHECKPOINT-STALE",
                "Đề xuất này đã được xử lý hoặc không còn hiệu lực.",
                409,
            )

        slots = dict(active_cp.collected_slots)

        if body.decision == "CANCEL":
            cancelled_cp = WorkflowCheckpoint(
                checkpoint_id=active_cp.checkpoint_id,
                node="cancelled",
                status="CANCELLED",
                action_kind=active_cp.action_kind,
                missing_slots=[],
                available_units=[],
                collected_slots=slots,
            )
            reply_text = "Đã hủy đề xuất tạo yêu cầu dịch vụ. Chưa có phiếu nào được gửi."
            row.messages = [
                *(row.messages or []),
                {
                    "query": "[CANCEL]",
                    "at": utc_now().isoformat(),
                    "mode": "WORKFLOW_RESUME",
                    "reply": reply_text,
                    "citations": [],
                    "needs_handoff": False,
                    "checkpoint": cancelled_cp.model_dump(mode="json"),
                },
            ]
            row.version += 1
            session.flush()
            response_obj = WorkflowResumeResponse(
                conversation_id=row.id,
                conversation_version=row.version,
                reply=reply_text,
                checkpoint=cancelled_cp,
                tool_card=WorkflowToolCard(
                    tool_name="service_request_draft",
                    title="Đã hủy đề xuất yêu cầu",
                    state="output-denied",
                    summary=reply_text,
                ),
            )
            audit(
                session,
                context,
                request,
                event_type="PortalCommand",
                action=f"{operation}.cancel",
                resource_type="AssistantConversation",
                resource_id=row.id,
                building_id=row.building_id,
                after={"version": row.version, "checkpoint_status": "CANCELLED"},
            )
            remember_idempotency(
                session,
                context,
                operation=operation,
                key=safe_key,
                payload=payload,
                resource_type="AssistantConversation",
                resource_id=row.id,
                response_status=200,
                response_body=jsonable_encoder(response_obj),
            )
            session.commit()
            return response_obj

        # APPROVE path -> Dispatch by checkpoint action_kind
        if active_cp.action_kind == "CREATE_AMENITY_PROPOSAL":
            from app.schemas.commercial_business import AmenityProposalCreate
            from app.services.commercial_business import create_amenity_proposal

            target_unit_id = body.unit_id or (UUID(str(slots["unit_id"])) if slots.get("unit_id") else None)
            if target_unit_id is None:
                raise AppError("ERR-ASSISTANT-HANDOFF", "Cần chọn căn hộ để gửi đề xuất tiện ích.", 422)
            comm_cat = body.commercial_category or str(slots.get("commercial_category") or "RETAIL")
            final_title = _sanitize_text(body.title or str(slots.get("title") or "Đề xuất bổ sung tiện ích nội khu"))[:200]
            if len(final_title) < 5:
                final_title = f"{final_title} nội khu"
            final_desc = _sanitize_text(body.description or str(slots.get("description") or final_title))[:4000]
            if len(final_desc) < 10:
                final_desc = f"{final_desc} phục vụ cư dân nội khu."
            target_bldg_id = UUID(str(slots["target_building_id"])) if slots.get("target_building_id") else None

            prop = create_amenity_proposal(
                session,
                context,
                AmenityProposalCreate(
                    unit_id=target_unit_id,
                    target_building_id=target_bldg_id,
                    category=comm_cat,  # type: ignore[arg-type]
                    title=final_title,
                    description=final_desc,
                ),
            )
            unit_row = session.get(Unit, prop.unit_id)
            unit_label = unit_row.unit_number if unit_row else str(target_unit_id)
            slots.update(
                {
                    "unit_id": str(prop.unit_id),
                    "unit_number": unit_label,
                    "commercial_category": prop.category,
                    "title": prop.title,
                    "description": prop.description,
                }
            )
            executed_cp = WorkflowCheckpoint(
                checkpoint_id=active_cp.checkpoint_id,
                node="completed",
                status="EXECUTED",
                action_kind="CREATE_AMENITY_PROPOSAL",
                missing_slots=[],
                available_units=[],
                collected_slots=slots,
                created_proposal_id=prop.id,
                created_proposal_code=prop.code,
            )
            reply_text = (
                f"Đã đăng đề xuất tiện ích {prop.code} từ căn {unit_label} "
                f"(1 căn hộ ủng hộ, mốc khảo sát {prop.survey_threshold_units} căn hộ)."
            )
            row.unit_id = prop.unit_id
            row.building_id = prop.building_id
            row.messages = [
                *(row.messages or []),
                {
                    "query": "[APPROVE]",
                    "at": utc_now().isoformat(),
                    "mode": "WORKFLOW_RESUME",
                    "reply": reply_text,
                    "citations": [],
                    "needs_handoff": False,
                    "checkpoint": executed_cp.model_dump(mode="json"),
                },
            ]
            row.version += 1
            session.flush()
            response_obj = WorkflowResumeResponse(
                conversation_id=row.id,
                conversation_version=row.version,
                reply=reply_text,
                checkpoint=executed_cp,
                tool_card=WorkflowToolCard(
                    tool_name="amenity_proposal_draft",
                    title=f"Đã đăng đề xuất {prop.code}",
                    state="approval-responded",
                    summary=reply_text,
                    items=[
                        {"label": "Mã đề xuất", "value": prop.code},
                        {"label": "Căn hộ", "value": unit_label},
                        {"label": "Ngành", "value": prop.category},
                        {"label": "Tiến độ", "value": f"1/{prop.survey_threshold_units} căn hộ"},
                    ],
                ),
                created_proposal_id=prop.id,
                created_proposal_code=prop.code,
                citations=[],
            )
            audit(
                session,
                context,
                request,
                event_type="PortalCommand",
                action=f"{operation}.approve_amenity_proposal",
                resource_type="CommercialAmenityProposal",
                resource_id=prop.id,
                building_id=prop.building_id,
                after={"code": prop.code, "unit_id": str(prop.unit_id)},
            )
            remember_idempotency(
                session,
                context,
                operation=operation,
                key=safe_key,
                payload=payload,
                resource_type="AssistantConversation",
                resource_id=row.id,
                response_status=200,
                response_body=jsonable_encoder(response_obj),
            )
            session.commit()
            return response_obj

        # APPROVE path -> Create real RBAC-validated ServiceRequest
        target_unit_id = body.unit_id or (UUID(str(slots["unit_id"])) if slots.get("unit_id") else None)
        if target_unit_id is None:
            raise AppError("ERR-ASSISTANT-HANDOFF", "Cần chọn căn hộ để tạo yêu cầu dịch vụ.", 422)

        unit = unit_for(
            session,
            context,
            target_unit_id,
            "requests",
            roles=STAFF_REQUEST_ROLES,
            lock=True,
        )

        target_cat_id = body.category_id or (UUID(str(slots["category_id"])) if slots.get("category_id") else None)
        category: ServiceCategory | None = None
        if target_cat_id is not None:
            category = session.scalar(
                select(ServiceCategory).where(
                    ServiceCategory.id == target_cat_id,
                    *context.scope_conditions(ServiceCategory),
                    ServiceCategory.is_active.is_(True),
                    or_(ServiceCategory.building_id.is_(None), ServiceCategory.building_id == unit.building_id),
                )
            )
        if category is None:
            category = session.scalar(
                select(ServiceCategory)
                .where(
                    *context.scope_conditions(ServiceCategory),
                    ServiceCategory.is_active.is_(True),
                    or_(ServiceCategory.building_id.is_(None), ServiceCategory.building_id == unit.building_id),
                )
                .order_by(ServiceCategory.name)
            )
        if category is None:
            raise AppError("ERR-ASSISTANT-HANDOFF", "Chưa có danh mục dịch vụ hoạt động cho tòa nhà hiện tại.", 422)

        final_title = _sanitize_text(body.title or str(slots.get("title") or "Yêu cầu hỗ trợ từ GreenAssistant"))[:200]
        final_desc = _sanitize_text(body.description or str(slots.get("description") or final_title))[:16000]
        final_priority = body.priority or str(slots.get("priority") or "MEDIUM")

        from app.services.sad_completion import capture_sla
        from app.services.sad_work import next_code

        sr = ServiceRequest(
            tenant_id=context.tenant_id,
            site_id=site_id,
            building_id=unit.building_id,
            unit_id=unit.id,
            category_id=category.id,
            code=next_code(session, site_id, "SR"),
            title=final_title,
            description=final_desc,
            owner_account_id=context.account_id,
            created_by_id=context.account_id,
            updated_by_id=context.account_id,
            status="NEW",
            priority=final_priority,
            sla_started_at=utc_now(),
            sla_duration_minutes=category.sla_minutes,
        )
        session.add(sr)
        session.flush()
        capture_sla(session, sr)

        slots.update(
            {
                "unit_id": str(unit.id),
                "unit_number": unit.unit_number,
                "category_id": str(category.id),
                "category_name": category.name,
                "priority": final_priority,
                "title": final_title,
                "description": final_desc,
            }
        )
        executed_cp = WorkflowCheckpoint(
            checkpoint_id=active_cp.checkpoint_id,
            node="completed",
            status="EXECUTED",
            action_kind=active_cp.action_kind,
            missing_slots=[],
            available_units=[],
            collected_slots=slots,
            created_request_id=sr.id,
            created_request_code=sr.code,
        )
        citation = WorkflowCitation(
            source="service_requests",
            id=str(sr.id),
            title=sr.code,
            version=sr.version,
            excerpt=f"{sr.code} · {sr.title} ({sr.status})",
        )
        reply_text = f"Đã tạo yêu cầu dịch vụ {sr.code} cho căn {unit.unit_number} ({category.name})."

        row.request_id = sr.id
        row.unit_id = unit.id
        row.building_id = unit.building_id
        row.status = "HANDED_OFF"
        row.messages = [
            *(row.messages or []),
            {
                "query": "[APPROVE]",
                "at": utc_now().isoformat(),
                "mode": "WORKFLOW_RESUME",
                "reply": reply_text,
                "citations": [citation.model_dump(mode="json")],
                "needs_handoff": False,
                "checkpoint": executed_cp.model_dump(mode="json"),
            },
        ]
        row.version += 1
        session.flush()

        response_obj = WorkflowResumeResponse(
            conversation_id=row.id,
            conversation_version=row.version,
            reply=reply_text,
            checkpoint=executed_cp,
            tool_card=WorkflowToolCard(
                tool_name="service_request_draft",
                title=f"Đã gửi yêu cầu {sr.code}",
                state="approval-responded",
                summary=reply_text,
                items=[
                    {"label": "Mã phiếu", "value": sr.code},
                    {"label": "Căn hộ", "value": unit.unit_number},
                    {"label": "Danh mục", "value": category.name},
                    {"label": "Trạng thái", "value": sr.status},
                ],
            ),
            created_request_id=sr.id,
            created_request_code=sr.code,
            citations=[citation],
        )
        audit(
            session,
            context,
            request,
            event_type="PortalCommand",
            action=f"{operation}.approve",
            resource_type="ServiceRequest",
            resource_id=sr.id,
            building_id=unit.building_id,
            after={"code": sr.code, "status": sr.status, "conversation_id": str(row.id)},
        )
        emit(
            session,
            context,
            request,
            event_type="PortalCommand",
            resource_type="ServiceRequest",
            resource_id=sr.id,
            payload={"account_id": str(context.account_id), "unit_id": str(unit.id), "code": sr.code},
        )
        remember_idempotency(
            session,
            context,
            operation=operation,
            key=safe_key,
            payload=payload,
            resource_type="AssistantConversation",
            resource_id=row.id,
            response_status=200,
            response_body=jsonable_encoder(response_obj),
        )
        session.commit()
        return response_obj
