from datetime import datetime
from uuid import UUID

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKeyConstraint, Index, Integer, String, Text, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, IdentityTimestampMixin


class SupportCall(IdentityTimestampMixin, Base):
    __tablename__ = "support_calls"
    __table_args__ = (
        ForeignKeyConstraint(
            ["chat_id", "tenant_id", "site_id"],
            ["greencity.support_chats.id", "greencity.support_chats.tenant_id", "greencity.support_chats.site_id"],
            name="fk_support_calls_chat_scope", ondelete="CASCADE",
        ),
        CheckConstraint("caller_side IN ('resident', 'staff')", name="caller_side"),
        Index("uq_support_calls_open_chat", "chat_id", unique=True, postgresql_where=text("ended_at IS NULL")),
        Index("ix_support_calls_chat_history", "chat_id", "created_at"),
        Index("ix_support_calls_live_site", "tenant_id", "site_id", "ended_at"),
    )

    chat_id: Mapped[UUID] = mapped_column(Uuid)
    tenant_id: Mapped[UUID] = mapped_column(Uuid)
    site_id: Mapped[UUID] = mapped_column(Uuid)
    resident_id: Mapped[UUID] = mapped_column(Uuid)
    staff_id: Mapped[UUID] = mapped_column(Uuid)
    caller_side: Mapped[str] = mapped_column(String(8))
    offer: Mapped[str | None] = mapped_column(Text)
    answer: Mapped[str | None] = mapped_column(Text)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resident_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    staff_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    end_reason: Mapped[str | None] = mapped_column(String(20))
    duration_seconds: Mapped[int | None] = mapped_column(Integer)
    event_logged: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
