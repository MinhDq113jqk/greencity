"""Reconcile weekly briefing facts and source links in disposable PostgreSQL."""

from datetime import UTC, date, datetime, timedelta
import json
import os
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.core.exceptions import AppError
from app.models.maintenance import MaintenanceOccurrence, MaintenancePlan
from app.models.operations import CleaningShift, CleaningTask
from app.models.platform import AuditEvent
from app.models.service import ServiceRequest, WorkOrder
from app.services.executive_briefing import briefing_cutoffs
from app.services.r2 import SERVICE_REQUEST_REOPENED
from test_r2_integration import insert_request, r2_case
from test_r5_dashboard_integration import AS_OF, _restricted_director_auth, _seed_fixed_oracle


def test_week_cutoffs_align_at_local_monday_and_at_the_same_point_last_week():
    now = datetime(2026, 12, 3, 4, tzinfo=UTC)
    current, prior = briefing_cutoffs(date(2026, 11, 30), now)
    assert current == now and prior == now - timedelta(days=7)
    completed, prior = briefing_cutoffs(date(2026, 11, 23), now)
    assert completed == datetime(2026, 11, 29, 16, 59, 59, 999999, tzinfo=UTC)
    assert prior == completed - timedelta(days=7)
    for invalid in (date(2026, 12, 1), date(2026, 12, 7), date.min):
        with pytest.raises(AppError) as error:
            briefing_cutoffs(invalid, now)
        assert error.value.code == 'ERR-BRIEF-WEEK'


@pytest.mark.skipif(os.getenv("GREENCITY_ISOLATED_SECURITY_TESTS") != "1", reason="Disposable PostgreSQL required")
@pytest.mark.parametrize("r2_case", ["independent_sessions"], indirect=True, scope="function")
def test_weekly_brief_is_scoped_and_uses_only_validated_priorities(r2_case, monkeypatch):
    case = r2_case
    seeded = _seed_fixed_oracle(case)
    building = str(seeded["building_id"])
    other_site_building = str(case["buildings"][1].id)
    app = case["client"].app
    client = case["client"]
    director = _restricted_director_auth(case, seeded["building_id"])
    path = "/api/v1/ai/reports/executive-briefing"
    query = {"building_id": building, "week_start": "2026-05-11"}

    class FixedTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return AS_OF.astimezone(tz) if tz else AS_OF.replace(tzinfo=None)

    monkeypatch.setattr("app.api.observability.datetime", FixedTime)
    monkeypatch.setattr(case["settings"], "ai_executive_brief_enabled", False)
    assert client.get(path, headers=director).json()["enabled"] is False
    assert client.post(path, headers=director, json=query).status_code == 503
    monkeypatch.setattr(case["settings"], "ai_executive_brief_enabled", True)
    assert client.get(path, headers=case["auth"]["cskh"]).status_code == 403
    scoped = client.get(path, headers=director)
    assert scoped.headers["cache-control"] == "private, no-store"
    assert [row["id"] for row in scoped.json()["buildings"]] == [building]
    assert client.post(path, headers=director, json={**query, "building_id": other_site_building}).status_code == 404
    assert client.post(path, headers=director, json={**query, "week_start": "2026-05-12"}).status_code == 422

    class RankingDouble:
        priorities = ["maintenance_due", "ar_debt"]
        facts = None

        async def generate_content(self, prompt, *, schema_name, **kwargs):
            assert schema_name == "executive_priorities"
            self.facts = json.loads(prompt)
            return json.dumps({"priorities": self.priorities})

    ranker = RankingDouble()
    monkeypatch.setattr(app.state, "local_assistant_client", ranker, raising=False)
    result = client.post(path, headers=director, json=query)
    assert result.status_code == 200, result.text
    assert result.headers["cache-control"] == "private, no-store"
    data = result.json()
    assert data["mode"] == "MODEL" and data["priorities"] == ranker.priorities
    assert datetime.fromisoformat(data["as_of"]) == AS_OF
    assert datetime.fromisoformat(data["previous_as_of"]) == AS_OF - timedelta(days=7)
    assert ranker.facts == [{key: row[key] for key in ("metric", "current", "previous")}
                           for row in data["facts"] if row["current"].isdecimal() and int(row["current"])]
    assert all(set(row) == {"metric", "current", "previous"} for row in ranker.facts)
    assert {row["metric"]: row["current"] for row in data["facts"]} == {
        "sla_overdue": "1", "maintenance_due": "1", "open_incidents": "1", "ar_debt": "300000",
        "weekly_cleaning_task_rework": "1", "weekly_cleaning_request_rework": "0",
        "sla_overdue_rate": "10000", "weekly_request_increase": "2", "weekly_debt_recovery": "4000",
        "weekly_high_incidents": "1",
    }
    for row in data["facts"]:
        metric = row["metric"]
        parameters = {"as_of": data["as_of"], "building_id": building}
        if metric == "weekly_request_increase":
            assert row["category_id"] == str(case["categories"][0].id) and row["previous"] == "0"
            parameters["category_id"] = row["category_id"]
        drill = client.get(f"/api/v1/dashboard/drill-down/{metric}", headers=director,
                           params=parameters)
        assert drill.status_code == 200
        entries = drill.json()["items"]
        assert all(entry["building_id"] == building for entry in entries)
        if metric in {"weekly_debt_recovery", "sla_overdue_rate"}:
            numerator, denominator = int(drill.json()["numerator"]), int(drill.json()["denominator"])
            assert (numerator, denominator) == ((200000, 500000) if metric == "weekly_debt_recovery" else (1, 1))
            assert 10000 * numerator // denominator == int(row["current"])
        else:
            assert str(sum(entry["amount_vnd"] for entry in entries) if metric == "ar_debt" else len(entries)) == row["current"]
    outside_drill = client.get("/api/v1/dashboard/drill-down/ar_debt", headers=director,
                               params={"as_of": data["as_of"], "building_id": other_site_building})
    assert outside_drill.status_code == 404
    ranker.priorities = ["sla_overdue", "sla_overdue"]
    fallback = client.post(path, headers=director, json=query).json()
    assert fallback["mode"] == "RULES"
    assert fallback["priorities"] == ["open_incidents", "sla_overdue", "maintenance_due"]
    assert fallback["facts"] == data["facts"]
    ranker.facts = None
    empty = client.post(path, headers=director, json={**query, "week_start": "2025-01-06"}).json()
    assert empty["mode"] == "NO_OPEN_ITEMS" and empty["priorities"] == [] and ranker.facts is None


@pytest.mark.skipif(os.getenv("GREENCITY_ISOLATED_SECURITY_TESTS") != "1", reason="Disposable PostgreSQL required")
@pytest.mark.parametrize("r2_case", ["independent_sessions"], indirect=True, scope="function")
def test_weekly_cleaning_sources_match_both_periods_and_keep_the_historical_department(r2_case, monkeypatch):
    case = r2_case
    seeded = _seed_fixed_oracle(case)
    building = seeded["building_id"]
    director = _restricted_director_auth(case, building)
    client = case["client"]
    started = datetime(2026, 5, 10, 17, tzinfo=UTC)  # Monday 00:00 in Vietnam.
    previous_cutoff = AS_OF - timedelta(days=7)
    microsecond = timedelta(microseconds=1)
    scope = {"tenant_id": case["tenant"].id, "site_id": case["sites"][0].id, "building_id": building}

    class FixedTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return AS_OF.astimezone(tz) if tz else AS_OF.replace(tzinfo=None)

    monkeypatch.setattr("app.api.observability.datetime", FixedTime)
    monkeypatch.setattr(case["settings"], "ai_executive_brief_enabled", True)

    class RankingDouble:
        async def generate_content(self, prompt, **kwargs):
            assert all(set(row) == {"metric", "current", "previous"} for row in json.loads(prompt))
            return json.dumps({"priorities": ["weekly_cleaning_request_rework", "weekly_cleaning_task_rework"]})

    monkeypatch.setattr(client.app.state, "local_assistant_client", RankingDouble(), raising=False)
    with case["database"].get_session() as session:
        existing = session.scalar(select(CleaningTask).where(
            CleaningTask.building_id == building, CleaningTask.status == "REWORK_REQUIRED",
        ))
        existing_shift = session.get(CleaningShift, existing.shift_id)
        task_ids = {}
        for label, submitted in {
            "start": started, "previous": previous_cutoff,
            "between": started - microsecond, "future": AS_OF + microsecond,
        }.items():
            shift = CleaningShift(**scope, route_id=existing_shift.route_id,
                                  scheduled_start_at=submitted - timedelta(minutes=30), scheduled_end_at=submitted)
            session.add(shift)
            session.flush()
            task = CleaningTask(**scope, shift_id=shift.id, route_stop_id=existing.route_stop_id,
                                status="REWORK_REQUIRED", submitted_at=submitted)
            session.add(task)
            session.flush()
            task_ids[label] = str(task.id)
        existing_id = str(existing.id)

        def add_request(suffix):
            return insert_request(session, tenant=case["tenant"], site=case["sites"][0], building=case["buildings"][0],
                                  unit=case["units"][0], category=case["categories"][0], actor=case["accounts"]["cskh"],
                                  suffix=suffix, status="IN_PROGRESS", created_at=started - timedelta(days=10))

        def rework(row, department, occurred):
            session.add(AuditEvent(**scope, resource_type="ServiceRequest", resource_id=row.id,
                                   event_type="ServiceRequestDepartmentReworkRequested", action="department_rework",
                                   created_at=occurred, correlation_id=uuid4(),
                                   after_data={"routing_department": department, "routing_status": "REWORK"}))

        clean, cutoff, excluded = (add_request(suffix) for suffix in ("CLEAN", "CUTOFF", "EXCLUDED"))
        clean.handoff = {"routing_department": "SECURITY", "routing_status": "IN_PROGRESS"}
        for occurred in (previous_cutoff, started, started + timedelta(hours=1)):
            rework(clean, "CLEANING", occurred)
        rework(cutoff, "CLEANING", AS_OF)
        rework(excluded, "CLEANING", started - microsecond)
        rework(excluded, "CLEANING", AS_OF + microsecond)
        rework(excluded, "SECURITY", AS_OF - timedelta(hours=1))
        clean_id, cutoff_id = str(clean.id), str(cutoff.id)
        session.commit()

    path = "/api/v1/ai/reports/executive-briefing"
    response = client.post(path, headers=director, json={"building_id": str(building), "week_start": "2026-05-11"})
    assert response.status_code == 200, response.text
    data = response.json()
    metrics = ("weekly_cleaning_task_rework", "weekly_cleaning_request_rework")
    assert data["mode"] == "MODEL" and data["priorities"] == list(reversed(metrics))
    facts = {row["metric"]: row for row in data["facts"]}

    def source(metric, as_of, header=director, building_id=building):
        return client.get(f"/api/v1/dashboard/drill-down/{metric}", headers=header,
                          params={"as_of": data[as_of], "building_id": str(building_id)})

    for metric, current_ids, previous_ids in (
        (metrics[0], {existing_id, task_ids["start"]}, {task_ids["previous"]}),
        (metrics[1], {clean_id, cutoff_id}, {clean_id}),
    ):
        for field, date_field, expected in (("current", "as_of", current_ids), ("previous", "previous_as_of", previous_ids)):
            response = source(metric, date_field)
            assert response.status_code == 200, response.text
            entries = response.json()["items"]
            assert len(entries) == len(expected) == int(facts[metric][field])
            assert {row["resource_id"] for row in entries} == expected
            assert {row["building_id"] for row in entries} == {str(building)}
    current_sources = source(metrics[1], "as_of").json()["items"]
    assert datetime.fromisoformat(current_sources[0]["occurred_at"]) == started
    assert current_sources[0]["status"] == "REWORK"
    assert source(metrics[1], "as_of", case["auth"]["cskh"]).status_code == 403
    assert source(metrics[1], "as_of", building_id=case["buildings"][1].id).status_code == 404


@pytest.mark.skipif(os.getenv("GREENCITY_ISOLATED_SECURITY_TESTS") != "1", reason="Disposable PostgreSQL required")
@pytest.mark.parametrize("r2_case", ["independent_sessions"], indirect=True, scope="function")
def test_historical_brief_excludes_later_reopens_and_backdated_maintenance(r2_case, monkeypatch):
    case = r2_case
    seeded = _seed_fixed_oracle(case)
    building = seeded["building_id"]
    lead = case["accounts"]["lead"].id
    scope = {"tenant_id": case["tenant"].id, "site_id": case["sites"][0].id, "building_id": building}
    client = case["client"]
    director = _restricted_director_auth(case, building)

    class FixedTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return AS_OF.astimezone(tz) if tz else AS_OF.replace(tzinfo=None)

    monkeypatch.setattr("app.api.observability.datetime", FixedTime)
    monkeypatch.setattr("app.services.r2.utc_now", lambda: AS_OF + timedelta(hours=3))
    monkeypatch.setattr(case["settings"], "ai_executive_brief_enabled", True)
    monkeypatch.setattr(client.app.state, "local_assistant_client", None, raising=False)

    with case["database"].get_session() as session:
        closed_request = session.scalar(select(ServiceRequest).where(
            ServiceRequest.building_id == building, ServiceRequest.title == "Resolved before cutoff"))
        assert closed_request is not None
        closed_request.status = "CLOSED"
        closed_request.closed_at = AS_OF - timedelta(hours=1)
        work_order = WorkOrder(
            **scope, service_request_id=closed_request.id, code=f"BRIEF-{uuid4().hex[:12]}",
            title="Reopen a completed request", description="Synthetic regression", status="COMPLETED",
            completed_at=closed_request.resolved_at, created_by_id=lead, updated_by_id=lead,
        )
        session.add(work_order)
        session.flush()
        order_id, request_id = work_order.id, closed_request.id
        legacy_ids = set()
        legacy_close = AS_OF - timedelta(hours=1)
        for actor in ("cskh", "lead"):
            legacy = insert_request(session, tenant=case["tenant"], site=case["sites"][0],
                                    building=case["buildings"][0], unit=case["units"][0],
                                    category=case["categories"][0], actor=case["accounts"][actor],
                                    suffix="LEGACY-REOPEN", status="IN_PROGRESS", created_at=AS_OF - timedelta(days=1))
            legacy_ids.add(str(legacy.id))
            session.add(AuditEvent(
                **scope, event_type="ServiceRequestClosed", action="close", resource_type="ServiceRequest",
                resource_id=legacy.id, correlation_id=uuid4(), created_at=legacy_close,
                after_data={"status": "CLOSED", "closed_at": legacy_close.isoformat()},
            ))
            if actor == "cskh":
                target_type, target_id = "ServiceRequest", legacy.id
                event_type, action = "ResidentConversationUpdated", "accept_recheck"
            else:
                legacy_order = WorkOrder(
                    **scope, service_request_id=legacy.id, code=f"LEGACY-{uuid4().hex[:12]}",
                    title="Past technical reopen", description="Synthetic regression", status="IN_PROGRESS",
                    created_by_id=lead, updated_by_id=lead,
                )
                session.add(legacy_order)
                session.flush()
                target_type, target_id = "WorkOrder", legacy_order.id
                event_type, action = "WorkOrderReopened", "reopen"
            session.add(AuditEvent(
                **scope, event_type=event_type, action=action, resource_type=target_type,
                resource_id=target_id, correlation_id=uuid4(), created_at=AS_OF + timedelta(hours=1),
                before_data={"status": "CLOSED"}, after_data={"status": "IN_PROGRESS"},
            ))
        session.commit()

    def brief():
        response = client.post("/api/v1/ai/reports/executive-briefing", headers=director,
                               json={"building_id": str(building), "week_start": "2026-05-11"})
        assert response.status_code == 200, response.text
        return {fact["metric"]: fact["current"] for fact in response.json()["facts"]}

    def source_ids(metric, as_of):
        response = client.get(f"/api/v1/dashboard/drill-down/{metric}", headers=director,
                              params={"building_id": str(building), "as_of": as_of.isoformat()})
        assert response.status_code == 200, response.text
        return {row["resource_id"] for row in response.json()["items"]}

    before = brief()
    assert before["sla_overdue"] == "1"
    assert source_ids("sla_overdue", AS_OF) == {str(seeded["overdue_id"])}
    response = client.post(f"/api/v1/work-orders/{order_id}/reopen", headers=case["auth"]["lead"],
                           json={"expected_version": 1, "reason": "Recheck after the report cutoff"})
    assert response.status_code == 200, response.text

    with case["database"].get_session() as session:
        interval = session.scalar(select(AuditEvent).where(
            AuditEvent.resource_id == request_id, AuditEvent.event_type == SERVICE_REQUEST_REOPENED))
        assert datetime.fromisoformat(interval.before_data["inactive_since"]) == AS_OF - timedelta(hours=2)
        assert datetime.fromisoformat(interval.after_data["reopened_at"]) == AS_OF + timedelta(hours=3)
        original = session.scalar(select(MaintenancePlan).where(MaintenancePlan.building_id == building))
        due = AS_OF - timedelta(days=3)
        late_plan = MaintenancePlan(
            **scope, asset_id=original.asset_id, code=f"LATE-{uuid4().hex[:12]}", title="Entered after cutoff",
            next_due_at=due, interval_days=30, checklist_template=[], created_at=AS_OF + timedelta(hours=1),
            created_by_id=lead, updated_by_id=lead,
        )
        session.add(late_plan)
        session.flush()
        late_occurrences = [MaintenanceOccurrence(
            **scope, plan_id=plan.id, due_at=due, status="DUE", created_at=AS_OF + timedelta(hours=2),
            created_by_id=lead, updated_by_id=lead,
        ) for plan in (original, late_plan)]
        session.add_all(late_occurrences)
        session.flush()
        late_ids = {str(item.id) for item in late_occurrences}
        session.commit()

    assert brief() == before
    assert str(request_id) not in source_ids("sla_overdue", AS_OF)
    assert legacy_ids.isdisjoint(source_ids("sla_overdue", AS_OF))
    assert str(request_id) in source_ids("sla_overdue", AS_OF - timedelta(hours=3))
    assert {str(request_id)} | legacy_ids <= source_ids("sla_overdue", AS_OF + timedelta(hours=3))
    assert late_ids.isdisjoint(source_ids("maintenance_due", AS_OF))
    assert late_ids <= source_ids("maintenance_due", AS_OF + timedelta(hours=3))
