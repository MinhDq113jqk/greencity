import 'package:flutter/foundation.dart';

import '../../core/network/api_client.dart';
import '../../core/network/api_error.dart';
import '../../core/network/idempotency_key_store.dart';
import 'commercial_models.dart';

class CommercialController extends ChangeNotifier {
  CommercialController({
    required this.apiClient,
    required this.idempotencyKeyStore,
  });

  static const List<String> categories = <String>[
    'GYM',
    'SUPERMARKET',
    'BEAUTY_SPA',
    'FNB',
    'CLINIC',
    'EDUCATION',
    'RETAIL',
    'OTHER',
  ];

  final GreenCityApiClient apiClient;
  final IdempotencyKeyStore idempotencyKeyStore;

  List<CommercialBusinessItem> _businesses = const <CommercialBusinessItem>[];
  List<CommercialBusinessItem> _recommendations =
      const <CommercialBusinessItem>[];
  List<AmenityProposalItem> _proposals = const <AmenityProposalItem>[];
  List<AmenityProposalItem> _similarProposals = const <AmenityProposalItem>[];
  String? _selectedCategory;
  String _searchQuery = '';
  bool _loadingDirectory = false;
  bool _loadingProposals = false;
  bool _checkingSimilar = false;
  bool _submitting = false;
  ApiError? _lastError;
  String? _statusMessage;
  bool _disposed = false;

  List<CommercialBusinessItem> get businesses => _businesses;
  List<CommercialBusinessItem> get recommendations => _recommendations;
  List<AmenityProposalItem> get proposals => _proposals;
  List<AmenityProposalItem> get similarProposals => _similarProposals;
  String? get selectedCategory => _selectedCategory;
  String get searchQuery => _searchQuery;
  bool get loadingDirectory => _loadingDirectory;
  bool get loadingProposals => _loadingProposals;
  bool get checkingSimilar => _checkingSimilar;
  bool get submitting => _submitting;
  ApiError? get lastError => _lastError;
  String? get statusMessage => _statusMessage;

  void clearFeedback() {
    _lastError = null;
    _statusMessage = null;
    _safeNotify();
  }

  void clearSimilarProposals() {
    _similarProposals = const <AmenityProposalItem>[];
    _safeNotify();
  }

  void resetForScopeChange() {
    _businesses = const <CommercialBusinessItem>[];
    _recommendations = const <CommercialBusinessItem>[];
    _proposals = const <AmenityProposalItem>[];
    _similarProposals = const <AmenityProposalItem>[];
    _selectedCategory = null;
    _searchQuery = '';
    _loadingDirectory = false;
    _loadingProposals = false;
    _checkingSimilar = false;
    _submitting = false;
    _lastError = null;
    _statusMessage = null;
    _safeNotify();
  }

  Future<void> loadDirectory({
    required String unitId,
    String? category,
    String? query,
    bool updateFilters = false,
  }) async {
    if (updateFilters) {
      _selectedCategory = category;
      _searchQuery = (query ?? '').trim();
    }
    _loadingDirectory = true;
    _lastError = null;
    _safeNotify();
    try {
      final dirParams = <String, String?>{};
      if (_selectedCategory != null && _selectedCategory!.isNotEmpty) {
        dirParams['category'] = _selectedCategory;
      }
      if (_searchQuery.isNotEmpty) {
        dirParams['q'] = _searchQuery;
      }
      final responses = await Future.wait<Map<String, dynamic>>(
        <Future<Map<String, dynamic>>>[
          apiClient.getJson(
            '/resident/businesses',
            queryParameters: dirParams.isEmpty ? null : dirParams,
          ),
          apiClient.getJson(
            '/resident/businesses/recommendations',
            queryParameters: <String, String?>{
              'unit_id': unitId,
              'limit': '4',
            },
          ),
        ],
      );
      _businesses = _parseList(responses[0], CommercialBusinessItem.fromJson);
      _recommendations =
          _parseList(responses[1], CommercialBusinessItem.fromJson);
    } on ScopeCancelledException {
      return;
    } on ApiError catch (error) {
      _lastError = error;
    } finally {
      _loadingDirectory = false;
      _safeNotify();
    }
  }

  Future<void> loadProposals({
    required String unitId,
    String? targetBuildingId,
    String? status,
  }) async {
    _loadingProposals = true;
    _lastError = null;
    _safeNotify();
    try {
      final params = <String, String?>{'unit_id': unitId};
      if (targetBuildingId != null && targetBuildingId.isNotEmpty) {
        params['target_building_id'] = targetBuildingId;
      }
      if (status != null && status.isNotEmpty) {
        params['status'] = status;
      }
      final body = await apiClient.getJson(
        '/resident/amenity-proposals',
        queryParameters: params,
      );
      _proposals = _parseList(body, AmenityProposalItem.fromJson);
    } on ScopeCancelledException {
      return;
    } on ApiError catch (error) {
      _lastError = error;
    } finally {
      _loadingProposals = false;
      _safeNotify();
    }
  }

  Future<List<AmenityProposalItem>> checkSimilarProposals({
    required String unitId,
    required String category,
    required String title,
    String description = '',
    String? targetBuildingId,
  }) async {
    _checkingSimilar = true;
    _lastError = null;
    _safeNotify();
    try {
      final payload = <String, Object?>{
        'unit_id': unitId,
        'category': category,
        'title': title.trim(),
        'description': description.trim(),
        if (targetBuildingId != null && targetBuildingId.isNotEmpty)
          'target_building_id': targetBuildingId,
      };
      final body = await apiClient.postJson(
        '/resident/amenity-proposals/check-similar',
        body: payload,
      );
      _similarProposals = _parseList(body, AmenityProposalItem.fromJson);
      return _similarProposals;
    } on ScopeCancelledException {
      return const <AmenityProposalItem>[];
    } on ApiError catch (error) {
      _lastError = error;
      return const <AmenityProposalItem>[];
    } finally {
      _checkingSimilar = false;
      _safeNotify();
    }
  }

  Future<bool> createProposal({
    required String unitId,
    required String category,
    required String title,
    required String description,
    String? preferredHoursNote,
    String? targetBuildingId,
  }) async {
    final trimmedTitle = title.trim();
    final trimmedDescription = description.trim();
    final trimmedHours = preferredHoursNote?.trim();
    final payload = <String, Object?>{
      'unit_id': unitId,
      'category': category,
      'title': trimmedTitle,
      'description': trimmedDescription,
      if (trimmedHours != null && trimmedHours.isNotEmpty)
        'preferred_hours_note': trimmedHours,
      if (targetBuildingId != null && targetBuildingId.isNotEmpty)
        'target_building_id': targetBuildingId,
    };
    const opName = 'resident.amenity_proposals.create';
    final key = idempotencyKeyStore.keyFor(
      operation: opName,
      payload: payload,
    );
    _submitting = true;
    _lastError = null;
    _statusMessage = null;
    _safeNotify();
    try {
      final body = await apiClient.postJson(
        '/resident/amenity-proposals',
        body: payload,
        idempotencyKey: key,
      );
      idempotencyKeyStore.clearOperation(opName);
      final created = AmenityProposalItem.fromJson(body);
      _proposals = <AmenityProposalItem>[
        created,
        ..._proposals.where((item) => item.id != created.id),
      ];
      _similarProposals = const <AmenityProposalItem>[];
      _statusMessage = trimmedTitle;
      return true;
    } on ScopeCancelledException {
      return false;
    } on ApiError catch (error) {
      if (error.isConflict) {
        await loadProposals(unitId: unitId);
      }
      _lastError = error;
      return false;
    } finally {
      _submitting = false;
      _safeNotify();
    }
  }

  Future<bool> toggleVote({
    required String unitId,
    required AmenityProposalItem proposal,
  }) async {
    final withdraw = proposal.viewerUnitSupported;
    final opName = withdraw
        ? 'resident.amenity_proposals.vote_withdraw.${proposal.id}'
        : 'resident.amenity_proposals.vote.${proposal.id}';
    final path = withdraw
        ? '/resident/amenity-proposals/${proposal.id}/votes/withdraw'
        : '/resident/amenity-proposals/${proposal.id}/votes';
    final payload = <String, Object?>{'unit_id': unitId};
    final keyPayload = <String, Object?>{
      'proposal_id': proposal.id,
      'unit_id': unitId,
      'supported': proposal.viewerUnitSupported,
    };
    final key = idempotencyKeyStore.keyFor(
      operation: opName,
      payload: keyPayload,
    );
    _submitting = true;
    _lastError = null;
    _statusMessage = null;
    _safeNotify();
    try {
      final body = await apiClient.postJson(
        path,
        body: payload,
        idempotencyKey: key,
      );
      idempotencyKeyStore.clearOperation(opName);
      final updated = AmenityProposalItem.fromJson(body);
      _proposals = _proposals
          .map((item) => item.id == updated.id ? updated : item)
          .toList(growable: false);
      _similarProposals = _similarProposals
          .map((item) => item.id == updated.id ? updated : item)
          .toList(growable: false);
      return true;
    } on ScopeCancelledException {
      return false;
    } on ApiError catch (error) {
      if (error.isConflict) {
        await loadProposals(unitId: unitId);
      }
      _lastError = error;
      return false;
    } finally {
      _submitting = false;
      _safeNotify();
    }
  }

  List<T> _parseList<T>(
    Map<String, dynamic> body,
    T Function(Map<String, dynamic>) parser,
  ) {
    final raw = body['items'];
    if (raw is! List<dynamic>) {
      return const [];
    }
    return raw
        .whereType<Map<String, dynamic>>()
        .map(parser)
        .toList(growable: false);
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
