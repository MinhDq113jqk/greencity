from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class UtilityBillThreshold(BaseModel):
    model_config = ConfigDict(extra="forbid")

    increase_percent: int = Field(gt=0, le=10000)
    increase_vnd: int = Field(gt=0, le=999999999999)


class UtilityBillAlertPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = False
    electricity: UtilityBillThreshold = Field(default_factory=lambda: UtilityBillThreshold(increase_percent=25, increase_vnd=100000))
    water: UtilityBillThreshold = Field(default_factory=lambda: UtilityBillThreshold(increase_percent=25, increase_vnd=50000))
    recipient_roles: list[Literal["director", "accountant", "admin"]] = Field(
        default_factory=lambda: ["director", "accountant"], min_length=1, max_length=3,
    )

    @field_validator("recipient_roles")
    @classmethod
    def unique_roles(cls, roles):
        if len(set(roles)) != len(roles):
            raise ValueError("Recipient roles must be unique.")
        return roles


class UtilityBillAlertSettingInput(UtilityBillAlertPolicy):
    expected_version: int = Field(ge=0)
