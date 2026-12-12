import 'package:flutter/foundation.dart';
import 'package:uuid/uuid.dart';

import '../../core/network/api_client.dart';
import '../../core/network/api_error.dart';
import 'onboarding_models.dart';

class OnboardingController extends ChangeNotifier {
  OnboardingController({
    required this.apiClient,
    required this.portalPublicUrl,
  });

  static const Uuid _uuid = Uuid();

  final GreenCityApiClient apiClient;
  final String portalPublicUrl;

  bool _busy = false;
  ApiError? _lastError;
  String? _successMessage;
  RegistrationStatusView? _lastRegistration;
  OwnerApartmentLink? _issuedLink;
  List<OwnerLinkRequestItem> _ownerRequests = const <OwnerLinkRequestItem>[];
  bool _disposed = false;

  bool get busy => _busy;
  ApiError? get lastError => _lastError;
  String? get successMessage => _successMessage;
  RegistrationStatusView? get lastRegistration => _lastRegistration;
  OwnerApartmentLink? get issuedLink => _issuedLink;
  List<OwnerLinkRequestItem> get ownerRequests => _ownerRequests;

  String generateTrackingCode() {
    final first = _uuid.v4().replaceAll('-', '');
    final second = _uuid.v4().replaceAll('-', '').substring(0, 8);
    return '$first$second';
  }

  void clearFeedback() {
    _lastError = null;
    _successMessage = null;
    _safeNotify();
  }

  void resetForScopeChange() {
    _issuedLink = null;
    _ownerRequests = const <OwnerLinkRequestItem>[];
    _lastError = null;
    _successMessage = null;
    _safeNotify();
  }

  Future<ResolvedApartmentLink?> resolveApartmentLink(String code) async {
    _setBusy(true);
    try {
      final raw = await apiClient.postJson(
        '/portal/resident-registrations/apartment-links/resolve',
        authenticated: false,
        body: <String, String>{'code': code.trim()},
      );
      return ResolvedApartmentLink.fromJson(raw);
    } on ApiError catch (error) {
      _lastError = error;
      return null;
    } finally {
      _setBusy(false);
    }
  }

  Future<RegistrationStatusView?> submitRegistration({
    required String siteCode,
    required String buildingCode,
    required String unitNumber,
    required String relationshipType,
    required String residencyType,
    required String fullName,
    required String birthDate,
    required String identityType,
    required String identityNumber,
    required String phone,
    String? email,
    String? trackingCode,
  }) async {
    _setBusy(true);
    final secretTracking = (trackingCode != null && trackingCode.trim().length >= 32)
        ? trackingCode.trim()
        : generateTrackingCode();
    final trimmedEmail = email?.trim();
    try {
      final raw = await apiClient.postJson(
        '/portal/resident-registrations',
        authenticated: false,
        body: <String, Object>{
          'site_code': siteCode.trim(),
          'building_code': buildingCode.trim(),
          'unit_number': unitNumber.trim(),
          'relationship_type': relationshipType,
          'residency_type': residencyType,
          'tracking_code': secretTracking,
          'full_name': fullName.trim(),
          'birth_date': birthDate.trim(),
          'identity_type': identityType,
          'identity_number': identityNumber.trim(),
          'phone': phone.trim(),
          if (trimmedEmail != null && trimmedEmail.isNotEmpty)
            'email': trimmedEmail,
        },
      );
      _lastRegistration = RegistrationStatusView.fromJson(
        raw,
        trackingCode: secretTracking,
      );
      return _lastRegistration;
    } on ApiError catch (error) {
      _lastError = error;
      return null;
    } finally {
      _setBusy(false);
    }
  }

  Future<RegistrationStatusView?> trackRegistration({
    required String registrationId,
    required String trackingCode,
  }) async {
    _setBusy(true);
    try {
      final raw = await apiClient.postJson(
        '/portal/resident-registrations/${registrationId.trim()}/status',
        authenticated: false,
        body: <String, String>{'tracking_code': trackingCode.trim()},
      );
      _lastRegistration = RegistrationStatusView.fromJson(
        raw,
        trackingCode: trackingCode.trim(),
      );
      return _lastRegistration;
    } on ApiError catch (error) {
      _lastError = error;
      return null;
    } finally {
      _setBusy(false);
    }
  }

  Future<RegistrationStatusView?> supplementRegistration({
    required String registrationId,
    required String trackingCode,
    required int expectedVersion,
    required String note,
  }) async {
    _setBusy(true);
    try {
      final raw = await apiClient.postJson(
        '/portal/resident-registrations/${registrationId.trim()}/supplement',
        authenticated: false,
        body: <String, Object>{
          'tracking_code': trackingCode.trim(),
          'expected_version': expectedVersion,
          'note': note.trim(),
        },
      );
      _lastRegistration = RegistrationStatusView.fromJson(
        raw,
        trackingCode: trackingCode.trim(),
      );
      _successMessage = 'Đã gửi bổ sung hồ sơ đăng ký.';
      return _lastRegistration;
    } on ApiError catch (error) {
      _lastError = error;
      return null;
    } finally {
      _setBusy(false);
    }
  }

  Future<RegistrationStatusView?> activateRegistration({
    required String registrationId,
    required String token,
    required String password,
  }) async {
    _setBusy(true);
    try {
      final raw = await apiClient.postJson(
        '/portal/resident-registrations/${registrationId.trim()}/activate',
        authenticated: false,
        body: <String, String>{
          'token': token.trim(),
          'password': password,
        },
      );
      _lastRegistration = RegistrationStatusView.fromJson(raw);
      final username = _lastRegistration?.username ?? '';
      _successMessage = username.isNotEmpty
          ? 'Đã kích hoạt tài khoản thành công. Tên đăng nhập: $username'
          : 'Đã kích hoạt tài khoản cư dân thành công.';
      return _lastRegistration;
    } on ApiError catch (error) {
      _lastError = error;
      return null;
    } finally {
      _setBusy(false);
    }
  }

  Future<bool> acceptInvitation({
    required String invitationId,
    required String token,
    required String password,
  }) async {
    _setBusy(true);
    try {
      final raw = await apiClient.postJson(
        '/portal/invitations/${invitationId.trim()}/accept',
        authenticated: false,
        body: <String, String>{
          'token': token.trim(),
          'password': password,
        },
      );
      _successMessage =
          (raw['message'] as String?) ?? 'Đã kích hoạt tài khoản lời mời thành công.';
      return true;
    } on ApiError catch (error) {
      _lastError = error;
      return false;
    } finally {
      _setBusy(false);
    }
  }

  Future<bool> requestRecovery(String username) async {
    _setBusy(true);
    try {
      final raw = await apiClient.postJson(
        '/auth/recovery/request',
        authenticated: false,
        body: <String, String>{'username': username.trim()},
      );
      _successMessage = (raw['message'] as String?) ??
          'Yêu cầu khôi phục đã được tiếp nhận.';
      return true;
    } on ApiError catch (error) {
      _lastError = error;
      return false;
    } finally {
      _setBusy(false);
    }
  }

  Future<bool> completeRecovery({
    required String requestId,
    required String token,
    required String newPassword,
  }) async {
    _setBusy(true);
    try {
      final raw = await apiClient.postJson(
        '/auth/recovery/complete',
        authenticated: false,
        body: <String, String>{
          'request_id': requestId.trim(),
          'token': token.trim(),
          'new_password': newPassword,
        },
      );
      _successMessage = (raw['message'] as String?) ??
          'Đã khôi phục mật khẩu thành công. Hãy đăng nhập lại.';
      return true;
    } on ApiError catch (error) {
      _lastError = error;
      return false;
    } finally {
      _setBusy(false);
    }
  }

  Future<RegistrationStatusView?> submitExistingResidentLink({
    required String siteCode,
    required String buildingCode,
    required String unitNumber,
    required String relationshipType,
    required String residencyType,
  }) async {
    _setBusy(true);
    final secretTracking = generateTrackingCode();
    try {
      final raw = await apiClient.postJson(
        '/portal/resident-registrations/link',
        body: <String, String>{
          'site_code': siteCode.trim(),
          'building_code': buildingCode.trim(),
          'unit_number': unitNumber.trim(),
          'relationship_type': relationshipType,
          'residency_type': residencyType,
          'tracking_code': secretTracking,
        },
      );
      _lastRegistration = RegistrationStatusView.fromJson(
        raw,
        trackingCode: secretTracking,
      );
      _successMessage = 'Đã gửi đề nghị liên kết căn hộ mới.';
      return _lastRegistration;
    } on ScopeCancelledException {
      return null;
    } on ApiError catch (error) {
      _lastError = error;
      return null;
    } finally {
      _setBusy(false);
    }
  }

  Future<OwnerApartmentLink?> issueOwnerApartmentLink(String unitId) async {
    _setBusy(true);
    try {
      final raw = await apiClient.postJson(
        '/portal/resident-registrations/owner/apartment-links',
        body: <String, String>{'unit_id': unitId},
      );
      final code = (raw['code'] as String?) ?? '';
      final expiresRaw = raw['expires_at'];
      final shareUrl =
          '$portalPublicUrl/app/register-resident?code=${Uri.encodeQueryComponent(code)}';
      _issuedLink = OwnerApartmentLink(
        code: code,
        shareUrl: shareUrl,
        expiresAt: expiresRaw is String ? DateTime.tryParse(expiresRaw) : null,
      );
      return _issuedLink;
    } on ScopeCancelledException {
      return null;
    } on ApiError catch (error) {
      _lastError = error;
      return null;
    } finally {
      _setBusy(false);
    }
  }

  Future<void> loadOwnerRequests(String unitId) async {
    _setBusy(true);
    try {
      final raw = await apiClient.getJson(
        '/portal/resident-registrations/owner',
        queryParameters: <String, String?>{'unit_id': unitId},
      );
      _ownerRequests = (raw['items'] as List<dynamic>? ?? const <dynamic>[])
          .whereType<Map<String, dynamic>>()
          .map(OwnerLinkRequestItem.fromJson)
          .toList(growable: false);
    } on ScopeCancelledException {
      return;
    } on ApiError catch (error) {
      _lastError = error;
    } finally {
      _setBusy(false);
    }
  }

  Future<bool> confirmOwnerRequest({
    required String registrationId,
    required String unitId,
  }) async {
    _setBusy(true);
    try {
      await apiClient.postJson(
        '/portal/resident-registrations/owner/$registrationId/confirm',
      );
      await loadOwnerRequests(unitId);
      _successMessage = 'Đã xác nhận yêu cầu liên kết căn hộ.';
      return true;
    } on ScopeCancelledException {
      return false;
    } on ApiError catch (error) {
      _lastError = error;
      return false;
    } finally {
      _setBusy(false);
    }
  }

  void _setBusy(bool value) {
    _busy = value;
    if (value) {
      _lastError = null;
      _successMessage = null;
    }
    _safeNotify();
  }

  void _safeNotify() {
    if (!_disposed) {
      notifyListeners();
    }
  }

  @override
  void dispose() {
    _disposed = true;
    super.dispose();
  }
}
