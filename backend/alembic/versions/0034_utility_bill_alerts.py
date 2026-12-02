"""Add scoped utility bill alert settings and issued-charge comparisons."""
import sqlalchemy as sa
from alembic import op

revision = "0034_utility_alerts"
down_revision = "0033"
branch_labels = None
depends_on = None

SCHEMA = "greencity"
SETTINGS = "utility_bill_alert_settings"
ALERTS = "utility_bill_alerts"


def create_scoped_table(name, *columns_and_constraints, unit_required=False):
    op.create_table(
        name,
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("site_id", sa.Uuid(), nullable=False),
        sa.Column("building_id", sa.Uuid(), nullable=True),
        sa.Column("unit_id", sa.Uuid(), nullable=True),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        *columns_and_constraints,
        sa.ForeignKeyConstraint(["site_id", "tenant_id"], ["greencity.sites.id", "greencity.sites.tenant_id"],
                                name=f"fk_{name}_site", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["building_id", "site_id"], ["greencity.buildings.id", "greencity.buildings.site_id"],
                                name=f"fk_{name}_building", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["unit_id", "building_id"], ["greencity.units.id", "greencity.units.building_id"],
                                name=f"fk_{name}_unit", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["account_id", "tenant_id"], ["greencity.accounts.id", "greencity.accounts.tenant_id"],
                                name=f"fk_{name}_account", ondelete="RESTRICT"),
        sa.UniqueConstraint("id", "tenant_id", "site_id", name=f"uq_{name}_scope"),
        sa.CheckConstraint("version > 0", name=f"{name}_version"),
        sa.CheckConstraint("unit_id IS NULL OR building_id IS NOT NULL", name=f"{name}_unit_scope"),
        sa.CheckConstraint(
            "building_id IS NOT NULL AND unit_id IS NOT NULL" if unit_required else "building_id IS NOT NULL AND unit_id IS NULL",
            name="utility_alerts_unit_required" if unit_required else "utility_alert_settings_building",
        ),
        schema=SCHEMA,
    )
    op.create_index(f"ix_{name}_scope", name, ["tenant_id", "site_id", "building_id", "unit_id"], schema=SCHEMA)


def upgrade():
    create_scoped_table(
        SETTINGS, sa.Column("policy", sa.JSON(), nullable=False),
        sa.UniqueConstraint("building_id", name="uq_utility_bill_alert_settings_building"),
    )
    create_scoped_table(
        ALERTS, sa.Column("period_id", sa.Uuid(), nullable=False),
        sa.Column("commodity", sa.String(16), nullable=False), sa.Column("snapshot", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(["period_id", "building_id"],
                                ["greencity.accounting_periods.id", "greencity.accounting_periods.building_id"],
                                name="fk_utility_bill_alerts_period_building", ondelete="RESTRICT"),
        sa.UniqueConstraint("period_id", "unit_id", "commodity", name="uq_utility_bill_alerts_period_unit_commodity"),
        sa.CheckConstraint("commodity IN ('WATER','ELECTRICITY')", name="utility_alerts_commodity"),
        unit_required=True,
    )


def downgrade():
    op.drop_table(ALERTS, schema=SCHEMA)
    op.drop_table(SETTINGS, schema=SCHEMA)
