const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { randomUUID } = require('node:crypto');
const { chromium } = require('playwright');

const output = process.env.BILLING_UX_ARTIFACT_DIR || path.resolve(__dirname, '../artifacts/billing-ux');
fs.mkdirSync(output, { recursive: true });
const token = randomUUID();
const checkerToken = randomUUID();
const correlationId = randomUUID();
const siteId = randomUUID();
const buildingId = randomUUID();
const billingAccountId = randomUUID();
const user = {
  account_id: randomUUID(), tenant_id: randomUUID(), username: 'accountant.browser', full_name: 'Kế toán',
  roles: ['accountant'], active_site_id: siteId, allowed_sites: [{ id: siteId, code: 'CENTRAL', name: 'GreenCity Central' }],
};
const checker = { ...user, account_id: randomUUID(), username: 'checker.browser', full_name: 'Người duyệt', roles: ['director'] };
const billingAccount = {
  id: billingAccountId, tenant_id: user.tenant_id, site_id: siteId, building_id: buildingId, unit_id: randomUUID(),
  account_number: 'BA-0101', status: 'ACTIVE', opened_on: '2026-01-01', version: 1,
};
const policyView = (body, published_at = null) => {
  const id = randomUUID();
  return { id, building_id: body.building_id, code: body.code, name: body.name, is_active: true,
    versions: [{ id: randomUUID(), fee_policy_id: id, version_number: 1, effective_from: body.effective_from,
      effective_to: null, unit_rate_vnd: body.unit_rate_vnd, basis: 'UNIT_AREA_M2',
      rounding_unit_vnd: body.rounding_unit_vnd, published_at }] };
};
// Previously approved policy is input data. New policies stay unpublished drafts.
const publishedPolicy = policyView({ building_id: buildingId, code: 'PHI-QL', name: 'Phí quản lý',
  effective_from: '2026-10-01', unit_rate_vnd: 12000, rounding_unit_vnd: 1 }, '2026-10-01T00:00:00Z');
const fixedPolicy = policyView({ building_id: buildingId, code: 'PHI-CO-DINH', name: 'Phí cố định',
  effective_from: '2026-10-01', unit_rate_vnd: 100000, rounding_unit_vnd: 1 }, '2026-10-01T00:00:00Z');
fixedPolicy.versions[0].basis = 'FIXED_UNIT';
const otherPolicy = policyView({ building_id: randomUUID(), code: 'PHI-TOA-KHAC', name: 'Phí tòa khác',
  effective_from: '2026-10-01', unit_rate_vnd: 12000, rounding_unit_vnd: 1 }, '2026-10-01T00:00:00Z');
let policies = [publishedPolicy, fixedPolicy, otherPolicy];
let periods = [];
let runs = [];
let reviews = [];
let invoices = [];
let reduction;
const reductionReason = 'Bổ sung căn cứ xác nhận khoản giảm.';
const lookupReceipt = { id: randomUUID(), receipt_number: 'RCPT-SEARCH-01', amount_vnd: 80000,
  received_at: '2026-10-31T00:00:00Z', building_name: 'Tòa B1', status: 'ALLOCATED' };
let refundEnabled = false;
let refundRow;
let refundRemaining = 20000;
const activeRefund = () => ['DRAFT', 'SUBMITTED', 'WAITING_INFO', 'APPROVED', 'RECONCILIATION'].includes(refundRow?.status);

function invoiceFor(run) {
  return { id: randomUUID(), billing_account_id: billingAccountId, billing_run_id: run.id,
    accounting_period_id: run.accounting_period_id, building_id: buildingId,
    invoice_number: 'INV-2026-10-BA0101', issued_on: '2026-10-31', due_on: '2026-10-31',
    status: 'ISSUED', total_vnd: 963000, outstanding_vnd: 963000, voided_at: null, void_reason: null, version: 1,
    items: [{ id: randomUUID(), line_number: 1, description: 'Phí quản lý tháng 10', basis: 'UNIT_AREA_M2',
      basis_quantity: 80.25, unit_rate_vnd_snapshot: 12000, rounding_unit_vnd_snapshot: 1, amount_vnd: 963000, source_pending_charge_id: null }] };
}

(async () => {
  const browser = await chromium.launch({ headless: true, channel: 'msedge' });
  const requests = []; const errors = []; const checks = [];
  const check = (name, value) => { assert.ok(value, name); checks.push(name); console.log(`PASS ${name}`); };
  const fixture = async route => {
    const request = route.request(); const url = new URL(request.url());
    const headers = { 'Content-Type': 'application/json', 'X-Correlation-ID': correlationId };
    const body = request.postData() ? request.postDataJSON() : null;
    const authorization = request.headers().authorization;
    const actor = authorization === `Bearer ${checkerToken}` ? checker : user;
    const respond = (payload, status = 200) => route.fulfill({ status, headers, body: JSON.stringify(payload) });
    const reject = (message, status = 403) => respond({ error: { code: 'ERR-FORBIDDEN', message, correlation_id: correlationId } }, status);
    requests.push({ path: url.pathname, query: Object.fromEntries(url.searchParams), method: request.method(), body, authorization,
      idempotencyKey: request.headers()['idempotency-key'] });
    if (url.pathname.endsWith('/auth/login')) return respond({ access_token: body.username === checker.username ? checkerToken : token });
    if (url.pathname.endsWith('/auth/me')) return respond(actor);
    if (url.pathname.endsWith('/service-requests')) return respond({ items: [], page: 1, page_size: 20, total: 0 });
    if (url.pathname.endsWith('/notifications')) {
      const refundNotice = {
        SUBMITTED: [checker.account_id, 'RECEIPT_REFUND_SUBMITTED', 'Đề nghị hoàn tiền chờ duyệt'],
        APPROVED: [user.account_id, 'RECEIPT_REFUND_APPROVED', 'Đề nghị hoàn tiền đã duyệt'],
      }[refundRow?.status];
      if (refundNotice?.[0] === actor.account_id) return respond({ items: [{ id: randomUUID(), domain_event_id: randomUUID(),
        delivery_status: 'PUBLISHED', read_at: '2026-10-31T08:00:00Z', created_at: '2026-10-31T08:00:00Z',
        template_code: refundNotice[1], requires_work: true, template_snapshot: { title: refundNotice[2],
          body: `Biên lai ${lookupReceipt.receipt_number}`, receipt_refund_id: refundRow.id, amount_vnd: refundRow.amount_vnd },
      }] });
      const templates = {
        SUBMITTED: [checker.account_id, 'DEBT_REDUCTION_SUBMITTED', 'Đề nghị giảm công nợ chờ duyệt'],
        WAITING_INFO: [user.account_id, 'DEBT_REDUCTION_NEEDS_INFO', 'Đề nghị giảm công nợ cần bổ sung'],
        APPROVED: [user.account_id, 'DEBT_REDUCTION_APPROVED', 'Đề nghị giảm công nợ đã duyệt'],
      };
      const notice = templates[reduction?.status];
      return respond({ items: notice?.[0] === actor.account_id ? [{ id: randomUUID(), domain_event_id: randomUUID(),
        delivery_status: 'PUBLISHED', read_at: '2026-10-31T08:00:00Z', created_at: '2026-10-31T08:00:00Z',
        template_code: notice[1], requires_work: true, template_snapshot: { title: notice[2],
          body: `Hóa đơn ${invoices[0].invoice_number}`, debt_reduction_id: reduction.id, amount_vnd: reduction.amount_vnd },
      }] : [] });
    }
    if (url.pathname.endsWith('/outbox/events')) return respond({ items: [] });
    if (url.pathname.endsWith('/portal/finance/records-lookup')) {
      const code = url.searchParams.get('code');
      const id = url.searchParams.get('invoice_id');
      const pageNumber = url.searchParams.get('page');
      const byUnit = code === 'B101';
      const items = invoices.filter(invoice => [invoice.invoice_number, billingAccount.account_number, 'B101', lookupReceipt.receipt_number]
        .includes(code) || invoice.id === id).map(invoice => ({
        id: invoice.id, invoice_number: invoice.invoice_number, total_vnd: invoice.total_vnd, outstanding_vnd: invoice.outstanding_vnd,
        unit_number: 'B101', building_name: 'Tòa B1', building_code: 'B1', period_key: '2026-10', status: invoice.status,
      }));
      return respond({ invoices: byUnit && pageNumber === '2' ? items.map(item => ({ ...item, invoice_number: 'INV-PAGE-TWO' })) : items,
        receipts: code === lookupReceipt.receipt_number ? [lookupReceipt] : [], has_more: byUnit && pageNumber === '1' });
    }
    if (url.pathname.endsWith('/portal/finance/counter-lookup')) {
      const payment = !refundEnabled ? lookupReceipt : { ...lookupReceipt, status: 'OVERPAID',
        refund: { remaining_vnd: refundRemaining, proposal: refundRow && { id: refundRow.id, status: refundRow.status, amount_vnd: refundRow.amount_vnd } } };
      return respond({ matches: [], receipt_match: true, payments: [payment], invoices: [] });
    }
    const refundSource = () => ({ payment_id: lookupReceipt.id, receipt_number: lookupReceipt.receipt_number, paid_vnd: lookupReceipt.amount_vnd,
      period_id: periods[0].id, receipt_period_key: '2026-10', period_key: '2026-10', building_name: 'Tòa B1',
      unit_number: 'B101', remaining_vnd: refundRemaining });
    if (url.pathname.endsWith(`/portal/finance/receipt-refunds/source/${lookupReceipt.id}`)) {
      return respond({ ...refundSource(), can_create: !activeRefund() && refundRemaining > 0, active_id: activeRefund() ? refundRow.id : null });
    }
    if (refundRow && url.pathname.endsWith(`/portal/finance/receipt-refunds/${refundRow.id}`)) {
      const actions = {
        SUBMITTED: [checker.account_id, ['APPROVE', 'REQUEST_INFO', 'REJECT']],
        APPROVED: [user.account_id, ['EXECUTE', 'MARK_UNCERTAIN', 'REFRESH']],
        RECONCILIATION: [user.account_id, ['CONFIRM_EXECUTION']],
      }[refundRow.status];
      return respond({ ...refundRow, source: refundSource(), history: [], available_actions: actions?.[0] === actor.account_id ? actions[1] : [] });
    }
    const source = invoice => ({ invoice_id: invoice.id, invoice_number: invoice.invoice_number,
      period_id: invoice.accounting_period_id, invoice_period_key: '2026-10', period_key: '2026-10',
      building_name: 'Tòa B1', unit_number: 'B101', outstanding_vnd: invoice.outstanding_vnd });
    if (invoices[0] && url.pathname.endsWith(`/portal/finance/debt-reductions/source/${invoices[0].id}`)) {
      return respond({ ...source(invoices[0]), can_create: true, active_id: reduction?.id });
    }
    if (reduction && url.pathname.endsWith(`/portal/finance/debt-reductions/${reduction.id}`)) {
      const actions = {
        DRAFT: [user.account_id, ['SUBMIT', 'REFRESH', 'CANCEL']],
        SUBMITTED: [checker.account_id, ['APPROVE', 'REQUEST_INFO', 'REJECT']],
        WAITING_INFO: [user.account_id, ['SUPPLEMENT', 'CANCEL']],
        APPROVED: [user.account_id, ['EXECUTE', 'REFRESH']],
      }[reduction.status];
      return respond({ ...reduction, source: source(invoices[0]), history: [],
        available_actions: actions?.[0] === actor.account_id ? actions[1] : [] });
    }
    if (url.pathname.endsWith('/portal/options')) return respond({
      buildings: [{ id: buildingId, name: 'Tòa B1' }], units: [{ id: billingAccount.unit_id, unit_number: 'B101', building_id: buildingId }],
    });
    if (url.pathname.endsWith('/portal/operations/catalog')) return respond({
      items: [{ kind: 'FEE_PUBLICATION', schema: { properties: { fee_version_id: { type: 'string' } }, required: ['fee_version_id'] } }],
    });
    if (url.pathname.endsWith('/portal/operations/options')) return respond({
      all_fee_versions: policies.flatMap(policy => policy.versions.map(version => ({
        id: version.id, label: policy.code, building_id: policy.building_id,
      }))),
    });
    if (url.pathname.endsWith('/portal/operations/records')) return respond({ items: [] });
    if (url.pathname.endsWith('/portal/resources')) return respond({ items: [{
      id: 'parking', building_id: buildingId, kind: 'PARKING', name: 'Bãi xe B1', capacity: 25, fee_vnd: 120000, deposit_vnd: 0, status: 'OPEN',
      version: 1, policy: { quota_per_unit: 1, offer_minutes: 30, credential_days: 365 },
    }] });
    if (['/portal/payment-intents', '/portal/fee-sources', '/portal/invoices'].some(suffix => url.pathname.endsWith(suffix))) {
      return respond({ items: [] });
    }
    if (url.pathname.endsWith('/portal/finance/options')) return respond({ accounts: [billingAccount], periods, invoices, payments: [], credits: [], deposits: [], staff_accounts: [user, checker] });
    if (url.pathname.endsWith('/portal/finance/reviews')) {
      const identifier = url.searchParams.get('identifier');
      if (!identifier) return respond({ items: reviews });
      return respond({ items: reviews.filter(review => review.id === identifier).map(review => {
        const maker = actor.account_id === review.account_id;
        const available_actions = {
          DRAFT: maker ? ['SUBMIT'] : [], SUBMITTED: maker ? ['CANCEL'] : ['APPROVE', 'REQUEST_INFO', 'REJECT'],
          APPROVED: ['ISSUE'], ISSUED: [],
        }[review.status];
        return { ...review, review_context: {
          period_key: periods.find(period => period.id === review.period_id).period_key, building_name: 'Tòa B1',
          available_actions, unit_numbers: { [billingAccount.unit_id]: 'B101' }, maker_name: user.full_name,
          approver_name: review.approved_by_id ? checker.full_name : null, issuer_name: review.status === 'ISSUED' ? user.full_name : null,
        } };
      }) });
    }
    if (url.pathname.endsWith('/portal/finance/commands/preview') && body?.data.debt_reduction) {
      assert.equal(body.target_id, invoices[0].id);
      assert.equal(body.period_id, periods[0].id);
      return respond({ snapshot: { outstanding_vnd: invoices[0].outstanding_vnd }, amount_vnd: body.amount_vnd, calculation_hash: 'c'.repeat(64) });
    }
    if (url.pathname.endsWith('/portal/finance/commands/preview') && body?.data.receipt_refund) {
      assert.equal(body.target_id, lookupReceipt.id);
      return respond({ snapshot: { credit_remaining_vnd: refundRemaining }, amount_vnd: body.amount_vnd, calculation_hash: 'f'.repeat(64) });
    }
    if (url.pathname.endsWith('/portal/finance/commands')) {
      if (!body) return respond({ items: [reduction, refundRow].filter(Boolean) });
      assert.equal(body.submit_for_approval, true);
      if (body.data.receipt_refund) {
        assert.equal(body.expected_hash, 'f'.repeat(64));
        refundRow = { ...body, id: randomUUID(), version: 2, status: 'SUBMITTED', snapshot: { credit_remaining_vnd: refundRemaining } };
        return respond(refundRow, 201);
      }
      assert.equal(body.expected_hash, 'c'.repeat(64));
      reduction = { ...body, id: randomUUID(), version: 2, status: 'SUBMITTED', snapshot: { outstanding_vnd: invoices[0].outstanding_vnd } };
      return respond(reduction, 201);
    }
    if (refundRow && url.pathname.endsWith(`/portal/finance/commands/${refundRow.id}/actions`)) {
      assert.equal(body.expected_version, refundRow.version);
      refundRow.status = { APPROVE: 'APPROVED', MARK_UNCERTAIN: 'RECONCILIATION', CONFIRM_EXECUTION: 'EXECUTED' }[body.action];
      refundRow.version += 1;
      if (body.action === 'APPROVE') refundRow.decision = { actor_name: checker.full_name, action: body.action, reason: body.reason };
      if (body.action === 'CONFIRM_EXECUTION') {
        assert.equal(body.data.execution_reference, 'SYN-HOAN-01');
        refundRow.data.execution_reference = body.data.execution_reference;
        refundRemaining -= refundRow.amount_vnd;
      }
      return respond(refundRow);
    }
    if (reduction && url.pathname.endsWith(`/portal/finance/commands/${reduction.id}/actions`)) {
      assert.equal(body.expected_version, reduction.version);
      reduction.status = { REQUEST_INFO: 'WAITING_INFO', SUPPLEMENT: 'DRAFT', SUBMIT: 'SUBMITTED', APPROVE: 'APPROVED', EXECUTE: 'EXECUTED' }[body.action];
      reduction.version += 1;
      if (body.action === 'REQUEST_INFO') reduction.decision = { actor_name: checker.full_name, action: body.action, reason: body.reason };
      if (body.action === 'APPROVE') reduction.decision = { actor_name: checker.full_name, action: body.action, reason: body.reason };
      if (body.action === 'SUPPLEMENT') {
        reduction.amount_vnd = body.data.amount_vnd;
        reduction.evidence_reference = body.data.evidence_reference;
      }
      if (body.action === 'EXECUTE') {
        reduction.data.execution_reference = body.data.execution_reference;
        invoices[0].outstanding_vnd -= reduction.amount_vnd;
      }
      return respond(reduction);
    }
    const decision = url.pathname.match(/\/portal\/finance\/reviews\/([^/]+)\/actions$/);
    if (decision && request.method() === 'POST') {
      const review = reviews.find(row => row.id === decision[1]);
      if (!review) return reject('Không tìm thấy bản tính', 404);
      if (body.expected_version !== review.version) return reject('Phiên bản đã thay đổi', 409);
      if (body.action === 'SUBMIT' && review.status === 'DRAFT' && actor.account_id === review.account_id) review.status = 'SUBMITTED';
      else if (body.action === 'APPROVE' && review.status === 'SUBMITTED' && actor.account_id !== review.account_id && actor.roles.some(role => ['admin', 'director'].includes(role))) {
        review.status = 'APPROVED'; review.approved_by_id = actor.account_id;
      } else if (body.action === 'ISSUE' && review.status === 'APPROVED') {
        const run = runs.find(row => row.id === review.billing_run_id);
        const invoice = invoiceFor(run); invoices.push(invoice);
        review.status = 'ISSUED'; review.issued_invoice_ids = [invoice.id];
        run.status = 'POSTED'; run.version += 1; run.completed_at = '2026-10-31T00:00:00Z';
      } else return reject('Cần đúng trạng thái và người duyệt độc lập');
      review.version += 1; return respond(review);
    }
    if (url.pathname.endsWith('/billing/accounts')) return respond({ items: [billingAccount] });
    if (url.pathname.endsWith('/billing/fee-policies')) {
      if (request.method() === 'GET') return respond({ items: policies });
      const policy = policyView(body); policies.push(policy); return respond(policy, 201);
    }
    if (url.pathname.endsWith('/billing/periods')) {
      if (request.method() === 'GET') return respond({ items: periods });
      const period = { id: randomUUID(), building_id: body.building_id, period_key: body.period_key,
        period_start: body.period_start, period_end: body.period_end, cutoff_at: body.cutoff_at, status: 'OPEN', version: 1 };
      periods.push(period); return respond(period, 201);
    }
    if (url.pathname.endsWith('/billing/runs')) {
      if (request.method() === 'GET') return respond({ items: runs });
      const run = { id: randomUUID(), billing_review_id: randomUUID(), accounting_period_id: body.accounting_period_id, fee_policy_version_id: body.fee_policy_version_id,
        building_id: buildingId, run_key: body.run_key, status: 'REVIEW', cutoff_at: periods[0].cutoff_at,
        retry_count: 0, failure_code: null, failure_detail: null, failed_at: null, completed_at: null, version: 1 };
      runs.push(run);
      reviews.push({ id: run.billing_review_id, account_id: actor.account_id, billing_run_id: run.id,
        period_id: run.accounting_period_id, status: 'DRAFT', version: 1, approved_by_id: null, issued_invoice_ids: [],
        snapshot: { invoices: [{ billing_account_id: billingAccountId, unit_id: billingAccount.unit_id, total_vnd: 963000,
          responsibility: { basis: 'owner' }, items: [{ description: 'Phí quản lý tháng 10', amount_vnd: 963000 }] }] } });
      return respond(run, 201);
    }
    if (url.pathname.endsWith('/billing/invoices')) return respond({ items: invoices });
    if (invoices[0] && url.pathname.endsWith(`/billing/invoices/${invoices[0].id}`)) return respond(invoices[0]);
    if (['/billing/payments', '/billing/unmatched-payments', '/billing/overpayment-credits'].some(suffix => url.pathname.endsWith(suffix))) return respond({ items: [] });
    return respond({ error: { code: 'ERR-NOTFOUND', message: 'Không tìm thấy fixture.', correlation_id: correlationId } }, 404);
  };
  const openAs = async actor => {
    const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: 'vi-VN' });
    await context.route('**/api/v1/**', fixture);
    const page = await context.newPage(); page.on('pageerror', error => errors.push(error.message));
    await page.goto(process.env.UX_BASE_URL || 'http://127.0.0.1:3000/');
    await page.getByLabel('Tên đăng nhập').fill(actor.username);
    await page.getByLabel('Mật khẩu').fill('browser-only-password');
    await page.getByRole('button', { name: 'Đăng nhập', exact: true }).click();
    await page.getByRole('navigation', { name: 'Điều hướng chính' }).getByRole('button', { name: 'Tài chính và công nợ', exact: true }).click();
    await page.getByRole('heading', { name: 'Tài chính và công nợ', exact: true }).waitFor();
    return page;
  };
  const card = page => page.locator('.periodic-review');
  const decide = async (page, label, afterLabel) => {
    const review = card(page);
    await review.getByLabel('Lý do quyết định').fill('Đã kiểm tra căn cứ tính phí');
    await review.getByRole('button', { name: label, exact: true }).click();
    await review.getByText(afterLabel, { exact: true }).waitFor();
  };
  try {
    const page = await openAs(user);
    const financeNav = page.getByRole('navigation', { name: 'Phân hệ tài chính và công nợ' });
    const lookup = page.getByRole('region', { name: 'Tra cứu hóa đơn và biên lai', exact: true });
    const search = async code => {
      await lookup.getByRole('searchbox').fill(code);
      await lookup.getByRole('searchbox').press('Enter');
    };
    await financeNav.getByRole('button', { name: 'Thiết lập chi phí', exact: true }).click();
    await page.getByLabel('Tòa nhà', { exact: true }).selectOption(buildingId);
    const policyForm = page.getByRole('heading', { name: 'Chính sách phí cơ bản', exact: true }).locator('..');
    await policyForm.getByLabel('Cách tính').selectOption('SERVICE_UNIT');
    await policyForm.getByLabel('Đơn giá (đồng/m³)').waitFor();
    await policyForm.getByLabel('Loại đo').selectOption('ELECTRICITY');
    await policyForm.getByLabel('Đơn giá (đồng/kWh)').waitFor();
    await policyForm.getByLabel('Cách tính').selectOption('UNIT_AREA_M2');
    await page.getByRole('heading', { name: 'Xem tác động và công bố biểu phí', exact: true }).waitFor();
    await page.getByRole('heading', { name: 'Bãi xe B1', exact: true }).waitFor();
    check('accountants can read parking rates without edit controls', await page.getByRole('button', { name: 'Sửa chính sách', exact: true }).count() === 0);
    await policyForm.getByLabel('Mã biểu phí').fill('PHI-QL-NEXT');
    await policyForm.getByLabel('Tên biểu phí').fill('Biểu phí kỳ tiếp theo');
    await policyForm.getByLabel('Hiệu lực từ').fill('2026-11-01');
    await policyForm.getByLabel('Đơn giá (đồng/m²)').fill('12000');
    await policyForm.getByLabel('Làm tròn (VND)').fill('1');
    await policyForm.getByRole('button', { name: 'Lưu biểu phí nháp', exact: true }).click();
    await page.getByText('Đã lưu bản nháp PHI-QL-NEXT.', { exact: false }).waitFor();
    check('new fee policy stays an unpublished draft', policies.length === 4 && policies.at(-1).versions[0].published_at === null);
    await page.getByRole('option', { name: 'PHI-QL-NEXT', exact: true }).waitFor({ state: 'attached' });
    check('the publication form immediately offers the saved draft', await page.getByRole('option', { name: 'PHI-TOA-KHAC', exact: true }).count() === 0);
    await page.getByRole('heading', { name: 'Tài chính và công nợ', exact: true }).scrollIntoViewIfNeeded();
    await page.screenshot({ path: path.join(output, 'finance-fee-settings.png') });
    await page.setViewportSize({ width: 375, height: 812 });
    check('finance tabs wrap within a narrow viewport', await financeNav.evaluate(node => node.scrollWidth <= node.clientWidth));
    await page.screenshot({ path: path.join(output, 'finance-fee-settings-narrow.png') });
    await page.setViewportSize({ width: 1440, height: 900 });

    await financeNav.getByRole('button', { name: 'Hóa đơn và công nợ', exact: true }).click();
    const periodForm = page.getByRole('heading', { name: 'Mở kỳ kế toán', exact: true }).locator('..');
    await periodForm.getByLabel('Tòa nhà').selectOption(buildingId);
    await periodForm.getByLabel('Mã kỳ').fill('2026-10');
    await periodForm.getByLabel('Bắt đầu').fill('2026-10-01');
    await periodForm.getByLabel('Kết thúc').fill('2026-10-31');
    await periodForm.locator('input[type="datetime-local"]').fill('2026-10-15T00:00');
    await periodForm.getByRole('button', { name: 'Mở kỳ', exact: true }).click();
    const runPanel = page.getByRole('region', { name: 'Tính nháp định kỳ', exact: true });
    await runPanel.getByRole('option', { name: /2026-10/ }).waitFor({ state: 'attached' });
    await runPanel.getByLabel('Kỳ', { exact: true }).selectOption(periods[0].id);
    check('unpublished policy is excluded from billing run choices', await runPanel.getByRole('option', { name: /PHI-QL-NEXT/ }).count() === 0);
    check('policy from another building is excluded', await runPanel.getByRole('option', { name: /PHI-TOA-KHAC/ }).count() === 0);
    check('fixed-unit fee displays VND per unit', await runPanel.getByRole('option', { name: /PHI-CO-DINH.*\/căn/ }).count() === 1);
    await runPanel.getByLabel('Version phí').selectOption(publishedPolicy.versions[0].id);
    await runPanel.screenshot({ path: path.join(output, 'billing-run-form.png') });
    await runPanel.getByRole('button', { name: 'Tính nháp', exact: true }).click();
    await card(page).getByText('Bản nháp', { exact: true }).waitFor();
    check('draft run opens its exact review and creates no invoices', page.url().endsWith(`/reviews:${reviews[0].id}`)
      && runs[0].status === 'REVIEW' && invoices.length === 0 && reviews[0].status === 'DRAFT');
    await decide(page, 'Trình duyệt', 'Đã gửi');
    check('submitted review still creates no debt', invoices.length === 0 && reviews[0].status === 'SUBMITTED');
    check('maker sees no approval action for their own review',
      await card(page).getByRole('button', { name: 'Duyệt bản tính', exact: true }).count() === 0);

    const checkerPage = await openAs(checker);
    const checkerNav = checkerPage.getByRole('navigation', { name: 'Phân hệ tài chính và công nợ' });
    await checkerNav.getByRole('button', { name: 'Thiết lập chi phí', exact: true }).click();
    await checkerPage.getByLabel('Tòa nhà', { exact: true }).selectOption(buildingId);
    await checkerPage.getByRole('button', { name: 'Sửa chính sách', exact: true }).click();
    check('authorized managers can edit a parking fee in Finance', await checkerPage.getByRole('heading', { name: 'Cập nhật chính sách', exact: true }).isVisible());
    await checkerNav.getByRole('button', { name: 'Hóa đơn và công nợ', exact: true }).click();
    await checkerPage.getByRole('button', { name: 'Mở bản tính', exact: true }).click();
    await decide(checkerPage, 'Duyệt bản tính', 'Đã duyệt');
    check('approval comes from an independent account', reviews[0].approved_by_id === checker.account_id && checker.account_id !== reviews[0].account_id);
    await page.getByRole('button', { name: 'Xem tất cả hồ sơ của nhóm', exact: true }).click();
    await page.getByRole('button', { name: 'Mở bản tính', exact: true }).click();
    await card(page).getByText('Đã duyệt', { exact: true }).waitFor();
    await decide(page, 'Phát hành hóa đơn', 'Đã phát hành');
    await card(page).screenshot({ path: path.join(output, 'billing-issued-review.png') });
    await financeNav.getByRole('button', { name: 'Hóa đơn và công nợ', exact: true }).click();
    await lookup.waitFor();
    check('the invoice workspace opens without downloading or displaying a bulk invoice list',
      !requests.some(item => item.path.endsWith('/billing/invoices')) && await lookup.locator('article').count() === 0);
    await search('khong-ton-tai');
    await lookup.getByText('Không tìm thấy hồ sơ. Kiểm tra mã hoặc nhập mã khác.').waitFor();
    await search(' inv-2026-10-ba0101 ');
    await lookup.getByRole('heading', { name: 'INV-2026-10-BA0101' }).waitFor();
    check('exact lookup normalizes the code and displays the issued amount', invoices.length === 1 && runs[0].status === 'POSTED'
      && requests.some(item => item.query.code === 'INV-2026-10-BA0101')
      && await lookup.getByText('963.000 ₫', { exact: true }).first().isVisible());
    const detailPath = `/billing/invoices/${invoices[0].id}`;
    check('fee lines are not fetched until details are requested', !requests.some(item => item.path.endsWith(detailPath)));
    await lookup.getByText('Chi tiết hóa đơn', { exact: true }).click();
    await lookup.getByText(/Phí quản lý tháng 10/).waitFor();
    await search('B101');
    await lookup.getByRole('button', { name: 'Trang sau', exact: true }).click();
    await lookup.getByRole('heading', { name: 'INV-PAGE-TWO' }).waitFor();
    check('the next page retains the apartment code', requests.some(item => item.query.code === 'B101' && item.query.page === '2'));
    await search(lookupReceipt.receipt_number);
    await lookup.getByRole('button', { name: 'Xem biên lai tại quầy' }).click();
    const counter = page.getByRole('region', { name: 'Thu tiền tại quầy', exact: true });
    await counter.getByText(/Biên lai RCPT-SEARCH-01/).waitFor();
    check('receipt handoff opens the right tracking record without re-entering its code',
      requests.some(item => item.path.endsWith('/counter-lookup') && item.query.code === lookupReceipt.receipt_number));
    await financeNav.getByRole('button', { name: 'Hóa đơn và công nợ', exact: true }).click();
    await lookup.getByRole('heading', { name: `Biên lai ${lookupReceipt.receipt_number}` }).waitFor();
    await page.setViewportSize({ width: 390, height: 844 });
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
    check('the retained lookup results fit a narrow viewport', await lookup.evaluate(element => element.scrollWidth <= element.clientWidth));
    await page.setViewportSize({ width: 1440, height: 900 });
    await lookup.scrollIntoViewIfNeeded();
    await page.screenshot({ path: path.join(output, 'billing-golden-flow.png'), fullPage: false });
    await financeNav.getByRole('button', { name: 'Nguồn phí và thanh toán', exact: true }).click();
    await page.getByRole('heading', { name: 'Nguồn phí đã đăng ký', exact: true }).waitFor();
    await page.getByLabel('Căn hộ', { exact: true }).selectOption(billingAccount.unit_id);
    await page.getByRole('heading', { name: 'Lịch sử lệnh thanh toán', exact: true }).waitFor();
    check('charge sources and payment history live under Finance', await page.getByRole('heading', { name: 'Lịch sử lệnh thanh toán', exact: true }).isVisible());

    const financialRequests = requests.filter(item => item.path.includes('/billing/') || item.path.includes('/portal/finance/'));
    const commands = financialRequests.filter(item => item.method === 'POST');
    check('billing commands preserve submission, independent approval and separate issuance',
      commands.length === 6 && commands.slice(3).map(item => item.body.action).join(',') === 'SUBMIT,APPROVE,ISSUE');
    check('financial reads and commands use authenticated sessions', financialRequests.every(item => [token, checkerToken].some(value => item.authorization === `Bearer ${value}`)));
    check('all commands carry idempotency keys and no forged scope', commands.every(item => item.idempotencyKey && !/"(?:tenant_id|site_id|role)"/.test(JSON.stringify(item.body))));

    await financeNav.getByRole('button', { name: 'Hóa đơn và công nợ', exact: true }).click();
    const sourceInvoice = lookup.locator('article').filter({ hasText: invoices[0].invoice_number });
    await sourceInvoice.getByRole('button', { name: 'Đề nghị giảm công nợ', exact: true }).click();
    await page.getByText(/Căn B101 · Tòa B1 · Kỳ hóa đơn 2026-10/).waitFor();
    check('One invoice click preloads the correct apartment and period', page.url().endsWith(`/debt-reduction-new:${invoices[0].id}`));
    await page.getByLabel('Số tiền đề nghị giảm (đồng)').fill('125000');
    await page.getByLabel('Căn cứ điều chỉnh').fill('BIEN-BAN-01');
    await page.getByLabel('Lý do điều chỉnh').fill('Sai phí quản lý.');
    await page.getByRole('button', { name: 'Xem trước điều chỉnh' }).click();
    await page.getByText('838.000 ₫', { exact: true }).waitFor();
    await page.getByRole('button', { name: 'Trình duyệt đề nghị' }).click();
    await page.locator('.periodic-review').getByText('Đã gửi', { exact: true }).waitFor();
    check('Submission opens its exact record and leaves the invoice balance unchanged',
      page.url().endsWith(`/debt-reduction:${reduction.id}`) && invoices[0].outstanding_vnd === 963000);

    const inbox = target => target.getByRole('navigation', { name: 'Điều hướng chính' }).getByRole('button', { name: 'Thông báo', exact: true });
    await inbox(checkerPage).click();
    await checkerPage.getByRole('button', { name: 'Mở đề nghị để duyệt' }).click();
    await checkerPage.getByText('838.000 ₫', { exact: true }).waitFor();
    await checkerPage.setViewportSize({ width: 390, height: 844 });
    check('Reviewer opens the exact proposal and sees all balances on mobile', checkerPage.url().endsWith(`/debt-reduction:${reduction.id}`)
      && await checkerPage.locator('.periodic-review').evaluate(element => element.scrollWidth <= element.clientWidth));
    await checkerPage.getByLabel('Lý do xử lý').fill(reductionReason);
    await checkerPage.getByRole('button', { name: 'Yêu cầu bổ sung', exact: true }).click();
    await checkerPage.getByText(reductionReason, { exact: true }).waitFor();

    await inbox(page).click();
    await page.getByRole('button', { name: 'Xem yêu cầu bổ sung', exact: true }).click();
    await page.getByText(reductionReason, { exact: true }).waitFor();
    await page.getByRole('button', { name: 'Bổ sung đề nghị' }).click();
    await page.getByLabel('Căn cứ điều chỉnh').fill('BIEN-BAN-02');
    await page.getByRole('button', { name: 'Xem trước điều chỉnh' }).click();
    await page.getByRole('button', { name: 'Lưu nội dung cập nhật' }).click();
    await page.getByText('BIEN-BAN-02', { exact: false }).waitFor();
    await page.getByLabel('Lý do xử lý').fill('Đã bổ sung căn cứ.');
    await page.getByRole('button', { name: 'Trình duyệt', exact: true }).click();
    await page.locator('.periodic-review').getByText('Đã gửi', { exact: true }).waitFor();
    check('Accounting receives the reason, updates the evidence, and resubmits the same proposal',
      reduction.evidence_reference === 'BIEN-BAN-02' && invoices[0].outstanding_vnd === 963000);

    await inbox(checkerPage).click();
    await checkerPage.getByRole('button', { name: 'Mở đề nghị để duyệt' }).click();
    await checkerPage.getByLabel('Lý do xử lý').fill('Đã đối chiếu biên bản.');
    await checkerPage.getByRole('button', { name: 'Duyệt đề nghị', exact: true }).click();
    await checkerPage.locator('.periodic-review').getByText('Đã duyệt', { exact: true }).waitFor();
    await inbox(page).click();
    await page.getByRole('button', { name: 'Mở đề nghị để ghi nhận', exact: true }).click();
    await page.getByLabel('Lý do xử lý').fill('Đã lập chứng từ giảm công nợ.');
    await page.getByLabel('Mã chứng từ điều chỉnh').fill('SYN-DC-02');
    await page.getByRole('button', { name: 'Ghi nhận giảm công nợ' }).click();
    await page.getByText('Đã ghi nhận theo chứng từ SYN-DC-02.').waitFor();
    check('The approved notice leads to separate posting and shows the resulting balance', invoices[0].outstanding_vnd === 838000
      && await page.locator('.periodic-review .portal-badge').getByText('Đã ghi nhận', { exact: true }).isVisible());
    await page.locator('.periodic-review').screenshot({ path: path.join(output, 'debt-reduction-record.png') });

    refundEnabled = true;
    await financeNav.getByRole('button', { name: 'Hóa đơn và công nợ', exact: true }).click();
    await search(lookupReceipt.receipt_number);
    await lookup.getByRole('button', { name: 'Xem biên lai tại quầy' }).click();
    await counter.getByRole('button', { name: 'Đề nghị hoàn tiền', exact: true }).click();
    check('The receipt opens a prefilled refund draft in one click', page.url().endsWith(`/receipt-refund-new:${lookupReceipt.id}`)
      && await page.getByLabel('Số tiền đề nghị hoàn (đồng)').inputValue() === '20000');
    await page.getByLabel('Số tiền đề nghị hoàn (đồng)').fill('12000');
    await page.getByLabel('Căn cứ đề nghị hoàn tiền').fill('YEU-CAU-01');
    await page.getByLabel('Lý do hoàn tiền').fill('Hoàn một phần tiền thu thừa.');
    await page.getByRole('button', { name: 'Xem trước đề nghị hoàn tiền' }).click();
    await page.getByText('8.000 ₫', { exact: true }).waitFor();
    await page.getByRole('button', { name: 'Trình duyệt đề nghị' }).click();
    await page.locator('.periodic-review').getByText('Đã gửi', { exact: true }).waitFor();
    await page.getByRole('button', { name: 'Quay lại biên lai' }).click();
    await counter.getByRole('button', { name: 'Xem hồ sơ hoàn tiền' }).waitFor();
    check('The same receipt links to the pending request instead of offering a duplicate',
      await counter.getByRole('button', { name: 'Đề nghị hoàn tiền', exact: true }).count() === 0);
    await inbox(checkerPage).click();
    await checkerPage.getByRole('button', { name: 'Mở đề nghị để duyệt' }).click();
    await checkerPage.getByLabel('Lý do xử lý').fill('Đã xác minh đề nghị hoàn tiền.');
    await checkerPage.getByRole('button', { name: 'Duyệt đề nghị', exact: true }).click();
    await checkerPage.locator('.periodic-review').getByText('Đã duyệt', { exact: true }).waitFor();
    check('Reviewer opens the exact refund and approval keeps the recorded balance unchanged',
      checkerPage.url().endsWith(`/receipt-refund:${refundRow.id}`) && refundRemaining === 20000);
    await inbox(page).click();
    await page.getByRole('button', { name: 'Mở đề nghị để ghi nhận hoàn tiền' }).click();
    await page.getByLabel('Lý do xử lý').fill('Chờ chứng từ xác nhận.');
    await page.getByRole('button', { name: 'Chuyển sang chờ đối soát' }).click();
    await page.locator('.periodic-review .portal-badge').getByText('Chờ đối soát').waitFor();
    check('Reconciliation does not require a confirmation reference and does not consume the overpayment', refundRemaining === 20000);
    await page.getByRole('button', { name: 'Quay lại biên lai' }).click();
    await counter.getByText('Chờ đối soát', { exact: true }).waitFor();
    await counter.getByRole('button', { name: 'Xem hồ sơ hoàn tiền' }).click();
    await page.getByLabel('Lý do xử lý').fill('Đã đối chiếu chứng từ.');
    const confirmRefund = page.getByRole('button', { name: 'Xác nhận kết quả đối soát' });
    check('The refund cannot be recorded without a confirmation reference', await confirmRefund.isDisabled());
    await page.getByLabel('Mã chứng từ xác nhận đã hoàn tiền').fill('SYN-HOAN-01');
    await confirmRefund.click();
    await page.getByText('Đã hoàn theo chứng từ SYN-HOAN-01.').waitFor();
    await page.locator('.periodic-review').screenshot({ path: path.join(output, 'receipt-refund-record.png') });
    await page.getByRole('button', { name: 'Quay lại biên lai' }).click();
    await counter.getByText('Đã hoàn', { exact: true }).waitFor();
    check('The receipt shows the recorded refund, with the correct remaining overpayment', refundRemaining === 8000
      && await counter.getByText(/Tiền thừa còn lại 8[.,]000/).isVisible());
    check('no unhandled browser errors', errors.length === 0);
    fs.writeFileSync(path.join(output, 'test-results.json'), JSON.stringify({ passed: checks.length, checks, errors }, null, 2));
    console.log(`BILLING UX: ${checks.length} checks passed.`);
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
