const assert = require('node:assert/strict');
const { randomUUID } = require('node:crypto');
const { chromium } = require('playwright');

const baseUrl = process.env.UX_BASE_URL || 'http://127.0.0.1:4179';

(async () => {
  const browser = await chromium.launch({ headless: true, channel: 'msedge' });
  const contexts = [];
  const checks = [];
  const errors = [];
  const commands = [];
  const check = (name, ok = true) => {
    assert.ok(ok, name);
    checks.push(name);
    console.log(`PASS ${name}`);
  };

  const ids = Object.fromEntries(
    ['site', 'building', 'unit', 'cskh', 'resident', 'personA', 'personB', 'regPassport'].map(k => [k, randomUUID()])
  );

  const openRole = async role => {
    const context = await browser.newContext({ viewport: { width: 1440, height: 960 }, locale: 'vi-VN' });
    contexts.push(context);
    await context.route('**/api/v1/**', async route => {
      const request = route.request();
      const url = new URL(request.url());
      const api = url.pathname.replace('/api/v1', '');
      const body = request.postData() ? request.postDataJSON() : null;
      const respond = (data, status = 200) =>
        route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(data) });

      if (request.method() === 'POST') commands.push({ role, api, body });
      if (api === '/auth/login') return respond({ access_token: `p1-${role}-token` });
      if (api === '/auth/me') {
        return respond({
          account_id: ids[role],
          tenant_id: randomUUID(),
          username: `${role}_p1`,
          full_name: role === 'cskh' ? 'CSKH P1' : 'Alex Foreign',
          roles: [role],
          active_site_id: ids.site,
          allowed_sites: [{ id: ids.site, code: 'GC-P1', name: 'GreenCity P1' }],
          resident_person_id: role === 'resident' ? ids.personA : null,
          resident_unit_ids: role === 'resident' ? [ids.unit] : [],
        });
      }
      if (api === '/portal/options') {
        return respond({
          buildings: [{ id: ids.building, name: 'Tòa A' }],
          units: [{ id: ids.unit, unit_number: 'A-1201', building_id: ids.building }],
        });
      }
      if (api === '/units/search') {
        return respond({
          items: [{ id: ids.unit, unit_number: 'A-1201', floor: 12, building_id: ids.building, building_code: 'A', building_name: 'Tòa A', status: 'reserved', area_m2: 88.5 }],
          has_more: false,
        });
      }
      if (api === `/units/${ids.unit}/360`) {
        return respond({
          id: ids.unit,
          unit_number: 'A-1201',
          floor: 12,
          area_m2: 88.5,
          status: 'reserved',
          version: 2,
          building_id: ids.building,
          building_code: 'A',
          building_name: 'Tòa A',
          site_id: ids.site,
          site_code: 'GC-P1',
          site_name: 'GreenCity P1',
          residents_visible: true,
          residents: [
            {
              person_id: ids.personA,
              full_name: 'Nguyễn Văn Chủ A',
              phone_masked: '***3344',
              email_masked: '',
              relationship_type: 'owner',
              is_active: true,
              ownership_ratio: '0.6000',
              valid_from: '2026-09-01',
              valid_to: null,
              entity_type: 'INDIVIDUAL',
              identity_type: 'CCCD',
              identity_suffix: '2345',
              residency_type: 'PERMANENT',
            },
            {
              person_id: ids.personB,
              full_name: 'Công ty Đầu tư Xanh',
              phone_masked: '***3344',
              email_masked: 'i***@example.invalid',
              relationship_type: 'owner',
              is_active: true,
              ownership_ratio: '0.4000',
              valid_from: '2026-09-01',
              valid_to: null,
              entity_type: 'ORGANIZATION',
              identity_type: 'TAX_ID',
              identity_suffix: '0405',
              residency_type: null,
            },
          ],
        });
      }
      if (api === '/portal/property/persons' && request.method() === 'POST') {
        return respond({
          id: ids.personA,
          full_name: body.full_name,
          phone_masked: '***3344',
          email_masked: '',
          entity_type: body.entity_type || 'INDIVIDUAL',
          identity_type: body.identity_type,
          identity_suffix: '2345',
          residency_type: body.residency_type || null,
          duplicate_contact_count: 1,
        }, 201);
      }
      if (api === '/portal/property/persons/search') {
        return respond({
          items: [{
            id: ids.personB,
            full_name: 'Công ty Đầu tư Xanh',
            phone_masked: '***3344',
            email_masked: 'i***@example.invalid',
            entity_type: 'ORGANIZATION',
            identity_type: 'TAX_ID',
            identity_suffix: '0405',
            units: [],
          }],
          has_more: false,
        });
      }
      if (api === `/portal/property/units/${ids.unit}/history`) {
        return respond({ unit: { id: ids.unit }, profiles: [], leases: [], liabilities: [], relationships: [], dossiers: [], events: [] });
      }
      if (api === '/portal/dossiers' && request.method() === 'POST') {
        return respond({ id: randomUUID(), ...body, status: 'SUBMITTED', version: 1, created_at: '2026-12-01T10:00:00Z' }, 201);
      }
      if (api === '/portal/dossiers') return respond({ items: [] });
      if (api === '/portal/resident-registrations' && request.method() === 'POST') {
        return respond({ id: ids.regPassport, status: 'SUBMITTED', version: 1, next_action: 'CONTACT_OWNER' }, 201);
      }
      if (api === '/portal/resident-registrations/review') {
        return respond({
          items: [{
            id: ids.regPassport,
            version: 1,
            status: 'SUBMITTED',
            full_name: 'Alex Foreign',
            unit_number: 'A-1201',
            building_name: 'Tòa A',
            relationship_type: 'tenant',
            residency_type: 'TEMPORARY',
            identity_type: 'PASSPORT',
            identity_suffix: '6543',
            birth_date: '1991-08-19',
            phone_masked: '***4567',
            email_masked: 'a***@example.invalid',
            owner_confirmed: true,
            existing_account: false,
            duplicate_identity: false,
            matching_people: [],
          }],
          has_more: false,
        });
      }
      if (api === `/portal/resident-registrations/review/${ids.regPassport}/decision`) {
        return respond({
          id: ids.regPassport,
          status: 'APPROVED',
          version: 2,
          delivery: 'COUNTER',
          activation_delivery: 'COUNTER',
          token: 'COUNTER-TOKEN-123456789012345678901234567890',
          expires_at: '2026-12-01T12:00:00Z',
        });
      }
      if (api === '/portal/profile') {
        return respond({
          person: {
            id: ids.personA,
            full_name: 'Alex Foreign',
            phone: '+84901234567',
            phone_masked: '***4567',
            email: 'alex.contact@example.invalid',
            email_masked: 'a***@example.invalid',
            account_email: 'alex.verified@example.invalid',
            account_email_verified_at: '2026-12-01T09:00:00Z',
            entity_type: 'INDIVIDUAL',
            birth_date: '1991-08-19',
            identity_type: 'PASSPORT',
            identity_suffix: '6543',
            nationality: 'Singapore',
            residency_type: 'TEMPORARY',
            emergency_contact: 'Embassy +842438489168',
          },
          units: [{ id: ids.unit, unit_number: 'A-1201', building_id: ids.building, building_name: 'Tòa A', area_m2: 88.5, permissions: ['profile', 'documents', 'requests', 'parking', 'booking', 'finance', 'payment'] }],
          selected_unit_id: ids.unit,
          relationships: [{ relationship_type: 'tenant', valid_from: '2026-09-01', valid_to: null, ownership_ratio: null }],
          relationship_history: [],
          presence: null,
          liability: null,
        });
      }
      if (api === '/portal/capabilities') return respond({ items: [] });
      if (api === '/notifications' || api === '/resident/notifications') return respond({ items: [], total: 0, unread_count: 0, page: 1, page_size: 20 });
      if (api === '/service-requests' || api === '/resident/service-requests') return respond({ items: [], total: 0, page: 1, page_size: 20 });
      if (api === '/resident/service-request-options') return respond({ buildings: [], units: [], categories: [] });
      if (api.startsWith('/portal/overview') || api === '/staff/overview') return respond({ queues: [], metrics: {}, work_items: [], recent_outcomes: [] });
      return respond({ items: [] });
    });

    const page = await context.newPage();
    page.on('pageerror', err => errors.push(`${role}: ${err.message}`));
    await page.goto(baseUrl);
    if (role !== 'public') {
      await page.getByLabel('Tên đăng nhập').fill(`${role}_p1`);
      await page.getByLabel('Mật khẩu').fill('Priority1TestPass!');
      await page.getByRole('button', { name: 'Đăng nhập', exact: true }).click();
    }
    return page;
  };

  try {
    // 1. Public resident registration with PASSPORT, Show/Hide toggle, and Copy buttons.
    const pub = await openRole('public');
    await pub.getByRole('button', { name: 'Đăng ký cư dân' }).click();
    await pub.getByLabel('Mã khu đô thị').fill('GC-P1');
    await pub.getByLabel('Mã tòa nhà').fill('A');
    await pub.getByLabel('Mã căn hộ').fill('A-1201');
    await pub.getByLabel('Quan hệ với căn hộ').selectOption('tenant');
    await pub.getByLabel('Tình trạng cư trú khai báo').selectOption('TEMPORARY');
    await pub.getByLabel('Họ và tên trên giấy tờ định danh').fill('Alex Foreign');
    await pub.getByLabel('Ngày sinh').fill('1991-08-19');
    await pub.getByLabel('Loại giấy tờ định danh').selectOption('PASSPORT');
    const passportInput = pub.getByLabel('Số hộ chiếu');
    assert.equal(await passportInput.getAttribute('type'), 'password');
    await pub.getByRole('button', { name: 'Hiện số định danh' }).click();
    assert.equal(await passportInput.getAttribute('type'), 'text');
    await passportInput.fill('P9876543');
    await pub.getByLabel('Số điện thoại').fill('0901234567');
    await pub.getByRole('button', { name: 'Gửi hồ sơ' }).click();
    await pub.getByRole('heading', { name: 'Đã gửi hồ sơ đăng ký' }).waitFor();
    check(
      'P1-UX-01 Public PASSPORT registration supports show/hide toggle and copy buttons',
      (await pub.getByRole('button', { name: 'Sao chép mã hồ sơ' }).isVisible()) &&
      (await pub.getByRole('button', { name: 'Sao chép mã tra cứu' }).isVisible()) &&
      commands.some(c => c.api === '/portal/resident-registrations' && c.body.identity_type === 'PASSPORT' && c.body.identity_number === 'P9876543')
    );

    // 2. CSKH: Unit 360 status 'reserved' + resident metadata, create person without email, INITIAL_OWNER, HANDOVER, and PASSPORT review.
    const cskh = await openRole('cskh');
    await cskh.getByRole('navigation', { name: 'Điều hướng chính' }).getByRole('button', { name: 'Tra cứu căn hộ', exact: true }).click();
    await cskh.getByLabel('Mã căn hộ hoặc mã hồ sơ căn hộ').fill('A-1201');
    await cskh.getByRole('button', { name: 'Tra cứu', exact: true }).click();
    await cskh.getByRole('button', { name: 'Chọn căn hộ', exact: true }).click();
    await cskh.getByRole('heading', { name: 'Căn hộ A-1201' }).waitFor();
    const u360Text = await cskh.locator('.unit-360-page').textContent();
    check(
      'P1-UX-02 Unit 360 normalizes lowercase reserved status and displays owner ID/entity metadata',
      u360Text.includes('Đã giữ chỗ / đặt cọc') &&
      !u360Text.includes('Không xác định') &&
      u360Text.includes('***2345') &&
      u360Text.includes('***0405') &&
      u360Text.includes('Tổ chức')
    );

    await cskh.getByRole('navigation', { name: 'Điều hướng chính' }).getByRole('button', { name: 'Dịch vụ cư dân', exact: true }).click();
    const property = cskh.locator('.property-workflow');
    await property.getByRole('button', { name: 'Thêm hồ sơ cá nhân', exact: true }).click();
    const personForm = property.getByRole('form', { name: 'Thêm hồ sơ cá nhân' });
    await personForm.getByLabel('Họ tên').fill('Nguyễn Văn Chủ A');
    await personForm.getByLabel('Số điện thoại').fill('0911223344');
    await personForm.getByLabel('Loại giấy tờ định danh').selectOption('CCCD');
    await personForm.getByRole('button', { name: 'Hiện số giấy tờ' }).click();
    await personForm.getByLabel('Số giấy tờ định danh').fill('001085012345');
    await personForm.getByRole('button', { name: 'Thêm hồ sơ cá nhân', exact: true }).click();
    await property.getByRole('heading', { name: 'Đã tạo hồ sơ cá nhân' }).waitFor();
    const createdCardText = await property.textContent();
    check(
      'P1-UX-03 CSKH creates person without email and sees created ID + duplicate warning',
      createdCardText.includes(ids.personA) &&
      createdCardText.includes('***2345') &&
      createdCardText.includes('cùng số điện thoại hoặc email')
    );

    // Select unit A-1201 then click "Chọn hồ sơ này để thao tác tiếp" -> opens PropertyDossierForm with INITIAL_OWNER prefilled.
    const locLookup = property.getByRole('group', { name: 'Tra cứu căn hộ và khu vực' });
    await locLookup.getByLabel('Mã căn hộ').fill('A-1201');
    await locLookup.getByRole('button', { name: 'Tra cứu', exact: true }).click();
    await locLookup.getByRole('button', { name: 'Chọn căn hộ', exact: true }).click();
    await property.getByRole('button', { name: 'Chọn hồ sơ này để thao tác tiếp' }).click();
    await property.getByRole('heading', { name: 'Lập hồ sơ bất động sản' }).waitFor();
    await property.getByLabel('Nghiệp vụ').selectOption('INITIAL_OWNER');
    await property.getByLabel('Tiêu đề').fill('Ghi nhận chủ sở hữu ban đầu A-1201');
    await property.getByLabel('Căn cứ / mã tài liệu').fill('HDMB-A1201');
    await property.getByLabel('Tỷ lệ sở hữu chủ chính (1 = 100%)').fill('0.6000');
    const coOwnerGroup = property.getByRole('group', { name: 'Thêm người đồng sở hữu' });
    await coOwnerGroup.getByLabel('Mã hồ sơ cá nhân').fill(ids.personB);
    await coOwnerGroup.getByRole('button', { name: 'Tra cứu', exact: true }).click();
    await coOwnerGroup.getByRole('button', { name: 'Chọn hồ sơ', exact: true }).click();
    await property.getByLabel('Tỷ lệ đồng sở hữu').fill('0.4000');
    await property.getByRole('button', { name: 'Thêm vào danh sách đồng sở hữu' }).click();
    await property.getByRole('button', { name: 'Lập hồ sơ', exact: true }).click();
    const initCmd = commands.find(c => c.api === '/portal/dossiers' && c.body?.kind === 'INITIAL_OWNER');
    check(
      'P1-UX-04 CSKH submits INITIAL_OWNER with co-owners (60/40) and open_billing_account',
      Boolean(initCmd) &&
      initCmd.body.valid_to === null &&
      initCmd.body.data.open_billing_account === true &&
      initCmd.body.data.co_owners?.length === 1 &&
      initCmd.body.data.co_owners[0].person_id === ids.personB
    );

    // Structured HANDOVER with Điều 4 fields + disputed_items + followup_owner.
    await property.getByLabel('Nghiệp vụ').selectOption('HANDOVER');
    await property.getByLabel('Tiêu đề').fill('Bàn giao căn A-1201');
    await property.getByLabel('Căn cứ / mã tài liệu').fill('BBBG-PDF-01');
    await property.getByLabel('Mã biên bản').fill('BBBG-A1201');
    await property.getByLabel('Bên bàn giao').fill('Chủ đầu tư GreenCity');
    await property.getByLabel('Chỉ số điện bàn giao (kWh)').fill('125.5');
    await property.getByLabel('Số bộ chìa khóa').fill('3');
    await property.getByLabel('Điều kiện bàn giao, mỗi dòng một mục').fill('Chìa khóa\nCửa ban công');
    await property.getByLabel('Các mục đã nghiệm thu, mỗi dòng một mục').fill('Chìa khóa');
    await property.getByLabel('Mục chưa nghiệm thu / còn bất đồng, mỗi dòng một mục').fill('Cửa ban công');
    await property.getByLabel('Đầu mối theo dõi tồn tại').fill('Tổ kỹ thuật bảo hành');
    await property.getByRole('button', { name: 'Lập hồ sơ', exact: true }).click();
    const hoCmd = commands.find(c => c.api === '/portal/dossiers' && c.body?.kind === 'HANDOVER');
    check(
      'P1-UX-05 CSKH submits structured Điều 4 HANDOVER with disputed_items and followup_owner',
      Boolean(hoCmd) &&
      hoCmd.body.data.keys_count === 3 &&
      hoCmd.body.data.electricity_reading === '125.5' &&
      hoCmd.body.data.disputed_items[0] === 'Cửa ban công' &&
      hoCmd.body.data.followup_owner === 'Tổ kỹ thuật bảo hành'
    );

    // CSKH reviews PASSPORT registration in review queue.
    await cskh.getByRole('navigation', { name: 'Phân hệ dịch vụ cư dân' }).getByRole('button', { name: 'Duyệt đăng ký cư dân', exact: true }).click();
    await cskh.getByRole('button', { name: 'Mở hồ sơ', exact: true }).click();
    const review = cskh.locator('.registration-review');
    const reviewText = await review.textContent();
    check('P1-UX-06 CSKH review displays PASSPORT type & suffix', reviewText.includes('Hộ chiếu') && reviewText.includes('***6543'));
    await review.getByRole('button', { name: 'Hiện số định danh' }).click();
    await review.getByLabel('Số định danh đã đối chiếu').fill('P9876543');
    await review.getByLabel('Căn cứ đối chiếu tại quầy').fill('PP-CHECK-01');
    await review.getByLabel('Lý do xử lý').fill('Đã đối chiếu hộ chiếu bản gốc');
    await review.getByRole('button', { name: 'Duyệt và cấp mã tại quầy' }).click();
    await review.getByText('Hồ sơ đã duyệt và mã kích hoạt đã sẵn sàng bàn giao.').waitFor();
    const decideCmd = commands.find(c => c.api === `/portal/resident-registrations/review/${ids.regPassport}/decision`);
    check('P1-UX-07 CSKH approves PASSPORT registration via counter activation', decideCmd?.body?.identity_number === 'P9876543');

    // 3. Resident portal: ResidentProfilePanel demographics + partial PROFILE_CHANGE (no full_name required).
    const res = await openRole('resident');
    await res.locator('.resident-shell').waitFor();
    await res.getByRole('tab', { name: 'Hồ sơ và căn hộ', exact: true }).click();
    await res.getByRole('heading', { name: 'Thông tin cá nhân' }).waitFor();
    const profileText = await res.locator('.portal-page').textContent();
    check(
      'P1-UX-08 Resident profile displays persisted demographics and separates verified account email',
      profileText.includes('1991-08-19') &&
      profileText.includes('***6543') &&
      profileText.includes('Singapore') &&
      profileText.includes('alex.verified@example.invalid') &&
      profileText.includes('alex.contact@example.invalid')
    );
    await res.getByRole('button', { name: 'Gửi đề nghị cập nhật', exact: true }).click();
    await res.getByLabel('Tiêu đề', { exact: true }).fill('Cập nhật liên hệ khẩn cấp');
    await res.getByLabel('Liên hệ khẩn cấp').fill('Người thân 0909000111');
    await res.getByRole('button', { name: 'Gửi hồ sơ', exact: true }).click();
    const pcCmd = commands.find(c => c.role === 'resident' && c.api === '/portal/dossiers' && c.body?.kind === 'PROFILE_CHANGE');
    check(
      'P1-UX-09 Resident submits PROFILE_CHANGE without re-entering full_name',
      Boolean(pcCmd) && !('full_name' in pcCmd.body.data) && pcCmd.body.data.emergency_contact === 'Người thân 0909000111'
    );

    check('P1-UX-10 Zero unhandled browser errors', errors.length === 0);
    console.log(`PRIORITY 1 UX: ${checks.length} checks passed.`);
  } finally {
    for (const ctx of contexts) await ctx.close().catch(() => {});
    await browser.close();
  }
})().catch(error => {
  console.error(error);
  process.exit(1);
});
