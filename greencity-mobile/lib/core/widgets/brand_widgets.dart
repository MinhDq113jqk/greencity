import 'dart:async';
import 'dart:io';

import 'package:flutter/services.dart';
import 'package:intl/intl.dart';
import 'package:material_ui/material_ui.dart';

import '../../app/theme/app_theme.dart';
import '../theme/brand_assets.dart';

bool _isFlutterTestRuntime() {
  try {
    return Platform.environment.containsKey('FLUTTER_TEST');
  } catch (_) {
    return false;
  }
}

class BrandHaptics {
  const BrandHaptics._();

  static void selection() {
    if (_isFlutterTestRuntime()) {
      return;
    }
    unawaited(HapticFeedback.selectionClick());
  }

  static void light() {
    if (_isFlutterTestRuntime()) {
      return;
    }
    unawaited(HapticFeedback.lightImpact());
  }

  static void medium() {
    if (_isFlutterTestRuntime()) {
      return;
    }
    unawaited(HapticFeedback.mediumImpact());
  }
}

class BrandTypography {
  const BrandTypography._();

  static TextStyle tabular(TextStyle? base) {
    return (base ?? const TextStyle()).copyWith(
      fontFeatures: const <FontFeature>[FontFeature.tabularFigures()],
    );
  }
}

enum BrandStatusTone {
  emerald,
  info,
  warning,
  danger,
  violet,
  neutral,
}

class StatusPill extends StatelessWidget {
  const StatusPill({
    super.key,
    required this.label,
    this.tone = BrandStatusTone.neutral,
    this.icon,
    this.compact = false,
  });

  final String label;
  final BrandStatusTone tone;
  final IconData? icon;
  final bool compact;

  static BrandStatusTone toneForCode(String rawStatus) {
    final upper = rawStatus.trim().toUpperCase();
    if (upper.contains('APPROV') ||
        upper.contains('ACTIVE') ||
        upper.contains('PAID') ||
        upper.contains('CLOSED') ||
        upper.contains('COMPLET') ||
        upper.contains('CONFIRM') ||
        upper.contains('RESOLVED') ||
        upper.contains('PUBLISHED') ||
        upper == 'CURRENT') {
      return BrandStatusTone.emerald;
    }
    if (upper.contains('REJECT') ||
        upper.contains('CANCEL') ||
        upper.contains('OVERDUE') ||
        upper.contains('LOST') ||
        upper.contains('REVOK') ||
        upper.contains('FAIL') ||
        upper.contains('URGENT') ||
        upper.contains('EMERGENCY') ||
        upper.contains('DISPUT') ||
        upper.contains('VIOLAT') ||
        upper.contains('DEACTIVAT')) {
      return BrandStatusTone.danger;
    }
    if (upper.contains('WAIT') ||
        upper.contains('PEND') ||
        upper.contains('PAUS') ||
        upper.contains('MAINTEN') ||
        upper.contains('EXPI') ||
        upper.contains('HOLD') ||
        upper.contains('QUEUED') ||
        upper.contains('RECHECK') ||
        upper.contains('SUPPLEMENT')) {
      return BrandStatusTone.warning;
    }
    if (upper.contains('PROGRESS') ||
        upper.contains('ASSIGN') ||
        upper.contains('OPEN') ||
        upper.contains('ISSUED') ||
        upper.contains('NEW') ||
        upper.contains('NOTICE') ||
        upper.contains('SUBMIT')) {
      return BrandStatusTone.info;
    }
    if (upper.contains('EVENT') ||
        upper.contains('PROPOS') ||
        upper.contains('COMPLAINT')) {
      return BrandStatusTone.violet;
    }
    return BrandStatusTone.neutral;
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final brand = BrandPalette.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final Color accent;
    final Color foreground;
    switch (tone) {
      case BrandStatusTone.emerald:
        accent = brand.canopy;
        foreground = isDark ? brand.emerald : const Color(0xFF065F46);
      case BrandStatusTone.info:
        accent = brand.riverBlue;
        foreground = isDark ? brand.riverBlue : const Color(0xFF075985);
      case BrandStatusTone.warning:
        accent = brand.sunGold;
        foreground = isDark ? brand.sunGold : const Color(0xFF92400E);
      case BrandStatusTone.danger:
        accent = brand.coralAlert;
        foreground = isDark ? brand.coralAlert : const Color(0xFF991B1B);
      case BrandStatusTone.violet:
        accent = brand.violetAccent;
        foreground = isDark ? brand.violetAccent : const Color(0xFF5B21B6);
      case BrandStatusTone.neutral:
        accent = theme.colorScheme.outline;
        foreground = theme.colorScheme.onSurfaceVariant;
    }

    return Container(
      padding: EdgeInsets.symmetric(
        horizontal: compact ? 8 : 10,
        vertical: compact ? 3 : 5,
      ),
      decoration: BoxDecoration(
        color: accent.withValues(alpha: isDark ? 0.2 : 0.12),
        borderRadius: BorderRadius.circular(999),
        border: Border.all(
          color: accent.withValues(alpha: isDark ? 0.4 : 0.26),
        ),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: <Widget>[
          if (icon != null) ...<Widget>[
            ExcludeSemantics(
              child: Icon(
                icon,
                size: compact ? 13 : 15,
                color: foreground,
              ),
            ),
            const SizedBox(width: 4),
          ],
          Flexible(
            child: Text(
              label,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: theme.textTheme.labelSmall?.copyWith(
                color: foreground,
                fontWeight: FontWeight.w700,
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class FileTypeBadge extends StatelessWidget {
  const FileTypeBadge({
    super.key,
    required this.fileType,
    this.size = 42,
  });

  final String fileType;
  final double size;

  @override
  Widget build(BuildContext context) {
    final normalized = fileType.trim().toUpperCase();
    final brand = BrandPalette.of(context);
    final Color tint;
    final String shortText;
    if (normalized.contains('PDF')) {
      tint = brand.coralAlert;
      shortText = 'PDF';
    } else if (normalized.contains('DOC')) {
      tint = const Color(0xFF2563EB);
      shortText = 'DOC';
    } else if (normalized.contains('XML')) {
      tint = brand.violetAccent;
      shortText = 'XML';
    } else if (normalized.contains('ZIP')) {
      tint = brand.emerald;
      shortText = 'ZIP';
    } else if (normalized.contains('PNG') ||
        normalized.contains('JPG') ||
        normalized.contains('JPEG') ||
        normalized.contains('IMG')) {
      tint = brand.riverBlue;
      shortText = 'IMG';
    } else {
      tint = brand.sunGold;
      shortText = normalized.length > 4 ? normalized.substring(0, 4) : (normalized.isEmpty ? 'FILE' : normalized);
    }

    final isDark = Theme.of(context).brightness == Brightness.dark;
    return Container(
      width: size,
      height: size,
      alignment: Alignment.center,
      decoration: BoxDecoration(
        color: tint.withValues(alpha: isDark ? 0.22 : 0.12),
        borderRadius: BorderRadius.circular(12),
        border: Border.all(
          color: tint.withValues(alpha: isDark ? 0.42 : 0.26),
        ),
      ),
      child: Text(
        shortText,
        style: Theme.of(context).textTheme.labelSmall?.copyWith(
              color: tint,
              fontWeight: FontWeight.w800,
              letterSpacing: 0.2,
            ),
      ),
    );
  }
}

class SkeletonBox extends StatefulWidget {
  const SkeletonBox({
    super.key,
    this.width = double.infinity,
    required this.height,
    this.borderRadius = 10,
  });

  final double width;
  final double height;
  final double borderRadius;

  @override
  State<SkeletonBox> createState() => _SkeletonBoxState();
}

class _SkeletonBoxState extends State<SkeletonBox>
    with SingleTickerProviderStateMixin {
  AnimationController? _controller;

  @override
  void initState() {
    super.initState();
    if (!_isFlutterTestRuntime()) {
      _controller = AnimationController(
        vsync: this,
        duration: const Duration(milliseconds: 1100),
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
    final isDark = Theme.of(context).brightness == Brightness.dark;
    final baseColor =
        isDark ? const Color(0xFF1F332B) : const Color(0xFFDDE9E3);
    final highlightColor =
        isDark ? const Color(0xFF2B453A) : const Color(0xFFEDF5F1);
    final controller = _controller;

    if (reducedMotion || controller == null) {
      return Container(
        width: widget.width,
        height: widget.height,
        decoration: BoxDecoration(
          color: baseColor,
          borderRadius: BorderRadius.circular(widget.borderRadius),
        ),
      );
    }

    return AnimatedBuilder(
      animation: controller,
      builder: (context, child) {
        return Container(
          width: widget.width,
          height: widget.height,
          decoration: BoxDecoration(
            color: Color.lerp(baseColor, highlightColor, controller.value),
            borderRadius: BorderRadius.circular(widget.borderRadius),
          ),
        );
      },
    );
  }
}

class SkeletonCardList extends StatelessWidget {
  const SkeletonCardList({
    super.key,
    this.count = 3,
    this.padding = const EdgeInsets.symmetric(vertical: 6),
  });

  final int count;
  final EdgeInsetsGeometry padding;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: padding,
      child: Column(
        children: <Widget>[
          for (int i = 0; i < count; i++) ...<Widget>[
            const Card(
              child: Padding(
                padding: EdgeInsets.all(16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    Row(
                      children: <Widget>[
                        SkeletonBox(width: 40, height: 40, borderRadius: 12),
                        SizedBox(width: 12),
                        Expanded(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: <Widget>[
                              SkeletonBox(width: 160, height: 14),
                              SizedBox(height: 8),
                              SkeletonBox(width: 110, height: 11),
                            ],
                          ),
                        ),
                      ],
                    ),
                    SizedBox(height: 14),
                    SkeletonBox(height: 12),
                    SizedBox(height: 8),
                    SkeletonBox(width: 220, height: 12),
                  ],
                ),
              ),
            ),
            if (i < count - 1) const SizedBox(height: 10),
          ],
        ],
      ),
    );
  }
}

class WorkflowStepperTimeline extends StatelessWidget {
  const WorkflowStepperTimeline({
    super.key,
    required this.status,
    required this.isEnglish,
  });

  final String status;
  final bool isEnglish;

  static int resolveStepIndex(String rawStatus) {
    switch (rawStatus.trim().toUpperCase()) {
      case 'NEW':
      case 'WAITING_INFO':
        return 0;
      case 'TRIAGED':
      case 'ASSIGNED':
        return 1;
      case 'IN_PROGRESS':
      case 'REOPENED':
        return 2;
      case 'WAITING_ACCEPTANCE':
      case 'RESOLVED':
        return 3;
      case 'CLOSED':
        return 4;
      default:
        return 0;
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final brand = BrandPalette.of(context);
    final upper = status.trim().toUpperCase();
    final isCancelled = upper == 'CANCELLED' || upper == 'REJECTED';
    final isWaitingInfo = upper == 'WAITING_INFO';
    final activeIndex = resolveStepIndex(upper);

    final steps = isEnglish
        ? const <String>[
            'Received',
            'Assigned',
            'In progress',
            'Acceptance',
            'Closed',
          ]
        : const <String>[
            'Tiếp nhận',
            'Phân công',
            'Đang xử lý',
            'Nghiệm thu',
            'Hoàn tất',
          ];

    if (isCancelled) {
      return StatusPill(
        label: isEnglish ? 'Cancelled / Closed' : 'Đã hủy / Đóng yêu cầu',
        tone: BrandStatusTone.danger,
        icon: Icons.cancel_outlined,
      );
    }

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Wrap(
          spacing: 8,
          runSpacing: 8,
          children: <Widget>[
            for (int i = 0; i < steps.length; i++)
              _StepChip(
                index: i + 1,
                label: steps[i],
                completed: i < activeIndex || (activeIndex == steps.length - 1 && i == activeIndex),
                active: i == activeIndex && activeIndex < steps.length - 1,
                warning: isWaitingInfo && i == 0,
                brand: brand,
                theme: theme,
              ),
          ],
        ),
      ],
    );
  }
}

class _StepChip extends StatelessWidget {
  const _StepChip({
    required this.index,
    required this.label,
    required this.completed,
    required this.active,
    required this.warning,
    required this.brand,
    required this.theme,
  });

  final int index;
  final String label;
  final bool completed;
  final bool active;
  final bool warning;
  final BrandPalette brand;
  final ThemeData theme;

  @override
  Widget build(BuildContext context) {
    final isDark = theme.brightness == Brightness.dark;
    final Color bg;
    final Color border;
    final Color fg;
    if (warning) {
      bg = brand.sunGold.withValues(alpha: isDark ? 0.24 : 0.14);
      border = brand.sunGold.withValues(alpha: 0.5);
      fg = isDark ? brand.sunGold : const Color(0xFF92400E);
    } else if (completed) {
      bg = brand.canopy.withValues(alpha: isDark ? 0.24 : 0.14);
      border = brand.canopy.withValues(alpha: 0.45);
      fg = isDark ? brand.emerald : const Color(0xFF065F46);
    } else if (active) {
      bg = theme.colorScheme.primaryContainer;
      border = theme.colorScheme.primary;
      fg = theme.colorScheme.onPrimaryContainer;
    } else {
      bg = brand.surfaceSoft;
      border = brand.cardBorder;
      fg = theme.colorScheme.onSurfaceVariant;
    }

    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
      decoration: BoxDecoration(
        color: bg,
        borderRadius: BorderRadius.circular(999),
        border: Border.all(color: border),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: <Widget>[
          Icon(
            completed
                ? Icons.check_circle_rounded
                : warning
                    ? Icons.pause_circle_outline_rounded
                    : active
                        ? Icons.radio_button_checked_rounded
                        : Icons.radio_button_unchecked_rounded,
            size: 15,
            color: fg,
          ),
          const SizedBox(width: 5),
          Flexible(
            child: Text(
              '$index. $label',
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: theme.textTheme.labelSmall?.copyWith(
                color: fg,
                fontWeight: (completed || active || warning)
                    ? FontWeight.w700
                    : FontWeight.w500,
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class DateSeparatorPill extends StatelessWidget {
  const DateSeparatorPill({
    super.key,
    required this.date,
    required this.isEnglish,
  });

  final DateTime date;
  final bool isEnglish;

  static String formatLabel(DateTime date, {required bool isEnglish, DateTime? now}) {
    final local = date.toLocal();
    final ref = (now ?? DateTime.now()).toLocal();
    final dayOnly = DateTime(local.year, local.month, local.day);
    final today = DateTime(ref.year, ref.month, ref.day);
    final diff = today.difference(dayOnly).inDays;
    if (diff == 0) {
      return isEnglish ? 'Today' : 'Hôm nay';
    }
    if (diff == 1) {
      return isEnglish ? 'Yesterday' : 'Hôm qua';
    }
    return DateFormat('dd/MM/yyyy').format(local);
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final brand = BrandPalette.of(context);
    return Center(
      child: Container(
        margin: const EdgeInsets.symmetric(vertical: 10),
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 4),
        decoration: BoxDecoration(
          color: brand.surfaceSoft,
          borderRadius: BorderRadius.circular(999),
          border: Border.all(color: brand.cardBorder),
        ),
        child: Text(
          formatLabel(date, isEnglish: isEnglish),
          style: theme.textTheme.labelSmall?.copyWith(
            color: theme.colorScheme.onSurfaceVariant,
            fontWeight: FontWeight.w600,
          ),
        ),
      ),
    );
  }
}

class FullscreenMemoryImageViewer extends StatelessWidget {
  const FullscreenMemoryImageViewer({
    super.key,
    required this.child,
    this.title,
  });

  final Widget child;
  final String? title;

  static Future<void> open(
    BuildContext context, {
    required Widget child,
    String? title,
  }) {
    return Navigator.of(context).push(
      MaterialPageRoute<void>(
        fullscreenDialog: true,
        builder: (_) => FullscreenMemoryImageViewer(
          title: title,
          child: child,
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: Colors.black,
      appBar: AppBar(
        backgroundColor: Colors.black,
        foregroundColor: Colors.white,
        systemOverlayStyle: SystemUiOverlayStyle.light,
        title: title != null
            ? Text(
                title!,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: const TextStyle(color: Colors.white),
              )
            : null,
      ),
      body: SafeArea(
        child: Center(
          child: InteractiveViewer(
            minScale: 1,
            maxScale: 4,
            child: child,
          ),
        ),
      ),
    );
  }
}

class GreenCityLogoMark extends StatelessWidget {
  const GreenCityLogoMark({
    super.key,
    this.size = 44,
    this.padding = 6,
    this.borderRadius = 14,
    this.elevated = true,
  });

  final double size;
  final double padding;
  final double borderRadius;
  final bool elevated;

  @override
  Widget build(BuildContext context) {
    final brand = BrandPalette.of(context);
    return Container(
      width: size,
      height: size,
      padding: EdgeInsets.all(padding),
      decoration: BoxDecoration(
        color: Colors.white,
        borderRadius: BorderRadius.circular(borderRadius),
        border: Border.all(color: brand.cardBorder),
        boxShadow: elevated
            ? <BoxShadow>[
                BoxShadow(
                  color: brand.subtleShadow,
                  blurRadius: 12,
                  offset: const Offset(0, 4),
                ),
              ]
            : null,
      ),
      child: Image.asset(
        BrandAssets.logo,
        fit: BoxFit.contain,
        semanticLabel: 'GreenCity',
      ),
    );
  }
}

class GreenMascotView extends StatefulWidget {
  const GreenMascotView({
    super.key,
    this.explicitState,
    this.thinking = false,
    this.listening = false,
    this.playWelcome = false,
    this.welcomeSignal = 0,
    this.celebrateSignal = 0,
    this.interactive = true,
    this.size = 76,
    this.showStatusChip = false,
    this.isEnglish = false,
    this.onTap,
  });

  final GreenMascotState? explicitState;
  final bool thinking;
  final bool listening;
  final bool playWelcome;
  final int welcomeSignal;
  final int celebrateSignal;
  final bool interactive;
  final double size;
  final bool showStatusChip;
  final bool isEnglish;
  final VoidCallback? onTap;

  @override
  State<GreenMascotView> createState() => _GreenMascotViewState();
}

class _GreenMascotViewState extends State<GreenMascotView> {
  GreenMascotState? _transient;
  Timer? _transientTimer;
  int _lastWelcome = 0;
  int _lastCelebrate = 0;

  @override
  void initState() {
    super.initState();
    _lastWelcome = widget.welcomeSignal;
    _lastCelebrate = widget.celebrateSignal;
    if (widget.playWelcome) {
      _triggerTransient(GreenMascotState.welcome);
    }
  }

  @override
  void didUpdateWidget(covariant GreenMascotView oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.thinking && !oldWidget.thinking) {
      if (_transient == GreenMascotState.welcome ||
          _transient == GreenMascotState.hover) {
        _clearTransient();
      }
    }
    if (widget.welcomeSignal != _lastWelcome) {
      _lastWelcome = widget.welcomeSignal;
      if (widget.welcomeSignal > 0) {
        _triggerTransient(GreenMascotState.welcome);
      }
    }
    if (widget.celebrateSignal != _lastCelebrate) {
      _lastCelebrate = widget.celebrateSignal;
      if (widget.celebrateSignal > 0) {
        _triggerTransient(GreenMascotState.success);
      }
    }
  }

  @override
  void dispose() {
    _transientTimer?.cancel();
    super.dispose();
  }

  void _clearTransient() {
    _transientTimer?.cancel();
    _transientTimer = null;
    if (_transient != null && mounted) {
      setState(() => _transient = null);
    } else {
      _transient = null;
    }
  }

  void _triggerTransient(GreenMascotState state) {
    _transientTimer?.cancel();
    _transient = state;
    final duration = GreenMascotAnimationSpec.of(state).duration;
    if (duration > Duration.zero && !_isFlutterTestRuntime()) {
      _transientTimer = Timer(duration, () {
        if (!mounted) {
          return;
        }
        setState(() {
          if (_transient == state) {
            _transient = null;
          }
        });
      });
    }
  }

  void _handleTap() {
    BrandHaptics.selection();
    widget.onTap?.call();
    if (!widget.interactive || widget.explicitState != null) {
      return;
    }
    final active = _activeState;
    if (active == GreenMascotState.idle || active == GreenMascotState.welcome) {
      setState(() {
        _triggerTransient(GreenMascotState.hover);
      });
    }
  }

  GreenMascotState get _activeState => GreenMascotAnimationSpec.resolve(
        explicit: widget.explicitState,
        thinking: widget.thinking,
        listening: widget.listening,
        transient: _transient,
      );

  @override
  Widget build(BuildContext context) {
    final state = _activeState;
    final spec = GreenMascotAnimationSpec.of(state);
    final reducedMotion = MediaQuery.disableAnimationsOf(context);
    final useAnimatedGif = !reducedMotion && !_isFlutterTestRuntime();
    final assetPath = useAnimatedGif ? spec.assetPath : BrandAssets.mascotStill;
    final label = widget.isEnglish ? spec.labelEn : spec.labelVi;
    final theme = Theme.of(context);
    final brand = BrandPalette.of(context);

    final image = ClipOval(
      child: Container(
        width: widget.size,
        height: widget.size,
        decoration: BoxDecoration(
          shape: BoxShape.circle,
          gradient: RadialGradient(
            colors: <Color>[
              brand.surfaceSoft,
              theme.colorScheme.primaryContainer.withValues(alpha: 0.55),
            ],
          ),
          border: Border.all(
            color: theme.colorScheme.primary.withValues(alpha: 0.28),
            width: 1.5,
          ),
        ),
        child: Image.asset(
          assetPath,
          key: ValueKey<String>('green_mascot_${state.name}'),
          width: widget.size,
          height: widget.size,
          fit: BoxFit.cover,
          gaplessPlayback: true,
          semanticLabel: 'GreenAssistant · $label',
        ),
      ),
    );

    final wrapped = widget.interactive || widget.onTap != null
        ? Semantics(
            button: true,
            label: 'GreenAssistant · $label',
            child: InkWell(
              customBorder: const CircleBorder(),
              onTap: _handleTap,
              child: image,
            ),
          )
        : image;

    if (!widget.showStatusChip) {
      return wrapped;
    }

    return Column(
      mainAxisSize: MainAxisSize.min,
      children: <Widget>[
        wrapped,
        const SizedBox(height: 6),
        Container(
          padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 3),
          decoration: BoxDecoration(
            color: theme.colorScheme.primaryContainer,
            borderRadius: BorderRadius.circular(999),
          ),
          child: Text(
            label,
            style: theme.textTheme.labelSmall?.copyWith(
              color: theme.colorScheme.onPrimaryContainer,
              fontWeight: FontWeight.w700,
            ),
          ),
        ),
      ],
    );
  }
}

class EditorialHeroBanner extends StatelessWidget {
  const EditorialHeroBanner({
    super.key,
    required this.imageAsset,
    required this.child,
    this.minHeight = 160,
    this.borderRadius = 22,
    this.padding = const EdgeInsets.all(18),
  });

  final String imageAsset;
  final Widget child;
  final double minHeight;
  final double borderRadius;
  final EdgeInsetsGeometry padding;

  @override
  Widget build(BuildContext context) {
    final brand = BrandPalette.of(context);
    return Container(
      constraints: BoxConstraints(minHeight: minHeight),
      decoration: BoxDecoration(
        borderRadius: BorderRadius.circular(borderRadius),
        image: DecorationImage(
          image: AssetImage(imageAsset),
          fit: BoxFit.cover,
        ),
        boxShadow: <BoxShadow>[
          BoxShadow(
            color: brand.subtleShadow,
            blurRadius: 18,
            offset: const Offset(0, 8),
          ),
        ],
      ),
      child: ClipRRect(
        borderRadius: BorderRadius.circular(borderRadius),
        child: DecoratedBox(
          decoration: BoxDecoration(
            gradient: LinearGradient(
              begin: Alignment.topCenter,
              end: Alignment.bottomCenter,
              colors: <Color>[
                const Color(0xFF04251B).withValues(alpha: 0.42),
                const Color(0xFF04251B).withValues(alpha: 0.86),
              ],
            ),
          ),
          child: Padding(
            padding: padding,
            child: child,
          ),
        ),
      ),
    );
  }
}

class FeatureIconBadge extends StatelessWidget {
  const FeatureIconBadge({
    super.key,
    required this.icon,
    required this.tint,
    this.size = 46,
    this.iconSize = 23,
    this.borderRadius = 14,
  });

  final IconData icon;
  final Color tint;
  final double size;
  final double iconSize;
  final double borderRadius;

  @override
  Widget build(BuildContext context) {
    final isDark = Theme.of(context).brightness == Brightness.dark;
    return Container(
      width: size,
      height: size,
      decoration: BoxDecoration(
        color: tint.withValues(alpha: isDark ? 0.22 : 0.12),
        borderRadius: BorderRadius.circular(borderRadius),
        border: Border.all(
          color: tint.withValues(alpha: isDark ? 0.36 : 0.22),
        ),
      ),
      child: ExcludeSemantics(
        child: Icon(
          icon,
          color: tint,
          size: iconSize,
        ),
      ),
    );
  }
}

class SectionHeaderRow extends StatelessWidget {
  const SectionHeaderRow({
    super.key,
    required this.icon,
    required this.title,
    this.tint,
    this.trailing,
  });

  final IconData icon;
  final String title;
  final Color? tint;
  final Widget? trailing;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final accent = tint ?? theme.colorScheme.primary;
    return Row(
      children: <Widget>[
        FeatureIconBadge(
          icon: icon,
          tint: accent,
          size: 36,
          iconSize: 19,
          borderRadius: 10,
        ),
        const SizedBox(width: 10),
        Expanded(
          child: Text(
            title,
            style: theme.textTheme.titleMedium?.copyWith(
              fontWeight: FontWeight.w700,
              letterSpacing: -0.2,
            ),
          ),
        ),
        ?trailing,
      ],
    );
  }
}

class IllustratedEmptyState extends StatelessWidget {
  const IllustratedEmptyState({
    super.key,
    required this.imageAsset,
    required this.message,
    this.subtitle,
    this.imageSize = 148,
    this.action,
  });

  final String imageAsset;
  final String message;
  final String? subtitle;
  final double imageSize;
  final Widget? action;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 24),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: <Widget>[
          ClipRRect(
            borderRadius: BorderRadius.circular(24),
            child: Image.asset(
              imageAsset,
              width: imageSize,
              height: imageSize,
              fit: BoxFit.cover,
              excludeFromSemantics: true,
            ),
          ),
          const SizedBox(height: 16),
          Text(
            message,
            textAlign: TextAlign.center,
            style: theme.textTheme.titleMedium?.copyWith(
              fontWeight: FontWeight.w700,
            ),
          ),
          if (subtitle != null && subtitle!.isNotEmpty) ...<Widget>[
            const SizedBox(height: 6),
            Text(
              subtitle!,
              textAlign: TextAlign.center,
              style: theme.textTheme.bodyMedium?.copyWith(
                color: theme.colorScheme.onSurfaceVariant,
              ),
            ),
          ],
          if (action != null) ...<Widget>[
            const SizedBox(height: 14),
            action!,
          ],
        ],
      ),
    );
  }
}
