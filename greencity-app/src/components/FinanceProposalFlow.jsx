import React, { useState } from 'react';
import { codeLabel, message as copyText, messageLocale, phrase } from '../preferences/messages.js';
import { Badge, Field, State, money, usePortalCommand, usePortalData } from './PortalPanels';
import './PeriodicBillingReview.css';

const actionLabels = {
  CREATE: 'Lập đề nghị', SUBMIT: 'Trình duyệt', APPROVE: 'Duyệt đề nghị',
  REQUEST_INFO: 'Yêu cầu bổ sung', REJECT: 'Từ chối', EXECUTE: 'Ghi nhận giảm công nợ',
  CANCEL: 'Hủy đề nghị', SUPPLEMENT: 'Bổ sung đề nghị', REFRESH: 'Cập nhật đề nghị',
};
const debt = {
  path: 'debt-reductions', kind: 'CREDIT', flag: 'debt_reduction', idField: 'invoice_id',
  available: 'outstanding_vnd', snapshotBalance: 'outstanding_vnd', title: 'Đề nghị giảm công nợ',
  detailTitle: 'Chi tiết đề nghị giảm công nợ', back: 'Quay lại hóa đơn', reload: 'Tải lại thông tin hóa đơn',
  unavailable: 'Hóa đơn hiện không có khoản phải thu đủ điều kiện để lập đề nghị.',
  current: 'Hóa đơn hiện còn phải thu {0}.', amount: 'Số tiền đề nghị giảm (đồng)',
  reason: 'Lý do điều chỉnh', evidence: 'Căn cứ điều chỉnh', preview: 'Xem trước điều chỉnh',
  before: 'Còn phải thu trước điều chỉnh', proposed: 'Số tiền đề nghị giảm', posted: 'Số tiền đã giảm',
  after: 'Dự kiến còn phải thu', afterPosting: 'Còn phải thu sau khi ghi nhận',
  changed: 'Số tiền hiện còn phải thu đã thay đổi thành {0}.', reference: 'Mã chứng từ điều chỉnh',
  executionProof: 'Đã ghi nhận theo chứng từ {0}.', labels: actionLabels,
};
const refund = {
  path: 'receipt-refunds', kind: 'PAYMENT_REFUND', flag: 'receipt_refund', idField: 'payment_id',
  available: 'remaining_vnd', snapshotBalance: 'credit_remaining_vnd', title: 'Đề nghị hoàn tiền',
  detailTitle: 'Chi tiết đề nghị hoàn tiền', back: 'Quay lại biên lai', reload: 'Tải lại thông tin biên lai',
  unavailable: 'Biên lai không còn khoản tiền thừa đủ điều kiện để hoàn.',
  current: 'Biên lai hiện còn {0} có thể hoàn.', amount: 'Số tiền đề nghị hoàn (đồng)',
  reason: 'Lý do hoàn tiền', evidence: 'Căn cứ đề nghị hoàn tiền', preview: 'Xem trước đề nghị hoàn tiền',
  before: 'Tiền thừa trước khi hoàn', proposed: 'Số tiền đề nghị hoàn', posted: 'Số tiền đã hoàn',
  after: 'Tiền thừa dự kiến còn lại', afterPosting: 'Tiền thừa còn lại sau khi hoàn',
  changed: 'Số tiền thừa hiện tại đã thay đổi thành {0}.', reference: 'Mã chứng từ xác nhận đã hoàn tiền',
  executionProof: 'Đã hoàn theo chứng từ {0}.', labels: { ...actionLabels,
    EXECUTE: 'Ghi nhận đã hoàn tiền', MARK_UNCERTAIN: 'Chuyển sang chờ đối soát', CONFIRM_EXECUTION: 'Xác nhận kết quả đối soát',
  },
};
const executionActions = ['EXECUTE', 'CONFIRM_EXECUTION'];

function SourceSummary({ source, flow }) {
  if (flow === refund) return <div>
    <strong>{phrase('Biên lai {0}', source.receipt_number)}</strong>
    <p>{phrase('Căn {0} · {1} · Kỳ thu {2}', source.unit_number, source.building_name, source.receipt_period_key)}</p>
    <p>{phrase('Tổng tiền đã thu {0}', money(source.paid_vnd))}</p>
    {source.period_key && <p>{phrase('Kỳ ghi nhận hoàn tiền {0}', source.period_key)}</p>}
  </div>;
  return <div>
    <strong>{phrase('Hóa đơn {0}', source.invoice_number)}</strong>
    <p>{phrase('Căn {0} · {1} · Kỳ hóa đơn {2}', source.unit_number, source.building_name, source.invoice_period_key)}</p>
    {source.period_key && <p>{phrase('Kỳ ghi nhận điều chỉnh {0}', source.period_key)}</p>}
  </div>;
}

function Balances({ before, amount, executed = false, flow }) {
  return <dl className="periodic-review-metrics" aria-label={copyText('Tác động của đề nghị')}>
    <div><dt>{copyText(flow.before)}</dt><dd>{money(before)}</dd></div>
    <div><dt>{copyText(executed ? flow.posted : flow.proposed)}</dt><dd>{money(amount)}</dd></div>
    <div><dt>{copyText(executed ? flow.afterPosting : flow.after)}</dt><dd>{money(before - amount)}</dd></div>
  </dl>;
}

function ProposalForm({ client, source, row, action, onSaved, onClose, flow }) {
  const available = source[flow.available];
  const maximum = Math.min(available, 9999999999);
  const [amount, setAmount] = useState(() => row?.amount_vnd?.toString() || (flow === refund ? String(maximum) : ''));
  const [reason, setReason] = useState(row?.reason || '');
  const [evidence, setEvidence] = useState(row?.evidence_reference || '');
  const [preview, setPreview] = useState(null);
  const calculate = usePortalCommand(client);
  const save = usePortalCommand(client, onSaved);
  const busy = calculate.busy || save.busy;
  const set = setter => event => { setPreview(null); setter(event.target.value); };
  const valid = Number.isSafeInteger(Number(amount)) && Number(amount) > 0
    && Number(amount) <= maximum
    && reason.trim().length >= 3 && evidence.trim().length >= 3;

  async function openPreview(event) {
    event.preventDefault();
    if (!valid || busy) return;
    const payload = {
      kind: flow.kind, target_id: source[flow.idField], period_id: source.period_id,
      amount_vnd: Number(amount), reason: reason.trim(), evidence_reference: evidence.trim(),
      data: !row || row.data[flow.flag] ? { [flow.flag]: true } : {},
    };
    setPreview(null);
    const path = flow === refund && row ? `/finance/receipt-refunds/${row.id}/preview` : '/finance/commands/preview';
    const result = await calculate.run(path, payload);
    if (result) setPreview({ result, payload });
  }

  const confirm = () => {
    const { result, payload } = preview;
    if (row) {
      return save.run(`/finance/commands/${row.id}/actions`, {
        action, expected_version: row.version, reason: payload.reason,
        data: { amount_vnd: payload.amount_vnd, evidence_reference: payload.evidence_reference,
          expected_hash: result.calculation_hash },
      });
    }
    return save.run('/finance/commands', { ...payload, expected_hash: result.calculation_hash, submit_for_approval: true });
  };

  return <form className="periodic-review-form" onSubmit={openPreview}>
    <p>{phrase(flow.current, money(available))}</p>
    <div className="portal-grid">
      <Field label={flow.amount} type="number" required min={1} max={maximum}
        step={1} inputMode="numeric" value={amount} disabled={busy} onChange={set(setAmount)} />
      <Field label={flow.evidence} required minLength={3} maxLength={300} value={evidence} disabled={busy} onChange={set(setEvidence)} />
    </div>
    <Field label={flow.reason}><textarea required minLength={3} maxLength={4000} rows={3} value={reason} disabled={busy} onChange={set(setReason)} /></Field>
    <State state={{ loading: busy, error: save.error || calculate.error }} />
    {preview && <Balances before={preview.result.snapshot[flow.snapshotBalance]} amount={preview.result.amount_vnd} flow={flow} />}
    <div className="periodic-review-buttons">
      {preview ? <button type="button" className="button-primary" disabled={busy} onClick={confirm}>
        {copyText(row ? 'Lưu nội dung cập nhật' : 'Trình duyệt đề nghị')}
      </button> : <button type="submit" className="button-primary" disabled={!valid || busy}>{copyText(flow.preview)}</button>}
      {preview && save.error && <button type="submit" className="button-secondary" disabled={busy}>{copyText('Xem lại số liệu')}</button>}
      {onClose && <button type="button" className="button-secondary" disabled={busy} onClick={onClose}>{copyText('Đóng phần cập nhật')}</button>}
    </div>
  </form>;
}

export function FinanceProposalDraft({ client, sourceId, onBack, onOpen, onSubmitted, forRefund = false }) {
  const flow = forRefund ? refund : debt;
  const query = usePortalData(client, `/finance/${flow.path}/source/${sourceId}`);
  const source = query.data;
  return <section className="periodic-review-page" aria-label={copyText(flow.title)}>
    <button type="button" className="button-secondary" onClick={() => onBack(source)}>{copyText(flow.back)}</button>
    <article className="surface portal-record periodic-review">
      <h2>{copyText(flow.title)}</h2>
      <State state={query} />
      {source && <>
        <SourceSummary source={source} flow={flow} />
        {source.active_id ? <div><button type="button" className="button-primary" onClick={() => onOpen(source.active_id)}>
          {copyText('Mở đề nghị đang xử lý')}
        </button></div> : source.can_create ? <ProposalForm client={client} source={source} flow={flow} onSaved={row => {
          onSubmitted();
          onOpen(row.id);
        }} /> : <p role="status">{copyText(source.unavailable_reason || (source.period_id
          ? flow.unavailable : 'Tòa nhà chưa có kỳ kế toán đang mở phù hợp để ghi nhận điều chỉnh.'))}</p>}
        <div><button type="button" className="button-text" onClick={query.refresh}>{copyText(flow.reload)}</button></div>
      </>}
    </article>
  </section>;
}

function ProposalDecision({ client, row, onUpdated, onReload, flow }) {
  const [reason, setReason] = useState('');
  const [reference, setReference] = useState('');
  const [edit, setEdit] = useState(false);
  const command = usePortalCommand(client, onUpdated);
  const update = row.available_actions.find(action => ['SUPPLEMENT', 'REFRESH'].includes(action));
  const actions = row.available_actions.filter(action => action !== update);
  const hasExecution = actions.some(action => executionActions.includes(action));

  if (edit) return <ProposalForm client={client} row={row} source={row.source} action={update}
    flow={flow} onSaved={onUpdated} onClose={() => setEdit(false)} />;

  return <>
    <State state={{ loading: command.busy, error: command.error }} />
    {command.error && <div><button type="button" className="button-secondary" onClick={onReload}>{copyText('Tải lại đề nghị')}</button></div>}
    {actions.length > 0 && <form className="periodic-review-form" onSubmit={event => {
      event.preventDefault();
      const action = event.nativeEvent.submitter?.value;
      const execution = executionActions.includes(action);
      if (actions.includes(action) && reason.trim().length >= 3 && (!execution || reference.trim().length >= 3)) void command.run(`/finance/commands/${row.id}/actions`, {
        action, expected_version: row.version, reason: reason.trim(),
        data: execution ? { execution_reference: reference.trim() } : {},
      });
    }}>
      <Field label="Lý do xử lý"><textarea required minLength={3} maxLength={4000} rows={2} value={reason} onChange={event => setReason(event.target.value)} /></Field>
      {hasExecution && <Field label={flow.reference} maxLength={150}
        value={reference} onChange={event => setReference(event.target.value)} />}
      <div className="periodic-review-buttons">
        {actions.map((action, index) => <button type="submit" key={action} value={action}
          className={index === 0 && action !== 'CANCEL' ? 'button-primary' : 'button-secondary'}
          disabled={command.busy || reason.trim().length < 3 || (executionActions.includes(action) && reference.trim().length < 3)}>
          {copyText(flow.labels[action])}
        </button>)}
        {update && <button type="button" className={actions[0] === 'CANCEL' ? 'button-primary' : 'button-secondary'}
          disabled={command.busy} onClick={() => setEdit(true)}>{copyText(flow.labels[update])}</button>}
      </div>
    </form>}
    {!actions.length && update && <div><button type="button" className="button-primary" onClick={() => setEdit(true)}>
      {copyText(flow.labels[update])}
    </button></div>}
  </>;
}

export function FinanceProposalDetail({ client, id, onBack, onUpdated, forRefund = false }) {
  const flow = forRefund ? refund : debt;
  const query = usePortalData(client, `/finance/${flow.path}/${id}`);
  const row = query.data;
  const executed = row?.status === 'EXECUTED';
  const formatter = new Intl.DateTimeFormat(messageLocale(), { dateStyle: 'short', timeStyle: 'short' });
  return <section className="periodic-review-page" aria-label={copyText(flow.detailTitle)}>
    <button type="button" className="button-secondary" onClick={() => onBack(row?.source)}>
      {copyText(forRefund ? flow.back : 'Xem tất cả hồ sơ tài chính')}</button>
    <State state={query} />
    {row && <article className="surface portal-record periodic-review">
      <header className="periodic-review-heading"><h2>{copyText(flow.title)}</h2>
        {forRefund && (executed || row.status === 'RECONCILIATION')
          ? <span className="portal-badge">{copyText(executed ? 'Đã hoàn' : 'Chờ đối soát')}</span> : <Badge status={row.status} />}
      </header>
      <SourceSummary source={row.source} flow={flow} />
      <Balances before={row.snapshot[flow.snapshotBalance]} amount={row.amount_vnd} executed={executed} flow={flow} />
      {!executed && row.source[flow.available] !== row.snapshot[flow.snapshotBalance] &&
        <p role="status">{phrase(flow.changed, money(row.source[flow.available]))}</p>}
      <div><p><strong>{copyText(flow.reason)}</strong> · {row.reason}</p>
        <p><strong>{copyText(flow.evidence)}</strong> · {row.evidence_reference}</p></div>
      {row.decision && <div className="periodic-review-reason">
        <strong>{copyText(flow.labels[row.decision.action])} · {row.decision.actor_name}</strong>
        <p>{row.decision.reason}</p>
      </div>}
      {executed && <p>{phrase(flow.executionProof, row.data.execution_reference)}</p>}
      {forRefund && row.status === 'RECONCILIATION' && <p>{copyText('Hồ sơ đang chờ chứng từ xác nhận kết quả hoàn tiền.')}</p>}
      {row.available_actions.length > 0 && <section aria-label={copyText('Thao tác xử lý đề nghị')}>
        <ProposalDecision key={row.version} client={client} row={row} flow={flow} onReload={query.refresh} onUpdated={() => {
          query.refresh();
          onUpdated();
        }} />
      </section>}
      <details><summary>{copyText('Lịch sử xử lý')}</summary><ol>{row.history.map(event => <li key={event.id}>
        <strong>{flow.labels[event.action] ? copyText(flow.labels[event.action]) : codeLabel(event.action)} · {event.actor_name}</strong>
        <p>{formatter.format(new Date(event.created_at))} · {event.reason}</p>
      </li>)}</ol></details>
    </article>}
  </section>;
}
