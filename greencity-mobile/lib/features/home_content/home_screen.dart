import 'package:intl/intl.dart';
import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../../app/theme/app_theme.dart';
import '../../core/auth/session_controller.dart';
import '../../core/i18n/app_strings.dart';
import '../../core/security/private_memory_image.dart';
import '../../core/storage/local_stores.dart';
import '../../core/theme/brand_assets.dart';
import '../../core/widgets/brand_widgets.dart';
import '../../core/widgets/status_widgets.dart';
import '../notifications/notifications_controller.dart';
import '../notifications/notifications_screen.dart';
import 'community_hub_screen.dart';
import 'content_detail_screen.dart';
import 'content_models.dart';
import 'home_content_controller.dart';

class HomeScreen extends StatelessWidget {
  const HomeScreen({
    super.key,
    required this.onOpenInbox,
    required this.onOpenFinance,
    required this.onOpenLinkedServiceRequest,
  });

  final VoidCallback onOpenInbox;
  final VoidCallback? onOpenFinance;
  final ValueChanged<String> onOpenLinkedServiceRequest;

  @override
  Widget build(BuildContext context) {
    final session = context.watch<SessionController>();
    final content = context.watch<HomeContentController>();
    final notifications = context.watch<NotificationsController>();
    final prefs = context.watch<DisplayPreferencesController>();
    final strings = AppStrings(prefs.language);
    final theme = Theme.of(context);
    final brand = BrandPalette.of(context);
    final unit = session.activeUnit;
    final unitId = unit?.unitId ?? '';
    final scopeKey = '${session.user?.accountId ?? ''}:${session.scopeRevision}:$unitId';
    final residentName = session.portalProfile?.fullName.isNotEmpty == true
        ? session.portalProfile!.fullName
        : (session.user?.fullName ?? '');
    final alerts = content.activeAlerts();
    final news = content.activeNews();
    final previewNotifications = notifications.previewItems();
    final outstandingVnd = content.outstandingForUnit(unitId);
    final pendingRecordsCount = content.residentRecords
        .where((record) => record.canHostConfirm || record.canExplainOrAppeal)
        .length;
    final currencyFmt = NumberFormat.decimalPattern('vi_VN');
    final dateFmt = DateFormat('dd/MM/yyyy');

    return RefreshIndicator(
      onRefresh: () async {
        await Future.wait<void>(<Future<void>>[
          content.loadOverview(
            unitId: unitId,
            canReadDocuments: unit?.permissions.contains('documents') ?? true,
          ),
          notifications.refresh(),
        ]);
      },
      child: SingleChildScrollView(
        physics: const AlwaysScrollableScrollPhysics(),
        padding: const EdgeInsets.fromLTRB(16, 14, 16, 24),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: <Widget>[
          EditorialHeroBanner(
            imageAsset: BrandAssets.communityHero,
            minHeight: 118,
            borderRadius: 20,
            padding: const EdgeInsets.all(14),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                SizedBox(
                  width: double.infinity,
                  child: Wrap(
                    alignment: WrapAlignment.spaceBetween,
                    crossAxisAlignment: WrapCrossAlignment.center,
                    spacing: 10,
                    runSpacing: 8,
                    children: <Widget>[
                      Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: <Widget>[
                          Text(
                            strings.isEnglish
                                ? 'Welcome back'
                                : 'Xin chào cư dân',
                            style: theme.textTheme.labelMedium?.copyWith(
                              color: Colors.white.withValues(alpha: 0.88),
                              fontWeight: FontWeight.w600,
                            ),
                          ),
                          const SizedBox(height: 2),
                          Text(
                            residentName.isNotEmpty
                                ? residentName
                                : strings.appTitle,
                            style: theme.textTheme.titleLarge?.copyWith(
                              color: Colors.white,
                              fontWeight: FontWeight.w800,
                            ),
                          ),
                        ],
                      ),
                      if (unit != null)
                        Container(
                          padding: const EdgeInsets.symmetric(
                            horizontal: 10,
                            vertical: 5,
                          ),
                          decoration: BoxDecoration(
                            color: Colors.white.withValues(alpha: 0.2),
                            borderRadius: BorderRadius.circular(999),
                            border: Border.all(
                              color: Colors.white.withValues(alpha: 0.3),
                            ),
                          ),
                          child: Text(
                            unit.displayLabel,
                            style: theme.textTheme.labelMedium?.copyWith(
                              color: Colors.white,
                              fontWeight: FontWeight.w700,
                            ),
                          ),
                        ),
                    ],
                  ),
                ),
                const SizedBox(height: 16),
                Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  children: <Widget>[
                    _HeroQuickAction(
                      icon: Icons.menu_book_outlined,
                      label: strings.isEnglish ? 'Community' : 'Cộng đồng',
                      onTap: () => _openCommunityHub(context, initialTab: 0),
                    ),
                    _HeroQuickAction(
                      icon: Icons.inbox_outlined,
                      label: notifications.unreadCount > 0
                          ? '${strings.isEnglish ? 'Inbox' : 'Hộp thư'} (${notifications.unreadCount})'
                          : (strings.isEnglish ? 'Inbox' : 'Hộp thư'),
                      onTap: onOpenInbox,
                    ),
                    if (onOpenFinance != null)
                      _HeroQuickAction(
                        icon: Icons.receipt_long_outlined,
                        label: strings.isEnglish ? 'Billing' : 'Công nợ',
                        onTap: onOpenFinance!,
                      ),
                  ],
                ),
              ],
            ),
          ),
          const SizedBox(height: 14),
          if (unit == null)
            Card(
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Text(strings.noUnitsAssigned),
              ),
            )
          else ...<Widget>[
            if (alerts.isNotEmpty) ...<Widget>[
              Card(
                color: theme.colorScheme.errorContainer.withValues(alpha: 0.32),
                shape: RoundedRectangleBorder(
                  borderRadius: BorderRadius.circular(18),
                  side: BorderSide(
                    color: brand.coralAlert.withValues(alpha: 0.45),
                  ),
                ),
                child: Padding(
                  padding: const EdgeInsets.all(16),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: <Widget>[
                      SectionHeaderRow(
                        icon: Icons.warning_amber_rounded,
                        tint: brand.coralAlert,
                        title: strings.homeAlertsTitle,
                        trailing: Badge.count(count: alerts.length),
                      ),
                      const SizedBox(height: 12),
                      for (final alert in alerts.take(2)) ...<Widget>[
                        _PublicationPreviewTile(
                          item: alert,
                          unitId: unitId,
                          scopeKey: scopeKey,
                          strings: strings,
                          dateFmt: dateFmt,
                          showCoverThumbnail: false,
                        ),
                        const Divider(height: 12),
                      ],
                      if (alerts.length > 2)
                        TextButton.icon(
                          onPressed: () =>
                              _openCommunityHub(context, initialTab: 0),
                          icon: const Icon(Icons.arrow_forward),
                          label: Text(strings.viewAllButton),
                        ),
                    ],
                  ),
                ),
              ),
              const SizedBox(height: 14),
            ],
            if (outstandingVnd > 0 || pendingRecordsCount > 0) ...<Widget>[
              Card(
                child: Padding(
                  padding: const EdgeInsets.all(16),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: <Widget>[
                      SectionHeaderRow(
                        icon: Icons.bolt_rounded,
                        tint: brand.sunGold,
                        title: strings.homeActionStripTitle,
                      ),
                      const SizedBox(height: 10),
                      if (outstandingVnd > 0)
                        ListTile(
                          contentPadding: const EdgeInsets.symmetric(
                            horizontal: 6,
                            vertical: 2,
                          ),
                          shape: RoundedRectangleBorder(
                            borderRadius: BorderRadius.circular(14),
                          ),
                          leading: FeatureIconBadge(
                            icon: Icons.receipt_long_outlined,
                            tint: brand.sunGold,
                            size: 42,
                            iconSize: 21,
                            borderRadius: 12,
                          ),
                          title: Text(
                            strings.paymentDueBannerTitle,
                            style: theme.textTheme.titleSmall?.copyWith(
                              fontWeight: FontWeight.w700,
                            ),
                          ),
                          subtitle: Text(
                            '${currencyFmt.format(outstandingVnd)} VND',
                            style: BrandTypography.tabular(
                              theme.textTheme.bodyMedium?.copyWith(
                                color: brand.sunGold,
                                fontWeight: FontWeight.w700,
                              ),
                            ),
                          ),
                          trailing: onOpenFinance == null
                              ? null
                              : const Icon(Icons.chevron_right_rounded),
                          onTap: onOpenFinance,
                        ),
                      if (pendingRecordsCount > 0)
                        ListTile(
                          contentPadding: const EdgeInsets.symmetric(
                            horizontal: 6,
                            vertical: 2,
                          ),
                          shape: RoundedRectangleBorder(
                            borderRadius: BorderRadius.circular(14),
                          ),
                          leading: FeatureIconBadge(
                            icon: Icons.badge_outlined,
                            tint: brand.riverBlue,
                            size: 42,
                            iconSize: 21,
                            borderRadius: 12,
                          ),
                          title: Text(
                            strings.openResidentRecordsButton,
                            style: theme.textTheme.titleSmall?.copyWith(
                              fontWeight: FontWeight.w700,
                            ),
                          ),
                          subtitle: Text('$pendingRecordsCount'),
                          trailing: const Icon(Icons.chevron_right_rounded),
                          onTap: () =>
                              _openCommunityHub(context, initialTab: 1),
                        ),
                    ],
                  ),
                ),
              ),
              const SizedBox(height: 14),
            ],
            Card(
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    SectionHeaderRow(
                      icon: Icons.campaign_outlined,
                      tint: brand.emerald,
                      title: strings.homeNewsTitle,
                    ),
                    const SizedBox(height: 12),
                    if (content.loadingContent && news.isEmpty)
                      const SkeletonCardList(count: 2)
                    else if (content.contentError != null)
                      ErrorBannerWithCorrelation(
                        error: content.contentError!,
                        strings: strings,
                      )
                    else if (news.isEmpty)
                      Text(strings.noNewsForScope)
                    else
                      for (final item in news.take(4)) ...<Widget>[
                        _PublicationPreviewTile(
                          item: item,
                          unitId: unitId,
                          scopeKey: scopeKey,
                          strings: strings,
                          dateFmt: dateFmt,
                          showCoverThumbnail: true,
                        ),
                        const Divider(height: 16),
                      ],
                    const SizedBox(height: 4),
                    Wrap(
                      spacing: 8,
                      runSpacing: 8,
                      children: <Widget>[
                        OutlinedButton.icon(
                          onPressed: () =>
                              _openCommunityHub(context, initialTab: 0),
                          icon: const Icon(Icons.menu_book_outlined),
                          label: Text(strings.openCommunityHubButton),
                        ),
                        OutlinedButton.icon(
                          onPressed: () =>
                              _openCommunityHub(context, initialTab: 1),
                          icon: const Icon(Icons.how_to_reg_outlined),
                          label: Text(strings.openResidentRecordsButton),
                        ),
                      ],
                    ),
                  ],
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
                      icon: Icons.notifications_outlined,
                      tint: brand.riverBlue,
                      title: strings.homeInboxPreviewTitle,
                      trailing: notifications.unreadCount > 0
                          ? Badge.count(count: notifications.unreadCount)
                          : null,
                    ),
                    const SizedBox(height: 10),
                    if (previewNotifications.isEmpty)
                      Row(
                        children: <Widget>[
                          ClipRRect(
                            borderRadius: BorderRadius.circular(14),
                            child: Image.asset(
                              BrandAssets.emptyInbox,
                              width: 56,
                              height: 56,
                              fit: BoxFit.cover,
                              excludeFromSemantics: true,
                            ),
                          ),
                          const SizedBox(width: 12),
                          Expanded(
                            child: Text(
                              strings.inboxCaughtUp,
                              style: theme.textTheme.bodyMedium?.copyWith(
                                color: theme.colorScheme.onSurfaceVariant,
                              ),
                            ),
                          ),
                        ],
                      )
                    else
                      for (final item in previewNotifications)
                        ListTile(
                          contentPadding: EdgeInsets.zero,
                          leading: FeatureIconBadge(
                            icon: item.requiresAck
                                ? Icons.priority_high_rounded
                                : Icons.mark_email_unread_outlined,
                            tint: item.requiresAck
                                ? brand.sunGold
                                : brand.riverBlue,
                            size: 38,
                            iconSize: 19,
                            borderRadius: 10,
                          ),
                          title: Text(
                            item.title,
                            style: const TextStyle(fontWeight: FontWeight.w600),
                          ),
                          subtitle: Text(
                            item.requiresAck
                                ? '${strings.mandatoryAckBadge} · ${item.body}'
                                : item.body,
                            maxLines: 2,
                            overflow: TextOverflow.ellipsis,
                          ),
                          trailing: const Icon(Icons.chevron_right_rounded),
                          onTap: () {
                            onOpenInbox();
                            NotificationsScreen.showDetailSheet(
                              context,
                              item: item,
                              activeUnitId: unitId,
                              strings: strings,
                              dateFmt: DateFormat('dd/MM/yyyy HH:mm'),
                              onOpenLinkedServiceRequest:
                                  onOpenLinkedServiceRequest,
                            );
                          },
                        ),
                    const SizedBox(height: 4),
                    TextButton.icon(
                      onPressed: onOpenInbox,
                      icon: const Icon(Icons.inbox_outlined),
                      label: Text(strings.openInboxButton),
                    ),
                  ],
                ),
              ),
            ),
            const SizedBox(height: 14),
            _QuickStartGuideCard(strings: strings),
          ],
        ],
      ),
      ),
    );
  }

  void _openCommunityHub(BuildContext context, {required int initialTab}) {
    Navigator.of(context).push(
      MaterialPageRoute<void>(
        builder: (_) => CommunityHubScreen(initialTab: initialTab),
      ),
    );
  }
}

class _HeroQuickAction extends StatelessWidget {
  const _HeroQuickAction({
    required this.icon,
    required this.label,
    required this.onTap,
  });

  final IconData icon;
  final String label;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Material(
      color: Colors.white.withValues(alpha: 0.18),
      borderRadius: BorderRadius.circular(12),
      child: InkWell(
        borderRadius: BorderRadius.circular(12),
        onTap: onTap,
        child: Container(
          constraints: const BoxConstraints(minHeight: 40),
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
          decoration: BoxDecoration(
            borderRadius: BorderRadius.circular(12),
            border: Border.all(
              color: Colors.white.withValues(alpha: 0.28),
            ),
          ),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: <Widget>[
              Icon(icon, size: 16, color: Colors.white),
              const SizedBox(width: 6),
              Text(
                label,
                style: theme.textTheme.labelMedium?.copyWith(
                  color: Colors.white,
                  fontWeight: FontWeight.w700,
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _PublicationPreviewTile extends StatelessWidget {
  const _PublicationPreviewTile({
    required this.item,
    required this.unitId,
    required this.scopeKey,
    required this.strings,
    required this.dateFmt,
    required this.showCoverThumbnail,
  });

  final PortalContentItem item;
  final String unitId;
  final String scopeKey;
  final AppStrings strings;
  final DateFormat dateFmt;
  final bool showCoverThumbnail;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final brand = BrandPalette.of(context);
    return InkWell(
      borderRadius: BorderRadius.circular(14),
      onTap: () {
        Navigator.of(context).push(
          MaterialPageRoute<void>(
            builder: (_) => ContentDetailScreen(
              item: item,
              unitId: unitId,
              scopeKey: scopeKey,
            ),
          ),
        );
      },
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: 6),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            if (showCoverThumbnail && item.hasCoverImage) ...<Widget>[
              Hero(
                tag: 'content-cover-${item.id}',
                child: PrivateMemoryImage(
                  apiPath: '/portal/content/${item.id}/image',
                  scopeKey: scopeKey,
                  queryParameters: <String, String?>{'unit_id': unitId},
                  width: 96,
                  height: 72,
                  borderRadius: 12,
                  semanticLabel: item.imageAlt ?? item.title,
                ),
              ),
              const SizedBox(width: 12),
            ],
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Wrap(
                    spacing: 6,
                    runSpacing: 4,
                    crossAxisAlignment: WrapCrossAlignment.center,
                    children: <Widget>[
                      Container(
                        padding: const EdgeInsets.symmetric(
                          horizontal: 8,
                          vertical: 2,
                        ),
                        decoration: BoxDecoration(
                          color: brand.surfaceSoft,
                          borderRadius: BorderRadius.circular(999),
                        ),
                        child: Text(
                          strings.contentKindLabel(item.kind),
                          style: theme.textTheme.labelSmall?.copyWith(
                            color: theme.colorScheme.primary,
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                      ),
                      Text(
                        dateFmt.format(item.publishAt.toLocal()),
                        style: theme.textTheme.bodySmall?.copyWith(
                          color: theme.colorScheme.onSurfaceVariant,
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 5),
                  Text(
                    item.title,
                    style: theme.textTheme.titleSmall?.copyWith(
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                  const SizedBox(height: 2),
                  Text(
                    item.body,
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                    style: theme.textTheme.bodyMedium?.copyWith(
                      color: theme.colorScheme.onSurfaceVariant,
                    ),
                  ),
                ],
              ),
            ),
            const SizedBox(width: 4),
            Icon(
              Icons.chevron_right_rounded,
              color: theme.colorScheme.onSurfaceVariant,
            ),
          ],
        ),
      ),
    );
  }
}

class _QuickStartGuideCard extends StatelessWidget {
  const _QuickStartGuideCard({required this.strings});

  final AppStrings strings;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final brand = BrandPalette.of(context);
    final steps = strings.isEnglish
        ? const <String>[
            'Select your active apartment at the top bar to load exact permissions.',
            'Review service alerts, published news and mandatory inbox notices.',
            'Submit service requests or chat with on-duty support staff.',
            'Track invoices, vehicles, amenities and apartment documents.',
          ]
        : const <String>[
            'Chọn đúng căn hộ ở thanh trên cùng để nạp đầy đủ quyền hiện hành.',
            'Theo dõi cảnh báo gián đoạn, bản tin có ảnh bìa và thông báo cần xác nhận.',
            'Gửi yêu cầu dịch vụ hoặc nhắn tin trực tiếp với nhân viên hỗ trợ.',
            'Theo dõi công nợ, phương tiện, đặt tiện ích và tài liệu căn hộ.',
          ];

    return Card(
      clipBehavior: Clip.antiAlias,
      child: ExpansionTile(
        leading: FeatureIconBadge(
          icon: Icons.tips_and_updates_outlined,
          tint: brand.emerald,
          size: 38,
          iconSize: 20,
          borderRadius: 11,
        ),
        title: Text(
          strings.homeQuickGuideTitle,
          style: theme.textTheme.titleSmall?.copyWith(
            fontWeight: FontWeight.w700,
          ),
        ),
        childrenPadding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
        children: <Widget>[
          for (int i = 0; i < steps.length; i++)
            Padding(
              padding: const EdgeInsets.only(top: 10),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Container(
                    width: 24,
                    height: 24,
                    alignment: Alignment.center,
                    decoration: BoxDecoration(
                      color: theme.colorScheme.primaryContainer,
                      shape: BoxShape.circle,
                    ),
                    child: Text(
                      '${i + 1}',
                      style: theme.textTheme.labelSmall?.copyWith(
                        color: theme.colorScheme.onPrimaryContainer,
                        fontWeight: FontWeight.w800,
                      ),
                    ),
                  ),
                  const SizedBox(width: 10),
                  Expanded(
                    child: Text(
                      steps[i],
                      style: theme.textTheme.bodyMedium,
                    ),
                  ),
                ],
              ),
            ),
        ],
      ),
    );
  }
}
