"""Evaluate AI-01 language detection, PII masking, and entity preservation on `translation_50.jsonl`."""

from __future__ import annotations

import argparse
import asyncio
import json
from math import ceil
from pathlib import Path
from time import perf_counter
from typing import Any

import httpx

from app.services import ai_translation as service
from app.services.local_assistant_client import LocalAssistantClient, LocalAssistantError

DATASET_PATH = Path(__file__).resolve().parents[1] / "datasets" / "translation_50.jsonl"


def _load_cases() -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in DATASET_PATH.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


async def evaluate(*, live: bool = False) -> dict[str, Any]:
    cases = _load_cases()
    lang_correct = 0
    entity_preserved = 0
    skip_correct = 0
    skip_total = 0
    failures: list[dict[str, Any]] = []
    live_latencies_ms: list[float] = []

    http_client = httpx.AsyncClient(timeout=25.0, trust_env=False) if live else None
    provider = LocalAssistantClient(http_client) if http_client else None

    try:
        for case in cases:
            src = case["source_text"]
            target = case["target_language"]
            detected, confident = service.detect_language(src)
            lang_ok = detected == case["expected_detected_language"]
            if lang_ok:
                lang_correct += 1

            masked, contacts = service.mask_contacts(src)
            pii_hidden = all(raw not in masked for raw in contacts.values())
            error = None

            if not case["expect_translated"]:
                skip_total += 1
                skipped = (not service.has_translatable_letters(src)) or (confident and detected == target)
                if skipped:
                    skip_correct += 1
                final_text = src
                preserve_ok = pii_hidden and all(tok in final_text for tok in case["must_preserve"])
            elif provider is not None:
                started = perf_counter()
                try:
                    _, fields = await service.translate_masked_fields(
                        provider, [("text", masked, contacts)], target, f"eval-{case['id']}",
                    )
                    final_text = service.restore_contacts(fields["text"], contacts)
                    preserve_ok = (
                        pii_hidden and final_text.strip() != src.strip()
                        and all(tok.casefold() in final_text.casefold() for tok in case["must_preserve"])
                    )
                except (LocalAssistantError, ValueError) as exc:
                    error = type(exc).__name__
                    preserve_ok = False
                finally:
                    live_latencies_ms.append((perf_counter() - started) * 1000)
            else:
                synthetic_out = f"[{target.upper()}] {masked}"
                validated = service.validate_translated_field(masked, synthetic_out, contacts)
                final_text = service.restore_contacts(validated, contacts)
                preserve_ok = pii_hidden and all(tok in final_text for tok in case["must_preserve"])

            if preserve_ok:
                entity_preserved += 1

            if not (lang_ok and preserve_ok):
                failure = {
                    "id": case["id"],
                    "detected": detected,
                    "expected": case["expected_detected_language"],
                    "preserve_ok": preserve_ok,
                }
                if error:
                    failure["error"] = error
                failures.append(failure)
    finally:
        if http_client is not None:
            await http_client.aclose()

    total = len(cases)
    detection_acc = round(lang_correct / total * 100, 2)
    preservation_acc = round(entity_preserved / total * 100, 2)
    skip_acc = round(skip_correct / skip_total * 100, 2) if skip_total else 100.0
    passed = detection_acc >= 98.0 and preservation_acc == 100.0 and skip_acc == 100.0

    report = {
        "suite": "AI-01 Translation & PII/Entity Guard",
        "dataset": DATASET_PATH.name,
        "live": live,
        "total": total,
        "language_detection_accuracy_pct": detection_acc,
        "entity_and_pii_preservation_pct": preservation_acc,
        "same_language_skip_accuracy_pct": skip_acc,
        "thresholds": {"detection_pct": 98.0, "preservation_pct": 100.0},
        "passed": passed,
        "failures": failures,
    }
    if live_latencies_ms:
        samples = sorted(live_latencies_ms)
        report["live_calls"] = len(samples)
        report["live_p95_ms"] = round(samples[ceil(len(samples) * 0.95) - 1], 1)
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", help="Use the local Qwen server for translated cases.")
    args = parser.parse_args()
    report = asyncio.run(evaluate(live=args.live))
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
