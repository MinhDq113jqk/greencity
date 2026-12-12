import { codeLabel, message as copyText, phrase } from "../preferences/messages.js";
import React, { useEffect, useRef, useState } from 'react';
import { AlertCircle, CreditCard, FileText, Home, LoaderCircle, RefreshCw, Search, ShieldCheck, UserRound, Wrench } from 'lucide-react';
import { PersonDirectoryPanel, UnitDirectoryPanel } from './DirectoryPanels';
import { LocationResults } from './LocationLookup';
import { money } from './PortalPanels';

const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

const STATUS_LABELS = {
  OCCUPIED: 'Đang sử dụng',
  VACANT: 'Đang trống',
  RESERVED: 'Đã giữ chỗ / đặt cọc',
  ACTIVE: 'Đang hoạt động',
  INACTIVE: 'Ngừng hoạt động',
  SUSPENDED: 'Tạm ngừng',
  HANDED_OVER: 'Đã bàn giao',
  UNDER_RENOVATION: 'Đang cải tạo',
  MAINTENANCE: 'Đang bảo trì',
};

const unitStatusLabel = status => {
  if (status === null || status === undefined || status === '') return null;
  const normalized = String(status).trim().toUpperCase();
  if (STATUS_LABELS[normalized]) return copyText(STATUS_LABELS[normalized]);
  return codeLabel(status);
};

const RELATIONSHIP_LABELS = {
  owner: 'Chủ sở hữu',
  tenant: 'Người thuê',
  family_member: 'Thành viên gia đình',
  OWNER: 'Chủ sở hữu',
  TENANT: 'Người thuê',
  RESIDENT: 'Cư dân',
};

const unitErrorCopy = error => {
  if (error?.status === 401 || error?.code === 'ERR-UNAUTHORIZED') return {
    title: 'Phiên đăng nhập đã hết hạn',
    message: 'Vui lòng đăng nhập lại để tiếp tục tra cứu căn hộ.',
  };
  if (error?.code === 'ERR-SCOPE-NOTFOUND') return {
    title: 'Không tìm thấy căn hộ trong phạm vi',
    message: 'Không tìm thấy mã căn hộ hoặc tài khoản của bạn không có quyền xem căn hộ này.',
  };
  if (error?.code === 'ERR-NETWORK') return {
    title: 'Mất kết nối tới máy chủ',
    message: 'Chưa thể tải hồ sơ căn hộ. Kiểm tra kết nối rồi thử lại.',
  };
  return {
    title: 'Không tải được căn hộ 360°',
    message: error?.message || 'Máy chủ chưa thể trả dữ liệu. Vui lòng thử lại.',
  };
};

const displayValue = (value, fallback = 'Ẩn theo quyền phiên') => (
  value === null || value === undefined || value === '' ? fallback : value
);

export function Unit360View({ client, account = null, initialUnitId = '' }) {
  const [section, setSection] = useState('lookup');
  const [unitId, setUnitId] = useState(initialUnitId || '');
  const [fieldError, setFieldError] = useState('');
  const [state, setState] = useState({ status: 'idle', data: null, error: null });
  const controllerRef = useRef(null);
  const retryRef = useRef(null);
  const roles = account?.roles || [];
  const canViewPersons = roles.length === 0 || roles.some(role => ['admin', 'director', 'cskh', 'accountant'].includes(role));

  useEffect(() => () => controllerRef.current?.abort(), []);

  const load = async (read, status) => {
    controllerRef.current?.abort();
    const controller = new AbortController();
    controllerRef.current = controller;
    retryRef.current = () => load(read, status);
    setState({ status: 'loading', data: null, error: null });
    try {
      const data = await read(controller.signal);
      if (controllerRef.current !== controller || controller.signal.aborted) return;
      setState({ status, data, error: null });
    } catch (error) {
      if (error?.name === 'AbortError' || controller.signal.aborted || controllerRef.current !== controller) return;
      setState({ status: 'error', data: null, error });
    }
  };

  const loadUnit = id => {
    setSection('lookup');
    setUnitId(id);
    setFieldError('');
    load(signal => client.getUnit360(id, { signal }), 'success');
  };

  useEffect(() => {
    const normalized = String(initialUnitId || '').trim();
    if (UUID_PATTERN.test(normalized)) {
      loadUnit(normalized);
    }
  }, [initialUnitId]);

  const changeLookup = event => {
    setUnitId(event.target.value);
    setFieldError('');
    if (state.status === 'matches' || state.status === 'loading') {
      controllerRef.current?.abort();
      setState({ status: 'idle', data: null, error: null });
    }
  };

  const submit = event => {
    event.preventDefault();
    const normalized = unitId.trim();
    if (UUID_PATTERN.test(normalized)) {
      setFieldError('');
      loadUnit(normalized);
      return;
    }
    const segments = normalized.split(':').map(segment => segment.trim());
    if (segments.length > 2 || segments.some(segment => !/^[a-z0-9][a-z0-9._/-]{0,49}$/i.test(segment))) {
      setFieldError(copyText('Nhập mã căn hộ hợp lệ hoặc mã hồ sơ căn hộ đầy đủ.'));
      return;
    }
    setFieldError('');
    const code = segments.at(-1);
    const building_code = segments.length === 2 ? segments[0] : undefined;
    load(signal => client.lookupUnits({ code, building_code }, { signal }), 'matches');
  };

  const errorCopy = unitErrorCopy(state.error);
  const unit = state.data;
  const hasExtendedCards = Boolean(unit && (unit.active_lease || unit.billing_summary || unit.operations_summary));

  return <div className="desktop-page unit-360-page">
    <div className="page-heading"><div><p className="eyebrow">{copyText("Hồ sơ không gian")}</p><h1>{copyText("Tra cứu Căn hộ 360°")}</h1></div><span className="subtle-badge">{copyText("Chỉ đọc")}</span></div>

    <nav className="portal-tabs" aria-label={copyText("Phân hệ danh bạ và Căn hộ 360°")}>
      <button type="button" className={section === 'lookup' ? 'button-primary' : 'button-secondary'} aria-current={section === 'lookup' ? 'page' : undefined} onClick={() => setSection('lookup')}>{copyText('Tra cứu 360°')}</button>
      <button type="button" className={section === 'units' ? 'button-primary' : 'button-secondary'} aria-current={section === 'units' ? 'page' : undefined} onClick={() => setSection('units')}>{copyText('Danh bạ căn hộ')}</button>
      {canViewPersons && <button type="button" className={section === 'persons' ? 'button-primary' : 'button-secondary'} aria-current={section === 'persons' ? 'page' : undefined} onClick={() => setSection('persons')}>{copyText('Danh bạ cư dân')}</button>}
    </nav>

    {section === 'units' && <UnitDirectoryPanel client={client} roles={roles} onOpenUnit={loadUnit} />}
    {section === 'persons' && canViewPersons && <PersonDirectoryPanel client={client} onOpenUnit={loadUnit} />}

    {section === 'lookup' && <>
      <section className="surface unit-search-panel" aria-label={copyText("Tra cứu căn hộ theo mã")}>
        <form onSubmit={submit} noValidate>
          <label className="field-label" htmlFor="unit-lookup-id">{copyText("Mã căn hộ hoặc mã hồ sơ căn hộ")}</label>
          <div className="unit-search-row">
            <div className="search-field"><Search size={17} aria-hidden="true" /><input id="unit-lookup-id" name="unit_id" autoComplete="off" spellCheck="false" maxLength={105} aria-describedby="unit-id-help unit-id-error" aria-invalid={Boolean(fieldError)} value={unitId} onChange={changeLookup} /></div>
            <button className="button-primary unit-search-submit" type="submit" disabled={state.status === 'loading'}>{state.status === 'loading' ? <LoaderCircle className="request-spinner" size={17} aria-hidden="true" /> : <Search size={17} aria-hidden="true" />}{copyText("Tra cứu")}</button>
          </div>
          <p id="unit-id-help" className="helper-text">{copyText("Nếu trùng mã căn, thêm mã tòa và dấu hai chấm trước mã căn.")}</p>
          {fieldError && <p id="unit-id-error" className="field-error" role="alert"><AlertCircle size={15} aria-hidden="true" />{fieldError}</p>}
        </form>
      </section>

      {state.status === 'idle' && <section className="surface empty-state unit-empty-state"><Home size={34} aria-hidden="true" /><h2>{copyText("Chưa có căn hộ được chọn")}</h2><p>{copyText("Nhập mã căn hộ để tra cứu hoặc mở mục Danh bạ căn hộ để duyệt theo tòa.")}</p></section>}
      {state.status === 'loading' && <section className="surface request-state request-loading unit-request-state" role="status" aria-live="polite"><LoaderCircle className="request-spinner" size={20} aria-hidden="true" /><span>{copyText("Đang tải căn hộ đúng phạm vi…")}</span></section>}
      {state.status === 'error' && <section className="surface request-state request-error unit-request-state" role="alert"><AlertCircle size={22} aria-hidden="true" /><div><strong>{copyText(errorCopy.title)}</strong><p>{copyText(errorCopy.message)}</p>{state.error?.correlationId && <small>{phrase("Mã đối chiếu: {0}", state.error.correlationId)}</small>}</div><button className="button-secondary" type="button" onClick={() => retryRef.current?.()}><RefreshCw size={16} aria-hidden="true" />{copyText("Thử lại")}</button></section>}

      {state.status === 'matches' && <section className="surface portal-form">
        <LocationResults result={state.data} onSelect={row => loadUnit(row.id)} />
      </section>}

      {state.status === 'success' && unit && <>
        <div className="unit-result-grid">
          <section className="surface unit-profile" aria-labelledby="unit-profile-title">
            <div className="section-heading"><div><p className="eyebrow">{unit.site_code} · {unit.building_code}</p><h2 id="unit-profile-title">{phrase("Căn {0}", unit.unit_number)}</h2><p>{unit.building_name} · {unit.site_name}</p></div><Home size={24} aria-hidden="true" /></div>
            <dl className="unit-summary-grid">
              <div><dt>{copyText("Tầng")}</dt><dd>{unit.floor}</dd></div>
              <div><dt>{copyText("Diện tích")}</dt><dd>{unit.area_m2 === null ? copyText("Ẩn theo quyền phiên") : `${unit.area_m2} m²`}</dd></div>
              <div><dt>{copyText("Trạng thái")}</dt><dd>{displayValue(unitStatusLabel(unit.status))}</dd></div>
              <div><dt>{copyText("Phiên bản hồ sơ")}</dt><dd>{unit.version}</dd></div>
              <div><dt>{copyText("Mã căn hộ")}</dt><dd className="technical-value">{unit.id}</dd></div>
              <div><dt>{copyText("Mã tòa nhà")}</dt><dd className="technical-value">{unit.building_id}</dd></div>
            </dl>
          </section>

          <section className="surface unit-residents" aria-labelledby="unit-residents-title">
            <div className="section-heading"><div><h2 id="unit-residents-title">{copyText("Cư dân liên quan")}</h2><p>{unit.residents_visible ? phrase("{0} hồ sơ được phép hiển thị", unit.residents.length) : copyText("Danh sách được ẩn theo quyền phiên")}</p></div><UserRound size={22} aria-hidden="true" /></div>
            {!unit.residents_visible && <div className="unit-projection-note"><ShieldCheck size={26} aria-hidden="true" /><div><strong>{copyText("Thông tin cư dân đã được ẩn")}</strong><p>{copyText("Bạn chưa được cấp quyền xem thông tin cư dân của căn hộ này.")}</p></div></div>}
            {unit.residents_visible && unit.residents.length === 0 && <div className="empty-state unit-resident-empty"><UserRound size={28} aria-hidden="true" /><h3>{copyText("Chưa có cư dân đang hiển thị")}</h3><p>{copyText("Chưa có thông tin cư trú đang có hiệu lực.")}</p></div>}
            {unit.residents_visible && unit.residents.length > 0 && <ul className="unit-resident-list">{unit.residents.map(resident => {
              const extras = [
                resident.ownership_ratio != null ? `${Number(resident.ownership_ratio) * 100}%` : null,
                resident.entity_type === 'ORGANIZATION' ? codeLabel('ORGANIZATION') : null,
                resident.identity_suffix ? `${codeLabel(resident.identity_type || 'CCCD')} ***${resident.identity_suffix}` : null,
                resident.residency_type ? codeLabel(resident.residency_type) : null,
              ].filter(Boolean);
              const contacts = [resident.phone_masked, resident.email_masked].filter(Boolean).join(' · ');
              return <li key={resident.person_id}>
                <span className="unit-resident-avatar" aria-hidden="true">{resident.full_name.trim().charAt(0).toUpperCase()}</span>
                <div><strong>{resident.full_name}</strong><span>{copyText(RELATIONSHIP_LABELS[resident.relationship_type]) || codeLabel(resident.relationship_type)}{resident.is_active ? copyText(" · Đang hiệu lực") : copyText(" · Hết hiệu lực")}{extras.length > 0 ? ` · ${extras.join(' · ')}` : ''}</span><small>{contacts || copyText('Chưa có thông tin liên hệ')}</small></div>
              </li>;
            })}</ul>}
          </section>
        </div>

        {hasExtendedCards && <div className="unit-360-metrics">
          {unit.billing_summary && <section className="surface unit-metric-card" aria-labelledby="unit-billing-summary-title">
            <div className="section-heading"><div><h3 id="unit-billing-summary-title">{copyText('Tài khoản tính phí & công nợ')}</h3><p>{unit.billing_summary.account_number}</p></div><CreditCard size={20} aria-hidden="true" /></div>
            <dl className="unit-summary-grid">
              <div><dt>{copyText('Trạng thái tài khoản')}</dt><dd>{unitStatusLabel(unit.billing_summary.status)}</dd></div>
              <div><dt>{copyText('Hóa đơn chưa tất toán')}</dt><dd>{unit.billing_summary.open_invoice_count}</dd></div>
              <div><dt>{copyText('Tổng dư nợ hiện hành')}</dt><dd>{money(unit.billing_summary.outstanding_vnd)}</dd></div>
            </dl>
          </section>}

          {unit.active_lease && <section className="surface unit-metric-card" aria-labelledby="unit-lease-summary-title">
            <div className="section-heading"><div><h3 id="unit-lease-summary-title">{copyText('Hợp đồng thuê hiệu lực')}</h3><p>{unit.active_lease.reference}</p></div><FileText size={20} aria-hidden="true" /></div>
            <dl className="unit-summary-grid">
              <div><dt>{copyText('Trạng thái hợp đồng')}</dt><dd>{unitStatusLabel(unit.active_lease.status)}</dd></div>
              <div><dt>{copyText('Thời hạn hiệu lực')}</dt><dd>{unit.active_lease.valid_from} → {unit.active_lease.valid_to}</dd></div>
            </dl>
          </section>}

          {unit.operations_summary && <section className="surface unit-metric-card" aria-labelledby="unit-ops-summary-title">
            <div className="section-heading"><div><h3 id="unit-ops-summary-title">{copyText('Tiện ích & vận hành căn hộ')}</h3><p>{copyText('Tổng hợp bản ghi đang hoạt động')}</p></div><Wrench size={20} aria-hidden="true" /></div>
            <dl className="unit-summary-grid">
              <div><dt>{copyText('Xe đang đăng ký')}</dt><dd>{unit.operations_summary.active_vehicles_count}</dd></div>
              <div><dt>{copyText('Thẻ ra vào hiệu lực')}</dt><dd>{unit.operations_summary.active_credentials_count}</dd></div>
              <div><dt>{copyText('Đồng hồ đang hoạt động')}</dt><dd>{unit.operations_summary.active_meters_count}</dd></div>
              <div><dt>{copyText('Yêu cầu dịch vụ đang mở')}</dt><dd>{unit.operations_summary.open_service_requests_count}</dd></div>
            </dl>
          </section>}
        </div>}
      </>}
    </>}
  </div>;
}
