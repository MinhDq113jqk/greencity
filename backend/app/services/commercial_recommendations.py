"""AI-3: Contextual Resident Store Ranker, Duplicate Proposal Detector & Privacy-Safe Demand Summary.

Guarantees:
1. Resident recommendations NEVER surface any store failing the 6-condition Read-Time Compliance Gate.
2. Demand synthesis enforces `MIN_PROPOSALS = 3` and outputs ONLY allowlisted topic codes + aggregate household counts,
   never leaking raw free-text sentences or resident PII.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime
import json
import re
from typing import Any, Literal
from uuid import UUID

from fastapi import Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.policy import UserContext, scope_not_found
from app.models.building import Building
from app.models.commercial_business import (
    CommercialAmenityProposal,
    CommercialAmenityVote,
)
from app.models.unit import Unit
from app.services.assistant_knowledge_search import fold, terms_in
from app.services.commercial_business import (
    VN_TZ,
    business_date,
    compliant_directory_businesses_with_context,
    serialize_amenity_proposals,
    serialize_business_for_resident,
)
from app.services.local_assistant_client import LocalAssistantError
from app.services.r2 import utc_now

MIN_PROPOSALS = 3

DemandTopicCode = Literal[
    "PHARMACY_HEALTH",
    "FRESH_GROCERY",
    "FITNESS_YOGA",
    "FAMILY_EDUCATION",
    "FNB_CAFE",
    "BEAUTY_CARE",
    "DAILY_SERVICES",
]

DEMAND_TOPIC_KEYWORDS: dict[DemandTopicCode, tuple[str, ...]] = {
    "PHARMACY_HEALTH": ("nha thuoc", "quay thuoc", "duoc", "gpp", "phong kham", "nhi", "y te", "bac si", "thuoc"),
    "FRESH_GROCERY": ("sieu thi", "thuc pham", "rau", "tuoi song", "cua hang tien loi", "organic", "tap hoa", "minimart"),
    "FITNESS_YOGA": ("gym", "yoga", "pilates", "the hinh", "the thao", "phong tap", "fitness"),
    "FAMILY_EDUCATION": ("mam non", "ngoai ngu", "tieng anh", "ky nang", "nha sach", "giao duc", "lop hoc", "tre em"),
    "FNB_CAFE": ("ca phe", "cafe", "tra", "nha hang", "an sang", "pho", "tiem banh", "bakery", "bistro"),
    "BEAUTY_CARE": ("spa", "goi dau", "toc", "salon", "nail", "cham soc da", "massage", "tham my"),
    "DAILY_SERVICES": ("giat la", "giat say", "sua do", "buu cuc", "ngan hang", "atm"),
}

DEMAND_TOPIC_LABELS_VI: dict[DemandTopicCode, str] = {
    "PHARMACY_HEALTH": "Nhà thuốc GPP & chăm sóc sức khỏe ban đầu",
    "FRESH_GROCERY": "Siêu thị mini & thực phẩm tươi sống hằng ngày",
    "FITNESS_YOGA": "Phòng tập Gym, Yoga & chăm sóc thể chất",
    "FAMILY_EDUCATION": "Giáo dục kỹ năng, ngoại ngữ & không gian trẻ em",
    "FNB_CAFE": "Ẩm thực bữa sáng, tiệm bánh & cà phê nội khu",
    "BEAUTY_CARE": "Spa thư giãn & chăm sóc cá nhân không xâm lấn",
    "DAILY_SERVICES": "Dịch vụ tiện ích sinh hoạt hằng ngày (giặt sấy, giao nhận)",
}

CATEGORY_TO_DEFAULT_TOPIC: dict[str, DemandTopicCode] = {
    "CLINIC": "PHARMACY_HEALTH",
    "SUPERMARKET": "FRESH_GROCERY",
    "GYM": "FITNESS_YOGA",
    "EDUCATION": "FAMILY_EDUCATION",
    "FNB": "FNB_CAFE",
    "BEAUTY_SPA": "BEAUTY_CARE",
    "RETAIL": "DAILY_SERVICES",
    "OTHER": "DAILY_SERVICES",
}


class DemandClusterItem(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    index: int = Field(ge=1)
    topic: DemandTopicCode


class DemandClusterDraft(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    items: list[DemandClusterItem] = Field(min_length=1, max_length=20)


def score_store_for_resident_context(
    store_view: dict[str, Any],
    *,
    resident_building_id: str | None,
    hour_vn: int,
) -> tuple[float, list[str]]:
    """Pure deterministic contextual ranker returning `(score, reasons_vi)`."""
    score = 10.0
    reasons: list[str] = []

    if resident_building_id and store_view.get("building_id") == resident_building_id:
        score += 40.0
        bcode = store_view.get("building_code") or "tòa bạn ở"
        reasons.append(f"Ngay tại {bcode}")

    open_state = store_view.get("open_state")
    if open_state == "OPEN_NOW":
        score += 25.0
        reasons.append("Đang mở cửa phục vụ")
    elif open_state == "CLOSING_SOON":
        score += 10.0
        reasons.append("Sắp đóng cửa trong 30 phút")

    if store_view.get("resident_perk"):
        score += 20.0
        reasons.append("Ưu đãi riêng cho cư dân")

    cat = store_view.get("category")
    if 5 <= hour_vn <= 9 and cat in {"GYM", "FNB", "SUPERMARKET"}:
        score += 12.0
        reasons.append("Phù hợp khung giờ buổi sáng")
    elif 11 <= hour_vn <= 13 and cat in {"FNB", "SUPERMARKET"}:
        score += 12.0
        reasons.append("Phù hợp khung giờ buổi trưa")
    elif 17 <= hour_vn <= 21 and cat in {"SUPERMARKET", "GYM", "BEAUTY_SPA", "FNB", "CLINIC"}:
        score += 12.0
        reasons.append("Phù hợp khung giờ buổi tối sau giờ làm")

    if not reasons:
        reasons.append("Đã xác minh đầy đủ điều kiện vận hành nội khu")
    return score, reasons[:3]


def recommend_businesses_for_resident(
    session: Session,
    context: UserContext,
    *,
    unit_id: UUID | None = None,
    limit: int = 4,
    now: datetime | None = None,
) -> dict[str, Any]:
    ts = (now or utc_now()).astimezone(VN_TZ)
    today = business_date(ts)

    chosen_unit_id = unit_id
    if chosen_unit_id is not None and chosen_unit_id not in context.resident_unit_ids:
        raise scope_not_found()
    if chosen_unit_id is None and context.resident_unit_ids:
        chosen_unit_id = context.resident_unit_ids[0]

    resident_building_id: str | None = None
    resident_building_code: str | None = None
    if chosen_unit_id is not None:
        unit = session.get(Unit, chosen_unit_id)
        if unit is not None:
            resident_building_id = str(unit.building_id)
            bldg = session.get(Building, unit.building_id)
            resident_building_code = bldg.code if bldg else None

    compliant_rows, preloaded = compliant_directory_businesses_with_context(
        session,
        tenant_id=context.tenant_id,
        site_id=context.assert_active_site(),
        today=today,
    )
    ranked: list[tuple[float, dict[str, Any]]] = []
    for biz in compliant_rows:
        view_item = serialize_business_for_resident(
            session,
            biz,
            today=today,
            now=ts,
            preloaded=preloaded,
        )
        sc, reasons = score_store_for_resident_context(
            view_item,
            resident_building_id=resident_building_id,
            hour_vn=ts.hour,
        )
        view_item["recommendation_score"] = round(sc, 1)
        view_item["recommendation_reasons"] = reasons
        ranked.append((sc, view_item))

    ranked.sort(key=lambda pair: (-pair[0], pair[1]["brand_name"]))
    return {
        "context": {
            "unit_id": str(chosen_unit_id) if chosen_unit_id else None,
            "building_id": resident_building_id,
            "building_code": resident_building_code,
            "evaluated_at_vn": ts.strftime("%H:%M"),
        },
        "items": [item for _, item in ranked[:limit]],
    }


def _proposal_tokens(category: str, title: str, description: str) -> set[str]:
    folded = fold(f"{category} {title} {description}")
    toks = set(terms_in(folded))
    toks.update(re.findall(r"[a-z0-9]{3,}", folded))
    return toks


def find_similar_open_proposals(session: Session, context: UserContext, body) -> dict[str, Any]:
    if body.unit_id not in context.resident_unit_ids:
        raise scope_not_found()
    unit = session.get(Unit, body.unit_id)
    target_bldg = body.target_building_id or (unit.building_id if unit else None)

    stmt = select(CommercialAmenityProposal).where(
        *context.scope_conditions(CommercialAmenityProposal),
        CommercialAmenityProposal.status.in_(("OPEN", "UNDER_STUDY", "LEASING_OPEN")),
    )
    if target_bldg is not None:
        stmt = stmt.where(
            or_(
                CommercialAmenityProposal.target_building_id == target_bldg,
                CommercialAmenityProposal.target_building_id.is_(None),
            )
        )
    existing = session.scalars(stmt.limit(100)).all()
    if not existing:
        return {"items": []}

    q_toks = _proposal_tokens(body.category, body.title, body.description)
    serialized_map = {
        item["id"]: item
        for item in serialize_amenity_proposals(session, existing, viewer_unit_id=body.unit_id)
    }

    matches: list[tuple[float, dict[str, Any]]] = []
    for row in existing:
        r_toks = _proposal_tokens(row.category, row.title, row.description)
        overlap = len(q_toks & r_toks)
        union = max(len(q_toks | r_toks), 1)
        sim = overlap / union + (0.25 if row.category == body.category else 0.0)
        if sim >= 0.30 or (row.category == body.category and overlap >= 2):
            item = dict(serialized_map[str(row.id)])
            item["similarity_score"] = round(min(sim, 1.0), 2)
            matches.append((sim, item))

    matches.sort(key=lambda pair: (-pair[0], -pair[1]["supported_units_count"]))
    return {"items": [item for _, item in matches[:5]]}


def classify_proposal_topic(category: str, title: str, description: str) -> list[DemandTopicCode]:
    folded = " " + re.sub(r"[^a-z0-9]+", " ", fold(f"{title} {description}")) + " "
    hits: list[DemandTopicCode] = [
        topic
        for topic, phrases in DEMAND_TOPIC_KEYWORDS.items()
        if any(f" {p} " in folded for p in phrases)
    ]
    if not hits:
        hits.append(CATEGORY_TO_DEFAULT_TOPIC.get(category, "DAILY_SERVICES"))
    return hits


async def summarize_amenity_demand(
    request: Request,
    context: UserContext,
    *,
    target_building_id: UUID | None = None,
) -> dict[str, Any]:
    from sqlalchemy import and_, false
    from starlette.concurrency import run_in_threadpool
    from app.api.assistant import consume_request_budget
    from app.core.exceptions import AppError
    from app.core.policy import reload_current_user_context
    from app.services.commercial_business import COMMERCIAL_ADMIN_ROLES

    database = request.app.state.database
    settings = request.app.state.settings
    allowed_bldg_ids = context.building_ids_for(*COMMERCIAL_ADMIN_ROLES)
    if target_building_id is not None:
        context.assert_building_role(target_building_id, *COMMERCIAL_ADMIN_ROLES)
    client = getattr(request.app.state, "local_assistant_client", None)
    can_use_model = bool(settings.ai_community_summary_enabled and client is not None)

    with database.get_session() as session:
        stmt = select(CommercialAmenityProposal).where(
            *context.scope_conditions(CommercialAmenityProposal),
            CommercialAmenityProposal.status.in_(("OPEN", "UNDER_STUDY", "LEASING_OPEN")),
        )
        if allowed_bldg_ids is not None:
            stmt = stmt.where(
                or_(
                    CommercialAmenityProposal.target_building_id.in_(allowed_bldg_ids),
                    and_(
                        CommercialAmenityProposal.target_building_id.is_(None),
                        CommercialAmenityProposal.building_id.in_(allowed_bldg_ids),
                    ),
                )
                if allowed_bldg_ids
                else false()
            )
        if target_building_id is not None:
            stmt = stmt.where(CommercialAmenityProposal.target_building_id == target_building_id)
        proposals = session.scalars(stmt.order_by(CommercialAmenityProposal.created_at.desc()).limit(200)).all()
        if len(proposals) < MIN_PROPOSALS:
            return {
                "mode": "INSUFFICIENT",
                "min_proposals_required": MIN_PROPOSALS,
                "proposal_count": len(proposals),
                "total_supporting_households": 0,
                "threshold_reached_count": 0,
                "topics": [],
                "highlights": [
                    f"Cần tối thiểu {MIN_PROPOSALS} đề xuất đang mở để tổng hợp xu hướng ẩn danh theo chuẩn bảo mật riêng tư."
                ],
            }

        pids = [p.id for p in proposals]
        vote_counts = dict(
            session.execute(
                select(CommercialAmenityVote.proposal_id, func.count(CommercialAmenityVote.id))
                .where(CommercialAmenityVote.proposal_id.in_(pids))
                .group_by(CommercialAmenityVote.proposal_id)
            ).all()
        )

        signals = [
            {
                "topics": classify_proposal_topic(p.category, p.title, p.description),
                "votes": int(vote_counts.get(p.id, 0)),
                "reached": int(vote_counts.get(p.id, 0)) >= int(p.survey_threshold_units),
            }
            for p in proposals
        ]
        if can_use_model:
            try:
                consume_request_budget(session, context.account_id)
            except AppError as exc:
                if exc.code != "ERR-ASSISTANT-THROTTLED":
                    raise
                can_use_model = False

    chosen_topics: list[DemandTopicCode] = [s["topics"][0] for s in signals]
    mode: Literal["MODEL", "RULES"] = "RULES"
    if can_use_model:
        subset = signals[:20]
        payload = [{"index": i + 1, "candidate_topics": s["topics"]} for i, s in enumerate(subset)]
        try:
            raw = await client.generate_content(
                json.dumps(payload, ensure_ascii=False),
                system_instruction=(
                    "Chọn đúng 1 mã chủ đề từ candidate_topics cho từng index. "
                    "Chỉ dùng mã trong danh sách cho phép, không tạo văn bản tự do."
                ),
                response_schema=DemandClusterDraft.model_json_schema(),
                schema_name="commercial_demand_clusters",
                correlation_id=getattr(request.state, "correlation_id", None),
            )
            parsed = sorted(DemandClusterDraft.model_validate_json(raw).items, key=lambda x: x.index)
            if [x.index for x in parsed] == list(range(1, len(subset) + 1)) and all(
                x.topic in s["topics"] for x, s in zip(parsed, subset)
            ):
                for i, x in enumerate(parsed):
                    chosen_topics[i] = x.topic
                mode = "MODEL"
        except (LocalAssistantError, ValidationError, ValueError):
            mode = "RULES"
        fresh_context = await run_in_threadpool(reload_current_user_context, request)
        fresh_allowed = fresh_context.building_ids_for(*COMMERCIAL_ADMIN_ROLES)
        if target_building_id is not None:
            fresh_context.assert_building_role(target_building_id, *COMMERCIAL_ADMIN_ROLES)
        elif fresh_allowed is not None and not fresh_allowed:
            raise scope_not_found()
        if fresh_allowed is not None:
            if allowed_bldg_ids is None or not set(allowed_bldg_ids).issubset(set(fresh_allowed)):
                raise scope_not_found()

    topic_prop_counts: Counter[DemandTopicCode] = Counter()
    topic_vote_sums: Counter[DemandTopicCode] = Counter()
    threshold_reached = sum(1 for s in signals if s["reached"])
    total_votes = sum(s["votes"] for s in signals)

    for topic, sig in zip(chosen_topics, signals):
        topic_prop_counts[topic] += 1
        topic_vote_sums[topic] += sig["votes"]

    ranked_topics = sorted(
        topic_prop_counts.keys(),
        key=lambda t: (-topic_vote_sums[t], -topic_prop_counts[t], t),
    )
    topics_out = [
        {
            "topic": t,
            "label": DEMAND_TOPIC_LABELS_VI[t],
            "proposal_count": topic_prop_counts[t],
            "supporting_units": topic_vote_sums[t],
        }
        for t in ranked_topics
    ]
    highlights = [
        f"Nhóm '{item['label']}' ghi nhận {item['proposal_count']} đề xuất với tổng cộng {item['supporting_units']} lượt căn hộ ủng hộ."
        for item in topics_out[:3]
    ]
    return {
        "mode": mode,
        "min_proposals_required": MIN_PROPOSALS,
        "proposal_count": len(proposals),
        "total_supporting_households": total_votes,
        "threshold_reached_count": threshold_reached,
        "topics": topics_out,
        "highlights": highlights,
    }
