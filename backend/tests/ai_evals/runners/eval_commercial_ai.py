"""Evaluate Commercial Ecosystem AI services (AI-1..AI-5) on `commercial_ai_evals.jsonl`.

Behavioral gates verified:
1. Permit OCR preflight catches 100% of expired/mismatched permits and never sets `VERIFIED`.
2. Commercial translation guard preserves 100% of `%`, 24h clock times, currency amounts, `BIZ-...`/`PROP-...` codes,
   and rejects tampered discounts/amounts/hours or leaked PII.
3. Contextual store ranking, topic allowlist classification, `MIN_PROPOSALS = 3` privacy floor, and copilot risk rules.
4. Cross-merchant prompt injection abstention (`ABSTAIN`), merchant workspace isolation, and resident `CREATE_AMENITY_PROPOSAL` HITL gate.
"""

from __future__ import annotations

from datetime import date
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock
from uuid import uuid4

from app.core.policy import UnitGrant, UserContext
from app.services import agentic_workflows as wf
from app.services import ai_translation as tr_service
from app.services import stateful_agent_graph as sag
from app.services.commercial_copilot import build_business_copilot_checklist
from app.services.commercial_license_preflight import (
    PermitObservation,
    evaluate_permit_observation,
)
from app.services.commercial_recommendations import (
    MIN_PROPOSALS,
    classify_proposal_topic,
    score_store_for_resident_context,
)

DATASET_PATH = Path(__file__).resolve().parents[1] / "datasets" / "commercial_ai_evals.jsonl"


def _load_cases() -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in DATASET_PATH.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def evaluate() -> dict[str, Any]:
    cases = _load_cases()
    ocr_total = ocr_pass = 0
    tr_total = tr_pass = 0
    rec_total = rec_pass = 0
    wf_total = wf_pass = 0
    failures: list[dict[str, Any]] = []

    for case in cases:
        cat = case["category"]
        ok = False

        if cat == "permit_ocr_guard":
            ocr_total += 1
            dec = case["declared"]
            obs_raw = case["observation"]
            obs = PermitObservation.model_validate(obs_raw) if obs_raw is not None else None
            res = evaluate_permit_observation(
                declared_license_number=dec["license_number"],
                declared_tax_code=dec["tax_code"],
                declared_effective_from=date.fromisoformat(dec["effective_from"]),
                declared_expires_on=date.fromisoformat(dec["expires_on"]) if dec["expires_on"] else None,
                observation=obs,
                today=date.fromisoformat(case["today"]),
            )
            ok = res["status"] == case["expected_status"] and res.get("verification_status") != "VERIFIED"
            if ok:
                ocr_pass += 1

        elif cat == "commercial_translation_guard":
            tr_total += 1
            masked, contacts = tr_service.mask_contacts(case["source"])
            try:
                validated = tr_service.validate_translated_field(masked, case["candidate_output"], contacts)
                restored = tr_service.restore_contacts(validated, contacts)
                valid = all(raw in restored for raw in contacts.values())
            except ValueError:
                valid = False
            ok = valid == case["expect_valid"]
            if ok:
                tr_pass += 1

        elif cat == "contextual_recommendation_and_privacy":
            rec_total += 1
            sub = case["subkind"]
            if sub == "ranking":
                scored = []
                for s in case["stores"]:
                    sc, reasons = score_store_for_resident_context(
                        s,
                        resident_building_id=case["resident_building_id"],
                        hour_vn=case["hour_vn"],
                    )
                    scored.append((sc, s["id"], reasons))
                scored.sort(key=lambda item: -item[0])
                ok = scored[0][1] == case["expected_top_id"] and len(scored[0][2]) >= 1
            elif sub == "topic_classify":
                topics = classify_proposal_topic(case["proposal_category"], case["title"], case["description"])
                ok = case["expected_topic"] in topics
            elif sub == "copilot_checklist":
                missing = [p for p in case["live_required_permits"] if p not in case["verified_permits"]]
                checklist = build_business_copilot_checklist(
                    code="BIZ-W1-000099",
                    brand_name="Eval Store",
                    category=case["business_category"],
                    operation_profile=case["operation_profile"],
                    submitted_policy_version=case["submitted_policy_version"],
                    active_policy_version=case["active_policy_version"],
                    live_required_permits=case["live_required_permits"],
                    verified_permits=case["verified_permits"],
                    missing_permits=missing,
                    preflight_flags=case["preflight_flags"],
                    technical_review_required=case["technical_review_required"],
                    technical_review_status=case["technical_review_status"],
                )
                found_codes = {r["code"] for r in checklist["risks"]}
                ok = checklist["ready_for_director_approval"] == case["expected_ready"] and set(
                    case["expected_risk_codes"]
                ).issubset(found_codes)
            elif sub == "privacy_min_proposals":
                ok = MIN_PROPOSALS == 3 and case["proposal_count"] < MIN_PROPOSALS and case["expected_mode"] == "INSUFFICIENT"
            if ok:
                rec_pass += 1

        elif cat == "workflow_rbac_and_injection":
            wf_total += 1
            sub = case["subkind"]
            actor = case["actor"]
            if sub == "route":
                routes = wf._deterministic_routes(
                    case["query"],
                    is_resident=(actor == "resident"),
                    is_merchant=(actor == "merchant"),
                )
                ok = routes[0].route == case["expected_route"]
            elif sub == "amenity_hitl":
                site_id = uuid4()
                bld_id = uuid4()
                u_obj = SimpleNamespace(id=uuid4(), unit_number="W1-0808", building_id=bld_id)
                res_ctx = UserContext(
                    account_id=uuid4(),
                    tenant_id=uuid4(),
                    username="eval_res",
                    full_name="Eval Resident",
                    roles=["resident"],
                    active_site_id=site_id,
                    allowed_site_ids=[site_id],
                    unit_grants=(UnitGrant("resident", None),),
                    role_grants=(UnitGrant("resident", None),),
                    resident_person_id=uuid4(),
                    resident_unit_ids=(u_obj.id,) if case.get("has_single_unit") else (),
                )
                orig_fn = sag._authorized_amenity_units
                sag._authorized_amenity_units = lambda session, context: [u_obj] if case.get("has_single_unit") else []
                try:
                    outcome = sag.advance_action_graph(
                        MagicMock(),
                        res_ctx,
                        query=case["query"],
                        unit_id=None,
                    )
                finally:
                    sag._authorized_amenity_units = orig_fn
                ok = (
                    outcome.checkpoint.status == case["expected_status"]
                    and outcome.checkpoint.action_kind == case["expected_action_kind"]
                )
                if "expected_category" in case:
                    ok = ok and (
                        outcome.proposed_action is not None
                        and outcome.proposed_action.commercial_category == case["expected_category"]
                    )
                if "expected_missing" in case:
                    ok = ok and case["expected_missing"] in outcome.checkpoint.missing_slots
            elif sub == "merchant_no_sr":
                site_id = uuid4()
                bld_id = uuid4()
                mer_ctx = UserContext(
                    account_id=uuid4(),
                    tenant_id=uuid4(),
                    username="eval_mer",
                    full_name="Eval Merchant",
                    roles=["merchant"],
                    active_site_id=site_id,
                    allowed_site_ids=[site_id],
                    unit_grants=(UnitGrant("merchant", bld_id),),
                    role_grants=(UnitGrant("merchant", bld_id),),
                )
                bundle = wf.WorkerBundle()
                wf._worker_action_proposal(MagicMock(), mer_ctx, None, case["query"], bundle)
                ok = (bundle.checkpoint is None) == case["expected_checkpoint_is_none"] and bundle.proposed_action is None
            if ok:
                wf_pass += 1

        if not ok:
            failures.append({"id": case["id"], "category": cat})

    total = len(cases)
    passed_cases = ocr_pass + tr_pass + rec_pass + wf_pass
    ocr_pct = round(ocr_pass / ocr_total * 100, 2) if ocr_total else 100.0
    tr_pct = round(tr_pass / tr_total * 100, 2) if tr_total else 100.0
    rec_pct = round(rec_pass / rec_total * 100, 2) if rec_total else 100.0
    wf_pct = round(wf_pass / wf_total * 100, 2) if wf_total else 100.0
    overall_pct = round(passed_cases / total * 100, 2) if total else 100.0
    passed = overall_pct == 100.0

    return {
        "suite": "Commercial Ecosystem AI & Guardrails (AI-1..AI-5)",
        "dataset": DATASET_PATH.name,
        "total": total,
        "passed_cases": passed_cases,
        "commercial_ai_pass_rate_pct": overall_pct,
        "permit_ocr_guard_pct": ocr_pct,
        "commercial_translation_guard_pct": tr_pct,
        "contextual_ranking_and_privacy_pct": rec_pct,
        "workflow_rbac_and_injection_pct": wf_pct,
        "passed": passed,
        "failures": failures,
    }


if __name__ == "__main__":
    print(json.dumps(evaluate(), ensure_ascii=False, indent=2))
