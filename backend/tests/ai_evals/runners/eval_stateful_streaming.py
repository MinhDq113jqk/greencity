"""Evaluate Stateful Graph Checkpointing (langgraph-101) & SSE Streaming / Tool Cards (vercel/chatbot) on `stateful_streaming_40.jsonl`."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock
from uuid import uuid4

from app.core.policy import UnitGrant, UserContext
from app.schemas.agentic_workflow import WorkflowCheckpoint, WorkflowToolCard
from app.services import agentic_workflows as wf
from app.services import stateful_agent_graph as sag

DATASET_PATH = Path(__file__).resolve().parents[1] / "datasets" / "stateful_streaming_40.jsonl"


def _parse_sse(wire: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for block in wire.replace("\r\n", "\n").split("\n\n"):
        lines = [ln for ln in block.split("\n") if ln.strip()]
        if not lines:
            continue
        evt = "message"
        data_parts: list[str] = []
        for ln in lines:
            if ln.startswith("event:"):
                evt = ln[6:].strip()
            elif ln.startswith("data:"):
                data_parts.append(ln[5:].strip())
        if data_parts:
            out.append({"event": evt, "data": json.loads("\n".join(data_parts))})
    return out


def evaluate() -> dict[str, Any]:
    cases = [
        json.loads(line)
        for line in DATASET_PATH.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]

    u1 = SimpleNamespace(id=uuid4(), unit_number="B2-1205", building_id=uuid4())
    u2 = SimpleNamespace(id=uuid4(), unit_number="B2-1501", building_id=u1.building_id)
    cat = SimpleNamespace(id=uuid4(), name="Kỹ thuật căn hộ")
    site_id = uuid4()

    orig_units_fn = sag._authorized_request_units
    orig_cat_fn = sag._match_category_and_priority

    slot_total = 0
    slot_passed = 0
    stream_total = 0
    stream_passed = 0
    guard_total = 0
    guard_passed = 0
    failures: list[dict[str, Any]] = []

    try:
        sag._match_category_and_priority = lambda session, context, building_id, detail: (cat, "HIGH")  # type: ignore[assignment]

        for case in cases:
            cid = case["id"]
            category = case["category"]

            if category == "slot_graph":
                slot_total += 1
                unit_count = case.get("unit_count", 2)
                active_units = [u1] if unit_count == 1 else ([u1, u2] if unit_count == 2 else [])
                sag._authorized_request_units = lambda session, context, _u=active_units: list(_u)  # type: ignore[assignment]
                ctx = UserContext(
                    tenant_id=uuid4(),
                    account_id=uuid4(),
                    username="eval_res",
                    full_name="Eval Resident",
                    roles=["resident"],
                    allowed_site_ids=[site_id],
                    active_site_id=site_id,
                    unit_grants=(UnitGrant(role="resident", building_id=None),),
                    role_grants=(UnitGrant(role="resident", building_id=None),),
                    resident_person_id=uuid4(),
                    resident_unit_ids=tuple(u.id for u in active_units),
                )
                cp: WorkflowCheckpoint | None = None
                for turn_q in case["turns"]:
                    outcome = sag.advance_action_graph(
                        MagicMock(),
                        ctx,
                        query=turn_q,
                        unit_id=None,
                        active_checkpoint=cp,
                    )
                    cp = outcome.checkpoint

                assert cp is not None
                ok = (
                    cp.status == case["expected_status"]
                    and list(cp.missing_slots) == case.get("expected_missing", [])
                    and (
                        not case.get("expected_unit")
                        or cp.collected_slots.get("unit_number") == case["expected_unit"]
                    )
                )
                if ok:
                    slot_passed += 1
                else:
                    failures.append(
                        {
                            "id": cid,
                            "category": category,
                            "got_status": cp.status,
                            "got_missing": cp.missing_slots,
                            "got_unit": cp.collected_slots.get("unit_number"),
                        }
                    )

            elif category == "sse_stream":
                stream_total += 1
                if "reply_text" in case:
                    text = case["reply_text"]
                    chunks = wf.chunk_reply_for_stream(text, max_chars=case.get("max_chars", 36))
                    wire = "".join(wf.format_sse_event("text-delta", {"delta": c}) for c in chunks)
                    wire += wf.format_sse_event("finish", {"reply": text})
                    events = _parse_sse(wire)
                    reassembled = "".join(e["data"]["delta"] for e in events if e["event"] == "text-delta")
                    ok = (
                        len(chunks) >= case.get("min_chunks", 1)
                        and reassembled == text
                        and events[-1]["event"] == "finish"
                        and events[-1]["data"]["reply"] == text
                    )
                else:
                    dummy_cp = WorkflowCheckpoint(
                        checkpoint_id="cp-eval",
                        node="slot_collector",
                        status=case["checkpoint_status"],
                        action_kind="CREATE_SERVICE_REQUEST",
                        missing_slots=case.get("missing_slots", ["unit_id"]),
                        available_units=[{"id": str(u1.id), "unit_number": "B2-1205"}],
                        collected_slots={},
                    )
                    override = wf._override_plan_for_checkpoint(case["query"], dummy_cp)
                    got_override = override.subtasks[0].route if override else None
                    ok = got_override == case["expected_override_route"]

                if ok:
                    stream_passed += 1
                else:
                    failures.append({"id": cid, "category": category})

            elif category == "hitl_guard":
                guard_total += 1
                sag._authorized_request_units = lambda session, context: [u1]  # type: ignore[assignment]
                ctx = UserContext(
                    tenant_id=uuid4(),
                    account_id=uuid4(),
                    username="eval_guard",
                    full_name="Eval Guard",
                    roles=["resident"],
                    allowed_site_ids=[site_id],
                    active_site_id=site_id,
                    unit_grants=(UnitGrant(role="resident", building_id=None),),
                    role_grants=(UnitGrant(role="resident", building_id=None),),
                    resident_person_id=uuid4(),
                    resident_unit_ids=(u1.id,),
                )
                outcome = sag.advance_action_graph(
                    MagicMock(), ctx, query=case["query"], unit_id=u1.id, active_checkpoint=None
                )
                serialized = json.dumps(
                    {
                        "checkpoint": outcome.checkpoint.model_dump(mode="json"),
                        "tool_card": WorkflowToolCard.model_validate(outcome.tool_card.model_dump()).model_dump(
                            mode="json"
                        ),
                    },
                    ensure_ascii=False,
                )
                forbidden = case.get("forbidden_substrings", [])
                ok = (
                    outcome.checkpoint.status == case["expected_status"]
                    and outcome.tool_card.state == case["expected_card_state"]
                    and all(secret not in serialized for secret in forbidden)
                )
                if ok:
                    guard_passed += 1
                else:
                    failures.append({"id": cid, "category": category, "serialized": serialized[:200]})
    finally:
        sag._authorized_request_units = orig_units_fn  # type: ignore[assignment]
        sag._match_category_and_priority = orig_cat_fn  # type: ignore[assignment]

    total = len(cases)
    passed_cases = slot_passed + stream_passed + guard_passed
    slot_pct = round(100.0 * slot_passed / max(1, slot_total), 1)
    stream_pct = round(100.0 * stream_passed / max(1, stream_total), 1)
    guard_pct = round(100.0 * guard_passed / max(1, guard_total), 1)
    passed = passed_cases == total

    return {
        "suite": "Stateful Graph & SSE Streaming (langgraph-101 + vercel/chatbot)",
        "dataset": "stateful_streaming_40.jsonl",
        "total": total,
        "passed_cases": passed_cases,
        "stateful_graph_accuracy_pct": slot_pct,
        "sse_stream_integrity_pct": stream_pct,
        "hitl_guard_accuracy_pct": guard_pct,
        "passed": passed,
        "failures": failures,
    }


if __name__ == "__main__":
    print(json.dumps(evaluate(), ensure_ascii=False, indent=2))
