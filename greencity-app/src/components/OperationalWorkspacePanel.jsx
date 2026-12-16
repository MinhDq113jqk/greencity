import { codeLabel, message as copyText, messageLocale, phrase } from "../preferences/messages.js";
import { SourceLinks } from './SadCompletionPanels';
import { FeeImpact, BudgetComparison, StructuredDetails, AssignmentCandidates, StockReplenishment, ContractProgress } from './SadWorkDetails';
import React, { useEffect, useRef, useState } from 'react';
import { Action, Badge, Field, Page, Records, State, usePortalCommand, usePortalData } from './PortalPanels';
import { fieldLabels, fieldShape, operationKinds, referenceSources, serializeFields } from '../data/operationalForms';

import { SchemaFields as InputFields } from './SchemaFields';
import { ExtensionProgress, ClaimOutcome, ExchangePanel, DeliveryPackage } from './SadExtensionPanels';
import { VerifyViolation, ViolationPhotos } from './FieldEvidence';
import { MeterPhotoPanel } from './MeterPhotoPanel';

const enumLabels = { PROFILE: 'Cập nhật hồ sơ tài sản', WATER: 'Nước', ELECTRICITY: 'Điện', BUDGET: 'Ngân sách', FUND: 'Quỹ', EXPENSE: 'Chi phí', ADVANCE: 'Tạm ứng', AP: 'Công nợ nhà cung cấp', RECEIVE: 'Nhập kho', RESERVE: 'Giữ trước', RELEASE: 'Giải phóng phần giữ', ISSUE: 'Xuất kho', RETURN: 'Trả vật tư', TRANSFER: 'Điều chuyển', COUNT: 'Kiểm kê', DAMAGE: 'Hư hỏng', ACCESS: 'Kiểm soát ra vào', PARKING: 'Bãi xe', METER: 'Đồng hồ', ACCOUNTING: 'Kế toán', BANK: 'Ngân hàng', LIFECYCLE: 'Hiệu lực nghiệp vụ', DOCUMENT_EXPIRY: 'Hết hạn tài liệu', MOVE: 'Điều chuyển', RETIRE: 'Ngừng sử dụng', REPLACE: 'Thay thế', WARRANTY: 'Bảo hành', INSPECTION: 'Kiểm định', OUTAGE: 'Lịch ngừng thiết bị', LABOR: 'Giờ công & chi phí', admin: 'Quản trị', director: 'Giám đốc', cskh: 'CSKH', accountant: 'Kế toán', technical_lead: 'Trưởng kỹ thuật', technician: 'Kỹ thuật viên', cleaning: 'Vệ sinh', security: 'An ninh', resident: 'Cư dân' };
const actionSchema = fields => ({ properties: Object.fromEntries(fields.map(([key, type]) => [key, { type: ['date-time', 'date'].includes(type) ? 'string' : type, ...(['date-time', 'date'].includes(type) ? { format: type } : {}), ...(key === 'role' ? { enum: ['admin', 'director', 'cskh', 'accountant', 'technical_lead', 'technician', 'cleaning', 'security', 'resident'] } : {}) }])), required: fields.filter(([, , required = true]) => required).map(([key]) => key) });

export function ParameterAction({ row, verb, label, command, path, fields = [], options, buildingId }) {
  const [open, setOpen] = useState(false); const [form, setForm] = useState({}); const [reason, setReason] = useState(''); const [error, setError] = useState(null);
  const schema = actionSchema(fields);
  return <div className="portal-inline-action"><button type="button" className="button-secondary" onClick={() => setOpen(!open)} aria-expanded={open} disabled={command.busy}>{copyText(label)}</button>{open && <form className="portal-action-form" onSubmit={async e => { e.preventDefault(); setError(null); try { const result = await command.run(path, { action: verb, expected_version: row.version, reason, data: { ...serializeFields(schema, form), ...(verb === 'SET_ROLE' && buildingId ? { building_id: buildingId } : {}) } }); if (result) setOpen(false); } catch (failure) { setError(failure); } }}><State state={{ error }} /><InputFields schema={schema} form={form} setForm={setForm} options={options} buildingId={buildingId} sourceRecord={row} /><Field label={copyText("Lý do / kết luận")} minLength={3} maxLength={4000} value={reason} onChange={e => setReason(e.target.value)} required /><button className="resident-primary" disabled={command.busy}>{copyText("Xác nhận ")}{label.toLowerCase()}</button></form>}</div>;
}

function DossierEditor({ row, schema, command, path, options, buildingId }) {
  const [open, setOpen] = useState(false); const [reason, setReason] = useState(''); const [error, setError] = useState(null);
  const [form, setForm] = useState(() => Object.fromEntries(Object.entries(schema.properties || {}).map(([key, property]) => {
    let value = row.data[key];
    if (value && fieldShape(property).format === 'date-time') { const date = new Date(value); value = new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16); }
    if (Array.isArray(value) && !referenceSources[key] && !value.some(v => typeof v === 'object')) value = value.join('\n');
    return [key, value ?? ''];
  })));
  return <section><button type="button" className="button-secondary" aria-expanded={open} disabled={command.busy} onClick={() => setOpen(!open)}>{copyText("Sửa hồ sơ trước khi trình")}</button>{open && <form className="portal-action-form" onSubmit={async e => { e.preventDefault(); setError(null); try { if (await command.run(`${path}/${row.id}/actions`, { action: 'EDIT', expected_version: row.version, reason, data: serializeFields(schema, form) })) setOpen(false); } catch (failure) { setError(failure); } }}><State state={{ error }} /><InputFields schema={schema} form={form} setForm={setForm} options={options} buildingId={buildingId} /><Field label={copyText("Lý do sửa")} required minLength={3} maxLength={4000} value={reason} onChange={e => setReason(e.target.value)} /><button className="resident-primary" disabled={command.busy}>{copyText("Lưu bản sửa")}</button></form>}</section>;
}

function History({ client, row }) {
  const [open, setOpen] = useState(false);
  const type = row.parentType || (row.kind && operationKinds[row.kind] ? 'operations_records' : null);
  const state = usePortalData(client, `/control/history/${type || 'operations_records'}/${row.id}`, {}, open && !!type);
  if (!type) return null;
  return <><button className="button-secondary" type="button" onClick={() => setOpen(!open)} aria-expanded={open}>{copyText("Lịch sử xử lý")}</button>{open && <><State state={state} /><Records items={state.data?.items}>{event => <p>{event.created_at} · {codeLabel(event.action)} · {event.reason}</p>}</Records></>}</>;
}

function AccountSessions({ client, row }) {
  const [open, setOpen] = useState(false);
  const state = usePortalData(client, `/control/accounts/${row.id}/sessions`, {}, open);
  return <section><ul>{row.roles?.map((grant, index) => <li key={index}>{codeLabel(grant.role)} · {grant.valid_from || copyText("Mốc bắt đầu chưa ghi ở dữ liệu cũ")} → {grant.valid_to || copyText("Chưa đặt hạn kết thúc")}</li>)}</ul><button type="button" className="button-secondary" onClick={() => setOpen(!open)} aria-expanded={open}>{copyText("Phiên truy cập & lịch sử quyền")}</button>{open && <><State state={state} /><Records items={state.data?.items}>{session => <p>{phrase("Bắt đầu: {0} · Hết hạn: {1} · ", session.created_at, session.expires_at)}{session.revoked_at ? phrase("Đã kết thúc: {0}", session.revoked_at) : copyText("Chưa thu hồi")}</p>}</Records><Records items={state.data?.changes}>{change => <details><summary>{change.created_at} · {codeLabel(change.data.action)} · {change.title}</summary>{['before', 'after'].map(key => <div key={key}><h3>{key === 'before' ? copyText("Trước") : 'Sau'}</h3><p>{change.data[key]?.is_active ? copyText("Được đăng nhập") : copyText("Đã khóa")}</p><ul>{change.data[key]?.roles?.map((grant, index) => <li key={index}>{codeLabel(grant.role)} · {grant.valid_from || copyText("Chưa ghi mốc")} → {grant.valid_to || copyText("Chưa đặt hạn")}</li>)}</ul></div>)}</details>}</Records></>}</section>;
}

function MeterCycleProgress({ client, row }) {
  const [open, setOpen] = useState(false); const state = usePortalData(client, `/operations/records/${row.id}/progress`, {}, open);
  return <section><button type="button" className="button-secondary" onClick={() => setOpen(!open)} aria-expanded={open}>{copyText("Tiến độ ghi đồng hồ")}</button>{open && <><State state={state} /><p>{copyText("Còn thiếu: ")}{state.data?.missing ?? '…'}</p><Records items={state.data?.items}>{meter => <p>{meter.code} · {({ VERIFIED: 'Đã xác minh', UNREADABLE: 'Chưa ghi được', MISSING: 'Thiếu chỉ số' })[meter.status]}{meter.reason && ` · ${meter.reason}`}</p>}</Records></>}</section>;
}

function MeterReconciliation({ client, row, options }) {
  const [open, setOpen] = useState(false); const [dates, setDates] = useState({ starts_on: '', ends_on: '' }); const [query, setQuery] = useState(null);
  const state = usePortalData(client, `/operations/meters/${row.id}/reconciliation`, query || {}, open && !!query);
  const name = id => options?.operational_meters?.find(m => m.id === id)?.label || id;
  const detail = meter => <details key={meter.meter_id}><summary>{name(meter.meter_id)}{copyText(" · Sản lượng ")}{meter.consumption ?? copyText("Chưa đủ dữ liệu")}</summary><Records items={meter.readings}>{reading => <p>{phrase("{0} · Chỉ số {1} · Sản lượng {2}", reading.read_on, reading.value, reading.consumption)}</p>}</Records></details>;
  return <section><button type="button" className="button-secondary" aria-expanded={open} onClick={() => setOpen(!open)}>{copyText("Đối chiếu đầu nguồn & nhánh")}</button>{open && <><form className="portal-action-form" onSubmit={e => { e.preventDefault(); setQuery({ ...dates }); state.refresh(); }}><div className="portal-grid"><Field label={copyText("Mốc đầu (không gồm ngày này)")} type="date" required value={dates.starts_on} onChange={e => setDates(v => ({ ...v, starts_on: e.target.value }))} /><Field label={copyText("Đến hết ngày")} type="date" required min={dates.starts_on} value={dates.ends_on} onChange={e => setDates(v => ({ ...v, ends_on: e.target.value }))} /></div><button className="button-secondary" disabled={state.loading}>{copyText("Tính chênh lệch")}</button></form><State state={state} />{state.data && <><p>{copyText("Chênh lệch: ")}{state.data.difference ?? copyText("Chưa đủ dữ liệu")}{copyText(". Đối chiếu dùng chỉ số xác minh tại cả hai mốc và lịch gắn phủ cùng khoảng đo.")}</p>{detail(state.data.upstream)}{state.data.downstream.map(detail)}</>}</>}</section>;
}

function AssetCostSummary({ client, row }) {
  const [open, setOpen] = useState(false); const state = usePortalData(client, `/operations/assets/${row.data.asset_id}/summary`, {}, open);
  return <section><button type="button" className="button-secondary" onClick={() => setOpen(!open)} aria-expanded={open}>{copyText("Tổng hợp theo tài sản")}</button>{open && <><State state={state} />{state.data && <><p>{phrase("Vật tư ròng: {0} VND · Giờ công: {1} · Chi phí công: {2} VND", state.data.material_cost_vnd, state.data.labor_hours, state.data.labor_cost_vnd)}</p><p>{state.data.warnings?.warranty_active && copyText("Còn bảo hành: cần ghi quyết định trách nhiệm NCC trước chi phí. ")}{state.data.warnings?.inspection_overdue && copyText("Kiểm định đã quá hạn. ")}{state.data.warnings?.inspection_not_recorded && copyText("Chưa ghi nhận hạn kiểm định.")}</p><p>{phrase("Dòng chi phí đã trình: {0} VND", state.data.submitted_cost_vnd)}</p><p>{state.data.note}</p><Records items={state.data.materials}>{item => <p>{item.item_name} · {item.quantity} · {item.cost_vnd} VND · WO {item.work_order_id}</p>}</Records><Records items={state.data.labor}>{item => <p>{item.title} · {phrase("{0} giờ · {1} VND · WO {2}", item.data.hours, item.data.cost_vnd, item.data.work_order_id)}</p>}</Records></>}</>}</section>;
}

function MeterFeeForm({ client, row, options, onDone }) {
  const [tariff, setTariff] = useState(''); const command = usePortalCommand(client, onDone);
  return <form className="portal-action-form" onSubmit={e => { e.preventDefault(); command.run(`/operations/readings/${row.id}/billing`, { expected_version: row.version, tariff_version_id: tariff }); }}><State state={command} /><Field label={copyText("Biểu phí tiêu thụ đã công bố")}><select required value={tariff} onChange={e => setTariff(e.target.value)}><option value="">{copyText("Chọn biểu phí")}</option>{options?.billing_fee_policy_versions?.filter(r => r.building_id === row.building_id).map(r => <option key={r.id} value={r.id}>{copyText(r.label)}</option>)}</select></Field><button className="button-secondary" disabled={command.busy}>{copyText("Lập nguồn phí tiêu thụ")}</button><p>{copyText("Vào Tài chính và công nợ → Nguồn phí và thanh toán để xem trước số tiền và lập hóa đơn.")}</p></form>;
}

const assessmentReasons = {
  NO_PREVIOUS_READING: 'Chưa có chỉ số trước đã xác minh.',
  ASSIGNMENT_BOUNDARY: 'Khoảng đo đi qua mốc đổi vị trí hoặc chưa có lịch gắn đồng hồ đầy đủ.',
  TOO_FEW_PERIODS: 'Chưa đủ sáu kỳ đo tương đương đã xác minh.',
  ZERO_BASELINE: 'Mức tiêu thụ điển hình bằng không, chưa tính được tỷ lệ tăng.',
};

function ConsumptionAssessment({ client, row }) {
  const [open, setOpen] = useState(false);
  const state = usePortalData(client, `/operations/readings/${row.id}/consumption-assessment`, {}, open);
  const result = state.data;
  const unit = result?.commodity === 'WATER' ? 'm³' : 'kWh';
  const format = new Intl.NumberFormat(messageLocale(), { maximumFractionDigits: 4 });
  return <section className="portal-inline-action">
    <button type="button" className="button-secondary" aria-expanded={open} onClick={() => setOpen(value => !value)}>
      {copyText('Đánh giá mức tiêu thụ')}
    </button>
    {open && <><State state={state} />{result && <div role="status" className="portal-detail">
      {result.status === 'INSUFFICIENT_HISTORY' ? <p>{copyText(assessmentReasons[result.reason])}</p> : <>
        <p>{copyText(result.status === 'HIGH_CONSUMPTION' ? 'Phát hiện mức tiêu thụ tăng bất thường.' : 'Không phát hiện mức tăng bất thường.')}</p>
        <p>{phrase('Kỳ này {0} {1} trong {2} ngày. Mức điển hình {3} {1} từ {4} kỳ so sánh.',
          format.format(result.consumption), unit, result.period_days, format.format(result.typical_consumption), result.compared_periods)}</p>
        {result.increase_percent == null && result.minimum_increase_per_30_days != null && <p>
          {phrase('Mức điển hình bằng không. Ngưỡng tăng tối thiểu là {0} {1} quy đổi theo 30 ngày.',
            format.format(result.minimum_increase_per_30_days), unit)}
        </p>}
        {result.status === 'HIGH_CONSUMPTION' && <p>{result.increase_percent == null
          ? copyText('Kiểm tra lại chỉ số và chứng từ.')
          : phrase('Cao hơn mức điển hình {0}%. Kiểm tra lại chỉ số và chứng từ.', format.format(result.increase_percent))}</p>}
      </>}
    </div>}</>}
  </section>;
}

function DomainActions({ client, row, path, name, command, options, buildingId, canAssessConsumption, roles = [] }) {
  const canApprove = !roles.length || roles.some(r => ['admin', 'director'].includes(r));
  const canManageViolation = roles.some(role => ['admin', 'director', 'cskh'].includes(role));
  const verified = row.kind !== 'VIOLATION' || (row.data.subject_account_id && (!row.data.requires_verification || row.data.verification));
  const canVerifyReading = !roles.length || roles.some(r => ['admin', 'director', 'technical_lead'].includes(r));
  const simple = (verb, label) => <Action key={verb} row={row} action={verb} label={copyText(label)} path={`${path}/${row.id}/actions`} command={command} />;
  const param = (verb, label, fields, customPath) => <ParameterAction key={verb} row={row} verb={verb} label={copyText(label)} command={command} path={customPath || `${path}/${row.id}/actions`} fields={fields} options={options} buildingId={buildingId} />;
  if (name === 'meter-assignments') return row.valid_to ? null : param('DETACH', 'Tháo đồng hồ tại mốc đã xác minh', [['valid_to', 'date']]);
  if (name === 'records') return <div className="portal-actions">
    {row.kind === 'INSURANCE_CLAIM' && row.status === 'APPROVED' && simple('CLAIM_SUBMIT', 'Ghi nhận gửi hồ sơ bồi thường')}
    {canApprove && row.kind === 'INSURANCE_CLAIM' && ['SENT','ACCEPTED'].includes(row.status) && <ClaimOutcome key={`${row.id}:${row.version}`} row={row} command={command} path={path} />}
    {row.kind === 'FEE_PUBLICATION' && ['DRAFT', 'REJECTED'].includes(row.status) && simple('PREVIEW', 'Xem trước tác động')}
    {row.kind === 'METER_CYCLE' && ['APPROVED', 'IN_PROGRESS'].includes(row.status) && param('UNREADABLE', 'Ghi lý do chưa ghi được', [['meter_id', 'string']])}
    {['DRAFT', 'REJECTED'].includes(row.status) && simple('SUBMIT', 'Trình duyệt')}
    {row.kind === 'VIOLATION' && <>
      <ViolationPhotos key={`photos-${row.id}-${row.version}`} client={client} row={row} manage={canManageViolation} />
      {canManageViolation && row.status === 'SUBMITTED' && <VerifyViolation key={`verify-${row.id}-${row.version}`} client={client} row={row} command={command} />}
    </>}
    {canApprove && row.status === 'SUBMITTED' && <>{verified && simple('APPROVE', 'Duyệt độc lập')}{simple('REJECT', 'Từ chối')}</>}
    {canApprove && ['RULE', 'SOP', 'MASTER_DATA', 'ORGANIZATION', 'EMERGENCY_PLAN'].includes(row.kind) && row.status === 'APPROVED' && !row.data.valid_to && param('END_EFFECTIVITY', 'Chốt ngày kết thúc hiệu lực', [['valid_to', 'date']])}
    {row.kind === 'PURCHASE' && ['DRAFT', 'SUBMITTED'].includes(row.status) && param('SELECT_QUOTE', 'Chọn báo giá', [['quotation_id', 'string']])}
    {(canApprove || !['DELIVERY', 'METER_CYCLE'].includes(row.kind)) && ['APPROVED', 'IN_PROGRESS'].includes(row.status) && !['VISITOR', 'CONTRACTOR', 'VIOLATION', 'KEY_CUSTODY', 'PARCEL_CUSTODY', 'LOST_FOUND', 'TOOL_CUSTODY', 'RULE', 'SOP', 'MASTER_DATA', 'EMERGENCY_PLAN', 'STAFF', 'CONTRACT', 'DEPOSIT_POLICY', 'FEE_PUBLICATION', 'FEE_BENEFIT', 'BUILDING_ZONE', 'BUILDING_PROFILE', 'SITE_PROFILE', 'ORGANIZATION', 'UOM_CONVERSION', 'ASSET_WORK_LINK', 'ROSTER', 'WORK_ASSIGNMENT', 'PROJECT', 'COMMERCIAL_LEASE', 'INSURANCE_CLAIM'].includes(row.kind) && param('COMPLETE', row.kind === 'DELIVERY' ? 'Nghiệm thu độc lập' : 'Ghi nhận hoàn thành', row.kind === 'DELIVERY' ? [['defect_resolution', 'string', false]] : ['WASTE', 'LANDSCAPE', 'PEST', 'ENV_INCIDENT', 'RISK', 'INSPECTION', 'DRILL', 'METER_DISCREPANCY'].includes(row.kind) ? [['result', 'string'], ['completion_evidence_reference', 'string'], ...(row.data.findings?.length ? [['finding_results', 'array']] : [])] : [])}
    {row.kind === 'VIOLATION' && ['APPROVED', 'EXPLAINED', 'APPEALED', 'DECIDED'].includes(row.status) && <>{simple('EXPLAIN', 'Ghi giải trình')}{simple('APPEAL', 'Đề nghị xem xét lại')}{canApprove && row.status !== 'DECIDED' && param('DECIDE', 'Ra quyết định', [['confirmed_process_reference', 'string']])}{row.status === 'DECIDED' && simple('CORRECTIVE_COMPLETE', 'Xác nhận khắc phục')}</>}
    {['VISITOR', 'CONTRACTOR'].includes(row.kind) && <>{row.status === 'APPROVED' && param('HOST_CONFIRM', 'Ghi xác nhận tiếp đón', [['host_confirmation_reference', 'string']])}{row.status === 'HOST_CONFIRMED' && simple('ENTER', 'Ghi vào')}{row.status === 'IN_PROGRESS' && simple('EXIT', 'Ghi ra')}</>}
    {row.kind === 'ROSTER' && <>{row.status === 'APPROVED' && simple('ABSENCE', 'Ghi vắng mặt')}{['APPROVED', 'ABSENT'].includes(row.status) && param('REPLACE_STAFF', 'Thay nhân sự', [['staff_id', 'string']])}{['APPROVED', 'IN_PROGRESS'].includes(row.status) && param('HANDOVER', 'Gửi bàn giao ca', [['handover_to_roster_id', 'string']])}</>}
    {['KEY_CUSTODY', 'PARCEL_CUSTODY', 'LOST_FOUND', 'TOOL_CUSTODY'].includes(row.kind) && ['APPROVED', 'IN_PROGRESS'].includes(row.status) && <>{param('MOVE_CUSTODY', 'Điều chuyển & bàn giao', [['location', 'string'], ['custodian_account_id', 'string'], ['condition', 'string'], ['discrepancy_reference', 'string', false], ['resolution_reference', 'string', false], ['evidence_reference', 'string'], ['recipient_verification_reference', 'string']])}{param('RETURN', 'Trả lại', [['recipient_name', 'string'], ['condition', 'string'], ['recipient_verification_reference', 'string']])}{param('CLAIM', 'Xác minh & giao nhận', [['recipient_name', 'string'], ['condition', 'string'], ['recipient_verification_reference', 'string']])}</>}
  </div>;
  return <div className="portal-actions">
    {name === 'access-cards' && <>{['ACTIVE', 'LOCKED', 'LOST'].includes(row.status) && simple('REVOKE', 'Thu hồi thẻ')}{row.status === 'ACTIVE' && <>{simple('LOCK', 'Khóa thẻ')}{simple('LOST', 'Báo mất')}{param('RENEW', 'Gia hạn', [['valid_to', 'date']])}</>}{row.status === 'LOCKED' && simple('UNLOCK', 'Mở lại thẻ')}{['LOCKED', 'LOST'].includes(row.status) && simple('REPLACE', 'Cấp lại thẻ')}</>}
    {name === 'parking-slots' && <>{!row.vehicle_id && row.status === 'OPEN' && param('ASSIGN', 'Gán xe', [['vehicle_id', 'string']])}{row.vehicle_id && simple('RELEASE', 'Giải phóng ô')}{!row.vehicle_id && simple(row.status === 'OPEN' ? 'CLOSE' : 'OPEN', row.status === 'OPEN' ? 'Đóng ô' : 'Mở ô')}</>}
    {name === 'visitor-parking' && <>{row.status === 'ENTERED' && param('EXIT', 'Ghi ra & tính phí', [['exited_at', 'date-time']])}{row.status === 'EXITED' && param('RECEIPT', 'Ghi chứng từ thu', [['reference', 'string']])}{['PAID', 'EXITED'].includes(row.status) && simple('RECONCILE', 'Đối chiếu lượt gửi')}</>}
    {name === 'card-blanks' && row.status === 'AVAILABLE' && <>{param('ISSUE', 'Gán phôi cho thẻ', [['credential_id', 'string']])}{simple('DISCARD', 'Loại phôi hỏng')}</>}
    {name === 'integrations' && ['ACCESS', 'PARKING'].includes(row.kind) && param('QUEUE', 'Lập lệnh đồng bộ thẻ', [['credential_id', 'string']], `${path}/${row.id}/queue`)}
    {name === 'integrations' && <ExchangePanel key={`${row.id}:${row.version}`} client={client} row={row} command={command} options={options} />}{name === 'deliveries' && <>{!['CONFIRMED','SUPERSEDED'].includes(row.status) && param('RETRY', 'Gửi / thử lại gói dữ liệu', [])}{['AWAITING_ACK','FAILED'].includes(row.status) && <>{param('RECONCILE', 'Ghi xác nhận hệ thống nhận', [['correlation_id','string'],['source_version','integer'],['sha256','string'],['external_reference','string']])}{param('REPORT_FAILURE', 'Ghi lỗi hệ thống nhận', [['correlation_id','string'],['source_version','integer'],['sha256','string'],['external_reference','string'],['error_code','string']])}</>}</>}
    {name === 'jobs' && <>{row.status === 'ACTIVE' && simple('RUN', 'Chạy tác vụ đến hạn')}{simple(row.status === 'ACTIVE' ? 'PAUSE' : 'RESUME', row.status === 'ACTIVE' ? 'Tạm dừng' : 'Tiếp tục')}</>}
    {name === 'jobs' && row.status === 'ACTIVE' && simple('RETRY', 'Chạy lại lượt lỗi')}{name === 'job-runs' && ['FAILED', 'PARTIAL'].includes(row.status) && <>{simple('RETRY', 'Tiếp tục phần lỗi')}{row.result?.items && simple('REBASE_FAILURES', 'Đối chiếu lại nguồn đã đổi cho phần lỗi')}</>}
    {name === 'notification-deliveries' && row.channel === 'EMAIL' && <>{['PENDING', 'FAILED'].includes(row.status) && param('SEND', 'Gửi qua SMTP', [], `${path}/${row.id}/send`)}{row.status === 'UNKNOWN' && <>{param('CONFIRM_SENT', 'Xác nhận đã gửi', [['delivery_evidence_reference', 'string']])}{param('CONFIRM_FAILED', 'Xác nhận chưa gửi', [['delivery_evidence_reference', 'string']])}</>}</>}
    {name === 'treasury' && row.kind === 'FUND' && row.status === 'ACTIVE' && param('RECONCILE', 'Đối chiếu số dư quỹ', [['statement_balance_vnd', 'integer'], ['statement_reference', 'string']])}
    {name === 'invitations' && ['PENDING', 'SENT'].includes(row.status) && param('SEND', 'Gửi lời mời qua SMTP', [], `${path}/${row.id}/send`)}
    {name === 'accounts' && <>{param('REVOKE_SESSIONS', 'Kết thúc phiên truy cập', [])}{param(row.is_active ? 'LOCK' : 'UNLOCK', row.is_active ? 'Khóa tài khoản' : 'Mở lại tài khoản', [])}{param('SET_ROLE', 'Cập nhật vai trò theo tòa', [['role', 'string'], ['building_id', 'string', false], ['valid_from', 'date-time'], ['valid_to', 'date-time']])}{param('END', 'Kết thúc tài khoản', [])}</>}
    {name === 'readings' && canAssessConsumption && ['SUBMITTED', 'VERIFIED'].includes(row.status) && <ConsumptionAssessment key={`${row.id}:${row.version}`} client={client} row={row} />}
    {name === 'readings' && canVerifyReading && ['SUBMITTED', 'REJECTED'].includes(row.status) && <>{param('VERIFY', 'Xác minh độc lập', [['anomaly_resolution', 'string', !!row.anomaly]])}{simple('REJECT', 'Yêu cầu xác minh lại')}</>}
    {name === 'stock-movements' && canApprove && row.status === 'SUBMITTED' && <>{simple('APPROVE', 'Duyệt phiếu kiểm kê / hỏng')}{simple('REJECT', 'Từ chối')}</>}
    {['treasury', 'expenses'].includes(name) && <>{['DRAFT', 'REJECTED'].includes(row.status) && simple('SUBMIT', 'Trình duyệt')}{canApprove && row.status === 'SUBMITTED' && <>{simple('APPROVE', 'Duyệt độc lập')}{simple('REJECT', 'Từ chối')}</>}{name === 'treasury' && row.status === 'ACTIVE' && row.kind === 'FUND' && param('RECEIPT', 'Ghi thu quỹ', [['amount_vnd', 'integer'], ['reference', 'string'], ['evidence_reference', 'string']])}{name === 'expenses' && ['APPROVED', 'PART_PAID'].includes(row.status) && param('PAY', 'Ghi chứng từ chi', [['amount_vnd', 'integer'], ['reference', 'string']])}</>}
  </div>;
}

const operationalTables = new Set(['meter-assignments', 'meters', 'readings', 'stock', 'stock-movements', 'treasury', 'expenses', 'commercial-ledgers']);

function readingFormOptions(options, meters) {
  const unitNames = new Map((options?.units ?? []).map(unit => [unit.id, unit.label]));
  return {
    ...options,
    operational_meters: meters.map(meter => ({
      ...meter,
      label: [meter.label, unitNames.get(meter.unit_id), meter.serial && phrase('Số sê-ri {0}', meter.serial)]
        .filter(Boolean).join(' · '),
    })),
  };
}

function WorkspaceSection({ client, descriptor, buildingId, unitId, options, refreshOptions, heading, onChange, initialRecordId, roles = [] }) {
  const { name, schema, recordKind } = descriptor;
  const path = recordKind ? '/operations/records' : `/${operationalTables.has(name) ? 'operations' : 'control'}/${name}`;
  const [recordId, setRecordId] = useState(initialRecordId);
  const [page, setPage] = useState(1);
  const isReadingList = name === 'readings';
  const canEnterReading = isReadingList && descriptor.canCreate !== false && Boolean(buildingId);
  const [meterPage, setMeterPage] = useState(1);
  const [meterSearch, setMeterSearch] = useState('');
  const meterChoices = usePortalData(client, '/operations/meters/reading-options', {
    building_id: buildingId, unit_id: unitId, page: meterPage, q: meterSearch,
  }, canEnterReading);
  const readingQuery = isReadingList ? { building_id: buildingId, unit_id: unitId, page, page_size: 25 } : {};
  const state = usePortalData(client, path, recordKind ? { kind: recordKind, identifier: recordId } : readingQuery);
  const command = usePortalCommand(client, () => { state.refresh(); refreshOptions(); onChange?.(); });
  const [form, setForm] = useState({}); const [title, setTitle] = useState(''); const [related, setRelated] = useState(''); const [error, setError] = useState(null);
  const meterItems = meterChoices.data?.items ?? [];
  const selectedMeter = form.meterSelection;
  const selectableMeters = selectedMeter && !meterItems.some(meter => meter.id === selectedMeter.id)
    ? [selectedMeter, ...meterItems] : meterItems;
  const formOptions = isReadingList ? readingFormOptions(options, selectableMeters) : options;
  const inputSchema = isReadingList && schema ? {
    ...schema, properties: Object.fromEntries(Object.entries(schema.properties || {}).filter(([key]) => key !== 'expected_meter_version')),
  } : schema;
  const editReadingFields = update => setForm(current => {
    const next = update(current);
    if (next.meter_id !== current.meter_id) {
      const meterSelection = selectableMeters.find(meter => meter.id === next.meter_id);
      return { ...next, meterSelection, value: '', evidence_reference: '', anomaly_threshold: '', valueFromPhoto: false };
    }
    if (current.valueFromPhoto && next.read_on !== current.read_on) {
      return { ...next, value: '', evidence_reference: '', valueFromPhoto: false };
    }
    return next;
  });
  const clearPhotoValue = () => setForm(current => current.valueFromPhoto
    ? { ...current, value: '', evidence_reference: '', valueFromPhoto: false } : current);
  const submit = async e => {
    e.preventDefault(); setError(null);
    try {
      if (isReadingList && (!selectedMeter || selectedMeter.id !== form.meter_id
        || !Number.isInteger(selectedMeter.version) || selectedMeter.version < 1)) {
        throw new Error(copyText('Chọn công tơ đang hoạt động trong phạm vi đang xem.'));
      }
      const data = serializeFields(inputSchema, form);
      if (isReadingList) data.expected_meter_version = selectedMeter.version;
      if (schema.properties?.expected_version && form.item_id) data.expected_version = options?.operational_stock_items?.find(r => r.id === form.item_id)?.version;
      const body = recordKind ? { building_id: buildingId, unit_id: unitId || null, kind: recordKind, title, related_id: related || null, data } : { ...data, ...(schema.properties?.building_id ? { building_id: buildingId } : {}), ...(schema.properties?.unit_id ? { unit_id: unitId || null } : {}) };
      if (await command.run(path, body)) { setForm({}); setTitle(''); setRelated(''); setPage(1); }
    } catch (failure) { setError(failure); }
  };
  const rows = state.data?.items?.filter(r => name === 'accounts' || (
    (!buildingId || r.building_id === buildingId) && (!isReadingList || !unitId || r.unit_id === unitId)
  )).map(r => name === 'accounts' ? { ...r, version: r.session_version, status: r.is_active ? 'ACTIVE' : 'LOCKED' } : r);
  return <Page heading={heading} title={operationKinds[recordKind || name] || name} description={copyText("Hồ sơ, chứng từ và lịch sử được lưu theo phạm vi được giao.")} onRefresh={state.refresh}><State state={state} /><State state={command} /><State state={{ error }} />
    {recordId && <button className="button-secondary" type="button" onClick={() => setRecordId(undefined)}>{copyText('Xem tất cả hồ sơ của nhóm')}</button>}
    {schema && descriptor.canCreate !== false && <form className="surface portal-form" onSubmit={submit}>
      {recordKind && <div className="portal-grid"><Field label={copyText("Tên hồ sơ")} minLength={3} maxLength={200} value={title} onChange={e => setTitle(e.target.value)} required /><Field label={copyText("Hồ sơ nghiệp vụ liên quan")}><select value={related} onChange={e => setRelated(e.target.value)}><option value="">{copyText("Không liên kết")}</option>{options?.operations_records?.filter(r => r.building_id === buildingId).map(r => <option key={r.id} value={r.id}>{copyText(r.label)}</option>)}</select></Field></div>}
      {canEnterReading && <section className="portal-detail" aria-label={copyText('Danh sách công tơ để ghi chỉ số')}>
        <Field label={copyText('Tìm theo mã công tơ hoặc số sê-ri')} type="search" maxLength={100} value={meterSearch}
          onChange={event => { setMeterSearch(event.target.value); setMeterPage(1); }}
          onKeyDown={event => { if (event.key === 'Enter') event.preventDefault(); }} />
        <State state={meterChoices} />
        {meterChoices.data && !meterItems.length && <p>{copyText('Không tìm thấy công tơ đang hoạt động trong phạm vi này.')}</p>}
        {(meterPage > 1 || meterChoices.data?.has_more) && <nav className="portal-actions" aria-label={copyText('Phân trang công tơ')}>
          <button type="button" className="button-secondary" disabled={meterPage === 1 || meterChoices.loading}
            onClick={() => setMeterPage(value => value - 1)}>{copyText('Trang trước')}</button>
          <span>{phrase('Trang {0}', meterPage)}</span>
          <button type="button" className="button-secondary" disabled={!meterChoices.data?.has_more || meterChoices.loading}
            onClick={() => setMeterPage(value => value + 1)}>{copyText('Trang sau')}</button>
        </nav>}
        <button type="button" className="button-secondary" disabled={command.busy} onClick={() => {
          setForm(current => ({ read_on: current.read_on }));
          command.clearFeedback();
          setError(null);
          setMeterPage(1);
          meterChoices.refresh();
        }}>{copyText('Tải lại danh sách và chọn lại công tơ')}</button>
      </section>}
      <InputFields schema={inputSchema} form={form} setForm={isReadingList ? editReadingFields : setForm}
        options={formOptions} buildingId={buildingId} />
      {isReadingList && descriptor.canReadMeterPhoto && buildingId && <MeterPhotoPanel
        key={`${form.meter_id || ''}:${form.read_on || ''}`} client={client} buildingId={buildingId}
        unitId={unitId} meterId={selectedMeter?.id} meterVersion={selectedMeter?.version}
        readOn={form.read_on} disabled={command.busy} onDiscard={clearPhotoValue}
        onApply={value => setForm(current => current.meter_id === form.meter_id && current.read_on === form.read_on
          ? { ...current, value, valueFromPhoto: true } : current)} />}
      {recordKind === 'WORK_ASSIGNMENT' && <AssignmentCandidates client={client} buildingId={buildingId} form={form} onChoose={roster_id => setForm(v => ({ ...v, roster_id }))} />}
      <button className="resident-primary" disabled={command.busy || !buildingId}>{copyText("Lưu hồ sơ")}</button>
      {!buildingId && <p>{copyText("Chọn tòa nhà để thêm hồ sơ.")}</p>}
    </form>}
    {!state.loading && !state.error && <Records items={rows}>{r => <><div className="portal-record-head"><h2>{isReadingList && r.meter_code ? phrase('Công tơ {0}', r.meter_code) : r.title || r.name || r.full_name || r.code || r.reference || r.plate || operationKinds[recordKind || name]}</h2><Badge status={r.status || r.delivery_status} /></div><dl className="portal-grid">
      {isReadingList && <div><dt>{copyText('Vị trí lắp')}</dt><dd>
        {[r.building_name, r.unit_number && phrase('Căn hộ {0}', r.unit_number), r.meter_point].filter(Boolean).join(' · ')
          || copyText('Chưa ghi nhận vị trí lắp.')}
      </dd></div>}
      {Object.entries(r.data || r).filter(([key, value]) => fieldLabels[key] && !key.endsWith('_id') && key !== 'id' && value != null && typeof value !== 'object' && !(isReadingList && key === 'unit_number')).map(([key, value]) => <div key={key}><dt>{copyText(fieldLabels[key])}</dt><dd>{String(value)}</dd></div>)}</dl>{r.quantity != null && Number(r.quantity) - Number(r.reserved || 0) < Number(r.minimum || 0) && <><p role="status">{copyText("Tồn khả dụng thấp hơn mức tối thiểu.")}</p><StockReplenishment client={client} row={r} options={options} onDone={refreshOptions} /></>}{r.expires_on && <p>{phrase("Hạn sử dụng: {0}", r.expires_on)}</p>}{r.quantity != null && <p>{phrase("Tồn: {0} · Hỏng: ", r.quantity)}{r.damaged_quantity || 0}{copyText(" · Giữ trước: ")}{r.reserved || 0}{copyText(" · Tồn tối thiểu: ")}{r.minimum || 0}</p>}{r.balance_vnd != null && <p>{phrase("Số dư: {0} VND · Chi: {1} · Cam kết: {2}", r.balance_vnd, r.spent_vnd, r.reserved_vnd)}</p>}{r.sync_status && <p>{phrase("Đồng bộ: {0}", codeLabel(r.sync_status))}</p>}{recordKind && ['DRAFT', 'REJECTED'].includes(r.status) && <DossierEditor key={`${r.id}:${r.version}`} row={r} schema={schema} command={command} path={path} options={options} buildingId={buildingId} />}<DomainActions client={client} row={r} path={path} name={recordKind ? 'records' : name} command={command} options={options} buildingId={buildingId} canAssessConsumption={descriptor.canAssessConsumption} roles={roles} />{name === 'meters' && descriptor.canCreate !== false && <MeterReconciliation client={client} row={r} options={options} />}{r.data && <details><summary>{copyText("Chi tiết nghiệp vụ & các liên kết")}</summary><StructuredDetails value={r.data} /></details>}{r.kind === 'FEE_PUBLICATION' && <FeeImpact row={r} />}{r.kind === 'CONTRACT' && <ContractProgress client={client} row={r} />}{name === 'treasury' && r.kind === 'BUDGET' && <BudgetComparison client={client} row={r} />}{['PROJECT','COMMERCIAL_LEASE','ENERGY_REPORT','ENERGY_RESULT','INSURANCE_CLAIM'].includes(r.kind) && <ExtensionProgress client={client} row={r} />}{name === 'deliveries' && <DeliveryPackage client={client} row={r} />}{r.kind === 'METER_CYCLE' && <MeterCycleProgress client={client} row={r} />}{r.kind === 'ASSET_CHANGE' && <AssetCostSummary client={client} row={r} />}{name === 'accounts' && <AccountSessions client={client} row={r} />}{descriptor.canBill && r.status === 'VERIFIED' && <MeterFeeForm client={client} row={r} options={options} onDone={state.refresh} />}{name === 'templates' && <TemplateMessageForm client={client} row={r} options={options} onDone={state.refresh} />}{name === 'job-runs' && <section className="portal-detail"><p>{copyText("Mốc xử lý: ")}{r.result?.cutoff || r.scheduled_at} · {r.result?.succeeded ?? 0}{copyText(" đạt · ")}{r.result?.failed ?? 0}{copyText(" lỗi")}</p><Records items={r.result?.items?.map(item => ({ ...item, id: item.effect_key }))}>{item => <><p>{item.source_type} · {item.source_id} · {item.moment}</p><Badge status={item.status} /><p>{item.error_code || (item.result?.replayed ? copyText("Đã có tác động tại cùng mốc") : copyText("Đã ghi nhận kết quả"))}</p></>}</Records></section>}{(recordKind || ['expenses', 'stock-movements', 'meters', 'treasury'].includes(name)) && <SourceLinks client={client} source={recordKind ? 'operations_records' : tableNames[name]} id={r.id} />}<History client={client} row={{ ...r, parentType: recordKind ? 'operations_records' : tableNames[name] }} /></>}</Records>}
    {isReadingList && state.data && (page > 1 || state.data.has_more) && <nav className="portal-actions" aria-label={copyText('Phân trang chỉ số')}>
      <button type="button" className="button-secondary" disabled={page === 1} onClick={() => setPage(value => value - 1)}>{copyText('Trang trước')}</button>
      <span>{phrase('Trang {0} / {1}', page, Math.max(1, Math.ceil(state.data.total / state.data.page_size)))}</span>
      <button type="button" className="button-secondary" disabled={!state.data.has_more} onClick={() => setPage(value => value + 1)}>{copyText('Trang sau')}</button>
    </nav>}
  </Page>;
}

const tableNames = { 'meter-assignments': 'meter_assignments', 'access-cards': 'resident_credentials', 'parking-slots': 'parking_slots', 'visitor-parking': 'visitor_parking', 'card-blanks': 'card_blanks', integrations: 'integration_endpoints', deliveries: 'integration_deliveries', jobs: 'job_schedules', meters: 'operational_meters', 'job-runs': 'job_runs', readings: 'operational_meter_readings', stock: 'operational_stock_items', 'stock-movements': 'operational_stock_movements', treasury: 'treasury_accounts', expenses: 'operational_expenses' };

export function OperationalWorkspacePanel({ client, buildingId, unitId, initialOperation = '', initialRecordId, operationFocusNonce = 0, onChange, roles = [] }) {
  const records = usePortalData(client, '/operations/catalog'); const controls = usePortalData(client, '/control/catalog'); const options = usePortalData(client, '/operations/options'); const [selected, setSelected] = useState(initialOperation);
  useEffect(() => {
    if (initialOperation) setSelected(initialOperation);
  }, [initialOperation, operationFocusNonce]);
  const recordChoices = (records.data?.items || []).filter(item => item.kind !== 'FEE_PUBLICATION');
  const choices = [...(controls.data?.items || []).map(item => ({ name: item.kind, schema: item.schema, canCreate: item.can_create, canBill: item.can_bill, canAssessConsumption: item.can_assess_consumption, canReadMeterPhoto: item.can_read_meter_photo })), ...recordChoices.map(item => ({ name: 'records', recordKind: item.kind, schema: item.schema })), ...(controls.data?.items?.some(i => i.kind === 'integrations') ? [{ name: 'deliveries' }, { name: 'job-runs' }] : []), ...(controls.data?.items?.some(i => i.kind === 'invitations') ? [{ name: 'accounts' }] : []), ...(controls.data?.items?.some(i => i.kind === 'templates') ? [{ name: 'notification-deliveries' }] : [])];
  const choice = choices.find(r => (r.recordKind || r.name) === selected) || choices[0];
  return <section><State state={records} /><State state={controls} /><State state={options} /><Field label={copyText("Nghiệp vụ")}><select value={choice?.recordKind || choice?.name || ''} onChange={e => setSelected(e.target.value)}>{choices.map(r => <option key={r.recordKind || r.name} value={r.recordKind || r.name}>{copyText(operationKinds[r.recordKind || r.name])}</option>)}</select></Field>{choice && <WorkspaceSection key={`${choice.recordKind || choice.name}:${buildingId}:${unitId}`} client={client} descriptor={choice} buildingId={buildingId} unitId={unitId} options={options.data} refreshOptions={options.refresh} onChange={onChange} initialRecordId={choice.recordKind === initialOperation ? initialRecordId : undefined} roles={roles} />}</section>;
}

export function FeePublicationPanel({ client, buildingId, onChange, initialRecordId, roles = [] }) {
  const catalog = usePortalData(client, '/operations/catalog');
  const options = usePortalData(client, '/operations/options');
  const item = catalog.data?.items?.find(record => record.kind === 'FEE_PUBLICATION');

  return <div>
    <State state={catalog} />
    <State state={options} />
    {item && <WorkspaceSection client={client} descriptor={{ name: 'records', recordKind: item.kind, schema: item.schema }}
      buildingId={buildingId} options={options.data} refreshOptions={options.refresh} heading="h2" onChange={onChange} initialRecordId={initialRecordId} roles={roles} />}
  </div>;
}

export function InvitationActivationForm({ client }) {
  const [form, setForm] = useState({ identifier: '', token: '', password: '', confirm: '' }); const [state, setState] = useState({}); const set = key => e => setForm(v => ({ ...v, [key]: e.target.value }));
  return <form className="portal-form" onSubmit={async e => { e.preventDefault(); if (form.password !== form.confirm) { setState({ error: new Error('Mật khẩu nhập lại chưa khớp.') }); return; } setState({ loading: true }); try { await client.acceptInvitation(form.identifier, form.token, form.password); setForm({ identifier: '', token: '', password: '', confirm: '' }); setState({ notice: 'Đã kích hoạt. Bạn có thể đăng nhập.' }); } catch (error) { setState({ error }); } }}><h3>{copyText("Kích hoạt tài khoản được mời")}</h3><State state={state} /><Field label={copyText("Mã lời mời trong email")} value={form.identifier} onChange={set('identifier')} required /><Field label={copyText("Mã kích hoạt một lần")} type="password" autoComplete="off" value={form.token} onChange={set('token')} required /><Field label={copyText("Mật khẩu mới")} type="password" autoComplete="new-password" minLength={12} maxLength={128} value={form.password} onChange={set('password')} required /><Field label={copyText("Nhập lại mật khẩu")} type="password" autoComplete="new-password" value={form.confirm} onChange={set('confirm')} required /><button className="resident-primary" disabled={state.loading}>{copyText("Kích hoạt")}</button></form>;
}

const surveyTopics = { CLEANING: 'Vệ sinh', PARKING: 'Bãi xe', ELEVATOR: 'Thang máy', SERVICE: 'Chất lượng phục vụ',
  SECURITY: 'An ninh', UTILITIES: 'Điện và nước', OTHER: 'Khác hoặc chưa rõ' };
const surveyTones = { POSITIVE: 'Tích cực', NEUTRAL: 'Trung lập hoặc chưa rõ', NEGATIVE: 'Tiêu cực' };

function CommunitySummary({ client, contentId, buildingId }) {
  const [state, setState] = useState({});
  const pending = useRef(null);
  useEffect(() => () => pending.current?.abort(), [client]);
  const generate = async () => {
    if (pending.current) return;
    const controller = new AbortController();
    pending.current = controller;
    setState({ loading: true });
    try {
      const data = await client.summarizeCommunitySurvey(contentId, buildingId, { signal: controller.signal });
      if (!controller.signal.aborted) setState({ data });
    } catch (error) {
      if (!controller.signal.aborted) setState({ error });
    } finally { pending.current = null; }
  };
  const report = state.data;
  const percent = (count, total) => total ? new Intl.NumberFormat(messageLocale(), {
    style: 'percent', maximumFractionDigits: 1,
  }).format(count / total) : '—';
  return <div className="portal-detail">
    <button type="button" className="button-secondary" onClick={generate} disabled={state.loading}>{copyText('Tổng hợp ý kiến')}</button>
    <State state={state} />
    {report && <div aria-live="polite">
      <p>{phrase('{0} phản hồi, trong đó {1} có ý kiến bổ sung.', report.responses, report.comments)}</p>
      <h4>{copyText('Kết quả lựa chọn')}</h4>
      <ul>{report.options.map(item => <li key={item.label}>{item.label} · {item.count} · {percent(item.count, report.responses)}</li>)}</ul>
      {report.mode === 'INSUFFICIENT' ? <p>{copyText('Chưa đủ ý kiến bổ sung để phân tích chủ đề và sắc thái.')}</p> : <>
        {report.mode === 'RULES' && <p>{copyText('Chủ đề và sắc thái được tổng hợp theo quy tắc.')}</p>}
        <h4>{copyText('Chủ đề')}</h4>
        <ul>{report.topics.map(item => <li key={item.topic}>{copyText(surveyTopics[item.topic])} · {item.count}</li>)}</ul>
        <h4>{copyText('Sắc thái trong ý kiến bổ sung')}</h4>
        <ul>{Object.entries(report.tones).map(([key, count]) => <li key={key}>{copyText(surveyTones[key])} · {percent(count, report.comments)}</li>)}</ul>
        {report.representatives.length > 0 && <><h4>{copyText('Các ý kiến thường gặp đã diễn giải')}</h4>
          <ul>{report.representatives.map(value => <li key={value}>{value}</li>)}</ul></>}
      </>}
    </div>}
  </div>;
}

export function CommunityParticipation({ client, row, unitId, buildingId, manager }) {
  const path = `/control/content/${row.id}/responses`;
  const state = usePortalData(client, path, manager ? { building_id: buildingId } : { unit_id: unitId }, manager || !!unitId);
  const command = usePortalCommand(client, state.refresh);
  const [answer, setAnswer] = useState('');
  const [quantity, setQuantity] = useState(1);
  const [comment, setComment] = useState('');
  return <section className="portal-detail">
    <h3>{copyText(manager ? 'Đăng ký / phản hồi đã nhận' : 'Đăng ký / gửi ý kiến')}</h3>
    <State state={state} /><State state={command} />
    {!manager && unitId && row.status === 'PUBLISHED' && state.data && !state.data.items?.length &&
      <form className="portal-action-form" onSubmit={event => {
        event.preventDefault();
        command.run(path, { unit_id: unitId, answer: row.kind === 'EVENT' ? 'PARTICIPATE' : answer, quantity,
          ...(row.kind === 'SURVEY' && comment.trim() ? { survey_comment: comment.trim() } : {}) });
      }}>
        {row.kind === 'EVENT' ? <Field label={copyText('Số người tham gia')} type="number" min="1" max="1000"
          value={quantity} onChange={event => setQuantity(Number(event.target.value))} required /> :
          <Field label={copyText('Ý kiến của căn hộ')}><select value={answer} onChange={event => setAnswer(event.target.value)} required>
            <option value="">{copyText('Chọn ý kiến')}</option>
            {row.policy?.options?.map(value => <option key={value} value={value}>{value}</option>)}
          </select></Field>}
        {row.kind === 'SURVEY' && <Field label={copyText('Ý kiến bổ sung (tùy chọn)')}>
          <textarea rows={3} maxLength={1000} value={comment} onChange={event => setComment(event.target.value)} />
        </Field>}
        <button className="resident-primary" disabled={command.busy}>{copyText('Gửi phản hồi')}</button>
      </form>}
    <p>{Object.entries(state.data?.totals || {}).map(([key, count]) => `${key === 'PARTICIPATE' ? copyText('Người tham gia') : key} · ${count}`).join(' · ') || copyText('Chưa có phản hồi.')}</p>
    {manager && state.data?.can_summarize && <CommunitySummary key={`${row.id}:${buildingId || ''}`}
      client={client} contentId={row.id} buildingId={buildingId} />}
  </section>;
}

function TemplateMessageForm({ client, row, options, onDone }) {
  const command = usePortalCommand(client, onDone); const [form, setForm] = useState({ recipient: '', category: 'COMMUNITY', variables: {} });
  return <form className="portal-action-form" onSubmit={e => { e.preventDefault(); command.run(`/control/templates/${row.id}/send`, { recipient_account_id: form.recipient, category: form.category, variables: form.variables }); }}><h3>{copyText("Điền mẫu & lập thông báo")}</h3><State state={command} /><Field label={copyText("Người nhận")}><select value={form.recipient} onChange={e => setForm(v => ({ ...v, recipient: e.target.value }))} required><option value="">{copyText("Chọn người nhận")}</option>{options?.accounts?.map(r => <option key={r.id} value={r.id}>{copyText(r.label)}</option>)}</select></Field><Field label={copyText("Nhóm thông báo")}><select value={form.category} onChange={e => setForm(v => ({ ...v, category: e.target.value }))}>{[['COMMUNITY', 'Cộng đồng'], ['SERVICE', 'Dịch vụ'], ['BILLING', 'Tài chính'], ['SECURITY', 'An toàn']].map(([id, label]) => <option key={id} value={id}>{copyText(label)}</option>)}</select></Field>{row.required_fields.map(key => <Field key={key} label={key} maxLength={2000} value={form.variables[key] || ''} onChange={e => setForm(v => ({ ...v, variables: { ...v.variables, [key]: e.target.value } }))} required />)}<button className="resident-primary" disabled={command.busy}>{copyText("Lập thông báo theo mẫu")}</button></form>;
}

export function ResidentOperationalDossiers({ client, unitId }) {
  const state = usePortalData(client, '/operations/resident-records', { unit_id: unitId }, !!unitId); const command = usePortalCommand(client, state.refresh);
  return <section className="portal-detail"><h2>{copyText("Khách đến & hồ sơ cần phản hồi")}</h2><State state={state} /><State state={command} /><Records items={state.data?.items}>{r => <><h3>{r.title}</h3><Badge status={r.status} /><p>{copyText(r.data.description) || r.data.purpose}</p>{['VISITOR', 'CONTRACTOR'].includes(r.kind) && r.status === 'APPROVED' && <Action row={r} action="HOST_CONFIRM" label={copyText("Xác nhận tiếp đón")} command={command} path={`/operations/resident-records/${r.id}/actions`} />}{r.kind === 'VIOLATION' && <><ViolationPhotos key={r.id} client={client} row={r} /><Action row={r} action="EXPLAIN" label={copyText("Gửi giải trình")} command={command} path={`/operations/resident-records/${r.id}/actions`} /><Action row={r} action="APPEAL" label={copyText("Đề nghị xem xét lại")} command={command} path={`/operations/resident-records/${r.id}/actions`} /></>}</>}</Records></section>;
}

export function OperationalVehicleActions({ client, unitId, roles }) {
  const cars = usePortalData(client, '/vehicles', { unit_id: unitId }); const cards = usePortalData(client, '/credentials', { unit_id: unitId }); const options = usePortalData(client, '/operations/options'); const command = usePortalCommand(client, () => { cars.refresh(); cards.refresh(); });
  const canChange = roles?.some(r => ['admin', 'director', 'cskh'].includes(r)); const canScope = roles?.some(r => ['admin', 'director', 'security'].includes(r));
  return <section className="portal-detail"><h2>{copyText("Đổi xe & phạm vi thẻ")}</h2><State state={cars} /><State state={cards} /><State state={command} />{canChange && <Records items={cars.data?.items?.filter(r => ['ACTIVE', 'PAUSED'].includes(r.status))}>{r => <><h3>{r.plate}</h3><ParameterAction row={r} verb="CHANGE" label={copyText("Đổi xe / biển / bãi")} path={`/control/vehicles/${r.id}/change`} command={command} fields={[["resource_id", "string"], ["plate", "string"], ["vehicle_type", "string"], ["effective_on", "date", false]]} options={options.data} buildingId={r.building_id} /></>}</Records>}{canScope && <Records items={cards.data?.items?.filter(r => r.status === 'ACTIVE')}>{r => <><h3>{r.code}</h3><p>{copyText("Phạm vi: ")}{r.access_scope?.join(', ') || copyText("Chưa cấu hình")}</p><ParameterAction row={r} verb="SCOPE" label={copyText("Cập nhật khu vực ra vào")} path={`/control/credentials/${r.id}/scope`} command={command} fields={[["areas", "array"]]} buildingId={r.building_id} /></>}</Records>}</section>;
}

export { NotificationAcknowledgement } from './NotificationAcknowledgement';

export function NotificationPreferences({ client }) {
  const state = usePortalData(client, '/control/preferences'); const command = usePortalCommand(client, state.refresh); const [category, setCategory] = useState('COMMUNITY'); const [channel, setChannel] = useState('IN_APP'); const [enabled, setEnabled] = useState(true);
  return <section className="surface portal-form"><h2>{copyText("Lựa chọn thông báo")}</h2><State state={state} /><State state={command} /><form onSubmit={e => { e.preventDefault(); command.run('/control/preferences', { category, channel, enabled }); }}><div className="portal-grid"><Field label={copyText("Loại thông báo")}><select value={category} onChange={e => { setCategory(e.target.value); setEnabled(true); }}>{[['COMMUNITY', 'Cộng đồng'], ['SERVICE', 'Dịch vụ'], ['BILLING', 'Tài chính'], ['SECURITY', 'An toàn']].map(([id, label]) => <option key={id} value={id}>{copyText(label)}</option>)}</select></Field><Field label={copyText("Kênh mong muốn")}><select value={channel} onChange={e => setChannel(e.target.value)}><option value="IN_APP">{copyText("Trong ứng dụng")}</option><option value="EMAIL">{copyText("Email đã xác minh")}</option></select></Field><label><input type="checkbox" checked={enabled} disabled={['BILLING', 'SECURITY'].includes(category)} onChange={e => setEnabled(e.target.checked)} />{copyText(" Nhận thông báo")}</label></div><button className="resident-primary" disabled={command.busy}>{copyText("Lưu lựa chọn")}</button></form><p>{copyText("Kênh email cần địa chỉ đã xác minh và SMTP được cấu hình. Thông báo tài chính/an toàn luôn được giữ trong hộp thư ứng dụng.")}</p><Records items={state.data?.items}>{r => <p>{r.category} · {r.channel} · {r.enabled ? copyText("Đang nhận") : copyText("Đã tắt")}</p>}</Records></section>;
}

export function OperationalReportsPanel({ client, buildingId, roles = [] }) {
  const state = usePortalData(client, '/control/reports'); const command = usePortalCommand(client, state.refresh); const [kind, setKind] = useState(roles.some(r => ['admin', 'director', 'cskh'].includes(r)) ? 'RESIDENT' : roles.includes('accountant') ? 'FINANCIAL' : roles.includes('technical_lead') ? 'METER' : 'DOSSIERS'); const [detail, setDetail] = useState(null); const [error, setError] = useState(null);
  return <Page title={copyText("Báo cáo & lịch sử xuất")} description={copyText("Danh sách chi tiết và số tổng hợp dùng chung ảnh chụp dữ liệu tại thời điểm xuất.")} onRefresh={state.refresh}><State state={state} /><State state={command} /><State state={{ error }} /><form className="portal-form" onSubmit={e => { e.preventDefault(); command.run('/control/reports', { building_id: buildingId, kind }); }}><Field label={copyText("Báo cáo")}><select value={kind} onChange={e => setKind(e.target.value)}>{[['RESIDENT', 'Xe, thẻ, tiện ích'], ['SERVICE', 'Yêu cầu & kỹ thuật'], ['OPERATIONS', 'Vệ sinh & an ninh'], ['FINANCIAL', 'Tài chính'], ['STOCK', 'Kho'], ['METER', 'Đồng hồ'], ['DOSSIERS', 'Hồ sơ vận hành']].filter(([id]) => id === 'DOSSIERS' || roles.some(r => ['admin', 'director'].includes(r)) || id === 'FINANCIAL' && roles.includes('accountant') || ['STOCK', 'METER', 'SERVICE'].includes(id) && roles.includes('technical_lead') || ['RESIDENT', 'SERVICE', 'OPERATIONS'].includes(id) && roles.includes('cskh')).map(([id, label]) => <option key={id} value={id}>{copyText(label)}</option>)}</select></Field><button className="resident-primary" disabled={!buildingId || command.busy}>{copyText("Tạo báo cáo theo tòa")}</button></form><Records items={state.data?.items?.filter(r => !buildingId || r.building_id === buildingId)}>{r => <><h2>{codeLabel(r.kind)} · {r.as_of}</h2><p>{r.row_count ?? r.rows.length}{copyText(" dòng")}</p><button className="button-secondary" onClick={async () => { try { setDetail(await client.portalGet(`/control/reports/${r.id}`)); } catch (failure) { setError(failure); } }}>{copyText("Xem chi tiết")}</button><button className="button-secondary" onClick={async () => { try { const file = await client.downloadOperationalReport(r.id); const url = URL.createObjectURL(file.blob); const a = document.createElement('a'); a.href = url; a.download = file.filename; a.click(); setTimeout(() => URL.revokeObjectURL(url), 1000); } catch (failure) { setError(failure); } }}>{copyText("Tải báo cáo")}</button></>}</Records>{detail && <section className="surface portal-detail"><h2>{phrase("Chi tiết · {0}", detail.as_of)}</h2><p>{Object.entries(detail.counts).map(([name, count]) => `${name}: ${count}`).join(' · ')}</p><Records items={detail.rows.map((r, i) => ({ id: `${r.source}:${i}`, ...r }))}>{r => <><h3>{r.source}</h3><dl>{Object.entries(r.data).filter(([key, value]) => fieldLabels[key] && typeof value !== 'object').map(([key, value]) => <div key={key}><dt>{copyText(fieldLabels[key])}</dt><dd>{String(value)}</dd></div>)}</dl></>}</Records></section>}</Page>;
}
