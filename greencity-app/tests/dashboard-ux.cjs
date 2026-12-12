const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { randomUUID } = require('node:crypto');

const output = path.resolve(__dirname, '../artifacts/dashboard-ux');
fs.mkdirSync(output, { recursive: true });

(async () => {
  const browser = await chromium.launch({ headless: true, channel: 'msedge' });
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: 'vi-VN' });
  const page = await context.newPage();
  const checks = [];
  const errors = [];
  const check = (name, value = true) => { assert.ok(value, name); checks.push(name); console.log(`PASS ${name}`); };
  page.on('pageerror', error => errors.push(error.message));

  const siteId = randomUUID();
  let currentRole = 'director';
  let additionalRoles = [];
  let shouldFailDashboard = false;
  let shouldLoseDashboardConnection = false;
  const dashboardRequests = [];
  const overviewQueueRequests = [];
  const serviceRequestListCalls = [];
  const notificationRequests = [];
  const outboxRequests = [];
  const cutoff = '2026-09-15T02:00:00Z';
  const incidentId = randomUUID();
  const bldgId = randomUUID();
  const pendingParcelId = randomUUID();
  const pendingParcelRow = {
    id: pendingParcelId,
    tenant_id: randomUUID(),
    site_id: siteId,
    building_id: bldgId,
    unit_id: randomUUID(),
    recipient_person_id: null,
    parcel_code: 'BP-W1-9901',
    carrier_reference: 'GHN-9901',
    recipient_name_snapshot: 'Lê Minh Khôi',
    recipient_contact_snapshot: '090***8899',
    storage_location: 'Tủ A-04',
    pin_attempt_count: 0,
    pin_locked_until: null,
    status: 'READY_FOR_PICKUP',
    received_at: cutoff,
    ready_for_pickup_at: cutoff,
    handed_over_at: null,
    handed_over_by_id: null,
    exception_reason: null,
    created_by_id: randomUUID(),
    updated_by_id: randomUUID(),
    created_at: cutoff,
    updated_at: cutoff,
    version: 1,
  };
  const briefMode = process.argv.includes('--executive-brief');
  let failBriefOptions = briefMode;
  const briefBuilding = randomUUID();
  const briefCalls = [];
  const briefSourceCalls = [];
  const briefCutoff = '2026-09-17T09:00:00Z';
  const previousBriefCutoff = '2026-09-10T09:00:00Z';
  const taskReworkMetric = 'weekly_cleaning_task_rework';
  const requestReworkMetric = 'weekly_cleaning_request_rework';
  const growingCategoryId = randomUUID();
  const cleaningTask = {
    id: randomUUID(), shift_id: randomUUID(), route_id: randomUUID(), route_code: 'VE-SINH-01', route_name: 'Tuyến sảnh',
    area_id: randomUUID(), area_code: 'SANH', area_name: 'Sảnh chung cần làm lại', tenant_id: randomUUID(), site_id: siteId,
    building_id: bldgId, status: 'REWORK_REQUIRED', scheduled_start_at: cutoff, scheduled_end_at: briefCutoff,
    submitted_at: briefCutoff, version: 2, checklist: [],
  };
  const priorCleaningRequestId = randomUUID();
  const cleaningLookups = [];
  let failCleaningLists = false;
  const recheckRequestId = randomUUID();
  const pendingDossierId = randomUUID();
  const pendingDossierRow = {
    id: pendingDossierId, version: 1, kind: 'MOVE_IN', status: 'SUBMITTED',
    title: 'Đăng ký chuyển vào căn W1-1208', valid_from: '2026-09-20', valid_to: null,
    created_at: cutoff, data: { full_name: 'Trần Gia Bảo', relationship_type: 'family_member' },
  };
  const recheckPhotoId = randomUUID();
  const recheckPhoto = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aPwoAAAAASUVORK5CYII=', 'base64');
  const recheckRequest = {
    id: recheckRequestId, tenant_id: randomUUID(), site_id: siteId, building_id: bldgId,
    category_id: randomUUID(), unit_id: randomUUID(), linked_request_id: null, owner_account_id: randomUUID(),
    code: 'PA-CAN-XEM-LAI', title: 'Đèn hành lang chớp tắt', description: 'Đèn gần cầu thang.',
    request_location: 'Tòa A · Căn 0302',
    priority: 'MEDIUM', status: 'CLOSED', sla_started_at: cutoff, sla_deadline: cutoff, version: 5,
    resident_recheck: { id: randomUUID(), state: 'PENDING', requested_at: cutoff, photo_id: recheckPhotoId,
      message: 'Đèn vẫn chớp tắt sau khi thay bóng.' },
  };
  const recheckSignal = {
    code: 'RECHECK_PENDING', since: recheckRequest.resident_recheck.requested_at,
    source_id: recheckRequest.resident_recheck.id, reason: recheckRequest.resident_recheck.message,
  };
  let recheckDecisions = 0;
  let inspectionOrder;
  const corrAuditId = randomUUID();
  const billingReviewId = randomUUID();
  const billingUnit = randomUUID();
  const billingNoticeId = randomUUID();
  const billingReason = 'Kiểm tra lại khoản thu bổ sung của căn hộ.';
  const billingRow = {
    id: billingReviewId, billing_run_id: randomUUID(), version: 3, status: 'SUBMITTED', issued_invoice_ids: [],
    snapshot: { invoices: [{ billing_account_id: randomUUID(), unit_id: billingUnit, total_vnd: 960000,
      items: [{ description: 'Chi phí bổ sung', amount_vnd: 60000, source_pending_charge_id: randomUUID() }] }] },
  };
  const billingCommands = [];
  let billingNoticeReadAt = null;
  const billingNotice = (template_code, title, read_at) => ({
    id: billingNoticeId, domain_event_id: randomUUID(), template_code, created_at: cutoff, read_at,
    requires_work: true, delivery_status: 'PUBLISHED',
    template_snapshot: { title, body: 'Kỳ 2026-09 · Tòa A', billing_review_id: billingReviewId, total_vnd: 960000 },
  });
  const registrationRows = ['Hồ sơ email', 'Hồ sơ tại quầy', 'Hồ sơ cần bổ sung'].map((full_name, index) => ({
    id: randomUUID(), version: 1, status: 'SUBMITTED', full_name, unit_number: `A-10${index + 1}`,
    building_name: 'Tòa A', relationship_type: 'family_member', residency_type: 'TEMPORARY',
    owner_confirmed: index !== 1, existing_account: false, duplicate_identity: false,
    activation_delivery: null, email_masked: index === 0 ? 'c***@example.invalid' : null,
  }));
  const registrationCommands = [];
  const guardId = randomUUID();
  const guardShiftId = randomUUID();
  const patrolId = randomUUID();
  const patrol = {
    id: patrolId, security_shift_id: guardShiftId, patrol_point_id: randomUUID(), patrol_point_code: 'TRA-01',
    patrol_point_name: 'Sảnh chính', building_id: bldgId, window_start_at: cutoff,
    window_end_at: '2026-09-15T02:30:00Z', status: 'SCHEDULED', version: 1, logs: [],
  };
  const reviewRequests = [];
  const staffOverviewRequests = [];
  let auditRequest;

  await context.route('**/api/v1/**', async route => {
    const request = route.request();
    const url = new URL(request.url());
    const headers = { 'Content-Type': 'application/json', 'X-Correlation-ID': randomUUID() };
    const respond = (payload, status = 200) => route.fulfill({ status, headers, body: JSON.stringify(payload) });

    if (url.pathname.endsWith('/auth/login')) return respond({ access_token: 'valid-token' });
    if (url.pathname.endsWith('/auth/me')) {
      return respond({
        account_id: currentRole === 'security' ? guardId : randomUUID(),
        tenant_id: randomUUID(),
        username: `${currentRole}.ux`,
        full_name: `Tài khoản ${currentRole}`,
        roles: [currentRole, ...additionalRoles],
        active_site_id: siteId,
        allowed_sites: [{ id: siteId, code: 'CENTRAL', name: 'GreenCity Central' }],
      });
    }
    if (url.pathname.endsWith('/staff/overview')) {
      staffOverviewRequests.push(url);
      const role = url.searchParams.get('role');
      const period = Number(url.searchParams.get('period') || 7);
      const chartOnly = url.searchParams.get('chart_only') === 'true';
      if (![currentRole, ...additionalRoles].includes(role)) return respond({}, 403);
      const counts = role === 'director' ? { billing_outcomes: 2 }
        : role === 'technical_lead' ? { orders_assigned: 2, orders_accepted: 1 } : {};
      const queues = chartOnly ? {} : (role === 'director' ? { billing_review: 1, outstanding_debt: 15400000, debtor_accounts: 3 }
        : role === 'commercial_manager' ? { commercial_submitted: 2, license_pending: 1, fitout_pending: 1, staff_cards_pending: 1 }
          : role === 'technical_lead' ? { unassigned_orders: 6, assignments_pending: 1, pending_acceptance: 2, team_orders: 3 }
            : role === 'security' ? { patrol_waiting: 1, security_active: 1 }
              : role === 'cskh' ? { request_attention: Number(!inspectionOrder), request_recheck: Number(!inspectionOrder), portal_dossiers: 1, parcels_pending: 2 } : {});
      const priority_items = !chartOnly && role === 'cskh' && !inspectionOrder ? [{
        id: recheckRequest.id,
        target_id: recheckRequest.id,
        queue_key: 'request_attention',
        title: recheckRequest.title,
        reference: recheckRequest.code,
        building: 'Tòa A',
        building_id: bldgId,
        status: 'IN_PROGRESS',
        reason: recheckSignal.reason,
        urgency: 'critical',
        since: cutoff,
        due_at: cutoff,
        priority: recheckRequest.priority,
      }] : [];
      const selectedBldg = url.searchParams.get('building_id');
      return respond({
        role,
        queues: selectedBldg === briefBuilding ? {} : queues,
        as_of: cutoff,
        priority_items: selectedBldg === briefBuilding ? [] : priority_items,
        buildings: !chartOnly && ['director', 'technical_lead', 'cskh'].includes(role)
          ? [{ id: bldgId, code: 'A', name: 'Tòa A' }, { id: briefBuilding, code: 'B', name: 'Tòa B' }]
          : [],
        building_id: selectedBldg || null,
        previous_productivity: role === 'director' ? { billing_outcomes: 1 } : {},
        team: !chartOnly && role === 'technical_lead' ? [{ id: 'staff-1', name: 'Kỹ thuật viên A', active_orders: 3, in_progress: 2, on_hold: 1, waiting_acceptance: 2 }] : [],
        productivity: Array.from({ length: period }, (_, i) => ({
          date: new Date(Date.UTC(2026, 8, 16 - period + i)).toISOString().slice(0, 10),
          counts: i === period - 1 ? counts : {},
        })),
      });
    }
    const queueMatch = url.pathname.match(/\/staff\/overview\/queues\/([^/]+)$/);
    if (queueMatch) {
      overviewQueueRequests.push(url);
      const key = queueMatch[1];
      const pageNumber = Number(url.searchParams.get('page'));
      const base = { status: 'SUBMITTED', building: 'Tòa A', since: cutoff };
      let items = [];
      let total = 0;
      if (key === 'unassigned_orders') {
        const start = (pageNumber - 1) * 5;
        total = 6;
        items = Array.from({ length: Math.min(5, total - start) }, (_, index) => {
          const number = start + index + 1;
          return { ...base, id: `order-${number}`, target_id: `order-${number}`,
            title: 'Kiểm tra máy bơm', reference: `KT-00${number}`, status: 'DRAFT' };
        });
      } else if (key === 'billing_review') {
        total = 1;
        items = [{ ...base, id: billingReviewId, target_id: billingReviewId, reference: '2026-09', kind: 'PERIODIC_BILLING' }];
      } else if (key === 'patrol_waiting') {
        total = 1;
        items = [{ ...base, id: patrolId, target_id: guardShiftId, reference: patrol.patrol_point_code, title: patrol.patrol_point_name,
          status: patrol.status, starts_at: patrol.window_start_at, due_at: patrol.window_end_at }];
      } else if (['request_attention', 'request_recheck'].includes(key) && !inspectionOrder) {
        total = 1;
        items = [{ ...base, id: recheckRequest.id, target_id: recheckRequest.id, reference: recheckRequest.code,
          title: recheckRequest.title, status: recheckDecisions ? 'RECHECK_TO_DISPATCH' : 'RECHECK_PENDING',
          priority: recheckRequest.priority, attention_signals: [recheckSignal] }];
      } else if (key === 'portal_dossiers') {
        total = 1;
        items = [{ ...base, id: pendingDossierId, target_id: pendingDossierId, reference: 'W1-1208',
          title: pendingDossierRow.title, kind: pendingDossierRow.kind, status: 'SUBMITTED' }];
      } else if (key === 'parcels_pending') {
        total = 2;
        items = [{
          ...base,
          id: pendingParcelId,
          target_id: pendingParcelId,
          reference: pendingParcelRow.parcel_code,
          title: `Căn W1-1208 · ${pendingParcelRow.recipient_name_snapshot}`,
          status: pendingParcelRow.status,
        }];
      }
      return respond({ key, page: pageNumber, page_size: 5, total, items });
    }
    if (url.pathname.endsWith(`/parcels/${pendingParcelId}`)) return respond(pendingParcelRow);
    if (url.pathname.endsWith(`/parcels/${pendingParcelId}/case`) || url.pathname.endsWith(`/parcels/${pendingParcelId}/incident`)) {
      return respond({ error: { code: 'ERR-SCOPE-NOTFOUND', message: 'Not found' } }, 404);
    }
    if (url.pathname.endsWith(`/parcels/${pendingParcelId}/evidence`) || url.pathname.endsWith(`/parcels/${pendingParcelId}/timeline`)) {
      return respond({ items: [] });
    }
    if (url.pathname.endsWith('/parcels')) {
      return respond({ items: [pendingParcelRow], page: 1, page_size: 50, total: 1 });
    }
    if (url.pathname.endsWith('/portal/dossiers')) {
      return respond({ items: [pendingDossierRow], page: 1, page_size: 25, total: 1, has_more: false });
    }
    if (url.pathname.endsWith(`/portal/dossiers/${pendingDossierId}`)) {
      return respond({ ...pendingDossierRow, history: [] });
    }
    if (url.pathname.endsWith('/portal/documents')) {
      return respond({ items: [] });
    }
    const staffRequestPath = `/api/v1/service-requests/${recheckRequest.id}`;
    if (url.pathname === staffRequestPath) return respond({
      ...recheckRequest, attention_signals: inspectionOrder ? [] : [recheckSignal],
    });
    if (url.pathname === `${staffRequestPath}/assignees`) return respond([]);
    if (url.pathname === `${staffRequestPath}/work-orders`) {
      if (request.method() === 'GET') return respond(inspectionOrder ? [inspectionOrder] : []);
      const body = request.postDataJSON();
      assert.equal(inspectionOrder, undefined);
      assert.equal(body.recheck_id, recheckRequest.resident_recheck.id);
      assert.equal(body.description, recheckRequest.resident_recheck.message);
      assert.ok(request.headers()['idempotency-key']);
      inspectionOrder = { id: randomUUID(), code: 'PHIEU-KIEM-TRA-LAI', tenant_id: recheckRequest.tenant_id,
        site_id: siteId, building_id: bldgId, title: body.title, description: body.description, status: 'DRAFT',
        service_request_id: recheckRequest.id, maintenance_occurrence_id: null, assigned_to_id: null, acceptance_mode: null,
        acceptance_reason: null, acceptance_evidence_id: null, result_summary: null, completed_at: null, closed_at: null,
        checklist: [], version: 1, evidence_count: 0, resident_recheck_photo_id: recheckPhotoId };
      recheckRequest.resident_recheck.work_order_id = inspectionOrder.id;
      recheckRequest.version += 1;
      return respond(inspectionOrder, 201);
    }
    if (inspectionOrder && url.pathname.endsWith(`/work-orders/${inspectionOrder.id}/resident-recheck-photo`)) {
      return route.fulfill({ status: 200, contentType: 'image/png', body: recheckPhoto });
    }
    if (url.pathname === `${staffRequestPath}/recheck-photo/${recheckPhotoId}`) {
      return route.fulfill({ status: 200, contentType: 'image/png', body: recheckPhoto });
    }
    if (url.pathname.endsWith(`/portal/requests/${recheckRequest.id}/messages`)) {
      const history = { items: [{ id: randomUUID(), created_at: cutoff, message: 'Đã thay bóng đèn.' }],
        status: recheckRequest.status, version: recheckRequest.version };
      if (request.method() === 'GET') return respond(history);
      const body = request.postDataJSON();
      assert.equal(body.action, 'ACCEPT_RECHECK');
      assert.equal(body.expected_version, recheckRequest.version);
      assert.ok(request.headers()['idempotency-key']);
      recheckDecisions += 1;
      recheckRequest.status = 'IN_PROGRESS';
      recheckRequest.version += 1;
      recheckRequest.resident_recheck.state = 'ACCEPTED';
      return respond({ id: randomUUID() });
    }
    if (url.pathname.endsWith('/portal/finance/options')) return respond({ buildings: [], periods: [] });
    if (url.pathname.endsWith('/portal/finance/reviews')) {
      reviewRequests.push(url);
      if (url.searchParams.get('identifier') !== billingReviewId) return respond({ items: [] });
      const available_actions = {
        SUBMITTED: currentRole === 'director' ? ['APPROVE', 'REQUEST_INFO', 'REJECT'] : ['CANCEL'],
        WAITING_INFO: ['SUPPLEMENT', 'CANCEL'], ISSUED: [], APPROVED: ['ISSUE'], DRAFT: ['SUBMIT'],
      }[billingRow.status];
      return respond({ items: [{ ...billingRow, review_context: {
        period_key: '2026-09', building_name: 'Tòa A', unit_numbers: { [billingUnit]: 'A-101' }, available_actions,
        decision_reason: billingRow.status === 'WAITING_INFO' ? billingReason : null,
        maker_name: 'Kế toán A', approver_name: 'Giám đốc B', issuer_name: billingRow.status === 'ISSUED' ? 'Kế toán A' : null,
      } }] });
    }
    if (url.pathname.endsWith(`/portal/finance/reviews/${billingReviewId}/actions`)) {
      const body = request.postDataJSON();
      assert.equal(body.expected_version, billingRow.version);
      billingCommands.push(body);
      billingRow.status = { REQUEST_INFO: 'WAITING_INFO', SUPPLEMENT: 'DRAFT', ISSUE: 'ISSUED' }[body.action];
      billingRow.version += 1;
      if (body.action === 'ISSUE') billingRow.issued_invoice_ids = [randomUUID()];
      return respond(billingRow);
    }
    if (url.pathname.endsWith('/portal/finance/commands')) return respond({ items: [] });
    if (url.pathname.endsWith('/portal/options')) return respond({ buildings: [], units: [] });
    if (url.pathname.endsWith('/resident-registrations/review')) {
      const identifier = url.searchParams.get('registration_id');
      return respond({ items: registrationRows.filter(item => !identifier || item.id === identifier), has_more: false });
    }
    const registration = url.pathname.match(/\/resident-registrations\/review\/([^/]+)\/(decision|activation)$/);
    if (registration) {
      const row = registrationRows.find(item => item.id === registration[1]);
      const body = request.postDataJSON();
      const operation = registration[2];
      registrationCommands.push({ id: row.id, operation, action: body.action, channel: body.activation_channel || body.channel });
      assert.equal(body.expected_version, row.version);
      if (body.action === 'SUPPLEMENT') {
        row.status = 'WAITING_INFO';
        row.decision_reason = body.reason;
        row.version += 1;
        return respond({ id: row.id, status: row.status, version: row.version, decision_reason: body.reason });
      }
      row.status = 'APPROVED';
      row.version += 1;
      if (operation === 'activation') {
        assert.equal(body.channel, 'EMAIL');
        row.activation_delivery = 'EMAIL';
      } else if (body.activation_channel === 'COUNTER') {
        assert.ok(body.evidence_reference);
        row.activation_delivery = 'COUNTER';
      } else {
        assert.equal(body.activation_channel, 'EMAIL');
        row.activation_delivery = 'EMAIL_FAILED';
      }
      return respond({ id: row.id, status: row.status, version: row.version, delivery: row.activation_delivery,
        ...(row.activation_delivery === 'COUNTER' ? { token: 'counter-code-for-browser-test-only', expires_at: cutoff } : {}) });
    }
    if (url.pathname.endsWith('/security/dashboard')) return respond({
      shifts: [{
        id: guardShiftId, tenant_id: randomUUID(), site_id: siteId, building_id: bldgId, assigned_to_id: guardId,
        scheduled_start_at: cutoff, scheduled_end_at: '2026-09-15T05:00:00Z', status: 'IN_PROGRESS', version: 1,
        handoffs: [], visitors: [], patrol_windows: [patrol, { ...patrol, id: randomUUID(), patrol_point_code: 'TRA-02', patrol_point_name: 'Sân sau' }],
      }],
      exceptions: [], incidents: [],
    });
    if (url.pathname.endsWith('/service-requests')) {
      serviceRequestListCalls.push(url);
      return respond({ items: [], page: 1, page_size: 20, total: 0 });
    }
    if (url.pathname.endsWith('/notifications')) {
      notificationRequests.push(url);
      const as_of = url.searchParams.get('as_of');
      const items = [];
      if (!as_of && currentRole === 'director' && billingRow.status === 'SUBMITTED') items.push(
        billingNotice('BILLING_REVIEW_SUBMITTED', 'Bản tính phí định kỳ chờ duyệt', billingNoticeReadAt));
      if (!as_of && currentRole === 'accountant' && billingRow.status === 'WAITING_INFO') items.push(
        billingNotice('BILLING_REVIEW_NEEDS_INFO', 'Bản tính phí cần bổ sung', null));
      if (!as_of && currentRole === 'accountant' && billingRow.status === 'APPROVED') items.push(
        billingNotice('BILLING_REVIEW_APPROVED', 'Bản tính phí đã duyệt, chờ phát hành', null));
      return respond({ items, as_of });
    }
    if (url.pathname.endsWith(`/notifications/${billingNoticeId}/read`)) {
      billingNoticeReadAt = cutoff;
      return respond(billingNotice('BILLING_REVIEW_SUBMITTED', 'Bản tính phí định kỳ chờ duyệt', billingNoticeReadAt));
    }
    if (url.pathname.endsWith('/outbox/events')) {
      outboxRequests.push(url);
      return respond({ items: [], as_of: url.searchParams.get('as_of') });
    }

    if (url.pathname.endsWith('/ai/reports/executive-briefing')) {
      const buildings = [{ id: bldgId, code: 'A', name: 'Tòa A' }, { id: briefBuilding, code: 'B', name: 'Tòa B' }];
      if (request.method() === 'GET') {
        if (failBriefOptions) return respond({ error: { code: 'ERR-SYSTEM', message: 'Temporary failure' } }, 503);
        return respond({ enabled: briefMode, current_week_start: '2026-09-14', buildings: briefMode ? buildings : [] });
      }
      const body = request.postDataJSON();
      briefCalls.push(body);
      const alternate = body.building_id === briefBuilding;
      return respond({
        building: buildings.find(building => building.id === body.building_id),
        week_start: body.week_start, week_end: '2026-09-20', as_of: briefCutoff, previous_as_of: previousBriefCutoff,
        facts: [{ metric: 'sla_overdue', current: '2', previous: '1' },
          { metric: 'maintenance_due', current: '0', previous: '1' },
          { metric: 'open_incidents', current: '2', previous: '0' },
          { metric: 'ar_debt', current: '300000', previous: '100000' },
          { metric: taskReworkMetric, current: '1', previous: '0' },
          { metric: requestReworkMetric, current: '0', previous: '1' },
          { metric: 'sla_overdue_rate', current: '5000', previous: '2500' },
          { metric: 'weekly_request_increase', current: '2', previous: '1',
            category_id: growingCategoryId, category_name: 'Thang máy' },
          { metric: 'weekly_debt_recovery', current: '4000', previous: '—' },
          { metric: 'weekly_high_incidents', current: '1', previous: '0' }],
        mode: alternate ? 'RULES' : 'MODEL', priorities: ['open_incidents', 'sla_overdue'],
      });
    }

    if (briefMode && url.pathname.includes('/cleaning/')) {
      cleaningLookups.push(url.pathname);
      if (url.pathname.endsWith(`/cleaning/tasks/${cleaningTask.id}`)) return respond(cleaningTask);
      if (failCleaningLists) return respond({ error: { code: 'ERR-SYSTEM', message: 'Temporary failure' } }, 503);
      if (url.pathname.endsWith('/cleaning/tasks')) return respond({ items: [cleaningTask,
        { ...cleaningTask, id: randomUUID(), area_name: 'Khu vực ngoài bản ghi được chọn' }] });
      if (url.pathname.endsWith('/cleaning/routes')) return respond([]);
    }

    // Dashboard endpoint
    if (url.pathname.endsWith('/dashboard')) {
      dashboardRequests.push(url);
      if (!['admin', 'director'].includes(currentRole)) {
        return respond({ error: { code: 'ERR-FORBIDDEN', message: 'Forbidden' } }, 403);
      }
      if (shouldLoseDashboardConnection) return route.abort('connectionreset');
      if (shouldFailDashboard) {
        return respond({
          error: {
            code: 'ERR-DOWNSTREAM',
            message: 'Không thể kết nối cơ sở dữ liệu phân tích tại mốc cutoff.',
            correlation_id: 'err-test-correlation-uuid',
          },
        }, 500);
      }
      const withContext = url.searchParams.get('include_context') === 'true';
      return respond({
        as_of: url.searchParams.get('as_of') || cutoff,
        sla_overdue_count: 3,
        maintenance_due_count: 2,
        cleaning_rework_count: 1,
        open_incident_count: 4,
        ar_debt_vnd: 15400000,
        ...(withContext ? {
          previous_as_of: '2026-09-08T01:00:00Z',
          previous: {
            sla_overdue_count: 2,
            maintenance_due_count: 3,
            cleaning_rework_count: 1,
            open_incident_count: 2,
            ar_debt_vnd: 12900000,
          },
          open_request_count: 11,
          high_incident_count: 1,
          debtor_account_count: 3,
          overdue_invoice_debt_vnd: 4200000,
          overdue_invoice_count: 2,
          buildings: [{ id: bldgId, code: 'A', name: 'Tòa A' }],
          trend: Array.from({ length: 7 }, (_, idx) => ({
            date: new Date(Date.UTC(2026, 8, 9 + idx)).toISOString().slice(0, 10),
            requests_opened: (idx % 3) + 1,
            requests_resolved: idx % 3,
            incidents_opened: idx === 5 ? 2 : 0,
            cleaning_reworks: idx === 6 ? 1 : 0,
          })),
        } : {}),
      });
    }

    // Drill-down endpoint
    const drillMatch = url.pathname.match(/\/dashboard\/drill-down\/([^/]+)$/);
    if (drillMatch) {
      const metric = drillMatch[1];
      if (url.searchParams.has('building_id')) briefSourceCalls.push(url.searchParams);
      if (!['admin', 'director'].includes(currentRole)) {
        return respond({ error: { code: 'ERR-FORBIDDEN', message: 'Forbidden' } }, 403);
      }
      const ratios = {
        sla_overdue_rate: { numerator: '2', denominator: '4' },
        weekly_debt_recovery: { numerator: '200000', denominator: '500000' },
      };
      if (briefMode && (ratios[metric] || ['weekly_request_increase', 'weekly_high_incidents'].includes(metric))) {
        return respond({ metric, as_of: url.searchParams.get('as_of'), items: [], ...ratios[metric] });
      }
      if (metric === taskReworkMetric || metric === requestReworkMetric) {
        const asOf = url.searchParams.get('as_of');
        const buildingId = url.searchParams.get('building_id');
        const current = asOf === briefCutoff;
        const items = metric === taskReworkMetric && current ? [{ metric, resource_type: 'CleaningTask',
          resource_id: cleaningTask.id, reference: cleaningTask.id, title: cleaningTask.area_name,
          building_id: buildingId, status: 'REWORK_REQUIRED', occurred_at: briefCutoff }]
          : metric === requestReworkMetric && !current ? [{ metric, resource_type: 'ServiceRequest',
            resource_id: priorCleaningRequestId, reference: 'PA-VE-SINH-TRUOC', title: 'Vệ sinh tại khu vực chờ',
            building_id: buildingId, status: 'REWORK', occurred_at: previousBriefCutoff }] : [];
        return respond({ metric, as_of: asOf, items });
      }
      return respond({
        as_of: cutoff,
        metric,
        items: [
          {
            metric,
            resource_type: 'SecurityIncident',
            resource_id: incidentId,
            building_id: bldgId,
            reference: 'INC-2026-09-001',
            title: 'Khói tại phòng máy tầng hầm B1',
            status: url.searchParams.has('building_id') ? 'CLOSED' : 'NEW',
            occurred_at: '2026-09-15T01:15:00Z',
            amount_vnd: null,
          },
          {
            metric,
            resource_type: 'SecurityIncident',
            resource_id: randomUUID(),
            building_id: bldgId,
            reference: 'INC-2026-09-002',
            title: 'Cửa thoát hiểm tầng 5 mở bất thường',
            status: 'INVESTIGATING',
            occurred_at: '2026-09-15T01:45:00Z',
            amount_vnd: null,
          },
        ],
      });
    }

    // Audit-events endpoint
    if (url.pathname.endsWith('/audit-events')) {
      auditRequest = url;
      return respond({
        items: [
          {
            id: randomUUID(),
            actor_account_id: randomUUID(),
            event_type: 'SecurityIncidentReported',
            action: 'CREATE',
            resource_type: 'SecurityIncident',
            resource_id: incidentId,
            building_id: bldgId,
            before_data: null,
            after_data: { severity: 'HIGH', title: 'Khói tại phòng máy' },
            reason: 'Tín hiệu cảm biến PCCC',
            correlation_id: corrAuditId,
            created_at: '2026-09-15T01:15:00Z',
          },
        ],
      });
    }

    return respond({ error: { code: 'ERR-NOTFOUND', message: 'Not found' } }, 404);
  });

  try {
    await page.goto(process.env.UX_BASE_URL || 'http://127.0.0.1:3000/');
    await page.waitForLoadState('networkidle');

    // =========================================================================
    // 1. Test Director Login & Executive KPI Dashboard (AC-25)
    // =========================================================================
    await page.locator('#staff-username').fill('director.ux');
    await page.locator('#staff-password').fill('password');
    await page.getByRole('button', { name: 'Đăng nhập', exact: true }).click();
    await page.locator('.desktop-shell').waitFor();

    if (briefMode) {
      await page.getByRole('button', { name: 'Xem báo cáo điều hành' }).click();
      const brief = page.getByRole('region', { name: 'Bản tin điều hành tuần' });
      const retryOptions = brief.getByRole('button', { name: 'Thử lại', exact: true });
      const createBrief = brief.getByRole('button', { name: 'Tạo bản tin tuần' });
      await retryOptions.waitFor();
      await page.locator('.kpi-grid').waitFor();
      failBriefOptions = false;
      await page.getByRole('button', { name: 'Làm mới', exact: false }).first().click();
      await createBrief.waitFor();
      check('Dashboard refresh recovers the weekly brief options', await createBrief.isEnabled());
      failBriefOptions = true;
      await page.getByRole('button', { name: 'Làm mới', exact: false }).first().click();
      await retryOptions.waitFor();
      failBriefOptions = false;
      await retryOptions.click();
      await createBrief.waitFor();
      check('The weekly brief can also retry configuration independently', await createBrief.isEnabled());
      check('Brief is generated only on request', !briefCalls.length);
      await createBrief.click();
      await brief.getByRole('heading', { name: /Tòa A · 2026-09-14/ }).waitFor();
      assert.deepEqual(briefCalls[0], { building_id: bldgId, week_start: '2026-09-14' });
      check('Brief shows the current and previous values with sourced priorities',
        await brief.getByRole('row', { name: /Dư nợ theo sổ công nợ.*300.000.*100.000/ }).isVisible()
        && await brief.getByText('Kiểm tra tình trạng xử lý các sự cố an ninh đang mở.').isVisible());
      await brief.getByRole('button', { name: 'Xem nguồn: Sự cố an ninh đang mở' }).click();
      const source = page.locator('.drilldown-dialog');
      await source.getByText('INC-2026-09-001', { exact: true }).waitFor();
      check('Source dialog requests the building and cutoff of the weekly brief',
        briefSourceCalls[0].get('building_id') === bldgId && briefSourceCalls[0].get('as_of') === briefCutoff);
      check('The source shows the condition at the cutoff even if the incident has since closed',
        await source.getByRole('columnheader', { name: 'Tình trạng tại mốc báo cáo' }).isVisible()
        && await source.getByRole('row', { name: /INC-2026-09-001/ })
          .getByRole('cell', { name: 'Chưa xử lý xong', exact: true }).isVisible());
      await source.getByRole('button', { name: 'Đóng bảng chi tiết' }).click();
      const overdueRate = brief.getByRole('row', { name: /Tỷ lệ phản ánh quá hạn/ });
      const requestIncrease = brief.getByRole('row', { name: /Nhóm phản ánh tăng nhiều nhất.*Thang máy/ });
      const debtRecovery = brief.getByRole('row', { name: /Tỷ lệ thu hồi công nợ/ });
      const severeIncidents = brief.getByRole('row', { name: /Sự cố an ninh mức cao hoặc khẩn cấp/ });
      check('The brief displays ten metrics with localized percentages and a dash for zero denominator',
        await brief.locator('tbody tr').count() === 10
        && await overdueRate.getByRole('cell', { name: '50%', exact: true }).isVisible()
        && await overdueRate.getByRole('cell', { name: '25%', exact: true }).isVisible()
        && await debtRecovery.getByRole('cell', { name: '40%', exact: true }).isVisible()
        && await debtRecovery.getByRole('cell', { name: '—', exact: true }).isVisible()
        && await severeIncidents.getByRole('cell', { name: '1', exact: true }).isVisible());
      await overdueRate.getByRole('button', { name: /Xem nguồn tuần đã chọn/ }).click();
      await source.getByText('2 trên 4 phản ánh đang mở quá hạn', { exact: true }).waitFor();
      check('The overdue rate source exposes its numerator and denominator at the selected cutoff',
        briefSourceCalls.at(-1).get('building_id') === bldgId && briefSourceCalls.at(-1).get('as_of') === briefCutoff);
      await source.getByRole('button', { name: 'Đóng bảng chi tiết' }).click();
      await debtRecovery.getByRole('button', { name: /Xem nguồn tuần đã chọn/ }).click();
      await source.getByText('Đã thu 200.000 trên 500.000 đồng cần thu', { exact: true }).waitFor();
      check('The debt recovery source exposes both operands');
      await source.getByRole('button', { name: 'Đóng bảng chi tiết' }).click();
      for (const [name, asOf] of [['tuần đã chọn', briefCutoff], ['tuần trước', previousBriefCutoff]]) {
        await requestIncrease.getByRole('button', { name: new RegExp(`Xem nguồn ${name}`) }).click();
        await source.getByText('Tổng số bản ghi đối soát:', { exact: false }).waitFor();
        check(`The growing-category source keeps the same category and the correct cutoff for ${name}`,
          briefSourceCalls.at(-1).get('building_id') === bldgId && briefSourceCalls.at(-1).get('as_of') === asOf
          && briefSourceCalls.at(-1).get('category_id') === growingCategoryId);
        await source.getByRole('button', { name: 'Đóng bảng chi tiết' }).click();
      }
      const shiftRow = brief.getByRole('row', { name: /Công việc Vệ sinh theo ca cần làm lại/ });
      const requestRow = brief.getByRole('row', { name: /Phản ánh chuyển Vệ sinh bị yêu cầu xử lý lại/ });
      check('The weekly brief displays cleaning work and resident appeals as distinct figures',
        await shiftRow.getByRole('cell', { name: '1', exact: true }).isVisible()
        && await requestRow.getByRole('cell', { name: '0', exact: true }).isVisible());
      await requestRow.getByRole('button', { name: /Xem nguồn tuần trước/ }).click();
      await source.getByText('PA-VE-SINH-TRUOC', { exact: true }).waitFor();
      check('The previous-week cleaning source uses the prior cutoff and same building',
        briefSourceCalls.at(-1).get('building_id') === bldgId
        && briefSourceCalls.at(-1).get('as_of') === previousBriefCutoff
        && await source.getByRole('button', { name: 'Xem biểu đồ luồng của yêu cầu này' }).isVisible());
      await source.getByRole('button', { name: 'Đóng bảng chi tiết' }).click();
      await brief.getByLabel('Tòa nhà của bản tin', { exact: true }).selectOption(briefBuilding);
      check('Changing the building clears the previous brief', !await brief.getByRole('table').count());
      await brief.getByRole('button', { name: 'Tạo bản tin tuần' }).click();
      await brief.getByText('Thứ tự ưu tiên được tạo theo quy tắc vận hành.').waitFor();
      check('Rules fallback keeps figures and sources visible',
        await brief.getByRole('heading', { name: /Tòa B · 2026-09-14/ }).isVisible()
        && await brief.getByRole('button', { name: 'Xem nguồn: Phản ánh quá hạn' }).isVisible());
      await brief.getByLabel('Tòa nhà của bản tin', { exact: true }).selectOption(bldgId);
      await createBrief.click();
      await shiftRow.getByRole('button', { name: /Xem nguồn tuần đã chọn/ }).click();
      await source.getByText(cleaningTask.area_name, { exact: true }).waitFor();
      failCleaningLists = true;
      await source.getByRole('button', { name: 'Mở công việc Vệ sinh' }).click();
      await page.locator('.cleaning-task-card').getByRole('heading', { name: cleaningTask.area_name }).waitFor();
      check('The current-week cleaning source opens the exact scheduled task without using the lists',
        page.url().endsWith(`#/cleaning/${cleaningTask.id}`) && await page.locator('.cleaning-task-card').count() === 1);
      assert.deepEqual(cleaningLookups, [`/api/v1/cleaning/tasks/${cleaningTask.id}`]);
      failCleaningLists = false;
      await page.getByRole('button', { name: 'Xem tất cả việc vệ sinh' }).click();
      await page.locator('.cleaning-task-card').getByRole('heading', { name: 'Khu vực ngoài bản ghi được chọn' }).waitFor();
      check('The full workspace remains available after opening an individual task');
      check('Executive brief has no browser errors', !errors.length);
      console.log(`AI-12 UX: ${checks.length} checks passed.`);
      return;
    }

    await page.getByRole('heading', { name: 'Điều hành tài chính' }).waitFor();
    await page.locator('.overview-productivity-total').getByText('2', { exact: true }).waitFor();
    check('Director overview separates role queues from personal outcomes', await page.locator('.overview-queue')
      .filter({ hasText: 'Bản tính phí chờ duyệt' }).getByText('1', { exact: true }).isVisible());
    await page.getByLabel('Phạm vi tòa nhà', { exact: true }).selectOption(briefBuilding);
    await page.waitForFunction(() => document.querySelector('.overview-workload-pill')?.textContent?.includes('Không có công việc tồn đọng'));
    check('StaffOverview local building filter scopes queues and worklist to the selected building',
      staffOverviewRequests.at(-1)?.searchParams.get('building_id') === briefBuilding
      && overviewQueueRequests.at(-1)?.searchParams.get('building_id') === briefBuilding);
    await page.getByLabel('Phạm vi tòa nhà', { exact: true }).selectOption('');
    await page.locator('.overview-queue').filter({ hasText: 'Bản tính phí chờ duyệt' }).getByText('1', { exact: true }).waitFor();
    check('Executive report is loaded only on request', dashboardRequests.length === 0);
    check('Staff overview does NOT eagerly fetch the full service-requests list while on Overview', serviceRequestListCalls.length === 0);
    await page.getByRole('button', { name: 'Xem năng suất', exact: true }).click();
    check('Chart shortcut moves keyboard focus to productivity', await page.evaluate(() => document.activeElement?.id === 'overview-productivity-heading'));
    await page.getByText('Xem số liệu theo ngày', { exact: true }).click();
    check('Personal chart exposes each day and outcome as text', await page.getByText('Bản tính phí đã quyết định: 2', { exact: true }).isVisible());
    check('Personal chart compares the same previous interval', await page.getByText('+1 kết quả so với cùng khoảng thời gian trước', { exact: true }).isVisible());
    const queueCallsBeforePeriodChange = overviewQueueRequests.length;
    await page.getByLabel('Khoảng thời gian').selectOption('30');
    await page.waitForFunction(() => document.querySelector('.overview-chart')?.style.getPropertyValue('--overview-columns') === '6');
    check('Thirty-day selection groups the chart and preserves each day in the table', await page.locator('.overview-chart-details tbody tr').count() === 30);
    check('Changing personal chart period does NOT reload live operational queues and uses chart_only=true',
      overviewQueueRequests.length === queueCallsBeforePeriodChange
      && staffOverviewRequests.at(-1)?.searchParams.get('chart_only') === 'true');
    await page.getByRole('button', { name: 'Bản tính phí định kỳ · Kỳ 2026-09', exact: false }).click();
    await page.waitForURL(`**/#/finance/reviews:${billingReviewId}`);
    await page.getByRole('heading', { name: 'Bản tính phí kỳ 2026-09' }).waitFor();
    check('A finance queue row opens the exact billing review identifier', reviewRequests.some(url => url.searchParams.get('identifier') === billingReviewId));
    await page.goBack();
    await page.getByRole('button', { name: 'Xem báo cáo điều hành' }).click();
    await page.locator('.executive-dashboard').waitFor();
    check('Director sees Executive Dashboard', await page.locator('.executive-scope-banner').getByText('Bảng điều hành', { exact: true }).isVisible());
    check('Dashboard does not show internal reference codes', !/CAP-BI|\(R5\)|AC-25|INV-01|SEC-04|REWORK_REQUIRED/.test(await page.locator('.executive-dashboard').innerText()));
    check('Scope banner shows active site', await page.getByRole('heading', { name: 'GreenCity Central' }).isVisible());
    check('Executive dashboard displays explicit Vietnam timezone and separates cutoff from load time',
      await page.locator('.cutoff-iso-badge').innerText() === 'Giờ VN (GMT+7)'
      && await page.getByText(/Tải thành công lúc/).isVisible());

    // Verify 5 real KPI cards
    check('KPI SLA overdue displays 3', await page.getByRole('button', { name: /Phản ánh quá hạn xử lý.*3/i }).isVisible());
    check('Dashboard avoids raw developer jargon on main screen', !/Audit Explorer|Correlation ID|quá hạn SLA|snapshot/i.test(await page.locator('.executive-dashboard').innerText()));
    check('KPI Maintenance due displays 2', await page.getByRole('button', { name: /Bảo trì kỹ thuật đến hạn.*2/i }).isVisible());
    check('KPI Cleaning rework displays 1', await page.getByRole('button', { name: /Vệ sinh cần làm lại.*1/i }).isVisible());
    check('KPI Open incidents displays 4', await page.getByRole('button', { name: /Sự cố an ninh đang mở.*4/i }).isVisible());
    check('KPI AR debt displays receivable label and currency on a single line without wrapping',
      await page.getByRole('button', { name: /Tổng dư nợ phải thu/i }).isVisible()
      && await page.locator('.kpi-card.metric-finance .kpi-number').evaluate(el => {
        const rect = el.getBoundingClientRect();
        const lineHeight = parseFloat(getComputedStyle(el).lineHeight) || 34;
        return rect.height <= lineHeight * 1.35;
      }));
    check('Executive dashboard renders Tier-2 7-day operational trend chart by default with interactive series filter',
      await page.getByRole('heading', { name: 'Xu hướng vận hành 7 ngày gần nhất' }).isVisible()
      && await page.locator('.executive-trend-day').count() === 7);
    const firstLegendToggle = page.locator('.executive-trend-legend button').first();
    await firstLegendToggle.click();
    check('Clicking a 7-day trend legend pill toggles series visibility cleanly',
      await firstLegendToggle.getAttribute('aria-pressed') === 'false');
    await firstLegendToggle.click();

    // Custom cutoff picker (GMT+7 -> UTC ISO)
    await page.locator('.cutoff-custom-picker > summary').click();
    await page.getByLabel('Mốc thời gian tùy chỉnh (GMT+7)').fill('2026-09-14T15:30');
    await page.getByRole('button', { name: 'Áp dụng', exact: true }).click();
    await page.waitForTimeout(200);
    check('Custom cutoff picker converts Vietnam local datetime to exact UTC ISO as_of',
      dashboardRequests.at(-1).searchParams.get('as_of') === '2026-09-14T08:30:00.000Z');

    const dashboardCountBeforeCutoffChange = dashboardRequests.length;
    await page.getByRole('button', { name: 'Đầu ngày (GMT+7)', exact: true }).click();
    await page.waitForTimeout(250);
    check('Changing cutoff issues exactly one fresh dashboard request', dashboardRequests.length === dashboardCountBeforeCutoffChange + 1);
    const selectedCutoff = dashboardRequests.at(-1).searchParams.get('as_of');
    const vnClock = new Intl.DateTimeFormat('en-GB', { hour: '2-digit', minute: '2-digit', hour12: false, timeZone: 'Asia/Ho_Chi_Minh' }).format(new Date(selectedCutoff));
    check('Start-of-day button computes 00:00 in Vietnam time (GMT+7)', vnClock === '00:00');
    await page.getByRole('navigation', { name: 'Điều hướng chính' }).getByRole('button', { name: 'Thông báo', exact: true }).click();
    await page.getByRole('heading', { name: 'Thông báo', exact: true }).waitFor();
    await page.getByText(/Danh sách giới hạn bản ghi tạo trước/).waitFor();
    const snapshotNotifications = notificationRequests.filter(url => url.searchParams.get('as_of') === selectedCutoff);
    const snapshotOutbox = outboxRequests.filter(url => url.searchParams.get('as_of') === selectedCutoff);
    check('Inbox and Outbox use the same shared dashboard as_of cutoff', snapshotNotifications.length > 0
      && snapshotNotifications.every(url => url.searchParams.get('as_of') === selectedCutoff)
      && snapshotOutbox.length > 0 && snapshotOutbox.every(url => url.searchParams.get('as_of') === selectedCutoff));
    await page.getByRole('button', { name: 'Mở hộp thư hiện tại' }).click();
    const liveBilling = page.locator('.notification-row').filter({ hasText: 'Bản tính phí định kỳ chờ duyệt' });
    await liveBilling.getByRole('button', { name: 'Mở bản tính để duyệt' }).waitFor();
    check('Live notification identifies the building, period and amount', /2026-09.*Tòa A/s.test(await liveBilling.innerText())
      && /960[.,]000/.test(await liveBilling.innerText()));
    await liveBilling.getByRole('button', { name: 'Mở bản tính để duyệt' }).click();
    await page.waitForURL(`**/#/finance/reviews:${billingReviewId}`);
    const review = page.locator('.periodic-review');
    await review.getByRole('button', { name: 'Duyệt bản tính', exact: true }).waitFor();
    check('One click opens the exact review and highlights an apartment with an extra charge',
      await review.getByRole('heading', { name: 'Bản tính phí kỳ 2026-09' }).isVisible()
      && await review.getByText('A-101', { exact: true }).isVisible());
    await review.getByLabel('Lý do quyết định').fill(billingReason);
    await review.getByRole('button', { name: 'Yêu cầu bổ sung', exact: true }).click();
    await review.getByText(billingReason, { exact: true }).waitFor();
    check('The reviewer sends the reason in a versioned command', billingCommands[0]?.reason === billingReason && Boolean(billingNoticeReadAt));
    await page.getByRole('navigation', { name: 'Điều hướng chính' }).getByRole('button', { name: 'Tổng quan', exact: true }).click();
    await page.getByRole('button', { name: 'Xem báo cáo điều hành' }).click();
    await page.locator('.executive-dashboard').waitFor();

    await page.screenshot({ path: path.join(output, 'director-kpi-dashboard.png'), fullPage: true });

    // =========================================================================
    // 2. Test Drill-Down Modal & Keyboard ESC (AC-25)
    // =========================================================================
    // Click Open Incidents KPI card
    await page.getByRole('button', { name: /Sự cố an ninh đang mở/i }).click();
    await page.locator('.drilldown-dialog').waitFor();
    check('Drill-down dialog opens on click', await page.locator('.drilldown-dialog').getByText('Đối soát bản ghi nguồn', { exact: true }).isVisible());
    check('Drill-down does not show internal reference codes', !/AC-25/.test(await page.locator('.drilldown-dialog').innerText()));
    const drillDown = page.locator('.drilldown-dialog');
    await drillDown.getByText('INC-2026-09-001', { exact: true }).waitFor();
    await drillDown.getByText('INC-2026-09-002', { exact: true }).waitFor();
    check('Drill-down displays both source records');

    await page.screenshot({ path: path.join(output, 'director-drilldown.png') });

    // Click Audit button in row
    await page.getByRole('button', { name: 'Xem lịch sử thay đổi của tài nguyên này' }).first().click();
    await page.locator('.audit-dialog').waitFor();
    await page.locator('.audit-dialog').getByText('Đã ghi nhận sự cố an ninh', { exact: true }).waitFor();
    check('Audit Explorer displays the localized event name');
    check('Activity log dialog avoids raw Audit Explorer and Correlation ID labels',
      !/Audit Explorer|Correlation ID/i.test(await page.locator('.audit-dialog').innerText()));
    check('Audit timeline keeps drill-down resource and cutoff filters',
      auditRequest?.searchParams.get('resource_type') === 'SecurityIncident'
      && auditRequest?.searchParams.get('resource_id') === incidentId
      && auditRequest?.searchParams.get('as_of') === selectedCutoff);

    await page.screenshot({ path: path.join(output, 'director-audit-explorer.png') });

    // Close Audit dialog via Escape key (keyboard smoke)
    await page.keyboard.press('Escape');
    await page.waitForTimeout(300);
    check('Escape key closes Audit Explorer', await page.locator('.audit-dialog').count() === 0);

    // Close Drill-down dialog via Escape key
    await page.keyboard.press('Escape');
    await page.waitForTimeout(300);
    check('Escape key closes Drill-down Dialog', await page.locator('.drilldown-dialog').count() === 0);

    // =========================================================================
    // 3. Test Error Handling: NO SILENT MOCK FALLBACK (AC-45)
    // =========================================================================
    shouldFailDashboard = true;
    await page.getByRole('button', { name: 'Làm mới', exact: false }).first().click();
    await page.locator('.request-error').waitFor();
    check('API error displays error alert banner', await page.getByText('Không thể tải bảng điều hành KPI').isVisible());
    check('Error displays correlationId', await page.getByText('err-test-correlation-uuid').isVisible());
    check('Does NOT silently display mock KPI cards during API error', await page.locator('.kpi-grid').count() === 0);
    check('Error banner notes last confirmed cutoff while hiding stale KPI cards',
      await page.getByText(/Lần xác nhận gần nhất lúc/).isVisible());

    await page.screenshot({ path: path.join(output, 'dashboard-error-state.png') });

    // Recover from error
    shouldFailDashboard = false;
    await page.getByRole('button', { name: 'Thử lại' }).click();
    await page.locator('.kpi-grid').waitFor();
    check('Retry successfully recovers dashboard', await page.getByRole('button', { name: /Phản ánh quá hạn xử lý.*3/i }).isVisible());

    shouldLoseDashboardConnection = true;
    await page.getByRole('button', { name: 'Làm mới', exact: false }).first().click();
    await page.getByText('Đang ngoại tuyến').waitFor();
    check('Lost dashboard connection shows offline state and no KPI snapshot', await page.locator('.kpi-grid').count() === 0);
    shouldLoseDashboardConnection = false;
    await page.getByRole('button', { name: 'Kiểm tra lại', exact: true }).click();
    await page.locator('.kpi-grid').waitFor();
    check('Dashboard offline recovery reloads the API snapshot', true);

    // =========================================================================
    // 4. Test Role Visibility: CSKH sees Staff Dashboard, NOT Executive KPI
    // =========================================================================
    currentRole = 'cskh';
    await page.goto(process.env.UX_BASE_URL || 'http://127.0.0.1:3000/');
    await page.locator('#staff-username').fill('cskh.ux');
    await page.locator('#staff-password').fill('password');
    await page.getByRole('button', { name: 'Đăng nhập', exact: true }).click();
    await page.locator('.desktop-shell').waitFor();

    await page.getByRole('heading', { name: 'Tiếp nhận và hỗ trợ cư dân' }).waitFor();
    check('CSKH sees requests, resident dossiers, and resident registration directly on dashboard',
      await page.getByRole('button', { name: 'Duyệt đăng ký cư dân', exact: true }).first().isVisible()
      && await page.getByRole('button', { name: 'Xử lý hồ sơ cư dân', exact: true }).isVisible());
    check('CSKH does NOT see Executive KPI Dashboard', await page.locator('.executive-dashboard').count() === 0);
    check('CSKH sees Cần xử lý trước priority strip above queues',
      await page.locator('.overview-priority-strip').getByRole('heading', { name: 'Cần xử lý trước' }).isVisible());
    check('Empty or zero-count queue cards use clear tone without false urgent border, while active critical queue shows overdue sub-note',
      await page.locator('.overview-queue').filter({ hasText: 'Đăng ký cư dân chờ duyệt' }).getAttribute('data-tone') === 'clear'
      && await page.locator('.overview-queue').filter({ hasText: 'Phản ánh cần theo dõi' }).getByText(/Ít nhất 1 hồ sơ quá hạn/).isVisible()
      && await page.locator('.overview-priority-strip').getByText('Quá hạn / Khẩn').count() === 0);
    // Switch directly to Hồ sơ cư dân chờ xử lý right from dashboard quick chip and verify deep-link expands exact dossier!
    await page.getByRole('tab', { name: /Hồ sơ cư dân chờ xử lý/ }).click();
    await page.getByRole('button', { name: /Đăng ký chuyển vào căn W1-1208/ }).click();
    await page.waitForURL(`**/#/portal/dossiers:${pendingDossierId}`);
    await page.getByText('Trần Gia Bảo', { exact: true }).waitFor();
    check('Clicking a pending resident dossier on CSKH dashboard opens Dịch vụ cư dân -> Hồ sơ with that dossier expanded');
    await page.goBack();
    await page.getByRole('heading', { name: 'Tiếp nhận và hỗ trợ cư dân' }).waitFor();
    // Verify parcel row deep-links directly to exact parcel (#/parcels/<id>) instead of generic module!
    await page.getByRole('tab', { name: /Bưu phẩm chờ bàn giao/ }).click();
    await page.getByRole('button', { name: /BP-W1-9901/ }).click();
    await page.waitForURL(`**/#/parcels/${pendingParcelId}`);
    await page.getByRole('heading', { name: 'BP-W1-9901', exact: true }).waitFor();
    check('Clicking a pending parcel on CSKH dashboard opens exact parcel record with server verification');
    await page.goBack();
    await page.getByRole('heading', { name: 'Tiếp nhận và hỗ trợ cư dân' }).waitFor();
    await page.getByRole('button', { name: 'Xem phản ánh cần theo dõi' }).click();
    const attentionItem = page.getByRole('button', { name: new RegExp(recheckRequest.code) });
    await attentionItem.getByText(recheckSignal.reason, { exact: true }).waitFor();
    check('Follow-up queue shows the source reason and timestamp',
      await attentionItem.locator('time').getAttribute('datetime') === recheckSignal.since);
    check('Follow-up shortcut moves keyboard focus to the queue',
      await page.getByRole('heading', { name: 'Hồ sơ cần theo dõi' }).evaluate(node => document.activeElement === node));
    await page.screenshot({ path: path.join(output, 'cskh-request-attention.png') });
    await attentionItem.click();
    const recheckDialog = page.getByRole('dialog');
    await recheckDialog.getByRole('heading', { name: 'Cần theo dõi', exact: true }).waitFor();
    check('Follow-up queue opens the affected request and shows the same reason',
      await recheckDialog.locator('.request-attention').getByText(recheckSignal.reason, { exact: true }).isVisible());
    await recheckDialog.getByRole('button', { name: 'Đóng chi tiết' }).click();
    await page.getByRole('button', { name: 'Xem phản ánh cần xem lại' }).click();
    await page.getByRole('button', { name: new RegExp(recheckRequest.code) }).click();
    await recheckDialog.getByText(recheckRequest.resident_recheck.message, { exact: true }).first().waitFor();
    await recheckDialog.getByRole('button', { name: 'Xem ảnh cư dân gửi' }).click();
    await recheckDialog.getByRole('img', { name: 'Ảnh sự cố do cư dân gửi' }).waitFor();
    await recheckDialog.getByText('Trao đổi với cư dân', { exact: true }).click();
    await recheckDialog.getByText('Đã thay bóng đèn.', { exact: true }).waitFor();
    await recheckDialog.getByRole('button', { name: 'Tiếp tục xử lý', exact: true }).click();
    const inspection = recheckDialog.locator('form').filter({ has: page.getByRole('heading', { name: 'Phiếu kiểm tra lại' }) });
    await inspection.getByText(recheckRequest.request_location, { exact: true }).waitFor();
    check('Review opens the prefilled inspection form in place', await inspection.getByRole('textbox', { name: /^Mô tả/ })
      .inputValue() === recheckRequest.resident_recheck.message);
    await recheckDialog.getByRole('button', { name: 'Đóng chi tiết' }).click();
    await page.getByText('Chờ chuyển kỹ thuật', { exact: true }).waitFor();
    await page.getByRole('button', { name: new RegExp(recheckRequest.code) }).click();
    await recheckDialog.getByRole('button', { name: 'Chuyển kỹ thuật', exact: true }).click();
    await recheckDialog.getByRole('heading', { name: /PHIEU-KIEM-TRA-LAI/ }).waitFor();
    await recheckDialog.getByRole('button', { name: 'Xem ảnh sự cố cư dân gửi' }).click();
    await recheckDialog.getByRole('img', { name: 'Ảnh hiện trạng trước khi kiểm tra lại' }).waitFor();
    await recheckDialog.getByRole('button', { name: 'Đóng chi tiết' }).click();
    await page.getByText('Chưa có hồ sơ trong nhóm này.', { exact: true }).waitFor();
    check('CSKH dispatches one inspection with its original request and photo and clears the queue',
      recheckDecisions === 1 && inspectionOrder.service_request_id === recheckRequest.id);

    await page.screenshot({ path: path.join(output, 'cskh-overview.png'), fullPage: true });
    await page.locator('.overview-queues').getByRole('button', { name: 'Duyệt đăng ký cư dân', exact: true }).click();
    await page.waitForURL('**/#/portal/registration');
    const portalNavigation = page.locator('.portal-tabs').filter({ has: page.getByRole('button', { name: 'Duyệt đăng ký cư dân', exact: true }) });
    await portalNavigation.waitFor();
    check('Dashboard shortcut opens the resident registration review directly', await portalNavigation
      .getByRole('button', { name: 'Duyệt đăng ký cư dân', exact: true }).getAttribute('aria-current') === 'page');
    const openRegistration = async row => {
      const listRow = page.locator('.registration-list-row').filter({ hasText: row.full_name });
      await listRow.getByRole('button', { name: 'Mở hồ sơ', exact: true }).click();
      return page.locator('.registration-review');
    };
    const email = await openRegistration(registrationRows[0]);
    await email.getByLabel('Số định danh đã đối chiếu').fill('000000000001');
    await email.getByLabel('Lý do xử lý').fill('Đã đối chiếu hồ sơ.');
    await email.getByRole('button', { name: 'Duyệt và cấp mã tại quầy', exact: true }).click();
    check('Counter option highlights missing reconciliation evidence without blocking the email option',
      await email.getByText('Nhập căn cứ đối chiếu để giao mã tại quầy.').isVisible() && registrationCommands.length === 0);
    await email.getByRole('button', { name: 'Duyệt và gửi liên kết kích hoạt', exact: true }).click();
    await email.getByText(/Hồ sơ đã duyệt. Gửi email chưa thành công/).waitFor();
    check('Email failure shows an approved profile after one submitted decision', registrationCommands.length === 1);
    await email.getByRole('button', { name: 'Gửi lại liên kết', exact: true }).click();
    await email.getByText('Hồ sơ đã duyệt và liên kết kích hoạt đã gửi qua email.', { exact: true }).waitFor();
    check('Email retry uses the activation endpoint and does not repeat approval',
      registrationCommands.map(item => item.operation).join(',') === 'decision,activation');

    const counter = await openRegistration(registrationRows[1]);
    await counter.getByLabel('Số định danh đã đối chiếu').fill('000000000002');
    await counter.getByLabel('Căn cứ đối chiếu tại quầy').fill('QUAY-001');
    await counter.getByLabel('Lý do xử lý').fill('Đã kiểm tra tại quầy.');
    await counter.getByRole('button', { name: 'Duyệt và cấp mã tại quầy', exact: true }).click();
    await counter.getByLabel('Mã kích hoạt cư dân', { exact: true }).waitFor();
    check('Counter code is shown on the same record immediately after one action', registrationCommands.length === 3
      && registrationCommands.at(-1).operation === 'decision' && registrationCommands.at(-1).channel === 'COUNTER');
    await counter.getByRole('button', { name: 'Ẩn mã', exact: true }).click();
    check('The one-time code can be hidden immediately', await counter.getByLabel('Mã kích hoạt cư dân', { exact: true }).count() === 0);

    const supplement = await openRegistration(registrationRows[2]);
    await supplement.getByRole('button', { name: 'Yêu cầu bổ sung', exact: true }).click();
    await supplement.getByLabel('Thông tin cần bổ sung').fill('Bổ sung xác nhận của chủ căn hộ.');
    await supplement.getByRole('button', { name: 'Gửi yêu cầu bổ sung', exact: true }).click();
    await page.locator('.registration-list-row').filter({ hasText: registrationRows[2].full_name })
      .getByText('Cần bổ sung', { exact: true }).waitFor();
    check('Supplement decision keeps the same record and sends no activation', registrationCommands.at(-1).action === 'SUPPLEMENT'
      && registrationCommands.at(-1).channel == null);

    const staffRoles = [
      ['admin', 'Quản trị khu đô thị', 'Duyệt hồ sơ nhân sự'],
      ['commercial_manager', 'Khai thác thương mại & Mặt bằng', 'Mở hồ sơ kinh doanh'],
      ['accountant', 'Thu tiền và đối soát', 'Thu tiền tại quầy'],
      ['technical_lead', 'Điều phối đội kỹ thuật', 'Xem phiếu chưa giao'],
      ['technician', 'Công việc kỹ thuật của tôi', 'Tiếp nhận phân công'],
      ['cleaning', 'Công việc vệ sinh của tôi', 'Mở công việc vệ sinh'],
      ['security', 'Ca trực và tuần tra của tôi', 'Mở ca trực an ninh'],
    ];
    for (const [role, heading, action] of staffRoles) {
      currentRole = role;
      additionalRoles = role === 'admin' ? ['director'] : [];
      await page.goto(process.env.UX_BASE_URL || 'http://127.0.0.1:3000/');
      await page.locator('#staff-username').fill(`${role}.ux`);
      await page.locator('#staff-password').fill('password');
      await page.getByRole('button', { name: 'Đăng nhập', exact: true }).click();
      await page.getByRole('heading', { name: heading }).waitFor();
      await page.getByRole('heading', { name: 'Năng suất cá nhân' }).waitFor();
      check(`${role} sees its own action and a personal chart`, await page.getByRole('button', { name: action, exact: true }).first().isVisible());
      const originalSize = page.viewportSize();
      await page.setViewportSize({ width: 390, height: 844 });
      await page.evaluate(() => window.scrollTo(0, 0));
      const shortcut = page.locator('.overview-primary-action');
      const box = await shortcut.boundingBox();
      check(role + ' has a reachable primary action on mobile', box && box.y >= 0 && box.y + box.height <= 844
        && box.x >= 0 && box.x + box.width <= 391);
      if (role === 'technical_lead') {
        await shortcut.click();
        check('Technical lead shortcut focuses the worklist', await page.locator('#overview-worklist-heading').evaluate(el => document.activeElement === el));
      }
      await page.setViewportSize(originalSize);
      if (role === 'accountant') {
        const inbox = page.getByRole('navigation', { name: 'Điều hướng chính' }).getByRole('button', { name: 'Thông báo', exact: true });
        await inbox.click();
        await page.getByRole('button', { name: 'Xem yêu cầu bổ sung', exact: true }).click();
        await page.waitForURL(`**/#/finance/reviews:${billingReviewId}`);
        await review.getByText(billingReason, { exact: true }).waitFor();
        check('Accounting sees the reason and a direct recalculation action on the same review',
          await review.getByRole('button', { name: 'Bổ sung và tính lại', exact: true }).isVisible());
        await review.getByLabel('Lý do quyết định').fill('Đã kiểm tra khoản thu bổ sung.');
        await review.getByRole('button', { name: 'Bổ sung và tính lại', exact: true }).click();
        await review.getByRole('button', { name: 'Trình duyệt', exact: true }).waitFor();
        billingRow.status = 'APPROVED';
        billingRow.version += 2;
        await inbox.click();
        await page.getByRole('button', { name: 'Mở bản tính để phát hành hóa đơn', exact: true }).click();
        await page.waitForURL(`**/#/finance/reviews:${billingReviewId}`);
        await review.getByLabel('Lý do quyết định').fill('Phát hành theo bản tính đã duyệt.');
        await review.getByRole('button', { name: 'Phát hành hóa đơn', exact: true }).click();
        await review.getByText('Số hóa đơn đã phát hành: 1', { exact: true }).waitFor();
        check('Accounting can issue from the approved notice and sees the invoice count', billingCommands.at(-1)?.action === 'ISSUE');
      }
      if (role === 'admin') {
        check('Administrator prioritizes governance over repairs', await page.getByText('Phiếu chờ nghiệm thu', { exact: true }).count() === 0);
        await page.getByLabel('Vai trò hiển thị').selectOption('director');
        await page.getByRole('heading', { name: 'Điều hành tài chính' }).waitFor();
        await page.locator('.overview-productivity-total').getByText('2', { exact: true }).waitFor();
        check('Switching a granted role refreshes its personal chart', await page.getByRole('button', { name: 'Duyệt bản tính phí' }).isVisible());
        await page.getByRole('button', { name: 'Xem hồ sơ tài chính', exact: true }).click();
        await page.waitForURL('**/#/finance/commands');
        const commands = page.getByRole('navigation', { name: 'Kiểm soát tài chính' }).getByRole('button', { name: 'Hồ sơ tài chính' });
        await commands.waitFor();
        check('Director shortcut opens the financial proposal tab directly', await commands.getAttribute('aria-pressed') === 'true');
        await page.goBack();
        await page.getByRole('heading', { name: 'Điều hành tài chính' }).waitFor();
        check('Going back keeps the selected dashboard role', await page.getByLabel('Vai trò hiển thị').inputValue() === 'director');
      }
      if (role === 'technical_lead') {
        await page.getByRole('button', { name: action }).click();
        const firstOrder = page.getByRole('button', { name: /KT-001 · Kiểm tra máy bơm/ });
        await firstOrder.waitFor();
        check('Technical lead can see a source order and team workload', await firstOrder.isVisible()
          && await page.getByText('Kỹ thuật viên A', { exact: true }).isVisible());
        await page.screenshot({ path: path.join(output, 'technical-lead-overview.png'), fullPage: true });
        await page.getByRole('button', { name: 'Trang sau' }).click();
        await page.getByRole('button', { name: /KT-006 · Kiểm tra máy bơm/ }).waitFor();
        check('Technical queue can reach records beyond the first page', await page.getByText('Hồ sơ 6–6 trên 6').isVisible());
      }
      if (role === 'security') {
        await page.getByRole('button', { name: /TRA-01 · Sảnh chính/ }).click();
        await page.waitForURL(`**/#/security/${guardShiftId}:${patrolId}`);
        await page.getByRole('heading', { name: 'Sảnh chính', exact: true }).waitFor();
        check('Patrol shortcut opens only the selected point', await page.getByRole('heading', { name: 'Sân sau', exact: true }).count() === 0);
        await page.getByRole('button', { name: 'Xem tất cả ca trực' }).click();
        check('Full security workspace remains available from a selected point', await page.getByRole('heading', { name: 'Sân sau', exact: true }).isVisible());
        await page.goBack();
        await page.locator('.role-overview').waitFor();
      }
    }
    await page.setViewportSize({ width: 390, height: 844 });
    check('Mobile overview has no horizontal overflow', await page.locator('.role-overview').evaluate(element => element.scrollWidth <= element.clientWidth));

    check('No unhandled console errors', errors.length === 0);

    console.log(`DASHBOARD UX: ${checks.length} checks passed.`);
    fs.writeFileSync(path.join(output, 'test-results.json'), JSON.stringify({ passed: checks.length, checks }, null, 2));
  } catch (err) {
    console.error(err);
    process.exitCode = 1;
  } finally {
    await browser.close();
  }
})();
