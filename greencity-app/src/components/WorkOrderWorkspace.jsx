import { messageLocale, codeLabel, message as copyText, phrase } from "../preferences/messages.js";
import { SourceLinks } from './SadCompletionPanels';
import { RequestConversation } from './PortalPanels';
import { RequestCopilot } from './RequestCopilot';
import { DraftTranslationBar, TranslatedRecord, inferTextLanguage } from './TranslationControls';
import { RequestAttention } from './RequestAttention';
import { RequestPhoto } from './RequestPhoto';
import { RequestDuplicateReview } from './RequestDuplicateReview';
import { WorkflowDiagram } from './WorkflowDiagram';
import { WorkOrderPhotoCheck } from './WorkOrderPhotoCheck';
import { CameraCaptureButton } from './CameraCaptureButton';
import { CleaningEvidencePanel } from './CleaningEvidencePanel.jsx';
import { APPOINTMENT_STATUS_LABELS, StaffRepairAppointmentPanel, formatAppointmentWindow } from './RepairAppointmentPanel';
import { buildWorkflowModel, formatWorkflowTimestamp } from '../data/workflowProgress.js';
import { ROUTING_DEPARTMENT_LABELS } from '../data/serviceRequestView.js';
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { AlertCircle, ArrowRight, CheckCircle2, ClipboardCheck, RefreshCw, Upload } from 'lucide-react';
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
const nonTechnicalDepartments = ['CSKH_DIRECT', 'CLEANING', 'SECURITY'];
const ownersForDepartment = (people, department) => nonTechnicalDepartments.includes(department)
  ? people.filter(person => person.role === 'cskh') : people;
const pickOwner = (people, preferred, accountId) => people.some(person => person.id === preferred) ? preferred
  : people.some(person => person.id === accountId) ? accountId : people.length === 1 ? people[0].id : '';

export function resolveStaffRequestHandler({ request, workOrders = [], workflowModel = null }) {
  if (!request) return '';
  if (request.resident_recheck?.state === 'PENDING') return copyText('Chăm sóc khách hàng (chờ xem lại)');
  if (request.complaint_open) return copyText('Chăm sóc khách hàng (giải quyết khiếu nại)');
  if (request.status === 'CLOSED') return copyText('Đã hoàn tất');
  if (request.status === 'CANCELLED') return copyText('Yêu cầu đã hủy');
  if (request.status === 'WAITING_INFO') return copyText('Cư dân (chờ bổ sung thông tin)');
  if (request.status === 'NEW') return copyText('Chăm sóc khách hàng (chờ phân loại)');
  if (request.status === 'RESOLVED') {
    return request.owner_name
      ? phrase('Chăm sóc khách hàng · {0}', request.owner_name)
      : copyText('Chăm sóc khách hàng (chờ công bố và đóng)');
  }
  const activeDept = request.routing_department || (workOrders.length > 0 ? 'TECHNICAL' : null);
  if (activeDept === 'CSKH_DIRECT') {
    return request.owner_name
      ? phrase('Chăm sóc khách hàng · {0}', request.owner_name)
      : copyText('Chăm sóc khách hàng');
  }
  if (activeDept === 'CLEANING') {
    return request.routing_assignee_name
      ? phrase('Bộ phận Vệ sinh · {0}', request.routing_assignee_name)
      : copyText('Bộ phận Vệ sinh');
  }
  if (activeDept === 'SECURITY') {
    return request.routing_assignee_name
      ? phrase('Bộ phận An ninh · {0}', request.routing_assignee_name)
      : copyText('Bộ phận An ninh');
  }
  const primaryOrder = workflowModel?.primaryOrder || workOrders[0] || null;
  if (!primaryOrder || primaryOrder.status === 'CANCELLED') {
    return request.owner_name
      ? phrase('Chăm sóc khách hàng · {0}', request.owner_name)
      : copyText('Chăm sóc khách hàng');
  }
  if (primaryOrder.status === 'DRAFT' || primaryOrder.assignment_needs_redispatch) {
    return copyText('Trưởng bộ phận Kỹ thuật');
  }
  if (primaryOrder.assignment_pending) {
    return primaryOrder.assigned_to_name
      ? phrase('Chờ kỹ thuật viên nhận · {0}', primaryOrder.assigned_to_name)
      : copyText('Chờ kỹ thuật viên nhận việc');
  }
  if (['ASSIGNED', 'IN_PROGRESS', 'ON_HOLD'].includes(primaryOrder.status)) {
    return primaryOrder.assigned_to_name
      ? phrase('Kỹ thuật viên · {0}', primaryOrder.assigned_to_name)
      : copyText('Kỹ thuật viên được giao');
  }
  if (primaryOrder.status === 'WAITING_ACCEPTANCE') {
    return copyText('Trưởng bộ phận Kỹ thuật (chờ nghiệm thu)');
  }
  return request.owner_name
    ? phrase('Chăm sóc khách hàng · {0}', request.owner_name)
    : copyText('Chăm sóc khách hàng');
}

export function resolveStaffNextAction({
  request, workOrders = [], workflowModel = null, account, roles, canTriage, canLead, canManageAppointment = false,
  showOrder, recheckDraft, pendingRecheck, isNonTechnical, activeRoutingDept, canExecuteRoutedDept,
}) {
  if (!request) return null;
  if (canTriage && pendingRecheck) return { target: 'recheck', label: 'Xem đề nghị kiểm tra lại' };
  if (canTriage && request.complaint_open) return { target: 'complaint', label: 'Xem khiếu nại cần xử lý' };
  if (canManageAppointment && request.repair_appointment?.status === 'RESCHEDULE_REQUESTED' && !['CLOSED', 'CANCELLED'].includes(request.status)) {
    return { target: 'appointment', label: 'Xem đề nghị đổi giờ hẹn' };
  }
  if (canTriage && request.status === 'NEW') return { target: 'triage', label: 'Tiếp nhận và phân loại' };
  if (canTriage && request.status === 'WAITING_INFO') return { target: 'conversation', label: 'Mở trao đổi với cư dân' };
  if (showOrder && recheckDraft) return { target: 'create-order', label: 'Đi tới phiếu kiểm tra lại' };
  if (canTriage && request.status === 'RESOLVED' && !pendingRecheck && !recheckDraft) {
    return { target: 'close', label: request.unit_id ? 'Đi tới công bố kết quả' : 'Đi tới bước đóng hồ sơ' };
  }
  if (isNonTechnical && canExecuteRoutedDept && ['TRIAGED', 'IN_PROGRESS', 'WAITING_INFO'].includes(request.status) && request.link_type !== 'DUPLICATE') {
    if (activeRoutingDept !== 'CSKH_DIRECT' && request.routing_status !== 'IN_PROGRESS') {
      return { target: 'routed-dept', label: 'Đi tới bước nhận xử lý' };
    }
    return { target: 'routed-dept', label: 'Nhập kết quả xử lý' };
  }
  if (showOrder && workOrders.length === 0) return { target: 'create-order', label: 'Tạo phiếu giao việc' };
  if (!isNonTechnical && workOrders.length > 0) {
    const primaryOrder = workflowModel?.primaryOrder || workOrders[0];
    if (canLead && !primaryOrder.maintenance_deferred_until && ['DRAFT', 'ASSIGNED'].includes(primaryOrder.status)) {
      return { target: 'work-orders', label: primaryOrder.assignment_pending ? 'Xem trạng thái giao việc' : 'Chọn kỹ thuật viên xử lý' };
    }
    if (canLead && primaryOrder.assigned_to_id !== account.accountId && primaryOrder.status === 'WAITING_ACCEPTANCE') {
      return { target: 'work-orders', label: 'Kiểm tra và nghiệm thu' };
    }
    if (roles.has('technician') && primaryOrder.assigned_to_id === account.accountId && ['ASSIGNED', 'ON_HOLD'].includes(primaryOrder.status)) {
      return { target: 'work-orders', label: 'Đi tới phiếu cần thực hiện' };
    }
    if (roles.has('technician') && primaryOrder.assigned_to_id === account.accountId && primaryOrder.status === 'IN_PROGRESS') {
      return { target: 'work-orders', label: 'Cập nhật kết quả thi công' };
    }
    if (canTriage && primaryOrder.status === 'WAITING_ACCEPTANCE' && primaryOrder.assigned_to_id !== account.accountId) {
      return { target: 'work-orders', label: 'Xem phiếu chờ nghiệm thu' };
    }
    if ((canLead || canTriage) && primaryOrder.status === 'COMPLETED') {
      return { target: 'work-orders', label: 'Hoàn tất phiếu kỹ thuật' };
    }
  }
  if (canTriage && ['TRIAGED', 'IN_PROGRESS'].includes(request.status)) {
    return { target: 'conversation', label: 'Mở trao đổi với cư dân' };
  }
  return null;
}

function TriageSuggestion({ client, request, disabled, routingDepartment, canChangeDepartment,
  onApplyPriority, onApplyCategory, onApplyChecklist, onApplyDepartment }) {
  const [suggestion, setSuggestion] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [checklistApplied, setChecklistApplied] = useState(false);
  const pending = useRef(null);
  useEffect(() => () => pending.current?.abort(), []);

  const generate = async () => {
    if (pending.current) return;
    const controller = new AbortController();
    pending.current = controller;
    setLoading(true);
    setSuggestion(null);
    setError(null);
    setChecklistApplied(false);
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

  const suggestedDepartment = suggestion?.suggested_routing_department;
  const showTechnicalDetails = routingDepartment === 'TECHNICAL' && !nonTechnicalDepartments.includes(suggestedDepartment);
  return <div className="workflow-triage-suggestion">
    <button className="button-secondary" type="button" disabled={disabled || loading} onClick={generate}>
      {copyText('Gợi ý xử lý')}
    </button>
    <p className="workflow-triage-note">{copyText('GreenAssistant dùng tiêu đề, mô tả và ảnh đủ điều kiện khi tính năng ảnh được bật.')}</p>
    <div aria-live="polite">
      {loading && <p>{copyText('Đang lấy gợi ý từ GreenAssistant…')}</p>}
      {suggestion && <dl>
        <div><dt>{copyText('Tóm tắt sự việc')}</dt><dd>{suggestion.summary}</dd></div>
        <div><dt>{copyText('Mức ưu tiên đề xuất')}</dt><dd>{suggestion.priority ? codeLabel(suggestion.priority) : copyText('Cần nhân viên xác minh')}</dd></div>
        {suggestedDepartment && <div><dt>{copyText('Bộ phận đề xuất')}</dt>
          <dd>{copyText(ROUTING_DEPARTMENT_LABELS[suggestedDepartment])}</dd></div>}
        {suggestion.evidence && <div>
          <dt>{copyText('Căn cứ đề xuất')}</dt><dd className="workflow-triage-evidence"><q>{suggestion.evidence}</q></dd>
        </div>}
        {suggestion.follow_up_question && <div>
          <dt>{copyText('Câu hỏi cần bổ sung')}</dt><dd>{suggestion.follow_up_question}</dd>
        </div>}
        {suggestion.visual_findings?.length > 0 && <div>
          <dt>{copyText('Quan sát từ ảnh đính kèm')}</dt>
          <dd><ul>{suggestion.visual_findings.map((item, index) => <li key={index}>
            {phrase('Ảnh {0} · {1}', item.image_number, item.observation)}
          </li>)}</ul></dd>
        </div>}
        {suggestion.suggested_category && <div>
          <dt>{copyText('Loại sự cố đề xuất')}</dt><dd>{suggestion.suggested_category.name}</dd>
        </div>}
        {showTechnicalDetails && suggestion.suggested_checklist?.length > 0 && <div>
          <dt>{copyText('Các bước kiểm tra đề xuất')}</dt>
          <dd><ol>{suggestion.suggested_checklist.map(item => <li key={item}>{item}</li>)}</ol></dd>
        </div>}
        {showTechnicalDetails && suggestion.suggested_materials?.length > 0 && <div>
          <dt>{copyText('Vật tư cần kiểm tra')}</dt>
          <dd><ul>{suggestion.suggested_materials.map(item => <li key={item}>{item}</li>)}</ul></dd>
        </div>}
      </dl>}
      {suggestion?.visual_status === 'NO_CLEAR_FINDINGS' && <p>{copyText('Chưa có dấu hiệu rõ từ ảnh. Hãy đối chiếu với mô tả.')}</p>}
      {suggestion?.visual_status === 'NO_USABLE_IMAGES' && <p>{copyText('Hồ sơ chưa có ảnh đọc được. Gợi ý dựa trên mô tả.')}</p>}
      {suggestion?.visual_status === 'UNAVAILABLE' && <p>{copyText('Phân tích ảnh tạm thời gián đoạn. Gợi ý dựa trên mô tả.')}</p>}
    </div>
    {error && <p role="alert">{copyText(textError(error))}</p>}
    {suggestion?.priority && <button className="button-secondary" type="button" disabled={disabled}
      onClick={() => onApplyPriority(suggestion.priority)}>{copyText('Dùng mức ưu tiên đề xuất')}</button>}
    {suggestion?.suggested_category && <button className="button-secondary" type="button" disabled={disabled}
      onClick={() => onApplyCategory(suggestion.suggested_category)}>{copyText('Chọn loại sự cố đề xuất')}</button>}
    {suggestedDepartment && suggestedDepartment !== routingDepartment && canChangeDepartment && <button type="button"
      className="button-secondary" disabled={disabled} onClick={() => onApplyDepartment(suggestedDepartment)}>
      {copyText('Chọn bộ phận đề xuất')}</button>}
    {showTechnicalDetails && suggestion?.suggested_checklist?.length > 0 && <button className="button-secondary" type="button" disabled={disabled || checklistApplied}
      onClick={() => { onApplyChecklist(suggestion.suggested_checklist); setChecklistApplied(true); }}>
      {copyText(checklistApplied ? 'Đã thêm vào danh sách kiểm tra của bản nháp' : 'Dùng các bước kiểm tra đề xuất')}
    </button>}
  </div>;
}

function RequestRecheckReview({ client, request, busy, onReview, sectionRef }) {
  const [reason, setReason] = useState('');
  const recheck = request.resident_recheck;
  const loadPhoto = useCallback(signal =>
    client.downloadRequestRecheckPhoto(request.id, recheck.photo_id, { signal }), [client, request.id, recheck.photo_id]);
  const pending = recheck.state === 'PENDING';
  const heading = pending ? 'Phản ánh cần xem lại'
    : recheck.state === 'REDISPATCH' ? 'Chờ điều phối lại'
      : recheck.state === 'ACCEPTED' ? 'Đã tiếp tục xử lý phản ánh' : 'Đã xem lại và giữ kết quả';
  return <section ref={sectionRef} tabIndex={-1} className="workflow-section" aria-label={copyText(heading)}>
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
  const [requestEvidence, setRequestEvidence] = useState([]);
  const [triageAssignees, setTriageAssignees] = useState([]);
  const [deptAssignees, setDeptAssignees] = useState([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState('');
  const [evidenceUploading, setEvidenceUploading] = useState(false);
  const [error, setError] = useState(null);
  const [loadError, setLoadError] = useState(null);
  const [notice, setNotice] = useState('');
  const [ownerId, setOwnerId] = useState('');
  const [priority, setPriority] = useState(selectedTask.priority);
  const [routingDepartment, setRoutingDepartment] = useState('TECHNICAL');
  const [routingAssigneeId, setRoutingAssigneeId] = useState('');
  const [routingNote, setRoutingNote] = useState('');
  const [directResult, setDirectResult] = useState('');
  const [deptReworkOpen, setDeptReworkOpen] = useState(false);
  const [deptReworkReason, setDeptReworkReason] = useState('');
  const [categoryChoice, setCategoryChoice] = useState(null);
  const [draft, setDraft] = useState(null);
  const [showExtraOrder, setShowExtraOrder] = useState(false);
  const commandKeys = useRef(new Map());
  const running = useRef(false);
  const hasLoaded = useRef(false);
  const recheckHeading = useRef(null);
  const recheck = request?.resident_recheck;
  const replacing = recheck?.state === 'REDISPATCH';
  const recheckOrder = workOrders.find(order => order.id === recheck?.work_order_id);
  const recheckDraft = canTriage && !nonTechnicalDepartments.includes(request?.routing_department) && (replacing || (request?.status === 'IN_PROGRESS'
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
  const selectedCategory = categoryChoice?.version === request?.version ? categoryChoice : null;
  const checklistInvalid = checklist.length < 1 || checklist.length > 50 ||
    checklist.some(label => label.length < 2 || label.length > 300);

  const load = useCallback(async signal => {
    if (!hasLoaded.current) setLoading(true);
    setError(null);
    setLoadError(null);
    try {
      const tasks = [
        client.getServiceRequest(requestId, { signal }),
        client.listServiceRequestWorkOrders(requestId, { signal }),
        canTriage ? client.listServiceRequestAssignees(requestId, 'triage', { signal }) : Promise.resolve([]),
        typeof client.listServiceRequestEvidence === 'function'
          ? client.listServiceRequestEvidence(requestId, { signal }).catch(() => [])
          : Promise.resolve([]),
      ];
      const [nextRequest, nextOrders, nextTriageAssignees, nextEvidence] = await Promise.all(tasks);
      if (signal?.aborted) return;
      hasLoaded.current = true;
      setRequest(current => current?.id === nextRequest.id && current.version > nextRequest.version ? current : nextRequest);
      setWorkOrders(nextOrders);
      setRequestEvidence(Array.isArray(nextEvidence) ? nextEvidence : []);
      setTriageAssignees(nextTriageAssignees);
      setPriority(nextRequest.priority);
      setRoutingDepartment(nextRequest.routing_department || 'TECHNICAL');
      setRoutingAssigneeId(nextRequest.routing_assignee_id || '');
      setRoutingNote(nextRequest.routing_note || '');
      setDirectResult(nextRequest.routing_result_summary || '');
      setOwnerId(pickOwner(ownersForDepartment(nextTriageAssignees, nextRequest.routing_department),
        nextRequest.owner_account_id, account.accountId));
    } catch (caught) {
      if (!signal?.aborted && caught?.name !== 'AbortError') setLoadError(caught);
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, [account.accountId, canTriage, client, requestId]);

  useEffect(() => {
    const controller = new AbortController();
    load(controller.signal);
    return () => controller.abort();
  }, [load]);

  useEffect(() => {
    if (!canTriage || !['CLEANING', 'SECURITY'].includes(routingDepartment) || !client?.listServiceRequestAssignees) {
      setDeptAssignees([]);
      return undefined;
    }
    const controller = new AbortController();
    const purpose = routingDepartment === 'CLEANING' ? 'cleaning' : 'security';
    client.listServiceRequestAssignees(requestId, purpose, { signal: controller.signal })
      .then(people => { if (!controller.signal.aborted) setDeptAssignees(people); })
      .catch(() => { if (!controller.signal.aborted) setDeptAssignees([]); });
    return () => controller.abort();
  }, [canTriage, client, requestId, routingDepartment]);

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
    expected_version: request.version,
    owner_account_id: ownerId,
    priority,
    category_id: selectedCategory?.id,
    routing_department: routingDepartment,
    routing_assignee_id: ['CLEANING', 'SECURITY'].includes(routingDepartment) && routingAssigneeId ? routingAssigneeId : undefined,
    routing_note: routingNote.trim() || undefined,
  }), 'Đã lưu phân loại yêu cầu.');

  const performDepartmentAction = (action, payload, successText) => request && perform(
    `dept-${action.toLowerCase()}`,
    () => client.performServiceRequestDepartmentAction(request.id, {
      expected_version: request.version,
      action,
      ...payload,
    }),
    successText,
  );

  const applySuggestedChecklist = items => setDraft(current => {
    if (!current) return { ...details, checklist: items.join('\n') };
    const lines = current.checklist.split(/\r?\n/).map(label => label.trim()).filter(Boolean);
    const additional = items.filter(item => !lines.includes(item)).slice(0, Math.max(0, 50 - lines.length));
    return { ...current, checklist: [...lines, ...additional].join('\n') };
  });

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
  const requestClose = (result, photoId, linkedVersion) => request && perform('close-request', async () => {
    const closed = await client.closeServiceRequest(request.id, {
      expected_version: request.version, resident_result: result, resident_photo_id: photoId,
      expected_linked_version: linkedVersion,
    });
    setRequest(current => current?.id !== closed.id || current.version > closed.version ? current : {
      ...current, status: closed.status, version: closed.version, closed_at: closed.closed_at,
      resolved_at: closed.resolved_at, csat_score: closed.csat_score, sla_deadline: closed.sla_deadline,
    });
  }, linkedVersion == null ? 'Đã đóng yêu cầu.' : 'Đã đóng phản ánh trùng.');
  const pendingRecheck = request?.resident_recheck?.state === 'PENDING';
  const reviewRecheck = (action, reason) => {
    const intent = `${action}:${request.version}:${reason}`;
    return perform(intent, () => client.portalCommand(`/requests/${request.id}/messages`,
      { action, reason, expected_version: request.version }, { idempotencyKey: keyFor(intent) }),
    action === 'ACCEPT_RECHECK' ? 'Đã chuyển yêu cầu sang tiếp tục xử lý.' : 'Đã gửi kết quả xem lại cho cư dân.');
  };

  const activeRoutingDept = request?.routing_department || (workOrders.length > 0 ? 'TECHNICAL' : null);
  const isNonTechnical = nonTechnicalDepartments.includes(activeRoutingDept);
  const canChangeDepartment = !workOrders.some(order => order.status !== 'CANCELLED');
  const chooseDepartment = department => {
    setRoutingDepartment(department);
    setRoutingAssigneeId('');
    setRoutingNote('');
    setOwnerId(pickOwner(ownersForDepartment(triageAssignees, department), ownerId, account.accountId));
  };
  const canExecuteRoutedDept = activeRoutingDept === 'CLEANING'
    ? (roles.has('cleaning') || roles.has('admin') || roles.has('director'))
    : activeRoutingDept === 'SECURITY'
      ? (roles.has('security') || roles.has('admin') || roles.has('director'))
      : activeRoutingDept === 'CSKH_DIRECT'
        ? canTriage
        : false;
  const showTriage = canTriage && request?.id === requestId && ['NEW', 'TRIAGED'].includes(request.status);
  const showOrder = !isNonTechnical && (recheckDraft || (canCreate && request && !['RESOLVED', 'CLOSED', 'CANCELLED'].includes(request.status)
    && request.link_type !== 'DUPLICATE'
    && (request.status !== 'NEW' || !canTriage)));
  const triageForm = showTriage && <div className="workflow-triage-form">
    <div className="workflow-form-grid">
      <label>{copyText("Người phụ trách")}<select value={ownerId} onChange={event => setOwnerId(event.target.value)}>
        <option value="">{copyText("Chọn người phụ trách")}</option>
        {ownersForDepartment(triageAssignees, routingDepartment).map(person => <option value={person.id} key={`${person.id}-${person.role}`}>{person.full_name} · {codeLabel(person.role)}</option>)}
      </select></label>
      <label>{copyText("Ưu tiên")}<select name="priority" value={priority} onChange={event => setPriority(event.target.value)}>
        {['LOW', 'MEDIUM', 'HIGH', 'URGENT'].map(value => <option key={value} value={value}>{codeLabel(value)}</option>)}
      </select></label>
      <label className="workflow-wide">{copyText("Bộ phận xử lý")}
        <select name="routing_department" value={routingDepartment} disabled={Boolean(busy) || !canChangeDepartment}
          onChange={event => chooseDepartment(event.target.value)}>
          <option value="TECHNICAL">{copyText("Kỹ thuật (qua Trưởng BP Kỹ thuật)")}</option>
          <option value="CSKH_DIRECT">{copyText("CSKH xử lý trực tiếp (hành chính / góp ý / giải đáp)")}</option>
          <option value="CLEANING">{copyText("Vệ sinh môi trường")}</option>
          <option value="SECURITY">{copyText("An ninh & Tuần tra")}</option>
        </select>
      </label>
      {['CLEANING', 'SECURITY'].includes(routingDepartment) && <label className="workflow-wide">
        {copyText("Nhân sự bộ phận (không bắt buộc)")}
        <select value={routingAssigneeId} disabled={Boolean(busy)} onChange={event => setRoutingAssigneeId(event.target.value)}>
          <option value="">{copyText("Tổ phụ trách tòa nhà")}</option>
          {deptAssignees.map(person => <option value={person.id} key={person.id}>{person.full_name}</option>)}
        </select>
      </label>}
      {routingDepartment !== 'TECHNICAL' && <label className="workflow-wide">
        {copyText("Ghi chú chuyển xử lý (không bắt buộc)")}
        <input value={routingNote} maxLength={1000} disabled={Boolean(busy)}
          placeholder={copyText("Hướng dẫn hoặc phạm vi cần xử lý…")}
          onChange={event => setRoutingNote(event.target.value)} />
      </label>}
    </div>
    {selectedCategory && <div className="workflow-action-row">
      <span>{phrase('Loại sự cố đã chọn · {0}', selectedCategory.name)}</span>
      <button className="button-text" type="button" disabled={Boolean(busy)}
        onClick={() => setCategoryChoice(null)}>{copyText('Bỏ chọn loại sự cố')}</button>
    </div>}
    <button className={request.status === 'NEW' ? 'button-primary' : 'button-secondary'} type="button"
      disabled={Boolean(busy) || !ownerId} onClick={triage}>{busy === 'triage' ? copyText("Đang lưu…") : copyText("Lưu phân loại")}</button>
    <TriageSuggestion key={`${request.id}:${request.version}`} client={client} request={request}
      disabled={Boolean(busy)} onApplyPriority={setPriority} routingDepartment={routingDepartment}
      canChangeDepartment={canChangeDepartment} onApplyDepartment={chooseDepartment}
      onApplyCategory={category => setCategoryChoice({ ...category, version: request.version })}
      onApplyChecklist={applySuggestedChecklist} />
  </div>;

  const displayedError = error || loadError;
  const workflowModel = useMemo(
    () => (request ? buildWorkflowModel({ request, workOrders, task: selectedTask }) : null),
    [request, workOrders, selectedTask],
  );
  const sectionRefs = useRef({});
  const conversationDetailsRef = useRef(null);
  const setSectionRef = key => node => {
    if (node) sectionRefs.current[key] = node;
    else delete sectionRefs.current[key];
  };
  const focusTargetSection = key => {
    const node = sectionRefs.current[key];
    if (!node) return;
    node.scrollIntoView?.({ block: 'start' });
    const control = node.querySelector?.('select:not(:disabled), textarea:not(:disabled), input:not(:disabled):not([type="hidden"]), button:not(:disabled), summary');
    if (control) control.focus?.({ preventScroll: true });
    else node.focus?.({ preventScroll: true });
  };
  const jumpToNextAction = target => {
    if (target === 'conversation') {
      setShowConversation(true);
      if (conversationDetailsRef.current) conversationDetailsRef.current.open = true;
    }
    if (typeof globalThis.requestAnimationFrame === 'function') {
      globalThis.requestAnimationFrame(() => focusTargetSection(target));
    } else {
      focusTargetSection(target);
    }
  };
  const createdDisplay = formatWorkflowTimestamp(request?.created_at)
    || (selectedTask?.createdAt && selectedTask.createdAt !== 'Không xác định' ? selectedTask.createdAt : '—');
  const rawDeadline = request?.sla_deadline || selectedTask?.slaDeadlineRaw || null;
  const deadlineDisplay = formatWorkflowTimestamp(rawDeadline)
    || (selectedTask?.deadline && selectedTask.deadline !== 'Không xác định' ? selectedTask.deadline : null);
  const currentHandler = useMemo(
    () => resolveStaffRequestHandler({ request, workOrders, workflowModel }),
    [request, workOrders, workflowModel],
  );
  const canManageAppointment = Boolean(
    request?.unit_id && !isNonTechnical && request?.link_type !== 'DUPLICATE' && (
      roles.has('cskh') || roles.has('technical_lead') || roles.has('director')
      || (roles.has('technician') && workOrders.some(order => order.assigned_to_id === account.accountId && !['CANCELLED', 'CLOSED'].includes(order.status)))
    ),
  );
  const nextAction = useMemo(
    () => resolveStaffNextAction({
      request, workOrders, workflowModel, account, roles, canTriage, canLead, canManageAppointment,
      showOrder, recheckDraft, pendingRecheck, isNonTechnical, activeRoutingDept, canExecuteRoutedDept,
    }),
    [request, workOrders, workflowModel, account, canTriage, canLead, canManageAppointment, showOrder, recheckDraft, pendingRecheck, isNonTechnical, activeRoutingDept, canExecuteRoutedDept],
  );
  return <div className="workflow-workspace">
    {loading && <div className="workflow-state" role="status"><RefreshCw size={17} className="workflow-spin" />{copyText("Đang tải hồ sơ và Work Order từ máy chủ…")}</div>}
    {displayedError && <div className="workflow-error" role="alert">
      <AlertCircle size={18} />
      <div>
        <strong>{copyText(!error && notice ? notice : "Không hoàn tất được thao tác.")}</strong>
        {!error && notice && <p>{copyText("Chưa tải lại được chi tiết hồ sơ.")}</p>}
        <p>{textError(displayedError)}</p>
        {displayedError.correlationId && <small>{phrase("Mã đối chiếu: {0}", displayedError.correlationId)}</small>}
      </div>
      <button className="button-text" disabled={Boolean(busy)} onClick={() => load()}>{copyText("Tải lại")}</button>
    </div>}
    {!loading && request && <>
      <TranslatedRecord client={client} resourceType="SERVICE_REQUEST" resourceId={request.id}
        version={request.version} original={{ title: request.title, description: request.description }}>
        {({ values, controls, isShowingTranslation }) => <section className="workflow-request-summary">
          <div className="workflow-task-strip" role="region" aria-label={copyText("Tóm tắt xử lý phản ánh")}>
            <dl className="workflow-task-meta">
              <div className="workflow-task-item">
                <dt>{copyText("Trạng thái")}</dt>
                <dd>
                  <span className={`workflow-status workflow-status-${request.status.toLowerCase()}`}>
                    {copyText(STATUS_LABELS[request.status]) || codeLabel(request.status)}
                  </span>
                </dd>
              </div>
              <div className="workflow-task-item">
                <dt>{copyText("Bên đang xử lý")}</dt>
                <dd>{currentHandler}</dd>
              </div>
              {deadlineDisplay && <div className="workflow-task-item">
                <dt>{copyText("Thời hạn")}</dt>
                <dd className="workflow-task-deadline">
                  <span>{deadlineDisplay}</span>
                  {workflowModel?.slaPaused && <span className="workflow-deadline-flag is-paused">{copyText("Tạm dừng tính hạn")}</span>}
                  {!workflowModel?.slaPaused && workflowModel?.isSlaOverdue && <span className="workflow-deadline-flag is-overdue">{copyText("Quá hạn")}</span>}
                </dd>
              </div>}
              {request.repair_appointment && request.repair_appointment.status !== 'CANCELLED' && <div className="workflow-task-item">
                <dt>{copyText("Lịch hẹn vào căn hộ")}</dt>
                <dd className="workflow-task-deadline">
                  <span>{formatAppointmentWindow(request.repair_appointment.starts_at, request.repair_appointment.ends_at)}</span>
                  <span className={`repair-appointment-badge is-${request.repair_appointment.status === 'CONFIRMED' ? 'emerald' : request.repair_appointment.status === 'RESCHEDULE_REQUESTED' ? 'blue' : 'amber'}`}>
                    {copyText(APPOINTMENT_STATUS_LABELS[request.repair_appointment.status] || request.repair_appointment.status)}
                  </span>
                </dd>
              </div>}
            </dl>
            {nextAction && <button type="button" className="button-primary workflow-next-action" disabled={Boolean(busy)}
              onClick={() => jumpToNextAction(nextAction.target)}>
              {copyText(nextAction.label)}
              <ArrowRight size={15} aria-hidden="true" />
            </button>}
          </div>
          <div className="workflow-summary-heading"><h3>{values.title}</h3><span className="workflow-request-code">{request.code}</span></div>
          {controls}
          <p>{isShowingTranslation ? values.description : copyText(values.description)}</p>
          <dl className="workflow-summary-facts"><div><dt>{copyText("Ưu tiên")}</dt><dd>{codeLabel(request.priority)}</dd></div><div><dt>{copyText("Yêu cầu được tạo")}</dt><dd>{createdDisplay}</dd></div><div><dt>{copyText("Phiên bản")}</dt><dd>{request.version}</dd></div></dl>
        </section>}
      </TranslatedRecord>

      {workflowModel && <WorkflowDiagram compact model={workflowModel} />}

      {requestEvidence.length > 0 && (
        <section className="workflow-section" aria-label={copyText('Ảnh hiện trạng đính kèm')}>
          <div className="workflow-section-heading">
            <div>
              <h3>{copyText('Ảnh hiện trạng đính kèm')}</h3>
              <p>{phrase('{0} ảnh hiện trạng được đính kèm theo yêu cầu dịch vụ.', requestEvidence.length)}</p>
            </div>
          </div>
          <ul className="workflow-evidence-list">
            {requestEvidence.map(item => (
              <li key={item.id}>
                <span>{item.original_name}</span>
                {typeof client.downloadServiceRequestEvidence === 'function' && (
                  <RequestPhoto
                    load={signal => client.downloadServiceRequestEvidence(request.id, item.id, { signal })}
                    label="Xem ảnh"
                    description={item.original_name}
                  />
                )}
              </li>
            ))}
          </ul>
        </section>
      )}

      {!isNonTechnical && request.unit_id && request.link_type !== 'DUPLICATE' && (
        <StaffRepairAppointmentPanel
          key={`appointment:${request.id}:${request.repair_appointment?.version ?? 0}`}
          sectionRef={setSectionRef('appointment')}
          client={client}
          request={request}
          workOrders={workOrders}
          canManage={canManageAppointment}
          onUpdated={() => load()}
        />
      )}

      {canTriage && request.attention_signals?.length > 0 && <section className="workflow-section">
        <h3>{copyText('Cần theo dõi')}</h3>
        <RequestAttention signals={request.attention_signals} />
      </section>}

      {canTriage && request.resident_recheck && <RequestRecheckReview key={request.resident_recheck.id}
        sectionRef={setSectionRef('recheck')} client={client} request={request} busy={busy} onReview={reviewRecheck} />}

      {showTriage && (request.status === 'NEW' ? <section ref={setSectionRef('triage')} tabIndex={-1} className="workflow-section">
        <div className="workflow-section-heading"><ClipboardCheck size={18} aria-hidden="true" /><h3>{copyText("Tiếp nhận và phân loại")}</h3></div>
        {triageForm}
      </section> : <details ref={setSectionRef('triage')} className="workflow-section workflow-secondary-details">
        <summary>{copyText('Chỉnh sửa phân loại')}</summary>{triageForm}
      </details>)}

      {(canTriage || canLead) && <RequestDuplicateReview key={`${request.id}:${request.version}`} client={client} request={request}
        canChange={canTriage && workOrders.length === 0 && ['NEW', 'TRIAGED', 'WAITING_INFO'].includes(request.status)}
        onCloseDuplicate={canTriage && !pendingRecheck && !request.complaint_open
          ? result => requestClose(result, null, request.linked_request_version) : null}
        busy={Boolean(busy)} onReload={() => load()}
        onSave={values => perform('duplicate-link', () => client.setServiceRequestDuplicateLink(request.id, values),
          values.linked_request_id ? 'Đã liên kết phản ánh trùng.' : 'Đã gỡ liên kết phản ánh trùng.')} />}

      {canTriage && request.complaint_open ? <section ref={setSectionRef('complaint')} tabIndex={-1} className="workflow-section">
        <h3>{copyText('Khiếu nại đang chờ giải quyết')}</h3>
        <RequestConversation client={client} requestId={request.id} manager readOnly onChange={load} />
      </section> : canTriage && (request.resident_recheck || ['NEW', 'TRIAGED', 'IN_PROGRESS', 'WAITING_INFO'].includes(request.status)) &&
        <details ref={node => { conversationDetailsRef.current = node; setSectionRef('conversation')(node); }}
          className="workflow-section workflow-secondary-details" onToggle={event => setShowConversation(event.currentTarget.open)}>
          <summary>{copyText('Trao đổi với cư dân')}</summary>
          {showConversation && <RequestConversation key={request.resident_recheck?.state || request.id}
            client={client} requestId={request.id} manager
            initialCounterpartText={`${request.title}\n${request.description}`}
            renderReplyDraft={props => <RequestCopilot key={`${request.id}:${props.version}`}
              client={client} requestId={request.id} {...props} />}
            readOnly={pendingRecheck || ['RESOLVED', 'CLOSED'].includes(request.status)} onChange={load} />}
        </details>}

      {showOrder && (recheckDraft || workOrders.length === 0 || showExtraOrder) && <form ref={setSectionRef('create-order')} tabIndex={-1} className="workflow-section" onSubmit={createWorkOrder}>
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

      {isNonTechnical ? <section ref={setSectionRef('routed-dept')} tabIndex={-1} className="workflow-section">
        <div className="workflow-section-heading">
          <ClipboardCheck size={18} aria-hidden="true" />
          <div>
            <h3>{copyText(activeRoutingDept === 'CSKH_DIRECT'
              ? 'Xử lý trực tiếp bởi CSKH'
              : activeRoutingDept === 'CLEANING'
                ? 'Theo dõi xử lý — Bộ phận Vệ sinh'
                : 'Theo dõi xử lý — Bộ phận An ninh')}</h3>
            <p>{copyText(activeRoutingDept === 'CSKH_DIRECT'
              ? 'Yêu cầu phi kỹ thuật được CSKH xử lý trực tiếp, không chuyển sang Trưởng BP Kỹ thuật.'
              : 'Yêu cầu đã chuyển bộ phận chuyên trách trong tòa nhà thực hiện và phản hồi kết quả lại cho CSKH.')}</p>
          </div>
        </div>
        {request.routing_assignee_name && <p className="dept-routed-meta">
          {phrase('Phụ trách bộ phận: {0}', request.routing_assignee_name)}
        </p>}
        {request.routing_note && <p className="dept-routed-note">
          <strong>{copyText('Ghi chú bàn giao:')}</strong> {request.routing_note}
        </p>}
        {request.routing_rework_reason && <section className="workflow-rework-note">
          <h5>{copyText('Yêu cầu bộ phận xử lý lại')}</h5>
          <p>{request.routing_rework_reason}</p>
        </section>}
        {request.routing_result_summary && <p className="dept-routed-note">
          <strong>{copyText('Kết quả đã ghi nhận:')}</strong> {request.routing_result_summary}
        </p>}

        {canExecuteRoutedDept && ['TRIAGED', 'IN_PROGRESS', 'WAITING_INFO'].includes(request.status) && request.link_type !== 'DUPLICATE' && (
          <div className="dept-routed-form">
            {activeRoutingDept !== 'CSKH_DIRECT' && request.routing_status !== 'IN_PROGRESS' && (
              <div className="dept-routed-actions">
                <button type="button" className="button-secondary" disabled={Boolean(busy)}
                  onClick={() => performDepartmentAction('START', {}, 'Đã bắt đầu xử lý yêu cầu.')}>
                  {copyText('Bắt đầu xử lý')}
                </button>
              </div>
            )}
            <label>{copyText(activeRoutingDept === 'CSKH_DIRECT' ? 'Kết quả xử lý trực tiếp' : 'Kết quả xử lý của bộ phận')}
              <textarea rows={3} minLength={3} maxLength={2000} value={directResult} disabled={Boolean(busy)}
                placeholder={copyText('Mô tả nội dung đã giải quyết để công bố cho cư dân…')}
                onChange={event => setDirectResult(event.target.value)} />
            </label>
            <div className="dept-routed-actions">
              <button type="button" className="button-primary" disabled={Boolean(busy) || evidenceUploading || directResult.trim().length < 3}
                onClick={() => performDepartmentAction(
                  'RESOLVE',
                  { result_summary: directResult.trim() },
                  activeRoutingDept === 'CSKH_DIRECT'
                    ? 'Đã hoàn tất xử lý trực tiếp. Có thể công bố và đóng yêu cầu.'
                    : 'Đã gửi kết quả hoàn tất cho CSKH kiểm tra.',
                )}>
                {copyText(activeRoutingDept === 'CSKH_DIRECT' ? 'Hoàn tất xử lý trực tiếp' : 'Gửi kết quả hoàn tất')}
              </button>
            </div>
          </div>
        )}

        {canTriage && ['CLEANING', 'SECURITY'].includes(activeRoutingDept) && request.status === 'RESOLVED' && (
          <div className="workflow-review-actions">
            <div>
              <button type="button" className="button-secondary" disabled={Boolean(busy)}
                aria-expanded={deptReworkOpen} onClick={() => setDeptReworkOpen(value => !value)}>
                {copyText(deptReworkOpen ? 'Hủy yêu cầu xử lý lại' : 'Yêu cầu bộ phận xử lý lại')}
              </button>
            </div>
            {deptReworkOpen && <form onSubmit={async event => {
              event.preventDefault();
              if (await performDepartmentAction('REQUEST_REWORK', { reason: deptReworkReason.trim() }, 'Đã chuyển lại cho bộ phận xử lý bổ sung.')) {
                setDeptReworkOpen(false);
                setDeptReworkReason('');
              }
            }}>
              <label>{copyText('Nội dung cần bộ phận xử lý lại')}
                <textarea rows={2} minLength={3} maxLength={500} required value={deptReworkReason}
                  disabled={Boolean(busy)} onChange={event => setDeptReworkReason(event.target.value)} />
              </label>
              <button type="submit" className="button-primary" disabled={Boolean(busy) || deptReworkReason.trim().length < 3}>
                {copyText('Gửi yêu cầu xử lý lại')}
              </button>
            </form>}
          </div>
        )}
      </section> : <section ref={setSectionRef('work-orders')} tabIndex={-1} className="workflow-section workflow-orders">
        <div className="workflow-section-heading"><div><h3>{copyText("Work Orders")}</h3><p>{phrase("{0} công việc trong yêu cầu này.", workOrders.length)}</p></div></div>
        {workOrders.length === 0 && <div className="workflow-empty">{copyText("Chưa có Work Order. Khi được phân loại, yêu cầu có thể được chuyển thành công việc xử lý.")}</div>}
        {workOrders.map(workOrder => <WorkOrderCard key={workOrder.id} account={account} client={client} workOrder={workOrder}
          busy={busy} setBusy={setBusy} setError={setError} setNotice={setNotice} reload={load} commandKeys={commandKeys} />)}
        {showOrder && !recheckDraft && workOrders.length > 0 && !showExtraOrder && <button className="button-secondary" type="button"
          disabled={Boolean(busy)} onClick={() => setShowExtraOrder(true)}>{copyText('Thêm phiếu giao việc')}</button>}
      </section>}

      {((canTriage && (request.has_cleaning_evidence || activeRoutingDept === 'CLEANING'))
        || (activeRoutingDept === 'CLEANING' && roles.has('cleaning') && request.link_type !== 'DUPLICATE'
          && request.routing_assignee_id === account.accountId && ['IN_PROGRESS', 'RESOLVED'].includes(request.routing_status))) &&
        <CleaningEvidencePanel routedRequest key={request.id} client={client} disabled={Boolean(busy)}
          task={{ id: request.id, status: request.status, version: request.version, round: request.routing_started_at }}
          setUploadBusy={setEvidenceUploading} />}

      {canTriage && request.status === 'RESOLVED' && !pendingRecheck && !recheckDraft &&
        <CloseRequestForm key={`${request.id}:${request.version}`} sectionRef={setSectionRef('close')} client={client} request={request}
          workOrders={recheckOrder ? [recheckOrder] : workOrders} recheckOrder={recheckOrder}
          defaultResult={request.routing_result_summary || ''} requiresResult={Boolean(recheckOrder) || (isNonTechnical && recheck?.state === 'ACCEPTED')}
          canPublish={Boolean(request.unit_id)} busy={Boolean(busy) || evidenceUploading} onClose={requestClose} />}
      {notice && !displayedError && <p className="workflow-notice" role="status"><CheckCircle2 size={16} />{copyText(notice)}</p>}
    </>}
  </div>;
}

function CloseRequestForm({ client, request, workOrders, recheckOrder, defaultResult = '', requiresResult, canPublish, busy, onClose, sectionRef }) {
  const initialResult = (recheckOrder?.result_summary || defaultResult || '').slice(0, 2000);
  const [result, setResult] = useState(initialResult);
  const [photoId, setPhotoId] = useState('');
  const [showPhotos, setShowPhotos] = useState(false);
  const [photos, setPhotos] = useState({ items: [], loading: false, error: false });
  const selectedPhoto = photos.items.find(item => item.id === photoId);
  const waitingForPhotos = showPhotos && photos.loading;
  const orderIds = workOrders.filter(order => ['COMPLETED', 'CLOSED'].includes(order.status)).map(order => order.id).join(',');
  const cleaningResult = request.routing_department === 'CLEANING' && request.routing_status === 'RESOLVED'
    && request.has_cleaning_evidence;
  const previewCleaningPhoto = useCallback(signal => client.downloadCleaningRequestEvidence(request.id, photoId, { signal }),
    [client, request.id, photoId]);
  useEffect(() => {
    if (!showPhotos || !(orderIds || cleaningResult)) return undefined;
    const controller = new AbortController();
    setPhotos({ items: [], loading: true, error: false });
    const options = { signal: controller.signal };
    const requests = orderIds ? orderIds.split(',').map(id => client.listWorkOrderEvidence(id, options)) : [];
    if (cleaningResult) requests.push(client.listCleaningRequestEvidence(request.id, options)
      .then(list => list.can_publish ? list.items.filter(item => item.current_round) : []));
    Promise.all(requests)
      .then(results => {
        if (controller.signal.aborted) return;
        const items = results.flat().filter(item => !item.is_quarantined && ['image/png', 'image/jpeg'].includes(item.mime_type));
        setPhotos({ items, loading: false, error: false });
        setPhotoId(previous => items.some(item => item.id === previous) ? previous : '');
      }).catch(() => {
        if (controller.signal.aborted) return;
        setPhotos({ items: [], loading: false, error: true });
        setPhotoId('');
      });
    return () => controller.abort();
  }, [client, cleaningResult, orderIds, request.id, showPhotos]);
  return <form ref={sectionRef} tabIndex={-1} className="workflow-section workflow-close-request" onSubmit={event => {
    event.preventDefault();
    if (!busy && !waitingForPhotos) onClose(result.trim(), selectedPhoto?.id || '');
  }}>
    <h3>{copyText('Đóng yêu cầu')}</h3>
    {canPublish && <div className="workflow-form-grid">
      <label className="workflow-wide">{copyText(requiresResult ? 'Kết quả gửi cư dân' : 'Kết quả gửi cư dân (không bắt buộc)')}
        <textarea rows={2} minLength={requiresResult ? 3 : undefined} maxLength={2000} required={requiresResult}
          value={result} onChange={event => setResult(event.target.value)} />
      </label>
      <div className="workflow-wide">
        <DraftTranslationBar client={client} text={result}
          suggestedTargetLanguage={inferTextLanguage(`${request.title}\n${request.description}`) || 'en'}
          onReplace={setResult} onAppendBilingual={setResult} />
      </div>
      {request.copilot_enabled && defaultResult && nonTechnicalDepartments.includes(request.routing_department)
        && request.routing_status === 'RESOLVED' && <RequestCopilot client={client} requestId={request.id} version={request.version}
          disabled={busy} canInsert={!result.trim() || result === initialResult} onInsert={setResult}
          suggestedTargetLanguage={inferTextLanguage(`${request.title}\n${request.description}`) || 'en'}
          insertLabel="Chèn vào kết quả gửi cư dân" blockedMessage="Giữ nội dung bạn đã chỉnh sửa. Hãy làm trống ô kết quả để chèn bản nháp." />}
      {(orderIds || cleaningResult) && <details className="workflow-wide" onToggle={event => setShowPhotos(event.currentTarget.open)}>
        <summary>{copyText('Chọn ảnh chia sẻ với cư dân')}</summary>
        {photos.loading ? <p role="status">{copyText('Đang tải ảnh…')}</p> : photos.error
          ? <p role="alert">{copyText('Chưa tải được ảnh. Mở lại mục này để thử lại.')}</p>
          : <><label>{copyText('Ảnh kết quả')}
            <select aria-label={copyText('Ảnh kết quả')} value={photoId} onChange={event => setPhotoId(event.target.value)}>
              <option value="">{copyText('Không chia sẻ ảnh')}</option>
              {photos.items.map(item => <option key={item.id} value={item.id}>{item.original_name}</option>)}
            </select>
          </label>
          {selectedPhoto?.current_round &&
            <RequestPhoto key={photoId} autoOpen load={previewCleaningPhoto}
              label="Xem lại ảnh đã chọn" description="Ảnh đã chọn để gửi cư dân" />}
          </>}
      </details>}
      {selectedPhoto?.current_round && <p className="workflow-wide">
        {phrase('Ảnh {0} sẽ được gửi cùng kết quả.', selectedPhoto.original_name)}
      </p>}
    </div>}
    <button className="button-primary" type="submit" disabled={busy || waitingForPhotos || (requiresResult && result.trim().length < 3)}>
      {copyText(requiresResult ? 'Công bố kết quả và đóng yêu cầu' : 'Đóng yêu cầu')}
    </button>
  </form>;
}

function WorkOrderAssignment({ client, workOrder, busy, onAssign, needsReload, requireChoice, reloadOrder }) {
  const [state, setState] = useState({ loading: true, people: [], error: null });
  const [revision, setRevision] = useState(0);
  const [choice, setChoice] = useState(requireChoice ? '' : workOrder.assigned_to_id || '');
  const assigneePicker = useRef(null);

  useEffect(() => {
    if (needsReload) return undefined;
    const controller = new AbortController();
    client.listWorkOrderAssignees(workOrder.id, { signal: controller.signal, includeEligibility: true })
      .then(people => {
        if (!controller.signal.aborted) setState({ loading: false, people, error: null });
      }).catch(error => {
        if (!controller.signal.aborted) setState({ loading: false, people: [], error });
      });
    return () => controller.abort();
  }, [client, needsReload, revision, workOrder.id]);

  const refresh = () => {
    setState({ loading: true, people: [], error: null });
    setRevision(value => value + 1);
  };
  const available = state.people.filter(person => person.eligible);
  const unavailable = state.people.filter(person => !person.eligible);
  const recommended = available.filter(person => person.recommendation)
    .sort((left, right) => left.recommendation.rank - right.recommendation.rank);
  const selected = available.find(person => person.id === choice)
    || (!requireChoice && available.length === 1 ? available[0] : null);
  const localTime = stamp => new Intl.DateTimeFormat(messageLocale(), {
    timeZone: 'Asia/Ho_Chi_Minh', dateStyle: 'short', timeStyle: 'short',
  }).format(new Date(stamp));
  const skill = workOrder.assignment_skill_requirement;

  if (needsReload) return <section className="workflow-assignment" aria-label={copyText('Điều kiện phân công')}>
    <p role="status">{copyText(busy ? 'Đang tải lại phiếu kỹ thuật…' : 'Cần tải lại phiếu trước khi phân công.')}</p>
    <button type="button" className="button-secondary" disabled={Boolean(busy)} onClick={reloadOrder}>
      {copyText('Thử tải lại phiếu')}
    </button>
  </section>;

  return <section className="workflow-assignment" aria-label={copyText('Điều kiện phân công')}>
    <div className="workflow-assignment-heading">
      <h5>{copyText('Kỹ thuật viên trong tòa nhà')}</h5>
      <button type="button" className="button-text" disabled={Boolean(busy) || state.loading}
        onClick={refresh}>{copyText('Cập nhật danh sách')}</button>
    </div>
    {(workOrder.service_request_id || workOrder.maintenance_occurrence_id) && <p>{skill?.code
      ? phrase('Chuyên môn bắt buộc: {0} ({1})', skill.name, skill.code)
      : copyText('Chưa cấu hình chuyên môn')}</p>}
    {state.loading ? <p role="status">{copyText('Đang kiểm tra ca và năng lực…')}</p>
      : state.error ? <p role="alert">{copyText(textError(state.error))}</p>
        : <>
          <p role="status">{available.length > 0 ? phrase('{0} kỹ thuật viên đủ điều kiện', available.length)
            : copyText(state.people.length ? 'Chưa có kỹ thuật viên đủ điều kiện lúc này.'
              : 'Tòa nhà này chưa có kỹ thuật viên được cấp quyền.')}</p>
          {recommended.length > 0 && <div className="workflow-assignment-recommendations">
            <h6>{copyText('Gợi ý phân công')}</h6>
            <ol>{recommended.map(person => <li key={person.id}>
              <div>
                <strong>{person.full_name}</strong>
                <p>{[
                  phrase('Đang phụ trách {0} lệnh', person.recommendation.active_orders),
                  person.recommendation.pending_offers > 0 && phrase('{0} lệnh chờ nhận', person.recommendation.pending_offers),
                  phrase('Ca làm việc đến {0}', localTime(person.shift_ends_at)),
                ].filter(Boolean).join(' · ')}</p>
                {person.recommendation.score != null && <p>{[
                  phrase('Điểm phù hợp {0}/100', person.recommendation.score),
                  person.recommendation.breakdown?.skill === 100 && copyText('Đủ chuyên môn theo phiếu'),
                  person.recommendation.history_samples > 0 &&
                    phrase('{0} phiếu cùng nhóm trong 90 ngày', person.recommendation.history_samples),
                  person.recommendation.same_area && copyText('Có công việc cùng tầng hoặc khu vực'),
                  person.recommendation.urgent_orders > 0 &&
                    phrase('{0} phiếu khẩn cấp đang phụ trách', person.recommendation.urgent_orders),
                ].filter(Boolean).join(' · ')}</p>}
              </div>
              <button type="button" className="button-secondary" disabled={Boolean(busy)}
                aria-label={phrase('Chọn {0} để phân công', person.full_name)} onClick={() => {
                  setChoice(person.id);
                  assigneePicker.current?.focus();
                }}>{copyText('Chọn')}</button>
            </li>)}</ol>
          </div>}
          {available.length > 0 && <div className="workflow-action-row">
            <label>{copyText('Giao cho kỹ thuật viên')}
              <select ref={assigneePicker} value={selected?.id || ''} disabled={Boolean(busy)} onChange={event => setChoice(event.target.value)}>
                <option value="" disabled>{copyText('Chọn kỹ thuật viên')}</option>
                {available.map(person => <option value={person.id} key={person.id}>{person.full_name}</option>)}
              </select>
            </label>
            <button type="button" className={workOrder.assignment_pending ? 'button-secondary' : 'button-primary'}
              disabled={Boolean(busy) || !selected} onClick={async () => {
                if ((await onAssign(selected.id, recommended[0]?.dispatch_preview)) === false) refresh();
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
  const [assignmentConflict, setAssignmentConflict] = useState(null);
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

  const perform = async (name, callback, message, onFailure) => {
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
      if (onFailure) return await onFailure(caught);
      setError(caught);
      return false;
    } finally {
      setBusy('');
    }
  };

  const reloadAssignmentOrder = async () => {
    setBusy('reload-assignment');
    setError(null);
    try {
      await reload();
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy('');
    }
  };

  const skillRuleVersion = workOrder.assignment_skill_requirement?.version ?? 0;
  const handleAssignmentError = async caught => {
    if (caught?.code !== 'ERR-CONFLICT') {
      setError(caught);
      return false;
    }
    setAssignmentConflict({ id: workOrder.id, version: workOrder.version, skillRuleVersion,
      skillSource: workOrder.assignment_skill_source });
    await reloadAssignmentOrder();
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

  const uploadEvidenceFile = async file => {
    if (!file) return;
    const action = `evidence:${workOrder.id}:${file.name}:${file.size}:${file.lastModified}`;
    const completed = await perform(action, () => client.uploadWorkOrderEvidence(workOrder.id, file, {
      idempotencyKey: commandKeys.current.get(action) || (commandKeys.current.set(action, commandKey()), commandKeys.current.get(action)),
    }), 'Đã tải bằng chứng lên.');
    if (completed && fileRef.current) fileRef.current.value = '';
  };

  const uploadEvidence = event => uploadEvidenceFile(event.target.files?.[0]);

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
  const deferredUntil = workOrder.maintenance_deferred_until;
  const assignmentStatus = deferredUntil ? 'Đang hoãn bảo trì'
    : workOrder.assignment_needs_redispatch ? 'Cần phân công lại'
      : assignmentPending ? 'Chờ kỹ thuật viên nhận việc' : STATUS_LABELS[status];
  const hadAssignmentConflict = assignmentConflict?.id === workOrder.id;
  const needsAssignmentReload = hadAssignmentConflict && workOrder.version <= assignmentConflict.version
    && skillRuleVersion <= assignmentConflict.skillRuleVersion
    && workOrder.assignment_skill_source === assignmentConflict.skillSource;
  const reloadedAfterConflict = hadAssignmentConflict && !needsAssignmentReload;
  const unfinished = workOrder.checklist.filter(item => item.is_required && !item.is_completed).length;
  const needsPhoto = !workOrder.maintenance_occurrence_id && workOrder.evidence_count === 0;
  const assign = isLead && !deferredUntil && ['DRAFT', 'ASSIGNED'].includes(status) && <WorkOrderAssignment
    key={`${workOrder.id}:${workOrder.version}:${skillRuleVersion}:${workOrder.assignment_skill_source}`}
    client={client} workOrder={workOrder} busy={busy}
    needsReload={needsAssignmentReload} requireChoice={reloadedAfterConflict} reloadOrder={reloadAssignmentOrder}
    onAssign={(id, dispatchPreview) => {
      setAssignmentConflict(null);
      return perform('assign', () => client.assignWorkOrder(workOrder.id, {
        assignee_id: id, expected_version: workOrder.version,
        expected_skill_rule_version: workOrder.service_request_id || workOrder.maintenance_occurrence_id
          ? skillRuleVersion : undefined,
        expected_skill_source: workOrder.maintenance_occurrence_id ? workOrder.assignment_skill_source : undefined,
        dispatch_preview: dispatchPreview,
      }), 'Đã giao phiếu. Kỹ thuật viên có thể nhận việc từ Thông báo.', handleAssignmentError);
    }} />;
  return <article className="workflow-order-card">
    <div className="workflow-order-header"><div><span className={`workflow-status workflow-status-${assignmentPending ? 'waiting_acceptance' : status.toLowerCase()}`}>
      {copyText(assignmentStatus) || codeLabel(status)}</span>
      <h4>{workOrder.code} · {workOrder.title}</h4><p>{workOrder.description}</p></div><span className="workflow-order-version">v{workOrder.version}</span></div>
    {deferredUntil && <p role="status">{phrase('Hoãn đến {0}', new Intl.DateTimeFormat(messageLocale(), {
      timeZone: 'Asia/Ho_Chi_Minh', dateStyle: 'short', timeStyle: 'short',
    }).format(new Date(deferredUntil)))}</p>}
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
    {reloadedAfterConflict && <p role="status">{copyText('Phiếu đã được tải lại. Vui lòng kiểm tra trạng thái mới.')}</p>}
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
        {evidence.map(item => <div className="workflow-list-row" key={item.id}><span>{copyText(({ BEFORE: 'Trước xử lý', AFTER: 'Sau xử lý' })[item.evidence_stage] || 'Ảnh bổ sung')} · {item.original_name}</span>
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
        {canPerform && status === 'IN_PROGRESS' && <div className="field-upload-controls">
          <label className="workflow-file-button"><Upload size={15} />{copyText("Tải ảnh")}<input ref={fileRef} type="file" accept="image/png,image/jpeg" onChange={uploadEvidence} disabled={Boolean(busy)} /></label>
          <CameraCaptureButton accept="image/png,image/jpeg" disabled={Boolean(busy)} onCapture={uploadEvidenceFile} />
        </div>}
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
