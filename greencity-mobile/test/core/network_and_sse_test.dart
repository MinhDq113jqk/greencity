import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:greencity_mobile/core/network/api_client.dart';
import 'package:greencity_mobile/core/network/api_error.dart';
import 'package:greencity_mobile/core/network/idempotency_key_store.dart';
import 'package:greencity_mobile/core/network/sse_parser.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

void main() {
  group('ApiError', () {
    test('parses GreenCity ErrorEnvelope, correlation ID, and Retry-After', () {
      final error = ApiError.fromHttpResponse(
        statusCode: 429,
        headers: const <String, String>{
          'content-type': 'application/json; charset=utf-8',
          'x-correlation-id': 'header-corr-id',
          'retry-after': '45',
        },
        body: jsonEncode(<String, Object>{
          'error': <String, Object>{
            'code': 'ERR-LOGIN-THROTTLED',
            'message': 'Quá nhiều lần đăng nhập không thành công.',
            'correlation_id': '11111111-2222-3333-4444-555555555555',
          },
        }),
      );

      expect(error.status, 429);
      expect(error.isRateLimited, isTrue);
      expect(error.code, 'ERR-LOGIN-THROTTLED');
      expect(error.correlationId, '11111111-2222-3333-4444-555555555555');
      expect(error.retryAfterSeconds, 45);
      expect(error.formattedMessage(), contains('11111111-2222-3333-4444-555555555555'));
    });
  });

  group('IdempotencyKeyStore', () {
    test('reuses key on identical payload retry and rotates on edit', () {
      final store = IdempotencyKeyStore();
      final payload = <String, Object>{'title': 'Hỏng đèn hành lang', 'priority': 'HIGH'};
      final first = store.keyFor(operation: 'request.create', payload: payload);
      final retry = store.keyFor(operation: 'request.create', payload: payload);
      final edited = store.keyFor(
        operation: 'request.create',
        payload: <String, Object>{'title': 'Hỏng đèn tầng 5', 'priority': 'HIGH'},
      );

      expect(retry, first);
      expect(edited, isNot(first));
    });
  });

  group('SseParser', () {
    test('parses realtime events and ignores keepalive comments across split chunks', () {
      final parser = SseParser();
      final frames1 = parser.addChunk('event: ready\r\ndata: {"ok":true}\r\n\r\n: keepalive\r\n\r\nevent: up');
      final frames2 = parser.addChunk('date\ndata: {"kind":"notification","action":"created"}\n\n');

      expect(frames1, hasLength(1));
      expect(frames1.first.event, 'ready');
      expect((frames1.first.data as Map<String, dynamic>)['ok'], isTrue);

      expect(frames2, hasLength(1));
      expect(frames2.first.event, 'update');
      expect((frames2.first.data as Map<String, dynamic>)['kind'], 'notification');
    });

    test('parses GreenAssistant workflow stream events step, tool, text-delta, and finish', () {
      final parser = SseParser();
      const streamBody =
          'event: step\ndata: {"step":"router","label":"Đang phân tích","status":"running"}\n\n'
          'event: tool\ndata: {"tool_name":"billing","title":"Công nợ","state":"output-available","summary":"0 VND","items":[]}\n\n'
          'event: text-delta\ndata: {"delta":"Xin chào "}\n\n'
          'event: finish\ndata: {"reply":"Xin chào cư dân","routes":["UNIT_BILLING"]}\n\n';
      final frames = parser.addChunk(streamBody);

      expect(frames.map((frame) => frame.event).toList(), <String>[
        'step',
        'tool',
        'text-delta',
        'finish',
      ]);
      expect((frames[2].data as Map<String, dynamic>)['delta'], 'Xin chào ');
      expect((frames[3].data as Map<String, dynamic>)['reply'], 'Xin chào cư dân');
    });
  });

  group('GreenCityApiClient', () {
    test('times out a login response and allows the next attempt', () async {
      final stalledResponse = Completer<http.Response>();
      int attempts = 0;
      final client = GreenCityApiClient(
        baseUrl: 'http://127.0.0.1:8000/api/v1',
        requestTimeout: const Duration(milliseconds: 30),
        clientFactory: () => MockClient((_) async {
          attempts += 1;
          if (attempts == 1) {
            return stalledResponse.future;
          }
          return http.Response('{"ok":true}', 200);
        }),
      );
      addTearDown(client.dispose);

      await expectLater(
        client.postJson('/auth/login', authenticated: false),
        throwsA(
          isA<ApiError>()
              .having((error) => error.code, 'code', 'ERR-NETWORK-TIMEOUT')
              .having(
                (error) => error.correlationId,
                'correlation id',
                isNotEmpty,
              ),
        ),
      );
      expect(
        await client.postJson('/auth/login', authenticated: false),
        {'ok': true},
      );
      stalledResponse.complete(http.Response('{"ok":false}', 200));
    });

    test('uploads raw binary bytes with URL-encoded headers and without multipart', () async {
      http.Request? captured;
      final client = GreenCityApiClient(
        baseUrl: 'http://127.0.0.1:8000/api/v1',
        clientFactory: () => MockClient((request) async {
          captured = request;
          return http.Response(
            jsonEncode(<String, Object>{'id': 'att-1', 'size_bytes': 4}),
            201,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }),
      );
      client.setAccessToken('tok-test');

      final result = await client.uploadRawBinary(
        '/support-chat/resident/attachments',
        bytes: Uint8List.fromList(<int>[137, 80, 78, 71]),
        contentType: 'image/png',
        fileName: 'ảnh sự cố.png',
        messageCaption: 'Rò nước hành lang',
        idempotencyKey: 'img-key-1',
        queryParameters: const <String, String?>{'unit_id': 'unit-1'},
      );

      expect(result['id'], 'att-1');
      expect(captured, isNotNull);
      expect(captured!.headers['Content-Type'], 'image/png');
      expect(captured!.headers['Content-Type'], isNot(contains('multipart')));
      expect(captured!.headers['Authorization'], 'Bearer tok-test');
      expect(captured!.headers['Idempotency-Key'], 'img-key-1');
      expect(Uri.decodeComponent(captured!.headers['X-File-Name']!), 'ảnh sự cố.png');
      expect(
        Uri.decodeComponent(captured!.headers['X-Message-Caption']!),
        'Rò nước hành lang',
      );
      expect(captured!.bodyBytes, <int>[137, 80, 78, 71]);
    });

    test('discards late responses after scope rotation', () async {
      final completer = Completer<http.Response>();
      final client = GreenCityApiClient(
        baseUrl: 'http://127.0.0.1:8000/api/v1',
        clientFactory: () => MockClient((_) => completer.future),
      );
      client.setAccessToken('tok-1');

      final pending = client.getJson('/portal/profile');
      client.rotateScope();
      completer.complete(
        http.Response(
          jsonEncode(<String, Object>{'units': const <Object>[]}),
          200,
          headers: const <String, String>{'content-type': 'application/json'},
        ),
      );

      await expectLater(pending, throwsA(isA<ScopeCancelledException>()));
    });
  });
}
