import 'dart:async';

import 'package:flutter/foundation.dart';

import '../network/api_client.dart';
import '../network/api_error.dart';
import '../network/idempotency_key_store.dart';
import '../realtime/realtime_hub.dart';
import '../security/device_platform.dart';
import '../storage/local_stores.dart';
import 'auth_models.dart';

enum SessionStatus {
  initializing,
  unauthenticated,
  mustChangePassword,
  blockedNonResident,
  authenticated,
}

class SessionController extends ChangeNotifier {
  SessionController({
    required this.apiClient,
    required this.secureStore,
    required this.platformBridge,
    required this.cacheCleaner,
    required this.assistantHistoryStore,
    required this.paymentRecoveryStore,
    required this.idempotencyKeyStore,
    this.onScopeInvalidated,
    RealtimeHub? initialRealtimeHub,
  }) {
    _realtimeHub = initialRealtimeHub;
  }

  static const String _tokenStorageKey = 'greencity_access_token_v1';

  final GreenCityApiClient apiClient;
  final KeyValueStore secureStore;
  final DevicePlatformBridge platformBridge;
  final PrivateCacheCleaner cacheCleaner;
  final AssistantLocalHistoryStore assistantHistoryStore;
  final ScopedPaymentRecoveryStore paymentRecoveryStore;
  final IdempotencyKeyStore idempotencyKeyStore;
  final VoidCallback? onScopeInvalidated;
  RealtimeHub? _realtimeHub;

  SessionStatus _status = SessionStatus.initializing;
  UserInfo? _user;
  PortalProfile? _portalProfile;
  String? _selectedUnitId;
  ApiError? _lastError;
  String? _sessionNotice;
  String? _blockedPortalHint;
  bool _busy = false;
  bool _disposed = false;

  SessionStatus get status => _status;
  UserInfo? get user => _user;
  PortalProfile? get portalProfile => _portalProfile;
  String? get selectedUnitId => _selectedUnitId;
  ApiError? get lastError => _lastError;
  String? get sessionNotice => _sessionNotice;
  String? get blockedPortalHint => _blockedPortalHint;
  bool get isBusy => _busy;
  int get scopeRevision => apiClient.scopeRevision;

  PortalUnitAccess? get activeUnit {
    final units = _portalProfile?.units ?? const <PortalUnitAccess>[];
    if (units.isEmpty) {
      return null;
    }
    if (_selectedUnitId != null) {
      for (final unit in units) {
        if (unit.unitId == _selectedUnitId) {
          return unit;
        }
      }
    }
    return units.first;
  }

  void attachRealtimeHub(RealtimeHub hub) {
    _realtimeHub = hub;
  }

  Future<void> initialize() async {
    _setBusy(true);
    try {
      final storedToken = await secureStore.read(_tokenStorageKey);
      if (storedToken == null || storedToken.isEmpty) {
        _status = SessionStatus.unauthenticated;
        return;
      }
      apiClient.setAccessToken(storedToken);
      final rawMe = await apiClient.getJson('/auth/me');
      final info = UserInfo.fromJson(rawMe);
      await _applyAuthenticatedUser(info, token: storedToken);
    } on ApiError catch (error) {
      await _wipeLocalSession(
        notice: error.isUnauthorized
            ? 'Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.'
            : null,
        error: error.isUnauthorized ? null : error,
      );
    } on ScopeCancelledException {
      _status = SessionStatus.unauthenticated;
    } finally {
      _setBusy(false);
    }
  }

  Future<bool> login({
    required String username,
    required String password,
  }) async {
    _setBusy(true);
    _lastError = null;
    _sessionNotice = null;
    _blockedPortalHint = null;
    try {
      final raw = await apiClient.postJson(
        '/auth/login',
        authenticated: false,
        body: <String, String>{
          'username': username.trim(),
          'password': password,
        },
      );
      final response = LoginResponse.fromJson(raw);
      if (response.accessToken.isEmpty) {
        throw const ApiError(
          code: 'ERR-INVALID-RESPONSE',
          message: 'Máy chủ không trả về mã phiên hợp lệ.',
        );
      }
      return await _applyAuthenticatedUser(
        response.user,
        token: response.accessToken,
      );
    } on ApiError catch (error) {
      _lastError = error;
      _status = SessionStatus.unauthenticated;
      _safeNotify();
      return false;
    } on ScopeCancelledException {
      return false;
    } finally {
      _setBusy(false);
    }
  }

  Future<bool> changePassword({
    required String currentPassword,
    required String newPassword,
  }) async {
    if (newPassword.length < 12) {
      _lastError = const ApiError(
        code: 'ERR-PASSWORD-LENGTH',
        message: 'Mật khẩu mới phải có tối thiểu 12 ký tự.',
        status: 422,
      );
      _safeNotify();
      return false;
    }
    _setBusy(true);
    _lastError = null;
    try {
      await apiClient.postNoContent(
        '/auth/change-password',
        body: <String, String>{
          'current_password': currentPassword,
          'new_password': newPassword,
        },
      );
      await _wipeLocalSession(
        notice: 'Đổi mật khẩu thành công. Vui lòng đăng nhập lại bằng mật khẩu mới.',
      );
      return true;
    } on ApiError catch (error) {
      _lastError = error;
      _safeNotify();
      return false;
    } on ScopeCancelledException {
      return false;
    } finally {
      _setBusy(false);
    }
  }

  Future<bool> switchSite(String siteId) async {
    if (_user == null || _user!.activeSiteId == siteId) {
      return true;
    }
    _setBusy(true);
    _lastError = null;
    try {
      final raw = await apiClient.postJson(
        '/auth/switch-site',
        body: <String, String>{'site_id': siteId},
      );
      final switched = LoginResponse.fromJson(raw);
      _realtimeHub?.stop();
      apiClient.rotateScope();
      onScopeInvalidated?.call();
      idempotencyKeyStore.clearAll();
      await cacheCleaner.clearAll();
      await paymentRecoveryStore.clear();
      return await _applyAuthenticatedUser(
        switched.user,
        token: switched.accessToken,
      );
    } on ApiError catch (error) {
      _lastError = error;
      _safeNotify();
      return false;
    } on ScopeCancelledException {
      return false;
    } finally {
      _setBusy(false);
    }
  }

  Future<void> selectUnit(String unitId) async {
    if (_selectedUnitId == unitId) {
      return;
    }
    apiClient.rotateScope();
    onScopeInvalidated?.call();
    idempotencyKeyStore.clearAll();
    await cacheCleaner.clearAll();
    _selectedUnitId = unitId;
    _safeNotify();
    await refreshPortalProfile();
  }

  Future<void> refreshPortalProfile() async {
    if (_status != SessionStatus.authenticated) {
      return;
    }
    try {
      final raw = await apiClient.getJson(
        '/portal/profile',
        queryParameters: _selectedUnitId == null
            ? null
            : <String, String?>{'unit_id': _selectedUnitId},
      );
      final parsed = PortalProfile.fromJson(raw);
      _portalProfile = parsed;
      if (parsed.units.isNotEmpty) {
        final hasCurrent = parsed.units.any((u) => u.unitId == _selectedUnitId);
        if (!hasCurrent) {
          _selectedUnitId = parsed.units.first.unitId;
        }
      } else {
        _selectedUnitId = null;
      }
      _safeNotify();
    } on ScopeCancelledException {
      return;
    } on ApiError catch (error) {
      _lastError = error;
      _safeNotify();
    }
  }

  Future<void> logout({bool allDevices = false}) async {
    _setBusy(true);
    final endpoint = allDevices ? '/auth/logout-all' : '/auth/logout';
    try {
      if (apiClient.accessToken != null && apiClient.accessToken!.isNotEmpty) {
        await apiClient.postNoContent(endpoint);
      }
    } catch (_) {} finally {
      await _wipeLocalSession(
        notice: allDevices
            ? 'Đã đăng xuất khỏi tất cả thiết bị.'
            : 'Đã đăng xuất an toàn.',
      );
      _setBusy(false);
    }
  }

  Future<void> handleUnauthorized(ApiError error) async {
    if (_status == SessionStatus.unauthenticated && _user == null) {
      return;
    }
    await _wipeLocalSession(
      notice: 'Phiên đăng nhập đã hết hạn hoặc bị thu hồi. Vui lòng đăng nhập lại.',
      error: error,
    );
  }

  Future<void> handleExternalSessionRevoked(String notice) async {
    await _wipeLocalSession(notice: notice);
  }

  void dismissBlockedNotice() {
    _blockedPortalHint = null;
    _status = SessionStatus.unauthenticated;
    _safeNotify();
  }

  void clearError() {
    _lastError = null;
    _safeNotify();
  }

  Future<bool> _applyAuthenticatedUser(
    UserInfo info, {
    required String token,
  }) async {
    apiClient.setAccessToken(token);
    if (!info.isResidentPortalEligible) {
      final hint = info.isMerchantOnly
          ? 'Tài khoản đơn vị kinh doanh không thuộc phạm vi ứng dụng cư dân Android. Vui lòng sử dụng cổng đơn vị kinh doanh trên web.'
          : 'Tài khoản nhân sự vận hành không thuộc phạm vi ứng dụng cư dân Android. Vui lòng sử dụng cổng nhân sự vận hành trên web.';
      try {
        await apiClient.postNoContent('/auth/logout');
      } catch (_) {}
      await _wipeLocalSession(
        nextStatus: SessionStatus.blockedNonResident,
        blockedHint: hint,
      );
      return false;
    }

    await secureStore.write(_tokenStorageKey, token);
    _user = info;

    if (info.mustChangePassword) {
      _status = SessionStatus.mustChangePassword;
      _portalProfile = null;
      _selectedUnitId = null;
      _realtimeHub?.stop();
      await platformBridge.setSecureScreen(true);
      _safeNotify();
      return true;
    }

    _status = SessionStatus.authenticated;
    _blockedPortalHint = null;
    _sessionNotice = null;
    await platformBridge.setSecureScreen(false);
    await refreshPortalProfile();
    _realtimeHub?.resetSession();
    _realtimeHub?.start();
    _safeNotify();
    return true;
  }

  Future<void> _wipeLocalSession({
    SessionStatus nextStatus = SessionStatus.unauthenticated,
    String? notice,
    String? blockedHint,
    ApiError? error,
  }) async {
    _realtimeHub?.stop();
    apiClient.rotateScope();
    onScopeInvalidated?.call();
    apiClient.setAccessToken(null);
    idempotencyKeyStore.clearAll();
    await secureStore.delete(_tokenStorageKey);
    await assistantHistoryStore.clear();
    await paymentRecoveryStore.clear();
    await cacheCleaner.clearAll();
    await platformBridge.setSecureScreen(false);
    _user = null;
    _portalProfile = null;
    _selectedUnitId = null;
    _lastError = error;
    _sessionNotice = notice;
    _blockedPortalHint = blockedHint;
    _status = nextStatus;
    _safeNotify();
  }

  void _setBusy(bool value) {
    _busy = value;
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
