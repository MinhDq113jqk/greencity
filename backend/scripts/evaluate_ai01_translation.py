"""Evaluate AI-01 language detection, PII masking, and optional live local translation."""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
import sys
import time

import httpx

from app.services import ai_translation as service
from app.services.local_assistant_client import LocalAssistantClient, LocalAssistantError

CASES_FILE = Path(__file__).with_name("ai01_translation_cases.json")


async def run_eval(*, live: bool) -> int:
    cases = json.loads(CASES_FILE.read_text(encoding="utf-8"))
    passed = 0
    latencies_ms: list[float] = []

    async with httpx.AsyncClient(trust_env=False) as http:
        provider = LocalAssistantClient(http) if live else None
        for case in cases:
            text = case["source_text"]
            target = case["target_language"]
            masked, contacts = service.mask_contacts(text)
            detected, confident = service.detect_language(masked)

            ok = detected == case["expected_detected_language"]
            for secret in contacts.values():
                if secret in masked:
                    ok = False

            skipped = not service.has_translatable_letters(text) or (confident and detected == target)
            ok = ok and skipped != case["expect_translated"]
            error = None
            if provider is not None and not skipped:
                started = time.perf_counter()
                try:
                    _, fields = await service.translate_masked_fields(
                        provider, [("text", masked, contacts)], target, f"eval-{case['id']}",
                    )
                    restored = service.restore_contacts(fields["text"], contacts)
                    ok = ok and restored.strip() != text.strip() and all(
                        token.casefold() in restored.casefold() for token in case["must_preserve"]
                    )
                except (LocalAssistantError, ValueError) as exc:
                    ok = False
                    error = type(exc).__name__
                finally:
                    latencies_ms.append((time.perf_counter() - started) * 1000)

            status = "PASS" if ok else "FAIL"
            detail = f", error={error}" if error else ""
            print(f"[{status}] {case['id']} (detected={detected}, confident={confident}{detail})")
            if ok:
                passed += 1

    summary = {"total": len(cases), "passed": passed, "live": live}
    if latencies_ms:
        ordered = sorted(latencies_ms)
        p95_idx = min(len(ordered) - 1, int(len(ordered) * 0.95))
        summary["p50_ms"] = round(ordered[len(ordered) // 2], 1)
        summary["p95_ms"] = round(ordered[p95_idx], 1)
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if passed == len(cases) else 1


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", help="Run live translation calls against local llama-server (9931)")
    args = parser.parse_args()
    return asyncio.run(run_eval(live=args.live))


if __name__ == "__main__":
    sys.exit(main())
