import { notificationCopy } from '../preferences/serverCopy.js';
import { errorMessage, messageLocale, codeLabel, message as copyText, phrase } from "../preferences/messages.js";
import { clearApartmentLink, initialApartmentLink } from '../data/activationLinks.js';
import { LanguageSelect, ThemeToggle } from '../preferences/Preferences.jsx';
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowUpRight, Bell, BookOpen, Bot, Building2, CalendarClock, Car, CheckCircle2, CircleAlert,
  ClipboardList, FileCheck2, FileImage, FileText, FolderOpen, Home, Link2, LoaderCircle, LogOut, Paperclip, ReceiptText, RefreshCw,
  Send, ShieldCheck, Sparkles, Store, WalletCards, X,
} from 'lucide-react';
import { LazySection, lazyNamed } from './LazySection';
import { NotificationAcknowledgement } from './NotificationAcknowledgement';
import { GreenCityLogo } from './GreenCityLogo';
import { GreenPet } from './assistant/GreenPet';
import { GreenAssistantLauncher } from './assistant/GreenAssistantLauncher';
import { ASSISTANT_STORAGE_KEY } from '../data/assistantStore';
import { ResidentProfilePanel, RequestConversation, State, money, usePortalData } from './PortalPanels';
import { RequestPhoto } from './RequestPhoto';
import { DraftTranslationBar, TranslatedRecord } from './TranslationControls';
import { ResidentCommercialQuickStrip } from './ResidentCommercialQuickStrip';

const PropertyWorkflowPanel = lazyNamed(() => import('./PropertyWorkflowPanel'), 'PropertyWorkflowPanel');
const ReceivablePanel = lazyNamed(() => import('./FinancialControlPanel'), 'ReceivablePanel');
const GroundedAssistantPanel = lazyNamed(() => import('./SadExtensionPanels'), 'GroundedAssistantPanel');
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
        <input type="file" accept="image/png,image/jpeg" disabled={busy} onChange={event => {
          setPhoto(event.target.files?.[0] || null);
          intent.current = null;
        }} />
      </label>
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
  const readyId = detail.item?.id;
  useEffect(() => {
    if (readyId && readyId === noticeTarget?.requestId) {
      detailHeading.current?.focus({ preventScroll: true });
      detailHeading.current?.scrollIntoView({ block: 'start' });
    }
  }, [readyId, noticeTarget]);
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

  const evidenceSection = (<section className="resident-subsection"><div className="resident-subsection-heading"><h3><Paperclip size={16} aria-hidden="true" />{copyText("Ảnh bằng chứng")}</h3><span>{detail.evidence.length}</span></div>{detail.evidence.length > 0 && <ul className="resident-evidence-list">{detail.evidence.map(item => <li key={item.id}><FileImage size={17} aria-hidden="true" /><div><strong>{item.original_name}</strong><span>{Math.max(1, Math.round(item.size_bytes / 1024))} KB · {formatTime(item.created_at)}</span></div></li>)}</ul>}{editable && <div className="resident-upload-row"><label className="resident-file-input"><Paperclip size={16} aria-hidden="true" /><span>{evidenceFile?.name || copyText("Chọn ảnh PNG/JPEG")}</span><input type="file" accept="image/png,image/jpeg" onChange={event => setEvidenceFile(event.target.files?.[0] || null)} /></label><button type="button" className="button-secondary" onClick={onUploadEvidence} disabled={!evidenceFile || busy === 'evidence'}>{busy === 'evidence' ? copyText("Đang tải…") : copyText("Tải ảnh lên")}</button></div>}</section>);

  return <div className="resident-page resident-request-page">
      <div className="resident-page-heading">
      <div><p className="resident-eyebrow">{copyText("Không gian của tôi")}</p><h1>{copyText("Yêu cầu dịch vụ")}</h1><p>{copyText("Gửi phản ánh tới Ban quản lý và theo dõi tiến độ theo căn hộ đã xác minh.")}</p></div>
      <div className="resident-heading-actions"><button className="resident-primary" type="button" onClick={() => { setFeedback(null); setCreateErrors({}); setShowCreate(true); }}><Send size={16} aria-hidden="true" />{copyText("Tạo yêu cầu")}</button></div>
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
      {!requestState.loading && !requestState.error && <section className="surface resident-list-card" aria-label={copyText("Danh sách yêu cầu")}>
        <div className="resident-card-heading"><div><h2>{copyText("Yêu cầu của tôi")}</h2><p>{phrase("{0} hồ sơ trong phạm vi hiện tại", requestState.total)}</p></div><span className="resident-count-badge">{requestState.total}</span></div>
        {requestState.items.length === 0 ? <div className="resident-empty"><ClipboardEmpty /><h3>{copyText(requestState.total > 0 ? "Không có yêu cầu trên trang hiện tại" : "Chưa có yêu cầu nào")}</h3><p>{copyText(requestState.total > 0 ? "Các hồ sơ nằm ngoài trang danh sách đầu tiên. Bạn có thể tải lại danh sách để cập nhật." : "Gửi yêu cầu đầu tiên để Ban quản lý có thể hỗ trợ bạn.")}</p><button type="button" className="button-secondary" onClick={() => (requestState.total > 0 ? onRetry() : setShowCreate(true))}>{copyText(requestState.total > 0 ? "Tải lại danh sách" : "Tạo yêu cầu")}</button></div> : <div className="resident-request-list">{requestState.items.map(item => <button key={item.id} type="button" className={`resident-request-row ${selectedRequestId === item.id ? 'is-selected' : ''}`} onClick={() => setSelectedRequestId(item.id)}><div><strong>{item.title}</strong><span>{item.code} · {formatTime(item.created_at)}</span></div><div><RequestStatus status={item.status} /><small>{copyText("Hạn SLA ")}{formatTime(item.sla_deadline)}</small></div></button>)}</div>}
      </section>}
      <section className="surface resident-detail-card" aria-label={copyText("Chi tiết yêu cầu")}>
        {!selectedRequestId && <div className="resident-detail-empty"><ArrowUpRight size={28} aria-hidden="true" /><h2>{copyText("Chọn một yêu cầu")}</h2><p>{copyText("Chi tiết, lịch sử và ảnh bằng chứng sẽ hiển thị ở đây.")}</p></div>}
        {selectedRequestId && detail.loading && <div className="resident-detail-empty"><LoaderCircle className="request-spinner" size={24} aria-hidden="true" /><p>{copyText("Đang tải hồ sơ…")}</p></div>}
        {selectedRequestId && detail.error && <div className="resident-detail-empty"><ResidentError title={copyText("Không tải được chi tiết")} error={detail.error} onRetry={onRefreshDetail} /></div>}
        {selectedRequestId && !detail.loading && !detail.error && detail.item?.id === selectedRequestId && <TranslatedRecord client={client} resourceType="SERVICE_REQUEST" resourceId={detail.item.id} version={detail.item.version} unitId={detail.item.unit_id} original={{ title: detail.item.title, description: detail.item.description, resident_result: detail.item.resident_result?.summary || '' }}>{({ values, controls, isShowingTranslation }) => <>
          <div className="resident-detail-heading"><div><p className="resident-eyebrow">{detail.item.code}</p><h2 ref={detailHeading} tabIndex={-1}>{values.title}</h2><p>
            {requestUnit && <>{phrase('Căn {0}', requestUnit.unit_number)} · </>}
            {copyText('Cập nhật ')}{formatTime(detail.item.updated_at)}
          </p></div><RequestStatus status={detail.item.status} /></div>
          {controls}<ResidentRequestProgress client={client} request={detail.item} onRefresh={onRefreshDetail} resultSummaryOverride={values.resident_result} />
          {detail.item.status === 'WAITING_INFO' && <><RequestConversation key={detail.item.id} client={client} requestId={detail.item.id} onChange={onRetry} />{evidenceSection}</>}
          <dl className="resident-detail-facts"><div><dt>{copyText("Ưu tiên")}</dt><dd>{copyText(PRIORITY_LABELS[detail.item.priority]) || codeLabel(detail.item.priority)}</dd></div><div><dt>{copyText("Hạn SLA")}</dt><dd>{formatTime(detail.item.sla_deadline)}</dd></div><div><dt>{copyText("Ngày tạo")}</dt><dd>{formatTime(detail.item.created_at)}</dd></div><div><dt>{copyText("Phiên bản")}</dt><dd>{detail.item.version}</dd></div></dl>
          <p className="resident-description">{isShowingTranslation ? values.description : copyText(values.description)}</p>
          {detail.item.status !== 'WAITING_INFO' && <RequestConversation
            key={detail.item.resident_recheck?.id || detail.item.id} client={client} requestId={detail.item.id}
            readOnly={detail.item.resident_recheck?.state === 'PENDING'} onChange={onRetry} />}
          {editable && <form className="resident-edit-form" onSubmit={onUpdate}><h3>{copyText("Chỉnh sửa khi đang tiếp nhận")}</h3><label>{copyText("Tiêu đề")}<input value={editForm.title} onChange={event => setEditForm(previous => ({ ...previous, title: event.target.value }))} minLength={3} maxLength={200} /></label><label>{copyText("Ưu tiên")}<select value={editForm.priority} onChange={event => setEditForm(previous => ({ ...previous, priority: event.target.value }))}><option value="LOW">{copyText(PRIORITY_LABELS.LOW)}</option><option value="MEDIUM">{copyText(PRIORITY_LABELS.MEDIUM)}</option><option value="HIGH">{copyText(PRIORITY_LABELS.HIGH)}</option><option value="URGENT">{copyText(PRIORITY_LABELS.URGENT)}</option></select></label><label>{copyText("Mô tả")}<textarea rows={3} value={editForm.description} onChange={event => setEditForm(previous => ({ ...previous, description: event.target.value }))} minLength={3} maxLength={4000} /></label><DraftTranslationBar client={client} text={editForm.description} suggestedTargetLanguage="vi" onReplace={val => setEditForm(previous => ({ ...previous, description: val }))} onAppendBilingual={val => setEditForm(previous => ({ ...previous, description: val }))} /><button className="button-secondary" type="submit" disabled={busy === 'update'}>{busy === 'update' ? copyText("Đang lưu…") : copyText("Lưu thay đổi")}</button></form>}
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

function ResidentDebtReminder({ client, units, unitId, revision, onOpen, onBalancesChange }) {
  const [balances, setBalances] = useState(null);
  useEffect(() => {
    const controller = new AbortController();
    let inFlight = false;
    async function check() {
      if (inFlight || controller.signal.aborted || document.hidden) return;
      inFlight = true;
      try {
        const result = await client.portalGet('/payment-reminders', {}, { signal: controller.signal });
        if (!controller.signal.aborted && Array.isArray(result.items)) {
          const next = { client, items: result.items };
          setBalances(next);
          onBalancesChange?.(next);
        }
      } catch (error) {
        if (!controller.signal.aborted && [401, 403, 404].includes(error.status)) {
          setBalances(null);
          onBalancesChange?.(null);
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
  }, [client, revision, onBalancesChange]);

  if (!units?.length || balances?.client !== client) return null;
  const amounts = new Map(balances.items.map(row => [row.unit_id, row.outstanding_vnd]));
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
  RECEIVED: 'Đã nhận tiền · Chờ phân bổ',
  ALLOCATING: 'Đang phân bổ',
  PARTIALLY_ALLOCATED: 'Đã phân bổ một phần',
  ALLOCATED: 'Đã phân bổ',
  OVERPAID: 'Có khoản thu thừa',
  REVERSED: 'Khoản thu đã được điều chỉnh',
};

function ResidentBillingPanel({ billingState, onRetry, asOf, client, unitNumber, payableInvoices, onOpenPayment }) {
  const payableById = new Map((payableInvoices.data?.items || []).map(invoice => [invoice.id, invoice]));
  const allFailed = Boolean(billingState.summaryError && billingState.invoicesError && billingState.paymentsError);
  return <div className="resident-page">
    <div className="resident-page-heading">
      <h1>{copyText('Công nợ & hóa đơn')}</h1>
      <span className="resident-asof"><CalendarClock size={15} aria-hidden="true" />{phrase('Số liệu đến {0} (Giờ VN)', formatTime(asOf))}</span>
    </div>
    {(billingState.error || allFailed) && <ResidentError title={copyText("Không tải được dữ liệu tài chính")} error={billingState.error || billingState.summaryError} onRetry={onRetry} />}
    {billingState.loading && <div className="resident-loading" role="status"><LoaderCircle className="request-spinner" size={20} aria-hidden="true" />{copyText('Đang tải công nợ…')}</div>}
    {!billingState.loading && !billingState.error && !allFailed && <>
      {billingState.summaryError ? (
        <ResidentError title={copyText('Chưa tải được tổng công nợ')} error={billingState.summaryError} onRetry={onRetry} />
      ) : (
        <section className="resident-billing-hero">
          <div><p>{copyText('Tổng dư nợ phải trả')}</p><strong>{formatVnd(billingState.summary?.total_ar_balance_vnd)}</strong>
            {unitNumber && <span>{phrase('Căn {0}', unitNumber)}</span>}</div>
          <WalletCards size={38} aria-hidden="true" />
        </section>
      )}
      <section className="surface resident-table-card" aria-label={copyText('Hóa đơn của tôi')}>
        <div className="resident-card-heading">
          <div><h2>{copyText('Hóa đơn đã phát hành')}</h2></div>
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
        <div className="resident-card-heading"><h2>{copyText('Khoản thu đã ghi nhận')}</h2></div>
        {billingState.paymentsError ? (
          <ResidentError title={copyText('Chưa tải được khoản thu đã ghi nhận')} error={billingState.paymentsError} onRetry={onRetry} />
        ) : <>
          {billingState.payments.some(item => ['RECEIVED', 'ALLOCATING', 'PARTIALLY_ALLOCATED'].includes(item.processing_status)) &&
            <p className="resident-muted resident-table-empty">{copyText('Công nợ cập nhật khi khoản thu được phân bổ vào hóa đơn.')}</p>}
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
  client,
  balances,
  profileLoading,
  profileError,
  unitId,
  selectedUnit,
  permitted,
  requestState,
  notificationState,
  onNavigateSection,
  onStartNewRequest,
}) {
  if (profileLoading || profileError) return null;
  if (!unitId) {
    return (
      <section className="surface portal-stack" style={{ marginBottom: 16 }} aria-label={copyText('Hướng dẫn bước đầu cho cư dân')}>
        <h2>{copyText('Bước đầu: Liên kết căn hộ của bạn')}</h2>
        <p>{copyText('Tài khoản hiện chưa gắn với căn hộ có hiệu lực. Hãy nhập mã kích hoạt nhận tại quầy hoặc gửi hồ sơ liên kết căn hộ để sử dụng Yêu cầu dịch vụ và tra cứu Công nợ.')}</p>
        <div className="portal-actions">
          <button type="button" className="resident-primary" onClick={() => onNavigateSection('registration')}>
            <Link2 size={16} aria-hidden="true" /> {copyText('Liên kết căn hộ ngay')}
          </button>
        </div>
      </section>
    );
  }
  const waitingReplyCount = (requestState.items || []).filter(item => item.status === 'WAITING_INFO').length;
  const openRequestCount = (requestState.items || []).filter(item => !['CLOSED', 'CANCELLED'].includes(item.status)).length;
  const unitDebtVnd = balances && balances.client === client && Array.isArray(balances.items)
    ? Number(balances.items.find(row => row.unit_id === unitId)?.outstanding_vnd || 0)
    : null;
  return (
    <section className="surface portal-stack" style={{ marginBottom: 16 }} aria-label={copyText('Việc cần chú ý của căn hộ')}>
      <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
        <div>
          <h2>{phrase('Tổng quan nhanh · Căn {0}', selectedUnit?.unit_number || '')}</h2>
          <p className="resident-muted">{copyText('Truy cập nhanh các mục cần phản hồi hoặc theo dõi định kỳ.')}</p>
        </div>
      </div>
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
              {waitingReplyCount > 0
                ? copyText('Ban quản lý đang chờ thêm thông tin từ bạn.')
                : copyText('Gửi phản ánh kỹ thuật, vệ sinh hoặc theo dõi tiến độ.')}
            </span>
            <div className="portal-actions">
              <button
                type="button"
                className={waitingReplyCount > 0 ? 'resident-primary' : 'button-secondary'}
                onClick={() => (openRequestCount > 0 || waitingReplyCount > 0 ? onNavigateSection('requests') : onStartNewRequest())}
              >
                {openRequestCount > 0 || waitingReplyCount > 0 ? copyText('Xem yêu cầu dịch vụ') : copyText('Gửi phản ánh mới')}
              </button>
            </div>
          </article>
        )}
        <article className="portal-record" style={{ padding: 14, display: 'grid', gap: 6 }}>
          <strong>
            {notificationState.unreadCount > 0
              ? phrase('{0} thông báo chưa đọc', notificationState.unreadCount)
              : copyText('Hộp thư thông báo')}
          </strong>
          <span className="resident-muted">
            {notificationState.unreadCount > 0
              ? copyText('Kiểm tra thông báo mới từ Ban quản lý khu đô thị.')
              : copyText('Hiện không có thông báo chưa đọc.')}
          </span>
          <div className="portal-actions">
            <button type="button" className="button-secondary" onClick={() => onNavigateSection('notifications')}>
              {copyText('Mở hộp thư thông báo')}
            </button>
          </div>
        </article>
        {(permitted('finance') || permitted('payment')) && (
          <article className="portal-record" style={{ padding: 14, display: 'grid', gap: 6 }}>
            <strong>
              {unitDebtVnd > 0
                ? phrase('Còn phải trả {0}', formatVnd(unitDebtVnd))
                : copyText('Công nợ & Hóa đơn tháng')}
            </strong>
            <span className="resident-muted">
              {unitDebtVnd > 0
                ? copyText('Căn hộ đang có khoản phí cần thanh toán · Đối chiếu hóa đơn và thanh toán ngay.')
                : unitDebtVnd === 0
                  ? copyText('Hiện không còn khoản phải trả tồn đọng · Xem lịch sử hóa đơn và biên lai.')
                  : copyText('Đối chiếu hóa đơn phát hành, biên lai và thanh toán trực tuyến.')}
            </span>
            <div className="portal-actions">
              <button
                type="button"
                className={unitDebtVnd > 0 ? 'resident-primary' : 'button-secondary'}
                onClick={() => onNavigateSection(permitted('finance') ? 'billing' : 'payments')}
              >
                {copyText(permitted('finance') ? 'Mở công nợ & hóa đơn' : 'Mở thanh toán')}
              </button>
            </div>
          </article>
        )}
      </div>
    </section>
  );
}

const followUpActions = {
  RESIDENT_REQUEST_NEEDS_INFO: 'Mở để bổ sung', RESIDENT_REQUEST_RESULT: 'Xem kết quả xử lý',
  RESIDENT_REQUEST_RECHECK_REVIEWED: 'Xem phản hồi của Chăm sóc khách hàng',
  RESIDENT_REQUEST_RECHECK_REDISPATCH: 'Xem tiến độ điều phối',
  RESIDENT_REQUEST_COMPLAINT_RESOLVED: 'Xem kết quả khiếu nại',
};
const isUuid = value => typeof value === 'string' && /^[\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12}$/i.test(value);

function ResidentNotificationsPanel({ client, notificationState, showRead, setShowRead, onMarkRead, onRetry, onOpenRequest }) {
  const [openError, setOpenError] = useState(false);
  return <div className="resident-page">
    <div className="resident-page-heading"><div><h1>{copyText('Thông báo')}</h1><p>{copyText('Thông báo của bạn trong khu đô thị đang xem.')}</p></div>
      <label className="resident-toggle"><input type="checkbox" checked={showRead} onChange={event => setShowRead(event.target.checked)} />{copyText('Hiện đã đọc')}</label></div>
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
        return <article key={item.id} className={`resident-notification ${item.read_at ? 'is-read' : 'is-unread'}`}>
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
  const [apartmentCode, setApartmentCode] = useState(initialApartmentLink);
  const [activeSection, setActiveSection] = useState(apartmentCode ? 'registration' : window.location.hash === '#/resident-payment' ? 'payments' : 'profile');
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
  const [noticeTarget, setNoticeTarget] = useState(null);
  const pendingRead = useRef(null);
  const [detailRevision, setDetailRevision] = useState(0);
  const [refreshKey, setRefreshKey] = useState(0);
  const [showRead, setShowRead] = useState(false);
  const [feedback, setFeedback] = useState(null);
  const [busy, setBusy] = useState('');
  const [options, setOptions] = useState({ buildings: [], categories: [], units: [] });
  const [optionsError, setOptionsError] = useState(null);
  const [requestState, setRequestState] = useState({ items: [], total: 0, loading: true, error: null });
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
  const [debtBalances, setDebtBalances] = useState(null);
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

  function navigateSection(section) {
    setPaymentTarget(null);
    setActiveSection(section);
    if (section === 'notifications') setNotificationRevision(value => value + 1);
  }

  function selectRequest(id) {
    pendingRead.current = null;
    setNoticeTarget(null);
    setEvidenceFile(null);
    setSelectedRequestId(id);
  }

  function openRequestNotice(item) {
    const { unit_id: targetUnitId, service_request_id: requestId } = item.template_snapshot;
    if (!profile.data?.units?.some(unit => unit.id === targetUnitId && unit.permissions?.includes('requests'))) return false;
    selectRequest(requestId);
    const target = { requestId, unitId: targetUnitId };
    setNoticeTarget(target);
    pendingRead.current = item.read_at ? null : { ...target, item };
    setDetail({ item: null, timeline: [], evidence: [], loading: true, error: null });
    setDetailRevision(value => value + 1);
    setUnitId(targetUnitId);
    setShowCreate(false);
    setFeedback(null);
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
    setRequestState({ items: [], total: 0, loading: true, error: null });
    if (!unitId || !permitted('requests')) { setRequestState({ items: [], total: 0, loading: false }); return () => controller.abort(); }
    client.listResidentServiceRequests({ unitId, page: 1, page_size: 50, signal: controller.signal }).then(result => {
      if (controller.signal.aborted) return;
      setRequestState({ items: result.items, total: result.total, loading: false, error: null });
    }).catch(error => {
      if (!controller.signal.aborted && error?.name !== 'AbortError') setRequestState(previous => ({ ...previous, loading: false, error }));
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

  useEffect(() => {
    if (!selectedRequestId || !unitId || !permitted('requests')) {
      setDetail({ item: null, timeline: [], evidence: [], loading: false, error: null });
      return undefined;
    }
    const controller = new AbortController();
    setDetail({ item: null, timeline: [], evidence: [], loading: true, error: null });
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

  const sections = [
    { id: 'profile', label: 'Hồ sơ & căn hộ', icon: Home },
    { id: 'commercial', label: 'Tiện ích & Cửa hàng', icon: Store },
    { id: 'registration', label: 'Liên kết căn hộ', icon: Link2 },
    ...(permitted('profile') ? [{ id: 'property', label: 'Hợp đồng & lịch sử', icon: FileCheck2 }, { id: 'dossiers', label: 'Hồ sơ đăng ký', icon: FolderOpen }] : []),
    ...(permitted('parking') ? [{ id: 'vehicles', label: 'Xe & thẻ', icon: Car }] : []),
    ...(permitted('booking') ? [{ id: 'bookings', label: 'Đặt tiện ích', icon: CalendarClock }] : []),
    ...(permitted('finance') ? [{ id: 'services', label: 'Dịch vụ bổ sung', icon: Sparkles }, { id: 'deposits', label: 'Hồ sơ cọc', icon: WalletCards }] : []),
    ...(permitted('finance') || permitted('payment') ? [{ id: 'payments', label: 'Thanh toán', icon: ReceiptText }] : []),
    ...(permitted('documents') ? [{ id: 'documents', label: 'Tài liệu', icon: FileText }, { id: 'content', label: 'Cẩm nang & lịch', icon: BookOpen }] : []),
    { id: 'assistant', label: 'GreenAssistant', icon: Bot },
    { id: 'settings', label: 'Tài khoản', icon: ShieldCheck },
    { id: 'requests', label: 'Yêu cầu dịch vụ', icon: ClipboardList, count: requestState.total },
    { id: 'billing', label: 'Công nợ & hóa đơn', icon: ReceiptText },
    { id: 'notifications', label: 'Thông báo', icon: Bell, count: notificationState.unreadCount },
  ];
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
  const accessNotice = <section className="surface resident-access-notice" aria-label={copyText("Xác minh quyền sử dụng căn hộ")}>
    <h2>{profile.loading ? copyText("Đang xác minh căn hộ") : profile.error ? copyText("Chưa tải được thông tin căn hộ") : unitId ? copyText("Cần xác nhận quyền sử dụng") : copyText("Chưa có căn hộ có hiệu lực")}</h2>
    <p role="status">{profile.loading ? copyText("Đang xác minh quyền truy cập căn hộ…") : profile.error ? copyText("Chưa xác minh được quyền truy cập. Bạn có thể tải lại thông tin căn hộ.") : unitId ? copyText("Căn hộ này chưa cấp quyền sử dụng chức năng đang chọn.") : copyText("Ban quản lý cần xác nhận căn hộ trước khi bạn gửi yêu cầu dịch vụ hoặc xem công nợ.")}</p>
    {!profile.loading && <p>{copyText("Liên hệ Ban quản lý để kiểm tra quan hệ cư trú hoặc quyền được ủy quyền. Bạn vẫn có thể mở GreenAssistant để xem hướng dẫn.")}</p>}
    <div className="portal-actions"><button type="button" className="button-secondary" disabled={profile.loading} onClick={() => { profile.refresh(); retryAll(); }}><RefreshCw size={16} aria-hidden="true" />{copyText("Tải lại thông tin căn hộ")}</button><button type="button" className="button-secondary" onClick={() => setActiveSection('assistant')}>{copyText("Mở GreenAssistant")}</button></div>
  </section>;

  return <div className="resident-shell">
    <header className="resident-header"><div className="resident-brand"><GreenCityLogo /><span className="resident-brand-divider" /><div><strong>{copyText("Cổng cư dân")}</strong></div></div><div className="resident-header-scope"><Building2 size={17} aria-hidden="true" /><label htmlFor="resident-site-select">{copyText("Site hiện hành")}</label><select id="resident-site-select" value={account.activeSiteId || ''} disabled={isSwitchingSite || account.allowedSites.length < 2} onChange={event => onSwitchSite?.(event.target.value)}>{account.allowedSites.map(site => <option key={site.id} value={site.id}>{site.name}</option>)}</select>{siteSwitchError && <small role="alert">{copyText(errorText(siteSwitchError))}</small>}</div><div className="resident-header-user"><LanguageSelect /><ThemeToggle /><div><strong>{account.name}</strong><span>{copyText(account.site)}</span></div><button type="button" className="resident-logout" onClick={onLogout}><LogOut size={16} aria-hidden="true" />{copyText("Đăng xuất")}</button></div></header>
<div className="portal-unit-selector"><label>{copyText("Căn hộ đang xem")}<select aria-label={copyText('Căn hộ đang xem')} value={unitId} disabled={profile.loading} onChange={event => { setUnitId(event.target.value); if (activeSection !== 'commercial') setActiveSection("profile"); selectRequest(null); setShowCreate(false); setFeedback(null); setForm({ unit_id: event.target.value, category_id: "", title: "", description: "", priority: "MEDIUM" }); }}>{profile.data?.units?.map(u => <option key={u.id} value={u.id}>{u.unit_number} · {u.building_name}</option>)}</select></label><State state={profile} /></div>
    <ResidentDebtReminder key={account.activeSiteId} client={client} units={profile.data?.units} unitId={unitId} revision={debtRevision} onOpen={openPayment} onBalancesChange={setDebtBalances} />
    <div className="resident-body"><aside className="resident-nav" aria-label={copyText("Điều hướng cổng cư dân")}>{sections.map(section => { const Icon = section.icon; return <button key={section.id} type="button" role="tab" data-section={section.id} aria-selected={activeSection === section.id} className={activeSection === section.id ? 'is-active' : ''} onPointerEnter={section.id === 'assistant' ? () => setAssistantNavHover(value => value + 1) : undefined} onClick={() => navigateSection(section.id)}>{section.id === 'assistant' ? <GreenPet className="nav-assistant-logo" hoverSignal={assistantNavHover} /> : <Icon size={18} aria-hidden="true" />}<span>{copyText(section.label)}</span>{section.count > 0 && <b>{section.count}</b>}</button>; })}<div className="resident-nav-note"><ShieldCheck size={18} aria-hidden="true" /><p><strong>{copyText("Dữ liệu riêng tư")}</strong>{copyText("Danh tính và căn hộ được đối chiếu ở máy chủ cho mỗi request.")}</p></div></aside><main className="resident-main" role="tabpanel" tabIndex={-1}><LazySection resetKey={`${unitId}:${activeSection}`}>{activeSection === 'commercial' ? <div key="commercial"><ResidentCommercialPanel client={client} unitId={unitId} units={profile.data?.units || []} onSelectUnit={id => setUnitId(id)} onOpenAssistant={() => navigateSection('assistant')} onComplainAboutStore={store => { setActiveSection('requests'); setShowCreate(true); setForm(prev => ({ ...prev, unit_id: unitId || prev.unit_id, title: `[${store.code}] Phản ánh dịch vụ tại ${store.brand_name}`.slice(0, 200), description: `Cơ sở kinh doanh: ${store.brand_name} (${store.code})\nNội dung phản ánh: ` })); }} /></div> : <div key={`${unitId}:${activeSection}`}>{coreUnavailable && accessNotice}{activeSection === 'registration' && <ResidentRegistrationWorkspace client={client} unitId={unitId} apartmentCode={apartmentCode} isOwner={Boolean(unitId && profile.data?.selected_unit_id === unitId && profile.data.relationships?.some(relationship => relationship.relationship_type === 'owner'))} />}{activeSection === 'assistant' && <GroundedAssistantPanel client={client} unitId={unitId} roles={account.roles} />}{activeSection === 'profile' && <><ResidentHomeActionStrip client={client} balances={debtBalances} profileLoading={profile.loading} profileError={profile.error} unitId={unitId} selectedUnit={selectedUnit} permitted={permitted} requestState={requestState} notificationState={notificationState} onNavigateSection={navigateSection} onStartNewRequest={() => { setShowCreate(true); setForm(prev => ({ ...prev, unit_id: unitId || prev.unit_id })); navigateSection('requests'); }} /><ResidentProfilePanel profile={profile.data} unitId={unitId} onOpenDossiers={permitted("profile") ? () => setActiveSection("dossiers") : undefined} /><ResidentCommercialQuickStrip client={client} unitId={unitId} onOpenCommercial={() => navigateSection('commercial')} /></>}{activeSection === 'settings' && <><State state={{ error: passwordChangeError }} /><SettingsPanel client={client} onChangePassword={onChangePassword} onLogoutAll={onLogoutAll} /></>}{unitId && <>{activeSection === 'property' && permitted('profile') && <PropertyWorkflowPanel client={client} unitId={unitId} profile={profile.data} />}{activeSection === 'dossiers' && permitted('profile') && <DossiersPanel client={client} unitId={unitId} profile={profile.data} />}{activeSection === 'vehicles' && permitted('parking') && <VehiclesPanel client={client} unitId={unitId} />}{activeSection === 'bookings' && permitted('booking') && <BookingsPanel client={client} unitId={unitId} />}{activeSection === 'services' && permitted('finance') && <ServicesPanel client={client} unitId={unitId} />}{activeSection === 'payments' && (permitted('finance') || permitted('payment')) && <PaymentsPanel client={client} unitId={unitId} paymentOnly={!permitted('finance')} focusedInvoiceId={paymentTarget?.unitId === unitId ? paymentTarget.invoiceId : undefined} trackedPaymentId={trackedPayment?.unitId === unitId ? trackedPayment.id : undefined} onTrackPayment={setTrackedPayment} onDebtChange={refreshDebt} />}{activeSection === 'deposits' && permitted('finance') && <DepositsPanel client={client} unitId={unitId} />}{activeSection === 'documents' && permitted('documents') && <DocumentsPanel client={client} unitId={unitId} />}{activeSection === 'content' && permitted('documents') && <ContentPanel client={client} unitId={unitId} />}</>}{activeSection === 'requests' && permitted('requests') && <ResidentRequestsPanel client={client} account={account} options={{ ...options, units: options.units.filter(u => u.id === unitId) }} optionsError={optionsError} requestState={requestState} selectedRequestId={selectedRequestId} setSelectedRequestId={selectRequest} noticeTarget={noticeTarget} detail={detail} showCreate={showCreate} setShowCreate={setShowCreate} form={form} setForm={setForm} createErrors={createErrors} setCreateErrors={setCreateErrors} createErrorSummaryRef={createErrorSummaryRef} busy={busy} feedback={feedback} setFeedback={setFeedback} onCreate={createRequest} onUpdate={updateRequest} editForm={editForm} setEditForm={setEditForm} evidenceFile={evidenceFile} setEvidenceFile={setEvidenceFile} onUploadEvidence={uploadEvidence} onRetry={retryAll} onRefreshDetail={() => setDetailRevision(value => value + 1)} />}{activeSection === 'billing' && permitted('finance') && <><ResidentBillingPanel billingState={billingState} asOf={asOf} onRetry={retryAll} client={client} unitNumber={selectedUnit?.unit_number} payableInvoices={payableInvoices} onOpenPayment={invoiceId => openPayment(unitId, invoiceId)} /><ReceivablePanel client={client} unitId={unitId} /></>}{activeSection === 'notifications' && <ResidentNotificationsPanel client={client} notificationState={notificationState} showRead={showRead} setShowRead={setShowRead} onMarkRead={markRead} onRetry={retryAll} onOpenRequest={openRequestNotice} />}</div>}</LazySection></main></div>
    <footer className="resident-footer"><span>{copyText("GreenCity · Phiên cư dân đã xác minh")}</span><span>{copyText("Scope: ")}{copyText(account.site)}</span></footer>
    <GreenAssistantLauncher
      accountId={account.accountId || 'resident'}
      client={client}
      unitId={unitId}
      launcherLabel="Trò chuyện nhanh GreenAssistant"
      historyKey={`${ASSISTANT_STORAGE_KEY}:${account.workspaceKey || account.accountId || 'resident'}`}
      suggestions={['Kiểm tra công nợ căn hộ', 'Bưu phẩm chờ nhận', 'Giờ mở cửa hồ bơi', 'Cửa hàng nội khu đang mở cửa', 'Báo sự cố kỹ thuật']}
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
  </div>;
}
