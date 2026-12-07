"""Tests verifying MASTER_DOCUMENT_REPOSITORY_KHU_DO_THI as the canonical AI knowledge base."""

from __future__ import annotations

import time
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from app.core.policy import UnitGrant, UserContext
from app.services import assistant_knowledge, hybrid_rag
from scripts.index_knowledge import DEFAULT_MASTER_REPO, load_guides_from_source


@pytest.fixture(scope="module")
def master_guides():
    if not DEFAULT_MASTER_REPO.exists():
        pytest.skip("MASTER_DOCUMENT_REPOSITORY_KHU_DO_THI not present")
    prepared = load_guides_from_source(DEFAULT_MASTER_REPO, strip_draft_banner=True)
    stub_rows = [
        SimpleNamespace(
            id=uuid4(),
            version=1,
            title=g.title,
            body=g.body,
            policy={
                "assistant_knowledge": True,
                "doc_code": g.doc_code,
                "domain_group": g.domain_group,
                "doc_type": g.doc_type,
                "allowed_roles": list(g.allowed_roles),
            },
        )
        for g in prepared
    ]
    return prepared, stub_rows


def _make_ctx(role: str) -> UserContext:
    site_id = uuid4()
    uid = uuid4()
    is_res = role == "resident"
    return UserContext(
        tenant_id=uuid4(),
        account_id=uuid4(),
        username=f"u_{role}",
        full_name=f"User {role}",
        roles=[role],
        allowed_site_ids=[site_id],
        active_site_id=site_id,
        unit_grants=(UnitGrant(role=role, building_id=None),),
        role_grants=(UnitGrant(role=role, building_id=None),),
        resident_person_id=uuid4() if is_res else None,
        resident_unit_ids=(uid,) if is_res else (),
    )


def test_master_repository_parses_all_377_iso_docx_cleanly(master_guides):
    prepared, _ = master_guides
    assert len(prepared) >= 377
    codes = {g.doc_code for g in prepared if g.doc_code}
    for expected_code in (
        "INDEX-0000", "QD-0105", "PL-0301", "QD-0303", "PL-0502", "SOP-1008", "BC-1202",
        "QD-0412", "PL-0404", "SOP-0413", "SOP-0414", "FM-0404",
        "SOP-0415", "QD-0413", "SOP-0416", "CL-0403", "BC-0402",
    ):
        assert expected_code in codes
    total_passages = sum(g.passage_count for g in prepared)
    assert total_passages >= 6900
    assert all("TÀI LIỆU VIỆN DẪN VÀ LIÊN QUAN" not in g.body for g in prepared)


def test_master_repository_rbac_enforces_resident_merchant_and_staff_scopes(master_guides):
    _, rows = master_guides
    res_ctx = _make_ctx("resident")
    mer_ctx = _make_ctx("merchant")
    cm_ctx = _make_ctx("commercial_manager")
    admin_ctx = _make_ctx("admin")
    sec_ctx = _make_ctx("security")
    acc_ctx = _make_ctx("accountant")
    clean_ctx = _make_ctx("cleaning")

    res_docs = [r for r in rows if assistant_knowledge._guide_visible_for_context(r, res_ctx)]
    mer_docs = [r for r in rows if assistant_knowledge._guide_visible_for_context(r, mer_ctx)]
    cm_docs = [r for r in rows if assistant_knowledge._guide_visible_for_context(r, cm_ctx)]
    admin_docs = [r for r in rows if assistant_knowledge._guide_visible_for_context(r, admin_ctx)]
    res_codes = {r.policy["doc_code"] for r in res_docs}
    mer_codes = {r.policy["doc_code"] for r in mer_docs}
    cm_codes = {r.policy["doc_code"] for r in cm_docs}
    admin_codes = {r.policy["doc_code"] for r in admin_docs}

    assert len(admin_docs) == len(rows)
    assert 80 <= len(res_docs) < len(admin_docs)
    # Resident can access pet rules, fee schedule, amenity rules, and resident-facing commercial rules
    assert {"QD-0105", "PL-0502", "QD-0303", "QD-0412", "PL-0404", "QD-0413", "SOP-0416"}.issubset(res_codes)
    # Resident CANNOT access merchant-only counter SOPs/forms or internal checklists/reports
    assert {"SOP-0413", "SOP-0414", "FM-0404", "SOP-0415", "CL-0403", "BC-0402", "SOP-1008", "BC-1202", "WI-0301"}.isdisjoint(res_codes)
    assert {"SOP-1008", "BC-1202", "WI-0301", "CL-0403", "BC-0402"}.issubset(admin_codes)

    # Merchant sees commercial operating rules, counter SOPs & form FM-0404, but NEVER internal checklists/reports/resident voting SOP
    assert {"QD-0412", "PL-0404", "SOP-0413", "SOP-0414", "FM-0404", "SOP-0415", "QD-0413"}.issubset(mer_codes)
    assert {"SOP-0416", "CL-0403", "BC-0402", "SOP-1008", "BC-1202", "WI-0301", "INDEX-0000"}.isdisjoint(mer_codes)

    # Commercial manager sees all 10 commercial governance documents including internal CL-0403 & BC-0402
    assert {
        "QD-0412", "PL-0404", "SOP-0413", "SOP-0414", "FM-0404",
        "SOP-0415", "QD-0413", "SOP-0416", "CL-0403", "BC-0402",
    }.issubset(cm_codes)

    # Departmental staff get their domain SOPs
    sec_codes = {r.policy["doc_code"] for r in rows if assistant_knowledge._guide_visible_for_context(r, sec_ctx)}
    acc_codes = {r.policy["doc_code"] for r in rows if assistant_knowledge._guide_visible_for_context(r, acc_ctx)}
    clean_codes = {r.policy["doc_code"] for r in rows if assistant_knowledge._guide_visible_for_context(r, clean_ctx)}
    assert any(c and c.endswith("0701") for c in sec_codes)
    assert any(c and c.startswith(("SOP-05", "PL-05")) for c in acc_codes)
    assert any(c and c.endswith("0801") for c in clean_codes)


def test_master_repository_hybrid_rag_precision_and_sub_80ms_latency(master_guides):
    _, rows = master_guides
    res_ctx = _make_ctx("resident")
    mer_ctx = _make_ctx("merchant")
    res_docs = [r for r in rows if assistant_knowledge._guide_visible_for_context(r, res_ctx)]
    mer_docs = [r for r in rows if assistant_knowledge._guide_visible_for_context(r, mer_ctx)]

    # Pre-parse guide sections once, then measure cold BM25 + Dense TF-IDF index construction (< 1500.0 ms)
    from app.services import assistant_knowledge_search

    list(assistant_knowledge_search.guide_passages(rows))
    hybrid_rag._CACHED_INDEXES.clear()
    t_cold = time.perf_counter()
    hybrid_rag.hybrid_retrieve_passages(rows, "Quy trình đăng ký hộ kinh doanh tại quầy và cấp mã mời?", limit=3)
    cold_ms = (time.perf_counter() - t_cold) * 1000
    assert cold_ms < 1500.0

    # Warm resident index once
    hybrid_rag.hybrid_retrieve_passages(res_docs, "Nuôi chó mèo thú cưng trong căn hộ chung cư?", limit=3)

    t0 = time.perf_counter()
    pet_res = hybrid_rag.hybrid_retrieve_passages(
        res_docs,
        "Chung cư cao tầng có được nuôi chó mèo thú cưng không và tối đa bao nhiêu kg?",
        limit=3,
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000
    assert elapsed_ms < 80.0
    assert pet_res.passages
    assert "[QD-0105]" in pet_res.passages[0]["guide"].title

    # Commercial queries for resident and merchant scopes
    t_comm = time.perf_counter()
    vote_hit = hybrid_rag.hybrid_retrieve_passages(
        res_docs,
        "Đề xuất mở thêm tiện ích mới tại tòa nhà cần mốc khảo sát 20 căn hộ ủng hộ như thế nào?",
        limit=3,
    )
    comm_ms = (time.perf_counter() - t_comm) * 1000
    assert comm_ms < 80.0
    assert vote_hit.passages
    assert "[SOP-0416]" in vote_hit.passages[0]["guide"].title

    mer_hit = hybrid_rag.hybrid_retrieve_passages(
        mer_docs,
        "Đăng ký cơ sở kinh doanh tại quầy nhận mã mời mở tài khoản merchant có thời hạn bao nhiêu giờ?",
        limit=3,
    )
    assert mer_hit.passages
    assert any(code in mer_hit.passages[0]["guide"].title for code in ("[SOP-0413]", "[FM-0404]"))

    # Merchant asking about internal checklist CL-0403 must NOT retrieve CL-0403
    mer_blocked = hybrid_rag.hybrid_retrieve_passages(
        mer_docs,
        "Bảng kiểm tra định kỳ nội bộ CL-0403 của đoàn kiểm tra liên ngành?",
        limit=3,
    )
    assert all("[CL-0403]" not in p["guide"].title for p in mer_blocked.passages)

    # Resident asking about internal Ransomware SOP-1008 must NOT retrieve SOP-1008
    ransom_res = hybrid_rag.hybrid_retrieve_passages(
        res_docs,
        "Quy trình ứng cứu sự cố Ransomware trong 72 giờ SOP-1008?",
        limit=3,
    )
    assert all("[SOP-1008]" not in p["guide"].title for p in ransom_res.passages)

    # Admin asking about SOP-1008 retrieves SOP-1008 at Rank #1
    admin_hit = hybrid_rag.hybrid_retrieve_passages(
        rows,
        "Quy trình ứng cứu sự cố an ninh mạng Ransomware SOP-1008?",
        limit=3,
    )
    assert admin_hit.passages
    assert "[SOP-1008]" in admin_hit.passages[0]["guide"].title

    # Pool opening hours on QD-0303
    pool_hit = hybrid_rag.hybrid_retrieve_passages(
        res_docs,
        "Hồ bơi mở cửa mấy giờ hằng ngày?",
        limit=3,
    )
    assert pool_hit.passages
    assert "05h30" in pool_hit.passages[0]["text"] or "21h00" in pool_hit.passages[0]["text"]
