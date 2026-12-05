from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
import os
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select

from app.models.account import Account, AccountRole
from app.models.billing import AccountingPeriod, BillingInvoice
from app.models.building import Building
from app.models.operational_control import MeterReading
from app.models.platform import NotificationReadModel
from app.models.resident_portal import PortalFeeSource
from app.models.utility_bill_alert import UtilityBillAlert
from app.services.portal_finance import post_fee_source
from app.services.utility_bill_alerts import UTILITY_ALERT_NOTICE, _meter_coverage, _recent_periods
from auth_test_support import mint_session_token
from test_portal_workflows import post
from test_step1_fee_proration import concurrent_case
from test_steps4_5 import act, controlled_case, create


pytestmark = pytest.mark.skipif(os.getenv("GREENCITY_ISOLATED_SECURITY_TESTS") != "1", reason="Disposable PostgreSQL only")
ALERTS = "/api/v1/portal/finance/utility-bill-alerts"


@pytest.mark.parametrize(("windows", "expected"), [
    ([(0, 14), (14, 30)], (30, 1)),
    ([(0, 14), (15, 30)], None),
    ([(0, 18), (14, 30)], None),
    ([(0, 0)], None),
])
def test_meter_charge_coverage_requires_contiguous_intervals(windows, expected):
    meter = str(uuid4())
    day = date(2025, 1, 1)
    rows = [SimpleNamespace(calculation_snapshot={
        "meter_id": meter, "starts_on": (day + timedelta(days=start)).isoformat(),
        "ends_on": (day + timedelta(days=end)).isoformat(),
    }) for start, end in windows]
    assert _meter_coverage(rows) == expected


@pytest.mark.parametrize(("offset", "expected"), [(0, (30, 2)), (5, None)])
def test_meter_charge_coverage_rejects_equal_length_with_different_dates(offset, expected):
    first, second = str(uuid4()), str(uuid4())
    day = date(2025, 1, 1)
    rows = [SimpleNamespace(calculation_snapshot={
        "meter_id": meter, "starts_on": (day + timedelta(days=start)).isoformat(),
        "ends_on": (day + timedelta(days=end)).isoformat(),
    }) for meter, start, end in ((first, 0, 30), (second, offset, 12 + offset), (second, 12 + offset, 30 + offset))]
    assert _meter_coverage(rows) == expected


def test_close_period_notifies_only_scoped_staff_and_keeps_financial_snapshots(controlled_case):
    case = controlled_case
    client = case["client"]
    actor = case["maker"].id
    database = case["database"]
    scope = dict(tenant_id=case["tenant"].id, site_id=case["site"].id, building_id=case["building"].id)
    admin = case["auth"]["cskh"]
    setting_path = f"{ALERTS}/settings/{scope['building_id']}"
    missing = client.get(setting_path, headers=admin).json()
    assert missing["policy"]["enabled"] is False and missing["version"] == 0 and missing["can_edit"]

    with database.get_session() as session:
        other = Building(site_id=scope["site_id"], code="B2", name="Other synthetic building")
        session.add(other)
        session.flush()
        director, accountant, outsider = [
            Account(tenant_id=scope["tenant_id"], username="utility_test_" + uuid4().hex,
                    full_name="Synthetic utility reviewer", hashed_password="token-only-test-account")
            for _ in range(3)
        ]
        session.add_all([director, accountant, outsider])
        session.flush()
        director_grant = AccountRole(account_id=director.id, site_id=scope["site_id"], building_id=scope["building_id"], role="director")
        session.add_all([
            director_grant,
            AccountRole(account_id=accountant.id, site_id=scope["site_id"], building_id=scope["building_id"], role="accountant"),
            AccountRole(account_id=outsider.id, site_id=scope["site_id"], building_id=other.id, role="director"),
        ])
        session.commit()

    def headers(account):
        token = mint_session_token(database, account.id, case["settings"].auth_secret(), claims={"active_site_id": str(scope["site_id"])})
        return {"Authorization": "Bearer " + token}

    director_headers, accounting_headers, outsider_headers = map(headers, (director, accountant, outsider))
    case["auth"]["utility_director"] = director_headers
    case["auth"]["utility_accountant"] = accounting_headers
    assert not client.get(setting_path, headers=accounting_headers).json()["can_edit"]
    assert client.get(setting_path, headers=outsider_headers).status_code == 404

    payload = {**missing["policy"], "enabled": True, "recipient_roles": ["director"], "expected_version": 0}
    route = setting_path.removeprefix("/api/v1/portal")
    assert post(case, route, payload, "utility_accountant").status_code == 403
    assert post(case, route, payload, "utility_director").status_code == 200
    assert post(case, route, payload, "utility_director").status_code == 409
    setting = client.get(setting_path, headers=director_headers).json()
    assert setting["version"] == 1 and setting["policy"]["recipient_roles"] == ["director"]

    start = date(2025, 1, 1)

    def meter(commodity):
        return create(case, "/operations/meters", {
            "building_id": str(scope["building_id"]), "unit_id": str(case["unit"].id), "code": "Synthetic point",
            "serial": uuid4().hex, "commodity": commodity, "baseline": "0", "valid_from": start.isoformat(),
        })

    water, electricity, void_meter, replacement = meter("WATER"), meter("ELECTRICITY"), meter("WATER"), meter("WATER")

    def issued_charge(session, period, device, quantity, rate, *, kind="METER", status="ISSUED", span_days=30):
        reading = MeterReading(**scope, unit_id=case["unit"].id, account_id=actor,
                               meter_id=UUID(device["id"]), read_on=period.period_end, value=Decimal(quantity),
                               consumption=Decimal(quantity), status="VERIFIED", evidence_reference="SYN-UTILITY")
        if kind == "METER":
            session.add(reading)
            session.flush()
        source = PortalFeeSource(
            **scope, unit_id=case["unit"].id, account_id=actor, source_kind=kind,
            source_id=reading.id if kind == "METER" else uuid4(), description="Synthetic fee",
            amount_vnd=quantity * rate, basis="SERVICE_UNIT", recurring=False, valid_from=period.period_end,
            policy_snapshot={"method": "METER", "reading_version": 1, "reading_id": str(reading.id),
                             "commodity": device["commodity"], "meter_id": device["id"],
                             "starts_on": (period.period_end - timedelta(days=span_days)).isoformat(),
                             "ends_on": period.period_end.isoformat(),
                             "consumption": str(quantity), "unit_rate_vnd": rate, "benefit_factor": "1"},
        )
        session.add(source)
        session.flush()
        invoice = post_fee_source(session, source, period, actor)
        if status == "VOID":
            invoice.status = "VOID"
            invoice.outstanding_vnd = 0
        return invoice

    with database.get_session() as session:
        overlapping = AccountingPeriod(
            **scope, period_key="SYN-OVERLAP", period_start=start + timedelta(days=25),
            period_end=start + timedelta(days=54), status="CLOSED",
        )
        session.add(overlapping)
        for index in range(4):
            begins = start + timedelta(days=index * 30)
            period = AccountingPeriod(**scope, period_key=f"SYN-{index}", period_start=begins, period_end=begins + timedelta(days=29))
            session.add(period)
            session.flush()
            water_invoice = issued_charge(session, period, water, 10, 16000 if index == 3 else 10000)
            # A sixty-day reading posted in a thirty-day accounting period must
            # not trigger a comparison against thirty-day historical charges.
            issued_charge(session, period, electricity, 22 if index == 3 else 8, 10000,
                          span_days=60 if index == 3 else 30)
            issued_charge(session, period, water, 900, 1000, kind="SERVICE")
            period.status = "CLOSED" if index < 3 else "CLOSING"
        issued_charge(session, period, void_meter, 500, 10000, status="VOID")
        session.commit()
        assert [candidate.period_key for candidate in _recent_periods(session, period)] == ["SYN-2", "SYN-1", "SYN-0"]

    close_path = f"/api/v1/billing/periods/{period.id}/transition"
    assert client.get(ALERTS, params={"building_id": scope["building_id"]}, headers=admin).json()["items"] == []
    closed = client.post(close_path, headers=admin, json={"expected_version": period.version, "status": "CLOSED"})
    assert closed.status_code == 200, closed.text
    rows = client.get(ALERTS, params={"building_id": scope["building_id"]}, headers=director_headers).json()["items"]
    alert, = rows
    assert alert["commodity"] == "WATER" and alert["driver"] == "RATE"
    assert (alert["amount_vnd"], alert["reference_vnd"], alert["increase_vnd"], alert["compared_periods"]) == (160000, 100000, 60000, 3)
    assert [value["id"] for value in alert["invoices"]] == [str(water_invoice.id)]
    detail = f"{ALERTS}/{alert['id']}"
    assert client.get(detail, headers=accounting_headers).status_code == 200
    assert client.get(detail, headers=outsider_headers).status_code == 404
    assert client.get(detail, headers=case["auth"]["resident"]).status_code == 403

    def notices(auth):
        values = client.get("/api/v1/notifications", params={"include_read": True}, headers=auth).json()["items"]
        return [value for value in values if value["template_code"] == UTILITY_ALERT_NOTICE]

    notice, = notices(director_headers)
    assert notice["template_snapshot"]["utility_bill_alert_id"] == alert["id"]
    assert notice["template_snapshot"]["increase_vnd"] == 60000
    assert notices(accounting_headers) == notices(outsider_headers) == []

    with database.get_session() as session:
        projection = session.scalar(select(NotificationReadModel).where(NotificationReadModel.id == UUID(notice["id"])))
        assert "amount_vnd" not in projection.template_snapshot
        reopened = session.get(AccountingPeriod, period.id)
        reopened.status = "CLOSING"
        reopened.version += 1
        voided = session.get(BillingInvoice, water_invoice.id)
        voided.status = "VOID"
        voided.outstanding_vnd = 0
        corrected_invoice = issued_charge(session, reopened, replacement, 10, 18000)
        session.commit()
    assert notices(director_headers) == []
    assert client.get(detail, headers=director_headers).status_code == 404
    response = client.post(close_path, headers=admin, json={"expected_version": reopened.version, "status": "CLOSED"})
    assert response.status_code == 200, response.text
    updated_notice, = notices(director_headers)
    assert updated_notice["id"] == notice["id"]
    assert updated_notice["template_snapshot"]["increase_vnd"] == 80000
    updated = client.get(detail, headers=director_headers).json()
    assert updated["amount_vnd"] == 180000
    assert [value["id"] for value in updated["invoices"]] == [str(corrected_invoice.id)]

    with database.get_session() as session:
        grant = session.get(AccountRole, director_grant.id)
        session.delete(grant)
        different_grant = AccountRole(account_id=director.id, site_id=scope["site_id"],
                                      building_id=other.id, role="director")
        session.add(different_grant)
        session.commit()
    assert notices(director_headers) == []
    assert client.post(f"/api/v1/notifications/{notice['id']}/read", headers=director_headers).status_code == 404

    with database.get_session() as session:
        session.delete(session.get(AccountRole, different_grant.id))
        session.add(AccountRole(account_id=director.id, site_id=scope["site_id"], building_id=scope["building_id"], role="director"))
        session.commit()
    assert len(notices(director_headers)) == 1

    def execute_finance(kind, target, data=None):
        row = create(case, "/finance/commands", {
            "kind": kind, "period_id": str(period.id), "target_id": str(target),
            "reason": "Synthetic utility correction", "evidence_reference": "SYN-UTILITY", "data": data or {},
        })
        path = f"/finance/commands/{row['id']}/actions"
        row = act(case, path, row, "SUBMIT")
        row = act(case, path, row, "APPROVE", "checker")
        act(case, path, row, "EXECUTE", data={"execution_reference": f"SYN-{kind}"})

    execute_finance("PERIOD_LOCK", period.id)
    execute_finance("PERIOD_REOPEN", period.id, {
        "expires_at": (datetime.now(UTC) + timedelta(days=1)).isoformat(),
        "allowed_kinds": ["INVOICE_VOID"], "target_ids": [str(corrected_invoice.id)],
    })
    execute_finance("INVOICE_VOID", corrected_invoice.id)
    assert client.get(ALERTS, params={"building_id": scope["building_id"]}, headers=director_headers).json()["items"] == []
    assert notices(director_headers) == []
    assert client.get(detail, headers=director_headers).status_code == 404
    with database.get_session() as session:
        retained = session.get(UtilityBillAlert, UUID(alert["id"]))
        assert retained.version == 3 and retained.snapshot["withdrawn"] is True
