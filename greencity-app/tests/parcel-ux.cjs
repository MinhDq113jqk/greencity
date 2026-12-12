const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { randomUUID } = require('node:crypto');
const { chromium } = require('playwright');

const output = path.resolve(__dirname, '../artifacts/parcel-ux');
fs.mkdirSync(output, { recursive: true });

const token = randomUUID();
const correlationId = randomUUID();
const siteId = randomUUID();
const buildingId = randomUUID();
const otherBuildingId = randomUUID();
const unitId = randomUUID();
const otherUnitId = randomUUID();
const parcelId = randomUUID();
const recipientId = randomUUID();
const otherRecipientId = randomUUID();
const user = {
  account_id: randomUUID(), tenant_id: randomUUID(), username: 'cskh.parcel.browser', full_name: 'Nhân viên CSKH',
  roles: ['cskh'], active_site_id: siteId, allowed_sites: [{ id: siteId, code: 'CENTRAL', name: 'GreenCity Central' }],
};
let parcel = {
  id: parcelId, tenant_id: user.tenant_id, site_id: siteId, building_id: buildingId, unit_id: unitId,
  recipient_person_id: null, parcel_code: 'P-UX-001', carrier_reference: 'carrier-001',
  recipient_name_snapshot: 'Người nhận demo', recipient_contact_snapshot: '09******12', storage_location: 'Locker A-01',
  pin_attempt_count: 0, pin_locked_until: null, status: 'RECEIVED', received_at: '2026-09-17T02:00:00Z',
  ready_for_pickup_at: null, handed_over_at: null, handed_over_by_id: null, exception_reason: null,
  created_by_id: user.account_id, updated_by_id: user.account_id, version: 1,
  created_at: '2026-09-17T02:00:00Z', updated_at: '2026-09-17T02:00:00Z',
};
const evidence = {
  id: randomUUID(), parcel_id: parcelId, original_name: 'locker.png', mime_type: 'image/png',
  size_bytes: 68,
  sha256: 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa',
  created_at: '2026-09-17T02:01:00Z',
};
const evidencePng = Buffer.from(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=',
  'base64',
);

(async () => {
  const browser = await chromium.launch({ headless: true, channel: 'msedge' });
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: 'vi-VN', reducedMotion: 'reduce' });
  const page = await context.newPage();
  const requests = [];
  const errors = [];
  let labelReads = 0;
  let markObsoleteReadStarted;
  const obsoleteReadStarted = new Promise(resolve => { markObsoleteReadStarted = resolve; });
  let releaseObsoleteRead;
  const obsoleteRead = new Promise(resolve => { releaseObsoleteRead = resolve; });
  page.on('pageerror', error => errors.push(error.message));
  await context.route('**/api/v1/**', async route => {
    const request = route.request();
    const url = new URL(request.url());
    const headers = { 'Content-Type': 'application/json', 'X-Correlation-ID': correlationId };
    const body = request.headers()['content-type']?.includes('application/json') && request.postData()
      ? request.postDataJSON() : null;
    requests.push({ path: url.pathname, method: request.method(), body, authorization: request.headers().authorization, idempotencyKey: request.headers()['idempotency-key'] });
    const respond = (payload, status = 200) => route.fulfill({ status, headers, body: JSON.stringify(payload) });
    if (url.pathname.endsWith('/auth/login')) return respond({ access_token: token });
    if (url.pathname.endsWith('/auth/me')) return respond(user);
    if (url.pathname.endsWith('/service-requests') && request.method() === 'GET') return respond({ items: [], page: 1, page_size: 20, total: 0 });
    if (url.pathname.endsWith('/notifications') && request.method() === 'GET') return respond({ items: [] });
    if (url.pathname.endsWith('/ai/parcels/extract-label')) {
      if (request.method() === 'GET') return respond({ enabled: true, buildings: [
        { id: buildingId, code: 'B1', name: 'Tòa thử nghiệm' },
        { id: otherBuildingId, code: 'B2', name: 'Tòa thử nghiệm thứ hai' },
      ] });
      assert.equal(request.headers()['content-type'], 'image/png');
      assert.deepEqual(request.postDataBuffer(), evidencePng);
      labelReads += 1;
      assert.equal(url.searchParams.get('building_id'), labelReads === 4 ? otherBuildingId : buildingId);
      if (labelReads === 1) return respond({ error: { code: 'ERR-PARCEL-LABEL-UNAVAILABLE',
        message: 'Tạm thời chưa đọc được tem. Bạn vẫn có thể nhập thông tin bưu phẩm bằng tay.' } }, 503);
      if (labelReads === 3) {
        markObsoleteReadStarted();
        await obsoleteRead;
        return respond({
          label: { carrier_name: null, carrier_reference: 'OBSOLETE01', recipient_name: null, phone_digits: null, unit_hint: null },
          candidates: [],
        }).catch(() => {});
      }
      if (labelReads === 4) return respond({
        label: { carrier_name: null, carrier_reference: 'DEMO67890', recipient_name: null,
          phone_digits: null, unit_hint: '0201' },
        candidates: [{ unit_id: otherUnitId, unit_number: 'B2-0201', recipient_person_id: otherRecipientId,
          recipient_name: 'Người nhận của tem thứ hai', reasons: ['UNIT_CODE', 'NAME'] }],
      });
      return respond({
        label: { carrier_name: 'Hãng thử', carrier_reference: 'DEMO12345', recipient_name: 'Tên trên tem',
          phone_digits: '0001', unit_hint: '0101' },
        candidates: [{ unit_id: unitId, unit_number: 'B1-0101', recipient_person_id: recipientId,
          recipient_name: 'Tên trong danh mục', reasons: ['UNIT_CODE', 'PHONE_SUFFIX'] }],
      });
    }
    if (url.pathname.endsWith('/parcels') && request.method() === 'GET') return respond({ items: [parcel], page: 1, page_size: 50, total: 1 });
    if (url.pathname.endsWith('/parcels') && request.method() === 'POST') {
      parcel = { ...parcel, ...body, id: randomUUID(), recipient_person_id: body.recipient_person_id || null, status: 'RECEIVED', version: 1, pin_attempt_count: 0, created_at: '2026-09-17T02:00:00Z', updated_at: '2026-09-17T02:00:00Z' };
      return respond(parcel, 201);
    }
    if (url.pathname.endsWith(`/parcels/${parcel.id}/case`) && request.method() === 'GET') return respond({ error: { code: 'ERR-SCOPE-NOTFOUND', message: 'Chưa có Case.', correlation_id: correlationId } }, 404);
    if (url.pathname.endsWith(`/parcels/${parcel.id}/incident`) && request.method() === 'GET') return respond({ error: { code: 'ERR-SCOPE-NOTFOUND', message: 'Chưa có incident.', correlation_id: correlationId } }, 404);
    if (url.pathname.endsWith(`/parcels/${parcel.id}/evidence/${evidence.id}/signed-link`) && request.method() === 'GET') {
      return respond({
        url: `/api/v1/parcels/${parcel.id}/evidence/${evidence.id}/content?signed_token=ux-signed-token`,
        expires_at: '2026-09-17T03:01:00Z',
      });
    }
    if (url.pathname.endsWith(`/parcels/${parcel.id}/evidence/${evidence.id}/content`) && request.method() === 'GET') {
      return route.fulfill({ status: 200, headers: { 'Content-Type': 'image/png', 'X-Correlation-ID': correlationId }, body: evidencePng });
    }
    if (url.pathname.endsWith(`/parcels/${parcel.id}/evidence`) && request.method() === 'GET') return respond({ items: [evidence] });
    if (url.pathname.endsWith(`/parcels/${parcel.id}/timeline`) && request.method() === 'GET') return respond({ items: [] });
    if (url.pathname.endsWith(`/parcels/${parcel.id}/ready`)) {
      parcel = { ...parcel, status: 'READY_FOR_PICKUP', ready_for_pickup_at: '2026-09-17T02:05:00Z', version: parcel.version + 1 };
      return respond(parcel);
    }
    if (url.pathname.endsWith(`/parcels/${parcel.id}/handover`)) {
      parcel = { ...parcel, status: 'HANDED_OVER', handed_over_at: '2026-09-17T02:06:00Z', handed_over_by_id: user.account_id, version: parcel.version + 1 };
      return respond(parcel);
    }
    return respond({ error: { code: 'ERR-NOTFOUND', message: 'Không tìm thấy.', correlation_id: correlationId } }, 404);
  });

  try {
    await page.goto(process.env.UX_BASE_URL || 'http://127.0.0.1:3000/');
    await page.getByLabel('Tên đăng nhập').fill(user.username);
    await page.getByLabel('Mật khẩu', { exact: true }).fill('browser-only-password');
    await page.getByRole('button', { name: 'Đăng nhập', exact: true }).click();
    await page.getByRole('navigation', { name: 'Điều hướng chính' }).getByRole('button', { name: 'Bưu phẩm và bàn giao', exact: true }).click();
    await page.getByRole('heading', { name: 'Tiếp nhận và bàn giao bưu phẩm', exact: true }).waitFor();
    await page.getByText('P-UX-001', { exact: true }).first().waitFor();
    await page.getByRole('button', { name: 'Xem bằng chứng locker.png', exact: true }).click();
    await page.getByRole('img', { name: 'Xem trước locker.png', exact: true }).waitFor();
    await page.getByRole('button', { name: 'Đóng xem', exact: true }).click();

    await page.getByRole('button', { name: 'Tiếp nhận bưu phẩm', exact: true }).click();
    await page.getByLabel('Tòa nhà để đối chiếu').selectOption(buildingId);
    await page.getByLabel('Ảnh tem bưu phẩm', { exact: true }).setInputFiles({
      name: 'synthetic-label.png', mimeType: 'image/png', buffer: evidencePng,
    });
    await page.locator('#parcel-intake-code').fill('P-UX-002');
    await page.locator('#parcel-intake-name').fill('Nguyễn Người Nhận');
    await page.locator('#parcel-intake-pin').fill('1234');
    const readLabel = page.getByRole('button', { name: 'Đọc tem', exact: true });
    await readLabel.click();
    await page.getByText('Tạm thời chưa đọc được tem. Bạn vẫn có thể nhập thông tin bưu phẩm bằng tay.').waitFor();
    assert.equal(await page.locator('#parcel-intake-name').isEditable(), true);
    await readLabel.click();
    await page.getByText('DEMO12345', { exact: true }).waitFor();
    assert.equal(await page.locator('#parcel-intake-carrier').inputValue(), '');
    assert.equal(requests.filter(item => item.path.endsWith('/api/v1/parcels') && item.method === 'POST').length, 0);
    await page.getByRole('button', { name: 'Dùng căn hộ B1-0101', exact: true }).click();
    assert.equal(await page.locator('#parcel-intake-unit').inputValue(), unitId);
    assert.equal(await page.locator('#parcel-intake-person').inputValue(), recipientId);
    assert.equal(await page.locator('#parcel-intake-carrier').inputValue(), 'DEMO12345');
    assert.equal(await page.locator('#parcel-intake-name').inputValue(), 'Nguyễn Người Nhận');
    assert.equal(await page.locator('#parcel-intake-contact').inputValue(), '');
    assert.equal(await page.locator('#parcel-intake-pin').inputValue(), '1234');

    await page.getByLabel('Ảnh tem bưu phẩm', { exact: true }).setInputFiles({
      name: 'second-synthetic-label.png', mimeType: 'image/png', buffer: evidencePng,
    });
    assert.equal(await page.locator('#parcel-intake-carrier').inputValue(), '');
    assert.equal(await page.locator('#parcel-intake-unit').inputValue(), '');
    assert.equal(await page.locator('#parcel-intake-person').inputValue(), '');
    assert.equal(await page.locator('#parcel-intake-name').inputValue(), 'Nguyễn Người Nhận');
    await readLabel.click();
    await obsoleteReadStarted;
    await page.locator('#parcel-intake-building').fill(otherBuildingId);
    await readLabel.waitFor();
    releaseObsoleteRead();
    await readLabel.click();
    await page.getByText('DEMO67890', { exact: true }).waitFor();
    assert.equal(await page.getByText('OBSOLETE01', { exact: true }).count(), 0);
    const useOtherUnit = page.getByRole('button', { name: 'Dùng căn hộ B2-0201', exact: true });
    await useOtherUnit.click();
    await page.locator('#parcel-intake-unit').fill(unitId);
    assert.equal(await page.locator('#parcel-intake-person').inputValue(), '');
    await useOtherUnit.click();
    assert.equal(await page.locator('#parcel-intake-person').inputValue(), otherRecipientId);
    await page.getByRole('button', { name: 'Lưu bưu phẩm', exact: true }).click();
    await page.getByText('P-UX-002', { exact: true }).first().waitFor();

    const openIntake = page.getByRole('button', { name: 'Tiếp nhận bưu phẩm', exact: true });
    const closeIntake = page.getByRole('button', { name: 'Đóng form tiếp nhận', exact: true });
    await openIntake.click();
    await page.getByLabel('Tòa nhà để đối chiếu').selectOption(buildingId);
    await closeIntake.click();
    await openIntake.click();
    assert.equal(await page.locator('#parcel-intake-building').inputValue(), buildingId);
    assert.equal(await page.locator('#parcel-intake-unit').inputValue(), '');
    await closeIntake.click();

    await page.getByRole('button', { name: 'Đánh dấu sẵn sàng', exact: true }).click();
    await page.getByText('Chờ người nhận', { exact: true }).first().waitFor();
    await page.getByLabel('PIN người nhận').fill('1234');
    await page.getByRole('button', { name: 'Xác nhận bàn giao', exact: true }).click();
    await page.getByText('Đã bàn giao', { exact: true }).first().waitFor();

    await page.setViewportSize({ width: 390, height: 844 });
    const intakeBounds = await openIntake.boundingBox();
    assert.ok(intakeBounds && intakeBounds.width > 150 && intakeBounds.height <= 64);
    const noHorizontalOverflow = await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1);
    assert.equal(noHorizontalOverflow, true, 'parcel desk must not create horizontal overflow on a small viewport');
    await page.screenshot({ path: path.join(output, 'parcel-handover-mobile.png'), fullPage: true });

    const parcelRequests = requests.filter(item => item.path.startsWith('/api/v1/parcels'));
    const commands = parcelRequests.filter(item => item.method !== 'GET');
    assert.deepEqual(commands.map(item => item.method), ['POST', 'POST', 'POST']);
    assert.equal(commands[0].body.building_id, otherBuildingId);
    assert.equal(commands[0].body.unit_id, otherUnitId);
    assert.equal(commands[0].body.recipient_person_id, otherRecipientId);
    assert.equal(commands[0].body.carrier_reference, 'DEMO67890');
    assert.ok(parcelRequests.every(item => item.authorization === `Bearer ${token}`));
    assert.ok(commands.every(item => typeof item.idempotencyKey === 'string' && item.idempotencyKey.length > 0));
    assert.ok(commands.every(item => !/tenant_id|site_id|role/.test(JSON.stringify(item.body))));
    const bodyText = await page.locator('body').innerText();
    assert.equal(bodyText.includes('1234'), false, 'plaintext PIN must not be rendered after handover');
    assert.doesNotMatch(bodyText, /magic bytes|PIN attempts|Bản ghi terminal|hash ở backend|số liệu đã lưu người nhận|Liên hệ số liệu đã lưu|Timeline audit/i);
    assert.equal(errors.length, 0);
    fs.writeFileSync(path.join(output, 'test-results.json'), JSON.stringify({ passed: 35, errors }, null, 2));
    console.log('PARCEL UX: 35 checks passed.');
  } finally {
    releaseObsoleteRead();
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
