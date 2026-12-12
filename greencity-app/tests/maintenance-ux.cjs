const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const { randomUUID } = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');

const evidenceDir = process.env.UX_EVIDENCE_DIR;
if (evidenceDir) fs.mkdirSync(evidenceDir, { recursive: true });

const siteId = randomUUID();
const buildingId = randomUUID();
const otherBuildingId = randomUUID();
const assetId = randomUUID();
const planId = randomUUID();
const occurrenceId = randomUUID();
const workOrderId = randomUUID();
const incidentOrderId = randomUUID();
const incidentRequestId = randomUUID();
const technicianId = randomUUID();
const technicalLeadId = randomUUID();
const correlationId = randomUUID();
const workOrderCode = 'MWO-GF03-001';
let asset = null;
let plan = null;
let occurrence = null;
let workOrder = null;
let evidence = [];
let history = [];
let checklist = [];
const contexts = [];
const checks = [];
const errors = [];
const riskMode = process.argv.includes('--risk-insights');
const riskQueries = [];
let riskReportReduced = false;
let riskReportError = false;
const incidentView = {
  id: incidentOrderId, code: 'WO-AI06-TEST', site_id: siteId, tenant_id: randomUUID(), building_id: buildingId,
  service_request_id: incidentRequestId, maintenance_occurrence_id: null, asset_id: assetId,
  title: 'Khắc phục sự cố bơm giả lập', description: 'Phiếu giả lập', status: 'CLOSED', assigned_to_id: technicianId,
  acceptance_mode: null, acceptance_reason: null, acceptance_evidence_id: null, result_summary: 'Kết quả giả lập',
  completed_at: '2026-11-03T03:00:00Z', closed_at: '2026-11-04T03:00:00Z', version: 1,
  checklist: [], evidence_count: 0,
};

const json = (payload, status = 200) => ({ status, headers: { 'Content-Type': 'application/json', 'X-Correlation-ID': correlationId }, body: JSON.stringify(payload) });
const orderView = () => ({
  id: workOrderId, code: workOrderCode, tenant_id: randomUUID(), site_id: siteId, building_id: buildingId,
  service_request_id: null, maintenance_occurrence_id: occurrenceId, title: 'Kiểm tra bơm nước',
  description: 'Bảo trì định kỳ cho kế hoạch PUMP-MONTHLY', status: workOrder.status,
  maintenance_deferred_until: workOrder.maintenance_deferred_until || null,
  assignment_needs_redispatch: Boolean(workOrder.assignment_needs_redispatch),
  assigned_to_id: workOrder.assigned_to_id, acceptance_mode: workOrder.acceptance_mode || null,
  acceptance_reason: workOrder.acceptance_reason || null, acceptance_evidence_id: null,
  result_summary: workOrder.result_summary || null, completed_at: workOrder.completed_at || null,
  closed_at: null, version: workOrder.version,
  checklist: checklist.map(item => ({ ...item })), evidence_count: evidence.length,
});
const check = (name, value = true) => { assert.ok(value, name); checks.push(name); console.log(`PASS ${name}`); };

async function openAs(browser, role) {
  const context = await browser.newContext({ viewport: { width: 1440, height: 920 }, locale: 'vi-VN' });
  contexts.push(context);
  const page = await context.newPage();
  page.on('pageerror', error => errors.push(`${role}: ${error.message}`));
  await context.route('**/api/v1/**', async route => {
    const req = route.request();
    const url = new URL(req.url());
    const body = (() => { try { return req.postDataJSON?.(); } catch { return null; } })();
    const headers = { 'Content-Type': 'application/json', 'X-Correlation-ID': correlationId };
    if (url.pathname.endsWith('/auth/login')) return route.fulfill(json({ access_token: `token-${role}` }));
    if (url.pathname.endsWith('/auth/me')) return route.fulfill(json({
      account_id: role === 'technician' ? technicianId : technicalLeadId, tenant_id: randomUUID(),
      username: `${role}.maintenance`, full_name: role, roles: [role], active_site_id: siteId,
      must_change_password: false, allowed_sites: [{ id: siteId, code: 'WEST', name: 'GreenCity West' }],
    }));
    if (url.pathname.endsWith('/service-requests')) return route.fulfill(json({ items: [], page: 1, page_size: 20, total: 0 }));
    if (url.pathname.endsWith('/notifications')) return route.fulfill(json({ items: [] }));
    if (url.pathname.endsWith('/maintenance/buildings')) return route.fulfill(json([
      { id: buildingId, code: 'A', name: 'Tòa A' },
      ...(riskMode ? [{ id: otherBuildingId, code: 'B', name: 'Tòa B' }] : []),
    ]));
    if (url.pathname.endsWith('/ai/maintenance/risk-insights')) {
      const building = url.searchParams.get('building_id');
      const requestedPage = Number(url.searchParams.get('page'));
      const pendingDisabledPanel = !riskMode
        && await page.getByRole('region', { name: 'Thiết bị cần kiểm tra sớm' }).count() > 0;
      riskQueries.push({ role, building, page: requestedPage, pendingDisabledPanel });
      if (riskReportError) {
        return route.fulfill(json({ error: { code: 'ERR-RISK-TEST', message: 'Lỗi tải giả lập.' } }, 503));
      }
      const total = building === buildingId ? (riskReportReduced ? 1 : 2) : 0;
      const returnedPage = Math.min(requestedPage, total || 1);
      return route.fulfill(json({
        enabled: riskMode, as_of: '2026-12-03T04:00:00Z', window_days: 90, minimum_incidents: 3,
        active_assets: 3, assets_with_incidents: total, unlinked_request_count: total ? 2 : 0,
        total, page: returnedPage, page_size: 1, items: total ? [{
          asset_id: returnedPage === 1 ? assetId : otherBuildingId,
          code: returnedPage === 1 ? 'AST-PUMP-0001' : 'AST-FAN-0001',
          name: returnedPage === 1 ? 'Bơm nước tầng hầm' : 'Quạt thông gió', incident_count: 3,
          latest_incident_at: '2026-11-03T03:00:00Z', last_maintenance_at: null, next_plan_due_at: '2026-12-09T03:00:00Z',
        }] : [],
      }));
    }
    if (url.pathname.endsWith(`/ai/maintenance/risk-insights/${assetId}/incidents`)) return route.fulfill(json({
      status: 'AVAILABLE', as_of: '2026-12-03T04:00:00Z', total: 3, page: 1, page_size: 20,
      items: [{ work_order_id: incidentOrderId, work_order_code: 'WO-AI06-TEST', request_code: 'SR-AI06-TEST',
        occurred_at: '2026-11-03T03:00:00Z', recorded_cause: 'Phớt bơm đã mòn' }],
    }));
    if (url.pathname.endsWith(`/work-orders/${incidentOrderId}`)) return route.fulfill(json(incidentView));
    if (url.pathname.includes(`/work-orders/${incidentOrderId}/`)) return route.fulfill(json([]));
    if (url.pathname.endsWith('/maintenance/assigned-work-orders')) return route.fulfill(json(role === 'technician' && workOrder?.assigned_to_id === technicianId ? [orderView()] : []));
    if (url.pathname.endsWith('/maintenance/assets') && req.method() === 'GET') return route.fulfill(json(asset ? [asset] : []));
    if (url.pathname.endsWith('/assets') && req.method() === 'POST') {
      asset = { id: assetId, tenant_id: randomUUID(), site_id: siteId, building_id: body.building_id, unit_id: null, code: `AST-${body.code}-0001`, name: body.name, description: body.description, status: 'ACTIVE', version: 1 };
      return route.fulfill(json(asset, 201));
    }
    if (url.pathname.endsWith(`/maintenance/assets/${assetId}/plans`) && req.method() === 'GET') return route.fulfill(json(plan ? [plan] : []));
    if (url.pathname.endsWith('/maintenance-plans') && req.method() === 'POST') {
      plan = { id: planId, tenant_id: randomUUID(), site_id: siteId, building_id: buildingId, asset_id: body.asset_id,
        code: body.code, title: body.title, interval_days: body.interval_days, next_due_at: body.next_due_at,
        checklist_template: body.checklist, evidence_required: body.evidence_required, is_active: true, version: 1 };
      return route.fulfill(json(plan, 201));
    }
    if (url.pathname.endsWith('/maintenance/scheduler/run')) {
      if (!occurrence) {
        occurrence = { id: occurrenceId, asset_id: assetId, plan_id: planId, due_at: plan.next_due_at,
          status: 'WO_CREATED', defer_until: null, defer_reason: null, completed_at: null, work_order_id: workOrderId, version: 1 };
        workOrder = { status: 'DRAFT', assigned_to_id: null, version: 1, result_summary: null };
        checklist = body ? plan.checklist_template.map((item, index) => ({ id: randomUUID(), position: index + 1,
          label: item.label, is_required: item.required, is_completed: false, result: null, version: 1 })) : [];
      }
      return route.fulfill(json({ items: [{ occurrence_id: occurrenceId, work_order_id: workOrderId, plan_id: planId, due_at: occurrence.due_at, replayed: false }] }));
    }
    if (url.pathname.endsWith('/maintenance/occurrences')) return route.fulfill(json({ items: occurrence ? [occurrence] : [] }));
    if (url.pathname.endsWith(`/assets/${assetId}/maintenance-history`)) return route.fulfill(json({ items: history }));
    if (url.pathname.endsWith(`/work-orders/${workOrderId}/assignees`)) return route.fulfill(json([
      { id: technicianId, full_name: 'Kỹ thuật viên A', role: 'technician', eligible: true, shift_ends_at: '2030-01-01T17:00:00+07:00' },
    ]));
    if (url.pathname.endsWith(`/work-orders/${workOrderId}/evidence`) && req.method() === 'GET') return route.fulfill(json(evidence));
    if (url.pathname.endsWith(`/work-orders/${workOrderId}/evidence`) && req.method() === 'POST') {
      const item = { id: randomUUID(), work_order_id: workOrderId, original_name: req.headers()['x-file-name'], mime_type: 'image/png', size_bytes: 4, sha256: 'c'.repeat(64) };
      evidence.push(item); return route.fulfill(json(item, 201));
    }
    if (url.pathname.endsWith(`/work-orders/${workOrderId}/cost-lines`) && req.method() === 'GET') return route.fulfill(json([]));
    if (url.pathname.endsWith(`/work-orders/${workOrderId}/assign`)) { workOrder.assigned_to_id = body.assignee_id; workOrder.status = 'ASSIGNED'; workOrder.version += 1; return route.fulfill(json(orderView())); }
    if (url.pathname.endsWith(`/work-orders/${workOrderId}/start`)) { workOrder.status = 'IN_PROGRESS'; workOrder.version += 1; occurrence.status = 'IN_PROGRESS'; occurrence.version += 1; return route.fulfill(json(orderView())); }
    if (/\/work-orders\/[^/]+\/checklist\/[^/]+$/.test(url.pathname)) {
      const item = checklist.find(entry => url.pathname.endsWith(`/${entry.id}`));
      item.is_completed = body.is_completed; item.result = body.result; item.version += 1;
      return route.fulfill(json(item));
    }
    if (url.pathname.endsWith(`/work-orders/${workOrderId}/submit`)) { workOrder.status = 'WAITING_ACCEPTANCE'; workOrder.result_summary = body.result_summary; workOrder.version += 1; return route.fulfill(json(orderView())); }
    if (url.pathname.endsWith(`/work-orders/${workOrderId}/accept`)) {
      workOrder.status = 'COMPLETED'; workOrder.acceptance_mode = body.mode; workOrder.completed_at = '2026-09-25T03:00:00Z'; workOrder.version += 1;
      occurrence.status = 'COMPLETED'; occurrence.completed_at = workOrder.completed_at; occurrence.version += 1;
      history = [{ id: randomUUID(), asset_id: assetId, occurrence_id: occurrenceId, work_order_id: workOrderId,
        performed_by_id: technicianId, accepted_by_id: technicalLeadId, result_summary: workOrder.result_summary, completed_at: workOrder.completed_at }];
      return route.fulfill(json(orderView()));
    }
    if (url.pathname.endsWith(`/work-orders/${workOrderId}`)) return route.fulfill(json(orderView()));
    return route.fulfill(json({ error: { code: 'ERR-NOTFOUND', message: 'Không tìm thấy.', correlation_id: correlationId } }, 404));
  });
  await page.goto(process.env.UX_BASE_URL || 'http://127.0.0.1:3000/');
  await page.locator('#staff-username').fill(`${role}.maintenance`);
  await page.locator('#staff-password').fill(`test-${randomUUID()}`);
  await page.getByRole('button', { name: 'Đăng nhập', exact: true }).click();
  const disabledRiskResponse = !riskMode && role === 'technical_lead'
    ? page.waitForResponse(response => new URL(response.url()).pathname.endsWith('/ai/maintenance/risk-insights'))
    : null;
  await page.getByRole('navigation', { name: 'Điều hướng chính' }).getByRole('button', { name: 'Kỹ thuật và bảo trì', exact: true }).click();
  await page.getByRole('heading', { name: role === 'technician' ? 'Bảo trì của tôi' : 'Kỹ thuật và bảo trì' }).waitFor();
  await disabledRiskResponse;
  return { context, page };
}

(async () => {
  const browser = await chromium.launch({ headless: true, channel: 'msedge' });
  try {
    const lead = await openAs(browser, 'technical_lead');
    if (riskMode) {
      const panel = lead.page.getByRole('region', { name: 'Thiết bị cần kiểm tra sớm' });
      await panel.getByRole('heading', { name: /AST-PUMP-0001/ }).waitFor();
      check('lead sees risk totals and unlinked data warning', await panel.getByText(/2 phản ánh có phiếu/).isVisible());
      await panel.getByRole('button', { name: 'Xem phiếu làm căn cứ' }).click();
      await panel.getByText('Nguyên nhân đã ghi nhận: Phớt bơm đã mòn').waitFor();
      await panel.getByRole('button', { name: 'Mở phiếu WO-AI06-TEST' }).click();
      const dialog = lead.page.getByRole('dialog', { name: 'Chi tiết phiếu kỹ thuật' });
      await dialog.getByText(/Khắc phục sự cố bơm giả lập/).first().waitFor();
      check('risk evidence opens the existing technical work order dialog');
      await dialog.getByRole('button', { name: 'Đóng chi tiết' }).click();
      const pagination = panel.getByRole('navigation', { name: 'Phân trang cảnh báo bảo trì' });
      await pagination.getByRole('button', { name: 'Trang sau' }).click();
      await panel.getByRole('heading', { name: /AST-FAN-0001/ }).waitFor();
      check('risk alerts can be paginated', await pagination.getByText('Trang 2 / 2').isVisible());
      riskReportReduced = true;
      riskReportError = true;
      await panel.getByRole('button', { name: 'Cập nhật cảnh báo bảo trì' }).click();
      const alert = panel.getByRole('alert');
      await alert.waitFor();
      riskReportError = false;
      await alert.getByRole('button', { name: 'Thử lại' }).click();
      await panel.getByRole('heading', { name: /AST-PUMP-0001/ }).waitFor();
      check('retry loads the last valid risk page after the result set shrinks',
        riskQueries.at(-1).page === 2 && await pagination.count() === 0 && await alert.count() === 0);
      await lead.page.getByLabel('Tòa nhà', { exact: true }).selectOption(otherBuildingId);
      await panel.getByText('Chưa có lịch sử sự cố gắn thiết bị để đánh giá.').waitFor();
      check('changing buildings clears the previous risk results',
        riskQueries.at(-1).building === otherBuildingId && await panel.getByText(/AST-PUMP-0001/).count() === 0);
      const tech = await openAs(browser, 'technician');
      check('technician does not load the lead risk panel',
        await tech.page.getByRole('heading', { name: 'Thiết bị cần kiểm tra sớm' }).count() === 0
        && !riskQueries.some(query => query.role === 'technician'));
      check('AI-06 has no runtime browser errors', errors.length === 0);
      console.log(`AI-06 UX: ${checks.length} checks passed.`);
      return;
    }
    await lead.page.getByRole('region', { name: 'Thiết bị cần kiểm tra sớm' }).waitFor({ state: 'hidden' });
    check('the disabled risk panel is hidden while checking the feature flag and after loading',
      !riskQueries[0].pendingDisabledPanel);
    const assetType = lead.page.getByLabel('Mã loại tài sản (tự cấp mã AST)', { exact: true });
    check('asset type input describes the server-generated asset code', await assetType.getAttribute('aria-describedby') === 'maintenance-asset-type-hint'
      && await lead.page.locator('#maintenance-asset-type-hint').isVisible());
    if (evidenceDir) await lead.page.screenshot({ path: path.join(evidenceDir, 'maintenance-asset-type-hint.png'), fullPage: true });
    await assetType.fill('PUMP');
    await lead.page.getByLabel('Tên thiết bị').fill('Bơm nước tầng hầm');
    await lead.page.getByLabel('Mô tả').fill('Thiết bị bơm chính tòa A.');
    await lead.page.getByRole('button', { name: 'Tạo tài sản' }).click();
    await lead.page.getByText('Đã tạo tài sản.', { exact: true }).waitFor();
    check('technical lead creates Asset through the scoped API with a generated code', asset?.building_id === buildingId && asset?.code === 'AST-PUMP-0001');
    await lead.page.getByLabel('Mã kế hoạch').fill('PUMP-MONTHLY');
    await lead.page.getByLabel('Tên kế hoạch').fill('Kiểm tra bơm nước');
    await lead.page.getByRole('button', { name: 'Tạo kế hoạch bảo trì' }).click();
    await lead.page.getByText('Đã tạo kế hoạch bảo trì.', { exact: true }).waitFor();
    check('Maintenance Plan is saved with checklist and next due date', plan?.asset_id === assetId && plan.checklist_template.length === 3);
    await lead.page.getByRole('button', { name: 'Tạo lịch bảo trì tự động' }).click();
    await lead.page.getByText('Đã tạo lịch bảo trì tự động và cập nhật lại danh sách phiếu giao việc.', { exact: true }).waitFor();
    check('scheduler creates one occurrence linked to a Work Order', occurrence?.work_order_id === workOrderId);
    workOrder.maintenance_deferred_until = '2099-01-01T04:00:00Z';
    await lead.page.getByRole('button', { name: 'Mở phiếu giao việc' }).click();
    await lead.page.getByText('Đang hoãn bảo trì', { exact: true }).waitFor();
    check('Deferred maintenance displays the approved date and hides assignment controls',
      await lead.page.getByText(/Hoãn đến/).isVisible()
      && await lead.page.getByRole('button', { name: 'Phân công', exact: true }).count() === 0);
    workOrder.maintenance_deferred_until = null;
    workOrder.assignment_needs_redispatch = true;
    await lead.page.getByRole('button', { name: 'Mở phiếu giao việc' }).click();
    await lead.page.getByText('Cần phân công lại', { exact: true }).waitFor();
    await lead.page.getByLabel('Giao cho kỹ thuật viên').selectOption(technicianId);
    await lead.page.getByRole('button', { name: 'Phân công' }).click();
    check('technical lead assigns the maintenance Work Order to the listed technician', workOrder.assigned_to_id === technicianId);
    await lead.context.close();

    const tech = await openAs(browser, 'technician');
    await tech.page.getByRole('button', { name: 'Mở phiếu giao việc' }).click();
    await tech.page.getByRole('button', { name: 'Bắt đầu xử lý' }).click();
    for (const item of checklist) {
      const result = tech.page.getByRole('textbox', { name: `Kết quả ${item.label}`, exact: true });
      const row = tech.page.locator('.workflow-checklist-row').filter({ has: result });
      await result.fill('Đã kiểm tra và ghi nhận kết quả.');
      await row.getByRole('checkbox').click();
      await row.getByRole('checkbox', { checked: true }).waitFor();
    }
    await tech.page.locator('.workflow-file-button input').setInputFiles({ name: 'pump.png', mimeType: 'image/png', buffer: Buffer.from([1, 2, 3, 4]) });
    await tech.page.getByText('Đã tải bằng chứng lên.', { exact: true }).waitFor();
    await tech.page.getByLabel('Kết quả xử lý').fill('Bơm hoạt động bình thường sau bảo trì.');
    await tech.page.getByRole('button', { name: 'Gửi nghiệm thu' }).click();
    await tech.page.getByText('Đã gửi phiếu giao việc để nghiệm thu.', { exact: true }).waitFor();
    check('assigned technician completes the maintenance checklist and submits evidence', workOrder.status === 'WAITING_ACCEPTANCE' && evidence.length === 1);
    await tech.context.close();

    const leadAccept = await openAs(browser, 'technical_lead');
    await leadAccept.page.getByRole('button', { name: 'Mở phiếu giao việc' }).click();
    await leadAccept.page.getByRole('button', { name: 'Nghiệm thu kỹ thuật' }).click();
    await leadAccept.page.getByText('Đã nghiệm thu kỹ thuật.', { exact: true }).waitFor();
    await leadAccept.page.getByText(/1 lần nghiệm thu/).waitFor();
    check('technical acceptance writes the Asset maintenance history', occurrence.status === 'COMPLETED' && history.length === 1);
    check('no runtime browser errors', errors.length === 0);
    console.log(`MAINTENANCE UX: ${checks.length} checks passed.`);
  } finally {
    await Promise.all(contexts.map(context => context.close().catch(() => {})));
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
