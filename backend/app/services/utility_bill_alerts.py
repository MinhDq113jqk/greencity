"""Compare issued electricity and water charges at the close of an accounting period."""

from collections import defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from statistics import median
from uuid import UUID

from sqlalchemy import String, cast, or_, select

from app.core.policy import context_for_account
from app.models.account import Account, AccountRole
from app.models.billing import AccountingPeriod, BillingInvoice, BillingInvoiceItem
from app.models.resident_portal import PortalFeePosting, PortalFeeSource
from app.models.unit import Unit
from app.models.utility_bill_alert import UtilityBillAlert, UtilityBillAlertSetting
from app.schemas.utility_bill_alert import UtilityBillAlertPolicy
from app.services.outbox import enqueue_notification
from app.services.resident_portal import FINANCE


UTILITY_ALERT_NOTICE = "UTILITY_BILL_INCREASE"
MIN_HISTORY = 3
MAX_HISTORY = 6
COMMODITIES = {"ELECTRICITY": "tiền điện", "WATER": "tiền nước"}
FINAL_PERIOD_STATES = ("CLOSED", "LOCKED")


def setting_for(session, context, building_id):
    return session.scalar(select(UtilityBillAlertSetting).where(
        *context.scope_conditions(UtilityBillAlertSetting), UtilityBillAlertSetting.building_id == building_id,
    ))


def active_alert_conditions():
    return (
        UtilityBillAlert.snapshot["withdrawn"].as_boolean().is_not(True),
        UtilityBillAlert.period_id.in_(select(AccountingPeriod.id).where(
            AccountingPeriod.status.in_(FINAL_PERIOD_STATES))),
    )


def _period_days(period):
    return (period.period_end - period.period_start).days + 1


def _recent_periods(session, period):
    days = AccountingPeriod.period_end - AccountingPeriod.period_start + 1
    current_days = _period_days(period)
    candidates = session.scalars(select(AccountingPeriod).where(
        AccountingPeriod.tenant_id == period.tenant_id, AccountingPeriod.site_id == period.site_id,
        AccountingPeriod.building_id == period.building_id, AccountingPeriod.period_end < period.period_start,
        AccountingPeriod.status.in_(FINAL_PERIOD_STATES),
        days * 5 >= current_days * 4, days * 5 <= current_days * 6,
    ).order_by(AccountingPeriod.period_end.desc(), AccountingPeriod.id))
    history = []
    boundary = period.period_start
    for candidate in candidates:
        if candidate.period_end < boundary:
            history.append(candidate)
            boundary = candidate.period_start
            if len(history) == MAX_HISTORY:
                break
    return history


def _posted_meter_charges(session, period, period_ids):
    source, posting, invoice, item = PortalFeeSource, PortalFeePosting, BillingInvoice, BillingInvoiceItem
    snapshot = item.calculation_snapshot
    # A posting identifies the issued invoice. Its linked meter line supplies
    # the frozen amount and inputs, even if the source is later corrected.
    query = (
        select(posting.period_id, source.unit_id, Unit.unit_number, invoice.id, invoice.invoice_number,
               item.amount_vnd, snapshot)
        .select_from(posting)
        .join(source, source.id == posting.fee_source_id)
        .join(invoice, (invoice.id == posting.invoice_id) & (invoice.accounting_period_id == posting.period_id)
              & (invoice.tenant_id == source.tenant_id) & (invoice.site_id == source.site_id)
              & (invoice.building_id == source.building_id))
        .join(Unit, (Unit.id == source.unit_id) & (Unit.building_id == source.building_id))
        .join(item, (item.billing_invoice_id == invoice.id) & (item.tenant_id == invoice.tenant_id)
              & (item.site_id == invoice.site_id) & (item.building_id == invoice.building_id)
              & (snapshot["reading_id"].as_string() == cast(source.source_id, String)))
        .where(posting.period_id.in_(period_ids), source.tenant_id == period.tenant_id,
               source.site_id == period.site_id, source.building_id == period.building_id,
               source.source_kind == "METER", snapshot["method"].as_string() == "METER",
               invoice.issued_on.is_not(None), invoice.status.in_(("ISSUED", "PARTIALLY_PAID", "PAID")))
        .order_by(invoice.invoice_number)
    )
    grouped = defaultdict(list)
    for row in session.execute(query):
        commodity = row.calculation_snapshot.get("commodity")
        if commodity in COMMODITIES:
            grouped[(row.unit_id, commodity, row.period_id)].append(row)
    return grouped


def _charge_signature(rows):
    try:
        meters = frozenset(UUID(row.calculation_snapshot["meter_id"]) for row in rows)
        rates = {Decimal(str(row.calculation_snapshot["unit_rate_vnd"])) for row in rows}
        factors = {Decimal(str(row.calculation_snapshot["benefit_factor"])) for row in rows}
        quantities = [Decimal(str(row.calculation_snapshot["consumption"])) for row in rows]
        if len(rates) == len(factors) == 1 and all(value.is_finite() and value >= 0
                                                   for value in (*rates, *factors, *quantities)):
            return meters, next(iter(rates)), next(iter(factors)), sum(quantities)
    except (InvalidOperation, KeyError, TypeError, ValueError, AttributeError):
        pass
    return None


def _meter_coverage(rows):
    """An eligible bill has contiguous intervals covering the same dates for all meters."""
    windows = defaultdict(list)
    try:
        for row in rows:
            snapshot = row.calculation_snapshot
            start = date.fromisoformat(snapshot["starts_on"])
            end = date.fromisoformat(snapshot["ends_on"])
            if start >= end:
                return None
            windows[UUID(snapshot["meter_id"])].append((start, end))
    except (KeyError, TypeError, ValueError, AttributeError):
        return None

    spans = set()
    for intervals in windows.values():
        intervals.sort()
        if any(previous_end != next_start for (_, previous_end), (next_start, _) in zip(intervals, intervals[1:])):
            return None
        spans.add((intervals[0][0], intervals[-1][1]))
    if len(spans) != 1:
        return None
    start, end = spans.pop()
    return (end - start).days, len(windows)


def _drivers(current_rows, prior_rows, current_days):
    current = _charge_signature(current_rows)
    prior = [(_charge_signature(rows), days) for rows, days in prior_rows]
    if current is None or any(signature is None for signature, _ in prior):
        return {"driver": "UNDETERMINED"}
    meters, rate, factor, quantity = current
    if any(signature[0] != meters or signature[2] != factor for signature, _ in prior):
        return {"driver": "UNDETERMINED"}
    reference_rates = {signature[1] for signature, _ in prior}
    if len(reference_rates) != 1:
        return {"driver": "UNDETERMINED"}
    reference_rate = next(iter(reference_rates))
    reference_quantity = median(signature[3] * current_days / days for signature, days in prior)
    drivers = (quantity > reference_quantity, rate > reference_rate)
    return {
        "driver": {(True, False): "CONSUMPTION", (False, True): "RATE", (True, True): "BOTH"}.get(drivers, "UNDETERMINED"),
        "quantity": str(quantity), "reference_quantity": str(reference_quantity.quantize(Decimal("0.0001"))),
        "unit_rate_vnd": str(rate), "reference_unit_rate_vnd": str(reference_rate),
    }


def _recipients(session, period, roles):
    candidates = session.scalars(select(Account).join(AccountRole, AccountRole.account_id == Account.id).where(
        Account.tenant_id == period.tenant_id, Account.is_active.is_(True),
        AccountRole.role.in_(roles), AccountRole.effective_at(),
        or_(AccountRole.site_id == period.site_id,
            (AccountRole.site_id.is_(None)) & (AccountRole.role == "admin")),
        or_(AccountRole.building_id.is_(None), AccountRole.building_id == period.building_id),
    ).distinct())
    return [account.id for account in candidates if context_for_account(
        session, account, period.site_id,
    ).matching_grants(frozenset(roles), period.building_id)]


def evaluate_closed_period(session, context, request, period, *, voided_invoice_id=None):
    setting = setting_for(session, context, period.building_id)
    if setting is None:
        return
    policy = UtilityBillAlertPolicy.model_validate(setting.policy)
    existing = {(alert.unit_id, alert.commodity): alert for alert in session.scalars(select(UtilityBillAlert).where(
        *context.scope_conditions(UtilityBillAlert), UtilityBillAlert.period_id == period.id,
    ))}
    if voided_invoice_id is not None:
        existing = {key: alert for key, alert in existing.items() if not alert.snapshot.get("withdrawn")
                    and any(invoice["id"] == str(voided_invoice_id) for invoice in alert.snapshot["invoices"])}
        if not existing:
            return
    history = _recent_periods(session, period) if policy.enabled else []
    charges = (_posted_meter_charges(session, period, [period.id, *(row.id for row in history)])
               if len(history) >= MIN_HISTORY else {})
    recipients = None
    for (unit_id, commodity, period_id), rows in charges.items():
        key = (unit_id, commodity)
        if period_id != period.id or (voided_invoice_id is not None and key not in existing):
            continue
        coverage = _meter_coverage(rows)
        if coverage is None:
            continue
        current_days, meter_count = coverage
        comparable = []
        for prior in history:
            past = charges.get((unit_id, commodity, prior.id), [])
            span = _meter_coverage(past)
            if span is not None:
                past_days, past_meter_count = span
                if past_meter_count == meter_count and current_days * 4 <= past_days * 5 <= current_days * 6:
                    comparable.append((past, past_days))
        if len(comparable) < MIN_HISTORY:
            continue
        current_amount = sum(row.amount_vnd for row in rows)
        normalized = [Decimal(sum(row.amount_vnd for row in past)) * current_days / days for past, days in comparable]
        reference = int(median(normalized).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        increase = current_amount - reference
        threshold = policy.water if commodity == "WATER" else policy.electricity
        if increase < threshold.increase_vnd or increase * 100 < reference * threshold.increase_percent:
            continue
        percent = str((Decimal(increase) * 100 / reference).quantize(Decimal("0.1"))) if reference else None
        invoices = {str(row.id): {"id": str(row.id), "number": row.invoice_number} for row in rows}
        snapshot = {
            "period_key": period.period_key, "unit_number": rows[0].unit_number,
            "amount_vnd": current_amount, "reference_vnd": reference, "increase_vnd": increase,
            "increase_percent": percent, "compared_periods": len(comparable),
            "threshold": threshold.model_dump(), "setting_version": setting.version,
            "invoices": list(invoices.values()),
            **_drivers(rows, comparable, current_days),
        }
        previous = existing.pop(key, None)
        if previous is not None:
            if previous.snapshot != snapshot:
                previous.snapshot = snapshot
                previous.version += 1
            continue
        alert = UtilityBillAlert(
            tenant_id=period.tenant_id, site_id=period.site_id, building_id=period.building_id,
            unit_id=unit_id, account_id=context.account_id, period_id=period.id, commodity=commodity, snapshot=snapshot,
        )
        session.add(alert)
        session.flush()
        if recipients is None:
            recipients = _recipients(session, period, policy.recipient_roles)
        for recipient in recipients:
            enqueue_notification(
                session, context, request, event_type="UtilityBillIncrease",
                resource_type="UtilityBillAlert", resource_id=alert.id, recipient_account_id=recipient,
                template_code=UTILITY_ALERT_NOTICE, template_snapshot={
                    "title": "Cảnh báo tiền điện, nước", "body": "Có khoản tiền điện hoặc nước cần đối chiếu.",
                    "utility_bill_alert_id": str(alert.id),
                },
            )
    for stale in existing.values():
        if not stale.snapshot.get("withdrawn"):
            stale.snapshot = {**stale.snapshot, "withdrawn": True}
            stale.version += 1


def visible_utility_notices(session, context, notices):
    """Load scoped details for the staff inbox, keeping amounts out of the delivery payload."""
    identifiers = {}
    for notice in notices:
        if notice.template_code == UTILITY_ALERT_NOTICE:
            try:
                identifiers[notice.id] = UUID(str(notice.template_snapshot.get("utility_bill_alert_id")))
            except ValueError:
                continue
    if not identifiers:
        return {}
    alerts = {alert.id: alert for alert in session.scalars(select(UtilityBillAlert).where(
        *context.scope_conditions(UtilityBillAlert),
        UtilityBillAlert.id.in_(set(identifiers.values())),
        *active_alert_conditions(),
    )) if context.matching_grants(frozenset(FINANCE), alert.building_id)}
    return {
        notice_id: {
            "body": f"Căn hộ {alert.snapshot['unit_number']} · Kỳ {alert.snapshot['period_key']} · {COMMODITIES[alert.commodity]}",
            **{key: alert.snapshot[key] for key in ("amount_vnd", "reference_vnd", "increase_vnd")},
        }
        for notice_id, alert_id in identifiers.items() if (alert := alerts.get(alert_id)) is not None
    }
