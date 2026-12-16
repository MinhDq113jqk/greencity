class SiteSummary {
  const SiteSummary({required this.id, required this.code, required this.name});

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
    final rawSites =
        (json['allowed_sites'] as List<dynamic>? ?? const <dynamic>[])
            .whereType<Map<String, dynamic>>()
            .map(SiteSummary.fromJson)
            .toList(growable: false);
    final rawUnits =
        (json['resident_unit_ids'] as List<dynamic>? ?? const <dynamic>[])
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
