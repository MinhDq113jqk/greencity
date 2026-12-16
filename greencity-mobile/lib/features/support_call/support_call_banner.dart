import 'dart:async';
import 'dart:io';

import 'package:material_ui/material_ui.dart';

import '../../app/theme/app_theme.dart';
import '../../core/i18n/app_strings.dart';
import '../../core/widgets/brand_widgets.dart';
import '../../core/widgets/status_widgets.dart';
import 'support_call_controller.dart';
import 'voice_media_engine.dart';

bool _isCallBannerTestRuntime() {
  try {
    return Platform.environment.containsKey('FLUTTER_TEST');
  } catch (_) {
    return false;
  }
}

class SupportCallBanner extends StatelessWidget {
  const SupportCallBanner({
    super.key,
    required this.controller,
    required this.strings,
  });

  final SupportCallController controller;
  final AppStrings strings;

  String _formatDuration(int totalSeconds) {
    final minutes = (totalSeconds ~/ 60).toString().padLeft(2, '0');
    final seconds = (totalSeconds % 60).toString().padLeft(2, '0');
    return '$minutes:$seconds';
  }

  String _callTitle(SupportCallSnapshot call) {
    if (call.isOutgoing) return strings.callOutgoingTitle;
    return switch (controller.mediaState) {
      CallMediaState.connecting => strings.callConnectingTitle,
      CallMediaState.reconnecting => strings.callReconnectingTitle,
      CallMediaState.connected =>
        '${strings.callConnectedTitle} · ${_formatDuration(controller.elapsedSeconds)}',
    };
  }

  String _routeLabel(CallAudioRoute route) {
    switch (route) {
      case CallAudioRoute.earpiece:
        return strings.callRouteEarpiece;
      case CallAudioRoute.speaker:
        return strings.callRouteSpeaker;
      case CallAudioRoute.bluetooth:
        return strings.callRouteBluetooth;
    }
  }

  IconData _routeIcon(CallAudioRoute route) {
    switch (route) {
      case CallAudioRoute.earpiece:
        return Icons.hearing_outlined;
      case CallAudioRoute.speaker:
        return Icons.volume_up_outlined;
      case CallAudioRoute.bluetooth:
        return Icons.bluetooth_audio_outlined;
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final brand = BrandPalette.of(context);
    final call = controller.call;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        if (controller.lastError != null)
          Padding(
            padding: const EdgeInsets.fromLTRB(12, 8, 12, 0),
            child: ErrorBannerWithCorrelation(
              error: controller.lastError!,
              strings: strings,
              onDismiss: controller.clearFeedback,
            ),
          ),
        if (controller.statusNotice != null)
          Padding(
            padding: const EdgeInsets.fromLTRB(12, 8, 12, 0),
            child: Container(
              padding: const EdgeInsets.all(10),
              decoration: BoxDecoration(
                color: brand.surfaceSoft,
                borderRadius: BorderRadius.circular(12),
                border: Border.all(color: brand.cardBorder),
              ),
              child: Text(controller.statusNotice!),
            ),
          ),
        if (call != null && call.isIncoming)
          Padding(
            padding: const EdgeInsets.fromLTRB(12, 8, 12, 0),
            child: Card(
              color: theme.colorScheme.primaryContainer,
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    Row(
                      children: <Widget>[
                        _PulsingCallAvatar(
                          icon: Icons.ring_volume_outlined,
                          tint: brand.emerald,
                          active: true,
                        ),
                        const SizedBox(width: 12),
                        Expanded(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: <Widget>[
                              Text(
                                strings.callIncomingTitle,
                                style: theme.textTheme.titleSmall?.copyWith(
                                  fontWeight: FontWeight.w800,
                                ),
                              ),
                              const SizedBox(height: 4),
                              Wrap(
                                spacing: 8,
                                runSpacing: 4,
                                crossAxisAlignment: WrapCrossAlignment.center,
                                children: <Widget>[
                                  StatusPill(
                                    label: strings.isEnglish ? 'Ringing' : 'Đang đổ chuông',
                                    tone: BrandStatusTone.emerald,
                                    compact: true,
                                  ),
                                  if (!controller.ringMuted)
                                    TextButton.icon(
                                      style: TextButton.styleFrom(
                                        visualDensity: VisualDensity.compact,
                                        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
                                        minimumSize: Size.zero,
                                        tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                                      ),
                                      onPressed: () {
                                        BrandHaptics.selection();
                                        controller.muteIncomingRingtone();
                                      },
                                      icon: const Icon(Icons.notifications_off_outlined, size: 16),
                                      label: Text(strings.callMuteRingtoneAction),
                                    ),
                                ],
                              ),
                            ],
                          ),
                        ),
                      ],
                    ),
                    const SizedBox(height: 14),
                    Row(
                      children: <Widget>[
                        Expanded(
                          child: OutlinedButton.icon(
                            style: OutlinedButton.styleFrom(
                              minimumSize: const Size(0, 48),
                              foregroundColor: brand.coralAlert,
                              side: BorderSide(color: brand.coralAlert),
                            ),
                            onPressed: controller.busy
                                ? null
                                : () {
                                    BrandHaptics.medium();
                                    unawaited(controller.declineIncomingCall());
                                  },
                            icon: const Icon(Icons.call_end_rounded),
                            label: Text(strings.callDeclineAction),
                          ),
                        ),
                        const SizedBox(width: 10),
                        Expanded(
                          child: FilledButton.icon(
                            style: FilledButton.styleFrom(
                              minimumSize: const Size(0, 48),
                              backgroundColor: brand.canopy,
                              foregroundColor: Colors.white,
                            ),
                            onPressed: controller.busy
                                ? null
                                : () {
                                    BrandHaptics.medium();
                                    unawaited(controller.acceptIncomingCall());
                                  },
                            icon: const Icon(Icons.call_rounded),
                            label: Text(strings.callAcceptAction),
                          ),
                        ),
                      ],
                    ),
                  ],
                ),
              ),
            ),
          )
        else if (call != null &&
            (call.isOutgoing || call.isAccepted) &&
            !controller.isLocalCall)
          Padding(
            padding: const EdgeInsets.fromLTRB(12, 8, 12, 0),
            child: StatusPill(
              label: strings.callElsewhereTitle,
              tone: BrandStatusTone.info,
              icon: Icons.devices_outlined,
            ),
          )
        else if (call != null && (call.isOutgoing || call.isAccepted))
          Padding(
            padding: const EdgeInsets.fromLTRB(12, 8, 12, 0),
            child: Card(
              color: brand.surfaceSoft,
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    Row(
                      children: <Widget>[
                        _PulsingCallAvatar(
                          icon: call.isAccepted
                              ? Icons.phone_in_talk_rounded
                              : Icons.phone_forwarded_rounded,
                          tint: call.isAccepted ? brand.emerald : brand.riverBlue,
                          active: true,
                        ),
                        const SizedBox(width: 12),
                        Expanded(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: <Widget>[
                              Text(
                                _callTitle(call),
                                style: BrandTypography.tabular(
                                  theme.textTheme.titleSmall?.copyWith(
                                    fontWeight: FontWeight.w800,
                                  ),
                                ),
                              ),
                              const SizedBox(height: 4),
                              StatusPill(
                                label: controller.muted
                                    ? strings.callMuteAction
                                    : _routeLabel(controller.audioRoute),
                                tone: controller.muted
                                    ? BrandStatusTone.warning
                                    : BrandStatusTone.emerald,
                                icon: controller.muted
                                    ? Icons.mic_off_outlined
                                    : _routeIcon(controller.audioRoute),
                                compact: true,
                              ),
                            ],
                          ),
                        ),
                      ],
                    ),
                    const SizedBox(height: 12),
                    Wrap(
                      spacing: 8,
                      runSpacing: 8,
                      crossAxisAlignment: WrapCrossAlignment.center,
                      children: <Widget>[
                        OutlinedButton.icon(
                          style: OutlinedButton.styleFrom(
                            minimumSize: const Size(0, 48),
                          ),
                          onPressed: () {
                            BrandHaptics.selection();
                            unawaited(controller.toggleMute());
                          },
                          icon: Icon(
                            controller.muted ? Icons.mic_off : Icons.mic,
                            size: 18,
                          ),
                          label: Text(
                            controller.muted
                                ? strings.callUnmuteAction
                                : strings.callMuteAction,
                          ),
                        ),
                        ...controller.availableRoutes.map(
                          (route) => ChoiceChip(
                            avatar: Icon(_routeIcon(route), size: 16),
                            label: Text(_routeLabel(route)),
                            selected: controller.audioRoute == route,
                            onSelected: (_) {
                              BrandHaptics.selection();
                              unawaited(controller.selectAudioRoute(route));
                            },
                          ),
                        ),
                        FilledButton.icon(
                          style: FilledButton.styleFrom(
                            minimumSize: const Size(0, 48),
                            backgroundColor: brand.coralAlert,
                            foregroundColor: Colors.white,
                          ),
                          onPressed: controller.busy
                              ? null
                              : () {
                                  BrandHaptics.medium();
                                  unawaited(controller.hangupCall());
                                },
                          icon: const Icon(Icons.call_end_rounded, size: 18),
                          label: Text(strings.callHangupAction),
                        ),
                      ],
                    ),
                  ],
                ),
              ),
            ),
          )
        else if (call != null && call.isEnded && call.reason != null)
          Padding(
            padding: const EdgeInsets.fromLTRB(12, 8, 12, 0),
            child: Align(
              alignment: Alignment.centerLeft,
              child: StatusPill(
                label:
                    '${strings.callEndReasonLabel(call.reason!)}'
                    '${call.durationSeconds != null && call.durationSeconds! > 0 ? ' · ${_formatDuration(call.durationSeconds!)}' : ''}',
                tone: BrandStatusTone.neutral,
                icon: Icons.phone_missed_outlined,
              ),
            ),
          ),
      ],
    );
  }
}

class _PulsingCallAvatar extends StatefulWidget {
  const _PulsingCallAvatar({
    required this.icon,
    required this.tint,
    required this.active,
  });

  final IconData icon;
  final Color tint;
  final bool active;

  @override
  State<_PulsingCallAvatar> createState() => _PulsingCallAvatarState();
}

class _PulsingCallAvatarState extends State<_PulsingCallAvatar>
    with SingleTickerProviderStateMixin {
  AnimationController? _controller;

  @override
  void initState() {
    super.initState();
    if (widget.active && !_isCallBannerTestRuntime()) {
      _controller = AnimationController(
        vsync: this,
        duration: const Duration(milliseconds: 1200),
      )..repeat(reverse: true);
    }
  }

  @override
  void dispose() {
    _controller?.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final reducedMotion = MediaQuery.disableAnimationsOf(context);
    final controller = _controller;

    Widget buildCircle(double haloAlpha, double scale) {
      return SizedBox(
        width: 48,
        height: 48,
        child: Stack(
          alignment: Alignment.center,
          children: <Widget>[
            Transform.scale(
              scale: scale,
              child: Container(
                width: 44,
                height: 44,
                decoration: BoxDecoration(
                  shape: BoxShape.circle,
                  color: widget.tint.withValues(alpha: haloAlpha),
                ),
              ),
            ),
            Container(
              width: 38,
              height: 38,
              decoration: BoxDecoration(
                shape: BoxShape.circle,
                color: widget.tint,
              ),
              child: Icon(widget.icon, color: Colors.white, size: 20),
            ),
          ],
        ),
      );
    }

    if (reducedMotion || controller == null) {
      return buildCircle(0.22, 1.04);
    }

    return AnimatedBuilder(
      animation: controller,
      builder: (context, child) {
        final t = controller.value;
        return buildCircle(0.3 - (0.18 * t), 1.0 + (0.14 * t));
      },
    );
  }
}
