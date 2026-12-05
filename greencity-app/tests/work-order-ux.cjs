const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const { randomUUID } = require('node:crypto');
const departmentMode = process.argv.includes('--department-ai');
const png = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aPwoAAAAASUVORK5CYII=', 'base64');
const cleaningImages = [];
let failNextCleaningImageList = false;
let pendingCleaningImageList;

const siteId = randomUUID();
const buildingId = randomUUID();
const unitId = randomUUID();
const categoryId = randomUUID();
const visionCategoryId = randomUUID();
const requestId = randomUUID();
const cskhId = randomUUID();
const leadId = randomUUID();
const techId = randomUUID();
const alternateTechId = randomUUID();
const assignmentId = randomUUID();
const correlationId = randomUUID();
const patrolId = randomUUID();
const securityShiftId = randomUUID();
const cleaningTaskId = randomUUID();
const identities = { cskh: cskhId, technical_lead: leadId, technician: techId, admin: randomUUID(),
  security: randomUUID(), cleaning: randomUUID() };
const requestRecord = {
  id: requestId, code: 'SR-GF02-001', tenant_id: randomUUID(), site_id: siteId, building_id: buildingId,
  unit_id: unitId, category_id: categoryId, category_code: 'TECHNICAL', category_name: 'Yêu cầu kỹ thuật',
  linked_request_id: null, link_type: null, link_reason: null,
  title: 'Đèn hành lang không sáng', description: 'Tầng ba mất đèn từ sáng nay.', priority: 'HIGH', status: 'NEW',
  sla_started_at: '2026-09-25T00:00:00Z', sla_duration_minutes: 240, sla_deadline: '2026-09-25T04:00:00Z',
  sla_breached_at: null, owner_account_id: cskhId, resolved_at: null, closed_at: null, csat_score: null, version: 1,
  unit_number: 'A-0301', building_code: 'A', building_name: 'Tòa A', created_at: '2026-09-25T00:00:00Z',
};
const duplicateCandidate = { id: randomUUID(), code: 'SR-RELATED-01', title: 'Mất điện hành lang tầng ba',
  version: 2, status: 'IN_PROGRESS', created_at: requestRecord.created_at,
  reason_codes: ['SIMILAR_DESCRIPTION', 'SAME_REPORTED_AREA'] };
const duplicateCandidates = [duplicateCandidate, ...[2, 3, 4, 5].map(number => ({
  ...duplicateCandidate, id: randomUUID(), code: `SR-RELATED-0${number}`,
}))];
let duplicateWrites = 0;
let workOrders = [];
let evidence = [];
let failPhotoPreview = false;
let publishedResult;
let duplicateCloseWrites = 0;
let failNextRequestReload = false;
let costLines = [];
let checklist = [];
let nextVersion = 1;
let suggestionCalls = 0;
let copilotCalls = 0;
const conversation = [];
const generatedReply = 'Ban quản lý đã tiếp nhận phản ánh về đèn hành lang và đang chuyển bộ phận phụ trách kiểm tra.';
let technicianOnShift = true;
let expireShiftOnAssign = true;
let conflictOnAssign = true;
let skillConflictOnAssign = true;
let failNextOrderReload = false;
let assignCalls = 0;
const assignmentVersions = [];
let skillRequirement = { version: 0, code: null, name: null };
const skillSettings = {
  categories: [{ id: categoryId, name: requestRecord.category_name, requirement: { version: 0, code: null, name: null } }],
  skills: [{ code: 'ELECTRIC', name: 'Điện' }],
  asset_types: [{ code: 'PUMP', name: 'Máy bơm', active: true, requirement: { version: 0, code: null, name: null } }],
  assets: [{ id: randomUUID(), code: 'AST-UX-001', name: 'Máy bơm tầng hầm', version: 1, asset_type_code: null }],
  staff_skill_review: [{ profile_id: randomUUID(), title: 'Hồ sơ kỹ thuật viên A', original_skill: 'Điện dân dụng',
    version: 1, mapped_code: null, can_map: true }],
};
const eligibilityVersions = [];
const contexts = [];
const checks = [];
const errors = [];
const inbox = { technician: [], technical_lead: [], cskh: [], admin: [], security: [], cleaning: [] };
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
  assignment_skill_requirement: skillRequirement,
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
    if (url.pathname.endsWith('/ai/staff/recommended-queue')) {
      assert.equal(url.searchParams.get('role'), role);
      const item = departmentMode && role === 'cleaning' ? {
        id: requestId, target_id: requestId, target_kind: 'service_request', title: 'Phản ánh đã giao cho Vệ sinh',
      } : {
        technician: workOrders[0] && { id: workOrders[0].id, target_id: workOrders[0].id, title: 'Đèn hành lang' },
        security: { id: patrolId, target_id: securityShiftId, title: 'Sảnh tuần tra' },
        cleaning: { id: cleaningTaskId, target_id: cleaningTaskId, title: 'Sảnh vệ sinh' },
      }[role];
      return route.fulfill(json({ role, enabled: true, total: Number(Boolean(item)), as_of: new Date().toISOString(),
        items: item ? [{ ...item, building_id: buildingId, building: 'Tòa A', reason_codes: ['DUE_SOON'] }] : [] }));
    }
    if (url.pathname.endsWith('/portal/options')) return route.fulfill(json({
      buildings: [{ id: buildingId, name: 'Tòa A' }], units: [],
    }));
    if (url.pathname.endsWith('/operations/work-order-skills')) {
      assert.equal(role, 'admin');
      assert.equal(url.searchParams.get('building_id'), buildingId);
      return route.fulfill(json(skillSettings));
    }
    if (url.pathname.endsWith(`/operations/work-order-skills/${buildingId}/categories/${categoryId}`)) {
      assert.equal(role, 'admin');
      assert.deepEqual(body, { skill_code: 'ELECTRIC', reason: 'Quy định công việc điện', expected_version: 0 });
      skillSettings.categories[0].requirement = { version: 1, code: 'ELECTRIC', name: 'Điện' };
      return route.fulfill(json(skillSettings.categories[0].requirement));
    }
    if (url.pathname.endsWith(`/operations/work-order-skills/${buildingId}/asset-types`)) {
      assert.deepEqual(body, { skill_code: 'ELECTRIC', asset_type_code: 'PUMP',
        expected_version: 0, reason: 'Quy định bảo trì bơm' });
      skillSettings.asset_types[0].requirement = { version: 1, code: 'ELECTRIC', name: 'Điện' };
      return route.fulfill(json(skillSettings.asset_types[0].requirement));
    }
    if (url.pathname.endsWith(`/operations/work-order-skills/assets/${skillSettings.assets[0].id}/type`)) {
      assert.deepEqual(body, { asset_type_code: 'PUMP', expected_version: 1, reason: 'Đã xác minh loại thiết bị' });
      Object.assign(skillSettings.assets[0], { asset_type_code: 'PUMP', version: 2 });
      return route.fulfill(json(skillSettings.assets[0]));
    }
    const review = skillSettings.staff_skill_review[0];
    if (url.pathname.endsWith(`/operations/work-order-skills/staff/${review.profile_id}`)) {
      assert.equal(role, 'admin');
      assert.deepEqual(body, { skill_code: 'ELECTRIC', reason: 'Đã kiểm tra hồ sơ',
        expected_version: review.version, original_skill: review.original_skill });
      review.version += 1;
      review.mapped_code = body.skill_code;
      return route.fulfill(json({ version: review.version }));
    }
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
        created_at: requestRecord.created_at, routing_department: requestRecord.routing_department,
        routing_status: requestRecord.routing_status, routing_result_summary: requestRecord.routing_result_summary,
        is_routing_assignee: requestRecord.routing_assignee_id === identities[role], version: requestRecord.version }],
      page: 1, page_size: 20, total: 1,
    }));
    if (url.pathname.endsWith(`/service-requests/${requestId}/assignees`)) {
      if (departmentMode && url.searchParams.get('purpose') === 'cleaning') {
        return route.fulfill(json([{ id: identities.cleaning, full_name: 'Nhân viên Vệ sinh', role: 'cleaning' }]));
      }
      return route.fulfill(json(url.searchParams.get('purpose') === 'triage'
        ? [{ id: cskhId, full_name: 'CSKH', role: 'cskh' }, { id: leadId, full_name: 'Trưởng kỹ thuật', role: 'technical_lead' }]
        : [{ id: techId, full_name: 'Kỹ thuật viên A', role: 'technician' }]));
    }
    if (url.pathname.endsWith(`/service-requests/${requestId}/work-orders`) && req.method() === 'GET') {
      if (failNextOrderReload) {
        failNextOrderReload = false;
        return route.fulfill(json({ error: {
          code: 'ERR-INTERNAL', message: 'Tạm thời chưa tải được phiếu kỹ thuật.',
        } }, 500));
      }
      return route.fulfill(json(workOrders.map(() => workOrderView())));
    }
    if (url.pathname.endsWith(`/service-requests/${requestId}/triage-suggestion`) && req.method() === 'POST') {
      assert.equal(role, 'cskh');
      assert.deepEqual(body, { expected_version: requestRecord.version });
      suggestionCalls += 1;
      if (departmentMode) return route.fulfill(json({ summary: 'Cần quét dọn sảnh.', priority: 'MEDIUM', evidence: null,
        follow_up_question: null, suggested_routing_department: 'CLEANING', suggested_checklist: ['Kiểm tra bóng đèn'] }));
      if (suggestionCalls === 1) return route.fulfill(json({ error: {
        code: 'ERR-TRIAGE-SUGGESTION-UNAVAILABLE',
        message: 'Tạm thời chưa lấy được gợi ý. Bạn vẫn có thể phân loại yêu cầu thủ công.',
      } }, 503));
      return route.fulfill(json({
        summary: 'Đèn hành lang tầng ba không sáng từ sáng nay.',
        priority: 'MEDIUM',
        evidence: 'Tầng ba mất đèn từ sáng nay.',
        follow_up_question: 'Cả hành lang hay chỉ một đoạn bị mất đèn?',
        visual_status: 'ANALYZED',
        visual_findings: [{ image_number: 1, observation: 'Đèn ở hành lang không phát sáng.' }],
        suggested_category: { id: visionCategoryId, name: 'Chiếu sáng khu vực chung' },
        suggested_checklist: ['Quan sát đèn trần hành lang', 'Ghi nhận kết quả xử lý kỹ thuật', 'Đối chiếu tình trạng sau kiểm tra'],
        suggested_materials: ['Bóng đèn'],
      }));
    }
    if (url.pathname.endsWith(`/requests/${requestId}/messages`)) {
      assert.equal(role, 'cskh');
      if (req.method() === 'GET') return route.fulfill(json({
        items: conversation, version: requestRecord.version, status: requestRecord.status, copilot_enabled: true,
      }));
      assert.equal(body.action, 'REPLY');
      assert.equal(body.expected_version, requestRecord.version);
      const message = { id: randomUUID(), created_at: new Date().toISOString(), message: body.reason };
      conversation.push(message);
      requestRecord.version += 1;
      return route.fulfill(json(message));
    }
    if (url.pathname.endsWith(`/service-requests/${requestId}/cskh-copilot`) && req.method() === 'POST') {
      assert.equal(role, 'cskh');
      assert.deepEqual(body, { expected_version: requestRecord.version });
      copilotCalls += 1;
      if (departmentMode) return route.fulfill(json({ request_version: requestRecord.version,
        summary: ['Vệ sinh đã gửi kết quả.'], draft_reply: 'Ban quản lý đã kiểm tra và xác nhận sảnh đã được dọn sạch.',
        sources: [{ kind: 'request', title: requestRecord.code, source_id: requestId, version: requestRecord.version,
          excerpt: requestRecord.routing_result_summary }] }));
      if (copilotCalls === 1) return route.fulfill(json({ error: {
        code: 'ERR-COPILOT-UNAVAILABLE',
        message: 'Chưa tạo được bản nháp. Bạn vẫn có thể viết phản hồi trực tiếp.',
      } }, 503));
      return route.fulfill(json({
        request_version: requestRecord.version, summary: ['Cư dân báo đèn hành lang không sáng.'],
        draft_reply: generatedReply, sources: [{ kind: 'request', title: `Phản ánh ${requestRecord.code}`,
          source_id: requestId, version: requestRecord.version, excerpt: requestRecord.description }],
      }));
    }
    if (url.pathname.endsWith(`/service-requests/${requestId}/triage`) && req.method() === 'POST') {
      requestRecord.status = 'TRIAGED'; requestRecord.priority = body.priority; requestRecord.owner_account_id = body.owner_account_id; requestRecord.version += 1;
      if (body.category_id) requestRecord.category_id = body.category_id;
      if (departmentMode) Object.assign(requestRecord, { routing_department: body.routing_department, routing_status: 'ROUTED',
        routing_assignee_id: body.routing_assignee_id, copilot_enabled: true });
      return route.fulfill(json(requestRecord));
    }
    if (departmentMode && url.pathname.endsWith(`/service-requests/${requestId}/department-action`)) {
      assert.equal(body.expected_version, requestRecord.version);
      if (body.action === 'REQUEST_REWORK') {
        assert.equal(role, 'cskh');
        Object.assign(requestRecord, { status: 'IN_PROGRESS', routing_status: 'REWORK',
          routing_started_at: null, routing_result_summary: null, version: requestRecord.version + 1 });
        for (const image of cleaningImages) image.current_round = false;
        return route.fulfill(json(requestRecord));
      }
      assert.equal(role, 'cleaning');
      const resolved = body.action === 'RESOLVE';
      Object.assign(requestRecord, { status: resolved ? 'RESOLVED' : 'IN_PROGRESS',
        routing_status: resolved ? 'RESOLVED' : 'IN_PROGRESS', routing_result_summary: body.result_summary,
        routing_started_at: resolved ? requestRecord.routing_started_at : new Date().toISOString(),
        version: requestRecord.version + 1 });
      return route.fulfill(json(requestRecord));
    }
    if (departmentMode && url.pathname.endsWith(`/service-requests/${requestId}/cleaning-evidence`)) {
      const worker = role === 'cleaning';
      if (req.method() === 'GET' && pendingCleaningImageList) {
        const pending = pendingCleaningImageList;
        pendingCleaningImageList = undefined;
        await pending;
        return route.abort('aborted').catch(() => {});
      }
      if (req.method() === 'GET' && failNextCleaningImageList) {
        failNextCleaningImageList = false;
        return route.fulfill(json({ detail: { message: 'Tạm thời không tải được ảnh.' } }, 503));
      }
      if (req.method() === 'GET') return route.fulfill(json({ items: worker ? cleaningImages.filter(image => image.current_round) : cleaningImages,
        can_upload: worker && requestRecord.routing_status === 'IN_PROGRESS', can_check: true,
        can_publish: role === 'cskh' && requestRecord.routing_status === 'RESOLVED' }));
      assert.ok(worker && req.headers()['idempotency-key']);
      assert.equal(url.searchParams.get('expected_version'), String(requestRecord.version));
      const image = { id: randomUUID(), original_name: decodeURIComponent(req.headers()['x-file-name']),
        mime_type: 'image/png', size_bytes: png.length, round_started_at: requestRecord.routing_started_at, current_round: true };
      cleaningImages.push(image);
      requestRecord.has_cleaning_evidence = true;
      return route.fulfill(json(image, 201));
    }
    if (departmentMode && url.pathname.includes(`/service-requests/${requestId}/cleaning-evidence/`)) {
      if (url.pathname.endsWith('/quality')) {
        assert.equal(body.expected_version, requestRecord.version);
        return route.fulfill(json({ issues: ['TOO_DARK'], compared_photo_id: null }));
      }
      return route.fulfill({ status: 200, contentType: 'image/png', body: png });
    }
    if (url.pathname.endsWith(`/service-requests/${requestId}/duplicate-suggestions`)) {
      assert.equal(role, 'cskh');
      return route.fulfill(json({ request_version: requestRecord.version, items: duplicateCandidates }));
    }
    if (url.pathname.endsWith(`/service-requests/${requestId}/duplicate-link`) && req.method() === 'PUT') {
      assert.equal(role, 'cskh');
      assert.equal(body.expected_version, requestRecord.version);
      if (body.linked_request_id !== null) {
        assert.equal(body.linked_request_id, duplicateCandidate.id);
        assert.equal(body.expected_linked_version, duplicateCandidate.version);
        assert.equal(body.reason, 'Đã đối chiếu hiện trường.');
      } else {
        assert.equal(body.expected_linked_version, undefined);
        assert.equal(body.reason, 'Kỹ thuật xác nhận hai sự cố riêng.');
      }
      duplicateWrites += 1;
      requestRecord.linked_request_id = body.linked_request_id;
      requestRecord.link_type = body.linked_request_id ? 'DUPLICATE' : null;
      requestRecord.linked_request_code = body.linked_request_id ? duplicateCandidate.code : null;
      requestRecord.linked_request_status = body.linked_request_id ? duplicateCandidate.status : null;
      requestRecord.linked_request_version = body.linked_request_id ? duplicateCandidate.version : null;
      requestRecord.link_reason = body.linked_request_id ? body.reason : null;
      requestRecord.version += 1;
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
      if (body.expected_linked_version != null) {
        duplicateCloseWrites += 1;
        failNextRequestReload = true;
      }
      return route.fulfill(json(requestRecord));
    }
    if (url.pathname.endsWith(`/service-requests/${requestId}`)) {
      if (failNextRequestReload) {
        failNextRequestReload = false;
        return route.fulfill(json({ error: { code: 'ERR-TEST-DETAIL', message: 'Tạm thời không lấy được hồ sơ.' } }, 503));
      }
      return route.fulfill(json(requestRecord));
    }
    if (url.pathname.endsWith(`/work-orders/${workOrders[0]?.id}/assignees`)) {
      assert.equal(role, 'technical_lead');
      assert.equal(url.searchParams.get('include_eligibility'), 'true');
      eligibilityVersions.push(workOrders[0].version);
      return route.fulfill(json([
        { id: techId, full_name: 'Kỹ thuật viên A', role: 'technician', eligible: technicianOnShift,
          ...(technicianOnShift ? { shift_ends_at: '2030-01-01T17:00:00+07:00',
            ...(workOrders[0].assignment_pending ? {} : {
              recommendation: { rank: expireShiftOnAssign ? 2 : 1, active_orders: 1, pending_offers: 1, score: 68 },
            }) }
            : { reason: 'Chưa có ca đã duyệt phù hợp với thời điểm phân công.' }) },
        { id: 'unavailable', full_name: 'Kỹ thuật viên B', role: 'technician', eligible: false,
          reason: skillRequirement.code ? 'Thiếu chuyên môn theo phiếu: Điện (ELECTRIC).'
            : 'Chưa có ca đã duyệt phù hợp với thời điểm phân công.' },
        ...(expireShiftOnAssign ? [{
          id: alternateTechId, full_name: 'Kỹ thuật viên C', role: 'technician', eligible: true,
          shift_ends_at: '2030-01-01T16:00:00+07:00', recommendation: { rank: 1, active_orders: 0, pending_offers: 0 },
          dispatch_preview: 'mock-dispatch-preview',
        }] : []),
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
      assignCalls += 1;
      assert.equal(body.assignee_id, techId);
      if (expireShiftOnAssign) assert.equal(body.dispatch_preview, 'mock-dispatch-preview');
      assignmentVersions.push(body.expected_version);
      assert.equal(body.expected_skill_rule_version, skillRequirement.version);
      if (conflictOnAssign) {
        conflictOnAssign = false;
        workOrders[0].version += 1;
        failNextOrderReload = true;
        return route.fulfill(json({ error: {
          code: 'ERR-CONFLICT', message: 'Dữ liệu đã được cập nhật. Hãy tải lại rồi thử lại.',
        } }, 409));
      }
      assert.equal(body.expected_version, workOrders[0].version);
      if (skillConflictOnAssign) {
        skillConflictOnAssign = false;
        skillRequirement = { version: 1, code: 'ELECTRIC', name: 'Điện' };
        return route.fulfill(json({ error: {
          code: 'ERR-CONFLICT', message: 'Dữ liệu đã được cập nhật. Hãy tải lại rồi thử lại.',
        } }, 409));
      }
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
        description: workOrders[0].description, shift_ends_at: '2030-01-01T17:00:00+07:00',
        assignment_skill_requirement: skillRequirement }));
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
    if (departmentMode) {
      const cskh = await openAs(browser, 'cskh');
      const triage = cskh.page.getByRole('dialog');
      await triage.getByRole('button', { name: 'Gợi ý xử lý', exact: true }).click();
      await triage.getByRole('button', { name: 'Chọn bộ phận đề xuất' }).click();
      check('Applying the suggested department changes the draft and hides technical checklist actions',
        await triage.locator('select[name="routing_department"]').inputValue() === 'CLEANING'
        && requestRecord.version === 1 && !await triage.getByRole('button', { name: 'Dùng các bước kiểm tra đề xuất' }).count());
      await triage.getByLabel('Nhân sự bộ phận (không bắt buộc)').selectOption(identities.cleaning);
      await triage.getByRole('button', { name: 'Lưu phân loại', exact: true }).click();
      await triage.getByRole('heading', { name: 'Theo dõi xử lý — Bộ phận Vệ sinh' }).waitFor();
      check('CSKH confirms the department and assigned worker explicitly', requestRecord.routing_department === 'CLEANING'
        && requestRecord.routing_assignee_id === identities.cleaning && workOrders.length === 0);
      await cskh.context.close();

      const cleaner = await openAs(browser, 'cleaning', false);
      await cleaner.page.getByRole('region', { name: 'Việc nên làm trước', exact: true })
        .getByRole('button', { name: 'Mở công việc' }).click();
      const work = cleaner.page.getByRole('dialog');
      await work.getByRole('button', { name: 'Bắt đầu xử lý' }).click();
      const uploadImage = async (dialog, name) => {
        await dialog.locator('details.cleaning-evidence summary').click();
        await dialog.getByLabel('Chọn ảnh bằng chứng (tùy chọn)').setInputFiles({ name, mimeType: 'image/png', buffer: png });
        await dialog.getByRole('button', { name: 'Tải ảnh lên', exact: true }).click();
        await dialog.getByText('Đã lưu ảnh bằng chứng.', { exact: true }).waitFor();
      };
      await uploadImage(work, 'anh-luot-dau.png');
      await work.getByRole('button', { name: 'Kiểm tra chất lượng ảnh' }).click();
      await work.getByText(/Ảnh có thể quá tối/).waitFor();
      check('The worker uploads evidence and receives advisory photo warnings');
      await work.getByLabel('Kết quả xử lý của bộ phận').fill('Đã dọn sạch sảnh.');
      await work.getByRole('button', { name: 'Gửi kết quả hoàn tất' }).click();
      await work.getByText('Đã gửi kết quả hoàn tất cho CSKH kiểm tra.', { exact: true }).waitFor();
      check('The recommendation opens the routed request and its normal department actions', requestRecord.status === 'RESOLVED');
      await cleaner.context.close();

      const reviewer = await openAs(browser, 'cskh');
      const close = reviewer.page.locator('.workflow-close-request');
      await close.getByRole('button', { name: 'Tạo bản nháp phản hồi' }).click();
      await close.getByRole('button', { name: 'Chèn vào kết quả gửi cư dân' }).click();
      check('The department result can be drafted into the publication field without closing or sending',
        (await close.getByRole('textbox').inputValue()).includes('sảnh đã được dọn sạch')
        && requestRecord.status === 'RESOLVED' && !publishedResult && !conversation.length);
      const reviewDialog = reviewer.page.getByRole('dialog');
      await reviewDialog.locator('details.cleaning-evidence summary').click();
      await reviewDialog.getByRole('button', { name: 'Xem ảnh', exact: true }).click();
      await reviewDialog.getByRole('img', { name: 'Ảnh xử lý phản ánh Vệ sinh' }).waitFor();
      await reviewDialog.getByRole('button', { name: 'Yêu cầu bộ phận xử lý lại', exact: true }).click();
      await reviewDialog.getByLabel('Nội dung cần bộ phận xử lý lại').fill('Vui lòng xử lý thêm khu vực gần cửa.');
      await reviewDialog.getByRole('button', { name: 'Gửi yêu cầu xử lý lại' }).click();
      await reviewDialog.getByText(/Lượt trước, bắt đầu lúc/).waitFor();
      check('Customer service can review a photo and retain it in history after requesting rework', !publishedResult);
      await reviewer.context.close();

      const repeatWorker = await openAs(browser, 'cleaning', false);
      await repeatWorker.page.getByRole('navigation', { name: 'Điều hướng chính' })
        .getByRole('button', { name: 'Vệ sinh môi trường', exact: true }).click();
      const repeat = repeatWorker.page.locator('.dept-routed-card').filter({ hasText: requestRecord.code });
      await repeat.getByRole('button', { name: 'Tiếp nhận & bắt đầu', exact: true }).click();
      await uploadImage(repeat, 'anh-luot-moi.png');
      await repeat.getByRole('textbox', { name: /Kết quả xử lý/ }).fill('Đã dọn thêm khu vực gần cửa.');
      await repeat.getByRole('button', { name: 'Gửi kết quả cho CSKH', exact: true }).click();
      await repeat.getByText(/Đã gửi kết quả.*Chờ CSKH đóng/).waitFor();
      check('The cleaning workspace can attach the new round photo and submit the result', cleaningImages.length === 2);
      await repeatWorker.context.close();

      const finalReviewer = await openAs(browser, 'cskh');
      const publication = finalReviewer.page.locator('.workflow-close-request');
      await publication.getByText('Chọn ảnh chia sẻ với cư dân').click();
      const photo = publication.getByLabel('Ảnh kết quả', { exact: true });
      await photo.locator(`option[value="${cleaningImages[1].id}"]`).waitFor({ state: 'attached' });
      check('The publication picker defaults to no photo and excludes prior rounds',
        !await photo.inputValue() && !await photo.locator(`option[value="${cleaningImages[0].id}"]`).count());
      await photo.selectOption(cleaningImages[1].id);
      await publication.getByRole('img', { name: 'Ảnh đã chọn để gửi cư dân' }).waitFor();
      const photoDisclosure = publication.getByText('Chọn ảnh chia sẻ với cư dân');
      await photoDisclosure.click();
      await publication.getByText('Ảnh anh-luot-moi.png sẽ được gửi cùng kết quả.', { exact: true }).waitFor();
      failNextCleaningImageList = true;
      await photoDisclosure.click();
      await publication.getByRole('alert').waitFor();
      check('A failed refresh clears the previously selected publication photo',
        !await publication.getByText('Ảnh anh-luot-moi.png sẽ được gửi cùng kết quả.', { exact: true }).count());
      let releaseImageList;
      pendingCleaningImageList = new Promise(resolve => { releaseImageList = resolve; });
      await photoDisclosure.click();
      try {
        await Promise.all([
          finalReviewer.page.waitForRequest(req => req.method() === 'GET' && req.url().endsWith('/cleaning-evidence')),
          photoDisclosure.click(),
        ]);
        await publication.getByText('Đang tải ảnh…', { exact: true }).waitFor();
        await photoDisclosure.click();
        await publication.getByRole('button', { name: 'Đóng yêu cầu', exact: true })
          .and(publication.locator('button:enabled')).waitFor();
        check('Closing the picker during loading keeps photo-free closure available');
      } finally {
        releaseImageList();
      }
      await photoDisclosure.click();
      await photo.locator(`option[value="${cleaningImages[1].id}"]`).waitFor({ state: 'attached' });
      assert.equal(await photo.inputValue(), '');
      await photo.selectOption(cleaningImages[1].id);
      await publication.getByRole('button', { name: 'Đóng yêu cầu', exact: true }).click();
      await finalReviewer.page.getByRole('dialog').getByText('Đã đóng yêu cầu.', { exact: true }).waitFor();
      check('Only the explicitly selected current picture is submitted with closure', publishedResult.resident_photo_id === cleaningImages[1].id);
      check('Department workflow has no browser errors', !errors.length);
      console.log(`DEPARTMENT AI UX: ${checks.length} checks passed.`);
      return;
    }
    const admin = await openAs(browser, 'admin', false);
    await admin.page.getByRole('navigation', { name: 'Điều hướng chính' })
      .getByRole('button', { name: 'Dịch vụ cư dân', exact: true }).click();
    await admin.page.getByRole('navigation', { name: 'Phân hệ dịch vụ cư dân' })
      .getByRole('button', { name: 'Vận hành và nguồn lực', exact: true }).click();
    const skillSettingsPanel = admin.page.locator('details').filter({ has: admin.page
      .getByText('Chuyên môn cho phiếu kỹ thuật', { exact: true }) });
    await skillSettingsPanel.locator('summary').click();
    await skillSettingsPanel.getByText('Chọn một tòa nhà để cấu hình chuyên môn.', { exact: true }).waitFor();
    await admin.page.getByLabel('Tòa nhà', { exact: true }).selectOption(buildingId);
    if (!await skillSettingsPanel.evaluate(panel => panel.open)) await skillSettingsPanel.locator('summary').click();
    await skillSettingsPanel.getByLabel('Loại yêu cầu', { exact: true }).selectOption(categoryId);
    await skillSettingsPanel.getByLabel('Chuyên môn bắt buộc', { exact: true }).selectOption('ELECTRIC');
    const categoryForm = skillSettingsPanel.locator('form').filter({ has: admin.page
      .getByLabel('Chuyên môn bắt buộc', { exact: true }) });
    await categoryForm.getByLabel('Lý do thay đổi', { exact: true }).fill('Quy định công việc điện');
    await categoryForm.getByRole('button', { name: 'Lưu thay đổi', exact: true }).click();
    await skillSettingsPanel.getByText('Đã ghi nhận thao tác.', { exact: true }).waitFor();
    await skillSettingsPanel.getByLabel('Chuyên môn bắt buộc', { exact: true }).waitFor();
    check('Admin can set a building category requirement from the approved catalog',
      skillSettings.categories[0].requirement.version === 1
      && await skillSettingsPanel.getByLabel('Chuyên môn bắt buộc', { exact: true }).inputValue() === 'ELECTRIC');
    await skillSettingsPanel.getByLabel('Kỹ năng trong hồ sơ', { exact: true })
      .selectOption(`${skillSettings.staff_skill_review[0].profile_id}:Điện dân dụng`);
    await skillSettingsPanel.getByLabel('Mã kỹ năng đã xác nhận', { exact: true }).selectOption('ELECTRIC');
    const staffForm = skillSettingsPanel.locator('form').filter({ has: admin.page
      .getByLabel('Mã kỹ năng đã xác nhận', { exact: true }) });
    await staffForm.getByLabel('Lý do thay đổi', { exact: true }).fill('Đã kiểm tra hồ sơ');
    await staffForm.getByRole('button', { name: 'Lưu thay đổi', exact: true }).click();
    await skillSettingsPanel.getByText('Số kỹ năng cần đối chiếu: 0', { exact: true }).waitFor();
    check('Admin explicitly reviews a legacy skill against a catalog code',
      skillSettings.staff_skill_review[0].mapped_code === 'ELECTRIC');
    await skillSettingsPanel.getByLabel('Loại thiết bị', { exact: true }).selectOption('PUMP');
    const assetRuleForm = skillSettingsPanel.locator('form').filter({ has: admin.page
      .getByLabel('Chuyên môn bắt buộc cho thiết bị', { exact: true }) });
    await assetRuleForm.getByLabel('Chuyên môn bắt buộc cho thiết bị', { exact: true }).selectOption('ELECTRIC');
    await assetRuleForm.getByLabel('Lý do thay đổi', { exact: true }).fill('Quy định bảo trì bơm');
    await assetRuleForm.getByRole('button', { name: 'Lưu thay đổi', exact: true }).click();
    await skillSettingsPanel.getByText('Đã ghi nhận thao tác.', { exact: true }).waitFor();
    await skillSettingsPanel.getByLabel('Thiết bị cần phân loại', { exact: true }).selectOption(skillSettings.assets[0].id);
    const assetForm = skillSettingsPanel.locator('form').filter({ has: admin.page
      .getByLabel('Loại thiết bị đã xác nhận', { exact: true }) });
    await assetForm.getByLabel('Loại thiết bị đã xác nhận', { exact: true }).selectOption('PUMP');
    await assetForm.getByLabel('Lý do thay đổi', { exact: true }).fill('Đã xác minh loại thiết bị');
    await assetForm.getByRole('button', { name: 'Lưu thay đổi', exact: true }).click();
    await skillSettingsPanel.getByText('Đã ghi nhận thao tác.', { exact: true }).waitFor();
    check('Admin can classify an asset and configure the qualification for its type',
      skillSettings.assets[0].asset_type_code === 'PUMP' && skillSettings.asset_types[0].requirement.code === 'ELECTRIC');
    await admin.context.close();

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
    await cskh.page.getByText('Ảnh 1 · Đèn ở hành lang không phát sáng.', { exact: true }).waitFor();
    await cskh.page.getByText('Vật tư cần kiểm tra', { exact: true }).waitFor();
    await cskh.page.getByRole('button', { name: 'Chọn loại sự cố đề xuất' }).click();
    await cskh.page.getByRole('button', { name: 'Dùng các bước kiểm tra đề xuất' }).click();
    await cskh.page.getByText('Loại sự cố đã chọn · Chiếu sáng khu vực chung', { exact: true }).waitFor();
    check('Image suggestions update only the draft before staff saves',
      requestRecord.category_id === categoryId && requestRecord.version === 1 && workOrders.length === 0);
    await cskh.page.getByRole('button', { name: 'Dùng mức ưu tiên đề xuất' }).click();
    await cskh.page.getByLabel('Người phụ trách').selectOption(leadId);
    check('Applying a suggestion fills the form and waits for explicit save', await priority.inputValue() === 'MEDIUM' && requestRecord.priority === 'HIGH');
    await saveTriage.click();
    await cskh.page.getByText('Đã lưu phân loại yêu cầu.', { exact: true }).waitFor();
    check('CSKH triage persists owner and priority from the server response', requestRecord.status === 'TRIAGED' && requestRecord.owner_account_id === leadId && requestRecord.priority === 'MEDIUM');
    check('An explicit save applies the suggested category while keeping inspection steps in the draft',
      requestRecord.category_id === visionCategoryId
      && (await cskh.page.getByLabel('Danh sách kiểm tra').inputValue()).startsWith('Quan sát đèn trần hành lang'));
    const dialog = cskh.page.getByRole('dialog');
    await dialog.getByText('Trao đổi với cư dân', { exact: true }).click();
    const createDraft = dialog.getByRole('button', { name: 'Tạo bản nháp phản hồi' });
    const editor = dialog.getByLabel('Nội dung trao đổi');
    await createDraft.click();
    await dialog.getByText('Chưa tạo được bản nháp. Bạn vẫn có thể viết phản hồi trực tiếp.').waitFor();
    check('Copilot failure leaves the manual reply editor available', await editor.isEditable());
    await editor.fill('Nội dung nhân viên đang viết.');
    await createDraft.click();
    await dialog.getByText(generatedReply, { exact: true }).waitFor();
    const insert = dialog.getByRole('button', { name: 'Chèn vào ô trả lời' });
    check('A generated draft cannot overwrite an existing manual reply',
      await insert.isDisabled() && await editor.inputValue() === 'Nội dung nhân viên đang viết.');
    await dialog.getByText('Nguồn tham chiếu', { exact: true }).click();
    await dialog.getByText(`Phản ánh ${requestRecord.code}`, { exact: true }).waitFor();
    await editor.clear();
    await insert.click();
    check('Inserting a Copilot draft does not send a resident message',
      await editor.inputValue() === generatedReply && conversation.length === 0);
    const approvedReply = `${generatedReply} Cảm ơn anh/chị.`;
    await editor.fill(approvedReply);
    await dialog.getByRole('button', { name: 'Gửi trao đổi', exact: true }).click();
    await dialog.getByText(approvedReply, { exact: true }).waitFor();
    check('Only an explicit send publishes the edited resident reply',
      conversation.length === 1 && conversation[0].message === approvedReply);
    check('Order form prefills the request and suggests the category checklist',
      await cskh.page.getByLabel('Tiêu đề').inputValue() === requestRecord.title
      && await cskh.page.getByLabel('Mô tả').inputValue() === requestRecord.description
      && /Ghi nhận kết quả xử lý kỹ thuật/.test(await cskh.page.getByLabel('Danh sách kiểm tra').inputValue()));
    const duplicates = cskh.page.getByRole('region', { name: 'Phản ánh có thể trùng' });
    await duplicates.getByText('Cùng vị trí được phản ánh', { exact: false }).first().waitFor();
    const rankedDuplicateTitles = await duplicates.getByRole('listitem').locator('strong').allTextContents();
    check('All five duplicate suggestions appear in server rank order',
      rankedDuplicateTitles.length === 5
      && rankedDuplicateTitles.every((text, index) => text.startsWith(duplicateCandidates[index].code)));
    await duplicates.getByRole('button', { name: 'Chọn phản ánh SR-RELATED-01' }).click();
    check('Selecting a possible duplicate waits for explicit staff confirmation',
      duplicateWrites === 0 && await createOrder.isVisible());
    await duplicates.getByLabel('Lý do liên kết').fill('Đã đối chiếu hiện trường.');
    await duplicates.getByRole('button', { name: 'Xác nhận liên kết trùng' }).click();
    await duplicates.getByText('Phản ánh gốc SR-RELATED-01', { exact: true }).waitFor();
    check('A confirmed duplicate keeps its status and hides duplicate work order creation',
      duplicateWrites === 1 && requestRecord.status === 'TRIAGED' && await createOrder.count() === 0);
    check('A duplicate with an open main report cannot be closed',
      await duplicates.getByText('Trạng thái phản ánh gốc · Đang xử lý', { exact: true }).isVisible()
      && await duplicates.getByRole('button', { name: 'Xác nhận đóng phản ánh trùng' }).count() === 0);
    await duplicates.getByRole('button', { name: 'Gỡ liên kết', exact: true }).click();
    await duplicates.getByLabel('Lý do gỡ liên kết').fill('Kỹ thuật xác nhận hai sự cố riêng.');
    await duplicates.getByRole('button', { name: 'Xác nhận gỡ liên kết' }).click();
    await createOrder.waitFor();
    check('Explicit unlink restores the work order form', duplicateWrites === 2 && requestRecord.linked_request_id === null);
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
    const assign = lead.page.getByRole('button', { name: 'Phân công', exact: true });
    check('Legacy work orders without a rule still allow assignment', await lead.page
      .getByText('Chưa cấu hình chuyên môn', { exact: true }).isVisible());
    check('Lead can choose only eligible technicians and no suggested person is selected by default',
      await choice.inputValue() === '' && await choice.locator('option[value="unavailable"]').count() === 0
      && await assign.isDisabled());
    const recommendations = lead.page.locator('.workflow-assignment-recommendations');
    check('Recommendations follow server rank and show current work, pending offers and shift end',
      await recommendations.locator('strong').allTextContents().then(names => names.join(',') === 'Kỹ thuật viên C,Kỹ thuật viên A')
      && await recommendations.getByText(/Đang phụ trách 1 lệnh · 1 lệnh chờ nhận · Ca làm việc đến/).isVisible()
      && await recommendations.getByText('Điểm phù hợp 68/100', { exact: true }).isVisible());
    const chooseRecommended = recommendations.getByRole('button', { name: 'Chọn Kỹ thuật viên A để phân công' });
    await chooseRecommended.click();
    check('Choosing a recommendation only fills and focuses the existing assignee picker',
      await choice.inputValue() === techId && await choice.evaluate(node => document.activeElement === node) && assignCalls === 0);
    const originalVersion = workOrders[0].version;
    await assign.click();
    const retryWorkOrder = lead.page.getByRole('button', { name: 'Thử tải lại phiếu', exact: true });
    await retryWorkOrder.waitFor();
    check('A conflict with a failed reload leaves assignment blocked until the work order can be refreshed',
      await assign.count() === 0 && assignCalls === 1 && assignmentVersions[0] === originalVersion);
    await retryWorkOrder.click();
    await lead.page.getByText('Phiếu đã được tải lại. Vui lòng kiểm tra trạng thái mới.', { exact: true }).waitFor();
    await choice.waitFor();
    check('Conflict recovery reads the new work order and refreshes recommendations without retrying assignment',
      await lead.page.locator('.workflow-order-version').textContent() === `v${originalVersion + 1}`
      && eligibilityVersions.at(-1) === originalVersion + 1
      && await choice.inputValue() === '' && await assign.isDisabled() && assignCalls === 1);
    await chooseRecommended.click();
    await assign.click();
    await lead.page.getByText('Chuyên môn bắt buộc: Điện (ELECTRIC)', { exact: true }).waitFor();
    await choice.waitFor();
    check('A changed skill rule requires a fresh choice even when the order version stays the same',
      workOrders[0].version === originalVersion + 1 && assignCalls === 2
      && await choice.inputValue() === '' && await assign.isDisabled());
    await chooseRecommended.click();
    await lead.page.getByText('Chưa thể nhận việc (1)', { exact: true }).click();
    await lead.page.getByText('Thiếu chuyên môn theo phiếu: Điện (ELECTRIC).', { exact: true }).waitFor();
    check('Lead sees the missing qualification and cannot choose that technician');
    await assign.click();
    await lead.page.getByText('Chưa có kỹ thuật viên đủ điều kiện lúc này.', { exact: true }).waitFor();
    check('A shift change refreshes the list and prevents a stale assignment',
      await assign.count() === 0 && await recommendations.count() === 0
      && assignmentVersions[2] === originalVersion + 1 && !workOrders[0].assignment_pending);
    technicianOnShift = true;
    await lead.page.getByRole('button', { name: 'Cập nhật danh sách', exact: true }).click();
    await choice.waitFor();
    check('The sole eligible technician is preselected after refreshing', await choice.inputValue() === techId);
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
    check('An offer shows the qualification saved at assignment', await offerDialog
      .getByText('Chuyên môn bắt buộc: Điện (ELECTRIC)', { exact: true }).isVisible());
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
    await cskhAccept.context.close();

    for (const [role, title, route] of [
      ['technician', 'Đèn hành lang', null],
      ['cleaning', 'Sảnh vệ sinh', `cleaning/${cleaningTaskId}`],
      ['security', 'Sảnh tuần tra', `security/${securityShiftId}:${patrolId}`],
    ]) {
      const staff = await openAs(browser, role, false);
      const recommended = staff.page.getByRole('region', { name: role === 'technician'
        ? 'Việc nên làm trước trong ca' : 'Việc nên làm trước', exact: true });
      await recommended.getByText(title, { exact: true }).waitFor();
      await recommended.getByText('Sắp đến hạn', { exact: true }).waitFor();
      await recommended.getByRole('button', { name: 'Mở công việc', exact: true }).click();
      if (route) await staff.page.waitForURL(`**/#/${route}`);
      else await staff.page.getByRole('dialog', { name: 'Chi tiết phiếu kỹ thuật' }).getByText('WO-GF02-001', { exact: false }).first().waitFor();
      check(`Current-shift recommendations show a reason and open the correct work for ${role}`);
      await staff.context.close();
    }
    Object.assign(requestRecord, { status: 'TRIAGED', linked_request_id: duplicateCandidate.id, link_type: 'DUPLICATE',
      linked_request_code: duplicateCandidate.code, linked_request_status: 'CLOSED',
      linked_request_version: duplicateCandidate.version + 1, linked_request_result: 'Đã liên hệ người gửi phản ánh gốc.' });
    workOrders = [];
    publishedResult = null;
    const cskhDuplicate = await openAs(browser, 'cskh');
    const duplicateResult = cskhDuplicate.page.getByLabel('Kết quả gửi cư dân của phản ánh trùng');
    const closeDuplicate = cskhDuplicate.page.getByRole('button', { name: 'Xác nhận đóng phản ánh trùng' });
    await cskhDuplicate.page.getByText(requestRecord.linked_request_result, { exact: true }).waitFor();
    check('Staff reviews the original result and writes a separate result before confirming',
      await duplicateResult.inputValue() === '' && await closeDuplicate.isDisabled() && !publishedResult);
    await duplicateResult.fill('Đèn hành lang đã hoạt động trở lại.');
    await closeDuplicate.click();
    const refreshNotice = cskhDuplicate.page.getByRole('alert').filter({ hasText: 'Chưa tải lại được chi tiết hồ sơ.' });
    await refreshNotice.getByText('Đã đóng phản ánh trùng.', { exact: true }).waitFor();
    check('Duplicate closure sends the displayed main report version and only the staff-written result',
      requestRecord.status === 'CLOSED' && publishedResult.expected_linked_version === requestRecord.linked_request_version
      && publishedResult.resident_result === 'Đèn hành lang đã hoạt động trở lại.' && !publishedResult.resident_photo_id);
    check('A failed refresh after close leaves one status message and removes the stale close action',
      await closeDuplicate.count() === 0
      && await cskhDuplicate.page.getByText('Đã đóng phản ánh trùng.', { exact: true }).count() === 1
      && await cskhDuplicate.page.getByText('Không hoàn tất được thao tác.', { exact: true }).count() === 0);
    const refreshed = cskhDuplicate.page.waitForResponse(response => response.request().method() === 'GET'
      && new URL(response.url()).pathname.endsWith(`/service-requests/${requestId}`) && response.ok());
    await refreshNotice.getByRole('button', { name: 'Tải lại', exact: true }).click();
    await refreshed;
    await refreshNotice.waitFor({ state: 'hidden' });
    await cskhDuplicate.page.getByText('Đã đóng', { exact: true }).first().waitFor();
    check('Retry refreshes the closed report without submitting close again',
      duplicateCloseWrites === 1 && await closeDuplicate.count() === 0);
    await cskhDuplicate.context.close();
    check('no runtime browser errors', errors.length === 0);
    console.log(`WORK ORDER UX: ${checks.length} checks passed.`);
  } finally {
    await Promise.all(contexts.map(context => context.close().catch(() => {})));
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
