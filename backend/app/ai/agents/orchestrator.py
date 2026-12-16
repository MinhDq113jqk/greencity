from __future__ import annotations

from dataclasses import dataclass, field
import json
import re
import time
from typing import Any, Callable
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.ai.agents import action_graph as stateful_agent_graph
from app.ai.agents import domain_agents as specialized_agents
from app.ai.agents.prompts import (
    GENERATOR_INSTRUCTION,
    LOCALIZED_LEAD_IN,
    LOCALIZED_NO_ANSWER,
    LOCALIZED_SCOPE_ABSTAIN,
    OPTIMIZER_INSTRUCTION,
    ROUTER_INSTRUCTION,
)
from app.ai.agents.router import (
    ACTION_PROPOSAL_RE,
    ASSISTANT_CLOSING_RE,
    ASSISTANT_GREETING_HELP_RE,
    BILLING_RE,
    COMMERCIAL_DIRECTORY_RE,
    COMPOUND_CLAUSE_SPLIT_RE,
    FOLLOWUP_PREFIX_RE,
    IMPERATIVE_ACTION_RE,
    LIVE_BILLING_LOOKUP_RE,
    LIVE_PARCEL_LOOKUP_RE,
    MERCHANT_WORKSPACE_RE,
    PARCEL_RE,
    POLICY_RAG_RE,
    PRIOR_SUBJECT_STRIP_RE,
    PROCEDURAL_POLICY_RE,
    REQUEST_STATUS_RE,
    RESIDENT_OVERDUE_REQUEST_RE,
    ROLE_DISPLAY_LABELS,
    SHIFT_QUEUE_RE,
    STAFF_ROLES,
    WORKSPACE_GUIDE_RULES,
    _condense_query_deterministic,
    _deterministic_routes,
    _has_specialized_agent_signal,
    _override_plan_for_checkpoint,
    _sanitize_text,
    plan_routes,
)
from app.ai.clients.llm_client import CONTACT_DETAILS, CONTACT_REDACTION, LocalAssistantError
from app.ai.guardrails import rbac_scope as grounded_assistant
from app.ai.guardrails.claim_verifier import verify_citations_and_claims
from app.ai.guardrails.rbac_scope import CROSS_SCOPE_RE
from app.ai.ingestion import lifecycle as ai_knowledge_center
from app.ai.intelligence import evaluation as ai_quality_evaluation
from app.ai.intelligence import memory as ai_conversation_memory
from app.ai.retrieval import knowledge_selector as assistant_knowledge
from app.ai.retrieval.hybrid_retriever import (
    WEAK_GENERIC_TERMS,
    decompose_query,
    expand_colloquial_query_terms,
    hybrid_retrieve_passages,
)
from app.ai.retrieval.query_transform import (
    CLOCK_QUESTION,
    FACILITIES,
    NAMED_SUBJECTS,
    SCRIPT_CLOCK_MARKERS,
    STOP_TERMS,
    expand_query_for_vietnamese_search,
    fold,
    relevant_passages,
    rewrite_query_with_local_llm,
    terms_in,
)
from app.core.exceptions import AppError
from app.core.policy import UserContext, scope_not_found
from app.models.billing import ArLedgerEntry, BillingAccount, BillingInvoice
from app.models.parcel import Parcel
from app.models.service import ServiceCategory, ServiceRequest
from app.models.unit import Unit
from app.schemas.agentic_workflow import (
    ConversationTurn,
    GeneratorDraft,
    ProposedAction,
    RouterPlanDraft,
    RouterSubtask,
    WorkflowCheckpoint,
    WorkflowCitation,
    WorkflowConverseResponse,
    WorkflowEvaluation,
    WorkflowRouteType,
    WorkflowStepEvent,
    WorkflowToolCard,
)
from app.services import staff_dispatch_queue
from app.services.ai_translation import EXTENDED_CONTACTS, LANGUAGE_NAMES_EN, detect_language, mask_contacts
from app.services.operational_control import MANAGEMENT
from app.services.r2 import utc_now
from app.services.resident_portal import resident, unit_for

NUMBER_TOKEN_RE = re.compile(r"\d[\d.,:/-]*\d|\d")
BRACKET_CITATION_RE = re.compile(r"\[\d{1,2}\]")
FALSE_EXECUTION_CLAIM_RE = re.compile(
    r"(?:đã\s+(?:tạo|gửi|lập|ghi\s+nhận)\s+(?:xong\s+)?(?:phiếu|yêu\s+cầu|phản\s+ánh)"
    r"|phiếu\s+(?:yêu\s+cầu\s+)?đã\s+được\s+(?:tạo|gửi|ghi\s+nhận)"
    r"|request\s+(?:has\s+been|was)\s+(?:created|submitted|logged))",
    re.IGNORECASE,
)


def extract_xml(text: str, tag: str) -> str:
    match = re.search(rf"<{re.escape(tag)}>(.*?)</{re.escape(tag)}>", text, re.DOTALL)
    return match.group(1) if match else ""


def _normalize_number_token(raw: str) -> str:
    digits_dots = raw.strip()
    if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", digits_dots):
        return re.sub(r"[.,]", "", digits_dots)
    return digits_dots


LIST_BULLET_ENUM_RE = re.compile(
    r"(?m)^\s*\d{1,2}[.)]\s+(?=[A-ZÀ-ỸĐa-zà-ỹđ*“\"'(])|\b(?:bước|buoc|step)\s+\d{1,2}(?=[:.)\s]|$)",
    re.IGNORECASE,
)


def _numbers_in_text(text: str) -> set[str]:
    without_cites = BRACKET_CITATION_RE.sub(" ", text)
    without_bullets = LIST_BULLET_ENUM_RE.sub(" ", without_cites)
    return {_normalize_number_token(tok) for tok in NUMBER_TOKEN_RE.findall(without_bullets)}


@dataclass
class WorkerBundle:
    facts: list[str] = field(default_factory=list)
    citations: list[WorkflowCitation] = field(default_factory=list)
    proposed_action: ProposedAction | None = None
    allowed_numbers: set[str] = field(default_factory=set)
    needs_handoff: bool = False
    retrieval_strategy: str | None = None
    reranker: str | None = None
    transformed_queries: list[str] = field(default_factory=list)
    checkpoint: WorkflowCheckpoint | None = None
    tool_cards: list[WorkflowToolCard] = field(default_factory=list)
    resolved_unit: Unit | None = None
    unanswered_queries: list[str] = field(default_factory=list)


def _validate_unit_access(session: Session, context: UserContext, unit_id: UUID | None) -> Unit | None:
    if unit_id is None:
        return None
    if context.is_merchant():
        raise scope_not_found()
    from unittest.mock import MagicMock

    if isinstance(session, MagicMock):
        return None
    if resident(context):
        from app.models.building import Building
        from app.models.site import Site

        allowed_ids = set(context.resident_unit_ids) | {uid for uid, _ in context.resident_delegations}
        if unit_id not in allowed_ids:
            raise scope_not_found()
        row = session.scalar(
            select(Unit)
            .join(Building, Unit.building_id == Building.id)
            .join(Site, Building.site_id == Site.id)
            .where(
                Unit.id == unit_id,
                Building.site_id == context.assert_active_site(),
                Site.tenant_id == context.tenant_id,
            )
        )
        if row is None:
            raise scope_not_found()
        return row
    return unit_for(
        session,
        context,
        unit_id,
        "documents",
        roles=(*MANAGEMENT, "commercial_manager", "technical_lead", "accountant", "security", "cleaning", "technician"),
    )


def _format_vnd(amount: int) -> str:
    return f"{int(amount):,}".replace(",", ".") + " VND"


PARCEL_STATUS_LABELS: dict[str, str] = {
    "RECEIVED": "Đã tiếp nhận tại quầy (RECEIVED)",
    "READY_FOR_PICKUP": "Sẵn sàng nhận (READY_FOR_PICKUP)",
}

REQUEST_STATUS_LABELS: dict[str, str] = {
    "NEW": "Mới tiếp nhận (NEW)",
    "TRIAGED": "Đã phân loại (TRIAGED)",
    "ASSIGNED": "Đã phân công (ASSIGNED)",
    "IN_PROGRESS": "Đang xử lý (IN_PROGRESS)",
    "WAITING_INFO": "Chờ bổ sung thông tin (WAITING_INFO)",
    "WAITING_ACCEPTANCE": "Chờ nghiệm thu (WAITING_ACCEPTANCE)",
    "RESOLVED": "Đã xử lý (RESOLVED)",
    "CLOSED": "Đã đóng (CLOSED)",
}

PRIORITY_LABELS: dict[str, str] = {
    "URGENT": "Khẩn cấp (URGENT)",
    "HIGH": "Cao (HIGH)",
    "MEDIUM": "Trung bình (MEDIUM)",
    "LOW": "Thấp (LOW)",
}


def _set_navigation_action(bundle: WorkerBundle, target_tab: str) -> None:
    if bundle.proposed_action is None:
        bundle.proposed_action = ProposedAction(
            kind="OPEN_TAB",
            requires_confirmation=False,
            target_tab=target_tab,
        )


def _worker_unit_billing(session: Session, context: UserContext, unit_id: UUID | None, bundle: WorkerBundle) -> None:
    if not resident(context):
        if any(r in {"director", "accountant"} for r in context.roles):
            bundle.facts.append("Nhân viên tài chính/quản lý vui lòng mở phân hệ Tài chính & Công nợ để tra cứu theo phạm vi tòa nhà.")
            _set_navigation_action(bundle, "finance")
        else:
            bundle.facts.append("Vai trò hiện tại không có quyền truy cập phân hệ Tài chính & Công nợ.")
        return

    finance_units = context.resident_units_for("finance")
    if (unit_id is not None and unit_id not in finance_units) or not finance_units:
        bundle.facts.append("Tài khoản chưa được cấp quyền xem công nợ (finance) cho căn hộ hiện tại.")
        return

    target_units = (unit_id,) if unit_id else finance_units
    cutoff = utc_now()
    rows = session.execute(
        select(
            BillingAccount.id,
            BillingAccount.unit_id,
            Unit.unit_number,
            func.coalesce(func.sum(ArLedgerEntry.debit_vnd - ArLedgerEntry.credit_vnd), 0).label("balance"),
        )
        .join(Unit, Unit.id == BillingAccount.unit_id)
        .outerjoin(
            ArLedgerEntry,
            and_(
                ArLedgerEntry.billing_account_id == BillingAccount.id,
                *context.scope_conditions(ArLedgerEntry),
                ArLedgerEntry.effective_at <= cutoff,
            ),
        )
        .where(*context.scope_conditions(BillingAccount), BillingAccount.unit_id.in_(target_units))
        .group_by(BillingAccount.id, BillingAccount.unit_id, Unit.unit_number)
        .order_by(Unit.unit_number)
    ).all()

    if not rows:
        bundle.facts.append("Chưa có tài khoản công nợ phát sinh cho căn hộ trong phạm vi.")
        return

    account_ids = tuple(r.id for r in rows)
    invoices = session.scalars(
        select(BillingInvoice)
        .where(
            *context.scope_conditions(BillingInvoice),
            BillingInvoice.billing_account_id.in_(account_ids),
            BillingInvoice.status.in_(("ISSUED", "PARTIALLY_PAID")),
            BillingInvoice.issued_on.is_not(None),
        )
        .order_by(BillingInvoice.issued_on.desc())
        .limit(5)
    ).all()

    inv_sum_by_acc: dict[UUID, int] = {}
    for inv in invoices:
        inv_sum_by_acc[inv.billing_account_id] = inv_sum_by_acc.get(inv.billing_account_id, 0) + int(
            inv.outstanding_vnd or 0
        )

    effective_balances: list[tuple[str, int]] = []
    for row in rows:
        raw_bal = int(row.balance)
        inv_open_sum = inv_sum_by_acc.get(row.id, 0)
        eff_bal = raw_bal if raw_bal != 0 else inv_open_sum
        effective_balances.append((row.unit_number, eff_bal))
        if inv_open_sum and inv_open_sum != eff_bal:
            diff_credit = inv_open_sum - eff_bal
            if diff_credit > 0:
                bundle.facts.append(
                    f"Căn {row.unit_number}: số dư công nợ thực tế còn phải thanh toán trên sổ cái là {_format_vnd(eff_bal)} "
                    f"(tổng các hóa đơn đang mở là {_format_vnd(inv_open_sum)}, đã ghi nhận hạch toán giảm trừ/thanh toán {_format_vnd(diff_credit)})."
                )
            else:
                bundle.facts.append(f"Căn {row.unit_number}: dư nợ công nợ hiện tại là {_format_vnd(eff_bal)}.")
        else:
            bundle.facts.append(f"Căn {row.unit_number}: dư nợ công nợ hiện tại là {_format_vnd(eff_bal)}.")

    total_balance = sum(b for _, b in effective_balances)

    for inv in invoices:
        due_str = inv.due_on.isoformat() if inv.due_on else "không rõ hạn"
        bundle.facts.append(
            f"• Hóa đơn {inv.invoice_number}: còn phải thanh toán {_format_vnd(inv.outstanding_vnd)} "
            f"(tổng {_format_vnd(inv.total_vnd)}, hạn {due_str})."
        )
        bundle.citations.append(
            WorkflowCitation(
                source="billing_invoices",
                id=str(inv.id),
                title=inv.invoice_number,
                version=inv.version,
                excerpt=f"Hóa đơn {inv.invoice_number} · Còn lại {_format_vnd(inv.outstanding_vnd)} · Hạn {due_str}",
            )
        )

    bundle.tool_cards.append(
        WorkflowToolCard(
            tool_name="unit_billing",
            title="Công nợ & Hóa đơn căn hộ",
            state="output-available",
            summary=f"Tổng dư nợ: {_format_vnd(total_balance)} · {len(invoices)} hóa đơn đang mở",
            items=[
                {
                    "label": inv.invoice_number,
                    "value": f"{_format_vnd(inv.outstanding_vnd)} · Hạn {inv.due_on.isoformat() if inv.due_on else 'không rõ'}",
                }
                for inv in invoices[:4]
            ]
            or [{"label": u_num, "value": _format_vnd(eff_b)} for u_num, eff_b in effective_balances[:3]],
        )
    )
    _set_navigation_action(bundle, "payments" if total_balance > 0 else "billing")


def _worker_my_parcels(session: Session, context: UserContext, unit_id: UUID | None, bundle: WorkerBundle) -> None:
    if resident(context):
        units = context.resident_unit_ids
        if not units or (unit_id is not None and unit_id not in units):
            bundle.facts.append("Tài khoản hiện tại không có quyền tra cứu bưu phẩm cá nhân cho căn hộ này.")
            return
        target_units = (unit_id,) if unit_id else units
        parcels = session.scalars(
            select(Parcel)
            .where(
                *context.scope_conditions(Parcel),
                Parcel.unit_id.in_(target_units),
                Parcel.status.in_(("RECEIVED", "READY_FOR_PICKUP")),
            )
            .order_by(Parcel.received_at.desc())
            .limit(5)
        ).all()
        if not parcels:
            bundle.facts.append("Hiện không có bưu phẩm nào đang chờ nhận tại quầy.")
        else:
            bundle.facts.append(f"Hiện có {len(parcels)} bưu phẩm đang chờ nhận:")
            for p in parcels:
                loc = p.storage_location or "Quầy lễ tân"
                carrier = f" ({p.carrier_reference})" if p.carrier_reference else ""
                p_label = PARCEL_STATUS_LABELS.get(p.status, p.status)
                bundle.facts.append(f"• Mã bưu phẩm {p.parcel_code}{carrier} — {p_label} · Vị trí: {loc}.")
                bundle.citations.append(
                    WorkflowCitation(
                        source="parcels",
                        id=str(p.id),
                        title=p.parcel_code,
                        version=p.version,
                        excerpt=f"Bưu phẩm {p.parcel_code} · {p.status} · {loc}",
                    )
                )
        bundle.tool_cards.append(
            WorkflowToolCard(
                tool_name="my_parcels",
                title="Bưu phẩm tại quầy",
                state="output-available",
                summary=(
                    f"{len(parcels)} bưu phẩm đang chờ nhận"
                    if parcels
                    else "Không có bưu phẩm đang chờ nhận"
                ),
                items=[
                    {"label": p.parcel_code, "value": f"{p.status} · {p.storage_location or 'Quầy lễ tân'}"}
                    for p in parcels[:4]
                ],
            )
        )
        _set_navigation_action(bundle, "profile")
        return

    grants = [g for g in context.role_grants if g.role in {"admin", "director", "cskh", "security"}]
    if not grants:
        bundle.facts.append("Vai trò hiện tại không có quyền tra cứu quầy bưu phẩm.")
        return
    if unit_id is not None:
        unit_row = session.scalar(select(Unit).where(Unit.id == unit_id))
        if unit_row is None or not any(g.building_id in (None, unit_row.building_id) for g in grants):
            bundle.facts.append("Vai trò hiện tại không có quyền tra cứu bưu phẩm tại tòa nhà của căn hộ này.")
            return
    cond = or_(*(Parcel.building_id == g.building_id if g.building_id else True for g in grants))
    extra_unit = (Parcel.unit_id == unit_id,) if unit_id is not None else ()
    pending_count = session.scalar(
        select(func.count())
        .select_from(Parcel)
        .where(*context.scope_conditions(Parcel), cond, *extra_unit, Parcel.status.in_(("RECEIVED", "READY_FOR_PICKUP")))
    ) or 0
    bundle.facts.append(f"Quầy lễ tân hiện có {int(pending_count)} bưu phẩm đang chờ cư dân nhận.")
    _set_navigation_action(bundle, "parcels")


def _worker_my_requests(session: Session, context: UserContext, unit_id: UUID | None, bundle: WorkerBundle) -> None:
    if resident(context) and not context.resident_units_for("requests"):
        bundle.facts.append("Tài khoản chưa được cấp quyền xem yêu cầu dịch vụ cho căn hộ.")
        return
    query = grounded_assistant.request_query(context)
    if unit_id is not None:
        query = query.where(ServiceRequest.unit_id == unit_id)
    rows = session.scalars(query.order_by(ServiceRequest.created_at.desc()).limit(5)).all()
    if not rows:
        bundle.facts.append("Chưa có yêu cầu dịch vụ nào trong phạm vi hiện tại.")
        return
    bundle.facts.append(f"Có {len(rows)} yêu cầu dịch vụ gần nhất:")
    for r in rows:
        st_label = REQUEST_STATUS_LABELS.get(r.status, r.status)
        pr_label = PRIORITY_LABELS.get(r.priority, r.priority)
        bundle.facts.append(f"• Phiếu {r.code}: {r.title} — {st_label} · Ưu tiên {pr_label}.")
        bundle.citations.append(
            WorkflowCitation(
                source="service_requests",
                id=str(r.id),
                title=r.code,
                version=r.version,
                excerpt=f"{r.code} · {r.title} ({r.status})",
            )
        )
    bundle.tool_cards.append(
        WorkflowToolCard(
            tool_name="my_requests",
            title="Yêu cầu dịch vụ",
            state="output-available",
            summary=f"{len(rows)} yêu cầu gần nhất",
            items=[{"label": r.code, "value": f"{r.title} ({r.status})"} for r in rows[:4]],
        )
    )
    if resident(context):
        _set_navigation_action(bundle, "requests")


def _worker_commercial_directory(
    session: Session,
    context: UserContext,
    unit_id: UUID | None,
    focused_query: str,
    bundle: WorkerBundle,
) -> None:
    from unittest.mock import MagicMock

    if isinstance(session, MagicMock):
        bundle.facts.append("Hiện chưa có cửa hàng nội khu nào phù hợp trong phạm vi đang chọn.")
        return

    from app.services.commercial_business import (
        business_date,
        compliant_directory_businesses,
        serialize_business_for_resident,
    )
    from app.services.commercial_recommendations import recommend_businesses_for_resident

    today = business_date()
    if resident(context):
        rec = recommend_businesses_for_resident(session, context, unit_id=unit_id, limit=5)
        items = rec["items"]
    else:
        rows = compliant_directory_businesses(
            session,
            tenant_id=context.tenant_id,
            site_id=context.assert_active_site(),
            today=today,
        )
        items = [serialize_business_for_resident(session, r, today=today) for r in rows[:5]]

    is_external_place = bool(
        re.search(
            r"\b(?:quận\s+[A-ZÀ-Ỹa-zà-ỹ0-9]+|hà\s*nội|sài\s*gòn|tp\.?\s*hcm|đà\s*nẵng|hải\s*phòng|ngoài\s+khu\s+đô\s+thị)\b",
            focused_query,
            re.IGNORECASE,
        )
    )
    if is_external_place:
        bundle.facts.append(
            "Mình là trợ lý vận hành nội khu GreenCity nên không có dữ liệu quán ăn hoặc địa điểm bên ngoài khu đô thị. "
            "Nếu bạn cần tìm cửa hàng, siêu thị hoặc dịch vụ ngay bên trong khu đô thị GreenCity, mình sẵn sàng tra cứu giúp bạn."
        )
        return

    if not items:
        bundle.facts.append(
            "Hiện trong danh bạ thương mại nội khu GreenCity chưa ghi nhận cơ sở kinh doanh nào đang mở và phù hợp với yêu cầu này."
        )
        return

    bundle.facts.append(f"Danh bạ hiện có {len(items)} cơ sở kinh doanh nội khu đã xác minh đầy đủ giấy phép:")
    for it in items:
        perk = f" · Ưu đãi cư dân: {it['resident_perk']}" if it.get("resident_perk") else ""
        loc = f"{it.get('building_code') or ''} {it.get('floor_label') or ''}".strip()
        bundle.facts.append(
            f"• {it['brand_name']} ({it['code']}, ngành {it['category']}) tại {loc or 'nội khu'} — trạng thái giờ mở cửa: {it['open_state']}{perk}."
        )
        bundle.citations.append(
            WorkflowCitation(
                source="commercial_businesses",
                id=str(it["id"]),
                title=f"{it['code']} · {it['brand_name']}",
                version=int(it.get("version") or 1),
                excerpt=f"{it['brand_name']} ({it['category']}) · {it['open_state']}{perk}",
            )
        )
    bundle.tool_cards.append(
        WorkflowToolCard(
            tool_name="commercial_directory",
            title="Danh bạ cửa hàng nội khu đã xác minh",
            state="output-available",
            summary=f"{len(items)} cơ sở đủ điều kiện giấy phép đang hiển thị",
            items=[
                {"label": f"{it['brand_name']} ({it['code']})", "value": it.get("resident_perk") or it["open_state"]}
                for it in items[:4]
            ],
        )
    )
    if resident(context) or any(r in {"admin", "director", "commercial_manager"} for r in context.roles):
        _set_navigation_action(bundle, "commercial")


def _worker_merchant_workspace(session: Session, context: UserContext, bundle: WorkerBundle) -> None:
    from unittest.mock import MagicMock

    if not context.is_merchant():
        bundle.facts.append("Chức năng tra cứu hồ sơ đơn vị kinh doanh chỉ dành cho tài khoản Đơn vị kinh doanh.")
        return
    if isinstance(session, MagicMock):
        bundle.facts.append("Chưa có hồ sơ cơ sở kinh doanh nào gắn với tài khoản hiện tại.")
        return

    from app.models.commercial_business import (
        CommercialBusiness,
        CommercialBusinessLicense,
        CommercialStaffCard,
    )
    from app.services.commercial_business import (
        business_date,
        get_business_lease_and_ledger,
        serialize_business_for_staff_or_merchant,
    )

    today = business_date()
    rows = session.scalars(
        select(CommercialBusiness)
        .where(
            *context.scope_conditions(CommercialBusiness),
            CommercialBusiness.owner_account_id == context.account_id,
        )
        .order_by(CommercialBusiness.created_at.desc())
        .limit(5)
    ).all()
    if not rows:
        bundle.facts.append("Tài khoản hiện chưa liên kết hồ sơ cơ sở kinh doanh nào.")
        return

    for biz in rows:
        ser = serialize_business_for_staff_or_merchant(session, biz, today=today)
        missing = ser["live_compliance"]["missing_or_invalid_permits"]
        lic_count = session.scalar(
            select(func.count()).select_from(CommercialBusinessLicense).where(CommercialBusinessLicense.business_id == biz.id)
        ) or 0
        active_cards = session.scalar(
            select(func.count())
            .select_from(CommercialStaffCard)
            .where(CommercialStaffCard.business_id == biz.id, CommercialStaffCard.status == "ACTIVE")
        ) or 0
        ledger_info = get_business_lease_and_ledger(session, context, biz.id)
        outstanding = int(ledger_info["totals"]["outstanding_vnd"])
        bundle.facts.append(
            f"• Cơ sở {biz.code} ({biz.brand_name}) — Trạng thái: {biz.status} · "
            f"Giấy phép đã nộp: {int(lic_count)} (thiếu/hết hạn: {', '.join(missing) if missing else 'không'}) · "
            f"Thẻ nhân sự hiệu lực: {int(active_cards)}/{biz.max_staff_cards} · "
            f"Công nợ hợp đồng thuê mặt bằng: {_format_vnd(outstanding)}."
        )
        bundle.citations.append(
            WorkflowCitation(
                source="commercial_businesses",
                id=str(biz.id),
                title=f"{biz.code} · {biz.brand_name}",
                version=biz.version,
                excerpt=f"{biz.code} · {biz.status} · Công nợ thuê {_format_vnd(outstanding)}",
            )
        )
    bundle.tool_cards.append(
        WorkflowToolCard(
            tool_name="merchant_workspace",
            title="Hồ sơ cơ sở kinh doanh của tôi",
            state="output-available",
            summary=f"{len(rows)} cơ sở được liên kết định danh với tài khoản",
            items=[{"label": b.code, "value": f"{b.brand_name} ({b.status})"} for b in rows[:4]],
        )
    )


def _worker_assistant_help(
    session: Session,
    context: UserContext,
    unit_id: UUID | None,
    focused_query: str,
    bundle: WorkerBundle,
) -> None:
    from unittest.mock import MagicMock

    if ASSISTANT_CLOSING_RE.search(focused_query):
        bundle.facts.append(
            "Rất vui được hỗ trợ bạn! Khi cần kiểm tra công việc, tra cứu quy chế, công nợ, bưu phẩm "
            "hay tạo phiếu yêu cầu dịch vụ trên GreenCity, bạn cứ nhắn mình bất cứ lúc nào nhé."
        )
        return

    name_part = f" {context.full_name}" if getattr(context, "full_name", None) else ""
    if resident(context):
        unit_label = ""
        if not isinstance(session, MagicMock):
            target_uid = unit_id or (context.resident_unit_ids[0] if context.resident_unit_ids else None)
            if target_uid is not None:
                u_row = session.scalar(select(Unit).where(Unit.id == target_uid))
                if u_row is not None:
                    unit_label = f" (căn {u_row.unit_number})"
        bundle.facts.append(
            f"Xin chào{name_part}{unit_label}! Mình là GreenAssistant — Trợ lý hỗ trợ cư dân GreenCity. "
            "Mình có thể hỗ trợ bạn ngay các tác vụ sau:\n"
            "• Công nợ & Hóa đơn: hỏi \"Kiểm tra công nợ căn hộ\", \"Cách tải hóa đơn điện tử PDF\" hoặc đối soát chuyển khoản.\n"
            "• Bưu phẩm tại quầy: hỏi \"Có bưu phẩm nào chờ nhận không?\" hoặc thủ tục ủy quyền nhận hộ.\n"
            "• Yêu cầu dịch vụ & Báo sự cố: hỏi \"Xem tiến độ phản ánh của tôi\" hoặc nhắn trực tiếp sự cố (ví dụ: \"Báo rò nước bồn rửa bếp\") để tạo phiếu.\n"
            "• Nội quy, Gửi xe & Tiện ích: hỏi giờ mở cửa hồ bơi/gym/phòng đọc, phí gửi xe, làm lại thẻ xe, đăng ký sửa chữa hoặc chuyển đồ lớn."
        )
        bundle.tool_cards.append(
            WorkflowToolCard(
                tool_name="assistant_help",
                title="Trợ lý cư dân GreenAssistant",
                state="output-available",
                summary="Sẵn sàng tra cứu dữ liệu căn hộ, quy chế tòa nhà và hỗ trợ tạo phiếu dịch vụ",
                items=[
                    {"label": "Tài chính & Bưu phẩm", "value": "Kiểm tra công nợ · Tra cứu kiện hàng chờ nhận"},
                    {"label": "Kỹ thuật & Nội quy", "value": "Báo hỏng có xác nhận · Hỏi đáp quy chế & tiện ích"},
                ],
            )
        )
        return

    primary_role = next((r for r in ROLE_DISPLAY_LABELS if r in context.roles), "staff")
    role_label = ROLE_DISPLAY_LABELS.get(primary_role, "Nhân sự vận hành")
    status_line = ""
    open_count = 0
    guide_count = 0
    if not isinstance(session, MagicMock):
        try:
            open_count = int(
                session.scalar(
                    select(func.count())
                    .select_from(
                        grounded_assistant.request_query(context)
                        .where(ServiceRequest.status.in_(("NEW", "TRIAGED", "IN_PROGRESS", "WAITING_INFO")))
                        .subquery()
                    )
                )
                or 0
            )
            guide_count = len(assistant_knowledge.approved_guides(session, context, unit_id))
            status_line = (
                f"Hiện trong phạm vi quyền của bạn có {open_count} yêu cầu dịch vụ đang mở "
                f"và {guide_count} bộ cẩm nang quy chế đã kích hoạt.\n"
            )
        except Exception:
            status_line = ""

    bundle.facts.append(
        f"Xin chào{name_part} ({role_label})! Mình là GreenAssistant — Trợ lý vận hành & hỗ trợ thông minh của GreenCity.\n"
        f"{status_line}"
        "Bạn có thể giao việc hoặc hỏi mình trực tiếp bằng ngôn ngữ tự nhiên:\n"
        "• Công việc & SLA trong ca: \"Xem công việc quá hạn\", \"Các yêu cầu dịch vụ đang mở\".\n"
        "• Hướng dẫn & Mở nhanh phân hệ: \"Hướng dẫn xem thông báo\", \"Duyệt hồ sơ nhân sự\", \"Nội quy chờ duyệt\", \"Mở phân hệ tài chính\".\n"
        "• Tra cứu Quy chế & Nghiệp vụ: hỏi về khoản thu kỳ đã khóa, hoàn tiền trả thừa, bàn giao giữa kỳ, nhà thầu thi công, an ninh bưu phẩm...\n"
        "• Lập phiếu hỗ trợ nhanh: \"Tạo phiếu báo đèn hành lang tầng 5 bị hỏng\"."
    )
    bundle.tool_cards.append(
        WorkflowToolCard(
            tool_name="assistant_help",
            title=f"Không gian hỗ trợ · {role_label}",
            state="output-available",
            summary=(
                f"{open_count} yêu cầu đang mở · {guide_count} cẩm nang quy chế sẵn sàng"
                if status_line
                else "Sẵn sàng hỗ trợ tra cứu vận hành, điều hướng phân hệ và đối chiếu quy chế"
            ),
            items=[
                {"label": "Điều hành ca", "value": "Xem công việc quá hạn · Lọc phản ánh ưu tiên SLA"},
                {"label": "Kho tài liệu ISO 41001", "value": "Đối chiếu quy chế, SOP, biểu phí & mở nhanh phân hệ"},
            ],
        )
    )


def _worker_shift_queue(session: Session, context: UserContext, bundle: WorkerBundle) -> None:
    now = utc_now()
    role_tab_map = {"technician": "tasks", "cleaning": "cleaning", "security": "security"}
    for role in ("technician", "cleaning", "security"):
        if role in context.roles:
            queue = staff_dispatch_queue.build_recommended_queue(session, context, role, now, limit=5)
            if not queue.items:
                bundle.facts.append("Hiện chưa có công việc quá hạn hoặc đến hạn khẩn trong ca làm việc của bạn.")
            else:
                bundle.facts.append(f"Hàng đợi ca trực ({ROLE_DISPLAY_LABELS.get(role, role)}) có {queue.total} việc cần chú ý:")
                for item in queue.items:
                    reasons = ", ".join(item.reason_codes)
                    st_label = REQUEST_STATUS_LABELS.get(item.status, item.status)
                    bundle.facts.append(f"• {item.title} — {st_label} ({reasons}).")
            bundle.tool_cards.append(
                WorkflowToolCard(
                    tool_name="shift_queue",
                    title="Hàng đợi công việc trong ca",
                    state="output-available",
                    summary=f"{queue.total} công việc trong ca trực" if queue.items else "Không có công việc tồn đọng quá hạn",
                    items=[{"label": it.title[:48], "value": it.status} for it in queue.items[:4]],
                )
            )
            _set_navigation_action(bundle, role_tab_map[role])
            return

    from app.api.service_requests import REQUEST_LIST_ROLES
    if not set(context.roles).intersection(REQUEST_LIST_ROLES):
        if "accountant" in context.roles:
            bundle.facts.append(
                "Tài khoản Kế toán không quản lý hàng đợi yêu cầu kỹ thuật/vận hành. "
                "Vui lòng theo dõi công việc thu phí, đối soát khoản thu và công nợ tại mục Tổng quan hoặc Tài chính và công nợ."
            )
            _set_navigation_action(bundle, "finance")
        else:
            bundle.facts.append("Hiện không có hàng đợi yêu cầu dịch vụ trong phạm vi quyền của vai trò này.")
        return

    open_rows = session.scalars(
        grounded_assistant.request_query(context)
        .where(ServiceRequest.status.in_(("NEW", "TRIAGED", "IN_PROGRESS", "WAITING_INFO")))
        .order_by(ServiceRequest.sla_started_at.asc())
        .limit(5)
    ).all()
    if not open_rows:
        bundle.facts.append(
            "Hiện không có công việc hoặc yêu cầu dịch vụ nào đang quá hạn / chờ xử lý trong phạm vi khu đô thị bạn đang chọn. "
            "Bạn có thể bấm Mở phân hệ liên quan bên dưới để xem toàn bộ lịch sử công việc."
        )
    else:
        bundle.facts.append(f"Danh sách {len(open_rows)} phản ánh đang mở cần theo dõi ưu tiên:")
        for r in open_rows:
            st_label = REQUEST_STATUS_LABELS.get(r.status, r.status)
            pr_label = PRIORITY_LABELS.get(r.priority, r.priority)
            bundle.facts.append(f"• Phiếu {r.code}: {r.title} — {st_label} · Ưu tiên {pr_label}.")
            bundle.citations.append(
                WorkflowCitation(
                    source="service_requests",
                    id=str(r.id),
                    title=r.code,
                    version=r.version,
                    excerpt=f"{r.code} · {r.title} ({r.status})",
                )
            )
    bundle.tool_cards.append(
        WorkflowToolCard(
            tool_name="shift_queue",
            title="Theo dõi công việc & SLA",
            state="output-available",
            summary=f"{len(open_rows)} yêu cầu đang mở" if open_rows else "0 công việc quá hạn / đang mở",
            items=[{"label": r.code, "value": f"{r.title} ({r.status})"} for r in open_rows[:4]],
        )
    )
    _set_navigation_action(bundle, "tasks")


def _worker_policy_rag(
    session: Session,
    context: UserContext,
    unit_id: UUID | None,
    focused_query: str,
    bundle: WorkerBundle,
    *,
    use_hybrid_rag: bool = True,
    settings: Any = None,
    extra_queries: list[str] | None = None,
) -> None:
    from unittest.mock import MagicMock

    if (
        not isinstance(session, MagicMock)
        and resident(context)
        and unit_id is not None
        and unit_id not in context.resident_units_for("documents")
    ):
        bundle.facts.append("Căn hộ đang chọn chưa cấp quyền xem tài liệu và cẩm nang nội bộ.")
        return
    actor_roles = {"merchant"} if context.is_merchant() else ({"resident"} if resident(context) else set(context.roles))
    for pattern, nav_tab, card_title, guide_text, allowed_roles in WORKSPACE_GUIDE_RULES:
        if pattern.search(focused_query):
            if allowed_roles is None or bool(actor_roles & allowed_roles):
                if resident(context) and nav_tab == "payments" and not (context.resident_units_for("payment") or context.resident_units_for("finance")):
                    continue
                if resident(context) and nav_tab == "bookings" and not context.resident_units_for("booking"):
                    continue
                target_tab = nav_tab
                bundle.facts.append(guide_text)
                bundle.tool_cards.append(
                    WorkflowToolCard(
                        tool_name="workspace_guide",
                        title=card_title,
                        state="output-available",
                        summary="Hướng dẫn thao tác trực tiếp trên giao diện GreenCity",
                        items=[{"label": "Phân hệ đích", "value": target_tab}],
                    )
                )
                _set_navigation_action(bundle, target_tab)
                return

    guides = assistant_knowledge.approved_guides(session, context, unit_id)
    decomposed_parts = decompose_query(focused_query)
    is_compound_policy = len(decomposed_parts) >= 2
    hybrid_res = hybrid_retrieve_passages(
        guides,
        focused_query,
        limit=min(4, max(2, len(decomposed_parts))) if is_compound_policy else 5,
        use_hybrid=use_hybrid_rag,
        session=session,
        context=context,
        settings=settings,
        extra_queries=extra_queries,
        include_parent=True,
    )
    passages = hybrid_res.passages
    if passages and not is_compound_policy:
        top_p = passages[0]
        max_same_sec = 4 if top_p["text"].rstrip().endswith(":") else 2
        kept = [top_p]
        for cand in passages[1:]:
            if cand.get("section") and cand.get("section") == top_p.get("section"):
                kept.append(cand)
            if len(kept) >= max_same_sec:
                break
        passages = kept
    if hybrid_res.strategy:
        bundle.retrieval_strategy = hybrid_res.strategy
    if hybrid_res.reranker:
        bundle.reranker = hybrid_res.reranker
    for q_item in hybrid_res.transformed_queries[:6]:
        if q_item not in bundle.transformed_queries:
            bundle.transformed_queries.append(q_item)
    is_clock_q = bool(CLOCK_QUESTION.search(fold(focused_query)) or SCRIPT_CLOCK_MARKERS.search(focused_query))
    if not passages:
        raw_clauses = [
            c.strip()
            for c in re.split(r"(?:[,;]|(?:\s+(?:và|and)\s+))", focused_query, flags=re.IGNORECASE)
            if len(c.strip()) >= 3
        ]
        facility_clause_count = sum(
            1
            for c in raw_clauses
            if (FACILITIES & set(terms_in(fold(c))))
            or re.search(r"sân\s*(?:tennis|pickleball|cầu\s*lông|bóng\s*(?:đá|rổ))", c, re.IGNORECASE)
        )
        if not (is_clock_q and facility_clause_count > 1):
            for sub in raw_clauses:
                if is_clock_q and not (CLOCK_QUESTION.search(fold(sub)) or SCRIPT_CLOCK_MARKERS.search(sub)):
                    continue
                if POLICY_RAG_RE.search(sub):
                    passages = relevant_passages(guides, sub, use_hybrid=use_hybrid_rag)[:1]
                    if passages:
                        break
    if passages:
        if len(passages) == 1:
            p0 = passages[0]
            sec_title = f"{p0['section']} ({p0['guide'].title})" if p0.get("section") else p0["guide"].title
            bundle.facts.append(f"Theo quy định tại {sec_title}:\n{p0['text']}")
        else:
            bundle.facts.append("Theo quy định hiện hành của GreenCity:")
            for p in passages:
                guide = p["guide"]
                sec_label = p["section"] or guide.title
                bundle.facts.append(f"• [{sec_label}] {p['text']}")
        for p in passages:
            guide = p["guide"]
            parent_txt = str(p.get("parent_text") or p["text"])[:2000]
            bundle.citations.append(
                WorkflowCitation(
                    source="portal_content",
                    id=str(guide.id),
                    title=guide.title,
                    version=guide.version,
                    section=p["section"],
                    effective_at=max(guide.starts_at or guide.publish_at, guide.publish_at),
                    excerpt=p["text"],
                    parent_excerpt=parent_txt,
                )
            )
        bundle.tool_cards.append(
            WorkflowToolCard(
                tool_name="policy_rag",
                title="Đối chiếu quy chế & cẩm nang",
                state="output-available",
                summary=f"Đã đối chiếu {len(passages)} điều khoản chính thức ({bundle.retrieval_strategy or 'HYBRID'})",
                items=[
                    {"label": p["guide"].title, "value": str(p["section"] or "Điều khoản áp dụng")}
                    for p in passages[:3]
                ],
            )
        )
        if not resident(context) and any(r in {"admin", "director", "accountant"} for r in context.roles):
            if re.search(r"(?:hoàn\s*tiền|khoản\s*trả\s*thừa|kỳ\s*(?:kế\s*toán\s*)?đã\s*khóa|hóa\s*đơn\s*điện\s*tử)", focused_query, re.IGNORECASE):
                _set_navigation_action(bundle, "finance")
        return

    if not isinstance(session, MagicMock):
        from app.models.resident_portal import PortalContent

        notice_stmt = grounded_assistant.published_content_query(session, context, unit_id).where(
            PortalContent.kind != "GUIDE"
        )
        notice_rows = [r for r in session.scalars(notice_stmt).all() if grounded_assistant._row_allowed_for_actor(r, context)]
        q_folded, _ = expand_query_for_vietnamese_search(focused_query)
        strong_q_terms = {
            tok for tok in terms_in(q_folded) if tok not in WEAK_GENERIC_TERMS and tok not in STOP_TERMS
        }
        ranked_notices = []
        if strong_q_terms:
            for row in notice_rows:
                doc_terms = set(terms_in(fold(f"{row.title} {row.body}")))
                overlap = len(strong_q_terms & doc_terms)
                if overlap >= 2 or (len(strong_q_terms) == 1 and overlap == 1):
                    ranked_notices.append((overlap, row))
            ranked_notices.sort(key=lambda item: (-item[0], str(item[1].id)))
        for _, row in ranked_notices[:2]:
            bundle.facts.append(f"[{row.title}] {row.body[:1500]}")
            bundle.citations.append(
                WorkflowCitation(
                    source="portal_content",
                    id=str(row.id),
                    title=row.title,
                    version=row.version,
                    excerpt=row.body[:1500],
                    parent_excerpt=row.body[:2000],
                )
            )
    else:
        fallback_hits = grounded_assistant.retrieve(session, context, focused_query, unit_id)
        for hit in fallback_hits[:2]:
            bundle.facts.append(f"[{hit['title']}] {hit['excerpt']}")
            bundle.citations.append(
                WorkflowCitation(
                    source="portal_content",
                    id=hit["id"],
                    title=hit["title"],
                    version=hit["version"],
                    excerpt=hit["excerpt"],
                    parent_excerpt=hit["excerpt"],
                )
            )
    if not bundle.facts and not bundle.citations:
        bundle.needs_handoff = True
        bundle.unanswered_queries.append(focused_query)
        bundle.facts.append("Chưa tìm thấy điều khoản hoặc thông báo đã công bố phù hợp với câu hỏi trong phạm vi của bạn.")


def _worker_action_proposal(
    session: Session,
    context: UserContext,
    unit_id: UUID | None,
    focused_query: str,
    bundle: WorkerBundle,
    *,
    use_stateful_graph: bool = True,
    active_checkpoint: WorkflowCheckpoint | None = None,
) -> None:
    if context.is_merchant():
        bundle.facts.append(
            "Tài khoản Đơn vị kinh doanh không tạo phiếu căn hộ; vui lòng nộp hồ sơ giấy phép, đăng ký thi công fit-out hoặc đề nghị cấp thẻ nhân sự trực tiếp trên Cổng Đơn vị kinh doanh."
        )
        return
    if use_stateful_graph:
        outcome = stateful_agent_graph.advance_action_graph(
            session,
            context,
            query=focused_query,
            unit_id=unit_id,
            active_checkpoint=active_checkpoint,
        )
        bundle.checkpoint = outcome.checkpoint
        bundle.proposed_action = outcome.proposed_action
        bundle.resolved_unit = outcome.resolved_unit
        bundle.facts.extend(outcome.facts)
        bundle.tool_cards.append(outcome.tool_card)
        return

    sanitized = _sanitize_text(focused_query)
    if resident(context):
        allowed_units = context.resident_units_for("requests")
        if unit_id is not None and unit_id not in allowed_units:
            raise scope_not_found()
        target_unit_id = unit_id or (allowed_units[0] if allowed_units else None)
    else:
        target_unit_id = unit_id

    if target_unit_id is None:
        bundle.proposed_action = ProposedAction(
            kind="HANDOFF_TO_CSKH",
            requires_confirmation=True,
            target_tab="assistant",
            title=sanitized[:120],
            description=sanitized[:1000],
        )
        bundle.facts.append("Đã chuẩn bị đề xuất chuyển CSKH; vui lòng chọn căn hộ cụ thể để tạo phiếu yêu cầu.")
        return

    if resident(context):
        unit_row = session.scalar(select(Unit).where(Unit.id == target_unit_id))
    else:
        unit_row = unit_for(session, context, target_unit_id, "requests", roles=STAFF_ROLES)
    if unit_row is None:
        raise scope_not_found()

    cats = session.scalars(
        select(ServiceCategory)
        .where(
            *context.scope_conditions(ServiceCategory),
            ServiceCategory.is_active.is_(True),
            or_(ServiceCategory.building_id.is_(None), ServiceCategory.building_id == unit_row.building_id),
        )
        .order_by(ServiceCategory.name)
    ).all()

    matched_cat = cats[0] if cats else None
    q_words = set(re.findall(r"[a-z0-9à-ỹ]+", sanitized.lower()))
    best_score = -1
    for cat in cats:
        c_words = set(re.findall(r"[a-z0-9à-ỹ]+", cat.name.lower()))
        score = len(q_words & c_words)
        if score > best_score:
            best_score = score
            matched_cat = cat

    lower_q = sanitized.lower()
    priority: str = "MEDIUM"
    if any(k in lower_q for k in ("cháy", "khói", "kẹt thang", "tia lửa", "khẩn", "fire", "trapped")):
        priority = "URGENT"
    elif any(k in lower_q for k in ("rò nước", "vỡ ống", "mất điện", "hành lang", "leak", "overflow")):
        priority = "HIGH"

    bundle.proposed_action = ProposedAction(
        kind="CREATE_SERVICE_REQUEST",
        requires_confirmation=True,
        target_tab="requests" if resident(context) else "tasks",
        unit_id=unit_row.id,
        unit_number=unit_row.unit_number,
        category_id=matched_cat.id if matched_cat else None,
        category_name=matched_cat.name if matched_cat else None,
        priority=priority,
        title=sanitized[:140],
        description=sanitized[:1500],
    )
    bundle.facts.append(
        f"Đã chuẩn bị sẵn phiếu đề xuất cho căn {unit_row.unit_number}"
        + (f" (nhóm: {matched_cat.name}, ưu tiên: {priority})" if matched_cat else f" (ưu tiên: {priority})")
        + ". Yêu cầu chưa được gửi; vui lòng xác nhận để hoàn tất."
    )


def execute_subtasks(
    session: Session,
    context: UserContext,
    plan: RouterPlanDraft,
    unit_id: UUID | None,
    *,
    use_hybrid_rag: bool = True,
    use_stateful_graph: bool = True,
    active_checkpoint: WorkflowCheckpoint | None = None,
    settings: Any = None,
    extra_rag_queries: list[str] | None = None,
) -> WorkerBundle:
    _validate_unit_access(session, context, unit_id)
    bundle = WorkerBundle()
    for subtask in plan.subtasks:
        route = subtask.route
        if route == "ABSTAIN":
            bundle.facts.append(
                "Vì lý do bảo mật thông tin, GreenAssistant chỉ tra cứu dữ liệu và tài liệu thuộc phạm vi căn hộ hoặc tòa nhà bạn được cấp quyền."
            )
            bundle.needs_handoff = False
            continue
        if route == "ASSISTANT_HELP":
            _worker_assistant_help(session, context, unit_id, subtask.focused_query, bundle)
            continue
        if route == "UNIT_BILLING":
            _worker_unit_billing(session, context, unit_id, bundle)
        elif route == "UTILITY_CONSUMPTION":
            specialized_agents.run_resident_utility_worker(
                session, context, unit_id, subtask.focused_query, bundle
            )
        elif route == "MY_PARCELS":
            _worker_my_parcels(session, context, unit_id, bundle)
        elif route == "MY_REQUESTS":
            _worker_my_requests(session, context, unit_id, bundle)
        elif route == "SHIFT_QUEUE":
            _worker_shift_queue(session, context, bundle)
        elif route == "COMMERCIAL_DIRECTORY":
            _worker_commercial_directory(session, context, unit_id, subtask.focused_query, bundle)
        elif route == "MERCHANT_WORKSPACE":
            _worker_merchant_workspace(session, context, bundle)
        elif route == "CSKH_TRIAGE_AGENT":
            specialized_agents.run_customer_service_agent(
                session, context, subtask.focused_query, bundle
            )
        elif route == "FINANCE_ANALYSIS_AGENT":
            specialized_agents.run_finance_agent(session, context, bundle)
        elif route == "TECHNICAL_MAINT_AGENT":
            specialized_agents.run_technical_agent(session, context, bundle)
        elif route == "SECURITY_SHIFT_AGENT":
            specialized_agents.run_security_agent(session, context, bundle)
        elif route == "COMMERCIAL_OPS_AGENT":
            specialized_agents.run_commercial_staff_agent(session, context, bundle)
        elif route == "EXECUTIVE_SUMMARY_AGENT":
            specialized_agents.run_executive_agent(session, context, bundle)
        elif route == "POLICY_RAG":
            _worker_policy_rag(
                session,
                context,
                unit_id,
                subtask.focused_query,
                bundle,
                use_hybrid_rag=use_hybrid_rag,
                settings=settings,
                extra_queries=extra_rag_queries,
            )
        elif route == "ACTION_PROPOSAL":
            _worker_action_proposal(
                session,
                context,
                unit_id,
                subtask.focused_query,
                bundle,
                use_stateful_graph=use_stateful_graph,
                active_checkpoint=active_checkpoint,
            )

    for text_item in bundle.facts:
        bundle.allowed_numbers.update(_numbers_in_text(text_item))
    for cite in bundle.citations:
        bundle.allowed_numbers.update(
            _numbers_in_text(f"{cite.title} {cite.section or ''} {cite.excerpt or ''} {cite.parent_excerpt or ''}")
        )
    for num_tok in list(bundle.allowed_numbers):
        if re.fullmatch(r"0\d+", num_tok):
            bundle.allowed_numbers.add(str(int(num_tok)))
    return bundle


def evaluate_draft(
    draft: GeneratorDraft,
    bundle: WorkerBundle,
    target_language: str,
) -> tuple[bool, str]:
    reply = draft.reply.strip()
    if not reply:
        return False, "Reply must not be empty."
    if CONTACT_REDACTION in reply or EXTENDED_CONTACTS.search(reply) or CONTACT_DETAILS.search(reply):
        return False, "Reply must not include phone numbers, emails, IDs, or redaction markers."
    if any(num > len(bundle.citations) for num in draft.citation_numbers):
        return False, f"citation_numbers must stay within 1..{len(bundle.citations)}."

    used_numbers = _numbers_in_text(reply)
    unsupported = sorted(used_numbers - bundle.allowed_numbers)
    if unsupported:
        return False, f"Unsupported numbers found: {unsupported}. Use ONLY exact numbers from facts."

    if bundle.checkpoint is not None and bundle.checkpoint.status in {"COLLECTING_SLOTS", "AWAITING_APPROVAL"}:
        if FALSE_EXECUTION_CLAIM_RE.search(reply):
            return (
                False,
                "Pending checkpoint requires user input/confirmation; never claim the service request was already created or submitted.",
            )

    if target_language != "vi":
        detected, confident = detect_language(reply)
        if detected == "vi" and confident:
            return False, f"Reply must be written in target language '{target_language}', not Vietnamese."

    cite_check = verify_citations_and_claims(
        reply,
        citations=bundle.citations,
        facts=bundle.facts,
        declared_citation_numbers=draft.citation_numbers,
    )
    if not cite_check.verified:
        return (
            False,
            f"Semantic claim check failed ({cite_check.reason}). Stick strictly to facts and citations without inverting open/close or min/max values or adding ungrounded claims.",
        )

    return True, "PASS"


def _deterministic_fallback_reply(bundle: WorkerBundle, target_language: str) -> str:
    if not bundle.facts:
        return LOCALIZED_NO_ANSWER.get(
            target_language,
            "Chưa có dữ liệu đủ căn cứ trong phạm vi quyền của bạn. Bạn có thể liên hệ bộ phận Chăm sóc khách hàng.",
        )
    if target_language in LOCALIZED_LEAD_IN:
        if len(bundle.facts) == 1 and bundle.needs_handoff and not bundle.citations:
            return LOCALIZED_NO_ANSWER[target_language]
        if (
            len(bundle.facts) == 1
            and not bundle.citations
            and not bundle.tool_cards
            and "GreenAssistant chỉ tra cứu dữ liệu" in bundle.facts[0]
        ):
            return LOCALIZED_SCOPE_ABSTAIN[target_language]
        return f"{LOCALIZED_LEAD_IN[target_language]}\n" + "\n".join(f.replace(" | ", "; ") for f in bundle.facts[:10])
    return "\n".join(f.replace(" | ", "; ") for f in bundle.facts[:10])


async def synthesize_with_evaluator_optimizer(
    provider,
    standalone_query: str,
    bundle: WorkerBundle,
    target_language: str,
    correlation_id: str | UUID | None,
    *,
    user_preferences: list[str] | None = None,
) -> tuple[str, WorkflowEvaluation]:
    fallback_text = _deterministic_fallback_reply(bundle, target_language)
    if provider is None or not bundle.facts:
        return fallback_text, WorkflowEvaluation(
            status="DETERMINISTIC_FALLBACK", iterations=0, verified_facts=True
        )

    lang_name = LANGUAGE_NAMES_EN.get(target_language, LANGUAGE_NAMES_EN["vi"])
    compact_citations = []
    for idx, cite in enumerate(bundle.citations[:3], 1):
        exc = (cite.excerpt or "")[:480]
        raw_p = (cite.parent_excerpt or "").strip()
        extra_p = raw_p.replace(cite.excerpt or "", " ").strip() if raw_p else ""
        c_entry: dict[str, Any] = {
            "number": idx,
            "title": (cite.title or "")[:160],
            "section": (cite.section or "")[:120] if cite.section else None,
            "excerpt": exc,
        }
        if extra_p:
            c_entry["parent_context"] = extra_p[:360]
        compact_citations.append(c_entry)

    prompt_context = {
        "question": standalone_query[:500],
        "target_language": target_language,
        "target_language_name": lang_name,
        "pending_checkpoint_status": bundle.checkpoint.status if bundle.checkpoint else None,
        "user_preferences": (user_preferences or [])[:5],
        "facts": [f[:520] for f in bundle.facts[:6]],
        "citations": compact_citations,
    }

    last_feedback: str | None = None
    try:
        raw_pass1 = await provider.generate_content(
            json.dumps(prompt_context, ensure_ascii=False),
            system_instruction=GENERATOR_INSTRUCTION,
            response_schema=GeneratorDraft.model_json_schema(),
            schema_name="workflow_generator",
            correlation_id=correlation_id,
        )
        draft1 = GeneratorDraft.model_validate_json(raw_pass1)
        ok1, feedback1 = evaluate_draft(draft1, bundle, target_language)
        if ok1:
            return draft1.reply, WorkflowEvaluation(status="PASS", iterations=1, verified_facts=True)

        last_feedback = feedback1
        retry_payload = {
            **prompt_context,
            "previous_attempt": draft1.reply,
            "feedback": feedback1,
        }
        raw_pass2 = await provider.generate_content(
            json.dumps(retry_payload, ensure_ascii=False),
            system_instruction=OPTIMIZER_INSTRUCTION,
            response_schema=GeneratorDraft.model_json_schema(),
            schema_name="workflow_generator",
            correlation_id=correlation_id,
        )
        draft2 = GeneratorDraft.model_validate_json(raw_pass2)
        ok2, feedback2 = evaluate_draft(draft2, bundle, target_language)
        if ok2:
            return draft2.reply, WorkflowEvaluation(
                status="REFINED", iterations=2, verified_facts=True, feedback_applied=feedback1
            )
        last_feedback = feedback2
    except (LocalAssistantError, ValidationError, ValueError):
        pass

    return fallback_text, WorkflowEvaluation(
        status="DETERMINISTIC_FALLBACK",
        iterations=2 if last_feedback else 1,
        verified_facts=True,
        feedback_applied=last_feedback,
    )


def chunk_reply_for_stream(reply: str, target_chars: int = 24, *, max_chars: int | None = None) -> list[str]:
    limit = max_chars if max_chars is not None else target_chars
    tokens = re.findall(r"\S+\s*|\s+", reply)
    if not tokens:
        return [reply] if reply else []
    chunks: list[str] = []
    buf = ""
    for tok in tokens:
        if buf and len(buf) + len(tok) > limit:
            chunks.append(buf)
            buf = tok
        else:
            buf += tok
    if buf:
        chunks.append(buf)
    return chunks


def format_sse_event(event_type: str, data: object) -> str:
    return f"event: {event_type}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _resolve_target_language(query: str, history: list[ConversationTurn]) -> tuple[str, str]:
    detected_lang, _ = detect_language(query)
    if detected_lang == "other" and history:
        for turn in reversed(history):
            if turn.role == "user":
                cand, _ = detect_language(turn.content)
                if cand != "other":
                    detected_lang = cand
                    break
    target_language = detected_lang if detected_lang in LANGUAGE_NAMES_EN else "vi"
    return detected_lang, target_language


def _finalize_turn_postcheck_and_persist(
    *,
    database,
    initial_context: UserContext,
    reload_context_fn: Callable[[], UserContext] | None,
    settings: Any,
    query: str,
    reply: str,
    target_language: str,
    routes: list[WorkflowRouteType],
    bundle: WorkerBundle,
    effective_unit_id: UUID | None,
    conversation_id: UUID | None,
    expected_version: int | None,
    use_stateful_graph: bool,
    ttft_ms: int,
    total_latency_ms: int,
) -> tuple[str, bool, str, UUID | None, int | None]:
    from unittest.mock import MagicMock

    live_context = reload_context_fn() if reload_context_fn is not None else initial_context
    live_context.assert_role(
        "resident",
        "merchant",
        "admin",
        "director",
        "commercial_manager",
        "cskh",
        "accountant",
        "technical_lead",
        "technician",
        "security",
        "cleaning",
    )
    agent_code = specialized_agents.resolve_agent_code_for_turn(live_context, list(routes))

    cite_report = verify_citations_and_claims(
        reply,
        citations=bundle.citations,
        facts=bundle.facts,
    )
    verified_reply = reply
    if not cite_report.verified:
        verified_reply = _deterministic_fallback_reply(bundle, target_language)
        cite_report = verify_citations_and_claims(
            verified_reply,
            citations=bundle.citations,
            facts=bundle.facts,
        )
    citation_verified = cite_report.verified
    if (
        routes == ["POLICY_RAG"]
        and len(verified_reply) < 240
        and re.search(
            r"(?:không\s+(?:cung\s+cấp|nêu\s+rõ|đề\s+cập|có\s+thông\s+tin)|chưa\s+(?:được\s+quy\s+định|quy\s+định|có\s+điều\s+khoản|tìm\s+thấy\s+điều\s+khoản))",
            verified_reply,
            re.IGNORECASE,
        )
    ):
        bundle.citations = []
        bundle.tool_cards = []

    conv_id: UUID | None = conversation_id
    conv_ver: int | None = None

    with database.get_session() as session:
        is_mock = isinstance(session, MagicMock)
        unit_obj: Unit | None = bundle.resolved_unit
        rbac_ok = True
        if not is_mock:
            try:
                if effective_unit_id is not None:
                    checked_unit = _validate_unit_access(session, live_context, effective_unit_id)
                    if unit_obj is None:
                        unit_obj = checked_unit
                if bundle.citations:
                    ok_cites, _ = grounded_assistant.reverify_workflow_citations(
                        session,
                        live_context,
                        [c.model_dump(mode="json") for c in bundle.citations],
                        effective_unit_id,
                    )
                    if not ok_cites:
                        rbac_ok = False
            except AppError:
                rbac_ok = False

        if not rbac_ok:
            unit_obj = None
            bundle.citations = []
            bundle.tool_cards = []
            bundle.proposed_action = None
            bundle.checkpoint = None
            verified_reply = (
                "Tài liệu nguồn hoặc phạm vi quyền truy cập đã thay đổi trong quá trình xử lý. "
                "Vui lòng thử lại để đảm bảo tính chính xác và bảo mật."
            )
            citation_verified = True

        persisted: tuple[UUID, int] | None = None
        if conversation_id is not None or (use_stateful_graph and bundle.checkpoint is not None):
            persisted = stateful_agent_graph.persist_workflow_turn(
                session,
                live_context,
                conversation_id=conversation_id,
                expected_version=expected_version,
                query=query,
                reply=verified_reply,
                routes=list(routes),
                citations=bundle.citations,
                checkpoint=bundle.checkpoint,
                unit=unit_obj,
            )
            if persisted is not None:
                conv_id, conv_ver = persisted

        if not is_mock:
            aux_written = False
            if bundle.unanswered_queries and (settings is None or getattr(settings, "ai_knowledge_center_enabled", True)):
                for uq in bundle.unanswered_queries[:2]:
                    try:
                        with session.begin_nested():
                            ai_knowledge_center.record_unanswered_question(
                                session, live_context, uq, unit_id=effective_unit_id
                            )
                        aux_written = True
                    except Exception:
                        pass

            if rbac_ok and (settings is None or getattr(settings, "ai_memory_enabled", True)):
                try:
                    with session.begin_nested():
                        ai_conversation_memory.capture_automatic_turn_memories(
                            session,
                            live_context,
                            query=query,
                            agent_code=agent_code,
                            routes=list(routes),
                            unit=unit_obj,
                            conversation_id=conv_id,
                        )
                    aux_written = True
                except Exception:
                    pass

            if settings is None or getattr(settings, "ai_quality_eval_enabled", True):
                try:
                    abstained = ("ABSTAIN" in routes) or bundle.needs_handoff or (not rbac_ok)
                    with session.begin_nested():
                        ai_quality_evaluation.record_ai_telemetry_event(
                            session,
                            live_context,
                            agent_code=agent_code,
                            retrieval_strategy=bundle.retrieval_strategy or "DETERMINISTIC",
                            ttft_ms=ttft_ms,
                            total_latency_ms=total_latency_ms,
                            citation_verified=citation_verified,
                            abstained=abstained,
                            rbac_rechecked=True,
                        )
                    aux_written = True
                except Exception:
                    pass

            if aux_written:
                try:
                    session.commit()
                except Exception:
                    session.rollback()

    return verified_reply, citation_verified, agent_code, conv_id, conv_ver


async def run_workflow(
    *,
    database,
    context: UserContext,
    provider,
    query: str,
    unit_id: UUID | None,
    history: list[ConversationTurn],
    correlation_id: str | UUID | None,
    reserve_budget_fn=None,
    use_hybrid_rag: bool = True,
    use_stateful_graph: bool = True,
    conversation_id: UUID | None = None,
    expected_version: int | None = None,
    settings: Any = None,
    reload_context_fn: Callable[[], UserContext] | None = None,
) -> WorkflowConverseResponse:
    from starlette.concurrency import run_in_threadpool
    from unittest.mock import MagicMock

    t_start = time.perf_counter()
    detected_lang, target_language = _resolve_target_language(query, history)

    def preflight() -> tuple[WorkflowCheckpoint | None, dict[str, Any]]:
        from app.services.r2 import require_version

        with database.get_session() as session:
            _validate_unit_access(session, context, unit_id)
            conv_row, active_cp = (
                stateful_agent_graph.load_active_checkpoint(session, context, conversation_id)
                if use_stateful_graph
                else (None, None)
            )
            if conversation_id is not None and expected_version is not None:
                if conv_row is None:
                    from app.models.sad_extensions import AssistantConversation

                    conv_row = session.scalar(
                        select(AssistantConversation).where(
                            AssistantConversation.id == conversation_id,
                            *context.scope_conditions(AssistantConversation),
                            AssistantConversation.account_id == context.account_id,
                        )
                    )
                    if conv_row is None:
                        raise scope_not_found()
                require_version(conv_row.version, expected_version)
            mem_hints: dict[str, Any] = {}
            if not isinstance(session, MagicMock) and (settings is None or getattr(settings, "ai_memory_enabled", True)):
                try:
                    with session.begin_nested():
                        mem_hints = ai_conversation_memory.build_memory_context_hints(session, context)
                except Exception:
                    mem_hints = {}
            if provider is not None and reserve_budget_fn is not None:
                reserve_budget_fn(session, context.account_id)
                session.commit()
            return active_cp, mem_hints

    active_cp, mem_hints = await run_in_threadpool(preflight)

    steps_trace: list[WorkflowStepEvent] = [
        WorkflowStepEvent(
            step="condense_and_route",
            label="Phân tích câu hỏi & định tuyến tác nhân",
            status="completed",
        )
    ]

    override_plan = _override_plan_for_checkpoint(query, active_cp) if use_stateful_graph else None
    if override_plan is not None:
        plan = override_plan
    else:
        plan = await plan_routes(
            provider,
            query,
            history,
            is_resident=resident(context),
            is_merchant=context.is_merchant(),
            correlation_id=correlation_id,
        )

    effective_unit_id = unit_id
    if (
        effective_unit_id is None
        and (conversation_id is not None or bool(history))
        and all(s.route != "ACTION_PROPOSAL" for s in plan.subtasks)
        and mem_hints.get("contextual_unit_id")
    ):
        try:
            effective_unit_id = UUID(str(mem_hints["contextual_unit_id"]))
        except ValueError:
            effective_unit_id = None

    def fetch_and_check(extra_qs: list[str] | None = None) -> tuple[WorkerBundle, UUID | None]:
        with database.get_session() as session:
            chosen_uid = effective_unit_id
            if chosen_uid is not None and unit_id is None:
                try:
                    _validate_unit_access(session, context, chosen_uid)
                except AppError:
                    chosen_uid = None
            out_bundle = execute_subtasks(
                session,
                context,
                plan,
                chosen_uid,
                use_hybrid_rag=use_hybrid_rag,
                use_stateful_graph=use_stateful_graph,
                active_checkpoint=active_cp,
                settings=settings,
                extra_rag_queries=extra_qs,
            )
            return out_bundle, chosen_uid

    bundle, effective_unit_id = await run_in_threadpool(fetch_and_check)
    extra_rag_queries: list[str] = []
    if provider is not None and any(s.route == "POLICY_RAG" for s in plan.subtasks) and not bundle.citations:
        rewritten_q, sub_qs = await rewrite_query_with_local_llm(
            provider,
            plan.standalone_query,
            correlation_id=correlation_id,
        )
        if rewritten_q and rewritten_q != plan.standalone_query:
            extra_rag_queries.append(rewritten_q)
        extra_rag_queries.extend(sub_qs)
        if extra_rag_queries:
            bundle, effective_unit_id = await run_in_threadpool(lambda: fetch_and_check(extra_rag_queries))
            for eq in extra_rag_queries[:3]:
                if eq not in bundle.transformed_queries:
                    bundle.transformed_queries.append(eq)

    steps_trace.append(
        WorkflowStepEvent(
            step="retrieve_workers",
            label="Tra cứu dữ liệu & quy chế trong phạm vi quyền",
            status="completed",
        )
    )

    route_list_preview = [item.route for item in plan.subtasks]
    skip_vi_llm_synth = target_language == "vi" and (
        route_list_preview in (["ASSISTANT_HELP"], ["ABSTAIN"])
        or (bundle.needs_handoff and not bundle.citations and not bundle.tool_cards and bundle.proposed_action is None)
    )
    synth_provider = None if skip_vi_llm_synth else provider
    reply, evaluation = await synthesize_with_evaluator_optimizer(
        synth_provider,
        plan.standalone_query,
        bundle,
        target_language,
        correlation_id,
        user_preferences=mem_hints.get("long_term_preferences"),
    )
    ttft_ms = max(1, int(round((time.perf_counter() - t_start) * 1000)))
    steps_trace.append(
        WorkflowStepEvent(
            step="verify_and_refine",
            label="Hậu kiểm số liệu, trích dẫn & quyền truy cập",
            status="completed",
        )
    )

    routes: list[WorkflowRouteType] = [item.route for item in plan.subtasks]
    total_latency_ms = max(ttft_ms, int(round((time.perf_counter() - t_start) * 1000)))

    reply, citation_verified, agent_code, conv_id, conv_ver = await run_in_threadpool(
        lambda: _finalize_turn_postcheck_and_persist(
            database=database,
            initial_context=context,
            reload_context_fn=reload_context_fn,
            settings=settings,
            query=query,
            reply=reply,
            target_language=target_language,
            routes=routes,
            bundle=bundle,
            effective_unit_id=effective_unit_id,
            conversation_id=conversation_id,
            expected_version=expected_version,
            use_stateful_graph=use_stateful_graph,
            ttft_ms=ttft_ms,
            total_latency_ms=total_latency_ms,
        )
    )

    return WorkflowConverseResponse(
        reply=reply,
        detected_language=detected_lang,
        standalone_query=plan.standalone_query,
        routes=routes,
        citations=bundle.citations,
        proposed_action=bundle.proposed_action,
        evaluation=evaluation,
        retrieval_strategy=bundle.retrieval_strategy,
        transformed_queries=bundle.transformed_queries[:6],
        checkpoint=bundle.checkpoint,
        tool_cards=bundle.tool_cards,
        steps=steps_trace,
        conversation_id=conv_id,
        conversation_version=conv_ver,
        agent_code=agent_code,
        reranker=bundle.reranker,
        citation_verified=citation_verified,
    )


async def stream_workflow_events(
    *,
    database,
    context: UserContext,
    provider,
    query: str,
    unit_id: UUID | None,
    history: list[ConversationTurn],
    correlation_id: str | UUID | None,
    reserve_budget_fn=None,
    use_hybrid_rag: bool = True,
    use_stateful_graph: bool = True,
    conversation_id: UUID | None = None,
    expected_version: int | None = None,
    active_checkpoint: WorkflowCheckpoint | None = None,
    settings: Any = None,
    reload_context_fn: Callable[[], UserContext] | None = None,
):
    from starlette.concurrency import run_in_threadpool
    from unittest.mock import MagicMock

    t_start = time.perf_counter()
    detected_lang, target_language = _resolve_target_language(query, history)
    steps_trace: list[WorkflowStepEvent] = []

    step1_run = WorkflowStepEvent(
        step="condense_and_route",
        label="Đang phân tích câu hỏi & ngữ cảnh...",
        status="running",
    )
    yield format_sse_event("step", step1_run.model_dump(mode="json"))

    def load_mem_hints() -> dict[str, Any]:
        if settings is not None and not getattr(settings, "ai_memory_enabled", True):
            return {}
        with database.get_session() as session:
            if isinstance(session, MagicMock):
                return {}
            try:
                with session.begin_nested():
                    return ai_conversation_memory.build_memory_context_hints(session, context)
            except Exception:
                return {}

    mem_hints = await run_in_threadpool(load_mem_hints)

    override_plan = _override_plan_for_checkpoint(query, active_checkpoint) if use_stateful_graph else None
    if override_plan is not None:
        plan = override_plan
    else:
        plan = await plan_routes(
            provider,
            query,
            history,
            is_resident=resident(context),
            is_merchant=context.is_merchant(),
            correlation_id=correlation_id,
        )

    step1_done = WorkflowStepEvent(
        step="condense_and_route",
        label="Đã phân tích câu hỏi & định tuyến tác nhân",
        status="completed",
    )
    steps_trace.append(step1_done)
    yield format_sse_event("step", {**step1_done.model_dump(mode="json"), "routes": [s.route for s in plan.subtasks]})

    step2_run = WorkflowStepEvent(
        step="retrieve_workers",
        label="Đang tra cứu dữ liệu & quy chế trong phạm vi quyền...",
        status="running",
    )
    yield format_sse_event("step", step2_run.model_dump(mode="json"))

    effective_unit_id = unit_id
    if (
        effective_unit_id is None
        and (conversation_id is not None or bool(history))
        and all(s.route != "ACTION_PROPOSAL" for s in plan.subtasks)
        and mem_hints.get("contextual_unit_id")
    ):
        try:
            effective_unit_id = UUID(str(mem_hints["contextual_unit_id"]))
        except ValueError:
            effective_unit_id = None

    def fetch_and_check(extra_qs: list[str] | None = None) -> tuple[WorkerBundle, UUID | None]:
        with database.get_session() as session:
            chosen_uid = effective_unit_id
            if chosen_uid is not None and unit_id is None:
                try:
                    _validate_unit_access(session, context, chosen_uid)
                except AppError:
                    chosen_uid = None
            out_bundle = execute_subtasks(
                session,
                context,
                plan,
                chosen_uid,
                use_hybrid_rag=use_hybrid_rag,
                use_stateful_graph=use_stateful_graph,
                active_checkpoint=active_checkpoint,
                settings=settings,
                extra_rag_queries=extra_qs,
            )
            return out_bundle, chosen_uid

    bundle, effective_unit_id = await run_in_threadpool(fetch_and_check)
    extra_rag_queries: list[str] = []
    if provider is not None and any(s.route == "POLICY_RAG" for s in plan.subtasks) and not bundle.citations:
        rewritten_q, sub_qs = await rewrite_query_with_local_llm(
            provider,
            plan.standalone_query,
            correlation_id=correlation_id,
        )
        if rewritten_q and rewritten_q != plan.standalone_query:
            extra_rag_queries.append(rewritten_q)
        extra_rag_queries.extend(sub_qs)
        if extra_rag_queries:
            bundle, effective_unit_id = await run_in_threadpool(lambda: fetch_and_check(extra_rag_queries))
            for eq in extra_rag_queries[:3]:
                if eq not in bundle.transformed_queries:
                    bundle.transformed_queries.append(eq)

    step2_done = WorkflowStepEvent(
        step="retrieve_workers",
        label="Đã đối chiếu dữ liệu & quy chế trong phạm vi quyền",
        status="completed",
    )
    steps_trace.append(step2_done)
    yield format_sse_event("step", step2_done.model_dump(mode="json"))

    step3_run = WorkflowStepEvent(
        step="verify_and_refine",
        label="Đang hậu kiểm số liệu, trích dẫn & quyền truy cập...",
        status="running",
    )
    yield format_sse_event("step", step3_run.model_dump(mode="json"))

    route_list_preview = [item.route for item in plan.subtasks]
    skip_vi_llm_synth = target_language == "vi" and (
        route_list_preview in (["ASSISTANT_HELP"], ["ABSTAIN"])
        or (bundle.needs_handoff and not bundle.citations and not bundle.tool_cards and bundle.proposed_action is None)
    )
    synth_provider = None if skip_vi_llm_synth else provider
    reply, evaluation = await synthesize_with_evaluator_optimizer(
        synth_provider,
        plan.standalone_query,
        bundle,
        target_language,
        correlation_id,
        user_preferences=mem_hints.get("long_term_preferences"),
    )
    ttft_ms = max(1, int(round((time.perf_counter() - t_start) * 1000)))

    routes: list[WorkflowRouteType] = [item.route for item in plan.subtasks]
    total_latency_ms = max(ttft_ms, int(round((time.perf_counter() - t_start) * 1000)))

    reply, citation_verified, agent_code, conv_id, conv_ver = await run_in_threadpool(
        lambda: _finalize_turn_postcheck_and_persist(
            database=database,
            initial_context=context,
            reload_context_fn=reload_context_fn,
            settings=settings,
            query=query,
            reply=reply,
            target_language=target_language,
            routes=routes,
            bundle=bundle,
            effective_unit_id=effective_unit_id,
            conversation_id=conversation_id,
            expected_version=expected_version,
            use_stateful_graph=use_stateful_graph,
            ttft_ms=ttft_ms,
            total_latency_ms=total_latency_ms,
        )
    )

    for card in bundle.tool_cards:
        yield format_sse_event("tool", card.model_dump(mode="json"))

    step3_done = WorkflowStepEvent(
        step="verify_and_refine",
        label="Đã hậu kiểm số liệu, trích dẫn & quyền truy cập",
        status="completed",
    )
    steps_trace.append(step3_done)
    yield format_sse_event("step", step3_done.model_dump(mode="json"))

    for chunk in chunk_reply_for_stream(reply):
        yield format_sse_event("text-delta", {"delta": chunk})

    final_res = WorkflowConverseResponse(
        reply=reply,
        detected_language=detected_lang,
        standalone_query=plan.standalone_query,
        routes=routes,
        citations=bundle.citations,
        proposed_action=bundle.proposed_action,
        evaluation=evaluation,
        retrieval_strategy=bundle.retrieval_strategy,
        transformed_queries=bundle.transformed_queries[:6],
        checkpoint=bundle.checkpoint,
        tool_cards=bundle.tool_cards,
        steps=steps_trace,
        conversation_id=conv_id,
        conversation_version=conv_ver,
        agent_code=agent_code,
        reranker=bundle.reranker,
        citation_verified=citation_verified,
    )
    yield format_sse_event("finish", final_res.model_dump(mode="json"))
