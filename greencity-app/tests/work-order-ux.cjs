const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const { randomUUID } = require('node:crypto');
const png = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aPwoAAAAASUVORK5CYII=', 'base64');

const siteId = randomUUID();
const buildingId = randomUUID();
const unitId = randomUUID();
const categoryId = randomUUID();
const requestId = randomUUID();
const cskhId = randomUUID();
const leadId = randomUUID();
const techId = randomUUID();
const assignmentId = randomUUID();
const correlationId = randomUUID();
const identities = { cskh: cskhId, technical_lead: leadId, technician: techId };
const requestRecord = {
  id: requestId, code: 'SR-GF02-001', tenant_id: randomUUID(), site_id: siteId, building_id: buildingId,
  unit_id: unitId, category_id: categoryId, category_code: 'TECHNICAL', category_name: 'Yêu cầu kỹ thuật',
  linked_request_id: null, link_type: null, link_reason: null,
  title: 'Đèn hành lang không sáng', description: 'Tầng ba mất đèn từ sáng nay.', priority: 'HIGH', status: 'NEW',
  sla_started_at: '2026-09-25T00:00:00Z', sla_duration_minutes: 240, sla_deadline: '2026-09-25T04:00:00Z',
  sla_breached_at: null, owner_account_id: cskhId, resolved_at: null, closed_at: null, csat_score: null, version: 1,
  unit_number: 'A-0301', building_code: 'A', building_name: 'Tòa A', created_at: '2026-09-25T00:00:00Z',
};
let workOrders = [];
let evidence = [];
let failPhotoPreview = false;
let publishedResult;
let costLines = [];
let checklist = [];
let nextVersion = 1;
let suggestionCalls = 0;
let technicianOnShift = true;
let expireShiftOnAssign = true;
const contexts = [];
const checks = [];
const errors = [];
const inbox = { technician: [], technical_lead: [], cskh: [] };
const workNotice = (role, template, title, extra = {}) => inbox[role].unshift({
  id: randomUUID(), domain_event_id: randomUUID(), template_code: template,
  template_snapshot: { title, body: workOrders[0].code, work_order_id: workOrders[0].id, ...extra },
  delivery_status: 'PENDING', created_at: new Date().toISOString(), read_at: null, requires_work: true,
});

const json = (payload, status = 200) => ({
  status,
  headers: { 'Content-Type': 'application/json', 'X-Correlation-ID': correlationId },
  body: JSON.stringify(payload),
});
const workOrderView = () => ({
  id: workOrders[0].id, code: workOrders[0].code, tenant_id: requestRecord.tenant_id, site_id: siteId,
  building_id: buildingId, service_request_id: requestId, maintenance_occurrence_id: null,
  title: workOrders[0].title, description: workOrders[0].description, status: workOrders[0].status,
  assigned_to_id: workOrders[0].assigned_to_id, assignment_pending: !!workOrders[0].assignment_pending,
  acceptance_mode: workOrders[0].acceptance_mode || null,
  acceptance_reason: workOrders[0].acceptance_reason || null, acceptance_evidence_id: workOrders[0].acceptance_evidence_id || null,
  result_summary: workOrders[0].result_summary || null, rework_reason: workOrders[0].rework_reason || null,
  completed_at: workOrders[0].completed_at || null,
  closed_at: workOrders[0].closed_at || null, version: workOrders[0].version,
  checklist: checklist.map(item => ({ ...item })), evidence_count: evidence.length,
});

function check(name, value = true) { assert.ok(value, name); checks.push(name); console.log(`PASS ${name}`); }

async function openAs(browser, role, openRequest = true) {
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
      account_id: identities[role], tenant_id: requestRecord.tenant_id, username: `${role}.ux`, full_name: role,
      roles: [role], active_site_id: siteId, must_change_password: false,
      allowed_sites: [{ id: siteId, code: 'WEST', name: 'GreenCity West' }],
    }));
    if (url.pathname.endsWith('/auth/logout')) return route.fulfill({ status: 204, headers });
    if (url.pathname.endsWith('/operations/my-work')) return route.fulfill(json({
      items: role === 'technician' && workOrders[0]?.assignment_pending
        ? [{ id: assignmentId, kind: 'WORK_ASSIGNMENT', title: 'Tiếp nhận phiếu sửa đèn', version: 1, data: {} }]
        : [],
      shifts: [],
      handoffs: [],
    }));
    if (url.pathname.endsWith(`/operations/my-work/${assignmentId}/acknowledge`)) {
      assert.equal(role, 'technician');
      assert.equal(body.action, 'ACCEPT_TECHNICAL_WORK');
      assert.equal(body.data, undefined);
      workOrders[0].assignment_pending = false;
      workOrders[0].assigned_to_id = techId;
      workOrders[0].status = 'ASSIGNED';
      workOrders[0].version += 1;
      inbox.technician.find(item => item.template_code === 'TECHNICAL_ASSIGNMENT').requires_work = false;
      return route.fulfill(json({ id: assignmentId, status: 'COMPLETED', version: 2 }));
    }
    if (url.pathname.endsWith('/notifications')) return route.fulfill(json({
      items: inbox[role].filter(item => url.searchParams.has('include_read') || !item.read_at),
    }));
    const read = url.pathname.match(/\/notifications\/([^/]+)\/read$/);
    if (read) {
      const item = inbox[role].find(entry => entry.id === read[1]);
      item.read_at = new Date().toISOString();
      return route.fulfill(json({ ...item, requires_work: false }));
    }
    if (url.pathname.endsWith('/service-requests') && req.method() === 'GET') return route.fulfill(json({
      items: [{ id: requestId, code: requestRecord.code, title: requestRecord.title, unit_id: unitId,
        unit_number: 'A-0301', building_id: buildingId, building_code: 'A', building_name: 'Tòa A',
        status: requestRecord.status, priority: requestRecord.priority, sla_deadline: requestRecord.sla_deadline,
        created_at: requestRecord.created_at }], page: 1, page_size: 20, total: 1,
    }));
    if (url.pathname.endsWith(`/service-requests/${requestId}/assignees`)) {
      return route.fulfill(json(url.searchParams.get('purpose') === 'triage'
        ? [{ id: cskhId, full_name: 'CSKH', role: 'cskh' }, { id: leadId, full_name: 'Trưởng kỹ thuật', role: 'technical_lead' }]
        : [{ id: techId, full_name: 'Kỹ thuật viên A', role: 'technician' }]));
    }
    if (url.pathname.endsWith(`/service-requests/${requestId}/work-orders`) && req.method() === 'GET') return route.fulfill(json(workOrders.map(() => workOrderView())));
    if (url.pathname.endsWith(`/service-requests/${requestId}/triage-suggestion`) && req.method() === 'POST') {
      assert.equal(role, 'cskh');
      assert.deepEqual(body, { expected_version: requestRecord.version });
      suggestionCalls += 1;
      if (suggestionCalls === 1) return route.fulfill(json({ error: {
        code: 'ERR-TRIAGE-SUGGESTION-UNAVAILABLE',
        message: 'Tạm thời chưa lấy được gợi ý. Bạn vẫn có thể phân loại yêu cầu thủ công.',
      } }, 503));
      return route.fulfill(json({
        summary: 'Đèn hành lang tầng ba không sáng từ sáng nay.',
        priority: 'MEDIUM',
        evidence: 'Tầng ba mất đèn từ sáng nay.',
        follow_up_question: 'Cả hành lang hay chỉ một đoạn bị mất đèn?',
      }));
    }
    if (url.pathname.endsWith(`/service-requests/${requestId}/triage`) && req.method() === 'POST') {
      requestRecord.status = 'TRIAGED'; requestRecord.priority = body.priority; requestRecord.owner_account_id = body.owner_account_id; requestRecord.version += 1;
      return route.fulfill(json(requestRecord));
    }
    if (url.pathname.endsWith(`/service-requests/${requestId}/work-orders`) && req.method() === 'POST') {
      const wo = { id: randomUUID(), code: 'WO-GF02-001', title: body.title, description: body.description, status: 'DRAFT', assigned_to_id: null, version: nextVersion++ };
      checklist = body.checklist.map((item, index) => ({ id: randomUUID(), label: item.label, position: index + 1,
        is_required: item.required, is_completed: false, result: null, version: 1 }));
      workOrders = [wo]; requestRecord.status = 'IN_PROGRESS'; requestRecord.version += 1;
      return route.fulfill(json(workOrderView(), 201));
    }
    if (url.pathname.endsWith(`/service-requests/${requestId}/close`)) {
      publishedResult = body;
      requestRecord.status = 'CLOSED'; requestRecord.version += 1;
      return route.fulfill(json(requestRecord));
    }
    if (url.pathname.endsWith(`/service-requests/${requestId}`)) return route.fulfill(json(requestRecord));
    if (url.pathname.endsWith(`/work-orders/${workOrders[0]?.id}/assignees`)) {
      assert.equal(role, 'technical_lead');
      assert.equal(url.searchParams.get('include_eligibility'), 'true');
      return route.fulfill(json([
        { id: techId, full_name: 'Kỹ thuật viên A', role: 'technician', eligible: technicianOnShift,
          ...(technicianOnShift ? { shift_ends_at: '2030-01-01T17:00:00+07:00' }
            : { reason: 'Chưa có ca đã duyệt phù hợp với thời điểm phân công.' }) },
        { id: 'unavailable', full_name: 'Kỹ thuật viên B', role: 'technician', eligible: false,
          reason: 'Chưa có ca đã duyệt phù hợp với thời điểm phân công.' },
      ]));
    }
    if (url.pathname.endsWith(`/work-orders/${workOrders[0]?.id}/evidence`) && req.method() === 'GET') return route.fulfill(json(evidence));
    if (url.pathname.endsWith(`/work-orders/${workOrders[0]?.id}/evidence/quality`)) return route.fulfill(json({ enabled: true }));
    if (evidence[0] && url.pathname.endsWith(`/work-orders/${workOrders[0]?.id}/evidence/${evidence[0].id}/quality`)) {
      if (req.method() !== 'POST' || req.postDataJSON()?.expected_version !== workOrders[0].version) {
        return route.fulfill(json({ detail: { message: 'Phiếu đã thay đổi.' } }, 409));
      }
      return route.fulfill(json({ issues: ['TOO_DARK'], compared_photo_id: null }));
    }
    const attachment = url.pathname.match(/\/attachments\/([^/]+)\/(signed-link|content)$/);
    if (attachment && evidence.some(item => item.id === attachment[1])) {
      if (attachment[2] === 'signed-link') {
        return route.fulfill(json({ url: `/api/v1/attachments/${attachment[1]}/content?signed_token=local-test` }));
      }
      if (failPhotoPreview) return route.fulfill(json({ error: { code: 'ERR-ATTACHMENT', message: 'Chưa có ảnh để xem.' } }, 404));
      return route.fulfill({ status: 200, contentType: 'image/png', body: png });
    }
    if (url.pathname.endsWith(`/work-orders/${workOrders[0]?.id}/evidence`) && req.method() === 'POST') {
      const item = { id: randomUUID(), work_order_id: workOrders[0].id, original_name: req.headers()['x-file-name'], mime_type: 'image/png', size_bytes: 4, sha256: 'b'.repeat(64) };
      evidence.push(item); return route.fulfill(json(item, 201));
    }
    if (url.pathname.endsWith(`/work-orders/${workOrders[0]?.id}/cost-lines`) && req.method() === 'GET') return route.fulfill(json(costLines));
    if (url.pathname.endsWith(`/work-orders/${workOrders[0]?.id}/cost-lines`) && req.method() === 'POST') {
      const item = { id: randomUUID(), work_order_id: workOrders[0].id, description: body.description,
        amount_vnd: body.amount_vnd, cost_bearer: body.cost_bearer, status: 'SUBMITTED', evidence_attachment_id: body.evidence_attachment_id || null, version: 1, pending_charge_id: null };
      costLines.push(item); return route.fulfill(json(item, 201));
    }
    if (url.pathname.endsWith(`/work-orders/${workOrders[0]?.id}/assign`)) {
      assert.equal(body.assignee_id, techId);
      if (expireShiftOnAssign) {
        expireShiftOnAssign = false;
        technicianOnShift = false;
        return route.fulfill(json({ error: { code: 'ERR-STAFF-ROSTER',
          message: 'Chưa có ca đã duyệt phù hợp với thời điểm phân công.', correlation_id: correlationId } }, 409));
      }
      workOrders[0].assignment_pending = true;
      workOrders[0].version += 1;
      workNotice('technician', 'TECHNICAL_ASSIGNMENT', 'Phiếu kỹ thuật mới được giao', { assignment_id: assignmentId });
      return route.fulfill(json(workOrderView()));
    }
    if (url.pathname.endsWith(`/work-orders/${workOrders[0]?.id}/offers/${assignmentId}`)) {
      assert.equal(role, 'technician');
      return route.fulfill(json({ id: assignmentId, version: 1, code: workOrders[0].code, title: workOrders[0].title,
        description: workOrders[0].description, shift_ends_at: '2030-01-01T17:00:00+07:00' }));
    }
    if (url.pathname.endsWith(`/work-orders/${workOrders[0]?.id}/start`)) { workOrders[0].status = 'IN_PROGRESS'; workOrders[0].version += 1; return route.fulfill(json(workOrderView())); }
    if (/\/work-orders\/[^/]+\/checklist\/[^/]+$/.test(url.pathname)) {
      const item = checklist.find(entry => url.pathname.endsWith(`/${entry.id}`));
      item.is_completed = body.is_completed; item.result = body.result; item.version += 1;
      return route.fulfill(json(item));
    }
    if (url.pathname.endsWith(`/work-orders/${workOrders[0]?.id}/submit`)) {
      workOrders[0].status = 'WAITING_ACCEPTANCE'; workOrders[0].result_summary = body.result_summary;
      workOrders[0].rework_reason = null; workOrders[0].version += 1;
      inbox.technician.filter(item => item.template_code === 'TECHNICAL_REWORK').forEach(item => { item.requires_work = false; });
      workNotice('technical_lead', 'TECHNICAL_ACCEPTANCE', 'Phiếu kỹ thuật chờ nghiệm thu');
      return route.fulfill(json(workOrderView()));
    }
    if (url.pathname.endsWith(`/work-orders/${workOrders[0]?.id}/request-rework`)) {
      assert.equal(role, 'technical_lead');
      assert.equal(body.expected_version, workOrders[0].version);
      workOrders[0].status = 'IN_PROGRESS'; workOrders[0].rework_reason = body.reason; workOrders[0].version += 1;
      inbox.technical_lead[0].requires_work = false;
      workNotice('technician', 'TECHNICAL_REWORK', 'Phiếu kỹ thuật cần làm lại');
      return route.fulfill(json(workOrderView()));
    }
    if (url.pathname.endsWith(`/work-orders/${workOrders[0]?.id}/accept`)) {
      workOrders[0].status = 'COMPLETED'; workOrders[0].acceptance_mode = body.mode; workOrders[0].acceptance_reason = body.reason;
      workOrders[0].acceptance_evidence_id = body.evidence_id; workOrders[0].version += 1; requestRecord.status = 'RESOLVED'; requestRecord.version += 1;
      return route.fulfill(json(workOrderView()));
    }
    if (url.pathname.endsWith(`/work-orders/${workOrders[0]?.id}/close`)) { workOrders[0].status = 'CLOSED'; workOrders[0].version += 1; return route.fulfill(json(workOrderView())); }
    if (url.pathname.endsWith(`/work-orders/${workOrders[0]?.id}`)) return route.fulfill(json(workOrderView()));
    return route.fulfill(json({ error: { code: 'ERR-NOTFOUND', message: 'Không tìm thấy.', correlation_id: correlationId } }, 404));
  });
  await page.goto(process.env.UX_BASE_URL || 'http://127.0.0.1:3000/');
  await page.locator('#staff-username').fill(`${role}.ux`);
  await page.locator('#staff-password').fill(`test-${randomUUID()}`);
  await page.getByRole('button', { name: 'Đăng nhập', exact: true }).click();
  if (openRequest) await openRequestDetails(page);
  return { context, page };
}

async function openRequestDetails(page) {
  await page.getByRole('navigation', { name: 'Điều hướng chính' }).getByRole('button', { name: 'Công việc và yêu cầu dịch vụ', exact: true }).click();
  await page.getByText('SR-GF02-001', { exact: true }).waitFor();
  await page.getByRole('button', { name: 'Mở yêu cầu SR-GF02-001' }).click();
  await page.getByRole('dialog').getByRole('heading', { name: 'Đèn hành lang không sáng', exact: true }).waitFor();
}

async function openInbox(page) {
  await page.getByRole('navigation', { name: 'Điều hướng chính' }).getByRole('button', { name: 'Thông báo', exact: true }).click();
}

(async () => {
  const browser = await chromium.launch({ headless: true, channel: 'msedge' });
  try {
    const cskh = await openAs(browser, 'cskh');
    const suggest = cskh.page.getByRole('button', { name: 'Gợi ý xử lý', exact: true });
    const saveTriage = cskh.page.getByRole('button', { name: 'Lưu phân loại', exact: true });
    const priority = cskh.page.getByRole('dialog').locator('select[name="priority"]');
    const createOrder = cskh.page.getByRole('button', { name: 'Lập phiếu giao việc', exact: true });
    check('New request has triage as the next action', await createOrder.count() === 0);
    await suggest.click();
    await cskh.page.getByText('Tạm thời chưa lấy được gợi ý. Bạn vẫn có thể phân loại yêu cầu thủ công.').waitFor();
    check('Provider failure leaves manual triage enabled', await saveTriage.isEnabled());
    await suggest.click();
    await cskh.page.getByText('Đèn hành lang tầng ba không sáng từ sáng nay.', { exact: true }).waitFor();
    await cskh.page.getByText('Cả hành lang hay chỉ một đoạn bị mất đèn?', { exact: true }).waitFor();
    await cskh.page.getByText('Căn cứ đề xuất', { exact: true }).waitFor();
    check('Suggestion displays a quotation from the source description',
      await cskh.page.locator('.workflow-triage-evidence q').textContent() === requestRecord.description);
    check('Showing a suggestion leaves the input and saved request intact', await priority.inputValue() === 'HIGH' && requestRecord.version === 1);
    await cskh.page.getByRole('button', { name: 'Dùng mức ưu tiên đề xuất' }).click();
    await cskh.page.getByLabel('Người phụ trách').selectOption(leadId);
    check('Applying a suggestion fills the form and waits for explicit save', await priority.inputValue() === 'MEDIUM' && requestRecord.priority === 'HIGH');
    await saveTriage.click();
    await cskh.page.getByText('Đã lưu phân loại yêu cầu.', { exact: true }).waitFor();
    check('CSKH triage persists owner and priority from the server response', requestRecord.status === 'TRIAGED' && requestRecord.owner_account_id === leadId && requestRecord.priority === 'MEDIUM');
    check('Order form prefills the request and suggests the category checklist',
      await cskh.page.getByLabel('Tiêu đề').inputValue() === requestRecord.title
      && await cskh.page.getByLabel('Mô tả').inputValue() === requestRecord.description
      && /Ghi nhận kết quả xử lý kỹ thuật/.test(await cskh.page.getByLabel('Danh sách kiểm tra').inputValue()));
    await createOrder.click();
    await cskh.page.getByText('WO-GF02-001', { exact: false }).waitFor();
    check('CSKH creates a Work Order with server-owned idempotency key', workOrders.length === 1 && workOrders[0].status === 'DRAFT');
    check('Extra order requires an explicit choice', await createOrder.count() === 0
      && await cskh.page.getByRole('button', { name: 'Thêm phiếu giao việc', exact: true }).isVisible());
    check('CSKH does not receive technician start controls', await cskh.page.getByRole('button', { name: 'Bắt đầu xử lý' }).count() === 0);
    await cskh.context.close();

    const lead = await openAs(browser, 'technical_lead');
    const choice = lead.page.getByLabel('Giao cho kỹ thuật viên');
    await choice.waitFor();
    check('Lead can choose only qualified technicians and a sole candidate is preselected',
      await choice.inputValue() === techId && await choice.locator('option[value="unavailable"]').count() === 0);
    await lead.page.getByText('Chưa thể nhận việc (1)', { exact: true }).click();
    await lead.page.getByText('Chưa có ca đã duyệt phù hợp với thời điểm phân công.', { exact: true }).waitFor();
    check('Lead sees the reason a technician is unavailable before assigning');
    const assign = lead.page.getByRole('button', { name: 'Phân công', exact: true });
    await assign.click();
    await lead.page.getByText('Chưa có kỹ thuật viên đủ điều kiện lúc này.', { exact: true }).waitFor();
    check('A shift change refreshes the list and prevents a stale assignment',
      await assign.count() === 0 && !workOrders[0].assignment_pending);
    technicianOnShift = true;
    await lead.page.getByRole('button', { name: 'Cập nhật danh sách', exact: true }).click();
    await assign.click();
    await lead.page.getByText('Chờ kỹ thuật viên nhận việc', { exact: true }).waitFor();
    check('Technical Lead sees a pending handoff before acknowledgement',
      workOrders[0].status === 'DRAFT' && workOrders[0].assigned_to_id === null);
    await lead.context.close();

    const technician = await openAs(browser, 'technician', false);
    await openInbox(technician.page);
    const markRead = technician.page.waitForResponse(response => response.url().includes('/notifications/') && response.url().endsWith('/read'));
    await technician.page.getByRole('button', { name: 'Mở phiếu để nhận việc' }).click();
    const offerDialog = technician.page.getByRole('dialog', { name: 'Chi tiết phiếu kỹ thuật' });
    await offerDialog.getByRole('button', { name: 'Nhận việc', exact: true }).waitFor();
    await markRead;
    check('Opening the inbox item reads it while keeping the assignment pending', inbox.technician[0].read_at && workOrders[0].assignment_pending);
    await offerDialog.getByRole('button', { name: 'Nhận việc', exact: true }).click();
    await offerDialog.getByText('Đã nhận việc. Phiếu đã có trong lịch cá nhân.', { exact: true }).waitFor();
    check('Single acceptance click opens the same work order without entering evidence fields', workOrders[0].status === 'ASSIGNED');
    await technician.page.getByRole('button', { name: 'Bắt đầu xử lý' }).click();
    await technician.page.getByText('Đã bắt đầu xử lý.', { exact: true }).waitFor();
    check('Review submission is disabled while required items are missing',
      await technician.page.getByRole('button', { name: 'Gửi nghiệm thu' }).isDisabled());
    for (const item of checklist) {
      const row = technician.page.locator('.workflow-checklist-row').filter({ hasText: item.label });
      await row.getByRole('textbox').fill('Đã kiểm tra và ghi nhận kết quả.');
      await row.getByRole('checkbox').click();
      await row.getByRole('checkbox', { checked: true }).waitFor();
    }
    await technician.page.locator('.workflow-file-button input').setInputFiles({ name: 'evidence.png', mimeType: 'image/png', buffer: Buffer.from([1, 2, 3, 4]) });
    await technician.page.getByText('Đã tải bằng chứng lên.', { exact: true }).waitFor();
    const cost = technician.page.locator('.workflow-cost-section');
    await cost.getByLabel('Mô tả').fill('Bóng đèn thay mới');
    await cost.getByLabel('Số tiền (₫)').fill('50000');
    await cost.getByRole('button', { name: 'Ghi nhận chi phí' }).click();
    await technician.page.getByText('Đã ghi nhận chi phí.', { exact: true }).waitFor();
    await technician.page.getByLabel('Kết quả xử lý', { exact: true }).fill('Đã kiểm tra, thiết bị hoạt động bình thường.');
    await technician.page.getByRole('button', { name: 'Gửi nghiệm thu' }).click();
    await technician.page.getByText('Đã gửi phiếu giao việc để nghiệm thu.', { exact: true }).waitFor();
    check('Technician checklist, private evidence, cost and submit are persisted in the mocked API flow', workOrders[0].status === 'WAITING_ACCEPTANCE' && evidence.length === 1 && costLines.length === 1);
    await technician.context.close();

    const review = await openAs(browser, 'technical_lead', false);
    await openInbox(review.page);
    await review.page.getByRole('button', { name: 'Mở phiếu để nghiệm thu' }).click();
    const reviewDialog = review.page.getByRole('dialog', { name: 'Chi tiết phiếu kỹ thuật' });
    await reviewDialog.getByText('Đã kiểm tra, thiết bị hoạt động bình thường.', { exact: true }).waitFor();
    await reviewDialog.getByRole('button', { name: 'Xem ảnh', exact: true }).click();
    await review.page.waitForFunction(() => document.querySelector('.workflow-evidence-preview')?.naturalWidth > 0);
    check('Lead can inspect the private evidence in the same dialog');
    await reviewDialog.getByRole('button', { name: 'Kiểm tra chất lượng ảnh' }).click();
    await reviewDialog.getByRole('status').getByText('Ảnh có thể quá tối.', { exact: false }).waitFor();
    check('Photo warnings are visible and still allow the lead to accept the work',
      await reviewDialog.getByRole('button', { name: 'Nghiệm thu kỹ thuật', exact: true }).isEnabled());
    await reviewDialog.getByRole('button', { name: 'Ẩn ảnh', exact: true }).click();
    check('Closing the photo preview clears the result',
      await reviewDialog.getByText('Ảnh có thể quá tối.', { exact: false }).count() === 0);
    failPhotoPreview = true;
    await reviewDialog.getByRole('button', { name: 'Xem ảnh', exact: true }).click();
    await reviewDialog.getByRole('alert').getByText(/Chưa mở được ảnh xem trước/).waitFor();
    await reviewDialog.getByRole('button', { name: 'Kiểm tra chất lượng ảnh' }).click();
    await reviewDialog.getByRole('status').getByText('Ảnh có thể quá tối.', { exact: false }).waitFor();
    check('Lead can run a server photo check after the preview fails',
      await reviewDialog.getByRole('button', { name: 'Nghiệm thu kỹ thuật', exact: true }).isEnabled());
    failPhotoPreview = false;
    await reviewDialog.getByRole('button', { name: 'Ẩn ảnh', exact: true }).click();
    await reviewDialog.getByRole('button', { name: 'Yêu cầu làm lại', exact: true }).click();
    await reviewDialog.getByLabel('Nội dung cần làm lại').fill('Kiểm tra thêm công tắc ở tầng ba.');
    await reviewDialog.getByRole('button', { name: 'Gửi yêu cầu làm lại' }).click();
    await reviewDialog.getByText('Đã gửi yêu cầu làm lại cho kỹ thuật viên.', { exact: true }).waitFor();
    check('Review from the inbox can return the same work order with a reason', workOrders[0].status === 'IN_PROGRESS');
    await review.context.close();

    const rework = await openAs(browser, 'technician', false);
    await openInbox(rework.page);
    await rework.page.getByRole('button', { name: 'Xem yêu cầu làm lại' }).click();
    const reworkDialog = rework.page.getByRole('dialog', { name: 'Chi tiết phiếu kỹ thuật' });
    await reworkDialog.getByText('Kiểm tra thêm công tắc ở tầng ba.', { exact: true }).waitFor();
    check('Reopened work shows the reviewer reason beside the actual work actions', await reworkDialog.getByRole('button', { name: 'Gửi nghiệm thu' }).isEnabled());
    await reworkDialog.getByLabel('Kết quả xử lý', { exact: true }).fill('Đã kiểm tra bổ sung công tắc tầng ba.');
    await reworkDialog.getByRole('button', { name: 'Gửi nghiệm thu' }).click();
    await reworkDialog.getByText('Đã gửi phiếu giao việc để nghiệm thu.', { exact: true }).waitFor();
    await rework.context.close();

    const cskhAccept = await openAs(browser, 'cskh');
    await cskhAccept.page.getByLabel('Lý do nghiệm thu thay mặt').fill('Đã xác nhận với cư dân.');
    await cskhAccept.page.getByLabel('Bằng chứng').selectOption(evidence[0].id);
    await cskhAccept.page.getByRole('button', { name: 'Nghiệm thu thay mặt' }).click();
    await cskhAccept.page.getByText('Đã nghiệm thu thay mặt cư dân.', { exact: true }).waitFor();
    await cskhAccept.page.getByRole('button', { name: 'Đóng phiếu giao việc' }).click();
    await cskhAccept.page.getByText('Đã đóng phiếu giao việc.', { exact: true }).waitFor();
    await cskhAccept.page.getByLabel('Kết quả gửi cư dân (không bắt buộc)').fill('Đã thay và kiểm tra đèn hành lang.');
    await cskhAccept.page.getByText('Chọn ảnh chia sẻ với cư dân', { exact: true }).click();
    await cskhAccept.page.getByRole('option', { name: 'evidence.png' }).waitFor({ state: 'attached' });
    await cskhAccept.page.getByLabel('Ảnh kết quả', { exact: true }).selectOption(evidence[0].id);
    await cskhAccept.page.getByRole('button', { name: 'Đóng yêu cầu', exact: true }).click();
    await cskhAccept.page.getByText('Đã đóng yêu cầu.', { exact: true }).waitFor();
    check('CSKH proxy accepts with evidence, then closes the resolved request', workOrders[0].status === 'CLOSED' && requestRecord.status === 'CLOSED');
    check('Closure publishes the explicitly selected result and photo', publishedResult.resident_photo_id === evidence[0].id
      && publishedResult.resident_result === 'Đã thay và kiểm tra đèn hành lang.');
    check('no runtime browser errors', errors.length === 0);
    console.log(`WORK ORDER UX: ${checks.length} checks passed.`);
  } finally {
    await Promise.all(contexts.map(context => context.close().catch(() => {})));
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
