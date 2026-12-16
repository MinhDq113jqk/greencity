import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:uuid/uuid.dart';

import '../../core/network/api_client.dart';
import '../../core/network/api_error.dart';
import '../../core/realtime/realtime_hub.dart';
import '../../core/security/device_platform.dart';
import 'support_chat_models.dart';

class SupportChatController extends ChangeNotifier {
  SupportChatController({
    required this.apiClient,
    required this.realtimeHub,
    this.platformBridge,
  }) {
    _realtimeSub = realtimeHub.events.listen((event) {
      if (_activeUnitId == null) {
        return;
      }
      if (event.kind == 'support_chat') {
        unawaited(resyncAfterRealtimeOrResume());
      } else if (event.kind == 'support_call') {
        unawaited(loadInbox(_activeUnitId));
      }
    });
  }

  static const int maxImageBytes = 10 * 1024 * 1024;
  static const Uuid _uuid = Uuid();

  final GreenCityApiClient apiClient;
  final RealtimeHub realtimeHub;
  final DevicePlatformBridge? platformBridge;

  StreamSubscription<RealtimeUpdateEvent>? _realtimeSub;
  SupportInboxState _inbox = SupportInboxState.empty;
  String? _activeUnitId;
  String? _selectedChatId;
  int? _seenUnreadTotal;
  bool _composingNewChat = false;
  List<SupportChatMessageItem> _messages = const <SupportChatMessageItem>[];
  List<PendingOutgoingChatMessage> _pendingOutgoing =
      const <PendingOutgoingChatMessage>[];
  int? _nextBeforeSequence;
  int _lastKnownSequence = 0;
  bool _loadingInbox = false;
  bool _loadingMessages = false;
  bool _loadingOlder = false;
  bool _sending = false;
  bool _submittingAction = false;
  bool _screenVisible = false;
  bool _appInForeground = true;
  ApiError? _lastError;
  bool _disposed = false;

  SupportInboxState get inbox => _inbox;
  String? get activeUnitId => _activeUnitId;
  String? get selectedChatId => _selectedChatId;
  bool get composingNewChat => _composingNewChat;
  List<SupportChatMessageItem> get messages => _messages;
  List<PendingOutgoingChatMessage> get pendingOutgoing => _pendingOutgoing;
  bool get hasMoreOlder => _nextBeforeSequence != null;
  int get lastKnownSequence => _lastKnownSequence;
  int get unreadTotal => _inbox.unreadTotal;
  bool get loadingInbox => _loadingInbox;
  bool get loadingMessages => _loadingMessages;
  bool get loadingOlder => _loadingOlder;
  bool get sending => _sending;
  bool get submittingAction => _submittingAction;
  bool get screenVisible => _screenVisible;
  bool get appInForeground => _appInForeground;
  bool get isActivelyViewing => _screenVisible && _appInForeground;
  ApiError? get lastError => _lastError;

  SupportChatSummary? get incomingCallChat {
    for (final chat in _inbox.chats) {
      if (!chat.isClosed && chat.incomingCall) {
        return chat;
      }
    }
    return null;
  }

  SupportChatSummary? get activeChat {
    if (_composingNewChat) {
      return null;
    }
    if (_selectedChatId != null) {
      for (final chat in _inbox.chats) {
        if (chat.id == _selectedChatId) {
          return chat;
        }
      }
    }
    return _inbox.chats.isNotEmpty ? _inbox.chats.first : null;
  }

  void setScreenVisible(bool visible) {
    _screenVisible = visible;
    if (isActivelyViewing && activeChat != null && activeChat!.unreadCount > 0) {
      unawaited(markRead(activeChat!.id));
    }
  }

  void setAppInForeground(bool value) {
    if (_appInForeground == value) {
      return;
    }
    _appInForeground = value;
    if (isActivelyViewing && activeChat != null && activeChat!.unreadCount > 0) {
      unawaited(markRead(activeChat!.id));
    }
  }

  void clearError() {
    _lastError = null;
    _safeNotify();
  }

  void startNewConversationDraft() {
    _composingNewChat = true;
    _selectedChatId = null;
    _messages = const <SupportChatMessageItem>[];
    _nextBeforeSequence = null;
    _lastKnownSequence = 0;
    _lastError = null;
    _safeNotify();
  }

  void resetForScopeChange() {
    _inbox = SupportInboxState.empty;
    _activeUnitId = null;
    _selectedChatId = null;
    _seenUnreadTotal = null;
    _composingNewChat = false;
    _messages = const <SupportChatMessageItem>[];
    _pendingOutgoing = const <PendingOutgoingChatMessage>[];
    _nextBeforeSequence = null;
    _lastKnownSequence = 0;
    _loadingInbox = false;
    _loadingMessages = false;
    _loadingOlder = false;
    _sending = false;
    _submittingAction = false;
    _lastError = null;
    _safeNotify();
  }

  Future<void> loadInbox(
    String? unitId, {
    bool openActiveConversation = false,
  }) async {
    if (_activeUnitId != unitId) {
      _seenUnreadTotal = null;
    }
    _activeUnitId = unitId;
    if (unitId == null || unitId.isEmpty) {
      resetForScopeChange();
      return;
    }
    _loadingInbox = true;
    _lastError = null;
    _safeNotify();
    try {
      final raw = await apiClient.getJson('/support-chat/resident/$unitId');
      final nextInbox = SupportInboxState.fromJson(raw);
      final previousUnread = _seenUnreadTotal;
      _inbox = nextInbox;
      _seenUnreadTotal = nextInbox.unreadTotal;
      if (!_composingNewChat) {
        final hasSelected = _selectedChatId != null &&
            _inbox.chats.any((chat) => chat.id == _selectedChatId);
        if (!hasSelected) {
          _selectedChatId = _inbox.chats.isNotEmpty ? _inbox.chats.first.id : null;
        }
      }
      if (previousUnread != null &&
          nextInbox.unreadTotal > previousUnread &&
          !isActivelyViewing &&
          platformBridge != null) {
        final previewChat = activeChat ?? (nextInbox.chats.isNotEmpty ? nextInbox.chats.first : null);
        final preview = previewChat?.lastMessagePreview?.trim();
        unawaited(
          platformBridge!.showSystemNotification(
            title: 'Tin nhắn mới từ Chăm sóc khách hàng',
            body: (preview != null && preview.isNotEmpty)
                ? preview
                : 'Bạn có tin nhắn hỗ trợ mới.',
            tag: 'resident-chat:${previewChat?.id ?? unitId}',
          ),
        );
      }
    } on ScopeCancelledException {
      return;
    } on ApiError catch (error) {
      _lastError = error;
    } finally {
      _loadingInbox = false;
      _safeNotify();
    }

    if (openActiveConversation && _selectedChatId != null && !_composingNewChat) {
      await openConversation(_selectedChatId!);
    }
  }

  Future<void> openConversation(String chatId) async {
    _composingNewChat = false;
    _selectedChatId = chatId;
    _loadingMessages = true;
    _lastError = null;
    _safeNotify();
    try {
      final raw = await apiClient.getJson(
        '/support-chat/resident/conversations/$chatId/messages',
      );
      final incoming = (raw['items'] as List<dynamic>? ?? const <dynamic>[])
          .whereType<Map<String, dynamic>>()
          .map(SupportChatMessageItem.fromJson)
          .toList(growable: false);
      _messages = incoming;
      _nextBeforeSequence = raw['before'] as int?;
      _lastKnownSequence = _computeLastSequence(
        incoming,
        (raw['last_sequence'] as int?) ?? 0,
      );
      if (isActivelyViewing && _lastKnownSequence > 0) {
        unawaited(markRead(chatId, sequence: _lastKnownSequence));
      }
    } on ScopeCancelledException {
      return;
    } on ApiError catch (error) {
      _lastError = error;
    } finally {
      _loadingMessages = false;
      _safeNotify();
    }
  }

  Future<void> loadOlderMessages() async {
    final chatId = _selectedChatId;
    final beforeSeq = _nextBeforeSequence;
    if (chatId == null || beforeSeq == null || _loadingOlder) {
      return;
    }
    _loadingOlder = true;
    _safeNotify();
    try {
      final raw = await apiClient.getJson(
        '/support-chat/resident/conversations/$chatId/messages',
        queryParameters: <String, String?>{'before': '$beforeSeq'},
      );
      final older = (raw['items'] as List<dynamic>? ?? const <dynamic>[])
          .whereType<Map<String, dynamic>>()
          .map(SupportChatMessageItem.fromJson)
          .toList(growable: false);
      _messages = _mergeMessages(older, _messages);
      _nextBeforeSequence = raw['before'] as int?;
    } on ScopeCancelledException {
      return;
    } on ApiError catch (error) {
      _lastError = error;
    } finally {
      _loadingOlder = false;
      _safeNotify();
    }
  }

  Future<void> catchUpActiveChat() async {
    final chatId = _selectedChatId;
    if (chatId == null || _composingNewChat) {
      return;
    }
    if (_messages.isEmpty && _lastKnownSequence == 0) {
      await openConversation(chatId);
      return;
    }

    var cursor = _lastKnownSequence;
    var hasMore = true;
    var guard = 0;
    try {
      while (hasMore && guard < 10) {
        guard += 1;
        final raw = await apiClient.getJson(
          '/support-chat/resident/conversations/$chatId/messages',
          queryParameters: <String, String?>{'after': '$cursor'},
        );
        final incoming = (raw['items'] as List<dynamic>? ?? const <dynamic>[])
            .whereType<Map<String, dynamic>>()
            .map(SupportChatMessageItem.fromJson)
            .toList(growable: false);
        if (incoming.isNotEmpty) {
          _messages = _mergeMessages(_messages, incoming);
          cursor = _computeLastSequence(_messages, cursor);
          _lastKnownSequence = cursor;
        } else {
          final serverLast = (raw['last_sequence'] as int?) ?? cursor;
          if (serverLast > _lastKnownSequence) {
            _lastKnownSequence = serverLast;
          }
        }
        hasMore = raw['has_more_after'] == true && incoming.isNotEmpty;
      }
      _safeNotify();
      if (isActivelyViewing && _lastKnownSequence > 0) {
        unawaited(markRead(chatId, sequence: _lastKnownSequence));
      }
    } on ScopeCancelledException {
      return;
    } on ApiError catch (error) {
      _lastError = error;
      _safeNotify();
    }
  }

  Future<void> resyncAfterRealtimeOrResume() async {
    final unitId = _activeUnitId;
    if (unitId == null || unitId.isEmpty) {
      return;
    }
    await loadInbox(unitId);
    if (_selectedChatId != null && !_composingNewChat) {
      await catchUpActiveChat();
    }
  }

  Future<bool> sendText({
    required String unitId,
    required String body,
  }) async {
    final trimmed = body.trim();
    if (trimmed.isEmpty) {
      return false;
    }
    final active = activeChat;
    final targetChatId = (active != null && !active.isClosed) ? active.id : null;
    final pending = PendingOutgoingChatMessage(
      clientMessageId: _uuid.v4(),
      unitId: unitId,
      chatId: targetChatId,
      isImage: false,
      body: trimmed,
      failed: false,
      createdAt: DateTime.now().toUtc(),
    );
    _pendingOutgoing = <PendingOutgoingChatMessage>[..._pendingOutgoing, pending];
    return _dispatchPending(pending);
  }

  Future<bool> sendImage({
    required String unitId,
    required PickedBinaryFile file,
    String? caption,
  }) async {
    if (file.bytes.length > maxImageBytes) {
      _lastError = const ApiError(
        code: 'ERR-FILE-SIZE',
        message: 'Ảnh đã chọn vượt quá giới hạn dung lượng 10 MB.',
        status: 413,
      );
      _safeNotify();
      return false;
    }
    final active = activeChat;
    final targetChatId = (active != null && !active.isClosed) ? active.id : null;
    final pending = PendingOutgoingChatMessage(
      clientMessageId: _uuid.v4(),
      unitId: unitId,
      chatId: targetChatId,
      isImage: true,
      body: (caption ?? '').trim(),
      failed: false,
      createdAt: DateTime.now().toUtc(),
      idempotencyKey: _uuid.v4(),
      fileName: file.fileName,
      mimeType: file.mimeType,
      bytes: file.bytes,
    );
    _pendingOutgoing = <PendingOutgoingChatMessage>[..._pendingOutgoing, pending];
    return _dispatchPending(pending);
  }

  Future<bool> retryPendingMessage(String clientMessageId) async {
    PendingOutgoingChatMessage? target;
    for (final entry in _pendingOutgoing) {
      if (entry.clientMessageId == clientMessageId) {
        target = entry;
        break;
      }
    }
    if (target == null) {
      return false;
    }
    final retrying = target.copyWith(failed: false);
    _replacePending(retrying);
    return _dispatchPending(retrying);
  }

  Future<bool> _dispatchPending(PendingOutgoingChatMessage pending) async {
    _sending = true;
    _lastError = null;
    _safeNotify();
    try {
      final Map<String, dynamic> response;
      if (pending.isImage) {
        response = await apiClient.uploadRawBinary(
          '/support-chat/resident/attachments',
          bytes: pending.bytes!,
          contentType: pending.mimeType ?? 'image/jpeg',
          fileName: pending.fileName ?? 'image.jpg',
          idempotencyKey: pending.idempotencyKey ?? pending.clientMessageId,
          messageCaption: pending.body.isEmpty ? null : pending.body,
          queryParameters: <String, String?>{
            'unit_id': pending.unitId,
            'client_message_id': pending.clientMessageId,
            if (pending.chatId != null) 'chat_id': pending.chatId,
          },
        );
      } else {
        response = await apiClient.postJson(
          '/support-chat/resident/messages',
          body: <String, Object>{
            'unit_id': pending.unitId,
            'client_message_id': pending.clientMessageId,
            'body': pending.body,
            if (pending.chatId != null) 'chat_id': pending.chatId!,
          },
        );
      }
      final returnedChatId = response['chat_id'] as String?;
      _removePending(pending.clientMessageId);
      _composingNewChat = false;
      if (returnedChatId != null && returnedChatId.isNotEmpty) {
        final isDifferentChat = _selectedChatId != returnedChatId;
        _selectedChatId = returnedChatId;
        await loadInbox(pending.unitId);
        if (isDifferentChat) {
          await openConversation(returnedChatId);
        } else {
          await catchUpActiveChat();
        }
      } else {
        await resyncAfterRealtimeOrResume();
      }
      return true;
    } on ScopeCancelledException {
      return false;
    } on ApiError catch (error) {
      _lastError = error;
      _replacePending(pending.copyWith(failed: true));
      return false;
    } finally {
      _sending = false;
      _safeNotify();
    }
  }

  Future<void> markRead(String chatId, {int? sequence}) async {
    try {
      final raw = await apiClient.postJson(
        '/support-chat/resident/conversations/$chatId/read',
        body: sequence == null
            ? const <String, Object>{}
            : <String, Object>{'sequence': sequence},
      );
      final updatedUnread = (raw['unread_count'] as int?) ?? 0;
      final updatedReadSeq = (raw['read_sequence'] as int?) ?? 0;
      final updatedChats = _inbox.chats.map((chat) {
        if (chat.id != chatId) {
          return chat;
        }
        return SupportChatSummary(
          id: chat.id,
          unitId: chat.unitId,
          unitNumber: chat.unitNumber,
          buildingId: chat.buildingId,
          buildingCode: chat.buildingCode,
          buildingName: chat.buildingName,
          status: chat.status,
          assignedStaffName: chat.assignedStaffName,
          queuePosition: chat.queuePosition,
          unreadCount: updatedUnread,
          lastSequence: chat.lastSequence,
          readSequence: updatedReadSeq,
          lastMessagePreview: chat.lastMessagePreview,
          lastMessageAt: chat.lastMessageAt,
          lastSender: chat.lastSender,
          createdAt: chat.createdAt,
          updatedAt: chat.updatedAt,
          incomingCall: chat.incomingCall,
          activeCall: chat.activeCall,
          linkedServiceRequest: chat.linkedServiceRequest,
          csatScore: chat.csatScore,
          csatComment: chat.csatComment,
          csatSubmittedAt: chat.csatSubmittedAt,
        );
      }).toList(growable: false);
      final totalUnread = updatedChats.fold<int>(
        0,
        (sum, item) => sum + item.unreadCount,
      );
      _inbox = SupportInboxState(
        voiceEnabled: _inbox.voiceEnabled,
        staffOnDutyCount: _inbox.staffOnDutyCount,
        hasStaffOnDuty: _inbox.hasStaffOnDuty,
        unreadTotal: totalUnread,
        chats: updatedChats,
      );
      _seenUnreadTotal = totalUnread;
      _safeNotify();
    } catch (_) {}
  }

  Future<bool> closeConversation(String chatId) async {
    _submittingAction = true;
    _lastError = null;
    _safeNotify();
    try {
      await apiClient.postJson('/support-chat/resident/conversations/$chatId/close');
      await resyncAfterRealtimeOrResume();
      return true;
    } on ScopeCancelledException {
      return false;
    } on ApiError catch (error) {
      _lastError = error;
      return false;
    } finally {
      _submittingAction = false;
      _safeNotify();
    }
  }

  Future<bool> submitCsat({
    required String chatId,
    required int score,
    String? comment,
  }) async {
    _submittingAction = true;
    _lastError = null;
    _safeNotify();
    final trimmed = comment?.trim();
    try {
      await apiClient.postJson(
        '/support-chat/resident/conversations/$chatId/csat',
        body: <String, Object>{
          'score': score,
          if (trimmed != null && trimmed.isNotEmpty) 'comment': trimmed,
        },
      );
      if (_activeUnitId != null) {
        await loadInbox(_activeUnitId);
      }
      return true;
    } on ScopeCancelledException {
      return false;
    } on ApiError catch (error) {
      _lastError = error;
      return false;
    } finally {
      _submittingAction = false;
      _safeNotify();
    }
  }

  List<SupportChatMessageItem> _mergeMessages(
    List<SupportChatMessageItem> first,
    List<SupportChatMessageItem> second,
  ) {
    final bySequence = <int, SupportChatMessageItem>{};
    for (final item in first) {
      bySequence[item.sequence] = item;
    }
    for (final item in second) {
      bySequence[item.sequence] = item;
    }
    final ordered = bySequence.values.toList()
      ..sort((a, b) => a.sequence.compareTo(b.sequence));
    return ordered;
  }

  int _computeLastSequence(List<SupportChatMessageItem> items, int fallback) {
    var highest = fallback;
    for (final item in items) {
      if (item.sequence > highest) {
        highest = item.sequence;
      }
    }
    return highest;
  }

  void _replacePending(PendingOutgoingChatMessage updated) {
    _pendingOutgoing = _pendingOutgoing
        .map(
          (item) => item.clientMessageId == updated.clientMessageId ? updated : item,
        )
        .toList(growable: false);
    _safeNotify();
  }

  void _removePending(String clientMessageId) {
    _pendingOutgoing = _pendingOutgoing
        .where((item) => item.clientMessageId != clientMessageId)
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
    unawaited(_realtimeSub?.cancel());
    super.dispose();
  }
}
