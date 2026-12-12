const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { randomUUID } = require('node:crypto');

const output = path.resolve(__dirname, '../artifacts/resident-ux');
fs.mkdirSync(output, { recursive: true });

const siteId = randomUUID();
const tenantId = randomUUID();
const unitId = randomUUID();
const secondUnitId = randomUUID();
const buildingId = randomUUID();
const categoryId = randomUUID();
const residentAccountId = randomUUID();
const residentPersonId = randomUUID();
const notificationId = randomUUID();
const notificationCorrelation = randomUUID();
const token = randomUUID();
const requests = [];
let serviceRequests = [];
let failNextCreate = true;
let failBillingPaymentsOnce = true;
let notificationRead = false;
let failContentOnce = true;
let followup;
let followupQuestion;
let followupNotice;
const recheckPhotoId = randomUUID();
const resultPhotoId = randomUUID();
const resultPhoto = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aPwoAAAAASUVORK5CYII=', 'base64');
const relativeTime = hours => new Date(Date.now() + hours * 3600_000).toISOString();
const publication = (kind, title, body, values = {}) => ({
  id: randomUUID(), kind, title, body, status: 'PUBLISHED', publish_at: relativeTime(-3), ...values,
});
const publications = [
  publication('NOTICE', 'Lịch thu gom rác cồng kềnh', 'Đăng ký với lễ tân trước chiều thứ Sáu.', {
    image_mime_type: 'image/png', image_alt: 'Sơ đồ vị trí thu gom tại tòa W1',
  }),
  publication('EVENT', 'Cuối tuần xanh tại sân trung tâm', 'Cư dân có thể tham gia đổi giấy và chai nhựa lấy cây giống.', { starts_at: relativeTime(26) }),
  publication('MAINTENANCE', 'Vệ sinh bể nước ngày mai', 'Thời gian thực hiện dự kiến trong hai giờ.', { starts_at: relativeTime(24), ends_at: relativeTime(26) }),
  publication('OUTAGE', 'Tạm ngưng cấp nước tòa W1', 'Vui lòng chuẩn bị nước sinh hoạt trong thời gian xử lý sự cố.', { starts_at: relativeTime(-1), ends_at: relativeTime(2) }),
  publication('MAINTENANCE', 'Bảo trì đã hoàn tất', 'Nội dung cũ', { ends_at: relativeTime(-1) }),
  publication('NOTICE', 'Bản tin đã thu hồi', 'Nội dung đã gỡ', { status: 'WITHDRAWN' }),
];

const requestView = body => ({
  id: randomUUID(), code: `SR-R6-${String(serviceRequests.length + 1).padStart(3, '0')}`,
  unit_id: body.unit_id, category_id: body.category_id, title: body.title, description: body.description,
  priority: body.priority, status: 'NEW', sla_deadline: '2026-10-01T04:00:00Z', sla_breached_at: null,
  resolved_at: null, closed_at: null, version: 1, created_at: '2026-09-30T01:00:00Z', updated_at: '2026-09-30T01:00:00Z',
});

(async () => {
  const browser = await chromium.launch({ headless: true, channel: 'msedge' });
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: 'vi-VN' });
  const page = await context.newPage();
  const checks = [];
  const errors = [];
  const check = (name, value = true) => { assert.ok(value, name); checks.push(name); console.log(`PASS ${name}`); };
  page.on('pageerror', error => errors.push(error.message));

  await context.route('**/api/v1/**', async route => {
    const request = route.request();
    const url = new URL(request.url());
    const body = request.postData() ? request.postDataJSON() : null;
    requests.push({ path: url.pathname, url: request.url(), method: request.method(), body, idempotencyKey: request.headers()['idempotency-key'] });
    const headers = { 'Content-Type': 'application/json', 'X-Correlation-ID': randomUUID() };
    const respond = (payload, status = 200) => route.fulfill({ status, headers, body: JSON.stringify(payload) });
    if (url.pathname.endsWith('/auth/login')) return respond({ access_token: token });
    if (url.pathname.endsWith('/auth/me')) return respond({
      account_id: residentAccountId, tenant_id: tenantId, username: 'resident_west', full_name: 'Nguyễn Văn An',
      roles: ['resident'], active_site_id: siteId, allowed_sites: [{ id: siteId, code: 'GC-WEST', name: 'GreenCity West' }],
      resident_person_id: residentPersonId, resident_unit_ids: [unitId],
    });
    if (url.pathname.endsWith('/portal/profile')) return respond({
      person: { id: residentPersonId, full_name: 'Nguyễn Văn An', phone_masked: '***', email_masked: '***' },
      selected_unit_id: url.searchParams.get('unit_id') || unitId,
      units: [{ id: unitId, unit_number: 'W1-0101', building_id: buildingId, building_name: 'Tòa W1', area_m2: 50, permissions: ['profile', 'requests', 'finance', 'parking', 'booking', 'documents'] },
        { id: secondUnitId, unit_number: 'W1-0202', building_id: buildingId, building_name: 'Tòa W1', area_m2: 60, permissions: ['requests', 'profile'] }],
      relationships: [{ relationship_type: 'owner' }], relationship_history: [],
    });
    if (url.pathname.endsWith('/portal/content')) {
      assert.equal(url.searchParams.get('unit_id'), unitId);
      if (failContentOnce) {
        failContentOnce = false;
        return respond({ error: { code: 'ERR-UNAVAILABLE', message: 'Nguồn bản tin tạm gián đoạn.' } }, 503);
      }
      return respond({ items: publications });
    }
    if (url.pathname.endsWith('/portal/content/' + publications[0].id + '/image')) {
      assert.equal(url.searchParams.get('unit_id'), unitId);
      assert.ok(request.headers().authorization);
      return route.fulfill({ status: 200, contentType: 'image/png', body: resultPhoto });
    }
    if (/\/portal\/requests\/[^/]+\/messages$/.test(url.pathname)) {
      if (!followup || !url.pathname.includes(followup.id)) return respond({ items: [] });
      if (request.method() === 'POST') {
        assert.equal(body.action, 'REPLY');
        assert.equal(body.expected_version, followup.version);
        followup = { ...followup, status: 'TRIAGED', version: followup.version + 1 };
        return respond({ id: randomUUID() });
      }
      return respond({ items: [followupQuestion], version: followup.version, status: followup.status, csat_score: null });
    }
    if (url.pathname.endsWith('/portal/finance/ar')) return respond({ items: [], cases: [], ledger: [], aging: {}, ledger_balance_vnd: 250000 });
    if (url.pathname.endsWith('/portal/payable-invoices')) return respond({ items: [] });
    if (url.pathname.endsWith('/portal/payment-reminders')) return respond({ items: [] });
    if (url.pathname.endsWith('/resident/service-request-options')) return respond({
      buildings: [{ id: buildingId, code: 'W1', name: 'Tòa W1' }],
      categories: [{ id: categoryId, code: 'TECHNICAL', name: 'Yêu cầu kỹ thuật', building_id: buildingId }],
      units: [{ id: unitId, unit_number: 'W1-0101', building_id: buildingId },
        { id: secondUnitId, unit_number: 'W1-0202', building_id: buildingId }],
    });
    if (url.pathname.endsWith('/resident/service-requests') && request.method() === 'GET') return respond({
      items: serviceRequests.filter(item => item.unit_id === url.searchParams.get('unit_id')),
      page: 1, page_size: 50, total: url.searchParams.get('unit_id') === secondUnitId ? 51 : serviceRequests.length,
    });
    const detailMatch = url.pathname.match(/\/resident\/service-requests\/([^/]+)$/);
    if (followup && detailMatch?.[1] === followup.id && request.method() === 'GET') return respond(followup);
    if (followup && url.pathname.endsWith(`/resident/service-requests/${followup.id}/recheck`) && request.method() === 'POST') {
      assert.equal(body.expected_version, followup.version);
      assert.equal(body.photo.mime_type, 'image/png');
      assert.deepEqual(Buffer.from(body.photo.content, 'base64'), resultPhoto);
      followup = { ...followup, version: followup.version + 1, resident_recheck: { id: randomUUID(),
        state: 'PENDING', message: body.reason, requested_at: '2026-09-30T04:20:00Z', photo_id: recheckPhotoId } };
      return respond({ id: followup.resident_recheck.id }, 201);
    }
    if (detailMatch && request.method() === 'GET') return respond(serviceRequests.find(item => item.id === detailMatch[1]) || { error: { code: 'ERR-SCOPE-NOTFOUND', message: 'Không tìm thấy' } }, serviceRequests.some(item => item.id === detailMatch[1]) ? 200 : 404);
    if (url.pathname.endsWith('/resident/service-requests') && request.method() === 'POST') {
      if (failNextCreate) { failNextCreate = false; return route.abort('connectionreset'); }
      const item = requestView(body); serviceRequests = [...serviceRequests, item]; return respond(item, 201);
    }
    if (url.pathname.endsWith('/timeline')) return respond({ items: serviceRequests.length ? [{ id: randomUUID(), event_type: 'ResidentServiceRequestCreated', action: 'create', before_status: null, after_status: 'NEW', before_priority: null, after_priority: 'HIGH', created_at: '2026-09-30T01:00:00Z' }] : [] });
    if (url.pathname.endsWith('/evidence')) return respond({ items: [] });
    const resultPhotoPath = `/api/v1/resident/service-requests/${followup?.id}/evidence/${resultPhotoId}`;
    if (url.pathname === `${resultPhotoPath}/signed-link`) return respond({ url: `${resultPhotoPath}/content?signed_token=synthetic-photo-token`, expires_at: '2026-12-01T00:00:00Z' });
    if (url.pathname === `${resultPhotoPath}/content`) return route.fulfill({ status: 200, contentType: 'image/png', body: resultPhoto });
    if (url.pathname.includes('/resident/billing/summary')) { return respond({ as_of: url.searchParams.get('as_of'), total_ar_balance_vnd: 250000, items: [{ unit_id: unitId, ar_balance_vnd: 250000 }] }); }
    if (url.pathname.includes('/resident/billing/invoices')) { return respond({ as_of: url.searchParams.get('as_of'), items: [{ id: randomUUID(), unit_id: unitId, invoice_number: 'INV-2026-09-0101', issued_on: '2026-09-30', due_on: '2026-10-10', total_vnd: 250000, items: [{ line_number: 1, description: 'Phí quản lý tháng', basis: 'UNIT_AREA_M2', basis_quantity: 50, unit_rate_vnd_snapshot: 5000, rounding_unit_vnd_snapshot: 1, amount_vnd: 250000 }] }] }); }
    if (url.pathname.includes('/resident/billing/payments')) {
      if (failBillingPaymentsOnce) {
        failBillingPaymentsOnce = false;
        return respond({ error: { code: 'ERR-UPSTREAM', message: 'Không đọc được biên lai tạm thời.' } }, 503);
      }
      return respond({ as_of: url.searchParams.get('as_of'), items: [
        { id: randomUUID(), unit_id: unitId, payment_source: 'CASH', receipt_number: 'BL-QUAY-01', amount_vnd: 50000,
          received_at: '2026-09-30T02:00:00Z', processing_status: 'RECEIVED' },
      ] });
    }
    if (url.pathname.endsWith('/resident/notifications') && request.method() === 'GET') {
      if (followupNotice) return respond({ items: [followupNotice], page: 1, page_size: 50, total: 1, unread_count: followupNotice.read_at ? 0 : 1 });
      return respond({
      items: [{ id: notificationId, template_code: 'R6_WELCOME', template_snapshot: { title: 'Chào mừng cư dân', body: 'Hồ sơ của bạn đã được xác minh.' }, delivery_status: 'PUBLISHED', delivered_at: '2026-09-30T02:00:00Z', read_at: notificationRead ? '2026-09-30T03:00:00Z' : null, correlation_id: notificationCorrelation, created_at: '2026-09-30T02:00:00Z' }], page: 1, page_size: 50, total: 1, unread_count: notificationRead ? 0 : 1,
      });
    }
    const readMatch = url.pathname.match(/\/resident\/notifications\/([^/]+)\/read$/);
    if (followupNotice && readMatch?.[1] === followupNotice.id && request.method() === 'POST') {
      followupNotice = { ...followupNotice, read_at: '2026-09-30T03:00:00Z' };
      return respond(followupNotice);
    }
    if (readMatch && request.method() === 'POST') { notificationRead = true; return respond({ id: notificationId, template_code: 'R6_WELCOME', template_snapshot: { title: 'Chào mừng cư dân', body: 'Hồ sơ của bạn đã được xác minh.' }, delivery_status: 'PUBLISHED', delivered_at: '2026-09-30T02:00:00Z', read_at: '2026-09-30T03:00:00Z', correlation_id: notificationCorrelation, created_at: '2026-09-30T02:00:00Z' }); }
    return respond({ error: { code: 'ERR-NOTFOUND', message: 'Not found' } }, 404);
  });

  try {
    await page.goto(process.env.UX_BASE_URL || 'http://127.0.0.1:3000/');
    await page.getByLabel('Tên đăng nhập').fill('resident_west');
    await page.getByLabel('Mật khẩu').fill('test-only-password');
    await page.getByRole('button', { name: 'Đăng nhập', exact: true }).click();
    await page.locator('.resident-shell').waitFor();
    check('Resident shell is selected from server role', await page.getByText('Cổng cư dân', { exact: true }).isVisible());
    check('Resident scope shows active site', await page.getByLabel('Khu đô thị', { exact: true }).inputValue() === siteId);
    check('Resident navigation exposes overview and core self-service surfaces', await page.getByRole('tab', { name: 'Tổng quan', exact: true }).getAttribute('aria-selected') === 'true'
      && await page.getByRole('tab', { name: 'Yêu cầu dịch vụ', exact: true }).isVisible()
      && await page.getByRole('tab', { name: 'Công nợ và hóa đơn', exact: true }).isVisible());
    check('Resident navigation organizes tabs into clear thematic groups without raw technical footer jargon',
      await page.locator('.resident-nav-group-label', { hasText: 'Hằng ngày' }).isVisible()
      && await page.locator('.resident-nav-group-label', { hasText: 'Tài chính' }).isVisible()
      && await page.locator('.resident-nav-group-label', { hasText: 'Căn hộ và giấy tờ' }).isVisible()
      && await page.locator('.resident-nav-group-label', { hasText: 'Hỗ trợ' }).isVisible()
      && await page.locator('.resident-footer').getByText('GreenCity · Cổng cư dân', { exact: true }).isVisible()
      && await page.locator('.resident-footer').getByText(/Scope:/i).count() === 0
      && await page.locator('.resident-nav-note').getByText(/request/i).count() === 0);
    const overview = page.locator('.resident-overview');
    const bulletin = overview.getByRole('region', { name: 'Bản tin và thông báo chung' });
    const alertBoard = overview.getByRole('region', { name: 'Cảnh báo và lịch gián đoạn' });
    const inboxPreview = overview.getByRole('region', { name: 'Thông báo của bạn' });
    await bulletin.getByRole('alert').waitFor();
    await inboxPreview.getByText('Chào mừng cư dân', { exact: true }).waitFor();
    check('Publication failure leaves the independent personal inbox available', await inboxPreview.getByText('1 thông báo chưa đọc').isVisible());
    await bulletin.getByRole('button', { name: 'Thử lại' }).click();
    await alertBoard.getByText('Tạm ngưng cấp nước tòa W1', { exact: true }).waitFor();
    check('Current outages precede scheduled work and obsolete publications are hidden',
      (await alertBoard.getByRole('button').first().innerText()).includes('Tạm ngưng cấp nước tòa W1')
      && await overview.getByText('Bảo trì đã hoàn tất').count() === 0
      && await overview.getByText('Bản tin đã thu hồi').count() === 0);
    const firstAlert = alertBoard.getByRole('button').first();
    await firstAlert.click();
    const publicationDialog = page.getByRole('dialog', { name: 'Tạm ngưng cấp nước tòa W1' });
    await publicationDialog.getByText(publications[3].body, { exact: true }).waitFor();
    await page.keyboard.press('Escape');
    check('The publication opens in place and restores keyboard focus', await firstAlert.evaluate(el => el === document.activeElement));
    const newsWithCover = bulletin.getByRole('button', { name: /Lịch thu gom rác cồng kềnh/ });
    await page.waitForFunction(() => document.querySelector('.resident-overview-row.has-thumbnail img')?.naturalWidth > 0);
    await newsWithCover.click();
    const coverDialog = page.getByRole('dialog', { name: publications[0].title });
    await coverDialog.getByRole('img', { name: publications[0].image_alt }).waitFor();
    await page.waitForFunction(() => document.querySelector('dialog[open] .portal-content-cover img')?.naturalWidth > 0);
    check('A bulletin shows a scoped thumbnail and an accessible full-size cover', await coverDialog.getByRole('img').evaluate(image => image.naturalWidth > 0));
    await page.keyboard.press('Escape');
    check('The landing page leaves personal and apartment facts in Account', await overview.getByRole('heading', { name: 'Thông tin cá nhân' }).count() === 0);
    await page.screenshot({ path: path.join(output, 'resident-overview-desktop.png'), fullPage: true });

    await page.setViewportSize({ width: 390, height: 844 });
    check('Overview stacks alerts, bulletins and the inbox without horizontal scrolling',
      await overview.evaluate(el => {
        const [alert, news, inbox] = el.querySelectorAll('.resident-overview-alerts, .resident-overview-panel');
        return alert.getBoundingClientRect().top < news.getBoundingClientRect().top
          && news.getBoundingClientRect().top < inbox.getBoundingClientRect().top
          && document.documentElement.scrollWidth <= window.innerWidth + 1;
      }));
    await page.screenshot({ path: path.join(output, 'resident-overview-mobile.png'), fullPage: true });
    await page.setViewportSize({ width: 320, height: 740 });
    check('The account shortcut fits next to other header controls on narrow phones',
      await page.locator('.resident-header-user').evaluate(el => {
        const controls = [...el.children].map(child => child.getBoundingClientRect());
        return Math.max(...controls.map(rect => rect.top)) - Math.min(...controls.map(rect => rect.top)) < 12
          && document.documentElement.scrollWidth <= window.innerWidth + 1;
      }));
    await page.setViewportSize({ width: 390, height: 844 });
    await page.getByRole('button', { name: 'Tài khoản', exact: true }).click();
    await page.locator('.resident-account-profile').getByRole('heading', { name: 'Thông tin cá nhân', exact: true }).waitFor();
    check('Account keeps the apartment and personal facts accessible on mobile',
      await page.getByRole('heading', { name: 'W1-0101', exact: true }).isVisible()
      && await page.getByText('Số điện thoại', { exact: true }).isVisible());
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.getByRole('tab', { name: 'Tổng quan', exact: true }).click();
    await inboxPreview.getByRole('button', { name: /Chào mừng cư dân/ }).click();
    await page.getByRole('article', { name: 'Chào mừng cư dân' }).waitFor();
    check('Notification preview focuses the matching inbox item', await page.getByRole('article', { name: 'Chào mừng cư dân' }).evaluate(el => el === document.activeElement));
    await page.getByRole('tab', { name: 'Tổng quan', exact: true }).click();
    const residentQuickstart = page.locator('.resident-quickstart');
    check('Resident newcomer quickstart starts collapsed and expands to 4 steps with quick navigation',
      await residentQuickstart.isVisible()
      && await residentQuickstart.evaluate(el => !el.open));
    await residentQuickstart.locator('summary').click();
    check('Resident newcomer quickstart renders 4 actionable steps when expanded',
      await residentQuickstart.locator('.resident-quickstart-step').count() === 4
      && await residentQuickstart.getByRole('button', { name: 'Đi tới Yêu cầu dịch vụ', exact: true }).isVisible());
    check('Resident portal does NOT eagerly fetch billing endpoints before opening Công nợ và hóa đơn',
      !requests.some(r => /\/resident\/billing\/(summary|invoices|payments)$/.test(r.path)));
    await page.getByRole('tab', { name: 'Yêu cầu dịch vụ', exact: true }).click();
    check('Resident request list starts empty', await page.getByText('Chưa có yêu cầu nào', { exact: true }).isVisible());

    await page.getByRole('button', { name: 'Tạo yêu cầu', exact: true }).first().click();
    const form = page.getByRole('region', { name: 'Tạo yêu cầu dịch vụ' });
    await form.getByRole('button', { name: 'Gửi yêu cầu', exact: true }).click();
    const validationSummary = form.getByRole('alert').filter({ hasText: 'Kiểm tra lại thông tin yêu cầu' });
    await validationSummary.waitFor();
    // The component focuses the newly rendered summary on the next animation frame.
    await page.waitForFunction(() => document.activeElement?.classList.contains('resident-validation-summary'));
    check('invalid resident form focuses a linked error summary and marks fields', await page.evaluate(() => document.activeElement?.classList.contains('resident-validation-summary'))
      && await validationSummary.getByRole('link').count() === 4
      && await form.getByLabel('Căn hộ').getAttribute('aria-invalid') === 'true');
    await form.getByLabel('Căn hộ').selectOption(unitId);
    await form.getByLabel('Loại yêu cầu').selectOption(categoryId);
    await form.getByLabel('Tiêu đề').fill('Rò rỉ nước tại bếp');
    await form.getByLabel('Mô tả').fill('Nước rò rỉ liên tục dưới chậu rửa.');
    await form.getByRole('button', { name: 'Gửi yêu cầu', exact: true }).click();
    await page.getByRole('alert').waitFor();
    check('Network failure is visible and does not claim success', await page.getByText('Không thể kết nối máy chủ', { exact: false }).isVisible());
    await form.getByRole('button', { name: 'Gửi yêu cầu', exact: true }).click();
    await page.locator('.resident-request-row').filter({ hasText: 'SR-R6-001' }).waitFor();
    const createCommands = requests.filter(item => item.path.endsWith('/resident/service-requests') && item.method === 'POST');
    check('Resident create retries with the same idempotency key', createCommands.length === 2 && createCommands[0].idempotencyKey === createCommands[1].idempotencyKey);
    check('Resident create body contains no forged scope fields', !/tenant_id|site_id|role|building_id/.test(JSON.stringify(createCommands[0].body)));
    check('Created request appears only after API success', await page.locator('.resident-request-row').filter({ hasText: 'Rò rỉ nước tại bếp' }).isVisible());

    await page.getByRole('button', { name: /Rò rỉ nước tại bếp/ }).click();
    await page.getByText('Lịch sử xử lý', { exact: true }).waitFor();
    const progress = page.getByRole('region', { name: 'Tiến độ xử lý' });
    check('Resident sees submission status before technical intake', await progress.getByText('Đã gửi phản ánh', { exact: true }).isVisible());
    check('Request detail includes a readable timeline event from the API',
      await page.locator('.resident-timeline').getByText('Đã gửi yêu cầu dịch vụ', { exact: true }).isVisible());
    check('Request detail includes evidence workspace', await page.getByText('Ảnh bằng chứng', { exact: true }).isVisible());
    check('Request detail hides internal optimistic-locking version and raw SLA jargon from residents',
      await page.locator('.resident-detail-facts').getByText('Phiên bản', { exact: true }).count() === 0
      && await page.locator('.resident-request-page').getByText(/Hạn SLA|Tạm dừng SLA/).count() === 0);
    serviceRequests[0] = { ...serviceRequests[0], status: 'IN_PROGRESS', technical_stage: 'WAITING_ACCEPTANCE' };
    await progress.getByRole('button', { name: 'Cập nhật tiến độ' }).click();
    await progress.getByText('Đang chờ nghiệm thu', { exact: true }).waitFor();
    check('Resident sees the technical stage before the request is closed');

    await page.getByRole('tab', { name: 'Công nợ và hóa đơn' }).click();
    await page.getByText('250.000 ₫', { exact: true }).first().waitFor();
    check('Resident billing shows plain-Vietnamese contextual notes distinguishing invoices from recorded receipts',
      await page.getByText('Các khoản phí định kỳ của căn hộ cần thanh toán theo từng tháng.', { exact: true }).isVisible()
      && await page.getByText('Lịch sử số tiền bạn đã nộp tại quầy lễ tân hoặc chuyển khoản.', { exact: true }).isVisible());
    check('Billing panel displays integer VND from server even when payments sub-request fails independently',
      await page.getByText('250.000 ₫', { exact: true }).first().isVisible()
      && await page.getByText('INV-2026-09-0101', { exact: true }).isVisible()
      && await page.getByText('Chưa tải được khoản thu đã ghi nhận', { exact: true }).isVisible());
    await page.getByRole('region', { name: 'Khoản thu đã ghi nhận' }).getByRole('button', { name: 'Thử lại' }).click();
    await page.getByText('BL-QUAY-01', { exact: true }).waitFor();
    const cutoffGroups = new Map();
    const billingReads = requests.filter(r => r.method === 'GET' && /\/resident\/billing\/(summary|invoices|payments)$/.test(r.path));
    for (const request of billingReads) {
      const cutoff = new URL(request.url).searchParams.get('as_of');
      if (!cutoffGroups.has(cutoff)) cutoffGroups.set(cutoff, new Set());
      cutoffGroups.get(cutoff).add(request.path.split('/').at(-1));
    }
    check('Billing reads share a cutoff within each refresh', billingReads.length >= 3
      && [...cutoffGroups].every(([cutoff, kinds]) => cutoff && ['summary', 'invoices', 'payments'].every(k => kinds.has(k))));
    check('Invoice snapshot is read-only in resident portal', await page.getByText('INV-2026-09-0101', { exact: true }).isVisible() && await page.getByText(/Phí quản lý tháng/).isVisible());
    await page.getByText('Đã nhận tiền · Chờ cập nhật vào hóa đơn', { exact: true }).waitFor();
    check('Counter receipt explains in natural resident language why balance remains until applied',
      await page.getByText('Số tiền cần đóng sẽ tự giảm sau khi Ban quản lý cập nhật khoản thu vào hóa đơn.', { exact: true }).isVisible()
      && await page.getByText('Tổng số tiền cần thanh toán', { exact: true }).isVisible());

    await page.getByRole('tab', { name: 'Thông báo' }).click();
    await page.getByText('Chào mừng cư dân', { exact: true }).waitFor();
    check('Resident inbox shows unread notification', await page.getByText('1 thông báo chưa đọc', { exact: true }).isVisible());
    await page.getByRole('button', { name: 'Đánh dấu đã đọc' }).click();
    await page.getByText('0 thông báo chưa đọc', { exact: true }).waitFor();
    check('Resident can acknowledge notification without exposing event internals', await page.getByText(new RegExp(`Mã đối chiếu ${notificationCorrelation}`)).isVisible());

    followup = { ...requestView({ unit_id: secondUnitId, category_id: categoryId, title: 'Đèn sảnh không sáng',
      description: 'Đèn ở tầng hai không sáng.', priority: 'MEDIUM' }), status: 'WAITING_INFO', version: 4 };
    followupQuestion = { id: randomUUID(), action: 'REQUEST_INFO', message: 'Cho biết đèn nằm ở phía nào của sảnh.', created_at: '2026-09-30T02:00:00Z' };
    const noticeFor = (template_code, title) => ({ id: randomUUID(), template_code,
      template_snapshot: { title, body: `Yêu cầu ${followup.code}`, service_request_id: followup.id, unit_id: secondUnitId },
      delivery_status: 'PUBLISHED', delivered_at: null, read_at: null, correlation_id: randomUUID(), created_at: '2026-09-30T02:00:00Z' });
    followupNotice = noticeFor('RESIDENT_REQUEST_NEEDS_INFO', 'Phản ánh cần bổ sung thông tin');
    await page.getByRole('checkbox', { name: 'Hiện đã đọc' }).check();
    await page.getByRole('button', { name: 'Mở để bổ sung' }).click();
    await page.locator('.resident-followup-question').getByText(followupQuestion.message, { exact: true }).waitFor();
    check('Follow-up opens a request from another authorized apartment even outside the first list page',
      await page.getByLabel('Căn hộ đang xem', { exact: true }).inputValue() === secondUnitId
      && await page.getByRole('heading', { name: followup.title, exact: true }).isVisible());
    await page.waitForFunction(() => document.activeElement?.textContent === 'Đèn sảnh không sáng');
    check('Notification navigation moves focus to the requested record');
    await page.getByLabel('Thông tin bổ sung', { exact: true }).fill('Đèn cạnh cửa thang bộ bên trái.');
    await page.getByRole('button', { name: 'Gửi bổ sung' }).click();
    await progress.getByText('Đã tiếp nhận phản ánh', { exact: true }).waitFor();
    check('The resident sends supplementary text from the same record', requests.some(item => item.body?.action === 'REPLY'
      && item.path.includes(followup.id) && item.body.reason === 'Đèn cạnh cửa thang bộ bên trái.'));

    followup = { ...followup, status: 'CLOSED', version: 6, resolved_at: '2026-09-30T04:00:00Z', closed_at: '2026-09-30T04:10:00Z',
      resident_result: { summary: 'Đã thay bóng đèn và kiểm tra công tắc.', photo_id: resultPhotoId } };
    followupNotice = noticeFor('RESIDENT_REQUEST_RESULT', 'Phản ánh đã xử lý xong');
    await page.getByRole('tab', { name: 'Thông báo' }).click();
    await page.getByRole('checkbox', { name: 'Hiện đã đọc' }).uncheck();
    await page.getByRole('button', { name: 'Xem kết quả xử lý' }).click();
    await progress.getByText('Đã thay bóng đèn và kiểm tra công tắc.').waitFor();
    check('The result shows the shared summary and completion time', await progress.locator('time').getAttribute('datetime') === followup.resolved_at);
    await progress.getByRole('button', { name: 'Xem ảnh kết quả' }).click();
    await progress.getByRole('img', { name: 'Ảnh kết quả xử lý do Ban quản lý chia sẻ' }).waitFor();
    await page.waitForFunction(() => document.querySelector('.resident-result-photo img')?.naturalWidth > 0);
    check('The result photo opens through the scoped evidence route', requests.some(item => item.path.endsWith(`/evidence/${resultPhotoId}/content`)));

    await progress.getByRole('button', { name: 'Vẫn còn sự cố', exact: true }).click();
    await progress.getByLabel('Sự cố còn lại', { exact: true }).fill('Đèn ở cửa thang bộ vẫn chớp tắt.');
    await progress.getByLabel('Ảnh sự cố (không bắt buộc)').setInputFiles({
      name: 'anh-su-co.png', mimeType: 'image/png', buffer: resultPhoto,
    });
    await progress.getByRole('button', { name: 'Gửi cho Chăm sóc khách hàng' }).click();
    await progress.getByRole('status').filter({ hasText: 'Chăm sóc khách hàng đang xem lại' }).waitFor();
    const rechecks = requests.filter(item => item.path.endsWith(`/${followup.id}/recheck`));
    check('One submission attaches the photo to the original request and shows pending review',
      rechecks.length === 1 && Boolean(rechecks[0].idempotencyKey)
      && rechecks[0].body.reason === followup.resident_recheck.message
      && !await progress.getByRole('button', { name: 'Vẫn còn sự cố', exact: true }).isVisible());

    followup = { ...followup, status: 'IN_PROGRESS', resident_result: null, resolved_at: null, closed_at: null,
      technical_stage: 'PREPARING',
      resident_recheck: { ...followup.resident_recheck, state: 'ACCEPTED', work_order_id: randomUUID() },
      previous_results: [{ id: randomUUID(), published_at: '2026-09-30T04:10:00Z', photo_id: resultPhotoId,
        summary: 'Đã thay bóng đèn và kiểm tra công tắc.' }] };
    followupNotice = noticeFor('RESIDENT_REQUEST_RECHECK_REVIEWED', 'Đã xem lại phản ánh của bạn');
    await page.getByRole('tab', { name: 'Thông báo' }).click();
    await page.getByRole('button', { name: 'Xem phản hồi của Chăm sóc khách hàng' }).click();
    await progress.getByText('Chăm sóc khách hàng đã chuyển yêu cầu sang tiếp tục xử lý').waitFor();
    check('The review notification returns the resident to the original request',
      await page.getByRole('heading', { name: followup.title, exact: true }).isVisible());
    await progress.getByText('Chờ phân công kiểm tra lại', { exact: true }).waitFor();
    await page.getByText('Kết quả các lần trước', { exact: true }).click();
    const previousResult = page.locator('.resident-previous-results');
    await previousResult.getByText(followup.previous_results[0].summary, { exact: true }).waitFor();
    await previousResult.getByRole('button', { name: 'Xem ảnh kết quả' }).click();
    await previousResult.getByRole('img').waitFor();
    check('Residents see the pending assignment and retain the previously published result on the original request');
    followup = { ...followup, technical_stage: 'PROCESSING' };
    await progress.getByRole('button', { name: 'Cập nhật tiến độ' }).click();
    await progress.getByText('Đang kiểm tra lại', { exact: true }).waitFor();
    followup = { ...followup, technical_stage: 'RECHECK_CANCELLED',
      resident_recheck: { ...followup.resident_recheck, state: 'REDISPATCH' } };
    await progress.getByRole('button', { name: 'Cập nhật tiến độ' }).click();
    await progress.getByText('Chờ điều phối lại', { exact: true }).waitFor();
    check('A cancelled inspection keeps the resident request open');
    followup = { ...followup, status: 'CLOSED', closed_at: '2026-09-30T06:10:00Z',
      resident_recheck: { ...followup.resident_recheck, state: 'ACCEPTED' },
      resident_result: { summary: 'Đã sửa lại đầu nối của đèn.' } };
    await progress.getByRole('button', { name: 'Cập nhật tiến độ' }).click();
    await progress.getByText('Có kết quả mới', { exact: true }).waitFor();
    check('The same request shows inspection in progress and the newly published result',
      await progress.getByText(followup.resident_result.summary, { exact: true }).isVisible());

    await page.setViewportSize({ width: 390, height: 844 });
    check('Resident layout remains within mobile viewport', await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1));
    await page.screenshot({ path: path.join(output, 'resident-portal-mobile.png'), fullPage: true });
    const publicationReads = requests.filter(item => item.path.endsWith('/portal/content')).length;
    await page.getByRole('tab', { name: 'Tổng quan', exact: true }).click();
    await bulletin.getByText('Chưa có bản tin cho phạm vi đang xem.').waitFor();
    check('Switching to an apartment without document access clears scoped publications',
      await alertBoard.count() === 0 && requests.filter(item => item.path.endsWith('/portal/content')).length === publicationReads);
    check('No unhandled browser errors', errors.length === 0);
    fs.writeFileSync(path.join(output, 'test-results.json'), JSON.stringify({ passed: checks.length, checks, errors }, null, 2));
    console.log(`RESIDENT UX: ${checks.length} checks passed.`);
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
