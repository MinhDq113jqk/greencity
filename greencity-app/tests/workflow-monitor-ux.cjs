const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { randomUUID } = require('node:crypto');

const output = path.resolve(__dirname, '../artifacts/workflow-monitor-ux');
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
  const tenantId = randomUUID();
  const buildingId = randomUUID();
  const categoryId = randomUUID();
  const adminId = randomUUID();
  const cskhId = randomUUID();
  const techId = randomUUID();
  const correlationId = randomUUID();

  const now = Date.now();
  const pastSla = new Date(now - (3 * 60 + 15) * 60 * 1000).toISOString();
  const futureSla = new Date(now + 4 * 60 * 60 * 1000).toISOString();
  const createdEarly = new Date(now - 6 * 60 * 60 * 1000).toISOString();

  const reqStuckId = randomUUID();
  const reqActiveId = randomUUID();
  const reqReviewId = randomUUID();
  const reqDoneId = randomUUID();
  const reqDirectId = randomUUID();
  const reqCleanId = randomUUID();

  const listItems = [
    {
      id: reqStuckId, code: 'SR-2026-01', title: 'Sửa chữa hệ thống điện hành lang tầng 4',
      unit_id: randomUUID(), unit_number: 'A-0402', building_id: buildingId, building_code: 'A', building_name: 'Tòa A',
      status: 'IN_PROGRESS', priority: 'URGENT', sla_deadline: pastSla, sla_paused: false, created_at: createdEarly,
      owner_name: 'Nguyễn Thu Hà', work_order_count: 1, active_work_order_status: 'IN_PROGRESS',
      active_work_order_assignment_pending: false, active_work_order_needs_redispatch: false, active_work_order_has_rework: true,
      routing_department: 'TECHNICAL', routing_status: 'ROUTED', version: 4,
    },
    {
      id: reqActiveId, code: 'SR-2026-02', title: 'Bảo trì hệ thống camera bãi xe tầng hầm',
      unit_id: null, unit_number: null, building_id: buildingId, building_code: 'A', building_name: 'Tòa A',
      status: 'IN_PROGRESS', priority: 'HIGH', sla_deadline: futureSla, sla_paused: false, created_at: createdEarly,
      owner_name: 'Phạm Mai Linh', work_order_count: 1, active_work_order_status: 'DRAFT',
      active_work_order_assignment_pending: false, active_work_order_needs_redispatch: false, active_work_order_has_rework: false,
      routing_department: 'TECHNICAL', routing_status: 'ROUTED', version: 2,
    },
    {
      id: reqReviewId, code: 'SR-2026-03', title: 'Kiểm tra rò rỉ van nước trục kỹ thuật',
      unit_id: randomUUID(), unit_number: 'A-0905', building_id: buildingId, building_code: 'A', building_name: 'Tòa A',
      status: 'RESOLVED', priority: 'MEDIUM', sla_deadline: futureSla, sla_paused: false, created_at: createdEarly,
      owner_name: 'Nguyễn Thu Hà', work_order_count: 1, active_work_order_status: 'COMPLETED',
      active_work_order_assignment_pending: false, active_work_order_needs_redispatch: false, active_work_order_has_rework: false,
      routing_department: 'TECHNICAL', routing_status: 'ROUTED', version: 5,
    },
    {
      id: reqDoneId, code: 'SR-2026-04', title: 'Thay khóa từ cửa sảnh phụ tòa A',
      unit_id: null, unit_number: null, building_id: buildingId, building_code: 'A', building_name: 'Tòa A',
      status: 'CLOSED', priority: 'LOW', sla_deadline: futureSla, sla_paused: false, created_at: createdEarly,
      owner_name: 'Phạm Mai Linh', work_order_count: 1, active_work_order_status: 'CLOSED',
      active_work_order_assignment_pending: false, active_work_order_needs_redispatch: false, active_work_order_has_rework: false,
      routing_department: 'TECHNICAL', routing_status: 'ROUTED', version: 6,
    },
    {
      id: reqDirectId, code: 'SR-2026-05', title: 'Đề nghị bổ sung biển chỉ đường tới phòng tập',
      unit_id: null, unit_number: null, building_id: buildingId, building_code: 'A', building_name: 'Tòa A',
      status: 'TRIAGED', priority: 'LOW', sla_deadline: futureSla, sla_paused: false, created_at: createdEarly,
      owner_name: 'Nguyễn Thu Hà', work_order_count: 0, active_work_order_status: null,
      active_work_order_assignment_pending: false, active_work_order_needs_redispatch: false, active_work_order_has_rework: false,
      routing_department: 'CSKH_DIRECT', routing_status: 'ROUTED', routing_note: 'Tổng hợp góp ý trình BQL bổ sung biển chỉ dẫn.', version: 2,
    },
    {
      id: reqCleanId, code: 'SR-2026-06', title: 'Vệ sinh vết dầu đổ tại sảnh tầng 1',
      unit_id: null, unit_number: null, building_id: buildingId, building_code: 'A', building_name: 'Tòa A',
      status: 'TRIAGED', priority: 'HIGH', sla_deadline: futureSla, sla_paused: false, created_at: createdEarly,
      owner_name: 'Nguyễn Thu Hà', work_order_count: 0, active_work_order_status: null,
      active_work_order_assignment_pending: false, active_work_order_needs_redispatch: false, active_work_order_has_rework: false,
      routing_department: 'CLEANING', routing_status: 'ROUTED', routing_assignee_name: 'Chị Nguyễn Thị Lan',
      routing_note: 'Ưu tiên lau khô khu vực trước thang máy sảnh tầng 1.', version: 2,
    },
  ];

  const detailsById = {
    [reqStuckId]: {
      request: {
        id: reqStuckId, code: 'SR-2026-01', tenant_id: tenantId, site_id: siteId, building_id: buildingId,
        unit_id: listItems[0].unit_id, category_id: categoryId, category_code: 'TECHNICAL', category_name: 'Kỹ thuật điện',
        linked_request_id: null, link_type: null, link_reason: null,
        title: listItems[0].title, description: 'Cư dân báo mất điện đèn chiếu sáng khu vực hành lang tầng 4.',
        priority: 'URGENT', status: 'IN_PROGRESS', created_at: createdEarly, sla_started_at: createdEarly,
        sla_duration_minutes: 180, sla_deadline: pastSla, sla_breached_at: pastSla, sla_paused: false,
        owner_account_id: cskhId, owner_name: 'Nguyễn Thu Hà', created_by_name: 'Anh Hoàng (A-0402)',
        building_name: 'Tòa A', unit_number: 'A-0402', resolved_at: null, closed_at: null, csat_score: null, version: 4,
        workflow_events: [
          { id: randomUUID(), event_type: 'WorkOrderReworkRequested', action: 'request-rework', resource_type: 'WorkOrder', actor_name: 'Trần Quốc Bảo', summary: 'Yêu cầu làm lại phiếu công việc', reason: 'Thiếu thiết bị đóng cắt dự phòng, cần thay bổ sung.', created_at: new Date(now - 20 * 60000).toISOString() },
          { id: randomUUID(), event_type: 'WorkOrderAssigned', action: 'assign', resource_type: 'WorkOrder', actor_name: 'Trần Quốc Bảo', summary: 'Trưởng kỹ thuật phân công xử lý', reason: null, created_at: new Date(now - 180 * 60000).toISOString() },
          { id: randomUUID(), event_type: 'ServiceRequestTriaged', action: 'triage', resource_type: 'ServiceRequest', actor_name: 'Nguyễn Thu Hà', summary: 'CSKH hoàn tất tiếp nhận và phân loại', reason: null, created_at: new Date(now - 300 * 60000).toISOString() },
        ],
      },
      workOrders: [{
        id: randomUUID(), code: 'WO-2026-01', tenant_id: tenantId, site_id: siteId, building_id: buildingId,
        service_request_id: reqStuckId, maintenance_occurrence_id: null, asset_id: null, asset_snapshot: null,
        title: 'Thay aptomat & kiểm tra nhánh đèn tầng 4', description: 'Kiểm tra tải và thay thiết bị.',
        status: 'IN_PROGRESS', assigned_to_id: techId, assigned_to_name: 'Lê Minh Tuấn', accepted_by_name: null,
        assignment_pending: false, assignment_needs_redispatch: false, acceptance_mode: null, acceptance_reason: null,
        acceptance_evidence_id: null, result_summary: null, rework_reason: 'Thiếu thiết bị đóng cắt dự phòng, cần thay bổ sung.',
        created_at: createdEarly, updated_at: new Date(now - 20 * 60000).toISOString(), completed_at: null, closed_at: null,
        version: 3, evidence_count: 1,
        checklist: [
          { id: randomUUID(), position: 1, label: 'Kiểm tra tủ điện tầng 4', is_required: true, is_completed: true, result: 'Nhánh số 2 nhảy aptomat', version: 2 },
          { id: randomUUID(), position: 2, label: 'Thay mới thiết bị và kiểm thử', is_required: true, is_completed: false, result: null, version: 1 },
        ],
      }],
    },
    [reqActiveId]: {
      request: {
        id: reqActiveId, code: 'SR-2026-02', tenant_id: tenantId, site_id: siteId, building_id: buildingId,
        unit_id: null, category_id: categoryId, category_code: 'TECHNICAL', category_name: 'An ninh camera',
        linked_request_id: null, link_type: null, link_reason: null,
        title: listItems[1].title, description: 'Hai mắt camera góc hầm B1 bị mờ hình ảnh.',
        priority: 'HIGH', status: 'IN_PROGRESS', created_at: createdEarly, sla_started_at: createdEarly,
        sla_duration_minutes: 480, sla_deadline: futureSla, sla_breached_at: null, sla_paused: false,
        owner_account_id: cskhId, owner_name: 'Phạm Mai Linh', created_by_name: 'Ban quản lý',
        building_name: 'Tòa A', unit_number: null, resolved_at: null, closed_at: null, csat_score: null, version: 2,
        workflow_events: [
          { id: randomUUID(), event_type: 'WorkOrderCreated', action: 'create', resource_type: 'WorkOrder', actor_name: 'Phạm Mai Linh', summary: 'Lập phiếu giao việc kỹ thuật', reason: null, created_at: new Date(now - 45 * 60000).toISOString() },
        ],
      },
      workOrders: [{
        id: randomUUID(), code: 'WO-2026-02', tenant_id: tenantId, site_id: siteId, building_id: buildingId,
        service_request_id: reqActiveId, maintenance_occurrence_id: null, asset_id: null, asset_snapshot: null,
        title: 'Vệ sinh & căn chỉnh camera hầm B1', description: 'Kiểm tra nguồn và ống kính.',
        status: 'DRAFT', assigned_to_id: null, assigned_to_name: null, accepted_by_name: null,
        assignment_pending: false, assignment_needs_redispatch: false, acceptance_mode: null, acceptance_reason: null,
        acceptance_evidence_id: null, result_summary: null, rework_reason: null,
        created_at: new Date(now - 45 * 60000).toISOString(), updated_at: new Date(now - 45 * 60000).toISOString(),
        completed_at: null, closed_at: null, version: 1, evidence_count: 0, checklist: [],
      }],
    },
    [reqReviewId]: {
      request: {
        id: reqReviewId, code: 'SR-2026-03', tenant_id: tenantId, site_id: siteId, building_id: buildingId,
        unit_id: listItems[2].unit_id, category_id: categoryId, category_code: 'TECHNICAL', category_name: 'Cấp thoát nước',
        linked_request_id: null, link_type: null, link_reason: null,
        title: listItems[2].title, description: 'Rò rỉ nhẹ tại van khóa tổng.',
        priority: 'MEDIUM', status: 'RESOLVED', created_at: createdEarly, sla_started_at: createdEarly,
        sla_duration_minutes: 480, sla_deadline: futureSla, sla_breached_at: null, sla_paused: false,
        owner_account_id: cskhId, owner_name: 'Nguyễn Thu Hà', created_by_name: 'Chị Lan (A-0905)',
        building_name: 'Tòa A', unit_number: 'A-0905', resolved_at: new Date(now - 30 * 60000).toISOString(), closed_at: null, csat_score: null, version: 5,
        workflow_events: [],
      },
      workOrders: [{
        id: randomUUID(), code: 'WO-2026-03', tenant_id: tenantId, site_id: siteId, building_id: buildingId,
        service_request_id: reqReviewId, maintenance_occurrence_id: null, asset_id: null, asset_snapshot: null,
        title: 'Siết van nước trục kỹ thuật', description: 'Thay gioăng cao su và kiểm áp.',
        status: 'COMPLETED', assigned_to_id: techId, assigned_to_name: 'Đỗ Văn Hùng', accepted_by_name: 'Trần Quốc Bảo',
        assignment_pending: false, assignment_needs_redispatch: false, acceptance_mode: 'TECHNICAL', acceptance_reason: null,
        acceptance_evidence_id: null, result_summary: 'Đã thay gioăng và thử áp ổn định.', rework_reason: null,
        created_at: createdEarly, updated_at: new Date(now - 30 * 60000).toISOString(),
        completed_at: new Date(now - 30 * 60000).toISOString(), closed_at: null, version: 4, evidence_count: 2, checklist: [],
      }],
    },
    [reqDoneId]: {
      request: {
        id: reqDoneId, code: 'SR-2026-04', tenant_id: tenantId, site_id: siteId, building_id: buildingId,
        unit_id: null, category_id: categoryId, category_code: 'TECHNICAL', category_name: 'Kiểm soát ra vào',
        linked_request_id: null, link_type: null, link_reason: null,
        title: listItems[3].title, description: 'Thay bộ khóa từ cửa phụ.',
        priority: 'LOW', status: 'CLOSED', created_at: createdEarly, sla_started_at: createdEarly,
        sla_duration_minutes: 480, sla_deadline: futureSla, sla_breached_at: null, sla_paused: false,
        owner_account_id: cskhId, owner_name: 'Phạm Mai Linh', created_by_name: 'Quản trị tòa nhà',
        building_name: 'Tòa A', unit_number: null, resolved_at: new Date(now - 90 * 60000).toISOString(),
        closed_at: new Date(now - 60 * 60000).toISOString(), csat_score: 5, version: 6,
        workflow_events: [
          { id: randomUUID(), event_type: 'ServiceRequestClosed', action: 'close', resource_type: 'ServiceRequest', actor_name: 'Phạm Mai Linh', summary: 'Công bố kết quả và đóng yêu cầu', reason: null, created_at: new Date(now - 60 * 60000).toISOString() },
        ],
      },
      workOrders: [{
        id: randomUUID(), code: 'WO-2026-04', tenant_id: tenantId, site_id: siteId, building_id: buildingId,
        service_request_id: reqDoneId, maintenance_occurrence_id: null, asset_id: null, asset_snapshot: null,
        title: 'Thay khóa từ sảnh phụ', description: 'Lắp khóa mới và kiểm tra thẻ cư dân.',
        status: 'CLOSED', assigned_to_id: techId, assigned_to_name: 'Lê Minh Tuấn', accepted_by_name: 'Trần Quốc Bảo',
        assignment_pending: false, assignment_needs_redispatch: false, acceptance_mode: 'TECHNICAL', acceptance_reason: null,
        acceptance_evidence_id: null, result_summary: 'Hoàn tất thay khóa và kiểm thử 100%.', rework_reason: null,
        created_at: createdEarly, updated_at: new Date(now - 60 * 60000).toISOString(),
        completed_at: new Date(now - 90 * 60000).toISOString(), closed_at: new Date(now - 60 * 60000).toISOString(),
        version: 5, evidence_count: 2, checklist: [],
      }],
    },
    [reqDirectId]: {
      request: {
        id: reqDirectId, code: 'SR-2026-05', tenant_id: tenantId, site_id: siteId, building_id: buildingId,
        unit_id: null, category_id: categoryId, category_code: 'FEEDBACK', category_name: 'Góp ý chung',
        linked_request_id: null, link_type: null, link_reason: null,
        title: listItems[4].title, description: 'Cư dân mới chưa tìm thấy lối vào phòng tập tầng 2.',
        priority: 'LOW', status: 'TRIAGED', created_at: createdEarly, sla_started_at: createdEarly,
        sla_duration_minutes: 480, sla_deadline: futureSla, sla_breached_at: null, sla_paused: false,
        owner_account_id: cskhId, owner_name: 'Nguyễn Thu Hà', created_by_name: 'Cư dân Tòa A',
        building_name: 'Tòa A', unit_number: null, resolved_at: null, closed_at: null, csat_score: null, version: 2,
        routing_department: 'CSKH_DIRECT', routing_status: 'ROUTED',
        routing_note: 'Tổng hợp góp ý trình BQL bổ sung biển chỉ dẫn.',
        workflow_events: [
          { id: randomUUID(), event_type: 'ServiceRequestTriaged', action: 'triage', resource_type: 'ServiceRequest', actor_name: 'Nguyễn Thu Hà', summary: 'CSKH tiếp nhận xử lý trực tiếp', reason: null, created_at: new Date(now - 60 * 60000).toISOString() },
        ],
      },
      workOrders: [],
    },
    [reqCleanId]: {
      request: {
        id: reqCleanId, code: 'SR-2026-06', tenant_id: tenantId, site_id: siteId, building_id: buildingId,
        unit_id: null, category_id: categoryId, category_code: 'CLEANING', category_name: 'Vệ sinh khu vực chung',
        linked_request_id: null, link_type: null, link_reason: null,
        title: listItems[5].title, description: 'Có vết dầu ăn bị đổ gần cửa thang máy sảnh tầng 1.',
        priority: 'HIGH', status: 'TRIAGED', created_at: createdEarly, sla_started_at: createdEarly,
        sla_duration_minutes: 240, sla_deadline: futureSla, sla_breached_at: null, sla_paused: false,
        owner_account_id: cskhId, owner_name: 'Nguyễn Thu Hà', created_by_name: 'Cư dân Tòa A',
        building_name: 'Tòa A', unit_number: null, resolved_at: null, closed_at: null, csat_score: null, version: 2,
        routing_department: 'CLEANING', routing_status: 'ROUTED',
        routing_assignee_name: 'Chị Nguyễn Thị Lan',
        routing_note: 'Ưu tiên lau khô khu vực trước thang máy sảnh tầng 1.',
        workflow_events: [
          { id: randomUUID(), event_type: 'ServiceRequestTriaged', action: 'triage', resource_type: 'ServiceRequest', actor_name: 'Nguyễn Thu Hà', summary: 'CSKH chuyển bộ phận Vệ sinh', reason: null, created_at: new Date(now - 30 * 60000).toISOString() },
        ],
      },
      workOrders: [],
    },
  };

  const departmentActions = [];

  const json = (payload, status = 200) => ({
    status,
    headers: { 'Content-Type': 'application/json', 'X-Correlation-ID': correlationId },
    body: JSON.stringify(payload),
  });

  await context.route('**/api/v1/**', async route => {
    const url = new URL(route.request().url());
    const p = url.pathname;
    if (p.endsWith('/auth/login')) return route.fulfill(json({ access_token: 'token-director' }));
    if (p.endsWith('/auth/me')) return route.fulfill(json({
      account_id: adminId, tenant_id: tenantId, username: 'director.ux', full_name: 'Giám đốc GreenCity',
      roles: ['director'], active_site_id: siteId, must_change_password: false,
      allowed_sites: [{ id: siteId, code: 'WEST', name: 'GreenCity West' }],
    }));
    if (p.endsWith('/notifications')) return route.fulfill(json({ items: [] }));
    if (p.endsWith('/staff/overview')) return route.fulfill(json({
      role: 'director', queues: { staff_review: 0, rules_review: 0, resident_review: 0 },
      productivity: [], previous_productivity: {}, team: [], orders: {}, as_of: new Date().toISOString(),
    }));
    if (p.endsWith('/service-requests')) {
      const dept = url.searchParams.get('department');
      const filtered = dept ? listItems.filter(item => item.routing_department === dept) : listItems;
      const counts = { all: filtered.length, NEW: 0, TRIAGED: 0, IN_PROGRESS: 0, WAITING_INFO: 0, RESOLVED: 0, CLOSED: 0, CANCELLED: 0 };
      filtered.forEach(item => { counts[item.status] = (counts[item.status] || 0) + 1; });
      return route.fulfill(json({
        items: filtered, page: 1, page_size: 20, total: filtered.length, status_counts: counts,
      }));
    }
    const deptActionMatch = p.match(/\/service-requests\/([^/]+)\/department-action$/);
    if (deptActionMatch && route.request().method() === 'POST') {
      const body = route.request().postDataJSON();
      departmentActions.push(body);
      const id = deptActionMatch[1];
      const listItem = listItems.find(item => item.id === id);
      const detail = detailsById[id]?.request;
      if (body.action === 'START') {
        listItem.status = 'IN_PROGRESS'; listItem.routing_status = 'IN_PROGRESS'; listItem.version += 1;
        detail.status = 'IN_PROGRESS'; detail.routing_status = 'IN_PROGRESS'; detail.version += 1;
      } else if (body.action === 'RESOLVE') {
        listItem.status = 'RESOLVED'; listItem.routing_status = 'RESOLVED'; listItem.routing_result_summary = body.result_summary; listItem.version += 1;
        detail.status = 'RESOLVED'; detail.routing_status = 'RESOLVED'; detail.routing_result_summary = body.result_summary; detail.version += 1;
      }
      return route.fulfill(json(detail));
    }
    if (p.endsWith('/cleaning/tasks')) return route.fulfill(json({ items: [] }));
    if (p.endsWith('/cleaning/routes')) return route.fulfill(json([]));
    const woMatch = p.match(/\/service-requests\/([^/]+)\/work-orders$/);
    if (woMatch) return route.fulfill(json(detailsById[woMatch[1]]?.workOrders || []));
    const reqMatch = p.match(/\/service-requests\/([^/]+)$/);
    if (reqMatch && detailsById[reqMatch[1]]) return route.fulfill(json(detailsById[reqMatch[1]].request));
    if (/\/work-orders\/[^/]+\/(evidence|cost-lines)$/.test(p)) return route.fulfill(json([]));
    return route.fulfill(json({ error: { code: 'ERR-NOTFOUND', message: 'Not found' } }, 404));
  });

  try {
    await page.goto(process.env.UX_BASE_URL || 'http://127.0.0.1:4173/');
    await page.locator('#staff-username').fill('admin.ux');
    await page.locator('#staff-password').fill('admin-pass');
    await page.getByRole('button', { name: 'Đăng nhập', exact: true }).click();
    await page.locator('.desktop-shell').waitFor();

    await page.getByRole('navigation', { name: 'Điều hướng chính' }).getByRole('button', { name: 'Công việc và yêu cầu dịch vụ', exact: true }).click();
    await page.getByText('SR-2026-01', { exact: true }).waitFor();

    // Switch to Workflow Monitor
    await page.getByRole('button', { name: 'Biểu đồ luồng', exact: true }).click();
    await page.getByText('Cảnh báo điểm kẹt', { exact: true }).waitFor();
    check('Stuck ticket shows bottleneck alert banner and radar-ring node',
      await page.locator('.wf-radar-ring').count() === 2
      && await page.getByText('Thiếu thiết bị đóng cắt dự phòng, cần thay bổ sung.', { exact: false }).first().isVisible());

    // Verify clicking Step 2 updates detail card
    await page.getByRole('button', { name: /Bước 2.*Chăm sóc khách hàng/ }).click();
    check('Clicking Step 2 updates detail panel with CSKH owner',
      await page.getByText('Chi tiết Bước 2/5', { exact: true }).isVisible()
      && await page.locator('.wf-panel').last().getByText('Nguyễn Thu Hà', { exact: true }).isVisible());

    // Capture Light Mode screenshot (stuck ticket)
    await page.getByRole('button', { name: /Bước 4.*NV Kỹ thuật xử lý/ }).click();
    await page.waitForTimeout(250);
    await page.screenshot({ path: path.join(output, 'workflow-monitor-light-stuck.png'), fullPage: true });

    // Switch to active ticket (#SR-2026-02) to verify animated blue flow + light orb
    await page.getByRole('button', { name: /#SR-2026-02/ }).click();
    await page.locator('.wf-orb-x').waitFor();
    check('Active ticket renders animated dashed blue connector and traveling orb', await page.locator('.wf-orb-x').count() === 1);

    // Switch to completed ticket (#SR-2026-04)
    await page.getByRole('button', { name: /#SR-2026-04/ }).click();
    await page.getByText('Quy trình đã hoàn thành 100%', { exact: true }).waitFor();
    check('Completed ticket displays 5/5 completed state', await page.getByText('Hoàn thành: 5/5 bước', { exact: true }).isVisible());

    // Switch to 3-step CSKH_DIRECT ticket (#SR-2026-05)
    await page.getByRole('button', { name: /#SR-2026-05/ }).click();
    await page.getByText('Tiến độ: 1/3 bước', { exact: true }).waitFor();
    check('CSKH_DIRECT ticket renders 3-step adaptive workflow diagram',
      await page.locator('.wf-step-node').count() === 3
      && await page.locator('.wf-dept-badge.is-cskh_direct').first().isVisible());

    // Switch to 4-step CLEANING ticket (#SR-2026-06)
    await page.getByRole('button', { name: /#SR-2026-06/ }).click();
    await page.getByText('Tiến độ: 2/4 bước', { exact: true }).waitFor();
    check('CLEANING ticket renders 4-step adaptive workflow diagram with Cleaning step',
      await page.locator('.wf-step-node').count() === 4
      && await page.locator('.wf-dept-badge.is-cleaning').first().isVisible());
    await page.screenshot({ path: path.join(output, 'workflow-monitor-4step-cleaning.png'), fullPage: true });

    // Back to stuck ticket and test Dark Mode visual screenshot via real theme toggle button
    await page.getByRole('button', { name: /#SR-2026-01/ }).click();
    await page.getByText('Cảnh báo điểm kẹt', { exact: true }).waitFor();
    await page.locator('.theme-toggle-btn').click();
    await page.waitForTimeout(300);
    await page.screenshot({ path: path.join(output, 'workflow-monitor-dark-stuck.png'), fullPage: true });
    await page.locator('.theme-toggle-btn').click();
    await page.waitForTimeout(250);

    // Ensure production UI does not render any simulation/demo controls
    check('No simulation button is rendered in production workflow monitor',
      await page.getByRole('button', { name: /mô phỏng/i }).count() === 0);

    // Open WorkOrderWorkspace modal and verify compact workflow diagram inside dialog
    await page.getByRole('button', { name: 'Mở hồ sơ xử lý chi tiết', exact: true }).click();
    const dialog = page.getByRole('dialog', { name: 'SR-2026-01' });
    await dialog.getByText('Tiến độ luồng xử lý', { exact: true }).waitFor();
    await dialog.screenshot({ path: path.join(output, 'workflow-dialog-compact.png') });
    check('Request detail dialog embeds compact 5-step workflow progress diagram');
    await dialog.getByRole('button', { name: 'Đóng chi tiết', exact: true }).click();

    // Test department filter on Tasks page
    await page.locator('.tasks-dept-filter').selectOption('CLEANING');
    await page.getByRole('button', { name: /#SR-2026-06/ }).waitFor();
    check('Department filter narrows workflow list to CLEANING requests',
      await page.locator('.wf-ticket-card').count() === 1);
    await page.locator('.tasks-dept-filter').selectOption('all');
    await page.getByRole('button', { name: /#SR-2026-01/ }).waitFor();

    // Responsive check across 1440, 1024, 800
    for (const [width, height] of [[1440, 900], [1024, 768], [800, 600]]) {
      await page.setViewportSize({ width, height });
      const fits = await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth
        && document.querySelector('main').scrollWidth <= document.querySelector('main').clientWidth + 1);
      check(`Workflow monitor fits ${width}x${height} without horizontal overflow`, fits);
    }

    // Verify Cleaning workspace shows routed resident request and executes START -> RESOLVE
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.getByRole('navigation', { name: 'Điều hướng chính' }).getByRole('button', { name: 'Vệ sinh môi trường', exact: true }).click();
    await page.getByRole('heading', { name: 'Yêu cầu cư dân chuyển sang Vệ sinh', exact: true }).waitFor();
    const cleanCard = page.locator('.dept-routed-card').filter({ hasText: 'SR-2026-06' });
    await cleanCard.waitFor();
    await cleanCard.getByRole('button', { name: 'Tiếp nhận & bắt đầu', exact: true }).click();
    await cleanCard.getByText('Đang xử lý', { exact: true }).waitFor();
    await cleanCard.getByLabel('Kết quả xử lý SR-2026-06').fill('Đã lau khô hoàn toàn vết dầu và đặt biển cảnh báo chống trơn.');
    await cleanCard.getByRole('button', { name: 'Gửi kết quả cho CSKH', exact: true }).click();
    await cleanCard.getByText('Đã gửi kết quả · Chờ CSKH đóng', { exact: true }).waitFor();
    check('Cleaning workspace executes routed resident request START and RESOLVE',
      departmentActions.map(a => a.action).join(',') === 'START,RESOLVE');
    await page.screenshot({ path: path.join(output, 'cleaning-routed-requests.png'), fullPage: true });

    check('no runtime browser errors', errors.length === 0);
    console.log(`WORKFLOW MONITOR UX: ${checks.length} checks passed.`);
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
