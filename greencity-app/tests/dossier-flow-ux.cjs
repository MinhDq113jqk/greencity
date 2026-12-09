const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const http = require('node:http');
const path = require('node:path');
const { randomUUID } = require('node:crypto');

const distRoot = path.resolve(__dirname, '../dist');
const output = path.resolve(__dirname, '../artifacts/dossier-flow-ux');
fs.mkdirSync(output, { recursive: true });

const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'application/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.json': 'application/json; charset=utf-8',
  '.woff2': 'font/woff2',
};

function startStaticDistServer() {
  if (!fs.existsSync(path.join(distRoot, 'index.html'))) {
    throw new Error('dist/index.html missing');
  }
  return new Promise((resolve, reject) => {
    const server = http.createServer((req, res) => {
      const cleanPath = decodeURIComponent((req.url || '/').split('?')[0]);
      const candidate = path.resolve(distRoot, `.${cleanPath === '/' ? '/index.html' : cleanPath}`);
      const target = candidate.startsWith(distRoot) && fs.existsSync(candidate) && fs.statSync(candidate).isFile()
        ? candidate
        : path.join(distRoot, 'index.html');
      const ext = path.extname(target).toLowerCase();
      res.writeHead(200, { 'Content-Type': MIME[ext] || 'application/octet-stream' });
      fs.createReadStream(target).pipe(res);
    });
    server.on('error', reject);
    server.listen(0, '127.0.0.1', () => {
      const addr = server.address();
      resolve({ server, baseUrl: `http://127.0.0.1:${addr.port}` });
    });
  });
}

(async () => {
  const hosted = process.env.UX_BASE_URL ? null : await startStaticDistServer();
  const baseUrl = process.env.UX_BASE_URL || hosted.baseUrl;
  const browser = await chromium.launch({ headless: true, channel: 'msedge' });
  const checks = [];
  const errors = [];
  const check = (name, value = true) => {
    assert.ok(value, name);
    checks.push(name);
    console.log(`PASS ${name}`);
  };

  try {
    const siteId = randomUUID();
    const tenantId = randomUUID();
    const buildingA = randomUUID();
    const buildingB = randomUUID();
    const unitA = randomUUID();
    const unitB = randomUUID();
    const categoryId = randomUUID();
    const residentAccountId = randomUUID();
    const residentPersonId = randomUUID();
    const activeReqId = randomUUID();
    const waitingReqId = randomUUID();

    let residentRequests = [
      {
        id: activeReqId,
        code: 'SR-ACTIVE-01',
        unit_id: unitA,
        category_id: categoryId,
        title: 'Sửa vòi nước bếp',
        description: 'Vòi nước rỉ nhẹ dưới chậu rửa.',
        priority: 'MEDIUM',
        status: 'IN_PROGRESS',
        sla_deadline: '2026-12-10T04:00:00Z',
        sla_breached_at: null,
        resolved_at: null,
        closed_at: null,
        version: 2,
        created_at: '2026-12-08T01:00:00Z',
        updated_at: '2026-12-08T01:30:00Z',
      },
      {
        id: waitingReqId,
        code: 'SR-WAIT-02',
        unit_id: unitA,
        category_id: categoryId,
        title: 'Đèn hành lang tầng 5 nhấp nháy',
        description: 'Đèn nhấp nháy từ tối qua.',
        priority: 'HIGH',
        status: 'WAITING_INFO',
        sla_deadline: '2026-12-10T05:00:00Z',
        sla_breached_at: null,
        resolved_at: null,
        closed_at: null,
        version: 3,
        created_at: '2026-12-08T02:00:00Z',
        updated_at: '2026-12-08T02:30:00Z',
      },
    ];
    let waitingMessages = [
      {
        id: randomUUID(),
        action: 'REQUEST_INFO',
        message: 'Vui lòng cho biết đèn nằm cạnh cửa căn hộ nào trên tầng 5.',
        created_at: '2026-12-08T02:30:00Z',
        version: 1,
      },
    ];

    const residentContext = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: 'vi-VN' });
    const residentPage = await residentContext.newPage();
    residentPage.on('pageerror', error => errors.push(`resident:${error.message}`));

    await residentContext.route('**/api/v1/**', async route => {
      const request = route.request();
      const url = new URL(request.url());
      const body = request.postData() ? request.postDataJSON() : null;
      const respond = (payload, status = 200) => route.fulfill({
        status,
        headers: { 'Content-Type': 'application/json', 'X-Correlation-ID': randomUUID() },
        body: JSON.stringify(payload),
      });
      if (url.pathname.endsWith('/auth/login')) return respond({ access_token: 'tok-resident-flow' });
      if (url.pathname.endsWith('/auth/me')) {
        return respond({
          account_id: residentAccountId,
          tenant_id: tenantId,
          username: 'resident.flow',
          full_name: 'Nguyễn Minh Cư Dân',
          roles: ['resident'],
          active_site_id: siteId,
          allowed_sites: [{ id: siteId, code: 'GC-A', name: 'GreenCity Central' }],
          resident_person_id: residentPersonId,
          resident_unit_ids: [unitA],
        });
      }
      if (url.pathname.endsWith('/portal/profile')) {
        return respond({
          person: { id: residentPersonId, full_name: 'Nguyễn Minh Cư Dân' },
          selected_unit_id: unitA,
          units: [{ id: unitA, unit_number: 'A-101', building_id: buildingA, building_name: 'Tòa A', area_m2: 68, permissions: ['profile', 'requests'] }],
          relationships: [{ relationship_type: 'owner' }],
          relationship_history: [],
        });
      }
      if (url.pathname.endsWith('/portal/payment-reminders')) return respond({ items: [] });
      if (url.pathname.endsWith('/portal/commercial/businesses')) return respond({ items: [] });
      if (url.pathname.endsWith('/resident/service-request-options')) {
        return respond({
          buildings: [{ id: buildingA, code: 'A', name: 'Tòa A' }],
          categories: [{ id: categoryId, code: 'TECH', name: 'Kỹ thuật', building_id: buildingA }],
          units: [{ id: unitA, unit_number: 'A-101', building_id: buildingA }],
        });
      }
      if (url.pathname.endsWith('/resident/service-requests') && request.method() === 'GET') {
        return respond({ items: residentRequests, page: 1, page_size: 50, total: residentRequests.length });
      }
      const reqDetail = url.pathname.match(/\/resident\/service-requests\/([^/]+)$/);
      if (reqDetail && request.method() === 'GET') {
        const found = residentRequests.find(item => item.id === reqDetail[1]);
        return respond(found || { error: { code: 'ERR-SCOPE-NOTFOUND', message: 'Not found' } }, found ? 200 : 404);
      }
      if (url.pathname.endsWith('/timeline')) return respond({ items: [] });
      if (url.pathname.endsWith('/evidence')) return respond({ items: [] });
      if (url.pathname.endsWith('/resident/notifications')) return respond({ items: [], page: 1, page_size: 50, total: 0, unread_count: 0 });
      if (url.pathname.endsWith(`/portal/requests/${waitingReqId}/messages`)) {
        const row = residentRequests.find(item => item.id === waitingReqId);
        if (request.method() === 'POST') {
          assert.equal(body.action, 'REPLY');
          residentRequests = residentRequests.map(item => (item.id === waitingReqId
            ? { ...item, status: 'TRIAGED', version: item.version + 1, updated_at: '2026-12-08T03:00:00Z' }
            : item));
          waitingMessages = [...waitingMessages, {
            id: randomUUID(), action: 'REPLY', message: body.reason, created_at: '2026-12-08T03:00:00Z', version: 1,
          }];
          return respond({ id: randomUUID() });
        }
        return respond({ items: waitingMessages, version: row.version, status: row.status, csat_score: null });
      }
      return respond({ items: [] });
    });

    await residentPage.goto(baseUrl);
    await residentPage.getByLabel('Tên đăng nhập').fill('resident.flow');
    await residentPage.getByLabel('Mật khẩu').fill('password-test-123');
    await residentPage.getByRole('button', { name: 'Đăng nhập', exact: true }).click();
    const homeStrip = residentPage.getByRole('region', { name: 'Việc cần chú ý của căn hộ' });
    await homeStrip.getByText('1 phản ánh chờ bạn bổ sung', { exact: true }).waitFor();
    check('Resident home card previews waiting-info request and exposes direct CTA',
      await homeStrip.getByText(/SR-WAIT-02/).isVisible()
      && await homeStrip.getByRole('button', { name: 'Mở để bổ sung', exact: true }).isVisible());

    await homeStrip.getByRole('button', { name: 'Mở để bổ sung', exact: true }).click();
    await residentPage.locator('.resident-followup-question').getByText(waitingMessages[0].message, { exact: true }).waitFor();
    await residentPage.waitForFunction(() => document.activeElement?.textContent === 'Đèn hành lang tầng 5 nhấp nháy');
    const waitingFilterBtn = residentPage.getByRole('group', { name: 'Lọc trạng thái phản ánh' }).getByRole('button', { name: 'Chờ bổ sung (1)', exact: true });
    check('One click opens exact waiting-info request, focuses it, and filters list to WAITING_INFO',
      await waitingFilterBtn.getAttribute('aria-pressed') === 'true'
      && await residentPage.locator('.resident-request-row').count() === 1
      && await residentPage.locator('.resident-request-row').first().getByText('SR-WAIT-02').isVisible());

    await residentPage.getByLabel('Tìm phản ánh theo mã hoặc tiêu đề').fill('hành lang');
    await residentPage.getByRole('button', { name: 'Quay lại tổng quan', exact: true }).click();
    await homeStrip.waitFor();
    await residentPage.getByRole('tab', { name: 'Yêu cầu dịch vụ' }).click();
    check('Returning to resident requests preserves both status and search filters',
      await residentPage.getByRole('group', { name: 'Lọc trạng thái phản ánh' }).getByRole('button', { name: 'Chờ bổ sung (1)', exact: true }).getAttribute('aria-pressed') === 'true'
      && await residentPage.getByLabel('Tìm phản ánh theo mã hoặc tiêu đề').inputValue() === 'hành lang');

    await residentPage.getByLabel('Tìm phản ánh theo mã hoặc tiêu đề').fill('');
    await residentPage.getByLabel('Thông tin bổ sung', { exact: true }).fill('Đèn ngay trước cửa căn A-502.');
    await residentPage.getByRole('button', { name: 'Gửi bổ sung', exact: true }).click();
    await residentPage.getByRole('region', { name: 'Tiến độ xử lý' }).getByText('Đã tiếp nhận phản ánh', { exact: true }).waitFor();
    await residentPage.getByText('Không còn phản ánh chờ bổ sung', { exact: true }).waitFor();
    check('Submitting resident supplement updates list count and removes record from WAITING_INFO queue',
      await residentPage.getByRole('group', { name: 'Lọc trạng thái phản ánh' }).getByRole('button', { name: 'Chờ bổ sung (0)', exact: true }).isVisible());

    await residentPage.getByRole('tab', { name: 'Hồ sơ và căn hộ', exact: true }).click();
    await homeStrip.getByText('2 phản ánh đang xử lý', { exact: true }).waitFor();
    check('Resident home summary updates immediately after supplementing info',
      await homeStrip.getByText('1 phản ánh chờ bạn bổ sung').count() === 0);

    await residentPage.setViewportSize({ width: 390, height: 844 });
    await residentPage.getByRole('tab', { name: 'Yêu cầu dịch vụ' }).click();
    check('Resident filtered requests layout fits mobile viewport',
      await residentPage.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1));
    await residentContext.close();

    const accountantId = randomUUID();
    const periodA = randomUUID();
    const periodB = randomUUID();
    const intentAId = randomUUID();
    const intentBId = randomUUID();
    const intentPaidId = randomUUID();
    const invoiceAId = randomUUID();
    const invoiceBId = randomUUID();

    let paymentIntents = [
      {
        id: intentAId,
        unit_id: unitA,
        building_id: buildingA,
        invoice_id: invoiceAId,
        invoice_ids: [invoiceAId],
        provider: 'VIETQR',
        reference: 'VQR-A-01',
        provider_transaction: 'BANK-TX-A01',
        amount_vnd: 520000,
        provider_amount_vnd: 520000,
        provider_received_at: '2026-12-08T02:15:00Z',
        status: 'RECONCILIATION',
        version: 2,
        payment_id: null,
        created_at: '2026-12-08T02:00:00Z',
      },
      {
        id: intentBId,
        unit_id: unitB,
        building_id: buildingB,
        invoice_id: invoiceBId,
        invoice_ids: [invoiceBId],
        provider: 'VIETQR',
        reference: 'VQR-B-02',
        provider_transaction: 'BANK-TX-B02',
        amount_vnd: 680000,
        provider_amount_vnd: 680000,
        provider_received_at: '2026-12-08T02:45:00Z',
        status: 'RECONCILIATION',
        version: 2,
        payment_id: null,
        created_at: '2026-12-08T02:30:00Z',
      },
      {
        id: intentPaidId,
        unit_id: unitA,
        building_id: buildingA,
        invoice_id: invoiceAId,
        invoice_ids: [invoiceAId],
        provider: 'VNPAY',
        reference: 'VNP-A-03',
        provider_transaction: 'VNP-TX-03',
        amount_vnd: 300000,
        provider_amount_vnd: 300000,
        provider_received_at: '2026-12-07T02:00:00Z',
        status: 'PAID',
        version: 3,
        payment_id: 'BL-PAID-03',
        created_at: '2026-12-07T01:00:00Z',
      },
    ];

    const staffContext = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: 'vi-VN' });
    const staffPage = await staffContext.newPage();
    staffPage.on('pageerror', error => errors.push(`staff:${error.message}`));

    await staffContext.route('**/api/v1/**', async route => {
      const request = route.request();
      const url = new URL(request.url());
      const body = request.postData() ? request.postDataJSON() : null;
      const respond = (payload, status = 200) => route.fulfill({
        status,
        headers: { 'Content-Type': 'application/json', 'X-Correlation-ID': randomUUID() },
        body: JSON.stringify(payload),
      });
      if (url.pathname.endsWith('/auth/login')) return respond({ access_token: 'tok-accountant-flow' });
      if (url.pathname.endsWith('/auth/me')) {
        return respond({
          account_id: accountantId,
          tenant_id: tenantId,
          username: 'accountant.flow',
          full_name: 'Trần Kế Toán',
          roles: ['accountant'],
          active_site_id: siteId,
          allowed_sites: [{ id: siteId, code: 'GC-A', name: 'GreenCity Central' }],
        });
      }
      if (url.pathname.endsWith('/notifications')) return respond({ items: [] });
      if (url.pathname.endsWith('/staff/overview')) {
        const bId = url.searchParams.get('building_id');
        const periodDays = Number(url.searchParams.get('period') || 7);
        const pendingReconcile = paymentIntents.filter(item => item.status === 'RECONCILIATION' && (!bId || item.building_id === bId));
        const productivity = Array.from({ length: periodDays }, (_, idx) => ({
          date: `2026-12-${String(idx + 1).padStart(2, '0')}`,
          counts: { payments_processed: 0, billing_outcomes: 0, finance_outcomes: 0 },
        }));
        return respond({
          role: 'accountant',
          as_of: '2026-12-08T04:00:00Z',
          buildings: [{ id: buildingA, code: 'A', name: 'Tòa A' }, { id: buildingB, code: 'B', name: 'Tòa B' }],
          team: [],
          queues: {
            payment_match: 0,
            billing_followup: 0,
            finance_followup: 0,
            commercial_fitout_deposit: 0,
            portal_deposits: 0,
            payment_reconciliation: pendingReconcile.length,
          },
          priority_items: pendingReconcile.map(item => ({
            id: item.id,
            target_id: item.id,
            queue_key: 'payment_reconciliation',
            building: item.building_id === buildingA ? 'Tòa A' : 'Tòa B',
            building_id: item.building_id,
            title: `Thanh toán ${item.provider}`,
            reference: item.reference,
            status: item.status,
            amount_vnd: item.amount_vnd,
            urgency: 'high',
            reason: 'Giao dịch thanh toán lệch đối soát',
            since: item.created_at,
          })),
          productivity,
          previous_productivity: productivity,
        });
      }
      const queueMatch = url.pathname.match(/\/staff\/overview\/queues\/([^/]+)$/);
      if (queueMatch) {
        const key = decodeURIComponent(queueMatch[1]);
        const bId = url.searchParams.get('building_id');
        const page = Number(url.searchParams.get('page') || 1);
        const items = key === 'payment_reconciliation'
          ? paymentIntents
            .filter(item => item.status === 'RECONCILIATION' && (!bId || item.building_id === bId))
            .map(item => ({
              id: item.id,
              target_id: item.id,
              building: item.building_id === buildingA ? 'Tòa A' : 'Tòa B',
              building_id: item.building_id,
              title: `Thanh toán ${item.provider}`,
              reference: item.reference,
              status: item.status,
              amount_vnd: item.amount_vnd,
              since: item.created_at,
            }))
          : [];
        return respond({ key, items, total: items.length, page, page_size: 5 });
      }
      if (url.pathname.endsWith('/portal/options')) {
        return respond({
          buildings: [{ id: buildingA, code: 'A', name: 'Tòa A' }, { id: buildingB, code: 'B', name: 'Tòa B' }],
          units: [
            { id: unitA, building_id: buildingA, unit_number: 'A-101' },
            { id: unitB, building_id: buildingB, unit_number: 'B-202' },
          ],
        });
      }
      if (url.pathname.endsWith('/billing/periods')) {
        return respond({
          items: [
            { id: periodA, building_id: buildingA, period_key: '2026-12', period_start: '2026-12-01', period_end: '2026-12-31', cutoff_at: '2026-12-31T16:59:59Z', status: 'OPEN', version: 1 },
            { id: periodB, building_id: buildingB, period_key: '2026-11', period_start: '2026-11-01', period_end: '2026-11-30', cutoff_at: '2026-11-30T16:59:59Z', status: 'OPEN', version: 1 },
          ],
        });
      }
      if (url.pathname.endsWith('/portal/invoices')) {
        const uId = url.searchParams.get('unit_id');
        if (uId === unitA) return respond({ items: [{ id: invoiceAId, invoice_number: 'HD-A101-12', status: 'ISSUED', outstanding_vnd: 520000, items: [] }] });
        if (uId === unitB) return respond({ items: [{ id: invoiceBId, invoice_number: 'HD-B202-12', status: 'ISSUED', outstanding_vnd: 680000, items: [] }] });
        return respond({ items: [] });
      }
      if (url.pathname.endsWith('/portal/fee-sources')) return respond({ items: [] });
      if (url.pathname.endsWith('/portal/payment-intents') && request.method() === 'GET') {
        const uId = url.searchParams.get('unit_id');
        const rows = uId ? paymentIntents.filter(item => item.unit_id === uId) : paymentIntents;
        return respond({ items: rows, configured: true, vietqr_configured: true, timo_demo_configured: false });
      }
      const intentDetailMatch = url.pathname.match(/\/portal\/payment-intents\/([^/]+)$/);
      if (intentDetailMatch && request.method() === 'GET') {
        const found = paymentIntents.find(item => item.id === intentDetailMatch[1]);
        return respond(found || { error: { code: 'ERR-SCOPE-NOTFOUND', message: 'Not found' } }, found ? 200 : 404);
      }
      const reconcileMatch = url.pathname.match(/\/portal\/payment-intents\/([^/]+)\/reconcile$/);
      if (reconcileMatch && request.method() === 'POST') {
        assert.equal(body.action, 'RECONCILE');
        const targetId = reconcileMatch[1];
        const receiptCode = targetId === intentAId ? 'BL-RECON-A01' : 'BL-RECON-B02';
        paymentIntents = paymentIntents.map(item => (item.id === targetId
          ? { ...item, status: 'PAID', version: item.version + 1, payment_id: receiptCode }
          : item));
        return respond(paymentIntents.find(item => item.id === targetId));
      }
      return respond({ items: [] });
    });

    await staffPage.goto(baseUrl);
    await staffPage.getByLabel('Tên đăng nhập').fill('accountant.flow');
    await staffPage.getByLabel('Mật khẩu').fill('password-test-123');
    await staffPage.getByRole('button', { name: 'Đăng nhập', exact: true }).click();
    await staffPage.getByRole('heading', { name: 'Thu tiền và đối soát', exact: true }).waitFor();

    await staffPage.getByLabel('Phạm vi tòa nhà', { exact: true }).selectOption(buildingA);
    await staffPage.getByRole('button', { name: /Đang có việc/ }).click();
    await staffPage.locator('.overview-records').getByRole('button', { name: /VQR-A-01/ }).click();
    await staffPage.waitForURL(`**/#/finance/sources:${intentAId}`);

    const focusedCard = staffPage.getByRole('region', { name: 'Giao dịch thanh toán đang chọn' });
    await focusedCard.getByRole('heading', { name: 'Giao dịch đối soát · VQR-A-01', exact: true }).waitFor();
    await staffPage.waitForFunction(() => document.activeElement?.textContent === 'Giao dịch đối soát · VQR-A-01');
    await focusedCard.getByText('HD-A101-12', { exact: true }).waitFor();
    await focusedCard.locator('option').filter({ hasText: '2026-12-01' }).waitFor({ state: 'attached' });
    const periodOptions = await focusedCard.getByLabel('Kỳ kế toán đang mở').locator('option').allTextContents();
    check('One click opens exact reconciliation intent with unit, invoice, and building-scoped periods',
      await focusedCard.getByText('A-101 · Tòa A', { exact: true }).isVisible()
      && await focusedCard.getByText('HD-A101-12', { exact: true }).isVisible()
      && periodOptions.some(opt => opt.includes('2026-12-01'))
      && !periodOptions.some(opt => opt.includes('2026-11-01')));

    await focusedCard.getByLabel('Kỳ kế toán đang mở').selectOption(periodA);
    await focusedCard.getByRole('button', { name: 'Đối soát vào kỳ đã chọn', exact: true }).click();
    await focusedCard.getByLabel('Lý do — Đối soát vào kỳ đã chọn').fill('Đã đối chiếu sao kê ngân hàng Tòa A.');
    await focusedCard.getByRole('button', { name: 'Xác nhận', exact: true }).click();
    await focusedCard.getByText('BL-RECON-A01', { exact: true }).waitFor();
    check('Reconciling updates focused transaction immediately to PAID with receipt',
      await focusedCard.getByText('Giao dịch đã được đối soát và ghi nhận khoản thu.', { exact: true }).isVisible());

    await staffPage.getByRole('button', { name: 'Quay lại Tổng quan', exact: true }).click();
    await staffPage.getByRole('heading', { name: 'Thu tiền và đối soát', exact: true }).waitFor();
    await staffPage.getByText('Chưa có hồ sơ trong nhóm này.', { exact: true }).waitFor();
    check('Returning to Overview preserves building & pending filters and reflects updated reconciliation queue',
      await staffPage.getByLabel('Phạm vi tòa nhà', { exact: true }).inputValue() === buildingA
      && await staffPage.getByRole('button', { name: /Đang có việc/ }).getAttribute('aria-pressed') === 'true');

    await staffPage.getByLabel('Phạm vi tòa nhà', { exact: true }).selectOption('');
    await staffPage.locator('.overview-queue').filter({ hasText: 'Giao dịch thanh toán trực tuyến cần đối soát' }).getByText('1', { exact: true }).waitFor();
    await staffPage.locator('.overview-queue').filter({ hasText: 'Giao dịch thanh toán trực tuyến cần đối soát' }).getByRole('button', { name: 'Đối soát giao dịch', exact: true }).click();
    await staffPage.waitForURL(`**/#/finance/sources:${intentBId}`);
    await staffPage.getByRole('heading', { name: 'Giao dịch đối soát · VQR-B-02', exact: true }).waitFor();
    check('Queue card button opens single remaining reconciliation transaction directly');

    await staffPage.getByRole('button', { name: 'Quay lại danh sách giao dịch', exact: true }).click();
    await staffPage.waitForURL('**/#/finance/sources');
    await staffPage.getByLabel('Căn hộ', { exact: true }).selectOption(unitB);
    await staffPage.getByRole('group', { name: 'Lọc trạng thái giao dịch thanh toán' }).getByRole('button', { name: 'Chờ đối soát (1)', exact: true }).click();
    await staffPage.getByLabel('Tìm giao dịch theo mã đối chiếu hoặc mã giao dịch').fill('VQR-B');
    await staffPage.getByRole('button', { name: 'Mở giao dịch', exact: true }).click();
    await staffPage.waitForURL(`**/#/finance/sources:${intentBId}`);

    const secondCard = staffPage.getByRole('region', { name: 'Giao dịch thanh toán đang chọn' });
    await secondCard.getByLabel('Kỳ kế toán đang mở').selectOption(periodB);
    await secondCard.getByRole('button', { name: 'Đối soát vào kỳ đã chọn', exact: true }).click();
    await secondCard.getByLabel('Lý do — Đối soát vào kỳ đã chọn').fill('Đã đối chiếu sao kê Tòa B.');
    await secondCard.getByRole('button', { name: 'Xác nhận', exact: true }).click();
    await secondCard.getByText('BL-RECON-B02', { exact: true }).waitFor();

    await staffPage.getByRole('button', { name: 'Quay lại danh sách giao dịch', exact: true }).click();
    await staffPage.waitForURL('**/#/finance/sources');
    await staffPage.getByText('Không còn giao dịch cần đối soát trong phạm vi đang lọc.', { exact: true }).waitFor();
    check('Returning to sources list preserves apartment, status, and search filters while updating counts',
      await staffPage.getByLabel('Căn hộ', { exact: true }).inputValue() === unitB
      && await staffPage.getByRole('group', { name: 'Lọc trạng thái giao dịch thanh toán' }).getByRole('button', { name: 'Chờ đối soát (0)', exact: true }).getAttribute('aria-pressed') === 'true'
      && await staffPage.getByLabel('Tìm giao dịch theo mã đối chiếu hoặc mã giao dịch').inputValue() === 'VQR-B');

    await staffPage.setViewportSize({ width: 390, height: 844 });
    check('Accountant payment reconciliation view fits mobile viewport',
      await staffPage.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1));
    await staffContext.close();

    check('No unhandled browser errors', errors.length === 0);
    fs.writeFileSync(path.join(output, 'results.json'), JSON.stringify({ passed: checks.length, checks, errors }, null, 2));
    console.log(`DOSSIER FLOW UX: ${checks.length} checks passed.`);
  } finally {
    await browser.close();
    if (hosted) hosted.server.close();
  }
})().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
