const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const http = require('node:http');
const path = require('node:path');
const { randomUUID } = require('node:crypto');

const distRoot = path.resolve(__dirname, '../dist');
const output = path.resolve(__dirname, '../artifacts/commercial-ecosystem-ux');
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
    throw new Error('dist/index.html missing — run npm run build before running commercial-ecosystem-ux.cjs');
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

  const siteId = randomUUID();
  const tenantId = randomUUID();
  const buildingId = randomUUID();
  const spaceId = randomUUID();
  const leaseId = randomUUID();
  const unitId = randomUUID();
  const unit2Id = randomUUID();
  const bizId = randomUUID();
  const bizPendingApproveId = randomUUID();
  const licId = randomUUID();
  const docId = randomUUID();
  const taskId = randomUUID();
  const propId = randomUUID();
  const invId = randomUUID();
  const fitoutCancelledId = randomUUID();

  let currentActor = 'merchant';
  let voteCount = 18;
  let viewerSupported = false;
  let failComplianceQueueOnce = false;
  let failLeaseLedgerOnce = true;
  const pageErrors = [];
  const checks = [];
  const commands = [];
  let createBizAttempts = 0;
  const createBizKeys = [];
  let settledFitoutPayload = null;

  const check = (name, ok = true) => {
    assert.ok(ok, name);
    checks.push(name);
    console.log(`PASS ${name}`);
  };

  let browser;
  try {
    browser = await chromium.launch({ headless: true, channel: 'msedge' });
  } catch {
    browser = await chromium.launch({ headless: true });
  }

  const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: 'vi-VN' });
  const page = await context.newPage();
  page.on('pageerror', err => pageErrors.push(err.message));

  const businessFixture = () => ({
    id: bizId,
    version: 2,
    code: 'BIZ-W1-000001',
    building_id: buildingId,
    building_code: 'W1',
    building_name: 'Tòa W1',
    property_node_id: spaceId,
    property_node_code: 'SHOP-W1-G01',
    property_node_name: 'Shophouse G01',
    space_code: 'SHOP-W1-G01',
    brand_name: 'GreenFit Gym & Yoga',
    legal_name: 'Công ty TNHH Thể thao GreenFit',
    tax_code: '0109887766',
    category: 'GYM',
    description: 'Phòng tập thể hình và yoga chuẩn quốc tế ngay tầng 1 Tòa W1.',
    service_tags: ['gym', 'yoga'],
    operating_hours: { daily: '06:00-22:00' },
    open_state: 'OPEN_NOW',
    today_hours_label: '06:00-22:00',
    hotline: '0901234567',
    floor_label: 'Tầng 1 - Shophouse G01',
    wayfinding_note: 'Đi từ sảnh chính W1 rẽ phải 20m',
    resident_perk: 'Giảm 15% gói năm cho cư dân xuất trình thẻ căn hộ W1',
    directory_visible: true,
    directory_eligible_now: true,
    verified_badge: true,
    status: 'ACTIVE',
    max_staff_cards: 6,
    owner_account_id: currentActor === 'staff' ? null : randomUUID(),
    representative_name: 'Trần Minh Quân',
    representative_phone_masked: '090****567',
    applied_policy_version: 1,
    live_compliance: {
      is_compliant: true,
      required_permits: ['BUSINESS_REGISTRATION', 'FIRE_SAFETY_DOSSIER'],
      missing_or_invalid_permits: [],
    },
    licenses: [
      {
        id: licId,
        version: 1,
        license_type: 'BUSINESS_REGISTRATION',
        authority_kind: 'STATE_AUTHORITY',
        license_number: '0109887766',
        issuing_authority: 'Sở Tài chính',
        issued_on: '2026-01-10',
        effective_from: '2026-01-10',
        expires_on: '2028-01-10',
        verification_status: 'VERIFIED',
        ai_preflight_status: 'PASS_PREFLIGHT',
      },
    ],
    documents: [
      {
        id: docId,
        version: 1,
        title: 'Giấy chứng nhận ĐKKD GreenFit',
        original_name: 'dkkd-greenfit.pdf',
        doc_category: 'PERMIT',
        quarantined: false,
      },
    ],
    fitouts: [],
    staff_cards: [
      {
        id: randomUUID(),
        version: 1,
        card_code: 'MSC-W1-000001',
        staff_full_name: 'Lê Hoàng Nam',
        staff_role_title: 'Quản lý phòng tập',
        phone_masked: '091****888',
        access_areas: ['LOBBY_G', 'LOADING_BAY'],
        valid_from: '2026-01-01',
        valid_to: '2026-12-31',
        status: 'ACTIVE',
      },
    ],
    compliance_tasks: [],
    events: [],
  });

  const techApprovedFixture = () => ({
    ...businessFixture(),
    id: bizPendingApproveId,
    code: 'BIZ-W1-000002',
    brand_name: 'Bếp Xanh Bistro',
    legal_name: 'Công ty TNHH Bếp Xanh',
    category: 'FNB',
    status: 'TECH_APPROVED',
    commercial_reviewed_by_id: randomUUID(),
    technical_review_required: true,
    technical_review_status: 'APPROVED',
    technical_reviewed_by_id: randomUUID(),
    directory_eligible_now: false,
    verified_badge: false,
  });

  const proposalFixture = () => ({
    id: propId,
    version: 1,
    code: 'PROP-W1-000001',
    category: 'SUPERMARKET',
    title: 'Mở siêu thị thực phẩm hữu cơ tươi sống tại Tòa W1',
    description: 'Cư dân tòa W1 mong muốn có thêm siêu thị thực phẩm hữu cơ mở cửa từ 06:30 sáng.',
    preferred_hours_note: '06:30-22:00',
    target_building_id: buildingId,
    target_building_code: 'W1',
    target_building_name: 'Tòa W1',
    supported_units_count: voteCount,
    survey_threshold_units: 20,
    reached_survey_threshold: voteCount >= 20,
    progress_label: `${voteCount} căn hộ ủng hộ, mốc khảo sát 20 căn hộ`,
    viewer_unit_supported: viewerSupported,
    status: 'OPEN',
    staff_response_note: null,
    created_at: '2026-12-01T08:00:00Z',
  });

  await context.route('**/api/v1/**', async route => {
    const req = route.request();
    const url = new URL(req.url());
    const api = url.pathname.replace('/api/v1', '');
    const body = req.postData() ? JSON.parse(req.postData()) : null;
    if (req.method() !== 'GET') {
      commands.push({ api, method: req.method(), body });
    }
    const respond = (payload, status = 200) => route.fulfill({
      status,
      headers: { 'Content-Type': 'application/json', 'X-Correlation-ID': randomUUID() },
      body: JSON.stringify(payload),
    });

    if (api.startsWith('/portal/invitations/') && api.endsWith('/accept')) {
      return respond({ id: invId, status: 'USED', username: 'merchant_west' });
    }
    if (api === '/auth/login') {
      if (body?.username === 'resident_west') currentActor = 'resident';
      else if (body?.username === 'commercial_west') currentActor = 'staff';
      else if (body?.username === 'accountant_west') currentActor = 'accountant';
      else currentActor = 'merchant';
      return respond({ access_token: `tok-${currentActor}` });
    }
    if (api === '/auth/logout') return respond({ status: 'revoked' });
    if (api === '/auth/me') {
      if (currentActor === 'merchant') {
        return respond({
          account_id: randomUUID(),
          tenant_id: tenantId,
          username: 'merchant_west',
          full_name: 'Đối tác GreenFit',
          roles: ['merchant'],
          active_site_id: siteId,
          allowed_sites: [{ id: siteId, code: 'GC-WEST', name: 'GreenCity West' }],
        });
      }
      if (currentActor === 'resident') {
        return respond({
          account_id: randomUUID(),
          tenant_id: tenantId,
          username: 'resident_west',
          full_name: 'Nguyễn Văn An',
          roles: ['resident'],
          active_site_id: siteId,
          allowed_sites: [{ id: siteId, code: 'GC-WEST', name: 'GreenCity West' }],
          resident_person_id: randomUUID(),
          resident_unit_ids: [unitId, unit2Id],
        });
      }
      if (currentActor === 'accountant') {
        return respond({
          account_id: randomUUID(),
          tenant_id: tenantId,
          username: 'accountant_west',
          full_name: 'Phạm Minh Kế Toán',
          roles: ['accountant'],
          active_site_id: siteId,
          allowed_sites: [{ id: siteId, code: 'GC-WEST', name: 'GreenCity West' }],
        });
      }
      return respond({
        account_id: randomUUID(),
        tenant_id: tenantId,
        username: 'commercial_west',
        full_name: 'Lê Thu Hà',
        roles: ['director', 'commercial_manager'],
        active_site_id: siteId,
        allowed_sites: [{ id: siteId, code: 'GC-WEST', name: 'GreenCity West' }],
      });
    }

    if (api === '/ai/translate/options') {
      return respond({
        enabled: true,
        preferred_language: 'vi',
        supported_languages: [{ code: 'vi', label: 'Tiếng Việt' }, { code: 'en', label: 'English' }],
      });
    }
    if (api === '/portal/profile' || api === '/resident/profile') {
      return respond({
        selected_unit_id: unitId,
        units: [
          {
            id: unitId,
            unit_number: 'W1-1208',
            building_id: buildingId,
            building_name: 'Tòa W1',
            permissions: ['profile', 'requests', 'finance', 'payment', 'booking', 'parking', 'documents'],
          },
          {
            id: unit2Id,
            unit_number: 'W1-1506',
            building_id: buildingId,
            building_name: 'Tòa W1',
            permissions: ['profile', 'requests', 'finance', 'payment', 'booking', 'parking', 'documents'],
          },
        ],
        relationships: [
          { unit_id: unitId, relationship_type: 'owner', is_active: true },
          { unit_id: unit2Id, relationship_type: 'owner', is_active: true },
        ],
      });
    }
    if (api === '/resident/options') {
      return respond({
        units: [
          { id: unitId, unit_number: 'W1-1208', building_id: buildingId },
          { id: unit2Id, unit_number: 'W1-1506', building_id: buildingId },
        ],
        categories: [],
      });
    }
    if (api === '/resident/notifications' || api === '/notifications') return respond({ items: [], unread_count: 0 });
    if (api === '/resident/service-requests' || api === '/service-requests') return respond({ items: [], total: 0, page: 1, page_size: 20 });
    if (api.startsWith('/resident/billing/summary')) return respond({ total_due_vnd: 0, overdue_vnd: 0, unallocated_vnd: 0 });
    if (api.startsWith('/resident/billing/')) return respond({ items: [] });

    if (api === '/resident/businesses/recommendations') {
      return respond({
        items: [{ ...businessFixture(), recommendation_reasons: ['Cùng tòa nhà W1', 'Đang mở cửa (06:00-22:00)', 'Có ưu đãi riêng cho cư dân'] }],
      });
    }
    if (api === '/resident/businesses') return respond({ items: [businessFixture()] });
    if (api === `/resident/businesses/${bizId}`) return respond(businessFixture());
    if (api === '/resident/amenity-proposals') return respond({ items: [proposalFixture()] });
    if (api === `/resident/amenity-proposals/${propId}/votes`) {
      voteCount += 1;
      viewerSupported = true;
      return respond(proposalFixture());
    }
    if (api === `/resident/amenity-proposals/${propId}/votes/withdraw`) {
      voteCount -= 1;
      viewerSupported = false;
      return respond(proposalFixture());
    }

    if (api === '/commercial/options') {
      return respond({
        buildings: [{ id: buildingId, code: 'W1', name: 'Tòa W1' }],
        commercial_spaces: [{ id: spaceId, building_id: buildingId, building_code: 'W1', code: 'SHOP-W1-G01', name: 'Shophouse G01' }],
        commercial_leases: [{ id: leaseId, building_id: buildingId, title: 'HĐ thuê G01', contract_number: 'HD-TM-2026-01', legal_reference: '0109887766' }],
      });
    }
    if (api === '/commercial/businesses' && req.method() === 'POST') {
      createBizAttempts += 1;
      createBizKeys.push(req.headers()['idempotency-key'] || '');
      if (createBizAttempts === 1) {
        return respond({ error: { code: 'ERR-TIMEOUT', message: 'Tạm thời gián đoạn mạng, vui lòng thử lại.' } }, 503);
      }
      return respond({ ...businessFixture(), id: randomUUID(), code: 'BIZ-W1-000099', brand_name: body.brand_name }, 201);
    }
    if (api === '/commercial/businesses') {
      return respond({ items: currentActor === 'staff' ? [businessFixture(), techApprovedFixture()] : [businessFixture()] });
    }
    if (api === `/commercial/fitouts/${fitoutCancelledId}/actions` && req.method() === 'POST') {
      settledFitoutPayload = body;
      return respond({
        id: fitoutCancelledId,
        version: 3,
        code: 'FIT-W1-000009',
        status: 'DEPOSIT_SETTLED',
        deposit_paid_vnd: 15000000,
        deposit_deducted_vnd: body.deposit_deducted_vnd,
        deposit_refunded_vnd: body.deposit_refunded_vnd,
        deposit_reference: body.deposit_reference,
      });
    }
    if (api === `/commercial/businesses/${bizId}`) return respond(businessFixture());
    if (api === `/commercial/businesses/${bizPendingApproveId}`) return respond(techApprovedFixture());
    if (api === `/commercial/businesses/${bizId}/lease-ledger`) {
      if (failLeaseLedgerOnce) {
        failLeaseLedgerOnce = false;
        return respond({ error: { code: 'ERR-UPSTREAM', message: 'Dịch vụ sổ công nợ mặt bằng tạm thời không phản hồi.' } }, 503);
      }
      return respond({
        business_id: bizId,
        lease: { id: leaseId, title: 'HĐ thuê G01', contract_number: 'HD-TM-2026-01', starts_on: '2026-01-01', ends_on: '2028-12-31', party_name: 'Công ty TNHH Thể thao GreenFit' },
        ledger_items: [{ id: randomUUID(), period_label: '2026-12', kind: 'RENT', amount_vnd: 45000000, received_vnd: 45000000, status: 'PAID' }],
        totals: { amount_vnd: 45000000, received_vnd: 45000000, outstanding_vnd: 0 },
      });
    }
    if (api === `/commercial/licenses/${licId}/preflight`) {
      return respond({ preflight_status: 'PASS_PREFLIGHT', findings: ['Số hiệu và thời hạn khớp chứng từ scan'] });
    }
    if (api === `/commercial/businesses/${bizId}/invitations`) {
      return respond({
        invitation: { id: invId, status: 'PENDING', version: 1, expires_at: '2026-12-09T12:00:00Z' },
        activation_token: 'COUNTER_ONE_TIME_TOKEN_1234567890ABCDEF',
        delivery_channel: 'COUNTER',
      }, 201);
    }
    if (api === '/commercial/compliance-tasks') {
      if (failComplianceQueueOnce) {
        return respond({ error: { code: 'ERR-UPSTREAM', message: 'Không thể truy vấn hàng đợi tuân thủ từ máy chủ.' } }, 503);
      }
      return respond({
        items: [{ id: taskId, version: 1, business_id: bizId, kind: 'EXPIRED_PERMIT_REVIEW', trigger_date: '2026-12-06', due_at: '2026-12-07T08:00:00Z', status: 'OPEN' }],
      });
    }
    if (api === '/commercial/fitouts') {
      return respond({
        items: [{
          id: fitoutCancelledId,
          version: 2,
          code: 'FIT-W1-000009',
          business_id: bizId,
          work_type: 'SIGNAGE',
          title: 'Thi công bảng hiệu đã hủy cần hoàn cọc',
          scope_summary: 'Hồ sơ đã thu cọc 15 triệu nhưng hủy trước khởi công',
          contractor_name: 'Nhà thầu Z',
          contractor_contact: '0908111222',
          starts_on: '2026-12-10',
          ends_on: '2026-12-15',
          deposit_required_vnd: 15000000,
          deposit_paid_vnd: 15000000,
          deposit_refunded_vnd: 0,
          deposit_deducted_vnd: 0,
          status: 'CANCELLED',
        }],
      });
    }
    if (api === '/commercial/staff-cards' || api === '/commercial/policies') {
      return respond({ items: [] });
    }
    if (api === '/commercial/amenity-proposals') return respond({ items: [proposalFixture()] });
    if (api === '/commercial/amenity-proposals/ai-summary') {
      return respond({
        mode: 'RULES',
        proposal_count: 3,
        summary_text: 'Tổng hợp ẩn danh 3 đề xuất: Nhóm Siêu thị thực phẩm hữu cơ tại Tòa W1 dẫn đầu với 18 căn hộ ủng hộ.',
      });
    }
    if (api === '/staff/overview') {
      return respond({
        role: url.searchParams.get('role') || 'director',
        as_of: '2026-12-06T07:00:00Z',
        queues: { billing_review: 0, finance_review: 0, fee_publication: 0, outstanding_debt: 0 },
        team: [],
        productivity: Array.from({ length: 7 }, (_, i) => ({ date: `2026-12-0${i + 1}`, counts: {} })),
        previous_productivity: {},
      });
    }
    if (api.startsWith('/staff/overview/queues/')) {
      const qKey = api.split('/').at(-1);
      return respond({
        key: qKey,
        items: [],
        total: 0,
        page: Number(url.searchParams.get('page') || 1),
        page_size: 10,
      });
    }
    return respond({ items: [] });
  });

  try {
    // 1. Counter Invitation Activation on StaffLogin
    await page.goto(baseUrl);
    await page.getByRole('button', { name: 'Kích hoạt tài khoản kinh doanh' }).click();
    await page.getByLabel('Mã phiếu lời mời kinh doanh').fill(invId);
    await page.getByLabel('Mã kích hoạt nhận tại quầy').fill('COUNTER_ONE_TIME_TOKEN_1234567890ABCDEF');
    await page.getByLabel('Mật khẩu mới').fill('StrongMerchant!2026');
    await page.getByLabel('Nhập lại mật khẩu').fill('StrongMerchant!2026');
    await page.locator('form button[type="submit"]').click();
    await page.getByText(/Đã kích hoạt tài khoản kinh doanh và liên kết cơ sở thành công/).waitFor();
    check('1. Counter invitation activation submits token & password cleanly');

    // 2. MerchantPortalView isolation & desktop/mobile UX
    await page.getByRole('button', { name: 'Quay lại đăng nhập' }).click();
    await page.getByLabel('Tên đăng nhập').fill('merchant_west');
    await page.getByLabel('Mật khẩu').fill('StrongMerchant!2026');
    await page.getByRole('button', { name: 'Đăng nhập', exact: true }).click();
    await page.locator('[data-portal="merchant"]').waitFor();
    check('2a. Merchant routes strictly to isolated MerchantPortalView without staff sidebar', await page.locator('.desktop-sidebar').count() === 0);
    const leaseSection = page.getByRole('region', { name: 'Hợp đồng thuê & Sổ công nợ mặt bằng' });
    await leaseSection.getByText('Chưa tải được sổ công nợ').waitFor();
    assert.equal(await leaseSection.getByText(/chưa gắn hợp đồng thuê/i).count(), 0, 'Must NOT claim no lease when ledger load failed');
    check('2a2. Failed lease-ledger load shows explicit error alert with Retry instead of claiming no lease');
    await leaseSection.getByRole('button', { name: 'Thử lại' }).click();
    await page.getByText('HD-TM-2026-01').waitFor();
    check('2b. Merchant retries lease-ledger and sees linked commercial lease and ledger summary');
    const merchantLayout = await page.evaluate(() => {
      const wrap = document.querySelector('.merchant-page');
      const card = document.querySelector('.merchant-page .surface.portal-stack');
      const badge = document.querySelector('.merchant-page .badge');
      const checkbox = document.querySelector('.merchant-page input[type="checkbox"]');
      const ws = wrap ? getComputedStyle(wrap) : null;
      const cs = card ? getComputedStyle(card) : null;
      const bs = badge ? getComputedStyle(badge) : null;
      const cbRect = checkbox ? checkbox.getBoundingClientRect() : null;
      return {
        pagePadLeft: ws ? parseFloat(ws.paddingLeft) : 0,
        cardPadTop: cs ? parseFloat(cs.paddingTop) : 0,
        cardGap: cs ? parseFloat(cs.rowGap) : 0,
        badgePadLeft: bs ? parseFloat(bs.paddingLeft) : 0,
        checkboxWidth: cbRect ? cbRect.width : 999,
      };
    });
    assert.ok(
      merchantLayout.pagePadLeft >= 20
      && merchantLayout.cardPadTop >= 18
      && merchantLayout.cardGap >= 14
      && merchantLayout.badgePadLeft >= 10
      && merchantLayout.checkboxWidth <= 24,
      `MerchantPortalView spacing regression: ${JSON.stringify(merchantLayout)}`,
    );
    check('2b1. MerchantPortalView cards, badges, and inline checkbox have comfortable readable spacing');
    await page.screenshot({ path: path.join(output, 'merchant-overview-1440.png'), fullPage: true });
    await page.getByRole('tab', { name: /Giấy phép & Chứng từ/ }).click();
    // P1-2: Merchant license/renewal submit button is disabled until an evidence document is selected!
    const licSubmitBtn = page.getByRole('button', { name: 'Gửi hồ sơ giấy phép' });
    assert.equal(await licSubmitBtn.isDisabled(), true, 'Merchant license submit must stay disabled without document');
    await page.getByLabel('Đính kèm chứng từ đã tải (bắt buộc)').selectOption(docId);
    assert.equal(await licSubmitBtn.isDisabled(), false, 'Merchant license submit enables after selecting document');
    check('2b2. Merchant cannot submit license/renewal without attaching evidence document (P1-2)');
    await page.getByRole('button', { name: 'Kiểm tra trước bằng AI' }).click();
    await page.getByText(/Số hiệu và thời hạn khớp chứng từ scan/).waitFor();
    check('2c. Merchant runs AI OCR license preflight');
    for (const width of [390, 320]) {
      await page.setViewportSize({ width, height: 844 });
      const logout = page.getByRole('button', { name: 'Đăng xuất', exact: true });
      const bounds = await logout.boundingBox();
      check(`2d. MerchantPortalView and sign-out fit ${width}px`, Boolean(bounds && bounds.x >= 0 && bounds.x + bounds.width <= width)
        && await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));
    }
    await page.getByRole('button', { name: 'Đăng xuất', exact: true }).click();
    await page.getByRole('heading', { name: 'Đăng nhập GreenCity' }).waitFor();
    check('2e. Merchant can sign out on a narrow phone viewport');
    await page.setViewportSize({ width: 1440, height: 900 });

    // 3. ResidentPortalView Commercial Recommendations + Household Voting + UX-1 checks
    await page.getByLabel('Tên đăng nhập').fill('resident_west');
    await page.getByLabel('Mật khẩu').fill('Resident!2026');
    await page.getByRole('button', { name: 'Đăng nhập', exact: true }).click();
    await page.getByRole('tab', { name: 'Tiện ích & Cửa hàng' }).click();
    await page.getByText('GreenFit Gym & Yoga').first().waitFor();
    check('3a. Resident sees contextual recommendation & verified store in Tiện ích & Cửa hàng');
    await page.getByRole('tab', { name: /Đề xuất & Bình chọn tiện ích/ }).click();
    await page.getByText('18 căn hộ ủng hộ, mốc khảo sát 20 căn hộ').waitFor();
    check('3b. Resident proposal displays exact household survey progress copy');

    // UX-1a: Switching unit while drafting a proposal MUST keep user on proposals tab & preserve draft!
    await page.getByRole('button', { name: 'Đề xuất tiện ích mới' }).click();
    await page.getByLabel('Tiêu đề đề xuất').fill('Mở nhà thuốc GPP trực đêm Tòa W1');
    await page.getByLabel('Mô tả nhu cầu thực tế của cư dân').fill('Rất cần nhà thuốc đạt chuẩn mở cửa đến 23h cho gia đình có trẻ nhỏ.');
    await page.getByLabel('Căn hộ đại diện bình chọn').selectOption(unit2Id);
    assert.equal(await page.getByLabel('Tiêu đề đề xuất').inputValue(), 'Mở nhà thuốc GPP trực đêm Tòa W1');
    assert.equal(await page.getByLabel('Mô tả nhu cầu thực tế của cư dân').inputValue(), 'Rất cần nhà thuốc đạt chuẩn mở cửa đến 23h cho gia đình có trẻ nhỏ.');
    await page.getByLabel('Căn hộ đang xem').selectOption(unitId);
    assert.equal(await page.getByLabel('Tiêu đề đề xuất').inputValue(), 'Mở nhà thuốc GPP trực đêm Tòa W1');
    await page.getByRole('button', { name: 'Ẩn biểu mẫu đề xuất' }).click();
    check('3b2. Switching resident unit keeps Proposals tab active and preserves entered proposal draft (UX-1)');

    // UX-1b: On 320px viewport, GreenAssistant floating launcher must NOT cover/block the Vote button!
    await page.setViewportSize({ width: 320, height: 568 });
    const voteBtn320 = page.getByRole('button', { name: /Ủng hộ cho căn W1-1208/ });
    await voteBtn320.scrollIntoViewIfNeeded();
    await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
    const overlap320 = await page.evaluate(() => {
      const btn = [...document.querySelectorAll('button')].find(el => /Ủng hộ cho căn/.test(el.textContent || ''));
      const launcher = document.querySelector('.assistant-launcher');
      if (!btn || !launcher) return { ok: false, reason: 'missing element' };
      const b = btn.getBoundingClientRect();
      const l = launcher.getBoundingClientRect();
      const intersects = !(b.right <= l.left || b.left >= l.right || b.bottom <= l.top || b.top >= l.bottom);
      const midY = b.top + b.height / 2;
      const sampleXs = [b.left + 8, b.left + b.width / 2, b.right - 8];
      const blockedPoints = sampleXs.filter(x => {
        const hit = document.elementFromPoint(x, midY);
        return !hit || !btn.contains(hit);
      });
      return { ok: !intersects && blockedPoints.length === 0, intersects, blockedPoints: blockedPoints.length, b, l };
    });
    assert.equal(overlap320.ok, true, `GreenAssistant overlaps vote button on 320px: ${JSON.stringify(overlap320)}`);
    await voteBtn320.click();
    await page.getByText('19 căn hộ ủng hộ, mốc khảo sát 20 căn hộ', { exact: true }).waitFor();
    await page.getByRole('button', { name: /Rút ủng hộ của căn/ }).click();
    await page.getByText('18 căn hộ ủng hộ, mốc khảo sát 20 căn hộ', { exact: true }).waitFor();
    check('3c. Resident household vote button on 320px is unobstructed by GreenAssistant and casts/withdraws accurately (UX-1)');
    await page.setViewportSize({ width: 390, height: 844 });
    check('3d. Resident commercial panel fits 390px mobile viewport', await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.getByRole('button', { name: 'Đăng xuất' }).click();

    // 4. Staff CommercialDesktopView (UX-2, P1-1, P2-1)
    await page.getByLabel('Tên đăng nhập').fill('commercial_west');
    await page.getByLabel('Mật khẩu').fill('Commercial!2026');
    await page.getByRole('button', { name: 'Đăng nhập', exact: true }).click();
    await page.getByRole('navigation', { name: 'Điều hướng chính' }).getByRole('button', { name: 'Kinh doanh & Mặt bằng' }).click();
    await page.locator('[data-workspace="commercial"]').waitFor();

    // UX-2: Selected dossier renders FIRST above the fold; creation form is collapsed behind 'Tiếp nhận hồ sơ mới'
    const dossierCard = page.getByTestId('selected-commercial-dossier');
    await dossierCard.waitFor();
    const dossierBox = await dossierCard.boundingBox();
    assert.ok(dossierBox && dossierBox.y < 520, `Expected selected dossier above the fold, got y=${dossierBox?.y}`);
    assert.equal(await page.getByTestId('create-commercial-business-form').count(), 0);
    check('4. Selected commercial dossier appears first above the fold with creation form collapsed (UX-2)');
    const staffLayout = await page.evaluate(() => {
      const stack = document.querySelector('[data-workspace="commercial"]');
      const card = document.querySelector('[data-testid="selected-commercial-dossier"]');
      const badge = card?.querySelector('.badge');
      const selectEl = document.querySelector('[data-workspace="commercial"] select');
      const ss = stack ? getComputedStyle(stack) : null;
      const cs = card ? getComputedStyle(card) : null;
      const bs = badge ? getComputedStyle(badge) : null;
      const selRect = selectEl ? selectEl.getBoundingClientRect() : null;
      return {
        pageGap: ss ? parseFloat(ss.rowGap) : 0,
        cardPadTop: cs ? parseFloat(cs.paddingTop) : 0,
        cardGap: cs ? parseFloat(cs.rowGap) : 0,
        badgePadLeft: bs ? parseFloat(bs.paddingLeft) : 0,
        selectHeight: selRect ? selRect.height : 0,
      };
    });
    assert.ok(
      staffLayout.pageGap >= 16
      && staffLayout.cardPadTop >= 18
      && staffLayout.cardGap >= 14
      && staffLayout.badgePadLeft >= 10
      && staffLayout.selectHeight >= 38,
      `CommercialDesktopView spacing regression: ${JSON.stringify(staffLayout)}`,
    );
    check('4.1. CommercialDesktopView sections, inputs, and status badges have clear spacing and breathing room');
    await page.screenshot({ path: path.join(output, 'commercial-desktop-1440.png'), fullPage: true });

    await page.getByLabel('Tên đăng nhập cấp cho đơn vị').fill('merchant_new01');
    await page.getByRole('button', { name: 'Cấp mã mời kích hoạt tại quầy' }).click();
    await page.getByTestId('counter-invitation-slip').waitFor();
    check('4a. Commercial manager issues 1-time counter invitation slip ([FM-0404])');
    await page.getByLabel('Cơ sở kinh doanh đang chọn').selectOption(bizPendingApproveId);
    await page.getByRole('button', { name: 'Giám đốc phê duyệt hoạt động (ACTIVE)' }).waitFor();
    check('4a2. Director sees APPROVE button immediately when business status is TECH_APPROVED (P1-4)');
    check('4a3. Director does NOT see TECH_APPROVE button due to strict technical_lead SoD (P1-3)', await page.getByRole('button', { name: 'Chấp thuận kỹ thuật MEP / PCCC' }).count() === 0);

    // P2-1 + UX-2: Expand 'Tiếp nhận hồ sơ mới' and verify retry reuses exact Idempotency-Key!
    await page.getByTestId('toggle-create-biz-btn').click();
    await page.getByTestId('create-commercial-business-form').waitFor();
    await page.getByLabel('Tên thương hiệu biển hiệu').fill('Retry Safe Cafe');
    await page.getByLabel('Tên pháp nhân / Hộ kinh doanh').fill('Công ty Retry Safe');
    await page.getByLabel('Mã số thuế / Số ĐKKD').fill('0109988112');
    await page.getByLabel('Người đại diện đối chiếu tại quầy').fill('Nguyễn Retry');
    await page.getByLabel('Điện thoại người đại diện').fill('0909111222');
    await page.getByLabel('Số giấy tờ đối chiếu gốc').fill('0109988112');
    await page.getByRole('button', { name: 'Tạo hồ sơ cơ sở kinh doanh' }).click();
    await page.locator('[data-workspace="commercial"] [role="alert"]').first().waitFor();
    await page.getByRole('button', { name: 'Tạo hồ sơ cơ sở kinh doanh' }).click();
    await page.getByText(/Đã tạo hồ sơ cơ sở BIZ-W1-000099/).first().waitFor();
    assert.equal(createBizKeys.length, 2);
    assert.ok(createBizKeys[0].length >= 8 && createBizKeys[0] === createBizKeys[1], `Expected matching retry Idempotency-Key, got ${JSON.stringify(createBizKeys)}`);
    check('4a4. Opening Tiếp nhận hồ sơ mới and retrying after 503 reuses exact Idempotency-Key (UX-2 + P2-1)');

    // P1-1: Queue load error displays an explicit alert instead of fake empty-state text!
    failComplianceQueueOnce = true;
    await page.getByRole('button', { name: 'Làm mới' }).click();
    await page.locator('[data-commercial-tab="compliance"]').click();
    await page.getByTestId('commercial-queue-error').waitFor();
    assert.equal(await page.getByText('Hiện không có cơ sở nào tồn đọng trong hàng đợi chờ đình chỉ.').count(), 0);
    check('4b0. Failed compliance queue load shows explicit error alert instead of empty state (P1-1)');
    failComplianceQueueOnce = false;
    await page.getByTestId('commercial-queue-error').getByRole('button', { name: 'Thử tải lại' }).click();
    await page.getByRole('button', { name: 'Phê duyệt đình chỉ (SUSPEND)' }).waitFor();
    check('4b. Retrying failed queue recovers and displays open expired-permit suspension task');

    await page.locator('[data-commercial-tab="proposals"]').click();
    await page.getByText(/Tổng hợp ẩn danh 3 đề xuất/).waitFor();
    await page.getByText(/18 căn hộ ủng hộ, mốc khảo sát 20 căn hộ/).waitFor();
    check('4c. Staff sees privacy-safe AI demand summary and household vote progress');
    await page.setViewportSize({ width: 390, height: 844 });
    check('4d. Staff CommercialDesktopView fits 390px mobile viewport', await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.getByRole('button', { name: 'Đăng xuất' }).click();
    await page.getByRole('dialog', { name: 'Đăng xuất GreenCity?' }).getByRole('button', { name: 'Đăng xuất' }).click();

    // 5. Accountant-only CommercialDesktopView (UX-3 + P1-3)
    await page.getByLabel('Tên đăng nhập').fill('accountant_west');
    await page.getByLabel('Mật khẩu').fill('Accountant!2026');
    await page.getByRole('button', { name: 'Đăng nhập', exact: true }).click();
    await page.getByRole('navigation', { name: 'Điều hướng chính' }).getByRole('button', { name: 'Kinh doanh & Mặt bằng' }).click();
    await page.locator('[data-workspace="commercial"]').waitFor();
    assert.equal(await page.locator('[data-commercial-tab="fitouts"]').getAttribute('aria-selected'), 'true');
    check('5a. Accountant opens directly on Thi công & Tiền cọc tab (UX-3)');

    const settleForm = page.getByTestId(`fitout-settle-form-${fitoutCancelledId}`);
    await settleForm.waitFor();
    const settleSubmitBtn = settleForm.getByRole('button', { name: 'Hoàn trả / quyết toán cọc hồ sơ hủy' });
    // P1-3: Reference starts empty (NOT auto-generated!) and submit stays disabled until a real voucher is entered
    assert.equal(await settleForm.getByLabel('Mã chứng từ / phiếu chi quyết toán').inputValue(), '');
    assert.equal(await settleSubmitBtn.isDisabled(), true, 'Settlement submit must remain disabled without voucher code');
    await settleForm.getByLabel('Số tiền khấu trừ (VND)').fill('3000000');
    assert.equal(await settleForm.getByLabel('Số tiền hoàn trả (VND)').inputValue(), '12000000');
    await settleForm.getByTestId(`fitout-deducted-preview-${fitoutCancelledId}`).getByText('3.000.000 đồng').waitFor();
    await settleForm.getByTestId(`fitout-refunded-preview-${fitoutCancelledId}`).getByText('12.000.000 đồng').waitFor();
    check('5b. Settlement form displays formatted Vietnamese VND previews (3.000.000 đồng / 12.000.000 đồng) and blocks empty voucher (UX-3 + P1-3)');

    await settleForm.getByLabel('Mã chứng từ / phiếu chi quyết toán').fill('PC-FIT-99');
    assert.equal(await settleSubmitBtn.isDisabled(), false);
    await settleSubmitBtn.click();
    await page.getByText(/Đã cập nhật hồ sơ thi công FIT-W1-000009/).first().waitFor();
    assert.equal(settledFitoutPayload?.deposit_deducted_vnd, 3000000);
    assert.equal(settledFitoutPayload?.deposit_refunded_vnd, 12000000);
    assert.equal(settledFitoutPayload?.deposit_reference, 'PC-FIT-99');
    check('5c. Accountant submits partial deduction/refund with explicit voucher code cleanly');

    assert.deepEqual(pageErrors, [], `Unexpected page errors: ${pageErrors.join('; ')}`);
    check('6. Zero browser pageerror exceptions across all portals');
    console.log(`COMMERCIAL ECOSYSTEM UX: ${checks.length} checks passed.`);
  } finally {
    await context.close();
    await browser.close();
    if (hosted?.server) {
      await new Promise(resolve => hosted.server.close(resolve));
    }
  }
})().catch(err => {
  console.error(err);
  process.exitCode = 1;
});
