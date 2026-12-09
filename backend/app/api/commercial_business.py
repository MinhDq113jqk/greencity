"""API endpoints for Commercial Business Management, Merchant Portal, and Resident Commercial Directory & Voting."""

from __future__ import annotations

import hashlib
from pathlib import Path
from urllib.parse import unquote
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import and_, false, func, or_, select

from app.api.portal_documents import validate_portal_file
from app.core.exceptions import AppError
from app.core.policy import UserContext, get_current_user_context, scope_not_found
from app.core.security import create_token, decode_token
from app.models.building import Building
from app.models.operational_control import OperationsRecord
from app.models.property import PropertyNode
from app.models.commercial_business import (
    COMMERCIAL_DOC_CATEGORIES,
    CommercialAmenityProposal,
    CommercialBusiness,
    CommercialBusinessEvent,
    CommercialBusinessLicense,
    CommercialCategoryPolicy,
    CommercialComplianceTask,
    CommercialDocument,
    CommercialFitoutRequest,
    CommercialStaffCard,
)
from app.schemas.commercial_business import (
    AmenityProposalCreate,
    AmenityProposalStaffAction,
    AmenitySimilarCheckInput,
    AmenityVoteInput,
    CategoryPolicyAction,
    CategoryPolicyInput,
    CommercialBusinessAction,
    CommercialBusinessCreate,
    CommercialBusinessUpdate,
    CommercialDocumentAction,
    CommercialFitoutAction,
    CommercialFitoutCreate,
    CommercialLicenseAction,
    CommercialLicenseCreate,
    CommercialStaffCardAction,
    CommercialStaffCardCreate,
    ComplianceTaskAction,
    MerchantCounterInviteInput,
    MerchantInvitationAction,
    RepresentativeChangeInput,
)
from app.services.commercial_business import (
    COMMERCIAL_ADMIN_ROLES,
    COMMERCIAL_DIRECTOR_ROLES,
    COMMERCIAL_FINANCE_ROLES,
    COMMERCIAL_SECURITY_ROLES,
    COMMERCIAL_STAFF_READ_ROLES,
    COMMERCIAL_TECH_ROLES,
    PermitAlreadyRenewedConflict,
    PolicyRebasedConflict,
    business_currently_compliant,
    business_date,
    cast_amenity_vote,
    change_representative,
    compliant_directory_businesses,
    compliant_directory_businesses_with_context,
    create_amenity_proposal,
    create_commercial_business,
    create_fitout_request,
    create_license,
    create_staff_card,
    get_business_lease_and_ledger,
    issue_counter_invitation,
    load_business_for_actor,
    log_commercial_event,
    preload_businesses_serialization_context,
    reissue_or_revoke_counter_invitation,
    serialize_amenity_proposals,
    serialize_business_for_resident,
    serialize_business_for_staff_or_merchant,
    transition_business,
    transition_compliance_task,
    transition_document,
    transition_fitout_request,
    transition_license,
    transition_staff_card,
    update_commercial_business,
    withdraw_amenity_vote,
)
from app.services.private_storage import verified_private_path, write_private_bytes
from app.services.r2 import (
    MAX_EVIDENCE_BYTES,
    idempotency_replay,
    lock_idempotency_key,
    remember_idempotency,
    require_version,
    utc_now,
)
from app.services.resident_portal import resident, scope_values, staff_conditions, view

router = APIRouter(tags=["Commercial Businesses & Resident Amenities"])


def _run_idempotent(
    session,
    context: UserContext,
    *,
    operation: str,
    key: str | None,
    payload: object,
    status_code: int,
    execute,
    authorize_replay=None,
    redact_stored_body=None,
):
    """Execute a mutating handler with advisory-locked PostgreSQL idempotency when Idempotency-Key is supplied."""
    safe_key: str | None = None
    if key is not None:
        safe_key = lock_idempotency_key(session, context, operation=operation, key=key)
        replay = idempotency_replay(session, context, operation=operation, key=safe_key, payload=payload)
        if replay is not None:
            if authorize_replay is not None:
                authorize_replay(session, replay)
            return JSONResponse(status_code=replay.response_status, content=replay.response_body or {})
    resource_type, resource_id, response_payload = execute(session)
    encoded = jsonable_encoder(response_payload)
    if safe_key is not None:
        stored = jsonable_encoder(redact_stored_body(encoded)) if redact_stored_body is not None else encoded
        remember_idempotency(
            session,
            context,
            operation=operation,
            key=safe_key,
            payload=payload,
            resource_type=resource_type,
            resource_id=resource_id,
            response_status=status_code,
            response_body=stored,
        )
    session.commit()
    return encoded


def _redact_activation_token(body: dict) -> dict:
    return {**body, "activation_token": None}


@router.get("/commercial/options")
def get_commercial_options(
    request: Request,
    context: UserContext = Depends(get_current_user_context),
):
    context.assert_role(*COMMERCIAL_STAFF_READ_ROLES)
    site_id = context.assert_active_site()
    with request.app.state.database.get_session() as session:
        bldg_stmt = select(Building).where(Building.site_id == site_id)
        allowed_bldg_ids = context.building_ids_for(*COMMERCIAL_STAFF_READ_ROLES)
        if allowed_bldg_ids is not None:
            if not allowed_bldg_ids:
                return {"buildings": [], "commercial_spaces": [], "commercial_leases": []}
            bldg_stmt = bldg_stmt.where(Building.id.in_(allowed_bldg_ids))
        buildings = session.scalars(bldg_stmt.order_by(Building.code.asc())).all()
        bldg_map = {b.id: b for b in buildings}

        spaces = session.scalars(
            select(PropertyNode)
            .where(
                *context.scope_conditions(PropertyNode),
                *staff_conditions(context, PropertyNode, COMMERCIAL_STAFF_READ_ROLES),
                PropertyNode.kind == "COMMERCIAL_SPACE",
            )
            .order_by(PropertyNode.code.asc())
        ).all()

        leases = session.scalars(
            select(OperationsRecord)
            .where(
                *context.scope_conditions(OperationsRecord),
                *staff_conditions(context, OperationsRecord, COMMERCIAL_STAFF_READ_ROLES),
                OperationsRecord.kind == "COMMERCIAL_LEASE",
            )
            .order_by(OperationsRecord.created_at.desc())
        ).all()

        return {
            "buildings": [{"id": str(b.id), "code": b.code, "name": b.name} for b in buildings],
            "commercial_spaces": [
                {
                    "id": str(sp.id),
                    "building_id": str(sp.building_id) if sp.building_id else None,
                    "building_code": bldg_map[sp.building_id].code if sp.building_id in bldg_map else None,
                    "code": sp.code,
                    "name": sp.name,
                    "floor_label": (sp.data or {}).get("floor_label"),
                    "area_m2": (sp.data or {}).get("area_m2"),
                }
                for sp in spaces
            ],
            "commercial_leases": [
                {
                    "id": str(ls.id),
                    "building_id": str(ls.building_id) if ls.building_id else None,
                    "title": ls.title,
                    "status": ls.status,
                    "contract_number": (ls.data or {}).get("contract_number"),
                    "property_node_id": (ls.data or {}).get("property_node_id"),
                    "party_name": ((ls.data or {}).get("agreement") or {}).get("party_name"),
                    "legal_reference": ((ls.data or {}).get("agreement") or {}).get("legal_reference"),
                }
                for ls in leases
            ],
        }


# ---------------------------------------------------------------------------
# 1. Versioned Category Policies
# ---------------------------------------------------------------------------
def _assert_policy_scope(context: UserContext, building_id: UUID | None, roles: tuple[str, ...] | frozenset[str]) -> None:
    if building_id is not None:
        context.assert_building_role(building_id, *roles)
    else:
        context.assert_site_wide_role(*roles)


@router.get("/commercial/policies")
def list_category_policies(
    request: Request,
    category: str | None = None,
    building_id: UUID | None = None,
    context: UserContext = Depends(get_current_user_context),
):
    if not context.is_merchant():
        context.assert_role(*COMMERCIAL_STAFF_READ_ROLES)
    with request.app.state.database.get_session() as session:
        stmt = select(CommercialCategoryPolicy).where(
            *context.scope_conditions(CommercialCategoryPolicy),
        )
        if context.is_merchant():
            merchant_bldg_ids = tuple(
                dict.fromkeys(
                    session.scalars(
                        select(CommercialBusiness.building_id).where(
                            *context.scope_conditions(CommercialBusiness),
                            CommercialBusiness.owner_account_id == context.account_id,
                        )
                    ).all()
                )
            )
            if building_id is not None and building_id not in merchant_bldg_ids:
                raise scope_not_found()
            stmt = stmt.where(
                CommercialCategoryPolicy.status == "APPROVED",
                or_(
                    CommercialCategoryPolicy.building_id.is_(None),
                    CommercialCategoryPolicy.building_id.in_(merchant_bldg_ids) if merchant_bldg_ids else false(),
                ),
            )
        else:
            allowed_bldg_ids = context.building_ids_for(*COMMERCIAL_STAFF_READ_ROLES)
            if allowed_bldg_ids is not None:
                if building_id is not None and building_id not in allowed_bldg_ids:
                    raise scope_not_found()
                stmt = stmt.where(
                    or_(
                        CommercialCategoryPolicy.building_id.is_(None),
                        CommercialCategoryPolicy.building_id.in_(allowed_bldg_ids) if allowed_bldg_ids else false(),
                    )
                )
        if category:
            stmt = stmt.where(CommercialCategoryPolicy.category == category)
        if building_id:
            stmt = stmt.where(
                or_(
                    CommercialCategoryPolicy.building_id == building_id,
                    CommercialCategoryPolicy.building_id.is_(None),
                )
            )
        rows = session.scalars(
            stmt.order_by(CommercialCategoryPolicy.category.asc(), CommercialCategoryPolicy.policy_version.desc())
        ).all()
        return {"items": [view(r) for r in rows]}


@router.post("/commercial/policies", status_code=201)
def create_category_policy(
    body: CategoryPolicyInput,
    request: Request,
    context: UserContext = Depends(get_current_user_context),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    _assert_policy_scope(context, body.building_id, COMMERCIAL_ADMIN_ROLES)
    with request.app.state.database.get_session() as session:
        def _execute(s):
            if body.building_id is not None:
                bldg = s.scalar(
                    select(Building).where(
                        Building.id == body.building_id,
                        Building.site_id == context.assert_active_site(),
                    )
                )
                if bldg is None:
                    raise scope_not_found()
            row = CommercialCategoryPolicy(
                **scope_values(context, building_id=body.building_id),
                category=body.category,
                policy_version=body.policy_version,
                effective_from=body.effective_from,
                effective_to=body.effective_to,
                legal_basis=body.legal_basis.strip(),
                allowed=body.allowed,
                max_active_count=body.max_active_count,
                default_max_staff_cards=body.default_max_staff_cards,
                survey_vote_threshold=body.survey_vote_threshold,
                activity_permit_rules=dict(body.activity_permit_rules or {}),
                quiet_hours_rule=body.quiet_hours_rule,
                notes=body.notes,
                status="DRAFT",
            )
            s.add(row)
            s.flush()
            log_commercial_event(
                s,
                context,
                building_id=row.building_id,
                entity_type="CommercialCategoryPolicy",
                entity_id=row.id,
                business_id=None,
                action="CREATE_POLICY",
                reason=f"Tạo chính sách ngành {row.category} v{row.policy_version}",
            )
            return "CommercialCategoryPolicy", row.id, view(row)

        return _run_idempotent(
            session,
            context,
            operation="commercial.policies.create",
            key=idempotency_key,
            payload=body.model_dump(mode="json"),
            status_code=201,
            execute=_execute,
            authorize_replay=lambda _s, _r: _assert_policy_scope(context, body.building_id, COMMERCIAL_ADMIN_ROLES),
        )


@router.post("/commercial/policies/{policy_id}/actions")
def action_category_policy(
    policy_id: UUID,
    body: CategoryPolicyAction,
    request: Request,
    context: UserContext = Depends(get_current_user_context),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    context.assert_role(*COMMERCIAL_DIRECTOR_ROLES)
    with request.app.state.database.get_session() as session:
        def _authorize_policy(s):
            target = s.scalar(
                select(CommercialCategoryPolicy).where(
                    CommercialCategoryPolicy.id == policy_id,
                    *context.scope_conditions(CommercialCategoryPolicy),
                )
            )
            if target is None:
                raise scope_not_found()
            _assert_policy_scope(context, target.building_id, COMMERCIAL_DIRECTOR_ROLES)
            return target

        def _execute(s):
            row = s.scalar(
                select(CommercialCategoryPolicy)
                .where(
                    CommercialCategoryPolicy.id == policy_id,
                    *context.scope_conditions(CommercialCategoryPolicy),
                )
                .with_for_update()
            )
            if row is None:
                raise scope_not_found()
            _assert_policy_scope(context, row.building_id, COMMERCIAL_DIRECTOR_ROLES)
            require_version(row.version, body.expected_version)

            if body.action == "APPROVE":
                if row.status != "DRAFT":
                    raise AppError("ERR-STATE-TRANSITION", "Chỉ phê duyệt chính sách đang ở trạng thái DRAFT.", 409)
                if row.account_id == context.account_id:
                    raise AppError("ERR-INDEPENDENT-CHECKER", "Người soạn chính sách không được tự phê duyệt.", 403)
                row.status = "APPROVED"
                row.approved_by_id = context.account_id
                row.approved_at = utc_now()
            elif body.action == "RETIRE":
                row.status = "RETIRED"
                if body.effective_to is not None:
                    if body.effective_to <= row.effective_from:
                        raise AppError("ERR-DOCUMENT-DATE", "Ngày kết thúc phải sau ngày bắt đầu hiệu lực.", 422)
                    row.effective_to = body.effective_to

            row.version += 1
            log_commercial_event(
                s,
                context,
                building_id=row.building_id,
                entity_type="CommercialCategoryPolicy",
                entity_id=row.id,
                business_id=None,
                action=body.action,
                reason=body.reason,
            )
            return "CommercialCategoryPolicy", row.id, view(row)

        return _run_idempotent(
            session,
            context,
            operation="commercial.policies.action",
            key=idempotency_key,
            payload={"policy_id": str(policy_id), **body.model_dump(mode="json")},
            status_code=200,
            execute=_execute,
            authorize_replay=lambda s, _r: _authorize_policy(s),
        )


# ---------------------------------------------------------------------------
# 2. Commercial Businesses, Counter Invitations & Representative Change
# ---------------------------------------------------------------------------
@router.get("/commercial/businesses")
def list_commercial_businesses(
    request: Request,
    building_id: UUID | None = None,
    status: str | None = None,
    category: str | None = None,
    context: UserContext = Depends(get_current_user_context),
):
    with request.app.state.database.get_session() as session:
        stmt = select(CommercialBusiness).where(*context.scope_conditions(CommercialBusiness))
        if context.is_merchant():
            stmt = stmt.where(CommercialBusiness.owner_account_id == context.account_id)
        else:
            context.assert_role(*COMMERCIAL_STAFF_READ_ROLES)
            stmt = stmt.where(*staff_conditions(context, CommercialBusiness, COMMERCIAL_STAFF_READ_ROLES))
        if building_id:
            stmt = stmt.where(CommercialBusiness.building_id == building_id)
        if status:
            stmt = stmt.where(CommercialBusiness.status == status)
        if category:
            stmt = stmt.where(CommercialBusiness.category == category)
        rows = session.scalars(stmt.order_by(CommercialBusiness.created_at.desc()).limit(200)).all()
        today = business_date()
        is_mer = context.is_merchant()
        admin_roles = frozenset(COMMERCIAL_ADMIN_ROLES)
        fin_roles = frozenset(COMMERCIAL_FINANCE_ROLES)
        need_any_invitations = not is_mer and any(
            bool(context.matching_grants(admin_roles, r.building_id)) for r in rows
        )
        preloaded = preload_businesses_serialization_context(
            session,
            rows,
            today=today,
            include_invitations=need_any_invitations,
        )
        items = []
        for r in rows:
            is_comm_admin = not is_mer and bool(context.matching_grants(admin_roles, r.building_id))
            is_fin = not is_mer and bool(context.matching_grants(fin_roles, r.building_id))
            items.append(
                serialize_business_for_staff_or_merchant(
                    session,
                    r,
                    today=today,
                    include_sensitive=is_mer or is_comm_admin or is_fin,
                    include_invitation=is_comm_admin,
                    preloaded=preloaded,
                )
            )
        return {"items": items}


@router.post("/commercial/businesses", status_code=201)
def create_business_endpoint(
    body: CommercialBusinessCreate,
    request: Request,
    context: UserContext = Depends(get_current_user_context),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    context.assert_building_role(body.building_id, *COMMERCIAL_ADMIN_ROLES)
    with request.app.state.database.get_session() as session:
        def _execute(s):
            row = create_commercial_business(s, context, body)
            return "CommercialBusiness", row.id, serialize_business_for_staff_or_merchant(s, row)

        return _run_idempotent(
            session,
            context,
            operation="commercial.businesses.create",
            key=idempotency_key,
            payload=body.model_dump(mode="json"),
            status_code=201,
            execute=_execute,
        )


def _redact_fitout_financials(item: dict) -> dict:
    return {
        **item,
        "deposit_required_vnd": None,
        "deposit_paid_vnd": None,
        "deposit_refunded_vnd": None,
        "deposit_deducted_vnd": None,
        "deposit_reference": None,
    }


@router.get("/commercial/businesses/{business_id}")
def get_business_detail(
    business_id: UUID,
    request: Request,
    context: UserContext = Depends(get_current_user_context),
):
    with request.app.state.database.get_session() as session:
        biz = load_business_for_actor(session, context, business_id, staff_roles=COMMERCIAL_STAFF_READ_ROLES)
        is_mer = context.is_merchant()
        is_comm_admin = not is_mer and bool(
            context.matching_grants(frozenset(COMMERCIAL_ADMIN_ROLES), biz.building_id)
        )
        is_tech = not is_mer and bool(context.matching_grants(frozenset(COMMERCIAL_TECH_ROLES), biz.building_id))
        is_fin = not is_mer and bool(context.matching_grants(frozenset(COMMERCIAL_FINANCE_ROLES), biz.building_id))
        is_sec = not is_mer and bool(context.matching_grants(frozenset({"security"}), biz.building_id))

        payload = serialize_business_for_staff_or_merchant(
            session,
            biz,
            include_sensitive=is_mer or is_comm_admin or is_fin,
            include_invitation=is_comm_admin,
        )
        if is_mer or is_comm_admin or is_tech:
            payload["licenses"] = [
                view(l)
                for l in session.scalars(
                    select(CommercialBusinessLicense)
                    .where(CommercialBusinessLicense.business_id == biz.id)
                    .order_by(CommercialBusinessLicense.created_at.desc())
                ).all()
            ]
        else:
            payload["licenses"] = []

        allowed_doc_cats = _allowed_commercial_doc_categories(context, biz.building_id)
        if allowed_doc_cats:
            payload["documents"] = [
                view(d)
                for d in session.scalars(
                    select(CommercialDocument)
                    .where(
                        CommercialDocument.business_id == biz.id,
                        CommercialDocument.doc_category.in_(allowed_doc_cats),
                    )
                    .order_by(CommercialDocument.created_at.desc())
                ).all()
            ]
        else:
            payload["documents"] = []

        if is_mer or is_comm_admin or is_tech or is_fin:
            can_see_fitout_financials = is_mer or is_comm_admin or is_fin
            payload["fitouts"] = [
                view(f) if can_see_fitout_financials else _redact_fitout_financials(view(f))
                for f in session.scalars(
                    select(CommercialFitoutRequest)
                    .where(CommercialFitoutRequest.business_id == biz.id)
                    .order_by(CommercialFitoutRequest.created_at.desc())
                ).all()
            ]
        elif is_sec:
            payload["fitouts"] = [
                _redact_fitout_financials(view(f))
                for f in session.scalars(
                    select(CommercialFitoutRequest)
                    .where(
                        CommercialFitoutRequest.business_id == biz.id,
                        CommercialFitoutRequest.status.in_(("APPROVED", "IN_PROGRESS", "COMPLETED")),
                    )
                    .order_by(CommercialFitoutRequest.created_at.desc())
                ).all()
            ]
        else:
            payload["fitouts"] = []

        if is_mer or is_comm_admin or is_sec:
            payload["staff_cards"] = [
                view(c)
                for c in session.scalars(
                    select(CommercialStaffCard)
                    .where(CommercialStaffCard.business_id == biz.id)
                    .order_by(CommercialStaffCard.created_at.desc())
                ).all()
            ]
        else:
            payload["staff_cards"] = []

        if is_comm_admin:
            payload["compliance_tasks"] = [
                view(t)
                for t in session.scalars(
                    select(CommercialComplianceTask)
                    .where(CommercialComplianceTask.business_id == biz.id)
                    .order_by(CommercialComplianceTask.created_at.desc())
                ).all()
            ]
            payload["events"] = [
                view(e)
                for e in session.scalars(
                    select(CommercialBusinessEvent)
                    .where(CommercialBusinessEvent.business_id == biz.id)
                    .order_by(CommercialBusinessEvent.created_at.desc())
                    .limit(50)
                ).all()
            ]
        else:
            payload["compliance_tasks"] = []
            payload["events"] = []
        return payload


@router.patch("/commercial/businesses/{business_id}")
def patch_business_endpoint(
    business_id: UUID,
    body: CommercialBusinessUpdate,
    request: Request,
    context: UserContext = Depends(get_current_user_context),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    with request.app.state.database.get_session() as session:
        def _execute(s):
            row = update_commercial_business(s, context, business_id, body)
            return "CommercialBusiness", row.id, serialize_business_for_staff_or_merchant(s, row)

        return _run_idempotent(
            session,
            context,
            operation="commercial.businesses.update",
            key=idempotency_key,
            payload={"business_id": str(business_id), **body.model_dump(mode="json")},
            status_code=200,
            execute=_execute,
            authorize_replay=lambda s, _r: load_business_for_actor(s, context, business_id, staff_roles=COMMERCIAL_ADMIN_ROLES),
        )


@router.post("/commercial/businesses/{business_id}/invitations", status_code=201)
def issue_merchant_invitation_endpoint(
    business_id: UUID,
    body: MerchantCounterInviteInput,
    request: Request,
    context: UserContext = Depends(get_current_user_context),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    context.assert_role(*COMMERCIAL_ADMIN_ROLES)
    with request.app.state.database.get_session() as session:
        def _execute(s):
            inv, raw_token = issue_counter_invitation(s, context, business_id, body)
            return (
                "AccountInvitation",
                inv.id,
                {
                    "invitation": view(inv),
                    "activation_token": raw_token,
                    "delivery_channel": "COUNTER",
                },
            )

        return _run_idempotent(
            session,
            context,
            operation="commercial.invitations.issue",
            key=idempotency_key,
            payload={"business_id": str(business_id), **body.model_dump(mode="json")},
            status_code=201,
            execute=_execute,
            authorize_replay=lambda s, _r: load_business_for_actor(s, context, business_id, staff_roles=COMMERCIAL_ADMIN_ROLES),
            redact_stored_body=_redact_activation_token,
        )


@router.post("/commercial/businesses/{business_id}/invitations/{invitation_id}/actions")
def action_merchant_invitation_endpoint(
    business_id: UUID,
    invitation_id: UUID,
    body: MerchantInvitationAction,
    request: Request,
    context: UserContext = Depends(get_current_user_context),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    context.assert_role(*COMMERCIAL_ADMIN_ROLES)
    with request.app.state.database.get_session() as session:
        def _execute(s):
            inv, raw_token = reissue_or_revoke_counter_invitation(s, context, business_id, invitation_id, body)
            return (
                "AccountInvitation",
                inv.id,
                {
                    "invitation": view(inv),
                    "activation_token": raw_token,
                },
            )

        return _run_idempotent(
            session,
            context,
            operation="commercial.invitations.action",
            key=idempotency_key,
            payload={"business_id": str(business_id), "invitation_id": str(invitation_id), **body.model_dump(mode="json")},
            status_code=200,
            execute=_execute,
            authorize_replay=lambda s, _r: load_business_for_actor(s, context, business_id, staff_roles=COMMERCIAL_ADMIN_ROLES),
            redact_stored_body=_redact_activation_token,
        )


@router.post("/commercial/businesses/{business_id}/change-representative")
def change_representative_endpoint(
    business_id: UUID,
    body: RepresentativeChangeInput,
    request: Request,
    context: UserContext = Depends(get_current_user_context),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    context.assert_role(*COMMERCIAL_DIRECTOR_ROLES)
    with request.app.state.database.get_session() as session:
        def _execute(s):
            biz, inv, raw_token = change_representative(s, context, business_id, body)
            return (
                "CommercialBusiness",
                biz.id,
                {
                    "business": serialize_business_for_staff_or_merchant(s, biz),
                    "invitation": view(inv),
                    "activation_token": raw_token,
                },
            )

        return _run_idempotent(
            session,
            context,
            operation="commercial.businesses.change-representative",
            key=idempotency_key,
            payload={"business_id": str(business_id), **body.model_dump(mode="json")},
            status_code=200,
            execute=_execute,
            authorize_replay=lambda s, _r: load_business_for_actor(s, context, business_id, staff_roles=COMMERCIAL_DIRECTOR_ROLES),
            redact_stored_body=_redact_activation_token,
        )


@router.post("/commercial/businesses/{business_id}/actions")
def action_business_endpoint(
    business_id: UUID,
    body: CommercialBusinessAction,
    request: Request,
    context: UserContext = Depends(get_current_user_context),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    with request.app.state.database.get_session() as session:
        try:
            def _execute(s):
                row = transition_business(s, context, request, business_id, body)
                return "CommercialBusiness", row.id, serialize_business_for_staff_or_merchant(s, row)

            return _run_idempotent(
                session,
                context,
                operation="commercial.businesses.action",
                key=idempotency_key,
                payload={"business_id": str(business_id), **body.model_dump(mode="json")},
                status_code=200,
                execute=_execute,
                authorize_replay=lambda s, _r: load_business_for_actor(
                    s, context, business_id, staff_roles=(*COMMERCIAL_ADMIN_ROLES, "technical_lead")
                ),
            )
        except PolicyRebasedConflict as rebase_exc:
            # Persist the WAITING_INFO rebase while preserving all already-VERIFIED permits, then return 409
            session.commit()
            raise AppError("ERR-POLICY-VERSION-CHANGED", rebase_exc.message, 409) from None
        except PermitAlreadyRenewedConflict as renewed_exc:
            # Persist RESOLVED_RENEWED tasks & COMPLIANT status before returning 409
            session.commit()
            raise AppError("ERR-PERMIT-ALREADY-RENEWED", renewed_exc.message, 409) from None


@router.get("/commercial/businesses/{business_id}/lease-ledger")
def get_business_lease_ledger_endpoint(
    business_id: UUID,
    request: Request,
    context: UserContext = Depends(get_current_user_context),
):
    with request.app.state.database.get_session() as session:
        return get_business_lease_and_ledger(session, context, business_id)


@router.post("/commercial/businesses/{business_id}/ai-copilot")
async def business_ai_copilot_endpoint(
    business_id: UUID,
    request: Request,
    context: UserContext = Depends(get_current_user_context),
):
    from app.services.commercial_copilot import evaluate_business_copilot

    context.assert_role(*COMMERCIAL_ADMIN_ROLES, "technical_lead")
    return await evaluate_business_copilot(request, context, business_id)


COMMERCIAL_DOCUMENT_STAFF_ROLES = (*COMMERCIAL_ADMIN_ROLES, "technical_lead", "accountant")


def _allowed_commercial_doc_categories(context: UserContext, building_id: UUID) -> set[str]:
    """Return allowed CommercialDocument categories for this actor on this building."""
    if context.is_merchant():
        return set(COMMERCIAL_DOC_CATEGORIES)
    if context.matching_grants(frozenset(COMMERCIAL_ADMIN_ROLES), building_id):
        return set(COMMERCIAL_DOC_CATEGORIES)
    allowed: set[str] = set()
    if context.matching_grants(frozenset({"technical_lead"}), building_id):
        allowed.update({"FITOUT_DRAWING", "PERMIT"})
    if context.matching_grants(frozenset({"accountant"}), building_id):
        allowed.update({"LEASE_SUPPORT", "FITOUT_DRAWING"})
    return allowed


# ---------------------------------------------------------------------------
# 3. Isolated Commercial Documents (SHA-256 + Signed Short-Lived Links)
# ---------------------------------------------------------------------------
@router.get("/commercial/businesses/{business_id}/documents")
def list_business_documents(
    business_id: UUID,
    request: Request,
    context: UserContext = Depends(get_current_user_context),
):
    with request.app.state.database.get_session() as session:
        biz = load_business_for_actor(session, context, business_id, staff_roles=COMMERCIAL_DOCUMENT_STAFF_ROLES)
        allowed_cats = _allowed_commercial_doc_categories(context, biz.building_id)
        if not allowed_cats:
            raise AppError("ERR-FORBIDDEN", "Vai trò hiện tại không có quyền xem chứng từ hồ sơ thương mại.", 403)
        rows = session.scalars(
            select(CommercialDocument)
            .where(
                CommercialDocument.business_id == biz.id,
                CommercialDocument.revoked_at.is_(None),
                CommercialDocument.doc_category.in_(allowed_cats),
            )
            .order_by(CommercialDocument.created_at.desc())
        ).all()
        return {"items": [view(r) for r in rows]}


@router.post("/commercial/businesses/{business_id}/documents", status_code=201)
async def upload_commercial_document(
    business_id: UUID,
    request: Request,
    title: str = Query(default="Chứng từ cơ sở kinh doanh"),
    doc_category: str = Query(default="PERMIT"),
    replaces_id: UUID | None = Query(default=None),
    context: UserContext = Depends(get_current_user_context),
    filename: str = Header(..., alias="X-File-Name"),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    if doc_category not in COMMERCIAL_DOC_CATEGORIES:
        raise AppError("ERR-VALIDATION", "Phân loại chứng từ thương mại không hợp lệ.", 422)
    content = bytearray()
    async for chunk in request.stream():
        content.extend(chunk)
        if len(content) > MAX_EVIDENCE_BYTES:
            raise AppError("ERR-FILE-SIZE", "Tài liệu vượt giới hạn 10 MB.", 413)
    if not content or not 1 <= len(title.strip()) <= 200:
        raise AppError("ERR-FILE-SIZE", "Tài liệu hoặc tiêu đề không hợp lệ.", 422)
    mime = validate_portal_file(bytes(content), request.headers.get("content-type", "").split(";")[0])
    clean_name = Path(unquote(filename).replace("\\", "/")).name
    if not clean_name or len(clean_name) > 255:
        raise AppError("ERR-FILE-NAME", "Tên tệp không hợp lệ.", 422)
    digest = hashlib.sha256(content).hexdigest()
    idem_payload = {
        "business_id": str(business_id),
        "title": title.strip(),
        "doc_category": doc_category,
        "replaces_id": str(replaces_id) if replaces_id else None,
        "filename": clean_name,
        "mime_type": mime,
        "size_bytes": len(content),
        "sha256": digest,
    }

    identifier = uuid4()
    storage_key = f"commercial/{context.tenant_id}/{context.assert_active_site()}/{identifier.hex}"
    written_path: Path | None = None
    try:
        with request.app.state.database.get_session() as session:
            safe_key: str | None = None
            if idempotency_key is not None:
                safe_key = lock_idempotency_key(
                    session,
                    context,
                    operation="commercial.documents.upload",
                    key=idempotency_key,
                )
                replay = idempotency_replay(
                    session,
                    context,
                    operation="commercial.documents.upload",
                    key=safe_key,
                    payload=idem_payload,
                )
                if replay is not None:
                    load_business_for_actor(session, context, business_id, staff_roles=COMMERCIAL_ADMIN_ROLES)
                    return JSONResponse(status_code=replay.response_status, content=replay.response_body or {})

            biz = load_business_for_actor(session, context, business_id, staff_roles=COMMERCIAL_ADMIN_ROLES, lock=True)
            if biz.status in {"REJECTED", "CLOSED"}:
                raise AppError("ERR-STATE-TRANSITION", "Cơ sở đã đóng, không thể tải thêm chứng từ.", 409)
            ver = 1
            if replaces_id is not None:
                prev = session.scalar(
                    select(CommercialDocument)
                    .where(CommercialDocument.id == replaces_id, CommercialDocument.business_id == biz.id)
                    .with_for_update()
                )
                if prev is None:
                    raise scope_not_found()
                if session.scalar(
                    select(CommercialDocument.id).where(CommercialDocument.replaces_id == prev.id).limit(1)
                ):
                    raise AppError("ERR-CONFLICT", "Chứng từ này đã có phiên bản thay thế.", 409)
                ver = prev.content_version + 1
            written_path = write_private_bytes(
                request.app.state.settings.private_storage_path,
                storage_key,
                bytes(content),
            )
            doc = CommercialDocument(
                id=identifier,
                **scope_values(context, building_id=biz.building_id),
                business_id=biz.id,
                replaces_id=replaces_id,
                doc_category=doc_category,
                title=title.strip(),
                content_version=ver,
                original_name=clean_name,
                storage_key=storage_key,
                mime_type=mime,
                size_bytes=len(content),
                sha256=digest,
            )
            session.add(doc)
            session.flush()
            log_commercial_event(
                session,
                context,
                building_id=biz.building_id,
                entity_type="CommercialDocument",
                entity_id=doc.id,
                business_id=biz.id,
                action="UPLOAD_DOCUMENT",
                reason=doc.title,
                snapshot={"sha256": digest, "mime_type": mime},
            )
            res = jsonable_encoder(view(doc))
            if safe_key is not None:
                remember_idempotency(
                    session,
                    context,
                    operation="commercial.documents.upload",
                    key=safe_key,
                    payload=idem_payload,
                    resource_type="CommercialDocument",
                    resource_id=doc.id,
                    response_status=201,
                    response_body=res,
                )
            session.commit()
            return res
    except Exception:
        if written_path is not None:
            try:
                with request.app.state.database.get_session() as check_s:
                    if check_s.get(CommercialDocument, identifier) is None:
                        written_path.unlink(missing_ok=True)
            except Exception:
                pass
        raise


def _authorized_commercial_doc(session, context: UserContext, document_id: UUID) -> CommercialDocument:
    doc = session.scalar(
        select(CommercialDocument).where(
            CommercialDocument.id == document_id,
            *context.scope_conditions(CommercialDocument),
        )
    )
    if doc is None:
        raise scope_not_found()
    biz = load_business_for_actor(session, context, doc.business_id, staff_roles=COMMERCIAL_DOCUMENT_STAFF_ROLES)
    allowed_cats = _allowed_commercial_doc_categories(context, biz.building_id)
    if doc.doc_category not in allowed_cats:
        raise AppError(
            "ERR-FORBIDDEN",
            "Vai trò hiện tại không có quyền xem hoặc tải loại chứng từ thương mại này.",
            403,
        )
    return doc


@router.get("/commercial/documents/{document_id}/signed-link")
def commercial_document_signed_link(
    document_id: UUID,
    request: Request,
    context: UserContext = Depends(get_current_user_context),
):
    with request.app.state.database.get_session() as session:
        doc = _authorized_commercial_doc(session, context, document_id)
        if doc.quarantined or doc.revoked_at is not None:
            raise AppError("ERR-FILE-QUARANTINED", "Chứng từ đang bị cách ly hoặc đã thu hồi.", 423)
        ttl = request.app.state.settings.attachment_link_ttl_seconds
        token = create_token(
            {
                "purpose": "commercial-document-download",
                "sub": str(context.account_id),
                "tenant_id": str(context.tenant_id),
                "active_site_id": str(context.assert_active_site()),
                "document_id": str(doc.id),
                "business_id": str(doc.business_id),
            },
            request.app.state.settings.auth_secret(),
            expires_in_seconds=ttl,
        )
        return {
            "url": f"/api/v1/commercial/documents/{doc.id}/download",
            "token": token,
            "expires_in_seconds": ttl,
        }


@router.get("/commercial/documents/{document_id}/download")
def download_commercial_document(
    document_id: UUID,
    token: str,
    request: Request,
    context: UserContext = Depends(get_current_user_context),
):
    with request.app.state.database.get_session() as session:
        doc = _authorized_commercial_doc(session, context, document_id)
        claims = decode_token(
            token,
            request.app.state.settings.auth_secret(),
            expired_code="ERR-LINK-EXPIRED",
            expired_message="Liên kết tải chứng từ thương mại đã hết hạn.",
            expired_status=410,
        )
        expected = {
            "purpose": "commercial-document-download",
            "sub": str(context.account_id),
            "tenant_id": str(context.tenant_id),
            "active_site_id": str(context.assert_active_site()),
            "document_id": str(doc.id),
            "business_id": str(doc.business_id),
        }
        if doc.quarantined or doc.revoked_at is not None or any(claims.get(k) != v for k, v in expected.items()):
            raise scope_not_found()
        path = verified_private_path(
            request.app.state.settings.private_storage_path,
            doc.storage_key,
            doc.sha256,
            doc.size_bytes,
        )
        if path is None:
            raise AppError("ERR-FILE-INTEGRITY", "Tệp chứng từ không còn khả dụng hoặc sai mã băm.", 409)
        return FileResponse(
            path,
            media_type=doc.mime_type,
            filename=doc.original_name,
            headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
        )


def _authorize_document_replay(session, context: UserContext, document_id: UUID) -> None:
    doc = session.scalar(
        select(CommercialDocument).where(
            CommercialDocument.id == document_id,
            *context.scope_conditions(CommercialDocument),
        )
    )
    if doc is None:
        raise scope_not_found()
    load_business_for_actor(session, context, doc.business_id, staff_roles=COMMERCIAL_ADMIN_ROLES)


def _authorize_license_replay(session, context: UserContext, license_id: UUID) -> None:
    lic = session.scalar(
        select(CommercialBusinessLicense).where(
            CommercialBusinessLicense.id == license_id,
            *context.scope_conditions(CommercialBusinessLicense),
        )
    )
    if lic is None:
        raise scope_not_found()
    context.assert_building_role(lic.building_id, *COMMERCIAL_ADMIN_ROLES)


def _authorize_compliance_task_replay(session, context: UserContext, task_id: UUID) -> None:
    task = session.scalar(
        select(CommercialComplianceTask).where(
            CommercialComplianceTask.id == task_id,
            *context.scope_conditions(CommercialComplianceTask),
        )
    )
    if task is None:
        raise scope_not_found()
    context.assert_building_role(task.building_id, *COMMERCIAL_DIRECTOR_ROLES)


def _authorize_fitout_replay(session, context: UserContext, fitout_id: UUID) -> None:
    fit = session.scalar(
        select(CommercialFitoutRequest).where(
            CommercialFitoutRequest.id == fitout_id,
            *context.scope_conditions(CommercialFitoutRequest),
        )
    )
    if fit is None:
        raise scope_not_found()
    load_business_for_actor(
        session,
        context,
        fit.business_id,
        staff_roles=(*COMMERCIAL_ADMIN_ROLES, *COMMERCIAL_TECH_ROLES, *COMMERCIAL_FINANCE_ROLES),
    )


def _authorize_staff_card_replay(session, context: UserContext, card_id: UUID) -> None:
    card = session.scalar(
        select(CommercialStaffCard).where(
            CommercialStaffCard.id == card_id,
            *context.scope_conditions(CommercialStaffCard),
        )
    )
    if card is None:
        raise scope_not_found()
    load_business_for_actor(session, context, card.business_id, staff_roles=COMMERCIAL_SECURITY_ROLES)


@router.post("/commercial/documents/{document_id}/actions")
def action_commercial_document(
    document_id: UUID,
    body: CommercialDocumentAction,
    request: Request,
    context: UserContext = Depends(get_current_user_context),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    context.assert_role(*COMMERCIAL_ADMIN_ROLES)
    with request.app.state.database.get_session() as session:
        def _execute(s):
            doc = transition_document(s, context, document_id, body)
            return "CommercialDocument", doc.id, view(doc)

        return _run_idempotent(
            session,
            context,
            operation="commercial.documents.action",
            key=idempotency_key,
            payload={"document_id": str(document_id), **body.model_dump(mode="json")},
            status_code=200,
            execute=_execute,
            authorize_replay=lambda s, _r: _authorize_document_replay(s, context, document_id),
        )


# ---------------------------------------------------------------------------
# 4. Licenses & AI Preflight + Compliance Suspension Queue
# ---------------------------------------------------------------------------
@router.get("/commercial/businesses/{business_id}/licenses")
def list_business_licenses(
    business_id: UUID,
    request: Request,
    context: UserContext = Depends(get_current_user_context),
):
    with request.app.state.database.get_session() as session:
        biz = load_business_for_actor(
            session,
            context,
            business_id,
            staff_roles=(*COMMERCIAL_ADMIN_ROLES, *COMMERCIAL_TECH_ROLES),
        )
        rows = session.scalars(
            select(CommercialBusinessLicense)
            .where(CommercialBusinessLicense.business_id == biz.id)
            .order_by(CommercialBusinessLicense.created_at.desc())
        ).all()
        return {"items": [view(r) for r in rows]}


@router.post("/commercial/businesses/{business_id}/licenses", status_code=201)
def create_business_license_endpoint(
    business_id: UUID,
    body: CommercialLicenseCreate,
    request: Request,
    context: UserContext = Depends(get_current_user_context),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    with request.app.state.database.get_session() as session:
        def _execute(s):
            lic = create_license(s, context, business_id, body)
            return "CommercialBusinessLicense", lic.id, view(lic)

        return _run_idempotent(
            session,
            context,
            operation="commercial.licenses.create",
            key=idempotency_key,
            payload={"business_id": str(business_id), **body.model_dump(mode="json")},
            status_code=201,
            execute=_execute,
            authorize_replay=lambda s, _r: load_business_for_actor(s, context, business_id, staff_roles=COMMERCIAL_ADMIN_ROLES),
        )


@router.post("/commercial/licenses/{license_id}/actions")
def action_business_license_endpoint(
    license_id: UUID,
    body: CommercialLicenseAction,
    request: Request,
    context: UserContext = Depends(get_current_user_context),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    context.assert_role(*COMMERCIAL_ADMIN_ROLES)
    with request.app.state.database.get_session() as session:
        def _execute(s):
            lic = transition_license(s, context, license_id, body)
            return "CommercialBusinessLicense", lic.id, view(lic)

        return _run_idempotent(
            session,
            context,
            operation="commercial.licenses.action",
            key=idempotency_key,
            payload={"license_id": str(license_id), **body.model_dump(mode="json")},
            status_code=200,
            execute=_execute,
            authorize_replay=lambda s, _r: _authorize_license_replay(s, context, license_id),
        )


@router.post("/commercial/licenses/{license_id}/preflight")
async def preflight_business_license_endpoint(
    license_id: UUID,
    request: Request,
    context: UserContext = Depends(get_current_user_context),
):
    from app.services.commercial_license_preflight import run_license_preflight

    return await run_license_preflight(request, context, license_id)


@router.get("/commercial/compliance-tasks")
def list_compliance_tasks(
    request: Request,
    status: str | None = "OPEN",
    building_id: UUID | None = None,
    context: UserContext = Depends(get_current_user_context),
):
    context.assert_role(*COMMERCIAL_ADMIN_ROLES)
    with request.app.state.database.get_session() as session:
        stmt = select(CommercialComplianceTask).where(
            *context.scope_conditions(CommercialComplianceTask),
            *staff_conditions(context, CommercialComplianceTask, COMMERCIAL_ADMIN_ROLES),
        )
        if status:
            stmt = stmt.where(CommercialComplianceTask.status == status)
        if building_id:
            stmt = stmt.where(CommercialComplianceTask.building_id == building_id)
        rows = session.scalars(stmt.order_by(CommercialComplianceTask.due_at.asc())).all()
        biz_ids = {r.business_id for r in rows if r.business_id is not None}
        biz_by_id = (
            {
                b.id: b
                for b in session.scalars(select(CommercialBusiness).where(CommercialBusiness.id.in_(biz_ids))).all()
            }
            if biz_ids
            else {}
        )
        items = []
        for r in rows:
            item = view(r)
            biz = biz_by_id.get(r.business_id)
            if biz:
                item["business_code"] = biz.code
                item["business_brand_name"] = biz.brand_name
                item["business_status"] = biz.status
                item["business_version"] = biz.version
            items.append(item)
        return {"items": items}


@router.post("/commercial/compliance-tasks/{task_id}/actions")
def action_compliance_task_endpoint(
    task_id: UUID,
    body: ComplianceTaskAction,
    request: Request,
    context: UserContext = Depends(get_current_user_context),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    context.assert_role(*COMMERCIAL_DIRECTOR_ROLES)
    with request.app.state.database.get_session() as session:
        try:
            def _execute(s):
                task = transition_compliance_task(s, context, request, task_id, body)
                return "CommercialComplianceTask", task.id, view(task)

            return _run_idempotent(
                session,
                context,
                operation="commercial.compliance_tasks.action",
                key=idempotency_key,
                payload={"task_id": str(task_id), **body.model_dump(mode="json")},
                status_code=200,
                execute=_execute,
                authorize_replay=lambda s, _r: _authorize_compliance_task_replay(s, context, task_id),
            )
        except PermitAlreadyRenewedConflict as renewed_exc:
            # Persist RESOLVED_RENEWED tasks & COMPLIANT status when a future renewal has taken effect, then return 409
            session.commit()
            raise AppError("ERR-PERMIT-ALREADY-RENEWED", renewed_exc.message, 409) from None


# ---------------------------------------------------------------------------
# 5. Fit-out & Signage Requests
# ---------------------------------------------------------------------------
@router.get("/commercial/fitouts")
def list_fitout_requests(
    request: Request,
    business_id: UUID | None = None,
    status: str | None = None,
    context: UserContext = Depends(get_current_user_context),
):
    with request.app.state.database.get_session() as session:
        stmt = select(CommercialFitoutRequest).where(*context.scope_conditions(CommercialFitoutRequest))
        if context.is_merchant():
            my_biz_ids = select(CommercialBusiness.id).where(
                *context.scope_conditions(CommercialBusiness),
                CommercialBusiness.owner_account_id == context.account_id,
            )
            stmt = stmt.where(CommercialFitoutRequest.business_id.in_(my_biz_ids))
        else:
            full_fitout_roles = (*COMMERCIAL_ADMIN_ROLES, *COMMERCIAL_TECH_ROLES, *COMMERCIAL_FINANCE_ROLES)
            fitout_roles = (*full_fitout_roles, "security")
            context.assert_role(*fitout_roles)
            clauses = []
            full_grants = [
                g
                for g in context.role_grants
                if g.role in full_fitout_roles
                and (g.building_id is not None or g.role in {"director", "accountant", "commercial_manager"})
            ]
            sec_grants = [g for g in context.role_grants if g.role == "security" and g.building_id is not None]
            for g in full_grants:
                clauses.append(True if g.building_id is None else (CommercialFitoutRequest.building_id == g.building_id))
            for g in sec_grants:
                clauses.append(
                    and_(
                        CommercialFitoutRequest.building_id == g.building_id,
                        CommercialFitoutRequest.status.in_(("APPROVED", "IN_PROGRESS", "COMPLETED")),
                    )
                )
            if not clauses:
                raise scope_not_found()
            stmt = stmt.where(or_(*clauses))
        if business_id:
            stmt = stmt.where(CommercialFitoutRequest.business_id == business_id)
        if status:
            stmt = stmt.where(CommercialFitoutRequest.status == status)
        rows = session.scalars(stmt.order_by(CommercialFitoutRequest.created_at.desc()).limit(200)).all()
        biz_ids = {r.business_id for r in rows if r.business_id is not None}
        biz_by_id = (
            {
                b.id: b
                for b in session.scalars(select(CommercialBusiness).where(CommercialBusiness.id.in_(biz_ids))).all()
            }
            if biz_ids
            else {}
        )
        finance_roles = frozenset((*COMMERCIAL_ADMIN_ROLES, *COMMERCIAL_FINANCE_ROLES))
        items = []
        for r in rows:
            can_see_financials = context.is_merchant() or bool(
                context.matching_grants(finance_roles, r.building_id)
            )
            d = view(r) if can_see_financials else _redact_fitout_financials(view(r))
            biz = biz_by_id.get(r.business_id)
            if biz:
                d["business_code"] = biz.code
                d["business_brand_name"] = biz.brand_name
            items.append(d)
        return {"items": items}


@router.post("/commercial/businesses/{business_id}/fitouts", status_code=201)
def create_fitout_endpoint(
    business_id: UUID,
    body: CommercialFitoutCreate,
    request: Request,
    context: UserContext = Depends(get_current_user_context),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    with request.app.state.database.get_session() as session:
        def _execute(s):
            row = create_fitout_request(s, context, business_id, body)
            return "CommercialFitoutRequest", row.id, view(row)

        return _run_idempotent(
            session,
            context,
            operation="commercial.fitouts.create",
            key=idempotency_key,
            payload={"business_id": str(business_id), **body.model_dump(mode="json")},
            status_code=201,
            execute=_execute,
            authorize_replay=lambda s, _r: load_business_for_actor(s, context, business_id, staff_roles=COMMERCIAL_ADMIN_ROLES),
        )


@router.post("/commercial/fitouts/{fitout_id}/actions")
def action_fitout_endpoint(
    fitout_id: UUID,
    body: CommercialFitoutAction,
    request: Request,
    context: UserContext = Depends(get_current_user_context),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    with request.app.state.database.get_session() as session:
        def _execute(s):
            row = transition_fitout_request(s, context, fitout_id, body)
            return "CommercialFitoutRequest", row.id, view(row)

        return _run_idempotent(
            session,
            context,
            operation="commercial.fitouts.action",
            key=idempotency_key,
            payload={"fitout_id": str(fitout_id), **body.model_dump(mode="json")},
            status_code=200,
            execute=_execute,
            authorize_replay=lambda s, _r: _authorize_fitout_replay(s, context, fitout_id),
        )


@router.post("/commercial/fitouts/{fitout_id}/ai-copilot")
async def fitout_ai_copilot_endpoint(
    fitout_id: UUID,
    request: Request,
    context: UserContext = Depends(get_current_user_context),
):
    from app.services.commercial_copilot import evaluate_fitout_copilot

    context.assert_role(*COMMERCIAL_ADMIN_ROLES, "technical_lead")
    return await evaluate_fitout_copilot(request, context, fitout_id)


# ---------------------------------------------------------------------------
# 6. Merchant Staff Cards (MSC-...) & Security Lookup
# ---------------------------------------------------------------------------
@router.get("/commercial/staff-cards")
def list_staff_cards(
    request: Request,
    business_id: UUID | None = None,
    q: str | None = None,
    status: str | None = None,
    context: UserContext = Depends(get_current_user_context),
):
    with request.app.state.database.get_session() as session:
        stmt = (
            select(CommercialStaffCard, CommercialBusiness)
            .outerjoin(CommercialBusiness, CommercialBusiness.id == CommercialStaffCard.business_id)
            .where(*context.scope_conditions(CommercialStaffCard))
        )
        if context.is_merchant():
            my_biz_ids = select(CommercialBusiness.id).where(
                *context.scope_conditions(CommercialBusiness),
                CommercialBusiness.owner_account_id == context.account_id,
            )
            stmt = stmt.where(CommercialStaffCard.business_id.in_(my_biz_ids))
        else:
            context.assert_role(*COMMERCIAL_SECURITY_ROLES)
            stmt = stmt.where(*staff_conditions(context, CommercialStaffCard, COMMERCIAL_SECURITY_ROLES))
        if business_id:
            stmt = stmt.where(CommercialStaffCard.business_id == business_id)
        if status:
            stmt = stmt.where(CommercialStaffCard.status == status)
        q_norm = (q or "").strip()
        if q_norm:
            escaped = q_norm.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            search_hay = func.concat_ws(
                " ",
                CommercialStaffCard.card_code,
                CommercialStaffCard.staff_full_name,
                func.coalesce(CommercialBusiness.brand_name, ""),
                func.coalesce(CommercialBusiness.code, ""),
            )
            stmt = stmt.where(search_hay.ilike(f"%{escaped}%", escape="\\"))
        pairs = session.execute(stmt.order_by(CommercialStaffCard.created_at.desc()).limit(250)).all()
        items = []
        for r, biz in pairs:
            d = view(r)
            if biz:
                d["business_code"] = biz.code
                d["business_brand_name"] = biz.brand_name
                d["business_status"] = biz.status
            items.append(d)
        return {"items": items}


@router.post("/commercial/businesses/{business_id}/staff-cards", status_code=201)
def create_staff_card_endpoint(
    business_id: UUID,
    body: CommercialStaffCardCreate,
    request: Request,
    context: UserContext = Depends(get_current_user_context),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    with request.app.state.database.get_session() as session:
        def _execute(s):
            card = create_staff_card(s, context, business_id, body)
            return "CommercialStaffCard", card.id, view(card)

        return _run_idempotent(
            session,
            context,
            operation="commercial.staff_cards.create",
            key=idempotency_key,
            payload={"business_id": str(business_id), **body.model_dump(mode="json")},
            status_code=201,
            execute=_execute,
            authorize_replay=lambda s, _r: load_business_for_actor(s, context, business_id, staff_roles=COMMERCIAL_ADMIN_ROLES),
        )


@router.post("/commercial/staff-cards/{card_id}/actions")
def action_staff_card_endpoint(
    card_id: UUID,
    body: CommercialStaffCardAction,
    request: Request,
    context: UserContext = Depends(get_current_user_context),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    with request.app.state.database.get_session() as session:
        def _execute(s):
            card = transition_staff_card(s, context, card_id, body)
            return "CommercialStaffCard", card.id, view(card)

        return _run_idempotent(
            session,
            context,
            operation="commercial.staff_cards.action",
            key=idempotency_key,
            payload={"card_id": str(card_id), **body.model_dump(mode="json")},
            status_code=200,
            execute=_execute,
            authorize_replay=lambda s, _r: _authorize_staff_card_replay(s, context, card_id),
        )


# ---------------------------------------------------------------------------
# 7. Staff Amenity Demand Queue & Privacy-Safe Summary
# ---------------------------------------------------------------------------
def _amenity_proposal_visibility_clause(context: UserContext, roles: tuple[str, ...]):
    allowed_bldg_ids = context.building_ids_for(*roles)
    if allowed_bldg_ids is None:
        return ()
    if not allowed_bldg_ids:
        return (false(),)
    return (
        or_(
            CommercialAmenityProposal.target_building_id.in_(allowed_bldg_ids),
            and_(
                CommercialAmenityProposal.target_building_id.is_(None),
                CommercialAmenityProposal.building_id.in_(allowed_bldg_ids),
            ),
        ),
    )


def _assert_amenity_proposal_action_scope(context: UserContext, row: CommercialAmenityProposal) -> None:
    if row.target_building_id is not None:
        context.assert_building_role(row.target_building_id, *COMMERCIAL_ADMIN_ROLES)
    else:
        context.assert_site_wide_role(*COMMERCIAL_ADMIN_ROLES)


@router.get("/commercial/amenity-proposals")
def list_staff_amenity_proposals(
    request: Request,
    target_building_id: UUID | None = None,
    status: str | None = None,
    context: UserContext = Depends(get_current_user_context),
):
    staff_roles = (*COMMERCIAL_ADMIN_ROLES, "cskh")
    visibility = _amenity_proposal_visibility_clause(context, staff_roles)
    if target_building_id is not None:
        context.assert_building_role(target_building_id, *staff_roles)
    with request.app.state.database.get_session() as session:
        stmt = select(CommercialAmenityProposal).where(
            *context.scope_conditions(CommercialAmenityProposal),
            *visibility,
        )
        if target_building_id:
            stmt = stmt.where(CommercialAmenityProposal.target_building_id == target_building_id)
        if status:
            stmt = stmt.where(CommercialAmenityProposal.status == status)
        rows = session.scalars(stmt.order_by(CommercialAmenityProposal.created_at.desc()).limit(200)).all()
        items = serialize_amenity_proposals(session, rows)
        items.sort(key=lambda x: (-x["supported_units_count"], x["code"]))
        return {"items": items}


@router.post("/commercial/amenity-proposals/{proposal_id}/actions")
def action_staff_amenity_proposal(
    proposal_id: UUID,
    body: AmenityProposalStaffAction,
    request: Request,
    context: UserContext = Depends(get_current_user_context),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    context.assert_role(*COMMERCIAL_ADMIN_ROLES)
    with request.app.state.database.get_session() as session:
        def _authorize_proposal(s):
            target = s.scalar(
                select(CommercialAmenityProposal).where(
                    CommercialAmenityProposal.id == proposal_id,
                    *context.scope_conditions(CommercialAmenityProposal),
                )
            )
            if target is None:
                raise scope_not_found()
            _assert_amenity_proposal_action_scope(context, target)
            return target

        def _execute(s):
            row = s.scalar(
                select(CommercialAmenityProposal)
                .where(
                    CommercialAmenityProposal.id == proposal_id,
                    *context.scope_conditions(CommercialAmenityProposal),
                )
                .with_for_update()
            )
            if row is None:
                raise scope_not_found()
            _assert_amenity_proposal_action_scope(context, row)
            require_version(row.version, body.expected_version)

            if body.action == "FULFILLED":
                if body.fulfilled_business_id is None:
                    raise AppError("ERR-FULFILLED-BUSINESS-REQUIRED", "Cần chọn cơ sở kinh doanh đang ACTIVE khi đóng đề xuất FULFILLED.", 422)
                fb = s.scalar(
                    select(CommercialBusiness).where(
                        CommercialBusiness.id == body.fulfilled_business_id,
                        *context.scope_conditions(CommercialBusiness),
                        CommercialBusiness.status == "ACTIVE",
                    )
                )
                if fb is None:
                    raise AppError("ERR-FULFILLED-BUSINESS-REQUIRED", "Cơ sở kinh doanh liên kết phải đang ở trạng thái ACTIVE.", 409)
                context.assert_building_role(fb.building_id, *COMMERCIAL_ADMIN_ROLES)
                if row.target_building_id is not None and fb.building_id != row.target_building_id:
                    raise AppError("ERR-FULFILLED-BUSINESS-SCOPE", "Cơ sở kinh doanh liên kết phải thuộc đúng tòa nhà mục tiêu của đề xuất.", 409)
                row.fulfilled_business_id = fb.id

            row.status = "OPEN" if body.action == "REOPEN" else body.action
            row.staff_response_note = body.staff_response_note.strip()
            row.reviewed_by_id = context.account_id
            row.reviewed_at = utc_now()
            row.version += 1
            log_commercial_event(
                s,
                context,
                building_id=row.target_building_id or row.building_id,
                entity_type="CommercialAmenityProposal",
                entity_id=row.id,
                business_id=row.fulfilled_business_id,
                action=body.action,
                reason=row.staff_response_note,
            )
            return "CommercialAmenityProposal", row.id, serialize_amenity_proposals(s, [row])[0]

        return _run_idempotent(
            session,
            context,
            operation="commercial.amenity_proposals.action",
            key=idempotency_key,
            payload={"proposal_id": str(proposal_id), **body.model_dump(mode="json")},
            status_code=200,
            execute=_execute,
            authorize_replay=lambda s, _r: _authorize_proposal(s),
        )


@router.get("/commercial/amenity-proposals/ai-summary")
async def staff_amenity_ai_summary_endpoint(
    request: Request,
    target_building_id: UUID | None = None,
    context: UserContext = Depends(get_current_user_context),
):
    from app.services.commercial_recommendations import summarize_amenity_demand

    context.assert_role(*COMMERCIAL_ADMIN_ROLES)
    return await summarize_amenity_demand(request, context, target_building_id=target_building_id)


# ---------------------------------------------------------------------------
# 8. Resident Commercial Directory, Contextual Recommendations & Voting
# ---------------------------------------------------------------------------
@router.get("/resident/businesses")
def list_resident_directory_businesses(
    request: Request,
    category: str | None = None,
    building_id: UUID | None = None,
    q: str | None = None,
    context: UserContext = Depends(get_current_user_context),
):
    if not resident(context):
        raise AppError("ERR-FORBIDDEN", "Danh bạ tiện ích cư dân chỉ dành cho tài khoản Cư dân.", 403)
    with request.app.state.database.get_session() as session:
        today = business_date()
        rows, preloaded = compliant_directory_businesses_with_context(
            session,
            tenant_id=context.tenant_id,
            site_id=context.assert_active_site(),
            today=today,
            category=category,
            building_id=building_id,
            search=q,
        )
        return {
            "items": [
                serialize_business_for_resident(session, b, today=today, preloaded=preloaded)
                for b in rows
            ]
        }


@router.get("/resident/businesses/recommendations")
def resident_business_recommendations(
    request: Request,
    unit_id: UUID | None = None,
    limit: int = Query(default=4, ge=1, le=12),
    context: UserContext = Depends(get_current_user_context),
):
    from app.services.commercial_recommendations import recommend_businesses_for_resident

    if not resident(context):
        raise AppError("ERR-FORBIDDEN", "Gợi ý tiện ích chỉ dành cho tài khoản Cư dân.", 403)
    with request.app.state.database.get_session() as session:
        return recommend_businesses_for_resident(session, context, unit_id=unit_id, limit=limit)


@router.get("/resident/businesses/{business_id}")
def get_resident_business_detail(
    business_id: UUID,
    request: Request,
    context: UserContext = Depends(get_current_user_context),
):
    if not resident(context):
        raise AppError("ERR-FORBIDDEN", "Danh bạ tiện ích cư dân chỉ dành cho tài khoản Cư dân.", 403)
    with request.app.state.database.get_session() as session:
        biz = session.scalar(
            select(CommercialBusiness).where(
                CommercialBusiness.id == business_id,
                *context.scope_conditions(CommercialBusiness),
                CommercialBusiness.status == "ACTIVE",
                CommercialBusiness.directory_visible.is_(True),
            )
        )
        today = business_date()
        if biz is None or not business_currently_compliant(session, biz, today=today):
            raise scope_not_found()
        return serialize_business_for_resident(session, biz, today=today)


@router.get("/resident/amenity-proposals")
def list_resident_amenity_proposals(
    request: Request,
    unit_id: UUID | None = None,
    target_building_id: UUID | None = None,
    status: str | None = None,
    context: UserContext = Depends(get_current_user_context),
):
    if not resident(context):
        raise AppError("ERR-FORBIDDEN", "Đề xuất tiện ích cư dân chỉ dành cho tài khoản Cư dân.", 403)
    if unit_id is not None and unit_id not in context.resident_unit_ids:
        raise scope_not_found()
    with request.app.state.database.get_session() as session:
        stmt = select(CommercialAmenityProposal).where(*context.scope_conditions(CommercialAmenityProposal))
        if target_building_id:
            stmt = stmt.where(
                or_(
                    CommercialAmenityProposal.target_building_id == target_building_id,
                    CommercialAmenityProposal.target_building_id.is_(None),
                )
            )
        if status:
            stmt = stmt.where(CommercialAmenityProposal.status == status)
        rows = session.scalars(stmt.order_by(CommercialAmenityProposal.created_at.desc()).limit(200)).all()
        items = serialize_amenity_proposals(session, rows, viewer_unit_id=unit_id)
        items.sort(key=lambda x: (-x["supported_units_count"], x["code"]))
        return {"items": items}


@router.post("/resident/amenity-proposals/check-similar")
def check_similar_amenity_proposals_endpoint(
    body: AmenitySimilarCheckInput,
    request: Request,
    context: UserContext = Depends(get_current_user_context),
):
    from app.services.commercial_recommendations import find_similar_open_proposals

    if not resident(context):
        raise AppError("ERR-FORBIDDEN", "Đề xuất tiện ích cư dân chỉ dành cho tài khoản Cư dân.", 403)
    with request.app.state.database.get_session() as session:
        return find_similar_open_proposals(session, context, body)


@router.post("/resident/amenity-proposals", status_code=201)
def create_resident_amenity_proposal_endpoint(
    body: AmenityProposalCreate,
    request: Request,
    context: UserContext = Depends(get_current_user_context),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    if not resident(context):
        raise AppError("ERR-FORBIDDEN", "Chức năng đề xuất và bình chọn tiện ích chỉ dành cho tài khoản Cư dân.", 403)
    with request.app.state.database.get_session() as session:
        def _execute(s):
            row = create_amenity_proposal(s, context, body)
            return "CommercialAmenityProposal", row.id, serialize_amenity_proposals(s, [row], viewer_unit_id=body.unit_id)[0]

        return _run_idempotent(
            session,
            context,
            operation="resident.amenity_proposals.create",
            key=idempotency_key,
            payload=body.model_dump(mode="json"),
            status_code=201,
            execute=_execute,
        )


@router.post("/resident/amenity-proposals/{proposal_id}/votes")
def cast_resident_amenity_vote_endpoint(
    proposal_id: UUID,
    body: AmenityVoteInput,
    request: Request,
    context: UserContext = Depends(get_current_user_context),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    if not resident(context):
        raise AppError("ERR-FORBIDDEN", "Chức năng đề xuất và bình chọn tiện ích chỉ dành cho tài khoản Cư dân.", 403)
    with request.app.state.database.get_session() as session:
        def _execute(s):
            row = cast_amenity_vote(s, context, proposal_id, body.unit_id)
            return "CommercialAmenityProposal", row.id, serialize_amenity_proposals(s, [row], viewer_unit_id=body.unit_id)[0]

        return _run_idempotent(
            session,
            context,
            operation="resident.amenity_proposals.vote",
            key=idempotency_key,
            payload={"proposal_id": str(proposal_id), **body.model_dump(mode="json")},
            status_code=200,
            execute=_execute,
        )


@router.post("/resident/amenity-proposals/{proposal_id}/votes/withdraw")
def withdraw_resident_amenity_vote_endpoint(
    proposal_id: UUID,
    body: AmenityVoteInput,
    request: Request,
    context: UserContext = Depends(get_current_user_context),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    if not resident(context):
        raise AppError("ERR-FORBIDDEN", "Chức năng đề xuất và bình chọn tiện ích chỉ dành cho tài khoản Cư dân.", 403)
    with request.app.state.database.get_session() as session:
        def _execute(s):
            row = withdraw_amenity_vote(s, context, proposal_id, body.unit_id)
            return "CommercialAmenityProposal", row.id, serialize_amenity_proposals(s, [row], viewer_unit_id=body.unit_id)[0]

        return _run_idempotent(
            session,
            context,
            operation="resident.amenity_proposals.vote_withdraw",
            key=idempotency_key,
            payload={"proposal_id": str(proposal_id), **body.model_dump(mode="json")},
            status_code=200,
            execute=_execute,
        )
