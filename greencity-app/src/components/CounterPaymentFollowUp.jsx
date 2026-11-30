import React, { useEffect, useState } from 'react';
import { codeLabel, message as copyText, phrase } from '../preferences/messages.js';
import { InvoiceDownloads } from './PortalExtraPanels';
import { money, State, usePortalCommand } from './PortalPanels';

const proposalStatuses = {
  DRAFT: 'Đề nghị đang soạn', SUBMITTED: 'Chờ duyệt phân bổ', WAITING_INFO: 'Cần bổ sung hồ sơ',
  APPROVED: 'Chờ ghi nhận phân bổ', EXECUTED: 'Đã ghi nhận phân bổ',
};
const refundStatuses = {
  DRAFT: 'Đề nghị hoàn tiền đang soạn', SUBMITTED: 'Chờ duyệt hoàn tiền', WAITING_INFO: 'Cần bổ sung đề nghị hoàn tiền',
  APPROVED: 'Đã duyệt hoàn tiền', RECONCILIATION: 'Chờ đối soát', EXECUTED: 'Đã hoàn',
  REJECTED: 'Đã từ chối hoàn tiền', CANCELLED: 'Đã hủy đề nghị hoàn tiền',
};

export function RefundFollowUp({ payment, onStartRefund, onOpenRefund }) {
  const refund = payment.refund;
  if (!refund) return null;
  const proposal = refund.proposal;
  const active = ['DRAFT', 'SUBMITTED', 'WAITING_INFO', 'APPROVED', 'RECONCILIATION'].includes(proposal?.status);
  return <>
    <p>{phrase('Tiền thừa còn lại {0}', money(refund.remaining_vnd))}</p>
    {proposal && <p><strong>{copyText(refundStatuses[proposal.status])}</strong> · {money(proposal.amount_vnd)}</p>}
    <div className="counter-actions">
      {proposal && onOpenRefund && <button type="button" className={active ? 'button-primary' : 'button-secondary'}
        onClick={() => onOpenRefund(proposal.id)}>{copyText('Xem hồ sơ hoàn tiền')}</button>}
      {!active && refund.remaining_vnd > 0 && onStartRefund && <button type="button" className="button-primary"
        onClick={() => onStartRefund(payment.id)}>{copyText('Đề nghị hoàn tiền')}</button>}
    </div>
  </>;
}

export function receiptStatus(payment, proposal) {
  if (payment.status === 'REVERSED') return codeLabel(payment.status);
  if (payment.status === 'OVERPAID') return copyText(payment.refund?.remaining_vnd === 0 ? 'Đã xử lý hết tiền thừa' : 'Có tiền thu thừa');
  return copyText(proposalStatuses[proposal?.status]) ||
    (payment.status === 'RECEIVED' ? copyText('Đã ghi nhận khoản thu · Chờ phân bổ') : codeLabel(payment.status));
}

export function CounterReceiptHistory({ tracking, onResume, onOpenProposal, onStartRefund, onOpenRefund, client, hideReceipts }) {
  const { payments = [], invoices = [] } = tracking.data || {};
  const visiblePayments = hideReceipts ? [] : payments;
  return <>
    <State state={tracking} />
    {(visiblePayments.length > 0 || invoices.length > 0) && <section className="counter-results" aria-label={copyText('Tiến độ khoản thu')}>
      {visiblePayments.map(payment => <div className="counter-context" key={payment.id}>
        <strong>{copyText('Biên lai')} {payment.receipt_number} · {money(payment.amount_vnd)}</strong>
        <p>{receiptStatus(payment, payment.proposal)}</p>
        <RefundFollowUp payment={payment} onStartRefund={onStartRefund} onOpenRefund={onOpenRefund} />
        {payment.proposal && <button type="button" className="button-secondary"
          onClick={() => onOpenProposal(payment.proposal.id)}>{copyText('Xem hồ sơ phân bổ')}</button>}
        {payment.status === 'RECEIVED' && payment.billing_account_id
          && !['DRAFT', 'SUBMITTED', 'WAITING_INFO', 'APPROVED'].includes(payment.proposal?.status)
          && <button type="button" className="button-secondary" onClick={() => onResume(payment)}>
            {copyText('Tiếp tục phân bổ')}
          </button>}
      </div>)}
      {invoices.map(invoice => <div className="counter-context" key={invoice.id}>
        <strong>{copyText('Hóa đơn')} {invoice.invoice_number} · {invoice.status === 'PAID' ? copyText('Đã tất toán') : codeLabel(invoice.status)}</strong>
        <p>{phrase('Còn phải thu {0}', money(invoice.outstanding_vnd))}</p>
        <InvoiceDownloads client={client} invoice={invoice} />
      </div>)}
    </section>}
  </>;
}

export function CounterAllocation({ client, payment, invoice, onSubmitted }) {
  const [check, setCheck] = useState({ loading: true });
  const [checkRevision, setCheckRevision] = useState(0);
  const command = usePortalCommand(client);
  const amount = Math.min(payment.amount_vnd, invoice.outstanding_vnd, 9999999999);
  const { accounting_period_id: periodId, id: paymentId, receipt_number: receiptNumber } = payment;
  const invoiceId = invoice.id;
  useEffect(() => {
    const controller = new AbortController();
    const payload = {
      kind: 'ALLOCATE', period_id: periodId, target_id: paymentId, amount_vnd: amount,
      reason: 'Phân bổ theo biên lai đã ghi nhận.', evidence_reference: receiptNumber,
      data: { allocations: [{ invoice_id: invoiceId, amount_vnd: amount }] },
    };
    setCheck({ loading: true });
    client.portalCommand('/finance/commands/preview', payload, {
      idempotencyKey: 'counter-preview-' + crypto.randomUUID(), signal: controller.signal,
    }).then(result => {
      if (!controller.signal.aborted) setCheck({ preview: { ...result, payload } });
    }).catch(error => {
      if (!controller.signal.aborted) setCheck({ error });
    });
    return () => controller.abort();
  }, [client, periodId, paymentId, receiptNumber, invoiceId, amount, checkRevision]);
  const preview = check.preview;
  const recordedDebt = preview?.snapshot?.invoices?.find(item => item.id === invoice.id)?.outstanding_vnd;
  return <div className="counter-context">
    <State state={check} />
    <State state={{ error: command.error }} />
    {(check.error || command.error?.status === 409) && <button type="button" className="button-secondary"
      onClick={() => setCheckRevision(value => value + 1)}>{copyText('Tính lại đề nghị')}</button>}
    {preview && <>
      <div role="status">
        <strong>{invoice.invoice_number} · {money(preview.amount_vnd)}</strong>
        <p>{phrase('Dự kiến còn phải thu sau phân bổ {0}.', money((recordedDebt ?? invoice.outstanding_vnd) - preview.amount_vnd))}</p>
        {payment.amount_vnd > preview.amount_vnd && <p>{phrase('Tiền thừa sau phân bổ {0}.', money(payment.amount_vnd - preview.amount_vnd))}</p>}
      </div>
      <div className="counter-actions">
        <button type="button" className="button-primary" disabled={command.busy || command.error?.code === 'ERR-ALLOCATION-IN-PROGRESS'} onClick={async () => {
          const row = await command.run('/finance/commands', {
            ...preview.payload, expected_hash: preview.calculation_hash, submit_for_approval: true,
          });
          if (row) onSubmitted(row);
        }}>{copyText(command.busy ? 'Đang trình duyệt…' : 'Xác nhận và trình duyệt')}</button>
      </div>
    </>}
  </div>;
}
