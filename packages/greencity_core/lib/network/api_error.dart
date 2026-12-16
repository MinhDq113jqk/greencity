import 'dart:convert';

class ApiError implements Exception {
  const ApiError({
    required this.message,
    this.status = 0,
    this.code = 'ERR-UNKNOWN',
    this.correlationId = '',
    this.retryAfterSeconds,
  });

  final String message;
  final int status;
  final String code;
  final String correlationId;
  final int? retryAfterSeconds;

  bool get isUnauthorized => status == 401;
  bool get isForbidden => status == 403;
  bool get isNotFound => status == 404;
  bool get isConflict => status == 409;
  bool get isRateLimited => status == 429;
  bool get isServiceUnavailable => status == 503;

  String formattedMessage() {
    if (correlationId.isEmpty) {
      return message;
    }
    return '$message (Mã đối chiếu: $correlationId)';
  }

  factory ApiError.fromHttpResponse({
    required int statusCode,
    required Map<String, String> headers,
    required String body,
    String fallbackCorrelationId = '',
  }) {
    String parsedCode = 'ERR-HTTP-$statusCode';
    String parsedMessage = 'Máy chủ không thể xử lý yêu cầu.';
    String parsedCorrelationId =
        _headerCaseInsensitive(headers, 'x-correlation-id') ??
        fallbackCorrelationId;

    final contentType = _headerCaseInsensitive(headers, 'content-type') ?? '';
    if (contentType.toLowerCase().contains('application/json') &&
        body.isNotEmpty) {
      try {
        final decoded = jsonDecode(body);
        if (decoded is Map<String, dynamic>) {
          final detail = decoded['error'];
          if (detail is Map<String, dynamic>) {
            final detailCode = detail['code'];
            final detailMessage = detail['message'];
            final detailCorrelation = detail['correlation_id'];
            if (detailCode is String && detailCode.trim().isNotEmpty) {
              parsedCode = detailCode.trim();
            }
            if (detailMessage is String && detailMessage.trim().isNotEmpty) {
              parsedMessage = detailMessage.trim();
            }
            if (detailCorrelation is String &&
                detailCorrelation.trim().isNotEmpty) {
              parsedCorrelationId = detailCorrelation.trim();
            }
          }
        }
      } catch (_) {}
    }

    int? retryAfter;
    final rawRetryAfter = _headerCaseInsensitive(headers, 'retry-after');
    if (rawRetryAfter != null) {
      final parsed = int.tryParse(rawRetryAfter.trim());
      if (parsed != null && parsed > 0) {
        retryAfter = parsed;
      }
    }

    return ApiError(
      status: statusCode,
      code: parsedCode,
      message: parsedMessage,
      correlationId: parsedCorrelationId,
      retryAfterSeconds: retryAfter,
    );
  }

  static String? _headerCaseInsensitive(
    Map<String, String> headers,
    String key,
  ) {
    final target = key.toLowerCase();
    for (final entry in headers.entries) {
      if (entry.key.toLowerCase() == target) {
        return entry.value;
      }
    }
    return null;
  }

  @override
  String toString() => 'ApiError($status, $code, $correlationId): $message';
}
