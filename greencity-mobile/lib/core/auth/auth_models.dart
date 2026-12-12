class SiteSummary {
  const SiteSummary({
    required this.id,
    required this.code,
    required this.name,
  });

  final String id;
  final String code;
  final String name;

  factory SiteSummary.fromJson(Map<String, dynamic> json) {
    return SiteSummary(
      id: (json['id'] as String?) ?? '',
      code: (json['code'] as String?) ?? '',
      name: (json['name'] as String?) ?? '',
    );
  }
}

class UserInfo {
  const UserInfo({
    required this.accountId,
    required this.tenantId,
    required this.username,
    required this.fullName,
    required this.roles,
    required this.activeSiteId,
    required this.allowedSites,
    required this.residentPersonId,
    required this.residentUnitIds,
    required this.mustChangePassword,
  });

  final String accountId;
  final String tenantId;
  final String username;
  final String fullName;
  final List<String> roles;
  final String? activeSiteId;
  final List<SiteSummary> allowedSites;
  final String? residentPersonId;
  final List<String> residentUnitIds;
  final bool mustChangePassword;

  bool get isResidentPortalEligible =>
      roles.contains('resident') &&
      residentPersonId != null &&
      residentPersonId!.isNotEmpty;

  bool get isMerchantOnly => roles.contains('merchant') && !isResidentPortalEligible;

  SiteSummary? get activeSite {
    if (activeSiteId == null) {
      return allowedSites.isEmpty ? null : allowedSites.first;
    }
    for (final site in allowedSites) {
      if (site.id == activeSiteId) {
        return site;
      }
    }
    return allowedSites.isEmpty ? null : allowedSites.first;
  }

  factory UserInfo.fromJson(Map<String, dynamic> json) {
    final rawRoles = (json['roles'] as List<dynamic>? ?? const <dynamic>[])
        .whereType<String>()
        .toList(growable: false);
    final rawSites = (json['allowed_sites'] as List<dynamic>? ?? const <dynamic>[])
        .whereType<Map<String, dynamic>>()
        .map(SiteSummary.fromJson)
        .toList(growable: false);
    final rawUnits = (json['resident_unit_ids'] as List<dynamic>? ?? const <dynamic>[])
        .whereType<String>()
        .toList(growable: false);

    return UserInfo(
      accountId: (json['account_id'] as String?) ?? '',
      tenantId: (json['tenant_id'] as String?) ?? '',
      username: (json['username'] as String?) ?? '',
      fullName: (json['full_name'] as String?) ?? '',
      roles: rawRoles,
      activeSiteId: json['active_site_id'] as String?,
      allowedSites: rawSites,
      residentPersonId: json['resident_person_id'] as String?,
      residentUnitIds: rawUnits,
      mustChangePassword: (json['must_change_password'] as bool?) ?? false,
    );
  }
}

class LoginResponse {
  const LoginResponse({
    required this.accessToken,
    required this.tokenType,
    required this.user,
  });

  final String accessToken;
  final String tokenType;
  final UserInfo user;

  factory LoginResponse.fromJson(Map<String, dynamic> json) {
    final rawUser = json['user'];
    return LoginResponse(
      accessToken: (json['access_token'] as String?) ?? '',
      tokenType: (json['token_type'] as String?) ?? 'Bearer',
      user: UserInfo.fromJson(
        rawUser is Map<String, dynamic> ? rawUser : const <String, dynamic>{},
      ),
    );
  }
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
