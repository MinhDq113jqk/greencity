from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

SupportedLanguage = Literal["vi", "en", "ko", "ja", "zh", "ru", "fr"]
DetectedLanguage = Literal["vi", "en", "ko", "ja", "zh", "ru", "fr", "other"]
TranslatableResourceType = Literal[
    "SERVICE_REQUEST",
    "REQUEST_MESSAGE",
    "PORTAL_CONTENT",
    "COMMERCIAL_BUSINESS",
    "AMENITY_PROPOSAL",
]
TranslatableFieldName = Literal[
    "title",
    "description",
    "resident_result",
    "message",
    "body",
    "text",
    "resident_perk",
    "wayfinding_note",
    "staff_response_note",
]


class LanguageOption(BaseModel):
    code: SupportedLanguage
    label: str


class TranslationOptionsResponse(BaseModel):
    enabled: bool
    preferred_language: SupportedLanguage
    supported_languages: list[LanguageOption]


class RecordTranslationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    resource_type: TranslatableResourceType
    resource_id: UUID
    target_language: SupportedLanguage | None = None
    unit_id: UUID | None = None


class RecordTranslationResponse(BaseModel):
    resource_type: TranslatableResourceType
    resource_id: UUID
    source_version: int
    detected_language: DetectedLanguage
    target_language: SupportedLanguage
    is_translated: bool
    cached: bool
    fields: dict[str, str]
    disclaimer: str


class PreviewTranslationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=4000)
    target_language: SupportedLanguage

    @field_validator("text")
    @classmethod
    def text_must_not_be_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Nội dung cần dịch không được để trống.")
        return cleaned


class PreviewTranslationResponse(BaseModel):
    detected_language: DetectedLanguage
    target_language: SupportedLanguage
    is_translated: bool
    translated_text: str
    disclaimer: str


class TranslatedFieldDraft(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    field: TranslatableFieldName
    translated_text: Annotated[str, StringConstraints(min_length=1, max_length=20000)]


class TranslationDraft(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    detected_language: DetectedLanguage
    items: list[TranslatedFieldDraft] = Field(min_length=1, max_length=6)
