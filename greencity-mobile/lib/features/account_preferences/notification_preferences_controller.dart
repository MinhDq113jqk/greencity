import 'package:flutter/foundation.dart';

import '../../core/network/api_client.dart';
import '../../core/network/api_error.dart';

class NotificationPreferenceItem {
  const NotificationPreferenceItem({
    required this.id,
    required this.category,
    required this.channel,
    required this.enabled,
    required this.version,
  });

  final String id;
  final String category;
  final String channel;
  final bool enabled;
  final int version;

  factory NotificationPreferenceItem.fromJson(Map<String, dynamic> json) {
    return NotificationPreferenceItem(
      id: (json['id'] as String?) ?? '',
      category: (json['category'] as String?) ?? 'COMMUNITY',
      channel: (json['channel'] as String?) ?? 'IN_APP',
      enabled: (json['enabled'] as bool?) ?? true,
      version: (json['version'] as num?)?.toInt() ?? 1,
    );
  }
}

class NotificationPreferencesController extends ChangeNotifier {
  NotificationPreferencesController({required this.apiClient});

  static const List<String> allCategories = <String>[
    'COMMUNITY',
    'SERVICE',
    'BILLING',
    'SECURITY',
  ];

  static const Set<String> mandatoryCategories = <String>{
    'BILLING',
    'SECURITY',
  };

  static const List<String> channels = <String>['IN_APP', 'EMAIL'];

  final GreenCityApiClient apiClient;

  Map<String, NotificationPreferenceItem> _byCategory =
      <String, NotificationPreferenceItem>{};
  bool _loading = false;
  bool _saving = false;
  ApiError? _lastError;
  bool _disposed = false;

  bool get loading => _loading;
  bool get saving => _saving;
  ApiError? get lastError => _lastError;

  bool isMandatory(String category) => mandatoryCategories.contains(category);

  NotificationPreferenceItem preferenceFor(String category) {
    final existing = _byCategory[category];
    if (existing != null) {
      return existing;
    }
    return NotificationPreferenceItem(
      id: '',
      category: category,
      channel: 'IN_APP',
      enabled: true,
      version: 1,
    );
  }

  void clearError() {
    _lastError = null;
    _safeNotify();
  }

  void resetForScopeChange() {
    _byCategory = <String, NotificationPreferenceItem>{};
    _loading = false;
    _saving = false;
    _lastError = null;
    _safeNotify();
  }

  Future<void> loadPreferences() async {
    _loading = true;
    _lastError = null;
    _safeNotify();
    try {
      final body = await apiClient.getJson('/portal/control/preferences');
      final next = <String, NotificationPreferenceItem>{};
      final rawItems = body['items'];
      if (rawItems is List<dynamic>) {
        for (final raw in rawItems) {
          if (raw is Map<String, dynamic>) {
            final item = NotificationPreferenceItem.fromJson(raw);
            next[item.category] = item;
          }
        }
      }
      _byCategory = next;
    } on ScopeCancelledException {
      return;
    } on ApiError catch (error) {
      _lastError = error;
    } finally {
      _loading = false;
      _safeNotify();
    }
  }

  Future<bool> savePreference({
    required String category,
    required String channel,
    required bool enabled,
  }) async {
    if (isMandatory(category) && !enabled) {
      _lastError = const ApiError(
        status: 422,
        code: 'ERR-MANDATORY-NOTIFICATION',
        message: 'Thông báo tài chính và an toàn bắt buộc không được tắt.',
      );
      _safeNotify();
      return false;
    }
    _saving = true;
    _lastError = null;
    _safeNotify();
    try {
      final body = await apiClient.postJson(
        '/portal/control/preferences',
        body: <String, Object?>{
          'category': category,
          'channel': channel,
          'enabled': enabled,
        },
      );
      final saved = NotificationPreferenceItem.fromJson(body);
      _byCategory = <String, NotificationPreferenceItem>{
        ..._byCategory,
        saved.category: saved,
      };
      return true;
    } on ScopeCancelledException {
      return false;
    } on ApiError catch (error) {
      _lastError = error;
      return false;
    } finally {
      _saving = false;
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
