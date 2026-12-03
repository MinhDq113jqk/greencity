import { messageLocale, codeLabel, message as copyText, phrase } from "../preferences/messages.js";
import { WorkOrderPhotoCheck } from './WorkOrderPhotoCheck';
import { SourceLinks } from './SadCompletionPanels';
import { RequestConversation } from './PortalPanels';
import { RequestPhoto } from './RequestPhoto';
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { AlertCircle, CheckCircle2, ClipboardCheck, RefreshCw, Upload } from 'lucide-react';
import './WorkOrderWorkspace.css';

const STATUS_LABELS = {
  NEW: 'Mới', TRIAGED: 'Đã phân loại', IN_PROGRESS: 'Đang xử lý', WAITING_INFO: 'Chờ thông tin',
  RESOLVED: 'Đã giải quyết', CLOSED: 'Đã đóng', CANCELLED: 'Đã hủy', DRAFT: 'Bản nháp',
  ASSIGNED: 'Đã giao', ON_HOLD: 'Tạm dừng', WAITING_ACCEPTANCE: 'Chờ nghiệm thu', COMPLETED: 'Đã nghiệm thu',
};

const textError = error => error?.message || 'Máy chủ chưa thể xử lý yêu cầu.';
const commandKey = () => globalThis.crypto.randomUUID();

const checklistTemplates = new Map([
  ['TECHNICAL', ['Xác nhận vị trí thiết bị và hiện trạng', 'Ghi nhận kết quả xử lý kỹ thuật', 'Kiểm tra lại và cập nhật ảnh kết quả']],
  ['CLEANING', ['Xác nhận khu vực cần vệ sinh', 'Ghi nhận phần việc đã thực hiện', 'Kiểm tra lại khu vực và cập nhật ảnh kết quả']],
  ['SECURITY', ['Xác nhận vị trí và thời điểm phản ánh', 'Ghi nhận kết quả phối hợp xử lý', 'Cập nhật tình trạng khu vực sau xử lý']],
]);
const generalChecklist = ['Xác nhận hiện trạng tại vị trí phản ánh', 'Ghi nhận kết quả xử lý', 'Kiểm tra lại và lưu bằng chứng'];

function TriageSuggestion({ client, request, disabled, onApplyPriority }) {
  const [suggestion, setSuggestion] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const pending = useRef(null);
  useEffect(() => () => pending.current?.abort(), []);

  const generate = async () => {
    if (pending.current) return;
    const controller = new AbortController();
    pending.current = controller;
    setLoading(true);
    setSuggestion(null);
    setError(null);
    try {
      const result = await client.suggestServiceRequestTriage(request.id, request.version, { signal: controller.signal });
      if (!controller.signal.aborted) setSuggestion(result);
    } catch (caught) {
      if (!controller.signal.aborted && caught?.name !== 'AbortError') setError(caught);
    } finally {
      pending.current = null;
      if (!controller.signal.aborted) setLoading(false);
    }
  };

  return <div className="workflow-triage-suggestion">
    <button className="button-secondary" type="button" disabled={disabled || loading} onClick={generate}>
      {copyText('Gợi ý xử lý')}
    </button>
    <p className="workflow-triage-note">{copyText('GreenAssistant dùng tiêu đề và mô tả của yêu cầu để tạo gợi ý.')}</p>
    <div aria-live="polite">
      {loading && <p>{copyText('Đang lấy gợi ý từ GreenAssistant…')}</p>}
      {suggestion && <dl>
        <div><dt>{copyText('Tóm tắt sự việc')}</dt><dd>{suggestion.summary}</dd></div>
        <div><dt>{copyText('Mức ưu tiên đề xuất')}</dt><dd>{suggestion.priority ? codeLabel(suggestion.priority) : copyText('Cần nhân viên xác minh')}</dd></div>
        {suggestion.evidence && <div>
          <dt>{copyText('Căn cứ đề xuất')}</dt><dd className="workflow-triage-evidence"><q>{suggestion.evidence}</q></dd>
        </div>}
        {suggestion.follow_up_question && <div>
          <dt>{copyText('Câu hỏi cần bổ sung')}</dt><dd>{suggestion.follow_up_question}</dd>
        </div>}
      </dl>}
    </div>
    {error && <p role="alert">{copyText(textError(error))}</p>}
    {suggestion?.priority && <button className="button-secondary" type="button" disabled={disabled}
      onClick={() => onApplyPriority(suggestion.priority)}>{copyText('Dùng mức ưu tiên đề xuất')}</button>}
  </div>;
}

function RequestRecheckReview({ client, request, busy, onReview }) {
  const [reason, setReason] = useState('');
  const recheck = request.resident_recheck;
  const loadPhoto = useCallback(signal =>
    client.downloadRequestRecheckPhoto(request.id, recheck.photo_id, { signal }), [client, request.id, recheck.photo_id]);
  const pending = recheck.state === 'PENDING';
  const heading = pending ? 'Phản ánh cần xem lại'
    : recheck.state === 'REDISPATCH' ? 'Chờ điều phối lại'
      : recheck.state === 'ACCEPTED' ? 'Đã tiếp tục xử lý phản ánh' : 'Đã xem lại và giữ kết quả';
  return <section className="workflow-section" aria-label={copyText(heading)}>
    <h3>{copyText(heading)}</h3>
    <time dateTime={recheck.requested_at}>{new Intl.DateTimeFormat(messageLocale(), {
      dateStyle: 'short', timeStyle: 'short', timeZone: 'Asia/Ho_Chi_Minh',
    }).format(new Date(recheck.requested_at))}</time>
    <p className="workflow-recheck-note">{recheck.message}</p>
    {recheck.photo_id && <RequestPhoto key={recheck.photo_id} load={loadPhoto} label="Xem ảnh cư dân gửi"
      description="Ảnh sự cố do cư dân gửi" />}
    {recheck.review_note && <p className="workflow-recheck-note">{recheck.review_note}</p>}
    {pending && <div className="workflow-recheck-actions">
      <button type="button" className="button-primary" disabled={Boolean(busy)}
        onClick={() => onReview('ACCEPT_RECHECK', 'Chuyển yêu cầu sang tiếp tục xử lý.')}>
        {copyText('Tiếp tục xử lý')}
      </button>
      <details className="workflow-secondary-details">
        <summary>{copyText('Giữ kết quả hiện tại')}</summary>
        <form className="workflow-recheck-form" onSubmit={event => {
          event.preventDefault();
          if (reason.trim().length >= 3) onReview('CLOSE_RECHECK', reason.trim());
        }}>
          <label>{copyText('Lý do gửi cho cư dân')}
            <textarea value={reason} onChange={event => setReason(event.target.value)}
              rows={3} minLength={3} maxLength={4000} required disabled={Boolean(busy)} />
          </label>
          <button type="submit" className="button-secondary" disabled={Boolean(busy) || reason.trim().length < 3}>
            {copyText('Gửi lý do và kết thúc xem lại')}
          </button>
        </form>
      </details>
    </div>}
  </section>;
}

export function WorkOrderWorkspace({ account, client, selectedTask }) {
  const roles = new Set(account.roles || []);
  const canTriage = roles.has('cskh');
  const canLead = roles.has('technical_lead');
  const canCreate = canTriage || canLead;
  const requestId = selectedTask.recordId;
  const [request, setRequest] = useState(null);
  const [workOrders, setWorkOrders] = useState([]);
  const [triageAssignees, setTriageAssignees] = useState([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState('');
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState('');
  const [ownerId, setOwnerId] = useState('');
  const [priority, setPriority] = useState(selectedTask.priority);
  const [draft, setDraft] = useState(null);
  const [showExtraOrder, setShowExtraOrder] = useState(false);
  const commandKeys = useRef(new Map());
  const running = useRef(false);
  const hasLoaded = useRef(false);
  const recheckHeading = useRef(null);
  const recheck = request?.resident_recheck;
  const replacing = recheck?.state === 'REDISPATCH';
  const recheckOrder = workOrders.find(order => order.id === recheck?.work_order_id);
  const recheckDraft = canTriage && (replacing || (request?.status === 'IN_PROGRESS'
    && recheck?.state === 'ACCEPTED' && !recheck.work_order_id));
  const details = draft ?? {
    title: recheckDraft ? Array.from(`Kiểm tra lại: ${request.title}`).slice(0, 200).join('') : request?.title ?? '',
    description: recheckDraft ? recheck.message : request?.description ?? '',
    checklist: (checklistTemplates.get(request?.category_code) ?? generalChecklist).join('\n'),
  };
  useEffect(() => {
    if (recheckDraft) recheckHeading.current?.focus();
  }, [recheckDraft]);
  const editDraft = field => event => setDraft({ ...details, [field]: event.target.value });
  const checklist = details.checklist.split(/\r?\n/).map(label => label.trim()).filter(Boolean);
  const checklistInvalid = checklist.length < 1 || checklist.length > 50 ||
    checklist.some(label => label.length < 2 || label.length > 300);

  const load = useCallback(async signal => {
    if (!hasLoaded.current) setLoading(true);
    setError(null);
    try {
      const tasks = [
        client.getServiceRequest(requestId, { signal }),
        client.listServiceRequestWorkOrders(requestId, { signal }),
        canTriage ? client.listServiceRequestAssignees(requestId, 'triage', { signal }) : Promise.resolve([]),
      ];
      const [nextRequest, nextOrders, nextTriageAssignees] = await Promise.all(tasks);
      if (signal?.aborted) return;
      hasLoaded.current = true;
      setRequest(nextRequest);
      setWorkOrders(nextOrders);
      setTriageAssignees(nextTriageAssignees);
      setPriority(nextRequest.priority);
      const allowedOwners = new Set(nextTriageAssignees.map(person => person.id));
      setOwnerId(allowedOwners.has(nextRequest.owner_account_id) ? nextRequest.owner_account_id
        : allowedOwners.has(account.accountId) ? account.accountId
          : nextTriageAssignees.length === 1 ? nextTriageAssignees[0].id : '');
    } catch (caught) {
      if (!signal?.aborted && caught?.name !== 'AbortError') setError(caught);
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, [account.accountId, canTriage, client, requestId]);

  useEffect(() => {
    const controller = new AbortController();
    load(controller.signal);
    return () => controller.abort();
  }, [load]);

  const keyFor = name => {
    if (!commandKeys.current.has(name)) commandKeys.current.set(name, commandKey());
    return commandKeys.current.get(name);
  };

  const perform = async (name, callback, successText) => {
    if (running.current) return false;
    running.current = true;
    setBusy(name);
    setError(null);
    setNotice('');
    try {
      await callback();
      commandKeys.current.delete(name);
      await load();
      setNotice(successText);
      return true;
    } catch (caught) {
      setError(caught);
      return false;
    } finally {
      running.current = false;
      setBusy('');
    }
  };

  const triage = () => request && perform('triage', () => client.triageServiceRequest(request.id, {
    expected_version: request.version, owner_account_id: ownerId, priority,
  }), 'Đã lưu phân loại yêu cầu.');

  const createWorkOrder = async event => {
    event.preventDefault();
    if (checklistInvalid) return;
    const values = {
      title: details.title.trim(), description: details.description.trim(),
      checklist: checklist.map(label => ({ label, required: true })),
      ...(recheckDraft ? { recheck_id: recheck.id } : {}),
      ...(replacing ? { replaces_work_order_id: recheck.work_order_id } : {}),
    };
    const name = recheckDraft ? `dispatch:${JSON.stringify(values)}` : 'create-work-order';
    const completed = await perform(name, async () => {
      const order = await client.createWorkOrder(request.id, values, { idempotencyKey: keyFor(name) });
      setWorkOrders(current => [...current.filter(item => item.id !== order.id), order]);
      if (recheckDraft) setRequest(current => ({
        ...current, status: 'IN_PROGRESS',
        resident_recheck: { ...current.resident_recheck, state: 'ACCEPTED', work_order_id: order.id },
      }));
    }, recheckDraft ? 'Đã chuyển phiếu kiểm tra lại. Phiếu đang chờ Trưởng kỹ thuật phân công.' : 'Đã lập phiếu giao việc.');
    if (completed) {
      setDraft(null);
      setShowExtraOrder(false);
    }
  };

  const [showConversation, setShowConversation] = useState(false);
  const requestClose = (result, photoId) => request && perform('close-request', () => client.closeServiceRequest(request.id, {
    expected_version: request.version, resident_result: result, resident_photo_id: photoId,
  }), 'Đã đóng yêu cầu.');
  const pendingRecheck = request?.resident_recheck?.state === 'PENDING';
  const reviewRecheck = (action, reason) => {
    const intent = `${action}:${request.version}:${reason}`;
    return perform(intent, () => client.portalCommand(`/requests/${request.id}/messages`,
      { action, reason, expected_version: request.version }, { idempotencyKey: keyFor(intent) }),
    action === 'ACCEPT_RECHECK' ? 'Đã chuyển yêu cầu sang tiếp tục xử lý.' : 'Đã gửi kết quả xem lại cho cư dân.');
  };

  const showTriage = canTriage && request?.id === requestId && ['NEW', 'TRIAGED'].includes(request.status);
  const showOrder = recheckDraft || (canCreate && request && !['RESOLVED', 'CLOSED', 'CANCELLED'].includes(request.status)
    && (request.status !== 'NEW' || !canTriage));
  const triageForm = showTriage && <div className="workflow-triage-form">
    <div className="workflow-form-grid">
      <label>{copyText("Người phụ trách")}<select value={ownerId} onChange={event => setOwnerId(event.target.value)}>
        <option value="">{copyText("Chọn người phụ trách")}</option>
        {triageAssignees.map(person => <option value={person.id} key={`${person.id}-${person.role}`}>{person.full_name} · {codeLabel(person.role)}</option>)}
      </select></label>
      <label>{copyText("Ưu tiên")}<select name="priority" value={priority} onChange={event => setPriority(event.target.value)}>
        {['LOW', 'MEDIUM', 'HIGH', 'URGENT'].map(value => <option key={value} value={value}>{codeLabel(value)}</option>)}
      </select></label>
    </div>
    <button className={request.status === 'NEW' ? 'button-primary' : 'button-secondary'} type="button"
      disabled={Boolean(busy) || !ownerId} onClick={triage}>{busy === 'triage' ? copyText("Đang lưu…") : copyText("Lưu phân loại")}</button>
    <TriageSuggestion key={`${request.id}:${request.version}`} client={client} request={request}
      disabled={Boolean(busy)} onApplyPriority={setPriority} />
  </div>;

  return <div className="workflow-workspace">
    {loading && <div className="workflow-state" role="status"><RefreshCw size={17} className="workflow-spin" />{copyText("Đang tải hồ sơ và Work Order từ máy chủ…")}</div>}
    {error && <div className="workflow-error" role="alert"><AlertCircle size={18} /><div><strong>{copyText("Không hoàn tất được thao tác.")}</strong><p>{textError(error)}</p>{error.correlationId && <small>{phrase("Mã đối chiếu: {0}", error.correlationId)}</small>}</div><button className="button-text" onClick={() => load()}>{copyText("Tải lại")}</button></div>}
    {!loading && request && <>
      <section className="workflow-request-summary">
        <div className="workflow-summary-heading"><div><span className={`workflow-status workflow-status-${request.status.toLowerCase()}`}>{copyText(STATUS_LABELS[request.status]) || codeLabel(request.status)}</span><h3>{request.title}</h3></div><span className="workflow-request-code">{request.code}</span></div>
        <p>{copyText(request.description)}</p>
        <dl><div><dt>{copyText("Ưu tiên")}</dt><dd>{codeLabel(request.priority)}</dd></div><div><dt>{copyText("Yêu cầu được tạo")}</dt><dd>{selectedTask.createdAt}</dd></div><div><dt>{copyText("Hạn SLA")}</dt><dd>{selectedTask.deadline}</dd></div><div><dt>{copyText("Phiên bản")}</dt><dd>{request.version}</dd></div></dl>
      </section>

      {canTriage && request.resident_recheck && <RequestRecheckReview key={request.resident_recheck.id}
        client={client} request={request} busy={busy} onReview={reviewRecheck} />}

      {showTriage && (request.status === 'NEW' ? <section className="workflow-section">
        <div className="workflow-section-heading"><ClipboardCheck size={18} aria-hidden="true" /><h3>{copyText("Tiếp nhận và phân loại")}</h3></div>
        {triageForm}
      </section> : <details className="workflow-section workflow-secondary-details">
        <summary>{copyText('Chỉnh sửa phân loại')}</summary>{triageForm}
      </details>)}

      {canTriage && request.complaint_open ? <section className="workflow-section">
        <h3>{copyText('Khiếu nại đang chờ giải quyết')}</h3>
        <RequestConversation client={client} requestId={request.id} manager readOnly onChange={load} />
      </section> : canTriage && (request.resident_recheck || ['NEW', 'TRIAGED', 'IN_PROGRESS', 'WAITING_INFO'].includes(request.status)) &&
        <details className="workflow-section workflow-secondary-details" onToggle={event => setShowConversation(event.currentTarget.open)}>
          <summary>{copyText('Trao đổi với cư dân')}</summary>
          {showConversation && <RequestConversation key={request.resident_recheck?.state || request.id}
            client={client} requestId={request.id} manager
            readOnly={pendingRecheck || ['RESOLVED', 'CLOSED'].includes(request.status)} onChange={load} />}
        </details>}

      {showOrder && (recheckDraft || workOrders.length === 0 || showExtraOrder) && <form className="workflow-section" onSubmit={createWorkOrder}>
        <div className="workflow-section-heading"><ClipboardCheck size={18} aria-hidden="true" /><div>
          <h3 ref={recheckDraft ? recheckHeading : undefined} tabIndex={recheckDraft ? -1 : undefined}>
            {copyText(replacing ? 'Phiếu kiểm tra lại thay thế' : recheckDraft ? 'Phiếu kiểm tra lại' : 'Lập phiếu giao việc')}
          </h3>
          <p>{copyText(recheckDraft ? 'Rà lại thông tin trước khi chuyển phiếu cho Trưởng kỹ thuật.'
            : 'Rà lại nội dung phản ánh và các mục kiểm tra trước khi lập phiếu.')}</p>
        </div></div>
        {recheckDraft && <dl className="workflow-recheck-location">
          <dt>{copyText('Vị trí')}</dt><dd>{request.request_location || copyText('Theo vị trí trong hồ sơ phản ánh')}</dd>
          {recheck.photo_id && <><dt>{copyText('Ảnh hiện trạng')}</dt><dd>{copyText('Kèm ảnh cư dân gửi ở trên')}</dd></>}
          {replacing && recheckOrder && <><dt>{copyText('Phiếu đã hủy')}</dt><dd>{recheckOrder.code}
            {recheckOrder.cancelled_reason && <> · {recheckOrder.cancelled_reason}</>}</dd></>}
        </dl>}
        <div className="workflow-form-grid">
          <label>{copyText("Tiêu đề")}<input value={details.title} onChange={editDraft('title')} required minLength={3} maxLength={200} /></label>
          <label>{copyText("Mô tả")}<textarea value={details.description} onChange={editDraft('description')} rows={2} required minLength={3} maxLength={4000} /></label>
          <label className="workflow-wide">{copyText("Danh sách kiểm tra")}
            <textarea value={details.checklist} onChange={editDraft('checklist')} rows={4} required
              aria-describedby="workflow-checklist-guide" aria-invalid={checklistInvalid} />
          </label>
        </div>
        <p id="workflow-checklist-guide" className="workflow-form-guide">{copyText(checklistInvalid
          ? 'Danh sách cần từ 1 đến 50 mục, mỗi mục từ 2 đến 300 ký tự.' : 'Mỗi dòng là một mục cần ghi nhận kết quả.')}</p>
        <div className="workflow-action-row">
          <button className="button-primary" type="submit" disabled={Boolean(busy) || checklistInvalid ||
            details.title.trim().length < 3 || details.description.trim().length < 3}>{copyText(recheckDraft
              ? (busy.startsWith('dispatch:') ? 'Đang chuyển…' : 'Chuyển kỹ thuật')
              : (busy === 'create-work-order' ? 'Đang tạo…' : 'Lập phiếu giao việc'))}</button>
          {showExtraOrder && !recheckDraft && <button className="button-secondary" type="button" disabled={Boolean(busy)}
            onClick={() => setShowExtraOrder(false)}>{copyText('Đóng biểu mẫu')}</button>}
        </div>
      </form>}

      <section className="workflow-section workflow-orders">
        <div className="workflow-section-heading"><div><h3>{copyText("Work Orders")}</h3><p>{phrase("{0} công việc trong yêu cầu này.", workOrders.length)}</p></div></div>
        {workOrders.length === 0 && <div className="workflow-empty">{copyText("Chưa có Work Order. Khi được phân loại, yêu cầu có thể được chuyển thành công việc xử lý.")}</div>}
        {workOrders.map(workOrder => <WorkOrderCard key={workOrder.id} account={account} client={client} workOrder={workOrder}
          busy={busy} setBusy={setBusy} setError={setError} setNotice={setNotice} reload={load} commandKeys={commandKeys} />)}
        {showOrder && !recheckDraft && workOrders.length > 0 && !showExtraOrder && <button className="button-secondary" type="button"
          disabled={Boolean(busy)} onClick={() => setShowExtraOrder(true)}>{copyText('Thêm phiếu giao việc')}</button>}
      </section>

      {canTriage && request.status === 'RESOLVED' && !pendingRecheck && !recheckDraft &&
        <CloseRequestForm key={recheckOrder?.id || request.id} client={client}
          workOrders={recheckOrder ? [recheckOrder] : workOrders} recheckOrder={recheckOrder}
          canPublish={Boolean(request.unit_id)} busy={Boolean(busy)} onClose={requestClose} />}
      {notice && <p className="workflow-notice" role="status"><CheckCircle2 size={16} />{copyText(notice)}</p>}
    </>}
  </div>;
}

function CloseRequestForm({ client, workOrders, recheckOrder, canPublish, busy, onClose }) {
  const [result, setResult] = useState(recheckOrder?.result_summary?.slice(0, 2000) || '');
  const [photoId, setPhotoId] = useState('');
  const [showPhotos, setShowPhotos] = useState(false);
  const [photos, setPhotos] = useState({ items: [], loading: false, error: false });
  const orderIds = workOrders.filter(order => ['COMPLETED', 'CLOSED'].includes(order.status)).map(order => order.id).join(',');
  useEffect(() => {
    if (!showPhotos || !orderIds) return undefined;
    const controller = new AbortController();
    setPhotos({ items: [], loading: true, error: false });
    Promise.all(orderIds.split(',').map(id => client.listWorkOrderEvidence(id, { signal: controller.signal })))
      .then(results => {
        if (controller.signal.aborted) return;
        const items = results.flat().filter(item => !item.is_quarantined && ['image/png', 'image/jpeg'].includes(item.mime_type));
        setPhotos({ items, loading: false, error: false });
        setPhotoId(previous => items.some(item => item.id === previous) ? previous : '');
      }).catch(() => { if (!controller.signal.aborted) setPhotos({ items: [], loading: false, error: true }); });
    return () => controller.abort();
  }, [client, orderIds, showPhotos]);
  return <form className="workflow-section workflow-close-request" onSubmit={event => {
    event.preventDefault();
    onClose(result.trim(), photoId);
  }}>
    <h3>{copyText('Đóng yêu cầu')}</h3>
    {canPublish && <div className="workflow-form-grid">
      <label className="workflow-wide">{copyText(recheckOrder ? 'Kết quả gửi cư dân' : 'Kết quả gửi cư dân (không bắt buộc)')}
        <textarea rows={2} minLength={recheckOrder ? 3 : undefined} maxLength={2000} required={Boolean(recheckOrder)}
          value={result} onChange={event => setResult(event.target.value)} />
      </label>
      {orderIds && <details className="workflow-wide" onToggle={event => setShowPhotos(event.currentTarget.open)}>
        <summary>{copyText('Chọn ảnh chia sẻ với cư dân')}</summary>
        {photos.loading ? <p role="status">{copyText('Đang tải ảnh…')}</p> : photos.error
          ? <p role="alert">{copyText('Chưa tải được ảnh. Mở lại mục này để thử lại.')}</p>
          : <label>{copyText('Ảnh kết quả')}
            <select aria-label={copyText('Ảnh kết quả')} value={photoId} onChange={event => setPhotoId(event.target.value)}>
              <option value="">{copyText('Không chia sẻ ảnh')}</option>
              {photos.items.map(item => <option key={item.id} value={item.id}>{item.original_name}</option>)}
            </select>
          </label>}
      </details>}
    </div>}
    <button className="button-primary" type="submit" disabled={busy || (recheckOrder && result.trim().length < 3)}>
      {copyText(recheckOrder ? 'Công bố kết quả và đóng yêu cầu' : 'Đóng yêu cầu')}
    </button>
  </form>;
}

function WorkOrderAssignment({ client, workOrder, busy, onAssign }) {
  const [state, setState] = useState({ loading: true, people: [], error: null });
  const [revision, setRevision] = useState(0);
  const [choice, setChoice] = useState(workOrder.assigned_to_id || '');

  useEffect(() => {
    const controller = new AbortController();
    client.listWorkOrderAssignees(workOrder.id, { signal: controller.signal, includeEligibility: true })
      .then(people => {
        if (!controller.signal.aborted) setState({ loading: false, people, error: null });
      }).catch(error => {
        if (!controller.signal.aborted) setState({ loading: false, people: [], error });
      });
    return () => controller.abort();
  }, [client, revision, workOrder.id]);

  const refresh = () => {
    setState({ loading: true, people: [], error: null });
    setRevision(value => value + 1);
  };
  const available = state.people.filter(person => person.eligible);
  const unavailable = state.people.filter(person => !person.eligible);
  const selected = available.find(person => person.id === choice) || (available.length === 1 ? available[0] : null);
  const localTime = stamp => new Intl.DateTimeFormat(messageLocale(), {
    timeZone: 'Asia/Ho_Chi_Minh', dateStyle: 'short', timeStyle: 'short',
  }).format(new Date(stamp));

  return <section className="workflow-assignment" aria-label={copyText('Điều kiện phân công')}>
    <div className="workflow-assignment-heading">
      <h5>{copyText('Kỹ thuật viên trong tòa nhà')}</h5>
      <button type="button" className="button-text" disabled={Boolean(busy) || state.loading}
        onClick={refresh}>{copyText('Cập nhật danh sách')}</button>
    </div>
    {state.loading ? <p role="status">{copyText('Đang kiểm tra ca và năng lực…')}</p>
      : state.error ? <p role="alert">{copyText(textError(state.error))}</p>
        : <>
          <p role="status">{available.length > 0 ? phrase('{0} kỹ thuật viên đủ điều kiện', available.length)
            : copyText(state.people.length ? 'Chưa có kỹ thuật viên đủ điều kiện lúc này.'
              : 'Tòa nhà này chưa có kỹ thuật viên được cấp quyền.')}</p>
          {available.length > 0 && <div className="workflow-action-row">
            <label>{copyText('Giao cho kỹ thuật viên')}
              <select value={selected?.id || ''} disabled={Boolean(busy)} onChange={event => setChoice(event.target.value)}>
                <option value="" disabled>{copyText('Chọn kỹ thuật viên')}</option>
                {available.map(person => <option value={person.id} key={person.id}>{person.full_name}</option>)}
              </select>
            </label>
            <button type="button" className={workOrder.assignment_pending ? 'button-secondary' : 'button-primary'}
              disabled={Boolean(busy) || !selected} onClick={async () => {
                if (!await onAssign(selected.id)) refresh();
              }}>{copyText('Phân công')}</button>
          </div>}
          {selected && <p>{phrase('Ca làm việc đến {0}', localTime(selected.shift_ends_at))}</p>}
          {unavailable.length > 0 && <details className="workflow-secondary-details" open={available.length === 0}>
            <summary>{phrase('Chưa thể nhận việc ({0})', unavailable.length)}</summary>
            <ul>{unavailable.map(person => <li key={person.id}>
              <strong>{person.full_name}</strong><span>{copyText(person.reason)}</span>
            </li>)}</ul>
          </details>}
        </>}
  </section>;
}

export function WorkOrderCard({ account, client, workOrder, busy, setBusy, setError, setNotice, reload, commandKeys }) {
  const roles = new Set(account.roles || []);
  const isAssignedTechnician = roles.has('technician') && workOrder.assigned_to_id === account.accountId;
  const isLead = roles.has('technical_lead');
  const isCskh = roles.has('cskh');
  const canPerform = isAssignedTechnician;
  const canAddCost = canPerform || isLead;
  const fileRef = useRef(null);
  const [evidence, setEvidence] = useState([]);
  const [costLines, setCostLines] = useState([]);
  const [checklistResults, setChecklistResults] = useState(() => Object.fromEntries(workOrder.checklist.map(item => [item.id, item.result || ''])));
  const [resultSummary, setResultSummary] = useState(workOrder.result_summary || '');
  const [acceptanceReason, setAcceptanceReason] = useState('');
  const [evidenceId, setEvidenceId] = useState('');
  const [costDescription, setCostDescription] = useState('');
  const [costAmount, setCostAmount] = useState('');
  const [costBearer, setCostBearer] = useState('MANAGEMENT');
  const [costEvidenceId, setCostEvidenceId] = useState('');
  const [reason, setReason] = useState('');
  const [returning, setReturning] = useState(false);
  const [reworkNote, setReworkNote] = useState('');
  const [photoId, setPhotoId] = useState(null);
  const [photo, setPhoto] = useState(null);
  const loadRecheckPhoto = useCallback(signal =>
    client.downloadWorkOrderRecheckPhoto(workOrder.id, { signal }), [client, workOrder.id]);

  useEffect(() => {
    if (!photoId) return undefined;
    const controller = new AbortController();
    let preview;
    client.downloadWorkOrderEvidence(photoId, { signal: controller.signal }).then(({ blob }) => {
      if (controller.signal.aborted) return;
      preview = URL.createObjectURL(blob);
      setPhoto({ id: photoId, url: preview });
    }).catch(() => {
      if (!controller.signal.aborted) setPhoto({ id: photoId, error: true });
    });
    return () => { controller.abort(); if (preview) URL.revokeObjectURL(preview); };
  }, [client, photoId]);

  const loadDetails = useCallback(async signal => {
    const [nextEvidence, nextCosts] = await Promise.all([
      client.listWorkOrderEvidence(workOrder.id, { signal }),
      client.listWorkOrderCostLines(workOrder.id, { signal }),
    ]);
    setEvidence(nextEvidence);
    setCostLines(nextCosts);
    if (!evidenceId && nextEvidence.length) setEvidenceId(nextEvidence[0].id);
  }, [client, evidenceId, workOrder.id]);

  useEffect(() => {
    const controller = new AbortController();
    loadDetails(controller.signal).catch(caught => { if (caught?.name !== 'AbortError') setError(caught); });
    return () => controller.abort();
  }, [loadDetails, workOrder.version]);

  const perform = async (name, callback, message) => {
    setBusy(name);
    setError(null);
    setNotice('');
    try {
      await callback();
      commandKeys.current.delete(name);
      await reload();
      await loadDetails();
      setNotice(message);
      return true;
    } catch (caught) {
      setError(caught);
      return false;
    } finally {
      setBusy('');
    }
  };

  const updateChecklist = (item, completed) => {
    if (completed && !(checklistResults[item.id] || '').trim()) {
      setError(new Error('Ghi kết quả cho mục checklist trước khi đánh dấu hoàn tất.'));
      return;
    }
    return perform(`checklist:${item.id}`, () => client.updateWorkOrderChecklist(workOrder.id, item.id, {
    expected_version: item.version,
    is_completed: completed,
    result: checklistResults[item.id] || null,
    }), 'Đã lưu checklist.');
  };

  const uploadEvidence = async event => {
    const file = event.target.files?.[0];
    if (!file) return;
    const action = `evidence:${workOrder.id}:${file.name}:${file.size}:${file.lastModified}`;
    const completed = await perform(action, () => client.uploadWorkOrderEvidence(workOrder.id, file, {
      idempotencyKey: commandKeys.current.get(action) || (commandKeys.current.set(action, commandKey()), commandKeys.current.get(action)),
    }), 'Đã tải bằng chứng lên.');
    if (completed && fileRef.current) fileRef.current.value = '';
  };

  const submitCost = () => {
    const amount = Number(costAmount);
    if (!Number.isSafeInteger(amount) || amount <= 0) {
      setError(new Error('Nhập số tiền nguyên dương bằng đồng Việt Nam.'));
      return;
    }
    const action = `cost:${workOrder.id}:${costDescription}:${amount}:${costBearer}`;
    return perform(action, () => client.createWorkOrderCostLine(workOrder.id, {
      description: costDescription, amount_vnd: amount, cost_bearer: costBearer,
      evidence_attachment_id: costBearer === 'RESIDENT' ? costEvidenceId : undefined,
    }, { idempotencyKey: commandKeys.current.get(action) || (commandKeys.current.set(action, commandKey()), commandKeys.current.get(action)) }), 'Đã ghi nhận chi phí.');
  };

  const status = workOrder.status;
  const canReview = isLead && workOrder.assigned_to_id !== account.accountId && status === 'WAITING_ACCEPTANCE';
  const canCheckPhoto = (canPerform && status === 'IN_PROGRESS') || canReview ||
    (isCskh && status === 'WAITING_ACCEPTANCE' && workOrder.assigned_to_id !== account.accountId);
  const assignmentPending = workOrder.assignment_pending === true;
  const unfinished = workOrder.checklist.filter(item => item.is_required && !item.is_completed).length;
  const needsPhoto = !workOrder.maintenance_occurrence_id && workOrder.evidence_count === 0;
  const assign = isLead && ['DRAFT', 'ASSIGNED'].includes(status) && <WorkOrderAssignment
    key={`${workOrder.id}:${workOrder.version}`} client={client} workOrder={workOrder} busy={busy}
    onAssign={id => perform('assign', () => client.assignWorkOrder(workOrder.id, {
      assignee_id: id, expected_version: workOrder.version,
    }), 'Đã giao phiếu. Kỹ thuật viên có thể nhận việc từ Thông báo.')} />;
  return <article className="workflow-order-card">
    <div className="workflow-order-header"><div><span className={`workflow-status workflow-status-${assignmentPending ? 'waiting_acceptance' : status.toLowerCase()}`}>
      {assignmentPending ? copyText('Chờ kỹ thuật viên nhận việc') : copyText(STATUS_LABELS[status]) || codeLabel(status)}</span>
      <h4>{workOrder.code} · {workOrder.title}</h4><p>{workOrder.description}</p></div><span className="workflow-order-version">v{workOrder.version}</span></div>
    {workOrder.resident_recheck_photo_id && (isLead || isCskh || canPerform) &&
      <RequestPhoto key={workOrder.resident_recheck_photo_id} load={loadRecheckPhoto}
        label="Xem ảnh sự cố cư dân gửi" description="Ảnh hiện trạng trước khi kiểm tra lại" />}
    {workOrder.rework_reason && <section className="workflow-rework-note">
      <h5>{copyText('Nội dung cần làm lại')}</h5><p>{workOrder.rework_reason}</p>
    </section>}
    {status === 'WAITING_ACCEPTANCE' && workOrder.result_summary && <section className="workflow-order-section">
      <h5>{copyText('Kết quả kỹ thuật viên đã gửi')}</h5><p>{workOrder.result_summary}</p>
    </section>}
    {canPerform && ['ASSIGNED', 'ON_HOLD'].includes(status) && <button className="button-primary" type="button" disabled={Boolean(busy)} onClick={() => perform('start', () => client.startWorkOrder(workOrder.id, workOrder.version), 'Đã bắt đầu xử lý.')}>{copyText("Bắt đầu xử lý")}</button>}
    {assign && (assignmentPending
      ? <details className="workflow-secondary-details"><summary>{copyText('Đổi người được giao')}</summary>{assign}</details>
      : assign)}
    {(isLead || isCskh) && <SourceLinks client={client} source="work_orders" id={workOrder.id} />}{workOrder.asset_snapshot && <section className="workflow-order-section"><h5>{copyText("Tài sản tại lúc giao việc")}</h5><p>{workOrder.asset_snapshot.code} · {workOrder.asset_snapshot.location || copyText("Chưa ghi vị trí")}</p><p>{copyText("Bảo hành đến: ")}{workOrder.asset_snapshot.warranty_until || copyText("Chưa có thông tin")}{workOrder.asset_snapshot.decision?.warranty_decision && phrase(" · Quyết định: {0}", workOrder.asset_snapshot.decision.warranty_decision)}</p></section>}
    <div className="workflow-order-grid">
      <section className="workflow-order-section"><h5>{copyText("Danh sách kiểm tra")}</h5>
        {workOrder.checklist.map(item => <div className="workflow-checklist-row" key={item.id}>
          <label><input type="checkbox" checked={item.is_completed} disabled={!canPerform || status !== 'IN_PROGRESS' || Boolean(busy)} onChange={event => updateChecklist(item, event.target.checked)} />{copyText(item.label)}{item.is_required && <span className="workflow-required">{copyText("Bắt buộc")}</span>}</label>
          {canPerform && status === 'IN_PROGRESS' && <input aria-label={phrase("Kết quả {0}", item.label)} placeholder={copyText("Ghi kết quả")} value={checklistResults[item.id] || ''} onChange={event => setChecklistResults(previous => ({ ...previous, [item.id]: event.target.value }))} />}
          {item.result && <small>{item.result}</small>}
        </div>)}
      </section>
      <section className="workflow-order-section"><h5>{copyText("Bằng chứng ảnh")}</h5>
        <p>{phrase("{0} tệp được máy chủ ghi nhận.", workOrder.evidence_count)}</p>
        {evidence.map(item => <div className="workflow-list-row" key={item.id}><span>{item.original_name}</span>
          <button className="button-text" type="button" onClick={() => {
            setPhoto(null);
            setPhotoId(photoId === item.id ? null : item.id);
          }} aria-expanded={photoId === item.id}>{copyText(photoId === item.id ? 'Ẩn ảnh' : 'Xem ảnh')}</button></div>)}
        {photoId && photo?.id !== photoId && <p role="status">{copyText('Đang tải ảnh…')}</p>}
        {photoId && photo?.id === photoId && (photo.error
          ? <p role="alert">{copyText('Chưa mở được ảnh xem trước. Hãy đóng và mở lại ảnh để thử lại.')}</p>
          : <img className="workflow-evidence-preview" src={photo.url} alt={copyText('Ảnh kết quả công việc')}
              onError={() => setPhoto(current => current === photo ? { id: photoId, error: true } : current)} />)}
        {canCheckPhoto && photoId && <WorkOrderPhotoCheck
          key={`${workOrder.id}:${workOrder.version}:${photoId}`} client={client} orderId={workOrder.id}
          version={workOrder.version} photoId={photoId} evidence={evidence} disabled={Boolean(busy)} />}
        {canPerform && status === 'IN_PROGRESS' && <label className="workflow-file-button"><Upload size={15} />{copyText("Tải ảnh")}<input ref={fileRef} type="file" accept="image/png,image/jpeg" onChange={uploadEvidence} disabled={Boolean(busy)} /></label>}
      </section>
    </div>

    {canReview && <section className="workflow-review-actions">
      <div>
        <button className="button-primary" type="button" disabled={Boolean(busy) || returning} onClick={() => perform('accept-technical', () => client.acceptWorkOrder(workOrder.id, { expected_version: workOrder.version, mode: 'TECHNICAL' }), 'Đã nghiệm thu kỹ thuật.')}>{copyText('Nghiệm thu kỹ thuật')}</button>
        <button className="button-secondary" type="button" disabled={Boolean(busy)} aria-expanded={returning}
          onClick={() => setReturning(value => !value)}>{copyText(returning ? 'Hủy yêu cầu làm lại' : 'Yêu cầu làm lại')}</button>
      </div>
      {returning && <form onSubmit={async event => {
        event.preventDefault();
        if (await perform('request-rework', () => client.requestWorkOrderRework(workOrder.id, {
          expected_version: workOrder.version, reason: reworkNote.trim(),
        }), 'Đã gửi yêu cầu làm lại cho kỹ thuật viên.')) {
          setReturning(false);
          setReworkNote('');
        }
      }}>
        <label>{copyText('Nội dung cần làm lại')}
          <textarea value={reworkNote} onChange={event => setReworkNote(event.target.value)} minLength={3} maxLength={500} required rows={2} />
        </label>
        <button className="button-primary" type="submit" disabled={Boolean(busy) || reworkNote.trim().length < 3}>{copyText('Gửi yêu cầu làm lại')}</button>
      </form>}
    </section>}

    {canAddCost && ['IN_PROGRESS', 'WAITING_ACCEPTANCE'].includes(status) && <section className="workflow-order-section workflow-cost-section"><h5>{copyText("Chi phí")}</h5>
      {costLines.map(line => <div className="workflow-list-row" key={line.id}><span>{copyText(line.description)} · {line.amount_vnd.toLocaleString(messageLocale())} ₫</span><span>{line.cost_bearer === 'RESIDENT' ? copyText("Cư dân") : copyText("Ban quản lý")} · {codeLabel(line.status)}</span></div>)}
      <div className="workflow-form-grid"><label>{copyText("Mô tả")}<input value={costDescription} onChange={event => setCostDescription(event.target.value)} /></label><label>{copyText("Số tiền (₫)")}<input inputMode="numeric" value={costAmount} onChange={event => setCostAmount(event.target.value.replace(/\D/g, ''))} /></label><label>{copyText("Đơn vị chịu")}<select value={costBearer} onChange={event => setCostBearer(event.target.value)}><option value="MANAGEMENT">{copyText("Ban quản lý")}</option><option value="RESIDENT">{copyText("Cư dân")}</option></select></label>
        {costBearer === 'RESIDENT' && <label>{copyText("Bằng chứng")}<select value={costEvidenceId} onChange={event => setCostEvidenceId(event.target.value)}><option value="">{copyText("Chọn ảnh")}</option>{evidence.map(item => <option key={item.id} value={item.id}>{item.original_name}</option>)}</select></label>}</div>
      <button className="button-secondary" type="button" disabled={Boolean(busy) || costDescription.trim().length < 2 || !costAmount || (costBearer === 'RESIDENT' && !costEvidenceId)} onClick={submitCost}>{copyText("Ghi nhận chi phí")}</button>
    </section>}

    {canPerform && status === 'IN_PROGRESS' && <section className="workflow-submit">
      {unfinished > 0 && <p>{phrase('Còn {0} mục kiểm tra bắt buộc.', unfinished)}</p>}
      {needsPhoto && <p>{copyText('Thêm ảnh kết quả trước khi gửi nghiệm thu.')}</p>}
      <div className="workflow-action-row"><label>{copyText("Kết quả xử lý")}
        <textarea aria-label={copyText('Kết quả xử lý')} rows={2} maxLength={4000} value={resultSummary} onChange={event => setResultSummary(event.target.value)} />
      </label><button className="button-primary" type="button"
        disabled={Boolean(busy) || unfinished > 0 || needsPhoto || resultSummary.trim().length < 3}
        onClick={() => perform('submit', () => client.submitWorkOrder(workOrder.id, {
          expected_version: workOrder.version, result_summary: resultSummary.trim(),
        }), 'Đã gửi Work Order nghiệm thu.')}>{copyText("Gửi nghiệm thu")}</button></div>
    </section>}

    {status === 'WAITING_ACCEPTANCE' && isCskh && <section className="workflow-action-row"><label>{copyText("Lý do nghiệm thu thay mặt")}<input value={acceptanceReason} onChange={event => setAcceptanceReason(event.target.value)} /></label><label>{copyText("Bằng chứng")}<select value={evidenceId} onChange={event => setEvidenceId(event.target.value)}><option value="">{copyText("Chọn ảnh")}</option>{evidence.map(item => <option key={item.id} value={item.id}>{item.original_name}</option>)}</select></label><button className="button-primary" type="button" disabled={Boolean(busy) || acceptanceReason.trim().length < 3 || !evidenceId} onClick={() => perform('accept-proxy', () => client.acceptWorkOrder(workOrder.id, { expected_version: workOrder.version, mode: 'PROXY', reason: acceptanceReason, evidence_id: evidenceId }), 'Đã nghiệm thu thay mặt cư dân.')}>{copyText("Nghiệm thu thay mặt")}</button></section>}
    {status === 'COMPLETED' && (isLead || isCskh) && <button className="button-secondary" type="button" disabled={Boolean(busy)} onClick={() => perform('close-work-order', () => client.closeWorkOrder(workOrder.id, workOrder.version), 'Đã đóng Work Order.')}>{copyText("Đóng Work Order")}</button>}
    {isLead && (status === 'CLOSED' || (status === 'CANCELLED' && !workOrder.resident_recheck_id)) && <div className="workflow-action-row"><label>{copyText("Lý do mở lại")}<input value={reason} onChange={event => setReason(event.target.value)} /></label><button className="button-secondary" type="button" disabled={Boolean(busy) || reason.trim().length < 3} onClick={() => perform('reopen', () => client.reopenWorkOrder(workOrder.id, { expected_version: workOrder.version, reason }), 'Đã mở lại Work Order.')}>{copyText("Mở lại")}</button></div>}
    {isLead && ['DRAFT', 'ASSIGNED'].includes(status) && <div className="workflow-action-row"><label>{copyText("Lý do hủy")}<input value={reason} onChange={event => setReason(event.target.value)} /></label><button className="button-text" type="button" disabled={Boolean(busy) || reason.trim().length < 3} onClick={() => perform('cancel', () => client.cancelWorkOrder(workOrder.id, { expected_version: workOrder.version, reason }), 'Đã hủy Work Order.')}>{copyText("Hủy Work Order")}</button></div>}
  </article>;
}
