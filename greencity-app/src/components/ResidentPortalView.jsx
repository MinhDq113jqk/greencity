import { notificationCopy } from '../preferences/serverCopy.js';
import { errorMessage, messageLocale, codeLabel, message as copyText, phrase } from "../preferences/messages.js";
import { clearApartmentLink, initialApartmentLink, isResidentPaymentLink } from '../data/activationLinks.js';
import { LanguageSelect, ThemeToggle } from '../preferences/Preferences.jsx';
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowLeft, ArrowUpRight, Bell, BookOpen, Bot, Building2, CalendarClock, Car, CheckCircle2, CircleAlert,
  ClipboardList, FileCheck2, FileImage, FileText, FolderOpen, Home, Link2, LoaderCircle, LogOut, Paperclip, ReceiptText, RefreshCw,
  Search, Send, ShieldCheck, Sparkles, Store, UserRound, WalletCards, X,
} from 'lucide-react';
import { LazySection, lazyNamed } from './LazySection';
import { BrowserNotificationToggle } from './BrowserNotificationToggle';
import { CameraCaptureButton } from './CameraCaptureButton';
import { NotificationAcknowledgement } from './NotificationAcknowledgement';
import { GreenCityLogo } from './GreenCityLogo';
import { GreenPet } from './assistant/GreenPet';
import { GreenAssistantLauncher } from './assistant/GreenAssistantLauncher';
import { ResidentSupportChat } from './SupportChat';
import { ASSISTANT_STORAGE_KEY } from '../data/assistantStore';
import { getResidentFallbackQuickPrompts } from '../data/assistantQuickPrompts';
import { normalizeSearch } from '../data/searchUtils';
import { playNotificationAlertSound, showBrowserNotification } from '../services/browserNotifications.js';
import { useRealtimeChannel } from '../services/useRealtimeChannel.js';
import { ResidentProfilePanel, RequestConversation, State, money, usePortalData } from './PortalPanels';
import { RequestPhoto } from './RequestPhoto';
import { ResidentRepairAppointmentPanel, formatAppointmentWindow } from './RepairAppointmentPanel';
import { DraftTranslationBar, TranslatedRecord } from './TranslationControls';
import { ResidentOverview } from './ResidentOverview';

const PropertyWorkflowPanel = lazyNamed(() => import('./PropertyWorkflowPanel'), 'PropertyWorkflowPanel');
const ReceivablePanel = lazyNamed(() => import('./FinancialControlPanel'), 'ReceivablePanel');
const GroundedAssistantPanel = lazyNamed(() => import('./SadExtensionPanels'), 'GroundedAssistantPanel');
const AiOperationsHub = lazyNamed(() => import('./AiOperationsHub'), 'AiOperationsHub');
const ResidentRegistrationWorkspace = lazyNamed(() => import('./ResidentRegistration'), 'ResidentRegistrationWorkspace');
const DossiersPanel = lazyNamed(() => import('./PortalPanels'), 'DossiersPanel');
const VehiclesPanel = lazyNamed(() => import('./PortalPanels'), 'VehiclesPanel');
const BookingsPanel = lazyNamed(() => import('./PortalPanels'), 'BookingsPanel');
const ServicesPanel = lazyNamed(() => import('./PortalExtraPanels'), 'ServicesPanel');
const PaymentsPanel = lazyNamed(() => import('./PortalExtraPanels'), 'PaymentsPanel');
const DepositsPanel = lazyNamed(() => import('./PortalExtraPanels'), 'DepositsPanel');
const DocumentsPanel = lazyNamed(() => import('./PortalExtraPanels'), 'DocumentsPanel');
const ContentPanel = lazyNamed(() => import('./PortalExtraPanels'), 'ContentPanel');
const SettingsPanel = lazyNamed(() => import('./PortalExtraPanels'), 'SettingsPanel');
const InvoiceDownloads = lazyNamed(() => import('./PortalExtraPanels'), 'InvoiceDownloads');
const ResidentCommercialPanel = lazyNamed(() => import('./ResidentCommercialPanel'), 'ResidentCommercialPanel');

const STATUS_LABELS = {
  NEW: 'Mới tiếp nhận',
  TRIAGED: 'Đã phân loại',
  IN_PROGRESS: 'Đang xử lý',
  WAITING_INFO: 'Chờ bổ sung thông tin',
  RESOLVED: 'Đã xử lý',
  CLOSED: 'Đã đóng',
  CANCELLED: 'Đã hủy',
};

const RESIDENT_REQUEST_FILTERS = [
  ['ALL', 'Tất cả'],
  ['WAITING_INFO', 'Chờ bổ sung'],
  ['ACTIVE', 'Đang xử lý'],
  ['DONE', 'Đã kết thúc'],
];

const DEFAULT_REQUEST_FILTER = { status: 'ALL', query: '' };

function matchesResidentRequestFilter(item, statusFilter) {
  if (statusFilter === 'WAITING_INFO') return item.status === 'WAITING_INFO';
  if (statusFilter === 'ACTIVE') return ['NEW', 'TRIAGED', 'IN_PROGRESS', 'RESOLVED'].includes(item.status);
  if (statusFilter === 'DONE') return ['CLOSED', 'CANCELLED'].includes(item.status);
  return true;
}

const STATUS_CLASS = {
  NEW: 'resident-status-new',
  TRIAGED: 'resident-status-triaged',
  IN_PROGRESS: 'resident-status-progress',
  WAITING_INFO: 'resident-status-waiting',
  RESOLVED: 'resident-status-resolved',
  CLOSED: 'resident-status-resolved',
  CANCELLED: 'resident-status-cancelled',
};

const PRIORITY_LABELS = { LOW: 'Thấp', MEDIUM: 'Trung bình', HIGH: 'Cao', URGENT: 'Khẩn cấp' };
const REQUEST_PROGRESS = {
  NEW: ['Đã gửi phản ánh', 'Yêu cầu đang chờ Ban quản lý tiếp nhận.'],
  TRIAGED: ['Đã tiếp nhận phản ánh', 'Ban quản lý đã phân loại và đang sắp xếp xử lý.'],
  IN_PROGRESS: ['Đang xử lý phản ánh', 'Ban quản lý đang theo dõi việc xử lý yêu cầu.'],
  WAITING_INFO: ['Chờ bạn bổ sung thông tin', 'Bạn có thể trả lời yêu cầu bổ sung ngay bên dưới.'],
  RESOLVED: ['Đã xử lý xong', 'Ban quản lý đang hoàn tất hồ sơ yêu cầu.'],
  CLOSED: ['Đã đóng yêu cầu', 'Bạn có thể xem các mốc đã ghi nhận trong lịch sử xử lý.'],
  CANCELLED: ['Yêu cầu đã hủy', 'Xem lịch sử xử lý để biết các mốc đã ghi nhận.'],
};
const TECHNICAL_PROGRESS = {
  PREPARING: ['Đang chuẩn bị xử lý', 'Phiếu giao việc đã được lập và đang chờ phân công.'],
  WAITING_ACK: ['Đang chờ kỹ thuật viên nhận việc', 'Trưởng kỹ thuật đã gửi phân công.'],
  ASSIGNED: ['Kỹ thuật viên đã nhận việc', 'Công việc đang chờ bắt đầu.'],
  PROCESSING: REQUEST_PROGRESS.IN_PROGRESS,
  ON_HOLD: ['Công việc đang tạm dừng', 'Ban quản lý đang theo dõi việc xử lý yêu cầu.'],
  WAITING_ACCEPTANCE: ['Đang chờ nghiệm thu', 'Kỹ thuật viên đã gửi kết quả để kiểm tra.'],
};
const RECHECK_PROGRESS = {
  PREPARING: ['Chờ phân công kiểm tra lại', 'Trưởng kỹ thuật sẽ chọn người phụ trách.'],
  ASSIGNED: ['Kỹ thuật viên đã nhận phiếu kiểm tra lại', 'Kỹ thuật viên đang chuẩn bị kiểm tra.'],
  PROCESSING: ['Đang kiểm tra lại', 'Kỹ thuật viên đang kiểm tra sự cố bạn vừa phản ánh.'],
  RECHECK_COMPLETE: ['Chờ công bố kết quả mới', 'Kết quả kiểm tra lại đã được nghiệm thu.'],
  RECHECK_CANCELLED: ['Chờ điều phối lại', 'Chăm sóc khách hàng sẽ chuyển phiếu kiểm tra lại thay thế.'],
};

const formatVnd = value => new Intl.NumberFormat(messageLocale(), {
  style: 'currency', currency: 'VND', maximumFractionDigits: 0,
}).format(Number(value || 0));
const formatTime = value => value ? new Intl.DateTimeFormat(messageLocale(), {
  dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Ho_Chi_Minh',
}).format(new Date(value)) : '—';
const formatDate = value => value ? new Intl.DateTimeFormat(messageLocale(), {
  dateStyle: 'medium',
}).format(new Date(`${value}T00:00:00`)) : '—';
const idempotencyKey = prefix => globalThis.crypto?.randomUUID?.()
  ? `${prefix}-${globalThis.crypto.randomUUID()}`
  : `${prefix}-${Date.now()}`;
const errorText = error => errorMessage(error) + (error?.correlationId ? phrase(" · Mã đối chiếu: {0}", error.correlationId) : "");

function RequestStatus({ status }) {
  return <span className={`resident-status ${STATUS_CLASS[status] || ''}`}>{copyText(STATUS_LABELS[status]) || codeLabel(status)}</span>;
}

export function resolveResidentRequestHandler(item) {
  if (!item) return '';
  if (item.resident_recheck?.state === 'PENDING') return 'Chăm sóc khách hàng (đang xem lại)';
  if (item.status === 'WAITING_INFO') return 'Bạn cần bổ sung thông tin';
  if (item.status === 'NEW') return 'Chăm sóc khách hàng (chờ tiếp nhận)';
  if (item.status === 'TRIAGED') return 'Ban quản lý (đang sắp xếp xử lý)';
  if (item.status === 'IN_PROGRESS') {
    if (item.resident_recheck?.state === 'REDISPATCH'
      || (item.resident_recheck?.state === 'ACCEPTED' && !item.resident_recheck?.work_order_id)) {
      return 'Chăm sóc khách hàng';
    }
    if (['PREPARING', 'WAITING_ACK', 'WAITING_ACCEPTANCE'].includes(item.technical_stage)) {
      return 'Trưởng bộ phận Kỹ thuật';
    }
    if (['ASSIGNED', 'PROCESSING', 'ON_HOLD'].includes(item.technical_stage)) {
      return 'Bộ phận Kỹ thuật';
    }
    return 'Ban quản lý';
  }
  if (item.status === 'RESOLVED') {
    return item.can_confirm !== false
      ? 'Bạn (xác nhận kết quả) · Ban quản lý'
      : 'Ban quản lý (hoàn tất hồ sơ)';
  }
  if (item.status === 'CLOSED') {
    return item.csat_score == null ? 'Đã hoàn tất · Chờ bạn đánh giá' : 'Đã hoàn tất';
  }
  if (item.status === 'CANCELLED') return 'Yêu cầu đã hủy';
  return 'Ban quản lý';
}

export function resolveResidentNextAction(item) {
  if (!item) return null;
  if (item.status === 'WAITING_INFO') return { target: 'conversation', label: 'Bổ sung thông tin ngay' };
  if (!['CLOSED', 'CANCELLED'].includes(item.status) && item.repair_appointment?.status === 'PROPOSED') {
    return { target: 'appointment', label: 'Xác nhận lịch hẹn sửa chữa' };
  }
  if (item.status === 'RESOLVED' && item.resident_recheck?.state !== 'PENDING') {
    return { target: 'conversation', label: 'Xem và xác nhận kết quả' };
  }
  if (item.status === 'CLOSED' && item.resident_recheck?.state !== 'PENDING' && item.csat_score == null) {
    return { target: 'conversation', label: 'Đánh giá chất lượng xử lý' };
  }
  if (item.status === 'NEW') return { target: 'edit', label: 'Chỉnh sửa phản ánh' };
  if (['TRIAGED', 'IN_PROGRESS'].includes(item.status) || item.resident_recheck?.state === 'PENDING') {
    return { target: 'refresh', label: 'Làm mới tiến độ' };
  }
  return null;
}

const recheckMessages = {
  PENDING: 'Chăm sóc khách hàng đang xem lại',
  ACCEPTED: 'Chăm sóc khách hàng đã chuyển yêu cầu sang tiếp tục xử lý',
  CLOSED: 'Chăm sóc khách hàng đã xem lại và giữ kết quả',
  REDISPATCH: 'Phiếu kiểm tra lại đã hủy',
};

function ResidentRecheck({ client, request, onRefresh }) {
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState('');
  const [photo, setPhoto] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const intent = useRef(null);
  const pending = useRef(null);
  const recheck = request.resident_recheck;
  const photoId = recheck?.photo_id;
  const loadPhoto = useCallback(signal =>
    client.downloadResidentRequestEvidence(request.id, photoId, { signal }), [client, request.id, photoId]);
  useEffect(() => () => pending.current?.abort(), []);

  const submit = async event => {
    event.preventDefault();
    if (pending.current || reason.trim().length < 3) return;
    intent.current ??= globalThis.crypto.randomUUID();
    const controller = new AbortController();
    pending.current = controller;
    setBusy(true);
    setError(null);
    try {
      await client.requestResidentRecheck(request.id, { expected_version: request.version, reason: reason.trim(), photo },
        { idempotencyKey: intent.current, signal: controller.signal });
      if (!controller.signal.aborted) {
        setOpen(false);
        onRefresh();
      }
    } catch (caught) {
      if (!controller.signal.aborted) setError(caught);
    } finally {
      pending.current = null;
      if (!controller.signal.aborted) setBusy(false);
    }
  };

  const canSubmit = request.status === 'CLOSED' ? recheck?.state !== 'PENDING'
    : request.status === 'RESOLVED' && (!recheck || recheck.state === 'CLOSED');
  if (!canSubmit && !recheck) return null;
  return <div className="resident-recheck">
    {recheck && <div>
      <strong role="status">{copyText(recheckMessages[recheck.state])}</strong>
      <p>{recheck.message}</p>
      {recheck.review_note && <p>{recheck.review_note}</p>}
      {photoId && <RequestPhoto key={photoId} load={loadPhoto} label="Xem ảnh đã gửi" description="Ảnh sự cố còn lại" />}
    </div>}
    {canSubmit && !open && <button type="button" className="button-secondary" onClick={() => setOpen(true)}>
      {copyText('Vẫn còn sự cố')}
    </button>}
    {canSubmit && open && <form className="resident-recheck-form" onSubmit={submit}>
      <label>{copyText('Sự cố còn lại')}<textarea autoFocus value={reason} onChange={event => {
        setReason(event.target.value);
        intent.current = null;
      }} rows={3} maxLength={2000} minLength={3} required disabled={busy} /></label>
      <label>{copyText('Ảnh sự cố (không bắt buộc)')}
        <div className="field-upload-controls">
          <input type="file" accept="image/png,image/jpeg" disabled={busy} onChange={event => {
            setPhoto(event.target.files?.[0] || null);
            intent.current = null;
          }} />
          <CameraCaptureButton accept="image/png,image/jpeg" disabled={busy} onCapture={file => {
            setPhoto(file);
            intent.current = null;
          }} />
        </div>
      </label>
      {photo && <p className="field-selected-file" role="status">{phrase('Đã chọn ảnh: {0}', photo.name)}</p>}
      <p>{copyText('Một ảnh PNG hoặc JPEG, tối đa 10 MB.')}</p>
      {error && <p role="alert">{errorText(error)}</p>}
      <div className="resident-recheck-actions">
        <button type="submit" className="button-primary" disabled={busy || reason.trim().length < 3}>
          {copyText(busy ? 'Đang gửi…' : 'Gửi cho Chăm sóc khách hàng')}
        </button>
        <button type="button" className="button-text" disabled={busy} onClick={() => {
          setOpen(false);
          setPhoto(null);
          setError(null);
          intent.current = null;
        }}>{copyText('Đóng biểu mẫu')}</button>
      </div>
    </form>}
  </div>;
}

function ResidentPublishedPhoto({ client, requestId, photoId }) {
  const loadPhoto = useCallback(signal =>
    client.downloadResidentRequestEvidence(requestId, photoId, { signal }), [client, requestId, photoId]);
  return <RequestPhoto load={loadPhoto} label="Xem ảnh kết quả" description="Ảnh kết quả xử lý do Ban quản lý chia sẻ" />;
}

function ResidentResultHistory({ client, request }) {
  if (!request.previous_results?.length) return null;
  return <details className="resident-subsection">
    <summary>{copyText('Kết quả các lần trước')}</summary>
    <ol className="resident-previous-results">
      {request.previous_results.map(result => <li key={result.id}>
        <time dateTime={result.published_at}>{formatTime(result.published_at)}</time>
        {result.summary && <p>{result.summary}</p>}
        {result.photo_id && <ResidentPublishedPhoto client={client} requestId={request.id} photoId={result.photo_id} />}
      </li>)}
    </ol>
  </details>;
}

function ResidentRequestProgress({ client, request, onRefresh, resultSummaryOverride }) { const displayedSummary = resultSummaryOverride || request.resident_result?.summary;
  const result = request.resident_result;
  const hasRecheckOrder = Boolean(request.resident_recheck?.work_order_id);
  let progress = REQUEST_PROGRESS[request.status];
  if (request.resident_recheck?.state === 'REDISPATCH') {
    progress = RECHECK_PROGRESS.RECHECK_CANCELLED;
  } else if (request.status === 'IN_PROGRESS') {
    if (hasRecheckOrder) {
      progress = RECHECK_PROGRESS[request.technical_stage] || TECHNICAL_PROGRESS[request.technical_stage] || progress;
    } else if (request.resident_recheck?.state === 'ACCEPTED') {
      progress = ['Chờ chuyển kỹ thuật', 'Chăm sóc khách hàng đang chuẩn bị phiếu kiểm tra lại.'];
    } else {
      progress = TECHNICAL_PROGRESS[request.technical_stage] || progress;
    }
  } else if (hasRecheckOrder && request.status === 'RESOLVED') {
    progress = RECHECK_PROGRESS.RECHECK_COMPLETE;
  } else if (hasRecheckOrder && request.status === 'CLOSED' && (result?.summary || result?.photo_id)) {
    progress = ['Có kết quả mới', 'Ban quản lý đã công bố kết quả kiểm tra lại.'];
  }
  if (!progress) return null;
  const completedAt = ['CLOSED', 'RESOLVED'].includes(request.status) ? request.resolved_at || request.closed_at : null;
  return <section className="resident-request-progress" aria-label={copyText('Tiến độ xử lý')}>
    <div className="resident-request-progress-heading">
      <h3>{copyText('Tiến độ xử lý')}</h3>
      <button type="button" className="button-text" onClick={onRefresh}>{copyText('Cập nhật tiến độ')}</button>
    </div>
    <strong>{copyText(progress[0])}</strong>
    <p>{copyText(progress[1])}</p>
    {completedAt && <time dateTime={completedAt}>{formatTime(completedAt)}</time>}
    {displayedSummary && <div className="resident-result-summary"><strong>{copyText('Kết quả xử lý')}</strong><p>{displayedSummary}</p></div>}
    {result?.photo_id && <ResidentPublishedPhoto key={result.photo_id} client={client} requestId={request.id} photoId={result.photo_id} />}
    <ResidentRecheck key={request.id} client={client} request={request} onRefresh={onRefresh} />
  </section>;
}

function ResidentError({ title, error, onRetry }) {
  return <div className="resident-error" role="alert">
    <CircleAlert size={19} aria-hidden="true" />
    <div><strong>{title}</strong><p>{errorText(error)}</p></div>
    {onRetry && <button type="button" className="button-secondary" onClick={onRetry}><RefreshCw size={15} aria-hidden="true" />{copyText("Thử lại")}</button>}
  </div>;
}

function ResidentRequestsPanel({
  account, options, optionsError, requestState, selectedRequestId, setSelectedRequestId,
  requestFilter = DEFAULT_REQUEST_FILTER, onRequestFilterChange, onBackToOrigin, backOriginLabel = '',
  detail, showCreate, setShowCreate, form, setForm, createErrors, setCreateErrors, createErrorSummaryRef, busy, feedback, setFeedback,
  onCreate, onUpdate, editForm, setEditForm, evidenceFile, setEvidenceFile, onUploadEvidence,
  onRetry, onRefreshDetail, client, noticeTarget,
}) {
  const categories = useMemo(() => {
    const unit = options.units.find(item => item.id === form.unit_id);
    return options.categories.filter(item => item.building_id === null || !unit || item.building_id === unit.building_id);
  }, [form.unit_id, options.categories, options.units]);
  const editable = detail.item && ['NEW', 'WAITING_INFO'].includes(detail.item.status);
  const requestUnit = options.units.find(unit => unit.id === detail.item?.unit_id);
  const detailHeading = useRef(null);
  const listHeading = useRef(null);
  const conversationSectionRef = useRef(null);
  const appointmentSectionRef = useRef(null);
  const editFormRef = useRef(null);
  const readyId = detail.item?.id;
  const residentNextAction = useMemo(() => resolveResidentNextAction(detail.item), [detail.item]);
  const residentHandler = useMemo(() => resolveResidentRequestHandler(detail.item), [detail.item]);
  const residentHasDeadline = Boolean(detail.item?.sla_deadline);
  const residentDeadlineOverdue = Boolean(
    residentHasDeadline
    && ['NEW', 'TRIAGED', 'IN_PROGRESS', 'WAITING_INFO'].includes(detail.item?.status)
    && !detail.item?.sla_paused
    && Date.parse(detail.item.sla_deadline) < Date.now(),
  );
  const focusResidentTarget = container => {
    if (!container) return;
    container.scrollIntoView?.({ block: 'start' });
    const control = container.querySelector?.('textarea:not(:disabled), input:not(:disabled):not([type="hidden"]), select:not(:disabled), button:not(:disabled)');
    if (control) control.focus?.({ preventScroll: true });
    else container.focus?.({ preventScroll: true });
  };
  const runResidentNextAction = () => {
    if (!residentNextAction) return;
    if (residentNextAction.target === 'refresh') {
      onRefreshDetail?.();
      return;
    }
    if (residentNextAction.target === 'appointment') {
      focusResidentTarget(appointmentSectionRef.current);
      return;
    }
    if (residentNextAction.target === 'conversation') {
      focusResidentTarget(conversationSectionRef.current);
      return;
    }
    if (residentNextAction.target === 'edit') {
      focusResidentTarget(editFormRef.current);
    }
  };
  useEffect(() => {
    if (readyId && readyId === noticeTarget?.requestId) {
      detailHeading.current?.focus({ preventScroll: true });
      detailHeading.current?.scrollIntoView({ block: 'start' });
    }
  }, [readyId, noticeTarget]);
  const statusFilter = requestFilter?.status || 'ALL';
  const queryFilter = requestFilter?.query || '';
  const normalizedQuery = normalizeSearch(queryFilter);
  const hasFilter = statusFilter !== 'ALL' || Boolean(normalizedQuery);
  const filterCounts = useMemo(() => {
    const counts = { ALL: requestState.items.length, WAITING_INFO: 0, ACTIVE: 0, DONE: 0 };
    for (const item of requestState.items) {
      if (item.status === 'WAITING_INFO') counts.WAITING_INFO += 1;
      else if (['CLOSED', 'CANCELLED'].includes(item.status)) counts.DONE += 1;
      else counts.ACTIVE += 1;
    }
    return counts;
  }, [requestState.items]);
  const visibleItems = useMemo(() => requestState.items.filter(item => {
    if (!matchesResidentRequestFilter(item, statusFilter)) return false;
    if (!normalizedQuery) return true;
    return normalizeSearch(`${item.code || ''} ${item.title || ''}`).includes(normalizedQuery);
  }), [requestState.items, statusFilter, normalizedQuery]);
  const resetFilter = () => onRequestFilterChange?.(DEFAULT_REQUEST_FILTER);
  const focusList = () => {
    listHeading.current?.focus({ preventScroll: true });
    listHeading.current?.scrollIntoView({ block: 'start' });
  };
  const updateCreateField = (field, value) => {
    setForm(previous => ({ ...previous, [field]: value }));
    setCreateErrors(previous => {
      if (!previous[field]) return previous;
      const next = { ...previous };
      delete next[field];
      return next;
    });
  };
  const createFieldErrors = [
    ['unit_id', 'resident-create-unit', 'Căn hộ'],
    ['category_id', 'resident-create-category', 'Loại yêu cầu'],
    ['title', 'resident-create-title', 'Tiêu đề'],
    ['description', 'resident-create-description', 'Mô tả'],
  ];

  const evidenceSection = (<section className="resident-subsection"><div className="resident-subsection-heading"><h3><Paperclip size={16} aria-hidden="true" />{copyText("Ảnh bằng chứng")}</h3><span>{detail.evidence.length}</span></div>{detail.evidence.length > 0 && <ul className="resident-evidence-list">{detail.evidence.map(item => <li key={item.id}><FileImage size={17} aria-hidden="true" /><div><strong>{item.original_name}</strong><span>{Math.max(1, Math.round(item.size_bytes / 1024))} KB · {formatTime(item.created_at)}</span>{['image/png', 'image/jpeg'].includes(item.mime_type) && detail.item && typeof client?.downloadResidentRequestEvidence === 'function' && <RequestPhoto load={signal => client.downloadResidentRequestEvidence(detail.item.id, item.id, { signal })} label="Xem ảnh" description={item.original_name} />}</div></li>)}</ul>}{editable && <div className="resident-upload-row field-upload-controls"><label className="resident-file-input"><Paperclip size={16} aria-hidden="true" /><span>{evidenceFile?.name || copyText("Chọn ảnh PNG/JPEG")}</span><input type="file" accept="image/png,image/jpeg" onChange={event => setEvidenceFile(event.target.files?.[0] || null)} /></label><CameraCaptureButton accept="image/png,image/jpeg" disabled={busy === 'evidence'} onCapture={file => setEvidenceFile(file)} /><button type="button" className="button-secondary" onClick={onUploadEvidence} disabled={!evidenceFile || busy === 'evidence'}>{busy === 'evidence' ? copyText("Đang tải…") : copyText("Tải ảnh lên")}</button></div>}</section>);

  return <div className="resident-page resident-request-page">
    <div className="resident-page-heading">
      <div><p className="resident-eyebrow">{copyText("Gửi và theo dõi phản ánh")}</p><h1>{copyText("Yêu cầu dịch vụ")}</h1><p>{copyText("Gửi phản ánh tới Ban quản lý và theo dõi tiến độ xử lý của căn hộ.")}</p></div>
      <div className="resident-heading-actions">
        {onBackToOrigin && backOriginLabel && <button className="button-secondary" type="button" onClick={onBackToOrigin}><ArrowLeft size={16} aria-hidden="true" />{copyText(backOriginLabel)}</button>}
        <button className="resident-primary" type="button" onClick={() => { setFeedback(null); setCreateErrors({}); setShowCreate(true); }}><Send size={16} aria-hidden="true" />{copyText("Tạo yêu cầu")}</button>
      </div>
    </div>
    {feedback && <div className={`resident-feedback resident-feedback-${feedback.type}`} role={feedback.type === 'error' ? 'alert' : 'status'}><span>{copyText(feedback.message)}</span>{feedback.correlationId && <code>{feedback.correlationId}</code>}<button type="button" aria-label={copyText("Đóng thông báo")} onClick={() => setFeedback(null)}><X size={15} aria-hidden="true" /></button></div>}
    {showCreate && <section className="surface resident-form-card" aria-label={copyText("Tạo yêu cầu dịch vụ")}>
      <div className="resident-card-heading"><div><p className="resident-eyebrow">{copyText("Yêu cầu mới")}</p><h2>{copyText("Nội dung cần Ban quản lý hỗ trợ")}</h2></div><button type="button" className="resident-icon-button" aria-label={copyText("Đóng biểu mẫu")} onClick={() => { setCreateErrors({}); setShowCreate(false); }}><X size={18} aria-hidden="true" /></button></div>
      {optionsError && <ResidentError title={copyText("Không tải được lựa chọn tạo yêu cầu")} error={optionsError} />}
      {!optionsError && <form className="resident-form-grid" onSubmit={onCreate} noValidate>
        {Object.keys(createErrors).length > 0 && <div className="resident-error resident-validation-summary" role="alert" tabIndex={-1} ref={createErrorSummaryRef} aria-labelledby="resident-create-error-title"><CircleAlert size={19} aria-hidden="true" /><div><strong id="resident-create-error-title">{copyText("Kiểm tra lại thông tin yêu cầu")}</strong><ul>{createFieldErrors.filter(([field]) => createErrors[field]).map(([field, id, label]) => <li key={field}><a href={`#${id}`} onClick={event => { event.preventDefault(); document.getElementById(id)?.focus(); }}>{copyText(label)}: {createErrors[field]}</a></li>)}</ul></div></div>}
        <label htmlFor="resident-create-unit">{copyText("Căn hộ")}<select id="resident-create-unit" value={form.unit_id} onChange={event => { updateCreateField('unit_id', event.target.value); if (form.category_id) updateCreateField('category_id', ''); }} aria-invalid={Boolean(createErrors.unit_id)} aria-describedby={createErrors.unit_id ? 'resident-create-unit-error' : undefined} required><option value="">{copyText("Chọn căn hộ")}</option>{options.units.map(item => <option key={item.id} value={item.id}>{item.unit_number}</option>)}</select>{createErrors.unit_id && <span className="field-error" id="resident-create-unit-error">{createErrors.unit_id}</span>}</label>
        <label htmlFor="resident-create-category">{copyText("Loại yêu cầu")}<select id="resident-create-category" value={form.category_id} onChange={event => updateCreateField('category_id', event.target.value)} aria-invalid={Boolean(createErrors.category_id)} aria-describedby={createErrors.category_id ? 'resident-create-category-error' : undefined} required><option value="">{copyText("Chọn loại hỗ trợ")}</option>{categories.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select>{createErrors.category_id && <span className="field-error" id="resident-create-category-error">{createErrors.category_id}</span>}</label>
        <label>{copyText("Ưu tiên")}<select value={form.priority} onChange={event => setForm(previous => ({ ...previous, priority: event.target.value }))}><option value="LOW">{copyText(PRIORITY_LABELS.LOW)}</option><option value="MEDIUM">{copyText(PRIORITY_LABELS.MEDIUM)}</option><option value="HIGH">{copyText(PRIORITY_LABELS.HIGH)}</option><option value="URGENT">{copyText(PRIORITY_LABELS.URGENT)}</option></select></label>
        <label className="resident-form-wide" htmlFor="resident-create-title">{copyText("Tiêu đề")}<input id="resident-create-title" value={form.title} onChange={event => updateCreateField('title', event.target.value)} aria-invalid={Boolean(createErrors.title)} aria-describedby={createErrors.title ? 'resident-create-title-error' : undefined} minLength={3} maxLength={200} required placeholder={copyText("Ví dụ: Rò rỉ nước dưới chậu rửa")} />{createErrors.title && <span className="field-error" id="resident-create-title-error">{createErrors.title}</span>}</label>
        <label className="resident-form-wide" htmlFor="resident-create-description">{copyText("Mô tả")}<textarea id="resident-create-description" value={form.description} onChange={event => updateCreateField('description', event.target.value)} aria-invalid={Boolean(createErrors.description)} aria-describedby={createErrors.description ? 'resident-create-description-error' : undefined} minLength={3} maxLength={4000} rows={4} required placeholder={copyText("Mô tả vị trí, thời điểm và mức độ ảnh hưởng…")} />{createErrors.description && <span className="field-error" id="resident-create-description-error">{copyText(createErrors.description)}</span>}</label>
        <div className="resident-form-wide"><DraftTranslationBar client={client} text={form.description} suggestedTargetLanguage="vi" onReplace={val => updateCreateField('description', val)} onAppendBilingual={val => updateCreateField('description', val)} /></div>
        <div className="resident-form-actions resident-form-wide"><button type="button" className="button-secondary" onClick={() => setShowCreate(false)}>{copyText("Hủy")}</button><button className="resident-primary" type="submit" disabled={busy === 'create'}>{busy === 'create' ? <><LoaderCircle className="request-spinner" size={16} aria-hidden="true" />{copyText("Đang gửi…")}</> : <><Send size={16} aria-hidden="true" />{copyText("Gửi yêu cầu")}</>}</button></div>
      </form>}
    </section>}
    {requestState.loading && <div className="resident-loading" role="status"><LoaderCircle className="request-spinner" size={20} aria-hidden="true" />{copyText("Đang tải yêu cầu của bạn…")}</div>}
    {requestState.error && <ResidentError title={copyText("Không tải được yêu cầu")} error={requestState.error} onRetry={onRetry} />}
    <div className="resident-request-layout">
      {!requestState.loading && !requestState.error && <section className="surface resident-list-card" aria-label={copyText("Danh sách yêu cầu")} aria-busy={Boolean(requestState.refreshing)}>
        <div className="resident-card-heading"><div><h2 ref={listHeading} tabIndex={-1}>{copyText("Yêu cầu của tôi")}</h2><p>{hasFilter ? phrase("Đang hiện {0} / {1} phản ánh", visibleItems.length, requestState.items.length) : phrase("{0} phản ánh của căn hộ", requestState.total)}</p></div><span className="resident-count-badge">{hasFilter ? visibleItems.length : requestState.total}</span></div>
        {(requestState.items.length > 0 || hasFilter) && <div className="resident-request-filters">
          <div className="resident-filter-chips" role="group" aria-label={copyText("Lọc trạng thái phản ánh")}>
            {RESIDENT_REQUEST_FILTERS.map(([key, label]) => (
              <button
                key={key}
                type="button"
                className={`capabilities-filter-chip${statusFilter === key ? ' is-selected' : ''}`}
                aria-pressed={statusFilter === key}
                onClick={() => onRequestFilterChange?.({ status: key })}
              >
                {copyText(label)} ({filterCounts[key] ?? 0})
              </button>
            ))}
          </div>
          <div className="resident-filter-search-row">
            <label className="resident-filter-search">
              <Search size={15} aria-hidden="true" />
              <input
                type="search"
                aria-label={copyText("Tìm phản ánh theo mã hoặc tiêu đề")}
                placeholder={copyText("Tìm mã hoặc tiêu đề…")}
                value={queryFilter}
                onChange={event => onRequestFilterChange?.({ query: event.target.value })}
              />
            </label>
            {hasFilter && <button type="button" className="button-text" onClick={resetFilter}>{copyText("Xóa bộ lọc")}</button>}
          </div>
        </div>}
        {requestState.items.length === 0 ? <div className="resident-empty"><ClipboardEmpty /><h3>{copyText(requestState.total > 0 ? "Không có yêu cầu trên trang hiện tại" : "Chưa có yêu cầu nào")}</h3><p>{copyText(requestState.total > 0 ? "Các phản ánh khác nằm ở trang tiếp theo. Bạn có thể tải lại danh sách để xem mới nhất." : "Gửi yêu cầu đầu tiên để Ban quản lý có thể hỗ trợ bạn.")}</p><button type="button" className="button-secondary" onClick={() => (requestState.total > 0 ? onRetry() : setShowCreate(true))}>{copyText(requestState.total > 0 ? "Tải lại danh sách" : "Tạo yêu cầu")}</button></div>
          : visibleItems.length === 0 ? <div className="resident-empty"><ClipboardEmpty /><h3>{copyText(statusFilter === 'WAITING_INFO' ? "Không còn phản ánh chờ bổ sung" : "Không có phản ánh phù hợp bộ lọc")}</h3><p>{copyText(statusFilter === 'WAITING_INFO' ? "Bạn đã bổ sung đầy đủ thông tin cho các phản ánh đang chờ." : "Thử đổi từ khóa hoặc xóa bộ lọc để xem toàn bộ danh sách.")}</p><button type="button" className="button-secondary" onClick={resetFilter}>{copyText("Xem tất cả phản ánh")}</button></div>
          : <div className="resident-request-list">{visibleItems.map(item => <button key={item.id} type="button" className={`resident-request-row ${selectedRequestId === item.id ? 'is-selected' : ''}`} onClick={() => setSelectedRequestId(item.id)}><div><strong>{item.title}</strong><span>{item.code} · {formatTime(item.created_at)}</span>{item.repair_appointment && item.repair_appointment.status !== 'CANCELLED' && <small>{phrase('Lịch hẹn: {0}', formatAppointmentWindow(item.repair_appointment.starts_at, item.repair_appointment.ends_at))}</small>}</div><div><RequestStatus status={item.status} /><small>{copyText("Hạn xử lý ")}{formatTime(item.sla_deadline)}</small></div></button>)}</div>}
      </section>}
      <section className="surface resident-detail-card" aria-label={copyText("Chi tiết yêu cầu")}>
        {!selectedRequestId && <div className="resident-detail-empty"><ArrowUpRight size={28} aria-hidden="true" /><h2>{copyText("Chọn một yêu cầu")}</h2><p>{copyText("Chi tiết, lịch sử và ảnh bằng chứng sẽ hiển thị ở đây.")}</p></div>}
        {selectedRequestId && detail.loading && <div className="resident-detail-empty"><LoaderCircle className="request-spinner" size={24} aria-hidden="true" /><p>{copyText("Đang tải hồ sơ…")}</p></div>}
        {selectedRequestId && detail.error && <div className="resident-detail-empty"><ResidentError title={copyText("Không tải được chi tiết")} error={detail.error} onRetry={onRefreshDetail} /></div>}
        {selectedRequestId && !detail.loading && !detail.error && detail.item?.id === selectedRequestId && <TranslatedRecord client={client} resourceType="SERVICE_REQUEST" resourceId={detail.item.id} version={detail.item.version} unitId={detail.item.unit_id} original={{ title: detail.item.title, description: detail.item.description, resident_result: detail.item.resident_result?.summary || '' }}>{({ values, controls, isShowingTranslation }) => <>
          <div className="resident-detail-nav">
            <button type="button" className="button-text" onClick={focusList}><ArrowLeft size={15} aria-hidden="true" />{copyText("Quay lại danh sách")}</button>
          </div>
          <div className="resident-detail-heading"><div><p className="resident-eyebrow">{detail.item.code}</p><h2 ref={detailHeading} tabIndex={-1}>{values.title}</h2><p>
            {requestUnit && <>{phrase('Căn {0}', requestUnit.unit_number)} · </>}
            {copyText('Cập nhật ')}{formatTime(detail.item.updated_at)}
          </p></div></div>
          <div className="resident-detail-taskbar" role="region" aria-label={copyText("Tóm tắt xử lý phản ánh")}>
            <dl className="resident-taskbar-meta">
              <div className="resident-taskbar-item">
                <dt>{copyText("Trạng thái")}</dt>
                <dd><RequestStatus status={detail.item.status} /></dd>
              </div>
              <div className="resident-taskbar-item">
                <dt>{copyText("Bên đang xử lý")}</dt>
                <dd>{copyText(residentHandler)}</dd>
              </div>
              {residentHasDeadline && <div className="resident-taskbar-item">
                <dt>{copyText("Thời hạn")}</dt>
                <dd className="resident-taskbar-deadline">
                  <span>{formatTime(detail.item.sla_deadline)}</span>
                  {detail.item.sla_paused && <span className="resident-deadline-flag is-paused">{copyText("Tạm dừng tính hạn")}</span>}
                  {!detail.item.sla_paused && residentDeadlineOverdue && <span className="resident-deadline-flag is-overdue">{copyText("Quá hạn")}</span>}
                </dd>
              </div>}
              {detail.item.repair_appointment && detail.item.repair_appointment.status !== 'CANCELLED' && <div className="resident-taskbar-item">
                <dt>{copyText("Lịch hẹn sửa chữa")}</dt>
                <dd>{formatAppointmentWindow(detail.item.repair_appointment.starts_at, detail.item.repair_appointment.ends_at)}</dd>
              </div>}
            </dl>
            {residentNextAction && <button type="button" className="resident-primary resident-next-action" onClick={runResidentNextAction}>
              {copyText(residentNextAction.label)}
            </button>}
          </div>
          {controls}<ResidentRequestProgress client={client} request={detail.item} onRefresh={onRefreshDetail} resultSummaryOverride={values.resident_result} />
          <ResidentRepairAppointmentPanel
            key={`${detail.item.id}:${detail.item.repair_appointment?.version ?? 0}`}
            sectionRef={appointmentSectionRef}
            client={client}
            request={detail.item}
            onUpdated={() => { onRefreshDetail?.(); onRetry?.(); }}
          />
          {detail.item.status === 'WAITING_INFO' && <><div ref={conversationSectionRef} tabIndex={-1}><RequestConversation key={detail.item.id} client={client} requestId={detail.item.id} onChange={onRetry} /></div>{evidenceSection}</>}
          <dl className="resident-detail-facts"><div><dt>{copyText("Mức ưu tiên")}</dt><dd>{copyText(PRIORITY_LABELS[detail.item.priority]) || codeLabel(detail.item.priority)}</dd></div><div><dt>{copyText("Ngày gửi")}</dt><dd>{formatTime(detail.item.created_at)}</dd></div></dl>
          <p className="resident-description">{isShowingTranslation ? values.description : copyText(values.description)}</p>
          {detail.item.status !== 'WAITING_INFO' && <div ref={conversationSectionRef} tabIndex={-1}><RequestConversation
            key={detail.item.resident_recheck?.id || detail.item.id} client={client} requestId={detail.item.id}
            readOnly={detail.item.resident_recheck?.state === 'PENDING'} onChange={onRetry} /></div>}
          {editable && <form ref={editFormRef} tabIndex={-1} className="resident-edit-form" onSubmit={onUpdate}><h3>{copyText("Chỉnh sửa khi đang tiếp nhận")}</h3><label>{copyText("Tiêu đề")}<input value={editForm.title} onChange={event => setEditForm(previous => ({ ...previous, title: event.target.value }))} minLength={3} maxLength={200} /></label><label>{copyText("Ưu tiên")}<select value={editForm.priority} onChange={event => setEditForm(previous => ({ ...previous, priority: event.target.value }))}><option value="LOW">{copyText(PRIORITY_LABELS.LOW)}</option><option value="MEDIUM">{copyText(PRIORITY_LABELS.MEDIUM)}</option><option value="HIGH">{copyText(PRIORITY_LABELS.HIGH)}</option><option value="URGENT">{copyText(PRIORITY_LABELS.URGENT)}</option></select></label><label>{copyText("Mô tả")}<textarea rows={3} value={editForm.description} onChange={event => setEditForm(previous => ({ ...previous, description: event.target.value }))} minLength={3} maxLength={4000} /></label><DraftTranslationBar client={client} text={editForm.description} suggestedTargetLanguage="vi" onReplace={val => setEditForm(previous => ({ ...previous, description: val }))} onAppendBilingual={val => setEditForm(previous => ({ ...previous, description: val }))} /><button className="button-secondary" type="submit" disabled={busy === 'update'}>{busy === 'update' ? copyText("Đang lưu…") : copyText("Lưu thay đổi")}</button></form>}
          <section className="resident-subsection"><h3><CalendarClock size={16} aria-hidden="true" />{copyText("Lịch sử xử lý")}</h3>{detail.timeline.length === 0 ? <p className="resident-muted">{copyText("Chưa có sự kiện hiển thị.")}</p> : <ol className="resident-timeline">{detail.timeline.map(event => <li key={event.id}><span className="resident-timeline-dot" /><div><strong>{codeLabel(event.event_type)}</strong><span>{formatTime(event.created_at)} · {codeLabel(event.action)}</span>{event.after_status && <small>{copyText(STATUS_LABELS[event.after_status]) || codeLabel(event.after_status)}{event.after_priority ? ` · ${copyText(PRIORITY_LABELS[event.after_priority]) || codeLabel(event.after_priority)}` : ''}</small>}</div></li>)}</ol>}</section>
          <ResidentResultHistory client={client} request={detail.item} />
          {detail.item.status !== "WAITING_INFO" && evidenceSection}
        </>}</TranslatedRecord>}
      </section>
    </div>
  </div>;
}

function ClipboardEmpty() {
  return <div className="resident-empty-icon"><ReceiptText size={25} aria-hidden="true" /></div>;
}

function useResidentDebtBalances(client, revision) {
  const [balances, setBalances] = useState(null);
  useEffect(() => {
    if (typeof document === 'undefined') return undefined;
    const controller = new AbortController();
    let inFlight = false;
    async function check() {
      if (inFlight || controller.signal.aborted || document.hidden) return;
      inFlight = true;
      try {
        const result = await client.portalGet('/payment-reminders', {}, { signal: controller.signal });
        if (!controller.signal.aborted && Array.isArray(result.items)) {
          setBalances({ client, items: result.items });
        }
      } catch (error) {
        if (!controller.signal.aborted && [401, 403, 404].includes(error.status)) {
          setBalances(null);
        }
      } finally {
        inFlight = false;
      }
    }
    check();
    const timer = setInterval(check, 30000);
    document.addEventListener('visibilitychange', check);
    return () => {
      controller.abort();
      clearInterval(timer);
      document.removeEventListener('visibilitychange', check);
    };
  }, [client, revision]);

  return balances?.client === client ? balances.items : null;
}

function ResidentDebtReminder({ balances, units, unitId, onOpen }) {
  if (!units?.length || !balances) return null;
  const amounts = new Map(balances.map(row => [row.unit_id, row.outstanding_vnd]));
  const owing = units.filter(unit => amounts.get(unit.id) > 0
    && unit.permissions?.some(permission => permission === 'payment' || permission === 'finance'));
  const target = owing.find(unit => unit.id === unitId) ?? owing[0];
  if (!target) return null;
  const label = [target.unit_number, target.building_name].filter(Boolean).join(' · ');

  return <section className="resident-debt-notice" aria-label={copyText('Nhắc công nợ')}>
    <Bell size={20} aria-hidden="true" />
    <div role="status">
      <strong>{phrase('Căn hộ {0} còn phải trả {1}', label, money(amounts.get(target.id)))}</strong>
      {owing.length > 1 && <p>{phrase('Còn {0} căn hộ khác có khoản phải trả.', owing.length - 1)}</p>}
    </div>
    <button type="button" className="resident-primary" onClick={() => onOpen(target.id)}>
      {copyText('Xem khoản phải trả')}
    </button>
  </section>;
}

const counterPaymentStatuses = {
  RECEIVED: 'Đã nhận tiền · Chờ cập nhật vào hóa đơn',
  ALLOCATING: 'Đang cập nhật vào hóa đơn',
  PARTIALLY_ALLOCATED: 'Đã trừ một phần vào hóa đơn',
  ALLOCATED: 'Đã trừ vào hóa đơn',
  OVERPAID: 'Còn tiền thừa chuyển kỳ sau',
  REVERSED: 'Khoản thu đã được điều chỉnh',
};

function ResidentBillingPanel({ billingState, onRetry, asOf, client, unitNumber, payableInvoices, onOpenPayment }) {
  const payableById = new Map((payableInvoices.data?.items || []).map(invoice => [invoice.id, invoice]));
  const allFailed = Boolean(billingState.summaryError && billingState.invoicesError && billingState.paymentsError);
  return <div className="resident-page">
    <div className="resident-page-heading">
      <h1>{copyText('Công nợ & hóa đơn')}</h1>
      <span className="resident-asof"><CalendarClock size={15} aria-hidden="true" />{phrase('Cập nhật đến {0} (giờ Việt Nam)', formatTime(asOf))}</span>
    </div>
    {(billingState.error || allFailed) && <ResidentError title={copyText("Không tải được dữ liệu tài chính")} error={billingState.error || billingState.summaryError} onRetry={onRetry} />}
    {billingState.loading && <div className="resident-loading" role="status"><LoaderCircle className="request-spinner" size={20} aria-hidden="true" />{copyText('Đang tải hóa đơn và thanh toán…')}</div>}
    {!billingState.loading && !billingState.error && !allFailed && <>
      {billingState.summaryError ? (
        <ResidentError title={copyText('Chưa tải được tổng số tiền cần thanh toán')} error={billingState.summaryError} onRetry={onRetry} />
      ) : (
        <section className="resident-billing-hero">
          <div><p>{copyText('Tổng số tiền cần thanh toán')}</p><strong>{formatVnd(billingState.summary?.total_ar_balance_vnd)}</strong>
            {unitNumber && <span>{phrase('Căn {0}', unitNumber)}</span>}</div>
          <WalletCards size={38} aria-hidden="true" />
        </section>
      )}
      <section className="surface resident-table-card" aria-label={copyText('Hóa đơn của tôi')}>
        <div className="resident-card-heading">
          <div>
            <h2>{copyText('Hóa đơn đã phát hành')}</h2>
            <p>{copyText('Các khoản phí định kỳ của căn hộ cần thanh toán theo từng tháng.')}</p>
          </div>
          <span className="resident-count-badge">{billingState.invoices.length}</span>
        </div>
        {billingState.invoicesError && <ResidentError title={copyText('Chưa tải được danh sách hóa đơn')} error={billingState.invoicesError} onRetry={onRetry} />}
        {!billingState.invoicesError && payableInvoices.error && <div className="resident-invoice-list"><State state={payableInvoices} /></div>}
        {!billingState.invoicesError && (billingState.invoices.length ? <div className="resident-invoice-list">{billingState.invoices.map(invoice => {
          const payable = payableById.get(invoice.id);
          return <article key={invoice.id} className="resident-invoice">
            <div className="resident-invoice-head">
              <div><strong>{invoice.invoice_number}</strong><span>{copyText('Phát hành ')}{formatDate(invoice.issued_on)}
                {invoice.due_on ? phrase(' · Hạn {0}', formatDate(invoice.due_on)) : ''}</span></div>
              <strong>{formatVnd(invoice.total_vnd)}</strong>
            </div>
            <ul>{invoice.items.map(item => <li key={item.line_number}>
              <span>{copyText(item.description)} · {item.basis_quantity} {item.basis === 'UNIT_AREA_M2' ? 'm²' : ''}
                {copyText(' × ')}{formatVnd(item.unit_rate_vnd_snapshot)}</span><strong>{formatVnd(item.amount_vnd)}</strong>
            </li>)}</ul>
            {payable && <div className="portal-actions">
              <button type="button" className="resident-primary" aria-label={phrase('Thanh toán hóa đơn {0}', invoice.invoice_number)}
                onClick={() => onOpenPayment(invoice.id)}>{copyText('Thanh toán hóa đơn')}</button>
              <p>{phrase('Còn phải trả {0}', formatVnd(payable.outstanding_vnd))}</p>
            </div>}
            <LazySection resetKey={invoice.id} fallback={null}><InvoiceDownloads client={client} invoice={invoice} /></LazySection>
          </article>;
        })}</div> : <p className="resident-muted resident-table-empty">{copyText('Chưa có hóa đơn phát hành.')}</p>)}
      </section>
      <section className="surface resident-table-card" aria-label={copyText('Khoản thu đã ghi nhận')}>
        <div className="resident-card-heading">
          <div>
            <h2>{copyText('Khoản thu đã ghi nhận')}</h2>
            <p>{copyText('Lịch sử số tiền bạn đã nộp tại quầy lễ tân hoặc chuyển khoản.')}</p>
          </div>
        </div>
        {billingState.paymentsError ? (
          <ResidentError title={copyText('Chưa tải được khoản thu đã ghi nhận')} error={billingState.paymentsError} onRetry={onRetry} />
        ) : <>
          {billingState.payments.some(item => ['RECEIVED', 'ALLOCATING', 'PARTIALLY_ALLOCATED'].includes(item.processing_status)) &&
            <p className="resident-muted resident-table-empty">{copyText('Số tiền cần đóng sẽ tự giảm sau khi Ban quản lý cập nhật khoản thu vào hóa đơn.')}</p>}
          {billingState.payments.length ? <table className="resident-table">
            <thead><tr><th>{copyText('Biên lai')}</th><th>{copyText('Phương thức thanh toán')}</th><th className="numeric">{copyText('Số tiền')}</th></tr></thead>
            <tbody>{billingState.payments.map(item => <tr key={item.id}>
              <td><strong>{item.receipt_number}</strong><small>{formatTime(item.received_at)}</small>
                {counterPaymentStatuses[item.processing_status] &&
                  <small>{copyText(counterPaymentStatuses[item.processing_status])}</small>}</td>
              <td>{item.payment_source === 'GATEWAY' ? copyText('Thanh toán trực tuyến') : codeLabel(item.payment_source)}</td>
              <td className="numeric">{formatVnd(item.amount_vnd)}</td>
            </tr>)}</tbody>
          </table> : <p className="resident-muted resident-table-empty">{copyText('Chưa có khoản thu được ghi nhận.')}</p>}
        </>}
      </section>
    </>}
  </div>;
}

function ResidentHomeActionStrip({
  balances,
  profileLoading,
  profileError,
  unitId,
  permitted,
  requestState,
  onNavigateSection,
  onOpenWaitingRequest,
  onStartNewRequest,
}) {
  if (profileLoading || profileError) return null;
  if (!unitId) {
    return (
      <section className="surface portal-stack" aria-label={copyText('Hướng dẫn bước đầu cho cư dân')}>
        <h2>{copyText('Bước đầu: Liên kết căn hộ của bạn')}</h2>
        <p>{copyText('Tài khoản của bạn chưa gắn với căn hộ nào. Hãy nhập mã kích hoạt nhận tại quầy lễ tân hoặc gửi đề nghị liên kết căn hộ để gửi phản ánh và xem hóa đơn.')}</p>
        <div className="portal-actions">
          <button type="button" className="resident-primary" onClick={() => onNavigateSection('registration')}>
            <Link2 size={16} aria-hidden="true" /> {copyText('Liên kết căn hộ ngay')}
          </button>
        </div>
      </section>
    );
  }
  const waitingReplyItems = (requestState.items || []).filter(item => item.status === 'WAITING_INFO');
  const waitingReplyCount = waitingReplyItems.length;
  const primaryWaitingRequest = waitingReplyItems[0] || null;
  const openRequestCount = (requestState.items || []).filter(item => !['CLOSED', 'CANCELLED'].includes(item.status)).length;
  const unitDebtVnd = balances
    ? Number(balances.find(row => row.unit_id === unitId)?.outstanding_vnd || 0)
    : null;
  const residentGuideSteps = [
    {
      id: 'apartment',
      title: 'Kiểm tra thông tin căn hộ và giấy tờ',
      description: 'Xem thông tin chủ hộ, người ở cùng và gửi hồ sơ đăng ký khi cần khai báo tạm vắng, chuyển đồ hoặc cải tạo.',
      actionLabel: permitted('profile') ? 'Đi tới Hồ sơ đăng ký' : null,
      onAction: permitted('profile') ? () => onNavigateSection('dossiers') : null,
    },
    {
      id: 'billing',
      title: 'Xem hóa đơn định kỳ và thanh toán',
      description: 'Kiểm tra tiền phí quản lý, điện nước từng tháng, tải hóa đơn điện tử hoặc thanh toán trực tuyến ngay trên cổng.',
      actionLabel: permitted('finance') ? 'Đi tới Công nợ và hóa đơn' : permitted('payment') ? 'Đi tới Thanh toán' : null,
      onAction: permitted('finance') ? () => onNavigateSection('billing') : permitted('payment') ? () => onNavigateSection('payments') : null,
    },
    {
      id: 'requests',
      title: 'Báo sự cố hoặc yêu cầu hỗ trợ',
      description: 'Gửi phản ánh khi gặp sự cố điện nước, vệ sinh hoặc an ninh; theo dõi tiến độ và phản hồi ngay trong từng yêu cầu.',
      actionLabel: permitted('requests') ? 'Đi tới Yêu cầu dịch vụ' : null,
      onAction: permitted('requests') ? () => onNavigateSection('requests') : null,
    },
    {
      id: 'living',
      title: 'Đăng ký xe, đặt tiện ích và xem cẩm nang',
      description: 'Đăng ký suất gửi xe, đặt sân hoặc phòng sinh hoạt cộng đồng và tra cứu nội quy, lịch hoạt động khu đô thị.',
      actionLabel: permitted('parking')
        ? 'Đi tới Xe và thẻ'
        : permitted('booking')
          ? 'Đi tới Đặt tiện ích'
          : permitted('documents')
            ? 'Đi tới Cẩm nang và lịch'
            : 'Đi tới GreenAssistant',
      onAction: permitted('parking')
        ? () => onNavigateSection('vehicles')
        : permitted('booking')
          ? () => onNavigateSection('bookings')
          : permitted('documents')
            ? () => onNavigateSection('content')
            : () => onNavigateSection('assistant'),
    },
  ];
  return (
    <section className="surface portal-stack" aria-label={copyText('Việc cần chú ý của căn hộ')}>
      <h2>{copyText('Việc của căn hộ')}</h2>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 210px), 1fr))', gap: 12 }}>
        {permitted('requests') && (
          <article className="portal-record" style={{ padding: 14, display: 'grid', gap: 6 }}>
            <strong>
              {waitingReplyCount > 0
                ? phrase('{0} phản ánh chờ bạn bổ sung', waitingReplyCount)
                : openRequestCount > 0
                  ? phrase('{0} phản ánh đang xử lý', openRequestCount)
                  : copyText('Yêu cầu hỗ trợ căn hộ')}
            </strong>
            <span className="resident-muted">
              {waitingReplyCount > 0 && primaryWaitingRequest
                ? phrase('Ban quản lý đang chờ thêm thông tin cho {0} · {1}.', primaryWaitingRequest.code, primaryWaitingRequest.title)
                : waitingReplyCount > 0
                  ? copyText('Ban quản lý đang chờ thêm thông tin từ bạn.')
                  : copyText('Gửi phản ánh kỹ thuật, vệ sinh hoặc theo dõi tiến độ.')}
            </span>
            <div className="portal-actions">
              <button
                type="button"
                className={waitingReplyCount > 0 ? 'resident-primary' : 'button-secondary'}
                onClick={() => (waitingReplyCount > 0 && primaryWaitingRequest
                  ? onOpenWaitingRequest(primaryWaitingRequest)
                  : openRequestCount > 0
                    ? onNavigateSection('requests')
                    : onStartNewRequest())}
              >
                {waitingReplyCount > 0
                  ? copyText('Mở để bổ sung')
                  : openRequestCount > 0
                    ? copyText('Xem yêu cầu dịch vụ')
                    : copyText('Gửi phản ánh mới')}
              </button>
            </div>
          </article>
        )}
        {(permitted('finance') || permitted('payment')) && (
          <article className="portal-record" style={{ padding: 14, display: 'grid', gap: 6 }}>
            <strong>
              {unitDebtVnd > 0
                ? phrase('Còn phải trả {0}', formatVnd(unitDebtVnd))
                : copyText('Hóa đơn và thanh toán')}
            </strong>
            <span className="resident-muted">
              {unitDebtVnd > 0
                ? copyText('Căn hộ đang có hóa đơn đến hạn · Xem chi tiết và thanh toán trực tuyến.')
                : unitDebtVnd === 0
                  ? copyText('Căn hộ đã thanh toán đủ các hóa đơn hiện tại · Xem lại hóa đơn và biên lai.')
                  : copyText('Xem hóa đơn định kỳ, biên lai đã trả và thanh toán trực tuyến.')}
            </span>
            <div className="portal-actions">
              <button
                type="button"
                className={unitDebtVnd > 0 ? 'resident-primary' : 'button-secondary'}
                onClick={() => onNavigateSection(permitted('finance') ? 'billing' : 'payments')}
              >
                {copyText(permitted('finance') ? 'Xem hóa đơn và thanh toán' : 'Mở thanh toán')}
              </button>
            </div>
          </article>
        )}
      </div>
      <details className="resident-quickstart">
        <summary>
          <BookOpen size={16} aria-hidden="true" />
          <span>{copyText('Mới chuyển đến? Hướng dẫn dùng nhanh 4 bước')}</span>
        </summary>
        <ol className="resident-quickstart-steps">
          {residentGuideSteps.map((step, index) => (
            <li key={step.id} className="resident-quickstart-step">
              <div className="resident-quickstart-step-head">
                <span className="resident-quickstart-index" aria-hidden="true">{index + 1}</span>
                <strong>{copyText(step.title)}</strong>
              </div>
              <p>{copyText(step.description)}</p>
              {step.actionLabel && step.onAction && (
                <div>
                  <button type="button" className="button-secondary" onClick={step.onAction}>
                    {copyText(step.actionLabel)}
                  </button>
                </div>
              )}
            </li>
          ))}
        </ol>
      </details>
    </section>
  );
}

const followUpActions = {
  RESIDENT_REQUEST_NEEDS_INFO: 'Mở để bổ sung', RESIDENT_REQUEST_RESULT: 'Xem kết quả xử lý',
  RESIDENT_REQUEST_RECHECK_REVIEWED: 'Xem phản hồi của Chăm sóc khách hàng',
  RESIDENT_REQUEST_RECHECK_REDISPATCH: 'Xem tiến độ điều phối',
  RESIDENT_REQUEST_COMPLAINT_RESOLVED: 'Xem kết quả khiếu nại',
  REPAIR_APPOINTMENT_PROPOSED: 'Xem và xác nhận lịch hẹn',
  REPAIR_APPOINTMENT_UPDATED: 'Xem lịch hẹn mới',
  REPAIR_APPOINTMENT_CANCELLED: 'Xem chi tiết phản ánh',
  REPAIR_APPOINTMENT_REMINDER: 'Xem lịch hẹn sắp tới',
};
const isUuid = value => typeof value === 'string' && /^[\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12}$/i.test(value);

function ResidentNotificationsPanel({ client, accountKey, notificationState, showRead, setShowRead, onMarkRead, onRetry, onOpenRequest, targetId }) {
  const [openError, setOpenError] = useState(false);
  const targetRef = useRef(null);
  const focusedTarget = useRef(null);
  const hasTarget = notificationState.items.some(item => item.id === targetId);
  useEffect(() => {
    if (hasTarget && targetRef.current && focusedTarget.current !== targetId) {
      targetRef.current.focus();
      focusedTarget.current = targetId;
    }
  }, [targetId, hasTarget, notificationState.loading]);
  return <div className="resident-page">
    <div className="resident-page-heading"><div><h1>{copyText('Thông báo')}</h1><p>{copyText('Thông báo của bạn trong khu đô thị đang xem.')}</p></div>
      <div className="portal-actions"><BrowserNotificationToggle accountKey={accountKey} /><label className="resident-toggle"><input type="checkbox" checked={showRead} onChange={event => setShowRead(event.target.checked)} />{copyText('Hiện đã đọc')}</label></div></div>
    {openError && <p className="resident-error" role="alert">{copyText('Chưa thể mở phản ánh trong phạm vi hiện tại.')}</p>}
    {notificationState.error && <ResidentError title={copyText("Không tải được hộp thư")} error={notificationState.error} onRetry={onRetry} />}
    {notificationState.loading && <div className="resident-loading" role="status"><LoaderCircle className="request-spinner" size={20} aria-hidden="true" />{copyText("Đang tải thông báo…")}</div>}
    {!notificationState.loading && !notificationState.error && <section className="surface resident-notification-card" aria-label={copyText('Hộp thư cư dân')}>
      <div className="resident-card-heading"><div><h2>{copyText(showRead ? 'Tất cả thông báo' : 'Chưa đọc')}</h2>
        <p>{phrase('{0} thông báo chưa đọc', notificationState.unreadCount)}</p></div><Bell size={20} aria-hidden="true" /></div>
      {notificationState.items.length === 0 ? <div className="resident-empty"><Bell size={28} aria-hidden="true" />
        <h3>{copyText('Hộp thư đang trống')}</h3><p>{copyText('Thông báo mới sẽ xuất hiện tại đây.')}</p>
      </div> : <div className="resident-notification-list">{notificationState.items.map(item => {
        const { title, body } = notificationCopy(item);
        const target = item.template_snapshot;
        const action = Object.hasOwn(followUpActions, item.template_code) && isUuid(target?.service_request_id) && isUuid(target?.unit_id)
          ? followUpActions[item.template_code] : null;
        const isTarget = targetId === item.id;
        return <article key={item.id} ref={isTarget ? targetRef : null} tabIndex={isTarget ? -1 : undefined}
          aria-label={title} className={`resident-notification ${item.read_at ? 'is-read' : 'is-unread'}${isTarget ? ' is-selected' : ''}`}>
          <div className="resident-notification-icon"><Bell size={17} aria-hidden="true" /></div>
          <div className="resident-notification-copy"><div><strong>{title}</strong>
            {!item.read_at && <span className="resident-unread-dot" aria-label={copyText('Chưa đọc')} />}</div>
            <p>{body}</p>
            {item.template_snapshot?.requires_ack && <NotificationAcknowledgement client={client} row={item} onDone={onRetry} />}
            <small>{formatTime(item.created_at)}{phrase(' · Mã đối chiếu {0}', item.correlation_id)}</small>
            {action && <div><button type="button" className="button-primary" onClick={() => setOpenError(!onOpenRequest(item))}>
              {copyText(action)}</button></div>}
          </div>
          {!item.read_at && !action && <button type="button" className="button-text" onClick={() => onMarkRead(item)}>{copyText('Đánh dấu đã đọc')}</button>}
        </article>;
      })}</div>}
    </section>}
  </div>;
}

export function ResidentPortalView({ onChangePassword, passwordChangeError, onLogoutAll, account, client, onLogout, onSwitchSite, isSwitchingSite = false, siteSwitchError }) {
  const [openSupportPanel, setOpenSupportPanel] = useState('');
  const setResidentChatOpen = useCallback(open => setOpenSupportPanel(current => (
    open ? 'staff' : current === 'staff' ? '' : current
  )), []);
  const setAssistantOpen = useCallback(open => setOpenSupportPanel(current => (
    open ? 'assistant' : current === 'assistant' ? '' : current
  )), []);
  const [apartmentCode, setApartmentCode] = useState(initialApartmentLink);
  const [activeSection, setActiveSection] = useState(apartmentCode ? 'registration' : isResidentPaymentLink() ? 'payments' : 'overview');
  useEffect(() => {
    const browserWindow = window;
    const openApartmentLink = () => {
      const code = initialApartmentLink();
      if (code) { setApartmentCode(code); setActiveSection('registration'); }
      clearApartmentLink();
    };
    clearApartmentLink();
    browserWindow.addEventListener('hashchange', openApartmentLink);
    return () => browserWindow.removeEventListener('hashchange', openApartmentLink);
  }, []);
  const [unitId, setUnitId] = useState('');
  const profile = usePortalData(client, '/profile', unitId ? { unit_id: unitId } : {});
  const selectedUnit = unitId ? profile.data?.units?.find(u => u.id === unitId) : profile.data?.units?.[0];
  const permissions = selectedUnit?.permissions || [];
  const permitted = permission => permissions.includes(permission);
  useEffect(() => { if (!unitId && profile.data?.selected_unit_id) setUnitId(profile.data.selected_unit_id); }, [profile.data, unitId]);
  const [showCreate, setShowCreate] = useState(false);
  const [selectedRequestId, setSelectedRequestId] = useState(null);
  const [requestFiltersByUnit, setRequestFiltersByUnit] = useState({});
  const [requestReturnSection, setRequestReturnSection] = useState('');
  const [noticeTarget, setNoticeTarget] = useState(null);
  const pendingRead = useRef(null);
  const [detailRevision, setDetailRevision] = useState(0);
  const [refreshKey, setRefreshKey] = useState(0);
  const [showRead, setShowRead] = useState(false);
  const [notificationTargetId, setNotificationTargetId] = useState(null);
  const [feedback, setFeedback] = useState(null);
  const [busy, setBusy] = useState('');
  const [options, setOptions] = useState({ buildings: [], categories: [], units: [] });
  const [optionsError, setOptionsError] = useState(null);
  const [requestState, setRequestState] = useState({ unitId: '', items: [], total: 0, loading: true, refreshing: false, error: null });
  const currentRequestFilter = (unitId && requestFiltersByUnit[unitId]) || DEFAULT_REQUEST_FILTER;
  const updateRequestFilter = patch => {
    if (!unitId) return;
    setRequestFiltersByUnit(previous => ({
      ...previous,
      [unitId]: { ...(previous[unitId] || DEFAULT_REQUEST_FILTER), ...patch },
    }));
  };
  const [billingState, setBillingState] = useState({
    summary: null,
    summaryError: null,
    invoices: [],
    invoicesError: null,
    payments: [],
    paymentsError: null,
    loading: false,
    error: null,
  });
  const [paymentTarget, setPaymentTarget] = useState(null);
  const [trackedPayment, setTrackedPayment] = useState(null);
  const [debtRevision, setDebtRevision] = useState(0);
  const debtBalances = useResidentDebtBalances(client, debtRevision);
  const [notificationState, setNotificationState] = useState({ items: [], unreadCount: 0, loading: true, error: null });
  const [notificationRevision, setNotificationRevision] = useState(0);
  const [detail, setDetail] = useState({ item: null, timeline: [], evidence: [], loading: false, error: null });
  const [form, setForm] = useState({ unit_id: '', category_id: '', title: '', description: '', priority: 'MEDIUM' });
  const [createErrors, setCreateErrors] = useState({});
  const createErrorSummaryRef = useRef(null);
  const [editForm, setEditForm] = useState({ title: '', description: '', priority: 'MEDIUM' });
  const [evidenceFile, setEvidenceFile] = useState(null);
  const [assistantNavHover, setAssistantNavHover] = useState(0);
  const intentKeys = useRef(new Map());
  const viewingBilling = activeSection === 'billing';
  const payableInvoices = usePortalData(client, '/payable-invoices', { unit_id: unitId },
    Boolean(viewingBilling && unitId && permitted('finance')));
  const asOf = useMemo(() => new Date().toISOString(), [refreshKey, viewingBilling]);
  const makeIntent = name => {
    if (!intentKeys.current.has(name)) intentKeys.current.set(name, idempotencyKey(name));
    return intentKeys.current.get(name);
  };
  const clearIntent = name => intentKeys.current.delete(name);
  const refreshDebt = () => setDebtRevision(value => value + 1);
  const retryAll = () => {
    setRefreshKey(value => value + 1);
    if (viewingBilling) {
      payableInvoices.refresh();
      refreshDebt();
    }
  };
  function openPayment(targetUnitId, invoiceId) {
    setUnitId(targetUnitId);
    setPaymentTarget(invoiceId ? { unitId: targetUnitId, invoiceId } : null);
    setActiveSection('payments');
  }

  function navigateSection(section, targetId = null) {
    setPaymentTarget(null);
    if (section !== 'requests') setRequestReturnSection('');
    setNotificationTargetId(targetId);
    setActiveSection(section);
    if (section === 'notifications' && !targetId) setNotificationRevision(value => value + 1);
  }

  function selectRequest(id) {
    pendingRead.current = null;
    setNoticeTarget(null);
    setEvidenceFile(null);
    setSelectedRequestId(id);
  }

  function openWaitingRequest(target) {
    if (!unitId || !permitted('requests')) return;
    if (!target?.id) {
      navigateSection('requests');
      return;
    }
    pendingRead.current = null;
    setEvidenceFile(null);
    setShowCreate(false);
    setFeedback(null);
    setRequestReturnSection(activeSection);
    setRequestFiltersByUnit(previous => ({
      ...previous,
      [unitId]: { status: 'WAITING_INFO', query: '' },
    }));
    setSelectedRequestId(target.id);
    setNoticeTarget({ requestId: target.id, unitId, nonce: Date.now() });
    setDetail(previous => (previous.item?.id === target.id && previous.item?.unit_id === unitId
      ? previous
      : { item: null, timeline: [], evidence: [], loading: true, error: null }));
    setDetailRevision(value => value + 1);
    setActiveSection('requests');
  }

  function openRequestNotice(item) {
    const { unit_id: targetUnitId, service_request_id: requestId } = item.template_snapshot;
    if (!profile.data?.units?.some(unit => unit.id === targetUnitId && unit.permissions?.includes('requests'))) return false;
    selectRequest(requestId);
    const target = { requestId, unitId: targetUnitId, nonce: Date.now() };
    setNoticeTarget(target);
    pendingRead.current = item.read_at ? null : { ...target, item };
    setDetail({ item: null, timeline: [], evidence: [], loading: true, error: null });
    setDetailRevision(value => value + 1);
    setUnitId(targetUnitId);
    setShowCreate(false);
    setFeedback(null);
    setRequestReturnSection('notifications');
    setForm({ unit_id: targetUnitId, category_id: '', title: '', description: '', priority: 'MEDIUM' });
    setActiveSection('requests');
    return true;
  }

  useEffect(() => {
    const controller = new AbortController();
    setOptionsError(null);
    client.getResidentServiceRequestOptions({ signal: controller.signal }).then(setOptions).catch(error => {
      if (error?.name !== 'AbortError') setOptionsError(error);
    });
    return () => controller.abort();
  }, [client, refreshKey]);

  useEffect(() => {
    const controller = new AbortController();
    if (!unitId || !permitted('requests')) {
      setRequestState({ unitId: '', items: [], total: 0, loading: false, refreshing: false, error: null });
      return () => controller.abort();
    }
    setRequestState(previous => (previous.unitId === unitId
      ? { ...previous, loading: previous.items.length === 0 && previous.loading, refreshing: true, error: null }
      : { unitId, items: [], total: 0, loading: true, refreshing: false, error: null }));
    client.listResidentServiceRequests({ unitId, page: 1, page_size: 50, signal: controller.signal }).then(result => {
      if (controller.signal.aborted) return;
      setRequestState({ unitId, items: result.items, total: result.total, loading: false, refreshing: false, error: null });
    }).catch(error => {
      if (!controller.signal.aborted && error?.name !== 'AbortError') {
        setRequestState(previous => ({ ...previous, loading: false, refreshing: false, error }));
      }
    });
    return () => controller.abort();
  }, [client, refreshKey, unitId, permissions.join()]);

  useEffect(() => {
    if (!viewingBilling) return undefined;
    const controller = new AbortController();
    if (!unitId || !permitted('finance')) {
      setBillingState({
        summary: null, summaryError: null, invoices: [], invoicesError: null, payments: [], paymentsError: null,
        loading: false, error: null,
      });
      return () => controller.abort();
    }
    setBillingState(previous => ({ ...previous, loading: true, error: null, summaryError: null, invoicesError: null, paymentsError: null }));
    Promise.allSettled([
      client.getResidentBillingSummary(asOf, { unitId, signal: controller.signal }),
      client.listResidentBillingInvoices(asOf, { unitId, signal: controller.signal }),
      client.listResidentBillingPayments(asOf, { unitId, signal: controller.signal }),
    ]).then(([sumRes, invRes, payRes]) => {
      if (controller.signal.aborted) return;
      const cleanErr = res => (res.status === 'rejected' && res.reason?.name !== 'AbortError' ? res.reason : null);
      setBillingState(previous => ({
        summary: sumRes.status === 'fulfilled' ? sumRes.value : previous.summary,
        summaryError: cleanErr(sumRes),
        invoices: invRes.status === 'fulfilled' ? invRes.value.items : previous.invoices,
        invoicesError: cleanErr(invRes),
        payments: payRes.status === 'fulfilled' ? payRes.value.items : previous.payments,
        paymentsError: cleanErr(payRes),
        loading: false,
        error: null,
      }));
    });
    return () => controller.abort();
  }, [asOf, client, refreshKey, unitId, permissions.join(), viewingBilling]);

  useEffect(() => {
    const controller = new AbortController();
    setNotificationState({ items: [], unreadCount: 0, loading: true, error: null });
    client.listResidentNotifications({ includeRead: showRead, page: 1, page_size: 50, signal: controller.signal }).then(result => {
      if (!controller.signal.aborted) setNotificationState({ items: result.items, unreadCount: result.unread_count, loading: false, error: null });
    })
      .catch(error => { if (!controller.signal.aborted && error?.name !== 'AbortError') setNotificationState(previous => ({ ...previous, loading: false, error })); });
    return () => controller.abort();
  }, [client, refreshKey, showRead, notificationRevision]);

  const residentAccountKey = account?.workspaceKey || account?.accountId || 'resident';
  useRealtimeChannel(client, {
    enabled: Boolean(client),
    onEvent: event => {
      if (event?.kind === 'notification') {
        setNotificationRevision(value => value + 1);
        playNotificationAlertSound();
        showBrowserNotification({
          accountKey: residentAccountKey,
          title: copyText(
            event.action === 'REPAIR_APPOINTMENT_REMINDER'
              ? 'Nhắc lịch hẹn sửa chữa sắp tới'
              : 'Thông báo mới từ Ban quản lý',
          ),
          body: copyText('Nhấn để xem thông báo mới trên Cổng cư dân.'),
          tag: `resident-notice:${event.action || 'general'}`,
          onClick: () => navigateSection('notifications'),
        });
      }
    },
  });

  useEffect(() => {
    if (!selectedRequestId || !unitId || !permitted('requests')) {
      setDetail({ item: null, timeline: [], evidence: [], loading: false, error: null });
      return undefined;
    }
    const controller = new AbortController();
    setDetail(previous => (previous.item?.id === selectedRequestId && previous.item?.unit_id === unitId
      ? { ...previous, error: null }
      : { item: null, timeline: [], evidence: [], loading: true, error: null }));
    Promise.all([
      client.getResidentServiceRequest(selectedRequestId, { signal: controller.signal }),
      client.getResidentServiceRequestTimeline(selectedRequestId, { signal: controller.signal }),
      client.listResidentServiceRequestEvidence(selectedRequestId, { signal: controller.signal }),
    ]).then(([item, timeline, evidence]) => {
      if (controller.signal.aborted) return;
      if (item.id !== selectedRequestId || item.unit_id !== unitId) {
        setDetail({ item: null, timeline: [], evidence: [], loading: false, error: { code: 'ERR-SCOPE-NOTFOUND' } });
        return;
      }
      setDetail({ item, timeline: timeline.items, evidence: evidence.items, loading: false, error: null });
      setRequestState(previous => ({ ...previous, items: previous.items.map(row => row.id === item.id ? item : row) }));
      setEditForm({ title: item.title, description: item.description, priority: item.priority });
    }).catch(error => { if (!controller.signal.aborted && error?.name !== 'AbortError') setDetail(previous => ({ ...previous, loading: false, error })); });
    return () => controller.abort();
  }, [client, refreshKey, detailRevision, selectedRequestId, unitId, permissions.join()]);

  const createRequest = async event => {
    event.preventDefault();
    const errors = {};
    if (!form.unit_id) errors.unit_id = 'Chọn căn hộ đã xác minh.';
    if (!form.category_id) errors.category_id = 'Chọn loại yêu cầu.';
    if (form.title.trim().length < 3) errors.title = 'Nhập tiêu đề dài ít nhất 3 ký tự.';
    if (form.description.trim().length < 3) errors.description = 'Nhập mô tả dài ít nhất 3 ký tự.';
    if (Object.keys(errors).length) {
      setCreateErrors(errors);
      setFeedback(null);
      requestAnimationFrame(() => createErrorSummaryRef.current?.focus());
      return;
    }
    setCreateErrors({});
    setBusy('create'); setFeedback(null);
    try {
      const created = await client.createResidentServiceRequest(form, { idempotencyKey: makeIntent('resident-create') });
      clearIntent('resident-create');
      setForm({ unit_id: '', category_id: '', title: '', description: '', priority: 'MEDIUM' });
      if (created.unit_id) {
        setRequestFiltersByUnit(previous => ({ ...previous, [created.unit_id]: DEFAULT_REQUEST_FILTER }));
      }
      setShowCreate(false); setSelectedRequestId(created.id); setActiveSection('requests'); setRefreshKey(value => value + 1);
      setFeedback({ type: 'success', message: `Đã gửi yêu cầu ${created.code}.` });
    } catch (error) {
      setFeedback({ type: 'error', message: errorText(error), correlationId: error?.correlationId });
    } finally { setBusy(''); }
  };

  const updateRequest = async event => {
    event.preventDefault();
    if (!detail.item) return;
    setBusy('update'); setFeedback(null);
    try {
      const updated = await client.updateResidentServiceRequest(detail.item.id, {
        expected_version: detail.item.version, title: editForm.title, description: editForm.description, priority: editForm.priority,
      }, { idempotencyKey: makeIntent(`resident-update-${detail.item.id}`) });
      clearIntent(`resident-update-${detail.item.id}`); setDetail(previous => ({ ...previous, item: updated })); setRefreshKey(value => value + 1); setFeedback({ type: 'success', message: 'Đã lưu thay đổi yêu cầu.' });
    } catch (error) { setFeedback({ type: 'error', message: errorText(error), correlationId: error?.correlationId }); }
    finally { setBusy(''); }
  };

  const uploadEvidence = async () => {
    if (!detail.item || !evidenceFile) return;
    setBusy('evidence'); setFeedback(null);
    try {
      await client.uploadResidentServiceRequestEvidence(detail.item.id, evidenceFile, { idempotencyKey: makeIntent(`resident-evidence-${detail.item.id}-${evidenceFile.name}`) });
      clearIntent(`resident-evidence-${detail.item.id}-${evidenceFile.name}`); setEvidenceFile(null); setRefreshKey(value => value + 1); setFeedback({ type: 'success', message: 'Đã tải ảnh bằng chứng.' });
    } catch (error) { setFeedback({ type: 'error', message: errorText(error), correlationId: error?.correlationId }); }
    finally { setBusy(''); }
  };

  const markRead = useCallback(async item => {
    if (item.read_at) return;
    try {
      const marked = await client.markResidentNotificationRead(item.id);
      setNotificationState(previous => ({ ...previous, items: previous.items.map(entry => entry.id === marked.id ? marked : entry), unreadCount: Math.max(0, previous.unreadCount - 1) }));
    } catch (error) { setFeedback({ type: 'error', message: errorText(error), correlationId: error?.correlationId }); }
  }, [client]);

  useEffect(() => {
    const target = pendingRead.current;
    if (activeSection === 'requests' && target && detail.item?.id === target.requestId && detail.item.unit_id === target.unitId) {
      pendingRead.current = null;
      void markRead(target.item);
    }
  }, [activeSection, detail.item, markRead]);

  const sectionGroups = [
    {
      id: 'daily',
      title: 'Hằng ngày',
      items: [
        { id: 'overview', label: 'Tổng quan', icon: Home },
        { id: 'requests', label: 'Yêu cầu dịch vụ', icon: ClipboardList, count: requestState.total },
        { id: 'notifications', label: 'Thông báo', icon: Bell, count: notificationState.unreadCount },
        { id: 'commercial', label: 'Tiện ích & Cửa hàng', icon: Store },
        ...(permitted('booking') ? [{ id: 'bookings', label: 'Đặt tiện ích', icon: CalendarClock }] : []),
      ],
    },
    {
      id: 'finance',
      title: 'Tài chính',
      items: [
        { id: 'billing', label: 'Công nợ & hóa đơn', icon: ReceiptText },
        ...(permitted('finance') || permitted('payment') ? [{ id: 'payments', label: 'Thanh toán', icon: ReceiptText }] : []),
        ...(permitted('finance') ? [
          { id: 'services', label: 'Dịch vụ bổ sung', icon: Sparkles },
          { id: 'deposits', label: 'Hồ sơ cọc', icon: WalletCards },
        ] : []),
      ],
    },
    {
      id: 'apartment',
      title: 'Căn hộ và giấy tờ',
      items: [
        { id: 'registration', label: 'Liên kết căn hộ', icon: Link2 },
        ...(permitted('profile') ? [
          { id: 'property', label: 'Hợp đồng & lịch sử', icon: FileCheck2 },
          { id: 'dossiers', label: 'Hồ sơ đăng ký', icon: FolderOpen },
        ] : []),
        ...(permitted('parking') ? [{ id: 'vehicles', label: 'Xe & thẻ', icon: Car }] : []),
        ...(permitted('documents') ? [
          { id: 'documents', label: 'Tài liệu', icon: FileText },
          { id: 'content', label: 'Cẩm nang & lịch', icon: BookOpen },
        ] : []),
      ],
    },
    {
      id: 'support',
      title: 'Hỗ trợ',
      items: [
        { id: 'assistant', label: 'GreenAssistant', icon: Bot },
        { id: 'settings', label: 'Tài khoản', icon: ShieldCheck },
      ],
    },
  ].filter(group => group.items.length > 0);
  const permissionBySection = {
    requests: 'requests',
    billing: 'finance',
    services: 'finance',
    deposits: 'finance',
    vehicles: 'parking',
    bookings: 'booking',
    documents: 'documents',
    content: 'documents',
    property: 'profile',
    dossiers: 'profile',
  };
  const corePermission = permissionBySection[activeSection] || null;
  const coreUnavailable = activeSection === 'payments'
    ? !(permitted('finance') || permitted('payment'))
    : Boolean(corePermission && !permitted(corePermission));
  const debtReminder = <ResidentDebtReminder balances={debtBalances} units={profile.data?.units} unitId={unitId} onOpen={openPayment} />;
  const accessNotice = <section className="surface resident-access-notice" aria-label={copyText("Xác minh quyền sử dụng căn hộ")}>
    <h2>{profile.loading ? copyText("Đang kiểm tra thông tin căn hộ") : profile.error ? copyText("Chưa tải được thông tin căn hộ") : unitId ? copyText("Cần xác nhận quyền sử dụng") : copyText("Chưa có căn hộ được gắn vào tài khoản")}</h2>
    <p role="status">{profile.loading ? copyText("Đang xác minh quyền truy cập căn hộ…") : profile.error ? copyText("Chưa kiểm tra được quyền truy cập. Bạn có thể tải lại thông tin căn hộ.") : unitId ? copyText("Căn hộ này chưa cấp quyền sử dụng mục bạn vừa chọn.") : copyText("Ban quản lý cần xác nhận căn hộ trước khi bạn gửi phản ánh hoặc xem hóa đơn.")}</p>
    {!profile.loading && <p>{copyText("Liên hệ Ban quản lý để kiểm tra quan hệ cư trú hoặc quyền được ủy quyền. Bạn vẫn có thể mở GreenAssistant để xem hướng dẫn.")}</p>}
    <div className="portal-actions"><button type="button" className="button-secondary" disabled={profile.loading} onClick={() => { profile.refresh(); retryAll(); }}><RefreshCw size={16} aria-hidden="true" />{copyText("Tải lại thông tin căn hộ")}</button><button type="button" className="button-secondary" onClick={() => setActiveSection('assistant')}>{copyText("Mở GreenAssistant")}</button></div>
  </section>;

  return <div className="resident-shell">
    <header className="resident-header"><div className="resident-brand"><GreenCityLogo /><span className="resident-brand-divider" /><div><strong>{copyText("Cổng cư dân")}</strong></div></div><div className="resident-header-scope"><Building2 size={17} aria-hidden="true" /><label htmlFor="resident-site-select">{copyText("Khu đô thị")}</label><select id="resident-site-select" value={account.activeSiteId || ''} disabled={isSwitchingSite || account.allowedSites.length < 2} onChange={event => onSwitchSite?.(event.target.value)}>{account.allowedSites.map(site => <option key={site.id} value={site.id}>{site.name}</option>)}</select>{siteSwitchError && <small role="alert">{copyText(errorText(siteSwitchError))}</small>}</div><div className="resident-header-user"><LanguageSelect /><ThemeToggle /><button type="button" className="resident-logout" onClick={() => navigateSection("settings")}><UserRound size={16} aria-hidden="true" />{copyText("Tài khoản")}</button><button type="button" className="resident-logout" onClick={onLogout} aria-label={copyText("Đăng xuất")}><LogOut size={16} aria-hidden="true" /><span className="resident-sign-out-text">{copyText("Đăng xuất")}</span></button></div></header>
<div className="portal-unit-selector"><label>{copyText("Căn hộ đang xem")}<select aria-label={copyText('Căn hộ đang xem')} value={unitId} disabled={profile.loading} onChange={event => { setUnitId(event.target.value); if (activeSection !== 'commercial') navigateSection("overview"); selectRequest(null); setShowCreate(false); setFeedback(null); setForm({ unit_id: event.target.value, category_id: "", title: "", description: "", priority: "MEDIUM" }); }}>{profile.data?.units?.map(u => <option key={u.id} value={u.id}>{u.unit_number} · {u.building_name}</option>)}</select></label><State state={profile} /></div>
    {activeSection !== 'overview' && debtReminder}
    <div className="resident-body"><aside className="resident-nav" aria-label={copyText("Điều hướng cổng cư dân")}>{sectionGroups.map(group => <div key={group.id} className="resident-nav-group" role="group" aria-label={copyText(group.title)}><p className="resident-nav-group-label" aria-hidden="true">{copyText(group.title)}</p>{group.items.map(section => { const Icon = section.icon; return <button key={section.id} type="button" role="tab" data-section={section.id} aria-selected={activeSection === section.id} className={activeSection === section.id ? 'is-active' : ''} onPointerEnter={section.id === 'assistant' ? () => setAssistantNavHover(value => value + 1) : undefined} onClick={() => navigateSection(section.id)}>{section.id === 'assistant' ? <GreenPet className="nav-assistant-logo" hoverSignal={assistantNavHover} /> : <Icon size={18} aria-hidden="true" />}<span>{copyText(section.label)}</span>{section.count > 0 && <b>{section.count}</b>}</button>; })}</div>)}<div className="resident-nav-note"><ShieldCheck size={18} aria-hidden="true" /><p><strong>{copyText("Bảo mật thông tin")}</strong>{copyText("Bạn chỉ xem được thông tin của căn hộ đã gắn với tài khoản của mình.")}</p></div></aside><main className="resident-main" role="tabpanel" tabIndex={-1}><LazySection resetKey={`${unitId}:${activeSection}`}>{activeSection === 'commercial' ? <div key="commercial"><ResidentCommercialPanel client={client} unitId={unitId} units={profile.data?.units || []} onSelectUnit={id => setUnitId(id)} onOpenAssistant={() => navigateSection('assistant')} onComplainAboutStore={store => { setActiveSection('requests'); setShowCreate(true); setForm(prev => ({ ...prev, unit_id: unitId || prev.unit_id, title: `[${store.code}] Phản ánh dịch vụ tại ${store.brand_name}`.slice(0, 200), description: `Cơ sở kinh doanh: ${store.brand_name} (${store.code})\nNội dung phản ánh: ` })); }} /></div> : <div key={`${unitId}:${activeSection}`}>{coreUnavailable && accessNotice}{activeSection === 'registration' && <ResidentRegistrationWorkspace client={client} unitId={unitId} apartmentCode={apartmentCode} isOwner={Boolean(unitId && profile.data?.selected_unit_id === unitId && profile.data.relationships?.some(relationship => relationship.relationship_type === 'owner'))} />}{activeSection === 'assistant' && <><GroundedAssistantPanel client={client} unitId={unitId} roles={account.roles} /><AiOperationsHub client={client} unitId={unitId} roles={account.roles} /></>}
      {activeSection === 'overview' && <ResidentOverview
        client={client}
        unitId={unitId}
        canReadPublications={Boolean(unitId && permitted('documents'))}
        profileLoading={profile.loading}
        notifications={notificationState}
        onRetryNotifications={() => setNotificationRevision(value => value + 1)}
        onOpenNotification={id => navigateSection('notifications', id)}
        onOpenInbox={() => navigateSection('notifications')}
        onOpenPublications={() => navigateSection('content')}
      >
        <ResidentHomeActionStrip
          balances={debtBalances}
          profileLoading={profile.loading}
          profileError={profile.error}
          unitId={unitId}
          permitted={permitted}
          requestState={requestState.unitId === unitId ? requestState : { items: [] }}
          onNavigateSection={navigateSection}
          onOpenWaitingRequest={openWaitingRequest}
          onStartNewRequest={() => {
            setShowCreate(true);
            setForm(prev => ({ ...prev, unit_id: unitId || prev.unit_id }));
            navigateSection('requests');
          }}
        />
        {debtReminder}
      </ResidentOverview>}
      {activeSection === 'settings' && <>
        <State state={{ error: passwordChangeError }} />
        <SettingsPanel client={client} onChangePassword={onChangePassword} onLogoutAll={onLogoutAll}>
          {profile.data && <ResidentProfilePanel
            profile={profile.data}
            unitId={unitId}
            onOpenDossiers={permitted('profile') ? () => navigateSection('dossiers') : undefined}
          />}
        </SettingsPanel>
      </>}
      {unitId && <>{activeSection === 'property' && permitted('profile') && <PropertyWorkflowPanel client={client} unitId={unitId} profile={profile.data} />}{activeSection === 'dossiers' && permitted('profile') && <DossiersPanel client={client} unitId={unitId} profile={profile.data} />}{activeSection === 'vehicles' && permitted('parking') && <VehiclesPanel client={client} unitId={unitId} />}{activeSection === 'bookings' && permitted('booking') && <BookingsPanel client={client} unitId={unitId} />}{activeSection === 'services' && permitted('finance') && <ServicesPanel client={client} unitId={unitId} />}{activeSection === 'payments' && (permitted('finance') || permitted('payment')) && <PaymentsPanel client={client} unitId={unitId} paymentOnly={!permitted('finance')} focusedInvoiceId={paymentTarget?.unitId === unitId ? paymentTarget.invoiceId : undefined} trackedPaymentId={trackedPayment?.unitId === unitId ? trackedPayment.id : undefined} onTrackPayment={setTrackedPayment} onDebtChange={refreshDebt} />}{activeSection === 'deposits' && permitted('finance') && <DepositsPanel client={client} unitId={unitId} />}{activeSection === 'documents' && permitted('documents') && <DocumentsPanel client={client} unitId={unitId} />}{activeSection === 'content' && permitted('documents') && <ContentPanel client={client} unitId={unitId} />}</>}{activeSection === 'requests' && permitted('requests') && <ResidentRequestsPanel client={client} account={account} options={{ ...options, units: options.units.filter(u => u.id === unitId) }} optionsError={optionsError} requestState={requestState} selectedRequestId={selectedRequestId} setSelectedRequestId={selectRequest} requestFilter={currentRequestFilter} onRequestFilterChange={updateRequestFilter} onBackToOrigin={requestReturnSection ? () => navigateSection(requestReturnSection) : undefined} backOriginLabel={requestReturnSection === 'notifications' ? 'Quay lại thông báo' : requestReturnSection === 'overview' ? 'Quay lại tổng quan' : ''} noticeTarget={noticeTarget} detail={detail} showCreate={showCreate} setShowCreate={setShowCreate} form={form} setForm={setForm} createErrors={createErrors} setCreateErrors={setCreateErrors} createErrorSummaryRef={createErrorSummaryRef} busy={busy} feedback={feedback} setFeedback={setFeedback} onCreate={createRequest} onUpdate={updateRequest} editForm={editForm} setEditForm={setEditForm} evidenceFile={evidenceFile} setEvidenceFile={setEvidenceFile} onUploadEvidence={uploadEvidence} onRetry={retryAll} onRefreshDetail={() => setDetailRevision(value => value + 1)} />}{activeSection === 'billing' && permitted('finance') && <><ResidentBillingPanel billingState={billingState} asOf={asOf} onRetry={retryAll} client={client} unitNumber={selectedUnit?.unit_number} payableInvoices={payableInvoices} onOpenPayment={invoiceId => openPayment(unitId, invoiceId)} /><ReceivablePanel client={client} unitId={unitId} /></>}{activeSection === 'notifications' && <ResidentNotificationsPanel client={client} accountKey={residentAccountKey} notificationState={notificationState} showRead={showRead} setShowRead={setShowRead} onMarkRead={markRead} onRetry={retryAll} onOpenRequest={openRequestNotice} targetId={notificationTargetId} />}</div>}</LazySection></main></div>
    <footer className="resident-footer"><span>{copyText("GreenCity · Cổng cư dân")}</span><span>{copyText("Khu đô thị: ")}{copyText(account.site)}</span></footer>
    <div className="resident-chat-tools" data-open-panel={openSupportPanel || undefined}>
      {!(unitId && profile.data && !permitted('requests')) && (
        <ResidentSupportChat
          key={unitId}
          unitId={unitId}
          accountKey={residentAccountKey}
          client={client}
          open={openSupportPanel === 'staff'}
          onOpenChange={setResidentChatOpen}
          onOpenAssistant={() => setAssistantOpen(true)}
          onOpenServiceRequest={unitId && permitted('requests') ? linked => {
            if (!linked?.id) return;
            setResidentChatOpen(false);
            setShowCreate(false);
            setFeedback(null);
            setRequestFiltersByUnit(previous => ({ ...previous, [unitId]: DEFAULT_REQUEST_FILTER }));
            selectRequest(linked.id);
            setNoticeTarget({ requestId: linked.id, unitId, nonce: Date.now() });
            setDetailRevision(value => value + 1);
            setRefreshKey(value => value + 1);
            navigateSection('requests');
          } : undefined}
          onCreateServiceRequest={unitId && permitted('requests') ? () => {
            setResidentChatOpen(false);
            setShowCreate(true);
            setForm(prev => ({ ...prev, unit_id: unitId || prev.unit_id }));
            navigateSection('requests');
          } : undefined}
        />
      )}
      <GreenAssistantLauncher
        accountId={account.accountId || 'resident'}
        client={client}
        unitId={unitId}
        isOpen={openSupportPanel === 'assistant'}
        onOpenChange={setAssistantOpen}
        launcherLabel="Trò chuyện nhanh GreenAssistant"
        historyKey={`${ASSISTANT_STORAGE_KEY}:${account.workspaceKey || account.accountId || 'resident'}`}
        suggestions={getResidentFallbackQuickPrompts(unitId && profile.data ? {
          canFinance: permitted('finance'),
          canPayment: permitted('payment'),
          canRequests: permitted('requests'),
          canBooking: permitted('booking'),
          canDocuments: permitted('documents'),
          canParcels: Array.isArray(account.residentUnitIds) ? account.residentUnitIds.includes(unitId) : true,
          canDirectory: permitted('documents') || permitted('requests') || permitted('booking'),
        } : undefined)}
        onOpenTab={sectionId => navigateSection(sectionId)}
        onApplyProposedRequest={proposal => {
          if (proposal.unit_id) setUnitId(proposal.unit_id);
          if (proposal.kind === 'CREATE_AMENITY_PROPOSAL') {
            navigateSection('commercial');
            return;
          }
          setActiveSection('requests');
          setShowCreate(true);
          setForm(prev => ({
            ...prev,
            unit_id: proposal.unit_id || unitId || prev.unit_id,
            category_id: proposal.category_id || prev.category_id,
            priority: proposal.priority || 'MEDIUM',
            title: proposal.title || prev.title,
            description: proposal.description || prev.description,
          }));
        }}
      />
    </div>
  </div>;
}
