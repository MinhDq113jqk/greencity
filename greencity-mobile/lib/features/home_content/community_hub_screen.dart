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
import 'content_detail_screen.dart';
import 'content_models.dart';
import 'home_content_controller.dart';

class CommunityHubScreen extends StatefulWidget {
  const CommunityHubScreen({
    super.key,
    this.initialTab = 0,
  });

  final int initialTab;

  @override
  State<CommunityHubScreen> createState() => _CommunityHubScreenState();
}

class _CommunityHubScreenState extends State<CommunityHubScreen>
    with SingleTickerProviderStateMixin {
  late final TabController _tabController;
  String _publicationFilter = 'ALL';

  @override
  void initState() {
    super.initState();
    _tabController = TabController(
      length: 2,
      vsync: this,
      initialIndex: widget.initialTab.clamp(0, 1),
    );
  }

  @override
  void dispose() {
    _tabController.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final prefs = context.watch<DisplayPreferencesController>();
    final strings = AppStrings(prefs.language);

    return Scaffold(
      appBar: AppBar(
        title: Text(strings.communityHubTitle),
        bottom: TabBar(
          controller: _tabController,
          tabs: <Tab>[
            Tab(text: strings.communityTabPublications),
            Tab(text: strings.communityTabRecords),
          ],
        ),
      ),
      body: TabBarView(
        controller: _tabController,
        children: <Widget>[
          _PublicationsArchiveTab(
            selectedFilter: _publicationFilter,
            onFilterChanged: (value) {
              BrandHaptics.selection();
              setState(() {
                _publicationFilter = value;
              });
            },
          ),
          const _ResidentRecordsTab(),
        ],
      ),
    );
  }
}

class _PublicationsArchiveTab extends StatelessWidget {
  const _PublicationsArchiveTab({
    required this.selectedFilter,
    required this.onFilterChanged,
  });

  final String selectedFilter;
  final ValueChanged<String> onFilterChanged;

  @override
  Widget build(BuildContext context) {
    final session = context.watch<SessionController>();
    final content = context.watch<HomeContentController>();
    final prefs = context.watch<DisplayPreferencesController>();
    final strings = AppStrings(prefs.language);
    final unitId = session.activeUnit?.unitId ?? '';
    final scopeKey = '${session.user?.accountId ?? ''}:${session.scopeRevision}:$unitId';
    final dateFmt = DateFormat('dd/MM/yyyy');

    final filters = <(String, String)>[
      ('ALL', strings.filterAll),
      ('GUIDE', strings.filterGuides),
      ('MEETING', strings.filterMeetings),
      ('INTERACTIVE', strings.filterInteractive),
      ('ALERT', strings.filterAlerts),
    ];

    final filtered = content.allContent.where((item) {
      switch (selectedFilter) {
        case 'GUIDE':
          return item.isGuide;
        case 'MEETING':
          return item.isMeeting;
        case 'INTERACTIVE':
          return item.isInteractive;
        case 'ALERT':
          return item.isAlert;
        default:
          return true;
      }
    }).toList(growable: false);

    return RefreshIndicator(
      onRefresh: () => content.loadOverview(
        unitId: unitId,
        canReadDocuments:
            session.activeUnit?.permissions.contains('documents') ?? true,
      ),
      child: ListView(
        padding: const EdgeInsets.all(16),
        children: <Widget>[
          SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            child: Row(
              children: filters
                  .map(
                    (entry) => Padding(
                      padding: const EdgeInsets.only(right: 8),
                      child: FilterChip(
                        selected: selectedFilter == entry.$1,
                        label: Text(entry.$2),
                        onSelected: (_) => onFilterChanged(entry.$1),
                      ),
                    ),
                  )
                  .toList(growable: false),
            ),
          ),
          const SizedBox(height: 12),
          if (content.contentError != null) ...<Widget>[
            ErrorBannerWithCorrelation(
              error: content.contentError!,
              strings: strings,
            ),
            const SizedBox(height: 12),
          ],
          if (filtered.isEmpty)
            Card(
              child: IllustratedEmptyState(
                imageAsset: BrandAssets.emptyInbox,
                message: strings.noNewsForScope,
                imageSize: 132,
              ),
            )
          else
            for (final item in filtered) ...<Widget>[
              Card(
                child: InkWell(
                  borderRadius: BorderRadius.circular(18),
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
                    padding: const EdgeInsets.all(14),
                    child: Row(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: <Widget>[
                        if (item.hasCoverImage) ...<Widget>[
                          Hero(
                            tag: 'content-cover-${item.id}',
                            child: PrivateMemoryImage(
                              apiPath: '/portal/content/${item.id}/image',
                              scopeKey: scopeKey,
                              queryParameters: <String, String?>{'unit_id': unitId},
                              width: 84,
                              height: 68,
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
                                  StatusPill(
                                    label: strings.contentKindLabel(item.kind),
                                    tone: StatusPill.toneForCode(item.kind),
                                    compact: true,
                                  ),
                                  StatusPill(
                                    label: strings.contentStatusLabel(item.status),
                                    tone: StatusPill.toneForCode(item.status),
                                    compact: true,
                                  ),
                                  Text(
                                    dateFmt.format(item.publishAt.toLocal()),
                                    style: Theme.of(context).textTheme.labelSmall?.copyWith(
                                      color: Theme.of(context).colorScheme.onSurfaceVariant,
                                    ),
                                  ),
                                ],
                              ),
                              const SizedBox(height: 6),
                              Text(
                                item.title,
                                style: Theme.of(context)
                                    .textTheme
                                    .titleSmall
                                    ?.copyWith(fontWeight: FontWeight.w700),
                              ),
                              const SizedBox(height: 4),
                              Text(
                                item.body,
                                maxLines: 2,
                                overflow: TextOverflow.ellipsis,
                                style: Theme.of(context).textTheme.bodySmall?.copyWith(
                                  color: Theme.of(context).colorScheme.onSurfaceVariant,
                                ),
                              ),
                            ],
                          ),
                        ),
                        const Icon(Icons.chevron_right_rounded),
                      ],
                    ),
                  ),
                ),
              ),
              const SizedBox(height: 10),
            ],
        ],
      ),
    );
  }
}

class _ResidentRecordsTab extends StatelessWidget {
  const _ResidentRecordsTab();

  @override
  Widget build(BuildContext context) {
    final session = context.watch<SessionController>();
    final content = context.watch<HomeContentController>();
    final prefs = context.watch<DisplayPreferencesController>();
    final strings = AppStrings(prefs.language);
    final unitId = session.activeUnit?.unitId ?? '';

    return RefreshIndicator(
      onRefresh: () => unitId.isEmpty
          ? Future<void>.value()
          : content.loadResidentRecords(unitId: unitId),
      child: ListView(
        padding: const EdgeInsets.all(16),
        children: <Widget>[
          if (content.recordsError != null) ...<Widget>[
            ErrorBannerWithCorrelation(
              error: content.recordsError!,
              strings: strings,
            ),
            const SizedBox(height: 12),
          ],
          if (content.actionError != null) ...<Widget>[
            ErrorBannerWithCorrelation(
              error: content.actionError!,
              strings: strings,
              onDismiss: content.clearActionError,
            ),
            const SizedBox(height: 12),
          ],
          if (content.loadingRecords && content.residentRecords.isEmpty)
            const SkeletonCardList(count: 3)
          else if (content.residentRecords.isEmpty)
            Card(
              child: IllustratedEmptyState(
                imageAsset: BrandAssets.emptyRequests,
                message: strings.noResidentRecords,
                imageSize: 132,
              ),
            )
          else
            for (final record in content.residentRecords) ...<Widget>[
              _ResidentRecordCard(
                record: record,
                unitId: unitId,
                strings: strings,
              ),
              const SizedBox(height: 10),
            ],
        ],
      ),
    );
  }
}

class _ViolationEvidence extends StatefulWidget {
  const _ViolationEvidence({super.key, required this.record, required this.strings});
  final ResidentOperationRecord record;
  final AppStrings strings;

  @override
  State<_ViolationEvidence> createState() => _ViolationEvidenceState();
}

class _ViolationEvidenceState extends State<_ViolationEvidence> with WidgetsBindingObserver {
  Future<List<String>>? _photos;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state != AppLifecycleState.resumed && _photos != null) {
      setState(() => _photos = null);
    }
  }

  @override
  Widget build(BuildContext context) {
    final english = widget.strings.isEnglish;
    final content = context.read<HomeContentController>();
    final session = context.watch<SessionController>();
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      TextButton.icon(
        icon: const Icon(Icons.photo_library_outlined),
        label: Text(_photos == null
            ? (english ? 'View published photos' : 'Xem ảnh đã công bố')
            : (english ? 'Hide photos' : 'Ẩn ảnh')),
        onPressed: () => setState(() {
          _photos = _photos == null ? content.violationPhotoPaths(widget.record) : null;
        }),
      ),
      if (_photos != null)
        FutureBuilder<List<String>>(
          future: _photos,
          builder: (context, result) {
            if (result.hasError) {
              return Text(english ? 'Cannot load photos. Reopen to retry.' : 'Không tải được ảnh. Hãy đóng và mở lại.');
            }
            if (!result.hasData) return const LinearProgressIndicator();
            if (result.data!.isEmpty) return Text(english ? 'No published photos.' : 'Chưa có ảnh được công bố.');
            return Column(children: [
              for (final path in result.data!)
                Padding(
                  padding: const EdgeInsets.only(bottom: 8),
                  child: PrivateMemoryImage(
                    apiPath: path,
                    cacheInVault: false,
                    fit: BoxFit.contain,
                    semanticLabel: english ? 'Violation evidence' : 'Ảnh biên bản vi phạm',
                    scopeKey: '${session.user?.accountId}:${session.scopeRevision}:${widget.record.id}',
                  ),
                ),
            ]);
          },
        ),
    ]);
  }
}

class _ResidentRecordCard extends StatelessWidget {
  const _ResidentRecordCard({
    required this.record,
    required this.unitId,
    required this.strings,
  });

  final ResidentOperationRecord record;
  final String unitId;
  final AppStrings strings;

  @override
  Widget build(BuildContext context) {
    final content = context.watch<HomeContentController>();
    final theme = Theme.of(context);
    final brand = BrandPalette.of(context);

    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                FeatureIconBadge(
                  icon: Icons.assignment_outlined,
                  tint: brand.riverBlue,
                  size: 40,
                  iconSize: 20,
                  borderRadius: 12,
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: <Widget>[
                      Wrap(
                        spacing: 6,
                        runSpacing: 6,
                        children: <Widget>[
                          StatusPill(
                            label: strings.operationRecordKindLabel(record.kind),
                            tone: StatusPill.toneForCode(record.kind),
                            compact: true,
                          ),
                          StatusPill(
                            label: strings.operationRecordStatusLabel(record.status),
                            tone: StatusPill.toneForCode(record.status),
                            compact: true,
                          ),
                        ],
                      ),
                      const SizedBox(height: 8),
                      Text(
                        record.title,
                        style: theme.textTheme.titleMedium?.copyWith(
                          fontWeight: FontWeight.w700,
                        ),
                      ),
                    ],
                  ),
                ),
              ],
            ),
            if (record.isViolation)
              _ViolationEvidence(
                key: ValueKey((context.watch<SessionController>().scopeRevision, unitId, record)),
                record: record,
                strings: strings,
              ),
            if (record.canHostConfirm || record.canExplainOrAppeal) ...<Widget>[
              const SizedBox(height: 12),
              Wrap(
                spacing: 8,
                runSpacing: 8,
                children: <Widget>[
                  if (record.canHostConfirm)
                    FilledButton(
                      onPressed: content.submittingAction
                          ? null
                          : () => _openActionDialog(
                                context,
                                action: 'HOST_CONFIRM',
                                title: strings.hostConfirmAction,
                              ),
                      child: Text(strings.hostConfirmAction),
                    ),
                  if (record.canExplainOrAppeal) ...<Widget>[
                    FilledButton.tonal(
                      onPressed: content.submittingAction
                          ? null
                          : () => _openActionDialog(
                                context,
                                action: 'EXPLAIN',
                                title: strings.explainViolationAction,
                              ),
                      child: Text(strings.explainViolationAction),
                    ),
                    OutlinedButton(
                      onPressed: content.submittingAction
                          ? null
                          : () => _openActionDialog(
                                context,
                                action: 'APPEAL',
                                title: strings.appealViolationAction,
                              ),
                      child: Text(strings.appealViolationAction),
                    ),
                  ],
                ],
              ),
            ],
          ],
        ),
      ),
    );
  }

  Future<void> _openActionDialog(
    BuildContext context, {
    required String action,
    required String title,
  }) async {
    final reasonController = TextEditingController();
    final formKey = GlobalKey<FormState>();
    final controller = context.read<HomeContentController>();

    await showDialog<void>(
      context: context,
      builder: (dialogContext) {
        return AlertDialog(
          title: Text(title),
          content: Form(
            key: formKey,
            child: TextFormField(
              controller: reasonController,
              maxLines: 3,
              decoration: InputDecoration(
                labelText: strings.actionReasonLabel,
              ),
              validator: (value) {
                if (value == null || value.trim().length < 3) {
                  return strings.actionReasonLabel;
                }
                return null;
              },
            ),
          ),
          actions: <Widget>[
            TextButton(
              onPressed: () => Navigator.of(dialogContext).pop(),
              child: Text(strings.dismissButton),
            ),
            FilledButton(
              onPressed: () async {
                if (!formKey.currentState!.validate()) {
                  return;
                }
                final ok = await controller.submitResidentRecordAction(
                  recordId: record.id,
                  unitId: unitId,
                  action: action,
                  expectedVersion: record.version,
                  reason: reasonController.text,
                );
                if (ok && dialogContext.mounted) {
                  BrandHaptics.light();
                  Navigator.of(dialogContext).pop();
                }
              },
              child: Text(strings.confirmActionButton),
            ),
          ],
        );
      },
    );

    reasonController.dispose();
  }
}
