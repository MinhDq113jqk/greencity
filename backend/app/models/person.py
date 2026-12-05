from datetime import date
from decimal import Decimal
import re
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Numeric,
    String,
    UniqueConstraint,
    Uuid,
    event,
    func,
    false,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, IdentityTimestampMixin

VIETNAMESE_UPPER = "ÀÁẢÃẠĂẰẮẲẴẶÂẦẤẨẪẬÈÉẺẼẸÊỀẾỂỄỆÌÍỈĨỊÒÓỎÕỌÔỒỐỔỖỘƠỜỚỞỠỢÙÚỦŨỤƯỪỨỬỮỰỲÝỶỸỴĐ"
_VIETNAMESE_LOWER_TRANS = str.maketrans(VIETNAMESE_UPPER, VIETNAMESE_UPPER.lower())
_LEGACY_PHONE_RE = re.compile(r"\+?[0-9 ()-]{8,30}")


def normalize_person_name(value: str | None) -> str | None:
    if not value:
        return None
    collapsed = " ".join(value.split())
    if not collapsed:
        return None
    return collapsed.translate(_VIETNAMESE_LOWER_TRANS).lower()[:200]


def normalize_person_phone(phone: str | None, phone_masked: str | None = None) -> str | None:
    source = phone
    if not source and phone_masked and "*" not in phone_masked and _LEGACY_PHONE_RE.fullmatch(phone_masked):
        source = phone_masked
    if not source:
        return None
    digits = re.sub(r"[^0-9]", "", source)
    if not 8 <= len(digits) <= 15:
        return None
    if len(digits) == 11 and digits.startswith("84"):
        digits = "0" + digits[2:]
    return digits


def normalize_person_email(email: str | None, email_masked: str | None = None) -> str | None:
    source = email
    if not source and email_masked and "*" not in email_masked and "@" in email_masked:
        source = email_masked
    if not source:
        return None
    cleaned = source.strip().lower()
    return cleaned[:254] if cleaned else None


class Person(IdentityTimestampMixin, Base):
    __tablename__ = "persons"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_persons_id_tenant_id"),
        CheckConstraint("entity_type IN ('INDIVIDUAL','ORGANIZATION')", name="persons_entity_type"),
        CheckConstraint(
            "identity_type IS NULL OR identity_type IN ('CCCD','PASSPORT','BIRTH_CERT','TAX_ID','OTHER')",
            name="persons_identity_type",
        ),
        CheckConstraint(
            "residency_type IS NULL OR residency_type IN ('TEMPORARY','PERMANENT','UNSPECIFIED')",
            name="persons_residency_type",
        ),
        Index("ix_greencity_persons_tenant_id", "tenant_id"),
        Index("ix_greencity_persons_identity_hash", "tenant_id", "identity_hash"),
        Index("ix_greencity_persons_tenant_name_id", "tenant_id", "full_name", "id"),
        Index("ix_greencity_persons_tenant_name_norm", "tenant_id", "full_name_normalized", "id"),
        Index("ix_greencity_persons_tenant_phone_norm", "tenant_id", "phone_normalized"),
        Index("ix_greencity_persons_tenant_email_norm", "tenant_id", "email_normalized"),
        Index("ix_greencity_persons_tenant_id_suffix", "tenant_id", "identity_suffix"),
    )

    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("greencity.tenants.id", ondelete="CASCADE"), nullable=False)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    full_name_normalized: Mapped[str | None] = mapped_column(String(200), nullable=True)
    phone_masked: Mapped[str] = mapped_column(String(50), nullable=False)
    email_masked: Mapped[str] = mapped_column(String(100), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(30))
    phone_normalized: Mapped[str | None] = mapped_column(String(30), nullable=True)
    email: Mapped[str | None] = mapped_column(String(254))
    email_normalized: Mapped[str | None] = mapped_column(String(254), nullable=True)
    entity_type: Mapped[str] = mapped_column(String(20), nullable=False, default="INDIVIDUAL", server_default="INDIVIDUAL")
    birth_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    identity_type: Mapped[str | None] = mapped_column(String(24), nullable=True)
    identity_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    identity_suffix: Mapped[str | None] = mapped_column(String(4), nullable=True)
    nationality: Mapped[str | None] = mapped_column(String(80), nullable=True)
    residency_type: Mapped[str | None] = mapped_column(String(24), nullable=True)
    emergency_contact: Mapped[str | None] = mapped_column(String(200), nullable=True)


def _sync_person_search_fields(_mapper, _connection, target: Person) -> None:
    target.full_name_normalized = normalize_person_name(target.full_name)
    target.phone_normalized = normalize_person_phone(target.phone, target.phone_masked)
    target.email_normalized = normalize_person_email(target.email, target.email_masked)


event.listen(Person, "before_insert", _sync_person_search_fields)
event.listen(Person, "before_update", _sync_person_search_fields)


class UnitPersonRelationship(IdentityTimestampMixin, Base):
    __tablename__ = "unit_person_relationships"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id"], ["greencity.tenants.id"], ondelete="CASCADE",
            name="fk_unit_person_relationships_tenant_id_tenants",
        ),
        ForeignKeyConstraint(
            ["person_id", "tenant_id"], ["greencity.persons.id", "greencity.persons.tenant_id"],
            ondelete="CASCADE", name="fk_unit_person_relationships_person_tenant",
        ),
        ForeignKeyConstraint(
            ["unit_id", "building_id"], ["greencity.units.id", "greencity.units.building_id"],
            ondelete="CASCADE", name="fk_unit_person_relationships_unit_building",
        ),
        ForeignKeyConstraint(
            ["building_id", "site_id"], ["greencity.buildings.id", "greencity.buildings.site_id"],
            ondelete="CASCADE", name="fk_unit_person_relationships_building_site",
        ),
        ForeignKeyConstraint(
            ["site_id", "tenant_id"], ["greencity.sites.id", "greencity.sites.tenant_id"],
            ondelete="CASCADE", name="fk_unit_person_relationships_site_tenant",
        ),
        CheckConstraint(
            "relationship_type IN ('owner', 'tenant', 'family_member')",
            name="relationship_type_allowed",
        ),
        CheckConstraint(
            "valid_to IS NULL OR valid_to > valid_from",
            name="valid_interval",
        ),
        CheckConstraint(
            "(relationship_type = 'owner' AND ownership_ratio > 0 "
            "AND ownership_ratio <= 1) OR "
            "(relationship_type <> 'owner' AND ownership_ratio IS NULL)",
            name="ownership_ratio_semantics",
        ),
        UniqueConstraint(
            "unit_id", "person_id", "relationship_type", "valid_from",
            name="uq_unit_person_relationships_episode",
        ),
        Index("ix_greencity_unit_person_relationships_unit_id", "unit_id"),
        Index("ix_greencity_unit_person_relationships_person_id", "person_id"),
        Index("ix_unit_person_rel_unit_type_valid", "unit_id", "relationship_type", "valid_from", "valid_to"),
    )

    unit_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    person_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    tenant_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    site_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    building_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    relationship_type: Mapped[str] = mapped_column(String(50), nullable=False, default="owner")
    limited_access: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false())
    ownership_ratio: Mapped[Decimal | None] = mapped_column(Numeric(5, 4), nullable=True)
    valid_from: Mapped[date] = mapped_column(
        Date, nullable=False, default=date.today, server_default=func.current_date(),
    )
    valid_to: Mapped[date | None] = mapped_column(Date, nullable=True)

    person = relationship("Person", backref="unit_relationships")
