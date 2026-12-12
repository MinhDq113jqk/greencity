import 'package:flutter/foundation.dart';

import '../../core/network/api_client.dart';
import '../../core/network/api_error.dart';

class AccountProfileData {
  const AccountProfileData({
    required this.id,
    required this.username,
    required this.fullName,
    required this.profileVersion,
    required this.preferredLanguage,
    this.email,
    this.emailVerifiedAt,
  });

  final String id;
  final String username;
  final String fullName;
  final String? email;
  final DateTime? emailVerifiedAt;
  final int profileVersion;
  final String preferredLanguage;

  factory AccountProfileData.fromJson(Map<String, dynamic> json) {
    final verifiedRaw = json['email_verified_at'];
    return AccountProfileData(
      id: (json['id'] as String?) ?? '',
      username: (json['username'] as String?) ?? '',
      fullName: (json['full_name'] as String?) ?? '',
      email: json['email'] as String?,
      emailVerifiedAt:
          verifiedRaw is String ? DateTime.tryParse(verifiedRaw) : null,
      profileVersion: (json['profile_version'] as int?) ?? 1,
      preferredLanguage: (json['preferred_language'] as String?) ?? 'vi',
    );
  }
}

class EmailChangePendingRequest {
  const EmailChangePendingRequest({
    required this.requestId,
    required this.message,
    this.expiresAt,
  });

  final String requestId;
  final String message;
  final DateTime? expiresAt;
}

class AccountProfileController extends ChangeNotifier {
  AccountProfileController({
    required this.apiClient,
    required this.onSessionsRevoked,
  });

  static const List<String> supportedTranslationLanguages = <String>[
    'vi',
    'en',
    'ko',
    'ja',
    'zh',
    'ru',
    'fr',
  ];

  final GreenCityApiClient apiClient;
  final Future<void> Function(String notice) onSessionsRevoked;

  AccountProfileData? _profile;
  EmailChangePendingRequest? _pendingEmailChange;
  bool _loading = false;
  bool _submitting = false;
  ApiError? _lastError;
  String? _statusMessage;
  bool _disposed = false;

  AccountProfileData? get profile => _profile;
  EmailChangePendingRequest? get pendingEmailChange => _pendingEmailChange;
  bool get loading => _loading;
  bool get submitting => _submitting;
  ApiError? get lastError => _lastError;
  String? get statusMessage => _statusMessage;

  void clearFeedback() {
    _lastError = null;
    _statusMessage = null;
    _safeNotify();
  }

  void resetForScopeChange() {
    _profile = null;
    _pendingEmailChange = null;
    _loading = false;
    _submitting = false;
    _lastError = null;
    _statusMessage = null;
    _safeNotify();
  }

  Future<void> loadProfile() async {
    _loading = true;
    _lastError = null;
    _safeNotify();
    try {
      final raw = await apiClient.getJson('/portal/account-profile');
      _profile = AccountProfileData.fromJson(raw);
    } on ScopeCancelledException {
      return;
    } on ApiError catch (error) {
      _lastError = error;
    } finally {
      _loading = false;
      _safeNotify();
    }
  }

  Future<bool> updateFullName({
    required String fullName,
    required String currentPassword,
  }) async {
    final current = _profile;
    final expectedVersion = current?.profileVersion ?? 1;
    _submitting = true;
    _lastError = null;
    _statusMessage = null;
    _safeNotify();
    try {
      final raw = await apiClient.postJson(
        '/portal/account-profile',
        body: <String, Object>{
          'full_name': fullName.trim(),
          'current_password': currentPassword,
          'expected_version': expectedVersion,
        },
      );
      _profile = AccountProfileData.fromJson(raw);
      _statusMessage = 'Đã cập nhật họ và tên.';
      return true;
    } on ScopeCancelledException {
      return false;
    } on ApiError catch (error) {
      _lastError = error;
      if (error.isConflict) {
        await loadProfile();
      }
      return false;
    } finally {
      _submitting = false;
      _safeNotify();
    }
  }

  Future<bool> updatePreferredLanguage(String languageCode) async {
    if (!supportedTranslationLanguages.contains(languageCode)) {
      return false;
    }
    _submitting = true;
    _lastError = null;
    _statusMessage = null;
    _safeNotify();
    try {
      final raw = await apiClient.postJson(
        '/portal/account-profile/language',
        body: <String, String>{'preferred_language': languageCode},
      );
      _profile = AccountProfileData.fromJson(raw);
      return true;
    } on ScopeCancelledException {
      return false;
    } on ApiError catch (error) {
      _lastError = error;
      return false;
    } finally {
      _submitting = false;
      _safeNotify();
    }
  }

  Future<EmailChangePendingRequest?> requestEmailChange({
    required String newEmail,
    required String currentPassword,
  }) async {
    final expectedVersion = _profile?.profileVersion ?? 1;
    _submitting = true;
    _lastError = null;
    _statusMessage = null;
    _safeNotify();
    try {
      final raw = await apiClient.postJson(
        '/portal/account-profile/email/request',
        body: <String, Object>{
          'email': newEmail.trim().toLowerCase(),
          'current_password': currentPassword,
          'expected_version': expectedVersion,
        },
      );
      final expiresRaw = raw['expires_at'];
      final pending = EmailChangePendingRequest(
        requestId: (raw['request_id'] as String?) ?? '',
        message: (raw['message'] as String?) ?? 'Đã gửi mã xác minh đến email mới.',
        expiresAt: expiresRaw is String ? DateTime.tryParse(expiresRaw) : null,
      );
      _pendingEmailChange = pending;
      _statusMessage = pending.message;
      return pending;
    } on ScopeCancelledException {
      return null;
    } on ApiError catch (error) {
      _lastError = error;
      if (error.isConflict) {
        await loadProfile();
      }
      return null;
    } finally {
      _submitting = false;
      _safeNotify();
    }
  }

  Future<bool> confirmEmailChange({
    required String requestId,
    required String token,
  }) async {
    _submitting = true;
    _lastError = null;
    _statusMessage = null;
    _safeNotify();
    try {
      final raw = await apiClient.postJson(
        '/portal/account-profile/email/confirm',
        body: <String, String>{
          'request_id': requestId.trim(),
          'token': token.trim(),
        },
      );
      final notice = (raw['message'] as String?) ??
          'Đã xác minh email và thu hồi toàn bộ phiên. Vui lòng đăng nhập lại.';
      _pendingEmailChange = null;
      if (raw['reauthenticate'] == true) {
        await onSessionsRevoked(notice);
      } else {
        await loadProfile();
        _statusMessage = notice;
      }
      return true;
    } on ScopeCancelledException {
      return false;
    } on ApiError catch (error) {
      _lastError = error;
      return false;
    } finally {
      _submitting = false;
      _safeNotify();
    }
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
