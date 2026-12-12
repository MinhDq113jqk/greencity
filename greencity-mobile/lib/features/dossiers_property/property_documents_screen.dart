import 'dart:async';

import 'package:intl/intl.dart';
import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../../app/theme/app_theme.dart';
import '../../core/auth/session_controller.dart';
import '../../core/i18n/app_strings.dart';
import '../../core/security/device_platform.dart';
import '../../core/storage/local_stores.dart';
import '../../core/theme/brand_assets.dart';
import '../../core/widgets/brand_widgets.dart';
import '../../core/widgets/status_widgets.dart';
import 'dossiers_documents_controller.dart';
import 'dossiers_models.dart';

class PropertyDocumentsScreen extends StatefulWidget {
  const PropertyDocumentsScreen({super.key});

  @override
  State<PropertyDocumentsScreen> createState() =>
      _PropertyDocumentsScreenState();
}

class _PropertyDocumentsScreenState extends State<PropertyDocumentsScreen>
    with SingleTickerProviderStateMixin {
  late final TabController _tabController;
  final Set<String> _selectedDocumentIds = <String>{};

  @override
  void initState() {
    super.initState();
    _tabController = TabController(length: 3, vsync: this);
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) {
        return;
      }
      final unit = context.read<SessionController>().activeUnit;
      if (unit != null) {
        final controller = context.read<DossiersDocumentsController>();
        unawaited(controller.loadPropertyAndLeases(unit.unitId));
        if (unit.permissions.contains('documents')) {
          unawaited(controller.loadDocuments(unit.unitId));
        }
      }
    });
  }

  @override
  void dispose() {
    _tabController.dispose();
    super.dispose();
  }

  Future<void> _pickAndUploadDocument(
    BuildContext context, {
    required String unitId,
    required AppStrings strings,
    ResidentDocumentItem? replacesDocument,
  }) async {
    final platform = context.read<DevicePlatformBridge>();
    final controller = context.read<DossiersDocumentsController>();
    PickedBinaryFile? picked;
    try {
      picked = await platform.pickDocument(
        maxBytes: DossiersDocumentsController.maxDocumentBytes,
      );
    } on PickedFileTooLargeException {
      if (context.mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text(strings.fileTooLargeError)),
        );
      }
      return;
    }
    if (picked == null || !context.mounted) {
      return;
    }
    final titleController = TextEditingController(
      text: replacesDocument?.title ?? picked.fileName,
    );
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialogContext) {
        return AlertDialog(
          title: Text(
            replacesDocument == null
                ? strings.uploadDocumentButton
                : strings.replaceDocumentButton,
          ),
          content: TextField(
            controller: titleController,
            decoration: InputDecoration(labelText: strings.dossierTitleLabel),
          ),
          actions: <Widget>[
            TextButton(
              onPressed: () => Navigator.of(dialogContext).pop(false),
              child: Text(strings.dismissButton),
            ),
            FilledButton(
              onPressed: () => Navigator.of(dialogContext).pop(true),
              child: Text(strings.confirmActionButton),
            ),
          ],
        );
      },
    );
    final title = titleController.text.trim();
    titleController.dispose();
    if (confirmed == true && context.mounted) {
      BrandHaptics.light();
      await controller.uploadDocument(
        unitId: unitId,
        title: title.isNotEmpty ? title : picked.fileName,
        file: picked,
        replacesId: replacesDocument?.id,
      );
    }
  }

  String _fileTypeFor(ResidentDocumentItem doc) {
    final name = doc.originalName.trim();
    final dot = name.lastIndexOf('.');
    if (dot >= 0 && dot + 1 < name.length) {
      return name.substring(dot + 1).toUpperCase();
    }
    final mime = doc.mimeType.toUpperCase();
    if (mime.contains('PDF')) return 'PDF';
    if (mime.contains('WORD') || mime.contains('DOC')) return 'DOC';
    if (mime.contains('XML')) return 'XML';
    if (mime.contains('ZIP')) return 'ZIP';
    if (mime.contains('IMAGE')) return 'IMG';
    return 'FILE';
  }

  @override
  Widget build(BuildContext context) {
    final session = context.watch<SessionController>();
    final controller = context.watch<DossiersDocumentsController>();
    final prefs = context.watch<DisplayPreferencesController>();
    final strings = AppStrings(prefs.language);
    final unit = session.activeUnit;
    final dateFmt = DateFormat('dd/MM/yyyy');

    return SecureScreenScope(
      child: Scaffold(
        appBar: AppBar(
          title: Text(strings.servicesPropertyDocsTitle),
          bottom: TabBar(
            controller: _tabController,
            tabs: <Tab>[
              Tab(text: strings.leasesTabTitle),
              Tab(text: strings.unitHistoryTabTitle),
              Tab(text: strings.documentsTabTitle),
            ],
          ),
        ),
        body: SafeArea(
          child: unit == null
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
                            color: Theme.of(context)
                                .colorScheme
                                .secondaryContainer,
                            borderRadius: BorderRadius.circular(12),
                          ),
                          child: Text(controller.statusMessage!),
                        ),
                      ),
                    Expanded(
                      child: TabBarView(
                        controller: _tabController,
                        children: <Widget>[
                          _buildLeasesTab(context, controller, unit.unitId, strings),
                          _buildHistoryTab(
                            context,
                            controller,
                            unit.unitId,
                            dateFmt,
                            strings,
                          ),
                          _buildDocumentsTab(
                            context,
                            controller,
                            unit.unitId,
                            unit.permissions.contains('documents'),
                            strings,
                            dateFmt,
                          ),
                        ],
                      ),
                    ),
                  ],
                ),
        ),
      ),
    );
  }

  Widget _buildLeasesTab(
    BuildContext context,
    DossiersDocumentsController controller,
    String unitId,
    AppStrings strings,
  ) {
    final theme = Theme.of(context);
    final brand = BrandPalette.of(context);
    return RefreshIndicator(
      onRefresh: () => controller.loadPropertyAndLeases(unitId),
      child: ListView(
        padding: const EdgeInsets.all(16),
        children: <Widget>[
          if (controller.loadingProperty && controller.leases.isEmpty)
            const SkeletonCardList(count: 2)
          else if (controller.leases.isEmpty)
            Card(
              child: IllustratedEmptyState(
                imageAsset: BrandAssets.emptyRequests,
                message: strings.isEnglish
                    ? 'No lease contracts on record'
                    : 'Chưa có hợp đồng thuê nào được lưu',
                imageSize: 132,
              ),
            )
          else ...<Widget>[
            SectionHeaderRow(
              icon: Icons.description_outlined,
              title: strings.leasesTabTitle,
              tint: brand.riverBlue,
            ),
            const SizedBox(height: 10),
            for (final lease in controller.leases) ...<Widget>[
              Card(
                child: Padding(
                  padding: const EdgeInsets.all(14),
                  child: Row(
                    children: <Widget>[
                      FeatureIconBadge(
                        icon: Icons.description_outlined,
                        tint: brand.riverBlue,
                        size: 42,
                        iconSize: 20,
                        borderRadius: 12,
                      ),
                      const SizedBox(width: 12),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: <Widget>[
                            Row(
                              children: <Widget>[
                                Expanded(
                                  child: Text(
                                    lease.reference,
                                    style: theme.textTheme.titleSmall?.copyWith(
                                      fontWeight: FontWeight.w700,
                                    ),
                                  ),
                                ),
                                StatusPill(
                                  label: lease.status,
                                  tone: StatusPill.toneForCode(lease.status),
                                  compact: true,
                                ),
                              ],
                            ),
                            const SizedBox(height: 4),
                            Text(
                              '${lease.validFrom} → ${lease.validTo}',
                              style: theme.textTheme.bodySmall?.copyWith(
                                color: theme.colorScheme.onSurfaceVariant,
                              ),
                            ),
                          ],
                        ),
                      ),
                    ],
                  ),
                ),
              ),
              const SizedBox(height: 10),
            ],
          ],
        ],
      ),
    );
  }

  Widget _buildHistoryTab(
    BuildContext context,
    DossiersDocumentsController controller,
    String unitId,
    DateFormat dateFmt,
    AppStrings strings,
  ) {
    final history = controller.unitHistory;
    final theme = Theme.of(context);
    final brand = BrandPalette.of(context);
    final unitStatus = '${history.unit['status'] ?? '-'}';
    return RefreshIndicator(
      onRefresh: () => controller.loadPropertyAndLeases(unitId),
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
                    icon: Icons.apartment_outlined,
                    title: '${history.unit['unit_number'] ?? '-'}',
                    tint: brand.canopy,
                    trailing: StatusPill(
                      label: unitStatus,
                      tone: StatusPill.toneForCode(unitStatus),
                      compact: true,
                    ),
                  ),
                  const SizedBox(height: 12),
                  Wrap(
                    spacing: 8,
                    runSpacing: 8,
                    children: <Widget>[
                      StatusPill(
                        label: '${strings.isEnglish ? 'Profiles' : 'Hồ sơ diện tích'}: ${history.profiles.length}',
                        tone: BrandStatusTone.info,
                        compact: true,
                      ),
                      StatusPill(
                        label: '${strings.isEnglish ? 'Leases' : 'Hợp đồng thuê'}: ${history.leases.length}',
                        tone: BrandStatusTone.emerald,
                        compact: true,
                      ),
                      StatusPill(
                        label: '${strings.isEnglish ? 'Liabilities' : 'Chịu phí'}: ${history.liabilities.length}',
                        tone: BrandStatusTone.warning,
                        compact: true,
                      ),
                      StatusPill(
                        label: '${strings.isEnglish ? 'Residencies' : 'Cư trú'}: ${history.relationships.length}',
                        tone: BrandStatusTone.violet,
                        compact: true,
                      ),
                    ],
                  ),
                ],
              ),
            ),
          ),
          const SizedBox(height: 12),
          if (history.events.isEmpty)
            Card(
              child: IllustratedEmptyState(
                imageAsset: BrandAssets.emptyRequests,
                message: strings.isEnglish
                    ? 'No unit history events recorded yet'
                    : 'Chưa có sự kiện lịch sử căn hộ',
                imageSize: 120,
              ),
            )
          else
            for (final event in history.events) ...<Widget>[
              Card(
                child: Padding(
                  padding: const EdgeInsets.all(14),
                  child: Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: <Widget>[
                      FeatureIconBadge(
                        icon: Icons.history_outlined,
                        tint: brand.riverBlue,
                        size: 38,
                        iconSize: 19,
                        borderRadius: 10,
                      ),
                      const SizedBox(width: 12),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: <Widget>[
                            Text(
                              '${event.action} · ${dateFmt.format(event.createdAt.toLocal())}',
                              style: theme.textTheme.labelMedium?.copyWith(
                                fontWeight: FontWeight.w700,
                              ),
                            ),
                            const SizedBox(height: 4),
                            Text(event.message),
                          ],
                        ),
                      ),
                    ],
                  ),
                ),
              ),
              const SizedBox(height: 8),
            ],
        ],
      ),
    );
  }

  Widget _buildDocumentsTab(
    BuildContext context,
    DossiersDocumentsController controller,
    String unitId,
    bool canReadDocuments,
    AppStrings strings,
    DateFormat dateFmt,
  ) {
    if (!canReadDocuments) {
      return Center(child: Text(strings.noUnitsAssigned));
    }
    final theme = Theme.of(context);
    final selectedDocs = controller.documents
        .where((doc) => _selectedDocumentIds.contains(doc.id))
        .toList(growable: false);

    return RefreshIndicator(
      onRefresh: () => controller.loadDocuments(unitId),
      child: ListView(
        padding: const EdgeInsets.all(16),
        children: <Widget>[
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: <Widget>[
              FilledButton.icon(
                onPressed: controller.submitting
                    ? null
                    : () => _pickAndUploadDocument(
                          context,
                          unitId: unitId,
                          strings: strings,
                        ),
                icon: const Icon(Icons.upload_file_outlined),
                label: Text(strings.uploadDocumentButton),
              ),
              FilledButton.tonalIcon(
                onPressed: controller.submitting || selectedDocs.isEmpty
                    ? null
                    : () {
                        BrandHaptics.light();
                        unawaited(
                          controller.exportDocumentsZip(
                            unitId: unitId,
                            selectedDocuments: selectedDocs,
                          ),
                        );
                      },
                icon: const Icon(Icons.folder_zip_outlined),
                label: Text(
                  '${strings.exportZipButton} (${selectedDocs.length})',
                ),
              ),
            ],
          ),
          const SizedBox(height: 8),
          Text(
            strings.zipLimitNotice,
            style: theme.textTheme.bodySmall?.copyWith(
              color: theme.colorScheme.onSurfaceVariant,
            ),
          ),
          const SizedBox(height: 12),
          if (controller.loadingDocuments && controller.documents.isEmpty)
            const SkeletonCardList(count: 3)
          else if (controller.documents.isEmpty)
            Card(
              child: IllustratedEmptyState(
                imageAsset: BrandAssets.emptyRequests,
                message: strings.isEnglish
                    ? 'No resident documents yet'
                    : 'Chưa có tài liệu nào của căn hộ',
                imageSize: 132,
              ),
            )
          else
            for (final doc in controller.documents) ...<Widget>[
              Card(
                child: Padding(
                  padding: const EdgeInsets.all(14),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: <Widget>[
                      Row(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: <Widget>[
                          Checkbox(
                            value: _selectedDocumentIds.contains(doc.id),
                            onChanged: (checked) {
                              BrandHaptics.selection();
                              setState(() {
                                if (checked == true) {
                                  if (_selectedDocumentIds.length <
                                      DossiersDocumentsController.maxZipFiles) {
                                    _selectedDocumentIds.add(doc.id);
                                  }
                                } else {
                                  _selectedDocumentIds.remove(doc.id);
                                }
                              });
                            },
                          ),
                          FileTypeBadge(fileType: _fileTypeFor(doc)),
                          const SizedBox(width: 10),
                          Expanded(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: <Widget>[
                                Row(
                                  children: <Widget>[
                                    Expanded(
                                      child: Text(
                                        doc.title,
                                        style: theme.textTheme.titleSmall?.copyWith(
                                          fontWeight: FontWeight.w700,
                                        ),
                                      ),
                                    ),
                                    const SizedBox(width: 6),
                                    StatusPill(
                                      label: 'v${doc.contentVersion}',
                                      tone: BrandStatusTone.neutral,
                                      compact: true,
                                    ),
                                  ],
                                ),
                                const SizedBox(height: 4),
                                Text(
                                  '${doc.originalName} · ${(doc.sizeBytes / 1024).toStringAsFixed(1)} KB · ${dateFmt.format(doc.createdAt.toLocal())}',
                                  style: theme.textTheme.bodySmall?.copyWith(
                                    color: theme.colorScheme.onSurfaceVariant,
                                  ),
                                ),
                              ],
                            ),
                          ),
                        ],
                      ),
                      const SizedBox(height: 10),
                      Wrap(
                        spacing: 8,
                        runSpacing: 8,
                        children: <Widget>[
                          OutlinedButton.icon(
                            onPressed: controller.submitting
                                ? null
                                : () {
                                    BrandHaptics.light();
                                    unawaited(
                                      controller.downloadAndOpenDocument(
                                        document: doc,
                                        unitId: unitId,
                                      ),
                                    );
                                  },
                            icon: const Icon(Icons.open_in_new, size: 18),
                            label: Text(strings.openDocumentButton),
                          ),
                          TextButton.icon(
                            onPressed: controller.submitting
                                ? null
                                : () => _pickAndUploadDocument(
                                      context,
                                      unitId: unitId,
                                      strings: strings,
                                      replacesDocument: doc,
                                    ),
                            icon: const Icon(Icons.history_edu_outlined, size: 18),
                            label: Text(strings.replaceDocumentButton),
                          ),
                        ],
                      ),
                    ],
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
