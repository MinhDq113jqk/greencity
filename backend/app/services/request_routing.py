"""Multi-department routing helpers for ServiceRequest (stored in ServiceRequest.handoff)."""

from typing import Literal
from uuid import UUID
import re

from sqlalchemy import String, cast, exists, or_, select

from app.core.policy import UserContext
from app.models.service import ServiceRequest, WorkOrder
from app.services.assistant_knowledge_search import fold

RoutingDepartment = Literal["TECHNICAL", "CSKH_DIRECT", "CLEANING", "SECURITY"]
ROUTING_DEPARTMENTS = frozenset({"TECHNICAL", "CSKH_DIRECT", "CLEANING", "SECURITY"})
NON_TECHNICAL_DEPARTMENTS = frozenset({"CSKH_DIRECT", "CLEANING", "SECURITY"})
DEPARTMENT_LABELS = {"TECHNICAL": "Kỹ thuật", "CSKH_DIRECT": "Chăm sóc khách hàng",
                     "CLEANING": "Vệ sinh", "SECURITY": "An ninh"}
CUE_PATTERNS = {
    "TECHNICAL": re.compile(r"\b(?:ro nuoc|nuoc ro|tham nuoc|mat dien|mat nuoc|den hong|thang may ket|thang may hong|hong barie|sua chua thiet bi|vo ong|ro khi gas|tram sac|khoa tu|cua kinh|may phat|bon cau|tac nghen|nghet cong|thoat nuoc|chap dien)\b"),
    "CLEANING": re.compile(r"\b(?:ve sinh moi truong|ve sinh khu vuc|don ve sinh|quet don|lau san|thu gom rac|rac chua thu|rac ton dong|mui phong rac|thu cung phong ue|co canh quan|phun thuoc|diet con trung)\b"),
    "SECURITY": re.compile(r"\b(?:an ninh|tuan tra|trom cap|mat trom|xam nhap|dot nhap|hanh hung|gay roi|do xe sai|khoa banh|tieng on thi cong)\b"),
    "CSKH_DIRECT": re.compile(r"\b(?:hoi quy dinh|hoi thu tuc|huong dan thu tuc|giai dap|hoi gio mo cua|gop y quy trinh|cap lai the|giai thich chi so)\b"),
}
DEPARTMENT_EXECUTION_ROLES = {
    "CLEANING": ("cleaning", "director"),
    "SECURITY": ("security", "director"),
    "CSKH_DIRECT": ("cskh",),
}


def routing_department_expr():
    return cast(ServiceRequest.handoff["routing_department"].as_string(), String)


def suggested_department(title: str, description: str) -> RoutingDepartment | None:
    text = fold(f"{title} {description}")
    matches = [department for department, pattern in CUE_PATTERNS.items() if pattern.search(text)]
    return matches[0] if len(matches) == 1 else None


def compatible_duplicate_routes(source: ServiceRequest, target: ServiceRequest) -> bool:
    left = extract_routing(source)["routing_department"]
    right = extract_routing(target)["routing_department"]
    return not left or not right or left == right


def reset_routed_result(handoff: dict, reason: str | None = None) -> dict:
    return {**handoff, "routing_status": "REWORK", "routing_rework_reason": reason,
            "routing_started_at": None, "routing_resolved_at": None, "routing_result_summary": None,
            "routing_resolved_by_id": None, "routing_resolved_by_name": None}


def extract_routing(record: ServiceRequest) -> dict:
    raw_handoff = getattr(record, "handoff", None)
    handoff = raw_handoff if isinstance(raw_handoff, dict) else {}
    dept = handoff.get("routing_department")
    if dept not in ROUTING_DEPARTMENTS:
        dept = None
    assignee_raw = handoff.get("routing_assignee_id")
    try:
        assignee_id = UUID(str(assignee_raw)) if assignee_raw else None
    except (ValueError, TypeError):
        assignee_id = None
    return {
        "routing_department": dept,
        "routing_status": handoff.get("routing_status") if dept else None,
        "routing_assignee_id": assignee_id if dept else None,
        "routing_assignee_name": handoff.get("routing_assignee_name") if dept else None,
        "routing_note": handoff.get("routing_note") if dept else None,
        "routing_result_summary": handoff.get("routing_result_summary") if dept else None,
        "routing_rework_reason": handoff.get("routing_rework_reason") if dept else None,
        "routing_started_at": handoff.get("routing_started_at") if dept else None,
        "routing_resolved_at": handoff.get("routing_resolved_at") if dept else None,
        "routing_resolved_by_name": handoff.get("routing_resolved_by_name") if dept else None,
    }


def has_work_order_expr():
    return exists(select(WorkOrder.id).where(
        WorkOrder.service_request_id == ServiceRequest.id,
        WorkOrder.tenant_id == ServiceRequest.tenant_id,
        WorkOrder.site_id == ServiceRequest.site_id,
        WorkOrder.building_id == ServiceRequest.building_id,
    ))


def technical_lead_request_condition(context: UserContext, building_id: UUID):
    """Technical Lead only sees technical-routed, owned, or work-order-linked requests."""
    dept = routing_department_expr()
    return (
        (ServiceRequest.building_id == building_id)
        & or_(dept.is_(None), dept == "TECHNICAL")
        & or_(
            dept == "TECHNICAL",
            ServiceRequest.owner_account_id == context.account_id,
            has_work_order_expr(),
        )
    )


def department_staff_request_condition(building_id: UUID | None, department: str):
    """Cleaning / Security staff only see requests in their scope routed to their department."""
    if building_id is None:
        return routing_department_expr() == department
    return (
        (ServiceRequest.building_id == building_id)
        & (routing_department_expr() == department)
    )


def can_technical_lead_view_request(session, context: UserContext, record: ServiceRequest) -> bool:
    routing = extract_routing(record)
    dept = routing["routing_department"]
    if dept in NON_TECHNICAL_DEPARTMENTS:
        return False
    if dept == "TECHNICAL" or record.owner_account_id == context.account_id:
        return True
    has_wo = session.scalar(select(WorkOrder.id).where(
        WorkOrder.service_request_id == record.id,
        WorkOrder.tenant_id == record.tenant_id,
        WorkOrder.site_id == record.site_id,
        WorkOrder.building_id == record.building_id,
    ).limit(1)) is not None
    return has_wo
