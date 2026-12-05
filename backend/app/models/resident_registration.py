"""Applications are kept apart from active resident identities and permissions."""

from datetime import date, datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, ForeignKeyConstraint, Index, Integer, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, IdentityTimestampMixin


class ResidentRegistration(IdentityTimestampMixin, Base):
    __tablename__ = "resident_registrations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["site_id", "tenant_id"], ["greencity.sites.id", "greencity.sites.tenant_id"],
            name="fk_resident_registration_site",
        ),
        ForeignKeyConstraint(
            ["building_id", "site_id"], ["greencity.buildings.id", "greencity.buildings.site_id"],
            name="fk_resident_registration_building",
        ),
        ForeignKeyConstraint(
            ["unit_id", "building_id"], ["greencity.units.id", "greencity.units.building_id"],
            name="fk_resident_registration_unit",
        ),
        UniqueConstraint("tracking_hash", name="uq_resident_registration_tracking"),
        Index("ix_resident_registration_queue", "tenant_id", "site_id", "building_id", "status", "created_at"),
        Index("ix_resident_registration_identity", "tenant_id", "identity_hash"),
        CheckConstraint("status IN ('SUBMITTED','WAITING_INFO','REJECTED','APPROVED','ACTIVATED','LINKED')",
                        name="resident_registration_status"),
        CheckConstraint("relationship_type IN ('owner','tenant','family_member')", name="resident_registration_relation"),
        CheckConstraint("residency_type IN ('TEMPORARY','PERMANENT','UNSPECIFIED')", name="resident_registration_residency"),
        CheckConstraint("identity_type IN ('CCCD','PASSPORT','TAX_ID')", name="resident_registration_identity_type"),
    )

    tenant_id: Mapped[UUID] = mapped_column(Uuid)
    site_id: Mapped[UUID] = mapped_column(Uuid)
    building_id: Mapped[UUID] = mapped_column(Uuid)
    unit_id: Mapped[UUID] = mapped_column(Uuid)
    full_name: Mapped[str] = mapped_column(String(200))
    birth_date: Mapped[date | None] = mapped_column(Date)
    identity_type: Mapped[str] = mapped_column(String(24), default="CCCD", server_default="CCCD")
    identity_hash: Mapped[str | None] = mapped_column(String(64))
    identity_suffix: Mapped[str | None] = mapped_column(String(4))
    phone: Mapped[str | None] = mapped_column(String(30))
    email: Mapped[str | None] = mapped_column(String(254))
    relationship_type: Mapped[str] = mapped_column(String(24))
    residency_type: Mapped[str] = mapped_column(String(24))
    status: Mapped[str] = mapped_column(String(24), default="SUBMITTED", server_default="SUBMITTED")
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    tracking_hash: Mapped[str] = mapped_column(String(64))
    account_id: Mapped[UUID | None] = mapped_column(ForeignKey("greencity.accounts.id"))
    person_id: Mapped[UUID | None] = mapped_column(ForeignKey("greencity.persons.id"))
    owner_confirmed_by: Mapped[UUID | None] = mapped_column(ForeignKey("greencity.accounts.id"))
    owner_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_by: Mapped[UUID | None] = mapped_column(ForeignKey("greencity.accounts.id"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_reason: Mapped[str | None] = mapped_column(String(1000))
    evidence_reference: Mapped[str | None] = mapped_column(String(200))
    supplement: Mapped[str | None] = mapped_column(String(1000))
    activation_hash: Mapped[str | None] = mapped_column(String(64))
    activation_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    activation_delivery: Mapped[str | None] = mapped_column(String(24))
