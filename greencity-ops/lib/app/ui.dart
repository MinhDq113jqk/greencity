import 'dart:async';

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import 'session.dart';

const forest = Color(0xff083f38);
const pine = Color(0xff08745d);
const leaf = Color(0xffccf38d);
const ink = Color(0xff13292f);
const muted = Color(0xff4c656c);
const paper = Color(0xfff2f6f5);
const border = Color(0xffd7e3df);
const rust = Color(0xffb42318);
const amber = Color(0xffb45309);
const sky = Color(0xff0369a1);
const opsLogoAsset = 'assets/brand/greencity_logo.png';
const opsCityBackdrop = 'assets/brand/ops_city_hero.jpg';
const opsSignInBackdrop = 'assets/backgrounds/ops_signin_bg.jpg';
const opsTechnicianBackdrop = 'assets/backgrounds/technician_hero.jpg';
const opsSecurityBackdrop = 'assets/backgrounds/security_hero.jpg';
const opsMascotStill = 'assets/assistant/mascot_still.png';
const opsMascotThinking = 'assets/assistant/02_cho.gif';
const heading = TextStyle(
  fontFamily: 'Roboto',
  fontSize: 20,
  height: 1.24,
  fontWeight: FontWeight.w700,
  letterSpacing: -.4,
);
const small = TextStyle(fontSize: 13, height: 1.43);
const title = TextStyle(fontSize: 16, fontWeight: FontWeight.w700, height: 1.32);
const gutter = EdgeInsets.fromLTRB(16, 16, 16, 32);

enum LabelTone { normal, urgent, warning, info, neutral }

void tapHaptic({bool strong = false}) {
  try {
    if (strong) {
      unawaited(HapticFeedback.lightImpact());
    } else {
      unawaited(HapticFeedback.selectionClick());
    }
  } catch (_) {}
}

ThemeData opsTheme({bool dark = false}) {
  final shape = RoundedRectangleBorder(borderRadius: BorderRadius.circular(14));
  final scheme = dark
      ? ColorScheme.fromSeed(
          seedColor: pine,
          brightness: Brightness.dark,
        ).copyWith(
          primary: const Color(0xff7ee4c1),
          onPrimary: const Color(0xff052e28),
          primaryContainer: const Color(0xff13463c),
          onPrimaryContainer: const Color(0xffccf5e6),
          surface: const Color(0xff132625),
          surfaceContainerHighest: const Color(0xff1c3533),
          onSurface: const Color(0xffecf7f3),
          onSurfaceVariant: const Color(0xffb2ccc4),
          error: const Color(0xfffca5a5),
          errorContainer: const Color(0xff4a1919),
          onErrorContainer: const Color(0xfffee2e2),
          outlineVariant: const Color(0xff2d4b47),
        )
      : ColorScheme.fromSeed(seedColor: pine).copyWith(
          primary: pine,
          onPrimary: Colors.white,
          primaryContainer: const Color(0xffdaf2e7),
          onPrimaryContainer: forest,
          surface: Colors.white,
          surfaceContainerHighest: const Color(0xffe7f0ed),
          onSurface: ink,
          error: rust,
          errorContainer: const Color(0xfffef2f2),
          onErrorContainer: const Color(0xff991b1b),
          outline: muted,
          onSurfaceVariant: muted,
          outlineVariant: border,
        );
  final background = dark ? const Color(0xff0a1716) : paper;
  return ThemeData(
    useMaterial3: true,
    colorScheme: scheme,
    scaffoldBackgroundColor: background,
    appBarTheme: AppBarTheme(
      backgroundColor: background,
      foregroundColor: scheme.onSurface,
      scrolledUnderElevation: 0,
      surfaceTintColor: Colors.transparent,
      titleTextStyle: heading.copyWith(color: scheme.onSurface),
      centerTitle: false,
    ),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(
        backgroundColor: scheme.primary,
        foregroundColor: scheme.onPrimary,
        minimumSize: const Size(48, 52),
        padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 14),
        shape: shape,
        elevation: 0,
        textStyle: const TextStyle(
          fontFamily: 'Roboto',
          fontSize: 15,
          fontWeight: FontWeight.w700,
        ),
      ),
    ),
    outlinedButtonTheme: OutlinedButtonThemeData(
      style: OutlinedButton.styleFrom(
        foregroundColor: scheme.onSurface,
        minimumSize: const Size(48, 48),
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
        shape: shape,
        side: BorderSide(color: scheme.outlineVariant, width: 1.2),
        textStyle: const TextStyle(
          fontFamily: 'Roboto',
          fontSize: 15,
          fontWeight: FontWeight.w600,
        ),
      ),
    ),
    textButtonTheme: TextButtonThemeData(
      style: TextButton.styleFrom(
        minimumSize: const Size(48, 44),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
        textStyle: const TextStyle(
          fontFamily: 'Roboto',
          fontSize: 14,
          fontWeight: FontWeight.w700,
        ),
      ),
    ),
    chipTheme: ChipThemeData(
      backgroundColor: scheme.surface,
      selectedColor: dark ? scheme.primary : forest,
      side: BorderSide(color: scheme.outlineVariant),
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
      labelStyle: TextStyle(
        fontFamily: 'Roboto',
        fontSize: 13,
        fontWeight: FontWeight.w600,
        color: scheme.onSurface,
      ),
    ),
    bottomSheetTheme: BottomSheetThemeData(
      backgroundColor: scheme.surface,
      surfaceTintColor: Colors.transparent,
      showDragHandle: true,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(24)),
      ),
    ),
    dialogTheme: DialogThemeData(
      backgroundColor: scheme.surface,
      surfaceTintColor: Colors.transparent,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(22)),
    ),
    inputDecorationTheme: InputDecorationTheme(
      filled: true,
      fillColor: dark ? const Color(0xff182f2d) : Colors.white,
      contentPadding: const EdgeInsets.symmetric(horizontal: 16, vertical: 15),
      border: OutlineInputBorder(borderRadius: BorderRadius.circular(14)),
      enabledBorder: OutlineInputBorder(
        borderSide: BorderSide(color: scheme.outlineVariant),
        borderRadius: BorderRadius.circular(14),
      ),
      focusedBorder: OutlineInputBorder(
        borderSide: BorderSide(color: scheme.primary, width: 2),
        borderRadius: BorderRadius.circular(14),
      ),
    ),
    dividerColor: scheme.outlineVariant,
    dividerTheme: DividerThemeData(color: scheme.outlineVariant, thickness: 1),
    snackBarTheme: SnackBarThemeData(
      behavior: SnackBarBehavior.floating,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14)),
      backgroundColor: dark ? scheme.inverseSurface : ink,
    ),
  );
}

class OpsBrandMark extends StatelessWidget {
  const OpsBrandMark({super.key, this.size = 36});
  final double size;
  @override
  Widget build(BuildContext context) => Container(
    width: size,
    height: size,
    padding: EdgeInsets.all(size * 0.14),
    decoration: BoxDecoration(
      color: Colors.white,
      borderRadius: BorderRadius.circular(size * 0.28),
      border: Border.all(color: border.withValues(alpha: 0.7)),
      boxShadow: [
        BoxShadow(
          color: forest.withValues(alpha: 0.14),
          blurRadius: 8,
          offset: const Offset(0, 2),
        ),
      ],
    ),
    child: Image.asset(
      opsLogoAsset,
      fit: BoxFit.contain,
      excludeFromSemantics: true,
      filterQuality: FilterQuality.medium,
      errorBuilder: (_, _, _) => const CustomPaint(painter: _OpsMarkPainter()),
    ),
  );
}

class _OpsMarkPainter extends CustomPainter {
  const _OpsMarkPainter();
  @override
  void paint(Canvas canvas, Size size) {
    final s = size.width / 108;
    canvas.save();
    canvas.scale(s, s);
    final tower = Paint()..color = Colors.white;
    final accent = Paint()..color = leaf;
    final left = Path()
      ..moveTo(24, 78)
      ..lineTo(24, 34)
      ..lineTo(48, 22)
      ..lineTo(48, 78)
      ..close();
    canvas.drawPath(left, tower);
    final cut = Paint()..color = const Color(0xff0a4f43);
    final inner = Path()
      ..moveTo(32, 78)
      ..lineTo(32, 41)
      ..lineTo(40, 37)
      ..lineTo(40, 78)
      ..close();
    canvas.drawPath(inner, cut);
    final right = Path()
      ..moveTo(54, 24)
      ..lineTo(76, 35)
      ..lineTo(76, 49)
      ..lineTo(68, 49)
      ..lineTo(68, 40)
      ..lineTo(62, 37)
      ..lineTo(62, 57)
      ..lineTo(54, 57)
      ..close();
    canvas.drawPath(right, tower);
    final check = Path()
      ..moveTo(49, 66)
      ..lineTo(55, 60)
      ..lineTo(63, 68)
      ..lineTo(79, 51)
      ..lineTo(85, 57)
      ..lineTo(63, 80)
      ..close();
    canvas.drawPath(check, accent);
    canvas.restore();
  }

  @override
  bool shouldRepaint(_OpsMarkPainter oldDelegate) => false;
}

class District extends StatelessWidget {
  const District({
    super.key,
    required this.child,
    this.inset = const EdgeInsets.all(20),
    this.image = opsCityBackdrop,
  });
  final Widget child;
  final EdgeInsets inset;
  final String? image;
  @override
  Widget build(BuildContext context) {
    final dark = Theme.of(context).brightness == Brightness.dark;
    return DecoratedBox(
      decoration: BoxDecoration(
        borderRadius: BorderRadius.circular(22),
        boxShadow: dark
            ? null
            : [
                BoxShadow(
                  color: forest.withValues(alpha: 0.18),
                  blurRadius: 18,
                  offset: const Offset(0, 8),
                ),
              ],
      ),
      child: ClipRRect(
        borderRadius: BorderRadius.circular(22),
        child: DecoratedBox(
          decoration: BoxDecoration(
            gradient: const LinearGradient(
              begin: Alignment.topLeft,
              end: Alignment.bottomRight,
              colors: [Color(0xff0b5849), forest, Color(0xff062c27)],
            ),
            borderRadius: BorderRadius.circular(22),
            border: Border.all(color: Colors.white.withValues(alpha: 0.14)),
          ),
          child: Stack(
            children: [
              if (image != null)
                Positioned.fill(
                  child: Image.asset(
                    image!,
                    fit: BoxFit.cover,
                    alignment: Alignment.centerRight,
                    excludeFromSemantics: true,
                    filterQuality: FilterQuality.medium,
                    errorBuilder: (_, _, _) =>
                        const CustomPaint(painter: _Skyline()),
                  ),
                )
              else
                const Positioned.fill(child: CustomPaint(painter: _Skyline())),
              Positioned.fill(
                child: DecoratedBox(
                  decoration: BoxDecoration(
                    gradient: LinearGradient(
                      begin: Alignment.centerLeft,
                      end: Alignment.centerRight,
                      colors: [
                        forest.withValues(alpha: 0.90),
                        forest.withValues(alpha: 0.72),
                        const Color(0xff062c27).withValues(alpha: 0.34),
                      ],
                      stops: const [0.0, 0.56, 1.0],
                    ),
                  ),
                ),
              ),
              Padding(
                padding: inset,
                child: SizedBox(width: double.infinity, child: child),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _Skyline extends CustomPainter {
  const _Skyline();
  @override
  void paint(Canvas canvas, Size size) {
    canvas.save();
    final scale = (size.width / 350)
        .clamp(.7, 1.6)
        .clamp(0.0, size.height / 166);
    canvas.translate(size.width, size.height);
    canvas.scale(scale);
    final pen = Paint()
      ..strokeWidth = 1
      ..style = PaintingStyle.stroke
      ..color = const Color(0xff357966);
    canvas.drawCircle(
      const Offset(-34, -103),
      72,
      pen..color = const Color(0xff24594e),
    );
    canvas.drawCircle(const Offset(-34, -103), 90, pen);
    for (final (x, w, h) in [
      (-163, 36, 50),
      (-135, 49, 84),
      (-88, 49, 144),
      (-54, 35, 99),
      (-23, 40, 61),
    ]) {
      final left = x.toDouble(), top = -h.toDouble(), right = left + w;
      final wall = Path()
        ..moveTo(left, 4)
        ..lineTo(left, top + 8)
        ..lineTo(left + w * .62, top)
        ..lineTo(right, top + 7)
        ..lineTo(right, 4);
      canvas.drawPath(wall, Paint()..color = const Color(0xff0d5147));
      pen.color = const Color(0xff407e6e);
      canvas.drawPath(wall, pen);
      final corner = left + w * .62;
      canvas.drawLine(Offset(corner, top), Offset(corner, 0), pen);
      for (double y = top + 16; y < 0; y += 10) {
        canvas.drawLine(Offset(left + 4, y), Offset(corner - 3, y - 5), pen);
        if (y.round() % 3 == 0) {
          canvas.drawLine(
            Offset(corner + 4, y - 5),
            Offset(right - 4, y - 2),
            Paint()
              ..color = const Color(0xffaad382)
              ..strokeWidth = 2,
          );
        }
      }
    }
    for (final i in [0, 1, 2]) {
      canvas.drawPath(
        Path()
          ..moveTo(-230, 4)
          ..quadraticBezierTo(-116, -61 + i * 15, -65, -27 + i * 10)
          ..lineTo(0, 0)
          ..close(),
        Paint()
          ..color = [
            const Color(0xff237457),
            const Color(0xff195e49),
            forest,
          ][i],
      );
    }
    canvas.restore();
  }

  @override
  bool shouldRepaint(_Skyline oldDelegate) => false;
}

class Panel extends StatelessWidget {
  const Panel({
    super.key,
    required this.child,
    this.onTap,
    this.padding = const EdgeInsets.all(16),
    this.accent,
  });
  final Widget child;
  final VoidCallback? onTap;
  final EdgeInsets padding;
  final Color? accent;
  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    final dark = theme.brightness == Brightness.dark;
    final content = accent == null
        ? Padding(padding: padding, child: child)
        : Stack(
            children: [
              Padding(
                padding: padding.copyWith(left: padding.left + 4),
                child: SizedBox(width: double.infinity, child: child),
              ),
              Positioned(
                left: 0,
                top: 0,
                bottom: 0,
                width: 4,
                child: ColoredBox(color: accent!),
              ),
            ],
          );
    return Padding(
      padding: const EdgeInsets.only(bottom: 12),
      child: DecoratedBox(
        decoration: BoxDecoration(
          borderRadius: BorderRadius.circular(18),
          boxShadow: dark
              ? null
              : [
                  BoxShadow(
                    color: ink.withValues(alpha: 0.04),
                    blurRadius: 10,
                    offset: const Offset(0, 3),
                  ),
                ],
        ),
        child: Material(
          color: scheme.surface,
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(18),
            side: BorderSide(color: scheme.outlineVariant),
          ),
          clipBehavior: Clip.antiAlias,
          child: InkWell(
            onTap: onTap == null
                ? null
                : () {
                    tapHaptic();
                    onTap!();
                  },
            child: content,
          ),
        ),
      ),
    );
  }
}

class Label extends StatelessWidget {
  const Label(
    this.label, {
    super.key,
    this.urgent = false,
    this.tone,
    this.icon,
  });
  final String label;
  final bool urgent;
  final LabelTone? tone;
  final IconData? icon;
  @override
  Widget build(BuildContext context) {
    final dark = Theme.of(context).brightness == Brightness.dark;
    final resolved = tone ?? (urgent ? LabelTone.urgent : LabelTone.normal);
    final (bg, fg) = switch (resolved) {
      LabelTone.urgent =>
        dark
            ? (const Color(0xff4b1c1a), const Color(0xfffecaca))
            : (const Color(0xfffeece8), rust),
      LabelTone.warning =>
        dark
            ? (const Color(0xff422d10), const Color(0xfffde68a))
            : (const Color(0xfffef3c7), amber),
      LabelTone.info =>
        dark
            ? (const Color(0xff103347), const Color(0xffbae6fd))
            : (const Color(0xffe0f2fe), sky),
      LabelTone.neutral =>
        dark
            ? (const Color(0xff1f3634), const Color(0xffcde0da))
            : (const Color(0xffeaf1ef), muted),
      LabelTone.normal =>
        dark
            ? (const Color(0xff123c33), const Color(0xffa7f3d0))
            : (const Color(0xffe4f5ed), forest),
    };
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
      decoration: BoxDecoration(
        color: bg,
        borderRadius: BorderRadius.circular(999),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          if (icon != null) ...[
            ExcludeSemantics(child: Icon(icon, size: 14, color: fg)),
            const SizedBox(width: 5),
          ],
          Flexible(
            child: Text(
              label,
              style: TextStyle(
                color: fg,
                fontWeight: FontWeight.w700,
                fontSize: 12,
                height: 1.2,
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class OpsChip extends StatelessWidget {
  const OpsChip({
    super.key,
    required this.label,
    required this.selected,
    required this.onSelected,
  });
  final String label;
  final bool selected;
  final ValueChanged<bool>? onSelected;
  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    final dark = theme.brightness == Brightness.dark;
    final selectedBg = dark ? scheme.primary : forest;
    final selectedFg = dark ? scheme.onPrimary : Colors.white;
    return ChoiceChip(
      showCheckmark: false,
      selectedColor: selectedBg,
      backgroundColor: scheme.surface,
      side: BorderSide(color: selected ? selectedBg : scheme.outlineVariant),
      labelStyle: TextStyle(
        color: selected ? selectedFg : scheme.onSurface,
        fontWeight: selected ? FontWeight.w700 : FontWeight.w600,
        fontSize: 13,
      ),
      label: Text(label),
      selected: selected,
      onSelected: onSelected == null
          ? null
          : (value) {
              tapHaptic();
              onSelected!(value);
            },
    );
  }
}

class MetaRow extends StatelessWidget {
  const MetaRow(
    this.icon,
    this.text, {
    super.key,
    this.color,
    this.style,
    this.top = 6,
  });
  final IconData icon;
  final String text;
  final Color? color;
  final TextStyle? style;
  final double top;
  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final resolved = color ?? scheme.onSurfaceVariant;
    return Padding(
      padding: EdgeInsets.only(top: top),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Padding(
            padding: const EdgeInsets.only(top: 2),
            child: ExcludeSemantics(
              child: Icon(icon, size: 16, color: resolved),
            ),
          ),
          const SizedBox(width: 7),
          Expanded(
            child: Text(
              text,
              style: (style ?? small).copyWith(color: color ?? scheme.onSurfaceVariant),
            ),
          ),
        ],
      ),
    );
  }
}

class IconBadge extends StatelessWidget {
  const IconBadge(this.icon, {super.key, this.color, this.size = 40});
  final IconData icon;
  final Color? color;
  final double size;
  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final tint = color ?? scheme.primary;
    return ExcludeSemantics(
      child: Container(
        width: size,
        height: size,
        decoration: BoxDecoration(
          color: tint.withValues(alpha: 0.12),
          borderRadius: BorderRadius.circular(12),
        ),
        child: Icon(icon, color: tint, size: size * 0.54),
      ),
    );
  }
}

class StickyActionBar extends StatelessWidget {
  const StickyActionBar({super.key, required this.child});
  final Widget child;
  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    final dark = theme.brightness == Brightness.dark;
    return Container(
      width: double.infinity,
      decoration: BoxDecoration(
        color: scheme.surface,
        border: Border(top: BorderSide(color: scheme.outlineVariant)),
        boxShadow: dark
            ? null
            : [
                BoxShadow(
                  color: ink.withValues(alpha: 0.06),
                  blurRadius: 12,
                  offset: const Offset(0, -3),
                ),
              ],
      ),
      child: SafeArea(
        top: false,
        child: Padding(
          padding: const EdgeInsets.fromLTRB(16, 12, 16, 14),
          child: child,
        ),
      ),
    );
  }
}

String priorityText(dynamic code) =>
    const {
      'LOW': 'Thấp',
      'MEDIUM': 'Trung bình',
      'HIGH': 'Cao',
      'URGENT': 'Khẩn cấp',
    }[code] ??
    'Chưa phân loại';

String statusText(dynamic code) =>
    const {
      'WAITING_ACK': 'Chờ nhận',
      'ASSIGNED': 'Đã giao',
      'PLANNED': 'Sắp tới',
      'ON_HOLD': 'Tạm dừng',
      'IN_PROGRESS': 'Đang thực hiện',
      'WAITING_ACCEPTANCE': 'Chờ nghiệm thu',
      'ACCEPTED': 'Đã nghiệm thu',
      'COMPLETED': 'Hoàn thành',
      'CLOSED': 'Đã đóng',
      'APPROVED': 'Đã duyệt',
      'PENDING': 'Chờ xử lý',
      'NEW': 'Mới ghi nhận',
      'TRIAGED': 'Đã phân loại',
      'WAITING_INFO': 'Chờ bổ sung thông tin',
      'RESOLVED': 'Đã xử lý',
      'ACTIVE': 'Đang hoạt động',
      'CANCELLED': 'Đã hủy',
      'REJECTED': 'Bị từ chối',
      'LOCKED': 'Đã khóa',
      'REVOKED': 'Đã thu hồi',
      'LOST': 'Báo mất',
      'EXPIRED': 'Hết hạn',
      'ENTERED': 'Đã vào',
      'EXITED': 'Đã ra',
      'PAID': 'Đã ghi nhận thu phí',
      'RECONCILED': 'Đã đối chiếu',
      'PAUSED': 'Tạm dừng',
      'WAITING': 'Chờ chỗ',
      'OFFERED': 'Đã mời nhận chỗ',
      'SCHEDULED': 'Chờ tuần tra',
      'MISSED': 'Bỏ lỡ',
      'DRAFT': 'Bản nháp',
      'SUBMITTED': 'Đã gửi xác minh',
      'DECIDED': 'Đã quyết định',
      'APPEALED': 'Đã khiếu nại',
      'EXPLAINED': 'Đã giải trình',
      'LOW': 'Thấp',
      'MEDIUM': 'Trung bình',
      'HIGH': 'Cao',
      'CRITICAL': 'Khẩn cấp',
      'CHECK_IN': 'Đã có mặt',
      'NOTE': 'Ghi chú',
    }[code] ??
    'Cần đối chiếu';

Widget section(String text, {int? count}) => Padding(
  padding: const EdgeInsets.only(top: 16, bottom: 10),
  child: Row(
    children: [
      Expanded(child: Text(text, style: heading)),
      if (count != null)
        Builder(
          builder: (context) {
            final scheme = Theme.of(context).colorScheme;
            return Container(
              padding: const EdgeInsets.symmetric(horizontal: 9, vertical: 3),
              decoration: BoxDecoration(
                color: scheme.surfaceContainerHighest,
                borderRadius: BorderRadius.circular(999),
              ),
              child: Text(
                '$count',
                style: small.copyWith(
                  fontWeight: FontWeight.w700,
                  color: scheme.onSurfaceVariant,
                ),
              ),
            );
          },
        ),
    ],
  ),
);

Widget empty(String text, {IconData icon = Icons.check_circle_outline}) =>
    Padding(
      padding: const EdgeInsets.symmetric(vertical: 28, horizontal: 16),
      child: Builder(
        builder: (context) {
          final scheme = Theme.of(context).colorScheme;
          return Column(
            children: [
              Container(
                width: 56,
                height: 56,
                decoration: BoxDecoration(
                  color: scheme.primary.withValues(alpha: 0.1),
                  shape: BoxShape.circle,
                ),
                child: Icon(icon, size: 28, color: scheme.primary),
              ),
              const SizedBox(height: 12),
              Text(
                text,
                textAlign: TextAlign.center,
                style: TextStyle(
                  fontSize: 15,
                  height: 1.45,
                  color: scheme.onSurfaceVariant,
                ),
              ),
            ],
          );
        },
      ),
    );

void tell(BuildContext context, String value) {
  if (context.mounted) {
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(SnackBar(content: Text(value)));
  }
}

Future<T?> open<T>(BuildContext context, Widget screen) =>
    Navigator.of(context).push<T>(MaterialPageRoute(builder: (_) => screen));

class LoadPane<T> extends StatefulWidget {
  const LoadPane({
    super.key,
    required this.load,
    required this.builder,
    this.updates,
  });
  final Future<T> Function() load;
  final Widget Function(T, Future<void> Function()) builder;
  final Stream<Object?>? updates;
  @override
  State<LoadPane<T>> createState() => _LoadPaneState<T>();
}

class _LoadPaneState<T> extends State<LoadPane<T>> {
  T? data;
  Object? error;
  bool loading = true;
  StreamSubscription<Object?>? subscription;
  Timer? refreshTimer;
  int generation = 0;
  @override
  void initState() {
    super.initState();
    subscription = widget.updates?.listen((_) {
      refreshTimer?.cancel();
      refreshTimer = Timer(const Duration(milliseconds: 450), () {
        if (mounted) reload();
      });
    });
    reload();
  }

  Future<void> reload() async {
    final current = ++generation;
    setState(() {
      loading = true;
      error = null;
    });
    try {
      final value = await widget.load();
      if (mounted && current == generation) {
        setState(() {
          data = value;
          loading = false;
        });
      }
    } catch (e) {
      if (mounted && current == generation) {
        setState(() {
          data = null;
          error = e;
          loading = false;
        });
      }
    }
  }

  @override
  void dispose() {
    refreshTimer?.cancel();
    subscription?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    if (error != null) {
      return Center(
        child: SingleChildScrollView(
          padding: gutter,
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              empty(failure(error!), icon: Icons.cloud_off_outlined),
              OutlinedButton.icon(
                onPressed: reload,
                icon: const Icon(Icons.refresh),
                label: const Text('Tải lại'),
              ),
            ],
          ),
        ),
      );
    }
    if (data == null) return const Center(child: CircularProgressIndicator());
    return Column(
      children: [
        if (loading) const LinearProgressIndicator(minHeight: 2),
        Expanded(
          child: RefreshIndicator(
            onRefresh: reload,
            child: widget.builder(data as T, reload),
          ),
        ),
      ],
    );
  }
}

class Act extends StatefulWidget {
  const Act(
    this.label,
    this.run, {
    super.key,
    this.icon,
    this.secondary = false,
  });
  final String label;
  final Future<void> Function()? run;
  final IconData? icon;
  final bool secondary;
  @override
  State<Act> createState() => _ActState();
}

class _ActState extends State<Act> {
  bool busy = false;
  Future<void> invoke() async {
    if (busy || widget.run == null) return;
    tapHaptic(strong: !widget.secondary);
    setState(() => busy = true);
    try {
      await widget.run!();
    } catch (e) {
      if (mounted) tell(context, failure(e));
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final callback = busy || widget.run == null ? null : invoke;
    final child = Wrap(
      spacing: 8,
      alignment: WrapAlignment.center,
      crossAxisAlignment: WrapCrossAlignment.center,
      children: [
        if (busy && ModalRoute.isCurrentOf(context) != false)
          const SizedBox.square(
            dimension: 18,
            child: CircularProgressIndicator(strokeWidth: 2),
          )
        else if (widget.icon != null)
          ExcludeSemantics(child: Icon(widget.icon, size: 19)),
        Text(widget.label, textAlign: TextAlign.center),
      ],
    );
    return widget.secondary
        ? OutlinedButton(onPressed: callback, child: child)
        : FilledButton(onPressed: callback, child: child);
  }
}

Future<String?> askText(
  BuildContext context,
  String label,
  String action, {
  String initial = '',
  int min = 3,
  int max = 500,
}) async {
  var value = initial;
  return showDialog<String>(
    context: context,
    builder: (ctx) => StatefulBuilder(
      builder: (ctx, update) => AlertDialog(
        scrollable: true,
        title: Text(label),
        content: TextFormField(
          autofocus: true,
          initialValue: initial,
          minLines: 1,
          maxLines: 4,
          maxLength: max,
          onChanged: (text) => update(() => value = text),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx),
            child: const Text('Quay lại'),
          ),
          FilledButton(
            onPressed: value.trim().length < min
                ? null
                : () => Navigator.pop(ctx, value.trim()),
            child: Text(action),
          ),
        ],
      ),
    ),
  );
}

Future<bool> confirm(
  BuildContext context,
  String question,
  String action, {
  String? notice,
}) async =>
    await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        scrollable: true,
        title: Text(question),
        content: notice == null || notice.isEmpty ? null : Text(notice),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx, false),
            child: const Text('Quay lại'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(ctx, true),
            child: Text(action),
          ),
        ],
      ),
    ) ??
    false;

Widget scroll(List<Widget> children) => ListView(
  padding: gutter,
  physics: const AlwaysScrollableScrollPhysics(),
  children: children,
);
