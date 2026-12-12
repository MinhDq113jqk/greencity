import 'dart:async';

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
import 'service_request_detail_screen.dart';
import 'service_request_models.dart';
import 'service_requests_controller.dart';

class ServiceRequestsScreen extends StatefulWidget {
  const ServiceRequestsScreen({super.key, this.initialCreateTitle, this.initialCreateDescription});

  final String? initialCreateTitle;
  final String? initialCreateDescription;

  @override
  State<ServiceRequestsScreen> createState() => _ServiceRequestsScreenState();
}

class _ServiceRequestsScreenState extends State<ServiceRequestsScreen> {
  final TextEditingController _searchController = TextEditingController();
  String _statusFilter = 'ALL';
  bool _openedPrefilledCreate = false;
  Timer? _debounce;
  String _draftTitle = '';
  String _draftDescription = '';
  String? _draftCategory;
  String _draftPriority = 'MEDIUM';

  void _applyFilters() {
    _debounce?.cancel();
    if (!mounted) return;
    final unit = context.read<SessionController>().activeUnit;
    if (unit == null || !unit.permissions.contains('requests')) return;
    unawaited(
      context.read<ServiceRequestsController>().loadList(
        unitId: unit.unitId,
        search: _searchController.text,
        status: _statusFilter,
      ),
    );
  }

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) {
        return;
      }
      final session = context.read<SessionController>();
      final controller = context.read<ServiceRequestsController>();
      final prefs = context.read<DisplayPreferencesController>();
      final unit = session.activeUnit;
      if (unit != null && unit.permissions.contains('requests')) {
        _applyFilters();
        if (!_openedPrefilledCreate &&
            widget.initialCreateTitle != null &&
            widget.initialCreateTitle!.isNotEmpty) {
          _openedPrefilledCreate = true;
          unawaited(
            _openCreateSheet(
              context,
              unitId: unit.unitId,
              buildingId: unit.buildingId,
              strings: AppStrings(prefs.language),
              prefillTitle: widget.initialCreateTitle,
              prefillDescription: widget.initialCreateDescription,
            ),
          );
        } else {
          unawaited(controller.loadOptions());
        }
      }
    });
  }

  @override
  void dispose() {
    _debounce?.cancel();
    _searchController.dispose();
    super.dispose();
  }

  Future<void> _openCreateSheet(
    BuildContext context, {
    required String unitId,
    required String buildingId,
    required AppStrings strings,
    String? prefillTitle,
    String? prefillDescription,
  }) async {
    final controller = context.read<ServiceRequestsController>();
    controller.clearActionError();
    _draftTitle = prefillTitle ?? _draftTitle;
    _draftDescription = prefillDescription ?? _draftDescription;
    final formKey = GlobalKey<FormState>();
    final scope = context.read<SessionController>().scopeRevision;
    if (controller.options.categoriesForBuilding(buildingId).isEmpty) {
      unawaited(controller.loadOptions());
    }
    var sending = false;
    final created = await showModalBottomSheet<ServiceRequestItem>(
      context: context,
      isScrollControlled: true,
      showDragHandle: true,
      builder: (sheetContext) {
        return StatefulBuilder(
          builder: (sheetContext, setSheetState) {
            final current = sheetContext.watch<ServiceRequestsController>();
            final categories = current.options.categoriesForBuilding(buildingId);
            final selectedCategoryId = categories.any((item) => item.id == _draftCategory)
                ? _draftCategory
                : (categories.length == 1 ? categories.single.id : null);
            final loadingOptions = current.loadingOptions;
            return PopScope(
              canPop: !sending,
              child: SafeArea(
                child: Padding(
                  padding: EdgeInsets.fromLTRB(
                    20,
                    4,
                    20,
                    MediaQuery.of(sheetContext).viewInsets.bottom + 20,
                  ),
                  child: Form(
                    key: formKey,
                    child: SingleChildScrollView(
                      child: Column(
                        mainAxisSize: MainAxisSize.min,
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: <Widget>[
                          Text(
                            strings.createRequestAction,
                            style: Theme.of(sheetContext).textTheme.titleLarge
                                ?.copyWith(fontWeight: FontWeight.w700),
                          ),
                          const SizedBox(height: 14),
                          if (loadingOptions)
                            const LinearProgressIndicator()
                          else if (categories.isEmpty) ...[
                            Text(strings.requestMissingCategories),
                            TextButton(
                              onPressed: controller.loadOptions,
                              child: Text(strings.retryButton),
                            ),
                          ] else
                            DropdownButtonFormField<String>(
                              isExpanded: true,
                              validator: (value) =>
                                  value == null ? strings.requestCategoryLabel : null,
                              initialValue: selectedCategoryId,
                              decoration: InputDecoration(labelText: strings.requestCategoryLabel),
                              items: categories
                                  .map(
                                    (cat) => DropdownMenuItem<String>(
                                      value: cat.id,
                                      child: Text(cat.name),
                                    ),
                                  )
                                  .toList(growable: false),
                              onChanged: sending
                                  ? null
                                  : (value) {
                                      if (value != null) {
                                        setSheetState(() => _draftCategory = value);
                                      }
                                    },
                            ),
                          const SizedBox(height: 12),
                          TextFormField(
                            initialValue: _draftTitle,
                            onChanged: (value) => _draftTitle = value,
                            readOnly: sending,
                            maxLength: 200,
                            decoration: InputDecoration(labelText: strings.requestTitleLabel),
                            validator: (value) {
                              if (value == null || value.trim().length < 3) {
                                return strings.requestTooShort;
                              }
                              return null;
                            },
                          ),
                          const SizedBox(height: 12),
                          TextFormField(
                            initialValue: _draftDescription,
                            onChanged: (value) => _draftDescription = value,
                            readOnly: sending,
                            maxLength: 4000,
                            maxLines: 4,
                            decoration: InputDecoration(labelText: strings.requestDescriptionLabel),
                            validator: (value) {
                              if (value == null || value.trim().length < 3) {
                                return strings.requestTooShort;
                              }
                              return null;
                            },
                          ),
                          const SizedBox(height: 12),
                          DropdownButtonFormField<String>(
                            initialValue: _draftPriority,
                            decoration: InputDecoration(labelText: strings.requestPriorityLabel),
                            items: const <String>['LOW', 'MEDIUM', 'HIGH', 'URGENT']
                                .map(
                                  (priority) => DropdownMenuItem<String>(
                                    value: priority,
                                    child: Text(strings.priorityLabel(priority)),
                                  ),
                                )
                                .toList(growable: false),
                            onChanged: sending
                                ? null
                                : (value) {
                                    if (value != null) {
                                      setSheetState(() => _draftPriority = value);
                                    }
                                  },
                          ),
                          const SizedBox(height: 16),
                          if (current.actionError != null)
                            ErrorBannerWithCorrelation(
                              error: current.actionError!,
                              strings: strings,
                              onDismiss: controller.clearActionError,
                            ),
                          FilledButton(
                            onPressed:
                                categories.isEmpty ||
                                    sending ||
                                    current.submitting ||
                                    loadingOptions
                                ? null
                                : () async {
                                    if (sending ||
                                        !formKey.currentState!.validate() ||
                                        selectedCategoryId == null) {
                                      return;
                                    }
                                    if (sheetContext.read<SessionController>().scopeRevision !=
                                        scope) {
                                      return;
                                    }
                                    setSheetState(() => sending = true);
                                    final item = await controller.createRequest(
                                      unitId: unitId,
                                      categoryId: selectedCategoryId,
                                      title: _draftTitle,
                                      description: _draftDescription,
                                      priority: _draftPriority,
                                    );
                                    if (!sheetContext.mounted) return;
                                    if (item != null) {
                                      BrandHaptics.light();
                                      Navigator.of(sheetContext).pop(item);
                                    } else {
                                      setSheetState(() => sending = false);
                                    }
                                  },
                            child: Text(
                              sending ? strings.requestSending : strings.requestSubmitButton,
                            ),
                          ),
                        ],
                      ),
                    ),
                  ),
                ),
              ),
            );
          },
        );
      },
    );

    if (created != null &&
        context.mounted &&
        context.read<SessionController>().scopeRevision == scope) {
      _draftTitle = '';
      _draftDescription = '';
      _draftCategory = null;
      _draftPriority = 'MEDIUM';
      await Navigator.of(context).push(
        MaterialPageRoute<void>(builder: (_) => ServiceRequestDetailScreen(requestId: created.id)),
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    final session = context.watch<SessionController>();
    final controller = context.watch<ServiceRequestsController>();
    final prefs = context.watch<DisplayPreferencesController>();
    final strings = AppStrings(prefs.language);
    final theme = Theme.of(context);
    final brand = BrandPalette.of(context);
    final dateFmt = DateFormat('dd/MM/yyyy HH:mm');
    final unit = session.activeUnit;
    final canUseRequests = unit?.permissions.contains('requests') ?? false;
    final filtering = _searchController.text.trim().isNotEmpty || _statusFilter != 'ALL';
    final filtered = controller.items;

    final statusFilters = <String>[
      'ALL',
      'NEW',
      'TRIAGED',
      'WAITING_INFO',
      'IN_PROGRESS',
      'RESOLVED',
      'CLOSED',
      'CANCELLED',
    ];

    return Scaffold(
      appBar: AppBar(title: Text(strings.requestsTitle)),
      floatingActionButton: unit != null && canUseRequests
          ? FloatingActionButton.extended(
              onPressed: controller.submitting
                  ? null
                  : () => _openCreateSheet(
                      context,
                      unitId: unit.unitId,
                      buildingId: unit.buildingId,
                      strings: strings,
                    ),
              icon: const Icon(Icons.add),
              label: Text(strings.createRequestAction),
            )
          : null,
      body: SafeArea(
        child: unit == null || !canUseRequests
            ? Center(
                child: Padding(
                  padding: const EdgeInsets.all(24),
                  child: Text(
                    unit == null ? strings.noUnitsAssigned : strings.noRequestsPermission,
                    textAlign: TextAlign.center,
                  ),
                ),
              )
            : RefreshIndicator(
                onRefresh: () => controller.loadList(unitId: unit.unitId),
                child: ListView(
                  padding: const EdgeInsets.fromLTRB(16, 12, 16, 88),
                  children: <Widget>[
                    TextField(
                      controller: _searchController,
                      maxLength: 200,
                      onSubmitted: (_) => _applyFilters(),
                      onChanged: (_) {
                        _debounce?.cancel();
                        setState(
                          () => _debounce = Timer(const Duration(milliseconds: 300), _applyFilters),
                        );
                      },
                      decoration: InputDecoration(
                        counterText: '',
                        prefixIcon: const Icon(Icons.search),
                        suffixIcon: filtering
                            ? IconButton(
                                tooltip: strings.requestClearFilters,
                                icon: const Icon(Icons.clear),
                                onPressed: () {
                                  _searchController.clear();
                                  setState(() => _statusFilter = 'ALL');
                                  _applyFilters();
                                },
                              )
                            : null,
                        hintText: strings.requestSearchHint,
                        isDense: true,
                      ),
                    ),
                    const SizedBox(height: 10),
                    SingleChildScrollView(
                      scrollDirection: Axis.horizontal,
                      child: Row(
                        children: statusFilters
                            .map(
                              (status) => Padding(
                                padding: const EdgeInsets.only(right: 8),
                                child: FilterChip(
                                  selected: _statusFilter == status,
                                  label: Text(
                                    status == 'ALL'
                                        ? strings.filterAll
                                        : strings.requestStatusLabel(status),
                                  ),
                                  onSelected: (_) {
                                    BrandHaptics.selection();
                                    setState(() => _statusFilter = status);
                                    _applyFilters();
                                  },
                                ),
                              ),
                            )
                            .toList(growable: false),
                      ),
                    ),
                    const SizedBox(height: 12),
                    if (controller.listError != null) ...<Widget>[
                      ErrorBannerWithCorrelation(
                        error: controller.listError!,
                        strings: strings,
                        onRetry: () => controller.loadList(unitId: unit.unitId),
                      ),
                      const SizedBox(height: 12),
                    ],
                    if (controller.loadingList || (_debounce?.isActive ?? false))
                      const SkeletonCardList(count: 3)
                    else if (filtered.isEmpty && controller.listError == null)
                      Card(
                        child: IllustratedEmptyState(
                          imageAsset: BrandAssets.emptyRequests,
                          message: filtering ? strings.requestNoMatches : strings.requestEmptyNotice,
                          subtitle: filtering
                              ? null
                              : (strings.isEnglish
                                    ? 'Tap the button below whenever your apartment needs maintenance or support.'
                                    : 'Nhấn nút bên dưới bất cứ khi nào căn hộ cần hỗ trợ kỹ thuật hoặc bảo trì.'),
                        ),
                      )
                    else ...<Widget>[
                      for (final item in filtered) ...<Widget>[
                        Card(
                          child: InkWell(
                            borderRadius: BorderRadius.circular(18),
                            onTap: () {
                              Navigator.of(context).push(
                                MaterialPageRoute<void>(
                                  builder: (_) => ServiceRequestDetailScreen(requestId: item.id),
                                ),
                              );
                            },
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
                                        label: item.code,
                                        tone: BrandStatusTone.neutral,
                                        compact: true,
                                      ),
                                      StatusPill(
                                        label: strings.requestStatusLabel(item.status),
                                        tone: StatusPill.toneForCode(item.status),
                                        compact: true,
                                      ),
                                      StatusPill(
                                        label: strings.priorityLabel(item.priority),
                                        tone: StatusPill.toneForCode(item.priority),
                                        compact: true,
                                      ),
                                    ],
                                  ),
                                  const SizedBox(height: 10),
                                  Text(
                                    item.title,
                                    style: theme.textTheme.titleMedium?.copyWith(
                                      fontWeight: FontWeight.w700,
                                    ),
                                  ),
                                  const SizedBox(height: 4),
                                  Text(
                                    item.description,
                                    maxLines: 2,
                                    overflow: TextOverflow.ellipsis,
                                    style: theme.textTheme.bodyMedium?.copyWith(
                                      color: theme.colorScheme.onSurfaceVariant,
                                    ),
                                  ),
                                  if (item.repairAppointment != null &&
                                      item.repairAppointment!.status != 'CANCELLED') ...<Widget>[
                                    const SizedBox(height: 10),
                                    Container(
                                      padding: const EdgeInsets.symmetric(
                                        horizontal: 10,
                                        vertical: 8,
                                      ),
                                      decoration: BoxDecoration(
                                        color: brand.surfaceSoft,
                                        borderRadius: BorderRadius.circular(12),
                                        border: Border.all(color: brand.cardBorder),
                                      ),
                                      child: Row(
                                        children: <Widget>[
                                          Icon(
                                            Icons.event_available_outlined,
                                            size: 16,
                                            color: brand.riverBlue,
                                          ),
                                          const SizedBox(width: 6),
                                          Expanded(
                                            child: Text(
                                              '${strings.requestAppointmentTitle}: ${strings.appointmentStatusLabel(item.repairAppointment!.status)} · ${dateFmt.format(item.repairAppointment!.startsAt.toLocal())}',
                                              style: theme.textTheme.bodySmall?.copyWith(
                                                fontWeight: FontWeight.w600,
                                              ),
                                            ),
                                          ),
                                        ],
                                      ),
                                    ),
                                  ],
                                  const SizedBox(height: 8),
                                  Row(
                                    children: <Widget>[
                                      Icon(
                                        Icons.schedule_outlined,
                                        size: 14,
                                        color: theme.colorScheme.onSurfaceVariant,
                                      ),
                                      const SizedBox(width: 4),
                                      Expanded(
                                        child: Text(
                                          dateFmt.format(item.createdAt.toLocal()),
                                          style: theme.textTheme.bodySmall?.copyWith(
                                            color: theme.colorScheme.onSurfaceVariant,
                                          ),
                                        ),
                                      ),
                                      Icon(
                                        Icons.chevron_right_rounded,
                                        size: 20,
                                        color: theme.colorScheme.onSurfaceVariant,
                                      ),
                                    ],
                                  ),
                                ],
                              ),
                            ),
                          ),
                        ),
                        const SizedBox(height: 10),
                      ],
                      if (controller.hasMore)
                        OutlinedButton(
                          onPressed: controller.loadingMore ? null : controller.loadMore,
                          child: Text(strings.loadMoreButton),
                        ),
                    ],
                  ],
                ),
              ),
      ),
    );
  }
}
