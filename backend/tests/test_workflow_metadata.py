from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.api.service_requests import (
    _can_read_resident_identity,
    _request_view,
    _visible_creator_name,
    _visible_owner_name,
)
from app.core.policy import UserContext
from app.schemas.r2 import (
    DepartmentActionRequest,
    ServiceRequestListItem,
    TriageRequest,
    WorkOrderAssigneeView,
    WorkOrderView,
    WorkflowEventView,
)
from app.services.request_routing import (
    can_technical_lead_view_request,
    department_staff_request_condition,
    extract_routing,
)


def _ctx(*roles: str) -> UserContext:
    return UserContext(
        account_id=uuid4(),
        tenant_id=uuid4(),
        username="tester",
        full_name="Tester",
        roles=list(roles),
        active_site_id=uuid4(),
        allowed_site_ids=[],
    )


def test_resident_identity_visibility_and_new_request_owner_masking():
    resident_id = uuid4()
    cskh_id = uuid4()
    directory = {
        resident_id: ("Nguyễn Văn Cư Dân", True),
        cskh_id: ("Trần Thị CSKH", False),
    }
    new_resident_request = SimpleNamespace(
        status="NEW",
        owner_account_id=resident_id,
        created_by_id=resident_id,
    )
    triaged_request = SimpleNamespace(
        status="TRIAGED",
        owner_account_id=cskh_id,
        created_by_id=resident_id,
    )

    assert _visible_owner_name(new_resident_request, directory) is None
    assert _visible_owner_name(triaged_request, directory) == "Trần Thị CSKH"

    assert _can_read_resident_identity(_ctx("admin")) is True
    assert _can_read_resident_identity(_ctx("director")) is True
    assert _can_read_resident_identity(_ctx("cskh")) is True
    assert _can_read_resident_identity(_ctx("technical_lead")) is False
    assert _can_read_resident_identity(_ctx("technician")) is False

    assert _visible_creator_name(triaged_request, directory, True) == "Nguyễn Văn Cư Dân"
    assert _visible_creator_name(triaged_request, directory, False) is None


def test_request_and_work_order_schemas_carry_workflow_metadata():
    now = datetime.now(UTC)
    record = SimpleNamespace(
        id=uuid4(),
        code="SR-WF-001",
        tenant_id=uuid4(),
        site_id=uuid4(),
        building_id=uuid4(),
        unit_id=uuid4(),
        category_id=uuid4(),
        linked_request_id=None,
        link_type=None,
        link_reason=None,
        title="Sửa đèn hành lang",
        description="Mất điện tầng 3.",
        priority="HIGH",
        status="IN_PROGRESS",
        created_at=now,
        sla_started_at=now,
        sla_duration_minutes=180,
        sla_policy_snapshot={},
        sla_pauses=[],
        sla_breached_at=None,
        owner_account_id=uuid4(),
        resolved_at=None,
        closed_at=None,
        csat_score=None,
        version=2,
    )
    event = WorkflowEventView(
        id=uuid4(),
        event_type="WorkOrderAssigned",
        action="assign",
        resource_type="WorkOrder",
        actor_name="Trần Quốc Bảo",
        summary="Trưởng kỹ thuật phân công xử lý",
        created_at=now,
    )
    view = _request_view(
        record,
        owner_name="Nguyễn Thu Hà",
        created_by_name="Anh Hoàng",
        building_name="Tòa A",
        unit_number="A-0301",
        workflow_events=[event],
    )
    assert view.owner_name == "Nguyễn Thu Hà"
    assert view.created_by_name == "Anh Hoàng"
    assert view.sla_paused is False
    assert len(view.workflow_events) == 1
    assert view.workflow_events[0].summary == "Trưởng kỹ thuật phân công xử lý"

    item = ServiceRequestListItem(
        id=record.id,
        code=record.code,
        title=record.title,
        unit_id=record.unit_id,
        unit_number="A-0301",
        building_id=record.building_id,
        building_code="A",
        building_name="Tòa A",
        status="IN_PROGRESS",
        priority="HIGH",
        sla_deadline=now,
        created_at=now,
        work_order_count=1,
        active_work_order_status="IN_PROGRESS",
        active_work_order_has_rework=True,
    )
    assert item.work_order_count == 1
    assert item.active_work_order_has_rework is True

    wo = WorkOrderView(
        id=uuid4(),
        code="WO-WF-001",
        tenant_id=record.tenant_id,
        site_id=record.site_id,
        building_id=record.building_id,
        service_request_id=record.id,
        maintenance_occurrence_id=None,
        asset_id=None,
        asset_snapshot=None,
        title="Thay bóng đèn",
        description="Thay bóng mới",
        status="IN_PROGRESS",
        assigned_to_id=uuid4(),
        assigned_to_name="Lê Minh Tuấn",
        acceptance_mode=None,
        acceptance_reason=None,
        acceptance_evidence_id=None,
        result_summary=None,
        created_at=now,
        updated_at=now,
        completed_at=None,
        closed_at=None,
        version=1,
        checklist=[],
        evidence_count=0,
    )
    assert wo.assigned_to_name == "Lê Minh Tuấn"


class _FakeSession:
    def __init__(self, has_work_order: bool = False):
        self._has_work_order = has_work_order

    def scalar(self, _statement):
        return uuid4() if self._has_work_order else None


def test_extract_routing_handles_empty_valid_and_malformed_handoff():
    empty = SimpleNamespace(handoff={})
    assert extract_routing(empty)["routing_department"] is None
    assert extract_routing(empty)["routing_status"] is None

    assignee_id = uuid4()
    valid = SimpleNamespace(handoff={
        "routing_department": "CLEANING",
        "routing_status": "IN_PROGRESS",
        "routing_assignee_id": str(assignee_id),
        "routing_assignee_name": "Chị Lan",
        "routing_note": "Lau sảnh tầng 1",
        "routing_result_summary": "Đã vệ sinh sạch sẽ",
    })
    parsed = extract_routing(valid)
    assert parsed["routing_department"] == "CLEANING"
    assert parsed["routing_status"] == "IN_PROGRESS"
    assert parsed["routing_assignee_id"] == assignee_id
    assert parsed["routing_assignee_name"] == "Chị Lan"
    assert parsed["routing_note"] == "Lau sảnh tầng 1"
    assert parsed["routing_result_summary"] == "Đã vệ sinh sạch sẽ"

    malformed = SimpleNamespace(handoff={
        "routing_department": "INVALID_DEPT",
        "routing_assignee_id": "not-a-uuid",
    })
    assert extract_routing(malformed)["routing_department"] is None
    assert extract_routing(malformed)["routing_assignee_id"] is None


def test_technical_lead_visibility_excludes_untriaged_and_non_technical_requests():
    lead = _ctx("technical_lead")
    other_owner = uuid4()
    base = dict(
        id=uuid4(),
        tenant_id=lead.tenant_id,
        site_id=lead.active_site_id,
        building_id=uuid4(),
        owner_account_id=other_owner,
    )

    # Untriaged NEW request with no WorkOrder -> hidden from technical_lead
    untriaged = SimpleNamespace(**base, status="NEW", handoff={})
    assert can_technical_lead_view_request(_FakeSession(False), lead, untriaged) is False

    # Non-technical routed requests -> always hidden from technical_lead (even if owned)
    for dept in ("CSKH_DIRECT", "CLEANING", "SECURITY"):
        non_tech = SimpleNamespace(**base, status="TRIAGED", handoff={"routing_department": dept})
        assert can_technical_lead_view_request(_FakeSession(False), lead, non_tech) is False
        owned_non_tech = SimpleNamespace(
            **{**base, "owner_account_id": lead.account_id},
            status="TRIAGED",
            handoff={"routing_department": dept},
        )
        assert can_technical_lead_view_request(_FakeSession(False), lead, owned_non_tech) is False

    # Technical routed request -> visible to technical_lead
    tech_routed = SimpleNamespace(**base, status="TRIAGED", handoff={"routing_department": "TECHNICAL"})
    assert can_technical_lead_view_request(_FakeSession(False), lead, tech_routed) is True

    # Legacy untriaged/triaged request owned by lead or with an existing WorkOrder -> visible
    owned_legacy = SimpleNamespace(**{**base, "owner_account_id": lead.account_id}, status="TRIAGED", handoff={})
    assert can_technical_lead_view_request(_FakeSession(False), lead, owned_legacy) is True
    wo_linked = SimpleNamespace(**base, status="IN_PROGRESS", handoff={})
    assert can_technical_lead_view_request(_FakeSession(True), lead, wo_linked) is True

    # Department condition builds cleanly for both site-wide (None) and building-scoped grants
    assert department_staff_request_condition(None, "CLEANING") is not None
    assert department_staff_request_condition(uuid4(), "SECURITY") is not None


def test_routing_schemas_validate_department_triage_and_actions():
    owner_id = uuid4()
    assignee_id = uuid4()
    triage = TriageRequest(
        expected_version=1,
        priority="MEDIUM",
        owner_account_id=owner_id,
        routing_department="CLEANING",
        routing_assignee_id=assignee_id,
        routing_note="Vệ sinh khu vực sảnh B",
    )
    assert triage.routing_department == "CLEANING"
    assert triage.routing_assignee_id == assignee_id

    with pytest.raises(ValidationError):
        TriageRequest(
            expected_version=1,
            priority="MEDIUM",
            owner_account_id=owner_id,
            routing_department="UNKNOWN",
        )

    assert DepartmentActionRequest(expected_version=2, action="START").action == "START"
    resolved = DepartmentActionRequest(expected_version=2, action="RESOLVE", result_summary="Đã lau sạch sảnh tầng 1")
    assert resolved.result_summary == "Đã lau sạch sảnh tầng 1"
    rework = DepartmentActionRequest(expected_version=3, action="REQUEST_REWORK", reason="Còn vệt bẩn gần thang máy")
    assert rework.reason == "Còn vệt bẩn gần thang máy"

    with pytest.raises(ValidationError):
        DepartmentActionRequest(expected_version=2, action="RESOLVE", result_summary="ok")
    with pytest.raises(ValidationError):
        DepartmentActionRequest(expected_version=2, action="REQUEST_REWORK")

    assignee = WorkOrderAssigneeView(id=assignee_id, full_name="Lê Vệ Sinh", role="cleaning")
    assert assignee.role == "cleaning"
    assert _can_read_resident_identity(_ctx("cleaning")) is False
    assert _can_read_resident_identity(_ctx("security")) is False
