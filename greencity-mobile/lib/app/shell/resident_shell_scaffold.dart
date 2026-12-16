import 'dart:async';

import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../../core/auth/auth_models.dart';
import '../../core/auth/session_controller.dart';
import '../../core/i18n/app_strings.dart';
import '../../core/realtime/realtime_hub.dart';
import '../../core/storage/local_stores.dart';
import '../../core/theme/brand_assets.dart';
import '../../core/widgets/brand_widgets.dart';
import '../../features/account_preferences/account_screen.dart';
import '../../features/assistant/green_assistant_screen.dart';
import '../../features/commercial/commercial_screen.dart';
import '../../features/dossiers_property/dossiers_screen.dart';
import '../../features/dossiers_property/property_documents_screen.dart';
import '../../features/finance/finance_screen.dart';
import '../../features/home_content/community_hub_screen.dart';
import '../../features/home_content/home_screen.dart';
import '../../features/notifications/notifications_controller.dart';
import '../../features/notifications/notifications_screen.dart';
import '../../features/service_requests/service_request_detail_screen.dart';
import '../../features/service_requests/service_requests_screen.dart';
import '../../features/support_call/support_call_controller.dart';
import '../../features/support_chat/support_chat_controller.dart';
import '../../features/support_chat/support_chat_screen.dart';
import '../../features/vehicles_bookings/bookings_screen.dart';
import '../../features/vehicles_bookings/vehicles_cards_screen.dart';
import '../theme/app_theme.dart';

class ResidentShellScaffold extends StatefulWidget {
  const ResidentShellScaffold({super.key});

  @override
  State<ResidentShellScaffold> createState() => _ResidentShellScaffoldState();
}

class _ResidentShellScaffoldState extends State<ResidentShellScaffold> {
  int _selectedIndex = 0;

  void _openServiceRequestDetail(BuildContext context, String requestId) {
    Navigator.of(context).push(
      MaterialPageRoute<void>(
        builder: (_) => ServiceRequestDetailScreen(requestId: requestId),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final session = context.watch<SessionController>();
    final realtime = context.watch<RealtimeHub>();
    final notifications = context.watch<NotificationsController>();
    final supportChat = context.watch<SupportChatController>();
    final supportCall = context.watch<SupportCallController>();
    final prefs = context.watch<DisplayPreferencesController>();
    final strings = AppStrings(prefs.language);
    final brand = BrandPalette.of(context);
    final units = session.portalProfile?.units ?? const <PortalUnitAccess>[];
    final activeUnit = session.activeUnit;
    final activeSite = session.user?.activeSite;
    final canUseFinance =
        (activeUnit?.permissions.contains('finance') ?? false) ||
        (activeUnit?.permissions.contains('payment') ?? false);
    final unreadCount = notifications.unreadCount;
    final supportUnread = supportChat.unreadTotal;
    final canUseRequests = activeUnit?.permissions.contains('requests') ?? false;
    final incomingChat =
        canUseRequests && supportChat.inbox.voiceEnabled
            ? supportChat.incomingCallChat
            : null;
    final showGlobalIncomingBar = !supportChat.screenVisible &&
        (incomingChat != null || supportCall.call?.isIncoming == true);
    final statusColor = _realtimeColor(context, realtime.status);

    return Scaffold(
      appBar: AppBar(
        titleSpacing: 14,
        title: Row(
          children: <Widget>[
            const GreenCityLogoMark(
              size: 36,
              padding: 5,
              borderRadius: 11,
              elevated: false,
            ),
            const SizedBox(width: 10),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                mainAxisSize: MainAxisSize.min,
                children: <Widget>[
                  Text(
                    activeSite != null ? activeSite.name : strings.appTitle,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                  ),
                  Row(
                    mainAxisSize: MainAxisSize.min,
                    children: <Widget>[
                      Container(
                        width: 7,
                        height: 7,
                        decoration: BoxDecoration(
                          color: statusColor,
                          shape: BoxShape.circle,
                        ),
                      ),
                      const SizedBox(width: 5),
                      Flexible(
                        child: Text(
                          _realtimeLabel(realtime.status, strings),
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: Theme.of(context).textTheme.bodySmall?.copyWith(
                                color: statusColor,
                                fontWeight: FontWeight.w600,
                              ),
                        ),
                      ),
                    ],
                  ),
                ],
              ),
            ),
          ],
        ),
        actions: <Widget>[
          if (units.length > 1)
            Padding(
              padding: const EdgeInsets.only(right: 10),
              child: Container(
                padding: const EdgeInsets.symmetric(horizontal: 10),
                decoration: BoxDecoration(
                  color: brand.surfaceSoft,
                  borderRadius: BorderRadius.circular(999),
                  border: Border.all(color: brand.cardBorder),
                ),
                child: DropdownButtonHideUnderline(
                  child: DropdownButton<String>(
                    isDense: true,
                    value: activeUnit?.unitId,
                    items: units
                        .map(
                          (unit) => DropdownMenuItem<String>(
                            value: unit.unitId,
                            child: Text(
                              unit.displayLabel,
                              overflow: TextOverflow.ellipsis,
                            ),
                          ),
                        )
                        .toList(growable: false),
                    onChanged: (unitId) {
                      if (unitId != null) {
                        session.selectUnit(unitId);
                      }
                    },
                  ),
                ),
              ),
            )
          else if (activeUnit != null)
            Padding(
              padding: const EdgeInsets.only(right: 12),
              child: Center(
                child: ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: 112),
                  child: Container(
                    padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
                    decoration: BoxDecoration(
                      color: brand.surfaceSoft,
                      borderRadius: BorderRadius.circular(999),
                      border: Border.all(color: brand.cardBorder),
                    ),
                    child: Text(
                      activeUnit.displayLabel,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: Theme.of(context).textTheme.labelMedium?.copyWith(
                            color: Theme.of(context).colorScheme.primary,
                            fontWeight: FontWeight.w700,
                          ),
                    ),
                  ),
                ),
              ),
            ),
        ],
      ),
      body: Column(
        children: <Widget>[
          if (showGlobalIncomingBar)
            Material(
              color: Theme.of(context).colorScheme.primaryContainer,
              child: Padding(
                padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
                child: Row(
                  children: <Widget>[
                    Icon(
                      Icons.ring_volume_rounded,
                      color: brand.canopy,
                      size: 22,
                    ),
                    const SizedBox(width: 10),
                    Expanded(
                      child: Text(
                        strings.callIncomingTitle,
                        maxLines: 2,
                        overflow: TextOverflow.ellipsis,
                        style: Theme.of(context).textTheme.labelLarge?.copyWith(
                              fontWeight: FontWeight.w800,
                            ),
                      ),
                    ),
                    if (!supportCall.ringMuted && supportCall.call?.isIncoming == true)
                      IconButton(
                        tooltip: strings.callMuteRingtoneAction,
                        onPressed: () {
                          BrandHaptics.selection();
                          supportCall.muteIncomingRingtone();
                        },
                        icon: const Icon(Icons.notifications_off_outlined),
                      ),
                    FilledButton(
                      style: FilledButton.styleFrom(
                        backgroundColor: brand.canopy,
                        foregroundColor: Colors.white,
                        visualDensity: VisualDensity.compact,
                      ),
                      onPressed: () {
                        BrandHaptics.medium();
                        final chatId = incomingChat?.id ?? supportCall.boundChatId;
                        if (chatId != null && chatId.isNotEmpty) {
                          unawaited(supportChat.openConversation(chatId));
                        }
                        Navigator.of(context).push(
                          MaterialPageRoute<void>(
                            builder: (_) => SupportChatScreen(
                              onOpenLinkedServiceRequest: (requestId) =>
                                  _openServiceRequestDetail(context, requestId),
                            ),
                          ),
                        );
                      },
                      child: Text(strings.callOpenToAnswerAction),
                    ),
                  ],
                ),
              ),
            ),
          Expanded(
            child: IndexedStack(
              key: ValueKey<int>(session.scopeRevision),
              index: _selectedIndex,
              children: <Widget>[
                HomeScreen(
                  onOpenInbox: () => setState(() => _selectedIndex = 3),
                  onOpenFinance: canUseFinance
                      ? () => Navigator.of(context).push(
                            MaterialPageRoute<void>(
                              builder: (_) => const FinanceScreen(),
                            ),
                          )
                      : null,
                  onOpenLinkedServiceRequest: (id) =>
                      _openServiceRequestDetail(context, id),
                ),
                _ServicesHubTab(
                  strings: strings,
                  activeUnitLabel: activeUnit?.displayLabel,
                  hasActiveUnit: activeUnit != null,
                  canUseRequests: canUseRequests,
                  canUseProfile: activeUnit?.permissions.contains('profile') ?? false,
                  canUseDocuments:
                      activeUnit?.permissions.contains('documents') ?? false,
                  canUseFinance: canUseFinance,
                  canUseParking: activeUnit?.permissions.contains('parking') ?? false,
                  canUseBooking: activeUnit?.permissions.contains('booking') ?? false,
                ),
                _SupportHubTab(
                  strings: strings,
                  supportUnread: supportUnread,
                  canUseRequests: canUseRequests,
                  canUseFinance: canUseFinance,
                  onOpenLinkedServiceRequest: (requestId) =>
                      _openServiceRequestDetail(context, requestId),
                ),
                NotificationsScreen(
                  onOpenLinkedServiceRequest: (id) =>
                      _openServiceRequestDetail(context, id),
                ),
                const AccountScreen(),
              ],
            ),
          ),
        ],
      ),
      bottomNavigationBar: NavigationBar(
        selectedIndex: _selectedIndex,
        onDestinationSelected: (index) {
          if (index != _selectedIndex) {
            BrandHaptics.selection();
          }
          setState(() {
            _selectedIndex = index;
          });
        },
        destinations: <NavigationDestination>[
          NavigationDestination(
            icon: const Icon(Icons.home_outlined),
            selectedIcon: const Icon(Icons.home_rounded),
            label: strings.navHome,
          ),
          NavigationDestination(
            icon: const Icon(Icons.grid_view_outlined),
            selectedIcon: const Icon(Icons.grid_view_rounded),
            label: strings.navServices,
          ),
          NavigationDestination(
            icon: supportUnread > 0
                ? Badge.count(
                    count: supportUnread,
                    child: const Icon(Icons.support_agent_outlined),
                  )
                : const Icon(Icons.support_agent_outlined),
            selectedIcon: supportUnread > 0
                ? Badge.count(
                    count: supportUnread,
                    child: const Icon(Icons.support_agent),
                  )
                : const Icon(Icons.support_agent),
            label: strings.navSupport,
          ),
          NavigationDestination(
            icon: unreadCount > 0
                ? Badge.count(
                    count: unreadCount,
                    child: const Icon(Icons.notifications_outlined),
                  )
                : const Icon(Icons.notifications_outlined),
            selectedIcon: unreadCount > 0
                ? Badge.count(
                    count: unreadCount,
                    child: const Icon(Icons.notifications_rounded),
                  )
                : const Icon(Icons.notifications_rounded),
            label: strings.navNotifications,
          ),
          NavigationDestination(
            icon: const Icon(Icons.person_outline),
            selectedIcon: const Icon(Icons.person_rounded),
            label: strings.navAccount,
          ),
        ],
      ),
    );
  }

  String _realtimeLabel(RealtimeConnectionStatus status, AppStrings strings) {
    switch (status) {
      case RealtimeConnectionStatus.connected:
        return strings.realtimeConnected;
      case RealtimeConnectionStatus.connecting:
        return strings.realtimeConnecting;
      case RealtimeConnectionStatus.disconnected:
        return strings.realtimeDisconnected;
    }
  }

  Color _realtimeColor(BuildContext context, RealtimeConnectionStatus status) {
    final brand = BrandPalette.of(context);
    final scheme = Theme.of(context).colorScheme;
    switch (status) {
      case RealtimeConnectionStatus.connected:
        return brand.canopy;
      case RealtimeConnectionStatus.connecting:
        return brand.sunGold;
      case RealtimeConnectionStatus.disconnected:
        return scheme.onSurfaceVariant;
    }
  }
}

class _ServiceHubItem {
  const _ServiceHubItem({
    required this.icon,
    required this.tint,
    required this.title,
    required this.subtitle,
    required this.onTap,
  });

  final IconData icon;
  final Color tint;
  final String title;
  final String subtitle;
  final VoidCallback? onTap;
}

class _ServicesHubTab extends StatelessWidget {
  const _ServicesHubTab({
    required this.strings,
    required this.activeUnitLabel,
    required this.hasActiveUnit,
    required this.canUseRequests,
    required this.canUseProfile,
    required this.canUseDocuments,
    required this.canUseFinance,
    required this.canUseParking,
    required this.canUseBooking,
  });

  final AppStrings strings;
  final String? activeUnitLabel;
  final bool hasActiveUnit;
  final bool canUseRequests;
  final bool canUseProfile;
  final bool canUseDocuments;
  final bool canUseFinance;
  final bool canUseParking;
  final bool canUseBooking;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final brand = BrandPalette.of(context);
    final isEn = strings.isEnglish;
    final items = <_ServiceHubItem>[
      _ServiceHubItem(
        icon: Icons.handyman_outlined,
        tint: brand.emerald,
        title: strings.servicesRequestsTitle,
        subtitle: isEn
            ? 'Maintenance tickets, repair appointments & recheck'
            : 'Gửi sự cố, lịch hẹn kỹ thuật và đánh giá nghiệm thu',
        onTap: canUseRequests
            ? () {
                Navigator.of(context).push(
                  MaterialPageRoute<void>(
                    builder: (_) => const ServiceRequestsScreen(),
                  ),
                );
              }
            : null,
      ),
      _ServiceHubItem(
        icon: Icons.receipt_long_outlined,
        tint: brand.sunGold,
        title: strings.servicesFinanceTitle,
        subtitle: isEn
            ? 'Invoices, billing balance, add-ons & deposits'
            : 'Hóa đơn, công nợ, dịch vụ bổ sung và hồ sơ tiền cọc',
        onTap: canUseFinance
            ? () {
                Navigator.of(context).push(
                  MaterialPageRoute<void>(
                    builder: (_) => const FinanceScreen(),
                  ),
                );
              }
            : null,
      ),
      _ServiceHubItem(
        icon: Icons.folder_shared_outlined,
        tint: brand.riverBlue,
        title: strings.servicesDossiersTitle,
        subtitle: isEn
            ? 'Resident registrations, moves & owner dossiers'
            : 'Đăng ký tạm trú, chuyển đồ, thi công và hồ sơ căn hộ',
        onTap: canUseProfile
            ? () {
                Navigator.of(context).push(
                  MaterialPageRoute<void>(
                    builder: (_) => const DossiersScreen(),
                  ),
                );
              }
            : null,
      ),
      _ServiceHubItem(
        icon: Icons.description_outlined,
        tint: const Color(0xFF2563EB),
        title: strings.servicesPropertyDocsTitle,
        subtitle: isEn
            ? 'Leases, handover files & encrypted ZIP export'
            : 'Hợp đồng, tài liệu căn hộ và tải bộ hồ sơ nén ZIP',
        onTap: (canUseProfile || canUseDocuments)
            ? () {
                Navigator.of(context).push(
                  MaterialPageRoute<void>(
                    builder: (_) => const PropertyDocumentsScreen(),
                  ),
                );
              }
            : null,
      ),
      _ServiceHubItem(
        icon: Icons.directions_car_outlined,
        tint: brand.canopy,
        title: strings.servicesVehiclesTitle,
        subtitle: isEn
            ? 'Vehicle plates, parking & resident access cards'
            : 'Đăng ký phương tiện, bãi xe và quản lý thẻ ra vào',
        onTap: canUseParking
            ? () {
                Navigator.of(context).push(
                  MaterialPageRoute<void>(
                    builder: (_) => const VehiclesCardsScreen(),
                  ),
                );
              }
            : null,
      ),
      _ServiceHubItem(
        icon: Icons.event_available_outlined,
        tint: brand.violetAccent,
        title: strings.servicesBookingsTitle,
        subtitle: isEn
            ? 'Swimming pool, BBQ, sports courts & schedules'
            : 'Đặt lịch hồ bơi, sân thể thao, phòng sinh hoạt chung',
        onTap: canUseBooking
            ? () {
                Navigator.of(context).push(
                  MaterialPageRoute<void>(
                    builder: (_) => const BookingsScreen(),
                  ),
                );
              }
            : null,
      ),
      _ServiceHubItem(
        icon: Icons.storefront_outlined,
        tint: brand.coralAlert,
        title: strings.servicesAmenitiesTitle,
        subtitle: isEn
            ? 'On-site shops, recommendations & community voting'
            : 'Danh bạ cửa hàng nội khu và bình chọn đề xuất tiện ích',
        onTap: hasActiveUnit
            ? () {
                Navigator.of(context).push(
                  MaterialPageRoute<void>(
                    builder: (_) => const CommercialScreen(),
                  ),
                );
              }
            : null,
      ),
    ];

    final compactAccessibility =
        MediaQuery.textScalerOf(context).scale(1) > 1.4;

    return ListView(
      padding: const EdgeInsets.fromLTRB(16, 14, 16, 24),
      children: <Widget>[
        EditorialHeroBanner(
          imageAsset: BrandAssets.servicesBanner,
          minHeight: compactAccessibility ? 92 : 136,
          borderRadius: 20,
          padding: EdgeInsets.all(compactAccessibility ? 14 : 18),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            mainAxisAlignment: MainAxisAlignment.end,
            children: <Widget>[
              if (activeUnitLabel != null &&
                  activeUnitLabel!.isNotEmpty &&
                  !compactAccessibility) ...<Widget>[
                Container(
                  padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
                  decoration: BoxDecoration(
                    color: Colors.white.withValues(alpha: 0.2),
                    borderRadius: BorderRadius.circular(999),
                    border: Border.all(
                      color: Colors.white.withValues(alpha: 0.3),
                    ),
                  ),
                  child: Text(
                    activeUnitLabel!,
                    style: theme.textTheme.labelMedium?.copyWith(
                      color: Colors.white,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                ),
                const SizedBox(height: 10),
              ],
              Text(
                isEn
                    ? 'Resident Services & Amenities'
                    : 'Tiện ích & Dịch vụ cư dân',
                maxLines: 2,
                overflow: TextOverflow.ellipsis,
                style: theme.textTheme.titleLarge?.copyWith(
                  color: Colors.white,
                  fontWeight: FontWeight.w800,
                ),
              ),
              if (!compactAccessibility) ...<Widget>[
                const SizedBox(height: 4),
                Text(
                  isEn
                      ? 'Manage requests, billing, parking, documents and community spaces'
                      : 'Quản lý yêu cầu, tài chính, thẻ xe, tài liệu và đặt tiện ích ngay trên điện thoại',
                  style: theme.textTheme.bodySmall?.copyWith(
                    color: Colors.white.withValues(alpha: 0.92),
                  ),
                ),
              ],
            ],
          ),
        ),
        const SizedBox(height: 14),
        for (final item in items) ...<Widget>[
          Card(
            child: InkWell(
              borderRadius: BorderRadius.circular(18),
              onTap: item.onTap,
              child: Opacity(
                opacity: item.onTap == null ? 0.52 : 1,
                child: Padding(
                  padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 14),
                  child: Row(
                    children: <Widget>[
                      FeatureIconBadge(
                        icon: item.icon,
                        tint: item.tint,
                        size: 48,
                        iconSize: 24,
                        borderRadius: 14,
                      ),
                      const SizedBox(width: 14),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: <Widget>[
                            Text(
                              item.title,
                              style: theme.textTheme.titleSmall?.copyWith(
                                fontWeight: FontWeight.w700,
                              ),
                            ),
                            if (!compactAccessibility) ...<Widget>[
                              const SizedBox(height: 3),
                              Text(
                                item.subtitle,
                                maxLines: 2,
                                overflow: TextOverflow.ellipsis,
                                style: theme.textTheme.bodySmall?.copyWith(
                                  color: theme.colorScheme.onSurfaceVariant,
                                ),
                              ),
                            ],
                          ],
                        ),
                      ),
                      const SizedBox(width: 8),
                      Icon(
                        item.onTap == null
                            ? Icons.lock_outline
                            : Icons.chevron_right_rounded,
                        color: theme.colorScheme.onSurfaceVariant,
                      ),
                    ],
                  ),
                ),
              ),
            ),
          ),
          const SizedBox(height: 10),
        ],
      ],
    );
  }
}

class _SupportHubTab extends StatelessWidget {
  const _SupportHubTab({
    required this.strings,
    required this.supportUnread,
    required this.canUseRequests,
    required this.canUseFinance,
    required this.onOpenLinkedServiceRequest,
  });

  final AppStrings strings;
  final int supportUnread;
  final bool canUseRequests;
  final bool canUseFinance;
  final ValueChanged<String> onOpenLinkedServiceRequest;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final brand = BrandPalette.of(context);
    final isEn = strings.isEnglish;

    return ListView(
      padding: const EdgeInsets.fromLTRB(16, 16, 16, 24),
      children: <Widget>[
        Card(
          clipBehavior: Clip.antiAlias,
          child: InkWell(
            onTap: () {
              Navigator.of(context).push(
                MaterialPageRoute<void>(
                  builder: (_) => SupportChatScreen(
                    onOpenLinkedServiceRequest: onOpenLinkedServiceRequest,
                  ),
                ),
              );
            },
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.center,
                children: <Widget>[
                  Stack(
                    clipBehavior: Clip.none,
                    children: <Widget>[
                      Container(
                        width: 64,
                        height: 64,
                        padding: const EdgeInsets.all(6),
                        decoration: BoxDecoration(
                          color: brand.surfaceSoft,
                          shape: BoxShape.circle,
                          border: Border.all(
                            color: brand.canopy.withValues(alpha: 0.35),
                          ),
                        ),
                        child: Image.asset(
                          BrandAssets.supportMessenger,
                          fit: BoxFit.contain,
                          excludeFromSemantics: true,
                        ),
                      ),
                      if (supportUnread > 0)
                        Positioned(
                          right: -2,
                          top: -2,
                          child: Badge.count(count: supportUnread),
                        ),
                    ],
                  ),
                  const SizedBox(width: 14),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: <Widget>[
                        Container(
                          padding: const EdgeInsets.symmetric(
                            horizontal: 8,
                            vertical: 3,
                          ),
                          decoration: BoxDecoration(
                            color: brand.canopy.withValues(alpha: 0.14),
                            borderRadius: BorderRadius.circular(999),
                          ),
                          child: Text(
                            isEn ? 'Live Desk & Voice' : 'Trực tuyến & Gọi thoại',
                            style: theme.textTheme.labelSmall?.copyWith(
                              color: brand.emerald,
                              fontWeight: FontWeight.w700,
                            ),
                          ),
                        ),
                        const SizedBox(height: 6),
                        Text(
                          strings.supportStaffTitle,
                          style: theme.textTheme.titleMedium?.copyWith(
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                        const SizedBox(height: 3),
                        Text(
                          strings.supportStaffSubtitle,
                          style: theme.textTheme.bodySmall?.copyWith(
                            color: theme.colorScheme.onSurfaceVariant,
                          ),
                        ),
                      ],
                    ),
                  ),
                  const SizedBox(width: 8),
                  Icon(
                    Icons.chevron_right_rounded,
                    color: theme.colorScheme.onSurfaceVariant,
                  ),
                ],
              ),
            ),
          ),
        ),
        const SizedBox(height: 14),
        Card(
          clipBehavior: Clip.antiAlias,
          child: InkWell(
            onTap: () {
              Navigator.of(context).push(
                MaterialPageRoute<void>(
                  builder: (_) => GreenAssistantScreen(
                    onOpenLinkedServiceRequest: onOpenLinkedServiceRequest,
                  ),
                ),
              );
            },
            child: Container(
              decoration: BoxDecoration(
                gradient: LinearGradient(
                  begin: Alignment.topLeft,
                  end: Alignment.bottomRight,
                  colors: <Color>[
                    brand.surfaceSoft,
                    brand.surfaceElevated,
                  ],
                ),
              ),
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Row(
                    crossAxisAlignment: CrossAxisAlignment.center,
                    children: <Widget>[
                      GreenMascotView(
                        playWelcome: true,
                        size: 72,
                        isEnglish: isEn,
                      ),
                      const SizedBox(width: 14),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: <Widget>[
                            Container(
                              padding: const EdgeInsets.symmetric(
                                horizontal: 8,
                                vertical: 3,
                              ),
                              decoration: BoxDecoration(
                                color: theme.colorScheme.primaryContainer,
                                borderRadius: BorderRadius.circular(999),
                              ),
                              child: Text(
                                isEn ? 'Smart AI Assistant' : 'Trợ lý AI thông minh',
                                style: theme.textTheme.labelSmall?.copyWith(
                                  color: theme.colorScheme.onPrimaryContainer,
                                  fontWeight: FontWeight.w700,
                                ),
                              ),
                            ),
                            const SizedBox(height: 6),
                            Text(
                              strings.supportAssistantTitle,
                              style: theme.textTheme.titleMedium?.copyWith(
                                fontWeight: FontWeight.w800,
                              ),
                            ),
                            const SizedBox(height: 3),
                            Text(
                              strings.supportAssistantSubtitle,
                              style: theme.textTheme.bodySmall?.copyWith(
                                color: theme.colorScheme.onSurfaceVariant,
                              ),
                            ),
                          ],
                        ),
                      ),
                      const SizedBox(width: 6),
                      Icon(
                        Icons.chevron_right_rounded,
                        color: theme.colorScheme.primary,
                      ),
                    ],
                  ),
                  const SizedBox(height: 12),
                  Wrap(
                    spacing: 8,
                    runSpacing: 6,
                    children: <Widget>[
                      Chip(
                        avatar: Icon(
                          Icons.auto_awesome,
                          size: 16,
                          color: brand.emerald,
                        ),
                        label: Text(
                          isEn ? 'Guided Workflows' : 'Hỗ trợ đa bước',
                        ),
                        visualDensity: VisualDensity.compact,
                      ),
                      Chip(
                        avatar: Icon(
                          Icons.menu_book_outlined,
                          size: 16,
                          color: brand.riverBlue,
                        ),
                        label: Text(
                          isEn ? 'Building Rules' : 'Hỏi nội quy',
                        ),
                        visualDensity: VisualDensity.compact,
                      ),
                      Chip(
                        avatar: Icon(
                          Icons.translate_rounded,
                          size: 16,
                          color: brand.sunGold,
                        ),
                        label: Text(
                          isEn ? '7-Language AI' : 'Dịch 7 ngôn ngữ',
                        ),
                        visualDensity: VisualDensity.compact,
                      ),
                    ],
                  ),
                ],
              ),
            ),
          ),
        ),
        const SizedBox(height: 14),
        Card(
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                SectionHeaderRow(
                  icon: Icons.support_rounded,
                  tint: brand.riverBlue,
                  title: isEn
                      ? 'Management Desk & Quick Actions'
                      : 'Ban quản lý & Lối tắt hỗ trợ',
                ),
                const SizedBox(height: 12),
                Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    Icon(
                      Icons.schedule_outlined,
                      size: 18,
                      color: theme.colorScheme.onSurfaceVariant,
                    ),
                    const SizedBox(width: 8),
                    Expanded(
                      child: Text(
                        isEn
                            ? 'Resident desk: 08:00–17:30 daily · Security & emergency maintenance: 24/7'
                            : 'Quầy Chăm sóc khách hàng: 08:00–17:30 hằng ngày · An ninh và kỹ thuật khẩn cấp: 24/7',
                        style: theme.textTheme.bodySmall?.copyWith(
                          color: theme.colorScheme.onSurfaceVariant,
                        ),
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 12),
                Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  children: <Widget>[
                    if (canUseRequests)
                      OutlinedButton.icon(
                        onPressed: () {
                          BrandHaptics.selection();
                          Navigator.of(context).push(
                            MaterialPageRoute<void>(
                              builder: (_) => const ServiceRequestsScreen(),
                            ),
                          );
                        },
                        icon: Icon(
                          Icons.handyman_outlined,
                          size: 18,
                          color: brand.emerald,
                        ),
                        label: Text(
                          isEn ? 'Service Requests' : 'Gửi phiếu sự cố',
                        ),
                      ),
                    OutlinedButton.icon(
                      onPressed: () {
                        BrandHaptics.selection();
                        Navigator.of(context).push(
                          MaterialPageRoute<void>(
                            builder: (_) => const CommunityHubScreen(initialTab: 0),
                          ),
                        );
                      },
                      icon: Icon(
                        Icons.menu_book_outlined,
                        size: 18,
                        color: brand.riverBlue,
                      ),
                      label: Text(
                        isEn ? 'Notices & Rules' : 'Bảng tin & Nội quy',
                      ),
                    ),
                    if (canUseFinance)
                      OutlinedButton.icon(
                        onPressed: () {
                          BrandHaptics.selection();
                          Navigator.of(context).push(
                            MaterialPageRoute<void>(
                              builder: (_) => const FinanceScreen(),
                            ),
                          );
                        },
                        icon: Icon(
                          Icons.receipt_long_outlined,
                          size: 18,
                          color: brand.sunGold,
                        ),
                        label: Text(
                          isEn ? 'Check Billing' : 'Tra cứu công nợ',
                        ),
                      ),
                  ],
                ),
              ],
            ),
          ),
        ),
      ],
    );
  }
}
