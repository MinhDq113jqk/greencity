from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator


AppointmentStatus = Literal["PROPOSED", "RESCHEDULE_REQUESTED", "CONFIRMED", "CANCELLED"]
BusySlotKind = Literal["PERSONAL", "TRAINING", "SECURITY", "CLEANING", "REPAIR_APPOINTMENT", "UNIT_APPOINTMENT"]


class AppointmentInputModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @field_validator("*", mode="before")
    @classmethod
    def strip_text_inputs(cls, value):
        return value.strip() if isinstance(value, str) else value


class AppointmentView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    service_request_id: UUID
    unit_id: UUID
    unit_number: str | None = None
    building_id: UUID
    work_order_id: UUID | None = None
    assigned_staff_id: UUID
    assigned_staff_name: str | None = None
    proposed_by_id: UUID
    proposed_by_name: str | None = None
    starts_at: datetime
    ends_at: datetime
    status: AppointmentStatus
    staff_note: str | None = None
    resident_requested_starts_at: datetime | None = None
    resident_requested_ends_at: datetime | None = None
    resident_note: str | None = None
    confirmed_by_name: str | None = None
    confirmed_at: datetime | None = None
    cancelled_at: datetime | None = None
    cancel_reason: str | None = None
    version: int
    created_at: datetime
    updated_at: datetime


class AppointmentProposeInput(AppointmentInputModel):
    assigned_staff_id: UUID
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    work_order_id: UUID | None = None
    note: str | None = Field(default=None, max_length=500)
    expected_version: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def validate_window(self):
        if self.ends_at <= self.starts_at:
            raise ValueError("Giờ kết thúc phải sau giờ bắt đầu.")
        return self


class AppointmentCancelInput(AppointmentInputModel):
    expected_version: int = Field(ge=1)
    reason: str = Field(min_length=3, max_length=500)


class ResidentAppointmentConfirmInput(AppointmentInputModel):
    expected_version: int = Field(ge=1)
    note: str | None = Field(default=None, max_length=500)


class ResidentAppointmentRescheduleInput(AppointmentInputModel):
    expected_version: int = Field(ge=1)
    preferred_starts_at: AwareDatetime
    preferred_ends_at: AwareDatetime
    reason: str = Field(min_length=3, max_length=500)

    @model_validator(mode="after")
    def validate_window(self):
        if self.preferred_ends_at <= self.preferred_starts_at:
            raise ValueError("Giờ kết thúc mong muốn phải sau giờ bắt đầu.")
        return self


class AppointmentStaffCandidate(BaseModel):
    id: UUID
    full_name: str
    role: str
    is_primary_assignee: bool = False


class AppointmentTimeSlot(BaseModel):
    starts_at: datetime
    ends_at: datetime


class AppointmentShiftWindow(AppointmentTimeSlot):
    label: str


class AppointmentBusySlot(AppointmentTimeSlot):
    kind: BusySlotKind
    label: str


class AppointmentAvailabilityResponse(BaseModel):
    day: date
    staff_id: UUID
    staff_name: str
    has_roster_shifts: bool
    shifts: list[AppointmentShiftWindow]
    busy_slots: list[AppointmentBusySlot]
    suggested_slots: list[AppointmentTimeSlot]
    candidates: list[AppointmentStaffCandidate]
