"""Add resident self-registration requests and scoped member access."""

from alembic import op
import sqlalchemy as sa

revision = "0029"
down_revision = "0028"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "unit_person_relationships",
        sa.Column("limited_access", sa.Boolean(), nullable=False, server_default=sa.false()),
        schema="greencity",
    )
    op.create_table(
        "resident_registrations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("site_id", sa.Uuid(), nullable=False),
        sa.Column("building_id", sa.Uuid(), nullable=False),
        sa.Column("unit_id", sa.Uuid(), nullable=False),
        sa.Column("full_name", sa.String(200), nullable=False),
        sa.Column("birth_date", sa.Date()),
        sa.Column("identity_hash", sa.String(64)),
        sa.Column("identity_suffix", sa.String(4)),
        sa.Column("phone", sa.String(30)),
        sa.Column("email", sa.String(254)),
        sa.Column("relationship_type", sa.String(24), nullable=False),
        sa.Column("residency_type", sa.String(24), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="SUBMITTED"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("tracking_hash", sa.String(64), nullable=False),
        sa.Column("account_id", sa.Uuid(), sa.ForeignKey("greencity.accounts.id")),
        sa.Column("person_id", sa.Uuid(), sa.ForeignKey("greencity.persons.id")),
        sa.Column("owner_confirmed_by", sa.Uuid(), sa.ForeignKey("greencity.accounts.id")),
        sa.Column("owner_confirmed_at", sa.DateTime(timezone=True)),
        sa.Column("decided_by", sa.Uuid(), sa.ForeignKey("greencity.accounts.id")),
        sa.Column("decided_at", sa.DateTime(timezone=True)),
        sa.Column("decision_reason", sa.String(1000)),
        sa.Column("evidence_reference", sa.String(200)),
        sa.Column("supplement", sa.String(1000)),
        sa.Column("activation_hash", sa.String(64)),
        sa.Column("activation_until", sa.DateTime(timezone=True)),
        sa.Column("activation_delivery", sa.String(24)),
        sa.ForeignKeyConstraint(["site_id", "tenant_id"], ["greencity.sites.id", "greencity.sites.tenant_id"],
                                name="fk_resident_registration_site"),
        sa.ForeignKeyConstraint(["building_id", "site_id"], ["greencity.buildings.id", "greencity.buildings.site_id"],
                                name="fk_resident_registration_building"),
        sa.ForeignKeyConstraint(["unit_id", "building_id"], ["greencity.units.id", "greencity.units.building_id"],
                                name="fk_resident_registration_unit"),
        sa.UniqueConstraint("tracking_hash", name="uq_resident_registration_tracking"),
        sa.CheckConstraint("status IN ('SUBMITTED','WAITING_INFO','REJECTED','APPROVED','ACTIVATED','LINKED')",
                           name="resident_registration_status"),
        sa.CheckConstraint("relationship_type IN ('owner','tenant','family_member')", name="resident_registration_relation"),
        sa.CheckConstraint("residency_type IN ('TEMPORARY','PERMANENT','UNSPECIFIED')", name="resident_registration_residency"),
        schema="greencity",
    )
    op.create_index("ix_resident_registration_queue", "resident_registrations",
                    ["tenant_id", "site_id", "building_id", "status", "created_at"], schema="greencity")
    op.create_index("ix_resident_registration_identity", "resident_registrations",
                    ["tenant_id", "identity_hash"], schema="greencity")


def downgrade():
    op.drop_table("resident_registrations", schema="greencity")
    op.drop_column("unit_person_relationships", "limited_access", schema="greencity")
