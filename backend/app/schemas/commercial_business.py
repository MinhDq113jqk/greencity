"""Typed request/response schemas for the Commercial Business & Resident Amenity Ecosystem."""

from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import Field, model_validator

from app.schemas.resident_portal import PortalInput

CategoryLiteral = Literal[
    "GYM",
    "SUPERMARKET",
    "BEAUTY_SPA",
    "FNB",
    "CLINIC",
    "EDUCATION",
    "RETAIL",
    "OTHER",
]

LicenseTypeLiteral = Literal[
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
]

FitoutWorkTypeLiteral = Literal["FITOUT", "SIGNAGE", "RENOVATION", "DISMANTLE"]


class OperationProfileInput(PortalInput):
    has_heat_cooking: bool = False
    has_fresh_or_prepared_food: bool = False
    packaged_food_only: bool = False
    has_invasive_procedure: bool = False
    is_medical_clinic: bool = False
    is_pharmacy: bool = False
    high_impact_vibration: bool = False
    mandatory_sports_enterprise: bool = False
    structural_or_mep_alteration: bool = False
    extra_notes: str | None = Field(default=None, max_length=500)


class CategoryPolicyInput(PortalInput):
    building_id: UUID | None = None
    category: CategoryLiteral
    policy_version: int = Field(default=1, ge=1, le=9999)
    effective_from: date
    effective_to: date | None = None
    legal_basis: str = Field(min_length=5, max_length=4000)
    allowed: bool = True
    max_active_count: int | None = Field(default=None, ge=0, le=500)
    default_max_staff_cards: int = Field(default=6, ge=0, le=200)
    survey_vote_threshold: int = Field(default=20, ge=1, le=5000)
    activity_permit_rules: dict = Field(default_factory=dict)
    quiet_hours_rule: str | None = Field(default=None, max_length=300)
    notes: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def _validate_window(self):
        if self.effective_to is not None and self.effective_to <= self.effective_from:
            raise ValueError("Ngày kết thúc hiệu lực chính sách phải sau ngày bắt đầu.")
        return self


class CategoryPolicyAction(PortalInput):
    action: Literal["APPROVE", "RETIRE"]
    expected_version: int = Field(ge=1)
    reason: str = Field(min_length=3, max_length=1000)
    effective_to: date | None = None


class CommercialBusinessCreate(PortalInput):
    building_id: UUID
    property_node_id: UUID
    commercial_space_record_id: UUID | None = None
    commercial_lease_id: UUID | None = None
    representative_name: str = Field(min_length=2, max_length=200)
    representative_phone: str = Field(min_length=6, max_length=40)
    representative_email: str | None = Field(default=None, max_length=254)
    identity_type: Literal["CCCD", "PASSPORT", "TAX_ID"] = "TAX_ID"
    identity_reference: str = Field(min_length=4, max_length=120)
    brand_name: str = Field(min_length=2, max_length=200)
    legal_name: str = Field(min_length=2, max_length=250)
    tax_code: str = Field(min_length=4, max_length=40)
    category: CategoryLiteral
    operation_profile: OperationProfileInput = Field(default_factory=OperationProfileInput)
    description: str = Field(default="", max_length=4000)
    service_tags: list[str] = Field(default_factory=list, max_length=25)
    operating_hours: dict[str, str] = Field(default_factory=dict)
    hotline: str | None = Field(default=None, max_length=40)
    contact_email: str | None = Field(default=None, max_length=254)
    floor_label: str | None = Field(default=None, max_length=80)
    wayfinding_note: str | None = Field(default=None, max_length=300)
    area_m2: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    resident_perk: str | None = Field(default=None, max_length=1500)
    directory_visible: bool = True
    max_staff_cards: int | None = Field(default=None, ge=0, le=200)


class CommercialBusinessUpdate(PortalInput):
    expected_version: int = Field(ge=1)
    brand_name: str | None = Field(default=None, min_length=2, max_length=200)
    commercial_space_record_id: UUID | None = None
    commercial_lease_id: UUID | None = None
    operation_profile: OperationProfileInput | None = None
    description: str | None = Field(default=None, max_length=4000)
    service_tags: list[str] | None = Field(default=None, max_length=25)
    operating_hours: dict[str, str] | None = None
    hotline: str | None = Field(default=None, max_length=40)
    contact_email: str | None = Field(default=None, max_length=254)
    floor_label: str | None = Field(default=None, max_length=80)
    wayfinding_note: str | None = Field(default=None, max_length=300)
    resident_perk: str | None = Field(default=None, max_length=1500)
    directory_visible: bool | None = None
    max_staff_cards: int | None = Field(default=None, ge=0, le=200)
    tax_code: str | None = Field(default=None, max_length=40)


class MerchantCounterInviteInput(PortalInput):
    username: str = Field(min_length=3, max_length=80, pattern=r"^[a-zA-Z0-9_.-]+$")
    full_name: str | None = Field(default=None, min_length=2, max_length=200)
    email: str | None = Field(default=None, max_length=254)
    verification_reference: str = Field(min_length=3, max_length=300)


class MerchantInvitationAction(PortalInput):
    action: Literal["REISSUE", "REVOKE"]
    expected_version: int = Field(ge=1)
    reason: str = Field(min_length=3, max_length=1000)
    verification_reference: str | None = Field(default=None, min_length=3, max_length=300)


class RepresentativeChangeInput(PortalInput):
    expected_version: int = Field(ge=1)
    new_representative_name: str = Field(min_length=2, max_length=200)
    new_representative_phone: str = Field(min_length=6, max_length=40)
    new_representative_email: str | None = Field(default=None, max_length=254)
    identity_type: Literal["CCCD", "PASSPORT", "TAX_ID"] = "CCCD"
    identity_reference: str = Field(min_length=4, max_length=120)
    new_username: str = Field(min_length=3, max_length=80, pattern=r"^[a-zA-Z0-9_.-]+$")
    tax_code: str | None = Field(default=None, max_length=40)
    verification_reference: str = Field(min_length=3, max_length=300)
    reason: str = Field(min_length=3, max_length=1000)


class CommercialBusinessAction(PortalInput):
    action: Literal[
        "SUBMIT",
        "REQUEST_INFO",
        "COMMERCIAL_REVIEW",
        "REBASE_POLICY",
        "TECH_APPROVE",
        "TECH_REJECT",
        "APPROVE",
        "REJECT",
        "SUSPEND",
        "RESUME",
        "CLOSE",
    ]
    expected_version: int = Field(ge=1)
    reason: str = Field(min_length=3, max_length=2000)
    reason_code: Literal["EXPIRED_PERMIT", "QUARANTINED_PERMIT", "POLICY_VIOLATION", "OTHER"] | None = None
    compliance_task_id: UUID | None = None


class CommercialDocumentAction(PortalInput):
    action: Literal["QUARANTINE", "UNQUARANTINE", "REVOKE"]
    expected_version: int = Field(ge=1)
    reason: str = Field(min_length=3, max_length=1000)


class CommercialLicenseCreate(PortalInput):
    authority_kind: Literal["STATE_AUTHORITY", "BQL_APPROVAL"] = "STATE_AUTHORITY"
    license_type: LicenseTypeLiteral
    license_number: str = Field(min_length=2, max_length=120)
    issuing_authority: str = Field(min_length=2, max_length=200)
    issued_on: date
    effective_from: date
    expires_on: date | None = None
    commercial_document_id: UUID | None = None
    replaces_license_id: UUID | None = None

    @model_validator(mode="after")
    def _validate_dates(self):
        if self.expires_on is not None and self.expires_on < self.effective_from:
            raise ValueError("Ngày hết hạn giấy phép không được trước ngày bắt đầu hiệu lực.")
        return self


class CommercialLicenseAction(PortalInput):
    action: Literal["VERIFY", "REJECT", "REVOKE_LICENSE"]
    expected_version: int = Field(ge=1)
    reason: str = Field(min_length=3, max_length=1500)
    effective_from: date | None = None
    expires_on: date | None = None


class ComplianceTaskAction(PortalInput):
    action: Literal["SUSPEND_BUSINESS", "RESOLVE_RENEWED", "CANCEL"]
    expected_version: int = Field(ge=1)
    expected_business_version: int | None = Field(default=None, ge=1)
    reason: str = Field(min_length=3, max_length=1500)


class CommercialFitoutCreate(PortalInput):
    work_type: FitoutWorkTypeLiteral
    title: str = Field(min_length=3, max_length=200)
    scope_summary: str = Field(min_length=5, max_length=4000)
    contractor_name: str = Field(min_length=2, max_length=200)
    contractor_contact: str = Field(min_length=5, max_length=200)
    starts_on: date
    ends_on: date
    noisy_hours_note: str | None = Field(default=None, max_length=300)
    deposit_required_vnd: int = Field(default=0, ge=0, le=999_999_999_999)
    document_ids: list[UUID] = Field(default_factory=list, max_length=20)
    submit_now: bool = True

    @model_validator(mode="after")
    def _validate_dates(self):
        if self.ends_on < self.starts_on:
            raise ValueError("Ngày kết thúc thi công không được trước ngày bắt đầu.")
        return self


class CommercialFitoutAction(PortalInput):
    action: Literal[
        "SUBMIT",
        "COMMERCIAL_REVIEW",
        "TECH_APPROVE",
        "CONFIRM_DEPOSIT",
        "APPROVE",
        "REJECT",
        "START",
        "COMPLETE",
        "SETTLE_DEPOSIT",
        "CANCEL",
    ]
    expected_version: int = Field(ge=1)
    reason: str = Field(min_length=3, max_length=1500)
    deposit_required_vnd: int | None = Field(default=None, ge=0, le=999_999_999_999)
    deposit_paid_vnd: int | None = Field(default=None, ge=0, le=999_999_999_999)
    deposit_refunded_vnd: int | None = Field(default=None, ge=0, le=999_999_999_999)
    deposit_deducted_vnd: int | None = Field(default=None, ge=0, le=999_999_999_999)
    deposit_reference: str | None = Field(default=None, max_length=150)


class CommercialStaffCardCreate(PortalInput):
    staff_full_name: str = Field(min_length=2, max_length=200)
    staff_role_title: str = Field(min_length=2, max_length=120)
    phone: str = Field(min_length=6, max_length=40)
    identity_reference: str = Field(min_length=4, max_length=120)
    access_areas: list[str] = Field(min_length=1, max_length=15)
    valid_from: date
    valid_to: date

    @model_validator(mode="after")
    def _validate_dates(self):
        if self.valid_to < self.valid_from:
            raise ValueError("Ngày hết hạn thẻ nhân sự không được trước ngày bắt đầu.")
        return self


class CommercialStaffCardAction(PortalInput):
    action: Literal["APPROVE", "OVERRIDE_QUOTA_APPROVE", "SUSPEND", "RESUME", "REVOKE"]
    expected_version: int = Field(ge=1)
    reason: str = Field(min_length=3, max_length=1000)


class AmenityProposalCreate(PortalInput):
    unit_id: UUID
    target_building_id: UUID | None = None
    category: CategoryLiteral
    title: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=5, max_length=3000)
    preferred_hours_note: str | None = Field(default=None, max_length=200)


class AmenityVoteInput(PortalInput):
    unit_id: UUID


class AmenityProposalStaffAction(PortalInput):
    action: Literal["UNDER_STUDY", "LEASING_OPEN", "FULFILLED", "ARCHIVED", "REOPEN"]
    expected_version: int = Field(ge=1)
    staff_response_note: str = Field(min_length=3, max_length=2000)
    fulfilled_business_id: UUID | None = None


class AmenitySimilarCheckInput(PortalInput):
    unit_id: UUID
    target_building_id: UUID | None = None
    category: CategoryLiteral
    title: str = Field(min_length=2, max_length=200)
    description: str = Field(default="", max_length=2000)
