import { message as copyText, phrase } from "../preferences/messages.js";
import React, { useEffect, useState } from 'react';
import { Field, State } from './PortalPanels';

export function FeeVersionDrafts({ client, policies, onDone, selection }) {
  const [policyId, setPolicyId] = useState('');
  const [draftId, setDraftId] = useState('');
  const [form, setForm] = useState({ effective_from: '', basis: 'UNIT_AREA_M2', area_field: 'area_m2', unit_rate_vnd: '', rounding_unit_vnd: 1, commodity: 'WATER', uom: 'm3' });
  const [state, setState] = useState({}); const [intent, setIntent] = useState(null);
  useEffect(() => {
    if (!selection) return;
    const version = selection.draft || selection.latest;
    setPolicyId(selection.policyId);
    setDraftId(selection.draft?.id || '');
    setIntent(null);
    setState({});
    if (version) setForm({
      effective_from: selection.draft?.effective_from || '', basis: version.basis, area_field: version.area_field || 'area_m2',
      unit_rate_vnd: version.unit_rate_vnd, rounding_unit_vnd: version.rounding_unit_vnd,
      commodity: version.tariff?.commodity || 'WATER', uom: version.tariff?.uom || 'm3',
    });
  }, [selection]);
  const set = key => e => { setIntent(null); setForm(v => ({ ...v, [key]: e.target.value })); };
  return <section className="surface portal-form"><h2>{copyText("Phiên bản biểu phí tiếp theo")}</h2><p>{copyText("Sau khi lưu, xem tác động và trình công bố biểu phí bên dưới.")}</p><State state={state} /><form onSubmit={async e => {
    e.preventDefault(); setState({ loading: true });
    const key = intent || globalThis.crypto.randomUUID(); setIntent(key);
    try { const values = { ...form, unit_rate_vnd: Number(form.unit_rate_vnd), rounding_unit_vnd: Number(form.rounding_unit_vnd) }; const draft = policies.find(p => p.id === policyId)?.versions.find(v => v.id === draftId); if (draft) await client.editBillingFeePolicyVersion(policyId, draftId, { ...values, expected_version: draft.version }, { idempotencyKey: key }); else await client.createBillingFeePolicyVersion(policyId, values, { idempotencyKey: key }); setState({ notice: 'Đã lưu phiên bản nháp.' }); setIntent(null); onDone(); }
    catch (error) { setState({ error }); }
  }}><fieldset disabled={state.loading}><div className="portal-grid"><Field label={copyText("Chính sách phí")}><select required value={policyId} onChange={e => { setPolicyId(e.target.value); setDraftId(''); setIntent(null); }}><option value="">{copyText("Chọn chính sách")}</option>{policies.map(p => <option key={p.id} value={p.id}>{p.code} · {p.name}</option>)}</select></Field><Field label={copyText("Tạo mới / sửa nháp")}><select value={draftId} onChange={e => { const id = e.target.value; setDraftId(id); setIntent(null); const d = policies.find(p => p.id === policyId)?.versions.find(v => v.id === id); if (d) setForm({ effective_from: d.effective_from, basis: d.basis, area_field: d.area_field, unit_rate_vnd: d.unit_rate_vnd, rounding_unit_vnd: d.rounding_unit_vnd, commodity: d.tariff?.commodity || 'WATER', uom: d.tariff?.uom || 'm3' }); }}><option value="">{copyText("Phiên bản mới")}</option>{policies.find(p => p.id === policyId)?.versions.filter(v => !v.published_at).map(v => <option key={v.id} value={v.id}>{phrase("Sửa nháp v{0}", v.version_number)}</option>)}</select></Field><Field label={copyText("Hiệu lực từ")} type="date" required value={form.effective_from} onChange={set('effective_from')} /><Field label={copyText("Cách tính")}><select value={form.basis} onChange={set('basis')}><option value="UNIT_AREA_M2">{copyText("Diện tích")}</option><option value="FIXED_UNIT">{copyText("Cố định mỗi căn")}</option><option value="SERVICE_UNIT">{copyText("Sản lượng")}</option></select></Field>{form.basis === 'UNIT_AREA_M2' && <Field label={copyText("Loại diện tích")}><select value={form.area_field} onChange={set('area_field')}><option value="area_m2">{copyText("Quản lý")}</option><option value="net_area_m2">{copyText("Thông thủy")}</option><option value="gross_area_m2">{copyText("Tim tường")}</option></select></Field>}{form.basis === 'SERVICE_UNIT' && <><Field label={copyText("Loại đo")}><select value={form.commodity} onChange={event => { const commodity = event.target.value; setForm(previous => ({ ...previous, commodity, uom: commodity === 'WATER' ? 'm3' : 'kWh' })); }}><option value="WATER">{copyText("Nước")}</option><option value="ELECTRICITY">{copyText("Điện")}</option></select></Field><Field label={copyText("Đơn vị đo")} required maxLength={30} value={form.uom} onChange={set('uom')} /></>}<Field label={copyText("Đơn giá (VND)")} type="number" required min="0" step="1" value={form.unit_rate_vnd} onChange={set('unit_rate_vnd')} /><Field label={copyText("Làm tròn (VND)")} type="number" required min="1" step="1" value={form.rounding_unit_vnd} onChange={set('rounding_unit_vnd')} /></div></fieldset><button className="resident-primary" disabled={state.loading}>{copyText("Lưu phiên bản nháp")}</button></form></section>;
}
