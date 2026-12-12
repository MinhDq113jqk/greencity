import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:greencity_mobile/app/app.dart';
import 'package:greencity_mobile/app/app_config.dart';
import 'package:greencity_mobile/core/i18n/app_strings.dart';
import 'package:greencity_mobile/core/network/api_client.dart';
import 'package:greencity_mobile/core/network/api_error.dart';
import 'package:greencity_mobile/core/security/device_platform.dart';
import 'package:greencity_mobile/core/security/private_memory_image.dart';
import 'package:greencity_mobile/core/widgets/status_widgets.dart';
import 'package:greencity_mobile/features/support_call/voice_media_engine.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

class _TrackingPlatformBridge extends NoopDevicePlatformBridge {
  final List<bool> secureScreenStates = <bool>[];

  @override
  Future<void> setSecureScreen(bool enabled) async {
    secureScreenStates.add(enabled);
  }
}

void main() {
  testWidgets('renders Login, 5-tab Shell, Finance (with FLAG_SECURE), and GreenAssistant cleanly at 200% text scale without overflow', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(1080, 2340);
    tester.view.devicePixelRatio = 3.0;
    tester.platformDispatcher.textScaleFactorTestValue = 2.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);

    final platformBridge = _TrackingPlatformBridge();
    final now = DateTime.now().toUtc();

    final api = GreenCityApiClient(
      baseUrl: 'http://127.0.0.1:8000/api/v1',
      clientFactory: () => MockClient((request) async {
        final path = request.url.path;
        if (path.endsWith('/auth/login')) {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'access_token': 'tok-a11y',
              'token_type': 'Bearer',
              'user': <String, dynamic>{
                'account_id': 'acc-a11y',
                'tenant_id': 'tenant-1',
                'username': 'resident_a11y',
                'full_name': 'Nguyễn Minh An',
                'roles': <String>['resident'],
                'active_site_id': 'site-1',
                'allowed_sites': <Map<String, dynamic>>[
                  <String, dynamic>{
                    'id': 'site-1',
                    'code': 'GC-1',
                    'name': 'GreenCity Park',
                  },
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
        if (path.endsWith('/portal/profile')) {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'person': <String, dynamic>{
                'full_name': 'Nguyễn Minh An',
                'phone_masked': '098***11',
                'email_masked': 'a***@example.com',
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
                  'permissions': <String>[
                    'profile',
                    'requests',
                    'finance',
                    'payment',
                    'documents',
                    'parking',
                    'booking',
                  ],
                },
              ],
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (path.endsWith('/portal/account-profile')) {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'id': 'acc-a11y',
              'username': 'resident_a11y',
              'full_name': 'Nguyễn Minh An',
              'email': 'an@example.com',
              'profile_version': 1,
              'preferred_language': 'vi',
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (path.endsWith('/portal/control/preferences') ||
            path.endsWith('/portal/content') ||
            path.endsWith('/portal/payment-reminders') ||
            path.endsWith('/portal/operations/resident-records') ||
            path.endsWith('/portal/invoices') ||
            path.endsWith('/portal/fee-sources') ||
            path.endsWith('/portal/adjustments') ||
            path.endsWith('/portal/payable-invoices') ||
            path.endsWith('/portal/resources') ||
            path.endsWith('/portal/enrollments') ||
            path.endsWith('/portal/deposits')) {
          return http.Response(
            jsonEncode(<String, dynamic>{'items': <dynamic>[]}),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (path.endsWith('/resident/billing/summary')) {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'as_of': now.toIso8601String(),
              'total_ar_balance_vnd': 1450000,
              'items': <dynamic>[],
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (path.endsWith('/resident/billing/payments')) {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'as_of': now.toIso8601String(),
              'items': <dynamic>[],
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (path.endsWith('/portal/finance/ar')) {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'as_of': '2026-12-11',
              'aging': <String, int>{'CURRENT': 1450000},
              'cases': <dynamic>[],
              'ledger_balance_vnd': 1450000,
              'total_outstanding_vnd': 1450000,
              'total_disputed_vnd': 0,
              'open_credits_vnd': 0,
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (path.endsWith('/portal/payment-intents')) {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'items': <dynamic>[],
              'configured': false,
              'vietqr_configured': false,
              'timo_demo_configured': false,
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (path.endsWith('/portal/assistant/options')) {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'knowledge_enabled': false,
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
        if (path.endsWith('/ai/translate/options')) {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'enabled': false,
              'preferred_language': 'vi',
              'supported_languages': <dynamic>[],
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (path.endsWith('/support-chat/resident/unit-1')) {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'voice_enabled': false,
              'staff_on_duty_count': 0,
              'has_staff_on_duty': false,
              'unread_total': 0,
              'chats': <dynamic>[],
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (path.endsWith('/resident/service-requests') ||
            path.endsWith('/resident/notifications')) {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'items': <dynamic>[],
              'page': 1,
              'page_size': 20,
              'total': 0,
              'unread_count': 0,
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
        platformBridge: platformBridge,
        cacheCleaner: NoopPrivateCacheCleaner(),
        imageVault: PrivateImageMemoryVault(),
        callAudioBridge: NoopCallAudioBridge(),
      ),
    );
    await tester.pumpAndSettle();

    expect(
      MediaQuery.textScalerOf(tester.element(find.byType(TextFormField).first))
          .scale(16),
      32,
    );
    await tester.tap(find.text('Đăng nhập'));
    await tester.pumpAndSettle();
    expect(find.text('Vui lòng nhập tên đăng nhập.'), findsOneWidget);
    expect(find.text('Vui lòng nhập mật khẩu.'), findsOneWidget);
    await tester.tap(find.byTooltip('Hiện mật khẩu'));
    await tester.pumpAndSettle();
    expect(find.byTooltip('Ẩn mật khẩu'), findsOneWidget);
    final password = find.byType(EditableText).last;
    expect(tester.widget<EditableText>(password).obscureText, isFalse);
    await tester.tap(find.byTooltip('Ẩn mật khẩu'));
    await tester.pumpAndSettle();
    expect(tester.widget<EditableText>(password).obscureText, isTrue);

    await tester.enterText(find.byType(TextFormField).at(0), 'resident_a11y');
    await tester.enterText(find.byType(TextFormField).at(1), 'StrongPass123456!');
    await tester.ensureVisible(find.text('Đăng nhập'));
    await tester.tap(find.text('Đăng nhập'));
    await tester.pumpAndSettle();

    expect(tester.takeException(), isNull);

    await tester.tap(find.byIcon(Icons.grid_view_outlined));
    await tester.pumpAndSettle();
    expect(tester.takeException(), isNull);

    await tester.drag(find.byType(ListView).first, const Offset(0, -300));
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.text('Tài chính và công nợ'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Tài chính và công nợ'));
    await tester.pumpAndSettle();
    expect(tester.takeException(), isNull);

    await tester.ensureVisible(find.text('Thanh toán'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Thanh toán'));
    await tester.pumpAndSettle();
    expect(platformBridge.secureScreenStates, contains(true));
    expect(tester.takeException(), isNull);

    await tester.pageBack();
    await tester.pumpAndSettle();
    expect(platformBridge.secureScreenStates.last, isFalse);

    await tester.tap(
      find.descendant(
        of: find.byType(NavigationBar),
        matching: find.byIcon(Icons.support_agent_outlined),
      ),
    );
    await tester.pumpAndSettle();
    await tester.drag(find.byType(ListView).first, const Offset(0, -250));
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.text('GreenAssistant'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('GreenAssistant'));
    await tester.pumpAndSettle();
    expect(tester.takeException(), isNull);

    await tester.pageBack();
    await tester.pumpAndSettle();

    await tester.tap(find.byIcon(Icons.person_outline));
    await tester.pumpAndSettle();
    expect(tester.takeException(), isNull);
  });

  testWidgets('ErrorBannerWithCorrelation renders 429 retry wait, correlation ID, and 48dp accessible retry button', (
    tester,
  ) async {
    bool retried = false;
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: ErrorBannerWithCorrelation(
            error: const ApiError(
              status: 429,
              code: 'ERR-LOGIN-THROTTLED',
              message: 'Thao tác quá nhanh.',
              correlationId: 'corr-429-test',
              retryAfterSeconds: 45,
            ),
            strings: const AppStrings('vi'),
            onRetry: () => retried = true,
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Thao tác quá nhanh.'), findsOneWidget);
    expect(find.text('Mã đối chiếu: corr-429-test'), findsOneWidget);
    expect(find.text('Đợi 45 giây'), findsOneWidget);

    final retryBox = tester.getSize(find.widgetWithText(TextButton, 'Thử lại'));
    expect(retryBox.width, greaterThanOrEqualTo(48));
    expect(retryBox.height, greaterThanOrEqualTo(48));

    await tester.tap(find.text('Thử lại'));
    expect(retried, isTrue);
  });

  testWidgets('nested SecureScreenScope keeps FLAG_SECURE active until outer scope disposes', (
    tester,
  ) async {
    final bridge = _TrackingPlatformBridge();

    Widget buildTree({required bool outer, required bool inner}) {
      return Provider<DevicePlatformBridge>.value(
        value: bridge,
        child: MaterialApp(
          home: outer
              ? SecureScreenScope(
                  child: inner
                      ? const SecureScreenScope(child: Text('Inner'))
                      : const Text('Outer'),
                )
              : const Text('Plain'),
        ),
      );
    }

    await tester.pumpWidget(buildTree(outer: true, inner: false));
    expect(bridge.secureScreenStates, <bool>[true]);

    await tester.pumpWidget(buildTree(outer: true, inner: true));
    expect(bridge.secureScreenStates, <bool>[true]);

    await tester.pumpWidget(buildTree(outer: true, inner: false));
    expect(bridge.secureScreenStates, <bool>[true]);

    await tester.pumpWidget(buildTree(outer: false, inner: false));
    expect(bridge.secureScreenStates, <bool>[true, false]);
  });
}
