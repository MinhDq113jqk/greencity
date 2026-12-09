"""Add in-app support voice call sessions."""

from alembic import op
import sqlalchemy as sa

revision = "0047"
down_revision = "0046"
branch_labels = None
depends_on = None

SCHEMA = "greencity"
TABLE = "support_calls"


def upgrade():
    op.create_table(
        TABLE,
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("chat_id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("site_id", sa.Uuid(), nullable=False),
        sa.Column("resident_id", sa.Uuid(), nullable=False),
        sa.Column("staff_id", sa.Uuid(), nullable=False),
        sa.Column("caller_side", sa.String(8), nullable=False),
        sa.Column("offer", sa.Text()),
        sa.Column("answer", sa.Text()),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True)),
        sa.Column("resident_until", sa.DateTime(timezone=True)),
        sa.Column("staff_until", sa.DateTime(timezone=True)),
        sa.Column("ended_at", sa.DateTime(timezone=True)),
        sa.Column("end_reason", sa.String(20)),
        sa.ForeignKeyConstraint(
            ["chat_id", "tenant_id", "site_id"],
            ["greencity.support_chats.id", "greencity.support_chats.tenant_id", "greencity.support_chats.site_id"],
            name="fk_support_calls_chat_scope", ondelete="CASCADE",
        ),
        sa.CheckConstraint("caller_side IN ('resident', 'staff')", name=op.f("ck_support_calls_caller_side")),
        schema=SCHEMA,
    )
    op.create_index("uq_support_calls_open_chat", TABLE, ["chat_id"], unique=True,
                    postgresql_where=sa.text("ended_at IS NULL"), schema=SCHEMA)
    op.create_index("ix_support_calls_chat_history", TABLE, ["chat_id", "created_at"], schema=SCHEMA)
    op.create_index("ix_support_calls_live_site", TABLE, ["tenant_id", "site_id", "ended_at"], schema=SCHEMA)


def downgrade():
    op.drop_table(TABLE, schema=SCHEMA)
