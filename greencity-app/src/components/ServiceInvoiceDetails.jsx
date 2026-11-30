import React from 'react';
import { formatNumber, message as copyText, messageLocale, phrase } from '../preferences/messages.js';

const basisNames = {
  UNIT_AREA_M2: 'Phí quản lý theo diện tích',
  FIXED_UNIT: 'Phí quản lý theo căn',
  VEHICLE_MONTH: 'Phí trông giữ phương tiện',
};
const basisUnits = {
  UNIT_AREA_M2: 'Mét vuông',
  FIXED_UNIT: 'Căn hộ',
  VEHICLE_MONTH: 'Xe',
  SERVICE_UNIT: 'Lượt',
  PENDING_CHARGE: 'Khoản',
};
const meterUnits = { ELECTRICITY: 'Kilôoát giờ', WATER: 'Mét khối' };

function date(value) {
  if (!value) return '';
  return new Intl.DateTimeFormat(messageLocale(), {
    day: '2-digit', month: '2-digit', year: 'numeric', timeZone: 'UTC',
  }).format(new Date(value));
}

function number(value) {
  if (value == null || value === '') return '—';
  return formatNumber(typeof value === 'string' && /^\d+$/.test(value) ? BigInt(value) : Number(value));
}

function invoiceLine(item) {
  const snapshot = item.calculation_snapshot || {};
  const description = item.description?.trim();
  const isBasisCode = description?.toUpperCase().replace(/\s+/g, '_') === item.basis;
  const name = !description || isBasisCode ? basisNames[item.basis] || 'Khoản phí dịch vụ' : description;
  const metered = snapshot.method === 'METER';
  return {
    name,
    unit: metered ? meterUnits[snapshot.commodity] || snapshot.uom : basisUnits[item.basis],
    quantity: metered ? snapshot.consumption : item.basis_quantity,
    rate: metered ? snapshot.unit_rate_vnd : item.unit_rate_vnd_snapshot,
    reading: metered ? snapshot.value : null,
    amount: item.amount_vnd,
  };
}

export function ServiceInvoiceDetails({ invoice, initiallyOpen = false }) {
  const details = invoice.document_details || {};
  const unit = [details.unit_number, details.building].filter(Boolean).join(' · ');
  const period = details.period_start && details.period_end
    ? phrase('{0} đến {1}', date(details.period_start), date(details.period_end)) : '';
  const fields = [
    ['Đơn vị quản lý', details.issuer],
    ['Khu đô thị', details.site],
    ['Căn hộ sử dụng dịch vụ', unit],
    ['Kỳ tính phí', period],
    ['Ngày phát hành', date(invoice.issued_on)],
    ['Hạn thanh toán', date(invoice.due_on)],
  ].filter(([, value]) => value);
  const lines = (invoice.items || []).map((item, index) => ({
    ...invoiceLine(item), lineNumber: item.line_number ?? index + 1,
  }));
  const adjusted = lines.some(line => line.quantity != null && line.rate != null
    && Math.abs(Number(line.quantity) * Number(line.rate) - Number(line.amount)) >= 0.01);

  return <details className="service-invoice" open={initiallyOpen || undefined}>
    <summary>{copyText('Hóa đơn chi tiết')}</summary>
    {fields.length > 0 && <dl className="service-invoice-facts">{fields.map(([label, value]) =>
      <div key={label}><dt>{copyText(label)}</dt><dd>{value}</dd></div>)}</dl>}
    {lines.length > 0 ? <>
      <div className="service-invoice-table" role="region" tabIndex={0} aria-label={copyText('Bảng chi tiết hóa đơn')}>
        <table>
          <thead><tr>
            {['Số thứ tự', 'Tên hàng hóa, dịch vụ', 'Đơn vị tính', 'Số lượng', 'Đơn giá (đồng)', 'Thành tiền (đồng)']
              .map((label, index) => <th key={label} scope="col" className={index >= 3 ? 'numeric' : undefined}>{copyText(label)}</th>)}
          </tr></thead>
          <tbody>{lines.map(line => <tr key={line.lineNumber}>
            <td>{line.lineNumber}</td>
            <th scope="row">
              {copyText(line.name)}
              {line.reading != null && <span>{phrase('Chỉ số ghi nhận {0}', number(line.reading))}</span>}
            </th>
            <td>{copyText(line.unit) || '—'}</td>
            <td className="numeric">{number(line.quantity)}</td>
            <td className="numeric">{number(line.rate)}</td>
            <td className="numeric">{number(line.amount)}</td>
          </tr>)}</tbody>
        </table>
      </div>
      {adjusted && <p className="service-invoice-note">{copyText('Thành tiền theo hóa đơn đã phát hành, có tính đến thời gian sử dụng, miễn giảm hoặc làm tròn nếu áp dụng.')}</p>}
    </> : <p>{copyText('Chưa có chi tiết các khoản phí trên hóa đơn này.')}</p>}
    <dl className="service-invoice-totals">
      <div><dt>{copyText('Tổng tiền hóa đơn')}</dt><dd>{phrase('{0} đồng', number(invoice.total_vnd))}</dd></div>
      {details.paid_vnd != null && <div>
        <dt>{copyText('Đã thanh toán và phân bổ')}</dt><dd>{phrase('{0} đồng', number(details.paid_vnd))}</dd>
      </div>}
      <div><dt><strong>{copyText('Còn phải trả')}</strong></dt><dd><strong>{phrase('{0} đồng', number(invoice.outstanding_vnd))}</strong></dd></div>
    </dl>
  </details>;
}
