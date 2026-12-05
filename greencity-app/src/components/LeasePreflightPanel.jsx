import React, { useEffect, useId, useRef, useState } from 'react';
import { errorMessage, message as copyText, phrase } from '../preferences/messages.js';

const fields = { valid_from: 'Ngày bắt đầu thuê', valid_to: 'Ngày kết thúc thuê' };
const statuses = { MATCH: 'Khớp', MISMATCH: 'Không khớp', MISSING: 'Thiếu thông tin', UNREADABLE: 'Không đọc được' };
const reasons = {
  IMAGE_UNREADABLE: 'Ảnh quá nhỏ, mờ hoặc không mở được. Hãy xem tệp gốc hoặc chọn ảnh rõ hơn.',
  DOCUMENT_NOT_CONFIRMED: 'Chưa xác định được đây là trang hợp đồng thuê.',
  INVALID_DATES: 'Thứ tự ngày đọc được chưa hợp lệ. Hãy đối chiếu với ảnh hợp đồng.',
};

export function LeasePreflightPanel({ client, dossierId, dossierVersion }) {
  const headingId = useId();
  const [options, setOptions] = useState(null);
  const [optionsError, setOptionsError] = useState(null);
  const [retry, setRetry] = useState(0);
  const [selected, setSelected] = useState('');
  const [check, setCheck] = useState({});
  const pending = useRef(null);

  useEffect(() => {
    const controller = new AbortController();
    setOptions(null);
    setOptionsError(null);
    client.getLeaseCheckOptions(dossierId, { signal: controller.signal }).then(data => {
      if (!controller.signal.aborted) setOptions(data);
    }).catch(error => {
      if (!controller.signal.aborted) setOptionsError(error);
    });
    return () => {
      controller.abort();
      pending.current?.abort();
      pending.current = null;
    };
  }, [client, dossierId, retry]);

  if (!options?.enabled && !optionsError && !retry) return null;
  if (options?.enabled === false) return null;
  const documents = options?.documents || [];
  const documentId = documents.some(document => document.id === selected)
    ? selected : documents.length === 1 ? documents[0].id : '';

  const run = async () => {
    if (!documentId || pending.current) return;
    const controller = new AbortController();
    pending.current = controller;
    setCheck({ loading: true });
    try {
      const result = await client.checkLeaseDocument(dossierId, documentId, dossierVersion, { signal: controller.signal });
      if (!controller.signal.aborted) setCheck({ result });
    } catch (error) {
      if (!controller.signal.aborted) setCheck({ error });
    } finally {
      if (pending.current === controller) pending.current = null;
    }
  };

  return <section className="surface portal-detail" aria-labelledby={headingId}>
    <h3 id={headingId}>{copyText('Đối chiếu thời hạn hợp đồng thuê')}</h3>
    {optionsError ? <div className="portal-error" role="alert">
      <p>{errorMessage(optionsError)}</p>
      <button type="button" onClick={() => setRetry(value => value + 1)}>{copyText('Thử lại')}</button>
    </div> : !options ? <p role="status">{copyText('Đang tải…')}</p> : <>
      <p className="portal-help">{copyText('Chọn ảnh JPEG hoặc PNG của trang ghi thời hạn thuê. Tệp PDF tiếp tục được kiểm tra thủ công.')}</p>
      {documents.length ? <div className="portal-actions">
        <label className="portal-field">{copyText('Ảnh hợp đồng')}
          <select aria-label={copyText('Ảnh hợp đồng')} value={documentId} onChange={event => {
            pending.current?.abort();
            pending.current = null;
            setSelected(event.target.value);
            setCheck({});
          }}>
            <option value="">{copyText('Chọn ảnh hợp đồng')}</option>
            {documents.map(document => <option key={document.id} value={document.id}>
              {phrase('{0} · phiên bản {1}', document.title, document.content_version)}
            </option>)}
          </select>
        </label>
        <button className="button-primary" type="button" onClick={run} disabled={!documentId || check.loading}>
          {copyText('Kiểm tra ảnh hợp đồng')}
        </button>
      </div> : <p>{copyText('Chưa có ảnh hợp đồng đủ điều kiện để kiểm tra.')}</p>}
      {check.loading && <p role="status">{copyText('Đang đọc ảnh hợp đồng…')}</p>}
      {check.error && <div className="portal-error" role="alert">
        <p>{errorMessage(check.error)}</p>
        {check.error.correlationId && <small>{phrase('Mã hỗ trợ: {0}', check.error.correlationId)}</small>}
      </div>}
      {check.result && <div aria-live="polite">
        {check.result.reason && <p>{copyText(reasons[check.result.reason])}</p>}
        <div className="table-wrapper"><table className="data-table">
          <thead><tr><th scope="col">{copyText('Mốc thời hạn')}</th><th scope="col">{copyText('Ngày đã khai')}</th>
            <th scope="col">{copyText('Ngày đọc từ ảnh')}</th><th scope="col">{copyText('Kết quả đối chiếu')}</th></tr></thead>
          <tbody>{check.result.checks.map(item => <tr key={item.field}>
            <th scope="row">{copyText(fields[item.field])}</th><td>{item.declared || '—'}</td>
            <td>{item.observed || '—'}</td><td>{copyText(statuses[item.status])}</td>
          </tr>)}</tbody>
        </table></div>
        <p className="portal-help">{copyText('Hãy đối chiếu với tệp gốc trước khi quyết định xử lý hồ sơ.')}</p>
      </div>}
    </>}
  </section>;
}
