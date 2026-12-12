class DossierKindSpec {
  const DossierKindSpec({
    required this.kind,
    required this.ownerOnly,
    required this.requiresValidTo,
    required this.forbidsValidTo,
    required this.isPropertyWorkflow,
  });

  final String kind;
  final bool ownerOnly;
  final bool requiresValidTo;
  final bool forbidsValidTo;
  final bool isPropertyWorkflow;

  static const List<DossierKindSpec> allResidentSupported = <DossierKindSpec>[
    DossierKindSpec(
      kind: 'PROFILE_CHANGE',
      ownerOnly: false,
      requiresValidTo: false,
      forbidsValidTo: false,
      isPropertyWorkflow: false,
    ),
    DossierKindSpec(
      kind: 'MOVE_IN',
      ownerOnly: true,
      requiresValidTo: false,
      forbidsValidTo: false,
      isPropertyWorkflow: false,
    ),
    DossierKindSpec(
      kind: 'MOVE_OUT',
      ownerOnly: false,
      requiresValidTo: false,
      forbidsValidTo: false,
      isPropertyWorkflow: false,
    ),
    DossierKindSpec(
      kind: 'ABSENCE',
      ownerOnly: false,
      requiresValidTo: false,
      forbidsValidTo: false,
      isPropertyWorkflow: false,
    ),
    DossierKindSpec(
      kind: 'RETURN',
      ownerOnly: false,
      requiresValidTo: false,
      forbidsValidTo: false,
      isPropertyWorkflow: false,
    ),
    DossierKindSpec(
      kind: 'DELEGATION',
      ownerOnly: true,
      requiresValidTo: true,
      forbidsValidTo: false,
      isPropertyWorkflow: false,
    ),
    DossierKindSpec(
      kind: 'TRANSFER',
      ownerOnly: true,
      requiresValidTo: false,
      forbidsValidTo: true,
      isPropertyWorkflow: false,
    ),
    DossierKindSpec(
      kind: 'RENOVATION',
      ownerOnly: true,
      requiresValidTo: true,
      forbidsValidTo: false,
      isPropertyWorkflow: false,
    ),
    DossierKindSpec(
      kind: 'LEASE',
      ownerOnly: true,
      requiresValidTo: true,
      forbidsValidTo: false,
      isPropertyWorkflow: true,
    ),
    DossierKindSpec(
      kind: 'LEASE_RENEW',
      ownerOnly: true,
      requiresValidTo: true,
      forbidsValidTo: false,
      isPropertyWorkflow: true,
    ),
    DossierKindSpec(
      kind: 'LEASE_AMEND',
      ownerOnly: true,
      requiresValidTo: true,
      forbidsValidTo: false,
      isPropertyWorkflow: true,
    ),
    DossierKindSpec(
      kind: 'LEASE_TERMINATE',
      ownerOnly: true,
      requiresValidTo: false,
      forbidsValidTo: false,
      isPropertyWorkflow: true,
    ),
    DossierKindSpec(
      kind: 'LIABILITY_CHANGE',
      ownerOnly: true,
      requiresValidTo: false,
      forbidsValidTo: false,
      isPropertyWorkflow: true,
    ),
    DossierKindSpec(
      kind: 'UNIT_PROFILE',
      ownerOnly: true,
      requiresValidTo: false,
      forbidsValidTo: false,
      isPropertyWorkflow: true,
    ),
    DossierKindSpec(
      kind: 'UNIT_STATUS',
      ownerOnly: true,
      requiresValidTo: false,
      forbidsValidTo: false,
      isPropertyWorkflow: true,
    ),
  ];

  static DossierKindSpec byKind(String kind) {
    for (final spec in allResidentSupported) {
      if (spec.kind == kind) {
        return spec;
      }
    }
    return allResidentSupported.first;
  }
}

class DossierEventItem {
  const DossierEventItem({
    required this.id,
    required this.action,
    required this.message,
    required this.createdAt,
  });

  final String id;
  final String action;
  final String message;
  final DateTime createdAt;

  factory DossierEventItem.fromJson(Map<String, dynamic> json) {
    return DossierEventItem(
      id: (json['id'] as String?) ?? '',
      action: (json['action'] as String?) ?? '',
      message: (json['message'] as String?) ?? '',
      createdAt: _parseDateTime(json['created_at']) ?? DateTime.now().toUtc(),
    );
  }
}

class PortalDossierItem {
  const PortalDossierItem({
    required this.id,
    required this.unitId,
    required this.kind,
    required this.status,
    required this.title,
    required this.version,
    required this.validFrom,
    required this.data,
    required this.createdAt,
    this.validTo,
    this.decisionReason,
    this.history = const <DossierEventItem>[],
  });

  final String id;
  final String unitId;
  final String kind;
  final String status;
  final String title;
  final int version;
  final String validFrom;
  final String? validTo;
  final Map<String, dynamic> data;
  final String? decisionReason;
  final DateTime createdAt;
  final List<DossierEventItem> history;

  bool get canAttachEvidence => status == 'SUBMITTED' || status == 'WAITING_INFO';
  bool get canCancel => status == 'SUBMITTED' || status == 'WAITING_INFO';
  bool get canSupplement => status == 'WAITING_INFO';

  factory PortalDossierItem.fromJson(Map<String, dynamic> json) {
    final historyRaw = json['history'] as List<dynamic>? ?? const <dynamic>[];
    return PortalDossierItem(
      id: (json['id'] as String?) ?? '',
      unitId: (json['unit_id'] as String?) ?? '',
      kind: (json['kind'] as String?) ?? '',
      status: (json['status'] as String?) ?? 'SUBMITTED',
      title: (json['title'] as String?) ?? '',
      version: (json['version'] as int?) ?? 1,
      validFrom: (json['valid_from'] as String?) ?? '',
      validTo: json['valid_to'] as String?,
      data: json['data'] is Map<String, dynamic>
          ? json['data'] as Map<String, dynamic>
          : const <String, dynamic>{},
      decisionReason: json['decision_reason'] as String?,
      createdAt: _parseDateTime(json['created_at']) ?? DateTime.now().toUtc(),
      history: historyRaw
          .whereType<Map<String, dynamic>>()
          .map(DossierEventItem.fromJson)
          .toList(growable: false),
    );
  }
}

class LeaseContractItem {
  const LeaseContractItem({
    required this.id,
    required this.unitId,
    required this.reference,
    required this.status,
    required this.validFrom,
    required this.validTo,
    this.terminatedOn,
  });

  final String id;
  final String unitId;
  final String reference;
  final String status;
  final String validFrom;
  final String validTo;
  final String? terminatedOn;

  factory LeaseContractItem.fromJson(Map<String, dynamic> json) {
    return LeaseContractItem(
      id: (json['id'] as String?) ?? '',
      unitId: (json['unit_id'] as String?) ?? '',
      reference: (json['reference'] as String?) ?? '',
      status: (json['status'] as String?) ?? '',
      validFrom: (json['valid_from'] as String?) ?? '',
      validTo: (json['valid_to'] as String?) ?? '',
      terminatedOn: json['terminated_on'] as String?,
    );
  }
}

class UnitHistoryBundle {
  const UnitHistoryBundle({
    required this.unit,
    required this.profiles,
    required this.leases,
    required this.liabilities,
    required this.relationships,
    required this.events,
  });

  static const UnitHistoryBundle empty = UnitHistoryBundle(
    unit: <String, dynamic>{},
    profiles: <Map<String, dynamic>>[],
    leases: <LeaseContractItem>[],
    liabilities: <Map<String, dynamic>>[],
    relationships: <Map<String, dynamic>>[],
    events: <DossierEventItem>[],
  );

  final Map<String, dynamic> unit;
  final List<Map<String, dynamic>> profiles;
  final List<LeaseContractItem> leases;
  final List<Map<String, dynamic>> liabilities;
  final List<Map<String, dynamic>> relationships;
  final List<DossierEventItem> events;

  factory UnitHistoryBundle.fromJson(Map<String, dynamic> json) {
    return UnitHistoryBundle(
      unit: json['unit'] is Map<String, dynamic>
          ? json['unit'] as Map<String, dynamic>
          : const <String, dynamic>{},
      profiles: (json['profiles'] as List<dynamic>? ?? const <dynamic>[])
          .whereType<Map<String, dynamic>>()
          .toList(growable: false),
      leases: (json['leases'] as List<dynamic>? ?? const <dynamic>[])
          .whereType<Map<String, dynamic>>()
          .map(LeaseContractItem.fromJson)
          .toList(growable: false),
      liabilities: (json['liabilities'] as List<dynamic>? ?? const <dynamic>[])
          .whereType<Map<String, dynamic>>()
          .toList(growable: false),
      relationships:
          (json['relationships'] as List<dynamic>? ?? const <dynamic>[])
              .whereType<Map<String, dynamic>>()
              .toList(growable: false),
      events: (json['events'] as List<dynamic>? ?? const <dynamic>[])
          .whereType<Map<String, dynamic>>()
          .map(DossierEventItem.fromJson)
          .toList(growable: false),
    );
  }
}

class ResidentDocumentItem {
  const ResidentDocumentItem({
    required this.id,
    required this.title,
    required this.originalName,
    required this.mimeType,
    required this.sizeBytes,
    required this.contentVersion,
    required this.createdAt,
    this.unitId,
    this.dossierId,
    this.replacesId,
    this.verificationStatus,
    this.quarantined = false,
  });

  final String id;
  final String title;
  final String originalName;
  final String mimeType;
  final int sizeBytes;
  final int contentVersion;
  final DateTime createdAt;
  final String? unitId;
  final String? dossierId;
  final String? replacesId;
  final String? verificationStatus;
  final bool quarantined;

  factory ResidentDocumentItem.fromJson(Map<String, dynamic> json) {
    return ResidentDocumentItem(
      id: (json['id'] as String?) ?? '',
      title: (json['title'] as String?) ?? '',
      originalName: (json['original_name'] as String?) ?? '',
      mimeType: (json['mime_type'] as String?) ?? 'application/pdf',
      sizeBytes: (json['size_bytes'] as int?) ?? 0,
      contentVersion: (json['content_version'] as int?) ?? 1,
      createdAt: _parseDateTime(json['created_at']) ?? DateTime.now().toUtc(),
      unitId: json['unit_id'] as String?,
      dossierId: json['dossier_id'] as String?,
      replacesId: json['replaces_id'] as String?,
      verificationStatus: json['verification_status'] as String?,
      quarantined: json['quarantined'] == true,
    );
  }
}

DateTime? _parseDateTime(Object? raw) {
  if (raw is String && raw.isNotEmpty) {
    return DateTime.tryParse(raw);
  }
  return null;
}
