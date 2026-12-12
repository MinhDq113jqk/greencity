const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { randomUUID } = require('node:crypto');
const { chromium } = require('playwright');

const output = path.resolve(__dirname, '../artifacts/payment-ux');
fs.mkdirSync(output, { recursive: true });
const token = randomUUID();
const correlationId = randomUUID();
const siteId = randomUUID();
const buildingId = randomUUID();
const accountId = randomUUID();
const periodId = randomUUID();
const invoiceId = randomUUID();
const user = { account_id: randomUUID(), tenant_id: randomUUID(), username: 'accountant.payment', full_name: 'Kế toán payment', roles: ['accountant'], active_site_id: siteId, allowed_sites: [{ id: siteId, code: 'CENTRAL', name: 'GreenCity Central' }] };
const billingAccount = { id: accountId, tenant_id: user.tenant_id, site_id: siteId, building_id: buildingId, unit_id: randomUUID(), unit_number: 'W1-0101', building_name: 'Tòa W1', account_number: 'BA-PAY-01', status: 'ACTIVE', opened_on: '2026-01-01', version: 1 };
const period = { id: periodId, building_id: buildingId, period_key: '2030-01', period_start: '2030-01-01', period_end: '2030-01-31', cutoff_at: '2030-01-15T00:00:00Z', status: 'OPEN', version: 1 };
const today = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Ho_Chi_Minh', year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date());
const counterPeriod = { ...period, id: randomUUID(), period_key: today, period_start: today, period_end: today };
let invoices = [{ id: invoiceId, billing_account_id: accountId, billing_run_id: randomUUID(), accounting_period_id: periodId, building_id: buildingId, invoice_number: 'INV-PAY-01', issued_on: '2030-01-01', due_on: '2030-01-31', status: 'ISSUED', total_vnd: 50_000, outstanding_vnd: 50_000, voided_at: null, void_reason: null, version: 1, items: [] }];
const meterPolicy = { id: randomUUID(), building_id: buildingId, name: 'Giá điện thử nghiệm', code: 'TEST-DIEN', is_active: true,
  versions: [
    { id: randomUUID(), version_number: 1, basis: 'SERVICE_UNIT', tariff: { commodity: 'ELECTRICITY', uom: 'kWh' }, effective_from: today, unit_rate_vnd: 2500, rounding_unit_vnd: 1, published_at: today },
    { id: randomUUID(), version_number: 2, basis: 'SERVICE_UNIT', tariff: { commodity: 'ELECTRICITY', uom: 'kWh' }, effective_from: '2030-01-01', unit_rate_vnd: 3000, rounding_unit_vnd: 1, published_at: today },
    { id: randomUUID(), version_number: 3, version: 1, basis: 'SERVICE_UNIT', tariff: { commodity: 'ELECTRICITY', uom: 'kWh' }, effective_from: '2030-02-01', unit_rate_vnd: 3200, rounding_unit_vnd: 1, published_at: null },
  ] };
let allocationProposal;
  let payments = [];
  let unmatched = [];
  let credits = [];
  const paymentByIdempotencyKey = new Map();
  let loseFirstPaymentResponse = true;
  let loseFirstCounterResponse = true;
  let suggestionAttempts = 0;
const paymentView = (body, { unmatchedPayment = false } = {}) => ({ id: randomUUID(), billing_account_id: unmatchedPayment ? null : body.billing_account_id, accounting_period_id: body.accounting_period_id, building_id: unmatchedPayment ? body.building_id : buildingId, payment_source: body.payment_source, source_reference: body.source_reference, receipt_number: body.receipt_number, amount_vnd: body.amount_vnd, received_at: body.received_at, status: unmatchedPayment ? 'UNMATCHED' : 'RECEIVED', created_at: '2030-01-10T09:30:00Z', version: 1 });

(async () => {
  const browser = await chromium.launch({ headless: true, channel: 'msedge' });
  const context = await browser.newContext({ viewport: { width: 1440, height: 960 }, locale: 'vi-VN', timezoneId: 'Asia/Ho_Chi_Minh' });
  const page = await context.newPage();
  page.setDefaultTimeout(10000);
  const requests = [];
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await context.route('**/api/v1/**', async route => {
    const request = route.request();
    const url = new URL(request.url());
    const headers = { 'Content-Type': 'application/json', 'X-Correlation-ID': correlationId };
    const body = request.postData() ? request.postDataJSON() : null;
    const requestIdempotencyKey = request.headers()['idempotency-key'];
    requests.push({ path: url.pathname, method: request.method(), body, authorization: request.headers().authorization, idempotencyKey: requestIdempotencyKey });
    const respond = (payload, status = 200) => route.fulfill({ status, headers, body: JSON.stringify(payload) });
    if (url.pathname.endsWith('/auth/login')) return respond({ access_token: token });
    if (url.pathname.endsWith('/auth/me')) return respond(user);
    if (url.pathname.endsWith('/service-requests') && request.method() === 'GET') return respond({ items: [], page: 1, page_size: 20, total: 0 });
    if (url.pathname.endsWith('/portal/finance/options')) return respond({ periods: [period, counterPeriod], accounts: [billingAccount], payments, invoices, credits, deposits: [], staff_accounts: [] });
    if (url.pathname.endsWith('/portal/finance/receipt-tracking') || url.pathname.endsWith('/portal/finance/counter-lookup')) {
      const code = url.searchParams.get('code').toUpperCase();
      const receipts = payments.filter(item => item.receipt_number.toUpperCase() === code
        || code === invoices[0].invoice_number && allocationProposal?.target_id === item.id);
      const linked = receipts.some(item => item.id === allocationProposal?.target_id);
      const tracking = { payments: receipts.map(item => ({ ...item,
        proposal: allocationProposal?.target_id === item.id ? { id: allocationProposal.id, status: allocationProposal.status } : null })),
      invoices: linked || code === invoices[0].invoice_number ? [{ ...invoices[0], unit_id: billingAccount.unit_id }] : [] };
      if (url.pathname.endsWith('/receipt-tracking')) return respond(tracking);
      const isReceipt = receipts.some(item => item.receipt_number.toUpperCase() === code);
      const match = { ...billingAccount, building_code: 'W1', invoice_id: code === invoices[0].invoice_number ? invoiceId : null,
        invoices, periods: [counterPeriod], pending_count: payments.filter(item => item.status === 'RECEIVED').length };
      const matches = [billingAccount.unit_number, billingAccount.account_number, invoices[0].invoice_number].includes(code)
        || code === 'SYN-TWO' || isReceipt ? [match] : [];
      if (code === 'SYN-TWO') matches.push({ ...match, id: randomUUID(), building_code: 'W2', building_name: 'Tòa W2',
        account_number: 'BA-SECOND', invoices: [], periods: [] });
      return respond({ ...tracking, matches, receipt_match: isReceipt, has_more: false });
    }
    if (url.pathname.endsWith('/portal/finance/commands/preview')) return respond({
      snapshot: { invoices: [{ id: invoiceId, outstanding_vnd: invoices[0].outstanding_vnd }] },
      amount_vnd: body.amount_vnd, calculation_hash: 'a'.repeat(64), allocations: body.data.allocations,
    });
    if (url.pathname.endsWith('/portal/finance/commands') && request.method() === 'POST') {
      allocationProposal = { ...body, id: randomUUID(), status: 'SUBMITTED', version: 2 };
      return respond(allocationProposal, 201);
    }
    if (url.pathname.endsWith('/portal/finance/reviews') || url.pathname.endsWith('/portal/finance/commands')) return respond({ items: allocationProposal ? [allocationProposal] : [] });
    if (url.pathname.endsWith('/portal/options')) return respond({ units: [], buildings: [{ id: buildingId, name: 'Tòa W1' }] });
    if (url.pathname.endsWith('/portal/resources')) return respond({ items: [{ id: randomUUID(), kind: 'PARKING', building_id: buildingId, name: 'Bãi xe thử nghiệm', fee_vnd: 120000, deposit_vnd: 0, capacity: 10, status: 'OPEN' }] });
    if (url.pathname.endsWith('/portal/operations/catalog')) return respond({ items: [] });
    if (url.pathname.endsWith('/portal/operations/options')) return respond({});
    if (url.pathname.endsWith('/billing/accounts') && request.method() === 'GET') return respond({ items: [billingAccount] });
    if (url.pathname.endsWith('/billing/fee-policies') && request.method() === 'GET') return respond({ items: [meterPolicy] });
    if (url.pathname.endsWith('/versions/' + meterPolicy.versions[2].id + '/edit')) {
      Object.assign(meterPolicy.versions[2], body, { version: 2 });
      return respond(meterPolicy.versions[2]);
    }
    if (url.pathname.endsWith('/billing/periods') && request.method() === 'GET') return respond({ items: [period, counterPeriod] });
    if (url.pathname.endsWith('/billing/runs') && request.method() === 'GET') return respond({ items: [] });
    if (url.pathname.endsWith('/billing/invoices') && request.method() === 'GET') return respond({ items: invoices });
    if (url.pathname.endsWith('/billing/payments') && request.method() === 'GET') return respond({ items: payments });
    if (url.pathname.endsWith('/billing/unmatched-payments') && request.method() === 'GET') return respond({ items: unmatched });
    if (url.pathname.endsWith('/ai/finance/unmatched-payments/options')) return respond({ enabled: true });
    if (url.pathname.endsWith('/suggest-matches')) {
      const entry = unmatched.find(item => url.pathname.endsWith(`/${item.id}/suggest-matches`));
      assert.ok(entry);
      assert.deepEqual(body, { expected_version: entry.version });
      assert.equal(requestIdempotencyKey, undefined);
      suggestionAttempts += 1;
      if (suggestionAttempts === 1) return respond({ error: { code: 'ERR-UNAVAILABLE', message: 'Thử lại sau.' } }, 503);
      if (suggestionAttempts === 2) return respond({ status: 'CONFLICTING_EVIDENCE', candidates: [] });
      return respond({ status: 'SUGGESTED', candidates: [{ billing_account_id: accountId,
        account_number: billingAccount.account_number, unit_number: billingAccount.unit_number,
        reasons: ['ACCOUNT_NUMBER'], invoice: { invoice_number: invoices[0].invoice_number, outstanding_vnd: 50000 },
      }] });
    }
    if (url.pathname.endsWith('/billing/overpayment-credits') && request.method() === 'GET') return respond({ items: credits });
    if (url.pathname.endsWith('/billing/payments') && request.method() === 'POST') {
      const replay = paymentByIdempotencyKey.get(requestIdempotencyKey);
      if (replay) return respond(replay, 201);
      const entry = paymentView(body, { unmatchedPayment: Boolean(body.building_id) });
      payments = [...payments, entry];
      if (entry.status === 'UNMATCHED') unmatched = [...unmatched, { id: randomUUID(), payment_id: entry.id, building_id: buildingId, amount_vnd: entry.amount_vnd, reason: 'Thiếu mã Billing Account khi nhận thanh toán.', status: 'OPEN', source_reference: entry.source_reference, receipt_number: entry.receipt_number, received_at: entry.received_at, created_at: entry.created_at, version: 1 }];
      paymentByIdempotencyKey.set(requestIdempotencyKey, entry);
      if (body.source_reference === 'bank-offline-browser-001' && loseFirstPaymentResponse) {
        loseFirstPaymentResponse = false;
        return route.abort('connectionreset');
      }
      if (body.receipt_number.startsWith('QT-') && loseFirstCounterResponse) {
        loseFirstCounterResponse = false;
        return route.abort('connectionreset');
      }
      return respond(entry, 201);
    }
    const matchPath = url.pathname.match(/\/billing\/unmatched-payments\/([^/]+)\/match$/);
    if (matchPath && request.method() === 'POST') {
      const item = unmatched.find(entry => entry.id === matchPath[1]);
      unmatched = unmatched.map(entry => entry.id === item.id ? { ...entry, status: 'RESOLVED', version: 2 } : entry);
      const payment = payments.find(entry => entry.id === item.payment_id);
      const matched = { ...payment, billing_account_id: body.billing_account_id, status: 'RECEIVED', version: 2 };
      payments = payments.map(entry => entry.id === matched.id ? matched : entry);
      return respond(matched);
    }
    return respond({ error: { code: 'ERR-NOTFOUND', message: 'Không tìm thấy.', correlation_id: correlationId } }, 404);
  });
  try {
    await page.goto(process.env.UX_BASE_URL || 'http://127.0.0.1:3000/');
    await page.getByLabel('Tên đăng nhập').fill(user.username);
    await page.getByLabel('Mật khẩu', { exact: true }).fill('browser-only-password');
    await page.getByRole('button', { name: 'Đăng nhập', exact: true }).click();
    await page.getByRole('navigation', { name: 'Điều hướng chính' }).getByRole('button', { name: 'Tài chính và công nợ', exact: true }).click();
    const navigation = page.getByRole('navigation', { name: 'Phân hệ tài chính và công nợ' });
    const counter = page.getByRole('region', { name: 'Thu tiền tại quầy', exact: true });
    const search = counter.getByRole('searchbox');
    await search.fill('NOT-FOUND');
    await search.press('Enter');
    await counter.getByText('Không tìm thấy dữ liệu theo mã đã nhập.').waitFor();
    await search.fill(invoices[0].invoice_number.toLowerCase());
    await search.press('Enter');
    await counter.getByText(`Còn phải thu của hóa đơn ${invoices[0].invoice_number}`, { exact: true }).waitFor();
    assert.equal(await counter.getByLabel('Số tiền nhận (đồng)').inputValue(), '50000');
    await search.fill('SYN-TWO');
    await search.press('Enter');
    await counter.getByText('Có nhiều kết quả theo mã này. Chọn đúng tòa và căn cần thu.').waitFor();
    assert.equal(await counter.getByRole('button', { name: 'Xác nhận đã nhận tiền' }).count(), 0);
    await counter.getByRole('button', { name: /Tòa W1/ }).click();
    await counter.getByLabel('Số tiền nhận (đồng)').waitFor();
    assert.equal(await counter.getByLabel('Số tiền nhận (đồng)').inputValue(), '50000');
    assert.equal(requests.filter(item => /\/billing\/|\/portal\/finance\/options$/.test(item.path)).length, 0,
      'Counter lookup does not load bulk finance data');
    await navigation.getByRole('button', { name: 'Hóa đơn và công nợ', exact: true }).click();
    await page.getByText('Ghi nhận thủ công hoặc chưa rõ căn hộ', { exact: true }).click();
    const paymentPanel = page.getByRole('region', { name: 'Ghi nhận khoản thu thủ công' });
    assert.ok(await paymentPanel.getByLabel('Kỳ kế toán').isDisabled());
    assert.equal(await paymentPanel.getByLabel('Ngày giờ nhận tiền', { exact: true }).getAttribute('placeholder'), '18/11/2026 14:30');
    assert.doesNotMatch(await paymentPanel.innerText(), /\b(?:payment|Billing Account|OPEN|CLOSING|unmatched)\b/i);
    await paymentPanel.getByRole('combobox', { name: /^Tài khoản phí/ }).selectOption(accountId);
    await paymentPanel.getByLabel('Kỳ kế toán').selectOption(periodId);
    await paymentPanel.getByLabel('Mã tham chiếu').fill('bank-payment-browser-001');
    await paymentPanel.getByLabel('Số biên lai').fill('RCPT-PAY-001');
    await paymentPanel.getByLabel('Số tiền (đồng)').fill('20000');
    const receivedAt = paymentPanel.getByLabel('Ngày giờ nhận tiền', { exact: true });
    await receivedAt.fill('31/02/2030 09:30');
    await paymentPanel.getByRole('button', { name: 'Ghi nhận khoản thu', exact: true }).click();
    await page.getByRole('alert').filter({ hasText: 'Nhập ngày và giờ hợp lệ' }).waitFor();
    assert.equal(requests.filter(item => item.method === 'POST' && item.path.endsWith('/billing/payments')).length, 0);
    await receivedAt.fill('10/01/2030 09:30');
    await paymentPanel.getByRole('button', { name: 'Ghi nhận khoản thu', exact: true }).click();
    await page.getByText('RCPT-PAY-001', { exact: true }).waitFor();
    await page.getByLabel('Khoản thu đã ghi nhận').getByRole('button', { name: 'Phân bổ', exact: true }).click();
    await page.getByRole('heading', { name: 'Kiểm soát tài chính', exact: true }).waitFor();
    assert.equal(invoices[0].outstanding_vnd, 50_000, 'Receiving and opening allocation must not reduce debt');

    await paymentPanel.getByLabel('Mã tham chiếu').fill('bank-offline-browser-001');
    await paymentPanel.getByLabel('Số biên lai').fill('RCPT-OFFLINE-001');
    await paymentPanel.getByLabel('Số tiền (đồng)').fill('10000');
    await paymentPanel.getByLabel('Ngày giờ nhận tiền', { exact: true }).fill('10/01/2030 10:30');
    await paymentPanel.getByRole('button', { name: 'Ghi nhận khoản thu', exact: true }).click();
    await page.getByRole('alert').waitFor();
    assert.equal(await page.getByText('RCPT-OFFLINE-001', { exact: true }).count(), 0);
    await paymentPanel.getByRole('button', { name: 'Ghi nhận khoản thu', exact: true }).click();
    await page.getByText('RCPT-OFFLINE-001', { exact: true }).waitFor();

    await paymentPanel.getByLabel('Thiếu mã tài khoản phí').check();
    await paymentPanel.getByLabel('Tòa nhà').selectOption(buildingId);
    await paymentPanel.getByLabel('Kỳ kế toán').selectOption(periodId);
    await paymentPanel.getByLabel('Mã tham chiếu').fill('bank-missing-browser-001');
    await paymentPanel.getByLabel('Số biên lai').fill('RCPT-MISSING-001');
    await paymentPanel.getByLabel('Số tiền (đồng)').fill('10000');
    await paymentPanel.getByLabel('Ngày giờ nhận tiền', { exact: true }).fill('11/01/2030 09:30');
    await paymentPanel.getByRole('button', { name: 'Ghi nhận để đối chiếu', exact: true }).click();
    const unmatchedPanel = page.getByLabel('Khoản thu chờ xác định tài khoản phí');
    await unmatchedPanel.getByText('RCPT-MISSING-001', { exact: true }).waitFor();
    await unmatchedPanel.getByText('Khoản thu chưa có mã tài khoản phí.', { exact: true }).waitFor();
    const matchSelect = unmatchedPanel.getByLabel('Tài khoản phí cho biên lai RCPT-MISSING-001');
    const suggestAccount = unmatchedPanel.getByRole('button', { name: 'Gợi ý tài khoản phí', exact: true });
    await suggestAccount.click();
    await unmatchedPanel.getByRole('alert').getByText('Chưa lấy được gợi ý. Bạn vẫn có thể đối chiếu thủ công.').waitFor();
    await matchSelect.selectOption(accountId);
    await suggestAccount.click();
    await unmatchedPanel.getByText('Các mã tham chiếu mâu thuẫn. Vui lòng kiểm tra chứng từ.').waitFor();
    assert.equal(await matchSelect.inputValue(), accountId);
    await matchSelect.selectOption('');
    await suggestAccount.click();
    const suggested = unmatchedPanel.getByRole('button', { name: 'Chọn tài khoản phí BA-PAY-01', exact: true });
    await suggested.waitFor();
    assert.equal(await matchSelect.inputValue(), '');
    await suggested.click();
    assert.equal(await matchSelect.inputValue(), accountId);
    assert.equal(requests.filter(item => item.path.endsWith('/match')).length, 0);
    assert.equal(requests.filter(item => item.path.endsWith('/suggest-matches')).length, 3);
    await unmatchedPanel.getByRole('button', { name: 'Gắn tài khoản phí', exact: true }).click();
    await page.getByLabel('Khoản thu đã ghi nhận').getByRole('button', { name: 'Phân bổ', exact: true }).last().click();
    await page.getByRole('button', { name: 'Hồ sơ tài chính', exact: true }).click();
    const proposal = page.locator('form').filter({ has: page.getByRole('heading', { name: 'Lập đề nghị tài chính', exact: true }) });
    await proposal.locator('.portal-context-hint').waitFor();
    assert.ok((await proposal.locator('.portal-context-hint').innerText()).includes('Gắn biên lai thu tiền đã ghi nhận'));
    await proposal.getByLabel('Kỳ kế toán', { exact: true }).selectOption(periodId);
    await proposal.getByLabel('Đối tượng nguồn', { exact: true }).selectOption(payments[2].id);
    assert.equal(await proposal.getByLabel(/INV-PAY-01/).count(), 1, 'Matched payment lists the invoice for its account');
    await page.screenshot({ path: path.join(output, 'payment-golden-flow.png'), fullPage: true });

    await page.getByRole('banner').getByLabel('Ngôn ngữ', { exact: true }).selectOption('en');
    const englishPanel = page.getByRole('region', { name: 'Record a payment manually', exact: true });
    await englishPanel.getByLabel('Date and time received', { exact: true }).waitFor();
    assert.ok(await englishPanel.getByRole('button', { name: 'Record for matching', exact: true }).isVisible());
    assert.ok(await englishPanel.getByRole('option', { name: 'Bank transfer', exact: true }).count());
    assert.doesNotMatch(await englishPanel.innerText(), /khoản thu|tài khoản phí|đối chiếu/i);

    const commands = requests.filter(item => item.path.includes('/billing/') && item.method !== 'GET');
    assert.deepEqual(commands.map(item => item.method), ['POST', 'POST', 'POST', 'POST', 'POST']);
    assert.ok(commands.every(item => item.authorization === `Bearer ${token}`));
    assert.ok(commands.every(item => typeof item.idempotencyKey === 'string' && item.idempotencyKey.length > 0));
    assert.ok(commands.every(item => !/"(?:tenant_id|site_id|role)"/.test(JSON.stringify(item.body))));
    const offlineAttempts = commands.filter(item => item.body?.source_reference === 'bank-offline-browser-001');
    assert.equal(commands[0].body.received_at, '2030-01-10T02:30:00.000Z');
    assert.equal(offlineAttempts.length, 2);
    assert.equal(offlineAttempts[0].idempotencyKey, offlineAttempts[1].idempotencyKey);
    assert.equal(payments.filter(item => item.source_reference === 'bank-offline-browser-001').length, 1);
    assert.equal(payments.filter(item => item.source_reference === 'bank-missing-browser-001')[0].status, 'RECEIVED');
    assert.equal(unmatched[0].status, 'RESOLVED');
    assert.equal(invoices[0].outstanding_vnd, 50_000);
    assert.equal(requests.filter(item => item.path.endsWith('/allocate')).length, 0, 'Allocation requires a reviewed financial command');

    await page.getByRole('banner').getByLabel('Language', { exact: true }).selectOption('vi');
    await navigation.getByRole('button', { name: 'Thu tiền tại quầy', exact: true }).click();
    await search.fill('w1-0101');
    await search.press('Enter');
    await counter.getByRole('heading', { name: 'W1-0101 · Tòa W1 · BA-PAY-01' }).waitFor();
    const amount = counter.getByLabel('Số tiền nhận (đồng)');
    assert.equal(await amount.inputValue(), '50000');
    assert.ok(await amount.evaluate(input => document.activeElement === input));
    assert.match(await counter.innerText(), /đang chờ phân bổ/);
    await counter.getByLabel('Phương thức thanh toán').selectOption('BANK_TRANSFER');
    assert.ok(await counter.getByRole('button', { name: 'Xác nhận đã nhận tiền' }).isDisabled());
    await counter.getByLabel('Phương thức thanh toán').selectOption('CASH');
    await amount.fill('15000');
    assert.match(await counter.innerText(), /Dự kiến còn phải thu sau phân bổ 35\.000/);
    await page.setViewportSize({ width: 520, height: 900 });
    assert.ok(await counter.evaluate(section => section.scrollWidth <= section.clientWidth));
    await page.setViewportSize({ width: 1440, height: 960 });
    await counter.screenshot({ path: path.join(output, 'counter-payment.png') });
    await counter.getByRole('button', { name: 'Xác nhận đã nhận tiền' }).click();
    await counter.getByRole('alert').filter({ hasText: 'Chưa nhận được kết quả' }).waitFor();
    assert.ok(await amount.isDisabled());
    await counter.getByRole('button', { name: 'Kiểm tra lại khoản thu' }).click();
    await counter.getByRole('status').filter({ hasText: 'Đã ghi nhận khoản thu' }).waitFor();
    await counter.getByRole('button', { name: 'Mở đề nghị phân bổ' }).click();
    const counterReceipt = payments.find(item => item.receipt_number.startsWith('QT-'));
    assert.ok(counterReceipt);
    await proposal.getByLabel('Số tiền (VND)', { exact: true }).waitFor();
    assert.equal(await proposal.getByLabel('Đối tượng nguồn').inputValue(), counterReceipt.id);
    assert.equal(await proposal.getByLabel('Kỳ kế toán').inputValue(), counterPeriod.id);
    assert.equal(await proposal.getByLabel(/INV-PAY-01/).inputValue(), '15000');
    assert.equal(await proposal.getByLabel('Căn cứ / mã tài liệu').inputValue(), counterReceipt.receipt_number);
    await page.getByRole('button', { name: 'Quay lại quầy thu tiền', exact: true }).click();
    await counter.getByRole('button', { name: 'Xác nhận và trình duyệt', exact: true }).click();
    await counter.getByText('Chờ duyệt phân bổ', { exact: true }).waitFor();
    assert.equal(allocationProposal?.submit_for_approval, true);
    assert.equal(allocationProposal?.target_id, counterReceipt.id);
    assert.deepEqual(allocationProposal?.data.allocations, [{ invoice_id: invoiceId, amount_vnd: 15000 }]);
    await counter.getByRole('button', { name: 'Thu khoản khác' }).click();
    await search.fill(counterReceipt.receipt_number.toLowerCase());
    await search.press('Enter');
    await counter.getByText('Chờ duyệt phân bổ', { exact: true }).waitFor();
    await counter.getByRole('button', { name: 'Xem hồ sơ phân bổ' }).click();
    await page.getByRole('button', { name: 'Xem tất cả hồ sơ tài chính', exact: true }).waitFor();
    const counterAttempts = requests.filter(item => item.body?.receipt_number?.startsWith('QT-'));
    assert.equal(counterAttempts.length, 2);
    assert.equal(counterAttempts[0].idempotencyKey, counterAttempts[1].idempotencyKey);
    assert.deepEqual(counterAttempts[0].body, counterAttempts[1].body);
    assert.equal(invoices[0].outstanding_vnd, 50_000);
    assert.equal(requests.filter(item => item.path.endsWith('/allocate')).length, 0);
    await navigation.getByRole('button', { name: 'Thiết lập chi phí', exact: true }).click();
    await page.getByRole('combobox', { name: 'Tòa nhà', exact: true }).selectOption(buildingId);
    const feeOverview = page.getByRole('region', { name: 'Mức phí theo tòa nhà' });
    await feeOverview.getByText('Bãi xe thử nghiệm', { exact: true }).waitFor();
    const feeText = await feeOverview.innerText();
    for (const label of ['Giá điện', 'Giá nước', 'Phí gửi xe', 'Đang áp dụng', 'Sắp áp dụng', 'Bản nháp', '2.500', '3.000', '3.200', '120.000']) {
      assert.ok(feeText.includes(label), label);
    }
    await feeOverview.getByRole('button', { name: 'Mở bản nháp biểu phí' }).click();
    assert.equal(await page.getByLabel('Tạo mới / sửa nháp').inputValue(), meterPolicy.versions[2].id);
    const draftForm = page.getByRole('heading', { name: 'Phiên bản biểu phí tiếp theo' }).locator('..');
    await draftForm.getByLabel('Đơn giá (VND)', { exact: true }).fill('3400');
    await draftForm.getByRole('button', { name: 'Lưu phiên bản nháp' }).click();
    await feeOverview.getByText(/3\.400/).waitFor();
    assert.equal(await page.getByLabel('Tạo mới / sửa nháp').inputValue(), '');
    await page.setViewportSize({ width: 520, height: 900 });
    assert.ok(await feeOverview.evaluate(section => section.scrollWidth <= section.clientWidth));
    await feeOverview.screenshot({ path: path.join(output, 'fee-overview.png') });
    assert.equal(errors.length, 0);
    fs.writeFileSync(path.join(output, 'test-results.json'), JSON.stringify({ status: 'passed', errors }, null, 2));
    console.log('PAYMENT UX: All checks passed.');
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
