const assert = require('node:assert/strict');
const path = require('node:path');
const { build } = require('esbuild');
const { chromium } = require('playwright');

async function run() {
  const bundle = await build({
    stdin: {
      resolveDir: path.resolve(__dirname, '..'), loader: 'jsx',
      contents: `
        import React from 'react';
        import { createRoot } from 'react-dom/client';
        import { IncidentPhotos, VerifyViolation, ViolationPhotos } from './src/components/FieldEvidence';
        import { usePortalCommand } from './src/components/PortalPanels';
        import { createApiClient } from './src/services/apiClient';
        const client = createApiClient({baseUrl: '/api/v1'});
        const root = createRoot(document.getElementById('root'));
        function TestPage({resident}) {
          const [row, update] = React.useState({
            id: 'case-1', version: 4, status: 'SUBMITTED',
            data: {requires_verification: true}
          });
          const command = usePortalCommand(client, update);
          return <>
            {!resident && <VerifyViolation row={row} client={client} command={command} />}
            <ViolationPhotos client={client} row={row} manage={!resident} />
            {!resident && <IncidentPhotos client={client} incident={{id: 'incident-1', evidence: [
              {id: 'note', evidence_type: 'NOTE'},
              {id: 'image-1', evidence_type: 'IMAGE', attachment_id: 'file-1', description: 'Ảnh tại sảnh'}
            ]}} />}
          </>;
        }
        window.renderTest = resident => root.render(<TestPage key={String(resident)} resident={resident} />);
        window.renderTest(false);
      `,
    },
    define: { 'process.env.NODE_ENV': '"production"', 'import.meta.env': '{}' },
    outfile: 'field-test.js', bundle: true, write: false, platform: 'browser',
  });
  const browser = await chromium.launch({ headless: true, channel: 'msedge' });
  try {
    const page = await browser.newPage({ locale: 'vi-VN' });
    page.setDefaultTimeout(6000);
    const errors = [];
    const posts = [];
    const downloads = [];
    const base = '/api/v1/portal/operations/records/case-1';
    let photo = {id: 'photo-1', version: 7, published_to_resident: false};
    page.on('pageerror', error => errors.push(error.message));
    await page.route('**/*', async route => {
      const request = route.request();
      const url = new URL(request.url());
      if (url.pathname === '/') return route.fulfill({ contentType: 'text/html', body: '<main id="root"></main>' });
      if (url.pathname.endsWith('/content')) {
        downloads.push(url.pathname);
        return route.fulfill({ contentType: 'image/png', body: Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=', 'base64') });
      }
      if (url.pathname === base + '/subjects') return route.fulfill({ json: { items: [{id: 'p1', label: 'Cư dân thử nghiệm'}] } });
      if (url.pathname === base + '/evidence') return route.fulfill({ json: {items: photo ? [photo] : []} });
      if (request.method() === 'POST') {
        const body = request.postDataJSON();
        posts.push([url.pathname, body, Boolean(request.headers()['idempotency-key'])]);
        if (body.action === 'VERIFY') return route.fulfill({ json: {
          id: 'case-1', status: 'SUBMITTED', version: 5, data: {...body.data, requires_verification: true, verification: {note: body.reason}},
        } });
        photo = body.action === 'REVOKE' ? null : {...photo, version: photo.version + 1, published_to_resident: body.action === 'PUBLISH'};
        return route.fulfill({ json: photo || {revoked: true} });
      }
      return route.abort();
    });
    await page.goto('https://field.test/');
    await page.addStyleTag({ content: bundle.outputFiles.find(file => file.path.endsWith('.css')).text });
    await page.addScriptTag({ content: bundle.outputFiles.find(file => file.path.endsWith('.js')).text });
    const button = name => page.getByRole('button', {name, exact: true});
    await button('Xem ảnh sự cố').click();
    await page.locator('img').first().waitFor();
    await button('Ảnh biên bản').click();
    await button('Xem ảnh biên bản').click();
    await page.locator('img').nth(1).waitFor();
    assert.equal(await button('Công bố cho cư dân').count(), 0);
    await button('Xác minh biên bản').click();
    await page.getByLabel('Cư dân liên quan').selectOption('p1');
    await page.getByLabel('Kết quả xác minh').fill('Đã đối chiếu biên bản.');
    await button('Lưu kết quả xác minh').click();
    async function act(label) {
      await button(label).click();
      await page.getByLabel('Lý do — ' + label).fill('Đã kiểm tra nội dung.');
      await button('Xác nhận').click();
    }
    await act('Công bố cho cư dân');
    await button('Ngừng công bố').waitFor();
    await page.evaluate(() => window.renderTest(true));
    await button('Ảnh biên bản').click();
    await button('Xem ảnh biên bản').click();
    await page.locator('img').first().waitFor();
    assert.equal(await button('Ngừng công bố').count(), 0);
    assert.equal(await button('Thu hồi ảnh vĩnh viễn').count(), 0);
    await page.evaluate(() => window.renderTest(false));
    await button('Ảnh biên bản').click();
    await act('Ngừng công bố');
    await act('Thu hồi ảnh vĩnh viễn');
    await page.getByText('Chưa có ảnh để xem.').waitFor();
    assert.deepEqual(posts.map(([, body, keyed]) => [body.action, body.expected_version, keyed]), [
      ['VERIFY', 4, true], ['PUBLISH', 7, true], ['UNPUBLISH', 8, true], ['REVOKE', 9, true],
    ]);
    assert.equal(posts[0][1].data.subject_account_id, 'p1');
    assert.equal(posts[0][0], base + '/actions');
    assert.ok(posts.slice(1).every(([url]) => url === base + '/evidence/photo-1/actions'));
    assert.deepEqual(downloads, ['/api/v1/security/incidents/incident-1/evidence/image-1/content',
      base + '/evidence/photo-1/content', base + '/evidence/photo-1/content']);
    assert.deepEqual(errors, []);
    console.log('FIELD_EVIDENCE_UX=PASS');
  } finally {
    await browser.close();
  }
}
run().catch(error => { console.error(error.message); process.exitCode = 1; });
