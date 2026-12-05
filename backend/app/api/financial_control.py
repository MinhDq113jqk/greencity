"""Controlled financial proposals, draft billing and receivable follow-up."""
from datetime import date
from uuid import UUID
from fastapi import APIRouter, Depends, Header, Query, Request, Response
from sqlalchemy import cast, func, or_, select
from sqlalchemy.dialects.postgresql import JSONB
from pydantic import ValidationError
from app.core.exceptions import AppError
from app.core.policy import UserContext, context_for_account, get_current_user_context, scope_not_found
from app.models.account import Account
from app.models.billing import (AccountingPeriod, ArLedgerEntry, BillingAccount, BillingInvoice, BillingInvoiceItem,
    OverpaymentCredit, Payment, PaymentAllocation)
from app.models.building import Building
from app.models.financial_control import BillingReview, CreditUseAllocation, FinanceCommand, ArCase, FinanceEvent, FinancePolicy, ApprovalDelegation
from app.models.unit import Unit
from app.schemas.financial_control import ArBatchReminderInput, ArBucket, CommandInput, FinanceProposalUpdate, ArInput, PolicyInput, DelegationInput
from app.schemas.resident_portal import PortalAction
from app.services.r2 import require_version, utc_now
from app.services.resident_portal import FINANCE, command, resident, scope_values, scoped, staff_conditions, unit_for, view, visible_conditions
from app.services.invoice_export import confirmed_invoice_amount, invoice_download_available
from app.services.issued_invoices import electronic_invoice_available
from app.services.portal_finance import business_date
from app.services.financial_control import (check_approver, command_snapshot, digest, event, execute_command,
    financial_record, guard_payment_decisions, issue_review, recalculate_review, decision_amount)
from app.services.billing_review_inbox import billing_approval_allowed, finance_approval_allowed, notify_periodic_review, review_total
from app.services.finance_command_inbox import notify_finance_command

router=APIRouter(prefix='/portal/finance',tags=['Financial decisions'])
ACTIVE_ALLOCATION_STATES = ('DRAFT', 'SUBMITTED', 'WAITING_INFO', 'APPROVED')
ACTIVE_REFUND_STATES = (*ACTIVE_ALLOCATION_STATES, 'RECONCILIATION')


def approved_actor(session,row):
    account=session.get(Account,row.approved_by_id)
    if account is None or not account.is_active:raise AppError('ERR-APPROVER-INACTIVE','Người duyệt không còn hiệu lực; cần duyệt lại.',409)
    return context_for_account(session,account,row.site_id)


def records(request,context,model,identifier=None):
    context.assert_role(*FINANCE)
    with request.app.state.database.get_session() as session:
        query=select(model).where(*visible_conditions(context,model,'finance',roles=FINANCE,own=False))
        if identifier is not None:
            query=query.where(model.id==identifier)
        rows = session.scalars(query.order_by(model.created_at.desc()).limit(300)).all()
        return {'items': [periodic_review_view(session, context, row)
                          if model is BillingReview and identifier and row.billing_run_id else view(row)
                          for row in rows]}


def periodic_review_view(session, context, row):
    period = session.get(AccountingPeriod, row.period_id)
    building = session.get(Building, row.building_id)
    maker = row.account_id == context.account_id
    actions = []
    if maker:
        actions = {
            'DRAFT': ['SUBMIT', 'REFRESH', 'CANCEL'],
            'WAITING_INFO': ['SUPPLEMENT', 'CANCEL'],
            'REJECTED': ['REFRESH'],
            'SUBMITTED': ['CANCEL'],
            'APPROVED': ['REFRESH'],
            'CANCELLED': ['REFRESH'],
        }.get(row.status, [])
    if row.status == 'SUBMITTED' and billing_approval_allowed(session, context, row):
        actions = ['REQUEST_INFO', 'REJECT']
        if billing_approval_allowed(session, context, row, review_total(row)):
            actions.insert(0, 'APPROVE')
    if row.status == 'APPROVED':
        try:
            issuer_allowed = billing_approval_allowed(session, approved_actor(session, row), row, review_total(row))
        except AppError:
            issuer_allowed = False
        if issuer_allowed and period.status in ('OPEN', 'CLOSING'):
            actions.insert(0, 'ISSUE')
    version = FinanceEvent.snapshot['version'].as_integer()
    latest = session.scalar(select(FinanceEvent).where(
        FinanceEvent.resource_type == 'BillingReview', FinanceEvent.resource_id == row.id,
        version == row.version,
    ).order_by(FinanceEvent.created_at.desc(), FinanceEvent.id.desc()).limit(1))
    issuer_id = latest.actor_id if latest and latest.action == 'ISSUE' else None
    actor_names = dict(session.execute(select(Account.id, Account.full_name).where(
        Account.tenant_id == row.tenant_id,
        Account.id.in_({row.account_id, row.approved_by_id, issuer_id} - {None}),
    )).all())
    unit_ids = {UUID(invoice['unit_id']) for invoice in row.snapshot['invoices']}
    units = session.execute(select(Unit.id, Unit.unit_number).where(
        Unit.building_id == row.building_id, Unit.id.in_(unit_ids),
    )).all()
    return {**view(row), 'review_context': {
        'period_key': period.period_key, 'building_name': building.name, 'period_start': period.period_start,
        'period_end': period.period_end, 'available_actions': actions,
        'decision_reason': latest.reason if latest and latest.action in ('REQUEST_INFO', 'REJECT', 'APPROVE') else None,
        'maker_name': actor_names.get(row.account_id), 'approver_name': actor_names.get(row.approved_by_id),
        'issuer_name': actor_names.get(issuer_id),
        'unit_numbers': {str(identifier): number for identifier, number in units},
    }}


@router.get('/reviews')
def reviews(request:Request,identifier:UUID|None=None,context:UserContext=Depends(get_current_user_context)):
    return records(request,context,BillingReview,identifier)


@router.get('/commands')
def commands(request:Request,identifier:UUID|None=None,context:UserContext=Depends(get_current_user_context)):
    return records(request,context,FinanceCommand,identifier)


def active_debt_reduction(session, context, invoice_id, exclude_id=None):
    query = select(FinanceCommand.id).where(
        *context.scope_conditions(FinanceCommand), FinanceCommand.kind == 'CREDIT',
        FinanceCommand.target_id == invoice_id, FinanceCommand.status.in_(ACTIVE_ALLOCATION_STATES),
        FinanceCommand.data['debt_reduction'].as_boolean().is_(True),
    )
    if exclude_id is not None:
        query = query.where(FinanceCommand.id != exclude_id)
    return session.scalar(query.order_by(FinanceCommand.created_at.desc()).limit(1))


def active_receipt_refund(session, context, payment_id, exclude_id=None):
    query = select(FinanceCommand.id).where(
        *context.scope_conditions(FinanceCommand), FinanceCommand.kind == 'PAYMENT_REFUND',
        FinanceCommand.target_id == payment_id, FinanceCommand.status.in_(ACTIVE_REFUND_STATES),
    )
    if exclude_id is not None:
        query = query.where(FinanceCommand.id != exclude_id)
    return session.scalar(query.limit(1))


def debt_reduction_source_view(session, context, invoice, period):
    account = financial_record(session, context, BillingAccount, invoice.billing_account_id, invoice.building_id, lock=False)
    unit = session.get(Unit, account.unit_id)
    building = session.get(Building, invoice.building_id)
    invoice_period = session.get(AccountingPeriod, invoice.accounting_period_id)
    return {
        'invoice_id': invoice.id, 'invoice_number': invoice.invoice_number,
        'unit_number': unit.unit_number, 'building_name': building.name,
        'invoice_period_key': invoice_period.period_key,
        'period_id': period.id if period else None, 'period_key': period.period_key if period else None,
        'outstanding_vnd': invoice.outstanding_vnd,
    }


def open_posting_period(session, context, source):
    original = financial_record(session, context, AccountingPeriod, source.accounting_period_id, source.building_id, lock=False)
    if original.status == 'OPEN':
        return original
    today = business_date()
    return session.scalar(select(AccountingPeriod).where(
        *context.scope_conditions(AccountingPeriod), AccountingPeriod.building_id == source.building_id,
        AccountingPeriod.status == 'OPEN', AccountingPeriod.period_start <= today, AccountingPeriod.period_end >= today,
    ).order_by(AccountingPeriod.period_start.desc(), AccountingPeriod.id).limit(1))


@router.get('/debt-reductions/source/{identifier}')
def debt_reduction_source(identifier: UUID, request: Request, context: UserContext = Depends(get_current_user_context)):
    with request.app.state.database.get_session() as session:
        invoice = financial_record(session, context, BillingInvoice, identifier, lock=False)
        period = open_posting_period(session, context, invoice)
        return {**debt_reduction_source_view(session, context, invoice, period),
                'active_id': active_debt_reduction(session, context, invoice.id),
                'can_create': period is not None and invoice.status in ('ISSUED', 'PARTIALLY_PAID') and invoice.outstanding_vnd > 0}


@router.get('/debt-reductions/{identifier}')
def debt_reduction_detail(identifier: UUID, request: Request, context: UserContext = Depends(get_current_user_context)):
    with request.app.state.database.get_session() as session:
        row = scoped(session, context, FinanceCommand, identifier, 'finance', roles=FINANCE, own=False)
        if row.kind != 'CREDIT' or not row.data.get('debt_reduction'):
            raise scope_not_found()
        invoice = financial_record(session, context, BillingInvoice, row.target_id, row.building_id, lock=False)
        period = financial_record(session, context, AccountingPeriod, row.period_id, row.building_id, lock=False)
        maker = row.account_id == context.account_id
        actions = []
        if maker:
            actions = {
                'DRAFT': ['SUBMIT', 'REFRESH', 'CANCEL'], 'WAITING_INFO': ['SUPPLEMENT', 'CANCEL'],
                'REJECTED': ['REFRESH', 'CANCEL'], 'SUBMITTED': ['CANCEL'], 'APPROVED': ['REFRESH'],
            }.get(row.status, [])
        if row.status == 'SUBMITTED' and finance_approval_allowed(session, context, row, row.kind, row.amount_vnd):
            actions = ['APPROVE', 'REQUEST_INFO', 'REJECT']
        if maker and row.status == 'APPROVED':
            try:
                approver = approved_actor(session, row)
                if finance_approval_allowed(session, approver, row, row.kind, row.amount_vnd):
                    actions.insert(0, 'EXECUTE')
            except AppError:
                pass
        history = finance_command_history(session, row)
        decision = next((item for item in history if item['action'] in ('APPROVE', 'REQUEST_INFO', 'REJECT')), None)
        return {**view(row), 'source': debt_reduction_source_view(session, context, invoice, period),
                'available_actions': actions, 'decision': decision, 'history': history}


def finance_command_history(session, row):
    events = session.execute(select(FinanceEvent, Account.full_name).join(Account, Account.id == FinanceEvent.actor_id).where(
        FinanceEvent.resource_type == 'FinanceCommand', FinanceEvent.resource_id == row.id,
    ).order_by(FinanceEvent.created_at.desc(), FinanceEvent.id.desc())).all()
    return [{'id': item.id, 'action': item.action, 'reason': item.reason,
             'actor_name': name, 'created_at': item.created_at} for item, name in events]


def receipt_refund_summary(session, context, payment_ids):
    if not payment_ids:
        return {}
    results = {credit.payment_id: {'remaining_vnd': credit.remaining_vnd if credit.status == 'OPEN' else 0,
                                   'original_vnd': credit.original_vnd, 'proposal': None}
               for credit in session.scalars(select(OverpaymentCredit).where(
                   *context.scope_conditions(OverpaymentCredit), *staff_conditions(context, OverpaymentCredit, FINANCE),
                   OverpaymentCredit.payment_id.in_(payment_ids)))}
    refunds = session.scalars(select(FinanceCommand).where(
        *context.scope_conditions(FinanceCommand), *staff_conditions(context, FinanceCommand, FINANCE),
        FinanceCommand.kind == 'PAYMENT_REFUND', FinanceCommand.target_id.in_(payment_ids),
    ).order_by(FinanceCommand.status.in_(ACTIVE_REFUND_STATES).desc(), FinanceCommand.created_at.desc(), FinanceCommand.id))
    for row in refunds:
        if row.target_id in results and results[row.target_id]['proposal'] is None:
            results[row.target_id]['proposal'] = {'id': row.id, 'status': row.status, 'amount_vnd': row.amount_vnd}
    return results


def receipt_refund_source_view(session, context, payment, period):
    account = financial_record(session, context, BillingAccount, payment.billing_account_id, payment.building_id, lock=False)
    unit = session.get(Unit, account.unit_id)
    building = session.get(Building, payment.building_id)
    source_period = session.get(AccountingPeriod, payment.accounting_period_id)
    return {'payment_id': payment.id, 'receipt_number': payment.receipt_number, 'paid_vnd': payment.amount_vnd,
            'unit_number': unit.unit_number, 'building_name': building.name, 'receipt_period_key': source_period.period_key,
            'period_id': period.id if period else None, 'period_key': period.period_key if period else None}


@router.get('/receipt-refunds/source/{identifier}')
def receipt_refund_source(identifier: UUID, request: Request, response: Response, context: UserContext = Depends(get_current_user_context)):
    response.headers['Cache-Control'] = 'private, no-store'
    with request.app.state.database.get_session() as session:
        payment = financial_record(session, context, Payment, identifier, lock=False)
        credit = receipt_refund_summary(session, context, (payment.id,)).get(payment.id)
        if credit is None or payment.billing_account_id is None:
            raise scope_not_found()
        period = open_posting_period(session, context, payment)
        active = credit['proposal'] and credit['proposal']['status'] in ACTIVE_REFUND_STATES
        can_start = not active and credit['remaining_vnd'] > 0 and period is not None
        unavailable_reason = None
        if can_start:
            try:
                guard_payment_decisions(session, payment.id, operation='PAYMENT_REFUND')
            except AppError as error:
                can_start = False
                unavailable_reason = error.message
        return {**receipt_refund_source_view(session, context, payment, period), **credit,
                'active_id': credit['proposal']['id'] if active else None,
                'can_create': bool(can_start), 'unavailable_reason': unavailable_reason}


@router.get('/receipt-refunds/{identifier}')
def receipt_refund_detail(identifier: UUID, request: Request, response: Response,
                          context: UserContext = Depends(get_current_user_context)):
    context.assert_role(*FINANCE)
    response.headers['Cache-Control'] = 'private, no-store'
    with request.app.state.database.get_session() as session:
        row = scoped(session, context, FinanceCommand, identifier, 'finance', roles=FINANCE, own=False)
        if row.kind != 'PAYMENT_REFUND':
            raise scope_not_found()
        payment = financial_record(session, context, Payment, row.target_id, row.building_id, lock=False)
        period = financial_record(session, context, AccountingPeriod, row.period_id, row.building_id, lock=False)
        credit = receipt_refund_summary(session, context, (payment.id,)).get(payment.id) or {}
        actions = []
        maker = row.account_id == context.account_id
        if maker:
            actions = {
                'DRAFT': ['SUBMIT', 'REFRESH', 'CANCEL'], 'SUBMITTED': ['CANCEL'],
                'WAITING_INFO': ['SUPPLEMENT', 'CANCEL'], 'REJECTED': ['REFRESH', 'CANCEL'], 'APPROVED': ['REFRESH'],
            }.get(row.status, [])
        if (maker or not row.data.get('receipt_refund')) and row.status in ('APPROVED', 'RECONCILIATION'):
            try:
                valid = finance_approval_allowed(session, approved_actor(session, row), row, row.kind, row.amount_vnd)
            except AppError:
                valid = False
            if valid:
                actions = ['EXECUTE', 'MARK_UNCERTAIN', *actions] if row.status == 'APPROVED' else ['CONFIRM_EXECUTION']
        if row.status == 'SUBMITTED' and finance_approval_allowed(session, context, row, row.kind, row.amount_vnd):
            actions = ['APPROVE', 'REQUEST_INFO', 'REJECT']
        history = finance_command_history(session, row)
        return {**view(row), 'source': {**receipt_refund_source_view(session, context, payment, period),
                'remaining_vnd': credit.get('remaining_vnd', 0)}, 'available_actions': actions,
                'decision': next((item for item in history if item['action'] in ('APPROVE', 'REQUEST_INFO', 'REJECT')), None),
                'history': history}


@router.get('/receipt-tracking')
def receipt_tracking(request: Request, response: Response, code: str = Query(min_length=1, max_length=120),
                     context: UserContext = Depends(get_current_user_context)):
    response.headers['Cache-Control'] = 'private, no-store'
    with request.app.state.database.get_session() as session:
        return _receipt_tracking(session, context, code.strip().upper())


@router.get('/records-lookup')
def finance_records_lookup(request: Request, response: Response, code: str | None = Query(default=None, max_length=120),
                           invoice_id: UUID | None = None, page: int = Query(default=1, ge=1, le=500),
                           context: UserContext = Depends(get_current_user_context)):
    context.assert_role(*FINANCE)
    response.headers['Cache-Control'] = 'private, no-store'
    code = (code or '').strip().upper()
    if bool(code) == bool(invoice_id):
        raise AppError('ERR-FINANCE-LOOKUP', 'Nhập một mã để tra cứu hóa đơn hoặc biên lai.', 422)

    def scope(model):
        return (*context.scope_conditions(model), *staff_conditions(context, model, FINANCE))

    size = 20
    offset = (page - 1) * size
    with request.app.state.database.get_session() as session:
        receipts = []
        if invoice_id:
            invoice_filter = BillingInvoice.id == invoice_id
        else:
            receipts = session.execute(select(Payment.id, Payment.receipt_number, Payment.amount_vnd,
                Payment.received_at, Payment.status, Building.name.label('building_name'))
                .join(Building, Building.id == Payment.building_id)
                .where(*scope(Payment), func.upper(Payment.receipt_number) == code)
                .order_by(Payment.received_at.desc(), Payment.id).offset(offset).limit(size + 1)).mappings().all()
            receipt_ids = select(Payment.id).where(*scope(Payment), func.upper(Payment.receipt_number) == code)
            paid_invoices = select(PaymentAllocation.billing_invoice_id).where(
                *scope(PaymentAllocation), PaymentAllocation.payment_id.in_(receipt_ids))
            credit_invoices = select(CreditUseAllocation.invoice_id).join(OverpaymentCredit,
                OverpaymentCredit.id == CreditUseAllocation.credit_id).where(
                *scope(OverpaymentCredit), OverpaymentCredit.payment_id.in_(receipt_ids))
            invoice_filter = or_(func.upper(BillingInvoice.invoice_number) == code,
                func.upper(Unit.unit_number) == code, func.upper(BillingAccount.account_number) == code,
                BillingInvoice.id.in_(paid_invoices), BillingInvoice.id.in_(credit_invoices))
        invoices = session.execute(select(BillingInvoice.id, BillingInvoice.invoice_number, BillingInvoice.status,
            BillingInvoice.total_vnd, BillingInvoice.outstanding_vnd, Unit.unit_number, BillingAccount.account_number,
            Building.name.label('building_name'), Building.code.label('building_code'), AccountingPeriod.period_key)
            .join(BillingAccount, BillingAccount.id == BillingInvoice.billing_account_id)
            .join(Unit, Unit.id == BillingAccount.unit_id)
            .join(Building, Building.id == BillingInvoice.building_id)
            .join(AccountingPeriod, AccountingPeriod.id == BillingInvoice.accounting_period_id)
            .where(*scope(BillingInvoice), BillingInvoice.status != 'DRAFT', invoice_filter)
            .order_by(BillingInvoice.issued_on.desc().nulls_last(), BillingInvoice.invoice_number, BillingInvoice.id)
            .offset(offset).limit(size + 1)).mappings().all()
        return {'invoices': [dict(row) for row in invoices[:size]], 'receipts': [dict(row) for row in receipts[:size]],
                'has_more': page < 500 and (len(invoices) > size or len(receipts) > size)}


@router.get('/counter-lookup')
def counter_lookup(request: Request, response: Response, code: str = Query(min_length=1, max_length=120),
                   context: UserContext = Depends(get_current_user_context)):
    context.assert_role(*FINANCE)
    response.headers['Cache-Control'] = 'private, no-store'
    code = code.strip().upper()
    if not code:
        raise AppError('ERR-COUNTER-CODE', 'Nhập mã để tra cứu.', 422)

    def scope(model):
        return (*context.scope_conditions(model), *staff_conditions(context, model, FINANCE))

    with request.app.state.database.get_session() as session:
        receipt_match = session.scalar(select(Payment.id).where(
            *scope(Payment), func.upper(Payment.receipt_number) == code).limit(1)) is not None
        invoice_matches = [] if receipt_match else session.execute(select(BillingInvoice.id, BillingInvoice.billing_account_id).where(
            *scope(BillingInvoice), BillingInvoice.status != 'DRAFT', func.upper(BillingInvoice.invoice_number) == code,
        )).all()
        tracking = _receipt_tracking(session, context, code) if receipt_match or invoice_matches else {'payments': [], 'invoices': []}
        if receipt_match:
            match_condition = BillingAccount.id.in_([row['billing_account_id'] for row in tracking['payments'] if row['billing_account_id']])
        else:
            match_condition = or_(BillingAccount.id.in_([row.billing_account_id for row in invoice_matches]),
                func.upper(BillingAccount.account_number) == code, func.upper(Unit.unit_number) == code)
        rows = session.execute(select(BillingAccount, Unit.unit_number, Building.code, Building.name)
            .join(Unit, Unit.id == BillingAccount.unit_id).join(Building, Building.id == BillingAccount.building_id)
            .where(*scope(BillingAccount), match_condition)
            .order_by(Building.code, Unit.unit_number, BillingAccount.id).limit(21)).all()
        matches = []
        for account, unit_number, building_code, building_name in rows[:20]:
            candidates = [row.id for row in invoice_matches if row.billing_account_id == account.id]
            matches.append({'id': account.id, 'building_id': account.building_id, 'unit_number': unit_number, 'building_code': building_code,
                'building_name': building_name, 'account_number': account.account_number, 'status': account.status,
                'invoice_id': candidates[0] if len(candidates) == 1 else None})
        result = {**tracking, 'matches': matches, 'receipt_match': receipt_match, 'has_more': len(rows) > 20}
        if not matches:
            return result

        account_ids = [row['id'] for row in matches]
        invoice_ids = [row.id for row in invoice_matches]
        invoices = session.execute(select(BillingInvoice.id, BillingInvoice.billing_account_id, BillingInvoice.invoice_number,
            BillingInvoice.status, BillingInvoice.outstanding_vnd, BillingInvoice.due_on).where(
            *scope(BillingInvoice), BillingInvoice.billing_account_id.in_(account_ids),
            or_(BillingInvoice.id.in_(invoice_ids),
                (BillingInvoice.status.in_(('ISSUED', 'PARTIALLY_PAID'))) & (BillingInvoice.outstanding_vnd > 0)),
        ).order_by(BillingInvoice.due_on, BillingInvoice.invoice_number)).mappings().all()
        pending = dict(session.execute(select(Payment.billing_account_id, func.count()).where(
            *scope(Payment), Payment.billing_account_id.in_(account_ids), Payment.status.in_(('RECEIVED', 'PARTIALLY_ALLOCATED')),
        ).group_by(Payment.billing_account_id)).tuples().all())
        today = business_date()
        periods = session.execute(select(AccountingPeriod.id, AccountingPeriod.building_id, AccountingPeriod.period_key,
            AccountingPeriod.period_start, AccountingPeriod.period_end, AccountingPeriod.status).where(
            *scope(AccountingPeriod), AccountingPeriod.building_id.in_([row[0].building_id for row in rows[:20]]),
            AccountingPeriod.status.in_(('OPEN', 'CLOSING')),
            AccountingPeriod.period_start <= today, AccountingPeriod.period_end >= today,
        ).order_by(AccountingPeriod.period_start, AccountingPeriod.id)).mappings().all()
        for match, (account, *_) in zip(matches, rows):
            match.update(invoices=[dict(row) for row in invoices if row['billing_account_id'] == account.id],
                pending_count=pending.get(account.id, 0),
                periods=[dict(row) for row in periods if row['building_id'] == account.building_id])
        return result


def _receipt_tracking(session, context, code):
    def scope(model):
        return (*context.scope_conditions(model), *staff_conditions(context, model, FINANCE))

    invoice_query = select(BillingInvoice, BillingAccount.unit_id,
        invoice_download_available(confirmed_invoice_amount()), electronic_invoice_available(context)).join(
            BillingAccount, BillingAccount.id == BillingInvoice.billing_account_id
        ).where(*scope(BillingInvoice), BillingInvoice.status != 'DRAFT')
    invoice_ids = list(session.scalars(select(BillingInvoice.id).where(
        *scope(BillingInvoice), BillingInvoice.status != 'DRAFT', func.upper(BillingInvoice.invoice_number) == code)))
    command_query = select(FinanceCommand).where(*scope(FinanceCommand), FinanceCommand.kind == 'ALLOCATE')
    payment_query = select(Payment).where(*scope(Payment))
    payment_ids = set(session.scalars(payment_query.with_only_columns(Payment.id)
                                     .where(func.upper(Payment.receipt_number) == code)))
    credit_links = select(OverpaymentCredit.payment_id, CreditUseAllocation.invoice_id).join(
        CreditUseAllocation, CreditUseAllocation.credit_id == OverpaymentCredit.id
    ).where(*scope(OverpaymentCredit))
    if invoice_ids:
        payment_ids.update(session.scalars(select(PaymentAllocation.payment_id).where(
            *scope(PaymentAllocation), PaymentAllocation.billing_invoice_id.in_(invoice_ids))))
        payment_ids.update(session.scalars(credit_links.where(CreditUseAllocation.invoice_id.in_(invoice_ids))))
        payment_ids.update(session.scalars(command_query.with_only_columns(FinanceCommand.target_id).where(or_(*(
            cast(FinanceCommand.data, JSONB).contains({'allocations': [{'invoice_id': str(identifier)}]})
            for identifier in invoice_ids)))))
    payments = session.scalars(payment_query.where(Payment.id.in_(payment_ids))
                               .order_by(Payment.received_at.desc(), Payment.id)).all()
    commands = session.scalars(command_query.where(FinanceCommand.target_id.in_(payment_ids))
                               .order_by(FinanceCommand.created_at.desc(), FinanceCommand.id)).all()
    proposals = {}
    for row in commands:
        selected = proposals.get(row.target_id)
        if selected is None or (row.status in ACTIVE_ALLOCATION_STATES and selected['status'] not in ACTIVE_ALLOCATION_STATES):
            proposals[row.target_id] = {'id': row.id, 'status': row.status}
    linked_ids = set(invoice_ids)
    linked_ids.update(session.scalars(select(PaymentAllocation.billing_invoice_id).where(
        *scope(PaymentAllocation), PaymentAllocation.payment_id.in_(payment_ids))))
    linked_ids.update(invoice_id for _, invoice_id in session.execute(
        credit_links.where(OverpaymentCredit.payment_id.in_(payment_ids))))
    linked_ids.update(UUID(line['invoice_id']) for row in commands for line in row.data.get('allocations', []))
    invoices = session.execute(invoice_query.where(BillingInvoice.id.in_(linked_ids))
                               .order_by(BillingInvoice.invoice_number)).all()
    refunds = receipt_refund_summary(session, context, payment_ids)
    return {
        'payments': [{**view(payment), 'proposal': proposals.get(payment.id),
                      **({'refund': refunds[payment.id]} if payment.id in refunds else {})} for payment in payments],
        'invoices': [{**view(invoice), 'unit_id': unit_id, 'download_available': downloadable,
                      'electronic_invoice_available': electronic_available}
                     for invoice, unit_id, downloadable, electronic_available in invoices],
    }


@router.get('/{resource}/{identifier}/history')
def history(resource:str,identifier:UUID,request:Request,context:UserContext=Depends(get_current_user_context)):
    model={'reviews':BillingReview,'commands':FinanceCommand,'ar':ArCase}.get(resource)
    if model is None:raise scope_not_found()
    with request.app.state.database.get_session() as session:
        row=scoped(session,context,model,identifier,'finance',roles=FINANCE,own=False)
        return {'items':[view(e) for e in session.scalars(select(FinanceEvent).where(FinanceEvent.resource_type==model.__name__,FinanceEvent.resource_id==row.id).order_by(FinanceEvent.created_at,FinanceEvent.id))]}


@router.post('/reviews/{identifier}/actions')
def review_action(identifier:UUID,body:PortalAction,request:Request,context:UserContext=Depends(get_current_user_context),key:str=Header(...,alias='Idempotency-Key')):
    def execute(session):
        context.assert_role(*FINANCE)
        initial=scoped(session,context,BillingReview,identifier,'finance',roles=FINANCE,own=False)
        period=financial_record(session,context,AccountingPeriod,initial.period_id,initial.building_id)
        row=scoped(session,context,BillingReview,identifier,'finance',roles=FINANCE,own=False,lock=True)
        require_version(row.version,body.expected_version)
        if not body.reason.strip():raise AppError('ERR-DECISION-REASON','Cần lý do thao tác.',422)
        if body.action in {'REFRESH','SUBMIT','SUPPLEMENT','CANCEL'} and row.account_id!=context.account_id:
            raise AppError('ERR-FORBIDDEN','Thao tác thuộc người lập bản nháp.',403)
        if body.action in {'REFRESH','SUPPLEMENT'} and row.status in {'DRAFT','WAITING_INFO','REJECTED','APPROVED','SUBMITTED','CANCELLED'}:
            row.snapshot=recalculate_review(session,row,period,context.account_id)
            row.calculation_hash=digest(row.snapshot);row.status='DRAFT';row.approved_by_id=None
        elif body.action=='CANCEL' and row.status in {'DRAFT','WAITING_INFO','REJECTED','SUBMITTED'}:row.status='CANCELLED'
        elif body.action in {'SUBMIT','APPROVE','ISSUE'}:
            expected={'SUBMIT':'DRAFT','APPROVE':'SUBMITTED','ISSUE':'APPROVED'}[body.action]
            if row.status!=expected:raise AppError('ERR-STATE-TRANSITION','Bản tính chưa ở trạng thái phù hợp.',409)
            snapshot=recalculate_review(session,row,period,context.account_id)
            if digest(snapshot)!=row.calculation_hash:raise AppError('ERR-BILLING-SOURCE-STALE','Nguồn tính đã đổi; tính lại và trình duyệt lại.',409)
            amount=sum(r['total_vnd'] for r in row.snapshot.get('invoices',[])) if row.billing_run_id else row.snapshot['calculation']['amount_vnd']
            if body.action=='SUBMIT':row.status='SUBMITTED'
            elif body.action=='APPROVE':
                check_approver(session,context,row,'BILLING',amount);row.approved_by_id=context.account_id;row.status='APPROVED'
            else:
                check_approver(session,approved_actor(session,row),row,'BILLING',amount)
                issue_review(session,row,period,context.account_id)
        elif body.action in {'REQUEST_INFO','REJECT'} and row.status=='SUBMITTED':
            check_approver(session,context,row,'BILLING')
            row.status='WAITING_INFO' if body.action=='REQUEST_INFO' else 'REJECTED'
        else:raise AppError('ERR-STATE-TRANSITION','Thao tác bản tính không phù hợp trạng thái.',409)
        row.version+=1;event(session,row,context.account_id,body.action,body.reason)
        notify_periodic_review(session, context, request, row, period, body.action)
        return row,'finance'
    return command(request,context,key,'billing-review.action',{'id':str(identifier),**body.model_dump(mode='json')},execute,roles=FINANCE)


def proposal(session,context,body, prior=None):
    context.assert_role(*FINANCE)
    if (body.data.debt_reduction or body.data.receipt_refund) and min(len(body.reason.strip()), len(body.evidence_reference.strip())) < 3:
        raise AppError('ERR-FINANCE-DATA', 'Nhập lý do và căn cứ điều chỉnh.', 422)
    period=financial_record(session,context,AccountingPeriod,body.period_id)
    row=FinanceCommand(**scope_values(context,building_id=period.building_id),kind=body.kind,period_id=period.id,
        target_id=body.target_id,amount_vnd=body.amount_vnd,reason=body.reason,evidence_reference=body.evidence_reference,
        data=body.data.model_dump(mode='json',exclude_none=True))
    if prior is not None:
        row.id = prior.id
    row.snapshot=command_snapshot(session,context,row,period)
    row.amount_vnd=decision_amount(row)
    if body.expected_hash and digest(row.snapshot)!=body.expected_hash:
        raise AppError('ERR-FINANCE-SOURCE-STALE','Nguồn đã đổi từ bản xem trước; xem lại trước khi xác nhận.',409)
    if row.snapshot.get('unit_id'):row.unit_id=UUID(row.snapshot['unit_id'])
    return row


@router.get('/options')
def finance_options(request:Request,context:UserContext=Depends(get_current_user_context)):
    context.assert_role(*FINANCE)
    from app.models.billing import Payment, OverpaymentCredit
    from app.models.resident_portal import PortalDeposit
    from app.services.resident_portal import staff_conditions
    with request.app.state.database.get_session() as session:
        result={}
        for name,model in [('accounts',BillingAccount),('periods',AccountingPeriod),('invoices',BillingInvoice),('payments',Payment),('credits',OverpaymentCredit),('deposits',PortalDeposit)]:
            result[name]=[view(r) for r in session.scalars(select(model).where(*context.scope_conditions(model),*staff_conditions(context,model,FINANCE)).order_by(model.id).limit(500))]
        result['staff_accounts']=[]
        for account in session.scalars(select(Account).where(Account.tenant_id==context.tenant_id,Account.is_active.is_(True))):
            try:context_for_account(session,account,context.assert_active_site()).assert_role(*FINANCE)
            except AppError:continue
            result['staff_accounts'].append({'id':account.id,'name':account.full_name})
        return result


@router.post('/commands/preview')
def preview_command(body:CommandInput,request:Request,context:UserContext=Depends(get_current_user_context)):
    with request.app.state.database.get_session() as session:
        row=proposal(session,context,body)
        return {'snapshot':row.snapshot,'calculation_hash':digest(row.snapshot),'amount_vnd':row.amount_vnd,
            'allocations':row.data.get('allocations',[]),'requires_independent_approval':True}


@router.post('/receipt-refunds/{identifier}/preview')
def preview_receipt_refund_update(identifier: UUID, body: CommandInput, request: Request,
                                  context: UserContext = Depends(get_current_user_context)):
    context.assert_role(*FINANCE)
    with request.app.state.database.get_session() as session:
        prior = scoped(session, context, FinanceCommand, identifier, 'finance', roles=FINANCE, own=False)
        if prior.kind != 'PAYMENT_REFUND' or prior.account_id != context.account_id:
            raise scope_not_found()
        if (body.kind != prior.kind or body.period_id != prior.period_id or body.target_id != prior.target_id
                or bool(body.data.receipt_refund) != bool(prior.data.get('receipt_refund'))):
            raise AppError('ERR-FINANCE-TARGET', 'Biên lai và kỳ ghi nhận phải khớp với đề nghị hiện có.', 422)
        row = proposal(session, context, body, prior=prior)
        return {'snapshot': row.snapshot, 'calculation_hash': digest(row.snapshot), 'amount_vnd': row.amount_vnd}


@router.post('/commands',status_code=201)
def create_command(body:CommandInput,request:Request,context:UserContext=Depends(get_current_user_context),key:str=Header(...,alias='Idempotency-Key')):
    def execute(session):
        row=proposal(session,context,body)
        if row.data.get('debt_reduction') and active_debt_reduction(session, context, row.target_id):
            raise AppError('ERR-DEBT-REDUCTION-IN-PROGRESS', 'Hóa đơn đã có đề nghị giảm công nợ đang xử lý. Hãy mở hồ sơ hiện có.', 409)
        if row.kind == 'PAYMENT_REFUND' and active_receipt_refund(session, context, row.target_id):
            raise AppError('ERR-REFUND-IN-PROGRESS', 'Biên lai đã có đề nghị hoàn tiền đang xử lý. Hãy mở hồ sơ hiện có.', 409)
        if row.kind == 'ALLOCATE' and body.submit_for_approval and session.scalar(select(FinanceCommand.id).where(
            *context.scope_conditions(FinanceCommand), FinanceCommand.target_id == row.target_id,
            FinanceCommand.kind == 'ALLOCATE', FinanceCommand.status.in_(ACTIVE_ALLOCATION_STATES),
        ).limit(1)):
            raise AppError('ERR-ALLOCATION-IN-PROGRESS', 'Biên lai đã có đề nghị phân bổ đang xử lý. Hãy mở hồ sơ hiện có.', 409)
        if row.kind == 'CREDIT_USE' and body.submit_for_approval and session.scalar(select(FinanceCommand.id).where(
            *context.scope_conditions(FinanceCommand), FinanceCommand.target_id == row.target_id,
            FinanceCommand.kind == 'CREDIT_USE', FinanceCommand.status.in_(ACTIVE_ALLOCATION_STATES),
        ).limit(1)):
            raise AppError('ERR-CREDIT-USE-IN-PROGRESS', 'Khoản tiền thừa đã có đề nghị bù trừ đang xử lý. Hãy mở hồ sơ hiện có.', 409)
        session.add(row);session.flush()
        event(session,row,context.account_id,'CREATE',body.reason)
        if body.submit_for_approval:
            row.status='SUBMITTED';row.version+=1
            event(session,row,context.account_id,'SUBMIT',body.reason)
            notify_finance_command(session, context, request, row, session.get(AccountingPeriod, row.period_id), 'SUBMIT')
        return row,'finance'
    payload = body.model_dump(mode='json', exclude=set() if body.submit_for_approval else {'submit_for_approval'})
    if not body.data.debt_reduction:
        payload['data'].pop('debt_reduction', None)
    if not body.data.receipt_refund:
        payload['data'].pop('receipt_refund', None)
    return command(request,context,key,'finance-command.create',payload,execute,roles=FINANCE)


@router.post('/commands/{identifier}/actions')
def finance_action(identifier:UUID,body:PortalAction,request:Request,context:UserContext=Depends(get_current_user_context),key:str=Header(...,alias='Idempotency-Key')):
    def execute(session):
        context.assert_role(*FINANCE)
        initial=scoped(session,context,FinanceCommand,identifier,'finance',roles=FINANCE,own=False)
        period=financial_record(session,context,AccountingPeriod,initial.period_id,initial.building_id)
        row=scoped(session,context,FinanceCommand,identifier,'finance',roles=FINANCE,own=False,lock=True)
        require_version(row.version,body.expected_version)
        if not body.reason.strip():raise AppError('ERR-DECISION-REASON','Cần lý do quyết định.',422)
        if body.action in {'SUBMIT','REFRESH','SUPPLEMENT','CANCEL'} and row.account_id!=context.account_id:
            raise AppError('ERR-FORBIDDEN','Thao tác thuộc người lập hồ sơ.',403)
        debt_reduction = row.kind == 'CREDIT' and row.data.get('debt_reduction')
        receipt_refund = row.kind == 'PAYMENT_REFUND'
        if ((debt_reduction and body.action == 'EXECUTE') or
            (receipt_refund and row.data.get('receipt_refund') and body.action in ('EXECUTE', 'MARK_UNCERTAIN', 'CONFIRM_EXECUTION'))
        ) and row.account_id != context.account_id:
            raise AppError('ERR-FORBIDDEN', 'Người lập hồ sơ ghi nhận điều chỉnh đã được duyệt.', 403)
        if body.action in {'REFRESH','SUPPLEMENT'} and row.status in {'DRAFT','WAITING_INFO','REJECTED','APPROVED','SUBMITTED'}:
            if (debt_reduction or receipt_refund) and body.data:
                try:
                    update = FinanceProposalUpdate.model_validate(body.data)
                except ValidationError:
                    raise AppError('ERR-FINANCE-DATA','Dữ liệu bổ sung không hợp lệ.',422) from None
                if len(update.evidence_reference.strip()) < 3:
                    raise AppError('ERR-FINANCE-DATA', 'Nhập căn cứ điều chỉnh.', 422)
                row.amount_vnd = update.amount_vnd
                row.evidence_reference = update.evidence_reference.strip()
                row.reason = body.reason.strip()
            elif body.data:
                if {'debt_reduction', 'receipt_refund'}.intersection(body.data):
                    raise AppError('ERR-FINANCE-DATA', 'Không đổi loại hồ sơ khi bổ sung.', 422)
                from app.schemas.financial_control import CommandData
                try:row.data=CommandData.model_validate({**row.data,**body.data}).model_dump(mode='json',exclude_none=True)
                except ValidationError:raise AppError('ERR-FINANCE-DATA','Dữ liệu bổ sung không hợp lệ.',422) from None
            row.snapshot=command_snapshot(session,context,row,period);row.status='DRAFT';row.approved_by_id=None
            if (debt_reduction or receipt_refund) and body.data and digest(row.snapshot) != update.expected_hash:
                raise AppError('ERR-FINANCE-SOURCE-STALE', 'Nguồn đã đổi từ bản xem trước. Hãy xem lại trước khi xác nhận.', 409)
            if debt_reduction and active_debt_reduction(session, context, row.target_id, exclude_id=row.id):
                raise AppError('ERR-DEBT-REDUCTION-IN-PROGRESS', 'Hóa đơn đã có đề nghị giảm công nợ khác đang xử lý.', 409)
            if receipt_refund and active_receipt_refund(session, context, row.target_id, exclude_id=row.id):
                raise AppError('ERR-REFUND-IN-PROGRESS', 'Biên lai đã có đề nghị hoàn tiền khác đang xử lý.', 409)
            row.amount_vnd=decision_amount(row)
        elif body.action=='CANCEL' and row.status in {'DRAFT','WAITING_INFO','SUBMITTED','REJECTED'}:row.status='CANCELLED'
        elif body.action in {'REQUEST_INFO','REJECT'} and row.status=='SUBMITTED':
            check_approver(session,context,row,row.kind,row.amount_vnd)
            row.status='WAITING_INFO' if body.action=='REQUEST_INFO' else 'REJECTED'
        elif body.action=='MARK_UNCERTAIN' and row.status=='APPROVED' and row.kind in {'PAYMENT_REFUND','DEPOSIT_REFUND'}:
            row.status='RECONCILIATION'
        elif body.action in {'SUBMIT','APPROVE','EXECUTE','CONFIRM_EXECUTION'}:
            expected={'SUBMIT':'DRAFT','APPROVE':'SUBMITTED','EXECUTE':'APPROVED','CONFIRM_EXECUTION':'RECONCILIATION'}[body.action]
            if row.status!=expected:raise AppError('ERR-STATE-TRANSITION','Hồ sơ chưa ở trạng thái phù hợp.',409)
            fresh=command_snapshot(session,context,row,period)
            if digest(fresh)!=digest(row.snapshot):raise AppError('ERR-FINANCE-SOURCE-STALE','Nguồn đã đổi; kiểm tra và trình duyệt lại.',409)
            if body.action=='SUBMIT':
                if row.kind in {'ALLOCATE','CREDIT_USE'} and session.scalar(select(FinanceCommand.id).where(
                    *context.scope_conditions(FinanceCommand),
                    FinanceCommand.target_id==row.target_id,
                    FinanceCommand.kind==row.kind,
                    FinanceCommand.id!=row.id,
                    FinanceCommand.status.in_(('SUBMITTED','WAITING_INFO','APPROVED')),
                ).limit(1)):
                    code='ERR-ALLOCATION-IN-PROGRESS' if row.kind=='ALLOCATE' else 'ERR-CREDIT-USE-IN-PROGRESS'
                    msg='Biên lai đã có đề nghị phân bổ đang xử lý. Hãy mở hồ sơ hiện có.' if row.kind=='ALLOCATE' else 'Khoản tiền thừa đã có đề nghị bù trừ đang xử lý. Hãy mở hồ sơ hiện có.'
                    raise AppError(code,msg,409)
                row.status='SUBMITTED'
            elif body.action=='APPROVE':
                check_approver(session,context,row,row.kind,row.amount_vnd);row.status='APPROVED';row.approved_by_id=context.account_id
            else:
                check_approver(session,approved_actor(session,row),row,row.kind,row.amount_vnd)
                reference=body.data.get('execution_reference')
                if not isinstance(reference,str) or not 3<=len(reference.strip())<=150:
                    raise AppError('ERR-EXECUTION-EVIDENCE','Cần mã chứng từ thực hiện/thực chi.',422)
                import hashlib
                material=f'execution:{row.site_id}:{row.kind}:{reference.strip()}'
                session.execute(select(func.pg_advisory_xact_lock(int.from_bytes(hashlib.sha256(material.encode()).digest()[:8],'big',signed=True))))
                duplicate=session.scalar(select(FinanceCommand.id).where(FinanceCommand.site_id==row.site_id,FinanceCommand.kind==row.kind,
                    FinanceCommand.status=='EXECUTED',FinanceCommand.data['execution_reference'].as_string()==reference.strip()).limit(1))
                if duplicate:raise AppError('ERR-EXECUTION-DUPLICATE','Mã chứng từ thực hiện đã được sử dụng.',409)
                if row.kind.startswith('DEPOSIT_'):
                    from app.models.resident_portal import PortalDepositMovement
                    if session.scalar(select(PortalDepositMovement.id).where(PortalDepositMovement.site_id==row.site_id,
                        PortalDepositMovement.kind==row.kind.removeprefix('DEPOSIT_'),PortalDepositMovement.reference==reference.strip()).limit(1)):
                        raise AppError('ERR-EXECUTION-DUPLICATE','Mã chứng từ cọc đã được sử dụng.',409)
                execute_command(session,context,row,period,reference.strip())
                if row.kind == 'INVOICE_VOID' and period.status in ('CLOSED', 'LOCKED'):
                    from app.services.utility_bill_alerts import evaluate_closed_period
                    evaluate_closed_period(session, context, request, period, voided_invoice_id=row.target_id)
        else:raise AppError('ERR-STATE-TRANSITION','Thao tác hồ sơ tài chính không phù hợp.',409)
        row.version+=1;event(session,row,context.account_id,body.action,body.reason)
        notify_finance_command(session, context, request, row, period, body.action)
        return row,'finance'
    return command(request,context,key,'finance-command.action',{'id':str(identifier),**body.model_dump(mode='json')},execute,roles=FINANCE)


def _ar_dataset(session, context: UserContext, *, unit_id: UUID | None = None, building_id: UUID | None = None, as_of: date | None = None):
    from app.services.portal_finance import business_date
    cutoff = as_of or business_date()
    if resident(context) and unit_id is None:
        raise AppError('ERR-UNIT-REQUIRED', 'Cần chọn căn.', 422)
    if unit_id:
        unit = unit_for(session, context, unit_id, 'finance', roles=FINANCE)
        if building_id is not None and unit.building_id != building_id:
            raise scope_not_found()
    elif building_id is not None:
        context.assert_role(*FINANCE)
        building_row = session.scalar(select(Building).where(
            Building.id == building_id,
            Building.site_id == context.assert_active_site(),
        ))
        if building_row is None:
            raise scope_not_found()
        context.assert_building_role(building_id, *FINANCE)
    accounts = select(BillingAccount.id).where(*context.scope_conditions(BillingAccount))
    if unit_id:
        accounts = accounts.where(BillingAccount.unit_id == unit_id)
    else:
        from app.services.resident_portal import staff_conditions
        accounts = accounts.where(*staff_conditions(context, BillingAccount, FINANCE))
        if building_id is not None:
            accounts = accounts.where(BillingAccount.building_id == building_id)
    account_meta = {
        acc.id: {
            'account_number': acc.account_number,
            'unit_id': acc.unit_id,
            'unit_number': u.unit_number,
            'building_id': acc.building_id,
            'building_name': b.name,
            'building_code': b.code,
        }
        for acc, u, b in session.execute(
            select(BillingAccount, Unit, Building)
            .join(Unit, Unit.id == BillingAccount.unit_id)
            .join(Building, Building.id == BillingAccount.building_id)
            .where(BillingAccount.id.in_(accounts))
        ).all()
    }
    invoices = session.scalars(select(BillingInvoice).where(
        BillingInvoice.billing_account_id.in_(accounts),
        BillingInvoice.status.not_in(('DRAFT', 'VOID')),
    ).order_by(BillingInvoice.due_on, BillingInvoice.id)).all()
    invoice_by_id = {i.id: i for i in invoices}
    cases = session.scalars(select(ArCase).where(
        ArCase.invoice_id.in_([i.id for i in invoices]),
    ).order_by(ArCase.created_at.desc(), ArCase.id)).all() if invoices else []
    aging = {'CURRENT': 0, '1_30': 0, '31_60': 0, '61_90': 0, 'OVER_90': 0, 'NO_DUE_DATE': 0}
    rows = []
    for i in invoices:
        days = max(0, (cutoff - (i.due_on or cutoff)).days)
        bucket = 'CURRENT' if days == 0 else '1_30' if days <= 30 else '31_60' if days <= 60 else '61_90' if days <= 90 else 'OVER_90'
        if i.due_on is None:
            bucket = 'NO_DUE_DATE'
        aging[bucket] += i.outstanding_vnd
        disputed = sum(c.amount_vnd for c in cases if c.invoice_id == i.id and c.kind == 'DISPUTE' and c.status == 'OPEN')
        meta = account_meta.get(i.billing_account_id, {})
        rows.append({**view(i), **meta, 'days_overdue': days, 'bucket': bucket, 'disputed_vnd': disputed})
    case_rows = []
    for c in cases:
        inv = invoice_by_id.get(c.invoice_id)
        meta = account_meta.get(inv.billing_account_id, {}) if inv else {}
        case_rows.append({
            **view(c),
            'invoice_number': inv.invoice_number if inv else None,
            'unit_number': meta.get('unit_number'),
            'building_name': meta.get('building_name'),
        })
    open_credits_vnd = int(session.scalar(select(func.coalesce(func.sum(OverpaymentCredit.remaining_vnd), 0)).where(
        OverpaymentCredit.billing_account_id.in_(accounts), OverpaymentCredit.status == 'OPEN',
    )) or 0)
    ledger = session.scalars(select(ArLedgerEntry).where(
        ArLedgerEntry.billing_account_id.in_(accounts),
    ).order_by(ArLedgerEntry.effective_at, ArLedgerEntry.id)).all()
    return {
        'as_of': cutoff,
        'balance_basis': 'CURRENT_BALANCE_AGED_AT_DATE',
        'aging': aging,
        'items': rows,
        'cases': case_rows,
        'ledger': [view(e) for e in ledger],
        'ledger_balance_vnd': sum(e.debit_vnd - e.credit_vnd for e in ledger),
        'total_outstanding_vnd': sum(aging.values()),
        'total_disputed_vnd': sum(r['disputed_vnd'] for r in rows if r['outstanding_vnd'] > 0),
        'open_credits_vnd': open_credits_vnd,
        '_invoices': invoices,
        '_cases': cases,
        '_account_meta': account_meta,
    }


@router.get('/ar')
def ar(request:Request,unit_id:UUID|None=None,building_id:UUID|None=None,as_of:date|None=None,context:UserContext=Depends(get_current_user_context)):
    with request.app.state.database.get_session() as session:
        data = _ar_dataset(session, context, unit_id=unit_id, building_id=building_id, as_of=as_of)
        return {k: v for k, v in data.items() if not k.startswith('_')}


@router.get('/ar/export', response_class=Response)
def export_ar(
    request: Request,
    file_format: Literal['xlsx', 'csv'] = 'xlsx',
    building_id: UUID | None = None,
    bucket: ArBucket | None = None,
    as_of: date | None = None,
    outstanding_only: bool = True,
    context: UserContext = Depends(get_current_user_context),
):
    from csv import writer as csv_writer
    from io import BytesIO, StringIO
    import re
    from typing import Literal as _Literal  # noqa: F401
    from urllib.parse import quote
    from openpyxl import Workbook
    from app.services.spreadsheet import safe_csv_cell

    illegal_xml_chars = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f]')
    context.assert_role(*FINANCE)
    with request.app.state.database.get_session() as session:
        dataset = _ar_dataset(session, context, building_id=building_id, as_of=as_of)
        cutoff = dataset['as_of']
        rows = [
            item for item in dataset['items']
            if (not outstanding_only or item['outstanding_vnd'] > 0)
            and (bucket is None or item['bucket'] == bucket)
        ]
        exported_invoice_ids = {item['id'] for item in rows}
        filtered_cases = [c for c in dataset['cases'] if c.get('invoice_id') in exported_invoice_ids]
        bucket_names = {
            'CURRENT': 'Chưa quá hạn',
            '1_30': 'Quá hạn 1-30 ngày',
            '31_60': 'Quá hạn 31-60 ngày',
            '61_90': 'Quá hạn 61-90 ngày',
            'OVER_90': 'Trên 90 ngày',
            'NO_DUE_DATE': 'Chưa có hạn thanh toán',
        }
        detail_headers = [
            'Tòa nhà', 'Căn hộ', 'Tài khoản phí', 'Số hóa đơn', 'Ngày phát hành',
            'Hạn thanh toán', 'Số ngày quá hạn', 'Nhóm tuổi nợ', 'Tổng hóa đơn (VND)',
            'Còn phải thu (VND)', 'Đang tranh chấp (VND)', 'Thực thu khả dụng (VND)', 'Trạng thái',
        ]

        def clean_text(val):
            sanitized = illegal_xml_chars.sub('', str(val or ''))
            return safe_csv_cell(sanitized)

        if file_format == 'csv':
            buf = StringIO()
            buf.write('\ufeff')
            w = csv_writer(buf)
            w.writerow(detail_headers)
            for item in rows:
                net_collectible = max(0, int(item['outstanding_vnd']) - int(item['disputed_vnd']))
                w.writerow([
                    clean_text(item.get('building_name')),
                    clean_text(item.get('unit_number')),
                    clean_text(item.get('account_number')),
                    clean_text(item.get('invoice_number')),
                    str(item.get('issued_on') or ''),
                    str(item.get('due_on') or ''),
                    int(item.get('days_overdue') or 0),
                    clean_text(bucket_names.get(item['bucket'], item['bucket'])),
                    int(item.get('total_vnd') or 0),
                    int(item.get('outstanding_vnd') or 0),
                    int(item.get('disputed_vnd') or 0),
                    net_collectible,
                    clean_text(item.get('status')),
                ])
            raw_bytes = buf.getvalue().encode('utf-8')
            media_type = 'text/csv; charset=utf-8'
            filename = f"Bao-cao-tuoi-no-AR-{cutoff.isoformat()}.csv"
        else:
            building_scope_label = 'Tất cả tòa nhà được phân quyền'
            if building_id is not None:
                b_obj = session.get(Building, building_id)
                building_scope_label = clean_text(b_obj.name if b_obj else str(building_id))
            bucket_scope_label = bucket_names.get(bucket, 'Tất cả nhóm tuổi nợ') if bucket else 'Tất cả nhóm tuổi nợ'
            filtered_outstanding_vnd = sum(int(item.get('outstanding_vnd') or 0) for item in rows)

            wb = Workbook()
            ws_summary = wb.active
            ws_summary.title = 'Tong_hop_tuoi_no'
            ws_summary.append(['Chỉ tiêu', 'Giá trị'])
            ws_summary.append(['Ngày chốt số liệu', cutoff.isoformat()])
            ws_summary.append(['Phạm vi tòa nhà', building_scope_label])
            ws_summary.append(['Bộ lọc nhóm tuổi nợ', bucket_scope_label])
            ws_summary.append(['Số hóa đơn xuất báo cáo', len(rows)])
            ws_summary.append(['Tổng còn phải thu theo bộ lọc (VND)', filtered_outstanding_vnd])
            ws_summary.append(['Dư sổ công nợ phạm vi tòa nhà (VND)', int(dataset['ledger_balance_vnd'])])
            ws_summary.append(['Tổng còn phải thu phạm vi tòa nhà (VND)', int(dataset['total_outstanding_vnd'])])
            ws_summary.append(['Tổng đang tranh chấp phạm vi tòa nhà (VND)', int(dataset['total_disputed_vnd'])])
            ws_summary.append(['Tiền thừa chưa bù trừ (VND)', int(dataset['open_credits_vnd'])])
            ws_summary.append([])
            ws_summary.append(['Nhóm tuổi nợ', 'Số tiền còn phải thu (VND)'])
            for b_key, b_label in bucket_names.items():
                ws_summary.append([b_label, int(dataset['aging'].get(b_key, 0))])

            ws_detail = wb.create_sheet('Chi_tiet_cong_no')
            ws_detail.append(detail_headers)
            for item in rows:
                net_collectible = max(0, int(item['outstanding_vnd']) - int(item['disputed_vnd']))
                ws_detail.append([
                    clean_text(item.get('building_name')),
                    clean_text(item.get('unit_number')),
                    clean_text(item.get('account_number')),
                    clean_text(item.get('invoice_number')),
                    str(item.get('issued_on') or ''),
                    str(item.get('due_on') or ''),
                    int(item.get('days_overdue') or 0),
                    clean_text(bucket_names.get(item['bucket'], item['bucket'])),
                    int(item.get('total_vnd') or 0),
                    int(item.get('outstanding_vnd') or 0),
                    int(item.get('disputed_vnd') or 0),
                    net_collectible,
                    clean_text(item.get('status')),
                ])

            ws_cases = wb.create_sheet('Ho_so_theo_doi')
            ws_cases.append(['Căn hộ', 'Số hóa đơn', 'Loại hồ sơ', 'Trạng thái', 'Số tiền (VND)', 'Hạn cam kết', 'Nội dung'])
            for c in filtered_cases:
                ws_cases.append([
                    clean_text(c.get('unit_number')),
                    clean_text(c.get('invoice_number')),
                    clean_text(c.get('kind')),
                    clean_text(c.get('status')),
                    int(c.get('amount_vnd') or 0),
                    str(c.get('due_on') or ''),
                    clean_text(c.get('reason')),
                ])
            out_stream = BytesIO()
            wb.save(out_stream)
            raw_bytes = out_stream.getvalue()
            media_type = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
            filename = f"Bao-cao-tuoi-no-AR-{cutoff.isoformat()}.xlsx"

        return Response(raw_bytes, media_type=media_type, headers={
            'Content-Disposition': f"attachment; filename*=UTF-8''{quote(filename, safe='')}",
            'Cache-Control': 'private, no-store',
            'X-Content-Type-Options': 'nosniff',
        })


@router.post('/ar/batch-reminders')
def create_batch_ar_reminders(
    body: ArBatchReminderInput,
    request: Request,
    context: UserContext = Depends(get_current_user_context),
    key: str = Header(..., alias='Idempotency-Key'),
):
    from datetime import timedelta
    from fastapi.encoders import jsonable_encoder
    from app.services.outbox import enqueue_notification
    from app.services.property import person_family
    from app.services.r2 import audit, idempotency_replay, lock_idempotency_key, remember_idempotency, validate_idempotency_key

    def _episode_people(session, snapshot):
        found = set()
        for episode in (snapshot or {}).get('episodes') or []:
            raw_pid = episode.get('person_id') if isinstance(episode, dict) else None
            if not raw_pid:
                continue
            try:
                parsed_pid = UUID(str(raw_pid))
            except (ValueError, TypeError):
                continue
            found.update(person_family(session, context.tenant_id, parsed_pid))
        return found

    payload = body.model_dump(mode='json')
    with request.app.state.database.get_session() as session:
        context.assert_role(*FINANCE)
        staff_conditions(context, BillingAccount, FINANCE)
        if body.building_id is not None:
            building_row = session.scalar(select(Building).where(
                Building.id == body.building_id,
                Building.site_id == context.assert_active_site(),
            ))
            if building_row is None:
                raise scope_not_found()
            context.assert_building_role(body.building_id, *FINANCE)
        if body.dry_run:
            validate_idempotency_key(key)
        else:
            lock_idempotency_key(session, context, operation='ar-case.batch-reminder', key=key)
            replay = idempotency_replay(session, context, operation='ar-case.batch-reminder', key=key, payload=payload)
            if replay is not None and replay.response_body is not None:
                replayed_items = replay.response_body.get('items') or []
                if replayed_items:
                    replay_inv_ids = [UUID(item['invoice_id']) for item in replayed_items if item.get('invoice_id')]
                    replay_buildings = set(session.scalars(select(BillingInvoice.building_id).where(
                        BillingInvoice.id.in_(replay_inv_ids),
                        *context.scope_conditions(BillingInvoice),
                    )).all())
                    if not replay_buildings:
                        raise scope_not_found()
                    for b_id in replay_buildings:
                        context.assert_building_role(b_id, *FINANCE)
                return replay.response_body

        dataset = _ar_dataset(session, context, building_id=body.building_id)
        cutoff = dataset['as_of']
        now = utc_now()
        cooldown_cutoff = now - timedelta(days=body.cooldown_days) if body.cooldown_days > 0 else None

        open_rows = [r for r in dataset['items'] if r['outstanding_vnd'] > 0 and r['status'] in ('ISSUED', 'PARTIALLY_PAID')]
        stage_rows = []
        for item in open_rows:
            if body.bucket is not None and item['bucket'] != body.bucket:
                continue
            due_on = item.get('due_on')
            if body.stage == 'DUE_SOON':
                if due_on is None or not (0 <= (due_on - cutoff).days <= body.due_within_days):
                    continue
            elif body.stage == 'OVERDUE':
                if due_on is None or (cutoff - due_on).days < body.min_days_overdue:
                    continue
            stage_rows.append(item)

        recent_reminded_ids = set()
        if cooldown_cutoff is not None and stage_rows:
            recent_reminded_ids = set(session.scalars(select(ArCase.invoice_id).where(
                ArCase.invoice_id.in_([r['id'] for r in stage_rows]),
                ArCase.kind == 'REMINDER',
                ArCase.created_at >= cooldown_cutoff,
            )).all())

        skipped_cooldown = 0
        skipped_disputed = 0
        skipped_missing_liability = 0
        scanned_count = 0
        reminded_items = []
        created_case_ids = []

        for item in stage_rows:
            if len(reminded_items) >= 100:
                break
            scanned_count += 1
            inv_id = item['id']
            if inv_id in recent_reminded_ids:
                skipped_cooldown += 1
                continue
            disputed_vnd = int(item.get('disputed_vnd') or 0)
            remind_vnd = int(item['outstanding_vnd']) if body.include_disputed else max(0, int(item['outstanding_vnd']) - disputed_vnd)
            if remind_vnd <= 0:
                skipped_disputed += 1
                continue

            if body.dry_run:
                people = _episode_people(session, item.get('responsibility_snapshot'))
                if not people:
                    skipped_missing_liability += 1
                    continue
                reminded_items.append({
                    'invoice_id': str(inv_id),
                    'invoice_number': item.get('invoice_number'),
                    'unit_number': item.get('unit_number'),
                    'building_name': item.get('building_name'),
                    'due_on': str(item.get('due_on') or ''),
                    'amount_vnd': remind_vnd,
                })
                continue

            try:
                with session.begin_nested():
                    # Canonical same-unit AR lock order matching create_ar: BillingAccount -> BillingInvoice -> Unit.
                    account = financial_record(session, context, BillingAccount, item['billing_account_id'])
                    invoice = financial_record(session, context, BillingInvoice, inv_id)
                    unit = unit_for(session, context, account.unit_id, 'finance', roles=FINANCE, lock=True)
                    if invoice.status not in {'ISSUED', 'PARTIALLY_PAID'} or invoice.outstanding_vnd <= 0:
                        continue
                    if cooldown_cutoff is not None:
                        already_reminded = session.scalar(select(ArCase.id).where(
                            ArCase.invoice_id == invoice.id,
                            ArCase.kind == 'REMINDER',
                            ArCase.created_at >= cooldown_cutoff,
                        ).limit(1))
                        if already_reminded is not None:
                            skipped_cooldown += 1
                            continue
                    fresh_disputed = int(session.scalar(select(func.coalesce(func.sum(ArCase.amount_vnd), 0)).where(
                        ArCase.invoice_id == invoice.id, ArCase.kind == 'DISPUTE', ArCase.status == 'OPEN',
                    )) or 0)
                    fresh_remind = int(invoice.outstanding_vnd) if body.include_disputed else max(0, int(invoice.outstanding_vnd) - fresh_disputed)
                    if fresh_remind <= 0:
                        skipped_disputed += 1
                        continue
                    people = _episode_people(session, invoice.responsibility_snapshot)
                    if not people:
                        skipped_missing_liability += 1
                        continue
                    case_row = ArCase(
                        **scope_values(context, unit),
                        invoice_id=invoice.id,
                        kind='REMINDER',
                        amount_vnd=fresh_remind,
                        reason=body.reason,
                        data={'include_disputed': body.include_disputed, 'batch_stage': body.stage},
                    )
                    session.add(case_row)
                    session.flush()
                    event(session, case_row, context.account_id, 'CREATE', body.reason)
                    for account_id in session.scalars(select(Account.id).where(
                        Account.person_id.in_(people),
                        Account.is_active.is_(True),
                        Account.tenant_id == context.tenant_id,
                    )):
                        enqueue_notification(
                            session, context, request,
                            event_type='DebtReminder',
                            resource_type='ArCase',
                            resource_id=case_row.id,
                            recipient_account_id=account_id,
                            template_code='PORTAL_UPDATE',
                            template_snapshot={
                                'title': 'Nhắc thanh toán',
                                'body': f'Hóa đơn {invoice.invoice_number}: {fresh_remind:,} VND. {body.reason}',
                                'unit_id': str(unit.id),
                            },
                        )
                    created_case_ids.append(str(case_row.id))
                    reminded_items.append({
                        'case_id': str(case_row.id),
                        'invoice_id': str(invoice.id),
                        'invoice_number': invoice.invoice_number,
                        'unit_number': unit.unit_number,
                        'due_on': str(invoice.due_on or ''),
                        'amount_vnd': fresh_remind,
                    })
            except AppError:
                skipped_missing_liability += 1

        response_payload = {
            'dry_run': body.dry_run,
            'stage': body.stage,
            'scanned_count': scanned_count,
            'eligible_count': len(reminded_items),
            'created_count': 0 if body.dry_run else len(created_case_ids),
            'total_reminded_vnd': sum(i['amount_vnd'] for i in reminded_items),
            'skipped_cooldown_count': skipped_cooldown,
            'skipped_disputed_count': skipped_disputed,
            'skipped_missing_liability_count': skipped_missing_liability,
            'created_case_ids': created_case_ids,
            'items': reminded_items,
        }
        if not body.dry_run:
            res_type = 'ArCase' if created_case_ids else ('Building' if body.building_id else 'Account')
            res_id = UUID(created_case_ids[0]) if created_case_ids else (body.building_id or context.account_id)
            audit(
                session, context, request,
                event_type='ArBatchRemindersSent',
                action='batch_reminder',
                resource_type=res_type,
                resource_id=res_id,
                building_id=body.building_id,
                after={'created_count': len(created_case_ids), 'total_reminded_vnd': response_payload['total_reminded_vnd']},
                reason=body.reason,
            )
            encoded = jsonable_encoder(response_payload)
            remember_idempotency(
                session, context,
                operation='ar-case.batch-reminder',
                key=key,
                payload=payload,
                resource_type=res_type,
                resource_id=res_id,
                response_status=200,
                response_body=encoded,
            )
            session.commit()
            return encoded
        return response_payload


@router.post('/ar',status_code=201)
def create_ar(body:ArInput,request:Request,context:UserContext=Depends(get_current_user_context),key:str=Header(...,alias='Idempotency-Key')):
    def execute(session):
        from app.services.portal_finance import business_date
        if resident(context):
            if body.kind=='REMINDER':raise AppError('ERR-FORBIDDEN','Nhắc nợ do kế toán lập.',403)
            initial=session.scalar(select(BillingInvoice).where(BillingInvoice.id==body.invoice_id,*context.scope_conditions(BillingInvoice)))
            if initial is None:raise scope_not_found()
            account=session.get(BillingAccount,initial.billing_account_id)
            unit=unit_for(session,context,account.unit_id,'finance',lock=True)
            invoice=session.scalar(select(BillingInvoice).where(BillingInvoice.id==initial.id).with_for_update())
        else:
            initial=financial_record(session,context,BillingInvoice,body.invoice_id,lock=False)
            account=financial_record(session,context,BillingAccount,initial.billing_account_id)
            invoice=financial_record(session,context,BillingInvoice,initial.id)
            unit=unit_for(session,context,account.unit_id,'finance',roles=FINANCE,lock=True)
        if invoice.status not in {'ISSUED','PARTIALLY_PAID'} or body.amount_vnd>invoice.outstanding_vnd:
            raise AppError('ERR-AR-AMOUNT','Hồ sơ vượt số nợ còn lại.',409)
        if body.invoice_item_id:
            item=session.scalar(select(BillingInvoiceItem).where(BillingInvoiceItem.id==body.invoice_item_id,BillingInvoiceItem.billing_invoice_id==invoice.id))
            if item is None:raise scope_not_found()
            if body.amount_vnd>item.amount_vnd:raise AppError('ERR-AR-AMOUNT','Tranh chấp vượt giá trị dòng.',409)
        disputed=session.scalar(select(func.coalesce(func.sum(ArCase.amount_vnd),0)).where(ArCase.invoice_id==invoice.id,ArCase.kind=='DISPUTE',ArCase.status=='OPEN')) or 0
        if body.kind=='DISPUTE' and disputed+body.amount_vnd>invoice.outstanding_vnd:raise AppError('ERR-AR-AMOUNT','Tranh chấp đang mở vượt số nợ.',409)
        if body.kind=='REMINDER':
            if body.include_disputed is None:raise AppError('ERR-AR-POLICY','Cần chọn có nhắc phần tranh chấp hay không.',422)
            if not body.include_disputed and body.amount_vnd>max(0,invoice.outstanding_vnd-disputed):raise AppError('ERR-AR-POLICY','Số nhắc gồm phần tranh chấp đã chọn loại trừ.',409)
        if body.kind=='PROMISE' and (body.due_on is None or body.due_on<business_date()):raise AppError('ERR-AR-DATE','Cam kết cần ngày trả hợp lệ.',422)
        row=ArCase(**scope_values(context,unit),invoice_id=invoice.id,invoice_item_id=body.invoice_item_id,
            kind=body.kind,amount_vnd=body.amount_vnd,due_on=body.due_on,reason=body.reason,data={'include_disputed':body.include_disputed})
        session.add(row);session.flush();event(session,row,context.account_id,'CREATE',body.reason)
        if body.kind=='REMINDER':
            from app.services.outbox import enqueue_notification
            from app.services.property import person_family
            people=set()
            for episode in invoice.responsibility_snapshot.get('episodes',[]):
                people.update(person_family(session,context.tenant_id,UUID(episode['person_id'])))
            if not people:raise AppError('ERR-LIABILITY-MISSING','Hóa đơn cũ chưa có căn cứ người chịu phí; xác minh trước khi gửi nhắc nợ.',409)
            for account_id in session.scalars(select(Account.id).where(Account.person_id.in_(people),Account.is_active.is_(True),Account.tenant_id==context.tenant_id)):
                enqueue_notification(session,context,request,event_type='DebtReminder',resource_type='ArCase',resource_id=row.id,
                    recipient_account_id=account_id,template_code='PORTAL_UPDATE',template_snapshot={'title':'Nhắc thanh toán','body':f'Hóa đơn {invoice.invoice_number}: {body.amount_vnd:,} VND. {body.reason}','unit_id':str(unit.id)})
        return row,'finance'
    return command(request,context,key,'ar-case.create',body.model_dump(mode='json'),execute,roles=FINANCE)


@router.post('/ar/{identifier}/actions')
def ar_action(identifier:UUID,body:PortalAction,request:Request,context:UserContext=Depends(get_current_user_context),key:str=Header(...,alias='Idempotency-Key')):
    def execute(session):
        context.assert_role(*FINANCE)
        row=scoped(session,context,ArCase,identifier,'finance',roles=FINANCE,own=False,lock=True)
        require_version(row.version,body.expected_version)
        if row.status!='OPEN' or body.action not in {'RESOLVE','REJECT','FULFILLED','BROKEN'} or not body.reason.strip():
            raise AppError('ERR-STATE-TRANSITION','Cần hồ sơ mở và lý do xử lý.',409)
        if body.action in {'FULFILLED','BROKEN'} and row.kind!='PROMISE':raise AppError('ERR-STATE-TRANSITION','Thao tác chỉ dành cam kết thanh toán.',409)
        row.status=body.action;row.version+=1;event(session,row,context.account_id,body.action,body.reason)
        return row,'finance'
    return command(request,context,key,'ar-case.action',{'id':str(identifier),**body.model_dump(mode='json')},execute,roles=FINANCE)


@router.get('/policies')
def policies(request:Request,context:UserContext=Depends(get_current_user_context)):return records(request,context,FinancePolicy)


@router.post('/policies',status_code=201)
def create_policy(body:PolicyInput,request:Request,context:UserContext=Depends(get_current_user_context),key:str=Header(...,alias='Idempotency-Key')):
    def execute(session):
        context.assert_role('admin','director')
        from app.models.site import Site
        session.scalar(select(Site).where(Site.id==context.assert_active_site()).with_for_update())
        if session.scalar(select(FinancePolicy.id).where(FinancePolicy.site_id==context.assert_active_site(),FinancePolicy.code==body.code)):
            raise AppError('ERR-POLICY-EXISTS','Chính sách đã tồn tại; cập nhật bằng phiên bản hiện tại.',409)
        row=FinancePolicy(**scope_values(context),code=body.code,purpose=body.purpose,
            data={'approval_roles':body.approval_roles,'max_amount_vnd':body.max_amount_vnd})
        session.add(row);return row,'finance'
    return command(request,context,key,'finance-policy.create',body.model_dump(mode='json'),execute,roles=FINANCE)


@router.post('/policies/{identifier}/actions')
def policy_action(identifier:UUID,body:PortalAction,request:Request,context:UserContext=Depends(get_current_user_context),key:str=Header(...,alias='Idempotency-Key')):
    def execute(session):
        context.assert_role('admin','director')
        row=scoped(session,context,FinancePolicy,identifier,'finance',roles=FINANCE,lock=True)
        require_version(row.version,body.expected_version)
        if body.action!='UPDATE' or not body.reason.strip():raise AppError('ERR-STATE-TRANSITION','Cần lý do cập nhật chính sách.',422)
        try:parsed=PolicyInput.model_validate({'code':row.code,'purpose':row.purpose,**body.data})
        except ValidationError:raise AppError('ERR-FINANCE-POLICY','Dữ liệu chính sách không hợp lệ.',422) from None
        row.purpose=parsed.purpose;row.data={'approval_roles':parsed.approval_roles,'max_amount_vnd':parsed.max_amount_vnd};row.version+=1
        event(session,row,context.account_id,'UPDATE',body.reason)
        return row,'finance'
    return command(request,context,key,'finance-policy.action',{'id':str(identifier),**body.model_dump(mode='json')},execute,roles=FINANCE)


@router.get('/delegations')
def delegations(request:Request,context:UserContext=Depends(get_current_user_context)):return records(request,context,ApprovalDelegation)


@router.post('/delegations',status_code=201)
def create_delegation(body:DelegationInput,request:Request,context:UserContext=Depends(get_current_user_context),key:str=Header(...,alias='Idempotency-Key')):
    def execute(session):
        context.assert_building_role(body.building_id,'admin','director')
        account=session.scalar(select(Account).where(Account.id==body.delegate_account_id,Account.tenant_id==context.tenant_id,Account.is_active.is_(True)))
        if account is None:raise scope_not_found()
        context_for_account(session,account,context.assert_active_site()).assert_building_role(body.building_id,*FINANCE)
        if body.delegate_account_id==context.account_id:raise AppError('ERR-DELEGATION','Không tự ủy nhiệm.',422)
        row=ApprovalDelegation(**scope_values(context,building_id=body.building_id),delegate_account_id=account.id,purpose=body.purpose,
            valid_from=body.valid_from,valid_to=body.valid_to)
        session.add(row);session.flush();event(session,row,context.account_id,'CREATE',body.reason)
        return row,'finance'
    return command(request,context,key,'approval-delegation.create',body.model_dump(mode='json'),execute,roles=FINANCE)


@router.post('/delegations/{identifier}/actions')
def delegation_action(identifier:UUID,body:PortalAction,request:Request,context:UserContext=Depends(get_current_user_context),key:str=Header(...,alias='Idempotency-Key')):
    def execute(session):
        row=scoped(session,context,ApprovalDelegation,identifier,'finance',roles=FINANCE,lock=True)
        context.assert_building_role(row.building_id,'admin','director');require_version(row.version,body.expected_version)
        if body.action!='REVOKE' or not body.reason.strip():raise AppError('ERR-STATE-TRANSITION','Cần lý do thu hồi ủy nhiệm.',422)
        row.revoked=True;row.version+=1;event(session,row,context.account_id,'REVOKE',body.reason)
        return row,'finance'
    return command(request,context,key,'approval-delegation.action',{'id':str(identifier),**body.model_dump(mode='json')},execute,roles=FINANCE)


@router.get('/periods/{identifier}/delta')
def period_delta(identifier:UUID,request:Request,context:UserContext=Depends(get_current_user_context)):
    with request.app.state.database.get_session() as session:
        period=financial_record(session,context,AccountingPeriod,identifier,lock=False)
        grants=session.scalars(select(FinanceCommand).where(FinanceCommand.period_id==period.id,FinanceCommand.kind=='PERIOD_REOPEN',FinanceCommand.status=='EXECUTED')).all()
        ledger=session.scalars(select(ArLedgerEntry).where(ArLedgerEntry.accounting_period_id==period.id)).all()
        return {'items':[{'command_id':g.id,'expires_at':g.data['expires_at'],'allowed_kinds':g.data['allowed_kinds'],
            'delta_entries':[view(e) for e in ledger if str(e.id) not in g.data.get('ledger_ids_before',[])],
            'delta_balance_vnd':sum(e.debit_vnd-e.credit_vnd for e in ledger if str(e.id) not in g.data.get('ledger_ids_before',[]))} for g in grants]}
