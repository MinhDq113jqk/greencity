const assert = require('node:assert/strict');
const { randomUUID } = require('node:crypto');
const path = require('node:path');
const { chromium } = require('playwright');

const site = { id: randomUUID(), code: 'TEST', name: 'GreenCity kiểm thử' };
const user = { account_id: randomUUID(), tenant_id: randomUUID(), username: 'staff.synthetic',
  full_name: 'Nhân viên kiểm thử', roles: ['cskh'], active_site_id: site.id, allowed_sites: [site] };
const initialWeek = '2026-11-23';
const thursday = '2026-11-26';
const entry = (id, kind, title, from, to) => ({ id, kind, title, status: 'PLANNED', version: 1,
  starts_at: `${thursday}T${from}:00+07:00`, ends_at: `${thursday}T${to}:00+07:00` });
const seed = [
  entry('shift', 'ROSTER', 'Ca trực tòa A', '08:00', '17:00'),
  entry('review', 'PERSONAL', 'Kiểm tra lịch bảo trì', '09:00', '10:30'),
  entry('files', 'PERSONAL', 'Rà soát hồ sơ', '10:00', '11:30'),
];
const previewDirectory = process.env.STAFF_CALENDAR_SCREENSHOT_DIR;

async function run() {
  const browser = await chromium.launch({ channel: 'msedge', headless: true });
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, locale: 'vi-VN', timezoneId: 'UTC' });
    page.setDefaultTimeout(10_000);
    await page.clock.setFixedTime(new Date('2026-11-26T03:00:00Z'));
    let created;
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.route('**/api/v1/**', route => {
      const request = route.request();
      const url = new URL(request.url());
      const pathname = url.pathname;
      if (pathname.endsWith('/auth/login')) return route.fulfill({ json: { access_token: 'synthetic-session' } });
      if (pathname.endsWith('/auth/me')) return route.fulfill({ json: user });
      if (pathname.endsWith('/service-requests')) return route.fulfill({ json: { items: [], total: 0, page: 1, page_size: 20 } });
      if (pathname.endsWith('/my-schedule')) {
        assert.equal(request.headers().authorization, 'Bearer synthetic-session');
        assert.deepEqual([...url.searchParams.keys()], ['day']);
        const day = url.searchParams.get('day');
        const items = day === initialWeek ? [...seed, ...(created ? [created] : [])] : [];
        return route.fulfill({ json: { day, items, unscheduled: [
          { id: 'work', kind: 'WORK_ORDER', title: 'Thay đèn hành lang', status: 'WAITING_ACK' },
        ] } });
      }
      if (pathname.includes('/my-schedule/entries')) {
        assert.equal(request.method(), 'POST');
        assert.ok(request.headers()['idempotency-key']);
        const body = request.postDataJSON();
        if (pathname.endsWith('/entries')) {
          assert.deepEqual(Object.keys(body).sort(), ['ends_at', 'starts_at', 'title']);
          assert.equal(body.starts_at, `${thursday}T09:00:00+07:00`);
          created = { id: randomUUID(), kind: 'PERSONAL', version: 1, status: 'PLANNED', ...body };
          return route.fulfill({ status: 201, json: created });
        }
        assert.equal(body.expected_version, created.version);
        if (pathname.endsWith('/edit')) {
          const { expected_version, ...changes } = body;
          created = { ...created, ...changes, version: expected_version + 1 };
          return route.fulfill({ json: created });
        }
        const cancelled = { ...created, status: 'CANCELLED' };
        created = undefined;
        return route.fulfill({ json: cancelled });
      }
      return route.fulfill({ status: 404, json: { error: { code: 'ERR-NOTFOUND' } } });
    });

    await page.goto(process.env.UX_BASE_URL || 'http://127.0.0.1:3000/');
    await page.getByLabel('Tên đăng nhập').fill(user.username);
    await page.getByLabel('Mật khẩu').fill('browser-only-password');
    await page.getByRole('button', { name: 'Đăng nhập', exact: true }).click();
    await page.getByRole('navigation').getByRole('button', { name: 'Lịch cá nhân', exact: true }).click();
    const calendar = page.getByRole('region', { name: 'Lịch cá nhân', exact: true });
    const work = calendar.getByRole('button', { name: /Kiểm tra lịch bảo trì.*09:00.*10:30.*Trùng giờ/ });
    await work.waitFor();
    assert.equal(await calendar.locator('.staff-calendar-column:visible').count(), 7);
    assert.equal(await calendar.getByText('Thay đèn hành lang').isVisible(), true);
    assert.doesNotMatch(await calendar.getByRole('button', { name: /Ca trực tòa A/ }).innerText(), /Trùng giờ/);
    await work.click();
    await calendar.getByText(/1 giờ 30 phút/).waitFor();
    await calendar.getByRole('button', { name: 'Đóng', exact: true }).click();
    if (previewDirectory) await calendar.screenshot({ path: path.join(previewDirectory, 'staff-calendar-week.png') });

    await calendar.getByRole('button', { name: 'Thêm việc' }).click();
    await calendar.getByLabel('Tên công việc').fill('Chuẩn bị giao ban');
    await calendar.getByRole('button', { name: 'Lưu lịch' }).click();
    await calendar.getByRole('button', { name: /Chuẩn bị giao ban/ }).click();
    await calendar.getByRole('button', { name: 'Đổi giờ' }).click();
    await calendar.getByLabel('Bắt đầu').fill(`${thursday}T14:00`);
    await calendar.getByLabel('Kết thúc').fill(`${thursday}T15:00`);
    await calendar.getByRole('button', { name: 'Lưu lịch' }).click();
    await calendar.getByRole('button', { name: /Chuẩn bị giao ban.*14:00.*15:00/ }).waitFor();

    await page.setViewportSize({ width: 390, height: 844 });
    const days = calendar.getByRole('group', { name: 'Chọn ngày trong tuần' });
    await days.getByRole('button').nth(3).click();
    await work.waitFor();
    assert.equal(await calendar.locator('.staff-calendar-column:visible').count(), 1);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1));
    if (previewDirectory) await calendar.screenshot({ path: path.join(previewDirectory, 'staff-calendar-mobile.png') });

    const personal = calendar.getByRole('button', { name: /Chuẩn bị giao ban/ });
    await personal.click();
    await calendar.getByRole('button', { name: 'Đổi giờ' }).click();
    await calendar.getByRole('button', { name: 'Bỏ khỏi lịch', exact: true }).click();
    await calendar.getByRole('button', { name: 'Xác nhận bỏ khỏi lịch', exact: true }).click();
    await personal.waitFor({ state: 'hidden' });
    await calendar.getByRole('button', { name: 'Tuần sau' }).click();
    await calendar.getByText('Tuần này chưa có lịch.').waitFor();
    await calendar.getByRole('button', { name: 'Tuần này', exact: true }).click();
    await work.waitFor();
    assert.deepEqual(errors, []);
    console.log('PASS weekly and mobile calendar, overlap, personal entry create/edit/cancel, date navigation');
  } finally {
    await browser.close();
  }
}

run().catch(error => { console.error(error); process.exitCode = 1; });
