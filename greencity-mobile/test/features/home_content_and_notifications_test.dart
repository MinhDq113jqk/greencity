import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:greencity_mobile/core/network/api_client.dart';
import 'package:greencity_mobile/core/network/idempotency_key_store.dart';
import 'package:greencity_mobile/core/realtime/realtime_hub.dart';
import 'package:greencity_mobile/core/security/device_platform.dart';
import 'package:greencity_mobile/core/security/private_memory_image.dart';
import 'package:greencity_mobile/features/home_content/home_content_controller.dart';
import 'package:greencity_mobile/features/notifications/notifications_controller.dart';
import 'package:greencity_mobile/features/support_chat/support_chat_controller.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

final Uint8List _validPngBytes = base64Decode(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=',
);

void main() {
  test('Published photos are reloaded on each opening and discarded on a scope change', () async {
    var reads = 0;
    final api = GreenCityApiClient(
      baseUrl: 'http://127.0.0.1:8000/api/v1',
      clientFactory: () => MockClient((request) async {
        if (request.url.path.endsWith('/resident-records')) {
          return http.Response(jsonEncode({'items': [
            {'id': 'case-1', 'kind': 'VIOLATION', 'status': 'APPROVED'},
            {'id': 'visit-1', 'kind': 'VISITOR', 'status': 'APPROVED'},
          ]}), 200, headers: {'content-type': 'application/json'});
        }
        expect(request.url.path, '/api/v1/portal/operations/records/case-1/evidence');
        reads++;
        return http.Response(jsonEncode({'items': [
          if (reads == 1) {'id': 'photo-1'},
          {'id': '../other'},
        ]}), 200, headers: {'content-type': 'application/json'});
      }),
    );
    final controller = HomeContentController(apiClient: api, idempotencyKeyStore: IdempotencyKeyStore());
    addTearDown(api.dispose);
    addTearDown(controller.dispose);
    await controller.loadResidentRecords(unitId: 'unit-1');
    final record = controller.residentRecords.first;
    expect(await controller.violationPhotoPaths(controller.residentRecords.last), isEmpty);
    expect(await controller.violationPhotoPaths(record), ['/portal/operations/records/case-1/evidence/photo-1/content']);
    expect(await controller.violationPhotoPaths(record), isEmpty);
    controller.resetForScopeChange();
    expect(await controller.violationPhotoPaths(record), isEmpty);
    expect(reads, 2);
  });

  test('sorts ongoing alerts ahead of upcoming alerts and excludes expired or closed items', () async {
    final now = DateTime.now().toUtc();
    final api = GreenCityApiClient(
      baseUrl: 'http://127.0.0.1:8000/api/v1',
      clientFactory: () => MockClient((request) async {
        if (request.url.path.endsWith('/portal/content')) {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'items': <Map<String, dynamic>>[
                <String, dynamic>{
                  'id': 'alert-upcoming',
                  'kind': 'MAINTENANCE',
                  'status': 'PUBLISHED',
                  'title': 'Bảo trì thang máy ngày mai',
                  'body': 'Bảo trì định kỳ',
                  'publish_at': now.toIso8601String(),
                  'starts_at': now.add(const Duration(hours: 6)).toIso8601String(),
                  'ends_at': now.add(const Duration(hours: 10)).toIso8601String(),
                  'version': 1,
                },
                <String, dynamic>{
                  'id': 'alert-ongoing',
                  'kind': 'OUTAGE',
                  'status': 'PUBLISHED',
                  'title': 'Tạm ngắt nước tòa A1',
                  'body': 'Đang khắc phục sự cố đường ống',
                  'publish_at': now.subtract(const Duration(hours: 2)).toIso8601String(),
                  'starts_at': now.subtract(const Duration(hours: 1)).toIso8601String(),
                  'ends_at': now.add(const Duration(hours: 2)).toIso8601String(),
                  'version': 1,
                },
                <String, dynamic>{
                  'id': 'alert-expired',
                  'kind': 'OUTAGE',
                  'status': 'PUBLISHED',
                  'title': 'Sự cố đã kết thúc',
                  'body': 'Đã xong',
                  'publish_at': now.subtract(const Duration(days: 2)).toIso8601String(),
                  'ends_at': now.subtract(const Duration(hours: 1)).toIso8601String(),
                  'version': 1,
                },
                <String, dynamic>{
                  'id': 'news-active',
                  'kind': 'NOTICE',
                  'status': 'PUBLISHED',
                  'title': 'Bản tin tuần mới',
                  'body': 'Thông tin sinh hoạt',
                  'publish_at': now.toIso8601String(),
                  'image_mime_type': 'image/png',
                  'version': 1,
                },
                <String, dynamic>{
                  'id': 'news-withdrawn',
                  'kind': 'NOTICE',
                  'status': 'WITHDRAWN',
                  'title': 'Bản tin đã thu hồi',
                  'body': 'Không hiển thị trên luồng hiệu lực',
                  'publish_at': now.toIso8601String(),
                  'version': 1,
                },
                <String, dynamic>{
                  'id': 'survey-closed',
                  'kind': 'SURVEY',
                  'status': 'CLOSED',
                  'title': 'Khảo sát đã đóng',
                  'body': 'Kết thúc tiếp nhận',
                  'publish_at': now.toIso8601String(),
                  'version': 1,
                },
              ],
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/portal/payment-reminders')) {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'items': <Map<String, dynamic>>[
                <String, dynamic>{'unit_id': 'unit-1', 'outstanding_vnd': 1250000},
              ],
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        return http.Response(
          jsonEncode(<String, dynamic>{'items': <dynamic>[]}),
          200,
          headers: const <String, String>{'content-type': 'application/json'},
        );
      }),
    )..setAccessToken('tok-resident');

    final controller = HomeContentController(
      apiClient: api,
      idempotencyKeyStore: IdempotencyKeyStore(),
    );

    await controller.loadOverview(unitId: 'unit-1', canReadDocuments: true);

    final alerts = controller.activeAlerts(now);
    final news = controller.activeNews(now);
    expect(alerts.map((e) => e.id).toList(), <String>['alert-ongoing', 'alert-upcoming']);
    expect(news.map((e) => e.id).toList(), <String>['news-active']);
    expect(news.single.hasCoverImage, isTrue);
    expect(controller.allContent.length, 6);
    expect(controller.outstandingForUnit('unit-1'), 1250000);
  });

  testWidgets('PrivateMemoryImage fetches cover with Bearer token into RAM and clears cleanly', (
    tester,
  ) async {
    int fetchCount = 0;
    String? receivedAuth;
    String? receivedUnitQuery;
    final api = GreenCityApiClient(
      baseUrl: 'http://127.0.0.1:8000/api/v1',
      clientFactory: () => MockClient((request) async {
        fetchCount += 1;
        receivedAuth = request.headers['authorization'];
        receivedUnitQuery = request.url.queryParameters['unit_id'];
        return http.Response.bytes(
          _validPngBytes,
          200,
          headers: const <String, String>{
            'content-type': 'image/png',
            'cache-control': 'private, no-store',
          },
        );
      }),
    )..setAccessToken('tok-cover-secret');

    final vault = PrivateImageMemoryVault(maxEntries: 8);

    await tester.pumpWidget(
      MultiProvider(
        providers: <InheritedProvider<dynamic>>[
          Provider<GreenCityApiClient>.value(value: api),
          Provider<PrivateImageMemoryVault>.value(value: vault),
        ],
        child: const MaterialApp(
          home: Scaffold(
            body: PrivateMemoryImage(
              apiPath: '/portal/content/news-1/image',
              scopeKey: 'acc-1:0:unit-1',
              queryParameters: <String, String?>{'unit_id': 'unit-1'},
              width: 120,
              height: 80,
            ),
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(fetchCount, 1);
    expect(receivedAuth, 'Bearer tok-cover-secret');
    expect(receivedUnitQuery, 'unit-1');
    expect(find.byType(Image), findsOneWidget);
    expect(vault.length, 1);

    vault.clear();
    expect(vault.length, 0);
  });

  test('submits community response with Idempotency-Key and reloads records on 409 conflict', () async {
    String? responseIdempotencyKey;
    Map<String, dynamic>? responsePayload;
    int recordsLoadCount = 0;
    int recordActionCalls = 0;

    final api = GreenCityApiClient(
      baseUrl: 'http://127.0.0.1:8000/api/v1',
      clientFactory: () => MockClient((request) async {
        if (request.url.path.endsWith('/portal/content/doc-2/chain')) {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'items': <Map<String, dynamic>>[
                <String, dynamic>{
                  'id': 'doc-1',
                  'kind': 'GUIDE',
                  'status': 'CLOSED',
                  'title': 'Nội quy cư dân',
                  'body': 'Bản cũ',
                  'publish_at': '2026-01-01T08:00:00Z',
                  'version': 1,
                },
                <String, dynamic>{
                  'id': 'doc-2',
                  'kind': 'GUIDE',
                  'status': 'PUBLISHED',
                  'title': 'Nội quy cư dân',
                  'body': 'Bản cập nhật',
                  'publish_at': '2026-06-01T08:00:00Z',
                  'version': 2,
                  'previous_id': 'doc-1',
                },
              ],
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/portal/control/content/survey-1/responses') &&
            request.method == 'POST') {
          responseIdempotencyKey = request.headers['idempotency-key'];
          responsePayload = jsonDecode(request.body) as Map<String, dynamic>;
          return http.Response(
            jsonEncode(<String, dynamic>{'id': 'resp-1', 'answer': 'Đồng ý', 'quantity': 1}),
            201,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/portal/operations/resident-records')) {
          recordsLoadCount += 1;
          return http.Response(
            jsonEncode(<String, dynamic>{
              'items': <Map<String, dynamic>>[
                <String, dynamic>{
                  'id': 'rec-1',
                  'kind': 'VIOLATION',
                  'status': 'APPROVED',
                  'title': 'Biên bản nhắc nhở tiếng ồn',
                  'version': recordsLoadCount,
                  'data': <String, dynamic>{},
                },
              ],
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/portal/operations/resident-records/rec-1/actions')) {
          recordActionCalls += 1;
          if (recordActionCalls == 1) {
            return http.Response(
              jsonEncode(<String, dynamic>{
                'code': 'ERR-CONFLICT',
                'message': 'Hồ sơ đã được cập nhật bởi phiên khác.',
                'correlation_id': 'corr-409',
              }),
              409,
              headers: const <String, String>{'content-type': 'application/json'},
            );
          }
          return http.Response(
            jsonEncode(<String, dynamic>{'id': 'rec-1', 'status': 'EXPLAINED'}),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        return http.Response('', 404);
      }),
    )..setAccessToken('tok-resident');

    final controller = HomeContentController(
      apiClient: api,
      idempotencyKeyStore: IdempotencyKeyStore(),
    );

    final chain = await controller.fetchVersionChain(contentId: 'doc-2', unitId: 'unit-1');
    expect(chain.length, 2);
    expect(chain.last.version, 2);

    final responded = await controller.submitCommunityResponse(
      contentId: 'survey-1',
      unitId: 'unit-1',
      answer: 'Đồng ý',
      surveyComment: 'Rất phù hợp khung giờ cuối tuần',
    );
    expect(responded, isTrue);
    expect(responseIdempotencyKey, isNotNull);
    expect(responsePayload?['survey_comment'], 'Rất phù hợp khung giờ cuối tuần');

    await controller.loadResidentRecords(unitId: 'unit-1');
    expect(controller.residentRecords.single.version, 1);

    final conflictOk = await controller.submitResidentRecordAction(
      recordId: 'rec-1',
      unitId: 'unit-1',
      action: 'EXPLAIN',
      expectedVersion: 1,
      reason: 'Đã khắc phục ngay trong buổi tối',
    );
    expect(conflictOk, isFalse);
    expect(controller.actionError?.isConflict, isTrue);
    expect(controller.residentRecords.single.version, 2);

    final retryOk = await controller.submitResidentRecordAction(
      recordId: 'rec-1',
      unitId: 'unit-1',
      action: 'EXPLAIN',
      expectedVersion: 2,
      reason: 'Đã khắc phục ngay trong buổi tối',
    );
    expect(retryOk, isTrue);
  });

  test('NotificationsController separates readAt from acknowledgedAt and prioritizes mandatory ack', () async {
    int ackCalls = 0;
    int readCalls = 0;
    final api = GreenCityApiClient(
      baseUrl: 'http://127.0.0.1:8000/api/v1',
      clientFactory: () => MockClient((request) async {
        if (request.url.path.endsWith('/resident/notifications')) {
          final page = request.url.queryParameters['page'] ?? '1';
          if (page == '1') {
            return http.Response(
              jsonEncode(<String, dynamic>{
                'items': <Map<String, dynamic>>[
                  <String, dynamic>{
                    'id': 'notif-regular',
                    'template_code': 'GENERAL',
                    'template_snapshot': <String, dynamic>{
                      'title': 'Thông báo định kỳ',
                      'body': 'Lịch vệ sinh hành lang sáng thứ 7',
                    },
                    'delivery_status': 'DELIVERED',
                    'correlation_id': 'corr-1',
                    'created_at': '2026-06-01T08:00:00Z',
                  },
                  <String, dynamic>{
                    'id': 'notif-ack',
                    'template_code': 'POLICY_ACK',
                    'template_snapshot': <String, dynamic>{
                      'title': 'Quy định PCCC mới',
                      'body': 'Đề nghị cư dân đọc và xác nhận tuân thủ.',
                      'requires_ack': true,
                    },
                    'delivery_status': 'DELIVERED',
                    'correlation_id': 'corr-2',
                    'created_at': '2026-06-01T09:00:00Z',
                  },
                ],
                'page': 1,
                'page_size': 20,
                'total': 3,
                'unread_count': 3,
              }),
              200,
              headers: const <String, String>{'content-type': 'application/json'},
            );
          }
          return http.Response(
            jsonEncode(<String, dynamic>{
              'items': <Map<String, dynamic>>[
                <String, dynamic>{
                  'id': 'notif-page-2',
                  'template_code': 'GENERAL',
                  'template_snapshot': <String, dynamic>{
                    'title': 'Thông báo trang 2',
                    'body': 'Nội dung trang 2',
                  },
                  'delivery_status': 'DELIVERED',
                  'correlation_id': 'corr-3',
                  'created_at': '2026-06-01T07:00:00Z',
                },
              ],
              'page': 2,
              'page_size': 20,
              'total': 3,
              'unread_count': 3,
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/resident/notifications/notif-regular/read')) {
          readCalls += 1;
          return http.Response(
            jsonEncode(<String, dynamic>{
              'id': 'notif-regular',
              'template_code': 'GENERAL',
              'template_snapshot': <String, dynamic>{
                'title': 'Thông báo định kỳ',
                'body': 'Lịch vệ sinh hành lang sáng thứ 7',
              },
              'delivery_status': 'DELIVERED',
              'correlation_id': 'corr-1',
              'created_at': '2026-06-01T08:00:00Z',
              'read_at': '2026-06-01T10:00:00Z',
              'acknowledged_at': null,
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/portal/control/notifications/notif-ack/ack')) {
          ackCalls += 1;
          return http.Response(
            jsonEncode(<String, dynamic>{
              'id': 'notif-ack',
              'acknowledged_at': '2026-06-01T10:05:00Z',
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        return http.Response('', 404);
      }),
    )..setAccessToken('tok-resident');

    final realtime = RealtimeHub(apiClient: api, onResyncRequired: () async {});
    final controller = NotificationsController(apiClient: api, realtimeHub: realtime);

    await controller.setIncludeRead(true);
    await controller.loadForUnit('unit-1');

    expect(controller.items.length, 2);
    expect(controller.hasMore, isTrue);
    expect(controller.previewItems().first.id, 'notif-ack');

    await controller.loadMore();
    expect(controller.items.length, 3);
    expect(controller.hasMore, isFalse);

    final marked = await controller.markRead('notif-regular');
    expect(readCalls, 1);
    expect(marked?.isUnread, isFalse);
    expect(marked?.isAcknowledged, isFalse);
    expect(controller.unreadCount, 2);

    final acked = await controller.acknowledge('notif-ack');
    expect(acked, isTrue);
    expect(ackCalls, 1);
    final updatedAck = controller.items.firstWhere((item) => item.id == 'notif-ack');
    expect(updatedAck.isUnread, isFalse);
    expect(updatedAck.isAcknowledged, isTrue);
    expect(controller.unreadCount, 1);

    controller.dispose();
    realtime.dispose();
  });

  test('NotificationsController posts system alert only for newly arriving unread items after initial load', () async {
    var refreshStep = 0;
    final api = GreenCityApiClient(
      baseUrl: 'http://127.0.0.1:8000/api/v1',
      clientFactory: () => MockClient((request) async {
        refreshStep += 1;
        final items = <Map<String, dynamic>>[
          if (refreshStep >= 2)
            <String, dynamic>{
              'id': 'notif-new',
              'template_code': 'ALERT',
              'template_snapshot': <String, dynamic>{
                'title': 'Cảnh báo lịch bảo trì mới',
                'body': 'Tòa A tạm dừng thang máy số 2 lúc 14:00.',
              },
              'delivery_status': 'DELIVERED',
              'correlation_id': 'corr-new',
              'created_at': '2026-06-01T11:00:00Z',
              'read_at': null,
              'acknowledged_at': null,
            },
          <String, dynamic>{
            'id': 'notif-old',
            'template_code': 'GENERAL',
            'template_snapshot': <String, dynamic>{
              'title': 'Thông báo cũ',
              'body': 'Đã có sẵn khi mở ứng dụng.',
            },
            'delivery_status': 'DELIVERED',
            'correlation_id': 'corr-old',
            'created_at': '2026-06-01T08:00:00Z',
            'read_at': null,
            'acknowledged_at': null,
          },
        ];
        return http.Response(
          jsonEncode(<String, dynamic>{
            'items': items,
            'total': items.length,
            'unread_count': items.length,
          }),
          200,
          headers: const <String, String>{'content-type': 'application/json'},
        );
      }),
    )..setAccessToken('tok-resident');

    final realtime = RealtimeHub(apiClient: api, onResyncRequired: () async {});
    final bridge = NoopDevicePlatformBridge();
    final controller = NotificationsController(
      apiClient: api,
      realtimeHub: realtime,
      platformBridge: bridge,
    );

    await controller.loadForUnit('unit-1');
    expect(bridge.postedNotifications, isEmpty);

    await controller.refresh();
    expect(bridge.postedNotifications.length, 1);
    expect(bridge.postedNotifications.first.title, 'Cảnh báo lịch bảo trì mới');
    expect(bridge.postedNotifications.first.tag, 'resident-notice:notif-new');

    await controller.refresh();
    expect(bridge.postedNotifications.length, 1);

    controller.dispose();
    realtime.dispose();
  });

  test('SupportChatController alerts on new message when app is paused even if chat screen remained open', () async {
    var unread = 0;
    var readCalls = 0;
    final api = GreenCityApiClient(
      baseUrl: 'http://127.0.0.1:8000/api/v1',
      clientFactory: () => MockClient((request) async {
        if (request.url.path.endsWith('/read')) {
          readCalls += 1;
          unread = 0;
          return http.Response(
            jsonEncode(<String, dynamic>{'unread_count': 0, 'read_sequence': 2}),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        return http.Response(
          jsonEncode(<String, dynamic>{
            'voice_enabled': true,
            'staff_on_duty_count': 1,
            'has_staff_on_duty': true,
            'unread_total': unread,
            'chats': <Map<String, dynamic>>[
              <String, dynamic>{
                'id': 'chat-bg',
                'unit_id': 'unit-1',
                'unit_number': '1205',
                'status': 'assigned',
                'unread_count': unread,
                'last_sequence': unread > 0 ? 2 : 1,
                'read_sequence': 1,
                'last_message_preview': unread > 0 ? 'Kỹ thuật viên đang lên tầng 12' : 'Xin chào',
                'incoming_call': false,
                'active_call': false,
              },
            ],
          }),
          200,
          headers: const <String, String>{'content-type': 'application/json'},
        );
      }),
    )..setAccessToken('tok-resident');

    final realtime = RealtimeHub(apiClient: api, onResyncRequired: () async {});
    final bridge = NoopDevicePlatformBridge();
    final chat = SupportChatController(
      apiClient: api,
      realtimeHub: realtime,
      platformBridge: bridge,
    );

    chat.setScreenVisible(true);
    await chat.loadInbox('unit-1');
    expect(bridge.postedNotifications, isEmpty);

    chat.setAppInForeground(false);
    unread = 1;
    await chat.loadInbox('unit-1');
    expect(bridge.postedNotifications.length, 1);
    expect(bridge.postedNotifications.first.title, 'Tin nhắn mới từ Chăm sóc khách hàng');
    expect(bridge.postedNotifications.first.body, 'Kỹ thuật viên đang lên tầng 12');
    expect(readCalls, 0);

    chat.setAppInForeground(true);
    await Future<void>.delayed(Duration.zero);
    expect(readCalls, 1);

    chat.dispose();
    realtime.dispose();
  });
}
