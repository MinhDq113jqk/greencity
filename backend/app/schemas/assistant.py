from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator
from app.services.request_routing import RoutingDepartment


TriagePriority = Literal["LOW", "MEDIUM", "HIGH", "URGENT"]


class AssistantChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=4000)

    @field_validator("message")
    @classmethod
    def message_must_not_be_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("message must not be blank")
        return value


class AssistantChatResponse(BaseModel):
    reply: str = Field(min_length=1)


class TriageSuggestion(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    summary: str = Field(min_length=1, max_length=600)
    priority: TriagePriority | None
    evidence: str | None = Field(min_length=1, max_length=300)
    follow_up_question: str | None = Field(min_length=1, max_length=300)


class TriageObservation(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    image_number: int = Field(strict=True, ge=1, le=2)
    observation: str = Field(min_length=3, max_length=260)


class VisionTriageDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    visual_findings: list[TriageObservation] = Field(max_length=2)


class TriageDecisionDraft(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    summary: str = Field(min_length=1, max_length=600)
    priority: TriagePriority | None
    follow_up_question: str | None = Field(min_length=1, max_length=300)
    evidence_number: int | None = Field(strict=True, ge=1)
    category_number: int | None = Field(strict=True, ge=1)
    suggested_checklist: list[Annotated[str, Field(min_length=2, max_length=300)]] = Field(max_length=5)
    material_numbers: list[Annotated[int, Field(strict=True, ge=1)]] = Field(max_length=5)


class TriagePriorityEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    evidence_number: int | None = Field(strict=True, ge=1)
    priority: TriagePriority | None


class TriageCategoryChoice(BaseModel):
    id: UUID
    name: str


class TriageResponse(TriageSuggestion):
    suggested_routing_department: RoutingDepartment | None = None
    visual_status: Literal["ANALYZED", "NO_CLEAR_FINDINGS", "NO_USABLE_IMAGES", "UNAVAILABLE"] | None = None
    visual_findings: list[TriageObservation] = Field(default_factory=list)
    suggested_category: TriageCategoryChoice | None = None
    suggested_checklist: list[str] = Field(default_factory=list)
    suggested_materials: list[str] = Field(default_factory=list)


class CopilotDraft(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    summary: list[Annotated[str, Field(min_length=3, max_length=220)]] = Field(min_length=1, max_length=3)
    draft_reply: str = Field(min_length=3, max_length=650)
    source_numbers: list[Annotated[int, Field(strict=True, ge=1)]] = Field(min_length=1, max_length=5)


class CopilotSource(BaseModel):
    source_id: UUID
    version: int
    kind: Literal["request", "message", "work_order", "policy"]
    title: str
    excerpt: str
    section: str | None = None


ResidentSentiment = Literal["CALM", "FRUSTRATED", "ANGRY"]
EscalationRisk = Literal["LOW", "MEDIUM", "HIGH"]


class CopilotResponse(BaseModel):
    request_version: int
    summary: list[str]
    draft_reply: str
    sources: list[CopilotSource]
    resident_sentiment: ResidentSentiment = "CALM"
    escalation_risk: EscalationRisk = "LOW"
    escalation_signals: list[str] = Field(default_factory=list)
    detected_resident_language: str = "vi"
