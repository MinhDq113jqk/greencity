"""Add closed-loop service request link, response timestamp, and CSAT fields to support chats."""

from alembic import op
import sqlalchemy as sa

revision = "0050"
down_revision = "0049"
branch_labels = None
depends_on = None

SCHEMA = "greencity"


def upgrade():
    op.add_column(
        "support_chats",
        sa.Column("linked_service_request_id", sa.Uuid(), nullable=True),
        schema=SCHEMA,
    )
    op.add_column(
        "support_chats",
        sa.Column("first_staff_reply_at", sa.DateTime(timezone=True), nullable=True),
        schema=SCHEMA,
    )
    op.add_column(
        "support_chats",
        sa.Column("csat_score", sa.Integer(), nullable=True),
        schema=SCHEMA,
    )
    op.add_column(
        "support_chats",
        sa.Column("csat_comment", sa.String(500), nullable=True),
        schema=SCHEMA,
    )
    op.add_column(
        "support_chats",
        sa.Column("csat_submitted_at", sa.DateTime(timezone=True), nullable=True),
        schema=SCHEMA,
    )
    op.create_foreign_key(
        "fk_support_chats_linked_service_request",
        "support_chats",
        "service_requests",
        ["linked_service_request_id"],
        ["id"],
        source_schema=SCHEMA,
        referent_schema=SCHEMA,
        ondelete="SET NULL",
    )
    op.create_check_constraint(
        op.f("ck_support_chats_csat_score"),
        "support_chats",
        "csat_score IS NULL OR (csat_score >= 1 AND csat_score <= 5)",
        schema=SCHEMA,
    )
    op.create_check_constraint(
        op.f("ck_support_chats_csat_fields"),
        "support_chats",
        (
            "(csat_score IS NULL AND csat_comment IS NULL AND csat_submitted_at IS NULL) "
            "OR (csat_score IS NOT NULL AND csat_submitted_at IS NOT NULL)"
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_support_chats_linked_request",
        "support_chats",
        ["linked_service_request_id"],
        schema=SCHEMA,
    )
    op.execute(
        sa.text(
            "UPDATE greencity.support_chats AS chats "
            "SET first_staff_reply_at = replies.first_at "
            "FROM ("
            "  SELECT chat_id, MIN(created_at) AS first_at "
            "  FROM greencity.support_chat_messages "
            "  WHERE sender_kind = 'staff' AND message_kind IN ('text', 'image') "
            "  GROUP BY chat_id"
            ") AS replies "
            "WHERE chats.id = replies.chat_id AND chats.first_staff_reply_at IS NULL"
        )
    )


def downgrade():
    op.drop_index("ix_support_chats_linked_request", table_name="support_chats", schema=SCHEMA)
    op.drop_constraint(
        op.f("ck_support_chats_csat_fields"),
        "support_chats",
        schema=SCHEMA,
        type_="check",
    )
    op.drop_constraint(
        op.f("ck_support_chats_csat_score"),
        "support_chats",
        schema=SCHEMA,
        type_="check",
    )
    op.drop_constraint(
        "fk_support_chats_linked_service_request",
        "support_chats",
        schema=SCHEMA,
        type_="foreignkey",
    )
    op.drop_column("support_chats", "csat_submitted_at", schema=SCHEMA)
    op.drop_column("support_chats", "csat_comment", schema=SCHEMA)
    op.drop_column("support_chats", "csat_score", schema=SCHEMA)
    op.drop_column("support_chats", "first_staff_reply_at", schema=SCHEMA)
    op.drop_column("support_chats", "linked_service_request_id", schema=SCHEMA)
