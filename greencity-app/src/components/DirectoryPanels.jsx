import React, { useEffect, useRef, useState } from 'react';
import { Building2, Check, Copy, Home, LoaderCircle, RefreshCw, Users } from 'lucide-react';
import { codeLabel, errorMessage, message as copyText, phrase } from '../preferences/messages.js';
import { Field } from './PortalPanels';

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

const RELATION_LABELS = {
  owner: 'Chủ sở hữu',
  tenant: 'Người thuê',
  family_member: 'Thành viên',
};

const unitStatusLabel = status => {
  if (status === null || status === undefined || status === '') return copyText('Ẩn theo quyền phiên');
  const key = String(status).trim().toUpperCase();
  return STATUS_LABELS[key] ? copyText(STATUS_LABELS[key]) : codeLabel(status);
};

export function UnitDirectoryPanel({ client, roles = [], onOpenUnit }) {
  const canFilterOwner = roles.some(role => ['admin', 'director', 'cskh', 'accountant'].includes(role));
  const canFilterStatus = roles.some(role => ['admin', 'director', 'cskh', 'accountant', 'technical_lead', 'technician'].includes(role));
  const [buildings, setBuildings] = useState([]);
  const [buildingId, setBuildingId] = useState('');
  const [codeQuery, setCodeQuery] = useState('');
  const [floor, setFloor] = useState('');
  const [status, setStatus] = useState('');
  const [hasOwner, setHasOwner] = useState('');
  const [page, setPage] = useState(1);
  const [reloadKey, setReloadKey] = useState(0);
  const [state, setState] = useState({ loading: true, data: null, error: null });
  const pageSize = 25;

  useEffect(() => {
    const controller = new AbortController();
    client.portalGet('/options', { include_units: false }, { signal: controller.signal })
      .then(result => {
        if (!controller.signal.aborted && Array.isArray(result?.buildings)) setBuildings(result.buildings);
      })
      .catch(() => {});
    return () => controller.abort();
  }, [client]);

  useEffect(() => {
    const controller = new AbortController();
    setState(previous => ({ ...previous, loading: true, error: null }));
    const parsedFloor = floor.trim() !== '' && /^-?\d+$/.test(floor.trim()) ? Number(floor.trim()) : undefined;
    client.lookupUnits({
      code: codeQuery.trim() || undefined,
      prefix: Boolean(codeQuery.trim()),
      building_id: buildingId || undefined,
      status: status || undefined,
      floor: parsedFloor,
      has_owner: hasOwner === 'yes' ? true : hasOwner === 'no' ? false : undefined,
      include_summary: true,
      page,
      page_size: pageSize,
    }, { signal: controller.signal })
      .then(data => {
        if (!controller.signal.aborted) setState({ loading: false, data, error: null });
      })
      .catch(error => {
        if (!controller.signal.aborted && error?.name !== 'AbortError') {
          setState({ loading: false, data: null, error });
        }
      });
    return () => controller.abort();
  }, [client, buildingId, codeQuery, floor, status, hasOwner, page, reloadKey]);

  const items = state.data?.items || [];
  const total = state.data?.total ?? items.length;
  const totalPages = Math.max(1, Math.ceil(total / pageSize));
  const hasMore = state.data?.has_more ?? page < totalPages;

  return <section className="surface directory-panel" aria-labelledby="unit-directory-title">
    <div className="section-heading">
      <div>
        <h2 id="unit-directory-title">{copyText('Danh bạ căn hộ')}</h2>
        <p>{phrase('Hiển thị {0} / {1} căn hộ trong phạm vi được cấp quyền.', items.length, total)}</p>
      </div>
      <button type="button" className="button-secondary" disabled={state.loading} onClick={() => setReloadKey(value => value + 1)}>
        <RefreshCw size={15} aria-hidden="true" />{copyText('Làm mới')}
      </button>
    </div>

    <div className="directory-filters">
      {buildings.length > 0 && <Field label={copyText('Tòa nhà')}>
        <select value={buildingId} onChange={event => { setBuildingId(event.target.value); setPage(1); }}>
          <option value="">{copyText('Tất cả tòa trong phạm vi')}</option>
          {buildings.map(building => <option key={building.id} value={building.id}>{building.name}</option>)}
        </select>
      </Field>}
      <Field label={copyText('Tìm mã căn hộ')} type="search" maxLength={50} value={codeQuery}
        placeholder={copyText('Nhập tiền tố mã căn, ví dụ A-12')}
        onChange={event => { setCodeQuery(event.target.value); setPage(1); }} />
      <Field label={copyText('Tầng')} type="number" value={floor}
        onChange={event => { setFloor(event.target.value); setPage(1); }} />
      {canFilterStatus && <Field label={copyText('Trạng thái căn hộ')}>
        <select value={status} onChange={event => { setStatus(event.target.value); setPage(1); }}>
          <option value="">{copyText('Tất cả trạng thái')}</option>
          {['VACANT', 'OCCUPIED', 'RESERVED', 'HANDED_OVER', 'UNDER_RENOVATION', 'INACTIVE'].map(item => (
            <option key={item} value={item}>{copyText(STATUS_LABELS[item])}</option>
          ))}
        </select>
      </Field>}
      {canFilterOwner && <Field label={copyText('Chủ sở hữu')}>
        <select value={hasOwner} onChange={event => { setHasOwner(event.target.value); setPage(1); }}>
          <option value="">{copyText('Tất cả căn hộ')}</option>
          <option value="yes">{copyText('Đã có chủ sở hữu')}</option>
          <option value="no">{copyText('Chưa có chủ sở hữu')}</option>
        </select>
      </Field>}
    </div>

    {state.loading && <p className="directory-status" role="status"><LoaderCircle size={17} className="request-spinner" aria-hidden="true" />{copyText('Đang tải danh bạ căn hộ…')}</p>}
    {state.error && <div className="directory-error" role="alert"><p>{errorMessage(state.error)}</p></div>}

    {!state.loading && !state.error && items.length === 0 && (
      <div className="empty-state directory-empty">
        <Building2 size={28} aria-hidden="true" />
        <h3>{copyText('Không có căn hộ phù hợp bộ lọc')}</h3>
        <p>{copyText('Thử bỏ bớt điều kiện lọc hoặc chọn tòa nhà khác.')}</p>
      </div>
    )}

    {!state.loading && !state.error && items.length > 0 && (
      <div className="table-scroll" role="region" aria-label={copyText('Bảng danh bạ căn hộ')} tabIndex={0}>
        <table className="directory-table">
          <thead>
            <tr>
              <th scope="col">{copyText('Tòa nhà')}</th>
              <th scope="col">{copyText('Mã căn')}</th>
              <th scope="col">{copyText('Tầng')}</th>
              <th scope="col">{copyText('Diện tích')}</th>
              <th scope="col">{copyText('Trạng thái')}</th>
              {canFilterOwner && <th scope="col">{copyText('Chủ / Cư dân')}</th>}
              {canFilterOwner && <th scope="col">{copyText('Tài khoản phí')}</th>}
              <th scope="col">{copyText('Thao tác')}</th>
            </tr>
          </thead>
          <tbody>
            {items.map(row => <tr key={row.id}>
              <td><strong>{row.building_code}</strong><small>{row.building_name}</small></td>
              <td><strong>{row.unit_number}</strong></td>
              <td>{row.floor}</td>
              <td>{row.area_m2 == null ? copyText('Ẩn theo quyền phiên') : `${row.area_m2} m²`}</td>
              <td><span className="subtle-badge">{unitStatusLabel(row.status)}</span></td>
              {canFilterOwner && <td>{row.active_owner_count == null ? '—' : phrase('{0} chủ · {1} cư dân', row.active_owner_count, row.active_resident_count)}</td>}
              {canFilterOwner && <td>{row.has_billing_account == null ? '—' : copyText(row.has_billing_account ? 'Đã mở' : 'Chưa mở')}</td>}
              <td>
                <button type="button" className="button-secondary" onClick={() => onOpenUnit(row.id)}>
                  <Home size={14} aria-hidden="true" />{copyText('Xem 360°')}
                </button>
              </td>
            </tr>)}
          </tbody>
        </table>
      </div>
    )}

    {(page > 1 || hasMore || total > pageSize) && <nav className="directory-pagination" aria-label={copyText('Phân trang danh bạ căn hộ')}>
      <button type="button" className="button-secondary" disabled={page <= 1 || state.loading} onClick={() => setPage(value => Math.max(1, value - 1))}>{copyText('Trang trước')}</button>
      <span>{phrase('Trang {0} / {1} ({2} căn hộ)', page, totalPages, total)}</span>
      <button type="button" className="button-secondary" disabled={!hasMore || state.loading} onClick={() => setPage(value => value + 1)}>{copyText('Trang sau')}</button>
    </nav>}
  </section>;
}

export function PersonDirectoryPanel({ client, onOpenUnit }) {
  const [query, setQuery] = useState('');
  const [entityType, setEntityType] = useState('');
  const [residencyType, setResidencyType] = useState('');
  const [hasUnit, setHasUnit] = useState('');
  const [page, setPage] = useState(1);
  const [reloadKey, setReloadKey] = useState(0);
  const [copiedId, setCopiedId] = useState('');
  const [state, setState] = useState({ loading: true, data: null, error: null });
  const copyTimer = useRef(null);
  const pageSize = 25;

  useEffect(() => () => clearTimeout(copyTimer.current), []);

  useEffect(() => {
    const controller = new AbortController();
    setState(previous => ({ ...previous, loading: true, error: null }));
    client.portalGet('/property/persons', {
      q: query.trim() || undefined,
      entity_type: entityType || undefined,
      residency_type: residencyType || undefined,
      has_unit: hasUnit === 'yes' ? true : hasUnit === 'no' ? false : undefined,
      include_units: true,
      page,
      page_size: pageSize,
    }, { signal: controller.signal })
      .then(data => {
        if (!controller.signal.aborted) setState({ loading: false, data, error: null });
      })
      .catch(error => {
        if (!controller.signal.aborted && error?.name !== 'AbortError') {
          setState({ loading: false, data: null, error });
        }
      });
    return () => controller.abort();
  }, [client, query, entityType, residencyType, hasUnit, page, reloadKey]);

  const copyPersonId = async id => {
    try {
      await navigator.clipboard.writeText(id);
      setCopiedId(id);
      clearTimeout(copyTimer.current);
      copyTimer.current = setTimeout(() => setCopiedId(''), 2500);
    } catch {
      setCopiedId('');
    }
  };

  const items = state.data?.items || [];
  const total = state.data?.total ?? items.length;
  const totalPages = Math.max(1, Math.ceil(total / pageSize));
  const hasMore = state.data?.has_more ?? page < totalPages;

  return <section className="surface directory-panel" aria-labelledby="person-directory-title">
    <div className="section-heading">
      <div>
        <h2 id="person-directory-title">{copyText('Danh bạ cư dân')}</h2>
        <p>{phrase('Hiển thị {0} / {1} hồ sơ cá nhân trong phạm vi.', items.length, total)}</p>
      </div>
      <button type="button" className="button-secondary" disabled={state.loading} onClick={() => setReloadKey(value => value + 1)}>
        <RefreshCw size={15} aria-hidden="true" />{copyText('Làm mới')}
      </button>
    </div>

    <div className="directory-filters">
      <Field label={copyText('Tìm họ tên / liên hệ / 4 số cuối')} type="search" maxLength={120} value={query}
        placeholder={copyText('Nhập tên, số điện thoại hoặc 4 số cuối CCCD')}
        onChange={event => { setQuery(event.target.value); setPage(1); }} />
      <Field label={copyText('Loại chủ thể')}>
        <select value={entityType} onChange={event => { setEntityType(event.target.value); setPage(1); }}>
          <option value="">{copyText('Tất cả chủ thể')}</option>
          <option value="INDIVIDUAL">{codeLabel('INDIVIDUAL')}</option>
          <option value="ORGANIZATION">{codeLabel('ORGANIZATION')}</option>
        </select>
      </Field>
      <Field label={copyText('Tình trạng cư trú')}>
        <select value={residencyType} onChange={event => { setResidencyType(event.target.value); setPage(1); }}>
          <option value="">{copyText('Tất cả tình trạng')}</option>
          <option value="PERMANENT">{codeLabel('PERMANENT')}</option>
          <option value="TEMPORARY">{codeLabel('TEMPORARY')}</option>
          <option value="UNSPECIFIED">{codeLabel('UNSPECIFIED')}</option>
        </select>
      </Field>
      <Field label={copyText('Liên kết căn hộ')}>
        <select value={hasUnit} onChange={event => { setHasUnit(event.target.value); setPage(1); }}>
          <option value="">{copyText('Tất cả hồ sơ')}</option>
          <option value="yes">{copyText('Đã gắn căn hộ')}</option>
          <option value="no">{copyText('Chưa gắn căn hộ')}</option>
        </select>
      </Field>
    </div>

    {copiedId && <p className="directory-status" role="status">{copyText('Đã sao chép mã hồ sơ cá nhân.')}</p>}
    {state.loading && <p className="directory-status" role="status"><LoaderCircle size={17} className="request-spinner" aria-hidden="true" />{copyText('Đang tải danh bạ cư dân…')}</p>}
    {state.error && <div className="directory-error" role="alert"><p>{errorMessage(state.error)}</p></div>}

    {!state.loading && !state.error && items.length === 0 && (
      <div className="empty-state directory-empty">
        <Users size={28} aria-hidden="true" />
        <h3>{copyText('Không có hồ sơ cư dân phù hợp')}</h3>
        <p>{copyText('Thử thay đổi từ khóa hoặc bộ lọc phía trên.')}</p>
      </div>
    )}

    {!state.loading && !state.error && items.length > 0 && (
      <div className="table-scroll" role="region" aria-label={copyText('Bảng danh bạ cư dân')} tabIndex={0}>
        <table className="directory-table">
          <thead>
            <tr>
              <th scope="col">{copyText('Họ và tên')}</th>
              <th scope="col">{copyText('Định danh')}</th>
              <th scope="col">{copyText('Liên hệ')}</th>
              <th scope="col">{copyText('Cư trú')}</th>
              <th scope="col">{copyText('Căn hộ đang gắn')}</th>
              <th scope="col">{copyText('Thao tác')}</th>
            </tr>
          </thead>
          <tbody>
            {items.map(person => {
              const phone = person.phone || person.phone_masked;
              const email = person.email || person.email_masked;
              const units = person.units || [];
              return <tr key={person.id}>
                <td><strong>{person.full_name}</strong><small>{codeLabel(person.entity_type || 'INDIVIDUAL')}</small></td>
                <td>{person.identity_suffix ? `${codeLabel(person.identity_type || 'CCCD')} · ***${person.identity_suffix}` : '—'}</td>
                <td><span>{phone || '—'}</span>{email && <small>{email}</small>}</td>
                <td>{person.residency_type ? codeLabel(person.residency_type) : '—'}</td>
                <td>
                  {units.length === 0 ? <small>{copyText('Chưa gắn căn hộ')}</small> : (
                    <div className="directory-unit-chips">
                      {units.map(unit => (
                        <button key={`${unit.id}-${unit.relationship_type}`} type="button" className="button-secondary directory-chip"
                          onClick={() => onOpenUnit(unit.id)}>
                          {unit.building_name} · {unit.unit_number} ({copyText(RELATION_LABELS[unit.relationship_type]) || unit.relationship_type})
                        </button>
                      ))}
                    </div>
                  )}
                </td>
                <td>
                  <button type="button" className="button-secondary" onClick={() => copyPersonId(person.id)}>
                    {copiedId === person.id ? <Check size={14} aria-hidden="true" /> : <Copy size={14} aria-hidden="true" />}
                    {copyText(copiedId === person.id ? 'Đã sao chép' : 'Sao chép mã')}
                  </button>
                </td>
              </tr>;
            })}
          </tbody>
        </table>
      </div>
    )}

    {(page > 1 || hasMore || total > pageSize) && <nav className="directory-pagination" aria-label={copyText('Phân trang danh bạ cư dân')}>
      <button type="button" className="button-secondary" disabled={page <= 1 || state.loading} onClick={() => setPage(value => Math.max(1, value - 1))}>{copyText('Trang trước')}</button>
      <span>{phrase('Trang {0} / {1} ({2} hồ sơ)', page, totalPages, total)}</span>
      <button type="button" className="button-secondary" disabled={!hasMore || state.loading} onClick={() => setPage(value => value + 1)}>{copyText('Trang sau')}</button>
    </nav>}
  </section>;
}
