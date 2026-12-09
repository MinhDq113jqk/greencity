"""Add private image attachments to support chat messages."""

from alembic import op
import sqlalchemy as sa

revision = "0049"
down_revision = "0048"
branch_labels = None
depends_on = None

SCHEMA = "greencity"


def upgrade():
    op.add_column(
        "support_chat_messages",
        sa.Column("attachment_name", sa.String(255), nullable=True),
        schema=SCHEMA,
    )
    op.add_column(
        "support_chat_messages",
        sa.Column("attachment_storage_key", sa.String(255), nullable=True),
        schema=SCHEMA,
    )
    op.add_column(
        "support_chat_messages",
        sa.Column("attachment_mime_type", sa.String(80), nullable=True),
        schema=SCHEMA,
    )
    op.add_column(
        "support_chat_messages",
        sa.Column("attachment_size_bytes", sa.Integer(), nullable=True),
        schema=SCHEMA,
    )
    op.add_column(
        "support_chat_messages",
        sa.Column("attachment_sha256", sa.String(64), nullable=True),
        schema=SCHEMA,
    )
    op.drop_constraint(
        op.f("ck_support_chat_messages_message_kind"),
        "support_chat_messages",
        schema=SCHEMA,
        type_="check",
    )
    op.create_check_constraint(
        op.f("ck_support_chat_messages_message_kind"),
        "support_chat_messages",
        "message_kind IN ('text', 'image', 'call_event', 'system')",
        schema=SCHEMA,
    )
    op.create_check_constraint(
        op.f("ck_support_chat_messages_attachment_fields"),
        "support_chat_messages",
        (
            "(message_kind != 'image' AND attachment_name IS NULL AND attachment_storage_key IS NULL "
            "AND attachment_mime_type IS NULL AND attachment_size_bytes IS NULL AND attachment_sha256 IS NULL) "
            "OR (message_kind = 'image' AND attachment_name IS NOT NULL AND attachment_storage_key IS NOT NULL "
            "AND attachment_mime_type IN ('image/jpeg', 'image/png') AND attachment_size_bytes > 0 "
            "AND attachment_sha256 IS NOT NULL)"
        ),
        schema=SCHEMA,
    )


def downgrade():
    op.drop_constraint(
        op.f("ck_support_chat_messages_attachment_fields"),
        "support_chat_messages",
        schema=SCHEMA,
        type_="check",
    )
    op.execute(
        sa.text(
            "UPDATE greencity.support_chat_messages "
            "SET message_kind = 'text', "
            "body = CASE WHEN body = '' THEN '[Hình ảnh]' ELSE body END "
            "WHERE message_kind = 'image'"
        )
    )
    op.drop_constraint(
        op.f("ck_support_chat_messages_message_kind"),
        "support_chat_messages",
        schema=SCHEMA,
        type_="check",
    )
    op.create_check_constraint(
        op.f("ck_support_chat_messages_message_kind"),
        "support_chat_messages",
        "message_kind IN ('text', 'call_event', 'system')",
        schema=SCHEMA,
    )
    op.drop_column("support_chat_messages", "attachment_sha256", schema=SCHEMA)
    op.drop_column("support_chat_messages", "attachment_size_bytes", schema=SCHEMA)
    op.drop_column("support_chat_messages", "attachment_mime_type", schema=SCHEMA)
    op.drop_column("support_chat_messages", "attachment_storage_key", schema=SCHEMA)
    op.drop_column("support_chat_messages", "attachment_name", schema=SCHEMA)
