const assert = require('node:assert/strict');
const { randomUUID } = require('node:crypto');
const path = require('node:path');
const { chromium } = require('playwright');

const siteId = randomUUID();
const unitId = randomUUID();
const otherUnitId = randomUUID();
const invoiceId = randomUUID();
const earlierInvoiceId = randomUUID();
const providerUrl = 'https://sandbox.vnpayment.vn/paymentv2/vpcpay.html?vnp_TxnRef=synthetic';
const resident = {
  account_id: randomUUID(), tenant_id: randomUUID(), username: 'synthetic.payer', full_name: 'Cư dân kiểm thử',
  roles: ['resident'], resident_person_id: randomUUID(), resident_unit_ids: [unitId], active_site_id: siteId,
  allowed_sites: [{ id: siteId, code: 'TEST', name: 'Khu đô thị kiểm thử' }],
};
const baseUrl = process.env.UX_BASE_URL || 'http://127.0.0.1:3000/';
const previewDirectory = process.env.PAYMENT_UX_SCREENSHOT_DIR;

async function checkActionContrast(button) {
  const style = await button.evaluate(node => {
    const style = getComputedStyle(node);
    const luminance = color => color.match(/\d+/g).slice(0, 3).reduce((sum, channel, index) => {
      const value = Number(channel) / 255;
      const linear = value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4;
      return sum + linear * [0.2126, 0.7152, 0.0722][index];
    }, 0);
    const [darker, lighter] = [luminance(style.color), luminance(style.backgroundColor)].sort((a, b) => a - b);
    return { contrast: (lighter + 0.05) / (darker + 0.05), height: node.offsetHeight, fill: style.backgroundColor, ink: style.color };
  });
  assert.ok(style.contrast >= 4.5, `Button text contrast was ${style.contrast.toFixed(2)} for ${style.ink} on ${style.fill}`);
  assert.ok(style.height >= 44, 'Payment buttons have a touch-friendly height');
  return style.fill;
}

async function run() {
  const browser = await chromium.launch({ headless: true, channel: 'msedge' });
  try {
    const context = await browser.newContext({ viewport: { width: 390, height: 844 }, locale: 'vi-VN', permissions: ['clipboard-read', 'clipboard-write'] });
    const page = await context.newPage();
    page.setDefaultTimeout(10000);
    let delegated = false;
    let providerConfigured = false;
    let timoDemoConfigured = false;
    let providerAmount = 150000;
    let vietqrConfigured = false;
    let vietqrConfirmed = false;
    let issuedInvoiceAvailable = false;
    let vietqrCreated = false;
    let vietqrPosts = 0;
    let vietqrStatusReads = 0;
    const vietqrIntent = randomUUID();
    const invoice = { id: invoiceId, unit_id: unitId, invoice_number: 'TEST-PAY-101',
      issued_on: '2030-01-01', due_on: '2030-01-31', total_vnd: 150000, outstanding_vnd: 150000, status: 'ISSUED',
      document_details: { issuer: 'Ban quản lý kiểm thử', site: 'Khu đô thị kiểm thử', building: 'Tòa A', unit_number: 'A-101',
        period_start: '2030-01-01', period_end: '2030-01-31', paid_vnd: 0 },
      items: [{ id: randomUUID(), line_number: 1, description: 'UNIT AREA M2', basis: 'UNIT_AREA_M2', basis_quantity: 78.5,
        unit_rate_vnd_snapshot: 1910, rounding_unit_vnd_snapshot: 100, amount_vnd: 150000,
        calculation_snapshot: { method: 'PRORATED', amount_vnd: 150000 } }] };
    const earlierInvoice = { ...invoice, id: earlierInvoiceId, invoice_number: 'TEST-OLD-100', outstanding_vnd: 0, status: 'PAID' };
    let ownerView = false;
    let onlyOtherUnitOwes = false;
    const otherInvoice = { ...invoice, id: randomUUID(), unit_id: otherUnitId, invoice_number: 'TEST-PAY-202',
      document_details: { ...invoice.document_details, unit_number: 'B-202', building: 'Tòa B' } };
    let submittedGrant;
    const requests = [];
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.route('https://sandbox.vnpayment.vn/**', route => {
      assert.equal(route.request().url(), providerUrl);
      return route.fulfill({ contentType: 'text/html; charset=utf-8', body: '<h1>VNPay mô phỏng</h1>' });
    });
    await page.route('**/api/v1/**', async route => {
      const request = route.request();
      const url = new URL(request.url());
      const pathname = url.pathname;
      requests.push(pathname);
      const send = (json, status = 200) => route.fulfill({ json, status });
      if (pathname.endsWith('/auth/login')) return send({ access_token: 'synthetic-session' });
      if (pathname.endsWith('/auth/me')) return send(resident);
      if (pathname.endsWith('/portal/profile')) return send({
        person: { id: resident.resident_person_id, full_name: resident.full_name }, selected_unit_id: unitId,
        units: [{ id: unitId, unit_number: 'A-101', building_name: 'Tòa A',
          permissions: ownerView ? ['profile', 'finance'] : delegated ? ['profile', 'payment'] : ['profile'] },
        ...(onlyOtherUnitOwes ? [{ id: otherUnitId, unit_number: 'B-202', building_name: 'Tòa B',
          permissions: ['profile', 'finance'] }] : [])],
        relationships: [{ relationship_type: ownerView ? 'owner' : 'family_member' }],
      });
      if (pathname.endsWith('/portal/dossiers') && request.method() === 'POST') {
        submittedGrant = request.postDataJSON();
        return send({ id: randomUUID(), ...submittedGrant, status: 'SUBMITTED', version: 1 }, 201);
      }
      const asOf = url.searchParams.get('as_of');
      if (pathname.endsWith('/resident/billing/summary')) {
        return send({ as_of: asOf, items: [{ unit_id: unitId, ar_balance_vnd: 150000 }], total_ar_balance_vnd: 150000 });
      }
      if (pathname.endsWith('/resident/billing/invoices')) return send({ as_of: asOf, items: [
        earlierInvoice, { ...invoice, download_available: vietqrConfirmed,
          electronic_invoice_available: issuedInvoiceAvailable },
      ] });
      if (pathname.endsWith('/resident/billing/payments')) return send({ as_of: asOf, items: [] });
      if (pathname.endsWith('/payment-reminders')) return send({
        items: onlyOtherUnitOwes ? [{ unit_id: otherUnitId, outstanding_vnd: 150000 }]
          : (delegated || ownerView) && !vietqrConfirmed ? [{ unit_id: unitId, outstanding_vnd: 150000 }] : [],
      });
      if (pathname.endsWith(`/invoices/${invoiceId}/download`)) {
        assert.equal(url.searchParams.get('unit_id'), unitId);
        const format = url.searchParams.get('file_format');
        const contentType = { pdf: 'application/pdf', xml: 'application/xml' }[format];
        assert.ok(issuedInvoiceAvailable && contentType);
        return route.fulfill({ contentType, body: 'Synthetic issued invoice file',
          headers: { 'Content-Disposition': `attachment; filename="Hoa-don-dien-tu-C26TST-1.${format}"` } });
      }
      if (pathname.endsWith(`/payment-demo/${invoiceId}`)) {
        assert.equal(request.method(), 'GET');
        assert.equal(url.searchParams.get('unit_id'), unitId);
        return send({ amount_vnd: 150000, reference: 'TIMO-1234567890',
          qr_image: 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAPYAAAD2AQAAAADNaUdlAAABj0lEQVR42u1ZQY7EIAyLlgf0SXydJ/EApGxsQ7enua68W1SNaLmY4DgOE/lxrHjX3/U/vh4YveWoJ3Osa+TEp1brX/F5/PY68BfOnF2TAt9mb/erBf4ZBXhFFPi4hrbAE3HCj5hP0gn88cMfV2VDJ/40w0/+N+RsR/Cf6eCAf+vPfD5O+qPBLUSRZx+B9NWEP0iBTZtRH0uLaiM2/IFmIm1VuWpeu1AKuMS/Ap44gsHKxe2EDX4SHpFH8KMvvRrxH7CDMb8nOAUf/YR5E/KWdyJ0L/05LhTg9bjgV+bKM1CIxjaiVvoD8JD9oVpspP8M9ZAQyQIxHYz4z2ydu+z6+YcpzUfZlfiwl7TCf5i/69e00n+kKgjfjhFVOW5G+rnFc2gvdHE++r+vTXKb521HbfDjl4KvI5ARkqI69V+M+TrOzck/s/gGJWjxFgItsFX/mFPKSQtN52DEn8f9z08j0NzuD0/xTWmpk/8X/tnV/64jR3b85/3PWA9dctIfXnsuWei7F/PR//f/nXf9/61/A1lKJmPlO2hJAAAAAElFTkSuQmCC' });
      }
      if (pathname.endsWith('/payable-invoices') || (ownerView && pathname.endsWith('/portal/invoices'))) {
        if (onlyOtherUnitOwes && url.searchParams.get('unit_id') === otherUnitId) return send({ items: [otherInvoice] });
        assert.equal(url.searchParams.get('unit_id'), unitId);
        const payable = pathname.endsWith('/payable-invoices');
        if (vietqrConfirmed) return send({ items: payable ? [] : [
          earlierInvoice, { ...invoice, outstanding_vnd: 0, status: 'PAID', download_available: true,
            electronic_invoice_available: issuedInvoiceAvailable },
        ] });
        return send({ items: payable || !vietqrConfigured ? [invoice] : [earlierInvoice, invoice] });
      }
      if (pathname.endsWith('/payment-intents')) {
        if (request.method() === 'GET') {
          const items = vietqrCreated ? [{
            id: vietqrIntent, provider: 'VIETQR', invoice_id: invoiceId, amount_vnd: 150000,
            status: vietqrConfirmed ? 'PAID' : 'PENDING', reference: 'SYNTHETIC1234',
            expires_at: new Date(Date.now() + 300_000).toISOString(),
          }] : [];
          return send({ configured: providerConfigured, vietqr_configured: vietqrConfigured,
            timo_demo_configured: timoDemoConfigured, items });
        }
        if (vietqrConfigured) {
          vietqrCreated = true;
          vietqrPosts++;
          assert.deepEqual(request.postDataJSON(), { unit_id: unitId, invoice_id: invoiceId, provider: 'VIETQR', expected_amount_vnd: 150000 });
          return send({ id: vietqrIntent, amount_vnd: 150000, provider: 'VIETQR', status: 'PENDING', payable: true,
            qr_image: 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Y9Zl1sAAAAASUVORK5CYII=',
            reference: 'SYNTHETIC1234', transfer_content: 'SYNTHETIC1234' }, 201);
        }
        assert.deepEqual(request.postDataJSON(), { unit_id: unitId, invoice_id: invoiceId });
        return send({ amount_vnd: providerAmount, payment_url: providerUrl }, 201);
      }
      if (pathname.endsWith(`/payment-intents/${vietqrIntent}`)) {
        vietqrStatusReads++;
        return send({ id: vietqrIntent, status: vietqrConfirmed ? 'PAID' : 'PENDING',
          provider_amount_vnd: vietqrConfirmed ? 150000 : null, payable: !vietqrConfirmed });
      }
      return send({ items: [] });
    });

    async function login(scenario) {
      await page.goto(`${baseUrl}?scenario=${scenario}`, { waitUntil: 'domcontentloaded', timeout: 30000 });
      await page.getByLabel('Tên đăng nhập').fill(resident.username);
      await page.getByLabel('Mật khẩu').fill('synthetic-passphrase');
      await page.getByRole('button', { name: 'Đăng nhập', exact: true }).click();
      await page.waitForFunction(id => document.querySelector('.portal-unit-selector select')?.value === id, unitId);
    }

    const payment = page.getByRole('tab', { name: 'Thanh toán', exact: true });
    const debt = page.getByRole('region', { name: 'Nhắc công nợ' });
    await login('before-approval');
    assert.equal(await payment.count(), 0);
    assert.equal(await debt.count(), 0);

    delegated = true;
    await login('after-approval');
    await debt.getByText(/A-101.*còn phải trả.*150[.\s]000/).waitFor();
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1));
    await debt.getByRole('button', { name: 'Xem khoản phải trả' }).click();
    await page.getByText('TEST-PAY-101', { exact: true }).waitFor();
    await page.getByText('Thanh toán trực tuyến chưa khả dụng.', { exact: false }).waitFor();
    assert.equal(await page.getByRole('button', { name: 'Quét mã VietQR' }).count(), 0);
    const create = page.getByRole('button', { name: 'Thanh toán qua VNPay' });
    const copyInvoice = page.getByRole('button', { name: 'Sao chép mã hóa đơn' });
    assert.match(await copyInvoice.getAttribute('class'), /\bresident-primary\b/);
    await checkActionContrast(copyInvoice);
    await copyInvoice.click();
    await page.getByText('Đã sao chép mã hóa đơn.').waitFor();
    assert.equal(await page.evaluate(() => navigator.clipboard.readText()), 'TEST-PAY-101');
    assert.equal(await page.getByText('Nguồn phí đã đăng ký', { exact: true }).count(), 0);
    assert.equal(await page.getByText('Hóa đơn chi tiết', { exact: true }).count(), 0);
    assert.equal(await page.getByRole('button', { name: /Tải hóa đơn/ }).count(), 0);
    await page.getByRole('tab', { name: /Công nợ/ }).click();
    await page.getByText('Liên hệ Ban quản lý để kiểm tra quan hệ cư trú hoặc quyền được ủy quyền.', { exact: false }).waitFor();
    assert.ok(!requests.some(pathname => /\/fee-sources$|\/invoices$|\/resident\/billing\//.test(pathname)));

    timoDemoConfigured = true;
    await login('timo-demo');
    await payment.click();
    const demoButton = page.getByRole('button', { name: 'Thanh toán qua Timo', exact: true });
    await checkActionContrast(demoButton);
    await demoButton.click();
    const timo = page.getByRole('region', { name: 'Thông tin thanh toán Timo' });
    assert.ok(await timo.getByRole('img', { name: 'Mã QR thông tin thanh toán Timo' }).evaluate(async node => {
      await node.decode();
      return node.naturalWidth >= 216;
    }));
    await timo.getByText(/Số tiền.*150[.\s]000/).waitFor();
    assert.doesNotMatch(await timo.innerText(), /demo|thử nghiệm|mô phỏng/i);
    if (previewDirectory) await timo.screenshot({ path: path.join(previewDirectory, 'timo-demo-mobile.png') });
    await timo.getByRole('button', { name: 'Đã xem thông tin' }).click();
    await timo.getByRole('status').getByText('Chưa ghi nhận khoản thu. Công nợ giữ nguyên.').waitFor();
    assert.doesNotMatch(await timo.innerText(), /demo|thử nghiệm|mô phỏng/i);
    assert.equal(await timo.getByRole('img').count(), 0);
    assert.equal(await debt.isVisible(), true);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1));
    await timo.getByRole('button', { name: 'Đóng', exact: true }).click();
    assert.equal(await demoButton.evaluate(node => node === document.activeElement), true);
    timoDemoConfigured = false;
    providerConfigured = true;
    await login('provider-enabled');
    await payment.click();
    await copyInvoice.waitFor();
    assert.equal(await copyInvoice.isEnabled(), true);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1));
    providerAmount = 160000;
    await create.click();
    await page.getByText('Số tiền còn phải trả vừa thay đổi.', { exact: false }).waitFor();
    assert.notEqual(page.url(), providerUrl);
    providerAmount = 150000;
    await create.click();
    await page.waitForURL(providerUrl);
    await page.getByRole('heading', { name: 'VNPay mô phỏng' }).waitFor();

    ownerView = true;
    await login('owner-request');
    await payment.click();
    await copyInvoice.waitFor();
    await page.getByText('GreenCity ghi nhận khoản thu sau khi VNPay xác nhận giao dịch.').waitFor();
    await page.getByRole('tab', { name: 'Hồ sơ đăng ký', exact: true }).click();
    await page.getByLabel('Loại hồ sơ', { exact: true }).selectOption('DELEGATION');
    await page.getByLabel('Tiêu đề', { exact: true }).fill('Ủy quyền thanh toán kiểm thử');
    await page.getByLabel('Ngày có hiệu lực').fill('2030-01-01');
    await page.getByLabel('Ngày kết thúc').fill('2030-02-01');
    await page.getByLabel('Tên đăng nhập người được ủy quyền').fill('synthetic.payer');
    await page.getByRole('checkbox', { name: 'Thanh toán phí căn hộ' }).check();
    await page.getByRole('button', { name: 'Gửi hồ sơ', exact: true }).click();
    await page.getByText('Đã ghi nhận thao tác.', { exact: true }).waitFor();
    assert.deepEqual(submittedGrant.data, { delegate_username: 'synthetic.payer', permissions: ['payment'] });

    vietqrConfigured = true;
    providerConfigured = false;
    await login('vietqr-enabled');
    await page.getByRole('tab', { name: /Công nợ/ }).click();
    await page.getByText('TEST-OLD-100', { exact: true }).waitFor();
    assert.equal(await page.getByRole('button', { name: 'Thanh toán hóa đơn TEST-OLD-100' }).count(), 0);
    await page.getByRole('button', { name: 'Thanh toán hóa đơn TEST-PAY-101' }).click();
    const invoiceHeading = page.getByRole('heading', { name: 'TEST-PAY-101', exact: true });
    await invoiceHeading.waitFor();
    assert.equal(await invoiceHeading.evaluate(node => node === document.activeElement), true);
    const activeInvoice = page.getByRole('article').filter({ has: invoiceHeading });
    const methods = activeInvoice.getByRole('region', { name: 'Phương thức thanh toán' });
    const invoiceTable = activeInvoice.getByRole('region', { name: 'Bảng chi tiết hóa đơn' });
    await invoiceTable.getByRole('columnheader', { name: 'Tên hàng hóa, dịch vụ' }).waitFor();
    assert.equal(await methods.getByText('Thanh toán tại quầy', { exact: true }).isVisible(), true);
    const scan = methods.getByRole('button', { name: 'Quét mã VietQR', exact: true });
    assert.equal(await scan.isVisible(), true);
    assert.match(await scan.getAttribute('class'), /\bresident-primary\b/);
    assert.match(await copyInvoice.getAttribute('class'), /\bbutton-secondary\b/);
    assert.ok((await scan.boundingBox()).y < (await copyInvoice.boundingBox()).y);
    assert.notEqual(await checkActionContrast(scan), await checkActionContrast(copyInvoice));
    if (previewDirectory) await activeInvoice.screenshot({ path: path.join(previewDirectory, 'payments-mobile.png') });
    await page.setViewportSize({ width: 1280, height: 960 });
    await page.emulateMedia({ colorScheme: 'dark' });
    await page.waitForFunction(() => document.documentElement.dataset.theme === 'dark');
    assert.notEqual(await checkActionContrast(scan), await checkActionContrast(copyInvoice));
    await scan.focus();
    await page.keyboard.press('Tab');
    assert.equal(await copyInvoice.evaluate(node => (
      document.activeElement === node && getComputedStyle(node).outlineStyle === 'solid'
    )), true);
    if (previewDirectory) await activeInvoice.screenshot({ path: path.join(previewDirectory, 'payments-desktop-dark.png') });
    await page.emulateMedia({ colorScheme: 'light' });
    await page.setViewportSize({ width: 390, height: 844 });
    assert.equal(await methods.evaluate(node => Boolean(node.compareDocumentPosition(
      node.parentElement.querySelector('.service-invoice'),
    ) & Node.DOCUMENT_POSITION_FOLLOWING)), true);
    assert.equal(await invoiceTable.getByRole('rowheader').innerText(), 'Phí quản lý theo diện tích');
    for (const cell of ['Mét vuông', '78,5', '1.910', '150.000']) {
      assert.equal(await invoiceTable.getByRole('cell', { name: cell, exact: true }).isVisible(), true);
    }
    await activeInvoice.getByText('01/01/2030 đến 31/01/2030', { exact: true }).waitFor();
    assert.deepEqual(await invoiceTable.getByRole('table').evaluate(node => {
      const style = getComputedStyle(node);
      return [style.color, style.backgroundColor];
    }), ['rgb(0, 0, 0)', 'rgb(255, 255, 255)']);
    assert.equal(await page.getByText('Căn cứ tính phí', { exact: true }).count(), 0);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1));
    assert.equal(await page.getByRole('heading', { name: 'TEST-OLD-100' }).count(), 0);
    const closedInvoices = page.getByText('Hóa đơn đã kết thúc (1)', { exact: true });
    await closedInvoices.click();
    await page.getByRole('heading', { name: 'TEST-OLD-100' }).waitFor();
    await closedInvoices.click();
    await page.getByRole('button', { name: 'Quét mã VietQR' }).click();
    const checkout = page.getByRole('region', { name: 'Thanh toán VietQR' });
    await checkout.getByRole('img', { name: 'Mã VietQR chuyển khoản' }).waitFor();
    await checkout.getByText('SYNTHETIC1234', { exact: true }).waitFor();
    assert.match(await checkout.innerText(), /150[.\s]000/);
    await checkout.getByText('Đang chờ ngân hàng xác nhận tiền vào.', { exact: false }).waitFor();
    assert.equal(await copyInvoice.isVisible(), true);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1));
    const downloading = page.waitForEvent('download');
    await checkout.getByRole('link', { name: 'Tải mã VietQR' }).click();
    assert.equal((await downloading).suggestedFilename(), 'VietQR-SYNTHETIC1234.png');
    assert.equal(vietqrPosts, 1);

    await page.getByRole('tab', { name: /Công nợ/ }).click();
    await payment.click();
    await checkout.getByRole('button', { name: 'Hiển thị lại mã VietQR' }).waitFor();
    assert.equal(vietqrPosts, 1);
    assert.ok(vietqrStatusReads > 0);
    assert.equal(await checkout.getByRole('img').count(), 0);
    await checkout.getByRole('button', { name: 'Hiển thị lại mã VietQR' }).click();
    await checkout.getByRole('img', { name: 'Mã VietQR chuyển khoản' }).waitFor();
    assert.equal(vietqrPosts, 2);

    const observed = page.waitForResponse(response => response.url().endsWith(`/payment-intents/${vietqrIntent}`));
    await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')));
    await observed;
    await page.getByRole('tab', { name: /Công nợ/ }).click();
    vietqrConfirmed = true;
    await payment.click();
    await checkout.getByText('Đã nhận tiền', { exact: true }).waitFor();
    await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')));
    await debt.waitFor({ state: 'hidden' });
    assert.equal(await checkout.getByRole('img').count(), 0);
    assert.equal(await checkout.getByRole('link', { name: 'Tải mã VietQR' }).count(), 0);
    const issuedPdf = page.getByRole('button', { name: 'Tải hóa đơn điện tử (PDF)', exact: true });
    const statement = page.getByRole('button', { name: 'Tải bảng đối chiếu thanh toán (Word)', exact: true });
    await statement.waitFor();
    await page.getByText('Chưa có tệp hóa đơn điện tử để tải.', { exact: true }).waitFor();
    assert.equal(await issuedPdf.count(), 0);
    assert.equal(vietqrPosts, 2);

    issuedInvoiceAvailable = true;
    await login('settled-no-reminder');
    assert.equal(await debt.count(), 0);
    await page.getByRole('tab', { name: /Công nợ/ }).click();
    await issuedPdf.waitFor();
    assert.equal(await statement.count(), 0);
    assert.match(await issuedPdf.getAttribute('class'), /\bbutton-primary\b/);
    for (const [button, format] of [[issuedPdf, 'pdf'],
      [page.getByRole('button', { name: 'Tải tệp gốc (XML)', exact: true }), 'xml']]) {
      const download = page.waitForEvent('download');
      await button.click();
      assert.equal((await download).suggestedFilename(), `Hoa-don-dien-tu-C26TST-1.${format}`);
    }
    onlyOtherUnitOwes = true;
    await login('other-apartment-owes');
    await debt.getByText(/B-202.*còn phải trả/).waitFor();
    await debt.getByRole('button', { name: 'Xem khoản phải trả' }).click();
    await page.getByRole('heading', { name: 'TEST-PAY-202', exact: true }).waitFor();
    assert.equal(await page.getByLabel('Căn hộ đang xem').inputValue(), otherUnitId);
    assert.deepEqual(errors, []);
    console.log('PASS scoped debt reminders on login, after settlement, and for a second apartment');
    console.log('PASS Timo payment details and unchanged debt balance');
    console.log('PASS delegation, counter fallback, VNPay, direct invoice payment, QR download, resumed VietQR and confirmation');
  } finally {
    await browser.close();
  }
}

run().catch(error => { console.error(error); process.exitCode = 1; });
