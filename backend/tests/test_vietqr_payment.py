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
