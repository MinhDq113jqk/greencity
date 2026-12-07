"""Commercial business ecosystem models: permits, documents, fit-outs, cards, policies, and resident amenity demand."""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, IdentityTimestampMixin
from app.models.resident_portal import PortalScope, portal_scope

COMMERCIAL_CATEGORIES = (
    "GYM",
    "SUPERMARKET",
    "BEAUTY_SPA",
    "FNB",
    "CLINIC",
    "EDUCATION",
    "RETAIL",
    "OTHER",
)
COMMERCIAL_BUSINESS_STATUSES = (
    "DRAFT",
    "SUBMITTED",
    "WAITING_INFO",
    "UNDER_REVIEW",
    "TECH_APPROVED",
    "ACTIVE",
    "SUSPENDED",
    "REJECTED",
    "CLOSED",
)
COMMERCIAL_COMPLIANCE_STATUSES = (
    "COMPLIANT",
    "EXPIRED_PERMIT_PENDING_SUSPENSION",
    "QUARANTINED_PERMIT_PENDING_SUSPENSION",
    "SUSPENDED",
)
COMMERCIAL_DOC_CATEGORIES = (
    "PERMIT",
    "COUNTER_MEMO",
    "FITOUT_DRAWING",
    "LEASE_SUPPORT",
    "OTHER",
)
COMMERCIAL_LICENSE_TYPES = (
    "BUSINESS_REGISTRATION",
    "FIRE_ACCEPTANCE_DOC",
    "FIRE_SAFETY_DOSSIER",
    "FOOD_SAFETY_CERT",
    "FOOD_SAFETY_COMMITMENT",
    "MEDICAL_PRACTICE_LICENSE",
    "MEDICAL_WASTE_CONTRACT",
    "PHARMACY_ELIGIBILITY_GPP",
    "SPORTS_ELIGIBILITY_CERT",
    "EDUCATION_OPERATION_PERMIT",
    "ENVIRONMENTAL",
    "BQL_COMMERCIAL_APPROVAL",
    "BQL_MEP_APPROVAL",
    "OTHER",
)
COMMERCIAL_LICENSE_STATUSES = (
    "PENDING",
    "VERIFIED",
    "REJECTED",
    "EXPIRED",
    "REVOKED",
    "SUPERSEDED",
)
COMMERCIAL_PREFLIGHT_STATUSES = (
    "UNCHECKED",
    "MATCH",
    "MISMATCH",
    "EXPIRED",
    "WARNING",
    "UNREADABLE",
    "UNAVAILABLE_MANUAL_REVIEW",
)
COMMERCIAL_FITOUT_TYPES = ("FITOUT", "SIGNAGE", "RENOVATION", "DISMANTLE")
COMMERCIAL_FITOUT_STATUSES = (
    "DRAFT",
    "SUBMITTED",
    "COMMERCIAL_REVIEWED",
    "TECH_APPROVED",
    "APPROVED",
    "IN_PROGRESS",
    "COMPLETED",
    "DEPOSIT_SETTLED",
    "REJECTED",
    "CANCELLED",
)
COMMERCIAL_CARD_STATUSES = ("PENDING", "ACTIVE", "SUSPENDED", "REVOKED", "EXPIRED")
COMMERCIAL_PROPOSAL_STATUSES = ("OPEN", "UNDER_STUDY", "LEASING_OPEN", "FULFILLED", "ARCHIVED")
COMMERCIAL_COMPLIANCE_TASK_KINDS = ("SUSPEND_EXPIRED_PERMIT", "REVIEW_QUARANTINED_PERMIT")
COMMERCIAL_COMPLIANCE_TASK_STATUSES = ("OPEN", "RESOLVED_SUSPENDED", "RESOLVED_RENEWED", "CANCELLED")


def _in_sql(values: tuple[str, ...]) -> str:
    return "(" + ",".join(f"'{v}'" for v in values) + ")"


class CommercialCategoryPolicy(IdentityTimestampMixin, PortalScope, Base):
    __tablename__ = "commercial_category_policies"
    __table_args__ = portal_scope(__tablename__) + (
        CheckConstraint(f"category IN {_in_sql(COMMERCIAL_CATEGORIES)}", name="commercial_policies_category"),
        CheckConstraint("policy_version > 0", name="commercial_policies_version_num"),
        CheckConstraint(
            "effective_to IS NULL OR effective_to > effective_from",
            name="commercial_policies_effective_window",
        ),
        CheckConstraint(
            "(max_active_count IS NULL OR max_active_count >= 0) AND default_max_staff_cards >= 0 AND survey_vote_threshold > 0",
            name="commercial_policies_limits",
        ),
        CheckConstraint("status IN ('DRAFT','APPROVED','RETIRED')", name="commercial_policies_status"),
        Index(
            "ix_commercial_policies_lookup",
            "tenant_id",
            "site_id",
            "building_id",
            "category",
            "status",
            "effective_from",
        ),
    )

    category: Mapped[str] = mapped_column(String(32), nullable=False)
    policy_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    legal_basis: Mapped[str] = mapped_column(Text, nullable=False)
    allowed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    max_active_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    default_max_staff_cards: Mapped[int] = mapped_column(Integer, nullable=False, default=6, server_default="6")
    survey_vote_threshold: Mapped[int] = mapped_column(Integer, nullable=False, default=20, server_default="20")
    activity_permit_rules: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict, server_default=text("'{}'::json"))
    quiet_hours_rule: Mapped[str | None] = mapped_column(String(300), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="DRAFT", server_default="DRAFT")
    approved_by_id: Mapped[UUID | None] = mapped_column(ForeignKey("greencity.accounts.id", ondelete="RESTRICT"), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CommercialBusiness(IdentityTimestampMixin, PortalScope, Base):
    __tablename__ = "commercial_businesses"
    __table_args__ = portal_scope(__tablename__) + (
        UniqueConstraint("site_id", "code", name="uq_commercial_businesses_code"),
        CheckConstraint("building_id IS NOT NULL", name="commercial_businesses_building_required"),
        CheckConstraint(f"category IN {_in_sql(COMMERCIAL_CATEGORIES)}", name="commercial_businesses_category"),
        CheckConstraint(f"status IN {_in_sql(COMMERCIAL_BUSINESS_STATUSES)}", name="commercial_businesses_status"),
        CheckConstraint(
            f"compliance_status IN {_in_sql(COMMERCIAL_COMPLIANCE_STATUSES)}",
            name="commercial_businesses_compliance_status",
        ),
        CheckConstraint(
            "identity_type IN ('CCCD','PASSPORT','TAX_ID')",
            name="commercial_businesses_identity_type",
        ),
        CheckConstraint(
            "technical_review_status IN ('NOT_REQUIRED','PENDING','APPROVED','REJECTED')",
            name="commercial_businesses_tech_status",
        ),
        CheckConstraint("area_m2 > 0 AND max_staff_cards >= 0", name="commercial_businesses_area_cards"),
        Index(
            "uq_commercial_businesses_active_node",
            "property_node_id",
            unique=True,
            postgresql_where=text("status IN ('ACTIVE','SUSPENDED')"),
        ),
        Index(
            "uq_commercial_businesses_active_lease",
            "commercial_lease_id",
            unique=True,
            postgresql_where=text("commercial_lease_id IS NOT NULL AND status NOT IN ('REJECTED','CLOSED')"),
        ),
        Index("ix_commercial_businesses_owner", "tenant_id", "site_id", "owner_account_id"),
        Index("ix_commercial_businesses_directory", "tenant_id", "site_id", "status", "directory_visible", "category"),
    )

    code: Mapped[str] = mapped_column(String(64), nullable=False)
    property_node_id: Mapped[UUID] = mapped_column(ForeignKey("greencity.property_nodes.id", ondelete="RESTRICT"), nullable=False)
    commercial_space_record_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("greencity.operations_records.id", ondelete="RESTRICT"), nullable=True
    )
    commercial_lease_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("greencity.operations_records.id", ondelete="RESTRICT"), nullable=True
    )
    owner_account_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("greencity.accounts.id", ondelete="RESTRICT"), nullable=True
    )
    representative_name: Mapped[str] = mapped_column(String(200), nullable=False)
    representative_phone_masked: Mapped[str] = mapped_column(String(40), nullable=False)
    representative_email: Mapped[str | None] = mapped_column(String(254), nullable=True)
    identity_type: Mapped[str] = mapped_column(String(20), nullable=False, default="TAX_ID", server_default="TAX_ID")
    identity_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    brand_name: Mapped[str] = mapped_column(String(200), nullable=False)
    legal_name: Mapped[str] = mapped_column(String(250), nullable=False)
    tax_code: Mapped[str] = mapped_column(String(40), nullable=False)
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    operation_profile: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict, server_default=text("'{}'::json"))
    submitted_policy_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("greencity.commercial_category_policies.id", ondelete="RESTRICT"), nullable=True
    )
    applied_policy_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("greencity.commercial_category_policies.id", ondelete="RESTRICT"), nullable=True
    )
    required_permits_snapshot: Mapped[list] = mapped_column(JSON, nullable=False, default=list, server_default=text("'[]'::json"))
    description: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    service_tags: Mapped[list] = mapped_column(JSON, nullable=False, default=list, server_default=text("'[]'::json"))
    operating_hours: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict, server_default=text("'{}'::json"))
    hotline: Mapped[str | None] = mapped_column(String(40), nullable=True)
    contact_email: Mapped[str | None] = mapped_column(String(254), nullable=True)
    floor_label: Mapped[str | None] = mapped_column(String(80), nullable=True)
    wayfinding_note: Mapped[str | None] = mapped_column(String(300), nullable=True)
    area_m2: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    resident_perk: Mapped[str | None] = mapped_column(Text, nullable=True)
    directory_visible: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    max_staff_cards: Mapped[int] = mapped_column(Integer, nullable=False, default=6, server_default="6")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="DRAFT", server_default="DRAFT")
    compliance_status: Mapped[str] = mapped_column(
        String(48), nullable=False, default="COMPLIANT", server_default="COMPLIANT"
    )
    technical_review_required: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    technical_review_status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="NOT_REQUIRED", server_default="NOT_REQUIRED"
    )
    technical_review_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    submitted_by_id: Mapped[UUID | None] = mapped_column(ForeignKey("greencity.accounts.id", ondelete="RESTRICT"), nullable=True)
    commercial_reviewed_by_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("greencity.accounts.id", ondelete="RESTRICT"), nullable=True
    )
    technical_reviewed_by_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("greencity.accounts.id", ondelete="RESTRICT"), nullable=True
    )
    approved_by_id: Mapped[UUID | None] = mapped_column(ForeignKey("greencity.accounts.id", ondelete="RESTRICT"), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    ai_copilot_snapshot: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class CommercialDocument(IdentityTimestampMixin, PortalScope, Base):
    __tablename__ = "commercial_documents"
    __table_args__ = portal_scope(__tablename__) + (
        UniqueConstraint("storage_key", name="uq_commercial_documents_storage"),
        UniqueConstraint("replaces_id", name="uq_commercial_documents_replaces"),
        CheckConstraint(f"doc_category IN {_in_sql(COMMERCIAL_DOC_CATEGORIES)}", name="commercial_documents_category"),
        CheckConstraint("size_bytes > 0 AND content_version > 0 AND length(sha256) = 64", name="commercial_documents_integrity"),
        Index("ix_commercial_documents_business", "business_id", "created_at"),
    )

    business_id: Mapped[UUID] = mapped_column(
        ForeignKey("greencity.commercial_businesses.id", ondelete="RESTRICT"), nullable=False
    )
    replaces_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("greencity.commercial_documents.id", ondelete="RESTRICT"), nullable=True
    )
    doc_category: Mapped[str] = mapped_column(String(32), nullable=False, default="PERMIT", server_default="PERMIT")
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    content_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    original_name: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(255), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(80), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    quarantined: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_by_id: Mapped[UUID | None] = mapped_column(ForeignKey("greencity.accounts.id", ondelete="RESTRICT"), nullable=True)
    revoked_reason: Mapped[str | None] = mapped_column(Text, nullable=True)


class CommercialBusinessLicense(IdentityTimestampMixin, PortalScope, Base):
    __tablename__ = "commercial_business_licenses"
    __table_args__ = portal_scope(__tablename__) + (
        CheckConstraint("authority_kind IN ('STATE_AUTHORITY','BQL_APPROVAL')", name="commercial_licenses_authority_kind"),
        CheckConstraint(f"license_type IN {_in_sql(COMMERCIAL_LICENSE_TYPES)}", name="commercial_licenses_type"),
        CheckConstraint(
            f"verification_status IN {_in_sql(COMMERCIAL_LICENSE_STATUSES)}",
            name="commercial_licenses_verification_status",
        ),
        CheckConstraint(
            f"ai_preflight_status IN {_in_sql(COMMERCIAL_PREFLIGHT_STATUSES)}",
            name="commercial_licenses_preflight_status",
        ),
        CheckConstraint(
            "expires_on IS NULL OR expires_on >= effective_from",
            name="commercial_licenses_effective_window",
        ),
        Index(
            "ix_commercial_licenses_validity",
            "business_id",
            "license_type",
            "verification_status",
            "effective_from",
            "expires_on",
        ),
        Index("ix_commercial_licenses_expiry_scan", "tenant_id", "site_id", "building_id", "verification_status", "expires_on"),
    )

    business_id: Mapped[UUID] = mapped_column(
        ForeignKey("greencity.commercial_businesses.id", ondelete="RESTRICT"), nullable=False
    )
    authority_kind: Mapped[str] = mapped_column(
        String(24), nullable=False, default="STATE_AUTHORITY", server_default="STATE_AUTHORITY"
    )
    license_type: Mapped[str] = mapped_column(String(40), nullable=False)
    license_number: Mapped[str] = mapped_column(String(120), nullable=False)
    issuing_authority: Mapped[str] = mapped_column(String(200), nullable=False)
    issued_on: Mapped[date] = mapped_column(Date, nullable=False)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    expires_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    commercial_document_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("greencity.commercial_documents.id", ondelete="RESTRICT"), nullable=True
    )
    replaces_license_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("greencity.commercial_business_licenses.id", ondelete="RESTRICT"), nullable=True
    )
    verification_status: Mapped[str] = mapped_column(String(24), nullable=False, default="PENDING", server_default="PENDING")
    verified_by_id: Mapped[UUID | None] = mapped_column(ForeignKey("greencity.accounts.id", ondelete="RESTRICT"), nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_by_id: Mapped[UUID | None] = mapped_column(ForeignKey("greencity.accounts.id", ondelete="RESTRICT"), nullable=True)
    revoked_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    expiry_30d_notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expiry_7d_notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ai_preflight_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="UNCHECKED", server_default="UNCHECKED"
    )
    ai_preflight_summary: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class CommercialComplianceTask(IdentityTimestampMixin, PortalScope, Base):
    __tablename__ = "commercial_compliance_tasks"
    __table_args__ = portal_scope(__tablename__) + (
        CheckConstraint(f"kind IN {_in_sql(COMMERCIAL_COMPLIANCE_TASK_KINDS)}", name="commercial_compliance_tasks_kind"),
        CheckConstraint(
            f"status IN {_in_sql(COMMERCIAL_COMPLIANCE_TASK_STATUSES)}",
            name="commercial_compliance_tasks_status",
        ),
        Index(
            "uq_commercial_compliance_open_task",
            "business_id",
            "kind",
            unique=True,
            postgresql_where=text("status = 'OPEN'"),
        ),
        Index("ix_commercial_compliance_queue", "tenant_id", "site_id", "building_id", "status", "due_at"),
    )

    business_id: Mapped[UUID] = mapped_column(
        ForeignKey("greencity.commercial_businesses.id", ondelete="RESTRICT"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String(40), nullable=False)
    trigger_date: Mapped[date] = mapped_column(Date, nullable=False)
    trigger_license_ids: Mapped[list] = mapped_column(JSON, nullable=False, default=list, server_default=text("'[]'::json"))
    assigned_role: Mapped[str] = mapped_column(String(40), nullable=False, default="director", server_default="director")
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="OPEN", server_default="OPEN")
    resolved_by_id: Mapped[UUID | None] = mapped_column(ForeignKey("greencity.accounts.id", ondelete="RESTRICT"), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolution_note: Mapped[str | None] = mapped_column(Text, nullable=True)


class CommercialFitoutRequest(IdentityTimestampMixin, PortalScope, Base):
    __tablename__ = "commercial_fitout_requests"
    __table_args__ = portal_scope(__tablename__) + (
        UniqueConstraint("site_id", "code", name="uq_commercial_fitout_code"),
        CheckConstraint("building_id IS NOT NULL", name="commercial_fitouts_building_required"),
        CheckConstraint(f"work_type IN {_in_sql(COMMERCIAL_FITOUT_TYPES)}", name="commercial_fitouts_work_type"),
        CheckConstraint(f"status IN {_in_sql(COMMERCIAL_FITOUT_STATUSES)}", name="commercial_fitouts_status"),
        CheckConstraint("ends_on >= starts_on", name="commercial_fitouts_dates"),
        CheckConstraint(
            "deposit_required_vnd >= 0 AND deposit_paid_vnd >= 0 AND deposit_refunded_vnd >= 0 AND deposit_deducted_vnd >= 0 "
            "AND deposit_refunded_vnd + deposit_deducted_vnd <= deposit_paid_vnd",
            name="commercial_fitouts_deposit_amounts",
        ),
        Index("ix_commercial_fitouts_business", "business_id", "status", "created_at"),
    )

    business_id: Mapped[UUID] = mapped_column(
        ForeignKey("greencity.commercial_businesses.id", ondelete="RESTRICT"), nullable=False
    )
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    work_type: Mapped[str] = mapped_column(String(24), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    scope_summary: Mapped[str] = mapped_column(Text, nullable=False)
    contractor_name: Mapped[str] = mapped_column(String(200), nullable=False)
    contractor_contact: Mapped[str] = mapped_column(String(200), nullable=False)
    starts_on: Mapped[date] = mapped_column(Date, nullable=False)
    ends_on: Mapped[date] = mapped_column(Date, nullable=False)
    noisy_hours_note: Mapped[str | None] = mapped_column(String(300), nullable=True)
    deposit_required_vnd: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0, server_default="0")
    deposit_paid_vnd: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0, server_default="0")
    deposit_refunded_vnd: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0, server_default="0")
    deposit_deducted_vnd: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0, server_default="0")
    deposit_reference: Mapped[str | None] = mapped_column(String(150), nullable=True)
    document_ids: Mapped[list] = mapped_column(JSON, nullable=False, default=list, server_default=text("'[]'::json"))
    status: Mapped[str] = mapped_column(String(28), nullable=False, default="DRAFT", server_default="DRAFT")
    commercial_reviewed_by_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("greencity.accounts.id", ondelete="RESTRICT"), nullable=True
    )
    technical_approved_by_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("greencity.accounts.id", ondelete="RESTRICT"), nullable=True
    )
    deposit_confirmed_by_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("greencity.accounts.id", ondelete="RESTRICT"), nullable=True
    )
    approved_by_id: Mapped[UUID | None] = mapped_column(ForeignKey("greencity.accounts.id", ondelete="RESTRICT"), nullable=True)
    completed_by_id: Mapped[UUID | None] = mapped_column(ForeignKey("greencity.accounts.id", ondelete="RESTRICT"), nullable=True)
    deposit_settled_by_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("greencity.accounts.id", ondelete="RESTRICT"), nullable=True
    )
    ai_copilot_snapshot: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class CommercialStaffCard(IdentityTimestampMixin, PortalScope, Base):
    __tablename__ = "commercial_staff_cards"
    __table_args__ = portal_scope(__tablename__) + (
        UniqueConstraint("site_id", "card_code", name="uq_commercial_staff_card_code"),
        CheckConstraint("building_id IS NOT NULL", name="commercial_staff_cards_building_required"),
        CheckConstraint(f"status IN {_in_sql(COMMERCIAL_CARD_STATUSES)}", name="commercial_staff_cards_status"),
        CheckConstraint("valid_to >= valid_from", name="commercial_staff_cards_dates"),
        Index("ix_commercial_staff_cards_business", "business_id", "status", "valid_to"),
    )

    business_id: Mapped[UUID] = mapped_column(
        ForeignKey("greencity.commercial_businesses.id", ondelete="RESTRICT"), nullable=False
    )
    card_code: Mapped[str] = mapped_column(String(64), nullable=False)
    staff_full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    staff_role_title: Mapped[str] = mapped_column(String(120), nullable=False)
    phone_masked: Mapped[str] = mapped_column(String(40), nullable=False)
    identity_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    access_areas: Mapped[list] = mapped_column(JSON, nullable=False, default=list, server_default=text("'[]'::json"))
    valid_from: Mapped[date] = mapped_column(Date, nullable=False)
    valid_to: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="PENDING", server_default="PENDING")
    approved_by_id: Mapped[UUID | None] = mapped_column(ForeignKey("greencity.accounts.id", ondelete="RESTRICT"), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_by_id: Mapped[UUID | None] = mapped_column(ForeignKey("greencity.accounts.id", ondelete="RESTRICT"), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    expiry_7d_notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CommercialAmenityProposal(IdentityTimestampMixin, PortalScope, Base):
    __tablename__ = "commercial_amenity_proposals"
    __table_args__ = portal_scope(__tablename__) + (
        UniqueConstraint("site_id", "code", name="uq_commercial_amenity_proposal_code"),
        CheckConstraint("unit_id IS NOT NULL", name="commercial_proposals_unit_required"),
        CheckConstraint(f"category IN {_in_sql(COMMERCIAL_CATEGORIES)}", name="commercial_proposals_category"),
        CheckConstraint(f"status IN {_in_sql(COMMERCIAL_PROPOSAL_STATUSES)}", name="commercial_proposals_status"),
        CheckConstraint("survey_threshold_units > 0", name="commercial_proposals_threshold"),
        Index("ix_commercial_proposals_target", "tenant_id", "site_id", "target_building_id", "status", "created_at"),
    )

    target_building_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("greencity.buildings.id", ondelete="RESTRICT"), nullable=True
    )
    proposed_by_id: Mapped[UUID] = mapped_column(ForeignKey("greencity.accounts.id", ondelete="RESTRICT"), nullable=False)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    preferred_hours_note: Mapped[str | None] = mapped_column(String(200), nullable=True)
    survey_threshold_units: Mapped[int] = mapped_column(Integer, nullable=False, default=20, server_default="20")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="OPEN", server_default="OPEN")
    staff_response_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_by_id: Mapped[UUID | None] = mapped_column(ForeignKey("greencity.accounts.id", ondelete="RESTRICT"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    fulfilled_business_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("greencity.commercial_businesses.id", ondelete="SET NULL"), nullable=True
    )


class CommercialAmenityVote(IdentityTimestampMixin, PortalScope, Base):
    __tablename__ = "commercial_amenity_votes"
    __table_args__ = portal_scope(__tablename__) + (
        UniqueConstraint("proposal_id", "unit_id", name="uq_commercial_amenity_votes_proposal_unit"),
        CheckConstraint("unit_id IS NOT NULL", name="commercial_votes_unit_required"),
        Index("ix_commercial_amenity_votes_proposal", "proposal_id", "created_at"),
    )

    proposal_id: Mapped[UUID] = mapped_column(
        ForeignKey("greencity.commercial_amenity_proposals.id", ondelete="CASCADE"), nullable=False
    )
    voted_by_id: Mapped[UUID] = mapped_column(ForeignKey("greencity.accounts.id", ondelete="RESTRICT"), nullable=False)


class CommercialBusinessEvent(IdentityTimestampMixin, PortalScope, Base):
    __tablename__ = "commercial_business_events"
    __table_args__ = portal_scope(__tablename__) + (
        Index("ix_commercial_business_events_entity", "entity_type", "entity_id", "created_at"),
    )

    entity_type: Mapped[str] = mapped_column(String(48), nullable=False)
    entity_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    business_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("greencity.commercial_businesses.id", ondelete="RESTRICT"), nullable=True
    )
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("greencity.accounts.id", ondelete="RESTRICT"), nullable=False)
    action: Mapped[str] = mapped_column(String(48), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    snapshot: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict, server_default=text("'{}'::json"))
