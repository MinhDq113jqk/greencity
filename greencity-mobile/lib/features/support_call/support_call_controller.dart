import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:uuid/uuid.dart';

import '../../core/network/api_client.dart';
import '../../core/network/api_error.dart';
import '../../core/realtime/realtime_hub.dart';
import 'sdp_sanitizer.dart';
import 'voice_media_engine.dart';

class SupportCallSnapshot {
  const SupportCallSnapshot({
    required this.id,
    required this.state,
    required this.caller,
    required this.acceptedAt,
    required this.reason,
    required this.durationSeconds,
    required this.offer,
    required this.answer,
  });

  final String id;
  final String state;
  final String caller;
  final DateTime? acceptedAt;
  final String? reason;
  final int? durationSeconds;
  final String? offer;
  final String? answer;

  bool get isRinging => state == 'ringing';
  bool get isAccepted => state == 'accepted';
  bool get isEnded => state == 'ended';
  bool get isIncoming => isRinging && caller == 'staff';
  bool get isOutgoing => isRinging && caller == 'resident';

  factory SupportCallSnapshot.fromJson(Map<String, dynamic> json) {
    final acceptedRaw = json['accepted_at'] as String?;
    return SupportCallSnapshot(
      id: (json['id'] as String?) ?? '',
      state: (json['state'] as String?) ?? 'ended',
      caller: (json['caller'] as String?) ?? '',
      acceptedAt:
          acceptedRaw != null ? DateTime.tryParse(acceptedRaw) : null,
      reason: json['reason'] as String?,
      durationSeconds: (json['duration_seconds'] as num?)?.toInt(),
      offer: json['offer'] as String?,
      answer: json['answer'] as String?,
    );
  }
}

class SupportCallController extends ChangeNotifier {
  SupportCallController({
    required this.apiClient,
    required this.realtimeHub,
    required this.audioBridge,
    required this.mediaEngine,
    this.heartbeatInterval = const Duration(seconds: 18),
    this.pollInterval = const Duration(seconds: 3),
    this.leaseTimeout = const Duration(seconds: 40),
    Uuid? uuid,
  }) : _uuid = uuid ?? const Uuid() {
    _realtimeSub = realtimeHub.events.listen(_handleRealtimeEvent);
    _audioSub = audioBridge.interruptions.listen(_handleAudioInterruption);
  }

  final GreenCityApiClient apiClient;
  final RealtimeHub realtimeHub;
  final CallAudioBridge audioBridge;
  final VoiceMediaEngine mediaEngine;
  final Duration heartbeatInterval;
  final Uuid _uuid;
  final Duration pollInterval;
  final Duration leaseTimeout;
  Timer? _pollTimer;
  Timer? _leaseTimer;
  int? _pollingRevision;
  int? _heartbeatInFlight;
  int _mediaRevision = 0;
  String? _localCallId;
  String? _dismissedCallId;
  String? _ringingCallId;
  String? _mutedRingCallId;
  bool _ending = false;
  bool _failedWhileStarting = false;
  CallMediaState _mediaState = CallMediaState.connecting;

  StreamSubscription<RealtimeUpdateEvent>? _realtimeSub;
  StreamSubscription<CallAudioInterruptionType>? _audioSub;
  Timer? _heartbeatTimer;
  Timer? _heartbeatRetry;
  Timer? _durationTimer;

  String? _boundChatId;
  bool _voiceEnabled = false;
  bool _available = false;
  SupportCallSnapshot? _call;
  String? _appliedAnswerCallId;
  bool _busy = false;
  bool _audioSessionActive = false;
  bool _muted = false;
  bool _gsmPaused = false;
  CallAudioRoute _audioRoute = CallAudioRoute.earpiece;
  List<CallAudioRoute> _availableRoutes = const <CallAudioRoute>[
    CallAudioRoute.earpiece,
    CallAudioRoute.speaker,
  ];
  int _elapsedSeconds = 0;
  int _chatRevision = 0;
  int _refreshRevision = 0;
  ApiError? _lastError;
  String? _statusNotice;
  bool _disposed = false;

  String? get boundChatId => _boundChatId;
  bool get voiceEnabled => _voiceEnabled;
  bool get isVoiceSupported => mediaEngine.isAvailable;
  bool get available => _available;
  SupportCallSnapshot? get call => _call;
  bool get busy => _busy;
  CallMediaState get mediaState => _mediaState;
  bool get isLocalCall => _localCallId != null && _call?.id == _localCallId;
  bool get muted => _muted;
  bool get isIncomingRinging => _ringingCallId != null;
  bool get ringMuted =>
      _call != null && _call!.isIncoming && _mutedRingCallId == _call!.id;
  bool get gsmPaused => _gsmPaused;
  CallAudioRoute get audioRoute => _audioRoute;
  List<CallAudioRoute> get availableRoutes => _availableRoutes;
  int get elapsedSeconds => _elapsedSeconds;
  ApiError? get lastError => _lastError;
  String? get statusNotice => _statusNotice;

  bool get hasActiveOrRingingCall =>
      _call != null && (_call!.isRinging || _call!.isAccepted);

  void clearFeedback() {
    _lastError = null;
    _statusNotice = null;
    _safeNotify();
  }

  void muteIncomingRingtone() {
    final active = _call;
    if (active == null || !active.isIncoming) {
      return;
    }
    _mutedRingCallId = active.id;
    _stopIncomingRingtone();
    _safeNotify();
  }

  void resetForScopeChange() {
    _chatRevision += 1;
    _pollTimer?.cancel();
    _ending = false;
    _dismissedCallId = null;
    _mutedRingCallId = null;
    _stopIncomingRingtone();
    _boundChatId = null;
    _voiceEnabled = false;
    _available = false;
    _call = null;
    _appliedAnswerCallId = null;
    _busy = false;
    _muted = false;
    _gsmPaused = false;
    _elapsedSeconds = 0;
    _lastError = null;
    _statusNotice = null;
    _stopTimers();
    unawaited(_teardownMediaAndAudio());
    _safeNotify();
  }

  Future<void> bindChat({
    required String? chatId,
    required bool voiceEnabled,
  }) async {
    if (_boundChatId == chatId && _voiceEnabled == voiceEnabled) {
      return;
    }
    final revision = ++_chatRevision;
    _pollTimer?.cancel();
    _ending = false;
    _dismissedCallId = null;
    _stopIncomingRingtone();
    _lastError = null;
    _statusNotice = null;
    final needsTeardown = hasActiveOrRingingCall || _busy || _audioSessionActive;
    _boundChatId = chatId;
    _voiceEnabled = voiceEnabled;
    _call = null;
    _available = false;
    _busy = false;
    _appliedAnswerCallId = null;
    _elapsedSeconds = 0;
    _stopTimers();
    if (needsTeardown) {
      await _teardownMediaAndAudio();
    }
    if (revision != _chatRevision) {
      return;
    }
    _safeNotify();
    if (chatId != null && chatId.isNotEmpty && voiceEnabled && isVoiceSupported) {
      _pollTimer = Timer.periodic(pollInterval, (_) {
        if (_busy || _pollingRevision == revision || revision != _chatRevision) return;
        if (_call?.isRinging == true ||
            (_call?.isAccepted == true && !isLocalCall) ||
            _dismissedCallId != null ||
            (realtimeHub.status != RealtimeConnectionStatus.connected && !isLocalCall)) {
          _pollingRevision = revision;
          unawaited(refreshCallState().whenComplete(() {
            if (_pollingRevision == revision) _pollingRevision = null;
          }));
        }
      });
      await refreshCallState();
    }
  }

  Future<void> refreshCallState() async {
    final chatId = _boundChatId;
    final revision = _chatRevision;
    if (_busy || _disposed || !isVoiceSupported || chatId == null || chatId.isEmpty || !_voiceEnabled) {
      return;
    }
    final refresh = ++_refreshRevision;
    try {
      final raw = await apiClient.getJson(
        '/support-chat/resident/conversations/$chatId/call',
      );
      if (revision == _chatRevision && refresh == _refreshRevision && !_busy) {
        await _applyServerView(raw);
      }
    } on ScopeCancelledException {
      return;
    } on ApiError catch (error) {
      if (revision != _chatRevision || refresh != _refreshRevision) {
        return;
      }
      if (error.isNotFound || error.isForbidden || error.isUnauthorized) {
        _pollTimer?.cancel();
        _available = false;
        _call = null;
        _mutedRingCallId = null;
        _stopIncomingRingtone();
        _stopTimers();
        await _teardownMediaAndAudio();
      } else {
        _lastError = error;
      }
      _safeNotify();
    }
  }

  Future<void> leaveChat() async {
    if (_disposed) {
      return;
    }
    final chatId = _boundChatId;
    final active = _call;
    final owned = isLocalCall;
    final sessionRevision = apiClient.scopeRevision;
    await bindChat(chatId: null, voiceEnabled: false);
    if (chatId == null ||
        active == null ||
        !owned ||
        !(active.isOutgoing || active.isAccepted) ||
        sessionRevision != apiClient.scopeRevision) {
      return;
    }
    try {
      await apiClient.postJson(
        '/support-chat/resident/conversations/$chatId/call/${active.id}/actions',
        body: const <String, Object>{'action': 'hangup'},
      );
    } on ApiError {
      return;
    } on ScopeCancelledException {
      return;
    }
  }

  Future<bool> startCall() async {
    final chatId = _boundChatId;
    final revision = _chatRevision;
    if (!isVoiceSupported ||
        chatId == null ||
        chatId.isEmpty ||
        !_voiceEnabled ||
        !_available ||
        hasActiveOrRingingCall ||
        _busy) {
      return false;
    }
    _busy = true;
    _refreshRevision += 1;
    _stopIncomingRingtone();
    final sessionRevision = apiClient.scopeRevision;
    final attempt = ++_mediaRevision;
    _failedWhileStarting = false;
    _lastError = null;
    _statusNotice = null;
    _safeNotify();
    try {
      final perms = await audioBridge.requestCallPermissions();
      _checkChatRevision(revision);
      if (!perms.microphoneGranted) {
        _lastError = const ApiError(
          status: 403,
          code: 'ERR-MIC-PERMISSION',
          message: 'Cần cấp quyền micro để thực hiện cuộc gọi thoại.',
        );
        return false;
      }
      final iceServers = await _fetchIceServers(chatId);
      _checkChatRevision(revision);
      _audioSessionActive = true;
      final audioState = await audioBridge.startCallAudio(
        initialRoute: CallAudioRoute.earpiece,
      );
      _checkChatRevision(revision);
      _requireAudioFocus(audioState);
      _audioRoute = audioState.route;
      _availableRoutes = audioState.availableRoutes;
      _muted = false;
      _gsmPaused = false;

      final rawOffer = await mediaEngine.createAudioOffer(
        iceServers: iceServers,
        onMediaFailed: () => _reportCurrentMediaFailure(revision, attempt),
        onMediaState: (state) => _updateMediaState(attempt, state),
      );
      _checkChatRevision(revision);
      final cleanOffer = AudioSdpSanitizer.sanitizeAndValidate(rawOffer);
      final callId = _uuid.v4();
      final response = await apiClient.postJson(
        '/support-chat/resident/conversations/$chatId/call',
        body: <String, Object>{
          'call_id': callId,
          'sdp': cleanOffer,
        },
      );
      if (revision != _chatRevision || attempt != _mediaRevision) {
        await _releaseAbandonedCall(chatId, callId, sessionRevision);
        return false;
      }
      _localCallId = callId;
      await _applyServerView(response);
      if (_failedWhileStarting && attempt == _mediaRevision) {
        await reportMediaFailed();
        return false;
      }
      return isLocalCall && hasActiveOrRingingCall;
    } on ScopeCancelledException {
      if (revision == _chatRevision) {
        await _teardownMediaAndAudio();
      }
      return false;
    } on InvalidAudioSdpException catch (error) {
      if (revision != _chatRevision) {
        return false;
      }
      await _teardownMediaAndAudio();
      _lastError = ApiError(
        status: 422,
        code: 'ERR-INVALID-SDP',
        message: error.message,
      );
      return false;
    } on ApiError catch (error) {
      if (revision != _chatRevision) {
        return false;
      }
      await _teardownMediaAndAudio();
      _lastError = error;
      return false;
    } finally {
      if (revision == _chatRevision) {
        _busy = false;
        _safeNotify();
      }
    }
  }

  Future<bool> acceptIncomingCall() async {
    final chatId = _boundChatId;
    final revision = _chatRevision;
    final active = _call;
    if (!isVoiceSupported ||
        chatId == null ||
        active == null ||
        !active.isIncoming ||
        active.offer == null ||
        _busy) {
      return false;
    }
    _busy = true;
    _refreshRevision += 1;
    _stopIncomingRingtone();
    final sessionRevision = apiClient.scopeRevision;
    final attempt = ++_mediaRevision;
    _failedWhileStarting = false;
    _lastError = null;
    _statusNotice = null;
    _safeNotify();
    try {
      final perms = await audioBridge.requestCallPermissions();
      _checkChatRevision(revision);
      if (!perms.microphoneGranted) {
        _lastError = const ApiError(
          status: 403,
          code: 'ERR-MIC-PERMISSION',
          message: 'Cần cấp quyền micro để nhận cuộc gọi thoại.',
        );
        return false;
      }
      final iceServers = await _fetchIceServers(chatId);
      _checkChatRevision(revision);
      _audioSessionActive = true;
      final audioState = await audioBridge.startCallAudio(
        initialRoute: CallAudioRoute.earpiece,
      );
      _checkChatRevision(revision);
      _requireAudioFocus(audioState);
      _audioRoute = audioState.route;
      _availableRoutes = audioState.availableRoutes;
      _muted = false;
      _gsmPaused = false;

      final rawAnswer = await mediaEngine.createAudioAnswer(
        remoteOfferSdp: active.offer!,
        iceServers: iceServers,
        onMediaFailed: () => _reportCurrentMediaFailure(revision, attempt),
        onMediaState: (state) => _updateMediaState(attempt, state),
      );
      _checkChatRevision(revision);
      if (_call?.id != active.id || _call?.isIncoming != true) {
        throw const ScopeCancelledException();
      }
      final cleanAnswer = AudioSdpSanitizer.sanitizeAndValidate(rawAnswer);
      final response = await apiClient.postJson(
        '/support-chat/resident/conversations/$chatId/call/${active.id}/actions',
        body: <String, Object>{
          'action': 'accept',
          'sdp': cleanAnswer,
        },
      );
      if (revision != _chatRevision || attempt != _mediaRevision) {
        await _releaseAbandonedCall(chatId, active.id, sessionRevision);
        return false;
      }
      _localCallId = active.id;
      await _applyServerView(response);
      if (_failedWhileStarting && attempt == _mediaRevision) {
        await reportMediaFailed();
        return false;
      }
      return isLocalCall && hasActiveOrRingingCall;
    } on ScopeCancelledException {
      if (revision == _chatRevision) {
        await _teardownMediaAndAudio();
      }
      return false;
    } on InvalidAudioSdpException catch (error) {
      if (revision != _chatRevision) {
        return false;
      }
      await _teardownMediaAndAudio();
      _lastError = ApiError(
        status: 422,
        code: 'ERR-INVALID-SDP',
        message: error.message,
      );
      return false;
    } on ApiError catch (error) {
      if (revision != _chatRevision) {
        return false;
      }
      await _teardownMediaAndAudio();
      _lastError = error;
      return false;
    } finally {
      if (revision == _chatRevision) {
        _busy = false;
        _safeNotify();
      }
    }
  }

  Future<void> _releaseAbandonedCall(String chatId, String id, int session) async {
    if (session != apiClient.scopeRevision) return;
    try {
      await apiClient.postJson(
        '/support-chat/resident/conversations/$chatId/call/$id/actions',
        body: const <String, Object>{'action': 'hangup'},
      );
    } on ApiError {
      return;
    } on ScopeCancelledException {
      return;
    }
  }

  Future<void> declineIncomingCall() async {
    await _sendSimpleAction('decline');
  }

  Future<void> hangupCall() async {
    await _sendSimpleAction('hangup');
  }

  Future<void> reportMediaFailed() async {
    await _sendSimpleAction('failed');
  }

  Future<void> toggleMute() async {
    if (_gsmPaused || !isLocalCall || _ending) {
      return;
    }
    _muted = !_muted;
    await mediaEngine.setMicrophoneMuted(_muted);
    _safeNotify();
  }

  Future<void> selectAudioRoute(CallAudioRoute route) async {
    if (!isLocalCall || _ending) return;
    final attempt = _mediaRevision;
    final next = await audioBridge.setAudioRoute(route);
    if (attempt != _mediaRevision) return;
    _audioRoute = next.route;
    _availableRoutes = next.availableRoutes;
    _safeNotify();
  }

  Future<void> sendHeartbeatNow() => _sendHeartbeat(allowRetry: true);

  Future<void> _sendHeartbeat({required bool allowRetry}) async {
    final chatId = _boundChatId;
    final active = _call;
    final revision = _chatRevision;
    final attempt = _mediaRevision;
    final session = apiClient.scopeRevision;
    if (chatId == null || active == null || !active.isAccepted ||
        !isLocalCall || _ending || _heartbeatInFlight == attempt) {
      return;
    }
    _heartbeatRetry?.cancel();
    _heartbeatInFlight = attempt;
    try {
      final response = await apiClient.postJson(
        '/support-chat/resident/conversations/$chatId/call/${active.id}/actions',
        body: const <String, Object>{'action': 'heartbeat'},
        timeout: const Duration(seconds: 6),
      );
      if (revision == _chatRevision && attempt == _mediaRevision &&
          isLocalCall && _call?.id == active.id && !_ending) {
        _renewLease();
        await _applyServerView(response);
      }
    } on ScopeCancelledException {
      return;
    } on ApiError catch (error) {
      if (revision != _chatRevision || attempt != _mediaRevision ||
          _ending || !isLocalCall || _call?.id != active.id) {
        return;
      }
      if (error.isUnauthorized || error.isForbidden || error.isNotFound) {
        _available = false;
        _call = null;
        _stopTimers();
        await _teardownMediaAndAudio();
        _safeNotify();
      } else if (allowRetry && (error.status == 0 || error.status >= 500) &&
          error.retryAfterSeconds == null) {
        _heartbeatRetry = Timer(const Duration(seconds: 2), () {
          if (revision == _chatRevision && attempt == _mediaRevision &&
              session == apiClient.scopeRevision) {
            unawaited(_sendHeartbeat(allowRetry: false));
          }
        });
      }
    } finally {
      if (_heartbeatInFlight == attempt) _heartbeatInFlight = null;
    }
  }

  void _renewLease() {
    _leaseTimer?.cancel();
    _leaseTimer = Timer(leaseTimeout, () {
      if (isLocalCall && _call?.isAccepted == true) {
        unawaited(reportMediaFailed());
      }
    });
  }

  Future<void> _sendSimpleAction(String action) async {
    final chatId = _boundChatId;
    final active = _call;
    final revision = _chatRevision;
    if (_ending || chatId == null || active == null || active.isEnded ||
        (action == 'decline' ? !active.isIncoming : !isLocalCall)) {
      return;
    }
    _ending = true;
    _refreshRevision += 1;
    _busy = true;
    _stopIncomingRingtone();
    _stopTimers();
    _safeNotify();
    try {
      await _teardownMediaAndAudio();
      _checkChatRevision(revision);
      final response = await apiClient.postJson(
        '/support-chat/resident/conversations/$chatId/call/${active.id}/actions',
        body: <String, Object>{'action': action},
      );
      if (revision == _chatRevision && _call?.id == active.id) {
        await _applyServerView(response);
      }
    } on ScopeCancelledException {
      return;
    } on ApiError catch (error) {
      if (revision == _chatRevision) {
        _lastError = error;
        _dismissedCallId = active.id;
        _call = null;
        _available = false;
      }
    } finally {
      if (revision == _chatRevision) {
        _ending = false;
        _busy = false;
        _safeNotify();
      }
    }
  }

  Future<List<IceServerConfig>> _fetchIceServers(String chatId) async {
    final raw = await apiClient.getJson(
      '/support-chat/resident/conversations/$chatId/call/ice',
    );
    final list = raw['ice_servers'];
    if (list is! List<dynamic>) {
      return const <IceServerConfig>[];
    }
    return list
        .whereType<Map<String, dynamic>>()
        .map(IceServerConfig.fromJson)
        .toList(growable: false);
  }

  Future<void> _applyServerView(Map<String, dynamic> raw) async {
    final revision = _chatRevision;
    _available = (raw['available'] as bool?) ?? false;
    final callJson = raw['call'];
    final nextCall = callJson is Map<String, dynamic>
        ? SupportCallSnapshot.fromJson(callJson)
        : null;
    if (_dismissedCallId != null && _dismissedCallId == nextCall?.id &&
        nextCall?.isEnded == false) {
      _available = false;
      _stopIncomingRingtone();
      _safeNotify();
      return;
    }
    _dismissedCallId = null;
    if (_localCallId != null && nextCall != null && !nextCall.isEnded &&
        _localCallId != nextCall.id) {
      _stopTimers();
      await _teardownMediaAndAudio();
      if (revision != _chatRevision) return;
    }
    _call = nextCall;

    if (nextCall == null || nextCall.isEnded) {
      _stopTimers();
      _stopIncomingRingtone();
      _mutedRingCallId = null;
      _appliedAnswerCallId = null;
      _elapsedSeconds = nextCall?.durationSeconds ?? 0;
      if (_audioSessionActive || _localCallId != null) {
        await _teardownMediaAndAudio();
      }
      _safeNotify();
      return;
    }

    if (nextCall.isOutgoing && isLocalCall) {
      _leaseTimer ??= Timer(const Duration(seconds: 48), () {
        if (isLocalCall && _call?.isOutgoing == true) {
          unawaited(reportMediaFailed());
        }
      });
    } else if (nextCall.isAccepted && isLocalCall) {
      final attempt = _mediaRevision;
      if (nextCall.answer != null &&
          nextCall.answer!.isNotEmpty &&
          _appliedAnswerCallId != nextCall.id) {
        _appliedAnswerCallId = nextCall.id;
        try {
          await mediaEngine.applyRemoteAnswer(nextCall.answer!);
        } on ScopeCancelledException {
          return;
        } on ApiError catch (error) {
          _lastError = error;
          _reportCurrentMediaFailure(revision, attempt);
          _safeNotify();
          return;
        } on InvalidAudioSdpException catch (error) {
          _lastError = ApiError(code: 'ERR-INVALID-SDP', message: error.message);
          _reportCurrentMediaFailure(revision, attempt);
          _safeNotify();
          return;
        }
        if (revision != _chatRevision || attempt != _mediaRevision || !isLocalCall || _call?.id != nextCall.id) {
          return;
        }
      }
      _startTimers(nextCall.acceptedAt);
    } else {
      _stopTimers();
    }
    _syncIncomingRingtone();
    _safeNotify();
  }

  void _syncIncomingRingtone() {
    final active = _call;
    final shouldRing = !_disposed &&
        !_ending &&
        !_busy &&
        !isLocalCall &&
        active != null &&
        active.isIncoming &&
        _mutedRingCallId != active.id;
    if (shouldRing) {
      if (_ringingCallId != active.id) {
        _ringingCallId = active.id;
        unawaited(audioBridge.startIncomingRingtone());
      }
      return;
    }
    _stopIncomingRingtone();
    if (active == null || !active.isIncoming) {
      _mutedRingCallId = null;
    }
  }

  void _stopIncomingRingtone() {
    if (_ringingCallId == null) {
      return;
    }
    _ringingCallId = null;
    unawaited(audioBridge.stopIncomingRingtone());
  }

  void _startTimers(DateTime? acceptedAt) {
    if (_heartbeatTimer == null) _renewLease();
    _heartbeatTimer ??= Timer.periodic(
      heartbeatInterval,
      (_) => unawaited(sendHeartbeatNow()),
    );
    _durationTimer ??= Timer.periodic(
      const Duration(seconds: 1),
      (_) {
        if (acceptedAt != null) {
          final diff = DateTime.now().toUtc().difference(acceptedAt.toUtc());
          _elapsedSeconds = diff.inSeconds < 0 ? 0 : diff.inSeconds;
        } else {
          _elapsedSeconds += 1;
        }
        _safeNotify();
      },
    );
  }

  void _stopTimers() {
    _heartbeatRetry?.cancel();
    _heartbeatRetry = null;
    _leaseTimer?.cancel();
    _leaseTimer = null;
    _heartbeatTimer?.cancel();
    _heartbeatTimer = null;
    _durationTimer?.cancel();
    _durationTimer = null;
  }

  Future<void> _teardownMediaAndAudio() async {
    _mediaRevision += 1;
    _localCallId = null;
    _mediaState = CallMediaState.connecting;
    final stopAudio = _audioSessionActive;
    _audioSessionActive = false;
    try {
      await mediaEngine.close();
    } finally {
      if (stopAudio) {
        await audioBridge.stopCallAudio();
      }
    }
    _muted = false;
    _gsmPaused = false;
  }

  void _checkChatRevision(int revision) {
    if (revision != _chatRevision) {
      throw const ScopeCancelledException();
    }
  }

  void _requireAudioFocus(CallAudioSessionState state) {
    if (!state.focusGranted) {
      throw const ApiError(
        code: 'ERR-VOICE-AUDIO-FOCUS',
        message: 'Thiết bị đang dùng âm thanh cho tác vụ khác. Vui lòng thử lại.',
      );
    }
  }

  void _updateMediaState(int attempt, CallMediaState state) {
    if (attempt != _mediaRevision || _disposed || _ending) return;
    _mediaState = state;
    _safeNotify();
  }

  void _reportCurrentMediaFailure(int revision, int attempt) {
    if (revision != _chatRevision || attempt != _mediaRevision || _ending) return;
    if (_busy && !isLocalCall) {
      _failedWhileStarting = true;
    } else if (isLocalCall && !_call!.isEnded) {
      unawaited(reportMediaFailed());
    }
  }

  void _handleRealtimeEvent(RealtimeUpdateEvent event) {
    if (event.kind != 'support_call' || _boundChatId == null) {
      return;
    }
    if (event.chatId != null &&
        event.chatId!.isNotEmpty &&
        event.chatId != _boundChatId) {
      return;
    }
    unawaited(refreshCallState());
  }

  void _handleAudioInterruption(CallAudioInterruptionType type) {
    if (!isLocalCall || !hasActiveOrRingingCall) {
      return;
    }
    if (type == CallAudioInterruptionType.permanent) {
      _statusNotice =
          'Cuộc gọi thoại đã kết thúc an toàn khi có cuộc gọi di động chen vào. Kênh nhắn tin vẫn hoạt động.';
      unawaited(hangupCall());
    } else if (type == CallAudioInterruptionType.transient) {
      _gsmPaused = true;
      _statusNotice =
          'Đã tạm tắt micro vì cuộc gọi di động đang chiếm tuyến âm thanh.';
      unawaited(mediaEngine.setMicrophoneMuted(true));
      _safeNotify();
    } else if (type == CallAudioInterruptionType.resumed && _gsmPaused) {
      _gsmPaused = false;
      _statusNotice = null;
      unawaited(mediaEngine.setMicrophoneMuted(_muted));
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
    _pollTimer?.cancel();
    _chatRevision += 1;
    _stopIncomingRingtone();
    _stopTimers();
    unawaited(_realtimeSub?.cancel());
    unawaited(_audioSub?.cancel());
    unawaited(_teardownMediaAndAudio());
    super.dispose();
  }
}
