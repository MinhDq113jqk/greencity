import React, { useEffect, useId, useRef, useState } from 'react';
import { message as copyText, phrase } from '../preferences/messages.js';
import { CameraCaptureButton } from './CameraCaptureButton';

const MAX_BYTES = 5 * 1024 * 1024;
const IMAGE_TYPES = ['image/jpeg', 'image/png'];
const MATCH_REASONS = {
  UNIT_CODE: 'Khớp số căn hộ',
  PHONE: 'Khớp số điện thoại',
  PHONE_SUFFIX: 'Khớp bốn số cuối điện thoại',
  NAME: 'Tên người nhận tương đồng',
};

export function ParcelLabelPanel({ client, buildingId, disabled, onBuildingChange, onFileChange, onApply }) {
  const uploadId = useId();
  const [options, setOptions] = useState(null);
  const [file, setFile] = useState(null);
  const [preview, setPreview] = useState('');
  const [loading, setLoading] = useState(false);
  const [readResult, setReadResult] = useState(null);
  const [error, setError] = useState('');
  const [applied, setApplied] = useState(false);
  const pending = useRef(null);
  const building = options?.buildings.find(item => item.id === buildingId);
  const result = readResult && readResult.buildingId === building?.id && readResult.file === file ? readResult.data : null;

  useEffect(() => {
    const controller = new AbortController();
    client.getParcelLabelOptions({ signal: controller.signal }).then(next => {
      if (!controller.signal.aborted) setOptions(next);
    }).catch(() => {
      // Manual intake remains available without the optional service.
    });
    return () => controller.abort();
  }, [client]);

  useEffect(() => {
    pending.current?.abort();
    pending.current = null;
    setLoading(false);
    setReadResult(null);
    setApplied(false);
    setError('');
    return () => pending.current?.abort();
  }, [buildingId, client, file]);

  useEffect(() => {
    if (!file || !IMAGE_TYPES.includes(file.type) || !file.size || file.size > MAX_BYTES) {
      setPreview('');
      return undefined;
    }
    const url = URL.createObjectURL(file);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);

  const read = async () => {
    if (disabled || pending.current || !building || !file) return;
    if (!IMAGE_TYPES.includes(file.type) || !file.size || file.size > MAX_BYTES) {
      setError('Chọn ảnh JPEG hoặc PNG tối đa 5 MB.');
      return;
    }
    const controller = new AbortController();
    pending.current = controller;
    setLoading(true);
    setError('');
    setReadResult(null);
    setApplied(false);
    try {
      const labelResult = await client.extractParcelLabel(building.id, file, { signal: controller.signal });
      if (!controller.signal.aborted) setReadResult({ buildingId: building.id, file, data: labelResult });
    } catch (failure) {
      if (!controller.signal.aborted && failure?.name !== 'AbortError') {
        setError(failure?.message || 'Tạm thời chưa đọc được tem. Bạn vẫn có thể nhập thông tin bưu phẩm bằng tay.');
      }
    } finally {
      if (pending.current === controller) {
        pending.current = null;
        setLoading(false);
      }
    }
  };

  if (!options?.enabled || !options.buildings.length) return null;
  const useSuggestion = candidate => {
    onApply(building.id, result.label, candidate);
    setApplied(true);
  };
  const labelFields = result ? [
    ['Hãng vận chuyển', result.label.carrier_name], ['Mã vận đơn', result.label.carrier_reference],
    ['Tên người nhận', result.label.recipient_name],
    [result.label.phone_digits?.length === 4 ? 'Bốn số cuối điện thoại' : 'Số điện thoại', result.label.phone_digits],
    ['Số căn hộ trên tem', result.label.unit_hint],
  ].filter(([, value]) => value) : [];
  const canFillDraft = result && (result.label.carrier_reference || result.label.recipient_name || result.label.phone_digits?.length > 4);

  return <fieldset className="parcel-label-panel">
    <legend>{copyText('Đọc tem bưu phẩm từ ảnh')}</legend>
    <div className="parcel-form-grid">
      <label>{copyText('Tòa nhà để đối chiếu')}
        <select value={building?.id || ''} disabled={disabled} onChange={event => onBuildingChange(event.target.value)}>
          <option value="">{copyText('Chọn tòa nhà')}</option>
          {options.buildings.map(item => <option key={item.id} value={item.id}>{item.code} · {item.name}</option>)}
        </select>
      </label>
      <div className="parcel-label-upload">
        <label htmlFor={uploadId}>{copyText('Ảnh tem bưu phẩm')}</label>
        <div className="field-upload-controls">
          <input id={uploadId} type="file" accept="image/jpeg,image/png" disabled={disabled}
            onChange={event => {
              const nextFile = event.target.files?.[0] ?? null;
              if (nextFile === file) return;
              onFileChange();
              setFile(nextFile);
            }} />
          <CameraCaptureButton
            disabled={disabled}
            onCapture={nextFile => {
              if (!nextFile || nextFile === file) return;
              onFileChange();
              setFile(nextFile);
            }}
          />
        </div>
      </div>
    </div>
    {preview && <img className="parcel-label-preview" src={preview} alt={copyText('Ảnh tem bưu phẩm đã chọn')} />}
    <button type="button" className="button-secondary" onClick={read} disabled={disabled || loading || !building || !file}>
      {copyText(loading ? 'Đang đọc tem…' : 'Đọc tem')}
    </button>
    {error && <p role="alert">{copyText(error)}</p>}
    {result && <>
      {labelFields.length ? <dl className="parcel-detail-facts">{labelFields.map(([title, value]) =>
        <div key={title}><dt>{copyText(title)}</dt><dd>{value}</dd></div>)}</dl>
        : <p>{copyText('Chưa đọc được thông tin rõ ràng trên tem.')}</p>}
      {result.candidates.length > 0 ? <ul className="parcel-label-candidates">{result.candidates.map(candidate =>
        <li key={`${candidate.unit_id}:${candidate.recipient_person_id || ''}`}>
          <span>{candidate.unit_number}{candidate.recipient_name && ` · ${candidate.recipient_name}`}</span>
          <small>{candidate.reasons.map(reason => copyText(MATCH_REASONS[reason])).join(' · ')}</small>
          <button type="button" className="button-secondary" disabled={disabled}
            onClick={() => useSuggestion(candidate)}>{phrase('Dùng căn hộ {0}', candidate.unit_number)}</button>
        </li>)}</ul> : <p>{copyText('Chưa tìm được căn hộ phù hợp trong tòa nhà đã chọn.')}</p>}
      {canFillDraft && <button type="button" className="button-text" disabled={disabled}
        onClick={() => useSuggestion(null)}>{copyText('Điền thông tin đọc được vào ô trống')}</button>}
      {applied && <p role="status">{copyText('Đã điền vào bản nháp. Kiểm tra lại trước khi lưu bưu phẩm.')}</p>}
    </>}
  </fieldset>;
}
