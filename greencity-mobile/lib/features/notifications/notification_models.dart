class ResidentNotificationItem {
  const ResidentNotificationItem({
    required this.id,
    required this.templateCode,
    required this.templateSnapshot,
    required this.deliveryStatus,
    required this.correlationId,
    required this.createdAt,
    this.deliveredAt,
    this.readAt,
    this.acknowledgedAt,
  });

  final String id;
  final String templateCode;
  final Map<String, dynamic> templateSnapshot;
  final String deliveryStatus;
  final String correlationId;
  final DateTime createdAt;
  final DateTime? deliveredAt;
  final DateTime? readAt;
  final DateTime? acknowledgedAt;

  bool get isUnread => readAt == null;
  bool get requiresAck => templateSnapshot['requires_ack'] == true;
  bool get isAcknowledged => acknowledgedAt != null;

  String get title {
    final raw = templateSnapshot['title'];
    if (raw is String && raw.trim().isNotEmpty) {
      return raw.trim();
    }
    return 'Thông báo hệ thống';
  }

  String get body {
    for (final key in const <String>['body', 'detail', 'message']) {
      final raw = templateSnapshot[key];
      if (raw is String && raw.trim().isNotEmpty) {
        return raw.trim();
      }
    }
    return '';
  }

  String? get linkedServiceRequestId {
    for (final key in const <String>['service_request_id', 'request_id']) {
      final raw = templateSnapshot[key];
      if (raw is String && raw.trim().isNotEmpty) {
        return raw.trim();
      }
    }
    return null;
  }

  String? get linkedResourceCode {
    final raw = templateSnapshot['code'];
    if (raw is String && raw.trim().isNotEmpty) {
      return raw.trim();
    }
    return null;
  }

  ResidentNotificationItem copyWith({
    DateTime? readAt,
    DateTime? acknowledgedAt,
  }) {
    return ResidentNotificationItem(
      id: id,
      templateCode: templateCode,
      templateSnapshot: templateSnapshot,
      deliveryStatus: deliveryStatus,
      correlationId: correlationId,
      createdAt: createdAt,
      deliveredAt: deliveredAt,
      readAt: readAt ?? this.readAt,
      acknowledgedAt: acknowledgedAt ?? this.acknowledgedAt,
    );
  }

  factory ResidentNotificationItem.fromJson(Map<String, dynamic> json) {
    final snapshot = json['template_snapshot'];
    return ResidentNotificationItem(
      id: (json['id'] as String?) ?? '',
      templateCode: (json['template_code'] as String?) ?? '',
      templateSnapshot: snapshot is Map<String, dynamic>
          ? snapshot
          : const <String, dynamic>{},
      deliveryStatus: (json['delivery_status'] as String?) ?? '',
      correlationId: (json['correlation_id'] as String?) ?? '',
      createdAt: _parseTimestamp(json['created_at']) ?? DateTime.now().toUtc(),
      deliveredAt: _parseTimestamp(json['delivered_at']),
      readAt: _parseTimestamp(json['read_at']),
      acknowledgedAt: _parseTimestamp(json['acknowledged_at']),
    );
  }

  static DateTime? _parseTimestamp(Object? value) {
    if (value is String && value.isNotEmpty) {
      return DateTime.tryParse(value);
    }
    return null;
  }
}
