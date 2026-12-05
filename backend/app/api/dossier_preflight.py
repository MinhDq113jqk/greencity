"""On-demand lease document checks for staff reviewing a resident dossier."""

from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import aliased
from starlette.concurrency import run_in_threadpool

from app.api.assistant import consume_request_budget
from app.core.exceptions import AppError
from app.core.policy import UserContext, get_current_user_context, scope_not_found
from app.models.resident_portal import PortalDossier, ResidentDocument
from app.services.dossier_preflight import (
    LEASE_REVIEW_STATES, LeasePreflightResult, compare_lease_dates, lease_image_has_detail, read_lease_dates,
)
from app.services.local_assistant_client import LocalAssistantError
from app.services.r2 import MAX_EVIDENCE_BYTES, require_version
from app.services.request_triage_vision import IMAGE_FORMATS, ImageSource, prepare_images
from app.services.resident_portal import MANAGERS, scoped


router = APIRouter(tags=["Lease document checks"])


class LeaseCheckDocument(BaseModel):
    id: UUID
    title: str
    content_version: int


class LeaseCheckOptions(BaseModel):
    enabled: bool
    documents: list[LeaseCheckDocument] = Field(default_factory=list)


class LeaseCheckInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: UUID
    expected_dossier_version: int = Field(ge=1, strict=True)


def _dossier(session, context, dossier_id):
    context.assert_role(*MANAGERS)
    return scoped(session, context, PortalDossier, dossier_id, roles=MANAGERS)


def _document_query(dossier):
    replacement = aliased(ResidentDocument)
    replaced = select(replacement.id).where(
        replacement.tenant_id == dossier.tenant_id,
        replacement.site_id == dossier.site_id,
        replacement.dossier_id == dossier.id,
        replacement.replaces_id == ResidentDocument.id,
    ).exists()
    return select(ResidentDocument).where(
        ResidentDocument.dossier_id == dossier.id,
        ResidentDocument.tenant_id == dossier.tenant_id,
        ResidentDocument.site_id == dossier.site_id,
        ResidentDocument.building_id == dossier.building_id,
        ResidentDocument.unit_id == dossier.unit_id,
        ResidentDocument.account_id == dossier.account_id,
        ResidentDocument.quarantined.is_(False),
        ResidentDocument.revoked_at.is_(None),
        ResidentDocument.archived_at.is_(None),
        ~replaced,
    )


def _reviewable(dossier):
    return dossier.kind == "LEASE" and dossier.status in LEASE_REVIEW_STATES


@router.get("/ai/dossiers/{dossier_id}/preflight-check", response_model=LeaseCheckOptions)
def lease_check_options(dossier_id: UUID, request: Request, response: Response,
                        context: UserContext = Depends(get_current_user_context)):
    response.headers["Cache-Control"] = "private, no-store"
    with request.app.state.database.get_session() as session:
        dossier = _dossier(session, context, dossier_id)
        if not request.app.state.settings.ai_dossier_ocr_enabled or not _reviewable(dossier):
            return LeaseCheckOptions(enabled=False)
        rows = session.scalars(_document_query(dossier).where(
            ResidentDocument.mime_type.in_(tuple(IMAGE_FORMATS)),
            ResidentDocument.size_bytes <= MAX_EVIDENCE_BYTES,
        ).order_by(ResidentDocument.created_at.desc(), ResidentDocument.id)).all()
        return LeaseCheckOptions(enabled=True, documents=[
            LeaseCheckDocument(id=row.id, title=row.title, content_version=row.content_version) for row in rows
        ])


@router.post("/ai/dossiers/{dossier_id}/preflight-check", response_model=LeasePreflightResult)
async def check_lease(dossier_id: UUID, body: LeaseCheckInput, request: Request, response: Response,
                      context: UserContext = Depends(get_current_user_context)):
    settings = request.app.state.settings
    database = request.app.state.database

    def load_source(session, scope):
        dossier = _dossier(session, scope, dossier_id)
        if not settings.ai_dossier_ocr_enabled:
            raise AppError("ERR-LEASE-CHECK-DISABLED", "Tính năng kiểm tra hợp đồng thuê chưa được bật.", 503)
        require_version(dossier.version, body.expected_dossier_version)
        if not _reviewable(dossier):
            raise AppError("ERR-LEASE-CHECK-STATE", "Chỉ kiểm tra hồ sơ thuê đang tiếp nhận hoặc cần bổ sung.", 409)
        document = session.scalar(_document_query(dossier).where(ResidentDocument.id == body.document_id))
        if document is None:
            raise scope_not_found()
        if document.mime_type not in IMAGE_FORMATS or document.size_bytes > MAX_EVIDENCE_BYTES:
            raise AppError("ERR-LEASE-CHECK-FILE", "Chọn ảnh hợp đồng JPEG hoặc PNG tối đa 10 MB.", 415)
        source = ImageSource(document.id, document.content_version, document.storage_key,
                             document.mime_type, document.size_bytes, document.sha256)
        return source, dossier.valid_from, dossier.valid_to

    def prepare():
        with database.get_session() as session:
            snapshot = load_source(session, context)
            consume_request_budget(session, context.account_id)
        source, _, _ = snapshot
        images = prepare_images(settings.private_storage_path, (source,), max_edge=1600, accept=lease_image_has_detail)
        return snapshot, images

    snapshot, images = await run_in_threadpool(prepare)
    observation = None
    if images:
        local_client = getattr(request.app.state, "local_assistant_client", None)
        try:
            if local_client is None:
                raise LocalAssistantError("Local vision client is unavailable")
            observation = await read_lease_dates(local_client, images[0], getattr(request.state, "correlation_id", None))
        except (LocalAssistantError, ValidationError):
            raise AppError("ERR-LEASE-CHECK-UNAVAILABLE",
                           "Tạm thời chưa đọc được hợp đồng. Bạn vẫn có thể mở tệp để kiểm tra.", 503) from None

    def confirm_source():
        scope = get_current_user_context(request, request.headers.get("Authorization"))
        with database.get_session() as session:
            if load_source(session, scope) != snapshot:
                raise AppError("ERR-LEASE-CHECK-CHANGED", "Tài liệu đã thay đổi. Hãy tải lại hồ sơ để tiếp tục.", 409)

    await run_in_threadpool(confirm_source)
    _, valid_from, valid_to = snapshot
    checks, reason = compare_lease_dates(valid_from, valid_to, observation)
    response.headers["Cache-Control"] = "private, no-store"
    return LeasePreflightResult(dossier_id=dossier_id, dossier_version=body.expected_dossier_version,
                                document_id=body.document_id, checks=checks, reason=reason)
