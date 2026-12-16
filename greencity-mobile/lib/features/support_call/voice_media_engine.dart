import 'dart:async';

import 'package:flutter/services.dart';

import '../../core/network/api_error.dart';

enum CallMediaState { connecting, connected, reconnecting }

enum CallAudioRoute {
  earpiece,
  speaker,
  bluetooth,
}

CallAudioRoute parseCallAudioRoute(String raw) {
  switch (raw) {
    case 'speaker':
      return CallAudioRoute.speaker;
    case 'bluetooth':
      return CallAudioRoute.bluetooth;
    default:
      return CallAudioRoute.earpiece;
  }
}

class CallPermissionStatus {
  const CallPermissionStatus({
    required this.microphoneGranted,
    required this.bluetoothGranted,
  });

  final bool microphoneGranted;
  final bool bluetoothGranted;
}

class CallAudioSessionState {
  const CallAudioSessionState({
    required this.focusGranted,
    required this.route,
    required this.availableRoutes,
  });

  final bool focusGranted;
  final CallAudioRoute route;
  final List<CallAudioRoute> availableRoutes;
}

enum CallAudioInterruptionType {
  permanent,
  transient,
  resumed,
}

abstract class CallAudioBridge {
  Stream<CallAudioInterruptionType> get interruptions;
  Future<CallPermissionStatus> requestCallPermissions();
  Future<CallAudioSessionState> startCallAudio({
    CallAudioRoute initialRoute = CallAudioRoute.earpiece,
  });
  Future<CallAudioSessionState> setAudioRoute(CallAudioRoute route);
  Future<void> stopCallAudio();
  Future<void> startIncomingRingtone();
  Future<void> stopIncomingRingtone();
}

class AndroidCallAudioBridge implements CallAudioBridge {
  static const MethodChannel _channel =
      MethodChannel('vn.greencity.resident/call_audio');
  static const EventChannel _events =
      EventChannel('vn.greencity.resident/call_audio_events');

  Stream<CallAudioInterruptionType>? _cachedStream;

  @override
  Stream<CallAudioInterruptionType> get interruptions {
    _cachedStream ??= _events.receiveBroadcastStream().map((event) {
      final type = event is Map<dynamic, dynamic> ? event['type'] : null;
      switch (type) {
        case 'interrupted_permanent':
          return CallAudioInterruptionType.permanent;
        case 'interrupted_transient':
          return CallAudioInterruptionType.transient;
        default:
          return CallAudioInterruptionType.resumed;
      }
    }).asBroadcastStream();
    return _cachedStream!;
  }

  @override
  Future<CallPermissionStatus> requestCallPermissions() async {
    try {
      final raw = await _channel
          .invokeMethod<Map<dynamic, dynamic>>('requestCallPermissions');
      return CallPermissionStatus(
        microphoneGranted: raw?['microphone'] == true,
        bluetoothGranted: raw?['bluetooth'] == true,
      );
    } on MissingPluginException {
      return const CallPermissionStatus(
        microphoneGranted: true,
        bluetoothGranted: true,
      );
    } on PlatformException {
      throw const ApiError(
        code: 'ERR-VOICE-PERMISSION',
        message: 'Không thể kiểm tra quyền micro. Vui lòng thử lại.',
      );
    }
  }

  @override
  Future<CallAudioSessionState> startCallAudio({
    CallAudioRoute initialRoute = CallAudioRoute.earpiece,
  }) async {
    try {
      final raw = await _channel.invokeMethod<Map<dynamic, dynamic>>(
        'startCallAudio',
        <String, Object>{'route': initialRoute.name},
      );
      return _parseState(raw, fallbackRoute: initialRoute);
    } on MissingPluginException {
      return CallAudioSessionState(
        focusGranted: true,
        route: initialRoute,
        availableRoutes: const <CallAudioRoute>[
          CallAudioRoute.earpiece,
          CallAudioRoute.speaker,
        ],
      );
    } on PlatformException {
      throw const ApiError(
        code: 'ERR-VOICE-AUDIO',
        message: 'Không thể mở âm thanh cuộc gọi. Vui lòng thử lại.',
      );
    }
  }

  @override
  Future<CallAudioSessionState> setAudioRoute(CallAudioRoute route) async {
    try {
      final raw = await _channel.invokeMethod<Map<dynamic, dynamic>>(
        'setAudioRoute',
        <String, Object>{'route': route.name},
      );
      return _parseState(raw, fallbackRoute: route);
    } on MissingPluginException {
      return CallAudioSessionState(
        focusGranted: true,
        route: route,
        availableRoutes: const <CallAudioRoute>[
          CallAudioRoute.earpiece,
          CallAudioRoute.speaker,
        ],
      );
    }
  }

  @override
  Future<void> stopCallAudio() async {
    try {
      await _channel.invokeMethod<void>('stopCallAudio');
    } on MissingPluginException {
      return;
    }
  }

  @override
  Future<void> startIncomingRingtone() async {
    try {
      await _channel.invokeMethod<void>('startIncomingRingtone');
    } on MissingPluginException {
      return;
    } on PlatformException {
      return;
    }
  }

  @override
  Future<void> stopIncomingRingtone() async {
    try {
      await _channel.invokeMethod<void>('stopIncomingRingtone');
    } on MissingPluginException {
      return;
    } on PlatformException {
      return;
    }
  }

  CallAudioSessionState _parseState(
    Map<dynamic, dynamic>? raw, {
    required CallAudioRoute fallbackRoute,
  }) {
    final routeRaw = raw?['route'];
    final routesRaw = raw?['availableRoutes'];
    final available = routesRaw is List<dynamic>
        ? routesRaw
            .map((item) => parseCallAudioRoute(item.toString()))
            .toList(growable: false)
        : const <CallAudioRoute>[
            CallAudioRoute.earpiece,
            CallAudioRoute.speaker,
          ];
    return CallAudioSessionState(
      focusGranted: raw?['focusGranted'] != false,
      route: routeRaw is String
          ? parseCallAudioRoute(routeRaw)
          : fallbackRoute,
      availableRoutes: available,
    );
  }
}

class NoopCallAudioBridge implements CallAudioBridge {
  final StreamController<CallAudioInterruptionType> _controller =
      StreamController<CallAudioInterruptionType>.broadcast();

  bool ringtoneActive = false;
  int ringtoneStartCount = 0;
  int ringtoneStopCount = 0;

  @override
  Stream<CallAudioInterruptionType> get interruptions => _controller.stream;

  void emitInterruption(CallAudioInterruptionType type) {
    if (!_controller.isClosed) {
      _controller.add(type);
    }
  }

  @override
  Future<CallPermissionStatus> requestCallPermissions() async {
    return const CallPermissionStatus(
      microphoneGranted: true,
      bluetoothGranted: true,
    );
  }

  @override
  Future<CallAudioSessionState> startCallAudio({
    CallAudioRoute initialRoute = CallAudioRoute.earpiece,
  }) async {
    return CallAudioSessionState(
      focusGranted: true,
      route: initialRoute,
      availableRoutes: const <CallAudioRoute>[
        CallAudioRoute.earpiece,
        CallAudioRoute.speaker,
        CallAudioRoute.bluetooth,
      ],
    );
  }

  @override
  Future<CallAudioSessionState> setAudioRoute(CallAudioRoute route) async {
    return CallAudioSessionState(
      focusGranted: true,
      route: route,
      availableRoutes: const <CallAudioRoute>[
        CallAudioRoute.earpiece,
        CallAudioRoute.speaker,
        CallAudioRoute.bluetooth,
      ],
    );
  }

  @override
  Future<void> stopCallAudio() async {}

  @override
  Future<void> startIncomingRingtone() async {
    ringtoneActive = true;
    ringtoneStartCount += 1;
  }

  @override
  Future<void> stopIncomingRingtone() async {
    ringtoneActive = false;
    ringtoneStopCount += 1;
  }

  void dispose() {
    unawaited(_controller.close());
  }
}

class IceServerConfig {
  const IceServerConfig({
    required this.urls,
    this.username,
    this.credential,
  });

  final List<String> urls;
  final String? username;
  final String? credential;

  Map<String, Object?> toRtcMap() => <String, Object?>{
        'urls': urls,
        if (username != null) 'username': username,
        if (credential != null) 'credential': credential,
      };

  factory IceServerConfig.fromJson(Map<String, dynamic> json) {
    final rawUrls = json['urls'];
    final parsedUrls = rawUrls is List<dynamic>
        ? rawUrls.map((u) => u.toString()).toList(growable: false)
        : rawUrls is String
            ? <String>[rawUrls]
            : const <String>[];
    return IceServerConfig(
      urls: parsedUrls,
      username: json['username'] as String?,
      credential: json['credential'] as String?,
    );
  }
}

abstract class VoiceMediaEngine {
  bool get isAvailable;

  Future<String> createAudioOffer({
    required List<IceServerConfig> iceServers,
    Duration gatheringTimeout = const Duration(seconds: 4),
    void Function()? onMediaFailed,
    void Function(CallMediaState)? onMediaState,
  });

  Future<String> createAudioAnswer({
    required String remoteOfferSdp,
    required List<IceServerConfig> iceServers,
    Duration gatheringTimeout = const Duration(seconds: 4),
    void Function()? onMediaFailed,
    void Function(CallMediaState)? onMediaState,
  });

  Future<void> applyRemoteAnswer(String remoteAnswerSdp);

  Future<void> setMicrophoneMuted(bool muted);

  Future<void> close();
}

class UnlinkedWebRtcMediaEngine implements VoiceMediaEngine {
  const UnlinkedWebRtcMediaEngine();

  @override
  bool get isAvailable => false;

  @override
  Future<String> createAudioOffer({
    required List<IceServerConfig> iceServers,
    Duration gatheringTimeout = const Duration(seconds: 4),
    void Function()? onMediaFailed,
    void Function(CallMediaState)? onMediaState,
  }) async {
    throw const ApiError(
      status: 503,
      code: 'ERR-WEBRTC-ENGINE-PENDING',
      message: 'Phiên bản ứng dụng này chưa hỗ trợ gọi thoại.',
    );
  }

  @override
  Future<String> createAudioAnswer({
    required String remoteOfferSdp,
    required List<IceServerConfig> iceServers,
    Duration gatheringTimeout = const Duration(seconds: 4),
    void Function()? onMediaFailed,
    void Function(CallMediaState)? onMediaState,
  }) async {
    throw const ApiError(
      status: 503,
      code: 'ERR-WEBRTC-ENGINE-PENDING',
      message: 'Phiên bản ứng dụng này chưa hỗ trợ gọi thoại.',
    );
  }

  @override
  Future<void> applyRemoteAnswer(String remoteAnswerSdp) async {}

  @override
  Future<void> setMicrophoneMuted(bool muted) async {}

  @override
  Future<void> close() async {}
}
