import React, { useState } from 'react';
import { message as copyText, phrase } from '../preferences/messages.js';
import { Badge, Field, State, money, usePortalCommand } from './PortalPanels';
import { FeeCalculationDetails } from './FeeCalculationDetails';
import './PeriodicBillingReview.css';

const labels = {
  SUBMIT: 'Trình duyệt', APPROVE: 'Duyệt bản tính', REQUEST_INFO: 'Yêu cầu bổ sung',
  REJECT: 'Từ chối', ISSUE: 'Phát hành hóa đơn', SUPPLEMENT: 'Bổ sung và tính lại',
  REFRESH: 'Tính lại', CANCEL: 'Hủy bản tính',
};
const statusHelp = {
  DRAFT: 'Kiểm tra số liệu và trình người có thẩm quyền duyệt.',
  SUBMITTED: 'Kiểm tra bản tính và chọn quyết định xử lý.',
  APPROVED: 'Bản tính đã được duyệt. Có thể phát hành hóa đơn khi kỳ còn hiệu lực.',
  WAITING_INFO: 'Kiểm tra yêu cầu bên dưới, cập nhật dữ liệu nguồn rồi tính lại trước khi trình duyệt.',
  REJECTED: 'Xem lý do quyết định trước khi tính lại.',
  ISSUED: 'Hóa đơn của bản tính đã được phát hành.',
};

function BillingReviewSummary({ invoices }) {
  const total = invoices.reduce((value, invoice) => value + invoice.total_vnd, 0);
  const units = new Set(invoices.map(invoice => invoice.unit_id)).size;
  const adjustments = invoices.reduce((value, invoice) =>
    value + invoice.items.filter(item => item.source_pending_charge_id).length, 0);
  const splitPayers = new Set(invoices.filter(invoice => invoice.responsibility?.episodes?.length > 1)
    .map(invoice => invoice.unit_id)).size;

  return <dl className="periodic-review-metrics">
    <div><dt>{copyText('Tổng số tiền dự kiến')}</dt><dd>{money(total)}</dd></div>
    <div><dt>{copyText('Căn hộ được tính phí')}</dt><dd>{units}</dd></div>
    <div><dt>{copyText('Khoản thu bổ sung')}</dt><dd>{adjustments}</dd></div>
    <div><dt>{copyText('Căn có nhiều người chịu phí theo kỳ')}</dt><dd>{splitPayers}</dd></div>
  </dl>;
}

export function PeriodicBillingReview({ client, row, onUpdated, onReload, history }) {
  const [reason, setReason] = useState('');
  const [showHistory, setShowHistory] = useState(false);
  const command = usePortalCommand(client, onUpdated);
  const summary = row.review_context;
  const invoices = row.snapshot.invoices;
  const actions = summary.available_actions;
  const mustReview = invoices.filter(invoice => invoice.responsibility?.episodes?.length > 1
    || invoice.items.some(item => item.source_pending_charge_id));
  const unitLabel = id => summary.unit_numbers[id] || copyText('Căn hộ trong kỳ');

  return <article className="surface portal-record periodic-review">
    <header className="periodic-review-heading">
      <div><h2>{phrase('Bản tính phí kỳ {0}', summary.period_key)}</h2><p>{summary.building_name}</p></div>
      <Badge status={row.status} />
    </header>
    <BillingReviewSummary invoices={invoices} />
    <section aria-labelledby="periodic-verify-heading">
      <h3 id="periodic-verify-heading">{copyText('Khoản cần kiểm tra')}</h3>
      {mustReview.length === 0 ? <p>{copyText('Bản tính không có khoản thu bổ sung hoặc căn có nhiều người chịu phí theo kỳ.')}</p>
        : <ul className="periodic-review-checks">{mustReview.map(invoice => <li key={invoice.billing_account_id}>
          <strong>{unitLabel(invoice.unit_id)}</strong>
          {invoice.responsibility?.episodes?.length > 1 && <p>{phrase('{0} giai đoạn xác định người chịu phí', invoice.responsibility.episodes.length)}</p>}
          {invoice.items.filter(item => item.source_pending_charge_id).map((item, index) =>
            <p key={index}>{copyText(item.description)} · {money(item.amount_vnd)}</p>)}
        </li>)}</ul>}
    </section>
    <section aria-labelledby="periodic-next-heading">
      <h3 id="periodic-next-heading">{copyText('Bước tiếp theo')}</h3>
      {statusHelp[row.status] && <p>{copyText(statusHelp[row.status])}</p>}
      {summary.decision_reason && <div className="periodic-review-reason">
        <strong>{copyText(row.status === 'WAITING_INFO' ? 'Nội dung cần bổ sung' : 'Lý do quyết định')}</strong>
        <p>{summary.decision_reason}</p>
      </div>}
      <State state={{ loading: command.busy, error: command.error }} />
      {command.error && <div><button type="button" className="button-secondary" onClick={onReload}>{copyText('Tải lại bản tính')}</button></div>}
      {actions.length > 0 && <form className="periodic-review-form" onSubmit={async event => {
        event.preventDefault();
        const action = event.nativeEvent.submitter?.value;
        if (!actions.includes(action)) return;
        await command.run(`/finance/reviews/${row.id}/actions`, {
          action, expected_version: row.version, reason: reason.trim(), data: {},
        });
      }}>
        <Field label={copyText('Lý do quyết định')}><textarea required minLength={3} maxLength={1000} rows={2}
          value={reason} onChange={event => setReason(event.target.value)} /></Field>
        <div className="periodic-review-buttons">
          {actions.map((action, index) => <button type="submit" key={action} value={action}
            className={index === 0 && !['REJECT', 'CANCEL'].includes(action) ? 'button-primary' : 'button-secondary'}
            disabled={command.busy || reason.trim().length < 3}>{copyText(labels[action])}</button>)}
        </div>
      </form>}
    </section>
    <dl className="periodic-review-actors">
      <div><dt>{copyText('Người lập')}</dt><dd>{summary.maker_name || copyText('Chưa có thông tin')}</dd></div>
      <div><dt>{copyText('Người duyệt')}</dt><dd>{summary.approver_name || copyText('Chưa duyệt')}</dd></div>
      <div><dt>{copyText('Người phát hành')}</dt><dd>{summary.issuer_name || copyText('Chưa ghi nhận')}</dd></div>
    </dl>
    {row.status === 'ISSUED' && <p>{phrase('Số hóa đơn đã phát hành: {0}', row.issued_invoice_ids.length)}</p>}
    <details>
      <summary>{copyText('Xem chi tiết tính phí từng căn')}</summary>
      {invoices.map(invoice => <details key={invoice.billing_account_id}>
        <summary>{unitLabel(invoice.unit_id)} · {money(invoice.total_vnd)}</summary>
        {invoice.items.map((item, index) => <div key={index}>
          <p>{copyText(item.description)} · {money(item.amount_vnd)}</p>
          <FeeCalculationDetails calculation={item.calculation_snapshot} />
        </div>)}
      </details>)}
    </details>
    <details open={showHistory} onToggle={event => setShowHistory(event.currentTarget.open)}>
      <summary>{copyText('Lịch sử quyết định')}</summary>
      {showHistory && history}
    </details>
  </article>;
}
