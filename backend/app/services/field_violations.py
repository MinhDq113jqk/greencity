from datetime import date

from sqlalchemy import and_, or_, select, update

from app.core.exceptions import AppError
from app.core.policy import context_for_account, scope_not_found
from app.models.account import Account
from app.models.operational_control import OperationsRecord
from app.models.platform import Attachment
from app.schemas.operational_control import ViolationData
from app.services.operational_control import MANAGEMENT, as_uuid, data_model, independent, load, state
from app.services.portal_finance import business_date
from app.services.r2 import utc_now
from app.services.resident_portal import view


FIELD_ROLES = (*MANAGEMENT, "security")
DRAFT_ACTIONS = {"EDIT", "CANCEL", "SUBMIT"}
UNPUBLISHED = ("DRAFT", "SUBMITTED", "REJECTED", "CANCELLED")


def manager(context, building_id):
    return bool(context.matching_grants(set(MANAGEMENT), building_id))


def _granted(context, roles):
    if not set(roles).intersection(context.roles):
        return False
    buildings = context.building_ids_for(*roles)
    return True if buildings is None else OperationsRecord.building_id.in_(buildings)


def field_visibility(context, kind):
    if kind == "VIOLATION":
        return or_(_granted(context, MANAGEMENT),
                   and_(_granted(context, ("security",)), OperationsRecord.account_id == context.account_id))
    today = business_date().isoformat()
    data = OperationsRecord.data
    return or_(_granted(context, ("admin", "director")),
               and_(_granted(context, ("security", "cskh")), OperationsRecord.status == "APPROVED",
                    data["valid_from"].as_string() <= today,
                    or_(data["valid_to"].as_string().is_(None), data["valid_to"].as_string() > today)))


def field_record_view(context, row):
    return record_result(context, view(row))


def record_result(context, result):
    if result.get("kind") != "VIOLATION" or manager(context, as_uuid(result["building_id"])):
        return result
    data = {k: v for k, v in result["data"].items()
            if k in {"rule_id", "occurred_on", "description", "evidence_reference"}}
    return {**{k: v for k, v in result.items() if k != "approved_by_id"}, "data": data}


def authorize_violation(context, row, action):
    if action in DRAFT_ACTIONS or action == "CREATE":
        context.assert_building_role(row.building_id, *FIELD_ROLES)
        if row.account_id != context.account_id:
            raise scope_not_found()
        return
    if action in {"APPROVE", "REJECT", "DECIDE", "CORRECTIVE_COMPLETE"}:
        independent(context, row)
    else:
        context.assert_building_role(row.building_id, *MANAGEMENT)


def draft_data(context, building_id, data, previous=None):
    values = data_model(ViolationData, data).model_dump(mode="json")
    if not manager(context, building_id):
        if values.get("subject_account_id"):
            raise AppError("ERR-FORBIDDEN", "Đối tượng vi phạm do người xác minh lựa chọn.", 403)
        values["requires_verification"] = True
    elif (previous or {}).get("requires_verification"):
        values["requires_verification"] = True
    return values


def violation_photos(row):
    return select(Attachment).where(
        Attachment.operations_record_id == row.id, Attachment.tenant_id == row.tenant_id,
        Attachment.site_id == row.site_id, Attachment.building_id == row.building_id,
        Attachment.is_quarantined.is_(False), Attachment.revoked_at.is_(None),
        Attachment.mime_type.in_(("image/jpeg", "image/png")),
    )


def clear_photo_publication(session, row):
    session.execute(update(Attachment).where(
        Attachment.operations_record_id == row.id, Attachment.tenant_id == row.tenant_id,
        Attachment.site_id == row.site_id, Attachment.building_id == row.building_id,
        Attachment.revoked_at.is_(None),
    ).values(published_to_resident=False, version=Attachment.version + 1))


def require_violation_evidence(session, row):
    if not row.data.get("evidence_reference") and session.scalar(violation_photos(row).limit(1)) is None:
        raise AppError("ERR-VIOLATION-EVIDENCE", "Cần ảnh hợp lệ hoặc mã tham chiếu bằng chứng.", 422)


def validate_violation(session, context, row, *, require_evidence=False, require_subject=False):
    data = row.data
    rule = load(session, context, OperationsRecord, as_uuid(data["rule_id"]), FIELD_ROLES, lock=True)
    if rule.kind != "RULE" or rule.building_id != row.building_id:
        raise scope_not_found()
    when = date.fromisoformat(data["occurred_on"])
    if (rule.status != "APPROVED" or when < date.fromisoformat(rule.data["valid_from"])
            or (rule.data.get("valid_to") and when >= date.fromisoformat(rule.data["valid_to"]))):
        raise AppError("ERR-RULE-EFFECTIVITY", "Vi phạm cần nội quy đã duyệt có hiệu lực lúc xảy ra.", 409)
    if not row.unit_id:
        raise AppError("ERR-VIOLATION-UNIT", "Chọn căn hộ liên quan đến vi phạm.", 422)
    if data.get("subject_account_id"):
        subject = session.scalar(select(Account).where(
            Account.id == as_uuid(data["subject_account_id"]), Account.tenant_id == row.tenant_id,
            Account.is_active.is_(True)))
        if not subject or row.unit_id not in context_for_account(session, subject, row.site_id).resident_unit_ids:
            raise AppError("ERR-VIOLATION-SUBJECT", "Đối tượng vi phạm cần quan hệ cư trú trong căn liên quan.", 422)
    elif require_subject:
        raise AppError("ERR-VIOLATION-SUBJECT", "Cần xác minh đối tượng vi phạm.", 422)
    if require_evidence:
        require_violation_evidence(session, row)


def verify_violation(session, context, row, body):
    state(row, ("SUBMITTED",))
    if set(body.data) - {"subject_account_id", "evidence_reference", "note"}:
        raise AppError("ERR-CONTROL-INPUT", "Thông tin xác minh không hợp lệ.", 422)
    note = body.data.get("note", body.reason)
    if not isinstance(note, str) or not 3 <= len(note.strip()) <= 4000:
        raise AppError("ERR-CONTROL-INPUT", "Ghi rõ kết quả xác minh.", 422)
    fields = {k: row.data.get(k) for k in ViolationData.model_fields}
    fields.update({k: v for k, v in body.data.items() if k != "note"})
    values = data_model(ViolationData, fields).model_dump(mode="json")
    previous_subject = row.data.get("subject_account_id")
    row.data = {**row.data, **values, "verification": {
        "actor_id": str(context.account_id), "verified_at": utc_now().isoformat(), "note": note.strip()}}
    validate_violation(session, context, row, require_subject=True, require_evidence=True)
    if previous_subject and previous_subject != values["subject_account_id"]:
        clear_photo_publication(session, row)
