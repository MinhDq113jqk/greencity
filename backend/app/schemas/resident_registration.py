from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, SecretStr, StringConstraints, field_validator, model_validator

from app.schemas.resident_portal import PortalInput

TrackingSecret = Annotated[SecretStr, Field(min_length=32, max_length=128)]
IdentityNumber = Annotated[SecretStr, Field(min_length=12, max_length=12)]
Code = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]
ActivationChannel = Literal["EMAIL", "COUNTER"]


class ResidentLinkInput(PortalInput):
    site_code: Code
    building_code: Code
    unit_number: Code
    relationship_type: Literal["owner", "tenant", "family_member"]
    residency_type: Literal["TEMPORARY", "PERMANENT", "UNSPECIFIED"]
    tracking_code: TrackingSecret


class ResidentRegistrationInput(ResidentLinkInput):
    full_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=200)]
    birth_date: date
    identity_number: IdentityNumber
    phone: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^\+?[0-9]{8,15}$")]
    email: Annotated[str, StringConstraints(strip_whitespace=True, max_length=254, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")] | None = None

    @field_validator("identity_number")
    @classmethod
    def digits_only(cls, value):
        if not value.get_secret_value().isascii() or not value.get_secret_value().isdigit():
            raise ValueError("Số định danh cần có 12 chữ số.")
        return value

    @field_validator("birth_date")
    @classmethod
    def past_date(cls, value):
        if not date(1900, 1, 1) <= value < date.today():
            raise ValueError("Ngày sinh không hợp lệ.")
        return value


class RegistrationTrack(PortalInput):
    tracking_code: TrackingSecret


class ApartmentLinkCode(PortalInput):
    code: Annotated[SecretStr, Field(min_length=1, max_length=512)]


class ApartmentLinkRequest(PortalInput):
    unit_id: UUID


class RegistrationSupplement(RegistrationTrack):
    expected_version: int = Field(gt=0)
    note: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=1000)]


class RegistrationDecision(PortalInput):
    expected_version: int = Field(gt=0)
    action: Literal["APPROVE", "SUPPLEMENT", "REJECT"]
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=1000)]
    evidence_reference: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=200)] | None = None
    identity_number: IdentityNumber | None = None
    person_id: UUID | None = None
    activation_channel: ActivationChannel | None = None

    @model_validator(mode="after")
    def activation_requires_approval(self):
        if self.activation_channel and self.action != "APPROVE":
            raise ValueError("Chỉ cấp hướng dẫn kích hoạt khi duyệt hồ sơ.")
        return self


class RegistrationDelivery(PortalInput):
    expected_version: int = Field(gt=0)
    channel: ActivationChannel
    evidence_reference: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=200)] | None = None


class RegistrationActivation(PortalInput):
    token: TrackingSecret
    password: Annotated[SecretStr, Field(min_length=12, max_length=128)]
