import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:greencity_mobile/app/theme/app_theme.dart';
import 'package:greencity_mobile/core/theme/brand_assets.dart';
import 'package:greencity_mobile/core/widgets/brand_widgets.dart';
import 'package:material_ui/material_ui.dart';

void main() {
  test('all 17 brand, illustration, empty-state, and mascot GIF assets exist on disk', () {
    const paths = <String>[
      BrandAssets.logo,
      BrandAssets.loginHero,
      BrandAssets.supportMessenger,
      BrandAssets.communityHero,
      BrandAssets.servicesBanner,
      BrandAssets.financeBanner,
      BrandAssets.emptyInbox,
      BrandAssets.emptyRequests,
      BrandAssets.emptyFinance,
      BrandAssets.emptyBookings,
      BrandAssets.mascotStill,
      BrandAssets.mascotWelcomeGif,
      BrandAssets.mascotIdleGif,
      BrandAssets.mascotHoverGif,
      BrandAssets.mascotListenGif,
      BrandAssets.mascotTalkGif,
      BrandAssets.mascotSuccessGif,
    ];
    for (final asset in paths) {
      expect(File(asset).existsSync(), isTrue, reason: 'Missing asset: $asset');
      expect(File(asset).lengthSync(), greaterThan(0), reason: 'Empty asset: $asset');
    }
    expect(paths.length, 17);
    expect(GreenMascotAnimationSpec.specs.length, 6);
  });

  test('Android Adaptive Launcher Icon and API 31+ splash resources exist', () {
    const androidFiles = <String>[
      'android/app/src/main/res/mipmap-anydpi-v26/ic_launcher.xml',
      'android/app/src/main/res/drawable/ic_launcher_background.xml',
      'android/app/src/main/res/drawable-xxxhdpi/ic_launcher_foreground.png',
      'android/app/src/main/res/values-v31/styles.xml',
      'android/app/src/main/res/values-night-v31/styles.xml',
    ];
    for (final path in androidFiles) {
      expect(File(path).existsSync(), isTrue, reason: 'Missing Android resource: $path');
      expect(File(path).lengthSync(), greaterThan(0), reason: 'Empty Android resource: $path');
    }
    expect(AppTheme.overlayStyleFor(Brightness.light).statusBarIconBrightness, Brightness.dark);
    expect(AppTheme.overlayStyleFor(Brightness.dark).statusBarIconBrightness, Brightness.light);
  });

  test('GreenMascotAnimationSpec resolves priority identically to web GreenPet', () {
    expect(
      GreenMascotAnimationSpec.resolve(
        thinking: true,
        listening: true,
        transient: GreenMascotState.success,
      ),
      GreenMascotState.talk,
    );
    expect(
      GreenMascotAnimationSpec.resolve(
        listening: true,
        transient: GreenMascotState.success,
      ),
      GreenMascotState.success,
    );
    expect(
      GreenMascotAnimationSpec.resolve(
        listening: true,
        transient: GreenMascotState.welcome,
      ),
      GreenMascotState.listen,
    );
    expect(
      GreenMascotAnimationSpec.resolve(transient: GreenMascotState.welcome),
      GreenMascotState.welcome,
    );
    expect(
      GreenMascotAnimationSpec.resolve(transient: GreenMascotState.hover),
      GreenMascotState.hover,
    );
    expect(
      GreenMascotAnimationSpec.resolve(),
      GreenMascotState.idle,
    );
    expect(
      GreenMascotAnimationSpec.resolve(
        explicit: GreenMascotState.hover,
        thinking: true,
      ),
      GreenMascotState.hover,
    );
  });

  test('StatusPill, WorkflowStepperTimeline, and DateSeparatorPill helpers map states accurately', () {
    expect(StatusPill.toneForCode('APPROVED'), BrandStatusTone.emerald);
    expect(StatusPill.toneForCode('PAID'), BrandStatusTone.emerald);
    expect(StatusPill.toneForCode('OVERDUE'), BrandStatusTone.danger);
    expect(StatusPill.toneForCode('URGENT'), BrandStatusTone.danger);
    expect(StatusPill.toneForCode('WAITING_INFO'), BrandStatusTone.warning);
    expect(StatusPill.toneForCode('IN_PROGRESS'), BrandStatusTone.info);
    expect(StatusPill.toneForCode('EVENT'), BrandStatusTone.violet);
    expect(StatusPill.toneForCode('UNKNOWN_VALUE'), BrandStatusTone.neutral);

    expect(WorkflowStepperTimeline.resolveStepIndex('NEW'), 0);
    expect(WorkflowStepperTimeline.resolveStepIndex('TRIAGED'), 1);
    expect(WorkflowStepperTimeline.resolveStepIndex('IN_PROGRESS'), 2);
    expect(WorkflowStepperTimeline.resolveStepIndex('RESOLVED'), 3);
    expect(WorkflowStepperTimeline.resolveStepIndex('CLOSED'), 4);

    final ref = DateTime(2026, 12, 12, 15, 0);
    expect(
      DateSeparatorPill.formatLabel(DateTime(2026, 12, 12, 9, 30), isEnglish: false, now: ref),
      'Hôm nay',
    );
    expect(
      DateSeparatorPill.formatLabel(DateTime(2026, 12, 11, 20, 0), isEnglish: false, now: ref),
      'Hôm qua',
    );
    expect(
      DateSeparatorPill.formatLabel(DateTime(2026, 12, 11, 20, 0), isEnglish: true, now: ref),
      'Yesterday',
    );
    expect(
      DateSeparatorPill.formatLabel(DateTime(2026, 12, 5, 10, 0), isEnglish: false, now: ref),
      '05/12/2026',
    );
  });

  testWidgets('brand kit widgets render cleanly in dark mode at 200% scale with reduced motion', (
    tester,
  ) async {
    await tester.pumpWidget(
      MediaQuery(
        data: const MediaQueryData(
          size: Size(360, 780),
          textScaler: TextScaler.linear(2.0),
          disableAnimations: true,
        ),
        child: MaterialApp(
          theme: AppTheme.light(),
          darkTheme: AppTheme.dark(),
          themeMode: ThemeMode.dark,
          home: Scaffold(
            body: SingleChildScrollView(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: <Widget>[
                const EditorialHeroBanner(
                  imageAsset: BrandAssets.communityHero,
                  child: Row(
                    children: <Widget>[
                      GreenCityLogoMark(size: 40),
                      SizedBox(width: 12),
                      Expanded(
                        child: Text(
                          'GreenCity Park',
                          style: TextStyle(color: Colors.white),
                        ),
                      ),
                    ],
                  ),
                ),
                const SizedBox(height: 16),
                const GreenMascotView(
                  thinking: true,
                  size: 88,
                  showStatusChip: true,
                ),
                const SizedBox(height: 16),
                const WorkflowStepperTimeline(
                  status: 'IN_PROGRESS',
                  isEnglish: false,
                ),
                const SizedBox(height: 12),
                const Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  children: <Widget>[
                    StatusPill(label: 'Đã thanh toán', tone: BrandStatusTone.emerald),
                    StatusPill(label: 'Quá hạn', tone: BrandStatusTone.danger),
                    FileTypeBadge(fileType: 'PDF'),
                    FileTypeBadge(fileType: 'DOCX'),
                    FileTypeBadge(fileType: 'XML'),
                    FileTypeBadge(fileType: 'ZIP'),
                  ],
                ),
                const SizedBox(height: 12),
                DateSeparatorPill(date: DateTime.now(), isEnglish: false),
                const SizedBox(height: 12),
                const SkeletonCardList(count: 2),
                const SizedBox(height: 16),
                  const IllustratedEmptyState(
                    imageAsset: BrandAssets.emptyInbox,
                    message: 'Tất cả đã đọc',
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.byKey(const ValueKey<String>('green_mascot_talk')), findsOneWidget);
    expect(find.text('Đang trả lời'), findsOneWidget);
    expect(find.text('3. Đang xử lý'), findsOneWidget);
    expect(find.text('PDF'), findsOneWidget);
    expect(find.text('ZIP'), findsOneWidget);
    expect(find.text('Hôm nay'), findsOneWidget);
    expect(find.text('Tất cả đã đọc'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });
}
