from app.services.sad_work import next_code
from app.services.operational_control import building_scope, financial_lock
from app.services.work_order_skills import work_order_skill_fields
from app.services.work_order_inbox import work_order_offer_fields
from datetime import UTC
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.core.exceptions import AppError
from app.core.policy import UserContext, get_current_user_context, scope_not_found
from app.models.building import Building
from app.models.maintenance import Asset, MaintenanceHistory, MaintenanceOccurrence, MaintenancePlan
from app.models.platform import Attachment
from app.models.service import WorkOrder, WorkOrderChecklistItem
from app.models.unit import Unit
from app.schemas.r2 import (
    AssetCreate,
    AssetView,
    ChecklistItemView,
    MaintenanceHistoryListResponse,
    MaintenanceHistoryView,
    MaintenanceOccurrenceListItem,
    MaintenanceOccurrenceListResponse,
    MaintenanceDefer,
    MaintenancePlanCreate,
    MaintenancePlanView,
    SchedulerOccurrenceView,
    SchedulerRun,
    SchedulerRunView,
    ServiceRequestFormBuilding,
    WorkOrderView,
)
from app.services.maintenance_risk import (
    RISK_ROLES, MaintenanceIncidentsView, MaintenanceRiskView, asset_incidents, building_risks,
)
from app.services.r2 import (
    audit,
    emit,
    idempotency_replay,
    remember_idempotency,
    require_version,
    utc_now,
)

router = APIRouter(tags=["R2 maintenance"])


def _scoped_asset(session, context: UserContext, asset_id: UUID, *, lock: bool = False) -> Asset:
    statement = select(Asset).where(Asset.id == asset_id, *context.scope_conditions(Asset))
    if lock:
        statement = statement.with_for_update()
    asset = session.scalar(statement)
    if asset is None:
        raise scope_not_found()
    return asset


def _scoped_plan(session, context: UserContext, plan_id: UUID, *, lock: bool = False) -> MaintenancePlan:
    statement = select(MaintenancePlan).where(
        MaintenancePlan.id == plan_id, *context.scope_conditions(MaintenancePlan),
    )
    if lock:
        statement = statement.with_for_update()
    plan = session.scalar(statement)
    if plan is None:
        raise scope_not_found()
    return plan


def _maintenance_work_order_view(session, record: WorkOrder) -> WorkOrderView:
    checklist = session.scalars(select(WorkOrderChecklistItem).where(
        WorkOrderChecklistItem.work_order_id == record.id,
    ).order_by(WorkOrderChecklistItem.position)).all()
    evidence_count = session.scalar(select(func.count(Attachment.id)).where(
        Attachment.work_order_id == record.id,
        Attachment.is_quarantined.is_(False),
        Attachment.mime_type.in_(("image/png", "image/jpeg")),
    )) or 0
    return WorkOrderView(
        id=record.id,
        code=record.code,
        tenant_id=record.tenant_id,
        site_id=record.site_id,
        building_id=record.building_id,
        service_request_id=record.service_request_id,
        maintenance_occurrence_id=record.maintenance_occurrence_id,
        asset_id=record.asset_id,
        asset_snapshot=record.asset_snapshot,
        title=record.title,
        description=record.description,
        status=record.status,
        assigned_to_id=record.assigned_to_id,
        acceptance_mode=record.acceptance_mode,
        acceptance_reason=record.acceptance_reason,
        acceptance_evidence_id=record.acceptance_evidence_id,
        result_summary=record.result_summary,
        completed_at=record.completed_at,
        closed_at=record.closed_at,
        version=record.version,
        checklist=[ChecklistItemView.model_validate(item) for item in checklist],
        evidence_count=evidence_count,
        **work_order_skill_fields(session, record),
        **work_order_offer_fields(session, record, utc_now()),
    )


@router.get("/maintenance/buildings", response_model=list[ServiceRequestFormBuilding])
def list_maintenance_buildings(
    request: Request,
    current_user: UserContext = Depends(get_current_user_context),
):
    current_user.assert_role("technical_lead", "director")
    active_site_id = current_user.assert_active_site()
    site_wide = any(
        grant.role == "director" and grant.building_id is None
        for grant in current_user.role_grants
    )
    building_ids = {
        grant.building_id for grant in current_user.role_grants
        if grant.role in {"technical_lead", "director"} and grant.building_id is not None
    }
    with request.app.state.database.get_session() as session:
        conditions = [Building.site_id == active_site_id]
        if not site_wide:
            conditions.append(Building.id.in_(building_ids))
        buildings = session.execute(
            select(Building.id, Building.code, Building.name)
            .where(*conditions)
            .order_by(Building.code, Building.id)
        ).all()
        return [ServiceRequestFormBuilding(id=row.id, code=row.code, name=row.name) for row in buildings]


@router.get("/ai/maintenance/risk-insights", response_model=MaintenanceRiskView)
def maintenance_risk_insights(
    building_id: UUID, request: Request, response: Response,
    page: int = Query(default=1, ge=1, le=10000), page_size: int = Query(default=20, ge=1, le=50),
    current_user: UserContext = Depends(get_current_user_context),
):
    current_user.assert_role(*RISK_ROLES)
    settings = request.app.state.settings
    as_of = utc_now()
    minimum = settings.ai_maintenance_repeat_min_incidents
    with request.app.state.database.get_session() as session:
        session.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
        building_scope(session, current_user, building_id, RISK_ROLES)
        response.headers["Cache-Control"] = "private, no-store"
        if not settings.ai_predictive_maint_enabled:
            return MaintenanceRiskView(
                enabled=False, as_of=as_of, minimum_incidents=minimum, page=page, page_size=page_size,
            )
        return building_risks(session, current_user, building_id, as_of, minimum, page, page_size)


@router.get("/ai/maintenance/risk-insights/{asset_id}/incidents", response_model=MaintenanceIncidentsView)
def maintenance_risk_incidents(
    asset_id: UUID, request: Request, response: Response,
    page: int = Query(default=1, ge=1, le=10000), page_size: int = Query(default=20, ge=1, le=50),
    current_user: UserContext = Depends(get_current_user_context),
):
    current_user.assert_role(*RISK_ROLES)
    as_of = utc_now()
    with request.app.state.database.get_session() as session:
        session.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
        asset = _scoped_asset(session, current_user, asset_id)
        current_user.assert_building_role(asset.building_id, *RISK_ROLES)
        response.headers["Cache-Control"] = "private, no-store"
        if not request.app.state.settings.ai_predictive_maint_enabled:
            return MaintenanceIncidentsView(status="DISABLED", as_of=as_of, page=page, page_size=page_size)
        return asset_incidents(session, current_user, asset, as_of, page, page_size)


@router.get("/maintenance/assigned-work-orders", response_model=list[WorkOrderView])
def list_assigned_maintenance_work_orders(
    request: Request,
    current_user: UserContext = Depends(get_current_user_context),
):
    current_user.assert_role("technician")
    with request.app.state.database.get_session() as session:
        work_orders = session.scalars(select(WorkOrder).where(
            *current_user.scope_conditions(WorkOrder),
            WorkOrder.assigned_to_id == current_user.account_id,
            WorkOrder.maintenance_occurrence_id.is_not(None),
        ).order_by(WorkOrder.status, WorkOrder.created_at, WorkOrder.id)).all()
        return [_maintenance_work_order_view(session, work_order) for work_order in work_orders]


@router.get("/maintenance/assets", response_model=list[AssetView])
def list_maintenance_assets(
    request: Request,
    building_id: UUID = Query(...),
    current_user: UserContext = Depends(get_current_user_context),
):
    current_user.assert_building_role(building_id, "technical_lead", "director")
    with request.app.state.database.get_session() as session:
        assets = session.scalars(select(Asset).where(
            *current_user.scope_conditions(Asset),
            Asset.building_id == building_id,
        ).order_by(Asset.code, Asset.id)).all()
        return [AssetView.model_validate(asset) for asset in assets]


@router.get("/maintenance/assets/{asset_id}/plans", response_model=list[MaintenancePlanView])
def list_asset_maintenance_plans(
    request: Request,
    asset_id: UUID,
    current_user: UserContext = Depends(get_current_user_context),
):
    with request.app.state.database.get_session() as session:
        asset = _scoped_asset(session, current_user, asset_id)
        current_user.assert_building_role(asset.building_id, "technical_lead", "director")
        plans = session.scalars(select(MaintenancePlan).where(
            *current_user.scope_conditions(MaintenancePlan),
            MaintenancePlan.asset_id == asset.id,
        ).order_by(MaintenancePlan.code, MaintenancePlan.id)).all()
        return [MaintenancePlanView.model_validate(plan) for plan in plans]


@router.get("/maintenance/occurrences", response_model=MaintenanceOccurrenceListResponse)
def list_maintenance_occurrences(
    request: Request,
    building_id: UUID = Query(...),
    current_user: UserContext = Depends(get_current_user_context),
):
    current_user.assert_building_role(building_id, "technical_lead", "director")
    with request.app.state.database.get_session() as session:
        records = session.execute(
            select(MaintenanceOccurrence, MaintenancePlan.asset_id, WorkOrder.id)
            .join(MaintenancePlan, MaintenancePlan.id == MaintenanceOccurrence.plan_id)
            .outerjoin(WorkOrder, WorkOrder.maintenance_occurrence_id == MaintenanceOccurrence.id)
            .where(
                *current_user.scope_conditions(MaintenanceOccurrence),
                MaintenanceOccurrence.building_id == building_id,
            )
            .order_by(MaintenanceOccurrence.due_at.desc(), MaintenanceOccurrence.id)
        ).all()
        return MaintenanceOccurrenceListResponse(items=[
            MaintenanceOccurrenceListItem(
                id=occurrence.id,
                asset_id=asset_id,
                plan_id=occurrence.plan_id,
                due_at=occurrence.due_at,
                status=occurrence.status,
                defer_until=occurrence.defer_until,
                defer_reason=occurrence.defer_reason,
                completed_at=occurrence.completed_at,
                work_order_id=work_order_id,
                version=occurrence.version,
            )
            for occurrence, asset_id, work_order_id in records
        ])


@router.get("/maintenance/occurrences/{occurrence_id}")
def get_maintenance_occurrence(
    occurrence_id: UUID,
    request: Request,
    current_user: UserContext = Depends(get_current_user_context),
):
    current_user.assert_role("technical_lead", "director")
    with request.app.state.database.get_session() as session:
        row = session.execute(
            select(MaintenanceOccurrence, MaintenancePlan.asset_id, MaintenancePlan.code, MaintenancePlan.title, WorkOrder.id)
            .join(MaintenancePlan, MaintenancePlan.id == MaintenanceOccurrence.plan_id)
            .outerjoin(WorkOrder, WorkOrder.maintenance_occurrence_id == MaintenanceOccurrence.id)
            .where(
                MaintenanceOccurrence.id == occurrence_id,
                *current_user.scope_conditions(MaintenanceOccurrence),
            )
        ).first()
        if row is None:
            raise scope_not_found()
        occurrence, asset_id, plan_code, plan_title, work_order_id = row
        current_user.assert_building_role(occurrence.building_id, "technical_lead", "director")
        return {
            "id": occurrence.id,
            "building_id": occurrence.building_id,
            "asset_id": asset_id,
            "plan_id": occurrence.plan_id,
            "plan_code": plan_code,
            "plan_title": plan_title,
            "due_at": occurrence.due_at,
            "status": occurrence.status,
            "defer_until": occurrence.defer_until,
            "defer_reason": occurrence.defer_reason,
            "completed_at": occurrence.completed_at,
            "work_order_id": work_order_id,
            "version": occurrence.version,
        }


@router.post("/assets", response_model=AssetView, status_code=201)
def create_asset(
    request: Request,
    body: AssetCreate,
    current_user: UserContext = Depends(get_current_user_context),
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
):
    current_user.assert_building_role(body.building_id, "technical_lead")
    payload = body.model_dump(mode="json")
    with request.app.state.database.get_session() as session:
        replay = idempotency_replay(session, current_user, operation="asset.create",
                                    key=idempotency_key, payload=payload)
        if replay:
            return AssetView.model_validate(_scoped_asset(session, current_user, replay.resource_id))
        if body.unit_id is not None and session.scalar(select(Unit.id).where(
            Unit.id == body.unit_id, Unit.building_id == body.building_id,
        )) is None:
            raise scope_not_found()
        asset = Asset(
            tenant_id=current_user.tenant_id,
            site_id=current_user.assert_active_site(),
            building_id=body.building_id,
            unit_id=body.unit_id,
            code=next_code(session, current_user.assert_active_site(), 'AST-' + body.code),
            name=body.name.strip(),
            description=body.description.strip(),
            status="ACTIVE",
            created_by_id=current_user.account_id,
            updated_by_id=current_user.account_id,
        )
        session.add(asset)
        session.flush()
        audit(session, current_user, request, event_type="AssetCreated", action="create",
              resource_type="Asset", resource_id=asset.id, building_id=asset.building_id,
              after={"code": asset.code, "status": asset.status})
        remember_idempotency(session, current_user, operation="asset.create",
                             key=idempotency_key, payload=payload,
                             resource_type="Asset", resource_id=asset.id, response_status=201)
        session.commit()
        return AssetView.model_validate(asset)


@router.get("/assets/{asset_id}", response_model=AssetView)
def get_asset(request: Request, asset_id: UUID,
              current_user: UserContext = Depends(get_current_user_context)):
    with request.app.state.database.get_session() as session:
        asset = _scoped_asset(session, current_user, asset_id)
        current_user.assert_building_role(asset.building_id, "admin", "director", "technical_lead")
        return AssetView.model_validate(asset)


@router.get("/assets/{asset_id}/maintenance-history", response_model=MaintenanceHistoryListResponse)
def list_asset_maintenance_history(
    request: Request,
    asset_id: UUID,
    current_user: UserContext = Depends(get_current_user_context),
):
    """Read-only, scoped proof of accepted maintenance work for an asset."""
    with request.app.state.database.get_session() as session:
        asset = _scoped_asset(session, current_user, asset_id)
        current_user.assert_building_role(
            asset.building_id, "admin", "director", "technical_lead",
        )
        records = session.scalars(select(MaintenanceHistory).where(
            MaintenanceHistory.tenant_id == current_user.tenant_id,
            MaintenanceHistory.site_id == current_user.assert_active_site(),
            MaintenanceHistory.asset_id == asset.id,
        ).order_by(MaintenanceHistory.completed_at.desc(), MaintenanceHistory.id.desc())).all()
        return MaintenanceHistoryListResponse(
            items=[MaintenanceHistoryView.model_validate(record) for record in records],
        )


@router.post("/maintenance-plans", response_model=MaintenancePlanView, status_code=201)
def create_maintenance_plan(
    request: Request,
    body: MaintenancePlanCreate,
    current_user: UserContext = Depends(get_current_user_context),
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
):
    current_user.assert_role("technical_lead")
    payload = body.model_dump(mode="json")
    with request.app.state.database.get_session() as session:
        replay = idempotency_replay(session, current_user, operation="maintenance-plan.create",
                                    key=idempotency_key, payload=payload)
        if replay:
            return MaintenancePlanView.model_validate(_scoped_plan(session, current_user, replay.resource_id))
        asset = _scoped_asset(session, current_user, body.asset_id)
        current_user.assert_building_role(asset.building_id, "technical_lead")
        if asset.status != 'ACTIVE':
            raise AppError('ERR-ASSET-INACTIVE', 'Chỉ lập kế hoạch cho tài sản đang hoạt động.', 409)
        plan = MaintenancePlan(
            tenant_id=asset.tenant_id,
            site_id=asset.site_id,
            building_id=asset.building_id,
            asset_id=asset.id,
            code=body.code,
            title=body.title.strip(),
            interval_days=body.interval_days,
            next_due_at=body.next_due_at.astimezone(UTC),
            checklist_template=[item.model_dump() for item in body.checklist],
            evidence_required=body.evidence_required,
            is_active=True,
            created_by_id=current_user.account_id,
            updated_by_id=current_user.account_id,
        )
        session.add(plan)
        session.flush()
        audit(session, current_user, request, event_type="MaintenancePlanCreated", action="create",
              resource_type="MaintenancePlan", resource_id=plan.id, building_id=plan.building_id,
              after={"code": plan.code, "next_due_at": plan.next_due_at.isoformat()})
        remember_idempotency(session, current_user, operation="maintenance-plan.create",
                             key=idempotency_key, payload=payload,
                             resource_type="MaintenancePlan", resource_id=plan.id, response_status=201)
        session.commit()
        return MaintenancePlanView.model_validate(plan)


@router.get("/maintenance-plans/{plan_id}", response_model=MaintenancePlanView)
def get_maintenance_plan(request: Request, plan_id: UUID,
                         current_user: UserContext = Depends(get_current_user_context)):
    with request.app.state.database.get_session() as session:
        plan = _scoped_plan(session, current_user, plan_id)
        current_user.assert_building_role(plan.building_id, "admin", "director", "technical_lead")
        return MaintenancePlanView.model_validate(plan)


def dispatch_maintenance_plan(session, current_user, request, plan, as_of):
    plan = session.scalar(select(MaintenancePlan).where(MaintenancePlan.id == plan.id).with_for_update().execution_options(populate_existing=True))
    if not plan.is_active or plan.next_due_at > as_of: return None
    asset = _scoped_asset(session, current_user, plan.asset_id)
    if asset.status != 'ACTIVE':
        return None
    occurrence_id = uuid4()
    inserted_occurrence_id = session.scalar(pg_insert(MaintenanceOccurrence).values(
        id=occurrence_id,
        tenant_id=plan.tenant_id,
        site_id=plan.site_id,
        building_id=plan.building_id,
        plan_id=plan.id,
        due_at=plan.next_due_at,
        status="DUE",
        created_by_id=current_user.account_id,
        updated_by_id=current_user.account_id,
        version=1,
    ).on_conflict_do_nothing(constraint="uq_maintenance_occurrences_plan_due").returning(
        MaintenanceOccurrence.id,
    ))
    replayed = inserted_occurrence_id is None
    occurrence = session.scalar(select(MaintenanceOccurrence).where(
        MaintenanceOccurrence.plan_id == plan.id,
        MaintenanceOccurrence.due_at == plan.next_due_at,
    ).with_for_update())
    if (occurrence.status == "DEFERRED" and occurrence.defer_until
            and occurrence.defer_until > as_of.astimezone(UTC)):
        existing_work_order_id = session.scalar(select(WorkOrder.id).where(
            WorkOrder.maintenance_occurrence_id == occurrence.id,
        ))
        return SchedulerOccurrenceView(
            occurrence_id=occurrence.id,
            work_order_id=existing_work_order_id,
            plan_id=plan.id,
            due_at=occurrence.due_at,
            replayed=True,
        )
    work_order_id = uuid4()
    inserted_work_order_id = session.scalar(pg_insert(WorkOrder).values(
        id=work_order_id,
        tenant_id=plan.tenant_id,
        site_id=plan.site_id,
        building_id=plan.building_id,
        service_request_id=None,
        maintenance_occurrence_id=occurrence.id,
        code=next_code(session, plan.site_id, 'WO-' + utc_now().strftime('%Y%m')),
        asset_id=plan.asset_id,
        asset_snapshot={'code': asset.code, 'location': asset.location, 'building_id': str(asset.building_id), 'warranty_until': str(asset.warranty_until) if asset.warranty_until else None},
        title=plan.title,
        description=f"Bảo trì định kỳ cho kế hoạch {plan.code}",
        status="DRAFT",
        created_by_id=current_user.account_id,
        updated_by_id=current_user.account_id,
        version=1,
    ).on_conflict_do_nothing(constraint="uq_work_orders_maintenance_occurrence").returning(
        WorkOrder.id,
    ))
    if inserted_work_order_id:
        session.add_all(WorkOrderChecklistItem(
            work_order_id=inserted_work_order_id,
            position=position,
            label=item["label"],
            is_required=item.get("required", True),
        ) for position, item in enumerate(plan.checklist_template, 1))
        audit(session, current_user, request, event_type="MaintenanceOccurrenceDue", action="schedule",
              resource_type="MaintenanceOccurrence", resource_id=occurrence.id,
              building_id=plan.building_id,
              after={"due_at": occurrence.due_at.isoformat(),
                     "work_order_id": str(inserted_work_order_id)})
        emit(session, current_user, request, event_type="MaintenanceOccurrenceDue",
             resource_type="MaintenanceOccurrence", resource_id=occurrence.id,
             payload={"work_order_id": str(inserted_work_order_id)})
    else:
        work_order_id = session.scalar(select(WorkOrder.id).where(
            WorkOrder.maintenance_occurrence_id == occurrence.id,
        ))
    if inserted_work_order_id or occurrence.status in {"DUE", "DEFERRED"}:
        occurrence.status = "WO_CREATED"
        # Keep the approved date for dispatch, even when the scheduler runs with a future planning date.
        occurrence.defer_reason = None
        occurrence.updated_by_id = current_user.account_id
        occurrence.version += 1
    return SchedulerOccurrenceView(
        occurrence_id=occurrence.id,
        work_order_id=inserted_work_order_id or work_order_id,
        plan_id=plan.id,
        due_at=occurrence.due_at,
        replayed=replayed,
    )


@router.post("/maintenance/scheduler/run", response_model=SchedulerRunView)
def run_maintenance_scheduler(
    request: Request,
    body: SchedulerRun,
    current_user: UserContext = Depends(get_current_user_context),
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
):
    current_user.assert_role("admin", "director", "technical_lead")
    payload = body.model_dump(mode="json")
    with request.app.state.database.get_session() as session:
        replay = idempotency_replay(session, current_user, operation="maintenance-scheduler.run",
                                    key=idempotency_key, payload=payload)
        if replay and replay.response_body:
            return SchedulerRunView.model_validate(replay.response_body)
        plans = session.scalars(select(MaintenancePlan).where(
            *current_user.scope_conditions(MaintenancePlan),
            MaintenancePlan.is_active.is_(True),
            MaintenancePlan.next_due_at <= body.as_of.astimezone(UTC),
        ).order_by(MaintenancePlan.id)).all()
        items = []
        for plan in plans:
            if not current_user.matching_grants(frozenset({"admin", "director", "technical_lead"}), plan.building_id):
                continue
            item = dispatch_maintenance_plan(session, current_user, request, plan, body.as_of)
            if item is not None: items.append(item)
        response = SchedulerRunView(items=items)
        anchor = items[0].occurrence_id if items else current_user.assert_active_site()
        remember_idempotency(session, current_user, operation="maintenance-scheduler.run",
                             key=idempotency_key, payload=payload,
                             resource_type="MaintenanceOccurrence" if items else "Site",
                             resource_id=anchor, response_status=200,
                             response_body=response.model_dump(mode="json"))
        session.commit()
        return response


@router.post("/maintenance-occurrences/{occurrence_id}/defer", response_model=SchedulerOccurrenceView)
def defer_maintenance_occurrence(
    request: Request,
    occurrence_id: UUID,
    body: MaintenanceDefer,
    current_user: UserContext = Depends(get_current_user_context),
):
    current_user.assert_role("technical_lead")
    with request.app.state.database.get_session() as session:
        financial_lock(session, current_user)
        occurrence = session.scalar(select(MaintenanceOccurrence).where(
            MaintenanceOccurrence.id == occurrence_id,
            *current_user.scope_conditions(MaintenanceOccurrence),
        ).with_for_update())
        if occurrence is None:
            raise scope_not_found()
        current_user.assert_building_role(occurrence.building_id, "technical_lead")
        require_version(occurrence.version, body.expected_version)
        if occurrence.status not in {"DUE", "WO_CREATED"} or body.defer_until <= utc_now():
            raise AppError("ERR-MNT-DEFER", "Cần nhập lý do và thời điểm xử lý mới hợp lệ.", 409)
        work_order = session.scalar(select(WorkOrder).where(
            WorkOrder.maintenance_occurrence_id == occurrence.id,
        ).with_for_update())
        if work_order and work_order.status not in {"DRAFT", "CANCELLED"}:
            raise AppError("ERR-MNT-DEFER", "Công việc đã bắt đầu nên không thể hoãn lịch.", 409)
        occurrence.status = "DEFERRED"
        occurrence.defer_until = body.defer_until.astimezone(UTC)
        occurrence.defer_reason = body.reason.strip()
        occurrence.updated_by_id = current_user.account_id
        occurrence.version += 1
        audit(session, current_user, request, event_type="MaintenanceDeferred", action="defer",
              resource_type="MaintenanceOccurrence", resource_id=occurrence.id,
              building_id=occurrence.building_id,
              before={"status": "WO_CREATED" if work_order else "DUE"},
              after={"status": occurrence.status, "defer_until": occurrence.defer_until.isoformat()},
              reason=occurrence.defer_reason)
        session.commit()
        return SchedulerOccurrenceView(
            occurrence_id=occurrence.id,
            work_order_id=work_order.id if work_order else None,
            plan_id=occurrence.plan_id,
            due_at=occurrence.due_at,
            replayed=False,
        )
