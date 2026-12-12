"""Add in-unit repair appointment scheduling for service requests."""

from alembic import op
import sqlalchemy as sa

revision = "0045"
down_revision = "0044"
branch_labels = None
depends_on = None

SCHEMA = "greencity"
TABLE = "service_request_appointments"


def upgrade():
    op.create_table(
        TABLE,
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("greencity.tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("site_id", sa.Uuid(), nullable=False),
        sa.Column("building_id", sa.Uuid(), nullable=False),
        sa.Column("unit_id", sa.Uuid(), nullable=False),
        sa.Column(
            "service_request_id",
            sa.Uuid(),
            sa.ForeignKey("greencity.service_requests.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "work_order_id",
            sa.Uuid(),
            sa.ForeignKey("greencity.work_orders.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "assigned_staff_id",
            sa.Uuid(),
            sa.ForeignKey("greencity.accounts.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "proposed_by_id",
            sa.Uuid(),
            sa.ForeignKey("greencity.accounts.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("staff_note", sa.String(500), nullable=True),
        sa.Column("resident_requested_starts_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resident_requested_ends_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resident_note", sa.String(500), nullable=True),
        sa.Column(
            "confirmed_by_id",
            sa.Uuid(),
            sa.ForeignKey("greencity.accounts.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "cancelled_by_id",
            sa.Uuid(),
            sa.ForeignKey("greencity.accounts.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancel_reason", sa.String(500), nullable=True),
        sa.Column(
            "updated_by_id",
            sa.Uuid(),
            sa.ForeignKey("greencity.accounts.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["site_id", "tenant_id"],
            ["greencity.sites.id", "greencity.sites.tenant_id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["building_id", "site_id"],
            ["greencity.buildings.id", "greencity.buildings.site_id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["unit_id", "building_id"],
            ["greencity.units.id", "greencity.units.building_id"],
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("service_request_id", name="uq_sr_appointments_service_request"),
        sa.CheckConstraint("ends_at > starts_at", name="ck_service_request_appointments_sr_appointments_window"),
        sa.CheckConstraint(
            "status IN ('PROPOSED','RESCHEDULE_REQUESTED','CONFIRMED','CANCELLED')",
            name="ck_service_request_appointments_sr_appointments_status",
        ),
        sa.CheckConstraint(
            "(resident_requested_starts_at IS NULL AND resident_requested_ends_at IS NULL) OR "
            "(resident_requested_starts_at IS NOT NULL AND resident_requested_ends_at IS NOT NULL "
            "AND resident_requested_ends_at > resident_requested_starts_at)",
            name="ck_service_request_appointments_sr_appointments_resident_window",
        ),
        sa.CheckConstraint("version > 0", name="ck_service_request_appointments_sr_appointments_version"),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_sr_appointments_staff_window",
        TABLE,
        ["tenant_id", "site_id", "assigned_staff_id", "starts_at"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_sr_appointments_unit_window",
        TABLE,
        ["tenant_id", "site_id", "unit_id", "starts_at"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_sr_appointments_scope_status",
        TABLE,
        ["tenant_id", "site_id", "status"],
        schema=SCHEMA,
    )


def downgrade():
    op.drop_table(TABLE, schema=SCHEMA)
