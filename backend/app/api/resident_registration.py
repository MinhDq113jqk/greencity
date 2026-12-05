"""Resident applications and one-time activation within an approved property scope."""

from collections import defaultdict
import hashlib
import hmac
import secrets
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Literal
from urllib.parse import urlencode
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import and_, func, or_, select

from app.core.exceptions import AppError
from app.core.policy import UserContext, context_for_account, get_current_user_context, scope_not_found
from app.core.security import create_token, decode_token, hash_password
from app.models.account import Account, AccountRole
from app.models.building import Building
from app.models.person import Person, UnitPersonRelationship, normalize_person_name
from app.models.resident_registration import ResidentRegistration
from app.models.site import Site
from app.models.unit import Unit
from app.schemas.resident_registration import (
    ActivationChannel, ApartmentLinkCode, ApartmentLinkRequest, RegistrationActivation, RegistrationDecision, RegistrationDelivery, RegistrationSupplement,
    RegistrationTrack, ResidentLinkInput, ResidentRegistrationInput, validate_identity_number,
)
from app.services.login_throttle import (
    load_active_throttle, lock_login_identity, lock_new_identity_admission, login_throttle_has_capacity,
    prune_expired_login_identities, record_recovery_request, recovery_identity_key, retry_after_seconds,
)
from app.services.person_contacts import identity_digest, mask_email, mask_phone
from app.services.person_lookup import normalized_name
from app.services.property import person_families_batch, person_family
from app.services.r2 import audit, require_version, utc_now
from app.services.resident_portal import resident, staff_conditions, unit_for

router = APIRouter(prefix="/portal/resident-registrations", tags=["Resident registrations"])
REVIEWERS = ("admin", "director", "cskh")
PENDING = ("SUBMITTED", "WAITING_INFO")
APARTMENT_LINK_LIFETIME = 7 * 24 * 60 * 60
EMAIL_ACTIVATION_LIFETIME = timedelta(hours=24)
COUNTER_ACTIVATION_LIFETIME = timedelta(hours=1)


@dataclass(frozen=True)
class _ActivationDispatch:
    channel: ActivationChannel
    token: str = field(repr=False)
    email: str | None = field(repr=False)
    expires_at: datetime
    version: int


def _digest(request, purpose, value):
    key = request.app.state.settings.auth_secret().encode()
    return hmac.new(key, f"resident-registration:{purpose}:{value}".encode(), hashlib.sha256).hexdigest()


def _limit_submission(request):
    settings = request.app.state.settings
    key = recovery_identity_key(request.client.host if request.client else None,
                                "resident-registration:submit", settings.auth_secret())
    with request.app.state.database.get_session() as session:
        lock_login_identity(session, key)
        now = utc_now()
        prune_expired_login_identities(session, now, settings)
        state = load_active_throttle(session, key, now, settings)
        if state and state.locked_until and state.locked_until > now:
            raise AppError("ERR-REGISTRATION-LIMIT", "Bạn đã gửi nhiều yêu cầu. Vui lòng thử lại sau.", 429,
                           headers={"Retry-After": str(retry_after_seconds(state, now))})
        if state is None:
            lock_new_identity_admission(session)
            if not login_throttle_has_capacity(session, settings):
                raise AppError("ERR-REGISTRATION-LIMIT", "Bạn đã gửi nhiều yêu cầu. Vui lòng thử lại sau.", 429)
        record_recovery_request(session, key, state, now, settings)
        session.commit()


def _location(session, body, tenant_id):
    query = select(Unit, Building, Site).select_from(Unit).join(Building, Building.id == Unit.building_id
        ).join(Site, Site.id == Building.site_id).where(
            func.upper(Site.code) == body.site_code.upper(),
            func.upper(Building.code) == body.building_code.upper(),
            func.upper(Unit.unit_number) == body.unit_number.upper(),
        )
    if tenant_id is not None:
        query = query.where(Site.tenant_id == tenant_id)
    matches = session.execute(query.limit(2)).all()
    if len(matches) != 1:
        raise AppError("ERR-REGISTRATION-LOCATION", "Kiểm tra lại mã khu đô thị, tòa nhà và căn hộ.", 422)
    return matches[0]


def _status(row, session):
    username = None
    if row.status == "ACTIVATED" and row.account_id:
        username = session.scalar(select(Account.username).where(
            Account.id == row.account_id, Account.tenant_id == row.tenant_id,
        ))
    next_action = row.status
    if row.status == "SUBMITTED":
        next_action = "WAIT_STAFF" if _owner_remains(session, row) else "CONTACT_OWNER"
    elif row.status == "APPROVED":
        if row.activation_delivery == "EMAIL_FAILED":
            next_action = "EMAIL_FAILED"
        elif row.activation_until and row.activation_until <= utc_now():
            next_action = "ACTIVATION_EXPIRED"
        else:
            next_action = row.activation_delivery or "WAIT_ISSUANCE"
    return {"id": row.id, "status": row.status, "version": row.version, "username": username,
            "decision_reason": row.decision_reason if row.status in {"WAITING_INFO", "REJECTED"} else None,
            "activation_delivery": row.activation_delivery, "next_action": next_action}


def _submit(request, body, context=None):
    _limit_submission(request)
    tracking_hash = _digest(request, "tracking", body.tracking_code.get_secret_value())
    with request.app.state.database.get_session() as session:
        lock_login_identity(session, tracking_hash)
        previous = session.scalar(select(ResidentRegistration).where(
            ResidentRegistration.tracking_hash == tracking_hash,
        ))
        if previous is not None:
            if context and previous.account_id != context.account_id:
                raise scope_not_found()
            return _status(previous, session)
        unit, building, site = _location(session, body, context.tenant_id if context else None)
        row = ResidentRegistration(
            tenant_id=site.tenant_id, site_id=site.id, building_id=building.id, unit_id=unit.id,
            relationship_type=body.relationship_type, residency_type=body.residency_type,
            tracking_hash=tracking_hash,
        )
        if context:
            context.assert_role("resident")
            if not resident(context) or context.resident_person_id is None:
                raise scope_not_found()
            row.account_id = context.account_id
            row.person_id = context.resident_person_id
            row.full_name = context.full_name
        else:
            normalized_id = validate_identity_number(body.identity_type, body.identity_number.get_secret_value())
            row.identity_type = body.identity_type
            row.identity_hash, row.identity_suffix = identity_digest(
                request.app.state.settings.auth_secret(), site.tenant_id, body.identity_type, normalized_id
            )
            row.full_name = " ".join(body.full_name.split())
            row.birth_date = body.birth_date
            row.phone = body.phone
            row.email = body.email.lower() if body.email else None
        session.add(row)
        session.flush()
        result = _status(row, session)
        session.commit()
        return result


@router.post("", status_code=201)
def submit(body: ResidentRegistrationInput, request: Request):
    return _submit(request, body)


@router.post("/link", status_code=201)
def link(body: ResidentLinkInput, request: Request, context: UserContext = Depends(get_current_user_context)):
    context.assert_role("resident")
    if not resident(context) or context.resident_person_id is None:
        raise scope_not_found()
    return _submit(request, body, context)


@router.post("/apartment-links/resolve")
def resolve_apartment_link(body: ApartmentLinkCode, request: Request, response: Response):
    invalid = AppError("ERR-APARTMENT-LINK", "Mã liên kết căn hộ không hợp lệ hoặc đã hết hạn.", 422)
    try:
        claims = decode_token(body.code.get_secret_value().strip(), _digest(request, "apartment-link", "v1"))
    except AppError:
        raise invalid from None
    with request.app.state.database.get_session() as session:
        location = session.execute(select(Site.code, Building.code, Unit.unit_number).select_from(Unit)
            .join(Building, Building.id == Unit.building_id).join(Site, Site.id == Building.site_id)
            .where(Unit.id == UUID(claims["sub"]))).one_or_none()
        if location is None:
            raise invalid
        response.headers["Cache-Control"] = "private, no-store"
        return {"site_code": location[0], "building_code": location[1], "unit_number": location[2]}


@router.post("/owner/apartment-links")
def issue_apartment_link(body: ApartmentLinkRequest, request: Request, response: Response,
                         context: UserContext = Depends(get_current_user_context)):
    context.assert_role("resident")
    if not resident(context):
        raise scope_not_found()
    with request.app.state.database.get_session() as session:
        unit = unit_for(session, context, body.unit_id, owner=True, lock=True)
        secret = _digest(request, "apartment-link", "v1")
        code = create_token({"sub": str(unit.id)}, secret, APARTMENT_LINK_LIFETIME)
        expires_at = datetime.fromtimestamp(decode_token(code, secret)["exp"], UTC)
        response.headers["Cache-Control"] = "private, no-store"
        return {"code": code, "expires_at": expires_at}


def _tracked(session, request, identifier, tracking, *, lock=False):
    query = select(ResidentRegistration).where(ResidentRegistration.id == identifier,
        ResidentRegistration.tracking_hash == _digest(request, "tracking", tracking.get_secret_value()))
    row = session.scalar(query.with_for_update() if lock else query)
    if row is None:
        raise scope_not_found()
    return row


@router.post("/{identifier}/status")
def track(identifier: UUID, body: RegistrationTrack, request: Request):
    with request.app.state.database.get_session() as session:
        return _status(_tracked(session, request, identifier, body.tracking_code), session)


@router.post("/{identifier}/supplement")
def supplement(identifier: UUID, body: RegistrationSupplement, request: Request):
    with request.app.state.database.get_session() as session:
        row = _tracked(session, request, identifier, body.tracking_code, lock=True)
        require_version(row.version, body.expected_version)
        if row.status != "WAITING_INFO":
            raise AppError("ERR-REGISTRATION-STATE", "Hồ sơ hiện chưa yêu cầu bổ sung.", 409)
        row.supplement = body.note
        row.status = "SUBMITTED"
        row.version += 1
        result = _status(row, session)
        session.commit()
        return result


def _active_relationships(row):
    return (UnitPersonRelationship.tenant_id == row.tenant_id, UnitPersonRelationship.unit_id == row.unit_id,
            UnitPersonRelationship.valid_from <= date.today(),
            or_(UnitPersonRelationship.valid_to.is_(None), UnitPersonRelationship.valid_to > date.today()))


def _owner_remains(session, row):
    if not row.owner_confirmed_by:
        return False
    actor = session.scalar(select(Account).where(Account.id == row.owner_confirmed_by,
        Account.tenant_id == row.tenant_id, Account.is_active.is_(True), Account.person_id.is_not(None)))
    return actor is not None and _active_owner(session, row, actor.person_id)


def _active_owner(session, row, person_id):
    family = person_family(session, row.tenant_id, person_id)
    return session.scalar(select(UnitPersonRelationship.id).where(
        *_active_relationships(row), UnitPersonRelationship.person_id.in_(family),
        UnitPersonRelationship.relationship_type == "owner",
    ).limit(1)) is not None


def _owner_status(row, session):
    return {"id": row.id, "full_name": row.full_name, "relationship_type": row.relationship_type,
            "owner_confirmed": _owner_remains(session, row), "version": row.version}


@router.get("/owner")
def owner_requests(request: Request, unit_id: UUID, context: UserContext = Depends(get_current_user_context)):
    context.assert_role("resident")
    if not resident(context):
        raise scope_not_found()
    with request.app.state.database.get_session() as session:
        unit_for(session, context, unit_id, owner=True)
        rows = session.scalars(select(ResidentRegistration).where(
            *context.scope_conditions(ResidentRegistration), ResidentRegistration.unit_id == unit_id,
            ResidentRegistration.status.in_(PENDING),
        ).order_by(ResidentRegistration.created_at.desc()).limit(50))
        return {"items": [_owner_status(row, session) for row in rows]}


@router.post("/owner/{identifier}/confirm")
def confirm_owner(identifier: UUID, request: Request, context: UserContext = Depends(get_current_user_context)):
    context.assert_role("resident")
    if not resident(context):
        raise scope_not_found()
    with request.app.state.database.get_session() as session:
        row = session.scalar(select(ResidentRegistration).where(
            ResidentRegistration.id == identifier, *context.scope_conditions(ResidentRegistration),
        ).with_for_update())
        if row is None:
            raise scope_not_found()
        unit_for(session, context, row.unit_id, owner=True, lock=True)
        if row.status not in PENDING or row.account_id == context.account_id:
            raise AppError("ERR-REGISTRATION-STATE", "Hồ sơ hiện chưa thể xác nhận.", 409)
        if not _owner_remains(session, row):
            row.owner_confirmed_by = context.account_id
            row.owner_confirmed_at = utc_now()
            row.version += 1
            _audit(session, context, request, row, "owner-confirm")
        result = _owner_status(row, session)
        session.commit()
        return result


def _audit(session, context, request, row, action, *, evidence_reference=None):
    details = {"status": row.status, "version": row.version}
    if evidence_reference:
        details["evidence_reference"] = evidence_reference
    audit(session, context, request, event_type="ResidentRegistration", action=action,
          resource_type="ResidentRegistration", resource_id=row.id, building_id=row.building_id,
          after=details)


def _review_row(session, context, identifier):
    row = session.scalar(select(ResidentRegistration).where(
        ResidentRegistration.id == identifier, *context.scope_conditions(ResidentRegistration),
        *staff_conditions(context, ResidentRegistration, REVIEWERS),
    ).with_for_update())
    if row is None:
        raise scope_not_found()
    unit_for(session, context, row.unit_id, roles=REVIEWERS, lock=True)
    return row


def _matched_people(session, row):
    match_cond = Person.full_name_normalized == normalize_person_name(row.full_name)
    if row.identity_hash is not None:
        match_cond = or_(match_cond, and_(Person.identity_hash.is_not(None), Person.identity_hash == row.identity_hash))
    return session.execute(select(Person.id, Person.full_name).select_from(Person).join(
        UnitPersonRelationship, UnitPersonRelationship.person_id == Person.id,
    ).where(
        Person.tenant_id == row.tenant_id, *_active_relationships(row), match_cond,
    ).distinct().limit(6)).all()


def _duplicate_identity(session, row):
    if row.identity_hash is None:
        return False
    if session.scalar(select(ResidentRegistration.id).where(
        ResidentRegistration.tenant_id == row.tenant_id, ResidentRegistration.id != row.id,
        ResidentRegistration.identity_hash == row.identity_hash,
        ResidentRegistration.status == "ACTIVATED",
    ).limit(1)) is not None:
        return True
    return session.scalar(select(Account.id).join(Person, Account.person_id == Person.id).where(
        Account.tenant_id == row.tenant_id,
        Person.tenant_id == row.tenant_id,
        Person.identity_hash == row.identity_hash,
    ).limit(1)) is not None


@router.get("/review")
def review_queue(request: Request, building_id: UUID | None = None, unit_id: UUID | None = None,
                 registration_id: UUID | None = None,
                 status: Literal["SUBMITTED", "WAITING_INFO", "APPROVED", "REJECTED", "ACTIVATED", "LINKED"] | None = None,
                 page: int = Query(1, ge=1, le=10000),
                 context: UserContext = Depends(get_current_user_context)):
    with request.app.state.database.get_session() as session:
        query = select(ResidentRegistration, Unit.unit_number, Building.name).select_from(ResidentRegistration
            ).join(Unit, Unit.id == ResidentRegistration.unit_id).join(Building, Building.id == ResidentRegistration.building_id
            ).where(*context.scope_conditions(ResidentRegistration), *staff_conditions(context, ResidentRegistration, REVIEWERS))
        if registration_id:
            query = query.where(ResidentRegistration.id == registration_id)
        if status:
            query = query.where(ResidentRegistration.status == status)
        elif not registration_id:
            query = query.where(ResidentRegistration.status.in_((*PENDING, "APPROVED")))
        if building_id:
            query = query.where(ResidentRegistration.building_id == building_id)
        if unit_id:
            query = query.where(ResidentRegistration.unit_id == unit_id)
        rows = session.execute(query.order_by(ResidentRegistration.created_at.desc(), ResidentRegistration.id)
                               .offset((page - 1) * 25).limit(26)).all()
        page_entries = rows[:25]
        page_rows = [row for row, _, _ in page_entries]
        today = date.today()

        # Batch 1: verify active owner confirmations for the page without N+1 queries.
        confirmer_ids = {r.owner_confirmed_by for r in page_rows if r.owner_confirmed_by}
        confirmer_person_by_account: dict[UUID, UUID] = {}
        if confirmer_ids:
            confirmer_person_by_account = {
                aid: pid for aid, pid in session.execute(
                    select(Account.id, Account.person_id).where(
                        Account.id.in_(confirmer_ids),
                        Account.tenant_id == context.tenant_id,
                        Account.is_active.is_(True),
                        Account.person_id.is_not(None),
                    )
                ).all()
            }
        confirmer_families = person_families_batch(
            session, context.tenant_id, set(confirmer_person_by_account.values())
        ) if confirmer_person_by_account else {}
        active_owners_by_unit: dict[UUID, set[UUID]] = defaultdict(set)
        if confirmer_families:
            all_family_pids = {pid for fam in confirmer_families.values() for pid in fam}
            confirmed_unit_ids = {
                r.unit_id for r in page_rows if r.owner_confirmed_by in confirmer_person_by_account
            }
            if confirmed_unit_ids and all_family_pids:
                for uid, pid in session.execute(
                    select(UnitPersonRelationship.unit_id, UnitPersonRelationship.person_id).where(
                        UnitPersonRelationship.tenant_id == context.tenant_id,
                        UnitPersonRelationship.unit_id.in_(confirmed_unit_ids),
                        UnitPersonRelationship.person_id.in_(all_family_pids),
                        UnitPersonRelationship.relationship_type == "owner",
                        UnitPersonRelationship.valid_from <= today,
                        or_(UnitPersonRelationship.valid_to.is_(None), UnitPersonRelationship.valid_to > today),
                    )
                ).all():
                    active_owners_by_unit[uid].add(pid)

        # Batch 2: detect duplicate activated registrations or existing accounts by identity_hash.
        hashes = {r.identity_hash for r in page_rows if r.identity_hash}
        activated_ids_by_hash: dict[str, set[UUID]] = defaultdict(set)
        account_hashes: set[str] = set()
        if hashes:
            for id_hash, reg_id in session.execute(
                select(ResidentRegistration.identity_hash, ResidentRegistration.id).where(
                    ResidentRegistration.tenant_id == context.tenant_id,
                    ResidentRegistration.identity_hash.in_(hashes),
                    ResidentRegistration.status == "ACTIVATED",
                )
            ).all():
                activated_ids_by_hash[id_hash].add(reg_id)
            account_hashes = set(session.scalars(
                select(Person.identity_hash).join(Account, Account.person_id == Person.id).where(
                    Account.tenant_id == context.tenant_id,
                    Person.tenant_id == context.tenant_id,
                    Person.identity_hash.in_(hashes),
                )
            ).all())

        # Batch 3: load active unit people for SUBMITTED rows without existing account.
        match_unit_ids = {r.unit_id for r in page_rows if r.status == "SUBMITTED" and not r.account_id}
        unit_people: dict[UUID, list[tuple[UUID, str, str | None, str | None]]] = defaultdict(list)
        if match_unit_ids:
            seen_unit_person: set[tuple[UUID, UUID]] = set()
            for uid, pid, full_name, full_name_norm, id_hash in session.execute(
                select(
                    UnitPersonRelationship.unit_id,
                    Person.id,
                    Person.full_name,
                    Person.full_name_normalized,
                    Person.identity_hash,
                )
                .select_from(Person)
                .join(UnitPersonRelationship, UnitPersonRelationship.person_id == Person.id)
                .where(
                    Person.tenant_id == context.tenant_id,
                    UnitPersonRelationship.tenant_id == context.tenant_id,
                    UnitPersonRelationship.unit_id.in_(match_unit_ids),
                    UnitPersonRelationship.valid_from <= today,
                    or_(UnitPersonRelationship.valid_to.is_(None), UnitPersonRelationship.valid_to > today),
                )
                .order_by(Person.full_name, Person.id)
            ).all():
                key = (uid, pid)
                if key not in seen_unit_person:
                    seen_unit_person.add(key)
                    unit_people[uid].append((pid, full_name, full_name_norm, id_hash))

        items = []
        for row, unit_number, building_name in page_entries:
            confirmer_pid = confirmer_person_by_account.get(row.owner_confirmed_by) if row.owner_confirmed_by else None
            owner_confirmed = bool(
                confirmer_pid
                and (confirmer_families.get(confirmer_pid, {confirmer_pid}) & active_owners_by_unit.get(row.unit_id, set()))
            )
            duplicate_identity = bool(
                row.identity_hash
                and (
                    row.identity_hash in account_hashes
                    or any(rid != row.id for rid in activated_ids_by_hash.get(row.identity_hash, ()))
                )
            )
            matching_people = []
            if row.status == "SUBMITTED" and not row.account_id:
                target_norm = normalize_person_name(row.full_name)
                for pid, full_name, full_name_norm, id_hash in unit_people.get(row.unit_id, ()):
                    if (target_norm and full_name_norm == target_norm) or (row.identity_hash is not None and id_hash == row.identity_hash):
                        matching_people.append({"id": pid, "full_name": full_name})
                        if len(matching_people) >= 6:
                            break
            items.append({
                "id": row.id, "version": row.version, "status": row.status, "full_name": row.full_name,
                "unit_number": unit_number, "building_name": building_name, "relationship_type": row.relationship_type,
                "residency_type": row.residency_type, "identity_type": row.identity_type,
                "identity_suffix": row.identity_suffix, "birth_date": row.birth_date,
                "phone_masked": mask_phone(row.phone) if row.phone else None,
                "email_masked": mask_email(row.email) if row.email else None, "owner_confirmed": owner_confirmed,
                "decision_reason": row.decision_reason, "supplement": row.supplement,
                "existing_account": row.account_id is not None, "activation_delivery": row.activation_delivery,
                "duplicate_identity": duplicate_identity,
                "matching_people": matching_people,
            })
        return {"items": items, "has_more": len(rows) > 25}


def _link_relation(session, row, person_id):
    if row.relationship_type == "owner":
        if not _active_owner(session, row, person_id):
            raise AppError("ERR-REGISTRATION-OWNER", "Chọn hồ sơ chủ sở hữu đã được ghi nhận cho căn hộ.", 409)
        return
    exists = session.scalar(select(UnitPersonRelationship.id).where(
        *_active_relationships(row), UnitPersonRelationship.person_id.in_(person_family(session, row.tenant_id, person_id)),
    ).limit(1))
    if not exists:
        session.add(UnitPersonRelationship(tenant_id=row.tenant_id, site_id=row.site_id,
            building_id=row.building_id, unit_id=row.unit_id, person_id=person_id,
            relationship_type=row.relationship_type, limited_access=True, valid_from=date.today()))


@router.post("/review/{identifier}/decision")
def decide(identifier: UUID, body: RegistrationDecision, request: Request, response: Response,
           context: UserContext = Depends(get_current_user_context)):
    dispatch = None
    with request.app.state.database.get_session() as session:
        row = _review_row(session, context, identifier)
        require_version(row.version, body.expected_version)
        if row.status != "SUBMITTED" or row.account_id == context.account_id:
            raise AppError("ERR-REGISTRATION-STATE", "Hồ sơ hiện chưa thể duyệt.", 409)
        if body.action == "APPROVE":
            if body.activation_channel and row.account_id:
                raise AppError("ERR-REGISTRATION-CHANNEL", "Cư dân dùng tài khoản hiện có sau khi liên kết căn hộ.", 422)
            if not _owner_remains(session, row) and not body.evidence_reference:
                raise AppError("ERR-REGISTRATION-EVIDENCE", "Cần xác nhận của chủ căn hoặc căn cứ đối chiếu tại quầy.", 422)
            if row.account_id:
                account = session.scalar(select(Account).where(Account.id == row.account_id,
                    Account.tenant_id == row.tenant_id, Account.is_active.is_(True)))
                if account is None or account.person_id != row.person_id:
                    raise scope_not_found()
                _link_relation(session, row, account.person_id)
                row.status = "LINKED"
            else:
                if not body.identity_number:
                    raise AppError("ERR-REGISTRATION-IDENTITY", "Số định danh đối chiếu chưa khớp hồ sơ.", 422)
                try:
                    normalized_id = validate_identity_number(row.identity_type, body.identity_number.get_secret_value())
                except ValueError:
                    raise AppError("ERR-REGISTRATION-IDENTITY", "Số định danh đối chiếu chưa khớp hồ sơ.", 422) from None
                expected_hash, _ = identity_digest(
                    request.app.state.settings.auth_secret(), row.tenant_id, row.identity_type, normalized_id
                )
                if not hmac.compare_digest(expected_hash, row.identity_hash or ""):
                    raise AppError("ERR-REGISTRATION-IDENTITY", "Số định danh đối chiếu chưa khớp hồ sơ.", 422)
                if _duplicate_identity(session, row):
                    raise AppError("ERR-REGISTRATION-DUPLICATE", "Hồ sơ đã có tài khoản. Dùng tài khoản hiện có để đề nghị liên kết căn hộ.", 409)
                matches = {p.id for p in _matched_people(session, row)}
                if body.person_id is not None and body.person_id not in matches:
                    raise scope_not_found()
                if body.person_id and not body.evidence_reference:
                    raise AppError("ERR-REGISTRATION-EVIDENCE", "Cần ghi căn cứ đối chiếu khi sử dụng hồ sơ cá nhân đã có.", 422)
                if matches and not body.person_id and not body.evidence_reference:
                    raise AppError("ERR-REGISTRATION-EVIDENCE", "Hồ sơ trùng tên cần chọn hồ sơ phù hợp hoặc ghi căn cứ phân biệt.", 422)
                if row.relationship_type == "owner" and (not body.person_id or not _active_owner(session, row, body.person_id)):
                    raise AppError("ERR-REGISTRATION-OWNER", "Chọn hồ sơ chủ sở hữu đã được ghi nhận cho căn hộ.", 422)
                if body.person_id and session.scalar(select(Account.id).where(
                        Account.person_id == body.person_id, Account.tenant_id == row.tenant_id)):
                    raise AppError("ERR-REGISTRATION-DUPLICATE", "Hồ sơ đã có tài khoản. Dùng tài khoản hiện có để đề nghị liên kết căn hộ.", 409)
                row.person_id = body.person_id
                row.status = "APPROVED"
            row.evidence_reference = body.evidence_reference
        else:
            row.status = "WAITING_INFO" if body.action == "SUPPLEMENT" else "REJECTED"
        row.decided_by = context.account_id
        row.decided_at = utc_now()
        row.decision_reason = body.reason
        row.version += 1
        _audit(session, context, request, row, body.action.lower())
        if body.activation_channel:
            dispatch = _prepare_activation(session, context, request, row, body.activation_channel, body.evidence_reference)
        result = _status(row, session)
        session.commit()

    if dispatch is not None:
        result = _finish_activation(identifier, dispatch, request, response, context)
    return result


def _prepare_activation(session, context, request, row, channel, evidence_reference):
    now = utc_now()
    if row.status != "APPROVED":
        raise AppError("ERR-REGISTRATION-STATE", "Chỉ cấp mã cho hồ sơ đã duyệt và đang chờ kích hoạt.", 409)
    if channel == "COUNTER" and not evidence_reference:
        raise AppError("ERR-REGISTRATION-EVIDENCE", "Cần ghi căn cứ đối chiếu khi giao mã tại quầy.", 422)
    if channel == "EMAIL" and not row.email:
        raise AppError("ERR-REGISTRATION-EMAIL", "Hồ sơ chưa có địa chỉ email.", 422)
    if row.activation_delivery == "EMAIL_SENDING" and row.activation_until:
        sending_since = row.activation_until - EMAIL_ACTIVATION_LIFETIME
        timeout = request.app.state.settings.smtp_timeout_seconds
        if now - sending_since < timedelta(seconds=max(60, timeout * 8)):
            raise AppError("ERR-REGISTRATION-SENDING", "Email đang được gửi. Vui lòng kiểm tra lại sau.", 409)

    token = secrets.token_urlsafe(40)
    row.activation_hash = _digest(request, "activation", token)
    row.activation_until = now + (EMAIL_ACTIVATION_LIFETIME if channel == "EMAIL" else COUNTER_ACTIVATION_LIFETIME)
    row.activation_delivery = "EMAIL_SENDING" if channel == "EMAIL" else "COUNTER"
    row.version += 1
    _audit(session, context, request, row, "activation-" + channel.lower(), evidence_reference=evidence_reference)
    return _ActivationDispatch(channel, token, row.email, row.activation_until, row.version)


def _finish_activation(identifier, dispatch, request, response, context):
    from app.services.portal_mail import send_message

    settings = request.app.state.settings
    response.headers["Cache-Control"] = "private, no-store"
    if dispatch.channel == "COUNTER":
        return {"id": identifier, "status": "APPROVED", "delivery": "COUNTER", "activation_delivery": "COUNTER",
                "token": dispatch.token, "expires_at": dispatch.expires_at, "version": dispatch.version}

    query = urlencode({"registration": str(identifier), "token": dispatch.token})
    url = settings.portal_public_url.rstrip("/") + "/#/resident-activation?" + query
    failure_code = None
    try:
        send_message(settings, dispatch.email, "GreenCity - Kích hoạt tài khoản cư dân",
                     f"Mở liên kết dùng một lần để đặt mật khẩu:\n{url}\nMã hết hạn sau 24 giờ.")
    except AppError as error:
        failure_code = "ERR-MAIL-NOT-CONFIGURED" if error.code == "ERR-MAIL-NOT-CONFIGURED" else "EMAIL_FAILED"
    except (OSError, ValueError):
        failure_code = "EMAIL_FAILED"
    with request.app.state.database.get_session() as session:
        row = _review_row(session, context, identifier)
        if row.status == "APPROVED" and row.version == dispatch.version:
            row.activation_delivery = "EMAIL_FAILED" if failure_code else "EMAIL"
            if failure_code:
                row.activation_hash = None
                row.activation_until = None
            row.version += 1
            _audit(session, context, request, row, "activation-email-result")
        result = {"id": row.id, "status": row.status, "delivery": row.activation_delivery,
                  "activation_delivery": row.activation_delivery, "version": row.version,
                  "expires_at": row.activation_until}
        if row.status == "APPROVED" and row.activation_delivery == "EMAIL_FAILED" and failure_code:
            result["delivery_error"] = failure_code
        session.commit()
        return result


@router.post("/review/{identifier}/activation")
def deliver(identifier: UUID, body: RegistrationDelivery, request: Request, response: Response,
            context: UserContext = Depends(get_current_user_context)):
    from app.services.portal_mail import require_smtp

    with request.app.state.database.get_session() as session:
        row = _review_row(session, context, identifier)
        require_version(row.version, body.expected_version)
        dispatch = _prepare_activation(session, context, request, row, body.channel, body.evidence_reference)
        if body.channel == "EMAIL":
            require_smtp(request.app.state.settings)
        session.commit()
    return _finish_activation(identifier, dispatch, request, response, context)


@router.post("/{identifier}/activate")
def activate(identifier: UUID, body: RegistrationActivation, request: Request, response: Response):
    token_hash = _digest(request, "activation", body.token.get_secret_value())
    with request.app.state.database.get_session() as session:
        row = session.scalar(select(ResidentRegistration).where(ResidentRegistration.id == identifier).with_for_update())
        if (row is None or row.status != "APPROVED" or not row.activation_until
                or row.activation_until <= utc_now() or not hmac.compare_digest(token_hash, row.activation_hash or "")):
            raise AppError("ERR-REGISTRATION-TOKEN", "Mã kích hoạt không hợp lệ hoặc đã hết hạn.", 422)
        lock_login_identity(session, row.identity_hash)
        session.scalar(select(Unit.id).where(Unit.id == row.unit_id).with_for_update())
        if not row.evidence_reference and not _owner_remains(session, row):
            raise AppError("ERR-REGISTRATION-EVIDENCE", "Xác nhận căn hộ cần được kiểm tra lại.", 409)
        if _duplicate_identity(session, row):
            raise AppError("ERR-REGISTRATION-DUPLICATE", "Hồ sơ đã có tài khoản. Dùng tài khoản hiện có để đề nghị liên kết căn hộ.", 409)
        if row.person_id:
            person = session.scalar(select(Person).where(Person.id == row.person_id,
                Person.tenant_id == row.tenant_id).with_for_update())
            if person is None or session.scalar(select(Account.id).where(
                    Account.person_id == row.person_id, Account.tenant_id == row.tenant_id)):
                raise AppError("ERR-REGISTRATION-DUPLICATE", "Hồ sơ đã có tài khoản. Dùng tài khoản hiện có để đề nghị liên kết căn hộ.", 409)
            if person.birth_date is None and row.birth_date is not None:
                person.birth_date = row.birth_date
            if person.identity_hash is None and row.identity_hash is not None:
                person.identity_type = row.identity_type
                person.identity_hash = row.identity_hash
                person.identity_suffix = row.identity_suffix
            if person.residency_type is None and row.residency_type is not None:
                person.residency_type = row.residency_type
            if person.phone is None and row.phone is not None:
                person.phone = row.phone
                person.phone_masked = mask_phone(row.phone)
            if person.email is None and row.email is not None:
                person.email = row.email
                person.email_masked = mask_email(row.email)
        else:
            person = Person(tenant_id=row.tenant_id, full_name=row.full_name, phone=row.phone,
                phone_masked=mask_phone(row.phone), email=row.email,
                email_masked=mask_email(row.email) if row.email else "",
                birth_date=row.birth_date, identity_type=row.identity_type,
                identity_hash=row.identity_hash, identity_suffix=row.identity_suffix,
                residency_type=row.residency_type)
            session.add(person)
            session.flush()
        _link_relation(session, row, person.id)
        account = Account(tenant_id=row.tenant_id, person_id=person.id, full_name=person.full_name,
            username="cudan_" + uuid4().hex, hashed_password=hash_password(body.password.get_secret_value()),
            email=row.email if row.activation_delivery in {"EMAIL", "EMAIL_SENDING"} else None,
            email_verified_at=utc_now() if row.activation_delivery in {"EMAIL", "EMAIL_SENDING"} else None)
        session.add(account)
        session.flush()
        session.add(AccountRole(account_id=account.id, role="resident", site_id=row.site_id))
        row.account_id = account.id
        row.person_id = person.id
        row.status = "ACTIVATED"
        row.version += 1
        row.activation_hash = None
        session.flush()
        context = context_for_account(session, account, row.site_id)
        _audit(session, context, request, row, "activate")
        result = _status(row, session)
        session.commit()
    response.headers["Cache-Control"] = "private, no-store"
    return result
