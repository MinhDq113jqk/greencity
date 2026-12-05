"""Private photos uploaded while handling a resident request routed to cleaning."""

from datetime import datetime
from hashlib import sha256
from pathlib import PureWindowsPath
from urllib.parse import unquote
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from app.core.exceptions import AppError
from app.core.policy import UserContext, get_current_user_context, scope_not_found
from app.models.platform import Attachment
from app.schemas.r2 import VersionCommand
from app.services.cleaning_request_evidence import cleaning_request_photos, cleaning_request_round
from app.services.evidence_photo_quality import (
    PhotoAssessment, assess_evidence_photo, can_decode_evidence_photo, evidence_photo_snapshot,
)
from app.services.private_storage import verified_private_path, write_private_bytes
from app.services.r2 import (
    ImageEvidenceError, MAX_EVIDENCE_BYTES, audit, idempotency_replay, lock_idempotency_key,
    remember_idempotency, require_version, scoped_service_request, validate_idempotency_key, validate_image_evidence,
)
from app.services.request_routing import extract_routing
from app.services.request_triage_vision import IMAGE_FORMATS


router = APIRouter(prefix="/service-requests/{request_id}/cleaning-evidence", tags=["Cleaning request evidence"])
PRIVATE = {"Cache-Control": "private, no-store"}
UPLOAD_OPERATION = "service-request.cleaning-evidence"


class EvidencePhoto(BaseModel):
    id: UUID
    original_name: str
    mime_type: str
    size_bytes: int
    round_started_at: datetime
    current_round: bool


class EvidenceList(BaseModel):
    items: list[EvidencePhoto]
    can_upload: bool
    can_check: bool
    can_publish: bool


def _view(photo, current):
    return EvidencePhoto(id=photo.id, original_name=photo.original_name, mime_type=photo.mime_type,
                         size_bytes=photo.size_bytes, round_started_at=photo.cleaning_request_started_at,
                         current_round=photo.cleaning_request_started_at == current)


def _scope(session, context, request_id, *, upload=False, lock=False):
    record = scoped_service_request(session, context, request_id, lock=lock)
    routing = extract_routing(record)
    current = cleaning_request_round(record)
    worker = (current is not None and routing["routing_assignee_id"] == context.account_id
              and bool(context.matching_grants(frozenset({"cleaning"}), record.building_id)))
    reviewer = bool(context.matching_grants(frozenset({"director", "cskh"}), record.building_id))
    if not (worker or (reviewer and not upload)):
        raise scope_not_found()
    query = cleaning_request_photos(record)
    if not reviewer or upload:
        query = query.where(Attachment.cleaning_request_started_at == current)
    return record, current, query, worker, reviewer


def _can_check(record, worker, reviewer):
    return (worker and record.status == "IN_PROGRESS") or (reviewer and record.status == "RESOLVED")


@router.get("", response_model=EvidenceList)
def list_evidence(request: Request, response: Response, request_id: UUID,
                  user: UserContext = Depends(get_current_user_context)):
    response.headers.update(PRIVATE)
    with request.app.state.database.get_session() as session:
        record, current, query, worker, reviewer = _scope(session, user, request_id)
        photos = session.scalars(query.order_by(Attachment.cleaning_request_started_at.desc(),
                                                Attachment.created_at, Attachment.id)).all()
        return EvidenceList(items=[_view(photo, current) for photo in photos],
                            can_upload=worker and record.status == "IN_PROGRESS",
                            can_check=bool(current and request.app.state.settings.ai_evidence_photo_check_enabled
                                           and _can_check(record, worker, reviewer)),
                            can_publish=bool(reviewer and current and record.unit_id and record.status == "RESOLVED"))


@router.post("", response_model=EvidencePhoto, status_code=201)
async def upload_evidence(
    request: Request, response: Response, request_id: UUID, expected_version: int = Query(ge=1),
    user: UserContext = Depends(get_current_user_context),
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    file_name: str | None = Header(None, alias="X-File-Name", max_length=3200),
):
    database = request.app.state.database
    key = validate_idempotency_key(idempotency_key)
    mime_type = (request.headers.get("content-type") or "").split(";", 1)[0].strip().lower()
    invalid_image = "Chọn ảnh bằng chứng JPEG hoặc PNG hợp lệ, tối đa 10 MB."

    def authorize():
        with database.get_session() as session:
            _scope(session, user, request_id, upload=True)

    await run_in_threadpool(authorize)
    if mime_type not in IMAGE_FORMATS:
        raise AppError("ERR-FILE-REJECTED", invalid_image, 415)
    extension = ".png" if mime_type == "image/png" else ".jpg"
    try:
        name = unquote(file_name, errors="strict") if file_name else "anh-xu-ly-ve-sinh" + extension
        if (not 1 <= len(name) <= 255 or name in {".", ".."} or PureWindowsPath(name).name != name
                or any(ord(char) < 32 or ord(char) == 127 for char in name)):
            raise ValueError("Invalid file name")
    except ValueError:
        raise AppError("ERR-FILE-REJECTED", "Tên tệp ảnh không hợp lệ.", 422) from None

    buffered = bytearray()
    async for chunk in request.stream():
        if len(buffered) + len(chunk) > MAX_EVIDENCE_BYTES:
            raise AppError("ERR-FILE-REJECTED", invalid_image, 413)
        buffered.extend(chunk)
    content = bytes(buffered)

    def persist():
        try:
            validate_image_evidence(content, mime_type)
        except ImageEvidenceError:
            raise AppError("ERR-FILE-REJECTED", invalid_image, 422) from None
        if not can_decode_evidence_photo(content, mime_type):
            raise AppError("ERR-FILE-REJECTED", invalid_image, 422)
        digest = sha256(content).hexdigest()
        payload = {"request_id": str(request_id), "name": name, "mime_type": mime_type, "sha256": digest}
        actor = get_current_user_context(request, request.headers.get("Authorization"))
        with database.get_session() as session:
            lock_idempotency_key(session, actor, operation=UPLOAD_OPERATION, key=key)
            record, current, query, _, _ = _scope(session, actor, request_id, upload=True, lock=True)
            replay = idempotency_replay(session, actor, operation=UPLOAD_OPERATION, key=key, payload=payload)
            if replay:
                photo = session.scalar(query.where(Attachment.id == replay.resource_id))
                if photo is None:
                    raise scope_not_found()
                return _view(photo, current)
            require_version(record.version, expected_version)
            if record.status != "IN_PROGRESS":
                raise AppError("ERR-STATE-TRANSITION", "Chỉ thêm ảnh khi Vệ sinh đang xử lý phản ánh.", 409)
            storage_key = f"cleaning-requests/{record.tenant_id}/{record.site_id}/{uuid4().hex}{extension}"
            path = write_private_bytes(request.app.state.settings.private_storage_path, storage_key, content)
            try:
                photo = Attachment(tenant_id=record.tenant_id, site_id=record.site_id, building_id=record.building_id,
                                   cleaning_request_id=record.id, cleaning_request_started_at=current,
                                   uploaded_by_id=actor.account_id, original_name=name, storage_key=storage_key,
                                   mime_type=mime_type, size_bytes=len(content), sha256=digest)
                session.add(photo)
                session.flush()
                result = _view(photo, current)
                audit(session, actor, request, event_type="CleaningRequestEvidenceAdded", action="upload",
                      resource_type="Attachment", resource_id=photo.id, building_id=record.building_id,
                      after={"service_request_id": str(record.id), "round_started_at": current.isoformat(),
                             "mime_type": mime_type, "size_bytes": len(content), "sha256": digest})
                remember_idempotency(session, actor, operation=UPLOAD_OPERATION, key=key, payload=payload,
                                     resource_type="Attachment", resource_id=photo.id, response_status=201)
                session.commit()
                return result
            except Exception:
                path.unlink(missing_ok=True)
                raise

    response.headers.update(PRIVATE)
    return await run_in_threadpool(persist)


@router.get("/{attachment_id}/content", response_class=FileResponse)
def download_evidence(request: Request, request_id: UUID, attachment_id: UUID,
                      user: UserContext = Depends(get_current_user_context)):
    with request.app.state.database.get_session() as session:
        _, _, query, _, _ = _scope(session, user, request_id)
        photo = session.scalar(query.where(Attachment.id == attachment_id))
        if photo is None:
            raise scope_not_found()
        path = verified_private_path(request.app.state.settings.private_storage_path, photo.storage_key,
                                     photo.sha256, photo.size_bytes)
        if path is None:
            raise scope_not_found()
        return FileResponse(path, media_type=photo.mime_type, filename=photo.original_name,
                            headers={**PRIVATE, "X-Content-Type-Options": "nosniff"})


@router.post("/{attachment_id}/quality", response_model=PhotoAssessment)
def check_evidence(request: Request, response: Response, request_id: UUID, attachment_id: UUID, body: VersionCommand,
                   user: UserContext = Depends(get_current_user_context)):
    from app.api.assistant import consume_request_budget

    database = request.app.state.database
    settings = request.app.state.settings

    def load_source(session, actor):
        record, current, query, worker, reviewer = _scope(session, actor, request_id)
        if current is None or not _can_check(record, worker, reviewer):
            raise scope_not_found()
        require_version(record.version, body.expected_version)
        if not settings.ai_evidence_photo_check_enabled:
            raise AppError("ERR-EVIDENCE-PHOTO-CHECK-DISABLED", "Tính năng kiểm tra ảnh chưa được bật.", 503)
        return evidence_photo_snapshot(session, query.where(Attachment.cleaning_request_started_at == current), attachment_id)

    with database.get_session() as session:
        snapshot = load_source(session, user)
        consume_request_budget(session, user.account_id)
    result = assess_evidence_photo(settings.private_storage_path, *snapshot)
    actor = get_current_user_context(request, request.headers.get("Authorization"))
    with database.get_session() as session:
        if load_source(session, actor) != snapshot:
            raise AppError("ERR-CONFLICT", "Ảnh đã thay đổi. Hãy tải lại phản ánh để kiểm tra.", 409)
    response.headers.update(PRIVATE)
    return result
