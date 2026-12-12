import 'dart:convert';

import 'package:material_ui/material_ui.dart';

import '../security/device_platform.dart';

enum AppThemePreference {
  light,
  dark,
  system,
  scheduled,
}

class DisplayPreferencesController extends ChangeNotifier {
  DisplayPreferencesController({
    required this.store,
  });

  static const String _storageKey = 'display_preferences_v1';

  final KeyValueStore store;

  String _language = 'vi';
  AppThemePreference _themePreference = AppThemePreference.system;
  String _lightFrom = '06:00';
  String _darkFrom = '18:00';

  String get language => _language;
  bool get isEnglish => _language == 'en';
  AppThemePreference get themePreference => _themePreference;
  String get lightFrom => _lightFrom;
  String get darkFrom => _darkFrom;

  ThemeMode resolveThemeMode([DateTime? now]) {
    switch (_themePreference) {
      case AppThemePreference.light:
        return ThemeMode.light;
      case AppThemePreference.dark:
        return ThemeMode.dark;
      case AppThemePreference.system:
        return ThemeMode.system;
      case AppThemePreference.scheduled:
        final current = now ?? DateTime.now();
        final currentMinutes = current.hour * 60 + current.minute;
        final lightMinutes = _parseTimeMinutes(_lightFrom, fallback: 360);
        final darkMinutes = _parseTimeMinutes(_darkFrom, fallback: 1080);
        if (lightMinutes == darkMinutes) {
          return ThemeMode.system;
        }
        final isLight = lightMinutes < darkMinutes
            ? (currentMinutes >= lightMinutes && currentMinutes < darkMinutes)
            : (currentMinutes >= lightMinutes || currentMinutes < darkMinutes);
        return isLight ? ThemeMode.light : ThemeMode.dark;
    }
  }

  Future<void> load() async {
    final raw = await store.read(_storageKey);
    if (raw == null || raw.isEmpty) {
      return;
    }
    try {
      final decoded = jsonDecode(raw);
      if (decoded is Map<String, dynamic>) {
        final lang = decoded['language'];
        if (lang == 'vi' || lang == 'en') {
          _language = lang as String;
        }
        final theme = decoded['theme'];
        if (theme is String) {
          _themePreference = AppThemePreference.values.firstWhere(
            (item) => item.name == theme,
            orElse: () => AppThemePreference.system,
          );
        }
        final light = decoded['lightFrom'];
        final dark = decoded['darkFrom'];
        if (light is String && light.isNotEmpty) {
          _lightFrom = light;
        }
        if (dark is String && dark.isNotEmpty) {
          _darkFrom = dark;
        }
        notifyListeners();
      }
    } catch (_) {}
  }

  Future<void> update({
    String? language,
    AppThemePreference? themePreference,
    String? lightFrom,
    String? darkFrom,
  }) async {
    if (language == 'vi' || language == 'en') {
      _language = language!;
    }
    if (themePreference != null) {
      _themePreference = themePreference;
    }
    if (lightFrom != null && lightFrom.isNotEmpty) {
      _lightFrom = lightFrom;
    }
    if (darkFrom != null && darkFrom.isNotEmpty) {
      _darkFrom = darkFrom;
    }
    await store.write(
      _storageKey,
      jsonEncode(<String, String>{
        'language': _language,
        'theme': _themePreference.name,
        'lightFrom': _lightFrom,
        'darkFrom': _darkFrom,
      }),
    );
    notifyListeners();
  }

  void refreshScheduledTheme() {
    if (_themePreference == AppThemePreference.scheduled) {
      notifyListeners();
    }
  }

  int _parseTimeMinutes(String hhmm, {required int fallback}) {
    final parts = hhmm.split(':');
    if (parts.length != 2) {
      return fallback;
    }
    final hour = int.tryParse(parts[0]);
    final minute = int.tryParse(parts[1]);
    if (hour == null || minute == null || hour < 0 || hour > 23 || minute < 0 || minute > 59) {
      return fallback;
    }
    return hour * 60 + minute;
  }
}

class PendingPaymentRecovery {
  const PendingPaymentRecovery({
    required this.accountId,
    required this.siteId,
    required this.unitId,
    required this.paymentIntentId,
    required this.createdAtIso,
  });

  final String accountId;
  final String siteId;
  final String unitId;
  final String paymentIntentId;
  final String createdAtIso;

  Map<String, String> toJson() => <String, String>{
        'account_id': accountId,
        'site_id': siteId,
        'unit_id': unitId,
        'payment_intent_id': paymentIntentId,
        'created_at': createdAtIso,
      };

  static PendingPaymentRecovery? fromJson(Map<String, dynamic> json) {
    final accountId = json['account_id'];
    final siteId = json['site_id'];
    final unitId = json['unit_id'];
    final paymentIntentId = json['payment_intent_id'];
    final createdAt = json['created_at'];
    if (accountId is! String ||
        siteId is! String ||
        unitId is! String ||
        paymentIntentId is! String ||
        createdAt is! String) {
      return null;
    }
    return PendingPaymentRecovery(
      accountId: accountId,
      siteId: siteId,
      unitId: unitId,
      paymentIntentId: paymentIntentId,
      createdAtIso: createdAt,
    );
  }
}

class ScopedPaymentRecoveryStore {
  ScopedPaymentRecoveryStore({required this.store});

  static const String _key = 'pending_payment_recovery_v1';

  final KeyValueStore store;

  Future<void> save(PendingPaymentRecovery context) async {
    await store.write(_key, jsonEncode(context.toJson()));
  }

  Future<PendingPaymentRecovery?> resolveForScope({
    required String accountId,
    required String siteId,
    required Set<String> allowedUnitIds,
  }) async {
    final raw = await store.read(_key);
    if (raw == null || raw.isEmpty) {
      return null;
    }
    try {
      final decoded = jsonDecode(raw);
      if (decoded is! Map<String, dynamic>) {
        await clear();
        return null;
      }
      final parsed = PendingPaymentRecovery.fromJson(decoded);
      if (parsed == null) {
        await clear();
        return null;
      }
      final matchesScope = parsed.accountId == accountId &&
          parsed.siteId == siteId &&
          allowedUnitIds.contains(parsed.unitId);
      if (!matchesScope) {
        await clear();
        return null;
      }
      return parsed;
    } catch (_) {
      await clear();
      return null;
    }
  }

  Future<void> clear() => store.delete(_key);
}

class AssistantLocalHistoryStore {
  AssistantLocalHistoryStore({required this.store});

  static const String _key = 'green_assistant_history_v1';

  final KeyValueStore store;

  Future<List<Map<String, dynamic>>> readMessages() async {
    final raw = await store.read(_key);
    if (raw == null || raw.isEmpty) {
      return const <Map<String, dynamic>>[];
    }
    try {
      final decoded = jsonDecode(raw);
      if (decoded is List<dynamic>) {
        return decoded.whereType<Map<String, dynamic>>().toList(growable: false);
      }
    } catch (_) {}
    return const <Map<String, dynamic>>[];
  }

  Future<void> saveMessages(List<Map<String, dynamic>> messages) async {
    await store.write(_key, jsonEncode(messages));
  }

  Future<void> clear() => store.delete(_key);
}
