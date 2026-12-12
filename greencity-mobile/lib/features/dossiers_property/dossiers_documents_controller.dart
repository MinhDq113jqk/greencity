import 'package:flutter/foundation.dart';

import '../../core/network/api_client.dart';
import '../../core/network/api_error.dart';
import '../../core/network/idempotency_key_store.dart';
import '../../core/security/device_platform.dart';
import 'dossiers_models.dart';

class DossiersDocumentsController extends ChangeNotifier {
  DossiersDocumentsController({
    required this.apiClient,
    required this.idempotencyKeyStore,
    required this.platformBridge,
  });

  static const int maxDocumentBytes = 10 * 1024 * 1024;
  static const int maxZipFiles = 20;
  static const int maxZipTotalBytes = 20 * 1024 * 1024;

  final GreenCityApiClient apiClient;
  final IdempotencyKeyStore idempotencyKeyStore;
  final DevicePlatformBridge platformBridge;

  List<PortalDossierItem> _dossiers = const <PortalDossierItem>[];
  PortalDossierItem? _activeDossierDetail;
  List<LeaseContractItem> _leases = const <LeaseContractItem>[];
  UnitHistoryBundle _unitHistory = UnitHistoryBundle.empty;
  List<ResidentDocumentItem> _documents = const <ResidentDocumentItem>[];
  String? _activeUnitId;
  int _dossiersPage = 1;
  bool _hasMoreDossiers = false;
  bool _loadingDossiers = false;
  bool _loadingProperty = false;
  bool _loadingDocuments = false;
  bool _submitting = false;
  ApiError? _lastError;
  String? _statusMessage;
  bool _disposed = false;

  List<PortalDossierItem> get dossiers => _dossiers;
  PortalDossierItem? get activeDossierDetail => _activeDossierDetail;
  List<LeaseContractItem> get leases => _leases;
  UnitHistoryBundle get unitHistory => _unitHistory;
  List<ResidentDocumentItem> get documents => _documents;
  bool get hasMoreDossiers => _hasMoreDossiers;
  bool get loadingDossiers => _loadingDossiers;
  bool get loadingProperty => _loadingProperty;
  bool get loadingDocuments => _loadingDocuments;
  bool get submitting => _submitting;
  ApiError? get lastError => _lastError;
  String? get statusMessage => _statusMessage;

  void clearFeedback() {
    _lastError = null;
    _statusMessage = null;
    _safeNotify();
  }

  void resetForScopeChange() {
    _dossiers = const <PortalDossierItem>[];
    _activeDossierDetail = null;
    _leases = const <LeaseContractItem>[];
    _unitHistory = UnitHistoryBundle.empty;
    _documents = const <ResidentDocumentItem>[];
    _activeUnitId = null;
    _dossiersPage = 1;
    _hasMoreDossiers = false;
    _loadingDossiers = false;
    _loadingProperty = false;
    _loadingDocuments = false;
    _submitting = false;
    _lastError = null;
    _statusMessage = null;
    _safeNotify();
  }

  Future<void> loadDossiers({
    required String unitId,
    String? kind,
    String? status,
    String? query,
    int page = 1,
  }) async {
    _activeUnitId = unitId;
    _loadingDossiers = true;
    _lastError = null;
    _safeNotify();
    try {
      final raw = await apiClient.getJson(
        '/portal/dossiers',
        queryParameters: <String, String?>{
          'unit_id': unitId,
          if (kind != null && kind.isNotEmpty) 'kind': kind,
          if (status != null && status.isNotEmpty) 'status': status,
          if (query != null && query.trim().isNotEmpty) 'q': query.trim(),
          'page': '$page',
          'page_size': '25',
        },
      );
      final parsed = (raw['items'] as List<dynamic>? ?? const <dynamic>[])
          .whereType<Map<String, dynamic>>()
          .map(PortalDossierItem.fromJson)
          .toList(growable: false);
      _dossiers = page == 1
          ? parsed
          : <PortalDossierItem>[..._dossiers, ...parsed];
      _dossiersPage = page;
      _hasMoreDossiers = raw['has_more'] == true;
    } on ScopeCancelledException {
      return;
    } on ApiError catch (error) {
      _lastError = error;
    } finally {
      _loadingDossiers = false;
      _safeNotify();
    }
  }

  Future<void> loadMoreDossiers({
    required String unitId,
    String? kind,
    String? status,
    String? query,
  }) async {
    if (!_hasMoreDossiers || _loadingDossiers) {
      return;
    }
    await loadDossiers(
      unitId: unitId,
      kind: kind,
      status: status,
      query: query,
      page: _dossiersPage + 1,
    );
  }

  Future<PortalDossierItem?> loadDossierDetail(String dossierId) async {
    _lastError = null;
    try {
      final raw = await apiClient.getJson('/portal/dossiers/$dossierId');
      _activeDossierDetail = PortalDossierItem.fromJson(raw);
      _safeNotify();
      return _activeDossierDetail;
    } on ScopeCancelledException {
      return null;
    } on ApiError catch (error) {
      _lastError = error;
      _safeNotify();
      return null;
    }
  }

  Future<PortalDossierItem?> createDossier({
    required String unitId,
    required String kind,
    required String title,
    required String validFrom,
    String? validTo,
    required Map<String, Object?> data,
  }) async {
    _submitting = true;
    _lastError = null;
    _statusMessage = null;
    _safeNotify();
    final trimmedValidTo = validTo?.trim();
    final payload = <String, Object>{
      'unit_id': unitId,
      'kind': kind,
      'title': title.trim(),
      'valid_from': validFrom.trim(),
      if (trimmedValidTo != null && trimmedValidTo.isNotEmpty)
        'valid_to': trimmedValidTo,
      'data': data,
    };
    final opName = 'portal.dossier.create.$kind';
    final key = idempotencyKeyStore.keyFor(operation: opName, payload: payload);
    try {
      final raw = await apiClient.postJson(
        '/portal/dossiers',
        body: payload,
        idempotencyKey: key,
      );
      idempotencyKeyStore.clearOperation(opName);
      final created = PortalDossierItem.fromJson(raw);
      _statusMessage = 'Đã lập hồ sơ thành công.';
      await loadDossiers(unitId: unitId);
      return created;
    } on ScopeCancelledException {
      return null;
    } on ApiError catch (error) {
      _lastError = error;
      return null;
    } finally {
      _submitting = false;
      _safeNotify();
    }
  }

  Future<bool> submitDossierAction({
    required String dossierId,
    required String action,
    required int expectedVersion,
    required String reason,
    Map<String, Object?> data = const <String, Object?>{},
  }) async {
    _submitting = true;
    _lastError = null;
    _statusMessage = null;
    _safeNotify();
    final payload = <String, Object>{
      'action': action,
      'expected_version': expectedVersion,
      'reason': reason.trim(),
      'data': data,
    };
    final opName = 'portal.dossier.action.$dossierId.$action';
    final key = idempotencyKeyStore.keyFor(operation: opName, payload: payload);
    try {
      await apiClient.postJson(
        '/portal/dossiers/$dossierId/actions',
        body: payload,
        idempotencyKey: key,
      );
      idempotencyKeyStore.clearOperation(opName);
      await loadDossierDetail(dossierId);
      if (_activeUnitId != null) {
        await loadDossiers(unitId: _activeUnitId!);
      }
      return true;
    } on ScopeCancelledException {
      return false;
    } on ApiError catch (error) {
      _lastError = error;
      if (error.isConflict) {
        await loadDossierDetail(dossierId);
      }
      return false;
    } finally {
      _submitting = false;
      _safeNotify();
    }
  }

  Future<void> loadPropertyAndLeases(String unitId) async {
    _activeUnitId = unitId;
    _loadingProperty = true;
    _lastError = null;
    _safeNotify();
    try {
      final results = await Future.wait<Map<String, dynamic>>(
        <Future<Map<String, dynamic>>>[
          apiClient.getJson(
            '/portal/property/leases',
            queryParameters: <String, String?>{'unit_id': unitId},
          ),
          apiClient.getJson('/portal/property/units/$unitId/history'),
        ],
      );
      _leases = (results[0]['items'] as List<dynamic>? ?? const <dynamic>[])
          .whereType<Map<String, dynamic>>()
          .map(LeaseContractItem.fromJson)
          .toList(growable: false);
      _unitHistory = UnitHistoryBundle.fromJson(results[1]);
    } on ScopeCancelledException {
      return;
    } on ApiError catch (error) {
      _lastError = error;
    } finally {
      _loadingProperty = false;
      _safeNotify();
    }
  }

  Future<void> loadDocuments(String unitId) async {
    _activeUnitId = unitId;
    _loadingDocuments = true;
    _lastError = null;
    _safeNotify();
    try {
      final raw = await apiClient.getJson(
        '/portal/documents',
        queryParameters: <String, String?>{'unit_id': unitId},
      );
      _documents = (raw['items'] as List<dynamic>? ?? const <dynamic>[])
          .whereType<Map<String, dynamic>>()
          .map(ResidentDocumentItem.fromJson)
          .toList(growable: false);
    } on ScopeCancelledException {
      return;
    } on ApiError catch (error) {
      _lastError = error;
    } finally {
      _loadingDocuments = false;
      _safeNotify();
    }
  }

  Future<ResidentDocumentItem?> uploadDocument({
    required String unitId,
    required String title,
    required PickedBinaryFile file,
    String? dossierId,
    String? replacesId,
  }) async {
    if (file.bytes.length > maxDocumentBytes) {
      _lastError = const ApiError(
        code: 'ERR-FILE-SIZE',
        message: 'Tài liệu vượt quá giới hạn 10 MB.',
        status: 413,
      );
      _safeNotify();
      return null;
    }
    _submitting = true;
    _lastError = null;
    _statusMessage = null;
    _safeNotify();
    final opName =
        'portal.document.upload.${replacesId ?? dossierId ?? unitId}';
    final key = idempotencyKeyStore.keyFor(
      operation: opName,
      payload: <String, Object>{
        'unit_id': unitId,
        'title': title.trim(),
        'file': file.fileName,
        'size': file.bytes.length,
        'replaces_id': replacesId ?? '',
        'dossier_id': dossierId ?? '',
      },
    );
    try {
      final raw = await apiClient.uploadRawBinary(
        '/portal/documents',
        bytes: file.bytes,
        contentType: file.mimeType,
        fileName: file.fileName,
        idempotencyKey: key,
        queryParameters: <String, String?>{
          'unit_id': unitId,
          'title': title.trim(),
          if (dossierId != null && dossierId.isNotEmpty) 'dossier_id': dossierId,
          if (replacesId != null && replacesId.isNotEmpty)
            'replaces_id': replacesId,
        },
      );
      idempotencyKeyStore.clearOperation(opName);
      final uploaded = ResidentDocumentItem.fromJson(raw);
      _statusMessage = 'Đã tải lên tài liệu phiên bản v${uploaded.contentVersion}.';
      await loadDocuments(unitId);
      return uploaded;
    } on ScopeCancelledException {
      return null;
    } on ApiError catch (error) {
      _lastError = error;
      return null;
    } finally {
      _submitting = false;
      _safeNotify();
    }
  }

  Future<bool> downloadAndOpenDocument({
    required ResidentDocumentItem document,
    required String unitId,
  }) async {
    _submitting = true;
    _lastError = null;
    _statusMessage = null;
    _safeNotify();
    try {
      final linkRaw = await apiClient.getJson(
        '/portal/documents/${document.id}/signed-link',
        queryParameters: <String, String?>{'unit_id': unitId},
      );
      final token = (linkRaw['token'] as String?) ?? '';
      if (token.isEmpty) {
        throw const ApiError(
          code: 'ERR-LINK-EXPIRED',
          message: 'Không nhận được liên kết tải xuống hợp lệ.',
          status: 410,
        );
      }
      final bytes = await apiClient.getBinary(
        '/portal/documents/${document.id}/download',
        queryParameters: <String, String?>{
          'token': token,
          'unit_id': unitId,
        },
      );
      return await platformBridge.saveAndOpenPrivateDownload(
        fileName: document.originalName,
        mimeType: document.mimeType,
        bytes: bytes,
      );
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

  Future<bool> exportDocumentsZip({
    required String unitId,
    required List<ResidentDocumentItem> selectedDocuments,
  }) async {
    if (selectedDocuments.isEmpty || selectedDocuments.length > maxZipFiles) {
      _lastError = const ApiError(
        code: 'ERR-BUNDLE-SIZE',
        message: 'Chọn từ 1 đến 20 tài liệu để xuất bộ nén ZIP.',
        status: 422,
      );
      _safeNotify();
      return false;
    }
    final totalBytes = selectedDocuments.fold<int>(
      0,
      (sum, item) => sum + item.sizeBytes,
    );
    if (totalBytes > maxZipTotalBytes) {
      _lastError = const ApiError(
        code: 'ERR-BUNDLE-SIZE',
        message: 'Tổng dung lượng bộ hồ sơ vượt giới hạn 20 MB.',
        status: 413,
      );
      _safeNotify();
      return false;
    }

    _submitting = true;
    _lastError = null;
    _statusMessage = null;
    _safeNotify();
    try {
      final zipBytes = await apiClient.postBinary(
        '/portal/control/documents/bundle',
        body: <String, Object>{
          'unit_id': unitId,
          'document_ids':
              selectedDocuments.map((doc) => doc.id).toList(growable: false),
        },
      );
      final opened = await platformBridge.saveAndOpenPrivateDownload(
        fileName: 'greencity-documents-bundle.zip',
        mimeType: 'application/zip',
        bytes: zipBytes,
      );
      _statusMessage = 'Đã xuất bộ nén ZIP gồm ${selectedDocuments.length} tài liệu.';
      return opened;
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
