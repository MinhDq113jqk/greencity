import 'package:flutter/foundation.dart';

import '../../core/network/api_client.dart';
import '../../core/network/api_error.dart';
import '../../core/network/idempotency_key_store.dart';
import 'content_models.dart';

class HomeContentController extends ChangeNotifier {
  HomeContentController({
    required this.apiClient,
    required this.idempotencyKeyStore,
  });

  final GreenCityApiClient apiClient;
  final IdempotencyKeyStore idempotencyKeyStore;

  List<PortalContentItem> _allContent = const <PortalContentItem>[];
  List<PaymentReminderItem> _paymentReminders = const <PaymentReminderItem>[];
  List<ResidentOperationRecord> _residentRecords = const <ResidentOperationRecord>[];
  String? _loadedUnitId;
  bool _loadingContent = false;
  bool _loadingRecords = false;
  bool _submittingAction = false;
  ApiError? _contentError;
  ApiError? _recordsError;
  ApiError? _actionError;
  bool _disposed = false;

  List<PortalContentItem> get allContent => _allContent;
  List<PaymentReminderItem> get paymentReminders => _paymentReminders;
  List<ResidentOperationRecord> get residentRecords => _residentRecords;
  String? get loadedUnitId => _loadedUnitId;
  bool get loadingContent => _loadingContent;
  bool get loadingRecords => _loadingRecords;
  bool get submittingAction => _submittingAction;
  ApiError? get contentError => _contentError;
  ApiError? get recordsError => _recordsError;
  ApiError? get actionError => _actionError;

  List<PortalContentItem> activeAlerts([DateTime? referenceTime]) {
    final now = referenceTime ?? DateTime.now().toUtc();
    final items = _allContent
        .where((item) => item.isAlert && item.isActiveAt(now))
        .toList();
    items.sort((first, second) {
      final firstUpcoming = first.startsAt != null && first.startsAt!.isAfter(now) ? 1 : 0;
      final secondUpcoming = second.startsAt != null && second.startsAt!.isAfter(now) ? 1 : 0;
      if (firstUpcoming != secondUpcoming) {
        return firstUpcoming.compareTo(secondUpcoming);
      }
      return second.publishAt.compareTo(first.publishAt);
    });
    return items;
  }

  List<PortalContentItem> activeNews([DateTime? referenceTime]) {
    final now = referenceTime ?? DateTime.now().toUtc();
    return _allContent
        .where((item) => item.isNews && item.isActiveAt(now))
        .toList(growable: false);
  }

  int outstandingForUnit(String? unitId) {
    if (unitId == null) {
      return 0;
    }
    for (final reminder in _paymentReminders) {
      if (reminder.unitId == unitId) {
        return reminder.outstandingVnd;
      }
    }
    return 0;
  }

  void resetForScopeChange() {
    _allContent = const <PortalContentItem>[];
    _paymentReminders = const <PaymentReminderItem>[];
    _residentRecords = const <ResidentOperationRecord>[];
    _loadedUnitId = null;
    _contentError = null;
    _recordsError = null;
    _actionError = null;
    _loadingContent = false;
    _loadingRecords = false;
    _safeNotify();
  }

  void clearActionError() {
    _actionError = null;
    _safeNotify();
  }

  Future<void> loadOverview({
    required String? unitId,
    required bool canReadDocuments,
  }) async {
    _loadedUnitId = unitId;
    if (unitId == null || unitId.isEmpty) {
      resetForScopeChange();
      return;
    }

    _loadingContent = true;
    _contentError = null;
    _safeNotify();

    final futures = <Future<void>>[
      if (canReadDocuments) _loadContent(unitId),
      _loadPaymentReminders(),
      loadResidentRecords(unitId: unitId),
    ];
    await Future.wait(futures);

    _loadingContent = false;
    _safeNotify();
  }

  Future<void> _loadContent(String unitId) async {
    try {
      final raw = await apiClient.getJson(
        '/portal/content',
        queryParameters: <String, String?>{'unit_id': unitId},
      );
      final items = (raw['items'] as List<dynamic>? ?? const <dynamic>[])
          .whereType<Map<String, dynamic>>()
          .map(PortalContentItem.fromJson)
          .toList(growable: false);
      _allContent = items;
      _contentError = null;
    } on ScopeCancelledException {
      return;
    } on ApiError catch (error) {
      _contentError = error;
    }
  }

  Future<void> _loadPaymentReminders() async {
    try {
      final raw = await apiClient.getJson('/portal/payment-reminders');
      _paymentReminders = (raw['items'] as List<dynamic>? ?? const <dynamic>[])
          .whereType<Map<String, dynamic>>()
          .map(PaymentReminderItem.fromJson)
          .toList(growable: false);
    } on ScopeCancelledException {
      return;
    } on ApiError {
      _paymentReminders = const <PaymentReminderItem>[];
    }
  }

  Future<List<String>> violationPhotoPaths(ResidentOperationRecord record) async {
    if (!record.isViolation || !_residentRecords.contains(record)) return const [];
    final base = '/portal/operations/records/${Uri.encodeComponent(record.id)}/evidence';
    final result = await apiClient.getJson(base);
    if (_disposed || !_residentRecords.contains(record)) return const [];
    return [
      for (final item in (result['items'] as List).whereType<Map<String, dynamic>>())
        if (item['id'] is String && RegExp(r'^[a-zA-Z0-9-]+$').hasMatch(item['id'] as String))
          '$base/${item['id']}/content',
    ];
  }

  Future<void> loadResidentRecords({required String unitId}) async {
    _loadingRecords = true;
    _recordsError = null;
    _safeNotify();
    try {
      final raw = await apiClient.getJson(
        '/portal/operations/resident-records',
        queryParameters: <String, String?>{'unit_id': unitId},
      );
      _residentRecords = (raw['items'] as List<dynamic>? ?? const <dynamic>[])
          .whereType<Map<String, dynamic>>()
          .map(ResidentOperationRecord.fromJson)
          .toList(growable: false);
      _recordsError = null;
    } on ScopeCancelledException {
      return;
    } on ApiError catch (error) {
      _recordsError = error;
    } finally {
      _loadingRecords = false;
      _safeNotify();
    }
  }

  Future<List<PortalContentItem>> fetchVersionChain({
    required String contentId,
    required String unitId,
  }) async {
    final raw = await apiClient.getJson(
      '/portal/content/$contentId/chain',
      queryParameters: <String, String?>{'unit_id': unitId},
    );
    return (raw['items'] as List<dynamic>? ?? const <dynamic>[])
        .whereType<Map<String, dynamic>>()
        .map(PortalContentItem.fromJson)
        .toList(growable: false);
  }

  Future<CommunityResultsSummary> fetchCommunityResponses({
    required String contentId,
    required String unitId,
  }) async {
    final raw = await apiClient.getJson(
      '/portal/control/content/$contentId/responses',
      queryParameters: <String, String?>{'unit_id': unitId},
    );
    return CommunityResultsSummary.fromJson(raw);
  }

  Future<bool> submitCommunityResponse({
    required String contentId,
    required String unitId,
    required String answer,
    int quantity = 1,
    String? surveyComment,
  }) async {
    _submittingAction = true;
    _actionError = null;
    _safeNotify();

    final trimmedComment = surveyComment?.trim();
    final payload = <String, Object>{
      'unit_id': unitId,
      'answer': answer,
      'quantity': quantity,
      if (trimmedComment != null && trimmedComment.isNotEmpty)
        'survey_comment': trimmedComment,
    };
    final opName = 'community.respond.$contentId';
    final key = idempotencyKeyStore.keyFor(operation: opName, payload: payload);

    try {
      await apiClient.postJson(
        '/portal/control/content/$contentId/responses',
        body: payload,
        idempotencyKey: key,
      );
      idempotencyKeyStore.clearOperation(opName);
      return true;
    } on ScopeCancelledException {
      return false;
    } on ApiError catch (error) {
      _actionError = error;
      return false;
    } finally {
      _submittingAction = false;
      _safeNotify();
    }
  }

  Future<bool> submitResidentRecordAction({
    required String recordId,
    required String unitId,
    required String action,
    required int expectedVersion,
    required String reason,
  }) async {
    _submittingAction = true;
    _actionError = null;
    _safeNotify();

    final payload = <String, Object>{
      'action': action,
      'expected_version': expectedVersion,
      'reason': reason.trim(),
    };
    final opName = 'resident.record.$recordId.$action';
    final key = idempotencyKeyStore.keyFor(operation: opName, payload: payload);

    try {
      await apiClient.postJson(
        '/portal/operations/resident-records/$recordId/actions',
        body: payload,
        idempotencyKey: key,
      );
      idempotencyKeyStore.clearOperation(opName);
      await loadResidentRecords(unitId: unitId);
      return true;
    } on ScopeCancelledException {
      return false;
    } on ApiError catch (error) {
      _actionError = error;
      if (error.isConflict) {
        await loadResidentRecords(unitId: unitId);
      }
      return false;
    } finally {
      _submittingAction = false;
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
