from datetime import UTC, datetime, timedelta
from typing import Literal
from urllib.parse import quote
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response
import segno
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.core.exceptions import AppError
from app.core.policy import UserContext, context_for_account, get_current_user_context, scope_not_found
from app.models.account import Account
from app.models.billing import AccountingPeriod, BillingAccount, BillingInvoice, BillingInvoiceItem, IssuedElectronicInvoice, Payment
from app.models.building import Building
from app.models.resident_portal import PortalFeeSource, PortalFeeInterval, PortalFeePosting, PortalPaymentIntent
from app.models.site import Site
from app.models.tenant import Tenant
from app.schemas.resident_portal import IntentInput, FeePostInput, PortalAction, VietQrTransfer
from app.services.billing import allocate_payment, receive_payment_command
from app.services.invoice_export import (
    INVOICE_DOCX_TYPE, build_invoice_docx, confirmed_invoice_amount, invoice_download_available,
)
from app.services.issued_invoices import INVOICE_FILE_TYPES, electronic_invoice_available, issued_invoice_conditions
from app.services.portal_finance import post_fee_source, fee_calculation, calculation_hash
from app.services.r2 import audit, require_version, utc_now
from app.services.resident_portal import FINANCE, command, resident, scope_values, scoped, unit_for, view, visible_conditions
from app.services import vietqr, vnpay

router = APIRouter(prefix="/portal", tags=["Resident portal finance"])


@router.get("/fee-sources")
def fee_sources(request: Request, unit_id: UUID | None = None, context: UserContext = Depends(get_current_user_context)):
    with request.app.state.database.get_session() as session:
        conditions = list(visible_conditions(context, PortalFeeSource, "finance", roles=FINANCE))
        if unit_id:
            unit_for(session, context, unit_id, "finance", roles=FINANCE)
            conditions.append(PortalFeeSource.unit_id == unit_id)
        rows = session.scalars(select(PortalFeeSource).where(*conditions).order_by(PortalFeeSource.created_at.desc()).limit(200)).all()
        return {"items": [{**view(row), "intervals": [view(interval) for interval in session.scalars(select(PortalFeeInterval)
            .where(PortalFeeInterval.fee_source_id == row.id).order_by(PortalFeeInterval.starts_on, PortalFeeInterval.created_at, PortalFeeInterval.id))],
            "postings": [view(p) for p in session.scalars(select(PortalFeePosting)
            .where(PortalFeePosting.fee_source_id == row.id))]} for row in rows]}


@router.get("/fee-sources/{identifier}/preview")
def preview_fee(identifier: UUID, period_id: UUID, request: Request, context: UserContext = Depends(get_current_user_context)):
    with request.app.state.database.get_session() as session:
        initial = scoped(session, context, PortalFeeSource, identifier, "finance", roles=FINANCE)
        period = session.scalar(select(AccountingPeriod).where(AccountingPeriod.id == period_id,
            *context.scope_conditions(AccountingPeriod), AccountingPeriod.building_id == initial.building_id).with_for_update())
        if period is None:
            raise scope_not_found()
        # Match building billing runs: period precedes unit/account locks.
        unit_for(session, context, initial.unit_id, "finance", roles=FINANCE)
        source = scoped(session, context, PortalFeeSource, identifier, "finance", lock=True, roles=FINANCE)
        posting = session.scalar(select(PortalFeePosting).where(PortalFeePosting.fee_source_id == source.id,
            PortalFeePosting.period_id == period.id))
        if posting:
            line = session.scalar(select(BillingInvoiceItem).where(BillingInvoiceItem.billing_invoice_id == posting.invoice_id).limit(1))
            snapshot = line.calculation_snapshot or {"method": "LEGACY", "amount_vnd": line.amount_vnd, "segments": []}
        else:
            snapshot = fee_calculation(session, source, period)
        return {"source_version": source.version, "calculation": snapshot,
            "calculation_hash": calculation_hash(source, period, snapshot),
            "posted_invoice_id": str(posting.invoice_id) if posting else None}


@router.post("/fee-sources/{identifier}/post")
def post_fee(identifier: UUID, body: FeePostInput, request: Request, context: UserContext = Depends(get_current_user_context),
             key: str = Header(..., alias="Idempotency-Key")):
    def execute(session):
        context.assert_role(*FINANCE)
        initial = scoped(session, context, PortalFeeSource, identifier, "finance", roles=FINANCE)
        period = session.scalar(select(AccountingPeriod).where(AccountingPeriod.id == body.period_id,
            *context.scope_conditions(AccountingPeriod), AccountingPeriod.building_id == initial.building_id).with_for_update())
        if period is None:
            raise scope_not_found()
        unit_for(session, context, initial.unit_id, "finance", roles=FINANCE, lock=True)
        source = scoped(session, context, PortalFeeSource, identifier, "finance", lock=True, roles=FINANCE)
        require_version(source.version, body.expected_version)
        if period.status not in {'OPEN','CLOSING'}:
            raise AppError('ERR-ACCOUNTING-PERIOD-CLOSED','Kỳ không nhận bản tính mới.',409)
        from app.services.financial_control import prepare_source_review
        review = prepare_source_review(session, source, period, context.account_id, body.calculation_hash)
        return review, "finance"
    return command(request, context, key, "fee-source.post", {"id": str(identifier), **body.model_dump(mode="json")}, execute, roles=FINANCE)


def _invoice_document_query(context, unit_id):
    paid_amount = confirmed_invoice_amount()
    return select(
        BillingInvoice, AccountingPeriod, Tenant.name, Site.name, Building.name,
        paid_amount, invoice_download_available(paid_amount), electronic_invoice_available(context),
    ).select_from(BillingInvoice).join(
        BillingAccount, BillingAccount.id == BillingInvoice.billing_account_id,
    ).join(
        AccountingPeriod, AccountingPeriod.id == BillingInvoice.accounting_period_id,
    ).join(
        Tenant, Tenant.id == BillingInvoice.tenant_id,
    ).join(
        Site, Site.id == BillingInvoice.site_id,
    ).join(
        Building, Building.id == BillingInvoice.building_id,
    ).where(
        *context.scope_conditions(BillingInvoice),
        *context.scope_conditions(BillingAccount),
        BillingAccount.unit_id == unit_id,
        BillingInvoice.status != "DRAFT",
    )


def _invoice_lines(context):
    return select(BillingInvoiceItem).where(
        *context.scope_conditions(BillingInvoiceItem),
    ).order_by(BillingInvoiceItem.line_number)


@router.get("/invoices")
def invoices(request: Request, response: Response, unit_id: UUID,
             context: UserContext = Depends(get_current_user_context)):
    with request.app.state.database.get_session() as session:
        unit = unit_for(session, context, unit_id, "finance", roles=FINANCE)
        rows = session.execute(_invoice_document_query(context, unit.id)
            .order_by(BillingInvoice.created_at.desc()).limit(200)).all()
        lines = {}
        if rows:
            ids = [invoice.id for invoice, *_ in rows]
            for item in session.scalars(_invoice_lines(context).where(BillingInvoiceItem.billing_invoice_id.in_(ids))):
                lines.setdefault(item.billing_invoice_id, []).append(view(item))
        response.headers["Cache-Control"] = "private, no-store"
        return {"items": [{
            **view(invoice),
            "download_available": available,
            "electronic_invoice_available": electronic_available,
            "document_details": {
                "issuer": issuer, "site": site, "building": building, "unit_number": unit.unit_number,
                "period_start": period.period_start, "period_end": period.period_end,
                "paid_vnd": paid_amount,
            },
            "items": lines.get(invoice.id, []),
        } for invoice, period, issuer, site, building, paid_amount, available, electronic_available in rows]}


@router.get("/invoices/{invoice_id}/download", response_class=Response, responses={
    200: {"content": {media_type: {} for media_type in (INVOICE_DOCX_TYPE, *INVOICE_FILE_TYPES.values())}},
})
def download_invoice(invoice_id: UUID, unit_id: UUID, request: Request,
                     file_format: Literal["docx", "pdf", "xml"] = "docx",
                     context: UserContext = Depends(get_current_user_context)):
    with request.app.state.database.get_session() as session:
        unit = unit_for(session, context, unit_id, "finance", roles=FINANCE)
        invoice_query = _invoice_document_query(context, unit.id).where(
            BillingInvoice.id == invoice_id,
        )
        if file_format in INVOICE_FILE_TYPES:
            file_column = IssuedElectronicInvoice.pdf_file if file_format == "pdf" else IssuedElectronicInvoice.xml_file
            issued = session.execute(invoice_query.with_only_columns(
                IssuedElectronicInvoice.series, IssuedElectronicInvoice.invoice_number, file_column,
            ).join(
                IssuedElectronicInvoice, IssuedElectronicInvoice.billing_invoice_id == BillingInvoice.id,
            ).where(*issued_invoice_conditions(context))).one_or_none()
            if issued is None:
                raise scope_not_found()
            series, number, content = issued
            return _invoice_attachment(content, INVOICE_FILE_TYPES[file_format], f"Hoa-don-dien-tu-{series}-{number}.{file_format}")

        result = session.execute(invoice_query).one_or_none()
        if result is None:
            raise scope_not_found()
        invoice, period, issuer, site, building, amount, available, _ = result
        if not available:
            raise AppError("ERR-INVOICE-DOWNLOAD", "Có thể tải bảng đối chiếu sau khi khoản phí đã được tất toán và thanh toán đã được đối soát.", 409)

        items = session.scalars(_invoice_lines(context).where(
            BillingInvoiceItem.billing_invoice_id == invoice.id,
        )).all()
        content = build_invoice_docx(invoice, items, period=period, issuer=issuer, site=site,
                                     building=building, unit=unit.unit_number, paid_amount=amount)
        return _invoice_attachment(content, INVOICE_DOCX_TYPE, f"Bang-doi-chieu-{invoice.invoice_number}.docx")


def _invoice_attachment(content, media_type, filename):
    return Response(content, media_type=media_type, headers={
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename, safe='')}",
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
    })


def _payable_invoice_query(context, unit_ids, *columns):
    return select(*columns).select_from(BillingInvoice).join(
        BillingAccount, BillingAccount.id == BillingInvoice.billing_account_id,
    ).where(
        *context.scope_conditions(BillingInvoice),
        *context.scope_conditions(BillingAccount),
        BillingAccount.unit_id.in_(unit_ids),
        BillingInvoice.status.in_(("ISSUED", "PARTIALLY_PAID")),
        BillingInvoice.outstanding_vnd > 0,
    )


@router.get("/payment-reminders")
def payment_reminders(request: Request, response: Response,
                      context: UserContext = Depends(get_current_user_context)):
    if not resident(context):
        raise scope_not_found()
    response.headers["Cache-Control"] = "private, no-store"
    unit_ids = context.resident_units_for("payment")
    if not unit_ids:
        return {"items": []}
    with request.app.state.database.get_session() as session:
        query = _payable_invoice_query(
            context, unit_ids, BillingAccount.unit_id,
            func.sum(BillingInvoice.outstanding_vnd).label("outstanding_vnd"),
        ).group_by(BillingAccount.unit_id)
        return {"items": [{"unit_id": unit_id, "outstanding_vnd": int(amount)} for unit_id, amount in session.execute(query)]}


@router.get("/payable-invoices")
def payable_invoices(request: Request, response: Response, unit_id: UUID,
                     context: UserContext = Depends(get_current_user_context)):
    if not resident(context):
        raise scope_not_found()
    with request.app.state.database.get_session() as session:
        unit_for(session, context, unit_id, "payment")
        query = _payable_invoice_query(
            context, (unit_id,), BillingInvoice.id, BillingInvoice.invoice_number,
            BillingInvoice.due_on, BillingInvoice.outstanding_vnd, BillingInvoice.status,
        ).order_by(BillingInvoice.due_on, BillingInvoice.id).limit(200)
        rows = session.execute(query).mappings()
        response.headers["Cache-Control"] = "private, no-store"
        return {"items": [dict(row) for row in rows]}


@router.get("/payment-demo/{invoice_id}")
def timo_payment_demo(invoice_id: UUID, unit_id: UUID, request: Request, response: Response,
                      context: UserContext = Depends(get_current_user_context)):
    if not request.app.state.settings.timo_payment_demo_available or not resident(context):
        raise scope_not_found()
    with request.app.state.database.get_session() as session:
        unit_for(session, context, unit_id, "payment")
        amount = session.scalar(_payable_invoice_query(
            context, (unit_id,), BillingInvoice.outstanding_vnd,
        ).where(BillingInvoice.id == invoice_id))
    if amount is None:
        raise AppError("ERR-PAYMENT-INVOICE", "Không tìm thấy khoản phí còn phải trả. Hãy tải lại hóa đơn.", 404)
    reference = f"TIMO-{uuid4().hex[:10].upper()}"
    payload = f"GreenCity | Timo by BVBank | {amount} VND | {reference}"
    response.headers["Cache-Control"] = "private, no-store"
    return {
        "amount_vnd": amount,
        "reference": reference,
        "qr_image": segno.make_qr(payload).png_data_uri(scale=6, light="white", dark="black"),
    }


def _intent_conditions(context):
    if not resident(context):
        return visible_conditions(context, PortalPaymentIntent, "finance", roles=FINANCE)
    return (*context.scope_conditions(PortalPaymentIntent),
            PortalPaymentIntent.unit_id.in_(context.resident_units_for("payment")),
            PortalPaymentIntent.account_id == context.account_id)


def _payment_intent(session, context, identifier, *, lock=False):
    query = select(PortalPaymentIntent).where(PortalPaymentIntent.id == identifier, *_intent_conditions(context))
    row = session.scalar(query.with_for_update() if lock else query)
    if row is None:
        raise scope_not_found()
    return row


@router.get("/payment-intents")
def payment_intents(request: Request, unit_id: UUID | None = None, context: UserContext = Depends(get_current_user_context)):
    settings = request.app.state.settings
    configured = True
    try:
        vnpay.require_configuration(settings, context.tenant_id)
    except AppError:
        configured = False
    try:
        vietqr.require_configuration(settings, context.tenant_id)
        vietqr_configured = True
    except AppError:
        vietqr_configured = False
    with request.app.state.database.get_session() as session:
        conditions = list(_intent_conditions(context))
        if unit_id:
            unit_for(session, context, unit_id, "payment", roles=FINANCE)
            conditions.append(PortalPaymentIntent.unit_id == unit_id)
        return {"items": [view(row) for row in session.scalars(select(PortalPaymentIntent).where(*conditions)
            .order_by(PortalPaymentIntent.created_at.desc()).limit(200))],
            "provider": "VNPAY", "configured": configured, "vietqr_configured": vietqr_configured,
            "timo_demo_configured": resident(context) and settings.timo_payment_demo_available}


def _intent_invoice_ids(intent) -> list[UUID]:
    if intent.invoice_ids:
        return [UUID(str(item)) for item in intent.invoice_ids]
    return [intent.invoice_id]


def _intent_invoices(session, intent) -> list[BillingInvoice]:
    ids = _intent_invoice_ids(intent)
    rows = {row.id: row for row in session.scalars(select(BillingInvoice).where(BillingInvoice.id.in_(ids)))}
    return [rows[i] for i in ids if i in rows]


def _intent_is_payable(intent, invoices):
    if isinstance(invoices, BillingInvoice) or invoices is None:
        invoices = [invoices] if invoices is not None else []
    expected_ids = _intent_invoice_ids(intent)
    if intent.status != "PENDING" or intent.expires_at <= utc_now() or len(invoices) != len(expected_ids):
        return False
    if any(inv is None or inv.status not in {"ISSUED", "PARTIALLY_PAID"} or inv.outstanding_vnd <= 0 for inv in invoices):
        return False
    total_outstanding = sum(inv.outstanding_vnd for inv in invoices)
    if intent.allow_partial:
        return total_outstanding >= intent.amount_vnd
    return total_outstanding == intent.amount_vnd


@router.get("/payment-intents/{identifier}")
def payment_intent_status(identifier: UUID, request: Request, response: Response,
                          context: UserContext = Depends(get_current_user_context)):
    with request.app.state.database.get_session() as session:
        row = _payment_intent(session, context, identifier)
        invoices = _intent_invoices(session, row)
        result = view(row)
        if row.status == "PENDING" and row.expires_at <= utc_now():
            result["status"] = "EXPIRED"
        response.headers["Cache-Control"] = "private, no-store"
        return {**result, "payable": _intent_is_payable(row, invoices)}


@router.post("/payment-intents", status_code=201)
def create_intent(body: IntentInput, request: Request, response: Response, context: UserContext = Depends(get_current_user_context),
                  key: str = Header(..., alias="Idempotency-Key")):
    if not resident(context) or body.unit_id not in context.resident_units_for("payment"):
        raise scope_not_found()
    settings = request.app.state.settings
    use_vietqr = body.provider == "VIETQR"
    provider = vietqr if use_vietqr else vnpay
    provider.require_configuration(settings, context.tenant_id)
    service_account_id = settings.vietqr_service_account_id if use_vietqr else settings.vnpay_service_account_id
    ttl = settings.vietqr_intent_ttl_seconds if use_vietqr else settings.vnpay_intent_ttl_seconds
    def execute(session):
        unit = unit_for(session, context, body.unit_id, "payment", lock=True)
        if unit.id not in context.resident_units_for("finance"):
            # Recheck a delegated grant after locking the unit, also locked during revocation.
            actor = session.get(Account, context.account_id)
            if not actor or not actor.is_active or unit.id not in context_for_account(
                    session, actor, context.assert_active_site()).resident_units_for("payment"):
                raise scope_not_found()
        account = session.scalar(select(BillingAccount).where(BillingAccount.unit_id == unit.id,
            *context.scope_conditions(BillingAccount)).with_for_update())
        requested_ids = body.target_invoice_ids
        invoices = session.scalars(select(BillingInvoice).where(
            BillingInvoice.id.in_(requested_ids),
            *context.scope_conditions(BillingInvoice),
            BillingInvoice.billing_account_id == (account.id if account else None),
        ).order_by(
            BillingInvoice.due_on.asc().nulls_last(),
            BillingInvoice.issued_on.asc().nulls_last(),
            BillingInvoice.invoice_number.asc(),
            BillingInvoice.id.asc(),
        ).with_for_update()).all() if account else []
        if len(invoices) != len(requested_ids):
            raise scope_not_found()
        if any(inv.status not in {"ISSUED", "PARTIALLY_PAID"} or inv.outstanding_vnd <= 0 for inv in invoices):
            raise AppError("ERR-PAYMENT-INVOICE", "Hóa đơn không còn số tiền phải thanh toán.", 409)
        total_outstanding = sum(inv.outstanding_vnd for inv in invoices)
        if body.expected_amount_vnd is not None and total_outstanding != body.expected_amount_vnd:
            raise AppError("ERR-PAYMENT-AMOUNT-CHANGED", "Số tiền còn phải trả vừa thay đổi. Hãy tải lại hóa đơn.", 409)
        target_amount = body.amount_vnd if body.amount_vnd is not None else total_outstanding
        if target_amount > total_outstanding:
            raise AppError("ERR-PAYMENT-AMOUNT", "Số tiền thanh toán vượt tổng số còn phải trả của hóa đơn đã chọn.", 422)
        if not use_vietqr and target_amount > 9999999999:
            raise AppError("ERR-PAYMENT-AMOUNT", "Số tiền vượt giới hạn giao thức VNPay.", 422)
        service_account = session.get(Account, service_account_id)
        if not service_account or not service_account.is_active or service_account.tenant_id != context.tenant_id:
            raise AppError("ERR-PAYMENT-NOT-CONFIGURED", "Tài khoản dịch vụ thanh toán chưa sẵn sàng.", 503)
        context_for_account(session, service_account, context.assert_active_site()).assert_building_role(unit.building_id, *FINANCE)
        ordered_str_ids = [str(inv.id) for inv in invoices]
        requested_set = set(requested_ids)
        allow_partial = body.amount_vnd is not None and body.amount_vnd < total_outstanding
        active_intents = session.scalars(select(PortalPaymentIntent).where(
            PortalPaymentIntent.unit_id == unit.id,
            PortalPaymentIntent.status == "PENDING",
            PortalPaymentIntent.expires_at > utc_now(),
        ).order_by(PortalPaymentIntent.created_at.desc(), PortalPaymentIntent.id)).all()
        for pending in active_intents:
            pending_ids = _intent_invoice_ids(pending)
            if requested_set.intersection(pending_ids):
                if (pending.account_id != context.account_id
                        or [str(i) for i in pending_ids] != ordered_str_ids
                        or pending.amount_vnd != target_amount
                        or bool(pending.allow_partial) != allow_partial
                        or pending.provider != body.provider):
                    raise AppError("ERR-PAYMENT-PENDING", "Khoản phí đang có lệnh thanh toán. Vui lòng thử lại sau.", 409)
                return pending, "payment"
        row = PortalPaymentIntent(**scope_values(context, unit), invoice_id=invoices[0].id,
            invoice_ids=ordered_str_ids, allow_partial=allow_partial,
            provider=body.provider, reference=vietqr.order_reference() if use_vietqr else uuid4().hex,
            vietqr_bank_account=vietqr.secret_value(settings.vietqr_bank_account) if use_vietqr else None,
            amount_vnd=target_amount, expires_at=utc_now() + timedelta(seconds=ttl))
        session.add(row)
        return row, "payment"
    payload = body.model_dump(mode="json", exclude_defaults=True)
    result = command(request, context, key, "payment-intent.create", payload, execute, roles=FINANCE)
    with request.app.state.database.get_session() as session:
        row = _payment_intent(session, context, UUID(str(result["id"])), lock=use_vietqr)
        invoices = _intent_invoices(session, row)
        if not _intent_is_payable(row, invoices):
            raise AppError("ERR-PAYMENT-PENDING", "Lệnh thanh toán đã hết hiệu lực. Hãy tải lại để kiểm tra số tiền còn phải trả.", 409)
        if body.expected_amount_vnd is not None and sum(inv.outstanding_vnd for inv in invoices) != body.expected_amount_vnd:
            raise AppError("ERR-PAYMENT-AMOUNT-CHANGED", "Số tiền còn phải trả vừa thay đổi. Hãy tải lại hóa đơn.", 409)
        response.headers["Cache-Control"] = "private, no-store"
        if use_vietqr:
            if row.vietqr_bank_account != vietqr.secret_value(settings.vietqr_bank_account):
                raise AppError("ERR-PAYMENT-PENDING", "Tài khoản nhận tiền đã thay đổi. Vui lòng thử lại khi lệnh hết hạn.", 409)
            if not row.vietqr_payload:
                row.vietqr_payload = vietqr.generate_payload(row, settings)
                for inv in invoices:
                    session.refresh(inv)
                if not _intent_is_payable(row, invoices):
                    raise AppError("ERR-PAYMENT-PENDING", "Lệnh thanh toán đã hết hiệu lực. Hãy tải lại hóa đơn.", 409)
            image = segno.make_qr(row.vietqr_payload).png_data_uri(scale=6, light="white", dark="black")
            result = {**view(row), "qr_image": image, "transfer_content": row.reference, "payable": True}
            session.commit()
            return result
        return {**view(row), "payment_url": vnpay.payment_url(row, settings, request.client.host if request.client else "127.0.0.1")}


def _settle(session, intent, settings, *, period_id=None, actor_context=None):
    use_vietqr = intent.provider == "VIETQR"
    context = actor_context
    if context is None:
        actor_id = settings.vietqr_service_account_id if use_vietqr else settings.vnpay_service_account_id
        actor = session.scalar(select(Account).where(Account.id == actor_id,
            Account.tenant_id == intent.tenant_id, Account.is_active.is_(True)))
        if actor is None:
            raise AppError("ERR-PAYMENT-NOT-CONFIGURED", "Thiếu tài khoản dịch vụ thanh toán.", 503)
        context = context_for_account(session, actor, intent.site_id)
    context.assert_building_role(intent.building_id, *FINANCE)
    account = session.scalar(select(BillingAccount).where(BillingAccount.unit_id == intent.unit_id,
        BillingAccount.tenant_id == intent.tenant_id, BillingAccount.site_id == intent.site_id))
    if account is None:
        raise scope_not_found()
    clauses = [AccountingPeriod.tenant_id == intent.tenant_id, AccountingPeriod.site_id == intent.site_id,
        AccountingPeriod.building_id == intent.building_id, AccountingPeriod.status.in_(("OPEN", "CLOSING"))]
    if period_id:
        clauses.append(AccountingPeriod.id == period_id)
    else:
        received_on = intent.provider_received_at.astimezone(vnpay.VN_TIMEZONE).date()
        clauses.extend((AccountingPeriod.period_start <= received_on, AccountingPeriod.period_end >= received_on))
    periods = session.scalars(select(AccountingPeriod).where(*clauses).with_for_update()).all()
    if len(periods) != 1:
        raise AppError("ERR-PAYMENT-PERIOD", "Cần đối soát kỳ kế toán nhận tiền.", 409)
    session.refresh(account, with_for_update=True)
    payment = receive_payment_command(session, tenant_id=intent.tenant_id, site_id=intent.site_id,
        building_id=intent.building_id, period=periods[0], account=account, payment_source="GATEWAY",
        source_reference=f"{intent.provider}:{intent.provider_transaction}",
        receipt_number=("VQR-" + intent.reference) if use_vietqr else ("VP-" + intent.provider_transaction),
        amount_vnd=intent.provider_amount_vnd, received_at=intent.provider_received_at, actor_id=context.account_id)
    allocate_payment(session, payment, context.account_id, invoice_ids=_intent_invoice_ids(intent))
    intent.payment_id = payment.id; intent.status = "PAID"; intent.version += 1
    return context


def _vietqr_error(status, reason, message):
    return JSONResponse(status_code=status, content={
        "error": True, "errorReason": reason, "toastMessage": message, "object": None,
    }, headers={"Cache-Control": "no-store"})


@router.post("/payments/vietqr/api/token_generate")
def vietqr_token(request: Request, response: Response, authorization: str = Header(default="")):
    settings = request.app.state.settings
    try:
        vietqr.require_configuration(settings, settings.vietqr_tenant_id)
        token = vietqr.callback_token(settings, authorization)
    except AppError as error:
        return _vietqr_error(error.status_code, error.code, error.message)
    response.headers["Cache-Control"] = "no-store"
    return {"access_token": token, "token_type": "Bearer", "expires_in": vietqr.TOKEN_SECONDS}


@router.post("/payments/vietqr/bank/api/transaction-sync")
def vietqr_transaction_sync(body: VietQrTransfer, request: Request, authorization: str = Header(default="")):
    settings = request.app.state.settings
    try:
        vietqr.require_configuration(settings, settings.vietqr_tenant_id)
        vietqr.verify_callback(settings, authorization)
        if body.transType != "C":
            return _vietqr_error(400, "NOT_INCOMING", "Giao dịch cần là khoản tiền vào.")
        received_at = datetime.fromtimestamp(body.transactiontime / 1000, tz=UTC)
        with request.app.state.database.get_session() as session:
            row = session.scalar(select(PortalPaymentIntent).where(
                PortalPaymentIntent.reference == body.orderId,
                PortalPaymentIntent.tenant_id == settings.vietqr_tenant_id,
                PortalPaymentIntent.provider == "VIETQR",
            ).with_for_update())
            if row is None or row.vietqr_bank_account != body.bankaccount:
                return _vietqr_error(400, "ORDER_NOT_MATCHED", "Không tìm thấy lệnh khớp với tài khoản nhận tiền.")
            if not (row.created_at - timedelta(minutes=1) <= received_at <= utc_now() + timedelta(minutes=5)):
                return _vietqr_error(400, "INVALID_TIME", "Thời điểm nhận tiền không hợp lệ.")
            if row.provider_transaction:
                if (row.provider_transaction != body.transactionid or row.provider_amount_vnd != body.amount
                        or row.provider_received_at != received_at):
                    return _vietqr_error(409, "TRANSACTION_CONFLICT", "Lệnh này đã có giao dịch. Cần đối soát với VietQR.")
            else:
                row.provider_transaction = body.transactionid
                row.provider_amount_vnd = body.amount
                row.provider_received_at = received_at
                row.provider_code = "C"
                try:
                    with session.begin_nested():
                        if row.provider_amount_vnd != row.amount_vnd:
                            raise AppError("ERR-PAYMENT-AMOUNT", "Số tiền cần đối soát.", 409)
                        actor = _settle(session, row, settings)
                        audit(session, actor, request, event_type="VietQrPaymentConfirmed", action="confirm",
                            resource_type="PortalPaymentIntent", resource_id=row.id, building_id=row.building_id,
                            after={"payment_id": str(row.payment_id), "amount_vnd": row.amount_vnd})
                except AppError:
                    row.status = "RECONCILIATION"
                    row.version += 1
                session.commit()
            return {"error": False, "errorReason": None, "toastMessage": None,
                    "object": {"reftransactionid": str(row.id)}}
    except AppError as error:
        return _vietqr_error(error.status_code, error.code, error.message)
    except IntegrityError:
        return _vietqr_error(409, "TRANSACTION_CONFLICT", "Mã giao dịch đã gắn với lệnh khác.")


@router.get("/payments/vnpay/ipn", include_in_schema=True)
def vnpay_ipn(request: Request):
    settings = request.app.state.settings
    pairs = list(request.query_params.multi_items())
    parameters = dict(pairs)
    if (len(parameters) != len(pairs) or not settings.vnpay_enabled or not settings.vnpay_hash_secret
            or parameters.get("vnp_TmnCode") != settings.vnpay_tmn_code
            or not vnpay.verify(parameters, settings.vnpay_hash_secret.get_secret_value())):
        return {"RspCode": "97", "Message": "Invalid signature"}
    try:
        with request.app.state.database.get_session() as session:
            row = session.scalar(select(PortalPaymentIntent).where(
                PortalPaymentIntent.reference == parameters.get("vnp_TxnRef"),
                PortalPaymentIntent.provider == "VNPAY",
                PortalPaymentIntent.tenant_id == settings.vnpay_tenant_id).with_for_update())
            if row is None:
                return {"RspCode": "01", "Message": "Order not found"}
            amount = parameters.get("vnp_Amount", "")
            if not amount.isdigit() or len(amount) > 12 or not 0 < int(amount) or int(amount) % 100:
                return {"RspCode": "04", "Message": "Invalid amount"}
            if row.status == "PAID":
                return {"RspCode": "02", "Message": "Already confirmed"} if int(amount) == row.amount_vnd * 100 else {"RspCode": "04", "Message": "Invalid amount"}
            success = parameters.get("vnp_ResponseCode") == "00" and parameters.get("vnp_TransactionStatus") == "00"
            row.provider_code = parameters.get("vnp_ResponseCode", "99")[:20]
            if not success:
                if row.status == "PENDING":
                    row.status = "FAILED"; row.version += 1
                session.commit()
                return {"RspCode": "00", "Message": "Confirmed"}
            transaction = parameters.get("vnp_TransactionNo", "")
            if not transaction.isdigit() or len(transaction) > 50:
                return {"RspCode": "99", "Message": "Invalid transaction"}
            received_at = vnpay.payment_time(parameters.get("vnp_PayDate"))
            if received_at > utc_now() + timedelta(minutes=5):
                return {"RspCode": "99", "Message": "Invalid transaction date"}
            if row.provider_transaction and row.provider_transaction != transaction:
                return {"RspCode": "99", "Message": "Transaction conflict"}
            if row.provider_amount_vnd is not None and row.provider_amount_vnd != int(amount) // 100:
                return {"RspCode": "99", "Message": "Transaction conflict"}
            row.provider_transaction = transaction; row.provider_received_at = received_at
            row.provider_amount_vnd = int(amount) // 100
            if row.provider_amount_vnd != row.amount_vnd:
                row.status = "RECONCILIATION"; row.version += 1; session.commit()
                return {"RspCode": "04", "Message": "Invalid amount"}
            try:
                with session.begin_nested():
                    actor = _settle(session, row, settings)
                    audit(session, actor, request, event_type="VnpayPaymentConfirmed", action="confirm",
                        resource_type="PortalPaymentIntent", resource_id=row.id, building_id=row.building_id,
                        after={"payment_id": str(row.payment_id), "amount_vnd": row.amount_vnd})
            except AppError:
                row.status = "RECONCILIATION"; row.version += 1
            session.commit()
            return {"RspCode": "00", "Message": "Confirmed"}
    except (AppError, IntegrityError):
        return {"RspCode": "99", "Message": "Unable to confirm"}


@router.get("/payments/vnpay/return")
def vnpay_return(request: Request):
    # An authenticated portal read determines the balance; Return is informational.
    settings = request.app.state.settings
    pairs = list(request.query_params.multi_items())
    parameters = dict(pairs)
    if (len(parameters) != len(pairs) or not settings.vnpay_enabled
            or parameters.get("vnp_TmnCode") != settings.vnpay_tmn_code
            or not settings.vnpay_hash_secret or not vnpay.verify(parameters, settings.vnpay_hash_secret.get_secret_value())):
        raise AppError("ERR-PAYMENT-SIGNATURE", "Kết quả thanh toán không hợp lệ.", 400)
    return RedirectResponse(settings.portal_public_url.rstrip("/") + "/#/resident-payment", status_code=303)


@router.post("/payment-intents/{identifier}/query")
def query_intent(identifier: UUID, body: PortalAction, request: Request, context: UserContext = Depends(get_current_user_context)):
    settings = request.app.state.settings
    with request.app.state.database.get_session() as session:
        row = _payment_intent(session, context, identifier, lock=True)
        if row.provider != "VNPAY":
            raise AppError("ERR-PAYMENT-PROVIDER", "Lệnh này dùng VietQR và tự cập nhật khi nhận giao dịch.", 409)
        vnpay.require_configuration(settings, context.tenant_id)
        require_version(row.version, body.expected_version)
        if row.status == "PAID":
            return view(row)
        result = vnpay.call_transaction(settings, vnpay.transaction_request(row, settings, uuid4().hex))
        if not vnpay.verify_transaction_response(result, settings, row, "querydr"):
            raise AppError("ERR-PAYMENT-SIGNATURE", "Kết quả truy vấn VNPay không hợp lệ.", 502)
        amount = str(result.get("vnp_Amount", ""))
        if (result.get("vnp_ResponseCode") != "00" or result.get("vnp_TransactionStatus") != "00"
                or result.get("vnp_TransactionType") != "01"):
            return {**view(row), "query_status": "NOT_CONFIRMED"}
        if not amount.isdigit() or len(amount) > 12 or int(amount) <= 0 or int(amount) % 100:
            raise AppError("ERR-PAYMENT-AMOUNT", "Số tiền truy vấn không hợp lệ.", 502)
        transaction = str(result.get("vnp_TransactionNo", ""))
        if not transaction.isdigit() or len(transaction) > 15 or (row.provider_transaction and row.provider_transaction != transaction):
            raise AppError("ERR-PAYMENT-RECONCILIATION", "Giao dịch truy vấn không khớp.", 409)
        row.provider_transaction = transaction; row.provider_amount_vnd = int(amount) // 100
        row.provider_received_at = vnpay.payment_time(result.get("vnp_PayDate"))
        if row.provider_received_at > utc_now() + timedelta(minutes=5):
            raise AppError("ERR-PAYMENT-DATE", "Ngày giao dịch không hợp lệ.", 502)
        row.provider_code = "00"
        if row.provider_amount_vnd != row.amount_vnd:
            row.status = "RECONCILIATION"; row.version += 1
        else:
            try:
                with session.begin_nested():
                    _settle(session, row, settings)
            except AppError:
                row.status = "RECONCILIATION"; row.version += 1
        audit(session, context, request, event_type="VnpayPaymentQueried", action="query", resource_type="PortalPaymentIntent",
            resource_id=row.id, building_id=row.building_id, after={"status": row.status}, reason=body.reason)
        session.commit()
        return view(row)


@router.post("/payment-intents/{identifier}/reconcile")
def reconcile(identifier: UUID, body: PortalAction, request: Request,
              context: UserContext = Depends(get_current_user_context), key: str = Header(..., alias="Idempotency-Key")):
    def execute(session):
        context.assert_role(*FINANCE)
        row = scoped(session, context, PortalPaymentIntent, identifier, "finance", lock=True, roles=FINANCE)
        require_version(row.version, body.expected_version)
        if row.status != "RECONCILIATION" or not row.provider_transaction or not row.provider_received_at or not row.provider_amount_vnd:
            raise AppError("ERR-STATE-TRANSITION", "Không có xác nhận tiền hợp lệ để đối soát.", 409)
        try:
            period = UUID(str(body.data.get("period_id")))
        except ValueError:
            raise AppError("ERR-PAYMENT-PERIOD", "Cần chọn kỳ nhận tiền.", 422) from None
        _settle(session, row, request.app.state.settings, period_id=period, actor_context=context)
        return row, "finance"
    return command(request, context, key, "payment.reconcile", {"id": str(identifier), **body.model_dump(mode="json")}, execute, roles=FINANCE)
