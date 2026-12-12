const assert = require('node:assert/strict');
const { randomUUID } = require('node:crypto');
const fs = require('node:fs');
const http = require('node:http');
const path = require('node:path');
const { chromium } = require('playwright');

const DIST_DIR = path.resolve(__dirname, '../dist');
const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'application/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.gif': 'image/gif',
  '.jpg': 'image/jpeg',
  '.webp': 'image/webp',
  '.json': 'application/json; charset=utf-8',
  '.woff2': 'font/woff2',
};

function startDistServer() {
  return new Promise(resolve => {
    const server = http.createServer((req, res) => {
      const cleanPath = decodeURIComponent((req.url || '/').split('?')[0]);
      const candidate = path.resolve(DIST_DIR, `.${cleanPath}`);
      const target = candidate.startsWith(DIST_DIR) && fs.existsSync(candidate) && fs.statSync(candidate).isFile()
        ? candidate
        : path.join(DIST_DIR, 'index.html');
      const ext = path.extname(target).toLowerCase();
      res.writeHead(200, { 'Content-Type': MIME[ext] || 'application/octet-stream' });
      fs.createReadStream(target).pipe(res);
    });
    server.listen(0, '127.0.0.1', () => {
      const address = server.address();
      resolve({ server, url: `http://127.0.0.1:${address.port}/` });
    });
  });
}

async function inspectFocusObstruction(page) {
  return page.evaluate(() => {
    const el = document.activeElement;
    if (!el || el === document.body || el === document.documentElement) return { skipped: true };
    if (el.closest('.green-assistant')) return { skipped: true, reason: 'inside-assistant' };
    const rect = el.getBoundingClientRect();
    if (rect.width === 0 || rect.height === 0) return { skipped: true, reason: 'zero-rect' };
    const activeDialog = el.closest('dialog[open]');
    const label = (el.getAttribute('aria-label') || el.textContent || el.tagName).trim().slice(0, 60);
    const viewW = window.innerWidth;
    const viewH = window.innerHeight;

    const fixedOrStickyHits = [];
    const points = [
      [rect.left + Math.min(8, rect.width / 2), rect.top + Math.min(8, rect.height / 2)],
      [rect.left + rect.width / 2, rect.top + rect.height / 2],
      [rect.right - Math.min(8, rect.width / 2), rect.bottom - Math.min(8, rect.height / 2)],
      [rect.left + Math.min(8, rect.width / 2), rect.bottom - Math.min(8, rect.height / 2)],
      [rect.right - Math.min(8, rect.width / 2), rect.top + Math.min(8, rect.height / 2)],
    ];

    const findOverlayAncestor = node => {
      let cursor = node;
      while (cursor && cursor !== document.body && cursor.nodeType === 1) {
        const style = getComputedStyle(cursor);
        if ((style.position === 'fixed' || style.position === 'sticky')
          && style.pointerEvents !== 'none'
          && style.visibility !== 'hidden'
          && style.display !== 'none') {
          return cursor;
        }
        cursor = cursor.parentElement;
      }
      return null;
    };

    for (const [x, y] of points) {
      if (x < 0 || y < 0 || x >= viewW || y >= viewH) continue;
      for (const hit of document.elementsFromPoint(x, y)) {
        if (hit === el || el.contains(hit)) break;
        const overlay = findOverlayAncestor(hit);
        if (!overlay || overlay.contains(el) || el.contains(overlay)) continue;
        if (activeDialog && !activeDialog.contains(overlay)) continue;
        fixedOrStickyHits.push(overlay.className || overlay.tagName);
      }
    }

    const bounds = activeDialog ? activeDialog.getBoundingClientRect() : { top: 0, bottom: viewH };
    const outOfView = rect.bottom < bounds.top + 1 || rect.top > bounds.bottom - 1;
    return {
      skipped: false,
      tag: el.tagName,
      label,
      rect: { top: Math.round(rect.top), bottom: Math.round(rect.bottom), left: Math.round(rect.left), right: Math.round(rect.right) },
      outOfView,
      obstructedBy: [...new Set(fixedOrStickyHits)],
      overflowX: document.documentElement.scrollWidth > window.innerWidth,
    };
  });
}

(async () => {
  const { server, url: baseUrl } = await startDistServer();
  const browser = await chromium.launch({ headless: true, channel: 'msedge' });
  const checks = [];
  const check = (name, ok) => {
    assert.ok(ok, `FAILED: ${name}`);
    checks.push(name);
    console.log(`PASS: ${name}`);
  };

  try {
    const siteId = randomUUID();
    const tenantId = randomUUID();
    const buildingId = randomUUID();
    const unitId = randomUUID();
    const categoryId = randomUUID();
    const cskhId = randomUUID();
    const residentId = randomUUID();
    const reqOverdueId = randomUUID();
    const reqUrgentId = randomUUID();
    const reqBothId = randomUUID();
    const reqNoDeadlineId = randomUUID();
    const reqWaitingId = randomUUID();
    const reqInProgressId = randomUUID();
    const asOf = '2026-12-08T10:00:00Z';

    const requestsById = {
      [reqOverdueId]: {
        id: reqOverdueId, code: 'PA-QH-001', title: 'Rò rỉ ống nước tầng 4 cần xử lý ngay',
        description: 'Nước chảy xuống hành lang trước cửa thang máy.',
        tenant_id: tenantId, site_id: siteId, building_id: buildingId, unit_id: unitId,
        category_id: categoryId, owner_account_id: cskhId, linked_request_id: null,
        status: 'NEW', priority: 'MEDIUM', version: 1,
        created_at: '2026-12-07T02:00:00Z', updated_at: '2026-12-08T02:00:00Z',
        sla_started_at: '2026-12-07T02:00:00Z', sla_deadline: '2026-12-08T06:00:00Z',
        sla_paused: false, attention_signals: [],
      },
      [reqNoDeadlineId]: {
        id: reqNoDeadlineId, code: 'PA-NO-SLA', title: 'Góp ý lắp thêm gương sảnh thang máy',
        description: 'Đề xuất bổ sung gương ở sảnh tầng trệt.',
        tenant_id: tenantId, site_id: siteId, building_id: buildingId, unit_id: unitId,
        category_id: categoryId, owner_account_id: cskhId, linked_request_id: null,
        status: 'NEW', priority: 'LOW', version: 1,
        created_at: '2026-12-08T01:00:00Z', updated_at: '2026-12-08T01:30:00Z',
        sla_started_at: '2026-12-08T01:00:00Z', sla_deadline: '',
        sla_paused: false, attention_signals: [],
      },
      [reqWaitingId]: {
        id: reqWaitingId, code: 'PA-BS-009', title: 'Rò rỉ nước dưới chậu rửa bếp',
        description: 'Ống xả nhỏ giọt liên tục.',
        tenant_id: tenantId, site_id: siteId, building_id: buildingId, unit_id: unitId,
        category_id: categoryId, owner_account_id: cskhId, linked_request_id: null,
        status: 'WAITING_INFO', priority: 'HIGH', version: 2,
        created_at: '2026-12-07T04:00:00Z', updated_at: '2026-12-08T03:00:00Z',
        sla_started_at: '2026-12-07T04:00:00Z', sla_deadline: '2026-12-09T04:00:00Z',
        sla_breached_at: null, resolved_at: null, closed_at: null, sla_paused: true,
      },
      [reqInProgressId]: {
        id: reqInProgressId, code: 'PA-KT-010', title: 'Bóng đèn hành lang tầng 6 nhấp nháy',
        description: 'Đèn nhấp nháy từ tối qua.',
        tenant_id: tenantId, site_id: siteId, building_id: buildingId, unit_id: unitId,
        category_id: categoryId, owner_account_id: cskhId, linked_request_id: null,
        status: 'IN_PROGRESS', technical_stage: 'PROCESSING', priority: 'MEDIUM', version: 3,
        created_at: '2026-12-07T08:00:00Z', updated_at: '2026-12-08T05:00:00Z',
        sla_started_at: '2026-12-07T08:00:00Z', sla_deadline: '',
        sla_breached_at: null, resolved_at: null, closed_at: null, sla_paused: false,
      },
    };

    const setupContext = async roleMode => {
      const context = await browser.newContext({ viewport: { width: 360, height: 800 } });
      await context.route('**/api/v1/**', async route => {
        const req = route.request();
        const parsed = new URL(req.url());
        const p = parsed.pathname.replace(/^\/api\/v1/, '');
        const headers = { 'Content-Type': 'application/json', 'X-Correlation-ID': randomUUID() };
        const ok = (body, status = 200) => route.fulfill({ status, headers, body: JSON.stringify(body) });

        if (p === '/auth/login') return ok({ access_token: `token-${roleMode}` });
        if (p === '/auth/me') {
          if (roleMode === 'cskh') {
            return ok({
              account_id: cskhId, tenant_id: randomUUID(), username: 'cskh.mobile', full_name: 'Chuyên viên CSKH A',
              roles: ['cskh'], active_site_id: siteId,
              allowed_sites: [{ id: siteId, code: 'GC', name: 'GreenCity Central' }],
            });
          }
          return ok({
            account_id: residentId, tenant_id: tenantId, username: 'resident.mobile', full_name: 'Cư dân A-101',
            roles: ['resident'], active_site_id: siteId,
            allowed_sites: [{ id: siteId, code: 'GC', name: 'GreenCity Central' }],
            resident_person_id: residentId, resident_unit_ids: [unitId],
          });
        }
        if (p === '/notifications') return ok({ items: [], unread_count: 0 });
        if (p === '/staff/overview') {
          return ok({
            role: 'cskh',
            as_of: asOf,
            buildings: [{ id: buildingId, code: 'A', name: 'Tòa A' }],
            building_id: null,
            queues: {
              request_attention: 3,
              new_requests: 2,
              request_recheck: 0,
              request_complaint: 0,
              request_followup: 0,
              portal_dossiers: 1,
              parcels_pending: 1,
              resident_review: 0,
              cleaning_rework: 1,
            },
            priority_items: [
              {
                id: reqOverdueId, target_id: reqOverdueId, queue_key: 'request_attention',
                title: requestsById[reqOverdueId].title, reference: 'PA-QH-001', building: 'Tòa A', building_id: buildingId,
                status: 'NEW', urgency: 'critical', priority: 'MEDIUM',
                since: '2026-12-07T02:00:00Z', due_at: '2026-12-08T06:00:00Z',
                reason: 'Đã quá hạn xử lý cam kết',
              },
              {
                id: reqUrgentId, target_id: reqUrgentId, queue_key: 'request_attention',
                title: 'Chập ổ cắm sảnh lễ tân', reference: 'PA-KH-002', building: 'Tòa A', building_id: buildingId,
                status: 'NEW', urgency: 'critical', priority: 'URGENT',
                since: '2026-12-08T07:00:00Z', due_at: '2026-12-09T07:00:00Z',
                reason: 'Mức độ khẩn cấp cần xử lý ngay',
              },
              {
                id: reqBothId, target_id: reqBothId, queue_key: 'request_attention',
                title: 'Mất điện thang máy số 2', reference: 'PA-BOTH-003', building: 'Tòa A', building_id: buildingId,
                status: 'IN_PROGRESS', urgency: 'critical', priority: 'CRITICAL',
                since: '2026-12-07T05:00:00Z', due_at: '2026-12-08T07:00:00Z',
                reason: 'Đã quá hạn xử lý cam kết',
              },
              {
                id: reqNoDeadlineId, target_id: reqNoDeadlineId, queue_key: 'new_requests',
                title: requestsById[reqNoDeadlineId].title, reference: 'PA-NO-SLA', building: 'Tòa A', building_id: buildingId,
                status: 'NEW', urgency: 'normal', priority: 'LOW',
                since: '2026-12-08T01:00:00Z', due_at: null,
                reason: 'Hồ sơ tạo trước đang chờ xử lý',
              },
            ],
            team: [],
            orders: {},
            previous_productivity: {},
            productivity: Array.from({ length: 7 }, (_, i) => ({
              date: `2026-12-0${i + 2}`, counts: {},
            })),
          });
        }
        if (p.startsWith('/staff/overview/queues/')) {
          return ok({
            key: p.split('/').pop(),
            page: 1,
            page_size: 5,
            total: 2,
            items: [
              {
                id: reqOverdueId, target_id: reqOverdueId, reference: 'PA-QH-001',
                title: requestsById[reqOverdueId].title, building: 'Tòa A', status: 'NEW',
                priority: 'MEDIUM', since: '2026-12-07T02:00:00Z', due_at: '2026-12-08T06:00:00Z',
                attention_signals: [],
              },
              {
                id: reqUrgentId, target_id: reqUrgentId, reference: 'PA-KH-002',
                title: 'Chập ổ cắm sảnh lễ tân', building: 'Tòa A', status: 'NEW',
                priority: 'URGENT', since: '2026-12-08T07:00:00Z', due_at: '2026-12-09T07:00:00Z',
                attention_signals: [],
              },
            ],
          });
        }
        if (p === '/service-requests' || p === '/resident/service-requests') {
          return ok({ items: [requestsById[reqWaitingId], requestsById[reqInProgressId]], page: 1, page_size: 20, total: 2 });
        }
        if (p === '/service-requests/options' || p === '/resident/service-request-options') {
          return ok({
            units: [{ id: unitId, unit_number: 'A-101', building_id: buildingId, building_name: 'Tòa A', area_m2: 75, permissions: ['requests', 'profile', 'payment'] }],
            categories: [{ id: categoryId, code: 'TECHNICAL', name: 'Kỹ thuật', building_id: null }],
            buildings: [{ id: buildingId, code: 'A', name: 'Tòa A' }],
          });
        }
        const srDetail = p.match(/^\/(?:resident\/)?service-requests\/([^/]+)$/);
        if (srDetail) {
          const item = requestsById[srDetail[1]] || requestsById[reqOverdueId];
          return ok(item);
        }
        if (/^\/service-requests\/[^/]+\/work-orders$/.test(p)) return ok([]);
        if (/^\/service-requests\/[^/]+\/assignees$/.test(p)) return ok([{ id: cskhId, full_name: 'Chuyên viên CSKH A', role: 'cskh' }]);
        if (/^\/service-requests\/[^/]+\/duplicate-suggestions$/.test(p)) return ok({ request_version: 1, items: [] });
        if (/^\/resident\/service-requests\/[^/]+\/timeline$/.test(p)) return ok({ items: [] });
        if (/^\/resident\/service-requests\/[^/]+\/evidence$/.test(p)) return ok({ items: [] });
        if (/^\/service-requests\/[^/]+\/timeline$/.test(p)) return ok([]);
        if (/^\/service-requests\/[^/]+\/evidence$/.test(p)) return ok([]);
        if (p === '/portal/profile') {
          return ok({
            person: { id: residentId, full_name: 'Cư dân A-101', phone: '0909123456', email: 'resident@example.test' },
            selected_unit_id: unitId,
            units: [{ id: unitId, unit_number: 'A-101', building_id: buildingId, building_name: 'Tòa A', area_m2: 75, permissions: ['requests', 'profile', 'payment'] }],
            relationships: [{ relationship_type: 'owner' }],
            relationship_history: [],
          });
        }
        if (p === '/portal/payment-reminders' || p === '/portal/commercial/businesses') return ok({ items: [] });
        if (/^\/portal\/requests\/[^/]+\/messages$/.test(p)) {
          const reqId = p.split('/')[3];
          const item = requestsById[reqId] || requestsById[reqWaitingId];
          return ok({
            status: item.status,
            version: item.version,
            translation_enabled: false,
            items: item.status === 'WAITING_INFO'
              ? [{ id: randomUUID(), action: 'REQUEST_INFO', message: 'Anh/chị vui lòng gửi thêm vị trí van khóa nước.', created_at: '2026-12-08T03:00:00Z' }]
              : [],
          });
        }
        if (p === '/portal/dossiers' || p === '/portal/documents' || p === '/portal/bookings' || p === '/portal/vehicles' || p === '/portal/services') {
          return ok({ items: [], total: 0, has_more: false });
        }
        return ok({ items: [] });
      });
      return context;
    };

    const staffCtx = await setupContext('cskh');
    const staffPage = await staffCtx.newPage();
    const staffErrors = [];
    staffPage.on('pageerror', err => staffErrors.push(err.message));

    await staffPage.goto(baseUrl);
    await staffPage.locator('#staff-username').fill('cskh.mobile');
    await staffPage.locator('#staff-password').fill('password');
    await staffPage.getByRole('button', { name: 'Đăng nhập', exact: true }).click();
    await staffPage.getByRole('heading', { name: 'Cần xử lý trước', exact: true }).waitFor();

    const staffOverviewOverflow = await staffPage.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
    check('Staff Overview fits 360px width without horizontal overflow', !staffOverviewOverflow);

    const staffQuickstart = staffPage.locator('.staff-quickstart');
    check('Staff role quickstart starts collapsed on 360px overview',
      await staffQuickstart.isVisible() && await staffQuickstart.evaluate(el => !el.open));
    await staffQuickstart.locator('summary').click();
    check('Expanded Staff role quickstart explains Quá hạn vs Khẩn and fits 360px without horizontal overflow',
      await staffQuickstart.getByText('Cách đọc thứ tự ưu tiên', { exact: true }).isVisible()
      && await staffQuickstart.getByText('Phản ánh sự cố và Hồ sơ đăng ký:', { exact: true }).isVisible()
      && await staffPage.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));
    await staffQuickstart.locator('summary').click();

    const priorityStrip = staffPage.locator('.overview-priority-strip');
    check('Combined "Quá hạn / Khẩn" label is completely removed from Staff Overview',
      await staffPage.getByText(/Quá hạn\s*\/\s*Khẩn/i).count() === 0);

    const overdueRow = priorityStrip.locator('.overview-priority-item').filter({ hasText: 'PA-QH-001' });
    check('Overdue-only item displays only Quá hạn badge',
      await overdueRow.locator('.overview-urgency-tag.is-overdue').getByText('Quá hạn', { exact: true }).isVisible()
      && await overdueRow.locator('.overview-urgency-tag.is-urgent').count() === 0);

    const urgentRow = priorityStrip.locator('.overview-priority-item').filter({ hasText: 'PA-KH-002' });
    check('Urgent-only item displays only Khẩn badge',
      await urgentRow.locator('.overview-urgency-tag.is-urgent').getByText('Khẩn', { exact: true }).isVisible()
      && await urgentRow.locator('.overview-urgency-tag.is-overdue').count() === 0);

    const bothRow = priorityStrip.locator('.overview-priority-item').filter({ hasText: 'PA-BOTH-003' });
    check('Overdue + Urgent item displays separate Quá hạn and Khẩn badges',
      await bothRow.locator('.overview-urgency-tag.is-overdue').getByText('Quá hạn', { exact: true }).isVisible()
      && await bothRow.locator('.overview-urgency-tag.is-urgent').getByText('Khẩn', { exact: true }).isVisible());

    const attentionCard = staffPage.locator('.overview-queue').filter({ hasText: 'Phản ánh cần theo dõi' });
    check('Queue card separates overdue and urgent subnotes',
      await attentionCard.getByText('Ít nhất 2 hồ sơ quá hạn', { exact: true }).isVisible()
      && await attentionCard.getByText('Ít nhất 2 hồ sơ khẩn', { exact: true }).isVisible());

    const obstructedOnOverview = [];
    for (let i = 0; i < 42; i += 1) {
      await staffPage.keyboard.press('Tab');
      await staffPage.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
      const state = await inspectFocusObstruction(staffPage);
      if (!state.skipped && state.obstructedBy.length > 0) obstructedOnOverview.push(state);
    }
    for (let i = 0; i < 12; i += 1) {
      await staffPage.keyboard.press('Shift+Tab');
      await staffPage.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
      const state = await inspectFocusObstruction(staffPage);
      if (!state.skipped && state.obstructedBy.length > 0) obstructedOnOverview.push(state);
    }
    check(`Keyboard Tab/Shift+Tab on 360px Staff Overview has zero fixed/sticky obstructions (${JSON.stringify(obstructedOnOverview)})`,
      obstructedOnOverview.length === 0);

    await staffPage.evaluate(() => {
      const targetBtn = document.querySelectorAll('.overview-priority-item button')[1];
      const assistant = document.querySelector('.green-assistant');
      if (targetBtn && assistant) {
        const assistantRect = assistant.getBoundingClientRect();
        const btnRect = targetBtn.getBoundingClientRect();
        window.scrollBy(0, btnRect.top - assistantRect.top);
      }
    });
    await staffPage.locator('.overview-priority-item button').nth(0).focus();
    await staffPage.keyboard.press('Tab');
    await staffPage.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
    const guardedBottomRight = await inspectFocusObstruction(staffPage);
    check(`Focus guard scrolls button cleanly out from under fixed GreenAssistant at 360px (${JSON.stringify(guardedBottomRight)})`,
      !guardedBottomRight.skipped && guardedBottomRight.obstructedBy.length === 0 && !guardedBottomRight.outOfView);

    await overdueRow.getByRole('button', { name: 'Mở hồ sơ', exact: true }).click();
    const dialog = staffPage.getByRole('dialog');
    const staffTaskbar = dialog.getByRole('region', { name: 'Tóm tắt xử lý phản ánh' });
    await staffTaskbar.waitFor();
    check('Staff request detail displays Status, Current Handler, Deadline + Overdue, and Next Action at top',
      await staffTaskbar.getByText('Mới', { exact: true }).isVisible()
      && await staffTaskbar.getByText('Chăm sóc khách hàng (chờ phân loại)', { exact: true }).isVisible()
      && await staffTaskbar.getByText('Thời hạn', { exact: true }).isVisible()
      && await staffTaskbar.getByText('Quá hạn', { exact: true }).isVisible()
      && await staffTaskbar.getByRole('button', { name: 'Tiếp nhận và phân loại' }).isVisible());

    const dialogFit = await staffPage.evaluate(() => {
      const dlg = document.querySelector('dialog[open]');
      const ws = dlg?.querySelector('.workflow-workspace');
      return Boolean(dlg && ws
        && dlg.getBoundingClientRect().width <= window.innerWidth
        && dlg.scrollWidth <= dlg.clientWidth + 1
        && ws.scrollWidth <= ws.clientWidth + 1);
    });
    check('Staff request detail dialog fits 360px width without horizontal overflow', dialogFit);

    await staffTaskbar.getByRole('button', { name: 'Tiếp nhận và phân loại' }).click();
    await staffPage.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
    const focusedInTriage = await staffPage.evaluate(() => {
      const active = document.activeElement;
      return Boolean(active && active.closest('.workflow-triage-form'));
    });
    check('Clicking top Next Action moves keyboard focus directly into triage form', focusedInTriage);

    const dialogObstructions = [];
    for (let i = 0; i < 24; i += 1) {
      await staffPage.keyboard.press('Tab');
      await staffPage.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
      const state = await inspectFocusObstruction(staffPage);
      if (!state.skipped && (state.obstructedBy.length > 0 || state.outOfView)) dialogObstructions.push(state);
    }
    check(`Keyboard Tab inside 360px staff request dialog has zero obstructions (${JSON.stringify(dialogObstructions)})`,
      dialogObstructions.length === 0);

    await dialog.getByRole('button', { name: 'Đóng chi tiết', exact: true }).click();
    const noSlaRow = priorityStrip.locator('.overview-priority-item').filter({ hasText: 'PA-NO-SLA' });
    await noSlaRow.getByRole('button', { name: 'Mở hồ sơ', exact: true }).click();
    await staffTaskbar.waitFor();
    check('Staff request detail omits Thời hạn cleanly when request has no deadline',
      await staffTaskbar.getByText('Thời hạn', { exact: true }).count() === 0);
    await dialog.getByRole('button', { name: 'Đóng chi tiết', exact: true }).click();
    check('Staff 360px flow produced zero runtime page errors', staffErrors.length === 0);
    await staffCtx.close();

    const residentCtx = await setupContext('resident');
    const residentPage = await residentCtx.newPage();
    const residentErrors = [];
    residentPage.on('pageerror', err => residentErrors.push(err.message));

    await residentPage.goto(baseUrl);
    await residentPage.locator('#staff-username').fill('resident.mobile');
    await residentPage.locator('#staff-password').fill('password');
    await residentPage.getByRole('button', { name: 'Đăng nhập', exact: true }).click();
    const mobileResidentGuide = residentPage.locator('.resident-quickstart');
    await mobileResidentGuide.waitFor();
    await mobileResidentGuide.locator('summary').click();
    check('Expanded Resident quickstart fits 360px width without horizontal overflow',
      await mobileResidentGuide.locator('.resident-quickstart-step').count() === 4
      && await residentPage.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));
    await mobileResidentGuide.getByRole('button', { name: 'Đi tới Yêu cầu dịch vụ', exact: true }).click();
    await residentPage.getByRole('button', { name: /PA-BS-009/ }).click();

    const residentTaskbar = residentPage.getByRole('region', { name: 'Tóm tắt xử lý phản ánh' });
    await residentTaskbar.waitFor();
    check('Resident request detail fits 360px width without horizontal overflow',
      await residentPage.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));
    check('Resident 360px mobile navigation hides group headings cleanly and removes raw technical jargon',
      await residentPage.evaluate(() => {
        const labels = [...document.querySelectorAll('.resident-nav-group-label')];
        const hiddenLabels = labels.length >= 4 && labels.every(el => getComputedStyle(el).display === 'none');
        const bodyText = document.body.innerText || '';
        const noRawJargon = !/Scope:|Hạn SLA|Tạm dừng SLA|API key|cho mỗi request/i.test(bodyText);
        const noVersionFact = !document.querySelector('.resident-detail-facts')?.innerText?.includes('Phiên bản');
        return hiddenLabels && noRawJargon && noVersionFact;
      }));
    check('Resident request detail shows Status, Current Handler, Deadline, and Next Action at top',
      await residentTaskbar.getByText('Chờ bổ sung thông tin', { exact: true }).isVisible()
      && await residentTaskbar.getByText('Bạn cần bổ sung thông tin', { exact: true }).isVisible()
      && await residentTaskbar.getByText('Thời hạn', { exact: true }).isVisible()
      && await residentTaskbar.getByRole('button', { name: 'Bổ sung thông tin ngay', exact: true }).isVisible());

    await residentTaskbar.getByRole('button', { name: 'Bổ sung thông tin ngay', exact: true }).click();
    await residentPage.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
    const focusedReplyBox = await residentPage.evaluate(() => document.activeElement?.tagName === 'TEXTAREA');
    check('Resident top Next Action focuses supplement textarea directly', focusedReplyBox);

    await residentPage.getByRole('button', { name: /PA-KT-010/ }).click();
    await residentTaskbar.getByText('Bộ phận Kỹ thuật', { exact: true }).waitFor();
    check('Resident request without deadline omits Thời hạn and shows Bộ phận Kỹ thuật + Làm mới tiến độ',
      await residentTaskbar.getByText('Thời hạn', { exact: true }).count() === 0
      && await residentTaskbar.getByRole('button', { name: 'Làm mới tiến độ', exact: true }).isVisible());

    const residentObstructions = [];
    for (let i = 0; i < 36; i += 1) {
      await residentPage.keyboard.press('Tab');
      await residentPage.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
      const state = await inspectFocusObstruction(residentPage);
      if (!state.skipped && state.obstructedBy.length > 0) residentObstructions.push(state);
    }
    check(`Keyboard Tab on 360px Resident Requests has zero fixed/sticky obstructions (${JSON.stringify(residentObstructions)})`,
      residentObstructions.length === 0);

    await residentPage.evaluate(() => {
      const stickyBar = document.createElement('div');
      stickyBar.className = 'form-action-bar';
      stickyBar.innerHTML = '<button type="button" class="button-primary">Lưu biểu mẫu</button>';
      document.querySelector('.resident-detail-card')?.appendChild(stickyBar);
      const editBtn = document.querySelector('.resident-request-progress button');
      if (editBtn) {
        const stickyRect = stickyBar.getBoundingClientRect();
        const btnRect = editBtn.getBoundingClientRect();
        window.scrollBy(0, btnRect.top - stickyRect.top + 4);
      }
    });
    await residentPage.locator('.resident-detail-taskbar button').focus();
    await residentPage.keyboard.press('Tab');
    await residentPage.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
    const stickyGuardState = await inspectFocusObstruction(residentPage);
    check(`Focus guard clears sticky bottom .form-action-bar at 360px (${JSON.stringify(stickyGuardState)})`,
      !stickyGuardState.skipped && stickyGuardState.obstructedBy.length === 0);

    check('Resident 360px flow produced zero runtime page errors', residentErrors.length === 0);
    await residentCtx.close();

    console.log(`\nTASK UI + 360PX + KEYBOARD UX PASSED: ${checks.length}/${checks.length} checks.`);
  } finally {
    await browser.close();
    server.close();
  }
})().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
