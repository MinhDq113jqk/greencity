import React, { useEffect, useId, useRef, useState } from 'react';
import { codeLabel, message as copyText, phrase } from '../preferences/messages.js';
import { Field, State } from './PortalPanels';

function LocationSummary({ row, id }) {
  return <div id={id} className="person-summary">
    <strong>{row.unit_number || [row.code, row.name].join(' · ')}</strong>
    <small>{[row.building_name, row.floor == null ? '' : phrase('Tầng {0}', row.floor), row.kind && codeLabel(row.kind)]
      .filter(Boolean).join(' · ')}</small>
  </div>;
}

export function LocationResults({ result, onSelect }) {
  const prefix = useId();
  return <div className="person-lookup-results">
    <p role="status">{result.items.length ? phrase('Đang hiển thị {0} kết quả.', result.items.length)
      : copyText('Không tìm thấy căn hộ hoặc khu vực theo thông tin đã nhập.')}</p>
    {result.has_more && <p>{copyText('Còn kết quả phù hợp. Hãy thêm mã tòa nhà hoặc dùng mã chính xác hơn.')}</p>}
    {result.items.map(row => <div key={row.id} className="person-lookup-row">
      <LocationSummary row={row} id={prefix + row.id} />
      <button type="button" className="button-secondary" aria-describedby={prefix + row.id}
        onClick={() => onSelect(row)}>{copyText(row.unit_number ? 'Chọn căn hộ' : 'Chọn khu vực')}</button>
    </div>)}
  </div>;
}

export function LocationLookup({ client, label, selected, onSelect, buildings, fixedBuildingId, nodeKind, allowAreas = true }) {
  const [category, setCategory] = useState(nodeKind ? 'node' : 'unit');
  const [buildingId, setBuildingId] = useState('');
  const [value, setValue] = useState('');
  const [prefixSearch, setPrefixSearch] = useState(false);
  const [result, setResult] = useState(null);
  const [state, setState] = useState({});
  const pending = useRef(null);
  useEffect(() => () => pending.current?.abort(), [client]);

  const reset = () => {
    pending.current?.abort();
    setResult(null);
    setState({});
  };
  const search = async () => {
    const query = value.trim();
    if (!query || state.loading) return;
    reset();
    const controller = new AbortController();
    pending.current = controller;
    setState({ loading: true });
    try {
      const building_id = fixedBuildingId || buildingId || undefined;
      const data = category === 'unit'
        ? await client.lookupUnits({
          code: query,
          building_id,
          ...(prefixSearch ? { prefix: true, page_size: 15 } : {}),
        }, { signal: controller.signal })
        : await client.portalGet('/property/nodes/search', {
          value: query, building_id, kind: nodeKind, active_only: nodeKind ? true : undefined,
        }, { signal: controller.signal });
      if (controller.signal.aborted) return;
      if (!Array.isArray(data?.items)) throw new Error('Không đọc được kết quả tra cứu.');
      setResult(data);
      setState({});
    } catch (error) {
      if (!controller.signal.aborted) setState({ error });
    }
  };
  const inputLabel = category === 'unit' ? 'Mã căn hộ' : 'Mã hoặc tên khu vực';

  return <fieldset className="person-lookup">
    <legend>{copyText(label)}</legend>
    {selected ? <div className="person-lookup-row">
      <LocationSummary row={selected} />
      <button type="button" className="button-secondary" onClick={() => { onSelect(null); setValue(''); reset(); }}>
        {copyText('Đổi kết quả đã chọn')}
      </button>
    </div> : <>
      <div className="person-lookup-fields">
        {allowAreas && !nodeKind && <Field label="Tìm theo"><select value={category} onChange={event => {
          setCategory(event.target.value);
          setValue('');
          reset();
        }}>
          <option value="unit">{copyText('Căn hộ')}</option>
          <option value="node">{copyText('Khu vực')}</option>
        </select></Field>}
        {!fixedBuildingId && buildings && <Field label="Tòa nhà"><select value={buildingId} onChange={event => {
          setBuildingId(event.target.value);
          reset();
        }}>
          <option value="">{copyText('Tất cả tòa trong phạm vi')}</option>
          {buildings.map(building => <option key={building.id} value={building.id}>{building.name}</option>)}
        </select></Field>}
        <Field label={inputLabel}>
          <input type="search" autoComplete="off" maxLength={category === 'unit' ? 50 : 200} value={value}
            onChange={event => { setValue(event.target.value); reset(); }}
            onKeyDown={event => { if (event.key === 'Enter' && !event.nativeEvent.isComposing) { event.preventDefault(); search(); } }} />
        </Field>
        <button type="button" className="button-secondary" disabled={!value.trim() || state.loading} onClick={search}>{copyText('Tra cứu')}</button>
      </div>
      {category === 'unit' && <label className="portal-help"><input type="checkbox" checked={prefixSearch} onChange={event => { setPrefixSearch(event.target.checked); reset(); }} /> {copyText('Tìm theo tiền tố mã căn (ví dụ: A-12)')}</label>}
      <State state={state} />
      {result && <LocationResults result={result} onSelect={row => { reset(); onSelect(row); }} />}
    </>}
  </fieldset>;
}
