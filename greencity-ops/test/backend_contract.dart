import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:greencity_core/network/api_error.dart';
import 'package:greencity_ops/app/session.dart';
import 'package:greencity_ops/features/parking.dart';
import 'package:greencity_ops/features/security.dart';
import 'package:greencity_ops/features/technician.dart';
import 'package:http/http.dart' as http;

import 'fixtures.dart';

class LostUploadResponse extends http.BaseClient {
  final client = http.Client();
  bool dropped = false;

  @override
  Future<http.StreamedResponse> send(http.BaseRequest request) async {
    final result = await client.send(request);
    if (!dropped &&
        request.method == 'POST' &&
        request.url.path.endsWith('/evidence') &&
        request.headers['X-Evidence-Stage'] == 'BEFORE' &&
        result.statusCode == 201) {
      dropped = true;
      await result.stream.drain<void>();
      throw http.ClientException('Lost response after acceptance');
    }
    return result;
  }

  @override
  void close() => client.close();
}

void main() {
  test(
    'Android field client and isolated FastAPI work order and guard flows',
    () async {
      final env = Platform.environment;
      final s = OpsSession(
        Environment.dev,
        vault: TestVault(),
        live: false,
        automaticUploads: false,
        factory: LostUploadResponse.new,
      );
      addTearDown(s.dispose);
      final api = s.api;
      expect(Uri.parse(api.baseUrl).host, '127.0.0.1');
      final bytes = await File(env['OPS_IMAGE']!).readAsBytes();
      await s.login(env['OPS_TECH']!, env['OPS_LOGIN']!);
      expect(s.role, FieldRole.technician, reason: s.message);
      final orderId = env['OPS_WORK']!;
      final schedule = await s.schedule(localDay());
      final items = workItems(schedule, await s.assignments('WORK_ORDER'));
      final entry = items.singleWhere((e) => e['id'] == orderId);
      final path = '/work-orders/$orderId';
      final offer = await api.getJson('$path/offers/${entry['offer_id']}');
      await s.acknowledge(offer);
      var order = await api.getJson(path);
      order = await s.command('$path/start', {
        'expected_version': order['version'],
      });
      final check = rows(order['checklist']).single;
      await s.command('$path/checklist/${check['id']}', {
        'is_completed': true,
        'result': 'Đạt yêu cầu',
        'expected_version': check['version'],
      }, patch: true);
      final photos = FieldQueue(s);
      final first = await photos.add(
        bytes,
        'work',
        orderId,
        'Synthetic',
        'BEFORE',
      );
      await expectLater(
        photos.send(first),
        throwsA(isA<ApiError>().having((e) => e.code, 'code', 'ERR-NETWORK')),
      );
      expect(await photos.pending(), hasLength(1));
      expect(await api.getList('$path/evidence'), hasLength(1));
      await photos.synchronize();
      expect(await photos.pending(), isEmpty);
      expect(await api.getList('$path/evidence'), hasLength(1));
      await photos.send(
        await photos.add(bytes, 'work', orderId, 'Synthetic', 'AFTER'),
      );
      final evidence = await api.getList('$path/evidence');
      expect(evidence, hasLength(2));
      expect(
        evidence.every((item) => localTime(item['created_at']) != null),
        isTrue,
      );
      expect(
        evidence.map((e) => e['evidence_stage']),
        containsAll(['BEFORE', 'AFTER']),
      );
      order = await api.getJson(path);
      final result = await s.command('$path/submit', {
        'expected_version': order['version'],
        'result_summary': 'Đã hoàn thành công việc',
      });
      expect(result['status'], 'WAITING_ACCEPTANCE');
      expect((await api.getJson('/notifications'))['items'], isA<List>());
      await s.logout();
      await s.login(env['OPS_GUARD']!, env['OPS_LOGIN']!);
      expect(s.role, FieldRole.security, reason: s.message);
      final dashboard = await api.getJson('/security/dashboard');
      final point = rows(rows(dashboard['shifts']).first['patrol_windows'])
          .first;
      final time = DateTime.now().toUtc().toIso8601String();
      await s.recordEvent('/security/patrol-windows/${point['id']}/logs', {
        'event_type': 'CHECK_IN',
      }, 'occurred_at');
      final window = await s.recordEvent(
        '/security/patrol-windows/${point['id']}/logs',
        {'event_type': 'NOTE', 'note': 'Đã kiểm tra khu vực thử nghiệm'},
        'occurred_at',
      );
      expect(
        rows(window['logs']).map((e) => e['event_type']),
        containsAll(['NOTE', 'CHECK_IN']),
      );
      final shift = await s.recordEvent(
        '/security/shifts/${point['security_shift_id']}/visitors',
        {
          'visitor_name': 'Khách giả lập',
          'visit_purpose': 'Kiểm thử ghi nhận khách',
        },
        'checked_in_at',
      );
      expect(rows(shift['visitors']), hasLength(1));
      final incident = await s.command('/security/incidents', {
        'patrol_window_id': point['id'],
        'incident_type': 'SECURITY',
        'severity': 'HIGH',
        'title': 'Sự cố giả lập',
        'description': 'Ghi nhận tại khu vực thử nghiệm',
        'occurred_at': time,
      }, keyed: true);
      final queue = FieldQueue(s);
      await queue.send(
        await queue.add(bytes, 'incident', incident['id'], 'Synthetic', null),
      );
      final reloaded = await api.getJson('/security/dashboard');
      expect(
        rows(rows(reloaded['incidents']).first['evidence'])
            .first['attachment_id'],
        isNotNull,
      );
      final incidentPath = '/security/incidents/${incident['id']}';
      final escalation = rows(incident['escalations'])
          .singleWhere((e) => e['target_role'] == 'security');
      var updated = await s.command(
        '$incidentPath/escalations/${escalation['id']}/acknowledgements',
        {'note': 'Đã tiếp nhận sự cố thử nghiệm.'},
        keyed: true,
      );
      expect(
        rows(
          updated['escalations'],
        ).singleWhere((e) => e['target_role'] == 'security')['acknowledgement'],
        isNotNull,
      );
      for (final status in ['TRIAGED', 'IN_PROGRESS', 'RESOLVED']) {
        updated = await s.command('$incidentPath/transition', {
          'expected_version': updated['version'],
          'status': status,
          if (status == 'RESOLVED')
            'conclusion': 'Đã xử lý tình huống thử nghiệm.',
        });
        expect(updated['status'], status);
      }
      await expectLater(
        s.command('$incidentPath/transition', {
          'expected_version': updated['version'],
          'status': 'CLOSED',
        }),
        throwsA(isA<ApiError>().having((e) => e.status, 'status', 403)),
      );
      await s.command('/security/patrol-windows/${point['id']}/complete', {
        'expected_version': window['version'],
        'note': 'Đã đối chiếu',
      });
      expect(await findFieldItems(s, 'Căn hộ', 'R2-0101'), isNotEmpty);
      for (final type in lookupPaths.keys.where((k) => k != 'Căn hộ')) {
        expect(await findFieldItems(s, type, 'SYN-0123'), isEmpty);
      }
      final lot = (await parkingLots(s))
          .singleWhere((v) => v['name'] == 'Synthetic parking');
      final visit = await enterParking(s, 'SYN-0123', {
        'resource_id': lot['id'],
        'vehicle_type': 'CAR',
        'rate_vnd': 12000,
      });
      final entries = await findFieldItems(s, 'Xe vãng lai', 'syn 0123');
      expect(entries.single['id'], visit['id']);
      expect(entries.single['status'], 'ENTERED');
      expect(localTime(entries.single['entered_at']), isNotNull);
      final partial = await findFieldItems(
        s,
        'Xe vãng lai',
        '0123',
        suffix: true,
      );
      expect(partial.single['id'], visit['id']);
      final exited = await updateVisit(s, entries.single, 'EXIT');
      expect(exited['fee_vnd'], 12000);
      expect(exited['status'], 'EXITED');
      final paid = await updateVisit(
        s,
        exited,
        'RECEIPT',
        reference: 'SYN-TEST-0123',
      );
      expect(paid['paid_vnd'], 12000);
      final reconciled = await updateVisit(s, paid, 'RECONCILE');
      expect(reconciled['status'], 'RECONCILED');
      expect(
        (await findFieldItems(s, 'Xe vãng lai', 'syn0123')).single['status'],
        'RECONCILED',
      );
      await s.logout();
      expect(s.active, isFalse);
    },
    timeout: const Timeout(Duration(minutes: 2)),
  );
}
