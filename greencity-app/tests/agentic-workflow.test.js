import test from 'node:test';
import assert from 'node:assert/strict';
import { build } from 'esbuild';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import { assistantReducer, createAssistantState, createConversation, restoreAssistantState } from '../src/data/assistantStore.js';
import { createApiClient } from '../src/services/apiClient.js';
import { requestAssistantReply } from '../src/services/greenAssistant.js';

const componentsDir = fileURLToPath(new URL('../src/components/', import.meta.url));

test('apiClient.converseAssistantWorkflow validates response contract and preserves history', async () => {
  const calls = [];
  const client = createApiClient({
    baseUrl: '/api/v1',
    fetchImpl: async (url, init = {}) => {
      calls.push({ url, body: init.body ? JSON.parse(init.body) : null });
      if (url.endsWith('/auth/login')) {
        return new Response(JSON.stringify({ access_token: 'tok-wf' }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.endsWith('/auth/me')) {
        return new Response(JSON.stringify({
          account_id: 'acc-1',
          tenant_id: 'ten-1',
          username: 'res_wf',
          full_name: 'Resident WF',
          roles: ['resident'],
          active_site_id: 'site-1',
          allowed_sites: [{ id: 'site-1', code: 'GC', name: 'GreenCity' }],
        }), { status: 200, headers: { 'Content-Type': 'application/json' } });
      }
      if (url.endsWith('/portal/assistant/workflow')) {
        return new Response(JSON.stringify({
          reply: 'Dư nợ căn B2-1205 là 1250000 VND [1].',
          detected_language: 'vi',
          standalone_query: 'Kiểm tra công nợ căn hộ',
          routes: ['UNIT_BILLING'],
          citations: [{ source: 'billing_invoices', id: 'inv-1', title: 'INV-001', version: 1, excerpt: '1250000 VND' }],
          proposed_action: { kind: 'OPEN_TAB', requires_confirmation: false, target_tab: 'payments' },
          evaluation: { status: 'PASS', iterations: 1, verified_facts: true, feedback_applied: null },
          retrieval_strategy: 'HYBRID_RRF_CRAG',
          transformed_queries: ['Kiểm tra công nợ căn hộ', 'cong no hoa don can ho'],
        }), { status: 200, headers: { 'Content-Type': 'application/json' } });
      }
      throw new Error(`Unexpected URL ${url}`);
    },
  });

  await client.authenticate('res_wf', 'synthetic-password-123');

  const result = await requestAssistantReply({
    client,
    question: 'Kiểm tra công nợ căn hộ',
    unitId: 'unit-1',
    useWorkflow: true,
    messages: [
      { id: 'u0', role: 'user', text: 'Xin chào', status: 'complete', createdAt: 1000 },
      { id: 'a0', role: 'assistant', text: 'Chào anh/chị', status: 'complete', createdAt: 1001 },
    ],
  });

  assert.equal(result.text, 'Dư nợ căn B2-1205 là 1250000 VND [1].');
  assert.equal(result.meta.citations.length, 1);
  assert.equal(result.meta.proposedAction.target_tab, 'payments');
  assert.equal(result.meta.retrievalStrategy, 'HYBRID_RRF_CRAG');
  assert.equal(result.meta.transformedQueries.length, 2);
  const wfCall = calls.find(c => c.url.endsWith('/portal/assistant/workflow'));
  assert.deepEqual(wfCall.body.history, [
    { role: 'user', content: 'Xin chào' },
    { role: 'assistant', content: 'Chào anh/chị' },
  ]);
});

test('assistantStore persists optional workflow meta cleanly and rejects invalid meta', () => {
  const u1 = { id: 'u1', role: 'user', text: 'Đèn hỏng', status: 'complete', createdAt: 1001 };
  const a1 = { id: 'a1', role: 'assistant', text: '', status: 'pending', replyTo: 'u1', attempt: 1, createdAt: 1001 };
  const s1 = assistantReducer(createAssistantState(createConversation('c1', 1000)), {
    type: 'send', conversationId: 'c1', user: u1, assistant: a1, now: 1001,
  });
  const s2 = assistantReducer(s1, {
    type: 'resolve',
    conversationId: 'c1',
    messageId: 'a1',
    text: 'Đã chuẩn bị phiếu đề xuất',
    meta: { citations: [], proposedAction: { kind: 'CREATE_SERVICE_REQUEST', title: 'Đèn hỏng' } },
    now: 1002,
  });

  const restored = restoreAssistantState(JSON.stringify(s2));
  assert.equal(restored.conversations[0].messages[1].meta.proposedAction.kind, 'CREATE_SERVICE_REQUEST');

  const invalid = structuredClone(s2);
  invalid.conversations[0].messages[1].meta = ['bad'];
  assert.throws(() => restoreAssistantState(JSON.stringify(invalid)), /Invalid message meta/);
});

test('GreenAssistant bundles and renders resident launcher label without breaking existing staff launcher', async () => {
  const require = createRequire(import.meta.url);
  const React = require('react');
  const { renderToStaticMarkup } = require('react-dom/server');
  const icons = new Proxy({}, { get: () => () => null });
  const built = await build({
    stdin: {
      contents: "export { GreenAssistant } from './assistant/GreenAssistant';",
      resolveDir: componentsDir,
      loader: 'jsx',
    },
    bundle: true,
    platform: 'node',
    format: 'cjs',
    write: false,
    external: ['react', 'react-dom/server', 'lucide-react'],
    loader: { '.css': 'empty' },
  });
  const mod = { exports: {} };
  new Function('require', 'module', 'exports', built.outputFiles[0].text)(
    name => (name === 'lucide-react' ? icons : require(name)),
    mod,
    mod.exports,
  );
  const { GreenAssistant } = mod.exports;

  const staffHtml = renderToStaticMarkup(React.createElement(GreenAssistant, { accountId: 'acc-s' }));
  assert.ok(staffHtml.includes('aria-label="Mở GreenAssistant"'));

  const residentHtml = renderToStaticMarkup(React.createElement(GreenAssistant, {
    accountId: 'acc-r',
    launcherLabel: 'Trò chuyện nhanh GreenAssistant',
  }));
  assert.ok(residentHtml.includes('aria-label="Trò chuyện nhanh GreenAssistant"'));
});
