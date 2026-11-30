from uuid import UUID

from sqlalchemy import select

from app.models.billing import BillingInvoice, Payment
from app.models.financial_control import FinanceCommand
from app.services.billing_review_inbox import finance_approval_allowed, maker_recipient, reviewer_ids
from app.services.outbox import enqueue_notification
from app.services.resident_portal import FINANCE


DEBT_TEMPLATES = {
    'SUBMIT': ('DEBT_REDUCTION_SUBMITTED', 'Đề nghị giảm công nợ chờ duyệt', 'SUBMITTED'),
    'APPROVE': ('DEBT_REDUCTION_APPROVED', 'Đề nghị giảm công nợ đã duyệt', 'APPROVED'),
    'REQUEST_INFO': ('DEBT_REDUCTION_NEEDS_INFO', 'Đề nghị giảm công nợ cần bổ sung', 'WAITING_INFO'),
    'REJECT': ('DEBT_REDUCTION_REJECTED', 'Đề nghị giảm công nợ bị từ chối', 'REJECTED'),
}
REFUND_TEMPLATES = {
    'SUBMIT': ('RECEIPT_REFUND_SUBMITTED', 'Đề nghị hoàn tiền chờ duyệt', 'SUBMITTED'),
    'APPROVE': ('RECEIPT_REFUND_APPROVED', 'Đề nghị hoàn tiền đã duyệt', 'APPROVED'),
    'REQUEST_INFO': ('RECEIPT_REFUND_NEEDS_INFO', 'Đề nghị hoàn tiền cần bổ sung', 'WAITING_INFO'),
    'REJECT': ('RECEIPT_REFUND_REJECTED', 'Đề nghị hoàn tiền bị từ chối', 'REJECTED'),
}
WORK_STATES = {code: state for code, _, state in (*DEBT_TEMPLATES.values(), *REFUND_TEMPLATES.values()) if state != 'REJECTED'}


def notice_templates(row):
    if row.kind == 'PAYMENT_REFUND':
        return REFUND_TEMPLATES, 'receipt_refund_id'
    if row.kind == 'CREDIT' and row.data.get('debt_reduction'):
        return DEBT_TEMPLATES, 'debt_reduction_id'
    return {}, None


def notify_finance_command(session, context, request, row, period, action):
    templates, field = notice_templates(row)
    if action not in templates:
        return
    code, title, _ = templates[action]
    recipients = reviewer_ids(session, row, row.kind, row.amount_vnd) if action == 'SUBMIT' else maker_recipient(session, row)
    if row.kind == 'PAYMENT_REFUND':
        source = f"Biên lai {session.get(Payment, row.target_id).receipt_number}"
        event_type = 'ReceiptRefundNotification'
    else:
        source = f"Hóa đơn {session.get(BillingInvoice, row.target_id).invoice_number}"
        event_type = 'DebtReductionNotification'
    for recipient in recipients:
        enqueue_notification(session, context, request, event_type=event_type,
            resource_type='FinanceCommand', resource_id=row.id, recipient_account_id=recipient,
            template_code=code, template_snapshot={
                'title': title, 'body': f'{source} · Kỳ ghi nhận {period.period_key}',
                field: str(row.id), 'version': row.version, 'amount_vnd': row.amount_vnd,
            })


def active_finance_command_notifications(session, context, notifications):
    candidates = []
    for notice in notifications:
        if notice.template_code not in WORK_STATES:
            continue
        try:
            field = 'receipt_refund_id' if notice.template_code.startswith('RECEIPT_REFUND_') else 'debt_reduction_id'
            candidates.append((notice, UUID(str(notice.template_snapshot.get(field)))))
        except (TypeError, ValueError):
            continue
    if not candidates:
        return set()
    rows = {row.id: row for row in session.scalars(select(FinanceCommand).where(
        *context.scope_conditions(FinanceCommand), FinanceCommand.kind.in_(('CREDIT', 'PAYMENT_REFUND')),
        FinanceCommand.id.in_({identifier for _, identifier in candidates}),
    ))}
    active = set()
    for notice, identifier in candidates:
        row = rows.get(identifier)
        if (row is None or notice.template_code not in {code for code, _, _ in notice_templates(row)[0].values()}
                or row.status != WORK_STATES[notice.template_code]
                or row.version != notice.template_snapshot.get('version')
                or not context.matching_grants(FINANCE, row.building_id)):
            continue
        if row.status == 'SUBMITTED':
            if finance_approval_allowed(session, context, row, row.kind, row.amount_vnd):
                active.add(notice.id)
        elif row.account_id == context.account_id:
            active.add(notice.id)
    return active
