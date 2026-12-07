"""Department heads issue invitations only for their department and buildings."""
import hashlib
import secrets
from datetime import datetime, timedelta
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import and_, or_, select

from app.core.exceptions import AppError
from app.core.policy import UserContext, get_current_user_context, scope_not_found
from app.models.account import Account, AccountRole
from app.models.building import Building
from app.models.operational_control import AccountInvitation, OperationsRecord
from app.models.site import Site
from app.schemas.operational_control import RosterData, StaffData
from app.schemas.staff_provisioning import (
    HeadDesignation, StaffCounterDelivery, StaffInvitationAction, StaffOnboardingProfile, StaffOnboardingShift,
)
from app.services.operational_control import data_model, event, financial_lock
from app.services.operations_records import validate_links
from app.services.r2 import audit, require_version, utc_now
from app.services.resident_portal import scope_values
from app.services.sad_work import active_on, staff_catalogs
from app.services.staff_provisioning import (
    DESIGNATABLE_ROLES, assert_designator, can_designate, grant_roles,
    issuing_grants, staff_authority, locked_invitation,
)

router = APIRouter(prefix="/portal/staff-provisioning", tags=["Staff provisioning"])


@router.get("/options")
def options(request: Request, context: UserContext = Depends(get_current_user_context)):
    with request.app.state.database.get_session() as session:
        grants = issuing_grants(session, context)
        buildings = session.scalars(select(Building).join(Site).where(
            Site.id == context.assert_active_site(), Site.tenant_id == context.tenant_id,
        ).order_by(Building.code)).all()
        scopes = []
        for building in buildings:
            roles = sorted({role for grant in grants if grant.building_id in (None, building.id)
                            for role in grant_roles(grant)})
            if roles:
                scopes.append({"building_id": building.id, "building_name": building.name, "roles": roles})
        return {"scopes": scopes, "can_designate": can_designate(session, context),
                "email_enabled": request.app.state.settings.smtp_enabled}


@router.get("/heads")
def heads(request: Request, username: str = Query(min_length=3, max_length=100),
          context: UserContext = Depends(get_current_user_context)):
    with request.app.state.database.get_session() as session:
        assert_designator(session, context)
        rows = session.execute(select(AccountRole, Account.username, Account.full_name, Building.name)
            .join(Account, Account.id == AccountRole.account_id)
            .outerjoin(Building, Building.id == AccountRole.building_id).where(
                Account.tenant_id == context.tenant_id, Account.is_active.is_(True),
                Account.username == username.strip(), AccountRole.site_id == context.assert_active_site(),
                AccountRole.role.in_(DESIGNATABLE_ROLES), AccountRole.effective_at(),
            ).order_by(AccountRole.role, AccountRole.id)).all()
        return {"items": [{"id": grant.id, "username": name, "full_name": full_name,
                           "role": grant.role, "building_name": building_name,
                           "can_provision_staff": grant.can_provision_staff}
                          for grant, name, full_name, building_name in rows]}


@router.post("/heads/{identifier}")
def designate(identifier: UUID, body: HeadDesignation, request: Request,
              context: UserContext = Depends(get_current_user_context)):
    with request.app.state.database.get_session() as session:
        assert_designator(session, context)
        grant = session.scalar(select(AccountRole).join(Account).where(
            AccountRole.id == identifier, Account.tenant_id == context.tenant_id, Account.is_active.is_(True),
            AccountRole.site_id == context.assert_active_site(), AccountRole.effective_at(),
            AccountRole.role.in_(DESIGNATABLE_ROLES),
        ).with_for_update(of=AccountRole))
        if grant is None:
            raise scope_not_found()
        before = grant.can_provision_staff
        grant.can_provision_staff = body.enabled
        audit(session, context, request, event_type="StaffProvisioningAuthority", action="designate",
              resource_type="AccountRole", resource_id=grant.id, building_id=grant.building_id,
              before={"can_provision_staff": before}, after={"can_provision_staff": body.enabled,
              "role": grant.role, "reason": body.reason})
        session.commit()
        return {"id": grant.id, "can_provision_staff": grant.can_provision_staff}


@router.get("/invitations")
def invitations(request: Request, username: str | None = Query(None, max_length=100),
                page: int = Query(1, ge=1, le=10000),
                context: UserContext = Depends(get_current_user_context)):
    with request.app.state.database.get_session() as session:
        grants = issuing_grants(session, context)
        allowed = [and_(AccountInvitation.staff_role.in_(grant_roles(grant)),
                       AccountInvitation.building_id == grant.building_id if grant.building_id else True)
                   for grant in grants if grant_roles(grant)]
        if not allowed:
            raise AppError("ERR-STAFF-AUTHORITY", "Bạn chưa được giao quyền cấp tài khoản nhân viên.", 403)
        query = select(AccountInvitation, Account.username, Account.full_name, Building.name, Account.is_active).join(
            Account, Account.id == AccountInvitation.target_account_id).join(
            Building, Building.id == AccountInvitation.building_id).where(
                *context.scope_conditions(AccountInvitation),
                AccountInvitation.invitation_kind == "STAFF",
                or_(*allowed),
            )
        if username:
            query = query.where(Account.username == username.strip())
        rows = session.execute(query.order_by(AccountInvitation.created_at.desc(), AccountInvitation.id)
                               .offset((page - 1) * 25).limit(26)).all()
        now = utc_now()
        return {"items": [{"id": row.id, "username": name, "full_name": full_name,
                           "building_name": building_name, "role": row.staff_role, "email": row.email,
                           "status": "EXPIRED" if row.expires_at <= now and row.status in {"PENDING", "SENT"} else row.status,
                           "can_onboard": row.status == "USED" and account_active,
                           "delivery_status": row.delivery_status, "delivery_channel": row.delivery_channel,
                           "expires_at": row.expires_at, "version": row.version}
                          for row, name, full_name, building_name, account_active in rows[:25]], "has_more": len(rows) > 25}


def _onboarding_invitation(session, context, identifier):
    invitation, account = locked_invitation(session, context, identifier)
    if not invitation.staff_role:
        raise scope_not_found()
    role = session.scalar(select(AccountRole.id).where(
        AccountRole.account_id == account.id, AccountRole.site_id == invitation.site_id,
        AccountRole.building_id == invitation.building_id, AccountRole.role == invitation.staff_role,
        AccountRole.effective_at(),
    ))
    if invitation.status != "USED" or not account.is_active or role is None:
        raise AppError("ERR-STAFF-ONBOARDING-STATE", "Tài khoản nhân viên cần được kích hoạt và còn quyền tại tòa nhà.", 409)
    return invitation, account


def _onboarding_profile(session, invitation, account):
    profile = OperationsRecord
    return session.scalar(select(profile).where(
        profile.tenant_id == invitation.tenant_id, profile.site_id == invitation.site_id,
        profile.building_id == invitation.building_id, profile.kind == "STAFF",
        profile.data["account_id"].as_string() == str(account.id),
        profile.status.in_(("APPROVED", "SUBMITTED", "DRAFT", "REJECTED")),
    ).order_by((profile.status == "APPROVED").desc(), (profile.status == "SUBMITTED").desc(),
               (profile.status == "DRAFT").desc(), profile.created_at.desc(), profile.id).limit(1))


def _profile_summary(profile, context):
    if profile is None:
        return None
    return {"id": profile.id, "status": profile.status, "version": profile.version,
            "editable": profile.account_id == context.account_id and profile.related_id is None
                        and profile.status in {"DRAFT", "REJECTED"},
            **{field: profile.data[field] for field in ("team", "position", "territory", "skills")}}


def _catalog_choices(session, invitation):
    fields = {"TEAM": "team", "POSITION": "position", "TERRITORY": "territory"}
    choices = {field: {} for field in fields.values()}
    for catalog in staff_catalogs(session, invitation):
        field = fields.get(catalog.data["catalog"])
        if field and active_on(catalog, utc_now().date()):
            for entry in catalog.data["entries"]:
                if entry["active"]:
                    choices[field][entry["code"]] = {"code": entry["code"], "name": entry["name"],
                                                     "catalog_id": catalog.id}
    return choices


def _profile_shifts(profile):
    shift = OperationsRecord
    return select(shift).where(
        shift.tenant_id == profile.tenant_id, shift.site_id == profile.site_id,
        shift.building_id == profile.building_id, shift.kind == "ROSTER",
        shift.data["staff_id"].as_string() == str(profile.id),
    )


def _shift_summary(shift):
    return {"id": shift.id, "status": shift.status, "version": shift.version,
            **{field: shift.data[field] for field in ("starts_at", "ends_at", "required_skill", "task")}}


@router.get("/invitations/{identifier}/onboarding")
def onboarding(identifier: UUID, request: Request, context: UserContext = Depends(get_current_user_context)):
    with request.app.state.database.get_session() as session:
        invitation, account = _onboarding_invitation(session, context, identifier)
        profile = _onboarding_profile(session, invitation, account)
        choices = _catalog_choices(session, invitation) if profile is None or profile.status in {"DRAFT", "REJECTED"} else {}
        shifts = session.scalars(_profile_shifts(profile).order_by(
            OperationsRecord.created_at.desc(), OperationsRecord.id).limit(10)) if profile else []
        return {"profile": _profile_summary(profile, context), "choices": {
            field: [{"code": entry["code"], "name": entry["name"]} for entry in entries.values()]
            for field, entries in choices.items()}, "shifts": [_shift_summary(shift) for shift in shifts]}


@router.post("/invitations/{identifier}/onboarding")
def submit_onboarding(identifier: UUID, body: StaffOnboardingProfile, request: Request,
                      context: UserContext = Depends(get_current_user_context)):
    with request.app.state.database.get_session() as session:
        financial_lock(session, context)
        invitation, account = _onboarding_invitation(session, context, identifier)
        profile = _onboarding_profile(session, invitation, account)
        if profile and profile.status in {"APPROVED", "SUBMITTED"}:
            return _profile_summary(profile, context)
        if profile:
            if not _profile_summary(profile, context)["editable"]:
                raise AppError("ERR-STAFF-ONBOARDING-PROFILE", "Người lập cần hoàn tất hồ sơ nhân sự đang có.", 409)
            require_version(profile.version, body.expected_version)
        elif body.expected_version is not None:
            raise AppError("ERR-STAFF-ONBOARDING-PROFILE", "Hồ sơ nhân sự đã thay đổi. Vui lòng tải lại.", 409)
        values = body.model_dump(exclude={"expected_version"})
        catalogs = _catalog_choices(session, invitation)
        selected = [entries.get(values[field]) for field, entries in catalogs.items()]
        if any(entry is None for entry in selected):
            raise AppError("ERR-STAFF-CATALOG", "Nhân sự cần mã tổ/vị trí/địa bàn thuộc danh mục có hiệu lực.", 422)
        data = data_model(StaffData, {**(profile.data if profile else {}), **values,
            "account_id": account.id, "catalog_ids": [entry["catalog_id"] for entry in selected],
            "skills": list(dict.fromkeys(body.skills)),
        }).model_dump(mode="json")
        if profile is None:
            profile = OperationsRecord(**scope_values(context, building_id=invitation.building_id),
                kind="STAFF", title=account.full_name, data=data, status="SUBMITTED")
            session.add(profile)
        else:
            profile.data = data
            profile.status = "SUBMITTED"
            profile.version += 1
        validate_links(session, context, profile)
        event(session, context, profile, "SUBMIT", "Tiếp nhận nhân viên từ lời mời đã kích hoạt.")
        result = _profile_summary(profile, context)
        session.commit()
        return result


@router.post("/invitations/{identifier}/onboarding/shift")
def submit_shift(identifier: UUID, body: StaffOnboardingShift, request: Request,
                 context: UserContext = Depends(get_current_user_context)):
    with request.app.state.database.get_session() as session:
        financial_lock(session, context)
        invitation, account = _onboarding_invitation(session, context, identifier)
        profile = _onboarding_profile(session, invitation, account)
        if profile is None or profile.status != "APPROVED":
            raise AppError("ERR-STAFF-ONBOARDING-PROFILE", "Hồ sơ nhân sự cần được duyệt trước khi phân ca.", 409)
        data = data_model(RosterData, {**body.model_dump(), "staff_id": profile.id}).model_dump(mode="json")
        for shift in session.scalars(_profile_shifts(profile).where(
                OperationsRecord.status.in_(("SUBMITTED", "APPROVED", "IN_PROGRESS")))):
            if (datetime.fromisoformat(shift.data["starts_at"]) == body.starts_at
                    and datetime.fromisoformat(shift.data["ends_at"]) == body.ends_at
                    and shift.data["required_skill"] == body.required_skill and shift.data["task"] == body.task):
                return _shift_summary(shift)
        shift = OperationsRecord(**scope_values(context, building_id=invitation.building_id),
            kind="ROSTER", title=f"Ca làm việc · {account.full_name}"[:200], data=data, status="SUBMITTED")
        validate_links(session, context, shift)
        session.add(shift)
        event(session, context, shift, "SUBMIT", "Gửi duyệt ca làm việc khi tiếp nhận nhân viên.")
        result = _shift_summary(shift)
        session.commit()
        return result


@router.post("/invitations/{identifier}/counter")
def counter(identifier: UUID, body: StaffCounterDelivery, request: Request,
            context: UserContext = Depends(get_current_user_context)):
    with request.app.state.database.get_session() as session:
        row, target = locked_invitation(session, context, identifier)
        if not row.staff_role:
            raise scope_not_found()
        require_version(row.version, body.expected_version)
        if target.is_active or row.status not in {"PENDING", "SENT"}:
            raise AppError("ERR-STATE-TRANSITION", "Lời mời không còn khả dụng.", 409)
        grant = staff_authority(session, context, row.building_id, row.staff_role, lock=True)
        token = secrets.token_urlsafe(48)
        row.token_hash = hashlib.sha256(("account-invitation:" + token).encode()).hexdigest()
        row.issuer_role_id = grant.id
        row.expires_at = utc_now() + timedelta(hours=1)
        row.delivery_status = "COUNTER"
        row.delivery_channel = "COUNTER"
        row.status = "SENT"
        row.version += 1
        event(session, context, row, "COUNTER", body.reason)
        audit(session, context, request, event_type="StaffInvitationDelivery", action="counter",
              resource_type="AccountInvitation", resource_id=row.id, building_id=row.building_id,
              after={"verification_reference": body.verification_reference, "version": row.version})
        result = {"id": row.id, "username": target.username, "token": token,
                  "expires_at": row.expires_at, "version": row.version}
        session.commit()
        return result


@router.post("/invitations/{identifier}/revoke")
def revoke(identifier: UUID, body: StaffInvitationAction, request: Request,
           context: UserContext = Depends(get_current_user_context)):
    with request.app.state.database.get_session() as session:
        row, target = locked_invitation(session, context, identifier)
        require_version(row.version, body.expected_version)
        if target.is_active or row.status not in {"PENDING", "SENT"}:
            raise AppError("ERR-STATE-TRANSITION", "Lời mời không còn khả dụng.", 409)
        row.status = "REVOKED"
        row.token_hash = None
        row.version += 1
        event(session, context, row, "REVOKE", body.reason)
        session.commit()
        return {"id": row.id, "status": row.status, "version": row.version}
