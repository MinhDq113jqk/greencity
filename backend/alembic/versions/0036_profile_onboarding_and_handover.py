"""Persist person identity/demographics, support initial owner onboarding, and broaden registration IDs."""
import sqlalchemy as sa
from alembic import op

revision = "0036"
down_revision = "0035"
branch_labels = None
depends_on = None

SCHEMA = "greencity"
OLD_DOSSIER_KINDS = (
    "kind IN ('PROFILE_CHANGE','MOVE_IN','MOVE_OUT','ABSENCE','RETURN','LEASE','DELEGATION',"
    "'TRANSFER','RENOVATION','LEASE_RENEW','LEASE_AMEND','LEASE_TERMINATE','LIABILITY_CHANGE',"
    "'UNIT_PROFILE','HANDOVER','UNIT_STATUS','PERSON_MERGE')"
)
NEW_DOSSIER_KINDS = (
    "kind IN ('PROFILE_CHANGE','MOVE_IN','MOVE_OUT','ABSENCE','RETURN','LEASE','DELEGATION',"
    "'TRANSFER','RENOVATION','LEASE_RENEW','LEASE_AMEND','LEASE_TERMINATE','LIABILITY_CHANGE',"
    "'UNIT_PROFILE','HANDOVER','UNIT_STATUS','PERSON_MERGE','INITIAL_OWNER')"
)


def upgrade():
    op.add_column(
        "persons",
        sa.Column("entity_type", sa.String(20), nullable=False, server_default="INDIVIDUAL"),
        schema=SCHEMA,
    )
    op.add_column("persons", sa.Column("birth_date", sa.Date(), nullable=True), schema=SCHEMA)
    op.add_column("persons", sa.Column("identity_type", sa.String(24), nullable=True), schema=SCHEMA)
    op.add_column("persons", sa.Column("identity_hash", sa.String(64), nullable=True), schema=SCHEMA)
    op.add_column("persons", sa.Column("identity_suffix", sa.String(4), nullable=True), schema=SCHEMA)
    op.add_column("persons", sa.Column("nationality", sa.String(80), nullable=True), schema=SCHEMA)
    op.add_column("persons", sa.Column("residency_type", sa.String(24), nullable=True), schema=SCHEMA)
    op.add_column("persons", sa.Column("emergency_contact", sa.String(200), nullable=True), schema=SCHEMA)
    op.create_check_constraint(
        op.f("ck_persons_persons_entity_type"),
        "persons",
        "entity_type IN ('INDIVIDUAL','ORGANIZATION')",
        schema=SCHEMA,
    )
    op.create_check_constraint(
        op.f("ck_persons_persons_identity_type"),
        "persons",
        "identity_type IS NULL OR identity_type IN ('CCCD','PASSPORT','BIRTH_CERT','TAX_ID','OTHER')",
        schema=SCHEMA,
    )
    op.create_check_constraint(
        op.f("ck_persons_persons_residency_type"),
        "persons",
        "residency_type IS NULL OR residency_type IN ('TEMPORARY','PERMANENT','UNSPECIFIED')",
        schema=SCHEMA,
    )
    op.create_index(
        "ix_greencity_persons_identity_hash",
        "persons",
        ["tenant_id", "identity_hash"],
        schema=SCHEMA,
    )

    op.add_column(
        "resident_registrations",
        sa.Column("identity_type", sa.String(24), nullable=False, server_default="CCCD"),
        schema=SCHEMA,
    )
    op.create_check_constraint(
        op.f("ck_resident_registrations_resident_registration_identity_type"),
        "resident_registrations",
        "identity_type IN ('CCCD','PASSPORT','TAX_ID')",
        schema=SCHEMA,
    )

    op.drop_constraint(
        op.f("ck_portal_dossiers_portal_dossiers_kind"),
        "portal_dossiers",
        type_="check",
        schema=SCHEMA,
    )
    op.create_check_constraint(
        op.f("ck_portal_dossiers_portal_dossiers_kind"),
        "portal_dossiers",
        NEW_DOSSIER_KINDS,
        schema=SCHEMA,
    )


def downgrade():
    bind = op.get_bind()
    if bind.scalar(sa.text(
        f"SELECT EXISTS (SELECT 1 FROM {SCHEMA}.portal_dossiers WHERE kind = 'INITIAL_OWNER') OR "
        f"EXISTS (SELECT 1 FROM {SCHEMA}.resident_registrations WHERE identity_type <> 'CCCD') OR "
        f"EXISTS (SELECT 1 FROM {SCHEMA}.persons WHERE entity_type <> 'INDIVIDUAL' "
        f"OR birth_date IS NOT NULL OR identity_type IS NOT NULL OR identity_hash IS NOT NULL "
        f"OR identity_suffix IS NOT NULL OR nationality IS NOT NULL "
        f"OR residency_type IS NOT NULL OR emergency_contact IS NOT NULL)"
    )):
        raise RuntimeError("Preserve person demographics, non-CCCD registrations, and initial-owner dossiers before downgrading.")

    op.drop_constraint(
        op.f("ck_portal_dossiers_portal_dossiers_kind"),
        "portal_dossiers",
        type_="check",
        schema=SCHEMA,
    )
    op.create_check_constraint(
        op.f("ck_portal_dossiers_portal_dossiers_kind"),
        "portal_dossiers",
        OLD_DOSSIER_KINDS,
        schema=SCHEMA,
    )

    op.drop_constraint(
        op.f("ck_resident_registrations_resident_registration_identity_type"),
        "resident_registrations",
        type_="check",
        schema=SCHEMA,
    )
    op.drop_column("resident_registrations", "identity_type", schema=SCHEMA)

    op.drop_index("ix_greencity_persons_identity_hash", table_name="persons", schema=SCHEMA)
    op.drop_constraint(op.f("ck_persons_persons_residency_type"), "persons", type_="check", schema=SCHEMA)
    op.drop_constraint(op.f("ck_persons_persons_identity_type"), "persons", type_="check", schema=SCHEMA)
    op.drop_constraint(op.f("ck_persons_persons_entity_type"), "persons", type_="check", schema=SCHEMA)
    for col in (
        "emergency_contact",
        "residency_type",
        "nationality",
        "identity_suffix",
        "identity_hash",
        "identity_type",
        "birth_date",
        "entity_type",
    ):
        op.drop_column("persons", col, schema=SCHEMA)
