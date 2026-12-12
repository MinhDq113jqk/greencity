import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:greencity_mobile/core/network/api_client.dart';
import 'package:greencity_mobile/core/network/idempotency_key_store.dart';
import 'package:greencity_mobile/core/security/device_platform.dart';
import 'package:greencity_mobile/core/storage/local_stores.dart';
import 'package:greencity_mobile/features/account_preferences/notification_preferences_controller.dart';
import 'package:greencity_mobile/features/commercial/commercial_controller.dart';
import 'package:greencity_mobile/features/vehicles_bookings/vehicles_bookings_controller.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';

void main() {
  test('VehiclesBookingsController handles vehicle lifecycle, lost card, closures, availability, bookings, and 409 reload', () async {
    int vehicleVersion = 1;
    String vehicleStatus = 'OFFERED';
    String cardStatus = 'ACTIVE';
    String bookingStatus = 'HELD';
    int bookingVersion = 1;
    int bookingActionAttempts = 0;
    final recordedIdempotencyKeys = <String>[];

    final api = GreenCityApiClient(
      baseUrl: 'http://127.0.0.1:8000/api/v1',
      clientFactory: () => MockClient((request) async {
        final key = request.headers['idempotency-key'];
        if (key != null) {
          recordedIdempotencyKeys.add(key);
        }
        if (request.url.path.endsWith('/portal/resources') &&
            request.url.queryParameters['kind'] == 'PARKING') {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'items': <Map<String, dynamic>>[
                <String, dynamic>{
                  'id': 'lot-1',
                  'code': 'PK-B1',
                  'name': 'Hầm B1 Tòa A1',
                  'kind': 'PARKING',
                  'capacity': 120,
                  'deposit_vnd': 0,
                  'fee_vnd': 1200000,
                },
              ],
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/portal/resources') &&
            request.url.queryParameters['kind'] == 'FACILITY') {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'items': <Map<String, dynamic>>[
                <String, dynamic>{
                  'id': 'fac-1',
                  'code': 'BBQ-01',
                  'name': 'Vườn nướng BBQ',
                  'kind': 'FACILITY',
                  'capacity': 2,
                  'deposit_vnd': 500000,
                  'fee_vnd': 200000,
                },
              ],
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/portal/vehicles') &&
            request.method == 'GET') {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'items': <Map<String, dynamic>>[
                <String, dynamic>{
                  'id': 'veh-1',
                  'unit_id': 'unit-1',
                  'resource_id': 'lot-1',
                  'plate': '30A-99999',
                  'vehicle_type': 'CAR',
                  'status': vehicleStatus,
                  'version': vehicleVersion,
                },
              ],
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/portal/vehicles') &&
            request.method == 'POST') {
          final body = jsonDecode(request.body) as Map<String, dynamic>;
          return http.Response(
            jsonEncode(<String, dynamic>{
              'id': 'veh-2',
              'unit_id': body['unit_id'],
              'resource_id': body['resource_id'],
              'plate': body['plate'],
              'vehicle_type': body['vehicle_type'],
              'status': 'WAITLIST',
              'version': 1,
            }),
            201,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/portal/vehicles/veh-1/actions')) {
          final body = jsonDecode(request.body) as Map<String, dynamic>;
          final action = body['action'] as String;
          if (action == 'CONFIRM') {
            vehicleStatus = 'ACTIVE';
          } else if (action == 'PAUSE') {
            vehicleStatus = 'PAUSED';
          } else if (action == 'RESUME') {
            vehicleStatus = 'ACTIVE';
          }
          vehicleVersion += 1;
          return http.Response(
            jsonEncode(<String, dynamic>{
              'id': 'veh-1',
              'status': vehicleStatus,
              'version': vehicleVersion,
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/portal/credentials') &&
            request.method == 'GET') {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'items': <Map<String, dynamic>>[
                <String, dynamic>{
                  'id': 'cred-1',
                  'unit_id': 'unit-1',
                  'credential_type': 'ACCESS_CARD',
                  'code': 'CARD-001',
                  'status': cardStatus,
                  'version': 1,
                },
              ],
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/portal/credentials/cred-1/actions')) {
          cardStatus = 'LOST';
          return http.Response(
            jsonEncode(<String, dynamic>{
              'id': 'cred-1',
              'status': cardStatus,
              'version': 2,
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/portal/resources/fac-1/closures')) {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'items': <Map<String, dynamic>>[
                <String, dynamic>{
                  'id': 'cls-1',
                  'starts_at': '2026-12-12T01:00:00Z',
                  'ends_at': '2026-12-12T04:00:00Z',
                  'reason': 'Vệ sinh định kỳ',
                },
              ],
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/portal/resources/fac-1/availability')) {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'capacity': 2,
              'blocked': false,
              'available': 1,
              'resource_version': 1,
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/portal/bookings') &&
            request.method == 'GET') {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'items': <Map<String, dynamic>>[
                <String, dynamic>{
                  'id': 'bk-1',
                  'unit_id': 'unit-1',
                  'resource_id': 'fac-1',
                  'starts_at': '2026-12-13T10:00:00Z',
                  'ends_at': '2026-12-13T12:00:00Z',
                  'quantity': 1,
                  'status': bookingStatus,
                  'deposit_vnd': 500000,
                  'version': bookingVersion,
                },
              ],
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/portal/bookings') &&
            request.method == 'POST') {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'id': 'bk-1',
              'unit_id': 'unit-1',
              'resource_id': 'fac-1',
              'starts_at': '2026-12-13T10:00:00Z',
              'ends_at': '2026-12-13T12:00:00Z',
              'quantity': 1,
              'status': 'HELD',
              'deposit_vnd': 500000,
              'version': 1,
            }),
            201,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/portal/bookings/bk-1/actions')) {
          bookingActionAttempts += 1;
          if (bookingActionAttempts == 1) {
            bookingVersion = 2;
            return http.Response(
              jsonEncode(<String, dynamic>{
                'error': <String, dynamic>{
                  'code': 'ERR-VERSION-CONFLICT',
                  'message': 'Phiên bản đã thay đổi.',
                  'correlation_id': 'corr-409-bk',
                },
              }),
              409,
              headers: const <String, String>{'content-type': 'application/json'},
            );
          }
          bookingStatus = 'CONFIRMED';
          bookingVersion = 3;
          return http.Response(
            jsonEncode(<String, dynamic>{
              'id': 'bk-1',
              'status': bookingStatus,
              'version': bookingVersion,
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        return http.Response('', 404);
      }),
    );

    final controller = VehiclesBookingsController(
      apiClient: api,
      idempotencyKeyStore: IdempotencyKeyStore(),
    );

    await controller.loadParkingData('unit-1');
    expect(controller.parkingLots.length, 1);
    expect(controller.vehicles.single.status, 'OFFERED');

    final createdVeh = await controller.registerVehicle(
      unitId: 'unit-1',
      resourceId: 'lot-1',
      plate: '30h 12345',
      vehicleType: 'MOTORBIKE',
    );
    expect(createdVeh?.plate, '30H12345');

    expect(
      await controller.submitVehicleAction(
        vehicleId: 'veh-1',
        unitId: 'unit-1',
        action: 'CONFIRM',
        expectedVersion: 1,
        reason: 'Xác nhận suất đỗ',
      ),
      isTrue,
    );
    expect(controller.vehicles.single.status, 'ACTIVE');

    expect(
      await controller.submitVehicleAction(
        vehicleId: 'veh-1',
        unitId: 'unit-1',
        action: 'PAUSE',
        expectedVersion: 2,
        reason: 'Đi công tác dài ngày',
      ),
      isTrue,
    );
    expect(controller.vehicles.single.status, 'PAUSED');

    expect(
      await controller.reportLostCredential(
        credentialId: 'cred-1',
        unitId: 'unit-1',
        expectedVersion: 1,
        reason: 'Làm rơi thẻ ngoài sảnh',
      ),
      isTrue,
    );
    expect(controller.credentials.single.status, 'LOST');

    await controller.loadBookingData('unit-1');
    await controller.loadClosures(resourceId: 'fac-1', unitId: 'unit-1');
    expect(controller.closures.single.reason, 'Vệ sinh định kỳ');

    final avail = await controller.checkAvailability(
      resourceId: 'fac-1',
      unitId: 'unit-1',
      startsAt: DateTime.utc(2026, 12, 13, 10),
      endsAt: DateTime.utc(2026, 12, 13, 12),
    );
    expect(avail?.blocked, isFalse);
    expect(avail?.available, 1);

    final firstTry = await controller.submitBookingAction(
      bookingId: 'bk-1',
      unitId: 'unit-1',
      action: 'CONFIRM',
      expectedVersion: 1,
      reason: 'Xác nhận đặt cọc',
    );
    expect(firstTry, isFalse);
    expect(controller.lastError?.isConflict, isTrue);
    expect(controller.bookings.single.version, 2);

    final secondTry = await controller.submitBookingAction(
      bookingId: 'bk-1',
      unitId: 'unit-1',
      action: 'CONFIRM',
      expectedVersion: 2,
      reason: 'Xác nhận đặt cọc',
    );
    expect(secondTry, isTrue);
    expect(controller.bookings.single.status, 'CONFIRMED');
    expect(recordedIdempotencyKeys.isNotEmpty, isTrue);
  });

  test('CommercialController loads shops, recommendations, checks AI similarity, creates proposals, and toggles votes', () async {
    bool supported = false;
    int votesCount = 3;

    final api = GreenCityApiClient(
      baseUrl: 'http://127.0.0.1:8000/api/v1',
      clientFactory: () => MockClient((request) async {
        if (request.url.path.endsWith('/resident/businesses')) {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'items': <Map<String, dynamic>>[
                <String, dynamic>{
                  'id': 'biz-1',
                  'code': 'BIZ-001',
                  'building_id': 'b-1',
                  'building_code': 'A1',
                  'building_name': 'Tòa A1',
                  'space_code': 'SH-01',
                  'brand_name': 'GreenMart Organic',
                  'category': 'SUPERMARKET',
                  'description': 'Siêu thị thực phẩm sạch',
                  'open_state': 'OPEN_NOW',
                  'today_hours': '06:30 - 22:00',
                  'floor_label': 'Tầng 1',
                  'resident_perk': 'Giảm 5% cho cư dân GreenCity',
                  'verified_badge': true,
                },
              ],
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/resident/businesses/recommendations')) {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'items': <Map<String, dynamic>>[
                <String, dynamic>{
                  'id': 'biz-1',
                  'code': 'BIZ-001',
                  'brand_name': 'GreenMart Organic',
                  'category': 'SUPERMARKET',
                  'verified_badge': true,
                  'recommendation_score': 85.0,
                  'recommendation_reasons': <String>[
                    'Ngay tại A1',
                    'Ưu đãi riêng cho cư dân',
                  ],
                },
              ],
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/resident/amenity-proposals') &&
            request.method == 'GET') {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'items': <Map<String, dynamic>>[
                <String, dynamic>{
                  'id': 'prop-1',
                  'version': 1,
                  'code': 'AMN-001',
                  'category': 'CLINIC',
                  'title': 'Nhà thuốc GPP trực đêm',
                  'description': 'Mở cửa đến 23h tại khối đế A1',
                  'supported_units_count': votesCount,
                  'survey_threshold_units': 10,
                  'viewer_unit_supported': supported,
                  'status': 'OPEN',
                },
              ],
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path
            .endsWith('/resident/amenity-proposals/check-similar')) {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'items': <Map<String, dynamic>>[
                <String, dynamic>{
                  'id': 'prop-1',
                  'code': 'AMN-001',
                  'category': 'CLINIC',
                  'title': 'Nhà thuốc GPP trực đêm',
                  'supported_units_count': votesCount,
                  'survey_threshold_units': 10,
                  'viewer_unit_supported': supported,
                  'status': 'OPEN',
                  'similarity_score': 0.82,
                },
              ],
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/resident/amenity-proposals') &&
            request.method == 'POST') {
          expect(request.headers['idempotency-key'], isNotEmpty);
          final body = jsonDecode(request.body) as Map<String, dynamic>;
          return http.Response(
            jsonEncode(<String, dynamic>{
              'id': 'prop-2',
              'version': 1,
              'code': 'AMN-002',
              'category': body['category'],
              'title': body['title'],
              'description': body['description'],
              'supported_units_count': 1,
              'survey_threshold_units': 10,
              'viewer_unit_supported': true,
              'status': 'OPEN',
            }),
            201,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path
            .endsWith('/resident/amenity-proposals/prop-1/votes')) {
          supported = true;
          votesCount += 1;
          return http.Response(
            jsonEncode(<String, dynamic>{
              'id': 'prop-1',
              'code': 'AMN-001',
              'category': 'CLINIC',
              'title': 'Nhà thuốc GPP trực đêm',
              'supported_units_count': votesCount,
              'survey_threshold_units': 10,
              'viewer_unit_supported': supported,
              'status': 'OPEN',
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path
            .endsWith('/resident/amenity-proposals/prop-1/votes/withdraw')) {
          supported = false;
          votesCount -= 1;
          return http.Response(
            jsonEncode(<String, dynamic>{
              'id': 'prop-1',
              'code': 'AMN-001',
              'category': 'CLINIC',
              'title': 'Nhà thuốc GPP trực đêm',
              'supported_units_count': votesCount,
              'survey_threshold_units': 10,
              'viewer_unit_supported': supported,
              'status': 'OPEN',
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        return http.Response('', 404);
      }),
    );

    final controller = CommercialController(
      apiClient: api,
      idempotencyKeyStore: IdempotencyKeyStore(),
    );

    await controller.loadDirectory(unitId: 'unit-1');
    expect(controller.businesses.single.brandName, 'GreenMart Organic');
    expect(controller.recommendations.single.recommendationReasons,
        contains('Ngay tại A1'));

    await controller.loadProposals(unitId: 'unit-1');
    expect(controller.proposals.single.supportedUnitsCount, 3);

    final similar = await controller.checkSimilarProposals(
      unitId: 'unit-1',
      category: 'CLINIC',
      title: 'Nhà thuốc trực đêm',
    );
    expect(similar.single.similarityScore, 0.82);

    expect(
      await controller.toggleVote(
        unitId: 'unit-1',
        proposal: controller.proposals.single,
      ),
      isTrue,
    );
    expect(controller.proposals.single.viewerUnitSupported, isTrue);
    expect(controller.proposals.single.supportedUnitsCount, 4);

    expect(
      await controller.toggleVote(
        unitId: 'unit-1',
        proposal: controller.proposals.single,
      ),
      isTrue,
    );
    expect(controller.proposals.single.viewerUnitSupported, isFalse);
    expect(controller.proposals.single.supportedUnitsCount, 3);

    expect(
      await controller.createProposal(
        unitId: 'unit-1',
        category: 'EDUCATION',
        title: 'Thư viện thiếu nhi cuối tuần',
        description: 'Không gian đọc sách yên tĩnh cho cư dân nhí.',
      ),
      isTrue,
    );
    expect(controller.proposals.length, 2);
  });

  test('NotificationPreferencesController persists preferences, enforces mandatory categories, and DisplayPreferencesController schedules theme window', () async {
    final storedPrefs = <String, Map<String, dynamic>>{
      'COMMUNITY': <String, dynamic>{
        'id': 'p-1',
        'category': 'COMMUNITY',
        'channel': 'IN_APP',
        'enabled': true,
        'version': 1,
      },
      'BILLING': <String, dynamic>{
        'id': 'p-2',
        'category': 'BILLING',
        'channel': 'EMAIL',
        'enabled': true,
        'version': 1,
      },
    };

    final api = GreenCityApiClient(
      baseUrl: 'http://127.0.0.1:8000/api/v1',
      clientFactory: () => MockClient((request) async {
        if (request.url.path.endsWith('/portal/control/preferences') &&
            request.method == 'GET') {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'items': storedPrefs.values.toList(growable: false),
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/portal/control/preferences') &&
            request.method == 'POST') {
          final body = jsonDecode(request.body) as Map<String, dynamic>;
          final cat = body['category'] as String;
          final saved = <String, dynamic>{
            'id': 'p-$cat',
            'category': cat,
            'channel': body['channel'],
            'enabled': body['enabled'],
            'version': 2,
          };
          storedPrefs[cat] = saved;
          return http.Response(
            jsonEncode(saved),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        return http.Response('', 404);
      }),
    );

    final prefsCtrl = NotificationPreferencesController(apiClient: api);
    await prefsCtrl.loadPreferences();
    expect(prefsCtrl.preferenceFor('COMMUNITY').enabled, isTrue);
    expect(prefsCtrl.preferenceFor('BILLING').channel, 'EMAIL');

    final blocked = await prefsCtrl.savePreference(
      category: 'SECURITY',
      channel: 'IN_APP',
      enabled: false,
    );
    expect(blocked, isFalse);
    expect(prefsCtrl.lastError?.code, 'ERR-MANDATORY-NOTIFICATION');

    final updated = await prefsCtrl.savePreference(
      category: 'COMMUNITY',
      channel: 'EMAIL',
      enabled: false,
    );
    expect(updated, isTrue);

    final reloaded = NotificationPreferencesController(apiClient: api);
    await reloaded.loadPreferences();
    expect(reloaded.preferenceFor('COMMUNITY').enabled, isFalse);
    expect(reloaded.preferenceFor('COMMUNITY').channel, 'EMAIL');

    final kvStore = InMemoryKeyValueStore();
    final display = DisplayPreferencesController(store: kvStore);
    await display.update(
      themePreference: AppThemePreference.scheduled,
      lightFrom: '07:30',
      darkFrom: '19:15',
    );
    final reopened = DisplayPreferencesController(store: kvStore);
    await reopened.load();
    expect(reopened.themePreference, AppThemePreference.scheduled);
    expect(reopened.lightFrom, '07:30');
    expect(reopened.darkFrom, '19:15');
    expect(reopened.resolveThemeMode(DateTime(2026, 12, 11, 12, 0)),
        ThemeMode.light);
    expect(reopened.resolveThemeMode(DateTime(2026, 12, 11, 20, 0)),
        ThemeMode.dark);
  });
}
