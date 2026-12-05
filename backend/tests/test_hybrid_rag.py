"""Unit & isolated PostgreSQL 18 integration tests for Hybrid RAG (rag-from-scratch + qdrant/examples)."""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal
import json
import os
import secrets
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.database import Database
from app.core.policy import UnitGrant, UserContext, get_current_user_context
from app.core.security import hash_password
from app.main import create_app
from app.models.account import Account, AccountRole
from app.models.building import Building
from app.models.person import Person, UnitPersonRelationship
from app.models.resident_portal import PortalContent
from app.models.site import Site
from app.models.tenant import Tenant
from app.models.unit import Unit
from app.services import assistant_knowledge_search as aks
from app.services import hybrid_rag as hr
from app.services.r2 import utc_now


def _sample_guides():
    return [
        SimpleNamespace(
            id="g-renovation",
            version=1,
            title="Sửa chữa căn hộ và nghiệm thu",
            body=(
                "Điều 25 Xác định việc thi công cần chấp thuận\n"
                "Các hạng mục cải tạo sửa chữa căn hộ có tiếng ồn hoặc tác động kỹ thuật cần nộp hồ sơ xin chấp thuận trước khi thi công.\n"
                "Điều 26 Nghiệm thu thi công và hoàn cọc\n"
                "Sau khi hoàn tất thi công sửa chữa căn hộ và nghiệm thu không còn tồn tại, ban quản lý xử lý hoàn tiền cọc thi công."
            ),
        ),
        SimpleNamespace(
            id="g-moving",
            version=1,
            title="Khách nhà thầu và khu vực chung",
            body=(
                "Điều 19 Để đồ tại hành lang và thang bộ\n"
                "Giữ hành lang, cầu thang bộ, sảnh và lối thoát hiểm thông thoáng, không để đồ cản trở.\n"
                "Điều 20 Đăng ký vận chuyển đồ lớn\n"
                "Khi cần vận chuyển đồ lớn cồng kềnh, đăng ký tuyến vận chuyển và khung giờ thang hàng trước với tòa nhà."
            ),
        ),
        SimpleNamespace(
            id="g-billing",
            version=1,
            title="Thanh toán phân bổ đối soát và hoàn",
            body=(
                "Điều 33 Chuyển khoản thiếu mã hoặc chưa ghi nhận\n"
                "Nếu chuyển khoản thiếu mã hóa đơn hoặc chưa ghi nhận, gửi chứng từ giao dịch qua luồng đối soát chính thức để xác minh."
            ),
        ),
        SimpleNamespace(
            id="g-pool",
            version=1,
            title="Giờ mở cửa tiện ích",
            body=(
                "Điều 51 Hồ bơi người lớn\n"
                "Hồ bơi người lớn mở cửa lúc 06:00 đến 21:00 hằng ngày."
            ),
        ),
    ]


def test_reciprocal_rank_fusion_formula_k60():
    list_a = ["doc_a", "doc_b", "doc_c"]
    list_b = ["doc_b", "doc_d", "doc_a"]
    fused = hr.reciprocal_rank_fusion([list_a, list_b], k=60)
    scores = dict(fused)
    assert fused[0][0] in {"doc_a", "doc_b"}
    assert abs(scores["doc_a"] - (1 / 60 + 1 / 62)) < 1e-9
    assert abs(scores["doc_b"] - (1 / 61 + 1 / 60)) < 1e-9
    assert scores["doc_b"] > scores["doc_a"] > scores["doc_c"] == 1 / 62


def test_colloquial_query_transformation_outperforms_lexical_and_decomposes():
    guides = _sample_guides()
    q_colloquial = "Đập tường khoan búa cuối tuần có được không?"
    lexical_hits = aks.relevant_passages(guides, q_colloquial, use_hybrid=False)
    hybrid_res = hr.hybrid_retrieve_passages(guides, q_colloquial, limit=3, use_hybrid=True)

    assert len(hybrid_res.passages) >= 1
    assert "Điều 25" in hybrid_res.passages[0]["section"]
    assert len(hybrid_res.transformed_queries) >= 2
    assert len(lexical_hits) == 0 or "Điều 25" not in (lexical_hits[0]["section"] or "")

    compound = (
        "Chuyển tủ lạnh sofa lên căn hộ mượn thang hàng ở đâu; "
        "và quên ghi mã hóa đơn khi chuyển khoản thì đối soát ra sao?"
    )
    sub_qs = hr.decompose_query(compound)
    assert len(sub_qs) == 2
    compound_res = hr.hybrid_retrieve_passages(guides, compound, limit=4, use_hybrid=True)
    sections = " | ".join(p["section"] or "" for p in compound_res.passages)
    assert "Điều 20" in sections
    assert "Điều 33" in sections


def test_crag_abstains_strictly_on_ood_and_qualifier_mismatch():
    guides = _sample_guides()
    for ood in (
        "Dự báo thời tiết Đà Nẵng hôm nay?",
        "Nhà tôi muốn nuôi chó mèo thú cưng có quy định gì không?",
        "Giá vàng SJC hôm nay bao nhiêu tiền?",
        "Hồ bơi trẻ em mở cửa mấy giờ?",
    ):
        assert aks.relevant_passages(guides, ood, use_hybrid=True) == []


def test_qdrant_rbac_filter_fail_closed_and_hybrid_payload():
    with pytest.raises(ValueError):
        hr.build_qdrant_rbac_filter(tenant_id=None, site_id=uuid4())
    with pytest.raises(ValueError):
        hr.build_qdrant_rbac_filter(tenant_id=uuid4(), site_id="")

    tenant_id, site_id, b1, u1 = uuid4(), uuid4(), uuid4(), uuid4()
    qfilter = hr.build_qdrant_rbac_filter(tenant_id, site_id, [b1], unit_id=u1)
    assert {"key": "tenant_id", "match": {"value": str(tenant_id)}} in qfilter["must"]
    assert {"key": "site_id", "match": {"value": str(site_id)}} in qfilter["must"]
    assert {"key": "status", "match": {"value": "PUBLISHED"}} in qfilter["must"]
    assert {"key": "assistant_knowledge", "match": {"value": True}} in qfilter["must"]

    payload = hr.build_qdrant_hybrid_query_payload(
        dense_vector=[0.1, 0.2, 0.3],
        sparse_indices=[10, 42],
        sparse_values=[1.5, 2.0],
        rbac_filter=qfilter,
    )
    assert payload["query"] == {"fusion": "rrf", "rrf": {"k": 60}}
    assert len(payload["prefetch"]) == 2
    assert payload["prefetch"][0]["using"] == "dense"
    assert payload["prefetch"][1]["using"] == "sparse_bm25"
    assert payload["filter"] == qfilter


def test_index_knowledge_cli_exports_hybrid_chunks_jsonl(tmp_path):
    guide_file = tmp_path / "01_test_guide.txt"
    guide_file.write_text(
        "# Quy định sửa chữa test\n"
        "Điều 25. Thi công có tiếng ồn\n"
        "Việc khoan cắt sửa chữa căn hộ cần nộp hồ sơ trước khi thi công.\n",
        encoding="utf-8",
    )
    out_jsonl = tmp_path / "chunks.jsonl"
    backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "scripts.index_knowledge",
            "--source",
            str(guide_file),
            "--dry-run",
            "--export-chunks-jsonl",
            str(out_jsonl),
        ],
        cwd=backend_dir,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    summary = json.loads(proc.stdout)
    assert summary["mode"] == "dry_run"
    assert summary["exported_chunks"] == 1
    row = json.loads(out_jsonl.read_text(encoding="utf-8").strip())
    assert row["guide_title"] == "Quy định sửa chữa test"
    assert "Điều 25" in row["section"]
    assert isinstance(row["bm25_tokens"], list) and len(row["bm25_tokens"]) >= 3


@pytest.mark.integration
@pytest.mark.skipif(
    os.getenv("GREENCITY_ISOLATED_SECURITY_TESTS") != "1",
    reason="Chạy trên cụm PostgreSQL cô lập qua scripts/test_isolated.py",
)
def test_hybrid_rag_pg_integration_knowledge_and_workflow_isolation():
    settings = Settings()
    database = Database(settings)
    now = utc_now()

    try:
        with database.get_session() as session:
            tenant = Tenant(name=f"Tenant HR {uuid4().hex[:6]}")
            session.add(tenant)
            session.flush()
            site = Site(
                tenant_id=tenant.id,
                code=f"HR-{uuid4().hex[:6].upper()}",
                name="GreenCity Hybrid RAG",
                address="1 Hybrid Blvd",
            )
            session.add(site)
            session.flush()
            bld_a = Building(site_id=site.id, code="B2", name="Tòa B2")
            bld_b = Building(site_id=site.id, code="A1", name="Tòa A1")
            session.add_all([bld_a, bld_b])
            session.flush()
            unit_a = Unit(building_id=bld_a.id, unit_number="B2-0808", floor=8, status="occupied", area_m2=70)
            session.add(unit_a)
            session.flush()
            person_a = Person(
                tenant_id=tenant.id,
                full_name="Resident HR",
                phone_masked="***8888",
                email_masked="hr***@example.com",
            )
            session.add(person_a)
            session.flush()
            acc_a = Account(
                tenant_id=tenant.id,
                username=f"hr_res_{uuid4().hex[:6]}",
                hashed_password=hash_password("HybridPass!123"),
                full_name="Resident HR",
                person_id=person_a.id,
            )
            acc_staff = Account(
                tenant_id=tenant.id,
                username=f"hr_staff_{uuid4().hex[:6]}",
                hashed_password=hash_password("HybridPass!123"),
                full_name="Staff HR",
            )
            session.add_all([acc_a, acc_staff])
            session.flush()
            session.add_all([
                AccountRole(account_id=acc_a.id, role="resident", site_id=site.id),
                UnitPersonRelationship(
                    tenant_id=tenant.id,
                    site_id=site.id,
                    building_id=bld_a.id,
                    unit_id=unit_a.id,
                    person_id=person_a.id,
                    relationship_type="owner",
                    ownership_ratio=Decimal("1.0000"),
                    valid_from=now.date() - timedelta(days=30),
                ),
                PortalContent(
                    tenant_id=tenant.id,
                    site_id=site.id,
                    building_id=bld_a.id,
                    unit_id=None,
                    account_id=acc_staff.id,
                    approved_by_id=acc_staff.id,
                    kind="GUIDE",
                    title="Cẩm nang B2",
                    body=(
                        "Điều 25 Xác định việc thi công cần chấp thuận\n"
                        "Các hạng mục cải tạo sửa chữa căn hộ có tiếng ồn hoặc tác động kỹ thuật cần nộp hồ sơ xin chấp thuận trước khi thi công.\n"
                        "Điều 33 Chuyển khoản thiếu mã hoặc chưa ghi nhận\n"
                        "Nếu chuyển khoản thiếu mã hóa đơn hoặc chưa ghi nhận, gửi chứng từ giao dịch qua luồng đối soát chính thức để xác minh."
                    ),
                    status="PUBLISHED",
                    publish_at=now - timedelta(days=1),
                    starts_at=now - timedelta(days=1),
                    policy={"assistant_knowledge": True},
                ),
                PortalContent(
                    tenant_id=tenant.id,
                    site_id=site.id,
                    building_id=bld_b.id,
                    unit_id=None,
                    account_id=acc_staff.id,
                    approved_by_id=acc_staff.id,
                    kind="GUIDE",
                    title="Nội quy riêng A1",
                    body="Điều 99 Nuôi thú cưng\nTòa A1 thu phí 999000 VND khi nuôi chó mèo.",
                    status="PUBLISHED",
                    publish_at=now - timedelta(days=1),
                    starts_at=now - timedelta(days=1),
                    policy={"assistant_knowledge": True},
                ),
            ])
            session.commit()

        runtime_settings = Settings(
            app_env="test",
            database_url=os.environ["DATABASE_URL"],
            secret_key=secrets.token_urlsafe(32),
            assistant_knowledge_enabled=True,
            ai_workflow_agent_enabled=True,
            ai_hybrid_rag_enabled=True,
        )
        app = create_app(runtime_settings, database)
        ctx = UserContext(
            tenant_id=tenant.id,
            account_id=acc_a.id,
            username=acc_a.username,
            full_name=acc_a.full_name,
            roles=["resident"],
            allowed_site_ids=[site.id],
            active_site_id=site.id,
            unit_grants=(UnitGrant(role="resident", building_id=None),),
            role_grants=(UnitGrant(role="resident", building_id=None),),
            resident_person_id=person_a.id,
            resident_unit_ids=(unit_a.id,),
        )
        app.dependency_overrides[get_current_user_context] = lambda: ctx

        with TestClient(app) as client:
            app.state.local_assistant_client = None

            opts = client.get("/api/v1/portal/assistant/options")
            assert opts.status_code == 200
            assert opts.json()["hybrid_rag_enabled"] is True

            # Colloquial query works on /portal/assistant/workflow
            wf_res = client.post(
                "/api/v1/portal/assistant/workflow",
                json={
                    "query": "Tôi muốn khoan tường lắp kệ cần xin phép gì; và quên ghi mã hóa đơn khi chuyển khoản xử lý sao?",
                    "unit_id": str(unit_a.id),
                },
            )
            assert wf_res.status_code == 200, wf_res.text
            wf_body = wf_res.json()
            assert wf_body["retrieval_strategy"] == "HYBRID_RRF_CRAG"
            sections = [c["section"] or "" for c in wf_body["citations"]]
            assert any("Điều 25" in s for s in sections)
            assert any("Điều 33" in s for s in sections)

            # Resident in B2 must NOT retrieve A1 pet rule (999000 VND) and OOD abstains
            ood = client.post(
                "/api/v1/portal/assistant/knowledge",
                json={"query": "Nhà tôi muốn nuôi chó mèo thú cưng có quy định gì?", "unit_id": str(unit_a.id)},
            )
            assert ood.status_code == 200
            assert ood.json()["citations"] == []
            assert "999000" not in ood.text
    finally:
        database.close()
