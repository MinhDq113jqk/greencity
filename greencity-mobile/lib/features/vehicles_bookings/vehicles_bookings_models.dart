class PortalResourceItem {
  const PortalResourceItem({
    required this.id,
    required this.kind,
    required this.name,
    required this.status,
    required this.capacity,
    required this.feeVnd,
    required this.depositVnd,
    required this.policy,
    required this.version,
    this.description = '',
  });

  final String id;
  final String kind;
  final String name;
  final String description;
  final String status;
  final int capacity;
  final int feeVnd;
  final int depositVnd;
  final Map<String, dynamic> policy;
  final int version;

  List<String> get allowedVehicleTypes {
    final raw = policy['vehicle_types'];
    if (raw is List<dynamic>) {
      return raw.whereType<String>().toList(growable: false);
    }
    return const <String>['MOTORBIKE', 'CAR', 'BICYCLE'];
  }

  factory PortalResourceItem.fromJson(Map<String, dynamic> json) {
    return PortalResourceItem(
      id: (json['id'] as String?) ?? '',
      kind: (json['kind'] as String?) ?? '',
      name: (json['name'] as String?) ?? '',
      description: (json['description'] as String?) ?? '',
      status: (json['status'] as String?) ?? 'OPEN',
      capacity: (json['capacity'] as int?) ?? 0,
      feeVnd: (json['fee_vnd'] as int?) ?? 0,
      depositVnd: (json['deposit_vnd'] as int?) ?? 0,
      policy: json['policy'] is Map<String, dynamic>
          ? json['policy'] as Map<String, dynamic>
          : const <String, dynamic>{},
      version: (json['version'] as int?) ?? 1,
    );
  }
}

class VehicleRegistrationItem {
  const VehicleRegistrationItem({
    required this.id,
    required this.unitId,
    required this.resourceId,
    required this.plate,
    required this.vehicleType,
    required this.status,
    required this.version,
    this.offerExpiresAt,
  });

  final String id;
  final String unitId;
  final String resourceId;
  final String plate;
  final String vehicleType;
  final String status;
  final int version;
  final DateTime? offerExpiresAt;

  bool get canConfirmOffer => status == 'OFFERED';
  bool get canPause => status == 'ACTIVE';
  bool get canResume => status == 'PAUSED';
  bool get canCancel => status != 'CANCELLED';

  factory VehicleRegistrationItem.fromJson(Map<String, dynamic> json) {
    return VehicleRegistrationItem(
      id: (json['id'] as String?) ?? '',
      unitId: (json['unit_id'] as String?) ?? '',
      resourceId: (json['resource_id'] as String?) ?? '',
      plate: (json['plate'] as String?) ?? '',
      vehicleType: (json['vehicle_type'] as String?) ?? '',
      status: (json['status'] as String?) ?? 'PENDING',
      version: (json['version'] as int?) ?? 1,
      offerExpiresAt: _parseDateTime(json['offer_expires_at']),
    );
  }
}

class ResidentCredentialItem {
  const ResidentCredentialItem({
    required this.id,
    required this.unitId,
    required this.code,
    required this.status,
    required this.version,
    this.vehicleId,
    this.validTo,
    this.syncStatus,
  });

  final String id;
  final String unitId;
  final String? vehicleId;
  final String code;
  final String status;
  final String? validTo;
  final String? syncStatus;
  final int version;

  bool get canReportLost => status != 'REVOKED' && status != 'LOST';

  factory ResidentCredentialItem.fromJson(Map<String, dynamic> json) {
    return ResidentCredentialItem(
      id: (json['id'] as String?) ?? '',
      unitId: (json['unit_id'] as String?) ?? '',
      vehicleId: json['vehicle_id'] as String?,
      code: (json['code'] as String?) ?? '',
      status: (json['status'] as String?) ?? '',
      validTo: json['valid_to'] as String?,
      syncStatus: json['sync_status'] as String?,
      version: (json['version'] as int?) ?? 1,
    );
  }
}

class ResourceClosureItem {
  const ResourceClosureItem({
    required this.id,
    required this.resourceId,
    required this.startsAt,
    required this.endsAt,
    required this.status,
    required this.reason,
  });

  final String id;
  final String resourceId;
  final DateTime startsAt;
  final DateTime endsAt;
  final String status;
  final String reason;

  factory ResourceClosureItem.fromJson(Map<String, dynamic> json) {
    return ResourceClosureItem(
      id: (json['id'] as String?) ?? '',
      resourceId: (json['resource_id'] as String?) ?? '',
      startsAt: _parseDateTime(json['starts_at']) ?? DateTime.now().toUtc(),
      endsAt: _parseDateTime(json['ends_at']) ?? DateTime.now().toUtc(),
      status: (json['status'] as String?) ?? 'SCHEDULED',
      reason: (json['reason'] as String?) ?? '',
    );
  }
}

class FacilityAvailabilityView {
  const FacilityAvailabilityView({
    required this.capacity,
    required this.blocked,
    required this.available,
    required this.resourceVersion,
  });

  final int capacity;
  final bool blocked;
  final int available;
  final int resourceVersion;

  factory FacilityAvailabilityView.fromJson(Map<String, dynamic> json) {
    return FacilityAvailabilityView(
      capacity: (json['capacity'] as int?) ?? 0,
      blocked: json['blocked'] == true,
      available: (json['available'] as int?) ?? 0,
      resourceVersion: (json['resource_version'] as int?) ?? 1,
    );
  }
}

class FacilityBookingItem {
  const FacilityBookingItem({
    required this.id,
    required this.unitId,
    required this.resourceId,
    required this.startsAt,
    required this.endsAt,
    required this.quantity,
    required this.status,
    required this.version,
    this.holdExpiresAt,
  });

  final String id;
  final String unitId;
  final String resourceId;
  final DateTime startsAt;
  final DateTime endsAt;
  final int quantity;
  final String status;
  final DateTime? holdExpiresAt;
  final int version;

  bool get canConfirmDeposit => status == 'AWAITING_DEPOSIT';
  bool get canCancel =>
      status == 'WAITING' || status == 'AWAITING_DEPOSIT' || status == 'CONFIRMED';

  factory FacilityBookingItem.fromJson(Map<String, dynamic> json) {
    return FacilityBookingItem(
      id: (json['id'] as String?) ?? '',
      unitId: (json['unit_id'] as String?) ?? '',
      resourceId: (json['resource_id'] as String?) ?? '',
      startsAt: _parseDateTime(json['starts_at']) ?? DateTime.now().toUtc(),
      endsAt: _parseDateTime(json['ends_at']) ?? DateTime.now().toUtc(),
      quantity: (json['quantity'] as int?) ?? 1,
      status: (json['status'] as String?) ?? 'WAITING',
      holdExpiresAt: _parseDateTime(json['hold_expires_at']),
      version: (json['version'] as int?) ?? 1,
    );
  }
}

DateTime? _parseDateTime(Object? raw) {
  if (raw is String && raw.isNotEmpty) {
    return DateTime.tryParse(raw);
  }
  return null;
}
