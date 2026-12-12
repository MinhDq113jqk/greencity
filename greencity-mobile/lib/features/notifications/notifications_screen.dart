import 'package:intl/intl.dart';
import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../../app/theme/app_theme.dart';
import '../../core/auth/session_controller.dart';
import '../../core/i18n/app_strings.dart';
import '../../core/storage/local_stores.dart';
import '../../core/theme/brand_assets.dart';
import '../../core/widgets/brand_widgets.dart';
import '../../core/widgets/status_widgets.dart';
import 'notification_models.dart';
import 'notifications_controller.dart';

class NotificationsScreen extends StatelessWidget {
  const NotificationsScreen({super.key, required this.onOpenLinkedServiceRequest});

  final ValueChanged<String> onOpenLinkedServiceRequest;

  @override
  Widget build(BuildContext context) {
    final session = context.watch<SessionController>();
    final controller = context.watch<NotificationsController>();
    final prefs = context.watch<DisplayPreferencesController>();
    final strings = AppStrings(prefs.language);
    final theme = Theme.of(context);
    final dateFmt = DateFormat('dd/MM/yyyy HH:mm');
    final activeUnitId = session.activeUnit?.unitId;

    return RefreshIndicator(
      onRefresh: controller.refresh,
      child: ListView(
        padding: const EdgeInsets.all(16),
        children: <Widget>[
          Card(
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  SectionHeaderRow(
                    icon: Icons.notifications_active_outlined,
                    tint: BrandPalette.of(context).riverBlue,
                    title: strings.inboxTitle,
                    trailing: controller.unreadCount > 0
                        ? Badge.count(count: controller.unreadCount)
                        : null,
                  ),
                  const SizedBox(height: 8),
                  Text(
                    strings.unreadCountLabel(controller.unreadCount),
                    style: theme.textTheme.bodyMedium?.copyWith(
                      color: theme.colorScheme.onSurfaceVariant,
                    ),
                  ),
                  const SizedBox(height: 12),
                  Wrap(
                    spacing: 8,
                    runSpacing: 8,
                    children: <Widget>[
                      FilterChip(
                        selected: !controller.includeRead,
                        label: Text(strings.filterUnread),
                        onSelected: (_) {
                          BrandHaptics.selection();
                          controller.setIncludeRead(false);
                        },
                      ),
                      FilterChip(
                        selected: controller.includeRead,
                        label: Text(strings.filterAll),
                        onSelected: (_) {
                          BrandHaptics.selection();
                          controller.setIncludeRead(true);
                        },
                      ),
                    ],
                  ),
                ],
              ),
            ),
          ),
          const SizedBox(height: 12),
          if (controller.lastError != null) ...<Widget>[
            ErrorBannerWithCorrelation(
              error: controller.lastError!,
              strings: strings,
              onRetry: controller.refresh,
              onDismiss: controller.clearError,
            ),
            const SizedBox(height: 12),
          ],
          if (activeUnitId == null)
            Card(
              child: Padding(
                padding: const EdgeInsets.all(20),
                child: Text(strings.noUnitsAssigned),
              ),
            )
          else if (controller.loading && controller.items.isEmpty)
            const SkeletonCardList(count: 3)
          else if (controller.items.isEmpty)
            Card(
              child: IllustratedEmptyState(
                imageAsset: BrandAssets.emptyInbox,
                message: strings.inboxCaughtUp,
                subtitle: strings.isEnglish
                    ? 'New building notices, billing reminders and request updates appear here.'
                    : 'Thông báo từ Ban quản lý, nhắc công nợ và cập nhật hồ sơ sẽ hiển thị tại đây.',
              ),
            )
          else ...<Widget>[
            for (final item in controller.items) ...<Widget>[
              _NotificationCard(
                item: item,
                strings: strings,
                dateFmt: dateFmt,
                busy: controller.isItemBusy(item.id),
                onTap: () => showDetailSheet(
                  context,
                  onOpenLinkedServiceRequest: onOpenLinkedServiceRequest,
                  item: item,
                  activeUnitId: activeUnitId,
                  strings: strings,
                  dateFmt: dateFmt,
                ),
                onMarkRead: item.isUnread
                    ? () {
                        BrandHaptics.selection();
                        controller.markRead(item.id);
                      }
                    : null,
                onAcknowledge: item.requiresAck && !item.isAcknowledged
                    ? () {
                        BrandHaptics.light();
                        controller.acknowledge(item.id);
                      }
                    : null,
              ),
              const SizedBox(height: 10),
            ],
            if (controller.hasMore)
              Padding(
                padding: const EdgeInsets.only(top: 6, bottom: 16),
                child: OutlinedButton(
                  onPressed: controller.loadingMore ? null : controller.loadMore,
                  child: controller.loadingMore
                      ? const SizedBox(
                          width: 18,
                          height: 18,
                          child: CircularProgressIndicator(strokeWidth: 2),
                        )
                      : Text(strings.loadMoreButton),
                ),
              ),
          ],
        ],
      ),
    );
  }

  static Future<void> showDetailSheet(
    BuildContext context, {
    required ResidentNotificationItem item,
    required ValueChanged<String> onOpenLinkedServiceRequest,
    required String activeUnitId,
    required AppStrings strings,
    required DateFormat dateFmt,
  }) async {
    final controller = context.read<NotificationsController>();
    final session = context.read<SessionController>();
    final revision = session.scopeRevision;
    final requestId = await showModalBottomSheet<String>(
      context: context,
      isScrollControlled: true,
      showDragHandle: true,
      builder: (sheetContext) {
        return _NotificationDetailSheet(
          initialItem: item,
          activeUnitId: activeUnitId,
          controller: controller,
          strings: strings,
          dateFmt: dateFmt,
        );
      },
    );
    if (requestId == null || !context.mounted || session.scopeRevision != revision) return;
    final unit = session.activeUnit;
    if (unit?.unitId == activeUnitId && unit!.permissions.contains('requests')) {
      onOpenLinkedServiceRequest(requestId);
    }
  }
}

class _NotificationCard extends StatelessWidget {
  const _NotificationCard({
    required this.item,
    required this.strings,
    required this.dateFmt,
    required this.busy,
    required this.onTap,
    this.onMarkRead,
    this.onAcknowledge,
  });

  final ResidentNotificationItem item;
  final AppStrings strings;
  final DateFormat dateFmt;
  final bool busy;
  final VoidCallback onTap;
  final VoidCallback? onMarkRead;
  final VoidCallback? onAcknowledge;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final highlightColor = item.requiresAck && !item.isAcknowledged
        ? theme.colorScheme.errorContainer.withValues(alpha: 0.35)
        : item.isUnread
        ? theme.colorScheme.primaryContainer.withValues(alpha: 0.25)
        : null;

    return Card(
      color: highlightColor,
      child: InkWell(
        borderRadius: BorderRadius.circular(16),
        onTap: onTap,
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              Wrap(
                spacing: 6,
                runSpacing: 6,
                children: <Widget>[
                  StatusPill(
                    label: item.isUnread ? strings.filterUnread : strings.readBadge,
                    tone: item.isUnread
                        ? BrandStatusTone.info
                        : BrandStatusTone.neutral,
                    compact: true,
                  ),
                  if (item.requiresAck)
                    StatusPill(
                      label: item.isAcknowledged
                          ? strings.acknowledgedBadge
                          : strings.mandatoryAckBadge,
                      tone: item.isAcknowledged
                          ? BrandStatusTone.emerald
                          : BrandStatusTone.danger,
                      icon: item.isAcknowledged
                          ? Icons.verified_outlined
                          : Icons.priority_high_rounded,
                      compact: true,
                    ),
                ],
              ),
              const SizedBox(height: 8),
              Text(
                item.title,
                style: theme.textTheme.titleSmall?.copyWith(fontWeight: FontWeight.w700),
              ),
              if (item.body.isNotEmpty) ...<Widget>[
                const SizedBox(height: 4),
                Text(
                  item.body,
                  maxLines: 3,
                  overflow: TextOverflow.ellipsis,
                  style: theme.textTheme.bodyMedium,
                ),
              ],
              const SizedBox(height: 8),
              Text(
                '${dateFmt.format(item.createdAt.toLocal())} · ${strings.correlationLabel(item.correlationId)}',
                style: theme.textTheme.bodySmall?.copyWith(
                  color: theme.colorScheme.onSurfaceVariant,
                ),
              ),
              if (onAcknowledge != null || onMarkRead != null) ...<Widget>[
                const SizedBox(height: 10),
                Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  children: <Widget>[
                    if (onAcknowledge != null)
                      FilledButton.icon(
                        onPressed: busy ? null : onAcknowledge,
                        icon: const Icon(Icons.verified_outlined, size: 18),
                        label: Text(strings.confirmAckButton),
                      ),
                    if (onMarkRead != null)
                      TextButton(
                        onPressed: busy ? null : onMarkRead,
                        child: Text(strings.markReadAction),
                      ),
                  ],
                ),
              ],
            ],
          ),
        ),
      ),
    );
  }
}

class _NotificationDetailSheet extends StatefulWidget {
  const _NotificationDetailSheet({
    required this.initialItem,
    required this.activeUnitId,
    required this.controller,
    required this.strings,
    required this.dateFmt,
  });

  final ResidentNotificationItem initialItem;
  final String activeUnitId;
  final NotificationsController controller;
  final AppStrings strings;
  final DateFormat dateFmt;

  @override
  State<_NotificationDetailSheet> createState() => _NotificationDetailSheetState();
}

class _NotificationDetailSheetState extends State<_NotificationDetailSheet> {
  late ResidentNotificationItem _item;
  bool _linkedUnavailable = false;
  bool _submitting = false;

  @override
  void initState() {
    super.initState();
    _item = widget.initialItem;
  }

  Future<void> _handleMarkRead() async {
    BrandHaptics.selection();
    setState(() => _submitting = true);
    final updated = await widget.controller.markRead(_item.id);
    if (!mounted) {
      return;
    }
    setState(() {
      if (updated != null) {
        _item = updated;
      }
      _submitting = false;
    });
  }

  Future<void> _handleAcknowledge() async {
    BrandHaptics.light();
    setState(() => _submitting = true);
    final ok = await widget.controller.acknowledge(_item.id);
    if (!mounted) {
      return;
    }
    setState(() {
      if (ok) {
        final now = DateTime.now().toUtc();
        _item = _item.copyWith(
          readAt: _item.readAt ?? now,
          acknowledgedAt: _item.acknowledgedAt ?? now,
        );
      }
      _submitting = false;
    });
  }

  void _handleOpenLinkedObject() {
    final linkedId = _item.linkedServiceRequestId;
    final linkedUnitId = _item.templateSnapshot['unit_id'] as String?;
    final inScope =
        linkedUnitId == null || linkedUnitId.isEmpty || linkedUnitId == widget.activeUnitId;
    final unit = context.read<SessionController>().activeUnit;
    if (linkedId != null &&
        inScope &&
        unit != null &&
        unit.unitId == widget.activeUnitId &&
        unit.permissions.contains('requests')) {
      Navigator.of(context).pop(linkedId);
      return;
    }
    setState(() {
      _linkedUnavailable = true;
    });
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final strings = widget.strings;
    final hasLink = _item.linkedServiceRequestId != null || _item.linkedResourceCode != null;

    return SafeArea(
      child: Padding(
        padding: const EdgeInsets.fromLTRB(20, 4, 20, 24),
        child: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: <Widget>[
              Text(
                strings.notificationDetailTitle,
                style: theme.textTheme.labelLarge?.copyWith(color: theme.colorScheme.primary),
              ),
              const SizedBox(height: 6),
              Text(
                _item.title,
                style: theme.textTheme.titleLarge?.copyWith(fontWeight: FontWeight.w700),
              ),
              const SizedBox(height: 10),
              Wrap(
                spacing: 6,
                runSpacing: 6,
                children: <Widget>[
                  StatusPill(
                    label: _item.isUnread ? strings.filterUnread : strings.readBadge,
                    tone: _item.isUnread
                        ? BrandStatusTone.info
                        : BrandStatusTone.neutral,
                    compact: true,
                  ),
                  if (_item.requiresAck)
                    StatusPill(
                      label: _item.isAcknowledged
                          ? strings.acknowledgedBadge
                          : strings.mandatoryAckBadge,
                      tone: _item.isAcknowledged
                          ? BrandStatusTone.emerald
                          : BrandStatusTone.danger,
                      icon: _item.isAcknowledged
                          ? Icons.verified_outlined
                          : Icons.priority_high_rounded,
                      compact: true,
                    ),
                ],
              ),
              if (_item.body.isNotEmpty) ...<Widget>[
                const SizedBox(height: 12),
                SelectableText(_item.body, style: theme.textTheme.bodyLarge?.copyWith(height: 1.5)),
              ],
              const SizedBox(height: 12),
              Text(
                '${widget.dateFmt.format(_item.createdAt.toLocal())} · ${strings.correlationLabel(_item.correlationId)}',
                style: theme.textTheme.bodySmall?.copyWith(
                  color: theme.colorScheme.onSurfaceVariant,
                ),
              ),
              if (_linkedUnavailable) ...<Widget>[
                const SizedBox(height: 12),
                Container(
                  padding: const EdgeInsets.all(12),
                  decoration: BoxDecoration(
                    color: theme.colorScheme.errorContainer.withValues(alpha: 0.45),
                    borderRadius: BorderRadius.circular(12),
                  ),
                  child: Text(strings.linkedObjectUnavailable),
                ),
              ],
              const SizedBox(height: 16),
              Wrap(
                spacing: 8,
                runSpacing: 8,
                children: <Widget>[
                  if (_item.requiresAck && !_item.isAcknowledged)
                    FilledButton.icon(
                      onPressed: _submitting ? null : _handleAcknowledge,
                      icon: const Icon(Icons.verified_outlined, size: 18),
                      label: Text(strings.confirmAckButton),
                    ),
                  if (_item.isUnread)
                    OutlinedButton(
                      onPressed: _submitting ? null : _handleMarkRead,
                      child: Text(strings.markReadAction),
                    ),
                  if (hasLink)
                    FilledButton.tonal(
                      onPressed: _submitting ? null : _handleOpenLinkedObject,
                      child: Text(strings.openLinkedRecordAction),
                    ),
                  TextButton(
                    onPressed: () => Navigator.of(context).pop(),
                    child: Text(strings.backToInboxAction),
                  ),
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }
}
