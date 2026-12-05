from uuid import UUID

from sqlalchemy import Float, ForeignKey, Index, Integer, String, UniqueConstraint, event
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, IdentityTimestampMixin
from app.models.person import UnitPersonRelationship


def normalize_unit_number(value: str | None) -> str | None:
    if not value:
        return None
    cleaned = value.strip().lower()
    return cleaned[:50] if cleaned else None


class Unit(IdentityTimestampMixin, Base):
    __tablename__ = "units"
    __table_args__ = (
        UniqueConstraint("building_id", "unit_number", name="uq_units_building_id_unit_number"),
        UniqueConstraint("id", "building_id", name="uq_units_id_building_id"),
        Index("ix_greencity_units_building_id", "building_id"),
        Index("ix_greencity_units_building_status", "building_id", "status"),
        Index(
            "ix_greencity_units_building_unit_norm",
            "building_id",
            "unit_number_normalized",
            postgresql_ops={"unit_number_normalized": "varchar_pattern_ops"},
        ),
    )

    building_id: Mapped[UUID] = mapped_column(ForeignKey("greencity.buildings.id", ondelete="CASCADE"), nullable=False)
    unit_number: Mapped[str] = mapped_column(String(50), nullable=False)
    unit_number_normalized: Mapped[str | None] = mapped_column(String(50), nullable=True)
    floor: Mapped[int] = mapped_column(Integer, nullable=False)
    area_m2: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="occupied")
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    building = relationship("Building", backref="units")
    relationships = relationship("UnitPersonRelationship", backref="unit", cascade="all, delete-orphan")


def _sync_unit_search_fields(_mapper, _connection, target: Unit) -> None:
    target.unit_number_normalized = normalize_unit_number(target.unit_number)


event.listen(Unit, "before_insert", _sync_unit_search_fields)
event.listen(Unit, "before_update", _sync_unit_search_fields)
