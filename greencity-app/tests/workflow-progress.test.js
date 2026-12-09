import test from 'node:test';
import assert from 'node:assert/strict';

import {
  buildWorkflowModel,
  formatDurationLabel,
  pickPrimaryWorkOrder,
  summarizeListTaskWorkflow,
} from '../src/data/workflowProgress.js';
import { mapServiceRequest } from '../src/data/serviceRequestView.js';
import { createApiClient } from '../src/services/apiClient.js';

const NOW = new Date('2026-12-03T12:00:00Z');
const FUTURE_SLA = '2026-12-03T16:00:00Z';
const PAST_SLA = '2026-12-03T08:45:00Z'; // 3h 15m overdue

function baseRequest(overrides = {}) {
  return {
    id: 'req-1',
    code: 'SR-2026-001',
    title: 'Kiểm tra hệ thống chiếu sáng tầng 4',
    description: 'Đèn hành lang tầng 4 nhấp nháy từ sáng.',
    priority: 'HIGH',
    status: 'NEW',
    created_at: '2026-12-03T06:00:00Z',
    sla_started_at: '2026-12-03T06:00:00Z',
    sla_duration_minutes: 240,
    sla_deadline: FUTURE_SLA,
    sla_breached_at: null,
    sla_paused: false,
    owner_account_id: 'acc-cskh',
    owner_name: 'Nguyễn Thu Hà',
    created_by_name: 'Anh Hoàng',
    building_name: 'Tòa A',
    unit_number: 'A-0402',
    resolved_at: null,
    closed_at: null,
    csat_score: null,
    version: 1,
    workflow_events: [],
    ...overrides,
  };
}

function baseOrder(overrides = {}) {
  return {
    id: 'wo-1',
    code: 'WO-2026-001',
    title: 'Xử lý đèn hành lang',
    description: 'Kiểm tra aptomat và thay bóng.',
    status: 'DRAFT',
    assigned_to_id: null,
    assigned_to_name: null,
    accepted_by_name: null,
    assignment_pending: false,
    assignment_needs_redispatch: false,
    maintenance_deferred_until: null,
    rework_reason: null,
    result_summary: null,
    checklist: [
      { id: 'c1', label: 'Kiểm tra nguồn', is_required: true, is_completed: true },
      { id: 'c2', label: 'Thay bóng đèn', is_required: true, is_completed: false },
    ],
    evidence_count: 1,
    created_at: '2026-12-03T06:30:00Z',
    updated_at: '2026-12-03T07:00:00Z',
    completed_at: null,
    closed_at: null,
    version: 1,
    ...overrides,
  };
}

test('formatDurationLabel formats minutes, hours and days cleanly', () => {
  assert.equal(formatDurationLabel(30 * 1000), 'dưới 1 phút');
  assert.equal(formatDurationLabel(45 * 60 * 1000), '45 phút');
  assert.equal(formatDurationLabel((3 * 60 + 15) * 60 * 1000), '3 giờ 15 phút');
  assert.equal(formatDurationLabel(26 * 60 * 60 * 1000), '1 ngày 2 giờ');
});

test('NEW request maps to active Step 2 (CSKH) when within SLA and stuck when overdue', () => {
  const onTime = buildWorkflowModel({ request: baseRequest({ status: 'NEW' }), workOrders: [], now: NOW });
  assert.equal(onTime.currentStep, 1);
  assert.equal(onTime.isStuck, false);
  assert.equal(onTime.alertTone, 'active');
  assert.deepEqual(onTime.steps.map(s => s.status), ['completed', 'active', 'pending', 'pending', 'pending']);

  const overdue = buildWorkflowModel({
    request: baseRequest({ status: 'NEW', sla_deadline: PAST_SLA }),
    workOrders: [],
    now: NOW,
  });
  assert.equal(overdue.currentStep, 1);
  assert.equal(overdue.isStuck, true);
  assert.equal(overdue.alertTone, 'stuck');
  assert.equal(overdue.stuckDuration, 'Trễ 3 giờ 15 phút');
  assert.equal(overdue.steps[1].status, 'stuck');
});

test('WAITING_INFO flags Step 2 as stuck while respecting paused SLA', () => {
  const model = buildWorkflowModel({
    request: baseRequest({ status: 'WAITING_INFO', sla_deadline: PAST_SLA, sla_paused: true }),
    workOrders: [],
    now: NOW,
  });
  assert.equal(model.currentStep, 1);
  assert.equal(model.isStuck, true);
  assert.equal(model.isSlaOverdue, false);
  assert.equal(model.stuckDuration, 'Tạm dừng tính hạn');
});

test('DRAFT work order maps to Step 3 (Technical Lead) and flags redispatch bottleneck', () => {
  const draft = buildWorkflowModel({
    request: baseRequest({ status: 'IN_PROGRESS' }),
    workOrders: [baseOrder({ status: 'DRAFT' })],
    now: NOW,
  });
  assert.equal(draft.currentStep, 2);
  assert.equal(draft.isStuck, false);
  assert.deepEqual(draft.steps.map(s => s.status), ['completed', 'completed', 'active', 'pending', 'pending']);

  const redispatch = buildWorkflowModel({
    request: baseRequest({ status: 'IN_PROGRESS' }),
    workOrders: [baseOrder({ status: 'DRAFT', assignment_needs_redispatch: true })],
    now: NOW,
  });
  assert.equal(redispatch.currentStep, 2);
  assert.equal(redispatch.isStuck, true);
  assert.equal(redispatch.steps[2].status, 'stuck');
});

test('IN_PROGRESS work order maps to Step 4 (Technician) with checklist progress and rework bottleneck', () => {
  const active = buildWorkflowModel({
    request: baseRequest({ status: 'IN_PROGRESS' }),
    workOrders: [baseOrder({ status: 'IN_PROGRESS', assigned_to_id: 'tech-1', assigned_to_name: 'Lê Minh Tuấn' })],
    now: NOW,
  });
  assert.equal(active.currentStep, 3);
  assert.equal(active.isStuck, false);
  assert.equal(active.steps[3].assignee, 'Lê Minh Tuấn');
  assert.equal(active.steps[3].time, 'Checklist 1/2');

  const rework = buildWorkflowModel({
    request: baseRequest({ status: 'IN_PROGRESS' }),
    workOrders: [baseOrder({
      status: 'IN_PROGRESS',
      assigned_to_id: 'tech-1',
      assigned_to_name: 'Lê Minh Tuấn',
      rework_reason: 'Kiểm tra thêm công tắc tầng 4.',
    })],
    now: NOW,
  });
  assert.equal(rework.currentStep, 3);
  assert.equal(rework.isStuck, true);
  assert.match(rework.stuckReason, /Kiểm tra thêm công tắc tầng 4/);
});

test('WAITING_ACCEPTANCE and RESOLVED map to Step 5; CLOSED completes 5/5 unless recheck is pending', () => {
  const waiting = buildWorkflowModel({
    request: baseRequest({ status: 'IN_PROGRESS' }),
    workOrders: [baseOrder({ status: 'WAITING_ACCEPTANCE', assigned_to_id: 'tech-1', assigned_to_name: 'Lê Minh Tuấn' })],
    now: NOW,
  });
  assert.equal(waiting.currentStep, 4);
  assert.equal(waiting.isCompleted, false);
  assert.deepEqual(waiting.steps.map(s => s.status), ['completed', 'completed', 'completed', 'completed', 'active']);

  const closed = buildWorkflowModel({
    request: baseRequest({ status: 'CLOSED', closed_at: '2026-12-03T11:30:00Z', csat_score: 5 }),
    workOrders: [baseOrder({ status: 'CLOSED', accepted_by_name: 'Trần Quốc Bảo' })],
    now: NOW,
  });
  assert.equal(closed.isCompleted, true);
  assert.equal(closed.completedCount, 5);
  assert.equal(closed.alertTone, 'completed');
  assert.deepEqual(closed.steps.map(s => s.status), ['completed', 'completed', 'completed', 'completed', 'completed']);

  const closedRecheck = buildWorkflowModel({
    request: baseRequest({
      status: 'CLOSED',
      closed_at: '2026-12-03T11:00:00Z',
      resident_recheck: { id: 'rc-1', state: 'PENDING', message: 'Đèn vẫn nhấp nháy.', requested_at: '2026-12-03T11:30:00Z' },
    }),
    workOrders: [baseOrder({ status: 'CLOSED' })],
    now: NOW,
  });
  assert.equal(closedRecheck.isCompleted, false);
  assert.equal(closedRecheck.isStuck, true);
  assert.equal(closedRecheck.currentStep, 4);
});

test('pickPrimaryWorkOrder prioritizes rework and active orders over cancelled/closed ones', () => {
  const cancelled = baseOrder({ id: 'wo-old', status: 'CANCELLED', version: 3 });
  const active = baseOrder({ id: 'wo-live', status: 'IN_PROGRESS', version: 1 });
  const rework = baseOrder({ id: 'wo-rework', status: 'IN_PROGRESS', rework_reason: 'Làm lại', version: 2 });
  assert.equal(pickPrimaryWorkOrder([cancelled, active]).id, 'wo-live');
  assert.equal(pickPrimaryWorkOrder([cancelled, active, rework]).id, 'wo-rework');
});

test('summarizeListTaskWorkflow reflects server list metadata accurately', () => {
  const mapped = mapServiceRequest({
    id: 'r1',
    code: 'SR-01',
    title: 'Sửa ống nước',
    unit_id: 'u1',
    unit_number: 'A-101',
    building_id: 'b1',
    building_code: 'A',
    building_name: 'Tòa A',
    status: 'IN_PROGRESS',
    priority: 'HIGH',
    sla_deadline: FUTURE_SLA,
    sla_paused: false,
    created_at: '2026-12-03T06:00:00Z',
    work_order_count: 1,
    active_work_order_status: 'IN_PROGRESS',
    active_work_order_has_rework: true,
  }, NOW);
  const summary = summarizeListTaskWorkflow(mapped, NOW);
  assert.equal(summary.tone, 'stuck');
  assert.equal(summary.stepNumber, 4);
  assert.equal(summary.badge, 'Kẹt bước 4');
});

test('CSKH_DIRECT uses 3-step adaptive workflow across TRIAGED, RESOLVED, CLOSED and overdue SLA', () => {
  const triaged = buildWorkflowModel({
    request: baseRequest({
      status: 'TRIAGED',
      routing_department: 'CSKH_DIRECT',
      routing_status: 'ROUTED',
      routing_note: 'Giải đáp quy trình đăng ký thẻ xe cho cư dân.',
    }),
    workOrders: [],
    now: NOW,
  });
  assert.equal(triaged.totalSteps, 3);
  assert.equal(triaged.steps.length, 3);
  assert.equal(triaged.routingDepartment, 'CSKH_DIRECT');
  assert.equal(triaged.currentStep, 1);
  assert.equal(triaged.isStuck, false);
  assert.deepEqual(triaged.steps.map(s => s.status), ['completed', 'active', 'pending']);

  const resolved = buildWorkflowModel({
    request: baseRequest({
      status: 'RESOLVED',
      routing_department: 'CSKH_DIRECT',
      routing_status: 'RESOLVED',
      routing_result_summary: 'Đã hướng dẫn cư dân hoàn tất đăng ký thẻ xe tại quầy lễ tân.',
      resolved_at: '2026-12-03T10:30:00Z',
    }),
    workOrders: [],
    now: NOW,
  });
  assert.equal(resolved.totalSteps, 3);
  assert.equal(resolved.currentStep, 2);
  assert.equal(resolved.isCompleted, false);
  assert.deepEqual(resolved.steps.map(s => s.status), ['completed', 'completed', 'active']);

  const closed = buildWorkflowModel({
    request: baseRequest({
      status: 'CLOSED',
      routing_department: 'CSKH_DIRECT',
      routing_status: 'RESOLVED',
      routing_result_summary: 'Đã hướng dẫn xong.',
      closed_at: '2026-12-03T11:30:00Z',
    }),
    workOrders: [],
    now: NOW,
  });
  assert.equal(closed.totalSteps, 3);
  assert.equal(closed.isCompleted, true);
  assert.equal(closed.completedCount, 3);
  assert.deepEqual(closed.steps.map(s => s.status), ['completed', 'completed', 'completed']);

  const overdue = buildWorkflowModel({
    request: baseRequest({
      status: 'TRIAGED',
      routing_department: 'CSKH_DIRECT',
      sla_deadline: PAST_SLA,
    }),
    workOrders: [],
    now: NOW,
  });
  assert.equal(overdue.isStuck, true);
  assert.equal(overdue.steps[1].status, 'stuck');
});

test('CLEANING and SECURITY use 4-step adaptive workflow with rework and closure', () => {
  const cleaningRouted = buildWorkflowModel({
    request: baseRequest({
      status: 'TRIAGED',
      routing_department: 'CLEANING',
      routing_status: 'ROUTED',
      routing_assignee_name: 'Chị Nguyễn Thị Lan',
      routing_note: 'Vệ sinh mùi hôi hành lang tầng 5.',
    }),
    workOrders: [],
    now: NOW,
  });
  assert.equal(cleaningRouted.totalSteps, 4);
  assert.equal(cleaningRouted.steps.length, 4);
  assert.equal(cleaningRouted.currentStep, 2);
  assert.equal(cleaningRouted.steps[2].iconKey, 'cleaning');
  assert.equal(cleaningRouted.steps[2].assignee, 'Chị Nguyễn Thị Lan');
  assert.deepEqual(cleaningRouted.steps.map(s => s.status), ['completed', 'completed', 'active', 'pending']);

  const cleaningRework = buildWorkflowModel({
    request: baseRequest({
      status: 'IN_PROGRESS',
      routing_department: 'CLEANING',
      routing_status: 'REWORK',
      routing_rework_reason: 'Còn vết dầu gần cửa thang máy.',
    }),
    workOrders: [],
    now: NOW,
  });
  assert.equal(cleaningRework.totalSteps, 4);
  assert.equal(cleaningRework.currentStep, 2);
  assert.equal(cleaningRework.isStuck, true);
  assert.equal(cleaningRework.steps[2].status, 'stuck');
  assert.match(cleaningRework.stuckReason, /Còn vết dầu gần cửa thang máy/);

  const securityResolved = buildWorkflowModel({
    request: baseRequest({
      status: 'RESOLVED',
      routing_department: 'SECURITY',
      routing_status: 'RESOLVED',
      routing_assignee_name: 'Anh Phạm An Ninh',
      routing_result_summary: 'Đã nhắc nhở và giải tán nhóm gây ồn tại sân chung.',
      resolved_at: '2026-12-03T11:00:00Z',
    }),
    workOrders: [],
    now: NOW,
  });
  assert.equal(securityResolved.totalSteps, 4);
  assert.equal(securityResolved.currentStep, 3);
  assert.equal(securityResolved.steps[2].iconKey, 'security');
  assert.deepEqual(securityResolved.steps.map(s => s.status), ['completed', 'completed', 'completed', 'active']);

  const securityClosed = buildWorkflowModel({
    request: baseRequest({
      status: 'CLOSED',
      routing_department: 'SECURITY',
      routing_status: 'RESOLVED',
      closed_at: '2026-12-03T11:45:00Z',
    }),
    workOrders: [],
    now: NOW,
  });
  assert.equal(securityClosed.totalSteps, 4);
  assert.equal(securityClosed.isCompleted, true);
  assert.equal(securityClosed.completedCount, 4);
});

test('summarizeListTaskWorkflow handles 3-step CSKH_DIRECT and 4-step CLEANING/SECURITY', () => {
  const cskhDirect = mapServiceRequest({
    id: 'r-direct',
    code: 'SR-DIR-01',
    title: 'Hỏi thủ tục đăng ký thẻ xe',
    unit_id: 'u1',
    unit_number: 'A-201',
    building_id: 'b1',
    building_code: 'A',
    building_name: 'Tòa A',
    status: 'TRIAGED',
    priority: 'LOW',
    sla_deadline: FUTURE_SLA,
    sla_paused: false,
    created_at: '2026-12-03T06:00:00Z',
    routing_department: 'CSKH_DIRECT',
    routing_status: 'ROUTED',
    version: 2,
  }, NOW);
  const directSummary = summarizeListTaskWorkflow(cskhDirect, NOW);
  assert.equal(directSummary.totalSteps, 3);
  assert.equal(directSummary.stepNumber, 2);
  assert.equal(directSummary.badge, 'Bước 2/3');

  const cleaningRework = mapServiceRequest({
    id: 'r-cln',
    code: 'SR-CLN-01',
    title: 'Vệ sinh hành lang tầng 3',
    unit_id: null,
    unit_number: null,
    building_id: 'b1',
    building_code: 'A',
    building_name: 'Tòa A',
    status: 'IN_PROGRESS',
    priority: 'MEDIUM',
    sla_deadline: FUTURE_SLA,
    sla_paused: false,
    created_at: '2026-12-03T06:00:00Z',
    routing_department: 'CLEANING',
    routing_status: 'REWORK',
    routing_rework_reason: 'Lau lại góc thang máy',
    version: 3,
  }, NOW);
  const clnSummary = summarizeListTaskWorkflow(cleaningRework, NOW);
  assert.equal(clnSummary.totalSteps, 4);
  assert.equal(clnSummary.tone, 'stuck');
  assert.equal(clnSummary.stepNumber, 3);
  assert.equal(clnSummary.badge, 'Kẹt bước 3');
});

test('apiClient supports department filtering, cleaning/security assignees, and department-action', async () => {
  const calls = [];
  const fetchImpl = async (url, init = {}) => {
    calls.push({ url, method: init.method || 'GET', body: init.body ? JSON.parse(init.body) : null });
    if (url.includes('/service-requests?')) {
      return new Response(JSON.stringify({
        items: [],
        total: 0,
        page: 1,
        page_size: 20,
        status_counts: { all: 0 },
      }), { status: 200, headers: { 'Content-Type': 'application/json' } });
    }
    if (url.includes('/assignees?purpose=cleaning')) {
      return new Response(JSON.stringify([
        { id: 'acc-cln', full_name: 'Nguyễn Vệ Sinh', role: 'cleaning' },
      ]), { status: 200, headers: { 'Content-Type': 'application/json' } });
    }
    if (url.includes('/department-action')) {
      return new Response(JSON.stringify(baseRequest({
        tenant_id: 't-1',
        site_id: 's-1',
        building_id: 'b-1',
        unit_id: 'u-1',
        category_id: 'cat-1',
        linked_request_id: null,
        status: 'RESOLVED',
        routing_department: 'CLEANING',
        routing_status: 'RESOLVED',
        routing_result_summary: 'Đã vệ sinh sạch sẽ.',
        version: 3,
      })), { status: 200, headers: { 'Content-Type': 'application/json' } });
    }
    return new Response('{}', { status: 404, headers: { 'Content-Type': 'application/json' } });
  };
  const client = createApiClient({ fetchImpl, getToken: () => 'tok' });

  await client.listServiceRequests({ department: 'CLEANING', page: 1, page_size: 20 });
  const people = await client.listServiceRequestAssignees('req-1', 'cleaning');
  const updated = await client.performServiceRequestDepartmentAction('req-1', {
    expected_version: 2,
    action: 'RESOLVE',
    result_summary: 'Đã vệ sinh sạch sẽ.',
  });

  assert.match(calls[0].url, /department=CLEANING/);
  assert.equal(people[0].role, 'cleaning');
  assert.equal(calls[2].method, 'POST');
  assert.deepEqual(calls[2].body, {
    expected_version: 2,
    action: 'RESOLVE',
    result_summary: 'Đã vệ sinh sạch sẽ.',
  });
  assert.equal(updated.routing_status, 'RESOLVED');
});
