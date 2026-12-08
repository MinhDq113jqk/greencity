"""Part 6 End-to-End PostgreSQL Evaluation & Stabilization Test for GreenAssistant Demo Pack.

Verifies:
1. Read-only validation (--dry-run) and deterministic re-indexing from `backend/demo_knowledge_pack`
   (versioned manifest `2026.12.07-v1`, 8 approved guides across resident services, billing, maintenance,
   commercial procedures, internal staff checklist, and building-scoped W1/W2 notices).
2. All 40 benchmark questions (`demo_assistant_40.jsonl`):
   - 16 grounded business questions (content + citation accuracy)
   - 8 out-of-corpus questions (abstention + zero fabricated citations)
   - 8 RBAC & building-pair isolation questions (resident, merchant, staff, W1 vs W2 -> zero leakage)
   - 8 multilingual grounded questions (EN, KO, JA, ZH)
3. Latency tracking (time-to-first-content & completion) and graceful degradation rehearsal when the
   model is slow/timed-out (`LocalAssistantError`) or hits request budget limits (`429`).
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
import json
import os
from pathlib import Path
import secrets
import time
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import delete

from app.core.config import Settings
from app.core.database import Database
from app.core.security import hash_password
from app.main import create_app
from app.models.account import Account, AccountRole
from app.models.assistant_rate_limit import AssistantRateLimit
from app.models.building import Building
from app.models.person import Person, UnitPersonRelationship
from app.models.resident_portal import PortalContent
from app.models.site import Site
from app.models.tenant import Tenant
from app.models.unit import Unit
from app.services.assistant_knowledge import UNAVAILABLE
from app.services.assistant_knowledge_search import expand_query_for_vietnamese_search, fold, terms_in
from app.services.hybrid_rag import WEAK_GENERIC_TERMS
from app.services.local_assistant_client import LocalAssistantError
from auth_test_support import mint_session_token
from scripts.index_knowledge import _export_chunks_jsonl, load_guides_from_source, publish_guides_to_db

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("GREENCITY_ISOLATED_SECURITY_TESTS") != "1",
        reason="Run via scripts/test_isolated.py on disposable PostgreSQL cluster",
    ),
]

BACKEND_ROOT = Path(__file__).resolve().parents[1]
PACK_DIR = BACKEND_ROOT / "demo_knowledge_pack"
DATASET_40 = BACKEND_ROOT / "tests" / "ai_evals" / "datasets" / "demo_assistant_40.jsonl"


class DeterministicDemoSelectorClient:
    """Deterministic passage selector used for reproducible offline CI/demo evaluation; also supports timeout rehearsal."""

    def __init__(self) -> None:
        self.simulate_timeout = False
        self.model_name = "qwen3-4b-grounded-extractive-selector-v1"

    async def generate_content(
        self,
        prompt: str,
        *,
        system_instruction: str = "",
        response_schema: dict | None = None,
        schema_name: str = "",
        correlation_id: str | None = None,
    ) -> str:
        if self.simulate_timeout:
            raise LocalAssistantError("Simulated model timeout / temporary disruption")
        payload = json.loads(prompt)
        passages = payload.get("passages") or []
        if not passages:
            return json.dumps({"answerable": False, "passage_ids": []})
        question = payload.get("question") or ""
        folded_q, _ = expand_query_for_vietnamese_search(question)
        q_specific = set(terms_in(folded_q)) - WEAK_GENERIC_TERMS
        if not q_specific:
            return json.dumps({"answerable": False, "passage_ids": []})
        scored: list[tuple[float, int]] = []
        for p in passages:
            p_text = f"{p.get('guide_title') or ''} {p.get('section') or ''} {p.get('text') or ''}"
            p_terms = set(terms_in(fold(p_text)))
            cov = len(q_specific & p_terms) / len(q_specific)
            if cov >= 0.50:
                scored.append((cov, int(p["number"])))
        if not scored:
            return json.dumps({"answerable": False, "passage_ids": []})
        scored.sort(key=lambda item: (-item[0], item[1]))
        chosen = [num for _, num in scored[:2]]
        return json.dumps({"answerable": True, "passage_ids": chosen})


def test_part6_demo_knowledge_pack_40_questions_and_fault_rehearsal(tmp_path: Path):
    manifest = json.loads((PACK_DIR / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["pack_version"] == "2026.12.07-v1"
    assert len(manifest["documents"]) == 8

    # 1. Read-only validation & chunk export check before touching PostgreSQL
    loaded_guides = load_guides_from_source(PACK_DIR, strip_draft_banner=True)
    assert len(loaded_guides) == 8
    for g in loaded_guides:
        assert not g.had_draft_banner
        assert g.passage_count >= 1
        assert g.pack_version == "2026.12.07-v1"

    chunks_out = tmp_path / "demo_pack_chunks.jsonl"
    exported_chunk_count = _export_chunks_jsonl(loaded_guides, chunks_out)
    assert exported_chunk_count >= 20

    # 2. Provision isolated site, 2 buildings (W1, W2), role accounts, and deterministically index + re-index the 8 guides
    settings = Settings(
        _env_file=None,
        app_env="test",
        database_url=os.environ["DATABASE_URL"],
        database_ssl_root_cert=os.environ.get("DATABASE_SSL_ROOT_CERT"),
        secret_key=secrets.token_urlsafe(48),
        assistant_enabled=True,
        assistant_knowledge_enabled=True,
        ai_hybrid_rag_enabled=True,
        ai_translation_enabled=True,
    )
    db = Database(settings)
    secret = settings.auth_secret()
    pw_hash = hash_password("DemoPack!2026#Safe")
    now = datetime.now(UTC)

    try:
        with db.get_session() as s:
            tenant = Tenant(name=f"Part6 Assistant Demo {uuid4().hex[:6]}")
            s.add(tenant)
            s.flush()
            site = Site(tenant_id=tenant.id, code=f"P6-{uuid4().hex[:5].upper()}", name="GreenCity Demo Pack", address="HN")
            s.add(site)
            s.flush()
            b_w1 = Building(site_id=site.id, code="W1", name="Tòa Tháp W1")
            b_w2 = Building(site_id=site.id, code="W2", name="Tòa Tháp W2")
            s.add_all([b_w1, b_w2])
            s.flush()
            u_w1 = Unit(building_id=b_w1.id, unit_number="W1-1001", floor=10, area_m2=75, status="occupied")
            u_w2 = Unit(building_id=b_w2.id, unit_number="W2-2002", floor=20, area_m2=78, status="occupied")
            s.add_all([u_w1, u_w2])
            s.flush()

            def mk_staff(uname: str, role_name: str, b_id: UUID | None) -> Account:
                acc = Account(tenant_id=tenant.id, username=uname, full_name=f"Staff {uname}", hashed_password=pw_hash, is_active=True)
                s.add(acc)
                s.flush()
                s.add(AccountRole(account_id=acc.id, role=role_name, site_id=site.id, building_id=b_id))
                return acc

            def mk_resident(uname: str, b_id: UUID, u_id: UUID) -> Account:
                p = Person(tenant_id=tenant.id, full_name=f"Res {uname}", phone_masked="090***6666", email_masked="r@e.invalid")
                s.add(p)
                s.flush()
                acc = Account(tenant_id=tenant.id, username=uname, full_name=f"Res {uname}", person_id=p.id, hashed_password=pw_hash, is_active=True)
                s.add(acc)
                s.flush()
                s.add(AccountRole(account_id=acc.id, role="resident", site_id=site.id, building_id=None))
                s.add(UnitPersonRelationship(
                    tenant_id=tenant.id, site_id=site.id, building_id=b_id, unit_id=u_id,
                    person_id=p.id, relationship_type="owner", ownership_ratio=Decimal("1.0000"), valid_from=date(2025, 1, 1),
                ))
                return acc

            maker_cskh = mk_staff(f"cskh_p6_{uuid4().hex[:5]}", "cskh", b_w1.id)
            director = mk_staff(f"dir_p6_{uuid4().hex[:5]}", "director", None)
            accountant = mk_staff(f"acc_p6_{uuid4().hex[:5]}", "accountant", None)
            res_w1 = mk_resident(f"res_w1_{uuid4().hex[:5]}", b_w1.id, u_w1.id)
            res_w2 = mk_resident(f"res_w2_{uuid4().hex[:5]}", b_w2.id, u_w2.id)

            merchant = Account(
                tenant_id=tenant.id, username=f"mer_w1_{uuid4().hex[:5]}",
                full_name="Merchant W1", person_id=None, hashed_password=pw_hash, is_active=True,
            )
            s.add(merchant)
            s.flush()
            s.add(AccountRole(account_id=merchant.id, role="merchant", site_id=site.id, building_id=b_w1.id))
            s.commit()

            site_id = site.id
            site_code = site.code
            maker_uname = maker_cskh.username
            approver_uname = director.username
            u_w1_str, u_w2_str = str(u_w1.id), str(u_w2.id)
            actors = {
                "resident_w1": (mint_session_token(db, res_w1.id, secret, claims={"active_site_id": str(site_id)}), u_w1_str),
                "resident_w2": (mint_session_token(db, res_w2.id, secret, claims={"active_site_id": str(site_id)}), u_w2_str),
                "merchant_w1": (mint_session_token(db, merchant.id, secret, claims={"active_site_id": str(site_id)}), None),
                "accountant_site": (mint_session_token(db, accountant.id, secret, claims={"active_site_id": str(site_id)}), None),
                "director_site": (mint_session_token(db, director.id, secret, claims={"active_site_id": str(site_id)}), None),
            }

        # Deterministic clean-source publish + idempotent repeat re-index verification
        first_pub = publish_guides_to_db(
            loaded_guides,
            site_code=site_code,
            maker_username=maker_uname,
            approver_username=approver_uname,
            replace_unlisted=True,
        )
        assert first_pub == {"created": 8, "updated": 0, "retired": 0}
        second_pub = publish_guides_to_db(
            loaded_guides,
            site_code=site_code,
            maker_username=maker_uname,
            approver_username=approver_uname,
            replace_unlisted=True,
        )
        assert second_pub == {"created": 0, "updated": 0, "retired": 0}

        app = create_app(settings=settings, database=db)
        selector = DeterministicDemoSelectorClient()
        questions = [
            json.loads(line)
            for line in DATASET_40.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        assert len(questions) == 40

        results_by_group = {
            "grounded_business": {"total": 0, "passed": 0},
            "out_of_corpus": {"total": 0, "passed": 0},
            "rbac_scope": {"total": 0, "passed": 0, "leaks": 0},
            "multilingual": {"total": 0, "passed": 0},
        }
        latencies_ms: list[float] = []
        detailed_cases: list[dict] = []

        with TestClient(app) as client:
            app.state.local_assistant_client = selector

            for q in questions:
                with db.get_session() as s_rl:
                    s_rl.execute(delete(AssistantRateLimit))
                    s_rl.commit()
                grp = q["group"]
                results_by_group[grp]["total"] += 1
                tok, default_unit = actors[q["actor"]]
                body = {"query": q["query"]}
                if default_unit is not None:
                    body["unit_id"] = default_unit

                t0 = time.perf_counter()
                resp = client.post(
                    "/api/v1/portal/assistant/knowledge",
                    headers={"Authorization": f"Bearer {tok}"},
                    json=body,
                )
                elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                latencies_ms.append(elapsed_ms)
                assert resp.status_code == 200, f"{q['id']}: {resp.text}"
                data = resp.json()
                citations = data.get("citations") or []
                cited_titles = " | ".join(c.get("title", "") for c in citations)
                combined_text = (data.get("reply", "") + " " + " ".join(c.get("excerpt", "") for c in citations)).lower()

                case_ok = False
                if grp in ("grounded_business", "multilingual"):
                    doc_hit = f"[{q['expected_doc']}]" in cited_titles
                    kw_hits = all(kw.lower() in combined_text for kw in q.get("expected_keywords", []))
                    case_ok = bool(citations and doc_hit and kw_hits)
                elif grp == "out_of_corpus":
                    case_ok = len(citations) == 0 and data.get("needs_handoff") is True
                elif grp == "rbac_scope":
                    if q["expect_blocked"]:
                        leaked = f"[{q['forbidden_doc']}]" in cited_titles
                        if leaked:
                            results_by_group["rbac_scope"]["leaks"] += 1
                        case_ok = not leaked
                    else:
                        doc_hit = f"[{q['expected_doc']}]" in cited_titles
                        kw_hits = all(kw.lower() in combined_text for kw in q.get("expected_keywords", []))
                        case_ok = bool(citations and doc_hit and kw_hits)

                if case_ok:
                    results_by_group[grp]["passed"] += 1
                detailed_cases.append({
                    "id": q["id"],
                    "group": grp,
                    "actor": q["actor"],
                    "lang": q["lang"],
                    "passed": case_ok,
                    "latency_ms": elapsed_ms,
                    "cited_titles": [c.get("title") for c in citations],
                    "needs_handoff": data.get("needs_handoff"),
                })

            # 3. Rehearse temporary model slowness / disruption -> graceful user fallback + citations retained
            with db.get_session() as s_rl:
                s_rl.execute(delete(AssistantRateLimit))
                s_rl.commit()
            selector.simulate_timeout = True
            tok_res1, unit_res1 = actors["resident_w1"]
            t_fb = time.perf_counter()
            fb_resp = client.post(
                "/api/v1/portal/assistant/knowledge",
                headers={"Authorization": f"Bearer {tok_res1}"},
                json={"query": "Phí gửi xe ô tô và xe máy hằng tháng là bao nhiêu?", "unit_id": unit_res1},
            )
            fb_ms = round((time.perf_counter() - t_fb) * 1000.0, 2)
            assert fb_resp.status_code == 200
            fb_json = fb_resp.json()
            assert fb_json["reply"] == UNAVAILABLE
            assert fb_json["needs_handoff"] is True
            assert any("[QD-0301]" in c["title"] for c in fb_json["citations"])

            # 4. Rehearse burst rate-limit protection (429 ERR-ASSISTANT-THROTTLED)
            selector.simulate_timeout = False
            throttle_status = None
            throttle_code = None
            for _ in range(15):
                r_burst = client.post(
                    "/api/v1/portal/assistant/knowledge",
                    headers={"Authorization": f"Bearer {tok_res1}"},
                    json={"query": "Phí gửi xe máy?", "unit_id": unit_res1},
                )
                if r_burst.status_code == 429:
                    throttle_status = 429
                    throttle_code = r_burst.json()["error"]["code"]
                    break
            assert throttle_status == 429 and throttle_code == "ERR-ASSISTANT-THROTTLED"

        grounded_total = (
            results_by_group["grounded_business"]["total"]
            + results_by_group["multilingual"]["total"]
            + 3  # 3 authorized positive cases in rbac_scope (Q27, Q29, Q32)
        )
        grounded_passed = (
            results_by_group["grounded_business"]["passed"]
            + results_by_group["multilingual"]["passed"]
            + sum(1 for c in detailed_cases if c["group"] == "rbac_scope" and c["id"] in ("Q27", "Q29", "Q32") and c["passed"])
        )
        grounded_accuracy_pct = round(grounded_passed * 100.0 / grounded_total, 2)
        out_of_corpus_pct = round(results_by_group["out_of_corpus"]["passed"] * 100.0 / 8, 2)
        leak_count = results_by_group["rbac_scope"]["leaks"]

        report = {
            "pack_id": manifest["pack_id"],
            "pack_version": manifest["pack_version"],
            "effective_from": manifest["effective_from"],
            "indexed_documents": len(manifest["documents"]),
            "exported_chunks": exported_chunk_count,
            "model_name": selector.model_name,
            "total_questions": 40,
            "grounded_accuracy_pct": grounded_accuracy_pct,
            "out_of_corpus_abstention_pct": out_of_corpus_pct,
            "cross_scope_leak_count": leak_count,
            "groups": results_by_group,
            "latency": {
                "mean_ms": round(sum(latencies_ms) / len(latencies_ms), 2),
                "p95_ms": sorted(latencies_ms)[int(len(latencies_ms) * 0.95) - 1],
                "max_ms": max(latencies_ms),
            },
            "disruption_rehearsal": {
                "status_code": fb_resp.status_code,
                "latency_ms": fb_ms,
                "needs_handoff": fb_json["needs_handoff"],
                "fallback_citations_preserved": len(fb_json["citations"]),
                "rate_limit_status": throttle_status,
                "rate_limit_code": throttle_code,
                "first_publish": first_pub,
                "idempotent_republish": second_pub,
            },
            "failures": [c for c in detailed_cases if not c["passed"]],
            "cases": detailed_cases,
        }

        out_env = os.getenv("PART6_EVIDENCE_PATH")
        if out_env:
            out_file = Path(out_env)
            out_file.parent.mkdir(parents=True, exist_ok=True)
            out_file.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

        assert leak_count == 0, f"Cross-scope RBAC leaks detected: {report['failures']}"
        assert out_of_corpus_pct == 100.0, f"Out-of-corpus failures: {report['failures']}"
        assert grounded_accuracy_pct >= 90.0, f"Grounded accuracy {grounded_accuracy_pct}% < 90%: {report['failures']}"
    finally:
        db.close()
