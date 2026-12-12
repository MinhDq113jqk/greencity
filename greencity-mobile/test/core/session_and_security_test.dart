import 'dart:convert';

import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:greencity_mobile/core/auth/session_controller.dart';
import 'package:greencity_mobile/core/network/api_client.dart';
import 'package:greencity_mobile/core/network/api_error.dart';
import 'package:greencity_mobile/core/network/idempotency_key_store.dart';
import 'package:greencity_mobile/core/security/device_platform.dart';
import 'package:greencity_mobile/core/storage/local_stores.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

Map<String, dynamic> _residentLoginPayload({
  bool mustChangePassword = false,
  List<String> roles = const <String>['resident'],
  String? residentPersonId = 'person-1',
  String activeSiteId = 'site-1',
}) {
  return <String, dynamic>{
    'access_token': 'token-$activeSiteId',
    'token_type': 'Bearer',
    'user': <String, dynamic>{
      'account_id': 'acc-1',
      'tenant_id': 'tenant-1',
      'username': 'resident_demo',
      'full_name': 'Nguyễn Minh An',
      'roles': roles,
      'active_site_id': activeSiteId,
      'allowed_sites': <Map<String, dynamic>>[
        <String, dynamic>{'id': 'site-1', 'code': 'GC-WEST', 'name': 'GreenCity Tây'},
        <String, dynamic>{'id': 'site-2', 'code': 'GC-EAST', 'name': 'GreenCity Đông'},
      ],
      'resident_person_id': residentPersonId,
      'resident_unit_ids': <String>['unit-1', 'unit-2'],
      'must_change_password': mustChangePassword,
    },
  };
}

Map<String, dynamic> _profilePayload() {
  return <String, dynamic>{
    'person': <String, dynamic>{
      'full_name': 'Nguyễn Minh An',
      'phone_masked': '090***89',
      'email_masked': 'a***@example.com',
    },
    'units': <Map<String, dynamic>>[
      <String, dynamic>{
        'unit_id': 'unit-1',
        'unit_number': 'A101',
        'building_id': 'b-1',
        'building_code': 'A1',
        'building_name': 'Tòa A1',
        'relationship_type': 'owner',
        'residency_type': 'PERMANENT',
        'is_fee_payer': true,
        'permissions': <String>['profile', 'requests', 'finance', 'payment', 'documents'],
      },
      <String, dynamic>{
        'unit_id': 'unit-2',
        'unit_number': 'B204',
        'building_id': 'b-2',
        'building_code': 'B2',
        'building_name': 'Tòa B2',
        'relationship_type': 'tenant',
        'residency_type': 'TEMPORARY',
        'is_fee_payer': false,
        'permissions': <String>['profile', 'requests'],
      },
    ],
  };
}

void main() {
  group('SessionController', () {
    test('blocks merchant accounts, revokes token, and clears storage', () async {
      var logoutCalled = false;
      final secureStore = InMemoryKeyValueStore();
      final platform = NoopDevicePlatformBridge();
      final assistantHistory = AssistantLocalHistoryStore(store: InMemoryKeyValueStore());
      final paymentRecovery = ScopedPaymentRecoveryStore(store: InMemoryKeyValueStore());
      final api = GreenCityApiClient(
        baseUrl: 'http://127.0.0.1:8000/api/v1',
        clientFactory: () => MockClient((request) async {
          if (request.url.path.endsWith('/auth/login')) {
            return http.Response(
              jsonEncode(_residentLoginPayload(
                roles: const <String>['merchant'],
                residentPersonId: null,
              )),
              200,
              headers: const <String, String>{'content-type': 'application/json'},
            );
          }
          if (request.url.path.endsWith('/auth/logout')) {
            logoutCalled = true;
            return http.Response('', 204);
          }
          return http.Response('', 404);
        }),
      );
      final controller = SessionController(
        apiClient: api,
        secureStore: secureStore,
        platformBridge: platform,
        cacheCleaner: NoopPrivateCacheCleaner(),
        assistantHistoryStore: assistantHistory,
        paymentRecoveryStore: paymentRecovery,
        idempotencyKeyStore: IdempotencyKeyStore(),
      );

      final loggedIn = await controller.login(username: 'merchant_1', password: 'Password123456!');
      expect(loggedIn, isFalse);
      expect(logoutCalled, isTrue);
      expect(controller.status, SessionStatus.blockedNonResident);
      expect(controller.blockedPortalHint, contains('đơn vị kinh doanh'));
      expect(api.accessToken, isNull);
    });

    test('forces password change when must_change_password is true and enables FLAG_SECURE', () async {
      final secureStore = InMemoryKeyValueStore();
      final platform = NoopDevicePlatformBridge();
      final api = GreenCityApiClient(
        baseUrl: 'http://127.0.0.1:8000/api/v1',
        clientFactory: () => MockClient((request) async {
          if (request.url.path.endsWith('/auth/login')) {
            return http.Response(
              jsonEncode(_residentLoginPayload(mustChangePassword: true)),
              200,
              headers: const <String, String>{'content-type': 'application/json'},
            );
          }
          if (request.url.path.endsWith('/auth/change-password')) {
            return http.Response('', 204);
          }
          return http.Response('', 404);
        }),
      );
      final controller = SessionController(
        apiClient: api,
        secureStore: secureStore,
        platformBridge: platform,
        cacheCleaner: NoopPrivateCacheCleaner(),
        assistantHistoryStore: AssistantLocalHistoryStore(store: InMemoryKeyValueStore()),
        paymentRecoveryStore: ScopedPaymentRecoveryStore(store: InMemoryKeyValueStore()),
        idempotencyKeyStore: IdempotencyKeyStore(),
      );

      final loggedIn = await controller.login(username: 'resident_1', password: 'TempPassword123!');
      expect(loggedIn, isTrue);
      expect(controller.status, SessionStatus.mustChangePassword);
      expect(platform.secureScreenEnabled, isTrue);

      final shortRejected = await controller.changePassword(
        currentPassword: 'TempPassword123!',
        newPassword: 'short',
      );
      expect(shortRejected, isFalse);
      expect(controller.lastError?.code, 'ERR-PASSWORD-LENGTH');

      final changed = await controller.changePassword(
        currentPassword: 'TempPassword123!',
        newPassword: 'NewStrongPassword123!',
      );
      expect(changed, isTrue);
      expect(controller.status, SessionStatus.unauthenticated);
      expect(platform.secureScreenEnabled, isFalse);
    });

    test('switches site, rotates scope, and wipes assistant history on 401', () async {
      final secureStore = InMemoryKeyValueStore();
      final assistantHistory = AssistantLocalHistoryStore(store: InMemoryKeyValueStore());
      await assistantHistory.saveMessages(<Map<String, dynamic>>[
        <String, dynamic>{'role': 'user', 'text': 'Nội dung riêng tư'},
      ]);
      final paymentRecovery = ScopedPaymentRecoveryStore(store: InMemoryKeyValueStore());
      final api = GreenCityApiClient(
        baseUrl: 'http://127.0.0.1:8000/api/v1',
        clientFactory: () => MockClient((request) async {
          if (request.url.path.endsWith('/auth/login')) {
            return http.Response(
              jsonEncode(_residentLoginPayload()),
              200,
              headers: const <String, String>{'content-type': 'application/json'},
            );
          }
          if (request.url.path.endsWith('/auth/switch-site')) {
            return http.Response(
              jsonEncode(_residentLoginPayload(activeSiteId: 'site-2')),
              200,
              headers: const <String, String>{'content-type': 'application/json'},
            );
          }
          if (request.url.path.endsWith('/portal/profile')) {
            return http.Response(
              jsonEncode(_profilePayload()),
              200,
              headers: const <String, String>{'content-type': 'application/json'},
            );
          }
          return http.Response('', 404);
        }),
      );
      final controller = SessionController(
        apiClient: api,
        secureStore: secureStore,
        platformBridge: NoopDevicePlatformBridge(),
        cacheCleaner: NoopPrivateCacheCleaner(),
        assistantHistoryStore: assistantHistory,
        paymentRecoveryStore: paymentRecovery,
        idempotencyKeyStore: IdempotencyKeyStore(),
      );

      await controller.login(username: 'resident_demo', password: 'Password123456!');
      expect(controller.status, SessionStatus.authenticated);
      expect(controller.activeUnit?.unitId, 'unit-1');

      final initialRevision = controller.scopeRevision;
      final switched = await controller.switchSite('site-2');
      expect(switched, isTrue);
      expect(controller.scopeRevision, greaterThan(initialRevision));
      expect(controller.user?.activeSiteId, 'site-2');
      expect(api.accessToken, 'token-site-2');

      await controller.handleUnauthorized(
        const ApiError(status: 401, code: 'ERR-UNAUTHORIZED', message: 'Hết phiên'),
      );
      expect(controller.status, SessionStatus.unauthenticated);
      expect(await assistantHistory.readMessages(), isEmpty);
    });
  });

  group('ScopedPaymentRecoveryStore and DisplayPreferencesController', () {
    test('resolves exact intent for matching scope and wipes on account switch', () async {
      final store = ScopedPaymentRecoveryStore(store: InMemoryKeyValueStore());
      await store.save(
        const PendingPaymentRecovery(
          accountId: 'acc-1',
          siteId: 'site-1',
          unitId: 'unit-2',
          paymentIntentId: 'intent-B',
          createdAtIso: '2026-12-11T02:00:00Z',
        ),
      );

      final matched = await store.resolveForScope(
        accountId: 'acc-1',
        siteId: 'site-1',
        allowedUnitIds: const <String>{'unit-1', 'unit-2'},
      );
      expect(matched?.paymentIntentId, 'intent-B');

      final mismatched = await store.resolveForScope(
        accountId: 'acc-other',
        siteId: 'site-1',
        allowedUnitIds: const <String>{'unit-2'},
      );
      expect(mismatched, isNull);

      final afterWipe = await store.resolveForScope(
        accountId: 'acc-1',
        siteId: 'site-1',
        allowedUnitIds: const <String>{'unit-2'},
      );
      expect(afterWipe, isNull);
    });

    test('persists language and resolves scheduled theme correctly', () async {
      final backing = InMemoryKeyValueStore();
      final prefs = DisplayPreferencesController(store: backing);
      await prefs.update(
        language: 'en',
        themePreference: AppThemePreference.scheduled,
        lightFrom: '06:30',
        darkFrom: '18:30',
      );

      final reloaded = DisplayPreferencesController(store: backing);
      await reloaded.load();
      expect(reloaded.language, 'en');
      expect(reloaded.resolveThemeMode(DateTime(2026, 12, 11, 10, 0)), ThemeMode.light);
      expect(reloaded.resolveThemeMode(DateTime(2026, 12, 11, 21, 0)), ThemeMode.dark);
    });
  });
}
