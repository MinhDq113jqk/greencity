from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKeyConstraint, JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, IdentityTimestampMixin
from app.models.resident_portal import PortalScope, portal_scope


class UtilityBillAlertSetting(IdentityTimestampMixin, PortalScope, Base):
    __tablename__ = "utility_bill_alert_settings"
    __table_args__ = portal_scope(__tablename__) + (
        UniqueConstraint("building_id", name="uq_utility_bill_alert_settings_building"),
        CheckConstraint("building_id IS NOT NULL AND unit_id IS NULL", name="utility_alert_settings_building"),
    )

    policy: Mapped[dict] = mapped_column(JSON, nullable=False)


class UtilityBillAlert(IdentityTimestampMixin, PortalScope, Base):
    __tablename__ = "utility_bill_alerts"
    __table_args__ = portal_scope(__tablename__) + (
        ForeignKeyConstraint(
            ["period_id", "building_id"],
            ["greencity.accounting_periods.id", "greencity.accounting_periods.building_id"],
            name="fk_utility_bill_alerts_period_building", ondelete="RESTRICT",
        ),
        UniqueConstraint("period_id", "unit_id", "commodity", name="uq_utility_bill_alerts_period_unit_commodity"),
        CheckConstraint("building_id IS NOT NULL AND unit_id IS NOT NULL", name="utility_alerts_unit_required"),
        CheckConstraint("commodity IN ('WATER','ELECTRICITY')", name="utility_alerts_commodity"),
    )

    period_id: Mapped[UUID] = mapped_column(nullable=False)
    commodity: Mapped[str] = mapped_column(String(16), nullable=False)
    snapshot: Mapped[dict] = mapped_column(JSON, nullable=False)
