import 'dart:async';
import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:greencity_mobile/core/i18n/app_strings.dart';
import 'package:greencity_mobile/features/support_call/support_call_banner.dart';
import 'package:material_ui/material_ui.dart';
import 'package:greencity_mobile/core/network/api_client.dart';
import 'package:greencity_mobile/core/realtime/realtime_hub.dart';
import 'package:greencity_mobile/features/support_call/sdp_sanitizer.dart';
import 'package:greencity_mobile/features/support_call/support_call_controller.dart';
import 'package:greencity_mobile/features/support_call/voice_media_engine.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

const String _mixedOfferSdp = 'v=0\r\n'
    'o=- 12345 2 IN IP4 127.0.0.1\r\n'
    's=-\r\n'
    't=0 0\r\n'
    'a=group:BUNDLE 0 1\r\n'
    'm=audio 9 UDP/TLS/RTP/SAVPF 111\r\n'
    'c=IN IP4 0.0.0.0\r\n'
    'a=mid:0\r\n'
    'a=fingerprint:sha-256 AA:BB:CC:DD\r\n'
    'a=candidate:1 1 UDP 2122252543 192.168.1.5 50000 typ host\r\n'
    'm=video 9 UDP/TLS/RTP/SAVPF 96\r\n'
    'c=IN IP4 0.0.0.0\r\n'
    'a=mid:1\r\n'
    'a=fingerprint:sha-256 AA:BB:CC:DD\r\n';

const String _validAnswerSdp = 'v=0\r\n'
    'o=- 67890 2 IN IP4 127.0.0.1\r\n'
    's=-\r\n'
    't=0 0\r\n'
    'm=audio 9 UDP/TLS/RTP/SAVPF 111\r\n'
    'c=IN IP4 0.0.0.0\r\n'
    'a=mid:0\r\n'
    'a=fingerprint:sha-256 11:22:33:44\r\n';

class _FakeMediaEngine implements VoiceMediaEngine {
  List<IceServerConfig> lastIceServers = const <IceServerConfig>[];
  String? appliedRemoteAnswer;
  bool muted = false;
  int closeCount = 0;
  void Function(CallMediaState)? updateState;
  void Function()? fail;

  @override
  bool get isAvailable => true;

  @override
  Future<String> createAudioOffer({
    required List<IceServerConfig> iceServers,
    Duration gatheringTimeout = const Duration(seconds: 4),
    void Function()? onMediaFailed,
    void Function(CallMediaState)? onMediaState,
  }) async {
    updateState = onMediaState;
    fail = onMediaFailed;
    lastIceServers = iceServers;
    return _mixedOfferSdp;
  }

  @override
  Future<String> createAudioAnswer({
    required String remoteOfferSdp,
    required List<IceServerConfig> iceServers,
    Duration gatheringTimeout = const Duration(seconds: 4),
    void Function()? onMediaFailed,
    void Function(CallMediaState)? onMediaState,
  }) async {
    updateState = onMediaState;
    fail = onMediaFailed;
    lastIceServers = iceServers;
    return _validAnswerSdp;
  }

  @override
  Future<void> applyRemoteAnswer(String remoteAnswerSdp) async {
    appliedRemoteAnswer = remoteAnswerSdp;
  }

  @override
  Future<void> setMicrophoneMuted(bool value) async {
    muted = value;
  }

  @override
  Future<void> close() async {
    closeCount += 1;
  }
}

class _PermissionTrackingAudioBridge extends NoopCallAudioBridge {
  int permissionRequests = 0;

  @override
  Future<CallPermissionStatus> requestCallPermissions() {
    permissionRequests += 1;
    return super.requestCallPermissions();
  }
}

class _WaitingPermissionAudioBridge extends NoopCallAudioBridge {
  final permission = Completer<CallPermissionStatus>();

  @override
  Future<CallPermissionStatus> requestCallPermissions() => permission.future;
}

class _CallScenario {
  _CallScenario() {
    api = GreenCityApiClient(
      baseUrl: 'http://127.0.0.1:8000/api/v1',
      clientFactory: () => MockClient(handle),
    );
    realtime = RealtimeHub(apiClient: api);
    controller = SupportCallController(
      apiClient: api,
      realtimeHub: realtime,
      audioBridge: audio,
      mediaEngine: media,
    );
    addTearDown(() {
      controller.dispose();
      audio.dispose();
      realtime.dispose();
      api.dispose();
    });
  }

  late final GreenCityApiClient api;
  late final RealtimeHub realtime;
  late final SupportCallController controller;
  final media = _FakeMediaEngine();
  final audio = NoopCallAudioBridge();
  final actions = <String>[];
  String? id;
  String state = 'ringing';
  bool offline = false;
  bool delayStart = false;
  final posting = Completer<void>();
  final resume = Completer<void>();
  Completer<void>? delayedHeartbeat;
  int? heartbeatError;

  Future<void> bind() => controller.bindChat(chatId: 'chat', voiceEnabled: true);

  Future<http.Response> handle(http.Request request) async {
    if (request.url.path.endsWith('/ice')) {
      return http.Response('{"ice_servers":[]}', 200);
    }
    if (request.method == 'POST') {
      final body = jsonDecode(request.body) as Map<String, dynamic>;
      if (body['call_id'] != null) {
        id = body['call_id'] as String;
        if (delayStart) {
          posting.complete();
          await resume.future;
        }
      } else {
        final action = body['action'] as String;
        actions.add(action);
        if (action == 'heartbeat') {
          final snapshot = view();
          await delayedHeartbeat?.future;
          if (heartbeatError != null) return http.Response('', heartbeatError!);
          if (!offline) return snapshot;
        } else if (!offline) {
          state = 'ended';
        }
      }
    }
    return offline ? http.Response('', 503) : view();
  }

  http.Response view() => http.Response(jsonEncode({
    'available': true,
    'call': id == null ? null : {
      'id': id,
      'caller': 'resident',
      'state': state,
      'answer': state == 'accepted' ? _validAnswerSdp : null,
      'reason': state == 'ended' ? 'ended' : null,
    },
  }), 200);
}

void main() {
  testWidgets('recovers a missed acceptance event and displays actual WebRTC state', (tester) async {
    final scenario = _CallScenario();
    final controller = scenario.controller;
    await scenario.bind();
    expect(await controller.startCall(), isTrue);
    scenario.state = 'accepted';
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: ListenableBuilder(
        listenable: controller,
        builder: (_, _) => SupportCallBanner(
          controller: controller,
          strings: const AppStrings('vi'),
        ),
      )),
    ));
    await tester.pump(const Duration(seconds: 3));
    await tester.pump();
    expect(scenario.media.appliedRemoteAnswer, _validAnswerSdp);
    expect(find.text('Đang kết nối âm thanh…'), findsOneWidget);
    expect(find.textContaining('Đang trong cuộc gọi thoại'), findsNothing);
    scenario.media.updateState!(CallMediaState.connected);
    await tester.pump();
    expect(find.textContaining('Đang trong cuộc gọi thoại'), findsOneWidget);
    scenario.media.updateState!(CallMediaState.reconnecting);
    await tester.pump();
    expect(find.text('Đang kết nối lại âm thanh…'), findsOneWidget);
    scenario.media.updateState!(CallMediaState.connected);
    await tester.pump();
    expect(find.textContaining('Đang trong cuộc gọi thoại'), findsOneWidget);
    await controller.leaveChat();
  });

  testWidgets('another device cannot renew or end the current device call', (tester) async {
    final scenario = _CallScenario()..id = 'external'..state = 'accepted';
    await scenario.bind();
    expect(scenario.controller.isLocalCall, isFalse);
    await tester.pump(const Duration(seconds: 21));
    await scenario.controller.sendHeartbeatNow();
    await scenario.controller.hangupCall();
    await scenario.controller.leaveChat();
    expect(scenario.actions, isEmpty);
    expect(scenario.media.appliedRemoteAnswer, isNull);
  });

  testWidgets('a lost heartbeat releases the microphone and ignores stale server views', (tester) async {
    final scenario = _CallScenario();
    await scenario.bind();
    await scenario.controller.startCall();
    scenario.state = 'accepted';
    await scenario.controller.refreshCallState();
    scenario.offline = true;
    await tester.pump(const Duration(seconds: 41));
    await tester.pump();
    expect(scenario.actions, [...List.filled(4, 'heartbeat'), 'failed']);
    expect(scenario.media.closeCount, greaterThan(0));
    expect(scenario.controller.hasActiveOrRingingCall, isFalse);
    scenario.offline = false;
    await scenario.controller.refreshCallState();
    expect(scenario.controller.hasActiveOrRingingCall, isFalse);
    expect(scenario.controller.available, isFalse);
    scenario.state = 'ended';
    await scenario.controller.refreshCallState();
    expect(scenario.controller.available, isTrue);
    await scenario.controller.leaveChat();
  });

  testWidgets('a stalled heartbeat retries before the next interval and recovers', (tester) async {
    final scenario = _CallScenario();
    await scenario.bind();
    await scenario.controller.startCall();
    scenario.state = 'accepted';
    await scenario.controller.refreshCallState();
    final stalled = Completer<void>();
    scenario.delayedHeartbeat = stalled;
    await tester.pump(const Duration(seconds: 18));
    await scenario.controller.sendHeartbeatNow();
    expect(scenario.actions, ['heartbeat']);
    await tester.pump(const Duration(seconds: 6));
    scenario.delayedHeartbeat = null;
    await tester.pump(const Duration(seconds: 2));
    expect(scenario.actions, ['heartbeat', 'heartbeat']);
    scenario.heartbeatError = 403;
    stalled.complete();
    await tester.pump();
    scenario.heartbeatError = null;
    await tester.pump(const Duration(seconds: 15));
    expect(scenario.actions, List.filled(3, 'heartbeat'));
    expect(scenario.controller.isLocalCall, isTrue);
    expect(scenario.media.closeCount, 0);
    await scenario.controller.leaveChat();
  });

  testWidgets('revoked access stops audio and does not retry', (tester) async {
    final scenario = _CallScenario()..heartbeatError = 403;
    await scenario.bind();
    await scenario.controller.startCall();
    scenario.state = 'accepted';
    await scenario.controller.refreshCallState();
    await tester.pump(const Duration(seconds: 18));
    await tester.pump(const Duration(seconds: 25));
    expect(scenario.actions, ['heartbeat']);
    expect(scenario.controller.isLocalCall, isFalse);
    expect(scenario.media.closeCount, 1);
    await scenario.controller.leaveChat();
  });

  testWidgets('a scheduled retry is scoped to the authenticated session', (tester) async {
    final scenario = _CallScenario()..heartbeatError = 503;
    await scenario.bind();
    await scenario.controller.startCall();
    scenario.state = 'accepted';
    await scenario.controller.refreshCallState();
    await scenario.controller.sendHeartbeatNow();
    scenario.api.rotateScope();
    await tester.pump(const Duration(seconds: 3));
    expect(scenario.actions, ['heartbeat']);
    scenario.controller.resetForScopeChange();
  });

  testWidgets('a retry never transfers to a replacement call', (tester) async {
    final scenario = _CallScenario()..heartbeatError = 503;
    await scenario.bind();
    await scenario.controller.startCall();
    scenario.state = 'accepted';
    await scenario.controller.refreshCallState();
    await scenario.controller.sendHeartbeatNow();
    await scenario.controller.hangupCall();
    scenario.heartbeatError = null;
    scenario.state = 'ringing';
    expect(await scenario.controller.startCall(), isTrue);
    scenario.state = 'accepted';
    await scenario.controller.refreshCallState();
    await tester.pump(const Duration(seconds: 3));
    expect(scenario.actions, ['heartbeat', 'hangup']);
    expect(scenario.controller.isLocalCall, isTrue);
    await scenario.controller.leaveChat();
  });

  testWidgets('a thirty minute call survives intermittent network outages', (tester) async {
    final scenario = _CallScenario();
    await scenario.bind();
    await scenario.controller.startCall();
    scenario.state = 'accepted';
    await scenario.controller.refreshCallState();
    for (var interval = 1; interval <= 100; interval++) {
      scenario.offline = interval % 10 == 0;
      await tester.pump(const Duration(seconds: 18));
      expect(scenario.controller.isLocalCall, isTrue);
    }
    scenario.offline = false;
    await tester.pump(const Duration(seconds: 2));
    expect(scenario.actions, List.filled(110, 'heartbeat'));
    expect(scenario.controller.elapsedSeconds, 1802);
    expect(scenario.media.closeCount, 0);
    await scenario.controller.leaveChat();
  });

  test('an old heartbeat cannot reopen a call after hangup', () async {
    final scenario = _CallScenario();
    await scenario.bind();
    await scenario.controller.startCall();
    scenario.state = 'accepted';
    await scenario.controller.refreshCallState();
    scenario.delayedHeartbeat = Completer<void>();
    final pending = scenario.controller.sendHeartbeatNow();
    await Future<void>.delayed(Duration.zero);
    await scenario.controller.hangupCall();
    scenario.delayedHeartbeat!.complete();
    await pending;
    expect(scenario.controller.call?.isEnded, isTrue);
    expect(scenario.controller.isLocalCall, isFalse);
    expect(scenario.actions, ['heartbeat', 'hangup']);
  });

  test('leaving while the call is posted cancels only that invitation', () async {
    final scenario = _CallScenario()..delayStart = true;
    await scenario.bind();
    final pending = scenario.controller.startCall();
    await scenario.posting.future;
    await scenario.controller.leaveChat();
    scenario.resume.complete();
    expect(await pending, isFalse);
    expect(scenario.actions, ['hangup']);
    expect(scenario.controller.call, isNull);
  });

  test('callbacks from the previous call cannot end the next call', () async {
    final scenario = _CallScenario();
    await scenario.bind();
    await scenario.controller.startCall();
    final oldFailure = scenario.media.fail!;
    final oldState = scenario.media.updateState!;
    await scenario.controller.hangupCall();
    scenario.state = 'ringing';
    expect(await scenario.controller.startCall(), isTrue);
    oldState(CallMediaState.connected);
    oldFailure();
    expect(scenario.controller.mediaState, CallMediaState.connecting);
    expect(scenario.controller.isLocalCall, isTrue);
    expect(scenario.actions, ['hangup']);
  });

  test('leaving chat during the permission dialog cancels the outgoing call', () async {
    final requests = <String>[];
    final api = GreenCityApiClient(
      baseUrl: 'http://127.0.0.1:8000/api/v1',
      clientFactory: () => MockClient((request) async {
        requests.add('${request.method} ${request.url.path}');
        return http.Response('{"available":true}', 200);
      }),
    );
    final realtime = RealtimeHub(apiClient: api, onResyncRequired: () async {});
    final audio = _WaitingPermissionAudioBridge();
    final controller = SupportCallController(
      apiClient: api,
      realtimeHub: realtime,
      audioBridge: audio,
      mediaEngine: _FakeMediaEngine(),
    );
    addTearDown(api.dispose);
    addTearDown(realtime.dispose);
    addTearDown(audio.dispose);
    addTearDown(controller.dispose);

    await controller.bindChat(chatId: 'chat-1', voiceEnabled: true);
    final call = controller.startCall();
    await controller.leaveChat();
    audio.permission.complete(
      const CallPermissionStatus(microphoneGranted: true, bluetoothGranted: false),
    );

    expect(await call, isFalse);
    expect(controller.boundChatId, isNull);
    expect(requests, ['GET /api/v1/support-chat/resident/conversations/chat-1/call']);
  });

  test('skips call requests and microphone permission without a media engine', () async {
    int networkRequests = 0;
    final api = GreenCityApiClient(
      baseUrl: 'http://127.0.0.1:8000/api/v1',
      clientFactory: () => MockClient((_) async {
        networkRequests += 1;
        return http.Response('{"available":true}', 200);
      }),
    );
    final realtime = RealtimeHub(apiClient: api, onResyncRequired: () async {});
    final audio = _PermissionTrackingAudioBridge();
    final controller = SupportCallController(
      apiClient: api,
      realtimeHub: realtime,
      audioBridge: audio,
      mediaEngine: const UnlinkedWebRtcMediaEngine(),
    );
    addTearDown(api.dispose);
    addTearDown(realtime.dispose);
    addTearDown(audio.dispose);
    addTearDown(controller.dispose);

    await controller.bindChat(chatId: 'chat-1', voiceEnabled: true);
    expect(controller.voiceEnabled, isTrue);
    expect(controller.isVoiceSupported, isFalse);
    expect(controller.available, isFalse);
    expect(await controller.startCall(), isFalse);
    expect(await controller.acceptIncomingCall(), isFalse);
    expect(audio.permissionRequests, 0);
    expect(networkRequests, 0);
  });

  test('AudioSdpSanitizer strips video sections, rewrites BUNDLE, and enforces 24 KB + fingerprint + NUL constraints', () {
    final cleaned = AudioSdpSanitizer.sanitizeAndValidate(_mixedOfferSdp);
    expect(cleaned, contains('m=audio '));
    expect(cleaned, isNot(contains('m=video ')));
    expect(cleaned, contains('a=group:BUNDLE 0'));
    expect(cleaned, contains('a=fingerprint:'));

    expect(
      () => AudioSdpSanitizer.sanitizeAndValidate('v=0\r\nm=audio 9 RTP\r\n'),
      throwsA(isA<InvalidAudioSdpException>()),
    );
    expect(
      () => AudioSdpSanitizer.sanitizeAndValidate('$_validAnswerSdp\u0000'),
      throwsA(isA<InvalidAudioSdpException>()),
    );
    final oversized = '$_validAnswerSdp${'a=x:' * 7000}';
    expect(
      () => AudioSdpSanitizer.sanitizeAndValidate(oversized),
      throwsA(isA<InvalidAudioSdpException>()),
    );
  });

  test('SupportCallController handles outgoing call, ICE fetch, remote answer, 18s heartbeat, route switch, and GSM interruption hangup', () async {
    String callState = 'ringing';
    String? postedOffer;
    final recordedActions = <String>[];
    String? activeCallId;

    final api = GreenCityApiClient(
      baseUrl: 'http://127.0.0.1:8000/api/v1',
      clientFactory: () => MockClient((request) async {
        if (request.url.path.endsWith('/call/ice')) {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'ice_servers': <Map<String, dynamic>>[
                <String, dynamic>{
                  'urls': <String>['stun:stun.greencity.local:3478'],
                },
                <String, dynamic>{
                  'urls': <String>['turn:turn.greencity.local:3478'],
                  'username': '1900000000:abc',
                  'credential': 'hmac-token',
                },
              ],
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/call') && request.method == 'GET') {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'available': true,
              'call': activeCallId == null
                  ? null
                  : <String, dynamic>{
                      'id': activeCallId,
                      'state': callState,
                      'caller': 'resident',
                      'accepted_at': callState == 'accepted'
                          ? DateTime.now().toUtc().toIso8601String()
                          : null,
                      'reason': callState == 'ended' ? 'ended' : null,
                      'duration_seconds': callState == 'ended' ? 12 : null,
                      'offer': null,
                      'answer': callState == 'accepted' ? _validAnswerSdp : null,
                    },
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/call') && request.method == 'POST') {
          final body = jsonDecode(request.body) as Map<String, dynamic>;
          activeCallId = body['call_id'] as String;
          postedOffer = body['sdp'] as String;
          callState = 'ringing';
          return http.Response(
            jsonEncode(<String, dynamic>{
              'available': true,
              'call': <String, dynamic>{
                'id': activeCallId,
                'state': 'ringing',
                'caller': 'resident',
                'accepted_at': null,
                'reason': null,
                'duration_seconds': null,
                'offer': null,
                'answer': null,
              },
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.contains('/actions')) {
          final body = jsonDecode(request.body) as Map<String, dynamic>;
          final action = body['action'] as String;
          recordedActions.add(action);
          if (action == 'hangup') {
            callState = 'ended';
          }
          return http.Response(
            jsonEncode(<String, dynamic>{
              'available': true,
              'call': <String, dynamic>{
                'id': activeCallId,
                'state': callState,
                'caller': 'resident',
                'accepted_at': DateTime.now().toUtc().toIso8601String(),
                'reason': callState == 'ended' ? 'ended' : null,
                'duration_seconds': callState == 'ended' ? 12 : null,
                'offer': null,
                'answer': null,
              },
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        return http.Response('', 404);
      }),
    );

    final realtime = RealtimeHub(
      apiClient: api,
      onResyncRequired: () async {},
    );
    final audioBridge = NoopCallAudioBridge();
    final media = _FakeMediaEngine();
    final controller = SupportCallController(
      apiClient: api,
      realtimeHub: realtime,
      audioBridge: audioBridge,
      mediaEngine: media,
      heartbeatInterval: const Duration(milliseconds: 50),
    );

    await controller.bindChat(chatId: 'chat-1', voiceEnabled: true);
    expect(controller.available, isTrue);

    expect(await controller.startCall(), isTrue);
    expect(postedOffer, isNotNull);
    expect(postedOffer, isNot(contains('m=video ')));
    expect(media.lastIceServers.length, 2);
    expect(controller.call?.isOutgoing, isTrue);

    callState = 'accepted';
    await controller.refreshCallState();
    expect(controller.call?.isAccepted, isTrue);
    expect(media.appliedRemoteAnswer, _validAnswerSdp);

    await Future<void>.delayed(const Duration(milliseconds: 80));
    expect(recordedActions, contains('heartbeat'));

    await controller.selectAudioRoute(CallAudioRoute.bluetooth);
    expect(controller.audioRoute, CallAudioRoute.bluetooth);
    await controller.toggleMute();
    expect(controller.muted, isTrue);
    expect(media.muted, isTrue);

    audioBridge.emitInterruption(CallAudioInterruptionType.transient);
    await Future<void>.delayed(Duration.zero);
    expect(controller.gsmPaused, isTrue);
    audioBridge.emitInterruption(CallAudioInterruptionType.resumed);
    await Future<void>.delayed(Duration.zero);
    expect(controller.gsmPaused, isFalse);
    expect(media.muted, isTrue);

    audioBridge.emitInterruption(CallAudioInterruptionType.permanent);
    await Future<void>.delayed(const Duration(milliseconds: 30));
    expect(recordedActions, contains('hangup'));
    expect(controller.call?.isEnded, isTrue);
    expect(media.closeCount, greaterThanOrEqualTo(1));

    controller.dispose();
    audioBridge.dispose();
    realtime.dispose();
  });

  test('SupportCallController accepts and declines incoming staff voice calls cleanly', () async {
    String callState = 'ringing';
    String? postedAnswer;

    final api = GreenCityApiClient(
      baseUrl: 'http://127.0.0.1:8000/api/v1',
      clientFactory: () => MockClient((request) async {
        if (request.url.path.endsWith('/call/ice')) {
          return http.Response(
            jsonEncode(<String, dynamic>{'ice_servers': <dynamic>[]}),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/call') && request.method == 'GET') {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'available': true,
              'call': <String, dynamic>{
                'id': 'call-in-1',
                'state': callState,
                'caller': 'staff',
                'accepted_at': null,
                'reason': null,
                'duration_seconds': null,
                'offer': _mixedOfferSdp,
                'answer': null,
              },
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/call/call-in-1/actions')) {
          final body = jsonDecode(request.body) as Map<String, dynamic>;
          if (body['action'] == 'accept') {
            postedAnswer = body['sdp'] as String?;
            callState = 'accepted';
          }
          return http.Response(
            jsonEncode(<String, dynamic>{
              'available': true,
              'call': <String, dynamic>{
                'id': 'call-in-1',
                'state': callState,
                'caller': 'staff',
                'accepted_at': DateTime.now().toUtc().toIso8601String(),
                'reason': null,
                'duration_seconds': null,
                'offer': null,
                'answer': null,
              },
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        return http.Response('', 404);
      }),
    );

    final realtime = RealtimeHub(
      apiClient: api,
      onResyncRequired: () async {},
    );
    final audioBridge = NoopCallAudioBridge();
    final media = _FakeMediaEngine();
    final controller = SupportCallController(
      apiClient: api,
      realtimeHub: realtime,
      audioBridge: audioBridge,
      mediaEngine: media,
    );

    await controller.bindChat(chatId: 'chat-2', voiceEnabled: true);
    expect(controller.call?.isIncoming, isTrue);
    expect(controller.isIncomingRinging, isTrue);
    expect(audioBridge.ringtoneActive, isTrue);
    expect(audioBridge.ringtoneStartCount, 1);

    expect(await controller.acceptIncomingCall(), isTrue);
    expect(postedAnswer, contains('m=audio '));
    expect(controller.call?.isAccepted, isTrue);
    expect(controller.isIncomingRinging, isFalse);
    expect(audioBridge.ringtoneActive, isFalse);
    expect(audioBridge.ringtoneStopCount, 1);

    controller.dispose();
    audioBridge.dispose();
    realtime.dispose();
  });

  testWidgets('incoming ringtone can be silenced from banner, stays muted on refresh, and rings again for next call', (tester) async {
    String callId = 'call-ring-1';
    String callState = 'ringing';
    final api = GreenCityApiClient(
      baseUrl: 'http://127.0.0.1:8000/api/v1',
      clientFactory: () => MockClient((request) async {
        if (request.url.path.endsWith('/actions')) {
          callState = 'ended';
        }
        return http.Response(
          jsonEncode(<String, dynamic>{
            'available': true,
            'call': <String, dynamic>{
              'id': callId,
              'state': callState,
              'caller': 'staff',
              'accepted_at': null,
              'reason': callState == 'ended' ? 'declined' : null,
              'duration_seconds': null,
              'offer': _mixedOfferSdp,
              'answer': null,
            },
          }),
          200,
          headers: const <String, String>{'content-type': 'application/json'},
        );
      }),
    );
    final realtime = RealtimeHub(apiClient: api, onResyncRequired: () async {});
    final audioBridge = NoopCallAudioBridge();
    final media = _FakeMediaEngine();
    final controller = SupportCallController(
      apiClient: api,
      realtimeHub: realtime,
      audioBridge: audioBridge,
      mediaEngine: media,
    );
    addTearDown(() {
      controller.dispose();
      audioBridge.dispose();
      realtime.dispose();
      api.dispose();
    });

    await controller.bindChat(chatId: 'chat-ring', voiceEnabled: true);
    expect(audioBridge.ringtoneActive, isTrue);
    expect(audioBridge.ringtoneStartCount, 1);

    await tester.pumpWidget(MaterialApp(
      home: Scaffold(
        body: ListenableBuilder(
          listenable: controller,
          builder: (_, _) => SupportCallBanner(
            controller: controller,
            strings: const AppStrings('vi'),
          ),
        ),
      ),
    ));
    expect(find.text('Tắt chuông'), findsOneWidget);
    await tester.tap(find.text('Tắt chuông'));
    await tester.pump();

    expect(controller.ringMuted, isTrue);
    expect(audioBridge.ringtoneActive, isFalse);
    expect(audioBridge.ringtoneStopCount, 1);
    expect(find.text('Tắt chuông'), findsNothing);

    await controller.refreshCallState();
    expect(audioBridge.ringtoneActive, isFalse);
    expect(audioBridge.ringtoneStartCount, 1);

    await controller.leaveChat();
    await controller.bindChat(chatId: 'chat-ring', voiceEnabled: true);
    expect(controller.ringMuted, isTrue);
    expect(audioBridge.ringtoneActive, isFalse);
    expect(audioBridge.ringtoneStartCount, 1);

    await controller.declineIncomingCall();
    expect(controller.call?.isEnded, isTrue);

    callId = 'call-ring-2';
    callState = 'ringing';
    await controller.refreshCallState();
    expect(controller.ringMuted, isFalse);
    expect(audioBridge.ringtoneActive, isTrue);
    expect(audioBridge.ringtoneStartCount, 2);

    await controller.leaveChat();
    expect(audioBridge.ringtoneActive, isFalse);
  });
}
