from __future__ import annotations

from datetime import timedelta
from io import BytesIO
import os
from pathlib import Path
import secrets
from unittest.mock import Mock
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from PIL import Image
import pytest
from sqlalchemy import update

from app.core.config import Settings
from app.core.database import Database
from app.core.security import hash_password
from app.main import create_app
from app.models.account import Account, AccountRole
from app.models.auth_session import AuthSession
from app.models.commercial_business import CommercialDocument
from app.models.property import PropertyNode
from app.services.commercial_business import business_date
from app.services.r2 import utc_now
from auth_test_support import mint_session_token
from test_commercial_business import MINIMAL_PDF, _headers, commercial_env

REPO_ROOT = Path(__file__).resolve().parents[2]
INTEGRATION_ONLY = pytest.mark.skipif(
    os.getenv("GREENCITY_ISOLATED_SECURITY_TESTS") != "1",
    reason="Run scripts.test_isolated on disposable PostgreSQL cluster",
)


def _unit_settings(**kwargs) -> Settings:
    kwargs.setdefault("database_ssl_root_cert", None)
    return Settings(
        _env_file=None,
        database_url="postgresql://fixture:secret@db.invalid:5432/testdb?sslmode=require",
        secret_key=secrets.token_urlsafe(32),
        **kwargs,
    )


def _make_detail_png_bytes() -> bytes:
    img = Image.new("RGB", (420, 420), color=(245, 245, 245))
    pixels = img.load()
    for y in range(20, 400, 6):
        for x in range(20, 400):
            if (x + y) % 5 == 0:
                pixels[x, y] = (15, 25, 35)
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_production_disables_openapi_and_attaches_private_headers_to_all_api_routes():
    dev_db = Mock(spec=Database)
    dev_app = create_app(_unit_settings(app_env="development"), dev_db)
    with TestClient(dev_app) as dev_client:
        for doc_path in ("/docs", "/redoc", "/openapi.json"):
            assert dev_client.get(doc_path).status_code == 200
        health_res = dev_client.get("/api/v1/health")
        assert health_res.status_code == 200
        assert health_res.headers["cache-control"] == "private, no-store"
        assert health_res.headers["pragma"] == "no-cache"
        assert health_res.headers["expires"] == "0"
        assert health_res.headers["x-content-type-options"] == "nosniff"
        assert health_res.headers["referrer-policy"] == "no-referrer"

        unauth_billing = dev_client.get("/api/v1/billing/accounts")
        assert unauth_billing.status_code == 401
        assert unauth_billing.headers["cache-control"] == "private, no-store"
        assert unauth_billing.headers["x-content-type-options"] == "nosniff"
        assert unauth_billing.headers["referrer-policy"] == "no-referrer"

    prod_db = Mock(spec=Database)
    prod_settings = Settings(
        _env_file=None,
        app_env="production",
        database_url="postgresql://fixture:secret@db.invalid:5432/testdb?sslmode=verify-full",
        secret_key=secrets.token_urlsafe(32),
        cors_origins=["https://greencity.example"],
    )
    prod_app = create_app(prod_settings, prod_db)
    with TestClient(prod_app) as prod_client:
        for doc_path in ("/docs", "/redoc", "/openapi.json"):
            assert prod_client.get(doc_path).status_code == 404


def test_infrastructure_caddyfile_csp_and_compose_demo_payment_lock():
    caddy_text = (REPO_ROOT / "deploy" / "caddy" / "Caddyfile").read_text(encoding="utf-8")
    assert "Content-Security-Policy" in caddy_text
    assert "default-src 'self'" in caddy_text
    assert "script-src 'self'" in caddy_text
    assert "object-src 'none'" in caddy_text
    assert "frame-ancestors 'none'" in caddy_text

    compose_text = (REPO_ROOT / "deploy" / "compose.yml").read_text(encoding="utf-8")
    assert 'TIMO_PAYMENT_DEMO_ENABLED: "false"' in compose_text


@pytest.mark.integration
@INTEGRATION_ONLY
def test_commercial_options_and_site_wide_policy_privilege_boundary(commercial_env):
    c = commercial_env["client"]
    db = commercial_env["db"]
    secret = commercial_env["secret"]
    tenant = commercial_env["tenant"]
    site = commercial_env["site"]
    b1 = commercial_env["b1"]
    b2 = commercial_env["b2"]
    tok_comm_b1 = commercial_env["tok_comm"]
    tok_dir_b1 = commercial_env["tok_director"]
    tok_cskh_b1 = commercial_env["tok_cskh"]
    today = business_date()

    with db.get_session() as s:
        pwd = hash_password(secrets.token_urlsafe(24))
        site_comm = Account(
            tenant_id=tenant.id,
            username=f"site_comm_{uuid4().hex[:6]}",
            full_name="Site Commercial Manager",
            hashed_password=pwd,
            is_active=True,
        )
        site_dir = Account(
            tenant_id=tenant.id,
            username=f"site_dir_{uuid4().hex[:6]}",
            full_name="Site Director",
            hashed_password=pwd,
            is_active=True,
        )
        b2_comm = Account(
            tenant_id=tenant.id,
            username=f"b2_comm_{uuid4().hex[:6]}",
            full_name="B2 Commercial Manager",
            hashed_password=pwd,
            is_active=True,
        )
        s.add_all([site_comm, site_dir, b2_comm])
        s.flush()
        s.add_all(
            [
                AccountRole(account_id=site_comm.id, role="commercial_manager", site_id=site.id, building_id=None),
                AccountRole(account_id=site_dir.id, role="director", site_id=site.id, building_id=None),
                AccountRole(account_id=b2_comm.id, role="commercial_manager", site_id=site.id, building_id=b2.id),
            ]
        )
        s.commit()
        site_comm_id, site_dir_id, b2_comm_id = site_comm.id, site_dir.id, b2_comm.id

    tok_site_comm = mint_session_token(db, site_comm_id, secret, claims={"active_site_id": str(site.id)})
    tok_site_dir = mint_session_token(db, site_dir_id, secret, claims={"active_site_id": str(site.id)})
    tok_comm_b2 = mint_session_token(db, b2_comm_id, secret, claims={"active_site_id": str(site.id)})

    opts_b1 = c.get("/api/v1/commercial/options", headers=_headers(tok_comm_b1))
    assert opts_b1.status_code == 200
    assert [item["id"] for item in opts_b1.json()["buildings"]] == [str(b1.id)]

    opts_site = c.get("/api/v1/commercial/options", headers=_headers(tok_site_comm))
    assert opts_site.status_code == 200
    assert {item["id"] for item in opts_site.json()["buildings"]} == {str(b1.id), str(b2.id)}

    site_policy_body = {
        "building_id": None,
        "category": "SUPERMARKET",
        "policy_version": 1,
        "effective_from": today.isoformat(),
        "legal_basis": "Quy chế khai thác thương mại toàn khu đô thị",
    }
    assert (
        c.post("/api/v1/commercial/policies", headers=_headers(tok_comm_b1), json=site_policy_body).status_code
        == 404
    )
    assert (
        c.post("/api/v1/commercial/policies", headers=_headers(tok_dir_b1), json=site_policy_body).status_code
        == 404
    )

    created_site_pol = c.post(
        "/api/v1/commercial/policies",
        headers=_headers(tok_site_comm),
        json=site_policy_body,
    )
    assert created_site_pol.status_code == 201
    pol_obj = created_site_pol.json()

    assert (
        c.post(
            f"/api/v1/commercial/policies/{pol_obj['id']}/actions",
            headers=_headers(tok_dir_b1),
            json={"action": "APPROVE", "expected_version": pol_obj["version"], "reason": "Thử duyệt vượt phạm vi"},
        ).status_code
        == 404
    )

    approved_site_pol = c.post(
        f"/api/v1/commercial/policies/{pol_obj['id']}/actions",
        headers=_headers(tok_site_dir),
        json={"action": "APPROVE", "expected_version": pol_obj["version"], "reason": "Ban hành chính sách toàn khu"},
    )
    assert approved_site_pol.status_code == 200
    approved_obj = approved_site_pol.json()

    assert (
        c.post(
            f"/api/v1/commercial/policies/{pol_obj['id']}/actions",
            headers=_headers(tok_dir_b1),
            json={"action": "RETIRE", "expected_version": approved_obj["version"], "reason": "Thử thu hồi vượt phạm vi"},
        ).status_code
        == 404
    )

    b2_only_pol = c.post(
        "/api/v1/commercial/policies",
        headers=_headers(tok_comm_b2),
        json={
            "building_id": str(b2.id),
            "category": "EDUCATION",
            "policy_version": 1,
            "effective_from": today.isoformat(),
            "legal_basis": "Quy hoạch riêng tòa B2",
            "notes": "SECRET_NOTE_B2_POLICY",
        },
    )
    assert b2_only_pol.status_code == 201
    b2_pol_id = b2_only_pol.json()["id"]

    b1_staff_policies = c.get("/api/v1/commercial/policies", headers=_headers(tok_cskh_b1))
    assert b1_staff_policies.status_code == 200
    listed_ids = {item["id"] for item in b1_staff_policies.json()["items"]}
    assert pol_obj["id"] in listed_ids
    assert b2_pol_id not in listed_ids
    assert (
        c.get(f"/api/v1/commercial/policies?building_id={b2.id}", headers=_headers(tok_cskh_b1)).status_code
        == 404
    )


@pytest.mark.integration
@INTEGRATION_ONLY
def test_commercial_amenity_proposals_cross_building_isolation_and_fulfilled_scope(commercial_env):
    c = commercial_env["client"]
    db = commercial_env["db"]
    secret = commercial_env["secret"]
    tenant = commercial_env["tenant"]
    site = commercial_env["site"]
    b1 = commercial_env["b1"]
    b2 = commercial_env["b2"]
    u3_b2 = commercial_env["u3_b2"]
    node_b1 = commercial_env["node_shop1"]
    tok_comm_b1 = commercial_env["tok_comm"]
    tok_dir_b1 = commercial_env["tok_director"]
    tok_tech_b1 = commercial_env["tok_tech"]
    tok_cskh_b1 = commercial_env["tok_cskh"]
    tok_res_b2 = commercial_env["tok_res_b2"]
    today = business_date()

    with db.get_session() as s:
        pwd = hash_password(secrets.token_urlsafe(24))
        b2_mgr = Account(
            tenant_id=tenant.id,
            username=f"b2_mgr_{uuid4().hex[:6]}",
            full_name="B2 Manager",
            hashed_password=pwd,
            is_active=True,
        )
        site_mgr = Account(
            tenant_id=tenant.id,
            username=f"site_mgr_{uuid4().hex[:6]}",
            full_name="Site Manager",
            hashed_password=pwd,
            is_active=True,
        )
        s.add_all([b2_mgr, site_mgr])
        s.flush()
        s.add_all(
            [
                AccountRole(account_id=b2_mgr.id, role="commercial_manager", site_id=site.id, building_id=b2.id),
                AccountRole(account_id=site_mgr.id, role="commercial_manager", site_id=site.id, building_id=None),
            ]
        )
        s.commit()
        b2_mgr_id, site_mgr_id = b2_mgr.id, site_mgr.id

    tok_comm_b2 = mint_session_token(db, b2_mgr_id, secret, claims={"active_site_id": str(site.id)})
    tok_site_mgr = mint_session_token(db, site_mgr_id, secret, claims={"active_site_id": str(site.id)})

    prop_b2 = c.post(
        "/api/v1/resident/amenity-proposals",
        headers=_headers(tok_res_b2),
        json={
            "unit_id": str(u3_b2.id),
            "target_building_id": str(b2.id),
            "category": "CLINIC",
            "title": "Đề xuất mở nhà thuốc tại khối đế tòa B2",
            "description": "Cư dân tòa B2 mong muốn có nhà thuốc phục vụ buổi tối.",
        },
    )
    assert prop_b2.status_code == 201
    prop_b2_obj = prop_b2.json()

    prop_site = c.post(
        "/api/v1/resident/amenity-proposals",
        headers=_headers(tok_res_b2),
        json={
            "unit_id": str(u3_b2.id),
            "target_building_id": None,
            "category": "EDUCATION",
            "title": "Đề xuất mở hiệu sách thiếu nhi toàn khu đô thị",
            "description": "Không gian đọc sách chung cho trẻ em các tòa nhà.",
        },
    )
    assert prop_site.status_code == 201
    prop_site_obj = prop_site.json()

    b1_list = c.get("/api/v1/commercial/amenity-proposals", headers=_headers(tok_cskh_b1))
    assert b1_list.status_code == 200
    b1_ids = {item["id"] for item in b1_list.json()["items"]}
    assert prop_b2_obj["id"] not in b1_ids
    assert prop_site_obj["id"] not in b1_ids

    assert (
        c.get(
            f"/api/v1/commercial/amenity-proposals?target_building_id={b2.id}",
            headers=_headers(tok_comm_b1),
        ).status_code
        == 404
    )
    assert (
        c.get(
            f"/api/v1/commercial/amenity-proposals/ai-summary?target_building_id={b2.id}",
            headers=_headers(tok_comm_b1),
        ).status_code
        == 404
    )

    assert (
        c.post(
            f"/api/v1/commercial/amenity-proposals/{prop_site_obj['id']}/actions",
            headers=_headers(tok_comm_b2),
            json={
                "action": "UNDER_STUDY",
                "expected_version": prop_site_obj["version"],
                "staff_response_note": "Quản lý riêng B2 thử xử lý đề xuất toàn khu",
            },
        ).status_code
        == 404
    )

    biz_b1 = c.post(
        "/api/v1/commercial/businesses",
        headers=_headers(tok_comm_b1),
        json={
            "building_id": str(b1.id),
            "property_node_id": str(node_b1.id),
            "representative_name": "Chủ cửa hàng B1",
            "representative_phone": "0912345678",
            "identity_reference": "0107778889",
            "brand_name": "B1 Convenience",
            "legal_name": "Công ty B1 Convenience",
            "tax_code": "0107778889",
            "category": "RETAIL",
            "area_m2": "65.00",
        },
    ).json()
    doc_b1 = c.post(
        f"/api/v1/commercial/businesses/{biz_b1['id']}/documents?title=DKKD&doc_category=PERMIT",
        headers={**_headers(tok_comm_b1), "Content-Type": "application/pdf", "X-File-Name": "dkkd.pdf"},
        content=MINIMAL_PDF,
    ).json()
    lic_b1 = c.post(
        f"/api/v1/commercial/businesses/{biz_b1['id']}/licenses",
        headers=_headers(tok_comm_b1),
        json={
            "license_type": "BUSINESS_REGISTRATION",
            "license_number": "DKKD-B1-99",
            "issuing_authority": "Sở Kế hoạch và Đầu tư",
            "issued_on": "2026-01-01",
            "effective_from": "2026-01-01",
            "expires_on": (today + timedelta(days=365)).isoformat(),
            "commercial_document_id": doc_b1["id"],
        },
    ).json()
    assert (
        c.post(
            f"/api/v1/commercial/licenses/{lic_b1['id']}/actions",
            headers=_headers(tok_dir_b1),
            json={"action": "VERIFY", "expected_version": lic_b1["version"], "reason": "Hợp lệ"},
        ).status_code
        == 200
    )
    biz_b1 = c.post(
        f"/api/v1/commercial/businesses/{biz_b1['id']}/actions",
        headers=_headers(tok_comm_b1),
        json={"action": "SUBMIT", "expected_version": biz_b1["version"], "reason": "Nộp"},
    ).json()
    biz_b1 = c.post(
        f"/api/v1/commercial/businesses/{biz_b1['id']}/actions",
        headers=_headers(tok_comm_b1),
        json={"action": "COMMERCIAL_REVIEW", "expected_version": biz_b1["version"], "reason": "Đạt"},
    ).json()
    if biz_b1["technical_review_required"]:
        biz_b1 = c.post(
            f"/api/v1/commercial/businesses/{biz_b1['id']}/actions",
            headers=_headers(tok_tech_b1),
            json={"action": "TECH_APPROVE", "expected_version": biz_b1["version"], "reason": "Đạt kỹ thuật"},
        ).json()
    biz_b1 = c.post(
        f"/api/v1/commercial/businesses/{biz_b1['id']}/actions",
        headers=_headers(tok_dir_b1),
        json={"action": "APPROVE", "expected_version": biz_b1["version"], "reason": "Phê duyệt hoạt động"},
    ).json()
    assert biz_b1["status"] == "ACTIVE"

    wrong_bldg_fulfill = c.post(
        f"/api/v1/commercial/amenity-proposals/{prop_b2_obj['id']}/actions",
        headers=_headers(tok_site_mgr),
        json={
            "action": "FULFILLED",
            "expected_version": prop_b2_obj["version"],
            "fulfilled_business_id": biz_b1["id"],
            "staff_response_note": "Gắn nhầm cơ sở kinh doanh tòa B1 cho đề xuất tòa B2",
        },
    )
    assert wrong_bldg_fulfill.status_code == 409
    assert wrong_bldg_fulfill.json()["error"]["code"] == "ERR-FULFILLED-BUSINESS-SCOPE"


@pytest.mark.integration
@INTEGRATION_ONLY
def test_commercial_ai_budget_toctou_and_merchant_replay_guards(commercial_env):
    c = commercial_env["client"]
    db = commercial_env["db"]
    secret = commercial_env["secret"]
    site = commercial_env["site"]
    b1 = commercial_env["b1"]
    b2 = commercial_env["b2"]
    node_b1 = commercial_env["node_shop2"]
    comm_mgr = commercial_env["comm_mgr"]
    tok_comm = commercial_env["tok_comm"]
    tok_dir = commercial_env["tok_director"]
    today = business_date()

    biz = c.post(
        "/api/v1/commercial/businesses",
        headers=_headers(tok_comm),
        json={
            "building_id": str(b1.id),
            "property_node_id": str(node_b1.id),
            "representative_name": "Đại diện Merchant",
            "representative_phone": "0933444555",
            "identity_reference": "0105554443",
            "brand_name": "Lotus Bakery",
            "legal_name": "Công ty Lotus Bakery",
            "tax_code": "0105554443",
            "category": "RETAIL",
            "area_m2": "55.00",
        },
    ).json()
    inv = c.post(
        f"/api/v1/commercial/businesses/{biz['id']}/invitations",
        headers=_headers(tok_comm),
        json={"username": f"mer_bh_{uuid4().hex[:6]}", "verification_reference": "FM-0404-BH"},
    ).json()
    assert (
        c.post(
            f"/api/v1/portal/invitations/{inv['invitation']['id']}/accept",
            json={"token": inv["activation_token"], "password": "StrongPass!2026@Safe"},
        ).status_code
        == 200
    )
    mer_account_id = UUID(inv["invitation"]["target_account_id"])
    tok_mer = mint_session_token(db, mer_account_id, secret, claims={"active_site_id": str(site.id)})

    support_idem = f"mer-support-{uuid4().hex[:8]}"
    support_payload = {"query": "Hướng dẫn quy trình nộp giấy phép chuyên ngành trên cổng kinh doanh", "mode": "SEARCH"}
    first_sup = c.post(
        "/api/v1/portal/assistant/support",
        headers=_headers(tok_mer, idem=support_idem),
        json=support_payload,
    )
    assert first_sup.status_code == 200
    replay_sup = c.post(
        "/api/v1/portal/assistant/support",
        headers=_headers(tok_mer, idem=support_idem),
        json=support_payload,
    )
    assert replay_sup.status_code == 200
    assert replay_sup.json()["id"] == first_sup.json()["id"]

    png_bytes = _make_detail_png_bytes()
    doc_img = c.post(
        f"/api/v1/commercial/businesses/{biz['id']}/documents?title=AnhGiayPhep&doc_category=PERMIT",
        headers={**_headers(tok_mer), "Content-Type": "image/png", "X-File-Name": "permit.png"},
        content=png_bytes,
    ).json()
    lic = c.post(
        f"/api/v1/commercial/businesses/{biz['id']}/licenses",
        headers=_headers(tok_mer),
        json={
            "license_type": "BUSINESS_REGISTRATION",
            "license_number": "DKKD-IMG-01",
            "issuing_authority": "Sở Kế hoạch và Đầu tư",
            "issued_on": "2026-01-01",
            "effective_from": "2026-01-01",
            "expires_on": (today + timedelta(days=365)).isoformat(),
            "commercial_document_id": doc_img["id"],
        },
    ).json()

    class QuarantiningVisionStub:
        async def generate_content(self, *args, **kwargs):
            with db.get_session() as s:
                d = s.get(CommercialDocument, UUID(doc_img["id"]))
                d.quarantined = True
                s.commit()
            return (
                '{"is_official_permit": true, "observed_license_number": "DKKD-IMG-01", '
                '"observed_tax_code": "0105554443", "observed_issued_on": "2026-01-01", '
                '"observed_effective_from": "2026-01-01", '
                '"observed_expires_on": "' + (today + timedelta(days=365)).isoformat() + '"}'
            )

    prev_client = getattr(c.app.state, "local_assistant_client", None)
    prev_ocr = c.app.state.settings.ai_dossier_ocr_enabled
    try:
        c.app.state.settings.ai_dossier_ocr_enabled = True
        c.app.state.local_assistant_client = QuarantiningVisionStub()
        toctou_res = c.post(
            f"/api/v1/commercial/licenses/{lic['id']}/preflight",
            headers=_headers(tok_mer),
        )
        assert toctou_res.status_code == 423
        assert toctou_res.json()["error"]["code"] == "ERR-FILE-QUARANTINED"

        with db.get_session() as s:
            d = s.get(CommercialDocument, UUID(doc_img["id"]))
            d.quarantined = False
            s.commit()

        tok_mer_revoke = mint_session_token(db, mer_account_id, secret, claims={"active_site_id": str(site.id)})

        class RevokingVisionStub:
            async def generate_content(self, *args, **kwargs):
                with db.get_session() as s:
                    s.execute(
                        update(AuthSession)
                        .where(AuthSession.account_id == mer_account_id)
                        .values(revoked_at=utc_now())
                    )
                    s.commit()
                return (
                    '{"is_official_permit": true, "observed_license_number": "DKKD-IMG-01", '
                    '"observed_tax_code": "0105554443", "observed_issued_on": "2026-01-01", '
                    '"observed_effective_from": "2026-01-01", '
                    '"observed_expires_on": "' + (today + timedelta(days=365)).isoformat() + '"}'
                )

        c.app.state.local_assistant_client = RevokingVisionStub()
        revoked_session_res = c.post(
            f"/api/v1/commercial/licenses/{lic['id']}/preflight",
            headers=_headers(tok_mer_revoke),
        )
        assert revoked_session_res.status_code == 401
        assert revoked_session_res.json()["error"]["code"] == "ERR-UNAUTHORIZED"

        tok_mer = mint_session_token(db, mer_account_id, secret, claims={"active_site_id": str(site.id)})

        class FastVisionStub:
            async def generate_content(self, *args, **kwargs):
                return (
                    '{"is_official_permit": true, "observed_license_number": "DKKD-IMG-01", '
                    '"observed_tax_code": "0105554443", "observed_issued_on": "2026-01-01", '
                    '"observed_effective_from": "2026-01-01", '
                    '"observed_expires_on": "' + (today + timedelta(days=365)).isoformat() + '"}'
                )

        c.app.state.local_assistant_client = FastVisionStub()
        throttled = False
        for _ in range(12):
            res_pf = c.post(
                f"/api/v1/commercial/licenses/{lic['id']}/preflight",
                headers=_headers(tok_mer),
            )
            if res_pf.status_code == 429:
                assert res_pf.json()["error"]["code"] == "ERR-ASSISTANT-THROTTLED"
                throttled = True
                break
        assert throttled is True
    finally:
        c.app.state.local_assistant_client = prev_client
        c.app.state.settings.ai_dossier_ocr_enabled = prev_ocr

    lic_idem = f"lic-act-{uuid4().hex[:8]}"
    act_payload = {"action": "REJECT", "expected_version": lic["version"], "reason": "Yêu cầu bổ sung bản rõ nét hơn"}
    act_res = c.post(
        f"/api/v1/commercial/licenses/{lic['id']}/actions",
        headers=_headers(tok_comm, idem=lic_idem),
        json=act_payload,
    )
    assert act_res.status_code == 200

    with db.get_session() as s:
        s.execute(
            update(AccountRole)
            .where(AccountRole.account_id == comm_mgr.id, AccountRole.building_id == b1.id)
            .values(building_id=b2.id)
        )
        s.commit()

    revoked_replay = c.post(
        f"/api/v1/commercial/licenses/{lic['id']}/actions",
        headers=_headers(tok_comm, idem=lic_idem),
        json=act_payload,
    )
    assert revoked_replay.status_code == 404
    assert revoked_replay.json()["error"]["code"] == "ERR-SCOPE-NOTFOUND"
