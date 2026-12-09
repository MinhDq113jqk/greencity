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
  NEW: 'Mới tiếp nhận', TRIAGED: 'Đã phân loại', WAITING_INFO: 'Chờ bổ sung', SUBMITTED: 'Đã trình',
  UNDER_REVIEW: 'Đang thẩm định', COMMERCIAL_REVIEWED: 'Đã thẩm định thương mại', TECH_APPROVED: 'Đã duyệt kỹ thuật',
  APPROVED: 'Đã duyệt', RECONCILIATION: 'Chờ đối soát',
  DRAFT: 'Chưa giao', ASSIGNED: 'Đã giao', IN_PROGRESS: 'Đang thực hiện',
  ON_HOLD: 'Đang tạm dừng', WAITING_ACCEPTANCE: 'Chờ nghiệm thu',
  PENDING: 'Chờ duyệt', WAITING: 'Đang chờ suất', OFFERED: 'Đã mời suất',
  AWAITING_DEPOSIT: 'Chờ nộp cọc', AWAITING_FUNDS: 'Chờ thu cọc', RELEASED: 'Chờ hoàn cọc',
  CONFIRMED: 'Đã xác nhận', RECEIVED: 'Đã tiếp nhận', READY_FOR_PICKUP: 'Chờ cư dân nhận',
  DUE: 'Đến hạn bảo trì', REWORK_REQUIRED: 'Cần làm lại', COMPLETED: 'Đã nghiệm thu',
  CANCELLED: 'Đã hủy', REJECTED: 'Đã từ chối',
  OPEN: 'Đang mở', PLANNED: 'Chưa bắt đầu', SCHEDULED: 'Chờ tuần tra',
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
  PROFILE_CHANGE: 'Cập nhật hồ sơ', MOVE_IN: 'Đăng ký chuyển vào', MOVE_OUT: 'Đăng ký chuyển ra',
  ABSENCE: 'Khai báo tạm vắng', RETURN: 'Khai báo trở lại', LEASE: 'Hợp đồng thuê căn hộ',
  LEASE_RENEW: 'Gia hạn hợp đồng thuê', LEASE_AMEND: 'Phụ lục hợp đồng thuê', LEASE_TERMINATE: 'Chấm dứt hợp đồng thuê',
  DELEGATION: 'Ủy quyền căn hộ', TRANSFER: 'Chuyển nhượng căn hộ', RENOVATION: 'Đăng ký sửa chữa/cải tạo',
  LIABILITY_CHANGE: 'Thay đổi người chịu phí', HANDOVER: 'Bàn giao căn hộ',
};

export function formatOverviewItemName(item, key) {
  if (key === 'portal_dossiers') {
    const kindText = sources[item.kind] ? copyText(sources[item.kind]) : codeLabel(item.kind || '');
    const prefix = [item.reference && phrase('Căn {0}', item.reference), kindText].filter(Boolean).join(' · ');
    return prefix ? `${prefix} · ${item.title || ''}`.trim() : (item.title || copyText('Hồ sơ cư dân'));
  }
  if (key === 'vehicle_registrations') {
    return item.reference ? `${phrase('Căn {0}', item.reference)} · ${item.title}` : (item.title || copyText('Đăng ký xe'));
  }
  if (key === 'facility_bookings' || key === 'service_enrollments') {
    return item.reference ? `${phrase('Căn {0}', item.reference)} · ${item.title}` : (item.title || copyText('Dịch vụ cư dân'));
  }
  if (key === 'account_recovery') {
    return item.reference ? phrase('Khôi phục tài khoản · {0} ({1})', item.title || item.reference, item.reference) : copyText('Khôi phục tài khoản');
  }
  if (key === 'portal_deposits') {
    return item.reference ? `${phrase('Căn {0}', item.reference)} · ${item.title}` : (item.title || copyText('Hồ sơ cọc cư dân'));
  }
  if (item.title) return item.reference ? `${item.reference} · ${item.title}` : item.title;
  if (key === 'resident_review') return phrase('Đăng ký cư dân · Căn hộ {0}', item.reference);
  if (key === 'payment_match') return phrase('Biên lai {0}', item.reference);
  if (key === 'security_active' || key === 'security_planned') return copyText('Ca trực an ninh');
  const document = copyText(sources[item.kind] || 'Hồ sơ tài chính');
  return item.reference ? phrase('{0} · Kỳ {1}', document, item.reference) : document;
}

const itemName = formatOverviewItemName;

const orderStatus = (key, status) => ['assignments_pending', 'my_pending_offers'].includes(key) ? copyText('Chờ nhận phân công')
  : key === 'cleaning_submitted' ? copyText('Chờ nghiệm thu')
    : key === 'payment_match' && status === 'OPEN' ? copyText('Chưa đối soát')
      : copyText(recordStatus[status]) || codeLabel(status);

export function OverviewQueue({ client, role, queues, counts, activeKey, onSelect, asOf, revision, buildingId = '', paging: controlledPaging, onPagingChange, onOpenRecord, onOpenModule }) {
  const [localPaging, setLocalPaging] = useState(null);
  const paging = onPagingChange ? controlledPaging : localPaging;
  const setPaging = onPagingChange || setLocalPaging;
  const page = paging?.key === activeKey && (paging?.buildingId || '') === buildingId ? paging.page : 1;
  const [result, setResult] = useState(null);
  const [retry, setRetry] = useState(0);
  const current = result?.key === activeKey && result.page === page && result.retry === retry
    && result.revision === revision && result.buildingId === buildingId ? result : null;

  useEffect(() => {
    const controller = new AbortController();
    client.getStaffOverviewQueue(role, activeKey, page, { buildingId: buildingId || undefined, signal: controller.signal }).then(data => {
      if (controller.signal.aborted) return;
      const lastPage = Math.max(1, Math.ceil(data.total / data.page_size));
      if (page > lastPage) setPaging({ key: activeKey, buildingId, page: lastPage });
      else setResult({ key: activeKey, buildingId, page, retry, revision, data });
    }).catch(error => {
      if (!controller.signal.aborted) setResult({ key: activeKey, buildingId, page, retry, revision, error });
    });
    return () => controller.abort();
  }, [client, role, activeKey, page, retry, revision, buildingId]);

  const dateTime = new Intl.DateTimeFormat(messageLocale(), {
    dateStyle: 'short', timeStyle: 'short', timeZone: 'Asia/Ho_Chi_Minh',
  });
  const amount = new Intl.NumberFormat(messageLocale(), { style: 'currency', currency: 'VND' });
  const data = current?.data;
  const hasPagination = data && (page > 1 || data.items.length < data.total);
  const statusesWithDeadline = ['cleaning_active', 'cleaning_assigned', 'cleaning_rework', 'patrol_waiting', 'maintenance_due', 'commercial_compliance'];
  const nonZeroQueues = queues.filter(([key]) => Number(counts[key] || 0) > 0 || key === activeKey);

  return <section className="surface overview-worklist" aria-labelledby="overview-worklist-heading" aria-busy={!current}>
    <div className="overview-section-heading">
      <div>
        <h2 id="overview-worklist-heading" tabIndex={-1}>{copyText('Hồ sơ cần theo dõi')}</h2>
        <p>{activeKey === 'request_attention' ? copyText('Xếp theo mức ưu tiên, sau đó theo thời điểm cần theo dõi.')
          : activeKey === 'new_requests' ? copyText('Phản ánh khẩn cấp được xếp trước trong nhóm này.')
          : activeKey === 'patrol_waiting' || activeKey.startsWith('cleaning_') ? copyText('Sắp theo mốc kết thúc ca hoặc lượt tuần tra.')
            : activeKey.startsWith('security_') ? copyText('Sắp theo giờ bắt đầu ca trực hoặc thời điểm sự cố.')
              : activeKey === 'request_recheck' ? copyText('Chọn phản ánh để xem nội dung và lịch sử xử lý.')
                : activeKey === 'portal_dossiers' ? copyText('Chọn hồ sơ để mở thẳng chi tiết phê duyệt trong Dịch vụ cư dân.')
                  : copyText('Hồ sơ tạo trước được xếp lên đầu; bấm vào từng dòng để đi thẳng tới màn hình xử lý.')}</p>
      </div>
      <ListChecks size={21} aria-hidden="true" />
    </div>
    {nonZeroQueues.length > 1 && (
      <div className="overview-queue-chips" role="tablist" aria-label={copyText('Chuyển nhanh nhóm công việc đang chờ')}>
        {nonZeroQueues.map(([key, label]) => (
          <button
            key={key}
            type="button"
            role="tab"
            aria-selected={activeKey === key}
            className={activeKey === key ? 'overview-chip is-active' : 'overview-chip'}
            onClick={() => { setPaging(null); onSelect(key); }}
          >
            <span>{copyText(label)}</span>
            <b>{counts[key] ?? 0}</b>
          </button>
        ))}
      </div>
    )}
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
    {data?.items.length === 0 && (() => {
      const nextActive = queues.find(([key]) => key !== activeKey && Number(counts[key] || 0) > 0);
      return (
        <div className="overview-list-empty">
          <p>{copyText('Chưa có hồ sơ trong nhóm này.')}</p>
          <p className="overview-muted">{copyText('Nhóm này hiện đã được xử lý hết trong phạm vi được phân công.')}</p>
          <div className="overview-empty-actions">
            {nextActive && (
              <button
                type="button"
                className="button-secondary"
                onClick={() => { setPaging(null); onSelect(nextActive[0]); }}
              >
                {phrase('Xem {0} ({1})', copyText(nextActive[1]), counts[nextActive[0]] ?? 0)}
              </button>
            )}
            {onOpenModule && (
              <button type="button" className="button-text" onClick={() => onOpenModule(activeKey)}>
                {copyText('Mở danh sách đầy đủ')}
                <ArrowRight size={15} aria-hidden="true" />
              </button>
            )}
          </div>
        </div>
      );
    })()}
    {data?.items.length > 0 && <ul className="overview-records">
      {data.items.map(item => {
        const overdue = Boolean(
          (item.due_at && Date.parse(item.due_at) <= Date.parse(asOf) && (statusesWithDeadline.includes(activeKey) || activeKey.startsWith('request_') || activeKey === 'new_requests'))
          || item.attention_signals?.some(signal => signal.code === 'SLA_OVERDUE'),
        );
        const priority = item.priority === 'CRITICAL' ? 'Nghiêm trọng'
          : item.priority === 'URGENT' ? 'Khẩn cấp'
            : item.priority === 'HIGH' ? 'Ưu tiên cao' : '';
        const priorityTone = ['CRITICAL', 'URGENT'].includes(item.priority) ? 'is-urgent' : 'is-high';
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
              {priority && <span className={`overview-record-alert ${priorityTone}`}>{copyText(priority)}</span>}
              {overdue && <span className="overview-record-alert is-overdue">{copyText('Quá hạn')}</span>}
            </span>
            <ArrowRight size={17} aria-hidden="true" />
          </button>
        </li>;
      })}
    </ul>}
    {hasPagination && <div className="overview-pagination">
      <p>{phrase('Hồ sơ {0}–{1} trên {2}', (page - 1) * data.page_size + 1, (page - 1) * data.page_size + data.items.length, data.total)}</p>
      <div>
        <button className="button-secondary" type="button" disabled={page <= 1} onClick={() => setPaging({ key: activeKey, buildingId, page: page - 1 })}><ChevronLeft size={16} aria-hidden="true" />{copyText('Trang trước')}</button>
        <button className="button-secondary" type="button" disabled={page * data.page_size >= data.total} onClick={() => setPaging({ key: activeKey, buildingId, page: page + 1 })}>{copyText('Trang sau')}<ChevronRight size={16} aria-hidden="true" /></button>
      </div>
    </div>}
  </section>;
}
