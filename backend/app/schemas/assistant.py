from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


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
    priority: Literal["LOW", "MEDIUM", "HIGH", "URGENT"] | None
    evidence: str | None = Field(min_length=1, max_length=300)
    follow_up_question: str | None = Field(min_length=1, max_length=300)
