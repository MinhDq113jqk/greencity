import { messageLocale, message as copyText, phrase } from "../preferences/messages.js";
import React from 'react';

const money = value => `${new Intl.NumberFormat(messageLocale()).format(value)} đ`;

export function FeeCalculationDetails({ calculation }) {
  if (!calculation?.method || calculation.method === 'LEGACY') return null;
  const segments = calculation.line_key
    ? calculation.segments?.filter(row => row.key === calculation.line_key)
    : calculation.segments;
  return <details className="portal-terms">
    <summary>{copyText("Căn cứ tính phí")}</summary>
    {calculation.method === 'ONE_TIME' ? <p>{copyText("Khoản phí một lần: ")}{money(calculation.amount_vnd)}.</p> : <>
      <p>{phrase("Kỳ {0} → {1}: {2} ngày.", calculation.period_start, calculation.period_end, calculation.period_days)}</p>
      <ul>{segments?.map(row => <li key={row.key}>{phrase("Từ {0} đến trước {1}: {2}/{3} ngày, ", row.starts_on, row.ends_on, row.days, calculation.period_days)}{' '}{phrase("{0} × ", row.quantity)}{money(row.rate_vnd)}{phrase(" × {0}/{1}. ", row.days, calculation.period_days)}</li>)}</ul>
      <p>{copyText("Thành tiền: ")}{money(calculation.line_amount_vnd ?? calculation.amount_vnd)}{copyText(". Các khoảng cùng đơn vị làm tròn được cộng trước khi làm tròn.")}</p>
      <p>{phrase("Đơn vị làm tròn: {0}. Làm tròn đến đơn vị gần nhất; phần đúng nửa đơn vị được làm tròn lên.", calculation.rounding_groups?.map(row => money(row.rounding_unit_vnd)).join(', '))}</p>
    </>}
  </details>;
}
