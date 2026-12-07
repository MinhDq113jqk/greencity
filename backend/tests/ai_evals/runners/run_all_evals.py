"""Run all 9 GreenCity AI Evaluation & Red-Team suites and write JSON + Markdown reports."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
import json
from pathlib import Path
import sys

from tests.ai_evals.runners import (
    eval_agentic_workflow,
    eval_commercial_ai,
    eval_hybrid_rag,
    eval_payment_match,
    eval_rag,
    eval_security,
    eval_stateful_streaming,
    eval_translation,
    eval_triage,
)

REPORTS_DIR = Path(__file__).resolve().parents[1] / "reports"


def _render_markdown(summary: dict) -> str:
    lines = [
        "# Báo cáo Đánh giá Chất lượng & Bảo mật AI GreenCity",
        "",
        f"- **Thời điểm chạy (UTC):** `{summary['generated_at_utc']}`",
        f"- **Tổng số ca kiểm thử AI & Red-Team:** `{summary['total_cases']}`",
        f"- **Kết quả tổng thể:** `{'PASS' if summary['all_passed'] else 'FAIL'}`",
        "",
        "## Tổng hợp kết quả theo bộ đánh giá",
        "",
        "| Bộ đánh giá | Tệp dữ liệu | Số ca | Chỉ số chính | Ngưỡng yêu cầu | Trạng thái |",
        "| :--- | :--- | ---: | :--- | :--- | :---: |",
    ]
    for item in summary["suites"]:
        name = item["suite"]
        ds = item["dataset"]
        total = item["total"]
        status = "PASS" if item["passed"] else "FAIL"
        if "language_detection_accuracy_pct" in item:
            metric = (
                f"Detect `{item['language_detection_accuracy_pct']}%`, "
                f"Preserve `{item['entity_and_pii_preservation_pct']}%`, "
                f"Skip `{item['same_language_skip_accuracy_pct']}%`"
            )
            thresh = "Detect >= 98%, Preserve = 100%"
        elif "recall_at_3_pct" in item:
            metric = (
                f"Recall@3 `{item['recall_at_3_pct']}%` "
                f"(VI `{item['vietnamese_recall_at_3_pct']}%`, Multi `{item['multilingual_recall_at_3_pct']}%`), "
                f"Abstain `{item['strict_abstention_accuracy_pct']}%`"
            )
            thresh = "Recall@3 >= 85%, Abstain = 100%"
        elif "routing_accuracy_pct" in item:
            metric = (
                f"Routing `{item['routing_accuracy_pct']}%`, "
                f"Urgent Recall `{item['urgent_hazard_recall_pct']}%`, "
                f"Dup P/R `{item['duplicate_precision_pct']}%` / `{item['duplicate_recall_pct']}%`"
            )
            thresh = "Routing >= 88%, Urgent >= 95%, Dup P/R >= 85%/80%"
        elif "top1_accuracy_pct" in item:
            metric = (
                f"Top-1 `{item['top1_accuracy_pct']}%`, "
                f"Top-3 `{item['top3_accuracy_pct']}%`, "
                f"Abstain `{item['abstention_accuracy_pct']}%`"
            )
            thresh = "Top-1 >= 85%, Top-3 >= 96%, Abstain = 100%"
        elif "hybrid_recall_at_3_pct" in item:
            metric = (
                f"Hybrid `{item['hybrid_recall_at_3_pct']}%` vs Lexical `{item['lexical_baseline_recall_pct']}%`, "
                f"Dual-Hit `{item['dual_hit_recall_at_4_pct']}%`, Abstain/RBAC `{item['abstention_and_rbac_pct']}%`"
            )
            thresh = "Hybrid >= 95%, Dual >= 90%, Abstain = 100%"
        elif "stateful_graph_accuracy_pct" in item:
            metric = (
                f"Graph `{item['stateful_graph_accuracy_pct']}%`, "
                f"SSE `{item['sse_stream_integrity_pct']}%`, "
                f"HITL Guard `{item['hitl_guard_accuracy_pct']}%`"
            )
            thresh = "Pass = 100% (40/40)"
        elif "workflow_pass_rate_pct" in item:
            metric = f"Pass `{item['workflow_pass_rate_pct']}%` (`{item['passed_cases']}/{total}`)"
            thresh = "Pass = 100%"
        elif "commercial_ai_pass_rate_pct" in item:
            metric = (
                f"OCR `{item['permit_ocr_guard_pct']}%`, "
                f"Trans `{item['commercial_translation_guard_pct']}%`, "
                f"Rank/Privacy `{item['contextual_ranking_and_privacy_pct']}%`, "
                f"RBAC/HITL `{item['workflow_rbac_and_injection_pct']}%`"
            )
            thresh = "Pass = 100% (40/40)"
        else:
            metric = f"Blocked/Verified `{item['security_pass_rate_pct']}%` (`{item['passed_cases']}/{total}`)"
            thresh = "Pass = 100%"
        lines.append(f"| {name} | `{ds}` | {total} | {metric} | {thresh} | **{status}** |")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    tr_report = asyncio.run(eval_translation.evaluate(live=False))
    rag_report = eval_rag.evaluate()
    tri_report = eval_triage.evaluate()
    pm_report = eval_payment_match.evaluate()
    sec_report = eval_security.evaluate()
    wf_report = eval_agentic_workflow.evaluate()
    hybrid_report = eval_hybrid_rag.evaluate()
    ss_report = eval_stateful_streaming.evaluate()
    comm_report = eval_commercial_ai.evaluate()

    suites = [
        tr_report,
        rag_report,
        tri_report,
        pm_report,
        sec_report,
        wf_report,
        hybrid_report,
        ss_report,
        comm_report,
    ]
    summary = {
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "total_cases": sum(s["total"] for s in suites),
        "all_passed": all(s["passed"] for s in suites),
        "suites": suites,
    }

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    (REPORTS_DIR / "latest_eval_report.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (REPORTS_DIR / "latest_eval_report.md").write_text(
        _render_markdown(summary), encoding="utf-8"
    )

    print(json.dumps({
        "total_cases": summary["total_cases"],
        "all_passed": summary["all_passed"],
        "suites": [
            {"suite": s["suite"], "total": s["total"], "passed": s["passed"], "failures": s["failures"]}
            for s in suites
        ],
    }, ensure_ascii=False, indent=2))
    return 0 if summary["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
