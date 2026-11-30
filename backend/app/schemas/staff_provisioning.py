from datetime import datetime
from typing import Annotated

from pydantic import AwareDatetime, Field, StringConstraints

from app.schemas.resident_portal import PortalInput


class HeadDesignation(PortalInput):
    enabled: bool
    reason: str = Field(min_length=3, max_length=300)


class StaffInvitationAction(PortalInput):
    expected_version: int = Field(gt=0)
    reason: str = Field(min_length=3, max_length=300)


class StaffCounterDelivery(StaffInvitationAction):
    verification_reference: str = Field(min_length=3, max_length=300)


Skill = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


class StaffOnboardingProfile(PortalInput):
    expected_version: int | None = Field(default=None, gt=0)
    team: str = Field(min_length=3, max_length=80)
    position: str = Field(min_length=3, max_length=80)
    territory: str = Field(min_length=2, max_length=80)
    skills: list[Skill] = Field(min_length=1, max_length=30)


class StaffOnboardingShift(PortalInput):
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    required_skill: Skill
    task: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=2000)]
