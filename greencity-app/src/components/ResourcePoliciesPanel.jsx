import React, { useState } from 'react';
import { message as copyText, phrase } from '../preferences/messages.js';
import { Action, Badge, Field, Page, Records, State, money, usePortalCommand, usePortalData } from './PortalPanels';

const weekdays = [[1, 'Thứ hai'], [2, 'Thứ ba'], [3, 'Thứ tư'], [4, 'Thứ năm'], [5, 'Thứ sáu'], [6, 'Thứ bảy'], [7, 'Chủ nhật']];
function FacilityOpeningHours({ form, setForm }) {
  const configured = !!form.policy.opening_weekdays;
  const setTime = key => e => setForm(v => ({ ...v, policy: { ...v.policy, [key]: e.target.value } }));
  return <fieldset><legend>{copyText("Ngày và giờ mở cửa (GMT+7)")}</legend><label><input type="checkbox" checked={configured} onChange={e => setForm(v => { const policy = { ...v.policy }; if (e.target.checked) { policy.opening_weekdays = []; policy.opens_at = ''; policy.closes_at = ''; } else { delete policy.opening_weekdays; delete policy.opens_at; delete policy.closes_at; } return { ...v, policy }; })} />{copyText(" Công bố lịch mở cửa")}</label>{configured && <><Field label={copyText("Ngày mở cửa")}><select multiple required value={form.policy.opening_weekdays.map(String)} onChange={e => setForm(v => ({ ...v, policy: { ...v.policy, opening_weekdays: Array.from(e.target.selectedOptions, o => Number(o.value)) } }))}>{weekdays.map(([id, label]) => <option key={id} value={id}>{copyText(label)}</option>)}</select></Field><Field label={copyText("Giờ mở cửa")} type="time" required value={form.policy.opens_at} onChange={setTime('opens_at')} /><Field label={copyText("Giờ đóng cửa")} type="time" required min={form.policy.opens_at} value={form.policy.closes_at} onChange={setTime('closes_at')} /><p>{copyText("Lịch trong cùng ngày; giờ bắt đầu đặt phải khớp khung tính từ giờ mở cửa.")}</p></>}</fieldset>;
}

function ResourceForm({ client, buildingId, row, onDone }) {
  const [form, setForm] = useState(row || { kind: 'PARKING', name: '', description: '', capacity: 1, fee_vnd: 0, deposit_vnd: 0, policy: {} });
  const command = usePortalCommand(client, onDone); const set = key => e => setForm(v => ({ ...v, [key]: e.target.type === 'number' ? Number(e.target.value) : e.target.value }));
  const policy = key => e => setForm(v => ({ ...v, policy: { ...v.policy, [key]: e.target.type === 'checkbox' ? e.target.checked : Number(e.target.value) } }));
  const fields = form.kind === 'PARKING' ? [['quota_per_unit', 'Quota xe / căn hộ', 1], ['offer_minutes', 'Thời hạn nhận suất (phút)', 1], ['credential_days', 'Hạn thẻ (ngày)', 1]] : form.kind === 'FACILITY' ? [['slot_minutes', 'Độ dài khung (phút)', 1], ['max_duration_minutes', 'Thời lượng tối đa (phút)', 1], ['cancel_before_minutes', 'Hạn hủy trước giờ đặt (phút)', 0], ['cancel_fee_vnd', 'Phí hủy muộn (VND)', 0], ['no_show_fee_vnd', 'Phí không đến (VND)', 0], ['quota_per_unit', 'Quota lượt đặt / căn', 1], ['quota_window_days', 'Cửa sổ hạn mức (ngày)', 1]] : [];
  return <form className="surface portal-form" onSubmit={async e => { e.preventDefault(); const data = { name: form.name, description: form.description, capacity: form.capacity, fee_vnd: form.fee_vnd, deposit_vnd: form.deposit_vnd, policy: form.kind === 'SERVICE' ? { recurring: !!form.policy.recurring, rounding_unit_vnd: form.policy.rounding_unit_vnd || 1 } : form.policy }; await command.run(row ? `/resources/${row.id}/actions` : '/resources', row ? { action: 'UPDATE', expected_version: row.version, reason: 'Cập nhật chính sách công bố.', data } : { ...data, kind: form.kind, building_id: buildingId }); }}><h2>{row ? copyText("Cập nhật chính sách") : copyText("Thêm tài nguyên")}</h2><State state={command} /><div className="portal-grid">{!row && <Field label={copyText("Loại")}><select value={form.kind} onChange={e => setForm(v => ({ ...v, kind: e.target.value, policy: {} }))}><option value="PARKING">{copyText("Bãi xe")}</option><option value="FACILITY">{copyText("Tiện ích")}</option><option value="SERVICE">{copyText("Dịch vụ")}</option></select></Field>}<Field label={copyText("Tên")} value={form.name} onChange={set('name')} minLength={3} maxLength={200} required /><Field label={copyText("Mô tả")} value={form.description} onChange={set('description')} maxLength={4000} /><Field label={copyText("Sức chứa")} type="number" min="1" max="100000" value={form.capacity} onChange={set('capacity')} required /><Field label={copyText("Phí (VND)")} type="number" min="0" max="9999999999" value={form.fee_vnd} onChange={set('fee_vnd')} required /><Field label={copyText("Cọc (VND)")} type="number" min="0" max="9999999999" value={form.deposit_vnd} onChange={set('deposit_vnd')} required />{fields.map(([key, label, min]) => <Field key={key} label={copyText(label)} type="number" min={min} max="9999999999" value={form.policy[key] ?? ''} onChange={policy(key)} required />)}{form.kind === 'FACILITY' && <FacilityOpeningHours form={form} setForm={setForm} />}{form.kind === 'SERVICE' && <label><input type="checkbox" checked={!!form.policy.recurring} onChange={policy('recurring')} />{copyText(" Thu phí định kỳ")}</label>}{['PARKING', 'SERVICE'].includes(form.kind) && <Field label={copyText("Đơn vị làm tròn (VND)")} type="number" min="1" max="9999999999" value={form.policy.rounding_unit_vnd || 1} onChange={policy('rounding_unit_vnd')} required />}{form.kind === 'PARKING' && <label><input type="checkbox" checked={form.policy.charge_when_paused ?? true} onChange={policy('charge_when_paused')} />{copyText(" Giữ thu phí khi tạm dừng và giữ suất đỗ")}</label>}</div><button className="resident-primary" disabled={command.busy || !buildingId}>{copyText("Lưu chính sách")}</button></form>;
}

function ClosurePanel({ client, resource, onDone }) {
  const state = usePortalData(client, `/resources/${resource.id}/closures`);
  const command = usePortalCommand(client, () => { state.refresh(); onDone(); });
  const [form, setForm] = useState({ starts_at: '', ends_at: '', reason: '' });
  return <div className="portal-detail"><h3>{copyText("Lịch đóng tiện ích")}</h3><State state={state} /><State state={command} /><form className="portal-action-form" onSubmit={async e => { e.preventDefault(); await command.run(`/resources/${resource.id}/closures`, { ...form, starts_at: new Date(form.starts_at).toISOString(), ends_at: new Date(form.ends_at).toISOString(), expected_version: resource.version }); }}><p>{copyText("Hệ thống hủy các lượt chưa sử dụng trùng lịch và lập đề nghị điều chỉnh cho phí đã xuất hóa đơn. Lượt đang sử dụng cần BQL xử lý.")}</p><div className="portal-grid"><Field label={copyText("Đóng từ")} type="datetime-local" value={form.starts_at} onChange={e => setForm(v => ({ ...v, starts_at: e.target.value }))} required /><Field label={copyText("Mở lại từ")} type="datetime-local" value={form.ends_at} onChange={e => setForm(v => ({ ...v, ends_at: e.target.value }))} required /><Field label={copyText("Lý do công bố")} minLength={3} maxLength={4000} value={form.reason} onChange={e => setForm(v => ({ ...v, reason: e.target.value }))} required /></div><button className="resident-primary" disabled={command.busy}>{copyText("Công bố lịch đóng và xử lý lượt đặt")}</button></form><Records items={state.data?.items}>{r => <><p>{r.reason} · {r.starts_at} → {r.ends_at}</p><Badge status={r.status} />{r.status === 'SCHEDULED' && <Action row={r} action="CANCEL" label={copyText("Hủy lịch đóng")} command={command} path={`/closures/${r.id}/actions`} />}</>}</Records></div>;
}

export function ResourcePoliciesPanel({ client, buildingId, readOnly = false, withinFinance = false, onChange }) {
  const state = usePortalData(client, '/resources', { building_id: buildingId });
  const refresh = () => { state.refresh(); onChange?.(); };
  const command = usePortalCommand(client, refresh);
  const [edit, setEdit] = useState('');
  const resources = state.data?.items?.filter(row => !buildingId || row.building_id === buildingId);
  const ResourceHeading = withinFinance ? 'h3' : 'h2';

  return <Page heading={withinFinance ? 'h2' : 'h1'}
    title={withinFinance ? 'Phí gửi xe, tiện ích và dịch vụ' : 'Chính sách dịch vụ cư dân'}
    description="Mức phí, sức chứa và điều kiện sử dụng theo tòa nhà." onRefresh={refresh}>
    <State state={state} />
    <State state={command} />
    {!readOnly && (buildingId
      ? <ResourceForm key={buildingId} client={client} buildingId={buildingId} onDone={refresh} />
      : <p>{copyText('Chọn tòa nhà để thêm chính sách.')}</p>)}
    {!state.loading && !state.error && <Records items={resources}>{row => <>
      <div className="portal-record-head"><ResourceHeading>{row.name}</ResourceHeading><Badge status={row.status} /></div>
      <p>{phrase('{0} · Sức chứa {1} · Phí ', row.description, row.capacity)}{money(row.fee_vnd)}{copyText(' · Cọc ')}{money(row.deposit_vnd)}</p>
      {!readOnly && <>
        <div className="portal-actions">
          <Action row={row} command={command} path={`/resources/${row.id}/actions`}
            action={row.status === 'OPEN' ? 'CLOSE' : 'OPEN'}
            label={row.status === 'OPEN' ? 'Ngừng nhận đăng ký mới' : 'Mở nhận đăng ký'} />
          <button type="button" className="button-secondary" aria-expanded={edit === row.id}
            onClick={() => setEdit(edit === row.id ? '' : row.id)}>{copyText('Sửa chính sách')}</button>
        </div>
        {row.kind === 'FACILITY' && <ClosurePanel key={`${row.id}:${row.version}`} client={client} resource={row} onDone={state.refresh} />}
        {edit === row.id && <ResourceForm key={`${row.id}:${row.version}`} client={client} buildingId={row.building_id} row={row}
          onDone={() => { setEdit(''); refresh(); }} />}
      </>}
    </>}</Records>}
  </Page>;
}
