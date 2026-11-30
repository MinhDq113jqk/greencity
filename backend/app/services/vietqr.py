"""VietQR.vn merchant protocol: https://api.vietqr.vn/vi/api-vietqr-callback."""
from base64 import b32encode, b64decode
from hmac import compare_digest, digest
import re
from secrets import token_bytes

import httpx

from app.core.exceptions import AppError
from app.core.security import create_token, decode_token

TOKEN_SECONDS = 300


def secret_value(field):
    return field.get_secret_value() if field else ""


def require_configuration(settings, tenant_id):
    if (
        not settings.vietqr_enabled or tenant_id is None or settings.vietqr_tenant_id != tenant_id
        or settings.vietqr_service_account_id is None
        or (settings.app_env == "production") != (settings.vietqr_environment == "production")
        or not settings.vietqr_api_username or not secret_value(settings.vietqr_api_password)
        or not re.fullmatch(r"[A-Za-z0-9]{2,16}", settings.vietqr_bank_code)
        or not re.fullmatch(r"[A-Za-z0-9]{1,64}", secret_value(settings.vietqr_bank_account))
        or not re.fullmatch(r"[A-Za-z0-9 .&'-]{1,100}", settings.vietqr_bank_name_on_account)
        or not settings.vietqr_callback_username or ":" in settings.vietqr_callback_username
        or len(secret_value(settings.vietqr_callback_password).encode()) < 32
        or len(secret_value(settings.vietqr_callback_signing_key).encode()) < 32
    ):
        raise AppError("ERR-PAYMENT-NOT-CONFIGURED", "Thanh toán VietQR chưa được cấu hình cho khu đô thị.", 503)


def order_reference():
    return b32encode(token_bytes(8)).decode("ascii").rstrip("=")


def _callback_signing_key(settings):
    secret = secret_value(settings.vietqr_callback_signing_key).encode()
    return digest(secret, b"greencity/vietqr-transaction-sync", "sha256").hex()


def generate_payload(intent, settings):
    base = "https://api.vietqr.org" if settings.vietqr_environment == "production" else "https://dev.vietqr.org"
    body = {
        "bankCode": settings.vietqr_bank_code,
        "bankAccount": intent.vietqr_bank_account,
        "userBankName": settings.vietqr_bank_name_on_account,
        "content": intent.reference,
        "qrType": 0,
        "amount": intent.amount_vnd,
        "orderId": intent.reference,
        "transType": "C",
    }
    try:
        with httpx.Client(base_url=base, timeout=5, follow_redirects=False) as client:
            token = client.post(
                "/vqr/api/token_generate",
                auth=(settings.vietqr_api_username, secret_value(settings.vietqr_api_password)),
                headers={"Content-Type": "application/json"},
            ).raise_for_status().json()["access_token"]
            if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_.~+/=-]{1,8192}", token):
                raise ValueError("Invalid merchant access token")
            result = client.post(
                "/vqr/api/qr/generate-customer", json=body,
                headers={"Authorization": f"Bearer {token}"},
            ).raise_for_status().json()
        payload = result["qrCode"]
        if (result["orderId"] != intent.reference or result["content"] != intent.reference
                or result["bankCode"] != body["bankCode"] or result["bankAccount"] != body["bankAccount"]
                or str(result["amount"]) != str(intent.amount_vnd)
                or not isinstance(payload, str) or not re.fullmatch(r"000201[ -~]{20,994}", payload)):
            raise ValueError("Invalid QR response")
        return payload
    except (httpx.HTTPError, ValueError, TypeError, KeyError):
        raise AppError("ERR-VIETQR-UNAVAILABLE",
                       "Chưa tạo được mã VietQR. Bạn có thể thử lại hoặc thanh toán tại quầy.", 502) from None


def callback_token(settings, authorization):
    scheme, _, encoded = authorization.partition(" ")
    try:
        credentials = b64decode(encoded, validate=True) if scheme.lower() == "basic" and len(encoded) <= 2048 else b""
    except ValueError:
        credentials = b""
    expected = (settings.vietqr_callback_username + ":" + secret_value(settings.vietqr_callback_password)).encode()
    if not compare_digest(credentials, expected):
        raise AppError("ERR-UNAUTHORIZED", "Thông tin xác thực VietQR không hợp lệ.", 401)
    return create_token(
        {"sub": str(settings.vietqr_service_account_id), "aud": "vietqr-transaction-sync"},
        _callback_signing_key(settings), TOKEN_SECONDS,
    )


def verify_callback(settings, authorization):
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() == "bearer":
        claims = decode_token(token, _callback_signing_key(settings))
        if (claims.get("aud") == "vietqr-transaction-sync"
                and claims["sub"] == str(settings.vietqr_service_account_id)):
            return
    raise AppError("ERR-UNAUTHORIZED", "Thông tin xác thực VietQR không hợp lệ.", 401)
