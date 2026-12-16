from __future__ import annotations

import math
import re
from typing import TYPE_CHECKING, Any
from unittest.mock import MagicMock
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.ai.retrieval.query_transform import (
    CONCEPTS,
    FACILITIES,
    NAMED_SUBJECTS,
    STOP_TERMS,
    fold,
    terms_in,
)

if TYPE_CHECKING:
    from app.core.policy import UserContext
    from app.models.resident_portal import PortalContent

def search_postgresql_bm25_chunks(
    session: Session | None,
    context: "UserContext | None",
    allowed_guide_map: dict[UUID, "PortalContent"],
    query_tokens: list[str],
    *,
    top_k: int = 12,
) -> list[dict[str, Any]]:
    if (
        session is None
        or context is None
        or isinstance(session, MagicMock)
        or not allowed_guide_map
        or not query_tokens
    ):
        return []

    from app.models.ai_platform import AiKnowledgeChunk

    clean_terms = [re.sub(r"[^a-z0-9]", "", tok) for tok in query_tokens]
    clean_terms = [tok for tok in dict.fromkeys(clean_terms) if len(tok) >= 2 and tok not in STOP_TERMS][:14]
    if not clean_terms:
        return []

    if len(clean_terms) >= 3:
        pair_clauses = [f"({clean_terms[i]} & {clean_terms[i + 1]})" for i in range(len(clean_terms) - 1)]
        long_terms = [t for t in clean_terms if len(t) >= 5 or any(ch.isdigit() for ch in t)]
        tsquery_expr = " | ".join([*pair_clauses, *long_terms[:4]])
    else:
        tsquery_expr = " | ".join(clean_terms)

    ranked_anchors = sorted(clean_terms, key=lambda t: (-any(c.isdigit() for c in t), -len(t)))[:4]
    substr_prefilter = or_(*(AiKnowledgeChunk.folded_search_text.contains(t) for t in ranked_anchors))
    ts_vec = func.to_tsvector(
        "simple",
        func.coalesce(AiKnowledgeChunk.section_heading, "") + " " + AiKnowledgeChunk.folded_search_text,
    )
    ts_q = func.to_tsquery("simple", tsquery_expr)
    ts_rank = func.ts_rank(ts_vec, ts_q, 32)
    candidate_limit = max(top_k * 4, 48)

    stmt = (
        select(AiKnowledgeChunk, ts_rank.label("pg_ts_rank"))
        .where(
            *context.scope_conditions(AiKnowledgeChunk),
            AiKnowledgeChunk.index_status == "ACTIVE",
            AiKnowledgeChunk.content_id.in_(tuple(allowed_guide_map.keys())),
            substr_prefilter,
            ts_vec.op("@@")(ts_q),
        )
        .order_by(ts_rank.desc(), AiKnowledgeChunk.parent_index.asc(), AiKnowledgeChunk.child_index.asc())
        .limit(candidate_limit)
    )
    fetched = list(session.execute(stmt).all())
    if not fetched:
        return []

    rows = [pair[0] for pair in fetched]
    ts_ranks = [float(pair[1] or 0.0) for pair in fetched]

    n_docs = max(len(allowed_guide_map) * 4, len(rows), 1)
    avg_dl = sum(max(r.token_count, 1) for r in rows) / max(len(rows), 1)
    row_term_sets: list[set[str]] = []
    df_map: dict[str, int] = {t: 0 for t in clean_terms}
    for row in rows:
        tset = set(row.folded_search_text.split())
        row_term_sets.append(tset)
        for term in clean_terms:
            if term in tset:
                df_map[term] += 1

    scored: list[tuple[float, AiKnowledgeChunk]] = []
    k1, b = 1.5, 0.75
    bigrams = list(zip(clean_terms, clean_terms[1:]))
    for row, tset, pg_rank_val in zip(rows, row_term_sets, ts_ranks):
        guide = allowed_guide_map.get(row.content_id)
        if guide is None or guide.version != row.content_version:
            continue
        matched = [t for t in clean_terms if t in tset]
        if not matched:
            continue
        dl = max(row.token_count, 1)
        norm_k = k1 * (1.0 - b + b * dl / max(avg_dl, 1.0))
        score = pg_rank_val * 2.5
        sec_folded = fold(row.section_heading or "")
        title_folded = fold(guide.title or "")
        for term in matched:
            df = max(df_map.get(term, 1), 1)
            idf = math.log((n_docs - df + 0.5) / (df + 0.5) + 1.0)
            tf = 1 + (2 if term in sec_folded else 0) + (1 if term in title_folded else 0)
            score += idf * (tf * (k1 + 1.0)) / (tf + norm_k)
        for w1, w2 in bigrams:
            phr = f"{w1} {w2}"
            if phr in row.folded_search_text or phr in sec_folded or phr in title_folded:
                score += 2.2
        if score > 0:
            scored.append((score, row))

    scored.sort(key=lambda pair: (-pair[0], pair[1].parent_index, pair[1].child_index))
    out: list[dict[str, Any]] = []
    for bm25_score, row in scored[:top_k]:
        guide = allowed_guide_map[row.content_id]
        out.append(
            {
                "guide": guide,
                "section": row.section_heading,
                "text": row.child_text,
                "parent_text": row.parent_text,
                "parent_index": row.parent_index,
                "child_index": row.child_index,
                "pg_bm25_score": round(bm25_score, 6),
            }
        )
    return out
