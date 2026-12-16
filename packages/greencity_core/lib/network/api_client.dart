import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:http/http.dart' as http;
import 'package:uuid/uuid.dart';

import 'api_error.dart';
import 'sse_parser.dart';

typedef HttpClientFactory = http.Client Function();

class ScopeCancelledException implements Exception {
  const ScopeCancelledException();
}

class GreenCityApiClient {
  GreenCityApiClient({
    required this.baseUrl,
    HttpClientFactory? clientFactory,
    Uuid? uuid,
    this.onUnauthorized,
    this.requestTimeout = const Duration(seconds: 30),
  }) : _clientFactory = clientFactory ?? http.Client.new,
       _uuid = uuid ?? const Uuid(),
       _httpClient = (clientFactory ?? http.Client.new)();

  final String baseUrl;
  final HttpClientFactory _clientFactory;
  final Uuid _uuid;
  final Future<void> Function(ApiError error)? onUnauthorized;
  final Duration requestTimeout;

  http.Client _httpClient;
  String? _accessToken;
  int _scopeRevision = 0;

  int get scopeRevision => _scopeRevision;
  String? get accessToken => _accessToken;

  void setAccessToken(String? token) {
    _accessToken = token;
  }

  int rotateScope() {
    _scopeRevision += 1;
    _httpClient.close();
    _httpClient = _clientFactory();
    return _scopeRevision;
  }

  void dispose() {
    _scopeRevision += 1;
    _httpClient.close();
  }

  Uri buildUri(String path, [Map<String, String?>? queryParameters]) {
    final normalizedPath = path.startsWith('/') ? path : '/$path';
    final base = Uri.parse('$baseUrl$normalizedPath');
    if (queryParameters == null || queryParameters.isEmpty) {
      return base;
    }
    final filtered = <String, String>{};
    for (final entry in queryParameters.entries) {
      final value = entry.value;
      if (value != null && value.isNotEmpty) {
        filtered[entry.key] = value;
      }
    }
    if (filtered.isEmpty) {
      return base;
    }
    return base.replace(queryParameters: filtered);
  }

  Future<Map<String, dynamic>> getJson(
    String path, {
    Map<String, String?>? queryParameters,
    bool authenticated = true,
  }) async {
    final decoded = await _sendJsonRequest(
      method: 'GET',
      path: path,
      queryParameters: queryParameters,
      authenticated: authenticated,
    );
    if (decoded is Map<String, dynamic>) {
      return decoded;
    }
    throw const ApiError(
      code: 'ERR-INVALID-RESPONSE',
      message: 'Phản hồi từ máy chủ không đúng định dạng đối tượng JSON.',
    );
  }

  Future<List<Map<String, dynamic>>> getList(
    String path, {
    Map<String, String?>? queryParameters,
  }) async {
    final value = await _sendJsonRequest(
      method: 'GET',
      path: path,
      queryParameters: queryParameters,
      authenticated: true,
    );
    if (value is List && value.every((item) => item is Map<String, dynamic>)) {
      return value.cast<Map<String, dynamic>>();
    }
    throw const ApiError(
      code: 'ERR-INVALID-RESPONSE',
      message: 'Không đọc được danh sách từ máy chủ.',
    );
  }

  Future<Map<String, dynamic>> postJson(
    String path, {
    Duration? timeout,
    Object? body,
    Map<String, String?>? queryParameters,
    String? idempotencyKey,
    bool authenticated = true,
  }) async {
    final decoded = await _sendJsonRequest(
      method: 'POST',
      path: path,
      timeout: timeout,
      body: body,
      queryParameters: queryParameters,
      idempotencyKey: idempotencyKey,
      authenticated: authenticated,
    );
    if (decoded is Map<String, dynamic>) {
      return decoded;
    }
    throw const ApiError(
      code: 'ERR-INVALID-RESPONSE',
      message: 'Phản hồi từ máy chủ không đúng định dạng đối tượng JSON.',
    );
  }

  Future<Map<String, dynamic>> patchJson(
    String path, {
    required Object body,
    Map<String, String?>? queryParameters,
    String? idempotencyKey,
    bool authenticated = true,
  }) async {
    final decoded = await _sendJsonRequest(
      method: 'PATCH',
      path: path,
      body: body,
      queryParameters: queryParameters,
      idempotencyKey: idempotencyKey,
      authenticated: authenticated,
    );
    if (decoded is Map<String, dynamic>) {
      return decoded;
    }
    throw const ApiError(
      code: 'ERR-INVALID-RESPONSE',
      message: 'Phản hồi từ máy chủ không đúng định dạng đối tượng JSON.',
    );
  }

  Future<void> postNoContent(
    String path, {
    Object? body,
    Map<String, String?>? queryParameters,
    String? idempotencyKey,
    bool authenticated = true,
  }) async {
    await _sendJsonRequest(
      method: 'POST',
      path: path,
      body: body,
      queryParameters: queryParameters,
      idempotencyKey: idempotencyKey,
      authenticated: authenticated,
      allowEmptyBody: true,
    );
  }

  Future<Uint8List> getBinary(
    String path, {
    Map<String, String?>? queryParameters,
    bool authenticated = true,
  }) async {
    final capturedRevision = _scopeRevision;
    final correlationId = _uuid.v4();
    final request = _AbortableApiRequest(
      'GET',
      buildUri(path, queryParameters),
    );
    _applyCommonHeaders(
      request.headers,
      correlationId: correlationId,
      authenticated: authenticated,
    );
    final response = await _executeAndReadResponse(
      request,
      capturedRevision: capturedRevision,
      correlationId: correlationId,
      authenticated: authenticated,
    );
    return response.bodyBytes;
  }

  Future<Uint8List> postBinary(
    String path, {
    required Object body,
    Map<String, String?>? queryParameters,
    bool authenticated = true,
  }) async {
    final capturedRevision = _scopeRevision;
    final correlationId = _uuid.v4();
    final request = _AbortableApiRequest(
      'POST',
      buildUri(path, queryParameters),
    );
    _applyCommonHeaders(
      request.headers,
      correlationId: correlationId,
      authenticated: authenticated,
    );
    request.headers['Content-Type'] = 'application/json';
    request.body = jsonEncode(body);
    final response = await _executeAndReadResponse(
      request,
      capturedRevision: capturedRevision,
      correlationId: correlationId,
      authenticated: authenticated,
    );
    return response.bodyBytes;
  }

  Future<Map<String, dynamic>> uploadRawBinary(
    String path, {
    required Uint8List bytes,
    required String contentType,
    required String fileName,
    required String idempotencyKey,
    String? messageCaption,
    String? evidenceStage,
    String? evidenceDescription,
    Map<String, String?>? queryParameters,
  }) async {
    final capturedRevision = _scopeRevision;
    final correlationId = _uuid.v4();
    final request = _AbortableApiRequest(
      'POST',
      buildUri(path, queryParameters),
    );
    _applyCommonHeaders(
      request.headers,
      correlationId: correlationId,
      authenticated: true,
      idempotencyKey: idempotencyKey,
    );
    request.headers['Content-Type'] = contentType;
    request.headers['X-File-Name'] = Uri.encodeComponent(fileName);
    if (evidenceStage != null) {
      request.headers['X-Evidence-Stage'] = evidenceStage;
    }
    if (evidenceDescription != null) {
      request.headers['X-Evidence-Description'] = Uri.encodeComponent(
        evidenceDescription,
      );
    }
    if (messageCaption != null && messageCaption.isNotEmpty) {
      request.headers['X-Message-Caption'] = Uri.encodeComponent(
        messageCaption,
      );
    }
    request.bodyBytes = bytes;

    final response = await _executeAndReadResponse(
      request,
      capturedRevision: capturedRevision,
      correlationId: correlationId,
      authenticated: true,
    );
    final decoded = jsonDecode(utf8.decode(response.bodyBytes));
    if (decoded is Map<String, dynamic>) {
      return decoded;
    }
    throw ApiError(
      code: 'ERR-INVALID-RESPONSE',
      message: 'Phản hồi tải tệp không đúng định dạng.',
      correlationId: correlationId,
    );
  }

  Future<SseConnection> openSseStream({
    required String method,
    required String path,
    Object? body,
    Map<String, String?>? queryParameters,
    void Function()? onRawChunk,
  }) async {
    final capturedRevision = _scopeRevision;
    final correlationId = _uuid.v4();
    final streamClient = _clientFactory();
    final request = http.Request(method, buildUri(path, queryParameters));
    _applyCommonHeaders(
      request.headers,
      correlationId: correlationId,
      authenticated: true,
    );
    request.headers['Accept'] = 'text/event-stream';
    if (body != null) {
      request.headers['Content-Type'] = 'application/json';
      request.body = jsonEncode(body);
    }

    try {
      final streamed = await streamClient.send(request).timeout(requestTimeout);
      if (capturedRevision != _scopeRevision) {
        streamClient.close();
        throw const ScopeCancelledException();
      }
      if (streamed.statusCode < 200 || streamed.statusCode >= 300) {
        final responseBody = await streamed.stream.bytesToString().timeout(
          requestTimeout,
        );
        streamClient.close();
        final error = ApiError.fromHttpResponse(
          statusCode: streamed.statusCode,
          headers: streamed.headers,
          body: responseBody,
          fallbackCorrelationId: correlationId,
        );
        if (error.isUnauthorized && capturedRevision == _scopeRevision) {
          await onUnauthorized?.call(error);
        }
        throw error;
      }
      final parser = SseParser();
      final controller = StreamController<SseFrame>();
      late final StreamSubscription<String> subscription;
      subscription = streamed.stream
          .transform(utf8.decoder)
          .listen(
            (chunk) {
              if (capturedRevision != _scopeRevision) {
                unawaited(subscription.cancel());
                streamClient.close();
                if (!controller.isClosed) {
                  unawaited(controller.close());
                }
                return;
              }
              onRawChunk?.call();
              for (final frame in parser.addChunk(chunk)) {
                if (!controller.isClosed) {
                  controller.add(frame);
                }
              }
            },
            onError: (Object error, StackTrace stackTrace) {
              if (!controller.isClosed) {
                controller.addError(error, stackTrace);
                unawaited(controller.close());
              }
              streamClient.close();
            },
            onDone: () {
              if (!controller.isClosed) {
                unawaited(controller.close());
              }
              streamClient.close();
            },
            cancelOnError: true,
          );
      return SseConnection(
        frames: controller.stream,
        close: () {
          unawaited(subscription.cancel());
          streamClient.close();
          if (!controller.isClosed) {
            unawaited(controller.close());
          }
        },
      );
    } on TimeoutException {
      streamClient.close();
      if (capturedRevision != _scopeRevision) {
        throw const ScopeCancelledException();
      }
      throw _timeoutError(correlationId);
    } catch (_) {
      streamClient.close();
      rethrow;
    }
  }

  Future<Object?> _sendJsonRequest({
    Duration? timeout,
    required String method,
    required String path,
    Object? body,
    Map<String, String?>? queryParameters,
    String? idempotencyKey,
    required bool authenticated,
    bool allowEmptyBody = false,
  }) async {
    final capturedRevision = _scopeRevision;
    final correlationId = _uuid.v4();
    final request = _AbortableApiRequest(
      method,
      buildUri(path, queryParameters),
    );
    _applyCommonHeaders(
      request.headers,
      correlationId: correlationId,
      authenticated: authenticated,
      idempotencyKey: idempotencyKey,
    );
    request.headers['Accept'] = 'application/json';
    if (body != null) {
      request.headers['Content-Type'] = 'application/json';
      request.body = jsonEncode(body);
    }

    final response = await _executeAndReadResponse(
      request,
      capturedRevision: capturedRevision,
      correlationId: correlationId,
      authenticated: authenticated,
      timeout: timeout,
    );
    if (response.statusCode == 204 || response.bodyBytes.isEmpty) {
      if (allowEmptyBody) {
        return null;
      }
      return <String, dynamic>{};
    }
    try {
      return jsonDecode(utf8.decode(response.bodyBytes));
    } catch (_) {
      throw ApiError(
        status: response.statusCode,
        code: 'ERR-INVALID-RESPONSE',
        message: 'Phản hồi JSON từ máy chủ không hợp lệ.',
        correlationId: correlationId,
      );
    }
  }

  Future<http.Response> _executeAndReadResponse(
    _AbortableApiRequest request, {
    Duration? timeout,
    required int capturedRevision,
    required String correlationId,
    required bool authenticated,
  }) async {
    final http.Response response;
    try {
      response = await _httpClient
          .send(request)
          .then(http.Response.fromStream)
          .timeout(timeout ?? requestTimeout);
    } on TimeoutException {
      request.abort();
      if (capturedRevision != _scopeRevision) {
        throw const ScopeCancelledException();
      }
      throw _timeoutError(correlationId);
    } catch (_) {
      if (capturedRevision != _scopeRevision) {
        throw const ScopeCancelledException();
      }
      throw ApiError(
        code: 'ERR-NETWORK',
        message:
            'Không thể kết nối máy chủ GreenCity. Kiểm tra mạng rồi thử lại.',
        correlationId: correlationId,
      );
    }

    if (capturedRevision != _scopeRevision) {
      throw const ScopeCancelledException();
    }

    if (response.statusCode < 200 || response.statusCode >= 300) {
      final error = ApiError.fromHttpResponse(
        statusCode: response.statusCode,
        headers: response.headers,
        body: utf8.decode(response.bodyBytes, allowMalformed: true),
        fallbackCorrelationId: correlationId,
      );
      if (authenticated &&
          error.isUnauthorized &&
          capturedRevision == _scopeRevision) {
        await onUnauthorized?.call(error);
      }
      throw error;
    }

    return response;
  }

  ApiError _timeoutError(String correlationId) => ApiError(
    code: 'ERR-NETWORK-TIMEOUT',
    message: 'Máy chủ GreenCity phản hồi quá chậm. Vui lòng thử lại.',
    correlationId: correlationId,
  );

  void _applyCommonHeaders(
    Map<String, String> headers, {
    required String correlationId,
    required bool authenticated,
    String? idempotencyKey,
  }) {
    headers['X-Correlation-ID'] = correlationId;
    if (authenticated && _accessToken != null && _accessToken!.isNotEmpty) {
      headers['Authorization'] = 'Bearer $_accessToken';
    }
    if (idempotencyKey != null && idempotencyKey.isNotEmpty) {
      headers['Idempotency-Key'] = idempotencyKey;
    }
  }
}

class _AbortableApiRequest extends http.Request with http.Abortable {
  _AbortableApiRequest(super.method, super.url);

  final _abort = Completer<void>();

  @override
  Future<void> get abortTrigger => _abort.future;

  void abort() => _abort.complete();
}

class SseConnection {
  const SseConnection({required this.frames, required this.close});

  final Stream<SseFrame> frames;
  final void Function() close;
}
