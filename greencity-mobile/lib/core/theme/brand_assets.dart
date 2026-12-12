class BrandAssets {
  const BrandAssets._();

  static const String logo = 'assets/brand/greencity_logo.png';
  static const String loginHero = 'assets/brand/greencity_hero.jpg';
  static const String supportMessenger = 'assets/brand/support_messenger.png';

  static const String communityHero = 'assets/illustrations/community_hero.jpg';
  static const String servicesBanner = 'assets/illustrations/services_banner.jpg';
  static const String financeBanner = 'assets/illustrations/finance_banner.jpg';
  static const String emptyInbox = 'assets/illustrations/empty_inbox.jpg';
  static const String emptyRequests = 'assets/illustrations/empty_requests.jpg';
  static const String emptyFinance = 'assets/illustrations/empty_finance.jpg';
  static const String emptyBookings = 'assets/illustrations/empty_bookings.jpg';

  static const String mascotStill = 'assets/assistant/mascot_still.png';
  static const String mascotWelcomeGif = 'assets/assistant/01_chao_hoi.gif';
  static const String mascotIdleGif = 'assets/assistant/02_cho.gif';
  static const String mascotHoverGif = 'assets/assistant/03_vui_mung.gif';
  static const String mascotListenGif = 'assets/assistant/04_lang_nghe.gif';
  static const String mascotTalkGif = 'assets/assistant/05_dang_noi.gif';
  static const String mascotSuccessGif = 'assets/assistant/06_hoan_thanh.gif';
}

enum GreenMascotState {
  welcome,
  idle,
  hover,
  listen,
  talk,
  success,
}

class GreenMascotAnimationSpec {
  const GreenMascotAnimationSpec({
    required this.assetPath,
    required this.labelVi,
    required this.labelEn,
    required this.duration,
  });

  final String assetPath;
  final String labelVi;
  final String labelEn;
  final Duration duration;

  static const Map<GreenMascotState, GreenMascotAnimationSpec> specs =
      <GreenMascotState, GreenMascotAnimationSpec>{
    GreenMascotState.welcome: GreenMascotAnimationSpec(
      assetPath: BrandAssets.mascotWelcomeGif,
      labelVi: 'Chào hỏi',
      labelEn: 'Greeting',
      duration: Duration(milliseconds: 1380),
    ),
    GreenMascotState.idle: GreenMascotAnimationSpec(
      assetPath: BrandAssets.mascotIdleGif,
      labelVi: 'Sẵn sàng hỗ trợ',
      labelEn: 'Ready to help',
      duration: Duration.zero,
    ),
    GreenMascotState.hover: GreenMascotAnimationSpec(
      assetPath: BrandAssets.mascotHoverGif,
      labelVi: 'Vui mừng',
      labelEn: 'Cheerful',
      duration: Duration(milliseconds: 1440),
    ),
    GreenMascotState.listen: GreenMascotAnimationSpec(
      assetPath: BrandAssets.mascotListenGif,
      labelVi: 'Đang lắng nghe',
      labelEn: 'Listening',
      duration: Duration.zero,
    ),
    GreenMascotState.talk: GreenMascotAnimationSpec(
      assetPath: BrandAssets.mascotTalkGif,
      labelVi: 'Đang trả lời',
      labelEn: 'Responding',
      duration: Duration.zero,
    ),
    GreenMascotState.success: GreenMascotAnimationSpec(
      assetPath: BrandAssets.mascotSuccessGif,
      labelVi: 'Hoàn thành',
      labelEn: 'Completed',
      duration: Duration(milliseconds: 2000),
    ),
  };

  static GreenMascotAnimationSpec of(GreenMascotState state) => specs[state]!;

  static GreenMascotState resolve({
    GreenMascotState? explicit,
    bool thinking = false,
    bool listening = false,
    GreenMascotState? transient,
  }) {
    if (explicit != null) {
      return explicit;
    }
    if (thinking) {
      return GreenMascotState.talk;
    }
    if (transient == GreenMascotState.success) {
      return GreenMascotState.success;
    }
    if (listening) {
      return GreenMascotState.listen;
    }
    if (transient == GreenMascotState.welcome) {
      return GreenMascotState.welcome;
    }
    if (transient == GreenMascotState.hover) {
      return GreenMascotState.hover;
    }
    return GreenMascotState.idle;
  }
}
