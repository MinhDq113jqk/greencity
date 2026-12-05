import React, { useEffect, useId, useRef, useState } from 'react';
import { codeLabel, message as copyText, phrase } from '../preferences/messages.js';
import { Field, State } from './PortalPanels';

const identifiers = {
  code: 'Mã hồ sơ cá nhân',
  identity: 'Số giấy tờ định danh',
  phone: 'Số điện thoại',
  email: 'Địa chỉ thư điện tử',
  name: 'Họ tên',
};
const identityOptions = ['CCCD', 'PASSPORT', 'TAX_ID', 'BIRTH_CERT', 'OTHER'];

function PersonSummary({ person, id }) {
  const contacts = [person.phone_masked, person.email_masked].filter(Boolean);
  const meta = [
    person.entity_type === 'ORGANIZATION' ? codeLabel('ORGANIZATION') : null,
    person.identity_suffix ? `${codeLabel(person.identity_type || 'CCCD')} ***${person.identity_suffix}` : null,
    person.residency_type ? codeLabel(person.residency_type) : null,
  ].filter(Boolean);
  const units = person.units || [];
  return <div className="person-summary" id={id}>
    <strong>{person.full_name}</strong>
    <small>{copyText('Mã hồ sơ cá nhân')} · {person.id}</small>
    {meta.length > 0 && <small>{meta.join(' · ')}</small>}
    {units.length > 0 && <small>{units.map(unit => [unit.building_name, unit.unit_number].join(' · ')).join(', ')}</small>}
    {contacts.length > 0 && <small>{contacts.join(' · ')}</small>}
  </div>;
}

export function PersonLookup({ client, label, selected, onSelect, fixedUnitId, unitOptions = [] }) {
  const [method, setMethod] = useState('code');
  const [identityType, setIdentityType] = useState('CCCD');
  const [showIdentity, setShowIdentity] = useState(false);
  const [value, setValue] = useState('');
  const [unitId, setUnitId] = useState('');
  const [refine, setRefine] = useState(false);
  const [result, setResult] = useState(null);
  const [status, setStatus] = useState({});
  const resultPrefix = useId();
  const pending = useRef(null);
  const input = useRef(null);
  const selection = useRef(null);
  const scope = fixedUnitId || unitId || undefined;

  useEffect(() => () => pending.current?.abort(), [client]);
  useEffect(() => { if (selected) selection.current?.focus(); }, [selected]);

  const clearResult = () => {
    pending.current?.abort();
    setResult(null);
    setStatus({});
  };

  const search = async () => {
    const identifier = value.trim();
    if (!identifier || (method === 'name' && (!scope || identifier.length < 3))) return;
    clearResult();
    const controller = new AbortController();
    pending.current = controller;
    setStatus({ loading: true });
    try {
      const payload = {
        method,
        value: identifier,
        unit_id: scope,
        ...(method === 'identity' ? { identity_type: identityType } : {}),
      };
      const response = await client.lookupPerson(payload, { signal: controller.signal });
      if (controller.signal.aborted) return;
      setResult(response);
      setRefine(previous => previous || response.has_more);
      setStatus({});
    } catch (error) {
      if (!controller.signal.aborted) setStatus({ error });
    }
  };

  const changePerson = () => {
    onSelect(null);
    setValue('');
    clearResult();
    requestAnimationFrame(() => input.current?.focus());
  };

  return <fieldset className="person-lookup">
    <legend>{copyText(label)}</legend>
    {selected ? <div className="person-lookup-row">
      <PersonSummary person={selected} />
      <button ref={selection} type="button" className="button-secondary" onClick={changePerson}>{copyText('Đổi hồ sơ')}</button>
    </div> : <>
      <div className="person-lookup-fields">
        <Field label="Tìm theo">
          <select value={method} onChange={event => {
            setMethod(event.target.value);
            setValue('');
            setUnitId('');
            setRefine(false);
            setShowIdentity(false);
            clearResult();
          }}>
            {Object.entries(identifiers).map(([key, name]) => <option key={key} value={key}>{copyText(name)}</option>)}
          </select>
        </Field>
        {method === 'identity' && <Field label="Loại giấy tờ">
          <select value={identityType} onChange={event => { setIdentityType(event.target.value); clearResult(); }}>
            {identityOptions.map(opt => <option key={opt} value={opt}>{codeLabel(opt)}</option>)}
          </select>
        </Field>}
        <Field label={identifiers[method]}>
          <input ref={input} type={method === 'identity' ? (showIdentity ? 'text' : 'password') : 'search'} value={value} maxLength={254} autoComplete="off"
            inputMode={method === 'phone' ? 'tel' : method === 'email' ? 'email' : (method === 'identity' && identityType === 'CCCD') ? 'numeric' : 'text'}
            onChange={event => { setValue(event.target.value); clearResult(); }}
            onKeyDown={event => { if (event.key === 'Enter' && !event.nativeEvent.isComposing) { event.preventDefault(); search(); } }} />
        </Field>
        {method === 'identity' && <button type="button" className="button-secondary" onClick={() => setShowIdentity(prev => !prev)}>{copyText(showIdentity ? 'Ẩn số giấy tờ' : 'Hiện số giấy tờ')}</button>}
        {!fixedUnitId && (method === 'name' || refine) && <Field label="Tòa nhà và căn hộ">
          <select value={unitId} onChange={event => { setUnitId(event.target.value); clearResult(); }}>
            <option value="">{copyText('Chọn căn hộ')}</option>
            {unitOptions.map(unit => <option key={unit.id} value={unit.id}>{unit.building_name} · {unit.unit_number}</option>)}
          </select>
        </Field>}
        <button type="button" className="button-secondary"
          disabled={status.loading || !value.trim() || (method === 'name' && (!scope || value.trim().length < 3))}
          onClick={search}>{copyText('Tra cứu')}</button>
      </div>
      {method === 'name' && !scope && <p>{copyText('Chọn căn hộ và nhập họ tên đầy đủ để tra cứu.')}</p>}
      <State state={status} />
      {result && <div className="person-lookup-results">
        <p role="status">{result.items.length
          ? phrase('Tìm thấy {0} hồ sơ phù hợp.', result.items.length)
          : copyText('Không tìm thấy hồ sơ phù hợp tại khu đô thị đang chọn. Kiểm tra định danh và khu đô thị rồi thử lại.')}</p>
        {result.has_more && <p>{copyText('Còn kết quả phù hợp. Chọn căn hộ hoặc dùng mã hồ sơ để tìm chính xác hơn.')}</p>}
        {result.items.map(person => <div className="person-lookup-row" key={person.id}>
          <PersonSummary person={person} id={resultPrefix + person.id} />
          <button type="button" className="button-secondary" aria-describedby={resultPrefix + person.id}
            onClick={() => { clearResult(); onSelect(person); }}>
            {copyText('Chọn hồ sơ')}
          </button>
        </div>)}
      </div>}
    </>}
  </fieldset>;
}
