import 'dart:async';

import 'package:flutter/foundation.dart';

import '../network/api_client.dart';
import '../network/api_error.dart';
import '../network/sse_parser.dart';

enum RealtimeConnectionStatus { disconnected, connecting, connected }

class RealtimeUpdateEvent {
  const RealtimeUpdateEvent({
    required this.kind,
    required this.action,
    required this.timestamp,
    this.actorSide,
    this.chatId,
    this.unitId,
    this.buildingId,
  });

  final String kind;
  final String action;
  final String timestamp;
  final String? actorSide;
  final String? chatId;
  final String? unitId;
  final String? buildingId;

  factory RealtimeUpdateEvent.fromJson(Map<String, dynamic> json) {
    return RealtimeUpdateEvent(
      kind: (json['kind'] as String?) ?? '',
      action: (json['action'] as String?) ?? '',
      timestamp: (json['ts'] as String?) ?? '',
      actorSide: json['actor_side'] as String?,
      chatId: json['chat_id'] as String?,
      unitId: json['unit_id'] as String?,
      buildingId: json['building_id'] as String?,
    );
  }
}

class RealtimeHub extends ChangeNotifier {
  RealtimeHub({
    required this.apiClient,
    this.keepaliveTimeout = const Duration(seconds: 35),
    this.reconnectDelays = const <Duration>[
      Duration(seconds: 1),
      Duration(seconds: 2),
      Duration(seconds: 5),
      Duration(seconds: 10),
    ],
    this.onResyncRequired,
  });

  final GreenCityApiClient apiClient;
  final Duration keepaliveTimeout;
  final List<Duration> reconnectDelays;
  final Future<void> Function()? onResyncRequired;

  final StreamController<RealtimeUpdateEvent> _events =
      StreamController<RealtimeUpdateEvent>.broadcast();

  RealtimeConnectionStatus _status = RealtimeConnectionStatus.disconnected;
  SseConnection? _activeConnection;
  StreamSubscription<SseFrame>? _frameSubscription;
  Timer? _watchdogTimer;
  Timer? _reconnectTimer;
  int _attempt = 0;
  bool _running = false;
  bool _disposed = false;

  RealtimeConnectionStatus get status => _status;
  Stream<RealtimeUpdateEvent> get events => _events.stream;

  void start() {
    if (_disposed) {
      return;
    }
    _running = true;
    if (_activeConnection == null && _reconnectTimer == null) {
      unawaited(_connect());
    }
  }

  void stop() {
    _running = false;
    _cancelActiveResources();
    _attempt = 0;
    _setStatus(RealtimeConnectionStatus.disconnected);
  }

  void resetSession() {
    _cancelActiveResources();
    _attempt = 0;
    _setStatus(RealtimeConnectionStatus.disconnected);
    if (_running &&
        apiClient.accessToken != null &&
        apiClient.accessToken!.isNotEmpty) {
      unawaited(_connect());
    }
  }

  void onAppResumed() {
    if (!_running || _disposed) {
      return;
    }
    _cancelActiveResources();
    _attempt = 0;
    unawaited(_connect());
    final resync = onResyncRequired;
    if (resync != null) {
      unawaited(resync());
    }
  }

  Future<void> _connect() async {
    if (_disposed || !_running || _activeConnection != null) {
      return;
    }
    final token = apiClient.accessToken;
    if (token == null || token.isEmpty) {
      _setStatus(RealtimeConnectionStatus.disconnected);
      return;
    }

    final expectedRevision = apiClient.scopeRevision;
    _setStatus(RealtimeConnectionStatus.connecting);
    try {
      final connection = await apiClient.openSseStream(
        method: 'GET',
        path: '/realtime/events',
        onRawChunk: _armWatchdog,
      );
      if (!_running ||
          _disposed ||
          apiClient.scopeRevision != expectedRevision) {
        connection.close();
        return;
      }
      _activeConnection = connection;
      _armWatchdog();
      _frameSubscription = connection.frames.listen(
        (frame) {
          _armWatchdog();
          if (frame.event == 'ready') {
            _attempt = 0;
            _setStatus(RealtimeConnectionStatus.connected);
          } else if (frame.event == 'update' &&
              frame.data is Map<String, dynamic>) {
            _attempt = 0;
            _setStatus(RealtimeConnectionStatus.connected);
            if (!_events.isClosed) {
              _events.add(
                RealtimeUpdateEvent.fromJson(
                  frame.data! as Map<String, dynamic>,
                ),
              );
            }
          }
        },
        onError: (_) {
          _handleDisconnect(expectedRevision, fatal: false);
        },
        onDone: () {
          _handleDisconnect(expectedRevision, fatal: false);
        },
        cancelOnError: true,
      );
    } on ScopeCancelledException {
      _setStatus(RealtimeConnectionStatus.disconnected);
    } on ApiError catch (error) {
      final fatal =
          error.status == 401 || error.status == 403 || error.status == 404;
      _handleDisconnect(expectedRevision, fatal: fatal);
    } catch (_) {
      _handleDisconnect(expectedRevision, fatal: false);
    }
  }

  void _armWatchdog() {
    _watchdogTimer?.cancel();
    _watchdogTimer = Timer(keepaliveTimeout, () {
      if (!_running || _disposed) {
        return;
      }
      final revision = apiClient.scopeRevision;
      _cancelActiveResources();
      _handleDisconnect(revision, fatal: false);
    });
  }

  void _handleDisconnect(int expectedRevision, {required bool fatal}) {
    _cancelActiveResources();
    _setStatus(RealtimeConnectionStatus.disconnected);
    if (fatal ||
        !_running ||
        _disposed ||
        apiClient.scopeRevision != expectedRevision) {
      return;
    }
    final token = apiClient.accessToken;
    if (token == null || token.isEmpty) {
      return;
    }
    final index = _attempt < reconnectDelays.length
        ? _attempt
        : reconnectDelays.length - 1;
    final delay = reconnectDelays[index];
    _attempt += 1;
    _reconnectTimer = Timer(delay, () {
      _reconnectTimer = null;
      unawaited(_connect());
    });
  }

  void _cancelActiveResources() {
    _watchdogTimer?.cancel();
    _watchdogTimer = null;
    _reconnectTimer?.cancel();
    _reconnectTimer = null;
    final sub = _frameSubscription;
    _frameSubscription = null;
    if (sub != null) {
      unawaited(sub.cancel());
    }
    final conn = _activeConnection;
    _activeConnection = null;
    conn?.close();
  }

  void _setStatus(RealtimeConnectionStatus next) {
    if (_status == next || _disposed) {
      return;
    }
    _status = next;
    notifyListeners();
  }

  @override
  void dispose() {
    _disposed = true;
    stop();
    unawaited(_events.close());
    super.dispose();
  }
}
