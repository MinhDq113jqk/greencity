import 'dart:convert';

import 'package:flutter/foundation.dart';

import '../../core/network/api_client.dart';
import '../../core/network/api_error.dart';
import '../../core/network/idempotency_key_store.dart';
import '../../core/security/device_platform.dart';
import 'service_request_models.dart';

class ServiceRequestsController extends ChangeNotifier {
  ServiceRequestsController({required this.apiClient, required this.idempotencyKeyStore});

  static const int pageSize = 20;
  static const int maxImageBytes = 10 * 1024 * 1024;

  final GreenCityApiClient apiClient;
  final IdempotencyKeyStore idempotencyKeyStore;

  List<ServiceRequestItem> _items = const <ServiceRequestItem>[];
  ServiceRequestFormOptions _options = ServiceRequestFormOptions.empty;
  ServiceRequestDetailBundle? _activeDetail;
  String? _activeUnitId;
  int _page = 1;
  int _listRevision = 0;
  String _search = '';
  String _status = 'ALL';
  int _total = 0;
  bool _loadingList = false;
  bool _loadingOptions = false;
  bool _loadingMore = false;
  bool _loadingDetail = false;
  bool _submitting = false;
  ApiError? _listError;
  ApiError? _detailError;
  ApiError? _actionError;
  bool _disposed = false;

  List<ServiceRequestItem> get items => _items;
  ServiceRequestFormOptions get options => _options;
  ServiceRequestDetailBundle? get activeDetail => _activeDetail;
  int get total => _total;
  bool get hasMore => _items.length < _total;
  bool get loadingList => _loadingList;
  bool get loadingOptions => _loadingOptions;
  bool get loadingMore => _loadingMore;
  bool get loadingDetail => _loadingDetail;
  bool get submitting => _submitting;
  ApiError? get listError => _listError;
  ApiError? get detailError => _detailError;
  ApiError? get actionError => _actionError;

  void clearActionError() {
    _actionError = null;
    _safeNotify();
  }

  void resetForScopeChange() {
    _items = const <ServiceRequestItem>[];
    _options = ServiceRequestFormOptions.empty;
    _activeDetail = null;
    _activeUnitId = null;
    _listRevision++;
    _search = '';
    _status = 'ALL';
    _page = 1;
    _total = 0;
    _loadingList = false;
    _loadingOptions = false;
    _loadingMore = false;
    _loadingDetail = false;
    _submitting = false;
    _listError = null;
    _detailError = null;
    _actionError = null;
    _safeNotify();
  }

  Future<void> loadList({required String? unitId, String? search, String? status}) async {
    if (unitId == null || unitId.isEmpty) {
      resetForScopeChange();
      return;
    }
    final nextSearch = search?.trim() ?? (_activeUnitId == unitId ? _search : '');
    final nextStatus = status ?? (_activeUnitId == unitId ? _status : 'ALL');
    if (_activeUnitId != unitId || nextSearch != _search || nextStatus != _status) {
      _items = const [];
      _total = 0;
    }
    _activeUnitId = unitId;
    _search = nextSearch;
    _status = nextStatus;
    await _loadPage(unitId, 1);
  }

  Future<void> loadMore() async {
    final unitId = _activeUnitId;
    if (unitId == null || _loadingList || _loadingMore || !hasMore) return;
    await _loadPage(unitId, _page + 1);
  }

  Future<void> _loadPage(String unitId, int page) async {
    final revision = ++_listRevision;
    _loadingList = page == 1;
    _loadingMore = page > 1;
    _listError = null;
    _safeNotify();
    try {
      final raw = await apiClient.getJson(
        '/resident/service-requests',
        queryParameters: <String, String?>{
          'unit_id': unitId,
          'page': '$page',
          'page_size': '$pageSize',
          if (_search.isNotEmpty) 'q': _search,
          if (_status != 'ALL') 'status': _status,
        },
      );
      if (revision != _listRevision) return;
      final incoming = (raw['items'] as List<dynamic>? ?? const [])
          .whereType<Map<String, dynamic>>()
          .map(ServiceRequestItem.fromJson);
      _items = [if (page > 1) ..._items, ...incoming];
      _page = page;
      _total = (raw['total'] as int?) ?? _items.length;
    } on ScopeCancelledException {
      return;
    } on ApiError catch (error) {
      if (revision == _listRevision) _listError = error;
    } finally {
      if (revision == _listRevision) {
        _loadingList = false;
        _loadingMore = false;
        _safeNotify();
      }
    }
  }

  Future<void> loadOptions() async {
    if (_loadingOptions) return;
    _loadingOptions = true;
    _actionError = null;
    _safeNotify();
    try {
      final raw = await apiClient.getJson('/resident/service-request-options');
      _options = ServiceRequestFormOptions.fromJson(raw);
    } on ScopeCancelledException {
      return;
    } on ApiError catch (error) {
      _actionError = error;
    } finally {
      _loadingOptions = false;
      _safeNotify();
    }
  }

  Future<ServiceRequestItem?> createRequest({
    required String unitId,
    required String categoryId,
    required String title,
    required String description,
    required String priority,
  }) async {
    if (_submitting) return null;
    _submitting = true;
    _actionError = null;
    _safeNotify();
    final payload = <String, Object>{
      'unit_id': unitId,
      'category_id': categoryId,
      'title': title.trim(),
      'description': description.trim(),
      'priority': priority,
    };
    const opName = 'resident.service_request.create';
    final key = idempotencyKeyStore.keyFor(operation: opName, payload: payload);
    try {
      final raw = await apiClient.postJson(
        '/resident/service-requests',
        body: payload,
        idempotencyKey: key,
      );
      idempotencyKeyStore.clearOperation(opName);
      final created = ServiceRequestItem.fromJson(raw);
      await loadList(unitId: unitId);
      return created;
    } on ScopeCancelledException {
      return null;
    } on ApiError catch (error) {
      _actionError = error;
      return null;
    } finally {
      _submitting = false;
      _safeNotify();
    }
  }

  Future<void> loadDetail(String requestId) async {
    _loadingDetail = true;
    _detailError = null;
    _safeNotify();
    try {
      final results = await Future.wait<Map<String, dynamic>>(<Future<Map<String, dynamic>>>[
        apiClient.getJson('/resident/service-requests/$requestId'),
        apiClient.getJson('/resident/service-requests/$requestId/timeline'),
        apiClient.getJson('/resident/service-requests/$requestId/evidence'),
        apiClient.getJson('/portal/requests/$requestId/messages'),
      ]);
      final request = ServiceRequestItem.fromJson(results[0]);
      final timeline = (results[1]['items'] as List<dynamic>? ?? const <dynamic>[])
          .whereType<Map<String, dynamic>>()
          .map(ServiceRequestTimelineEvent.fromJson)
          .toList(growable: false);
      final evidence = (results[2]['items'] as List<dynamic>? ?? const <dynamic>[])
          .whereType<Map<String, dynamic>>()
          .map(ServiceRequestAttachment.fromJson)
          .toList(growable: false);
      final messages = RequestMessagesBundle.fromJson(results[3]);
      _activeDetail = ServiceRequestDetailBundle(
        request: request,
        timeline: timeline,
        evidence: evidence,
        messages: messages,
      );
    } on ScopeCancelledException {
      return;
    } on ApiError catch (error) {
      _detailError = error;
    } finally {
      _loadingDetail = false;
      _safeNotify();
    }
  }

  Future<bool> updateRequest({
    required String requestId,
    required int expectedVersion,
    String? title,
    String? description,
    String? priority,
  }) async {
    _submitting = true;
    _actionError = null;
    _safeNotify();
    final payload = <String, Object>{
      'expected_version': expectedVersion,
      if (title != null && title.trim().isNotEmpty) 'title': title.trim(),
      if (description != null && description.trim().isNotEmpty) 'description': description.trim(),
      if (priority != null && priority.isNotEmpty) 'priority': priority,
    };
    final opName = 'resident.service_request.update.$requestId';
    final key = idempotencyKeyStore.keyFor(operation: opName, payload: payload);
    try {
      await apiClient.patchJson(
        '/resident/service-requests/$requestId',
        body: payload,
        idempotencyKey: key,
      );
      idempotencyKeyStore.clearOperation(opName);
      await loadDetail(requestId);
      if (_activeUnitId != null) {
        await loadList(unitId: _activeUnitId);
      }
      return true;
    } on ScopeCancelledException {
      return false;
    } on ApiError catch (error) {
      _actionError = error;
      if (error.isConflict) {
        await loadDetail(requestId);
      }
      return false;
    } finally {
      _submitting = false;
      _safeNotify();
    }
  }

  Future<bool> uploadEvidence({required String requestId, required PickedBinaryFile file}) async {
    if (file.bytes.length > maxImageBytes) {
      _actionError = const ApiError(
        code: 'ERR-FILE-SIZE',
        message: 'Ảnh đã chọn vượt quá giới hạn dung lượng 10 MB.',
        status: 413,
      );
      _safeNotify();
      return false;
    }
    _submitting = true;
    _actionError = null;
    _safeNotify();
    final safeFileName = file.fileName.replaceAll('/', '_').replaceAll('\\', '_');
    final opName = 'resident.service_request.evidence.$requestId';
    final key = idempotencyKeyStore.keyFor(
      operation: opName,
      payload: <String, Object>{
        'name': safeFileName,
        'size': file.bytes.length,
        'mime': file.mimeType,
      },
    );
    try {
      await apiClient.uploadRawBinary(
        '/resident/service-requests/$requestId/evidence',
        bytes: file.bytes,
        contentType: file.mimeType,
        fileName: safeFileName,
        idempotencyKey: key,
      );
      idempotencyKeyStore.clearOperation(opName);
      await loadDetail(requestId);
      return true;
    } on ScopeCancelledException {
      return false;
    } on ApiError catch (error) {
      _actionError = error;
      return false;
    } finally {
      _submitting = false;
      _safeNotify();
    }
  }

  Future<bool> confirmAppointment({
    required String requestId,
    required int expectedVersion,
    String? note,
  }) async {
    _submitting = true;
    _actionError = null;
    _safeNotify();
    final trimmed = note?.trim();
    final payload = <String, Object>{
      'expected_version': expectedVersion,
      if (trimmed != null && trimmed.isNotEmpty) 'note': trimmed,
    };
    final opName = 'resident.service_request.appt.confirm.$requestId';
    final key = idempotencyKeyStore.keyFor(operation: opName, payload: payload);
    try {
      await apiClient.postJson(
        '/resident/service-requests/$requestId/appointment/confirm',
        body: payload,
        idempotencyKey: key,
      );
      idempotencyKeyStore.clearOperation(opName);
      await loadDetail(requestId);
      return true;
    } on ScopeCancelledException {
      return false;
    } on ApiError catch (error) {
      _actionError = error;
      if (error.isConflict) {
        await loadDetail(requestId);
      }
      return false;
    } finally {
      _submitting = false;
      _safeNotify();
    }
  }

  Future<bool> rescheduleAppointment({
    required String requestId,
    required int expectedVersion,
    required DateTime preferredStartsAt,
    required DateTime preferredEndsAt,
    required String reason,
  }) async {
    _submitting = true;
    _actionError = null;
    _safeNotify();
    final payload = <String, Object>{
      'expected_version': expectedVersion,
      'preferred_starts_at': preferredStartsAt.toUtc().toIso8601String(),
      'preferred_ends_at': preferredEndsAt.toUtc().toIso8601String(),
      'reason': reason.trim(),
    };
    final opName = 'resident.service_request.appt.reschedule.$requestId';
    final key = idempotencyKeyStore.keyFor(operation: opName, payload: payload);
    try {
      await apiClient.postJson(
        '/resident/service-requests/$requestId/appointment/reschedule',
        body: payload,
        idempotencyKey: key,
      );
      idempotencyKeyStore.clearOperation(opName);
      await loadDetail(requestId);
      return true;
    } on ScopeCancelledException {
      return false;
    } on ApiError catch (error) {
      _actionError = error;
      if (error.isConflict) {
        await loadDetail(requestId);
      }
      return false;
    } finally {
      _submitting = false;
      _safeNotify();
    }
  }

  Future<bool> submitRecheck({
    required String requestId,
    required int expectedVersion,
    required String reason,
    PickedBinaryFile? photo,
  }) async {
    if (photo != null && photo.bytes.length > maxImageBytes) {
      _actionError = const ApiError(
        code: 'ERR-FILE-SIZE',
        message: 'Ảnh đã chọn vượt quá giới hạn dung lượng 10 MB.',
        status: 413,
      );
      _safeNotify();
      return false;
    }
    _submitting = true;
    _actionError = null;
    _safeNotify();
    final payload = <String, Object>{
      'expected_version': expectedVersion,
      'reason': reason.trim(),
      if (photo != null)
        'photo': <String, String>{
          'mime_type': photo.mimeType,
          'content': base64Encode(photo.bytes),
        },
    };
    final opName = 'resident.service_request.recheck.$requestId';
    final key = idempotencyKeyStore.keyFor(
      operation: opName,
      payload: <String, Object>{
        'expected_version': expectedVersion,
        'reason': reason.trim(),
        'photo_len': photo?.bytes.length ?? 0,
      },
    );
    try {
      await apiClient.postJson(
        '/resident/service-requests/$requestId/recheck',
        body: payload,
        idempotencyKey: key,
      );
      idempotencyKeyStore.clearOperation(opName);
      await loadDetail(requestId);
      return true;
    } on ScopeCancelledException {
      return false;
    } on ApiError catch (error) {
      _actionError = error;
      if (error.isConflict) {
        await loadDetail(requestId);
      }
      return false;
    } finally {
      _submitting = false;
      _safeNotify();
    }
  }

  Future<bool> submitPortalAction({
    required String requestId,
    required String action,
    required int expectedVersion,
    required String reason,
    Map<String, Object>? data,
  }) async {
    _submitting = true;
    _actionError = null;
    _safeNotify();
    final payload = <String, Object>{
      'action': action,
      'expected_version': expectedVersion,
      'reason': reason.trim(),
      'data': data ?? const <String, Object>{},
    };
    final opName = 'resident.service_request.action.$requestId.$action';
    final key = idempotencyKeyStore.keyFor(operation: opName, payload: payload);
    try {
      await apiClient.postJson(
        '/portal/requests/$requestId/messages',
        body: payload,
        idempotencyKey: key,
      );
      idempotencyKeyStore.clearOperation(opName);
      await loadDetail(requestId);
      if (_activeUnitId != null) {
        await loadList(unitId: _activeUnitId);
      }
      return true;
    } on ScopeCancelledException {
      return false;
    } on ApiError catch (error) {
      _actionError = error;
      if (error.isConflict) {
        await loadDetail(requestId);
      }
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
