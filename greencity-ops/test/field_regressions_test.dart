import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:greencity_core/network/api_error.dart';
import 'package:greencity_core/realtime/realtime_hub.dart';
import 'package:greencity_ops/app/session.dart';
import 'package:greencity_ops/app/ui.dart';
import 'package:greencity_ops/features/common.dart';
import 'package:greencity_ops/features/outbox.dart';
import 'package:greencity_ops/features/parking.dart';
import 'package:greencity_ops/features/reports.dart';
import 'package:greencity_ops/features/security.dart';
import 'package:greencity_ops/features/security_requests.dart';
import 'package:greencity_ops/features/technician.dart';
import 'package:material_ui/material_ui.dart';

import 'fixtures.dart';
import 'widget_support.dart';

void main() {
  Future<Fixture> handoff(WidgetTester t, {bool enabled = true}) async {
    final f = await launchFixture(t, 'security');
    f.handoffDraftEnabled = enabled;
    await tap(t, 'Bắt đầu ca trực');
    await tap(t, 'Bàn giao ca');
    expect(find.text('Người đang trực'), findsNothing);
    await tap(t, 'Người nhận ca');
    return f;
  }

  testWidgets(
    'Handoff suggestions are reviewed and edited before a separate confirmation',
    (t) async {
      final f = await handoff(t);
      await tap(t, 'Tạo gợi ý bàn giao');
      final suggestion = f.requests.singleWhere(
        (r) => r.url.path.endsWith('shift-handoff-summary'),
      );
      expect(jsonDecode(suggestion.body), {
        'shift_id': 's',
        'expected_version': 2,
      });
      expect(suggestion.headers['Idempotency-Key'], isNull);
      await tap(t, 'Lượt tuần tra · 1');
      expect(find.text('Sảnh chính tòa A'), findsOneWidget);
      await tap(t, 'Lượt tuần tra · 1');
      await tap(t, 'Dùng gợi ý');
      final field = find.byType(TextField);
      expect(
        t.widget<TextField>(field).controller!.text,
        'Cần kiểm tra lại sảnh chính.',
      );
      await t.enterText(field, 'Đã kiểm tra lại sảnh, cần theo dõi.');
      await tap(t, 'Gửi bàn giao');
      expect(
        f.requests.where((r) => r.url.path.endsWith('/handoffs')),
        isEmpty,
      );
      await tap(t, 'Xác nhận gửi');
      final sent = f.requests.singleWhere(
        (r) => r.url.path.endsWith('/handoffs'),
      );
      expect(sent.headers['Idempotency-Key'], isNotEmpty);
      expect(jsonDecode(sent.body), {
        'received_by_id': 'receiver',
        'summary': 'Đã kiểm tra lại sảnh, cần theo dõi.',
      });
      expect(find.text('Đã ghi nhận bàn giao.'), findsOneWidget);
    },
  );

  for (final mode in ['disabled', 'offline', 'stale', 'manual']) {
    testWidgets('Preserve manual handoff text when suggestion is $mode', (
      t,
    ) async {
      final f = await handoff(t, enabled: mode != 'disabled');
      f.handoffDraftUnavailable = mode == 'offline';
      f.staleHandoffDraft = mode == 'stale';
      await t.enterText(find.byType(TextField), 'Nội dung nhập tay');
      if (mode == 'disabled') {
        expect(find.text('Tạo gợi ý bàn giao'), findsNothing);
      } else {
        await tap(t, 'Tạo gợi ý bàn giao');
        if (mode == 'manual') {
          expect(
            t
                .widget<OutlinedButton>(
                  find.widgetWithText(OutlinedButton, 'Dùng gợi ý'),
                )
                .onPressed,
            isNull,
          );
        } else {
          expect(find.text('Dùng gợi ý'), findsNothing);
        }
      }
      await tap(t, 'Gửi bàn giao');
      await tap(t, 'Xác nhận gửi');
      final sent = f.requests.singleWhere(
        (r) => r.url.path.endsWith('/handoffs'),
      );
      expect(jsonDecode(sent.body)['summary'], 'Nội dung nhập tay');
    });
  }

  const parking = <String, dynamic>{
    'resource_id': 'p1',
    'vehicle_type': 'CAR',
    'rate_vnd': 15000,
  };
  test(
    'Parking retries use server time and isolate keys across plates and visits',
    () async {
      final f = Fixture(['security'])..dropParkingResponse = true;
      await f.login();
      addTearDown(f.session.dispose);
      Future<Json> enter(String plate) =>
          enterParking(f.session, plate, parking);
      for (final plate in ['AA-0001', 'BB-1111', 'AA-0001']) {
        await expectLater(enter(plate), throwsA(isA<ApiError>()));
      }
      final writes = f.requests
          .where((r) => r.url.path.endsWith('visitor-parking'))
          .toList();
      expect(jsonDecode(writes.first.body)['entered_at'], 'SERVER_NOW');
      expect(writes.first.body, writes.last.body);
      expect(
        writes.first.headers['Idempotency-Key'],
        writes.last.headers['Idempotency-Key'],
      );
      expect(
        writes[1].headers['Idempotency-Key'],
        isNot(writes.first.headers['Idempotency-Key']),
      );
      final active = (await findFieldItems(
        f.session,
        'Xe vãng lai',
        'AA0001',
      )).single;
      f.dropExitResponse = true;
      await expectLater(
        updateVisit(f.session, active, 'EXIT'),
        throwsA(isA<ApiError>()),
      );
      f.dropExitResponse = false;
      await updateVisit(f.session, active, 'EXIT');
      final exits = f.requests
          .where((r) => r.url.path.endsWith('/v/actions'))
          .toList();
      expect(jsonDecode(exits.first.body)['data']['exited_at'], 'SERVER_NOW');
      expect(exits.first.body, exits.last.body);
      expect(
        exits.first.headers['Idempotency-Key'],
        exits.last.headers['Idempotency-Key'],
      );
      f.dropParkingResponse = false;
      await enter('AA-0001');
      expect(
        f.requests.last.headers['Idempotency-Key'],
        isNot(writes.first.headers['Idempotency-Key']),
      );
    },
  );

  for (final type in ['CHECK_IN', 'NOTE']) {
    test(
      'Persist $type across restarts without crossing sites or losing the original request',
      () async {
        final f = Fixture(['security'])..dropLogResponse = true;
        await f.login();
        const path = '/security/patrol-windows/point/logs';
        final body = {
          'event_type': type,
          if (type == 'NOTE') 'note': 'Khu vực an toàn',
        };
        await expectLater(
          f.session.recordEvent(path, body, 'occurred_at'),
          throwsA(isA<ApiError>()),
        );
        final first = f.requests.last;
        expect(FieldQueue(f.session).patrol.single['body'], body);
        f.session.dispose();
        final second = Fixture(['security'], vault: f.store);
        await second.session.restore();
        addTearDown(second.session.dispose);
        await second.session.switchSite('b');
        await FieldQueue(second.session).start();
        expect(FieldQueue(second.session).patrol, isEmpty);
        await second.session.switchSite('a');
        final queue = FieldQueue(second.session);
        await queue.start();
        final saved = queue.patrol.single;
        await Future.wait([queue.retryPatrol(saved), queue.retryPatrol(saved)]);
        final retry = second.requests
            .where((r) => r.url.path.endsWith('/logs'))
            .single;
        expect(retry.body, first.body);
        expect(
          retry.headers['Idempotency-Key'],
          first.headers['Idempotency-Key'],
        );
        expect(queue.patrol, isEmpty);
        expect(await f.store.read(queue.patrolKey), isNull);
      },
    );
  }

  test('Do not submit a patrol event if it cannot be saved securely', () async {
    final f = Fixture(['security']);
    await f.login();
    addTearDown(f.session.dispose);
    f.store.full = true;
    await expectLater(
      f.session.recordEvent('/security/patrol-windows/point/logs', {
        'event_type': 'CHECK_IN',
      }, 'occurred_at'),
      throwsStateError,
    );
    expect(f.requests.where((r) => r.url.path.endsWith('/logs')), isEmpty);
  });

  testWidgets('Guard is warned about pending patrol logs before logging out', (
    t,
  ) async {
    final f = await launchFixture(t, 'security');
    f.dropLogResponse = true;
    await expectLater(
      f.session.recordEvent('/security/patrol-windows/point/logs', {
        'event_type': 'CHECK_IN',
      }, 'occurred_at'),
      throwsA(isA<ApiError>()),
    );
    await t.pumpAndSettle();
    await tap(t, 'Tài khoản');
    await tap(t, 'Đăng xuất');
    expect(
      find.textContaining('Còn 1 nhật ký tuần tra chờ gửi'),
      findsOneWidget,
    );
    await tap(t, 'Quay lại');
    expect(f.session.active, isTrue);
    await tap(t, 'Đồng bộ và bản nháp');
    expect(find.text('Nhật ký tuần tra chờ gửi'), findsOneWidget);
  });

  testWidgets(
    'Legacy incident draft without point name opens from the outbox',
    (t) async {
      final f = Fixture(['security']);
      await f.login();
      addTearDown(f.session.dispose);
      await FieldQueue(f.session).saveDraft('point', {
        'key': 'legacy',
        'title': 'Cảnh báo cũ',
        'description': 'Nội dung đã lưu',
        'occurred': '2026-12-13T02:30:00Z',
        'code': '',
        'reference': '',
        'category': 'SECURITY',
        'severity': 'MEDIUM',
      });
      await t.pumpWidget(
        MaterialApp(theme: opsTheme(), home: Outbox(f.session)),
      );
      await t.pumpAndSettle();
      await tap(t, 'Tiếp tục soạn');
      expect(find.text('Điểm tuần tra'), findsOneWidget);
      expect(find.text('Cảnh báo cũ'), findsOneWidget);
      expect(t.takeException(), isNull);
    },
  );

  testWidgets(
    'Schedule excludes other dates and keeps the original midnight boundary on edit',
    (t) async {
      final day = localDay();
      final start = DateTime.utc(day.year, day.month, day.day, 16);
      final end = start.add(const Duration(hours: 1));
      final item = <String, dynamic>{
        'id': 'entry',
        'title': 'Giao ca đêm',
        'version': 2,
        'kind': 'PERSONAL',
        'starts_at': start.toIso8601String(),
        'ends_at': end.toIso8601String(),
      };
      final tomorrow = day.add(const Duration(days: 1));
      expect(onCalendarDay(item, tomorrow), isFalse);
      expect(
        onCalendarDay({
          ...item,
          'ends_at': end.add(const Duration(minutes: 5)).toIso8601String(),
        }, tomorrow),
        isTrue,
      );
      final f = await launchFixture(t, 'technician');
      f.scheduleItems = [
        item,
        {
          ...item,
          'title': 'Ngày kế tiếp',
          'starts_at': end.toIso8601String(),
          'ends_at': end.add(const Duration(hours: 1)).toIso8601String(),
        },
      ];
      await tap(t, 'Lịch làm việc');
      expect(find.text('Giao ca đêm'), findsOneWidget);
      expect(find.text('Ngày kế tiếp'), findsNothing);
      await openEntry(t, f, tomorrow, item);
      await tap(t, 'Lưu lịch');
      final payload = jsonDecode(
        f.requests.lastWhere((r) => r.url.path.endsWith('/entry/edit')).body,
      );
      expect(payload['starts_at'], item['starts_at']);
      expect(payload['ends_at'], item['ends_at']);
    },
  );

  testWidgets(
    'Guard reports a missed patrol with a reason and current version',
    (t) async {
      final f = await launchFixture(t, 'security');
      await tap(t, 'Bắt đầu ca trực');
      await tap(t, 'Ghi nhận bỏ lỡ');
      await t.enterText(find.byType(TextFormField), 'Hỗ trợ cư dân');
      await tap(t, 'Xác nhận bỏ lỡ');
      expect(f.missed, isTrue);
      expect(find.text('Hỗ trợ cư dân'), findsOneWidget);
      expect(find.text('Xác nhận có mặt'), findsNothing);
      expect(
        jsonDecode(
          f.requests.lastWhere((r) => r.url.path.endsWith('/missed')).body,
        )['expected_version'],
        1,
      );
    },
  );

  testWidgets(
    'Guard opens the notified incident, acknowledges only security and stops before closure',
    (t) async {
      final f = await launchFixture(t, 'security');
      f.incidents = [
        {
          'id': 'i1',
          'reported_by_id': 'member',
          'title': 'Cửa bị kẹt',
          'version': 1,
          'status': 'NEW',
          'escalations': <Json>[
            {'id': 'e1', 'target_role': 'security'},
            {'id': 'e2', 'target_role': 'director'},
          ],
        },
      ];
      f.notifications = [
        {
          'id': 'n1',
          'template_snapshot': {
            'title': 'Sự cố cần tiếp nhận',
            'security_incident_id': 'i1',
          },
        },
      ];
      await tap(t, 'Thông báo');
      await tap(t, 'Sự cố cần tiếp nhận');
      expect(find.byType(ReportDetail), findsOneWidget);
      expect(find.text('Tiếp nhận chuyển cấp'), findsOneWidget);
      await tap(t, 'Tiếp nhận chuyển cấp');
      await tap(t, 'Tiếp nhận');
      expect(find.text('Bảo vệ đã xác nhận tiếp nhận.'), findsOneWidget);
      for (final step in ['Xác nhận phân loại', 'Bắt đầu xử lý']) {
        await tap(t, step);
        await tap(t, 'Xác nhận');
      }
      await tap(t, 'Ghi nhận kết quả');
      await t.enterText(find.byType(TextFormField), 'Đã xử lý xong');
      await tap(t, 'Gửi kết quả');
      expect(
        find.text('Chờ người quản lý kiểm tra và đóng sự cố.'),
        findsOneWidget,
      );
      expect(
        f.requests
            .where((r) => r.url.path.endsWith('/transition'))
            .map((r) => jsonDecode(r.body)['expected_version']),
        [1, 2, 3],
      );
      expect(
        securityDestination(f.session, {'service_request_id': 'r1'}),
        isA<SecurityRequestDetail>(),
      );
      expect(
        securityDestination(f.session, {'shift_id': 's'}),
        isA<Scaffold>(),
      );
      expect(
        securityDestination(f.session, {'incident_id': '../other'}),
        isNull,
      );
    },
  );

  testWidgets(
    'A routed request requires a fresh detail and is sent back for review',
    (t) async {
      final f = await launchFixture(t, 'security');
      await tap(t, 'Yêu cầu cư dân chuyển đến');
      await tap(t, 'Kiểm tra lối đi');
      await tap(t, 'Tiếp nhận xử lý');
      await tap(t, 'Tiếp nhận');
      await tap(t, 'Gửi kết quả xử lý');
      await t.enterText(find.byType(TextFormField), 'Lối đi đã thông thoáng');
      await tap(t, 'Gửi kết quả');
      expect(find.text('Lối đi đã thông thoáng'), findsOneWidget);
      expect(find.text('Gửi kết quả xử lý'), findsNothing);
      expect(f.request['status'], 'RESOLVED');
      expect(
        f.requests
            .firstWhere((r) => r.url.path.endsWith('/service-requests'))
            .url
            .queryParameters['department'],
        'SECURITY',
      );
    },
  );

  testWidgets(
    'Technician sees the location, priority and confirmed repair window',
    (t) async {
      await launchFixture(t, 'technician');
      await tap(t, 'Kiểm tra máy bơm nước');
      expect(find.text('Tòa A · Căn 1205'), findsOneWidget);
      expect(find.text('Ưu tiên · Cao'), findsOneWidget);
      expect(
        find.text('Lịch hẹn đã xác nhận · 13/12 · 09:00 – 10:00'),
        findsOneWidget,
      );
    },
  );

  testWidgets(
    'Partial parking search requires an exact lookup before any action',
    (t) async {
      final f = await launchFixture(t, 'security');
      f.visit = {
        'id': 'v',
        'plate': '51C-00211',
        'status': 'ENTERED',
        'resource_id': 'p1',
        'vehicle_type': 'CAR',
        'rate_vnd': 15000,
        'version': 1,
        'entered_at': '2026-12-13T00:00:00Z',
      };
      await tap(t, 'Tra cứu');
      await tap(t, 'Xe vãng lai');
      await tap(t, 'Tìm theo ít nhất 4 ký tự cuối');
      await t.enterText(find.byType(TextField), '0211');
      await t.pumpAndSettle();
      await t.tap(find.widgetWithText(FilledButton, 'Tra cứu'));
      await t.pumpAndSettle();
      expect(find.text('Ghi xe vào bãi'), findsNothing);
      expect(find.text('Ghi xe ra'), findsNothing);
      await tap(t, '51C-00211');
      final results = f.requests
          .where((r) => r.url.path.endsWith('visitor-parking'))
          .toList();
      expect(results.first.url.queryParameters['suffix'], 'true');
      expect(results.last.url.queryParameters['suffix'], isNull);
      expect(results.last.url.queryParameters['q'], '51C-00211');
      expect(find.text('Ghi xe ra'), findsOneWidget);
    },
  );

  for (final role in ['security', 'technician']) {
    testWidgets(
      'Dark mode and 200 percent text at 360 logical pixels for $role',
      (t) async {
        t.platformDispatcher.textScaleFactorTestValue = 2;
        t.platformDispatcher.platformBrightnessTestValue = Brightness.dark;
        addTearDown(t.platformDispatcher.clearTextScaleFactorTestValue);
        addTearDown(t.platformDispatcher.clearPlatformBrightnessTestValue);
        await launchFixture(t, role);
        expect(
          Theme.of(t.element(find.byType(Scaffold).first)).brightness,
          Brightness.dark,
        );
        for (final tab in [
          if (role == 'security') ...[
            'Tra cứu',
            'Sự cố và vi phạm',
          ] else
            'Lịch làm việc',
          'Thông báo',
          'Tài khoản',
        ]) {
          await tap(t, tab);
          expect(t.takeException(), isNull);
        }
        await t.scrollUntilVisible(
          find.text('Đồng bộ và bản nháp'),
          180,
          scrollable: find.byType(Scrollable).first,
        );
        await tap(t, 'Đồng bộ và bản nháp');
        expect(find.byType(Outbox), findsOneWidget);
        expect(t.takeException(), isNull);
      },
    );
  }

  testWidgets(
    'WorkBoard filters by building and priority and Schedule opens linked work order',
    (t) async {
      final day = localDay();
      final start = DateTime.utc(day.year, day.month, day.day, 2);
      final f = await launchFixture(t, 'technician');
      expect(find.text('Tòa A · Căn 1205'), findsOneWidget);
      await tap(t, 'Lọc tòa · ưu tiên');
      await tap(t, 'Tòa B');
      await tap(t, 'Áp dụng bộ lọc');
      expect(find.text('Thay đèn hành lang tầng 8'), findsOneWidget);
      expect(find.text('Kiểm tra máy bơm nước'), findsNothing);
      await t.tap(find.byType(ActionChip));
      await t.pumpAndSettle();
      await tap(t, 'Mọi tòa nhà');
      await tap(t, 'Ưu tiên cao');
      await tap(t, 'Áp dụng bộ lọc');
      expect(find.text('Kiểm tra máy bơm nước'), findsOneWidget);
      expect(find.text('Thay đèn hành lang tầng 8'), findsNothing);
      f.scheduleItems = [
        {
          'id': 'appt-1',
          'kind': 'REPAIR_APPOINTMENT',
          'title': 'Hẹn sửa chữa · Căn 1205 · YC-01',
          'status': 'CONFIRMED',
          'starts_at': start.toIso8601String(),
          'ends_at': start.add(const Duration(hours: 1)).toIso8601String(),
          'work_order_id': 'w1',
        },
      ];
      await tap(t, 'Lịch làm việc');
      await tap(t, 'Hẹn sửa chữa · Căn 1205 · YC-01');
      expect(find.byType(WorkDetail), findsOneWidget);
      expect(find.text('Kiểm tra máy bơm nước'), findsOneWidget);
    },
  );

  testWidgets(
    'Technician can uncheck checklist item, check photo quality and attach evidence to resident cost',
    (t) async {
      final f = await launchFixture(t, 'technician');
      f
        ..orderState = 'IN_PROGRESS'
        ..completed = true
        ..photoCheckEnabled = true
        ..workEvidence = [
          {
            'id': 'p1',
            'evidence_stage': 'BEFORE',
            'created_at': '2026-12-13T01:00:00Z',
          },
        ];
      await tap(t, 'Kiểm tra máy bơm nước');
      await t.tap(find.byTooltip('Bỏ đánh dấu hoàn thành'));
      await t.pumpAndSettle();
      await tap(t, 'Bỏ đánh dấu');
      expect(f.completed, isFalse);
      final patch = f.requests.lastWhere(
        (r) => r.method == 'PATCH' && r.url.path.endsWith('/checklist/c1'),
      );
      expect(jsonDecode(patch.body)['is_completed'], isFalse);
      await t.scrollUntilVisible(
        find.text('Kiểm tra chất lượng ảnh'),
        180,
        scrollable: find.byType(Scrollable).first,
      );
      await tap(t, 'Kiểm tra chất lượng ảnh');
      expect(find.textContaining('Ảnh quá tối'), findsAtLeastNWidgets(1));
      await t.scrollUntilVisible(
        find.text('Ghi chi phí vật tư'),
        180,
        scrollable: find.byType(Scrollable).first,
      );
      await tap(t, 'Ghi chi phí vật tư');
      await t.enterText(find.byType(TextField).first, 'Van nước đồng');
      await t.enterText(find.byType(TextField).last, '150000');
      await t.tap(find.byType(DropdownButtonFormField<String>));
      await t.pumpAndSettle();
      await tap(t, 'Cư dân');
      await tap(t, 'Ghi chi phí');
      expect(f.costLines, isEmpty);
      await t.tap(find.byType(DropdownButtonFormField<String?>));
      await t.pumpAndSettle();
      await tap(t, 'Trước xử lý · 13/12 · 08:00');
      await tap(t, 'Ghi chi phí');
      expect(f.costLines, hasLength(1));
      expect(f.costLines.single['evidence_attachment_id'], 'p1');
      expect(find.text('Đã đính kèm ảnh bằng chứng'), findsOneWidget);
    },
  );

  testWidgets(
    'Guard filters lookup by building, opens Unit 360 and creates prefilled violation',
    (t) async {
      final f = await launchFixture(t, 'security');
      f.portalBuildings = [
        {'id': 'b1', 'code': 'A', 'name': 'Tòa A'},
        {'id': 'b2', 'code': 'B', 'name': 'Tòa B'},
      ];
      await tap(t, 'Tra cứu');
      await tap(t, 'Căn hộ');
      await tap(t, 'Tòa A');
      await t.enterText(find.byType(TextField), '1205');
      await t.pumpAndSettle();
      await t.tap(find.widgetWithText(FilledButton, 'Tra cứu'));
      await t.pumpAndSettle();
      final search = f.requests.lastWhere(
        (r) => r.url.path.endsWith('/units/search'),
      );
      expect(search.url.queryParameters['building_id'], 'b1');
      await tap(t, '1205');
      expect(find.byType(UnitDetail), findsOneWidget);
      expect(find.text('Xe đang hoạt động · 2'), findsOneWidget);
      expect(
        find.text('Thông tin cá nhân cư dân được ẩn theo phân quyền bảo vệ.'),
        findsOneWidget,
      );
      await tap(t, 'Lập biên bản vi phạm');
      expect(find.byType(NewReport), findsOneWidget);
      expect(find.text('Tòa A · 1205'), findsOneWidget);
    },
  );

  testWidgets('Outbox highlights drafts and photos older than 7 days', (
    t,
  ) async {
    final now = DateTime.utc(2026, 12, 25, 10);
    final old = DateTime.utc(2026, 12, 10, 10).toIso8601String();
    final f = Fixture(['security'], clock: () => now);
    await f.login();
    addTearDown(f.session.dispose);
    final queue = FieldQueue(f.session);
    await queue.add(
      Uint8List.fromList([1, 2, 3]),
      'incident',
      'i1',
      'Ảnh cũ',
      null,
    );
    final stalePhoto = {...queue.photos.single, 'created': old};
    await f.store.write(queue.indexKey, utf8.encode(jsonEncode([stalePhoto])));
    await f.store.write(
      queue.draftsKey,
      utf8.encode(
        jsonEncode([
          {
            'slot': 'violation',
            'key': 'k1',
            'title': 'Nháp cũ',
            'description': 'Nội dung cũ',
            'occurred': old,
            'saved': old,
            'code': '',
            'reference': '',
            'category': 'SECURITY',
            'severity': 'MEDIUM',
          },
        ]),
      ),
    );
    final reopened = Fixture(['security'], vault: f.store, clock: () => now);
    await reopened.session.restore();
    addTearDown(reopened.session.dispose);
    await t.pumpWidget(
      MaterialApp(theme: opsTheme(), home: Outbox(reopened.session)),
    );
    await t.pumpAndSettle();
    expect(find.text('Nháp cũ'), findsOneWidget);
    expect(find.text('Quá 7 ngày · Cần gửi hoặc xóa'), findsOneWidget);
    await t.scrollUntilVisible(
      find.text('Ảnh cũ'),
      180,
      scrollable: find.byType(Scrollable).first,
    );
    expect(find.text('Ảnh cũ'), findsOneWidget);
    expect(find.text('Quá 7 ngày · Cần gửi hoặc xóa'), findsAtLeastNWidgets(1));
  });

  test('Realtime notification event posts Android system alert once per unread notification', () async {
    final f = Fixture(['technician']);
    f.notifications = [
      {
        'id': 'n1',
        'read_at': null,
        'template_snapshot': {
          'title': 'Phiếu kỹ thuật mới',
          'body': 'Tòa A · Căn 1205 cần kiểm tra bơm nước.',
        },
      },
    ];
    await f.session.login('tech', 'password');
    addTearDown(f.session.dispose);
    await f.session.handleRealtimeNotification(
      const RealtimeUpdateEvent(
        kind: 'notification',
        action: 'WORK_ORDER_ASSIGNED',
        timestamp: '2026-12-13T00:00:00Z',
      ),
    );
    expect(f.store.notifications.length, 1);
    expect(f.store.notifications.first.title, 'Phiếu kỹ thuật mới');
    expect(f.store.notifications.first.tag, 'ops-notice:n1');
    await f.session.handleRealtimeNotification(
      const RealtimeUpdateEvent(
        kind: 'notification',
        action: 'WORK_ORDER_ASSIGNED',
        timestamp: '2026-12-13T00:01:00Z',
      ),
    );
    expect(f.store.notifications.length, 1);

    f.notifications = [
      {
        'id': 'n2',
        'read_at': null,
        'template_snapshot': {
          'title': 'Cập nhật lịch hẹn',
          'body': 'Căn hộ 1205 đã xác nhận lịch 10:00.',
        },
      },
      ...f.notifications,
    ];
    await f.session.syncNotifications();
    expect(f.store.notifications.length, 2);
    expect(f.store.notifications.last.tag, 'ops-notice:n2');
  });

  testWidgets(
    'Field assistant opens from home, runs workflow with citations and switches to knowledge',
    (t) async {
      final f = await launchFixture(t, 'technician');
      expect(find.text('Trợ lý AI'), findsOneWidget);
      await tap(t, 'Trợ lý AI');
      expect(find.text('Trợ lý AI hiện trường'), findsOneWidget);
      expect(find.text('GreenAssistant'), findsOneWidget);
      await tap(
        t,
        'Xem công việc của tôi và các phiếu được giao trong ca trực',
      );
      expect(find.text('Trợ lý Kỹ thuật'), findsOneWidget);
      expect(find.text('Danh sách phiếu trong ca'), findsOneWidget);
      expect(find.text('WO-101 · Kiểm tra bơm nước · Đang thực hiện'), findsOneWidget);
      await tap(t, 'Quy trình an toàn kỹ thuật');
      expect(
        find.text('Ngắt cầu dao và treo biển khóa nguồn trước khi thao tác.'),
        findsOneWidget,
      );
      await tap(t, 'Đóng');
      await tap(t, 'Hỏi nội quy');
      await t.enterText(find.byType(TextField), 'Quy trình khóa nguồn LOTO');
      await t.pumpAndSettle();
      await t.tap(find.byIcon(Icons.send_rounded));
      await t.pumpAndSettle();
      expect(
        find.text('Luôn khóa nguồn LOTO và chụp ảnh trước sau khi xử lý.'),
        findsOneWidget,
      );
      expect(
        f.requests.any((r) => r.url.path.endsWith('/portal/assistant/workflow')),
        isTrue,
      );
      expect(
        f.requests.any((r) => r.url.path.endsWith('/portal/assistant/knowledge')),
        isTrue,
      );
    },
  );
}

Future<void> openEntry(
  WidgetTester t,
  Fixture f,
  DateTime day,
  Json item,
) async {
  final nav = t.state<NavigatorState>(find.byType(Navigator).first);
  nav.push(
    MaterialPageRoute<void>(
      builder: (_) => PersonalEntry(f.session, day, item: item),
    ),
  );
  await t.pumpAndSettle();
}
