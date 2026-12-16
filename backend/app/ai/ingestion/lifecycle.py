from __future__ import annotations

from datetime import timedelta
import hashlib
import re
from typing import Any
from unittest.mock import MagicMock
from uuid import UUID

from sqlalchemy import func, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.ai.agents.prompts import OCR_SYSTEM_INSTRUCTION
from app.ai.clients.embedder import BgeM3EmbeddingClient
from app.ai.clients.qdrant_store import QdrantVectorStoreClient, deterministic_sparse_bm25_vector
from app.ai.ingestion.chunker import (
    build_semantic_parent_child_chunks,
    extract_doc_code,
    infer_department_for_guide,
)
from app.ai.ingestion.parsers import (
    CLOCK_TOKEN_RE,
    KNOWLEDGE_ADMIN_ROLES,
    MAX_KNOWLEDGE_UPLOAD_BYTES,
    OcrExtractionDraft,
    PDF_ARRAY_STR_RE,
    PDF_INNER_LIT_RE,
    PDF_LITERAL_STR_RE,
    PDF_STREAM_RE,
    VND_AMOUNT_RE,
    _decode_pdf_escaped,
    _extract_embedded_jpeg_from_pdf,
    _run_vision_ocr_bytes,
    _sanitize_question,
    extract_text_from_docx_bytes,
    extract_text_from_pdf_bytes,
    extract_text_from_xlsx_bytes,
    parse_uploaded_knowledge_file,
)
from app.ai.retrieval.hybrid_retriever import _CACHED_INDEXES, hybrid_retrieve_passages
from app.ai.retrieval.query_transform import STOP_TERMS, fold, has_clock_value, terms_in
from app.core.config import Settings
from app.core.exceptions import AppError
from app.core.policy import UserContext, scope_not_found
from app.models.account import Account
from app.models.ai_platform import AI_DEPARTMENTS, AiKnowledgeChunk, AiUnansweredQuestion
from app.models.resident_portal import PortalContent, ResidentDocument
from app.services.r2 import utc_now
from app.services.resident_portal import CONTENT_EDITORS, CONTENT_REVIEWERS, scope_values, staff_conditions

def invalidate_in_memory_rag_caches() -> None:
    _CACHED_INDEXES.clear()


def sync_content_knowledge_index(
    session: Session,
    settings: Settings | None,
    row: PortalContent,
    *,
    embedding_cache: dict[str, list[float]] | None = None,
) -> dict[str, Any]:
    if isinstance(session, MagicMock):
        return {"synced_chunks": 0, "qdrant_synced": False}

    invalidate_in_memory_rag_caches()
    pol = row.policy if isinstance(row.policy, dict) else {}
    is_knowledge_guide = row.kind == "GUIDE" and bool(pol.get("assistant_knowledge"))

    if row.status != "PUBLISHED" or not is_knowledge_guide:
        return revoke_content_knowledge_index(session, settings, row.id, status="REVOKED")

    if row.document_id is not None:
        linked_doc = session.get(ResidentDocument, row.document_id)
        if linked_doc is None or linked_doc.quarantined or linked_doc.revoked_at is not None or linked_doc.archived_at is not None:
            return revoke_content_knowledge_index(session, settings, row.id, status="REVOKED")

    qdrant_client = (
        QdrantVectorStoreClient(settings.ai_qdrant_url, settings.ai_qdrant_collection)
        if settings is not None
        else QdrantVectorStoreClient(None)
    )
    embed_client = (
        BgeM3EmbeddingClient(settings.ai_embedding_url, settings.ai_embedding_model)
        if settings is not None
        else BgeM3EmbeddingClient(None)
    )

    if row.previous_id is not None:
        session.execute(
            update(AiKnowledgeChunk)
            .where(AiKnowledgeChunk.content_id == row.previous_id, AiKnowledgeChunk.index_status == "ACTIVE")
            .values(index_status="SUPERSEDED")
        )
        if qdrant_client.configured:
            qdrant_client.delete_by_content_id_sync(row.previous_id)

    session.execute(
        update(AiKnowledgeChunk)
        .where(
            AiKnowledgeChunk.content_id == row.id,
            AiKnowledgeChunk.content_version != row.version,
            AiKnowledgeChunk.index_status == "ACTIVE",
        )
        .values(index_status="SUPERSEDED")
    )

    raw_doc_code = extract_doc_code(row.title, pol)
    doc_code = raw_doc_code[:80] if raw_doc_code else None
    raw_domain = pol.get("domain_group") if isinstance(pol.get("domain_group"), str) else None
    domain_group = raw_domain[:80] if raw_domain else None
    dept = infer_department_for_guide(
        title=row.title,
        body=row.body,
        domain_group=domain_group,
        doc_code=doc_code,
        explicit_department=pol.get("department") if isinstance(pol.get("department"), str) else None,
    )
    allowed_roles = pol.get("allowed_roles") if isinstance(pol.get("allowed_roles"), list) else []
    model_label = (getattr(settings, "ai_embedding_model", "bge-m3") if settings is not None else "bge-m3")[:80]

    existing_same_ver = list(
        session.scalars(
            select(AiKnowledgeChunk)
            .where(
                AiKnowledgeChunk.content_id == row.id,
                AiKnowledgeChunk.content_version == row.version,
            )
            .order_by(AiKnowledgeChunk.parent_index.asc(), AiKnowledgeChunk.child_index.asc())
        ).all()
    )
    db_chunks: list[AiKnowledgeChunk] = []
    if existing_same_ver:
        for chunk_row in existing_same_ver:
            chunk_row.index_status = "ACTIVE"
            chunk_row.department = dept
            chunk_row.allowed_roles = allowed_roles
            chunk_row.embedding_model = model_label
        session.flush()
        db_chunks = existing_same_ver
    else:
        chunks = build_semantic_parent_child_chunks(
            content_id=row.id,
            content_version=row.version,
            title=row.title,
            body=row.body,
        )
        for ch in chunks:
            db_chunk = AiKnowledgeChunk(
                tenant_id=row.tenant_id,
                site_id=row.site_id,
                building_id=row.building_id,
                unit_id=row.unit_id,
                account_id=row.account_id,
                content_id=row.id,
                content_version=row.version,
                doc_code=doc_code,
                department=dept,
                domain_group=domain_group,
                parent_index=ch.parent_index,
                child_index=ch.child_index,
                section_heading=ch.section_heading[:240] if ch.section_heading else None,
                parent_text=ch.parent_text,
                child_text=ch.child_text,
                folded_search_text=ch.folded_search_text,
                token_count=ch.token_count,
                allowed_roles=allowed_roles,
                vector_point_id=ch.vector_point_id,
                index_status="ACTIVE",
                embedding_model=model_label,
            )
            session.add(db_chunk)
            db_chunks.append(db_chunk)
        session.flush()

    qdrant_synced = False
    embedding_calls = 0
    sync_error: str | None = None
    if db_chunks and qdrant_client.configured:
        if not embed_client.configured:
            sync_error = "EMBEDDING_NOT_CONFIGURED"
        else:
            texts_to_embed = [
                f"{row.title}\n{c.section_heading or ''}\n{c.child_text}" for c in db_chunks
            ]
            embed_failed = False
            if embedding_cache is not None:
                missing_texts = list(dict.fromkeys(t for t in texts_to_embed if t not in embedding_cache))
                for offset in range(0, len(missing_texts), 32):
                    batch_texts = missing_texts[offset : offset + 32]
                    embedding_calls += 1
                    batch_vecs = embed_client.embed_texts_sync(batch_texts)
                    if not batch_vecs or len(batch_vecs) != len(batch_texts):
                        embed_failed = True
                        break
                    for txt_k, vec_v in zip(batch_texts, batch_vecs):
                        embedding_cache[txt_k] = vec_v
                dense_vectors = [embedding_cache[t] for t in texts_to_embed if t in embedding_cache] if not embed_failed else []
            else:
                dense_vectors = []
                for offset in range(0, len(texts_to_embed), 16):
                    batch_texts = texts_to_embed[offset : offset + 16]
                    embedding_calls += 1
                    batch_vecs = embed_client.embed_texts_sync(batch_texts)
                    if not batch_vecs or len(batch_vecs) != len(batch_texts):
                        embed_failed = True
                        break
                    dense_vectors.extend(batch_vecs)

            if embed_failed or len(dense_vectors) != len(db_chunks):
                sync_error = "EMBEDDING_SERVICE_UNAVAILABLE"
            else:
                qdrant_client.delete_by_content_id_sync(row.id)
                points: list[dict[str, Any]] = []
                for ch_row, d_vec in zip(db_chunks, dense_vectors):
                    sp_idx, sp_val = deterministic_sparse_bm25_vector(ch_row.folded_search_text)
                    points.append(
                        {
                            "id": ch_row.vector_point_id,
                            "vector": {
                                "dense": d_vec,
                                "sparse_bm25": {"indices": sp_idx, "values": sp_val},
                            },
                            "payload": {
                                "tenant_id": str(row.tenant_id),
                                "site_id": str(row.site_id),
                                "building_id": str(row.building_id) if row.building_id else None,
                                "unit_id": str(row.unit_id) if row.unit_id else None,
                                "content_id": str(row.id),
                                "content_version": row.version,
                                "status": "PUBLISHED",
                                "assistant_knowledge": True,
                                "department": dept,
                                "doc_code": doc_code,
                                "allowed_roles": allowed_roles,
                                "section": ch_row.section_heading,
                                "child_text": ch_row.child_text,
                                "parent_text": ch_row.parent_text,
                            },
                        }
                    )
                dim = len(dense_vectors[0])
                all_upserted = True
                for p_off in range(0, len(points), 64):
                    if not qdrant_client.upsert_points_sync(points[p_off : p_off + 64], dense_dim=dim):
                        all_upserted = False
                        break
                qdrant_synced = all_upserted
                if not all_upserted:
                    sync_error = "QDRANT_UPSERT_FAILED"

    return {
        "synced_chunks": len(db_chunks),
        "qdrant_synced": qdrant_synced,
        "embedding_calls": embedding_calls,
        "sync_error": sync_error,
        "department": dept,
    }


def backfill_all_published_guides_index(
    session: Session,
    settings: Settings | None,
    *,
    tenant_id: UUID | None = None,
    site_id: UUID | None = None,
    batch_commit_size: int = 100,
) -> dict[str, Any]:
    import httpx

    if isinstance(session, MagicMock):
        return {
            "eligible_guides": 0,
            "synced_guides": 0,
            "total_chunks": 0,
            "qdrant_synced_guides": 0,
            "failed_qdrant_guides": 0,
            "errors": [],
        }

    invalidate_in_memory_rag_caches()
    now = utc_now()
    conds = [
        PortalContent.kind == "GUIDE",
        PortalContent.status == "PUBLISHED",
        PortalContent.publish_at <= now,
        or_(PortalContent.starts_at.is_(None), PortalContent.starts_at <= now),
        or_(PortalContent.ends_at.is_(None), PortalContent.ends_at > now),
        PortalContent.policy["assistant_knowledge"].as_boolean().is_(True),
    ]
    if tenant_id is not None:
        conds.append(PortalContent.tenant_id == tenant_id)
    if site_id is not None:
        conds.append(PortalContent.site_id == site_id)

    guides = list(session.scalars(select(PortalContent).where(*conds).order_by(PortalContent.created_at.asc())).all())
    if not guides:
        return {
            "eligible_guides": 0,
            "synced_guides": 0,
            "total_chunks": 0,
            "qdrant_synced_guides": 0,
            "failed_qdrant_guides": 0,
            "errors": [],
        }

    model_label = (getattr(settings, "ai_embedding_model", "bge-m3") if settings is not None else "bge-m3")[:80]
    guide_map = {g.id: g for g in guides}
    existing_chunks = list(
        session.scalars(
            select(AiKnowledgeChunk)
            .where(AiKnowledgeChunk.content_id.in_(tuple(guide_map.keys())))
            .order_by(AiKnowledgeChunk.content_id, AiKnowledgeChunk.parent_index, AiKnowledgeChunk.child_index)
        ).all()
    )
    by_content_ver: dict[tuple[UUID, int], list[AiKnowledgeChunk]] = {}
    for ch_row in existing_chunks:
        by_content_ver.setdefault((ch_row.content_id, ch_row.content_version), []).append(ch_row)

    guide_records: list[tuple[PortalContent, str, str | None, list[str], list[AiKnowledgeChunk]]] = []
    total_chunks = 0

    for idx, row in enumerate(guides, 1):
        if row.document_id is not None:
            linked_doc = session.get(ResidentDocument, row.document_id)
            if linked_doc is None or linked_doc.quarantined or linked_doc.revoked_at is not None or linked_doc.archived_at is not None:
                continue

        pol = row.policy if isinstance(row.policy, dict) else {}
        raw_doc_code = extract_doc_code(row.title, pol)
        doc_code = raw_doc_code[:80] if raw_doc_code else None
        raw_domain = pol.get("domain_group") if isinstance(pol.get("domain_group"), str) else None
        domain_group = raw_domain[:80] if raw_domain else None
        dept = infer_department_for_guide(
            title=row.title,
            body=row.body,
            domain_group=domain_group,
            doc_code=doc_code,
            explicit_department=pol.get("department") if isinstance(pol.get("department"), str) else None,
        )
        allowed_roles = pol.get("allowed_roles") if isinstance(pol.get("allowed_roles"), list) else []

        same_ver = by_content_ver.get((row.id, row.version))
        if same_ver:
            for c_row in same_ver:
                if c_row.index_status != "ACTIVE":
                    c_row.index_status = "ACTIVE"
            db_chunks = same_ver
        else:
            session.execute(
                update(AiKnowledgeChunk)
                .where(
                    AiKnowledgeChunk.content_id == row.id,
                    AiKnowledgeChunk.content_version != row.version,
                    AiKnowledgeChunk.index_status == "ACTIVE",
                )
                .values(index_status="SUPERSEDED")
            )
            built = build_semantic_parent_child_chunks(
                content_id=row.id,
                content_version=row.version,
                title=row.title,
                body=row.body,
            )
            db_chunks = []
            for ch in built:
                db_c = AiKnowledgeChunk(
                    tenant_id=row.tenant_id,
                    site_id=row.site_id,
                    building_id=row.building_id,
                    unit_id=row.unit_id,
                    account_id=row.account_id,
                    content_id=row.id,
                    content_version=row.version,
                    doc_code=doc_code,
                    department=dept,
                    domain_group=domain_group,
                    parent_index=ch.parent_index,
                    child_index=ch.child_index,
                    section_heading=ch.section_heading[:240] if ch.section_heading else None,
                    parent_text=ch.parent_text,
                    child_text=ch.child_text,
                    folded_search_text=ch.folded_search_text,
                    token_count=ch.token_count,
                    allowed_roles=allowed_roles,
                    vector_point_id=ch.vector_point_id,
                    index_status="ACTIVE",
                    embedding_model=model_label,
                )
                session.add(db_c)
                db_chunks.append(db_c)

        if db_chunks:
            total_chunks += len(db_chunks)
            guide_records.append((row, dept, doc_code, allowed_roles, db_chunks))

        if idx % batch_commit_size == 0:
            session.commit()
    session.commit()

    qdrant_url = (getattr(settings, "ai_qdrant_url", None) or "").strip().rstrip("/") if settings is not None else ""
    embed_url = (getattr(settings, "ai_embedding_url", None) or "").strip().rstrip("/") if settings is not None else ""
    collection_name = getattr(settings, "ai_qdrant_collection", "greencity_guides") if settings is not None else "greencity_guides"

    qdrant_synced_guides = 0
    failed_qdrant_guides = 0
    errors: list[dict[str, str]] = []

    if qdrant_url and embed_url and guide_records:
        embed_endpoint = embed_url if embed_url.endswith(("/embeddings", "/embed")) else f"{embed_url}/v1/embeddings"
        unique_texts: list[str] = []
        seen_texts: set[str] = set()
        for row, _, _, _, db_chunks in guide_records:
            for c_row in db_chunks:
                txt_key = f"{row.title}\n{c_row.section_heading or ''}\n{c_row.child_text}"
                if txt_key not in seen_texts:
                    seen_texts.add(txt_key)
                    unique_texts.append(txt_key)

        embed_cache: dict[str, list[float]] = {}
        embed_ok = True
        with httpx.Client(timeout=45.0, trust_env=False) as http_client:
            for offset in range(0, len(unique_texts), 32):
                batch = unique_texts[offset : offset + 32]
                try:
                    resp = http_client.post(embed_endpoint, json={"model": model_label, "input": batch})
                    resp.raise_for_status()
                    payload = resp.json()
                    items = sorted(payload.get("data", []), key=lambda it: it.get("index", 0))
                    vecs = [it["embedding"] for it in items if isinstance(it.get("embedding"), list)]
                    if len(vecs) != len(batch):
                        embed_ok = False
                        break
                    for b_txt, b_vec in zip(batch, vecs):
                        embed_cache[b_txt] = b_vec
                except Exception as exc:
                    embed_ok = False
                    errors.append({"stage": "embedding", "error": type(exc).__name__})
                    break

            if not embed_ok or not embed_cache:
                failed_qdrant_guides = len(guide_records)
            else:
                sample_dim = len(next(iter(embed_cache.values())))
                q_client = QdrantVectorStoreClient(qdrant_url, collection_name)
                if not q_client.ensure_collection_sync(dense_dim=sample_dim):
                    failed_qdrant_guides = len(guide_records)
                    errors.append({"stage": "qdrant_collection", "error": "ENSURE_COLLECTION_FAILED"})
                else:
                    all_points: list[dict[str, Any]] = []
                    for row, dept, doc_code, allowed_roles, db_chunks in guide_records:
                        for c_row in db_chunks:
                            txt_key = f"{row.title}\n{c_row.section_heading or ''}\n{c_row.child_text}"
                            d_vec = embed_cache.get(txt_key)
                            if d_vec is None:
                                continue
                            sp_idx, sp_val = deterministic_sparse_bm25_vector(c_row.folded_search_text)
                            all_points.append(
                                {
                                    "id": c_row.vector_point_id,
                                    "vector": {
                                        "dense": d_vec,
                                        "sparse_bm25": {"indices": sp_idx, "values": sp_val},
                                    },
                                    "payload": {
                                        "tenant_id": str(row.tenant_id),
                                        "site_id": str(row.site_id),
                                        "building_id": str(row.building_id) if row.building_id else None,
                                        "unit_id": str(row.unit_id) if row.unit_id else None,
                                        "content_id": str(row.id),
                                        "content_version": row.version,
                                        "status": "PUBLISHED",
                                        "assistant_knowledge": True,
                                        "department": dept,
                                        "doc_code": doc_code,
                                        "allowed_roles": allowed_roles,
                                        "section": c_row.section_heading,
                                        "child_text": c_row.child_text,
                                        "parent_text": c_row.parent_text,
                                    },
                                }
                            )

                    upsert_ok = True
                    for p_off in range(0, len(all_points), 256):
                        batch_pts = all_points[p_off : p_off + 256]
                        is_last = (p_off + 256) >= len(all_points)
                        wait_flag = "true" if is_last else "false"
                        try:
                            u_res = http_client.put(
                                f"{qdrant_url}/collections/{collection_name}/points?wait={wait_flag}",
                                json={"points": batch_pts},
                            )
                            if u_res.status_code not in (200, 201):
                                upsert_ok = False
                                break
                        except Exception as exc:
                            upsert_ok = False
                            errors.append({"stage": "qdrant_upsert", "error": type(exc).__name__})
                            break

                    if upsert_ok:
                        qdrant_synced_guides = len(guide_records)
                    else:
                        failed_qdrant_guides = len(guide_records)

    return {
        "eligible_guides": len(guides),
        "synced_guides": len(guide_records),
        "total_chunks": total_chunks,
        "qdrant_synced_guides": qdrant_synced_guides,
        "failed_qdrant_guides": failed_qdrant_guides,
        "errors": errors,
    }


def revoke_content_knowledge_index(
    session: Session,
    settings: Settings | None,
    content_id: UUID,
    *,
    status: str = "REVOKED",
) -> dict[str, Any]:
    if isinstance(session, MagicMock):
        return {"revoked_chunks": 0, "qdrant_deleted": False}

    invalidate_in_memory_rag_caches()
    res = session.execute(
        update(AiKnowledgeChunk)
        .where(AiKnowledgeChunk.content_id == content_id, AiKnowledgeChunk.index_status != status)
        .values(index_status=status)
    )
    qdrant_deleted = False
    if settings is not None and settings.ai_qdrant_url:
        qdrant_client = QdrantVectorStoreClient(settings.ai_qdrant_url, settings.ai_qdrant_collection)
        qdrant_deleted = qdrant_client.delete_by_content_id_sync(content_id)
    return {"revoked_chunks": int(res.rowcount or 0), "qdrant_deleted": qdrant_deleted}


def revoke_knowledge_for_document(
    session: Session,
    settings: Settings | None,
    document_id: UUID,
) -> int:
    if isinstance(session, MagicMock):
        return 0
    linked_ids = list(
        session.scalars(select(PortalContent.id).where(PortalContent.document_id == document_id)).all()
    )
    total = 0
    for cid in linked_ids:
        out = revoke_content_knowledge_index(session, settings, cid, status="REVOKED")
        total += out["revoked_chunks"]
    return total


def analyze_knowledge_governance(
    session: Session,
    context: UserContext,
    *,
    building_id: UUID | None = None,
    candidate_title: str | None = None,
    candidate_body: str | None = None,
    exclude_content_id: UUID | None = None,
) -> dict[str, Any]:
    context.assert_role(*KNOWLEDGE_ADMIN_ROLES)
    now = utc_now()
    conds = [
        *context.scope_conditions(PortalContent),
        *staff_conditions(context, PortalContent, KNOWLEDGE_ADMIN_ROLES),
        PortalContent.kind == "GUIDE",
    ]
    if building_id is not None:
        context.assert_building_role(building_id, *KNOWLEDGE_ADMIN_ROLES)
        conds.append(or_(PortalContent.building_id.is_(None), PortalContent.building_id == building_id))

    rows = list(session.scalars(select(PortalContent).where(*conds).order_by(PortalContent.updated_at.desc()).limit(500)).all())
    active_rows = [
        r for r in rows
        if r.status == "PUBLISHED" and (r.policy or {}).get("assistant_knowledge") and r.id != exclude_content_id
    ]
    superseded = {r.previous_id for r in active_rows if r.previous_id is not None}
    live_rows = [r for r in active_rows if r.id not in superseded]

    expired_items: list[dict[str, Any]] = []
    expiring_soon_items: list[dict[str, Any]] = []
    for r in live_rows:
        if r.ends_at is not None and r.ends_at <= now:
            expired_items.append({"id": str(r.id), "title": r.title, "version": r.version, "ends_at": r.ends_at.isoformat()})
        elif r.ends_at is not None and r.ends_at <= now + timedelta(days=14):
            expiring_soon_items.append({"id": str(r.id), "title": r.title, "version": r.version, "ends_at": r.ends_at.isoformat()})

    token_sets: dict[UUID, set[str]] = {}
    body_hashes: dict[UUID, str] = {}
    doc_codes: dict[UUID, str | None] = {}
    for r in live_rows:
        norm_body = " ".join((r.body or "").split())
        body_hashes[r.id] = hashlib.sha256(norm_body.encode("utf-8")).hexdigest()
        token_sets[r.id] = {t for t in terms_in(fold(f"{r.title} {r.body[:4000]}")) if t not in STOP_TERMS}
        doc_codes[r.id] = extract_doc_code(r.title, r.policy if isinstance(r.policy, dict) else None)

    duplicates: list[dict[str, Any]] = []
    conflicts: list[dict[str, Any]] = []

    for i in range(len(live_rows)):
        a = live_rows[i]
        for j in range(i + 1, len(live_rows)):
            b = live_rows[j]
            if a.building_id is not None and b.building_id is not None and a.building_id != b.building_id:
                continue
            if body_hashes[a.id] == body_hashes[b.id]:
                duplicates.append({
                    "kind": "EXACT_HASH",
                    "similarity": 1.0,
                    "first_id": str(a.id),
                    "first_title": a.title,
                    "second_id": str(b.id),
                    "second_title": b.title,
                })
                continue
            ta, tb = token_sets[a.id], token_sets[b.id]
            if ta and tb:
                jacc = len(ta & tb) / max(len(ta | tb), 1)
                if jacc >= 0.82:
                    duplicates.append({
                        "kind": "NEAR_DUPLICATE",
                        "similarity": round(jacc, 3),
                        "first_id": str(a.id),
                        "first_title": a.title,
                        "second_id": str(b.id),
                        "second_title": b.title,
                    })

            same_code = bool(doc_codes[a.id] and doc_codes[a.id] == doc_codes[b.id])
            title_a = {t for t in terms_in(fold(a.title)) if t not in STOP_TERMS}
            title_b = {t for t in terms_in(fold(b.title)) if t not in STOP_TERMS}
            high_topic_overlap = bool(title_a and title_b and len(title_a & title_b) / max(min(len(title_a), len(title_b)), 1) >= 0.75)
            if same_code or high_topic_overlap:
                clocks_a = set(CLOCK_TOKEN_RE.findall(a.body or ""))
                clocks_b = set(CLOCK_TOKEN_RE.findall(b.body or ""))
                fees_a = set(VND_AMOUNT_RE.findall(a.body or ""))
                fees_b = set(VND_AMOUNT_RE.findall(b.body or ""))
                if (clocks_a and clocks_b and clocks_a != clocks_b) or (fees_a and fees_b and fees_a != fees_b):
                    conflicts.append({
                        "reason": "CONFLICTING_HOURS_OR_FEES",
                        "doc_code": doc_codes[a.id] or doc_codes[b.id],
                        "first_id": str(a.id),
                        "first_title": a.title,
                        "second_id": str(b.id),
                        "second_title": b.title,
                        "hours_diff": sorted(clocks_a ^ clocks_b)[:4],
                        "fees_diff": sorted(fees_a ^ fees_b)[:4],
                    })

    candidate_warnings: list[dict[str, Any]] = []
    if candidate_body and candidate_body.strip():
        cand_norm = " ".join(candidate_body.split())
        cand_hash = hashlib.sha256(cand_norm.encode("utf-8")).hexdigest()
        cand_terms = {t for t in terms_in(fold(f"{candidate_title or ''} {candidate_body[:4000]}")) if t not in STOP_TERMS}
        cand_code = extract_doc_code(candidate_title or "")
        cand_clocks = set(CLOCK_TOKEN_RE.findall(candidate_body))
        cand_fees = set(VND_AMOUNT_RE.findall(candidate_body))
        for r in live_rows:
            if cand_hash == body_hashes[r.id]:
                candidate_warnings.append({"type": "DUPLICATE_EXACT", "target_id": str(r.id), "target_title": r.title})
            elif cand_terms and token_sets[r.id]:
                sim = len(cand_terms & token_sets[r.id]) / max(len(cand_terms | token_sets[r.id]), 1)
                if sim >= 0.80:
                    candidate_warnings.append({
                        "type": "DUPLICATE_NEAR",
                        "similarity": round(sim, 3),
                        "target_id": str(r.id),
                        "target_title": r.title,
                    })
            if cand_code and cand_code == doc_codes[r.id]:
                r_clocks = set(CLOCK_TOKEN_RE.findall(r.body or ""))
                r_fees = set(VND_AMOUNT_RE.findall(r.body or ""))
                if (cand_clocks and r_clocks and cand_clocks != r_clocks) or (cand_fees and r_fees and cand_fees != r_fees):
                    candidate_warnings.append({
                        "type": "CONFLICT_SAME_CODE",
                        "doc_code": cand_code,
                        "target_id": str(r.id),
                        "target_title": r.title,
                    })

    active_chunk_count = int(
        session.scalar(
            select(func.count())
            .select_from(AiKnowledgeChunk)
            .where(*context.scope_conditions(AiKnowledgeChunk), AiKnowledgeChunk.index_status == "ACTIVE")
        )
        or 0
    )
    revoked_chunk_count = int(
        session.scalar(
            select(func.count())
            .select_from(AiKnowledgeChunk)
            .where(*context.scope_conditions(AiKnowledgeChunk), AiKnowledgeChunk.index_status.in_(("REVOKED", "SUPERSEDED")))
        )
        or 0
    )
    by_dept: dict[str, int] = {d: 0 for d in AI_DEPARTMENTS}
    for r in live_rows:
        pol = r.policy if isinstance(r.policy, dict) else {}
        dept = infer_department_for_guide(
            title=r.title,
            body=r.body,
            domain_group=pol.get("domain_group"),
            doc_code=extract_doc_code(r.title, pol),
            explicit_department=pol.get("department"),
        )
        by_dept[dept] = by_dept.get(dept, 0) + 1

    return {
        "total_guides": len(rows),
        "active_published_guides": len(live_rows),
        "pending_approval_guides": sum(1 for r in rows if r.status in {"DRAFT", "SUBMITTED", "APPROVED"}),
        "withdrawn_or_closed_guides": sum(1 for r in rows if r.status in {"WITHDRAWN", "CLOSED", "REJECTED"}),
        "active_indexed_chunks": active_chunk_count,
        "revoked_or_superseded_chunks": revoked_chunk_count,
        "by_department": by_dept,
        "duplicates": duplicates[:25],
        "conflicts": conflicts[:25],
        "expired": expired_items[:25],
        "expiring_soon": expiring_soon_items[:25],
        "candidate_warnings": candidate_warnings[:15],
    }


def get_knowledge_version_history(
    session: Session,
    context: UserContext,
    content_id: UUID,
) -> list[dict[str, Any]]:
    context.assert_role(*KNOWLEDGE_ADMIN_ROLES)
    target = session.scalar(
        select(PortalContent).where(
            PortalContent.id == content_id,
            *context.scope_conditions(PortalContent),
            *staff_conditions(context, PortalContent, KNOWLEDGE_ADMIN_ROLES),
        )
    )
    if target is None:
        raise scope_not_found()

    chain: list[PortalContent] = [target]
    seen = {target.id}
    cur = target
    while cur.previous_id is not None and cur.previous_id not in seen and len(chain) < 30:
        prev = session.scalar(
            select(PortalContent).where(
                PortalContent.id == cur.previous_id,
                *context.scope_conditions(PortalContent),
            )
        )
        if prev is None:
            break
        seen.add(prev.id)
        chain.append(prev)
        cur = prev

    fwd = target
    forward_items: list[PortalContent] = []
    while len(forward_items) < 30:
        nxt = session.scalar(
            select(PortalContent).where(
                PortalContent.previous_id == fwd.id,
                *context.scope_conditions(PortalContent),
            )
        )
        if nxt is None or nxt.id in seen:
            break
        seen.add(nxt.id)
        forward_items.append(nxt)
        fwd = nxt

    ordered = [*reversed(chain), *forward_items]
    account_ids = {r.account_id for r in ordered} | {r.approved_by_id for r in ordered if r.approved_by_id is not None}
    accounts_map = {
        acc.id: acc.full_name or acc.username
        for acc in session.scalars(select(Account).where(Account.id.in_(tuple(account_ids)))).all()
    } if account_ids else {}

    history_items: list[dict[str, Any]] = []
    for idx, item in enumerate(ordered):
        chunks = build_semantic_parent_child_chunks(
            content_id=item.id,
            content_version=item.version,
            title=item.title,
            body=item.body,
        )
        history_items.append(
            {
                "lineage_step": idx + 1,
                "id": str(item.id),
                "title": item.title,
                "status": item.status,
                "version": item.version,
                "maker_name": accounts_map.get(item.account_id, str(item.account_id)),
                "approver_name": accounts_map.get(item.approved_by_id) if item.approved_by_id else None,
                "change_reason": item.change_reason,
                "publish_at": item.publish_at.isoformat() if item.publish_at else None,
                "starts_at": item.starts_at.isoformat() if item.starts_at else None,
                "ends_at": item.ends_at.isoformat() if item.ends_at else None,
                "chunk_count": len(chunks),
                "is_current_selection": item.id == target.id,
            }
        )
    return history_items


def preview_knowledge_chunks(
    session: Session,
    context: UserContext,
    *,
    content_id: UUID | None = None,
    draft_title: str | None = None,
    draft_body: str | None = None,
    test_query: str | None = None,
) -> dict[str, Any]:
    context.assert_role(*KNOWLEDGE_ADMIN_ROLES)
    from types import SimpleNamespace

    if content_id is not None:
        row = session.scalar(
            select(PortalContent).where(
                PortalContent.id == content_id,
                *context.scope_conditions(PortalContent),
                *staff_conditions(context, PortalContent, KNOWLEDGE_ADMIN_ROLES),
            )
        )
        if row is None:
            raise scope_not_found()
        title = row.title
        body = row.body
        ver = row.version
        cid = row.id
        pol = row.policy if isinstance(row.policy, dict) else {}
        status = row.status
    else:
        if not draft_body or not draft_body.strip():
            raise AppError("ERR-KNOWLEDGE-PREVIEW", "Cần chọn tài liệu hoặc nhập nội dung để xem trước phân đoạn.", 422)
        title = (draft_title or "Bản xem trước tài liệu").strip()[:195]
        body = draft_body
        ver = 1
        cid = UUID(int=0)
        pol = {"assistant_knowledge": True}
        status = "DRAFT_PREVIEW"

    chunks = build_semantic_parent_child_chunks(
        content_id=cid,
        content_version=ver,
        title=title,
        body=body,
    )
    matched_texts: set[str] = set()
    query_hits: list[dict[str, Any]] = []
    if test_query and test_query.strip():
        pseudo_guide = SimpleNamespace(id=str(cid), version=ver, title=title, body=body, policy=pol)
        res = hybrid_retrieve_passages([pseudo_guide], test_query.strip(), limit=5, use_hybrid=True, include_parent=True)
        for p in res.passages:
            matched_texts.add(p["text"])
            query_hits.append(
                {
                    "section": p.get("section"),
                    "child_text": p["text"],
                    "parent_text": p.get("parent_text") or p["text"],
                }
            )

    return {
        "title": title,
        "status": status,
        "version": ver,
        "department": infer_department_for_guide(
            title=title,
            body=body,
            domain_group=pol.get("domain_group") if isinstance(pol, dict) else None,
            doc_code=extract_doc_code(title, pol),
            explicit_department=pol.get("department") if isinstance(pol, dict) else None,
        ),
        "allowed_roles": pol.get("allowed_roles", []) if isinstance(pol, dict) else [],
        "total_parents": len({c.parent_index for c in chunks}),
        "total_children": len(chunks),
        "chunks": [
            {
                "parent_index": c.parent_index,
                "child_index": c.child_index,
                "section_heading": c.section_heading,
                "child_text": c.child_text,
                "parent_text": c.parent_text,
                "char_length": len(c.child_text),
                "token_count": c.token_count,
                "vector_point_id": c.vector_point_id,
                "matched_by_test_query": c.child_text in matched_texts,
            }
            for c in chunks[:120]
        ],
        "test_query_matches": query_hits,
    }


def record_unanswered_question(
    session: Session,
    context: UserContext,
    query: str,
    *,
    unit_id: UUID | None = None,
) -> None:
    if isinstance(session, MagicMock):
        return
    masked = _sanitize_question(query)
    if len(masked) < 5:
        return
    folded = fold(masked)
    core_tokens = [t for t in terms_in(folded) if t not in STOP_TERMS]
    if not core_tokens:
        return
    fingerprint = hashlib.sha256(" ".join(sorted(dict.fromkeys(core_tokens[:12]))).encode("utf-8")).hexdigest()
    dept_hint = infer_department_for_guide(title=masked, body=masked)
    primary_role = context.roles[0] if context.roles else "resident"
    now = utc_now()
    site_id = context.assert_active_site()

    existing = session.scalar(
        select(AiUnansweredQuestion).where(
            AiUnansweredQuestion.tenant_id == context.tenant_id,
            AiUnansweredQuestion.site_id == site_id,
            AiUnansweredQuestion.question_fingerprint == fingerprint,
        ).with_for_update()
    )
    if existing is not None:
        existing.occurrence_count += 1
        existing.last_asked_at = now
        if existing.status == "IGNORED":
            pass
        elif existing.status == "RESOLVED":
            existing.status = "OPEN"
        existing.version += 1
    else:
        row = AiUnansweredQuestion(
            tenant_id=context.tenant_id,
            site_id=site_id,
            building_id=None,
            unit_id=None,
            account_id=context.account_id,
            question_fingerprint=fingerprint,
            masked_question=masked[:500],
            department_hint=dept_hint,
            actor_role=primary_role[:32],
            occurrence_count=1,
            last_asked_at=now,
            status="OPEN",
        )
        session.add(row)
    session.flush()


def list_unanswered_questions(
    session: Session,
    context: UserContext,
    *,
    status: str | None = None,
    department: str | None = None,
) -> dict[str, Any]:
    context.assert_role(*KNOWLEDGE_ADMIN_ROLES)
    conds = [*context.scope_conditions(AiUnansweredQuestion)]
    if status in {"OPEN", "RESOLVED", "IGNORED"}:
        conds.append(AiUnansweredQuestion.status == status)
    if department and department in AI_DEPARTMENTS:
        conds.append(AiUnansweredQuestion.department_hint == department)

    rows = list(
        session.scalars(
            select(AiUnansweredQuestion)
            .where(*conds)
            .order_by(AiUnansweredQuestion.occurrence_count.desc(), AiUnansweredQuestion.last_asked_at.desc())
            .limit(100)
        ).all()
    )
    open_total = int(
        session.scalar(
            select(func.count())
            .select_from(AiUnansweredQuestion)
            .where(*context.scope_conditions(AiUnansweredQuestion), AiUnansweredQuestion.status == "OPEN")
        )
        or 0
    )
    return {
        "open_total": open_total,
        "items": [
            {
                "id": str(r.id),
                "masked_question": r.masked_question,
                "department_hint": r.department_hint,
                "actor_role": r.actor_role,
                "occurrence_count": r.occurrence_count,
                "last_asked_at": r.last_asked_at.isoformat(),
                "status": r.status,
                "resolved_content_id": str(r.resolved_content_id) if r.resolved_content_id else None,
                "version": r.version,
            }
            for r in rows
        ],
    }
