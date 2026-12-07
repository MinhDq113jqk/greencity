from uuid import UUID

from sqlalchemy import CheckConstraint, Index, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, IdentityTimestampMixin
from app.models.resident_portal import PortalScope, portal_scope

SUPPORTED_LANGUAGES = ("vi", "en", "ko", "ja", "zh", "ru", "fr")
DETECTED_LANGUAGES = (*SUPPORTED_LANGUAGES, "other")
TRANSLATABLE_RESOURCES = (
    "SERVICE_REQUEST",
    "REQUEST_MESSAGE",
    "PORTAL_CONTENT",
    "COMMERCIAL_BUSINESS",
    "AMENITY_PROPOSAL",
)
TRANSLATABLE_FIELDS = (
    "title",
    "description",
    "resident_result",
    "message",
    "body",
    "resident_perk",
    "wayfinding_note",
    "staff_response_note",
)


class AiTranslation(IdentityTimestampMixin, PortalScope, Base):
    __tablename__ = "ai_translations"
    __table_args__ = portal_scope(__tablename__) + (
        UniqueConstraint(
            "tenant_id", "site_id", "resource_type", "resource_id",
            "field_name", "source_sha256", "target_language",
            name="uq_ai_translations_lookup",
        ),
        CheckConstraint(
            "resource_type IN ('SERVICE_REQUEST','REQUEST_MESSAGE','PORTAL_CONTENT','COMMERCIAL_BUSINESS','AMENITY_PROPOSAL')",
            name="ai_translations_resource_type",
        ),
        CheckConstraint(
            "field_name IN ('title','description','resident_result','message','body','resident_perk','wayfinding_note','staff_response_note')",
            name="ai_translations_field_name",
        ),
        CheckConstraint("source_version > 0", name="ai_translations_source_version"),
        CheckConstraint("length(source_sha256) = 64", name="ai_translations_sha256"),
        CheckConstraint(
            "detected_language IN ('vi','en','ko','ja','zh','ru','fr','other')",
            name="ai_translations_detected_lang",
        ),
        CheckConstraint(
            "target_language IN ('vi','en','ko','ja','zh','ru','fr')",
            name="ai_translations_target_lang",
        ),
        Index("ix_ai_translations_resource", "tenant_id", "site_id", "resource_type", "resource_id"),
    )

    resource_type: Mapped[str] = mapped_column(String(32), nullable=False)
    resource_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    field_name: Mapped[str] = mapped_column(String(32), nullable=False)
    source_version: Mapped[int] = mapped_column(Integer, nullable=False)
    source_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    detected_language: Mapped[str] = mapped_column(String(10), nullable=False)
    target_language: Mapped[str] = mapped_column(String(10), nullable=False)
    translated_text: Mapped[str] = mapped_column(Text, nullable=False)
    model_name: Mapped[str] = mapped_column(String(80), nullable=False)
