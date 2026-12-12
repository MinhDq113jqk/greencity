from datetime import UTC, datetime, timedelta, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.core.policy import UserContext, get_current_user_context, scope_not_found
from app.models.billing import (
    ArLedgerEntry,
    BillingAccount,
    BillingInvoice,
    BillingInvoiceItem,
    IssuedElectronicInvoice,
    OverpaymentCredit,
    Payment,
    PaymentAllocation,
)
from app.models.financial_control import AllocationReversal, CreditUseAllocation
from app.schemas.resident_billing import (
    ResidentArBalanceView,
    ResidentBillingInvoiceItemView,
    ResidentBillingInvoiceListResponse,
    ResidentBillingInvoiceView,
    ResidentBillingSummaryResponse,
    ResidentPaymentListResponse,
    ResidentPaymentView,
)
from app.services.invoice_export import invoice_download_available
from app.services.issued_invoices import PUBLISHED_BILLING_STATES


router = APIRouter(tags=["R6 resident billing"])
VN_TIMEZONE = timezone(timedelta(hours=7))


def _assert_resident_scope(context: UserContext) -> None:
    context.assert_role("resident")
    context.assert_active_site()
    if context.resident_person_id is None or not context.resident_unit_ids:
        raise scope_not_found()


def _as_of_utc(as_of: datetime) -> datetime:
    if as_of.tzinfo is None or as_of.utcoffset() is None:
        raise AppError("ERR-AS-OF-TIMEZONE", "as_of phải bao gồm múi giờ.", 422)
    return as_of.astimezone(UTC)


def _resident_account_conditions(context: UserContext, unit_id: UUID | None = None):
    units = context.resident_units_for("finance")
    if not units or (unit_id is not None and unit_id not in units):
        raise scope_not_found()
    return (
        *context.scope_conditions(BillingAccount),
        BillingAccount.unit_id.in_((unit_id,) if unit_id else units),
    )


@router.get("/resident/billing/summary", response_model=ResidentBillingSummaryResponse)
def get_resident_billing_summary(
    request: Request,
    unit_id: UUID | None = None,
    as_of: datetime = Query(..., description="RFC3339 timestamp including a timezone."),
    current_user: UserContext = Depends(get_current_user_context),
):
    _assert_resident_scope(current_user)
    cutoff = _as_of_utc(as_of)
    with request.app.state.database.get_session() as session:
        rows = session.execute(select(
            BillingAccount.unit_id,
            func.coalesce(func.sum(ArLedgerEntry.debit_vnd - ArLedgerEntry.credit_vnd), 0).label("balance"),
        ).outerjoin(ArLedgerEntry, and_(
            ArLedgerEntry.billing_account_id == BillingAccount.id,
            *current_user.scope_conditions(ArLedgerEntry),
            ArLedgerEntry.effective_at <= cutoff,
        )).where(
            *_resident_account_conditions(current_user, unit_id),
        ).group_by(BillingAccount.id, BillingAccount.unit_id).order_by(
            BillingAccount.account_number, BillingAccount.id,
        )).all()
        items = [ResidentArBalanceView(unit_id=row.unit_id, ar_balance_vnd=int(row.balance)) for row in rows]
        return ResidentBillingSummaryResponse(
            as_of=cutoff,
            total_ar_balance_vnd=sum(item.ar_balance_vnd for item in items),
            items=items,
        )


def _resident_invoice_view(
    invoice: BillingInvoice, unit_id, items: list[BillingInvoiceItem], download_available: bool,
    electronic_available: bool,
) -> ResidentBillingInvoiceView:
    # issued_on is non-null because the only query that reaches this view filters it.
    if invoice.issued_on is None:
        raise scope_not_found()
    return ResidentBillingInvoiceView(
        id=invoice.id,
        unit_id=unit_id,
        invoice_number=invoice.invoice_number,
        issued_on=invoice.issued_on,
        due_on=invoice.due_on,
        total_vnd=invoice.total_vnd,
        download_available=download_available,
        electronic_invoice_available=electronic_available,
        items=[ResidentBillingInvoiceItemView(
            line_number=item.line_number,
            description=item.description,
            basis=item.basis,
            basis_quantity=float(item.basis_quantity),
            unit_rate_vnd_snapshot=item.unit_rate_vnd_snapshot,
            rounding_unit_vnd_snapshot=item.rounding_unit_vnd_snapshot,
            amount_vnd=item.amount_vnd,
        ) for item in items],
    )


@router.get("/resident/billing/invoices", response_model=ResidentBillingInvoiceListResponse)
def list_resident_billing_invoices(
    request: Request,
    unit_id: UUID | None = None,
    as_of: datetime = Query(..., description="RFC3339 timestamp including a timezone."),
    current_user: UserContext = Depends(get_current_user_context),
):
    _assert_resident_scope(current_user)
    cutoff = _as_of_utc(as_of)
    with request.app.state.database.get_session() as session:
        account_conditions = _resident_account_conditions(current_user, unit_id)
        resident_account_ids_subq = select(BillingAccount.id).where(*account_conditions)
        confirmed_statuses = ("PARTIALLY_ALLOCATED", "ALLOCATED", "OVERPAID")

        direct_paid_subq = (
            select(
                PaymentAllocation.billing_invoice_id.label("invoice_id"),
                Payment.billing_account_id.label("billing_account_id"),
                func.sum(PaymentAllocation.amount_vnd).label("direct_paid_vnd"),
            )
            .join(Payment, Payment.id == PaymentAllocation.payment_id)
            .outerjoin(AllocationReversal, AllocationReversal.allocation_id == PaymentAllocation.id)
            .where(
                Payment.billing_account_id.in_(resident_account_ids_subq),
                Payment.status.in_(confirmed_statuses),
                AllocationReversal.id.is_(None),
            )
            .group_by(PaymentAllocation.billing_invoice_id, Payment.billing_account_id)
            .subquery()
        )

        prepaid_subq = (
            select(
                CreditUseAllocation.invoice_id.label("invoice_id"),
                Payment.billing_account_id.label("billing_account_id"),
                func.sum(CreditUseAllocation.amount_vnd).label("prepaid_vnd"),
            )
            .join(OverpaymentCredit, OverpaymentCredit.id == CreditUseAllocation.credit_id)
            .join(Payment, Payment.id == OverpaymentCredit.payment_id)
            .outerjoin(AllocationReversal, AllocationReversal.credit_allocation_id == CreditUseAllocation.id)
            .where(
                Payment.billing_account_id.in_(resident_account_ids_subq),
                OverpaymentCredit.status != "VOID",
                Payment.status.in_(confirmed_statuses),
                AllocationReversal.id.is_(None),
            )
            .group_by(CreditUseAllocation.invoice_id, Payment.billing_account_id)
            .subquery()
        )

        einv_subq = (
            select(IssuedElectronicInvoice.billing_invoice_id.label("invoice_id"))
            .where(
                IssuedElectronicInvoice.withdrawn_at.is_(None),
                IssuedElectronicInvoice.recipient_person_id == current_user.resident_person_id,
            )
            .group_by(IssuedElectronicInvoice.billing_invoice_id)
            .subquery()
        )

        paid_total_expr = func.coalesce(direct_paid_subq.c.direct_paid_vnd, 0) + func.coalesce(
            prepaid_subq.c.prepaid_vnd, 0
        )
        downloadable = invoice_download_available(paid_total_expr)
        electronic_available = and_(
            einv_subq.c.invoice_id.is_not(None),
            BillingInvoice.status.in_(PUBLISHED_BILLING_STATES),
            BillingInvoice.issued_on.is_not(None),
        )

        rows = session.execute(
            select(
                BillingInvoice,
                BillingAccount.unit_id,
                downloadable,
                electronic_available,
            )
            .join(
                BillingAccount,
                and_(
                    BillingAccount.id == BillingInvoice.billing_account_id,
                    BillingAccount.building_id == BillingInvoice.building_id,
                ),
            )
            .outerjoin(
                direct_paid_subq,
                and_(
                    direct_paid_subq.c.invoice_id == BillingInvoice.id,
                    direct_paid_subq.c.billing_account_id == BillingInvoice.billing_account_id,
                ),
            )
            .outerjoin(
                prepaid_subq,
                and_(
                    prepaid_subq.c.invoice_id == BillingInvoice.id,
                    prepaid_subq.c.billing_account_id == BillingInvoice.billing_account_id,
                ),
            )
            .outerjoin(
                einv_subq,
                einv_subq.c.invoice_id == BillingInvoice.id,
            )
            .where(
                *current_user.scope_conditions(BillingInvoice),
                *account_conditions,
                BillingInvoice.status.not_in(("DRAFT", "VOID")),
                BillingInvoice.issued_on.is_not(None),
                # Invoices retain a Vietnam business date rather than an issuance timestamp.
                # Cutoff day semantics therefore use Vietnam local calendar date; AR stays timestamp exact.
                BillingInvoice.issued_on <= cutoff.astimezone(VN_TIMEZONE).date(),
            )
            .order_by(
                BillingInvoice.issued_on.desc(),
                BillingInvoice.invoice_number.desc(),
                BillingInvoice.id.desc(),
            )
        ).all()
        invoice_ids = [invoice.id for invoice, *_ in rows]
        items_by_invoice: dict = {invoice_id: [] for invoice_id in invoice_ids}
        if invoice_ids:
            items = session.scalars(select(BillingInvoiceItem).where(
                *current_user.scope_conditions(BillingInvoiceItem),
                BillingInvoiceItem.billing_invoice_id.in_(invoice_ids),
            ).order_by(BillingInvoiceItem.billing_invoice_id, BillingInvoiceItem.line_number)).all()
            for item in items:
                items_by_invoice[item.billing_invoice_id].append(item)
        return ResidentBillingInvoiceListResponse(
            as_of=cutoff,
            items=[_resident_invoice_view(invoice, unit_id, items_by_invoice[invoice.id], bool(available), bool(elec_avail))
                   for invoice, unit_id, available, elec_avail in rows],
        )


@router.get("/resident/billing/payments", response_model=ResidentPaymentListResponse)
def list_resident_payments(
    request: Request,
    unit_id: UUID | None = None,
    as_of: datetime = Query(..., description="RFC3339 timestamp including a timezone."),
    current_user: UserContext = Depends(get_current_user_context),
):
    _assert_resident_scope(current_user)
    cutoff = _as_of_utc(as_of)
    with request.app.state.database.get_session() as session:
        rows = session.execute(select(Payment, BillingAccount.unit_id).join(
            BillingAccount, and_(
                BillingAccount.id == Payment.billing_account_id,
                BillingAccount.building_id == Payment.building_id,
            ),
        ).where(
            *current_user.scope_conditions(Payment),
            *_resident_account_conditions(current_user, unit_id),
            Payment.received_at <= cutoff,
        ).order_by(Payment.received_at.desc(), Payment.id.desc())).all()
        return ResidentPaymentListResponse(
            as_of=cutoff,
            items=[ResidentPaymentView(
                id=payment.id,
                unit_id=unit_id,
                payment_source=payment.payment_source,
                receipt_number=payment.receipt_number,
                amount_vnd=payment.amount_vnd,
                received_at=payment.received_at,
                processing_status=(payment.status if payment.payment_source != "GATEWAY"
                                   and payment.updated_at <= cutoff else None),
            ) for payment, unit_id in rows],
        )
