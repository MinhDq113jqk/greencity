import test from 'node:test';
import assert from 'node:assert/strict';
import { build } from 'esbuild';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import React from 'react';
import ReactDOMServer from 'react-dom/server';
import { createApiClient } from '../src/services/apiClient.js';
import { createIdempotencyKeyStore } from '../src/services/idempotencyAttempt.js';
import { codeLabel } from '../src/preferences/messages.js';

const require = createRequire(import.meta.url);
const componentsDir = fileURLToPath(new URL('../src/components/', import.meta.url));

async function loadComponentModule(entryRelative) {
  const result = await build({
    stdin: {
      contents: `export * from '${entryRelative}';`,
      resolveDir: componentsDir,
      loader: 'jsx',
    },
    bundle: true,
    platform: 'node',
    format: 'cjs',
    write: false,
    external: ['react', 'react-dom', 'react-dom/server', 'lucide-react'],
    loader: { '.css': 'empty' },
  });
  const iconStub = new Proxy({}, { get: () => () => null });
  const mod = { exports: {} };
  const fn = new Function('require', 'module', 'exports', result.outputFiles[0].text);
  fn(name => (name === 'lucide-react' ? iconStub : require(name)), mod, mod.exports);
  return mod.exports;
}

const jsonResponse = (body, status = 200) => new Response(JSON.stringify(body), {
  status,
  headers: { 'Content-Type': 'application/json', 'X-Correlation-ID': '22222222-2222-4222-8222-222222222222' },
});

test('apiClient supports commercial business, resident directory/voting, and AI translation resource types', async () => {
  const calls = [];
  const client = createApiClient({
    baseUrl: '/api/v1',
    fetchImpl: async (url, init = {}) => {
      calls.push({
        url,
        method: init.method || 'GET',
        headers: init.headers || {},
        body: typeof init.body === 'string' ? JSON.parse(init.body) : null,
      });
      if (url.endsWith('/ai/translate/record')) {
        const reqBody = JSON.parse(init.body);
        return jsonResponse({
          resource_type: reqBody.resource_type,
          resource_id: reqBody.resource_id,
          source_version: 1,
          detected_language: 'vi',
          target_language: reqBody.target_language,
          is_translated: true,
          cached: false,
          disclaimer: 'Bản dịch tự động hỗ trợ giao tiếp.',
          fields: { title: 'GreenFit Gym', description: '10% resident discount' },
        });
      }
      return jsonResponse({ items: [] });
    },
  });

  for (const resourceType of ['COMMERCIAL_BUSINESS', 'AMENITY_PROPOSAL']) {
    const tr = await client.translateRecord({
      resourceType,
      resourceId: 'biz-001',
      targetLanguage: 'en',
    });
    assert.equal(tr.resource_type, resourceType);
    assert.equal(tr.is_translated, true);
  }

  await client.getResidentBusinessRecommendations({ unitId: 'u-1', limit: 3 });
  await client.castResidentAmenityVote('prop-1', 'u-1');
  await client.withdrawResidentAmenityVote('prop-1', 'u-1');
  await client.issueCommercialInvitation('biz-1', {
    username: 'merchant_01',
    verification_reference: 'FM-0404-01',
  });

  assert.ok(calls.some(c => c.url.includes('/resident/businesses/recommendations?limit=3&unit_id=u-1')));
  assert.ok(calls.some(c => c.url.endsWith('/resident/amenity-proposals/prop-1/votes') && c.body?.unit_id === 'u-1'));
  assert.ok(calls.some(c => c.url.endsWith('/resident/amenity-proposals/prop-1/votes/withdraw') && c.body?.unit_id === 'u-1'));
  assert.ok(calls.some(c => c.url.endsWith('/commercial/businesses/biz-1/invitations') && c.body?.verification_reference === 'FM-0404-01'));
});

test('codeLabel maps commercial permits, statuses, and fit-out types cleanly', () => {
  assert.ok(codeLabel('PHARMACY_ELIGIBILITY_GPP').length > 5);
  assert.ok(codeLabel('SPORTS_ELIGIBILITY_CERT').length > 5);
  assert.ok(codeLabel('EXPIRED_PERMIT_REVIEW').length > 5);
});

test('ResidentCommercialPanel, MerchantPortalView, and CommercialDesktopView bundle and SSR-render cleanly', async () => {
  const residentMod = await loadComponentModule('./ResidentCommercialPanel.jsx');
  const merchantMod = await loadComponentModule('./MerchantPortalView.jsx');
  const staffMod = await loadComponentModule('./CommercialDesktopView.jsx');

  const resHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(residentMod.ResidentCommercialPanel, {
      client: {},
      unitId: 'u-1',
      units: [{ id: 'u-1', unit_number: 'W1-1208', building_id: 'b-1', building_name: 'Tòa W1' }],
    }),
  );
  assert.match(resHtml, /Tiện ích &amp; Cửa hàng nội khu/);

  const merHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(merchantMod.MerchantPortalView, {
      account: {
        accountId: 'm-1',
        name: 'Đối tác GreenFit',
        site: 'GreenCity West',
        activeSiteId: 's-1',
        allowedSites: [{ id: 's-1', name: 'GreenCity West' }],
      },
      client: {},
      onLogout: () => {},
    }),
  );
  assert.match(merHtml, /Cổng Đơn vị kinh doanh/);
  assert.match(merHtml, /Cô lập dữ liệu đối tác/);

  const staffHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(staffMod.CommercialDesktopView, {
      account: {
        accountId: 'st-1',
        label: 'Quản lý Kinh doanh',
        roles: ['commercial_manager'],
      },
      client: {},
    }),
  );
  assert.match(staffHtml, /Kinh doanh &amp; Mặt bằng thương mại/);
  assert.match(staffHtml, /Hồ sơ &amp; Mã mời tại quầy/);

  // UX-3: Accountant-only lands directly on Thi công & Tiền cọc (fitouts tab)
  const financeHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(staffMod.CommercialDesktopView, {
      account: {
        accountId: 'acc-1',
        label: 'Kế toán BQL',
        roles: ['accountant'],
      },
      client: {},
    }),
  );
  assert.match(financeHtml, /data-commercial-tab="fitouts"[^>]*aria-selected="true"/);

  // P2-1: IT admin-only does NOT get commercial-admin vetting actions
  const adminHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(staffMod.CommercialDesktopView, {
      account: {
        accountId: 'adm-1',
        label: 'Quản trị hệ thống',
        roles: ['admin'],
      },
      client: {},
    }),
  );
  assert.doesNotMatch(adminHtml, /Tiếp nhận hồ sơ mới/);
});

test('createIdempotencyKeyStore reuses key across retries and rotates on edit or clear', () => {
  let seq = 0;
  const store = createIdempotencyKeyStore(() => `uuid-${++seq}`);
  const payload = { brand_name: 'Alpha Gym', tax_code: '0109998887' };
  const k1 = store.getKey('create-biz', 'biz', payload);
  const k2 = store.getKey('create-biz', 'biz', { ...payload });
  assert.equal(k1, 'biz-uuid-1');
  assert.equal(k2, k1);

  const kEdited = store.getKey('create-biz', 'biz', { ...payload, brand_name: 'Beta Gym' });
  assert.equal(kEdited, 'biz-uuid-2');

  store.clear('create-biz');
  const kAfterSuccess = store.getKey('create-biz', 'biz', { ...payload, brand_name: 'Beta Gym' });
  assert.equal(kAfterSuccess, 'biz-uuid-3');
});
