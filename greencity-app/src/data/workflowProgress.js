import { messageLocale } from '../preferences/messages.js';
import { ROUTING_DEPARTMENT_LABELS } from './serviceRequestView.js';

export const WORKFLOW_STEP_TEMPLATES = [
  {
    index: 0,
    key: 'resident_submit',
    iconKey: 'resident',
    name: 'Cư dân',
    subtitle: 'Gửi yêu cầu',
    role: 'Cư dân / Người phản ánh',
  },
  {
    index: 1,
    key: 'cskh_triage',
    iconKey: 'cskh',
    name: 'Chăm sóc khách hàng',
    subtitle: 'Tiếp nhận & lập phiếu',
    role: 'Chuyên viên CSKH',
  },
  {
    index: 2,
    key: 'tech_lead_dispatch',
    iconKey: 'technical_lead',
    name: 'Trưởng BP Kỹ thuật',
    subtitle: 'Phân công & giám sát',
    role: 'Trưởng bộ phận Kỹ thuật',
  },
  {
    index: 3,
    key: 'technician_execute',
    iconKey: 'technician',
    name: 'NV Kỹ thuật xử lý',
    subtitle: 'Thực hiện & khắc phục',
    role: 'Kỹ thuật viên hiện trường',
  },
  {
    index: 4,
    key: 'acceptance_close',
    iconKey: 'complete',
    name: 'Nghiệm thu & Hoàn tất',
    subtitle: 'Kiểm tra & công bố',
    role: 'Trưởng KT / CSKH & Cư dân',
  },
];

const CSKH_DIRECT_TEMPLATES = [
  {
    index: 0,
    key: 'resident_submit',
    iconKey: 'resident',
    name: 'Cư dân',
    subtitle: 'Gửi yêu cầu',
    role: 'Cư dân / Người phản ánh',
  },
  {
    index: 1,
    key: 'cskh_direct_handle',
    iconKey: 'cskh',
    name: 'Chăm sóc khách hàng',
    subtitle: 'Tiếp nhận & xử lý trực tiếp',
    role: 'Chuyên viên CSKH',
  },
  {
    index: 2,
    key: 'cskh_direct_close',
    iconKey: 'complete',
    name: 'Công bố & Hoàn tất',
    subtitle: 'Gửi kết quả & đóng phiếu',
    role: 'CSKH & Cư dân',
  },
];

const DEPARTMENT_TEMPLATES = {
  CLEANING: [
    {
      index: 0,
      key: 'resident_submit',
      iconKey: 'resident',
      name: 'Cư dân',
      subtitle: 'Gửi yêu cầu',
      role: 'Cư dân / Người phản ánh',
    },
    {
      index: 1,
      key: 'cskh_route_cleaning',
      iconKey: 'cskh',
      name: 'Chăm sóc khách hàng',
      subtitle: 'Tiếp nhận & chuyển Vệ sinh',
      role: 'Chuyên viên CSKH',
    },
    {
      index: 2,
      key: 'cleaning_execute',
      iconKey: 'cleaning',
      name: 'Bộ phận Vệ sinh',
      subtitle: 'Thực hiện & báo kết quả',
      role: 'Nhân viên vệ sinh môi trường',
    },
    {
      index: 3,
      key: 'cleaning_close',
      iconKey: 'complete',
      name: 'Kiểm tra & Hoàn tất',
      subtitle: 'CSKH công bố & đóng phiếu',
      role: 'CSKH & Cư dân',
    },
  ],
  SECURITY: [
    {
      index: 0,
      key: 'resident_submit',
      iconKey: 'resident',
      name: 'Cư dân',
      subtitle: 'Gửi yêu cầu',
      role: 'Cư dân / Người phản ánh',
    },
    {
      index: 1,
      key: 'cskh_route_security',
      iconKey: 'cskh',
      name: 'Chăm sóc khách hàng',
      subtitle: 'Tiếp nhận & chuyển An ninh',
      role: 'Chuyên viên CSKH',
    },
    {
      index: 2,
      key: 'security_execute',
      iconKey: 'security',
      name: 'Bộ phận An ninh',
      subtitle: 'Kiểm tra & báo kết quả',
      role: 'Nhân viên an ninh trực ca',
    },
    {
      index: 3,
      key: 'security_close',
      iconKey: 'complete',
      name: 'Kiểm tra & Hoàn tất',
      subtitle: 'CSKH công bố & đóng phiếu',
      role: 'CSKH & Cư dân',
    },
  ],
};

const ACTIVE_REQUEST_STATUSES = new Set(['NEW', 'TRIAGED', 'IN_PROGRESS', 'WAITING_INFO']);

const WORK_ORDER_PRIORITY = {
  ON_HOLD: 0,
  IN_PROGRESS: 1,
  ASSIGNED: 2,
  DRAFT: 3,
  WAITING_ACCEPTANCE: 4,
  COMPLETED: 5,
  CLOSED: 6,
  CANCELLED: 7,
};

export function formatWorkflowTimestamp(value) {
  if (!value) return null;
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return null;
  return new Intl.DateTimeFormat(messageLocale(), {
    dateStyle: 'short',
    timeStyle: 'short',
    timeZone: 'Asia/Ho_Chi_Minh',
  }).format(date);
}

export function formatDurationLabel(ms) {
  if (!Number.isFinite(ms) || ms < 0) return '';
  const totalMinutes = Math.floor(ms / 60000);
  if (totalMinutes < 1) return 'dưới 1 phút';
  if (totalMinutes < 60) return `${totalMinutes} phút`;
  const totalHours = Math.floor(totalMinutes / 60);
  const remainMinutes = totalMinutes % 60;
  if (totalHours < 24) {
    return remainMinutes > 0 ? `${totalHours} giờ ${remainMinutes} phút` : `${totalHours} giờ`;
  }
  const days = Math.floor(totalHours / 24);
  const remainHours = totalHours % 24;
  return remainHours > 0 ? `${days} ngày ${remainHours} giờ` : `${days} ngày`;
}

export function pickPrimaryWorkOrder(workOrders = []) {
  if (!Array.isArray(workOrders) || workOrders.length === 0) return null;
  const rankOf = order => {
    if (order.status === 'IN_PROGRESS' && order.rework_reason) return -2;
    if (order.assignment_needs_redispatch || order.maintenance_deferred_until) return -1;
    return WORK_ORDER_PRIORITY[order.status] ?? 9;
  };
  return [...workOrders].sort((left, right) => {
    const rankDiff = rankOf(left) - rankOf(right);
    if (rankDiff !== 0) return rankDiff;
    const rightTime = Date.parse(right.updated_at || right.created_at || '') || 0;
    const leftTime = Date.parse(left.updated_at || left.created_at || '') || 0;
    if (rightTime !== leftTime) return rightTime - leftTime;
    return (right.version || 0) - (left.version || 0);
  })[0];
}

function findLatestEvent(events, types) {
  if (!Array.isArray(events) || !events.length) return null;
  const set = new Set(types);
  return events.find(event => set.has(event.event_type)) || null;
}

function buildSynthesizedLogs(request, primaryOrder) {
  const entries = [];
  const push = (at, summary, actor, reason) => {
    const time = formatWorkflowTimestamp(at);
    if (!time) return;
    entries.push({
      id: `${at}:${summary}`,
      time,
      actor: actor || null,
      summary,
      reason: reason || null,
      atMs: Date.parse(at) || 0,
    });
  };
  push(request.created_at || request.sla_started_at, 'Khởi tạo yêu cầu dịch vụ', request.created_by_name);
  if (request.status !== 'NEW') {
    push(request.sla_started_at, 'Tiếp nhận và phân loại yêu cầu', request.owner_name);
  }
  if (request.routing_started_at) {
    push(request.routing_started_at, 'Bộ phận phụ trách bắt đầu xử lý', request.routing_assignee_name);
  }
  if (request.routing_resolved_at) {
    const label = request.routing_department === 'CSKH_DIRECT'
      ? 'CSKH hoàn tất xử lý trực tiếp'
      : 'Bộ phận phụ trách gửi kết quả xử lý';
    push(request.routing_resolved_at, label, request.routing_resolved_by_name || request.routing_assignee_name);
  }
  if (primaryOrder) {
    push(primaryOrder.created_at, `Lập phiếu công việc ${primaryOrder.code}`, null);
    if (primaryOrder.rework_reason) {
      push(primaryOrder.updated_at, `Yêu cầu làm lại phiếu ${primaryOrder.code}`, null, primaryOrder.rework_reason);
    }
    if (primaryOrder.completed_at) {
      push(primaryOrder.completed_at, `Nghiệm thu phiếu ${primaryOrder.code}`, primaryOrder.accepted_by_name);
    }
  }
  if (request.resolved_at && !request.routing_resolved_at) {
    push(request.resolved_at, 'Yêu cầu đã giải quyết, chờ công bố & đóng', request.owner_name);
  }
  if (request.closed_at) {
    push(request.closed_at, 'Đóng yêu cầu dịch vụ', request.owner_name);
  }
  return entries.sort((a, b) => b.atMs - a.atMs);
}

function buildCskhDirectModel(context) {
  const {
    request, events, status, isSlaOverdue, slaPaused, overdueDurationLabel,
    hasPendingRecheck, hasComplaint, complaintText, complaintSignal, recheck,
    nowMs, locationText, createdTime, slaSummary, task,
  } = context;
  const templates = CSKH_DIRECT_TEMPLATES;
  const triageEvent = findLatestEvent(events, ['ServiceRequestTriaged']);
  const resolveEvent = findLatestEvent(events, ['ServiceRequestDirectResolved']);
  const closeEvent = findLatestEvent(events, ['ServiceRequestClosed']);

  let currentStep = 1;
  let isCompleted = false;
  let isCancelled = false;
  let isStuck = false;
  let stuckReason = '';
  let stuckDuration = '';

  if (status === 'CANCELLED') {
    isCancelled = true;
    currentStep = 1;
  } else if (status === 'CLOSED') {
    if (hasPendingRecheck) {
      currentStep = 2;
      isStuck = true;
      stuckReason = recheck?.message
        ? `Cư dân đề nghị xem lại kết quả: ${recheck.message}`
        : 'Cư dân gửi đề nghị xem lại kết quả sau khi đóng yêu cầu.';
      stuckDuration = 'Chờ xem lại';
    } else if (hasComplaint) {
      currentStep = 2;
      isStuck = true;
      stuckReason = complaintText;
      stuckDuration = complaintSignal?.since
        ? `Mở ${formatDurationLabel(Math.max(0, nowMs - Date.parse(complaintSignal.since)))}`
        : 'Cần xử lý';
    } else {
      currentStep = 2;
      isCompleted = true;
    }
  } else if (status === 'RESOLVED') {
    currentStep = 2;
    if (hasPendingRecheck) {
      isStuck = true;
      stuckReason = recheck?.message ? `Cư dân đề nghị xem lại: ${recheck.message}` : 'Cư dân đề nghị xem lại kết quả.';
      stuckDuration = 'Chờ xem lại';
    } else if (hasComplaint) {
      isStuck = true;
      stuckReason = complaintText;
      stuckDuration = 'Có khiếu nại';
    } else if (isSlaOverdue) {
      isStuck = true;
      stuckReason = 'CSKH đã hoàn tất xử lý nhưng chưa công bố kết quả và đóng yêu cầu, đã quá hạn xử lý.';
      stuckDuration = overdueDurationLabel;
    }
  } else if (status === 'WAITING_INFO') {
    currentStep = 1;
    isStuck = true;
    stuckReason = isSlaOverdue
      ? 'Đang chờ cư dân bổ sung thông tin và đã quá hạn xử lý.'
      : 'Đang tạm dừng chờ cư dân cung cấp thêm thông tin để CSKH xử lý trực tiếp.';
    stuckDuration = isSlaOverdue ? overdueDurationLabel : (slaPaused ? 'Tạm dừng tính hạn' : 'Chờ bổ sung');
  } else {
    currentStep = 1;
    if (isSlaOverdue) {
      isStuck = true;
      stuckReason = 'Yêu cầu xử lý trực tiếp bởi CSKH đã quá hạn xử lý.';
      stuckDuration = overdueDurationLabel;
    } else if (hasComplaint) {
      isStuck = true;
      stuckReason = complaintText;
      stuckDuration = 'Có khiếu nại';
    }
  }

  const stepStatusAt = idx => {
    if (isCancelled) return idx === 0 ? 'completed' : idx === currentStep ? 'cancelled' : 'pending';
    if (isCompleted) return 'completed';
    if (idx < currentStep) return 'completed';
    if (idx === currentStep) return isStuck ? 'stuck' : 'active';
    return 'pending';
  };

  const resolveTime = formatWorkflowTimestamp(request.routing_resolved_at || resolveEvent?.created_at || request.resolved_at);
  const closeTime = formatWorkflowTimestamp(request.closed_at || closeEvent?.created_at);
  const stepsMeta = [
    {
      assignee: request.created_by_name || (request.unit_number ? `Cư dân căn ${request.unit_number}` : 'Cư dân phản ánh'),
      time: createdTime,
      note: request.description || 'Cư dân đã gửi yêu cầu dịch vụ lên hệ thống GreenCity.',
    },
    {
      assignee: request.owner_name || triageEvent?.actor_name || 'Bộ phận CSKH',
      time: stepStatusAt(1) === 'stuck'
        ? (stuckDuration || 'Cần xử lý ngay')
        : stepStatusAt(1) === 'completed'
          ? (resolveTime || 'Đã xử lý trực tiếp')
          : 'CSKH đang xử lý trực tiếp',
      note: request.routing_result_summary
        || request.routing_note
        || 'Yêu cầu thuộc nhóm hành chính / giải đáp — CSKH xử lý trực tiếp, không cần qua bộ phận kỹ thuật.',
    },
    {
      assignee: closeEvent?.actor_name || request.owner_name || 'CSKH & Cư dân',
      time: stepStatusAt(2) === 'stuck'
        ? (stuckDuration || 'Cần xử lý')
        : isCompleted
          ? (closeTime || 'Đã hoàn tất')
          : stepStatusAt(2) === 'active'
            ? 'Chờ công bố & đóng'
            : 'Chưa tới lượt',
      note: isCompleted
        ? `Yêu cầu đã được CSKH công bố kết quả và đóng hoàn tất${request.csat_score ? ` (Đánh giá cư dân: ${request.csat_score}/5)` : ''}.`
        : status === 'RESOLVED'
          ? 'Đã có kết quả xử lý trực tiếp, sẵn sàng công bố cho cư dân và đóng yêu cầu.'
          : 'Chờ CSKH hoàn tất nội dung xử lý để công bố kết quả cho cư dân.',
    },
  ];

  const steps = templates.map((template, idx) => ({ ...template, status: stepStatusAt(idx), ...stepsMeta[idx] }));
  const completedCount = isCompleted ? steps.length : steps.filter(step => step.status === 'completed').length;
  const logs = events.length > 0
    ? events.map(event => ({
      id: event.id,
      time: formatWorkflowTimestamp(event.created_at) || '—',
      actor: event.actor_name || null,
      summary: event.summary,
      reason: event.reason || null,
    }))
    : buildSynthesizedLogs(request, null);

  return {
    requestId: request.id,
    code: request.code,
    title: request.title,
    location: locationText,
    priority: request.priority,
    status,
    categoryName: request.category_name || null,
    routingDepartment: 'CSKH_DIRECT',
    routingDepartmentLabel: ROUTING_DEPARTMENT_LABELS.CSKH_DIRECT,
    createdAt: createdTime,
    slaDeadline: formatWorkflowTimestamp(request.sla_deadline) || task?.deadline || 'Không xác định',
    slaPaused,
    isSlaOverdue,
    slaSummary,
    currentStep,
    totalSteps: steps.length,
    completedCount,
    isCompleted,
    isCancelled,
    isStuck,
    stuckReason,
    stuckDuration,
    alertTone: isCancelled ? 'cancelled' : isCompleted ? 'completed' : isStuck ? 'stuck' : 'active',
    primaryOrder: null,
    workOrderCount: 0,
    steps,
    logs,
  };
}

function buildDepartmentRoutedModel(dept, context) {
  const {
    request, events, status, isSlaOverdue, slaPaused, overdueDurationLabel,
    hasPendingRecheck, hasComplaint, complaintText, complaintSignal, recheck,
    nowMs, locationText, createdTime, slaSummary, task,
  } = context;
  const templates = DEPARTMENT_TEMPLATES[dept];
  const deptLabel = dept === 'CLEANING' ? 'Bộ phận Vệ sinh' : 'Bộ phận An ninh';
  const triageEvent = findLatestEvent(events, ['ServiceRequestTriaged']);
  const startEvent = findLatestEvent(events, ['ServiceRequestDepartmentStarted']);
  const resolveEvent = findLatestEvent(events, ['ServiceRequestDepartmentResolved']);
  const closeEvent = findLatestEvent(events, ['ServiceRequestClosed']);
  const routingStatus = request.routing_status || 'ROUTED';
  const reworkReason = request.routing_rework_reason || null;

  let currentStep = 2;
  let isCompleted = false;
  let isCancelled = false;
  let isStuck = false;
  let stuckReason = '';
  let stuckDuration = '';

  if (status === 'CANCELLED') {
    isCancelled = true;
    currentStep = 2;
  } else if (status === 'CLOSED') {
    if (hasPendingRecheck) {
      currentStep = 3;
      isStuck = true;
      stuckReason = recheck?.message
        ? `Cư dân đề nghị xem lại kết quả: ${recheck.message}`
        : 'Cư dân gửi đề nghị xem lại kết quả sau khi đóng yêu cầu.';
      stuckDuration = 'Chờ xem lại';
    } else if (hasComplaint) {
      currentStep = 3;
      isStuck = true;
      stuckReason = complaintText;
      stuckDuration = complaintSignal?.since
        ? `Mở ${formatDurationLabel(Math.max(0, nowMs - Date.parse(complaintSignal.since)))}`
        : 'Cần xử lý';
    } else {
      currentStep = 3;
      isCompleted = true;
    }
  } else if (status === 'RESOLVED') {
    currentStep = 3;
    if (hasPendingRecheck) {
      isStuck = true;
      stuckReason = recheck?.message ? `Cư dân đề nghị xem lại: ${recheck.message}` : 'Cư dân đề nghị xem lại kết quả.';
      stuckDuration = 'Chờ xem lại';
    } else if (hasComplaint) {
      isStuck = true;
      stuckReason = complaintText;
      stuckDuration = 'Có khiếu nại';
    } else if (isSlaOverdue) {
      isStuck = true;
      stuckReason = `${deptLabel} đã gửi kết quả nhưng CSKH chưa đóng yêu cầu, đã quá hạn xử lý.`;
      stuckDuration = overdueDurationLabel;
    }
  } else if (status === 'WAITING_INFO') {
    currentStep = 1;
    isStuck = true;
    stuckReason = isSlaOverdue
      ? 'Đang chờ cư dân bổ sung thông tin và đã quá hạn xử lý.'
      : 'Đang tạm dừng chờ cư dân bổ sung thông tin.';
    stuckDuration = isSlaOverdue ? overdueDurationLabel : (slaPaused ? 'Tạm dừng tính hạn' : 'Chờ bổ sung');
  } else {
    currentStep = 2;
    if (routingStatus === 'REWORK' || reworkReason) {
      isStuck = true;
      stuckReason = reworkReason
        ? `CSKH yêu cầu ${deptLabel} xử lý lại: ${reworkReason}`
        : `CSKH yêu cầu ${deptLabel} kiểm tra và xử lý lại.`;
      stuckDuration = isSlaOverdue ? overdueDurationLabel : 'Cần xử lý lại';
    } else if (isSlaOverdue) {
      isStuck = true;
      stuckReason = `${deptLabel} đang xử lý yêu cầu nhưng đã quá hạn xử lý.`;
      stuckDuration = overdueDurationLabel;
    } else if (hasComplaint) {
      isStuck = true;
      stuckReason = complaintText;
      stuckDuration = 'Có khiếu nại';
    }
  }

  const stepStatusAt = idx => {
    if (isCancelled) return idx < currentStep ? 'completed' : idx === currentStep ? 'cancelled' : 'pending';
    if (isCompleted) return 'completed';
    if (idx < currentStep) return 'completed';
    if (idx === currentStep) return isStuck ? 'stuck' : 'active';
    return 'pending';
  };

  const triageTime = formatWorkflowTimestamp(triageEvent?.created_at);
  const deptTime = formatWorkflowTimestamp(
    request.routing_resolved_at || resolveEvent?.created_at || request.routing_started_at || startEvent?.created_at,
  );
  const closeTime = formatWorkflowTimestamp(request.closed_at || closeEvent?.created_at);

  const stepsMeta = [
    {
      assignee: request.created_by_name || (request.unit_number ? `Cư dân căn ${request.unit_number}` : 'Cư dân phản ánh'),
      time: createdTime,
      note: request.description || 'Cư dân đã gửi yêu cầu dịch vụ lên hệ thống GreenCity.',
    },
    {
      assignee: request.owner_name || triageEvent?.actor_name || 'Bộ phận CSKH',
      time: stepStatusAt(1) === 'stuck'
        ? (stuckDuration || 'Cần xử lý')
        : (triageTime || `Đã chuyển ${deptLabel}`),
      note: request.routing_note
        ? `Đã phân loại và chuyển ${deptLabel}: ${request.routing_note}`
        : `CSKH đã phân loại (ưu tiên ${request.priority}) và chuyển thẳng sang ${deptLabel}.`,
    },
    {
      assignee: request.routing_resolved_by_name || request.routing_assignee_name || deptLabel,
      time: stepStatusAt(2) === 'stuck'
        ? (stuckDuration || 'Cần xử lý ngay')
        : stepStatusAt(2) === 'completed'
          ? (deptTime || 'Đã gửi kết quả')
          : routingStatus === 'IN_PROGRESS'
            ? (deptTime ? `Đang xử lý (${deptTime})` : 'Đang xử lý hiện trường')
            : `Chờ ${deptLabel} tiếp nhận`,
      note: reworkReason
        ? `Cần làm lại theo yêu cầu CSKH: ${reworkReason}`
        : request.routing_result_summary
          || request.routing_note
          || `Yêu cầu đang được chuyển giao cho ${deptLabel} trong phạm vi tòa nhà thực hiện.`,
    },
    {
      assignee: closeEvent?.actor_name || request.owner_name || 'CSKH & Cư dân',
      time: stepStatusAt(3) === 'stuck'
        ? (stuckDuration || 'Cần xử lý')
        : isCompleted
          ? (closeTime || 'Đã hoàn tất')
          : stepStatusAt(3) === 'active'
            ? 'Chờ CSKH kiểm tra & đóng'
            : 'Chưa tới lượt',
      note: isCompleted
        ? `Yêu cầu đã được CSKH kiểm tra kết quả từ ${deptLabel}, công bố cho cư dân và đóng hoàn tất.`
        : status === 'RESOLVED'
          ? `${deptLabel} đã báo hoàn tất; chờ CSKH đối chiếu, công bố kết quả cho cư dân hoặc yêu cầu xử lý lại.`
          : `Chờ ${deptLabel} gửi kết quả để CSKH kiểm tra và đóng yêu cầu.`,
    },
  ];

  const steps = templates.map((template, idx) => ({ ...template, status: stepStatusAt(idx), ...stepsMeta[idx] }));
  const completedCount = isCompleted ? steps.length : steps.filter(step => step.status === 'completed').length;
  const logs = events.length > 0
    ? events.map(event => ({
      id: event.id,
      time: formatWorkflowTimestamp(event.created_at) || '—',
      actor: event.actor_name || null,
      summary: event.summary,
      reason: event.reason || null,
    }))
    : buildSynthesizedLogs(request, null);

  return {
    requestId: request.id,
    code: request.code,
    title: request.title,
    location: locationText,
    priority: request.priority,
    status,
    categoryName: request.category_name || null,
    routingDepartment: dept,
    routingDepartmentLabel: ROUTING_DEPARTMENT_LABELS[dept],
    createdAt: createdTime,
    slaDeadline: formatWorkflowTimestamp(request.sla_deadline) || task?.deadline || 'Không xác định',
    slaPaused,
    isSlaOverdue,
    slaSummary,
    currentStep,
    totalSteps: steps.length,
    completedCount,
    isCompleted,
    isCancelled,
    isStuck,
    stuckReason,
    stuckDuration,
    alertTone: isCancelled ? 'cancelled' : isCompleted ? 'completed' : isStuck ? 'stuck' : 'active',
    primaryOrder: null,
    workOrderCount: 0,
    steps,
    logs,
  };
}

export function buildWorkflowModel({ request, workOrders = [], task = null, now = new Date() }) {
  if (!request) return null;
  const nowMs = now instanceof Date ? now.getTime() : Number(now) || Date.now();
  const status = request.status || 'NEW';
  const slaDeadlineMs = Date.parse(request.sla_deadline || '');
  const slaPaused = Boolean(request.sla_paused);
  const isActiveRequest = ACTIVE_REQUEST_STATUSES.has(status);
  const isSlaOverdue = isActiveRequest
    && !slaPaused
    && (Boolean(request.sla_breached_at) || (Number.isFinite(slaDeadlineMs) && slaDeadlineMs < nowMs));
  const overdueMs = isSlaOverdue && Number.isFinite(slaDeadlineMs) ? Math.max(0, nowMs - slaDeadlineMs) : 0;
  const remainingMs = isActiveRequest && !isSlaOverdue && !slaPaused && Number.isFinite(slaDeadlineMs)
    ? Math.max(0, slaDeadlineMs - nowMs)
    : 0;

  const events = Array.isArray(request.workflow_events) ? request.workflow_events : [];
  const recheck = request.resident_recheck || null;
  const hasPendingRecheck = recheck?.state === 'PENDING';
  const hasRedispatchRecheck = recheck?.state === 'REDISPATCH'
    || (recheck?.state === 'ACCEPTED' && !recheck?.work_order_id);
  const attentionSignals = Array.isArray(request.attention_signals) ? request.attention_signals : [];
  const complaintSignal = attentionSignals.find(signal => signal.code === 'COMPLAINT_OPEN') || null;
  const hasComplaint = Boolean(request.complaint_open) || Boolean(complaintSignal);
  const complaintText = complaintSignal?.reason
    ? `Khiếu nại đang mở: ${complaintSignal.reason}`
    : 'Có khiếu nại từ cư dân đang chờ xử lý.';
  const overdueDurationLabel = overdueMs > 0 ? `Trễ ${formatDurationLabel(overdueMs)}` : 'Đã quá hạn xử lý';

  const locationText = request.building_name
    ? [request.building_name, request.unit_number ? `Căn ${request.unit_number}` : 'Khu vực chung'].join(' · ')
    : (request.request_location || task?.location || 'Trong phạm vi khu đô thị');
  const createdTime = formatWorkflowTimestamp(request.created_at || request.sla_started_at) || task?.createdAt || 'Đã ghi nhận';
  const slaSummary = status === 'CLOSED' && !hasPendingRecheck && !hasComplaint
    ? 'Hoàn tất đúng quy trình'
    : status === 'CANCELLED'
      ? 'Yêu cầu đã hủy'
      : slaPaused
        ? 'Đang tạm dừng tính hạn'
        : isSlaOverdue
          ? `Quá hạn xử lý ${overdueMs > 0 ? formatDurationLabel(overdueMs) : ''}`.trim()
          : remainingMs > 0
            ? `Còn ${formatDurationLabel(remainingMs)} đến hạn xử lý`
            : 'Còn trong hạn xử lý';

  const routingDept = request.routing_department || task?.routingDepartment || null;
  const sharedContext = {
    request, events, status, isSlaOverdue, slaPaused, overdueDurationLabel,
    hasPendingRecheck, hasComplaint, complaintText, complaintSignal, recheck,
    nowMs, locationText, createdTime, slaSummary, task,
  };

  if (routingDept === 'CSKH_DIRECT') {
    return buildCskhDirectModel(sharedContext);
  }
  if (routingDept === 'CLEANING' || routingDept === 'SECURITY') {
    return buildDepartmentRoutedModel(routingDept, sharedContext);
  }

  // TECHNICAL (or untriaged NEW / legacy) 5-step workflow
  const primaryOrder = pickPrimaryWorkOrder(workOrders);
  const activeOrders = workOrders.filter(order => order.status !== 'CANCELLED');

  let currentStep = 1;
  let isCompleted = false;
  let isCancelled = false;
  let isStuck = false;
  let stuckReason = '';
  let stuckDuration = '';

  if (status === 'CANCELLED') {
    isCancelled = true;
    currentStep = primaryOrder ? 2 : 1;
  } else if (status === 'CLOSED') {
    if (hasPendingRecheck) {
      currentStep = 4;
      isStuck = true;
      stuckReason = recheck?.message
        ? `Cư dân đề nghị xem lại kết quả: ${recheck.message}`
        : 'Cư dân gửi đề nghị xem lại kết quả sau khi đóng yêu cầu.';
      stuckDuration = recheck?.requested_at
        ? `Chờ ${formatDurationLabel(Math.max(0, nowMs - Date.parse(recheck.requested_at)))}`
        : 'Chờ xem lại';
    } else if (hasComplaint) {
      currentStep = 4;
      isStuck = true;
      stuckReason = complaintText;
      stuckDuration = complaintSignal?.since
        ? `Mở ${formatDurationLabel(Math.max(0, nowMs - Date.parse(complaintSignal.since)))}`
        : 'Cần xử lý';
    } else if (hasRedispatchRecheck) {
      currentStep = 1;
      isStuck = true;
      stuckReason = 'Cần CSKH lập phiếu kiểm tra lại theo đề nghị của cư dân.';
      stuckDuration = 'Chờ điều phối lại';
    } else {
      currentStep = 4;
      isCompleted = true;
    }
  } else if (status === 'NEW') {
    currentStep = 1;
    if (isSlaOverdue) {
      isStuck = true;
      stuckReason = 'Yêu cầu mới chưa được tiếp nhận phân loại và đã quá hạn xử lý.';
      stuckDuration = overdueDurationLabel;
    } else if (hasComplaint) {
      isStuck = true;
      stuckReason = complaintText;
      stuckDuration = 'Có khiếu nại';
    }
  } else if (status === 'WAITING_INFO') {
    currentStep = 1;
    isStuck = true;
    stuckReason = isSlaOverdue
      ? 'Đang chờ cư dân bổ sung thông tin và đã quá hạn xử lý.'
      : 'Đang tạm dừng chờ cư dân cung cấp thêm thông tin hoặc ảnh hiện trạng.';
    stuckDuration = isSlaOverdue ? overdueDurationLabel : (slaPaused ? 'Tạm dừng tính hạn' : 'Chờ bổ sung');
  } else if (status === 'RESOLVED') {
    currentStep = 4;
    if (hasPendingRecheck) {
      isStuck = true;
      stuckReason = recheck?.message
        ? `Cư dân đề nghị xem lại kết quả: ${recheck.message}`
        : 'Cư dân đề nghị xem lại kết quả trước khi đóng yêu cầu.';
      stuckDuration = 'Chờ xem lại';
    } else if (hasComplaint) {
      isStuck = true;
      stuckReason = complaintText;
      stuckDuration = 'Có khiếu nại';
    } else if (isSlaOverdue) {
      isStuck = true;
      stuckReason = 'Công việc đã nghiệm thu nhưng chưa đóng yêu cầu, đã quá hạn xử lý.';
      stuckDuration = overdueDurationLabel;
    }
  } else {
    if (hasRedispatchRecheck) {
      currentStep = 1;
      isStuck = true;
      stuckReason = 'Cần CSKH lập phiếu kiểm tra lại và chuyển Trưởng BP Kỹ thuật.';
      stuckDuration = isSlaOverdue ? overdueDurationLabel : 'Chờ lập phiếu lại';
    } else if (request.link_type === 'DUPLICATE' && activeOrders.length === 0) {
      currentStep = 1;
      if (isSlaOverdue) {
        isStuck = true;
        stuckReason = 'Phản ánh trùng đang chờ phản ánh gốc xử lý nhưng đã quá hạn xử lý.';
        stuckDuration = overdueDurationLabel;
      } else if (hasComplaint) {
        isStuck = true;
        stuckReason = complaintText;
        stuckDuration = 'Có khiếu nại';
      }
    } else if (!primaryOrder || primaryOrder.status === 'CANCELLED') {
      currentStep = 1;
      if (primaryOrder?.status === 'CANCELLED') {
        isStuck = true;
        stuckReason = primaryOrder.cancelled_reason
          ? `Phiếu công việc trước đó đã hủy (${primaryOrder.cancelled_reason}), cần lập phiếu thay thế.`
          : 'Phiếu công việc trước đó đã hủy, cần lập phiếu xử lý mới.';
        stuckDuration = isSlaOverdue ? overdueDurationLabel : 'Cần lập phiếu mới';
      } else if (isSlaOverdue) {
        isStuck = true;
        stuckReason = 'Đã phân loại nhưng chưa lập phiếu giao việc, đã quá hạn xử lý.';
        stuckDuration = overdueDurationLabel;
      } else if (hasComplaint) {
        isStuck = true;
        stuckReason = complaintText;
        stuckDuration = 'Có khiếu nại';
      }
    } else if (
      primaryOrder.status === 'DRAFT'
      || primaryOrder.assignment_pending
      || primaryOrder.assignment_needs_redispatch
      || primaryOrder.maintenance_deferred_until
    ) {
      currentStep = 2;
      if (primaryOrder.assignment_needs_redispatch) {
        isStuck = true;
        stuckReason = 'Kỹ thuật viên hết ca hoặc chưa xác nhận nhận việc — cần Trưởng BP Kỹ thuật phân công lại.';
        stuckDuration = isSlaOverdue ? overdueDurationLabel : 'Cần phân công lại';
      } else if (primaryOrder.maintenance_deferred_until) {
        isStuck = true;
        const deferredLabel = formatWorkflowTimestamp(primaryOrder.maintenance_deferred_until);
        stuckReason = deferredLabel
          ? `Phiếu bảo trì đang tạm hoãn đến ${deferredLabel}.`
          : 'Phiếu bảo trì đang tạm hoãn lịch thực hiện.';
        stuckDuration = 'Đang hoãn lịch';
      } else if (isSlaOverdue) {
        isStuck = true;
        stuckReason = primaryOrder.assignment_pending
          ? 'Đã gửi phân công nhưng kỹ thuật viên chưa xác nhận nhận việc, đã quá hạn xử lý.'
          : 'Phiếu công việc chưa được Trưởng BP Kỹ thuật phân công và đã quá hạn xử lý.';
        stuckDuration = overdueDurationLabel;
      } else if (hasComplaint) {
        isStuck = true;
        stuckReason = complaintText;
        stuckDuration = 'Có khiếu nại';
      }
    } else if (['ASSIGNED', 'IN_PROGRESS', 'ON_HOLD'].includes(primaryOrder.status)) {
      currentStep = 3;
      if (primaryOrder.rework_reason) {
        isStuck = true;
        stuckReason = `Phiếu kỹ thuật bị yêu cầu làm lại: ${primaryOrder.rework_reason}`;
        stuckDuration = isSlaOverdue ? overdueDurationLabel : 'Cần làm lại';
      } else if (primaryOrder.status === 'ON_HOLD') {
        isStuck = true;
        stuckReason = 'Phiếu kỹ thuật đang tạm dừng tại hiện trường.';
        stuckDuration = isSlaOverdue ? overdueDurationLabel : 'Đang tạm dừng';
      } else if (isSlaOverdue) {
        isStuck = true;
        stuckReason = 'Kỹ thuật viên đang xử lý phiếu kỹ thuật nhưng đã quá hạn xử lý.';
        stuckDuration = overdueDurationLabel;
      } else if (hasComplaint) {
        isStuck = true;
        stuckReason = complaintText;
        stuckDuration = 'Có khiếu nại';
      }
    } else {
      currentStep = 4;
      if (hasPendingRecheck) {
        isStuck = true;
        stuckReason = recheck?.message
          ? `Cư dân đề nghị xem lại: ${recheck.message}`
          : 'Đang chờ CSKH kiểm tra đề nghị xem lại của cư dân.';
        stuckDuration = 'Chờ xem lại';
      } else if (hasComplaint) {
        isStuck = true;
        stuckReason = complaintText;
        stuckDuration = 'Có khiếu nại';
      } else if (isSlaOverdue) {
        isStuck = true;
        stuckReason = primaryOrder.status === 'WAITING_ACCEPTANCE'
          ? 'Phiếu kỹ thuật đang chờ nghiệm thu và đã quá hạn xử lý.'
          : 'Phiếu đã nghiệm thu nhưng yêu cầu chưa được đóng, đã quá hạn xử lý.';
        stuckDuration = overdueDurationLabel;
      }
    }
  }

  const triageEvent = findLatestEvent(events, ['ServiceRequestTriaged']);
  const woCreateEvent = findLatestEvent(events, ['WorkOrderCreated']);
  const assignEvent = findLatestEvent(events, ['WorkOrderAssigned']);
  const startEvent = findLatestEvent(events, ['WorkOrderStarted']);
  const submitEvent = findLatestEvent(events, ['WorkOrderSubmitted']);
  const acceptEvent = findLatestEvent(events, ['WorkOrderCompleted']);
  const closeEvent = findLatestEvent(events, ['ServiceRequestClosed']);

  const checklistTotal = primaryOrder?.checklist?.length || 0;
  const checklistDone = primaryOrder?.checklist?.filter(item => item.is_completed).length || 0;
  const evidenceCount = primaryOrder?.evidence_count ?? 0;

  const stepStatusAt = idx => {
    if (isCancelled) {
      if (idx === 0) return 'completed';
      if (idx < currentStep) return 'completed';
      if (idx === currentStep) return 'cancelled';
      return 'pending';
    }
    if (isCompleted) return 'completed';
    if (idx < currentStep) return 'completed';
    if (idx === currentStep) return isStuck ? 'stuck' : 'active';
    return 'pending';
  };

  const triageTime = formatWorkflowTimestamp(triageEvent?.created_at || woCreateEvent?.created_at);
  const assignTime = formatWorkflowTimestamp(assignEvent?.created_at || primaryOrder?.created_at);
  const execTime = formatWorkflowTimestamp(submitEvent?.created_at || startEvent?.created_at || primaryOrder?.updated_at);
  const closeTime = formatWorkflowTimestamp(request.closed_at || request.resolved_at || acceptEvent?.created_at || primaryOrder?.completed_at);

  const stepsMeta = [
    {
      assignee: request.created_by_name || (request.unit_number ? `Cư dân căn ${request.unit_number}` : 'Cư dân phản ánh'),
      time: createdTime,
      note: request.description || 'Cư dân đã gửi yêu cầu dịch vụ lên hệ thống GreenCity.',
    },
    {
      assignee: request.owner_name || triageEvent?.actor_name || (status === 'NEW' ? 'Chờ CSKH tiếp nhận' : 'Bộ phận CSKH'),
      time: stepStatusAt(1) === 'stuck'
        ? (stuckDuration || 'Cần xử lý ngay')
        : stepStatusAt(1) === 'completed'
          ? (triageTime || 'Đã tiếp nhận & lập phiếu')
          : (status === 'TRIAGED' ? 'Đã phân loại, chờ lập phiếu' : 'Đang chờ tiếp nhận'),
      note: request.link_type === 'DUPLICATE' && request.linked_request_code
        ? `Đã liên kết trùng với phản ánh gốc ${request.linked_request_code}.`
        : status === 'WAITING_INFO'
          ? 'CSKH đã yêu cầu cư dân bổ sung thêm thông tin trước khi triển khai.'
          : status === 'NEW'
            ? 'Yêu cầu đang chờ CSKH kiểm tra mức độ ưu tiên, xác định bộ phận xử lý (Kỹ thuật / CSKH trực tiếp / Vệ sinh / An ninh).'
            : workOrders.length > 0
              ? `Đã phân loại (ưu tiên ${request.priority}) và lập ${workOrders.length} phiếu công việc.`
              : `Đã phân loại (ưu tiên ${request.priority}), sẵn sàng lập phiếu giao việc cho bộ phận kỹ thuật.`,
    },
    {
      assignee: assignEvent?.actor_name || (stepStatusAt(2) === 'pending' ? 'Chờ chuyển bộ phận' : 'Trưởng BP Kỹ thuật'),
      time: stepStatusAt(2) === 'stuck'
        ? (stuckDuration || 'Cần điều phối lại')
        : stepStatusAt(2) === 'completed'
          ? (assignTime || 'Đã điều phối')
          : stepStatusAt(2) === 'active'
            ? (primaryOrder?.assignment_pending ? 'Chờ KTV xác nhận nhận việc' : 'Đang chờ phân công ca')
            : 'Chưa tới lượt',
      note: !primaryOrder
        ? 'Chưa có phiếu công việc kỹ thuật để điều phối.'
        : primaryOrder.assignment_needs_redispatch
          ? `Phiếu ${primaryOrder.code} cần chọn lại kỹ thuật viên phù hợp theo ca trực hiện hành.`
          : primaryOrder.assignment_pending
            ? `Đã gửi đề nghị nhận phiếu ${primaryOrder.code}, đang chờ kỹ thuật viên xác nhận trên hộp việc.`
            : primaryOrder.status === 'DRAFT'
              ? `Phiếu ${primaryOrder.code} đang chờ Trưởng kỹ thuật kiểm tra năng lực chuyên môn và phân công.`
              : `Đã điều phối phiếu ${primaryOrder.code}${primaryOrder.assigned_to_name ? ` cho ${primaryOrder.assigned_to_name}` : ''}.`,
    },
    {
      assignee: primaryOrder?.assigned_to_name
        || (primaryOrder?.assigned_to_id ? 'Kỹ thuật viên được giao' : (stepStatusAt(3) === 'pending' ? 'Chưa phân công' : 'Đội kỹ thuật')),
      time: stepStatusAt(3) === 'stuck'
        ? (stuckDuration || 'Đang vướng mắc')
        : stepStatusAt(3) === 'completed'
          ? (execTime || 'Đã gửi nghiệm thu')
          : stepStatusAt(3) === 'active'
            ? (checklistTotal > 0 ? `Checklist ${checklistDone}/${checklistTotal}` : 'Đang xử lý hiện trường')
            : 'Chưa thực hiện',
      note: !primaryOrder
        ? 'Chờ lập phiếu và phân công kỹ thuật viên.'
        : primaryOrder.rework_reason
          ? `Cần khắc phục lại theo yêu cầu nghiệm thu: ${primaryOrder.rework_reason}`
          : primaryOrder.result_summary
            ? `${primaryOrder.result_summary} (Checklist ${checklistDone}/${checklistTotal} · ${evidenceCount} ảnh bằng chứng).`
            : primaryOrder.status === 'IN_PROGRESS'
              ? `Đang thi công phiếu ${primaryOrder.code} — hoàn thành ${checklistDone}/${checklistTotal} hạng mục kiểm tra, ${evidenceCount} ảnh bằng chứng.`
              : primaryOrder.status === 'ASSIGNED'
                ? `Kỹ thuật viên đã nhận phiếu ${primaryOrder.code}, sẵn sàng bắt đầu xử lý.`
                : primaryOrder.status === 'ON_HOLD'
                  ? `Phiếu ${primaryOrder.code} đang tạm dừng, chờ mở lại để tiếp tục.`
                  : 'Chờ kỹ thuật viên tiếp nhận và triển khai xử lý.',
    },
    {
      assignee: closeEvent?.actor_name
        || primaryOrder?.accepted_by_name
        || acceptEvent?.actor_name
        || (isCompleted ? (request.owner_name || 'Ban quản lý & Cư dân') : 'Trưởng KT / CSKH'),
      time: stepStatusAt(4) === 'stuck'
        ? (stuckDuration || 'Cần xử lý')
        : isCompleted
          ? (closeTime || 'Đã hoàn tất')
          : stepStatusAt(4) === 'active'
            ? (primaryOrder?.status === 'WAITING_ACCEPTANCE' ? 'Đang chờ nghiệm thu' : 'Chờ công bố & đóng')
            : 'Chưa thực hiện',
      note: isCompleted
        ? `Yêu cầu đã được nghiệm thu và đóng hoàn tất${request.csat_score ? ` (Đánh giá cư dân: ${request.csat_score}/5)` : ''}.`
        : primaryOrder?.status === 'WAITING_ACCEPTANCE'
          ? `Kỹ thuật viên đã gửi kết quả phiếu ${primaryOrder.code}, chờ Trưởng kỹ thuật hoặc CSKH kiểm tra nghiệm thu.`
          : status === 'RESOLVED'
            ? 'Phiếu kỹ thuật đã đạt nghiệm thu, chờ CSKH chọn nội dung/ảnh công bố kết quả cho cư dân và đóng yêu cầu.'
            : 'Chờ hoàn tất xử lý hiện trường để tiến hành nghiệm thu và công bố kết quả.',
    },
  ];

  const steps = WORKFLOW_STEP_TEMPLATES.map((template, idx) => ({
    ...template,
    status: stepStatusAt(idx),
    ...stepsMeta[idx],
  }));

  const completedCount = isCompleted
    ? steps.length
    : steps.filter(step => step.status === 'completed').length;

  const logs = events.length > 0
    ? events.map(event => ({
      id: event.id,
      time: formatWorkflowTimestamp(event.created_at) || '—',
      actor: event.actor_name || null,
      summary: event.summary,
      reason: event.reason || null,
    }))
    : buildSynthesizedLogs(request, primaryOrder);

  return {
    requestId: request.id,
    code: request.code,
    title: request.title,
    location: locationText,
    priority: request.priority,
    status,
    categoryName: request.category_name || null,
    routingDepartment: routingDept || (workOrders.length > 0 ? 'TECHNICAL' : null),
    routingDepartmentLabel: routingDept
      ? ROUTING_DEPARTMENT_LABELS[routingDept]
      : (workOrders.length > 0 ? ROUTING_DEPARTMENT_LABELS.TECHNICAL : null),
    createdAt: createdTime,
    slaDeadline: formatWorkflowTimestamp(request.sla_deadline) || task?.deadline || 'Không xác định',
    slaPaused,
    isSlaOverdue,
    slaSummary,
    currentStep,
    totalSteps: steps.length,
    completedCount,
    isCompleted,
    isCancelled,
    isStuck,
    stuckReason,
    stuckDuration,
    alertTone: isCancelled ? 'cancelled' : isCompleted ? 'completed' : isStuck ? 'stuck' : 'active',
    primaryOrder,
    workOrderCount: workOrders.length,
    steps,
    logs,
  };
}

export function summarizeListTaskWorkflow(task, now = new Date()) {
  const nowMs = now instanceof Date ? now.getTime() : Number(now) || Date.now();
  const status = task.apiStatus || task.status;
  const deadlineMs = Number.isFinite(task.deadlineOrder) ? task.deadlineOrder : Date.parse(task.slaDeadlineRaw || '');
  const slaPaused = Boolean(task.slaPaused);
  const isOverdue = ACTIVE_REQUEST_STATUSES.has(status)
    && !slaPaused
    && Number.isFinite(deadlineMs)
    && deadlineMs < nowMs;
  const dept = task.routingDepartment || null;

  if (status === 'CANCELLED') {
    return { stepNumber: 2, totalSteps: dept === 'CSKH_DIRECT' ? 3 : dept === 'CLEANING' || dept === 'SECURITY' ? 4 : 5, tone: 'cancelled', isCompleted: false, isStuck: false, badge: 'Đã hủy' };
  }
  if (status === 'CLOSED') {
    return { stepNumber: dept === 'CSKH_DIRECT' ? 3 : dept === 'CLEANING' || dept === 'SECURITY' ? 4 : 5, totalSteps: dept === 'CSKH_DIRECT' ? 3 : dept === 'CLEANING' || dept === 'SECURITY' ? 4 : 5, tone: 'completed', isCompleted: true, isStuck: false, badge: 'Hoàn thành' };
  }

  if (dept === 'CSKH_DIRECT') {
    if (status === 'RESOLVED') {
      return { stepNumber: 3, totalSteps: 3, tone: isOverdue ? 'stuck' : 'active', isCompleted: false, isStuck: isOverdue, badge: isOverdue ? 'Kẹt bước 3' : 'Bước 3/3' };
    }
    const stuck = status === 'WAITING_INFO' || isOverdue;
    return { stepNumber: 2, totalSteps: 3, tone: stuck ? 'stuck' : 'active', isCompleted: false, isStuck: stuck, badge: stuck ? 'Kẹt bước 2' : 'Bước 2/3' };
  }

  if (dept === 'CLEANING' || dept === 'SECURITY') {
    if (status === 'RESOLVED') {
      return { stepNumber: 4, totalSteps: 4, tone: isOverdue ? 'stuck' : 'active', isCompleted: false, isStuck: isOverdue, badge: isOverdue ? 'Kẹt bước 4' : 'Bước 4/4' };
    }
    if (status === 'WAITING_INFO') {
      return { stepNumber: 2, totalSteps: 4, tone: 'stuck', isCompleted: false, isStuck: true, badge: 'Kẹt bước 2' };
    }
    const stuck = task.routingStatus === 'REWORK' || Boolean(task.routingReworkReason) || isOverdue;
    return { stepNumber: 3, totalSteps: 4, tone: stuck ? 'stuck' : 'active', isCompleted: false, isStuck: stuck, badge: stuck ? 'Kẹt bước 3' : 'Bước 3/4' };
  }

  const woStatus = task.activeWorkOrderStatus || null;
  const woPending = Boolean(task.activeWorkOrderAssignmentPending);
  const woRedispatch = Boolean(task.activeWorkOrderNeedsRedispatch);
  const woRework = Boolean(task.activeWorkOrderHasRework);

  if (status === 'NEW') {
    return {
      stepNumber: 2, totalSteps: 5,
      tone: isOverdue ? 'stuck' : 'active',
      isCompleted: false,
      isStuck: isOverdue,
      badge: isOverdue ? 'Kẹt bước 2' : 'Bước 2/5',
    };
  }
  if (status === 'WAITING_INFO') {
    return { stepNumber: 2, totalSteps: 5, tone: 'stuck', isCompleted: false, isStuck: true, badge: 'Kẹt bước 2' };
  }
  if (status === 'RESOLVED') {
    return {
      stepNumber: 5, totalSteps: 5,
      tone: isOverdue ? 'stuck' : 'active',
      isCompleted: false,
      isStuck: isOverdue,
      badge: isOverdue ? 'Kẹt bước 5' : 'Bước 5/5',
    };
  }
  if (!woStatus || woStatus === 'CANCELLED') {
    const stuck = isOverdue || woStatus === 'CANCELLED';
    return {
      stepNumber: 2, totalSteps: 5,
      tone: stuck ? 'stuck' : 'active',
      isCompleted: false,
      isStuck: stuck,
      badge: stuck ? 'Kẹt bước 2' : 'Bước 2/5',
    };
  }
  if (woStatus === 'DRAFT' || woPending || woRedispatch) {
    const stuck = woRedispatch || isOverdue;
    return {
      stepNumber: 3, totalSteps: 5,
      tone: stuck ? 'stuck' : 'active',
      isCompleted: false,
      isStuck: stuck,
      badge: stuck ? 'Kẹt bước 3' : 'Bước 3/5',
    };
  }
  if (['ASSIGNED', 'IN_PROGRESS', 'ON_HOLD'].includes(woStatus)) {
    const stuck = woStatus === 'ON_HOLD' || woRework || isOverdue;
    return {
      stepNumber: 4, totalSteps: 5,
      tone: stuck ? 'stuck' : 'active',
      isCompleted: false,
      isStuck: stuck,
      badge: stuck ? 'Kẹt bước 4' : 'Bước 4/5',
    };
  }
  return {
    stepNumber: 5, totalSteps: 5,
    tone: isOverdue ? 'stuck' : 'active',
    isCompleted: false,
    isStuck: isOverdue,
    badge: isOverdue ? 'Kẹt bước 5' : 'Bước 5/5',
  };
}
