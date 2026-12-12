import 'dart:async';

import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../i18n/app_strings.dart';
import '../network/api_error.dart';
import '../security/device_platform.dart';

class ErrorBannerWithCorrelation extends StatelessWidget {
  const ErrorBannerWithCorrelation({
    super.key,
    required this.error,
    required this.strings,
    this.onRetry,
    this.onDismiss,
  });

  final ApiError error;
  final AppStrings strings;
  final VoidCallback? onRetry;
  final VoidCallback? onDismiss;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Semantics(
      liveRegion: true,
      child: Container(
        width: double.infinity,
        padding: const EdgeInsets.all(14),
        decoration: BoxDecoration(
          color: theme.colorScheme.errorContainer,
          borderRadius: BorderRadius.circular(12),
        ),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Icon(
              Icons.error_outline,
              color: theme.colorScheme.onErrorContainer,
            ),
            const SizedBox(width: 12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Text(
                    error.message,
                    style: theme.textTheme.bodyMedium?.copyWith(
                      color: theme.colorScheme.onErrorContainer,
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                  if (error.correlationId.isNotEmpty) ...<Widget>[
                    const SizedBox(height: 4),
                    SelectableText(
                      strings.correlationLabel(error.correlationId),
                      style: theme.textTheme.bodySmall?.copyWith(
                        color: theme.colorScheme.onErrorContainer,
                      ),
                    ),
                  ],
                  if (error.isRateLimited &&
                      error.retryAfterSeconds != null &&
                      error.retryAfterSeconds! > 0) ...<Widget>[
                    const SizedBox(height: 4),
                    Text(
                      strings.waitSecondsLabel(error.retryAfterSeconds!),
                      style: theme.textTheme.bodySmall?.copyWith(
                        color: theme.colorScheme.onErrorContainer,
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                  ],
                  if (onRetry != null) ...<Widget>[
                    const SizedBox(height: 4),
                    TextButton(
                      onPressed: onRetry,
                      style: TextButton.styleFrom(
                        foregroundColor: theme.colorScheme.onErrorContainer,
                        minimumSize: const Size(48, 48),
                        tapTargetSize: MaterialTapTargetSize.padded,
                      ),
                      child: Text(strings.retryButton),
                    ),
                  ],
                ],
              ),
            ),
            if (onDismiss != null)
              IconButton(
                tooltip: strings.dismissButton,
                onPressed: onDismiss,
                icon: Icon(
                  Icons.close,
                  color: theme.colorScheme.onErrorContainer,
                ),
              ),
          ],
        ),
      ),
    );
  }
}

class RateLimitCountdownButton extends StatefulWidget {
  const RateLimitCountdownButton({
    super.key,
    required this.label,
    required this.busyLabel,
    required this.isBusy,
    required this.retryAfterSeconds,
    required this.strings,
    required this.onPressed,
  });

  final String label;
  final String busyLabel;
  final bool isBusy;
  final int? retryAfterSeconds;
  final AppStrings strings;
  final VoidCallback? onPressed;

  @override
  State<RateLimitCountdownButton> createState() =>
      _RateLimitCountdownButtonState();
}

class _RateLimitCountdownButtonState extends State<RateLimitCountdownButton> {
  Timer? _timer;
  int _remainingSeconds = 0;

  @override
  void initState() {
    super.initState();
    _syncCountdown(widget.retryAfterSeconds);
  }

  @override
  void didUpdateWidget(covariant RateLimitCountdownButton oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.retryAfterSeconds != oldWidget.retryAfterSeconds &&
        widget.retryAfterSeconds != null &&
        widget.retryAfterSeconds! > 0) {
      _syncCountdown(widget.retryAfterSeconds);
    }
  }

  void _syncCountdown(int? seconds) {
    _timer?.cancel();
    if (seconds == null || seconds <= 0) {
      _remainingSeconds = 0;
      return;
    }
    _remainingSeconds = seconds;
    _timer = Timer.periodic(const Duration(seconds: 1), (timer) {
      if (!mounted) {
        timer.cancel();
        return;
      }
      setState(() {
        _remainingSeconds -= 1;
        if (_remainingSeconds <= 0) {
          _remainingSeconds = 0;
          timer.cancel();
        }
      });
    });
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final disabled = widget.isBusy || _remainingSeconds > 0 || widget.onPressed == null;
    final caption = widget.isBusy
        ? widget.busyLabel
        : _remainingSeconds > 0
            ? widget.strings.waitSecondsLabel(_remainingSeconds)
            : widget.label;
    return SizedBox(
      width: double.infinity,
      child: FilledButton(
        onPressed: disabled ? null : widget.onPressed,
        child: widget.isBusy
            ? Row(
                mainAxisAlignment: MainAxisAlignment.center,
                children: <Widget>[
                  const SizedBox(
                    width: 18,
                    height: 18,
                    child: CircularProgressIndicator(strokeWidth: 2),
                  ),
                  const SizedBox(width: 10),
                  Text(caption),
                ],
              )
            : Text(caption),
      ),
    );
  }
}

class SecureScreenScope extends StatefulWidget {
  const SecureScreenScope({
    super.key,
    required this.child,
  });

  final Widget child;

  @override
  State<SecureScreenScope> createState() => _SecureScreenScopeState();
}

class _SecureScreenScopeState extends State<SecureScreenScope> {
  static final Expando<int> _activeCounts = Expando<int>('secureScreenCount');

  DevicePlatformBridge? _bridge;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_bridge == null) {
      final bridge = context.read<DevicePlatformBridge>();
      _bridge = bridge;
      final nextCount = (_activeCounts[bridge] ?? 0) + 1;
      _activeCounts[bridge] = nextCount;
      if (nextCount == 1) {
        unawaited(bridge.setSecureScreen(true));
      }
    }
  }

  @override
  void dispose() {
    final bridge = _bridge;
    if (bridge != null) {
      final current = _activeCounts[bridge] ?? 0;
      final nextCount = current > 0 ? current - 1 : 0;
      _activeCounts[bridge] = nextCount;
      if (nextCount == 0) {
        unawaited(bridge.setSecureScreen(false));
      }
    }
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => widget.child;
}
