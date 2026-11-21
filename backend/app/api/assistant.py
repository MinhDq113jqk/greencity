"""Authenticated GreenAssistant endpoint for general product guidance."""

from __future__ import annotations

from datetime import timedelta
from math import ceil
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.core.policy import UserContext, get_current_user_context
from app.models.assistant_rate_limit import AssistantRateLimit
from app.schemas.assistant import AssistantChatRequest, AssistantChatResponse
from app.services.gemini_client import GeminiClient, GeminiClientError


router = APIRouter(prefix="/assistant", tags=["assistant"])

SYSTEM_INSTRUCTION = (
    "Bạn là GreenAssistant của GreenCity. Chỉ hướng dẫn cách sử dụng sản phẩm. "
    "Bạn không có quyền tra cứu hồ sơ hoặc thực hiện thao tác thay người dùng. "
    "Khi cần dữ liệu cụ thể, hướng dẫn người dùng mở phân hệ phù hợp để tra cứu theo quyền của mình."
)
REQUEST_LIMIT = 10
REQUEST_WINDOW = timedelta(minutes=1)


def consume_request_budget(session: Session, account_id: UUID) -> None:
    session.execute(
        insert(AssistantRateLimit)
        .values(account_id=account_id, requests=[])
        .on_conflict_do_nothing(index_elements=[AssistantRateLimit.account_id])
    )
    budget = session.get(AssistantRateLimit, account_id, with_for_update=True)
    if budget is None:
        raise AppError("ERR-UNAUTHORIZED", "Phiên đăng nhập không hợp lệ.", 401)
    # Read the database clock after locking the shared account budget.
    now = session.scalar(select(func.clock_timestamp()))
    recent_requests = [sent_at for sent_at in budget.requests if sent_at > now - REQUEST_WINDOW]
    if len(recent_requests) >= REQUEST_LIMIT:
        retry_after = max(1, ceil((min(recent_requests) + REQUEST_WINDOW - now).total_seconds()))
        raise AppError(
            "ERR-ASSISTANT-THROTTLED",
            "Bạn thao tác quá nhanh. Vui lòng đợi 1 phút trước khi gửi câu hỏi tiếp theo.",
            429,
            headers={"Retry-After": str(retry_after)},
        )
    budget.requests = [*recent_requests, now]
    session.commit()


@router.post("/chat", response_model=AssistantChatResponse)
def chat(
    request: Request,
    body: AssistantChatRequest,
    current_user: UserContext = Depends(get_current_user_context),
) -> AssistantChatResponse:
    if not request.app.state.settings.assistant_enabled:
        raise AppError("ERR-ASSISTANT-DISABLED", "Trợ lý hiện chưa được bật.", 503)
    current_user.assert_active_site()
    with request.app.state.database.get_session() as session:
        consume_request_budget(session, current_user.account_id)
    try:
        reply = GeminiClient().generate_content(
            body.message,
            system_instruction=SYSTEM_INSTRUCTION,
            correlation_id=getattr(request.state, "correlation_id", None),
        )
    except GeminiClientError:
        raise AppError(
            "ERR-GEMINI-UNAVAILABLE",
            "Trợ lý tạm thời không khả dụng.",
            503,
        ) from None
    return AssistantChatResponse(reply=reply)
