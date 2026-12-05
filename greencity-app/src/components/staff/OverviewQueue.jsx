import React, { useEffect, useState } from 'react';
import { ArrowRight, ChevronLeft, ChevronRight, ListChecks } from 'lucide-react';
import { codeLabel, errorMessage, message as copyText, messageLocale, phrase } from '../../preferences/messages.js';
import { RequestAttention } from '../RequestAttention';

const recordStatus = {
  RECHECK_PENDING: 'Chờ xem lại',
  RECHECK_TO_DISPATCH: 'Chờ chuyển kỹ thuật',
  RECHECK_WITH_DEPARTMENT: 'Đang gửi bộ phận xử lý lại',
  RECHECK_REDISPATCH: 'Chờ điều phối lại',
  COMPLAINT_OPEN: 'Chờ giải quyết khiếu nại',
  NEW: 'Mới tiếp nhận', WAITING_INFO: 'Chờ bổ sung', SUBMITTED: 'Đã trình',
  APPROVED: 'Đã duyệt', RECONCILIATION: 'Chờ đối soát',
  DRAFT: 'Chưa giao', ASSIGNED: 'Đã giao', IN_PROGRESS: 'Đang thực hiện',
  ON_HOLD: 'Đang tạm dừng', WAITING_ACCEPTANCE: 'Chờ nghiệm thu',
  OPEN: 'Chưa đối soát', PLANNED: 'Chưa bắt đầu', SCHEDULED: 'Chờ tuần tra',
};
const sources = {
  PERIODIC_BILLING: 'Bản tính phí định kỳ', SERVICE_BILLING: 'Bản tính phí dịch vụ',
  ALLOCATE: 'Phân bổ khoản thu', CREDIT_USE: 'Dùng tiền thừa', DEPOSIT_REFUND: 'Hoàn tiền đặt cọc',
  PAYMENT_REFUND: 'Hoàn tiền thanh toán', PAYMENT_REVERSE: 'Đảo khoản thu',
  INVOICE_VOID: 'Hủy hóa đơn', DEPOSIT_RELEASE: 'Giải tỏa tiền đặt cọc',
  DEPOSIT_DEDUCT: 'Khấu trừ tiền đặt cọc', CREDIT: 'Điều chỉnh ghi có', WRITE_OFF: 'Miễn nợ',
  PERIOD_LOCK: 'Khóa kỳ kế toán', PERIOD_REOPEN: 'Mở lại kỳ kế toán',
  ACCOUNT_OPEN: 'Mở tài khoản phí', ACCOUNT_SUSPEND: 'Tạm khóa tài khoản phí',
  ACCOUNT_RESUME: 'Tiếp tục tài khoản phí', ACCOUNT_CLOSE: 'Đóng tài khoản phí',
};

function itemName(item, key) {
  if (item.title) return item.reference ? `${item.reference} · ${item.title}` : item.title;
  if (key === 'resident_review') return phrase('Đăng ký cư dân · Căn hộ {0}', item.reference);
  if (key === 'payment_match') return phrase('Biên lai {0}', item.reference);
  if (key === 'security_active' || key === 'security_planned') return copyText('Ca trực an ninh');
  const document = copyText(sources[item.kind] || 'Hồ sơ tài chính');
  return item.reference ? phrase('{0} · Kỳ {1}', document, item.reference) : document;
}

const orderStatus = (key, status) => ['assignments_pending', 'my_pending_offers'].includes(key) ? copyText('Chờ nhận phân công')
  : key === 'cleaning_submitted' ? copyText('Chờ nghiệm thu')
    : copyText(recordStatus[status]) || codeLabel(status);

export function OverviewQueue({ client, role, queues, counts, activeKey, onSelect, asOf, revision, onOpenRecord }) {
  const [paging, setPaging] = useState(null);
  const page = paging?.key === activeKey ? paging.page : 1;
  const [result, setResult] = useState(null);
  const [retry, setRetry] = useState(0);
  const current = result?.key === activeKey && result.page === page && result.retry === retry
    && result.revision === revision ? result : null;

  useEffect(() => {
    const controller = new AbortController();
    client.getStaffOverviewQueue(role, activeKey, page, { signal: controller.signal }).then(data => {
      if (controller.signal.aborted) return;
      const lastPage = Math.max(1, Math.ceil(data.total / data.page_size));
      if (page > lastPage) setPaging({ key: activeKey, page: lastPage });
      else setResult({ key: activeKey, page, retry, revision, data });
    }).catch(error => {
      if (!controller.signal.aborted) setResult({ key: activeKey, page, retry, revision, error });
    });
    return () => controller.abort();
  }, [client, role, activeKey, page, retry, revision]);

  const dateTime = new Intl.DateTimeFormat(messageLocale(), {
    dateStyle: 'short', timeStyle: 'short', timeZone: 'Asia/Ho_Chi_Minh',
  });
  const amount = new Intl.NumberFormat(messageLocale(), { style: 'currency', currency: 'VND' });
  const data = current?.data;
  const hasPagination = data && (page > 1 || data.items.length < data.total);
  const statusesWithDeadline = ['cleaning_active', 'cleaning_assigned', 'patrol_waiting'];

  return <section className="surface overview-worklist" aria-labelledby="overview-worklist-heading" aria-busy={!current}>
    <div className="overview-section-heading">
      <div>
        <h2 id="overview-worklist-heading" tabIndex={-1}>{copyText('Hồ sơ cần theo dõi')}</h2>
        <p>{activeKey === 'request_attention' ? copyText('Xếp theo mức ưu tiên, sau đó theo thời điểm cần theo dõi.')
          : activeKey === 'new_requests' ? copyText('Phản ánh khẩn cấp được xếp trước trong nhóm này.')
          : activeKey === 'patrol_waiting' || activeKey.startsWith('cleaning_') ? copyText('Sắp theo mốc kết thúc ca hoặc lượt tuần tra.')
            : activeKey.startsWith('security_') ? copyText('Sắp theo giờ bắt đầu ca trực.')
              : activeKey === 'request_recheck' ? copyText('Chọn phản ánh để xem nội dung và lịch sử xử lý.')
                : copyText('Hồ sơ tạo trước được xếp lên đầu.')}</p>
      </div>
      <ListChecks size={21} aria-hidden="true" />
    </div>
    <label className="overview-field">{copyText('Nhóm hồ sơ')}
      <select value={activeKey} onChange={event => { setPaging(null); onSelect(event.target.value); }}>
        {queues.map(([key, label]) => <option key={key} value={key}>{phrase('{0} ({1})', copyText(label), counts[key] ?? 0)}</option>)}
      </select>
    </label>
    {!current && <p role="status">{copyText('Đang tải hồ sơ…')}</p>}
    {current?.error && <div role="alert" className="overview-list-error">
      <p>{errorMessage(current.error)}</p>
      <button className="button-secondary" type="button" onClick={() => setRetry(value => value + 1)}>{copyText('Thử tải lại hồ sơ')}</button>
    </div>}
    {data?.items.length === 0 && <p className="overview-list-empty">{copyText('Chưa có hồ sơ trong nhóm này.')}</p>}
    {data?.items.length > 0 && <ul className="overview-records">
      {data.items.map(item => {
        const overdue = item.due_at && Date.parse(item.due_at) < Date.parse(asOf) && statusesWithDeadline.includes(activeKey);
        const priority = item.priority === 'URGENT' ? 'Khẩn cấp' : item.priority === 'HIGH' ? 'Ưu tiên cao' : '';
        const timing = activeKey === 'request_attention' ? null
          : item.starts_at ? phrase('{0} – {1}', dateTime.format(new Date(item.starts_at)), dateTime.format(new Date(item.due_at)))
          : activeKey === 'request_recheck' ? phrase('Chờ từ {0}', dateTime.format(new Date(item.since)))
            : item.due_at ? phrase('Hạn xử lý {0}', dateTime.format(new Date(item.due_at))) : phrase('Tạo ngày {0}', dateTime.format(new Date(item.since)));
        return <li key={item.id}>
          <button type="button" className="overview-record" onClick={() => onOpenRecord(item, activeKey)}>
            <span className="overview-record-main">
              <strong>{itemName(item, activeKey)}</strong>
              <span className="overview-record-meta">{[item.building, item.assignee, timing].filter(Boolean).join(' · ')}</span>
              <RequestAttention signals={item.attention_signals} />
            </span>
            <span className="overview-record-info">
              {item.amount_vnd != null && <strong>{amount.format(item.amount_vnd)}</strong>}
              <span className="overview-record-status">{orderStatus(activeKey, item.status)}</span>
              {priority && <span className="overview-record-alert">{copyText(priority)}</span>}
              {overdue && <span className="overview-record-alert">{copyText('Quá hạn')}</span>}
            </span>
            <ArrowRight size={17} aria-hidden="true" />
          </button>
        </li>;
      })}
    </ul>}
    {hasPagination && <div className="overview-pagination">
      <p>{phrase('Hồ sơ {0}–{1} trên {2}', (page - 1) * data.page_size + 1, (page - 1) * data.page_size + data.items.length, data.total)}</p>
      <div>
        <button className="button-secondary" type="button" disabled={page <= 1} onClick={() => setPaging({ key: activeKey, page: page - 1 })}><ChevronLeft size={16} aria-hidden="true" />{copyText('Trang trước')}</button>
        <button className="button-secondary" type="button" disabled={page * data.page_size >= data.total} onClick={() => setPaging({ key: activeKey, page: page + 1 })}>{copyText('Trang sau')}<ChevronRight size={16} aria-hidden="true" /></button>
      </div>
    </div>}
  </section>;
}
