import re
from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, SecretStr, StringConstraints, field_validator, model_validator

from app.schemas.resident_portal import PortalInput

TrackingSecret = Annotated[SecretStr, Field(min_length=32, max_length=128)]
IdentityNumber = Annotated[SecretStr, Field(min_length=6, max_length=20)]
RegistrationIdentityType = Literal["CCCD", "PASSPORT", "TAX_ID"]
Code = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]
ActivationChannel = Literal["EMAIL", "COUNTER"]

CCCD_PATTERN = re.compile(r"^[0-9]{12}$")
PASSPORT_PATTERN = re.compile(r"^[A-Za-z0-9]{6,20}$")
TAX_ID_PATTERN = re.compile(r"^[0-9]{10}(-[0-9]{3})?$")


def validate_identity_number(identity_type: str, raw: str) -> str:
    value = raw.strip()
    if identity_type == "CCCD":
        if not CCCD_PATTERN.fullmatch(value):
            raise ValueError("Số định danh CCCD cần có đúng 12 chữ số.")
        return value
    if identity_type == "PASSPORT":
        if not PASSPORT_PATTERN.fullmatch(value):
            raise ValueError("Số hộ chiếu cần có 6–20 ký tự chữ hoặc số (ASCII).")
        return value.upper()
    if identity_type == "TAX_ID":
        if not TAX_ID_PATTERN.fullmatch(value):
            raise ValueError("Mã số thuế cần có 10 chữ số hoặc dạng 10-3 chữ số.")
        return value
    if not 4 <= len(value) <= 30:
        raise ValueError("Số giấy tờ cần có 4–30 ký tự.")
    return value.upper()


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
    identity_type: RegistrationIdentityType = "CCCD"
    identity_number: IdentityNumber
    phone: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^\+?[0-9]{8,15}$")]
    email: Annotated[str, StringConstraints(strip_whitespace=True, max_length=254, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")] | None = None

    @model_validator(mode="after")
    def valid_identity(self):
        validate_identity_number(self.identity_type, self.identity_number.get_secret_value())
        return self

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
