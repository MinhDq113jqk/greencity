from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, Uuid
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class AssistantRateLimit(Base):
    __tablename__ = "assistant_rate_limits"

    account_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("greencity.accounts.id", ondelete="CASCADE"), primary_key=True,
    )
    requests: Mapped[list[datetime]] = mapped_column(ARRAY(DateTime(timezone=True)), nullable=False)
