import 'package:flutter/foundation.dart';

import '../../core/network/api_client.dart';
import '../../core/network/api_error.dart';

class TranslationLanguageOption {
  const TranslationLanguageOption({
    required this.code,
    required this.label,
  });

  final String code;
  final String label;

  factory TranslationLanguageOption.fromJson(Map<String, dynamic> json) {
    return TranslationLanguageOption(
      code: (json['code'] as String?) ?? 'vi',
      label: (json['label'] as String?) ?? 'Tiếng Việt',
    );
  }
}

class RecordTranslationResult {
  const RecordTranslationResult({
    required this.resourceType,
    required this.resourceId,
    required this.sourceVersion,
    required this.detectedLanguage,
    required this.targetLanguage,
    required this.isTranslated,
    required this.cached,
    required this.fields,
    required this.disclaimer,
  });

  final String resourceType;
  final String resourceId;
  final int sourceVersion;
  final String detectedLanguage;
  final String targetLanguage;
  final bool isTranslated;
  final bool cached;
  final Map<String, String> fields;
  final String disclaimer;

  factory RecordTranslationResult.fromJson(Map<String, dynamic> json) {
    final rawFields = json['fields'];
    final map = <String, String>{};
    if (rawFields is Map<String, dynamic>) {
      for (final entry in rawFields.entries) {
        map[entry.key] = entry.value.toString();
      }
    }
    return RecordTranslationResult(
      resourceType: (json['resource_type'] as String?) ?? '',
      resourceId: (json['resource_id'] as String?) ?? '',
      sourceVersion: (json['source_version'] as num?)?.toInt() ?? 1,
      detectedLanguage: (json['detected_language'] as String?) ?? 'other',
      targetLanguage: (json['target_language'] as String?) ?? 'vi',
      isTranslated: (json['is_translated'] as bool?) ?? false,
      cached: (json['cached'] as bool?) ?? false,
      fields: map,
      disclaimer: (json['disclaimer'] as String?) ?? '',
    );
  }
}

class PreviewTranslationResult {
  const PreviewTranslationResult({
    required this.detectedLanguage,
    required this.targetLanguage,
    required this.isTranslated,
    required this.translatedText,
    required this.disclaimer,
  });

  final String detectedLanguage;
  final String targetLanguage;
  final bool isTranslated;
  final String translatedText;
  final String disclaimer;

  factory PreviewTranslationResult.fromJson(Map<String, dynamic> json) {
    return PreviewTranslationResult(
      detectedLanguage: (json['detected_language'] as String?) ?? 'other',
      targetLanguage: (json['target_language'] as String?) ?? 'vi',
      isTranslated: (json['is_translated'] as bool?) ?? false,
      translatedText: (json['translated_text'] as String?) ?? '',
      disclaimer: (json['disclaimer'] as String?) ?? '',
    );
  }
}

class TranslationController extends ChangeNotifier {
  TranslationController({required this.apiClient});

  static const List<TranslationLanguageOption> defaultLanguages =
      <TranslationLanguageOption>[
    TranslationLanguageOption(code: 'vi', label: 'Tiếng Việt'),
    TranslationLanguageOption(code: 'en', label: 'English'),
    TranslationLanguageOption(code: 'ko', label: '한국어'),
    TranslationLanguageOption(code: 'ja', label: '日本語'),
    TranslationLanguageOption(code: 'zh', label: '中文'),
    TranslationLanguageOption(code: 'ru', label: 'Русский'),
    TranslationLanguageOption(code: 'fr', label: 'Français'),
  ];

  final GreenCityApiClient apiClient;

  bool _enabled = false;
  String _preferredLanguage = 'vi';
  List<TranslationLanguageOption> _languages = defaultLanguages;
  final Map<String, RecordTranslationResult> _recordCache =
      <String, RecordTranslationResult>{};
  final Set<String> _showingTranslated = <String>{};
  final Set<String> _loadingKeys = <String>{};
  PreviewTranslationResult? _lastPreview;
  bool _previewing = false;
  ApiError? _lastError;
  bool _disposed = false;

  bool get enabled => _enabled;
  String get preferredLanguage => _preferredLanguage;
  List<TranslationLanguageOption> get languages => _languages;
  PreviewTranslationResult? get lastPreview => _lastPreview;
  bool get previewing => _previewing;
  ApiError? get lastError => _lastError;

  String _cacheKey(String resourceType, String resourceId) =>
      '$resourceType|$resourceId';

  bool isLoadingRecord(String resourceType, String resourceId) =>
      _loadingKeys.contains(_cacheKey(resourceType, resourceId));

  bool isShowingTranslated(String resourceType, String resourceId) =>
      _showingTranslated.contains(_cacheKey(resourceType, resourceId));

  RecordTranslationResult? cachedRecord(
    String resourceType,
    String resourceId,
  ) =>
      _recordCache[_cacheKey(resourceType, resourceId)];

  void clearError() {
    _lastError = null;
    _safeNotify();
  }

  void resetForScopeChange() {
    _enabled = false;
    _preferredLanguage = 'vi';
    _languages = defaultLanguages;
    _recordCache.clear();
    _showingTranslated.clear();
    _loadingKeys.clear();
    _lastPreview = null;
    _previewing = false;
    _lastError = null;
    _safeNotify();
  }

  Future<void> loadOptions() async {
    try {
      final raw = await apiClient.getJson('/ai/translate/options');
      _enabled = (raw['enabled'] as bool?) ?? false;
      _preferredLanguage = (raw['preferred_language'] as String?) ?? 'vi';
      final rawLangs = raw['supported_languages'];
      if (rawLangs is List<dynamic> && rawLangs.isNotEmpty) {
        _languages = rawLangs
            .whereType<Map<String, dynamic>>()
            .map(TranslationLanguageOption.fromJson)
            .toList(growable: false);
      }
      _safeNotify();
    } on ScopeCancelledException {
      return;
    } on ApiError {
      _enabled = false;
      _safeNotify();
    }
  }

  Future<RecordTranslationResult?> toggleOrTranslateRecord({
    required String resourceType,
    required String resourceId,
    String? targetLanguage,
    String? unitId,
  }) async {
    final key = _cacheKey(resourceType, resourceId);
    final existing = _recordCache[key];
    if (existing != null &&
        (targetLanguage == null || existing.targetLanguage == targetLanguage)) {
      if (_showingTranslated.contains(key)) {
        _showingTranslated.remove(key);
      } else {
        _showingTranslated.add(key);
      }
      _safeNotify();
      return existing;
    }

    _loadingKeys.add(key);
    _lastError = null;
    _safeNotify();
    try {
      final body = await apiClient.postJson(
        '/ai/translate/record',
        body: <String, Object?>{
          'resource_type': resourceType,
          'resource_id': resourceId,
          if (targetLanguage != null && targetLanguage.isNotEmpty)
            'target_language': targetLanguage,
          if (unitId != null && unitId.isNotEmpty) 'unit_id': unitId,
        },
      );
      final parsed = RecordTranslationResult.fromJson(body);
      _recordCache[key] = parsed;
      _showingTranslated.add(key);
      return parsed;
    } on ScopeCancelledException {
      return null;
    } on ApiError catch (error) {
      _lastError = error;
      return null;
    } finally {
      _loadingKeys.remove(key);
      _safeNotify();
    }
  }

  Future<PreviewTranslationResult?> previewDraft({
    required String text,
    required String targetLanguage,
  }) async {
    final cleaned = text.trim();
    if (cleaned.isEmpty) {
      return null;
    }
    _previewing = true;
    _lastError = null;
    _safeNotify();
    try {
      final body = await apiClient.postJson(
        '/ai/translate/preview',
        body: <String, Object>{
          'text': cleaned,
          'target_language': targetLanguage,
        },
      );
      _lastPreview = PreviewTranslationResult.fromJson(body);
      return _lastPreview;
    } on ScopeCancelledException {
      return null;
    } on ApiError catch (error) {
      _lastError = error;
      return null;
    } finally {
      _previewing = false;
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
