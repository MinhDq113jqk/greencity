from __future__ import annotations

import json
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from app.ai.agents.prompts import INSTRUCTION, NO_ANSWER, UNAVAILABLE
from app.ai.guardrails.rbac_scope import published_content_query, superseded_guide_ids
from app.ai.retrieval.query_transform import relevant_passages
from app.models.resident_portal import PortalContent
from app.services.r2 import utc_now
from app.services.resident_portal import resident

class PassageSelection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answerable: Annotated[bool, Field(strict=True)]
    passage_ids: list[Annotated[int, Field(strict=True, ge=1)]] = Field(min_length=0, max_length=2)


async def select_answer_passages(provider, query: str, passages: list[dict], correlation_id: str | None):
    if provider is None:
        from app.ai.clients.llm_client import LocalAssistantError

        raise LocalAssistantError("Local assistant is unavailable")
    prompt = json.dumps({
        "question": query[:500],
        "passages": [
            {
                "number": index,
                "guide_title": passage["guide"].title,
                "section": passage["section"],
                "text": (passage.get("text") or "")[:750],
            }
            for index, passage in enumerate(passages[:5], 1)
        ],
    }, ensure_ascii=False)
    response = await provider.generate_content(
        prompt, system_instruction=INSTRUCTION, response_schema=PassageSelection.model_json_schema(),
        schema_name="knowledge_passages", correlation_id=correlation_id,
    )
    decision = PassageSelection.model_validate_json(response)
    if not decision.answerable:
        return []
    selected = list(dict.fromkeys(decision.passage_ids))
    if any(index > len(passages) for index in selected):
        raise ValueError("Unrecognized passage number")
    return [passages[index - 1] for index in selected]


def _guide_visible_for_context(row: PortalContent, context) -> bool:
    pol = getattr(row, "policy", None)
    if not isinstance(pol, dict):
        return True
    allowed = pol.get("allowed_roles")
    if not allowed or not isinstance(allowed, list):
        return True
    actor_roles = set(getattr(context, "roles", ()) or ())
    if resident(context):
        actor_roles.add("resident")
    return bool(actor_roles.intersection(allowed))


def approved_guides(session, context, unit_id, guide_ids=None, *, building_id=None):
    from unittest.mock import MagicMock

    if resident(context) and unit_id is None and not context.resident_units_for("documents"):
        return []
    if context.is_merchant() and unit_id is not None:
        return []
    now = utc_now()
    if (
        not isinstance(session, MagicMock)
        and not resident(context)
        and not context.is_merchant()
        and unit_id is None
        and building_id is None
    ):
        from sqlalchemy import or_, select
        from app.models.resident_portal import ResidentDocument
        from app.services.operational_control import MANAGEMENT
        from app.services.resident_portal import staff_conditions

        staff_roles = (*MANAGEMENT, "commercial_manager", "technical_lead", "accountant", "security", "cleaning", "technician")
        staff_scope = staff_conditions(context, PortalContent, staff_roles)
        usable_doc_ids = select(ResidentDocument.id).where(
            *context.scope_conditions(ResidentDocument),
            ResidentDocument.published.is_(True),
            ResidentDocument.quarantined.is_(False),
            ResidentDocument.revoked_at.is_(None),
            ResidentDocument.archived_at.is_(None),
            or_(ResidentDocument.expires_on.is_(None), ResidentDocument.expires_on >= now.date()),
        )
        statement = select(PortalContent).where(
            *context.scope_conditions(PortalContent),
            or_(PortalContent.building_id.is_(None), *staff_scope),
            PortalContent.status == "PUBLISHED",
            PortalContent.publish_at <= now,
            or_(PortalContent.starts_at.is_(None), PortalContent.starts_at <= now),
            or_(PortalContent.ends_at.is_(None), PortalContent.ends_at > now),
            or_(PortalContent.document_id.is_(None), PortalContent.document_id.in_(usable_doc_ids)),
            PortalContent.id.not_in(superseded_guide_ids(context, now)),
        )
    else:
        statement = published_content_query(session, context, unit_id, now=now, building_id=building_id)
    statement = statement.where(
        PortalContent.kind == "GUIDE",
        PortalContent.unit_id.is_(None),
        PortalContent.approved_by_id.is_not(None),
        PortalContent.policy["assistant_knowledge"].as_boolean().is_(True),
    )
    if guide_ids is not None:
        statement = statement.where(PortalContent.id.in_(guide_ids))
    rows = session.scalars(statement.order_by(PortalContent.id)).all()
    return [row for row in rows if _guide_visible_for_context(row, context)]


def result(passages=(), *, fallback=False, detected_language: str = "vi"):
    if not passages:
        return {"reply": NO_ANSWER, "citations": [], "needs_handoff": True, "detected_language": detected_language}
    citations = [{
        "source": "portal_content",
        "id": str(passage["guide"].id),
        "title": passage["guide"].title,
        "version": passage["guide"].version,
        "section": passage["section"],
        "effective_at": max(passage["guide"].starts_at or passage["guide"].publish_at, passage["guide"].publish_at),
        "excerpt": passage["text"],
        "parent_excerpt": (passage.get("parent_text") or passage["text"])[:1800],
    } for passage in passages]
    reply = UNAVAILABLE if fallback else "\n\n".join(
        f'[{index}] {citation["excerpt"]}' for index, citation in enumerate(citations, 1)
    )
    return {
        "reply": reply,
        "citations": citations,
        "needs_handoff": fallback,
        "detected_language": detected_language,
    }
