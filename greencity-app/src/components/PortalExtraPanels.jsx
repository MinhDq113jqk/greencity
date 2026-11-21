import { message as copyText, phrase } from "../preferences/messages.js";
import { ContentExecution } from './SadCompletionPanels';
import { AccountProfilePanel } from './AccountControlPanels';
import { DisplaySettings } from '../preferences/Preferences.jsx';
import React, { useEffect, useRef, useState } from 'react';
import { PortalAdjustmentPanel } from './PortalAdjustmentPanel';
import { ParameterAction, CommunityParticipation, NotificationPreferences, ResidentOperationalDossiers } from './OperationalWorkspacePanel';
import { FeeCalculationDetails } from './FeeCalculationDetails';
import { Action, Badge, Field, Page, Records, State, money, usePortalCommand, usePortalData, when } from './PortalPanels';

export function ServicesPanel({ client, unitId, manager = false }) {
  const state = usePortalData(client, '/enrollments', { unit_id: unitId });
  const catalog = usePortalData(client, '/resources', { kind: 'SERVICE', unit_id: unitId });
  const command = usePortalCommand(client, state.refresh); const [resourceId, setResourceId] = useState('');
  return <Page title={copyText("Dịch vụ bổ sung")} description={copyText("Đăng ký dịch vụ và theo dõi phí đã công bố.")} onRefresh={state.refresh}><State state={state} /><State state={command} />
    {!manager && <form className="surface portal-form" onSubmit={async e => { e.preventDefault(); await command.run('/enrollments', { unit_id: unitId, resource_id: resourceId }); }}><State state={catalog} /><Field label={copyText("Dịch vụ")}><select value={resourceId} onChange={e => setResourceId(e.target.value)} required><option value="">{copyText("Chọn dịch vụ")}</option>{catalog.data?.items?.filter(r => r.status === 'OPEN').map(r => <option key={r.id} value={r.id}>{r.name} · {money(r.fee_vnd)}{r.policy.recurring ? copyText("/kỳ") : copyText("/lượt")}</option>)}</select></Field><button className="resident-primary" disabled={command.busy}>{copyText("Đồng ý phí và gửi đăng ký")}</button></form>}
    {!state.loading && !state.error && <Records items={state.data?.items}>{r => <><div className="portal-record-head"><h2>{catalog.data?.items?.find(c => c.id === r.resource_id)?.name || copyText("Đăng ký dịch vụ")}</h2><Badge status={r.status} /></div><p>{copyText("Phí ")}{money(r.policy_snapshot.fee_vnd)}{r.policy_snapshot.recurring ? copyText("/kỳ") : copyText("/lượt")}</p><div className="portal-actions">{manager && r.status === 'PENDING' && <><Action row={r} action="APPROVE" effectiveDate label={copyText("Phê duyệt")} command={command} path={`/enrollments/${r.id}/actions`} /><Action row={r} action="REJECT" label={copyText("Từ chối")} command={command} path={`/enrollments/${r.id}/actions`} /></>}{r.policy_snapshot.recurring && r.status === 'ACTIVE' && <Action row={r} action="PAUSE" effectiveDate label={copyText("Tạm dừng dịch vụ và thu phí")} command={command} path={`/enrollments/${r.id}/actions`} />}{r.policy_snapshot.recurring && r.status === 'PAUSED' && <Action row={r} action="RESUME" effectiveDate label={copyText("Tiếp tục dịch vụ và thu phí")} command={command} path={`/enrollments/${r.id}/actions`} />}{['PENDING', 'ACTIVE', 'PAUSED'].includes(r.status) && <Action row={r} action="END" effectiveDate label={copyText("Chấm dứt đăng ký")} command={command} path={`/enrollments/${r.id}/actions`} />}</div></>}</Records>}
  </Page>;
}

function FeeSourcePreview({ client, row, periodId, command }) {
  const preview = usePortalData(client, `/fee-sources/${row.id}/preview`, { period_id: periodId }, !!periodId);
  if (!periodId) return <p>{copyText("Chọn kỳ kế toán để xem trước phí.")}</p>;
  return <div><State state={preview} />{preview.data && <>
    <FeeCalculationDetails calculation={preview.data.calculation} />
    <p>{copyText("Số tiền vào kỳ đã chọn: ")}{money(preview.data.calculation.amount_vnd)}.</p>
    <button className="button-secondary" disabled={command.busy || preview.loading} onClick={preview.refresh}>{copyText("Tính lại số tiền")}</button>
    {preview.data.posted_invoice_id ? <p>{copyText("Đã lập hóa đơn cho nguồn phí trong kỳ này.")}</p> : <button className="button-secondary"
      disabled={command.busy || preview.loading || !!preview.error || preview.data.calculation.amount_vnd <= 0}
      onClick={() => command.run(`/fee-sources/${row.id}/post`, { period_id: periodId,
        expected_version: preview.data.source_version, calculation_hash: preview.data.calculation_hash })}>{copyText("Xác nhận số tiền và lập hóa đơn ")}</button>}
  </>}</div>;
}

function PeriodSelector({ client, value, onChange, buildingId }) {
  const [state, setState] = useState({ items: [], loading: true, error: null });
  useEffect(() => { const c = new AbortController(); client.listAccountingPeriods({ signal: c.signal }).then(r => setState({ items: r.items, loading: false })).catch(error => { if (error.name !== 'AbortError') setState({ items: [], error, loading: false }); }); return () => c.abort(); }, [client]);
  return <><State state={state} /><Field label={copyText("Kỳ kế toán đang mở")}><select value={value} onChange={e => onChange(e.target.value)} required><option value="">{copyText("Chọn kỳ")}</option>{state.items?.filter(r => (!buildingId || r.building_id === buildingId) && ['OPEN', 'CLOSING'].includes(r.status)).map(r => <option key={r.id} value={r.id}>{r.period_start} → {r.period_end}</option>)}</select></Field></>;
}

export function PaymentsPanel({ client, unitId, manager = false }) {
  const invoices = usePortalData(client, '/invoices', { unit_id: unitId }, !!unitId);
  const intents = usePortalData(client, '/payment-intents', { unit_id: unitId });
  const sources = usePortalData(client, '/fee-sources', { unit_id: unitId });
  const command = usePortalCommand(client, () => { invoices.refresh(); intents.refresh(); sources.refresh(); });
  const [periodId, setPeriodId] = useState(''); const [paymentUrl, setPaymentUrl] = useState('');
  return <Page heading={manager ? 'h2' : 'h1'} title={manager ? copyText("Phí & đối soát VNPay") : copyText("Thanh toán")} description={copyText("Số tiền lấy từ hóa đơn máy chủ. Kết quả được ghi nhận sau xác nhận VNPay.")} onRefresh={() => { invoices.refresh(); intents.refresh(); sources.refresh(); }}><State state={command} /><State state={invoices} /><State state={intents} />
    {!manager && !intents.loading && !intents.data?.configured && <p className="portal-terms">{copyText("VNPay chưa được cấu hình cho khu đô thị. Bạn vẫn có thể theo dõi hóa đơn và liên hệ kế toán.")}</p>}
    {paymentUrl && <p className="portal-terms"><a href={paymentUrl} rel="noopener noreferrer">{copyText("Tiếp tục thanh toán tại VNPay")}</a></p>}
    {manager && <PeriodSelector client={client} value={periodId} onChange={setPeriodId} />}
    {!invoices.loading && !invoices.error && <Records items={invoices.data?.items} empty={unitId ? copyText("Chưa có hóa đơn được phát hành.") : copyText("Chọn căn hộ để xem hóa đơn.")}>{r => <><div className="portal-record-head"><h2>{r.invoice_number || r.id}</h2><Badge status={r.status} /></div><p>{copyText("Tổng ")}{money(r.total_vnd)}{copyText(" · Còn phải trả ")}{money(r.outstanding_vnd)}</p><ul>{r.items?.map(line => <li key={line.id}>{copyText(line.description) || line.fee_code} · {money(line.amount_vnd)}<FeeCalculationDetails calculation={line.calculation_snapshot} /></li>)}</ul>{!manager && ['ISSUED', 'PARTIALLY_PAID'].includes(r.status) && r.outstanding_vnd > 0 && <button className="resident-primary" disabled={command.busy || !intents.data?.configured} onClick={async () => { const result = await command.run('/payment-intents', { unit_id: unitId, invoice_id: r.id }); if (result?.payment_url) setPaymentUrl(result.payment_url); }}>{copyText("Tạo lệnh thanh toán VNPay")}</button>}</>}</Records>}
    <h2>{copyText("Lịch sử lệnh thanh toán")}</h2>{!intents.loading && !intents.error && <Records items={intents.data?.items}>{r => <><div className="portal-record-head"><h3>{money(r.amount_vnd)}</h3><Badge status={r.status} /></div><p>{phrase("Mã đối chiếu {0} · ", r.reference)}{when(r.created_at)}{r.provider_transaction ? phrase(" · Giao dịch VNPay {0}", r.provider_transaction) : ''}</p>{!r.payment_id && ['PENDING', 'EXPIRED', 'FAILED', 'RECONCILIATION'].includes(r.status) && intents.data?.configured && <Action row={r} action="QUERY" label={copyText("Truy vấn kết quả VNPay")} command={command} path={`/payment-intents/${r.id}/query`} />}{r.payment_id && <p>{phrase("Biên nhận: {0} · Nhận tiền ", r.payment_id)}{when(r.provider_received_at)}</p>}{manager && r.status === 'RECONCILIATION' && <Action row={r} action="RECONCILE" label={copyText("Đối soát vào kỳ đã chọn")} command={command} data={{ period_id: periodId }} path={`/payment-intents/${r.id}/reconcile`} />}</>}</Records>}
    <h2>{copyText("Nguồn phí đã đăng ký")}</h2><State state={sources} />{!sources.loading && !sources.error && <Records items={sources.data?.items}>{r => <><h3>{copyText(r.description)}</h3><Badge status={r.status} /><p>{money(r.amount_vnd)}{r.recurring ? copyText("/kỳ") : copyText("/lượt")}{copyText(" · Hiệu lực ")}{r.valid_from}{r.valid_to ? ` → ${r.valid_to}` : ''}</p><p>{copyText("Đã lập ")}{r.postings?.length || 0}{copyText(" hóa đơn.")}</p>{r.recurring && <ul>{r.intervals?.map(interval => <li key={interval.id}>{copyText("Thu phí từ ")}{interval.starts_on}{interval.ends_on ? phrase(" đến trước {0}", interval.ends_on) : copyText(" đến khi có thay đổi")} · {money(interval.amount_vnd)}{copyText("/kỳ.")}</li>)}</ul>}{manager && <FeeSourcePreview key={`${r.id}:${r.version}:${periodId}`} client={client} row={r} periodId={periodId} command={command} />}</>}</Records>}
    <PortalAdjustmentPanel client={client} unitId={unitId} invoices={invoices.data?.items} intents={intents.data?.items} periodId={periodId} manager={manager} />
  </Page>;
}

export function DepositsPanel({ client, unitId, manager = false }) {
  const state = usePortalData(client, '/deposits', { unit_id: unitId }); const command = usePortalCommand(client, state.refresh);
  const dossiers = usePortalData(client, '/dossiers', { unit_id: unitId }, manager);
  const [setup, setSetup] = useState({ dossier_id: '', required_vnd: '', reason: '' }); const [move, setMove] = useState({ action: 'RECEIVE', amount_vnd: '', reference: '', reason: '' });
  return <Page title={copyText("Hồ sơ cọc")} description={copyText("Theo dõi tiền thực nhận, khấu trừ, giải tỏa và hoàn trả theo chứng từ.")} onRefresh={state.refresh}><State state={state} /><State state={command} />
    {manager && <form className="surface portal-form" onSubmit={async e => { e.preventDefault(); const row = dossiers.data?.items?.find(r => r.id === setup.dossier_id); if (row) await command.run(`/dossiers/${row.id}/deposit`, { action: 'CONFIGURE', expected_version: row.version, reason: setup.reason, data: { required_vnd: Number(setup.required_vnd) } }); }}><h2>{copyText("Thiết lập cọc cải tạo")}</h2><State state={dossiers} /><div className="portal-grid"><Field label={copyText("Hồ sơ cải tạo")}><select value={setup.dossier_id} onChange={e => setSetup(v => ({ ...v, dossier_id: e.target.value }))} required><option value="">{copyText("Chọn hồ sơ")}</option>{dossiers.data?.items?.filter(r => r.kind === 'RENOVATION' && ['SUBMITTED', 'WAITING_INFO'].includes(r.status)).map(r => <option key={r.id} value={r.id}>{r.title}</option>)}</select></Field><Field label={copyText("Số tiền cọc yêu cầu (VND)")} type="number" min="0" max="9999999999" value={setup.required_vnd} onChange={e => setSetup(v => ({ ...v, required_vnd: e.target.value }))} required /><Field label={copyText("Căn cứ áp dụng")} minLength={3} value={setup.reason} onChange={e => setSetup(v => ({ ...v, reason: e.target.value }))} required /></div><button className="resident-primary" disabled={command.busy}>{copyText("Thiết lập cọc")}</button></form>}
    {!state.loading && !state.error && <Records items={state.data?.items}>{r => <><div className="portal-record-head"><h2>{({ LEASE: 'Cọc hợp đồng thuê', RENOVATION: 'Cọc cải tạo', BOOKING: 'Cọc tiện ích', SERVICE: 'Cọc dịch vụ' })[r.source_kind] || copyText("Hồ sơ cọc")}</h2><Badge status={r.status} /></div><p>{copyText("Yêu cầu ")}{money(r.required_vnd)}{copyText(" · Đang giữ ")}{money(r.balance_vnd)}{copyText(" · Được hoàn ")}{money(r.refundable_vnd)}</p><ol className="portal-history">{r.movements?.map(m => <li key={m.id}><strong>{when(m.created_at)} · {m.reference}</strong><span>{{ RECEIVE: 'Nhận cọc', DEDUCT: 'Khấu trừ', RELEASE: 'Giải tỏa', REFUND: 'Hoàn trả' }[m.kind]} {money(m.amount_vnd)} · {m.reason}</span></li>)}</ol>{manager && r.status !== 'CLOSED' && <form className="portal-action-form" onSubmit={async e => { e.preventDefault(); await command.run(`/deposits/${r.id}/actions`, { ...move, amount_vnd: Number(move.amount_vnd), expected_version: r.version }); }}><div className="portal-grid"><Field label={copyText("Nghiệp vụ")}><select value={move.action} onChange={e => setMove(v => ({ ...v, action: e.target.value }))}>{[['RECEIVE', 'Nhận cọc']].map(([key, title]) => <option key={key} value={key}>{copyText(title)}</option>)}</select></Field><Field label={copyText("Số tiền (VND)")} type="number" min="1" value={move.amount_vnd} onChange={e => setMove(v => ({ ...v, amount_vnd: e.target.value }))} required /><Field label={copyText("Mã chứng từ")} minLength={3} maxLength={150} value={move.reference} onChange={e => setMove(v => ({ ...v, reference: e.target.value }))} required /><Field label={copyText("Lý do / căn cứ")} minLength={3} value={move.reason} onChange={e => setMove(v => ({ ...v, reason: e.target.value }))} required /></div><button className="resident-primary" disabled={command.busy}>{copyText("Ghi nhận nghiệp vụ")}</button></form>}</>}</Records>}
  </Page>;
}

function saveDownload(result) { const url = URL.createObjectURL(result.blob); const link = document.createElement('a'); link.href = url; link.download = result.filename; link.click(); setTimeout(() => URL.revokeObjectURL(url), 1000); }
export function DocumentsPanel({ client, unitId, buildingId, manager = false }) {
  const state = usePortalData(client, '/documents', { unit_id: unitId }); const command = usePortalCommand(client, state.refresh);
  const [selected, setSelected] = useState([]);
  const [file, setFile] = useState(null); const [title, setTitle] = useState(''); const [replaces, setReplaces] = useState(''); const [downloadError, setDownloadError] = useState(null);
  const [fileError, setFileError] = useState(null); const [downloadBusy, setDownloadBusy] = useState(false);
  const fileInput = useRef(null); const pendingDownload = useRef(null);
  useEffect(() => () => pendingDownload.current?.abort(), [client, unitId, buildingId]);
  const selectFile = e => {
    const selectedFile = e.target.files?.[0]; setFileError(null); setFile(null);
    if (!selectedFile) return;
    if (!['application/pdf', 'image/png', 'image/jpeg'].includes(selectedFile.type) || selectedFile.size <= 0 || selectedFile.size > 10 * 1024 * 1024) {
      setFileError(new Error('Chọn tệp PDF, PNG hoặc JPEG không rỗng, tối đa 10 MB.')); e.target.value = ''; return;
    }
    setFile(selectedFile);
  };
  const download = async load => {
    if (pendingDownload.current) return;
    const controller = new AbortController(); pendingDownload.current = controller; setDownloadBusy(true); setDownloadError(null);
    try { const result = await load(controller.signal); if (!controller.signal.aborted) saveDownload(result); }
    catch (error) { if (!controller.signal.aborted && error.name !== 'AbortError') setDownloadError(error); }
    finally { if (pendingDownload.current === controller) { pendingDownload.current = null; if (!controller.signal.aborted) setDownloadBusy(false); } }
  };
  return <Page title={copyText("Tài liệu")} description={copyText("Tài liệu riêng theo căn hộ, có lịch sử phiên bản và quyền tải xuống.")} onRefresh={state.refresh}><State state={state} /><State state={command} /><State state={{ error: downloadError }} /><State state={{ error: fileError }} /><button className="button-secondary" disabled={downloadBusy || !selected.length} onClick={() => download(signal => client.downloadDocumentBundle(selected, unitId, { signal }))}>{copyText("Xuất bộ hồ sơ đã chọn")}</button>
    <form className="surface portal-form" onSubmit={async e => { e.preventDefault(); if (file && await command.run('/documents', { title, unit_id: unitId, building_id: unitId ? undefined : buildingId, replaces_id: replaces || undefined }, file)) { setFile(null); if (fileInput.current) fileInput.current.value = ''; setTitle(''); setReplaces(''); } }}><div className="portal-grid"><Field label={copyText("Tên tài liệu")} value={title} onChange={e => setTitle(e.target.value)} minLength={3} maxLength={200} required /><Field label={copyText("Tệp PDF / PNG / JPEG (tối đa 10 MB)")}><input ref={fileInput} type="file" accept="application/pdf,image/png,image/jpeg" onChange={selectFile} required /></Field><Field label={copyText("Thay phiên bản của")}><select value={replaces} onChange={e => setReplaces(e.target.value)}><option value="">{copyText("Tài liệu mới")}</option>{state.data?.items?.map(r => <option key={r.id} value={r.id}>{phrase("{0} · phiên bản {1}", r.title, r.content_version)}</option>)}</select></Field></div><button className="resident-primary" disabled={command.busy || !file || (!unitId && !buildingId)}>{copyText("Tải tài liệu")}</button></form>
    {!state.loading && !state.error && <Records items={state.data?.items}>{r => <><div className="portal-record-head"><h2>{r.title}</h2><label><input type="checkbox" checked={selected.includes(r.id)} onChange={e => setSelected(v => e.target.checked ? [...v, r.id] : v.filter(id => id !== r.id))} />{copyText(" Chọn xuất hồ sơ")}</label><Badge status={r.revoked_at ? 'REVOKED' : r.published ? 'PUBLISHED' : 'DRAFT'} /></div><p>{phrase("Phiên bản {0} · ", r.content_version)}{Math.ceil(r.size_bytes / 1024)} KB · {when(r.created_at)}</p><div className="portal-actions"><button type="button" className="button-secondary" disabled={downloadBusy} onClick={() => download(signal => client.downloadPortalDocument(r.id, unitId, { signal }))}>{copyText("Tải xuống")}</button>{manager && !r.revoked_at && <><Action row={r} action={r.published ? 'WITHDRAW' : 'PUBLISH'} label={r.published ? copyText("Ngừng công bố") : copyText("Công bố")} path={`/documents/${r.id}/actions`} command={command} /><Action row={r} action="REVOKE" label={copyText("Thu hồi tài liệu")} path={`/documents/${r.id}/actions`} command={command} /><ParameterAction row={r} verb="VERIFY" label={copyText("Xác minh & thời hạn")} path={`/documents/${r.id}/actions`} command={command} fields={[["expires_on", "date", false], ["retain_until", "date", false]]} /><Action row={r} action="INCOMPLETE" label={copyText("Yêu cầu bổ sung")} path={`/documents/${r.id}/actions`} command={command} /><Action row={r} action="ARCHIVE" label={copyText("Kết thúc lưu giữ")} path={`/documents/${r.id}/actions`} command={command} /></>}</div></>}</Records>}
  </Page>;
}

export function ContentPanel({ client, unitId, buildingId, manager = false }) {
  const state = usePortalData(client, '/content', { unit_id: unitId }); const command = usePortalCommand(client, state.refresh);
  const [form, setForm] = useState({ kind: 'GUIDE', title: '', body: '', publish_at: '', starts_at: '', ends_at: '', document_id: '', options: '', confirmed_rule_reference: '', capacity: '' });
  const docs = usePortalData(client, '/documents', { unit_id: unitId }, manager); const set = field => e => setForm(v => ({ ...v, [field]: e.target.value }));
  return <Page title={copyText("Cẩm nang & lịch")} description={copyText("Thông báo, lịch hoạt động, lịch mất điện/nước và bảo trì trong phạm vi căn hộ.")} onRefresh={state.refresh}><State state={state} /><State state={command} />{!manager && <ResidentOperationalDossiers client={client} unitId={unitId} />}
    {manager && <form className="surface portal-form" onSubmit={async e => { e.preventDefault(); await command.run('/content', { kind: form.kind, title: form.title, body: form.body, policy: { ...(['SURVEY', 'VOTE'].includes(form.kind) ? { options: form.options.split('\n').map(v => v.trim()).filter(Boolean) } : {}), ...(form.confirmed_rule_reference ? { confirmed_rule_reference: form.confirmed_rule_reference } : {}), ...(form.capacity ? { capacity: Number(form.capacity) } : {}) }, unit_id: unitId || null, building_id: buildingId || null, document_id: form.document_id || null, publish_at: new Date(form.publish_at).toISOString(), starts_at: form.starts_at ? new Date(form.starts_at).toISOString() : null, ends_at: form.ends_at ? new Date(form.ends_at).toISOString() : null }); }}><h2>{copyText("Soạn nội dung")}</h2><div className="portal-grid"><Field label={copyText("Loại nội dung")}><select value={form.kind} onChange={set('kind')}>{[['GUIDE', 'Cẩm nang'], ['NOTICE', 'Thông báo'], ['OUTAGE', 'Mất điện / nước'], ['MAINTENANCE', 'Bảo trì'], ['EVENT', 'Hoạt động cộng đồng'], ['SURVEY', 'Khảo sát'], ['VOTE', 'Biểu quyết'], ['MEETING', 'Biên bản & quyết định họp']].map(([key, label]) => <option key={key} value={key}>{copyText(label)}</option>)}</select></Field><Field label={copyText("Tiêu đề")} value={form.title} onChange={set('title')} minLength={3} maxLength={200} required /><Field label={copyText("Công bố từ")} type="datetime-local" value={form.publish_at} onChange={set('publish_at')} required /><Field label={copyText("Lịch bắt đầu")} type="datetime-local" value={form.starts_at} onChange={set('starts_at')} /><Field label={copyText("Lịch kết thúc")} type="datetime-local" value={form.ends_at} onChange={set('ends_at')} /><Field label={copyText("Tài liệu đính kèm")}><select value={form.document_id} onChange={set('document_id')}><option value="">{copyText("Không đính kèm")}</option>{docs.data?.items?.filter(r => r.published).map(r => <option key={r.id} value={r.id}>{r.title}</option>)}</select></Field></div>{['SURVEY', 'VOTE'].includes(form.kind) && <Field label={copyText("Lựa chọn (mỗi dòng một lựa chọn)")}><textarea value={form.options} onChange={set('options')} required /></Field>}{form.kind === 'VOTE' && <Field label={copyText("Căn cứ quy trình biểu quyết đã xác nhận")} value={form.confirmed_rule_reference} onChange={set('confirmed_rule_reference')} minLength={3} maxLength={300} required />}{form.kind === 'EVENT' && <Field label={copyText("Số người tối đa")} type="number" min="1" value={form.capacity} onChange={set('capacity')} />}<Field label={copyText("Nội dung")}><textarea rows={5} minLength={3} maxLength={20000} value={form.body} onChange={set('body')} required /></Field><button className="resident-primary" disabled={command.busy}>{copyText("Lưu bản nháp")}</button></form>}
    {!state.loading && !state.error && <Records items={state.data?.items}>{r => <><div className="portal-record-head"><h2>{r.title}</h2>{manager && <Badge status={r.status} />}</div><p>{when(r.publish_at)}{r.starts_at ? phrase(" · Lịch: {0} → {1}", when(r.starts_at), when(r.ends_at)) : ''}</p><p className="portal-content-body">{r.body}</p>{r.document_id && <p>{copyText("Xem tài liệu đính kèm trong mục Tài liệu.")}</p>}{manager && <div className="portal-actions">{['DRAFT', 'REJECTED'].includes(r.status) && <Action row={r} action="SUBMIT" label={copyText("Trình duyệt")} command={command} path={`/content/${r.id}/actions`} />}{r.status === 'SUBMITTED' && <><Action row={r} action="APPROVE" label={copyText("Duyệt độc lập")} command={command} path={`/content/${r.id}/actions`} /><Action row={r} action="REJECT" label={copyText("Từ chối")} command={command} path={`/content/${r.id}/actions`} /></>}{r.status === 'APPROVED' && <Action row={r} action="PUBLISH" label={copyText("Công bố")} command={command} path={`/content/${r.id}/actions`} />}{r.status === 'PUBLISHED' && <><Action row={r} action="WITHDRAW" label={copyText("Ngừng công bố")} command={command} path={`/content/${r.id}/actions`} /><Action row={r} action="CLOSE" label={copyText("Kết thúc tiếp nhận")} command={command} path={`/content/${r.id}/actions`} /></>}</div>}{<ContentExecution key={`${r.id}:${r.version}`} client={client} row={r} unitId={unitId} manager={manager} onDone={state.refresh} />}{['EVENT', 'SURVEY', 'VOTE'].includes(r.kind) && <CommunityParticipation client={client} row={r} unitId={unitId} manager={manager} />}</>}</Records>}
  </Page>;
}

export function SettingsPanel({ client, onChangePassword, onLogoutAll }) {
  const [form, setForm] = useState({ currentPassword: '', newPassword: '', confirm: '' }); const [state, setState] = useState({});
  return <Page title={copyText("Tài khoản")} description={copyText("Quản lý thông tin đăng nhập, ngôn ngữ và chế độ hiển thị.")}><DisplaySettings /><State state={state} /><AccountProfilePanel client={client} onSessionEnded={onLogoutAll} /><NotificationPreferences client={client} /><form className="surface portal-form" onSubmit={async e => { e.preventDefault(); if (form.newPassword !== form.confirm) { setState({ error: new Error('Mật khẩu nhập lại chưa khớp.') }); return; } setState({ loading: true }); try { await onChangePassword(form); setState({}); } catch (error) { setState({ error }); } }}><div className="portal-grid"><Field label={copyText("Mật khẩu hiện tại")} type="password" autoComplete="current-password" value={form.currentPassword} onChange={e => setForm(v => ({ ...v, currentPassword: e.target.value }))} required /><Field label={copyText("Mật khẩu mới (ít nhất 12 ký tự)")} type="password" autoComplete="new-password" minLength={12} maxLength={128} value={form.newPassword} onChange={e => setForm(v => ({ ...v, newPassword: e.target.value }))} required /><Field label={copyText("Nhập lại mật khẩu mới")} type="password" autoComplete="new-password" value={form.confirm} onChange={e => setForm(v => ({ ...v, confirm: e.target.value }))} required /></div><button className="resident-primary" aria-busy={state.loading} disabled={state.loading}>{copyText(state.loading ? "Đang lưu…" : "Đổi mật khẩu")}</button></form><button className="button-secondary" disabled={state.loading} onClick={async () => { setState({ loading: true }); try { await client.logoutAllSessions(); onLogoutAll(); } catch (error) { setState({ error }); } }}>{copyText("Đăng xuất tất cả thiết bị")}</button></Page>;
}

export function RecoveryForm({ client }) {
  const [mode, setMode] = useState('request'); const [form, setForm] = useState({ username: '', request_id: '', token: '', new_password: '', confirm: '' }); const [state, setState] = useState({}); const set = field => e => setForm(v => ({ ...v, [field]: e.target.value }));
  return <section className="portal-recovery"><div className="portal-tabs"><button type="button" className="button-secondary" onClick={() => setMode('request')}>{copyText("Yêu cầu khôi phục")}</button><button type="button" className="button-secondary" onClick={() => setMode('complete')}>{copyText("Đã có mã khôi phục")}</button></div><State state={state} /><form className="portal-action-form" onSubmit={async e => { e.preventDefault(); setState({ loading: true }); try { if (mode === 'complete' && form.new_password !== form.confirm) throw new Error('Mật khẩu nhập lại chưa khớp.'); const result = mode === 'request' ? await client.requestAccountRecovery(form.username) : await client.completeAccountRecovery({ request_id: form.request_id, token: form.token, new_password: form.new_password }); setState({ notice: result.message }); setForm(v => ({ ...v, token: '', new_password: '', confirm: '' })); } catch (error) { setState({ error }); } }}>{mode === 'request' ? <Field label={copyText("Tên đăng nhập")} autoComplete="username" value={form.username} onChange={set('username')} required /> : <><Field label={copyText("Mã yêu cầu khôi phục")} value={form.request_id} onChange={set('request_id')} required /><Field label={copyText("Mã khôi phục một lần")} type="password" autoComplete="off" value={form.token} onChange={set('token')} required /><Field label={copyText("Mật khẩu mới (ít nhất 12 ký tự)")} type="password" autoComplete="new-password" minLength={12} maxLength={128} value={form.new_password} onChange={set('new_password')} required /><Field label={copyText("Nhập lại mật khẩu mới")} type="password" autoComplete="new-password" value={form.confirm} onChange={set('confirm')} required /></>}<button className="button-primary" disabled={state.loading}>{mode === 'request' ? copyText("Gửi yêu cầu") : copyText("Khôi phục tài khoản")}</button></form></section>;
}

export function RecoveryManagementPanel({ client }) {
  const state = usePortalData(client, '/recovery-requests');
  const [form, setForm] = useState({ reference: '', current_password: '' });
  const [result, setResult] = useState(null);
  const [command, setCommand] = useState({});

  async function verify(event, identifier) {
    event.preventDefault();
    setCommand({ loading: true });
    setResult(null);
    try {
      const response = await client.verifyAccountRecovery(identifier, form);
      setForm({ reference: '', current_password: '' });
      setResult(response);
      setCommand({});
      state.refresh();
    } catch (error) {
      setCommand({ error });
    }
  }

  return <Page title={copyText("Khôi phục tài khoản nhân viên và cư dân")} description={copyText("Xác minh danh tính để gửi mã đến địa chỉ thư điện tử đã xác minh của chủ tài khoản.")} onRefresh={state.refresh}>
    <State state={state} /><State state={command} />
    {result && <div className="portal-terms">
      <p>{phrase("Mã yêu cầu: {0} · Hết hạn ", result.request_id)}{when(result.expires_at)}</p>
      <p>{copyText(result.message)}</p>
      <button className="button-secondary" onClick={() => setResult(null)}>{copyText("Ẩn kết quả")}</button>
    </div>}
    {!state.loading && !state.error && <Records items={state.data?.items}>{row => <>
      <div className="portal-record-head"><h2>{row.username}</h2><Badge status={row.status} /></div>
      <form className="portal-action-form" onSubmit={event => verify(event, row.id)}>
        <Field label={copyText("Mã hồ sơ / căn cứ xác minh danh tính")} minLength={10} maxLength={300} value={form.reference} onChange={event => setForm(values => ({ ...values, reference: event.target.value }))} required />
        <Field label={copyText("Mật khẩu xác thực lại của người xử lý")} type="password" autoComplete="current-password" value={form.current_password} onChange={event => setForm(values => ({ ...values, current_password: event.target.value }))} required />
        <button className="resident-primary" disabled={command.loading}>{copyText("Xác minh và gửi mã")}</button>
      </form>
    </>}</Records>}
  </Page>;
}
