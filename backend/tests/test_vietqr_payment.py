"""Exercise the VietQR merchant and resident flows with a disposable ledger."""
from base64 import b64decode, b64encode
from datetime import UTC, datetime, timedelta
import json
import os
import secrets
from uuid import UUID, uuid4

import httpx
from pydantic import SecretStr
import pytest
import segno
from sqlalchemy import func, select

from app.models.billing import AccountingPeriod, BillingInvoice, Payment, PaymentAllocation
from app.models.resident_portal import PortalPaymentIntent
from app.services import vietqr, vnpay
from test_portal_workflows import post
from test_step1_fee_proration import concurrent_case
from test_steps2_3 import controlled_case, draft, execute, finance, issue, payment

pytestmark = pytest.mark.skipif(os.getenv("GREENCITY_ISOLATED_SECURITY_TESTS") != "1", reason="Disposable PostgreSQL required")


def test_timo_demo_is_scoped_and_leaves_the_ledger_untouched(controlled_case, monkeypatch):
    case = controlled_case
    invoice_id = issue(case, draft(case))["issued_invoice_ids"][0]
    client = case["client"]
    auth = case["auth"]["resident"]
    unit_id = str(case["unit"].id)
    params = {"unit_id": unit_id}
    path = f"/api/v1/portal/payment-demo/{invoice_id}"
    intents = "/api/v1/portal/payment-intents"
    settings = case["settings"]
    make_qr = segno.make_qr
    payloads = []

    def capture_qr(payload):
        payloads.append(payload)
        return make_qr(payload)

    monkeypatch.setattr(segno, "make_qr", capture_qr)
    assert client.get(path, params=params, headers=auth).status_code == 404
    settings.timo_payment_demo_enabled = True
    with case["database"].get_session() as session:
        invoice = session.get(BillingInvoice, UUID(invoice_id))
        amount = invoice.outstanding_vnd
        payment_count = session.scalar(select(func.count()).select_from(Payment))
    assert client.get(path, params=params).status_code == 401
    assert client.get(path, params={"unit_id": str(uuid4())}, headers=auth).status_code == 404
    listed = client.get(intents, params=params, headers=auth)
    assert listed.json()["timo_demo_configured"] is True
    response = client.get(path, params=params, headers=auth)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, no-store"
    demo = response.json()
    assert demo["amount_vnd"] == amount
    assert demo["reference"].startswith("TIMO-")
    assert payloads == [f"GreenCity | Timo by BVBank | {amount} VND | {demo['reference']}"]
    assert demo["qr_image"].startswith("data:image/png;base64,")
    with case["database"].get_session() as session:
        assert session.get(BillingInvoice, UUID(invoice_id)).outstanding_vnd == amount
        assert session.scalar(select(func.count()).select_from(Payment)) == payment_count
        assert session.scalar(select(func.count()).select_from(PortalPaymentIntent).where(
            PortalPaymentIntent.invoice_id == UUID(invoice_id))) == 0
    monkeypatch.setattr(settings, "app_env", "production")
    assert client.get(path, params=params, headers=auth).status_code == 404
    assert not client.get(intents, params=params, headers=auth).json()["timo_demo_configured"]


@pytest.mark.parametrize("scenario", ["confirmed", "amount_mismatch", "paid_at_counter"])
def test_vietqr_creates_an_invoice_qr_and_settles_only_verified_transfers(controlled_case, monkeypatch, scenario):
    case = controlled_case
    settings = case["settings"]
    settings.vietqr_enabled = True
    settings.vietqr_tenant_id = case["tenant"].id
    settings.vietqr_service_account_id = case["maker"].id
    settings.vietqr_api_username = "synthetic-merchant"
    settings.vietqr_api_password = SecretStr(secrets.token_urlsafe(32))
    settings.vietqr_bank_code = "MB"
    settings.vietqr_bank_account = SecretStr("0000000000")
    settings.vietqr_bank_name_on_account = "SYNTHETIC GREEN CITY"
    settings.vietqr_callback_username = "synthetic-vietqr"
    settings.vietqr_callback_password = SecretStr(secrets.token_urlsafe(32))
    settings.vietqr_callback_signing_key = SecretStr(secrets.token_urlsafe(32))
    call_log = []
    vendor_token = secrets.token_urlsafe(32)
    real_client = httpx.Client

    def vendor(request):
        assert request.url.host == "dev.vietqr.org"
        call_log.append(request.url.path)
        if request.url.path == "/vqr/api/token_generate":
            assert request.headers["Authorization"].startswith("Basic ")
            return httpx.Response(200, json={"access_token": vendor_token})
        assert request.headers["Authorization"] == f"Bearer {vendor_token}"
        assert request.url.path == "/vqr/api/qr/generate-customer"
        body = json.loads(request.content)
        assert body["amount"] == total
        assert body["qrType"] == 0 and body["transType"] == "C"
        assert len(body["orderId"]) == 13 and body["content"] == body["orderId"]
        return httpx.Response(200, json={**body, "qrCode": "000201" + ("0123456789" * 12)})

    monkeypatch.setattr(vietqr.httpx, "Client", lambda **kw: real_client(transport=httpx.MockTransport(vendor), **kw))
    invoice_id = issue(case, draft(case))["issued_invoice_ids"][0]
    now = datetime.now(UTC)
    today = now.astimezone(vnpay.VN_TIMEZONE).date()
    with case["database"].get_session() as session:
        total = session.get(BillingInvoice, UUID(invoice_id)).outstanding_vnd
        if not case["period"].period_start <= today <= case["period"].period_end:
            session.add(AccountingPeriod(tenant_id=case["tenant"].id, site_id=case["site"].id,
                building_id=case["building"].id, period_key=today.isoformat(), period_start=today,
                period_end=today, cutoff_at=now + timedelta(days=1)))
            session.commit()
    client = case["client"]
    auth = case["auth"]["resident"]
    portal = "/api/v1/portal"
    unit_id = str(case["unit"].id)
    request = {"invoice_id": invoice_id, "unit_id": unit_id, "provider": "VIETQR", "expected_amount_vnd": total}
    assert post(case, "/payment-intents", {**request, "expected_amount_vnd": total + 1}).status_code == 409
    assert not call_log
    created = post(case, "/payment-intents", request)
    assert created.status_code == 201, created.text
    intent = created.json()
    assert intent["provider"] == "VIETQR" and intent["status"] == "PENDING"
    assert intent["amount_vnd"] == total and intent["transfer_content"] == intent["reference"]
    assert "vietqr_payload" not in intent and "vietqr_bank_account" not in intent
    assert b64decode(intent["qr_image"].split(",", 1)[1]).startswith(b"\x89PNG\r\n\x1a\n")
    assert post(case, "/payment-intents", request).json()["id"] == intent["id"]
    assert call_log == ["/vqr/api/token_generate", "/vqr/api/qr/generate-customer"]
    path = f"{portal}/payment-intents/{intent['id']}"
    assert client.get(path).status_code == 401
    assert client.get(path, headers=auth).json()["payable"] is True
    download = f"{portal}/invoices/{invoice_id}/download"
    assert client.get(download, headers=auth, params={"unit_id": unit_id}).status_code == 409
    assert post(case, f"/payment-intents/{intent['id']}/query", {
        "action": "QUERY", "reason": "Synthetic check", "expected_version": intent["version"], "data": {},
    }).status_code == 409

    if scenario == "paid_at_counter":
        cash = payment(case, total, source="CASH")
        execute(case, finance(case, "ALLOCATE", cash["id"], total, {
            "allocations": [{"invoice_id": invoice_id, "amount_vnd": total}],
        }))
        with case["database"].get_session() as session:
            row = session.get(PortalPaymentIntent, UUID(intent["id"]))
            row.status = "EXPIRED"
            row.expires_at = datetime.now(UTC) - timedelta(seconds=1)
            session.commit()
        assert client.get(path, headers=auth).json()["payable"] is False

    vendor_base = f"{portal}/payments/vietqr"
    token_path = f"{vendor_base}/api/token_generate"
    sync_path = f"{vendor_base}/bank/api/transaction-sync"
    assert client.post(token_path, headers=auth).status_code == 401
    basic = b64encode(f"{settings.vietqr_callback_username}:{settings.vietqr_callback_password.get_secret_value()}".encode())
    token = client.post(token_path, headers={"Authorization": "Basic " + basic.decode()})
    assert token.status_code == 200 and token.json()["expires_in"] == 300
    callback_auth = {"Authorization": "Bearer " + token.json()["access_token"]}
    assert client.get(path, headers=callback_auth).status_code == 401
    transfer = {
        "bankaccount": settings.vietqr_bank_account.get_secret_value(),
        "amount": total - 1 if scenario == "amount_mismatch" else total,
        "transType": "C", "orderId": intent["reference"], "transactionid": uuid4().hex,
        "transactiontime": int(datetime.now(UTC).timestamp() * 1000),
    }
    assert client.post(sync_path, json=transfer, headers=auth).status_code == 401
    assert client.post(sync_path, json={**transfer, "bankaccount": "0000000001"}, headers=callback_auth).status_code == 400
    assert client.post(sync_path, json={**transfer, "orderId": "MISMATCH"}, headers=callback_auth).status_code == 400
    assert client.post(sync_path, json={**transfer, "transType": "D"}, headers=callback_auth).status_code == 400
    callback = client.post(sync_path, json=transfer, headers=callback_auth)
    assert callback.status_code == 200 and callback.json()["object"]["reftransactionid"] == intent["id"]
    assert client.post(sync_path, json=transfer, headers=callback_auth).json() == callback.json()
    assert client.post(sync_path, json={**transfer, "transactionid": uuid4().hex}, headers=callback_auth).status_code == 409

    status = client.get(path, headers=auth).json()
    assert status["status"] == ("RECONCILIATION" if scenario == "amount_mismatch" else "PAID")
    assert status["payable"] is False
    with case["database"].get_session() as session:
        receipts = session.scalars(select(Payment).where(
            Payment.source_reference == f"VIETQR:{transfer['transactionid']}")).all()
        assert len(receipts) == (0 if scenario == "amount_mismatch" else 1)
        if receipts:
            assert receipts[0].amount_vnd == total
            assert receipts[0].status == ("OVERPAID" if scenario == "paid_at_counter" else "ALLOCATED")
            assert session.scalar(select(func.count()).select_from(PaymentAllocation).where(
                PaymentAllocation.billing_invoice_id == UUID(invoice_id))) == 1
    assert client.get(download, headers=auth, params={"unit_id": unit_id}).status_code == (409 if scenario == "amount_mismatch" else 200)


def test_multi_invoice_and_partial_vietqr_intents_settle_and_enrich_ar(controlled_case, monkeypatch):
    from datetime import date
    from app.models.account import Account, AccountRole
    from app.models.building import Building
    from auth_test_support import mint_session_token

    case = controlled_case
    settings = case["settings"]
    settings.vietqr_enabled = True
    settings.vietqr_tenant_id = case["tenant"].id
    settings.vietqr_service_account_id = case["maker"].id
    settings.vietqr_api_username = "synthetic-merchant"
    settings.vietqr_api_password = SecretStr(secrets.token_urlsafe(32))
    settings.vietqr_bank_code = "MB"
    settings.vietqr_bank_account = SecretStr("0000000000")
    settings.vietqr_bank_name_on_account = "SYNTHETIC GREEN CITY"
    settings.vietqr_callback_username = "synthetic-vietqr"
    settings.vietqr_callback_password = SecretStr(secrets.token_urlsafe(32))
    settings.vietqr_callback_signing_key = SecretStr(secrets.token_urlsafe(32))
    vendor_token = secrets.token_urlsafe(32)
    real_client = httpx.Client

    def vendor(request):
        if request.url.path == "/vqr/api/token_generate":
            return httpx.Response(200, json={"access_token": vendor_token})
        body = json.loads(request.content)
        return httpx.Response(200, json={**body, "qrCode": "000201" + ("0123456789" * 12)})

    monkeypatch.setattr(vietqr.httpx, "Client", lambda **kw: real_client(transport=httpx.MockTransport(vendor), **kw))

    first_invoice_id = issue(case, draft(case))["issued_invoice_ids"][0]
    now = datetime.now(UTC)
    today = now.astimezone(vnpay.VN_TIMEZONE).date()
    with case["database"].get_session() as session:
        inv1 = session.get(BillingInvoice, UUID(first_invoice_id))
        inv1.due_on = date(2026, 10, 15)
        inv2 = BillingInvoice(
            tenant_id=case["tenant"].id,
            site_id=case["site"].id,
            building_id=case["building"].id,
            billing_account_id=case["billing_account"].id,
            billing_run_id=inv1.billing_run_id,
            accounting_period_id=case["period"].id,
            invoice_number="INV-PHASE2-002",
            supplemental=True,
            issued_on=date(2026, 10, 10),
            due_on=date(2026, 10, 25),
            status="ISSUED",
            total_vnd=200_000,
            outstanding_vnd=200_000,
        )
        session.add(inv2)
        session.flush()
        from app.models.billing import ArLedgerEntry
        session.add(ArLedgerEntry(
            tenant_id=case["tenant"].id,
            site_id=case["site"].id,
            building_id=case["building"].id,
            billing_account_id=case["billing_account"].id,
            accounting_period_id=case["period"].id,
            entry_type="INVOICE_ISSUED",
            source_type="INVOICE",
            source_id=inv2.id,
            debit_vnd=200_000,
            credit_vnd=0,
            effective_at=now,
            created_by_id=case["maker"].id,
        ))
        second_invoice_id = str(inv2.id)
        inv1_total = inv1.outstanding_vnd
        combined_total = inv1_total + 200_000
        other_building = Building(site_id=case["site"].id, code="OTHER-P2", name="Tòa Phụ P2")
        cskh_only = Account(tenant_id=case["tenant"].id, username="cskh_p2_" + uuid4().hex[:8],
                            full_name="CSKH Only", hashed_password="token-only-test-account")
        scoped_acc = Account(tenant_id=case["tenant"].id, username="acc_b1_" + uuid4().hex[:8],
                             full_name="Scoped Accountant", hashed_password="token-only-test-account")
        session.add_all([other_building, cskh_only, scoped_acc])
        session.flush()
        session.add_all([
            AccountRole(account_id=cskh_only.id, site_id=case["site"].id, role="cskh", building_id=case["building"].id),
            AccountRole(account_id=scoped_acc.id, site_id=case["site"].id, role="accountant", building_id=case["building"].id),
        ])
        other_building_id = str(other_building.id)
        cskh_only_id = cskh_only.id
        scoped_acc_id = scoped_acc.id
        if not case["period"].period_start <= today <= case["period"].period_end:
            session.add(AccountingPeriod(tenant_id=case["tenant"].id, site_id=case["site"].id,
                building_id=case["building"].id, period_key=today.isoformat(), period_start=today,
                period_end=today, cutoff_at=now + timedelta(days=1)))
        session.commit()

    client = case["client"]
    unit_id = str(case["unit"].id)
    partial_pay = inv1_total + 50_000

    # Reject amount exceeding total selected outstanding or boolean money
    over_req = {
        "unit_id": unit_id,
        "invoice_ids": [second_invoice_id, first_invoice_id],
        "provider": "VIETQR",
        "expected_amount_vnd": combined_total,
        "amount_vnd": combined_total + 1,
    }
    assert post(case, "/payment-intents", over_req).status_code == 422
    assert post(case, "/payment-intents", {**over_req, "amount_vnd": True}).status_code == 422

    # Create partial multi-invoice VietQR intent (reversed input order -> canonical due_on order!)
    partial_req = {
        "unit_id": unit_id,
        "invoice_ids": [second_invoice_id, first_invoice_id],
        "provider": "VIETQR",
        "expected_amount_vnd": combined_total,
        "amount_vnd": partial_pay,
    }
    created = post(case, "/payment-intents", partial_req)
    assert created.status_code == 201, created.text
    intent = created.json()
    assert intent["amount_vnd"] == partial_pay
    assert intent["allow_partial"] is True
    assert intent["invoice_ids"] == [first_invoice_id, second_invoice_id]
    assert intent["invoice_id"] == first_invoice_id

    # Overlapping invoice with different amount/scope is blocked while pending
    conflict = post(case, "/payment-intents", {
        "unit_id": unit_id, "invoice_id": second_invoice_id, "provider": "VIETQR", "expected_amount_vnd": 200_000,
    })
    assert conflict.status_code == 409 and conflict.json()["error"]["code"] == "ERR-PAYMENT-PENDING"

    # Confirm VietQR bank transfer -> settles inv1 completely and 50,000 VND of inv2!
    basic = b64encode(f"{settings.vietqr_callback_username}:{settings.vietqr_callback_password.get_secret_value()}".encode())
    token = client.post("/api/v1/portal/payments/vietqr/api/token_generate", headers={"Authorization": "Basic " + basic.decode()}).json()["access_token"]
    callback_auth = {"Authorization": "Bearer " + token}
    sync = client.post("/api/v1/portal/payments/vietqr/bank/api/transaction-sync", headers=callback_auth, json={
        "bankaccount": settings.vietqr_bank_account.get_secret_value(),
        "amount": partial_pay,
        "transType": "C",
        "orderId": intent["reference"],
        "transactionid": uuid4().hex,
        "transactiontime": int(datetime.now(UTC).timestamp() * 1000),
    })
    assert sync.status_code == 200, sync.text

    with case["database"].get_session() as session:
        refreshed_1 = session.get(BillingInvoice, UUID(first_invoice_id))
        refreshed_2 = session.get(BillingInvoice, UUID(second_invoice_id))
        assert refreshed_1.status == "PAID" and refreshed_1.outstanding_vnd == 0
        assert refreshed_2.status == "PARTIALLY_PAID" and refreshed_2.outstanding_vnd == 150_000

    # Verify building-scoped & enriched AR endpoint + 1-step CREDIT_USE submission
    ar_resp = client.get("/api/v1/portal/finance/ar", params={"building_id": str(case["building"].id)}, headers=case["auth"]["accountant"])
    assert ar_resp.status_code == 200, ar_resp.text
    ar_data = ar_resp.json()
    inv2_ar = next(item for item in ar_data["items"] if item["id"] == second_invoice_id)
    assert inv2_ar["unit_number"] == case["unit"].unit_number
    assert inv2_ar["building_name"] == case["building"].name
    assert inv2_ar["account_number"] == case["billing_account"].account_number
    assert inv2_ar["outstanding_vnd"] == 150_000
    ar_other = client.get("/api/v1/portal/finance/ar", params={"building_id": other_building_id}, headers=case["auth"]["accountant"])
    assert ar_other.status_code == 200 and ar_other.json()["items"] == []
    cskh_headers = {"Authorization": "Bearer " + mint_session_token(
        case["database"], cskh_only_id, case["settings"].auth_secret(), claims={"active_site_id": str(case["site"].id)},
    )}
    scoped_acc_headers = {"Authorization": "Bearer " + mint_session_token(
        case["database"], scoped_acc_id, case["settings"].auth_secret(), claims={"active_site_id": str(case["site"].id)},
    )}
    # Non-finance staff role receives consistent 403 regardless of whether building_id exists (no existence oracle)
    assert client.get("/api/v1/portal/finance/ar", params={"building_id": str(case["building"].id)}, headers=cskh_headers).status_code == 403
    assert client.get("/api/v1/portal/finance/ar", params={"building_id": str(uuid4())}, headers=cskh_headers).status_code == 403
    # Building-scoped accountant can access granted building (200) and gets 404 on ungranted building
    assert client.get("/api/v1/portal/finance/ar", params={"building_id": str(case["building"].id)}, headers=scoped_acc_headers).status_code == 200
    assert client.get("/api/v1/portal/finance/ar", params={"building_id": other_building_id}, headers=scoped_acc_headers).status_code == 404

    # Create an overpayment credit via cash payment + allocation, then 1-step submit CREDIT_USE!
    cash = payment(case, 200_000, source="CASH")
    execute(case, finance(case, "ALLOCATE", cash["id"], 100_000, {
        "allocations": [{"invoice_id": second_invoice_id, "amount_vnd": 100_000}],
    }))
    ar_after_overpay = client.get("/api/v1/portal/finance/ar", params={"building_id": str(case["building"].id)}, headers=case["auth"]["accountant"]).json()
    assert ar_after_overpay["open_credits_vnd"] == 100_000

    options = client.get("/api/v1/portal/finance/options", headers=case["auth"]["accountant"]).json()
    credit_row = next(c for c in options["credits"] if c["payment_id"] == cash["id"] and c["status"] == "OPEN")
    credit_cmd_body = {
        "kind": "CREDIT_USE",
        "period_id": str(case["period"].id),
        "target_id": credit_row["id"],
        "amount_vnd": 50_000,
        "reason": "Bù trừ phần nợ còn lại của hóa đơn bổ sung",
        "evidence_reference": cash["receipt_number"],
        "data": {"allocations": [{"invoice_id": second_invoice_id, "amount_vnd": 50_000}]},
    }
    preview = post(case, "/finance/commands/preview", credit_cmd_body, "accountant")
    assert preview.status_code == 200, preview.text
    submitted = post(case, "/finance/commands", {
        **credit_cmd_body,
        "expected_hash": preview.json()["calculation_hash"],
        "submit_for_approval": True,
    }, "accountant")
    assert submitted.status_code == 201, submitted.text
    assert submitted.json()["status"] == "SUBMITTED"
    dup = post(case, "/finance/commands", {
        **credit_cmd_body,
        "expected_hash": preview.json()["calculation_hash"],
        "submit_for_approval": True,
    }, "accountant")
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "ERR-CREDIT-USE-IN-PROGRESS"
    # Manual DRAFT -> SUBMIT on the same OverpaymentCredit is also blocked while another CREDIT_USE is active
    draft_dup = post(case, "/finance/commands", credit_cmd_body, "accountant")
    assert draft_dup.status_code == 201 and draft_dup.json()["status"] == "DRAFT"
    submit_dup = post(case, f"/finance/commands/{draft_dup.json()['id']}/actions", {
        "action": "SUBMIT", "reason": "Thử trình trùng", "expected_version": 1, "data": {},
    }, "accountant")
    assert submit_dup.status_code == 409 and submit_dup.json()["error"]["code"] == "ERR-CREDIT-USE-IN-PROGRESS"


def test_phase3_auto_match_batch_reminders_and_ar_export(controlled_case):
    from io import BytesIO
    from openpyxl import load_workbook
    from app.models.account import Account, AccountRole
    from app.models.billing import ArLedgerEntry, UnmatchedPayment
    from app.models.building import Building
    from app.models.financial_control import ArCase
    from auth_test_support import mint_session_token
    from app.services.portal_finance import business_date

    case = controlled_case
    first_invoice_id = issue(case, draft(case))["issued_invoice_ids"][0]
    today = business_date()
    now = datetime.now(UTC)

    with case["database"].get_session() as session:
        inv1 = session.get(BillingInvoice, UUID(first_invoice_id))
        inv1.due_on = today + timedelta(days=2)
        inv1_number = inv1.invoice_number
        inv1_total = inv1.outstanding_vnd
        account_number = case["billing_account"].account_number

        inv2 = BillingInvoice(
            tenant_id=case["tenant"].id,
            site_id=case["site"].id,
            building_id=case["building"].id,
            billing_account_id=case["billing_account"].id,
            billing_run_id=inv1.billing_run_id,
            accounting_period_id=case["period"].id,
            invoice_number="INV-P3-" + uuid4().hex[:8].upper(),
            supplemental=True,
            status="ISSUED",
            issued_on=today - timedelta(days=25),
            due_on=today - timedelta(days=10),
            total_vnd=200_000,
            outstanding_vnd=200_000,
            responsibility_snapshot=inv1.responsibility_snapshot,
        )
        session.add(inv2)
        session.flush()
        inv2_number = inv2.invoice_number
        session.add(ArLedgerEntry(
            tenant_id=case["tenant"].id,
            site_id=case["site"].id,
            building_id=case["building"].id,
            billing_account_id=case["billing_account"].id,
            accounting_period_id=case["period"].id,
            entry_type="INVOICE_ISSUED",
            source_type="INVOICE",
            source_id=inv2.id,
            debit_vnd=200_000,
            credit_vnd=0,
            effective_at=now,
            created_by_id=case["maker"].id,
        ))
        second_invoice_id = str(inv2.id)

        other_building = Building(site_id=case["site"].id, code="OTHER-P3", name="Tòa Phụ P3")
        cskh_only = Account(tenant_id=case["tenant"].id, username="cskh_p3_" + uuid4().hex[:8],
                            full_name="CSKH P3", hashed_password="token-only-test-account")
        scoped_acc = Account(tenant_id=case["tenant"].id, username="acc_p3_" + uuid4().hex[:8],
                             full_name="Scoped Acc P3", hashed_password="token-only-test-account")
        session.add_all([other_building, cskh_only, scoped_acc])
        session.flush()
        session.add_all([
            AccountRole(account_id=cskh_only.id, site_id=case["site"].id, role="cskh", building_id=case["building"].id),
            AccountRole(account_id=scoped_acc.id, site_id=case["site"].id, role="accountant", building_id=case["building"].id),
        ])
        other_building_id = str(other_building.id)
        cskh_only_id = cskh_only.id
        scoped_acc_id = scoped_acc.id
        session.commit()

    client = case["client"]
    cskh_headers = {"Authorization": "Bearer " + mint_session_token(
        case["database"], cskh_only_id, case["settings"].auth_secret(), claims={"active_site_id": str(case["site"].id)},
    )}
    scoped_acc_headers = {"Authorization": "Bearer " + mint_session_token(
        case["database"], scoped_acc_id, case["settings"].auth_secret(), claims={"active_site_id": str(case["site"].id)},
    )}

    # 1. Create 3 unmatched payments: 2 unambiguous (account_number & invoice_number) + 1 ambiguous
    def create_unmatched(ref: str, amount: int):
        tag = uuid4().hex[:8].upper()
        resp = client.post(
            "/api/v1/billing/payments",
            headers={**case["auth"]["accountant"], "Idempotency-Key": f"unmatched-{tag}"},
            json={
                "building_id": str(case["building"].id),
                "accounting_period_id": str(case["period"].id),
                "payment_source": "BANK_TRANSFER",
                "source_reference": ref,
                "receipt_number": f"UNM-{tag}",
                "amount_vnd": amount,
                "received_at": datetime.now(UTC).isoformat(),
            },
        )
        assert resp.status_code == 201, resp.text
        return resp.json()

    p_acc = create_unmatched(f"Chuyen khoan tai khoan phi {account_number}", 50_000)
    p_inv = create_unmatched(f"Thanh toan hoa don {inv1_number}", 40_000)
    p_amb = create_unmatched("Chuyen khoan dich vu khong ghi can ho", 30_000)

    # RBAC checks for auto-match
    assert client.post("/api/v1/billing/unmatched-payments/auto-match",
                       headers={**case["auth"]["resident"], "Idempotency-Key": "am-res"}, json={}).status_code == 403
    assert client.post("/api/v1/billing/unmatched-payments/auto-match",
                       headers={**cskh_headers, "Idempotency-Key": "am-cskh"}, json={}).status_code == 403
    assert client.post("/api/v1/billing/unmatched-payments/auto-match",
                       headers={**scoped_acc_headers, "Idempotency-Key": "am-other"},
                       json={"building_id": other_building_id}).status_code == 404

    # Dry-run auto-match: previews 2 matches and leaves DB untouched
    am_preview = client.post(
        "/api/v1/billing/unmatched-payments/auto-match",
        headers={**case["auth"]["accountant"], "Idempotency-Key": "am-dry-1"},
        json={"building_id": str(case["building"].id), "dry_run": True},
    )
    assert am_preview.status_code == 200, am_preview.text
    assert am_preview.json()["matched_count"] == 2
    assert am_preview.json()["skipped_count"] == 1
    with case["database"].get_session() as session:
        assert session.scalar(select(func.count()).select_from(UnmatchedPayment).where(
            UnmatchedPayment.building_id == case["building"].id, UnmatchedPayment.status == "OPEN",
        )) == 3

    # Execute auto-match + verify idempotent replay
    am_exec = client.post(
        "/api/v1/billing/unmatched-payments/auto-match",
        headers={**case["auth"]["accountant"], "Idempotency-Key": "am-exec-1"},
        json={"building_id": str(case["building"].id), "dry_run": False},
    )
    assert am_exec.status_code == 200, am_exec.text
    am_body = am_exec.json()
    assert am_body["matched_count"] == 2
    assert am_body["skipped_count"] == 1
    assert {item["payment_id"] for item in am_body["items"]} == {p_acc["id"], p_inv["id"]}

    am_replay = client.post(
        "/api/v1/billing/unmatched-payments/auto-match",
        headers={**case["auth"]["accountant"], "Idempotency-Key": "am-exec-1"},
        json={"building_id": str(case["building"].id), "dry_run": False},
    )
    assert am_replay.status_code == 200 and am_replay.json() == am_body

    with case["database"].get_session() as session:
        assert session.get(Payment, UUID(p_acc["id"])).status == "RECEIVED"
        assert session.get(Payment, UUID(p_inv["id"])).status == "RECEIVED"
        assert session.get(Payment, UUID(p_amb["id"])).status == "UNMATCHED"

    # 1-step submit ALLOCATE on auto-matched receipt (Maker-Checker preserved as SUBMITTED)
    alloc_body = {
        "kind": "ALLOCATE",
        "period_id": str(case["period"].id),
        "target_id": p_acc["id"],
        "amount_vnd": 50_000,
        "reason": "Phân bổ biên lai khớp chuẩn tự động",
        "evidence_reference": p_acc["receipt_number"],
        "data": {"allocations": [{"invoice_id": second_invoice_id, "amount_vnd": 50_000}]},
    }
    alloc_preview = post(case, "/finance/commands/preview", alloc_body, "accountant")
    assert alloc_preview.status_code == 200, alloc_preview.text
    alloc_submit = post(case, "/finance/commands", {
        **alloc_body,
        "expected_hash": alloc_preview.json()["calculation_hash"],
        "submit_for_approval": True,
    }, "accountant")
    assert alloc_submit.status_code == 201 and alloc_submit.json()["status"] == "SUBMITTED"

    # 2. Record a dispute (with formula-like prefix AND ASCII control chars to test CSV/XLSX formula + XML sanitization) & run batch reminders
    dispute = post(case, "/finance/ar", {
        "invoice_id": second_invoice_id,
        "kind": "DISPUTE",
        "amount_vnd": 50_000,
        "reason": "=SUM(A1:A5) Đề nghị\x07\x0b kiểm tra lại chỉ số nước",
    }, "resident")
    assert dispute.status_code == 201, dispute.text

    assert client.post("/api/v1/portal/finance/ar/batch-reminders",
                       headers={**case["auth"]["resident"], "Idempotency-Key": "br-res"},
                       json={"reason": "Nhắc thanh toán"}).status_code == 403
    assert client.post("/api/v1/portal/finance/ar/batch-reminders",
                       headers={**cskh_headers, "Idempotency-Key": "br-cskh"},
                       json={"reason": "Nhắc thanh toán"}).status_code == 403
    assert client.post("/api/v1/portal/finance/ar/batch-reminders",
                       headers={**scoped_acc_headers, "Idempotency-Key": "br-other"},
                       json={"building_id": other_building_id, "reason": "Nhắc thanh toán"}).status_code == 404

    # Preview OVERDUE reminders (excludes disputed 50,000 -> 150,000 net collectible; skips DUE_SOON inv1)
    br_preview = client.post(
        "/api/v1/portal/finance/ar/batch-reminders",
        headers={**case["auth"]["accountant"], "Idempotency-Key": "br-dry-1"},
        json={
            "building_id": str(case["building"].id),
            "stage": "OVERDUE",
            "min_days_overdue": 1,
            "include_disputed": False,
            "cooldown_days": 3,
            "reason": "Nhắc thanh toán phí dịch vụ quá hạn",
            "dry_run": True,
        },
    )
    assert br_preview.status_code == 200, br_preview.text
    assert br_preview.json()["eligible_count"] == 1
    assert br_preview.json()["created_count"] == 0
    assert br_preview.json()["total_reminded_vnd"] == 150_000

    # Send OVERDUE reminders + verify idempotent replay + anti-spam cooldown on subsequent batch
    br_send = client.post(
        "/api/v1/portal/finance/ar/batch-reminders",
        headers={**case["auth"]["accountant"], "Idempotency-Key": "br-send-1"},
        json={
            "building_id": str(case["building"].id),
            "stage": "OVERDUE",
            "min_days_overdue": 1,
            "include_disputed": False,
            "cooldown_days": 3,
            "reason": "Nhắc thanh toán phí dịch vụ quá hạn",
            "dry_run": False,
        },
    )
    assert br_send.status_code == 200, br_send.text
    assert br_send.json()["created_count"] == 1
    assert br_send.json()["total_reminded_vnd"] == 150_000

    br_replay = client.post(
        "/api/v1/portal/finance/ar/batch-reminders",
        headers={**case["auth"]["accountant"], "Idempotency-Key": "br-send-1"},
        json={
            "building_id": str(case["building"].id),
            "stage": "OVERDUE",
            "min_days_overdue": 1,
            "include_disputed": False,
            "cooldown_days": 3,
            "reason": "Nhắc thanh toán phí dịch vụ quá hạn",
            "dry_run": False,
        },
    )
    assert br_replay.status_code == 200 and br_replay.json() == br_send.json()

    br_cooldown = client.post(
        "/api/v1/portal/finance/ar/batch-reminders",
        headers={**case["auth"]["accountant"], "Idempotency-Key": "br-send-2"},
        json={
            "building_id": str(case["building"].id),
            "stage": "OVERDUE",
            "min_days_overdue": 1,
            "include_disputed": False,
            "cooldown_days": 3,
            "reason": "Nhắc lại ngay trong thời gian giãn cách",
            "dry_run": False,
        },
    )
    assert br_cooldown.status_code == 200, br_cooldown.text
    assert br_cooldown.json()["created_count"] == 0
    assert br_cooldown.json()["skipped_cooldown_count"] == 1

    # Send DUE_SOON reminder for inv1 (due in 2 days)
    br_due_soon = client.post(
        "/api/v1/portal/finance/ar/batch-reminders",
        headers={**case["auth"]["accountant"], "Idempotency-Key": "br-due-soon-1"},
        json={
            "building_id": str(case["building"].id),
            "stage": "DUE_SOON",
            "due_within_days": 3,
            "include_disputed": False,
            "cooldown_days": 3,
            "reason": "Nhắc hóa đơn sắp đến hạn thanh toán",
            "dry_run": False,
        },
    )
    assert br_due_soon.status_code == 200, br_due_soon.text
    assert br_due_soon.json()["created_count"] == 1
    assert br_due_soon.json()["total_reminded_vnd"] == inv1_total

    with case["database"].get_session() as session:
        reminder_count = session.scalar(select(func.count()).select_from(ArCase).where(
            ArCase.building_id == case["building"].id, ArCase.kind == "REMINDER",
        ))
        assert reminder_count == 2

    # 3. Export AR Aging (.xlsx & .csv) with RBAC + formula-injection sanitization
    assert client.get("/api/v1/portal/finance/ar/export", headers=case["auth"]["resident"]).status_code == 403
    assert client.get("/api/v1/portal/finance/ar/export", headers=cskh_headers).status_code == 403
    assert client.get("/api/v1/portal/finance/ar/export",
                      params={"building_id": other_building_id}, headers=scoped_acc_headers).status_code == 404

    xlsx_resp = client.get(
        "/api/v1/portal/finance/ar/export",
        params={"building_id": str(case["building"].id), "file_format": "xlsx"},
        headers=case["auth"]["accountant"],
    )
    assert xlsx_resp.status_code == 200
    assert xlsx_resp.headers["cache-control"] == "private, no-store"
    assert xlsx_resp.headers["x-content-type-options"] == "nosniff"
    assert ".xlsx" in xlsx_resp.headers["content-disposition"]
    wb = load_workbook(BytesIO(xlsx_resp.content))
    assert wb.sheetnames == ["Tong_hop_tuoi_no", "Chi_tiet_cong_no", "Ho_so_theo_doi"]
    detail_rows = list(wb["Chi_tiet_cong_no"].iter_rows(values_only=True))
    exported_invoices = {row[3] for row in detail_rows[1:]}
    assert {inv1_number, inv2_number} <= exported_invoices
    case_reasons = [str(row[6] or "") for row in list(wb["Ho_so_theo_doi"].iter_rows(values_only=True))[1:]]
    assert any(r.startswith("'=SUM(A1:A5) Đề nghị kiểm tra") and "\x07" not in r and "\x0b" not in r for r in case_reasons)

    # Filtered XLSX export (bucket=1_30) keeps Ho_so_theo_doi strictly aligned with exported rows (excludes inv1 cases)
    xlsx_filtered = client.get(
        "/api/v1/portal/finance/ar/export",
        params={"building_id": str(case["building"].id), "bucket": "1_30", "file_format": "xlsx"},
        headers=case["auth"]["accountant"],
    )
    assert xlsx_filtered.status_code == 200
    wb_filtered = load_workbook(BytesIO(xlsx_filtered.content))
    filtered_case_invoices = {row[1] for row in list(wb_filtered["Ho_so_theo_doi"].iter_rows(values_only=True))[1:]}
    assert inv2_number in filtered_case_invoices
    assert inv1_number not in filtered_case_invoices

    csv_resp = client.get(
        "/api/v1/portal/finance/ar/export",
        params={"building_id": str(case["building"].id), "bucket": "1_30", "file_format": "csv"},
        headers=case["auth"]["accountant"],
    )
    assert csv_resp.status_code == 200
    csv_text = csv_resp.content.decode("utf-8")
    assert csv_text.startswith("\ufeff")
    assert inv2_number in csv_text
    assert inv1_number not in csv_text

    # 4. Malformed legacy responsibility_snapshot is safely skipped (never 500) + post-revocation idempotency replay RBAC
    with case["database"].get_session() as session:
        inv_bad = BillingInvoice(
            tenant_id=case["tenant"].id,
            site_id=case["site"].id,
            building_id=case["building"].id,
            billing_account_id=case["billing_account"].id,
            billing_run_id=session.get(BillingInvoice, UUID(first_invoice_id)).billing_run_id,
            accounting_period_id=case["period"].id,
            invoice_number="INV-P3-BAD-" + uuid4().hex[:6].upper(),
            supplemental=True,
            status="ISSUED",
            issued_on=today - timedelta(days=15),
            due_on=today - timedelta(days=5),
            total_vnd=80_000,
            outstanding_vnd=80_000,
            responsibility_snapshot={"episodes": [{"person_id": "not-a-valid-uuid"}]},
        )
        session.add(inv_bad)
        session.commit()

    p_scoped = create_unmatched(f"Tai khoan phi {account_number}", 35_000)
    scoped_am = client.post(
        "/api/v1/billing/unmatched-payments/auto-match",
        headers={**scoped_acc_headers, "Idempotency-Key": "scoped-am-replay-1"},
        json={"dry_run": False},
    )
    assert scoped_am.status_code == 200 and scoped_am.json()["matched_count"] == 1
    assert scoped_am.json()["items"][0]["payment_id"] == p_scoped["id"]

    scoped_br = client.post(
        "/api/v1/portal/finance/ar/batch-reminders",
        headers={**scoped_acc_headers, "Idempotency-Key": "scoped-br-replay-1"},
        json={"stage": "OVERDUE", "min_days_overdue": 1, "cooldown_days": 0, "reason": "Nhắc nợ theo phân quyền tòa", "dry_run": False},
    )
    assert scoped_br.status_code == 200
    assert scoped_br.json()["created_count"] == 1
    assert scoped_br.json()["skipped_missing_liability_count"] == 1

    # Reassign scoped_acc from case["building"] to other_building -> replaying building_id=None keys MUST return 404!
    with case["database"].get_session() as session:
        role_row = session.scalar(select(AccountRole).where(AccountRole.account_id == scoped_acc_id))
        role_row.building_id = UUID(other_building_id)
        session.commit()

    replayed_am_revoked = client.post(
        "/api/v1/billing/unmatched-payments/auto-match",
        headers={**scoped_acc_headers, "Idempotency-Key": "scoped-am-replay-1"},
        json={"dry_run": False},
    )
    assert replayed_am_revoked.status_code == 404

    replayed_br_revoked = client.post(
        "/api/v1/portal/finance/ar/batch-reminders",
        headers={**scoped_acc_headers, "Idempotency-Key": "scoped-br-replay-1"},
        json={"stage": "OVERDUE", "min_days_overdue": 1, "cooldown_days": 0, "reason": "Nhắc nợ theo phân quyền tòa", "dry_run": False},
    )
    assert replayed_br_revoked.status_code == 404
