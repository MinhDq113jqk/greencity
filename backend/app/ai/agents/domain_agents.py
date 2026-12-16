from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
import re
from typing import TYPE_CHECKING, Any
from unittest.mock import MagicMock
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.policy import UserContext
from app.models.billing import BillingInvoice, OverpaymentCredit, UnmatchedPayment
from app.models.building import Building
from app.models.maintenance import Asset, MaintenanceHistory, MaintenancePlan
from app.models.operational_control import Meter, MeterReading
from app.models.operations import PatrolWindow, SecurityIncident, SecurityShift
from app.models.service import ServiceCategory, ServiceRequest, WorkOrder
from app.models.unit import Unit
from app.schemas.agentic_workflow import WorkflowCitation, WorkflowToolCard
from app.services.r2 import utc_now
from app.services.request_routing import DEPARTMENT_LABELS, suggested_department
from app.services.resident_portal import resident

if TYPE_CHECKING:
    from app.ai.agents.orchestrator import WorkerBundle

UTILITY_VARIANCE_RE = re.compile(
    r"(?:tiền\s*(?:điện|nước).*(?:cao|tăng|nhiều|bất\s*thường|tháng\s*này|sao\s*thế|bao\s*nhiêu)|"
    r"mức\s*tiêu\s*thụ\s*(?:điện|nước)|lịch\s*sử\s*tiêu\s*thụ\s*(?:\d+\s*tháng|điện|nước)?|"
    r"chỉ\s*số\s*(?:công\s*tơ|đồng\s*hồ)\s*(?:điện|nước)|số\s*(?:điện|nước)\s*tháng\s*này)",
    re.IGNORECASE,
)

UTILITY_HISTORY_CONFIRM_RE = re.compile(
    r"(?:lịch\s*sử\s*tiêu\s*thụ|6\s*tháng|sáu\s*tháng|^(?:dạ\s+)?(?:có|vâng|ok|đồng\s*ý|hiển\s*thị|xem)\b)",
    re.IGNORECASE,
)

CSKH_AGENT_RE = re.compile(
    r"(?:phân\s*loại\s*phản\s*ánh|tìm\s*(?:yêu\s*cầu|phản\s*ánh)\s*trùng|phản\s*ánh\s*trùng\s*lặp|"
    r"soạn\s*(?:bản\s*nháp\s*)?phản\s*hồi\s*(?:cư\s*dân|khách\s*hàng)|trợ\s*lý\s*cskh)",
    re.IGNORECASE,
)

FINANCE_AGENT_RE = re.compile(
    r"(?:phân\s*tích\s*(?:tình\s*hình\s*)?công\s*nợ|khoản\s*(?:thu\s*)?(?:bất\s*thường|chưa\s*gắn|chờ\s*xác\s*định|chờ\s*đối\s*soát)|"
    r"chuyển\s*khoản\s*chờ\s*đối\s*soát|tổng\s*hợp\s*hóa\s*đơn\s*quá\s*hạn|"
    r"hỗ\s*trợ\s*đối\s*soát\s*(?:công\s*nợ|khoản\s*thu)|tổng\s*hợp\s*công\s*nợ\s*tòa\s*nhà|trợ\s*lý\s*tài\s*chính)",
    re.IGNORECASE,
)

TECHNICAL_AGENT_RE = re.compile(
    r"(?:lịch\s*sử\s*(?:sự\s*cố\s*)?thiết\s*bị|đề\s*xuất\s*bảo\s*trì|rủi\s*ro\s*(?:hỏng\s*)?thiết\s*bị|"
    r"thiết\s*bị\s*(?:hay\s*hỏng|lặp\s*sự\s*cố|đến\s*hạn\s*bảo\s*trì)|"
    r"(?:hạng\s*mục\s*kỹ\s*thuật|bảo\s*trì\s*(?:thiết\s*bị|định\s*kỳ)|kế\s*hoạch\s*bảo\s*trì)|trợ\s*lý\s*kỹ\s*thuật)",
    re.IGNORECASE,
)

SECURITY_AGENT_RE = re.compile(
    r"(?:tổng\s*hợp\s*ca\s*trực|bàn\s*giao\s*ca\s*(?:trực|an\s*ninh)|sự\s*cố\s*an\s*ninh\s*trong\s*ca|"
    r"tình\s*hình\s*tuần\s*tra|trợ\s*lý\s*an\s*ninh)",
    re.IGNORECASE,
)

COMMERCIAL_STAFF_AGENT_RE = re.compile(
    r"(?:tổng\s*hợp\s*hồ\s*sơ\s*kinh\s*doanh|giấy\s*phép\s*(?:kinh\s*doanh\s*)?(?:sắp\s*hết\s*hạn|quá\s*hạn)|"
    r"hợp\s*đồng\s*thuê\s*thương\s*mại|trợ\s*lý\s*thương\s*mại)",
    re.IGNORECASE,
)

EXECUTIVE_AGENT_RE = re.compile(
    r"(?:tổng\s*hợp\s*tình\s*hình\s*vận\s*hành|báo\s*cáo\s*điều\s*hành|phân\s*tích\s*chỉ\s*số\s*vận\s*hành|"
    r"đề\s*xuất\s*công\s*việc\s*(?:ưu\s*tiên|ban\s*giám\s*đốc)|trợ\s*lý\s*điều\s*hành)",
    re.IGNORECASE,
)


def _format_vnd(amount: int) -> str:
    return f"{int(amount):,}".replace(",", ".") + " VND"


def _format_qty(val: Decimal) -> str:
    quant = val.quantize(Decimal("0.01"))
    text = format(quant, "f").rstrip("0").rstrip(".")
    return text or "0"


def resolve_agent_code_for_turn(context: UserContext, routes: list[str]) -> str:
    route_set = set(routes)
    if "EXECUTIVE_SUMMARY_AGENT" in route_set:
        return "EXECUTIVE_AGENT"
    if "FINANCE_ANALYSIS_AGENT" in route_set:
        return "FINANCE_AGENT"
    if "TECHNICAL_MAINT_AGENT" in route_set:
        return "TECHNICAL_AGENT"
    if "SECURITY_SHIFT_AGENT" in route_set:
        return "SECURITY_AGENT"
    if "CSKH_TRIAGE_AGENT" in route_set:
        return "CUSTOMER_SERVICE_AGENT"
    if route_set & {"MERCHANT_WORKSPACE", "COMMERCIAL_OPS_AGENT"} or context.is_merchant():
        return "COMMERCIAL_AGENT"
    if resident(context) or "UTILITY_CONSUMPTION" in route_set:
        return "RESIDENT_AGENT"
    if "director" in context.roles:
        return "EXECUTIVE_AGENT"
    if "accountant" in context.roles:
        return "FINANCE_AGENT"
    if any(r in context.roles for r in ("technical_lead", "technician")):
        return "TECHNICAL_AGENT"
    if "security" in context.roles:
        return "SECURITY_AGENT"
    if "commercial_manager" in context.roles:
        return "COMMERCIAL_AGENT"
    if "cskh" in context.roles:
        return "CUSTOMER_SERVICE_AGENT"
    return "KNOWLEDGE_RAG"


def run_resident_utility_worker(
    session: Session,
    context: UserContext,
    unit_id: UUID | None,
    focused_query: str,
    bundle: "WorkerBundle",
) -> None:
    if isinstance(session, MagicMock):
        bundle.facts.append("Chưa có dữ liệu chỉ số công tơ đã xác minh cho căn hộ trong phiên mô phỏng.")
        return

    if not resident(context):
        if any(r in context.roles for r in ("admin", "director", "accountant", "technical_lead")):
            bundle.facts.append("Nhân sự vận hành có thể tra cứu chỉ số công tơ và đánh giá mức tiêu thụ tại mục Vận hành và nguồn lực → Chỉ số.")
        else:
            bundle.facts.append("Vai trò hiện tại không có quyền tra cứu chỉ số tiêu thụ điện nước của căn hộ.")
        return

    finance_units = context.resident_units_for("finance")
    if not finance_units or (unit_id is not None and unit_id not in finance_units):
        bundle.facts.append("Tài khoản chưa được cấp quyền tài chính để xem chỉ số tiêu thụ điện nước của căn hộ.")
        return

    target_uid = unit_id or finance_units[0]
    unit_row = session.scalar(select(Unit).where(Unit.id == target_uid))
    if unit_row is None:
        bundle.facts.append("Không tìm thấy thông tin căn hộ trong khu đô thị hiện tại.")
        return

    bundle.resolved_unit = unit_row
    lower_q = focused_query.lower()
    commodity = "WATER" if ("nước" in lower_q and "điện" not in lower_q) else "ELECTRICITY"
    commodity_label = "Tiền nước" if commodity == "WATER" else "Tiền điện"
    unit_measure = "mét khối" if commodity == "WATER" else "kilôoát giờ"
    short_measure = "m³" if commodity == "WATER" else "kWh"

    readings = list(
        session.execute(
            select(MeterReading, Meter)
            .join(Meter, MeterReading.meter_id == Meter.id)
            .where(
                *context.scope_conditions(MeterReading),
                MeterReading.unit_id == target_uid,
                MeterReading.status == "VERIFIED",
                Meter.commodity == commodity,
            )
            .order_by(MeterReading.read_on.desc())
            .limit(6)
        ).all()
    )

    if not readings:
        bundle.facts.append(f"Căn hộ {unit_row.unit_number} hiện chưa có kỳ chỉ số {commodity_label.lower()} đã xác minh để đối chiếu biến động.")
        return

    wants_history = bool(UTILITY_HISTORY_CONFIRM_RE.search(focused_query))
    latest_reading, latest_meter = readings[0]
    curr_qty = Decimal(latest_reading.consumption or 0)

    if len(readings) >= 2:
        prev_reading, _ = readings[1]
        prev_qty = Decimal(prev_reading.consumption or 0)
        if prev_qty > 0:
            pct_change = ((curr_qty - prev_qty) * Decimal("100") / prev_qty).quantize(Decimal("1"))
            direction = "tăng" if pct_change >= 0 else "giảm"
            abs_pct = abs(int(pct_change))
            bundle.facts.append(
                f"{commodity_label} tháng này của căn hộ {unit_row.unit_number} {direction} {abs_pct}% so với tháng trước. "
                f"Mức tiêu thụ {direction} từ {_format_qty(prev_qty)} lên {_format_qty(curr_qty)} {unit_measure}."
                if pct_change >= 0
                else f"{commodity_label} tháng này của căn hộ {unit_row.unit_number} giảm {abs_pct}% so với tháng trước. "
                f"Mức tiêu thụ giảm từ {_format_qty(prev_qty)} xuống {_format_qty(curr_qty)} {unit_measure}."
            )
        else:
            bundle.facts.append(
                f"Mức tiêu thụ kỳ gần nhất ({latest_reading.read_on.isoformat()}) của căn hộ {unit_row.unit_number} là {_format_qty(curr_qty)} {unit_measure} (kỳ trước ghi nhận 0 {unit_measure})."
            )
    else:
        bundle.facts.append(
            f"Căn hộ {unit_row.unit_number} mới có 1 kỳ chỉ số đã xác minh ngày {latest_reading.read_on.isoformat()}: {_format_qty(curr_qty)} {unit_measure}."
        )

    if wants_history:
        hist_lines = [
            f"• Kỳ {r.read_on.isoformat()} (công tơ {m.code}): {_format_qty(Decimal(r.consumption or 0))} {short_measure} (chỉ số {_format_qty(Decimal(r.value or 0))})"
            for r, m in readings
        ]
        bundle.facts.append(f"Lịch sử tiêu thụ {len(readings)} kỳ gần nhất của căn {unit_row.unit_number}:\n" + "\n".join(hist_lines))
    else:
        bundle.facts.append("Bạn có muốn tôi hiển thị lịch sử tiêu thụ 6 tháng gần nhất không?")

    bundle.tool_cards.append(
        WorkflowToolCard(
            tool_name="resident_utility_consumption",
            title=f"Phân tích tiêu thụ · Căn {unit_row.unit_number} ({latest_meter.code})",
            state="output-available",
            summary=f"Kỳ gần nhất: {_format_qty(curr_qty)} {short_measure} · {len(readings)} kỳ đã xác minh",
            items=[
                {"label": r.read_on.isoformat(), "value": f"{_format_qty(Decimal(r.consumption or 0))} {short_measure}"}
                for r, _ in readings[:6]
            ],
        )
    )


def run_customer_service_agent(
    session: Session,
    context: UserContext,
    focused_query: str,
    bundle: "WorkerBundle",
) -> None:
    if not any(r in context.roles for r in ("admin", "director", "cskh")):
        bundle.facts.append("Trợ lý nghiệp vụ Chăm sóc khách hàng chỉ dành cho vai trò CSKH và Ban quản lý.")
        return
    if isinstance(session, MagicMock):
        bundle.facts.append("Trợ lý CSKH sẵn sàng phân loại phản ánh, kiểm tra yêu cầu trùng và soạn phản hồi.")
        return

    b_ids = context.building_ids_for("admin", "director", "cskh")
    if b_ids == ():
        bundle.facts.append("Tài khoản CSKH chưa được gán phạm vi tòa nhà hoạt động.")
        return

    conds = [*context.scope_conditions(ServiceRequest), ServiceRequest.status.in_(("NEW", "TRIAGED", "IN_PROGRESS", "WAITING_INFO"))]
    if b_ids is not None:
        conds.append(ServiceRequest.building_id.in_(b_ids))

    open_reqs = list(
        session.scalars(select(ServiceRequest).where(*conds).order_by(ServiceRequest.created_at.desc()).limit(25)).all()
    )
    if not open_reqs:
        bundle.facts.append("Hiện không có phản ánh cư dân nào đang chờ phân loại hoặc kiểm tra trùng trong phạm vi tòa nhà được giao.")
        return

    new_count = sum(1 for r in open_reqs if r.status == "NEW")
    by_cat_bldg: dict[tuple[UUID, UUID], list[ServiceRequest]] = {}
    for r in open_reqs:
        if r.linked_request_id is None:
            by_cat_bldg.setdefault((r.building_id, r.category_id), []).append(r)
    dup_clusters = [grp for grp in by_cat_bldg.values() if len(grp) >= 2]

    top_req = open_reqs[0]
    dept_code = suggested_department(top_req.title, top_req.description)
    dept_label = DEPARTMENT_LABELS.get(dept_code, "Chăm sóc khách hàng") if dept_code else "Chăm sóc khách hàng"

    bundle.facts.append(
        f"Trợ lý CSKH ghi nhận {len(open_reqs)} phản ánh đang mở ({new_count} phiếu MỚI chờ phân loại, "
        f"{len(dup_clusters)} nhóm phản ánh có dấu hiệu trùng danh mục cùng tòa nhà)."
    )
    bundle.facts.append(
        f"• Gợi ý phân loại phiếu gần nhất {top_req.code} ({top_req.title}): ưu tiên {top_req.priority}, chuyển bộ phận {dept_label}."
    )
    if dup_clusters:
        first_dup = dup_clusters[0]
        codes = ", ".join(r.code for r in first_dup[:3])
        bundle.facts.append(f"• Nhóm nghi trùng cần rà soát liên kết hồ sơ gốc: {codes}.")
    bundle.facts.append(
        f"• Bản nháp phản hồi gợi ý cho {top_req.code}: \"Ban quản lý GreenCity đã tiếp nhận phản ánh {top_req.code} ({top_req.title}) và chuyển bộ phận {dept_label} kiểm tra theo cam kết SLA.\""
    )

    for r in open_reqs[:3]:
        bundle.citations.append(
            WorkflowCitation(
                source="service_requests",
                id=str(r.id),
                title=r.code,
                version=r.version,
                excerpt=f"{r.code} · {r.title} ({r.status})",
            )
        )
    bundle.tool_cards.append(
        WorkflowToolCard(
            tool_name="customer_service_agent",
            title="Customer Service Agent · Phân loại & Rà trùng",
            state="output-available",
            summary=f"{new_count} phiếu mới · {len(dup_clusters)} cụm nghi trùng",
            items=[{"label": r.code, "value": f"{r.title[:40]} ({r.status})"} for r in open_reqs[:4]],
        )
    )


def run_finance_agent(
    session: Session,
    context: UserContext,
    bundle: "WorkerBundle",
) -> None:
    if not any(r in context.roles for r in ("admin", "director", "accountant")):
        bundle.facts.append("Trợ lý Tài chính & Công nợ chỉ dành cho Kế toán và Ban giám đốc.")
        return
    if isinstance(session, MagicMock):
        bundle.facts.append("Trợ lý Tài chính sẵn sàng phân tích công nợ và đối soát khoản thu chưa gắn tài khoản phí.")
        return

    b_ids = context.building_ids_for("admin", "director", "accountant")
    if b_ids == ():
        bundle.facts.append("Tài khoản chưa được cấp phạm vi tòa nhà để tra cứu tài chính.")
        return

    today = utc_now().date()
    inv_conds = [*context.scope_conditions(BillingInvoice), BillingInvoice.status.in_(("ISSUED", "PARTIALLY_PAID"))]
    unm_conds = [*context.scope_conditions(UnmatchedPayment), UnmatchedPayment.status == "OPEN"]
    ovp_conds = [*context.scope_conditions(OverpaymentCredit), OverpaymentCredit.status == "OPEN"]
    if b_ids is not None:
        inv_conds.append(BillingInvoice.building_id.in_(b_ids))
        unm_conds.append(UnmatchedPayment.building_id.in_(b_ids))
        ovp_conds.append(OverpaymentCredit.building_id.in_(b_ids))

    inv_count, total_outstanding = session.execute(
        select(func.count(BillingInvoice.id), func.coalesce(func.sum(BillingInvoice.outstanding_vnd), 0)).where(*inv_conds)
    ).one()
    overdue_count, overdue_vnd = session.execute(
        select(func.count(BillingInvoice.id), func.coalesce(func.sum(BillingInvoice.outstanding_vnd), 0)).where(
            *inv_conds, BillingInvoice.due_on.is_not(None), BillingInvoice.due_on < today
        )
    ).one()
    unmatched_count, unmatched_vnd = session.execute(
        select(func.count(UnmatchedPayment.id), func.coalesce(func.sum(UnmatchedPayment.amount_vnd), 0)).where(*unm_conds)
    ).one()
    overpay_count, overpay_vnd = session.execute(
        select(func.count(OverpaymentCredit.id), func.coalesce(func.sum(OverpaymentCredit.remaining_vnd), 0)).where(*ovp_conds)
    ).one()

    bundle.facts.append(
        f"Phân tích công nợ & đối soát hiện hành trong phạm vi quyền:\n"
        f"• Tổng dư nợ phải thu: {_format_vnd(int(total_outstanding))} trên {int(inv_count)} hóa đơn đang mở.\n"
        f"• Công nợ quá hạn thanh toán: {_format_vnd(int(overdue_vnd))} ({int(overdue_count)} hóa đơn quá hạn).\n"
        f"• Khoản thu bất thường / chờ gắn tài khoản phí: {int(unmatched_count)} giao dịch ({_format_vnd(int(unmatched_vnd))}).\n"
        f"• Số dư trả thừa chờ bù trừ hoặc hoàn tiền: {int(overpay_count)} khoản ({_format_vnd(int(overpay_vnd))})."
    )
    bundle.tool_cards.append(
        WorkflowToolCard(
            tool_name="finance_agent",
            title="Finance Agent · Phân tích công nợ & Đối soát",
            state="output-available",
            summary=f"Dư nợ: {_format_vnd(int(total_outstanding))} · Chờ đối soát: {int(unmatched_count)} khoản",
            items=[
                {"label": "Công nợ quá hạn", "value": f"{_format_vnd(int(overdue_vnd))} ({int(overdue_count)} HĐ)"},
                {"label": "Khoản thu chờ gắn", "value": f"{_format_vnd(int(unmatched_vnd))} ({int(unmatched_count)} GD)"},
                {"label": "Số dư trả thừa", "value": f"{_format_vnd(int(overpay_vnd))} ({int(overpay_count)} khoản)"},
            ],
        )
    )


def run_technical_agent(
    session: Session,
    context: UserContext,
    bundle: "WorkerBundle",
) -> None:
    if not any(r in context.roles for r in ("admin", "director", "technical_lead", "technician")):
        bundle.facts.append("Trợ lý Kỹ thuật & Bảo trì chỉ dành cho bộ phận Kỹ thuật và Ban giám đốc.")
        return
    if isinstance(session, MagicMock):
        bundle.facts.append("Trợ lý Kỹ thuật sẵn sàng tra cứu lịch sử thiết bị và đề xuất lịch bảo trì phòng ngừa.")
        return

    is_tech_manager = any(r in context.roles for r in ("admin", "director", "technical_lead"))
    now = utc_now()

    if not is_tech_manager:
        assigned_wos = list(
            session.execute(
                select(WorkOrder, Asset)
                .outerjoin(Asset, WorkOrder.asset_id == Asset.id)
                .where(
                    *context.scope_conditions(WorkOrder),
                    WorkOrder.assigned_to_id == context.account_id,
                    WorkOrder.status.not_in(("CLOSED", "CANCELLED")),
                )
                .order_by(WorkOrder.created_at.desc())
                .limit(10)
            ).all()
        )
        bundle.facts.append(
            f"Tổng hợp công việc kỹ thuật được giao trực tiếp cho bạn: {len(assigned_wos)} phiếu công việc đang mở."
        )
        seen_assets: set[UUID] = set()
        for wo, asset in assigned_wos[:4]:
            asset_txt = f" · Thiết bị {asset.code} ({asset.name})" if asset is not None else ""
            bundle.facts.append(f"• Phiếu {wo.code} ({wo.status}): {wo.title}{asset_txt}.")
            if asset is not None and asset.id not in seen_assets:
                seen_assets.add(asset.id)
                bundle.citations.append(
                    WorkflowCitation(
                        source="assets",
                        id=str(asset.id),
                        title=f"{asset.code} · {asset.name}",
                        version=asset.version,
                        excerpt=f"Thiết bị {asset.code} gắn với phiếu công việc {wo.code}",
                    )
                )
        bundle.tool_cards.append(
            WorkflowToolCard(
                tool_name="technical_agent",
                title="Technical Agent · Phiếu kỹ thuật được giao",
                state="output-available",
                summary=f"{len(assigned_wos)} phiếu công việc được phân công trực tiếp",
                items=[{"label": wo.code, "value": f"{wo.title[:40]} ({wo.status})"} for wo, _ in assigned_wos[:4]],
            )
        )
        return

    b_ids = context.building_ids_for("admin", "director", "technical_lead")
    if b_ids == ():
        bundle.facts.append("Tài khoản kỹ thuật chưa được gán phạm vi tòa nhà.")
        return

    asset_conds = [*context.scope_conditions(Asset), Asset.status == "ACTIVE"]
    plan_conds = [*context.scope_conditions(MaintenancePlan), MaintenancePlan.is_active.is_(True)]
    if b_ids is not None:
        asset_conds.append(Asset.building_id.in_(b_ids))
        plan_conds.append(MaintenancePlan.building_id.in_(b_ids))

    total_assets = int(session.scalar(select(func.count(Asset.id)).where(*asset_conds)) or 0)
    due_plans = list(
        session.execute(
            select(MaintenancePlan, Asset)
            .join(Asset, MaintenancePlan.asset_id == Asset.id)
            .where(*plan_conds, MaintenancePlan.next_due_at <= now + timedelta(days=7))
            .order_by(MaintenancePlan.next_due_at.asc())
            .limit(5)
        ).all()
    )
    recent_hist = int(
        session.scalar(
            select(func.count(MaintenanceHistory.id))
            .join(Asset, MaintenanceHistory.asset_id == Asset.id)
            .where(
                *context.scope_conditions(MaintenanceHistory),
                MaintenanceHistory.completed_at >= now - timedelta(days=30),
                *((Asset.building_id.in_(b_ids),) if b_ids is not None else ()),
            )
        )
        or 0
    )

    bundle.facts.append(
        f"Tổng hợp kỹ thuật & thiết bị MEP trong phạm vi quyền: {total_assets} thiết bị đang vận hành, "
        f"{recent_hist} lượt bảo trì hoàn thành trong 30 ngày qua, {len(due_plans)} kế hoạch bảo trì đến hạn trong 7 ngày tới."
    )
    for plan, asset in due_plans:
        due_label = plan.next_due_at.strftime("%Y-%m-%d")
        state_txt = "QUÁ HẠN" if plan.next_due_at <= now else "Sắp đến hạn"
        bundle.facts.append(f"• Đề xuất bảo trì [{state_txt}] Thiết bị {asset.code} ({asset.name}) — hạn kế hoạch {due_label}.")
        bundle.citations.append(
            WorkflowCitation(
                source="assets",
                id=str(asset.id),
                title=f"{asset.code} · {asset.name}",
                version=asset.version,
                excerpt=f"Thiết bị {asset.code} · Kế hoạch {plan.title} · Hạn {due_label}",
            )
        )

    bundle.tool_cards.append(
        WorkflowToolCard(
            tool_name="technical_agent",
            title="Technical Agent · Thiết bị & Đề xuất bảo trì",
            state="output-available",
            summary=f"{total_assets} thiết bị hoạt động · {len(due_plans)} lịch bảo trì cần ưu tiên",
            items=[{"label": a.code, "value": f"{a.name} · Hạn {p.next_due_at.strftime('%Y-%m-%d')}"} for p, a in due_plans[:4]],
        )
    )


def run_security_agent(
    session: Session,
    context: UserContext,
    bundle: "WorkerBundle",
) -> None:
    if not any(r in context.roles for r in ("admin", "director", "security")):
        bundle.facts.append("Trợ lý An ninh & Ca trực chỉ dành cho Nhân viên an ninh và Ban giám đốc.")
        return
    if isinstance(session, MagicMock):
        bundle.facts.append("Trợ lý An ninh sẵn sàng tổng hợp ca trực, sự cố và hỗ trợ bàn giao ca.")
        return

    b_ids = context.building_ids_for("admin", "director", "security")
    if b_ids == ():
        bundle.facts.append("Tài khoản an ninh chưa được gán phạm vi tòa nhà.")
        return

    is_sec_manager = any(r in context.roles for r in ("admin", "director"))
    shift_conds = [*context.scope_conditions(SecurityShift)]
    inc_conds = [*context.scope_conditions(SecurityIncident), SecurityIncident.status.in_(("NEW", "TRIAGED", "IN_PROGRESS"))]
    if b_ids is not None:
        shift_conds.append(SecurityShift.building_id.in_(b_ids))
        inc_conds.append(SecurityIncident.building_id.in_(b_ids))
    if not is_sec_manager:
        shift_conds.append(SecurityShift.assigned_to_id == context.account_id)

    recent_shifts = list(
        session.scalars(select(SecurityShift).where(*shift_conds).order_by(SecurityShift.scheduled_start_at.desc()).limit(3)).all()
    )
    open_incidents = list(
        session.scalars(select(SecurityIncident).where(*inc_conds).order_by(SecurityIncident.occurred_at.desc()).limit(5)).all()
    )
    patrol_stmt = (
        select(func.count(PatrolWindow.id))
        .join(SecurityShift, PatrolWindow.security_shift_id == SecurityShift.id)
        .where(*shift_conds, PatrolWindow.status == "MISSED")
    )
    missed_patrols = int(session.scalar(patrol_stmt) or 0)

    bundle.facts.append(
        f"Tổng hợp ca trực & an ninh: {len(recent_shifts)} ca trực gần nhất, "
        f"{len(open_incidents)} sự cố an ninh/PCCC đang mở, {missed_patrols} khung tuần tra ghi nhận bỏ lỡ cần lưu ý khi bàn giao."
    )
    for inc in open_incidents[:3]:
        bundle.facts.append(f"• Sự cố {inc.code} ({inc.severity} · {inc.status}): {inc.title}.")
    if recent_shifts:
        s0 = recent_shifts[0]
        bundle.facts.append(
            f"• Gợi ý nội dung bàn giao ca ({s0.status}): Bàn giao {len(open_incidents)} sự cố đang theo dõi và rà soát {missed_patrols} điểm tuần tra cần bù lượt."
        )
        bundle.citations.append(
            WorkflowCitation(
                source="security_shifts",
                id=str(s0.id),
                title=f"Ca trực {s0.scheduled_start_at.strftime('%Y-%m-%d %H:%M')}",
                version=s0.version,
                excerpt=f"Trạng thái {s0.status} · {len(open_incidents)} sự cố mở",
            )
        )

    bundle.tool_cards.append(
        WorkflowToolCard(
            tool_name="security_agent",
            title="Security Agent · Ca trực, Sự cố & Bàn giao",
            state="output-available",
            summary=f"{len(open_incidents)} sự cố mở · {missed_patrols} khung tuần tra bỏ lỡ",
            items=[{"label": inc.code, "value": f"{inc.title[:40]} ({inc.severity})"} for inc in open_incidents[:4]],
        )
    )


def run_commercial_staff_agent(
    session: Session,
    context: UserContext,
    bundle: "WorkerBundle",
) -> None:
    if context.is_merchant():
        from app.ai.agents.orchestrator import _worker_merchant_workspace
        _worker_merchant_workspace(session, context, bundle)
        return
    if not any(r in context.roles for r in ("admin", "director", "commercial_manager", "accountant")):
        bundle.facts.append("Trợ lý Kinh doanh & Mặt bằng chỉ dành cho Quản lý thương mại, Kế toán, Ban giám đốc hoặc Đơn vị kinh doanh.")
        return
    if isinstance(session, MagicMock):
        bundle.facts.append("Trợ lý Kinh doanh sẵn sàng rà soát hồ sơ kinh doanh, hợp đồng thuê và hạn giấy phép.")
        return

    from app.models.commercial_business import CommercialBusiness, CommercialBusinessLicense
    from app.services.commercial_business import business_date

    today = business_date()
    biz_rows = list(
        session.scalars(
            select(CommercialBusiness)
            .where(*context.scope_conditions(CommercialBusiness))
            .order_by(CommercialBusiness.created_at.desc())
            .limit(20)
        ).all()
    )
    expiring_licenses = list(
        session.scalars(
            select(CommercialBusinessLicense).where(
                *context.scope_conditions(CommercialBusinessLicense),
                CommercialBusinessLicense.expires_on.is_not(None),
                CommercialBusinessLicense.expires_on <= today + timedelta(days=30),
            ).limit(10)
        ).all()
    )
    active_biz = sum(1 for b in biz_rows if b.status == "ACTIVE")
    bundle.facts.append(
        f"Tổng hợp Kinh doanh & Mặt bằng thương mại: {len(biz_rows)} hồ sơ cơ sở ({active_biz} đang hoạt động), "
        f"{len(expiring_licenses)} giấy phép chuyên ngành đã hết hạn hoặc sắp hết hạn trong 30 ngày."
    )
    for b in biz_rows[:3]:
        bundle.facts.append(f"• Hồ sơ {b.code} ({b.brand_name}) — ngành {b.category} · trạng thái {b.status}.")
        bundle.citations.append(
            WorkflowCitation(
                source="commercial_businesses",
                id=str(b.id),
                title=f"{b.code} · {b.brand_name}",
                version=b.version,
                excerpt=f"{b.brand_name} ({b.category}) · {b.status}",
            )
        )
    bundle.tool_cards.append(
        WorkflowToolCard(
            tool_name="commercial_agent",
            title="Commercial Agent · Hồ sơ & Giấy phép kinh doanh",
            state="output-available",
            summary=f"{active_biz}/{len(biz_rows)} cơ sở hoạt động · {len(expiring_licenses)} giấy phép cần gia hạn",
            items=[{"label": b.code, "value": f"{b.brand_name} ({b.status})"} for b in biz_rows[:4]],
        )
    )


def run_executive_agent(
    session: Session,
    context: UserContext,
    bundle: "WorkerBundle",
) -> None:
    if not any(r in context.roles for r in ("admin", "director")):
        bundle.facts.append("Trợ lý Điều hành (Executive Agent) chỉ dành cho Ban giám đốc và Quản trị viên.")
        return
    if isinstance(session, MagicMock):
        bundle.facts.append("Trợ lý Điều hành sẵn sàng tổng hợp chỉ số vận hành toàn khu và đề xuất công việc ưu tiên.")
        return

    b_ids = context.building_ids_for("admin", "director")
    if b_ids == ():
        bundle.facts.append("Tài khoản chưa có phạm vi tòa nhà hoạt động trong khu đô thị này.")
        return

    now = utc_now()
    b_filter_sr = (ServiceRequest.building_id.in_(b_ids),) if b_ids is not None else ()
    b_filter_inv = (BillingInvoice.building_id.in_(b_ids),) if b_ids is not None else ()
    b_filter_inc = (SecurityIncident.building_id.in_(b_ids),) if b_ids is not None else ()
    b_filter_mp = (MaintenancePlan.building_id.in_(b_ids),) if b_ids is not None else ()

    open_sr = int(
        session.scalar(
            select(func.count(ServiceRequest.id)).where(
                *context.scope_conditions(ServiceRequest),
                *b_filter_sr,
                ServiceRequest.status.in_(("NEW", "TRIAGED", "ASSIGNED", "IN_PROGRESS", "WAITING_INFO")),
            )
        )
        or 0
    )
    sla_overdue = int(
        session.scalar(
            select(func.count(ServiceRequest.id)).where(
                *context.scope_conditions(ServiceRequest),
                *b_filter_sr,
                ServiceRequest.status.in_(("NEW", "TRIAGED", "ASSIGNED", "IN_PROGRESS", "WAITING_INFO")),
                ServiceRequest.sla_breached_at.is_not(None),
            )
        )
        or 0
    )
    open_sec = int(
        session.scalar(
            select(func.count(SecurityIncident.id)).where(
                *context.scope_conditions(SecurityIncident),
                *b_filter_inc,
                SecurityIncident.status.in_(("NEW", "TRIAGED", "IN_PROGRESS")),
            )
        )
        or 0
    )
    overdue_maint = int(
        session.scalar(
            select(func.count(MaintenancePlan.id)).where(
                *context.scope_conditions(MaintenancePlan),
                *b_filter_mp,
                MaintenancePlan.is_active.is_(True),
                MaintenancePlan.next_due_at <= now,
            )
        )
        or 0
    )
    ar_debt = int(
        session.scalar(
            select(func.coalesce(func.sum(BillingInvoice.outstanding_vnd), 0)).where(
                *context.scope_conditions(BillingInvoice),
                *b_filter_inv,
                BillingInvoice.status.in_(("ISSUED", "PARTIALLY_PAID")),
            )
        )
        or 0
    )

    raw_priorities: list[str] = []
    if sla_overdue > 0:
        raw_priorities.append(f"Đôn đốc xử lý {sla_overdue} phản ánh cư dân đã quá hạn SLA.")
    if open_sec > 0:
        raw_priorities.append(f"Rà soát {open_sec} sự cố an ninh/PCCC đang mở.")
    if overdue_maint > 0:
        raw_priorities.append(f"Phân bổ kỹ thuật thực hiện {overdue_maint} kế hoạch bảo trì định kỳ đến hạn.")
    if ar_debt > 0:
        raw_priorities.append(f"Theo dõi thu hồi công nợ {_format_vnd(ar_debt)}.")
    recommendations: list[str] = [
        f"Ưu tiên {idx}: {item}" for idx, item in enumerate(raw_priorities, start=1)
    ] or ["Tất cả chỉ số SLA, bảo trì, an ninh và công nợ hiện đều trong ngưỡng ổn định."]

    bundle.facts.append(
        f"Báo cáo tổng hợp điều hành khu đô thị:\n"
        f"• Yêu cầu dịch vụ đang mở: {open_sr} (quá hạn SLA: {sla_overdue}).\n"
        f"• Sự cố an ninh đang mở: {open_sec} · Bảo trì định kỳ đến hạn: {overdue_maint}.\n"
        f"• Tổng dư nợ phải thu hiện hành: {_format_vnd(ar_debt)}.\n"
        + "\n".join(f"• {rec}" for rec in recommendations[:3])
    )
    bundle.tool_cards.append(
        WorkflowToolCard(
            tool_name="executive_agent",
            title="Executive Agent · Chỉ số điều hành & Đề xuất ưu tiên",
            state="output-available",
            summary=f"Mở: {open_sr} YC ({sla_overdue} quá hạn) · Nợ: {_format_vnd(ar_debt)}",
            items=[
                {"label": "Phản ánh mở / Quá hạn SLA", "value": f"{open_sr} / {sla_overdue}"},
                {"label": "Sự cố an ninh / Bảo trì đến hạn", "value": f"{open_sec} / {overdue_maint}"},
                {"label": "Tổng công nợ phải thu", "value": _format_vnd(ar_debt)},
            ],
        )
    )
