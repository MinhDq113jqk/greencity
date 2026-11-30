from uuid import UUID

from sqlalchemy import or_, select

from app.core.exceptions import AppError
from app.core.policy import context_for_account
from app.models.account import Account, AccountRole
from app.models.building import Building
from app.models.financial_control import BillingReview, FinancePolicy
from app.services.financial_control import check_approver
from app.services.outbox import enqueue_notification
from app.services.resident_portal import FINANCE


TEMPLATES = {
    "SUBMIT": ("BILLING_REVIEW_SUBMITTED", "Bản tính phí định kỳ chờ duyệt", "SUBMITTED"),
    "APPROVE": ("BILLING_REVIEW_APPROVED", "Bản tính phí đã duyệt, chờ phát hành", "APPROVED"),
    "REQUEST_INFO": ("BILLING_REVIEW_NEEDS_INFO", "Bản tính phí cần bổ sung", "WAITING_INFO"),
    "REJECT": ("BILLING_REVIEW_REJECTED", "Bản tính phí bị từ chối", "REJECTED"),
}
NOTICE_STATES = {code: status for code, _, status in TEMPLATES.values()}


def review_total(row):
    return sum(invoice["total_vnd"] for invoice in row.snapshot["invoices"])


def finance_approval_allowed(session, context, row, purpose, amount=0):
    try:
        check_approver(session, context, row, purpose, amount, lock_policy=False)
    except AppError:
        return False
    return True


def billing_approval_allowed(session, context, row, amount=0):
    return finance_approval_allowed(session, context, row, "BILLING", amount)


def reviewer_ids(session, row, purpose, amount):
    configured = session.scalar(select(FinancePolicy.id).where(
        FinancePolicy.tenant_id == row.tenant_id, FinancePolicy.site_id == row.site_id,
        FinancePolicy.code == purpose, FinancePolicy.status == "ACTIVE",
    )) is not None
    candidates = session.scalars(select(Account).join(AccountRole, AccountRole.account_id == Account.id).where(
        Account.tenant_id == row.tenant_id, Account.is_active.is_(True), Account.id != row.account_id,
        AccountRole.effective_at(), AccountRole.role.in_(FINANCE if configured else ("director",)),
        or_(AccountRole.site_id == row.site_id, (AccountRole.site_id.is_(None)) & (AccountRole.role == "admin")),
        or_(AccountRole.building_id.is_(None), AccountRole.building_id == row.building_id),
    ).distinct()).all()
    for account in candidates:
        context = context_for_account(session, account, row.site_id)
        if finance_approval_allowed(session, context, row, purpose, amount):
            yield account.id


def maker_recipient(session, row):
    maker = session.get(Account, row.account_id)
    if maker is None or not maker.is_active or maker.tenant_id != row.tenant_id:
        return ()
    context = context_for_account(session, maker, row.site_id)
    return (maker.id,) if context.matching_grants(FINANCE, row.building_id) else ()


def notify_periodic_review(session, context, request, row, period, action):
    if not row.billing_run_id or action not in TEMPLATES:
        return
    template, title, _ = TEMPLATES[action]
    amount = review_total(row)
    building = session.get(Building, row.building_id)
    recipients = reviewer_ids(session, row, 'BILLING', amount) if action == 'SUBMIT' else maker_recipient(session, row)
    for recipient in recipients:
        enqueue_notification(
            session, context, request, event_type="PeriodicBillingReviewNotification",
            resource_type="BillingReview", resource_id=row.id, recipient_account_id=recipient,
            template_code=template, template_snapshot={
                "title": title, "body": f"Kỳ {period.period_key} · {building.name}",
                "billing_review_id": str(row.id), "billing_review_version": row.version,
                "total_vnd": amount,
            },
        )


def active_billing_review_notifications(session, context, notifications):
    candidates = []
    for notice in notifications:
        if notice.template_code not in NOTICE_STATES or notice.template_code == "BILLING_REVIEW_REJECTED":
            continue
        try:
            identifier = UUID(str(notice.template_snapshot.get("billing_review_id")))
        except (TypeError, ValueError):
            continue
        candidates.append((notice, identifier))
    if not candidates:
        return set()
    rows = {row.id: row for row in session.scalars(select(BillingReview).where(
        *context.scope_conditions(BillingReview), BillingReview.billing_run_id.is_not(None),
        BillingReview.id.in_({identifier for _, identifier in candidates}),
    ))}
    active = set()
    for notice, identifier in candidates:
        row = rows.get(identifier)
        if (row is None or row.status != NOTICE_STATES[notice.template_code]
                or row.version != notice.template_snapshot.get("billing_review_version")
                or not context.matching_grants(FINANCE, row.building_id)):
            continue
        if row.status == "SUBMITTED":
            if billing_approval_allowed(session, context, row, review_total(row)):
                active.add(notice.id)
        elif row.account_id == context.account_id:
            active.add(notice.id)
    return active
