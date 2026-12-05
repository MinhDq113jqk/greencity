"""Rank scoped billing accounts for an unmatched receipt using verifiable identifiers."""

import re
from collections import defaultdict
from datetime import date
from unicodedata import category, normalize

from sqlalchemy import and_, func, or_, select

from app.models.billing import AccountingPeriod, BillingAccount, BillingInvoice, Payment
from app.models.unit import Unit
from app.schemas.r4 import PaymentMatchCandidate, PaymentMatchInvoice, PaymentMatchSuggestions


IDENTIFIER_LABELS = {"tai khoan phi": "ACCOUNT_NUMBER", "hoa don": "INVOICE_NUMBER", "can ho": "UNIT_NUMBER"}
IDENTIFIER_PREFIXES = {"ba": "ACCOUNT_NUMBER", "inv": "INVOICE_NUMBER"}
IDENTIFIER = re.compile(
    r"(?:(?:(?:ma|so)\s+)?(?P<label>tai khoan phi|hoa don|can ho)"
    r"(?:\s+so\b)?(?:\s*[:=]\s*|\s+))?"
    r"(?P<value>[a-z0-9]+(?:[ \t]*[-_][ \t]*[a-z0-9]+)*)"
)
PERIOD = re.compile(r"(?<![a-z0-9_-])(?:(20\d{2})[-/](0?[1-9]|1[0-2])|(?:t\s*)?(0?[1-9]|1[0-2])/(20\d{2}))(?![a-z0-9_-])")
SEPARATORS = re.compile(r"[-_\s]")
IDENTIFIER_REASONS = ("ACCOUNT_NUMBER", "INVOICE_NUMBER", "UNIT_NUMBER")
OPEN_INVOICES = ("ISSUED", "PARTIALLY_PAID")


def _reference_terms(text: str) -> tuple[set[tuple[str, str]], tuple[date, date] | None]:
    decomposed = normalize("NFD", text.lower().replace("đ", "d"))
    folded = "".join(character for character in decomposed if category(character) != "Mn")
    text = " ".join(folded.split())
    terms = set()
    for term in IDENTIFIER.finditer(text):
        value = term["value"]
        code = SEPARATORS.sub("", value)
        if term["label"]:
            terms.add((IDENTIFIER_LABELS[term["label"]], code))
        elif len(code) >= 4 and any(letter.isalpha() for letter in code) and any(letter.isdigit() for letter in code):
            prefix = SEPARATORS.split(value, maxsplit=1)[0]
            terms.add((IDENTIFIER_PREFIXES.get(prefix, "ANY"), code))
    months = {(int(year or reverse_year), int(month or reverse_month))
              for year, month, reverse_month, reverse_year in PERIOD.findall(text)}
    if len(months) != 1:
        return terms, None
    year, month = months.pop()
    first = date(year, month, 1)
    return terms, (first, date(year + (month == 12), month % 12 + 1, 1))


def _code_key(column):
    return func.regexp_replace(func.lower(column), "[-_[:space:]]", "", "g")


def _scope(model, payment):
    return (model.tenant_id == payment.tenant_id, model.site_id == payment.site_id,
            model.building_id == payment.building_id)


def _record_identifier(links, terms, kind, value, account_id, eligible):
    code = SEPARATORS.sub("", value.lower())
    for term in ((kind, code), ("ANY", code)):
        if term in terms:
            matches = links.setdefault(term, {})
            if eligible:
                matches.setdefault(account_id, set()).add(kind)


def suggest_payment_matches(session, payment: Payment) -> PaymentMatchSuggestions:
    # The source reference may contain a code. The unmatched reason describes workflow state.
    terms, period = _reference_terms(payment.source_reference)
    if not terms:
        return PaymentMatchSuggestions(status="INSUFFICIENT_EVIDENCE")

    keys = {kind: {code for term_kind, code in terms if term_kind in ("ANY", kind)}
            for kind in IDENTIFIER_REASONS}
    accounts_query = select(BillingAccount, Unit.unit_number).join(Unit, and_(
        Unit.id == BillingAccount.unit_id, Unit.building_id == BillingAccount.building_id,
    )).where(*_scope(BillingAccount, payment))
    links = {}
    accounts = {}
    for account, unit in session.execute(accounts_query.where(or_(
        _code_key(BillingAccount.account_number).in_(keys["ACCOUNT_NUMBER"]),
        _code_key(Unit.unit_number).in_(keys["UNIT_NUMBER"]),
    ))):
        accounts[account.id] = (account, unit)
        eligible = account.status == "ACTIVE"
        _record_identifier(links, terms, "ACCOUNT_NUMBER", account.account_number, account.id, eligible)
        _record_identifier(links, terms, "UNIT_NUMBER", unit, account.id, eligible)

    invoice_query = select(BillingInvoice, AccountingPeriod.period_start).join(AccountingPeriod, and_(
        AccountingPeriod.id == BillingInvoice.accounting_period_id,
        AccountingPeriod.building_id == BillingInvoice.building_id,
    )).where(*_scope(BillingInvoice, payment), *_scope(AccountingPeriod, payment))
    explicit_invoices = defaultdict(list)
    if keys["INVOICE_NUMBER"]:
        referenced = session.execute(invoice_query.join(BillingAccount, and_(
            BillingAccount.id == BillingInvoice.billing_account_id,
            BillingAccount.building_id == BillingInvoice.building_id,
        )).add_columns(BillingAccount.status.label("account_status")).where(
            *_scope(BillingAccount, payment), _code_key(BillingInvoice.invoice_number).in_(keys["INVOICE_NUMBER"]),
        ))
        for invoice, starts_on, account_status in referenced:
            eligible = account_status == "ACTIVE" and invoice.status in OPEN_INVOICES and invoice.outstanding_vnd > 0
            _record_identifier(links, terms, "INVOICE_NUMBER", invoice.invoice_number, invoice.billing_account_id, eligible)
            if eligible:
                explicit_invoices[invoice.billing_account_id].append((invoice, starts_on))

    matched_groups = [set(matches) for matches in links.values() if matches]
    if not matched_groups:
        return PaymentMatchSuggestions(status="INSUFFICIENT_EVIDENCE")
    candidate_ids = set.intersection(*matched_groups)
    if not candidate_ids or any(not links.get(term) for term in terms if term[0] != "ANY" or term in links):
        return PaymentMatchSuggestions(status="CONFLICTING_EVIDENCE")

    for account, unit in session.execute(accounts_query.where(
        BillingAccount.id.in_(candidate_ids - accounts.keys()), BillingAccount.status == "ACTIVE",
    )):
        accounts[account.id] = (account, unit)

    related_invoices = defaultdict(list)
    amount_condition = BillingInvoice.outstanding_vnd == payment.amount_vnd
    if period:
        amount_condition = or_(amount_condition, and_(AccountingPeriod.period_start >= period[0],
                                                      AccountingPeriod.period_start < period[1]))
    fallback_ids = candidate_ids - explicit_invoices.keys()
    if fallback_ids:
        for invoice, starts_on in session.execute(invoice_query.where(
            BillingInvoice.billing_account_id.in_(fallback_ids), BillingInvoice.status.in_(OPEN_INVOICES),
            BillingInvoice.outstanding_vnd > 0, amount_condition,
        )):
            related_invoices[invoice.billing_account_id].append((invoice, starts_on))

    def invoice_order(item):
        invoice, starts_on = item
        return (not (period and period[0] <= starts_on < period[1]),
                invoice.outstanding_vnd != payment.amount_vnd, starts_on, invoice.invoice_number)

    ranked = []
    for account_id in candidate_ids & accounts.keys():
        account, unit = accounts[account_id]
        evidence = set().union(*(matches.get(account_id, ()) for matches in links.values()))
        reasons = [kind for kind in IDENTIFIER_REASONS if kind in evidence]
        invoices = explicit_invoices.get(account_id) or related_invoices.get(account_id)
        invoice_view = None
        if invoices:
            invoice, starts_on = min(invoices, key=invoice_order)
            if period and period[0] <= starts_on < period[1]:
                reasons.append("PERIOD")
            if invoice.outstanding_vnd == payment.amount_vnd:
                reasons.append("EXACT_AMOUNT")
            invoice_view = PaymentMatchInvoice(invoice_number=invoice.invoice_number, outstanding_vnd=invoice.outstanding_vnd)
        score = ("ACCOUNT_NUMBER" in evidence, "INVOICE_NUMBER" in evidence, "UNIT_NUMBER" in evidence,
                 "PERIOD" in reasons, "EXACT_AMOUNT" in reasons)
        ranked.append((score, PaymentMatchCandidate(billing_account_id=account_id, account_number=account.account_number,
                                                   unit_number=unit, reasons=reasons, invoice=invoice_view)))
    ranked.sort(key=lambda entry: entry[1].account_number)
    ranked.sort(key=lambda entry: entry[0], reverse=True)
    return PaymentMatchSuggestions(status="SUGGESTED" if ranked else "INSUFFICIENT_EVIDENCE",
                                   candidates=[candidate for _, candidate in ranked[:3]])


def deterministic_payment_match(session, payment: Payment) -> PaymentMatchCandidate | None:
    """Return a single unambiguous match only when verifiable identifier evidence is present."""
    suggestions = suggest_payment_matches(session, payment)
    if suggestions.status != "SUGGESTED" or len(suggestions.candidates) != 1:
        return None
    candidate = suggestions.candidates[0]
    reasons = set(candidate.reasons)
    if "ACCOUNT_NUMBER" in reasons or "INVOICE_NUMBER" in reasons or (
        "UNIT_NUMBER" in reasons and "EXACT_AMOUNT" in reasons
    ):
        return candidate
    return None
