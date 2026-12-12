import 'dart:async';

import 'package:flutter_webrtc/flutter_webrtc.dart' as rtc;

import '../../core/network/api_client.dart';
import '../../core/network/api_error.dart';
import 'sdp_sanitizer.dart';
import 'voice_media_engine.dart';

class WebRtcVoiceMediaEngine implements VoiceMediaEngine {
  static const _connectionTimeout = Duration(seconds: 18);
  static const _gatheringTimeout = Duration(milliseconds: 6500);
  static const _connectionError = ApiError(
    code: 'ERR-VOICE-MEDIA',
    message: 'Không thể kết nối âm thanh. Kiểm tra micro và mạng rồi thử lại.',
  );

  rtc.RTCPeerConnection? _peer;
  rtc.MediaStream? _microphone;
  Completer<void>? _iceGathering;
  Timer? _connectionTimer;
  void Function()? _reportConnectionFailure;
  int _generation = 0;

  @override
  bool get isAvailable => rtc.WebRTC.platformIsAndroid;

  @override
  Future<String> createAudioOffer({
    required List<IceServerConfig> iceServers,
    Duration gatheringTimeout = _gatheringTimeout,
    void Function()? onMediaFailed,
    void Function(CallMediaState)? onMediaState,
  }) => _createAudioDescription(
    iceServers: iceServers,
    gatheringTimeout: gatheringTimeout,
    onMediaFailed: onMediaFailed,
    onMediaState: onMediaState,
  );

  @override
  Future<String> createAudioAnswer({
    required String remoteOfferSdp,
    required List<IceServerConfig> iceServers,
    Duration gatheringTimeout = _gatheringTimeout,
    void Function()? onMediaFailed,
    void Function(CallMediaState)? onMediaState,
  }) => _createAudioDescription(
    remoteOffer: AudioSdpSanitizer.sanitizeAndValidate(remoteOfferSdp),
    iceServers: iceServers,
    gatheringTimeout: gatheringTimeout,
    onMediaFailed: onMediaFailed,
    onMediaState: onMediaState,
  );

  Future<String> _createAudioDescription({
    String? remoteOffer,
    required List<IceServerConfig> iceServers,
    required Duration gatheringTimeout,
    required void Function()? onMediaFailed,
    required void Function(CallMediaState)? onMediaState,
  }) async {
    final generation = _generation + 1;
    await close();
    try {
      _checkGeneration(generation);
      await rtc.Helper.setAndroidAudioConfiguration(
        rtc.AndroidAudioConfiguration(
          manageAudioFocus: false,
          androidAudioMode: rtc.AndroidAudioMode.inCommunication,
        ),
      );
      _checkGeneration(generation);
      final peer = await rtc.createPeerConnection(<String, dynamic>{
        'sdpSemantics': 'unified-plan',
        'iceServers': iceServers.map((server) => server.toRtcMap()).toList(),
      });
      if (generation != _generation) {
        await peer.dispose();
        throw const ScopeCancelledException();
      }
      _peer = peer;
      bool failureReported = false;
      void reportFailure() {
        if (generation == _generation && !failureReported) {
          failureReported = true;
          _connectionTimer?.cancel();
          onMediaFailed?.call();
        }
      }

      _reportConnectionFailure = reportFailure;

      peer.onConnectionState = (state) {
        if (generation != _generation) {
          return;
        }
        switch (state) {
          case rtc.RTCPeerConnectionState.RTCPeerConnectionStateConnected:
            _connectionTimer?.cancel();
            _connectionTimer = null;
            onMediaState?.call(CallMediaState.connected);
          case rtc.RTCPeerConnectionState.RTCPeerConnectionStateDisconnected:
            onMediaState?.call(CallMediaState.reconnecting);
            _connectionTimer ??= Timer(_connectionTimeout, reportFailure);
          case rtc.RTCPeerConnectionState.RTCPeerConnectionStateClosed:
          case rtc.RTCPeerConnectionState.RTCPeerConnectionStateFailed:
            reportFailure();
          default:
            break;
        }
      };

      if (remoteOffer != null) {
        await peer.setRemoteDescription(
          rtc.RTCSessionDescription(remoteOffer, 'offer'),
        );
        _checkGeneration(generation);
      }
      final microphone = await rtc.navigator.mediaDevices.getUserMedia(
        <String, dynamic>{'audio': true, 'video': false},
      );
      if (generation != _generation) {
        await _releaseMicrophone(microphone);
        throw const ScopeCancelledException();
      }
      _microphone = microphone;
      final tracks = microphone.getAudioTracks();
      if (tracks.isEmpty) {
        throw _connectionError;
      }
      await peer.addTrack(tracks.first, microphone);
      _checkGeneration(generation);

      final gathering = Completer<void>();
      _iceGathering = gathering;
      peer.onIceGatheringState = (state) {
        if (state == rtc.RTCIceGatheringState.RTCIceGatheringStateComplete &&
            !gathering.isCompleted) {
          gathering.complete();
        }
      };
      final description = remoteOffer == null
          ? await peer.createOffer(const <String, dynamic>{})
          : await peer.createAnswer(const <String, dynamic>{});
      _checkGeneration(generation);
      await peer.setLocalDescription(description);
      await gathering.future.timeout(gatheringTimeout, onTimeout: () {});
      _checkGeneration(generation);
      final localSdp = (await peer.getLocalDescription())?.sdp;
      _checkGeneration(generation);
      if (localSdp == null || !localSdp.contains('a=candidate:')) {
        throw _connectionError;
      }
      AudioSdpSanitizer.validate(localSdp);
      _iceGathering = null;
      peer.onIceGatheringState = null;
      if (remoteOffer != null) {
        _waitForConnection(peer, reportFailure);
      }
      return localSdp;
    } on ScopeCancelledException {
      rethrow;
    } on InvalidAudioSdpException {
      await close();
      rethrow;
    } catch (_) {
      _checkGeneration(generation);
      await close();
      throw _connectionError;
    }
  }

  void _waitForConnection(
    rtc.RTCPeerConnection peer,
    void Function() onFailure,
  ) {
    if (peer.connectionState !=
        rtc.RTCPeerConnectionState.RTCPeerConnectionStateConnected) {
      _connectionTimer ??= Timer(_connectionTimeout, onFailure);
    }
  }

  @override
  Future<void> applyRemoteAnswer(String remoteAnswerSdp) async {
    final peer = _peer;
    if (peer == null) {
      return;
    }
    final generation = _generation;
    final answer = AudioSdpSanitizer.sanitizeAndValidate(remoteAnswerSdp);
    try {
      await peer.setRemoteDescription(
        rtc.RTCSessionDescription(answer, 'answer'),
      );
      _checkGeneration(generation);
      final reportFailure = _reportConnectionFailure;
      if (reportFailure != null) {
        _waitForConnection(peer, reportFailure);
      }
    } on ScopeCancelledException {
      rethrow;
    } catch (_) {
      _checkGeneration(generation);
      throw _connectionError;
    }
  }

  @override
  Future<void> setMicrophoneMuted(bool muted) async {
    final microphone = _microphone;
    if (microphone != null) {
      for (final track in microphone.getAudioTracks()) {
        track.enabled = !muted;
      }
    }
  }

  void _checkGeneration(int generation) {
    if (generation != _generation) {
      throw const ScopeCancelledException();
    }
  }

  Future<void> _releaseMicrophone(rtc.MediaStream microphone) async {
    try {
      for (final track in microphone.getTracks()) {
        await track.stop();
      }
    } finally {
      await microphone.dispose();
    }
  }

  @override
  Future<void> close() async {
    _generation += 1;
    _connectionTimer?.cancel();
    _connectionTimer = null;
    _reportConnectionFailure = null;
    final gathering = _iceGathering;
    _iceGathering = null;
    if (gathering != null && !gathering.isCompleted) {
      gathering.complete();
    }
    final peer = _peer;
    final microphone = _microphone;
    _peer = null;
    _microphone = null;
    peer?.onConnectionState = null;
    peer?.onIceGatheringState = null;
    try {
      if (microphone != null) {
        await _releaseMicrophone(microphone);
      }
    } finally {
      await peer?.dispose();
    }
  }
}
