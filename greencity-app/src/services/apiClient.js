import { createRealtimeHub } from './realtimeStream.js';

export const resolveApiBaseUrl = value => String(value ?? '').trim() || '/api/v1';

const configuredBaseUrl = import.meta.env?.VITE_API_BASE_URL;
const DEFAULT_BASE_URL = resolveApiBaseUrl(configuredBaseUrl);

const trimTrailingSlash = value => String(value || '').replace(/\/+$/, '');

export class ApiError extends Error {
  constructor(message, { status = 0, code = 'ERR-UNKNOWN', correlationId = '', cause } = {}) {
    super(message, cause ? { cause } : undefined);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.correlationId = correlationId;
  }
}

async function readPayload(response) {
  const contentType = response.headers?.get?.('content-type') || '';
  if (!contentType.includes('application/json')) return null;
  try { return await response.json(); } catch { return null; }
}

function errorFromResponse(response, payload, fallbackCorrelationId) {
  const detail = payload?.error;
  return new ApiError(detail?.message || 'Máy chủ không thể xử lý yêu cầu.', {
    status: response.status,
    code: detail?.code || `ERR-HTTP-${response.status}`,
    correlationId: detail?.correlation_id || response.headers?.get?.('X-Correlation-ID') || fallbackCorrelationId,
  });
}

function assertUserInfo(user, correlationId = '') {
  const validSites = Array.isArray(user?.allowed_sites) && user.allowed_sites.every(site => (
    site && typeof site === 'object' && typeof site.id === 'string'
    && typeof site.code === 'string' && typeof site.name === 'string'
  ));
  const validActiveSite = user?.active_site_id === null
    || (typeof user?.active_site_id === 'string' && user.allowed_sites?.some(site => site.id === user.active_site_id));
  if (!user || typeof user !== 'object' || typeof user.account_id !== 'string'
    || typeof user.full_name !== 'string' || !Array.isArray(user.roles)
    || (user.must_change_password !== undefined && typeof user.must_change_password !== 'boolean')
    || !validSites || !validActiveSite) {
    throw new ApiError('Phản hồi hồ sơ đăng nhập không đúng định dạng.', {
      code: 'ERR-INVALID-RESPONSE', correlationId,
    });
  }
  return user;
}

function assertServiceRequestList(payload, correlationId = '') {
  const validStatusCounts = payload?.status_counts === undefined || payload?.status_counts === null
    || (typeof payload.status_counts === 'object' && !Array.isArray(payload.status_counts)
      && Object.values(payload.status_counts).every(value => Number.isInteger(value) && value >= 0));
  if (!payload || !Array.isArray(payload.items) || !Number.isInteger(payload.page)
    || !Number.isInteger(payload.page_size) || !Number.isInteger(payload.total) || !validStatusCounts) {
    throw new ApiError('Phản hồi danh sách yêu cầu không đúng định dạng.', {
      code: 'ERR-INVALID-RESPONSE', correlationId,
    });
  }
  return payload;
}

function assertImportRun(payload, correlationId = '') {
  const statuses = new Set(['UPLOADED', 'VALIDATING', 'PREVIEWED', 'APPLYING', 'APPLIED', 'FAILED']);
  const modes = new Set(['PARTIAL', 'ALL_OR_NOTHING']);
  const numeric = ['source_size_bytes', 'total_rows', 'valid_rows', 'warning_rows', 'error_rows', 'skipped_rows', 'applied_rows', 'version'];
  const nullableDates = ['previewed_at', 'applied_at', 'failed_at'];
  if (!payload || typeof payload.id !== 'string' || !modes.has(payload.mode) || !statuses.has(payload.status)
    || typeof payload.source_filename !== 'string' || typeof payload.source_mime_type !== 'string'
    || typeof payload.source_sha256 !== 'string' || typeof payload.source_is_quarantined !== 'boolean'
    || typeof payload.error_file_available !== 'boolean'
    || numeric.some(field => !Number.isInteger(payload[field]))
    || (payload.failure_code !== null && typeof payload.failure_code !== 'string')
    || nullableDates.some(field => payload[field] !== null && typeof payload[field] !== 'string')) {
    throw new ApiError('Phản hồi phiên nhập dữ liệu không đúng định dạng.', {
      code: 'ERR-INVALID-RESPONSE', correlationId,
    });
  }
  return payload;
}

function assertImportRows(payload, correlationId = '') {
  const statuses = new Set(['VALIDATED', 'WARNING', 'ERROR', 'IMPORTED', 'SKIPPED']);
  const validRow = row => row && Number.isInteger(row.row_number) && statuses.has(row.status)
    && Array.isArray(row.issues) && row.issues.every(issue => issue && typeof issue.code === 'string'
      && (issue.column === null || typeof issue.column === 'string') && typeof issue.message === 'string');
  if (!payload || !Array.isArray(payload.items) || !payload.items.every(validRow)
    || !Number.isInteger(payload.page) || !Number.isInteger(payload.page_size) || !Number.isInteger(payload.total)) {
    throw new ApiError('Phản hồi chi tiết dòng nhập dữ liệu không đúng định dạng.', {
      code: 'ERR-INVALID-RESPONSE', correlationId,
    });
  }
  return payload;
}

const APPOINTMENT_STATUSES = new Set(['PROPOSED', 'RESCHEDULE_REQUESTED', 'CONFIRMED', 'CANCELLED']);

function assertRepairAppointment(payload, correlationId = '') {
  const required = ['id', 'service_request_id', 'unit_id', 'building_id', 'assigned_staff_id', 'proposed_by_id', 'starts_at', 'ends_at', 'status'];
  if (!payload || required.some(field => typeof payload[field] !== 'string')
    || !APPOINTMENT_STATUSES.has(payload.status) || !Number.isInteger(payload.version)) {
    throw new ApiError('Phản hồi lịch hẹn sửa chữa không đúng định dạng.', { code: 'ERR-INVALID-RESPONSE', correlationId });
  }
  return payload;
}

function assertRepairAppointmentAvailability(payload, correlationId = '') {
  const validSlot = item => item && typeof item.starts_at === 'string' && typeof item.ends_at === 'string';
  const validCandidate = item => item && typeof item.id === 'string' && typeof item.full_name === 'string' && typeof item.role === 'string';
  if (!payload || typeof payload.day !== 'string' || typeof payload.staff_id !== 'string'
    || typeof payload.staff_name !== 'string' || typeof payload.has_roster_shifts !== 'boolean'
    || !Array.isArray(payload.shifts) || !payload.shifts.every(validSlot)
    || !Array.isArray(payload.busy_slots) || !payload.busy_slots.every(validSlot)
    || !Array.isArray(payload.suggested_slots) || !payload.suggested_slots.every(validSlot)
    || !Array.isArray(payload.candidates) || !payload.candidates.every(validCandidate)) {
    throw new ApiError('Phản hồi lịch khả dụng nhân viên không đúng định dạng.', { code: 'ERR-INVALID-RESPONSE', correlationId });
  }
  return payload;
}

function assertServiceRequest(payload, correlationId = '') {
  const required = ['id', 'code', 'tenant_id', 'site_id', 'building_id', 'category_id', 'title', 'description',
    'priority', 'status', 'sla_started_at', 'sla_deadline', 'owner_account_id'];
  if (!payload || required.some(field => typeof payload[field] !== 'string') || !Number.isInteger(payload.version)
    || (payload.unit_id !== null && typeof payload.unit_id !== 'string')
    || (payload.linked_request_id !== null && typeof payload.linked_request_id !== 'string')) {
    throw new ApiError('Phản hồi yêu cầu dịch vụ không đúng định dạng.', { code: 'ERR-INVALID-RESPONSE', correlationId });
  }
  return payload;
}

function assertWorkOrder(payload, correlationId = '') {
  const required = ['id', 'code', 'tenant_id', 'site_id', 'building_id', 'title', 'description', 'status'];
  const nullable = ['service_request_id', 'maintenance_occurrence_id', 'assigned_to_id', 'acceptance_mode',
    'acceptance_reason', 'result_summary', 'completed_at', 'closed_at'];
  const validChecklist = item => item && typeof item.id === 'string' && typeof item.label === 'string'
    && Number.isInteger(item.position) && typeof item.is_required === 'boolean'
    && typeof item.is_completed === 'boolean' && Number.isInteger(item.version)
    && (item.result === null || typeof item.result === 'string');
  if (!payload || required.some(field => typeof payload[field] !== 'string') || !Number.isInteger(payload.version)
    || !Number.isInteger(payload.evidence_count) || !Array.isArray(payload.checklist)
    || !payload.checklist.every(validChecklist)
    || nullable.some(field => payload[field] !== null && typeof payload[field] !== 'string')) {
    throw new ApiError('Phản hồi Work Order không đúng định dạng.', { code: 'ERR-INVALID-RESPONSE', correlationId });
  }
  return payload;
}

function assertWorkOrderAssignees(payload, correlationId = '', includeEligibility = false) {
  const roles = new Set(['cskh', 'technical_lead', 'technician', 'cleaning', 'security']);
  const validRecommendation = item => {
    const info = item.recommendation;
    return info == null || (item.eligible === true && [1, 2, 3].includes(info.rank)
      && Number.isInteger(info.active_orders) && info.active_orders >= 0
      && Number.isInteger(info.pending_offers) && info.pending_offers >= 0);
  };
  if (!Array.isArray(payload) || !payload.every(item => item && typeof item.id === 'string'
    && typeof item.full_name === 'string' && roles.has(item.role) && validRecommendation(item)
    && (!includeEligibility || (typeof item.eligible === 'boolean' && (item.eligible
      ? typeof item.shift_ends_at === 'string' && Number.isFinite(Date.parse(item.shift_ends_at))
      : typeof item.reason === 'string' && item.reason.trim().length > 0))))) {
    throw new ApiError('Phản hồi danh sách người nhận việc không đúng định dạng.', { code: 'ERR-INVALID-RESPONSE', correlationId });
  }
  return payload;
}

function assertWorkOrderEvidence(payload, correlationId = '') {
  const valid = item => item && typeof item.id === 'string' && typeof item.work_order_id === 'string'
    && typeof item.original_name === 'string' && typeof item.mime_type === 'string'
    && Number.isInteger(item.size_bytes) && typeof item.sha256 === 'string';
  if (!Array.isArray(payload) || !payload.every(valid)) {
    throw new ApiError('Phản hồi danh sách bằng chứng Work Order không đúng định dạng.', { code: 'ERR-INVALID-RESPONSE', correlationId });
  }
  return payload;
}

function assertServiceRequestEvidence(payload, correlationId = '') {
  const valid = item => item && typeof item.id === 'string'
    && typeof item.original_name === 'string' && typeof item.mime_type === 'string'
    && Number.isInteger(item.size_bytes) && typeof item.sha256 === 'string';
  if (!Array.isArray(payload) || !payload.every(valid)) {
    throw new ApiError('Phản hồi danh sách ảnh hiện trạng không đúng định dạng.', { code: 'ERR-INVALID-RESPONSE', correlationId });
  }
  return payload;
}

function assertWorkOrderCostLines(payload, correlationId = '') {
  const valid = item => item && typeof item.id === 'string' && typeof item.work_order_id === 'string'
    && typeof item.description === 'string' && Number.isInteger(item.amount_vnd)
    && typeof item.cost_bearer === 'string' && typeof item.status === 'string'
    && Number.isInteger(item.version)
    && (item.evidence_attachment_id === null || typeof item.evidence_attachment_id === 'string');
  if (!Array.isArray(payload) || !payload.every(valid)) {
    throw new ApiError('Phản hồi danh sách chi phí Work Order không đúng định dạng.', { code: 'ERR-INVALID-RESPONSE', correlationId });
  }
  return payload;
}

function assertMaintenanceBuildings(payload, correlationId = '') {
  if (!Array.isArray(payload) || !payload.every(item => item && typeof item.id === 'string'
    && typeof item.code === 'string' && typeof item.name === 'string')) {
    throw new ApiError('Phản hồi danh sách tòa nhà kỹ thuật không đúng định dạng.', { code: 'ERR-INVALID-RESPONSE', correlationId });
  }
  return payload;
}

function assertMaintenanceAsset(payload, correlationId = '') {
  const required = ['id', 'tenant_id', 'site_id', 'building_id', 'code', 'name', 'description', 'status'];
  if (!payload || required.some(field => typeof payload[field] !== 'string') || !Number.isInteger(payload.version)
    || (payload.unit_id !== null && typeof payload.unit_id !== 'string')) {
    throw new ApiError('Phản hồi Asset không đúng định dạng.', { code: 'ERR-INVALID-RESPONSE', correlationId });
  }
  return payload;
}

function assertMaintenancePlan(payload, correlationId = '') {
  const required = ['id', 'tenant_id', 'site_id', 'building_id', 'asset_id', 'code', 'title', 'next_due_at'];
  if (!payload || required.some(field => typeof payload[field] !== 'string')
    || !Number.isInteger(payload.interval_days) || !Number.isInteger(payload.version)
    || typeof payload.is_active !== 'boolean' || typeof payload.evidence_required !== 'boolean'
    || !Array.isArray(payload.checklist_template)) {
    throw new ApiError('Phản hồi Maintenance Plan không đúng định dạng.', { code: 'ERR-INVALID-RESPONSE', correlationId });
  }
  return payload;
}

function assertMaintenanceOccurrences(payload, correlationId = '') {
  const valid = item => item && typeof item.id === 'string' && typeof item.asset_id === 'string'
    && typeof item.plan_id === 'string' && typeof item.due_at === 'string' && typeof item.status === 'string'
    && Number.isInteger(item.version)
    && (item.defer_until === null || typeof item.defer_until === 'string')
    && (item.defer_reason === null || typeof item.defer_reason === 'string')
    && (item.completed_at === null || typeof item.completed_at === 'string')
    && (item.work_order_id === null || typeof item.work_order_id === 'string');
  if (!payload || !Array.isArray(payload.items) || !payload.items.every(valid)) {
    throw new ApiError('Phản hồi occurrence bảo trì không đúng định dạng.', { code: 'ERR-INVALID-RESPONSE', correlationId });
  }
  return payload;
}

function assertSchedulerOccurrence(payload, correlationId = '') {
  if (!payload || typeof payload.occurrence_id !== 'string' || typeof payload.plan_id !== 'string'
    || typeof payload.due_at !== 'string' || typeof payload.replayed !== 'boolean'
    || (payload.work_order_id !== null && typeof payload.work_order_id !== 'string')) {
    throw new ApiError('Phản hồi occurrence scheduler không đúng định dạng.', { code: 'ERR-INVALID-RESPONSE', correlationId });
  }
  return payload;
}

function assertMaintenanceHistory(payload, correlationId = '') {
  const valid = item => item && ['id', 'asset_id', 'occurrence_id', 'work_order_id', 'performed_by_id',
    'accepted_by_id', 'result_summary', 'completed_at'].every(field => typeof item[field] === 'string');
  if (!payload || !Array.isArray(payload.items) || !payload.items.every(valid)) {
    throw new ApiError('Phản hồi lịch sử bảo trì không đúng định dạng.', { code: 'ERR-INVALID-RESPONSE', correlationId });
  }
  return payload;
}

const PARCEL_STATUSES = new Set([
  'RECEIVED', 'READY_FOR_PICKUP', 'HANDED_OVER', 'RETURNED', 'LOST', 'DAMAGED',
]);

function assertParcel(payload, correlationId = '') {
  const requiredStrings = [
    'id', 'tenant_id', 'site_id', 'building_id', 'unit_id', 'parcel_code',
    'recipient_name_snapshot', 'status', 'received_at', 'created_at', 'updated_at',
  ];
  const nullableStrings = [
    'recipient_person_id', 'carrier_reference', 'recipient_contact_snapshot',
    'storage_location', 'pin_locked_until', 'ready_for_pickup_at', 'handed_over_at',
    'handed_over_by_id', 'exception_reason', 'created_by_id', 'updated_by_id',
  ];
  if (!payload || requiredStrings.some(field => typeof payload[field] !== 'string')
    || !PARCEL_STATUSES.has(payload.status) || !Number.isInteger(payload.version)
    || !Number.isInteger(payload.pin_attempt_count)
    || nullableStrings.some(field => payload[field] !== null && typeof payload[field] !== 'string')) {
    throw new ApiError('Phản hồi bưu phẩm không đúng định dạng.', {
      code: 'ERR-INVALID-RESPONSE', correlationId,
    });
  }
  return payload;
}

function assertParcelList(payload, correlationId = '') {
  if (!payload || !Array.isArray(payload.items) || !Number.isInteger(payload.page)
    || !Number.isInteger(payload.page_size) || !Number.isInteger(payload.total)) {
    throw new ApiError('Phản hồi danh sách bưu phẩm không đúng định dạng.', {
      code: 'ERR-INVALID-RESPONSE', correlationId,
    });
  }
  payload.items.forEach(item => assertParcel(item, correlationId));
  return payload;
}

const CASE_STATUSES = new Set(['NEW', 'TRIAGED', 'IN_PROGRESS', 'RESOLVED', 'CLOSED']);
const INCIDENT_TYPES = new Set(['SECURITY', 'FIRE']);
const INCIDENT_SEVERITIES = new Set(['LOW', 'MEDIUM', 'HIGH', 'CRITICAL']);

function assertParcelCase(payload, correlationId = '') {
  const strings = ['id', 'building_id', 'reason', 'created_by_id', 'updated_by_id', 'created_at', 'updated_at'];
  if (!payload || strings.some(field => typeof payload[field] !== 'string')
    || (payload.source_work_order_id !== null && typeof payload.source_work_order_id !== 'string')
    || (payload.source_parcel_id !== null && typeof payload.source_parcel_id !== 'string')
    || !CASE_STATUSES.has(payload.status) || !Number.isInteger(payload.version)) {
    throw new ApiError('Phản hồi Case bưu phẩm không đúng định dạng.', {
      code: 'ERR-INVALID-RESPONSE', correlationId,
    });
  }
  return payload;
}

function assertParcelIncident(payload, correlationId = '') {
  const strings = ['id', 'building_id', 'code', 'title', 'description', 'occurred_at', 'reported_by_id'];
  if (!payload || strings.some(field => typeof payload[field] !== 'string')
    || (payload.parcel_id !== null && typeof payload.parcel_id !== 'string')
    || (payload.patrol_window_id !== null && typeof payload.patrol_window_id !== 'string')
    || !INCIDENT_TYPES.has(payload.incident_type) || !INCIDENT_SEVERITIES.has(payload.severity)
    || !CASE_STATUSES.has(payload.status) || !Number.isInteger(payload.version)) {
    throw new ApiError('Phản hồi incident bưu phẩm không đúng định dạng.', {
      code: 'ERR-INVALID-RESPONSE', correlationId,
    });
  }
  return payload;
}

function assertParcelEvidence(payload, correlationId = '') {
  if (!payload || typeof payload.id !== 'string' || typeof payload.parcel_id !== 'string'
    || typeof payload.original_name !== 'string' || typeof payload.mime_type !== 'string'
    || !Number.isInteger(payload.size_bytes) || typeof payload.sha256 !== 'string'
    || typeof payload.created_at !== 'string') {
    throw new ApiError('Phản hồi bằng chứng bưu phẩm không đúng định dạng.', {
      code: 'ERR-INVALID-RESPONSE', correlationId,
    });
  }
  return payload;
}

function assertParcelEvidenceList(payload, correlationId = '') {
  if (!payload || !Array.isArray(payload.items)) {
    throw new ApiError('Phản hồi danh sách bằng chứng bưu phẩm không đúng định dạng.', {
      code: 'ERR-INVALID-RESPONSE', correlationId,
    });
  }
  payload.items.forEach(item => assertParcelEvidence(item, correlationId));
  return payload;
}

function assertParcelTimeline(payload, correlationId = '') {
  const valid = item => item && typeof item.id === 'string' && typeof item.event_type === 'string'
    && typeof item.action === 'string' && typeof item.resource_type === 'string'
    && typeof item.resource_id === 'string' && typeof item.correlation_id === 'string'
    && typeof item.created_at === 'string'
    && (item.reason === null || typeof item.reason === 'string')
    && (item.before_data === null || typeof item.before_data === 'object')
    && (item.after_data === null || typeof item.after_data === 'object');
  if (!payload || !Array.isArray(payload.items) || !payload.items.every(valid)) {
    throw new ApiError('Phản hồi timeline bưu phẩm không đúng định dạng.', {
      code: 'ERR-INVALID-RESPONSE', correlationId,
    });
  }
  return payload;
}

const RESIDENT_REQUEST_STATUSES = new Set(['NEW', 'TRIAGED', 'IN_PROGRESS', 'WAITING_INFO', 'RESOLVED', 'CLOSED', 'CANCELLED']);

function assertResidentServiceRequest(payload, correlationId = '') {
  const strings = ['id', 'code', 'unit_id', 'category_id', 'title', 'description', 'priority', 'status', 'sla_deadline', 'created_at', 'updated_at'];
  if (!payload || strings.some(field => typeof payload[field] !== 'string')
    || !RESIDENT_REQUEST_STATUSES.has(payload.status) || !Number.isInteger(payload.version)
    || (payload.sla_breached_at !== null && typeof payload.sla_breached_at !== 'string')
    || (payload.resolved_at !== null && typeof payload.resolved_at !== 'string')
    || (payload.closed_at !== null && typeof payload.closed_at !== 'string')) {
    throw new ApiError('Phản hồi yêu cầu cư dân không đúng định dạng.', {
      code: 'ERR-INVALID-RESPONSE', correlationId,
    });
  }
  return payload;
}

function assertResidentServiceRequestList(payload, correlationId = '') {
  if (!payload || !Array.isArray(payload.items) || !Number.isInteger(payload.page)
    || !Number.isInteger(payload.page_size) || !Number.isInteger(payload.total)) {
    throw new ApiError('Phản hồi danh sách yêu cầu cư dân không đúng định dạng.', {
      code: 'ERR-INVALID-RESPONSE', correlationId,
    });
  }
  payload.items.forEach(item => assertResidentServiceRequest(item, correlationId));
  return payload;
}

function assertResidentTimeline(payload, correlationId = '') {
  const valid = item => item && typeof item.id === 'string' && typeof item.event_type === 'string'
    && typeof item.action === 'string' && typeof item.created_at === 'string'
    && (item.before_status === null || typeof item.before_status === 'string')
    && (item.after_status === null || typeof item.after_status === 'string')
    && (item.before_priority === null || typeof item.before_priority === 'string')
    && (item.after_priority === null || typeof item.after_priority === 'string');
  if (!payload || !Array.isArray(payload.items) || !payload.items.every(valid)) {
    throw new ApiError('Phản hồi lịch sử yêu cầu cư dân không đúng định dạng.', {
      code: 'ERR-INVALID-RESPONSE', correlationId,
    });
  }
  return payload;
}

function assertResidentEvidence(payload, correlationId = '') {
  if (!payload || typeof payload.id !== 'string' || typeof payload.original_name !== 'string'
    || typeof payload.mime_type !== 'string' || !Number.isInteger(payload.size_bytes)
    || typeof payload.sha256 !== 'string' || typeof payload.created_at !== 'string') {
    throw new ApiError('Phản hồi bằng chứng cư dân không đúng định dạng.', {
      code: 'ERR-INVALID-RESPONSE', correlationId,
    });
  }
  return payload;
}

function assertResidentEvidenceList(payload, correlationId = '') {
  if (!payload || !Array.isArray(payload.items)) {
    throw new ApiError('Phản hồi danh sách bằng chứng cư dân không đúng định dạng.', {
      code: 'ERR-INVALID-RESPONSE', correlationId,
    });
  }
  payload.items.forEach(item => assertResidentEvidence(item, correlationId));
  return payload;
}

function assertResidentSignedLink(payload, correlationId = '') {
  if (!payload || typeof payload.url !== 'string' || typeof payload.expires_at !== 'string') {
    throw new ApiError('Phản hồi liên kết bằng chứng cư dân không đúng định dạng.', {
      code: 'ERR-INVALID-RESPONSE', correlationId,
    });
  }
  return payload;
}

function assertResidentBillingSummary(payload, correlationId = '') {
  const valid = item => item && typeof item.unit_id === 'string' && Number.isInteger(item.ar_balance_vnd);
  if (!payload || typeof payload.as_of !== 'string' || !Number.isInteger(payload.total_ar_balance_vnd)
    || !Array.isArray(payload.items) || !payload.items.every(valid)) {
    throw new ApiError('Phản hồi tổng quan công nợ cư dân không đúng định dạng.', {
      code: 'ERR-INVALID-RESPONSE', correlationId,
    });
  }
  return payload;
}

function assertResidentBillingInvoices(payload, correlationId = '') {
  const validItem = item => item && Number.isInteger(item.line_number) && typeof item.description === 'string'
    && typeof item.basis === 'string' && Number.isFinite(item.basis_quantity)
    && Number.isInteger(item.unit_rate_vnd_snapshot) && Number.isInteger(item.rounding_unit_vnd_snapshot)
    && Number.isInteger(item.amount_vnd);
  const valid = item => item && typeof item.id === 'string' && typeof item.unit_id === 'string'
    && typeof item.invoice_number === 'string' && typeof item.issued_on === 'string'
    && (item.due_on === null || typeof item.due_on === 'string') && Number.isInteger(item.total_vnd)
    && Array.isArray(item.items) && item.items.every(validItem);
  if (!payload || typeof payload.as_of !== 'string' || !Array.isArray(payload.items) || !payload.items.every(valid)) {
    throw new ApiError('Phản hồi hóa đơn cư dân không đúng định dạng.', {
      code: 'ERR-INVALID-RESPONSE', correlationId,
    });
  }
  return payload;
}

function assertResidentBillingPayments(payload, correlationId = '') {
  const valid = item => item && typeof item.id === 'string' && typeof item.unit_id === 'string'
    && typeof item.payment_source === 'string' && typeof item.receipt_number === 'string'
    && Number.isInteger(item.amount_vnd) && typeof item.received_at === 'string';
  if (!payload || typeof payload.as_of !== 'string' || !Array.isArray(payload.items) || !payload.items.every(valid)) {
    throw new ApiError('Phản hồi payment cư dân không đúng định dạng.', {
      code: 'ERR-INVALID-RESPONSE', correlationId,
    });
  }
  return payload;
}

function assertResidentNotification(item, correlationId = '') {
  const statuses = new Set(['PENDING', 'PROCESSING', 'RETRY_SCHEDULED', 'PUBLISHED', 'DEAD_LETTER']);
  if (!item || typeof item.id !== 'string' || typeof item.template_code !== 'string'
    || typeof item.template_snapshot !== 'object' || item.template_snapshot === null
    || !statuses.has(item.delivery_status) || typeof item.correlation_id !== 'string'
    || typeof item.created_at !== 'string'
    || (item.delivered_at !== null && typeof item.delivered_at !== 'string')
    || (item.read_at !== null && typeof item.read_at !== 'string')) {
    throw new ApiError('Phản hồi thông báo cư dân không đúng định dạng.', {
      code: 'ERR-INVALID-RESPONSE', correlationId,
    });
  }
  return item;
}

function assertResidentNotificationList(payload, correlationId = '') {
  if (!payload || !Array.isArray(payload.items) || !Number.isInteger(payload.page)
    || !Number.isInteger(payload.page_size) || !Number.isInteger(payload.total)
    || !Number.isInteger(payload.unread_count)) {
    throw new ApiError('Phản hồi hộp thư cư dân không đúng định dạng.', {
      code: 'ERR-INVALID-RESPONSE', correlationId,
    });
  }
  payload.items.forEach(item => assertResidentNotification(item, correlationId));
  return payload;
}

function assertServiceRequestFormOptions(payload, correlationId = '') {
  const isBuilding = item => item && typeof item.id === 'string'
    && typeof item.code === 'string' && typeof item.name === 'string';
  const isCategory = item => isBuilding(item)
    && (item.building_id === null || typeof item.building_id === 'string');
  const isUnit = item => item && typeof item.id === 'string'
    && typeof item.unit_number === 'string' && typeof item.building_id === 'string';
  if (!payload || !Array.isArray(payload.buildings) || !Array.isArray(payload.categories)
    || !Array.isArray(payload.units) || !payload.buildings.every(isBuilding)
    || !payload.categories.every(isCategory) || !payload.units.every(isUnit)) {
    throw new ApiError('Phản hồi lựa chọn tạo yêu cầu không đúng định dạng.', {
      code: 'ERR-INVALID-RESPONSE', correlationId,
    });
  }
  return payload;
}

function assertCreatedServiceRequest(payload, correlationId = '') {
  const requiredStrings = ['id', 'code', 'title', 'priority', 'status'];
  if (!payload || requiredStrings.some(field => typeof payload[field] !== 'string')) {
    throw new ApiError('Phản hồi tạo yêu cầu không đúng định dạng.', {
      code: 'ERR-INVALID-RESPONSE', correlationId,
    });
  }
  return payload;
}

function assertUnit360(payload, correlationId = '') {
  const requiredStrings = ['id', 'unit_number', 'building_id', 'building_code', 'building_name', 'site_id', 'site_code', 'site_name'];
  const validResidents = Array.isArray(payload?.residents) && payload.residents.every(resident => (
    resident && typeof resident === 'object'
    && typeof resident.person_id === 'string'
    && typeof resident.full_name === 'string'
    && typeof resident.phone_masked === 'string'
    && typeof resident.email_masked === 'string'
    && typeof resident.relationship_type === 'string'
    && typeof resident.is_active === 'boolean'
    && (resident.ownership_ratio === null || typeof resident.ownership_ratio === 'string')
    && typeof resident.valid_from === 'string'
    && (resident.valid_to === null || typeof resident.valid_to === 'string')
  ));
  if (!payload || requiredStrings.some(field => typeof payload[field] !== 'string')
    || !Number.isInteger(payload.floor) || !Number.isInteger(payload.version)
    || typeof payload.residents_visible !== 'boolean' || !validResidents) {
    throw new ApiError('Phản hồi căn hộ 360° không đúng định dạng.', {
      code: 'ERR-INVALID-RESPONSE', correlationId,
    });
  }
  return payload;
}

function assertCleaningChecklist(item, correlationId = '') {
  const results = new Set(['PENDING', 'PASS', 'FAIL', 'NOT_APPLICABLE']);
  if (!item || typeof item.id !== 'string' || !Number.isInteger(item.position)
    || typeof item.label !== 'string' || typeof item.is_required !== 'boolean'
    || !results.has(item.result) || !Number.isInteger(item.version)) {
    throw new ApiError('Phản hồi checklist vệ sinh không đúng định dạng.', {
      code: 'ERR-INVALID-RESPONSE', correlationId,
    });
  }
  return item;
}

function assertPhotoAssessment(payload, correlationId) {
  const codes = ['UNREADABLE', 'TOO_DARK', 'LOW_DETAIL', 'EXACT_DUPLICATE', 'POSSIBLE_DUPLICATE'];
  if (!Array.isArray(payload?.issues) || !payload.issues.every(issue => codes.includes(issue))
    || (payload.compared_photo_id !== null && typeof payload.compared_photo_id !== 'string')) {
    throw new ApiError('Máy chủ trả về kết quả kiểm tra ảnh không hợp lệ.', { code: 'ERR-INVALID-RESPONSE', correlationId });
  }
  return payload;
}

const isEvidencePhoto = item => typeof item?.id === 'string' && typeof item.original_name === 'string'
  && ['image/jpeg', 'image/png'].includes(item.mime_type) && Number.isInteger(item.size_bytes) && item.size_bytes > 0;
const isCleaningRequestPhoto = item => isEvidencePhoto(item) && typeof item.round_started_at === 'string'
  && Number.isFinite(Date.parse(item.round_started_at)) && typeof item.current_round === 'boolean';

function assertCleaningTask(payload, correlationId = '') {
  const statuses = new Set(['PLANNED', 'ASSIGNED', 'IN_PROGRESS', 'SUBMITTED', 'ACCEPTED', 'MISSED', 'REWORK_REQUIRED', 'CANCELLED']);
  const requiredStrings = ['id', 'shift_id', 'route_id', 'route_code', 'route_name', 'area_id', 'area_code', 'area_name', 'tenant_id', 'site_id', 'building_id', 'status', 'scheduled_start_at', 'scheduled_end_at'];
  if (!payload || requiredStrings.some(field => typeof payload[field] !== 'string')
    || !statuses.has(payload.status) || !Number.isInteger(payload.version)
    || !Array.isArray(payload.checklist)) {
    throw new ApiError('Phản hồi task vệ sinh không đúng định dạng.', {
      code: 'ERR-INVALID-RESPONSE', correlationId,
    });
  }
  payload.checklist.forEach(item => assertCleaningChecklist(item, correlationId));
  return payload;
}

function assertCleaningTaskList(payload, correlationId = '') {
  if (!payload || !Array.isArray(payload.items)) {
    throw new ApiError('Phản hồi danh sách task vệ sinh không đúng định dạng.', {
      code: 'ERR-INVALID-RESPONSE', correlationId,
    });
  }
  payload.items.forEach(item => assertCleaningTask(item, correlationId));
  return payload;
}

function assertCleaningRoutes(payload, correlationId = '') {
  if (!Array.isArray(payload) || !payload.every(item => item && typeof item.id === 'string'
    && typeof item.code === 'string' && typeof item.name === 'string' && typeof item.building_id === 'string')) {
    throw new ApiError('Phản hồi tuyến vệ sinh không đúng định dạng.', {
      code: 'ERR-INVALID-RESPONSE', correlationId,
    });
  }
  return payload;
}

function assertCleaningAssignees(payload, correlationId = '') {
  if (!Array.isArray(payload) || !payload.every(item => item && typeof item.id === 'string' && typeof item.full_name === 'string')) {
    throw new ApiError('Phản hồi nhân viên vệ sinh không đúng định dạng.', {
      code: 'ERR-INVALID-RESPONSE', correlationId,
    });
  }
  return payload;
}

function assertSecurityPatrolWindow(item, correlationId = '') {
  const statuses = new Set(['SCHEDULED', 'COMPLETED', 'MISSED', 'CANCELLED']);
  const requiredStrings = ['id', 'security_shift_id', 'patrol_point_id', 'patrol_point_code', 'patrol_point_name', 'building_id', 'window_start_at', 'window_end_at', 'status'];
  if (!item || requiredStrings.some(field => typeof item[field] !== 'string')
    || !statuses.has(item.status) || !Number.isInteger(item.version) || !Array.isArray(item.logs)) {
    throw new ApiError('Phản hồi cửa sổ tuần tra không đúng định dạng.', { code: 'ERR-INVALID-RESPONSE', correlationId });
  }
  item.logs.forEach(log => {
    if (!log || typeof log.id !== 'string' || typeof log.event_type !== 'string' || typeof log.occurred_at !== 'string') {
      throw new ApiError('Phản hồi nhật ký tuần tra không đúng định dạng.', { code: 'ERR-INVALID-RESPONSE', correlationId });
    }
  });
  return item;
}

function assertSecurityShift(payload, correlationId = '') {
  const statuses = new Set(['PLANNED', 'IN_PROGRESS', 'COMPLETED', 'CANCELLED']);
  const requiredStrings = ['id', 'tenant_id', 'site_id', 'building_id', 'scheduled_start_at', 'scheduled_end_at', 'status'];
  if (!payload || requiredStrings.some(field => typeof payload[field] !== 'string')
    || !statuses.has(payload.status) || !Number.isInteger(payload.version)
    || !Array.isArray(payload.handoffs) || !Array.isArray(payload.visitors) || !Array.isArray(payload.patrol_windows)) {
    throw new ApiError('Phản hồi ca trực an ninh không đúng định dạng.', { code: 'ERR-INVALID-RESPONSE', correlationId });
  }
  payload.patrol_windows.forEach(item => assertSecurityPatrolWindow(item, correlationId));
  return payload;
}

function assertSecurityIncident(payload, correlationId = '') {
  const statuses = new Set(['NEW', 'TRIAGED', 'IN_PROGRESS', 'RESOLVED', 'CLOSED']);
  const severities = new Set(['LOW', 'MEDIUM', 'HIGH', 'CRITICAL']);
  const requiredStrings = ['id', 'building_id', 'code', 'incident_type', 'severity', 'status', 'title', 'description', 'occurred_at', 'reported_by_id'];
  if (!payload || requiredStrings.some(field => typeof payload[field] !== 'string')
    || !statuses.has(payload.status) || !severities.has(payload.severity)
    || !Number.isInteger(payload.version) || !Array.isArray(payload.escalations) || !Array.isArray(payload.evidence)) {
    throw new ApiError('Phản hồi sự cố an ninh không đúng định dạng.', { code: 'ERR-INVALID-RESPONSE', correlationId });
  }
  return payload;
}

function assertSecurityDashboard(payload, correlationId = '') {
  if (!payload || !Array.isArray(payload.shifts) || !Array.isArray(payload.exceptions) || !Array.isArray(payload.incidents)) {
    throw new ApiError('Phản hồi dashboard an ninh không đúng định dạng.', { code: 'ERR-INVALID-RESPONSE', correlationId });
  }
  payload.shifts.forEach(item => assertSecurityShift(item, correlationId));
  payload.exceptions.forEach(item => assertSecurityPatrolWindow(item, correlationId));
  payload.incidents.forEach(item => assertSecurityIncident(item, correlationId));
  return payload;
}

function assertSecurityPoints(payload, correlationId = '') {
  if (!Array.isArray(payload) || !payload.every(item => item && typeof item.id === 'string'
    && typeof item.code === 'string' && typeof item.name === 'string' && typeof item.building_id === 'string')) {
    throw new ApiError('Phản hồi điểm tuần tra không đúng định dạng.', { code: 'ERR-INVALID-RESPONSE', correlationId });
  }
  return payload;
}

function assertBillingAccountList(payload, correlationId = '') {
  if (!payload || !Array.isArray(payload.items) || !payload.items.every(item => item
    && typeof item.id === 'string' && typeof item.building_id === 'string' && typeof item.account_number === 'string')) {
    throw new ApiError('Phản hồi tài khoản thu phí không đúng định dạng.', { code: 'ERR-INVALID-RESPONSE', correlationId });
  }
  return payload;
}

function assertBillingPolicies(payload, correlationId = '') {
  const validVersion = value => value && typeof value.id === 'string' && Number.isInteger(value.version_number)
    && typeof value.effective_from === 'string' && Number.isInteger(value.unit_rate_vnd)
    && Number.isInteger(value.rounding_unit_vnd);
  if (!payload || !Array.isArray(payload.items) || !payload.items.every(item => item
    && typeof item.id === 'string' && typeof item.building_id === 'string' && typeof item.code === 'string'
    && Array.isArray(item.versions) && item.versions.every(validVersion))) {
    throw new ApiError('Phản hồi chính sách phí không đúng định dạng.', { code: 'ERR-INVALID-RESPONSE', correlationId });
  }
  return payload;
}

function assertBillingPeriods(payload, correlationId = '') {
  const valid = item => item && typeof item.id === 'string' && typeof item.building_id === 'string'
    && typeof item.period_key === 'string' && typeof item.cutoff_at === 'string' && Number.isInteger(item.version);
  if (!payload || !Array.isArray(payload.items) || !payload.items.every(valid)) {
    throw new ApiError('Phản hồi kỳ kế toán không đúng định dạng.', { code: 'ERR-INVALID-RESPONSE', correlationId });
  }
  return payload;
}

function assertBillingRuns(payload, correlationId = '') {
  const valid = item => item && typeof item.id === 'string' && typeof item.accounting_period_id === 'string'
    && typeof item.fee_policy_version_id === 'string' && typeof item.status === 'string'
    && Number.isInteger(item.retry_count) && Number.isInteger(item.version);
  if (!payload || !Array.isArray(payload.items) || !payload.items.every(valid)) {
    throw new ApiError('Phản hồi Billing Run không đúng định dạng.', { code: 'ERR-INVALID-RESPONSE', correlationId });
  }
  return payload;
}

function assertBillingInvoices(payload, correlationId = '') {
  const validItem = item => item && typeof item.id === 'string' && Number.isInteger(item.line_number)
    && typeof item.description === 'string' && Number.isInteger(item.amount_vnd);
  const valid = item => item && typeof item.id === 'string' && typeof item.invoice_number === 'string'
    && typeof item.status === 'string' && Number.isInteger(item.total_vnd) && Number.isInteger(item.outstanding_vnd)
    && Array.isArray(item.items) && item.items.every(validItem);
  if (!payload || !Array.isArray(payload.items) || !payload.items.every(valid)) {
    throw new ApiError('Phản hồi hóa đơn không đúng định dạng.', { code: 'ERR-INVALID-RESPONSE', correlationId });
  }
  return payload;
}

function assertBillingPayment(item, correlationId = '') {
  const statuses = new Set(['RECEIVED', 'ALLOCATING', 'PARTIALLY_ALLOCATED', 'ALLOCATED', 'UNMATCHED', 'OVERPAID', 'REVERSED']);
  if (!item || typeof item.id !== 'string' || (item.billing_account_id !== null && typeof item.billing_account_id !== 'string')
    || typeof item.accounting_period_id !== 'string' || typeof item.building_id !== 'string'
    || typeof item.source_reference !== 'string' || typeof item.receipt_number !== 'string'
    || !Number.isInteger(item.amount_vnd) || typeof item.received_at !== 'string' || !statuses.has(item.status)) {
    throw new ApiError('Phản hồi payment không đúng định dạng.', { code: 'ERR-INVALID-RESPONSE', correlationId });
  }
  return item;
}

function assertBillingPaymentList(payload, correlationId = '') {
  if (!payload || !Array.isArray(payload.items)) throw new ApiError('Phản hồi danh sách payment không đúng định dạng.', { code: 'ERR-INVALID-RESPONSE', correlationId });
  payload.items.forEach(item => assertBillingPayment(item, correlationId));
  return payload;
}

function assertUnmatchedPayments(payload, correlationId = '') {
  const statuses = new Set(['OPEN', 'RESOLVED', 'REFUNDED']);
  const valid = item => item && typeof item.id === 'string' && typeof item.payment_id === 'string'
    && typeof item.building_id === 'string' && Number.isInteger(item.amount_vnd) && typeof item.reason === 'string'
    && statuses.has(item.status) && typeof item.source_reference === 'string' && typeof item.receipt_number === 'string';
  if (!payload || !Array.isArray(payload.items) || !payload.items.every(valid)) {
    throw new ApiError('Phản hồi hàng đợi unmatched không đúng định dạng.', { code: 'ERR-INVALID-RESPONSE', correlationId });
  }
  return payload;
}

function assertOverpaymentCredits(payload, correlationId = '') {
  const valid = item => item && typeof item.id === 'string' && typeof item.billing_account_id === 'string'
    && typeof item.payment_id === 'string' && Number.isInteger(item.original_vnd) && Number.isInteger(item.remaining_vnd)
    && ['OPEN', 'EXHAUSTED', 'VOID'].includes(item.status);
  if (!payload || !Array.isArray(payload.items) || !payload.items.every(valid)) {
    throw new ApiError('Phản hồi Overpayment Credit không đúng định dạng.', { code: 'ERR-INVALID-RESPONSE', correlationId });
  }
  return payload;
}

function assertPaymentAllocationResult(payload, correlationId = '') {
  const validAllocation = item => item && typeof item.id === 'string' && typeof item.payment_id === 'string'
    && typeof item.billing_invoice_id === 'string' && Number.isInteger(item.amount_vnd);
  if (!payload || !Array.isArray(payload.allocations) || !payload.allocations.every(validAllocation)) {
    throw new ApiError('Phản hồi phân bổ payment không đúng định dạng.', { code: 'ERR-INVALID-RESPONSE', correlationId });
  }
  assertBillingPayment(payload.payment, correlationId);
  if (payload.overpayment_credit !== null) assertOverpaymentCredits({ items: [payload.overpayment_credit] }, correlationId);
  return payload;
}

function assertUnmatchedAutoMatchResult(payload, correlationId = '') {
  const validItem = item => item && ['unmatched_payment_id', 'payment_id', 'receipt_number', 'billing_account_id',
    'account_number', 'unit_number'].every(field => typeof item[field] === 'string')
    && Number.isInteger(item.amount_vnd) && Array.isArray(item.reasons);
  if (!payload || typeof payload.dry_run !== 'boolean' || !Number.isInteger(payload.scanned_count)
    || !Number.isInteger(payload.matched_count) || !Number.isInteger(payload.skipped_count)
    || !Array.isArray(payload.items) || !payload.items.every(validItem)) {
    throw new ApiError('Phản hồi tự động gắn tài khoản phí không đúng định dạng.', { code: 'ERR-INVALID-RESPONSE', correlationId });
  }
  return payload;
}

function assertNotification(item, correlationId = '') {
  const statuses = new Set(['PENDING', 'PROCESSING', 'RETRY_SCHEDULED', 'PUBLISHED', 'DEAD_LETTER']);
  if (!item || typeof item.id !== 'string' || typeof item.domain_event_id !== 'string'
    || typeof item.template_code !== 'string' || typeof item.template_snapshot !== 'object'
    || item.template_snapshot === null || !statuses.has(item.delivery_status)
    || typeof item.created_at !== 'string') {
    throw new ApiError('Phản hồi thông báo không đúng định dạng.', { code: 'ERR-INVALID-RESPONSE', correlationId });
  }
  return item;
}

function assertNotificationList(payload, correlationId = '') {
  if (!payload || !Array.isArray(payload.items)) {
    throw new ApiError('Phản hồi danh sách thông báo không đúng định dạng.', { code: 'ERR-INVALID-RESPONSE', correlationId });
  }
  payload.items.forEach(item => assertNotification(item, correlationId));
  return payload;
}

function assertOutboxEvent(item, correlationId = '') {
  const statuses = new Set(['PENDING', 'PROCESSING', 'RETRY_SCHEDULED', 'PUBLISHED', 'DEAD_LETTER']);
  if (!item || typeof item.id !== 'string' || typeof item.event_type !== 'string'
    || typeof item.resource_type !== 'string' || typeof item.resource_id !== 'string'
    || typeof item.correlation_id !== 'string' || !statuses.has(item.delivery_status)
    || !Number.isInteger(item.attempt_count) || typeof item.next_attempt_at !== 'string'
    || typeof item.created_at !== 'string') {
    throw new ApiError('Phản hồi sự kiện outbox không đúng định dạng.', { code: 'ERR-INVALID-RESPONSE', correlationId });
  }
  return item;
}

function assertOutboxEventList(payload, correlationId = '') {
  if (!payload || !Array.isArray(payload.items)) {
    throw new ApiError('Phản hồi danh sách outbox không đúng định dạng.', { code: 'ERR-INVALID-RESPONSE', correlationId });
  }
  payload.items.forEach(item => assertOutboxEvent(item, correlationId));
  return payload;
}

function assertDashboardView(payload, correlationId = '') {
  if (!payload || typeof payload.as_of !== 'string'
    || !Number.isInteger(payload.sla_overdue_count)
    || !Number.isInteger(payload.maintenance_due_count)
    || !Number.isInteger(payload.cleaning_rework_count)
    || !Number.isInteger(payload.open_incident_count)
    || !Number.isInteger(payload.ar_debt_vnd)) {
    throw new ApiError('Phản hồi Dashboard KPI không đúng định dạng.', { code: 'ERR-INVALID-RESPONSE', correlationId });
  }
  return payload;
}

const briefSnapshotMetrics = ['sla_overdue', 'maintenance_due', 'open_incidents', 'ar_debt'];
const briefWeeklyMetrics = ['weekly_cleaning_task_rework', 'weekly_cleaning_request_rework'];
const briefAdditionalMetrics = ['sla_overdue_rate', 'weekly_request_increase', 'weekly_debt_recovery', 'weekly_high_incidents'];
const briefRateMetrics = new Set(['sla_overdue_rate', 'weekly_debt_recovery']);
const dashboardSourceMetrics = new Set([
  ...briefSnapshotMetrics,
  ...briefWeeklyMetrics,
  ...briefAdditionalMetrics,
  'cleaning_rework',
  'ar_overdue',
]);

function assertDashboardDrillDownItem(item, correlationId = '') {
  if (!item || !dashboardSourceMetrics.has(item.metric)
    || typeof item.resource_type !== 'string' || typeof item.resource_id !== 'string'
    || typeof item.building_id !== 'string' || typeof item.reference !== 'string'
    || typeof item.title !== 'string' || typeof item.occurred_at !== 'string'
    || (item.amount_vnd !== null && item.amount_vnd !== undefined && !Number.isInteger(item.amount_vnd))) {
    throw new ApiError('Phản hồi chi tiết Drill-down không đúng định dạng.', { code: 'ERR-INVALID-RESPONSE', correlationId });
  }
  return item;
}

function assertDashboardDrillDownResponse(payload, correlationId = '') {
  if (!payload || typeof payload.as_of !== 'string' || !dashboardSourceMetrics.has(payload.metric) || !Array.isArray(payload.items)
    || (briefRateMetrics.has(payload.metric) && ![payload.numerator, payload.denominator]
      .every(value => typeof value === 'string' && /^\d+$/.test(value)))) {
    throw new ApiError('Phản hồi danh sách Drill-down không đúng định dạng.', { code: 'ERR-INVALID-RESPONSE', correlationId });
  }
  payload.items.forEach(item => assertDashboardDrillDownItem(item, correlationId));
  return payload;
}

function assertAuditEvent(item, correlationId = '') {
  if (!item || typeof item.id !== 'string' || typeof item.event_type !== 'string'
    || typeof item.action !== 'string' || typeof item.resource_type !== 'string'
    || typeof item.resource_id !== 'string' || typeof item.correlation_id !== 'string'
    || typeof item.created_at !== 'string') {
    throw new ApiError('Phản hồi sự kiện kiểm toán không đúng định dạng.', { code: 'ERR-INVALID-RESPONSE', correlationId });
  }
  return item;
}

function assertAuditEventList(payload, correlationId = '') {
  if (!payload || !Array.isArray(payload.items)) {
    throw new ApiError('Phản hồi danh sách sự kiện kiểm toán không đúng định dạng.', { code: 'ERR-INVALID-RESPONSE', correlationId });
  }
  payload.items.forEach(item => assertAuditEvent(item, correlationId));
  return payload;
}

function assertAssistantChatResponse(payload, correlationId = '') {
  if (!payload || typeof payload.reply !== 'string' || !payload.reply.trim()) {
    throw new ApiError('Phản hồi GreenAssistant không đúng định dạng.', {
      code: 'ERR-INVALID-RESPONSE', correlationId,
    });
  }
  return payload.reply;
}

export function createApiClient({
  baseUrl = DEFAULT_BASE_URL,
  fetchImpl = globalThis.fetch,
  onUnauthorized = () => {},
  correlationIdFactory = () => globalThis.crypto?.randomUUID?.(),
} = {}) {
  if (typeof fetchImpl !== 'function') throw new TypeError('fetchImpl must be a function');
  const apiBaseUrl = trimTrailingSlash(baseUrl);
  let accessToken = '';
  let sessionRevision = 0;

  const realtimeHub = createRealtimeHub({
    getUrl: () => `${apiBaseUrl}/realtime/events`,
    getToken: () => accessToken,
    getRevision: () => sessionRevision,
    fetchImpl,
  });

  const advanceSession = token => {
    accessToken = token;
    sessionRevision += 1;
    realtimeHub.resetSession();
  };
  const clearSession = () => advanceSession('');
  const staleSessionError = () => {
    const error = new Error('The authenticated request belongs to an inactive session scope.');
    error.name = 'AbortError';
    return error;
  };

  async function request(path, {
    method = 'GET', body, rawBody, contentType, extraHeaders = {}, signal,
    authenticated = true, idempotencyKey,
  } = {}) {
    if (body !== undefined && rawBody !== undefined) throw new TypeError('body and rawBody are mutually exclusive');
    const requestCorrelationId = correlationIdFactory?.() || '';
    const requestRevision = sessionRevision;
    const requestToken = accessToken;
    const headers = { Accept: 'application/json' };
    if (requestCorrelationId) headers['X-Correlation-ID'] = requestCorrelationId;
    if (body !== undefined) headers['Content-Type'] = 'application/json';
    if (rawBody !== undefined) headers['Content-Type'] = contentType || 'application/octet-stream';
    if (idempotencyKey) headers['Idempotency-Key'] = idempotencyKey;
    if (authenticated && requestToken) headers.Authorization = `Bearer ${requestToken}`;
    Object.assign(headers, extraHeaders);
    const requestBody = rawBody !== undefined
      ? rawBody
      : body === undefined ? undefined : JSON.stringify(body);

    let response;
    try {
      response = await fetchImpl(`${apiBaseUrl}${path}`, {
        method, headers, signal, body: requestBody,
      });
    } catch (cause) {
      if (authenticated && requestRevision !== sessionRevision) throw staleSessionError();
      if (cause?.name === 'AbortError') throw cause;
      throw new ApiError('Không thể kết nối máy chủ. Kiểm tra mạng rồi thử lại.', {
        code: 'ERR-NETWORK', correlationId: requestCorrelationId, cause,
      });
    }

    if (authenticated && requestRevision !== sessionRevision) throw staleSessionError();
    const payload = await readPayload(response);
    if (authenticated && requestRevision !== sessionRevision) throw staleSessionError();
    const responseCorrelationId = response.headers?.get?.('X-Correlation-ID') || requestCorrelationId;
    if (!response.ok) {
      const error = errorFromResponse(response, payload, responseCorrelationId);
      if (response.status === 401) {
        const isCurrentSession = requestRevision === sessionRevision && requestToken === accessToken;
        if (isCurrentSession && requestToken) {
          clearSession();
          onUnauthorized(error);
        }
      }
      throw error;
    }
    return { payload, correlationId: responseCorrelationId };
  }

  async function getParcelEvidenceLink(parcelId, attachmentId, { signal } = {}) {
    if (!parcelId || !attachmentId) throw new TypeError('parcelId and attachmentId are required');
    const result = await request(`/parcels/${encodeURIComponent(parcelId)}/evidence/${encodeURIComponent(attachmentId)}/signed-link`, { signal });
    if (!result.payload || typeof result.payload.url !== 'string' || typeof result.payload.expires_at !== 'string') {
      throw new ApiError('Phản hồi liên kết bằng chứng bưu phẩm không đúng định dạng.', {
        code: 'ERR-INVALID-RESPONSE', correlationId: result.correlationId,
      });
    }
    return result.payload;
  }

  async function downloadFile(target, { signal, fallbackFilename = 'download.csv', body } = {}) {
    const requestCorrelationId = correlationIdFactory?.() || '';
    const requestRevision = sessionRevision;
    const requestToken = accessToken;
    const headers = { Accept: 'text/csv, application/octet-stream' };
    if (body) headers['Content-Type'] = 'application/json';
    if (requestCorrelationId) headers['X-Correlation-ID'] = requestCorrelationId;
    if (requestToken) headers.Authorization = `Bearer ${requestToken}`;
    const url = /^https?:\/\//i.test(target)
      ? target
      : target.startsWith('/api/v1/')
        ? (/^https?:\/\//i.test(apiBaseUrl) ? new URL(target, new URL(apiBaseUrl).origin).toString() : target)
        : `${apiBaseUrl}${target}`;
    let response;
    try {
      response = await fetchImpl(url, { method: body ? 'POST' : 'GET', headers, signal, ...(body ? { body: JSON.stringify(body) } : {}) });
    } catch (cause) {
      if (requestRevision !== sessionRevision) throw staleSessionError();
      if (cause?.name === 'AbortError') throw cause;
      throw new ApiError('Không thể tải tệp. Kiểm tra kết nối rồi thử lại.', {
        code: 'ERR-NETWORK', correlationId: requestCorrelationId, cause,
      });
    }
    if (requestRevision !== sessionRevision) throw staleSessionError();
    const responseCorrelationId = response.headers?.get?.('X-Correlation-ID') || requestCorrelationId;
    if (!response.ok) {
      const payload = await readPayload(response);
      const error = errorFromResponse(response, payload, responseCorrelationId);
      if (response.status === 401 && requestRevision === sessionRevision && requestToken === accessToken && requestToken) {
        clearSession();
        onUnauthorized(error);
      }
      throw error;
    }
    if (typeof response.blob !== 'function') {
      throw new ApiError('Máy chủ trả về nội dung tải xuống không hợp lệ.', {
        code: 'ERR-INVALID-RESPONSE', correlationId: responseCorrelationId,
      });
    }
    const blob = await response.blob();
    if (requestRevision !== sessionRevision) throw staleSessionError();
    const disposition = response.headers?.get?.('content-disposition') || '';
    const encodedName = disposition.match(/filename\*=UTF-8''([^;]+)/i)?.[1];
    const plainName = disposition.match(/filename="?([^";]+)"?/i)?.[1];
    let filename = fallbackFilename;
    try { if (encodedName) filename = decodeURIComponent(encodedName); else if (plainName) filename = plainName; } catch { /* keep the safe fallback */ }
    return {
      blob,
      filename,
      contentType: response.headers?.get?.('content-type') || blob.type || 'application/octet-stream',
      correlationId: responseCorrelationId,
    };
  }

  return {
    async acceptInvitation(identifier, token, password, { signal } = {}) {
      const result = await request(`/portal/invitations/${encodeURIComponent(identifier)}/accept`, { method: 'POST', body: { token, password }, signal });
      return result.payload;
    },
    async downloadOperationalReport(identifier, { signal } = {}) {
      return downloadFile(`/portal/control/reports/${encodeURIComponent(identifier)}/download`, { signal, fallbackFilename: 'bao-cao.json' });
    },
    async downloadDocumentBundle(documentIds, unitId, { signal } = {}) {
      return downloadFile('/portal/control/documents/bundle', { signal, fallbackFilename: 'ho-so.zip', body: { document_ids: documentIds, unit_id: unitId || null } });
    },
    async summarizeCommunitySurvey(contentId, buildingId, { signal } = {}) {
      const query = buildingId ? `?${new URLSearchParams({ building_id: buildingId })}` : '';
      const { payload, correlationId } = await request(`/ai/community/${encodeURIComponent(contentId)}/summarize-responses${query}`,
        { method: 'POST', signal });
      if (!['MODEL', 'RULES', 'INSUFFICIENT'].includes(payload?.mode) || !Number.isInteger(payload.responses)
        || !Number.isInteger(payload.comments) || !Array.isArray(payload.options) || !Array.isArray(payload.topics)
        || !Array.isArray(payload.representatives) || !payload.tones) {
        throw new ApiError('Không đọc được bản tổng hợp khảo sát.', { code: 'ERR-INVALID-RESPONSE', correlationId });
      }
      return payload;
    },

    async portalGet(path, params = {}, { signal } = {}) {
      if (!/^\/[a-z0-9/_-]+$/.test(path)) throw new TypeError('Invalid portal path');
      const query = new URLSearchParams(Object.entries(params).filter(([, value]) => value !== undefined && value !== null && value !== '').map(([key, value]) => [key, String(value)]));
      const result = await request(`/portal${path}${query.size ? `?${query}` : ''}`, { signal });
      if (!result.payload || typeof result.payload !== 'object') throw new ApiError('Không đọc được dữ liệu cổng cư dân.', { code: 'ERR-INVALID-RESPONSE', correlationId: result.correlationId });
      return result.payload;
    },

    async supportChat(path, { body, before, after, params, idempotencyKey, signal } = {}) {
      if (!/^\/[a-z0-9/-]+$/.test(path)) throw new TypeError('Invalid support chat path');
      const search = new URLSearchParams();
      if (before !== undefined && before !== null) search.set('before', String(before));
      if (after !== undefined && after !== null) search.set('after', String(after));
      if (params && typeof params === 'object') {
        for (const [key, value] of Object.entries(params)) {
          if (value !== undefined && value !== null && value !== '') {
            search.set(key, String(value));
          }
        }
      }
      const query = search.size ? `?${search}` : '';
      const { payload, correlationId } = await request(`/support-chat${path}${query}`, {
        method: body === undefined ? 'GET' : 'POST',
        body,
        idempotencyKey,
        signal,
      });
      if (!payload || typeof payload !== 'object') {
        throw new ApiError('Không đọc được dữ liệu hỗ trợ trực tiếp.', { code: 'ERR-INVALID-RESPONSE', correlationId });
      }
      return payload;
    },

    async uploadSupportChatImage(side, {
      unitId,
      chatId,
      clientMessageId,
      caption = '',
      file,
    }, { idempotencyKey, signal } = {}) {
      if (!['resident', 'staff'].includes(side)) throw new TypeError('Invalid support chat side');
      if (!file || !clientMessageId) throw new TypeError('file and clientMessageId are required');
      if (!idempotencyKey || !String(idempotencyKey).trim()) {
        throw new TypeError('idempotencyKey is required when uploading support chat image');
      }
      const search = new URLSearchParams({ client_message_id: String(clientMessageId) });
      let endpoint;
      if (side === 'resident') {
        if (!unitId) throw new TypeError('unitId is required for resident support chat image');
        search.set('unit_id', String(unitId));
        if (chatId) search.set('chat_id', String(chatId));
        endpoint = `/support-chat/resident/attachments?${search}`;
      } else {
        if (!chatId) throw new TypeError('chatId is required for staff support chat image');
        endpoint = `/support-chat/staff/conversations/${encodeURIComponent(chatId)}/attachments?${search}`;
      }
      const defaultExtension = file.type === 'image/jpeg' ? '.jpg' : '.png';
      const extraHeaders = {
        'X-File-Name': encodeURIComponent(file.name || `hinh-anh-ho-tro${defaultExtension}`),
      };
      const trimmedCaption = String(caption || '').trim();
      if (trimmedCaption) {
        extraHeaders['X-Message-Caption'] = encodeURIComponent(trimmedCaption);
      }
      const { payload, correlationId } = await request(endpoint, {
        method: 'POST',
        rawBody: file,
        contentType: file.type || 'application/octet-stream',
        extraHeaders,
        idempotencyKey: String(idempotencyKey).trim(),
        signal,
      });
      if (!payload || typeof payload.chat_id !== 'string' || !Number.isInteger(payload.sequence)) {
        throw new ApiError('Máy chủ trả về kết quả gửi ảnh không hợp lệ.', {
          code: 'ERR-INVALID-RESPONSE',
          correlationId,
        });
      }
      return payload;
    },

    async downloadSupportChatAttachment(side, chatId, sequence, { signal } = {}) {
      if (!['resident', 'staff'].includes(side)) throw new TypeError('Invalid support chat side');
      if (!chatId || !Number.isInteger(Number(sequence)) || Number(sequence) < 1) {
        throw new TypeError('chatId and positive sequence are required');
      }
      return downloadFile(
        `/support-chat/${side}/conversations/${encodeURIComponent(chatId)}/messages/${encodeURIComponent(sequence)}/attachment`,
        { signal, fallbackFilename: 'hinh-anh-ho-tro' },
      );
    },

    async linkSupportChatServiceRequest(chatId, { serviceRequestId, imageSequences = [] }, { idempotencyKey, signal } = {}) {
      if (!chatId || !serviceRequestId) throw new TypeError('chatId and serviceRequestId are required');
      if (!idempotencyKey || !String(idempotencyKey).trim()) {
        throw new TypeError('idempotencyKey is required when linking support chat to service request');
      }
      const { payload, correlationId } = await request(
        `/support-chat/staff/conversations/${encodeURIComponent(chatId)}/link-service-request`,
        {
          method: 'POST',
          body: {
            service_request_id: serviceRequestId,
            image_sequences: Array.isArray(imageSequences) ? imageSequences : [],
          },
          idempotencyKey: String(idempotencyKey).trim(),
          signal,
        },
      );
      if (
        !payload
        || typeof payload.chat_id !== 'string'
        || typeof payload.service_request_id !== 'string'
        || typeof payload.service_request_code !== 'string'
        || !Number.isInteger(payload.transferred_count)
      ) {
        throw new ApiError('Máy chủ trả về kết quả liên kết yêu cầu dịch vụ không hợp lệ.', {
          code: 'ERR-INVALID-RESPONSE',
          correlationId,
        });
      }
      return payload;
    },

    async submitSupportChatCsat(chatId, { score, comment = '' }, { signal } = {}) {
      if (!chatId || !Number.isInteger(score) || score < 1 || score > 5) {
        throw new TypeError('chatId and score between 1 and 5 are required');
      }
      const trimmedComment = typeof comment === 'string' ? comment.trim() : '';
      const { payload, correlationId } = await request(
        `/support-chat/resident/conversations/${encodeURIComponent(chatId)}/csat`,
        {
          method: 'POST',
          body: {
            score,
            comment: trimmedComment || null,
          },
          signal,
        },
      );
      if (!payload || typeof payload.chat_id !== 'string' || !Number.isInteger(payload.csat_score)) {
        throw new ApiError('Máy chủ trả về kết quả đánh giá không hợp lệ.', {
          code: 'ERR-INVALID-RESPONSE',
          correlationId,
        });
      }
      return payload;
    },

    async getLeaseCheckOptions(dossierId, { signal } = {}) {
      const { payload, correlationId } = await request(`/ai/dossiers/${encodeURIComponent(dossierId)}/preflight-check`, { signal });
      if (typeof payload?.enabled !== 'boolean' || !Array.isArray(payload.documents)
        || !payload.documents.every(item => typeof item?.id === 'string' && typeof item.title === 'string'
          && Number.isInteger(item.content_version) && item.content_version > 0)) {
        throw new ApiError('Không đọc được danh sách ảnh hợp đồng.', { code: 'ERR-INVALID-RESPONSE', correlationId });
      }
      return payload;
    },

    async checkLeaseDocument(dossierId, documentId, expectedVersion, { signal } = {}) {
      const { payload, correlationId } = await request(`/ai/dossiers/${encodeURIComponent(dossierId)}/preflight-check`, {
        method: 'POST', body: { document_id: documentId, expected_dossier_version: expectedVersion }, signal,
      });
      const fields = ['valid_from', 'valid_to'];
      const validDate = value => value === null || (typeof value === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(value));
      if (payload?.dossier_id !== dossierId || payload.document_id !== documentId || payload.dossier_version !== expectedVersion
        || ![null, 'IMAGE_UNREADABLE', 'DOCUMENT_NOT_CONFIRMED', 'INVALID_DATES'].includes(payload.reason)
        || !Array.isArray(payload.checks) || payload.checks.length !== fields.length
        || !fields.every(field => payload.checks.some(check => check?.field === field
          && ['MATCH', 'MISMATCH', 'MISSING', 'UNREADABLE'].includes(check.status)
          && validDate(check.declared) && validDate(check.observed)))) {
        throw new ApiError('Không đọc được kết quả kiểm tra hợp đồng.', { code: 'ERR-INVALID-RESPONSE', correlationId });
      }
      return payload;
    },

    async lookupPerson(body, { signal } = {}) {
      let result;
      try {
        result = await request('/portal/property/persons/search', { method: 'POST', body, signal });
      } catch (error) {
        if (error.code !== 'ERR-NOTFOUND') throw error;
        throw new ApiError('Dịch vụ tra cứu hồ sơ chưa được nạp trên máy chủ.', {
          code: 'ERR-PERSON-LOOKUP-UNAVAILABLE', status: error.status, correlationId: error.correlationId,
        });
      }
      if (!Array.isArray(result.payload?.items)) {
        throw new ApiError('Không đọc được dữ liệu cổng cư dân.', { code: 'ERR-INVALID-RESPONSE', correlationId: result.correlationId });
      }
      return result.payload;
    },

    async lookupUnits({ code, building_id, building_code, status, floor, has_owner, include_summary, prefix, page, page_size } = {}, { signal } = {}) {
      const query = new URLSearchParams();
      if (code) query.set('code', code);
      if (building_id) query.set('building_id', building_id);
      if (building_code) query.set('building_code', building_code);
      if (status) query.set('status', status);
      if (floor !== undefined && floor !== null && floor !== '') query.set('floor', String(floor));
      if (has_owner === true || has_owner === false) query.set('has_owner', String(has_owner));
      if (include_summary) query.set('include_summary', 'true');
      if (prefix) query.set('prefix', 'true');
      if (page) query.set('page', String(page));
      if (page_size) query.set('page_size', String(page_size));
      const qs = query.toString();
      const result = await request('/units/search' + (qs ? `?${qs}` : ''), { signal });
      if (!Array.isArray(result.payload?.items)) {
        throw new ApiError('Không đọc được kết quả tra cứu căn hộ.', { code: 'ERR-INVALID-RESPONSE', correlationId: result.correlationId });
      }
      return result.payload;
    },

    async portalCommand(path, body, { idempotencyKey, signal } = {}) {
      if (!/^\/[a-z0-9/-]+$/.test(path) || !idempotencyKey) throw new TypeError('Portal path and idempotencyKey are required');
      const result = await request(`/portal${path}`, { method: 'POST', body, idempotencyKey, signal });
      return result.payload;
    },

    async uploadPortalDocument(file, params, { idempotencyKey, signal } = {}) {
      const query = new URLSearchParams(Object.entries(params).filter(([, v]) => v !== undefined && v !== null && v !== '').map(([k, v]) => [k, String(v)]));
      const result = await request(`/portal/documents?${query}`, { method: 'POST', rawBody: file,
        contentType: file.type, extraHeaders: { 'X-File-Name': encodeURIComponent(file.name) }, idempotencyKey, signal });
      return result.payload;
    },

    async uploadPortalContentImage(identifier, file, { expected_version, alt }, { idempotencyKey, signal }) {
      const query = new URLSearchParams({ expected_version, alt });
      const result = await request(`/portal/content/${encodeURIComponent(identifier)}/image?${query}`, {
        method: 'POST', rawBody: file, contentType: file.type, idempotencyKey, signal,
      });
      return result.payload;
    },

    async downloadPortalContentImage(identifier, unitId, { signal } = {}) {
      const query = unitId ? `?${new URLSearchParams({ unit_id: unitId })}` : '';
      return downloadFile(`/portal/content/${encodeURIComponent(identifier)}/image${query}`, { signal, fallbackFilename: 'anh-bia' });
    },

    async downloadInvoice(invoiceId, unitId, { fileFormat = 'docx', signal } = {}) {
      const query = new URLSearchParams({ unit_id: unitId });
      if (fileFormat !== 'docx') query.set('file_format', fileFormat);
      return downloadFile(`/portal/invoices/${encodeURIComponent(invoiceId)}/download?${query}`, {
        signal, fallbackFilename: fileFormat === 'docx' ? 'bang-doi-chieu.docx' : `hoa-don-dien-tu.${fileFormat}`,
      });
    },
    async exportFinanceAr({ buildingId = '', bucket = '', fileFormat = 'xlsx', outstandingOnly = true, asOf = '', signal } = {}) {
      const ext = fileFormat === 'csv' ? 'csv' : 'xlsx';
      const query = new URLSearchParams({ file_format: ext });
      if (buildingId) query.set('building_id', buildingId);
      if (bucket) query.set('bucket', bucket);
      if (asOf) query.set('as_of', asOf);
      if (outstandingOnly === false) query.set('outstanding_only', 'false');
      return downloadFile(`/portal/finance/ar/export?${query}`, {
        signal, fallbackFilename: `Bao-cao-tuoi-no-AR.${ext}`,
      });
    },
    async downloadPortalDocument(identifier, unitId, { signal } = {}) {
      const query = new URLSearchParams(unitId ? { unit_id: unitId } : {});
      const linked = await request(`/portal/documents/${encodeURIComponent(identifier)}/signed-link?${query}`, { signal });
      query.set('token', linked.payload.token);
      return downloadFile(`/portal/documents/${encodeURIComponent(identifier)}/download?${query}`, { signal, fallbackFilename: 'tai-lieu' });
    },

    async logoutAllSessions({ signal } = {}) {
      await request('/auth/logout-all', { method: 'POST', signal });
      clearSession();
    },

    async requestAccountRecovery(username, { signal } = {}) {
      const result = await request('/auth/recovery/request', { method: 'POST', body: { username }, authenticated: false, signal });
      return result.payload;
    },

    async completeAccountRecovery(values, { signal } = {}) {
      const result = await request('/auth/recovery/complete', { method: 'POST', body: values, authenticated: false, signal });
      return result.payload;
    },

    async verifyAccountRecovery(identifier, values, { signal } = {}) {
      const result = await request(`/portal/recovery-requests/${encodeURIComponent(identifier)}/verify`, { method: 'POST', body: values, signal });
      return result.payload;
    },

    async supportAssistant(values, { signal, idempotencyKey } = {}) {
      const result = await request('/portal/assistant/support', { method: 'POST', body: values, signal, idempotencyKey });
      return result.payload;
    },

    async converseAssistantWorkflow(values, { signal } = {}) {
      const queryText = typeof values?.query === 'string' ? values.query.trim() : '';
      if (!queryText) throw new TypeError('query must be a non-empty string');
      const result = await request('/portal/assistant/workflow', {
        method: 'POST',
        body: { ...values, query: queryText },
        signal,
      });
      if (!result.payload || typeof result.payload.reply !== 'string' || !Array.isArray(result.payload.citations)) {
        throw new ApiError('Backend trả về phản hồi không hợp lệ.', {
          code: 'ERR-INVALID-RESPONSE',
          correlationId: result.correlationId,
        });
      }
      return result.payload;
    },

    async streamAssistantWorkflow(values, { signal, onEvent } = {}) {
      const queryText = typeof values?.query === 'string' ? values.query.trim() : '';
      if (!queryText) throw new TypeError('query must be a non-empty string');
      const requestCorrelationId = correlationIdFactory?.() || '';
      const requestRevision = sessionRevision;
      const requestToken = accessToken;
      const headers = {
        Accept: 'text/event-stream',
        'Content-Type': 'application/json',
      };
      if (requestCorrelationId) headers['X-Correlation-ID'] = requestCorrelationId;
      if (requestToken) headers.Authorization = `Bearer ${requestToken}`;

      let response;
      try {
        response = await fetchImpl(`${apiBaseUrl}/portal/assistant/workflow/stream`, {
          method: 'POST',
          headers,
          signal,
          body: JSON.stringify({ ...values, query: queryText }),
        });
      } catch (cause) {
        if (requestRevision !== sessionRevision) throw staleSessionError();
        if (cause?.name === 'AbortError') throw cause;
        throw new ApiError('Không thể kết nối máy chủ. Kiểm tra mạng rồi thử lại.', {
          code: 'ERR-NETWORK', correlationId: requestCorrelationId, cause,
        });
      }

      if (requestRevision !== sessionRevision) throw staleSessionError();
      const responseCorrelationId = response.headers?.get?.('X-Correlation-ID') || requestCorrelationId;
      if (!response.ok) {
        const payload = await readPayload(response);
        const error = errorFromResponse(response, payload, responseCorrelationId);
        if (response.status === 401 && requestRevision === sessionRevision && requestToken === accessToken && requestToken) {
          clearSession();
          onUnauthorized(error);
        }
        throw error;
      }

      let finishPayload = null;
      const processBlock = block => {
        const trimmed = block.trim();
        if (!trimmed) return;
        let eventName = 'message';
        const dataLines = [];
        for (const line of trimmed.split('\n')) {
          if (line.startsWith('event:')) eventName = line.slice(6).trim();
          else if (line.startsWith('data:')) dataLines.push(line.slice(5).trimStart());
        }
        if (!dataLines.length) return;
        const parsed = JSON.parse(dataLines.join('\n'));
        if (eventName === 'finish') finishPayload = parsed;
        if (typeof onEvent === 'function') onEvent({ event: eventName, data: parsed });
      };

      if (typeof response.body?.getReader === 'function') {
        const reader = response.body.getReader();
        const decoder = new TextDecoder();
        let buffer = '';
        while (true) {
          const { value, done } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, '\n');
          let boundary = buffer.indexOf('\n\n');
          while (boundary !== -1) {
            const frame = buffer.slice(0, boundary);
            buffer = buffer.slice(boundary + 2);
            processBlock(frame);
            boundary = buffer.indexOf('\n\n');
          }
        }
        buffer += decoder.decode().replace(/\r\n/g, '\n');
        if (buffer.trim()) {
          for (const frame of buffer.split('\n\n')) processBlock(frame);
        }
      } else if (typeof response.text === 'function') {
        const fullText = (await response.text()).replace(/\r\n/g, '\n');
        for (const frame of fullText.split('\n\n')) processBlock(frame);
      }

      if (requestRevision !== sessionRevision) throw staleSessionError();
      if (!finishPayload || typeof finishPayload.reply !== 'string' || !Array.isArray(finishPayload.citations)) {
        throw new ApiError('Luồng phản hồi trực tuyến kết thúc không hợp lệ.', {
          code: 'ERR-INVALID-RESPONSE', correlationId: responseCorrelationId,
        });
      }
      return finishPayload;
    },

    async resumeAssistantWorkflow(values, { signal, idempotencyKey } = {}) {
      if (!values?.conversation_id || !values?.checkpoint_id || !['APPROVE', 'CANCEL'].includes(values?.decision)) {
        throw new TypeError('conversation_id, checkpoint_id, and decision are required');
      }
      const key = idempotencyKey || `wf-resume-${crypto.randomUUID()}`;
      const result = await request('/portal/assistant/workflow/resume', {
        method: 'POST',
        body: values,
        signal,
        idempotencyKey: key,
      });
      if (!result.payload || typeof result.payload.reply !== 'string' || typeof result.payload.checkpoint?.status !== 'string') {
        throw new ApiError('Phản hồi xác nhận đề xuất không hợp lệ.', {
          code: 'ERR-INVALID-RESPONSE', correlationId: result.correlationId,
        });
      }
      return result.payload;
    },

    async chatAssistant(message, { signal } = {}) {
      if (typeof message !== 'string' || !message.trim()) throw new TypeError('message must be a non-empty string');
      const result = await request('/assistant/chat', {
        method: 'POST',
        body: { message: message.trim() },
        signal,
      });
      return assertAssistantChatResponse(result.payload, result.correlationId);
    },

    async authenticate(username, password, { signal } = {}) {
      clearSession();
      const login = await request('/auth/login', {
        method: 'POST', body: { username, password }, signal, authenticated: false,
      });
      const issuedToken = login.payload?.access_token;
      if (typeof issuedToken !== 'string' || !issuedToken) {
        throw new ApiError('Phản hồi đăng nhập không có phiên hợp lệ.', {
          code: 'ERR-INVALID-RESPONSE', correlationId: login.correlationId,
        });
      }
      advanceSession(issuedToken);
      try {
        const me = await request('/auth/me', { signal });
        return assertUserInfo(me.payload, me.correlationId);
      } catch (error) {
        clearSession();
        throw error;
      }
    },

    async logoutCurrentSession({ signal } = {}) {
      if (!accessToken) {
        clearSession();
        return false;
      }
      let revoked = false;
      try {
        await request('/auth/logout', { method: 'POST', signal });
        revoked = true;
      } catch (error) {
        if (error?.status === 401) revoked = true;
      } finally {
        clearSession();
      }
      return revoked;
    },

    async changePassword(currentPassword, newPassword, { signal } = {}) {
      if (typeof currentPassword !== 'string' || typeof newPassword !== 'string') {
        throw new TypeError('currentPassword and newPassword must be strings');
      }
      await request('/auth/change-password', {
        method: 'POST',
        body: { current_password: currentPassword, new_password: newPassword },
        signal,
      });
      clearSession();
    },

    async switchSite(siteId, { signal } = {}) {
      // Invalidate every request started in the old site before switching.
      sessionRevision += 1;
      const switched = await request('/auth/switch-site', {
        method: 'POST', body: { site_id: siteId }, signal,
      });
      const issuedToken = switched.payload?.access_token;
      if (typeof issuedToken !== 'string' || !issuedToken) {
        throw new ApiError('Phản hồi đổi site không có phiên hợp lệ.', {
          code: 'ERR-INVALID-RESPONSE', correlationId: switched.correlationId,
        });
      }
      advanceSession(issuedToken);
      try {
        const me = await request('/auth/me', { signal });
        return assertUserInfo(me.payload, me.correlationId);
      } catch (error) {
        clearSession();
        throw error;
      }
    },

    async listParcels({ status, buildingId, page = 1, page_size = 50, signal } = {}) {
      const query = new URLSearchParams({ page: String(page), page_size: String(page_size) });
      if (status) query.set('status', status);
      if (buildingId) query.set('building_id', buildingId);
      const result = await request(`/parcels?${query}`, { signal });
      return assertParcelList(result.payload, result.correlationId);
    },

    async getParcel(parcelId, { signal } = {}) {
      if (!parcelId) throw new TypeError('parcelId is required');
      const result = await request(`/parcels/${encodeURIComponent(parcelId)}`, { signal });
      return assertParcel(result.payload, result.correlationId);
    },

    async getParcelLabelOptions({ signal } = {}) {
      const { payload, correlationId } = await request('/ai/parcels/extract-label', { signal });
      if (typeof payload?.enabled !== 'boolean' || !Array.isArray(payload.buildings)
        || !payload.buildings.every(item => ['id', 'code', 'name'].every(field => typeof item?.[field] === 'string'))) {
        throw new ApiError('Không thể đọc danh sách tòa nhà để quét tem.', { code: 'ERR-INVALID-RESPONSE', correlationId });
      }
      return payload;
    },

    async extractParcelLabel(buildingId, file, { signal } = {}) {
      if (!buildingId || !file) throw new TypeError('buildingId and an image are required');
      const query = new URLSearchParams({ building_id: buildingId });
      const { payload, correlationId } = await request(`/ai/parcels/extract-label?${query}`, {
        method: 'POST', rawBody: file, contentType: file.type, signal,
      });
      const isNullableText = value => value === null || typeof value === 'string';
      if (!payload?.label || !['carrier_name', 'carrier_reference', 'recipient_name', 'phone_digits', 'unit_hint']
        .every(field => isNullableText(payload.label[field])) || !Array.isArray(payload.candidates) || payload.candidates.length > 3
        || !payload.candidates.every(item => item && typeof item.unit_id === 'string' && typeof item.unit_number === 'string'
          && isNullableText(item.recipient_person_id) && isNullableText(item.recipient_name) && Array.isArray(item.reasons)
          && item.reasons.every(reason => ['UNIT_CODE', 'PHONE', 'PHONE_SUFFIX', 'NAME'].includes(reason)))) {
        throw new ApiError('Kết quả đọc tem không đúng định dạng.', { code: 'ERR-INVALID-RESPONSE', correlationId });
      }
      return payload;
    },

    async createParcel(values, { idempotencyKey, signal } = {}) {
      if (typeof idempotencyKey !== 'string' || !idempotencyKey.trim()) {
        throw new TypeError('idempotencyKey is required when receiving a parcel');
      }
      const body = {
        building_id: values?.building_id,
        unit_id: values?.unit_id,
        recipient_person_id: values?.recipient_person_id || null,
        parcel_code: values?.parcel_code,
        carrier_reference: values?.carrier_reference || null,
        recipient_name_snapshot: values?.recipient_name_snapshot,
        recipient_contact_snapshot: values?.recipient_contact_snapshot || null,
        storage_location: values?.storage_location || null,
        pin: values?.pin,
      };
      if (values?.received_at) body.received_at = values.received_at;
      const result = await request('/parcels', {
        method: 'POST', signal, idempotencyKey: idempotencyKey.trim(), body,
      });
      return assertParcel(result.payload, result.correlationId);
    },

    async markParcelReady(parcelId, expectedVersion, { idempotencyKey, signal } = {}) {
      if (!parcelId) throw new TypeError('parcelId is required');
      if (typeof idempotencyKey !== 'string' || !idempotencyKey.trim()) {
        throw new TypeError('idempotencyKey is required when marking a parcel ready');
      }
      const result = await request(`/parcels/${encodeURIComponent(parcelId)}/ready`, {
        method: 'POST', signal, idempotencyKey: idempotencyKey.trim(),
        body: { expected_version: expectedVersion },
      });
      return assertParcel(result.payload, result.correlationId);
    },

    async handoverParcel(parcelId, values, { idempotencyKey, signal } = {}) {
      if (!parcelId) throw new TypeError('parcelId is required');
      if (typeof idempotencyKey !== 'string' || !idempotencyKey.trim()) {
        throw new TypeError('idempotencyKey is required when handing over a parcel');
      }
      const result = await request(`/parcels/${encodeURIComponent(parcelId)}/handover`, {
        method: 'POST', signal, idempotencyKey: idempotencyKey.trim(), body: {
          expected_version: values?.expected_version,
          pin: values?.pin,
        },
      });
      return assertParcel(result.payload, result.correlationId);
    },

    async recordParcelException(parcelId, values, { idempotencyKey, signal } = {}) {
      if (!parcelId) throw new TypeError('parcelId is required');
      if (typeof idempotencyKey !== 'string' || !idempotencyKey.trim()) {
        throw new TypeError('idempotencyKey is required when recording a parcel exception');
      }
      const result = await request(`/parcels/${encodeURIComponent(parcelId)}/exception`, {
        method: 'POST', signal, idempotencyKey: idempotencyKey.trim(), body: {
          expected_version: values?.expected_version,
          status: values?.status,
          reason: values?.reason,
        },
      });
      return assertParcel(result.payload, result.correlationId);
    },

    async getParcelCase(parcelId, { signal } = {}) {
      if (!parcelId) throw new TypeError('parcelId is required');
      const result = await request(`/parcels/${encodeURIComponent(parcelId)}/case`, { signal });
      return assertParcelCase(result.payload, result.correlationId);
    },

    async openParcelCase(parcelId, reason, { idempotencyKey, signal } = {}) {
      if (!parcelId) throw new TypeError('parcelId is required');
      if (typeof idempotencyKey !== 'string' || !idempotencyKey.trim()) {
        throw new TypeError('idempotencyKey is required when opening a parcel case');
      }
      const result = await request(`/parcels/${encodeURIComponent(parcelId)}/case`, {
        method: 'POST', signal, idempotencyKey: idempotencyKey.trim(), body: { reason },
      });
      return assertParcelCase(result.payload, result.correlationId);
    },

    async getParcelIncident(parcelId, { signal } = {}) {
      if (!parcelId) throw new TypeError('parcelId is required');
      const result = await request(`/parcels/${encodeURIComponent(parcelId)}/incident`, { signal });
      return assertParcelIncident(result.payload, result.correlationId);
    },

    async linkParcelIncident(parcelId, values, { idempotencyKey, signal } = {}) {
      if (!parcelId) throw new TypeError('parcelId is required');
      if (typeof idempotencyKey !== 'string' || !idempotencyKey.trim()) {
        throw new TypeError('idempotencyKey is required when linking a parcel incident');
      }
      const reason = typeof values?.reason === 'string' ? values.reason.trim() : '';
      const body = { incident_id: values?.incident_id };
      if (reason) body.reason = reason;
      const result = await request(`/parcels/${encodeURIComponent(parcelId)}/incident-link`, {
        method: 'POST', signal, idempotencyKey: idempotencyKey.trim(), body,
      });
      return assertParcelIncident(result.payload, result.correlationId);
    },

    async listParcelEvidence(parcelId, { signal } = {}) {
      if (!parcelId) throw new TypeError('parcelId is required');
      const result = await request(`/parcels/${encodeURIComponent(parcelId)}/evidence`, { signal });
      return assertParcelEvidenceList(result.payload, result.correlationId);
    },

    async uploadParcelEvidence(parcelId, rawBody, { idempotencyKey, fileName, contentType, signal } = {}) {
      if (!parcelId) throw new TypeError('parcelId is required');
      if (typeof idempotencyKey !== 'string' || !idempotencyKey.trim()) {
        throw new TypeError('idempotencyKey is required when uploading parcel evidence');
      }
      const extraHeaders = {};
      if (fileName) extraHeaders['X-File-Name'] = fileName;
      const result = await request(`/parcels/${encodeURIComponent(parcelId)}/evidence`, {
        method: 'POST', signal, rawBody, contentType: contentType || 'application/octet-stream',
        extraHeaders, idempotencyKey: idempotencyKey.trim(),
      });
      return assertParcelEvidence(result.payload, result.correlationId);
    },

    async getParcelEvidenceLink(parcelId, attachmentId, { signal } = {}) {
      return getParcelEvidenceLink(parcelId, attachmentId, { signal });
    },

    async downloadParcelEvidence(parcelId, attachmentId, { signal } = {}) {
      if (!parcelId || !attachmentId) throw new TypeError('parcelId and attachmentId are required');
      const signed = await getParcelEvidenceLink(parcelId, attachmentId, { signal });
      const requestCorrelationId = correlationIdFactory?.() || '';
      const requestRevision = sessionRevision;
      const requestToken = accessToken;
      const headers = { Accept: 'image/png, image/jpeg, application/octet-stream' };
      if (requestCorrelationId) headers['X-Correlation-ID'] = requestCorrelationId;
      if (requestToken) headers.Authorization = `Bearer ${requestToken}`;
      let response;
      try {
        const signedUrl = /^https?:\/\//i.test(signed.url)
          ? signed.url
          : (/^https?:\/\//i.test(apiBaseUrl)
            ? new URL(signed.url, new URL(apiBaseUrl).origin).toString()
            : signed.url);
        response = await fetchImpl(signedUrl, { method: 'GET', headers, signal });
      } catch (cause) {
        if (requestRevision !== sessionRevision) throw staleSessionError();
        if (cause?.name === 'AbortError') throw cause;
        throw new ApiError('Không thể tải bằng chứng private. Kiểm tra mạng rồi thử lại.', {
          code: 'ERR-NETWORK', correlationId: requestCorrelationId, cause,
        });
      }
      if (requestRevision !== sessionRevision) throw staleSessionError();
      if (!response.ok) {
        const payload = await readPayload(response);
        const error = errorFromResponse(response, payload, response.headers?.get?.('X-Correlation-ID') || requestCorrelationId);
        if (response.status === 401) {
          const isCurrentSession = requestRevision === sessionRevision && requestToken === accessToken;
          if (isCurrentSession && requestToken) {
            clearSession();
            onUnauthorized(error);
          }
        }
        throw error;
      }
      if (typeof response.blob !== 'function') {
        throw new ApiError('Phản hồi bằng chứng private không hỗ trợ xem nội dung.', {
          code: 'ERR-INVALID-RESPONSE', correlationId: requestCorrelationId,
        });
      }
      const blob = await response.blob();
      if (requestRevision !== sessionRevision) throw staleSessionError();
      return {
        blob,
        contentType: response.headers?.get?.('content-type') || blob.type || 'application/octet-stream',
        correlationId: response.headers?.get?.('X-Correlation-ID') || requestCorrelationId,
      };
    },

    async getParcelTimeline(parcelId, { signal } = {}) {
      if (!parcelId) throw new TypeError('parcelId is required');
      const result = await request(`/parcels/${encodeURIComponent(parcelId)}/timeline`, { signal });
      return assertParcelTimeline(result.payload, result.correlationId);
    },

    async listServiceRequests({ status, buildingId, unitId, department, workFirst = false, page = 1, page_size = 20, signal } = {}) {
      const query = new URLSearchParams();
      if (status) query.set('status', status);
      if (buildingId) query.set('building_id', buildingId);
      if (unitId) query.set('unit_id', unitId);
      if (department) query.set('department', department);
      if (workFirst) query.set('work_first', 'true');
      query.set('page', String(page));
      query.set('page_size', String(page_size));
      const result = await request(`/service-requests?${query}`, { signal });
      return assertServiceRequestList(result.payload, result.correlationId);
    },

    async downloadUnitImportTemplate({ targetKind = 'UNITS', signal } = {}) {
      if (targetKind === 'RESIDENTS') {
        return downloadFile('/import-runs/template?target_kind=RESIDENTS', { signal, fallbackFilename: 'resident-import-template.csv' });
      }
      return downloadFile('/import-runs/template', { signal, fallbackFilename: 'unit-import-template.csv' });
    },

    async exportUnitsCsv(buildingCode, { signal } = {}) {
      if (typeof buildingCode !== 'string' || !buildingCode.trim()) throw new TypeError('buildingCode is required');
      return downloadFile(`/units/export?building_code=${encodeURIComponent(buildingCode.trim())}`, {
        signal, fallbackFilename: 'unit-export.csv',
      });
    },

    async uploadUnitCsvImport(file, { buildingCode, mode = 'PARTIAL', targetKind = 'UNITS', idempotencyKey, signal } = {}) {
      if (!file || typeof file.arrayBuffer !== 'function') throw new TypeError('A CSV File is required');
      if (typeof buildingCode !== 'string' || !buildingCode.trim()) throw new TypeError('buildingCode is required');
      if (!['PARTIAL', 'ALL_OR_NOTHING'].includes(mode)) throw new TypeError('mode is invalid');
      if (!['UNITS', 'RESIDENTS'].includes(targetKind)) throw new TypeError('targetKind is invalid');
      if (typeof idempotencyKey !== 'string' || !idempotencyKey.trim()) throw new TypeError('idempotencyKey is required');
      const query = new URLSearchParams({ building_code: buildingCode.trim(), mode });
      if (targetKind === 'RESIDENTS') query.set('target_kind', 'RESIDENTS');
      const result = await request(`/import-runs?${query}`, {
        method: 'POST', signal, idempotencyKey: idempotencyKey.trim(),
        rawBody: await file.arrayBuffer(), contentType: file.type || 'text/csv; charset=utf-8',
        extraHeaders: { 'X-File-Name': file.name || (targetKind === 'RESIDENTS' ? 'residents.csv' : 'units.csv') },
      });
      return assertImportRun(result.payload, result.correlationId);
    },

    async previewUnitCsvImport(runId, expectedVersion, mapping, { idempotencyKey, signal } = {}) {
      if (!runId || !Number.isInteger(expectedVersion)) throw new TypeError('runId and expectedVersion are required');
      if (typeof idempotencyKey !== 'string' || !idempotencyKey.trim()) throw new TypeError('idempotencyKey is required');
      const result = await request(`/import-runs/${encodeURIComponent(runId)}/preview`, {
        method: 'POST', signal, idempotencyKey: idempotencyKey.trim(),
        body: { expected_version: expectedVersion, mapping },
      });
      return assertImportRun(result.payload, result.correlationId);
    },

    async applyUnitCsvImport(runId, expectedVersion, { idempotencyKey, signal } = {}) {
      if (!runId || !Number.isInteger(expectedVersion)) throw new TypeError('runId and expectedVersion are required');
      if (typeof idempotencyKey !== 'string' || !idempotencyKey.trim()) throw new TypeError('idempotencyKey is required');
      const result = await request(`/import-runs/${encodeURIComponent(runId)}/apply`, {
        method: 'POST', signal, idempotencyKey: idempotencyKey.trim(), body: { expected_version: expectedVersion },
      });
      return assertImportRun(result.payload, result.correlationId);
    },

    async getUnitCsvImport(runId, { signal } = {}) {
      if (!runId) throw new TypeError('runId is required');
      const result = await request(`/import-runs/${encodeURIComponent(runId)}`, { signal });
      return assertImportRun(result.payload, result.correlationId);
    },

    async listUnitCsvImportRows(runId, { page = 1, page_size = 100, signal } = {}) {
      if (!runId) throw new TypeError('runId is required');
      const query = new URLSearchParams({ page: String(page), page_size: String(page_size) });
      const result = await request(`/import-runs/${encodeURIComponent(runId)}/rows?${query}`, { signal });
      return assertImportRows(result.payload, result.correlationId);
    },

    async downloadUnitCsvImportErrors(runId, { signal } = {}) {
      if (!runId) throw new TypeError('runId is required');
      const result = await request(`/import-runs/${encodeURIComponent(runId)}/error-file/signed-link`, { signal });
      const signed = assertResidentSignedLink(result.payload, result.correlationId);
      return downloadFile(signed.url, { signal, fallbackFilename: 'import-errors.csv' });
    },

    async getServiceRequest(requestId, { signal } = {}) {
      if (!requestId) throw new TypeError('requestId is required');
      const result = await request(`/service-requests/${encodeURIComponent(requestId)}`, { signal });
      return assertServiceRequest(result.payload, result.correlationId);
    },

    async getServiceRequestAppointmentAvailability(requestId, { day, staffId, signal } = {}) {
      if (!requestId || !day) throw new TypeError('requestId and day are required');
      const query = new URLSearchParams({ day });
      if (staffId) query.set('staff_id', staffId);
      const result = await request(
        `/service-requests/${encodeURIComponent(requestId)}/appointment-availability?${query}`,
        { signal },
      );
      return assertRepairAppointmentAvailability(result.payload, result.correlationId);
    },

    async proposeServiceRequestAppointment(requestId, values, { idempotencyKey, signal } = {}) {
      if (!requestId || typeof idempotencyKey !== 'string' || !idempotencyKey.trim()) {
        throw new TypeError('requestId and idempotencyKey are required');
      }
      const body = {
        assigned_staff_id: values?.assigned_staff_id,
        starts_at: values?.starts_at,
        ends_at: values?.ends_at,
      };
      if (values?.work_order_id) body.work_order_id = values.work_order_id;
      if (values?.note) body.note = values.note;
      if (Number.isInteger(values?.expected_version)) body.expected_version = values.expected_version;
      const result = await request(`/service-requests/${encodeURIComponent(requestId)}/appointment`, {
        method: 'POST', signal, idempotencyKey: idempotencyKey.trim(), body,
      });
      return assertRepairAppointment(result.payload, result.correlationId);
    },

    async cancelServiceRequestAppointment(requestId, { expected_version, reason }, { idempotencyKey, signal } = {}) {
      if (!requestId || typeof idempotencyKey !== 'string' || !idempotencyKey.trim()) {
        throw new TypeError('requestId and idempotencyKey are required');
      }
      const result = await request(`/service-requests/${encodeURIComponent(requestId)}/appointment/cancel`, {
        method: 'POST',
        signal,
        idempotencyKey: idempotencyKey.trim(),
        body: { expected_version, reason },
      });
      return assertRepairAppointment(result.payload, result.correlationId);
    },

    async listDuplicateRequestSuggestions(requestId, { signal } = {}) {
      if (!requestId) throw new TypeError('requestId is required');
      const { payload, correlationId } = await request(
        `/service-requests/${encodeURIComponent(requestId)}/duplicate-suggestions`, { signal });
      if (!Number.isInteger(payload?.request_version) || !Array.isArray(payload.items) || payload.items.length > 5
        || !payload.items.every(item => item && typeof item.id === 'string' && typeof item.code === 'string'
          && typeof item.title === 'string' && Number.isInteger(item.version) && typeof item.status === 'string'
          && typeof item.created_at === 'string' && Number.isFinite(Date.parse(item.created_at))
          && Array.isArray(item.reason_codes))) {
        throw new ApiError('Không đọc được gợi ý phản ánh trùng.', { code: 'ERR-INVALID-RESPONSE', correlationId });
      }
      return payload;
    },

    async setServiceRequestDuplicateLink(requestId, values, { signal } = {}) {
      if (!requestId) throw new TypeError('requestId is required');
      const result = await request(`/service-requests/${encodeURIComponent(requestId)}/duplicate-link`, {
        method: 'PUT', signal, body: {
          linked_request_id: values.linked_request_id,
          expected_version: values.expected_version,
          expected_linked_version: values.expected_linked_version,
          reason: values.reason,
        },
      });
      return assertServiceRequest(result.payload, result.correlationId);
    },

    async listServiceRequestWorkOrders(requestId, { signal } = {}) {
      if (!requestId) throw new TypeError('requestId is required');
      const result = await request(`/service-requests/${encodeURIComponent(requestId)}/work-orders`, { signal });
      if (!Array.isArray(result.payload)) {
        throw new ApiError('Phản hồi danh sách Work Order không đúng định dạng.', { code: 'ERR-INVALID-RESPONSE', correlationId: result.correlationId });
      }
      return result.payload.map(item => assertWorkOrder(item, result.correlationId));
    },

    async getTechnicalOffer(orderId, assignmentId, { signal } = {}) {
      const { payload, correlationId } = await request(
        `/work-orders/${encodeURIComponent(orderId)}/offers/${encodeURIComponent(assignmentId)}`, { signal },
      );
      if (payload?.id !== assignmentId || !Number.isInteger(payload.version) || typeof payload.title !== 'string') {
        throw new ApiError('Không đọc được phiếu được giao.', { code: 'ERR-INVALID-RESPONSE', correlationId });
      }
      return payload;
    },

    async getWorkOrder(workOrderId, { signal } = {}) {
      if (!workOrderId) throw new TypeError('workOrderId is required');
      const result = await request(`/work-orders/${encodeURIComponent(workOrderId)}`, { signal });
      return assertWorkOrder(result.payload, result.correlationId);
    },

    async listWorkOrderAssignees(workOrderId, { signal, includeEligibility = false } = {}) {
      if (!workOrderId) throw new TypeError('workOrderId is required');
      const query = includeEligibility ? '?include_eligibility=true' : '';
      const result = await request(`/work-orders/${encodeURIComponent(workOrderId)}/assignees${query}`, { signal });
      return assertWorkOrderAssignees(result.payload, result.correlationId, includeEligibility);
    },

    async listServiceRequestAssignees(requestId, purpose, { signal } = {}) {
      if (!requestId || !['triage', 'work_order', 'cleaning', 'security'].includes(purpose)) throw new TypeError('requestId and a valid purpose are required');
      const result = await request(`/service-requests/${encodeURIComponent(requestId)}/assignees?purpose=${encodeURIComponent(purpose)}`, { signal });
      return assertWorkOrderAssignees(result.payload, result.correlationId);
    },

    async suggestServiceRequestTriage(requestId, version, { signal } = {}) {
      if (!requestId || !Number.isInteger(version)) throw new TypeError('requestId and version are required');
      const { payload, correlationId } = await request(`/assistant/service-requests/${encodeURIComponent(requestId)}/triage-suggestion`, {
        method: 'POST', signal, body: { expected_version: version },
      });
      if (typeof payload?.summary !== 'string' || !payload.summary.trim()
        || (payload.priority !== null && !['LOW', 'MEDIUM', 'HIGH', 'URGENT'].includes(payload.priority))
        || (payload.evidence != null && (typeof payload.evidence !== 'string' || !payload.evidence.trim()))
        || (payload.follow_up_question !== null && typeof payload.follow_up_question !== 'string')
        || (payload.visual_status != null && !['ANALYZED', 'NO_CLEAR_FINDINGS', 'NO_USABLE_IMAGES', 'UNAVAILABLE'].includes(payload.visual_status))
        || (payload.visual_findings != null && (!Array.isArray(payload.visual_findings) || payload.visual_findings.length > 4
          || !payload.visual_findings.every(item => [1, 2].includes(item?.image_number) && typeof item?.observation === 'string')))
        || (payload.suggested_category != null && (typeof payload.suggested_category.id !== 'string'
          || typeof payload.suggested_category.name !== 'string'))
        || (payload.suggested_routing_department != null
          && !['TECHNICAL', 'CSKH_DIRECT', 'CLEANING', 'SECURITY'].includes(payload.suggested_routing_department))
        || [payload.suggested_checklist, payload.suggested_materials].some(items => items != null
          && (!Array.isArray(items) || items.length > 5 || !items.every(item => typeof item === 'string')))) {
        throw new ApiError('Phản hồi gợi ý phân loại không đúng định dạng.', { code: 'ERR-INVALID-RESPONSE', correlationId });
      }
      return payload;
    },

    async suggestResidentReply(requestId, version, { signal } = {}) {
      const { payload, correlationId } = await request(`/assistant/service-requests/${encodeURIComponent(requestId)}/cskh-copilot`, {
        method: 'POST', signal, body: { expected_version: version },
      });
      if (payload?.request_version !== version || typeof payload.draft_reply !== 'string'
        || !Array.isArray(payload.summary) || !Array.isArray(payload.sources)) {
        throw new ApiError('Không thể đọc phản hồi từ máy chủ.', { code: 'ERR-INVALID-RESPONSE', correlationId });
      }
      return payload;
    },

    async getTranslationOptions({ signal } = {}) {
      const validCodes = new Set(['vi', 'en', 'ko', 'ja', 'zh', 'ru', 'fr']);
      const { payload, correlationId } = await request('/ai/translate/options', { signal });
      if (typeof payload?.enabled !== 'boolean' || !validCodes.has(payload.preferred_language)
        || !Array.isArray(payload.supported_languages) || payload.supported_languages.length === 0
        || !payload.supported_languages.every(item => validCodes.has(item?.code) && typeof item?.label === 'string' && item.label.trim())) {
        throw new ApiError('Không đọc được cấu hình dịch tự động.', { code: 'ERR-INVALID-RESPONSE', correlationId });
      }
      return payload;
    },

    async updatePreferredLanguage(preferredLanguage, { signal } = {}) {
      const validCodes = new Set(['vi', 'en', 'ko', 'ja', 'zh', 'ru', 'fr']);
      if (!validCodes.has(preferredLanguage)) throw new TypeError('preferredLanguage must be a supported language code');
      const { payload, correlationId } = await request('/portal/account-profile/language', {
        method: 'POST', signal, body: { preferred_language: preferredLanguage },
      });
      if (payload?.preferred_language !== preferredLanguage || typeof payload?.id !== 'string') {
        throw new ApiError('Không lưu được ngôn ngữ ưu tiên.', { code: 'ERR-INVALID-RESPONSE', correlationId });
      }
      return payload;
    },

    async translateRecord({ resourceType, resourceId, targetLanguage, unitId, signal } = {}) {
      const validTypes = new Set([
        'SERVICE_REQUEST', 'REQUEST_MESSAGE', 'PORTAL_CONTENT', 'COMMERCIAL_BUSINESS', 'AMENITY_PROPOSAL',
      ]);
      const validLangs = new Set(['vi', 'en', 'ko', 'ja', 'zh', 'ru', 'fr']);
      const validDetected = new Set(['vi', 'en', 'ko', 'ja', 'zh', 'ru', 'fr', 'other']);
      if (!validTypes.has(resourceType) || !resourceId) throw new TypeError('resourceType and resourceId are required');
      if (targetLanguage != null && !validLangs.has(targetLanguage)) throw new TypeError('Unsupported targetLanguage');
      const body = {
        resource_type: resourceType,
        resource_id: resourceId,
        ...(targetLanguage ? { target_language: targetLanguage } : {}),
        ...(unitId ? { unit_id: unitId } : {}),
      };
      const { payload, correlationId } = await request('/ai/translate/record', { method: 'POST', signal, body });
      if (payload?.resource_type !== resourceType || payload?.resource_id !== resourceId
        || !Number.isInteger(payload.source_version) || !validDetected.has(payload.detected_language)
        || !validLangs.has(payload.target_language) || typeof payload.is_translated !== 'boolean'
        || typeof payload.cached !== 'boolean' || typeof payload.disclaimer !== 'string'
        || !payload.fields || typeof payload.fields !== 'object' || Array.isArray(payload.fields)
        || !Object.values(payload.fields).every(val => typeof val === 'string')) {
        throw new ApiError('Phản hồi dịch nội dung không đúng định dạng.', { code: 'ERR-INVALID-RESPONSE', correlationId });
      }
      return payload;
    },

    async previewTranslation({ text, targetLanguage, signal } = {}) {
      const validLangs = new Set(['vi', 'en', 'ko', 'ja', 'zh', 'ru', 'fr']);
      const validDetected = new Set(['vi', 'en', 'ko', 'ja', 'zh', 'ru', 'fr', 'other']);
      if (typeof text !== 'string' || !text.trim() || !validLangs.has(targetLanguage)) {
        throw new TypeError('text and a supported targetLanguage are required');
      }
      const { payload, correlationId } = await request('/ai/translate/preview', {
        method: 'POST', signal, body: { text: text.trim(), target_language: targetLanguage },
      });
      if (!validDetected.has(payload?.detected_language) || payload?.target_language !== targetLanguage
        || typeof payload.is_translated !== 'boolean' || typeof payload.translated_text !== 'string'
        || !payload.translated_text.trim() || typeof payload.disclaimer !== 'string') {
        throw new ApiError('Phản hồi xem trước bản dịch không đúng định dạng.', { code: 'ERR-INVALID-RESPONSE', correlationId });
      }
      return payload;
    },

    async triageServiceRequest(requestId, values, { signal } = {}) {
      if (!requestId || !values?.owner_account_id || !Number.isInteger(values?.expected_version)) throw new TypeError('requestId, owner_account_id and expected_version are required');
      const result = await request(`/service-requests/${encodeURIComponent(requestId)}/triage`, {
        method: 'POST', signal, body: {
          owner_account_id: values.owner_account_id,
          priority: values.priority,
          expected_version: values.expected_version,
          ...(values.category_id ? { category_id: values.category_id } : {}),
          ...(values.routing_department ? { routing_department: values.routing_department } : {}),
          ...(values.routing_assignee_id ? { routing_assignee_id: values.routing_assignee_id } : {}),
          ...(values.routing_note ? { routing_note: values.routing_note } : {}),
        },
      });
      return assertServiceRequest(result.payload, result.correlationId);
    },

    async performServiceRequestDepartmentAction(requestId, values, { signal } = {}) {
      if (!requestId || !Number.isInteger(values?.expected_version) || !['START', 'RESOLVE', 'REQUEST_REWORK'].includes(values?.action)) {
        throw new TypeError('requestId, expected_version and a valid action are required');
      }
      const result = await request(`/service-requests/${encodeURIComponent(requestId)}/department-action`, {
        method: 'POST', signal, body: {
          expected_version: values.expected_version,
          action: values.action,
          ...(values.result_summary ? { result_summary: values.result_summary } : {}),
          ...(values.reason ? { reason: values.reason } : {}),
        },
      });
      return assertServiceRequest(result.payload, result.correlationId);
    },

    async createWorkOrder(requestId, values, { idempotencyKey, signal } = {}) {
      if (!requestId || typeof idempotencyKey !== 'string' || !idempotencyKey.trim()) throw new TypeError('requestId and idempotencyKey are required');
      const result = await request(`/service-requests/${encodeURIComponent(requestId)}/work-orders`, {
        method: 'POST', signal, idempotencyKey: idempotencyKey.trim(), body: {
          title: values?.title,
          description: values?.description,
          checklist: values?.checklist,
          ...(values?.recheck_id ? { recheck_id: values.recheck_id } : {}),
          ...(values?.replaces_work_order_id ? { replaces_work_order_id: values.replaces_work_order_id } : {}),
        },
      });
      return assertWorkOrder(result.payload, result.correlationId);
    },

    async assignWorkOrder(workOrderId, values, { signal } = {}) {
      if (!workOrderId || !values?.assignee_id || !Number.isInteger(values?.expected_version)) throw new TypeError('workOrderId, assignee_id and expected_version are required');
      const result = await request(`/work-orders/${encodeURIComponent(workOrderId)}/assign`, {
        method: 'POST', signal, body: {
          assignee_id: values.assignee_id, expected_version: values.expected_version,
          ...(values.expected_skill_rule_version != null && {
            expected_skill_rule_version: values.expected_skill_rule_version,
          }),
          ...(values.expected_skill_source !== undefined && { expected_skill_source: values.expected_skill_source }),
          ...(values.dispatch_preview && { dispatch_preview: values.dispatch_preview }),
        },
      });
      return assertWorkOrder(result.payload, result.correlationId);
    },

    async startWorkOrder(workOrderId, expectedVersion, { signal } = {}) {
      if (!workOrderId || !Number.isInteger(expectedVersion)) throw new TypeError('workOrderId and expectedVersion are required');
      const result = await request(`/work-orders/${encodeURIComponent(workOrderId)}/start`, {
        method: 'POST', signal, body: { expected_version: expectedVersion },
      });
      return assertWorkOrder(result.payload, result.correlationId);
    },

    async updateWorkOrderChecklist(workOrderId, itemId, values, { signal } = {}) {
      if (!workOrderId || !itemId || !Number.isInteger(values?.expected_version)) throw new TypeError('workOrderId, itemId and expected_version are required');
      const result = await request(`/work-orders/${encodeURIComponent(workOrderId)}/checklist/${encodeURIComponent(itemId)}`, {
        method: 'PATCH', signal, body: {
          expected_version: values.expected_version,
          is_completed: values.is_completed,
          result: values.result,
        },
      });
      const item = result.payload;
      if (!item || typeof item.id !== 'string' || typeof item.label !== 'string' || !Number.isInteger(item.version)) {
        throw new ApiError('Phản hồi checklist Work Order không đúng định dạng.', { code: 'ERR-INVALID-RESPONSE', correlationId: result.correlationId });
      }
      return item;
    },

    async uploadWorkOrderEvidence(workOrderId, file, { idempotencyKey, signal } = {}) {
      if (!workOrderId || !file || typeof file.arrayBuffer !== 'function'
        || typeof idempotencyKey !== 'string' || !idempotencyKey.trim()) {
        throw new TypeError('workOrderId, File and idempotencyKey are required');
      }
      const result = await request(`/work-orders/${encodeURIComponent(workOrderId)}/evidence`, {
        method: 'POST', signal, idempotencyKey: idempotencyKey.trim(),
        rawBody: await file.arrayBuffer(), contentType: file.type || 'application/octet-stream',
        extraHeaders: { 'X-File-Name': file.name || 'evidence' },
      });
      const item = result.payload;
      if (!item || typeof item.id !== 'string' || typeof item.work_order_id !== 'string'
        || typeof item.original_name !== 'string' || typeof item.mime_type !== 'string'
        || !Number.isInteger(item.size_bytes) || typeof item.sha256 !== 'string') {
        throw new ApiError('Phản hồi bằng chứng Work Order không đúng định dạng.', { code: 'ERR-INVALID-RESPONSE', correlationId: result.correlationId });
      }
      return item;
    },

    async listWorkOrderEvidence(workOrderId, { signal } = {}) {
      if (!workOrderId) throw new TypeError('workOrderId is required');
      const result = await request(`/work-orders/${encodeURIComponent(workOrderId)}/evidence`, { signal });
      return assertWorkOrderEvidence(result.payload, result.correlationId);
    },

    async listServiceRequestEvidence(requestId, { signal } = {}) {
      if (!requestId) throw new TypeError('requestId is required');
      const result = await request(`/service-requests/${encodeURIComponent(requestId)}/evidence`, { signal });
      return assertServiceRequestEvidence(result.payload, result.correlationId);
    },

    async downloadServiceRequestEvidence(requestId, attachmentId, { signal } = {}) {
      if (!requestId || !attachmentId) throw new TypeError('requestId and attachmentId are required');
      return downloadFile(
        `/service-requests/${encodeURIComponent(requestId)}/evidence/${encodeURIComponent(attachmentId)}/content`,
        { signal, fallbackFilename: 'anh-hien-trang' },
      );
    },

    async downloadWorkOrderEvidence(attachmentId, { signal } = {}) {
      const path = `/attachments/${encodeURIComponent(attachmentId)}`;
      const { payload, correlationId } = await request(`${path}/signed-link`, { signal });
      if (typeof payload?.url !== 'string' || !payload.url.startsWith(`/api/v1${path}/content?`)) {
        throw new ApiError('Không đọc được đường dẫn ảnh.', { code: 'ERR-INVALID-RESPONSE', correlationId });
      }
      return downloadFile(payload.url, { signal, fallbackFilename: 'anh-ket-qua' });
    },

    async getWorkOrderPhotoCheckOptions(workOrderId, { signal } = {}) {
      const { payload } = await request(`/work-orders/${encodeURIComponent(workOrderId)}/evidence/quality`, { signal });
      return payload;
    },

    async checkWorkOrderPhoto(workOrderId, photoId, expectedVersion, { signal } = {}) {
      const { payload, correlationId } = await request(
        `/work-orders/${encodeURIComponent(workOrderId)}/evidence/${encodeURIComponent(photoId)}/quality`,
        { method: 'POST', body: { expected_version: expectedVersion }, signal },
      );
      return assertPhotoAssessment(payload, correlationId);
    },

    async createWorkOrderCostLine(workOrderId, values, { idempotencyKey, signal } = {}) {
      if (!workOrderId || typeof idempotencyKey !== 'string' || !idempotencyKey.trim()) throw new TypeError('workOrderId and idempotencyKey are required');
      const body = {
        description: values?.description,
        amount_vnd: values?.amount_vnd,
        cost_bearer: values?.cost_bearer,
      };
      if (values?.evidence_attachment_id) body.evidence_attachment_id = values.evidence_attachment_id;
      const result = await request(`/work-orders/${encodeURIComponent(workOrderId)}/cost-lines`, {
        method: 'POST', signal, idempotencyKey: idempotencyKey.trim(), body,
      });
      const lines = assertWorkOrderCostLines([result.payload], result.correlationId);
      return lines[0];
    },

    async listWorkOrderCostLines(workOrderId, { signal } = {}) {
      if (!workOrderId) throw new TypeError('workOrderId is required');
      const result = await request(`/work-orders/${encodeURIComponent(workOrderId)}/cost-lines`, { signal });
      return assertWorkOrderCostLines(result.payload, result.correlationId);
    },

    async submitWorkOrder(workOrderId, values, { signal } = {}) {
      if (!workOrderId || !Number.isInteger(values?.expected_version)) throw new TypeError('workOrderId and expected_version are required');
      const result = await request(`/work-orders/${encodeURIComponent(workOrderId)}/submit`, {
        method: 'POST', signal, body: { expected_version: values.expected_version, result_summary: values.result_summary },
      });
      return assertWorkOrder(result.payload, result.correlationId);
    },

    async acceptWorkOrder(workOrderId, values, { signal } = {}) {
      if (!workOrderId || !Number.isInteger(values?.expected_version)) throw new TypeError('workOrderId and expected_version are required');
      const body = { expected_version: values.expected_version, mode: values.mode };
      if (values.reason) body.reason = values.reason;
      if (values.evidence_id) body.evidence_id = values.evidence_id;
      const result = await request(`/work-orders/${encodeURIComponent(workOrderId)}/accept`, { method: 'POST', signal, body });
      return assertWorkOrder(result.payload, result.correlationId);
    },

    async requestWorkOrderRework(workOrderId, values, { signal } = {}) {
      const result = await request(`/work-orders/${encodeURIComponent(workOrderId)}/request-rework`, {
        method: 'POST', signal, body: { expected_version: values.expected_version, reason: values.reason },
      });
      return assertWorkOrder(result.payload, result.correlationId);
    },

    async closeWorkOrder(workOrderId, expectedVersion, { signal } = {}) {
      if (!workOrderId || !Number.isInteger(expectedVersion)) throw new TypeError('workOrderId and expectedVersion are required');
      const result = await request(`/work-orders/${encodeURIComponent(workOrderId)}/close`, {
        method: 'POST', signal, body: { expected_version: expectedVersion },
      });
      return assertWorkOrder(result.payload, result.correlationId);
    },

    async reopenWorkOrder(workOrderId, values, { signal } = {}) {
      if (!workOrderId || !Number.isInteger(values?.expected_version)) throw new TypeError('workOrderId and expected_version are required');
      const result = await request(`/work-orders/${encodeURIComponent(workOrderId)}/reopen`, {
        method: 'POST', signal, body: { expected_version: values.expected_version, reason: values.reason },
      });
      return assertWorkOrder(result.payload, result.correlationId);
    },

    async cancelWorkOrder(workOrderId, values, { signal } = {}) {
      if (!workOrderId || !Number.isInteger(values?.expected_version)) throw new TypeError('workOrderId and expected_version are required');
      const result = await request(`/work-orders/${encodeURIComponent(workOrderId)}/cancel`, {
        method: 'POST', signal, body: { expected_version: values.expected_version, reason: values.reason },
      });
      return assertWorkOrder(result.payload, result.correlationId);
    },

    async closeServiceRequest(requestId, values, { signal } = {}) {
      if (!requestId || !Number.isInteger(values?.expected_version)) throw new TypeError('requestId and expected_version are required');
      const body = { expected_version: values.expected_version };
      if (values.expected_linked_version != null) body.expected_linked_version = values.expected_linked_version;
      if (values.csat_score !== undefined && values.csat_score !== null) body.csat_score = values.csat_score;
      if (values.resident_result) body.resident_result = values.resident_result;
      if (values.resident_photo_id) body.resident_photo_id = values.resident_photo_id;
      const result = await request(`/service-requests/${encodeURIComponent(requestId)}/close`, { method: 'POST', signal, body });
      return assertServiceRequest(result.payload, result.correlationId);
    },

    async listCleaningRequestEvidence(requestId, { signal } = {}) {
      const { payload, correlationId } = await request(`/service-requests/${encodeURIComponent(requestId)}/cleaning-evidence`, { signal });
      if (!Array.isArray(payload?.items) || !payload.items.every(isCleaningRequestPhoto)
        || typeof payload.can_upload !== 'boolean' || typeof payload.can_check !== 'boolean'
        || typeof payload.can_publish !== 'boolean') {
        throw new ApiError('Máy chủ trả về danh sách ảnh không hợp lệ.', { code: 'ERR-INVALID-RESPONSE', correlationId });
      }
      return payload;
    },

    async uploadCleaningRequestEvidence(requestId, version, file, { idempotencyKey, signal } = {}) {
      const { payload, correlationId } = await request(
        `/service-requests/${encodeURIComponent(requestId)}/cleaning-evidence?expected_version=${encodeURIComponent(version)}`, {
          method: 'POST', rawBody: file, contentType: file.type, idempotencyKey, signal,
          extraHeaders: { 'X-File-Name': encodeURIComponent(file.name) },
        },
      );
      if (!isCleaningRequestPhoto(payload)) {
        throw new ApiError('Máy chủ trả về ảnh không hợp lệ.', { code: 'ERR-INVALID-RESPONSE', correlationId });
      }
      return payload;
    },

    async downloadCleaningRequestEvidence(requestId, photoId, { signal } = {}) {
      return downloadFile(`/service-requests/${encodeURIComponent(requestId)}/cleaning-evidence/${encodeURIComponent(photoId)}/content`,
        { signal, fallbackFilename: 'anh-xu-ly-ve-sinh' });
    },

    async checkCleaningRequestPhoto(requestId, photoId, version, { signal } = {}) {
      const { payload, correlationId } = await request(
        `/service-requests/${encodeURIComponent(requestId)}/cleaning-evidence/${encodeURIComponent(photoId)}/quality`, {
          method: 'POST', body: { expected_version: version }, signal,
        },
      );
      return assertPhotoAssessment(payload, correlationId);
    },

    async listMaintenanceBuildings({ signal } = {}) {
      const result = await request('/maintenance/buildings', { signal });
      return assertMaintenanceBuildings(result.payload, result.correlationId);
    },

    async getMaintenanceRisk({ buildingId, assetId, page = 1, signal }) {
      const query = new URLSearchParams({ page: String(page) });
      let path = '/ai/maintenance/risk-insights';
      if (assetId) path += `/${encodeURIComponent(assetId)}/incidents`;
      else query.set('building_id', buildingId);
      const result = await request(`${path}?${query}`, { signal });
      const data = result.payload;
      if (!Array.isArray(data?.items) || !Number.isInteger(data.total) || data.total < 0
        || !Number.isInteger(data.page) || data.page < 1
        || !Number.isInteger(data.page_size) || data.page_size < 1) {
        throw new ApiError('Không đọc được dữ liệu cảnh báo bảo trì.', {
          code: 'ERR-INVALID-RESPONSE', correlationId: result.correlationId,
        });
      }
      return data;
    },

    async readMeterPhoto({ meterId, buildingId, unitId, meterVersion, readOn, file, signal }) {
      const query = new URLSearchParams({ building_id: buildingId, read_on: readOn });
      if (unitId) query.set('unit_id', unitId);
      if (meterVersion != null) query.set('expected_meter_version', String(meterVersion));
      const { payload, correlationId } = await request(`/ai/meters/${encodeURIComponent(meterId)}/read-photo?${query}`, {
        method: 'POST', rawBody: file, contentType: file.type, signal,
      });
      const decimal = value => typeof value === 'string' && /^[0-9]{1,14}(\.[0-9]{1,4})?$/.test(value);
      if (payload?.meter_id !== meterId || payload.read_on !== readOn
        || typeof payload.meter_code !== 'string' || typeof payload.serial !== 'string'
        || !['WATER', 'ELECTRICITY'].includes(payload.commodity)
        || !['SUGGESTION', 'NEEDS_RECHECK', 'UNREADABLE'].includes(payload.status)
        || !decimal(payload.reference_value) || !Array.isArray(payload.warnings)
        || !payload.warnings.every(warning => typeof warning === 'string')
        || (payload.previous_read_on !== null && typeof payload.previous_read_on !== 'string')
        || (payload.observed_serial !== null && typeof payload.observed_serial !== 'string')
        || ![null, 'M3', 'KWH', 'OTHER'].includes(payload.observed_unit)
        || (payload.status === 'SUGGESTION' && payload.warnings.length > 0)
        || (payload.status === 'UNREADABLE' ? payload.value !== null : !decimal(payload.value))) {
        throw new ApiError('Kết quả đọc ảnh công tơ không đúng định dạng.', { code: 'ERR-INVALID-RESPONSE', correlationId });
      }
      return payload;
    },

    async listMaintenanceAssets(buildingId, { signal } = {}) {
      if (!buildingId) throw new TypeError('buildingId is required');
      const result = await request(`/maintenance/assets?building_id=${encodeURIComponent(buildingId)}`, { signal });
      if (!Array.isArray(result.payload)) throw new ApiError('Phản hồi danh sách Asset không đúng định dạng.', { code: 'ERR-INVALID-RESPONSE', correlationId: result.correlationId });
      return result.payload.map(item => assertMaintenanceAsset(item, result.correlationId));
    },

    async createMaintenanceAsset(values, { idempotencyKey, signal } = {}) {
      if (typeof idempotencyKey !== 'string' || !idempotencyKey.trim()) throw new TypeError('idempotencyKey is required');
      const body = { building_id: values?.building_id, code: values?.code, name: values?.name, description: values?.description || '' };
      if (values?.unit_id) body.unit_id = values.unit_id;
      const result = await request('/assets', { method: 'POST', signal, idempotencyKey: idempotencyKey.trim(), body });
      return assertMaintenanceAsset(result.payload, result.correlationId);
    },

    async listMaintenancePlans(assetId, { signal } = {}) {
      if (!assetId) throw new TypeError('assetId is required');
      const result = await request(`/maintenance/assets/${encodeURIComponent(assetId)}/plans`, { signal });
      if (!Array.isArray(result.payload)) throw new ApiError('Phản hồi danh sách Maintenance Plan không đúng định dạng.', { code: 'ERR-INVALID-RESPONSE', correlationId: result.correlationId });
      return result.payload.map(item => assertMaintenancePlan(item, result.correlationId));
    },

    async createMaintenancePlan(values, { idempotencyKey, signal } = {}) {
      if (typeof idempotencyKey !== 'string' || !idempotencyKey.trim()) throw new TypeError('idempotencyKey is required');
      const result = await request('/maintenance-plans', {
        method: 'POST', signal, idempotencyKey: idempotencyKey.trim(), body: {
          asset_id: values?.asset_id,
          code: values?.code,
          title: values?.title,
          interval_days: values?.interval_days,
          next_due_at: values?.next_due_at,
          checklist: values?.checklist,
          evidence_required: values?.evidence_required !== false,
        },
      });
      return assertMaintenancePlan(result.payload, result.correlationId);
    },

    async listMaintenanceOccurrences(buildingId, { signal } = {}) {
      if (!buildingId) throw new TypeError('buildingId is required');
      const result = await request(`/maintenance/occurrences?building_id=${encodeURIComponent(buildingId)}`, { signal });
      return assertMaintenanceOccurrences(result.payload, result.correlationId);
    },

    async getMaintenanceOccurrence(occurrenceId, { signal } = {}) {
      if (!occurrenceId) throw new TypeError('occurrenceId is required');
      const result = await request(`/maintenance/occurrences/${encodeURIComponent(occurrenceId)}`, { signal });
      const item = result.payload;
      if (!item || typeof item.id !== 'string' || typeof item.building_id !== 'string' || typeof item.asset_id !== 'string') {
        throw new ApiError('Phản hồi hạng mục bảo trì không đúng định dạng.', { code: 'ERR-INVALID-RESPONSE', correlationId: result.correlationId });
      }
      return item;
    },

    async runMaintenanceScheduler(asOf, { idempotencyKey, signal } = {}) {
      if (typeof asOf !== 'string' || !asOf) throw new TypeError('asOf is required');
      if (typeof idempotencyKey !== 'string' || !idempotencyKey.trim()) throw new TypeError('idempotencyKey is required');
      const result = await request('/maintenance/scheduler/run', {
        method: 'POST', signal, idempotencyKey: idempotencyKey.trim(), body: { as_of: asOf },
      });
      const valid = item => item && typeof item.occurrence_id === 'string'
        && typeof item.plan_id === 'string' && typeof item.due_at === 'string'
        && typeof item.replayed === 'boolean'
        && (item.work_order_id === null || typeof item.work_order_id === 'string');
      if (!result.payload || !Array.isArray(result.payload.items) || !result.payload.items.every(valid)) {
        throw new ApiError('Phản hồi scheduler bảo trì không đúng định dạng.', { code: 'ERR-INVALID-RESPONSE', correlationId: result.correlationId });
      }
      return result.payload;
    },

    async deferMaintenanceOccurrence(occurrenceId, values, { signal } = {}) {
      if (!occurrenceId || !Number.isInteger(values?.expected_version)) throw new TypeError('occurrenceId and expected_version are required');
      const result = await request(`/maintenance-occurrences/${encodeURIComponent(occurrenceId)}/defer`, {
        method: 'POST', signal, body: {
          expected_version: values.expected_version,
          defer_until: values.defer_until,
          reason: values.reason,
        },
      });
      return assertSchedulerOccurrence(result.payload, result.correlationId);
    },

    async listAssignedMaintenanceWorkOrders({ signal } = {}) {
      const result = await request('/maintenance/assigned-work-orders', { signal });
      if (!Array.isArray(result.payload)) throw new ApiError('Phản hồi công việc bảo trì được giao không đúng định dạng.', { code: 'ERR-INVALID-RESPONSE', correlationId: result.correlationId });
      return result.payload.map(item => assertWorkOrder(item, result.correlationId));
    },

    async getMaintenanceHistory(assetId, { signal } = {}) {
      if (!assetId) throw new TypeError('assetId is required');
      const result = await request(`/assets/${encodeURIComponent(assetId)}/maintenance-history`, { signal });
      return assertMaintenanceHistory(result.payload, result.correlationId);
    },

    async getResidentServiceRequestOptions({ signal } = {}) {
      const result = await request('/resident/service-request-options', { signal });
      return assertServiceRequestFormOptions(result.payload, result.correlationId);
    },

    async listResidentServiceRequests({ unitId, page = 1, page_size = 20, signal } = {}) {
      const query = new URLSearchParams({ page: String(page), page_size: String(page_size) });
      if (unitId) query.set('unit_id', unitId);
      const result = await request(`/resident/service-requests?${query}`, { signal });
      return assertResidentServiceRequestList(result.payload, result.correlationId);
    },

    async getResidentServiceRequest(requestId, { signal } = {}) {
      if (!requestId) throw new TypeError('requestId is required');
      const result = await request(`/resident/service-requests/${encodeURIComponent(requestId)}`, { signal });
      return assertResidentServiceRequest(result.payload, result.correlationId);
    },

    async confirmResidentServiceRequestAppointment(requestId, { expected_version, note }, { idempotencyKey, signal } = {}) {
      if (!requestId || typeof idempotencyKey !== 'string' || !idempotencyKey.trim()) {
        throw new TypeError('requestId and idempotencyKey are required');
      }
      const body = { expected_version };
      if (note && note.trim()) body.note = note.trim();
      const result = await request(`/resident/service-requests/${encodeURIComponent(requestId)}/appointment/confirm`, {
        method: 'POST', signal, idempotencyKey: idempotencyKey.trim(), body,
      });
      return assertRepairAppointment(result.payload, result.correlationId);
    },

    async rescheduleResidentServiceRequestAppointment(
      requestId,
      { expected_version, preferred_starts_at, preferred_ends_at, reason },
      { idempotencyKey, signal } = {},
    ) {
      if (!requestId || typeof idempotencyKey !== 'string' || !idempotencyKey.trim()) {
        throw new TypeError('requestId and idempotencyKey are required');
      }
      const result = await request(`/resident/service-requests/${encodeURIComponent(requestId)}/appointment/reschedule`, {
        method: 'POST',
        signal,
        idempotencyKey: idempotencyKey.trim(),
        body: { expected_version, preferred_starts_at, preferred_ends_at, reason },
      });
      return assertRepairAppointment(result.payload, result.correlationId);
    },

    async createResidentServiceRequest(values, { idempotencyKey, signal } = {}) {
      if (typeof idempotencyKey !== 'string' || !idempotencyKey.trim()) {
        throw new TypeError('idempotencyKey is required when creating a resident service request');
      }
      const result = await request('/resident/service-requests', {
        method: 'POST', signal, idempotencyKey: idempotencyKey.trim(), body: {
          unit_id: values?.unit_id,
          category_id: values?.category_id,
          title: values?.title,
          description: values?.description,
          priority: values?.priority || 'MEDIUM',
        },
      });
      return assertResidentServiceRequest(result.payload, result.correlationId);
    },

    async updateResidentServiceRequest(requestId, values, { idempotencyKey, signal } = {}) {
      if (!requestId) throw new TypeError('requestId is required');
      if (typeof idempotencyKey !== 'string' || !idempotencyKey.trim()) {
        throw new TypeError('idempotencyKey is required when updating a resident service request');
      }
      const body = { expected_version: values?.expected_version };
      for (const field of ['title', 'description', 'priority']) {
        if (values?.[field] !== undefined && values?.[field] !== null) body[field] = values[field];
      }
      const result = await request(`/resident/service-requests/${encodeURIComponent(requestId)}`, {
        method: 'PATCH', signal, idempotencyKey: idempotencyKey.trim(), body,
      });
      return assertResidentServiceRequest(result.payload, result.correlationId);
    },

    async requestResidentRecheck(requestId, { expected_version, reason, photo }, { idempotencyKey, signal } = {}) {
      if (!requestId || !idempotencyKey?.trim()) throw new TypeError('Request ID and idempotency key are required');
      const body = { expected_version, reason };
      if (photo) {
        if (!['image/png', 'image/jpeg'].includes(photo.type) || photo.size === 0 || photo.size > 10 * 1024 * 1024) {
          throw new ApiError('Chọn ảnh PNG hoặc JPEG hợp lệ, tối đa 10 MB.', { code: 'ERR-FILE-REJECTED' });
        }
        const dataUrl = await new Promise((resolve, reject) => {
          const reader = new FileReader();
          reader.onload = () => resolve(reader.result);
          reader.onerror = () => reject(new ApiError('Không đọc được ảnh. Vui lòng chọn lại.', { code: 'ERR-FILE-REJECTED' }));
          reader.readAsDataURL(photo);
        });
        body.photo = { mime_type: photo.type, content: dataUrl.slice(dataUrl.indexOf(',') + 1) };
      }
      signal?.throwIfAborted();
      await request(`/resident/service-requests/${encodeURIComponent(requestId)}/recheck`, {
        method: 'POST', signal, idempotencyKey: idempotencyKey.trim(), body,
      });
    },

    async downloadRequestRecheckPhoto(requestId, photoId, { signal } = {}) {
      return downloadFile(`/service-requests/${encodeURIComponent(requestId)}/recheck-photo/${encodeURIComponent(photoId)}`,
        { signal, fallbackFilename: 'anh-phan-hoi' });
    },

    async downloadViolationPhoto(recordId, photoId, { signal } = {}) {
      return downloadFile(`/portal/operations/records/${encodeURIComponent(recordId)}/evidence/${encodeURIComponent(photoId)}/content`,
        { signal, fallbackFilename: 'anh-bien-ban' });
    },

    async downloadIncidentPhoto(incidentId, evidenceId, { signal } = {}) {
      return downloadFile(`/security/incidents/${encodeURIComponent(incidentId)}/evidence/${encodeURIComponent(evidenceId)}/content`,
        { signal, fallbackFilename: 'anh-su-co' });
    },

    async downloadWorkOrderRecheckPhoto(workOrderId, { signal } = {}) {
      return downloadFile(`/work-orders/${encodeURIComponent(workOrderId)}/resident-recheck-photo`,
        { signal, fallbackFilename: 'anh-su-co' });
    },

    async getResidentServiceRequestTimeline(requestId, { signal } = {}) {
      if (!requestId) throw new TypeError('requestId is required');
      const result = await request(`/resident/service-requests/${encodeURIComponent(requestId)}/timeline`, { signal });
      return assertResidentTimeline(result.payload, result.correlationId);
    },

    async listResidentServiceRequestEvidence(requestId, { signal } = {}) {
      if (!requestId) throw new TypeError('requestId is required');
      const result = await request(`/resident/service-requests/${encodeURIComponent(requestId)}/evidence`, { signal });
      return assertResidentEvidenceList(result.payload, result.correlationId);
    },

    async uploadResidentServiceRequestEvidence(requestId, file, { idempotencyKey, signal } = {}) {
      if (!requestId) throw new TypeError('requestId is required');
      if (!file) throw new TypeError('file is required');
      if (typeof idempotencyKey !== 'string' || !idempotencyKey.trim()) {
        throw new TypeError('idempotencyKey is required when uploading resident evidence');
      }
      const result = await request(`/resident/service-requests/${encodeURIComponent(requestId)}/evidence`, {
        method: 'POST', signal, idempotencyKey: idempotencyKey.trim(), rawBody: file,
        contentType: file.type || 'application/octet-stream',
        extraHeaders: { 'X-File-Name': file.name || 'evidence' },
      });
      return assertResidentEvidence(result.payload, result.correlationId);
    },

    async getResidentEvidenceLink(requestId, attachmentId, { signal } = {}) {
      if (!requestId || !attachmentId) throw new TypeError('requestId and attachmentId are required');
      const result = await request(`/resident/service-requests/${encodeURIComponent(requestId)}/evidence/${encodeURIComponent(attachmentId)}/signed-link`, { signal });
      return assertResidentSignedLink(result.payload, result.correlationId);
    },

    async downloadResidentRequestEvidence(requestId, attachmentId, { signal } = {}) {
      const path = `/resident/service-requests/${encodeURIComponent(requestId)}/evidence/${encodeURIComponent(attachmentId)}`;
      const { payload, correlationId } = await request(`${path}/signed-link`, { signal });
      const link = assertResidentSignedLink(payload, correlationId);
      if (!link.url.startsWith(`/api/v1${path}/content?`)) {
        throw new ApiError('Không đọc được đường dẫn ảnh.', { code: 'ERR-INVALID-RESPONSE', correlationId });
      }
      return downloadFile(link.url, { signal, fallbackFilename: 'anh-ket-qua' });
    },

    async getResidentBillingSummary(asOf, { unitId, signal } = {}) {
      if (!asOf) throw new TypeError('asOf is required');
      const result = await request(`/resident/billing/summary?as_of=${encodeURIComponent(asOf)}${unitId ? `&unit_id=${encodeURIComponent(unitId)}` : ''}`, { signal });
      return assertResidentBillingSummary(result.payload, result.correlationId);
    },

    async listResidentBillingInvoices(asOf, { unitId, signal } = {}) {
      if (!asOf) throw new TypeError('asOf is required');
      const result = await request(`/resident/billing/invoices?as_of=${encodeURIComponent(asOf)}${unitId ? `&unit_id=${encodeURIComponent(unitId)}` : ''}`, { signal });
      return assertResidentBillingInvoices(result.payload, result.correlationId);
    },

    async listResidentBillingPayments(asOf, { unitId, signal } = {}) {
      if (!asOf) throw new TypeError('asOf is required');
      const result = await request(`/resident/billing/payments?as_of=${encodeURIComponent(asOf)}${unitId ? `&unit_id=${encodeURIComponent(unitId)}` : ''}`, { signal });
      return assertResidentBillingPayments(result.payload, result.correlationId);
    },

    async listResidentNotifications({ unitId, includeRead = false, page = 1, page_size = 20, signal } = {}) {
      const query = new URLSearchParams({
        include_read: includeRead ? 'true' : 'false', page: String(page), page_size: String(page_size),
      });
      if (unitId) query.set('unit_id', unitId);
      const result = await request(`/resident/notifications?${query}`, { signal });
      return assertResidentNotificationList(result.payload, result.correlationId);
    },

    async markResidentNotificationRead(notificationId, { signal } = {}) {
      if (!notificationId) throw new TypeError('notificationId is required');
      const result = await request(`/resident/notifications/${encodeURIComponent(notificationId)}/read`, {
        method: 'POST', signal,
      });
      return assertResidentNotification(result.payload, result.correlationId);
    },

    async listBillingAccounts({ signal } = {}) {
      const result = await request('/billing/accounts', { signal });
      return assertBillingAccountList(result.payload, result.correlationId);
    },

    async listBillingFeePolicies({ signal } = {}) {
      const result = await request('/billing/fee-policies', { signal });
      return assertBillingPolicies(result.payload, result.correlationId);
    },

    async createBillingFeePolicyVersion(policyId, values, { idempotencyKey, signal } = {}) {
      if (!idempotencyKey) throw new TypeError('idempotencyKey is required');
      const result = await request(`/billing/fee-policies/${encodeURIComponent(policyId)}/versions`, { method: 'POST', signal, idempotencyKey, body: values });
      return result.payload;
    },

    async editBillingFeePolicyVersion(policyId, versionId, values, { idempotencyKey, signal } = {}) {
      if (!idempotencyKey) throw new TypeError('idempotencyKey is required');
      const result = await request(`/billing/fee-policies/${encodeURIComponent(policyId)}/versions/${encodeURIComponent(versionId)}/edit`, { method: 'POST', signal, idempotencyKey, body: values });
      return result.payload;
    },

    async createBillingFeePolicy(values, { idempotencyKey, signal } = {}) {
      if (typeof idempotencyKey !== 'string' || !idempotencyKey.trim()) throw new TypeError('idempotencyKey is required when creating a fee policy');
      const result = await request('/billing/fee-policies', {
        method: 'POST', signal, idempotencyKey: idempotencyKey.trim(), body: {
          building_id: values?.building_id, code: values?.code, name: values?.name,
          effective_from: values?.effective_from, unit_rate_vnd: values?.unit_rate_vnd,
          rounding_unit_vnd: values?.rounding_unit_vnd, area_field: values?.area_field, basis: values?.basis, commodity: values?.commodity, uom: values?.uom,
        },
      });
      return assertBillingPolicies({ items: [result.payload] }, result.correlationId).items[0];
    },

    async listAccountingPeriods({ signal } = {}) {
      const result = await request('/billing/periods', { signal });
      return assertBillingPeriods(result.payload, result.correlationId);
    },

    async createAccountingPeriod(values, { idempotencyKey, signal } = {}) {
      if (typeof idempotencyKey !== 'string' || !idempotencyKey.trim()) throw new TypeError('idempotencyKey is required when creating an accounting period');
      const result = await request('/billing/periods', {
        method: 'POST', signal, idempotencyKey: idempotencyKey.trim(), body: {
          building_id: values?.building_id, period_key: values?.period_key, period_start: values?.period_start,
          period_end: values?.period_end, cutoff_at: values?.cutoff_at,
        },
      });
      return assertBillingPeriods({ items: [result.payload] }, result.correlationId).items[0];
    },

    async transitionAccountingPeriod(periodId, values, { idempotencyKey, signal } = {}) {
      const result = await request(`/billing/periods/${encodeURIComponent(periodId)}/transition`, {
        method: 'POST', signal, ...(idempotencyKey ? { idempotencyKey: idempotencyKey.trim() } : {}), body: {
          status: values?.status, expected_version: values?.expected_version,
        },
      });
      return assertBillingPeriods({ items: [result.payload] }, result.correlationId).items[0];
    },

    async listBillingRuns({ signal } = {}) {
      const result = await request('/billing/runs', { signal });
      return assertBillingRuns(result.payload, result.correlationId);
    },

    async startBillingRun(values, { idempotencyKey, signal } = {}) {
      if (typeof idempotencyKey !== 'string' || !idempotencyKey.trim()) throw new TypeError('idempotencyKey is required when starting a billing run');
      const result = await request('/billing/runs', {
        method: 'POST', signal, idempotencyKey: idempotencyKey.trim(), body: {
          accounting_period_id: values?.accounting_period_id,
          fee_policy_version_id: values?.fee_policy_version_id,
          run_key: values?.run_key,
        },
      });
      return assertBillingRuns({ items: [result.payload] }, result.correlationId).items[0];
    },

    async retryBillingRun(runId, { idempotencyKey, signal } = {}) {
      if (typeof idempotencyKey !== 'string' || !idempotencyKey.trim()) throw new TypeError('idempotencyKey is required when retrying a billing run');
      const result = await request(`/billing/runs/${encodeURIComponent(runId)}/retry`, {
        method: 'POST', signal, idempotencyKey: idempotencyKey.trim(),
      });
      return assertBillingRuns({ items: [result.payload] }, result.correlationId).items[0];
    },

    async listBillingInvoices({ signal, billingAccountId, outstandingOnly } = {}) {
      const params = new URLSearchParams();
      if (billingAccountId) params.set('billing_account_id', billingAccountId);
      if (outstandingOnly) params.set('outstanding_only', 'true');
      const result = await request(`/billing/invoices${params.size ? `?${params}` : ''}`, { signal });
      return assertBillingInvoices(result.payload, result.correlationId);
    },

    async getBillingInvoice(invoiceId, { signal } = {}) {
      const result = await request(`/billing/invoices/${encodeURIComponent(invoiceId)}`, { signal });
      return assertBillingInvoices({ items: [result.payload] }, result.correlationId).items[0];
    },

    async listBillingPayments({ buildingId, status, q, paymentId, limit, offset, signal } = {}) {
      const query = new URLSearchParams();
      if (buildingId) query.set('building_id', buildingId);
      if (status) query.set('status', status);
      if (q && String(q).trim()) query.set('q', String(q).trim());
      if (paymentId) query.set('payment_id', paymentId);
      if (Number.isInteger(limit)) query.set('limit', String(limit));
      if (Number.isInteger(offset) && offset > 0) query.set('offset', String(offset));
      const suffix = query.size ? `?${query}` : '';
      const result = await request(`/billing/payments${suffix}`, { signal });
      return assertBillingPaymentList(result.payload, result.correlationId);
    },

    async createBillingPayment(values, { idempotencyKey, signal } = {}) {
      if (typeof idempotencyKey !== 'string' || !idempotencyKey.trim()) throw new TypeError('idempotencyKey is required when receiving a payment');
      const body = {
        accounting_period_id: values?.accounting_period_id, payment_source: values?.payment_source,
        source_reference: values?.source_reference, receipt_number: values?.receipt_number,
        amount_vnd: values?.amount_vnd, received_at: values?.received_at,
      };
      if (values?.billing_account_id) body.billing_account_id = values.billing_account_id;
      else body.building_id = values?.building_id;
      const result = await request('/billing/payments', {
        method: 'POST', signal, idempotencyKey: idempotencyKey.trim(), body,
      });
      return assertBillingPayment(result.payload, result.correlationId);
    },

    async listUnmatchedPayments({ buildingId, status, q, unmatchedId, limit, offset, signal } = {}) {
      const query = new URLSearchParams();
      if (buildingId) query.set('building_id', buildingId);
      if (status) query.set('status', status);
      if (q && String(q).trim()) query.set('q', String(q).trim());
      if (unmatchedId) query.set('unmatched_id', unmatchedId);
      if (Number.isInteger(limit)) query.set('limit', String(limit));
      if (Number.isInteger(offset) && offset > 0) query.set('offset', String(offset));
      const suffix = query.size ? `?${query}` : '';
      const result = await request(`/billing/unmatched-payments${suffix}`, { signal });
      return assertUnmatchedPayments(result.payload, result.correlationId);
    },

    async getPaymentMatchOptions({ signal } = {}) {
      const { payload, correlationId } = await request('/ai/finance/unmatched-payments/options', { signal });
      if (typeof payload?.enabled !== 'boolean') {
        throw new ApiError('Không đọc được cấu hình gợi ý tài khoản phí.', { code: 'ERR-INVALID-RESPONSE', correlationId });
      }
      return payload;
    },

    async suggestPaymentMatches(id, version, { signal } = {}) {
      const { payload, correlationId } = await request(`/ai/finance/unmatched-payments/${encodeURIComponent(id)}/suggest-matches`, {
        method: 'POST', signal, body: { expected_version: version },
      });
      const statuses = ['SUGGESTED', 'INSUFFICIENT_EVIDENCE', 'CONFLICTING_EVIDENCE'];
      const reasons = ['ACCOUNT_NUMBER', 'INVOICE_NUMBER', 'UNIT_NUMBER', 'PERIOD', 'EXACT_AMOUNT'];
      if (!statuses.includes(payload?.status) || !Array.isArray(payload.candidates) || payload.candidates.length > 3
        || (payload.status === 'SUGGESTED') !== Boolean(payload.candidates.length)
        || !payload.candidates.every(item => item && typeof item.billing_account_id === 'string'
          && typeof item.account_number === 'string' && typeof item.unit_number === 'string'
          && Array.isArray(item.reasons) && item.reasons.length && item.reasons.every(reason => reasons.includes(reason))
          && (item.invoice === null || (typeof item.invoice?.invoice_number === 'string'
            && Number.isSafeInteger(item.invoice.outstanding_vnd) && item.invoice.outstanding_vnd > 0)))) {
        throw new ApiError('Không đọc được kết quả gợi ý tài khoản phí.', { code: 'ERR-INVALID-RESPONSE', correlationId });
      }
      return payload;
    },

    async matchUnmatchedPayment(unmatchedPaymentId, billingAccountId, { idempotencyKey, signal } = {}) {
      if (typeof idempotencyKey !== 'string' || !idempotencyKey.trim()) throw new TypeError('idempotencyKey is required when matching a payment');
      const result = await request(`/billing/unmatched-payments/${encodeURIComponent(unmatchedPaymentId)}/match`, {
        method: 'POST', signal, idempotencyKey: idempotencyKey.trim(), body: { billing_account_id: billingAccountId },
      });
      return assertBillingPayment(result.payload, result.correlationId);
    },

    async autoMatchUnmatchedPayments({ buildingId = null, dryRun = false } = {}, { idempotencyKey, signal } = {}) {
      if (typeof idempotencyKey !== 'string' || !idempotencyKey.trim()) {
        throw new TypeError('idempotencyKey is required when auto-matching unmatched payments');
      }
      const body = { dry_run: Boolean(dryRun) };
      if (buildingId) body.building_id = buildingId;
      const result = await request('/billing/unmatched-payments/auto-match', {
        method: 'POST', signal, idempotencyKey: idempotencyKey.trim(), body,
      });
      return assertUnmatchedAutoMatchResult(result.payload, result.correlationId);
    },

    async allocateBillingPayment(paymentId, { idempotencyKey, signal } = {}) {
      if (typeof idempotencyKey !== 'string' || !idempotencyKey.trim()) throw new TypeError('idempotencyKey is required when allocating a payment');
      const result = await request(`/billing/payments/${encodeURIComponent(paymentId)}/allocate`, {
        method: 'POST', signal, idempotencyKey: idempotencyKey.trim(),
      });
      return assertPaymentAllocationResult(result.payload, result.correlationId);
    },

    async listOverpaymentCredits({ signal } = {}) {
      const result = await request('/billing/overpayment-credits', { signal });
      return assertOverpaymentCredits(result.payload, result.correlationId);
    },

    async getServiceRequestFormOptions({ buildingId, signal } = {}) {
      const query = new URLSearchParams();
      if (buildingId) query.set('building_id', buildingId);
      const suffix = query.size ? `?${query}` : '';
      const result = await request(`/service-request-form-options${suffix}`, { signal });
      return assertServiceRequestFormOptions(result.payload, result.correlationId);
    },

    async createServiceRequest(values, { idempotencyKey, signal } = {}) {
      if (typeof idempotencyKey !== 'string' || !idempotencyKey.trim()) {
        throw new TypeError('idempotencyKey is required when creating a service request');
      }
      const body = {
        category_id: values?.category_id,
        building_id: values?.building_id,
        unit_id: values?.unit_id || null,
        title: values?.title,
        description: values?.description,
        priority: values?.priority,
      };
      const result = await request('/service-requests', {
        method: 'POST', body, signal, idempotencyKey: idempotencyKey.trim(),
      });
      return assertCreatedServiceRequest(result.payload, result.correlationId);
    },

    async getUnit360(unitId, { signal } = {}) {
      const result = await request(`/units/${encodeURIComponent(unitId)}/360`, { signal });
      return assertUnit360(result.payload, result.correlationId);
    },

    async listCleaningTasks({ signal } = {}) {
      const result = await request('/cleaning/tasks', { signal });
      return assertCleaningTaskList(result.payload, result.correlationId);
    },

    async getCleaningTask(taskId, { signal } = {}) {
      const result = await request(`/cleaning/tasks/${encodeURIComponent(taskId)}`, { signal });
      return assertCleaningTask(result.payload, result.correlationId);
    },

    async listCleaningEvidence(taskId, { signal } = {}) {
      const { payload, correlationId } = await request(`/cleaning/tasks/${encodeURIComponent(taskId)}/evidence`, { signal });
      if (!Array.isArray(payload?.items) || !payload.items.every(isEvidencePhoto)
        || typeof payload.can_upload !== 'boolean' || typeof payload.can_check !== 'boolean') {
        throw new ApiError('Máy chủ trả về danh sách ảnh không hợp lệ.', { code: 'ERR-INVALID-RESPONSE', correlationId });
      }
      return payload;
    },

    async uploadCleaningEvidence(taskId, version, file, { idempotencyKey, signal } = {}) {
      const { payload, correlationId } = await request(
        `/cleaning/tasks/${encodeURIComponent(taskId)}/evidence?expected_version=${encodeURIComponent(version)}`, {
          method: 'POST', rawBody: file, contentType: file.type, idempotencyKey, signal,
          extraHeaders: { 'X-File-Name': encodeURIComponent(file.name) },
        },
      );
      if (!isEvidencePhoto(payload)) {
        throw new ApiError('Máy chủ trả về ảnh không hợp lệ.', { code: 'ERR-INVALID-RESPONSE', correlationId });
      }
      return payload;
    },

    async downloadCleaningEvidence(taskId, photoId, { signal } = {}) {
      return downloadFile(`/cleaning/tasks/${encodeURIComponent(taskId)}/evidence/${encodeURIComponent(photoId)}/content`,
        { signal, fallbackFilename: 'anh-ve-sinh' });
    },

    async checkCleaningPhoto(taskId, photoId, version, { signal } = {}) {
      const { payload, correlationId } = await request(
        `/cleaning/tasks/${encodeURIComponent(taskId)}/evidence/${encodeURIComponent(photoId)}/quality`,
        { method: 'POST', body: { expected_version: version }, signal },
      );
      return assertPhotoAssessment(payload, correlationId);
    },

    async listCleaningRoutes({ signal } = {}) {
      const result = await request('/cleaning/routes', { signal });
      return assertCleaningRoutes(result.payload, result.correlationId);
    },

    async listCleaningAssignees(buildingId, { signal } = {}) {
      const result = await request(`/cleaning/assignees?building_id=${encodeURIComponent(buildingId)}`, { signal });
      return assertCleaningAssignees(result.payload, result.correlationId);
    },

    async createCleaningShift(values, { idempotencyKey, signal } = {}) {
      if (typeof idempotencyKey !== 'string' || !idempotencyKey.trim()) throw new TypeError('idempotencyKey is required when creating a cleaning shift');
      const result = await request('/cleaning/shifts', {
        method: 'POST', signal, idempotencyKey: idempotencyKey.trim(), body: {
          route_id: values?.route_id,
          scheduled_start_at: values?.scheduled_start_at,
          scheduled_end_at: values?.scheduled_end_at,
        },
      });
      if (!result.payload || !Array.isArray(result.payload.tasks)) throw new ApiError('Phản hồi tạo ca vệ sinh không đúng định dạng.', { code: 'ERR-INVALID-RESPONSE', correlationId: result.correlationId });
      result.payload.tasks.forEach(item => assertCleaningTask(item, result.correlationId));
      return result.payload;
    },

    async assignCleaningTask(taskId, values, { signal } = {}) {
      const result = await request(`/cleaning/tasks/${encodeURIComponent(taskId)}/assign`, {
        method: 'POST', signal, body: { assignee_id: values?.assignee_id, expected_version: values?.expected_version },
      });
      return assertCleaningTask(result.payload, result.correlationId);
    },

    async startCleaningTask(taskId, expectedVersion, { signal } = {}) {
      const result = await request(`/cleaning/tasks/${encodeURIComponent(taskId)}/start`, {
        method: 'POST', signal, body: { expected_version: expectedVersion },
      });
      return assertCleaningTask(result.payload, result.correlationId);
    },

    async updateCleaningChecklist(taskId, itemId, values, { signal } = {}) {
      const result = await request(`/cleaning/tasks/${encodeURIComponent(taskId)}/checklist/${encodeURIComponent(itemId)}`, {
        method: 'PATCH', signal, body: {
          expected_version: values?.expected_version,
          result: values?.result,
          note: values?.note || null,
        },
      });
      return assertCleaningTask(result.payload, result.correlationId);
    },

    async submitCleaningTask(taskId, expectedVersion, { idempotencyKey, signal } = {}) {
      if (typeof idempotencyKey !== 'string' || !idempotencyKey.trim()) throw new TypeError('idempotencyKey is required when submitting a cleaning task');
      const result = await request(`/cleaning/tasks/${encodeURIComponent(taskId)}/submit`, {
        method: 'POST', signal, idempotencyKey: idempotencyKey.trim(), body: { expected_version: expectedVersion },
      });
      return assertCleaningTask(result.payload, result.correlationId);
    },

    async acceptCleaningTask(taskId, expectedVersion, { signal } = {}) {
      const result = await request(`/cleaning/tasks/${encodeURIComponent(taskId)}/accept`, {
        method: 'POST', signal, body: { expected_version: expectedVersion },
      });
      return assertCleaningTask(result.payload, result.correlationId);
    },

    async markCleaningTaskMissed(taskId, values, { signal } = {}) {
      if (!taskId || !Number.isInteger(values?.expected_version) || typeof values?.reason !== 'string') {
        throw new TypeError('taskId, expected_version and reason are required');
      }
      const result = await request(`/cleaning/tasks/${encodeURIComponent(taskId)}/missed`, {
        method: 'POST', signal, body: { expected_version: values.expected_version, reason: values.reason },
      });
      return assertCleaningTask(result.payload, result.correlationId);
    },

    async cancelCleaningTask(taskId, values, { signal } = {}) {
      if (!taskId || !Number.isInteger(values?.expected_version) || typeof values?.reason !== 'string') {
        throw new TypeError('taskId, expected_version and reason are required');
      }
      const result = await request(`/cleaning/tasks/${encodeURIComponent(taskId)}/cancel`, {
        method: 'POST', signal, body: { expected_version: values.expected_version, reason: values.reason },
      });
      return assertCleaningTask(result.payload, result.correlationId);
    },

    async listSecurityDashboard({ signal } = {}) {
      const result = await request('/security/dashboard', { signal });
      return assertSecurityDashboard(result.payload, result.correlationId);
    },

    async listSecurityPatrolPoints({ signal } = {}) {
      const result = await request('/security/patrol-points', { signal });
      return assertSecurityPoints(result.payload, result.correlationId);
    },

    async listSecurityAssignees(buildingId, { shiftId, signal } = {}) {
      const query = new URLSearchParams({ building_id: buildingId });
      if (shiftId) query.set('shift_id', shiftId);
      const result = await request(`/security/assignees?${query}`, { signal });
      return assertCleaningAssignees(result.payload, result.correlationId);
    },

    async generateSecurityHandoffDraft(shiftId, expectedVersion, { signal } = {}) {
      const { payload, correlationId } = await request('/ai/security/shift-handoff-summary', {
        method: 'POST', body: { shift_id: shiftId, expected_version: expectedVersion }, signal,
      });
      const validSources = Array.isArray(payload?.sources) && payload.sources.length === 3
        && ['patrol', 'visitor', 'incident'].every(kind => payload.sources.some(group => group?.kind === kind
          && Number.isInteger(group.count) && group.count >= 0 && Array.isArray(group.items)
          && group.items.length <= group.count && group.items.every(item => typeof item?.id === 'string'
            && typeof item.reference === 'string' && Number.isFinite(Date.parse(item.occurred_at)))));
      if (payload?.shift_id !== shiftId || payload.shift_version !== expectedVersion
        || !Number.isFinite(Date.parse(payload.as_of)) || !['MODEL', 'RULES'].includes(payload.mode)
        || typeof payload.summary !== 'string' || !payload.summary.trim() || payload.summary.length > 4000 || !validSources) {
        throw new ApiError('Không đọc được bản nháp bàn giao.', { code: 'ERR-INVALID-RESPONSE', correlationId });
      }
      return payload;
    },

    async createSecurityShift(values, { idempotencyKey, signal } = {}) {
      if (typeof idempotencyKey !== 'string' || !idempotencyKey.trim()) throw new TypeError('idempotencyKey is required when creating a security shift');
      const result = await request('/security/shifts', {
        method: 'POST', signal, idempotencyKey: idempotencyKey.trim(), body: {
          building_id: values?.building_id,
          assignee_id: values?.assignee_id,
          scheduled_start_at: values?.scheduled_start_at,
          scheduled_end_at: values?.scheduled_end_at,
          patrol_windows: values?.patrol_windows,
        },
      });
      return assertSecurityShift(result.payload, result.correlationId);
    },

    async startSecurityShift(shiftId, expectedVersion, { signal } = {}) {
      const result = await request(`/security/shifts/${encodeURIComponent(shiftId)}/start`, {
        method: 'POST', signal, body: { expected_version: expectedVersion },
      });
      return assertSecurityShift(result.payload, result.correlationId);
    },

    async createSecurityHandoff(shiftId, values, { idempotencyKey, signal } = {}) {
      if (typeof idempotencyKey !== 'string' || !idempotencyKey.trim()) throw new TypeError('idempotencyKey is required when recording a handoff');
      const result = await request(`/security/shifts/${encodeURIComponent(shiftId)}/handoffs`, {
        method: 'POST', signal, idempotencyKey: idempotencyKey.trim(), body: {
          received_by_id: values?.received_by_id,
          summary: values?.summary,
        },
      });
      return assertSecurityShift(result.payload, result.correlationId);
    },

    async createSecurityVisitor(shiftId, values, { idempotencyKey, signal } = {}) {
      if (typeof idempotencyKey !== 'string' || !idempotencyKey.trim()) throw new TypeError('idempotencyKey is required when recording a visitor');
      const result = await request(`/security/shifts/${encodeURIComponent(shiftId)}/visitors`, {
        method: 'POST', signal, idempotencyKey: idempotencyKey.trim(), body: {
          visitor_name: values?.visitor_name,
          visit_purpose: values?.visit_purpose,
          document_reference: values?.document_reference || null,
          checked_in_at: values?.checked_in_at,
        },
      });
      return assertSecurityShift(result.payload, result.correlationId);
    },

    async createPatrolLog(windowId, values, { idempotencyKey, signal } = {}) {
      if (typeof idempotencyKey !== 'string' || !idempotencyKey.trim()) throw new TypeError('idempotencyKey is required when recording a patrol log');
      const result = await request(`/security/patrol-windows/${encodeURIComponent(windowId)}/logs`, {
        method: 'POST', signal, idempotencyKey: idempotencyKey.trim(), body: {
          event_type: values?.event_type,
          note: values?.note || null,
          occurred_at: values?.occurred_at,
        },
      });
      return assertSecurityPatrolWindow(result.payload, result.correlationId);
    },

    async completePatrolWindow(windowId, values, { signal } = {}) {
      const result = await request(`/security/patrol-windows/${encodeURIComponent(windowId)}/complete`, {
        method: 'POST', signal, body: { expected_version: values?.expected_version, note: values?.note || null },
      });
      return assertSecurityPatrolWindow(result.payload, result.correlationId);
    },

    async missPatrolWindow(windowId, values, { signal } = {}) {
      const result = await request(`/security/patrol-windows/${encodeURIComponent(windowId)}/missed`, {
        method: 'POST', signal, body: { expected_version: values?.expected_version, reason: values?.reason },
      });
      return assertSecurityPatrolWindow(result.payload, result.correlationId);
    },

    async createSecurityIncident(values, { idempotencyKey, signal } = {}) {
      if (typeof idempotencyKey !== 'string' || !idempotencyKey.trim()) throw new TypeError('idempotencyKey is required when creating an incident');
      const result = await request('/security/incidents', {
        method: 'POST', signal, idempotencyKey: idempotencyKey.trim(), body: {
          patrol_window_id: values?.patrol_window_id,
          incident_type: values?.incident_type,
          severity: values?.severity,
          title: values?.title,
          description: values?.description,
          occurred_at: values?.occurred_at,
        },
      });
      return assertSecurityIncident(result.payload, result.correlationId);
    },

    async addSecurityIncidentEvidence(incidentId, values, { idempotencyKey, signal } = {}) {
      if (typeof idempotencyKey !== 'string' || !idempotencyKey.trim()) throw new TypeError('idempotencyKey is required when recording evidence');
      const result = await request(`/security/incidents/${encodeURIComponent(incidentId)}/evidence`, {
        method: 'POST', signal, idempotencyKey: idempotencyKey.trim(), body: {
          evidence_type: values?.evidence_type,
          description: values?.description,
          storage_reference: values?.storage_reference || null,
        },
      });
      return assertSecurityIncident(result.payload, result.correlationId);
    },

    async acknowledgeSecurityEscalation(incidentId, escalationId, note, { idempotencyKey, signal } = {}) {
      if (typeof idempotencyKey !== 'string' || !idempotencyKey.trim()) throw new TypeError('idempotencyKey is required when acknowledging an escalation');
      const result = await request(`/security/incidents/${encodeURIComponent(incidentId)}/escalations/${encodeURIComponent(escalationId)}/acknowledgements`, {
        method: 'POST', signal, idempotencyKey: idempotencyKey.trim(), body: { note: note || null },
      });
      return assertSecurityIncident(result.payload, result.correlationId);
    },

    async transitionSecurityIncident(incidentId, values, { signal } = {}) {
      const result = await request(`/security/incidents/${encodeURIComponent(incidentId)}/transition`, {
        method: 'POST', signal, body: {
          expected_version: values?.expected_version,
          status: values?.status,
          conclusion: values?.conclusion || null,
        },
      });
      return assertSecurityIncident(result.payload, result.correlationId);
    },

    async listNotifications({ includeRead = false, asOf, signal } = {}) {
      const params = new URLSearchParams();
      if (includeRead) params.set('include_read', 'true');
      if (asOf) params.set('as_of', asOf);
      const query = params.toString() ? `?${params.toString()}` : '';
      const result = await request(`/notifications${query}`, { signal });
      return assertNotificationList(result.payload, result.correlationId);
    },

    async markNotificationRead(notificationId, { idempotencyKey, signal } = {}) {
      if (!notificationId) throw new TypeError('notificationId is required');
      const result = await request(`/notifications/${encodeURIComponent(notificationId)}/read`, {
        method: 'POST', signal, idempotencyKey: idempotencyKey?.trim?.() || undefined,
      });
      return assertNotification(result.payload, result.correlationId);
    },

    async listOutboxEvents({ deliveryStatus, asOf, limit = 50, offset = 0, signal } = {}) {
      const params = new URLSearchParams();
      if (deliveryStatus) params.set('delivery_status', deliveryStatus);
      if (asOf) params.set('as_of', asOf);
      if (limit) params.set('limit', String(limit));
      if (offset) params.set('offset', String(offset));
      const query = params.toString() ? `?${params.toString()}` : '';
      const result = await request(`/outbox/events${query}`, { signal });
      return assertOutboxEventList(result.payload, result.correlationId);
    },

    async retryOutboxEvent(eventId, { idempotencyKey, signal } = {}) {
      if (!eventId) throw new TypeError('eventId is required');
      if (typeof idempotencyKey !== 'string' || !idempotencyKey.trim()) {
        throw new TypeError('idempotencyKey is required when retrying an outbox event');
      }
      const result = await request(`/outbox/events/${encodeURIComponent(eventId)}/retry`, {
        method: 'POST', signal, idempotencyKey: idempotencyKey.trim(),
      });
      return assertOutboxEvent(result.payload, result.correlationId);
    },

    async getStaffOverview(role, { period = 7, chartOnly = false, buildingId, signal } = {}) {
      const query = new URLSearchParams({ role, period: String(period) });
      if (chartOnly) query.set('chart_only', 'true');
      if (buildingId) query.set('building_id', buildingId);
      const { payload, correlationId } = await request(`/staff/overview?${query}`, { signal });
      if (payload?.role !== role || !payload.queues || !Array.isArray(payload.team)
        || !Array.isArray(payload.productivity) || payload.productivity.length !== Number(period)) {
        throw new ApiError('Không đọc được dữ liệu Tổng quan.', { code: 'ERR-INVALID-RESPONSE', correlationId });
      }
      return payload;
    },

    async getStaffOverviewQueue(role, key, page, { buildingId, signal } = {}) {
      const query = new URLSearchParams({ role, page: String(page) });
      if (buildingId) query.set('building_id', buildingId);
      const { payload, correlationId } = await request(`/staff/overview/queues/${encodeURIComponent(key)}?${query}`, { signal });
      if (payload?.key !== key || !Array.isArray(payload.items) || !Number.isInteger(payload.total)
        || payload.page !== page || !Number.isInteger(payload.page_size) || payload.page_size < 1) {
        throw new ApiError('Không đọc được danh sách công việc.', { code: 'ERR-INVALID-RESPONSE', correlationId });
      }
      return payload;
    },

    async getStaffRecommendedQueue(role, { signal } = {}) {
      const { payload, correlationId } = await request(`/ai/staff/recommended-queue?${new URLSearchParams({ role })}`,
        { signal });
      if (payload?.role !== role || typeof payload.enabled !== 'boolean' || !Number.isInteger(payload.total)
        || !Array.isArray(payload.items) || !payload.items.every(item => typeof item.id === 'string'
          && typeof item.target_id === 'string' && typeof item.title === 'string' && Array.isArray(item.reason_codes)
          && (item.target_kind == null || (item.target_kind === 'service_request' && role !== 'technician')))) {
        throw new ApiError('Không đọc được gợi ý công việc trong ca.', { code: 'ERR-INVALID-RESPONSE', correlationId });
      }
      return payload;
    },

    async getDashboard({ asOf, buildingId, includeContext = false, signal } = {}) {
      if (!asOf) throw new TypeError('asOf is required');
      const params = new URLSearchParams({ as_of: asOf });
      if (buildingId) params.set('building_id', buildingId);
      if (includeContext) params.set('include_context', 'true');
      const result = await request(`/dashboard?${params}`, { signal });
      return assertDashboardView(result.payload, result.correlationId);
    },

    async getDashboardDrillDown(metric, { asOf, buildingId, categoryId, page, pageSize, signal } = {}) {
      if (!metric) throw new TypeError('metric is required');
      if (!asOf) throw new TypeError('asOf is required');
      const params = new URLSearchParams({ as_of: asOf });
      if (buildingId) params.set('building_id', buildingId);
      if (categoryId) params.set('category_id', categoryId);
      if (page != null) params.set('page', String(page));
      if (pageSize != null) params.set('page_size', String(pageSize));
      const result = await request(`/dashboard/drill-down/${encodeURIComponent(metric)}?${params}`, { signal });
      return assertDashboardDrillDownResponse(result.payload, result.correlationId);
    },

    async getExecutiveBriefOptions({ signal } = {}) {
      const { payload, correlationId } = await request('/ai/reports/executive-briefing', { signal });
      if (typeof payload?.enabled !== 'boolean' || typeof payload.current_week_start !== 'string'
        || !Array.isArray(payload.buildings) || !payload.buildings.every(item =>
          ['id', 'code', 'name'].every(key => typeof item?.[key] === 'string'))) {
        throw new ApiError('Không đọc được cấu hình bản tin điều hành.', { code: 'ERR-INVALID-RESPONSE', correlationId });
      }
      return payload;
    },

    async generateExecutiveBrief({ buildingId, weekStart, signal }) {
      const { payload, correlationId } = await request('/ai/reports/executive-briefing', {
        method: 'POST', body: { building_id: buildingId, week_start: weekStart }, signal,
      });
      const metrics = [...briefSnapshotMetrics];
      if (payload?.facts?.length >= 6) metrics.push(...briefWeeklyMetrics);
      if (payload?.facts?.length >= 10) metrics.push(...briefAdditionalMetrics);
      const validFacts = Array.isArray(payload?.facts) && payload.facts.length === metrics.length
        && metrics.every(key => payload.facts.some(fact => fact?.metric === key
          && ['current', 'previous'].every(field => typeof fact[field] === 'string'
            && (/^\d+$/.test(fact[field]) || (briefRateMetrics.has(key) && fact[field] === '—')))
          && (!fact.category_id || (key === 'weekly_request_increase' && typeof fact.category_id === 'string'
            && typeof fact.category_name === 'string'))));
      if (payload?.building?.id !== buildingId || payload.week_start !== weekStart
        || !['week_end', 'as_of', 'previous_as_of'].every(key => typeof payload[key] === 'string')
        || !validFacts || !Array.isArray(payload.priorities) || payload.priorities.length > 3
        || !payload.priorities.every(metric => metrics.includes(metric))
        || !['MODEL', 'RULES', 'NO_OPEN_ITEMS'].includes(payload.mode)) {
        throw new ApiError('Không đọc được bản tin điều hành.', { code: 'ERR-INVALID-RESPONSE', correlationId });
      }
      return payload;
    },

    async listAuditEvents({ correlationId: corrId, resourceType, resourceId, asOf, limit = 50, offset = 0, signal } = {}) {
      const params = new URLSearchParams();
      if (corrId) params.set('correlation_id', corrId);
      if (resourceType) params.set('resource_type', resourceType);
      if (resourceId) params.set('resource_id', resourceId);
      if (asOf) params.set('as_of', asOf);
      if (limit) params.set('limit', String(limit));
      if (offset) params.set('offset', String(offset));
      const query = params.toString() ? `?${params.toString()}` : '';
      const result = await request(`/audit-events${query}`, { signal });
      return assertAuditEventList(result.payload, result.correlationId);
    },

    // --- Commercial Business, Merchant Portal & Resident Commercial Directory/Voting ---
    async getCommercialOptions({ signal } = {}) {
      const { payload } = await request('/commercial/options', { signal });
      return payload;
    },

    async listCommercialPolicies({ category, buildingId, signal } = {}) {
      const params = new URLSearchParams();
      if (category) params.set('category', category);
      if (buildingId) params.set('building_id', buildingId);
      const { payload } = await request(`/commercial/policies${params.size ? `?${params}` : ''}`, { signal });
      return payload;
    },

    async createCommercialPolicy(values, { idempotencyKey, signal } = {}) {
      const { payload } = await request('/commercial/policies', {
        method: 'POST', body: values, idempotencyKey: idempotencyKey || `pol-${crypto.randomUUID()}`, signal,
      });
      return payload;
    },

    async actionCommercialPolicy(policyId, values, { idempotencyKey, signal } = {}) {
      const { payload } = await request(`/commercial/policies/${encodeURIComponent(policyId)}/actions`, {
        method: 'POST', body: values, idempotencyKey: idempotencyKey || `pol-act-${crypto.randomUUID()}`, signal,
      });
      return payload;
    },

    async listCommercialBusinesses({ buildingId, status, category, signal } = {}) {
      const params = new URLSearchParams();
      if (buildingId) params.set('building_id', buildingId);
      if (status) params.set('status', status);
      if (category) params.set('category', category);
      const { payload } = await request(`/commercial/businesses${params.size ? `?${params}` : ''}`, { signal });
      return payload;
    },

    async createCommercialBusiness(values, { idempotencyKey, signal } = {}) {
      const { payload } = await request('/commercial/businesses', {
        method: 'POST', body: values, idempotencyKey: idempotencyKey || `biz-${crypto.randomUUID()}`, signal,
      });
      return payload;
    },

    async getCommercialBusinessDetail(businessId, { signal } = {}) {
      const { payload } = await request(`/commercial/businesses/${encodeURIComponent(businessId)}`, { signal });
      return payload;
    },

    async updateCommercialBusiness(businessId, values, { idempotencyKey, signal } = {}) {
      const { payload } = await request(`/commercial/businesses/${encodeURIComponent(businessId)}`, {
        method: 'PATCH', body: values, idempotencyKey: idempotencyKey || `biz-upd-${crypto.randomUUID()}`, signal,
      });
      return payload;
    },

    async issueCommercialInvitation(businessId, values, { idempotencyKey, signal } = {}) {
      const { payload } = await request(`/commercial/businesses/${encodeURIComponent(businessId)}/invitations`, {
        method: 'POST', body: values, idempotencyKey: idempotencyKey || `biz-inv-${crypto.randomUUID()}`, signal,
      });
      return payload;
    },

    async actionCommercialInvitation(businessId, invitationId, values, { idempotencyKey, signal } = {}) {
      const { payload } = await request(
        `/commercial/businesses/${encodeURIComponent(businessId)}/invitations/${encodeURIComponent(invitationId)}/actions`,
        { method: 'POST', body: values, idempotencyKey: idempotencyKey || `biz-inv-act-${crypto.randomUUID()}`, signal },
      );
      return payload;
    },

    async changeCommercialRepresentative(businessId, values, { idempotencyKey, signal } = {}) {
      const { payload } = await request(
        `/commercial/businesses/${encodeURIComponent(businessId)}/change-representative`,
        { method: 'POST', body: values, idempotencyKey: idempotencyKey || `biz-rep-${crypto.randomUUID()}`, signal },
      );
      return payload;
    },

    async actionCommercialBusiness(businessId, values, { idempotencyKey, signal } = {}) {
      const { payload } = await request(`/commercial/businesses/${encodeURIComponent(businessId)}/actions`, {
        method: 'POST', body: values, idempotencyKey: idempotencyKey || `biz-act-${crypto.randomUUID()}`, signal,
      });
      return payload;
    },

    async getCommercialLeaseLedger(businessId, { signal } = {}) {
      const { payload } = await request(`/commercial/businesses/${encodeURIComponent(businessId)}/lease-ledger`, { signal });
      return payload;
    },

    async runCommercialBusinessCopilot(businessId, { signal } = {}) {
      const { payload } = await request(`/commercial/businesses/${encodeURIComponent(businessId)}/ai-copilot`, {
        method: 'POST', signal,
      });
      return payload;
    },

    async uploadCommercialDocument(businessId, file, { title = 'Chứng từ kinh doanh', docCategory = 'PERMIT', replacesId, idempotencyKey, signal } = {}) {
      const params = new URLSearchParams({ title, doc_category: docCategory });
      if (replacesId) params.set('replaces_id', replacesId);
      const { payload } = await request(`/commercial/businesses/${encodeURIComponent(businessId)}/documents?${params}`, {
        method: 'POST',
        rawBody: file,
        contentType: file.type || 'application/pdf',
        extraHeaders: { 'X-File-Name': encodeURIComponent(file.name || 'document.pdf') },
        idempotencyKey: idempotencyKey || `biz-doc-${crypto.randomUUID()}`,
        signal,
      });
      return payload;
    },

    async downloadCommercialDocument(documentId, { signal } = {}) {
      const linked = await request(`/commercial/documents/${encodeURIComponent(documentId)}/signed-link`, { signal });
      const query = new URLSearchParams({ token: linked.payload.token });
      return downloadFile(`/commercial/documents/${encodeURIComponent(documentId)}/download?${query}`, {
        signal, fallbackFilename: 'chung-tu-thuong-mai',
      });
    },

    async actionCommercialDocument(documentId, values, { idempotencyKey, signal } = {}) {
      const { payload } = await request(`/commercial/documents/${encodeURIComponent(documentId)}/actions`, {
        method: 'POST', body: values, idempotencyKey: idempotencyKey || `doc-act-${crypto.randomUUID()}`, signal,
      });
      return payload;
    },

    async createCommercialLicense(businessId, values, { idempotencyKey, signal } = {}) {
      const { payload } = await request(`/commercial/businesses/${encodeURIComponent(businessId)}/licenses`, {
        method: 'POST', body: values, idempotencyKey: idempotencyKey || `lic-${crypto.randomUUID()}`, signal,
      });
      return payload;
    },

    async actionCommercialLicense(licenseId, values, { idempotencyKey, signal } = {}) {
      const { payload } = await request(`/commercial/licenses/${encodeURIComponent(licenseId)}/actions`, {
        method: 'POST', body: values, idempotencyKey: idempotencyKey || `lic-act-${crypto.randomUUID()}`, signal,
      });
      return payload;
    },

    async runCommercialLicensePreflight(licenseId, { signal } = {}) {
      const { payload } = await request(`/commercial/licenses/${encodeURIComponent(licenseId)}/preflight`, {
        method: 'POST', signal,
      });
      return payload;
    },

    async listCommercialComplianceTasks({ status = 'OPEN', buildingId, signal } = {}) {
      const params = new URLSearchParams();
      if (status) params.set('status', status);
      if (buildingId) params.set('building_id', buildingId);
      const { payload } = await request(`/commercial/compliance-tasks${params.size ? `?${params}` : ''}`, { signal });
      return payload;
    },

    async actionCommercialComplianceTask(taskId, values, { idempotencyKey, signal } = {}) {
      const { payload } = await request(`/commercial/compliance-tasks/${encodeURIComponent(taskId)}/actions`, {
        method: 'POST', body: values, idempotencyKey: idempotencyKey || `ctask-${crypto.randomUUID()}`, signal,
      });
      return payload;
    },

    async listCommercialFitouts({ businessId, status, signal } = {}) {
      const params = new URLSearchParams();
      if (businessId) params.set('business_id', businessId);
      if (status) params.set('status', status);
      const { payload } = await request(`/commercial/fitouts${params.size ? `?${params}` : ''}`, { signal });
      return payload;
    },

    async createCommercialFitout(businessId, values, { idempotencyKey, signal } = {}) {
      const { payload } = await request(`/commercial/businesses/${encodeURIComponent(businessId)}/fitouts`, {
        method: 'POST', body: values, idempotencyKey: idempotencyKey || `fit-${crypto.randomUUID()}`, signal,
      });
      return payload;
    },

    async actionCommercialFitout(fitoutId, values, { idempotencyKey, signal } = {}) {
      const { payload } = await request(`/commercial/fitouts/${encodeURIComponent(fitoutId)}/actions`, {
        method: 'POST', body: values, idempotencyKey: idempotencyKey || `fit-act-${crypto.randomUUID()}`, signal,
      });
      return payload;
    },

    async runCommercialFitoutCopilot(fitoutId, { signal } = {}) {
      const { payload } = await request(`/commercial/fitouts/${encodeURIComponent(fitoutId)}/ai-copilot`, {
        method: 'POST', signal,
      });
      return payload;
    },

    async listCommercialStaffCards({ businessId, q, status, signal } = {}) {
      const params = new URLSearchParams();
      if (businessId) params.set('business_id', businessId);
      if (q) params.set('q', q);
      if (status) params.set('status', status);
      const { payload } = await request(`/commercial/staff-cards${params.size ? `?${params}` : ''}`, { signal });
      return payload;
    },

    async createCommercialStaffCard(businessId, values, { idempotencyKey, signal } = {}) {
      const { payload } = await request(`/commercial/businesses/${encodeURIComponent(businessId)}/staff-cards`, {
        method: 'POST', body: values, idempotencyKey: idempotencyKey || `msc-${crypto.randomUUID()}`, signal,
      });
      return payload;
    },

    async actionCommercialStaffCard(cardId, values, { idempotencyKey, signal } = {}) {
      const { payload } = await request(`/commercial/staff-cards/${encodeURIComponent(cardId)}/actions`, {
        method: 'POST', body: values, idempotencyKey: idempotencyKey || `msc-act-${crypto.randomUUID()}`, signal,
      });
      return payload;
    },

    async listStaffAmenityProposals({ targetBuildingId, status, signal } = {}) {
      const params = new URLSearchParams();
      if (targetBuildingId) params.set('target_building_id', targetBuildingId);
      if (status) params.set('status', status);
      const { payload } = await request(`/commercial/amenity-proposals${params.size ? `?${params}` : ''}`, { signal });
      return payload;
    },

    async actionStaffAmenityProposal(proposalId, values, { idempotencyKey, signal } = {}) {
      const { payload } = await request(`/commercial/amenity-proposals/${encodeURIComponent(proposalId)}/actions`, {
        method: 'POST', body: values, idempotencyKey: idempotencyKey || `prop-act-${crypto.randomUUID()}`, signal,
      });
      return payload;
    },

    async getAmenityDemandSummary({ targetBuildingId, signal } = {}) {
      const params = new URLSearchParams();
      if (targetBuildingId) params.set('target_building_id', targetBuildingId);
      const { payload } = await request(`/commercial/amenity-proposals/ai-summary${params.size ? `?${params}` : ''}`, { signal });
      return payload;
    },

    async listResidentBusinesses({ category, buildingId, q, signal } = {}) {
      const params = new URLSearchParams();
      if (category) params.set('category', category);
      if (buildingId) params.set('building_id', buildingId);
      if (q) params.set('q', q);
      const { payload } = await request(`/resident/businesses${params.size ? `?${params}` : ''}`, { signal });
      return payload;
    },

    async getResidentBusinessRecommendations({ unitId, limit = 4, signal } = {}) {
      const params = new URLSearchParams({ limit: String(limit) });
      if (unitId) params.set('unit_id', unitId);
      const { payload } = await request(`/resident/businesses/recommendations?${params}`, { signal });
      return payload;
    },

    async getResidentBusinessDetail(businessId, { signal } = {}) {
      const { payload } = await request(`/resident/businesses/${encodeURIComponent(businessId)}`, { signal });
      return payload;
    },

    async listResidentAmenityProposals({ unitId, targetBuildingId, status, signal } = {}) {
      const params = new URLSearchParams();
      if (unitId) params.set('unit_id', unitId);
      if (targetBuildingId) params.set('target_building_id', targetBuildingId);
      if (status) params.set('status', status);
      const { payload } = await request(`/resident/amenity-proposals${params.size ? `?${params}` : ''}`, { signal });
      return payload;
    },

    async checkSimilarAmenityProposals(values, { signal } = {}) {
      const { payload } = await request('/resident/amenity-proposals/check-similar', {
        method: 'POST', body: values, signal,
      });
      return payload;
    },

    async createResidentAmenityProposal(values, { idempotencyKey, signal } = {}) {
      const { payload } = await request('/resident/amenity-proposals', {
        method: 'POST', body: values, idempotencyKey: idempotencyKey || `prop-${crypto.randomUUID()}`, signal,
      });
      return payload;
    },

    async castResidentAmenityVote(proposalId, unitId, { idempotencyKey, signal } = {}) {
      const { payload } = await request(`/resident/amenity-proposals/${encodeURIComponent(proposalId)}/votes`, {
        method: 'POST', body: { unit_id: unitId }, idempotencyKey: idempotencyKey || `vote-${crypto.randomUUID()}`, signal,
      });
      return payload;
    },

    async withdrawResidentAmenityVote(proposalId, unitId, { idempotencyKey, signal } = {}) {
      const { payload } = await request(`/resident/amenity-proposals/${encodeURIComponent(proposalId)}/votes/withdraw`, {
        method: 'POST', body: { unit_id: unitId }, idempotencyKey: idempotencyKey || `unvote-${crypto.randomUUID()}`, signal,
      });
      return payload;
    },

    async getKnowledgeGovernance({ buildingId, unansweredStatus, department, signal } = {}) {
      const params = new URLSearchParams();
      if (buildingId) params.set('building_id', buildingId);
      if (unansweredStatus) params.set('unanswered_status', unansweredStatus);
      if (department) params.set('department', department);
      const { payload } = await request(`/portal/assistant/knowledge-admin/governance${params.size ? `?${params}` : ''}`, { signal });
      return payload;
    },

    async uploadKnowledgeGuideFile(file, { buildingId, department, previousId, changeReason, idempotencyKey, signal } = {}) {
      const params = new URLSearchParams();
      if (buildingId) params.set('building_id', buildingId);
      if (department) params.set('department', department);
      if (previousId) params.set('previous_id', previousId);
      if (changeReason) params.set('change_reason', changeReason);
      if (file?.name) params.set('filename', file.name);
      const { payload } = await request(`/portal/assistant/knowledge-admin/upload${params.size ? `?${params}` : ''}`, {
        method: 'POST',
        rawBody: file,
        contentType: file?.type || 'application/octet-stream',
        extraHeaders: { 'X-File-Name': encodeURIComponent(file?.name || 'guide.txt') },
        idempotencyKey: idempotencyKey || `know-up-${crypto.randomUUID()}`,
        signal,
      });
      return payload;
    },

    async previewKnowledgeChunks(values, { signal } = {}) {
      const { payload } = await request('/portal/assistant/knowledge-admin/preview', {
        method: 'POST', body: values, signal,
      });
      return payload;
    },

    async getKnowledgeVersions(contentId, { signal } = {}) {
      const { payload } = await request(`/portal/assistant/knowledge-admin/versions/${encodeURIComponent(contentId)}`, { signal });
      return payload;
    },

    async syncKnowledgeIndex(contentId, { signal } = {}) {
      const { payload } = await request(`/portal/assistant/knowledge-admin/sync/${encodeURIComponent(contentId)}`, {
        method: 'POST', signal,
      });
      return payload;
    },

    async reindexAllKnowledgeGuides({ signal } = {}) {
      const { payload } = await request('/portal/assistant/knowledge-admin/reindex-all', {
        method: 'POST', signal,
      });
      return payload;
    },

    async resolveUnansweredQuestion(questionId, values, { idempotencyKey, signal } = {}) {
      const { payload } = await request(`/portal/assistant/knowledge-admin/unanswered/${encodeURIComponent(questionId)}/resolve`, {
        method: 'POST',
        body: values,
        idempotencyKey: idempotencyKey || `unans-${crypto.randomUUID()}`,
        signal,
      });
      return payload;
    },

    async listAssistantMemories({ memoryType, signal } = {}) {
      const params = new URLSearchParams();
      if (memoryType) params.set('memory_type', memoryType);
      const { payload } = await request(`/portal/assistant/memories${params.size ? `?${params}` : ''}`, { signal });
      return payload;
    },

    async saveAssistantMemory(values, { signal } = {}) {
      const { payload } = await request('/portal/assistant/memories', {
        method: 'POST', body: values, signal,
      });
      return payload;
    },

    async deleteAssistantMemory(memoryId, { signal } = {}) {
      const { payload } = await request(`/portal/assistant/memories/${encodeURIComponent(memoryId)}/delete`, {
        method: 'POST', signal,
      });
      return payload;
    },

    async clearAssistantMemories(values = {}, { signal } = {}) {
      const { payload } = await request('/portal/assistant/memories/clear', {
        method: 'POST', body: values, signal,
      });
      return payload;
    },

    async getAiAnalyticsForecast({ buildingId, signal } = {}) {
      const params = new URLSearchParams();
      if (buildingId) params.set('building_id', buildingId);
      const { payload } = await request(`/portal/assistant/analytics-forecast${params.size ? `?${params}` : ''}`, { signal });
      return payload;
    },

    async getAiQualityEvaluation({ signal } = {}) {
      const { payload } = await request('/portal/assistant/quality-evaluation', { signal });
      return payload;
    },

    async runAiQualityEvaluation({ mode = 'benchmark_1000', signal } = {}) {
      const params = new URLSearchParams();
      if (mode) params.set('mode', mode);
      const { payload } = await request(`/portal/assistant/quality-evaluation/run${params.size ? `?${params}` : ''}`, {
        method: 'POST', signal,
      });
      return payload;
    },

    subscribeRealtimeEvents(listener) {
      return realtimeHub.subscribe(listener);
    },

    clearSession,
    hasSession: () => Boolean(accessToken),
  };
}
