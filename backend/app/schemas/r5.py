from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class ApiModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


DeliveryStatus = Literal["PENDING", "PROCESSING", "RETRY_SCHEDULED", "PUBLISHED", "DEAD_LETTER"]


class NotificationView(ApiModel):
    id: UUID
    domain_event_id: UUID
    template_code: str
    template_snapshot: dict
    delivery_status: DeliveryStatus
    delivered_at: datetime | None
    read_at: datetime | None
    acknowledged_at: datetime | None = None
    last_error: str | None
    created_at: datetime
    requires_work: bool = False


class NotificationListResponse(BaseModel):
    items: list[NotificationView]
    as_of: datetime | None = None


class OutboxEventView(ApiModel):
    id: UUID
    event_type: str
    resource_type: str
    resource_id: UUID
    correlation_id: UUID
    delivery_status: DeliveryStatus
    attempt_count: int
    next_attempt_at: datetime
    last_error: str | None
    created_at: datetime
    published_at: datetime | None


class OutboxEventListResponse(BaseModel):
    items: list[OutboxEventView]
    as_of: datetime | None = None


class AuditEventView(ApiModel):
    id: UUID
    actor_account_id: UUID | None
    event_type: str
    action: str
    resource_type: str
    resource_id: UUID
    building_id: UUID | None
    before_data: dict | None
    after_data: dict | None
    reason: str | None
    correlation_id: UUID
    created_at: datetime


class AuditEventListResponse(BaseModel):
    items: list[AuditEventView]


DashboardMetric = Literal[
    "sla_overdue",
    "maintenance_due",
    "cleaning_rework",
    "weekly_cleaning_task_rework",
    "weekly_cleaning_request_rework",
    "sla_overdue_rate",
    "weekly_request_increase",
    "weekly_debt_recovery",
    "weekly_high_incidents",
    "open_incidents",
    "ar_debt",
    "ar_overdue",
]


class DashboardBuildingOption(BaseModel):
    id: UUID
    code: str
    name: str


class DashboardPreviousSnapshot(BaseModel):
    sla_overdue_count: int
    maintenance_due_count: int
    cleaning_rework_count: int
    open_incident_count: int
    ar_debt_vnd: int


class DashboardTrendPoint(BaseModel):
    date: date
    requests_opened: int
    requests_resolved: int
    incidents_opened: int
    cleaning_reworks: int


class DashboardSupportCareSummary(BaseModel):
    window_days: int
    total_chats: int
    open_chats: int
    closed_chats: int
    avg_first_response_minutes: float | None = None
    converted_request_count: int
    conversion_rate_pct: float | None = None
    total_calls: int
    missed_calls: int
    csat_count: int
    avg_csat_score: float | None = None
    confirmed_appointments_count: int
    pending_appointments_count: int


class DashboardView(BaseModel):
    """A read-only, server-scoped operational snapshot at one UTC cutoff."""

    as_of: datetime
    sla_overdue_count: int
    maintenance_due_count: int
    cleaning_rework_count: int
    open_incident_count: int
    ar_debt_vnd: int
    building_id: UUID | None = None
    previous_as_of: datetime | None = None
    previous: DashboardPreviousSnapshot | None = None
    open_request_count: int | None = None
    high_incident_count: int | None = None
    debtor_account_count: int | None = None
    overdue_invoice_debt_vnd: int | None = None
    overdue_invoice_count: int | None = None
    buildings: list[DashboardBuildingOption] | None = None
    trend: list[DashboardTrendPoint] | None = None
    support_care: DashboardSupportCareSummary | None = None


class DashboardDrillDownItem(BaseModel):
    metric: DashboardMetric
    resource_type: str
    resource_id: UUID
    building_id: UUID
    reference: str
    title: str
    status: str | None
    occurred_at: datetime
    amount_vnd: int | None = None


class DashboardDrillDownResponse(BaseModel):
    as_of: datetime
    metric: DashboardMetric
    items: list[DashboardDrillDownItem]
    numerator: str | None = None
    denominator: str | None = None
    total: int | None = None
    page: int | None = None
    page_size: int | None = None
    has_more: bool | None = None
