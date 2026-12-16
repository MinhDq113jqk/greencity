from datetime import date
from hashlib import sha256
from pathlib import PureWindowsPath
from urllib.parse import unquote
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, Request, Response
from fastapi.responses import FileResponse
from sqlalchemy import or_, select
from starlette.concurrency import run_in_threadpool

from app.api.security import _visible_incident
from app.core.exceptions import AppError
from app.core.policy import UserContext, context_for_account, get_current_user_context, scope_not_found
from app.models.account import Account
from app.models.person import UnitPersonRelationship
from app.models.operational_control import OperationsRecord
from app.models.operations import SecurityIncidentEvidence
from app.models.platform import Attachment
from app.schemas.r3 import SecurityIncidentEvidenceView
from app.schemas.resident_portal import PortalAction
from app.services.evidence_photo_quality import can_decode_evidence_photo
from app.services.field_violations import (
    FIELD_ROLES, UNPUBLISHED, field_visibility, manager, violation_photos,
)
from app.services.operational_control import MANAGEMENT, event, state
from app.services.private_storage import verified_private_path, write_private_bytes
from app.services.r2 import (
    ImageEvidenceError, MAX_EVIDENCE_BYTES, audit, idempotency_replay, lock_idempotency_key,
    remember_idempotency, require_version, utc_now, validate_idempotency_key, validate_image_evidence,
)
from app.services.resident_portal import resident, staff_conditions


router = APIRouter(tags=["Field evidence"])
PRIVATE = {"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"}
VIOLATION_PATH = "/portal/operations/records/{identifier}/evidence"
INCIDENT_PATH = "/security/incidents/{incident_id}/evidence"


def _record(session, actor, identifier, *, upload=False, review=False, lock=False):
    stmt = select(OperationsRecord).where(
        OperationsRecord.id == identifier, OperationsRecord.kind == "VIOLATION",
        *actor.scope_conditions(OperationsRecord))
    if resident(actor) and not (upload or review):
        stmt = stmt.where(OperationsRecord.unit_id.in_(actor.resident_unit_ids),
                          OperationsRecord.status.not_in(UNPUBLISHED),
                          OperationsRecord.data["subject_account_id"].as_string() == str(actor.account_id))
    else:
        roles = MANAGEMENT if review else FIELD_ROLES
        stmt = stmt.where(*staff_conditions(actor, OperationsRecord, roles), field_visibility(actor, "VIOLATION"))
        if upload:
            stmt = stmt.where(OperationsRecord.account_id == actor.account_id)
    row = session.scalar(stmt.with_for_update() if lock else stmt)
    if row is None:
        raise scope_not_found()
    return row


def _files(actor, row):
    stmt = violation_photos(row)
    if resident(actor):
        stmt = stmt.where(Attachment.published_to_resident.is_(True))
    return stmt


def _metadata(photo, actor):
    data = {"id": photo.id, "mime_type": photo.mime_type, "size_bytes": photo.size_bytes,
            "created_at": photo.created_at, "version": photo.version}
    if not resident(actor):
        data["original_name"] = photo.original_name
        if manager(actor, photo.building_id):
            data.update(published_to_resident=photo.published_to_resident, revoked_at=photo.revoked_at)
    return data


def _decoded(value, limit, *, filename=False):
    try:
        value = unquote(value, errors="strict")
    except UnicodeError:
        value = ""
    if (not value.strip() or len(value) > limit or not value.isprintable()
            or (filename and (value in {".", ".."} or ":" in value or PureWindowsPath(value).name != value))):
        raise AppError("ERR-FILE-REJECTED", "Tên tệp hoặc mô tả bằng chứng không hợp lệ.", 422)
    return value if filename else value.strip()


def _incident_photo(session, incident, evidence_id):
    result = session.execute(select(SecurityIncidentEvidence, Attachment).join(
        Attachment, Attachment.id == SecurityIncidentEvidence.attachment_id).where(
        SecurityIncidentEvidence.id == evidence_id, SecurityIncidentEvidence.security_incident_id == incident.id,
        SecurityIncidentEvidence.evidence_type == "IMAGE", Attachment.security_incident_id == incident.id,
        Attachment.tenant_id == incident.tenant_id, Attachment.site_id == incident.site_id,
        Attachment.building_id == incident.building_id, Attachment.is_quarantined.is_(False),
        Attachment.revoked_at.is_(None))).one_or_none()
    if result is None:
        raise scope_not_found()
    return result


def _download(request, photo, *, public_name=False):
    path = verified_private_path(request.app.state.settings.private_storage_path, photo.storage_key,
                                 photo.sha256, photo.size_bytes)
    if path is None:
        raise scope_not_found()
    name = "evidence.png" if photo.mime_type == "image/png" else "evidence.jpg"
    return FileResponse(path, media_type=photo.mime_type, filename=name if public_name else photo.original_name,
                        headers=PRIVATE)


async def _upload(request, response, actor, identifier, key, filename, *, incident=False, description=None):
    response.headers.update(PRIVATE)
    database = request.app.state.database
    key = validate_idempotency_key(key)
    operation = "security-incident.photo" if incident else "violation.photo"

    def parent(session, scope, lock=False):
        if incident:
            return _visible_incident(session, scope, identifier, lock=lock)
        return _record(session, scope, identifier, upload=True, lock=lock)

    def authorize():
        with database.get_session() as session:
            parent(session, actor)

    await run_in_threadpool(authorize)
    mime = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if mime not in {"image/jpeg", "image/png"}:
        raise AppError("ERR-FILE-REJECTED", "Chỉ nhận ảnh JPEG hoặc PNG.", 415)
    extension = ".png" if mime == "image/png" else ".jpg"
    name = _decoded(filename if filename is not None else "evidence" + extension, 255, filename=True)
    note = _decoded(description, 1000) if description is not None else "Ảnh hiện trường"
    buffer = bytearray()
    async for chunk in request.stream():
        if len(buffer) + len(chunk) > MAX_EVIDENCE_BYTES:
            raise AppError("ERR-FILE-REJECTED", "Ảnh vượt quá giới hạn 10 MB.", 413)
        buffer.extend(chunk)

    def persist():
        content = bytes(buffer)
        try:
            validate_image_evidence(content, mime)
        except ImageEvidenceError:
            raise AppError("ERR-FILE-REJECTED", "Nội dung ảnh không hợp lệ.", 422) from None
        if not can_decode_evidence_photo(content, mime):
            raise AppError("ERR-FILE-REJECTED", "Không đọc được ảnh.", 422)
        digest = sha256(content).hexdigest()
        payload = {"parent": str(identifier), "sha256": digest, "mime": mime, "name": name, "description": note}
        scope = get_current_user_context(request, request.headers.get("Authorization"))
        with database.get_session() as session:
            lock_idempotency_key(session, scope, operation=operation, key=key)
            row = parent(session, scope, lock=True)
            replay = idempotency_replay(session, scope, operation=operation, key=key, payload=payload)
            if replay:
                if incident:
                    evidence, _ = _incident_photo(session, row, replay.resource_id)
                    return SecurityIncidentEvidenceView.model_validate(evidence)
                photo = session.scalar(violation_photos(row).where(Attachment.id == replay.resource_id))
                if photo is None:
                    raise scope_not_found()
                return _metadata(photo, scope)
            if incident:
                if row.status == "CLOSED":
                    raise AppError("ERR-STATE-TRANSITION", "Sự cố đã đóng.", 409)
            else:
                state(row, ("DRAFT", "REJECTED"))
            storage_key = f"field/{row.tenant_id}/{row.site_id}/{uuid4().hex}{extension}"
            path = write_private_bytes(request.app.state.settings.private_storage_path, storage_key, content)
            try:
                photo = Attachment(tenant_id=row.tenant_id, site_id=row.site_id, building_id=row.building_id,
                                   security_incident_id=row.id if incident else None,
                                   operations_record_id=None if incident else row.id,
                                   uploaded_by_id=scope.account_id, original_name=name, storage_key=storage_key,
                                   mime_type=mime, size_bytes=len(content), sha256=digest)
                session.add(photo)
                session.flush()
                if incident:
                    evidence = SecurityIncidentEvidence(security_incident_id=row.id, attachment_id=photo.id,
                                                        recorded_by_id=scope.account_id, description=note,
                                                        evidence_type="IMAGE")
                    session.add(evidence)
                    session.flush()
                    result = SecurityIncidentEvidenceView.model_validate(evidence)
                    target = evidence
                else:
                    result = _metadata(photo, scope)
                    target = photo
                audit(session, scope, request, event_type="FieldEvidenceAdded", action="upload",
                      resource_type="Attachment", resource_id=photo.id, building_id=row.building_id,
                      after={"parent_id": str(row.id), "mime_type": mime, "size_bytes": len(content), "sha256": digest})
                remember_idempotency(session, scope, operation=operation, key=key, payload=payload,
                                     resource_type=type(target).__name__, resource_id=target.id, response_status=201)
                session.commit()
                return result
            except Exception:
                path.unlink(missing_ok=True)
                raise

    return await run_in_threadpool(persist)


@router.post(INCIDENT_PATH + "/photo", status_code=201, response_model=SecurityIncidentEvidenceView)
async def incident_upload(request: Request, response: Response, incident_id: UUID,
                          actor: UserContext = Depends(get_current_user_context),
                          key: str = Header(..., alias="Idempotency-Key"),
                          filename: str | None = Header(None, alias="X-File-Name", max_length=3200),
                          description: str | None = Header(None, alias="X-Evidence-Description", max_length=12000)):
    return await _upload(request, response, actor, incident_id, key, filename, incident=True, description=description)


@router.get(INCIDENT_PATH + "/{evidence_id}/content", response_class=FileResponse)
def incident_content(request: Request, incident_id: UUID, evidence_id: UUID,
                     actor: UserContext = Depends(get_current_user_context)):
    with request.app.state.database.get_session() as session:
        incident = _visible_incident(session, actor, incident_id)
        _, photo = _incident_photo(session, incident, evidence_id)
        return _download(request, photo)


@router.post(VIOLATION_PATH, status_code=201)
async def violation_upload(request: Request, response: Response, identifier: UUID,
                           actor: UserContext = Depends(get_current_user_context),
                           key: str = Header(..., alias="Idempotency-Key"),
                           filename: str | None = Header(None, alias="X-File-Name", max_length=3200)):
    return await _upload(request, response, actor, identifier, key, filename)


@router.get("/portal/operations/records/{identifier}/subjects")
def violation_subjects(request: Request, response: Response, identifier: UUID,
                       actor: UserContext = Depends(get_current_user_context)):
    response.headers.update(PRIVATE)
    actor.assert_role(*MANAGEMENT)
    with request.app.state.database.get_session() as session:
        row = _record(session, actor, identifier, review=True)
        state(row, ("SUBMITTED",))
        relation = UnitPersonRelationship
        people = select(relation.person_id).where(
            relation.tenant_id == row.tenant_id, relation.site_id == row.site_id,
            relation.building_id == row.building_id, relation.unit_id == row.unit_id,
            relation.valid_from <= date.today(), or_(relation.valid_to.is_(None), relation.valid_to > date.today()))
        candidates = session.scalars(select(Account).where(
            Account.tenant_id == row.tenant_id, Account.is_active.is_(True),
            Account.person_id.in_(people)).order_by(Account.full_name, Account.id))
        return {"items": [{"id": account.id, "label": account.full_name} for account in candidates
                          if row.unit_id in context_for_account(session, account, row.site_id).resident_unit_ids]}


@router.get(VIOLATION_PATH)
def violation_list(request: Request, response: Response, identifier: UUID,
                   actor: UserContext = Depends(get_current_user_context)):
    response.headers.update(PRIVATE)
    with request.app.state.database.get_session() as session:
        row = _record(session, actor, identifier)
        return {"items": [_metadata(photo, actor) for photo in session.scalars(
            _files(actor, row).order_by(Attachment.created_at, Attachment.id))]}


@router.get(VIOLATION_PATH + "/{attachment_id}/content", response_class=FileResponse)
def violation_content(request: Request, identifier: UUID, attachment_id: UUID,
                      actor: UserContext = Depends(get_current_user_context)):
    with request.app.state.database.get_session() as session:
        row = _record(session, actor, identifier)
        photo = session.scalar(_files(actor, row).where(Attachment.id == attachment_id))
        if photo is None:
            raise scope_not_found()
        return _download(request, photo, public_name=resident(actor))


@router.post(VIOLATION_PATH + "/{attachment_id}/actions")
def violation_photo_action(request: Request, response: Response, identifier: UUID, attachment_id: UUID,
                           body: PortalAction, actor: UserContext = Depends(get_current_user_context),
                           key: str = Header(..., alias="Idempotency-Key")):
    response.headers.update(PRIVATE)
    actor.assert_role(*MANAGEMENT)
    if body.action not in {"PUBLISH", "UNPUBLISH", "REVOKE"} or body.data:
        raise AppError("ERR-CONTROL-INPUT", "Thao tác công bố ảnh không hợp lệ.", 422)
    operation = "violation.photo.action"
    payload = {"record": str(identifier), "attachment": str(attachment_id), **body.model_dump(mode="json")}
    with request.app.state.database.get_session() as session:
        key = lock_idempotency_key(session, actor, operation=operation, key=key)
        row = _record(session, actor, identifier, review=True, lock=True)
        photo = session.scalar(select(Attachment).where(
            *actor.scope_conditions(Attachment), Attachment.id == attachment_id,
            Attachment.operations_record_id == row.id, Attachment.building_id == row.building_id,
            Attachment.is_quarantined.is_(False)).with_for_update())
        if photo is None:
            raise scope_not_found()
        replay = idempotency_replay(session, actor, operation=operation, key=key, payload=payload)
        if replay:
            if replay.resource_id != photo.id:
                raise scope_not_found()
            return _metadata(photo, actor)
        if photo.revoked_at is not None:
            raise AppError("ERR-STATE-TRANSITION", "Ảnh đã bị thu hồi.", 409)
        require_version(photo.version, body.expected_version)
        if body.action == "PUBLISH" and (
            row.status in {"DRAFT", "REJECTED", "CANCELLED"} or not row.data.get("subject_account_id")
            or (row.data.get("requires_verification") and not row.data.get("verification"))
        ):
            raise AppError("ERR-STATE-TRANSITION", "Cần xác minh đối tượng trước khi công bố ảnh.", 409)
        photo.published_to_resident = body.action == "PUBLISH"
        if body.action == "REVOKE":
            photo.revoked_at = utc_now()
        photo.version += 1
        event(session, actor, row, body.action, body.reason)
        audit(session, actor, request, event_type="ViolationEvidenceChanged", action=body.action,
              resource_type="Attachment", resource_id=photo.id, building_id=row.building_id,
              after={"record_id": str(row.id), "version": photo.version}, reason=body.reason)
        remember_idempotency(session, actor, operation=operation, key=key, payload=payload,
                             resource_type="Attachment", resource_id=photo.id, response_status=200)
        result = _metadata(photo, actor)
        session.commit()
        return result
