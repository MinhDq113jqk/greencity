"""Building-scoped technical skills for work originating from service requests."""
from sqlalchemy import String, cast, case, func, null, select

from app.core.exceptions import AppError
from app.models.operational_control import OperationsRecord
from app.models.maintenance import Asset, AssetTypeSkillRule, MaintenanceOccurrence, MaintenancePlan
from app.models.service import ServiceCategory, ServiceCategorySkillRule, ServiceRequest, WorkOrder
from app.schemas.r2 import WorkOrderSkillRequirement


SKILL_SETTINGS_ROLES = ("admin", "director", "technical_lead")
SKILL_SNAPSHOT = "work_order_skill_requirement"
SKILL_SOURCE = "work_order_skill_source"


def scoped_categories(context, building_id):
    return select(ServiceCategory).where(
        *context.scope_conditions(ServiceCategory),
        ServiceCategory.is_active.is_(True),
        ServiceCategory.building_id.is_(None) | (ServiceCategory.building_id == building_id),
    )


def rules_for_building(context, building_id, model=ServiceCategorySkillRule):
    return select(model).where(
        *context.scope_conditions(model),
        model.building_id == building_id,
    )


def skill_requirement(rule):
    if rule is None:
        return WorkOrderSkillRequirement()
    return WorkOrderSkillRequirement(version=rule.version, code=rule.skill_code, name=rule.skill_name)


def same_work_scope(model, target):
    return (model.tenant_id == target.tenant_id, model.site_id == target.site_id,
            model.building_id == target.building_id)


def maintenance_deferral(order, now):
    return select(MaintenanceOccurrence.defer_until).where(
        MaintenanceOccurrence.id == order.maintenance_occurrence_id,
        *same_work_scope(MaintenanceOccurrence, order),
        MaintenanceOccurrence.defer_until > now,
    ).correlate(order)


def active_maintenance_deferral(order, now):
    return maintenance_deferral(order, now).exists()


def current_maintenance_asset():
    return select(Asset).select_from(MaintenanceOccurrence).join(
        MaintenancePlan, MaintenancePlan.id == MaintenanceOccurrence.plan_id,
    ).join(Asset, Asset.id == MaintenancePlan.asset_id)


def pending_skill_matches(assignment):
    snapshot = assignment.data[SKILL_SNAPSHOT]
    saved = func.jsonb_build_array(func.coalesce(snapshot["version"].as_integer(), 0),
        snapshot["code"].as_string(), snapshot["name"].as_string(), assignment.data[SKILL_SOURCE].as_string())
    category = ServiceCategorySkillRule
    resident = select(func.jsonb_build_array(category.version, category.skill_code, category.skill_name, null())
        ).join(ServiceRequest, ServiceRequest.category_id == category.category_id
        ).where(ServiceRequest.id == WorkOrder.service_request_id, *same_work_scope(ServiceRequest, WorkOrder),
                *same_work_scope(category, WorkOrder)).correlate(WorkOrder).scalar_subquery()
    rule = AssetTypeSkillRule
    asset_source = case((Asset.asset_type_code.is_not(None),
                         func.concat(cast(Asset.id, String), ":", Asset.asset_type_code)))
    maintenance = current_maintenance_asset().outerjoin(rule,
        (rule.asset_type_code == Asset.asset_type_code) & (rule.tenant_id == Asset.tenant_id)
        & (rule.site_id == Asset.site_id) & (rule.building_id == Asset.building_id)
    ).with_only_columns(func.jsonb_build_array(
        func.coalesce(rule.version, 0), rule.skill_code, rule.skill_name, asset_source)
    ).where(MaintenanceOccurrence.id == WorkOrder.maintenance_occurrence_id, *same_work_scope(MaintenanceOccurrence, WorkOrder),
            *same_work_scope(MaintenancePlan, WorkOrder), *same_work_scope(Asset, WorkOrder)
    ).correlate(WorkOrder).scalar_subquery()
    empty = func.jsonb_build_array(0, null(), null(), null())
    return saved == func.coalesce(resident, maintenance, empty)


def current_work_order_skill(session, order):
    if order.maintenance_occurrence_id is not None:
        asset = session.scalar(current_maintenance_asset()
            .where(MaintenanceOccurrence.id == order.maintenance_occurrence_id,
                   *same_work_scope(MaintenanceOccurrence, order), *same_work_scope(MaintenancePlan, order),
                   *same_work_scope(Asset, order)))
        if asset is None or not asset.asset_type_code:
            return skill_requirement(None), None
        rule = session.scalar(select(AssetTypeSkillRule).where(
            *same_work_scope(AssetTypeSkillRule, order), AssetTypeSkillRule.asset_type_code == asset.asset_type_code,
        ))
        return skill_requirement(rule), f"{asset.id}:{asset.asset_type_code}"
    if order.service_request_id is None:
        return None, None
    rule = session.scalar(
        select(ServiceCategorySkillRule)
        .join(ServiceRequest, ServiceRequest.category_id == ServiceCategorySkillRule.category_id)
        .where(
            ServiceRequest.id == order.service_request_id,
            ServiceRequest.tenant_id == order.tenant_id,
            ServiceRequest.site_id == order.site_id,
            ServiceRequest.building_id == order.building_id,
            ServiceCategorySkillRule.tenant_id == order.tenant_id,
            ServiceCategorySkillRule.site_id == order.site_id,
            ServiceCategorySkillRule.building_id == order.building_id,
        )
    )
    return skill_requirement(rule), None


def work_order_skill_fields(session, order):
    requirement, source = current_work_order_skill(session, order)
    return {"assignment_skill_requirement": requirement, "assignment_skill_source": source}


def approved_skill_codes(session, context, building_id, today, catalog_type="SKILL"):
    catalogs = session.scalars(select(OperationsRecord).where(
        *context.scope_conditions(OperationsRecord), OperationsRecord.building_id == building_id,
        OperationsRecord.kind == "MASTER_DATA", OperationsRecord.status == "APPROVED",
        OperationsRecord.data["catalog"].as_string() == catalog_type,
    ))
    names_by_code = {}
    current_date = today.isoformat()
    for catalog in catalogs:
        data = catalog.data
        if data["valid_from"] <= current_date and (not data.get("valid_to") or current_date < data["valid_to"]):
            for entry in data["entries"]:
                if entry["active"]:
                    names_by_code.setdefault(entry["code"], set()).add(entry["name"])
    # Leave contradictory active entries for the catalog administrator to resolve.
    return {code: next(iter(names)) for code, names in sorted(names_by_code.items()) if len(names) == 1}


def validate_work_order_skill(session, order, assignment, staff, *, issuing):
    if order.service_request_id is None and order.maintenance_occurrence_id is None:
        return
    issued = WorkOrderSkillRequirement.model_validate(assignment.data.get(SKILL_SNAPSHOT, {}))
    if assignment.status == "COMPLETED":
        required = issued
    else:
        required, source = current_work_order_skill(session, order)
        if (not issuing and assignment.status in ("APPROVED", "IN_PROGRESS")
                and (issued != required or source != assignment.data.get(SKILL_SOURCE))):
            raise AppError("ERR-WORK-SKILL-RULE-STALE",
                           "Chuyên môn của phiếu đã thay đổi. Cần cấp lại phân công.", 409)
    skills = staff.data["skills"]
    mappings = staff.data.get("work_order_skill_mappings", {})
    if required.code and required.code not in skills and all(mappings.get(skill) != required.code for skill in skills):
        raise AppError("ERR-WORK-SKILL-REQUIRED", f"Thiếu chuyên môn theo phiếu: {required.name} ({required.code}).", 409)
    if issuing:
        assignment.data = {**assignment.data, SKILL_SNAPSHOT: required.model_dump(), SKILL_SOURCE: source}
