"""Add direct resident support conversations."""

from alembic import op
import sqlalchemy as sa

revision = "0046"
down_revision = "0045"
branch_labels = None
depends_on = None

SCHEMA = "greencity"


def identity_columns():
    return (
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )


def upgrade():
    op.create_table(
        "support_chats", *identity_columns(),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("site_id", sa.Uuid(), nullable=False),
        sa.Column("building_id", sa.Uuid(), nullable=False),
        sa.Column("unit_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("staff_id", sa.Uuid()),
        sa.Column("closed_at", sa.DateTime(timezone=True)),
        sa.ForeignKeyConstraint(["site_id", "tenant_id"], ["greencity.sites.id", "greencity.sites.tenant_id"], name="fk_support_chats_site", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["building_id", "site_id"], ["greencity.buildings.id", "greencity.buildings.site_id"], name="fk_support_chats_building", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["unit_id", "building_id"], ["greencity.units.id", "greencity.units.building_id"], name="fk_support_chats_unit", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["account_id", "tenant_id"], ["greencity.accounts.id", "greencity.accounts.tenant_id"], name="fk_support_chats_account", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["staff_id", "tenant_id"], ["greencity.accounts.id", "greencity.accounts.tenant_id"], name="fk_support_chats_staff", ondelete="RESTRICT"),
        sa.UniqueConstraint("id", "tenant_id", "site_id", name="uq_support_chats_scope"),
        sa.CheckConstraint("version > 0", name=op.f("ck_support_chats_support_chats_version")),
        sa.CheckConstraint("unit_id IS NULL OR building_id IS NOT NULL", name=op.f("ck_support_chats_support_chats_unit_scope")),
        schema=SCHEMA,
    )
    op.create_index("ix_support_chats_scope", "support_chats", ["tenant_id", "site_id", "building_id", "unit_id"], schema=SCHEMA)
    op.create_index("ix_support_chats_queue", "support_chats", ["tenant_id", "site_id", "closed_at", "created_at"], schema=SCHEMA)
    op.create_index("ix_support_chats_staff", "support_chats", ["tenant_id", "site_id", "staff_id", "closed_at"], schema=SCHEMA)
    op.create_index("uq_support_chats_open", "support_chats", ["tenant_id", "site_id", "account_id", "unit_id"], unique=True, postgresql_where=sa.text("closed_at IS NULL"), schema=SCHEMA)
    op.create_table(
        "support_chat_messages", *identity_columns(),
        sa.Column("chat_id", sa.Uuid(), sa.ForeignKey("greencity.support_chats.id", ondelete="CASCADE"), nullable=False),
        sa.Column("sender_id", sa.Uuid(), sa.ForeignKey("greencity.accounts.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("client_message_id", sa.Uuid(), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("sender_kind", sa.String(8), nullable=False),
        sa.Column("body", sa.String(4000), nullable=False),
        sa.UniqueConstraint("chat_id", "sequence", name="uq_support_chat_messages_sequence"),
        sa.UniqueConstraint("chat_id", "sender_id", "client_message_id", name="uq_support_chat_messages_retry"),
        sa.CheckConstraint("sender_kind IN ('resident', 'staff')", name=op.f("ck_support_chat_messages_sender_kind")),
        schema=SCHEMA,
    )
    op.create_table(
        "support_chat_duties", *identity_columns(),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("site_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("available_until", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["site_id", "tenant_id"], ["greencity.sites.id", "greencity.sites.tenant_id"], name="fk_support_chat_duties_site", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["account_id", "tenant_id"], ["greencity.accounts.id", "greencity.accounts.tenant_id"], name="fk_support_chat_duties_account", ondelete="CASCADE"),
        sa.UniqueConstraint("tenant_id", "site_id", "account_id", name="uq_support_chat_duties_scope"),
        schema=SCHEMA,
    )


def downgrade():
    op.drop_table("support_chat_duties", schema=SCHEMA)
    op.drop_table("support_chat_messages", schema=SCHEMA)
    op.drop_table("support_chats", schema=SCHEMA)
