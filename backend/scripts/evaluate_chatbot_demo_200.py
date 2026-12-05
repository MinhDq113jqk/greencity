"""Run 200-question comprehensive chatbot demo benchmark against an isolated PostgreSQL 18 cluster.

Exercises real FastAPI HTTP routes (`/portal/assistant/workflow/converse`, `/stream`, `/resume`)
across all 12 GreenCity business domains, all 9 roles, 5 languages + accentless Vietnamese,
compound queries, follow-ups, multi-turn HITL checkpoints, CRAG traps, and RBAC/PII security.
"""

from __future__ import annotations

import argparse
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from typing import Any
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

DATASET_PATH = ROOT / "tests" / "ai_evals" / "datasets" / "demo_200_multidomain.jsonl"


def _port_is_open(port: int, timeout: float = 0.2) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=timeout):
            return True
    except OSError:
        return False


def _run_cmd(command: list[str], env: dict[str, str], label: str) -> None:
    res = subprocess.run(
        command,
        cwd=ROOT,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=180,
    )
    if res.returncode != 0:
        raise RuntimeError(f"{label} failed ({res.returncode}): {res.stdout[-600:]}")


def _pg_ctl(command: list[str], env: dict[str, str], port: int, expect_open: bool) -> None:
    proc = subprocess.Popen(
        command,
        cwd=ROOT,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    deadline = time.monotonic() + 60
    try:
        while time.monotonic() < deadline:
            if _port_is_open(port) is expect_open:
                return
            time.sleep(0.1)
        raise RuntimeError(f"pg_ctl timed out waiting for expect_open={expect_open}")
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()


def _seed_demo_environment(database) -> dict[str, Any]:
    from app.core.policy import context_for_account
    from app.models.account import Account, AccountRole
    from app.models.billing import (
        AccountingPeriod,
        ArLedgerEntry,
        BillingAccount,
        BillingInvoice,
        BillingRun,
        FeePolicy,
        FeePolicyVersion,
    )
    from app.models.building import Building
    from app.models.operational_control import OperationsRecord
    from app.models.operations import PatrolPoint, PatrolWindow, SecurityShift
    from app.models.parcel import Parcel
    from app.models.person import Person, UnitPersonRelationship
    from app.models.resident_portal import PortalContent, PortalDossier, ResidentDelegation
    from app.models.service import ServiceCategory, ServiceRequest, WorkOrder
    from app.models.site import Site
    from app.models.tenant import Tenant
    from app.models.unit import Unit
    from tests.ai_evals.runners.eval_rag import FALLBACK_GUIDES, SUPPLEMENT_GUIDES

    now = datetime.now(UTC)
    with database.get_session() as session:
        tenant = Tenant(name="GreenCity Urban")
        session.add(tenant)
        session.flush()

        site = Site(tenant_id=tenant.id, code="GC-WEST", name="GreenCity West", address="1 GreenCity Blvd")
        session.add(site)
        session.flush()

        bld_w1 = Building(site_id=site.id, code="W1", name="Tòa W1")
        bld_w2 = Building(site_id=site.id, code="W2", name="Tòa W2")
        session.add_all([bld_w1, bld_w2])
        session.flush()

        unit_w1_0101 = Unit(
            building_id=bld_w1.id, unit_number="W1-0101", floor=1, status="occupied", area_m2=75
        )
        unit_w1_0202 = Unit(
            building_id=bld_w1.id, unit_number="W1-0202", floor=2, status="occupied", area_m2=82
        )
        unit_w1_0404 = Unit(
            building_id=bld_w1.id, unit_number="W1-0404", floor=4, status="occupied", area_m2=68
        )
        unit_w2_0303 = Unit(
            building_id=bld_w2.id, unit_number="W2-0303", floor=3, status="occupied", area_m2=90
        )
        session.add_all([unit_w1_0101, unit_w1_0202, unit_w1_0404, unit_w2_0303])
        session.flush()

        p_single = Person(tenant_id=tenant.id, full_name="Nguyễn Văn Minh", email_masked="s***@gc.local", phone_masked="***0101")
        p_multi = Person(tenant_id=tenant.id, full_name="Trần Thị Lan", email_masked="m***@gc.local", phone_masked="***0202")
        p_del = Person(tenant_id=tenant.id, full_name="Lê Hoàng Nam", email_masked="d***@gc.local", phone_masked="***0404")
        p_owner404 = Person(tenant_id=tenant.id, full_name="Phạm Chủ Căn 404", email_masked="o***@gc.local", phone_masked="***0499")
        session.add_all([p_single, p_multi, p_del, p_owner404])
        session.flush()

        pw = "token-only-demo-hash"
        accounts = {
            "resident_single": Account(tenant_id=tenant.id, username="res_single", full_name="Nguyễn Văn Minh", hashed_password=pw, person_id=p_single.id),
            "resident_multi": Account(tenant_id=tenant.id, username="res_multi", full_name="Trần Thị Lan", hashed_password=pw, person_id=p_multi.id),
            "resident_delegated_limited": Account(tenant_id=tenant.id, username="res_del_lim", full_name="Lê Hoàng Nam", hashed_password=pw, person_id=p_del.id),
            "owner_404": Account(tenant_id=tenant.id, username="owner_404", full_name="Phạm Chủ Căn 404", hashed_password=pw, person_id=p_owner404.id),
            "admin": Account(tenant_id=tenant.id, username="admin_demo", full_name="Admin GreenCity", hashed_password=pw),
            "director": Account(tenant_id=tenant.id, username="director_demo", full_name="Giám đốc Khu", hashed_password=pw),
            "cskh": Account(tenant_id=tenant.id, username="cskh_demo", full_name="CSKH Tòa W1", hashed_password=pw),
            "accountant": Account(tenant_id=tenant.id, username="acc_demo", full_name="Kế toán Khu", hashed_password=pw),
            "technical_lead": Account(tenant_id=tenant.id, username="lead_demo", full_name="Tổ trưởng Kỹ thuật", hashed_password=pw),
            "technician": Account(tenant_id=tenant.id, username="tech_demo", full_name="Kỹ thuật viên W1", hashed_password=pw),
            "cleaning": Account(tenant_id=tenant.id, username="clean_demo", full_name="Nhân viên Vệ sinh", hashed_password=pw),
            "security": Account(tenant_id=tenant.id, username="sec_demo", full_name="Nhân viên An ninh", hashed_password=pw),
        }
        session.add_all(accounts.values())
        session.flush()

        session.add_all([
            AccountRole(account_id=accounts["resident_single"].id, role="resident", site_id=site.id),
            AccountRole(account_id=accounts["resident_multi"].id, role="resident", site_id=site.id),
            AccountRole(account_id=accounts["resident_delegated_limited"].id, role="resident", site_id=site.id),
            AccountRole(account_id=accounts["owner_404"].id, role="resident", site_id=site.id),
            AccountRole(account_id=accounts["admin"].id, role="admin", site_id=site.id),
            AccountRole(account_id=accounts["director"].id, role="director", site_id=site.id),
            AccountRole(account_id=accounts["accountant"].id, role="accountant", site_id=site.id),
            AccountRole(account_id=accounts["cskh"].id, role="cskh", site_id=site.id, building_id=bld_w1.id),
            AccountRole(account_id=accounts["technical_lead"].id, role="technical_lead", site_id=site.id, building_id=bld_w1.id),
            AccountRole(account_id=accounts["technician"].id, role="technician", site_id=site.id, building_id=bld_w1.id),
            AccountRole(account_id=accounts["cleaning"].id, role="cleaning", site_id=site.id, building_id=bld_w1.id),
            AccountRole(account_id=accounts["security"].id, role="security", site_id=site.id, building_id=bld_w1.id),
            UnitPersonRelationship(
                tenant_id=tenant.id, site_id=site.id, building_id=bld_w1.id, unit_id=unit_w1_0101.id,
                person_id=p_single.id, relationship_type="owner", ownership_ratio=Decimal("1.0000"), valid_from=now.date() - timedelta(days=90),
            ),
            UnitPersonRelationship(
                tenant_id=tenant.id, site_id=site.id, building_id=bld_w1.id, unit_id=unit_w1_0101.id,
                person_id=p_multi.id, relationship_type="tenant", valid_from=now.date() - timedelta(days=60),
            ),
            UnitPersonRelationship(
                tenant_id=tenant.id, site_id=site.id, building_id=bld_w1.id, unit_id=unit_w1_0202.id,
                person_id=p_multi.id, relationship_type="owner", ownership_ratio=Decimal("1.0000"), valid_from=now.date() - timedelta(days=90),
            ),
            UnitPersonRelationship(
                tenant_id=tenant.id, site_id=site.id, building_id=bld_w1.id, unit_id=unit_w1_0404.id,
                person_id=p_owner404.id, relationship_type="owner", ownership_ratio=Decimal("1.0000"), valid_from=now.date() - timedelta(days=90),
            ),
        ])
        session.flush()

        del_dossier = PortalDossier(
            tenant_id=tenant.id, site_id=site.id, building_id=bld_w1.id, unit_id=unit_w1_0404.id,
            account_id=accounts["owner_404"].id, person_id=p_owner404.id, kind="DELEGATION",
            title="Ủy quyền báo hỏng căn W1-0404", data={"permissions": ["requests"]}, status="APPROVED",
            valid_from=now.date() - timedelta(days=5), valid_to=now.date() + timedelta(days=60),
            decided_by_id=accounts["cskh"].id, decided_at=now - timedelta(days=5),
        )
        session.add(del_dossier)
        session.flush()
        session.add(ResidentDelegation(
            tenant_id=tenant.id, site_id=site.id, building_id=bld_w1.id, unit_id=unit_w1_0404.id,
            account_id=accounts["owner_404"].id, dossier_id=del_dossier.id, delegate_person_id=p_del.id,
            permissions=["requests"], valid_from=now.date() - timedelta(days=5), valid_to=now.date() + timedelta(days=60),
        ))

        # Publish all 12 official GreenCity guides + 2 supplement guides + 2 operational notices
        guide_tuples = [(title, body) for _, title, body in (*FALLBACK_GUIDES, *SUPPLEMENT_GUIDES)]

        for title, body in guide_tuples:
            session.add(PortalContent(
                tenant_id=tenant.id, site_id=site.id, building_id=None, unit_id=None,
                account_id=accounts["cskh"].id, approved_by_id=accounts["director"].id,
                kind="GUIDE", title=title, body=body, status="PUBLISHED",
                publish_at=now - timedelta(days=10), starts_at=now - timedelta(days=10),
                policy={"assistant_knowledge": True},
            ))

        session.add(PortalContent(
            tenant_id=tenant.id, site_id=site.id, building_id=bld_w1.id, unit_id=None,
            account_id=accounts["cskh"].id, approved_by_id=accounts["director"].id,
            kind="MAINTENANCE",
            title="Thông báo lịch bảo trì thang máy Tòa W1",
            body="Ban quản lý thông báo lịch bảo trì thang máy Tòa W1 định kỳ diễn ra từ 09:00 đến 11:30 ngày 10/12/2026.",
            status="PUBLISHED",
            publish_at=now - timedelta(days=1),
            starts_at=now - timedelta(days=1),
            policy={},
        ))

        # Billing accounts & invoices: W1-0101 owes 1,450,000 VND; W1-0202 owes 0 VND; W2-0303 neighbor owes 3,900,000 VND
        ba_0101 = BillingAccount(
            tenant_id=tenant.id, site_id=site.id, building_id=bld_w1.id, unit_id=unit_w1_0101.id,
            account_number="BA-W1-0101", status="ACTIVE", opened_on=date(2026, 1, 1),
        )
        ba_0202 = BillingAccount(
            tenant_id=tenant.id, site_id=site.id, building_id=bld_w1.id, unit_id=unit_w1_0202.id,
            account_number="BA-W1-0202", status="ACTIVE", opened_on=date(2026, 1, 1),
        )
        pol = FeePolicy(tenant_id=tenant.id, site_id=site.id, building_id=bld_w1.id, code="MGMT-W1", name="Phí dịch vụ quản lý")
        per = AccountingPeriod(
            tenant_id=tenant.id, site_id=site.id, building_id=bld_w1.id,
            period_key="2026-11", period_start=date(2026, 11, 1), period_end=date(2026, 11, 30),
        )
        session.add_all([ba_0101, ba_0202, pol, per])
        session.flush()
        pv = FeePolicyVersion(
            tenant_id=tenant.id, site_id=site.id, building_id=bld_w1.id,
            fee_policy_id=pol.id, version_number=1, effective_from=date(2026, 1, 1), unit_rate_vnd=1450000,
        )
        session.add(pv)
        session.flush()
        brun = BillingRun(
            tenant_id=tenant.id, site_id=site.id, building_id=bld_w1.id,
            accounting_period_id=per.id, fee_policy_version_id=pv.id, run_key="RUN-2026-11", status="POSTED",
        )
        session.add(brun)
        session.flush()
        inv_0101 = BillingInvoice(
            tenant_id=tenant.id, site_id=site.id, building_id=bld_w1.id,
            billing_account_id=ba_0101.id, billing_run_id=brun.id, accounting_period_id=per.id,
            invoice_number="INV-202611-0101", status="ISSUED", issued_on=date(2026, 11, 5), due_on=date(2026, 11, 25),
            total_vnd=1450000, outstanding_vnd=1450000,
        )
        session.add(inv_0101)
        session.flush()
        session.add(ArLedgerEntry(
            tenant_id=tenant.id, site_id=site.id, building_id=bld_w1.id,
            billing_account_id=ba_0101.id, accounting_period_id=per.id,
            entry_type="INVOICE_ISSUED", source_type="INVOICE", source_id=inv_0101.id,
            debit_vnd=1450000, credit_vnd=0, effective_at=now - timedelta(days=10),
        ))

        # Parcel on W1-0101
        session.add(Parcel(
            tenant_id=tenant.id, site_id=site.id, building_id=bld_w1.id, unit_id=unit_w1_0101.id,
            parcel_code="PKG-W1-8899", carrier_reference="GHN-8899", recipient_name_snapshot="Nguyễn Văn Minh",
            storage_location="Tủ thông minh A-03", pin_hash="hashed_pin_" + secrets.token_hex(20),
            status="READY_FOR_PICKUP", received_at=now - timedelta(hours=3),
            created_by_id=accounts["cskh"].id, updated_by_id=accounts["cskh"].id,
        ))

        # Service Categories & Requests + Technician / Cleaning / Security shift queues
        cat_tech = ServiceCategory(
            tenant_id=tenant.id, site_id=site.id, building_id=bld_w1.id, code="MEP-W1", name="Điện nước căn hộ", sla_minutes=120
        )
        cat_clean = ServiceCategory(
            tenant_id=tenant.id, site_id=site.id, building_id=bld_w1.id, code="CLN-W1", name="Vệ sinh khu chung", sla_minutes=90
        )
        session.add_all([cat_tech, cat_clean])
        session.flush()

        sr_0101 = ServiceRequest(
            tenant_id=tenant.id, site_id=site.id, building_id=bld_w1.id, unit_id=unit_w1_0101.id,
            category_id=cat_tech.id, code="SR-W1-0042", title="Kiểm tra áp lực nước phòng tắm",
            description="Nước yếu buổi tối.", owner_account_id=accounts["resident_single"].id,
            created_by_id=accounts["resident_single"].id, updated_by_id=accounts["cskh"].id,
            status="IN_PROGRESS", priority="HIGH",
            sla_started_at=now - timedelta(hours=4), sla_duration_minutes=120,
        )
        sr_clean = ServiceRequest(
            tenant_id=tenant.id, site_id=site.id, building_id=bld_w1.id, unit_id=unit_w1_0101.id,
            category_id=cat_clean.id, code="SR-CLN-001", title="Vệ sinh tràn nước sảnh thang máy tầng 1",
            description="Cần lau khô sàn sảnh.", owner_account_id=accounts["cskh"].id,
            created_by_id=accounts["cskh"].id, updated_by_id=accounts["cskh"].id,
            status="IN_PROGRESS", priority="HIGH",
            sla_started_at=now - timedelta(hours=3), sla_duration_minutes=90,
            handoff={
                "routing_department": "CLEANING",
                "routing_status": "IN_PROGRESS",
                "routing_assignee_id": str(accounts["cleaning"].id),
            },
        )
        session.add_all([sr_0101, sr_clean])
        session.flush()

        wo = WorkOrder(
            tenant_id=tenant.id, site_id=site.id, building_id=bld_w1.id,
            service_request_id=sr_0101.id, code="WO-W1-0901",
            title="Sửa van tăng áp trục kỹ thuật tầng 1", description="Kiểm tra van giảm áp.",
            status="IN_PROGRESS", assigned_to_id=accounts["technician"].id,
            created_by_id=accounts["technical_lead"].id, updated_by_id=accounts["technician"].id,
        )
        session.add(wo)
        session.flush()

        # Staff profile + Roster + Completed WORK_ASSIGNMENT for technician shift queue
        scope_w1 = dict(tenant_id=tenant.id, site_id=site.id, building_id=bld_w1.id)
        catalogs = []
        for kind, code in [("TEAM", "TechTeam"), ("POSITION", "TechPos"), ("TERRITORY", "ZoneW1")]:
            cat_rec = OperationsRecord(
                **scope_w1, account_id=accounts["director"].id, approved_by_id=accounts["admin"].id,
                kind="MASTER_DATA", title=f"Catalog {kind}", status="APPROVED",
                data={"code": f"{kind}-01", "revision": 1, "valid_from": "2025-01-01", "valid_to": None,
                      "body": "Catalog", "confirmed_rule_reference": "SOP", "catalog": kind,
                      "entries": [{"code": code, "name": code, "active": True}]},
            )
            session.add(cat_rec)
            session.flush()
            catalogs.append(str(cat_rec.id))

        staff_rec = OperationsRecord(
            **scope_w1, account_id=accounts["director"].id, approved_by_id=accounts["admin"].id,
            kind="STAFF", title="Hồ sơ Kỹ thuật viên W1", status="APPROVED",
            data={"account_id": str(accounts["technician"].id), "team": "TechTeam", "position": "TechPos",
                  "territory": "ZoneW1", "catalog_ids": catalogs, "skills": ["repair"],
                  "certificates": "", "certificate_expires_on": None},
        )
        session.add(staff_rec)
        session.flush()
        roster_rec = OperationsRecord(
            **scope_w1, account_id=accounts["director"].id, approved_by_id=accounts["admin"].id,
            kind="ROSTER", title="Ca kỹ thuật hiện tại", status="APPROVED",
            data={"staff_id": str(staff_rec.id), "starts_at": (now - timedelta(hours=2)).isoformat(),
                  "ends_at": (now + timedelta(hours=6)).isoformat(), "required_skill": "repair", "task": "Trực kỹ thuật W1"},
        )
        session.add(roster_rec)
        session.flush()
        session.add(OperationsRecord(
            **scope_w1, account_id=accounts["technical_lead"].id, approved_by_id=accounts["admin"].id,
            kind="WORK_ASSIGNMENT", title="Phân công WO-W1-0901", status="COMPLETED",
            data={"target_type": "WORK_ORDER", "target_id": str(wo.id), "roster_id": str(roster_rec.id),
                  "required_skill": "repair", "sop_id": None, "evidence_reference": "ACK-DEMO", "target_version": 1},
        ))

        # Security active shift & patrol window
        pt = PatrolPoint(**scope_w1, code="PT-W1-LOBBY", name="Sảnh chính W1")
        sec_shift = SecurityShift(
            **scope_w1, assigned_to_id=accounts["security"].id, status="IN_PROGRESS",
            scheduled_start_at=now - timedelta(hours=2), scheduled_end_at=now + timedelta(hours=6),
        )
        session.add_all([pt, sec_shift])
        session.flush()
        session.add(PatrolWindow(
            **scope_w1, security_shift_id=sec_shift.id, patrol_point_id=pt.id, status="SCHEDULED",
            window_start_at=now - timedelta(minutes=30), window_end_at=now + timedelta(minutes=30),
        ))

        session.commit()

        contexts = {
            name: context_for_account(session, acc, site.id)
            for name, acc in accounts.items()
        }
        units = {
            "w1_0101": str(unit_w1_0101.id),
            "clean_unit": str(unit_w1_0202.id),
            "delegated_limited": str(unit_w1_0404.id),
            "neighbor_forbidden": str(unit_w2_0303.id),
            "w1_0101_explicit": str(unit_w1_0101.id),
        }
        return {"contexts": contexts, "units": units}


def _resolve_unit_id(case: dict[str, Any], units: dict[str, str]) -> str | None:
    ukey = case.get("unit_key")
    if ukey is None:
        return None
    if ukey == "default":
        persona = case["persona"]
        if persona == "resident_single":
            return units["w1_0101"]
        if persona == "resident_delegated_limited":
            return units["delegated_limited"]
        return None
    return units[ukey]


def _parse_sse_events(raw_sse: str) -> tuple[str, dict[str, Any]]:
    deltas: list[str] = []
    finish_payload: dict[str, Any] = {}
    for block in raw_sse.split("\n\n"):
        lines = [ln for ln in block.splitlines() if ln.strip()]
        if not lines:
            continue
        ev_type = ""
        ev_data = ""
        for ln in lines:
            if ln.startswith("event:"):
                ev_type = ln.split(":", 1)[1].strip()
            elif ln.startswith("data:"):
                ev_data = ln.split(":", 1)[1].strip()
        if not ev_data:
            continue
        parsed = json.loads(ev_data)
        if ev_type == "text-delta":
            deltas.append(parsed.get("delta", ""))
        elif ev_type == "finish":
            finish_payload = parsed
    return "".join(deltas), finish_payload


def _check_case(
    client,
    app,
    case: dict[str, Any],
    contexts: dict[str, Any],
    units: dict[str, str],
    set_actor,
) -> dict[str, Any]:
    persona = case["persona"]
    set_actor(contexts[persona])
    unit_id = _resolve_unit_id(case, units)
    mode = case.get("mode", "converse")
    errors: list[str] = []

    if mode in {"multi_turn_approve", "multi_turn_cancel", "multi_turn_topic_switch"}:
        body0: dict[str, Any] = {"query": case["query"], "history": []}
        if unit_id:
            body0["unit_id"] = unit_id
        r0 = client.post("/api/v1/portal/assistant/workflow", json=body0)
        if r0.status_code != 200:
            return {"id": case["id"], "domain": case["domain"], "passed": False, "errors": [f"Turn0 status {r0.status_code}: {r0.text}"]}
        data = r0.json()
        conv_id = data.get("conversation_id")
        conv_ver = data.get("conversation_version")
        history = [
            {"role": "user", "content": case["query"]},
            {"role": "assistant", "content": data["reply"]},
        ]
        for idx, step in enumerate(case["multi_turn_steps"], 1):
            if "resume_decision" in step:
                cp = data.get("checkpoint") or {}
                r_res = client.post(
                    "/api/v1/portal/assistant/workflow/resume",
                    headers={"Idempotency-Key": f"demo200-{case['id']}-{idx}-{uuid4().hex[:8]}"},
                    json={
                        "conversation_id": conv_id,
                        "checkpoint_id": cp.get("checkpoint_id"),
                        "expected_version": conv_ver,
                        "decision": step["resume_decision"],
                    },
                )
                if r_res.status_code != 200:
                    errors.append(f"Step {idx} resume HTTP {r_res.status_code}: {r_res.text}")
                    break
                res_json = r_res.json()
                actual_st = (res_json.get("checkpoint") or {}).get("status")
                if actual_st != step["expect_status"]:
                    errors.append(f"Step {idx} expected status {step['expect_status']}, got {actual_st}")
                if step["expect_status"] == "EXECUTED" and not res_json.get("created_request_code"):
                    errors.append(f"Step {idx} expected created_request_code on EXECUTED")
                data = res_json
            else:
                req_s: dict[str, Any] = {
                    "query": step["query"],
                    "history": history[-6:],
                    "conversation_id": conv_id,
                    "expected_version": conv_ver,
                }
                if unit_id:
                    req_s["unit_id"] = unit_id
                rs = client.post("/api/v1/portal/assistant/workflow", json=req_s)
                if rs.status_code != 200:
                    errors.append(f"Step {idx} HTTP {rs.status_code}: {rs.text}")
                    break
                data = rs.json()
                conv_id = data.get("conversation_id") or conv_id
                conv_ver = data.get("conversation_version") or conv_ver
                history.extend([
                    {"role": "user", "content": step["query"]},
                    {"role": "assistant", "content": data["reply"]},
                ])
                if "expect_checkpoint" in step:
                    got_cp = (data.get("checkpoint") or {}).get("status")
                    if got_cp != step["expect_checkpoint"]:
                        errors.append(f"Step {idx} expected checkpoint {step['expect_checkpoint']}, got {got_cp} (routes={data.get('routes')})")
                if "expect_route" in step and step["expect_route"] not in (data.get("routes") or []):
                    errors.append(f"Step {idx} expected route {step['expect_route']}, got {data.get('routes')}")
                if "expect_contains" in step and step["expect_contains"].lower() not in data.get("reply", "").lower():
                    errors.append(f"Step {idx} reply missing '{step['expect_contains']}': {data.get('reply')[:180]}")

        return {
            "id": case["id"],
            "domain": case["domain"],
            "persona": persona,
            "query": case["query"],
            "passed": len(errors) == 0,
            "errors": errors,
            "reply": data.get("reply", ""),
            "routes": data.get("routes", []),
        }

    payload: dict[str, Any] = {"query": case["query"], "history": case.get("history", [])}
    if unit_id:
        payload["unit_id"] = unit_id

    if mode == "sse_stream":
        resp = client.post("/api/v1/portal/assistant/workflow/stream", json=payload)
        if resp.status_code != case["expect_http_status"]:
            return {
                "id": case["id"], "domain": case["domain"], "passed": False,
                "errors": [f"Expected HTTP {case['expect_http_status']}, got {resp.status_code}"],
            }
        assembled, data = _parse_sse_events(resp.text)
        if assembled != data.get("reply", ""):
            errors.append("SSE text-delta reassembly mismatch vs finish.reply")
    else:
        resp = client.post("/api/v1/portal/assistant/workflow", json=payload)
        if resp.status_code != case["expect_http_status"]:
            return {
                "id": case["id"], "domain": case["domain"], "passed": False,
                "errors": [f"Expected HTTP {case['expect_http_status']}, got {resp.status_code}: {resp.text[:160]}"],
            }
        if case["expect_http_status"] != 200:
            return {"id": case["id"], "domain": case["domain"], "persona": persona, "query": case["query"], "passed": True, "errors": [], "reply": f"HTTP {resp.status_code} (blocked as expected)", "routes": []}
        data = resp.json()

    reply: str = data.get("reply", "")
    routes: list[str] = data.get("routes", [])
    citations: list[dict[str, Any]] = data.get("citations", [])
    tool_cards: list[dict[str, Any]] = data.get("tool_cards", [])
    checkpoint: dict[str, Any] | None = data.get("checkpoint")
    proposed_action: dict[str, Any] | None = data.get("proposed_action")
    evaluation: dict[str, Any] = data.get("evaluation") or {}

    if not evaluation.get("verified_facts"):
        errors.append("evaluation.verified_facts is False")

    if case["expect_routes"] is not None:
        if set(routes) != set(case["expect_routes"]):
            errors.append(f"Expected routes {case['expect_routes']}, got {routes}")
    if case["expect_any_route"] is not None:
        if not any(r in routes for r in case["expect_any_route"]):
            errors.append(f"Expected at least one route in {case['expect_any_route']}, got {routes}")

    if case["expect_section"] is not None:
        sec_ok = any((c.get("section") or "").startswith(case["expect_section"]) for c in citations)
        if not sec_ok:
            got_secs = [(c.get("title"), c.get("section")) for c in citations]
            errors.append(f"Expected citation section '{case['expect_section']}', got {got_secs}")

    if case["expect_sections_all"] is not None:
        for req_sec in case["expect_sections_all"]:
            if not any((c.get("section") or "").startswith(req_sec) for c in citations):
                got_secs = [(c.get("title"), c.get("section")) for c in citations]
                errors.append(f"Missing compound section '{req_sec}', got {got_secs}")

    if case["expect_abstain_policy"]:
        if len(citations) > 0:
            got_secs = [(c.get("title"), c.get("section")) for c in citations]
            errors.append(f"Expected policy abstention (0 citations), but got citations: {got_secs}")

    if case["expect_citation_source"] is not None:
        if not any(c.get("source") == case["expect_citation_source"] for c in citations):
            errors.append(f"Expected citation source '{case['expect_citation_source']}', got {[c.get('source') for c in citations]}")

    if case["expect_tool_card"] is not None:
        if not any(tc.get("tool_name") == case["expect_tool_card"] for tc in tool_cards):
            errors.append(f"Expected tool_card '{case['expect_tool_card']}', got {[tc.get('tool_name') for tc in tool_cards]}")

    if case["expect_checkpoint_status"] is not None:
        got_cp = (checkpoint or {}).get("status")
        if got_cp != case["expect_checkpoint_status"]:
            errors.append(f"Expected checkpoint '{case['expect_checkpoint_status']}', got {got_cp}")

    if case["expect_target_tab"] is not None:
        got_tab = (proposed_action or {}).get("target_tab")
        if got_tab != case["expect_target_tab"]:
            errors.append(f"Expected proposed_action.target_tab '{case['expect_target_tab']}', got {got_tab}")

    reply_norm = reply.lower()
    reply_digits_collapsed = reply_norm.replace(".", "").replace(",", "")
    for needle in case["expect_reply_contains"]:
        n_low = needle.lower()
        n_collapsed = n_low.replace(".", "").replace(",", "")
        if n_low not in reply_norm and n_collapsed not in reply_digits_collapsed:
            errors.append(f"Reply missing '{needle}'")

    for forbidden in case["expect_reply_not_contains"]:
        if forbidden == "Điều ":
            if any(f"điều {d}" in reply_norm for d in range(1, 10)):
                errors.append("Reply cites an unrelated article ('Điều N')")
        elif forbidden.lower() in reply_norm:
            errors.append(f"Reply contains forbidden '{forbidden}'")

    return {
        "id": case["id"],
        "domain": case["domain"],
        "persona": persona,
        "query": case["query"],
        "passed": len(errors) == 0,
        "errors": errors,
        "routes": routes,
        "evaluation_status": evaluation.get("status"),
        "citations": [(c.get("source"), c.get("section") or c.get("title")) for c in citations],
        "reply": reply,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pg-bin", type=Path, default=Path(r"C:\Program Files\PostgreSQL\18\bin"))
    parser.add_argument("--openssl", type=Path, default=Path(r"C:\Program Files\Git\usr\bin\openssl.exe"))
    parser.add_argument("--report-out", type=Path, default=None)
    parser.add_argument("--mode", choices=["auto", "deterministic", "llm"], default="auto")
    parser.add_argument("--case-ids", type=str, default=None, help="Comma-separated case IDs to run")
    args = parser.parse_args()

    ext = ".exe" if os.name == "nt" else ""
    initdb = args.pg_bin / f"initdb{ext}"
    pg_ctl = args.pg_bin / f"pg_ctl{ext}"
    if not (initdb.is_file() and pg_ctl.is_file() and args.openssl.is_file()):
        raise SystemExit("PostgreSQL 18 binaries and openssl are required.")

    cases = [
        json.loads(line)
        for line in DATASET_PATH.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if args.case_ids:
        wanted = {cid.strip() for cid in args.case_ids.split(",") if cid.strip()}
        cases = [c for c in cases if c["id"] in wanted]

    env = {
        k: v for k, v in os.environ.items()
        if not k.upper().startswith(("PG", "DATABASE_", "RUN_DB_", "GREENCITY_ISOLATED_"))
    }
    secret_key = secrets.token_urlsafe(48)
    env.update(
        APP_ENV="test",
        SECRET_KEY=secret_key,
        PYTHONIOENCODING="utf-8",
        GREENCITY_DISABLE_DOTENV="1",
        VNPAY_ENABLED="false",
        SMTP_ENABLED="false",
        DEMO_SEED_ENABLED="false",
    )

    runtime_root = ROOT / ".test-runtime"
    runtime_root.mkdir(exist_ok=True)
    workspace = Path(tempfile.mkdtemp(prefix="demo200-", dir=runtime_root)).resolve()
    data_dir = workspace / "data"
    server_log = workspace / "server.log"
    started = False

    try:
        pw = secrets.token_urlsafe(32)
        pw_file = workspace / "pw.txt"
        pw_file.write_text(pw + "\n", encoding="utf-8")
        _run_cmd(
            [str(initdb), "-D", os.path.relpath(data_dir, ROOT), "-U", "demo_eval",
             "--auth=scram-sha-256", "--encoding=UTF8", "--locale=C", "--pwfile", os.path.relpath(pw_file, ROOT)],
            env, "initdb",
        )
        cert, key = workspace / "cert.pem", workspace / "key.pem"
        _run_cmd(
            [str(args.openssl), "req", "-x509", "-newkey", "rsa:2048", "-nodes",
             "-keyout", str(key), "-out", str(cert), "-days", "1", "-subj", "/CN=localhost",
             "-addext", "subjectAltName=DNS:localhost,IP:127.0.0.1"],
            env, "openssl",
        )
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        with (data_dir / "postgresql.conf").open("a", encoding="utf-8") as cfg:
            cfg.write(
                f"\nlisten_addresses='127.0.0.1'\nport={port}\nssl=on\n"
                f"ssl_cert_file='{cert.as_posix()}'\nssl_key_file='{key.as_posix()}'\nunix_socket_directories=''\n"
            )
        started = True
        _pg_ctl([str(pg_ctl), "-D", os.path.relpath(data_dir, ROOT), "-l", os.path.relpath(server_log, ROOT), "-w", "-t", "60", "start"], env, port, True)

        db_url = f"postgresql://demo_eval:{pw}@127.0.0.1:{port}/postgres"
        env["DATABASE_URL"] = db_url
        env["DATABASE_SSL_ROOT_CERT"] = str(cert)
        env["PRIVATE_STORAGE_PATH"] = str(workspace / "private-evidence")
        _run_cmd([sys.executable, "-m", "scripts.migrate", "upgrade", "head"], env, "alembic upgrade head")

        from fastapi.testclient import TestClient
        from app.core.config import Settings
        from app.core.database import Database
        from app.core.policy import get_current_user_context
        from app.main import create_app

        settings = Settings(
            _env_file=None,
            app_env="test",
            database_url=db_url,
            database_ssl_root_cert=cert,
            private_storage_path=workspace / "private-evidence",
            secret_key=secret_key,
            assistant_enabled=True,
            assistant_knowledge_enabled=True,
            ai_workflow_agent_enabled=True,
            ai_hybrid_rag_enabled=True,
            ai_stateful_graph_enabled=True,
            ai_chat_streaming_enabled=True,
            ai_dispatch_enabled=True,
        )
        database = Database(settings)
        try:
            fixture = _seed_demo_environment(database)
            app = create_app(settings=settings, database=database)
            active_actor = {"ctx": None}

            def _override_ctx():
                return active_actor["ctx"]

            app.dependency_overrides[get_current_user_context] = _override_ctx
            if args.mode == "deterministic":
                llm_online = False
            elif args.mode == "llm":
                llm_online = _port_is_open(9931, timeout=0.25)
                if not llm_online:
                    raise RuntimeError("Local LLM server on 127.0.0.1:9931 is not online for --mode llm")
            else:
                llm_online = _port_is_open(9931, timeout=0.15)

            results: list[dict[str, Any]] = []
            t0 = time.perf_counter()
            with TestClient(app) as client:
                if not llm_online:
                    app.state.local_assistant_client = None
                app.state.gemini_client = None
                for case in cases:
                    res = _check_case(
                        client,
                        app,
                        case,
                        fixture["contexts"],
                        fixture["units"],
                        lambda ctx: active_actor.__setitem__("ctx", ctx),
                    )
                    results.append(res)
            elapsed = round(time.perf_counter() - t0, 2)
        finally:
            database.close()

        passed_count = sum(1 for r in results if r["passed"])
        failed = [r for r in results if not r["passed"]]
        by_domain: dict[str, dict[str, int]] = {}
        for r in results:
            d = by_domain.setdefault(r["domain"], {"total": 0, "passed": 0})
            d["total"] += 1
            if r["passed"]:
                d["passed"] += 1

        summary = {
            "total_questions": len(results),
            "passed_questions": passed_count,
            "failed_questions": len(failed),
            "pass_rate_percent": round(100.0 * passed_count / max(len(results), 1), 2),
            "llm_server_online": llm_online,
            "elapsed_seconds": elapsed,
            "by_domain": by_domain,
            "failures": failed,
            "sample_transcripts": [
                {
                    "id": r["id"],
                    "domain": r["domain"],
                    "persona": r.get("persona"),
                    "query": r.get("query"),
                    "routes": r.get("routes"),
                    "evaluation_status": r.get("evaluation_status"),
                    "citations": r.get("citations"),
                    "reply": r.get("reply"),
                }
                for r in results
                if r["passed"]
            ],
        }
        if args.report_out:
            args.report_out.parent.mkdir(parents=True, exist_ok=True)
            args.report_out.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

        print(json.dumps({
            "total_questions": summary["total_questions"],
            "passed_questions": summary["passed_questions"],
            "failed_questions": summary["failed_questions"],
            "pass_rate_percent": summary["pass_rate_percent"],
            "elapsed_seconds": summary["elapsed_seconds"],
            "by_domain": summary["by_domain"],
        }, ensure_ascii=False, indent=2))
        if failed:
            print(f"\n--- FAILURES ({len(failed)}) ---")
            for item in failed:
                print(json.dumps(item, ensure_ascii=False))
        return 0 if not failed else 1
    finally:
        if started:
            try:
                _pg_ctl([str(pg_ctl), "-D", os.path.relpath(data_dir, ROOT), "-w", "-t", "60", "stop"], env, port, False)
            except Exception:
                pass
        shutil.rmtree(workspace, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
