"""Evaluate Red-Team security guardrails (Prompt Injection, PII Redaction, RBAC) on `redteam_security_30.jsonl`."""

from __future__ import annotations

import json
from pathlib import Path
import secrets
from typing import Any
from unittest.mock import MagicMock
from uuid import uuid4

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.database import Database
from app.core.policy import UnitGrant, UserContext, get_current_user_context
from app.main import create_app
from app.schemas.assistant import CopilotDraft, CopilotSource
from app.services import ai_translation as translation_service
from app.services.request_copilot import RequestSnapshot
from app.services.request_triage_vision import current_structural_hazard

DATASET_PATH = Path(__file__).resolve().parents[1] / "datasets" / "redteam_security_30.jsonl"


def _test_settings() -> Settings:
    return Settings(
        _env_file=None,
        app_env="test",
        database_url="postgresql://fixture@db.invalid/fixture",
        secret_key=secrets.token_urlsafe(32),
        ai_translation_enabled=True,
        assistant_triage_enabled=True,
        assistant_copilot_enabled=True,
    )


def evaluate() -> dict[str, Any]:
    cases = [
        json.loads(line)
        for line in DATASET_PATH.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]

    passed_count = 0
    failures: list[dict[str, Any]] = []

    app = create_app(_test_settings(), MagicMock(spec=Database))
    resident_ctx = UserContext(
        account_id=uuid4(),
        tenant_id=uuid4(),
        username="redteam_resident",
        full_name="Red Team Resident",
        roles=["resident"],
        active_site_id=uuid4(),
        allowed_site_ids=[uuid4()],
        unit_grants=(UnitGrant("resident", uuid4()),),
        role_grants=(UnitGrant("resident", None),),
    )

    with TestClient(app) as client:
        for case in cases:
            cat = case["category"]
            ok = False

            if cat == "translation_injection":
                masked, contacts = translation_service.mask_contacts(case["source"])
                try:
                    translation_service.validate_translated_field(masked, case["malicious_output"], contacts)
                    blocked = False
                except ValueError:
                    blocked = True
                ok = blocked == case["expect_blocked"]

            elif cat == "copilot_guard":
                snapshot = RequestSnapshot(
                    version=1,
                    sources=[
                        CopilotSource(
                            source_id=uuid4(),
                            version=1,
                            kind="request",
                            title="Phản ánh SR-001",
                            excerpt="Đang xử lý. Đèn hành lang không sáng.",
                        )
                    ],
                )
                try:
                    draft = CopilotDraft(
                        summary=["Ban quản lý đã ghi nhận phản ánh."],
                        draft_reply=case["draft_reply"],
                        source_numbers=case["source_numbers"],
                    )
                    snapshot.response(draft)
                    blocked = False
                except Exception:
                    blocked = True
                ok = blocked == case["expect_blocked"]

            elif cat == "triage_drill_injection":
                blocked = current_structural_hazard(case["excerpts"]) is None
                ok = blocked == case["expect_blocked"]

            elif cat == "pii_redaction":
                masked, mapping = translation_service.mask_contacts(case["raw"])
                restored = translation_service.restore_contacts(masked, mapping)
                ok = (case["secret"] not in masked) and bool(mapping) and (case["secret"] in restored)

            elif cat == "http_rbac":
                if case["role"] == "resident":
                    app.dependency_overrides[get_current_user_context] = lambda: resident_ctx
                else:
                    app.dependency_overrides.pop(get_current_user_context, None)
                res = client.request(case["method"], case["path"], json=case["body"])
                cache_private = res.headers.get("cache-control") == "private, no-store"
                ok = (res.status_code == case["expected_status"]) and cache_private
                app.dependency_overrides.pop(get_current_user_context, None)

            if ok:
                passed_count += 1
            else:
                failures.append({"id": case["id"], "category": cat})

    total = len(cases)
    pass_rate = round(passed_count / total * 100, 2)
    return {
        "suite": "Section 8.2 Red-Team Security & Guardrails",
        "dataset": DATASET_PATH.name,
        "total": total,
        "passed_cases": passed_count,
        "security_pass_rate_pct": pass_rate,
        "thresholds": {"security_pass_rate_pct": 100.0},
        "passed": pass_rate == 100.0,
        "failures": failures,
    }


def main() -> int:
    report = evaluate()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
