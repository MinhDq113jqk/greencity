import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:greencity_core/network/api_client.dart';
import 'package:greencity_core/network/api_error.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

void main() {
  test(
    'List responses and binary evidence preserve the authenticated contract',
    () async {
      final api = GreenCityApiClient(
        baseUrl: 'https://example.invalid/api/v1',
        clientFactory: () => MockClient((r) async {
          expect(r.headers['authorization'], isNotNull);
          if (r.method == 'GET') return http.Response('[{"id":"a"}]', 200);
          expect(r.headers['x-evidence-stage'], 'BEFORE');
          expect(
            Uri.decodeComponent(r.headers['x-evidence-description']!),
            'Ảnh trước',
          );
          expect(r.bodyBytes, [1, 2, 3]);
          return http.Response('{"id":"b"}', 201);
        }),
      )..setAccessToken('synthetic');
      addTearDown(api.dispose);
      expect((await api.getList('/work-orders/x/evidence')).single['id'], 'a');
      final result = await api.uploadRawBinary(
        '/work-orders/x/evidence',
        bytes: Uint8List.fromList([1, 2, 3]),
        contentType: 'image/jpeg',
        fileName: 'field.jpg',
        idempotencyKey: 'test-key',
        evidenceStage: 'BEFORE',
        evidenceDescription: 'Ảnh trước',
      );
      expect(result['id'], 'b');
    },
  );
  test('Reject invalid list envelopes', () async {
    final api = GreenCityApiClient(
      baseUrl: 'https://example.invalid',
      clientFactory: () => MockClient(
        (_) async => http.Response(jsonEncode({'items': []}), 200),
      ),
    );
    addTearDown(api.dispose);
    await expectLater(api.getList('/list'), throwsA(isA<ApiError>()));
  });
  test('Scope change discards old list results', () async {
    final reply = Completer<http.Response>();
    final api = GreenCityApiClient(
      baseUrl: 'https://example.invalid',
      clientFactory: () => MockClient((_) => reply.future),
    );
    addTearDown(api.dispose);
    final task = api.getList('/list');
    api.rotateScope();
    reply.complete(http.Response('[]', 200));
    await expectLater(task, throwsA(isA<ScopeCancelledException>()));
  });
}
