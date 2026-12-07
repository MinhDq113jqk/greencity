"""Commercial business ecosystem, compliance queue, versioned permits, and resident amenity voting."""

from alembic import op
import sqlalchemy as sa

revision = "0044"
down_revision = "0043"
branch_labels = None
depends_on = None

SCHEMA = "greencity"

NEW_TABLES_IN_CREATE_ORDER = (
    "commercial_category_policies",
    "commercial_businesses",
    "commercial_documents",
    "commercial_business_licenses",
    "commercial_compliance_tasks",
    "commercial_fitout_requests",
    "commercial_staff_cards",
    "commercial_amenity_proposals",
    "commercial_amenity_votes",
    "commercial_business_events",
)


def _portal_scope_columns():
    return [
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("site_id", sa.Uuid(), nullable=False),
        sa.Column("building_id", sa.Uuid(), nullable=True),
        sa.Column("unit_id", sa.Uuid(), nullable=True),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
    ]


def _portal_scope_constraints(table_name: str):
    return [
        sa.ForeignKeyConstraint(
            ["site_id", "tenant_id"],
            ["greencity.sites.id", "greencity.sites.tenant_id"],
            name=f"fk_{table_name}_site",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["building_id", "site_id"],
            ["greencity.buildings.id", "greencity.buildings.site_id"],
            name=f"fk_{table_name}_building",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["unit_id", "building_id"],
            ["greencity.units.id", "greencity.units.building_id"],
            name=f"fk_{table_name}_unit",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "tenant_id"],
            ["greencity.accounts.id", "greencity.accounts.tenant_id"],
            name=f"fk_{table_name}_account",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("id", "tenant_id", "site_id", name=f"uq_{table_name}_scope"),
        sa.CheckConstraint("version > 0", name=f"{table_name}_version"),
        sa.CheckConstraint("unit_id IS NULL OR building_id IS NOT NULL", name=f"{table_name}_unit_scope"),
    ]


def _create_scope_index(table_name: str):
    op.create_index(
        f"ix_{table_name}_scope",
        table_name,
        ["tenant_id", "site_id", "building_id", "unit_id"],
        schema=SCHEMA,
    )


def upgrade():
    # 1. commercial_category_policies
    t = "commercial_category_policies"
    op.create_table(
        t,
        *_portal_scope_columns(),
        sa.Column("category", sa.String(32), nullable=False),
        sa.Column("policy_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column("legal_basis", sa.Text(), nullable=False),
        sa.Column("allowed", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("max_active_count", sa.Integer(), nullable=True),
        sa.Column("default_max_staff_cards", sa.Integer(), nullable=False, server_default="6"),
        sa.Column("survey_vote_threshold", sa.Integer(), nullable=False, server_default="20"),
        sa.Column("activity_permit_rules", sa.JSON(), nullable=False, server_default=sa.text("'{}'::json")),
        sa.Column("quiet_hours_rule", sa.String(300), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("status", sa.String(24), nullable=False, server_default="DRAFT"),
        sa.Column("approved_by_id", sa.Uuid(), sa.ForeignKey("greencity.accounts.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        *_portal_scope_constraints(t),
        sa.CheckConstraint(
            "category IN ('GYM','SUPERMARKET','BEAUTY_SPA','FNB','CLINIC','EDUCATION','RETAIL','OTHER')",
            name="commercial_policies_category",
        ),
        sa.CheckConstraint("policy_version > 0", name="commercial_policies_version_num"),
        sa.CheckConstraint("effective_to IS NULL OR effective_to > effective_from", name="commercial_policies_effective_window"),
        sa.CheckConstraint(
            "(max_active_count IS NULL OR max_active_count >= 0) AND default_max_staff_cards >= 0 AND survey_vote_threshold > 0",
            name="commercial_policies_limits",
        ),
        sa.CheckConstraint("status IN ('DRAFT','APPROVED','RETIRED')", name="commercial_policies_status"),
        schema=SCHEMA,
    )
    _create_scope_index(t)
    op.create_index(
        "ix_commercial_policies_lookup",
        t,
        ["tenant_id", "site_id", "building_id", "category", "status", "effective_from"],
        schema=SCHEMA,
    )

    # 2. commercial_businesses
    t = "commercial_businesses"
    op.create_table(
        t,
        *_portal_scope_columns(),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("property_node_id", sa.Uuid(), sa.ForeignKey("greencity.property_nodes.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("commercial_space_record_id", sa.Uuid(), sa.ForeignKey("greencity.operations_records.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("commercial_lease_id", sa.Uuid(), sa.ForeignKey("greencity.operations_records.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("owner_account_id", sa.Uuid(), sa.ForeignKey("greencity.accounts.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("representative_name", sa.String(200), nullable=False),
        sa.Column("representative_phone_masked", sa.String(40), nullable=False),
        sa.Column("representative_email", sa.String(254), nullable=True),
        sa.Column("identity_type", sa.String(20), nullable=False, server_default="TAX_ID"),
        sa.Column("identity_hash", sa.String(64), nullable=False),
        sa.Column("brand_name", sa.String(200), nullable=False),
        sa.Column("legal_name", sa.String(250), nullable=False),
        sa.Column("tax_code", sa.String(40), nullable=False),
        sa.Column("category", sa.String(32), nullable=False),
        sa.Column("operation_profile", sa.JSON(), nullable=False, server_default=sa.text("'{}'::json")),
        sa.Column("submitted_policy_id", sa.Uuid(), sa.ForeignKey("greencity.commercial_category_policies.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("applied_policy_id", sa.Uuid(), sa.ForeignKey("greencity.commercial_category_policies.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("required_permits_snapshot", sa.JSON(), nullable=False, server_default=sa.text("'[]'::json")),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("service_tags", sa.JSON(), nullable=False, server_default=sa.text("'[]'::json")),
        sa.Column("operating_hours", sa.JSON(), nullable=False, server_default=sa.text("'{}'::json")),
        sa.Column("hotline", sa.String(40), nullable=True),
        sa.Column("contact_email", sa.String(254), nullable=True),
        sa.Column("floor_label", sa.String(80), nullable=True),
        sa.Column("wayfinding_note", sa.String(300), nullable=True),
        sa.Column("area_m2", sa.Numeric(12, 2), nullable=False),
        sa.Column("resident_perk", sa.Text(), nullable=True),
        sa.Column("directory_visible", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("max_staff_cards", sa.Integer(), nullable=False, server_default="6"),
        sa.Column("status", sa.String(24), nullable=False, server_default="DRAFT"),
        sa.Column("compliance_status", sa.String(48), nullable=False, server_default="COMPLIANT"),
        sa.Column("technical_review_required", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("technical_review_status", sa.String(24), nullable=False, server_default="NOT_REQUIRED"),
        sa.Column("technical_review_notes", sa.Text(), nullable=True),
        sa.Column("submitted_by_id", sa.Uuid(), sa.ForeignKey("greencity.accounts.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("commercial_reviewed_by_id", sa.Uuid(), sa.ForeignKey("greencity.accounts.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("technical_reviewed_by_id", sa.Uuid(), sa.ForeignKey("greencity.accounts.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("approved_by_id", sa.Uuid(), sa.ForeignKey("greencity.accounts.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status_reason", sa.Text(), nullable=True),
        sa.Column("ai_copilot_snapshot", sa.JSON(), nullable=True),
        *_portal_scope_constraints(t),
        sa.UniqueConstraint("site_id", "code", name="uq_commercial_businesses_code"),
        sa.CheckConstraint("building_id IS NOT NULL", name="commercial_businesses_building_required"),
        sa.CheckConstraint(
            "category IN ('GYM','SUPERMARKET','BEAUTY_SPA','FNB','CLINIC','EDUCATION','RETAIL','OTHER')",
            name="commercial_businesses_category",
        ),
        sa.CheckConstraint(
            "status IN ('DRAFT','SUBMITTED','WAITING_INFO','UNDER_REVIEW','TECH_APPROVED','ACTIVE','SUSPENDED','REJECTED','CLOSED')",
            name="commercial_businesses_status",
        ),
        sa.CheckConstraint(
            "compliance_status IN ('COMPLIANT','EXPIRED_PERMIT_PENDING_SUSPENSION','QUARANTINED_PERMIT_PENDING_SUSPENSION','SUSPENDED')",
            name="commercial_businesses_compliance_status",
        ),
        sa.CheckConstraint("identity_type IN ('CCCD','PASSPORT','TAX_ID')", name="commercial_businesses_identity_type"),
        sa.CheckConstraint(
            "technical_review_status IN ('NOT_REQUIRED','PENDING','APPROVED','REJECTED')",
            name="commercial_businesses_tech_status",
        ),
        sa.CheckConstraint("area_m2 > 0 AND max_staff_cards >= 0", name="commercial_businesses_area_cards"),
        schema=SCHEMA,
    )
    _create_scope_index(t)
    op.create_index(
        "uq_commercial_businesses_active_node",
        t,
        ["property_node_id"],
        unique=True,
        schema=SCHEMA,
        postgresql_where=sa.text("status IN ('ACTIVE','SUSPENDED')"),
    )
    op.create_index(
        "uq_commercial_businesses_active_lease",
        t,
        ["commercial_lease_id"],
        unique=True,
        schema=SCHEMA,
        postgresql_where=sa.text("commercial_lease_id IS NOT NULL AND status NOT IN ('REJECTED','CLOSED')"),
    )
    op.create_index("ix_commercial_businesses_owner", t, ["tenant_id", "site_id", "owner_account_id"], schema=SCHEMA)
    op.create_index(
        "ix_commercial_businesses_directory",
        t,
        ["tenant_id", "site_id", "status", "directory_visible", "category"],
        schema=SCHEMA,
    )

    # 3. commercial_documents
    t = "commercial_documents"
    op.create_table(
        t,
        *_portal_scope_columns(),
        sa.Column("business_id", sa.Uuid(), sa.ForeignKey("greencity.commercial_businesses.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("replaces_id", sa.Uuid(), sa.ForeignKey("greencity.commercial_documents.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("doc_category", sa.String(32), nullable=False, server_default="PERMIT"),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("content_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("original_name", sa.String(255), nullable=False),
        sa.Column("storage_key", sa.String(255), nullable=False),
        sa.Column("mime_type", sa.String(80), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("quarantined", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_by_id", sa.Uuid(), sa.ForeignKey("greencity.accounts.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("revoked_reason", sa.Text(), nullable=True),
        *_portal_scope_constraints(t),
        sa.UniqueConstraint("storage_key", name="uq_commercial_documents_storage"),
        sa.UniqueConstraint("replaces_id", name="uq_commercial_documents_replaces"),
        sa.CheckConstraint(
            "doc_category IN ('PERMIT','COUNTER_MEMO','FITOUT_DRAWING','LEASE_SUPPORT','OTHER')",
            name="commercial_documents_category",
        ),
        sa.CheckConstraint(
            "size_bytes > 0 AND content_version > 0 AND length(sha256) = 64",
            name="commercial_documents_integrity",
        ),
        schema=SCHEMA,
    )
    _create_scope_index(t)
    op.create_index("ix_commercial_documents_business", t, ["business_id", "created_at"], schema=SCHEMA)

    # 4. commercial_business_licenses
    t = "commercial_business_licenses"
    op.create_table(
        t,
        *_portal_scope_columns(),
        sa.Column("business_id", sa.Uuid(), sa.ForeignKey("greencity.commercial_businesses.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("authority_kind", sa.String(24), nullable=False, server_default="STATE_AUTHORITY"),
        sa.Column("license_type", sa.String(40), nullable=False),
        sa.Column("license_number", sa.String(120), nullable=False),
        sa.Column("issuing_authority", sa.String(200), nullable=False),
        sa.Column("issued_on", sa.Date(), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("expires_on", sa.Date(), nullable=True),
        sa.Column("commercial_document_id", sa.Uuid(), sa.ForeignKey("greencity.commercial_documents.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("replaces_license_id", sa.Uuid(), sa.ForeignKey("greencity.commercial_business_licenses.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("verification_status", sa.String(24), nullable=False, server_default="PENDING"),
        sa.Column("verified_by_id", sa.Uuid(), sa.ForeignKey("greencity.accounts.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rejection_reason", sa.Text(), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_by_id", sa.Uuid(), sa.ForeignKey("greencity.accounts.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("revoked_reason", sa.Text(), nullable=True),
        sa.Column("expiry_30d_notified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expiry_7d_notified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ai_preflight_status", sa.String(32), nullable=False, server_default="UNCHECKED"),
        sa.Column("ai_preflight_summary", sa.JSON(), nullable=True),
        *_portal_scope_constraints(t),
        sa.CheckConstraint("authority_kind IN ('STATE_AUTHORITY','BQL_APPROVAL')", name="commercial_licenses_authority_kind"),
        sa.CheckConstraint(
            "license_type IN ('BUSINESS_REGISTRATION','FIRE_ACCEPTANCE_DOC','FIRE_SAFETY_DOSSIER','FOOD_SAFETY_CERT',"
            "'FOOD_SAFETY_COMMITMENT','MEDICAL_PRACTICE_LICENSE','MEDICAL_WASTE_CONTRACT','PHARMACY_ELIGIBILITY_GPP',"
            "'SPORTS_ELIGIBILITY_CERT','EDUCATION_OPERATION_PERMIT','ENVIRONMENTAL','BQL_COMMERCIAL_APPROVAL','BQL_MEP_APPROVAL','OTHER')",
            name="commercial_licenses_type",
        ),
        sa.CheckConstraint(
            "verification_status IN ('PENDING','VERIFIED','REJECTED','EXPIRED','REVOKED','SUPERSEDED')",
            name="commercial_licenses_verification_status",
        ),
        sa.CheckConstraint(
            "ai_preflight_status IN ('UNCHECKED','MATCH','MISMATCH','EXPIRED','WARNING','UNREADABLE','UNAVAILABLE_MANUAL_REVIEW')",
            name="commercial_licenses_preflight_status",
        ),
        sa.CheckConstraint("expires_on IS NULL OR expires_on >= effective_from", name="commercial_licenses_effective_window"),
        schema=SCHEMA,
    )
    _create_scope_index(t)
    op.create_index(
        "ix_commercial_licenses_validity",
        t,
        ["business_id", "license_type", "verification_status", "effective_from", "expires_on"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_commercial_licenses_expiry_scan",
        t,
        ["tenant_id", "site_id", "building_id", "verification_status", "expires_on"],
        schema=SCHEMA,
    )

    # 5. commercial_compliance_tasks
    t = "commercial_compliance_tasks"
    op.create_table(
        t,
        *_portal_scope_columns(),
        sa.Column("business_id", sa.Uuid(), sa.ForeignKey("greencity.commercial_businesses.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("kind", sa.String(40), nullable=False),
        sa.Column("trigger_date", sa.Date(), nullable=False),
        sa.Column("trigger_license_ids", sa.JSON(), nullable=False, server_default=sa.text("'[]'::json")),
        sa.Column("assigned_role", sa.String(40), nullable=False, server_default="director"),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="OPEN"),
        sa.Column("resolved_by_id", sa.Uuid(), sa.ForeignKey("greencity.accounts.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolution_note", sa.Text(), nullable=True),
        *_portal_scope_constraints(t),
        sa.CheckConstraint(
            "kind IN ('SUSPEND_EXPIRED_PERMIT','REVIEW_QUARANTINED_PERMIT')",
            name="commercial_compliance_tasks_kind",
        ),
        sa.CheckConstraint(
            "status IN ('OPEN','RESOLVED_SUSPENDED','RESOLVED_RENEWED','CANCELLED')",
            name="commercial_compliance_tasks_status",
        ),
        schema=SCHEMA,
    )
    _create_scope_index(t)
    op.create_index(
        "uq_commercial_compliance_open_task",
        t,
        ["business_id", "kind"],
        unique=True,
        schema=SCHEMA,
        postgresql_where=sa.text("status = 'OPEN'"),
    )
    op.create_index(
        "ix_commercial_compliance_queue",
        t,
        ["tenant_id", "site_id", "building_id", "status", "due_at"],
        schema=SCHEMA,
    )

    # 6. commercial_fitout_requests
    t = "commercial_fitout_requests"
    op.create_table(
        t,
        *_portal_scope_columns(),
        sa.Column("business_id", sa.Uuid(), sa.ForeignKey("greencity.commercial_businesses.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("work_type", sa.String(24), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("scope_summary", sa.Text(), nullable=False),
        sa.Column("contractor_name", sa.String(200), nullable=False),
        sa.Column("contractor_contact", sa.String(200), nullable=False),
        sa.Column("starts_on", sa.Date(), nullable=False),
        sa.Column("ends_on", sa.Date(), nullable=False),
        sa.Column("noisy_hours_note", sa.String(300), nullable=True),
        sa.Column("deposit_required_vnd", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("deposit_paid_vnd", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("deposit_refunded_vnd", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("deposit_deducted_vnd", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("deposit_reference", sa.String(150), nullable=True),
        sa.Column("document_ids", sa.JSON(), nullable=False, server_default=sa.text("'[]'::json")),
        sa.Column("status", sa.String(28), nullable=False, server_default="DRAFT"),
        sa.Column("commercial_reviewed_by_id", sa.Uuid(), sa.ForeignKey("greencity.accounts.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("technical_approved_by_id", sa.Uuid(), sa.ForeignKey("greencity.accounts.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("deposit_confirmed_by_id", sa.Uuid(), sa.ForeignKey("greencity.accounts.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("approved_by_id", sa.Uuid(), sa.ForeignKey("greencity.accounts.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("completed_by_id", sa.Uuid(), sa.ForeignKey("greencity.accounts.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("deposit_settled_by_id", sa.Uuid(), sa.ForeignKey("greencity.accounts.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("ai_copilot_snapshot", sa.JSON(), nullable=True),
        *_portal_scope_constraints(t),
        sa.UniqueConstraint("site_id", "code", name="uq_commercial_fitout_code"),
        sa.CheckConstraint("building_id IS NOT NULL", name="commercial_fitouts_building_required"),
        sa.CheckConstraint("work_type IN ('FITOUT','SIGNAGE','RENOVATION','DISMANTLE')", name="commercial_fitouts_work_type"),
        sa.CheckConstraint(
            "status IN ('DRAFT','SUBMITTED','COMMERCIAL_REVIEWED','TECH_APPROVED','APPROVED','IN_PROGRESS','COMPLETED','DEPOSIT_SETTLED','REJECTED','CANCELLED')",
            name="commercial_fitouts_status",
        ),
        sa.CheckConstraint("ends_on >= starts_on", name="commercial_fitouts_dates"),
        sa.CheckConstraint(
            "deposit_required_vnd >= 0 AND deposit_paid_vnd >= 0 AND deposit_refunded_vnd >= 0 AND deposit_deducted_vnd >= 0 "
            "AND deposit_refunded_vnd + deposit_deducted_vnd <= deposit_paid_vnd",
            name="commercial_fitouts_deposit_amounts",
        ),
        schema=SCHEMA,
    )
    _create_scope_index(t)
    op.create_index("ix_commercial_fitouts_business", t, ["business_id", "status", "created_at"], schema=SCHEMA)

    # 7. commercial_staff_cards
    t = "commercial_staff_cards"
    op.create_table(
        t,
        *_portal_scope_columns(),
        sa.Column("business_id", sa.Uuid(), sa.ForeignKey("greencity.commercial_businesses.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("card_code", sa.String(64), nullable=False),
        sa.Column("staff_full_name", sa.String(200), nullable=False),
        sa.Column("staff_role_title", sa.String(120), nullable=False),
        sa.Column("phone_masked", sa.String(40), nullable=False),
        sa.Column("identity_hash", sa.String(64), nullable=False),
        sa.Column("access_areas", sa.JSON(), nullable=False, server_default=sa.text("'[]'::json")),
        sa.Column("valid_from", sa.Date(), nullable=False),
        sa.Column("valid_to", sa.Date(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="PENDING"),
        sa.Column("approved_by_id", sa.Uuid(), sa.ForeignKey("greencity.accounts.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_by_id", sa.Uuid(), sa.ForeignKey("greencity.accounts.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_reason", sa.Text(), nullable=True),
        sa.Column("expiry_7d_notified_at", sa.DateTime(timezone=True), nullable=True),
        *_portal_scope_constraints(t),
        sa.UniqueConstraint("site_id", "card_code", name="uq_commercial_staff_card_code"),
        sa.CheckConstraint("building_id IS NOT NULL", name="commercial_staff_cards_building_required"),
        sa.CheckConstraint("status IN ('PENDING','ACTIVE','SUSPENDED','REVOKED','EXPIRED')", name="commercial_staff_cards_status"),
        sa.CheckConstraint("valid_to >= valid_from", name="commercial_staff_cards_dates"),
        schema=SCHEMA,
    )
    _create_scope_index(t)
    op.create_index("ix_commercial_staff_cards_business", t, ["business_id", "status", "valid_to"], schema=SCHEMA)

    # 8. commercial_amenity_proposals
    t = "commercial_amenity_proposals"
    op.create_table(
        t,
        *_portal_scope_columns(),
        sa.Column("target_building_id", sa.Uuid(), sa.ForeignKey("greencity.buildings.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("proposed_by_id", sa.Uuid(), sa.ForeignKey("greencity.accounts.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("category", sa.String(32), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("preferred_hours_note", sa.String(200), nullable=True),
        sa.Column("survey_threshold_units", sa.Integer(), nullable=False, server_default="20"),
        sa.Column("status", sa.String(24), nullable=False, server_default="OPEN"),
        sa.Column("staff_response_note", sa.Text(), nullable=True),
        sa.Column("reviewed_by_id", sa.Uuid(), sa.ForeignKey("greencity.accounts.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("fulfilled_business_id", sa.Uuid(), sa.ForeignKey("greencity.commercial_businesses.id", ondelete="SET NULL"), nullable=True),
        *_portal_scope_constraints(t),
        sa.UniqueConstraint("site_id", "code", name="uq_commercial_amenity_proposal_code"),
        sa.CheckConstraint("unit_id IS NOT NULL", name="commercial_proposals_unit_required"),
        sa.CheckConstraint(
            "category IN ('GYM','SUPERMARKET','BEAUTY_SPA','FNB','CLINIC','EDUCATION','RETAIL','OTHER')",
            name="commercial_proposals_category",
        ),
        sa.CheckConstraint(
            "status IN ('OPEN','UNDER_STUDY','LEASING_OPEN','FULFILLED','ARCHIVED')",
            name="commercial_proposals_status",
        ),
        sa.CheckConstraint("survey_threshold_units > 0", name="commercial_proposals_threshold"),
        schema=SCHEMA,
    )
    _create_scope_index(t)
    op.create_index(
        "ix_commercial_proposals_target",
        t,
        ["tenant_id", "site_id", "target_building_id", "status", "created_at"],
        schema=SCHEMA,
    )

    # 9. commercial_amenity_votes
    t = "commercial_amenity_votes"
    op.create_table(
        t,
        *_portal_scope_columns(),
        sa.Column("proposal_id", sa.Uuid(), sa.ForeignKey("greencity.commercial_amenity_proposals.id", ondelete="CASCADE"), nullable=False),
        sa.Column("voted_by_id", sa.Uuid(), sa.ForeignKey("greencity.accounts.id", ondelete="RESTRICT"), nullable=False),
        *_portal_scope_constraints(t),
        sa.UniqueConstraint("proposal_id", "unit_id", name="uq_commercial_amenity_votes_proposal_unit"),
        sa.CheckConstraint("unit_id IS NOT NULL", name="commercial_votes_unit_required"),
        schema=SCHEMA,
    )
    _create_scope_index(t)
    op.create_index("ix_commercial_amenity_votes_proposal", t, ["proposal_id", "created_at"], schema=SCHEMA)

    # 10. commercial_business_events
    t = "commercial_business_events"
    op.create_table(
        t,
        *_portal_scope_columns(),
        sa.Column("entity_type", sa.String(48), nullable=False),
        sa.Column("entity_id", sa.Uuid(), nullable=False),
        sa.Column("business_id", sa.Uuid(), sa.ForeignKey("greencity.commercial_businesses.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("actor_id", sa.Uuid(), sa.ForeignKey("greencity.accounts.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("action", sa.String(48), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False, server_default=""),
        sa.Column("snapshot", sa.JSON(), nullable=False, server_default=sa.text("'{}'::json")),
        *_portal_scope_constraints(t),
        schema=SCHEMA,
    )
    _create_scope_index(t)
    op.create_index("ix_commercial_business_events_entity", t, ["entity_type", "entity_id", "created_at"], schema=SCHEMA)

    # 11. Extend account_invitations
    op.add_column(
        "account_invitations",
        sa.Column("business_id", sa.Uuid(), nullable=True),
        schema=SCHEMA,
    )
    op.add_column(
        "account_invitations",
        sa.Column("invitation_kind", sa.String(24), nullable=False, server_default="STAFF"),
        schema=SCHEMA,
    )
    op.create_foreign_key(
        "fk_account_invitations_business_id_commercial_businesses",
        "account_invitations",
        "commercial_businesses",
        ["business_id"],
        ["id"],
        source_schema=SCHEMA,
        referent_schema=SCHEMA,
        ondelete="RESTRICT",
    )
    op.create_check_constraint(
        "account_invitations_kind",
        "account_invitations",
        "invitation_kind IN ('STAFF','ADMIN','RESIDENT','MERCHANT')",
        schema=SCHEMA,
    )
    op.create_index(
        "uq_account_invitations_active_business",
        "account_invitations",
        ["business_id"],
        unique=True,
        schema=SCHEMA,
        postgresql_where=sa.text("business_id IS NOT NULL AND status IN ('PENDING','SENT')"),
    )

    # 12. Expand ai_translations resource/field check constraints
    op.drop_constraint("ai_translations_resource_type", "ai_translations", schema=SCHEMA, type_="check")
    op.drop_constraint("ai_translations_field_name", "ai_translations", schema=SCHEMA, type_="check")
    op.create_check_constraint(
        "ai_translations_resource_type",
        "ai_translations",
        "resource_type IN ('SERVICE_REQUEST','REQUEST_MESSAGE','PORTAL_CONTENT','COMMERCIAL_BUSINESS','AMENITY_PROPOSAL')",
        schema=SCHEMA,
    )
    op.create_check_constraint(
        "ai_translations_field_name",
        "ai_translations",
        "field_name IN ('title','description','resident_result','message','body','resident_perk','wayfinding_note','staff_response_note')",
        schema=SCHEMA,
    )


def downgrade():
    conn = op.get_bind()
    for table_name in NEW_TABLES_IN_CREATE_ORDER:
        if conn.execute(sa.text(f"SELECT 1 FROM {SCHEMA}.{table_name} LIMIT 1")).scalar():
            raise RuntimeError(f"Cannot downgrade 0044 while rows exist in {table_name}")
    if conn.execute(
        sa.text(
            f"SELECT 1 FROM {SCHEMA}.account_invitations "
            "WHERE business_id IS NOT NULL OR invitation_kind = 'MERCHANT' LIMIT 1"
        )
    ).scalar():
        raise RuntimeError("Cannot downgrade 0044 while merchant account invitations exist")
    if conn.execute(
        sa.text(
            f"SELECT 1 FROM {SCHEMA}.ai_translations "
            "WHERE resource_type IN ('COMMERCIAL_BUSINESS','AMENITY_PROPOSAL') "
            "OR field_name IN ('resident_perk','wayfinding_note','staff_response_note') LIMIT 1"
        )
    ).scalar():
        raise RuntimeError("Cannot downgrade 0044 while commercial AI translations exist")
    if conn.execute(
        sa.text(
            f"SELECT 1 FROM {SCHEMA}.account_roles "
            "WHERE role IN ('commercial_manager','merchant') LIMIT 1"
        )
    ).scalar():
        raise RuntimeError("Cannot downgrade 0044 while commercial_manager or merchant role grants exist")

    op.drop_constraint("ai_translations_field_name", "ai_translations", schema=SCHEMA, type_="check")
    op.drop_constraint("ai_translations_resource_type", "ai_translations", schema=SCHEMA, type_="check")
    op.create_check_constraint(
        "ai_translations_resource_type",
        "ai_translations",
        "resource_type IN ('SERVICE_REQUEST','REQUEST_MESSAGE','PORTAL_CONTENT')",
        schema=SCHEMA,
    )
    op.create_check_constraint(
        "ai_translations_field_name",
        "ai_translations",
        "field_name IN ('title','description','resident_result','message','body')",
        schema=SCHEMA,
    )

    op.drop_index("uq_account_invitations_active_business", table_name="account_invitations", schema=SCHEMA)
    op.drop_constraint("account_invitations_kind", "account_invitations", schema=SCHEMA, type_="check")
    op.drop_constraint("fk_account_invitations_business_id_commercial_businesses", "account_invitations", schema=SCHEMA, type_="foreignkey")
    op.drop_column("account_invitations", "invitation_kind", schema=SCHEMA)
    op.drop_column("account_invitations", "business_id", schema=SCHEMA)

    for table_name in reversed(NEW_TABLES_IN_CREATE_ORDER):
        op.drop_table(table_name, schema=SCHEMA)
