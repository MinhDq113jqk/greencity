import 'package:greencity_core/auth/auth_models.dart';

export 'package:greencity_core/auth/auth_models.dart';

extension ResidentRolePolicy on UserInfo {
  bool get isResidentPortalEligible =>
      roles.contains('resident') &&
      residentPersonId != null &&
      residentPersonId!.isNotEmpty;

  bool get isMerchantOnly => roles.contains('merchant') && !isResidentPortalEligible;
}

class PortalUnitAccess {
  const PortalUnitAccess({
    required this.unitId,
    required this.unitNumber,
    required this.buildingId,
    required this.buildingCode,
    required this.buildingName,
    required this.relationshipType,
    required this.residencyType,
    required this.isFeePayer,
    required this.permissions,
  });

  final String unitId;
  final String unitNumber;
  final String buildingId;
  final String buildingCode;
  final String buildingName;
  final String relationshipType;
  final String residencyType;
  final bool isFeePayer;
  final List<String> permissions;

  bool get isOwner => relationshipType == 'owner';

  String get displayLabel {
    final prefix = buildingCode.isNotEmpty ? buildingCode : buildingName;
    if (prefix.isEmpty) {
      return unitNumber;
    }
    return '$prefix · $unitNumber';
  }

  factory PortalUnitAccess.fromJson(Map<String, dynamic> json) {
    final rawPermissions = (json['permissions'] as List<dynamic>? ?? const <dynamic>[])
        .whereType<String>()
        .toList(growable: false);
    return PortalUnitAccess(
      unitId: (json['unit_id'] as String?) ?? (json['id'] as String?) ?? '',
      unitNumber: (json['unit_number'] as String?) ?? '',
      buildingId: (json['building_id'] as String?) ?? '',
      buildingCode: (json['building_code'] as String?) ?? '',
      buildingName: (json['building_name'] as String?) ?? '',
      relationshipType: (json['relationship_type'] as String?) ?? '',
      residencyType: (json['residency_type'] as String?) ?? '',
      isFeePayer: (json['is_fee_payer'] as bool?) ?? false,
      permissions: rawPermissions,
    );
  }
}

class PortalProfile {
  const PortalProfile({
    required this.fullName,
    required this.phoneMasked,
    required this.emailMasked,
    required this.units,
  });

  final String fullName;
  final String phoneMasked;
  final String emailMasked;
  final List<PortalUnitAccess> units;

  factory PortalProfile.fromJson(Map<String, dynamic> json) {
    final person = json['person'] as Map<String, dynamic>? ?? const <String, dynamic>{};
    final rawUnits = (json['units'] as List<dynamic>? ?? const <dynamic>[])
        .whereType<Map<String, dynamic>>()
        .map(PortalUnitAccess.fromJson)
        .toList(growable: false);
    return PortalProfile(
      fullName: (person['full_name'] as String?) ?? (json['full_name'] as String?) ?? '',
      phoneMasked: (person['phone_masked'] as String?) ?? '',
      emailMasked: (person['email_masked'] as String?) ?? '',
      units: rawUnits,
    );
  }
}
