import React, { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { Building2, CalendarClock, ChevronDown, ClipboardList, Clock, Download, ExternalLink, FilePlus2, History, ImagePlus, PhoneIncoming, RotateCcw, Search, Send, Sparkles, Star, Eye, X, ZoomIn } from 'lucide-react';
import { rectsIntersect } from '../data/focusVisibility';
import { errorMessage, message as copyText, messageLocale, phrase } from '../preferences/messages.js';
import { playNotificationAlertSound, showBrowserNotification } from '../services/browserNotifications.js';
import { useRealtimeChannel } from '../services/useRealtimeChannel.js';
import { BrowserNotificationToggle } from './BrowserNotificationToggle';
import { CameraCaptureButton } from './CameraCaptureButton';
import { APPOINTMENT_STATUS_LABELS, formatAppointmentWindow } from './RepairAppointmentPanel';
import {
  SupportGlobalCallBar,
  SupportVoiceCall,
  SupportVoiceCallControls,
  makeSupportUuid,
  useIncomingRingtone,
  useSupportVoiceCall,
  withTimeoutSignal,
} from './SupportVoiceCall';
import './support-chat.css';

const LABEL = 'Nhắn tin với Chăm sóc khách hàng';
const VN_TIME_ZONE = 'Asia/Ho_Chi_Minh';
const STATUS = {
  queued: 'Đang chờ nhân viên tiếp nhận',
  assigned: 'Nhân viên đã tiếp nhận',
  closed: 'Cuộc trò chuyện đã kết thúc',
};
const REQUEST_STATUS_LABELS = {
  NEW: 'Mới tiếp nhận',
  TRIAGED: 'Đã phân loại',
  IN_PROGRESS: 'Đang xử lý',
  WAITING_INFO: 'Chờ bổ sung thông tin',
  RESOLVED: 'Đã xử lý',
  CLOSED: 'Đã đóng',
  CANCELLED: 'Đã hủy',
};
const ICON = '/messenger.png';
const MAX_CHAT_IMAGE_BYTES = 10 * 1024 * 1024;
const ACCEPTED_CHAT_IMAGE_MIMES = ['image/jpeg', 'image/png'];

function formatFileSize(bytes) {
  const size = Number(bytes || 0);
  if (size < 1024) return `${size} B`;
  if (size < 1024 * 1024) return `${Math.max(1, Math.round(size / 1024))} KB`;
  return `${(size / (1024 * 1024)).toFixed(1)} MB`;
}

function SupportChatAttachmentView({ client, side, chatId, sequence, attachment, onLoaded }) {
  const [attempt, setAttempt] = useState(1);
  const [state, setState] = useState({ loading: true, previewUrl: '', error: null });
  const [lightboxOpen, setLightboxOpen] = useState(false);
  const dialogRef = useRef(null);
  const closeButtonRef = useRef(null);
  const attachmentName = attachment?.original_name || copyText('Hình ảnh đính kèm');

  useEffect(() => {
    if (!chatId || !sequence) return undefined;
    const controller = new AbortController();
    let objectUrl = '';
    setState({ loading: true, previewUrl: '', error: null });
    client.downloadSupportChatAttachment(side, chatId, sequence, { signal: controller.signal })
      .then(({ blob }) => {
        if (controller.signal.aborted) return;
        objectUrl = URL.createObjectURL(blob);
        setState({ loading: false, previewUrl: objectUrl, error: null });
      })
      .catch(failure => {
        if (!controller.signal.aborted) {
          setState({ loading: false, previewUrl: '', error: failure });
        }
      });
    return () => {
      controller.abort();
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [attempt, chatId, client, sequence, side]);

  useEffect(() => {
    const element = dialogRef.current;
    if (!element) return undefined;
    const previousFocus = typeof document !== 'undefined' ? document.activeElement : null;
    if (lightboxOpen) {
      if (!element.open && typeof element.showModal === 'function') {
        element.showModal();
      }
      closeButtonRef.current?.focus({ preventScroll: true });
    } else if (element.open) {
      element.close();
    }
    return () => {
      if (element.open) element.close();
      if (lightboxOpen && previousFocus?.isConnected) {
        previousFocus.focus({ preventScroll: true });
      }
    };
  }, [lightboxOpen]);

  if (state.loading) {
    return <div className="support-chat-image-box is-loading" role="status">{copyText('Đang tải ảnh…')}</div>;
  }

  if (state.error || !state.previewUrl) {
    return <div className="support-chat-image-box is-error">
      <span>{errorMessage(state.error)}</span>
      <button type="button" className="support-chat-link" onClick={() => setAttempt(value => value + 1)}>
        {copyText('Tải lại ảnh')}
      </button>
    </div>;
  }

  return <div className="support-chat-image-box">
    <button
      type="button"
      className="support-chat-image-trigger"
      aria-label={phrase('Phóng to ảnh {0}', attachmentName)}
      onClick={() => setLightboxOpen(true)}
    >
      <img
        src={state.previewUrl}
        alt={attachmentName}
        className="support-chat-image-thumb"
        onLoad={onLoaded}
      />
      <span className="support-chat-image-zoom" aria-hidden="true">
        <ZoomIn size={14} />
      </span>
    </button>
    <div className="support-chat-image-meta">
      <span title={attachmentName}>{attachmentName}</span>
      {attachment?.size_bytes ? <span>{formatFileSize(attachment.size_bytes)}</span> : null}
      <a href={state.previewUrl} download={attachmentName} className="support-chat-link">
        <Download size={13} aria-hidden="true" />{copyText('Tải ảnh')}
      </a>
    </div>
    <dialog
      ref={dialogRef}
      className="support-chat-lightbox-dialog"
      aria-label={attachmentName}
      onCancel={event => {
        event.preventDefault();
        setLightboxOpen(false);
      }}
      onKeyDown={event => {
        if (event.key === 'Escape') {
          event.stopPropagation();
          event.preventDefault();
          setLightboxOpen(false);
        }
      }}
      onClick={event => {
        if (event.target === dialogRef.current) setLightboxOpen(false);
      }}
    >
      {lightboxOpen && (
        <div className="support-chat-lightbox-card">
          <header className="support-chat-lightbox-head">
            <strong>{attachmentName}</strong>
            <div className="support-chat-lightbox-actions">
              <a href={state.previewUrl} download={attachmentName} className="support-chat-secondary">
                <Download size={15} aria-hidden="true" />{copyText('Tải ảnh')}
              </a>
              <button
                ref={closeButtonRef}
                type="button"
                className="support-chat-secondary"
                aria-label={copyText('Đóng xem ảnh')}
                onClick={() => setLightboxOpen(false)}
              >
                <X size={16} aria-hidden="true" />{copyText('Đóng')}
              </button>
            </div>
          </header>
          <div className="support-chat-lightbox-body">
            <img src={state.previewUrl} alt={attachmentName} />
          </div>
        </div>
      )}
    </dialog>
  </div>;
}

const QUICK_REPLIES = [
  {
    id: 'billing',
    label: 'Hướng dẫn hóa đơn',
    text: 'Anh/chị có thể mở mục Công nợ và hóa đơn để xem chi tiết từng khoản phí và quét mã thanh toán trực tuyến.',
  },
  {
    id: 'technical',
    label: 'Chuyển kiểm tra kỹ thuật',
    text: 'Em đã ghi nhận tình trạng tại căn hộ và đang tạo phiếu yêu cầu để bộ phận kỹ thuật kiểm tra, hẹn giờ vào hỗ trợ.',
  },
  {
    id: 'parcel',
    label: 'Tra cứu bưu phẩm',
    text: 'Em đang kiểm tra danh sách bưu phẩm tại quầy lễ tân của tòa nhà và sẽ phản hồi anh/chị ngay trong ít phút.',
  },
  {
    id: 'call',
    label: 'Xin phép gọi thoại',
    text: 'Để trao đổi nhanh và rõ hơn, em xin phép gọi thoại trực tiếp trên cửa sổ này nhé.',
  },
];

function isValidSupportInbox(payload) {
  return Boolean(payload && typeof payload === 'object' && Array.isArray(payload.chats));
}

function formatChatTime(value, locale) {
  if (!value) return '';
  const parsed = new Date(value);
  if (Number.isNaN(parsed.valueOf())) return '';
  const now = new Date();
  const dayKey = date => new Intl.DateTimeFormat('en-CA', {
    timeZone: VN_TIME_ZONE,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).format(date);
  if (dayKey(parsed) === dayKey(now)) {
    return new Intl.DateTimeFormat(locale, {
      timeZone: VN_TIME_ZONE,
      hour: '2-digit',
      minute: '2-digit',
    }).format(parsed);
  }
  return new Intl.DateTimeFormat(locale, {
    timeZone: VN_TIME_ZONE,
    day: '2-digit',
    month: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  }).format(parsed);
}

function useChatRead(load, delay, { validate, keepInBackground = false } = {}) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [revision, setRevision] = useState(0);
  const validateRef = useRef(validate);
  useEffect(() => {
    validateRef.current = validate;
  }, [validate]);
  const refresh = useCallback(() => setRevision(value => value + 1), []);

  useEffect(() => {
    if (!delay || typeof document === 'undefined' || keepInBackground) return undefined;
    const onVisibility = () => {
      if (!document.hidden) setRevision(value => value + 1);
    };
    document.addEventListener('visibilitychange', onVisibility);
    return () => document.removeEventListener('visibilitychange', onVisibility);
  }, [delay, keepInBackground]);

  useEffect(() => {
    if (!delay) return undefined;
    const controller = new AbortController();
    let timer;
    let stopped = false;
    const read = async () => {
      if (stopped || controller.signal.aborted) return;
      if (!keepInBackground && typeof document !== 'undefined' && document.hidden) {
        timer = setTimeout(read, delay);
        return;
      }
      const scoped = withTimeoutSignal(controller.signal, 8000);
      try {
        const result = await load(scoped.signal);
        if (controller.signal.aborted) return;
        if (validateRef.current && !validateRef.current(result)) {
          stopped = true;
          return;
        }
        setData(result);
        setError(null);
      } catch (failure) {
        if (controller.signal.aborted) return;
        if (scoped.didTimeout()) {
          const timeoutErr = new Error('Yêu cầu tải dữ liệu hỗ trợ quá thời gian chờ.');
          timeoutErr.code = 'ERR-NETWORK';
          setError(timeoutErr);
          return;
        }
        if ([401, 403, 404, 409].includes(failure?.status)) setData(null);
        setError(failure);
        if ([401, 403, 404].includes(failure?.status)) {
          stopped = true;
          return;
        }
      } finally {
        scoped.cleanup();
        if (!controller.signal.aborted && !stopped) {
          timer = setTimeout(read, delay);
        }
      }
    };
    void read();
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [load, delay, revision, keepInBackground]);
  return { data, error, refresh };
}

function useChatAction() {
  const controllerRef = useRef(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  useEffect(() => () => controllerRef.current?.abort(), []);
  const run = async (operation, onSuccess, onFailure, timeoutMs = 15000) => {
    if (controllerRef.current) return;
    const controller = new AbortController();
    controllerRef.current = controller;
    const scoped = withTimeoutSignal(controller.signal, timeoutMs);
    setBusy(true);
    setError(null);
    try {
      const result = await operation(scoped.signal);
      if (!controller.signal.aborted) onSuccess?.(result);
    } catch (failure) {
      if (!controller.signal.aborted) {
        let reported = failure;
        if (scoped.didTimeout()) {
          reported = new Error('Yêu cầu gửi dữ liệu hỗ trợ quá thời gian chờ.');
          reported.code = 'ERR-NETWORK';
        }
        setError(reported);
        onFailure?.(reported);
      }
    } finally {
      scoped.cleanup();
      controllerRef.current = null;
      if (!controller.signal.aborted) setBusy(false);
    }
  };
  return { busy, error, clearError: () => setError(null), run };
}

function ChatError({ error, onRetry }) {
  if (!error) return null;
  return <div className="support-chat-error" role="alert">
    <span>{errorMessage(error)}</span>
    {onRetry && <button type="button" className="support-chat-link" onClick={onRetry}>{copyText('Thử lại')}</button>}
  </div>;
}

function senderDisplayLabel(item, side) {
  const isOwn = typeof item.is_own === 'boolean' ? item.is_own : item.sender === side;
  if (isOwn) return copyText('Bạn');
  if (item.sender === 'resident') {
    return item.sender_name || copyText('Cư dân');
  }
  if (side === 'staff' && item.sender_name) {
    return item.sender_name;
  }
  if (item.sender_name) {
    return phrase('Chăm sóc khách hàng · {0}', item.sender_name);
  }
  return copyText('Nhân viên Chăm sóc khách hàng');
}

function LinkedServiceRequestCard({ linked, side, onOpenServiceRequest }) {
  if (!linked) return null;
  const statusLabel = REQUEST_STATUS_LABELS[linked.status] || linked.status;
  const hasAppointment = Boolean(linked.appointment_status && linked.appointment_starts_at && linked.appointment_ends_at);
  const appointmentLabel = hasAppointment
    ? (APPOINTMENT_STATUS_LABELS[linked.appointment_status] || linked.appointment_status)
    : '';
  const actionLabel = side === 'resident'
    ? (hasAppointment ? 'Xem yêu cầu & lịch hẹn' : 'Xem yêu cầu')
    : 'Mở yêu cầu';
  return (
    <section className="support-linked-request-card" aria-label={copyText('Yêu cầu dịch vụ liên kết')}>
      <div className="support-linked-request-main">
        <div className="support-linked-request-head">
          <ClipboardList size={15} aria-hidden="true" />
          <strong>{linked.code}</strong>
          <span className="support-linked-status">{copyText(statusLabel)}</span>
        </div>
        <p className="support-linked-request-title">{linked.title}</p>
        {hasAppointment && (
          <p className="support-linked-request-appt">
            <CalendarClock size={14} aria-hidden="true" />
            <span>
              {copyText(appointmentLabel)} · {formatAppointmentWindow(linked.appointment_starts_at, linked.appointment_ends_at)}
            </span>
          </p>
        )}
      </div>
      {onOpenServiceRequest && (
        <button
          type="button"
          className="support-chat-secondary support-linked-request-btn"
          onClick={() => onOpenServiceRequest(linked)}
        >
          <ExternalLink size={14} aria-hidden="true" />
          {copyText(actionLabel)}
        </button>
      )}
    </section>
  );
}

function SupportChatCsatPanel({ client, chat, side, readOnly, onSubmitted }) {
  const [selectedScore, setSelectedScore] = useState(0);
  const [comment, setComment] = useState('');
  const csatAction = useChatAction();

  if (!chat || chat.status !== 'closed') return null;

  if (chat.csat_score) {
    return (
      <section className="support-csat-card is-submitted" aria-label={copyText('Đánh giá mức độ hài lòng')}>
        <div className="support-csat-summary">
          <strong>{copyText('Đánh giá hỗ trợ')}</strong>
          <span className="support-csat-stars-readonly" aria-label={phrase('{0} trên 5 sao', chat.csat_score)}>
            {[1, 2, 3, 4, 5].map(level => (
              <Star
                key={level}
                size={15}
                aria-hidden="true"
                className={level <= chat.csat_score ? 'is-filled' : ''}
              />
            ))}
            <b>{chat.csat_score}/5</b>
          </span>
        </div>
        {chat.csat_comment && <p className="support-csat-comment">{chat.csat_comment}</p>}
      </section>
    );
  }

  if (side !== 'resident' || readOnly || typeof client?.submitSupportChatCsat !== 'function') return null;

  const submitRating = event => {
    event.preventDefault();
    if (!selectedScore || csatAction.busy) return;
    void csatAction.run(
      signal => client.submitSupportChatCsat(chat.id, { score: selectedScore, comment }, { signal }),
      () => {
        onSubmitted?.(chat.id);
      },
    );
  };

  return (
    <form className="support-csat-card" onSubmit={submitRating} aria-label={copyText('Đánh giá mức độ hài lòng')}>
      <div className="support-csat-head">
        <strong>{copyText('Bạn hài lòng với phiên hỗ trợ này chứ?')}</strong>
        <div className="support-csat-stars" role="group" aria-label={copyText('Chọn số sao từ 1 đến 5')}>
          {[1, 2, 3, 4, 5].map(level => (
            <button
              key={level}
              type="button"
              className={`support-csat-star-btn${level <= selectedScore ? ' is-selected' : ''}`}
              aria-label={phrase('Đánh giá {0} sao', level)}
              aria-pressed={selectedScore === level}
              disabled={csatAction.busy}
              onClick={() => setSelectedScore(level)}
            >
              <Star size={18} aria-hidden="true" />
            </button>
          ))}
        </div>
      </div>
      <div className="support-csat-form-row">
        <input
          type="text"
          value={comment}
          maxLength={500}
          disabled={csatAction.busy}
          aria-label={copyText('Góp ý thêm cho Chăm sóc khách hàng')}
          placeholder={copyText('Góp ý ngắn cho Chăm sóc khách hàng (không bắt buộc)')}
          onChange={event => setComment(event.target.value)}
        />
        <button type="submit" className="support-chat-primary" disabled={!selectedScore || csatAction.busy}>
          {copyText(csatAction.busy ? 'Đang gửi…' : 'Gửi đánh giá')}
        </button>
      </div>
      <ChatError error={csatAction.error} />
    </form>
  );
}

function ChatThread({
  client,
  chat,
  side,
  unitId,
  enabled = true,
  readOnly = false,
  onChanged,
  onRead,
  onTimelineItems,
  onOpenServiceRequest,
  voiceEnabled,
  externalVoice,
  onVoiceActivity,
}) {
  const [draft, setDraft] = useState('');
  const [pendingImage, setPendingImage] = useState(null);
  const [fileError, setFileError] = useState('');
  const [dragOver, setDragOver] = useState(false);
  const [confirmingClose, setConfirmingClose] = useState(false);
  const [threadState, setThreadState] = useState({
    items: [],
    before: null,
    readSequence: 0,
    loaded: false,
    error: null,
  });
  const retry = useRef(null);
  const listRef = useRef(null);
  const composerRef = useRef(null);
  const fileInputRef = useRef(null);
  const atEnd = useRef(true);
  const latestSeqRef = useRef(0);
  const loadedRef = useRef(false);
  const markingReadSeqRef = useRef(0);
  const readAbortRef = useRef(null);
  const action = useChatAction();
  const chatId = chat?.id;
  const isClosed = chat?.status === 'closed';
  const path = chatId ? `/${side}/conversations/${chatId}` : '';
  const locale = messageLocale();

  const fetchMessages = useCallback(async (signal, forceFull = false) => {
    if (!chatId) return;
    try {
      if (!loadedRef.current || forceFull) {
        const result = await client.supportChat(`${path}/messages`, { signal });
        if (signal.aborted) return;
        const nextItems = Array.isArray(result.items) ? result.items : [];
        const maxSeq = nextItems.at(-1)?.sequence ?? 0;
        latestSeqRef.current = maxSeq;
        loadedRef.current = true;
        setThreadState({
          items: nextItems,
          before: result.before ?? null,
          readSequence: result.read_sequence ?? 0,
          loaded: true,
          error: null,
        });
      } else {
        let cursor = latestSeqRef.current;
        const collected = [];
        let latestReadSeq = null;
        let pages = 0;
        let hasMore = true;
        while (hasMore && pages < 5) {
          const result = await client.supportChat(`${path}/messages`, {
            after: cursor,
            signal,
          });
          if (signal.aborted) return;
          const batch = Array.isArray(result.items) ? result.items : [];
          if (result.read_sequence !== undefined && result.read_sequence !== null) {
            latestReadSeq = result.read_sequence;
          }
          if (batch.length === 0) break;
          collected.push(...batch);
          cursor = batch.at(-1).sequence;
          hasMore = result.has_more_after === true;
          pages += 1;
        }
        if (collected.length > 0) {
          latestSeqRef.current = cursor;
          setThreadState(previous => {
            const existing = new Set(previous.items.map(entry => entry.sequence));
            const merged = [...previous.items, ...collected.filter(entry => !existing.has(entry.sequence))];
            return {
              ...previous,
              items: merged,
              readSequence: latestReadSeq ?? previous.readSequence,
              error: null,
            };
          });
        } else {
          setThreadState(previous => (previous.error ? { ...previous, error: null } : previous));
        }
      }
    } catch (failure) {
      if (signal.aborted) return;
      setThreadState(previous => ({ ...previous, error: failure }));
      throw failure;
    }
  }, [chatId, client, path]);

  const [pollTrigger, setPollTrigger] = useState(0);
  const refreshMessages = useCallback(() => setPollTrigger(value => value + 1), []);
  const { connected: threadRealtimeConnected } = useRealtimeChannel(client, {
    enabled: Boolean(enabled && chatId && !isClosed),
    onEvent: event => {
      if ((event?.kind === 'support_chat' || event?.kind === 'support_call')
        && (!event.chat_id || event.chat_id === chatId)) {
        if (event.action === 'message' && event.actor_side === side) return;
        refreshMessages();
      }
    },
  });

  useEffect(() => {
    if (!enabled || !chatId || typeof document === 'undefined') return undefined;
    const onVisibility = () => {
      if (!document.hidden && !isClosed) setPollTrigger(value => value + 1);
    };
    document.addEventListener('visibilitychange', onVisibility);
    return () => document.removeEventListener('visibilitychange', onVisibility);
  }, [chatId, enabled, isClosed]);

  useEffect(() => {
    if (!enabled || !chatId) return undefined;
    if (isClosed && loadedRef.current) return undefined;
    const controller = new AbortController();
    let timer;
    let stopped = false;
    const pollMs = threadRealtimeConnected ? 25000 : 2500;
    const loop = async () => {
      if (stopped || controller.signal.aborted) return;
      if (typeof document !== 'undefined' && document.hidden && loadedRef.current) {
        if (!isClosed) timer = setTimeout(loop, pollMs);
        return;
      }
      const scoped = withTimeoutSignal(controller.signal, 8000);
      try {
        await fetchMessages(scoped.signal);
      } catch (failure) {
        if (!scoped.didTimeout() && [401, 403, 404].includes(failure?.status)) {
          stopped = true;
          return;
        }
      } finally {
        scoped.cleanup();
      }
      if (!controller.signal.aborted && !stopped && !isClosed) {
        timer = setTimeout(loop, pollMs);
      }
    };
    void loop();
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [chatId, enabled, fetchMessages, isClosed, pollTrigger, threadRealtimeConnected]);

  const items = threadState.items;
  const before = threadState.before;
  const newest = items.at(-1)?.sequence ?? 0;
  const canSend = enabled && !readOnly && chat?.status !== 'closed' && !(chat && !threadState.loaded && threadState.error);

  useEffect(() => {
    onTimelineItems?.(items);
  }, [items, onTimelineItems]);

  useEffect(() => () => {
    readAbortRef.current?.abort();
  }, [chatId]);

  useEffect(() => {
    if (!enabled || !chatId || readOnly || !newest) return;
    const knownRead = Math.max(threadState.readSequence || 0, markingReadSeqRef.current || 0);
    const hasUnreadFromOther = (chat?.unread_count ?? 0) > 0 || items.some(
      entry => entry.sequence > knownRead && !(typeof entry.is_own === 'boolean' ? entry.is_own : entry.sender === side),
    );
    if (!hasUnreadFromOther || newest <= markingReadSeqRef.current) return;
    const targetSequence = newest;
    markingReadSeqRef.current = targetSequence;
    readAbortRef.current?.abort();
    const controller = new AbortController();
    readAbortRef.current = controller;
    const scoped = withTimeoutSignal(controller.signal, 8000);
    client.supportChat(`${path}/read`, { body: { sequence: targetSequence }, signal: scoped.signal })
      .then(result => {
        if (controller.signal.aborted) return;
        setThreadState(previous => ({ ...previous, readSequence: result?.read_sequence ?? targetSequence }));
        onRead?.();
      })
      .catch(() => {
        if (markingReadSeqRef.current === targetSequence) {
          markingReadSeqRef.current = threadState.readSequence || 0;
        }
      })
      .finally(() => {
        scoped.cleanup();
      });
  }, [chat?.unread_count, chatId, client, enabled, items, newest, onRead, path, readOnly, side, threadState.readSequence]);

  useLayoutEffect(() => {
    if (enabled && atEnd.current && listRef.current) {
      listRef.current.scrollTop = listRef.current.scrollHeight;
    }
  }, [enabled, newest]);

  useEffect(() => () => {
    if (pendingImage?.previewUrl) {
      URL.revokeObjectURL(pendingImage.previewUrl);
    }
  }, [pendingImage]);

  const clearPendingImage = useCallback(() => {
    setPendingImage(null);
    setFileError('');
    if (fileInputRef.current) {
      fileInputRef.current.value = '';
    }
  }, []);

  const stageImageFile = useCallback(file => {
    if (!file) return;
    if (!ACCEPTED_CHAT_IMAGE_MIMES.includes(file.type) || file.size <= 0 || file.size > MAX_CHAT_IMAGE_BYTES) {
      setFileError(copyText('Chọn ảnh bằng chứng JPEG hoặc PNG hợp lệ, tối đa 10 MB.'));
      if (fileInputRef.current) {
        fileInputRef.current.value = '';
      }
      return;
    }
    setFileError('');
    retry.current = null;
    const fallbackName = file.type === 'image/jpeg' ? 'anh-chup.jpg' : 'anh-chup.png';
    const displayName = file.name || fallbackName;
    const previewUrl = URL.createObjectURL(file);
    setPendingImage({
      file,
      displayName,
      previewUrl,
      key: `${makeSupportUuid()}:${displayName}:${file.size}`,
    });
  }, []);

  const scrollToLatestIfPinned = useCallback(() => {
    if (enabled && atEnd.current && listRef.current) {
      listRef.current.scrollTop = listRef.current.scrollHeight;
    }
  }, [enabled]);

  const send = event => {
    event.preventDefault();
    const body = draft.trim();
    if (!canSend || action.busy) return;
    if (pendingImage) {
      const signature = `image:${pendingImage.key}:${body}`;
      if (retry.current?.signature !== signature) {
        retry.current = {
          signature,
          client_message_id: makeSupportUuid(),
          idempotency_key: `support-img-${makeSupportUuid()}`,
        };
      }
      const currentRetry = retry.current;
      void action.run(
        signal => client.uploadSupportChatImage(side, {
          unitId,
          chatId: chatId ?? null,
          clientMessageId: currentRetry.client_message_id,
          caption: body,
          file: pendingImage.file,
        }, {
          idempotencyKey: currentRetry.idempotency_key,
          signal,
        }),
        result => {
          retry.current = null;
          atEnd.current = true;
          setDraft('');
          clearPendingImage();
          refreshMessages();
          onChanged?.(result.chat_id);
        },
        failure => {
          if (failure?.status === 409) onChanged?.(chatId);
        },
        30000,
      );
      return;
    }
    if (!body) return;
    const signature = `text:${body}`;
    if (retry.current?.signature !== signature) {
      retry.current = {
        signature,
        body,
        client_message_id: makeSupportUuid(),
      };
    }
    const textPayload = {
      body: retry.current.body,
      client_message_id: retry.current.client_message_id,
    };
    const values = side === 'resident'
      ? { ...textPayload, unit_id: unitId, chat_id: chatId ?? null }
      : textPayload;
    const endpoint = side === 'resident' ? '/resident/messages' : `${path}/messages`;
    void action.run(
      signal => client.supportChat(endpoint, { body: values, signal }),
      result => {
        retry.current = null;
        atEnd.current = true;
        setDraft('');
        refreshMessages();
        onChanged?.(result.chat_id);
      },
      failure => {
        if (failure?.status === 409) onChanged?.(chatId);
      },
    );
  };

  const loadOlder = () => {
    if (!before || !chatId) return;
    void action.run(signal => client.supportChat(`${path}/messages`, { before, signal }), page => {
      const list = listRef.current;
      const height = list?.scrollHeight;
      atEnd.current = false;
      const olderPage = Array.isArray(page.items) ? page.items : [];
      setThreadState(previous => {
        const existing = new Set(previous.items.map(entry => entry.sequence));
        return {
          ...previous,
          items: [...olderPage.filter(entry => !existing.has(entry.sequence)), ...previous.items],
          before: page.before ?? null,
        };
      });
      requestAnimationFrame(() => {
        if (list && height) list.scrollTop += list.scrollHeight - height;
      });
    });
  };

  const applyQuickReply = snippet => {
    setDraft(previous => (previous.trim() ? `${previous.trim()} ${snippet}` : snippet));
    composerRef.current?.focus();
  };

  const handleCallEnded = useCallback(() => {
    refreshMessages();
    onChanged?.(chatId);
  }, [chatId, onChanged, refreshMessages]);

  const previousExternalCallRef = useRef('');
  useEffect(() => {
    const key = externalVoice?.call ? `${externalVoice.call.id}:${externalVoice.call.state}` : '';
    const previous = previousExternalCallRef.current;
    previousExternalCallRef.current = key;
    if (externalVoice?.call?.state === 'ended' && previous && !previous.endsWith(':ended')) {
      refreshMessages();
    }
  }, [externalVoice?.call, refreshMessages]);

  return <div className="support-chat-thread">
    {chat && voiceEnabled && !readOnly && (
      externalVoice !== undefined
        ? (externalVoice ? <SupportVoiceCallControls voice={externalVoice} /> : null)
        : <SupportVoiceCall
            client={client}
            chatId={chat.id}
            side={side}
            assigned={chat.status === 'assigned'}
            chatClosed={chat.status === 'closed'}
            visible={enabled}
            onActivity={onVoiceActivity}
            onCallEnded={handleCallEnded}
          />
    )}
    <LinkedServiceRequestCard
      linked={chat?.linked_service_request}
      side={side}
      onOpenServiceRequest={onOpenServiceRequest}
    />
    <div className="support-chat-messages" ref={listRef} onScroll={event => {
      const list = event.currentTarget;
      atEnd.current = list.scrollHeight - list.scrollTop - list.clientHeight < 32;
    }}>
      {before && <button type="button" className="support-chat-link" disabled={action.busy} onClick={loadOlder}>{copyText('Xem tin nhắn cũ hơn')}</button>}
      {chat && !threadState.loaded && !threadState.error && <p role="status">{copyText('Đang tải tin nhắn…')}</p>}
      {!chat && <p>{copyText('Gửi tin nhắn đầu tiên để nhân viên Chăm sóc khách hàng tiếp nhận.')}</p>}
      <div role="log" aria-label={copyText('Lịch sử tin nhắn')} aria-relevant="additions">
        {items.map(item => {
          if (item.message_kind === 'call_event' || item.message_kind === 'system') {
            return <div className={`support-chat-event is-${item.message_kind}`} key={item.sequence}>
              <span>{copyText(item.body)}</span>
              <time dateTime={item.created_at}>{formatChatTime(item.created_at, locale)}</time>
            </div>;
          }
          const isOwn = typeof item.is_own === 'boolean' ? item.is_own : item.sender === side;
          return <article className={`support-chat-message${isOwn ? ' is-own' : ''}${item.message_kind === 'image' ? ' has-image' : ''}`} key={item.sequence}>
            <span>{senderDisplayLabel(item, side)}</span>
            {item.message_kind === 'image' && chatId && (
              <SupportChatAttachmentView
                client={client}
                side={side}
                chatId={chatId}
                sequence={item.sequence}
                attachment={item.attachment}
                onLoaded={scrollToLatestIfPinned}
              />
            )}
            {item.body && <p>{item.body}</p>}
            <time dateTime={item.created_at}>{formatChatTime(item.created_at, locale)}</time>
          </article>;
        })}
      </div>
    </div>
    <ChatError error={threadState.error} onRetry={refreshMessages} />
    <ChatError error={action.error} />
    {fileError && <p role="alert" className="support-chat-error">{fileError}</p>}
    {canSend && side === 'staff' && (
      <div className="support-quick-replies" role="group" aria-label={copyText('Câu trả lời mẫu nhanh')}>
        {QUICK_REPLIES.map(template => (
          <button
            key={template.id}
            type="button"
            className="support-quick-chip"
            disabled={action.busy}
            onClick={() => applyQuickReply(copyText(template.text))}
          >
            {copyText(template.label)}
          </button>
        ))}
      </div>
    )}
    {canSend && pendingImage && (
      <div className="support-chat-staged-image" role="group" aria-label={copyText('Ảnh đính kèm chuẩn bị gửi')}>
        <img src={pendingImage.previewUrl} alt={pendingImage.displayName || pendingImage.file.name} width="44" height="44" />
        <div className="support-chat-staged-meta">
          <strong>{pendingImage.displayName || pendingImage.file.name}</strong>
          <span>{formatFileSize(pendingImage.file.size)}</span>
        </div>
        <button
          type="button"
          className="support-chat-secondary support-chat-icon-btn"
          disabled={action.busy}
          aria-label={copyText('Bỏ ảnh đã chọn')}
          onClick={clearPendingImage}
        >
          <X size={16} aria-hidden="true" />
        </button>
      </div>
    )}
    {canSend && <form
      className={`support-chat-compose${dragOver ? ' is-drag-over' : ''}`}
      onSubmit={send}
      onDragOver={event => {
        if (Array.from(event.dataTransfer?.types || []).includes('Files')) {
          event.preventDefault();
          if (!dragOver) setDragOver(true);
        }
      }}
      onDragLeave={event => {
        if (!event.currentTarget.contains(event.relatedTarget)) {
          setDragOver(false);
        }
      }}
      onDrop={event => {
        setDragOver(false);
        const dropped = event.dataTransfer?.files?.[0];
        if (dropped) {
          event.preventDefault();
          stageImageFile(dropped);
        }
      }}
    >
      <input
        ref={fileInputRef}
        type="file"
        accept="image/png,image/jpeg"
        hidden
        disabled={action.busy}
        onChange={event => {
          const picked = event.target.files?.[0];
          if (picked) stageImageFile(picked);
        }}
      />
      <button
        type="button"
        className="support-chat-secondary support-chat-icon-btn"
        disabled={action.busy}
        aria-label={copyText('Đính kèm ảnh')}
        title={copyText('Đính kèm ảnh (JPEG, PNG tối đa 10 MB)')}
        onClick={() => fileInputRef.current?.click()}
      >
        <ImagePlus size={18} aria-hidden="true" />
      </button>
      <CameraCaptureButton
        accept="image/png,image/jpeg"
        compact
        className="support-chat-secondary support-chat-icon-btn"
        disabled={action.busy}
        label="Chụp ảnh gửi hỗ trợ"
        onCapture={stageImageFile}
      />
      <textarea ref={composerRef} rows={2} value={draft} maxLength={4000} disabled={action.busy}
        aria-label={copyText('Nội dung tin nhắn')}
        placeholder={copyText(pendingImage ? 'Thêm chú thích cho ảnh (tùy chọn)…' : 'Nhập tin nhắn')}
        onChange={event => setDraft(event.target.value)}
        onPaste={event => {
          const itemsList = Array.from(event.clipboardData?.items || []);
          const imageItem = itemsList.find(entry => entry.kind === 'file' && entry.type.startsWith('image/'));
          if (imageItem) {
            const pastedFile = imageItem.getAsFile();
            if (pastedFile) {
              event.preventDefault();
              stageImageFile(pastedFile);
            }
          }
        }}
        onKeyDown={event => {
          if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing && event.keyCode !== 229) {
            event.preventDefault();
            event.currentTarget.form.requestSubmit();
          }
        }} />
      <button type="submit" className="support-chat-primary" disabled={action.busy || (!draft.trim() && !pendingImage)}>
        <Send size={16} aria-hidden="true" />{copyText(action.busy ? 'Đang gửi…' : 'Gửi')}
      </button>
    </form>}
    {chat && chat.status !== 'closed' && !readOnly && <div className="support-chat-thread-actions">
      {!confirmingClose ? (
        <button type="button" className="support-chat-link" disabled={action.busy}
          onClick={() => setConfirmingClose(true)}>
          {copyText('Kết thúc trò chuyện')}
        </button>
      ) : (
        <div className="support-chat-confirm-bar" role="group" aria-label={copyText('Xác nhận kết thúc trò chuyện')}>
          <span>{copyText('Kết thúc cuộc trò chuyện này?')}</span>
          <button
            type="button"
            className="support-voice-end"
            disabled={action.busy}
            onClick={() => action.run(
              signal => client.supportChat(`${path}/close`, { body: {}, signal }),
              result => {
                setConfirmingClose(false);
                onChanged?.(result.chat_id);
              },
              failure => {
                setConfirmingClose(false);
                if (failure?.status === 409) onChanged?.(chatId);
              },
            )}
          >
            {copyText('Xác nhận kết thúc')}
          </button>
          <button type="button" className="support-chat-secondary" disabled={action.busy}
            onClick={() => setConfirmingClose(false)}>
            {copyText('Giữ lại')}
          </button>
        </div>
      )}
    </div>}
    <SupportChatCsatPanel
      key={`${chat?.id || 'none'}:${chat?.csat_score || 0}`}
      client={client}
      chat={chat}
      side={side}
      readOnly={readOnly}
      onSubmitted={id => onChanged?.(id)}
    />
  </div>;
}

export function ResidentSupportChat({
  client,
  unitId,
  accountKey = '',
  open,
  onOpenChange,
  onCreateServiceRequest,
  onOpenServiceRequest,
  onOpenAssistant,
}) {
  const triggerRef = useRef(null);
  const headingRef = useRef(null);
  const panelRef = useRef(null);
  const [selectedId, setSelectedId] = useState('');
  const [voiceActive, setVoiceActive] = useState(false);
  const seenUnreadRef = useRef(null);
  const seenIncomingCallRef = useRef('');
  useEffect(() => {
    setSelectedId('');
    seenUnreadRef.current = null;
    seenIncomingCallRef.current = '';
  }, [unitId]);
  const load = useCallback(async signal => {
    const result = await client.supportChat(`/resident/${unitId}`, { signal });
    return result && typeof result === 'object' ? { ...result, _unitId: unitId } : result;
  }, [client, unitId]);
  const [watchBackground, setWatchBackground] = useState(false);
  const inboxRefreshRef = useRef(() => {});
  const { connected: realtimeConnected } = useRealtimeChannel(client, {
    enabled: Boolean(unitId && (open || watchBackground)),
    onEvent: event => {
      if ((event?.kind === 'support_chat' || event?.kind === 'support_call')
        && (!event.unit_id || event.unit_id === unitId)) {
        if (event.action === 'message' && event.actor_side === 'resident') return;
        inboxRefreshRef.current();
      }
    },
  });
  const inbox = useChatRead(
    load,
    unitId
      ? (open ? (realtimeConnected ? 25000 : 2500) : watchBackground ? (realtimeConnected ? 30000 : 4500) : 0)
      : 0,
    { validate: isValidSupportInbox, keepInBackground: voiceActive },
  );
  useEffect(() => {
    inboxRefreshRef.current = inbox.refresh;
  }, [inbox.refresh]);
  const scopedInboxData = inbox.data?._unitId === unitId ? inbox.data : null;
  const chats = scopedInboxData?.chats ?? [];
  const active = chats.find(entry => entry.status !== 'closed');
  const voiceEnabled = scopedInboxData?.voice_enabled === true;
  const hasStaffOnDuty = scopedInboxData?.has_staff_on_duty;
  const unreadTotal = Number(scopedInboxData?.unread_total || 0);
  const chat = selectedId === 'new' && !active ? null : chats.find(item => item.id === selectedId) ?? active ?? chats[0] ?? null;
  const showHistory = chats.length > 1 || (chats.length > 0 && !active);
  const historyDate = new Intl.DateTimeFormat(messageLocale(), {
    timeZone: VN_TIME_ZONE,
    dateStyle: 'short',
    timeStyle: 'short',
  });
  const voiceChat = useMemo(() => {
    if (!voiceEnabled) return null;
    if (chat && chat.status === 'assigned') return chat;
    if (active && active.status === 'assigned') return active;
    return chat ?? active ?? null;
  }, [active, chat, voiceEnabled]);

  const [pinnedVoiceChat, setPinnedVoiceChat] = useState(null);
  useEffect(() => {
    if (voiceActive && voiceChat) {
      setPinnedVoiceChat(voiceChat);
    } else if (!voiceActive) {
      setPinnedVoiceChat(null);
    }
  }, [voiceActive, voiceChat]);

  const livePinnedVoiceChat = useMemo(() => {
    if (!pinnedVoiceChat) return null;
    return chats.find(entry => entry.id === pinnedVoiceChat.id) ?? pinnedVoiceChat;
  }, [chats, pinnedVoiceChat]);

  const activeVoiceChat = livePinnedVoiceChat || voiceChat;
  const handleResidentVoiceEnded = useCallback(() => {
    inbox.refresh();
  }, [inbox.refresh]);

  const residentVoice = useSupportVoiceCall({
    client,
    chatId: activeVoiceChat?.id ?? '',
    side: 'resident',
    assigned: Boolean(activeVoiceChat && activeVoiceChat.status === 'assigned'),
    chatClosed: Boolean(activeVoiceChat && activeVoiceChat.status === 'closed'),
    visible: Boolean(
      (open && chat && activeVoiceChat && chat.id === activeVoiceChat.id)
      || activeVoiceChat?.incoming_call
      || activeVoiceChat?.active_call
    ),
    onActivity: setVoiceActive,
    onCallEnded: handleResidentVoiceEnded,
  });

  const voiceBadge = !open && (
    (active?.incoming_call || residentVoice.incoming)
      ? 'Có cuộc gọi đến'
      : voiceActive
        ? 'Cuộc gọi đang diễn ra'
        : ''
  );
  useIncomingRingtone(!open && active?.incoming_call && !residentVoice.incoming ? `resident-collapsed:${active.id}` : '');

  useEffect(() => {
    if (open || active) setWatchBackground(Boolean(active));
  }, [open, active]);

  useEffect(() => {
    const chatId = active?.id || activeVoiceChat?.id || '';
    const incomingId = (active?.incoming_call || residentVoice.incoming)
      ? `${chatId}:${residentVoice.call?.id || 'ringing'}`
      : '';
    if (incomingId && seenIncomingCallRef.current !== incomingId) {
      const upgradedPending = Boolean(
        residentVoice.call?.id
        && seenIncomingCallRef.current === `${chatId}:ringing`
      );
      seenIncomingCallRef.current = incomingId;
      if (upgradedPending) return;
      showBrowserNotification({
        accountKey: accountKey || unitId,
        title: copyText('Cuộc gọi thoại đến từ Chăm sóc khách hàng'),
        body: copyText('Nhấn để mở cửa sổ hỗ trợ và nghe máy.'),
        tag: `resident-call:${active?.id || unitId}`,
        force: true,
        sound: false,
        onClick: () => {
          if (active?.id) setSelectedId(active.id);
          onOpenChange(true);
        },
      });
    } else if (!incomingId) {
      seenIncomingCallRef.current = '';
    }
  }, [accountKey, active?.id, active?.incoming_call, activeVoiceChat?.id, onOpenChange, residentVoice.call?.id, residentVoice.incoming, unitId]);

  useEffect(() => {
    if (!scopedInboxData) return;
    if (seenUnreadRef.current === null) {
      seenUnreadRef.current = unreadTotal;
      return;
    }
    if (unreadTotal > seenUnreadRef.current) {
      playNotificationAlertSound();
      showBrowserNotification({
        accountKey: accountKey || unitId,
        title: copyText('Tin nhắn mới từ Chăm sóc khách hàng'),
        body: active?.last_message_preview || copyText('Bạn có tin nhắn hỗ trợ mới.'),
        tag: `resident-msg:${active?.id || unitId}`,
        onClick: () => {
          if (active?.id) setSelectedId(active.id);
          onOpenChange(true);
        },
      });
    }
    seenUnreadRef.current = unreadTotal;
  }, [accountKey, active?.id, active?.last_message_preview, onOpenChange, scopedInboxData, unitId, unreadTotal]);

  useEffect(() => {
    if (!open) return undefined;
    headingRef.current?.focus({ preventScroll: true });
    const viewport = window.visualViewport;
    const panel = panelRef.current;
    if (!panel) return undefined;
    const revealFocusedControl = ({ target }) => {
      if (voiceActive || active?.incoming_call || residentVoice.incoming) return;
      if (panel.contains(target) || document.querySelector('dialog[open]')) return;
      if (target.matches?.('button, input, select, textarea, a[href], [tabindex="0"]')
          && rectsIntersect(target.getBoundingClientRect(), panel.getBoundingClientRect())) onOpenChange(false);
    };
    const resize = () => {
      if (!viewport) return;
      panel.style.setProperty('--support-viewport-height', `${viewport.height}px`);
      panel.style.setProperty('--support-keyboard-offset', `${Math.max(0, window.innerHeight - viewport.height - viewport.offsetTop)}px`);
    };
    resize();
    viewport?.addEventListener('resize', resize);
    viewport?.addEventListener('scroll', resize);
    document.addEventListener('focusin', revealFocusedControl);
    return () => {
      viewport?.removeEventListener('resize', resize);
      viewport?.removeEventListener('scroll', resize);
      document.removeEventListener('focusin', revealFocusedControl);
    };
  }, [active?.incoming_call, onOpenChange, open, residentVoice.incoming, voiceActive]);

  const close = () => {
    onOpenChange(false);
    requestAnimationFrame(() => triggerRef.current?.focus({ preventScroll: true }));
  };

  const launcherAriaLabel = voiceBadge
    ? phrase('{0}. {1}', copyText(LABEL), copyText(voiceBadge))
    : !open && unreadTotal > 0
      ? phrase('{0} ({1} tin chưa đọc)', copyText(LABEL), unreadTotal)
      : copyText(LABEL);

  return <div className="resident-chat">
    <audio ref={residentVoice.audioRef} autoPlay playsInline />
    <button type="button" className="resident-chat-launcher" ref={triggerRef}
      aria-label={launcherAriaLabel}
      aria-expanded={open} aria-controls="resident-support-panel" onClick={() => {
        if (open) close();
        else {
          if (active?.incoming_call) setSelectedId(active.id);
          onOpenChange(true);
        }
      }}>
      <img src={ICON} alt="" width="48" height="48" decoding="async" />
      {!open && unreadTotal > 0 && (
        <span className="resident-unread-badge" aria-hidden="true">{unreadTotal > 99 ? '99+' : unreadTotal}</span>
      )}
      {voiceBadge && <span className="resident-voice-badge" aria-hidden="true">{copyText(voiceBadge)}</span>}
      <span className="assistant-launcher-label" aria-hidden="true">{copyText(LABEL)}</span>
    </button>
    <section className="resident-support-panel" id="resident-support-panel" ref={panelRef}
      role="dialog" aria-labelledby="resident-support-title" hidden={!open} onKeyDown={event => {
        if (event.key === 'Escape' && !event.nativeEvent.isComposing) {
          event.stopPropagation();
          close();
        }
      }}>
      <header className="support-chat-header">
        <img src={ICON} alt="" width="36" height="36" />
        <div className="support-chat-header-title">
          <h2 id="resident-support-title" ref={headingRef} tabIndex={-1}>{copyText('Chăm sóc khách hàng')}</h2>
          {chat && <p role="status">{copyText(STATUS[chat.status])}</p>}
        </div>
        <div className="support-chat-header-actions">
          <BrowserNotificationToggle accountKey={accountKey || unitId} compact className="support-chat-dismiss" />
          <button type="button" className="support-chat-dismiss" aria-label={copyText('Thu gọn cửa sổ nhắn tin')} onClick={close}>
            <ChevronDown size={22} aria-hidden="true" />
          </button>
        </div>
      </header>
      {!unitId && <p className="support-chat-state">{copyText('Chọn căn hộ đã liên kết để bắt đầu trò chuyện.')}</p>}
      {unitId && !scopedInboxData && !inbox.error && <p className="support-chat-state" role="status">{copyText('Đang mở kênh hỗ trợ…')}</p>}
      <ChatError error={inbox.error} onRetry={inbox.refresh} />
      {scopedInboxData && <div className="support-chat-resident-body">
        {chat?.status === 'assigned' && chat.assigned_staff_name && (
          <div className="support-chat-context-bar is-online">
            <span>{phrase('Nhân viên phụ trách: {0}', chat.assigned_staff_name)}</span>
          </div>
        )}
        {chat?.status === 'queued' && hasStaffOnDuty && chat.queue_position && (
          <div className="support-chat-context-bar is-queued">
            <Clock size={14} aria-hidden="true" />
            <span>{phrase('Vị trí chờ tiếp nhận tại tòa nhà: #{0}', chat.queue_position)}</span>
          </div>
        )}
        {hasStaffOnDuty === false && (!chat || chat.status === 'queued') && (
          <div className="support-chat-offduty-card">
            <p>{copyText('Hiện chưa có nhân viên Chăm sóc khách hàng đang trong ca trực. Tin nhắn của bạn vẫn được lưu vào hàng chờ.')}</p>
            {(onCreateServiceRequest || onOpenAssistant) && (
              <div className="support-chat-offduty-actions">
                {onCreateServiceRequest && (
                  <button type="button" className="support-chat-secondary" onClick={onCreateServiceRequest}>
                    <FilePlus2 size={15} aria-hidden="true" />{copyText('Gửi yêu cầu dịch vụ')}
                  </button>
                )}
                {onOpenAssistant && (
                  <button type="button" className="support-chat-secondary" onClick={onOpenAssistant}>
                    <Sparkles size={15} aria-hidden="true" />{copyText('Hỏi GreenAssistant')}
                  </button>
                )}
              </div>
            )}
          </div>
        )}
        {showHistory && <label className="support-chat-history">
          <span>{copyText('Cuộc trò chuyện')}</span>
          <select value={chat?.id ?? 'new'} disabled={voiceActive} onChange={event => setSelectedId(event.target.value)}>
            {!active && <option value="new">{copyText('Cuộc trò chuyện mới')}</option>}
            {chats.map(item => <option key={item.id} value={item.id}>{phrase('{0} · {1}',
              copyText(item.status === 'closed' ? 'Đã kết thúc' : 'Đang mở'),
              historyDate.format(new Date(item.created_at)))}</option>)}
          </select>
        </label>}
        <ChatThread key={`${unitId || 'none'}:${chat?.id ?? 'new'}`} client={client} chat={chat} unitId={unitId} side="resident"
          enabled={open} voiceEnabled={voiceEnabled}
          externalVoice={chat && activeVoiceChat && chat.id === activeVoiceChat.id ? residentVoice : null}
          onOpenServiceRequest={onOpenServiceRequest}
          onRead={inbox.refresh}
          onChanged={id => {
            if (id) setSelectedId(id);
            inbox.refresh();
          }} />
      </div>}
    </section>
  </div>;
}

function useStaffSupportController({
  client,
  accountKey = '',
  isActiveTab = true,
  refreshRevision = 0,
  onSupportCountChange,
  onJumpToSupport,
}) {
  const [selectedId, setSelectedId] = useState('');
  const [statusFilter, setStatusFilter] = useState('all');
  const [scopeMode, setScopeMode] = useState('mine');
  const [searchQuery, setSearchQuery] = useState('');
  const [voiceActive, setVoiceActive] = useState(false);
  const seenStaffAlertRef = useRef(null);
  const seenStaffCallRef = useRef('');
  const inboxRefreshRef = useRef(() => {});

  const loadInbox = useCallback(signal => client.supportChat('/staff/inbox', {
    params: {
      status: isActiveTab ? statusFilter : 'all',
      scope: isActiveTab ? scopeMode : 'mine',
      q: isActiveTab ? searchQuery.trim() : '',
    },
    signal,
  }), [client, isActiveTab, scopeMode, searchQuery, statusFilter]);

  const { connected: realtimeConnected } = useRealtimeChannel(client, {
    enabled: true,
    onEvent: event => {
      if (event?.kind === 'support_chat' || event?.kind === 'support_call') {
        inboxRefreshRef.current();
      }
    },
  });

  const pollDelay = realtimeConnected
    ? (isActiveTab || voiceActive ? 25000 : 30000)
    : (isActiveTab || voiceActive ? 3000 : 8000);
  const inbox = useChatRead(loadInbox, pollDelay, {
    validate: isValidSupportInbox,
    keepInBackground: voiceActive,
  });

  useEffect(() => {
    inboxRefreshRef.current = inbox.refresh;
  }, [inbox.refresh]);

  useEffect(() => {
    if (refreshRevision > 0) inbox.refresh();
  }, [inbox.refresh, refreshRevision]);

  const onDuty = inbox.data?.on_duty === true;
  const canHandle = inbox.data?.can_handle_chats !== false;
  const isSupervisor = inbox.data?.is_supervisor === true;
  const effectiveScope = inbox.data?.scope || scopeMode;
  const isSupervisionView = effectiveScope === 'supervision' || !canHandle;
  const chats = inbox.data?.chats ?? [];
  const assignedCount = Number(
    inbox.data?.active_assigned_count ?? chats.filter(entry => entry.status === 'assigned').length,
  );
  const selected = chats.find(entry => entry.id === selectedId)
    ?? chats.find(entry => entry.incoming_call)
    ?? chats[0]
    ?? null;

  useEffect(() => {
    if (!inbox.data) {
      onSupportCountChange?.(0);
      return;
    }
    const waiting = Number(inbox.data.waiting || 0);
    const unread = Number(inbox.data.unread_total || 0);
    const totalAttention = onDuty ? waiting + unread : waiting;
    onSupportCountChange?.(totalAttention);
    if (seenStaffAlertRef.current === null) {
      seenStaffAlertRef.current = totalAttention;
      return;
    }
    if (totalAttention > seenStaffAlertRef.current) {
      playNotificationAlertSound();
      showBrowserNotification({
        accountKey: accountKey || 'staff',
        title: copyText('Cập nhật hỗ trợ trực tiếp'),
        body: phrase('{0} cuộc đang chờ · {1} tin nhắn chưa đọc', waiting, unread),
        tag: 'staff-support-inbox',
        onClick: () => onJumpToSupport?.(),
      });
    }
    seenStaffAlertRef.current = totalAttention;
  }, [accountKey, inbox.data, onDuty, onJumpToSupport, onSupportCountChange]);

  useEffect(() => {
    if (!onDuty || !canHandle) return undefined;
    const controller = new AbortController();
    const beat = async () => {
      const scoped = withTimeoutSignal(controller.signal, 8000);
      try {
        const result = await client.supportChat('/staff/duty/heartbeat', {
          body: {},
          signal: scoped.signal,
        });
        if (!result?.on_duty && !controller.signal.aborted) inbox.refresh();
      } catch {
        if (!controller.signal.aborted) inbox.refresh();
      } finally {
        scoped.cleanup();
      }
    };
    const timer = setInterval(beat, 30000);
    const onVisibility = () => {
      if (typeof document !== 'undefined' && !document.hidden) void beat();
    };
    if (typeof document !== 'undefined') {
      document.addEventListener('visibilitychange', onVisibility);
    }
    return () => {
      controller.abort();
      clearInterval(timer);
      if (typeof document !== 'undefined') {
        document.removeEventListener('visibilitychange', onVisibility);
      }
    };
  }, [canHandle, client, inbox.refresh, onDuty]);

  const voiceTargetChat = useMemo(() => {
    if (isSupervisionView || inbox.data?.voice_enabled !== true) return null;
    if (selected && selected.status === 'assigned') return selected;
    return chats.find(entry => entry.incoming_call && entry.status === 'assigned') ?? selected ?? null;
  }, [chats, inbox.data?.voice_enabled, isSupervisionView, selected]);

  const [pinnedVoiceChat, setPinnedVoiceChat] = useState(null);
  useEffect(() => {
    if (voiceActive && voiceTargetChat) {
      setPinnedVoiceChat(voiceTargetChat);
    } else if (!voiceActive) {
      setPinnedVoiceChat(null);
    }
  }, [voiceActive, voiceTargetChat]);

  const livePinnedVoiceChat = useMemo(() => {
    if (!pinnedVoiceChat) return null;
    return chats.find(entry => entry.id === pinnedVoiceChat.id) ?? pinnedVoiceChat;
  }, [chats, pinnedVoiceChat]);

  const activeVoiceChat = livePinnedVoiceChat || voiceTargetChat;
  const handleVoiceEnded = useCallback(() => {
    inbox.refresh();
  }, [inbox.refresh]);

  const voice = useSupportVoiceCall({
    client,
    chatId: activeVoiceChat?.id ?? '',
    side: 'staff',
    assigned: Boolean(activeVoiceChat && activeVoiceChat.status === 'assigned'),
    chatClosed: Boolean(activeVoiceChat && activeVoiceChat.status === 'closed'),
    visible: Boolean(
      (isActiveTab && selected && activeVoiceChat && selected.id === activeVoiceChat.id)
      || activeVoiceChat?.incoming_call
      || activeVoiceChat?.active_call
    ),
    onActivity: setVoiceActive,
    onCallEnded: handleVoiceEnded,
  });

  useEffect(() => {
    const ringingChat = chats.find(entry => entry.incoming_call);
    const matchedCallId = ringingChat && voice.chatId === ringingChat.id ? voice.call?.id : '';
    const callKey = ringingChat ? `${ringingChat.id}:${matchedCallId || 'ringing'}` : '';
    if (ringingChat && seenStaffCallRef.current !== callKey) {
      const upgradedPending = Boolean(
        matchedCallId
        && seenStaffCallRef.current === `${ringingChat.id}:ringing`
      );
      seenStaffCallRef.current = callKey;
      if (upgradedPending) return;
      showBrowserNotification({
        accountKey: accountKey || 'staff',
        title: phrase('Cuộc gọi đến từ Căn hộ {0}', ringingChat.unit_number),
        body: ringingChat.resident_name || copyText('Cư dân đang gọi thoại hỗ trợ.'),
        tag: `staff-call:${ringingChat.id}`,
        force: true,
        sound: false,
        onClick: () => {
          setSelectedId(ringingChat.id);
          onJumpToSupport?.();
        },
      });
    } else if (!ringingChat) {
      seenStaffCallRef.current = '';
    }
  }, [accountKey, chats, onJumpToSupport, voice.call?.id, voice.chatId]);

  const otherIncomingChat = useMemo(() => {
    if (isSupervisionView || voice.localActive) return null;
    return chats.find(entry => entry.incoming_call && (!isActiveTab || entry.id !== selected?.id)) ?? null;
  }, [chats, isActiveTab, isSupervisionView, selected?.id, voice.localActive]);

  return {
    inbox,
    onDuty,
    canHandle,
    isSupervisor,
    isSupervisionView,
    scopeMode,
    setScopeMode,
    statusFilter,
    setStatusFilter,
    searchQuery,
    setSearchQuery,
    chats,
    assignedCount,
    selected,
    selectedId,
    setSelectedId,
    voice,
    voiceActive,
    activeVoiceChat,
    otherIncomingChat,
  };
}

function StaffSupportChatView({
  client,
  accountKey = '',
  state,
  standalone = false,
  onOpenUnit360,
  onCreateServiceRequest,
  onOpenServiceRequest,
}) {
  const {
    inbox,
    onDuty,
    canHandle,
    isSupervisor,
    isSupervisionView,
    scopeMode,
    setScopeMode,
    statusFilter,
    setStatusFilter,
    searchQuery,
    setSearchQuery,
    chats,
    assignedCount,
    selected,
    setSelectedId,
    voice,
    voiceActive,
    activeVoiceChat,
    otherIncomingChat,
  } = state;

  const action = useChatAction();
  const [confirmingReleaseId, setConfirmingReleaseId] = useState('');
  const [unitHistoryChatId, setUnitHistoryChatId] = useState('');
  const [unitHistoryState, setUnitHistoryState] = useState({ loading: false, items: [], error: null });
  const latestMessagesRef = useRef([]);
  const locale = messageLocale();

  useEffect(() => {
    setConfirmingReleaseId('');
    setUnitHistoryChatId('');
    setUnitHistoryState({ loading: false, items: [], error: null });
  }, [selected?.id]);

  const showUnitHistory = Boolean(selected && unitHistoryChatId === selected.id);

  useEffect(() => {
    if (!showUnitHistory || !selected?.unit_id) return undefined;
    const abortController = new AbortController();
    setUnitHistoryState({ loading: true, items: [], error: null });
    client.supportChat('/staff/inbox', {
      params: { scope: 'unit', unit_id: selected.unit_id, status: 'closed' },
      signal: abortController.signal,
    }).then(result => {
      if (abortController.signal.aborted) return;
      const closedItems = (result.chats || []).filter(entry => entry.id !== selected.id);
      setUnitHistoryState({ loading: false, items: closedItems, error: null });
    }).catch(failure => {
      if (!abortController.signal.aborted) {
        setUnitHistoryState({ loading: false, items: [], error: failure });
      }
    });
    return () => abortController.abort();
  }, [client, selected?.id, selected?.unit_id, showUnitHistory]);

  const runDutyOrClaim = (path, withIdempotency = false) => action.run(
    signal => client.supportChat(path, {
      body: {},
      idempotencyKey: withIdempotency ? `support-claim-${makeSupportUuid()}` : undefined,
      signal,
    }),
    result => {
      if (result?.chat_id) setSelectedId(result.chat_id);
      inbox.refresh();
    },
    failure => {
      if (failure?.status === 409) inbox.refresh();
    },
  );

  const releaseSelectedChat = () => {
    if (!selected) return;
    void action.run(
      signal => client.supportChat(`/staff/conversations/${selected.id}/release`, {
        body: {},
        signal,
      }),
      () => {
        setConfirmingReleaseId('');
        setSelectedId('');
        inbox.refresh();
      },
      failure => {
        setConfirmingReleaseId('');
        if (failure?.status === 409) inbox.refresh();
      },
    );
  };

  const openCreateRequestModal = () => {
    if (!selected || !onCreateServiceRequest) return;
    const recentTexts = latestMessagesRef.current
      .filter(entry => entry.message_kind !== 'system' && entry.message_kind !== 'call_event')
      .slice(-6)
      .map(entry => {
        const speaker = entry.sender === 'resident' ? 'Cư dân' : 'Chăm sóc khách hàng';
        const content = entry.message_kind === 'image'
          ? `[Hình ảnh: ${entry.attachment?.original_name || 'ảnh đính kèm'}]${entry.body ? ` ${entry.body}` : ''}`
          : entry.body;
        return `${speaker}: ${content}`;
      })
      .join('\n');
    const sourceChatImages = latestMessagesRef.current
      .filter(entry => entry.message_kind === 'image' && entry.attachment?.original_name)
      .slice(-10)
      .map(entry => ({
        sequence: entry.sequence,
        originalName: entry.attachment.original_name,
        sizeBytes: entry.attachment.size_bytes,
        caption: entry.body || '',
      }));
    const summaryText = recentTexts || selected.last_message_preview || '';
    onCreateServiceRequest({
      sourceChatId: selected.id,
      sourceChatImages,
      buildingId: selected.building_id || '',
      unitId: selected.unit_id || '',
      title: `Hỗ trợ căn hộ ${selected.unit_number}`.slice(0, 200),
      description: [
        `Nguồn tiếp nhận: Trò chuyện hỗ trợ trực tiếp · Căn hộ ${selected.unit_number}${selected.resident_name ? ` (${selected.resident_name})` : ''}`,
        summaryText ? `\nNội dung trao đổi:\n${summaryText}` : '',
      ].join('').slice(0, 4000),
    });
  };

  return <div className="desktop-page support-staff">
    {standalone && <audio ref={voice.audioRef} autoPlay playsInline />}
    {otherIncomingChat && (
      <SupportGlobalCallBar
        voice={voice}
        incomingChat={otherIncomingChat}
        onJumpToChat={id => setSelectedId(id)}
      />
    )}
    <header className="support-staff-header">
      <div>
        <h1>{copyText('Hỗ trợ trực tiếp')}</h1>
        {canHandle ? (
          <p role="status">{copyText(onDuty ? 'Đang trực' : 'Ngoài ca trực')}</p>
        ) : (
          <p role="status">{copyText('Chế độ giám sát (chỉ đọc)')}</p>
        )}
        {inbox.data && <p role="status">{phrase('{0} cuộc đang chờ trong phạm vi của bạn', inbox.data.waiting)}</p>}
      </div>
      <div className="support-staff-actions">
        <BrowserNotificationToggle accountKey={accountKey || 'staff'} className="support-chat-secondary" />
        {canHandle && isSupervisor && (
          <div className="support-scope-switch" role="group" aria-label={copyText('Chế độ xem hội thoại')}>
            <button
              type="button"
              className={scopeMode === 'mine' ? 'support-chat-primary' : 'support-chat-secondary'}
              disabled={voiceActive}
              onClick={() => setScopeMode('mine')}
            >
              {copyText('Của tôi')}
            </button>
            <button
              type="button"
              className={scopeMode === 'supervision' ? 'support-chat-primary' : 'support-chat-secondary'}
              disabled={voiceActive}
              onClick={() => setScopeMode('supervision')}
            >
              <Eye size={15} aria-hidden="true" />{copyText('Giám sát')}
            </button>
          </div>
        )}
        {canHandle && (
          <>
            <button
              type="button"
              className={onDuty ? 'support-chat-secondary' : 'support-chat-primary'}
              disabled={!inbox.data || action.busy}
              onClick={() => runDutyOrClaim(`/staff/duty/${onDuty ? 'stop' : 'start'}`)}
            >
              {copyText(onDuty ? 'Kết thúc ca trực' : 'Bắt đầu trực')}
            </button>
            <button
              type="button"
              className="support-chat-primary"
              disabled={!onDuty || !inbox.data?.waiting || assignedCount >= inbox.data.capacity || action.busy || voiceActive}
              onClick={() => runDutyOrClaim('/staff/claim', true)}
            >
              {copyText('Nhận cuộc tiếp theo')}
            </button>
          </>
        )}
      </div>
    </header>
    <ChatError error={inbox.error} onRetry={inbox.refresh} />
    <ChatError error={action.error} />
    {inbox.data && <div className="support-staff-layout">
      <aside aria-label={copyText('Danh sách trò chuyện')}>
        <div className="support-staff-aside-head">
          <p>
            {isSupervisionView
              ? phrase('Nhân viên đang trực: {0}', inbox.data.staff_on_duty_count ?? 0)
              : phrase('Đang phụ trách {0}/{1} cuộc', assignedCount, inbox.data.capacity)}
          </p>
          <div className="support-staff-filters" role="group" aria-label={copyText('Lọc trạng thái hội thoại')}>
            {[
              ['all', 'Tất cả'],
              ['open', 'Đang mở'],
              ['closed', 'Đã kết thúc'],
            ].map(([code, label]) => (
              <button
                key={code}
                type="button"
                className={`support-filter-pill${statusFilter === code ? ' is-selected' : ''}`}
                aria-pressed={statusFilter === code}
                onClick={() => setStatusFilter(code)}
              >
                {copyText(label)}
              </button>
            ))}
          </div>
          <label className="support-staff-search">
            <Search size={15} aria-hidden="true" />
            <input
              type="search"
              value={searchQuery}
              placeholder={copyText('Tìm căn hộ hoặc tên cư dân')}
              aria-label={copyText('Tìm căn hộ hoặc tên cư dân')}
              onChange={event => setSearchQuery(event.target.value)}
            />
          </label>
        </div>
        {chats.length === 0 && (
          <p className="support-staff-empty-list">{copyText('Chưa có cuộc trò chuyện phù hợp bộ lọc.')}</p>
        )}
        {chats.map(chat => (
          <button
            className={`support-staff-item${chat.incoming_call ? ' is-ringing' : ''}`}
            type="button"
            key={chat.id}
            aria-pressed={selected?.id === chat.id}
            disabled={voiceActive && selected?.id !== chat.id}
            onClick={() => setSelectedId(chat.id)}
          >
            <div className="support-staff-item-top">
              <strong>{phrase('Căn hộ {0}', chat.unit_number)}</strong>
              {chat.building_code && <small className="support-building-tag">{chat.building_code}</small>}
              {chat.linked_service_request && <small className="support-mini-badge is-request">{chat.linked_service_request.code}</small>}
              {chat.csat_score && <small className="support-mini-badge is-csat">★ {chat.csat_score}/5</small>}
              {chat.unread_count > 0 && <b className="support-unread-pill">{chat.unread_count}</b>}
            </div>
            {chat.resident_name && <span className="support-resident-name">{chat.resident_name}</span>}
            {chat.last_message_preview && <span className="support-last-preview">{chat.last_message_preview}</span>}
            <div className="support-staff-item-foot">
              <span>
                {chat.incoming_call && <PhoneIncoming size={13} aria-hidden="true" />}
                {copyText(chat.incoming_call ? 'Có cuộc gọi đến' : chat.active_call ? 'Đang gọi thoại' : STATUS[chat.status])}
              </span>
              {chat.last_message_at && <time dateTime={chat.last_message_at}>{formatChatTime(chat.last_message_at, locale)}</time>}
            </div>
          </button>
        ))}
      </aside>
      <section aria-label={copyText('Nội dung trò chuyện')} className="support-staff-thread">
        {selected ? <>
          <div className="support-thread-toolbar">
            <div>
              <h2>{phrase('Căn hộ {0}', selected.unit_number)}</h2>
              <p className="support-thread-subtitle">
                {[
                  selected.building_name || selected.building_code,
                  selected.resident_name,
                  isSupervisionView && selected.assigned_staff_name
                    ? phrase('Phụ trách: {0}', selected.assigned_staff_name)
                    : null,
                ].filter(Boolean).join(' · ')}
              </p>
            </div>
            <div className="support-thread-tools">
              {selected.unit_id && onOpenUnit360 && (
                <button type="button" className="support-chat-secondary" onClick={() => onOpenUnit360(selected.unit_id)}>
                  <Building2 size={15} aria-hidden="true" />{copyText('Xem hồ sơ căn hộ')}
                </button>
              )}
              {selected.unit_id && !selected.linked_service_request && onCreateServiceRequest && !isSupervisionView && (
                <button type="button" className="support-chat-secondary" onClick={openCreateRequestModal}>
                  <FilePlus2 size={15} aria-hidden="true" />{copyText('Tạo yêu cầu dịch vụ')}
                </button>
              )}
              {selected.linked_service_request && onOpenServiceRequest && (
                <button
                  type="button"
                  className="support-chat-secondary"
                  onClick={() => onOpenServiceRequest(selected.linked_service_request)}
                >
                  <ClipboardList size={15} aria-hidden="true" />
                  {phrase('Mở yêu cầu {0}', selected.linked_service_request.code)}
                </button>
              )}
              {selected.unit_id && (
                <button
                  type="button"
                  className="support-chat-secondary"
                  aria-expanded={showUnitHistory}
                  onClick={() => setUnitHistoryChatId(current => (current === selected.id ? '' : selected.id))}
                >
                  <History size={15} aria-hidden="true" />{copyText('Lịch sử căn hộ')}
                </button>
              )}
              {!isSupervisionView && selected.status === 'assigned' && !voiceActive && (
                confirmingReleaseId !== selected.id ? (
                  <button
                    type="button"
                    className="support-chat-secondary"
                    disabled={action.busy}
                    onClick={() => setConfirmingReleaseId(selected.id)}
                  >
                    <RotateCcw size={15} aria-hidden="true" />{copyText('Trả lại hàng chờ')}
                  </button>
                ) : (
                  <div className="support-release-confirm" role="group" aria-label={copyText('Xác nhận trả cuộc trò chuyện về hàng chờ')}>
                    <button type="button" className="support-chat-primary" disabled={action.busy} onClick={releaseSelectedChat}>
                      {copyText('Xác nhận trả hàng chờ')}
                    </button>
                    <button type="button" className="support-chat-secondary" disabled={action.busy} onClick={() => setConfirmingReleaseId('')}>
                      {copyText('Hủy')}
                    </button>
                  </div>
                )
              )}
            </div>
          </div>
          {showUnitHistory && (
            <section className="support-unit-history" aria-label={copyText('Lịch sử hội thoại đã kết thúc của căn hộ')}>
              <h3>{phrase('Hội thoại trước đây của Căn hộ {0}', selected.unit_number)}</h3>
              {unitHistoryState.loading && <p role="status">{copyText('Đang tải lịch sử căn hộ…')}</p>}
              <ChatError error={unitHistoryState.error} />
              {!unitHistoryState.loading && !unitHistoryState.error && unitHistoryState.items.length === 0 && (
                <p>{copyText('Căn hộ này chưa có cuộc trò chuyện đã kết thúc nào khác.')}</p>
              )}
              {unitHistoryState.items.length > 0 && (
                <ul>
                  {unitHistoryState.items.map(past => (
                    <li key={past.id}>
                      <div>
                        <strong>{formatChatTime(past.created_at, locale)}</strong>
                        {past.last_message_preview && <span>{past.last_message_preview}</span>}
                      </div>
                      <button
                        type="button"
                        className="support-chat-link"
                        disabled={voiceActive}
                        onClick={() => {
                          setStatusFilter('all');
                          setSelectedId(past.id);
                          setUnitHistoryChatId('');
                        }}
                      >
                        <ExternalLink size={14} aria-hidden="true" />{copyText('Xem lại')}
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          )}
          <ChatThread
            key={selected.id}
            client={client}
            chat={selected}
            side="staff"
            readOnly={isSupervisionView}
            onChanged={inbox.refresh}
            onRead={inbox.refresh}
            onTimelineItems={entries => { latestMessagesRef.current = entries; }}
            onOpenServiceRequest={onOpenServiceRequest}
            voiceEnabled={inbox.data.voice_enabled === true && !isSupervisionView}
            externalVoice={activeVoiceChat?.id === selected.id ? voice : null}
          />
        </> : <p>{copyText('Các cuộc bạn tiếp nhận sẽ xuất hiện tại đây.')}</p>}
      </section>
    </div>}
  </div>;
}

export function StaffSupportChat({
  client,
  accountKey = '',
  onOpenUnit360,
  onCreateServiceRequest,
  onOpenServiceRequest,
  refreshRevision = 0,
}) {
  const controller = useStaffSupportController({
    client,
    accountKey,
    isActiveTab: true,
    refreshRevision,
  });
  return (
    <StaffSupportChatView
      client={client}
      accountKey={accountKey}
      state={controller}
      standalone
      onOpenUnit360={onOpenUnit360}
      onCreateServiceRequest={onCreateServiceRequest}
      onOpenServiceRequest={onOpenServiceRequest}
    />
  );
}

export function StaffSupportHost({
  client,
  accountKey = '',
  isActiveTab,
  refreshRevision = 0,
  onSupportCountChange,
  onJumpToSupport,
  onOpenUnit360,
  onCreateServiceRequest,
  onOpenServiceRequest,
}) {
  const controller = useStaffSupportController({
    client,
    accountKey,
    isActiveTab,
    refreshRevision,
    onSupportCountChange,
    onJumpToSupport,
  });
  const activeUnitLabel = controller.activeVoiceChat
    ? phrase('Căn hộ {0}', controller.activeVoiceChat.unit_number)
    : '';

  const jumpToChat = id => {
    if (id) controller.setSelectedId(id);
    onJumpToSupport?.();
  };

  return <>
    <audio ref={controller.voice.audioRef} autoPlay playsInline />
    {!isActiveTab && (
      <SupportGlobalCallBar
        voice={controller.voice}
        unitLabel={activeUnitLabel}
        incomingChat={controller.otherIncomingChat}
        onJumpToChat={jumpToChat}
      />
    )}
    {isActiveTab && (
      <StaffSupportChatView
        client={client}
        accountKey={accountKey}
        state={controller}
        onOpenUnit360={onOpenUnit360}
        onCreateServiceRequest={onCreateServiceRequest}
        onOpenServiceRequest={onOpenServiceRequest}
      />
    )}
  </>;
}
