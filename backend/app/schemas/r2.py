from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.repair_appointments import AppointmentView


ServiceRequestStatus = Literal[
    "NEW", "TRIAGED", "IN_PROGRESS", "WAITING_INFO", "RESOLVED", "CLOSED", "CANCELLED",
]
RoutingDepartment = Literal["TECHNICAL", "CSKH_DIRECT", "CLEANING", "SECURITY"]


class ApiModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class InputModel(BaseModel):
    @field_validator("*", mode="before")
    @classmethod
    def strip_text_inputs(cls, value):
        return value.strip() if isinstance(value, str) else value


class ServiceRequestCreate(InputModel):
    category_id: UUID
    building_id: UUID
    unit_id: UUID | None = None
    title: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=3, max_length=4000)
    priority: Literal["LOW", "MEDIUM", "HIGH", "URGENT"] = "MEDIUM"
    linked_request_id: UUID | None = None
    link_type: Literal["DUPLICATE", "SPLIT", "MERGED"] | None = None
    link_reason: str | None = Field(default=None, min_length=3, max_length=500)

    @model_validator(mode="after")
    def validate_link(self):
        supplied = (self.linked_request_id, self.link_type, self.link_reason)
        if any(value is not None for value in supplied) and not all(value is not None for value in supplied):
            raise ValueError("linked_request_id, link_type and link_reason must be supplied together")
        return self


class ResidentRecheckView(ApiModel):
    id: UUID
    state: Literal['PENDING', 'ACCEPTED', 'CLOSED', 'REDISPATCH']
    message: str
    requested_at: datetime
    photo_id: UUID | None = None
    review_note: str | None = None
    work_order_id: UUID | None = None


class RequestAttentionSignal(ApiModel):
    code: Literal["SLA_OVERDUE", "COMPLAINT_OPEN", "RECHECK_PENDING"]
    since: datetime
    source_id: UUID
    reason: str | None = None


class WorkflowEventView(ApiModel):
    id: UUID
    event_type: str
    action: str
    resource_type: str
    actor_name: str | None = None
    summary: str
    reason: str | None = None
    created_at: datetime


class ServiceRequestView(ApiModel):
    id: UUID
    code: str
    tenant_id: UUID
    site_id: UUID
    building_id: UUID
    unit_id: UUID | None
    category_id: UUID
    category_code: str | None = None
    category_name: str | None = None
    linked_request_id: UUID | None
    linked_request_code: str | None = None
    linked_request_status: ServiceRequestStatus | None = None
    linked_request_version: int | None = None
    linked_request_result: str | None = None
    link_type: str | None
    link_reason: str | None
    title: str
    description: str
    priority: str
    status: str
    created_at: datetime | None = None
    sla_started_at: datetime
    sla_duration_minutes: int
    sla_deadline: datetime
    sla_breached_at: datetime | None
    sla_paused: bool = False
    owner_account_id: UUID
    owner_name: str | None = None
    created_by_name: str | None = None
    building_name: str | None = None
    unit_number: str | None = None
    resolved_at: datetime | None
    closed_at: datetime | None
    csat_score: int | None
    version: int
    resident_recheck: ResidentRecheckView | None = None
    request_location: str | None = None
    complaint_open: bool = False
    copilot_enabled: bool = False
    has_cleaning_evidence: bool = False
    attention_signals: list[RequestAttentionSignal] = Field(default_factory=list)
    workflow_events: list[WorkflowEventView] = Field(default_factory=list)
    routing_department: RoutingDepartment | None = None
    routing_status: str | None = None
    routing_assignee_id: UUID | None = None
    routing_assignee_name: str | None = None
    routing_note: str | None = None
    routing_result_summary: str | None = None
    routing_rework_reason: str | None = None
    routing_started_at: datetime | None = None
    routing_resolved_at: datetime | None = None
    routing_resolved_by_name: str | None = None
    repair_appointment: AppointmentView | None = None


class ServiceRequestListItem(ApiModel):
    id: UUID
    code: str
    title: str
    unit_id: UUID | None
    unit_number: str | None
    building_id: UUID
    building_code: str
    building_name: str
    status: ServiceRequestStatus
    priority: Literal["LOW", "MEDIUM", "HIGH", "URGENT"]
    sla_deadline: datetime
    sla_paused: bool = False
    created_at: datetime
    category_code: str | None = None
    category_name: str | None = None
    owner_name: str | None = None
    work_order_count: int = 0
    active_work_order_status: str | None = None
    active_work_order_assignment_pending: bool = False
    active_work_order_needs_redispatch: bool = False
    active_work_order_has_rework: bool = False
    routing_department: RoutingDepartment | None = None
    routing_status: str | None = None
    routing_assignee_name: str | None = None
    is_routing_assignee: bool = False
    routing_note: str | None = None
    routing_result_summary: str | None = None
    routing_rework_reason: str | None = None
    repair_appointment_status: str | None = None
    repair_appointment_starts_at: datetime | None = None
    repair_appointment_ends_at: datetime | None = None
    version: int | None = None


class DuplicateSuggestion(BaseModel):
    id: UUID
    version: int
    code: str
    title: str
    created_at: datetime
    status: ServiceRequestStatus
    reason_codes: list[Literal["SIMILAR_DESCRIPTION", "SAME_UNIT", "SAME_REPORTED_AREA"]]


class DuplicateSuggestions(BaseModel):
    request_version: int
    items: list[DuplicateSuggestion]


class DuplicateLinkCommand(InputModel):
    expected_version: int = Field(ge=1)
    linked_request_id: UUID | None
    expected_linked_version: int | None = Field(default=None, ge=1)
    reason: str = Field(min_length=3, max_length=500)

    @model_validator(mode="after")
    def validate_target_version(self):
        if (self.linked_request_id is None) != (self.expected_linked_version is None):
            raise ValueError("Cần phiên bản của phản ánh được chọn.")
        return self


class ServiceRequestListResponse(BaseModel):
    items: list[ServiceRequestListItem]
    page: int
    page_size: int
    total: int
    status_counts: dict[str, int] | None = None


class ServiceRequestFormBuilding(ApiModel):
    id: UUID
    code: str
    name: str


class ServiceRequestFormCategory(ApiModel):
    id: UUID
    code: str
    name: str
    building_id: UUID | None


class ServiceRequestFormUnit(ApiModel):
    id: UUID
    unit_number: str
    building_id: UUID


class ServiceRequestFormOptions(ApiModel):
    buildings: list[ServiceRequestFormBuilding]
    categories: list[ServiceRequestFormCategory]
    units: list[ServiceRequestFormUnit]


class TriageRequest(InputModel):
    expected_version: int = Field(ge=1)
    owner_account_id: UUID
    priority: Literal["LOW", "MEDIUM", "HIGH", "URGENT"]
    category_id: UUID | None = None
    routing_department: RoutingDepartment | None = None
    routing_assignee_id: UUID | None = None
    routing_note: str | None = Field(default=None, max_length=1000)


class DepartmentActionRequest(InputModel):
    expected_version: int = Field(ge=1)
    action: Literal["START", "RESOLVE", "REQUEST_REWORK"]
    result_summary: str | None = Field(default=None, min_length=3, max_length=2000)
    reason: str | None = Field(default=None, min_length=3, max_length=500)

    @model_validator(mode="after")
    def validate_action_fields(self):
        if self.action == "RESOLVE" and not (self.result_summary or "").strip():
            raise ValueError("Cần nhập kết quả xử lý trước khi hoàn tất.")
        if self.action == "REQUEST_REWORK" and not (self.reason or "").strip():
            raise ValueError("Cần nhập lý do khi yêu cầu bộ phận xử lý lại.")
        return self


class ChecklistTemplateItem(InputModel):
    label: str = Field(min_length=2, max_length=300)
    required: bool = True


class WorkOrderCreate(InputModel):
    title: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=3, max_length=4000)
    checklist: list[ChecklistTemplateItem] = Field(min_length=1, max_length=50)
    recheck_id: UUID | None = None
    replaces_work_order_id: UUID | None = None

    @model_validator(mode="after")
    def validate_replacement(self):
        if self.replaces_work_order_id and not self.recheck_id:
            raise ValueError("Phiếu thay thế phải có lượt kiểm tra lại.")
        return self


class WorkOrderAssign(InputModel):
    assignee_id: UUID
    expected_version: int = Field(ge=1)
    expected_skill_rule_version: int | None = Field(default=None, ge=0)
    expected_skill_source: str | None = Field(default=None, max_length=200)
    dispatch_preview: str | None = Field(default=None, max_length=2048)


class WorkOrderSkillRequirement(ApiModel):
    version: int = 0
    code: str | None = None
    name: str | None = None


class VersionCommand(InputModel):
    expected_version: int = Field(ge=1)


class ReasonCommand(VersionCommand):
    reason: str = Field(min_length=3, max_length=500)


class ChecklistUpdate(VersionCommand):
    is_completed: bool
    result: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def require_result_when_completed(self):
        if self.is_completed and not (self.result or "").strip():
            raise ValueError("A completed checklist item requires a result")
        return self


class WorkOrderSubmit(VersionCommand):
    result_summary: str = Field(min_length=3, max_length=4000)


class WorkOrderAccept(VersionCommand):
    mode: Literal["PROXY", "TECHNICAL"]
    reason: str | None = Field(default=None, max_length=500)
    evidence_id: UUID | None = None

    @model_validator(mode="after")
    def validate_proxy_evidence(self):
        if self.mode == "PROXY" and (not (self.reason or "").strip() or self.evidence_id is None):
            raise ValueError("Proxy acceptance requires reason and evidence_id")
        return self


class WorkOrderClose(VersionCommand):
    csat_score: int | None = Field(default=None, ge=1, le=5)


class ServiceRequestClose(WorkOrderClose):
    resident_result: str | None = Field(default=None, max_length=2000)
    resident_photo_id: UUID | None = None
    expected_linked_version: int | None = Field(default=None, ge=1)


class ChecklistItemView(ApiModel):
    id: UUID
    position: int
    label: str
    is_required: bool
    is_completed: bool
    result: str | None
    version: int


class WorkOrderView(ApiModel):
    building_name: str | None = None
    unit_number: str | None = None
    priority: str | None = None
    repair_appointment_status: str | None = None
    repair_appointment_starts_at: datetime | None = None
    repair_appointment_ends_at: datetime | None = None
    resident_recheck_photo_id: UUID | None = None
    resident_recheck_id: UUID | None = None
    cancelled_reason: str | None = None
    id: UUID
    code: str
    tenant_id: UUID
    site_id: UUID
    building_id: UUID
    service_request_id: UUID | None
    maintenance_occurrence_id: UUID | None
    asset_id: UUID | None
    asset_snapshot: dict | None
    title: str
    description: str
    status: str
    assigned_to_id: UUID | None
    assigned_to_name: str | None = None
    accepted_by_name: str | None = None
    assignment_pending: bool = False
    assignment_needs_redispatch: bool = False
    maintenance_deferred_until: datetime | None = None
    assignment_skill_requirement: WorkOrderSkillRequirement | None = None
    assignment_skill_source: str | None = None
    acceptance_mode: str | None
    acceptance_reason: str | None
    acceptance_evidence_id: UUID | None
    result_summary: str | None
    rework_reason: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    completed_at: datetime | None
    closed_at: datetime | None
    version: int
    checklist: list[ChecklistItemView]
    evidence_count: int


class WorkOrderDispatchRecommendation(BaseModel):
    rank: int = Field(ge=1, le=3)
    active_orders: int = Field(ge=0)
    pending_offers: int = Field(ge=0)
    score: float | None = None
    breakdown: dict[str, float] | None = None
    history_samples: int = 0
    same_area: bool = False
    urgent_orders: int = 0
    rationale: str | None = None


class WorkOrderAssigneeView(ApiModel):
    id: UUID
    full_name: str
    role: Literal["cskh", "technical_lead", "technician", "cleaning", "security"]
    eligible: bool | None = None
    reason: str | None = None
    shift_ends_at: datetime | None = None
    recommendation: WorkOrderDispatchRecommendation | None = None
    dispatch_preview: str | None = None


class MaintenanceOccurrenceListItem(ApiModel):
    id: UUID
    asset_id: UUID
    plan_id: UUID
    due_at: datetime
    status: str
    defer_until: datetime | None
    defer_reason: str | None
    completed_at: datetime | None
    work_order_id: UUID | None
    version: int


class MaintenanceOccurrenceListResponse(BaseModel):
    items: list[MaintenanceOccurrenceListItem]


class CostLineCreate(InputModel):
    description: str = Field(min_length=2, max_length=300)
    amount_vnd: int = Field(gt=0, le=2_000_000_000)
    cost_bearer: Literal["RESIDENT", "MANAGEMENT"]
    evidence_attachment_id: UUID | None = None

    @field_validator("amount_vnd", mode="before")
    @classmethod
    def reject_non_integer_money(cls, value):
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError("amount_vnd must be an integer")
        return value


class CostLineView(ApiModel):
    id: UUID
    work_order_id: UUID
    description: str
    amount_vnd: int
    cost_bearer: str
    status: str
    evidence_attachment_id: UUID | None
    version: int
    pending_charge_id: UUID | None = None


class ChargeDecision(VersionCommand):
    decision: Literal["APPROVE", "REJECT"]
    reason: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def rejection_requires_reason(self):
        if self.decision == "REJECT" and not (self.reason or "").strip():
            raise ValueError("A rejected charge requires a reason")
        return self


class ChargePost(VersionCommand):
    posting_reference: str = Field(min_length=3, max_length=100)


class PendingChargeView(ApiModel):
    id: UUID
    cost_line_id: UUID
    status: str
    submitted_by_id: UUID
    reviewed_by_id: UUID | None
    reviewed_at: datetime | None
    review_reason: str | None
    posted_at: datetime | None
    version: int


class AttachmentView(ApiModel):
    id: UUID
    created_at: datetime
    work_order_id: UUID
    evidence_stage: Literal["BEFORE", "AFTER", "GENERAL"] = "GENERAL"
    original_name: str
    mime_type: str
    size_bytes: int
    sha256: str


class ServiceRequestAttachmentView(ApiModel):
    id: UUID
    service_request_id: UUID
    original_name: str
    mime_type: str
    size_bytes: int
    sha256: str
    created_at: datetime


class SignedAttachmentLink(BaseModel):
    url: str
    expires_at: datetime


class AssetCreate(InputModel):
    building_id: UUID
    unit_id: UUID | None = None
    code: str = Field(min_length=2, max_length=30, pattern=r"^[A-Z0-9][A-Z0-9_-]*$", description='Mã loại tài sản; hệ thống cấp AST-{loại}-{số thứ tự}.')
    name: str = Field(min_length=2, max_length=200)
    description: str = Field(default="", max_length=4000)


class AssetView(ApiModel):
    id: UUID
    tenant_id: UUID
    site_id: UUID
    building_id: UUID
    unit_id: UUID | None
    code: str
    name: str
    description: str
    serial: str | None = None
    location: str | None = None
    warranty_until: date | None = None
    inspection_due_on: date | None = None
    status: str
    version: int


class MaintenanceHistoryView(ApiModel):
    id: UUID
    asset_id: UUID
    occurrence_id: UUID
    work_order_id: UUID
    performed_by_id: UUID
    accepted_by_id: UUID
    result_summary: str
    completed_at: datetime


class MaintenanceHistoryListResponse(BaseModel):
    items: list[MaintenanceHistoryView]


class MaintenancePlanCreate(InputModel):
    asset_id: UUID
    code: str = Field(min_length=2, max_length=50, pattern=r"^[A-Z0-9][A-Z0-9_-]*$")
    title: str = Field(min_length=3, max_length=200)
    interval_days: int = Field(ge=1, le=3650)
    next_due_at: datetime
    checklist: list[ChecklistTemplateItem] = Field(min_length=1, max_length=50)
    evidence_required: bool = True

    @field_validator("next_due_at")
    @classmethod
    def require_timezone(cls, value: datetime):
        if value.tzinfo is None:
            raise ValueError("next_due_at must include a timezone")
        return value


class MaintenancePlanView(ApiModel):
    id: UUID
    tenant_id: UUID
    site_id: UUID
    building_id: UUID
    asset_id: UUID
    code: str
    title: str
    interval_days: int
    next_due_at: datetime
    checklist_template: list
    evidence_required: bool
    is_active: bool
    version: int


class MaintenanceDefer(VersionCommand):
    defer_until: datetime
    reason: str = Field(min_length=3, max_length=500)

    @field_validator("defer_until")
    @classmethod
    def require_timezone(cls, value: datetime):
        if value.tzinfo is None:
            raise ValueError("defer_until must include a timezone")
        return value


class SchedulerRun(InputModel):
    as_of: datetime

    @field_validator("as_of")
    @classmethod
    def require_timezone(cls, value: datetime):
        if value.tzinfo is None:
            raise ValueError("as_of must include a timezone")
        return value


class SchedulerOccurrenceView(ApiModel):
    occurrence_id: UUID
    work_order_id: UUID | None
    plan_id: UUID
    due_at: datetime
    replayed: bool


class SchedulerRunView(BaseModel):
    items: list[SchedulerOccurrenceView]


class SlaRun(InputModel):
    as_of: datetime

    @field_validator("as_of")
    @classmethod
    def require_timezone(cls, value: datetime):
        if value.tzinfo is None:
            raise ValueError("as_of must include a timezone")
        return value


class SlaRunView(BaseModel):
    breached_request_ids: list[UUID]
