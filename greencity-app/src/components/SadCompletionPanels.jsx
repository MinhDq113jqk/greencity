import { codeLabel, message as copyText, phrase } from "../preferences/messages.js";
import React, { useState, useEffect, useRef } from 'react';
import { ArrowRight, ChevronDown, ChevronUp, Plug, RefreshCw } from 'lucide-react';
import { Action, Badge, Field, Page, Records, State, when, usePortalCommand, usePortalData } from './PortalPanels';

const lines = value => value.split('\n').map(v => v.trim()).filter(Boolean);
const select = (rows, value, change, label) => <Field label={copyText(label)}><select required value={value} onChange={e => change(e.target.value)}><option value="">{copyText("Chọn")}</option>{rows?.map(r => <option key={r.id} value={r.id}>{copyText(r.label)}</option>)}</select></Field>;
const contentFields = row => Object.fromEntries(['building_id', 'unit_id', 'kind', 'title', 'body', 'publish_at', 'starts_at', 'ends_at', 'document_id', 'policy'].map(k => [k, row[k]]));

function localDateTime(value) {
  if (!value) return '';
  const date = new Date(value);
  return new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
}

export function ContentExecution({ client, row, unitId, manager, canApprove = manager, onDone }) {
  const [open, setOpen] = useState(false); const [title, setTitle] = useState(row.title); const [body, setBody] = useState(row.body); const [reason, setReason] = useState('');
  const [participants, setParticipants] = useState(''); const [basis, setBasis] = useState('');
  const [decisions, setDecisions] = useState([{ key: 'D1', title: '', owner_id: '', due_at: '' }]);
  const editsDraft = ['DRAFT', 'REJECTED', 'APPROVED'].includes(row.status);
  const [publishAt, setPublishAt] = useState(() => localDateTime(editsDraft ? row.publish_at : new Date()));
  const [useForAssistant, setUseForAssistant] = useState(row.policy?.assistant_knowledge === true);
  const [startsAt, setStartsAt] = useState(() => localDateTime(row.starts_at));
  const [endsAt, setEndsAt] = useState(() => localDateTime(row.ends_at));
  const guide = row.kind === 'GUIDE' && !row.unit_id;
  const history = usePortalData(client, `/content/${row.id}/chain`, { unit_id: unitId }, open);
  const hasReplacement = history.data?.items.some(item => item.previous_id === row.id);
  const canRevise = ['DRAFT', 'REJECTED', 'PUBLISHED', 'CLOSED'].includes(row.status)
    || (row.kind === 'GUIDE' && ['APPROVED', 'WITHDRAWN'].includes(row.status));
  const revisionTitle = {
    DRAFT: 'Sửa bản nháp',
    REJECTED: 'Sửa bản nháp',
    APPROVED: 'Sửa và trình duyệt lại',
  }[row.status] || 'Tạo bản thay thế để trình duyệt';
  const options = usePortalData(client, '/completion-options', { building_id: row.building_id }, open && manager && Boolean(row.building_id || canApprove));
  const command = usePortalCommand(client, () => { history.refresh(); onDone?.(); });
  return <section className="portal-detail"><button type="button" className="button-secondary" aria-expanded={open} onClick={() => setOpen(v => !v)}>{copyText("Phiên bản & quyết định")}</button>{open && <>
    <State state={history} /><State state={command} /><Records items={history.data?.items}>{r => <><h3>{r.title}</h3><Badge status={r.status} /><p>{r.change_reason || copyText("Công bố đầu tiên")} · {when(r.publish_at)}</p></>}</Records>
    {manager && canRevise && !hasReplacement && <form className="portal-form" onSubmit={e => {
      e.preventDefault();
      const content = { ...contentFields(row), title, body, publish_at: new Date().toISOString() };
      if (guide) {
        content.publish_at = editsDraft && publishAt === localDateTime(row.publish_at)
          ? row.publish_at : new Date(publishAt).toISOString();
        content.policy = { ...row.policy, assistant_knowledge: useForAssistant };
        content.starts_at = startsAt ? new Date(startsAt).toISOString() : null;
        content.ends_at = endsAt ? new Date(endsAt).toISOString() : null;
      }
      command.run(`/content/${row.id}/revision`, { expected_version: row.version, reason, content });
    }}>
      <h3>{copyText(revisionTitle)}</h3><Field label={copyText("Tiêu đề")} required minLength={3} maxLength={200} value={title} onChange={e => setTitle(e.target.value)} /><Field label={copyText("Nội dung")}><textarea required minLength={3} maxLength={20000} value={body} onChange={e => setBody(e.target.value)} /></Field>
      {guide && <>
        <Field label={copyText("Thời điểm công bố")} type="datetime-local" required value={publishAt} onChange={e => setPublishAt(e.target.value)} />
        <Field label={copyText("Hiệu lực từ")} type="datetime-local" value={startsAt} onChange={e => setStartsAt(e.target.value)} />
        <Field label={copyText("Hết hiệu lực lúc")} type="datetime-local" value={endsAt} onChange={e => setEndsAt(e.target.value)} />
        <label><input type="checkbox" checked={useForAssistant} onChange={e => setUseForAssistant(e.target.checked)} /> {copyText("Dùng làm nguồn cho GreenAssistant")}</label>
      </>}
      <Field label={copyText("Lý do sửa / thay thế")} required minLength={3} maxLength={1000} value={reason} onChange={e => setReason(e.target.value)} /><button disabled={command.busy} className="resident-primary">{copyText("Lưu bản sửa")}</button>
    </form>}
    {row.minutes?.participants && <><h3>{copyText("Biên bản")}</h3><p>{copyText("Tham gia: ")}{row.minutes.participants.join(', ')}</p><p>{phrase("Căn cứ kết quả: {0}", row.minutes.result_basis)}</p><Records items={row.minutes.decisions.map(d => ({ ...d, id: d.key }))}>{d => <><h4>{d.key} · {d.title}</h4><p>{copyText("Hạn: ")}{when(d.due_at)}{phrase(" · Đầu mối: {0}", d.owner_id)}</p></>}</Records></>}
    {manager && row.kind === 'MEETING' && row.status === 'PUBLISHED' && !row.minutes?.participants && <form className="portal-form" onSubmit={e => { e.preventDefault(); command.run(`/content/${row.id}/minutes`, { action: 'RECORD_MINUTES', expected_version: row.version, reason: basis, data: { participants: lines(participants), result_basis: basis, decisions: decisions.map(d => ({ ...d, due_at: new Date(d.due_at).toISOString() })) } }); }}>
      <h3>{copyText("Ghi biên bản và giao nhiệm vụ")}</h3><State state={options} /><Field label={copyText("Người tham gia (mỗi dòng một người)")}><textarea required value={participants} onChange={e => setParticipants(e.target.value)} /></Field><Field label={copyText("Căn cứ kết quả")} required minLength={3} maxLength={4000} value={basis} onChange={e => setBasis(e.target.value)} />
      {decisions.map((d, i) => { const change = (key, value) => setDecisions(v => v.map((r, n) => n === i ? { ...r, [key]: value } : r)); return <fieldset key={i}><legend>{phrase("Quyết định {0}", i + 1)}</legend><Field label={copyText("Mã quyết định")} required maxLength={80} value={d.key} onChange={e => change('key', e.target.value)} /><Field label={copyText("Việc cần làm")} required minLength={3} maxLength={200} value={d.title} onChange={e => change('title', e.target.value)} />{select(options.data?.accounts, d.owner_id, value => change('owner_id', value), 'Người phụ trách')}<Field label={copyText("Hạn thực hiện")} type="datetime-local" required value={d.due_at} onChange={e => change('due_at', e.target.value)} />{decisions.length > 1 && <button type="button" onClick={() => setDecisions(v => v.filter((_, n) => n !== i))}>{copyText("Xóa quyết định")}</button>}</fieldset>; })}
      <button type="button" className="button-secondary" disabled={decisions.length >= 100} onClick={() => setDecisions(v => [...v, { key: `D${v.length + 1}`, title: '', owner_id: '', due_at: '' }])}>{copyText("Thêm quyết định")}</button><button disabled={command.busy || options.loading} className="resident-primary">{copyText("Lưu biên bản và tạo nhiệm vụ")}</button>
    </form>}
  </>}</section>;
}

export function CommunityTasksPanel({ client, buildingId, canApprove = true, accountId }) {
  const state = usePortalData(client, '/community-tasks', { building_id: buildingId }); const command = usePortalCommand(client, state.refresh);
  return <Page title={copyText("Nhiệm vụ từ quyết định cộng đồng")} description={copyText("Theo dõi đầu mối, hạn và căn cứ kết quả; cuộc họp chỉ kết thúc khi quyết định đã xử lý.")} onRefresh={state.refresh}><State state={state} /><State state={command} /><Records items={state.data?.items}>{r => { const isOwnerOrManager = canApprove || !accountId || r.owner_id === accountId; return <><h2>{r.decision_key} · {r.title}</h2><Badge status={r.status} /><p>{copyText("Hạn ")}{when(r.due_at)} · {r.owner_id}</p><p>{r.result} {r.evidence_reference}</p>{['OPEN', 'IN_PROGRESS'].includes(r.status) && <>{isOwnerOrManager && <><Action row={r} action="START" label={copyText("Bắt đầu")} path={`/community-tasks/${r.id}/actions`} command={command} /><EvidenceAction row={r} action="COMPLETE" label={copyText("Hoàn thành có căn cứ")} path={`/community-tasks/${r.id}/actions`} command={command} /></>}{canApprove && <EvidenceAction row={r} action="CANCEL" label={copyText("Hủy theo quyết định BQL")} path={`/community-tasks/${r.id}/actions`} command={command} />}</>}</>; }}</Records></Page>;
}

function EvidenceAction({ row, action, label, path, command }) {
  const [evidence, setEvidence] = useState('');
  return <Action {...{ row, action, label, path, command }} data={{ evidence_reference: evidence }}><Field label={copyText("Căn cứ kết quả")} required minLength={3} maxLength={300} value={evidence} onChange={e => setEvidence(e.target.value)} /></Action>;
}

function RequestSla({ client, id, options, accountId }) {
  const state = usePortalData(client, `/requests/${id}/control`); const command = usePortalCommand(client, state.refresh);
  const [owner, setOwner] = useState(''); const [department, setDepartment] = useState(''); const [pause, setPause] = useState(''); const row = state.data;
  return <section className="surface portal-detail"><State state={state} /><State state={command} />{row && <><h2>{row.code} · {row.title}</h2><Badge status={row.status} /><p>{copyText("Hạn xử lý: ")}{when(row.sla_deadline)}{phrase(" · Người giữ trách nhiệm: {0}", row.owner_account_id)}</p><p>{copyText("Chính sách: ")}{row.sla_policy_snapshot?.policy_id ? phrase("{0} / phiên bản {1}", row.sla_policy_snapshot.policy_id, row.sla_policy_snapshot.version) : copyText("Liên tục 24 giờ; chưa có chính sách dừng được công bố.")}</p><Records items={row.sla_pauses.map((p, i) => ({ ...p, id: String(i) }))}>{p => <p>{when(p.started_at)} → {p.ended_at ? when(p.ended_at) : copyText("Đang dừng")} · {p.reason_code} · {p.basis}</p>}</Records>
    {row.sla_pauses.some(p => !p.ended_at) ? <Action row={row} action="RESUME" label={copyText("Tiếp tục tính hạn xử lý")} path={`/requests/${id}/control`} command={command} /> : !!row.sla_policy_snapshot?.pause_reasons?.length && <Action row={row} action="PAUSE" label={copyText("Dừng theo chính sách")} path={`/requests/${id}/control`} command={command} data={{ pause_reason: pause }}><Field label={copyText("Điều kiện được dừng")}><select required value={pause} onChange={e => setPause(e.target.value)}><option value="">{copyText("Chọn")}</option>{row.sla_policy_snapshot.pause_reasons.map(v => <option key={v}>{v}</option>)}</select></Field></Action>}
    {['PENDING', 'ESCALATED'].includes(row.handoff?.status) ? <><p>{phrase("Chuyển tới {0} · {1} · hạn nhận ", row.handoff.to_id, row.handoff.department)}{when(row.handoff.due_at)}</p><Badge status={row.handoff.status} />{(!accountId || row.handoff.to_id === accountId) && <Action row={row} action="ACK" label={copyText("Tôi tiếp nhận trách nhiệm")} path={`/requests/${id}/control`} command={command} />}</> : <Action row={row} action="TRANSFER" label={copyText("Chuyển giao chờ tiếp nhận")} path={`/requests/${id}/control`} command={command} data={{ owner_id: owner, department }}>{select(options?.accounts, owner, setOwner, 'Người nhận')}<Field label={copyText("Bộ phận nhận")} required minLength={3} maxLength={200} value={department} onChange={e => setDepartment(e.target.value)} /></Action>}
    <Action row={row} action="REPEAT_CAUSE" label={copyText("Ghi nguyên nhân lặp lại")} path={`/requests/${id}/control`} command={command} /><p>{copyText("Nguyên nhân: ")}{row.repeat_cause || copyText("Chưa phân loại")}</p>
  </>}</section>;
}

export function SlaControlPanel({ client, buildingId, roles = [], accountId }) {
  const options = usePortalData(client, '/completion-options', { building_id: buildingId }, !!buildingId);
  const state = usePortalData(client, '/sla-policies', { building_id: buildingId }, !!buildingId); const quality = usePortalData(client, '/service-quality', { building_id: buildingId }, !!buildingId);
  const command = usePortalCommand(client, state.refresh); const [id, setId] = useState('');
  const [form, setForm] = useState({ category_id: '', minutes: 480, weekdays: [1, 2, 3, 4, 5], opens_minute: 480, closes_minute: 1020, pause_reasons: '', confirmed_reference: '', handoff_minutes: 60 });
  const field = (key, label, type = 'text', min, max) => <Field {...{ label, type, min, max }} required value={form[key]} onChange={e => setForm(v => ({ ...v, [key]: type === 'number' ? Number(e.target.value) : e.target.value }))} />;
  return <Page title={copyText("Thời hạn xử lý, bàn giao và chất lượng dịch vụ")} description={copyText("Quy định thời hạn được áp dụng ngay khi tạo yêu cầu; khi chờ cư dân bổ sung thông tin, đồng hồ tính hạn không tự dừng.")} onRefresh={() => { state.refresh(); quality.refresh(); }}><State state={options} /><State state={state} /><State state={command} />{!buildingId && <p>{copyText("Chọn một tòa nhà.")}</p>}{buildingId && <>
    {roles.some(r => ['admin', 'director', 'cskh'].includes(r)) && <form className="portal-form" onSubmit={e => { e.preventDefault(); const { category_id, pause_reasons, ...definition } = form; command.run('/sla-policies', { building_id: buildingId, category_id, definition: { ...definition, pause_reasons: lines(pause_reasons) } }); }}><h2>{copyText("Tạo phiên bản chính sách thời hạn xử lý")}</h2>{select(options.data?.categories, form.category_id, value => setForm(v => ({ ...v, category_id: value })), 'Loại yêu cầu')}{field('minutes', 'Phút làm việc cho phép', 'number', 1, 525600)}<Field label={copyText("Ngày làm việc")}><select multiple required value={form.weekdays.map(String)} onChange={e => setForm(v => ({ ...v, weekdays: Array.from(e.target.selectedOptions, o => Number(o.value)) }))}>{[1, 2, 3, 4, 5, 6, 7].map(day => <option key={day} value={day}>{day === 7 ? copyText("Chủ nhật") : phrase("Thứ {0}", day + 1)}</option>)}</select></Field>{field('opens_minute', 'Bắt đầu ca: phút từ 00:00 GMT+7', 'number', 0, 1439)}{field('closes_minute', 'Kết thúc ca: phút từ 00:00 GMT+7', 'number', 1, 1440)}<Field label={copyText("Mã điều kiện được dừng (mỗi dòng một mã; để trống nếu không cho phép)")}><textarea value={form.pause_reasons} onChange={e => setForm(v => ({ ...v, pause_reasons: e.target.value }))} /></Field>{field('confirmed_reference', 'Căn cứ chính sách Ban quản lý đã xác nhận')}{field('handoff_minutes', 'Hạn tiếp nhận bàn giao (phút)', 'number', 1, 10080)}<button disabled={command.busy || options.loading} className="resident-primary">{copyText("Lưu phiên bản nháp")}</button></form>}
    <Records items={state.data?.items}>{r => <><h3>{copyText(options.data?.categories?.find(c => c.id === r.category_id)?.label) || r.category_id}</h3><Badge status={r.status} /><p>{phrase("{0} phút · {1}", r.definition.minutes, r.definition.confirmed_reference)}</p>{r.status === 'DRAFT' && roles.some(role => ['admin', 'director'].includes(role)) && <Action row={r} action="PUBLISH" label={copyText("Duyệt và công bố độc lập")} path={`/sla-policies/${r.id}/actions`} command={command} />}</>}</Records>
    {select(options.data?.requests, id, setId, 'Yêu cầu cần điều phối')}{id && <RequestSla key={id} client={client} id={id} options={options.data} accountId={accountId} />}
    <h2>{copyText("Nhóm nguyên nhân và mức độ hài lòng")}</h2><State state={quality} /><Records items={quality.data?.items?.map(r => ({ ...r, id: r.cause }))}>{r => <><h3>{r.cause === 'UNCLASSIFIED' ? copyText("Chưa phân loại") : r.cause}</h3><p>{phrase("{0} yêu cầu · Điểm hài lòng ", r.count)}{r.csat_average ?? copyText("Chưa có đánh giá")} · {phrase("{0} hồ sơ xử lý", r.cases.length)}</p>{r.request_ids.map(request => <button key={request} className="button-secondary" onClick={() => setId(request)}>{copyText("Mở ")}{copyText(options.data?.requests?.find(q => q.id === request)?.label) || request}</button>)}</>}</Records>
  </>}</Page>;
}

const datasetCounts = ['csv_rows', 'loader_rows', 'units', 'billing_accounts', 'billing_invoices', 'payments', 'operational_meters', 'operational_stock_items', 'operational_expenses', 'treasury_movements', 'assets', 'cleaning_shifts', 'security_incidents', 'security_shifts', 'parcels', 'loader:Unit', 'loader:Person', 'loader:Account', 'loader:Asset', 'loader:CleaningShift', 'loader:SecurityIncident', 'loader:SecurityShift', 'loader:Parcel'];
function datasetExpectations(rows) {
  if (new Set(rows.map(r => r.field)).size !== rows.length) throw new Error('Mỗi chỉ tiêu đối chiếu chỉ được chọn một lần.');
  if (rows.some(r => r.value === '' || !Number.isSafeInteger(Number(r.value)) || Number(r.value) < 0)) throw new Error('Giá trị kỳ vọng phải là số nguyên không âm trong giới hạn an toàn.');
  return Object.fromEntries(rows.map(r => [r.field, Number(r.value)]));
}
function DatasetDetail({ client, id, onDone, canApprove = true }) {
  const state = usePortalData(client, `/init-datasets/${id}`); const command = usePortalCommand(client, () => { state.refresh(); onDone(); }); const row = state.data;
  return <section className="portal-detail"><State state={state} /><State state={command} />{row && <><h3>{row.name}</h3><Badge status={row.effective_status} /><p>{row.source_changed ? copyText("Nguồn thay đổi; cần làm mới và trình lại.") : row.source_digest}</p><p>{copyText("Người kiểm tra: ")}{row.checker_id || copyText("Chưa có")}{copyText(" · Người xác nhận: ")}{row.confirmer_id || copyText("Chưa có")}</p><Records items={row.current_checks.batches.map(r => ({ ...r, id: `${r.kind}:${r.id}` }))}>{b => <><h4>{codeLabel(b.kind)} · {codeLabel(b.status)}</h4><p>{phrase("{0} dòng · hash {1}", b.rows, b.hash)}</p></>}</Records><p>{Object.entries(row.current_checks.counts).map(([key, value]) => `${key}: ${value}`).join(' · ')}</p><Records items={row.current_checks.discrepancies.map((d, i) => ({ ...d, id: String(i) }))} empty={copyText("Các chỉ tiêu đối chiếu khớp.")}>{d => <p>{d.field}{phrase(": kỳ vọng {0}, thực tế ", d.expected)}{d.actual ?? copyText("Thiếu nguồn")}</p>}</Records><p>{row.current_checks.errors.join(' · ')}</p>{!row.source_changed && <>{['DRAFT', 'REJECTED'].includes(row.status) && <Action row={row} action="SUBMIT" label={copyText("Trình kiểm tra")} path={`/init-datasets/${id}/actions`} command={command} />}{canApprove && row.status === 'SUBMITTED' && <Action row={row} action="CHECK" label={copyText("Kiểm tra độc lập")} path={`/init-datasets/${id}/actions`} command={command} />}{canApprove && row.status === 'CHECKED' && <Action row={row} action="CONFIRM" label={copyText("Xác nhận bộ dữ liệu")} path={`/init-datasets/${id}/actions`} command={command} />}{canApprove && ['SUBMITTED', 'CHECKED'].includes(row.status) && <Action row={row} action="REJECT" label={copyText("Trả lại để xử lý sai lệch")} path={`/init-datasets/${id}/actions`} command={command} />}</>}<Action row={row} action="REFRESH" label={copyText("Làm mới nguồn và trình lại")} path={`/init-datasets/${id}/actions`} command={command} /></>}</section>;
}

export function InitDatasetPanel({ client, buildingId, canApprove = true }) {
  const options = usePortalData(client, '/completion-options', { building_id: buildingId }, !!buildingId); const state = usePortalData(client, '/init-datasets', { building_id: buildingId }, !!buildingId);
  const [name, setName] = useState(''); const [csv, setCsv] = useState([]); const [loader, setLoader] = useState([]); const [checks, setChecks] = useState([{ field: 'csv_rows', value: '' }, { field: 'units', value: '' }]); const [values, setValues] = useState([]); const [selected, setSelected] = useState('');
  const command = usePortalCommand(client, state.refresh);
  const [error, setError] = useState(null);
  const createDataset = e => {
    e.preventDefault(); setError(null);
    try {
      if (!buildingId || !(csv.length + loader.length) || !checks.length) throw new Error('Chọn tòa nhà, đợt dữ liệu nguồn và ít nhất một chỉ tiêu đối chiếu.');
      command.run('/init-datasets', { building_id: buildingId, name, manifest: { csv_run_ids: csv, loader_run_ids: loader, expected_counts: datasetExpectations(checks), expected_values: datasetExpectations(values) } });
    } catch (failure) { setError(failure); }
  };
  const batches = (list, chosen, setter, label) => <Field label={copyText(label)}><select multiple value={chosen} onChange={e => setter(Array.from(e.target.selectedOptions, o => o.value))}>{list?.map(r => <option key={r.id} value={r.id}>{copyText(r.label)}</option>)}</select></Field>;
  const expectation = (rows, setter, fields, label) => <fieldset><legend>{copyText(label)}</legend>{rows.map((r, i) => <div className="portal-grid" key={i}><Field label={copyText("Chỉ tiêu")}><select value={r.field} onChange={e => setter(v => v.map((item, n) => n === i ? { ...item, field: e.target.value } : item))}>{fields.map(f => <option key={f}>{f}</option>)}</select></Field><Field label={copyText("Giá trị kỳ vọng")} type="number" min="0" step="1" required value={r.value} onChange={e => setter(v => v.map((item, n) => n === i ? { ...item, value: e.target.value } : item))} /><button type="button" onClick={() => setter(v => v.filter((_, n) => n !== i))}>{copyText("Bỏ chỉ tiêu")}</button></div>)}<button type="button" className="button-secondary" onClick={() => setter(v => [...v, { field: fields[0], value: '' }])}>{copyText("Thêm chỉ tiêu")}</button></fieldset>;
  return <Page title={copyText("Xác nhận dữ liệu khởi tạo")} description={copyText("Dữ liệu sau khi nhập cần được đối chiếu lại với nguồn gốc và có người có thẩm quyền xác nhận chính thức.")} onRefresh={state.refresh}><State state={options} /><State state={state} /><State state={command} /><State state={{ error }} />{!buildingId ? <p>{copyText("Chọn một tòa nhà.")}</p> : <form className="portal-form" onSubmit={createDataset}><Field label={copyText("Tên bộ dữ liệu")} required minLength={3} maxLength={200} value={name} onChange={e => setName(e.target.value)} />{batches(options.data?.csv_batches, csv, setCsv, 'Batch CSV')}{batches(options.data?.loader_batches, loader, setLoader, 'Batch loader theo manifest')}{expectation(checks, setChecks, datasetCounts, 'Đối chiếu số lượng')}{expectation(values, setValues, ['billing_invoices.total_vnd', 'billing_invoices.outstanding_vnd', 'payments.amount_vnd', 'operational_expenses.amount_vnd', 'operational_expenses.paid_vnd'], 'Đối chiếu giá trị (VND)')}<button className="resident-primary" disabled={command.busy || !checks.length || !(csv.length + loader.length)}>{copyText("Lập bộ dữ liệu để đối chiếu")}</button></form>}<Records items={state.data?.items}>{r => <><h2>{r.name}</h2><Badge status={r.effective_status || r.status} /><button className="button-secondary" onClick={() => setSelected(r.id)}>{copyText("Đối chiếu & xác nhận")}</button>{selected === r.id && <DatasetDetail key={`${r.id}:${r.version}`} client={client} id={r.id} canApprove={canApprove} onDone={state.refresh} />}</>}</Records></Page>;
}

export function SourceLinks({ client, source, id, reportId }) {
  const [open, setOpen] = useState(false); const [related, setRelated] = useState(null); const [downloadState, setDownloadState] = useState({}); const [controller] = useState(() => new AbortController());
  useEffect(() => () => controller.abort(), [controller]);
  const download = async doc => { setDownloadState({ loading: true }); try { const file = await client.downloadPortalDocument(doc.id, doc.unit_id, { signal: controller.signal }); if (controller.signal.aborted) return; const url = URL.createObjectURL(file.blob); const a = document.createElement('a'); a.href = url; a.download = file.filename; a.click(); setTimeout(() => URL.revokeObjectURL(url), 1000); setDownloadState({}); } catch (error) { if (!controller.signal.aborted) setDownloadState({ error }); } };
  const path = related ? `/sources/${related.source}/${related.id}` : reportId ? `/control/reports/${reportId}/sources/${source}/${id}` : `/sources/${source}/${id}`;
  const state = usePortalData(client, path, {}, open); const row = state.data;
  return <section className="portal-detail"><button type="button" className="button-secondary" aria-expanded={open} onClick={() => setOpen(v => !v)}>{copyText("Mở hồ sơ nguồn & căn cứ")}</button>{open && <><State state={state} />{row && <><p>{copyText(row.notice) || copyText("Hồ sơ hiện tại trong phạm vi được phép.")}</p>{row.current_differs && <p role="status">{copyText("Dữ liệu hiện tại đã thay đổi so với bản chốt ")}{when(row.snapshot_as_of)}.</p>}<h4>{row.current.code || row.current.title || row.source}</h4><Badge status={row.current.status} /><State state={downloadState} />{row.evidence_documents?.map(doc => <button type="button" className="button-secondary" disabled={downloadState.loading} key={doc.id} onClick={() => download(doc)}>{phrase("Tải tài liệu hiện tại: {0} · v{1}", doc.title, doc.content_version)}</button>)}<p>{copyText("Căn cứ: ")}{row.evidence_reference || copyText("Chưa có căn cứ gắn trực tiếp.")}</p>{row.integration_state && <Badge status={row.integration_state} />}{row.links.map(link => <button type="button" className="button-secondary" key={`${link.source}:${link.id}`} onClick={() => setRelated(link)}>{phrase("Mở {0}", link.label)}</button>)}{related && <button type="button" onClick={() => setRelated(null)}>{copyText("Về nguồn ban đầu")}</button>}</>}</>}</section>;
}

const CAPABILITY_CATEGORIES = [
  ['ALL', 'Tất cả'],
  ['PAYMENT', 'Thanh toán'],
  ['NOTIFICATION', 'Thông báo'],
  ['EXCHANGE', 'Hợp đồng JSON'],
  ['ASSISTANT', 'Trợ lý'],
];
const CAPABILITY_CATEGORY_LABELS = Object.fromEntries(CAPABILITY_CATEGORIES);

export function IntegrationCapabilities({ client, onOpenIntegrations = null, defaultOpen = true, refreshSignal = 0 }) {
  const state = usePortalData(client, '/capabilities');
  const [expanded, setExpanded] = useState(defaultOpen);
  const [category, setCategory] = useState('ALL');
  const refreshRef = useRef(state.refresh);
  refreshRef.current = state.refresh;

  useEffect(() => {
    setExpanded(defaultOpen);
  }, [defaultOpen]);

  useEffect(() => {
    if (refreshSignal > 0) refreshRef.current();
  }, [refreshSignal]);

  const items = state.data?.items || [];
  const total = state.data?.summary?.total ?? items.length;
  const configuredCount = state.data?.summary?.configured ?? items.filter(item => item.status === 'CONFIGURED').length;
  const notConfiguredCount = state.data?.summary?.not_configured ?? Math.max(0, total - configuredCount);
  const hasCategories = items.some(item => item.category);
  const visibleItems = category === 'ALL' ? items : items.filter(item => item.category === category);

  return <section className="capabilities-panel" aria-label={copyText("Kết nối hệ thống")}>
    <div className="capabilities-header">
      <div className="capabilities-heading">
        <h3><Plug size={17} aria-hidden="true" />{copyText("Kết nối hệ thống")}</h3>
        {!state.loading && total > 0 && <div className="capabilities-summary-pills">
          <span className={`portal-badge ${configuredCount === total ? 'status-configured' : ''}`}>
            {phrase("{0} / {1} đã cấu hình", configuredCount, total)}
          </span>
          {notConfiguredCount > 0 && <span className="portal-badge status-not_configured">
            {phrase("{0} chưa cấu hình", notConfiguredCount)}
          </span>}
        </div>}
      </div>
      <div className="capabilities-header-actions">
        <button type="button" className="button-secondary" onClick={state.refresh} disabled={state.loading}>
          <RefreshCw size={14} aria-hidden="true" />{copyText("Làm mới")}
        </button>
        <button type="button" className="button-secondary" aria-expanded={expanded} onClick={() => setExpanded(value => !value)}>
          {expanded ? <ChevronUp size={15} aria-hidden="true" /> : <ChevronDown size={15} aria-hidden="true" />}
          {copyText(expanded ? "Thu gọn" : "Xem chi tiết")}
        </button>
      </div>
    </div>
    <State state={state} />
    {expanded && !state.loading && !state.error && <>
      {hasCategories && <div className="capabilities-filters" role="group" aria-label={copyText("Lọc nhóm kết nối hệ thống")}>
        {CAPABILITY_CATEGORIES.map(([key, label]) => {
          const count = key === 'ALL' ? items.length : items.filter(item => item.category === key).length;
          if (key !== 'ALL' && count === 0) return null;
          return <button
            key={key}
            type="button"
            className="capabilities-filter-chip"
            aria-pressed={category === key}
            onClick={() => setCategory(key)}
          >
            {copyText(label)} ({count})
          </button>;
        })}
      </div>}
      {visibleItems.length > 0 ? <div className="capabilities-grid">
        {visibleItems.map(item => {
          const isConfigured = item.status === 'CONFIGURED';
          const categoryLabel = item.category ? CAPABILITY_CATEGORY_LABELS[item.category] : null;
          return <article key={item.key || item.name} className={`capability-card ${isConfigured ? 'is-configured' : 'is-not-configured'}`}>
            <div className="capability-card-top">
              {categoryLabel ? <span className="capability-category">{copyText(categoryLabel)}</span> : <span />}
              <Badge status={item.status} />
            </div>
            <h4>{copyText(item.name)}</h4>
            {item.description && <p className="capability-desc">{copyText(item.description)}</p>}
            {(item.active_count != null || item.disabled_count != null) && <div className="capability-counts">
              {item.active_count > 0 && <span className="capability-count-chip is-active">{phrase("{0} kênh hoạt động", item.active_count)}</span>}
              {item.disabled_count > 0 && <span className="capability-count-chip is-paused">{phrase("{0} kênh tạm dừng", item.disabled_count)}</span>}
            </div>}
            {item.guidance && <p className="capability-guidance">{copyText(item.guidance)}</p>}
            {item.missing_keys?.length > 0 && <div className="capability-missing">
              <span>{copyText("Biến môi trường cần bổ sung:")}</span>
              <div className="capability-missing-list">
                {item.missing_keys.map(envKey => <code key={envKey}>{envKey}</code>)}
              </div>
            </div>}
            {item.target_operation === 'integrations' && onOpenIntegrations && <div className="capability-actions">
              <button type="button" className="button-secondary" onClick={onOpenIntegrations}>
                {copyText("Mở Hệ thống kết nối")}<ArrowRight size={14} aria-hidden="true" />
              </button>
            </div>}
          </article>;
        })}
      </div> : <p className="surface portal-empty">{copyText(items.length ? "Chưa có kết nối nào trong nhóm này." : "Không có kết nối nào được báo cáo trong phạm vi hiện tại.")}</p>}
    </>}
  </section>;
}
