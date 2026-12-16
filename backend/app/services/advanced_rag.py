from __future__ import annotations

from app.ai.agents.prompts import QUERY_REWRITE_INSTRUCTION
from app.ai.clients.embedder import BgeM3EmbeddingClient, _SHARED_SYNC_HTTP_CLIENT
from app.ai.clients.qdrant_store import (
    QdrantVectorStoreClient,
    _probe_gpu_vram_status,
    _probe_tcp_loopback,
    deterministic_sparse_bm25_vector,
    probe_rag_infrastructure_status,
)
from app.ai.clients.reranker import BgeRerankerClient, rerank_candidates_cross_feature
from app.ai.guardrails.claim_verifier import (
    CITATION_TAG_RE,
    CitationVerificationReport,
    HIGH_STAKES_NORMATIVE_GROUPS,
    LIST_ENUM_MARKER_RE,
    NUMBER_FACT_RE,
    POLARITY_OPPOSITES,
    POLARITY_PATTERNS,
    RANGE_CLOCK_RE,
    REPLY_FRAMING_TERMS,
    SYSTEM_CONVERSATIONAL_PREFIX_RE,
    _extract_value_polarities,
    _normalize_num,
    extract_normalized_numbers,
    verify_citations_and_claims,
)
from app.ai.ingestion.chunker import (
    CLAUSE_HEADER_RE,
    DEPARTMENT_BY_DOMAIN_GROUP,
    DOC_CODE_EXTRACT_RE,
    SENTENCE_BOUNDARY_RE,
    SemanticChunkRecord,
    _semantic_sentence_groups,
    build_semantic_parent_child_chunks,
    extract_doc_code,
    infer_department_for_guide,
)
from app.ai.retrieval.pg_bm25 import search_postgresql_bm25_chunks
from app.ai.retrieval.query_transform import (
    RewrittenQuerySchema,
    rewrite_query_with_local_llm,
)
