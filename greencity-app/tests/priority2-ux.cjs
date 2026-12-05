const assert = require('node:assert/strict');
const { randomUUID } = require('node:crypto');
const { chromium } = require('playwright');

const baseUrl = process.env.UX_BASE_URL || 'http://127.0.0.1:4179';
const leaseMode = process.argv.includes('--lease-check');

(async () => {
  const browser = await chromium.launch({ headless: true, channel: 'msedge' });
  const checks = [];
  const errors = [];
  const calls = [];
  const check = (name, ok = true) => {
    assert.ok(ok, name);
    checks.push(name);
    console.log(`PASS ${name}`);
  };

  const ids = Object.fromEntries(['site', 'building', 'unitA', 'unitB', 'cskh', 'personA', 'runId',
    'lease', 'photoA', 'photoB'].map(k => [k, randomUUID()]));
  const context = await browser.newContext({ viewport: { width: 1440, height: 960 }, locale: 'vi-VN' });
  const lease = { id: ids.lease, unit_id: ids.unitA, kind: 'LEASE', title: 'Hợp đồng thuê giả lập',
    status: 'SUBMITTED', version: 3, valid_from: '2026-12-01', valid_to: '2027-12-01', data: {}, created_at: '2026-12-01T10:00:00Z' };
  const leaseDocuments = [{ id: ids.photoA, title: 'Ảnh thứ nhất', content_version: 1 },
    { id: ids.photoB, title: 'Ảnh thứ hai', content_version: 2 }];
  const checkRoute = `/ai/dossiers/${ids.lease}/preflight-check`;
  let modelUnavailable = true;

  let runState = {
    id: ids.runId,
    target_kind: 'RESIDENTS',
    mode: 'PARTIAL',
    status: 'UPLOADED',
    source_filename: 'residents.csv',
    source_mime_type: 'text/csv',
    source_size_bytes: 210,
    source_sha256: 'a'.repeat(64),
    source_is_quarantined: false,
    total_rows: 2,
    valid_rows: 0,
    warning_rows: 0,
    error_rows: 0,
    skipped_rows: 0,
    applied_rows: 0,
    error_file_available: false,
    failure_code: null,
    previewed_at: null,
    applied_at: null,
    failed_at: null,
    version: 1,
  };

  await context.route('**/api/v1/**', async route => {
    const request = route.request();
    const url = new URL(request.url());
    const api = url.pathname.replace('/api/v1', '');
    const body = request.postData() && request.headers()['content-type']?.includes('json') ? request.postDataJSON() : null;
    calls.push({ method: request.method(), api, search: url.search, body });
    const respond = (data, status = 200) =>
      route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(data) });

    if (api === '/auth/login') return respond({ access_token: 'p2-token' });
    if (api === '/auth/me') {
      return respond({
        account_id: ids.cskh,
        tenant_id: randomUUID(),
        username: 'cskh_p2',
        full_name: 'CSKH Scale P2',
        roles: ['cskh'],
        active_site_id: ids.site,
        allowed_sites: [{ id: ids.site, code: 'GC-P2', name: 'GreenCity Large' }],
        resident_person_id: null,
        resident_unit_ids: [],
      });
    }
    if (api === '/portal/options') {
      const q = url.searchParams.get('unit_q') || '';
      const allUnits = [
        { id: ids.unitA, unit_number: 'A-1201', building_id: ids.building },
        { id: ids.unitB, unit_number: 'A-1202', building_id: ids.building },
      ];
      const units = q ? allUnits.filter(u => u.unit_number.toLowerCase().includes(q.toLowerCase())) : allUnits;
      return respond({
        buildings: [{ id: ids.building, code: 'A', name: 'Tòa A' }],
        units,
        units_total: q ? units.length : 1200,
        units_truncated: !q,
      });
    }
    if (api === '/portal/dossiers') {
      if (leaseMode) return respond({ items: [lease], page: 1, page_size: 25, total: 1 });
      const page = Number(url.searchParams.get('page') || '1');
      const kind = url.searchParams.get('kind') || 'INITIAL_OWNER';
      return respond({
        items: [{
          id: randomUUID(),
          unit_id: ids.unitA,
          kind,
          title: `Hồ sơ trang ${page}`,
          status: 'SUBMITTED',
          version: 1,
          valid_from: '2026-09-01',
          valid_to: null,
          data: {},
          created_at: '2026-12-01T10:00:00Z',
        }],
        page,
        page_size: 25,
        total: 40,
        has_more: page < 2,
      });
    }
    if (leaseMode && api === `/portal/dossiers/${ids.lease}`) return respond(lease);
    if (leaseMode && api === '/portal/documents') {
      return respond({ items: leaseDocuments.map(row => ({ ...row, dossier_id: ids.lease, version: 1 })) });
    }
    if (leaseMode && api === checkRoute) {
      if (request.method() === 'GET') return respond({ enabled: true, documents: leaseDocuments });
      assert.equal(request.headers().authorization, 'Bearer p2-token');
      if (modelUnavailable) return respond({ error: { code: 'ERR-LEASE-CHECK-UNAVAILABLE',
        message: 'Tạm thời chưa đọc được hợp đồng. Bạn vẫn có thể mở tệp để kiểm tra.' } }, 503);
      return respond({ dossier_id: ids.lease, dossier_version: lease.version, document_id: body.document_id, reason: null,
        checks: [
          { field: 'valid_from', status: 'MATCH', declared: '2026-12-01', observed: '2026-12-01' },
          { field: 'valid_to', status: 'MISMATCH', declared: '2027-12-01', observed: '2027-11-30' },
        ] });
    }
    if (api === '/portal/property/persons/search') {
      return respond({
        items: [{
          id: ids.personA,
          full_name: 'Cư dân Hộ chiếu',
          phone_masked: '***4567',
          email_masked: 'p***@example.invalid',
          entity_type: 'INDIVIDUAL',
          identity_type: 'PASSPORT',
          identity_suffix: '6543',
          residency_type: 'TEMPORARY',
          units: [{ id: ids.unitA, unit_number: 'A-1201', building_name: 'Tòa A' }],
        }],
        has_more: false,
      });
    }
    if (api === '/units/search') {
      return respond({
        items: [
          { id: ids.unitA, unit_number: 'A-1201', floor: 12, building_id: ids.building, building_code: 'A', building_name: 'Tòa A', status: 'vacant', area_m2: 80 },
          { id: ids.unitB, unit_number: 'A-1202', floor: 12, building_id: ids.building, building_code: 'A', building_name: 'Tòa A', status: 'occupied', area_m2: 85 },
        ],
        has_more: false,
      });
    }
    if (api === '/import-runs/template') {
      const residentTpl = url.searchParams.get('target_kind') === 'RESIDENTS';
      return route.fulfill({
        status: 200,
        headers: {
          'Content-Type': 'text/csv; charset=utf-8',
          'Content-Disposition': `attachment; filename="${residentTpl ? 'resident-import-template.csv' : 'unit-import-template.csv'}"`,
        },
        body: residentTpl ? 'unit_number,full_name,relationship_type,phone\n' : 'unit_number,floor,area_m2,status\n',
      });
    }
    if (api === '/import-runs' && request.method() === 'POST') return respond(runState, 201);
    if (api === `/import-runs/${ids.runId}/preview`) {
      runState = { ...runState, status: 'PREVIEWED', valid_rows: 2, warning_rows: 1, error_rows: 0, skipped_rows: 0, version: 2, previewed_at: '2026-12-01T10:05:00Z' };
      return respond(runState);
    }
    if (api === `/import-runs/${ids.runId}/apply`) {
      runState = { ...runState, status: 'APPLIED', applied_rows: 2, version: 3, applied_at: '2026-12-01T10:06:00Z' };
      return respond(runState);
    }
    if (api === `/import-runs/${ids.runId}/rows`) {
      return respond({
        items: [
          { row_number: 1, status: runState.status === 'APPLIED' ? 'IMPORTED' : 'VALIDATED', issues: [] },
          { row_number: 2, status: runState.status === 'APPLIED' ? 'IMPORTED' : 'WARNING', issues: [{ code: 'WARN-EXISTING-PERSON', column: 'identity_number', message: 'Khớp hồ sơ hiện có.' }] },
        ],
        page: 1,
        page_size: 100,
        total: 2,
      });
    }
    if (api === '/portal/capabilities') return respond({ items: [] });
    if (api === '/notifications' || api === '/service-requests') return respond({ items: [], total: 0, page: 1, page_size: 20 });
    if (api.startsWith('/portal/overview') || api === '/staff/overview') return respond({ queues: [], metrics: {}, work_items: [], recent_outcomes: [] });
    return respond({ items: [] });
  });

  const page = await context.newPage();
  page.on('pageerror', err => errors.push(err.message));

  try {
    await page.goto(baseUrl);
    await page.getByLabel('Tên đăng nhập').fill('cskh_p2');
    await page.getByLabel('Mật khẩu').fill('Priority2TestPass!');
    await page.getByRole('button', { name: 'Đăng nhập', exact: true }).click();

    // 1. PersonLookup by identity (PASSPORT) + LocationLookup prefix search
    await page.getByRole('navigation', { name: 'Điều hướng chính' }).getByRole('button', { name: 'Dịch vụ cư dân', exact: true }).click();
    if (leaseMode) {
      await page.getByRole('navigation', { name: 'Phân hệ dịch vụ cư dân' }).getByRole('button', { name: 'Hồ sơ', exact: true }).click();
      await page.getByRole('button', { name: 'Chi tiết hồ sơ', exact: true }).click();
      const panel = page.getByRole('region', { name: 'Đối chiếu thời hạn hợp đồng thuê' });
      const file = panel.getByLabel('Ảnh hợp đồng', { exact: true });
      const run = panel.getByRole('button', { name: 'Kiểm tra ảnh hợp đồng', exact: true });
      await file.waitFor();
      check('Lease check waits for an explicitly selected image and user request', await run.isDisabled()
        && !calls.some(call => call.api === checkRoute && call.method === 'POST'));
      await file.selectOption(ids.photoA);
      await run.click();
      await panel.getByRole('alert').getByText('Tạm thời chưa đọc được hợp đồng. Bạn vẫn có thể mở tệp để kiểm tra.').waitFor();
      check('Model outage leaves the manual approval available', await page.getByRole('button', { name: 'Phê duyệt', exact: true }).isEnabled());
      modelUnavailable = false;
      await file.selectOption(ids.photoB);
      await run.click();
      await panel.getByRole('row', { name: /Ngày bắt đầu thuê.*Khớp/ }).waitFor();
      check('Lease check sends the selected document and the dossier version', calls.some(call => call.api === checkRoute
        && call.body?.document_id === ids.photoB && call.body.expected_dossier_version === lease.version));
      check('Lease check shows the declared and observed dates with their separate statuses',
        await panel.getByRole('row', { name: /Ngày kết thúc thuê.*2027-12-01.*2027-11-30.*Không khớp/ }).isVisible());
      await file.selectOption(ids.photoA);
      check('Changing the image clears the result', !await panel.getByRole('table').count());
      check('No approval command or browser error during the check', !errors.length
        && !calls.some(call => call.method === 'POST' && call.api.endsWith('/actions')));
      console.log(`AI-08 UX: ${checks.length} checks passed.`);
      return;
    }
    const personBox = page.getByRole('group', { name: 'Tra cứu hồ sơ cá nhân' });
    await personBox.getByLabel('Tìm theo').selectOption('identity');
    await personBox.getByLabel('Loại giấy tờ').selectOption('PASSPORT');
    await personBox.getByRole('button', { name: 'Hiện số giấy tờ' }).click();
    await personBox.getByLabel('Số giấy tờ định danh').fill('P9876543');
    await personBox.getByRole('button', { name: 'Tra cứu', exact: true }).click();
    await personBox.getByText('Cư dân Hộ chiếu').waitFor();
    check(
      'P2-UX-01 PersonLookup searches by identity_type=PASSPORT',
      calls.some(c => c.api === '/portal/property/persons/search' && c.body?.method === 'identity' && c.body?.identity_type === 'PASSPORT')
    );

    const locBox = page.getByRole('group', { name: 'Tra cứu căn hộ và khu vực' });
    await locBox.getByLabel(/Tìm theo tiền tố mã căn/).check();
    await locBox.getByLabel('Mã căn hộ').fill('A-12');
    await locBox.getByRole('button', { name: 'Tra cứu', exact: true }).click();
    await locBox.getByText('A-1202').waitFor();
    check(
      'P2-UX-02 LocationLookup prefix search returns matching apartments',
      calls.some(c => c.api === '/units/search' && c.search.includes('prefix=true'))
    );

    // 2. Truncated /portal/options filter + paginated DossiersPanel
    await page.getByRole('navigation', { name: 'Phân hệ dịch vụ cư dân' }).getByRole('button', { name: 'Hồ sơ', exact: true }).click();
    await page.getByLabel('Lọc nhanh mã căn').fill('A-1202');
    await page.getByRole('heading', { name: 'Hồ sơ trang 1' }).waitFor();
    check(
      'P2-UX-03 PortalManagementView shows quick unit filter when truncated',
      calls.some(c => c.api === '/portal/options' && c.search.includes('unit_q=A-1202'))
    );

    await page.getByLabel('Lọc theo loại hồ sơ').selectOption('INITIAL_OWNER');
    await page.getByRole('button', { name: 'Trang sau', exact: true }).click();
    await page.getByRole('heading', { name: 'Hồ sơ trang 2' }).waitFor();
    check(
      'P2-UX-04 DossiersPanel filters by kind and paginates server-side',
      calls.some(c => c.api === '/portal/dossiers' && c.search.includes('kind=INITIAL_OWNER') && c.search.includes('page=2'))
    );

    // 3. ImportRunsView RESIDENTS bulk CSV flow
    await page.getByRole('navigation', { name: 'Điều hướng chính' }).getByRole('button', { name: /Nhập dữ liệu/ }).click();
    await page.getByLabel('Hồ sơ cư dân & chủ sở hữu').check();
    await page.getByRole('button', { name: 'Tải mẫu CSV', exact: true }).click();
    await page.getByLabel('Mã tòa nhà').fill('A');
    const csvBuffer = Buffer.from(
      'unit_number,full_name,relationship_type,phone,identity_type,identity_number\n' +
      'A-1201,Nguyen Van A,owner,0912345678,CCCD,001090012345\n' +
      'A-1202,Nguyen Van A,owner,0912345678,CCCD,001090012345\n',
      'utf8'
    );
    await page.locator('#unit-import-file').setInputFiles({ name: 'residents.csv', mimeType: 'text/csv', buffer: csvBuffer });
    await page.getByRole('button', { name: 'Tải CSV lên', exact: true }).click();
    await page.getByRole('button', { name: 'Kiểm tra dữ liệu', exact: true }).click();
    await page.getByRole('button', { name: 'Áp dụng vào database', exact: true }).click();
    await page.getByText('Đã nhập 2 dòng.').waitFor();
    check(
      'P2-UX-05 ImportRunsView completes RESIDENTS CSV template, upload, preview, and apply',
      calls.some(c => c.api === '/import-runs/template' && c.search.includes('target_kind=RESIDENTS')) &&
      calls.some(c => c.api === '/import-runs' && c.search.includes('target_kind=RESIDENTS')) &&
      calls.some(c => c.api === `/import-runs/${ids.runId}/preview` && c.body?.mapping?.relationship_type === 'relationship_type') &&
      calls.some(c => c.api === `/import-runs/${ids.runId}/apply`)
    );

    check('P2-UX-06 Zero unhandled browser errors', errors.length === 0);
    console.log(`PRIORITY 2 UX: ${checks.length} checks passed.`);
  } finally {
    await context.close().catch(() => {});
    await browser.close();
  }
})().catch(error => {
  console.error(error);
  process.exit(1);
});
