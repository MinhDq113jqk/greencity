"""Synthetic evaluation and database safety checks for payment match suggestions."""

from datetime import UTC, date, datetime
import os
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from app.models.billing import AccountingPeriod, ArLedgerEntry, BillingAccount, BillingInvoice, Payment, PaymentAllocation, UnmatchedPayment
from app.models.building import Building
from app.models.unit import Unit
from test_r2_integration import r2_case, with_key
from test_r4_payment_allocation_integration import _invoice_set


pytestmark = [pytest.mark.integration, pytest.mark.skipif(
    os.getenv("GREENCITY_ISOLATED_SECURITY_TESTS") != "1",
    reason="Run scripts.test_isolated; the payment match evaluation uses its disposable PostgreSQL cluster",
)]

ROOT = "/api/v1/ai/finance/unmatched-payments"


@pytest.fixture(scope="module")
def payment_match_case(r2_case):
    sources = [
        _invoice_set(r2_case, (50_000, 50_000, 50_000, 50_000),
                     invoice_numbers=tuple(f"INV-W1-{index}00{number}" for number in range(1, 5)))
        for index in range(1, 4)
    ]
    with r2_case["database"].get_session() as session:
        for index, (account, _, _) in enumerate(sources, 1):
            session.get(BillingAccount, account.id).account_number = f"BA-W1-0{index}0{index}"
            session.get(Unit, account.unit_id).unit_number = f"W1-0{index}0{index}"
        first = sources[0][2]
        paid = session.get(BillingInvoice, first[2].id)
        paid.status, paid.outstanding_vnd = "PAID", 0
        session.get(BillingInvoice, first[3].id).status = "VOID"
        scope = {"tenant_id": r2_case["tenant"].id, "site_id": r2_case["sites"][0].id}
        other_building = Building(site_id=scope["site_id"], code="PAY2", name="Synthetic nearby building")
        session.add(other_building)
        session.flush()
        for building, unit_code, account_code, status in (
            (other_building, "W1-0101", "BA-FOREIGN-9911", "ACTIVE"),
            (r2_case["buildings"][0], "0505", "BA-SUSPENDED-0505", "SUSPENDED"),
        ):
            unit = Unit(building_id=building.id, unit_number=unit_code, floor=5, area_m2=50, status="occupied")
            session.add(unit)
            session.flush()
            session.add(BillingAccount(**scope, building_id=building.id, unit_id=unit.id,
                                       account_number=account_code, opened_on=date(2020, 1, 1), status=status))
        session.commit()
    return r2_case | {"sources": sources}


def _receipt(case, reference, amount=50_000):
    account, periods, _ = case["sources"][0]
    unique = uuid4().hex[:12]
    response = case["client"].post("/api/v1/billing/payments", headers=with_key(case, "accountant", f"match-setup-{unique}"), json={
        "building_id": str(account.building_id), "accounting_period_id": str(periods[0].id), "payment_source": "BANK_TRANSFER",
        "source_reference": reference, "receipt_number": f"DEMO-{unique}", "amount_vnd": amount,
        "received_at": datetime.now(UTC).isoformat(),
    })
    assert response.status_code == 201, response.text
    payment_id = response.json()["id"]
    with case["database"].get_session() as session:
        unmatched = session.scalar(select(UnmatchedPayment).where(UnmatchedPayment.payment_id == payment_id))
        return unmatched.id, unmatched.version, payment_id


def _suggest(case, receipt, *, actor="accountant", version=None):
    identifier, actual_version, _ = receipt
    return case["client"].post(f"{ROOT}/{identifier}/suggest-matches", headers=case["auth"][actor],
                               json={"expected_version": actual_version if version is None else version})


def test_payment_match_evaluation_and_no_financial_writes(payment_match_case, monkeypatch):
    case = payment_match_case
    monkeypatch.setattr(case["settings"], "ai_payment_match_enabled", True)
    cases = []
    for index, (account, _, _) in enumerate(case["sources"], 1):
        unit = f"W1-0{index}0{index}"
        account_code, invoice = f"BA-{unit}", f"INV-W1-{index}001"
        formats = [
            (account_code, 50_000, "ACCOUNT_NUMBER"),
            (f"Mã tài khoản phí: {account_code.lower()}", 31_000, "ACCOUNT_NUMBER"),
            (f"Thanh toan {account_code.replace('-', '_')}", 72_000, "ACCOUNT_NUMBER"),
            (f"Nop phi {account_code.replace('-', '')}", 50_000, "ACCOUNT_NUMBER"),
            (f"Căn hộ {unit}", 50_000, "UNIT_NUMBER"),
            (f"Phi quan ly {unit.lower().replace('-', ' - ')}", 50_000, "UNIT_NUMBER"),
            (f"Hóa đơn: {invoice}", 30_000, "INVOICE_NUMBER"),
            (f"Hóa đơn số {invoice}", 30_000, "INVOICE_NUMBER"),
            (f"Số hóa đơn: {invoice}", 30_000, "INVOICE_NUMBER"),
            (invoice.lower(), 70_000, "INVOICE_NUMBER"),
            (f"Chuyen phi {invoice.replace('-', '_')}", 50_000, "INVOICE_NUMBER"),
            (f"{account_code} / {unit}", 50_000, "ACCOUNT_NUMBER"),
            (f"{unit} ky 02/2030", 50_000, "PERIOD"),
            (f"{account_code} / {invoice}", 50_000, "EXACT_AMOUNT"),
        ]
        cases.extend((source, amount, str(account.id), reason, None) for source, amount, reason in formats)
    cases.extend((source, 50_000, None, None, "INSUFFICIENT_EVIDENCE") for source in (
        "50000", "T11/2030", "CK 0101", "0101", "REF0000000", "ABBA-W1-0101", "BA-W1-0101Z",
        "Căn hộ: 0505", "BA-SUSPENDED-0505", "BA-FOREIGN-9911", "INV-W1-1003", "INV-W1-1004",
        "Mã hóa đơn: W1-0101", "Tài khoản phí: TA-CHUA-CO-0123", "Số tham chiếu 50000",
    ))
    cases.extend((source, 50_000, None, None, "CONFLICTING_EVIDENCE") for source in (
        "BA-W1-0101 / INV-W1-2001", "BA-W1-0101 / W1-0202", "W1-0101 / W1-0202",
        "BA-W1-0101 / INV-W1-1003", "BA-W1-0101 / hóa đơn INV-W1-9999",
        "BA-W1-0101 / tài khoản phí BA-FOREIGN-9911", "BA-W1-0101 / INV-E1-1001",
    ))
    assert len(cases) >= 50
    payment_ids = []
    correct_first = correct_three = known = abstained = 0
    for index, (source, amount, expected, reason, expected_status) in enumerate(cases):
        receipt = _receipt(case, f"{source} / TX{index:04d}", amount)
        payment_ids.append(receipt[2])
        response = _suggest(case, receipt)
        assert response.status_code == 200, response.text
        assert response.headers["cache-control"] == "private, no-store"
        payload = response.json()
        candidates = payload["candidates"]
        if expected is None:
            assert payload == {"status": expected_status, "candidates": []}, source
            abstained += 1
            continue
        known += 1
        if candidates and candidates[0]["billing_account_id"] == expected:
            correct_first += 1
            assert reason in candidates[0]["reasons"], source
        if source.startswith(("Hóa đơn số ", "Số hóa đơn: ")):
            assert candidates and candidates[0]["billing_account_id"] == expected, source
        correct_three += any(item["billing_account_id"] == expected for item in candidates)
        assert not any(item["invoice"] and item["invoice"]["invoice_number"] in {"INV-W1-1003", "INV-W1-1004"}
                       for item in candidates)
    assert correct_first / known >= 0.85
    assert correct_three / known >= 0.96
    print(f"AI-10 evaluated {len(cases)} receipts: first {correct_first}/{known}, first three {correct_three}/{known}, abstained {abstained}")
    with case["database"].get_session() as session:
        payments = session.scalars(select(Payment).where(Payment.id.in_(payment_ids))).all()
        assert all(payment.status == "UNMATCHED" and payment.billing_account_id is None for payment in payments)
        assert session.scalar(select(func.count()).select_from(UnmatchedPayment).where(
            UnmatchedPayment.payment_id.in_(payment_ids), UnmatchedPayment.status == "OPEN",
        )) == len(cases)
        assert session.scalar(select(func.count()).select_from(ArLedgerEntry).where(ArLedgerEntry.source_id.in_(payment_ids))) == 0
        assert session.scalar(select(func.count()).select_from(PaymentAllocation).where(PaymentAllocation.payment_id.in_(payment_ids))) == 0
        for _, _, invoices in case["sources"]:
            assert session.get(BillingInvoice, invoices[0].id).outstanding_vnd == 50_000


def test_payment_match_flag_permissions_and_stale_receipt(payment_match_case, monkeypatch):
    case = payment_match_case
    client = case["client"]
    receipt = _receipt(case, "BA-W1-0101 / DEMOFLAG012")
    assert client.get(f"{ROOT}/options", headers=case["auth"]["accountant"]).json() == {"enabled": False}
    assert client.get(f"{ROOT}/options", headers=case["auth"]["cskh"]).status_code == 403
    assert _suggest(case, receipt).status_code == 503
    monkeypatch.setattr(case["settings"], "ai_payment_match_enabled", True)
    assert client.get(f"{ROOT}/options", headers=case["auth"]["director"]).json() == {"enabled": True}
    assert _suggest(case, receipt, actor="cskh").status_code == 403
    assert _suggest(case, (uuid4(), receipt[1], receipt[2])).status_code == 404
    with case["database"].get_session() as session:
        foreign = {"tenant_id": case["tenant"].id, "site_id": case["sites"][1].id, "building_id": case["buildings"][1].id}
        period = AccountingPeriod(**foreign, period_key="2031-01", period_start=date(2031, 1, 1), period_end=date(2031, 1, 31))
        session.add(period)
        session.flush()
        payment = Payment(**foreign, accounting_period_id=period.id, payment_source="BANK_TRANSFER", amount_vnd=50_000,
                          source_reference="BA-W1-0101 / DEMO-SCOPE", receipt_number="DEMO-FOREIGN", received_at=datetime.now(UTC),
                          status="UNMATCHED")
        session.add(payment)
        session.flush()
        outside = UnmatchedPayment(**foreign, payment_id=payment.id, amount_vnd=payment.amount_vnd, reason="Synthetic scope test")
        session.add(outside)
        session.flush()
        foreign_receipt = (outside.id, outside.version, payment.id)
        session.commit()
    assert _suggest(case, foreign_receipt).status_code == 404
    assert _suggest(case, receipt, version=receipt[1] + 1).status_code == 409
    account, periods, _ = case["sources"][0]
    matched = client.post(f"/api/v1/billing/unmatched-payments/{receipt[0]}/match",
                          headers=with_key(case, "accountant", "explicit-ai10-confirmation"),
                          json={"billing_account_id": str(account.id)})
    assert matched.status_code == 200, matched.text
    assert _suggest(case, receipt).status_code == 409
    assert _suggest(case, receipt, version=receipt[1] + 1).status_code == 409
    open_receipt = _receipt(case, "BA-W1-0101 / DEMOPERIOD012")
    with case["database"].get_session() as session:
        session.get(AccountingPeriod, periods[0].id).status = "CLOSED"
        session.commit()
    closed_period = _suggest(case, open_receipt)
    assert closed_period.status_code == 409
    assert closed_period.json()["error"]["code"] == "ERR-ACCOUNTING-PERIOD-CLOSED"
