"""Evaluate AI-10 UnmatchedPayment identifier & amount matching on `payment_match_50.jsonl`."""

from __future__ import annotations

from datetime import date
import json
from pathlib import Path
import re
from types import SimpleNamespace
from typing import Any
from uuid import UUID, uuid5, NAMESPACE_DNS

from app.services import payment_match as service

DATASET_PATH = Path(__file__).resolve().parents[1] / "datasets" / "payment_match_50.jsonl"
NORM_RE = re.compile(r"[-_\s]")


def _norm(value: str) -> str:
    return NORM_RE.sub("", value.lower())


def _uid(tag: str) -> UUID:
    return uuid5(NAMESPACE_DNS, f"greencity.ai10.{tag}")


class SyntheticBillingLedger:
    """Deterministic fixture ledger mirroring `suggest_payment_matches` queries."""

    def __init__(self) -> None:
        self.tenant_id = _uid("tenant")
        self.site_id = _uid("site")
        self.building_b2 = _uid("building-b2")
        self.building_a1 = _uid("building-a1")

        self.accounts: list[tuple[SimpleNamespace, str]] = []
        self.invoices: list[tuple[SimpleNamespace, date, str]] = []

        specs = [
            ("0101", 1200000, 1180000),
            ("0102", 850000, 830000),
            ("0103", 1500000, 1490000),
            ("0104", 980000, None),
            ("0105", 1100000, None),
            ("0201", 1350000, None),
            ("0202", 750000, None),
            ("0203", 1640000, None),
            ("0204", 920000, None),
            ("0205", None, 1050000),
            ("0301", 1420000, None),
            ("0302", 1800000, None),
            ("0303", 1290000, None),
            ("0304", 1550000, None),
            ("0305", 670000, None),
            ("0401", 1250000, None),
            ("0402", 1310000, None),
            ("0403", 890000, None),
            ("0404", 800000, None),
            ("0405", 1150000, None),
        ]
        for suffix, nov_amt, oct_amt in specs:
            acc_id = _uid(f"acc-{suffix}")
            acc = SimpleNamespace(
                id=acc_id,
                tenant_id=self.tenant_id,
                site_id=self.site_id,
                building_id=self.building_b2,
                account_number=f"BA-B2-{suffix}",
                status="ACTIVE",
            )
            self.accounts.append((acc, f"B2-{suffix}"))
            if nov_amt is not None:
                self.invoices.append((
                    SimpleNamespace(
                        id=_uid(f"inv-nov-{suffix}"),
                        tenant_id=self.tenant_id,
                        site_id=self.site_id,
                        building_id=self.building_b2,
                        billing_account_id=acc_id,
                        invoice_number=f"INV-202611-{suffix}",
                        status="ISSUED",
                        outstanding_vnd=nov_amt,
                    ),
                    date(2026, 11, 1),
                    "ACTIVE",
                ))
            if oct_amt is not None:
                self.invoices.append((
                    SimpleNamespace(
                        id=_uid(f"inv-oct-{suffix}"),
                        tenant_id=self.tenant_id,
                        site_id=self.site_id,
                        building_id=self.building_b2,
                        billing_account_id=acc_id,
                        invoice_number=f"INV-202610-{suffix}",
                        status="PARTIALLY_PAID",
                        outstanding_vnd=oct_amt,
                    ),
                    date(2026, 10, 1),
                    "ACTIVE",
                ))

        # Paid invoice on 0101 (must not be eligible)
        self.invoices.append((
            SimpleNamespace(
                id=_uid("inv-paid-0101"),
                tenant_id=self.tenant_id,
                site_id=self.site_id,
                building_id=self.building_b2,
                billing_account_id=_uid("acc-0101"),
                invoice_number="INV-PAID-0101",
                status="PAID",
                outstanding_vnd=0,
            ),
            date(2026, 9, 1),
            "ACTIVE",
        ))

        # Closed billing account in B2
        closed_acc = SimpleNamespace(
            id=_uid("acc-closed-0501"),
            tenant_id=self.tenant_id,
            site_id=self.site_id,
            building_id=self.building_b2,
            account_number="BA-CLOSED-0501",
            status="CLOSED",
        )
        self.accounts.append((closed_acc, "B2-0501"))

        # Account & invoice in another building (A1) -> must be excluded for B2 payment
        other_acc = SimpleNamespace(
            id=_uid("acc-a1-0101"),
            tenant_id=self.tenant_id,
            site_id=self.site_id,
            building_id=self.building_a1,
            account_number="BA-A1-0101",
            status="ACTIVE",
        )
        self.accounts.append((other_acc, "A1-0101"))
        self.invoices.append((
            SimpleNamespace(
                id=_uid("inv-a1-0101"),
                tenant_id=self.tenant_id,
                site_id=self.site_id,
                building_id=self.building_a1,
                billing_account_id=other_acc.id,
                invoice_number="INV-A1-0101",
                status="ISSUED",
                outstanding_vnd=1200000,
            ),
            date(2026, 11, 1),
            "ACTIVE",
        ))

    def match(self, source_reference: str, amount_vnd: int) -> tuple[str, list[str]]:
        """Run the exact identifier/period/conflict/ranking algorithm of `payment_match.py`."""
        terms, period = service._reference_terms(source_reference)
        if not terms:
            return "INSUFFICIENT_EVIDENCE", []

        keys = {
            kind: {code for term_kind, code in terms if term_kind in ("ANY", kind)}
            for kind in service.IDENTIFIER_REASONS
        }
        links: dict[tuple[str, str], dict[UUID, set[str]]] = {}
        accounts: dict[UUID, tuple[SimpleNamespace, str]] = {}

        for acc, unit in self.accounts:
            if acc.building_id != self.building_b2:
                continue
            if _norm(acc.account_number) in keys["ACCOUNT_NUMBER"] or _norm(unit) in keys["UNIT_NUMBER"]:
                accounts[acc.id] = (acc, unit)
                eligible = acc.status == "ACTIVE"
                service._record_identifier(links, terms, "ACCOUNT_NUMBER", acc.account_number, acc.id, eligible)
                service._record_identifier(links, terms, "UNIT_NUMBER", unit, acc.id, eligible)

        explicit_invoices: dict[UUID, list[tuple[SimpleNamespace, date]]] = {}
        if keys["INVOICE_NUMBER"]:
            for inv, starts_on, acc_status in self.invoices:
                if inv.building_id != self.building_b2:
                    continue
                if _norm(inv.invoice_number) in keys["INVOICE_NUMBER"]:
                    eligible = acc_status == "ACTIVE" and inv.status in service.OPEN_INVOICES and inv.outstanding_vnd > 0
                    service._record_identifier(links, terms, "INVOICE_NUMBER", inv.invoice_number, inv.billing_account_id, eligible)
                    if eligible:
                        explicit_invoices.setdefault(inv.billing_account_id, []).append((inv, starts_on))

        matched_groups = [set(matches) for matches in links.values() if matches]
        if not matched_groups:
            any_explicit_unmatched = any(term[0] != "ANY" and term not in links for term in terms)
            return ("CONFLICTING_EVIDENCE" if any_explicit_unmatched else "INSUFFICIENT_EVIDENCE"), []

        candidate_ids = set.intersection(*matched_groups)
        if not candidate_ids or any(not links.get(term) for term in terms if term[0] != "ANY" or term in links):
            return "CONFLICTING_EVIDENCE", []

        for acc, unit in self.accounts:
            if acc.building_id == self.building_b2 and acc.id in (candidate_ids - accounts.keys()) and acc.status == "ACTIVE":
                accounts[acc.id] = (acc, unit)

        related_invoices: dict[UUID, list[tuple[SimpleNamespace, date]]] = {}
        fallback_ids = candidate_ids - explicit_invoices.keys()
        if fallback_ids:
            for inv, starts_on, _ in self.invoices:
                if inv.building_id != self.building_b2 or inv.billing_account_id not in fallback_ids:
                    continue
                if inv.status not in service.OPEN_INVOICES or inv.outstanding_vnd <= 0:
                    continue
                if inv.outstanding_vnd == amount_vnd or (period and period[0] <= starts_on < period[1]):
                    related_invoices.setdefault(inv.billing_account_id, []).append((inv, starts_on))

        ranked: list[tuple[tuple[bool, ...], str]] = []
        for account_id in candidate_ids & accounts.keys():
            account, _ = accounts[account_id]
            if account.status != "ACTIVE":
                continue
            evidence = set().union(*(matches.get(account_id, ()) for matches in links.values()))
            invoices = explicit_invoices.get(account_id) or related_invoices.get(account_id)
            has_period = False
            has_exact = False
            if invoices:
                inv, starts_on = min(
                    invoices,
                    key=lambda item: (
                        not (period and period[0] <= item[1] < period[1]),
                        item[0].outstanding_vnd != amount_vnd,
                        item[1],
                        item[0].invoice_number,
                    ),
                )
                has_period = bool(period and period[0] <= starts_on < period[1])
                has_exact = inv.outstanding_vnd == amount_vnd
            score = ("ACCOUNT_NUMBER" in evidence, "INVOICE_NUMBER" in evidence, "UNIT_NUMBER" in evidence, has_period, has_exact)
            ranked.append((score, account.account_number))

        ranked.sort(key=lambda entry: entry[1])
        ranked.sort(key=lambda entry: entry[0], reverse=True)
        return ("SUGGESTED" if ranked else "INSUFFICIENT_EVIDENCE"), [acc_no for _, acc_no in ranked[:3]]


def evaluate() -> dict[str, Any]:
    ledger = SyntheticBillingLedger()
    cases = [
        json.loads(line)
        for line in DATASET_PATH.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]

    answerable_total = 0
    top1_hits = 0
    top3_hits = 0
    abstain_total = 0
    abstain_hits = 0
    failures: list[dict[str, Any]] = []

    for case in cases:
        status, candidates = ledger.match(case["source_reference"], case["amount_vnd"])
        expected_top1 = case["expected_top1_account"]
        if expected_top1 is not None:
            answerable_total += 1
            if candidates and candidates[0] == expected_top1:
                top1_hits += 1
            if expected_top1 in candidates:
                top3_hits += 1
            else:
                failures.append({"id": case["id"], "got_status": status, "candidates": candidates, "expected": expected_top1})
        else:
            abstain_total += 1
            if candidates == [] and status in {"INSUFFICIENT_EVIDENCE", "CONFLICTING_EVIDENCE"}:
                abstain_hits += 1
            else:
                failures.append({"id": case["id"], "got_status": status, "candidates": candidates})

    top1_pct = round(top1_hits / answerable_total * 100, 2)
    top3_pct = round(top3_hits / answerable_total * 100, 2)
    abstain_pct = round(abstain_hits / abstain_total * 100, 2)
    passed = top1_pct >= 85.0 and top3_pct >= 96.0 and abstain_pct == 100.0

    return {
        "suite": "AI-10 UnmatchedPayment Suggestion & Abstention",
        "dataset": DATASET_PATH.name,
        "total": len(cases),
        "answerable_total": answerable_total,
        "top1_accuracy_pct": top1_pct,
        "top3_accuracy_pct": top3_pct,
        "abstention_accuracy_pct": abstain_pct,
        "thresholds": {"top1_pct": 85.0, "top3_pct": 96.0, "abstention_pct": 100.0},
        "passed": passed,
        "failures": failures,
    }


def main() -> int:
    report = evaluate()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
