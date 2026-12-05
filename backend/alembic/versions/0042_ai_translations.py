"""Add preferred language on accounts and scoped AI translation cache."""

from alembic import op
import sqlalchemy as sa

revision = "0042"
down_revision = "0041"
branch_labels = None
depends_on = None

SCHEMA = "greencity"
TABLE = "ai_translations"


def upgrade():
    op.add_column(
        "accounts",
        sa.Column("preferred_language", sa.String(10), nullable=False, server_default="vi"),
        schema=SCHEMA,
    )
    op.create_check_constraint(
        "accounts_preferred_language",
        "accounts",
        "preferred_language IN ('vi','en','ko','ja','zh','ru','fr')",
        schema=SCHEMA,
    )
    op.create_table(
        TABLE,
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("site_id", sa.Uuid(), nullable=False),
        sa.Column("building_id", sa.Uuid(), nullable=True),
        sa.Column("unit_id", sa.Uuid(), nullable=True),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("resource_type", sa.String(32), nullable=False),
        sa.Column("resource_id", sa.Uuid(), nullable=False),
        sa.Column("field_name", sa.String(32), nullable=False),
        sa.Column("source_version", sa.Integer(), nullable=False),
        sa.Column("source_sha256", sa.String(64), nullable=False),
        sa.Column("detected_language", sa.String(10), nullable=False),
        sa.Column("target_language", sa.String(10), nullable=False),
        sa.Column("translated_text", sa.Text(), nullable=False),
        sa.Column("model_name", sa.String(80), nullable=False),
        sa.ForeignKeyConstraint(
            ["site_id", "tenant_id"],
            ["greencity.sites.id", "greencity.sites.tenant_id"],
            name=f"fk_{TABLE}_site",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["building_id", "site_id"],
            ["greencity.buildings.id", "greencity.buildings.site_id"],
            name=f"fk_{TABLE}_building",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["unit_id", "building_id"],
            ["greencity.units.id", "greencity.units.building_id"],
            name=f"fk_{TABLE}_unit",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "tenant_id"],
            ["greencity.accounts.id", "greencity.accounts.tenant_id"],
            name=f"fk_{TABLE}_account",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("id", "tenant_id", "site_id", name=f"uq_{TABLE}_scope"),
        sa.UniqueConstraint(
            "tenant_id", "site_id", "resource_type", "resource_id",
            "field_name", "source_sha256", "target_language",
            name="uq_ai_translations_lookup",
        ),
        sa.CheckConstraint("version > 0", name=f"{TABLE}_version"),
        sa.CheckConstraint("unit_id IS NULL OR building_id IS NOT NULL", name=f"{TABLE}_unit_scope"),
        sa.CheckConstraint(
            "resource_type IN ('SERVICE_REQUEST','REQUEST_MESSAGE','PORTAL_CONTENT')",
            name="ai_translations_resource_type",
        ),
        sa.CheckConstraint(
            "field_name IN ('title','description','resident_result','message','body')",
            name="ai_translations_field_name",
        ),
        sa.CheckConstraint("source_version > 0", name="ai_translations_source_version"),
        sa.CheckConstraint("length(source_sha256) = 64", name="ai_translations_sha256"),
        sa.CheckConstraint(
            "detected_language IN ('vi','en','ko','ja','zh','ru','fr','other')",
            name="ai_translations_detected_lang",
        ),
        sa.CheckConstraint(
            "target_language IN ('vi','en','ko','ja','zh','ru','fr')",
            name="ai_translations_target_lang",
        ),
        schema=SCHEMA,
    )
    op.create_index(f"ix_{TABLE}_scope", TABLE, ["tenant_id", "site_id", "building_id", "unit_id"], schema=SCHEMA)
    op.create_index("ix_ai_translations_resource", TABLE, ["tenant_id", "site_id", "resource_type", "resource_id"], schema=SCHEMA)


def downgrade():
    conn = op.get_bind()
    has_non_default = conn.execute(
        sa.text("SELECT 1 FROM greencity.accounts WHERE preferred_language <> 'vi' LIMIT 1")
    ).scalar()
    if has_non_default:
        raise RuntimeError("Cannot downgrade 0042 while accounts have non-default preferred_language")
    op.drop_index("ix_ai_translations_resource", table_name=TABLE, schema=SCHEMA)
    op.drop_index(f"ix_{TABLE}_scope", table_name=TABLE, schema=SCHEMA)
    op.drop_table(TABLE, schema=SCHEMA)
    op.drop_constraint("accounts_preferred_language", "accounts", schema=SCHEMA, type_="check")
    op.drop_column("accounts", "preferred_language", schema=SCHEMA)
