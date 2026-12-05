"""Management controls for work-order qualifications."""
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from pydantic import Field, StringConstraints
from sqlalchemy import select

from app.core.exceptions import AppError
from app.core.policy import UserContext, get_current_user_context, scope_not_found
from app.models.operational_control import OperationsRecord
from app.models.maintenance import Asset, AssetTypeSkillRule
from app.models.service import ServiceCategory, ServiceCategorySkillRule
from app.schemas.resident_portal import PortalInput
from app.services.operational_control import building_scope, financial_lock, load
from app.services.r2 import audit, require_version, utc_now
from app.services.work_order_dispatch import dispatch_metrics
from app.services.work_order_skills import (
    SKILL_SETTINGS_ROLES, approved_skill_codes, rules_for_building, scoped_categories, skill_requirement,
)

router = APIRouter(prefix="/portal/operations", tags=["Work order qualifications"])


class SkillRuleUpdate(PortalInput):
    expected_version: int = Field(ge=0)
    skill_code: str | None = Field(min_length=1, max_length=80)
    reason: str = Field(min_length=3, max_length=500)


class StaffSkillMappingUpdate(PortalInput):
    expected_version: int = Field(ge=1)
    original_skill: Annotated[str, StringConstraints(strip_whitespace=False, min_length=1)]
    skill_code: str | None = Field(min_length=1, max_length=80)
    reason: str = Field(min_length=3, max_length=500)


class AssetTypeUpdate(PortalInput):
    expected_version: int = Field(ge=1)
    asset_type_code: str | None = Field(min_length=1, max_length=80)
    reason: str = Field(min_length=3, max_length=500)


class AssetTypeSkillRuleUpdate(SkillRuleUpdate):
    asset_type_code: str = Field(min_length=1, max_length=80)


def skill_name_for_update(session, context, building_id, code):
    if code is None:
        return None
    name = approved_skill_codes(session, context, building_id, utc_now().date()).get(code)
    if name is None:
        raise AppError("ERR-WORK-SKILL-CATALOG", "Mã kỹ năng phải thuộc danh mục đang có hiệu lực của tòa nhà.", 422)
    return name


@router.get("/work-order-skills")
def list_work_order_skills(
    building_id: UUID, request: Request, response: Response,
    context: UserContext = Depends(get_current_user_context),
):
    response.headers["Cache-Control"] = "private, no-store"
    with request.app.state.database.get_session() as session:
        building_scope(session, context, building_id, SKILL_SETTINGS_ROLES)
        codes = approved_skill_codes(session, context, building_id, utc_now().date())
        asset_types = approved_skill_codes(session, context, building_id, utc_now().date(), "ASSET_CATEGORY")
        asset_rules = {rule.asset_type_code: rule for rule in session.scalars(
            rules_for_building(context, building_id, AssetTypeSkillRule))}
        assets = session.scalars(select(Asset).where(*context.scope_conditions(Asset),
            Asset.building_id == building_id, Asset.status.in_(("ACTIVE", "INACTIVE")),
        ).order_by(Asset.code, Asset.id)).all()
        rules = {rule.category_id: rule for rule in session.scalars(rules_for_building(context, building_id))}
        categories = session.scalars(scoped_categories(context, building_id).order_by(ServiceCategory.name, ServiceCategory.id))
        profiles = session.scalars(select(OperationsRecord).where(
            *context.scope_conditions(OperationsRecord), OperationsRecord.building_id == building_id,
            OperationsRecord.kind == "STAFF", OperationsRecord.status == "APPROVED",
        ).order_by(OperationsRecord.title, OperationsRecord.id))
        review = []
        for profile in profiles:
            reviewed = profile.data.get("work_order_skill_mappings", {})
            for skill in dict.fromkeys(profile.data["skills"]):
                if skill.strip() and (skill not in codes or skill in reviewed):
                    review.append({"profile_id": profile.id, "title": profile.title, "version": profile.version,
                                   "original_skill": skill, "mapped_code": reviewed.get(skill),
                                   "can_map": skill not in codes})
        return {
            "categories": [{"id": category.id, "name": category.name,
                            "requirement": skill_requirement(rules.get(category.id))} for category in categories],
            "skills": [{"code": code, "name": name} for code, name in codes.items()],
            "staff_skill_review": review,
            "asset_types": [{"code": code, "name": asset_types.get(code, code), "active": code in asset_types,
                             "requirement": skill_requirement(asset_rules.get(code))}
                            for code in sorted(set(asset_types) | set(asset_rules))],
            "assets": [{"id": asset.id, "code": asset.code, "name": asset.name, "version": asset.version,
                        "asset_type_code": asset.asset_type_code} for asset in assets],
            "dispatch_metrics": dispatch_metrics(session, context, building_id, utc_now(), 30),
        }


@router.post("/work-order-skills/{building_id}/categories/{category_id}")
def update_category_skill(
    building_id: UUID, category_id: UUID, body: SkillRuleUpdate, request: Request,
    context: UserContext = Depends(get_current_user_context),
):
    with request.app.state.database.get_session() as session:
        building_scope(session, context, building_id, SKILL_SETTINGS_ROLES)
        financial_lock(session, context)
        category = session.scalar(scoped_categories(context, building_id).where(ServiceCategory.id == category_id))
        if category is None:
            raise scope_not_found()
        rule = session.scalar(rules_for_building(context, building_id).where(ServiceCategorySkillRule.category_id == category.id))
        before = skill_requirement(rule)
        require_version(before.version, body.expected_version)
        name = skill_name_for_update(session, context, building_id, body.skill_code)
        if before.code == body.skill_code and before.name == name:
            return before
        if rule is None:
            rule = ServiceCategorySkillRule(tenant_id=context.tenant_id, site_id=context.assert_active_site(),
                                            building_id=building_id, category_id=category.id)
            session.add(rule)
        rule.skill_code = body.skill_code
        rule.skill_name = name
        rule.version = before.version + 1
        after = skill_requirement(rule)
        session.flush()
        audit(session, context, request, event_type="ServiceCategorySkillRuleChanged", action="configure",
              resource_type="ServiceCategorySkillRule", resource_id=rule.id, building_id=building_id,
              before=before.model_dump(), after={**after.model_dump(), "category_id": str(category.id)}, reason=body.reason)
        session.commit()
        return after


@router.post("/work-order-skills/{building_id}/asset-types")
def update_asset_type_skill(
    building_id: UUID, body: AssetTypeSkillRuleUpdate, request: Request,
    context: UserContext = Depends(get_current_user_context),
):
    asset_type_code = body.asset_type_code
    with request.app.state.database.get_session() as session:
        building_scope(session, context, building_id, SKILL_SETTINGS_ROLES)
        financial_lock(session, context)
        types = approved_skill_codes(session, context, building_id, utc_now().date(), "ASSET_CATEGORY")
        rule = session.scalar(rules_for_building(context, building_id, AssetTypeSkillRule).where(
            AssetTypeSkillRule.asset_type_code == asset_type_code))
        if asset_type_code not in types and (rule is None or body.skill_code is not None):
            raise scope_not_found()
        before = skill_requirement(rule)
        require_version(before.version, body.expected_version)
        name = skill_name_for_update(session, context, building_id, body.skill_code)
        if before.code == body.skill_code and before.name == name:
            return before
        if rule is None:
            rule = AssetTypeSkillRule(tenant_id=context.tenant_id, site_id=context.assert_active_site(),
                                      building_id=building_id, asset_type_code=asset_type_code)
            session.add(rule)
        rule.skill_code = body.skill_code
        rule.skill_name = name
        rule.version = before.version + 1
        after = skill_requirement(rule)
        session.flush()
        audit(session, context, request, event_type="AssetTypeSkillRuleChanged", action="configure",
              resource_type="AssetTypeSkillRule", resource_id=rule.id, building_id=building_id,
              before=before.model_dump(), after={**after.model_dump(), "asset_type_code": asset_type_code}, reason=body.reason)
        session.commit()
        return after


@router.post("/work-order-skills/assets/{asset_id}/type")
def classify_asset(
    asset_id: UUID, body: AssetTypeUpdate, request: Request,
    context: UserContext = Depends(get_current_user_context),
):
    context.assert_role(*SKILL_SETTINGS_ROLES)
    with request.app.state.database.get_session() as session:
        financial_lock(session, context)
        asset = load(session, context, Asset, asset_id, SKILL_SETTINGS_ROLES, lock=True)
        require_version(asset.version, body.expected_version)
        if body.asset_type_code is not None:
            types = approved_skill_codes(session, context, asset.building_id, utc_now().date(), "ASSET_CATEGORY")
            if body.asset_type_code not in types:
                raise AppError("ERR-ASSET-TYPE-CATALOG", "Loại thiết bị cần thuộc danh mục đang có hiệu lực của tòa nhà.", 422)
        before = asset.asset_type_code
        if before != body.asset_type_code:
            asset.asset_type_code = body.asset_type_code
            asset.version += 1
            asset.updated_by_id = context.account_id
            audit(session, context, request, event_type="AssetTypeChanged", action="classify",
                  resource_type="Asset", resource_id=asset.id, building_id=asset.building_id,
                  before={"asset_type_code": before},
                  after={"asset_type_code": asset.asset_type_code, "version": asset.version}, reason=body.reason)
            session.commit()
        return {"version": asset.version, "asset_type_code": asset.asset_type_code}


@router.post("/work-order-skills/staff/{profile_id}")
def update_staff_skill_mapping(
    profile_id: UUID, body: StaffSkillMappingUpdate, request: Request,
    context: UserContext = Depends(get_current_user_context),
):
    context.assert_role(*SKILL_SETTINGS_ROLES)
    with request.app.state.database.get_session() as session:
        financial_lock(session, context)
        profile = load(session, context, OperationsRecord, profile_id, SKILL_SETTINGS_ROLES, lock=True)
        if profile.kind != "STAFF" or profile.status != "APPROVED":
            raise scope_not_found()
        require_version(profile.version, body.expected_version)
        if body.original_skill not in profile.data["skills"]:
            raise AppError("ERR-WORK-SKILL-SOURCE", "Kỹ năng gốc không còn trong hồ sơ nhân sự.", 409)
        mappings = dict(profile.data.get("work_order_skill_mappings", {}))
        previous = mappings.get(body.original_skill)
        if previous == body.skill_code:
            return {"version": profile.version}
        if body.skill_code is None:
            mappings.pop(body.original_skill, None)
        else:
            codes = approved_skill_codes(session, context, profile.building_id, utc_now().date())
            if body.skill_code not in codes or body.original_skill in codes:
                raise AppError("ERR-WORK-SKILL-CATALOG", "Chỉ đối chiếu kỹ năng nhập tự do với mã đang có hiệu lực.", 422)
            mappings[body.original_skill] = body.skill_code
        profile.data = {**profile.data, "work_order_skill_mappings": mappings}
        profile.version += 1
        audit(session, context, request, event_type="StaffWorkOrderSkillMappingChanged", action="review",
              resource_type="OperationsRecord", resource_id=profile.id, building_id=profile.building_id,
              before={"original_skill": body.original_skill, "skill_code": previous},
              after={"original_skill": body.original_skill, "skill_code": body.skill_code, "version": profile.version},
              reason=body.reason)
        session.commit()
        return {"version": profile.version}
