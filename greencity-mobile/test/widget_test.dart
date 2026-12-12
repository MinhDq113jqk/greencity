import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:greencity_mobile/app/app.dart';
import 'package:greencity_mobile/app/app_config.dart';
import 'package:greencity_mobile/core/auth/session_controller.dart';
import 'package:greencity_mobile/core/network/api_client.dart';
import 'package:greencity_mobile/core/network/api_error.dart';
import 'package:greencity_mobile/core/security/device_platform.dart';
import 'package:greencity_mobile/core/security/private_memory_image.dart';
import 'package:greencity_mobile/features/support_call/voice_media_engine.dart';
import 'package:greencity_mobile/features/finance/finance_screen.dart';
import 'package:greencity_mobile/core/widgets/status_widgets.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

final Uint8List _coverPngBytes = base64Decode(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=',
);

void main() {
  late PrivateImageMemoryVault imageVault;
  late int ackPostCount;
  Future<void> login(
    WidgetTester tester, {
    Future<http.Response?> Function(http.Request)? mock,
    VoiceMediaEngine? voice,
  }) async {
    ackPostCount = 0;
    bool coverRequestedWithBearer = false;
    final now = DateTime.now().toUtc();
    imageVault = PrivateImageMemoryVault();

    final api = GreenCityApiClient(
      baseUrl: 'http://127.0.0.1:8000/api/v1',
      clientFactory: () => MockClient((request) async {
        final response = await mock?.call(request);
        if (response != null) return response;
        if (request.url.path.endsWith('/auth/login')) {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'access_token': 'tok-widget',
              'token_type': 'Bearer',
              'user': <String, dynamic>{
                'account_id': 'acc-1',
                'tenant_id': 'tenant-1',
                'username': 'resident_demo',
                'full_name': 'Trần Thảo Vy',
                'roles': <String>['resident'],
                'active_site_id': 'site-1',
                'allowed_sites': <Map<String, dynamic>>[
                  <String, dynamic>{'id': 'site-1', 'code': 'GC-1', 'name': 'GreenCity Park'},
                ],
                'resident_person_id': 'person-1',
                'resident_unit_ids': <String>['unit-1'],
                'must_change_password': false,
              },
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/auth/logout')) {
          return http.Response('', 204);
        }
        if (request.url.path.endsWith('/portal/profile')) {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'person': <String, dynamic>{
                'full_name': 'Trần Thảo Vy',
                'phone_masked': '091***22',
                'email_masked': 'v***@example.com',
              },
              'units': <Map<String, dynamic>>[
                <String, dynamic>{
                  'unit_id': 'unit-1',
                  'unit_number': 'A1205',
                  'building_id': 'b-1',
                  'building_code': 'A1',
                  'building_name': 'Tòa A1',
                  'relationship_type': 'owner',
                  'residency_type': 'PERMANENT',
                  'is_fee_payer': true,
                  'permissions': <String>['profile', 'requests', 'finance', 'documents'],
                },
              ],
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/portal/account-profile')) {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'id': 'acc-1',
              'username': 'resident_demo',
              'full_name': 'Trần Thảo Vy',
              'email': 'vy@example.com',
              'profile_version': 1,
              'preferred_language': 'vi',
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/portal/control/preferences')) {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'items': <Map<String, dynamic>>[
                <String, dynamic>{
                  'id': 'pref-1',
                  'category': 'COMMUNITY',
                  'channel': 'IN_APP',
                  'enabled': true,
                  'version': 1,
                },
              ],
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/ai/translate/options')) {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'enabled': false,
              'preferred_language': 'vi',
              'supported_languages': <Map<String, dynamic>>[
                <String, dynamic>{'code': 'vi', 'label': 'Tiếng Việt'},
                <String, dynamic>{'code': 'en', 'label': 'English'},
              ],
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/portal/content')) {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'items': <Map<String, dynamic>>[
                <String, dynamic>{
                  'id': 'alert-1',
                  'kind': 'MAINTENANCE',
                  'status': 'PUBLISHED',
                  'title': 'Bảo trì điện dự phòng tòa A1',
                  'body': 'Kiểm tra máy phát điện trong 30 phút.',
                  'publish_at': now.toIso8601String(),
                  'starts_at': now.subtract(const Duration(minutes: 10)).toIso8601String(),
                  'ends_at': now.add(const Duration(hours: 1)).toIso8601String(),
                  'version': 1,
                },
                <String, dynamic>{
                  'id': 'news-1',
                  'kind': 'NOTICE',
                  'status': 'PUBLISHED',
                  'title': 'Ngày hội xanh cuối tuần',
                  'body': 'Hoạt động trồng cây tại công viên trung tâm.',
                  'publish_at': now.toIso8601String(),
                  'image_mime_type': 'image/png',
                  'image_alt': 'Ảnh bìa ngày hội xanh',
                  'version': 1,
                },
              ],
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/portal/content/news-1/image')) {
          coverRequestedWithBearer = request.headers['authorization'] == 'Bearer tok-widget';
          return http.Response.bytes(
            _coverPngBytes,
            200,
            headers: const <String, String>{
              'content-type': 'image/png',
              'cache-control': 'private, no-store',
            },
          );
        }
        if (request.url.path.endsWith('/portal/payment-reminders')) {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'items': <Map<String, dynamic>>[
                <String, dynamic>{'unit_id': 'unit-1', 'outstanding_vnd': 550000},
              ],
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/portal/operations/resident-records')) {
          return http.Response(
            jsonEncode(<String, dynamic>{'items': <dynamic>[]}),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/support-chat/resident/unit-1')) {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'voice_enabled': true,
              'staff_on_duty_count': 1,
              'has_staff_on_duty': true,
              'unread_total': 0,
              'chats': <Map<String, dynamic>>[
                <String, dynamic>{
                  'id': 'chat-1',
                  'unit_id': 'unit-1',
                  'status': 'assigned',
                  'assigned_staff_name': 'Nhân viên kiểm thử',
                },
              ],
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/conversations/chat-1/messages')) {
          return http.Response('{"items":[]}', 200);
        }
        if (request.url.path.endsWith('/resident/service-requests')) {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'items': <dynamic>[],
              'page': 1,
              'page_size': 20,
              'total': 0,
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/resident/notifications')) {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'items': <Map<String, dynamic>>[
                <String, dynamic>{
                  'id': 'notif-ack',
                  'template_code': 'PCCC_NOTICE',
                  'template_snapshot': <String, dynamic>{
                    'title': 'Thông báo diễn tập PCCC',
                    'body': 'Vui lòng xác nhận đã nhận hướng dẫn thoát hiểm.',
                    'requires_ack': true,
                    'service_request_id': 'req-outside-scope',
                    'unit_id': 'unit-other',
                  },
                  'delivery_status': 'DELIVERED',
                  'correlation_id': 'corr-ack-1',
                  'created_at': now.toIso8601String(),
                },
              ],
              'page': 1,
              'page_size': 20,
              'total': 1,
              'unread_count': 1,
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/portal/control/notifications/notif-ack/ack')) {
          ackPostCount += 1;
          return http.Response(
            jsonEncode(<String, dynamic>{
              'id': 'notif-ack',
              'acknowledged_at': now.toIso8601String(),
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        return http.Response('', 404);
      }),
    );

    await tester.pumpWidget(
      GreenCityResidentApp(
        config: AppConfig.forEnvironment(AppEnvironment.dev),
        apiClient: api,
        secureStore: InMemoryKeyValueStore(),
        preferencesStore: InMemoryKeyValueStore(),
        platformBridge: NoopDevicePlatformBridge(),
        cacheCleaner: NoopPrivateCacheCleaner(),
        imageVault: imageVault,
        callAudioBridge: NoopCallAudioBridge(),
        voiceMediaEngine: voice,
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Đăng nhập'), findsOneWidget);
    await tester.enterText(find.byType(TextFormField).at(0), 'resident_demo');
    await tester.enterText(find.byType(TextFormField).at(1), 'StrongPass123456!');
    await tester.tap(find.text('Đăng nhập'));
    await tester.pumpAndSettle();

    expect(find.text('Trang chủ'), findsOneWidget);
    expect(find.text('Bảo trì điện dự phòng tòa A1'), findsOneWidget);
    expect(find.text('Ngày hội xanh cuối tuần'), findsOneWidget);
    expect(coverRequestedWithBearer, isTrue);
    expect(imageVault.length, 1);
  }

  Future<void> tap(WidgetTester tester, String text) async {
    final target = find.text(text).first;
    await tester.ensureVisible(target);
    await tester.pumpAndSettle();
    await tester.tap(target);
    await tester.pumpAndSettle();
  }

  http.Response json(Object body, [int status = 200]) => http.Response(
    jsonEncode(body),
    status,
    headers: {'content-type': 'application/json; charset=utf-8'},
  );

  const record = {
    'id': 'sr-1',
    'unit_id': 'unit-1',
    'code': 'SR-21',
    'title': 'Sửa bóng đèn',
    'status': 'NEW',
  };
  http.Response? detail(http.Request request) {
    final path = request.url.path;
    if (path.endsWith('/service-requests/sr-1')) return json(record);
    if (path.contains('/sr-1/')) return json({'items': []});
    return null;
  }

  testWidgets(
    'home opens finance and a scoped notification opens its request before returning to inbox',
    (tester) async {
      await login(
        tester,
        mock: (request) async {
          if (request.url.path.endsWith('/resident/notifications')) {
            return json({
              'total': 1,
              'items': [
                {
                  'id': 'notification-1',
                  'template_snapshot': {
                    'title': 'Yêu cầu bổ sung',
                    'service_request_id': 'sr-1',
                    'unit_id': 'unit-1',
                  },
                },
              ],
            });
          }
          return detail(request);
        },
      );
      await tap(tester, 'Nhắc công nợ đến hạn');
      expect(find.byType(FinanceScreen), findsOneWidget);
      await tester.pageBack();
      await tester.pumpAndSettle();
      await tap(tester, 'Yêu cầu bổ sung');
      await tap(tester, 'Mở hồ sơ liên kết');
      expect(find.text('SR-21'), findsOneWidget);
      await tester.pageBack();
      await tester.pumpAndSettle();
      expect(find.text('Hộp thư thông báo'), findsOneWidget);
      expect(find.byType(BottomSheet), findsNothing);
    },
  );

  testWidgets('chat refresh enables calls on assignment and closing requires confirmation', (
    tester,
  ) async {
    bool assigned = false;
    int closed = 0;
    await tester.binding.setSurfaceSize(const Size(390, 844));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await login(
      tester,
      voice: const _VoiceProbe(),
      mock: (request) async {
        final path = request.url.path;
        if (path.endsWith('/support-chat/resident/unit-1')) {
          return json({
            'voice_enabled': true,
            'has_staff_on_duty': true,
            'staff_on_duty_count': 1,
            'chats': [
              {'id': 'chat-1', 'unit_id': 'unit-1', 'status': assigned ? 'assigned' : 'queued'},
            ],
          });
        }
        if (path.endsWith('/chat-1/call')) return json({'available': assigned, 'call': null});
        if (path.endsWith('/chat-1/messages')) {
          return json({
            'items': List.generate(
              24,
              (i) => {'sequence': i + 1, 'body': 'Phản hồi $i', 'sender': 'staff'},
            ),
            'last_sequence': 24,
          });
        }
        if (path.endsWith('/chat-1/read')) return json({});
        if (path.endsWith('/chat-1/close')) {
          closed++;
          return json({});
        }
        return null;
      },
    );
    await tap(tester, 'Hỗ trợ');
    await tap(tester, 'Nhắn với nhân viên');
    bool enabled() =>
        tester.widget<IconButton>(find.widgetWithIcon(IconButton, Icons.call_outlined)).onPressed !=
        null;
    expect(enabled(), isFalse);
    expect(find.text('Phản hồi 23').hitTestable(), findsOneWidget);
    for (final expected in [true, false, true]) {
      assigned = expected;
      unawaited(tester.state<RefreshIndicatorState>(find.byType(RefreshIndicator).last).show());
      await tester.pumpAndSettle();
      expect(enabled(), expected);
    }
    await tester.tap(find.byType(PopupMenuButton<String>));
    await tester.pumpAndSettle();
    await tap(tester, 'Kết thúc hội thoại');
    await tap(tester, 'Tiếp tục trò chuyện');
    expect(closed, 0);
    expect(enabled(), isTrue);
  });

  testWidgets('request search, draft, duplicate tap, inline retry and successful close', (
    tester,
  ) async {
    int posts = 0;
    String? query;
    final keys = <String?>{};
    await tester.binding.setSurfaceSize(const Size(390, 844));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await login(
      tester,
      mock: (request) async {
        final path = request.url.path;
        if (path.endsWith('/resident/service-request-options')) {
          return json({
            'categories': [
              {'id': 'cat-1', 'name': 'Điện', 'code': 'LIGHT'},
            ],
          });
        }
        if (path.endsWith('/resident/service-requests')) {
          if (request.method == 'POST') {
            posts++;
            keys.add(request.headers['idempotency-key']);
            await Future<void>.delayed(const Duration(milliseconds: 900));
            if (posts == 1) {
              return json({
                'error': {'message': 'Thử gửi lại', 'code': 'ERR-TEST'},
              }, 503);
            }
            return json(record, 201);
          }
          query = request.url.queryParameters['q'];
          return json({
            'items': query == 'SR-21' ? [record] : [],
            'total': query == 'SR-21' ? 1 : 21,
          });
        }
        return detail(request);
      },
    );
    await tap(tester, 'Dịch vụ');
    await tap(tester, 'Yêu cầu và lịch hẹn');
    await tester.enterText(find.byType(TextField).first, 'SR-21');
    await tester.pump(const Duration(milliseconds: 350));
    await tester.pumpAndSettle();
    expect(query, 'SR-21');
    expect(find.text('Sửa bóng đèn'), findsOneWidget);
    await tap(tester, 'Tạo yêu cầu mới');
    await tester.enterText(find.byType(TextFormField).at(0), 'Sửa bóng đèn');
    await tester.enterText(find.byType(TextFormField).at(1), 'Đèn ở sảnh không sáng.');
    await tester.binding.handlePopRoute();
    await tester.pumpAndSettle();
    expect(tester.takeException(), isNull);
    await tap(tester, 'Tạo yêu cầu mới');
    expect(find.text('Đèn ở sảnh không sáng.'), findsOneWidget);
    final submit = find.text('Gửi yêu cầu');
    await tester.ensureVisible(submit);
    await tester.pumpAndSettle();
    final point = tester.getCenter(submit);
    await tester.tapAt(point);
    await tester.pump(const Duration(milliseconds: 150));
    await tester.tapAt(point);
    await tester.pump(const Duration(seconds: 1));
    await tester.pumpAndSettle();
    expect(posts, 1);
    expect(
      find.descendant(
        of: find.byType(BottomSheet),
        matching: find.byType(ErrorBannerWithCorrelation),
      ),
      findsOneWidget,
    );
    await tap(tester, 'Gửi yêu cầu');
    await tester.pump(const Duration(seconds: 1));
    await tester.pumpAndSettle();
    expect(posts, 2);
    expect(keys.single, isNotEmpty);
    expect(find.byType(BottomSheet), findsNothing);
    expect(find.text('SR-21'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets(
    'renders login flow, Home news with private cover, Inbox ack flow, and clears RAM vault on logout',
    (tester) async {
      await login(tester);

      await tester.tap(find.text('Thông báo'));
      await tester.pumpAndSettle();

      expect(find.text('Hộp thư thông báo'), findsOneWidget);
      expect(find.text('Cần xác nhận bắt buộc'), findsOneWidget);

      await tester.tap(find.text('Thông báo diễn tập PCCC'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Mở hồ sơ liên kết'));
      await tester.pumpAndSettle();
      expect(
        find.text(
          'Đối tượng liên kết không còn khả dụng hoặc nằm ngoài phạm vi căn hộ hiện tại. Bạn có thể quay về hộp thư an toàn.',
        ),
        findsOneWidget,
      );
      await tester.tap(find.text('Quay về hộp thư'));
      await tester.pumpAndSettle();

      await tester.tap(find.text('Xác nhận thông báo'));
      await tester.pumpAndSettle();
      expect(ackPostCount, 1);

      await tester.tap(find.text('Tài khoản'));
      await tester.pumpAndSettle();
      expect(find.text('Trần Thảo Vy'), findsOneWidget);
      expect(find.text('English'), findsOneWidget);

      await tester.ensureVisible(find.text('English'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('English'));
      await tester.pumpAndSettle();
      expect(find.text('Account'), findsOneWidget);

      await tester.scrollUntilVisible(
        find.text('Sign out this device'),
        300,
        scrollable: find.byType(Scrollable).last,
      );
      await tester.pumpAndSettle();
      await tester.tap(find.text('Sign out this device'));
      await tester.pumpAndSettle();

      expect(imageVault.length, 0);
      expect(find.text('Sign in'), findsOneWidget);

      await tester.enterText(find.byType(TextFormField).at(0), 'resident_demo');
      await tester.enterText(find.byType(TextFormField).at(1), 'StrongPass123456!');
      await tester.tap(find.text('Sign in'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Support'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Chat with staff'));
      await tester.pumpAndSettle();
      expect(
        find.text('Voice calls are unavailable in this version. You can still message staff.'),
        findsOneWidget,
      );
      expect(find.byIcon(Icons.call_outlined), findsNothing);
      expect(find.byType(TextField), findsOneWidget);
      await tester.pageBack();
      await tester.pumpAndSettle();
      await tester.tap(find.text('GreenAssistant'));
      await tester.pumpAndSettle();
      expect(find.widgetWithText(AppBar, 'GreenAssistant'), findsOneWidget);

      final session = tester.element(find.byType(AppBar)).read<SessionController>();
      await session.handleUnauthorized(const ApiError(status: 401, message: 'Expired'));
      await tester.pumpAndSettle();
      expect(find.text('Sign in'), findsOneWidget);
      expect(find.widgetWithText(AppBar, 'GreenAssistant'), findsNothing);
    },
  );
}

class _VoiceProbe extends UnlinkedWebRtcMediaEngine {
  const _VoiceProbe();

  @override
  bool get isAvailable => true;
}
