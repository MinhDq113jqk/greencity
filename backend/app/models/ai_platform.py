from datetime import datetime
from uuid import UUID

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, JSON, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, IdentityTimestampMixin
from app.models.resident_portal import PortalScope, portal_scope

AI_DEPARTMENTS = (
    "MANAGEMENT",
    "CSKH",
    "FINANCE",
    "TECHNICAL",
    "SECURITY",
    "CLEANING",
    "COMMERCIAL",
    "LEGAL",
)

AI_AGENT_CODES = (
    "RESIDENT_AGENT",
    "CUSTOMER_SERVICE_AGENT",
    "FINANCE_AGENT",
    "TECHNICAL_AGENT",
    "SECURITY_AGENT",
    "COMMERCIAL_AGENT",
    "EXECUTIVE_AGENT",
    "KNOWLEDGE_RAG",
)


class AiKnowledgeChunk(IdentityTimestampMixin, PortalScope, Base):
    __tablename__ = "ai_knowledge_chunks"
    __table_args__ = portal_scope(__tablename__) + (
        UniqueConstraint(
            "content_id",
            "content_version",
            "parent_index",
            "child_index",
            name="uq_ai_knowledge_chunks_pos",
        ),
        CheckConstraint("content_version > 0", name="ai_knowledge_chunks_content_version"),
        CheckConstraint("parent_index >= 0 AND child_index >= 0", name="ai_knowledge_chunks_indices"),
        CheckConstraint("token_count >= 1", name="ai_knowledge_chunks_tokens"),
        CheckConstraint(
            "department IN ('MANAGEMENT','CSKH','FINANCE','TECHNICAL','SECURITY','CLEANING','COMMERCIAL','LEGAL')",
            name="ai_knowledge_chunks_department",
        ),
        CheckConstraint(
            "index_status IN ('ACTIVE','SUPERSEDED','REVOKED')",
            name="ai_knowledge_chunks_status",
        ),
        Index("ix_ai_knowledge_chunks_active", "tenant_id", "site_id", "index_status", "department"),
        Index("ix_ai_knowledge_chunks_content", "content_id", "index_status"),
    )

    content_id: Mapped[UUID] = mapped_column(
        ForeignKey("greencity.portal_content.id", ondelete="CASCADE"),
        nullable=False,
    )
    content_version: Mapped[int] = mapped_column(Integer, nullable=False)
    doc_code: Mapped[str | None] = mapped_column(String(80), nullable=True)
    department: Mapped[str] = mapped_column(String(32), nullable=False, default="MANAGEMENT", server_default="MANAGEMENT")
    domain_group: Mapped[str | None] = mapped_column(String(80), nullable=True)
    parent_index: Mapped[int] = mapped_column(Integer, nullable=False)
    child_index: Mapped[int] = mapped_column(Integer, nullable=False)
    section_heading: Mapped[str | None] = mapped_column(String(240), nullable=True)
    parent_text: Mapped[str] = mapped_column(Text, nullable=False)
    child_text: Mapped[str] = mapped_column(Text, nullable=False)
    folded_search_text: Mapped[str] = mapped_column(Text, nullable=False)
    token_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    allowed_roles: Mapped[list] = mapped_column(JSON, nullable=False, default=list, server_default=text("'[]'::json"))
    vector_point_id: Mapped[str] = mapped_column(String(64), nullable=False)
    index_status: Mapped[str] = mapped_column(String(24), nullable=False, default="ACTIVE", server_default="ACTIVE")
    embedding_model: Mapped[str] = mapped_column(String(80), nullable=False, default="bge-m3", server_default="bge-m3")


class AiUnansweredQuestion(IdentityTimestampMixin, PortalScope, Base):
    __tablename__ = "ai_unanswered_questions"
    __table_args__ = portal_scope(__tablename__) + (
        UniqueConstraint(
            "tenant_id",
            "site_id",
            "question_fingerprint",
            name="uq_ai_unanswered_fingerprint",
        ),
        CheckConstraint("length(question_fingerprint) = 64", name="ai_unanswered_fingerprint_len"),
        CheckConstraint("occurrence_count >= 1", name="ai_unanswered_occurrence_count"),
        CheckConstraint(
            "department_hint IN ('MANAGEMENT','CSKH','FINANCE','TECHNICAL','SECURITY','CLEANING','COMMERCIAL','LEGAL')",
            name="ai_unanswered_department_hint",
        ),
        CheckConstraint(
            "status IN ('OPEN','RESOLVED','IGNORED')",
            name="ai_unanswered_status",
        ),
        Index("ix_ai_unanswered_queue", "tenant_id", "site_id", "status", "occurrence_count"),
    )

    question_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    masked_question: Mapped[str] = mapped_column(String(500), nullable=False)
    department_hint: Mapped[str] = mapped_column(String(32), nullable=False, default="CSKH", server_default="CSKH")
    actor_role: Mapped[str] = mapped_column(String(32), nullable=False)
    occurrence_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    last_asked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="OPEN", server_default="OPEN")
    resolved_content_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("greencity.portal_content.id", ondelete="SET NULL"),
        nullable=True,
    )


class AiConversationMemory(IdentityTimestampMixin, PortalScope, Base):
    __tablename__ = "ai_conversation_memories"
    __table_args__ = portal_scope(__tablename__) + (
        UniqueConstraint(
            "tenant_id",
            "site_id",
            "account_id",
            "memory_type",
            "memory_key",
            name="uq_ai_conv_memories_key",
        ),
        CheckConstraint(
            "memory_type IN ('SHORT_TERM','LONG_TERM','CONTEXTUAL')",
            name="ai_conv_memories_type",
        ),
        Index("ix_ai_conv_memories_account", "tenant_id", "site_id", "account_id", "memory_type"),
    )

    memory_type: Mapped[str] = mapped_column(String(20), nullable=False)
    memory_key: Mapped[str] = mapped_column(String(80), nullable=False)
    memory_value: Mapped[str] = mapped_column(String(1000), nullable=False)
    metadata_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict, server_default=text("'{}'::json"))
    conversation_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("greencity.assistant_conversations.id", ondelete="CASCADE"),
        nullable=True,
    )
    user_consented: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AiEvaluationRun(IdentityTimestampMixin, PortalScope, Base):
    __tablename__ = "ai_evaluation_runs"
    __table_args__ = portal_scope(__tablename__) + (
        CheckConstraint(
            "run_kind IN ('BENCHMARK_1000','CUSTOM','LIVE_TELEMETRY')",
            name="ai_evaluation_runs_kind",
        ),
        CheckConstraint("total_questions >= 1", name="ai_evaluation_runs_total"),
        CheckConstraint(
            "hit_at_5_bps BETWEEN 0 AND 10000 AND answer_accuracy_bps BETWEEN 0 AND 10000 "
            "AND citation_accuracy_bps BETWEEN 0 AND 10000 AND abstention_accuracy_bps BETWEEN 0 AND 10000",
            name="ai_evaluation_runs_bps",
        ),
        CheckConstraint(
            "unauthorized_leak_count >= 0 AND ttft_p95_ms >= 0 AND completion_p95_ms >= 0",
            name="ai_evaluation_runs_nonneg",
        ),
        Index("ix_ai_evaluation_runs_created", "tenant_id", "site_id", "created_at"),
    )

    run_kind: Mapped[str] = mapped_column(String(24), nullable=False, default="BENCHMARK_1000", server_default="BENCHMARK_1000")
    total_questions: Mapped[int] = mapped_column(Integer, nullable=False)
    hit_at_5_bps: Mapped[int] = mapped_column(Integer, nullable=False)
    answer_accuracy_bps: Mapped[int] = mapped_column(Integer, nullable=False)
    citation_accuracy_bps: Mapped[int] = mapped_column(Integer, nullable=False)
    abstention_accuracy_bps: Mapped[int] = mapped_column(Integer, nullable=False)
    unauthorized_leak_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    ttft_p95_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    completion_p95_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    passed_all_targets: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    breakdown_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict, server_default=text("'{}'::json"))


class AiTelemetryEvent(IdentityTimestampMixin, PortalScope, Base):
    __tablename__ = "ai_telemetry_events"
    __table_args__ = portal_scope(__tablename__) + (
        CheckConstraint(
            "agent_code IN ('RESIDENT_AGENT','CUSTOMER_SERVICE_AGENT','FINANCE_AGENT','TECHNICAL_AGENT','SECURITY_AGENT','COMMERCIAL_AGENT','EXECUTIVE_AGENT','KNOWLEDGE_RAG')",
            name="ai_telemetry_events_agent",
        ),
        CheckConstraint("ttft_ms >= 0 AND total_latency_ms >= 0", name="ai_telemetry_events_latency"),
        Index("ix_ai_telemetry_events_created", "tenant_id", "site_id", "created_at"),
    )

    agent_code: Mapped[str] = mapped_column(String(40), nullable=False)
    retrieval_strategy: Mapped[str] = mapped_column(String(48), nullable=False)
    ttft_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    total_latency_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    citation_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    abstained: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    rbac_rechecked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
