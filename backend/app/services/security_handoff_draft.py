"""Render a shift handoff from scoped facts with optional local model ordering."""

import json
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import and_, or_, select

from app.models.operations import PatrolPoint, PatrolWindow, SecurityIncident, SecurityVisitorLog
from app.services.local_assistant_client import LocalAssistantError


SourceKind = Literal["patrol", "visitor", "incident"]
SECTIONS: tuple[SourceKind, ...] = ("incident", "patrol", "visitor")
SOURCE_LIMIT = 12


class HandoffSource(BaseModel):
    id: UUID
    reference: str
    occurred_at: datetime


class HandoffSourceGroup(BaseModel):
    kind: SourceKind
    count: int
    items: list[HandoffSource]


class HandoffSnapshot(BaseModel):
    patrol_completed: int
    patrol_missed: int
    patrol_scheduled: int
    patrol_cancelled: int
    visitors_recorded: int
    incidents_open: int
    incidents_high: int
    sources: list[HandoffSourceGroup]


class SecurityHandoffDraft(BaseModel):
    shift_id: UUID
    shift_version: int
    as_of: datetime
    mode: Literal["MODEL", "RULES"]
    summary: str
    sources: list[HandoffSourceGroup]


class HandoffOrder(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sections: list[SourceKind] = Field(min_length=1, max_length=3)


def read_handoff_snapshot(session, shift, actor, *, manager, as_of):
    def scope(model):
        return (model.tenant_id == shift.tenant_id, model.site_id == shift.site_id,
                model.building_id == shift.building_id)

    end = min(as_of, shift.scheduled_end_at)
    patrols = session.execute(select(PatrolWindow, PatrolPoint.code).outerjoin(PatrolPoint, and_(
        PatrolPoint.id == PatrolWindow.patrol_point_id, *scope(PatrolPoint),
    )).where(*scope(PatrolWindow), PatrolWindow.security_shift_id == shift.id)
        .order_by(PatrolWindow.window_start_at, PatrolWindow.id)).all()
    visits = session.execute(select(SecurityVisitorLog.id, SecurityVisitorLog.checked_in_at).where(
        *scope(SecurityVisitorLog), SecurityVisitorLog.security_shift_id == shift.id,
        SecurityVisitorLog.checked_in_at >= shift.scheduled_start_at,
        SecurityVisitorLog.checked_in_at < shift.scheduled_end_at, SecurityVisitorLog.checked_in_at <= end,
    ).order_by(SecurityVisitorLog.checked_in_at.desc(), SecurityVisitorLog.id)).all()
    incidents = select(SecurityIncident.id, SecurityIncident.code, SecurityIncident.occurred_at,
                       SecurityIncident.severity).where(*scope(SecurityIncident),
        SecurityIncident.status != "CLOSED", SecurityIncident.occurred_at <= end)
    if not manager:
        incidents = incidents.where(or_(
            SecurityIncident.patrol_window_id.in_(select(PatrolWindow.id).where(
                *scope(PatrolWindow), PatrolWindow.security_shift_id == shift.id)),
            and_(SecurityIncident.patrol_window_id.is_(None), SecurityIncident.reported_by_id == actor,
                 SecurityIncident.occurred_at >= shift.scheduled_start_at),
        ))
    open_incidents = session.execute(incidents.order_by(SecurityIncident.occurred_at.desc(), SecurityIncident.id)).all()

    return HandoffSnapshot(
        patrol_completed=sum(row.status == "COMPLETED" for row, _ in patrols),
        patrol_missed=sum(row.status == "MISSED" for row, _ in patrols),
        patrol_scheduled=sum(row.status == "SCHEDULED" for row, _ in patrols),
        patrol_cancelled=sum(row.status == "CANCELLED" for row, _ in patrols),
        visitors_recorded=len(visits), incidents_open=len(open_incidents),
        incidents_high=sum(row.severity in {"HIGH", "CRITICAL"} for row in open_incidents),
        sources=[
            HandoffSourceGroup(kind="patrol", count=len(patrols), items=[
                HandoffSource(id=row.id, reference=code or "Lượt tuần tra", occurred_at=row.window_start_at)
                for row, code in patrols[:SOURCE_LIMIT]
            ]),
            HandoffSourceGroup(kind="visitor", count=len(visits), items=[
                HandoffSource(id=row.id, reference="Lượt khách đã ghi nhận", occurred_at=row.checked_in_at)
                for row in visits[:SOURCE_LIMIT]
            ]),
            HandoffSourceGroup(kind="incident", count=len(open_incidents), items=[
                HandoffSource(id=row.id, reference=row.code, occurred_at=row.occurred_at)
                for row in open_incidents[:SOURCE_LIMIT]
            ]),
        ],
    )


async def handoff_order(client, snapshot: HandoffSnapshot, correlation_id):
    available = tuple(kind for kind in SECTIONS if any(group.kind == kind and group.count for group in snapshot.sources))
    if client is not None and available:
        facts = snapshot.model_dump(exclude={"sources"}) | {"available_sections": available}
        try:
            raw = await client.generate_content(
                json.dumps(facts), schema_name="security_handoff_order", response_schema=HandoffOrder.model_json_schema(),
                correlation_id=correlation_id, system_instruction=(
                    "Sắp xếp các nhóm có trong available_sections cho bàn giao ca an ninh. "
                    "incident là sự cố chưa đóng, patrol là tuần tra, visitor là lượt khách đã ghi nhận. "
                    "Ưu tiên sự cố mức cao và lượt tuần tra bị bỏ. Trả đủ các mã nhóm, mỗi mã đúng một lần."
                ),
            )
            sections = HandoffOrder.model_validate_json(raw).sections
            if len(sections) == len(available) and set(sections) == set(available):
                return sections, "MODEL"
        except (LocalAssistantError, ValidationError):
            pass
    return available, "RULES"


def render_handoff(snapshot: HandoffSnapshot, sections):
    if not sections:
        return "Chưa có lượt tuần tra, lượt khách hoặc sự cố chưa đóng trong phạm vi dữ liệu của ca."
    paragraphs = {
        "incident": f"Sự cố chưa đóng trong phạm vi theo dõi: {snapshot.incidents_open}. "
                    f"Trong đó có {snapshot.incidents_high} sự cố mức cao hoặc nghiêm trọng.",
        "patrol": f"Tuần tra: {snapshot.patrol_completed} lượt hoàn thành, {snapshot.patrol_missed} lượt bỏ, "
                  f"{snapshot.patrol_scheduled} lượt chờ ghi nhận và {snapshot.patrol_cancelled} lượt đã hủy.",
        "visitor": f"Đã ghi nhận {snapshot.visitors_recorded} lượt khách trong ca.",
    }
    return "\n".join(paragraphs[section] for section in sections)
