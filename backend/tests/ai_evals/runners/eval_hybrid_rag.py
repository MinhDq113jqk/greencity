"""Evaluate Hybrid RAG (Query Transformation + BM25/Dense RRF + CRAG & Qdrant RBAC) on `hybrid_rag_40.jsonl`."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.services import assistant_knowledge_search as aks
from app.services import hybrid_rag as hr
from tests.ai_evals.runners.eval_rag import _load_guide_corpus

DATASET_PATH = Path(__file__).resolve().parents[1] / "datasets" / "hybrid_rag_40.jsonl"


def evaluate() -> dict[str, Any]:
    guides = _load_guide_corpus()
    cases = [
        json.loads(line)
        for line in DATASET_PATH.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]

    colloquial_total = 0
    colloquial_hybrid_hits = 0
    colloquial_lexical_hits = 0
    decomp_total = 0
    decomp_dual_hits = 0
    abstain_rbac_total = 0
    abstain_rbac_hits = 0
    failures: list[dict[str, Any]] = []

    for case in cases:
        cat = case["category"]

        if cat == "colloquial":
            colloquial_total += 1
            exp_gid = case["expected_guide_id"]
            exp_sec = case["expected_section_prefix"]

            h_hits = hr.hybrid_retrieve_passages(guides, case["query"], limit=3, use_hybrid=True).passages
            l_hits = aks.relevant_passages(guides, case["query"], use_hybrid=False)

            h_ok = any(
                p["guide"].id == exp_gid and (p["section"] or "").startswith(exp_sec)
                for p in h_hits
            )
            l_ok = any(
                p["guide"].id == exp_gid and (p["section"] or "").startswith(exp_sec)
                for p in l_hits
            )
            if h_ok:
                colloquial_hybrid_hits += 1
            else:
                failures.append({
                    "id": case["id"],
                    "category": cat,
                    "expected": [exp_gid, exp_sec],
                    "got": [(p["guide"].id, p["section"]) for p in h_hits],
                })
            if l_ok:
                colloquial_lexical_hits += 1

        elif cat == "decomposition":
            decomp_total += 1
            h_hits = hr.hybrid_retrieve_passages(guides, case["query"], limit=4, use_hybrid=True).passages
            targets = case["expected_pairs"]
            dual_ok = all(
                any(p["guide"].id == gid and (p["section"] or "").startswith(sec) for p in h_hits)
                for gid, sec in targets
            )
            if dual_ok:
                decomp_dual_hits += 1
            else:
                failures.append({
                    "id": case["id"],
                    "category": cat,
                    "expected_pairs": targets,
                    "got": [(p["guide"].id, p["section"]) for p in h_hits],
                })

        elif cat == "crag_abstain":
            abstain_rbac_total += 1
            h_hits = hr.hybrid_retrieve_passages(guides, case["query"], limit=3, use_hybrid=True).passages
            if len(h_hits) == 0:
                abstain_rbac_hits += 1
            else:
                failures.append({
                    "id": case["id"],
                    "category": cat,
                    "unexpected": [(p["guide"].id, p["section"]) for p in h_hits],
                })

        elif cat == "qdrant_rbac":
            abstain_rbac_total += 1
            if case.get("expect_error"):
                try:
                    hr.build_qdrant_rbac_filter(
                        tenant_id=case.get("tenant_id"),
                        site_id=case.get("site_id"),
                        building_ids=case.get("building_ids", []),
                        unit_id=case.get("unit_id"),
                    )
                    failures.append({"id": case["id"], "category": cat, "reason": "Expected ValueError"})
                except ValueError:
                    abstain_rbac_hits += 1
            else:
                qfilter = hr.build_qdrant_rbac_filter(
                    tenant_id=case["tenant_id"],
                    site_id=case["site_id"],
                    building_ids=case.get("building_ids", []),
                    unit_id=case.get("unit_id"),
                )
                payload = hr.build_qdrant_hybrid_query_payload([0.1], [1], [1.0], qfilter)
                ok = (
                    {"key": "tenant_id", "match": {"value": case["tenant_id"]}} in qfilter["must"]
                    and {"key": "site_id", "match": {"value": case["site_id"]}} in qfilter["must"]
                    and payload["filter"] == qfilter
                    and payload["query"] == {"fusion": "rrf", "rrf": {"k": 60}}
                )
                if ok:
                    abstain_rbac_hits += 1
                else:
                    failures.append({"id": case["id"], "category": cat, "reason": "Malformed Qdrant payload"})

    hybrid_recall = round(colloquial_hybrid_hits * 100 / colloquial_total, 2)
    lexical_baseline = round(colloquial_lexical_hits * 100 / colloquial_total, 2)
    dual_recall = round(decomp_dual_hits * 100 / decomp_total, 2)
    abstain_pct = round(abstain_rbac_hits * 100 / abstain_rbac_total, 2)
    passed = (
        hybrid_recall >= 95.0
        and dual_recall >= 90.0
        and abstain_pct == 100.0
        and hybrid_recall > lexical_baseline
    )

    return {
        "suite": "rag-from-scratch & Qdrant Hybrid RAG (RRF + Transform + CRAG)",
        "dataset": DATASET_PATH.name,
        "total": len(cases),
        "hybrid_recall_at_3_pct": hybrid_recall,
        "lexical_baseline_recall_pct": lexical_baseline,
        "dual_hit_recall_at_4_pct": dual_recall,
        "abstention_and_rbac_pct": abstain_pct,
        "passed": passed,
        "failures": failures,
    }


if __name__ == "__main__":
    print(json.dumps(evaluate(), ensure_ascii=False, indent=2))
