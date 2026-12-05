const assert = require('node:assert/strict');
const { randomUUID } = require('node:crypto');
const { chromium } = require('playwright');

const baseURL = process.env.UX_BASE_URL || 'http://127.0.0.1:3000/';
const siteId = randomUUID();
const unitId = randomUUID();
const buildings = [{ id: randomUUID(), name: 'Tòa A' }, { id: randomUUID(), name: 'Tòa B' }];
const survey = {
  id: randomUUID(), kind: 'SURVEY', title: 'Khảo sát chất lượng Vệ sinh', body: 'Chọn ý kiến của căn hộ.',
  publish_at: '2026-09-16T09:00:00Z', status: 'PUBLISHED', version: 1,
  policy: { options: ['Hài lòng', 'Cần cải thiện'] },
};
const surveyResponsePath = `/portal/control/content/${survey.id}/responses`;
const summaryPath = `/ai/community/${survey.id}/summarize-responses`;
const comment = 'Vệ sinh sảnh sạch sẽ.';
const checks = [];
const check = (label, condition = true) => {
  assert.ok(condition, label);
  checks.push(label);
  console.log(`PASS ${label}`);
};

async function main() {
  const browser = await chromium.launch({ headless: true, channel: 'msedge' });
  const errors = [];
  const summaryCalls = [];
  let submission;

  async function signIn(role) {
    const isManager = role === 'director';
    const accountId = randomUUID();
    const page = await browser.newPage({ locale: 'vi-VN' });
    page.on('pageerror', error => errors.push(error.message));
    await page.route('**/api/v1/**', async route => {
      const request = route.request();
      const url = new URL(request.url());
      const path = url.pathname.replace('/api/v1', '');
      const post = request.method() === 'POST';
      const respond = (json, status = 200) => route.fulfill({ status, json });
      if (path === '/auth/login') return respond({ access_token: 'survey-ux-fixture' });
      if (path === '/auth/me') return respond({ account_id: accountId, tenant_id: siteId, username: role, full_name: 'Tài khoản giả lập',
        roles: [role], active_site_id: siteId, allowed_sites: [{ id: siteId, code: 'GC', name: 'GreenCity' }] });
      if (path === '/portal/options') return respond({ buildings, units: [] });
      if (path === '/portal/profile') return respond({ selected_unit_id: unitId,
        units: [{ id: unitId, unit_number: 'A-101', building_id: buildings[0].id, permissions: ['documents'] }],
        relationships: [] });
      if (path === '/portal/content') return respond({ items: [survey] });
      if (path === surveyResponsePath) {
        if (post) {
          assert.ok(!isManager && request.headers()['idempotency-key']);
          submission = request.postDataJSON();
          return respond({ id: survey.id, answer: submission.answer, quantity: 1 }, 201);
        }
        if (!isManager) assert.equal(url.searchParams.get('unit_id'), unitId);
        return respond({ items: submission ? [{ id: survey.id, answer: submission.answer, quantity: 1 }] : [],
          totals: submission ? { [submission.answer]: 1 } : {}, can_summarize: isManager });
      }
      if (path === summaryPath) {
        assert.ok(isManager && post);
        const buildingId = url.searchParams.get('building_id');
        summaryCalls.push(buildingId);
        if (buildingId === buildings[1].id) return respond({ mode: 'INSUFFICIENT', responses: 1, comments: 0,
          options: [{ label: 'Hài lòng', count: 1 }, { label: 'Cần cải thiện', count: 0 }], topics: [], tones: {}, representatives: [] });
        return respond({ mode: 'RULES', responses: 6, comments: 5,
          options: [{ label: 'Hài lòng', count: 4 }, { label: 'Cần cải thiện', count: 2 }],
          topics: [{ topic: 'CLEANING', count: 3 }, { topic: 'PARKING', count: 2 }],
          tones: { POSITIVE: 3, NEUTRAL: 0, NEGATIVE: 2 },
          representatives: ['Có 3 ý kiến đánh giá tích cực về vệ sinh.'] });
      }
      return respond({ items: [], queues: [], metrics: {}, work_items: [], recent_outcomes: [] });
    });
    await page.goto(baseURL);
    await page.getByLabel('Tên đăng nhập').fill(role);
    await page.getByLabel('Mật khẩu', { exact: true }).fill('browser-only-password');
    await page.getByRole('button', { name: 'Đăng nhập', exact: true }).click();
    return page;
  }

  try {
    const resident = await signIn('resident');
    await resident.getByRole('tab', { name: 'Cẩm nang và lịch', exact: true }).click();
    const input = resident.getByLabel('Ý kiến bổ sung (tùy chọn)');
    await input.waitFor();
    check('The additional survey comment is optional and limited to 1000 characters',
      await input.getAttribute('maxlength') === '1000' && await input.getAttribute('required') === null);
    await resident.getByLabel('Ý kiến của căn hộ').selectOption('Hài lòng');
    await input.fill(`  ${comment}  `);
    const send = resident.getByRole('button', { name: 'Gửi phản hồi' });
    await send.click();
    await send.waitFor({ state: 'hidden' });
    assert.deepEqual(submission, { unit_id: unitId, answer: 'Hài lòng', quantity: 1, survey_comment: comment });
    check('Submitting a survey sends a trimmed comment and the completed response hides the form',
      !await resident.getByText(comment, { exact: true }).count()
      && !await resident.getByRole('button', { name: 'Tổng hợp ý kiến' }).count());

    const manager = await signIn('director');
    await manager.getByRole('navigation', { name: 'Điều hướng chính' }).getByRole('button', { name: 'Dịch vụ cư dân', exact: true }).click();
    await manager.getByRole('navigation', { name: 'Phân hệ dịch vụ cư dân' }).getByRole('button', { name: 'Nội dung', exact: true }).click();
    const building = manager.getByLabel('Tòa nhà', { exact: true });
    const summarize = manager.getByRole('button', { name: 'Tổng hợp ý kiến' });
    await building.selectOption(buildings[0].id);
    await summarize.waitFor();
    check('The summary is requested only after the manager clicks the button', !summaryCalls.length);
    await summarize.click();
    await manager.getByText('Chủ đề và sắc thái được tổng hợp theo quy tắc.', { exact: true }).waitFor();
    check('The manager sees exact totals, percentages and a paraphrase without the original comment',
      await manager.getByText('Hài lòng · 4 · 66,7%', { exact: true }).isVisible()
      && await manager.getByText('Có 3 ý kiến đánh giá tích cực về vệ sinh.', { exact: true }).isVisible()
      && !await manager.getByText(comment, { exact: true }).count());
    await building.selectOption(buildings[1].id);
    await summarize.waitFor();
    check('Changing the building clears the previously displayed summary',
      !await manager.getByText('Có 3 ý kiến đánh giá tích cực về vệ sinh.', { exact: true }).count());
    await summarize.click();
    await manager.getByText('Chưa đủ ý kiến bổ sung để phân tích chủ đề và sắc thái.', { exact: true }).waitFor();
    assert.deepEqual(summaryCalls, buildings.map(item => item.id));
    check('A survey with too few comments still displays option totals in the selected building',
      await manager.getByText('Hài lòng · 1 · 100%', { exact: true }).isVisible());
    check('The survey flow does not produce unhandled browser errors', !errors.length);
    console.log(`COMMUNITY SUMMARY UX: ${checks.length} checks passed.`);
  } finally {
    await browser.close();
  }
}

main().catch(error => { console.error(error); process.exitCode = 1; });
