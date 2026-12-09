import { notificationCopy } from '../preferences/serverCopy.js';
import { messageLocale, codeLabel, message as copyText, phrase } from "../preferences/messages.js";
import React, { useCallback, useEffect, useId, useMemo, useRef, useState } from 'react';
import { NotificationAcknowledgement } from './NotificationAcknowledgement';
import { BrowserNotificationToggle } from './BrowserNotificationToggle';
import { WorkOrderDetailDialog } from './WorkOrderDetailDialog';
import { money } from './PortalPanels';
import { useRealtimeChannel } from '../services/useRealtimeChannel.js';

import {
  AlertCircle,
  AlertTriangle,
  Bell,
  Check,
  CheckCheck,
  CheckCircle2,
  Clock,
  ExternalLink,
  Inbox,
  LoaderCircle,
  RefreshCw,
  RotateCcw,
  Send,
  WifiOff,
} from 'lucide-react';

const technicalTemplates = {
  TECHNICAL_ASSIGNMENT: 'Mở phiếu để nhận việc',
  TECHNICAL_ACCEPTANCE: 'Mở phiếu để nghiệm thu',
  TECHNICAL_REWORK: 'Xem yêu cầu làm lại',
};
const appointmentTemplates = {
  REPAIR_APPOINTMENT_RESCHEDULE_REQUESTED: 'Xem đề nghị đổi giờ hẹn',
  REPAIR_APPOINTMENT_CONFIRMED: 'Xem lịch hẹn đã xác nhận',
  REPAIR_APPOINTMENT_STAFF_ASSIGNED: 'Xem lịch hẹn sửa chữa',
  REPAIR_APPOINTMENT_CANCELLED_STAFF: 'Xem chi tiết phản ánh',
  REPAIR_APPOINTMENT_REMINDER_STAFF: 'Xem lịch hẹn sắp tới',
};
const billingTemplates = {
  BILLING_REVIEW_SUBMITTED: 'Mở bản tính để duyệt',
  BILLING_REVIEW_APPROVED: 'Mở bản tính để phát hành hóa đơn',
  BILLING_REVIEW_NEEDS_INFO: 'Xem yêu cầu bổ sung',
  BILLING_REVIEW_REJECTED: 'Xem bản tính phí',
};
const debtTemplates = {
  DEBT_REDUCTION_SUBMITTED: 'Mở đề nghị để duyệt',
  DEBT_REDUCTION_APPROVED: 'Mở đề nghị để ghi nhận',
  DEBT_REDUCTION_NEEDS_INFO: 'Xem yêu cầu bổ sung',
  DEBT_REDUCTION_REJECTED: 'Xem đề nghị giảm công nợ',
};
const refundTemplates = {
  RECEIPT_REFUND_SUBMITTED: 'Mở đề nghị để duyệt',
  RECEIPT_REFUND_APPROVED: 'Mở đề nghị để ghi nhận hoàn tiền',
  RECEIPT_REFUND_NEEDS_INFO: 'Xem yêu cầu bổ sung',
  RECEIPT_REFUND_REJECTED: 'Xem đề nghị hoàn tiền',
};
const isUuid = value => typeof value === 'string' && /^[\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12}$/i.test(value);

function financeNotice(item) {
  const { template_code: code, template_snapshot: snapshot } = item;
  if (code === 'UTILITY_BILL_INCREASE' && isUuid(snapshot?.utility_bill_alert_id)) return {
    id: snapshot.utility_bill_alert_id, section: 'utility-alerts',
    action: 'Đối chiếu hóa đơn', title: 'Đối chiếu hóa đơn',
    amount: snapshot.amount_vnd, amountLabel: 'Số tiền kỳ này: {0}',
    reference: snapshot.reference_vnd, increase: snapshot.increase_vnd,
  };
  if (Object.hasOwn(billingTemplates, code) && isUuid(snapshot?.billing_review_id)) return {
    id: snapshot.billing_review_id, section: 'reviews', action: billingTemplates[code],
    title: 'Xem bản tính phí', amount: snapshot.total_vnd, amountLabel: 'Tổng số tiền dự kiến: {0}',
  };
  if (Object.hasOwn(debtTemplates, code) && isUuid(snapshot?.debt_reduction_id)) return {
    id: snapshot.debt_reduction_id, section: 'debt-reduction', action: debtTemplates[code],
    title: 'Xem đề nghị giảm công nợ', amount: snapshot.amount_vnd, amountLabel: 'Số tiền đề nghị giảm: {0}',
  };
  if (Object.hasOwn(refundTemplates, code) && isUuid(snapshot?.receipt_refund_id)) return {
    id: snapshot.receipt_refund_id, section: 'receipt-refund', action: refundTemplates[code],
    title: 'Xem đề nghị hoàn tiền', amount: snapshot.amount_vnd, amountLabel: 'Số tiền đề nghị hoàn: {0}',
  };
  return null;
}
const commandKey = prefix => `${prefix}-${globalThis.crypto?.randomUUID?.() || `${Date.now()}-${Math.random().toString(16).slice(2)}`}`;

const formatTime = value => {
  if (!value) return '—';
  const date = new Date(value);
  return Number.isNaN(date.valueOf())
    ? '—'
    : new Intl.DateTimeFormat(messageLocale(), { dateStyle: 'short', timeStyle: 'short' }).format(date);
};

const errorCopy = error => {
  if (error?.code === 'ERR-NETWORK') {
    return 'Không thể kết nối máy chủ hoặc mất mạng. Thao tác thử lại giữ nguyên mã chống trùng lặp.';
  }
  if (error?.code === 'ERR-SCOPE-NOTFOUND') {
    return 'Bản ghi không còn thuộc phạm vi phiên hiện tại hoặc không tìm thấy.';
  }
  if (error?.code === 'ERR-FORBIDDEN') {
    return 'Tài khoản của bạn chưa có quyền thao tác trên hàng đợi gửi thông báo của khu đô thị này.';
  }
  return error?.message || 'Máy chủ chưa thể xử lý yêu cầu này.';
};

function DeliveryBadge({ status }) {
  if (status === 'PENDING') {
    return (
      <span className="status-badge status-amber" title={copyText("Đang chờ hệ thống gửi đi")}>
        <Clock size={12} aria-hidden="true" />
        <span>{copyText("Chờ gửi")}</span>
      </span>
    );
  }
  if (status === 'PROCESSING') {
    return (
      <span className="status-badge status-blue" title={copyText("Đang trong tiến trình giao nhận")}>
        <LoaderCircle size={12} className="request-spinner" aria-hidden="true" />
        <span>{copyText("Đang gửi")}</span>
      </span>
    );
  }
  if (status === 'PUBLISHED') {
    return (
      <span className="status-badge status-emerald" title={copyText("Đã gửi thành công qua kênh")}>
        <CheckCircle2 size={12} aria-hidden="true" />
        <span>{copyText("Đã gửi")}</span>
      </span>
    );
  }
  if (status === 'RETRY_SCHEDULED') {
    return (
      <span className="status-badge status-amber" title={copyText("Lỗi gửi; đang lên lịch thử lại theo exponential backoff")}>
        <RotateCcw size={12} aria-hidden="true" />
        <span>{copyText("Chờ gửi lại")}</span>
      </span>
    );
  }
  if (status === 'DEAD_LETTER') {
    return (
      <span className="status-badge status-rose" title={copyText("Quá số lần retry tối đa; đã chuyển vào dead-letter")}>
        <AlertTriangle size={12} aria-hidden="true" />
        <span>{copyText("Thất bại")}</span>
      </span>
    );
  }
  return <span className="status-badge status-blue">{status || copyText("Không rõ")}</span>;
}

const EMPTY_NOTIFICATIONS = [];

export function NotificationsDesktopView({
  account,
  client,
  asOf,
  onToast,
  onUnreadChange,
  notifications: fallbackNotifications = EMPTY_NOTIFICATIONS,
  onRead: fallbackOnRead,
  onReadAll: fallbackOnReadAll,
  onOpen,
  onOpenFinanceNotice,
  onShowLive,
  workflowRevision = 0,
}) {
  const isApiMode = Boolean(client?.listNotifications);
  const canManageOutbox = Boolean(account?.canManageOutbox);

  const [activeTab, setActiveTab] = useState('inbox');
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [workOnly, setWorkOnly] = useState(false);
  const [technicalNotice, setTechnicalNotice] = useState(null);
  const [deliveryFilter, setDeliveryFilter] = useState('all');
  const [outboxStatusFilter, setOutboxStatusFilter] = useState('all');

  const [notifications, setNotifications] = useState(fallbackNotifications);
  const [outboxEvents, setOutboxEvents] = useState([]);
  const [loading, setLoading] = useState(isApiMode);
  const [error, setError] = useState(null);
  const [outboxError, setOutboxError] = useState(null);
  const [actionError, setActionError] = useState(null);
  const [busy, setBusy] = useState({});
  const [isOffline, setIsOffline] = useState(typeof navigator !== 'undefined' && !navigator.onLine);

  const errorRef = useRef(null);
  const intentsRef = useRef(new Map());
  const pendingLoad = useRef(null);
  const onUnreadChangeRef = useRef(onUnreadChange);
  const inboxPanelId = useId();
  const outboxPanelId = useId();

  useEffect(() => {
    onUnreadChangeRef.current = onUnreadChange;
  }, [onUnreadChange]);

  const intentFor = useCallback((name, payload) => {
    const fingerprint = JSON.stringify(payload);
    const existing = intentsRef.current.get(name);
    if (existing?.fingerprint === fingerprint) return existing;
    const next = { fingerprint, idempotencyKey: commandKey(`notification-${name}`) };
    intentsRef.current.set(name, next);
    return next;
  }, []);

  const clearIntent = useCallback(name => intentsRef.current.delete(name), []);

  useEffect(() => {
    const onOnline = () => setIsOffline(false);
    const onOffline = () => setIsOffline(true);
    window.addEventListener('online', onOnline);
    window.addEventListener('offline', onOffline);
    return () => {
      window.removeEventListener('online', onOnline);
      window.removeEventListener('offline', onOffline);
    };
  }, []);

  useEffect(() => {
    if (actionError || error) errorRef.current?.focus();
  }, [actionError, error]);

  const loadDataRef = useRef(null);
  useRealtimeChannel(client, {
    enabled: Boolean(isApiMode && !asOf),
    onEvent: event => {
      if (event?.kind === 'notification') {
        void loadDataRef.current?.();
      }
    },
  });

  const loadData = useCallback(async () => {
    pendingLoad.current?.abort();
    const controller = new AbortController(); pendingLoad.current = controller;
    const { signal } = controller;
    if (!isApiMode) {
      setNotifications(fallbackNotifications);
      setLoading(false);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const notifResult = await client.listNotifications({ includeRead: true, asOf, signal });
      if (signal.aborted) return;
      setNotifications(notifResult.items);
      onUnreadChangeRef.current?.(notifResult.items.filter(item => !item.read_at).length);
      if (canManageOutbox && client.listOutboxEvents) {
        try {
          const outboxResult = await client.listOutboxEvents({ limit: 50, asOf, signal });
          if (signal.aborted) return;
          setOutboxEvents(outboxResult.items);
          setOutboxError(null);
        } catch (outboxErr) {
          if (signal.aborted || outboxErr?.name === 'AbortError') throw outboxErr;
          setOutboxError(outboxErr);
          if (outboxErr?.code === 'ERR-NETWORK') setIsOffline(true);
        }
      } else {
        setOutboxEvents([]);
        setOutboxError(null);
      }
    } catch (err) {
      if (!signal.aborted && err?.name !== 'AbortError') {
        setError(err);
        if (err?.code === 'ERR-NETWORK') setIsOffline(true);
      }
    } finally {
      if (!signal.aborted) setLoading(false);
    }
  }, [asOf, canManageOutbox, client, fallbackNotifications, isApiMode]);

  useEffect(() => {
    loadDataRef.current = loadData;
  }, [loadData]);

  useEffect(() => {
    loadData();
    return () => pendingLoad.current?.abort();
  }, [loadData, workflowRevision]);

  const handleMarkRead = async (notification, quiet = false) => {
    const key = `read:${notification.id}`;
    setBusy(previous => ({ ...previous, [key]: true }));
    setActionError(null);
    try {
      if (isApiMode) {
        const updated = await client.markNotificationRead(notification.id);
        setNotifications(previous => previous.map(item => (item.id === notification.id ? { ...item, read_at: updated.read_at, unread: false } : item)));
        const nextUnread = notifications.filter(item => item.id !== notification.id && !item.read_at).length;
        onUnreadChange?.(nextUnread);
      } else if (fallbackOnRead) {
        fallbackOnRead(notification.id);
        setNotifications(previous => previous.map(item => (item.id === notification.id ? { ...item, unread: false } : item)));
      }
      if (!quiet) onToast?.('Đã đánh dấu thông báo là đã đọc.');
    } catch (err) {
      if (err?.name !== 'AbortError') {
        setActionError({
          title: 'Chưa thể đánh dấu đã đọc',
          message: errorCopy(err),
          correlationId: err?.correlationId || '',
        });
        if (err?.code === 'ERR-NETWORK') setIsOffline(true);
      }
    } finally {
      setBusy(previous => ({ ...previous, [key]: false }));
    }
  };

  const handleMarkAllRead = async () => {
    const unreadList = notifications.filter(item => (item.read_at === null || item.unread));
    if (!unreadList.length) return;
    setBusy(previous => ({ ...previous, markAll: true }));
    setActionError(null);
    let count = 0;
    try {
      if (isApiMode) {
        for (const item of unreadList) {
          await client.markNotificationRead(item.id);
          count += 1;
        }
        await loadData();
      } else if (fallbackOnReadAll) {
        fallbackOnReadAll();
        setNotifications(previous => previous.map(item => ({ ...item, unread: false })));
        count = unreadList.length;
      }
      onToast?.(`Đã đánh dấu ${count} thông báo là đã đọc.`);
      onUnreadChange?.(0);
    } catch (err) {
      if (err?.name !== 'AbortError') {
        setActionError({
          title: 'Chưa thể hoàn tất đánh dấu tất cả đã đọc',
          message: errorCopy(err),
          correlationId: err?.correlationId || '',
        });
        if (err?.code === 'ERR-NETWORK') setIsOffline(true);
      }
      if (isApiMode) loadData().catch(() => {});
    } finally {
      setBusy(previous => ({ ...previous, markAll: false }));
    }
  };

  const handleRetryOutboxEvent = async event => {
    const key = `retry:${event.id}`;
    const intent = intentFor(key, { event_id: event.id });
    setBusy(previous => ({ ...previous, [key]: true }));
    setActionError(null);
    try {
      const updated = await client.retryOutboxEvent(event.id, {
        idempotencyKey: intent.idempotencyKey,
      });
      clearIntent(key);
      setIsOffline(false);
      setOutboxEvents(previous => previous.map(item => (item.id === event.id ? updated : item)));
      onToast?.(phrase('Đã gửi lại thông báo ({0}).', codeLabel(event.event_type)));
    } catch (err) {
      if (err?.name !== 'AbortError') {
        setActionError({
          title: 'Chưa thể gửi lại thông báo',
          message: `${errorCopy(err)} (Hệ thống giữ nguyên mã chống trùng lặp cho lần thử tiếp theo)`,
          correlationId: err?.correlationId || '',
        });
        if (err?.code === 'ERR-NETWORK') setIsOffline(true);
      }
    } finally {
      setBusy(previous => ({ ...previous, [key]: false }));
    }
  };

  const unreadCount = useMemo(
    () => notifications.filter(item => (item.read_at === null || item.unread)).length,
    [notifications],
  );
  const workCount = notifications.filter(item => item.requires_work).length;

  const failedOutboxCount = useMemo(
    () => outboxEvents.filter(item => ['RETRY_SCHEDULED', 'DEAD_LETTER'].includes(item.delivery_status)).length,
    [outboxEvents],
  );

  const visibleNotifications = useMemo(() => {
    return notifications.filter(item => {
      const isUnread = item.read_at === null || item.unread;
      if (unreadOnly && !isUnread) return false;
      if (workOnly && !item.requires_work) return false;
      if (deliveryFilter === 'queued') return ['PENDING', 'PROCESSING'].includes(item.delivery_status);
      if (deliveryFilter === 'sent') return item.delivery_status === 'PUBLISHED';
      if (deliveryFilter === 'failed') return ['RETRY_SCHEDULED', 'DEAD_LETTER'].includes(item.delivery_status);
      return true;
    });
  }, [deliveryFilter, notifications, unreadOnly, workOnly]);

  const visibleOutboxEvents = useMemo(() => {
    return outboxEvents.filter(item => {
      if (outboxStatusFilter === 'queued') return ['PENDING', 'PROCESSING'].includes(item.delivery_status);
      if (outboxStatusFilter === 'sent') return item.delivery_status === 'PUBLISHED';
      if (outboxStatusFilter === 'failed') return ['RETRY_SCHEDULED', 'DEAD_LETTER'].includes(item.delivery_status);
      return true;
    });
  }, [outboxEvents, outboxStatusFilter]);

  return (
    <div className="desktop-page notifications-page">
      {isOffline && (
        <div className="notification-offline-banner" role="alert" aria-live="assertive">
          <WifiOff size={18} aria-hidden="true" />
          <div>
            <strong>{copyText("Mất kết nối tới máy chủ (Ngoại tuyến)")}</strong>
            <p>{copyText("Chưa thể gửi yêu cầu do mất kết nối. Khi mạng ổn định trở lại, bạn có thể bấm thử lại mà không lo gửi trùng thông báo.")}</p>
          </div>
          <button
            type="button"
            className="button-secondary"
            onClick={() => loadData()}
            disabled={loading}
          >
            <RefreshCw size={14} aria-hidden="true" />{copyText("Kiểm tra kết nối ")}</button>
        </div>
      )}

      <div className="page-heading">
        <div>
          <p className="eyebrow">{copyText("Hộp thư & Điều hành thông báo")}</p>
          <h1>{copyText("Thông báo")}</h1>
          <p role="status">
            {phrase("{0} thông báo chưa đọc", unreadCount)}</p>
          {asOf && <p className="helper-text" role="note">{copyText("Danh sách giới hạn bản ghi tạo trước ")}{new Intl.DateTimeFormat(messageLocale(), { dateStyle: 'short', timeStyle: 'short', timeZone: 'Asia/Ho_Chi_Minh' }).format(new Date(asOf))}{copyText("; trạng thái đọc/giao nhận là trạng thái hiện tại.")}</p>}
        </div>
        <div className="page-actions">
          <BrowserNotificationToggle accountKey={account?.workspaceKey || account?.accountId} />
          {asOf && onShowLive && <button type="button" className="button-secondary" onClick={onShowLive}>
            {copyText('Mở hộp thư hiện tại')}
          </button>}
          <button
            type="button"
            className="button-secondary"
            onClick={() => loadData()}
            disabled={loading}
            title={copyText("Tải lại dữ liệu thông báo từ máy chủ")}
          >
            <RefreshCw size={16} className={loading ? 'request-spinner' : ''} aria-hidden="true" />{copyText("Làm mới")}</button>
          {activeTab === 'inbox' && (
            <button
              type="button"
              className="button-secondary"
              onClick={handleMarkAllRead}
              disabled={unreadCount === 0 || busy.markAll || loading}
            >
              <CheckCheck size={18} aria-hidden="true" />
              {busy.markAll ? copyText("Đang cập nhật…") : copyText("Đánh dấu tất cả đã đọc")}
            </button>
          )}
        </div>
      </div>

      {actionError && (
        <div ref={errorRef} className="surface error-summary-banner" role="alert" tabIndex={-1}>
          <AlertCircle size={20} aria-hidden="true" />
          <div className="error-summary-content">
            <strong>{actionError.title}</strong>
            <p>{copyText(actionError.message)}</p>
            {actionError.correlationId && (
              <span className="helper-text">{phrase("Mã đối chiếu: {0}", actionError.correlationId)}</span>
            )}
          </div>
          <button
            type="button"
            className="button-text"
            onClick={() => setActionError(null)}
            aria-label={copyText("Đóng thông báo lỗi")}
          >{copyText("Đóng ")}</button>
        </div>
      )}

      {canManageOutbox && (
        <div className="notification-tabs-bar" role="tablist" aria-label={copyText("Phân hệ thông báo")}>
          <button
            type="button"
            role="tab"
            id="notification-inbox-tab"
            aria-controls={inboxPanelId}
            aria-selected={activeTab === 'inbox'}
            className={`tab-button ${activeTab === 'inbox' ? 'is-active' : ''}`}
            onClick={() => setActiveTab('inbox')}
          >
            <Inbox size={16} aria-hidden="true" />
            <span>{copyText("Hộp thư của tôi")}</span>
            {unreadCount > 0 && <span className="tab-badge">{unreadCount}</span>}
          </button>
          <button
            type="button"
            role="tab"
            id="notification-outbox-tab"
            aria-controls={outboxPanelId}
            aria-selected={activeTab === 'outbox'}
            className={`tab-button ${activeTab === 'outbox' ? 'is-active' : ''}`}
            onClick={() => setActiveTab('outbox')}
          >
            <Send size={16} aria-hidden="true" />
            <span>{copyText("Hàng đợi gửi thông báo và kênh gửi")}</span>
            {failedOutboxCount > 0 && (
              <span className="tab-badge tab-badge-rose">{phrase("{0} lỗi", failedOutboxCount)}</span>
            )}
          </button>
        </div>
      )}

      {loading && (
        <div className="surface request-state request-loading" role="status" aria-busy="true">
          <LoaderCircle className="request-spinner" size={24} aria-hidden="true" />
          <span>{copyText("Đang tải dữ liệu thông báo từ máy chủ…")}</span>
        </div>
      )}

      {error && !loading && (
        <div className="surface request-state request-error" role="alert">
          <AlertCircle size={24} aria-hidden="true" />
          <div>
            <strong>{copyText("Không thể tải thông báo")}</strong>
            <p>{errorCopy(error)}</p>
            {error?.correlationId && (
              <span className="helper-text">{phrase("Mã đối chiếu: {0}", error.correlationId)}</span>
            )}
          </div>
          <button type="button" className="button-secondary" onClick={() => loadData()}>
            <RefreshCw size={16} aria-hidden="true" />{copyText("Thử lại ")}</button>
        </div>
      )}

      {!loading && !error && activeTab === 'inbox' && (
        <section id={inboxPanelId} className="surface" role="tabpanel" aria-labelledby="notification-inbox-tab" aria-label={copyText("Danh sách thông báo")}>
          <div className="status-filters">
            <div className="filter-group">
              <button
                type="button"
                aria-pressed={!unreadOnly && !workOnly}
                className={!unreadOnly && !workOnly ? 'is-selected' : ''}
                onClick={() => { setUnreadOnly(false); setWorkOnly(false); }}
              >{copyText("Tất cả ")}<span>{notifications.length}</span>
              </button>
              <button
                type="button"
                aria-pressed={unreadOnly}
                className={unreadOnly ? 'is-selected' : ''}
                onClick={() => { setUnreadOnly(true); setWorkOnly(false); }}
              >{copyText("Chưa đọc ")}<span>{unreadCount}</span>
              </button>
              {(workCount > 0 || workOnly) && <button type="button" aria-pressed={workOnly}
                className={workOnly ? 'is-selected' : ''} onClick={() => { setUnreadOnly(false); setWorkOnly(true); }}>
                {copyText('Cần xử lý ')}<span>{workCount}</span>
              </button>}
            </div>
            <div className="filter-group delivery-status-filter">
              <span className="filter-label">{copyText("Kênh gửi:")}</span>
              <button
                type="button"
                className={`filter-chip ${deliveryFilter === 'all' ? 'is-active' : ''}`}
                onClick={() => setDeliveryFilter('all')}
              >{copyText("Tất cả ")}</button>
              <button
                type="button"
                className={`filter-chip ${deliveryFilter === 'queued' ? 'is-active' : ''}`}
                onClick={() => setDeliveryFilter('queued')}
              >{copyText("Chờ gửi ")}</button>
              <button
                type="button"
                className={`filter-chip ${deliveryFilter === 'sent' ? 'is-active' : ''}`}
                onClick={() => setDeliveryFilter('sent')}
              >{copyText("Đã gửi ")}</button>
              <button
                type="button"
                className={`filter-chip ${deliveryFilter === 'failed' ? 'is-active' : ''}`}
                onClick={() => setDeliveryFilter('failed')}
              >{copyText("Lỗi kênh ")}</button>
            </div>
          </div>

          <div className="notification-list">
            {visibleNotifications.map(item => {
              const isUnread = item.read_at === null || item.unread;
              const { title, body: detail } = notificationCopy(item, copyText("Chi tiết thông báo từ hệ thống."));
              const taskId = item.template_snapshot?.task_id || item.taskId;
              const technicalLabel = Object.hasOwn(technicalTemplates, item.template_code)
                && item.template_snapshot?.work_order_id ? technicalTemplates[item.template_code] : null;
              const finance = onOpenFinanceNotice && financeNotice(item);
              const isBusy = busy[`read:${item.id}`];

              return (
                <article
                  key={item.id}
                  className={`notification-row ${isUnread ? 'is-unread' : ''}`}
                >
                  <div className="notification-symbol">
                    <Bell size={20} aria-hidden="true" />
                  </div>
                  <div className="notification-content">
                    <div className="notification-title">
                      <div className="notification-header-line">
                        <h2>{title}</h2>
                        {item.requires_work && <span className="status-badge status-amber">{copyText('Cần xử lý')}</span>}
                        {!technicalLabel && !finance && item.delivery_status && <DeliveryBadge status={item.delivery_status} />}
                      </div>
                      <span className="notification-time">{formatTime(item.created_at || item.time)}</span>
                    </div>
                    <p>{detail}</p>
                    {finance && Number.isSafeInteger(finance.amount) && <p>{phrase(finance.amountLabel, money(finance.amount))}</p>}
                    {finance && Number.isSafeInteger(finance.reference) && Number.isSafeInteger(finance.increase) &&
                      <p>{phrase('Mức tham chiếu {0} · Tăng {1}', money(finance.reference), money(finance.increase))}</p>}
                    {item.template_snapshot?.requires_ack && <NotificationAcknowledgement key={item.id} client={client} row={item} onDone={() => loadData()} />}
                    {item.last_error && (
                      <div className="notification-error-box">
                        <AlertTriangle size={14} aria-hidden="true" />
                        <span>{phrase("Lỗi giao nhận: {0}", item.last_error)}</span>
                      </div>
                    )}
                    <div className="notification-controls">
                      {technicalLabel && <button type="button" className={item.requires_work ? 'button-primary' : 'button-text'}
                        onClick={() => setTechnicalNotice(item)}>
                        <ExternalLink size={14} aria-hidden="true" />{copyText(item.requires_work ? technicalLabel : 'Xem phiếu kỹ thuật')}
                      </button>}
                      {finance && <button type="button" className={item.requires_work ? 'button-primary' : 'button-text'} disabled={isBusy}
                        onClick={() => {
                          if (isUnread) void handleMarkRead(item, true);
                          onOpenFinanceNotice(finance.section, finance.id);
                        }}>
                        <ExternalLink size={14} aria-hidden="true" />{copyText(item.requires_work ? finance.action : finance.title)}
                      </button>}
                      {!technicalLabel && !finance && taskId && onOpen && (
                        <button
                          type="button"
                          className={item.requires_work ? 'button-primary' : 'button-text'}
                          onClick={() => onOpen(item)}
                        >
                          <ExternalLink size={14} aria-hidden="true" />
                          {copyText(appointmentTemplates[item.template_code] || 'Mở hồ sơ liên quan ')}
                        </button>
                      )}
                      {isUnread ? (
                        <button
                          type="button"
                          className="button-text"
                          onClick={() => handleMarkRead(item)}
                          disabled={isBusy}
                        >
                          <Check size={15} aria-hidden="true" />
                          {isBusy ? copyText("Đang cập nhật…") : copyText("Đánh dấu đã đọc")}
                        </button>
                      ) : (
                        <span className="helper-text">{copyText("Đã đọc (")}{formatTime(item.read_at)})</span>
                      )}
                    </div>
                  </div>
                </article>
              );
            })}

            {visibleNotifications.length === 0 && (
              <div className="empty-state">
                {workOnly ? (
                  <><CheckCheck size={36} aria-hidden="true" /><h2>{copyText('Không có việc cần xử lý trong thông báo')}</h2></>
                ) : unreadOnly ? (
                  <>
                    <CheckCheck size={36} aria-hidden="true" />
                    <h2>{copyText("Bạn đã đọc hết thông báo")}</h2>
                    <p>{copyText("Không có thông báo chưa đọc nào trong hộp thư phiên hiện tại.")}</p>
                    <button
                      type="button"
                      className="button-secondary"
                      onClick={() => setUnreadOnly(false)}
                    >{copyText("Xem tất cả thông báo ")}</button>
                  </>
                ) : (
                  <>
                    <Inbox size={36} aria-hidden="true" />
                    <h2>{copyText("Hộp thư trống")}</h2>
                    <p>{copyText("Chưa có thông báo nào được ghi nhận cho tài khoản trong site này.")}</p>
                    <button
                      type="button"
                      className="button-secondary"
                      onClick={() => loadData()}
                    >
                      <RefreshCw size={16} aria-hidden="true" />{copyText("Tải lại ")}</button>
                  </>
                )}
              </div>
            )}
          </div>
        </section>
      )}

      {!loading && !error && activeTab === 'outbox' && canManageOutbox && (
        <section id={outboxPanelId} className="surface outbox-panel" role="tabpanel" aria-labelledby="notification-outbox-tab" aria-label={copyText("Hàng đợi gửi thông báo và kênh gửi")}>
          <header className="outbox-header">
            <div>
              <h2>{copyText("Hàng đợi gửi thông báo và kênh gửi")}</h2>
            </div>
            <div className="filter-group">
              <button
                type="button"
                className={`filter-chip ${outboxStatusFilter === 'all' ? 'is-active' : ''}`}
                onClick={() => setOutboxStatusFilter('all')}
              >{phrase("Tất cả ({0}) ", outboxEvents.length)}</button>
              <button
                type="button"
                className={`filter-chip ${outboxStatusFilter === 'queued' ? 'is-active' : ''}`}
                onClick={() => setOutboxStatusFilter('queued')}
              >{copyText("Chờ gửi ")}</button>
              <button
                type="button"
                className={`filter-chip ${outboxStatusFilter === 'sent' ? 'is-active' : ''}`}
                onClick={() => setOutboxStatusFilter('sent')}
              >{copyText("Đã gửi ")}</button>
              <button
                type="button"
                className={`filter-chip ${outboxStatusFilter === 'failed' ? 'is-active' : ''}`}
                onClick={() => setOutboxStatusFilter('failed')}
              >{phrase("Gửi thất bại ({0}) ", failedOutboxCount)}</button>
            </div>
          </header>

          {outboxError ? (
            <div className="surface request-state request-error" role="alert" tabIndex={-1}>
              <AlertCircle size={24} aria-hidden="true" />
              <div>
                <strong>{copyText("Không thể tải hàng đợi gửi thông báo")}</strong>
                <p>{errorCopy(outboxError)}</p>
                {outboxError?.correlationId && <span className="helper-text">{phrase("Mã đối chiếu: {0}", outboxError.correlationId)}</span>}
              </div>
              <button type="button" className="button-secondary" onClick={() => loadData()}>
                <RefreshCw size={16} aria-hidden="true" />{copyText("Thử lại ")}</button>
            </div>
          ) : (
          <div className="billing-table-wrap">
            <table>
              <thead>
                <tr>
                  <th>{copyText("Sự kiện / Tài nguyên")}</th>
                  <th>{copyText("Trạng thái")}</th>
                  <th>{copyText("Lần thử")}</th>
                  <th>{copyText("Thời gian thử kế tiếp")}</th>
                  <th>{copyText("Lỗi gần nhất")}</th>
                  <th>{copyText("Thao tác")}</th>
                </tr>
              </thead>
              <tbody>
                {visibleOutboxEvents.map(event => {
                  const isRetryable = ['RETRY_SCHEDULED', 'DEAD_LETTER'].includes(event.delivery_status);
                  const isRetrying = busy[`retry:${event.id}`];

                  return (
                    <tr key={event.id}>
                      <td>
                        <strong>{codeLabel(event.event_type)}</strong>
                        <div className="billing-line">
                          {event.resource_type} · {copyText("Mã hồ sơ: ")}{event.resource_id?.slice?.(0, 8)}…
                        </div>
                        <div className="helper-text" title={phrase("Mã đối chiếu: {0}", event.correlation_id)}>{copyText("Mã đối chiếu: ")}{event.correlation_id?.slice?.(0, 8)}…
                        </div>
                      </td>
                      <td>
                        <DeliveryBadge status={event.delivery_status} />
                      </td>
                      <td>
                        <span>{event.attempt_count} / 3</span>
                      </td>
                      <td>
                        <span>{formatTime(event.next_attempt_at)}</span>
                      </td>
                      <td>
                        {event.last_error ? (
                          <span className="outbox-error-text" title={event.last_error}>
                            <AlertTriangle size={13} aria-hidden="true" />
                            {event.last_error}
                          </span>
                        ) : (
                          <span className="helper-text">—</span>
                        )}
                      </td>
                      <td>
                        {isRetryable ? (
                          <button
                            type="button"
                            className="button-secondary"
                            disabled={isRetrying}
                            onClick={() => handleRetryOutboxEvent(event)}
                            title={copyText("Gửi lại thông báo này")}
                          >
                            <RotateCcw
                              size={14}
                              className={isRetrying ? 'request-spinner' : ''}
                              aria-hidden="true"
                            />
                            {isRetrying ? copyText("Đang thử lại…") : copyText("Thử lại gửi")}
                          </button>
                        ) : (
                          <span className="helper-text">
                            {event.delivery_status === 'PUBLISHED' ? copyText("Đã hoàn tất") : copyText("Đang xử lý")}
                          </span>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>

            {visibleOutboxEvents.length === 0 && (
              <div className="empty-state">
                <Send size={36} aria-hidden="true" />
                <h2>{copyText("Chưa có thông báo trong hàng đợi")}</h2>
                <p>{copyText("Không tìm thấy thông báo nào phù hợp với bộ lọc hiện tại.")}</p>
              </div>
            )}
          </div>
          )}
        </section>
      )}
      {technicalNotice && <WorkOrderDetailDialog key={technicalNotice.id}
        id={technicalNotice.template_snapshot.work_order_id}
        assignmentId={technicalNotice.requires_work ? technicalNotice.template_snapshot.assignment_id : undefined}
        account={account} client={client}
        onOpened={() => {
          if (!technicalNotice.read_at && !busy[`read:${technicalNotice.id}`]) handleMarkRead(technicalNotice, true);
        }}
        onChange={() => loadData()} onClose={() => { setTechnicalNotice(null); loadData(); }} />}
    </div>
  );
}
