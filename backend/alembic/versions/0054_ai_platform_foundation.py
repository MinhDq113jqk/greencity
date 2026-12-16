from alembic import op
import sqlalchemy as sa


revision = "0054"
down_revision = "0053"
branch_labels = None
depends_on = None

SCHEMA = "greencity"


def _portal_scope_columns():
    return [
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("site_id", sa.Uuid(), nullable=False),
        sa.Column("building_id", sa.Uuid(), nullable=True),
        sa.Column("unit_id", sa.Uuid(), nullable=True),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
    ]


def _portal_scope_constraints(table_name: str):
    return [
        sa.ForeignKeyConstraint(
            ["site_id", "tenant_id"],
            ["greencity.sites.id", "greencity.sites.tenant_id"],
            name=f"fk_{table_name}_site",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["building_id", "site_id"],
            ["greencity.buildings.id", "greencity.buildings.site_id"],
            name=f"fk_{table_name}_building",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["unit_id", "building_id"],
            ["greencity.units.id", "greencity.units.building_id"],
            name=f"fk_{table_name}_unit",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "tenant_id"],
            ["greencity.accounts.id", "greencity.accounts.tenant_id"],
            name=f"fk_{table_name}_account",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("id", "tenant_id", "site_id", name=f"uq_{table_name}_scope"),
        sa.CheckConstraint("version > 0", name=f"{table_name}_version"),
        sa.CheckConstraint("unit_id IS NULL OR building_id IS NOT NULL", name=f"{table_name}_unit_scope"),
    ]


def upgrade():
    op.create_table(
        "ai_knowledge_chunks",
        *_portal_scope_columns(),
        sa.Column("content_id", sa.Uuid(), sa.ForeignKey("greencity.portal_content.id", ondelete="CASCADE"), nullable=False),
        sa.Column("content_version", sa.Integer(), nullable=False),
        sa.Column("doc_code", sa.String(80), nullable=True),
        sa.Column("department", sa.String(32), nullable=False, server_default="MANAGEMENT"),
        sa.Column("domain_group", sa.String(80), nullable=True),
        sa.Column("parent_index", sa.Integer(), nullable=False),
        sa.Column("child_index", sa.Integer(), nullable=False),
        sa.Column("section_heading", sa.String(240), nullable=True),
        sa.Column("parent_text", sa.Text(), nullable=False),
        sa.Column("child_text", sa.Text(), nullable=False),
        sa.Column("folded_search_text", sa.Text(), nullable=False),
        sa.Column("token_count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("allowed_roles", sa.JSON(), nullable=False, server_default=sa.text("'[]'::json")),
        sa.Column("vector_point_id", sa.String(64), nullable=False),
        sa.Column("index_status", sa.String(24), nullable=False, server_default="ACTIVE"),
        sa.Column("embedding_model", sa.String(80), nullable=False, server_default="bge-m3"),
        *_portal_scope_constraints("ai_knowledge_chunks"),
        sa.UniqueConstraint(
            "content_id",
            "content_version",
            "parent_index",
            "child_index",
            name="uq_ai_knowledge_chunks_pos",
        ),
        sa.CheckConstraint("content_version > 0", name="ai_knowledge_chunks_content_version"),
        sa.CheckConstraint("parent_index >= 0 AND child_index >= 0", name="ai_knowledge_chunks_indices"),
        sa.CheckConstraint("token_count >= 1", name="ai_knowledge_chunks_tokens"),
        sa.CheckConstraint(
            "department IN ('MANAGEMENT','CSKH','FINANCE','TECHNICAL','SECURITY','CLEANING','COMMERCIAL','LEGAL')",
            name="ai_knowledge_chunks_department",
        ),
        sa.CheckConstraint(
            "index_status IN ('ACTIVE','SUPERSEDED','REVOKED')",
            name="ai_knowledge_chunks_status",
        ),
        schema=SCHEMA,
    )
    op.create_index("ix_ai_knowledge_chunks_scope", "ai_knowledge_chunks", ["tenant_id", "site_id", "building_id", "unit_id"], schema=SCHEMA)
    op.create_index("ix_ai_knowledge_chunks_active", "ai_knowledge_chunks", ["tenant_id", "site_id", "index_status", "department"], schema=SCHEMA)
    op.create_index("ix_ai_knowledge_chunks_content", "ai_knowledge_chunks", ["content_id", "index_status"], schema=SCHEMA)

    op.create_table(
        "ai_unanswered_questions",
        *_portal_scope_columns(),
        sa.Column("question_fingerprint", sa.String(64), nullable=False),
        sa.Column("masked_question", sa.String(500), nullable=False),
        sa.Column("department_hint", sa.String(32), nullable=False, server_default="CSKH"),
        sa.Column("actor_role", sa.String(32), nullable=False),
        sa.Column("occurrence_count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("last_asked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="OPEN"),
        sa.Column("resolved_content_id", sa.Uuid(), sa.ForeignKey("greencity.portal_content.id", ondelete="SET NULL"), nullable=True),
        *_portal_scope_constraints("ai_unanswered_questions"),
        sa.UniqueConstraint("tenant_id", "site_id", "question_fingerprint", name="uq_ai_unanswered_fingerprint"),
        sa.CheckConstraint("length(question_fingerprint) = 64", name="ai_unanswered_fingerprint_len"),
        sa.CheckConstraint("occurrence_count >= 1", name="ai_unanswered_occurrence_count"),
        sa.CheckConstraint(
            "department_hint IN ('MANAGEMENT','CSKH','FINANCE','TECHNICAL','SECURITY','CLEANING','COMMERCIAL','LEGAL')",
            name="ai_unanswered_department_hint",
        ),
        sa.CheckConstraint("status IN ('OPEN','RESOLVED','IGNORED')", name="ai_unanswered_status"),
        schema=SCHEMA,
    )
    op.create_index("ix_ai_unanswered_questions_scope", "ai_unanswered_questions", ["tenant_id", "site_id", "building_id", "unit_id"], schema=SCHEMA)
    op.create_index("ix_ai_unanswered_queue", "ai_unanswered_questions", ["tenant_id", "site_id", "status", "occurrence_count"], schema=SCHEMA)

    op.create_table(
        "ai_conversation_memories",
        *_portal_scope_columns(),
        sa.Column("memory_type", sa.String(20), nullable=False),
        sa.Column("memory_key", sa.String(80), nullable=False),
        sa.Column("memory_value", sa.String(1000), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'::json")),
        sa.Column("conversation_id", sa.Uuid(), sa.ForeignKey("greencity.assistant_conversations.id", ondelete="CASCADE"), nullable=True),
        sa.Column("user_consented", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        *_portal_scope_constraints("ai_conversation_memories"),
        sa.UniqueConstraint(
            "tenant_id",
            "site_id",
            "account_id",
            "memory_type",
            "memory_key",
            name="uq_ai_conv_memories_key",
        ),
        sa.CheckConstraint("memory_type IN ('SHORT_TERM','LONG_TERM','CONTEXTUAL')", name="ai_conv_memories_type"),
        schema=SCHEMA,
    )
    op.create_index("ix_ai_conversation_memories_scope", "ai_conversation_memories", ["tenant_id", "site_id", "building_id", "unit_id"], schema=SCHEMA)
    op.create_index("ix_ai_conv_memories_account", "ai_conversation_memories", ["tenant_id", "site_id", "account_id", "memory_type"], schema=SCHEMA)

    op.create_table(
        "ai_evaluation_runs",
        *_portal_scope_columns(),
        sa.Column("run_kind", sa.String(24), nullable=False, server_default="BENCHMARK_1000"),
        sa.Column("total_questions", sa.Integer(), nullable=False),
        sa.Column("hit_at_5_bps", sa.Integer(), nullable=False),
        sa.Column("answer_accuracy_bps", sa.Integer(), nullable=False),
        sa.Column("citation_accuracy_bps", sa.Integer(), nullable=False),
        sa.Column("abstention_accuracy_bps", sa.Integer(), nullable=False),
        sa.Column("unauthorized_leak_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("ttft_p95_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("completion_p95_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("passed_all_targets", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("breakdown_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'::json")),
        *_portal_scope_constraints("ai_evaluation_runs"),
        sa.CheckConstraint("run_kind IN ('BENCHMARK_1000','CUSTOM','LIVE_TELEMETRY')", name="ai_evaluation_runs_kind"),
        sa.CheckConstraint("total_questions >= 1", name="ai_evaluation_runs_total"),
        sa.CheckConstraint(
            "hit_at_5_bps BETWEEN 0 AND 10000 AND answer_accuracy_bps BETWEEN 0 AND 10000 "
            "AND citation_accuracy_bps BETWEEN 0 AND 10000 AND abstention_accuracy_bps BETWEEN 0 AND 10000",
            name="ai_evaluation_runs_bps",
        ),
        sa.CheckConstraint(
            "unauthorized_leak_count >= 0 AND ttft_p95_ms >= 0 AND completion_p95_ms >= 0",
            name="ai_evaluation_runs_nonneg",
        ),
        schema=SCHEMA,
    )
    op.create_index("ix_ai_evaluation_runs_scope", "ai_evaluation_runs", ["tenant_id", "site_id", "building_id", "unit_id"], schema=SCHEMA)
    op.create_index("ix_ai_evaluation_runs_created", "ai_evaluation_runs", ["tenant_id", "site_id", "created_at"], schema=SCHEMA)

    op.create_table(
        "ai_telemetry_events",
        *_portal_scope_columns(),
        sa.Column("agent_code", sa.String(40), nullable=False),
        sa.Column("retrieval_strategy", sa.String(48), nullable=False),
        sa.Column("ttft_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_latency_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("citation_verified", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("abstained", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("rbac_rechecked", sa.Boolean(), nullable=False, server_default="true"),
        *_portal_scope_constraints("ai_telemetry_events"),
        sa.CheckConstraint(
            "agent_code IN ('RESIDENT_AGENT','CUSTOMER_SERVICE_AGENT','FINANCE_AGENT','TECHNICAL_AGENT','SECURITY_AGENT','COMMERCIAL_AGENT','EXECUTIVE_AGENT','KNOWLEDGE_RAG')",
            name="ai_telemetry_events_agent",
        ),
        sa.CheckConstraint("ttft_ms >= 0 AND total_latency_ms >= 0", name="ai_telemetry_events_latency"),
        schema=SCHEMA,
    )
    op.create_index("ix_ai_telemetry_events_scope", "ai_telemetry_events", ["tenant_id", "site_id", "building_id", "unit_id"], schema=SCHEMA)
    op.create_index("ix_ai_telemetry_events_created", "ai_telemetry_events", ["tenant_id", "site_id", "created_at"], schema=SCHEMA)


def downgrade():
    conn = op.get_bind()
    for table_name in (
        "ai_telemetry_events",
        "ai_evaluation_runs",
        "ai_conversation_memories",
        "ai_unanswered_questions",
        "ai_knowledge_chunks",
    ):
        has_rows = conn.execute(sa.text(f"SELECT 1 FROM greencity.{table_name} LIMIT 1")).scalar()
        if has_rows:
            raise RuntimeError(f"Cannot downgrade 0054 while {table_name} contains records")

    op.drop_index("ix_ai_telemetry_events_created", table_name="ai_telemetry_events", schema=SCHEMA)
    op.drop_index("ix_ai_telemetry_events_scope", table_name="ai_telemetry_events", schema=SCHEMA)
    op.drop_table("ai_telemetry_events", schema=SCHEMA)

    op.drop_index("ix_ai_evaluation_runs_created", table_name="ai_evaluation_runs", schema=SCHEMA)
    op.drop_index("ix_ai_evaluation_runs_scope", table_name="ai_evaluation_runs", schema=SCHEMA)
    op.drop_table("ai_evaluation_runs", schema=SCHEMA)

    op.drop_index("ix_ai_conv_memories_account", table_name="ai_conversation_memories", schema=SCHEMA)
    op.drop_index("ix_ai_conversation_memories_scope", table_name="ai_conversation_memories", schema=SCHEMA)
    op.drop_table("ai_conversation_memories", schema=SCHEMA)

    op.drop_index("ix_ai_unanswered_queue", table_name="ai_unanswered_questions", schema=SCHEMA)
    op.drop_index("ix_ai_unanswered_questions_scope", table_name="ai_unanswered_questions", schema=SCHEMA)
    op.drop_table("ai_unanswered_questions", schema=SCHEMA)

    op.drop_index("ix_ai_knowledge_chunks_content", table_name="ai_knowledge_chunks", schema=SCHEMA)
    op.drop_index("ix_ai_knowledge_chunks_active", table_name="ai_knowledge_chunks", schema=SCHEMA)
    op.drop_index("ix_ai_knowledge_chunks_scope", table_name="ai_knowledge_chunks", schema=SCHEMA)
    op.drop_table("ai_knowledge_chunks", schema=SCHEMA)
