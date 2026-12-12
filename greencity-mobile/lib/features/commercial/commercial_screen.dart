import 'dart:async';

import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../../app/theme/app_theme.dart';
import '../../core/auth/session_controller.dart';
import '../../core/i18n/app_strings.dart';
import '../../core/storage/local_stores.dart';
import '../../core/theme/brand_assets.dart';
import '../../core/widgets/brand_widgets.dart';
import '../../core/widgets/status_widgets.dart';
import '../assistant/translation_widgets.dart';
import '../service_requests/service_requests_screen.dart';
import 'commercial_controller.dart';
import 'commercial_models.dart';

class CommercialScreen extends StatefulWidget {
  const CommercialScreen({super.key});

  @override
  State<CommercialScreen> createState() => _CommercialScreenState();
}

class _CommercialScreenState extends State<CommercialScreen>
    with SingleTickerProviderStateMixin {
  late final TabController _tabController;
  final TextEditingController _searchController = TextEditingController();

  @override
  void initState() {
    super.initState();
    _tabController = TabController(length: 2, vsync: this);
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) {
        return;
      }
      final unit = context.read<SessionController>().activeUnit;
      if (unit != null) {
        final controller = context.read<CommercialController>();
        unawaited(controller.loadDirectory(unitId: unit.unitId));
        unawaited(controller.loadProposals(unitId: unit.unitId));
      }
    });
  }

  @override
  void dispose() {
    _tabController.dispose();
    _searchController.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final session = context.watch<SessionController>();
    final controller = context.watch<CommercialController>();
    final prefs = context.watch<DisplayPreferencesController>();
    final strings = AppStrings(prefs.language);
    final unit = session.activeUnit;
    final canUseRequests = unit?.permissions.contains('requests') ?? false;

    return Scaffold(
      appBar: AppBar(
        title: Text(strings.commercialTitle),
        bottom: TabBar(
          controller: _tabController,
          tabs: <Tab>[
            Tab(text: strings.shopsDirectoryTab),
            Tab(text: strings.amenityProposalsTab),
          ],
        ),
      ),
      body: unit == null
          ? Center(child: Text(strings.noUnitsAssigned))
          : Column(
              children: <Widget>[
                if (controller.lastError != null)
                  Padding(
                    padding: const EdgeInsets.fromLTRB(16, 12, 16, 0),
                    child: ErrorBannerWithCorrelation(
                      error: controller.lastError!,
                      strings: strings,
                      onDismiss: controller.clearFeedback,
                    ),
                  ),
                if (controller.statusMessage != null)
                  Padding(
                    padding: const EdgeInsets.fromLTRB(16, 12, 16, 0),
                    child: Container(
                      width: double.infinity,
                      padding: const EdgeInsets.all(12),
                      decoration: BoxDecoration(
                        color: Theme.of(context).colorScheme.secondaryContainer,
                        borderRadius: BorderRadius.circular(12),
                      ),
                      child: Text(controller.statusMessage!),
                    ),
                  ),
                Expanded(
                  child: TabBarView(
                    controller: _tabController,
                    children: <Widget>[
                      _buildDirectoryTab(
                        context,
                        controller,
                        strings,
                        unit.unitId,
                        canUseRequests,
                      ),
                      _buildProposalsTab(
                        context,
                        controller,
                        strings,
                        unit.unitId,
                      ),
                    ],
                  ),
                ),
              ],
            ),
    );
  }

  (IconData, Color) _categoryVisual(String category, BrandPalette brand) {
    final upper = category.trim().toUpperCase();
    if (upper.contains('GROCER') ||
        upper.contains('MART') ||
        upper.contains('SUPER') ||
        upper.contains('CONVEN')) {
      return (Icons.shopping_basket_outlined, brand.emerald);
    }
    if (upper.contains('CAFE') ||
        upper.contains('FOOD') ||
        upper.contains('FNB') ||
        upper.contains('DINING') ||
        upper.contains('RESTAUR')) {
      return (Icons.local_cafe_outlined, brand.sunGold);
    }
    if (upper.contains('PHARM') ||
        upper.contains('HEALTH') ||
        upper.contains('CLINIC') ||
        upper.contains('MED')) {
      return (Icons.local_pharmacy_outlined, brand.coralAlert);
    }
    if (upper.contains('GYM') ||
        upper.contains('FIT') ||
        upper.contains('SPORT') ||
        upper.contains('WELL')) {
      return (Icons.fitness_center_outlined, brand.riverBlue);
    }
    if (upper.contains('LAUNDRY') ||
        upper.contains('CLEAN') ||
        upper.contains('SERV') ||
        upper.contains('BEAUTY')) {
      return (Icons.local_laundry_service_outlined, brand.violetAccent);
    }
    return (Icons.storefront_outlined, brand.canopy);
  }

  Widget _buildDirectoryTab(
    BuildContext context,
    CommercialController controller,
    AppStrings strings,
    String unitId,
    bool canUseRequests,
  ) {
    final brand = BrandPalette.of(context);
    return RefreshIndicator(
      onRefresh: () => controller.loadDirectory(unitId: unitId),
      child: ListView(
        padding: const EdgeInsets.all(16),
        children: <Widget>[
          Row(
            children: <Widget>[
              Expanded(
                child: TextField(
                  controller: _searchController,
                  decoration: InputDecoration(
                    hintText: strings.shopsDirectoryTab,
                    prefixIcon: const Icon(Icons.search),
                  ),
                  textInputAction: TextInputAction.search,
                  onSubmitted: (value) {
                    unawaited(
                      controller.loadDirectory(
                        unitId: unitId,
                        category: controller.selectedCategory,
                        query: value,
                        updateFilters: true,
                      ),
                    );
                  },
                ),
              ),
              const SizedBox(width: 8),
              FilledButton.tonal(
                onPressed: controller.loadingDirectory
                    ? null
                    : () {
                        BrandHaptics.selection();
                        unawaited(
                          controller.loadDirectory(
                            unitId: unitId,
                            category: controller.selectedCategory,
                            query: _searchController.text,
                            updateFilters: true,
                          ),
                        );
                      },
                child: const Icon(Icons.search),
              ),
            ],
          ),
          const SizedBox(height: 10),
          SizedBox(
            height: 40,
            child: ListView(
              scrollDirection: Axis.horizontal,
              children: <Widget>[
                Padding(
                  padding: const EdgeInsets.only(right: 8),
                  child: ChoiceChip(
                    label: Text(strings.filterAll),
                    selected: controller.selectedCategory == null,
                    onSelected: (_) {
                      BrandHaptics.selection();
                      unawaited(
                        controller.loadDirectory(
                          unitId: unitId,
                          category: null,
                          query: _searchController.text,
                          updateFilters: true,
                        ),
                      );
                    },
                  ),
                ),
                ...CommercialController.categories.map(
                  (category) => Padding(
                    padding: const EdgeInsets.only(right: 8),
                    child: ChoiceChip(
                      label: Text(strings.commercialCategoryLabel(category)),
                      selected: controller.selectedCategory == category,
                      onSelected: (_) {
                        BrandHaptics.selection();
                        unawaited(
                          controller.loadDirectory(
                            unitId: unitId,
                            category: category,
                            query: _searchController.text,
                            updateFilters: true,
                          ),
                        );
                      },
                    ),
                  ),
                ),
              ],
            ),
          ),
          if (controller.loadingDirectory)
            const Padding(
              padding: EdgeInsets.only(top: 12),
              child: SkeletonCardList(count: 3),
            )
          else ...<Widget>[
            if (controller.recommendations.isNotEmpty) ...<Widget>[
              const SizedBox(height: 16),
              SectionHeaderRow(
                icon: Icons.auto_awesome_outlined,
                title: strings.recommendedShopsTitle,
                tint: brand.sunGold,
              ),
              const SizedBox(height: 10),
              ...controller.recommendations.map(
                (business) => _buildBusinessCard(
                  context,
                  business,
                  strings,
                  canUseRequests,
                  highlighted: true,
                ),
              ),
            ],
            const SizedBox(height: 16),
            SectionHeaderRow(
              icon: Icons.storefront_outlined,
              title: strings.shopsDirectoryTab,
              tint: brand.canopy,
            ),
            const SizedBox(height: 10),
            if (controller.businesses.isEmpty)
              Card(
                child: IllustratedEmptyState(
                  imageAsset: BrandAssets.emptyBookings,
                  message: strings.isEnglish
                      ? 'No shops found.'
                      : 'Chưa có cửa hàng phù hợp.',
                  imageSize: 132,
                ),
              )
            else
              ...controller.businesses.map(
                (business) => _buildBusinessCard(
                  context,
                  business,
                  strings,
                  canUseRequests,
                  highlighted: false,
                ),
              ),
          ],
        ],
      ),
    );
  }

  Widget _buildBusinessCard(
    BuildContext context,
    CommercialBusinessItem business,
    AppStrings strings,
    bool canUseRequests, {
    required bool highlighted,
  }) {
    final theme = Theme.of(context);
    final brand = BrandPalette.of(context);
    final (icon, tint) = _categoryVisual(business.category, brand);
    return Card(
      margin: const EdgeInsets.only(bottom: 12),
      color: highlighted ? brand.surfaceSoft : null,
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                FeatureIconBadge(icon: icon, tint: tint),
                const SizedBox(width: 12),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: <Widget>[
                      Text(
                        business.brandName,
                        style: theme.textTheme.titleMedium?.copyWith(
                          fontWeight: FontWeight.w700,
                        ),
                      ),
                      const SizedBox(height: 4),
                      Wrap(
                        spacing: 6,
                        runSpacing: 4,
                        children: <Widget>[
                          StatusPill(
                            label: strings.commercialCategoryLabel(business.category),
                            tone: BrandStatusTone.info,
                            compact: true,
                          ),
                          if (business.openState.isNotEmpty)
                            StatusPill(
                              label: business.openState,
                              tone: StatusPill.toneForCode(business.openState),
                              compact: true,
                            ),
                        ],
                      ),
                    ],
                  ),
                ),
              ],
            ),
            if (business.locationLabel.isNotEmpty) ...<Widget>[
              const SizedBox(height: 8),
              Row(
                children: <Widget>[
                  Icon(
                    Icons.location_on_outlined,
                    size: 15,
                    color: theme.colorScheme.onSurfaceVariant,
                  ),
                  const SizedBox(width: 4),
                  Expanded(
                    child: Text(
                      business.locationLabel,
                      style: theme.textTheme.bodySmall?.copyWith(
                        color: theme.colorScheme.onSurfaceVariant,
                      ),
                    ),
                  ),
                ],
              ),
            ],
            if (business.todayHours.isNotEmpty) ...<Widget>[
              const SizedBox(height: 4),
              Row(
                children: <Widget>[
                  Icon(
                    Icons.schedule_outlined,
                    size: 15,
                    color: theme.colorScheme.onSurfaceVariant,
                  ),
                  const SizedBox(width: 4),
                  Expanded(
                    child: Text(
                      business.todayHours,
                      style: theme.textTheme.bodySmall,
                    ),
                  ),
                ],
              ),
            ],
            if (business.description.isNotEmpty) ...<Widget>[
              const SizedBox(height: 8),
              Text(business.description),
            ],
            if (business.verifiedBadge ||
                business.recommendationReasons.isNotEmpty) ...<Widget>[
              const SizedBox(height: 8),
              Wrap(
                spacing: 6,
                runSpacing: 6,
                children: <Widget>[
                  if (business.verifiedBadge)
                    StatusPill(
                      label: strings.verifiedBusinessBadge,
                      tone: BrandStatusTone.emerald,
                      icon: Icons.verified_outlined,
                      compact: true,
                    ),
                  ...business.recommendationReasons.map(
                    (reason) => StatusPill(
                      label: reason,
                      tone: BrandStatusTone.warning,
                      compact: true,
                    ),
                  ),
                ],
              ),
            ],
            if (business.residentPerk.isNotEmpty) ...<Widget>[
              const SizedBox(height: 10),
              Container(
                width: double.infinity,
                padding: const EdgeInsets.all(10),
                decoration: BoxDecoration(
                  color: brand.canopy.withValues(alpha: 0.12),
                  borderRadius: BorderRadius.circular(12),
                  border: Border.all(color: brand.canopy.withValues(alpha: 0.28)),
                ),
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    Icon(
                      Icons.local_offer_outlined,
                      size: 16,
                      color: brand.canopy,
                    ),
                    const SizedBox(width: 8),
                    Expanded(child: Text(business.residentPerk)),
                  ],
                ),
              ),
            ],
            if (business.hotline.isNotEmpty ||
                business.wayfindingNote.isNotEmpty) ...<Widget>[
              const SizedBox(height: 8),
              Text(
                <String>[
                  if (business.hotline.isNotEmpty) business.hotline,
                  if (business.wayfindingNote.isNotEmpty)
                    business.wayfindingNote,
                ].join(' · '),
                style: theme.textTheme.bodySmall?.copyWith(
                  color: theme.colorScheme.onSurfaceVariant,
                ),
              ),
            ],
            if (canUseRequests) ...<Widget>[
              const SizedBox(height: 10),
              Align(
                alignment: Alignment.centerRight,
                child: OutlinedButton.icon(
                  onPressed: () => _reportBusiness(context, business, strings),
                  icon: const Icon(Icons.report_problem_outlined, size: 18),
                  label: Text(strings.reportShopAction),
                ),
              ),
            ],
            RecordTranslationStrip(
              resourceType: 'COMMERCIAL_BUSINESS',
              resourceId: business.id,
            ),
          ],
        ),
      ),
    );
  }

  void _reportBusiness(
    BuildContext context,
    CommercialBusinessItem business,
    AppStrings strings,
  ) {
    final title = strings.isEnglish
        ? 'Shop issue: ${business.brandName} (${business.code})'
        : 'Phản ánh cửa hàng: ${business.brandName} (${business.code})';
    final description = strings.isEnglish
        ? 'Shop: ${business.brandName} (${business.locationLabel}). Details: '
        : 'Cửa hàng: ${business.brandName} (${business.locationLabel}). Nội dung phản ánh: ';
    Navigator.of(context).push(
      MaterialPageRoute<void>(
        builder: (_) => ServiceRequestsScreen(
          initialCreateTitle: title,
          initialCreateDescription: description,
        ),
      ),
    );
  }

  Widget _buildProposalsTab(
    BuildContext context,
    CommercialController controller,
    AppStrings strings,
    String unitId,
  ) {
    final theme = Theme.of(context);
    final brand = BrandPalette.of(context);
    return RefreshIndicator(
      onRefresh: () => controller.loadProposals(unitId: unitId),
      child: ListView(
        padding: const EdgeInsets.all(16),
        children: <Widget>[
          FilledButton.icon(
            onPressed: controller.submitting
                ? null
                : () => _openCreateProposalSheet(
                      context,
                      controller,
                      strings,
                      unitId,
                    ),
            icon: const Icon(Icons.add_circle_outline),
            label: Text(strings.createProposalButton),
          ),
          const SizedBox(height: 14),
          if (controller.loadingProposals)
            const SkeletonCardList(count: 3)
          else if (controller.proposals.isEmpty)
            Card(
              child: IllustratedEmptyState(
                imageAsset: BrandAssets.emptyBookings,
                message: strings.isEnglish
                    ? 'No amenity proposals yet.'
                    : 'Chưa có đề xuất tiện ích nào.',
                imageSize: 132,
              ),
            )
          else
            ...controller.proposals.map((proposal) {
              final progress = proposal.surveyThresholdUnits > 0
                  ? (proposal.supportedUnitsCount /
                          proposal.surveyThresholdUnits)
                      .clamp(0.0, 1.0)
                  : 0.0;
              final (icon, tint) = _categoryVisual(proposal.category, brand);
              return Card(
                margin: const EdgeInsets.only(bottom: 12),
                child: Padding(
                  padding: const EdgeInsets.all(16),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: <Widget>[
                      Row(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: <Widget>[
                          FeatureIconBadge(
                            icon: icon,
                            tint: tint,
                            size: 40,
                            iconSize: 20,
                            borderRadius: 12,
                          ),
                          const SizedBox(width: 12),
                          Expanded(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: <Widget>[
                                Text(
                                  proposal.title,
                                  style: theme.textTheme.titleMedium?.copyWith(
                                    fontWeight: FontWeight.w700,
                                  ),
                                ),
                                const SizedBox(height: 4),
                                Wrap(
                                  spacing: 6,
                                  runSpacing: 4,
                                  children: <Widget>[
                                    StatusPill(
                                      label: proposal.status,
                                      tone: StatusPill.toneForCode(proposal.status),
                                      compact: true,
                                    ),
                                    StatusPill(
                                      label: strings.commercialCategoryLabel(
                                        proposal.category,
                                      ),
                                      tone: BrandStatusTone.neutral,
                                      compact: true,
                                    ),
                                  ],
                                ),
                              ],
                            ),
                          ),
                        ],
                      ),
                      const SizedBox(height: 6),
                      Text(
                        proposal.code,
                        style: theme.textTheme.labelSmall?.copyWith(
                          color: theme.colorScheme.onSurfaceVariant,
                        ),
                      ),
                      if (proposal.description.isNotEmpty) ...<Widget>[
                        const SizedBox(height: 8),
                        Text(proposal.description),
                      ],
                      if (proposal.preferredHoursNote.isNotEmpty) ...<Widget>[
                        const SizedBox(height: 4),
                        Text(
                          proposal.preferredHoursNote,
                          style: theme.textTheme.bodySmall,
                        ),
                      ],
                      const SizedBox(height: 12),
                      ClipRRect(
                        borderRadius: BorderRadius.circular(999),
                        child: LinearProgressIndicator(
                          minHeight: 8,
                          value: progress,
                        ),
                      ),
                      const SizedBox(height: 8),
                      Row(
                        children: <Widget>[
                          Expanded(
                            child: Text(
                              proposal.progressLabel.isNotEmpty
                                  ? proposal.progressLabel
                                  : '${proposal.supportedUnitsCount}/${proposal.surveyThresholdUnits}',
                              style: BrandTypography.tabular(
                                theme.textTheme.labelMedium?.copyWith(
                                  fontWeight: FontWeight.w700,
                                ),
                              ),
                            ),
                          ),
                          StatusPill(
                            label:
                                '${proposal.supportedUnitsCount}/${proposal.surveyThresholdUnits}',
                            tone: proposal.viewerUnitSupported
                                ? BrandStatusTone.emerald
                                : BrandStatusTone.info,
                            icon: Icons.how_to_vote_outlined,
                            compact: true,
                          ),
                        ],
                      ),
                      if (proposal.staffResponseNote.isNotEmpty) ...<Widget>[
                        const SizedBox(height: 10),
                        Container(
                          width: double.infinity,
                          padding: const EdgeInsets.all(10),
                          decoration: BoxDecoration(
                            color: brand.surfaceSoft,
                            borderRadius: BorderRadius.circular(12),
                            border: Border.all(color: brand.cardBorder),
                          ),
                          child: Text(proposal.staffResponseNote),
                        ),
                      ],
                      if (proposal.fulfilledBusinessBrand.isNotEmpty) ...<Widget>[
                        const SizedBox(height: 6),
                        Text(
                          proposal.fulfilledBusinessBrand,
                          style: theme.textTheme.labelLarge?.copyWith(
                            color: theme.colorScheme.primary,
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                      ],
                      if (proposal.canVote) ...<Widget>[
                        const SizedBox(height: 12),
                        SizedBox(
                          width: double.infinity,
                          child: proposal.viewerUnitSupported
                              ? OutlinedButton.icon(
                                  onPressed: controller.submitting
                                      ? null
                                      : () {
                                          BrandHaptics.selection();
                                          unawaited(
                                            controller.toggleVote(
                                              unitId: unitId,
                                              proposal: proposal,
                                            ),
                                          );
                                        },
                                  icon: const Icon(
                                    Icons.thumb_up,
                                    size: 18,
                                  ),
                                  label: Text(strings.withdrawVoteButton),
                                )
                              : FilledButton.icon(
                                  onPressed: controller.submitting
                                      ? null
                                      : () {
                                          BrandHaptics.selection();
                                          unawaited(
                                            controller.toggleVote(
                                              unitId: unitId,
                                              proposal: proposal,
                                            ),
                                          );
                                        },
                                  icon: const Icon(
                                    Icons.thumb_up_outlined,
                                    size: 18,
                                  ),
                                  label: Text(strings.voteProposalButton),
                                ),
                        ),
                      ],
                      RecordTranslationStrip(
                        resourceType: 'AMENITY_PROPOSAL',
                        resourceId: proposal.id,
                        unitId: unitId,
                      ),
                    ],
                  ),
                ),
              );
            }),
        ],
      ),
    );
  }

  Future<void> _openCreateProposalSheet(
    BuildContext context,
    CommercialController controller,
    AppStrings strings,
    String unitId,
  ) async {
    controller.clearSimilarProposals();
    String category = CommercialController.categories.first;
    final titleController = TextEditingController();
    final descController = TextEditingController();
    final hoursController = TextEditingController();
    final formKey = GlobalKey<FormState>();

    await showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      builder: (sheetContext) {
        return StatefulBuilder(
          builder: (sheetContext, setSheetState) {
            final liveController = sheetContext.watch<CommercialController>();
            return Padding(
              padding: EdgeInsets.fromLTRB(
                16,
                16,
                16,
                MediaQuery.of(sheetContext).viewInsets.bottom + 16,
              ),
              child: SingleChildScrollView(
                child: Form(
                  key: formKey,
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: <Widget>[
                      Text(
                        strings.createProposalButton,
                        style: Theme.of(sheetContext).textTheme.titleMedium,
                      ),
                      const SizedBox(height: 12),
                      DropdownButtonFormField<String>(
                        initialValue: category,
                        items: CommercialController.categories
                            .map(
                              (code) => DropdownMenuItem<String>(
                                value: code,
                                child: Text(strings.commercialCategoryLabel(code)),
                              ),
                            )
                            .toList(growable: false),
                        onChanged: (value) {
                          if (value != null) {
                            setSheetState(() => category = value);
                          }
                        },
                      ),
                      const SizedBox(height: 10),
                      TextFormField(
                        controller: titleController,
                        decoration: InputDecoration(
                          labelText: strings.requestTitleLabel,
                        ),
                        validator: (value) =>
                            (value == null || value.trim().length < 3)
                                ? strings.requestTitleLabel
                                : null,
                      ),
                      const SizedBox(height: 10),
                      TextFormField(
                        controller: descController,
                        maxLines: 3,
                        decoration: InputDecoration(
                          labelText: strings.requestDescriptionLabel,
                        ),
                        validator: (value) =>
                            (value == null || value.trim().length < 5)
                                ? strings.requestDescriptionLabel
                                : null,
                      ),
                      const SizedBox(height: 10),
                      TextField(
                        controller: hoursController,
                        decoration: InputDecoration(
                          labelText: strings.isEnglish
                              ? 'Preferred operating hours (optional)'
                              : 'Khung giờ mong muốn (tùy chọn)',
                        ),
                      ),
                      const SizedBox(height: 12),
                      OutlinedButton.icon(
                        onPressed: liveController.checkingSimilar
                            ? null
                            : () async {
                                if (titleController.text.trim().length < 2) {
                                  return;
                                }
                                await liveController.checkSimilarProposals(
                                  unitId: unitId,
                                  category: category,
                                  title: titleController.text,
                                  description: descController.text,
                                );
                              },
                        icon: const Icon(Icons.auto_awesome_outlined, size: 18),
                        label: Text(strings.checkSimilarButton),
                      ),
                      if (liveController.similarProposals.isNotEmpty) ...<Widget>[
                        const SizedBox(height: 10),
                        ...liveController.similarProposals.map(
                          (match) => Card(
                            child: ListTile(
                              title: Text(match.title),
                              subtitle: Text(
                                '${match.code} · ${match.supportedUnitsCount}/${match.surveyThresholdUnits}',
                              ),
                              trailing: TextButton(
                                onPressed: liveController.submitting
                                    ? null
                                    : () async {
                                        final ok =
                                            await liveController.toggleVote(
                                          unitId: unitId,
                                          proposal: match,
                                        );
                                        if (ok && sheetContext.mounted) {
                                          Navigator.of(sheetContext).pop();
                                        }
                                      },
                                child: Text(
                                  match.viewerUnitSupported
                                      ? strings.withdrawVoteButton
                                      : strings.voteProposalButton,
                                ),
                              ),
                            ),
                          ),
                        ),
                      ],
                      const SizedBox(height: 12),
                      FilledButton(
                        onPressed: liveController.submitting
                            ? null
                            : () async {
                                if (!formKey.currentState!.validate()) {
                                  return;
                                }
                                final ok = await liveController.createProposal(
                                  unitId: unitId,
                                  category: category,
                                  title: titleController.text,
                                  description: descController.text,
                                  preferredHoursNote: hoursController.text,
                                );
                                if (ok && sheetContext.mounted) {
                                  BrandHaptics.light();
                                  Navigator.of(sheetContext).pop();
                                }
                              },
                        child: Text(strings.createProposalButton),
                      ),
                    ],
                  ),
                ),
              ),
            );
          },
        );
      },
    );

    titleController.dispose();
    descController.dispose();
    hoursController.dispose();
  }
}
