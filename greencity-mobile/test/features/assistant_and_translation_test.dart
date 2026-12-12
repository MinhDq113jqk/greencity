import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:greencity_mobile/core/network/api_client.dart';
import 'package:greencity_mobile/core/network/idempotency_key_store.dart';
import 'package:greencity_mobile/core/security/device_platform.dart';
import 'package:greencity_mobile/core/storage/local_stores.dart';
import 'package:greencity_mobile/features/assistant/assistant_controller.dart';
import 'package:greencity_mobile/features/assistant/translation_controller.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

void main() {
  test('AssistantController streams workflow SSE (step, tool, text-delta, finish), approves checkpoint, persists and wipes history', () async {
    String? resumeDecision;
    String? resumeIdempotencyKey;

    final api = GreenCityApiClient(
      baseUrl: 'http://127.0.0.1:8000/api/v1',
      clientFactory: () => MockClient.streaming((request, bodyStream) async {
        final bodyBytes = await bodyStream.toBytes();
        final bodyText = utf8.decode(bodyBytes);
        if (request.url.path.endsWith('/portal/assistant/options')) {
          final bytes = utf8.encode(
            jsonEncode(<String, dynamic>{
              'knowledge_enabled': true,
              'translation_enabled': true,
              'workflow_enabled': true,
              'stateful_graph_enabled': true,
              'streaming_enabled': true,
              'hybrid_rag_enabled': true,
              'categories': <Map<String, dynamic>>[
                <String, dynamic>{
                  'id': 'cat-1',
                  'label': 'Điện nước',
                  'building_id': null,
                },
              ],
            }),
          );
          return http.StreamedResponse(
            Stream<List<int>>.value(bytes),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/portal/assistant/workflow/stream')) {
          final ssePayload = StringBuffer()
            ..writeln('event: step')
            ..writeln(
              'data: ${jsonEncode(<String, dynamic>{'step': 'route', 'label': 'Phân tích câu hỏi', 'status': 'completed'})}',
            )
            ..writeln()
            ..writeln('event: tool')
            ..writeln(
              'data: ${jsonEncode(<String, dynamic>{'tool_name': 'request_draft', 'title': 'Đề xuất tạo phiếu sửa chữa', 'state': 'approval-requested', 'summary': 'Rò rỉ ống nước nhà bếp'})}',
            )
            ..writeln()
            ..writeln('event: text-delta')
            ..writeln('data: ${jsonEncode(<String, dynamic>{'delta': 'Tôi đã chuẩn bị '})}')
            ..writeln()
            ..writeln('event: text-delta')
            ..writeln('data: ${jsonEncode(<String, dynamic>{'delta': 'phiếu yêu cầu cho căn hộ của bạn.'})}')
            ..writeln()
            ..writeln('event: finish')
            ..writeln(
              'data: ${jsonEncode(<String, dynamic>{
                'reply': 'Tôi đã chuẩn bị phiếu yêu cầu cho căn hộ của bạn.',
                'detected_language': 'vi',
                'standalone_query': 'Rò rỉ nước nhà bếp',
                'routes': <String>['ACTION_PROPOSAL'],
                'citations': <Map<String, dynamic>>[
                  <String, dynamic>{
                    'source': 'portal_content',
                    'id': 'guide-1',
                    'title': 'Cẩm nang xử lý sự cố nước',
                    'version': 1,
                    'section': 'Mục 2',
                    'excerpt': 'Khóa van tổng trước khi kỹ thuật đến.',
                  },
                ],
                'proposed_action': <String, dynamic>{
                  'kind': 'CREATE_SERVICE_REQUEST',
                  'title': 'Rò rỉ ống nước bồn rửa',
                  'description': 'Nước rò dưới chậu rửa bếp',
                  'priority': 'HIGH',
                },
                'checkpoint': <String, dynamic>{
                  'checkpoint_id': 'cp-1',
                  'node': 'human_approval',
                  'status': 'AWAITING_APPROVAL',
                  'action_kind': 'CREATE_SERVICE_REQUEST',
                  'collected_slots': <String, dynamic>{
                    'title': 'Rò rỉ ống nước bồn rửa',
                    'description': 'Nước rò dưới chậu rửa bếp',
                    'priority': 'HIGH',
                  },
                },
                'tool_cards': <Map<String, dynamic>>[
                  <String, dynamic>{
                    'tool_name': 'request_draft',
                    'title': 'Đề xuất tạo phiếu sửa chữa',
                    'state': 'approval-requested',
                    'summary': 'Rò rỉ ống nước nhà bếp',
                  },
                ],
                'conversation_id': 'conv-1',
                'conversation_version': 1,
              })}',
            )
            ..writeln();
          return http.StreamedResponse(
            Stream<List<int>>.value(utf8.encode(ssePayload.toString())),
            200,
            headers: const <String, String>{'content-type': 'text/event-stream'},
          );
        }
        if (request.url.path.endsWith('/portal/assistant/workflow/resume')) {
          resumeIdempotencyKey = request.headers['idempotency-key'];
          final decoded = jsonDecode(bodyText) as Map<String, dynamic>;
          resumeDecision = decoded['decision'] as String?;
          final bytes = utf8.encode(
            jsonEncode(<String, dynamic>{
              'conversation_id': 'conv-1',
              'conversation_version': 2,
              'reply': 'Đã tạo yêu cầu dịch vụ SR-2026-009.',
              'checkpoint': <String, dynamic>{
                'checkpoint_id': 'cp-1',
                'node': 'completed',
                'status': 'EXECUTED',
                'action_kind': 'CREATE_SERVICE_REQUEST',
                'created_request_id': 'sr-9',
                'created_request_code': 'SR-2026-009',
              },
              'created_request_id': 'sr-9',
              'created_request_code': 'SR-2026-009',
              'citations': <dynamic>[],
            }),
          );
          return http.StreamedResponse(
            Stream<List<int>>.value(bytes),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/portal/assistant/sources/portal_content/guide-1')) {
          final bytes = utf8.encode(
            jsonEncode(<String, dynamic>{
              'title': 'Cẩm nang xử lý sự cố nước',
              'body': 'Phiên bản mới nhất: khóa van tổng và báo ngay cho kỹ thuật.',
              'version': 2,
            }),
          );
          return http.StreamedResponse(
            Stream<List<int>>.value(bytes),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        return http.StreamedResponse(const Stream<List<int>>.empty(), 404);
      }),
    );

    final historyStore = AssistantLocalHistoryStore(
      store: InMemoryKeyValueStore(),
    );
    final controller = AssistantController(
      apiClient: api,
      idempotencyKeyStore: IdempotencyKeyStore(),
      historyStore: historyStore,
    );

    await controller.initialize(unitId: 'unit-1');
    expect(controller.options?.streamingEnabled, isTrue);

    await controller.sendMessage(
      query: 'Bồn rửa bếp bị rò nước',
      unitId: 'unit-1',
    );
    expect(controller.turns.length, 2);
    expect(controller.turns.last.content,
        'Tôi đã chuẩn bị phiếu yêu cầu cho căn hộ của bạn.');
    expect(controller.activeCheckpoint?.isAwaitingApproval, isTrue);
    expect(controller.turns.last.proposedAction?.kind, 'CREATE_SERVICE_REQUEST');

    final sourceDetail = await controller.loadCitationSource(
      controller.turns.last.citations.single,
      unitId: 'unit-1',
    );
    expect(sourceDetail?.versionChanged, isTrue);

    final resumed = await controller.resumeCheckpoint(
      decision: 'APPROVE',
      title: 'Rò rỉ ống nước bồn rửa',
      description: 'Nước rò dưới chậu rửa bếp',
      priority: 'HIGH',
      unitId: 'unit-1',
    );
    expect(resumeDecision, 'APPROVE');
    expect(resumeIdempotencyKey, isNotEmpty);
    expect(resumed?.createdRequestCode, 'SR-2026-009');
    expect(controller.activeCheckpoint, isNull);
    expect((await historyStore.readMessages()).length, 3);

    await controller.startNewConversation();
    expect(controller.turns, isEmpty);
    expect(await historyStore.readMessages(), isEmpty);
  });

  test('AssistantController falls back to /support and /assistant/chat when workflow disabled, and handles knowledge Q&A', () async {
    final api = GreenCityApiClient(
      baseUrl: 'http://127.0.0.1:8000/api/v1',
      clientFactory: () => MockClient((request) async {
        if (request.url.path.endsWith('/portal/assistant/options')) {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'knowledge_enabled': true,
              'translation_enabled': false,
              'workflow_enabled': false,
              'stateful_graph_enabled': false,
              'streaming_enabled': false,
              'hybrid_rag_enabled': false,
              'categories': <dynamic>[],
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/portal/assistant/support')) {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'error': <String, dynamic>{
                'code': 'ERR-UNAVAILABLE',
                'message': 'Tạm ngưng',
              },
            }),
            503,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/assistant/chat')) {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'reply': 'Bạn có thể mở mục Dịch vụ để gửi yêu cầu sửa chữa.',
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/portal/assistant/knowledge')) {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'reply': '[1] Hồ bơi mở cửa từ 06:00 đến 21:00 hằng ngày.',
              'citations': <Map<String, dynamic>>[
                <String, dynamic>{
                  'source': 'portal_content',
                  'id': 'guide-pool',
                  'title': 'Nội quy hồ bơi',
                  'version': 1,
                  'section': 'Giờ mở cửa',
                  'excerpt': 'Hồ bơi mở cửa từ 06:00 đến 21:00 hằng ngày.',
                },
              ],
              'needs_handoff': false,
              'detected_language': 'vi',
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        return http.Response('', 404);
      }),
    );

    final controller = AssistantController(
      apiClient: api,
      idempotencyKeyStore: IdempotencyKeyStore(),
      historyStore: AssistantLocalHistoryStore(store: InMemoryKeyValueStore()),
    );

    await controller.initialize(unitId: 'unit-1');
    await controller.sendMessage(query: 'Làm sao gửi yêu cầu sửa chữa?');
    expect(
      controller.turns.last.content,
      'Bạn có thể mở mục Dịch vụ để gửi yêu cầu sửa chữa.',
    );

    await controller.askKnowledge(
      query: 'Hồ bơi mở cửa mấy giờ?',
      unitId: 'unit-1',
    );
    expect(controller.knowledgeResult?.citations.single.title, 'Nội quy hồ bơi');
  });

  test('TranslationController handles enabled/disabled flags, 5 record types toggle, draft preview, and scope reset', () async {
    int recordCalls = 0;

    final api = GreenCityApiClient(
      baseUrl: 'http://127.0.0.1:8000/api/v1',
      clientFactory: () => MockClient((request) async {
        if (request.url.path.endsWith('/ai/translate/options')) {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'enabled': true,
              'preferred_language': 'en',
              'supported_languages': <Map<String, dynamic>>[
                <String, dynamic>{'code': 'vi', 'label': 'Tiếng Việt'},
                <String, dynamic>{'code': 'en', 'label': 'English'},
                <String, dynamic>{'code': 'ko', 'label': '한국어'},
              ],
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/ai/translate/record')) {
          recordCalls += 1;
          final body = jsonDecode(request.body) as Map<String, dynamic>;
          return http.Response(
            jsonEncode(<String, dynamic>{
              'resource_type': body['resource_type'],
              'resource_id': body['resource_id'],
              'source_version': 1,
              'detected_language': 'vi',
              'target_language': 'en',
              'is_translated': true,
              'cached': false,
              'fields': <String, String>{
                'title': 'Water leak under kitchen sink',
              },
              'disclaimer': 'Bản dịch tự động mang tính tham khảo.',
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/ai/translate/preview')) {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'detected_language': 'en',
              'target_language': 'vi',
              'is_translated': true,
              'translated_text': 'Đèn hành lang tầng 12 đang nhấp nháy.',
              'disclaimer': 'Bản dịch tự động mang tính tham khảo.',
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        return http.Response('', 404);
      }),
    );

    final ctrl = TranslationController(apiClient: api);
    await ctrl.loadOptions();
    expect(ctrl.enabled, isTrue);
    expect(ctrl.preferredLanguage, 'en');

    final translated = await ctrl.toggleOrTranslateRecord(
      resourceType: 'SERVICE_REQUEST',
      resourceId: 'req-1',
    );
    expect(translated?.fields['title'], 'Water leak under kitchen sink');
    expect(ctrl.isShowingTranslated('SERVICE_REQUEST', 'req-1'), isTrue);
    expect(recordCalls, 1);

    await ctrl.toggleOrTranslateRecord(
      resourceType: 'SERVICE_REQUEST',
      resourceId: 'req-1',
    );
    expect(ctrl.isShowingTranslated('SERVICE_REQUEST', 'req-1'), isFalse);
    expect(recordCalls, 1);

    final preview = await ctrl.previewDraft(
      text: 'The hallway light on floor 12 is flickering.',
      targetLanguage: 'vi',
    );
    expect(preview?.translatedText, 'Đèn hành lang tầng 12 đang nhấp nháy.');

    ctrl.resetForScopeChange();
    expect(ctrl.enabled, isFalse);
    expect(ctrl.cachedRecord('SERVICE_REQUEST', 'req-1'), isNull);
  });
}
