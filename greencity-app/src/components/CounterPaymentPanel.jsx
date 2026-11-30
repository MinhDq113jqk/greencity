import React, { useEffect, useRef, useState } from 'react';
import { Banknote, CheckCircle2, Search } from 'lucide-react';
import { errorMessage, message as copyText, messageLocale, phrase } from '../preferences/messages.js';
import { usePortalData } from './PortalPanels';
import { CounterAllocation, CounterReceiptHistory, RefundFollowUp, receiptStatus } from './CounterPaymentFollowUp';

const isOutstanding = invoice => ['ISSUED', 'PARTIALLY_PAID'].includes(invoice.status) && invoice.outstanding_vnd > 0;
const normalize = value => value?.trim().toUpperCase();
const currency = amount => new Intl.NumberFormat(messageLocale(), { style: 'currency', currency: 'VND' }).format(amount);
const dateTime = value => new Intl.DateTimeFormat(messageLocale(), {
  dateStyle: 'short', timeStyle: 'short', timeZone: 'Asia/Ho_Chi_Minh',
}).format(new Date(value));
const businessDay = date => new Intl.DateTimeFormat('sv-SE', {
  timeZone: 'Asia/Ho_Chi_Minh', year: 'numeric', month: '2-digit', day: '2-digit',
}).format(date);
const displayAccount = account => [account.unit_number, account.building_name, account.account_number].filter(Boolean).join(' · ');
const openPeriods = (periods, buildingId, day) => periods.filter(p => p.building_id === buildingId
  && ['OPEN', 'CLOSING'].includes(p.status) && p.period_start <= day && day <= p.period_end);

export function CounterPaymentPanel({ client, active = true, receiptRequest, onAllocate, onOpenProposal, onStartRefund, onOpenRefund }) {
  const [query, setQuery] = useState('');
  const [selection, setSelection] = useState(null);
  const [amountOverride, setAmount] = useState(null);
  const [method, setMethod] = useState('CASH');
  const [reference, setReference] = useState('');
  const [periodId, setPeriodId] = useState('');
  const [receipt, setReceipt] = useState(null);
  const [lookupCode, setLookupCode] = useState('');
  const [submitted, setSubmitted] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [retry, setRetry] = useState(false);
  const amountInput = useRef(null);
  const paymentHeading = useRef(null);
  const inFlight = useRef(false);
  const intent = useRef(null);
  const wasActive = useRef(active);
  const openedRequest = useRef(null);
  const lookup = usePortalData(client, '/finance/counter-lookup', { code: lookupCode }, Boolean(lookupCode));
  const matches = lookup.data?.matches || [];
  const account = selection ? matches.find(row => row.id === selection.accountId)
    : !lookup.data?.receipt_match && matches.length === 1 ? matches[0] : null;
  const selectedInvoice = selection?.invoiceId ?? account?.invoice_id;
  const trackingCode = receipt?.result.receipt_number || '';
  const tracking = usePortalData(client, '/finance/receipt-tracking', { code: trackingCode }, Boolean(trackingCode));
  const trackedPayment = tracking.data?.payments?.find(p => p.id === receipt?.result.id);
  const recordedPayment = receipt && (trackedPayment || receipt.result);
  const currentProposal = trackedPayment?.proposal || submitted;
  const accountInvoices = (account?.invoices || []).filter(isOutstanding);
  const targetInvoice = account?.invoices?.find(i => i.id === selectedInvoice);
  const quickInvoice = receipt?.invoiceId ? targetInvoice : (accountInvoices.length === 1 ? accountInvoices[0] : null);
  const hasActiveProposal = ['DRAFT', 'SUBMITTED', 'WAITING_INFO', 'APPROVED'].includes(currentProposal?.status);
  const outstanding = accountInvoices.reduce((total, invoice) => total + invoice.outstanding_vnd, 0);
  const outstandingForSelection = targetInvoice ? targetInvoice.outstanding_vnd : outstanding;
  const pending = account?.pending_count || 0;
  const periods = account?.periods || [];
  const candidates = openPeriods(periods, account?.building_id, businessDay(new Date()));
  const period = candidates.length === 1 ? candidates[0] : candidates.find(p => p.id === periodId);
  const canReceive = account?.status === 'ACTIVE' && (!selectedInvoice || targetInvoice && isOutstanding(targetInvoice));
  const amount = amountOverride ?? (outstandingForSelection > 0 ? String(outstandingForSelection) : '');
  const amountToSave = Number(amount);
  const validAmount = Number.isSafeInteger(amountToSave) && amountToSave > 0;
  const disabled = busy || retry;
  useEffect(() => {
    if (active && account && !amountInput.current?.disabled) amountInput.current?.focus();
  }, [active, account?.id, selectedInvoice]);
  useEffect(() => {
    if (active && !disabled && receiptRequest && openedRequest.current !== receiptRequest) {
      openedRequest.current = receiptRequest;
      wasActive.current = true;
      const code = normalize(receiptRequest.code || receiptRequest.receipt_number);
      setQuery(code);
      setReceipt(null);
      setSubmitted(null);
      resetSelection();
      if (lookupCode === code) lookup.refresh();
      else setLookupCode(code);
      paymentHeading.current?.focus({ preventScroll: true });
      paymentHeading.current?.scrollIntoView({ block: 'start' });
      return;
    }
    if (active && !wasActive.current && !disabled) {
      if (lookupCode) lookup.refresh();
      if (trackingCode) tracking.refresh();
    }
    wasActive.current = active;
  }, [active, lookupCode, trackingCode, disabled, receiptRequest]);

  function resetSelection() {
    setSelection(null);
    setAmount(null);
    setPeriodId('');
    setReference('');
    setError('');
  }

  function search(event) {
    event.preventDefault();
    if (disabled || lookup.loading || !query.trim()) return;
    const key = normalize(query);
    resetSelection();
    if (key === lookupCode) lookup.refresh();
    else setLookupCode(key);
  }

  function resume(payment) {
    const paymentAccount = matches.find(row => row.id === payment.billing_account_id);
    if (!paymentAccount) return;
    setSelection({ accountId: paymentAccount.id, invoiceId: null });
    setSubmitted(null);
    setReceipt({ result: payment, accountLabel: displayAccount(paymentAccount), invoiceId: null });
  }

  async function receive(event) {
    event.preventDefault();
    if (inFlight.current || lookup.loading && !retry) return;
    if (!retry) {
      const now = new Date();
      if (!canReceive || !period || !openPeriods(periods, account.building_id, businessDay(now)).some(p => p.id === period.id) || !validAmount
          || method === 'BANK_TRANSFER' && !reference.trim()) return;
      const key = crypto.randomUUID();
      const receiptNumber = 'QT-' + key;
      intent.current = {
        idempotencyKey: 'counter-' + key,
        accountLabel: displayAccount(account),
        invoiceId: selectedInvoice,
        payload: {
          billing_account_id: account.id,
          accounting_period_id: period.id,
          payment_source: method,
          source_reference: method === 'CASH' ? receiptNumber : reference.trim(),
          receipt_number: receiptNumber,
          amount_vnd: amountToSave,
          received_at: now.toISOString(),
        },
      };
    }
    const command = intent.current;
    inFlight.current = true;
    setBusy(true);
    setError('');
    try {
      const result = await client.createBillingPayment(command.payload, { idempotencyKey: command.idempotencyKey });
      setReceipt({ result, accountLabel: command.accountLabel, invoiceId: command.invoiceId });
      setRetry(false);
      intent.current = null;
      lookup.refresh();
    } catch (failure) {
      const uncertain = failure.code === 'ERR-NETWORK' || failure.code === 'ERR-INVALID-RESPONSE' || failure.status >= 500;
      setRetry(uncertain);
      setError(copyText(uncertain ? 'Chưa nhận được kết quả. Bấm kiểm tra lại để tiếp tục cùng khoản thu.' : errorMessage(failure))
        + (failure.correlationId ? phrase(' Mã đối chiếu: {0}', failure.correlationId) : ''));
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  }

  return <section className="surface counter-payment" aria-labelledby="counter-payment-title">
    <h2 id="counter-payment-title" ref={paymentHeading} tabIndex={-1}><Banknote size={21} aria-hidden="true" />{copyText('Thu tiền tại quầy')}</h2>
    {receipt ? <div className="counter-success">
      <div role="status"><p className="counter-success-title"><CheckCircle2 size={18} aria-hidden="true" />
        {receiptStatus(recordedPayment, currentProposal)}</p>
        <strong>{currency(recordedPayment.amount_vnd)}</strong>
        <p>{receipt.accountLabel}</p>
        <p>{copyText('Biên lai')} <b>{receipt.result.receipt_number}</b> · {dateTime(receipt.result.received_at)}</p>
      </div>
      <RefundFollowUp payment={recordedPayment} onStartRefund={onStartRefund} onOpenRefund={onOpenRefund} />
      <div className="counter-actions">
        {currentProposal && <button type="button" className="button-secondary"
          onClick={() => onOpenProposal(currentProposal.id)}>{copyText('Xem hồ sơ phân bổ')}</button>}
        {recordedPayment.status === 'RECEIVED' && !hasActiveProposal && !tracking.loading && <button type="button" className={quickInvoice ? 'button-secondary' : 'button-primary'} disabled={lookup.loading || outstandingForSelection <= 0
          || !!receipt.invoiceId && (!targetInvoice || !isOutstanding(targetInvoice))}
          onClick={() => onAllocate(recordedPayment, receipt.invoiceId ? [targetInvoice] : accountInvoices)}>{copyText('Mở đề nghị phân bổ')}</button>}
        <button type="button" className="button-secondary" onClick={() => {
          setReceipt(null); setQuery(''); setMethod('CASH'); setLookupCode(''); setSubmitted(null); resetSelection();
        }}>{copyText('Thu khoản khác')}</button>
        <button type="button" className="button-text" disabled={tracking.loading}
          onClick={() => { tracking.refresh(); lookup.refresh(); }}>{copyText('Làm mới tiến độ')}</button>
      </div>
      {submitted && <p role="status">{copyText('Đã trình duyệt phân bổ.')}</p>}
      {recordedPayment.status === 'RECEIVED' && quickInvoice && isOutstanding(quickInvoice) && !hasActiveProposal
        && !tracking.loading && !tracking.error && !lookup.loading && <CounterAllocation key={quickInvoice.id + ':' + quickInvoice.outstanding_vnd}
          client={client} payment={recordedPayment} invoice={quickInvoice} onSubmitted={row => {
            setSubmitted(row); tracking.refresh(); lookup.refresh();
          }} />}
      <CounterReceiptHistory tracking={tracking} client={client} hideReceipts />
    </div> : <>
      <form className="counter-search" onSubmit={search}>
        <label>{copyText('Mã căn hộ, tài khoản phí, số hóa đơn hoặc biên lai')}
          <input type="search" value={query} maxLength={120} autoComplete="off" disabled={disabled}
            onChange={e => { setQuery(e.target.value); setLookupCode(''); resetSelection(); }}
            placeholder={copyText('Nhập mã để tra cứu')} />
        </label>
        <button type="submit" className="button-secondary" disabled={disabled || lookup.loading || !query.trim()}>
          <Search size={16} aria-hidden="true" />{copyText('Tra cứu')}
        </button>
      </form>
      {lookup.data && !matches.length && !lookup.data.payments?.length && !lookup.data.invoices?.length &&
        <p role="status">{copyText('Không tìm thấy dữ liệu theo mã đã nhập.')}</p>}
      {!lookup.data?.receipt_match && matches.length > 1 && <div className="counter-results">
        <p role="status">{copyText('Có nhiều kết quả theo mã này. Chọn đúng tòa và căn cần thu.')}</p>
        {lookup.data.has_more && <p>{copyText('Nhập mã hóa đơn hoặc tài khoản phí để tìm chính xác hơn.')}</p>}
        {matches.map(row => <button key={row.id} type="button" className="button-secondary" disabled={disabled}
          aria-pressed={row.id === account?.id} onClick={() => { resetSelection(); setSelection({ accountId: row.id, invoiceId: row.invoice_id }); }}>
          {displayAccount(row)}{row.building_code ? ` (${row.building_code})` : ''}
        </button>)}
      </div>}
      <CounterReceiptHistory tracking={lookup} client={client} onResume={resume} onOpenProposal={onOpenProposal}
        onStartRefund={onStartRefund} onOpenRefund={onOpenRefund} />
      {account && <div className="counter-context">
        <div className="counter-context-heading">
          <div><h3>{displayAccount(account)}</h3>{account.status !== 'ACTIVE' && <p>{copyText('Tài khoản phí đang khóa hoặc đã đóng.')}</p>}</div>
          <div><span>{targetInvoice ? phrase('Còn phải thu của hóa đơn {0}', targetInvoice.invoice_number)
            : copyText('Còn phải thu của căn hộ')}</span><strong>{currency(outstandingForSelection)}</strong></div>
        </div>
        {pending > 0 && <p className="counter-notice">{phrase('Có {0} khoản thu đang chờ phân bổ. Đối chiếu trước khi nhận thêm tiền.', pending)}</p>}
        {targetInvoice && !isOutstanding(targetInvoice) && <p className="counter-notice">{copyText('Hóa đơn đã chọn không còn khoản phải thu.')}</p>}
        {accountInvoices.length > 0 && <ul className="counter-invoices" aria-label={copyText('Hóa đơn còn phải thu')}>
          {accountInvoices.map(invoice => <li key={invoice.id}>
            <button type="button" className="counter-invoice" disabled={disabled}
              aria-pressed={invoice.id === selectedInvoice} onClick={() => {
                setSelection({ accountId: account.id, invoiceId: invoice.id });
                setAmount(String(invoice.outstanding_vnd));
              }}>
              <strong>{invoice.invoice_number}</strong>
              <span>{invoice.due_on ? phrase('Hạn {0}', invoice.due_on.split('-').reverse().join('/')) : copyText('Chưa có hạn thanh toán')}</span>
              <b>{currency(invoice.outstanding_vnd)}</b>
            </button>
          </li>)}
        </ul>}
        <form className="counter-receive" onSubmit={receive}>
          <label>{copyText('Số tiền nhận (đồng)')}<input ref={amountInput} type="number" required min="1" step="1" value={amount}
            disabled={disabled || !canReceive} onChange={e => setAmount(e.target.value)} /></label>
          <label>{copyText('Phương thức thanh toán')}<select value={method} disabled={disabled || !canReceive}
            onChange={e => setMethod(e.target.value)}><option value="CASH">{copyText('Tiền mặt')}</option>
            <option value="BANK_TRANSFER">{copyText('Chuyển khoản')}</option></select></label>
          {method === 'BANK_TRANSFER' && <label>{copyText('Mã giao dịch chuyển khoản')}<input value={reference} required maxLength={120}
            disabled={disabled || !canReceive} onChange={e => setReference(e.target.value)} /></label>}
          {candidates.length > 1 && <label>{copyText('Kỳ kế toán')}<select value={periodId} required disabled={disabled}
            onChange={e => setPeriodId(e.target.value)}><option value="">{copyText('Chọn kỳ kế toán')}</option>
            {candidates.map(p => <option key={p.id} value={p.id}>{p.period_key}</option>)}</select></label>}
          <div className="counter-review">
            <p>{period ? phrase('Kỳ kế toán {0} · Biên lai và giờ nhận được ghi tự động.', period.period_key)
              : copyText(candidates.length ? 'Chọn kỳ kế toán để tiếp tục.' : 'Tòa nhà chưa có kỳ kế toán nhận giao dịch hôm nay.')}</p>
            {validAmount && canReceive && (amountToSave > outstandingForSelection ? <p className="counter-notice">
              {phrase('Khoản nhận vượt số phải thu {0}.', currency(amountToSave - outstandingForSelection))}</p>
              : <p>{phrase('Dự kiến còn phải thu sau phân bổ {0}.', currency(outstandingForSelection - amountToSave))}</p>)}
            <p>{copyText('Khoản thu chờ phân bổ sau khi ghi nhận. Công nợ hóa đơn cập nhật khi phân bổ được thực hiện.')}</p>
          </div>
          {error && <p role="alert" className="billing-error-summary">{error}</p>}
          <button className="button-primary" type="submit" aria-busy={busy} disabled={busy
            || (!retry && (!canReceive || !period || !validAmount || method === 'BANK_TRANSFER' && !reference.trim()))}>
            {copyText(busy ? 'Đang ghi nhận…' : retry ? 'Kiểm tra lại khoản thu' : 'Xác nhận đã nhận tiền')}
          </button>
        </form>
      </div>}
    </>}
  </section>;
}
