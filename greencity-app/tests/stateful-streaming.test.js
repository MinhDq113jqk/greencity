import test from 'node:test';
import assert from 'node:assert/strict';
import { build } from 'esbuild';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import {
  assistantReducer,
  createAssistantState,
  createConversation,
  restoreAssistantState,
} from '../src/data/assistantStore.js';
import { createApiClient } from '../src/services/apiClient.js';
import { requestAssistantReply } from '../src/services/greenAssistant.js';
import { errorMessage, setMessageLanguage } from '../src/preferences/messages.js';

const componentsDir = fileURLToPath(new URL('../src/components/', import.meta.url));

function makeSplitSseResponse(chunks) {
  const encoder = new TextEncoder();
  let idx = 0;
  const stream = new ReadableStream({
    pull(controller) {
      if (idx < chunks.length) {
        controller.enqueue(encoder.encode(chunks[idx++]));
      } else {
        controller.close();
      }
    },
  });
  return new Response(stream, {
    status: 200,
    headers: { 'Content-Type': 'text/event-stream; charset=utf-8' },
  });
}

test('apiClient.streamAssistantWorkflow parses split SSE frames and delivers live events + final workflow result', async () => {
  const streamedEvents = [];
  const finishPayload = {
    reply: 'Dư nợ căn B2-1205 là 880000 VND [1].',
    detected_language: 'vi',
    standalone_query: 'Kiểm tra công nợ căn B2-1205',
    routes: ['UNIT_BILLING'],
    citations: [{ source: 'billing_invoices', id: 'inv-88', title: 'INV-88', version: 1, excerpt: '880000 VND' }],
    proposed_action: { kind: 'OPEN_TAB', requires_confirmation: false, target_tab: 'payments' },
    evaluation: { status: 'PASS', iterations: 1, verified_facts: true, feedback_applied: null },
    retrieval_strategy: 'HYBRID_RRF_CRAG',
    transformed_queries: ['Kiểm tra công nợ căn B2-1205'],
    checkpoint: null,
    tool_cards: [
      {
        tool_name: 'unit_billing',
        title: 'Công nợ căn B2-1205',
        state: 'output-available',
        summary: 'Tổng dư nợ: 880000 VND',
        items: [{ label: 'INV-88', value: '880000 VND' }],
      },
    ],
    steps: [
      { step: 'condense_and_route', label: 'Đã phân tích câu hỏi & định tuyến tác nhân', status: 'completed' },
      { step: 'retrieve_workers', label: 'Đã đối chiếu dữ liệu & quy chế trong phạm vi quyền', status: 'completed' },
    ],
    conversation_id: '11111111-2222-3333-4444-555555555555',
    conversation_version: 2,
  };

  const client = createApiClient({
    baseUrl: '/api/v1',
    fetchImpl: async url => {
      if (url.endsWith('/auth/login')) {
        return new Response(JSON.stringify({ access_token: 'tok-sse' }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.endsWith('/auth/me')) {
        return new Response(
          JSON.stringify({
            account_id: 'acc-sse',
            tenant_id: 'ten-sse',
            username: 'res_sse',
            full_name: 'Resident SSE',
            roles: ['resident'],
            active_site_id: 'site-sse',
            allowed_sites: [{ id: 'site-sse', code: 'GC', name: 'GreenCity' }],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.endsWith('/portal/assistant/workflow/stream')) {
        return makeSplitSseResponse([
          'event: step\ndata: {"step":"condense_and_route","label":"Đang phân tích...","stat',
          'us":"running"}\n\nevent: tool\ndata: {"tool_name":"unit_billing","title":"Công nợ căn B2-1205","state":"output-available","summary":"Tổng dư nợ: 880000 VND","items":[]}\n\n',
          'event: text-delta\ndata: {"delta":"Dư nợ căn B2-1205 "}\n\nevent: text-delta\ndata: {"delta":"là 880000 VND [1]."}\n\n',
          `event: finish\ndata: ${JSON.stringify(finishPayload)}\n\n`,
        ]);
      }
      throw new Error(`Unexpected URL ${url}`);
    },
  });

  await client.authenticate('res_sse', 'synthetic-password-123');

  const result = await requestAssistantReply({
    client,
    question: 'Kiểm tra công nợ căn B2-1205',
    unitId: 'unit-b2-1205',
    useWorkflow: true,
    useStreaming: true,
    backendConversationId: '11111111-2222-3333-4444-555555555555',
    expectedVersion: 1,
    onStreamEvent: evt => streamedEvents.push(evt),
  });

  assert.equal(result.text, 'Dư nợ căn B2-1205 là 880000 VND [1].');
  assert.equal(result.meta.toolCards.length, 1);
  assert.equal(result.meta.steps.length, 2);
  assert.equal(result.meta.backendConversationId, '11111111-2222-3333-4444-555555555555');
  assert.equal(result.meta.backendConversationVersion, 2);
  assert.deepEqual(
    streamedEvents.map(e => e.event),
    ['step', 'tool', 'text-delta', 'text-delta', 'finish'],
  );
});

test('apiClient.resumeAssistantWorkflow sends Idempotency-Key and maps stale checkpoint error cleanly', async () => {
  const seenHeaders = [];
  let shouldConflict = false;
  const client = createApiClient({
    baseUrl: '/api/v1',
    fetchImpl: async (url, init = {}) => {
      if (url.endsWith('/auth/login')) {
        return new Response(JSON.stringify({ access_token: 'tok-res' }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.endsWith('/auth/me')) {
        return new Response(
          JSON.stringify({
            account_id: 'acc-res',
            tenant_id: 'ten-res',
            username: 'res_hitl',
            full_name: 'Resident HITL',
            roles: ['resident'],
            active_site_id: 'site-res',
            allowed_sites: [{ id: 'site-res', code: 'GC', name: 'GreenCity' }],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.endsWith('/portal/assistant/workflow/resume')) {
        seenHeaders.push(init.headers);
        if (shouldConflict) {
          return new Response(
            JSON.stringify({
              error: {
                code: 'ERR-ASSISTANT-CHECKPOINT-STALE',
                message: 'Checkpoint đã xử lý.',
              },
            }),
            { status: 409, headers: { 'Content-Type': 'application/json' } },
          );
        }
        return new Response(
          JSON.stringify({
            conversation_id: 'conv-uuid-1',
            conversation_version: 3,
            reply: 'Đã tạo yêu cầu dịch vụ SR-20261205-0001 cho căn B2-1205.',
            checkpoint: {
              checkpoint_id: 'cp-1',
              node: 'completed',
              status: 'EXECUTED',
              action_kind: 'CREATE_SERVICE_REQUEST',
              missing_slots: [],
              available_units: [],
              collected_slots: { unit_number: 'B2-1205' },
              created_request_id: 'req-uuid-1',
              created_request_code: 'SR-20261205-0001',
            },
            tool_card: {
              tool_name: 'service_request_draft',
              title: 'Đã tạo phiếu SR-20261205-0001',
              state: 'approval-responded',
              summary: 'Yêu cầu đã được ghi nhận.',
              items: [],
            },
            created_request_id: 'req-uuid-1',
            created_request_code: 'SR-20261205-0001',
            citations: [],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      throw new Error(`Unexpected URL ${url}`);
    },
  });

  await client.authenticate('res_hitl', 'synthetic-password-123');
  const approved = await client.resumeAssistantWorkflow({
    conversation_id: 'conv-uuid-1',
    expected_version: 2,
    checkpoint_id: 'cp-1',
    decision: 'APPROVE',
  });
  assert.equal(approved.created_request_code, 'SR-20261205-0001');
  assert.equal(approved.checkpoint.status, 'EXECUTED');
  assert.ok(seenHeaders[0]['Idempotency-Key'].startsWith('wf-resume-'));

  shouldConflict = true;
  await assert.rejects(
    () =>
      client.resumeAssistantWorkflow({
        conversation_id: 'conv-uuid-1',
        expected_version: 3,
        checkpoint_id: 'cp-1',
        decision: 'APPROVE',
      }),
    err => {
      assert.equal(err.code, 'ERR-ASSISTANT-CHECKPOINT-STALE');
      setMessageLanguage('en');
      assert.equal(errorMessage({ code: err.code, status: 409 }), 'This proposal has already been processed or is no longer active.');
      setMessageLanguage('vi');
      return true;
    },
  );
});

test('assistantReducer handles live stream deltas, strips transient stream state on resolve, and updates HITL checkpoint meta', () => {
  const u1 = { id: 'u1', role: 'user', text: 'Báo hỏng vòi nước', status: 'complete', createdAt: 1001 };
  const a1 = { id: 'a1', role: 'assistant', text: '', status: 'pending', replyTo: 'u1', attempt: 1, createdAt: 1001 };
  let state = assistantReducer(createAssistantState(createConversation('c-stream', 1000)), {
    type: 'send',
    conversationId: 'c-stream',
    user: u1,
    assistant: a1,
    now: 1001,
  });

  state = assistantReducer(state, {
    type: 'stream',
    conversationId: 'c-stream',
    messageId: 'a1',
    streamStep: 'Đang phân tích...',
    appendText: 'Đã chuẩn bị ',
  });
  state = assistantReducer(state, {
    type: 'stream',
    conversationId: 'c-stream',
    messageId: 'a1',
    appendText: 'phiếu đề xuất.',
  });
  assert.equal(state.conversations[0].messages[1].streamText, 'Đã chuẩn bị phiếu đề xuất.');
  assert.equal(state.conversations[0].messages[1].streamStep, 'Đang phân tích...');

  state = assistantReducer(state, {
    type: 'resolve',
    conversationId: 'c-stream',
    messageId: 'a1',
    text: 'Đã chuẩn bị phiếu đề xuất cho căn B2-1205.',
    meta: {
      backendConversationId: 'conv-backend-99',
      backendConversationVersion: 1,
      checkpoint: { checkpoint_id: 'cp-99', status: 'AWAITING_APPROVAL', title: 'Rò nước bồn rửa' },
      toolCards: [],
    },
    now: 1005,
  });

  const resolvedMsg = state.conversations[0].messages[1];
  assert.equal(resolvedMsg.streamText, undefined);
  assert.equal(resolvedMsg.streamStep, undefined);
  assert.equal(state.conversations[0].backendConversationId, 'conv-backend-99');
  assert.equal(state.conversations[0].backendConversationVersion, 1);

  state = assistantReducer(state, {
    type: 'update_meta',
    conversationId: 'c-stream',
    messageId: 'a1',
    backendConversationId: 'conv-backend-99',
    backendConversationVersion: 2,
    meta: {
      checkpoint: {
        checkpoint_id: 'cp-99',
        status: 'EXECUTED',
        created_request_code: 'SR-20261205-0099',
      },
    },
    now: 1010,
  });
  assert.equal(state.conversations[0].backendConversationVersion, 2);
  assert.equal(state.conversations[0].messages[1].meta.checkpoint.created_request_code, 'SR-20261205-0099');

  const restored = restoreAssistantState(JSON.stringify(state));
  assert.equal(restored.conversations[0].backendConversationId, 'conv-backend-99');
  assert.equal(restored.conversations[0].backendConversationVersion, 2);
});

test('GreenAssistant SSR renders SSE step trace, tool cards, unit quick-picks, and HITL approval controls', async () => {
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

  const initialState = {
    version: 1,
    activeId: 'conv-ssr',
    conversations: [
      {
        id: 'conv-ssr',
        title: 'Báo hỏng vòi nước',
        createdAt: 1700000000000,
        updatedAt: 1700000005000,
        draft: '',
        backendConversationId: 'conv-backend-ssr',
        backendConversationVersion: 2,
        messages: [
          { id: 'u1', role: 'user', text: 'Báo hỏng giúp tôi', status: 'complete', createdAt: 1700000001000 },
          {
            id: 'a1',
            role: 'assistant',
            replyTo: 'u1',
            attempt: 1,
            text: 'Bạn muốn gửi yêu cầu cho căn nào?',
            status: 'complete',
            createdAt: 1700000002000,
            meta: {
              steps: [{ step: 'condense_and_route', label: 'Đã phân tích câu hỏi', status: 'completed' }],
              toolCards: [
                {
                  tool_name: 'unit_billing',
                  title: 'Công nợ căn B2-1205',
                  state: 'output-available',
                  summary: 'Tổng dư nợ: 880.000 VND',
                  items: [{ label: 'INV-01', value: '880.000 VND' }],
                },
              ],
              checkpoint: {
                checkpoint_id: 'cp-slots',
                status: 'COLLECTING_SLOTS',
                available_units: [{ id: 'u-1205', unit_number: 'B2-1205', building_name: 'Tòa B2' }],
              },
            },
          },
          { id: 'u2', role: 'user', text: 'Căn B2-1205 rò nước bồn rửa', status: 'complete', createdAt: 1700000003000 },
          {
            id: 'a2',
            role: 'assistant',
            replyTo: 'u2',
            attempt: 1,
            text: 'Vui lòng xác nhận tạo phiếu yêu cầu.',
            status: 'complete',
            createdAt: 1700000004000,
            meta: {
              checkpoint: {
                checkpoint_id: 'cp-hitl',
                status: 'AWAITING_APPROVAL',
                title: 'Rò nước bồn rửa căn B2-1205',
              },
            },
          },
        ],
      },
    ],
  };

  const mockClient = {
    resumeAssistantWorkflow: async () => ({}),
  };

  const html = renderToStaticMarkup(
    React.createElement(GreenAssistant, {
      accountId: 'acc-ssr',
      client: mockClient,
      defaultOpen: true,
      initialState,
    }),
  );

  assert.ok(html.includes('Tiến trình xử lý (1 bước)'));
  assert.ok(html.includes('Công nợ căn B2-1205'));
  assert.ok(html.includes('Đã hoàn tất'));
  assert.ok(html.includes('B2-1205 · Tòa B2'));
  assert.ok(html.includes('Xác nhận tạo yêu cầu'));
  assert.ok(html.includes('Hủy đề xuất'));
});

test('AiOperationsHub SSR enforces role-gated AI tabs and renders Knowledge, Analytics, Memory, and Quality panels', async () => {
  const require = createRequire(import.meta.url);
  const React = require('react');
  const { renderToStaticMarkup } = require('react-dom/server');
  const icons = new Proxy({}, { get: () => () => null });
  const built = await build({
    stdin: {
      contents: "export { AiOperationsHub, AiKnowledgeAdminCenter, AiAnalyticsForecastPanel, AiQualityEvaluationPanel, getAgentDisplayLabel } from './AiOperationsHub';",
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
  const {
    AiOperationsHub,
    AiKnowledgeAdminCenter,
    AiAnalyticsForecastPanel,
    AiQualityEvaluationPanel,
    getAgentDisplayLabel,
  } = mod.exports;

  assert.equal(getAgentDisplayLabel('RESIDENT_AGENT'), 'Resident Agent (Trợ lý Cư dân)');
  assert.equal(getAgentDisplayLabel('EXECUTIVE_AGENT'), 'Executive Agent (Trợ lý Điều hành)');

  const residentHtml = renderToStaticMarkup(
    React.createElement(AiOperationsHub, { client: {}, roles: ['resident'], unitId: 'u-1' }),
  );
  assert.ok(residentHtml.includes('Trí nhớ hội thoại cá nhân hóa'));
  assert.ok(!residentHtml.includes('Quản trị tri thức AI'));
  assert.ok(!residentHtml.includes('AI Phân tích &amp; Dự báo'));
  assert.ok(!residentHtml.includes('Đánh giá chất lượng AI'));

  const technicianHtml = renderToStaticMarkup(
    React.createElement(AiOperationsHub, { client: {}, roles: ['technician'] }),
  );
  assert.ok(!technicianHtml.includes('AI Phân tích &amp; Dự báo'));
  assert.ok(!technicianHtml.includes('Quản trị tri thức AI'));

  const cskhHtml = renderToStaticMarkup(
    React.createElement(AiOperationsHub, { client: {}, roles: ['cskh'] }),
  );
  assert.ok(cskhHtml.includes('Quản trị tri thức AI'));
  assert.ok(cskhHtml.includes('AI Phân tích &amp; Dự báo'));
  assert.ok(!cskhHtml.includes('Đánh giá chất lượng AI'));

  const directorHtml = renderToStaticMarkup(
    React.createElement(AiOperationsHub, { client: {}, roles: ['director'] }),
  );
  assert.ok(directorHtml.includes('Quản trị tri thức AI'));
  assert.ok(directorHtml.includes('AI Phân tích &amp; Dự báo'));
  assert.ok(directorHtml.includes('Đánh giá chất lượng AI'));

  const knowledgeHtml = renderToStaticMarkup(
    React.createElement(AiKnowledgeAdminCenter, { client: {}, roles: ['director'] }),
  );
  assert.ok(knowledgeHtml.includes('Trung tâm quản trị tri thức AI'));

  const analyticsHtml = renderToStaticMarkup(
    React.createElement(AiAnalyticsForecastPanel, { client: {} }),
  );
  assert.ok(analyticsHtml.includes('AI Phân tích, Dự báo vận hành &amp; Đa phương thức'));

  const qualityHtml = renderToStaticMarkup(
    React.createElement(AiQualityEvaluationPanel, { client: {} }),
  );
  assert.ok(qualityHtml.includes('Bảng điều khiển đánh giá chất lượng AI'));
});
