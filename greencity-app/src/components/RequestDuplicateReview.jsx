import React, { useEffect, useState } from 'react';
import { codeLabel, errorMessage, message as copyText, messageLocale, phrase } from '../preferences/messages.js';

const reasons = {
  SIMILAR_DESCRIPTION: 'Mô tả sự cố tương tự',
  SAME_UNIT: 'Cùng căn hộ',
  SAME_REPORTED_AREA: 'Cùng vị trí được phản ánh',
};

export function RequestDuplicateReview({ client, request, canChange, busy, onSave, onReload, onCloseDuplicate }) {
  const [suggestions, setSuggestions] = useState(null);
  const [error, setError] = useState(null);
  const [refresh, setRefresh] = useState(0);
  const [choice, setChoice] = useState(null);
  const [reason, setReason] = useState('');
  const [closeResult, setCloseResult] = useState('');
  const linked = request.link_type === 'DUPLICATE';
  const canSuggest = canChange && request.linked_request_id == null;
  const rootClosed = request.linked_request_status === 'CLOSED';
  const canClose = linked && canChange && rootClosed && Number.isInteger(request.linked_request_version) && onCloseDuplicate;

  useEffect(() => {
    if (!canSuggest) return undefined;
    const controller = new AbortController();
    client.listDuplicateRequestSuggestions(request.id, { signal: controller.signal })
      .then(result => { if (!controller.signal.aborted) setSuggestions(result); })
      .catch(failure => { if (!controller.signal.aborted) setError(failure); });
    return () => controller.abort();
  }, [client, request.id, request.version, canSuggest, refresh]);

  const choose = candidate => {
    setChoice({ candidate });
    setReason(candidate ? phrase('Cùng sự cố với phản ánh {0}.', candidate.code) : '');
  };
  const submit = async event => {
    event.preventDefault();
    if (busy || !choice || reason.trim().length < 3) return;
    const target = choice.candidate;
    const saved = await onSave({
      linked_request_id: target?.id ?? null,
      expected_linked_version: target?.version,
      expected_version: request.version,
      reason: reason.trim(),
    });
    if (saved === false && target) {
      setChoice(null);
      setSuggestions(null);
      setRefresh(value => value + 1);
    }
  };
  const stale = suggestions && suggestions.request_version !== request.version;
  const formatDate = new Intl.DateTimeFormat(messageLocale(), {
    dateStyle: 'short', timeStyle: 'short', timeZone: 'Asia/Ho_Chi_Minh',
  });

  if (!linked && !canSuggest) return null;
  return <section className="workflow-section" aria-label={copyText('Phản ánh có thể trùng')}>
    <h3>{copyText(linked ? 'Phản ánh trùng đã liên kết' : 'Phản ánh có thể trùng')}</h3>
    {linked ? <>
      <p>{request.linked_request_code
        ? phrase('Phản ánh gốc {0}', request.linked_request_code) : copyText('Đã ghi nhận phản ánh gốc.')}</p>
      {request.linked_request_status && <p>{phrase('Trạng thái phản ánh gốc · {0}', codeLabel(request.linked_request_status))}</p>}
      {request.link_reason && <p>{request.link_reason}</p>}
      {!rootClosed && request.status !== 'CLOSED' && <p>{copyText('Theo dõi việc xử lý trên phản ánh gốc.')}</p>}
      {canClose && !choice && <form className="workflow-form-grid" onSubmit={event => {
        event.preventDefault();
        if (!busy && (!request.unit_id || closeResult.trim().length >= 3)) onCloseDuplicate(closeResult.trim());
      }}>
        <div className="workflow-wide">
          <strong>{copyText('Kết quả đã công bố trên phản ánh gốc')}</strong>
          <p>{request.linked_request_result || copyText('Phản ánh gốc chưa có kết quả công bố bằng văn bản.')}</p>
        </div>
        {request.unit_id && <label className="workflow-wide">{copyText('Kết quả gửi cư dân của phản ánh trùng')}
          <textarea required minLength={3} maxLength={2000} rows={3} value={closeResult}
            disabled={busy} onChange={event => setCloseResult(event.target.value)} />
        </label>}
        <div className="workflow-action-row">
          <button type="submit" className="button-primary" disabled={busy || Boolean(request.unit_id && closeResult.trim().length < 3)}>
            {copyText('Xác nhận đóng phản ánh trùng')}
          </button>
        </div>
      </form>}
      {canChange && !choice && <button type="button" className="button-secondary" disabled={busy}
        onClick={() => choose(null)}>{copyText('Gỡ liên kết')}</button>}
    </> : canSuggest && <>
      {error ? <div role="alert">
        <p>{errorMessage(error)}</p>
        <button type="button" className="button-text" onClick={() => {
          setError(null);
          setSuggestions(null);
          setRefresh(value => value + 1);
        }}>{copyText('Tải lại gợi ý trùng')}</button>
      </div> : stale ? <p role="status">
        {copyText('Phản ánh đã thay đổi. Tải lại hồ sơ để xem gợi ý.')}
        {' '}<button type="button" className="button-text" disabled={busy} onClick={onReload}>{copyText('Tải lại')}</button>
      </p> : !suggestions ? <p role="status">{copyText('Đang tìm phản ánh tương tự…')}</p> : suggestions.items.length
        ? <ul className="workflow-duplicate-list">{suggestions.items.map(candidate => <li key={candidate.id}>
          <div>
            <strong>{candidate.code} · {candidate.title}</strong>
            <p>{formatDate.format(new Date(candidate.created_at))} · {codeLabel(candidate.status)}</p>
            <p>{candidate.reason_codes.map(code => reasons[code] && copyText(reasons[code])).filter(Boolean).join(' · ')}</p>
          </div>
          <button type="button" className="button-secondary" disabled={busy}
            aria-label={phrase('Chọn phản ánh {0}', candidate.code)}
            onClick={() => choose(candidate)}>{copyText('Chọn phản ánh')}</button>
        </li>)}</ul>
        : <p>{copyText('Chưa thấy phản ánh tương tự trong 48 giờ gần nhất.')}</p>}
    </>}
    {choice && !stale && <form className="workflow-action-row" onSubmit={submit}>
      {choice.candidate && <p>{phrase('Liên kết với phản ánh {0}', choice.candidate.code)}</p>}
      <label>{copyText(choice.candidate ? 'Lý do liên kết' : 'Lý do gỡ liên kết')}
        <textarea required minLength={3} maxLength={500} rows={2} value={reason} disabled={busy}
          onChange={event => setReason(event.target.value)} />
      </label>
      <button type="submit" className="button-primary" disabled={busy || reason.trim().length < 3}>
        {copyText(choice.candidate ? 'Xác nhận liên kết trùng' : 'Xác nhận gỡ liên kết')}
      </button>
      <button type="button" className="button-secondary" disabled={busy}
        onClick={() => setChoice(null)}>{copyText('Quay lại')}</button>
    </form>}
  </section>;
}
