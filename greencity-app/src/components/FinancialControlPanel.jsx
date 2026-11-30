import { codeLabel, message as copyText, phrase } from "../preferences/messages.js";
import React, { useEffect, useRef, useState } from 'react';
import { Badge, Field, Page, Records, State, money, usePortalCommand, usePortalData } from './PortalPanels';
import { FeeCalculationDetails } from './FeeCalculationDetails';
import { PeriodicBillingReview } from './PeriodicBillingReview';

export const FINANCE_KINDS = { DEPOSIT_DEDUCT: 'Khấu trừ cọc', DEPOSIT_RELEASE: 'Giải tỏa cọc', DEPOSIT_REFUND: 'Hoàn cọc', INVOICE_VOID: 'Hủy hóa đơn', CREDIT: 'Điều chỉnh ghi có', WRITE_OFF: 'Miễn nợ', PAYMENT_REVERSE: 'Đảo thu tiền', PAYMENT_REFUND: 'Hoàn tiền thừa', ALLOCATE: 'Phân bổ thu tiền', CREDIT_USE: 'Dùng tiền thừa', PERIOD_LOCK: 'Khóa kỳ', PERIOD_REOPEN: 'Mở kỳ có phạm vi', ACCOUNT_OPEN: 'Mở tài khoản phí', ACCOUNT_SUSPEND: 'Tạm khóa tài khoản phí', ACCOUNT_RESUME: 'Tiếp tục tài khoản phí', ACCOUNT_CLOSE: 'Đóng tài khoản phí' };

export function FinancialControlPanel({ client, account, onChange, revision = 0, heading, allocationDraft, trackedProposal, onClearTrackedProposal, onOpenReview, onOpenDebtReduction, onOpenRefund, initialTab = 'reviews', initialRecordId }) {
  const options = usePortalData(client, '/finance/options');
  const [tab, setTab] = useState(initialTab);
  const [recordId, setRecordId] = useState(initialRecordId);
  const ready = !!options.data;
  const reviews = usePortalData(client, '/finance/reviews', { identifier: initialTab === 'reviews' ? recordId : undefined }, ready && tab === 'reviews');
  const commands = usePortalData(client, '/finance/commands', { identifier: trackedProposal?.id || (initialTab === 'commands' ? recordId : undefined) }, ready && tab === 'commands');
  useEffect(() => { if (allocationDraft || trackedProposal) setTab('commands'); }, [allocationDraft, trackedProposal]);
  const lastRevision = useRef(revision);
  useEffect(() => {
    if (lastRevision.current === revision) return;
    lastRevision.current = revision;
    options.refresh(); reviews.refresh(); commands.refresh();
  }, [revision]);
  const refresh = () => { options.refresh(); reviews.refresh(); commands.refresh(); onChange?.(); };
  return <Page heading={heading} title={copyText("Kiểm soát tài chính")} description={copyText("Kiểm tra căn cứ, trình người khác duyệt và ghi nhận thực hiện.")} onRefresh={refresh}><State state={options} /><nav className="portal-tabs finance-tabs" aria-label={copyText("Kiểm soát tài chính")}>{[['reviews', 'Bản tính phí'], ['commands', 'Hồ sơ tài chính'], ['ar', 'Công nợ'], ['control', 'Duyệt & ủy nhiệm']].map(([k, label]) => <button type="button" className={tab === k ? "button-primary" : "button-secondary"} key={k} aria-pressed={tab === k} disabled={!ready} onClick={() => setTab(k)}>{copyText(label)}</button>)}</nav>
    {ready && tab === 'reviews' && <><State state={reviews} /><p>{copyText("Lập bản tính định kỳ ở phần Tính nháp định kỳ. Phí dịch vụ được lập từ mục Nguồn phí và thanh toán. Bản nháp chưa ghi nợ.")}</p><Records items={reviews.data?.items}>{row => {
      const periodKey = options.data?.periods?.find(period => period.id === row.period_id)?.period_key;
      return row.billing_run_id && onOpenReview ? <div>
        <Badge status={row.status} />
        <h3>{periodKey ? phrase('Bản tính phí kỳ {0}', periodKey) : copyText('Bản tính phí định kỳ')}</h3>
        <p>{money(row.snapshot.invoices.reduce((total, invoice) => total + invoice.total_vnd, 0))}</p>
        <button type="button" className="button-secondary" onClick={() => onOpenReview(row.id)}>{copyText('Mở bản tính')}</button>
      </div> : <BillingReviewCard key={row.id} client={client} row={row} onUpdated={refresh} />;
    }}</Records></>}
    {ready && recordId && tab === initialTab && <button type="button" className="button-secondary" onClick={() => setRecordId(undefined)}>{copyText('Xem tất cả hồ sơ của nhóm')}</button>}
    {ready && tab === 'commands' && <>{trackedProposal ? <button type="button" className="button-secondary" onClick={onClearTrackedProposal}>{copyText("Xem tất cả hồ sơ tài chính")}</button>
      : <FinanceProposal key={allocationDraft?.payment.id || "default"} client={client} options={options.data || {}} onDone={refresh} allocationDraft={allocationDraft} />}<State state={commands} /><Records items={commands.data?.items}>{r => {
        const isRefund = r.kind === 'PAYMENT_REFUND';
        const open = isRefund ? onOpenRefund : r.kind === 'CREDIT' && r.data.debt_reduction ? onOpenDebtReduction : null;
        return open ? <div><Badge status={r.status} /><h3>{copyText(isRefund ? 'Đề nghị hoàn tiền' : 'Đề nghị giảm công nợ')}</h3>
          <p>{r.reason} · {money(r.amount_vnd)}</p><button type="button" className="button-secondary"
            onClick={() => open(r.id)}>{copyText('Mở đề nghị')}</button></div>
          : <DecisionCard key={r.id} client={client} row={r} resource="commands" onDone={refresh}><h3>{copyText(FINANCE_KINDS[r.kind]) || codeLabel(r.kind)}</h3><p>{r.reason} · {money(r.amount_vnd)}</p><p>{phrase("Căn cứ: {0} · Đích: {1}", r.evidence_reference, r.target_id)}</p>{r.data.allocations?.map(a => <p key={a.invoice_id}>{phrase("Hóa đơn {0}: ", a.invoice_id)}{money(a.amount_vnd)}</p>)}{r.kind === 'PERIOD_REOPEN' && <PeriodDelta client={client} periodId={r.period_id} />}{r.data.execution_reference && <p>{phrase("Chứng từ thực hiện: {0}", r.data.execution_reference)}</p>}</DecisionCard>;
      }}</Records></>}
    {ready && tab === 'ar' && <ReceivablePanel client={client} manager />}{ready && tab === 'control' && <ApprovalControl client={client} account={account} options={options.data} />}
  </Page>;
}

export function BillingReviewDetail({ client, id, onShowAll, onUpdated }) {
  const review = usePortalData(client, '/finance/reviews', { identifier: id });
  const row = review.data?.items.find(item => item.id === id);
  const refresh = () => { review.refresh(); onUpdated?.(); };
  return <section className="periodic-review-page" aria-label={copyText('Chi tiết bản tính phí')}>
    <button type="button" className="button-secondary" onClick={onShowAll}>{copyText('Xem tất cả hồ sơ của nhóm')}</button>
    <State state={review} />
    {review.data && !row && <p role="status">{copyText('Không tìm thấy bản tính phí trong phạm vi được cấp quyền.')}</p>}
    {row && (row.review_context
      ? <PeriodicBillingReview key={row.id} client={client} row={row} onUpdated={refresh} onReload={review.refresh}
        history={<DecisionHistory client={client} resource="reviews" identifier={row.id} />} />
      : <BillingReviewCard key={row.id} client={client} row={row} onUpdated={refresh} />)}
  </section>;
}

function BillingReviewCard({ client, row, onUpdated }) {
  return <DecisionCard client={client} row={row} resource="reviews" onDone={onUpdated}>
    <h3>{copyText(row.billing_run_id ? 'Phí định kỳ' : 'Phí dịch vụ')} · {row.period_id}</h3>
    {row.snapshot.invoices?.map(invoice => <div key={invoice.billing_account_id}>
      <strong>{money(invoice.total_vnd)}</strong>
      <p>{phrase('Căn: {0} · Căn cứ trách nhiệm: {1}', invoice.unit_id, invoice.responsibility?.basis)}</p>
      {invoice.items?.map((item, index) => <div key={index}>
        <p>{copyText(item.description)}: {money(item.amount_vnd)}</p>
        <FeeCalculationDetails calculation={item.calculation_snapshot} />
      </div>)}
    </div>)}
    {row.snapshot.calculation && <FeeCalculationDetails calculation={row.snapshot.calculation} />}
    {row.issued_invoice_ids?.length > 0 && <p>{copyText('Hóa đơn: ')}{row.issued_invoice_ids.join(', ')}</p>}
  </DecisionCard>;
}

function DecisionCard({ client, row, resource, onDone, children }) {
  const [action, setAction] = useState(''); const [reason, setReason] = useState(''); const [reference, setReference] = useState(''); const [showHistory, setShowHistory] = useState(false);
  const command = usePortalCommand(client, onDone);
  const actions = { DRAFT: [['SUBMIT', 'Trình duyệt'], ['REFRESH', 'Tính / kiểm lại'], ['CANCEL', 'Hủy']], SUBMITTED: [['APPROVE', 'Duyệt'], ['REQUEST_INFO', 'Yêu cầu bổ sung'], ['REJECT', 'Từ chối']], WAITING_INFO: [['SUPPLEMENT', 'Bổ sung & kiểm lại'], ['CANCEL', 'Hủy']], REJECTED: [['REFRESH', 'Kiểm lại để trình mới']], APPROVED: [[resource === 'reviews' ? 'ISSUE' : 'EXECUTE', resource === 'reviews' ? 'Phát hành' : 'Ghi nhận thực hiện'], ['REFRESH', 'Kiểm lại để duyệt lại']], CANCELLED: resource === 'reviews' ? [['REFRESH', 'Lập lại bản tính']] : [], RECONCILIATION: [['CONFIRM_EXECUTION', 'Xác nhận kết quả thực chi']] }[row.status] || [];
  if (row.status === 'APPROVED' && ['DEPOSIT_REFUND', 'PAYMENT_REFUND'].includes(row.kind)) actions.push(['MARK_UNCERTAIN', 'Chuyển đối soát']);
  return <article className="surface portal-record"><Badge status={row.status} />{children}<p>{phrase("Người lập: {0} · Người duyệt: ", row.account_id)}{row.approved_by_id || copyText("Chưa duyệt")}</p><State state={command} />{actions.length > 0 && <form onSubmit={async e => { e.preventDefault(); await command.run(`/finance/${resource}/${row.id}/actions`, { action, expected_version: row.version, reason, data: ['EXECUTE', 'CONFIRM_EXECUTION'].includes(action) ? { execution_reference: reference } : {} }); }}><div className="portal-grid"><Field label={copyText("Thao tác")}><select aria-label={copyText("Thao tác")} required value={action} onChange={e => setAction(e.target.value)}><option value="">{copyText("Chọn thao tác")}</option>{actions.map(([k, label]) => <option key={k} value={k}>{copyText(label)}</option>)}</select></Field><Field label={copyText("Lý do quyết định")} required minLength={3} value={reason} onChange={e => setReason(e.target.value)} />{['EXECUTE', 'CONFIRM_EXECUTION'].includes(action) && <Field label={copyText("Mã chứng từ thực hiện / thực chi")} required minLength={3} value={reference} onChange={e => setReference(e.target.value)} />}</div><button type="submit" className="button-primary" disabled={command.busy}>{copyText("Xác nhận")}</button></form>}<button type="button" className="button-secondary" aria-expanded={showHistory} onClick={() => setShowHistory(v => !v)}>{copyText("Lịch sử quyết định")}</button>{showHistory && <DecisionHistory client={client} resource={resource} identifier={row.id} />}</article>;
}

function DecisionHistory({ client, resource, identifier }) {
  const history = usePortalData(client, `/finance/${resource}/${identifier}/history`);
  return <><State state={history} /><Records items={history.data?.items}>{e => <p key={e.id}>{e.created_at} · {codeLabel(e.action)} · {e.reason} · {e.actor_id}</p>}</Records></>;
}

function PeriodDelta({ client, periodId }) {
  const state = usePortalData(client, `/finance/periods/${periodId}/delta`);
  return <details><summary>{copyText("Phạm vi mở kỳ & phát sinh")}</summary><State state={state} />{state.data?.items?.map(g => <div key={g.command_id}><p>{phrase("Hạn: {0} · Nghiệp vụ: ", g.expires_at)}{g.allowed_kinds.join(', ')}{copyText(" · Chênh lệch: ")}{money(g.delta_balance_vnd)}</p>{g.delta_entries.map(e => <p key={e.id}>{e.entry_type}{copyText(": Nợ ")}{money(e.debit_vnd)}{copyText(" / Có ")}{money(e.credit_vnd)}</p>)}</div>)}</details>;
}

function FinanceProposal({ client, options, onDone, allocationDraft }) {
  const units = usePortalData(client, '/options');
  const [form, setForm] = useState(() => ({ kind: 'ALLOCATE', period_id: allocationDraft?.payment.accounting_period_id || '',
    target_id: allocationDraft?.payment.id || '', amount_vnd: '', reason: allocationDraft ? copyText('Phân bổ theo biên lai đã ghi nhận.') : '',
    evidence_reference: allocationDraft?.payment.receipt_number || '', effective_on: '', account_number: '', expires_at: '', target_ids: '' }));
  const [allocation, setAllocation] = useState(() => allocationDraft?.amounts || {}); const [allowed, setAllowed] = useState([]); const [preview, setPreview] = useState(null); const [error, setError] = useState(null); const [previewBusy, setPreviewBusy] = useState(false);
  const previewRequest = useRef(null); const previewKeys = useRef(new Map());
  const previewContext = JSON.stringify([form, allocation, allowed, options]);
  const currentPreview = preview?.context === previewContext ? preview : null;
  const invalidatePreview = () => { previewRequest.current?.abort(); previewRequest.current = null; setPreview(null); setPreviewBusy(false); setError(null); };
  useEffect(() => { invalidatePreview(); return () => previewRequest.current?.abort(); }, [client, JSON.stringify(options)]);
  const command = usePortalCommand(client, () => { setPreview(null); onDone(); });
  const set = key => e => { invalidatePreview(); const value = e.target.value; setForm(v => ({ ...v, [key]: value, ...(['kind', 'period_id'].includes(key) ? { target_id: '' } : {}) })); if (['kind', 'period_id', 'target_id'].includes(key)) setAllocation({}); };
  const period = options.periods?.find(p => p.id === form.period_id);
  const kinds = form.kind.startsWith('DEPOSIT_') ? 'deposits' : ['CREDIT', 'WRITE_OFF', 'INVOICE_VOID'].includes(form.kind) ? 'invoices' : form.kind === 'CREDIT_USE' ? 'credits' : form.kind.startsWith('PERIOD_') ? 'periods' : form.kind === 'ACCOUNT_OPEN' ? 'units' : form.kind.startsWith('ACCOUNT_') ? 'accounts' : 'payments';
  const availableTargets = (kinds === 'units' ? units.data?.units : options[kinds]) || [];
  const counterPayment = allocationDraft?.payment;
  const targetOptions = kinds === 'payments' && counterPayment && !availableTargets.some(row => row.id === counterPayment.id)
    ? [...availableTargets, counterPayment] : availableTargets;
  const targets = targetOptions.filter(r => !period || r.building_id === period.building_id);
  const target = targets.find(r => r.id === form.target_id);
  const accountId = target?.billing_account_id || target?.id;
  const availableInvoices = options.invoices || [];
  const invoices = [...availableInvoices, ...(allocationDraft?.invoices || []).filter(invoice =>
    !availableInvoices.some(row => row.id === invoice.id))].filter(i => i.billing_account_id === accountId
      && i.outstanding_vnd > 0 && ['ISSUED', 'PARTIALLY_PAID'].includes(i.status));
  const allocationKind = ['ALLOCATE', 'CREDIT_USE'].includes(form.kind);
  const allocationLines = allocationKind ? invoices.filter(i => Number(allocation[i.id]) > 0)
    .map(i => ({ invoice_id: i.id, amount_vnd: Number(allocation[i.id]) })) : [];
  const allocationTotal = allocationLines.reduce((sum, line) => sum + line.amount_vnd, 0);
  const payload = () => ({ kind: form.kind, period_id: form.period_id, target_id: form.target_id, amount_vnd: allocationKind ? allocationTotal : Number(form.amount_vnd || 0), reason: form.reason, evidence_reference: form.evidence_reference, data: { allocations: allocationLines, ...(form.kind.startsWith('ACCOUNT_') ? { effective_on: form.effective_on, ...(form.kind === 'ACCOUNT_OPEN' ? { account_number: form.account_number } : {}) } : {}), ...(form.kind === 'PERIOD_REOPEN' ? { expires_at: new Date(form.expires_at).toISOString(), allowed_kinds: allowed, target_ids: form.target_ids.split(/[\s,]+/).filter(Boolean) } : {}) } });
  const previewNow = async e => {
    e.preventDefault(); if (previewRequest.current) return;
    const controller = new AbortController(); previewRequest.current = controller;
    setPreview(null); setPreviewBusy(true); setError(null);
    try {
      if (!period || !target) throw new Error('Chọn lại kỳ kế toán và đối tượng nguồn đang có hiệu lực.');
      const body = payload(); const material = JSON.stringify(body);
      if (!Number.isSafeInteger(body.amount_vnd) || body.amount_vnd < 0) throw new Error('Số tiền phải là số nguyên VND không âm.');
      if (!previewKeys.current.has(material)) previewKeys.current.set(material, `finance-preview-${crypto.randomUUID()}`);
      const result = await client.portalCommand('/finance/commands/preview', body, { idempotencyKey: previewKeys.current.get(material), signal: controller.signal });
      if (!controller.signal.aborted) setPreview({ ...result, payload: body, context: previewContext });
    } catch (failure) { if (!controller.signal.aborted && failure.name !== 'AbortError') setError(failure); }
    finally { if (previewRequest.current === controller) { previewRequest.current = null; if (!controller.signal.aborted) setPreviewBusy(false); } }
  };
  return <form className="surface portal-form" onSubmit={previewNow}><h2>{copyText("Lập đề nghị tài chính")}</h2><State state={units} /><State state={command} /><State state={{ error }} /><div className="portal-grid"><Field label={copyText("Nghiệp vụ")}><select value={form.kind} onChange={set('kind')}>{Object.entries(FINANCE_KINDS).map(([k, label]) => <option key={k} value={k}>{copyText(label)}</option>)}</select></Field><Field label={copyText("Kỳ kế toán")}><select required value={form.period_id} onChange={set('period_id')}><option value="">{copyText("Chọn kỳ")}</option>{options.periods?.map(p => <option key={p.id} value={p.id}>{p.period_key} · {p.building_id} · {codeLabel(p.status)}</option>)}</select></Field><Field label={copyText("Đối tượng nguồn")}><select required value={form.target_id} onChange={set('target_id')}><option value="">{copyText("Chọn đối tượng")}</option>{targets.map(r => <option value={r.id} key={r.id}>{r.invoice_number || r.account_number || r.receipt_number || r.period_key || r.unit_number || r.source_kind || r.id} · {codeLabel(r.status) || ''}</option>)}</select></Field><Field label={copyText("Số tiền (VND)")} type="number" min="0" step="1" value={allocationDraft && allocationKind ? allocationTotal : form.amount_vnd} readOnly={!!allocationDraft && allocationKind} onChange={set('amount_vnd')} /><Field label={copyText("Lý do")} minLength={3} required value={form.reason} onChange={set('reason')} /><Field label={copyText("Căn cứ / mã tài liệu")} required minLength={3} value={form.evidence_reference} onChange={set('evidence_reference')} />{form.kind.startsWith('ACCOUNT_') && <Field label={copyText("Ngày hiệu lực")} type="date" required value={form.effective_on} onChange={set('effective_on')} />}{form.kind === 'ACCOUNT_OPEN' && <Field label={copyText("Số tài khoản phí")} required value={form.account_number} onChange={set('account_number')} />}{form.kind === 'PERIOD_REOPEN' && <><Field label={copyText("Hạn mở kỳ")} type="datetime-local" required value={form.expires_at} onChange={set('expires_at')} /><Field label={copyText("Mã chứng từ được điều chỉnh (cách nhau bằng dấu phẩy)")} required value={form.target_ids} onChange={set('target_ids')} /><fieldset><legend>{copyText("Nghiệp vụ cho phép trong kỳ")}</legend>{['CREDIT', 'WRITE_OFF', 'PAYMENT_REVERSE', 'PAYMENT_REFUND', 'INVOICE_VOID'].map(k => <label key={k}><input type="checkbox" checked={allowed.includes(k)} onChange={e => { setAllowed(v => e.target.checked ? [...v, k] : v.filter(x => x !== k)); invalidatePreview(); }} />{FINANCE_KINDS[k]}</label>)}</fieldset></>}</div>
    {['ALLOCATE', 'CREDIT_USE'].includes(form.kind) && <fieldset><legend>{copyText("Chọn hóa đơn & số tiền phân bổ")}</legend>{invoices.map(i => <Field key={i.id} label={phrase("{0} · Nợ {1}", i.invoice_number, money(i.outstanding_vnd))} type="number" min="0" max={i.outstanding_vnd} step="1" value={allocation[i.id] || ''} onChange={e => { setAllocation(v => ({ ...v, [i.id]: e.target.value })); invalidatePreview(); }} />)}{!invoices.length && <p>{copyText("Chọn thu tiền / số dư có để xem hóa đơn cùng tài khoản.")}</p>}</fieldset>}
    <button type="submit" className={currentPreview ? "button-secondary" : "button-primary"} disabled={command.busy || previewBusy} aria-busy={previewBusy}>{previewBusy ? copyText("Đang tính…") : copyText("Xem trước đề nghị")}</button>{currentPreview && <section role="status"><h3>{copyText("Xác nhận bản xem trước")}</h3><p>{FINANCE_KINDS[form.kind]} · {money(currentPreview.amount_vnd)}{phrase(" · Đối tượng {0}", form.target_id)}</p>{currentPreview.allocations?.map(a => <p key={a.invoice_id}>{a.invoice_id}: {money(a.amount_vnd)}</p>)}<p>{copyText("Hồ sơ sẽ được trình người khác duyệt trước khi thực hiện.")}</p><button type="button" className="button-primary" disabled={command.busy} onClick={() => command.run('/finance/commands', { ...currentPreview.payload, expected_hash: currentPreview.calculation_hash })}>{copyText("Lưu đề nghị từ bản xem trước")}</button></section>}</form>;
}

export function ReceivablePanel({ client, unitId, manager = false }) {
  const state = usePortalData(client, '/finance/ar', unitId ? { unit_id: unitId } : {}, manager || !!unitId);
  const command = usePortalCommand(client, state.refresh); const [form, setForm] = useState({ invoice_id: '', invoice_item_id: '', kind: 'DISPUTE', amount_vnd: '', due_on: '', reason: '', include_disputed: '' });
  const set = key => e => setForm(v => ({ ...v, [key]: e.target.value }));
  const invoice = state.data?.items?.find(i => i.id === form.invoice_id);
  return <Page title={copyText("Công nợ & theo dõi thanh toán")} description={copyText("Tranh chấp được theo dõi riêng và giữ số nợ trên hóa đơn.")} onRefresh={state.refresh}><State state={state} /><State state={command} /><dl className="portal-facts">{Object.entries(state.data?.aging || {}).map(([k, v]) => <div key={k}><dt>{{ CURRENT: 'Chưa quá hạn', '1_30': 'Quá hạn 1–30 ngày', '31_60': '31–60 ngày', '61_90': '61–90 ngày', OVER_90: 'Trên 90 ngày', NO_DUE_DATE: 'Chưa có hạn thanh toán' }[k]}</dt><dd>{money(v)}</dd></div>)}</dl><p>{copyText("Dư sổ công nợ: ")}{money(state.data?.ledger_balance_vnd)}</p><form className="surface portal-form" onSubmit={e => { e.preventDefault(); command.run('/finance/ar', { invoice_id: form.invoice_id, invoice_item_id: form.invoice_item_id || null, kind: form.kind, amount_vnd: Number(form.amount_vnd), due_on: form.due_on || null, reason: form.reason, include_disputed: form.include_disputed === '' ? null : form.include_disputed === 'yes' }); }}><h2>{manager ? copyText("Lập hồ sơ theo dõi nợ") : copyText("Gửi tranh chấp / cam kết")}</h2><div className="portal-grid"><Field label={copyText("Loại")}><select value={form.kind} onChange={set('kind')}><option value="DISPUTE">{copyText("Tranh chấp")}</option><option value="PROMISE">{copyText("Cam kết trả")}</option>{manager && <option value="REMINDER">{copyText("Nhắc nợ")}</option>}</select></Field><Field label={copyText("Hóa đơn")}><select required value={form.invoice_id} onChange={set('invoice_id')}><option value="">{copyText("Chọn hóa đơn")}</option>{state.data?.items?.filter(i => i.outstanding_vnd > 0).map(i => <option key={i.id} value={i.id}>{i.invoice_number} · {money(i.outstanding_vnd)}</option>)}</select></Field><Field label={copyText("Dòng hóa đơn (nếu có)")} value={form.invoice_item_id} onChange={set('invoice_item_id')} /><Field label={copyText("Số tiền (VND)")} type="number" min="1" max={invoice?.outstanding_vnd} step="1" required value={form.amount_vnd} onChange={set('amount_vnd')} /><Field label={copyText("Ngày cam kết trả")} type="date" required={form.kind === 'PROMISE'} value={form.due_on} onChange={set('due_on')} /><Field label={copyText("Lý do / nội dung")} required minLength={3} value={form.reason} onChange={set('reason')} />{form.kind === 'REMINDER' && <Field label={copyText("Nhắc phần đang tranh chấp")}><select required value={form.include_disputed} onChange={set('include_disputed')}><option value="">{copyText("Chọn chính sách cho lần nhắc")}</option><option value="no">{copyText("Loại phần tranh chấp")}</option><option value="yes">{copyText("Bao gồm phần tranh chấp")}</option></select></Field>}</div><button type="submit" className="button-primary" disabled={command.busy}>{copyText("Ghi nhận")}</button></form><Records items={state.data?.cases}>{r => <article key={r.id} className="surface portal-record"><strong>{codeLabel(r.kind)} · {money(r.amount_vnd)}</strong><Badge status={r.status} /><p>{r.reason} · {r.due_on}</p>{manager && r.status === 'OPEN' && <ArResolution client={client} row={r} onDone={state.refresh} />}</article>}</Records><details><summary>{copyText("Sổ công nợ")}</summary>{state.data?.ledger?.map(e => <p key={e.id}>{e.effective_at} · {phrase("{0} · Nợ ", e.entry_type)}{money(e.debit_vnd)}{copyText(" / Có ")}{money(e.credit_vnd)}</p>)}</details></Page>;
}

function ArResolution({ client, row, onDone }) {
  const command = usePortalCommand(client, onDone); const [reason, setReason] = useState(''); const [action, setAction] = useState('RESOLVE');
  return <form onSubmit={e => { e.preventDefault(); command.run(`/finance/ar/${row.id}/actions`, { action, reason, expected_version: row.version, data: {} }); }}><State state={command} /><Field label={copyText("Kết quả")}><select value={action} onChange={e => setAction(e.target.value)}>{['RESOLVE', 'REJECT', ...(row.kind === 'PROMISE' ? ['FULFILLED', 'BROKEN'] : [])].map(k => <option key={k} value={k}>{codeLabel(k)}</option>)}</select></Field><Field label={copyText("Lý do xử lý")} required value={reason} onChange={e => setReason(e.target.value)} /><button type="submit" className="button-primary" disabled={command.busy}>{copyText("Lưu kết quả")}</button></form>;
}

function ApprovalControl({ client, account, options }) {
  const policies = usePortalData(client, '/finance/policies');
  const delegations = usePortalData(client, '/finance/delegations');
  const scopes = usePortalData(client, '/options');
  const command = usePortalCommand(client, () => { policies.refresh(); delegations.refresh(); });
  const [policy, setPolicy] = useState({ code: 'BILLING', purpose: '', max_amount_vnd: '', approval_roles: ['director'] });
  const [delegate, setDelegate] = useState({ building_id: '', delegate_account_id: '', purpose: 'BILLING', valid_from: '', valid_to: '', reason: '' });
  const [editId, setEditId] = useState('');
  const administrative = account?.roles?.some(role => ['admin', 'director'].includes(role));
  const choices = { BILLING: 'Duyệt bản tính phí', ...FINANCE_KINDS };
  const selectKind = (value, onChange) => (
    <select value={value} onChange={onChange}>
      {Object.entries(choices).map(([code, label]) => <option value={code} key={code}>{copyText(label)}</option>)}
    </select>
  );
  const savePolicy = event => {
    event.preventDefault();
    const data = { ...policy, max_amount_vnd: Number(policy.max_amount_vnd) };
    const row = policies.data?.items?.find(item => item.id === editId);
    if (row) {
      command.run(`/finance/policies/${row.id}/actions`, { action: 'UPDATE', reason: policy.purpose, expected_version: row.version, data });
    } else {
      command.run('/finance/policies', data);
    }
  };
  const createDelegation = event => {
    event.preventDefault();
    command.run('/finance/delegations', {
      ...delegate,
      valid_from: new Date(delegate.valid_from).toISOString(),
      valid_to: new Date(delegate.valid_to).toISOString(),
    });
  };
  const changePolicy = key => event => {
    const value = event.target.value;
    setPolicy(previous => ({ ...previous, [key]: value }));
  };
  const changeDelegate = key => event => {
    const value = event.target.value;
    setDelegate(previous => ({ ...previous, [key]: value }));
  };
  return <section className="finance-approval">
    <State state={command} />
    <State state={policies} />
    <State state={delegations} />
    <State state={scopes} />
    <p>{copyText("Mọi quy trình yêu cầu người lập khác người duyệt. Chính sách quy định vai trò và hạn mức; ủy nhiệm chỉ áp dụng trong tòa, nghiệp vụ và thời hạn đã chọn.")}</p>
    {administrative && <>
      <form className="surface portal-form" onSubmit={savePolicy}>
        <h2>{copyText(editId ? "Cập nhật chính sách duyệt" : "Thiết lập chính sách duyệt")}</h2>
        <div className="portal-grid">
          <Field label={copyText("Nghiệp vụ")}>{selectKind(policy.code, changePolicy('code'))}</Field>
          <Field label={copyText("Mục đích / lý do")} required minLength={3} value={policy.purpose} onChange={changePolicy('purpose')} />
          <Field label={copyText("Hạn mức tối đa (VND)")} type="number" min="1" required value={policy.max_amount_vnd} onChange={changePolicy('max_amount_vnd')} />
          <fieldset className="portal-permissions">
            <legend>{copyText("Vai trò được duyệt")}</legend>
            {['admin', 'director', 'accountant'].map(role => (
              <label key={role}>
                <input type="checkbox" checked={policy.approval_roles.includes(role)} onChange={event => {
                  const checked = event.target.checked;
                  setPolicy(previous => ({
                    ...previous,
                    approval_roles: checked ? [...previous.approval_roles, role] : previous.approval_roles.filter(value => value !== role),
                  }));
                }} />
                {codeLabel(role)}
              </label>
            ))}
          </fieldset>
        </div>
        <button className="button-primary" type="submit" disabled={command.busy}>{copyText("Lưu chính sách")}</button>
      </form>
      <form className="surface portal-form" onSubmit={createDelegation}>
        <h2>{copyText("Ủy nhiệm duyệt có thời hạn")}</h2>
        <div className="portal-grid">
          <Field label={copyText("Tòa nhà")}>
            <select required value={delegate.building_id} onChange={changeDelegate('building_id')}>
              <option value="">{copyText("Chọn tòa nhà")}</option>
              {scopes.data?.buildings?.map(building => <option key={building.id} value={building.id}>{building.name}</option>)}
            </select>
          </Field>
          <Field label={copyText("Người nhận ủy nhiệm")}>
            <select required value={delegate.delegate_account_id} onChange={changeDelegate('delegate_account_id')}>
              <option value="">{copyText("Chọn nhân sự tài chính")}</option>
              {options.staff_accounts?.map(staff => <option key={staff.id} value={staff.id}>{staff.name}</option>)}
            </select>
          </Field>
          <Field label={copyText("Nghiệp vụ")}>{selectKind(delegate.purpose, changeDelegate('purpose'))}</Field>
          {[['valid_from', 'Bắt đầu'], ['valid_to', 'Kết thúc']].map(([key, label]) => (
            <Field key={key} label={copyText(label)} type="datetime-local" required value={delegate[key]} onChange={changeDelegate(key)} />
          ))}
          <Field label={copyText("Lý do")} required value={delegate.reason} onChange={changeDelegate('reason')} />
        </div>
        <button className="button-primary" type="submit" disabled={command.busy}>{copyText("Tạo ủy nhiệm")}</button>
      </form>
    </>}
    <Records items={policies.data?.items}>{item => <>
      <strong>{copyText(choices[item.code])}</strong>
      <p>{item.purpose} · {item.data.approval_roles.map(codeLabel).join(', ')} · {money(item.data.max_amount_vnd)}</p>
      {administrative && <button className="button-secondary" type="button" disabled={command.busy} onClick={() => {
        setEditId(item.id);
        setPolicy({ code: item.code, purpose: item.purpose, ...item.data });
      }}>{copyText("Sửa chính sách")}</button>}
    </>}</Records>
    <Records items={delegations.data?.items}>{item => <>
      <p>{item.delegate_account_id} · {copyText(choices[item.purpose])} · {item.valid_from} → {item.valid_to} · {copyText(item.revoked ? "Đã thu hồi" : "Chưa thu hồi")}</p>
      {administrative && !item.revoked && <button className="button-danger" type="button" disabled={command.busy} onClick={() => command.run(
        `/finance/delegations/${item.id}/actions`,
        { action: 'REVOKE', reason: 'Thu hồi ủy nhiệm theo quyết định quản lý.', expected_version: item.version, data: {} }
      )}>{copyText("Thu hồi ủy nhiệm")}</button>}
    </>}</Records>
  </section>;
}
