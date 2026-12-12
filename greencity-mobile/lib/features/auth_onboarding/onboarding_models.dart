enum AppLinkTarget {
  registerResident,
  residentActivation,
  residentPayment,
}

class ParsedAppLink {
  const ParsedAppLink({
    required this.target,
    this.code,
    this.registrationId,
    this.token,
    this.paymentIntentId,
  });

  final AppLinkTarget target;
  final String? code;
  final String? registrationId;
  final String? token;
  final String? paymentIntentId;

  static ParsedAppLink? parse(String rawUrl) {
    final trimmed = rawUrl.trim();
    if (trimmed.isEmpty) {
      return null;
    }
    final uri = Uri.tryParse(trimmed);
    if (uri == null) {
      return null;
    }

    String effectivePath = uri.path;
    Map<String, String> params = uri.queryParameters;

    if (uri.fragment.isNotEmpty &&
        (effectivePath.isEmpty || effectivePath == '/')) {
      final fragmentUri = Uri.tryParse(uri.fragment);
      if (fragmentUri != null) {
        effectivePath = fragmentUri.path;
        params = fragmentUri.queryParameters;
      }
    }

    if (effectivePath.startsWith('/app/')) {
      effectivePath = effectivePath.substring(4);
    }

    if (effectivePath == '/register-resident') {
      return ParsedAppLink(
        target: AppLinkTarget.registerResident,
        code: params['code'],
      );
    }
    if (effectivePath == '/resident-activation') {
      return ParsedAppLink(
        target: AppLinkTarget.residentActivation,
        registrationId: params['registration'],
        token: params['token'],
      );
    }
    if (effectivePath == '/resident-payment') {
      return ParsedAppLink(
        target: AppLinkTarget.residentPayment,
        paymentIntentId: params['intent'],
      );
    }
    return null;
  }
}

class ResolvedApartmentLink {
  const ResolvedApartmentLink({
    required this.siteCode,
    required this.buildingCode,
    required this.unitNumber,
  });

  final String siteCode;
  final String buildingCode;
  final String unitNumber;

  factory ResolvedApartmentLink.fromJson(Map<String, dynamic> json) {
    return ResolvedApartmentLink(
      siteCode: (json['site_code'] as String?) ?? '',
      buildingCode: (json['building_code'] as String?) ?? '',
      unitNumber: (json['unit_number'] as String?) ?? '',
    );
  }
}

class RegistrationStatusView {
  const RegistrationStatusView({
    required this.id,
    required this.status,
    required this.version,
    required this.nextAction,
    this.username,
    this.decisionReason,
    this.activationDelivery,
    this.trackingCode,
  });

  final String id;
  final String status;
  final int version;
  final String nextAction;
  final String? username;
  final String? decisionReason;
  final String? activationDelivery;
  final String? trackingCode;

  bool get needsSupplement => status == 'WAITING_INFO';

  factory RegistrationStatusView.fromJson(
    Map<String, dynamic> json, {
    String? trackingCode,
  }) {
    return RegistrationStatusView(
      id: (json['id'] as String?) ?? '',
      status: (json['status'] as String?) ?? '',
      version: (json['version'] as int?) ?? 1,
      nextAction: (json['next_action'] as String?) ?? '',
      username: json['username'] as String?,
      decisionReason: json['decision_reason'] as String?,
      activationDelivery: json['activation_delivery'] as String?,
      trackingCode: trackingCode,
    );
  }
}

class OwnerApartmentLink {
  const OwnerApartmentLink({
    required this.code,
    required this.shareUrl,
    this.expiresAt,
  });

  final String code;
  final String shareUrl;
  final DateTime? expiresAt;
}

class OwnerLinkRequestItem {
  const OwnerLinkRequestItem({
    required this.id,
    required this.fullName,
    required this.relationshipType,
    required this.ownerConfirmed,
    required this.version,
  });

  final String id;
  final String fullName;
  final String relationshipType;
  final bool ownerConfirmed;
  final int version;

  factory OwnerLinkRequestItem.fromJson(Map<String, dynamic> json) {
    return OwnerLinkRequestItem(
      id: (json['id'] as String?) ?? '',
      fullName: (json['full_name'] as String?) ?? '',
      relationshipType: (json['relationship_type'] as String?) ?? '',
      ownerConfirmed: json['owner_confirmed'] == true,
      version: (json['version'] as int?) ?? 1,
    );
  }
}
