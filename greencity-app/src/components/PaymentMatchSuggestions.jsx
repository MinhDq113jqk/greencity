import React, { useEffect, useRef, useState } from 'react';
import { message as copyText, messageLocale, phrase } from '../preferences/messages.js';

const REASONS = {
  ACCOUNT_NUMBER: 'Khớp mã tài khoản phí',
  INVOICE_NUMBER: 'Khớp mã hóa đơn',
  UNIT_NUMBER: 'Khớp mã căn hộ',
  PERIOD: 'Khớp kỳ thu',
  EXACT_AMOUNT: 'Khớp số dư phải thu',
};

export function PaymentMatchSuggestions({ client, item, accountIds, disabled, onSelect }) {
  const [state, setState] = useState({ loading: false, result: null, error: '' });
  const pending = useRef(null);
  useEffect(() => () => pending.current?.abort(), [client]);

  const read = async () => {
    if (pending.current || disabled) return;
    const controller = new AbortController();
    pending.current = controller;
    setState({ loading: true, result: null, error: '' });
    try {
      const result = await client.suggestPaymentMatches(item.id, item.version, { signal: controller.signal });
      if (!controller.signal.aborted) setState({ loading: false, result, error: '' });
    } catch (error) {
      if (!controller.signal.aborted) {
        setState({ loading: false, result: null, error: error?.status === 409
          ? 'Khoản thu hoặc kỳ kế toán đã thay đổi. Hãy tải lại danh sách.'
          : 'Chưa lấy được gợi ý. Bạn vẫn có thể đối chiếu thủ công.' });
      }
    } finally {
      if (pending.current === controller) pending.current = null;
    }
  };

  const candidates = state.result?.candidates.filter(candidate => accountIds.has(candidate.billing_account_id));
  const formatVnd = value => new Intl.NumberFormat(messageLocale(), {
    style: 'currency', currency: 'VND', maximumFractionDigits: 0,
  }).format(value);

  return <div className="billing-match-suggestions">
    <button type="button" className="button-secondary" onClick={read} disabled={disabled || state.loading}>
      {copyText(state.loading ? 'Đang đối chiếu…' : 'Gợi ý tài khoản phí')}
    </button>
    {state.error && <p role="alert">{copyText(state.error)}</p>}
    {state.result && !candidates.length && <p role="status">{copyText(state.result.status === 'CONFLICTING_EVIDENCE'
      ? 'Các mã tham chiếu mâu thuẫn. Vui lòng kiểm tra chứng từ.'
      : 'Chưa đủ căn cứ để gợi ý tài khoản phí.')}</p>}
    {!!candidates?.length && <ul aria-label={copyText('Tài khoản phí được gợi ý')}>
      {candidates.map(candidate => <li key={candidate.billing_account_id}>
        <strong>{candidate.account_number} · {candidate.unit_number}</strong>
        <span>{candidate.reasons.map(reason => copyText(REASONS[reason])).join(' · ')}</span>
        {candidate.invoice && <span>{phrase('Hóa đơn {0} còn phải thu {1}', candidate.invoice.invoice_number,
          formatVnd(candidate.invoice.outstanding_vnd))}</span>}
        <button type="button" className="button-text" disabled={disabled}
          onClick={() => onSelect(candidate.billing_account_id)}>{phrase('Chọn tài khoản phí {0}', candidate.account_number)}</button>
      </li>)}
    </ul>}
  </div>;
}
