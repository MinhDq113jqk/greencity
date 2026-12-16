from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

WorkflowRouteType = Literal[
    "ASSISTANT_HELP",
    "POLICY_RAG",
    "UNIT_BILLING",
    "UTILITY_CONSUMPTION",
    "MY_REQUESTS",
    "MY_PARCELS",
    "SHIFT_QUEUE",
    "COMMERCIAL_DIRECTORY",
    "MERCHANT_WORKSPACE",
    "CSKH_TRIAGE_AGENT",
    "FINANCE_ANALYSIS_AGENT",
    "TECHNICAL_MAINT_AGENT",
    "SECURITY_SHIFT_AGENT",
    "COMMERCIAL_OPS_AGENT",
    "EXECUTIVE_SUMMARY_AGENT",
    "ACTION_PROPOSAL",
    "ABSTAIN",
]


class ConversationTurn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=2000)


class WorkflowConverseInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    query: str = Field(min_length=1, max_length=2000)
    unit_id: UUID | None = None
    history: list[ConversationTurn] = Field(default_factory=list, max_length=8)
    conversation_id: UUID | None = None
    expected_version: int | None = Field(default=None, ge=1)


class RouterSubtask(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    route: WorkflowRouteType
    focused_query: str = Field(min_length=1, max_length=500)


class RouterPlanDraft(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    reasoning: str = Field(min_length=1, max_length=500)
    standalone_query: str = Field(min_length=1, max_length=600)
    subtasks: list[RouterSubtask] = Field(min_length=1, max_length=3)


class GeneratorDraft(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    thoughts: str = Field(min_length=1, max_length=500)
    reply: str = Field(min_length=1, max_length=3000)
    citation_numbers: list[Annotated[int, Field(strict=True, ge=1, le=10)]] = Field(
        default_factory=list, max_length=6
    )


class WorkflowCitation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: str
    id: str
    title: str
    version: int = Field(ge=1)
    section: str | None = None
    effective_at: datetime | None = None
    excerpt: str | None = None
    parent_excerpt: str | None = None


class ProposedAction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["CREATE_SERVICE_REQUEST", "HANDOFF_TO_CSKH", "OPEN_TAB", "CREATE_AMENITY_PROPOSAL"]
    requires_confirmation: bool = True
    target_tab: str | None = None
    unit_id: UUID | None = None
    unit_number: str | None = None
    category_id: UUID | None = None
    category_name: str | None = None
    commercial_category: str | None = None
    target_building_id: UUID | None = None
    priority: Literal["LOW", "MEDIUM", "HIGH", "URGENT"] | None = None
    title: str | None = None
    description: str | None = None


class WorkflowEvaluation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["PASS", "REFINED", "DETERMINISTIC_FALLBACK"]
    iterations: int = Field(ge=0, le=3)
    verified_facts: bool = True
    feedback_applied: str | None = None


GraphCheckpointStatus = Literal[
    "IDLE",
    "COLLECTING_SLOTS",
    "AWAITING_APPROVAL",
    "EXECUTED",
    "CANCELLED",
]


class WorkflowCheckpoint(BaseModel):
    model_config = ConfigDict(extra="forbid")

    checkpoint_id: str = Field(min_length=1, max_length=80)
    node: Literal["slot_collector", "human_approval", "completed", "cancelled"]
    status: GraphCheckpointStatus
    action_kind: Literal["CREATE_SERVICE_REQUEST", "HANDOFF_TO_CSKH", "CREATE_AMENITY_PROPOSAL"]
    missing_slots: list[Literal["unit_id", "issue_detail", "proposal_detail"]] = Field(default_factory=list)
    available_units: list[dict[str, str]] = Field(default_factory=list)
    collected_slots: dict[str, Any] = Field(default_factory=dict)
    created_request_id: UUID | None = None
    created_request_code: str | None = None
    created_proposal_id: UUID | None = None
    created_proposal_code: str | None = None


class WorkflowToolCard(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tool_name: str = Field(min_length=1, max_length=60)
    title: str = Field(min_length=1, max_length=200)
    state: Literal["output-available", "approval-requested", "approval-responded", "output-denied"]
    summary: str = Field(min_length=1, max_length=600)
    items: list[dict[str, Any]] = Field(default_factory=list)


class WorkflowStepEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    step: str = Field(min_length=1, max_length=60)
    label: str = Field(min_length=1, max_length=240)
    status: Literal["running", "completed"]


class WorkflowConverseResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reply: str = Field(min_length=1)
    detected_language: str
    standalone_query: str
    routes: list[WorkflowRouteType]
    citations: list[WorkflowCitation] = Field(default_factory=list)
    proposed_action: ProposedAction | None = None
    evaluation: WorkflowEvaluation
    retrieval_strategy: str | None = None
    transformed_queries: list[str] = Field(default_factory=list)
    checkpoint: WorkflowCheckpoint | None = None
    tool_cards: list[WorkflowToolCard] = Field(default_factory=list)
    steps: list[WorkflowStepEvent] = Field(default_factory=list)
    conversation_id: UUID | None = None
    conversation_version: int | None = None
    agent_code: str | None = None
    reranker: str | None = None
    citation_verified: bool = True


class WorkflowResumeInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    conversation_id: UUID
    expected_version: int = Field(ge=1)
    checkpoint_id: str = Field(min_length=1, max_length=80)
    decision: Literal["APPROVE", "CANCEL"]
    title: str | None = Field(default=None, min_length=3, max_length=200)
    description: str | None = Field(default=None, min_length=3, max_length=2000)
    priority: Literal["LOW", "MEDIUM", "HIGH", "URGENT"] | None = None
    unit_id: UUID | None = None
    category_id: UUID | None = None
    commercial_category: str | None = Field(default=None, max_length=40)


class WorkflowResumeResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conversation_id: UUID
    conversation_version: int = Field(ge=1)
    reply: str = Field(min_length=1)
    checkpoint: WorkflowCheckpoint
    tool_card: WorkflowToolCard | None = None
    created_request_id: UUID | None = None
    created_request_code: str | None = None
    created_proposal_id: UUID | None = None
    created_proposal_code: str | None = None
    citations: list[WorkflowCitation] = Field(default_factory=list)
