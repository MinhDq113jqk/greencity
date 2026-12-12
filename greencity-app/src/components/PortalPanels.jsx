import { codeLabel, errorMessage, messageLocale, message as copyText, phrase } from "../preferences/messages.js";
import React, { useEffect, useRef, useState } from 'react';
import { CalendarDays, Car, FileText, LoaderCircle, RefreshCw, ShieldCheck } from 'lucide-react';
import { LeasePreflightPanel } from './LeasePreflightPanel';
import { DraftTranslationBar, TranslatedRecord, inferTextLanguage } from './TranslationControls';
import './portal-workspace.css';

export const PORTAL_LABELS = {
  ENTERED: 'Đang gửi xe', EXITED: 'Đã ra', RECONCILED: 'Đã đối chiếu', AVAILABLE: 'Sẵn có', DISCARDED: 'Đã loại', SENT: 'Đã gửi', CONFIGURED: 'Đã cấu hình', NOT_CONFIGURED: 'Chưa cấu hình kết nối', SUPERSEDED: 'Đã được thay thế', SUCCEEDED: 'Chạy đạt', PART_PAID: 'Đã chi một phần', SETTLED: 'Đã hoàn ứng', HOST_CONFIRMED: 'Đã xác nhận tiếp đón', EXPLAINED: 'Đã giải trình', APPEALED: 'Đang xem xét lại', DECIDED: 'Đã quyết định', ABSENT: 'Vắng mặt', UNKNOWN: 'Cần đối chiếu kết quả gửi', QUEUED: 'Trong hàng đợi', IN_PROGRESS: 'Đang thực hiện', POSTED: 'Đã ghi sổ',
  SUBMITTED: 'Đã gửi', WAITING_INFO: 'Cần bổ sung', APPROVED: 'Đã duyệt', REJECTED: 'Từ chối',
  CANCELLED: 'Đã hủy', COMPLETED: 'Hoàn tất', EXECUTED: 'Đã ghi nhận', REVOKED: 'Thu hồi', PENDING: 'Chờ xử lý',
  WAITING: 'Danh sách chờ', OFFERED: 'Được mời nhận suất', ACTIVE: 'Đang hoạt động', PAUSED: 'Tạm dừng',
  AWAITING_DEPOSIT: 'Chờ đủ cọc', CONFIRMED: 'Đã xác nhận', CHECKED_IN: 'Đang sử dụng', NO_SHOW: 'Không đến',
  AWAITING_FUNDS: 'Chờ nhận tiền', HELD: 'Đang giữ cọc', RELEASED: 'Đã giải tỏa', CLOSED: 'Đã kết thúc',
  LOST: 'Báo mất', LOCKED: 'Đã khóa', EXPIRED: 'Hết hạn', ENDED: 'Đã chấm dứt',
  DRAFT: 'Bản nháp', PUBLISHED: 'Đã công bố', WITHDRAWN: 'Ngừng công bố',
  PAID: 'Đã thanh toán', PARTIALLY_PAID: 'Thanh toán một phần', ISSUED: 'Đã phát hành', VOID: 'Đã hủy hóa đơn',
  FAILED: 'Không thành công', RECONCILIATION: 'Chờ đối soát',
  SENDING: 'Đã gửi, chờ kết quả', SCHEDULED: 'Đã lên lịch', VERIFIED: 'Đã xác minh', USED: 'Đã sử dụng',
};
export const RESIDENT_DOSSIER_KINDS = {
  PROFILE_CHANGE: 'Cập nhật thông tin', MOVE_IN: 'Đăng ký cư trú', MOVE_OUT: 'Chuyển ra',
  ABSENCE: 'Tạm vắng', RETURN: 'Quay lại', LEASE: 'Đăng ký thuê', DELEGATION: 'Ủy quyền',
  TRANSFER: 'Chuyển nhượng', RENOVATION: 'Sửa chữa / cải tạo',
};
export const DOSSIER_KINDS = {
  ...RESIDENT_DOSSIER_KINDS,
  INITIAL_OWNER: 'Ghi nhận chủ sở hữu ban đầu',
  LEASE_RENEW: 'Gia hạn hợp đồng thuê',
  LEASE_AMEND: 'Phụ lục hợp đồng thuê',
  LEASE_TERMINATE: 'Thanh lý hợp đồng thuê',
  LIABILITY_CHANGE: 'Thay người chịu phí',
  UNIT_PROFILE: 'Điều chỉnh hồ sơ căn',
  UNIT_STATUS: 'Thay trạng thái căn',
  HANDOVER: 'Bàn giao căn hộ',
  PERSON_MERGE: 'Hợp nhất người trùng',
};
export const money = value => new Intl.NumberFormat(messageLocale(), { style: 'currency', currency: 'VND' }).format(typeof value === 'string' && /^-?\d+$/.test(value) ? BigInt(value) : value || 0);
export const when = value => value ? new Intl.DateTimeFormat(messageLocale(), { dateStyle: 'short', timeStyle: 'short' }).format(new Date(value)) : '—';
const today = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; };

export function usePortalData(client, path, params = {}, enabled = true) {
  const [state, setState] = useState({ data: null, loading: enabled, error: null });
  const [revision, setRevision] = useState(0);
  const query = JSON.stringify(params);
  const requestKey = `${path}:${query}:${enabled}:${revision}`;
  useEffect(() => {
    if (!enabled) { setState({ data: null, loading: false, error: null, requestKey, client }); return undefined; }
    const controller = new AbortController(); let current = true;
    setState({ data: null, loading: true, error: null, requestKey, client });
    client.portalGet(path, JSON.parse(query), { signal: controller.signal })
      .then(data => { if (current) setState({ data, loading: false, error: null, requestKey, client }); })
      .catch(error => { if (current && error.name !== 'AbortError') setState({ data: null, loading: false, error, requestKey, client }); });
    return () => { current = false; controller.abort(); };
  }, [client, path, query, enabled, revision]);
  const visible = state.requestKey === requestKey && state.client === client ? state : { data: null, loading: enabled, error: null };
  return { ...visible, refresh: () => setRevision(value => value + 1) };
}

export function usePortalCommand(client, onDone, uploadFile = client.uploadPortalDocument) {
  const [busy, setBusy] = useState(false); const [error, setError] = useState(null); const [notice, setNotice] = useState('');
  const intents = useRef(new Map());
  const mounted = useRef(true); const running = useRef(false); const pending = useRef(null);
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; pending.current?.abort(); }; }, [client]);
  const run = async (path, body, upload) => {
    if (running.current) return null;
    const material = `${path}:${JSON.stringify(body)}:${upload?.name || ''}:${upload?.size || ''}:${upload?.lastModified || ''}`;
    if (!intents.current.has(material)) intents.current.set(material, `portal-${crypto.randomUUID()}`);
    running.current = true; const controller = new AbortController(); pending.current = controller;
    setBusy(true); setError(null); setNotice('');
    try {
      const result = upload
        ? await uploadFile(upload, body, { idempotencyKey: intents.current.get(material), signal: controller.signal })
        : await client.portalCommand(path, body, { idempotencyKey: intents.current.get(material), signal: controller.signal });
      if (!mounted.current || controller.signal.aborted) return null;
      intents.current.delete(material); setNotice('Đã ghi nhận thao tác.'); onDone?.(result); return result;
    } catch (failure) { if (mounted.current && failure.name !== 'AbortError') setError(failure); return null; }
    finally { if (pending.current === controller) { running.current = false; if (mounted.current) setBusy(false); } }
  };
  const clearFeedback = () => { setError(null); setNotice(''); };
  return { run, busy, error, notice, clearFeedback };
}

export function Field({ label, children, ...props }) {
  const visibleLabel = copyText(label);
  const control = React.isValidElement(children) && ['input', 'select', 'textarea'].includes(children.type)
    ? React.cloneElement(children, { 'aria-label': children.props['aria-label'] || visibleLabel })
    : children || <input aria-label={visibleLabel} {...props} />;
  return <label className="portal-field"><span>{visibleLabel}</span>{control}</label>;
}
export function State({ state }) {
  return <>{state.loading && <p role="status" className="portal-loading"><LoaderCircle size={18} className="request-spinner" aria-hidden="true" />{copyText("Đang tải…")}</p>}
    {state.error && <div role="alert" className="portal-error"><p>{errorMessage(state.error)}</p>{state.error.correlationId && <small>{phrase("Mã hỗ trợ: {0}", state.error.correlationId)}</small>}{state.refresh && <button type="button" onClick={state.refresh}>{copyText("Thử lại")}</button>}</div>}
    {state.notice && <p role="status" className="portal-notice">{copyText(state.notice)}</p>}</>;
}
export function Page({ title, description, logo = null, children, onRefresh, heading: Heading = 'h1', className = '' }) {
  const titleBlock = <div>{Heading === 'h1' && <p className="resident-eyebrow">{copyText("GreenCity · Dịch vụ cư dân")}</p>}<Heading>{copyText(title)}</Heading><p>{copyText(description)}</p></div>;
  return <section className={'resident-page portal-page' + (className ? ' ' + className : '')}><div className="resident-page-heading">{logo ? <div className="resident-page-title-with-logo">{logo}{titleBlock}</div> : titleBlock}{onRefresh && <button type="button" className="button-secondary" onClick={onRefresh}><RefreshCw size={16} aria-hidden="true" />{copyText("Làm mới")}</button>}</div>{children}</section>;
}
export function Badge({ status }) { return <span className={`portal-badge status-${status?.toLowerCase()}`}>{PORTAL_LABELS[status] ? copyText(PORTAL_LABELS[status]) : codeLabel(status)}</span>; }
export function Records({ items, children, empty = 'Chưa có dữ liệu trong phạm vi đang chọn.' }) {
  return items?.length ? <div className="portal-records">{items.map(item => <article key={item.id} className="surface portal-record">{children(item)}</article>)}</div> : <p className="surface portal-empty">{copyText(empty)}</p>;
}
export function Action({ row, action, label, path, command, data = {}, children, effectiveDate = false }) {
  const [open, setOpen] = useState(false); const [reason, setReason] = useState('');
  const today = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Ho_Chi_Minh', year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date());
  const [effectiveOn, setEffectiveOn] = useState(today);
  return <div className="portal-inline-action"><button type="button" className="button-secondary" disabled={command.busy} onClick={() => setOpen(!open)} aria-expanded={open}>{copyText(label)}</button>
    {open && <form className="portal-action-form" onSubmit={async event => { event.preventDefault(); const result = await command.run(path, { action, expected_version: row.version, reason, data: effectiveDate ? { ...data, effective_on: effectiveOn } : data }); if (result) { setOpen(false); setReason(''); } }}>
      <Field label={phrase("Lý do — {0}", label)} value={reason} onChange={event => setReason(event.target.value)} minLength={3} maxLength={4000} required />{children}
      {effectiveDate && <><Field label={copyText("Ngày hiệu lực")} type="date" value={effectiveOn} max={today} onChange={event => setEffectiveOn(event.target.value)} required /><p>{copyText("Ngày bắt đầu/tiếp tục được tính phí; ngày tạm dừng/kết thúc không tính phí. Kỳ đã lập hóa đơn cần hồ sơ điều chỉnh riêng.")}</p></>}
      <button type="submit" className="resident-primary" disabled={command.busy}>{command.busy ? copyText("Đang xử lý…") : copyText("Xác nhận")}</button><button type="button" onClick={() => setOpen(false)}>{copyText("Đóng")}</button>
    </form>}
  </div>;
}

export function ResidentProfilePanel({ profile, unitId, onOpenDossiers }) {
  const selected = profile?.units?.find(unit => unit.id === unitId);
  const person = profile?.person;
  const relationshipLabel = value => ({ owner: 'Chủ sở hữu', tenant: 'Người thuê', family_member: 'Thành viên' }[value] || value);
  return <Page title={copyText("Hồ sơ của tôi")} description={copyText("Thông tin cá nhân và căn hộ bạn đang sinh sống.")} heading="h2" className="resident-account-profile">
    <div className="portal-grid"><article className="surface portal-record"><h2>{person?.full_name}</h2><dl className="portal-facts">
      <div><dt>{copyText("Số điện thoại")}</dt><dd>{person?.phone || copyText("Chưa có thông tin")}</dd></div>
      <div><dt>{copyText("Email liên hệ hồ sơ")}</dt><dd>{person?.email || copyText("Chưa có thông tin")}</dd></div>
      <div><dt>{copyText("Email đăng nhập và khôi phục")}</dt><dd>{person?.account_email || copyText("Chưa xác minh — cập nhật trong mục Tài khoản")}</dd></div>
      {person?.birth_date && <div><dt>{copyText("Ngày sinh")}</dt><dd>{person.birth_date}</dd></div>}
      {person?.identity_suffix && <div><dt>{copyText("Giấy tờ định danh")}</dt><dd>{codeLabel(person.identity_type || 'CCCD')} · ***{person.identity_suffix}</dd></div>}
      {person?.nationality && <div><dt>{copyText("Quốc tịch")}</dt><dd>{person.nationality}</dd></div>}
      {person?.residency_type && <div><dt>{copyText("Tình trạng cư trú")}</dt><dd>{codeLabel(person.residency_type)}</dd></div>}
      {person?.emergency_contact && <div><dt>{copyText("Liên hệ khẩn cấp")}</dt><dd>{person.emergency_contact}</dd></div>}
    </dl><p>{copyText("Để thay đổi thông tin cá nhân, hãy gửi đề nghị tại mục Hồ sơ đăng ký. Email khôi phục tài khoản được quản lý riêng trong mục Tài khoản.")}</p><button type="button" className="resident-primary" onClick={onOpenDossiers} disabled={!onOpenDossiers}>{copyText("Gửi đề nghị cập nhật")}</button></article>
      <article className="surface portal-record"><h2>{selected?.unit_number || copyText("Chưa có căn hộ được gắn vào tài khoản")}</h2><p>{selected?.building_name}</p>{selected && <dl className="portal-facts"><div><dt>{copyText("Diện tích")}</dt><dd>{selected.area_m2} m²</dd></div><div><dt>{copyText("Quan hệ")}</dt><dd>{profile?.relationships?.map(r => relationshipLabel(r.relationship_type)).join(', ') || copyText("Theo ủy quyền")}</dd></div><div><dt>{copyText("Tình trạng lưu trú")}</dt><dd>{{ ABSENCE: 'Tạm vắng', RETURN: 'Đã trở lại', MOVE_OUT: 'Đã chuyển ra' }[profile?.presence?.status] || copyText("Đang ở tại căn hộ (chưa khai báo tạm vắng)")}</dd></div><div><dt>{copyText("Người thanh toán phí")}</dt><dd>{profile?.liability ? (profile.liability.is_self ? copyText("Chính bạn") : copyText("Theo đăng ký đã được Ban quản lý duyệt")) : copyText("Theo mặc định của căn hộ")}</dd></div></dl>}{profile?.relationship_history?.length > 0 && <details><summary>{copyText("Lịch sử quan hệ căn hộ")}</summary>{profile.relationship_history.map((r, index) => <p key={index}>{relationshipLabel(r.relationship_type)} · {r.valid_from} → {r.valid_to || copyText("Chưa kết thúc")}{r.ownership_ratio ? ` · ${Number(r.ownership_ratio) * 100}%` : ''}</p>)}</details>}</article></div>
  </Page>;
}

const delegationPermissions = {
  profile: 'Xem hồ sơ', documents: 'Tài liệu', requests: 'Yêu cầu dịch vụ',
  parking: 'Xe/thẻ', booking: 'Đặt tiện ích', payment: 'Thanh toán phí căn hộ',
};

export function DossierForm({ unitId, command, isOwner }) {
  const [kind, setKind] = useState('PROFILE_CHANGE'); const [values, setValues] = useState({ title: '', valid_from: today(), valid_to: '', full_name: '', phone: '', email: '', birth_date: '', nationality: '', residency_type: '', emergency_contact: '', target_username: '', delegate_username: '', contract_reference: '', description: '', contractor: '', ownership_ratio: '1' });
  const [permissions, setPermissions] = useState([]);
  const needsPermission = kind === 'DELEGATION' && permissions.length === 0;
  const profileUpdates = Object.fromEntries(
    ['full_name', 'phone', 'email', 'birth_date', 'nationality', 'residency_type', 'emergency_contact']
      .map(key => [key, values[key].trim()])
      .filter(([, value]) => Boolean(value))
  );
  const emptyProfileChange = kind === 'PROFILE_CHANGE' && Object.keys(profileUpdates).length === 0;
  const set = field => event => setValues(previous => ({ ...previous, [field]: event.target.value }));
  const submit = async event => {
    event.preventDefault();
    if (needsPermission || emptyProfileChange) return;
    let data = {};
    if (kind === 'PROFILE_CHANGE') data = profileUpdates;
    if (kind === 'MOVE_IN') data = { full_name: values.full_name, relationship_type: 'family_member' };
    if (kind === 'LEASE') data = { target_person_id: values.target_username, contract_reference: values.contract_reference };
    if (kind === 'DELEGATION') data = { delegate_username: values.delegate_username, permissions };
    if (kind === 'TRANSFER') data = { target_username: values.target_username, ownership_ratio: values.ownership_ratio };
    if (kind === 'RENOVATION') data = { description: values.description, contractor: values.contractor };
    const result = await command.run('/dossiers', { unit_id: unitId, kind, title: values.title, valid_from: values.valid_from, valid_to: values.valid_to || null, data });
    if (result) {
      setValues(previous => ({ ...previous, title: '', description: '' }));
      setPermissions([]);
    }
  };
  return <form className="surface portal-form" onSubmit={submit}><h2>{copyText("Gửi hồ sơ mới")}</h2><div className="portal-grid">
    <Field label={copyText("Loại hồ sơ")}><select value={kind} onChange={event => setKind(event.target.value)}>{Object.entries(RESIDENT_DOSSIER_KINDS).filter(([key]) => isOwner || ['PROFILE_CHANGE', 'MOVE_OUT', 'ABSENCE', 'RETURN'].includes(key)).map(([key, label]) => <option key={key} value={key}>{copyText(label)}</option>)}</select></Field>
    <Field label={copyText("Tiêu đề")} value={values.title} onChange={set('title')} minLength={3} maxLength={200} required />
    <Field label={copyText("Ngày có hiệu lực")} type="date" value={values.valid_from} onChange={set('valid_from')} required />
    <Field label={copyText("Ngày kết thúc")} type="date" value={values.valid_to} onChange={set('valid_to')} required={['LEASE', 'DELEGATION', 'RENOVATION'].includes(kind)} />
    {['PROFILE_CHANGE', 'MOVE_IN'].includes(kind) && <Field label={kind === 'PROFILE_CHANGE' ? copyText("Họ tên đề nghị cập nhật") : copyText("Họ tên thành viên")} value={values.full_name} onChange={set('full_name')} minLength={kind === 'MOVE_IN' || values.full_name ? 3 : undefined} maxLength={200} required={kind === 'MOVE_IN'} />}
    {kind === 'PROFILE_CHANGE' && <>
      <Field label={copyText("Số điện thoại")} type="tel" maxLength={30} value={values.phone} onChange={set('phone')} />
      <Field label={copyText("Địa chỉ thư điện tử")} type="email" maxLength={254} value={values.email} onChange={set('email')} />
      <Field label={copyText("Ngày sinh")} type="date" min="1900-01-01" value={values.birth_date} onChange={set('birth_date')} />
      <Field label={copyText("Quốc tịch")} maxLength={80} value={values.nationality} onChange={set('nationality')} />
      <Field label={copyText("Tình trạng cư trú")}><select value={values.residency_type} onChange={set('residency_type')}>
        <option value="">{copyText("Giữ nguyên")}</option>
        <option value="PERMANENT">{codeLabel("PERMANENT")}</option>
        <option value="TEMPORARY">{codeLabel("TEMPORARY")}</option>
        <option value="UNSPECIFIED">{codeLabel("UNSPECIFIED")}</option>
      </select></Field>
      <Field label={copyText("Liên hệ khẩn cấp")} maxLength={200} value={values.emergency_contact} onChange={set('emergency_contact')} />
    </>}{['LEASE', 'TRANSFER'].includes(kind) && <Field label={copyText("Mã người thuê (hợp đồng) / tên đăng nhập người nhận (chuyển nhượng)")} value={values.target_username} onChange={set('target_username')} required />}
    {kind === 'LEASE' && <Field label={copyText("Mã hợp đồng thuê")} value={values.contract_reference} onChange={set('contract_reference')} required />}
    {kind === 'TRANSFER' && <Field label={copyText("Tỷ lệ chuyển nhượng (1 = toàn phần)")} type="number" min="0.0001" max="1" step="0.0001" value={values.ownership_ratio} onChange={set('ownership_ratio')} required />}
    {kind === 'DELEGATION' && <>
      <Field label="Tên đăng nhập người được ủy quyền" value={values.delegate_username} onChange={set('delegate_username')} required />
      <fieldset className="portal-permissions"><legend>{copyText('Phạm vi ủy quyền')}</legend>
        {Object.entries(delegationPermissions).map(([key, label]) => <label key={key}>
          <input type="checkbox" checked={permissions.includes(key)} onChange={event => setPermissions(previous =>
            event.target.checked ? [...previous, key] : previous.filter(value => value !== key))} />{copyText(label)}
        </label>)}
      </fieldset>
      {needsPermission && <p>{copyText('Chọn ít nhất một quyền để gửi hồ sơ.')}</p>}
      {permissions.includes('payment') && <p>{copyText('Người nhận quyền cần có tài khoản đã liên kết với căn hộ này.')}</p>}
    </>}
    {kind === 'RENOVATION' && <><Field label={copyText("Nội dung thi công")} value={values.description} onChange={set('description')} minLength={3} required /><Field label={copyText("Nhà thầu / đơn vị thi công")} value={values.contractor} onChange={set('contractor')} required /></>}
  </div>{emptyProfileChange && <p className="portal-help">{copyText("Nhập ít nhất một trường thông tin đề nghị cập nhật.")}</p>}<p className="portal-help">{copyText("Sau khi gửi, mở hồ sơ để bổ sung tài liệu PDF hoặc ảnh. Thông tin có hiệu lực sau khi Ban quản lý xử lý.")}</p><button className="resident-primary" disabled={command.busy || needsPermission || emptyProfileChange} type="submit">{command.busy ? copyText("Đang gửi…") : copyText("Gửi hồ sơ")}</button></form>;
}

function DossierDetail({ row, client, unitId, onChange, manager = false, canCheckLease = false }) {
  const detail = usePortalData(client, `/dossiers/${row.id}`); const [file, setFile] = useState(null); const [supplement, setSupplement] = useState('');
  const command = usePortalCommand(client, () => { detail.refresh(); documents.refresh(); onChange(); });
  const data = detail.data || row;
  const documents = usePortalData(client, '/documents', { unit_id: data.unit_id || unitId });
  const dossierFiles = documents.data?.items?.filter(document => document.dossier_id === data.id) || [];
  const [downloadError, setDownloadError] = useState(null);
  const [supplementData, setSupplementData] = useState(row.data || {});
  const [renovationAllowed, setRenovationAllowed] = useState([]); const [renovationReason, setRenovationReason] = useState('');
  return <div className="portal-detail"><State state={detail} /><State state={command} /><p>{data.decision_reason}</p>
    <State state={{ error: downloadError }} /><ul>{dossierFiles.map(d => <li key={d.id}><button className="button-secondary" onClick={async () => { try { const result = await client.downloadPortalDocument(d.id, data.unit_id || unitId); const url = URL.createObjectURL(result.blob); const a = document.createElement("a"); a.href = url; a.download = result.filename; a.click(); setTimeout(() => URL.revokeObjectURL(url), 1000); } catch (error) { setDownloadError(error); } }}>{phrase("{0} · phiên bản {1}", d.title, d.content_version)}</button></li>)}</ul><p>{copyText("Hiệu lực ")}{data.valid_from}{data.valid_to ? ` → ${data.valid_to}` : ''}</p>
    {canCheckLease && detail.data && !detail.error && data.kind === 'LEASE'
      && ['SUBMITTED', 'WAITING_INFO'].includes(data.status) && client.getLeaseCheckOptions && <LeasePreflightPanel
        key={`${data.id}:${data.version}:${dossierFiles.map(document => `${document.id}:${document.version}`).join(',')}`}
        client={client} dossierId={data.id} dossierVersion={data.version} />}
    <dl className="portal-facts">{Object.entries(data.data || {}).map(([key, value]) => <div key={key}><dt>{copyText({
      full_name: 'Họ tên', phone: 'Điện thoại', email: 'Email', birth_date: 'Ngày sinh', nationality: 'Quốc tịch',
      residency_type: 'Tình trạng cư trú', emergency_contact: 'Liên hệ khẩn cấp', target_username: 'Người nhận',
      delegate_username: 'Người được ủy quyền', contractor: 'Nhà thầu', description: 'Nội dung',
      contract_reference: 'Hợp đồng', ownership_ratio: 'Tỷ lệ sở hữu', co_owners: 'Đồng sở hữu',
      open_billing_account: 'Tự động mở tài khoản tính phí', billing_account_number: 'Mã tài khoản tính phí',
      area_m2: 'Diện tích quản lý (m²)', net_area_m2: 'Diện tích thông thủy (m²)', gross_area_m2: 'Diện tích tim tường (m²)',
      use_purpose: 'Mục đích sử dụng', operating_status: 'Trạng thái vận hành', evidence_reference: 'Căn cứ / mã tài liệu',
      reference: 'Mã biên bản', checklist: 'Điều kiện bàn giao', accepted_items: 'Các mục đã nghiệm thu',
      disputed_items: 'Mục chưa nghiệm thu / bất đồng', defects: 'Tồn tại / lỗi', followup_owner: 'Đầu mối theo dõi',
      handover_from: 'Bên bàn giao', handover_to: 'Bên nhận bàn giao',
      electricity_meter_code: 'Mã công tơ điện', electricity_reading: 'Chỉ số điện (kWh)',
      water_meter_code: 'Mã đồng hồ nước', water_reading: 'Chỉ số nước (m³)',
      keys_count: 'Số bộ chìa khóa', access_cards_count: 'Số thẻ ra vào',
      permissions: 'Phạm vi', allowed_operations: 'Nghiệp vụ được phép khi thi công',
    }[key]) || key}</dt><dd>{Array.isArray(value)
      ? value.map(item => {
          if (key === 'permissions') return copyText(delegationPermissions[item] || item);
          if (item && typeof item === 'object') return `${item.person_id || ''} (${Number(item.ownership_ratio || 0) * 100}%)`.trim();
          return String(item);
        }).join(', ')
      : typeof value === 'boolean' ? copyText(value ? 'Có' : 'Không')
      : key === 'residency_type' || key === 'operating_status' ? codeLabel(value)
      : String(value)}</dd></div>)}</dl>
    {['SUBMITTED', 'WAITING_INFO'].includes(data.status) && <form className="portal-upload" onSubmit={async event => { event.preventDefault(); if (file && await command.run('/documents', { unit_id: data.unit_id || unitId, dossier_id: data.id, title: file.name }, file)) setFile(null); }}><Field label={copyText("Tài liệu minh chứng")}><input type="file" accept="application/pdf,image/png,image/jpeg" onChange={event => setFile(event.target.files?.[0] || null)} /></Field><button className="button-secondary" disabled={!file || command.busy} type="submit">{copyText("Tải tài liệu")}</button></form>}
    <div className="portal-actions">{manager && ['SUBMITTED', 'WAITING_INFO'].includes(data.status) && <><Action row={data} command={command} path={`/dossiers/${data.id}/actions`} action="REJECT" label={copyText("Từ chối")} />{data.status === 'SUBMITTED' && <><Action row={data} command={command} path={`/dossiers/${data.id}/actions`} action="REQUEST_INFO" label={copyText("Yêu cầu bổ sung")} /><Action row={data} command={command} path={`/dossiers/${data.id}/actions`} action="APPROVE" label={copyText("Phê duyệt")} /></>}</>}
      {!manager && ['SUBMITTED', 'WAITING_INFO'].includes(data.status) && <Action row={data} command={command} path={`/dossiers/${data.id}/actions`} action="CANCEL" label={copyText("Hủy hồ sơ")} />}
      {data.status === 'WAITING_INFO' && <form className="portal-action-form" onSubmit={async event => { event.preventDefault(); await command.run(`/dossiers/${data.id}/actions`, { action: 'SUPPLEMENT', expected_version: data.version, reason: supplement, data: supplementData }); }}><div className="portal-grid">{Object.entries(supplementData).filter(([, value]) => typeof value === "string").map(([key, value]) => <Field key={key} label={copyText({ full_name: "Họ tên", phone: "Điện thoại", email: "Email", target_username: "Người nhận / người thuê", delegate_username: "Người được ủy quyền", ownership_ratio: "Tỷ lệ sở hữu", contractor: "Nhà thầu", description: "Nội dung", contract_reference: "Hợp đồng" }[key]) || key} value={value} onChange={event => setSupplementData(v => ({ ...v, [key]: event.target.value }))} required />)}</div><Field label={copyText("Phản hồi bổ sung")} value={supplement} onChange={event => setSupplement(event.target.value)} minLength={3} required /><button className="resident-primary" disabled={command.busy}>{copyText("Gửi bổ sung")}</button></form>}
      {manager && data.kind === 'RENOVATION' && data.status === 'APPROVED' && <form onSubmit={async event => { event.preventDefault(); await command.run(`/dossiers/${data.id}/actions`, { action: 'START', expected_version: data.version, reason: renovationReason, data: { allowed_operations: renovationAllowed } }); }}><fieldset><legend>{copyText("Nghiệp vụ BQL cho phép khi thi công")}</legend>{[['LEASE', 'Hợp đồng thuê'], ['MOVE_IN', 'Chuyển vào'], ['BOOKING', 'Đặt tiện ích'], ['SERVICE', 'Đăng ký dịch vụ'], ['PARKING', 'Đăng ký xe']].map(([k, label]) => <label key={k}><input type="checkbox" checked={renovationAllowed.includes(k)} onChange={event => setRenovationAllowed(v => event.target.checked ? [...v, k] : v.filter(x => x !== k))} />{copyText(label)}</label>)}</fieldset><Field label={copyText("Căn cứ bắt đầu thi công")} required minLength={3} value={renovationReason} onChange={event => setRenovationReason(event.target.value)} /><button disabled={command.busy}>{copyText("Bắt đầu thi công")}</button></form>}{manager && (data.status === 'IN_PROGRESS' || (data.status === 'APPROVED' && data.kind !== 'RENOVATION')) && <Action row={data} command={command} path={`/dossiers/${data.id}/actions`} action="COMPLETE" label={copyText("Kết thúc hồ sơ")} />}
      {manager && data.kind === 'DELEGATION' && ['APPROVED', 'COMPLETED'].includes(data.status) && <Action row={data} command={command} path={`/dossiers/${data.id}/actions`} action="REVOKE" label={copyText("Thu hồi ủy quyền")} />}
    </div>{data.history?.length > 0 && <ol className="portal-history">{data.history.map(event => <li key={event.id}><strong>{when(event.created_at)}</strong><span>{copyText(event.message)}</span></li>)}</ol>}
  </div>;
}

export function DossiersPanel({ client, unitId, buildingId, profile, manager = false, canCheckLease = false, initialDossierId = '' }) {
  const [page, setPage] = useState(1);
  const [filterKind, setFilterKind] = useState('');
  const [filterStatus, setFilterStatus] = useState('');
  const [filterQuery, setFilterQuery] = useState('');
  const pageSize = 25;
  const state = usePortalData(client, '/dossiers', {
    unit_id: unitId,
    building_id: buildingId,
    kind: filterKind || undefined,
    status: filterStatus || undefined,
    q: filterQuery.trim() || undefined,
    page,
    page_size: pageSize,
  });
  const command = usePortalCommand(client, state.refresh); const [selected, setSelected] = useState(initialDossierId || null);
  const isOwner = profile?.relationships?.some(r => r.relationship_type === 'owner');
  const total = state.data?.total ?? state.data?.items?.length ?? 0;
  const totalPages = Math.max(1, Math.ceil(total / pageSize));
  const hasMore = state.data?.has_more ?? page < totalPages;
  return <Page title={manager ? copyText("Tiếp nhận hồ sơ cư dân") : copyText("Hồ sơ đăng ký")} description={copyText(manager ? "Theo dõi đề nghị, minh chứng và quyết định xử lý." : "Gửi đề nghị thay đổi thông tin cá nhân, khai báo tạm vắng, chuyển vào/ra, cải tạo hoặc ủy quyền. Nếu cần báo sự cố kỹ thuật hay vệ sinh, hãy dùng mục Yêu cầu dịch vụ.")} onRefresh={state.refresh}><State state={state} /><State state={command} />{!manager && <DossierForm unitId={unitId} command={command} isOwner={isOwner} />}
    <div className="surface portal-form"><div className="portal-grid">
      <Field label={copyText("Lọc theo loại hồ sơ")}><select value={filterKind} onChange={e => { setFilterKind(e.target.value); setPage(1); setSelected(null); }}>
        <option value="">{copyText("Tất cả loại hồ sơ")}</option>
        {Object.entries(manager ? DOSSIER_KINDS : RESIDENT_DOSSIER_KINDS).map(([key, label]) => <option key={key} value={key}>{copyText(label)}</option>)}
      </select></Field>
      <Field label={copyText("Lọc theo trạng thái")}><select value={filterStatus} onChange={e => { setFilterStatus(e.target.value); setPage(1); setSelected(null); }}>
        <option value="">{copyText("Tất cả trạng thái")}</option>
        {['SUBMITTED', 'WAITING_INFO', 'APPROVED', 'IN_PROGRESS', 'COMPLETED', 'REJECTED', 'CANCELLED', 'REVOKED'].map(status => <option key={status} value={status}>{PORTAL_LABELS[status] ? copyText(PORTAL_LABELS[status]) : codeLabel(status)}</option>)}
      </select></Field>
      <Field label={copyText("Tìm theo tiêu đề")} type="search" maxLength={120} value={filterQuery} onChange={e => { setFilterQuery(e.target.value); setPage(1); setSelected(null); }} />
    </div></div>
    {!state.loading && !state.error && <Records items={state.data?.items}>{row => <><div className="portal-record-head"><div><p>{DOSSIER_KINDS[row.kind] || codeLabel(row.kind)}</p><h2>{row.title}</h2><small>{when(row.created_at)}</small></div><Badge status={row.status} /></div><button className="button-secondary" type="button" onClick={() => setSelected(selected === row.id ? null : row.id)} aria-expanded={selected === row.id}>{copyText("Chi tiết hồ sơ")}</button>{selected === row.id && <DossierDetail row={row} unitId={unitId} client={client} onChange={state.refresh} manager={manager} canCheckLease={canCheckLease} />}</>}</Records>}
    {(page > 1 || hasMore || total > pageSize) && <div className="portal-actions" role="navigation" aria-label={copyText("Phân trang hồ sơ")}>
      <button type="button" className="button-secondary" disabled={page <= 1 || state.loading} onClick={() => { setPage(p => Math.max(1, p - 1)); setSelected(null); }}>{copyText("Trang trước")}</button>
      <span>{phrase("Trang {0} / {1} ({2} hồ sơ)", page, totalPages, total)}</span>
      <button type="button" className="button-secondary" disabled={!hasMore || state.loading} onClick={() => { setPage(p => p + 1); setSelected(null); }}>{copyText("Trang sau")}</button>
    </div>}
  </Page>;
}

export function VehiclesPanel({ client, unitId, manager = false, roles = [] }) {
  const state = usePortalData(client, '/vehicles', { unit_id: unitId }); const cards = usePortalData(client, '/credentials', { unit_id: unitId });
  const resources = usePortalData(client, '/resources', { kind: 'PARKING', unit_id: unitId });
  const command = usePortalCommand(client, () => { state.refresh(); cards.refresh(); });
  const [values, setValues] = useState({ resource_id: '', plate: '', vehicle_type: 'MOTORBIKE' });
  const canApprove = roles.some(role => ['admin', 'director', 'cskh'].includes(role));
  const canCard = roles.some(role => ['admin', 'director', 'security'].includes(role));
  return <Page title={copyText("Xe & thẻ")} description={copyText("Đăng ký suất xe, theo dõi danh sách chờ và báo mất thẻ.")} onRefresh={() => { state.refresh(); cards.refresh(); }}><State state={state} /><State state={cards} /><State state={command} />
    {!manager && <form className="surface portal-form" onSubmit={async event => { event.preventDefault(); await command.run('/vehicles', { ...values, unit_id: unitId }); }}><h2>{copyText("Đăng ký phương tiện")}</h2><State state={resources} /><div className="portal-grid"><Field label={copyText("Bãi xe")}><select value={values.resource_id} onChange={event => setValues(v => ({ ...v, resource_id: event.target.value }))} required><option value="">{copyText("Chọn bãi xe")}</option>{resources.data?.items?.filter(row => row.status === 'OPEN').map(row => <option key={row.id} value={row.id}>{row.name} · {money(row.fee_vnd)}{copyText("/kỳ")}</option>)}</select></Field><Field label={copyText("Biển số")} value={values.plate} onChange={event => setValues(v => ({ ...v, plate: event.target.value }))} required minLength={3} maxLength={30} /><Field label={copyText("Loại xe")}><select value={values.vehicle_type} onChange={event => setValues(v => ({ ...v, vehicle_type: event.target.value }))}><option value="MOTORBIKE">{copyText("Xe máy")}</option><option value="CAR">{copyText("Ô tô")}</option><option value="BICYCLE">{copyText("Xe đạp")}</option></select></Field></div><button className="resident-primary" disabled={command.busy}>{copyText("Gửi đăng ký")}</button></form>}
    {!state.loading && !state.error && <Records items={state.data?.items}>{row => <><div className="portal-record-head"><h2><Car size={20} aria-hidden="true" />{row.plate}</h2><Badge status={row.status} /></div><p>{copyText("Phí đã công bố: ")}{money(row.policy_snapshot?.fee_vnd)}{copyText("/kỳ")}{row.offer_expires_at ? phrase(" · Xác nhận trước {0}", when(row.offer_expires_at)) : ''}</p><div className="portal-actions">
      {manager && canApprove && row.status === 'PENDING' && <Action row={row} command={command} path={`/vehicles/${row.id}/actions`} action="APPROVE" label={copyText("Duyệt đăng ký")} />}
      {manager && canApprove && row.status === 'WAITING' && <Action row={row} command={command} path={`/vehicles/${row.id}/actions`} action="OFFER" label={copyText("Mời nhận suất")} />}
      {!manager && row.status === 'OFFERED' && <Action row={row} command={command} path={`/vehicles/${row.id}/actions`} action="CONFIRM" label={copyText("Nhận suất")} />}
      {(!manager || canApprove) && row.status === 'ACTIVE' && <Action row={row} command={command} path={`/vehicles/${row.id}/actions`} action="PAUSE" effectiveDate={row.policy_snapshot?.charge_when_paused === false} label={row.policy_snapshot?.charge_when_paused === false ? copyText("Tạm dừng thu phí (giữ suất)") : copyText("Tạm dừng (giữ suất và phí)")} />}
      {(!manager || canApprove) && row.status === 'PAUSED' && <Action row={row} command={command} path={`/vehicles/${row.id}/actions`} action="RESUME" effectiveDate={row.policy_snapshot?.charge_when_paused === false} label={copyText("Tiếp tục")} />}
      {(!manager || canApprove) && row.status !== 'CANCELLED' && <Action row={row} command={command} path={`/vehicles/${row.id}/actions`} action="CANCEL" effectiveDate={['ACTIVE', 'PAUSED'].includes(row.status)} label={copyText("Hủy đăng ký")} />}
      {manager && canCard && row.status === 'ACTIVE' && <Action row={row} command={command} path={`/vehicles/${row.id}/credential`} action="ISSUE" label={copyText("Cấp thẻ")} />}
    </div></>}</Records>}
    <h2>{copyText("Thẻ ra vào")}</h2>{!cards.loading && !cards.error && <Records items={cards.data?.items}>{row => <><div className="portal-record-head"><h3>{row.code}</h3><Badge status={row.status} /></div><p>{phrase("Hết hạn {0} · ", row.valid_to)}{row.sync_status === 'APPLIED' ? copyText("Thiết bị đã xác nhận") : row.sync_status === 'PENDING' ? copyText("Chờ thiết bị xác nhận") : copyText("Chưa kết nối thiết bị")}</p><div className="portal-actions">{!manager && row.status === 'ACTIVE' && <Action row={row} command={command} path={`/credentials/${row.id}/actions`} action="LOST" label={copyText("Báo mất / khóa khẩn cấp")} />}{manager && canCard && <>{row.status !== 'REVOKED' && <Action row={row} command={command} path={`/credentials/${row.id}/actions`} action="REVOKE" label={copyText("Thu hồi")} />}{row.status === 'ACTIVE' && <Action row={row} command={command} path={`/credentials/${row.id}/actions`} action="LOCK" label={copyText("Khóa thẻ")} />}{row.status === 'LOCKED' && <Action row={row} command={command} path={`/credentials/${row.id}/actions`} action="UNLOCK" label={copyText("Mở khóa thẻ")} />}{row.status === 'ACTIVE' && <Action row={row} command={command} path={`/credentials/${row.id}/actions`} action="RENEW" label={copyText("Gia hạn")} />}{['LOST', 'LOCKED', 'EXPIRED'].includes(row.status) && <Action row={row} command={command} path={`/credentials/${row.id}/actions`} action="REPLACE" label={copyText("Cấp lại")} />}</>}</div></>}</Records>}
  </Page>;
}

export function BookingsPanel({ client, unitId, manager = false }) {
  const state = usePortalData(client, '/bookings', { unit_id: unitId }); const resources = usePortalData(client, '/resources', { kind: 'FACILITY', unit_id: unitId });
  const command = usePortalCommand(client, state.refresh); const [values, setValues] = useState({ resource_id: '', starts_at: '', ends_at: '', quantity: '1' });
  const selected = resources.data?.items?.find(row => row.id === values.resource_id);
  const availability = usePortalData(client, values.resource_id ? `/resources/${values.resource_id}/availability` : '/resources', values.starts_at && values.ends_at ? { unit_id: unitId, starts_at: new Date(values.starts_at).toISOString(), ends_at: new Date(values.ends_at).toISOString() } : {}, !manager && !!unitId && !!values.resource_id && !!values.starts_at && !!values.ends_at);
  return <Page title={copyText("Đặt tiện ích")} description={copyText("Chọn thời gian, xem điều kiện và theo dõi lượt đặt.")} onRefresh={state.refresh}><State state={state} /><State state={command} />
    {!manager && <form className="surface portal-form" onSubmit={async event => { event.preventDefault(); await command.run('/bookings', { ...values, unit_id: unitId, quantity: Number(values.quantity), starts_at: new Date(values.starts_at).toISOString(), ends_at: new Date(values.ends_at).toISOString() }); }}><State state={resources} /><div className="portal-grid"><Field label={copyText("Tiện ích")}><select value={values.resource_id} onChange={event => setValues(v => ({ ...v, resource_id: event.target.value }))} required><option value="">{copyText("Chọn tiện ích")}</option>{resources.data?.items?.filter(row => row.status === 'OPEN').map(row => <option key={row.id} value={row.id}>{row.name}</option>)}</select></Field>{[['starts_at', 'Bắt đầu'], ['ends_at', 'Kết thúc']].map(([field, label]) => <Field key={field} label={copyText(label)} type="datetime-local" value={values[field]} onChange={event => setValues(v => ({ ...v, [field]: event.target.value }))} required />)}<Field label={copyText("Số suất")} type="number" min="1" value={values.quantity} onChange={event => setValues(v => ({ ...v, quantity: event.target.value }))} required /></div>
      <State state={availability} />{availability.data && <p>{phrase("Còn {0} / {1} suất trong khung đã chọn. Hệ thống sẽ kiểm tra lại chỗ trống khi bạn xác nhận.", availability.data.available, availability.data.capacity)}</p>}{selected?.policy.opening_weekdays && <p>{copyText("Ngày mở cửa: ")}{selected.policy.opening_weekdays.map(d => d === 7 ? 'Chủ nhật' : `Thứ ${d + 1}`).join(', ')} · {selected.policy.opens_at}–{selected.policy.closes_at}{copyText(" (giờ Việt Nam).")}</p>}{selected && <div className="portal-terms"><p>{copyText("Phí ")}{money(selected.fee_vnd)}{copyText("/suất · Cọc ")}{money(selected.deposit_vnd)}{phrase("/suất · Khung {0} phút.", selected.policy.slot_minutes)}</p><p>{phrase("Hủy trước {0} phút; phí hủy muộn ", selected.policy.cancel_before_minutes)}{money(selected.policy.cancel_fee_vnd)}{copyText(", không đến ")}{money(selected.policy.no_show_fee_vnd)}.</p></div>}<button className="resident-primary" disabled={command.busy}>{copyText("Xác nhận điều kiện và đặt")}</button></form>}
    {!state.loading && !state.error && <Records items={state.data?.items}>{row => <><div className="portal-record-head"><h2><CalendarDays size={20} aria-hidden="true" />{when(row.starts_at)} → {when(row.ends_at)}</h2><Badge status={row.status} /></div><p>{row.hold_expires_at ? phrase("Giữ suất đến {0} · ", when(row.hold_expires_at)) : ""}{phrase("{0} suất · Phí ", row.quantity)}{money(row.policy_snapshot?.fee_vnd)}{copyText(" · Cọc ")}{money(row.policy_snapshot?.deposit_vnd)}</p><div className="portal-actions">
      {row.status === 'AWAITING_DEPOSIT' && <Action row={row} command={command} path={`/bookings/${row.id}/actions`} action="CONFIRM" label={copyText("Kiểm tra cọc và xác nhận")} />}
      {manager && row.status === 'WAITING' && <Action row={row} command={command} path={`/bookings/${row.id}/actions`} action="PROMOTE" label={copyText("Nhận lượt chờ")} />}
      {manager && row.status === 'CONFIRMED' && <><Action row={row} command={command} path={`/bookings/${row.id}/actions`} action="CHECK_IN" label={copyText("Ghi nhận sử dụng")} /><Action row={row} command={command} path={`/bookings/${row.id}/actions`} action="NO_SHOW" label={copyText("Ghi nhận không đến")} /></>}
      {manager && row.status === 'CHECKED_IN' && <Action row={row} command={command} path={`/bookings/${row.id}/actions`} action="COMPLETE" label={copyText("Hoàn tất sử dụng")} />}
      {['WAITING', 'AWAITING_DEPOSIT', 'CONFIRMED'].includes(row.status) && <Action row={row} command={command} path={`/bookings/${row.id}/actions`} action={manager ? 'CANCEL_BY_FACILITY' : 'CANCEL'} label={manager ? copyText("Hủy do sự cố") : copyText("Hủy lượt đặt")} />}
    </div></>}</Records>}
  </Page>;
}

export function RequestConversation({ client, requestId, onChange, manager = false, readOnly = false, renderReplyDraft, initialCounterpartText = '' }) {
  const state = usePortalData(client, `/requests/${requestId}/messages`); const command = usePortalCommand(client, () => { state.refresh(); onChange?.(); });
  const [message, setMessage] = useState(''); const [score, setScore] = useState(5); const data = state.data;
  const [detectedCounterpartLang, setDetectedCounterpartLang] = useState('');
  const translationEnabled = data?.translation_enabled;
  const inferredFromHistory = (() => {
    const items = data?.items || [];
    for (let idx = items.length - 1; idx >= 0; idx -= 1) {
      const guessed = inferTextLanguage(items[idx]?.message);
      if (guessed && (manager ? guessed !== 'vi' : true)) return guessed;
    }
    const fallbackGuess = inferTextLanguage(initialCounterpartText);
    if (fallbackGuess && (manager ? fallbackGuess !== 'vi' : true)) return fallbackGuess;
    return '';
  })();
  const activeCounterpartLang = detectedCounterpartLang || inferredFromHistory;
  const rememberDetected = lang => {
    if (lang && lang !== 'other' && (manager ? lang !== 'vi' : true)) setDetectedCounterpartLang(lang);
  };
  const waitingForResident = !manager && data?.status === 'WAITING_INFO';
  const lastQuestion = waitingForResident && data.items?.findLast(item => item.action === 'REQUEST_INFO');
  const history = <ol className="portal-history">{data?.items?.map(row => <li key={row.id}>
    <TranslatedRecord client={client} resourceType="REQUEST_MESSAGE" resourceId={row.id} version={row.version || 1}
      enabled={translationEnabled} compact original={{ message: row.message }} onLanguageDetected={rememberDetected}>
      {({ values, controls }) => <><strong>{when(row.created_at)}</strong><span>{values.message}</span>{controls}</>}
    </TranslatedRecord>
  </li>)}</ol>;
  return <section className="portal-conversation"><h3>{copyText(waitingForResident ? 'Bổ sung thông tin' : 'Trao đổi & phản hồi')}</h3><State state={state} /><State state={command} />
    {lastQuestion && <TranslatedRecord client={client} resourceType="REQUEST_MESSAGE" resourceId={lastQuestion.id}
      version={lastQuestion.version || 1} enabled={translationEnabled} compact original={{ message: lastQuestion.message }}
      onLanguageDetected={rememberDetected}>
      {({ values, controls }) => <div className="resident-followup-question"><strong>{copyText('Nội dung cần bổ sung')}</strong><p>{values.message}</p>{controls}</div>}
    </TranslatedRecord>}
    {!waitingForResident && history}
    {manager && !readOnly && data?.copilot_enabled && ['NEW', 'TRIAGED', 'IN_PROGRESS', 'WAITING_INFO'].includes(data.status)
      && renderReplyDraft?.({
        version: data.version, disabled: command.busy || state.loading || Boolean(state.error), canInsert: !message.trim(),
        translationEnabled: Boolean(translationEnabled),
        suggestedTargetLanguage: activeCounterpartLang || 'en',
        onInsert: draft => setMessage(current => current.trim() ? current : draft),
      })}
    {data && !readOnly && <>{!["CLOSED", "CANCELLED"].includes(data.status) && <form className="portal-action-form" onSubmit={async event => { event.preventDefault(); if (await command.run(`/requests/${requestId}/messages`, { action: 'REPLY', expected_version: data.version, reason: message.trim(), data: {} })) setMessage(''); }}><Field label={copyText(waitingForResident ? 'Thông tin bổ sung' : 'Nội dung trao đổi')}><textarea value={message} onChange={event => setMessage(event.target.value)} minLength={3} maxLength={4000} required rows={3} /></Field><DraftTranslationBar client={client} text={message} enabled={translationEnabled} suggestedTargetLanguage={activeCounterpartLang || (manager ? 'en' : 'vi')} onReplace={setMessage} onAppendBilingual={setMessage} /><button className="resident-primary" disabled={command.busy || message.trim().length < 3}>{copyText(waitingForResident ? 'Gửi bổ sung' : 'Gửi trao đổi')}</button></form>}
    {waitingForResident && <details><summary>{copyText('Lịch sử trao đổi')}</summary>{history}</details>}<div className="portal-actions">
      {manager && ['NEW', 'TRIAGED', 'IN_PROGRESS'].includes(data.status) && <Action row={data} command={command} path={`/requests/${requestId}/messages`} action="REQUEST_INFO" label={copyText("Yêu cầu bổ sung")} />}
      {manager && data.status === 'WAITING_INFO' && <Action row={data} command={command} path={`/requests/${requestId}/messages`} action="RESUME" label={copyText("Tiếp tục xử lý")} />}
      {!manager && data.status === 'RESOLVED' && data.can_confirm !== false && <Action row={data} command={command}
        path={`/requests/${requestId}/messages`} action="CONFIRM" label={copyText('Xác nhận kết quả')} />}
      {!manager && data.status === 'CLOSED' && data.csat_score === null && <div><Field label={copyText("Mức hài lòng")}><select value={score} onChange={event => setScore(Number(event.target.value))}>{[5, 4, 3, 2, 1].map(n => <option key={n} value={n}>{n} / 5</option>)}</select></Field><Action row={data} command={command} path={`/requests/${requestId}/messages`} action="RATE" data={{ score }} label={copyText("Gửi đánh giá")} /></div>}
    </div>{data.csat_score != null && <p>{phrase("Đánh giá đã ghi nhận: {0}/5.", data.csat_score)}</p>}</>}
    {data?.complaint_open && (manager
      ? <Action row={data} command={command} path={`/requests/${requestId}/messages`}
        action="RESOLVE_COMPLAINT" label={copyText('Gửi kết quả giải quyết khiếu nại')} />
      : <p role="status">{copyText('Khiếu nại đang được xem xét.')}</p>)}
    {!manager && data && !data.complaint_open && ['RESOLVED', 'CLOSED'].includes(data.status) &&
      <Action row={data} command={command} path={`/requests/${requestId}/messages`}
        action="COMPLAINT" label={copyText('Gửi khiếu nại về cách phục vụ')} />}
  </section>;
}
