import React, { useEffect, useState } from 'react';
import { errorMessage, message as copyText, messageLocale, phrase } from '../../preferences/messages.js';

const reasonLabels = {
  OVERDUE: 'Đã quá hạn', DUE_SOON: 'Sắp đến hạn', EARLIEST_DEADLINE: 'Theo hạn xử lý',
  URGENT: 'Công việc khẩn cấp', HIGH_PRIORITY: 'Mức ưu tiên cao', SAME_AREA: 'Cùng khu vực với việc trước',
  IN_PROGRESS: 'Đang thực hiện', READY: 'Có thể thực hiện trong ca này',
  DEPARTMENT_ROUTED: 'Phản ánh được giao cho bạn', REWORK: 'Cần xử lý lại',
};

export function RecommendedWork({ client, role, revision, onOpen }) {
  const [state, setState] = useState({ loading: true });
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    setState({ loading: true });
    client.getStaffRecommendedQueue(role, { signal: controller.signal })
      .then(data => { if (!controller.signal.aborted) setState({ data }); })
      .catch(error => { if (!controller.signal.aborted) setState({ error }); });
    return () => controller.abort();
  }, [client, role, revision, attempt]);

  if (state.data?.enabled === false) return null;
  const formatDue = date => new Intl.DateTimeFormat(messageLocale(), {
    dateStyle: 'short', timeStyle: 'short', timeZone: 'Asia/Ho_Chi_Minh',
  }).format(new Date(date));
  const items = state.data?.items || [];
  const shiftOnly = role === 'technician';
  return <section className="surface overview-queue" aria-labelledby="overview-recommended-work-heading">
    <h2 id="overview-recommended-work-heading">{copyText(shiftOnly ? 'Việc nên làm trước trong ca' : 'Việc nên làm trước')}</h2>
    {state.loading && <p role="status">{copyText('Đang sắp xếp công việc…')}</p>}
    {state.error && <div role="alert">
      <p>{errorMessage(state.error)}</p>
      <button type="button" className="button-secondary" onClick={() => setAttempt(value => value + 1)}>
        {copyText('Thử lại')}
      </button>
    </div>}
    {state.data && (items.length > 0 ? <>
      <ol className="overview-recommended-list">{items.map(item => <li key={item.id}>
        <div>
          <strong>{item.title}</strong>
          <p>{[item.building, item.location && item.location !== item.title && item.location,
            item.due_at && phrase('Hạn xử lý {0}', formatDue(item.due_at))].filter(Boolean).join(' · ')}</p>
          <p>{item.reason_codes.map(code => copyText(reasonLabels[code] || 'Có thể thực hiện trong ca này')).join(' · ')}</p>
        </div>
        <button type="button" className="button-secondary" onClick={() => onOpen(item)}>
          {copyText('Mở công việc')}
        </button>
      </li>)}</ol>
      {state.data.total > items.length && <p>{phrase('Đang hiển thị {0}/{1} công việc', items.length, state.data.total)}</p>}
    </> : <p>{copyText(shiftOnly ? 'Chưa có công việc đến lượt trong ca hiện tại.' : 'Chưa có công việc được đề xuất.')}</p>)}
  </section>;
}
