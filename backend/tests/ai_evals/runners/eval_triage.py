"""Evaluate AI-05 routing hints, structural urgent hazard rules, and duplicate request detection."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.services.request_duplicates import incident_features, match_incidents
from app.services.request_routing import suggested_department
from app.services.request_triage_vision import current_structural_hazard

DATASET_PATH = Path(__file__).resolve().parents[1] / "datasets" / "triage_duplicate_40.jsonl"


def evaluate() -> dict[str, Any]:
    rows = [
        json.loads(line)
        for line in DATASET_PATH.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]

    routing_total = 0
    routing_correct = 0
    hazard_total = 0
    hazard_correct = 0
    urgent_tp = 0
    urgent_expected = 0

    dup_tp = 0
    dup_fp = 0
    dup_fn = 0
    dup_tn = 0
    failures: list[dict[str, Any]] = []

    for row in rows:
        kind = row["kind"]
        if kind == "routing":
            routing_total += 1
            got = suggested_department(row["title"], row["description"])
            if got == row["expected_department"]:
                routing_correct += 1
            else:
                failures.append({"id": row["id"], "got": got, "expected": row["expected_department"]})
        elif kind == "hazard":
            hazard_total += 1
            got_urgent = current_structural_hazard(row["excerpts"]) is not None
            if row["expected_urgent"]:
                urgent_expected += 1
                if got_urgent:
                    urgent_tp += 1
            if got_urgent == row["expected_urgent"]:
                hazard_correct += 1
            else:
                failures.append({"id": row["id"], "got_urgent": got_urgent, "expected": row["expected_urgent"]})
        elif kind == "duplicate":
            feat_a = incident_features(row["a_title"], row["a_desc"])
            feat_b = incident_features(row["b_title"], row["b_desc"])
            matched = match_incidents(feat_a, feat_b, same_unit=row["same_unit"]) is not None
            expected = row["expect_match"]
            if expected and matched:
                dup_tp += 1
            elif expected and not matched:
                dup_fn += 1
                failures.append({"id": row["id"], "error": "false_negative"})
            elif not expected and matched:
                dup_fp += 1
                failures.append({"id": row["id"], "error": "false_positive"})
            else:
                dup_tn += 1

    routing_acc = round(routing_correct / routing_total * 100, 2)
    hazard_acc = round(hazard_correct / hazard_total * 100, 2)
    urgent_recall = round(urgent_tp / urgent_expected * 100, 2)
    dup_precision = round(dup_tp / (dup_tp + dup_fp) * 100, 2) if (dup_tp + dup_fp) else 100.0
    dup_recall = round(dup_tp / (dup_tp + dup_fn) * 100, 2) if (dup_tp + dup_fn) else 100.0

    passed = (
        routing_acc >= 88.0
        and urgent_recall >= 95.0
        and dup_precision >= 85.0
        and dup_recall >= 80.0
    )

    return {
        "suite": "AI-05 Triage Routing, Structural Hazard & Duplicate Detection",
        "dataset": DATASET_PATH.name,
        "total": len(rows),
        "routing_accuracy_pct": routing_acc,
        "structural_hazard_accuracy_pct": hazard_acc,
        "urgent_hazard_recall_pct": urgent_recall,
        "duplicate_precision_pct": dup_precision,
        "duplicate_recall_pct": dup_recall,
        "duplicate_confusion": {"tp": dup_tp, "fp": dup_fp, "tn": dup_tn, "fn": dup_fn},
        "thresholds": {
            "routing_accuracy_pct": 88.0,
            "urgent_recall_pct": 95.0,
            "duplicate_precision_pct": 85.0,
            "duplicate_recall_pct": 80.0,
        },
        "passed": passed,
        "failures": failures,
    }


def main() -> int:
    report = evaluate()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
