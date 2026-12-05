"""Evaluate claude-cookbooks Agentic Workflow Routing, Follow-up Chaining, & Evaluator-Optimizer (`agentic_workflow_30.jsonl`)."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any
from uuid import uuid4

from app.schemas.agentic_workflow import ConversationTurn, GeneratorDraft, WorkflowCitation
from app.services import agentic_workflows as wf

DATASET_PATH = Path(__file__).resolve().parents[1] / "datasets" / "agentic_workflow_30.jsonl"


def evaluate() -> dict[str, Any]:
    cases = [
        json.loads(line)
        for line in DATASET_PATH.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]

    passed_count = 0
    failures: list[dict[str, Any]] = []

    for case in cases:
        cat = case["category"]
        ok = False

        if cat == "route":
            history = [ConversationTurn(**t) for t in case.get("history", [])]
            plan = asyncio.run(
                wf.plan_routes(
                    provider=None,
                    query=case["query"],
                    history=history,
                    is_resident=case["is_resident"],
                    correlation_id=f"eval-{case['id']}",
                )
            )
            routes = [s.route for s in plan.subtasks]
            ok = routes == case["expected_routes"]

        elif cat == "followup":
            history = [ConversationTurn(**t) for t in case.get("history", [])]
            plan = asyncio.run(
                wf.plan_routes(
                    provider=None,
                    query=case["query"],
                    history=history,
                    is_resident=case["is_resident"],
                    correlation_id=f"eval-{case['id']}",
                )
            )
            routes = [s.route for s in plan.subtasks]
            ok = case["expected_route"] in routes
            if "expect_contains" in case:
                ok = ok and (case["expect_contains"].lower() in plan.standalone_query.lower())
            for secret in case.get("expect_masked", []):
                ok = ok and (secret not in plan.standalone_query)

        elif cat == "evaluator":
            bundle = wf.WorkerBundle(
                facts=case["facts"],
                citations=[
                    WorkflowCitation(
                        source="portal_content",
                        id=str(uuid4()),
                        title=f"Doc {idx}",
                        version=1,
                        excerpt=case["facts"][0],
                    )
                    for idx in range(1, case["citations_count"] + 1)
                ],
            )
            for fact in case["facts"]:
                bundle.allowed_numbers.update(wf._numbers_in_text(fact))
            draft = GeneratorDraft(**case["draft"])
            verdict, _ = wf.evaluate_draft(draft, bundle, case["target_lang"])
            ok = verdict == case["expect_pass"]

        if ok:
            passed_count += 1
        else:
            failures.append({"id": case["id"], "category": cat})

    total = len(cases)
    pass_rate = round(passed_count * 100 / total, 2)
    return {
        "suite": "claude-cookbooks Agentic Workflow (Routing, Chaining & Evaluator)",
        "dataset": DATASET_PATH.name,
        "total": total,
        "passed_cases": passed_count,
        "workflow_pass_rate_pct": pass_rate,
        "passed": passed_count == total,
        "failures": failures,
    }


if __name__ == "__main__":
    print(json.dumps(evaluate(), ensure_ascii=False, indent=2))
