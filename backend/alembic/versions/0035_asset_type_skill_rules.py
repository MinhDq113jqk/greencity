"""Classify assets and version skill rules by asset type and building."""
import sqlalchemy as sa
from alembic import op

revision = "0035"
down_revision = "0034"
branch_labels = None
depends_on = None

SCHEMA = "greencity"
TABLE = "asset_type_skill_rules"


def upgrade():
    op.add_column("assets", sa.Column("asset_type_code", sa.String(80)), schema=SCHEMA)
    op.create_table(
        TABLE,
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("site_id", sa.Uuid(), nullable=False),
        sa.Column("building_id", sa.Uuid(), nullable=False),
        sa.Column("asset_type_code", sa.String(80), nullable=False),
        sa.Column("skill_code", sa.String(80)),
        sa.Column("skill_name", sa.String(200)),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["site_id", "tenant_id"], ["greencity.sites.id", "greencity.sites.tenant_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["building_id", "site_id"], ["greencity.buildings.id", "greencity.buildings.site_id"], ondelete="CASCADE"),
        sa.UniqueConstraint("building_id", "asset_type_code", name="uq_asset_type_skill_rules_type"),
        sa.CheckConstraint("version > 0", name="asset_type_skill_rules_version"),
        sa.CheckConstraint("(skill_code IS NULL) = (skill_name IS NULL)", name="asset_type_skill_rules_skill"),
        schema=SCHEMA,
    )


def downgrade():
    bind = op.get_bind()
    if bind.scalar(sa.text(f"SELECT EXISTS (SELECT 1 FROM {SCHEMA}.{TABLE}) OR "
                           f"EXISTS (SELECT 1 FROM {SCHEMA}.assets WHERE asset_type_code IS NOT NULL)")):
        raise RuntimeError("Preserve asset classifications and qualifications before downgrading.")
    op.drop_table(TABLE, schema=SCHEMA)
    op.drop_column("assets", "asset_type_code", schema=SCHEMA)
