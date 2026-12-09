import React, { useEffect, useRef, useState } from 'react';
import { errorMessage, message as copyText, phrase } from '../preferences/messages.js';
import { Field } from './PortalPanels';
import { CameraCaptureButton } from './CameraCaptureButton';

const IMAGE_TYPES = ['image/jpeg', 'image/png'];
const MAX_IMAGE_BYTES = 5 * 1024 * 1024;
const WARNINGS = {
  READING_DATE: 'Kiểm tra ngày ghi theo thời điểm bắt đầu sử dụng và ngày ghi gần nhất của công tơ.',
  PREVIOUS_UNVERIFIED: 'Chỉ số gần nhất chưa được xác minh. Hoàn tất xác minh trước khi ghi kỳ tiếp theo.',
  BELOW_REFERENCE: 'Chỉ số thấp hơn mốc đối chiếu. Kiểm tra lại ảnh, công tơ đã chọn và hồ sơ thay công tơ hoặc hiệu chỉnh.',
  CONSUMPTION_LIMIT: 'Sản lượng tính từ chỉ số này vượt giới hạn lưu. Kiểm tra lại số và đơn vị đo.',
  UNIT_MISMATCH: 'Đơn vị đo trên ảnh không khớp với công tơ đã chọn. Kiểm tra lại ảnh và công tơ.',
  SERIAL_MISMATCH: 'Số sê-ri trên ảnh không khớp với hồ sơ công tơ đã chọn.',
  DECIMAL_UNCERTAIN: 'Ảnh công tơ nước chưa xác định rõ phần thập phân. Hãy kiểm tra mặt số rồi chụp lại hoặc nhập tay.',
};
const MEASUREMENT_UNITS = { M3: 'm³', KWH: 'kWh' };

export function MeterPhotoPanel({ client, meterId, buildingId, unitId, meterVersion, readOn, disabled, onDiscard, onApply }) {
  const [file, setFile] = useState(null);
  const [preview, setPreview] = useState('');
  const [reading, setReading] = useState(false);
  const [result, setResult] = useState(null);
  const [error, setError] = useState('');
  const [applied, setApplied] = useState(false);
  const pending = useRef(null);

  useEffect(() => () => pending.current?.abort(), [client]);
  useEffect(() => {
    if (!file) {
      setPreview('');
      return undefined;
    }
    const url = URL.createObjectURL(file);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);

  const applyImageFile = (next, inputElement = null) => {
    pending.current?.abort();
    pending.current = null;
    setReading(false);
    onDiscard();
    setResult(null);
    setApplied(false);
    setError('');
    if (next && (!IMAGE_TYPES.includes(next.type) || !next.size || next.size > MAX_IMAGE_BYTES)) {
      if (inputElement) inputElement.value = '';
      setFile(null);
      setError(copyText('Chọn ảnh công tơ JPEG hoặc PNG tối đa 5 MB.'));
      return;
    }
    setFile(next);
  };

  const selectImage = event => applyImageFile(event.target.files?.[0] ?? null, event.target);

  const read = async () => {
    if (disabled || pending.current || !file) return;
    const controller = new AbortController();
    pending.current = controller;
    setReading(true);
    setResult(null);
    setError('');
    setApplied(false);
    try {
      const next = await client.readMeterPhoto({ meterId, buildingId, unitId, meterVersion, readOn, file, signal: controller.signal });
      if (!controller.signal.aborted) setResult(next);
    } catch (failure) {
      if (!controller.signal.aborted) setError(errorMessage(failure));
    } finally {
      if (pending.current === controller) {
        pending.current = null;
        setReading(false);
      }
    }
  };

  const expectedUnit = result?.commodity === 'WATER' ? 'm³' : 'kWh';
  const observedUnit = MEASUREMENT_UNITS[result?.observed_unit];
  return <fieldset className="portal-detail meter-photo-panel">
    <legend>{copyText('Đọc chỉ số công tơ từ ảnh')}</legend>
    {meterId && readOn ? <>
      <Field label={copyText('Ảnh mặt công tơ')}>
        <div className="field-upload-controls">
          <input type="file" accept="image/jpeg,image/png" disabled={disabled} onChange={selectImage} />
          <CameraCaptureButton disabled={disabled} onCapture={next => applyImageFile(next)} />
        </div>
      </Field>
      {preview && <img className="meter-photo-preview" src={preview} alt={copyText('Ảnh mặt công tơ đã chọn')} />}
      <div className="portal-actions">
        <button type="button" className="button-secondary" disabled={disabled || reading || !file} onClick={read}>
          {copyText('Đọc ảnh công tơ')}
        </button>
        {reading && <span role="status">{copyText('Đang đọc chỉ số…')}</span>}
      </div>
      {error && <p role="alert">{error}</p>}
      {result && <div aria-live="polite">
        <p>{phrase('Công tơ đã chọn {0} · Số sê-ri trong hồ sơ {1}', result.meter_code, result.serial)}</p>
        {result.observed_serial && <p>{phrase('Số sê-ri đọc từ ảnh {0}', result.observed_serial)}</p>}
        <dl className="portal-grid">
          {result.value !== null && <div><dt>{copyText('Chỉ số đọc từ ảnh')}</dt><dd>{result.value}{observedUnit && ` ${observedUnit}`}</dd></div>}
          <div>
            <dt>{result.previous_read_on
              ? phrase('Chỉ số gần nhất · {0}', result.previous_read_on)
              : copyText('Chỉ số ban đầu của công tơ')}</dt>
            <dd>{result.reference_value} {expectedUnit}</dd>
          </div>
        </dl>
        {result.status === 'UNREADABLE' && <p>{copyText('Chưa đọc rõ chỉ số. Hãy chụp lại thẳng mặt công tơ, giảm lóa hoặc nhập bằng tay.')}</p>}
        {result.status === 'SUGGESTION' && (!observedUnit || !result.observed_serial) &&
          <p>{copyText('Hãy đối chiếu đơn vị đo và số sê-ri trên ảnh trước khi dùng gợi ý.')}</p>}
        {result.warnings.length > 0 && <ul>{result.warnings.map(warning =>
          <li key={warning}>{copyText(WARNINGS[warning] || 'Cần kiểm tra lại chỉ số trước khi ghi nhận.')}</li>)}</ul>}
        {result.status === 'SUGGESTION' && <button type="button" className="button-secondary" disabled={disabled || applied}
          onClick={() => { onApply(result.value); setApplied(true); }}>
          {copyText('Điền chỉ số vào biểu mẫu')}
        </button>}
        {applied && <p role="status">{copyText('Đã điền chỉ số. Vui lòng đối chiếu ảnh và kiểm tra biểu mẫu trước khi lưu.')}</p>}
      </div>}
    </> : <p>{copyText('Chọn công tơ và ngày ghi chỉ số để đọc ảnh.')}</p>}
  </fieldset>;
}
