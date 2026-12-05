import { codeLabel, message as copyText, phrase } from "../preferences/messages.js";
import React, { useState } from 'react';
import { PersonLookup } from './PersonLookup';
import { LocationLookup } from './LocationLookup';
import { Action, Badge, Field, Page, Records, State, money, usePortalCommand, usePortalData } from './PortalPanels';

const kinds = {
  INITIAL_OWNER: 'Ghi nhận chủ sở hữu ban đầu',
  LEASE: 'Lập hợp đồng thuê',
  LEASE_RENEW: 'Gia hạn hợp đồng',
  LEASE_AMEND: 'Lập phụ lục',
  LEASE_TERMINATE: 'Thanh lý hợp đồng',
  LIABILITY_CHANGE: 'Thay người chịu phí',
  UNIT_PROFILE: 'Điều chỉnh hồ sơ căn',
  UNIT_STATUS: 'Thay trạng thái căn',
  HANDOVER: 'Bàn giao căn',
  PERSON_MERGE: 'Hợp nhất người trùng',
};
const nodeActions = { ZONE: "Thêm phân khu", FLOOR: "Thêm tầng", COMMON_AREA: "Thêm khu vực chung", COMMERCIAL_SPACE: "Thêm mặt bằng thương mại" };
const operatingStatuses = ['ACTIVE', 'SUSPENDED', 'INACTIVE', 'HANDED_OVER', 'occupied', 'vacant', 'reserved'];
const today = () => new Date().toLocaleDateString('en-CA');
const blankPerson = {
  entity_type: 'INDIVIDUAL',
  full_name: '',
  phone: '',
  email: '',
  birth_date: '',
  identity_type: '',
  identity_number: '',
  nationality: '',
  residency_type: '',
  emergency_contact: '',
};

function PropertyDossierForm({ client, unitId, manager, residentLeases, onDone, isOwner, allowedKinds, unitOptions, initialPerson }) {
  const [kind, setKind] = useState(allowedKinds[0] || 'LEASE');
  const [selectedPeople, setSelectedPeople] = useState(() => (initialPerson ? { person_id: initialPerson } : {}));
  const [coOwners, setCoOwners] = useState([]);
  const [pendingCoOwner, setPendingCoOwner] = useState(null);
  const [pendingCoRatio, setPendingCoRatio] = useState('0.5000');
  const needsOriginal = ['LEASE_RENEW', 'LEASE_AMEND', 'LEASE_TERMINATE'].includes(kind);
  const needsTarget = ['LEASE', 'LEASE_RENEW', 'LEASE_AMEND', 'LIABILITY_CHANGE', 'PERSON_MERGE'].includes(kind);
  const leaseChoices = usePortalData(client, '/property/leases', { unit_id: unitId }, manager && needsOriginal);
  const leases = manager ? leaseChoices.data?.items || [] : residentLeases;
  const [form, setForm] = useState(() => ({
    valid_from: today(), valid_to: '', title: '', person_id: initialPerson?.id || '',
    target_person_id: '', lease_id: '', contract_reference: '', terms: '', evidence_reference: '',
    area_m2: '', net_area_m2: '', gross_area_m2: '', use_purpose: '', operating_status: '',
    ownership_ratio: '1.0000', open_billing_account: true, billing_account_number: '',
    reference: '', checklist: '', accepted_items: '', disputed_items: '', defects: '',
    followup_owner: '', handover_from: '', handover_to: '',
    electricity_meter_code: '', electricity_reading: '', water_meter_code: '', water_reading: '',
    keys_count: '', access_cards_count: '', source_person_id: '',
  }));
  const set = key => e => setForm(v => ({ ...v, [key]: e.target.value }));
  const command = usePortalCommand(client, onDone);
  const selectPerson = (key, person) => {
    setSelectedPeople(previous => ({ ...previous, [key]: person }));
    setForm(previous => ({ ...previous, [key]: person?.id || '' }));
  };
  const changeKind = event => {
    const next = event.target.value;
    setKind(next);
    setSelectedPeople(previous => ({ person_id: previous.person_id }));
    setCoOwners([]);
    setPendingCoOwner(null);
    setForm(previous => ({
      ...previous,
      target_person_id: '',
      source_person_id: '',
      lease_id: '',
      valid_to: next === 'INITIAL_OWNER' ? '' : previous.valid_to,
    }));
  };
  const addCoOwner = () => {
    if (!pendingCoOwner || pendingCoOwner.id === form.person_id) return;
    if (coOwners.some(item => item.person.id === pendingCoOwner.id)) return;
    const ratio = Number(pendingCoRatio);
    if (!Number.isFinite(ratio) || ratio <= 0 || ratio >= 1) return;
    setCoOwners(previous => [...previous, { person: pendingCoOwner, ownership_ratio: pendingCoRatio }]);
    setPendingCoOwner(null);
  };
  const personField = (key, label) => manager
    ? <PersonLookup key={key === 'person_id' ? key : kind + ':' + key} client={client} label={label}
      selected={selectedPeople[key]} onSelect={person => selectPerson(key, person)} unitOptions={unitOptions} />
    : <Field key={key} label={label} value={form[key]} onChange={set(key)} required placeholder={copyText('Mã hồ sơ cá nhân')} />;
  const missingPerson = manager && (!form.person_id || (needsTarget && !form.target_person_id) ||
    (kind === 'PERSON_MERGE' && !form.source_person_id));
  const totalInitialRatio = Number(form.ownership_ratio || 0) + coOwners.reduce((sum, item) => sum + Number(item.ownership_ratio || 0), 0);
  const invalidInitialRatio = kind === 'INITIAL_OWNER' && Math.abs(totalInitialRatio - 1) > 0.00001;
  const lines = value => value.split('\n').map(v => v.trim()).filter(Boolean);
  const hasDisputedItems = kind === 'HANDOVER' && lines(form.disputed_items).length > 0;
  const submit = async e => {
    e.preventDefault();
    if (missingPerson || invalidInitialRatio) return;
    let data = {};
    if (kind === 'INITIAL_OWNER') {
      data = {
        ownership_ratio: form.ownership_ratio,
        open_billing_account: Boolean(form.open_billing_account),
        evidence_reference: form.evidence_reference,
        ...(coOwners.length ? { co_owners: coOwners.map(item => ({ person_id: item.person.id, ownership_ratio: item.ownership_ratio })) } : {}),
        ...(form.billing_account_number.trim() ? { billing_account_number: form.billing_account_number.trim() } : {}),
        ...Object.fromEntries(['area_m2', 'net_area_m2', 'gross_area_m2', 'use_purpose', 'operating_status'].filter(k => form[k]).map(k => [k, form[k]])),
      };
    }
    if (['LEASE', 'LEASE_RENEW', 'LEASE_AMEND'].includes(kind)) data = { ...(form.target_person_id ? { target_person_id: form.target_person_id } : {}), ...(kind !== 'LEASE' ? { lease_id: form.lease_id } : {}), contract_reference: form.contract_reference, terms: { summary: form.terms } };
    if (kind === 'LEASE_TERMINATE') data = { lease_id: form.lease_id, evidence_reference: form.evidence_reference };
    if (kind === 'LIABILITY_CHANGE') data = { liable_person_id: form.target_person_id, evidence_reference: form.evidence_reference };
    if (['UNIT_PROFILE', 'UNIT_STATUS'].includes(kind)) data = { evidence_reference: form.evidence_reference, ...Object.fromEntries(['area_m2', 'net_area_m2', 'gross_area_m2', 'use_purpose', 'operating_status'].filter(k => form[k]).map(k => [k, form[k]])) };
    if (kind === 'HANDOVER') {
      data = {
        reference: form.reference,
        checklist: lines(form.checklist),
        accepted_items: lines(form.accepted_items),
        disputed_items: lines(form.disputed_items),
        defects: lines(form.defects),
        evidence_reference: form.evidence_reference,
        ...(form.followup_owner.trim() ? { followup_owner: form.followup_owner.trim() } : {}),
        ...(form.handover_from.trim() ? { handover_from: form.handover_from.trim() } : {}),
        ...(form.handover_to.trim() ? { handover_to: form.handover_to.trim() } : {}),
        ...(form.electricity_meter_code.trim() ? { electricity_meter_code: form.electricity_meter_code.trim() } : {}),
        ...(form.electricity_reading !== '' ? { electricity_reading: form.electricity_reading } : {}),
        ...(form.water_meter_code.trim() ? { water_meter_code: form.water_meter_code.trim() } : {}),
        ...(form.water_reading !== '' ? { water_reading: form.water_reading } : {}),
        ...(form.keys_count !== '' ? { keys_count: Number(form.keys_count) } : {}),
        ...(form.access_cards_count !== '' ? { access_cards_count: Number(form.access_cards_count) } : {}),
      };
    }
    if (kind === 'PERSON_MERGE') data = { source_person_id: form.source_person_id, target_person_id: form.target_person_id, evidence_reference: form.evidence_reference };
    await command.run('/dossiers', { unit_id: unitId, kind, title: form.title, valid_from: form.valid_from, valid_to: kind === 'INITIAL_OWNER' ? null : (form.valid_to || null), data, ...(manager ? { person_id: form.person_id } : {}) });
  };
  if (!manager && !isOwner) return null;
  return <form className="surface portal-form" onSubmit={submit}><h2>{copyText("Lập hồ sơ bất động sản")}</h2><State state={command} />{needsOriginal && <State state={leaseChoices} />}<div className="portal-grid"><Field label={copyText("Nghiệp vụ")}><select value={kind} onChange={changeKind}>{Object.entries(kinds).filter(([k]) => allowedKinds.includes(k)).map(([k, v]) => <option value={k} key={k}>{copyText(v)}</option>)}</select></Field><Field label={copyText("Tiêu đề")} value={form.title} onChange={set('title')} minLength={3} maxLength={200} required />{manager && personField('person_id', kind === 'INITIAL_OWNER' ? 'Chủ sở hữu chính ban đầu' : 'Người đứng hồ sơ / chủ sở hữu')}<Field label={copyText("Ngày hiệu lực")} type="date" value={form.valid_from} onChange={set('valid_from')} required />{kind !== 'INITIAL_OWNER' && <Field label={copyText("Ngày kết thúc (không tính ngày này)")} type="date" value={form.valid_to} onChange={set('valid_to')} required={['LEASE', 'LEASE_RENEW', 'LEASE_AMEND'].includes(kind)} />}
    {needsOriginal && <Field label={copyText("Hợp đồng gốc")}><select required value={form.lease_id} onChange={set('lease_id')}><option value="">{copyText("Chọn hợp đồng")}</option>{leases.map(l => <option key={l.id} value={l.id}>{l.reference} · {l.valid_from} → {l.valid_to} · {codeLabel(l.status)}</option>)}</select></Field>}
    {needsTarget && personField('target_person_id', kind === 'LIABILITY_CHANGE' ? 'Người chịu phí mới' : kind === 'PERSON_MERGE' ? 'Hồ sơ người giữ lại' : 'Người thuê')}
    {['LEASE', 'LEASE_RENEW', 'LEASE_AMEND'].includes(kind) && <><Field label={copyText("Mã hợp đồng / phụ lục")} required value={form.contract_reference} onChange={set('contract_reference')} /><Field label={copyText("Điều khoản")} value={form.terms} onChange={set('terms')} /></>}
    {!['LEASE', 'LEASE_RENEW', 'LEASE_AMEND'].includes(kind) && <Field label={copyText("Căn cứ / mã tài liệu")} minLength={kind === 'PERSON_MERGE' ? 10 : 3} required value={form.evidence_reference} onChange={set('evidence_reference')} />}
    {kind === 'INITIAL_OWNER' && <>
      <Field label={copyText("Tỷ lệ sở hữu chủ chính (1 = 100%)")} type="number" min="0.0001" max="1" step="0.0001" required value={form.ownership_ratio} onChange={set('ownership_ratio')} />
      {[['area_m2', 'Diện tích quản lý'], ['net_area_m2', 'Diện tích thông thủy'], ['gross_area_m2', 'Diện tích tim tường']].map(([k, label]) => <Field key={k} label={`${label} (m²)`} type="number" min="0.01" step="0.01" value={form[k]} onChange={set(k)} />)}
      <Field label={copyText("Mục đích sử dụng")} value={form.use_purpose} onChange={set('use_purpose')} />
      <Field label={copyText("Trạng thái vận hành")}><select value={form.operating_status} onChange={set('operating_status')}><option value="">{copyText("Giữ trạng thái")}</option>{operatingStatuses.map(v => <option key={v} value={v}>{codeLabel(v)}</option>)}</select></Field>
      <label className="portal-field"><span>{copyText("Tài khoản tính phí căn hộ")}</span><input type="checkbox" checked={form.open_billing_account} onChange={e => setForm(v => ({ ...v, open_billing_account: e.target.checked }))} /> {copyText("Tự động mở tài khoản tính phí khi phê duyệt")}</label>
      {form.open_billing_account && <Field label={copyText("Mã tài khoản tính phí (tùy chọn)")} value={form.billing_account_number} onChange={set('billing_account_number')} maxLength={80} placeholder="BA-T1-A101" />}
      <fieldset className="portal-form">
        <legend>{copyText("Đồng sở hữu (nếu có)")} · {Math.round(totalInitialRatio * 10000) / 100}%</legend>
        {coOwners.map(item => <div key={item.person.id} className="person-lookup-row">
          <span>{item.person.full_name} · {Math.round(Number(item.ownership_ratio) * 10000) / 100}%</span>
          <button type="button" className="button-secondary" onClick={() => setCoOwners(prev => prev.filter(x => x.person.id !== item.person.id))}>{copyText("Xóa")}</button>
        </div>)}
        <PersonLookup client={client} label="Thêm người đồng sở hữu" selected={pendingCoOwner} onSelect={setPendingCoOwner} unitOptions={unitOptions} />
        <Field label={copyText("Tỷ lệ đồng sở hữu")} type="number" min="0.0001" max="0.9999" step="0.0001" value={pendingCoRatio} onChange={e => setPendingCoRatio(e.target.value)} />
        <button type="button" className="button-secondary" disabled={!pendingCoOwner} onClick={addCoOwner}>{copyText("Thêm vào danh sách đồng sở hữu")}</button>
        {invalidInitialRatio && <p role="alert">{copyText("Tổng tỷ lệ sở hữu ban đầu phải đúng bằng 100% (1.0000).")}</p>}
      </fieldset>
    </>}
    {['UNIT_PROFILE', 'UNIT_STATUS'].includes(kind) && <>{kind === 'UNIT_PROFILE' && <>{[['area_m2', 'Diện tích quản lý'], ['net_area_m2', 'Diện tích thông thủy'], ['gross_area_m2', 'Diện tích tim tường']].map(([k, label]) => <Field key={k} label={`${label} (m²)`} type="number" min="0.01" step="0.01" value={form[k]} onChange={set(k)} />)}<Field label={copyText("Mục đích sử dụng")} value={form.use_purpose} onChange={set('use_purpose')} /></>}<Field label={copyText("Trạng thái vận hành")}><select value={form.operating_status} onChange={set('operating_status')}><option value="">{copyText("Giữ trạng thái")}</option>{operatingStatuses.map(v => <option key={v} value={v}>{codeLabel(v)}</option>)}</select></Field></>}
    {kind === 'PERSON_MERGE' && personField('source_person_id', 'Hồ sơ nghi trùng cần liên kết')}
    {kind === 'HANDOVER' && <>
      <Field label={copyText("Mã biên bản")} required value={form.reference} onChange={set('reference')} />
      <Field label={copyText("Bên bàn giao")} value={form.handover_from} onChange={set('handover_from')} maxLength={200} />
      <Field label={copyText("Bên nhận bàn giao")} value={form.handover_to} onChange={set('handover_to')} maxLength={200} />
      <Field label={copyText("Mã công tơ điện")} value={form.electricity_meter_code} onChange={set('electricity_meter_code')} maxLength={60} />
      <Field label={copyText("Chỉ số điện bàn giao (kWh)")} type="number" min="0" step="0.01" value={form.electricity_reading} onChange={set('electricity_reading')} />
      <Field label={copyText("Mã đồng hồ nước")} value={form.water_meter_code} onChange={set('water_meter_code')} maxLength={60} />
      <Field label={copyText("Chỉ số nước bàn giao (m³)")} type="number" min="0" step="0.01" value={form.water_reading} onChange={set('water_reading')} />
      <Field label={copyText("Số bộ chìa khóa")} type="number" min="0" max="100" step="1" value={form.keys_count} onChange={set('keys_count')} />
      <Field label={copyText("Số thẻ ra vào")} type="number" min="0" max="100" step="1" value={form.access_cards_count} onChange={set('access_cards_count')} />
      {[['checklist', 'Điều kiện bàn giao, mỗi dòng một mục', true], ['accepted_items', 'Các mục đã nghiệm thu, mỗi dòng một mục', !hasDisputedItems], ['disputed_items', 'Mục chưa nghiệm thu / còn bất đồng, mỗi dòng một mục', false], ['defects', 'Tồn tại / lỗi, mỗi dòng một mục', false]].map(([k, label, isRequired]) => <Field key={k} label={copyText(label)}><textarea value={form[k]} onChange={set(k)} required={isRequired} /></Field>)}
      <Field label={copyText("Đầu mối theo dõi tồn tại")} value={form.followup_owner} onChange={set('followup_owner')} maxLength={200} required={hasDisputedItems} />
    </>}
  </div><p>{copyText("Hợp đồng thuê được quản lý riêng. Đăng ký cư trú và thay người chịu phí cần hồ sơ tương ứng. Sau khi lập, mở mục Hồ sơ để tải minh chứng và theo dõi quyết định.")}</p><button type="submit" className="resident-primary" disabled={command.busy || !unitId || missingPerson || invalidInitialRatio}>{copyText("Lập hồ sơ")}</button></form>;
}

export function PropertyWorkflowPanel({ client, unitId, manager = false, profile, roles = [],
  unitOptions = [], buildings, initialLocation, onCatalogChange }) {
  const [person, setPerson] = useState(null);
  const [historyUnit, setHistoryUnit] = useState('');
  const [location, setLocation] = useState(initialLocation || null);
  const [action, setAction] = useState('');
  const selectedUnit = location?.unit_number ? location.id : '';
  const activeUnit = selectedUnit || historyUnit || unitId;
  const history = usePortalData(client, '/property/units/' + activeUnit + '/history', { person_id: person?.id },
    Boolean(activeUnit && (!manager || person)));
  const canManage = manager && roles.some(role => ['admin', 'director', 'cskh'].includes(role));
  const administrative = roles.some(role => ['admin', 'director'].includes(role));
  const finance = roles.some(role => ['admin', 'director', 'accountant'].includes(role));
  const allowedKinds = Object.keys(kinds).filter(kind => {
    if (!manager) return !['HANDOVER', 'PERSON_MERGE', 'INITIAL_OWNER'].includes(kind);
    if (kind === 'LIABILITY_CHANGE') return finance;
    if (kind === 'PERSON_MERGE') return administrative;
    return canManage;
  });
  const isOwner = profile?.relationships?.some(relationship => relationship.relationship_type === 'owner');
  const selectPerson = selected => {
    setPerson(selected);
    setHistoryUnit('');
    if (!selectedUnit && !unitId) setAction(previous => previous === 'dossier' ? '' : previous);
  };
  const selectLocation = selected => {
    setLocation(selected);
    if (selectedUnit || selected?.unit_number) {
      setHistoryUnit('');
      setAction(previous => previous === 'dossier' ? '' : previous);
    }
  };
  const locationUpdated = record => setLocation(previous =>
    previous && previous.id === record?.id ? { ...previous, ...record } : previous);
  const actions = [];
  if (activeUnit && allowedKinds.length > 0) actions.push(['dossier', 'Lập hồ sơ bất động sản']);
  if (canManage) {
    actions.push(['person', 'Thêm hồ sơ cá nhân'], ['node', 'Thêm khu vực'], ['unit', 'Thêm hồ sơ căn hộ']);
  }

  return <Page title="Hợp đồng & lịch sử căn" heading={manager ? 'h2' : 'h1'} className={manager ? 'property-workflow' : ''}
    description={manager ? 'Chọn hồ sơ cá nhân và căn hộ để xem hợp đồng, trách nhiệm phí và công nợ.' : 'Theo dõi hiệu lực hồ sơ và các lần thay đổi.'}
    onRefresh={history.data || history.error ? history.refresh : undefined}>
    {manager && <div className="property-lookups">
      <PersonLookup key={selectedUnit || unitId || 'site'} client={client} label="Tra cứu hồ sơ cá nhân"
        selected={person} onSelect={selectPerson} fixedUnitId={selectedUnit || unitId} unitOptions={unitOptions} />
      <LocationLookup client={client} label={canManage ? 'Tra cứu căn hộ và khu vực' : 'Tra cứu căn hộ'}
        buildings={buildings} allowAreas={canManage} selected={location} onSelect={selectLocation} />
    </div>}
    {location && <PropertyLocationDetails key={location.id} client={client} location={location} onUpdated={locationUpdated} />}
    {manager && person && !selectedUnit && !unitId && (person.units?.length
      ? <Field label="Căn hộ để xem lịch sử"><select value={historyUnit} onChange={event => {
        setHistoryUnit(event.target.value);
        setAction(previous => previous === 'dossier' ? '' : previous);
      }}>
        <option value="">{copyText('Chọn căn hộ')}</option>
        {person.units.map(unit => <option key={unit.id} value={unit.id}>{unit.building_name} · {unit.unit_number}</option>)}
      </select></Field>
      : <p>{copyText('Hồ sơ này chưa có căn hộ liên kết trong phạm vi tra cứu.')}</p>)}
    {manager && actions.length > 0 && <div className="property-actions" role="group" aria-label={copyText('Thao tác hồ sơ')}>
      {actions.map(([id, label]) => <button key={id} type="button" aria-expanded={action === id}
        className={action === id ? 'button-primary' : 'button-secondary'}
        onClick={() => setAction(previous => previous === id ? '' : id)}>{copyText(label)}</button>)}
    </div>}
    {activeUnit && allowedKinds.length > 0 && (!manager || action === 'dossier') &&
      <PropertyDossierForm key={`${activeUnit}:${person?.id || ''}`} client={client} unitId={activeUnit}
        manager={manager} isOwner={isOwner} allowedKinds={allowedKinds} unitOptions={unitOptions}
        initialPerson={person} residentLeases={history.data?.leases || []} onDone={history.refresh} />}
    {canManage && <PropertyCreateForms client={client} action={action} onDone={onCatalogChange}
      administrative={administrative} onSelectCreatedPerson={created => {
        setPerson(created);
        if (activeUnit) setAction('dossier');
      }} />}
    <State state={history} />
    {history.data && <PropertyHistory data={history.data} />}
  </Page>;
}

function PropertyHistory({ data }) {
  const sections = [['leases', 'Hợp đồng thuê'], ['liabilities', 'Trách nhiệm phí'],
    ['relationships', 'Quan hệ cư trú'], ['events', 'Lịch sử hồ sơ'], ['profiles', 'Thông tin căn theo hiệu lực']];
  return <div className="property-history">
    {sections.map(([key, title]) => <details className="surface portal-form" key={key} open={['leases', 'liabilities'].includes(key)}>
      <summary>{copyText(title)}</summary>
      <Records items={data[key]}>{row => <>
        <strong>{row.reference || row.reason || row.message || (row.relationship_type ? codeLabel(row.relationship_type) : row.person_id)}</strong>
        {row.status && <Badge status={row.status} />}
        <p>{row.valid_from || row.created_at}{row.valid_from && <> → {row.valid_to || copyText('Chưa kết thúc')}</>}</p>
        {row.area_m2 && <p>{phrase('Quản lý: {0} m² · Thông thủy: ', row.area_m2)}{row.net_area_m2 || copyText('Chưa xác minh')}
          {copyText(' · Tim tường: ')}{row.gross_area_m2 || copyText('Chưa xác minh')}</p>}
        {row.previous_id && <p>{phrase('Hợp đồng gốc: {0}', row.previous_id)}</p>}
        {row.terms?.summary && <p>{row.terms.summary}</p>}
      </>}</Records>
    </details>)}
    {data.invoices && <details className="surface portal-form" open>
      <summary>{copyText('Lịch sử công nợ')}</summary>
      <p>{copyText('Hiển thị hóa đơn có căn cứ người chịu phí đã lưu tại thời điểm phát hành.')}</p>
      <Records items={data.invoices} empty="Chưa có hóa đơn xác định cho hồ sơ và căn hộ này.">{invoice => <>
        <strong>{invoice.invoice_number}</strong> <Badge status={invoice.status} />
        <p>{phrase('Kỳ kế toán {0}', invoice.period)}</p>
        <p>{invoice.shared_responsibility ? copyText('Hóa đơn có nhiều người chịu phí. Chưa có số dư riêng cho hồ sơ này.')
          : phrase('Còn nợ {0}', money(invoice.outstanding_vnd))}</p>
      </>}</Records>
    </details>}
  </div>;
}

function BuildingField({ buildings, value, onChange }) {
  return <Field label="Tòa nhà"><select value={value} onChange={event => onChange(event.target.value)} required>
    <option value="">{copyText('Chọn tòa nhà')}</option>
    {buildings.map(building => <option key={building.id} value={building.id}>{building.name}</option>)}
  </select></Field>;
}

function PropertyLocationDetails({ client, location, onUpdated }) {
  const command = usePortalCommand(client, onUpdated);
  if (location.unit_number) return <section className="surface portal-detail">
    <h3>{copyText('Chi tiết căn hộ')}</h3>
    <dl className="portal-facts">
      <div><dt>{copyText('Mã hồ sơ căn hộ')}</dt><dd className="technical-value">{location.id}</dd></div>
      {location.status && <div><dt>{copyText('Trạng thái')}</dt><dd>{codeLabel(location.status)}</dd></div>}
      {location.area_m2 != null && <div><dt>{copyText('Diện tích')}</dt><dd>{location.area_m2} m²</dd></div>}
    </dl>
  </section>;

  return <section className="surface portal-detail">
    <h3>{copyText('Chi tiết khu vực')}</h3>
    <Badge status={location.status} />
    <State state={command} />
    {location.can_manage && <>
      <Action row={location} command={command} path={'/property/nodes/' + location.id + '/actions'}
        action={location.status === 'ACTIVE' ? 'DEACTIVATE' : 'ACTIVATE'}
        label={location.status === 'ACTIVE' ? 'Ngừng hiệu lực' : 'Kích hoạt'} />
      <details><summary>{copyText('Đổi tên khu vực')}</summary><NodeRename row={location} command={command} /></details>
    </>}
  </section>;
}

function PropertyCreateForms({ client, action, onDone, administrative, onSelectCreatedPerson }) {
  const needsBuildings = action === 'node' || action === 'unit';
  const buildingState = usePortalData(client, '/property/buildings', { include_units: false }, needsBuildings);
  const buildings = buildingState.data?.items || [];
  const command = usePortalCommand(client, onDone);
  const [person, setPerson] = useState(blankPerson);
  const [showIdNumber, setShowIdNumber] = useState(false);
  const [createdPerson, setCreatedPerson] = useState(null);
  const [node, setNode] = useState({ kind: 'FLOOR', building_id: '', code: '', name: '', floor_number: '1' });
  const [parentFloor, setParentFloor] = useState(null);
  const [unit, setUnit] = useState({ building_id: '', unit_number: '', area_m2: '' });
  const [unitFloor, setUnitFloor] = useState(null);
  const zone = node.kind === 'ZONE';
  const floor = node.kind === 'FLOOR';
  const selectedBuilding = buildings.find(building => building.id === node.building_id);
  const parentId = floor ? selectedBuilding?.zone_id : parentFloor?.id;
  const update = setter => key => event => setter(previous => ({ ...previous, [key]: event.target.value }));

  if (!needsBuildings && action !== 'person') return <State state={command} />;

  return <section className="surface portal-form">
    <State state={buildingState} />
    <State state={command} />
    {action === 'person' && <>
      <form aria-label={copyText('Thêm hồ sơ cá nhân')} onSubmit={async event => {
        event.preventDefault();
        const body = Object.fromEntries(Object.entries(person).map(([k, v]) => [k, typeof v === 'string' ? v.trim() : v]).filter(([, v]) => Boolean(v)));
        const created = await command.run('/property/persons', body);
        if (created) {
          setCreatedPerson(created);
          setPerson(blankPerson);
          setShowIdNumber(false);
        }
      }}>
        <div className="portal-grid">
          <Field label="Loại chủ thể"><select value={person.entity_type} onChange={update(setPerson)('entity_type')}>
            <option value="INDIVIDUAL">{codeLabel('INDIVIDUAL')}</option>
            <option value="ORGANIZATION">{codeLabel('ORGANIZATION')}</option>
          </select></Field>
          <Field label="Họ tên" value={person.full_name} minLength={3} maxLength={200} required onChange={update(setPerson)('full_name')} />
          <Field label="Số điện thoại" type="tel" value={person.phone} maxLength={30} required onChange={update(setPerson)('phone')} />
          <Field label="Địa chỉ thư điện tử (nếu có)" type="email" value={person.email} maxLength={254} onChange={update(setPerson)('email')} />
          <Field label="Ngày sinh" type="date" min="1900-01-01" value={person.birth_date} onChange={update(setPerson)('birth_date')} />
          <Field label="Loại giấy tờ định danh"><select value={person.identity_type} onChange={update(setPerson)('identity_type')}>
            <option value="">{copyText('Chọn loại giấy tờ (nếu có)')}</option>
            {['CCCD', 'PASSPORT', 'TAX_ID', 'BIRTH_CERT', 'OTHER'].map(item => <option key={item} value={item}>{codeLabel(item)}</option>)}
          </select></Field>
          <div className="portal-field">
            <Field label="Số giấy tờ định danh" type={showIdNumber ? 'text' : 'password'} value={person.identity_number} maxLength={30} autoComplete="off" onChange={update(setPerson)('identity_number')} />
            <button type="button" className="button-secondary" onClick={() => setShowIdNumber(prev => !prev)}>{copyText(showIdNumber ? 'Ẩn số giấy tờ' : 'Hiện số giấy tờ')}</button>
          </div>
          <Field label="Quốc tịch" value={person.nationality} maxLength={80} onChange={update(setPerson)('nationality')} />
          <Field label="Tình trạng cư trú"><select value={person.residency_type} onChange={update(setPerson)('residency_type')}>
            <option value="">{copyText('Chưa xác định')}</option>
            {['PERMANENT', 'TEMPORARY', 'UNSPECIFIED'].map(item => <option key={item} value={item}>{codeLabel(item)}</option>)}
          </select></Field>
          <Field label="Liên hệ khẩn cấp" value={person.emergency_contact} maxLength={200} onChange={update(setPerson)('emergency_contact')} />
        </div>
        <button className="button-primary" disabled={command.busy} aria-busy={command.busy}>{copyText('Thêm hồ sơ cá nhân')}</button>
      </form>
      {createdPerson && <div className="surface portal-detail" role="status">
        <h3>{copyText('Đã tạo hồ sơ cá nhân')}</h3>
        <dl className="portal-facts">
          <div><dt>{copyText('Họ tên')}</dt><dd>{createdPerson.full_name}</dd></div>
          <div><dt>{copyText('Mã hồ sơ cá nhân')}</dt><dd className="technical-value">{createdPerson.id}</dd></div>
          <div><dt>{copyText('Số điện thoại')}</dt><dd>{createdPerson.phone || createdPerson.phone_masked}</dd></div>
          {(createdPerson.email || createdPerson.email_masked) && <div><dt>{copyText('Email')}</dt><dd>{createdPerson.email || createdPerson.email_masked}</dd></div>}
          {createdPerson.identity_suffix && <div><dt>{copyText('Giấy tờ định danh')}</dt><dd>{codeLabel(createdPerson.identity_type || 'CCCD')} · ***{createdPerson.identity_suffix}</dd></div>}
        </dl>
        {createdPerson.duplicate_contact_count > 0 && <p role="alert">{phrase('Lưu ý: Hệ thống đang có {0} hồ sơ khác cùng số điện thoại hoặc email. Kiểm tra tránh trùng lặp nếu không phải thành viên dùng chung liên hệ.', createdPerson.duplicate_contact_count)}</p>}
        {onSelectCreatedPerson && <button type="button" className="button-secondary" onClick={() => onSelectCreatedPerson({ ...createdPerson, units: [] })}>{copyText('Chọn hồ sơ này để thao tác tiếp')}</button>}
      </div>}
    </>}
    {action === 'node' &&
      <form aria-label={copyText('Thêm khu vực')} onSubmit={event => {
        event.preventDefault();
        if (!zone && !parentId) return;
        command.run('/property/nodes', { kind: node.kind, building_id: zone ? null : node.building_id,
          parent_id: zone ? null : parentId, code: node.code, name: node.name,
          data: floor ? { floor_number: Number(node.floor_number) } : {} });
      }}>
        <div className="portal-grid">
          <Field label="Loại khu vực"><select value={node.kind} onChange={event => {
            setNode(previous => ({ ...previous, kind: event.target.value }));
            setParentFloor(null);
          }}>
            {[...(administrative ? ['ZONE'] : []), 'FLOOR', 'COMMON_AREA', 'COMMERCIAL_SPACE'].map(kind =>
              <option key={kind} value={kind}>{codeLabel(kind)}</option>)}
          </select></Field>
          {!zone && <BuildingField buildings={buildings} value={node.building_id} onChange={value => {
            setNode(previous => ({ ...previous, building_id: value }));
            setParentFloor(null);
          }} />}
          <Field label="Mã" value={node.code} required onChange={update(setNode)('code')} />
          <Field label="Tên" value={node.name} required onChange={update(setNode)('name')} />
          {floor && <Field label="Số tầng" type="number" value={node.floor_number} required onChange={update(setNode)('floor_number')} />}
          {node.building_id && !zone && !floor && <LocationLookup key={node.building_id} client={client}
            label="Tra cứu tầng cha" nodeKind="FLOOR" fixedBuildingId={node.building_id} selected={parentFloor} onSelect={setParentFloor} />}
        </div>
        {floor && selectedBuilding && !parentId && <p>{copyText('Cần gán phân khu cho tòa trước khi thêm tầng.')}</p>}
        <button className="button-primary" disabled={command.busy || (!zone && !parentId)}>{copyText(nodeActions[node.kind])}</button>
      </form>}
    {action === 'unit' &&
      <form aria-label={copyText('Thêm hồ sơ căn hộ')} onSubmit={event => {
        event.preventDefault();
        if (unitFloor) command.run('/property/units', { floor_node_id: unitFloor.id,
          unit_number: unit.unit_number, area_m2: Number(unit.area_m2) });
      }}>
        <div className="portal-grid">
          <BuildingField buildings={buildings} value={unit.building_id} onChange={value => {
            setUnit(previous => ({ ...previous, building_id: value }));
            setUnitFloor(null);
          }} />
          <Field label="Mã căn" value={unit.unit_number} required onChange={update(setUnit)('unit_number')} />
          <Field label="Diện tích quản lý (m²)" type="number" min="0.01" step="0.01" value={unit.area_m2} required onChange={update(setUnit)('area_m2')} />
          {unit.building_id && <LocationLookup key={unit.building_id} client={client}
            label="Tra cứu tầng của căn hộ" nodeKind="FLOOR" fixedBuildingId={unit.building_id} selected={unitFloor} onSelect={setUnitFloor} />}
        </div>
        <button className="button-primary" disabled={command.busy || !unitFloor}>{copyText('Thêm hồ sơ căn hộ')}</button>
      </form>}
  </section>;
}

function NodeRename({ row, command }) {
  const [name, setName] = useState(row.name);
  return <form className="portal-action-form" onSubmit={e => { e.preventDefault(); command.run(`/property/nodes/${row.id}/actions`, { action: 'RENAME', expected_version: row.version, reason: 'Đổi tên không gian', data: { name } }); }}><Field label={copyText("Tên khu vực mới")} minLength={2} maxLength={200} required value={name} onChange={e => setName(e.target.value)} /><button className="button-secondary" disabled={command.busy || name === row.name}>{copyText("Lưu tên, giữ nguyên mã")}</button></form>;
}
