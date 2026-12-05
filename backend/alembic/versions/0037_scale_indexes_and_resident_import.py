"""Add normalized search columns, scalability indexes, and extend import_runs for resident/owner CSV batches."""
import sqlalchemy as sa
from alembic import op

revision = "0037"
down_revision = "0036"
branch_labels = None
depends_on = None

SCHEMA = "greencity"
VIETNAMESE_UPPER = "ÀÁẢÃẠĂẰẮẲẴẶÂẦẤẨẪẬÈÉẺẼẸÊỀẾỂỄỆÌÍỈĨỊÒÓỎÕỌÔỒỐỔỖỘƠỜỚỞỠỢÙÚỦŨỤƯỪỨỬỮỰỲÝỶỸỴĐ"
VIETNAMESE_LOWER = VIETNAMESE_UPPER.lower()


def upgrade():
    op.add_column(
        "import_runs",
        sa.Column("target_kind", sa.String(24), nullable=False, server_default="UNITS"),
        schema=SCHEMA,
    )
    op.create_check_constraint(
        op.f("ck_import_runs_target_kind_allowed"),
        "import_runs",
        "target_kind IN ('UNITS','RESIDENTS')",
        schema=SCHEMA,
    )
    op.create_index(
        "ix_import_runs_scope_kind",
        "import_runs",
        ["tenant_id", "site_id", "building_id", "target_kind", "status"],
        schema=SCHEMA,
    )

    op.add_column("persons", sa.Column("full_name_normalized", sa.String(200), nullable=True), schema=SCHEMA)
    op.add_column("persons", sa.Column("phone_normalized", sa.String(30), nullable=True), schema=SCHEMA)
    op.add_column("persons", sa.Column("email_normalized", sa.String(254), nullable=True), schema=SCHEMA)
    op.add_column("units", sa.Column("unit_number_normalized", sa.String(50), nullable=True), schema=SCHEMA)

    op.execute(sa.text(
        f"UPDATE {SCHEMA}.persons SET "
        "full_name_normalized = LEFT(NULLIF(LOWER(TRANSLATE("
        "REGEXP_REPLACE(BTRIM(full_name), '[[:space:]]+', ' ', 'g'), :vn_upper, :vn_lower)), ''), 200), "
        "phone_normalized = ("
        "  SELECT CASE "
        "    WHEN LENGTH(d) BETWEEN 8 AND 15 THEN "
        "      CASE WHEN LENGTH(d) = 11 AND LEFT(d, 2) = '84' THEN '0' || SUBSTRING(d FROM 3) ELSE d END "
        "    ELSE NULL END "
        "  FROM (SELECT REGEXP_REPLACE(COALESCE(phone, "
        "    CASE WHEN phone_masked NOT LIKE '%*%' AND phone_masked ~ '^\\+?[0-9 ()-]{8,30}$' THEN phone_masked END"
        "  ), '[^0-9]', '', 'g') AS d) s"
        "), "
        "email_normalized = LEFT(NULLIF(LOWER(BTRIM(COALESCE(email, "
        "  CASE WHEN email_masked NOT LIKE '%*%' AND email_masked LIKE '%@%' THEN email_masked END"
        "))), ''), 254)"
    ).bindparams(vn_upper=VIETNAMESE_UPPER, vn_lower=VIETNAMESE_LOWER))
    op.execute(sa.text(
        f"UPDATE {SCHEMA}.units SET unit_number_normalized = LEFT(NULLIF(LOWER(BTRIM(unit_number)), ''), 50)"
    ))

    op.create_index(
        "ix_greencity_persons_tenant_name_id",
        "persons",
        ["tenant_id", "full_name", "id"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_greencity_persons_tenant_name_norm",
        "persons",
        ["tenant_id", "full_name_normalized", "id"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_greencity_persons_tenant_phone_norm",
        "persons",
        ["tenant_id", "phone_normalized"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_greencity_persons_tenant_email_norm",
        "persons",
        ["tenant_id", "email_normalized"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_greencity_persons_tenant_id_suffix",
        "persons",
        ["tenant_id", "identity_suffix"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_unit_person_rel_unit_type_valid",
        "unit_person_relationships",
        ["unit_id", "relationship_type", "valid_from", "valid_to"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_greencity_units_building_status",
        "units",
        ["building_id", "status"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_greencity_units_building_unit_norm",
        "units",
        ["building_id", "unit_number_normalized"],
        postgresql_ops={"unit_number_normalized": "varchar_pattern_ops"},
        schema=SCHEMA,
    )
    op.create_index(
        "ix_portal_dossiers_scope_kind_created",
        "portal_dossiers",
        ["tenant_id", "site_id", "kind", "created_at"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_person_merges_tenant_source",
        "person_merges",
        ["tenant_id", "source_person_id"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_person_merges_tenant_target",
        "person_merges",
        ["tenant_id", "target_person_id"],
        schema=SCHEMA,
    )


def downgrade():
    bind = op.get_bind()
    if bind.scalar(sa.text(
        f"SELECT EXISTS (SELECT 1 FROM {SCHEMA}.import_runs WHERE target_kind <> 'UNITS')"
    )):
        raise RuntimeError("Preserve resident import runs before downgrading migration 0037.")

    op.drop_index("ix_person_merges_tenant_target", table_name="person_merges", schema=SCHEMA)
    op.drop_index("ix_person_merges_tenant_source", table_name="person_merges", schema=SCHEMA)
    op.drop_index("ix_portal_dossiers_scope_kind_created", table_name="portal_dossiers", schema=SCHEMA)
    op.drop_index("ix_greencity_units_building_unit_norm", table_name="units", schema=SCHEMA)
    op.drop_index("ix_greencity_units_building_status", table_name="units", schema=SCHEMA)
    op.drop_index("ix_unit_person_rel_unit_type_valid", table_name="unit_person_relationships", schema=SCHEMA)
    op.drop_index("ix_greencity_persons_tenant_id_suffix", table_name="persons", schema=SCHEMA)
    op.drop_index("ix_greencity_persons_tenant_email_norm", table_name="persons", schema=SCHEMA)
    op.drop_index("ix_greencity_persons_tenant_phone_norm", table_name="persons", schema=SCHEMA)
    op.drop_index("ix_greencity_persons_tenant_name_norm", table_name="persons", schema=SCHEMA)
    op.drop_index("ix_greencity_persons_tenant_name_id", table_name="persons", schema=SCHEMA)
    op.drop_column("units", "unit_number_normalized", schema=SCHEMA)
    op.drop_column("persons", "email_normalized", schema=SCHEMA)
    op.drop_column("persons", "phone_normalized", schema=SCHEMA)
    op.drop_column("persons", "full_name_normalized", schema=SCHEMA)
    op.drop_index("ix_import_runs_scope_kind", table_name="import_runs", schema=SCHEMA)
    op.drop_constraint(op.f("ck_import_runs_target_kind_allowed"), "import_runs", type_="check", schema=SCHEMA)
    op.drop_column("import_runs", "target_kind", schema=SCHEMA)
