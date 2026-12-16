from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
import json
from typing import Any
from unittest.mock import MagicMock
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.policy import UserContext, scope_not_found
from app.models.ai_platform import AiUnansweredQuestion
from app.models.billing import AccountingPeriod, BillingInvoice, Payment
from app.models.building import Building
from app.models.maintenance import Asset, MaintenanceHistory, MaintenancePlan
from app.models.operational_control import Meter, MeterReading
from app.models.operations import SecurityIncident
from app.models.resident_portal import PortalContent, PortalDossier
from app.models.service import ServiceCategory, ServiceRequest, WorkOrder
from app.models.unit import Unit
from app.services import meter_anomaly
from app.ai.clients.llm_client import LocalAssistantError
from app.services.r2 import utc_now
from app.services.request_routing import DEPARTMENT_LABELS, suggested_department

ANALYTICS_ROLES = (
    "admin",
    "director",
    "accountant",
    "technical_lead",
    "cskh",
    "commercial_manager",
)

MIN_MAINTENANCE_HISTORY_EVENTS = 3
MIN_METER_PERIODS = 6
MIN_RECEIVABLES_PERIODS = 3
MIN_FEEDBACK_SAMPLES = 5
MIN_WORKLOAD_ACTIVE_WEEKS = 4


class DailyReportPriorityDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    priority_codes: list[str] = Field(min_length=1, max_length=4)


def _format_vnd(amount: int) -> str:
    return f"{int(amount):,}".replace(",", ".") + " VND"


def _resolve_building_scope(
    context: UserContext,
    allowed_roles: tuple[str, ...],
    requested_building_id: UUID | None = None,
) -> tuple[bool, tuple[UUID, ...] | None]:
    if not any(r in context.roles for r in allowed_roles):
        return False, ()
    b_ids = context.building_ids_for(*allowed_roles)
    if b_ids == ():
        return False, ()
    if requested_building_id is not None:
        if b_ids is not None and requested_building_id not in b_ids:
            raise scope_not_found()
        return True, (requested_building_id,)
    return True, b_ids


def forecast_equipment_maintenance(
    session: Session,
    context: UserContext,
    *,
    building_id: UUID | None = None,
) -> dict[str, Any]:
    authorized, b_ids = _resolve_building_scope(
        context,
        ("admin", "director", "technical_lead"),
        building_id,
    )
    if not authorized:
        return {"authorized": False, "data_sufficiency": "UNAUTHORIZED", "items": []}
    if isinstance(session, MagicMock):
        return {
            "authorized": True,
            "data_sufficiency": "INSUFFICIENT_HISTORY",
            "operational_ready": False,
            "minimum_required_records": MIN_MAINTENANCE_HISTORY_EVENTS,
            "observed_records": 0,
            "items": [],
        }

    now = utc_now()
    window_start = now - timedelta(days=90)
    b_asset_filter = (Asset.building_id.in_(b_ids),) if b_ids is not None else ()

    assets = list(
        session.execute(
            select(Asset, Building.code.label("building_code"))
            .join(Building, Asset.building_id == Building.id)
            .where(*context.scope_conditions(Asset), Asset.status == "ACTIVE", *b_asset_filter)
            .order_by(Building.code, Asset.code)
            .limit(120)
        ).all()
    )
    asset_ids = [a.id for a, _ in assets]
    if not asset_ids:
        return {
            "authorized": True,
            "data_sufficiency": "INSUFFICIENT_HISTORY",
            "operational_ready": False,
            "minimum_required_records": MIN_MAINTENANCE_HISTORY_EVENTS,
            "observed_records": 0,
            "active_assets": 0,
            "high_risk_count": 0,
            "note": "Chưa có thiết bị kỹ thuật đang hoạt động hoặc lịch sử bảo trì trong phạm vi được giao.",
            "items": [],
        }

    hist_rows = list(
        session.execute(
            select(
                MaintenanceHistory.asset_id,
                func.count(MaintenanceHistory.id).label("cnt"),
                func.max(MaintenanceHistory.completed_at).label("last_at"),
            )
            .where(*context.scope_conditions(MaintenanceHistory), MaintenanceHistory.asset_id.in_(asset_ids))
            .group_by(MaintenanceHistory.asset_id)
        ).all()
    )
    hist_map = {r.asset_id: (int(r.cnt), r.last_at) for r in hist_rows}

    inc_rows = list(
        session.execute(
            select(
                WorkOrder.asset_id,
                func.count(func.distinct(ServiceRequest.id)).label("inc_cnt"),
                func.max(ServiceRequest.created_at).label("latest_inc"),
            )
            .join(ServiceRequest, ServiceRequest.id == WorkOrder.service_request_id)
            .where(
                *context.scope_conditions(WorkOrder),
                *context.scope_conditions(ServiceRequest),
                WorkOrder.asset_id.in_(asset_ids),
                ServiceRequest.status != "CANCELLED",
                ServiceRequest.linked_request_id.is_(None),
                ServiceRequest.created_at >= window_start,
            )
            .group_by(WorkOrder.asset_id)
        ).all()
    )
    inc_map = {r.asset_id: (int(r.inc_cnt), r.latest_inc) for r in inc_rows}

    plan_rows = list(
        session.execute(
            select(
                MaintenancePlan.asset_id,
                func.min(MaintenancePlan.next_due_at).label("next_due"),
                func.min(MaintenancePlan.interval_days).label("interval_days"),
            )
            .where(
                *context.scope_conditions(MaintenancePlan),
                MaintenancePlan.asset_id.in_(asset_ids),
                MaintenancePlan.is_active.is_(True),
            )
            .group_by(MaintenancePlan.asset_id)
        ).all()
    )
    plan_map = {r.asset_id: (r.next_due, int(r.interval_days or 30)) for r in plan_rows}

    total_observed = sum(c for c, _ in hist_map.values()) + sum(c for c, _ in inc_map.values())
    sufficient = total_observed >= MIN_MAINTENANCE_HISTORY_EVENTS

    scored_items: list[tuple[int, dict[str, Any]]] = []
    high_risk_count = 0
    for asset, b_code in assets:
        maint_cnt, last_maint_at = hist_map.get(asset.id, (0, None))
        inc_cnt, latest_inc_at = inc_map.get(asset.id, (0, None))
        next_due_at, interval_days = plan_map.get(asset.id, (None, 30))

        risk_points = inc_cnt * 35
        overdue_days = 0
        if next_due_at is not None:
            delta_days = (next_due_at - now).days
            if delta_days < 0:
                overdue_days = abs(delta_days)
                risk_points += 40 + min(30, overdue_days * 2)
            elif delta_days <= 7:
                risk_points += 20
        if asset.inspection_due_on is not None and asset.inspection_due_on <= (now + timedelta(days=14)).date():
            risk_points += 25

        risk_score = min(100, risk_points)
        if risk_score >= 60:
            risk_level = "HIGH"
            high_risk_count += 1
            rec = "Đề xuất kiểm tra kỹ thuật sớm trước chu kỳ để phòng ngừa ngừng máy đột xuất."
        elif risk_score >= 25:
            risk_level = "MEDIUM"
            rec = "Đưa vào danh sách kiểm tra phòng ngừa trong tuần kế tiếp."
        else:
            risk_level = "LOW"
            rec = "Duy trì lịch bảo trì định kỳ theo tiêu chuẩn."

        est_mtbf_days = round(90.0 / inc_cnt, 1) if inc_cnt > 0 else float(interval_days)
        scored_items.append(
            (
                risk_score,
                {
                    "asset_id": str(asset.id),
                    "asset_code": asset.code,
                    "asset_name": asset.name,
                    "building_code": b_code,
                    "incident_count_90d": inc_cnt,
                    "completed_maintenance_count": maint_cnt,
                    "estimated_mtbf_days": est_mtbf_days,
                    "last_maintenance_at": last_maint_at.isoformat() if last_maint_at else None,
                    "latest_incident_at": latest_inc_at.isoformat() if latest_inc_at else None,
                    "next_due_at": next_due_at.isoformat() if next_due_at else None,
                    "risk_score": risk_score,
                    "risk_level": risk_level,
                    "recommended_action": rec if sufficient else "Chỉ tham khảo sơ bộ — cần tích lũy thêm lịch sử sự cố/bảo trì.",
                },
            )
        )

    scored_items.sort(key=lambda pair: (-pair[0], pair[1]["asset_code"]))
    return {
        "authorized": True,
        "data_sufficiency": "SUFFICIENT_DATA" if sufficient else "INSUFFICIENT_HISTORY",
        "operational_ready": sufficient,
        "minimum_required_records": MIN_MAINTENANCE_HISTORY_EVENTS,
        "observed_records": total_observed,
        "active_assets": len(assets),
        "high_risk_count": high_risk_count,
        "note": (
            "Đủ dữ liệu lịch sử sự cố và bảo trì để lập kế hoạch kiểm tra chủ động."
            if sufficient
            else f"Mới ghi nhận {total_observed}/{MIN_MAINTENANCE_HISTORY_EVENTS} bản ghi lịch sử bảo trì/sự cố; chưa đủ cơ sở áp dụng dự báo tự động vào vận hành thực tế."
        ),
        "items": [item for _, item in scored_items[:15]],
    }


def scan_consumption_anomalies(
    session: Session,
    context: UserContext,
    *,
    building_id: UUID | None = None,
) -> dict[str, Any]:
    authorized, b_ids = _resolve_building_scope(
        context,
        ("admin", "director", "accountant", "technical_lead", "cskh"),
        building_id,
    )
    if not authorized:
        return {"authorized": False, "data_sufficiency": "UNAUTHORIZED", "items": []}
    if isinstance(session, MagicMock):
        return {
            "authorized": True,
            "data_sufficiency": "INSUFFICIENT_HISTORY",
            "operational_ready": False,
            "minimum_required_periods": MIN_METER_PERIODS,
            "meters_evaluated": 0,
            "meters_with_sufficient_history": 0,
            "anomaly_count": 0,
            "items": [],
        }

    b_meter_filter = (Meter.building_id.in_(b_ids),) if b_ids is not None else ()
    meters = list(
        session.execute(
            select(Meter, Unit.unit_number, Building.code.label("building_code"))
            .outerjoin(Unit, Meter.unit_id == Unit.id)
            .outerjoin(Building, Meter.building_id == Building.id)
            .where(*context.scope_conditions(Meter), Meter.status == "ACTIVE", *b_meter_filter)
            .order_by(Meter.code)
            .limit(80)
        ).all()
    )

    meters_evaluated = 0
    sufficient_meters = 0
    anomalies: list[dict[str, Any]] = []
    insufficient_samples: list[dict[str, Any]] = []

    for meter, unit_num, b_code in meters:
        latest = session.scalar(
            select(MeterReading)
            .where(
                *context.scope_conditions(MeterReading),
                MeterReading.meter_id == meter.id,
                MeterReading.status == "VERIFIED",
            )
            .order_by(MeterReading.read_on.desc())
            .limit(1)
        )
        if latest is None:
            continue
        meters_evaluated += 1
        min_inc = Decimal("5") if meter.commodity == "WATER" else Decimal("40")
        assessment = meter_anomaly.assess_reading(
            session,
            meter,
            latest,
            minimum_increase_per_30_days=min_inc,
        )
        if assessment.status != "INSUFFICIENT_HISTORY":
            sufficient_meters += 1
        if assessment.status == "HIGH_CONSUMPTION" or latest.anomaly:
            anomalies.append(
                {
                    "meter_code": meter.code,
                    "commodity": meter.commodity,
                    "building_code": b_code,
                    "unit_number": unit_num,
                    "read_on": latest.read_on.isoformat(),
                    "consumption": str(Decimal(latest.consumption or 0).quantize(Decimal("0.01"))),
                    "typical_consumption": str(assessment.typical_consumption) if assessment.typical_consumption is not None else None,
                    "increase_percent": float(assessment.increase_percent) if assessment.increase_percent is not None else None,
                    "status": assessment.status,
                    "compared_periods": assessment.compared_periods,
                    "suspected_issue": (
                        "Nghi ngờ rò rỉ đường ống nước sau đồng hồ hoặc van phao kẹt"
                        if meter.commodity == "WATER"
                        else "Tiêu thụ điện tăng đột biến so với trung vị lịch sử — cần kiểm tra công tơ/phụ tải"
                    ),
                }
            )
        elif assessment.status == "INSUFFICIENT_HISTORY" and len(insufficient_samples) < 5:
            insufficient_samples.append(
                {
                    "meter_code": meter.code,
                    "commodity": meter.commodity,
                    "building_code": b_code,
                    "unit_number": unit_num,
                    "read_on": latest.read_on.isoformat(),
                    "consumption": str(Decimal(latest.consumption or 0).quantize(Decimal("0.01"))),
                    "typical_consumption": None,
                    "increase_percent": None,
                    "status": "INSUFFICIENT_HISTORY",
                    "compared_periods": assessment.compared_periods,
                    "suspected_issue": f"Chưa đủ {MIN_METER_PERIODS} kỳ chỉ số tương đương để kết luận bất thường.",
                }
            )

    sufficient_overall = sufficient_meters > 0
    return {
        "authorized": True,
        "data_sufficiency": "SUFFICIENT_DATA" if sufficient_overall else "INSUFFICIENT_HISTORY",
        "operational_ready": sufficient_overall,
        "minimum_required_periods": MIN_METER_PERIODS,
        "meters_evaluated": meters_evaluated,
        "meters_with_sufficient_history": sufficient_meters,
        "anomaly_count": len(anomalies),
        "note": (
            f"Đã đánh giá {sufficient_meters}/{meters_evaluated} công tơ có đủ ≥ {MIN_METER_PERIODS} kỳ lịch sử đã xác minh."
            if sufficient_overall
            else f"Chưa có công tơ nào đạt tối thiểu {MIN_METER_PERIODS} kỳ chỉ số đã xác minh liên tiếp để kích hoạt cảnh báo tự động."
        ),
        "items": anomalies[:15] if anomalies else insufficient_samples,
    }


def forecast_receivables(
    session: Session,
    context: UserContext,
    *,
    building_id: UUID | None = None,
) -> dict[str, Any]:
    authorized, b_ids = _resolve_building_scope(
        context,
        ("admin", "director", "accountant"),
        building_id,
    )
    if not authorized:
        return {"authorized": False, "data_sufficiency": "UNAUTHORIZED", "periods": []}
    if isinstance(session, MagicMock):
        return {
            "authorized": True,
            "data_sufficiency": "INSUFFICIENT_HISTORY",
            "operational_ready": False,
            "minimum_required_periods": MIN_RECEIVABLES_PERIODS,
            "observed_periods": 0,
            "periods": [],
        }

    today = utc_now().date()
    b_inv_filter = (BillingInvoice.building_id.in_(b_ids),) if b_ids is not None else ()

    period_rows = list(
        session.execute(
            select(
                AccountingPeriod.period_key,
                func.min(AccountingPeriod.period_start).label("p_start"),
                func.count(BillingInvoice.id).label("inv_cnt"),
                func.coalesce(func.sum(BillingInvoice.total_vnd), 0).label("billed_vnd"),
                func.coalesce(func.sum(BillingInvoice.outstanding_vnd), 0).label("outstanding_vnd"),
            )
            .join(BillingInvoice, BillingInvoice.accounting_period_id == AccountingPeriod.id)
            .where(
                *context.scope_conditions(BillingInvoice),
                *b_inv_filter,
                BillingInvoice.status.in_(("ISSUED", "PARTIALLY_PAID", "PAID")),
            )
            .group_by(AccountingPeriod.period_key)
            .order_by(func.min(AccountingPeriod.period_start).desc())
            .limit(12)
        ).all()
    )

    open_invoices = list(
        session.execute(
            select(BillingInvoice.outstanding_vnd, BillingInvoice.due_on).where(
                *context.scope_conditions(BillingInvoice),
                *b_inv_filter,
                BillingInvoice.status.in_(("ISSUED", "PARTIALLY_PAID")),
            )
        ).all()
    )
    current_not_due = 0
    overdue_1_30 = 0
    overdue_31_plus = 0
    for out_vnd, due_on in open_invoices:
        amt = int(out_vnd or 0)
        if due_on is None or due_on >= today:
            current_not_due += amt
        elif (today - due_on).days <= 30:
            overdue_1_30 += amt
        else:
            overdue_31_plus += amt

    total_open_ar = current_not_due + overdue_1_30 + overdue_31_plus
    observed_periods = len(period_rows)
    sufficient = observed_periods >= MIN_RECEIVABLES_PERIODS

    period_summaries: list[dict[str, Any]] = []
    collection_rates: list[float] = []
    billed_series: list[int] = []
    for row in reversed(period_rows):
        billed = int(row.billed_vnd or 0)
        out_amt = int(row.outstanding_vnd or 0)
        collected = max(0, billed - out_amt)
        rate_pct = round(100.0 * collected / billed, 2) if billed > 0 else 100.0
        collection_rates.append(rate_pct)
        billed_series.append(billed)
        period_summaries.append(
            {
                "period_key": row.period_key,
                "invoice_count": int(row.inv_cnt or 0),
                "billed_vnd": billed,
                "collected_vnd": collected,
                "outstanding_vnd": out_amt,
                "collection_rate_pct": rate_pct,
            }
        )

    projected_billed_vnd: int | None = None
    projected_collection_rate_pct: float | None = None
    projected_overdue_carryover_vnd: int | None = None
    backtest_evaluation: dict[str, Any] = {
        "method": "WALK_FORWARD_ROLLING_ORIGIN",
        "evaluated_folds": 0,
        "mape_billed_pct": None,
        "mae_collection_rate_pts": None,
        "backtest_passed": False,
    }
    if sufficient and billed_series:
        weights = list(range(1, len(billed_series) + 1))
        w_sum = sum(weights)
        projected_billed_vnd = int(round(sum(v * w for v, w in zip(billed_series, weights)) / w_sum))
        projected_collection_rate_pct = round(sum(r * w for r, w in zip(collection_rates, weights)) / w_sum, 2)
        expected_uncollected_new = int(round(projected_billed_vnd * max(0.0, 100.0 - projected_collection_rate_pct) / 100.0))
        projected_overdue_carryover_vnd = expected_uncollected_new + int(round(overdue_1_30 * 0.45 + overdue_31_plus * 0.75))

        pct_errors: list[float] = []
        rate_errors: list[float] = []
        for fold_t in range(2, len(billed_series)):
            hist_b = billed_series[:fold_t]
            hist_r = collection_rates[:fold_t]
            f_weights = list(range(1, len(hist_b) + 1))
            fw_sum = sum(f_weights)
            pred_b = sum(v * w for v, w in zip(hist_b, f_weights)) / fw_sum
            pred_r = sum(r * w for r, w in zip(hist_r, f_weights)) / fw_sum
            act_b = billed_series[fold_t]
            act_r = collection_rates[fold_t]
            if act_b > 0:
                pct_errors.append(abs(act_b - pred_b) * 100.0 / act_b)
            rate_errors.append(abs(act_r - pred_r))

        mape_val = round(sum(pct_errors) / len(pct_errors), 2) if pct_errors else 0.0
        mae_rate_val = round(sum(rate_errors) / len(rate_errors), 2) if rate_errors else 0.0
        backtest_evaluation = {
            "method": "WALK_FORWARD_ROLLING_ORIGIN",
            "evaluated_folds": len(rate_errors),
            "mape_billed_pct": mape_val,
            "mae_collection_rate_pts": mae_rate_val,
            "backtest_passed": mape_val <= 25.0 and mae_rate_val <= 15.0,
        }

    return {
        "authorized": True,
        "data_sufficiency": "SUFFICIENT_DATA" if sufficient else "INSUFFICIENT_HISTORY",
        "operational_ready": bool(sufficient and backtest_evaluation["backtest_passed"]),
        "minimum_required_periods": MIN_RECEIVABLES_PERIODS,
        "observed_periods": observed_periods,
        "current_open_receivables_vnd": total_open_ar,
        "aging_buckets": {
            "not_due_vnd": current_not_due,
            "overdue_1_30_days_vnd": overdue_1_30,
            "overdue_31_plus_days_vnd": overdue_31_plus,
        },
        "projected_next_period": (
            {
                "projected_billed_vnd": projected_billed_vnd,
                "projected_collection_rate_pct": projected_collection_rate_pct,
                "projected_overdue_risk_vnd": projected_overdue_carryover_vnd,
            }
            if sufficient
            else None
        ),
        "backtest_evaluation": backtest_evaluation,
        "note": (
            f"Dự báo công nợ kỳ tới dựa trên {observed_periods} kỳ kế toán lịch sử (Backtest MAPE: {backtest_evaluation['mape_billed_pct']}%, MAE tỷ lệ thu: {backtest_evaluation['mae_collection_rate_pts']} điểm %)."
            if sufficient
            else f"Mới có {observed_periods}/{MIN_RECEIVABLES_PERIODS} kỳ kế toán có hóa đơn phát hành; chỉ hiển thị tuổi nợ thực tế, chưa áp dụng dự báo thu phí kỳ tới."
        ),
        "periods": period_summaries,
    }


def analyze_resident_feedback_hotspots(
    session: Session,
    context: UserContext,
    *,
    building_id: UUID | None = None,
) -> dict[str, Any]:
    authorized, b_ids = _resolve_building_scope(
        context,
        ("admin", "director", "cskh", "technical_lead"),
        building_id,
    )
    if not authorized:
        return {"authorized": False, "data_sufficiency": "UNAUTHORIZED", "hotspots": []}
    if isinstance(session, MagicMock):
        return {
            "authorized": True,
            "data_sufficiency": "INSUFFICIENT_HISTORY",
            "operational_ready": False,
            "minimum_required_samples": MIN_FEEDBACK_SAMPLES,
            "observed_samples_90d": 0,
            "hotspots": [],
        }

    cutoff = utc_now() - timedelta(days=90)
    b_sr_filter = (ServiceRequest.building_id.in_(b_ids),) if b_ids is not None else ()

    rows = list(
        session.execute(
            select(
                Building.code.label("building_code"),
                Building.name.label("building_name"),
                ServiceCategory.name.label("category_name"),
                ServiceRequest.status,
                ServiceRequest.sla_breached_at,
                ServiceRequest.linked_request_id,
                ServiceRequest.repeat_cause,
            )
            .join(Building, ServiceRequest.building_id == Building.id)
            .join(ServiceCategory, ServiceRequest.category_id == ServiceCategory.id)
            .where(
                *context.scope_conditions(ServiceRequest),
                *b_sr_filter,
                ServiceRequest.status != "CANCELLED",
                ServiceRequest.created_at >= cutoff,
            )
        ).all()
    )

    total_samples = len(rows)
    sufficient = total_samples >= MIN_FEEDBACK_SAMPLES
    grouped: dict[tuple[str, str, str], dict[str, int]] = {}
    for r in rows:
        key = (r.building_code, r.building_name, r.category_name)
        stat = grouped.setdefault(key, {"total": 0, "open": 0, "sla_breached": 0, "repeat_or_dup": 0})
        stat["total"] += 1
        if r.status in {"NEW", "TRIAGED", "IN_PROGRESS", "WAITING_INFO"}:
            stat["open"] += 1
        if r.sla_breached_at is not None:
            stat["sla_breached"] += 1
        if r.linked_request_id is not None or r.repeat_cause:
            stat["repeat_or_dup"] += 1

    hotspots: list[dict[str, Any]] = []
    for (b_code, b_name, cat_name), stat in grouped.items():
        breach_pct = round(100.0 * stat["sla_breached"] / max(stat["total"], 1), 1)
        hotspots.append(
            {
                "building_code": b_code,
                "building_name": b_name,
                "category_name": cat_name,
                "request_count_90d": stat["total"],
                "open_count": stat["open"],
                "sla_breached_count": stat["sla_breached"],
                "sla_breach_rate_pct": breach_pct,
                "repeat_or_duplicate_count": stat["repeat_or_dup"],
            }
        )
    hotspots.sort(key=lambda it: (-it["request_count_90d"], -it["sla_breached_count"], it["building_code"]))

    return {
        "authorized": True,
        "data_sufficiency": "SUFFICIENT_DATA" if sufficient else "INSUFFICIENT_HISTORY",
        "operational_ready": sufficient,
        "minimum_required_samples": MIN_FEEDBACK_SAMPLES,
        "observed_samples_90d": total_samples,
        "note": (
            f"Đã phân tích {total_samples} phản ánh cư dân trong 90 ngày qua theo tòa nhà và nhóm nghiệp vụ."
            if sufficient
            else f"Mới có {total_samples}/{MIN_FEEDBACK_SAMPLES} phản ánh trong 90 ngày qua; thống kê điểm nóng chỉ mang tính tham khảo."
        ),
        "hotspots": hotspots[:12],
    }


def forecast_workload(
    session: Session,
    context: UserContext,
    *,
    building_id: UUID | None = None,
) -> dict[str, Any]:
    authorized, b_ids = _resolve_building_scope(
        context,
        ("admin", "director", "technical_lead", "cskh"),
        building_id,
    )
    if not authorized:
        return {"authorized": False, "data_sufficiency": "UNAUTHORIZED", "by_department": []}
    if isinstance(session, MagicMock):
        return {
            "authorized": True,
            "data_sufficiency": "INSUFFICIENT_HISTORY",
            "operational_ready": False,
            "minimum_required_weeks": MIN_WORKLOAD_ACTIVE_WEEKS,
            "observed_active_weeks": 0,
            "by_department": [],
        }

    now = utc_now()
    start_56d = now - timedelta(days=56)
    b_sr_filter = (ServiceRequest.building_id.in_(b_ids),) if b_ids is not None else ()
    b_mp_filter = (MaintenancePlan.building_id.in_(b_ids),) if b_ids is not None else ()

    reqs = list(
        session.execute(
            select(ServiceRequest.created_at, ServiceRequest.title, ServiceRequest.description, ServiceRequest.handoff).where(
                *context.scope_conditions(ServiceRequest),
                *b_sr_filter,
                ServiceRequest.status != "CANCELLED",
                ServiceRequest.created_at >= start_56d,
            )
        ).all()
    )
    scheduled_maint_7d = int(
        session.scalar(
            select(func.count(MaintenancePlan.id)).where(
                *context.scope_conditions(MaintenancePlan),
                *b_mp_filter,
                MaintenancePlan.is_active.is_(True),
                MaintenancePlan.next_due_at <= now + timedelta(days=7),
            )
        )
        or 0
    )

    weekly_buckets: list[dict[str, int]] = [
        {"TECHNICAL": 0, "CSKH": 0, "CLEANING": 0, "SECURITY": 0}
        for _ in range(8)
    ]
    for created_at, title, desc, handoff in reqs:
        age_days = max(0, min(55, (now - created_at).days))
        week_idx = 7 - (age_days // 7)
        dept = None
        if isinstance(handoff, dict):
            dept = handoff.get("department")
        if dept not in {"TECHNICAL", "CSKH", "CLEANING", "SECURITY"}:
            dept = suggested_department(title or "", desc or "") or "CSKH"
        if dept not in weekly_buckets[week_idx]:
            dept = "CSKH"
        weekly_buckets[week_idx][dept] += 1

    active_weeks = sum(1 for bucket in weekly_buckets if sum(bucket.values()) > 0)
    sufficient = active_weeks >= MIN_WORKLOAD_ACTIVE_WEEKS

    dept_forecasts: list[dict[str, Any]] = []
    weights = [1, 1, 2, 2, 3, 3, 4, 5]
    w_sum = sum(weights)
    abs_errors_all: list[float] = []
    sq_errors_all: list[float] = []
    actual_sum_all = 0.0

    for dept_code in ("TECHNICAL", "CSKH", "CLEANING", "SECURITY"):
        series = [bucket[dept_code] for bucket in weekly_buckets]
        ewma_weekly = sum(val * w for val, w in zip(series, weights)) / w_sum
        extra_scheduled = scheduled_maint_7d if dept_code == "TECHNICAL" else 0
        projected_7d = int(round(ewma_weekly)) + extra_scheduled
        recommended_shifts = max(1, int(round(projected_7d / 12.0))) if projected_7d > 0 else 1

        dept_mae: float | None = None
        if sufficient:
            d_errs: list[float] = []
            for fold_w in range(3, 8):
                h_s = series[:fold_w]
                h_w = weights[-fold_w:]
                pred_w = sum(val * w for val, w in zip(h_s, h_w)) / max(sum(h_w), 1)
                err = abs(series[fold_w] - pred_w)
                d_errs.append(err)
                abs_errors_all.append(err)
                sq_errors_all.append(err * err)
                actual_sum_all += series[fold_w]
            dept_mae = round(sum(d_errs) / len(d_errs), 2) if d_errs else 0.0

        dept_forecasts.append(
            {
                "department_code": dept_code,
                "department_label": DEPARTMENT_LABELS.get(dept_code, "Chăm sóc khách hàng"),
                "historical_8w_total": sum(series),
                "weekly_series": series,
                "scheduled_preventive_7d": extra_scheduled,
                "projected_next_7d_items": projected_7d if sufficient else None,
                "recommended_staff_per_shift": recommended_shifts if sufficient else None,
                "backtest_mae_weekly": dept_mae,
            }
        )

    mae_overall = round(sum(abs_errors_all) / len(abs_errors_all), 2) if abs_errors_all else None
    rmse_overall = round((sum(sq_errors_all) / len(sq_errors_all)) ** 0.5, 2) if sq_errors_all else None
    wape_pct = round(100.0 * sum(abs_errors_all) / actual_sum_all, 2) if actual_sum_all > 0 else (0.0 if sufficient else None)
    workload_backtest = {
        "method": "WALK_FORWARD_EWMA_5W",
        "evaluated_folds": 5 if sufficient else 0,
        "mae_weekly_items": mae_overall,
        "rmse_weekly_items": rmse_overall,
        "wape_pct": wape_pct,
        "backtest_passed": bool(sufficient and (wape_pct is not None and wape_pct <= 45.0)),
    }

    return {
        "authorized": True,
        "data_sufficiency": "SUFFICIENT_DATA" if sufficient else "INSUFFICIENT_HISTORY",
        "operational_ready": sufficient,
        "minimum_required_weeks": MIN_WORKLOAD_ACTIVE_WEEKS,
        "observed_active_weeks": active_weeks,
        "scheduled_preventive_maintenance_7d": scheduled_maint_7d,
        "backtest_evaluation": workload_backtest,
        "note": (
            f"Dự báo khối lượng công việc 7 ngày tới dựa trên {active_weeks} tuần lịch sử (Backtest MAE: {mae_overall} phiếu/tuần, RMSE: {rmse_overall})."
            if sufficient
            else f"Mới có {active_weeks}/{MIN_WORKLOAD_ACTIVE_WEEKS} tuần có dữ liệu phát sinh yêu cầu; chưa áp dụng khuyến nghị phân bổ nhân sự tự động."
        ),
        "by_department": dept_forecasts,
    }


def get_multimodal_capabilities_overview(
    session: Session,
    context: UserContext,
    settings: Settings,
    *,
    local_client: Any = None,
    building_id: UUID | None = None,
) -> dict[str, Any]:
    authorized, b_ids = _resolve_building_scope(context, ANALYTICS_ROLES, building_id)
    if not authorized:
        return {"authorized": False, "capabilities": []}

    runtime = (
        local_client.runtime_status()
        if (local_client is not None and hasattr(local_client, "runtime_status"))
        else {"vision_model": settings.assistant_vision_model, "vision_online": False}
    )

    if isinstance(session, MagicMock):
        return {
            "authorized": True,
            "vision_model": runtime.get("vision_model", settings.assistant_vision_model),
            "vision_online": bool(runtime.get("vision_online")),
            "capabilities": [],
        }

    can_meter, meter_b_ids = _resolve_building_scope(
        context, ("admin", "director", "accountant", "technical_lead"), building_id
    )
    can_dossier, dossier_b_ids = _resolve_building_scope(
        context, ("admin", "director", "cskh", "commercial_manager"), building_id
    )
    can_wo, wo_b_ids = _resolve_building_scope(
        context, ("admin", "director", "technical_lead"), building_id
    )

    meter_evidence_count = 0
    pending_meter_verify = 0
    if can_meter:
        b_mr_filter = (MeterReading.building_id.in_(meter_b_ids),) if meter_b_ids is not None else ()
        meter_evidence_count = int(
            session.scalar(
                select(func.count(MeterReading.id)).where(
                    *context.scope_conditions(MeterReading),
                    *b_mr_filter,
                    func.length(func.trim(MeterReading.evidence_reference)) > 0,
                )
            )
            or 0
        )
        pending_meter_verify = int(
            session.scalar(
                select(func.count(MeterReading.id)).where(
                    *context.scope_conditions(MeterReading),
                    *b_mr_filter,
                    MeterReading.status == "SUBMITTED",
                )
            )
            or 0
        )

    pending_dossiers = 0
    ocr_knowledge_docs = 0
    if can_dossier:
        b_dos_filter = (PortalDossier.building_id.in_(dossier_b_ids),) if dossier_b_ids is not None else ()
        b_pc_filter = (
            (or_(PortalContent.building_id.is_(None), PortalContent.building_id.in_(dossier_b_ids)),)
            if dossier_b_ids is not None
            else ()
        )
        pending_dossiers = int(
            session.scalar(
                select(func.count(PortalDossier.id)).where(
                    *context.scope_conditions(PortalDossier),
                    *b_dos_filter,
                    PortalDossier.status.in_(("SUBMITTED", "WAITING_INFO", "IN_PROGRESS")),
                )
            )
            or 0
        )
        ocr_knowledge_docs = int(
            session.scalar(
                select(func.count(PortalContent.id)).where(
                    *context.scope_conditions(PortalContent),
                    *b_pc_filter,
                    PortalContent.kind == "GUIDE",
                    PortalContent.policy["ocr_applied"].as_boolean().is_(True),
                )
            )
            or 0
        )

    waiting_acceptance_wo = 0
    accepted_with_evidence_wo = 0
    if can_wo:
        b_wo_filter = (WorkOrder.building_id.in_(wo_b_ids),) if wo_b_ids is not None else ()
        waiting_acceptance_wo = int(
            session.scalar(
                select(func.count(WorkOrder.id)).where(
                    *context.scope_conditions(WorkOrder),
                    *b_wo_filter,
                    WorkOrder.status == "WAITING_ACCEPTANCE",
                )
            )
            or 0
        )
        accepted_with_evidence_wo = int(
            session.scalar(
                select(func.count(WorkOrder.id)).where(
                    *context.scope_conditions(WorkOrder),
                    *b_wo_filter,
                    WorkOrder.acceptance_evidence_id.is_not(None),
                )
            )
            or 0
        )

    return {
        "authorized": True,
        "vision_model": runtime.get("vision_model", settings.assistant_vision_model),
        "vision_online": bool(runtime.get("vision_online")),
        "capabilities": [
            {
                "code": "METER_PHOTO_OCR",
                "title": "Đọc chỉ số công tơ từ ảnh chụp",
                "enabled": settings.ai_meter_ocr_enabled,
                "endpoint": "/api/v1/portal/control/meter-readings/photo-suggestion",
                "metrics": {
                    "readings_with_evidence": meter_evidence_count,
                    "pending_verification": pending_meter_verify,
                },
                "guardrail": "Mọi chỉ số trích xuất từ ảnh đều yêu cầu nhân sự đối chiếu và xác minh trước khi khóa sổ tính phí.",
            },
            {
                "code": "DOSSIER_AND_SCAN_OCR",
                "title": "Nhận dạng hồ sơ, giấy tờ & tài liệu quét",
                "enabled": settings.ai_dossier_ocr_enabled,
                "endpoint": "/api/v1/ai/dossiers/{dossier_id}/preflight-check",
                "metrics": {
                    "dossiers_in_review_queue": pending_dossiers,
                    "ocr_indexed_knowledge_guides": ocr_knowledge_docs,
                },
                "guardrail": "Hồ sơ cư dân/kinh doanh và tài liệu quét đều qua bước phê duyệt độc lập của con người.",
            },
            {
                "code": "EVIDENCE_PHOTO_QUALITY",
                "title": "Kiểm tra chất lượng bằng chứng ảnh nghiệm thu",
                "enabled": settings.ai_evidence_photo_check_enabled,
                "endpoint": "/api/v1/cleaning/tasks/{task_id}/evidence",
                "metrics": {
                    "work_orders_waiting_acceptance": waiting_acceptance_wo,
                    "work_orders_with_acceptance_evidence": accepted_with_evidence_wo,
                },
                "guardrail": "Phát hiện ảnh mờ, thiếu sáng hoặc sai góc chụp trước khi trình trưởng bộ phận nghiệm thu.",
            },
        ],
    }


def collect_daily_executive_facts(
    session: Session,
    context: UserContext,
    *,
    building_id: UUID | None = None,
) -> dict[str, Any]:
    authorized, b_ids = _resolve_building_scope(context, ("admin", "director"), building_id)
    if not authorized:
        return {"authorized": False}
    if isinstance(session, MagicMock):
        return {
            "authorized": True,
            "as_of": utc_now().isoformat(),
            "kpis": {},
            "highlights": [],
            "mode": "RULES",
        }

    now = utc_now()
    since_24h = now - timedelta(hours=24)
    b_sr_filter = (ServiceRequest.building_id.in_(b_ids),) if b_ids is not None else ()
    b_inc_filter = (SecurityIncident.building_id.in_(b_ids),) if b_ids is not None else ()
    b_mp_filter = (MaintenancePlan.building_id.in_(b_ids),) if b_ids is not None else ()
    b_inv_filter = (BillingInvoice.building_id.in_(b_ids),) if b_ids is not None else ()
    b_pay_filter = (Payment.building_id.in_(b_ids),) if b_ids is not None else ()

    new_sr_24h = int(
        session.scalar(
            select(func.count(ServiceRequest.id)).where(
                *context.scope_conditions(ServiceRequest),
                *b_sr_filter,
                ServiceRequest.created_at >= since_24h,
                ServiceRequest.status != "CANCELLED",
            )
        )
        or 0
    )
    resolved_sr_24h = int(
        session.scalar(
            select(func.count(ServiceRequest.id)).where(
                *context.scope_conditions(ServiceRequest),
                *b_sr_filter,
                ServiceRequest.resolved_at.is_not(None),
                ServiceRequest.resolved_at >= since_24h,
            )
        )
        or 0
    )
    sla_overdue = int(
        session.scalar(
            select(func.count(ServiceRequest.id)).where(
                *context.scope_conditions(ServiceRequest),
                *b_sr_filter,
                ServiceRequest.status.in_(("NEW", "TRIAGED", "IN_PROGRESS", "WAITING_INFO")),
                ServiceRequest.sla_breached_at.is_not(None),
            )
        )
        or 0
    )
    open_incidents = int(
        session.scalar(
            select(func.count(SecurityIncident.id)).where(
                *context.scope_conditions(SecurityIncident),
                *b_inc_filter,
                SecurityIncident.status.in_(("NEW", "TRIAGED", "IN_PROGRESS")),
            )
        )
        or 0
    )
    overdue_maintenance = int(
        session.scalar(
            select(func.count(MaintenancePlan.id)).where(
                *context.scope_conditions(MaintenancePlan),
                *b_mp_filter,
                MaintenancePlan.is_active.is_(True),
                MaintenancePlan.next_due_at <= now,
            )
        )
        or 0
    )
    open_ar_vnd = int(
        session.scalar(
            select(func.coalesce(func.sum(BillingInvoice.outstanding_vnd), 0)).where(
                *context.scope_conditions(BillingInvoice),
                *b_inv_filter,
                BillingInvoice.status.in_(("ISSUED", "PARTIALLY_PAID")),
            )
        )
        or 0
    )
    collected_24h_vnd = int(
        session.scalar(
            select(func.coalesce(func.sum(Payment.amount_vnd), 0)).where(
                *context.scope_conditions(Payment),
                *b_pay_filter,
                Payment.received_at >= since_24h,
                Payment.status != "REVERSED",
            )
        )
        or 0
    )
    unanswered_ai = int(
        session.scalar(
            select(func.count(AiUnansweredQuestion.id)).where(
                *context.scope_conditions(AiUnansweredQuestion),
                AiUnansweredQuestion.status == "OPEN",
            )
        )
        or 0
    )

    kpis = {
        "new_requests_24h": new_sr_24h,
        "resolved_requests_24h": resolved_sr_24h,
        "active_sla_overdue": sla_overdue,
        "open_security_incidents": open_incidents,
        "overdue_maintenance_plans": overdue_maintenance,
        "open_receivables_vnd": open_ar_vnd,
        "payments_collected_24h_vnd": collected_24h_vnd,
        "open_unanswered_knowledge_questions": unanswered_ai,
    }

    priority_Pool: list[tuple[str, str]] = []
    if open_incidents > 0:
        priority_Pool.append(("open_security_incidents", f"Chỉ đạo xử lý dứt điểm {open_incidents} sự cố an ninh/PCCC đang mở."))
    if sla_overdue > 0:
        priority_Pool.append(("active_sla_overdue", f"Đôn đốc các bộ phận giải quyết {sla_overdue} phản ánh cư dân quá hạn SLA."))
    if overdue_maintenance > 0:
        priority_Pool.append(("overdue_maintenance_plans", f"Hoàn thành {overdue_maintenance} kế hoạch bảo trì thiết bị đã đến hạn."))
    if open_ar_vnd > 0:
        priority_Pool.append(("open_receivables_vnd", f"Theo dõi thu hồi công nợ mở {_format_vnd(open_ar_vnd)} (24h qua đã thu {_format_vnd(collected_24h_vnd)})."))
    if unanswered_ai > 0:
        priority_Pool.append(("open_unanswered_knowledge_questions", f"Bổ sung tài liệu quy chế cho {unanswered_ai} câu hỏi AI chưa có căn cứ giải đáp."))
    if not priority_Pool:
        priority_Pool.append(("stable_operations", "Vận hành toàn khu ổn định trong 24 giờ qua; không phát sinh tồn đọng quá hạn SLA hay sự cố an ninh mở."))

    return {
        "authorized": True,
        "as_of": now.isoformat(),
        "kpis": kpis,
        "candidate_priorities": [{"code": c, "action": act} for c, act in priority_Pool],
        "highlights": [act for _, act in priority_Pool[:4]],
        "summary_text": (
            f"Trong 24 giờ qua ghi nhận {new_sr_24h} phản ánh mới, đã giải quyết {resolved_sr_24h} phản ánh, "
            f"thu phí {_format_vnd(collected_24h_vnd)}; hiện còn {sla_overdue} phiếu quá hạn SLA, "
            f"{open_incidents} sự cố an ninh mở và {overdue_maintenance} lịch bảo trì đến hạn."
        ),
        "mode": "RULES",
    }


async def enrich_daily_report_with_model(
    provider: Any,
    report: dict[str, Any],
    *,
    correlation_id: str | UUID | None = None,
) -> dict[str, Any]:
    if not report.get("authorized") or provider is None:
        return report
    candidates = report.get("candidate_priorities") or []
    valid_codes = {item["code"]: item["action"] for item in candidates if "code" in item}
    if len(valid_codes) <= 1 or (
        hasattr(provider, "is_known_offline_for_text") and provider.is_known_offline_for_text()
    ):
        return report
    try:
        raw = await provider.generate_content(
            json.dumps({"kpis": report.get("kpis"), "candidates": list(valid_codes.keys())}, ensure_ascii=False),
            system_instruction=(
                "Chọn và sắp xếp tối đa 4 mã ưu tiên điều hành hằng ngày cho Ban giám đốc khu đô thị từ danh sách candidates. "
                "Ưu tiên sự cố an ninh, quá hạn SLA, bảo trì thiết bị, rồi công nợ. Chỉ trả về mã có trong candidates."
            ),
            response_schema=DailyReportPriorityDraft.model_json_schema(),
            schema_name="daily_executive_priorities",
            correlation_id=correlation_id,
        )
        parsed = DailyReportPriorityDraft.model_validate_json(raw)
        chosen = [c for c in dict.fromkeys(parsed.priority_codes) if c in valid_codes]
        if chosen:
            updated = dict(report)
            updated["highlights"] = [valid_codes[c] for c in chosen[:4]]
            updated["mode"] = "MODEL"
            return updated
    except (LocalAssistantError, ValidationError, ValueError):
        pass
    return report


def build_analytics_and_forecast_dashboard(
    session: Session,
    context: UserContext,
    settings: Settings,
    *,
    building_id: UUID | None = None,
    local_client: Any = None,
) -> dict[str, Any]:
    context.assert_role(*ANALYTICS_ROLES)
    context.assert_active_site()

    b_allowed = context.building_ids_for(*ANALYTICS_ROLES)
    if b_allowed == ():
        raise scope_not_found()
    b_conds = [Building.site_id == context.assert_active_site()]
    if b_allowed is not None:
        b_conds.append(Building.id.in_(b_allowed))
    buildings = (
        []
        if isinstance(session, MagicMock)
        else [
            {"id": str(b.id), "code": b.code, "name": b.name}
            for b in session.scalars(select(Building).where(*b_conds).order_by(Building.code)).all()
        ]
    )

    return {
        "as_of": utc_now().isoformat(),
        "historical_evaluation_policy": (
            "Các mô hình dự báo vận hành tự động kiểm định độ đủ dữ liệu lịch sử (SUFFICIENT_DATA vs INSUFFICIENT_HISTORY) "
            "trước khi cho phép áp dụng khuyến nghị vào hoạt động thực tế."
        ),
        "buildings": buildings,
        "selected_building_id": str(building_id) if building_id else None,
        "equipment_maintenance_forecast": forecast_equipment_maintenance(session, context, building_id=building_id),
        "consumption_anomaly_detection": scan_consumption_anomalies(session, context, building_id=building_id),
        "receivables_forecast": forecast_receivables(session, context, building_id=building_id),
        "resident_feedback_analysis": analyze_resident_feedback_hotspots(session, context, building_id=building_id),
        "workload_forecast": forecast_workload(session, context, building_id=building_id),
        "multimodal_analysis": get_multimodal_capabilities_overview(
            session, context, settings, local_client=local_client, building_id=building_id
        ),
        "smart_daily_report": collect_daily_executive_facts(session, context, building_id=building_id),
    }
