from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Index, Integer, String, UniqueConstraint, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, IdentityTimestampMixin
from app.models.resident_portal import PortalScope, portal_scope


class SupportChat(IdentityTimestampMixin, PortalScope, Base):
    __tablename__ = "support_chats"
    __table_args__ = portal_scope(__tablename__) + (
        ForeignKeyConstraint(
            ["staff_id", "tenant_id"], ["greencity.accounts.id", "greencity.accounts.tenant_id"],
            name="fk_support_chats_staff", ondelete="RESTRICT",
        ),
        CheckConstraint(
            "last_sequence >= 0 AND resident_read_sequence >= 0 AND staff_read_sequence >= 0",
            name="sequence_bounds",
        ),
        CheckConstraint(
            "last_sender_kind IS NULL OR last_sender_kind IN ('resident', 'staff', 'system')",
            name="last_sender_kind",
        ),
        CheckConstraint(
            "csat_score IS NULL OR (csat_score >= 1 AND csat_score <= 5)",
            name="csat_score",
        ),
        CheckConstraint(
            "(csat_score IS NULL AND csat_comment IS NULL AND csat_submitted_at IS NULL) "
            "OR (csat_score IS NOT NULL AND csat_submitted_at IS NOT NULL)",
            name="csat_fields",
        ),
        Index(
            "uq_support_chats_open", "tenant_id", "site_id", "account_id", "unit_id",
            unique=True, postgresql_where=text("closed_at IS NULL"),
        ),
        Index("ix_support_chats_queue", "tenant_id", "site_id", "closed_at", "created_at"),
        Index("ix_support_chats_staff", "tenant_id", "site_id", "staff_id", "closed_at"),
        Index("ix_support_chats_linked_request", "linked_service_request_id"),
    )

    building_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    unit_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    staff_id: Mapped[UUID | None] = mapped_column(Uuid)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_sequence: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    resident_read_sequence: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    staff_read_sequence: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    last_message_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_message_preview: Mapped[str | None] = mapped_column(String(240))
    last_sender_kind: Mapped[str | None] = mapped_column(String(8))
    linked_service_request_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("greencity.service_requests.id", name="fk_support_chats_linked_service_request", ondelete="SET NULL"),
        nullable=True,
    )
    first_staff_reply_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    csat_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    csat_comment: Mapped[str | None] = mapped_column(String(500), nullable=True)
    csat_submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SupportChatMessage(IdentityTimestampMixin, Base):
    __tablename__ = "support_chat_messages"
    __table_args__ = (
        UniqueConstraint("chat_id", "sequence", name="uq_support_chat_messages_sequence"),
        UniqueConstraint("chat_id", "sender_id", "client_message_id", name="uq_support_chat_messages_retry"),
        CheckConstraint("sender_kind IN ('resident', 'staff')", name="sender_kind"),
        CheckConstraint("message_kind IN ('text', 'image', 'call_event', 'system')", name="message_kind"),
        CheckConstraint(
            "(message_kind != 'image' AND attachment_name IS NULL AND attachment_storage_key IS NULL "
            "AND attachment_mime_type IS NULL AND attachment_size_bytes IS NULL AND attachment_sha256 IS NULL) "
            "OR (message_kind = 'image' AND attachment_name IS NOT NULL AND attachment_storage_key IS NOT NULL "
            "AND attachment_mime_type IN ('image/jpeg', 'image/png') AND attachment_size_bytes > 0 "
            "AND attachment_sha256 IS NOT NULL)",
            name="attachment_fields",
        ),
        Index("ix_support_chat_messages_sender_time", "sender_id", "created_at"),
    )

    chat_id: Mapped[UUID] = mapped_column(ForeignKey("greencity.support_chats.id", ondelete="CASCADE"))
    sender_id: Mapped[UUID] = mapped_column(ForeignKey("greencity.accounts.id", ondelete="RESTRICT"))
    client_message_id: Mapped[UUID] = mapped_column(Uuid)
    sequence: Mapped[int] = mapped_column(Integer)
    sender_kind: Mapped[str] = mapped_column(String(8))
    message_kind: Mapped[str] = mapped_column(String(16), default="text", server_default="text")
    body: Mapped[str] = mapped_column(String(4000))
    attachment_name: Mapped[str | None] = mapped_column(String(255))
    attachment_storage_key: Mapped[str | None] = mapped_column(String(255))
    attachment_mime_type: Mapped[str | None] = mapped_column(String(80))
    attachment_size_bytes: Mapped[int | None] = mapped_column(Integer)
    attachment_sha256: Mapped[str | None] = mapped_column(String(64))


class SupportChatDuty(IdentityTimestampMixin, Base):
    __tablename__ = "support_chat_duties"
    __table_args__ = (
        ForeignKeyConstraint(
            ["site_id", "tenant_id"], ["greencity.sites.id", "greencity.sites.tenant_id"],
            name="fk_support_chat_duties_site", ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["account_id", "tenant_id"], ["greencity.accounts.id", "greencity.accounts.tenant_id"],
            name="fk_support_chat_duties_account", ondelete="CASCADE",
        ),
        UniqueConstraint("tenant_id", "site_id", "account_id", name="uq_support_chat_duties_scope"),
    )

    tenant_id: Mapped[UUID] = mapped_column(Uuid)
    site_id: Mapped[UUID] = mapped_column(Uuid)
    account_id: Mapped[UUID] = mapped_column(Uuid)
    available_until: Mapped[datetime] = mapped_column(DateTime(timezone=True))
