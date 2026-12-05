/**
 * UX regression for Unit Directory, Person Directory, enriched Unit 360°,
 * and Resident Registration/Login visibility & clipboard polish.
 */
const assert = require('node:assert/strict');
const { chromium } = require('playwright');

const APP_URL = process.env.UX_BASE_URL || process.env.GREENCITY_UX_URL || 'http://127.0.0.1:4179/';
const ids = {
  site: '11111111-1111-4111-8111-111111111111',
  buildingA: '22222222-2222-4222-8222-222222222221',
  unit1: '33333333-3333-4333-8333-333333333301',
  unit2: '33333333-3333-4333-8333-333333333302',
  personOrg: '44444444-4444-4444-8444-444444444401',
  personRes: '44444444-4444-4444-8444-444444444402',
  lease: '55555555-5555-4555-8555-555555555501',
  reg: '66666666-6666-4666-8666-666666666601',
  account: '77777777-7777-4777-8777-777777777701',
};

const units = [
  { id: ids.unit1, unit_number: 'A-1201', floor: 12, area_m2: 85.5, status: 'OCCUPIED', building_id: ids.buildingA, building_code: 'TOA-A', building_name: 'Tòa A', active_owner_count: 1, active_resident_count: 2, has_billing_account: true },
  { id: ids.unit2, unit_number: 'A-1202', floor: 12, area_m2: 72.0, status: 'VACANT', building_id: ids.buildingA, building_code: 'TOA-A', building_name: 'Tòa A', active_owner_count: 0, active_resident_count: 0, has_billing_account: false },
];

const persons = [
  { id: ids.personOrg, full_name: 'Công ty Đầu Tư Xanh', entity_type: 'ORGANIZATION', identity_type: 'TAX_ID', identity_suffix: '6789', phone_masked: '***9999', email_masked: 'b***@xanh.vn', residency_type: 'UNSPECIFIED', units: [] },
  { id: ids.personRes, full_name: 'Trần Thị Thu Hương', entity_type: 'INDIVIDUAL', identity_type: 'CCCD', identity_suffix: '4321', phone_masked: '***4321', email_masked: 'h***@example.vn', residency_type: 'PERMANENT', units: [{ id: ids.unit1, unit_number: 'A-1201', building_id: ids.buildingA, building_name: 'Tòa A', relationship_type: 'owner', ownership_ratio: '1.0000' }] },
];

function respond(route, body, status = 200) {
  return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) });
}

async function run() {
  const browser = await chromium.launch({ headless: true, channel: 'msedge' });
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  await context.addInitScript(() => {
    window.__copied = [];
    Object.defineProperty(navigator, 'clipboard', {
      value: { writeText: async text => { window.__copied.push(text); } },
      configurable: true,
    });
  });
  const page = await context.newPage();
  const pageErrors = [];
  const apiCalls = [];
  page.on('pageerror', err => pageErrors.push(err.message));

  await page.route('**/api/v1/**', async route => {
    const req = route.request();
    const url = new URL(req.url());
    const api = url.pathname.replace(/^\/api\/v1/, '');
    apiCalls.push({ method: req.method(), api, search: url.search });

    if (api === '/portal/resident-registrations' && req.method() === 'POST') {
      return respond(route, { id: ids.reg, status: 'SUBMITTED', next_action: 'WAIT_STAFF', version: 1 }, 201);
    }
    if (api === '/auth/login' && req.method() === 'POST') {
      return respond(route, {
        access_token: 'synthetic-token', token_type: 'bearer', expires_in: 3600,
      });
    }
    if (api === '/auth/me') {
      return respond(route, {
        id: ids.account, account_id: ids.account, username: 'cskh_dir', full_name: 'CSKH Danh Bạ',
        roles: ['cskh'], active_site_id: ids.site,
        allowed_sites: [{ id: ids.site, code: 'GC-W', name: 'GreenCity West' }],
        must_change_password: false,
      });
    }
    if (api === '/portal/options') {
      return respond(route, { buildings: [{ id: ids.buildingA, code: 'TOA-A', name: 'Tòa A' }], units: [], units_total: 2, units_truncated: false });
    }
    if (api === '/units/search') {
      let filtered = units;
      const hasOwner = url.searchParams.get('has_owner');
      if (hasOwner === 'false') filtered = filtered.filter(u => u.active_owner_count === 0);
      if (hasOwner === 'true') filtered = filtered.filter(u => u.active_owner_count > 0);
      const code = (url.searchParams.get('code') || '').toLowerCase();
      if (code) filtered = filtered.filter(u => u.unit_number.toLowerCase().startsWith(code));
      return respond(route, { items: filtered, has_more: false, page: 1, page_size: 25, total: filtered.length });
    }
    if (api === `/units/${ids.unit1}/360` || api === `/units/${ids.unit2}/360`) {
      const target = api.includes(ids.unit1) ? units[0] : units[1];
      return respond(route, {
        id: target.id, unit_number: target.unit_number, floor: target.floor, area_m2: target.area_m2,
        status: target.status, version: 2, building_id: ids.buildingA, building_code: 'TOA-A',
        building_name: 'Tòa A', site_id: ids.site, site_code: 'GC-W', site_name: 'GreenCity West',
        residents_visible: true,
        residents: target.id === ids.unit1 ? [{
          person_id: ids.personRes, full_name: 'Trần Thị Thu Hương', phone_masked: '***4321',
          email_masked: 'h***@example.vn', relationship_type: 'owner', is_active: true,
          ownership_ratio: '1.0000', valid_from: '2026-01-01', valid_to: null,
          entity_type: 'INDIVIDUAL', identity_type: 'CCCD', identity_suffix: '4321', residency_type: 'PERMANENT',
        }] : [],
        active_lease: target.id === ids.unit1 ? {
          id: ids.lease, reference: 'HD-A1201-2026', status: 'ACTIVE', valid_from: '2026-02-01', valid_to: '2027-02-01',
        } : null,
        billing_summary: target.id === ids.unit1 ? {
          account_number: 'BA-TOA-A-A-1201', status: 'ACTIVE', open_invoice_count: 1, outstanding_vnd: 1250000,
        } : null,
        operations_summary: {
          active_vehicles_count: target.id === ids.unit1 ? 2 : 0,
          active_credentials_count: target.id === ids.unit1 ? 3 : 0,
          active_meters_count: 2,
          open_service_requests_count: 1,
        },
      });
    }
    if (api === '/portal/property/persons') {
      let filtered = persons;
      const entity = url.searchParams.get('entity_type');
      if (entity) filtered = filtered.filter(p => p.entity_type === entity);
      const hasUnit = url.searchParams.get('has_unit');
      if (hasUnit === 'false') filtered = filtered.filter(p => p.units.length === 0);
      return respond(route, { items: filtered, page: 1, page_size: 25, total: filtered.length, has_more: false });
    }
    if (api === '/service-requests' || api === '/notifications') {
      return respond(route, { items: [], total: 0, page: 1, page_size: 20 });
    }
    if (api === '/staff/overview') {
      return respond(route, { role: 'cskh', kpis: [], queues: [], notices: [] });
    }
    return respond(route, { items: [] });
  });

  // DIR-UX-01: Login password toggle
  await page.goto(APP_URL, { waitUntil: 'networkidle' });
  const pwdInput = page.locator('#staff-password');
  assert.equal(await pwdInput.getAttribute('type'), 'password');
  await page.getByRole('button', { name: 'Hiện ký tự đã nhập' }).click();
  assert.equal(await pwdInput.getAttribute('type'), 'text');
  await page.getByRole('button', { name: 'Ẩn ký tự đã nhập' }).click();
  assert.equal(await pwdInput.getAttribute('type'), 'password');
  console.log('DIR-UX-01: PASS');

  // DIR-UX-02: Registration tracking/activation toggle + copy-both button
  await page.getByRole('button', { name: 'Theo dõi hồ sơ đăng ký' }).click();
  const trackInput = page.getByLabel('Mã tra cứu riêng');
  assert.equal(await trackInput.getAttribute('type'), 'password');
  await page.getByRole('button', { name: 'Hiện mã tra cứu' }).click();
  assert.equal(await trackInput.getAttribute('type'), 'text');

  await page.getByRole('button', { name: 'Kích hoạt tài khoản cư dân' }).click();
  const actToken = page.getByLabel('Mã kích hoạt cư dân');
  assert.equal(await actToken.getAttribute('type'), 'password');
  await page.getByRole('button', { name: 'Hiện mã kích hoạt' }).click();
  assert.equal(await actToken.getAttribute('type'), 'text');

  await page.getByRole('button', { name: 'Đăng ký cư dân' }).click();
  await page.getByLabel('Mã khu đô thị').fill('GC-W');
  await page.getByLabel('Mã tòa nhà').fill('TOA-A');
  await page.getByLabel('Mã căn hộ').fill('A-1201');
  await page.getByLabel('Quan hệ với căn hộ').selectOption('owner');
  await page.getByLabel('Họ và tên trên giấy tờ định danh').fill('Trần Văn An');
  await page.getByLabel('Ngày sinh').fill('1990-05-05');
  await page.getByLabel('Số định danh trên thẻ căn cước').fill('001090012345');
  await page.getByLabel('Số điện thoại').fill('0901234567');
  await page.getByRole('button', { name: 'Gửi hồ sơ' }).click();
  await page.getByRole('button', { name: 'Sao chép cả 2 mã' }).click();
  await page.getByText('Đã sao chép cả mã hồ sơ và mã tra cứu.').waitFor();
  const copied = await page.evaluate(() => window.__copied);
  assert.ok(copied.some(text => text.includes(ids.reg) && text.includes('Mã tra cứu:')));
  console.log('DIR-UX-02: PASS');

  // Login as CSKH
  await page.getByRole('button', { name: 'Quay lại đăng nhập' }).click();
  await page.locator('#staff-username').fill('cskh_dir');
  await page.locator('#staff-password').fill('SyntheticPass123!');
  await page.getByRole('button', { name: 'Đăng nhập', exact: true }).click();
  await page.locator('button[data-nav="residents"]').waitFor();
  await page.locator('button[data-nav="residents"]').click();

  // DIR-UX-03: Unit Directory filter -> open enriched Unit 360°
  await page.getByRole('button', { name: 'Danh bạ căn hộ' }).click();
  await page.getByText('A-1201').waitFor();
  await page.getByText('A-1202').waitFor();
  await page.getByLabel('Chủ sở hữu').selectOption('no');
  await page.waitForTimeout(150);
  assert.ok(apiCalls.some(c => c.api === '/units/search' && c.search.includes('has_owner=false') && c.search.includes('include_summary=true')));
  await page.getByLabel('Chủ sở hữu').selectOption('');
  await page.getByText('A-1201').waitFor();
  await page.locator('table.directory-table tbody tr').first().getByRole('button', { name: 'Xem 360°' }).click();
  await page.getByText('Tài khoản tính phí & công nợ').waitFor();
  await page.getByText('BA-TOA-A-A-1201').waitFor();
  await page.getByText('Hợp đồng thuê hiệu lực').waitFor();
  await page.getByText('HD-A1201-2026').waitFor();
  await page.getByText('Tiện ích & vận hành căn hộ').waitFor();
  console.log('DIR-UX-03: PASS');

  // DIR-UX-04: Person Directory filter + copy ID + jump to Unit 360°
  await page.getByRole('button', { name: 'Danh bạ cư dân' }).click();
  await page.getByText('Công ty Đầu Tư Xanh').waitFor();
  await page.getByLabel('Loại chủ thể').selectOption('ORGANIZATION');
  await page.waitForTimeout(150);
  assert.ok(apiCalls.some(c => c.api === '/portal/property/persons' && c.search.includes('entity_type=ORGANIZATION') && c.search.includes('include_units=true')));
  await page.getByRole('button', { name: 'Sao chép mã' }).first().click();
  await page.getByText('Đã sao chép mã hồ sơ cá nhân.').waitFor();
  await page.getByLabel('Loại chủ thể').selectOption('');
  await page.getByRole('button', { name: /A-1201/ }).click();
  await page.getByRole('heading', { name: 'Căn hộ A-1201' }).waitFor();
  console.log('DIR-UX-04: PASS');

  assert.deepEqual(pageErrors, []);
  console.log('DIR-UX-05: PASS (0 browser errors)');
  await browser.close();
}

run().catch(err => {
  console.error(err);
  process.exit(1);
});
