from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from io import BytesIO
import os
import secrets
from uuid import uuid4

from docx import Document as WordDocument
from fastapi.testclient import TestClient
from openpyxl import Workbook
from PIL import Image
import pytest
from sqlalchemy import func, select

from app.core.config import Settings
from app.core.database import Database
from app.core.security import hash_password
from app.main import create_app
from app.models.account import Account, AccountRole
from app.models.ai_platform import AiKnowledgeChunk
from app.models.billing import (
    AccountingPeriod,
    BillingAccount,
    BillingInvoice,
    BillingRun,
    FeePolicy,
    FeePolicyVersion,
)
from app.models.building import Building
from app.models.maintenance import Asset, MaintenancePlan
from app.models.operational_control import Meter, MeterReading
from app.models.operations import SecurityShift
from app.models.person import Person, UnitPersonRelationship
from app.models.service import ServiceCategory, ServiceRequest, WorkOrder
from app.models.site import Site
from app.models.tenant import Tenant
from app.models.unit import Unit
from app.services import advanced_rag, ai_quality_evaluation
from auth_test_support import mint_session_token


def test_stage2_parent_child_chunking_reranker_and_citation_verification():
    cid = uuid4()
    body = (
        "## Điều 12. Quy định hồ bơi và phòng tập\n"
        "1. Hồ bơi người lớn mở cửa từ 06:00 đến 21:00 hằng ngày.\n"
        "2. Cư dân sử dụng thẻ cư dân hợp lệ khi qua cổng kiểm soát.\n"
        "## Điều 15. Biểu phí gửi xe\n"
        "1. Phí gửi xe máy tiêu chuẩn là 120.000 VND/tháng.\n"
        "2. Phí gửi xe ô tô dưới 9 chỗ là 1.250.000 VND/tháng."
    )
    chunks = advanced_rag.build_semantic_parent_child_chunks(
        content_id=cid,
        content_version=2,
        title="[QD-1200] Nội quy tiện ích và gửi xe",
        body=body,
    )
    assert len(chunks) >= 2
    assert any("06:00" in c.child_text and "Điều 12" in (c.section_heading or "") for c in chunks)
    assert all(len(c.parent_text) >= len(c.child_text) for c in chunks)

    ok_report = advanced_rag.verify_citations_and_claims(
        "Phí gửi xe máy tiêu chuẩn là 120.000 VND/tháng [1].",
        citations=[{"title": "Biểu phí", "section": "Điều 15", "excerpt": "Phí gửi xe máy tiêu chuẩn là 120.000 VND/tháng."}],
        facts=["Phí gửi xe máy tiêu chuẩn là 120.000 VND/tháng."],
    )
    assert ok_report.verified is True
    assert ok_report.citation_accuracy_bps == 10000

    bad_cite = advanced_rag.verify_citations_and_claims(
        "Phí gửi xe máy tiêu chuẩn là 120.000 VND/tháng [3].",
        citations=[{"title": "Biểu phí", "section": "Điều 15", "excerpt": "Phí gửi xe máy tiêu chuẩn là 120.000 VND/tháng."}],
        facts=["Phí gửi xe máy tiêu chuẩn là 120.000 VND/tháng."],
    )
    assert bad_cite.verified is False
    assert bad_cite.reason == "OUT_OF_RANGE_CITATION"

    bad_num = advanced_rag.verify_citations_and_claims(
        "Phí gửi xe máy tiêu chuẩn là 999.000 VND/tháng [1].",
        citations=[{"title": "Biểu phí", "section": "Điều 15", "excerpt": "Phí gửi xe máy tiêu chuẩn là 120.000 VND/tháng."}],
        facts=["Phí gửi xe máy tiêu chuẩn là 120.000 VND/tháng."],
    )
    assert bad_num.verified is False
    assert bad_num.reason == "UNSUPPORTED_NUMERIC_CLAIM"

    pool_src = [{"title": "Nội quy hồ bơi", "section": "Điều 4", "excerpt": "Hồ bơi người lớn mở cửa lúc 06:00 và đóng cửa lúc 21:00."}]
    pool_facts = ["Hồ bơi người lớn mở cửa lúc 06:00 và đóng cửa lúc 21:00."]

    c1_ok = advanced_rag.verify_citations_and_claims(
        "Hồ bơi mở cửa lúc 06:00 và đóng cửa lúc 21:00",
        citations=pool_src,
        facts=pool_facts,
    )
    assert c1_ok.verified is True

    c2_inverted = advanced_rag.verify_citations_and_claims(
        "Hồ bơi đóng cửa lúc 06:00 và mở cửa lúc 21:00",
        citations=pool_src,
        facts=pool_facts,
    )
    assert c2_inverted.verified is False
    assert c2_inverted.reason == "CONTRADICTORY_VALUE_BINDING"

    c3_free = advanced_rag.verify_citations_and_claims(
        "Mọi cư dân đều được dùng hồ bơi miễn phí",
        citations=pool_src,
        facts=pool_facts,
    )
    assert c3_free.verified is False
    assert c3_free.reason in {"UNGROUNDED_POLICY_CLAIM", "UNGROUNDED_SEMANTIC_CLAIM"}


def test_reranker_fallback_applied_and_scooter_parking_routing():
    import asyncio
    from types import SimpleNamespace
    from app.services import agentic_workflows
    from app.services.hybrid_rag import hybrid_retrieve_passages

    g_move = SimpleNamespace(
        id=uuid4(),
        version=1,
        title="Thủ tục chuyển nhà",
        body="## Điều 1. Chuyển nhà\nCư dân đăng ký chuyển đồ qua thang hàng và thanh toán phí bảo lãnh mỗi đợt.",
    )
    g_moto = SimpleNamespace(
        id=uuid4(),
        version=1,
        title="Biểu phí gửi xe máy",
        body="## Điều 2. Phí trông giữ xe\nPhí gửi xe máy định kỳ mỗi tháng đối với cư dân là 120.000 VND/xe/tháng.",
    )
    res = hybrid_retrieve_passages([g_move, g_moto], "Phí gửi xe máy mỗi tháng bao nhiêu?", limit=2, use_hybrid=True)
    assert res.passages
    assert res.passages[0]["guide"].title == "Biểu phí gửi xe máy"

    plan = asyncio.run(
        agentic_workflows.plan_routes(
            None,
            "Gửi một chiếc xe tay ga nguyên tháng thì tốn bao nhiêu?",
            [],
            is_resident=True,
            is_merchant=False,
            correlation_id="test-scooter-route",
        )
    )
    routes = [s.route for s in plan.subtasks]
    assert "POLICY_RAG" in routes
    assert "COMMERCIAL_DIRECTORY" not in routes


def test_stage4_independent_1000_question_quality_benchmark_meets_all_targets():
    dataset = ai_quality_evaluation.build_independent_1000_dataset()
    unique_queries = {c["query"].strip().lower() for c in dataset}
    assert len(dataset) >= 1000
    assert len(unique_queries) == len(dataset)

    report = ai_quality_evaluation.run_independent_quality_evaluation()
    assert report["total_questions"] >= 1000
    assert report["breakdown"]["unique_question_count"] == report["total_questions"]
    assert report["hit_at_5_bps"] >= 9500
    assert report["answer_accuracy_bps"] >= 9000
    assert report["citation_accuracy_bps"] >= 9800
    assert report["abstention_accuracy_bps"] >= 9800
    assert report["unauthorized_leak_count"] == 0
    assert report["ttft_p95_ms"] <= 2000
    assert report["completion_p95_ms"] <= 8000
    assert report["passed_all_targets"] is True


@pytest.mark.integration
@pytest.mark.skipif(
    os.getenv("GREENCITY_ISOLATED_SECURITY_TESTS") != "1",
    reason="Run on disposable PostgreSQL 18 cluster via scripts/test_isolated.py",
)
def test_full_6_stage_ai_platform_pg_integration():
    settings = Settings(
        _env_file=None,
        app_env="test",
        database_url=os.environ["DATABASE_URL"],
        database_ssl_root_cert=os.environ.get("DATABASE_SSL_ROOT_CERT"),
        secret_key=secrets.token_urlsafe(48),
        assistant_enabled=True,
        assistant_knowledge_enabled=True,
        ai_workflow_agent_enabled=True,
        ai_stateful_graph_enabled=True,
        ai_chat_streaming_enabled=True,
        ai_hybrid_rag_enabled=True,
        ai_knowledge_center_enabled=True,
        ai_memory_enabled=True,
        ai_analytics_forecast_enabled=True,
        ai_quality_eval_enabled=True,
    )
    db = Database(settings)
    secret = settings.auth_secret()
    pw_hash = hash_password("SixStage!2026#Safe")
    now = datetime.now(UTC)
    today = now.date()

    try:
        with db.get_session() as s:
            tenant = Tenant(name=f"GreenCity AI6 {uuid4().hex[:6]}")
            s.add(tenant)
            s.flush()
            site = Site(
                tenant_id=tenant.id,
                code=f"AI6-{uuid4().hex[:5].upper()}",
                name="GreenCity Smart Urban Operations",
                address="1 GreenCity Blvd",
            )
            s.add(site)
            s.flush()
            b_a = Building(site_id=site.id, code="A1", name="Tòa A1")
            b_b = Building(site_id=site.id, code="B2", name="Tòa B2")
            s.add_all([b_a, b_b])
            s.flush()
            u_a = Unit(building_id=b_a.id, unit_number="A1-1208", floor=12, area_m2=78, status="occupied")
            u_b = Unit(building_id=b_b.id, unit_number="B2-0806", floor=8, area_m2=82, status="occupied")
            s.add_all([u_a, u_b])
            s.flush()

            cat_elec = ServiceCategory(
                tenant_id=tenant.id,
                site_id=site.id,
                building_id=None,
                code="ELEC_METER",
                name="Kỹ thuật điện & Công tơ",
                sla_minutes=240,
                is_active=True,
            )
            s.add(cat_elec)
            s.flush()

            def mk_staff(uname: str, role_name: str, b_id=None) -> Account:
                acc = Account(
                    tenant_id=tenant.id,
                    username=uname,
                    full_name=f"Staff {uname}",
                    hashed_password=pw_hash,
                    is_active=True,
                )
                s.add(acc)
                s.flush()
                s.add(AccountRole(account_id=acc.id, role=role_name, site_id=site.id, building_id=b_id))
                return acc

            def mk_resident(uname: str, b_id, u_id) -> Account:
                p = Person(
                    tenant_id=tenant.id,
                    full_name=f"Resident {uname}",
                    phone_masked="090***8888",
                    email_masked="r@greencity.invalid",
                )
                s.add(p)
                s.flush()
                acc = Account(
                    tenant_id=tenant.id,
                    username=uname,
                    full_name=f"Resident {uname}",
                    person_id=p.id,
                    hashed_password=pw_hash,
                    is_active=True,
                )
                s.add(acc)
                s.flush()
                s.add(AccountRole(account_id=acc.id, role="resident", site_id=site.id, building_id=None))
                s.add(
                    UnitPersonRelationship(
                        tenant_id=tenant.id,
                        site_id=site.id,
                        building_id=b_id,
                        unit_id=u_id,
                        person_id=p.id,
                        relationship_type="owner",
                        ownership_ratio=Decimal("1.0000"),
                        valid_from=date(2025, 1, 1),
                    )
                )
                return acc

            cskh = mk_staff(f"cskh_{uuid4().hex[:5]}", "cskh", b_a.id)
            director = mk_staff(f"dir_{uuid4().hex[:5]}", "director", None)
            accountant = mk_staff(f"acc_{uuid4().hex[:5]}", "accountant", None)
            tech_lead = mk_staff(f"tech_{uuid4().hex[:5]}", "technical_lead", b_a.id)
            technician = mk_staff(f"worker_{uuid4().hex[:5]}", "technician", None)
            security_staff = mk_staff(f"sec_{uuid4().hex[:5]}", "security", b_a.id)
            security_other = mk_staff(f"sec2_{uuid4().hex[:5]}", "security", b_a.id)
            res_a = mk_resident(f"res_a_{uuid4().hex[:5]}", b_a.id, u_a.id)
            res_b = mk_resident(f"res_b_{uuid4().hex[:5]}", b_b.id, u_b.id)
            s.flush()

            meter_a = Meter(
                tenant_id=tenant.id,
                site_id=site.id,
                building_id=b_a.id,
                unit_id=u_a.id,
                account_id=tech_lead.id,
                code="EL-A1-1208",
                commodity="ELECTRICITY",
                serial="SN-EL-1208",
                multiplier=Decimal("1.0000"),
                baseline=Decimal("1000.0000"),
                valid_from=today - timedelta(days=240),
                status="ACTIVE",
            )
            s.add(meter_a)
            s.flush()

            monthly_kwh = [210, 225, 240, 235, 250, 330]
            running_val = Decimal("1000")
            for idx, kwh in enumerate(monthly_kwh):
                read_day = today - timedelta(days=30 * (5 - idx))
                running_val += Decimal(str(kwh))
                s.add(
                    MeterReading(
                        tenant_id=tenant.id,
                        site_id=site.id,
                        building_id=b_a.id,
                        unit_id=u_a.id,
                        account_id=tech_lead.id,
                        meter_id=meter_a.id,
                        read_on=read_day,
                        value=running_val,
                        consumption=Decimal(str(kwh)),
                        evidence_reference=f"meter-photo-{idx + 1}.jpg",
                        status="VERIFIED",
                        anomaly=(kwh == 330),
                        verified_by_id=director.id,
                    )
                )

            pump = Asset(
                tenant_id=tenant.id,
                site_id=site.id,
                building_id=b_a.id,
                code="PUMP-A1-01",
                name="Bơm tăng áp trục A1",
                description="Bơm cấp nước sinh hoạt",
                status="ACTIVE",
                created_by_id=tech_lead.id,
                updated_by_id=tech_lead.id,
            )
            s.add(pump)
            s.flush()
            s.add(
                MaintenancePlan(
                    tenant_id=tenant.id,
                    site_id=site.id,
                    building_id=b_a.id,
                    asset_id=pump.id,
                    code="MP-PUMP-01",
                    title="Bảo trì bơm tăng áp định kỳ",
                    interval_days=30,
                    next_due_at=now - timedelta(days=2),
                    checklist_template=["Kiểm tra phớt cơ khí", "Đo dòng điện vận hành"],
                    evidence_required=True,
                    is_active=True,
                    created_by_id=tech_lead.id,
                    updated_by_id=tech_lead.id,
                )
            )
            pump_b = Asset(
                tenant_id=tenant.id,
                site_id=site.id,
                building_id=b_b.id,
                code="CHILLER-B2-99",
                name="Máy làm lạnh tháp B2",
                description="Hệ thống lạnh trung tâm B2",
                status="ACTIVE",
                created_by_id=director.id,
                updated_by_id=director.id,
            )
            s.add(pump_b)
            s.flush()

            sr_wo = ServiceRequest(
                tenant_id=tenant.id,
                site_id=site.id,
                building_id=b_a.id,
                unit_id=u_a.id,
                category_id=cat_elec.id,
                code="SR-TECH-01",
                title="Kiểm tra bơm tăng áp A1",
                description="Kiểm tra áp lực nước trục A1",
                owner_account_id=res_a.id,
                created_by_id=tech_lead.id,
                updated_by_id=tech_lead.id,
                status="IN_PROGRESS",
                priority="HIGH",
                sla_started_at=now - timedelta(hours=1),
                sla_duration_minutes=240,
            )
            s.add(sr_wo)
            s.flush()
            wo_assigned = WorkOrder(
                tenant_id=tenant.id,
                site_id=site.id,
                building_id=b_a.id,
                service_request_id=sr_wo.id,
                asset_id=pump.id,
                code="WO-TECH-01",
                title="Bảo dưỡng phớt bơm PUMP-A1-01",
                description="Thực hiện bảo dưỡng bơm trục A1",
                status="ASSIGNED",
                assigned_to_id=technician.id,
                created_by_id=tech_lead.id,
                updated_by_id=tech_lead.id,
            )
            shift_mine = SecurityShift(
                tenant_id=tenant.id,
                site_id=site.id,
                building_id=b_a.id,
                assigned_to_id=security_staff.id,
                scheduled_start_at=now - timedelta(hours=2),
                scheduled_end_at=now + timedelta(hours=6),
                status="IN_PROGRESS",
                created_by_id=director.id,
                updated_by_id=director.id,
            )
            shift_other = SecurityShift(
                tenant_id=tenant.id,
                site_id=site.id,
                building_id=b_a.id,
                assigned_to_id=security_other.id,
                scheduled_start_at=now + timedelta(hours=6),
                scheduled_end_at=now + timedelta(hours=14),
                status="PLANNED",
                created_by_id=director.id,
                updated_by_id=director.id,
            )
            s.add_all([wo_assigned, shift_mine, shift_other])
            s.commit()

            site_id = site.id
            tenant_id = tenant.id
            b_a_id = b_a.id
            u_a_id = u_a.id
            director_id = director.id
            pump_a_id = pump.id
            pump_b_id = pump_b.id
            shift_mine_id = shift_mine.id
            shift_other_id = shift_other.id
            tokens = {
                "cskh": mint_session_token(db, cskh.id, secret, claims={"active_site_id": str(site_id)}),
                "director": mint_session_token(db, director.id, secret, claims={"active_site_id": str(site_id)}),
                "accountant": mint_session_token(db, accountant.id, secret, claims={"active_site_id": str(site_id)}),
                "tech_lead": mint_session_token(db, tech_lead.id, secret, claims={"active_site_id": str(site_id)}),
                "technician": mint_session_token(db, technician.id, secret, claims={"active_site_id": str(site_id)}),
                "security": mint_session_token(db, security_staff.id, secret, claims={"active_site_id": str(site_id)}),
                "res_a": mint_session_token(db, res_a.id, secret, claims={"active_site_id": str(site_id)}),
                "res_b": mint_session_token(db, res_b.id, secret, claims={"active_site_id": str(site_id)}),
            }

        app = create_app(settings=settings, database=db)
        with TestClient(app) as client:
            app.state.local_assistant_client = None

            turn1 = client.post(
                "/api/v1/portal/assistant/workflow",
                headers={"Authorization": f"Bearer {tokens['res_a']}"},
                json={"query": "Tiền điện tháng này sao cao thế?"},
            )
            assert turn1.status_code == 200, turn1.text
            t1 = turn1.json()
            assert t1["agent_code"] == "RESIDENT_AGENT"
            assert "UTILITY_CONSUMPTION" in t1["routes"]
            assert "tăng 32% so với tháng trước" in t1["reply"]
            assert "250" in t1["reply"] and "330 kilôoát giờ" in t1["reply"]
            assert "lịch sử tiêu thụ 6 tháng gần nhất" in t1["reply"]

            turn2 = client.post(
                "/api/v1/portal/assistant/workflow",
                headers={"Authorization": f"Bearer {tokens['res_a']}"},
                json={
                    "query": "Có, đồng thời tạo yêu cầu kiểm tra công tơ.",
                    "history": [
                        {"role": "user", "content": "Tiền điện tháng này sao cao thế?"},
                        {"role": "assistant", "content": t1["reply"]},
                    ],
                },
            )
            assert turn2.status_code == 200, turn2.text
            t2 = turn2.json()
            assert "UTILITY_CONSUMPTION" in t2["routes"]
            assert "ACTION_PROPOSAL" in t2["routes"]
            assert "EL-A1-1208" in t2["reply"]
            assert "Tôi đã chuẩn bị nội dung yêu cầu kiểm tra công tơ" in t2["reply"]
            assert "Vui lòng xác nhận trước khi gửi đến bộ phận kỹ thuật" in t2["reply"]
            assert t2["checkpoint"]["status"] == "AWAITING_APPROVAL"

            with db.get_session() as s_chk:
                sr_before = int(
                    s_chk.scalar(
                        select(func.count(ServiceRequest.id)).where(
                            ServiceRequest.unit_id == u_a_id,
                            ServiceRequest.code != "SR-TECH-01",
                        )
                    )
                    or 0
                )
                assert sr_before == 0

            approve_res = client.post(
                "/api/v1/portal/assistant/workflow/resume",
                headers={
                    "Authorization": f"Bearer {tokens['res_a']}",
                    "Idempotency-Key": f"idem-meter-{uuid4().hex[:8]}",
                },
                json={
                    "conversation_id": t2["conversation_id"],
                    "expected_version": t2["conversation_version"],
                    "checkpoint_id": t2["checkpoint"]["checkpoint_id"],
                    "decision": "APPROVE",
                },
            )
            assert approve_res.status_code == 200, approve_res.text
            created_sr_code = approve_res.json()["created_request_code"]
            assert created_sr_code.startswith("SR-")

            mem_save = client.post(
                "/api/v1/portal/assistant/memories",
                headers={"Authorization": f"Bearer {tokens['res_a']}"},
                json={
                    "memory_type": "LONG_TERM",
                    "memory_key": "contact_window",
                    "memory_value": "Ưu tiên liên hệ kỹ thuật sau 18:00 ngày thường",
                    "user_consented": True,
                    "unit_id": str(u_a_id),
                },
            )
            assert mem_save.status_code == 200, mem_save.text
            saved_mem_id = mem_save.json()["saved_id"]
            assert mem_save.json()["counts"]["LONG_TERM"] >= 1
            assert mem_save.json()["counts"]["SHORT_TERM"] >= 1
            assert mem_save.json()["counts"]["CONTEXTUAL"] >= 1

            no_consent = client.post(
                "/api/v1/portal/assistant/memories",
                headers={"Authorization": f"Bearer {tokens['res_a']}"},
                json={
                    "memory_type": "LONG_TERM",
                    "memory_key": "bad_consent",
                    "memory_value": "Không đồng ý",
                    "user_consented": False,
                },
            )
            assert no_consent.status_code == 422

            res_b_mems = client.get(
                "/api/v1/portal/assistant/memories",
                headers={"Authorization": f"Bearer {tokens['res_b']}"},
            )
            assert res_b_mems.status_code == 200
            assert all(m["id"] != saved_mem_id for m in res_b_mems.json()["items"])

            cross_del = client.post(
                f"/api/v1/portal/assistant/memories/{saved_mem_id}/delete",
                headers={"Authorization": f"Bearer {tokens['res_b']}"},
            )
            assert cross_del.status_code == 404

            own_del = client.post(
                f"/api/v1/portal/assistant/memories/{saved_mem_id}/delete",
                headers={"Authorization": f"Bearer {tokens['res_a']}"},
            )
            assert own_del.status_code == 200
            assert own_del.json()["deleted"] is True

            doc = WordDocument()
            doc.add_heading("[QD-8801] Quy định trạm sạc xe điện tầng hầm B1", level=1)
            doc.add_heading("Điều 1. Khung giờ và mức phí sạc xe điện", level=2)
            doc.add_paragraph("Trạm sạc xe điện tầng hầm B1 hoạt động từ 05:30 đến 23:00 với đơn giá 3.850 VND/kWh.")
            docx_buf = BytesIO()
            doc.save(docx_buf)

            wb = Workbook()
            ws = wb.active
            ws.title = "BieuPhiSacXe"
            ws.append(["Hạng mục", "Khung giờ", "Đơn giá"])
            ws.append(["Sạc xe máy điện tầng hầm", "05:30 - 23:00", "3.850 VND/kWh"])
            xlsx_buf = BytesIO()
            wb.save(xlsx_buf)

            up_docx = client.post(
                "/api/v1/portal/assistant/knowledge-admin/upload?department=TECHNICAL",
                headers={
                    "Authorization": f"Bearer {tokens['cskh']}",
                    "Content-Type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    "X-File-Name": "QD-8801_Tram_Sac_Xe_Dien.docx",
                    "Idempotency-Key": f"idem-docx-{uuid4().hex[:8]}",
                },
                content=docx_buf.getvalue(),
            )
            assert up_docx.status_code == 201, up_docx.text
            guide_id = up_docx.json()["id"]
            assert up_docx.json()["file_kind"] == "DOCX"
            assert up_docx.json()["status"] == "DRAFT"

            up_xlsx = client.post(
                "/api/v1/portal/assistant/knowledge-admin/upload",
                headers={
                    "Authorization": f"Bearer {tokens['cskh']}",
                    "Content-Type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    "X-File-Name": "Bang_Gia_Sac_Xe.xlsx",
                    "Idempotency-Key": f"idem-xlsx-{uuid4().hex[:8]}",
                },
                content=xlsx_buf.getvalue(),
            )
            assert up_xlsx.status_code == 201, up_xlsx.text
            assert up_xlsx.json()["file_kind"] == "XLSX"

            prev_res = client.post(
                "/api/v1/portal/assistant/knowledge-admin/preview",
                headers={"Authorization": f"Bearer {tokens['cskh']}"},
                json={"content_id": guide_id, "test_query": "Đơn giá trạm sạc xe điện tầng hầm B1 bao nhiêu?"},
            )
            assert prev_res.status_code == 200, prev_res.text
            assert prev_res.json()["total_children"] >= 1
            assert len(prev_res.json()["test_query_matches"]) >= 1

            sub_res = client.post(
                f"/api/v1/portal/content/{guide_id}/actions",
                headers={
                    "Authorization": f"Bearer {tokens['cskh']}",
                    "Idempotency-Key": f"idem-sub-{uuid4().hex[:8]}",
                },
                json={"action": "SUBMIT", "expected_version": 1, "reason": "Trình duyệt quy định trạm sạc"},
            )
            assert sub_res.status_code == 200
            app_res = client.post(
                f"/api/v1/portal/content/{guide_id}/actions",
                headers={
                    "Authorization": f"Bearer {tokens['director']}",
                    "Idempotency-Key": f"idem-app-{uuid4().hex[:8]}",
                },
                json={"action": "APPROVE", "expected_version": 2, "reason": "Phê duyệt độc lập"},
            )
            assert app_res.status_code == 200
            pub_res = client.post(
                f"/api/v1/portal/content/{guide_id}/actions",
                headers={
                    "Authorization": f"Bearer {tokens['director']}",
                    "Idempotency-Key": f"idem-pub-{uuid4().hex[:8]}",
                },
                json={"action": "PUBLISH", "expected_version": 3, "reason": "Công bố vào kho tri thức AI"},
            )
            assert pub_res.status_code == 200

            with db.get_session() as s_idx:
                active_chunks = s_idx.scalar(
                    select(func.count(AiKnowledgeChunk.id)).where(
                        AiKnowledgeChunk.content_id == guide_id,
                        AiKnowledgeChunk.index_status == "ACTIVE",
                    )
                )
                assert int(active_chunks or 0) >= 1

            ask_ev = client.post(
                "/api/v1/portal/assistant/workflow",
                headers={"Authorization": f"Bearer {tokens['res_a']}"},
                json={"query": "Đơn giá trạm sạc xe điện tầng hầm B1 là bao nhiêu?"},
            )
            assert ask_ev.status_code == 200
            assert "3.850 VND/kWh" in ask_ev.json()["reply"]
            assert any(c["id"] == guide_id and c["parent_excerpt"] for c in ask_ev.json()["citations"])

            ver_res = client.get(
                f"/api/v1/portal/assistant/knowledge-admin/versions/{guide_id}",
                headers={"Authorization": f"Bearer {tokens['director']}"},
            )
            assert ver_res.status_code == 200
            assert len(ver_res.json()["items"]) == 1

            wd_res = client.post(
                f"/api/v1/portal/content/{guide_id}/actions",
                headers={
                    "Authorization": f"Bearer {tokens['director']}",
                    "Idempotency-Key": f"idem-wd-{uuid4().hex[:8]}",
                },
                json={"action": "WITHDRAW", "expected_version": 4, "reason": "Hết hiệu lực, thu hồi vector"},
            )
            assert wd_res.status_code == 200

            with db.get_session() as s_rev:
                still_active = s_rev.scalar(
                    select(func.count(AiKnowledgeChunk.id)).where(
                        AiKnowledgeChunk.content_id == guide_id,
                        AiKnowledgeChunk.index_status == "ACTIVE",
                    )
                )
                assert int(still_active or 0) == 0

            ask_after_revoke = client.post(
                "/api/v1/portal/assistant/workflow",
                headers={"Authorization": f"Bearer {tokens['res_a']}"},
                json={"query": "Sân đáp trực thăng tầng thượng tòa A1 mở cửa mấy giờ?"},
            )
            assert ask_after_revoke.status_code == 200
            assert len(ask_after_revoke.json()["citations"]) == 0

            gov_res = client.get(
                "/api/v1/portal/assistant/knowledge-admin/governance",
                headers={"Authorization": f"Bearer {tokens['cskh']}"},
            )
            assert gov_res.status_code == 200
            assert gov_res.json()["unanswered"]["open_total"] >= 1
            first_unans = gov_res.json()["unanswered"]["items"][0]
            res_unans = client.post(
                f"/api/v1/portal/assistant/knowledge-admin/unanswered/{first_unans['id']}/resolve",
                headers={
                    "Authorization": f"Bearer {tokens['cskh']}",
                    "Idempotency-Key": f"idem-unans-{uuid4().hex[:8]}",
                },
                json={"action": "RESOLVE", "expected_version": first_unans["version"]},
            )
            assert res_unans.status_code == 200
            assert res_unans.json()["status"] == "RESOLVED"

            for tok_key, q_text, expected_agent in [
                ("cskh", "Phân loại phản ánh và tìm yêu cầu trùng trong tòa nhà", "CUSTOMER_SERVICE_AGENT"),
                ("accountant", "Phân tích công nợ tòa nhà và hỗ trợ đối soát khoản thu bất thường", "FINANCE_AGENT"),
                ("tech_lead", "Tra cứu lịch sử thiết bị và đề xuất bảo trì", "TECHNICAL_AGENT"),
                ("security", "Tổng hợp ca trực và bàn giao ca an ninh", "SECURITY_AGENT"),
                ("director", "Tổng hợp tình hình vận hành và đề xuất công việc ưu tiên ban giám đốc", "EXECUTIVE_AGENT"),
            ]:
                ag_res = client.post(
                    "/api/v1/portal/assistant/workflow",
                    headers={"Authorization": f"Bearer {tokens[tok_key]}"},
                    json={"query": q_text},
                )
                assert ag_res.status_code == 200, f"{tok_key}: {ag_res.text}"
                assert ag_res.json()["agent_code"] == expected_agent

            an_before = client.get(
                "/api/v1/portal/assistant/analytics-forecast",
                headers={"Authorization": f"Bearer {tokens['director']}"},
            )
            assert an_before.status_code == 200, an_before.text
            ab_json = an_before.json()
            assert ab_json["receivables_forecast"]["data_sufficiency"] == "INSUFFICIENT_HISTORY"
            assert ab_json["receivables_forecast"]["projected_next_period"] is None
            assert ab_json["smart_daily_report"]["authorized"] is True
            assert len(ab_json["multimodal_analysis"]["capabilities"]) == 3

            with db.get_session() as s_ar:
                ba = BillingAccount(
                    tenant_id=tenant_id,
                    site_id=site_id,
                    building_id=b_a_id,
                    unit_id=u_a_id,
                    account_number=f"BA-{uuid4().hex[:6].upper()}",
                    status="ACTIVE",
                    opened_on=date(2025, 1, 1),
                )
                fp = FeePolicy(
                    tenant_id=tenant_id,
                    site_id=site_id,
                    building_id=b_a_id,
                    code="MGMT_FEE",
                    name="Phí quản lý vận hành",
                    is_active=True,
                )
                s_ar.add_all([ba, fp])
                s_ar.flush()
                fpv = FeePolicyVersion(
                    tenant_id=tenant_id,
                    site_id=site_id,
                    building_id=b_a_id,
                    fee_policy_id=fp.id,
                    version_number=1,
                    effective_from=date(2025, 1, 1),
                    unit_rate_vnd=15000,
                    basis="UNIT_AREA_M2",
                    rounding_unit_vnd=1,
                    created_by_id=director_id,
                )
                s_ar.add(fpv)
                s_ar.flush()
                for m_idx, p_key in enumerate(("2026-01", "2026-02", "2026-03"), start=1):
                    ap = AccountingPeriod(
                        tenant_id=tenant_id,
                        site_id=site_id,
                        building_id=b_a_id,
                        period_key=p_key,
                        period_start=date(2026, m_idx, 1),
                        period_end=date(2026, m_idx, 28),
                        status="CLOSED",
                    )
                    s_ar.add(ap)
                    s_ar.flush()
                    br = BillingRun(
                        tenant_id=tenant_id,
                        site_id=site_id,
                        building_id=b_a_id,
                        accounting_period_id=ap.id,
                        fee_policy_version_id=fpv.id,
                        run_key=f"RUN-{p_key}-{uuid4().hex[:4]}",
                        status="POSTED",
                        initiated_by_id=director_id,
                    )
                    s_ar.add(br)
                    s_ar.flush()
                    s_ar.add(
                        BillingInvoice(
                            tenant_id=tenant_id,
                            site_id=site_id,
                            building_id=b_a_id,
                            billing_account_id=ba.id,
                            billing_run_id=br.id,
                            accounting_period_id=ap.id,
                            invoice_number=f"INV-{p_key}-{uuid4().hex[:4]}",
                            issued_on=date(2026, m_idx, 5),
                            due_on=date(2026, m_idx, 20),
                            status="PARTIALLY_PAID" if m_idx == 3 else "PAID",
                            total_vnd=1500000,
                            outstanding_vnd=300000 if m_idx == 3 else 0,
                        )
                    )
                s_ar.commit()

            an_after = client.get(
                "/api/v1/portal/assistant/analytics-forecast",
                headers={"Authorization": f"Bearer {tokens['accountant']}"},
            )
            assert an_after.status_code == 200, an_after.text
            aa_json = an_after.json()
            assert aa_json["receivables_forecast"]["data_sufficiency"] == "SUFFICIENT_DATA"
            assert aa_json["receivables_forecast"]["projected_next_period"] is not None
            assert aa_json["receivables_forecast"]["backtest_evaluation"]["evaluated_folds"] >= 1
            assert aa_json["receivables_forecast"]["backtest_evaluation"]["mape_billed_pct"] is not None
            assert aa_json["equipment_maintenance_forecast"]["authorized"] is False

            qe_run = client.post(
                "/api/v1/portal/assistant/quality-evaluation/run",
                headers={"Authorization": f"Bearer {tokens['director']}"},
            )
            assert qe_run.status_code == 200, qe_run.text
            qe_data = qe_run.json()
            assert qe_data["latest_benchmark"]["total_questions"] >= 1000
            assert qe_data["latest_benchmark"]["passed_all_targets"] is True
            assert qe_data["latest_benchmark"]["unauthorized_leak_count"] == 0
            assert qe_data["live_telemetry"]["sampled_requests"] >= 5

            tech_worker_wf = client.post(
                "/api/v1/portal/assistant/workflow",
                headers={"Authorization": f"Bearer {tokens['technician']}"},
                json={"query": "Tra cứu lịch sử thiết bị và đề xuất bảo trì"},
            )
            assert tech_worker_wf.status_code == 200
            assert tech_worker_wf.json()["agent_code"] == "TECHNICAL_AGENT"
            assert "PUMP-A1-01" in tech_worker_wf.json()["reply"]
            assert "CHILLER-B2-99" not in tech_worker_wf.json()["reply"]

            src_ok = client.get(
                f"/api/v1/portal/assistant/sources/assets/{pump_a_id}",
                headers={"Authorization": f"Bearer {tokens['technician']}"},
            )
            assert src_ok.status_code == 200
            src_denied = client.get(
                f"/api/v1/portal/assistant/sources/assets/{pump_b_id}",
                headers={"Authorization": f"Bearer {tokens['technician']}"},
            )
            assert src_denied.status_code == 404

            shift_ok = client.get(
                f"/api/v1/portal/assistant/sources/security-shifts/{shift_mine_id}",
                headers={"Authorization": f"Bearer {tokens['security']}"},
            )
            assert shift_ok.status_code == 200
            shift_denied = client.get(
                f"/api/v1/portal/assistant/sources/security-shifts/{shift_other_id}",
                headers={"Authorization": f"Bearer {tokens['security']}"},
            )
            assert shift_denied.status_code == 404

            class FakeVisionClient:
                async def generate_content(self, prompt, **kwargs):
                    return '{"title": "QD-9902 Quy trình PCCC bản quét PDF", "extracted_text": "## Điều 1. Kiểm tra đầu báo khói\\nĐịnh kỳ kiểm tra đầu báo khói tầng hầm 15 ngày một lần.", "has_unreadable_parts": false}'

            app.state.local_assistant_client = FakeVisionClient()
            jpeg_buf = BytesIO()
            Image.new("RGB", (120, 80), color=(245, 245, 245)).save(jpeg_buf, format="JPEG")
            scanned_pdf_bytes = (
                b"%PDF-1.4\n1 0 obj << /Type /XObject /Subtype /Image /Filter /DCTDecode >>\nstream\n"
                + jpeg_buf.getvalue()
                + b"\nendstream\nendobj\n%%EOF\n"
            )
            up_scan_pdf = client.post(
                "/api/v1/portal/assistant/knowledge-admin/upload",
                headers={
                    "Authorization": f"Bearer {tokens['cskh']}",
                    "Content-Type": "application/pdf",
                    "X-File-Name": "QD-9902_PCCC_Scan.pdf",
                    "Idempotency-Key": f"idem-scanpdf-{uuid4().hex[:8]}",
                },
                content=scanned_pdf_bytes,
            )
            assert up_scan_pdf.status_code == 201, up_scan_pdf.text
            assert up_scan_pdf.json()["file_kind"] == "PDF"
            assert up_scan_pdf.json()["ocr_status"] == "OCR_COMPLETED"
            app.state.local_assistant_client = None

            from unittest.mock import patch

            embed_counter = {"calls": 0}
            upsert_counter = {"calls": 0}

            def fake_embed(self, texts):
                embed_counter["calls"] += 1
                return [[0.125] * 8 for _ in texts]

            def fake_upsert(self, points, *, dense_dim=1024):
                upsert_counter["calls"] += 1
                return True

            app.state.settings.ai_qdrant_url = "http://127.0.0.1:6333"
            app.state.settings.ai_embedding_url = "http://127.0.0.1:9933"
            try:
                pub_v2 = client.post(
                    f"/api/v1/portal/content/{up_xlsx.json()['id']}/actions",
                    headers={
                        "Authorization": f"Bearer {tokens['cskh']}",
                        "Idempotency-Key": f"idem-sub-x-{uuid4().hex[:8]}",
                    },
                    json={"action": "SUBMIT", "expected_version": 1, "reason": "Trình duyệt biểu phí"},
                )
                assert pub_v2.status_code == 200
                client.post(
                    f"/api/v1/portal/content/{up_xlsx.json()['id']}/actions",
                    headers={
                        "Authorization": f"Bearer {tokens['director']}",
                        "Idempotency-Key": f"idem-app-x-{uuid4().hex[:8]}",
                    },
                    json={"action": "APPROVE", "expected_version": 2, "reason": "Duyệt"},
                )
                app.state.settings.ai_qdrant_url = None
                client.post(
                    f"/api/v1/portal/content/{up_xlsx.json()['id']}/actions",
                    headers={
                        "Authorization": f"Bearer {tokens['director']}",
                        "Idempotency-Key": f"idem-pub-x-{uuid4().hex[:8]}",
                    },
                    json={"action": "PUBLISH", "expected_version": 3, "reason": "Công bố khi Qdrant tạm tắt"},
                )
                app.state.settings.ai_qdrant_url = "http://127.0.0.1:6333"
                with (
                    patch.object(advanced_rag.BgeM3EmbeddingClient, "embed_texts_sync", fake_embed),
                    patch.object(advanced_rag.QdrantVectorStoreClient, "upsert_points_sync", fake_upsert),
                    patch.object(advanced_rag.QdrantVectorStoreClient, "delete_by_content_id_sync", lambda self, cid: True),
                ):
                    resync = client.post(
                        f"/api/v1/portal/assistant/knowledge-admin/sync/{up_xlsx.json()['id']}",
                        headers={"Authorization": f"Bearer {tokens['director']}"},
                    )
                    assert resync.status_code == 200, resync.text
                    assert embed_counter["calls"] >= 1
                    assert upsert_counter["calls"] >= 1
                    assert resync.json()["qdrant_synced"] is True
            finally:
                app.state.settings.ai_qdrant_url = None
                app.state.settings.ai_embedding_url = None
    finally:
        db.close()
