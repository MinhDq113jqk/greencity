from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request
from sqlalchemy import select

from app.core.exceptions import AppError
from app.core.policy import UserContext, get_current_user_context, scope_not_found
from app.models.billing import AccountingPeriod
from app.models.building import Building
from app.models.utility_bill_alert import UtilityBillAlert, UtilityBillAlertSetting
from app.schemas.utility_bill_alert import UtilityBillAlertPolicy, UtilityBillAlertSettingInput
from app.services.financial_control import financial_record
from app.services.operational_control import building_scope
from app.services.r2 import require_version
from app.services.resident_portal import FINANCE, command, scope_values
from app.services.utility_bill_alerts import FINAL_PERIOD_STATES, active_alert_conditions, setting_for


router = APIRouter(prefix="/portal/finance/utility-bill-alerts", tags=["Utility bill alerts"])
EDIT_ROLES = ("admin", "director")


@router.get("/settings/{building_id}")
def read_setting(building_id: UUID, request: Request, context: UserContext = Depends(get_current_user_context)):
    with request.app.state.database.get_session() as session:
        building_scope(session, context, building_id, FINANCE)
        row = setting_for(session, context, building_id)
        return {
            "version": row.version if row is not None else 0,
            "policy": row.policy if row is not None else UtilityBillAlertPolicy().model_dump(),
            "can_edit": bool(context.matching_grants(frozenset(EDIT_ROLES), building_id)),
        }


@router.post("/settings/{building_id}")
def save_setting(building_id: UUID, body: UtilityBillAlertSettingInput, request: Request,
                 context: UserContext = Depends(get_current_user_context), key: str = Header(..., alias="Idempotency-Key")):
    def execute(session):
        building_scope(session, context, building_id, EDIT_ROLES)
        # Serialize first inserts as well as edits of this building's setting.
        session.scalar(select(Building.id).where(Building.id == building_id).with_for_update())
        row = setting_for(session, context, building_id)
        values = body.model_dump(exclude={"expected_version"})
        if row is None:
            if body.expected_version != 0:
                raise AppError("ERR-VERSION-CONFLICT", "Thiết lập đã thay đổi. Hãy tải lại trước khi lưu.", 409)
            row = UtilityBillAlertSetting(**scope_values(context, building_id=building_id), policy=values)
            session.add(row)
        else:
            require_version(row.version, body.expected_version)
            row.policy = values
            row.account_id = context.account_id
            row.version += 1
        return row, "finance"

    return command(request, context, key, "utility-bill-alert.setting.save",
                   {"building_id": str(building_id), **body.model_dump(mode="json")}, execute, roles=EDIT_ROLES)


def _alert_view(row):
    return {"id": row.id, "commodity": row.commodity, "created_at": row.created_at, **row.snapshot}


@router.get("")
def list_alerts(building_id: UUID, request: Request, limit: int = Query(default=30, ge=1, le=100),
                context: UserContext = Depends(get_current_user_context)):
    with request.app.state.database.get_session() as session:
        building_scope(session, context, building_id, FINANCE)
        rows = session.scalars(select(UtilityBillAlert).where(
            *context.scope_conditions(UtilityBillAlert), UtilityBillAlert.building_id == building_id,
            *active_alert_conditions(),
        ).order_by(UtilityBillAlert.created_at.desc(), UtilityBillAlert.id).limit(limit))
        return {"items": [_alert_view(row) for row in rows]}


@router.get("/{identifier}")
def read_alert(identifier: UUID, request: Request, context: UserContext = Depends(get_current_user_context)):
    with request.app.state.database.get_session() as session:
        row = financial_record(session, context, UtilityBillAlert, identifier, lock=False)
        period = session.get(AccountingPeriod, row.period_id)
        if row.snapshot.get("withdrawn") or period.status not in FINAL_PERIOD_STATES:
            raise scope_not_found()
        return _alert_view(row)
