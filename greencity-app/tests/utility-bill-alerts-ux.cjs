const assert = require('node:assert/strict');
const { randomUUID } = require('node:crypto');
const { chromium } = require('playwright');

(async () => {
  const browser = await chromium.launch({ channel: 'msedge', headless: true });
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, locale: 'vi-VN' });
    const site = randomUUID(), building = randomUUID(), anotherBuilding = randomUUID();
    const invoice = { id: randomUUID(), number: 'SYN-UTILITY-04' };
    const alert = {
      id: randomUUID(), commodity: 'WATER', unit_number: 'A-101', period_key: '2026-10',
      amount_vnd: 160000, reference_vnd: 100000, increase_vnd: 60000, increase_percent: '60.0',
      compared_periods: 3, driver: 'RATE', invoices: [invoice],
      quantity: '10', reference_quantity: '10', unit_rate_vnd: '16000', reference_unit_rate_vnd: '10000',
    };
    const alertPath = '/portal/finance/utility-bill-alerts';
    let settings = { version: 0, can_edit: true, policy: {
      enabled: false, electricity: { increase_percent: 25, increase_vnd: 100000 },
      water: { increase_percent: 25, increase_vnd: 50000 }, recipient_roles: ['director', 'accountant'],
    } };
    let saved = 0;
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.route('**/api/v1/**', async route => {
      const request = route.request(), url = new URL(request.url());
      const path = url.pathname.slice('/api/v1'.length);
      const respond = data => route.fulfill({ json: data });
      if (path === '/auth/login') return respond({ access_token: 'synthetic-utility-token' });
      if (path === '/auth/me') return respond({ account_id: randomUUID(), tenant_id: randomUUID(),
        username: 'utility.fixture', full_name: 'Người kiểm thử', roles: ['director'],
        active_site_id: site, allowed_sites: [{ id: site, code: 'SYN', name: 'GreenCity' }] });
      if (path === '/portal/options') return respond({ buildings: [
        { id: building, name: 'Tòa A' }, { id: anotherBuilding, name: 'Tòa B' },
      ], units: [] });
      if (path === `${alertPath}/settings/${building}`) {
        if (request.method() === 'POST') {
          assert.ok(request.headers()['idempotency-key']);
          const { expected_version, ...policy } = request.postDataJSON();
          assert.equal(expected_version, 0);
          assert.equal(policy.enabled, true);
          assert.deepEqual(policy.water, { increase_percent: 30, increase_vnd: 55000 });
          assert.deepEqual(policy.recipient_roles, ['director']);
          settings = { ...settings, version: 1, policy };
          saved += 1;
        }
        return respond(settings);
      }
      if (path === `${alertPath}/settings/${anotherBuilding}`) return respond({ ...settings,
        can_edit: false, version: 0, policy: { ...settings.policy, enabled: false } });
      if (path === alertPath) return respond({ items: url.searchParams.get('building_id') === building ? [alert] : [] });
      if (path === `${alertPath}/${alert.id}`) return respond(alert);
      if (path === '/notifications') return respond({ items: [{
        id: randomUUID(), domain_event_id: randomUUID(), template_code: 'UTILITY_BILL_INCREASE',
        template_snapshot: { title: 'Cảnh báo tiền điện, nước', body: 'Căn hộ A-101 · Kỳ 2026-10 · tiền nước',
          utility_bill_alert_id: alert.id, amount_vnd: 160000, reference_vnd: 100000, increase_vnd: 60000 },
        read_at: '2026-10-31T09:00:00Z', delivery_status: 'PUBLISHED', created_at: '2026-10-31T08:00:00Z',
      }] });
      if (path === '/portal/finance/records-lookup') return respond({ invoices: [{
        id: invoice.id, invoice_number: invoice.number, total_vnd: 160000, outstanding_vnd: 160000,
        status: 'ISSUED', unit_number: 'A-101', building_name: 'Tòa A', building_code: 'A', period_key: '2026-10',
      }], receipts: [] });
      return respond({ items: [], metrics: {}, queues: [], page: 1, page_size: 20, total: 0 });
    });

    await page.goto(process.env.UX_BASE_URL || 'http://127.0.0.1:3187/');
    await page.getByLabel('Tên đăng nhập').fill('utility.fixture');
    await page.getByLabel('Mật khẩu', { exact: true }).fill('synthetic-browser-fixture');
    await page.getByRole('button', { name: 'Đăng nhập', exact: true }).click();
    const navigation = page.getByRole('navigation', { name: 'Điều hướng chính' });
    await navigation.getByRole('button', { name: 'Tài chính và công nợ', exact: true }).click();
    await page.getByRole('button', { name: 'Cảnh báo tiền điện, nước', exact: true }).click();
    const buildings = page.getByLabel('Tòa nhà', { exact: true });
    await buildings.selectOption(building);
    const enabled = page.getByRole('checkbox', { name: 'Tự động cảnh báo khi chốt kỳ' });
    assert.equal(await enabled.isChecked(), false);
    await enabled.check();
    await page.getByLabel('Nước tăng tối thiểu (%)', { exact: true }).fill('30');
    await page.getByLabel('Nước tăng tối thiểu (đồng)', { exact: true }).fill('55000');
    await page.getByRole('checkbox', { name: 'Kế toán', exact: true }).uncheck();
    await page.getByRole('button', { name: 'Lưu thiết lập cảnh báo', exact: true }).click();
    await page.getByText('Đã ghi nhận thao tác.', { exact: true }).waitFor();
    assert.equal(saved, 1);
    await buildings.selectOption(anotherBuilding);
    await page.getByText('Tòa nhà này chưa có cảnh báo tiền điện, nước.', { exact: true }).waitFor();
    assert.equal(await enabled.isDisabled(), true);
    console.log('PASS scoped settings, thresholds and read-only access');

    await navigation.getByRole('button', { name: /Thông báo/ }).click();
    await page.getByText(/Mức tham chiếu.*100[.,]000.*60[.,]000/).waitFor();
    await page.getByRole('button', { name: 'Đối chiếu hóa đơn', exact: true }).click();
    await page.getByRole('heading', { name: 'Đối chiếu cảnh báo tiền điện, nước', exact: true }).waitFor();
    await page.getByText(/Đơn giá cao hơn kỳ tham chiếu/).waitFor();
    await page.getByText(/Đơn giá kỳ này.*16[.,]000.*10[.,]000/).waitFor();
    await page.getByRole('button', { name: invoice.number, exact: true }).click();
    await page.getByRole('heading', { name: invoice.number, exact: true }).waitFor();
    assert.deepEqual(errors, []);
    console.log('PASS in-app alert amounts, scoped detail and invoice link');
  } finally {
    await browser.close();
  }
})().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
