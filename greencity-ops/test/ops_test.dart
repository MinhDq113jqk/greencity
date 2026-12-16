import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:greencity_core/network/api_client.dart';
import 'package:greencity_core/network/api_error.dart';
import 'package:greencity_ops/app/session.dart';
import 'package:greencity_ops/features/security.dart';
import 'package:greencity_ops/features/technician.dart';
import 'package:material_ui/material_ui.dart';

import 'fixtures.dart';
import 'widget_support.dart';

void main() {
  test('Deny unsupported roles and revoke the newly created session', () async {
    for (final roles in [
      ['resident'],
      ['merchant', 'security'],
      ['admin'],
      ['cleaning'],
      ['technical_lead'],
    ]) {
      final f = Fixture(roles);
      await f.login();
      expect(f.session.active, isFalse);
      expect(f.session.api.accessToken, isNull);
      expect(f.store.entries, isEmpty);
      expect(f.requests.last.url.path, endsWith('/auth/logout'));
      f.session.dispose();
    }
  });
  test(
    'Switching site checks the response and separates field queues',
    () async {
      final f = Fixture(['technician', 'security']);
      final s = f.session;
      addTearDown(s.dispose);
      await f.login();
      final original = s.scope;
      final old = FieldQueue(s);
      await old.add(
        Uint8List.fromList([1, 2, 3]),
        'work',
        'w1',
        'Ảnh',
        'BEFORE',
      );
      f.failSwitch = true;
      await s.switchSite('b');
      expect(s.scope, original);
      f.failSwitch = false;
      await s.switchSite('b');
      expect(s.user!.activeSiteId, 'b');
      expect(await FieldQueue(s).pending(), isEmpty);
      await expectLater(old.pending(), throwsA(isA<ScopeCancelledException>()));
      await s.switchSite('a');
      expect(await FieldQueue(s).pending(), hasLength(1));
      s.changeRole(FieldRole.security);
      expect(await FieldQueue(s).pending(), isEmpty);
      await s.logout();
      expect(s.active, isFalse);
      expect(f.store.entries.containsKey(s.tokenKey), isFalse);
    },
  );
  test('Resume locks pending evidence after expiry or loss of role', () async {
    for (final expired in [true, false]) {
      final f = Fixture(['technician']);
      final s = f.session;
      addTearDown(s.dispose);
      await f.login();
      final queue = FieldQueue(s);
      final item = await queue.add(
        Uint8List.fromList([1]),
        'work',
        'w1',
        'Ảnh',
        'BEFORE',
      );
      f.expired = expired;
      if (!expired) f.roles.clear();
      await s.resume();
      expect(s.active, isFalse);
      expect(s.api.accessToken, isNull);
      expect(f.store.entries.containsKey(s.tokenKey), isFalse);
      await expectLater(
        queue.send(item),
        throwsA(isA<ScopeCancelledException>()),
      );
      f.expired = false;
      if (!expired) f.roles.add('technician');
      await f.login();
      expect((await FieldQueue(s).pending()).single['key'], item['key']);
    }
  });
  test('Retry after a lost patrol response preserves the timestamp and request key', () async {
    final f = Fixture(['security'])..dropLogResponse = true;
    addTearDown(f.session.dispose);
    await f.login();
    Future<Json> checkIn() => f.session.recordEvent(
      '/security/patrol-windows/point/logs',
      {'event_type': 'CHECK_IN'},
      'occurred_at',
    );
    await expectLater(checkIn(), throwsA(isA<ApiError>()));
    expect(f.visited, isTrue);
    f.dropLogResponse = false;
    await checkIn();
    final requests = f.requests
        .where((r) => r.url.path.endsWith('/logs'))
        .toList();
    expect(requests, hasLength(2));
    expect(requests.first.body, requests.last.body);
    expect(requests.first.headers['Idempotency-Key'], isNotEmpty);
    expect(
      requests.last.headers['Idempotency-Key'],
      requests.first.headers['Idempotency-Key'],
    );
  });
  test('Failed upload keeps the same key, rejects reassignment and removes confirmed bytes', () async {
    final f = Fixture(['technician'])
      ..orderState = 'IN_PROGRESS'
      ..failPhoto = true;
    addTearDown(f.session.dispose);
    await f.login();
    final q = FieldQueue(f.session);
    final item = await q.add(
      Uint8List.fromList([1, 2, 3]),
      'work',
      'w1',
      'Ảnh',
      'AFTER',
    );
    await expectLater(q.send(item), throwsA(isA<ApiError>()));
    expect(await q.pending(), hasLength(1));
    f.revoked = true;
    await expectLater(q.send(item), throwsA(isA<ApiError>()));
    expect(
      f.requests.where((r) => r.url.path.endsWith('/evidence')),
      hasLength(1),
    );
    f.revoked = false;
    f.failPhoto = false;
    await q.send(item);
    expect(await q.pending(), isEmpty);
    expect(await f.store.read(q.photoKey(item)), isNull);
    for (final r in f.requests.where((r) => r.url.path.endsWith('/evidence'))) {
      expect(r.headers['Idempotency-Key'], item['key']);
      expect(r.headers['X-Evidence-Stage'], 'AFTER');
    }
  });
  test(
    'Merge assignments by target, preserve deadlines and filter other roles',
    () {
      final list = workItems(
        {
          'unscheduled': [
            {
              'id': 'w',
              'kind': 'WORK_ORDER',
              'title': 'Máy bơm',
              'due_at': '2021-01-01T00:00:00Z',
            },
            {'id': 's', 'kind': 'CLEANING', 'title': 'Vệ sinh'},
          ],
        },
        [
          {
            'id': 'offer',
            'title': 'Phân công',
            'data': {'target_id': 'w'},
          },
        ],
      );
      expect(list.single['offer_id'], 'offer');
      expect(list.single['title'], 'Máy bơm');
      expect(overdue(list.single), isTrue);
    },
  );
  test('All lookup types search on the server, without loading resident identities', () async {
    final f = Fixture(['security']);
    addTearDown(f.session.dispose);
    await f.login();
    for (final entry in lookupPaths.entries) {
      try {
        await findFieldItems(f.session, entry.key, ' 30A-1 ');
      } on ApiError catch (e) {
        expect(e.status, 404);
      }
      final uri = f.requests.last.url;
      expect(uri.path, '/api/v1${entry.value}');
      expect(
        uri.queryParameters[entry.key == 'Căn hộ' ? 'code' : 'q'],
        '30A-1',
      );
    }
  });
  testWidgets(
    'Technician starts work, records the checklist item version and submits for review',
    (t) async {
      final f = await launchFixture(t, 'technician');
      await tap(t, 'Kiểm tra máy bơm nước');
      await tap(t, 'Bắt đầu xử lý');
      expect(f.orderState, 'IN_PROGRESS');
      await t.tap(find.byTooltip('Ghi kết quả'));
      await t.pumpAndSettle();
      await t.enterText(find.byType(TextField).last, 'Áp suất ổn định');
      await tap(t, 'Lưu kết quả');
      final request = f.requests.singleWhere((r) => r.method == 'PATCH');
      expect(jsonDecode(request.body)['expected_version'], 2);
      expect(request.headers['Idempotency-Key'], isNull);
      await tap(t, 'Gửi nghiệm thu');
      await t.enterText(find.byType(TextField).last, 'Đã xử lý xong');
      await tap(t, 'Gửi nghiệm thu');
      final submit = f.requests.singleWhere(
        (r) => r.url.path.endsWith('/submit'),
      );
      expect(jsonDecode(submit.body)['expected_version'], 7);
      expect(find.text('Chờ nghiệm thu'), findsOneWidget);
      expect(find.text('Gửi nghiệm thu'), findsNothing);
    },
  );
  testWidgets(
    'Guard begins a shift and checks in before using a scoped plate search',
    (t) async {
      final f = await launchFixture(t, 'security');
      await tap(t, 'Bắt đầu ca trực');
      await tap(t, 'Xác nhận có mặt');
      expect(f.visited, isTrue);
      expect(find.text('Hoàn tất điểm tuần tra'), findsOneWidget);
      await tap(t, 'Tra cứu');
      await t.enterText(find.byType(TextField), '30A 12345');
      await t.pumpAndSettle();
      await t.tap(find.widgetWithText(FilledButton, 'Tra cứu'));
      await t.pumpAndSettle();
      expect(find.text('30A-12345'), findsOneWidget);
      expect(find.text('Phiếu của tôi'), findsNothing);
    },
  );
  testWidgets(
    'Parking checks the server after a lost entry response and records a single visit',
    (t) async {
      final f = await launchFixture(t, 'security');
      f.dropParkingResponse = true;
      await tap(t, 'Tra cứu');
      await tap(t, 'Xe vãng lai');
      await t.enterText(find.byType(TextField), '51C-00211');
      await t.pumpAndSettle();
      await t.tap(find.widgetWithText(FilledButton, 'Tra cứu'));
      await t.pumpAndSettle();
      await tap(t, 'Ghi xe vào bãi');
      expect(find.text('Bãi xe tòa A'), findsOneWidget);
      expect(find.text('Bãi xe đã đóng'), findsNothing);
      await t.tap(find.byType(DropdownButtonFormField<String>).last);
      await t.pumpAndSettle();
      await tap(t, 'Ô tô');
      await t.enterText(find.byType(TextField).last, '15000');
      await t.pumpAndSettle();
      await tap(t, 'Xác nhận xe vào');
      Future<void> dismissNotice() async {
        await t.pump(const Duration(seconds: 5));
        await t.pumpAndSettle();
      }

      await dismissNotice();
      expect(find.text('Ghi xe vào bãi'), findsNothing);
      expect(find.text('Đã vào'), findsOneWidget);
      await tap(t, 'Ghi xe ra');
      await tap(t, 'Ghi xe ra');
      await dismissNotice();
      expect(find.text('Phí gửi xe · 15.000 đồng'), findsOneWidget);
      await tap(t, 'Ghi chứng từ thu');
      await t.enterText(find.byType(TextFormField), 'SYN-999');
      await tap(t, 'Tiếp tục');
      await tap(t, 'Ghi chứng từ thu');
      await dismissNotice();
      await tap(t, 'Đối chiếu lượt gửi');
      await tap(t, 'Đối chiếu lượt gửi');
      await dismissNotice();
      expect(find.text('Đã đối chiếu'), findsOneWidget);
      final writes = f.requests
          .where(
            (r) =>
                r.method == 'POST' && r.url.path.contains('/visitor-parking'),
          )
          .toList();
      expect(writes, hasLength(4));
      expect(
        writes.map((r) => r.headers['Idempotency-Key']).toSet(),
        hasLength(4),
      );
      expect(
        writes.skip(1).map((r) => jsonDecode(r.body)['expected_version']),
        [1, 2, 3],
      );
    },
  );
  testWidgets(
    'Guard creates and submits a violation without receiving a resident list',
    (t) async {
      final f = await launchFixture(t, 'security');
      await tap(t, 'Sự cố và vi phạm');
      await tap(t, 'Lập biên bản vi phạm');
      await t.enterText(find.byType(TextField).first, '1205');
      await tap(t, 'Tìm căn hộ');
      await t.tap(find.byType(DropdownButtonFormField<String>));
      await t.pumpAndSettle();
      await tap(t, 'Nội quy khu vực chung');
      for (final (i, value) in [
        (1, 'SYN-1'),
        (2, 'Để xe sai vị trí'),
        (3, 'Xe đỗ tại lối đi'),
      ]) {
        final field = find.byType(TextField).at(i);
        await t.ensureVisible(field);
        await t.enterText(field, value);
      }
      await tap(t, 'Tạo bản nháp trên máy chủ');
      await tap(t, 'Gửi xác minh');
      await tap(t, 'Gửi xác minh');
      expect(f.submitted, isTrue);
      final post = f.requests.firstWhere(
        (r) => r.method == 'POST' && r.url.path.endsWith('/records'),
      );
      expect(
        jsonDecode(post.body)['data'].containsKey('subject_account_id'),
        isFalse,
      );
      expect(post.headers['Idempotency-Key'], isNotEmpty);
    },
  );
  testWidgets(
    'Opening a saved violation while unit search is unavailable preserves the draft',
    (t) async {
      final f = await launchFixture(t, 'security');
      await tap(t, 'Sự cố và vi phạm');
      await tap(t, 'Lập biên bản vi phạm');
      await t.enterText(find.byType(TextField).first, '1205');
      await tap(t, 'Tìm căn hộ');
      await t.tap(find.byType(DropdownButtonFormField<String>));
      await t.pumpAndSettle();
      await tap(t, 'Nội quy khu vực chung');
      await t.enterText(find.byType(TextField).at(2), 'Bản nháp tại chỗ');
      await t.enterText(
        find.byType(TextField).last,
        'Cần đối chiếu lại vị trí',
      );
      await tap(t, 'Lưu nháp trên thiết bị');
      await t.pump(const Duration(seconds: 5));
      await t.pumpAndSettle();
      await t.pageBack();
      await t.pumpAndSettle();
      f.failUnits = true;
      await tap(t, 'Lập biên bản vi phạm');
      expect(find.textContaining('Đã mở bản nháp'), findsOneWidget);
      expect(find.text('Bản nháp tại chỗ'), findsOneWidget);
      await tap(t, 'Tạo bản nháp trên máy chủ');
      expect(find.text('Chọn căn hộ và nội quy áp dụng.'), findsOneWidget);
      await t.pump(const Duration(seconds: 5));
      await t.pumpAndSettle();
      expect(
        f.requests.any(
          (r) => r.method == 'POST' && r.url.path.endsWith('/records'),
        ),
        isFalse,
      );
      f.failUnits = false;
      await tap(t, 'Tìm căn hộ');
      await tap(t, 'Tạo bản nháp trên máy chủ');
      expect(
        f.requests.where(
          (r) => r.method == 'POST' && r.url.path.endsWith('/records'),
        ),
        hasLength(1),
      );
      expect(
        f.store.entries.keys.where((k) => k.endsWith(':reports')),
        isEmpty,
      );
    },
  );
  testWidgets('Staff can return to pending photos before logging out', (
    t,
  ) async {
    final f = await launchFixture(t, 'technician');
    final queue = FieldQueue(f.session);
    await queue.add(Uint8List.fromList([1]), 'work', 'w1', 'Ảnh', 'BEFORE');
    await tap(t, 'Tài khoản');
    await tap(t, 'Đăng xuất');
    expect(find.textContaining('Còn 1 ảnh chờ gửi'), findsOneWidget);
    await tap(t, 'Quay lại');
    expect(f.session.active, isTrue);
    await tap(t, 'Đồng bộ và bản nháp');
    expect(find.text('1 ảnh chưa xác nhận'), findsOneWidget);
  });
  testWidgets('Logout removes field screens and clears the session', (t) async {
    final f = await launchFixture(t, 'security');
    await tap(t, 'Tài khoản');
    await tap(t, 'Đăng xuất');
    await tap(t, 'Đăng xuất');
    expect(find.text('GreenCity Ops'), findsOneWidget);
    expect(find.text('Ca trực'), findsNothing);
    expect(f.store.entries, isEmpty);
  });
}
