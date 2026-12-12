import 'dart:async';

import 'package:intl/intl.dart';
import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../../app/theme/app_theme.dart';
import '../../core/auth/session_controller.dart';
import '../../core/i18n/app_strings.dart';
import '../../core/network/api_error.dart';
import '../../core/security/private_memory_image.dart';
import '../../core/storage/local_stores.dart';
import '../../core/widgets/brand_widgets.dart';
import '../../core/widgets/status_widgets.dart';
import '../assistant/translation_widgets.dart';
import 'content_models.dart';
import 'home_content_controller.dart';

class ContentDetailScreen extends StatefulWidget {
  const ContentDetailScreen({
    super.key,
    required this.item,
    required this.unitId,
    required this.scopeKey,
  });

  final PortalContentItem item;
  final String unitId;
  final String scopeKey;

  @override
  State<ContentDetailScreen> createState() => _ContentDetailScreenState();
}

class _ContentDetailScreenState extends State<ContentDetailScreen> {
  final TextEditingController _commentController = TextEditingController();
  List<PortalContentItem>? _versionChain;
  CommunityResultsSummary? _responses;
  bool _loadingDetails = false;
  ApiError? _detailsError;
  String? _selectedOption;
  int _eventQuantity = 1;
  bool _submittedNotice = false;

  @override
  void initState() {
    super.initState();
    if (widget.item.kind == 'EVENT') {
      _selectedOption = 'ATTENDING';
    } else if (widget.item.responseOptions.isNotEmpty) {
      _selectedOption = widget.item.responseOptions.first;
    }
    unawaited(_loadExtraDetails());
  }

  @override
  void dispose() {
    _commentController.dispose();
    super.dispose();
  }

  Future<void> _loadExtraDetails() async {
    setState(() {
      _loadingDetails = true;
      _detailsError = null;
    });
    final controller = context.read<HomeContentController>();
    try {
      final chainFuture = controller.fetchVersionChain(
        contentId: widget.item.id,
        unitId: widget.unitId,
      );
      final responsesFuture = widget.item.isInteractive
          ? controller.fetchCommunityResponses(
              contentId: widget.item.id,
              unitId: widget.unitId,
            )
          : Future<CommunityResultsSummary?>.value(null);
      final results = await Future.wait<Object?>(<Future<Object?>>[
        chainFuture,
        responsesFuture,
      ]);
      if (!mounted) {
        return;
      }
      setState(() {
        _versionChain = results[0] as List<PortalContentItem>?;
        _responses = results[1] as CommunityResultsSummary?;
        _loadingDetails = false;
      });
    } on ApiError catch (error) {
      if (!mounted) {
        return;
      }
      setState(() {
        _detailsError = error;
        _loadingDetails = false;
      });
    }
  }

  Future<void> _submitCommunityResponse() async {
    final answer = _selectedOption;
    if (answer == null || answer.isEmpty) {
      return;
    }
    final controller = context.read<HomeContentController>();
    final ok = await controller.submitCommunityResponse(
      contentId: widget.item.id,
      unitId: widget.unitId,
      answer: answer,
      quantity: widget.item.kind == 'EVENT' ? _eventQuantity : 1,
      surveyComment: widget.item.kind == 'SURVEY' ? _commentController.text : null,
    );
    if (ok && mounted) {
      BrandHaptics.light();
      setState(() {
        _submittedNotice = true;
      });
      await _loadExtraDetails();
    }
  }

  @override
  Widget build(BuildContext context) {
    final prefs = context.watch<DisplayPreferencesController>();
    final contentController = context.watch<HomeContentController>();
    final session = context.watch<SessionController>();
    final strings = AppStrings(prefs.language);
    final theme = Theme.of(context);
    final brand = BrandPalette.of(context);
    final item = widget.item;
    final dateFmt = DateFormat('dd/MM/yyyy HH:mm');
    final isOwner = session.activeUnit?.isOwner ?? false;

    return Scaffold(
      appBar: AppBar(
        title: Text(strings.contentKindLabel(item.kind)),
      ),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: <Widget>[
            Card(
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
                          label: strings.contentKindLabel(item.kind),
                          tone: StatusPill.toneForCode(item.kind),
                          compact: true,
                        ),
                        StatusPill(
                          label: strings.contentStatusLabel(item.status),
                          tone: StatusPill.toneForCode(item.status),
                          compact: true,
                        ),
                        StatusPill(
                          label: 'v${item.version}',
                          tone: BrandStatusTone.neutral,
                          compact: true,
                        ),
                      ],
                    ),
                    const SizedBox(height: 12),
                    Text(
                      item.title,
                      style: theme.textTheme.headlineSmall?.copyWith(
                        fontWeight: FontWeight.w800,
                        letterSpacing: -0.3,
                      ),
                    ),
                    const SizedBox(height: 8),
                    Row(
                      children: <Widget>[
                        Icon(
                          Icons.schedule_outlined,
                          size: 15,
                          color: theme.colorScheme.onSurfaceVariant,
                        ),
                        const SizedBox(width: 6),
                        Expanded(
                          child: Text(
                            _scheduleSummary(item, dateFmt),
                            style: theme.textTheme.bodySmall?.copyWith(
                              color: theme.colorScheme.onSurfaceVariant,
                              fontWeight: FontWeight.w600,
                            ),
                          ),
                        ),
                      ],
                    ),
                    if (item.hasCoverImage) ...<Widget>[
                      const SizedBox(height: 16),
                      InkWell(
                        borderRadius: BorderRadius.circular(14),
                        onTap: () {
                          BrandHaptics.selection();
                          unawaited(
                            FullscreenMemoryImageViewer.open(
                              context,
                              title: item.title,
                              child: PrivateMemoryImage(
                                apiPath: '/portal/content/${item.id}/image',
                                scopeKey: widget.scopeKey,
                                queryParameters: <String, String?>{
                                  'unit_id': widget.unitId,
                                },
                                fit: BoxFit.contain,
                                borderRadius: 0,
                                semanticLabel: item.imageAlt ?? item.title,
                              ),
                            ),
                          );
                        },
                        child: Stack(
                          children: <Widget>[
                            Hero(
                              tag: 'content-cover-${item.id}',
                              child: PrivateMemoryImage(
                                apiPath: '/portal/content/${item.id}/image',
                                scopeKey: widget.scopeKey,
                                queryParameters: <String, String?>{
                                  'unit_id': widget.unitId,
                                },
                                borderRadius: 14,
                                semanticLabel: item.imageAlt ?? item.title,
                              ),
                            ),
                            Positioned(
                              right: 8,
                              bottom: 8,
                              child: Container(
                                padding: const EdgeInsets.symmetric(
                                  horizontal: 8,
                                  vertical: 5,
                                ),
                                decoration: BoxDecoration(
                                  color: Colors.black.withValues(alpha: 0.58),
                                  borderRadius: BorderRadius.circular(999),
                                ),
                                child: const Icon(
                                  Icons.zoom_in_rounded,
                                  size: 16,
                                  color: Colors.white,
                                ),
                              ),
                            ),
                          ],
                        ),
                      ),
                    ],
                    const SizedBox(height: 16),
                    SelectableText(
                      item.body,
                      style: theme.textTheme.bodyLarge?.copyWith(height: 1.55),
                    ),
                    const SizedBox(height: 8),
                    RecordTranslationStrip(
                      resourceType: 'PORTAL_CONTENT',
                      resourceId: item.id,
                      unitId: widget.unitId,
                    ),
                  ],
                ),
              ),
            ),
            if (item.minutes != null) ...<Widget>[
              const SizedBox(height: 14),
              _buildMinutesCard(brand, theme, strings, item.minutes!),
            ],
            if (item.isInteractive) ...<Widget>[
              const SizedBox(height: 14),
              _buildCommunityInteractionCard(
                brand: brand,
                theme: theme,
                strings: strings,
                item: item,
                controller: contentController,
                isOwner: isOwner,
              ),
            ],
            if (_detailsError != null) ...<Widget>[
              const SizedBox(height: 14),
              ErrorBannerWithCorrelation(
                error: _detailsError!,
                strings: strings,
              ),
            ],
            if (_loadingDetails) ...<Widget>[
              const SizedBox(height: 14),
              const SkeletonCardList(count: 1),
            ] else if (_versionChain != null && _versionChain!.length > 1) ...<Widget>[
              const SizedBox(height: 14),
              _buildVersionChainCard(brand, theme, strings, dateFmt, _versionChain!),
            ],
          ],
        ),
      ),
    );
  }

  Widget _buildMinutesCard(
    BrandPalette brand,
    ThemeData theme,
    AppStrings strings,
    Map<String, dynamic> minutes,
  ) {
    final summary = (minutes['summary'] as String?) ?? '';
    final decisions = (minutes['decisions'] as List<dynamic>? ?? const <dynamic>[])
        .whereType<Map<String, dynamic>>()
        .toList(growable: false);

    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            SectionHeaderRow(
              icon: Icons.summarize_outlined,
              title: strings.meetingMinutesTitle,
              tint: brand.riverBlue,
            ),
            if (summary.isNotEmpty) ...<Widget>[
              const SizedBox(height: 10),
              Text(summary),
            ],
            for (final decision in decisions) ...<Widget>[
              const Divider(height: 20),
              Text(
                (decision['title'] as String?) ?? '',
                style: theme.textTheme.bodyMedium?.copyWith(
                  fontWeight: FontWeight.w600,
                ),
              ),
              if (decision['due_at'] is String)
                Text(
                  decision['due_at'] as String,
                  style: theme.textTheme.bodySmall,
                ),
            ],
          ],
        ),
      ),
    );
  }

  Widget _buildCommunityInteractionCard({
    required BrandPalette brand,
    required ThemeData theme,
    required AppStrings strings,
    required PortalContentItem item,
    required HomeContentController controller,
    required bool isOwner,
  }) {
    final existing = _responses?.items ?? const <CommunityResponseItem>[];
    final hasResponded = existing.isNotEmpty;
    final canVote = item.kind != 'VOTE' || (isOwner && item.hasConfirmedVoteRule);
    final isOpen = item.status == 'PUBLISHED';

    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: <Widget>[
            SectionHeaderRow(
              icon: Icons.how_to_vote_outlined,
              title: strings.communityResponseTitle,
              tint: brand.violetAccent,
            ),
            const SizedBox(height: 12),
            if (controller.actionError != null) ...<Widget>[
              ErrorBannerWithCorrelation(
                error: controller.actionError!,
                strings: strings,
                onDismiss: controller.clearActionError,
              ),
              const SizedBox(height: 12),
            ],
            if (_submittedNotice || hasResponded) ...<Widget>[
              Container(
                padding: const EdgeInsets.all(12),
                decoration: BoxDecoration(
                  color: theme.colorScheme.secondaryContainer,
                  borderRadius: BorderRadius.circular(12),
                ),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    Text(
                      strings.responseRecordedNotice,
                      style: theme.textTheme.bodyMedium?.copyWith(
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                    if (existing.isNotEmpty) ...<Widget>[
                      const SizedBox(height: 4),
                      Text('${existing.first.answer} (${existing.first.quantity})'),
                      if (existing.first.surveyComment != null &&
                          existing.first.surveyComment!.isNotEmpty)
                        Text(existing.first.surveyComment!),
                    ],
                  ],
                ),
              ),
            ] else if (!isOpen) ...<Widget>[
              Text(strings.contentStatusLabel(item.status)),
            ] else if (!canVote) ...<Widget>[
              Text(strings.voteOwnerOnlyNotice),
            ] else ...<Widget>[
              if (item.kind == 'EVENT') ...<Widget>[
                Row(
                  children: <Widget>[
                    Expanded(child: Text(strings.eventQuantityLabel)),
                    IconButton(
                      onPressed: _eventQuantity > 1
                          ? () => setState(() => _eventQuantity -= 1)
                          : null,
                      icon: const Icon(Icons.remove_circle_outline),
                    ),
                    Text('$_eventQuantity', style: theme.textTheme.titleMedium),
                    IconButton(
                      onPressed: _eventQuantity < 10
                          ? () => setState(() => _eventQuantity += 1)
                          : null,
                      icon: const Icon(Icons.add_circle_outline),
                    ),
                  ],
                ),
              ] else ...<Widget>[
                RadioGroup<String>(
                  groupValue: _selectedOption,
                  onChanged: (selected) {
                    setState(() {
                      _selectedOption = selected;
                    });
                  },
                  child: Column(
                    children: item.responseOptions
                        .map(
                          (option) => RadioListTile<String>(
                            contentPadding: EdgeInsets.zero,
                            value: option,
                            title: Text(option),
                          ),
                        )
                        .toList(growable: false),
                  ),
                ),
                if (item.kind == 'SURVEY') ...<Widget>[
                  const SizedBox(height: 8),
                  TextField(
                    controller: _commentController,
                    maxLines: 3,
                    decoration: InputDecoration(
                      labelText: strings.surveyCommentLabel,
                    ),
                  ),
                ],
              ],
              const SizedBox(height: 12),
              FilledButton(
                onPressed: controller.submittingAction ? null : _submitCommunityResponse,
                child: Text(strings.submitResponseButton),
              ),
            ],
          ],
        ),
      ),
    );
  }

  Widget _buildVersionChainCard(
    BrandPalette brand,
    ThemeData theme,
    AppStrings strings,
    DateFormat dateFmt,
    List<PortalContentItem> chain,
  ) {
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            SectionHeaderRow(
              icon: Icons.history_outlined,
              title: strings.versionChainTitle,
              tint: brand.canopy,
            ),
            const SizedBox(height: 8),
            for (final rev in chain) ...<Widget>[
              ListTile(
                contentPadding: EdgeInsets.zero,
                title: Text('${rev.title} (v${rev.version})'),
                subtitle: Text(
                  '${strings.contentStatusLabel(rev.status)} · ${dateFmt.format(rev.publishAt.toLocal())}',
                ),
                trailing: rev.id == widget.item.id
                    ? Icon(Icons.check_circle, color: theme.colorScheme.primary)
                    : null,
              ),
            ],
          ],
        ),
      ),
    );
  }

  String _scheduleSummary(PortalContentItem item, DateFormat fmt) {
    if (item.startsAt != null && item.endsAt != null) {
      return '${fmt.format(item.startsAt!.toLocal())} → ${fmt.format(item.endsAt!.toLocal())}';
    }
    if (item.startsAt != null) {
      return fmt.format(item.startsAt!.toLocal());
    }
    return fmt.format(item.publishAt.toLocal());
  }
}
