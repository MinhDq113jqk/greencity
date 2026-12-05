import { messageLocale, codeLabel, errorMessage, message as copyText, phrase } from "../preferences/messages.js";
import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Download, FileSpreadsheet, RefreshCw, Upload } from 'lucide-react';
import './ImportRunsView.css';

const UNIT_IMPORT_FIELDS = [
  ['unit_number', 'Số căn', true],
  ['floor', 'Tầng', true],
  ['area_m2', 'Diện tích (m²)', true],
  ['status', 'Trạng thái', true],
];

const RESIDENT_IMPORT_FIELDS = [
  ['unit_number', 'Số căn', true],
  ['full_name', 'Họ và tên', true],
  ['relationship_type', 'Quan hệ (owner/tenant/family_member)', true],
  ['phone', 'Số điện thoại', true],
  ['email', 'Email (tùy chọn)', false],
  ['ownership_ratio', 'Tỷ lệ sở hữu (tùy chọn)', false],
  ['entity_type', 'Loại chủ thể (tùy chọn)', false],
  ['birth_date', 'Ngày sinh (tùy chọn)', false],
  ['identity_type', 'Loại giấy tờ (tùy chọn)', false],
  ['identity_number', 'Số giấy tờ định danh (tùy chọn)', false],
  ['nationality', 'Quốc tịch (tùy chọn)', false],
  ['residency_type', 'Tình trạng cư trú (tùy chọn)', false],
  ['emergency_contact', 'Liên hệ khẩn cấp (tùy chọn)', false],
  ['valid_from', 'Ngày hiệu lực (tùy chọn)', false],
  ['open_billing_account', 'Mở tài khoản phí (tùy chọn)', false],
];


function parseCsvHeader(line) {
  const values = [];
  let current = '';
  let quoted = false;
  for (let index = 0; index < line.length; index += 1) {
    const character = line[index];
    if (character === '"' && quoted && line[index + 1] === '"') {
      current += '"';
      index += 1;
    } else if (character === '"') quoted = !quoted;
    else if (character === ',' && !quoted) {
      values.push(current.trim());
      current = '';
    } else current += character;
  }
  if (quoted) throw new Error('Hàng tiêu đề CSV có dấu ngoặc kép chưa khép.');
  values.push(current.trim());
  const headers = values.map((value, index) => index === 0 ? value.replace(/^\uFEFF/, '') : value);
  if (!headers.length || headers.some(value => !value) || new Set(headers).size !== headers.length) {
    throw new Error('Hàng tiêu đề CSV phải có tên cột không rỗng và không trùng.');
  }
  return headers;
}

function saveDownload(file) {
  const href = URL.createObjectURL(file.blob);
  const link = document.createElement('a');
  link.href = href;
  link.download = file.filename;
  document.body.append(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(href);
}

const formatDate = value => value ? new Date(value).toLocaleString(messageLocale()) : '—';
const runStatusLabels = {
  UPLOADED: 'Đã tải lên', VALIDATING: 'Đang kiểm tra', PREVIEWED: 'Đã xem trước',
  APPLYING: 'Đang nhập', APPLIED: 'Đã nhập', FAILED: 'Thất bại',
};

export function ImportRunsView({ account, client }) {
  const [targetKind, setTargetKind] = useState('UNITS');
  const [buildingCode, setBuildingCode] = useState('');
  const [mode, setMode] = useState('PARTIAL');
  const [file, setFile] = useState(null);
  const [headers, setHeaders] = useState([]);
  const [mapping, setMapping] = useState({});
  const [run, setRun] = useState(null);
  const [lookupRunId, setLookupRunId] = useState('');
  const [rows, setRows] = useState({ items: [], page: 1, page_size: 100, total: 0 });
  const [busy, setBusy] = useState('');
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState('');
  const actionKeys = useRef(new Map());
  const fileRevision = useRef(0); const running = useRef(false); const mounted = useRef(true);
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; fileRevision.current += 1; }; }, []);
  const activeFields = targetKind === 'RESIDENTS' ? RESIDENT_IMPORT_FIELDS : UNIT_IMPORT_FIELDS;
  const requiredFields = activeFields.filter(([, , required]) => required);
  const nonEmptyMappings = Object.values(mapping).filter(value => typeof value === 'string' && value.length > 0);
  const mappingReady = requiredFields.every(([field]) => typeof mapping[field] === 'string' && mapping[field].length > 0)
    && new Set(nonEmptyMappings).size === nonEmptyMappings.length;

  const changeTargetKind = nextKind => {
    if (nextKind === targetKind || busy) return;
    setTargetKind(nextKind);
    setRun(null);
    setLookupRunId('');
    setRows({ items: [], page: 1, page_size: 100, total: 0 });
    actionKeys.current.clear();
    const nextFields = nextKind === 'RESIDENTS' ? RESIDENT_IMPORT_FIELDS : UNIT_IMPORT_FIELDS;
    setMapping(headers.length ? Object.fromEntries(nextFields.map(([field]) => [field, headers.includes(field) ? field : ''])) : {});
    setError(null);
    setNotice('');
  };

  const getActionKey = (action, payload = {}) => {
    const fingerprint = JSON.stringify(payload);
    if (actionKeys.current.get(action)?.fingerprint !== fingerprint) actionKeys.current.set(action, { fingerprint, key: globalThis.crypto.randomUUID() });
    return actionKeys.current.get(action).key;
  };

  const runAction = async (action, callback) => {
    if (running.current) return null;
    running.current = true;
    setBusy(action);
    setError(null);
    setNotice('');
    try {
      const result = await callback();
      if (!mounted.current) return null;
      actionKeys.current.delete(action);
      return result;
    } catch (caught) {
      if (mounted.current) setError(caught);
      return null;
    } finally {
      running.current = false; if (mounted.current) setBusy('');
    }
  };

  useEffect(() => {
    if (!run?.id) return undefined;
    const controller = new AbortController();
    client.listUnitCsvImportRows(run.id, { page: rows.page, page_size: rows.page_size, signal: controller.signal })
      .then(result => { if (!controller.signal.aborted) setRows(result); })
      .catch(caught => { if (!controller.signal.aborted && caught?.name !== 'AbortError') setError(caught); });
    return () => controller.abort();
  }, [client, run?.id, run?.version, rows.page, rows.page_size]);

  const onFileChange = async selected => {
    if (running.current) return;
    const revision = ++fileRevision.current;
    setFile(selected || null);
    setRun(null);
    setLookupRunId('');
    setRows({ items: [], page: 1, page_size: 100, total: 0 });
    actionKeys.current.clear();
    setMapping({});
    setHeaders([]);
    setError(null);
    setNotice('');
    if (!selected) return;
    try {
      const firstLine = (await selected.slice(0, 64 * 1024).text()).split(/\r?\n/, 1)[0];
      if (revision !== fileRevision.current) return;
      const parsed = parseCsvHeader(firstLine);
      setHeaders(parsed);
      setMapping(Object.fromEntries(activeFields.map(([field]) => [field, parsed.includes(field) ? field : ''])));
    } catch (caught) {
      if (revision === fileRevision.current) setError(caught);
    }
  };

  const downloadTemplate = async () => {
    const result = await runAction('template', () => client.downloadUnitImportTemplate({ targetKind }));
    if (result) saveDownload(result);
  };

  const exportUnits = async () => {
    const result = await runAction('export', () => client.exportUnitsCsv(buildingCode));
    if (result) saveDownload(result);
  };

  const upload = async () => {
    if (!file || !buildingCode.trim()) return;
    const result = await runAction('upload', () => client.uploadUnitCsvImport(file, {
      buildingCode, mode, targetKind, idempotencyKey: getActionKey('upload', { buildingCode, mode, targetKind, filename: file.name, size: file.size, lastModified: file.lastModified }),
    }));
    if (result) {
      setRun(result);
      setLookupRunId(result.id);
      setRows({ items: [], page: 1, page_size: 100, total: result.total_rows });
      setNotice(`Đã tạo phiên nhập ${result.id}.`);
    }
  };

  const preview = async () => {
    if (!run || !mappingReady) return;
    const cleanedMapping = Object.fromEntries(
      Object.entries(mapping).filter(([, value]) => typeof value === 'string' && value.trim().length > 0)
    );
    const result = await runAction(`preview:${run.id}`, () => client.previewUnitCsvImport(run.id, run.version, cleanedMapping, {
      idempotencyKey: getActionKey(`preview:${run.id}`, { version: run.version, mapping: cleanedMapping }),
    }));
    if (result) {
      setRun(result);
      setRows(previous => ({ ...previous, page: 1 }));
      setNotice('Đã kiểm tra dữ liệu. Xem các dòng lỗi/cảnh báo trước khi nhập.');
    }
  };

  const apply = async () => {
    if (!run) return;
    const result = await runAction(`apply:${run.id}`, () => client.applyUnitCsvImport(run.id, run.version, {
      idempotencyKey: getActionKey(`apply:${run.id}`, { version: run.version }),
    }));
    if (result) {
      setRun(result);
      setNotice(result.status === 'APPLIED' ? `Đã nhập ${result.applied_rows} dòng.` : 'Phiên nhập đã được máy chủ xử lý.');
    }
  };

  const downloadErrors = async () => {
    if (!run) return;
    const result = await runAction('errors', () => client.downloadUnitCsvImportErrors(run.id));
    if (result) saveDownload(result);
  };

  const openRun = async () => {
    if (!lookupRunId.trim()) return;
    const result = await runAction('load-run', () => client.getUnitCsvImport(lookupRunId.trim()));
    if (result) {
      if (result.target_kind) setTargetKind(result.target_kind);
      setRun(result);
      setLookupRunId(result.id);
      setRows({ items: [], page: 1, page_size: 100, total: result.total_rows });
      setNotice(`Đã tải lại trạng thái phiên ${result.id}.`);
    }
  };

  const pageCount = Math.max(1, Math.ceil(rows.total / rows.page_size));
  const progress = useMemo(() => [
    { key: 'upload', label: 'Tải CSV', done: Boolean(run) },
    { key: 'preview', label: 'Kiểm tra', done: ['PREVIEWED', 'APPLYING', 'APPLIED'].includes(run?.status) },
    { key: 'apply', label: 'Nhập dữ liệu', done: run?.status === 'APPLIED' },
  ], [run]);

  return <div className="desktop-page import-runs-page">
    <div className="page-heading">
      <div><p className="eyebrow">{phrase("Dữ liệu căn hộ · {0}", account.site)}</p><h1>{copyText("Nhập dữ liệu căn hộ")}</h1><p>{copyText("Tải CSV lên, xem kết quả kiểm tra rồi mới áp dụng vào database.")}</p></div>
      <button className="button-secondary" type="button" onClick={downloadTemplate} disabled={Boolean(busy)}><Download size={16} aria-hidden="true" />{copyText("Tải mẫu CSV")}</button>
    </div>

    <div className="import-progress" aria-label={copyText("Các bước nhập CSV")}>
      {progress.map((step, index) => <div className={`import-progress-step ${step.done ? 'is-done' : ''}`} key={step.key}>
        <span className="import-progress-number">{step.done ? '✓' : index + 1}</span><span>{copyText(step.label)}</span>
      </div>)}
    </div>

    <div className="import-layout">
      <section className="surface import-panel" aria-labelledby="import-upload-heading">
        <div className="import-panel-heading"><FileSpreadsheet size={21} aria-hidden="true" /><div><h2 id="import-upload-heading">{copyText("Chọn tòa nhà và tệp")}</h2><p>{copyText("Quyền với tòa nhà được máy chủ kiểm tra từ phiên đăng nhập.")}</p></div></div>
        <fieldset disabled={Boolean(busy)} className="import-mode">
          <legend>{copyText("Loại dữ liệu nhập")}</legend>
          <label><input type="radio" name="import-target-kind" value="UNITS" checked={targetKind === 'UNITS'} onChange={() => changeTargetKind('UNITS')} />{codeLabel('UNITS')}</label>
          <label><input type="radio" name="import-target-kind" value="RESIDENTS" checked={targetKind === 'RESIDENTS'} onChange={() => changeTargetKind('RESIDENTS')} />{codeLabel('RESIDENTS')}</label>
        </fieldset>
        <label className="field-label" htmlFor="import-building-code">{copyText("Mã tòa nhà")}</label>
        <input id="import-building-code" disabled={Boolean(busy)} className="import-input" value={buildingCode} onChange={event => setBuildingCode(event.target.value)} maxLength={50} autoComplete="off" />
        <p className="helper-text">{copyText("Nhập mã tòa trong site đang hoạt động. Không nhập tenant, site ID hoặc role.")}</p>
        <label className="field-label" htmlFor="unit-import-file">{copyText("Tệp CSV")}</label>
        <input id="unit-import-file" disabled={Boolean(busy)} className="import-input" type="file" accept=".csv,text/csv" onChange={event => onFileChange(event.target.files?.[0] || null)} />
        {file && <div className="import-file-summary"><strong>{file.name}</strong><span>{Math.ceil(file.size / 1024)} KB · {phrase("{0} cột", headers.length)}</span></div>}
        {headers.length > 0 && <div className="import-mapping">
          <div className="import-panel-heading"><div><h3>{copyText("Ánh xạ cột CSV")}</h3><p>{copyText("Mỗi cột nguồn chỉ dùng cho một trường.")}</p></div></div>
          {activeFields.map(([field, label, required]) => <label className="import-map-row" key={field}>
            <span>{copyText(label)}{required ? ' *' : ''}</span><select disabled={Boolean(busy)} className="import-input" aria-label={phrase("Cột CSV cho {0}", label)} value={mapping[field] || ''}
              onChange={event => setMapping(previous => ({ ...previous, [field]: event.target.value }))}>
              <option value="">{copyText(required ? "Chọn cột" : "Bỏ qua cột này")}</option>{headers.map(header => <option value={header} key={header}>{header}</option>)}
            </select>
          </label>)}
        </div>}
        <fieldset disabled={Boolean(busy)} className="import-mode">
          <legend>{copyText("Chính sách áp dụng")}</legend>
          <label><input type="radio" name="import-mode" value="PARTIAL" checked={mode === 'PARTIAL'} onChange={() => setMode('PARTIAL')} />{copyText("Nhập dòng hợp lệ")}</label>
          <label><input type="radio" name="import-mode" value="ALL_OR_NOTHING" checked={mode === 'ALL_OR_NOTHING'} onChange={() => setMode('ALL_OR_NOTHING')} />{copyText("Chỉ nhập khi toàn bộ tệp hợp lệ")}</label>
        </fieldset>
        <div className="import-actions">
          <button className="button-primary" type="button" onClick={upload} disabled={Boolean(busy) || !file || !buildingCode.trim()}><Upload size={16} aria-hidden="true" />{copyText("Tải CSV lên")}</button>
          {run?.status === 'UPLOADED' && <button className="button-secondary" type="button" onClick={preview} disabled={Boolean(busy) || !mappingReady || run.source_is_quarantined}><RefreshCw size={16} aria-hidden="true" />{copyText("Kiểm tra dữ liệu")}</button>}
          {run?.status === 'PREVIEWED' && <button className="button-primary" type="button" onClick={apply} disabled={Boolean(busy) || run.source_is_quarantined}>{copyText("Áp dụng vào database")}</button>}
        </div>
      </section>

      <section className="surface import-panel import-run-panel" aria-labelledby="import-run-heading" aria-busy={Boolean(busy)}>
        <div className="import-panel-heading"><div><h2 id="import-run-heading">{copyText("Kết quả phiên nhập")}</h2></div>{run && <span className={`import-status import-status-${run.status.toLowerCase()}`}>{copyText(runStatusLabels[run.status]) || codeLabel(run.status)}</span>}</div>
        <div className="import-run-lookup"><label className="field-label" htmlFor="import-run-id">{copyText("Mã phiên nhập để xem lại")}</label><div><input id="import-run-id" className="import-input" value={lookupRunId} onChange={event => setLookupRunId(event.target.value)} autoComplete="off" /><button className="button-secondary" type="button" onClick={openRun} disabled={Boolean(busy) || !lookupRunId.trim()}>{copyText("Mở phiên")}</button></div></div>
        {busy && <p className="import-inline-status" role="status">{busy === 'upload' ? copyText("Đang tải và lưu tệp…") : busy === 'preview' ? copyText("Đang kiểm tra các dòng…") : busy === 'apply' ? copyText("Đang áp dụng thay đổi…") : copyText("Đang tải tệp…")}</p>}
        {!run && !busy && <div className="import-empty"><FileSpreadsheet size={25} aria-hidden="true" /><p>{copyText("Chưa có phiên nhập. Tải CSV lên để bắt đầu.")}</p></div>}
        {run && <>
          <p className="import-run-id"><span>{copyText("Mã phiên")}</span><code>{run.id}</code></p>
          <dl className="import-run-summary">
            <div><dt>{copyText("Loại dữ liệu")}</dt><dd>{codeLabel(run.target_kind || 'UNITS')}</dd></div>
            <div><dt>{copyText("Chế độ")}</dt><dd>{run.mode === 'PARTIAL' ? copyText("Nhập dòng hợp lệ") : copyText("Tất cả hoặc không dòng nào")}</dd></div>
            <div><dt>{copyText("Tệp")}</dt><dd>{run.source_filename}</dd></div>
            <div><dt>{copyText("Dòng hợp lệ")}</dt><dd>{run.valid_rows}</dd></div>
            <div><dt>{copyText("Cảnh báo / lỗi")}</dt><dd>{run.warning_rows} / {run.error_rows}</dd></div>
            <div><dt>{copyText("Đã nhập")}</dt><dd>{run.applied_rows}</dd></div>
            <div><dt>{copyText("Cập nhật")}</dt><dd>{formatDate(run.applied_at || run.previewed_at || run.failed_at)}</dd></div>
          </dl>
          {run.source_is_quarantined && <p className="import-alert" role="alert">{copyText("Tệp bị cách ly; không thể xem trước hoặc áp dụng.")}</p>}
          {run.failure_code && <p className="import-alert" role="alert">{phrase("Phiên nhập lỗi ({0}). Hãy kiểm tra tệp và trạng thái từng dòng.", run.failure_code)}</p>}
          {run.error_file_available && <button className="button-secondary" type="button" onClick={downloadErrors} disabled={Boolean(busy)}><Download size={16} aria-hidden="true" />{copyText("Tải tệp dòng lỗi")}</button>}
        </>}
      </section>
    </div>

    {run && <section className="surface import-rows-panel" aria-labelledby="import-rows-heading">
      <div className="import-panel-heading"><div><h2 id="import-rows-heading">{copyText("Dòng dữ liệu")}</h2><p>{phrase("{0} dòng · trang {1} / {2}", rows.total, rows.page, pageCount)}</p></div></div>
      {rows.items.length === 0 ? <p className="import-empty">{copyText("Chưa có kết quả dòng để hiển thị. Hãy chạy bước kiểm tra.")}</p> : <div className="table-scroll" role="region" aria-label={copyText("Kết quả từng dòng CSV")} tabIndex={0}>
        <table className="import-rows-table"><thead><tr><th scope="col">{copyText("Dòng")}</th><th scope="col">{copyText("Trạng thái")}</th><th scope="col">{copyText("Mã lỗi")}</th><th scope="col">{copyText("Chi tiết")}</th></tr></thead><tbody>
          {rows.items.map(row => <tr key={row.row_number}><td>{row.row_number}</td><td><span className={`import-row-status import-row-${row.status.toLowerCase()}`}>{codeLabel(row.status)}</span></td>
            <td>{row.issues.map(issue => issue.code).join(', ') || '—'}</td><td>{row.issues.map((issue, index) => <p key={`${issue.code}-${index}`}>{issue.column ? `${issue.column}: ` : ''}{copyText(issue.message)}</p>)}</td></tr>)}
        </tbody></table>
      </div>}
      {pageCount > 1 && <div className="import-pagination"><button className="button-secondary" disabled={rows.page <= 1 || Boolean(busy)} onClick={() => setRows(previous => ({ ...previous, page: previous.page - 1 }))}>{copyText("Trang trước")}</button><span>{copyText("Trang ")}{rows.page} / {pageCount}</span><button className="button-secondary" disabled={rows.page >= pageCount || Boolean(busy)} onClick={() => setRows(previous => ({ ...previous, page: previous.page + 1 }))}>Trang sau</button></div>}
    </section>}

    {notice && <p className="import-notice" role="status">{copyText(notice)}</p>}
    {error && <div className="import-alert" role="alert"><strong>{copyText("Không hoàn tất được thao tác.")}</strong><span>{errorMessage(error)}</span>{error.correlationId && <small>{phrase("Mã đối chiếu: {0}", error.correlationId)}</small>}<button className="button-text" onClick={() => setError(null)}>{copyText("Đóng")}</button></div>}
    <section className="surface import-export-panel" aria-label={copyText("Xuất danh sách căn hộ")}>
      <div><h2>{copyText("Xuất danh sách căn hộ")}</h2><p>{copyText("Tệp chỉ gồm số căn, tầng, diện tích và trạng thái trong tòa nhà được cấp quyền.")}</p></div>
      <button className="button-secondary" type="button" onClick={exportUnits} disabled={Boolean(busy) || !buildingCode.trim()}><Download size={16} aria-hidden="true" />{copyText("Xuất CSV tòa nhà này")}</button>
    </section>
  </div>;
}
