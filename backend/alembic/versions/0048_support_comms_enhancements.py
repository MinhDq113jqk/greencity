"""Add read sequences, message kinds, and voice call event tracking."""

from alembic import op
import sqlalchemy as sa

revision = "0048"
down_revision = "0047"
branch_labels = None
depends_on = None

SCHEMA = "greencity"


def upgrade():
    op.add_column(
        "support_chats",
        sa.Column("last_sequence", sa.Integer(), nullable=False, server_default="0"),
        schema=SCHEMA,
    )
    op.add_column(
        "support_chats",
        sa.Column("resident_read_sequence", sa.Integer(), nullable=False, server_default="0"),
        schema=SCHEMA,
    )
    op.add_column(
        "support_chats",
        sa.Column("staff_read_sequence", sa.Integer(), nullable=False, server_default="0"),
        schema=SCHEMA,
    )
    op.add_column(
        "support_chats",
        sa.Column("last_message_at", sa.DateTime(timezone=True), nullable=True),
        schema=SCHEMA,
    )
    op.add_column(
        "support_chats",
        sa.Column("last_message_preview", sa.String(240), nullable=True),
        schema=SCHEMA,
    )
    op.add_column(
        "support_chats",
        sa.Column("last_sender_kind", sa.String(8), nullable=True),
        schema=SCHEMA,
    )
    op.create_check_constraint(
        op.f("ck_support_chats_sequence_bounds"),
        "support_chats",
        "last_sequence >= 0 AND resident_read_sequence >= 0 AND staff_read_sequence >= 0",
        schema=SCHEMA,
    )
    op.create_check_constraint(
        op.f("ck_support_chats_last_sender_kind"),
        "support_chats",
        "last_sender_kind IS NULL OR last_sender_kind IN ('resident', 'staff', 'system')",
        schema=SCHEMA,
    )

    op.add_column(
        "support_chat_messages",
        sa.Column("message_kind", sa.String(16), nullable=False, server_default="text"),
        schema=SCHEMA,
    )
    op.create_check_constraint(
        op.f("ck_support_chat_messages_message_kind"),
        "support_chat_messages",
        "message_kind IN ('text', 'call_event', 'system')",
        schema=SCHEMA,
    )
    op.create_index(
        "ix_support_chat_messages_sender_time",
        "support_chat_messages",
        ["sender_id", "created_at"],
        schema=SCHEMA,
    )

    op.add_column(
        "support_calls",
        sa.Column("duration_seconds", sa.Integer(), nullable=True),
        schema=SCHEMA,
    )
    op.add_column(
        "support_calls",
        sa.Column("event_logged", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        schema=SCHEMA,
    )

    op.execute(
        sa.text(
            "UPDATE greencity.support_chats AS sc "
            "SET last_sequence = latest.sequence, "
            "last_message_at = latest.created_at, "
            "last_message_preview = LEFT(latest.body, 240), "
            "last_sender_kind = latest.sender_kind "
            "FROM ("
            "SELECT DISTINCT ON (chat_id) chat_id, sequence, created_at, body, sender_kind "
            "FROM greencity.support_chat_messages "
            "ORDER BY chat_id, sequence DESC"
            ") AS latest "
            "WHERE sc.id = latest.chat_id"
        )
    )


def downgrade():
    op.drop_column("support_calls", "event_logged", schema=SCHEMA)
    op.drop_column("support_calls", "duration_seconds", schema=SCHEMA)
    op.drop_index("ix_support_chat_messages_sender_time", table_name="support_chat_messages", schema=SCHEMA)
    op.drop_constraint(op.f("ck_support_chat_messages_message_kind"), "support_chat_messages", schema=SCHEMA, type_="check")
    op.drop_column("support_chat_messages", "message_kind", schema=SCHEMA)
    op.drop_constraint(op.f("ck_support_chats_last_sender_kind"), "support_chats", schema=SCHEMA, type_="check")
    op.drop_constraint(op.f("ck_support_chats_sequence_bounds"), "support_chats", schema=SCHEMA, type_="check")
    op.drop_column("support_chats", "last_sender_kind", schema=SCHEMA)
    op.drop_column("support_chats", "last_message_preview", schema=SCHEMA)
    op.drop_column("support_chats", "last_message_at", schema=SCHEMA)
    op.drop_column("support_chats", "staff_read_sequence", schema=SCHEMA)
    op.drop_column("support_chats", "resident_read_sequence", schema=SCHEMA)
    op.drop_column("support_chats", "last_sequence", schema=SCHEMA)
