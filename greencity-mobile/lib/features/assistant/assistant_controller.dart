import 'dart:async';

import 'package:flutter/foundation.dart';

import '../../core/network/api_client.dart';
import '../../core/network/api_error.dart';
import '../../core/network/idempotency_key_store.dart';
import '../../core/storage/local_stores.dart';
import 'assistant_models.dart';

class AssistantController extends ChangeNotifier {
  AssistantController({
    required this.apiClient,
    required this.idempotencyKeyStore,
    required this.historyStore,
  });

  final GreenCityApiClient apiClient;
  final IdempotencyKeyStore idempotencyKeyStore;
  final AssistantLocalHistoryStore historyStore;

  AssistantOptions? _options;
  List<AssistantChatTurn> _turns = const <AssistantChatTurn>[];
  List<WorkflowStepItem> _activeSteps = const <WorkflowStepItem>[];
  WorkflowCheckpointItem? _activeCheckpoint;
  String? _conversationId;
  int? _conversationVersion;
  KnowledgeAnswerResult? _knowledgeResult;

  bool _loadingOptions = false;
  bool _sending = false;
  bool _askingKnowledge = false;
  bool _resumingCheckpoint = false;
  ApiError? _lastError;
  SseConnection? _activeStream;
  bool _disposed = false;

  AssistantOptions? get options => _options;
  List<AssistantChatTurn> get turns => _turns;
  List<WorkflowStepItem> get activeSteps => _activeSteps;
  WorkflowCheckpointItem? get activeCheckpoint => _activeCheckpoint;
  String? get conversationId => _conversationId;
  int? get conversationVersion => _conversationVersion;
  KnowledgeAnswerResult? get knowledgeResult => _knowledgeResult;
  bool get loadingOptions => _loadingOptions;
  bool get sending => _sending;
  bool get askingKnowledge => _askingKnowledge;
  bool get resumingCheckpoint => _resumingCheckpoint;
  ApiError? get lastError => _lastError;

  void clearError() {
    _lastError = null;
    _safeNotify();
  }

  void resetForScopeChange() {
    _activeStream?.close();
    _activeStream = null;
    _options = null;
    _turns = const <AssistantChatTurn>[];
    _activeSteps = const <WorkflowStepItem>[];
    _activeCheckpoint = null;
    _conversationId = null;
    _conversationVersion = null;
    _knowledgeResult = null;
    _loadingOptions = false;
    _sending = false;
    _askingKnowledge = false;
    _resumingCheckpoint = false;
    _lastError = null;
    _safeNotify();
  }

  Future<void> initialize({String? unitId}) async {
    _loadingOptions = true;
    _lastError = null;
    _safeNotify();
    try {
      final stored = await historyStore.readMessages();
      if (_turns.isEmpty && stored.isNotEmpty) {
        _turns = stored
            .map(AssistantChatTurn.fromStorageJson)
            .toList(growable: false);
      }
      final raw = await apiClient.getJson(
        '/portal/assistant/options',
        queryParameters:
            unitId != null && unitId.isNotEmpty ? <String, String?>{'unit_id': unitId} : null,
      );
      _options = AssistantOptions.fromJson(raw);
    } on ScopeCancelledException {
      return;
    } on ApiError catch (error) {
      _lastError = error;
    } finally {
      _loadingOptions = false;
      _safeNotify();
    }
  }

  Future<void> startNewConversation() async {
    _activeStream?.close();
    _activeStream = null;
    _turns = const <AssistantChatTurn>[];
    _activeSteps = const <WorkflowStepItem>[];
    _activeCheckpoint = null;
    _conversationId = null;
    _conversationVersion = null;
    _lastError = null;
    await historyStore.clear();
    _safeNotify();
  }

  Future<void> sendMessage({
    required String query,
    String? unitId,
  }) async {
    final cleaned = query.trim();
    if (cleaned.isEmpty || _sending) {
      return;
    }
    _sending = true;
    _lastError = null;
    _activeSteps = const <WorkflowStepItem>[];
    final historySlice = _turns
        .where((t) => !t.isStreaming && t.content.trim().isNotEmpty)
        .toList();
    final recentHistory = historySlice.length > 8
        ? historySlice.sublist(historySlice.length - 8)
        : historySlice;
    final historyPayload = recentHistory
        .map(
          (t) => <String, String>{
            'role': t.role,
            'content': t.content.length > 2000
                ? t.content.substring(0, 2000)
                : t.content,
          },
        )
        .toList(growable: false);

    _turns = <AssistantChatTurn>[
      ..._turns,
      AssistantChatTurn(role: 'user', content: cleaned),
      const AssistantChatTurn(role: 'assistant', content: '', isStreaming: true),
    ];
    _safeNotify();

    try {
      final opts = _options;
      if (opts != null && opts.workflowEnabled && opts.streamingEnabled) {
        await _sendWorkflowStream(
          query: cleaned,
          unitId: unitId,
          history: historyPayload,
        );
      } else if (opts != null && opts.workflowEnabled) {
        await _sendWorkflowJson(
          query: cleaned,
          unitId: unitId,
          history: historyPayload,
        );
      } else {
        await _sendFallbackSupportOrChat(
          query: cleaned,
          unitId: unitId,
        );
      }
      await _persistTurns();
    } on ScopeCancelledException {
      return;
    } on ApiError catch (error) {
      _lastError = error;
      _dropTrailingEmptyPlaceholder();
    } finally {
      _sending = false;
      _safeNotify();
    }
  }

  Future<void> _sendWorkflowStream({
    required String query,
    required String? unitId,
    required List<Map<String, String>> history,
  }) async {
    final payload = <String, Object?>{
      'query': query,
      if (unitId != null && unitId.isNotEmpty) 'unit_id': unitId,
      'history': history,
      if (_conversationId != null) 'conversation_id': _conversationId,
      if (_conversationVersion != null)
        'expected_version': _conversationVersion,
    };
    final connection = await apiClient.openSseStream(
      method: 'POST',
      path: '/portal/assistant/workflow/stream',
      body: payload,
    );
    _activeStream = connection;
    final buffer = StringBuffer();
    final toolCards = <WorkflowToolCardItem>[];
    bool receivedFinish = false;

    try {
      await for (final frame in connection.frames) {
        final decoded = frame.data;
        if (decoded is! Map<String, dynamic>) {
          continue;
        }

        if (frame.event == 'step') {
          final item = WorkflowStepItem.fromJson(decoded);
          final idx = _activeSteps.indexWhere((s) => s.step == item.step);
          if (idx >= 0) {
            final copy = List<WorkflowStepItem>.of(_activeSteps);
            copy[idx] = item;
            _activeSteps = copy;
          } else {
            _activeSteps = <WorkflowStepItem>[..._activeSteps, item];
          }
          _safeNotify();
        } else if (frame.event == 'tool') {
          final card = WorkflowToolCardItem.fromJson(decoded);
          toolCards.add(card);
          _replaceLastTurn(
            _turns.last.copyWith(
              toolCards: List<WorkflowToolCardItem>.unmodifiable(toolCards),
            ),
          );
          _safeNotify();
        } else if (frame.event == 'text-delta') {
          final delta = decoded['delta'];
          if (delta is String && delta.isNotEmpty) {
            buffer.write(delta);
            _replaceLastTurn(
              _turns.last.copyWith(content: buffer.toString()),
            );
            _safeNotify();
          }
        } else if (frame.event == 'finish') {
          receivedFinish = true;
          _applyWorkflowResponse(decoded);
          _safeNotify();
        }
      }
      if (!receivedFinish && buffer.isNotEmpty) {
        _replaceLastTurn(
          _turns.last.copyWith(
            content: buffer.toString(),
            isStreaming: false,
          ),
        );
      }
    } finally {
      connection.close();
      if (identical(_activeStream, connection)) {
        _activeStream = null;
      }
    }
  }

  Future<void> _sendWorkflowJson({
    required String query,
    required String? unitId,
    required List<Map<String, String>> history,
  }) async {
    final payload = <String, Object?>{
      'query': query,
      if (unitId != null && unitId.isNotEmpty) 'unit_id': unitId,
      'history': history,
      if (_conversationId != null) 'conversation_id': _conversationId,
      if (_conversationVersion != null)
        'expected_version': _conversationVersion,
    };
    final body = await apiClient.postJson(
      '/portal/assistant/workflow',
      body: payload,
    );
    _applyWorkflowResponse(body);
  }

  Future<void> _sendFallbackSupportOrChat({
    required String query,
    required String? unitId,
  }) async {
    final supportPayload = <String, Object?>{
      'mode': 'SEARCH',
      'query': query,
      if (unitId != null && unitId.isNotEmpty) 'unit_id': unitId,
      if (_conversationId != null) 'conversation_id': _conversationId,
      if (_conversationVersion != null)
        'expected_version': _conversationVersion,
    };
    const opName = 'assistant.support.search';
    final key = idempotencyKeyStore.keyFor(
      operation: opName,
      payload: supportPayload,
    );
    try {
      final body = await apiClient.postJson(
        '/portal/assistant/support',
        body: supportPayload,
        idempotencyKey: key,
      );
      idempotencyKeyStore.clearOperation(opName);
      _conversationId = (body['id'] as String?) ?? _conversationId;
      _conversationVersion =
          (body['version'] as num?)?.toInt() ?? _conversationVersion;
      final messages = body['messages'];
      if (messages is List<dynamic> && messages.isNotEmpty) {
        final last = messages.last;
        if (last is Map<String, dynamic>) {
          final reply = (last['reply'] as String?) ?? '';
          final rawCites = last['citations'];
          final citations = rawCites is List<dynamic>
              ? rawCites
                  .whereType<Map<String, dynamic>>()
                  .map(WorkflowCitation.fromJson)
                  .toList(growable: false)
              : const <WorkflowCitation>[];
          _replaceLastTurn(
            AssistantChatTurn(
              role: 'assistant',
              content: reply,
              citations: citations,
            ),
          );
          return;
        }
      }
    } on ApiError catch (error) {
      if (error.status != 404 && error.status != 503) {
        rethrow;
      }
    }
    final chatBody = await apiClient.postJson(
      '/assistant/chat',
      body: <String, Object>{'message': query},
    );
    _replaceLastTurn(
      AssistantChatTurn(
        role: 'assistant',
        content: (chatBody['reply'] as String?) ?? '',
      ),
    );
  }

  void _applyWorkflowResponse(Map<String, dynamic> body) {
    _conversationId = (body['conversation_id'] as String?) ?? _conversationId;
    _conversationVersion =
        (body['conversation_version'] as num?)?.toInt() ?? _conversationVersion;
    final rawCitations = body['citations'];
    final citations = rawCitations is List<dynamic>
        ? rawCitations
            .whereType<Map<String, dynamic>>()
            .map(WorkflowCitation.fromJson)
            .toList(growable: false)
        : const <WorkflowCitation>[];
    final rawCards = body['tool_cards'];
    final cards = rawCards is List<dynamic>
        ? rawCards
            .whereType<Map<String, dynamic>>()
            .map(WorkflowToolCardItem.fromJson)
            .toList(growable: false)
        : const <WorkflowToolCardItem>[];
    final rawAction = body['proposed_action'];
    final proposed = rawAction is Map<String, dynamic>
        ? ProposedAssistantAction.fromJson(rawAction)
        : null;
    final rawCheckpoint = body['checkpoint'];
    if (rawCheckpoint is Map<String, dynamic>) {
      final cp = WorkflowCheckpointItem.fromJson(rawCheckpoint);
      _activeCheckpoint = cp.isAwaitingApproval ? cp : null;
    } else {
      _activeCheckpoint = null;
    }
    _replaceLastTurn(
      AssistantChatTurn(
        role: 'assistant',
        content: (body['reply'] as String?) ?? '',
        citations: citations,
        proposedAction: proposed,
        toolCards: cards,
        isStreaming: false,
      ),
    );
  }

  Future<WorkflowCheckpointItem?> resumeCheckpoint({
    required String decision,
    String? title,
    String? description,
    String? priority,
    String? unitId,
    String? categoryId,
    String? commercialCategory,
  }) async {
    final cp = _activeCheckpoint;
    if (cp == null || _conversationId == null || _conversationVersion == null) {
      return null;
    }
    final payload = <String, Object?>{
      'conversation_id': _conversationId,
      'expected_version': _conversationVersion,
      'checkpoint_id': cp.checkpointId,
      'decision': decision,
      if (title != null && title.trim().length >= 3) 'title': title.trim(),
      if (description != null && description.trim().length >= 3)
        'description': description.trim(),
      if (priority != null && priority.isNotEmpty) 'priority': priority,
      if (unitId != null && unitId.isNotEmpty) 'unit_id': unitId,
      if (categoryId != null && categoryId.isNotEmpty)
        'category_id': categoryId,
      if (commercialCategory != null && commercialCategory.isNotEmpty)
        'commercial_category': commercialCategory,
    };
    final opName = 'assistant.workflow.resume.${cp.checkpointId}.$decision';
    final key = idempotencyKeyStore.keyFor(
      operation: opName,
      payload: payload,
    );
    _resumingCheckpoint = true;
    _lastError = null;
    _safeNotify();
    try {
      final body = await apiClient.postJson(
        '/portal/assistant/workflow/resume',
        body: payload,
        idempotencyKey: key,
      );
      idempotencyKeyStore.clearOperation(opName);
      _conversationVersion =
          (body['conversation_version'] as num?)?.toInt() ??
              _conversationVersion;
      final rawCp = body['checkpoint'];
      final updatedCp = rawCp is Map<String, dynamic>
          ? WorkflowCheckpointItem.fromJson(rawCp)
          : null;
      _activeCheckpoint =
          updatedCp != null && updatedCp.isAwaitingApproval ? updatedCp : null;
      final rawCitations = body['citations'];
      final citations = rawCitations is List<dynamic>
          ? rawCitations
              .whereType<Map<String, dynamic>>()
              .map(WorkflowCitation.fromJson)
              .toList(growable: false)
          : const <WorkflowCitation>[];
      final reply = (body['reply'] as String?) ?? '';
      if (reply.isNotEmpty) {
        _turns = <AssistantChatTurn>[
          ..._turns,
          AssistantChatTurn(
            role: 'assistant',
            content: reply,
            citations: citations,
          ),
        ];
        await _persistTurns();
      }
      return updatedCp;
    } on ScopeCancelledException {
      return null;
    } on ApiError catch (error) {
      _lastError = error;
      return null;
    } finally {
      _resumingCheckpoint = false;
      _safeNotify();
    }
  }

  Future<void> askKnowledge({
    required String query,
    String? unitId,
  }) async {
    final cleaned = query.trim();
    if (cleaned.length < 3 || _askingKnowledge) {
      return;
    }
    _askingKnowledge = true;
    _lastError = null;
    _safeNotify();
    try {
      final body = await apiClient.postJson(
        '/portal/assistant/knowledge',
        body: <String, Object?>{
          'query': cleaned,
          if (unitId != null && unitId.isNotEmpty) 'unit_id': unitId,
        },
      );
      _knowledgeResult = KnowledgeAnswerResult.fromJson(body);
    } on ScopeCancelledException {
      return;
    } on ApiError catch (error) {
      _lastError = error;
    } finally {
      _askingKnowledge = false;
      _safeNotify();
    }
  }

  Future<CitationSourceDetail?> loadCitationSource(
    WorkflowCitation citation, {
    String? unitId,
  }) async {
    _lastError = null;
    _safeNotify();
    try {
      final body = await apiClient.getJson(
        '/portal/assistant/sources/${citation.source}/${citation.id}',
        queryParameters:
            unitId != null && unitId.isNotEmpty ? <String, String?>{'unit_id': unitId} : null,
      );
      final title = (body['title'] as String?) ??
          (body['brand_name'] as String?) ??
          citation.title;
      final content = (body['body'] as String?) ??
          (body['description'] as String?) ??
          (body['message'] as String?) ??
          citation.excerpt;
      final version = (body['version'] as num?)?.toInt();
      return CitationSourceDetail(
        title: title,
        body: content,
        citedVersion: citation.version,
        currentVersion: version,
      );
    } on ScopeCancelledException {
      return null;
    } on ApiError catch (error) {
      _lastError = error;
      _safeNotify();
      return null;
    }
  }

  void _replaceLastTurn(AssistantChatTurn turn) {
    if (_turns.isEmpty) {
      _turns = <AssistantChatTurn>[turn];
      return;
    }
    final next = List<AssistantChatTurn>.of(_turns);
    next[next.length - 1] = turn;
    _turns = next;
  }

  void _dropTrailingEmptyPlaceholder() {
    if (_turns.isNotEmpty &&
        _turns.last.role == 'assistant' &&
        _turns.last.content.trim().isEmpty) {
      _turns = _turns.sublist(0, _turns.length - 1);
    }
  }

  Future<void> _persistTurns() async {
    final finished = _turns
        .where((t) => !t.isStreaming && t.content.trim().isNotEmpty)
        .map((t) => t.toStorageJson())
        .toList(growable: false);
    await historyStore.saveMessages(finished);
  }

  void _safeNotify() {
    if (!_disposed) {
      notifyListeners();
    }
  }

  @override
  void dispose() {
    _disposed = true;
    _activeStream?.close();
    super.dispose();
  }
}
