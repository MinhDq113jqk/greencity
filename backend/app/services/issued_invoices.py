from datetime import date, datetime, UTC
from decimal import Decimal, InvalidOperation
import re
from xml.etree import ElementTree

from sqlalchemy import select, or_

from app.models.billing import BillingAccount, BillingInvoice, IssuedElectronicInvoice
from app.models.person import UnitPersonRelationship
from app.services.resident_portal import resident

INVOICE_FILE_TYPES = {"pdf": "application/pdf", "xml": "application/xml"}
MAX_INVOICE_FILE_BYTES = 10 * 1024 * 1024
PUBLISHED_BILLING_STATES = ("ISSUED", "PARTIALLY_PAID", "PAID")


def issued_invoice_conditions(context):
    conditions = [
        IssuedElectronicInvoice.billing_invoice_id == BillingInvoice.id,
        IssuedElectronicInvoice.withdrawn_at.is_(None),
        BillingInvoice.status.in_(PUBLISHED_BILLING_STATES),
        BillingInvoice.issued_on.is_not(None),
    ]
    if resident(context):
        conditions.append(IssuedElectronicInvoice.recipient_person_id == context.resident_person_id)
    return conditions


def electronic_invoice_available(context):
    return select(IssuedElectronicInvoice.billing_invoice_id).where(
        *issued_invoice_conditions(context),
    ).correlate(BillingInvoice).exists()


def _invoice_identity(xml_file, expected_seller_tax_id, expected_total):
    try:
        text = xml_file.decode("utf-8-sig")
        if "\x00" in text or "<!DOCTYPE" in text or "<!ENTITY" in text:
            raise ValueError
        root = ElementTree.fromstring(text)
        details = root.find("DLHDon") if root.tag == "HDon" else None
        if details is None:
            raise ValueError
        fields = {
            "seller_tax_id": details.findtext("NDHDon/NBan/MST", "").strip(),
            "form_code": details.findtext("TTChung/KHMSHDon", "").strip(),
            "series": details.findtext("TTChung/KHHDon", "").strip(),
            "invoice_number": details.findtext("TTChung/SHDon", "").strip(),
        }
        if any(not value or len(value) > 20 for value in fields.values()):
            raise ValueError
        if not re.fullmatch(r"[A-Z0-9]+", fields["series"]) or not re.fullmatch(r"[0-9]+", fields["invoice_number"]):
            raise ValueError
        issued_on = date.fromisoformat(details.findtext("TTChung/NLap", ""))
        total = Decimal(details.findtext("NDHDon/TToan/TgTTTBSo", ""))
    except (ValueError, ElementTree.ParseError, InvalidOperation):
        raise ValueError("XML thiếu thông tin hóa đơn hoặc sai cấu trúc tệp được hỗ trợ.") from None
    if fields["seller_tax_id"] != expected_seller_tax_id:
        raise ValueError("Mã số thuế người bán trong XML không khớp đơn vị phát hành đã đối chiếu.")
    if details.findtext("TTChung/DVTTe", "").strip() != "VND" or not total.is_finite() or total != expected_total:
        raise ValueError("Đơn vị tiền hoặc tổng tiền trên hóa đơn điện tử không khớp khoản phí.")
    return {**fields, "issued_on": issued_on}


def record_issued_invoice(session, invoice_id, *, billing_number, recipient_person_id, source,
                          seller_tax_id, xml_file, pdf_file):
    """Link a provider-exported pair after the operator verifies issuance and the intended recipient."""
    if not 0 < len(xml_file) <= MAX_INVOICE_FILE_BYTES or not 0 < len(pdf_file) <= MAX_INVOICE_FILE_BYTES:
        raise ValueError("Mỗi tệp hóa đơn phải có dung lượng từ 1 byte đến 10 MB.")
    if not pdf_file.startswith(b"%PDF-") or not pdf_file.rstrip().endswith(b"%%EOF"):
        raise ValueError("Tệp bản thể hiện không có định dạng PDF.")
    source = source.strip()
    if not source or len(source) > 80:
        raise ValueError("Tên hệ thống phát hành phải có từ 1 đến 80 ký tự.")
    row = session.execute(select(BillingInvoice, BillingAccount.unit_id).join(
        BillingAccount, BillingAccount.id == BillingInvoice.billing_account_id,
    ).where(BillingInvoice.id == invoice_id, BillingInvoice.invoice_number == billing_number,
            BillingInvoice.status.in_(PUBLISHED_BILLING_STATES),
            BillingInvoice.issued_on.is_not(None)).with_for_update(of=BillingInvoice)).one_or_none()
    if row is None:
        raise ValueError("Không tìm thấy khoản phí đã phát hành khớp định danh và số ghi nhận của GreenCity.")
    invoice, unit_id = row
    recipient = session.scalar(select(UnitPersonRelationship.id).where(
        UnitPersonRelationship.tenant_id == invoice.tenant_id,
        UnitPersonRelationship.site_id == invoice.site_id,
        UnitPersonRelationship.unit_id == unit_id,
        UnitPersonRelationship.person_id == recipient_person_id,
        UnitPersonRelationship.valid_from <= invoice.issued_on,
        or_(UnitPersonRelationship.valid_to.is_(None), UnitPersonRelationship.valid_to > invoice.issued_on),
    ).limit(1))
    if recipient is None:
        raise ValueError("Người nhận không có quan hệ với căn hộ tại ngày ghi nhận khoản phí.")
    identity = _invoice_identity(xml_file, seller_tax_id, invoice.total_vnd)
    existing = session.get(IssuedElectronicInvoice, invoice_id)
    if existing is not None:
        if (existing.withdrawn_at is None and existing.recipient_person_id == recipient_person_id
                and existing.source == source and existing.xml_file == xml_file and existing.pdf_file == pdf_file):
            return
        raise ValueError("Khoản phí đã có hồ sơ hóa đơn điện tử. Hãy đối soát trước khi xử lý thay đổi.")
    session.add(IssuedElectronicInvoice(billing_invoice_id=invoice_id, recipient_person_id=recipient_person_id,
                                        source=source, xml_file=xml_file, pdf_file=pdf_file, **identity))


def withdraw_issued_invoice(session, invoice_id, *, billing_number):
    """Stop portal delivery while retaining the issuer's files and prior link."""
    record = session.scalar(select(IssuedElectronicInvoice).join(
        BillingInvoice, BillingInvoice.id == IssuedElectronicInvoice.billing_invoice_id,
    ).where(BillingInvoice.id == invoice_id, BillingInvoice.invoice_number == billing_number).with_for_update())
    if record is None:
        raise ValueError("Không tìm thấy hồ sơ hóa đơn điện tử khớp khoản phí.")
    if record.withdrawn_at is None:
        record.withdrawn_at = datetime.now(UTC)
