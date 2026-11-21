"""Authenticated GreenAssistant endpoint for general product guidance."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from app.core.exceptions import AppError
from app.core.policy import UserContext, get_current_user_context
from app.schemas.assistant import AssistantChatRequest, AssistantChatResponse
from app.services.gemini_client import GeminiClient, GeminiClientError


router = APIRouter(prefix="/assistant", tags=["assistant"])

SYSTEM_INSTRUCTION = (
    "Bạn là GreenAssistant của GreenCity. Chỉ hướng dẫn cách sử dụng sản phẩm. "
    "Bạn không có quyền tra cứu hồ sơ hoặc thực hiện thao tác thay người dùng. "
    "Khi cần dữ liệu cụ thể, hướng dẫn người dùng mở phân hệ phù hợp để tra cứu theo quyền của mình."
)


@router.post("/chat", response_model=AssistantChatResponse)
def chat(
    request: Request,
    body: AssistantChatRequest,
    current_user: UserContext = Depends(get_current_user_context),
) -> AssistantChatResponse:
    if not request.app.state.settings.assistant_enabled:
        raise AppError("ERR-ASSISTANT-DISABLED", "Trợ lý hiện chưa được bật.", 503)
    current_user.assert_active_site()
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
