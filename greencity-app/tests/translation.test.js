import test from 'node:test';
import assert from 'node:assert/strict';
import { build } from 'esbuild';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import { createApiClient } from '../src/services/apiClient.js';
import { errorMessage, phrase, setMessageLanguage } from '../src/preferences/messages.js';

const componentsDir = fileURLToPath(new URL('../src/components/', import.meta.url));

async function bundleComponent(contents) {
  const result = await build({
    stdin: { contents, resolveDir: componentsDir, loader: 'jsx' },
    bundle: true,
    platform: 'node',
    format: 'cjs',
    write: false,
    external: ['react', 'react-dom/server', 'lucide-react'],
    loader: { '.css': 'empty' },
  });
  return result.outputFiles[0].text;
}

const jsonResponse = (body, status = 200) => new Response(JSON.stringify(body), {
  status,
  headers: { 'Content-Type': 'application/json', 'X-Correlation-ID': '11111111-1111-4111-8111-111111111111' },
});

test('apiClient validates AI-01 translation options, language preference, record translation, and preview contracts', async () => {
  const calls = [];
  const client = createApiClient({
    baseUrl: '/api/v1',
    fetchImpl: async (url, init = {}) => {
      calls.push({ url, method: init.method || 'GET', body: init.body ? JSON.parse(init.body) : null });
      if (url.endsWith('/auth/login')) {
        return jsonResponse({
          access_token: 'tok-123',
          token_type: 'Bearer',
          user: {
            account_id: 'acc-1',
            tenant_id: 'ten-1',
            username: 'res_ko',
            full_name: 'Kim Minji',
            roles: ['resident'],
            active_site_id: 'site-1',
            allowed_sites: [{ id: 'site-1', code: 'GC', name: 'GreenCity' }],
          },
        });
      }
      if (url.endsWith('/auth/me')) {
        return jsonResponse({
          account_id: 'acc-1',
          tenant_id: 'ten-1',
          username: 'res_ko',
          full_name: 'Kim Minji',
          roles: ['resident'],
          active_site_id: 'site-1',
          allowed_sites: [{ id: 'site-1', code: 'GC', name: 'GreenCity' }],
        });
      }
      if (url.endsWith('/ai/translate/options')) {
        return jsonResponse({
          enabled: true,
          preferred_language: 'ko',
          supported_languages: [
            { code: 'vi', label: 'Tiếng Việt' },
            { code: 'ko', label: '한국어' },
          ],
        });
      }
      if (url.endsWith('/portal/account-profile/language')) {
        return jsonResponse({
          id: 'acc-1',
          username: 'res_ko',
          full_name: 'Kim Minji',
          email: null,
          email_verified_at: null,
          profile_version: 1,
          preferred_language: init.body ? JSON.parse(init.body).preferred_language : 'ko',
        });
      }
      if (url.endsWith('/ai/translate/record')) {
        return jsonResponse({
          resource_type: 'REQUEST_MESSAGE',
          resource_id: 'msg-1',
          source_version: 2,
          detected_language: 'vi',
          target_language: 'ko',
          is_translated: true,
          cached: false,
          fields: { message: '관리사무소에서 B2-1205호 점검을 배정했습니다.' },
          disclaimer: 'Bản dịch tự động hỗ trợ giao tiếp; vui lòng đối chiếu nội dung gốc khi xác nhận chi phí hoặc cam kết.',
        });
      }
      if (url.endsWith('/ai/translate/preview')) {
        return jsonResponse({
          detected_language: 'ko',
          target_language: 'vi',
          is_translated: true,
          translated_text: 'Nước bồn rửa căn B2-1205 vẫn đang rò rỉ.',
          disclaimer: 'Bản dịch tự động hỗ trợ giao tiếp; vui lòng đối chiếu nội dung gốc khi xác nhận chi phí hoặc cam kết.',
        });
      }
      throw new Error(`Unexpected URL ${url}`);
    },
  });

  await client.authenticate('res_ko', 'secret-password-123');

  const options = await client.getTranslationOptions();
  assert.equal(options.enabled, true);
  assert.equal(options.preferred_language, 'ko');

  const updated = await client.updatePreferredLanguage('en');
  assert.equal(updated.preferred_language, 'en');

  const recordRes = await client.translateRecord({
    resourceType: 'REQUEST_MESSAGE',
    resourceId: 'msg-1',
    targetLanguage: 'ko',
  });
  assert.equal(recordRes.is_translated, true);
  assert.match(recordRes.fields.message, /B2-1205/);

  const previewRes = await client.previewTranslation({
    text: 'B2-1205 싱크대 물이 아직 새고 있습니다.',
    targetLanguage: 'vi',
  });
  assert.equal(previewRes.detected_language, 'ko');
  assert.match(previewRes.translated_text, /B2-1205/);

  await assert.rejects(
    () => client.updatePreferredLanguage('xx'),
    /supported language code/,
  );
});

test('TranslatedRecord and DraftTranslationBar stay hidden when disabled and render cleanly when enabled', async () => {
  const require = createRequire(import.meta.url);
  const React = require('react');
  const { renderToStaticMarkup } = require('react-dom/server');
  const icons = { Languages: () => null, LoaderCircle: () => null, RotateCcw: () => null };
  const code = await bundleComponent(
    "export { TranslatedRecord, DraftTranslationBar, syncCachedPreferredLanguage } from './TranslationControls';",
  );
  const mod = { exports: {} };
  new Function('require', 'module', 'exports', code)(
    name => (name === 'lucide-react' ? icons : require(name)),
    mod,
    mod.exports,
  );
  const { TranslatedRecord, DraftTranslationBar, syncCachedPreferredLanguage } = mod.exports;

  // Disabled / empty client renders original content with zero controls
  const disabledHtml = renderToStaticMarkup(
    React.createElement(
      TranslatedRecord,
      {
        client: {},
        resourceType: 'PORTAL_CONTENT',
        resourceId: 'cnt-1',
        version: 1,
        original: { title: 'Thông báo B2', body: 'Nội dung gốc' },
      },
      ({ values, controls }) => React.createElement('div', null, values.title, controls, values.body),
    ),
  );
  assert.equal(disabledHtml, '<div>Thông báo B2Nội dung gốc</div>');

  // Enabled client renders translation selector + button + draft preview trigger
  const enabledClient = {
    getTranslationOptions: async () => ({ enabled: true, preferred_language: 'ko', supported_languages: [{ code: 'ko', label: '한국어' }] }),
    translateRecord: async () => ({}),
    previewTranslation: async () => ({}),
  };
  syncCachedPreferredLanguage(enabledClient, 'ko');

  const enabledHtml = renderToStaticMarkup(
    React.createElement(
      React.Fragment,
      null,
      React.createElement(
        TranslatedRecord,
        {
          client: enabledClient,
          enabled: true,
          resourceType: 'PORTAL_CONTENT',
          resourceId: 'cnt-1',
          version: 1,
          original: { title: 'Thông báo B2', body: 'Nội dung gốc' },
        },
        ({ values, controls }) => React.createElement('div', null, values.title, controls, values.body),
      ),
      React.createElement(DraftTranslationBar, {
        client: enabledClient,
        enabled: true,
        text: 'Xin chào cư dân tòa B2',
        suggestedTargetLanguage: 'ko',
      }),
    ),
  );
  assert.ok(enabledHtml.includes('Dịch tự động'));
  assert.ok(enabledHtml.includes('Xem trước bản dịch'));
  assert.ok(enabledHtml.includes('한국어'));
});

test('errorMessage preserves specific AI-01 fallback guidance in Vietnamese and English', () => {
  try {
    setMessageLanguage('vi');
    assert.equal(
      errorMessage({ status: 503, code: 'ERR-TRANSLATION-UNAVAILABLE', message: 'Tạm thời chưa dịch được nội dung này. Bạn vẫn có thể xem nguyên bản.' }),
      'Tạm thời chưa dịch được nội dung này. Bạn vẫn có thể xem nguyên bản.',
    );
    assert.equal(
      errorMessage({ status: 503, code: 'ERR-TRANSLATION-UNAVAILABLE', message: 'Tạm thời chưa dịch được bản xem trước. Bạn vẫn có thể gửi nội dung gốc.' }),
      'Tạm thời chưa dịch được bản xem trước. Bạn vẫn có thể gửi nội dung gốc.',
    );
    setMessageLanguage('en');
    assert.equal(
      errorMessage({ status: 503, code: 'ERR-TRANSLATION-DISABLED', message: 'Tính năng dịch tự động hiện chưa được bật.' }),
      'Automated translation is currently disabled.',
    );
    assert.equal(phrase('Phát hiện {0} → {1}. ', 'KO', 'VI'), 'Detected KO → VI. ');
  } finally {
    setMessageLanguage('vi');
  }
});
