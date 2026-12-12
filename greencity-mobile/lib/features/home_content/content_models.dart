class PortalContentItem {
  const PortalContentItem({
    required this.id,
    required this.kind,
    required this.status,
    required this.title,
    required this.body,
    required this.publishAt,
    required this.version,
    this.startsAt,
    this.endsAt,
    this.previousId,
    this.documentId,
    this.imageMimeType,
    this.imageAlt,
    this.policy = const <String, dynamic>{},
    this.minutes,
  });

  static const Set<String> alertKinds = <String>{'OUTAGE', 'MAINTENANCE'};
  static const Set<String> newsKinds = <String>{
    'NOTICE',
    'EVENT',
    'SURVEY',
    'VOTE',
    'MEETING',
  };
  static const Set<String> interactiveKinds = <String>{
    'EVENT',
    'SURVEY',
    'VOTE',
  };

  final String id;
  final String kind;
  final String status;
  final String title;
  final String body;
  final DateTime publishAt;
  final int version;
  final DateTime? startsAt;
  final DateTime? endsAt;
  final String? previousId;
  final String? documentId;
  final String? imageMimeType;
  final String? imageAlt;
  final Map<String, dynamic> policy;
  final Map<String, dynamic>? minutes;

  bool get hasCoverImage => imageMimeType != null && imageMimeType!.isNotEmpty;
  bool get isAlert => alertKinds.contains(kind);
  bool get isNews => newsKinds.contains(kind);
  bool get isInteractive => interactiveKinds.contains(kind);
  bool get isGuide => kind == 'GUIDE';
  bool get isMeeting => kind == 'MEETING';

  bool isActiveAt(DateTime now) {
    if (status != 'PUBLISHED') {
      return false;
    }
    if (endsAt != null && !endsAt!.isAfter(now)) {
      return false;
    }
    return true;
  }

  List<String> get responseOptions {
    final raw = policy['options'];
    if (raw is List<dynamic>) {
      return raw.whereType<String>().toList(growable: false);
    }
    return const <String>[];
  }

  int? get eventCapacity {
    final raw = policy['capacity'];
    if (raw is int) {
      return raw;
    }
    return null;
  }

  bool get hasConfirmedVoteRule {
    final raw = policy['confirmed_rule_reference'];
    return raw is String && raw.trim().isNotEmpty;
  }

  factory PortalContentItem.fromJson(Map<String, dynamic> json) {
    return PortalContentItem(
      id: (json['id'] as String?) ?? '',
      kind: (json['kind'] as String?) ?? 'NOTICE',
      status: (json['status'] as String?) ?? '',
      title: (json['title'] as String?) ?? '',
      body: (json['body'] as String?) ?? '',
      publishAt: _parseDateTime(json['publish_at']) ?? DateTime.now().toUtc(),
      startsAt: _parseDateTime(json['starts_at']),
      endsAt: _parseDateTime(json['ends_at']),
      version: (json['version'] as int?) ?? 1,
      previousId: json['previous_id'] as String?,
      documentId: json['document_id'] as String?,
      imageMimeType: json['image_mime_type'] as String?,
      imageAlt: json['image_alt'] as String?,
      policy: json['policy'] is Map<String, dynamic>
          ? json['policy'] as Map<String, dynamic>
          : const <String, dynamic>{},
      minutes: json['minutes'] is Map<String, dynamic>
          ? json['minutes'] as Map<String, dynamic>
          : null,
    );
  }
}

class CommunityResponseItem {
  const CommunityResponseItem({
    required this.id,
    required this.answer,
    required this.quantity,
    required this.createdAt,
    this.surveyComment,
  });

  final String id;
  final String answer;
  final int quantity;
  final DateTime? createdAt;
  final String? surveyComment;

  factory CommunityResponseItem.fromJson(Map<String, dynamic> json) {
    return CommunityResponseItem(
      id: (json['id'] as String?) ?? '',
      answer: (json['answer'] as String?) ?? '',
      quantity: (json['quantity'] as int?) ?? 1,
      createdAt: _parseDateTime(json['created_at']),
      surveyComment: json['survey_comment'] as String?,
    );
  }
}

class CommunityResultsSummary {
  const CommunityResultsSummary({
    required this.items,
    required this.totals,
  });

  final List<CommunityResponseItem> items;
  final Map<String, int> totals;

  factory CommunityResultsSummary.fromJson(Map<String, dynamic> json) {
    final rawItems = (json['items'] as List<dynamic>? ?? const <dynamic>[])
        .whereType<Map<String, dynamic>>()
        .map(CommunityResponseItem.fromJson)
        .toList(growable: false);
    final rawTotals = json['totals'] as Map<String, dynamic>? ?? const <String, dynamic>{};
    final totals = <String, int>{};
    for (final entry in rawTotals.entries) {
      if (entry.value is int) {
        totals[entry.key] = entry.value as int;
      }
    }
    return CommunityResultsSummary(items: rawItems, totals: totals);
  }
}

class PaymentReminderItem {
  const PaymentReminderItem({
    required this.unitId,
    required this.outstandingVnd,
  });

  final String unitId;
  final int outstandingVnd;

  factory PaymentReminderItem.fromJson(Map<String, dynamic> json) {
    return PaymentReminderItem(
      unitId: (json['unit_id'] as String?) ?? '',
      outstandingVnd: (json['outstanding_vnd'] as int?) ?? 0,
    );
  }
}

class ResidentOperationRecord {
  const ResidentOperationRecord({
    required this.id,
    required this.kind,
    required this.status,
    required this.title,
    required this.version,
    required this.data,
    this.createdAt,
  });

  final String id;
  final String kind;
  final String status;
  final String title;
  final int version;
  final Map<String, dynamic> data;
  final DateTime? createdAt;

  bool get isVisitorOrContractor => kind == 'VISITOR' || kind == 'CONTRACTOR';
  bool get isViolation => kind == 'VIOLATION';
  bool get canHostConfirm => isVisitorOrContractor && status == 'APPROVED';
  bool get canExplainOrAppeal =>
      isViolation &&
      const <String>{'APPROVED', 'EXPLAINED', 'APPEALED', 'DECIDED'}.contains(status);

  factory ResidentOperationRecord.fromJson(Map<String, dynamic> json) {
    return ResidentOperationRecord(
      id: (json['id'] as String?) ?? '',
      kind: (json['kind'] as String?) ?? '',
      status: (json['status'] as String?) ?? '',
      title: (json['title'] as String?) ?? '',
      version: (json['version'] as int?) ?? 1,
      data: json['data'] is Map<String, dynamic>
          ? json['data'] as Map<String, dynamic>
          : const <String, dynamic>{},
      createdAt: _parseDateTime(json['created_at']),
    );
  }
}

DateTime? _parseDateTime(Object? raw) {
  if (raw is String && raw.isNotEmpty) {
    return DateTime.tryParse(raw);
  }
  return null;
}
