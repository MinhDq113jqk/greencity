import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

class BrandPalette extends ThemeExtension<BrandPalette> {
  const BrandPalette({
    required this.emerald,
    required this.canopy,
    required this.riverBlue,
    required this.sunGold,
    required this.coralAlert,
    required this.violetAccent,
    required this.heroStart,
    required this.heroEnd,
    required this.surfaceElevated,
    required this.surfaceSoft,
    required this.cardBorder,
    required this.subtleShadow,
  });

  final Color emerald;
  final Color canopy;
  final Color riverBlue;
  final Color sunGold;
  final Color coralAlert;
  final Color violetAccent;
  final Color heroStart;
  final Color heroEnd;
  final Color surfaceElevated;
  final Color surfaceSoft;
  final Color cardBorder;
  final Color subtleShadow;

  static const BrandPalette lightPalette = BrandPalette(
    emerald: Color(0xFF0B6B4D),
    canopy: Color(0xFF12B76A),
    riverBlue: Color(0xFF0077C2),
    sunGold: Color(0xFFD97706),
    coralAlert: Color(0xFFDC2626),
    violetAccent: Color(0xFF6D28D9),
    heroStart: Color(0xFF084C37),
    heroEnd: Color(0xFF0E7C5B),
    surfaceElevated: Color(0xFFFFFFFF),
    surfaceSoft: Color(0xFFEAF4EF),
    cardBorder: Color(0xFFD5E4DC),
    subtleShadow: Color(0x14083C2B),
  );

  static const BrandPalette darkPalette = BrandPalette(
    emerald: Color(0xFF4DD0A2),
    canopy: Color(0xFF34D399),
    riverBlue: Color(0xFF38BDF8),
    sunGold: Color(0xFFFBBF24),
    coralAlert: Color(0xFFF87171),
    violetAccent: Color(0xFFA78BFA),
    heroStart: Color(0xFF0D2E23),
    heroEnd: Color(0xFF134E3A),
    surfaceElevated: Color(0xFF15221D),
    surfaceSoft: Color(0xFF1B2E26),
    cardBorder: Color(0xFF284036),
    subtleShadow: Color(0x40000000),
  );

  static BrandPalette of(BuildContext context) {
    return Theme.of(context).extension<BrandPalette>() ?? lightPalette;
  }

  @override
  BrandPalette copyWith({
    Color? emerald,
    Color? canopy,
    Color? riverBlue,
    Color? sunGold,
    Color? coralAlert,
    Color? violetAccent,
    Color? heroStart,
    Color? heroEnd,
    Color? surfaceElevated,
    Color? surfaceSoft,
    Color? cardBorder,
    Color? subtleShadow,
  }) {
    return BrandPalette(
      emerald: emerald ?? this.emerald,
      canopy: canopy ?? this.canopy,
      riverBlue: riverBlue ?? this.riverBlue,
      sunGold: sunGold ?? this.sunGold,
      coralAlert: coralAlert ?? this.coralAlert,
      violetAccent: violetAccent ?? this.violetAccent,
      heroStart: heroStart ?? this.heroStart,
      heroEnd: heroEnd ?? this.heroEnd,
      surfaceElevated: surfaceElevated ?? this.surfaceElevated,
      surfaceSoft: surfaceSoft ?? this.surfaceSoft,
      cardBorder: cardBorder ?? this.cardBorder,
      subtleShadow: subtleShadow ?? this.subtleShadow,
    );
  }

  @override
  BrandPalette lerp(covariant ThemeExtension<BrandPalette>? other, double t) {
    if (other is! BrandPalette) {
      return this;
    }
    return BrandPalette(
      emerald: Color.lerp(emerald, other.emerald, t) ?? emerald,
      canopy: Color.lerp(canopy, other.canopy, t) ?? canopy,
      riverBlue: Color.lerp(riverBlue, other.riverBlue, t) ?? riverBlue,
      sunGold: Color.lerp(sunGold, other.sunGold, t) ?? sunGold,
      coralAlert: Color.lerp(coralAlert, other.coralAlert, t) ?? coralAlert,
      violetAccent: Color.lerp(violetAccent, other.violetAccent, t) ?? violetAccent,
      heroStart: Color.lerp(heroStart, other.heroStart, t) ?? heroStart,
      heroEnd: Color.lerp(heroEnd, other.heroEnd, t) ?? heroEnd,
      surfaceElevated: Color.lerp(surfaceElevated, other.surfaceElevated, t) ?? surfaceElevated,
      surfaceSoft: Color.lerp(surfaceSoft, other.surfaceSoft, t) ?? surfaceSoft,
      cardBorder: Color.lerp(cardBorder, other.cardBorder, t) ?? cardBorder,
      subtleShadow: Color.lerp(subtleShadow, other.subtleShadow, t) ?? subtleShadow,
    );
  }
}

class AppTheme {
  static const Color primaryEmerald = Color(0xFF0B6B4D);
  static const Color primaryEmeraldDark = Color(0xFF4DD0A2);
  static const Color lightBackground = Color(0xFFF2F7F4);
  static const Color darkBackground = Color(0xFF0B1310);

  static ThemeData light() {
    final baseScheme = ColorScheme.fromSeed(
      seedColor: primaryEmerald,
      brightness: Brightness.light,
      surface: Colors.white,
    );
    final colorScheme = baseScheme.copyWith(
      primary: primaryEmerald,
      onPrimary: Colors.white,
      primaryContainer: const Color(0xFFD5F0E3),
      onPrimaryContainer: const Color(0xFF053827),
      secondary: const Color(0xFF0077C2),
      onSecondary: Colors.white,
      secondaryContainer: const Color(0xFFD9EEFC),
      onSecondaryContainer: const Color(0xFF033558),
      tertiary: const Color(0xFFB45309),
      onTertiary: Colors.white,
      tertiaryContainer: const Color(0xFFFEF3C7),
      onTertiaryContainer: const Color(0xFF5C2804),
      surface: Colors.white,
      surfaceContainerHighest: const Color(0xFFE7F0EB),
      onSurface: const Color(0xFF10221B),
      onSurfaceVariant: const Color(0xFF3E554B),
      outline: const Color(0xFF8AA398),
      outlineVariant: const Color(0xFFD5E4DC),
    );
    return _buildTheme(
      colorScheme: colorScheme,
      scaffoldBackgroundColor: lightBackground,
      brand: BrandPalette.lightPalette,
      appBarSurface: Colors.white,
      inputFill: const Color(0xFFF9FCFA),
    );
  }

  static ThemeData dark() {
    final baseScheme = ColorScheme.fromSeed(
      seedColor: primaryEmeraldDark,
      brightness: Brightness.dark,
      surface: const Color(0xFF13201B),
    );
    final colorScheme = baseScheme.copyWith(
      primary: primaryEmeraldDark,
      onPrimary: const Color(0xFF042A1E),
      primaryContainer: const Color(0xFF0E4735),
      onPrimaryContainer: const Color(0xFFC5F4E1),
      secondary: const Color(0xFF56CCF2),
      onSecondary: const Color(0xFF04263A),
      secondaryContainer: const Color(0xFF0B3B58),
      onSecondaryContainer: const Color(0xFFD4EEFC),
      tertiary: const Color(0xFFFBBF24),
      onTertiary: const Color(0xFF3A2003),
      tertiaryContainer: const Color(0xFF4D2E05),
      onTertiaryContainer: const Color(0xFFFEF3C7),
      surface: const Color(0xFF13201B),
      surfaceContainerHighest: const Color(0xFF1C2E27),
      onSurface: const Color(0xFFEAF4EF),
      onSurfaceVariant: const Color(0xFFB1C7BC),
      outline: const Color(0xFF4F6B5F),
      outlineVariant: const Color(0xFF284036),
    );
    return _buildTheme(
      colorScheme: colorScheme,
      scaffoldBackgroundColor: darkBackground,
      brand: BrandPalette.darkPalette,
      appBarSurface: const Color(0xFF111C17),
      inputFill: const Color(0xFF182721),
    );
  }

  static SystemUiOverlayStyle overlayStyleFor(Brightness brightness) {
    final isDark = brightness == Brightness.dark;
    return SystemUiOverlayStyle(
      statusBarColor: Colors.transparent,
      statusBarIconBrightness: isDark ? Brightness.light : Brightness.dark,
      statusBarBrightness: isDark ? Brightness.dark : Brightness.light,
      systemNavigationBarColor: isDark ? const Color(0xFF15221D) : Colors.white,
      systemNavigationBarIconBrightness:
          isDark ? Brightness.light : Brightness.dark,
      systemNavigationBarDividerColor:
          isDark ? const Color(0xFF284036) : const Color(0xFFD5E4DC),
    );
  }

  static ThemeData _buildTheme({
    required ColorScheme colorScheme,
    required Color scaffoldBackgroundColor,
    required BrandPalette brand,
    required Color appBarSurface,
    required Color inputFill,
  }) {
    final isDark = colorScheme.brightness == Brightness.dark;
    return ThemeData(
      useMaterial3: true,
      fontFamily: 'Roboto',
      colorScheme: colorScheme,
      scaffoldBackgroundColor: scaffoldBackgroundColor,
      extensions: <ThemeExtension<dynamic>>[brand],
      appBarTheme: AppBarTheme(
        backgroundColor: appBarSurface,
        foregroundColor: colorScheme.onSurface,
        surfaceTintColor: Colors.transparent,
        systemOverlayStyle: overlayStyleFor(colorScheme.brightness),
        elevation: 0,
        scrolledUnderElevation: 1.5,
        shadowColor: brand.subtleShadow,
        centerTitle: false,
        titleTextStyle: TextStyle(
          fontFamily: 'Roboto',
          color: colorScheme.onSurface,
          fontSize: 18,
          fontWeight: FontWeight.w700,
          letterSpacing: -0.2,
        ),
      ),
      cardTheme: CardThemeData(
        color: brand.surfaceElevated,
        surfaceTintColor: Colors.transparent,
        elevation: isDark ? 0 : 1.5,
        shadowColor: brand.subtleShadow,
        margin: EdgeInsets.zero,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(18),
          side: BorderSide(color: brand.cardBorder),
        ),
      ),
      navigationBarTheme: NavigationBarThemeData(
        backgroundColor: brand.surfaceElevated,
        surfaceTintColor: Colors.transparent,
        elevation: isDark ? 0 : 4,
        shadowColor: brand.subtleShadow,
        height: 70,
        indicatorColor: colorScheme.primaryContainer,
        labelBehavior: NavigationDestinationLabelBehavior.alwaysShow,
        iconTheme: WidgetStateProperty.resolveWith<IconThemeData>((states) {
          if (states.contains(WidgetState.selected)) {
            return IconThemeData(color: colorScheme.onPrimaryContainer, size: 24);
          }
          return IconThemeData(color: colorScheme.onSurfaceVariant, size: 23);
        }),
        labelTextStyle: WidgetStateProperty.resolveWith<TextStyle>((states) {
          if (states.contains(WidgetState.selected)) {
            return TextStyle(
              color: colorScheme.primary,
              fontWeight: FontWeight.w700,
              fontSize: 12,
            );
          }
          return TextStyle(
            color: colorScheme.onSurfaceVariant,
            fontWeight: FontWeight.w500,
            fontSize: 12,
          );
        }),
      ),
      tabBarTheme: TabBarThemeData(
        labelColor: colorScheme.primary,
        unselectedLabelColor: colorScheme.onSurfaceVariant,
        indicatorColor: colorScheme.primary,
        indicatorSize: TabBarIndicatorSize.label,
        dividerColor: brand.cardBorder,
        labelStyle: const TextStyle(fontWeight: FontWeight.w700, fontSize: 14),
        unselectedLabelStyle: const TextStyle(fontWeight: FontWeight.w500, fontSize: 14),
      ),
      chipTheme: ChipThemeData(
        backgroundColor: brand.surfaceSoft,
        selectedColor: colorScheme.primaryContainer,
        side: BorderSide(color: brand.cardBorder),
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(12),
        ),
        labelStyle: TextStyle(
          fontFamily: 'Roboto',
          color: colorScheme.onSurface,
          fontWeight: FontWeight.w600,
          fontSize: 13,
        ),
      ),
      inputDecorationTheme: InputDecorationTheme(
        filled: true,
        fillColor: inputFill,
        border: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: BorderSide(color: brand.cardBorder),
        ),
        enabledBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: BorderSide(color: brand.cardBorder),
        ),
        focusedBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: BorderSide(color: colorScheme.primary, width: 1.8),
        ),
        errorBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: BorderSide(color: colorScheme.error, width: 1.4),
        ),
        contentPadding: const EdgeInsets.symmetric(horizontal: 16, vertical: 15),
      ),
      filledButtonTheme: FilledButtonThemeData(
        style: FilledButton.styleFrom(
          minimumSize: const Size(48, 50),
          padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 12),
          textStyle: const TextStyle(
            fontFamily: 'Roboto',
            fontWeight: FontWeight.w700,
            fontSize: 15,
          ),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(14),
          ),
        ),
      ),
      outlinedButtonTheme: OutlinedButtonThemeData(
        style: OutlinedButton.styleFrom(
          minimumSize: const Size(48, 48),
          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
          side: BorderSide(color: brand.cardBorder, width: 1.2),
          textStyle: const TextStyle(
            fontFamily: 'Roboto',
            fontWeight: FontWeight.w600,
            fontSize: 14,
          ),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(14),
          ),
        ),
      ),
      textButtonTheme: TextButtonThemeData(
        style: TextButton.styleFrom(
          minimumSize: const Size(48, 48),
          textStyle: const TextStyle(
            fontFamily: 'Roboto',
            fontWeight: FontWeight.w600,
          ),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(12),
          ),
        ),
      ),
      dividerTheme: DividerThemeData(
        color: brand.cardBorder,
        thickness: 1,
      ),
      snackBarTheme: SnackBarThemeData(
        behavior: SnackBarBehavior.floating,
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14)),
      ),
      dialogTheme: DialogThemeData(
        backgroundColor: brand.surfaceElevated,
        surfaceTintColor: Colors.transparent,
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(22)),
      ),
      bottomSheetTheme: BottomSheetThemeData(
        backgroundColor: brand.surfaceElevated,
        surfaceTintColor: Colors.transparent,
        shape: const RoundedRectangleBorder(
          borderRadius: BorderRadius.vertical(top: Radius.circular(24)),
        ),
      ),
      floatingActionButtonTheme: FloatingActionButtonThemeData(
        backgroundColor: colorScheme.primary,
        foregroundColor: colorScheme.onPrimary,
        elevation: 2,
        focusElevation: 3,
        hoverElevation: 3,
        highlightElevation: 4,
        extendedTextStyle: const TextStyle(
          fontFamily: 'Roboto',
          fontWeight: FontWeight.w700,
          fontSize: 14,
        ),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16)),
      ),
    );
  }
}
