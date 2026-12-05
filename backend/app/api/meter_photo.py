"""On-demand meter photo transcription for staff who can enter readings."""

from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from app.api.assistant import consume_request_budget
from app.core.exceptions import AppError
from app.core.policy import UserContext, get_current_user_context, scope_not_found
from app.models.operational_control import Meter
from app.services.local_assistant_client import LocalAssistantError
from app.services.meter_photo import MeterPhotoResult, compare_meter_photo, read_meter_display
from app.services.operational_control import TECHNICAL, load, require_meter_unit, require_meter_version, state
from app.services.r2 import utc_now
from app.services.request_triage_vision import IMAGE_FORMATS, prepare_image_for_local_model


router = APIRouter(tags=['Meter photo reading'])
MAX_METER_IMAGE_BYTES = 5 * 1024 * 1024


@router.post('/ai/meters/{meter_id}/read-photo', response_model=MeterPhotoResult)
async def meter_photo(
    meter_id: UUID, building_id: UUID, read_on: date, request: Request, response: Response,
    context: UserContext = Depends(get_current_user_context),
    unit_id: UUID | None = None,
    expected_meter_version: int | None = Query(default=None, ge=1),
):
    database = request.app.state.database
    mime_type = (request.headers.get('content-type') or '').split(';', 1)[0].strip().lower()

    def scoped_meter(session, scope, version):
        meter = load(session, scope, Meter, meter_id, TECHNICAL)
        if meter.building_id != building_id:
            raise scope_not_found()
        state(meter, ('ACTIVE',))
        require_meter_version(meter, version)
        require_meter_unit(meter, unit_id)
        return meter

    def authorize_and_reserve():
        with database.get_session() as session:
            meter = scoped_meter(session, context, expected_meter_version)
            if not request.app.state.settings.ai_meter_ocr_enabled:
                raise AppError('ERR-METER-PHOTO-DISABLED', 'Tính năng đọc ảnh công tơ chưa được bật.', 503)
            if mime_type not in IMAGE_FORMATS:
                raise AppError('ERR-METER-PHOTO-FILE', 'Chọn ảnh công tơ định dạng JPEG hoặc PNG.', 415)
            consume_request_budget(session, context.account_id)
            return meter.version

    version = await run_in_threadpool(authorize_and_reserve)
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > MAX_METER_IMAGE_BYTES:
            raise AppError('ERR-METER-PHOTO-FILE', 'Ảnh công tơ tối đa 5 MB.', 413)
        data.extend(chunk)
    image = await run_in_threadpool(prepare_image_for_local_model, bytes(data), mime_type, max_edge=1440)
    if image is None:
        raise AppError('ERR-METER-PHOTO-FILE', 'Không mở được ảnh công tơ. Hãy chọn ảnh khác.', 422)

    local_client = getattr(request.app.state, 'local_assistant_client', None)
    try:
        if local_client is None:
            raise LocalAssistantError('Local vision client is unavailable')
        observation = await read_meter_display(local_client, image, getattr(request.state, 'correlation_id', None))
    except (LocalAssistantError, ValidationError):
        raise AppError('ERR-METER-PHOTO-UNAVAILABLE',
                       'Tạm thời chưa đọc được ảnh. Bạn vẫn có thể nhập chỉ số bằng tay.', 503) from None

    def compare():
        current_scope = get_current_user_context(request, request.headers.get('Authorization'))
        with database.get_session() as session:
            if not request.app.state.settings.ai_meter_ocr_enabled:
                raise AppError('ERR-METER-PHOTO-DISABLED', 'Tính năng đọc ảnh công tơ chưa được bật.', 503)
            meter = scoped_meter(session, current_scope, version)
            return compare_meter_photo(session, meter, read_on, utc_now().date(), observation)

    result = await run_in_threadpool(compare)
    response.headers['Cache-Control'] = 'private, no-store'
    return result
