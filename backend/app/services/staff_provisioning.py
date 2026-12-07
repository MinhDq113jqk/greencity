"""Live, building-scoped authority for employee account invitations."""
from sqlalchemy import or_, select

from app.core.exceptions import AppError
from app.core.policy import scope_not_found
from app.models.account import Account, AccountRole
from app.models.building import Building
from app.models.operational_control import AccountInvitation
from app.models.site import Site
from app.services.account_control import is_tenant_admin

STAFF_ROLES = ("commercial_manager", "cskh", "accountant", "technical_lead", "technician", "cleaning", "security")
DESIGNATABLE_ROLES = ("commercial_manager", "cskh", "accountant", "cleaning", "security")
ISSUER_ROLES = ("admin", "director", *DESIGNATABLE_ROLES, "technical_lead")
MERCHANT_ISSUER_ROLES = ("director", "commercial_manager")


def grant_roles(grant):
    if grant.role in {"admin", "director"}:
        return STAFF_ROLES
    if grant.role == "technical_lead" and grant.building_id is not None:
        return ("technician",)
    if grant.role in DESIGNATABLE_ROLES and grant.can_provision_staff:
        if grant.role in {"accountant", "commercial_manager"} or grant.building_id is not None:
            return (grant.role,)
    return ()


def issuing_grants(session, context, *, lock=False):
    query = select(AccountRole).join(Account, Account.id == AccountRole.account_id).where(
        AccountRole.account_id == context.account_id, Account.tenant_id == context.tenant_id,
        Account.is_active.is_(True), AccountRole.effective_at(),
        or_(AccountRole.site_id == context.assert_active_site(),
            (AccountRole.role == "admin") & AccountRole.site_id.is_(None) & AccountRole.building_id.is_(None)),
    ).order_by(AccountRole.id)
    if lock:
        query = query.with_for_update(of=AccountRole)
    return list(session.scalars(query))


def can_designate(session, context):
    return any(grant.role in {"admin", "director"} and grant.building_id is None
               for grant in issuing_grants(session, context))


def assert_designator(session, context):
    if not can_designate(session, context):
        raise AppError("ERR-STAFF-AUTHORITY", "Chỉ Giám đốc hoặc quản trị viên có thẩm quyền mới được chỉ định trưởng bộ phận.", 403)


def staff_authority(session, context, building_id, role, *, lock=False):
    if role not in STAFF_ROLES:
        raise AppError("ERR-STAFF-ROLE", "Chọn vai trò nhân viên thuộc bộ phận được quản lý.", 403)
    building = session.scalar(select(Building).join(Site, Site.id == Building.site_id).where(
        Building.id == building_id, Site.id == context.assert_active_site(), Site.tenant_id == context.tenant_id,
    ))
    if building is None:
        raise scope_not_found()
    for grant in issuing_grants(session, context, lock=lock):
        if grant.building_id in (None, building_id) and role in grant_roles(grant):
            return grant
    raise AppError("ERR-STAFF-AUTHORITY", "Bạn chưa có quyền cấp tài khoản cho bộ phận và tòa nhà này.", 403)


def merchant_authority(session, context, building_id, *, lock=False):
    building = session.scalar(select(Building).join(Site, Site.id == Building.site_id).where(
        Building.id == building_id, Site.id == context.assert_active_site(), Site.tenant_id == context.tenant_id,
    ))
    if building is None:
        raise scope_not_found()
    for grant in issuing_grants(session, context, lock=lock):
        if grant.role in MERCHANT_ISSUER_ROLES and grant.building_id in (None, building_id):
            return grant
    raise AppError("ERR-MERCHANT-AUTHORITY", "Bạn chưa có quyền cấp mã mời tài khoản kinh doanh tại tòa nhà này.", 403)


def invitation_authority(session, context, row, *, lock=False):
    if row.tenant_id != context.tenant_id or row.site_id != context.assert_active_site():
        raise scope_not_found()
    if getattr(row, "invitation_kind", "STAFF") == "MERCHANT":
        if row.business_id is None or row.building_id is None:
            raise scope_not_found()
        merchant_authority(session, context, row.building_id, lock=lock)
    elif row.staff_role:
        staff_authority(session, context, row.building_id, row.staff_role, lock=lock)
    elif not is_tenant_admin(session, context):
        raise scope_not_found()


def locked_invitation(session, context, identifier):
    initial = session.scalar(select(AccountInvitation).where(
        AccountInvitation.id == identifier, *context.scope_conditions(AccountInvitation),
    ))
    if initial is None:
        raise scope_not_found()
    # Canonical lock order: CommercialBusiness (when present) -> Account -> AccountRole (issuer) -> AccountInvitation.
    if initial.business_id is not None:
        from app.models.commercial_business import CommercialBusiness
        business = session.scalar(select(CommercialBusiness).where(
            CommercialBusiness.id == initial.business_id,
            CommercialBusiness.tenant_id == context.tenant_id,
            CommercialBusiness.site_id == context.assert_active_site(),
        ).with_for_update())
        if business is None:
            raise scope_not_found()
    target = session.scalar(select(Account).where(Account.id == initial.target_account_id,
        Account.tenant_id == context.tenant_id).with_for_update())
    if target is None:
        raise scope_not_found()
    invitation_authority(session, context, initial, lock=True)
    row = session.scalar(select(AccountInvitation).where(AccountInvitation.id == identifier)
                         .with_for_update().execution_options(populate_existing=True))
    return row, target


def assert_issuer_current(session, row):
    if getattr(row, "invitation_kind", "STAFF") == "MERCHANT":
        if row.business_id is None or row.issuer_role_id is None:
            raise AppError("ERR-MERCHANT-ISSUER", "Mã mời kinh doanh thiếu thông tin thẩm quyền cấp.", 409)
        grant = session.scalar(select(AccountRole).join(Account, Account.id == AccountRole.account_id).where(
            AccountRole.id == row.issuer_role_id,
            Account.tenant_id == row.tenant_id,
            Account.is_active.is_(True),
            AccountRole.effective_at(),
        ).with_for_update(of=AccountRole))
        valid_issuer = (
            grant is not None
            and grant.role in MERCHANT_ISSUER_ROLES
            and grant.site_id == row.site_id
            and grant.building_id in (None, row.building_id)
        )
        if not valid_issuer:
            raise AppError(
                "ERR-MERCHANT-ISSUER",
                "Thẩm quyền người cấp mã mời đã thay đổi. Vui lòng liên hệ Phòng Kinh doanh để cấp lại mã mời.",
                409,
            )
        target_account = session.get(Account, row.target_account_id)
        target_roles = session.scalars(select(AccountRole).where(AccountRole.account_id == row.target_account_id)).all()
        if target_account is None or target_account.person_id is not None or len(target_roles) != 1:
            raise AppError(
                "ERR-MERCHANT-ISSUER",
                "Cấu hình vai trò tài khoản kinh doanh không hợp lệ. Vui lòng liên hệ Phòng Kinh doanh.",
                409,
            )
        target = target_roles[0]
        if (
            target.role != "merchant"
            or target.site_id != row.site_id
            or target.building_id != row.building_id
            or target.can_provision_staff
        ):
            raise AppError(
                "ERR-MERCHANT-ISSUER",
                "Cấu hình vai trò tài khoản kinh doanh không hợp lệ. Vui lòng liên hệ Phòng Kinh doanh.",
                409,
            )
        return
    if row.issuer_role_id is None:
        return  # Existing invitations retain their original administrative workflow.
    grant = session.scalar(select(AccountRole).join(Account, Account.id == AccountRole.account_id).where(
        AccountRole.id == row.issuer_role_id,
        Account.tenant_id == row.tenant_id, Account.is_active.is_(True), AccountRole.effective_at(),
    ).with_for_update(of=AccountRole))
    valid_scope = grant is not None and (
        grant.site_id == row.site_id or grant.role == "admin" and grant.site_id is None
    ) and grant.building_id in (None, row.building_id)
    if not valid_scope or row.staff_role not in grant_roles(grant):
        raise AppError("ERR-STAFF-ISSUER", "Quyền cấp tài khoản đã thay đổi. Liên hệ trưởng bộ phận để cấp lại lời mời.", 409)
    target_roles = session.scalars(select(AccountRole).where(AccountRole.account_id == row.target_account_id)).all()
    if len(target_roles) != 1:
        raise AppError("ERR-STAFF-ISSUER", "Quyền cấp tài khoản đã thay đổi. Liên hệ trưởng bộ phận để cấp lại lời mời.", 409)
    target = target_roles[0]
    if (target.role != row.staff_role or target.site_id != row.site_id
            or target.building_id != row.building_id or target.can_provision_staff):
        raise AppError("ERR-STAFF-ISSUER", "Quyền cấp tài khoản đã thay đổi. Liên hệ trưởng bộ phận để cấp lại lời mời.", 409)
