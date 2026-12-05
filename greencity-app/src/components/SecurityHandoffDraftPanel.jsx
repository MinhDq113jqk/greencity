import React, { useEffect, useRef, useState } from 'react';
import { errorMessage, message as copyText, messageLocale, phrase } from '../preferences/messages.js';

const sourceLabels = { patrol: 'Lượt tuần tra', visitor: 'Lượt khách', incident: 'Sự cố chưa đóng' };
const formatTime = value => new Intl.DateTimeFormat(messageLocale(), {
  dateStyle: 'short', timeStyle: 'short', timeZone: 'Asia/Ho_Chi_Minh',
}).format(new Date(value));

export function SecurityHandoffDraftPanel({ client, shift, disabled, summary, onApply, onOpenSource, canOpenSource }) {
  const [draft, setDraft] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);
  const pending = useRef(null);
  useEffect(() => () => pending.current?.abort(), [client]);

  const generate = async () => {
    if (disabled || pending.current) return;
    const controller = new AbortController();
    pending.current = controller;
    setDraft(null);
    setError(null);
    setLoading(true);
    try {
      const result = await client.generateSecurityHandoffDraft(shift.id, shift.version, { signal: controller.signal });
      if (!controller.signal.aborted) setDraft(result);
    } catch (failure) {
      if (!controller.signal.aborted) setError(failure);
    } finally {
      pending.current = null;
      if (!controller.signal.aborted) setLoading(false);
    }
  };

  return <section className="security-incident-form" aria-label={copyText('Bản nháp bàn giao')}>
    <button type="button" className="button-secondary" onClick={generate} disabled={disabled || loading}>
      {copyText(loading ? 'Đang tạo bản nháp…' : 'Tạo bản nháp bàn giao')}
    </button>
    {error && <p role="alert">{errorMessage(error)}</p>}
    {draft && <>
      <p role="status">{phrase('Bản nháp theo dữ liệu lúc {0}', formatTime(draft.as_of))}
        {draft.mode === 'RULES' && ` · ${copyText('Tổng hợp theo mẫu')}`}</p>
      <ul>{draft.summary.split('\n').map(line => <li key={line}>{line}</li>)}</ul>
      <button type="button" className="button-secondary" disabled={disabled || Boolean(summary.trim())}
        onClick={() => onApply(draft.summary)}>{copyText('Chèn vào tóm tắt bàn giao')}</button>
      {summary.trim() && <p>{copyText('Để chèn bản nháp, hãy làm trống ô tóm tắt bàn giao.')}</p>}
      {draft.sources.filter(group => group.count > 0).map(group => <details key={group.kind}>
        <summary>{phrase('{0} · {1} bản ghi nguồn', copyText(sourceLabels[group.kind]), group.count)}</summary>
        <ul>{group.items.map(item => <li key={item.id}>
          {canOpenSource(group.kind, item.id) ? <button type="button" className="button-text"
            onClick={() => onOpenSource(group.kind, item.id)}>{item.reference}</button> : <span>{item.reference}</span>}
          {' · '}{formatTime(item.occurred_at)}
        </li>)}</ul>
        {group.count > group.items.length && <p>{phrase('Hiển thị {0} trên {1} bản ghi.', group.items.length, group.count)}</p>}
      </details>)}
    </>}
  </section>;
}
