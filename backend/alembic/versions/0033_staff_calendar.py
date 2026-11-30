"""Private schedule entries for staff accounts."""
from alembic import op
import sqlalchemy as sa

revision = "0033"
down_revision = "0032"
branch_labels = None
depends_on = None

TABLE = "staff_calendar_entries"
SCHEMA = "greencity"


def upgrade():
    op.create_table(
        TABLE,
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("site_id", sa.Uuid(), nullable=False),
        sa.Column("building_id", sa.Uuid()),
        sa.Column("unit_id", sa.Uuid()),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.ForeignKeyConstraint(["site_id", "tenant_id"], ["greencity.sites.id", "greencity.sites.tenant_id"],
                                name="fk_staff_calendar_entries_site", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["building_id", "site_id"], ["greencity.buildings.id", "greencity.buildings.site_id"],
                                name="fk_staff_calendar_entries_building", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["unit_id", "building_id"], ["greencity.units.id", "greencity.units.building_id"],
                                name="fk_staff_calendar_entries_unit", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["account_id", "tenant_id"], ["greencity.accounts.id", "greencity.accounts.tenant_id"],
                                name="fk_staff_calendar_entries_account", ondelete="RESTRICT"),
        sa.UniqueConstraint("id", "tenant_id", "site_id", name="uq_staff_calendar_entries_scope"),
        sa.CheckConstraint("version > 0", name="staff_calendar_entries_version"),
        sa.CheckConstraint("unit_id IS NULL OR building_id IS NOT NULL", name="staff_calendar_entries_unit_scope"),
        sa.Index("ix_staff_calendar_entries_scope", "tenant_id", "site_id", "building_id", "unit_id"),
        sa.CheckConstraint("ends_at > starts_at", name="staff_calendar_entries_interval"),
        sa.CheckConstraint("status IN ('PLANNED','CANCELLED')", name="staff_calendar_entries_status"),
        sa.Index("ix_staff_calendar_entries_owner_day", "tenant_id", "site_id", "account_id", "starts_at"),
        schema=SCHEMA,
    )


def downgrade():
    if op.get_bind().scalar(sa.text(f"SELECT EXISTS (SELECT 1 FROM {SCHEMA}.{TABLE})")):
        raise RuntimeError("Staff calendar entries exist. Preserve them before dropping the table.")
    op.drop_table(TABLE, schema=SCHEMA)
