import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:greencity_core/network/api_client.dart';
import 'package:greencity_core/network/api_error.dart';
import 'package:greencity_ops/app/session.dart';
import 'package:http/http.dart' as http;
import 'package:material_ui/material_ui.dart';

import 'fixtures.dart';
import 'widget_support.dart';

Future<Json> addPhoto(FieldQueue queue, int n) => queue.add(
  Uint8List.fromList([n, 2, 3]),
  'work',
  'w1',
  'Phiếu thử nghiệm',
  'BEFORE',
);

List<http.Request> uploads(Fixture f) => f.requests
    .where((r) => r.method == 'POST' && r.url.path.endsWith('/evidence'))
    .toList();

void main() {
  test('Concurrent snapshots retain all photos and concurrent senders share an upload', () async {
    final f = Fixture(['technician'])..orderState = 'IN_PROGRESS';
    addTearDown(f.session.dispose);
    await f.login();
    final q = FieldQueue(f.session);
    final items = await Future.wait([
      for (var i = 0; i < 3; i++) addPhoto(q, i),
    ]);
    expect(await q.pending(), hasLength(3));
    await Future.wait([
      q.send(items.first),
      FieldQueue(f.session).send(items.first),
    ]);
    expect(uploads(f), hasLength(1));
    await q.send(items.first);
    expect(uploads(f), hasLength(1));
    await q.synchronize();
    expect(
      uploads(f).map((r) => r.headers['Idempotency-Key']),
      items.map((e) => e['key']),
    );
    expect(await q.pending(), isEmpty);
    expect(f.store.entries.keys, [f.session.tokenKey]);
  });

  testWidgets(
    'Restart restores only unconfirmed photos, respects delay and stops while paused',
    (t) async {
      final first = Fixture(['technician'], clock: t.binding.clock.now)
        ..orderState = 'IN_PROGRESS';
      await first.login();
      final old = FieldQueue(first.session);
      final sent = await addPhoto(old, 1);
      final waiting = await addPhoto(old, 2);
      await old.send(sent);
      first.failPhoto = true;
      await expectLater(old.send(waiting), throwsA(isA<ApiError>()));
      first.session.dispose();
      final f = Fixture(
        ['technician'],
        vault: first.store,
        autoUpload: true,
        clock: t.binding.clock.now,
      )..orderState = 'IN_PROGRESS';
      addTearDown(f.session.dispose);
      await f.session.restore();
      final q = FieldQueue(f.session);
      expect((await q.pending()).single['key'], waiting['key']);
      await t.pump(const Duration(seconds: 9));
      expect(uploads(f), isEmpty);
      f.session.pause();
      await t.pump(const Duration(seconds: 10));
      expect(uploads(f), isEmpty);
      await f.session.resume();
      await t.pump(const Duration(seconds: 2));
      expect(uploads(f).single.headers['Idempotency-Key'], waiting['key']);
      expect(uploads(f).single.bodyBytes, [2, 2, 3]);
      expect(await q.pending(), isEmpty);
      expect(await f.store.read(q.photoKey(waiting)), isNull);
    },
  );

  testWidgets(
    'Retry stops after three delays and a manual retry can still succeed',
    (t) async {
      final f =
          Fixture(['technician'], autoUpload: true, clock: t.binding.clock.now)
            ..orderState = 'IN_PROGRESS'
            ..failPhoto = true;
      addTearDown(f.session.dispose);
      await f.login();
      final q = FieldQueue(f.session);
      final item = await addPhoto(q, 4);
      await expectLater(q.send(item), throwsA(isA<ApiError>()));
      for (final seconds in [10, 30, 120]) {
        final count = uploads(f).length;
        await t.pump(Duration(seconds: seconds - 1));
        expect(uploads(f), hasLength(count));
        await t.pump(const Duration(seconds: 1));
        expect(uploads(f), hasLength(count + 1));
      }
      await t.pump(const Duration(hours: 1));
      expect(uploads(f), hasLength(4));
      expect(q.photos.single['blocked'], isTrue);
      f.failPhoto = false;
      await q.synchronize(automatic: true);
      expect(uploads(f), hasLength(4));
      await q.send(item);
      expect(uploads(f).map((r) => r.headers['Idempotency-Key']).toSet(), {
        item['key'],
      });
      expect(q.photos, isEmpty);
    },
  );

  test('An unrelated response or reassignment keeps evidence for review, expiry locks the queue', () async {
    final f = Fixture(['technician'])
      ..orderState = 'IN_PROGRESS'
      ..corruptReceipt = true;
    addTearDown(f.session.dispose);
    await f.login();
    final q = FieldQueue(f.session);
    final photo = await addPhoto(q, 5);
    await expectLater(q.send(photo), throwsA(isA<ApiError>()));
    expect(q.photos.single['blocked'], isTrue);
    expect(await f.store.read(q.photoKey(photo)), isNotNull);
    f.revoked = true;
    await expectLater(q.send(photo), throwsA(isA<ApiError>()));
    expect(q.photos.single['restricted'], isTrue);
    f.expired = true;
    await expectLater(q.send(photo), throwsA(isA<ScopeCancelledException>()));
    expect(q.photos, isEmpty);
    expect(f.session.active, isFalse);
    expect(await f.store.read(q.photoKey(photo)), isNotNull);
    expect(uploads(f), hasLength(1));
  });

  test(
    'Reports survive scope changes and never submit automatically',
    () async {
      final f = Fixture(['security', 'technician']);
      addTearDown(f.session.dispose);
      await f.login();
      f.session.changeRole(FieldRole.security);
      final q = FieldQueue(f.session);
      await f.store.write(
        '${f.session.scope}:draft:violation',
        utf8.encode(jsonEncode({'key': 'old'})),
      );
      expect((await q.readDraft('violation'))?['key'], 'old');
      await q.saveDraft('violation', {'key': 'new', 'title': 'Biên bản'});
      await q.saveDraft('point', {'key': 'event', 'title': 'Sự cố'});
      await q.deleteDraft('violation', 'old');
      expect(q.drafts, hasLength(2));
      await f.session.switchSite('b');
      expect(q.drafts, isEmpty);
      final other = FieldQueue(f.session);
      expect(await other.readDraft('violation'), isNull);
      await f.session.switchSite('a');
      final back = FieldQueue(f.session);
      await back.synchronize();
      expect(back.drafts, hasLength(2));
      expect(
        f.requests.where(
          (r) =>
              r.url.path.contains('/security/incidents') ||
              r.url.path.endsWith('/records'),
        ),
        isEmpty,
      );
      await back.deleteDraft('violation', 'new');
      expect(await back.readDraft('violation'), isNull);
      expect(back.drafts.single['title'], 'Sự cố');
    },
  );

  testWidgets(
    'Autosave keeps the latest edit when leaving before the timer fires',
    (t) async {
      final f = await launchFixture(t, 'security');
      await tap(t, 'Bắt đầu ca trực');
      await tap(t, 'Báo sự cố tại đây');
      final queue = FieldQueue(f.session);
      await t.enterText(find.byType(TextField).first, 'Sảnh chính');
      await t.pump(const Duration(milliseconds: 900));
      await t.pumpAndSettle();
      expect(queue.drafts.single['title'], 'Sảnh chính');
      expect(find.text('Đã lưu nháp trên thiết bị'), findsOneWidget);
      await t.enterText(find.byType(TextField).first, 'Sảnh chính tầng một');
      await t.pump();
      await t.pageBack();
      await t.pumpAndSettle();
      expect(queue.drafts.single['title'], 'Sảnh chính tầng một');
      expect(find.text('Ca trực'), findsWidgets);
      expect(
        f.requests.any((r) => r.url.path.endsWith('/security/incidents')),
        isFalse,
      );
    },
  );
  testWidgets(
    'Storage errors keep the editor open and never report an unsaved draft as saved',
    (t) async {
      final f = await launchFixture(t, 'security');
      await tap(t, 'Bắt đầu ca trực');
      await tap(t, 'Báo sự cố tại đây');
      f.store.full = true;
      await t.enterText(find.byType(TextField).first, 'Sự cố thử nghiệm');
      await t.pump(const Duration(seconds: 1));
      await t.pumpAndSettle();
      expect(find.textContaining('Chưa lưu được bản nháp'), findsOneWidget);
      expect(find.text('Đã lưu nháp trên thiết bị'), findsNothing);
      expect(FieldQueue(f.session).drafts, isEmpty);
      await t.pageBack();
      await t.pumpAndSettle();
      await tap(t, 'Quay lại');
      expect(find.text('Sự cố thử nghiệm'), findsOneWidget);
      f.store.full = false;
      await tap(t, 'Lưu nháp trên thiết bị');
      expect(FieldQueue(f.session).drafts.single['title'], 'Sự cố thử nghiệm');
    },
  );
  testWidgets(
    'The outbox can reopen a local report without a dashboard request and confirm deletion',
    (t) async {
      final f = await launchFixture(t, 'security');
      await tap(t, 'Bắt đầu ca trực');
      await tap(t, 'Báo sự cố tại đây');
      await t.enterText(find.byType(TextField).first, 'Mất điện sảnh chính');
      await t.enterText(find.byType(TextField).last, 'Đã liên hệ trực ban');
      await tap(t, 'Lưu nháp trên thiết bị');
      await t.pump(const Duration(seconds: 5));
      await t.pumpAndSettle();
      await t.pageBack();
      await t.pumpAndSettle();
      final before = f.requests.length;
      await t.tap(find.byTooltip('Đồng bộ và bản nháp'));
      await t.pumpAndSettle();
      expect(find.text('Mất điện sảnh chính'), findsOneWidget);
      await tap(t, 'Tiếp tục soạn');
      expect(find.text('Đã liên hệ trực ban'), findsOneWidget);
      await t.pageBack();
      await t.pumpAndSettle();
      await tap(t, 'Xóa bản nháp');
      await tap(t, 'Quay lại');
      expect(FieldQueue(f.session).drafts, hasLength(1));
      await tap(t, 'Xóa bản nháp');
      await tap(t, 'Xóa bản nháp');
      expect(FieldQueue(f.session).drafts, isEmpty);
      expect(f.requests, hasLength(before));
    },
  );
}
