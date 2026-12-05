"""Versioned technical skill requirements per building and service category."""
import sqlalchemy as sa
from alembic import op

revision = "0034"
down_revision = "0033"
branch_labels = None
depends_on = None

TABLE = "service_category_skill_rules"
SCHEMA = "greencity"


def upgrade():
    op.create_table(
        TABLE,
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("site_id", sa.Uuid(), nullable=False),
        sa.Column("building_id", sa.Uuid(), nullable=False),
        sa.Column("category_id", sa.Uuid(), sa.ForeignKey("greencity.service_categories.id", ondelete="CASCADE"), nullable=False),
        sa.Column("skill_code", sa.String(80)),
        sa.Column("skill_name", sa.String(200)),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["site_id", "tenant_id"], ["greencity.sites.id", "greencity.sites.tenant_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["building_id", "site_id"], ["greencity.buildings.id", "greencity.buildings.site_id"], ondelete="CASCADE"),
        sa.UniqueConstraint("building_id", "category_id", name="uq_service_category_skill_rules_category"),
        sa.CheckConstraint("version > 0", name="service_category_skill_rules_version"),
        sa.CheckConstraint("(skill_code IS NULL) = (skill_name IS NULL)", name="service_category_skill_rules_skill"),
        schema=SCHEMA,
    )


def downgrade():
    if op.get_bind().scalar(sa.text(f"SELECT EXISTS (SELECT 1 FROM {SCHEMA}.{TABLE})")):
        raise RuntimeError("Preserve the configured service category skill rules before downgrading.")
    op.drop_table(TABLE, schema=SCHEMA)
