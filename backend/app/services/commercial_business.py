"""Domain logic, RBAC/SoD, canonical locks, read-time compliance gate, and household voting for Commercial Businesses."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import re
import secrets
from typing import Any
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError

from app.core.exceptions import AppError
from app.core.policy import UserContext, scope_not_found
from app.core.security import hash_password
from app.models.account import Account, AccountRole
from app.models.building import Building
from app.models.commercial_business import (
    CommercialAmenityProposal,
    CommercialAmenityVote,
    CommercialBusiness,
    CommercialBusinessEvent,
    CommercialBusinessLicense,
    CommercialCategoryPolicy,
    CommercialComplianceTask,
    CommercialDocument,
    CommercialFitoutRequest,
    CommercialStaffCard,
)
from app.models.operational_control import AccountInvitation, OperationsRecord
from app.models.person import UnitPersonRelationship
from app.models.property import PropertyNode
from app.models.sad_extensions import CommercialLedger
from app.models.unit import Unit
from app.services.outbox import enqueue_notification
from app.services.r2 import require_version, utc_now
from app.services.resident_portal import resident, scope_values, staff_conditions, view
from app.services.staff_provisioning import merchant_authority

VN_TZ = timezone(timedelta(hours=7))

COMMERCIAL_ADMIN_ROLES = ("director", "commercial_manager")
COMMERCIAL_DIRECTOR_ROLES = ("director",)
COMMERCIAL_TECH_ROLES = ("technical_lead",)
COMMERCIAL_FINANCE_ROLES = ("accountant",)
COMMERCIAL_SECURITY_ROLES = ("director", "commercial_manager", "security")
COMMERCIAL_STAFF_READ_ROLES = (
    "admin",
    "director",
    "commercial_manager",
    "cskh",
    "accountant",
    "technical_lead",
    "security",
)


class PolicyRebasedConflict(Exception):
    """Raised after rebasing business to a newer active policy so the caller commits WAITING_INFO then returns 409."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class PermitAlreadyRenewedConflict(Exception):
    """Raised after auto-resolving stale compliance tasks so the caller commits RESOLVED_RENEWED before returning 409."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def business_date(now: datetime | None = None) -> date:
    return (now or utc_now()).astimezone(VN_TZ).date()


def norm_legal_ref(value: str | None) -> str:
    if not value:
        return ""
    return re.sub(r"[\s._-]+", "", value.strip()).upper()


def mask_phone(raw_phone: str) -> str:
    cleaned = re.sub(r"\s+", "", raw_phone.strip())
    if "*" in cleaned and len(cleaned) >= 7:
        return cleaned[:40]
    digits = re.sub(r"\D", "", cleaned)
    if len(digits) >= 7:
        return f"{digits[:3]}***{digits[-4:]}"
    return f"{cleaned[:2]}***"


def hash_identity(identity_type: str, raw_ref: str) -> str:
    normalized = f"commercial-id:{identity_type.upper()}:{norm_legal_ref(raw_ref)}"
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def next_commercial_code(session, site_id: UUID, building_code: str, prefix: str, model) -> str:
    count = int(
        session.scalar(
            select(func.count()).select_from(model).where(model.site_id == site_id)
        )
        or 0
    )
    seq = count + 1
    code_col = model.card_code if hasattr(model, "card_code") else model.code
    while True:
        candidate = f"{prefix}-{building_code}-{seq:06d}"
        exists = session.scalar(
            select(model.id).where(model.site_id == site_id, code_col == candidate).limit(1)
        )
        if not exists:
            return candidate
        seq += 1


def log_commercial_event(
    session,
    context: UserContext,
    *,
    building_id: UUID | None,
    entity_type: str,
    entity_id: UUID,
    business_id: UUID | None,
    action: str,
    reason: str,
    snapshot: dict[str, Any] | None = None,
) -> CommercialBusinessEvent:
    ev = CommercialBusinessEvent(
        tenant_id=context.tenant_id,
        site_id=context.assert_active_site(),
        building_id=building_id,
        account_id=context.account_id,
        entity_type=entity_type,
        entity_id=entity_id,
        business_id=business_id,
        actor_id=context.account_id,
        action=action,
        reason=(reason or "").strip()[:2000],
        snapshot=snapshot or {},
    )
    session.add(ev)
    return ev


def _lock_category_capacity(
    session,
    *,
    tenant_id: UUID,
    site_id: UUID,
    building_id: UUID,
    category: str,
) -> None:
    """Serialize ACTIVE quota counts within a (tenant, site, building, category) bucket in the current transaction."""
    material = f"commercial-category-cap:{tenant_id}:{site_id}:{building_id}:{category}"
    lock_key = int.from_bytes(hashlib.sha256(material.encode("utf-8")).digest()[:8], "big", signed=True)
    session.execute(select(func.pg_advisory_xact_lock(lock_key)))


def _assert_category_capacity(
    session,
    *,
    row: CommercialBusiness,
    live_pol: CommercialCategoryPolicy | None,
) -> None:
    if live_pol is None or live_pol.max_active_count is None:
        return
    _lock_category_capacity(
        session,
        tenant_id=row.tenant_id,
        site_id=row.site_id,
        building_id=row.building_id,
        category=row.category,
    )
    active_cnt = int(
        session.scalar(
            select(func.count())
            .select_from(CommercialBusiness)
            .where(
                CommercialBusiness.tenant_id == row.tenant_id,
                CommercialBusiness.site_id == row.site_id,
                CommercialBusiness.building_id == row.building_id,
                CommercialBusiness.category == row.category,
                CommercialBusiness.status == "ACTIVE",
                CommercialBusiness.id != row.id,
            )
        )
        or 0
    )
    if active_cnt >= live_pol.max_active_count:
        raise AppError(
            "ERR-CATEGORY-QUOTA-EXCEEDED",
            f"Tòa nhà đã đạt số lượng cơ sở {row.category} tối đa ({live_pol.max_active_count}).",
            409,
        )


def active_policy_at(
    session,
    *,
    tenant_id: UUID,
    site_id: UUID,
    building_id: UUID | None,
    category: str,
    on_date: date,
) -> CommercialCategoryPolicy | None:
    stmt = (
        select(CommercialCategoryPolicy)
        .where(
            CommercialCategoryPolicy.tenant_id == tenant_id,
            CommercialCategoryPolicy.site_id == site_id,
            CommercialCategoryPolicy.category == category,
            CommercialCategoryPolicy.status == "APPROVED",
            CommercialCategoryPolicy.effective_from <= on_date,
            or_(
                CommercialCategoryPolicy.effective_to.is_(None),
                CommercialCategoryPolicy.effective_to > on_date,
            ),
        )
    )
    if building_id is not None:
        stmt = stmt.where(
            or_(
                CommercialCategoryPolicy.building_id == building_id,
                CommercialCategoryPolicy.building_id.is_(None),
            )
        )
    else:
        stmt = stmt.where(CommercialCategoryPolicy.building_id.is_(None))
    rows = session.scalars(stmt).all()
    if not rows:
        return None
    # Building-specific policy overrides site-wide policy, then highest policy_version wins.
    rows.sort(
        key=lambda r: (
            1 if (building_id is not None and r.building_id == building_id) else 0,
            r.policy_version,
            r.effective_from,
        ),
        reverse=True,
    )
    return rows[0]


def resolve_required_permits(
    category: str,
    operation_profile: dict[str, Any] | None,
    policy: CommercialCategoryPolicy | None = None,
) -> tuple[list[str], bool]:
    prof = operation_profile or {}
    permits: list[str] = ["BUSINESS_REGISTRATION"]
    tech_required = False

    def _add(code: str) -> None:
        if code and code not in permits:
            permits.append(code)

    alteration = bool(prof.get("structural_or_mep_alteration"))
    rules = (policy.activity_permit_rules or {}) if policy else {}

    # PCCC & CNCH sizing under Law 55/2024/QH15 & Decree 105/2025/ND-CP
    if alteration:
        for p in rules.get("alteration_permits", ["FIRE_ACCEPTANCE_DOC"]):
            _add(p)
        tech_required = True
    elif category in {"GYM", "SUPERMARKET", "FNB", "BEAUTY_SPA", "CLINIC", "EDUCATION"}:
        _add("FIRE_SAFETY_DOSSIER")

    # Activity-specific statutory permits
    if prof.get("is_pharmacy"):
        _add("PHARMACY_ELIGIBILITY_GPP")
        tech_required = True
    elif prof.get("has_invasive_procedure") or prof.get("is_medical_clinic") or category == "CLINIC":
        _add("MEDICAL_PRACTICE_LICENSE")
        _add("MEDICAL_WASTE_CONTRACT")
        tech_required = True
    elif category == "BEAUTY_SPA":
        # Non-invasive spa under Decree 96/2023/ND-CP does NOT require medical practice license
        tech_required = True

    if category in {"FNB", "SUPERMARKET"} or prof.get("has_heat_cooking") or prof.get("has_fresh_or_prepared_food"):
        if prof.get("packaged_food_only") and not prof.get("has_heat_cooking") and not prof.get("has_fresh_or_prepared_food"):
            _add("FOOD_SAFETY_COMMITMENT")
        else:
            _add("FOOD_SAFETY_CERT")
        tech_required = True
    elif prof.get("packaged_food_only"):
        _add("FOOD_SAFETY_COMMITMENT")

    if category == "GYM":
        tech_required = True
        if prof.get("mandatory_sports_enterprise"):
            _add("SPORTS_ELIGIBILITY_CERT")

    if category == "EDUCATION":
        _add("EDUCATION_OPERATION_PERMIT")
        tech_required = True

    for p in rules.get("base_permits", []):
        _add(p)
    for p in rules.get("required_permits", []):
        _add(p)
    if "technical_review_required" in rules:
        tech_required = bool(rules["technical_review_required"]) or tech_required

    return permits, tech_required


def is_license_currently_valid(
    lic: CommercialBusinessLicense,
    doc: CommercialDocument | None,
    today: date,
) -> bool:
    """Enforce all 6 mandatory read-time permit validity conditions."""
    if lic.verification_status != "VERIFIED":
        return False
    if lic.revoked_at is not None:
        return False
    if lic.effective_from > today:
        return False
    if lic.expires_on is not None and lic.expires_on < today:
        return False
    if lic.commercial_document_id is None or doc is None:
        return False
    if doc.quarantined or doc.revoked_at is not None:
        return False
    return True


def _compliance_breakdown_from_pairs(
    business: CommercialBusiness,
    pairs: list[tuple[CommercialBusinessLicense, CommercialDocument | None]],
    d: date,
) -> dict[str, Any]:
    required = list(business.required_permits_snapshot or ["BUSINESS_REGISTRATION"])
    valid_by_type: dict[str, CommercialBusinessLicense] = {}
    pending_renewals: list[str] = []
    quarantined_hit = False
    for lic, doc in pairs:
        if lic.verification_status == "PENDING" and lic.replaces_license_id is not None:
            pending_renewals.append(lic.license_type)
        if doc is not None and (doc.quarantined or doc.revoked_at is not None) and lic.verification_status == "VERIFIED":
            quarantined_hit = True
        if lic.license_type not in valid_by_type and is_license_currently_valid(lic, doc, d):
            valid_by_type[lic.license_type] = lic

    missing_or_invalid = [req for req in required if req not in valid_by_type]
    is_compliant = len(missing_or_invalid) == 0
    return {
        "is_compliant": is_compliant,
        "required_permits": required,
        "verified_active_permits": list(valid_by_type.keys()),
        "missing_or_invalid_permits": missing_or_invalid,
        "pending_renewal_types": sorted(set(pending_renewals)),
        "has_quarantined_or_revoked_doc": quarantined_hit,
        "checked_on": d.isoformat(),
    }


def _batch_compliance_breakdowns(
    session,
    businesses: list[CommercialBusiness],
    *,
    today: date,
) -> dict[UUID, dict[str, Any]]:
    if not businesses:
        return {}
    biz_ids = [b.id for b in businesses]
    pairs_rows = session.execute(
        select(CommercialBusinessLicense, CommercialDocument)
        .outerjoin(
            CommercialDocument,
            CommercialDocument.id == CommercialBusinessLicense.commercial_document_id,
        )
        .where(CommercialBusinessLicense.business_id.in_(biz_ids))
        .order_by(
            CommercialBusinessLicense.business_id,
            CommercialBusinessLicense.effective_from.desc(),
            CommercialBusinessLicense.created_at.desc(),
        )
    ).all()
    pairs_by_biz: dict[UUID, list[tuple[CommercialBusinessLicense, CommercialDocument | None]]] = {}
    for lic, doc in pairs_rows:
        pairs_by_biz.setdefault(lic.business_id, []).append((lic, doc))
    return {
        b.id: _compliance_breakdown_from_pairs(b, pairs_by_biz.get(b.id, []), today)
        for b in businesses
    }


def business_compliance_breakdown(
    session,
    business: CommercialBusiness,
    *,
    today: date | None = None,
) -> dict[str, Any]:
    d = today or business_date()
    stmt = (
        select(CommercialBusinessLicense, CommercialDocument)
        .outerjoin(
            CommercialDocument,
            CommercialDocument.id == CommercialBusinessLicense.commercial_document_id,
        )
        .where(CommercialBusinessLicense.business_id == business.id)
        .order_by(CommercialBusinessLicense.effective_from.desc(), CommercialBusinessLicense.created_at.desc())
    )
    pairs = session.execute(stmt).all()
    return _compliance_breakdown_from_pairs(business, pairs, d)


def business_currently_compliant(
    session,
    business: CommercialBusiness,
    *,
    today: date | None = None,
) -> bool:
    return bool(business_compliance_breakdown(session, business, today=today)["is_compliant"])


def ensure_open_compliance_task(
    session,
    *,
    business: CommercialBusiness,
    kind: str,
    trigger_date: date,
    trigger_license_ids: list[str],
    now: datetime | None = None,
) -> CommercialComplianceTask:
    ts = now or utc_now()
    existing = session.scalar(
        select(CommercialComplianceTask)
        .where(
            CommercialComplianceTask.business_id == business.id,
            CommercialComplianceTask.kind == kind,
            CommercialComplianceTask.status == "OPEN",
        )
        .with_for_update()
    )
    if existing is not None:
        merged = list(dict.fromkeys([*(existing.trigger_license_ids or []), *trigger_license_ids]))
        if merged != (existing.trigger_license_ids or []):
            existing.trigger_license_ids = merged
            existing.version += 1
        return existing

    task = CommercialComplianceTask(
        tenant_id=business.tenant_id,
        site_id=business.site_id,
        building_id=business.building_id,
        account_id=business.account_id,
        business_id=business.id,
        kind=kind,
        trigger_date=trigger_date,
        trigger_license_ids=list(dict.fromkeys(trigger_license_ids)),
        assigned_role="director",
        due_at=ts + timedelta(hours=24),
        status="OPEN",
    )
    try:
        with session.begin_nested():
            session.add(task)
            session.flush()
        return task
    except IntegrityError:
        existing_retry = session.scalar(
            select(CommercialComplianceTask)
            .where(
                CommercialComplianceTask.business_id == business.id,
                CommercialComplianceTask.kind == kind,
                CommercialComplianceTask.status == "OPEN",
            )
            .with_for_update()
        )
        if existing_retry is not None:
            merged = list(dict.fromkeys([*(existing_retry.trigger_license_ids or []), *trigger_license_ids]))
            existing_retry.trigger_license_ids = merged
            existing_retry.version += 1
            return existing_retry
        raise


def auto_resolve_compliance_tasks_if_renewed(
    session,
    context: UserContext,
    business: CommercialBusiness,
    *,
    today: date | None = None,
) -> list[CommercialComplianceTask]:
    d = today or business_date()
    if not business_currently_compliant(session, business, today=d):
        return []
    open_tasks = session.scalars(
        select(CommercialComplianceTask)
        .where(
            CommercialComplianceTask.business_id == business.id,
            CommercialComplianceTask.status == "OPEN",
        )
        .with_for_update()
    ).all()
    resolved: list[CommercialComplianceTask] = []
    now = utc_now()
    for t in open_tasks:
        t.status = "RESOLVED_RENEWED"
        t.resolved_by_id = context.account_id
        t.resolved_at = now
        t.resolution_note = "Hồ sơ gia hạn / chứng từ hợp lệ đã được xác minh đủ điều kiện."
        t.version += 1
        resolved.append(t)
    if business.status == "ACTIVE" and business.compliance_status != "COMPLIANT":
        business.compliance_status = "COMPLIANT"
        business.version += 1
    return resolved


def validate_business_lease_binding(
    session,
    context: UserContext,
    *,
    building_id: UUID,
    property_node_id: UUID,
    tax_code: str,
    commercial_lease_id: UUID | None,
    commercial_space_record_id: UUID | None = None,
    current_business_id: UUID | None = None,
) -> tuple[OperationsRecord | None, OperationsRecord | None]:
    node = session.scalar(
        select(PropertyNode).where(
            PropertyNode.id == property_node_id,
            PropertyNode.tenant_id == context.tenant_id,
            PropertyNode.site_id == context.assert_active_site(),
        )
    )
    if node is None or node.building_id != building_id:
        raise scope_not_found()
    if node.status != "ACTIVE" or node.kind not in ("COMMERCIAL_SPACE", "COMMON_AREA"):
        raise AppError("ERR-COMMERCIAL-SPACE", "Mặt bằng thương mại chưa ở trạng thái hoạt động hợp lệ.", 409)

    space_rec: OperationsRecord | None = None
    if commercial_space_record_id is not None:
        space_rec = session.scalar(
            select(OperationsRecord).where(
                OperationsRecord.id == commercial_space_record_id,
                *context.scope_conditions(OperationsRecord),
                OperationsRecord.building_id == building_id,
                OperationsRecord.kind == "COMMERCIAL_SPACE",
            )
        )
        if space_rec is None:
            raise scope_not_found()
        if str(space_rec.data.get("property_node_id")) != str(property_node_id):
            raise AppError("ERR-LEASE-SPACE-MISMATCH", "Hồ sơ mặt bằng không khớp mã vị trí mặt bằng của cơ sở.", 409)

    if commercial_lease_id is None:
        return space_rec, None

    lease = session.scalar(
        select(OperationsRecord).where(
            OperationsRecord.id == commercial_lease_id,
            *context.scope_conditions(OperationsRecord),
            OperationsRecord.building_id == building_id,
            OperationsRecord.kind == "COMMERCIAL_LEASE",
        )
    )
    if lease is None:
        raise scope_not_found()
    if lease.status not in ("APPROVED", "IN_PROGRESS"):
        raise AppError("ERR-LEASE-INACTIVE", "Hợp đồng thuê mặt bằng phải đang ở trạng thái hiệu lực (APPROVED/IN_PROGRESS).", 409)

    agreement = (lease.data or {}).get("agreement")
    if not isinstance(agreement, dict) and (lease.data or {}).get("proposal_id"):
        prop = session.get(OperationsRecord, UUID(str(lease.data["proposal_id"])))
        agreement = (prop.data if prop else None) or {}
    if not isinstance(agreement, dict):
        raise AppError("ERR-LEASE-INVALID", "Hợp đồng thuê thiếu thông tin thỏa thuận nguồn.", 409)

    lease_space_id = agreement.get("space_id")
    lease_space = session.get(OperationsRecord, UUID(str(lease_space_id))) if lease_space_id else None
    if lease_space is None or lease_space.kind != "COMMERCIAL_SPACE":
        raise AppError("ERR-LEASE-SPACE-MISMATCH", "Không tìm thấy hồ sơ mặt bằng nguồn của hợp đồng thuê.", 409)
    if str(lease_space.data.get("property_node_id")) != str(property_node_id):
        raise AppError(
            "ERR-LEASE-SPACE-MISMATCH",
            "Hợp đồng thuê thuộc mặt bằng khác, không khớp vị trí đăng ký của cơ sở kinh doanh.",
            409,
        )
    if commercial_space_record_id is not None and lease_space.id != commercial_space_record_id:
        raise AppError("ERR-LEASE-SPACE-MISMATCH", "Hợp đồng thuê không khớp bản ghi mặt bằng đã chọn.", 409)

    lease_party_ref = norm_legal_ref(str(agreement.get("legal_reference") or ""))
    biz_tax_ref = norm_legal_ref(tax_code)
    if not lease_party_ref or lease_party_ref != biz_tax_ref:
        raise AppError(
            "ERR-LEASE-PARTY-MISMATCH",
            "Mã số pháp lý / MST trên hợp đồng thuê không khớp với đơn vị kinh doanh đăng ký.",
            409,
        )

    dup_q = select(CommercialBusiness.id).where(
        CommercialBusiness.commercial_lease_id == commercial_lease_id,
        CommercialBusiness.status.not_in(("REJECTED", "CLOSED")),
    )
    if current_business_id is not None:
        dup_q = dup_q.where(CommercialBusiness.id != current_business_id)
    if session.scalar(dup_q.limit(1)):
        raise AppError("ERR-LEASE-ALREADY-BOUND", "Hợp đồng thuê này đã gắn với một hồ sơ cơ sở đang mở khác.", 409)

    return space_rec or lease_space, lease


def load_business_for_actor(
    session,
    context: UserContext,
    business_id: UUID,
    *,
    staff_roles: tuple[str, ...] = COMMERCIAL_STAFF_READ_ROLES,
    lock: bool = False,
) -> CommercialBusiness:
    stmt = select(CommercialBusiness).where(
        CommercialBusiness.id == business_id,
        *context.scope_conditions(CommercialBusiness),
    )
    if context.is_merchant():
        stmt = stmt.where(CommercialBusiness.owner_account_id == context.account_id)
    else:
        context.assert_role(*staff_roles)
        stmt = stmt.where(*staff_conditions(context, CommercialBusiness, staff_roles))
    if lock:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    row = session.scalar(stmt)
    if row is None:
        raise scope_not_found()
    return row


def preload_businesses_serialization_context(
    session,
    businesses: list[CommercialBusiness],
    *,
    today: date | None = None,
    include_invitations: bool = False,
    precomputed_compliance: dict[UUID, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    d = today or business_date()
    if not businesses:
        return {
            "compliance_by_biz_id": {},
            "buildings_by_id": {},
            "nodes_by_id": {},
            "invitations_by_biz_id": {},
        }

    comp_map: dict[UUID, dict[str, Any]] = dict(precomputed_compliance or {})
    missing_comp = [b for b in businesses if b.id not in comp_map]
    if missing_comp:
        comp_map.update(_batch_compliance_breakdowns(session, missing_comp, today=d))

    bldg_ids = {b.building_id for b in businesses if b.building_id is not None}
    buildings_by_id = (
        {
            bldg.id: bldg
            for bldg in session.scalars(select(Building).where(Building.id.in_(bldg_ids))).all()
        }
        if bldg_ids
        else {}
    )

    node_ids = {b.property_node_id for b in businesses if b.property_node_id is not None}
    nodes_by_id = (
        {
            node.id: node
            for node in session.scalars(select(PropertyNode).where(PropertyNode.id.in_(node_ids))).all()
        }
        if node_ids
        else {}
    )

    invitations_by_biz_id: dict[UUID, AccountInvitation] = {}
    if include_invitations:
        biz_ids = [b.id for b in businesses]
        inv_rows = session.scalars(
            select(AccountInvitation)
            .where(
                AccountInvitation.business_id.in_(biz_ids),
                AccountInvitation.status.in_(("PENDING", "SENT")),
            )
            .distinct(AccountInvitation.business_id)
            .order_by(AccountInvitation.business_id, AccountInvitation.created_at.desc())
        ).all()
        invitations_by_biz_id = {inv.business_id: inv for inv in inv_rows if inv.business_id is not None}

    return {
        "compliance_by_biz_id": comp_map,
        "buildings_by_id": buildings_by_id,
        "nodes_by_id": nodes_by_id,
        "invitations_by_biz_id": invitations_by_biz_id,
    }


def serialize_business_for_staff_or_merchant(
    session,
    business: CommercialBusiness,
    *,
    today: date | None = None,
    include_sensitive: bool = True,
    include_invitation: bool = True,
    preloaded: dict[str, Any] | None = None,
) -> dict[str, Any]:
    d = today or business_date()
    data = view(business)
    data.pop("identity_hash", None)
    if preloaded is not None:
        comp = preloaded["compliance_by_biz_id"].get(business.id) or business_compliance_breakdown(session, business, today=d)
        bldg = preloaded["buildings_by_id"].get(business.building_id)
        node = preloaded["nodes_by_id"].get(business.property_node_id)
        active_inv = preloaded["invitations_by_biz_id"].get(business.id) if include_invitation else None
    else:
        comp = business_compliance_breakdown(session, business, today=d)
        bldg = session.get(Building, business.building_id)
        node = session.get(PropertyNode, business.property_node_id)
        active_inv = (
            session.scalar(
                select(AccountInvitation)
                .where(
                    AccountInvitation.business_id == business.id,
                    AccountInvitation.status.in_(("PENDING", "SENT")),
                )
                .order_by(AccountInvitation.created_at.desc())
                .limit(1)
            )
            if include_invitation
            else None
        )
    if not include_sensitive:
        for hidden_field in (
            "tax_code",
            "commercial_lease_id",
            "commercial_space_record_id",
            "representative_email",
            "identity_type",
            "owner_account_id",
        ):
            data[hidden_field] = None
    data["building_code"] = bldg.code if bldg else None
    data["building_name"] = bldg.name if bldg else None
    data["property_node_code"] = node.code if node else None
    data["property_node_name"] = node.name if node else None
    data["live_compliance"] = comp
    data["directory_eligible_now"] = bool(
        business.status == "ACTIVE" and business.directory_visible and comp["is_compliant"]
    )
    data["active_invitation"] = view(active_inv) if active_inv else None
    return data


def live_open_state(operating_hours: dict[str, Any] | None, now: datetime | None = None) -> dict[str, Any]:
    ts = (now or utc_now()).astimezone(VN_TZ)
    day_keys = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
    day_key = day_keys[ts.weekday()]
    raw = str((operating_hours or {}).get(day_key) or (operating_hours or {}).get("daily") or "").strip()
    if not raw or raw.upper() in {"CLOSED", "OFF", "NGHI"}:
        return {"state": "CLOSED", "today_window": raw or "Đang nghỉ", "minutes_until_close": None}
    if "24/7" in raw or "00:00-24:00" in raw:
        return {"state": "OPEN_NOW", "today_window": "24/7", "minutes_until_close": 1440}
    m = re.match(r"^(\d{1,2}):(\d{2})\s*[-–]\s*(\d{1,2}):(\d{2})$", raw)
    if not m:
        return {"state": "SCHEDULED", "today_window": raw, "minutes_until_close": None}
    sh, sm, eh, em = (int(m.group(i)) for i in range(1, 5))
    cur_min = ts.hour * 60 + ts.minute
    start_min = sh * 60 + sm
    end_min = eh * 60 + em
    if start_min <= cur_min < end_min:
        rem = end_min - cur_min
        return {
            "state": "CLOSING_SOON" if rem <= 30 else "OPEN_NOW",
            "today_window": raw,
            "minutes_until_close": rem,
        }
    return {"state": "CLOSED", "today_window": raw, "minutes_until_close": None}


def serialize_business_for_resident(
    session,
    business: CommercialBusiness,
    *,
    today: date | None = None,
    now: datetime | None = None,
    preloaded: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Resident-safe public directory payload (never exposes tax_code, lease, ledger, or raw documents)."""
    d = today or business_date(now)
    if preloaded is not None:
        comp = preloaded["compliance_by_biz_id"].get(business.id) or business_compliance_breakdown(session, business, today=d)
        bldg = preloaded["buildings_by_id"].get(business.building_id)
        node = preloaded["nodes_by_id"].get(business.property_node_id)
    else:
        comp = business_compliance_breakdown(session, business, today=d)
        bldg = session.get(Building, business.building_id)
        node = session.get(PropertyNode, business.property_node_id)
    open_info = live_open_state(business.operating_hours, now=now)
    return {
        "id": str(business.id),
        "code": business.code,
        "building_id": str(business.building_id),
        "building_code": bldg.code if bldg else None,
        "building_name": bldg.name if bldg else None,
        "space_code": node.code if node else None,
        "brand_name": business.brand_name,
        "category": business.category,
        "description": business.description,
        "service_tags": list(business.service_tags or []),
        "operating_hours": dict(business.operating_hours or {}),
        "open_state": open_info["state"],
        "today_hours": open_info["today_window"],
        "minutes_until_close": open_info["minutes_until_close"],
        "hotline": business.hotline,
        "contact_email": business.contact_email,
        "floor_label": business.floor_label,
        "wayfinding_note": business.wayfinding_note,
        "resident_perk": business.resident_perk,
        "verified_permit_types": comp["verified_active_permits"],
        "verified_badge": bool(comp["is_compliant"]),
    }


def compliant_directory_businesses_with_context(
    session,
    *,
    tenant_id: UUID,
    site_id: UUID,
    today: date | None = None,
    category: str | None = None,
    building_id: UUID | None = None,
    search: str | None = None,
) -> tuple[list[CommercialBusiness], dict[str, Any]]:
    d = today or business_date()
    stmt = select(CommercialBusiness).where(
        CommercialBusiness.tenant_id == tenant_id,
        CommercialBusiness.site_id == site_id,
        CommercialBusiness.status == "ACTIVE",
        CommercialBusiness.directory_visible.is_(True),
    )
    if category:
        stmt = stmt.where(CommercialBusiness.category == category)
    if building_id:
        stmt = stmt.where(CommercialBusiness.building_id == building_id)
    candidates = session.scalars(stmt.order_by(CommercialBusiness.brand_name.asc())).all()
    q_norm = (search or "").strip().lower()
    matched: list[CommercialBusiness] = []
    for biz in candidates:
        if q_norm:
            hay = " ".join(
                [
                    biz.brand_name or "",
                    biz.description or "",
                    biz.resident_perk or "",
                    biz.floor_label or "",
                    " ".join(str(t) for t in (biz.service_tags or [])),
                ]
            ).lower()
            if q_norm not in hay:
                continue
        matched.append(biz)

    comp_map = _batch_compliance_breakdowns(session, matched, today=d)
    out = [biz for biz in matched if comp_map[biz.id]["is_compliant"]]
    preloaded = preload_businesses_serialization_context(
        session,
        out,
        today=d,
        include_invitations=False,
        precomputed_compliance=comp_map,
    )
    return out, preloaded


def compliant_directory_businesses(
    session,
    *,
    tenant_id: UUID,
    site_id: UUID,
    today: date | None = None,
    category: str | None = None,
    building_id: UUID | None = None,
    search: str | None = None,
) -> list[CommercialBusiness]:
    out, _ = compliant_directory_businesses_with_context(
        session,
        tenant_id=tenant_id,
        site_id=site_id,
        today=today,
        category=category,
        building_id=building_id,
        search=search,
    )
    return out


def create_commercial_business(session, context: UserContext, body) -> CommercialBusiness:
    context.assert_building_role(body.building_id, *COMMERCIAL_ADMIN_ROLES)
    bldg = session.scalar(
        select(Building).where(
            Building.id == body.building_id,
            Building.site_id == context.assert_active_site(),
        )
    )
    if bldg is None:
        raise scope_not_found()

    space_rec, _ = validate_business_lease_binding(
        session,
        context,
        building_id=body.building_id,
        property_node_id=body.property_node_id,
        tax_code=body.tax_code,
        commercial_lease_id=body.commercial_lease_id,
        commercial_space_record_id=body.commercial_space_record_id,
    )

    today = business_date()
    policy = active_policy_at(
        session,
        tenant_id=context.tenant_id,
        site_id=context.assert_active_site(),
        building_id=body.building_id,
        category=body.category,
        on_date=today,
    )
    if policy is not None and not policy.allowed:
        raise AppError("ERR-CATEGORY-PROHIBITED", "Nhóm ngành nghề này đang bị hạn chế hoặc nghiêm cấm tại tòa nhà.", 409)

    op_dict = body.operation_profile.model_dump(mode="json")
    req_permits, tech_req = resolve_required_permits(body.category, op_dict, policy)
    max_cards = (
        body.max_staff_cards
        if body.max_staff_cards is not None
        else (policy.default_max_staff_cards if policy else 6)
    )

    code = next_commercial_code(session, context.assert_active_site(), bldg.code, "BIZ", CommercialBusiness)
    row = CommercialBusiness(
        **scope_values(context, building_id=body.building_id),
        code=code,
        property_node_id=body.property_node_id,
        commercial_space_record_id=space_rec.id if space_rec else body.commercial_space_record_id,
        commercial_lease_id=body.commercial_lease_id,
        owner_account_id=None,
        representative_name=body.representative_name.strip(),
        representative_phone_masked=mask_phone(body.representative_phone),
        representative_email=body.representative_email,
        identity_type=body.identity_type,
        identity_hash=hash_identity(body.identity_type, body.identity_reference),
        brand_name=body.brand_name.strip(),
        legal_name=body.legal_name.strip(),
        tax_code=body.tax_code.strip(),
        category=body.category,
        operation_profile=op_dict,
        submitted_policy_id=policy.id if policy else None,
        required_permits_snapshot=req_permits,
        description=body.description.strip(),
        service_tags=[t.strip() for t in body.service_tags if t.strip()],
        operating_hours=dict(body.operating_hours or {}),
        hotline=body.hotline,
        contact_email=body.contact_email,
        floor_label=body.floor_label,
        wayfinding_note=body.wayfinding_note,
        area_m2=body.area_m2,
        resident_perk=body.resident_perk,
        directory_visible=body.directory_visible,
        max_staff_cards=max_cards,
        status="DRAFT",
        compliance_status="COMPLIANT",
        technical_review_required=tech_req,
        technical_review_status="PENDING" if tech_req else "NOT_REQUIRED",
    )
    session.add(row)
    session.flush()
    log_commercial_event(
        session,
        context,
        building_id=row.building_id,
        entity_type="CommercialBusiness",
        entity_id=row.id,
        business_id=row.id,
        action="CREATE_COUNTER_DOSSIER",
        reason="Tiếp nhận đăng ký trực tiếp cơ sở kinh doanh tại quầy Phòng Kinh doanh.",
        snapshot={"code": row.code, "category": row.category, "required_permits": req_permits},
    )
    return row


def update_commercial_business(session, context: UserContext, business_id: UUID, body) -> CommercialBusiness:
    row = load_business_for_actor(
        session,
        context,
        business_id,
        staff_roles=COMMERCIAL_ADMIN_ROLES,
        lock=True,
    )
    require_version(row.version, body.expected_version)

    if body.tax_code is not None and norm_legal_ref(body.tax_code) != norm_legal_ref(row.tax_code):
        raise AppError(
            "ERR-NEW-LESSEE-REQUIRES-TURNOVER",
            "Không được đổi mã số thuế/bên thuê trên hồ sơ cũ. Vui lòng đóng hồ sơ cũ và tạo hồ sơ mới cho bên thuê mới.",
            409,
        )

    if context.is_merchant():
        if row.status in {"REJECTED", "CLOSED"}:
            raise AppError("ERR-STATE-TRANSITION", "Hồ sơ đã đóng, không thể chỉnh sửa.", 409)
        disallowed = (
            body.commercial_lease_id is not None
            or body.commercial_space_record_id is not None
            or body.max_staff_cards is not None
            or (body.operation_profile is not None and row.status not in {"DRAFT", "WAITING_INFO"})
        )
        if disallowed:
            raise AppError("ERR-FORBIDDEN", "Đơn vị kinh doanh chỉ được cập nhật thông tin vận hành và liên hệ.", 403)
    else:
        context.assert_building_role(row.building_id, *COMMERCIAL_ADMIN_ROLES)

    new_lease_id = body.commercial_lease_id if body.commercial_lease_id is not None else row.commercial_lease_id
    new_space_id = (
        body.commercial_space_record_id if body.commercial_space_record_id is not None else row.commercial_space_record_id
    )
    if body.commercial_lease_id is not None or body.commercial_space_record_id is not None:
        space_rec, _ = validate_business_lease_binding(
            session,
            context,
            building_id=row.building_id,
            property_node_id=row.property_node_id,
            tax_code=row.tax_code,
            commercial_lease_id=new_lease_id,
            commercial_space_record_id=new_space_id,
            current_business_id=row.id,
        )
        row.commercial_lease_id = new_lease_id
        row.commercial_space_record_id = space_rec.id if space_rec else new_space_id

    if body.operation_profile is not None:
        if row.status not in {"DRAFT", "WAITING_INFO", "SUBMITTED"} and not any(
            r in context.roles for r in COMMERCIAL_ADMIN_ROLES
        ):
            raise AppError("ERR-STATE-TRANSITION", "Không thể đổi cấu hình hoạt động ở trạng thái hiện tại.", 409)
        op_dict = body.operation_profile.model_dump(mode="json")
        row.operation_profile = op_dict
        pol = active_policy_at(
            session,
            tenant_id=row.tenant_id,
            site_id=row.site_id,
            building_id=row.building_id,
            category=row.category,
            on_date=business_date(),
        )
        req_permits, tech_req = resolve_required_permits(row.category, op_dict, pol)
        row.required_permits_snapshot = req_permits
        row.technical_review_required = tech_req
        if tech_req and row.technical_review_status == "NOT_REQUIRED":
            row.technical_review_status = "PENDING"
        elif not tech_req and row.status in {"DRAFT", "WAITING_INFO"}:
            row.technical_review_status = "NOT_REQUIRED"

    for field in (
        "brand_name",
        "description",
        "hotline",
        "contact_email",
        "floor_label",
        "wayfinding_note",
        "resident_perk",
        "directory_visible",
    ):
        val = getattr(body, field)
        if val is not None:
            setattr(row, field, val)
    if body.service_tags is not None:
        row.service_tags = [t.strip() for t in body.service_tags if t.strip()]
    if body.operating_hours is not None:
        row.operating_hours = dict(body.operating_hours)
    if body.max_staff_cards is not None and not context.is_merchant():
        row.max_staff_cards = body.max_staff_cards

    row.version += 1
    log_commercial_event(
        session,
        context,
        building_id=row.building_id,
        entity_type="CommercialBusiness",
        entity_id=row.id,
        business_id=row.id,
        action="UPDATE_PROFILE",
        reason="Cập nhật thông tin hồ sơ cơ sở kinh doanh.",
    )
    return row


def issue_counter_invitation(
    session,
    context: UserContext,
    business_id: UUID,
    body,
) -> tuple[AccountInvitation, str]:
    # Canonical lock order: CommercialBusiness -> Account -> AccountRole (issuer) -> AccountInvitation
    business = session.scalar(
        select(CommercialBusiness)
        .where(
            CommercialBusiness.id == business_id,
            *context.scope_conditions(CommercialBusiness),
        )
        .with_for_update()
    )
    if business is None:
        raise scope_not_found()
    if business.status in {"REJECTED", "CLOSED"}:
        raise AppError("ERR-STATE-TRANSITION", "Không thể cấp mã mời cho hồ sơ đã từ chối hoặc đã đóng.", 409)
    if business.owner_account_id is not None:
        raise AppError(
            "ERR-MERCHANT-ALREADY-BOUND",
            "Hồ sơ cơ sở đã có tài khoản đại diện đang hoạt động. Sử dụng quy trình Đổi người đại diện nếu cần thay thế.",
            409,
        )

    existing_username = session.scalar(
        select(Account.id).where(Account.tenant_id == context.tenant_id, Account.username == body.username.strip())
    )
    if existing_username is not None:
        raise AppError("ERR-CONFLICT", "Tên đăng nhập đã tồn tại trong hệ thống.", 409)

    grant = merchant_authority(session, context, business.building_id, lock=True)

    active_inv = session.scalar(
        select(AccountInvitation)
        .where(
            AccountInvitation.business_id == business.id,
            AccountInvitation.status.in_(("PENDING", "SENT")),
        )
        .with_for_update()
    )
    if active_inv is not None:
        raise AppError(
            "ERR-ACTIVE-INVITATION-EXISTS",
            "Cơ sở này đang có mã mời chưa sử dụng. Vui lòng dùng chức năng Cấp lại mã mời (REISSUE).",
            409,
        )

    target = Account(
        tenant_id=context.tenant_id,
        username=body.username.strip(),
        full_name=(body.full_name or business.representative_name).strip(),
        person_id=None,
        is_active=False,
        must_change_password=False,
        hashed_password=hash_password(secrets.token_urlsafe(48)),
    )
    session.add(target)
    session.flush()
    session.add(
        AccountRole(
            account_id=target.id,
            role="merchant",
            site_id=business.site_id,
            building_id=business.building_id,
            can_provision_staff=False,
        )
    )

    raw_token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(("account-invitation:" + raw_token).encode()).hexdigest()
    inv = AccountInvitation(
        **scope_values(context, building_id=business.building_id),
        business_id=business.id,
        invitation_kind="MERCHANT",
        target_account_id=target.id,
        email=body.email or business.representative_email or f"{body.username.strip()}@counter.local",
        verification_reference=body.verification_reference.strip(),
        token_hash=token_hash,
        expires_at=utc_now() + timedelta(hours=72),
        status="SENT",
        delivery_status="SENT",
        delivery_channel="COUNTER",
        issuer_role_id=grant.id,
        staff_role=None,
    )
    session.add(inv)
    session.flush()
    log_commercial_event(
        session,
        context,
        building_id=business.building_id,
        entity_type="AccountInvitation",
        entity_id=inv.id,
        business_id=business.id,
        action="ISSUE_COUNTER_INVITATION",
        reason=body.verification_reference.strip(),
        snapshot={"username": target.username, "expires_at": inv.expires_at.isoformat()},
    )
    return inv, raw_token


def reissue_or_revoke_counter_invitation(
    session,
    context: UserContext,
    business_id: UUID,
    invitation_id: UUID,
    body,
) -> tuple[AccountInvitation, str | None]:
    # Canonical lock order: CommercialBusiness -> Account -> AccountRole (issuer) -> AccountInvitation
    business = session.scalar(
        select(CommercialBusiness)
        .where(
            CommercialBusiness.id == business_id,
            *context.scope_conditions(CommercialBusiness),
        )
        .with_for_update()
    )
    if business is None:
        raise scope_not_found()

    initial_inv = session.scalar(
        select(AccountInvitation).where(
            AccountInvitation.id == invitation_id,
            AccountInvitation.business_id == business.id,
            *context.scope_conditions(AccountInvitation),
        )
    )
    if initial_inv is None or initial_inv.invitation_kind != "MERCHANT":
        raise scope_not_found()

    target = session.scalar(
        select(Account)
        .where(Account.id == initial_inv.target_account_id, Account.tenant_id == context.tenant_id)
        .with_for_update()
    )
    if target is None:
        raise scope_not_found()

    grant = merchant_authority(session, context, business.building_id, lock=True)

    inv = session.scalar(
        select(AccountInvitation)
        .where(AccountInvitation.id == invitation_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if target.is_active or business.owner_account_id is not None or inv.status in {"USED", "ACCEPTED"}:
        raise AppError(
            "ERR-INVITATION-ALREADY-ACCEPTED",
            "Tài khoản kinh doanh đã được kích hoạt, không thể thu hồi hoặc cấp lại mã mời này.",
            409,
        )
    require_version(inv.version, body.expected_version)
    if inv.status == "REVOKED" and body.action == "REVOKE":
        raise AppError("ERR-STATE-TRANSITION", "Mã mời đã bị thu hồi trước đó.", 409)

    if body.action == "REVOKE":
        inv.status = "REVOKED"
        inv.token_hash = None
        inv.version += 1
        log_commercial_event(
            session,
            context,
            building_id=business.building_id,
            entity_type="AccountInvitation",
            entity_id=inv.id,
            business_id=business.id,
            action="REVOKE_COUNTER_INVITATION",
            reason=body.reason,
        )
        return inv, None

    # REISSUE: rotate token_hash in-place (or reactivate expired unaccepted invitation) under same locked row
    raw_token = secrets.token_urlsafe(32)
    inv.token_hash = hashlib.sha256(("account-invitation:" + raw_token).encode()).hexdigest()
    inv.expires_at = utc_now() + timedelta(hours=72)
    inv.status = "SENT"
    inv.delivery_status = "SENT"
    inv.delivery_channel = "COUNTER"
    inv.issuer_role_id = grant.id
    if body.verification_reference:
        inv.verification_reference = body.verification_reference.strip()
    inv.version += 1
    log_commercial_event(
        session,
        context,
        building_id=business.building_id,
        entity_type="AccountInvitation",
        entity_id=inv.id,
        business_id=business.id,
        action="REISSUE_COUNTER_INVITATION",
        reason=body.reason,
        snapshot={"username": target.username, "expires_at": inv.expires_at.isoformat()},
    )
    return inv, raw_token


def change_representative(
    session,
    context: UserContext,
    business_id: UUID,
    body,
) -> tuple[CommercialBusiness, AccountInvitation, str]:
    """Same-entity representative change approved by Director/Admin under canonical lock order."""
    # 1. Lock CommercialBusiness first
    business = session.scalar(
        select(CommercialBusiness)
        .where(
            CommercialBusiness.id == business_id,
            *context.scope_conditions(CommercialBusiness),
        )
        .with_for_update()
    )
    if business is None:
        raise scope_not_found()
    context.assert_building_role(business.building_id, *COMMERCIAL_DIRECTOR_ROLES)
    require_version(business.version, body.expected_version)

    if business.status in {"REJECTED", "CLOSED"}:
        raise AppError("ERR-STATE-TRANSITION", "Hồ sơ cơ sở đã đóng, không thể đổi người đại diện.", 409)
    if body.tax_code is not None and norm_legal_ref(body.tax_code) != norm_legal_ref(business.tax_code):
        raise AppError(
            "ERR-NEW-LESSEE-REQUIRES-TURNOVER",
            "Đổi sang pháp nhân/hộ kinh doanh khác bắt buộc đóng hồ sơ cơ sở cũ và mở hồ sơ + hợp đồng mới.",
            409,
        )
    if session.scalar(
        select(Account.id).where(Account.tenant_id == context.tenant_id, Account.username == body.new_username.strip())
    ):
        raise AppError("ERR-CONFLICT", "Tên đăng nhập mới đã tồn tại.", 409)

    # 2. Lock existing Accounts associated with this business (owner + any pending invite target) sorted by UUID
    pending_invs = session.scalars(
        select(AccountInvitation).where(
            AccountInvitation.business_id == business.id,
            AccountInvitation.status.in_(("PENDING", "SENT")),
        )
    ).all()
    account_ids_to_lock = sorted(
        {
            *(
                [business.owner_account_id]
                if business.owner_account_id is not None
                else []
            ),
            *(inv.target_account_id for inv in pending_invs),
        },
        key=str,
    )
    locked_accounts: dict[UUID, Account] = {}
    for acc_id in account_ids_to_lock:
        acc = session.scalar(
            select(Account)
            .where(Account.id == acc_id, Account.tenant_id == context.tenant_id)
            .with_for_update()
        )
        if acc is not None:
            locked_accounts[acc_id] = acc

    # 3. Lock issuer AccountRole
    grant = merchant_authority(session, context, business.building_id, lock=True)

    # 4. Lock active AccountInvitations and revoke them
    for p_inv in pending_invs:
        locked_inv = session.scalar(
            select(AccountInvitation)
            .where(AccountInvitation.id == p_inv.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if locked_inv and locked_inv.status in ("PENDING", "SENT"):
            locked_inv.status = "REVOKED"
            locked_inv.token_hash = None
            locked_inv.version += 1

    # Deactivate old representative's merchant account immediately
    old_owner_id = business.owner_account_id
    if old_owner_id is not None and old_owner_id in locked_accounts:
        old_acc = locked_accounts[old_owner_id]
        old_acc.is_active = False
        old_acc.session_version = (old_acc.session_version or 0) + 1

    # Reset owner_account_id until the new representative accepts the counter invitation
    business.owner_account_id = None
    business.representative_name = body.new_representative_name.strip()
    business.representative_phone_masked = mask_phone(body.new_representative_phone)
    business.representative_email = body.new_representative_email
    business.identity_type = body.identity_type
    business.identity_hash = hash_identity(body.identity_type, body.identity_reference)
    business.version += 1

    new_target = Account(
        tenant_id=context.tenant_id,
        username=body.new_username.strip(),
        full_name=body.new_representative_name.strip(),
        person_id=None,
        is_active=False,
        must_change_password=False,
        hashed_password=hash_password(secrets.token_urlsafe(48)),
    )
    session.add(new_target)
    session.flush()
    session.add(
        AccountRole(
            account_id=new_target.id,
            role="merchant",
            site_id=business.site_id,
            building_id=business.building_id,
            can_provision_staff=False,
        )
    )

    raw_token = secrets.token_urlsafe(32)
    new_inv = AccountInvitation(
        **scope_values(context, building_id=business.building_id),
        business_id=business.id,
        invitation_kind="MERCHANT",
        target_account_id=new_target.id,
        email=body.new_representative_email or f"{body.new_username.strip()}@counter.local",
        verification_reference=body.verification_reference.strip(),
        token_hash=hashlib.sha256(("account-invitation:" + raw_token).encode()).hexdigest(),
        expires_at=utc_now() + timedelta(hours=72),
        status="SENT",
        delivery_status="SENT",
        delivery_channel="COUNTER",
        issuer_role_id=grant.id,
    )
    session.add(new_inv)
    session.flush()
    log_commercial_event(
        session,
        context,
        building_id=business.building_id,
        entity_type="CommercialBusiness",
        entity_id=business.id,
        business_id=business.id,
        action="CHANGE_REPRESENTATIVE",
        reason=body.reason,
        snapshot={
            "previous_owner_account_id": str(old_owner_id) if old_owner_id else None,
            "new_username": new_target.username,
            "invitation_id": str(new_inv.id),
        },
    )
    return business, new_inv, raw_token


def transition_business(session, context: UserContext, request, business_id: UUID, body) -> CommercialBusiness:
    staff_roles = (*COMMERCIAL_ADMIN_ROLES, "technical_lead")
    row = load_business_for_actor(session, context, business_id, staff_roles=staff_roles, lock=True)
    require_version(row.version, body.expected_version)
    act = body.action
    today = business_date()

    if act == "SUBMIT":
        if not context.is_merchant():
            context.assert_building_role(row.building_id, *COMMERCIAL_ADMIN_ROLES)
        if row.status not in {"DRAFT", "WAITING_INFO"}:
            raise AppError("ERR-STATE-TRANSITION", "Chỉ nộp thẩm định từ trạng thái Nháp hoặc Yêu cầu bổ sung.", 409)
        pol = active_policy_at(
            session,
            tenant_id=row.tenant_id,
            site_id=row.site_id,
            building_id=row.building_id,
            category=row.category,
            on_date=today,
        )
        if pol is not None and not pol.allowed:
            raise AppError("ERR-CATEGORY-PROHIBITED", "Nhóm ngành nghề đang tạm dừng cấp mới theo chính sách hiện hành.", 409)
        req_permits, tech_req = resolve_required_permits(row.category, row.operation_profile, pol)
        row.submitted_policy_id = pol.id if pol else None
        row.required_permits_snapshot = req_permits
        row.technical_review_required = tech_req
        if tech_req and row.technical_review_status == "NOT_REQUIRED":
            row.technical_review_status = "PENDING"
        row.status = "SUBMITTED"
        row.submitted_by_id = context.account_id
        row.status_reason = body.reason

    elif act == "REQUEST_INFO":
        context.assert_building_role(row.building_id, *COMMERCIAL_ADMIN_ROLES, "technical_lead")
        if row.status not in {"SUBMITTED", "UNDER_REVIEW", "TECH_APPROVED"}:
            raise AppError("ERR-STATE-TRANSITION", "Hồ sơ không ở bước thẩm định để yêu cầu bổ sung.", 409)
        row.status = "WAITING_INFO"
        row.status_reason = body.reason
        if row.owner_account_id:
            enqueue_notification(
                session,
                context,
                request,
                event_type="CommercialDossierWaitingInfo",
                resource_type="CommercialBusiness",
                resource_id=row.id,
                recipient_account_id=row.owner_account_id,
                template_code="PORTAL_UPDATE",
                template_snapshot={"title": f"Yêu cầu bổ sung hồ sơ {row.code}", "body": body.reason},
            )

    elif act == "REBASE_POLICY":
        context.assert_building_role(row.building_id, *COMMERCIAL_ADMIN_ROLES)
        pol = active_policy_at(
            session,
            tenant_id=row.tenant_id,
            site_id=row.site_id,
            building_id=row.building_id,
            category=row.category,
            on_date=today,
        )
        req_permits, tech_req = resolve_required_permits(row.category, row.operation_profile, pol)
        row.submitted_policy_id = pol.id if pol else None
        row.required_permits_snapshot = req_permits
        row.technical_review_required = tech_req
        if tech_req and row.technical_review_status == "NOT_REQUIRED":
            row.technical_review_status = "PENDING"
        row.status = "WAITING_INFO"
        row.status_reason = body.reason

    elif act == "COMMERCIAL_REVIEW":
        context.assert_building_role(row.building_id, *COMMERCIAL_ADMIN_ROLES)
        if row.status not in {"SUBMITTED", "WAITING_INFO", "UNDER_REVIEW"}:
            raise AppError("ERR-STATE-TRANSITION", "Trạng thái hồ sơ không hợp lệ để xác nhận thẩm định thương mại.", 409)
        comp = business_compliance_breakdown(session, row, today=today)
        if not comp["is_compliant"]:
            raise AppError(
                "ERR-MISSING-VERIFIED-PERMITS",
                f"Chưa xác minh đủ giấy phép bắt buộc còn hiệu lực: {', '.join(comp['missing_or_invalid_permits'])}.",
                409,
            )
        row.commercial_reviewed_by_id = context.account_id
        row.status = "UNDER_REVIEW" if row.technical_review_required and row.technical_review_status != "APPROVED" else (
            "TECH_APPROVED" if row.technical_review_required else "UNDER_REVIEW"
        )
        row.status_reason = body.reason

    elif act in {"TECH_APPROVE", "TECH_REJECT"}:
        context.assert_building_role(row.building_id, *COMMERCIAL_TECH_ROLES)
        if row.status not in {"SUBMITTED", "UNDER_REVIEW", "TECH_APPROVED"}:
            raise AppError("ERR-STATE-TRANSITION", "Trạng thái hồ sơ không hợp lệ để thẩm định kỹ thuật.", 409)
        row.technical_reviewed_by_id = context.account_id
        row.technical_review_notes = body.reason
        if act == "TECH_APPROVE":
            row.technical_review_status = "APPROVED"
            if row.commercial_reviewed_by_id is not None:
                row.status = "TECH_APPROVED"
        else:
            row.technical_review_status = "REJECTED"
            row.status = "WAITING_INFO"
            row.status_reason = body.reason

    elif act == "APPROVE":
        context.assert_building_role(row.building_id, *COMMERCIAL_DIRECTOR_ROLES)
        if row.status not in {"UNDER_REVIEW", "TECH_APPROVED"}:
            raise AppError("ERR-STATE-TRANSITION", "Hồ sơ phải qua thẩm định thương mại trước khi phê duyệt vận hành.", 409)
        if row.commercial_reviewed_by_id is None:
            raise AppError("ERR-COMMERCIAL-REVIEW-REQUIRED", "Cần thẩm định thương mại trước khi Giám đốc phê duyệt.", 409)
        if context.account_id in {
            row.account_id,
            row.submitted_by_id,
            row.commercial_reviewed_by_id,
            row.technical_reviewed_by_id,
        }:
            raise AppError(
                "ERR-INDEPENDENT-CHECKER",
                "Người tạo, người nộp, người thẩm định thương mại hoặc người thẩm định kỹ thuật không được tự phê duyệt vận hành.",
                403,
            )

        # Policy cutoff check at T_approve
        live_pol = active_policy_at(
            session,
            tenant_id=row.tenant_id,
            site_id=row.site_id,
            building_id=row.building_id,
            category=row.category,
            on_date=today,
        )
        if live_pol is not None and not live_pol.allowed:
            raise AppError("ERR-CATEGORY-PROHIBITED", "Chính sách hiện hành không cho phép nhóm ngành nghề này.", 409)
        live_permits, live_tech = resolve_required_permits(row.category, row.operation_profile, live_pol)
        if (live_pol is not None and live_pol.id != row.submitted_policy_id) or set(live_permits) != set(
            row.required_permits_snapshot or []
        ):
            row.submitted_policy_id = live_pol.id if live_pol else None
            row.required_permits_snapshot = live_permits
            row.technical_review_required = live_tech
            if live_tech and row.technical_review_status == "NOT_REQUIRED":
                row.technical_review_status = "PENDING"
            row.status = "WAITING_INFO"
            row.status_reason = (
                f"Chính sách ngành {row.category} đã cập nhật sang phiên bản v{live_pol.policy_version if live_pol else 1}; "
                "vui lòng bổ sung giấy tờ chênh lệch (các giấy tờ đã VERIFIED được giữ nguyên)."
            )
            row.version += 1
            log_commercial_event(
                session,
                context,
                building_id=row.building_id,
                entity_type="CommercialBusiness",
                entity_id=row.id,
                business_id=row.id,
                action="POLICY_VERSION_REBASED",
                reason=row.status_reason,
                snapshot={"new_policy_id": str(live_pol.id) if live_pol else None, "required_permits": live_permits},
            )
            raise PolicyRebasedConflict(row.status_reason)

        if row.technical_review_required and row.technical_review_status != "APPROVED":
            raise AppError("ERR-TECH-REVIEW-REQUIRED", "Hồ sơ bắt buộc có chấp thuận kỹ thuật MEP/PCCC trước khi duyệt.", 409)

        comp = business_compliance_breakdown(session, row, today=today)
        if not comp["is_compliant"]:
            raise AppError(
                "ERR-MISSING-VERIFIED-PERMITS",
                f"Thiếu giấy phép bắt buộc còn hiệu lực tại ngày duyệt: {', '.join(comp['missing_or_invalid_permits'])}.",
                409,
            )

        _assert_category_capacity(session, row=row, live_pol=live_pol)

        row.applied_policy_id = live_pol.id if live_pol else row.submitted_policy_id
        row.status = "ACTIVE"
        row.compliance_status = "COMPLIANT"
        row.approved_by_id = context.account_id
        row.approved_at = utc_now()
        row.status_reason = body.reason

    elif act == "REJECT":
        context.assert_building_role(row.building_id, *COMMERCIAL_DIRECTOR_ROLES)
        if row.status in {"ACTIVE", "CLOSED", "REJECTED"}:
            raise AppError("ERR-STATE-TRANSITION", "Không thể từ chối hồ sơ ở trạng thái hiện tại.", 409)
        row.status = "REJECTED"
        row.status_reason = body.reason

    elif act == "SUSPEND":
        context.assert_building_role(row.building_id, *COMMERCIAL_DIRECTOR_ROLES)
        if row.status != "ACTIVE":
            raise AppError("ERR-STATE-TRANSITION", "Chỉ tạm đình chỉ cơ sở đang ở trạng thái ACTIVE.", 409)
        reason_code = body.reason_code or ("EXPIRED_PERMIT" if body.compliance_task_id else "POLICY_VIOLATION")
        comp = business_compliance_breakdown(session, row, today=today)
        if reason_code in {"EXPIRED_PERMIT", "QUARANTINED_PERMIT"} and comp["is_compliant"]:
            resolved = auto_resolve_compliance_tasks_if_renewed(session, context, row, today=today)
            if resolved:
                log_commercial_event(
                    session,
                    context,
                    building_id=row.building_id,
                    entity_type="CommercialBusiness",
                    entity_id=row.id,
                    business_id=row.id,
                    action="AUTO_RESOLVE_RENEWED",
                    reason="Tự động đóng việc tuân thủ vì giấy phép gia hạn đã bắt đầu có hiệu lực.",
                    snapshot={"resolved_task_ids": [str(t.id) for t in resolved]},
                )
            raise PermitAlreadyRenewedConflict(
                "Cơ sở đã được xác minh đầy đủ giấy phép gia hạn hợp lệ; không thực hiện đình chỉ do hết hạn."
            )
        row.status = "SUSPENDED"
        row.compliance_status = "SUSPENDED"
        row.status_reason = body.reason
        # Resolve open compliance tasks as RESOLVED_SUSPENDED
        open_tasks = session.scalars(
            select(CommercialComplianceTask)
            .where(
                CommercialComplianceTask.business_id == row.id,
                CommercialComplianceTask.status == "OPEN",
            )
            .with_for_update()
        ).all()
        now_ts = utc_now()
        for t in open_tasks:
            t.status = "RESOLVED_SUSPENDED"
            t.resolved_by_id = context.account_id
            t.resolved_at = now_ts
            t.resolution_note = body.reason
            t.version += 1

    elif act == "RESUME":
        context.assert_building_role(row.building_id, *COMMERCIAL_DIRECTOR_ROLES)
        if row.status != "SUSPENDED":
            raise AppError("ERR-STATE-TRANSITION", "Chỉ khôi phục cơ sở đang ở trạng thái SUSPENDED.", 409)
        comp = business_compliance_breakdown(session, row, today=today)
        if not comp["is_compliant"]:
            raise AppError(
                "ERR-MISSING-VERIFIED-PERMITS",
                f"Chưa đủ giấy phép hợp lệ để khôi phục hoạt động: {', '.join(comp['missing_or_invalid_permits'])}.",
                409,
            )
        live_pol = active_policy_at(
            session,
            tenant_id=row.tenant_id,
            site_id=row.site_id,
            building_id=row.building_id,
            category=row.category,
            on_date=today,
        )
        _assert_category_capacity(session, row=row, live_pol=live_pol)
        row.status = "ACTIVE"
        row.compliance_status = "COMPLIANT"
        row.status_reason = body.reason
        auto_resolve_compliance_tasks_if_renewed(session, context, row, today=today)

    elif act == "CLOSE":
        context.assert_building_role(row.building_id, *COMMERCIAL_DIRECTOR_ROLES)
        if row.status == "CLOSED":
            raise AppError("ERR-STATE-TRANSITION", "Hồ sơ cơ sở đã đóng.", 409)
        row.status = "CLOSED"
        row.directory_visible = False
        row.status_reason = body.reason
        # Revoke active staff cards on closure
        now_ts = utc_now()
        for card in session.scalars(
            select(CommercialStaffCard)
            .where(
                CommercialStaffCard.business_id == row.id,
                CommercialStaffCard.status.in_(("PENDING", "ACTIVE", "SUSPENDED")),
            )
            .with_for_update()
        ):
            card.status = "REVOKED"
            card.revoked_by_id = context.account_id
            card.revoked_at = now_ts
            card.revoked_reason = "Thu hồi tự động khi đóng cơ sở kinh doanh."
            card.version += 1
        # Cancel any open compliance tasks on closure so stale tasks cannot resurrect a CLOSED business
        open_tasks = session.scalars(
            select(CommercialComplianceTask)
            .where(
                CommercialComplianceTask.business_id == row.id,
                CommercialComplianceTask.status == "OPEN",
            )
            .with_for_update()
        ).all()
        for task in open_tasks:
            task.status = "CANCELLED"
            task.resolved_by_id = context.account_id
            task.resolved_at = now_ts
            task.resolution_note = "Tự động đóng việc tuân thủ khi cơ sở kinh doanh thanh lý/đóng cửa."
            task.version += 1
        # Deactivate merchant account if bound and owns no other open businesses
        if row.owner_account_id is not None:
            other_open = session.scalar(
                select(CommercialBusiness.id)
                .where(
                    CommercialBusiness.owner_account_id == row.owner_account_id,
                    CommercialBusiness.id != row.id,
                    CommercialBusiness.status != "CLOSED",
                )
                .limit(1)
            )
            if not other_open:
                acc = session.scalar(
                    select(Account).where(Account.id == row.owner_account_id).with_for_update()
                )
                if acc is not None:
                    acc.is_active = False
                    acc.session_version = (acc.session_version or 0) + 1

    row.version += 1
    log_commercial_event(
        session,
        context,
        building_id=row.building_id,
        entity_type="CommercialBusiness",
        entity_id=row.id,
        business_id=row.id,
        action=act,
        reason=body.reason,
        snapshot={"status": row.status, "compliance_status": row.compliance_status},
    )
    return row


def create_license(session, context: UserContext, business_id: UUID, body) -> CommercialBusinessLicense:
    biz = load_business_for_actor(session, context, business_id, staff_roles=COMMERCIAL_ADMIN_ROLES, lock=True)
    if biz.status in {"REJECTED", "CLOSED"}:
        raise AppError("ERR-STATE-TRANSITION", "Hồ sơ cơ sở đã đóng, không thể nộp thêm giấy phép.", 409)

    if (context.is_merchant() or body.replaces_license_id is not None) and body.commercial_document_id is None:
        raise AppError(
            "ERR-DOCUMENT-EVIDENCE",
            "Hồ sơ giấy phép do hộ kinh doanh nộp hoặc hồ sơ gia hạn bắt buộc phải đính kèm chứng từ minh chứng hợp lệ.",
            409,
        )

    if body.commercial_document_id is not None:
        doc = session.scalar(
            select(CommercialDocument).where(
                CommercialDocument.id == body.commercial_document_id,
                CommercialDocument.business_id == biz.id,
                *context.scope_conditions(CommercialDocument),
            )
        )
        if doc is None or doc.quarantined or doc.revoked_at is not None:
            raise AppError("ERR-DOCUMENT-EVIDENCE", "Chứng từ đính kèm không thuộc cơ sở này hoặc đang bị cách ly/thu hồi.", 409)

    if body.replaces_license_id is not None:
        prev = session.scalar(
            select(CommercialBusinessLicense).where(
                CommercialBusinessLicense.id == body.replaces_license_id,
                CommercialBusinessLicense.business_id == biz.id,
            )
        )
        if prev is None or prev.license_type != body.license_type:
            raise AppError("ERR-LICENSE-LINEAGE", "Giấy phép gia hạn phải kế thừa đúng giấy phép cùng loại của cơ sở.", 409)

    lic = CommercialBusinessLicense(
        **scope_values(context, building_id=biz.building_id),
        business_id=biz.id,
        authority_kind=body.authority_kind,
        license_type=body.license_type,
        license_number=body.license_number.strip(),
        issuing_authority=body.issuing_authority.strip(),
        issued_on=body.issued_on,
        effective_from=body.effective_from,
        expires_on=body.expires_on,
        commercial_document_id=body.commercial_document_id,
        replaces_license_id=body.replaces_license_id,
        verification_status="PENDING",
    )
    session.add(lic)
    session.flush()
    log_commercial_event(
        session,
        context,
        building_id=biz.building_id,
        entity_type="CommercialBusinessLicense",
        entity_id=lic.id,
        business_id=biz.id,
        action="SUBMIT_LICENSE",
        reason=f"Nộp giấy phép {lic.license_type} ({lic.license_number})",
        snapshot={"replaces_license_id": str(lic.replaces_license_id) if lic.replaces_license_id else None},
    )
    return lic


def transition_license(session, context: UserContext, license_id: UUID, body) -> CommercialBusinessLicense:
    # Canonical lock order: CommercialBusiness FIRST, then CommercialBusinessLicense (prevents AB-BA deadlocks).
    business_id = session.scalar(
        select(CommercialBusinessLicense.business_id).where(
            CommercialBusinessLicense.id == license_id,
            *context.scope_conditions(CommercialBusinessLicense),
        )
    )
    if business_id is None:
        raise scope_not_found()
    biz = load_business_for_actor(session, context, business_id, staff_roles=COMMERCIAL_ADMIN_ROLES, lock=True)
    context.assert_building_role(biz.building_id, *COMMERCIAL_ADMIN_ROLES)
    lic = session.scalar(
        select(CommercialBusinessLicense)
        .where(
            CommercialBusinessLicense.id == license_id,
            CommercialBusinessLicense.business_id == biz.id,
            *context.scope_conditions(CommercialBusinessLicense),
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if lic is None:
        raise scope_not_found()
    require_version(lic.version, body.expected_version)

    today = business_date()
    act = body.action
    if act == "VERIFY":
        if lic.verification_status not in {"PENDING", "REJECTED"}:
            raise AppError("ERR-STATE-TRANSITION", "Chỉ xác minh giấy phép đang chờ duyệt.", 409)
        if lic.account_id == context.account_id:
            raise AppError("ERR-INDEPENDENT-CHECKER", "Người nộp không được tự xác minh giấy phép.", 403)
        if lic.commercial_document_id is None:
            raise AppError(
                "ERR-DOCUMENT-EVIDENCE",
                "Phải đính kèm chứng từ minh chứng hợp lệ trước khi xác minh giấy phép.",
                409,
            )
        doc = session.scalar(
            select(CommercialDocument)
            .where(
                CommercialDocument.id == lic.commercial_document_id,
                CommercialDocument.business_id == biz.id,
                *context.scope_conditions(CommercialDocument),
            )
            .with_for_update()
        )
        if doc is None:
            raise AppError(
                "ERR-DOCUMENT-EVIDENCE",
                "Chứng từ đính kèm không tồn tại hoặc không thuộc cơ sở kinh doanh này.",
                409,
            )
        if doc.quarantined or doc.revoked_at is not None:
            raise AppError("ERR-FILE-QUARANTINED", "Tệp chứng từ đính kèm đang bị cách ly hoặc đã thu hồi.", 409)
        if body.effective_from is not None:
            lic.effective_from = body.effective_from
        if body.expires_on is not None:
            lic.expires_on = body.expires_on
        if lic.expires_on is not None and lic.expires_on < lic.effective_from:
            raise AppError("ERR-DOCUMENT-DATE", "Ngày hết hạn không được trước ngày bắt đầu hiệu lực.", 422)
        if lic.expires_on is not None and lic.expires_on < today:
            raise AppError("ERR-LICENSE-EXPIRED", "Không thể xác minh giấy phép đã quá hạn hiệu lực.", 409)

        lic.verification_status = "VERIFIED"
        lic.verified_by_id = context.account_id
        lic.verified_at = utc_now()
        lic.rejection_reason = None

        # Only mark predecessor SUPERSEDED if the new renewal has ALREADY started taking effect today!
        if lic.replaces_license_id is not None and lic.effective_from <= today:
            prev = session.scalar(
                select(CommercialBusinessLicense)
                .where(CommercialBusinessLicense.id == lic.replaces_license_id)
                .with_for_update()
            )
            if prev is not None and prev.verification_status in {"VERIFIED", "EXPIRED"}:
                prev.verification_status = "SUPERSEDED"
                prev.version += 1

        auto_resolve_compliance_tasks_if_renewed(session, context, biz, today=today)

    elif act == "REJECT":
        if lic.verification_status != "PENDING":
            raise AppError("ERR-STATE-TRANSITION", "Chỉ từ chối giấy phép đang ở trạng thái PENDING.", 409)
        lic.verification_status = "REJECTED"
        lic.rejection_reason = body.reason

    elif act == "REVOKE_LICENSE":
        context.assert_building_role(biz.building_id, *COMMERCIAL_DIRECTOR_ROLES, "commercial_manager")
        if lic.revoked_at is not None:
            raise AppError("ERR-STATE-TRANSITION", "Giấy phép đã bị thu hồi trước đó.", 409)
        lic.verification_status = "REVOKED"
        lic.revoked_at = utc_now()
        lic.revoked_by_id = context.account_id
        lic.revoked_reason = body.reason
        if biz.status == "ACTIVE" and not business_currently_compliant(session, biz, today=today):
            biz.compliance_status = "EXPIRED_PERMIT_PENDING_SUSPENSION"
            biz.version += 1
            ensure_open_compliance_task(
                session,
                business=biz,
                kind="SUSPEND_EXPIRED_PERMIT",
                trigger_date=today,
                trigger_license_ids=[str(lic.id)],
            )

    lic.version += 1
    log_commercial_event(
        session,
        context,
        building_id=biz.building_id,
        entity_type="CommercialBusinessLicense",
        entity_id=lic.id,
        business_id=biz.id,
        action=act,
        reason=body.reason,
        snapshot={"license_type": lic.license_type, "verification_status": lic.verification_status},
    )
    return lic


def transition_document(session, context: UserContext, document_id: UUID, body) -> CommercialDocument:
    # Canonical lock order: CommercialBusiness FIRST, then CommercialDocument.
    business_id = session.scalar(
        select(CommercialDocument.business_id).where(
            CommercialDocument.id == document_id,
            *context.scope_conditions(CommercialDocument),
        )
    )
    if business_id is None:
        raise scope_not_found()
    biz = load_business_for_actor(session, context, business_id, staff_roles=COMMERCIAL_ADMIN_ROLES, lock=True)
    context.assert_building_role(biz.building_id, *COMMERCIAL_ADMIN_ROLES)
    doc = session.scalar(
        select(CommercialDocument)
        .where(
            CommercialDocument.id == document_id,
            CommercialDocument.business_id == biz.id,
            *context.scope_conditions(CommercialDocument),
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if doc is None:
        raise scope_not_found()
    require_version(doc.version, body.expected_version)

    today = business_date()
    if body.action == "QUARANTINE":
        doc.quarantined = True
    elif body.action == "UNQUARANTINE":
        context.assert_building_role(biz.building_id, *COMMERCIAL_DIRECTOR_ROLES)
        doc.quarantined = False
    elif body.action == "REVOKE":
        doc.revoked_at = utc_now()
        doc.revoked_by_id = context.account_id
        doc.revoked_reason = body.reason

    doc.version += 1
    if biz.status == "ACTIVE":
        if not business_currently_compliant(session, biz, today=today):
            biz.compliance_status = "QUARANTINED_PERMIT_PENDING_SUSPENSION"
            biz.version += 1
            linked_lics = session.scalars(
                select(CommercialBusinessLicense.id).where(
                    CommercialBusinessLicense.commercial_document_id == doc.id
                )
            ).all()
            ensure_open_compliance_task(
                session,
                business=biz,
                kind="REVIEW_QUARANTINED_PERMIT",
                trigger_date=today,
                trigger_license_ids=[str(lid) for lid in linked_lics],
            )
        else:
            auto_resolve_compliance_tasks_if_renewed(session, context, biz, today=today)

    log_commercial_event(
        session,
        context,
        building_id=biz.building_id,
        entity_type="CommercialDocument",
        entity_id=doc.id,
        business_id=biz.id,
        action=body.action,
        reason=body.reason,
        snapshot={"quarantined": doc.quarantined, "revoked": doc.revoked_at is not None},
    )
    return doc


def transition_compliance_task(session, context: UserContext, request, task_id: UUID, body) -> CommercialComplianceTask:
    # Canonical lock order: CommercialBusiness FIRST, then CommercialComplianceTask.
    business_id = session.scalar(
        select(CommercialComplianceTask.business_id).where(
            CommercialComplianceTask.id == task_id,
            *context.scope_conditions(CommercialComplianceTask),
        )
    )
    if business_id is None:
        raise scope_not_found()
    biz = load_business_for_actor(session, context, business_id, staff_roles=COMMERCIAL_DIRECTOR_ROLES, lock=True)
    context.assert_building_role(biz.building_id, *COMMERCIAL_DIRECTOR_ROLES)
    task = session.scalar(
        select(CommercialComplianceTask)
        .where(
            CommercialComplianceTask.id == task_id,
            CommercialComplianceTask.business_id == biz.id,
            *context.scope_conditions(CommercialComplianceTask),
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if task is None:
        raise scope_not_found()
    require_version(task.version, body.expected_version)
    if body.expected_business_version is not None:
        require_version(biz.version, body.expected_business_version)
    if task.status != "OPEN":
        raise AppError("ERR-STATE-TRANSITION", "Việc xử lý tuân thủ này đã được giải quyết trước đó.", 409)

    today = business_date()
    comp = business_compliance_breakdown(session, biz, today=today)

    if body.action == "SUSPEND_BUSINESS":
        if biz.status != "ACTIVE":
            raise AppError(
                "ERR-STATE-TRANSITION",
                "Chỉ đình chỉ cơ sở đang ở trạng thái ACTIVE; không thể thay đổi cơ sở đã đóng, bị từ chối hoặc đang tạm dừng.",
                409,
            )
        if comp["is_compliant"]:
            resolved = auto_resolve_compliance_tasks_if_renewed(session, context, biz, today=today)
            if resolved:
                log_commercial_event(
                    session,
                    context,
                    building_id=biz.building_id,
                    entity_type="CommercialComplianceTask",
                    entity_id=task.id,
                    business_id=biz.id,
                    action="AUTO_RESOLVE_RENEWED",
                    reason="Tự động đóng việc tuân thủ vì giấy phép gia hạn đã có hiệu lực tại thời điểm duyệt.",
                    snapshot={"resolved_task_ids": [str(t.id) for t in resolved]},
                )
            raise PermitAlreadyRenewedConflict(
                "Hồ sơ gia hạn hợp lệ đã được xác minh trước thời điểm duyệt; hủy thao tác đình chỉ."
            )
        biz.status = "SUSPENDED"
        biz.compliance_status = "SUSPENDED"
        biz.status_reason = body.reason
        biz.version += 1
        task.status = "RESOLVED_SUSPENDED"
        task.resolved_by_id = context.account_id
        task.resolved_at = utc_now()
        task.resolution_note = body.reason
        task.version += 1
        if biz.owner_account_id:
            enqueue_notification(
                session,
                context,
                request,
                event_type="CommercialBusinessSuspended",
                resource_type="CommercialBusiness",
                resource_id=biz.id,
                recipient_account_id=biz.owner_account_id,
                template_code="PORTAL_UPDATE",
                template_snapshot={"title": f"Tạm đình chỉ vận hành {biz.code}", "body": body.reason},
            )
    elif body.action == "RESOLVE_RENEWED":
        if biz.status in {"CLOSED", "REJECTED"}:
            raise AppError(
                "ERR-STATE-TRANSITION",
                "Cơ sở đã đóng hoặc bị từ chối; vui lòng dùng hành động CANCEL để đóng việc tuân thủ tồn đọng.",
                409,
            )
        if not comp["is_compliant"]:
            raise AppError("ERR-MISSING-VERIFIED-PERMITS", "Cơ sở vẫn chưa đủ giấy phép hợp lệ để đóng việc tuân thủ.", 409)
        task.status = "RESOLVED_RENEWED"
        task.resolved_by_id = context.account_id
        task.resolved_at = utc_now()
        task.resolution_note = body.reason
        task.version += 1
        biz.compliance_status = "COMPLIANT"
        biz.version += 1
    elif body.action == "CANCEL":
        task.status = "CANCELLED"
        task.resolved_by_id = context.account_id
        task.resolved_at = utc_now()
        task.resolution_note = body.reason
        task.version += 1

    log_commercial_event(
        session,
        context,
        building_id=biz.building_id,
        entity_type="CommercialComplianceTask",
        entity_id=task.id,
        business_id=biz.id,
        action=body.action,
        reason=body.reason,
        snapshot={"task_status": task.status, "business_status": biz.status},
    )
    return task


def get_business_lease_and_ledger(session, context: UserContext, business_id: UUID) -> dict[str, Any]:
    staff_roles = (*COMMERCIAL_ADMIN_ROLES, "accountant")
    biz = load_business_for_actor(session, context, business_id, staff_roles=staff_roles, lock=False)
    if biz.commercial_lease_id is None:
        return {"business_id": str(biz.id), "lease": None, "ledger_items": [], "totals": {"amount_vnd": 0, "received_vnd": 0, "outstanding_vnd": 0}}

    lease = session.scalar(
        select(OperationsRecord).where(
            OperationsRecord.id == biz.commercial_lease_id,
            OperationsRecord.tenant_id == biz.tenant_id,
            OperationsRecord.site_id == biz.site_id,
            OperationsRecord.kind == "COMMERCIAL_LEASE",
        )
    )
    if lease is None:
        return {"business_id": str(biz.id), "lease": None, "ledger_items": [], "totals": {"amount_vnd": 0, "received_vnd": 0, "outstanding_vnd": 0}}

    # Strict lease-party match re-check so historical leases of another entity can NEVER leak
    agreement = (lease.data or {}).get("agreement") or {}
    if norm_legal_ref(str(agreement.get("legal_reference") or "")) != norm_legal_ref(biz.tax_code):
        raise scope_not_found()

    ledgers = session.scalars(
        select(CommercialLedger)
        .where(
            CommercialLedger.tenant_id == biz.tenant_id,
            CommercialLedger.site_id == biz.site_id,
            CommercialLedger.contract_id == lease.id,
        )
        .order_by(CommercialLedger.starts_on.desc(), CommercialLedger.created_at.desc())
    ).all()

    rent_service = [l for l in ledgers if l.kind in ("RENT", "SERVICE")]
    total_amt = sum(int(l.amount_vnd) for l in rent_service)
    total_rec = sum(int(l.received_vnd) for l in rent_service)
    return {
        "business_id": str(biz.id),
        "lease": {
            "id": str(lease.id),
            "title": lease.title,
            "status": lease.status,
            "contract_number": (lease.data or {}).get("contract_number"),
            "rent_cycle": (lease.data or {}).get("rent_cycle"),
            "starts_on": agreement.get("starts_on"),
            "ends_on": agreement.get("ends_on"),
            "rent_vnd": agreement.get("rent_vnd"),
            "service_vnd": agreement.get("service_vnd"),
            "deposit_vnd": agreement.get("deposit_vnd"),
            "party_name": agreement.get("party_name"),
        },
        "ledger_items": [view(l) for l in ledgers],
        "totals": {
            "amount_vnd": total_amt,
            "received_vnd": total_rec,
            "outstanding_vnd": max(total_amt - total_rec, 0),
        },
    }


def create_fitout_request(session, context: UserContext, business_id: UUID, body) -> CommercialFitoutRequest:
    biz = load_business_for_actor(session, context, business_id, staff_roles=COMMERCIAL_ADMIN_ROLES, lock=True)
    if biz.status in {"REJECTED", "CLOSED"}:
        raise AppError("ERR-STATE-TRANSITION", "Cơ sở đã đóng, không thể tạo hồ sơ thi công.", 409)
    bldg = session.get(Building, biz.building_id)
    for doc_id in body.document_ids:
        doc = session.scalar(
            select(CommercialDocument).where(
                CommercialDocument.id == doc_id,
                CommercialDocument.business_id == biz.id,
                CommercialDocument.quarantined.is_(False),
                CommercialDocument.revoked_at.is_(None),
            )
        )
        if doc is None:
            raise AppError("ERR-DOCUMENT-EVIDENCE", "Bản vẽ đính kèm không hợp lệ hoặc đang bị chặn.", 409)

    code = next_commercial_code(session, biz.site_id, bldg.code if bldg else "B", "FIT", CommercialFitoutRequest)
    row = CommercialFitoutRequest(
        **scope_values(context, building_id=biz.building_id),
        business_id=biz.id,
        code=code,
        work_type=body.work_type,
        title=body.title.strip(),
        scope_summary=body.scope_summary.strip(),
        contractor_name=body.contractor_name.strip(),
        contractor_contact=body.contractor_contact.strip(),
        starts_on=body.starts_on,
        ends_on=body.ends_on,
        noisy_hours_note=body.noisy_hours_note or "08:30-11:30 & 14:00-17:00 (Thứ 2 - Thứ 7)",
        deposit_required_vnd=body.deposit_required_vnd,
        document_ids=[str(d) for d in body.document_ids],
        status="SUBMITTED" if body.submit_now else "DRAFT",
    )
    session.add(row)
    session.flush()
    log_commercial_event(
        session,
        context,
        building_id=biz.building_id,
        entity_type="CommercialFitoutRequest",
        entity_id=row.id,
        business_id=biz.id,
        action="CREATE_FITOUT",
        reason=row.title,
        snapshot={"code": row.code, "work_type": row.work_type, "status": row.status},
    )
    return row


def transition_fitout_request(session, context: UserContext, fitout_id: UUID, body) -> CommercialFitoutRequest:
    # Canonical lock order: CommercialBusiness FIRST, then CommercialFitoutRequest.
    business_id = session.scalar(
        select(CommercialFitoutRequest.business_id).where(
            CommercialFitoutRequest.id == fitout_id,
            *context.scope_conditions(CommercialFitoutRequest),
        )
    )
    if business_id is None:
        raise scope_not_found()
    biz = load_business_for_actor(
        session,
        context,
        business_id,
        staff_roles=(*COMMERCIAL_ADMIN_ROLES, "technical_lead", "accountant", "security"),
        lock=True,
    )
    row = session.scalar(
        select(CommercialFitoutRequest)
        .where(
            CommercialFitoutRequest.id == fitout_id,
            CommercialFitoutRequest.business_id == biz.id,
            *context.scope_conditions(CommercialFitoutRequest),
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if row is None:
        raise scope_not_found()
    require_version(row.version, body.expected_version)
    act = body.action

    if act == "SUBMIT":
        if not context.is_merchant():
            context.assert_building_role(biz.building_id, *COMMERCIAL_ADMIN_ROLES)
        if row.status != "DRAFT":
            raise AppError("ERR-STATE-TRANSITION", "Chỉ nộp hồ sơ thi công từ trạng thái DRAFT.", 409)
        row.status = "SUBMITTED"
    elif act == "CANCEL":
        if not context.is_merchant():
            context.assert_building_role(biz.building_id, *COMMERCIAL_ADMIN_ROLES)
        if row.status in {"IN_PROGRESS", "COMPLETED", "DEPOSIT_SETTLED", "CANCELLED", "REJECTED"}:
            raise AppError(
                "ERR-STATE-TRANSITION",
                "Không thể hủy hồ sơ thi công đã khởi công, đã nghiệm thu hoặc đã kết thúc.",
                409,
            )
        row.status = "CANCELLED"
    elif act == "COMMERCIAL_REVIEW":
        context.assert_building_role(biz.building_id, *COMMERCIAL_ADMIN_ROLES)
        if row.status != "SUBMITTED":
            raise AppError("ERR-STATE-TRANSITION", "Hồ sơ thi công phải ở trạng thái SUBMITTED.", 409)
        if body.deposit_required_vnd is not None:
            if row.deposit_paid_vnd > 0 and body.deposit_required_vnd < row.deposit_paid_vnd:
                raise AppError("ERR-FITOUT-DEPOSIT", "Mức cọc yêu cầu không hợp lệ so với số tiền đã nộp.", 409)
            row.deposit_required_vnd = body.deposit_required_vnd
        row.commercial_reviewed_by_id = context.account_id
        row.status = "COMMERCIAL_REVIEWED"
    elif act == "TECH_APPROVE":
        context.assert_building_role(biz.building_id, *COMMERCIAL_TECH_ROLES)
        if row.status not in {"SUBMITTED", "COMMERCIAL_REVIEWED"}:
            raise AppError("ERR-STATE-TRANSITION", "Trạng thái hồ sơ không hợp lệ để duyệt kỹ thuật.", 409)
        row.technical_approved_by_id = context.account_id
        if row.commercial_reviewed_by_id is not None:
            row.status = "TECH_APPROVED"
    elif act == "CONFIRM_DEPOSIT":
        context.assert_building_role(biz.building_id, *COMMERCIAL_FINANCE_ROLES)
        if row.status not in {"SUBMITTED", "COMMERCIAL_REVIEWED", "TECH_APPROVED"}:
            raise AppError("ERR-STATE-TRANSITION", "Trạng thái hồ sơ không hợp lệ để xác nhận tiền cọc.", 409)
        if row.deposit_confirmed_by_id is not None:
            raise AppError("ERR-FITOUT-DEPOSIT", "Tiền cọc thi công đã được xác nhận trước đó.", 409)
        paid = body.deposit_paid_vnd if body.deposit_paid_vnd is not None else row.deposit_required_vnd
        if paid < row.deposit_required_vnd:
            raise AppError("ERR-FITOUT-DEPOSIT", "Số tiền cọc thực thu chưa đủ mức cọc thi công yêu cầu.", 409)
        clean_confirm_ref = (body.deposit_reference or "").strip()
        if paid > 0 and len(clean_confirm_ref) < 3:
            raise AppError(
                "ERR-FITOUT-DEPOSIT",
                "Phải nhập mã chứng từ / ủy nhiệm chi thu tiền cọc thực tế (tối thiểu 3 ký tự).",
                422,
            )
        row.deposit_paid_vnd = paid
        row.deposit_reference = clean_confirm_ref or row.deposit_reference
        row.deposit_confirmed_by_id = context.account_id
    elif act == "APPROVE":
        context.assert_building_role(biz.building_id, *COMMERCIAL_DIRECTOR_ROLES)
        if row.status in {"APPROVED", "IN_PROGRESS", "COMPLETED", "DEPOSIT_SETTLED", "CANCELLED", "REJECTED"}:
            raise AppError("ERR-STATE-TRANSITION", "Trạng thái hồ sơ thi công không hợp lệ để phê duyệt khởi công.", 409)
        if row.commercial_reviewed_by_id is None or row.technical_approved_by_id is None:
            raise AppError(
                "ERR-FITOUT-PREREQUISITES",
                "Phải có đủ thẩm định thương mại và thẩm định kỹ thuật MEP/PCCC trước khi Giám đốc phê duyệt thi công.",
                409,
            )
        if row.deposit_required_vnd > 0 and (
            row.deposit_confirmed_by_id is None or row.deposit_paid_vnd < row.deposit_required_vnd
        ):
            raise AppError(
                "ERR-FITOUT-DEPOSIT-REQUIRED",
                "Kế toán phải xác nhận đã thu đủ tiền cọc thi công trước khi Giám đốc phê duyệt khởi công.",
                409,
            )
        if context.account_id in {
            row.account_id,
            row.commercial_reviewed_by_id,
            row.technical_approved_by_id,
            row.deposit_confirmed_by_id,
        }:
            raise AppError(
                "ERR-INDEPENDENT-CHECKER",
                "Người tạo hoặc người đã thẩm định thương mại, kỹ thuật, xác nhận cọc không được tự phê duyệt thi công.",
                403,
            )
        row.approved_by_id = context.account_id
        row.status = "APPROVED"
    elif act == "REJECT":
        context.assert_building_role(biz.building_id, *COMMERCIAL_DIRECTOR_ROLES, "commercial_manager", "technical_lead")
        if row.status in {"IN_PROGRESS", "COMPLETED", "DEPOSIT_SETTLED", "CANCELLED", "REJECTED"}:
            raise AppError("ERR-STATE-TRANSITION", "Không thể từ chối hồ sơ thi công đã khởi công hoặc đã đóng.", 409)
        row.status = "REJECTED"
    elif act == "START":
        context.assert_building_role(biz.building_id, *COMMERCIAL_ADMIN_ROLES, "technical_lead", "security")
        if row.status != "APPROVED":
            raise AppError("ERR-STATE-TRANSITION", "Chỉ khởi công khi hồ sơ đã được Giám đốc phê duyệt (APPROVED).", 409)
        row.status = "IN_PROGRESS"
    elif act == "COMPLETE":
        context.assert_building_role(biz.building_id, *COMMERCIAL_TECH_ROLES)
        if row.status not in {"APPROVED", "IN_PROGRESS"}:
            raise AppError("ERR-STATE-TRANSITION", "Chỉ nghiệm thu hồ sơ thi công đang triển khai.", 409)
        row.completed_by_id = context.account_id
        row.status = "COMPLETED"
    elif act == "SETTLE_DEPOSIT":
        context.assert_building_role(biz.building_id, *COMMERCIAL_FINANCE_ROLES)
        if row.deposit_settled_by_id is not None or row.status == "DEPOSIT_SETTLED":
            raise AppError("ERR-STATE-TRANSITION", "Tiền cọc thi công đã được quyết toán trước đó.", 409)
        if row.status == "COMPLETED":
            pass
        elif row.status in {"CANCELLED", "REJECTED"}:
            if row.deposit_paid_vnd <= 0:
                raise AppError(
                    "ERR-FITOUT-DEPOSIT",
                    "Hồ sơ hủy hoặc từ chối không có khoản tiền cọc đã thu cần quyết toán hoàn trả.",
                    409,
                )
        else:
            raise AppError(
                "ERR-STATE-TRANSITION",
                "Chỉ quyết toán tiền cọc khi đã nghiệm thu kỹ thuật (COMPLETED) hoặc hồ sơ có cọc bị hủy/từ chối.",
                409,
            )
        deducted = body.deposit_deducted_vnd if body.deposit_deducted_vnd is not None else 0
        refunded = (
            body.deposit_refunded_vnd
            if body.deposit_refunded_vnd is not None
            else max(row.deposit_paid_vnd - deducted, 0)
        )
        if refunded < 0 or deducted < 0 or refunded + deducted != row.deposit_paid_vnd:
            raise AppError("ERR-FITOUT-DEPOSIT", "Tổng tiền hoàn trả và khấu trừ phải bằng đúng tiền cọc đã thu.", 409)
        clean_settle_ref = (body.deposit_reference or "").strip()
        if row.deposit_paid_vnd > 0 and len(clean_settle_ref) < 3:
            raise AppError(
                "ERR-FITOUT-DEPOSIT",
                "Phải nhập mã phiếu chi / chứng từ quyết toán tiền cọc thực tế (tối thiểu 3 ký tự).",
                422,
            )
        row.deposit_refunded_vnd = refunded
        row.deposit_deducted_vnd = deducted
        if clean_settle_ref:
            row.deposit_reference = clean_settle_ref
        row.deposit_settled_by_id = context.account_id
        row.status = "DEPOSIT_SETTLED"

    row.version += 1
    log_commercial_event(
        session,
        context,
        building_id=biz.building_id,
        entity_type="CommercialFitoutRequest",
        entity_id=row.id,
        business_id=biz.id,
        action=act,
        reason=body.reason,
        snapshot={"status": row.status, "deposit_paid_vnd": row.deposit_paid_vnd},
    )
    return row


def create_staff_card(session, context: UserContext, business_id: UUID, body) -> CommercialStaffCard:
    biz = load_business_for_actor(session, context, business_id, staff_roles=COMMERCIAL_ADMIN_ROLES, lock=True)
    if biz.status in {"REJECTED", "CLOSED"}:
        raise AppError("ERR-STATE-TRANSITION", "Cơ sở đã đóng, không thể đăng ký thẻ nhân sự.", 409)
    bldg = session.get(Building, biz.building_id)
    code = next_commercial_code(session, biz.site_id, bldg.code if bldg else "B", "MSC", CommercialStaffCard)
    card = CommercialStaffCard(
        **scope_values(context, building_id=biz.building_id),
        business_id=biz.id,
        card_code=code,
        staff_full_name=body.staff_full_name.strip(),
        staff_role_title=body.staff_role_title.strip(),
        phone_masked=mask_phone(body.phone),
        identity_hash=hash_identity("STAFF_ID", body.identity_reference),
        access_areas=[a.strip() for a in body.access_areas if a.strip()],
        valid_from=body.valid_from,
        valid_to=body.valid_to,
        status="PENDING",
    )
    session.add(card)
    session.flush()
    log_commercial_event(
        session,
        context,
        building_id=biz.building_id,
        entity_type="CommercialStaffCard",
        entity_id=card.id,
        business_id=biz.id,
        action="REQUEST_STAFF_CARD",
        reason=card.staff_full_name,
        snapshot={"card_code": card.card_code},
    )
    return card


def transition_staff_card(session, context: UserContext, card_id: UUID, body) -> CommercialStaffCard:
    # Lock CommercialBusiness FIRST (canonical lock order) to serialize max_staff_cards quota checks!
    initial = session.scalar(
        select(CommercialStaffCard).where(
            CommercialStaffCard.id == card_id,
            *context.scope_conditions(CommercialStaffCard),
        )
    )
    if initial is None:
        raise scope_not_found()

    biz = load_business_for_actor(
        session,
        context,
        initial.business_id,
        staff_roles=COMMERCIAL_SECURITY_ROLES,
        lock=True,
    )
    card = session.scalar(
        select(CommercialStaffCard)
        .where(
            CommercialStaffCard.id == card_id,
            CommercialStaffCard.business_id == biz.id,
            *context.scope_conditions(CommercialStaffCard),
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if card is None:
        raise scope_not_found()
    require_version(card.version, body.expected_version)
    act = body.action

    if act in {"APPROVE", "OVERRIDE_QUOTA_APPROVE", "RESUME"}:
        if context.is_merchant():
            raise AppError("ERR-FORBIDDEN", "Đơn vị kinh doanh không có quyền tự kích hoạt thẻ nhân sự.", 403)
        if act == "OVERRIDE_QUOTA_APPROVE":
            context.assert_building_role(biz.building_id, *COMMERCIAL_DIRECTOR_ROLES)
        else:
            context.assert_building_role(biz.building_id, *COMMERCIAL_ADMIN_ROLES)

        if act == "RESUME" and card.status != "SUSPENDED":
            raise AppError("ERR-STATE-TRANSITION", "Chỉ mở khóa thẻ đang ở trạng thái SUSPENDED.", 409)
        if act in {"APPROVE", "OVERRIDE_QUOTA_APPROVE"} and card.status != "PENDING":
            raise AppError("ERR-STATE-TRANSITION", "Chỉ phê duyệt thẻ đang ở trạng thái PENDING.", 409)
        if card.valid_to < business_date():
            raise AppError("ERR-CARD-EXPIRED", "Thời hạn thẻ đề nghị đã qua ngày hiện tại.", 409)

        live_count = int(
            session.scalar(
                select(func.count())
                .select_from(CommercialStaffCard)
                .where(
                    CommercialStaffCard.business_id == biz.id,
                    CommercialStaffCard.status.in_(("ACTIVE", "SUSPENDED")),
                    CommercialStaffCard.id != card.id,
                )
            )
            or 0
        )
        if live_count >= biz.max_staff_cards and act != "OVERRIDE_QUOTA_APPROVE":
            raise AppError(
                "ERR-STAFF-CARD-QUOTA",
                f"Cơ sở đã đạt hạn mức tối đa {biz.max_staff_cards} thẻ nhân sự. Cần Giám đốc phê duyệt ngoại lệ.",
                409,
            )
        card.status = "ACTIVE"
        card.approved_by_id = context.account_id
        card.approved_at = utc_now()

    elif act == "SUSPEND":
        if not context.is_merchant():
            context.assert_building_role(biz.building_id, *COMMERCIAL_SECURITY_ROLES)
        if card.status != "ACTIVE":
            raise AppError("ERR-STATE-TRANSITION", "Chỉ tạm khóa thẻ đang ACTIVE.", 409)
        card.status = "SUSPENDED"

    elif act == "REVOKE":
        if not context.is_merchant():
            context.assert_building_role(biz.building_id, *COMMERCIAL_SECURITY_ROLES)
        if card.status == "REVOKED":
            raise AppError("ERR-STATE-TRANSITION", "Thẻ nhân sự đã thu hồi.", 409)
        card.status = "REVOKED"
        card.revoked_by_id = context.account_id
        card.revoked_at = utc_now()
        card.revoked_reason = body.reason

    card.version += 1
    log_commercial_event(
        session,
        context,
        building_id=biz.building_id,
        entity_type="CommercialStaffCard",
        entity_id=card.id,
        business_id=biz.id,
        action=act,
        reason=body.reason,
        snapshot={"card_code": card.card_code, "status": card.status},
    )
    return card


def assert_resident_amenity_unit(
    session,
    context: UserContext,
    unit_id: UUID,
    *,
    target_building_id: UUID | None = None,
) -> Unit:
    if not resident(context):
        raise AppError("ERR-FORBIDDEN", "Chức năng đề xuất và bình chọn tiện ích chỉ dành cho tài khoản Cư dân.", 403)
    allowed_units = context.resident_units_for("amenity_proposal")
    if unit_id not in allowed_units:
        raise AppError(
            "ERR-AMENITY-VOTE-PERMISSION",
            "Tài khoản không có quyền đại diện căn hộ này để đề xuất hoặc bình chọn tiện ích.",
            403,
        )
    unit = session.scalar(
        select(Unit)
        .join(Building, Building.id == Unit.building_id)
        .where(
            Unit.id == unit_id,
            Building.site_id == context.assert_active_site(),
        )
    )
    if unit is None:
        raise scope_not_found()
    if target_building_id is not None and unit.building_id != target_building_id:
        raise AppError(
            "ERR-AMENITY-BUILDING-MISMATCH",
            "Căn hộ đã chọn không thuộc tòa nhà mục tiêu của đề xuất tiện ích này.",
            403,
        )
    return unit


def create_amenity_proposal(session, context: UserContext, body) -> CommercialAmenityProposal:
    unit = assert_resident_amenity_unit(
        session,
        context,
        body.unit_id,
        target_building_id=body.target_building_id,
    )
    bldg = session.get(Building, unit.building_id)
    if body.target_building_id is not None:
        tb = session.scalar(
            select(Building).where(
                Building.id == body.target_building_id,
                Building.site_id == context.assert_active_site(),
            )
        )
        if tb is None:
            raise scope_not_found()

    pol = active_policy_at(
        session,
        tenant_id=context.tenant_id,
        site_id=context.assert_active_site(),
        building_id=body.target_building_id or unit.building_id,
        category=body.category,
        on_date=business_date(),
    )
    threshold = pol.survey_vote_threshold if pol else 20
    code = next_commercial_code(
        session,
        context.assert_active_site(),
        bldg.code if bldg else "S",
        "PROP",
        CommercialAmenityProposal,
    )
    # Atomic insertion of proposal AND initial household vote in the same transaction
    proposal = CommercialAmenityProposal(
        tenant_id=context.tenant_id,
        site_id=context.assert_active_site(),
        building_id=unit.building_id,
        unit_id=unit.id,
        account_id=context.account_id,
        target_building_id=body.target_building_id,
        proposed_by_id=context.account_id,
        code=code,
        category=body.category,
        title=body.title.strip(),
        description=body.description.strip(),
        preferred_hours_note=body.preferred_hours_note,
        survey_threshold_units=threshold,
        status="OPEN",
    )
    session.add(proposal)
    session.flush()

    first_vote = CommercialAmenityVote(
        tenant_id=context.tenant_id,
        site_id=context.assert_active_site(),
        building_id=unit.building_id,
        unit_id=unit.id,
        account_id=context.account_id,
        proposal_id=proposal.id,
        voted_by_id=context.account_id,
    )
    session.add(first_vote)
    session.flush()
    return proposal


def cast_amenity_vote(session, context: UserContext, proposal_id: UUID, unit_id: UUID) -> CommercialAmenityProposal:
    proposal = session.scalar(
        select(CommercialAmenityProposal)
        .where(
            CommercialAmenityProposal.id == proposal_id,
            *context.scope_conditions(CommercialAmenityProposal),
        )
        .with_for_update()
    )
    if proposal is None:
        raise scope_not_found()
    if proposal.status != "OPEN":
        raise AppError("ERR-PROPOSAL-CLOSED", "Đề xuất này không còn ở giai đoạn mở nhận phiếu ủng hộ.", 409)

    unit = assert_resident_amenity_unit(
        session,
        context,
        unit_id,
        target_building_id=proposal.target_building_id,
    )
    existing = session.scalar(
        select(CommercialAmenityVote).where(
            CommercialAmenityVote.proposal_id == proposal.id,
            CommercialAmenityVote.unit_id == unit.id,
        )
    )
    if existing is not None:
        raise AppError(
            "ERR-UNIT-ALREADY-VOTED",
            "Căn hộ này đã có thành viên bỏ phiếu ủng hộ đề xuất này (nguyên tắc 1 căn hộ = 1 phiếu).",
            409,
        )
    try:
        with session.begin_nested():
            session.add(
                CommercialAmenityVote(
                    tenant_id=context.tenant_id,
                    site_id=context.assert_active_site(),
                    building_id=unit.building_id,
                    unit_id=unit.id,
                    account_id=context.account_id,
                    proposal_id=proposal.id,
                    voted_by_id=context.account_id,
                )
            )
            session.flush()
    except IntegrityError:
        raise AppError(
            "ERR-UNIT-ALREADY-VOTED",
            "Căn hộ này đã có thành viên bỏ phiếu ủng hộ đề xuất này (nguyên tắc 1 căn hộ = 1 phiếu).",
            409,
        ) from None
    return proposal


def _is_active_unit_owner(session, context: UserContext, unit_id: UUID, today: date) -> bool:
    if context.resident_person_id is None:
        return False
    from app.services.property import person_family

    person_ids = person_family(session, context.tenant_id, context.resident_person_id)
    return (
        session.scalar(
            select(UnitPersonRelationship.id)
            .where(
                UnitPersonRelationship.tenant_id == context.tenant_id,
                UnitPersonRelationship.unit_id == unit_id,
                UnitPersonRelationship.person_id.in_(person_ids),
                UnitPersonRelationship.relationship_type == "owner",
                UnitPersonRelationship.valid_from <= today,
                or_(
                    UnitPersonRelationship.valid_to.is_(None),
                    UnitPersonRelationship.valid_to > today,
                ),
            )
            .limit(1)
        )
        is not None
    )


def withdraw_amenity_vote(session, context: UserContext, proposal_id: UUID, unit_id: UUID) -> CommercialAmenityProposal:
    proposal = session.scalar(
        select(CommercialAmenityProposal)
        .where(
            CommercialAmenityProposal.id == proposal_id,
            *context.scope_conditions(CommercialAmenityProposal),
        )
        .with_for_update()
    )
    if proposal is None:
        raise scope_not_found()
    if proposal.status != "OPEN":
        raise AppError("ERR-PROPOSAL-CLOSED", "Không thể rút phiếu khi đề xuất đã chuyển sang giai đoạn khảo sát/triển khai.", 409)
    unit = assert_resident_amenity_unit(
        session,
        context,
        unit_id,
        target_building_id=proposal.target_building_id,
    )
    vote = session.scalar(
        select(CommercialAmenityVote)
        .where(
            CommercialAmenityVote.proposal_id == proposal.id,
            CommercialAmenityVote.unit_id == unit.id,
        )
        .with_for_update()
    )
    if vote is None:
        raise AppError("ERR-VOTE-NOT-FOUND", "Căn hộ này chưa có phiếu ủng hộ trên đề xuất này.", 404)
    if vote.voted_by_id != context.account_id and not _is_active_unit_owner(session, context, unit.id, business_date()):
        raise AppError(
            "ERR-VOTE-WITHDRAW-FORBIDDEN",
            "Chỉ người đã bỏ phiếu hoặc chủ sở hữu căn hộ mới có quyền rút phiếu ủng hộ này.",
            403,
        )
    session.delete(vote)
    session.flush()
    return proposal


def serialize_amenity_proposals(
    session,
    proposals: list[CommercialAmenityProposal],
    *,
    viewer_unit_id: UUID | None = None,
) -> list[dict[str, Any]]:
    if not proposals:
        return []
    pids = [p.id for p in proposals]
    counts = dict(
        session.execute(
            select(CommercialAmenityVote.proposal_id, func.count(CommercialAmenityVote.id))
            .where(CommercialAmenityVote.proposal_id.in_(pids))
            .group_by(CommercialAmenityVote.proposal_id)
        ).all()
    )
    voted_pids: set[UUID] = set()
    if viewer_unit_id is not None:
        voted_pids = set(
            session.scalars(
                select(CommercialAmenityVote.proposal_id).where(
                    CommercialAmenityVote.proposal_id.in_(pids),
                    CommercialAmenityVote.unit_id == viewer_unit_id,
                )
            ).all()
        )
    bldg_ids = {p.target_building_id for p in proposals if p.target_building_id} | {p.building_id for p in proposals if p.building_id}
    bldgs = (
        {b.id: b for b in session.scalars(select(Building).where(Building.id.in_(bldg_ids))).all()}
        if bldg_ids
        else {}
    )
    biz_ids = {p.fulfilled_business_id for p in proposals if p.fulfilled_business_id}
    bizzes = (
        {b.id: b for b in session.scalars(select(CommercialBusiness).where(CommercialBusiness.id.in_(biz_ids))).all()}
        if biz_ids
        else {}
    )

    out: list[dict[str, Any]] = []
    for p in proposals:
        cnt = int(counts.get(p.id, 0))
        thresh = int(p.survey_threshold_units)
        tb = bldgs.get(p.target_building_id) if p.target_building_id else None
        fb = bizzes.get(p.fulfilled_business_id) if p.fulfilled_business_id else None
        out.append(
            {
                "id": str(p.id),
                "version": p.version,
                "code": p.code,
                "category": p.category,
                "title": p.title,
                "description": p.description,
                "preferred_hours_note": p.preferred_hours_note,
                "target_building_id": str(p.target_building_id) if p.target_building_id else None,
                "target_building_code": tb.code if tb else None,
                "target_building_name": tb.name if tb else "Toàn khu đô thị",
                "supported_units_count": cnt,
                "survey_threshold_units": thresh,
                "reached_survey_threshold": cnt >= thresh,
                "progress_label": f"{cnt} căn hộ ủng hộ, mốc khảo sát {thresh} căn hộ",
                "viewer_unit_supported": p.id in voted_pids,
                "status": p.status,
                "staff_response_note": p.staff_response_note,
                "fulfilled_business_id": str(p.fulfilled_business_id) if p.fulfilled_business_id else None,
                "fulfilled_business_brand": fb.brand_name if fb else None,
                "created_at": p.created_at.isoformat() if p.created_at else None,
            }
        )
    return out
