from decimal import Decimal
from io import BytesIO
import re
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile

from sqlalchemy import and_, func, select

from app.models.billing import BillingInvoice, OverpaymentCredit, Payment, PaymentAllocation
from app.models.financial_control import AllocationReversal, CreditUseAllocation

INVOICE_DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
WORD_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
XML_START = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'


def confirmed_invoice_amount():
    """Exclude write-offs and adjustments, and count previously paid credit applied to this invoice."""
    payment_confirmed = (
        Payment.billing_account_id == BillingInvoice.billing_account_id,
        Payment.status.in_(("PARTIALLY_ALLOCATED", "ALLOCATED", "OVERPAID")),
    )
    direct = select(func.coalesce(func.sum(PaymentAllocation.amount_vnd), 0)).join(
        Payment, Payment.id == PaymentAllocation.payment_id,
    ).where(
        PaymentAllocation.billing_invoice_id == BillingInvoice.id,
        *payment_confirmed,
        ~select(AllocationReversal.id).where(AllocationReversal.allocation_id == PaymentAllocation.id).exists(),
    ).correlate(BillingInvoice).scalar_subquery()
    prepaid = select(func.coalesce(func.sum(CreditUseAllocation.amount_vnd), 0)).join(
        OverpaymentCredit, OverpaymentCredit.id == CreditUseAllocation.credit_id,
    ).join(Payment, Payment.id == OverpaymentCredit.payment_id).where(
        CreditUseAllocation.invoice_id == BillingInvoice.id,
        OverpaymentCredit.status != "VOID",
        *payment_confirmed,
        ~select(AllocationReversal.id).where(AllocationReversal.credit_allocation_id == CreditUseAllocation.id).exists(),
    ).correlate(BillingInvoice).scalar_subquery()
    return direct + prepaid


def invoice_download_available(paid_amount):
    return and_(
        BillingInvoice.status == "PAID",
        BillingInvoice.outstanding_vnd == 0,
        BillingInvoice.issued_on.is_not(None),
        paid_amount > 0,
    )


def _paragraph(text, *, bold=False, size=23, align="left", before=0):
    # Remove characters disallowed by XML 1.0 from imported descriptions and names.
    text = escape(re.sub(r"[\x00-\x1f\ud800-\udfff\ufffe\uffff]", " ", str(text)))
    weight = "<w:b/>" if bold else ""
    return (
        f'<w:p><w:pPr><w:spacing w:before="{before}" w:after="110"/><w:jc w:val="{align}"/></w:pPr>'
        '<w:r><w:rPr><w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman"/>'
        f'<w:color w:val="000000"/>{weight}<w:sz w:val="{size}"/></w:rPr>'
        f'<w:t xml:space="preserve">{text}</w:t></w:r></w:p>'
    )


def _fee_table(items):
    widths = (680, 3440, 1120, 1000, 1640, 1780)
    headers = ("Số thứ tự", "Tên hàng hóa, dịch vụ", "Đơn vị tính", "Số lượng", "Đơn giá (đồng)", "Thành tiền (đồng)")
    rows = [headers]
    for item in items:
        snapshot = item.calculation_snapshot or {}
        description = {
            "UNIT_AREA_M2": "Phí quản lý theo diện tích",
            "FIXED_UNIT": "Phí quản lý theo căn",
        }.get(item.description, item.description)
        unit = {"UNIT_AREA_M2": "Mét vuông", "FIXED_UNIT": "Căn", "VEHICLE_MONTH": "Xe", "SERVICE_UNIT": "Lượt"}.get(item.basis, "—")
        quantity, rate = _number(item.basis_quantity), _number(item.unit_rate_vnd_snapshot)
        if item.basis_quantity * item.unit_rate_vnd_snapshot != item.amount_vnd:
            # A prorated, tiered, or rounded line already stores its final amount.
            unit, quantity, rate = "—", "—", "—"
        if snapshot.get("method") == "METER":
            unit = {"ELECTRICITY": "Kilôoát giờ", "WATER": "Mét khối"}.get(snapshot.get("commodity"), "—")
            quantity = _number(Decimal(snapshot["consumption"]))
            rate = _number(snapshot["unit_rate_vnd"])
        rows.append((str(item.line_number), description, unit, quantity, rate, _number(item.amount_vnd)))

    edges = ("top", "left", "bottom", "right", "insideH", "insideV")
    borders = "".join(f'<w:{edge} w:val="single" w:sz="6" w:color="7F7F7F"/>' for edge in edges)
    grid = "".join(f'<w:gridCol w:w="{width}"/>' for width in widths)
    rendered_rows = []
    for index, row in enumerate(rows):
        header = index == 0
        cells = "".join(
            f'<w:tc><w:tcPr><w:tcW w:w="{width}" w:type="dxa"/><w:vAlign w:val="center"/></w:tcPr>'
            f'{_paragraph(value, bold=header, size=21, align="left" if position == 1 else "center" if header or position < 4 else "right")}</w:tc>'
            for position, (width, value) in enumerate(zip(widths, row))
        )
        repeated = "<w:tblHeader/>" if header else ""
        rendered_rows.append(f"<w:tr><w:trPr><w:cantSplit/>{repeated}</w:trPr>{cells}</w:tr>")
    return (
        f'<w:tbl><w:tblPr><w:tblW w:w="{sum(widths)}" w:type="dxa"/><w:tblBorders>{borders}</w:tblBorders>'
        '<w:tblLayout w:type="fixed"/><w:tblCellMar>'
        '<w:top w:w="35" w:type="dxa"/><w:left w:w="65" w:type="dxa"/>'
        '<w:bottom w:w="35" w:type="dxa"/><w:right w:w="65" w:type="dxa"/>'
        '</w:tblCellMar></w:tblPr>'
        f'<w:tblGrid>{grid}</w:tblGrid>{"".join(rendered_rows)}</w:tbl>'
    )


def _number(value):
    return f"{value:,}".replace(",", " ").replace(".", ",").replace(" ", ".").removesuffix(",00")


def build_invoice_docx(invoice, items, *, period, issuer, site, building, unit, paid_amount):
    document = [
        _paragraph("BẢNG ĐỐI CHIẾU THANH TOÁN", bold=True, size=34, align="center"),
        _paragraph("Tài liệu nội bộ GreenCity, chỉ dùng để đối chiếu khoản phí và thanh toán.", align="center"),
        _paragraph(f"Mã khoản phí  {invoice.invoice_number}", bold=True, align="center"),
        _paragraph(f"Ngày ghi nhận khoản phí  {invoice.issued_on:%d/%m/%Y}", align="center"),
        _paragraph(f"Đơn vị quản lý  {issuer}"),
        _paragraph(f"Khu đô thị  {site}"),
        _paragraph(f"Căn hộ sử dụng dịch vụ  {unit} · {building}"),
        _paragraph(f"Kỳ tính phí  {period.period_start:%d/%m/%Y} đến {period.period_end:%d/%m/%Y}"),
    ]
    if invoice.due_on:
        document.append(_paragraph(f"Hạn thanh toán  {invoice.due_on:%d/%m/%Y}"))
    document.extend((
        _fee_table(items),
        _paragraph(f"Tổng tiền khoản phí  {_number(invoice.total_vnd)} đồng", bold=True, align="right", before=160),
        _paragraph(f"Tiền đã thanh toán và phân bổ  {_number(paid_amount)} đồng", align="right"),
        _paragraph(f"Còn phải trả  {_number(invoice.outstanding_vnd)} đồng", bold=True, align="right"),
        _paragraph("Trạng thái  Đã tất toán", bold=True, align="right"),
        _paragraph("Các dòng phí được lấy từ dữ liệu lưu tại thời điểm ghi nhận khoản phí.", size=20),
    ))
    content = (
        f'{XML_START}<w:document xmlns:w="{WORD_NS}"><w:body>{"".join(document)}'
        '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/>'
        '<w:pgMar w:top="1080" w:right="1120" w:bottom="1080" w:left="1120"/></w:sectPr></w:body></w:document>'
    )

    output = BytesIO()
    with ZipFile(output, "w", compression=ZIP_DEFLATED) as package:
        package.writestr("[Content_Types].xml", XML_START + """
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
</Types>""")
        package.writestr("_rels/.rels", XML_START + """
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>""")
        package.writestr("word/document.xml", content)
    return output.getvalue()
