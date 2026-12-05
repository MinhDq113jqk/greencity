"""Calendar, public facts and constrained model output for the weekly briefing."""

from datetime import UTC, date, datetime, time, timedelta, timezone
import json
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.core.exceptions import AppError
from app.services.local_assistant_client import LocalAssistantError


LOCAL_TIME = timezone(timedelta(hours=7))
BriefMetric = Literal[
    "sla_overdue", "maintenance_due", "open_incidents", "ar_debt",
    "weekly_cleaning_task_rework", "weekly_cleaning_request_rework",
    "sla_overdue_rate", "weekly_request_increase", "weekly_debt_recovery", "weekly_high_incidents",
]
METRICS: tuple[BriefMetric, ...] = (
    "sla_overdue", "maintenance_due", "open_incidents", "ar_debt",
    "weekly_cleaning_task_rework", "weekly_cleaning_request_rework",
    "sla_overdue_rate", "weekly_request_increase", "weekly_debt_recovery", "weekly_high_incidents",
)
FALLBACK_ORDER: tuple[BriefMetric, ...] = (
    "open_incidents", "sla_overdue", "maintenance_due",
    "weekly_cleaning_request_rework", "weekly_cleaning_task_rework", "ar_debt",
    "weekly_high_incidents", "sla_overdue_rate", "weekly_request_increase", "weekly_debt_recovery",
)


class BriefBuilding(BaseModel):
    id: UUID
    name: str
    code: str


class BriefOptions(BaseModel):
    enabled: bool
    current_week_start: date
    buildings: list[BriefBuilding]


class BriefInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    building_id: UUID
    week_start: date


class BriefFact(BaseModel):
    metric: BriefMetric
    current: str
    previous: str
    category_id: UUID | None = None
    category_name: str | None = None


class ExecutiveBrief(BaseModel):
    building: BriefBuilding
    week_start: date
    week_end: date
    as_of: datetime
    previous_as_of: datetime
    facts: list[BriefFact]
    priorities: list[BriefMetric]
    mode: Literal["MODEL", "RULES", "NO_OPEN_ITEMS"]


class PrioritySelection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    priorities: list[BriefMetric] = Field(min_length=1, max_length=3)


def current_week(now: datetime) -> date:
    today = now.astimezone(LOCAL_TIME).date()
    return today - timedelta(days=today.weekday())


def week_start_at(cutoff: datetime) -> datetime:
    return datetime.combine(current_week(cutoff), time.min, LOCAL_TIME)


def briefing_cutoffs(week_start: date, now: datetime) -> tuple[datetime, datetime]:
    if week_start.weekday() != 0 or week_start > current_week(now) or week_start < date.min + timedelta(days=7):
        raise AppError("ERR-BRIEF-WEEK", "Chọn ngày thứ Hai của tuần hiện tại hoặc một tuần trước.", 422)
    next_week = datetime.combine(week_start + timedelta(days=7), time.min, LOCAL_TIME)
    cutoff = min(now, next_week.astimezone(UTC) - timedelta(microseconds=1))
    return cutoff, cutoff - timedelta(days=7)


def needs_attention(fact: BriefFact) -> bool:
    if not fact.current.isdecimal():
        return False
    value = int(fact.current)
    if fact.metric == "weekly_debt_recovery":
        return value < 10000
    return value > 0


async def select_priorities(client, facts: list[BriefFact], correlation_id):
    active = {fact.metric for fact in facts if needs_attention(fact)}
    if not active:
        return [], "NO_OPEN_ITEMS"
    if client is not None:
        try:
            result = await client.generate_content(
                json.dumps([fact.model_dump(exclude={"category_id", "category_name"}) for fact in facts if fact.metric in active]),
                system_instruction=(
                    "Xếp tối đa ba chỉ số cần theo dõi, ưu tiên sự cố đang mở và phản ánh quá hạn. "
                    "Dùng mã chỉ số được cung cấp, mỗi mã đúng một lần nếu chọn. "
                    "Cân nhắc chiều tăng giảm so với tuần trước. Các chỉ số có đơn vị khác nhau. "
                    "weekly_cleaning_task_rework đếm công việc Vệ sinh theo ca phải làm lại trong tuần. "
                    "weekly_cleaning_request_rework đếm phản ánh chuyển Vệ sinh được yêu cầu xử lý lại trong tuần. "
                    "Hai tỷ lệ được biểu diễn theo điểm cơ bản, với 10000 là 100 phần trăm. "
                    "Tỷ lệ thu hồi công nợ thấp là dấu hiệu cần kiểm tra. "
                    "Trả danh sách mã theo thứ tự ưu tiên, không thêm số liệu hoặc giải thích."
                ),
                response_schema=PrioritySelection.model_json_schema(), schema_name="executive_priorities",
                correlation_id=correlation_id,
            )
            codes = PrioritySelection.model_validate_json(result).priorities
            if len(set(codes)) == len(codes) and set(codes) <= active:
                return codes, "MODEL"
        except (LocalAssistantError, ValidationError):
            pass
    return [code for code in FALLBACK_ORDER if code in active][:3], "RULES"
