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

class DossiersScreen extends StatefulWidget {
  const DossiersScreen({super.key});

  @override
  State<DossiersScreen> createState() => _DossiersScreenState();
}

class _DossiersScreenState extends State<DossiersScreen> {
  final TextEditingController _searchController = TextEditingController();
  String _statusFilter = 'ALL';

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) {
        return;
      }
      final unit = context.read<SessionController>().activeUnit;
      if (unit != null) {
        final controller = context.read<DossiersDocumentsController>();
        unawaited(controller.loadDossiers(unitId: unit.unitId));
        unawaited(controller.loadPropertyAndLeases(unit.unitId));
      }
    });
  }

  @override
  void dispose() {
    _searchController.dispose();
    super.dispose();
  }

  String _permissionLabel(String code, AppStrings strings) {
    final isEn = strings.isEnglish;
    switch (code) {
      case 'profile':
        return isEn ? 'Profile' : 'Hồ sơ';
      case 'documents':
        return isEn ? 'Documents' : 'Tài liệu';
      case 'requests':
        return isEn ? 'Requests' : 'Yêu cầu';
      case 'parking':
        return isEn ? 'Parking' : 'Bãi xe';
      case 'booking':
        return isEn ? 'Bookings' : 'Tiện ích';
      case 'payment':
        return isEn ? 'Payments' : 'Thanh toán';
      default:
        return code;
    }
  }

  Future<void> _reload(String unitId) async {
    await context.read<DossiersDocumentsController>().loadDossiers(
          unitId: unitId,
          status: _statusFilter == 'ALL' ? null : _statusFilter,
          query: _searchController.text,
        );
  }

  Future<void> _openCreateDossierSheet(
    BuildContext context, {
    required String unitId,
    required bool isOwner,
    required AppStrings strings,
  }) async {
    final controller = context.read<DossiersDocumentsController>();
    final availableSpecs = DossierKindSpec.allResidentSupported
        .where((spec) => isOwner || !spec.ownerOnly)
        .toList(growable: false);
    var selectedKind = availableSpecs.first.kind;
    final today = DateFormat('yyyy-MM-dd').format(DateTime.now());
    final nextMonth = DateFormat('yyyy-MM-dd')
        .format(DateTime.now().add(const Duration(days: 30)));
    final titleController = TextEditingController();
    final validFromController = TextEditingController(text: today);
    final validToController = TextEditingController(text: nextMonth);
    final primaryFieldController = TextEditingController();
    final secondaryFieldController = TextEditingController();
    final evidenceRefController = TextEditingController();
    var selectedLeaseId =
        controller.leases.isNotEmpty ? controller.leases.first.id : '';
    final selectedPermissions = <String>{'requests', 'documents'};
    var operatingStatus = 'ACTIVE';

    await showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      showDragHandle: true,
      builder: (sheetContext) {
        return StatefulBuilder(
          builder: (sheetContext, setSheetState) {
            final spec = DossierKindSpec.byKind(selectedKind);
            return SafeArea(
              child: Padding(
                padding: EdgeInsets.fromLTRB(
                  20,
                  4,
                  20,
                  MediaQuery.of(sheetContext).viewInsets.bottom + 20,
                ),
                child: SingleChildScrollView(
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: <Widget>[
                      Text(
                        strings.createDossierAction,
                        style: Theme.of(sheetContext)
                            .textTheme
                            .titleLarge
                            ?.copyWith(fontWeight: FontWeight.w700),
                      ),
                      const SizedBox(height: 12),
                      DropdownButtonFormField<String>(
                        initialValue: selectedKind,
                        decoration:
                            InputDecoration(labelText: strings.dossierKindLabel),
                        items: availableSpecs
                            .map(
                              (item) => DropdownMenuItem<String>(
                                value: item.kind,
                                child: Text(strings.dossierKindDisplay(item.kind)),
                              ),
                            )
                            .toList(growable: false),
                        onChanged: (value) {
                          if (value != null) {
                            setSheetState(() => selectedKind = value);
                          }
                        },
                      ),
                      const SizedBox(height: 10),
                      TextField(
                        controller: titleController,
                        decoration:
                            InputDecoration(labelText: strings.dossierTitleLabel),
                      ),
                      const SizedBox(height: 10),
                      TextField(
                        controller: validFromController,
                        decoration:
                            InputDecoration(labelText: strings.validFromLabel),
                      ),
                      if (!spec.forbidsValidTo) ...<Widget>[
                        const SizedBox(height: 10),
                        TextField(
                          controller: validToController,
                          decoration: InputDecoration(
                            labelText: strings.validToLabel,
                          ),
                        ),
                      ],
                      const SizedBox(height: 10),
                      if (selectedKind == 'PROFILE_CHANGE') ...<Widget>[
                        TextField(
                          controller: primaryFieldController,
                          decoration: const InputDecoration(
                            labelText: 'Số điện thoại mới',
                          ),
                        ),
                        const SizedBox(height: 10),
                        TextField(
                          controller: secondaryFieldController,
                          decoration: const InputDecoration(
                            labelText: 'Liên hệ khẩn cấp (tùy chọn)',
                          ),
                        ),
                      ] else if (selectedKind == 'DELEGATION') ...<Widget>[
                        TextField(
                          controller: primaryFieldController,
                          decoration: const InputDecoration(
                            labelText: 'Tên đăng nhập người được ủy quyền',
                          ),
                        ),
                        const SizedBox(height: 8),
                        Wrap(
                          spacing: 6,
                          runSpacing: 6,
                          children: const <String>[
                            'profile',
                            'documents',
                            'requests',
                            'parking',
                            'booking',
                            'payment',
                          ]
                              .map(
                                (perm) => FilterChip(
                                  selected: selectedPermissions.contains(perm),
                                  label: Text(_permissionLabel(perm, strings)),
                                  onSelected: (checked) {
                                    BrandHaptics.selection();
                                    setSheetState(() {
                                      if (checked) {
                                        selectedPermissions.add(perm);
                                      } else {
                                        selectedPermissions.remove(perm);
                                      }
                                    });
                                  },
                                ),
                              )
                              .toList(growable: false),
                        ),
                      ] else if (selectedKind == 'RENOVATION') ...<Widget>[
                        TextField(
                          controller: primaryFieldController,
                          maxLines: 2,
                          decoration: const InputDecoration(
                            labelText: 'Mô tả hạng mục cải tạo',
                          ),
                        ),
                        const SizedBox(height: 10),
                        TextField(
                          controller: secondaryFieldController,
                          decoration: const InputDecoration(
                            labelText: 'Đơn vị thi công',
                          ),
                        ),
                      ] else if (selectedKind == 'TRANSFER') ...<Widget>[
                        TextField(
                          controller: primaryFieldController,
                          decoration: const InputDecoration(
                            labelText: 'Tên đăng nhập bên nhận chuyển nhượng',
                          ),
                        ),
                        const SizedBox(height: 10),
                        TextField(
                          controller: secondaryFieldController,
                          decoration: const InputDecoration(
                            labelText: 'Tỷ lệ chuyển nhượng (ví dụ 1.0000)',
                          ),
                        ),
                      ] else if (selectedKind == 'MOVE_IN') ...<Widget>[
                        TextField(
                          controller: primaryFieldController,
                          decoration: const InputDecoration(
                            labelText: 'Họ tên người chuyển vào',
                          ),
                        ),
                        const SizedBox(height: 10),
                        TextField(
                          controller: secondaryFieldController,
                          decoration: const InputDecoration(
                            labelText: 'Quan hệ cư trú (family_member / tenant)',
                          ),
                        ),
                      ] else if (selectedKind == 'LEASE' ||
                          selectedKind == 'LEASE_RENEW' ||
                          selectedKind == 'LEASE_AMEND') ...<Widget>[
                        if (selectedKind != 'LEASE' &&
                            controller.leases.isNotEmpty) ...<Widget>[
                          DropdownButtonFormField<String>(
                            initialValue: selectedLeaseId,
                            decoration: const InputDecoration(
                              labelText: 'Hợp đồng thuê gốc',
                            ),
                            items: controller.leases
                                .map(
                                  (lease) => DropdownMenuItem<String>(
                                    value: lease.id,
                                    child: Text('${lease.reference} (${lease.status})'),
                                  ),
                                )
                                .toList(growable: false),
                            onChanged: (value) {
                              if (value != null) {
                                setSheetState(() => selectedLeaseId = value);
                              }
                            },
                          ),
                          const SizedBox(height: 10),
                        ],
                        if (selectedKind == 'LEASE') ...<Widget>[
                          TextField(
                            controller: secondaryFieldController,
                            decoration: const InputDecoration(
                              labelText: 'Mã hồ sơ người thuê (UUID)',
                            ),
                          ),
                          const SizedBox(height: 10),
                        ],
                        TextField(
                          controller: primaryFieldController,
                          decoration: const InputDecoration(
                            labelText: 'Số tham chiếu hợp đồng thuê',
                          ),
                        ),
                      ] else if (selectedKind == 'LEASE_TERMINATE') ...<Widget>[
                        if (controller.leases.isNotEmpty)
                          DropdownButtonFormField<String>(
                            initialValue: selectedLeaseId,
                            decoration: const InputDecoration(
                              labelText: 'Hợp đồng thuê cần thanh lý',
                            ),
                            items: controller.leases
                                .map(
                                  (lease) => DropdownMenuItem<String>(
                                    value: lease.id,
                                    child: Text('${lease.reference} (${lease.status})'),
                                  ),
                                )
                                .toList(growable: false),
                            onChanged: (value) {
                              if (value != null) {
                                setSheetState(() => selectedLeaseId = value);
                              }
                            },
                          ),
                        const SizedBox(height: 10),
                        TextField(
                          controller: evidenceRefController,
                          decoration: const InputDecoration(
                            labelText: 'Số biên bản thanh lý hoặc tham chiếu chứng từ',
                          ),
                        ),
                      ] else if (selectedKind == 'LIABILITY_CHANGE') ...<Widget>[
                        TextField(
                          controller: primaryFieldController,
                          decoration: const InputDecoration(
                            labelText: 'Mã hồ sơ người chịu phí mới (UUID)',
                          ),
                        ),
                        const SizedBox(height: 10),
                        TextField(
                          controller: evidenceRefController,
                          decoration: const InputDecoration(
                            labelText: 'Tham chiếu căn cứ thay đổi người chịu phí',
                          ),
                        ),
                      ] else if (selectedKind == 'UNIT_PROFILE' ||
                          selectedKind == 'UNIT_STATUS') ...<Widget>[
                        if (selectedKind == 'UNIT_PROFILE') ...<Widget>[
                          TextField(
                            controller: primaryFieldController,
                            decoration: const InputDecoration(
                              labelText: 'Mục đích sử dụng mới',
                            ),
                          ),
                          const SizedBox(height: 10),
                        ] else ...<Widget>[
                          DropdownButtonFormField<String>(
                            initialValue: operatingStatus,
                            decoration: const InputDecoration(
                              labelText: 'Trạng thái vận hành căn hộ',
                            ),
                            items: const <String>[
                              'ACTIVE',
                              'SUSPENDED',
                              'occupied',
                              'vacant',
                              'reserved',
                            ]
                                .map(
                                  (item) => DropdownMenuItem<String>(
                                    value: item,
                                    child: Text(item),
                                  ),
                                )
                                .toList(growable: false),
                            onChanged: (value) {
                              if (value != null) {
                                setSheetState(() => operatingStatus = value);
                              }
                            },
                          ),
                          const SizedBox(height: 10),
                        ],
                        TextField(
                          controller: evidenceRefController,
                          decoration: const InputDecoration(
                            labelText: 'Tham chiếu tài liệu chứng minh',
                          ),
                        ),
                      ],
                      const SizedBox(height: 16),
                      FilledButton(
                        onPressed: controller.submitting
                            ? null
                            : () async {
                                final data = _buildDossierData(
                                  kind: selectedKind,
                                  primary: primaryFieldController.text.trim(),
                                  secondary:
                                      secondaryFieldController.text.trim(),
                                  evidenceRef:
                                      evidenceRefController.text.trim(),
                                  leaseId: selectedLeaseId,
                                  permissions: selectedPermissions.toList(),
                                  operatingStatus: operatingStatus,
                                );
                                final created = await controller.createDossier(
                                  unitId: unitId,
                                  kind: selectedKind,
                                  title: titleController.text.trim().length >= 3
                                      ? titleController.text.trim()
                                      : strings.dossierKindDisplay(selectedKind),
                                  validFrom: validFromController.text,
                                  validTo: spec.forbidsValidTo
                                      ? null
                                      : (spec.requiresValidTo ||
                                              validToController.text
                                                  .trim()
                                                  .isNotEmpty)
                                          ? validToController.text
                                          : null,
                                  data: data,
                                );
                                if (created != null && sheetContext.mounted) {
                                  BrandHaptics.light();
                                  Navigator.of(sheetContext).pop();
                                }
                              },
                        child: Text(strings.requestSubmitButton),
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
    validFromController.dispose();
    validToController.dispose();
    primaryFieldController.dispose();
    secondaryFieldController.dispose();
    evidenceRefController.dispose();
  }

  Map<String, Object?> _buildDossierData({
    required String kind,
    required String primary,
    required String secondary,
    required String evidenceRef,
    required String leaseId,
    required List<String> permissions,
    required String operatingStatus,
  }) {
    switch (kind) {
      case 'PROFILE_CHANGE':
        return <String, Object?>{
          if (primary.isNotEmpty) 'phone': primary,
          if (secondary.isNotEmpty) 'emergency_contact': secondary,
        };
      case 'MOVE_IN':
        return <String, Object?>{
          if (primary.isNotEmpty) 'full_name': primary,
          'relationship_type':
              secondary.isNotEmpty ? secondary : 'family_member',
        };
      case 'DELEGATION':
        return <String, Object?>{
          if (primary.isNotEmpty) 'delegate_username': primary,
          'permissions': permissions,
        };
      case 'TRANSFER':
        return <String, Object?>{
          if (primary.isNotEmpty) 'target_username': primary,
          'ownership_ratio': secondary.isNotEmpty ? secondary : '1.0000',
        };
      case 'RENOVATION':
        return <String, Object?>{
          if (primary.isNotEmpty) 'description': primary,
          if (secondary.isNotEmpty) 'contractor': secondary,
        };
      case 'LEASE':
        return <String, Object?>{
          if (secondary.isNotEmpty) 'target_person_id': secondary,
          'contract_reference': primary,
        };
      case 'LEASE_RENEW':
      case 'LEASE_AMEND':
        return <String, Object?>{
          if (leaseId.isNotEmpty) 'lease_id': leaseId,
          'contract_reference': primary,
        };
      case 'LEASE_TERMINATE':
        return <String, Object?>{
          if (leaseId.isNotEmpty) 'lease_id': leaseId,
          'evidence_reference': evidenceRef,
        };
      case 'LIABILITY_CHANGE':
        return <String, Object?>{
          if (primary.isNotEmpty) 'liable_person_id': primary,
          'evidence_reference': evidenceRef,
        };
      case 'UNIT_PROFILE':
        return <String, Object?>{
          if (primary.isNotEmpty) 'use_purpose': primary,
          'evidence_reference': evidenceRef,
        };
      case 'UNIT_STATUS':
        return <String, Object?>{
          'operating_status': operatingStatus,
          'evidence_reference': evidenceRef,
        };
      default:
        return const <String, Object?>{};
    }
  }

  Future<void> _openDossierDetail(
    BuildContext context,
    PortalDossierItem dossier,
    String unitId,
    AppStrings strings,
    DateFormat dateFmt,
  ) async {
    final controller = context.read<DossiersDocumentsController>();
    final platform = context.read<DevicePlatformBridge>();
    final fresh = await controller.loadDossierDetail(dossier.id) ?? dossier;
    if (!context.mounted) {
      return;
    }
    final reasonController = TextEditingController();

    await showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      showDragHandle: true,
      builder: (sheetContext) {
        return SafeArea(
          child: Padding(
            padding: EdgeInsets.fromLTRB(
              20,
              4,
              20,
              MediaQuery.of(sheetContext).viewInsets.bottom + 20,
            ),
            child: SingleChildScrollView(
              child: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: <Widget>[
                  Text(
                    fresh.title,
                    style: Theme.of(sheetContext)
                        .textTheme
                        .titleLarge
                        ?.copyWith(fontWeight: FontWeight.w700),
                  ),
                  const SizedBox(height: 8),
                  Wrap(
                    spacing: 6,
                    runSpacing: 6,
                    children: <Widget>[
                      StatusPill(
                        label: strings.dossierKindDisplay(fresh.kind),
                        tone: StatusPill.toneForCode(fresh.kind),
                        compact: true,
                      ),
                      StatusPill(
                        label: strings.dossierStatusDisplay(fresh.status),
                        tone: StatusPill.toneForCode(fresh.status),
                        compact: true,
                      ),
                      StatusPill(
                        label: 'v${fresh.version}',
                        tone: BrandStatusTone.neutral,
                        compact: true,
                      ),
                    ],
                  ),
                  const SizedBox(height: 8),
                  Text(
                    '${fresh.validFrom}${fresh.validTo != null ? ' → ${fresh.validTo}' : ''}',
                  ),
                  if (fresh.decisionReason != null &&
                      fresh.decisionReason!.isNotEmpty) ...<Widget>[
                    const SizedBox(height: 8),
                    Text(fresh.decisionReason!),
                  ],
                  if (fresh.canAttachEvidence) ...<Widget>[
                    const SizedBox(height: 12),
                    OutlinedButton.icon(
                      onPressed: () async {
                        try {
                          final picked = await platform.pickDocument(
                            maxBytes: DossiersDocumentsController.maxDocumentBytes,
                          );
                          if (picked != null) {
                            await controller.uploadDocument(
                              unitId: unitId,
                              title: picked.fileName,
                              file: picked,
                              dossierId: fresh.id,
                            );
                          }
                        } on PickedFileTooLargeException {
                          if (sheetContext.mounted) {
                            ScaffoldMessenger.of(sheetContext).showSnackBar(
                              SnackBar(content: Text(strings.fileTooLargeError)),
                            );
                          }
                        }
                      },
                      icon: const Icon(Icons.attach_file),
                      label: Text(strings.attachProofDocumentAction),
                    ),
                  ],
                  if (fresh.canSupplement || fresh.canCancel) ...<Widget>[
                    const SizedBox(height: 12),
                    TextField(
                      controller: reasonController,
                      maxLines: 2,
                      decoration: InputDecoration(
                        labelText: strings.actionReasonLabel,
                      ),
                    ),
                    const SizedBox(height: 10),
                    Wrap(
                      spacing: 8,
                      runSpacing: 8,
                      children: <Widget>[
                        if (fresh.canSupplement)
                          FilledButton(
                            onPressed: () async {
                              if (reasonController.text.trim().length < 3) {
                                return;
                              }
                              final ok = await controller.submitDossierAction(
                                dossierId: fresh.id,
                                action: 'SUPPLEMENT',
                                expectedVersion: fresh.version,
                                reason: reasonController.text,
                              );
                              if (ok && sheetContext.mounted) {
                                BrandHaptics.light();
                                Navigator.of(sheetContext).pop();
                              }
                            },
                            child: Text(strings.sendSupplementButton),
                          ),
                        if (fresh.canCancel)
                          OutlinedButton(
                            onPressed: () async {
                              final reason = reasonController.text.trim().length >= 3
                                  ? reasonController.text.trim()
                                  : 'Cư dân chủ động hủy hồ sơ.';
                              final ok = await controller.submitDossierAction(
                                dossierId: fresh.id,
                                action: 'CANCEL',
                                expectedVersion: fresh.version,
                                reason: reason,
                              );
                              if (ok && sheetContext.mounted) {
                                BrandHaptics.light();
                                Navigator.of(sheetContext).pop();
                              }
                            },
                            child: Text(strings.cancelDossierAction),
                          ),
                      ],
                    ),
                  ],
                  if (fresh.history.isNotEmpty) ...<Widget>[
                    const Divider(height: 24),
                    for (final event in fresh.history)
                      ListTile(
                        contentPadding: EdgeInsets.zero,
                        title: Text(
                          '${event.action} · ${dateFmt.format(event.createdAt.toLocal())}',
                        ),
                        subtitle: Text(event.message),
                      ),
                  ],
                ],
              ),
            ),
          ),
        );
      },
    );

    reasonController.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final session = context.watch<SessionController>();
    final controller = context.watch<DossiersDocumentsController>();
    final prefs = context.watch<DisplayPreferencesController>();
    final strings = AppStrings(prefs.language);
    final theme = Theme.of(context);
    final brand = BrandPalette.of(context);
    final unit = session.activeUnit;
    final dateFmt = DateFormat('dd/MM/yyyy HH:mm');
    final statuses = const <String>[
      'ALL',
      'SUBMITTED',
      'WAITING_INFO',
      'APPROVED',
      'COMPLETED',
      'CANCELLED',
    ];

    return SecureScreenScope(
      child: Scaffold(
        appBar: AppBar(title: Text(strings.servicesDossiersTitle)),
        floatingActionButton: unit == null
            ? null
            : FloatingActionButton.extended(
                onPressed: controller.submitting
                    ? null
                    : () => _openCreateDossierSheet(
                          context,
                          unitId: unit.unitId,
                          isOwner: unit.isOwner,
                          strings: strings,
                        ),
                icon: const Icon(Icons.add),
                label: Text(strings.createDossierAction),
              ),
        body: SafeArea(
          child: unit == null
              ? Center(child: Text(strings.noUnitsAssigned))
              : RefreshIndicator(
                  onRefresh: () => _reload(unit.unitId),
                  child: ListView(
                    padding: const EdgeInsets.fromLTRB(16, 12, 16, 88),
                    children: <Widget>[
                      TextField(
                        controller: _searchController,
                        onSubmitted: (_) => _reload(unit.unitId),
                        decoration: InputDecoration(
                          prefixIcon: const Icon(Icons.search),
                          hintText: strings.requestSearchHint,
                          isDense: true,
                        ),
                      ),
                      const SizedBox(height: 10),
                      SingleChildScrollView(
                        scrollDirection: Axis.horizontal,
                        child: Row(
                          children: statuses
                              .map(
                                (status) => Padding(
                                  padding: const EdgeInsets.only(right: 8),
                                  child: FilterChip(
                                    selected: _statusFilter == status,
                                    label: Text(
                                      status == 'ALL'
                                          ? strings.filterAll
                                          : strings.dossierStatusDisplay(status),
                                    ),
                                    onSelected: (_) {
                                      BrandHaptics.selection();
                                      setState(() => _statusFilter = status);
                                      unawaited(_reload(unit.unitId));
                                    },
                                  ),
                                ),
                              )
                              .toList(growable: false),
                        ),
                      ),
                      const SizedBox(height: 12),
                      if (controller.lastError != null) ...<Widget>[
                        ErrorBannerWithCorrelation(
                          error: controller.lastError!,
                          strings: strings,
                          onDismiss: controller.clearFeedback,
                        ),
                        const SizedBox(height: 12),
                      ],
                      if (controller.statusMessage != null) ...<Widget>[
                        Container(
                          padding: const EdgeInsets.all(12),
                          decoration: BoxDecoration(
                            color: Theme.of(context)
                                .colorScheme
                                .secondaryContainer,
                            borderRadius: BorderRadius.circular(12),
                          ),
                          child: Text(controller.statusMessage!),
                        ),
                        const SizedBox(height: 12),
                      ],
                      if (controller.loadingDossiers &&
                          controller.dossiers.isEmpty)
                        const SkeletonCardList(count: 3)
                      else if (controller.dossiers.isEmpty)
                        Card(
                          child: IllustratedEmptyState(
                            imageAsset: BrandAssets.emptyRequests,
                            message: strings.isEnglish
                                ? 'No administrative dossiers yet'
                                : 'Chưa có hồ sơ hành chính nào',
                            subtitle: strings.isEnglish
                                ? 'Tap the button below to submit a dossier for your unit.'
                                : 'Nhấn nút bên dưới để nộp hồ sơ cư trú, cải tạo hoặc ủy quyền.',
                            imageSize: 132,
                          ),
                        )
                      else ...<Widget>[
                        SectionHeaderRow(
                          icon: Icons.folder_shared_outlined,
                          title: strings.servicesDossiersTitle,
                          tint: brand.violetAccent,
                        ),
                        const SizedBox(height: 10),
                        for (final dossier in controller.dossiers) ...<Widget>[
                          Card(
                            child: InkWell(
                              borderRadius: BorderRadius.circular(18),
                              onTap: () => _openDossierDetail(
                                context,
                                dossier,
                                unit.unitId,
                                strings,
                                dateFmt,
                              ),
                              child: Padding(
                                padding: const EdgeInsets.all(14),
                                child: Row(
                                  crossAxisAlignment: CrossAxisAlignment.start,
                                  children: <Widget>[
                                    FeatureIconBadge(
                                      icon: Icons.folder_shared_outlined,
                                      tint: brand.violetAccent,
                                      size: 42,
                                      iconSize: 20,
                                      borderRadius: 12,
                                    ),
                                    const SizedBox(width: 12),
                                    Expanded(
                                      child: Column(
                                        crossAxisAlignment:
                                            CrossAxisAlignment.start,
                                        children: <Widget>[
                                          Wrap(
                                            spacing: 6,
                                            runSpacing: 4,
                                            children: <Widget>[
                                              StatusPill(
                                                label: strings.dossierStatusDisplay(
                                                  dossier.status,
                                                ),
                                                tone: StatusPill.toneForCode(
                                                  dossier.status,
                                                ),
                                                compact: true,
                                              ),
                                              StatusPill(
                                                label: strings.dossierKindDisplay(
                                                  dossier.kind,
                                                ),
                                                tone: BrandStatusTone.neutral,
                                                compact: true,
                                              ),
                                            ],
                                          ),
                                          const SizedBox(height: 6),
                                          Text(
                                            dossier.title,
                                            style: theme.textTheme.titleSmall
                                                ?.copyWith(
                                              fontWeight: FontWeight.w700,
                                            ),
                                          ),
                                          const SizedBox(height: 4),
                                          Text(
                                            '${dossier.validFrom}${dossier.validTo != null ? ' → ${dossier.validTo}' : ''}',
                                            style: theme.textTheme.bodySmall
                                                ?.copyWith(
                                              color: theme.colorScheme
                                                  .onSurfaceVariant,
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
                        if (controller.hasMoreDossiers)
                          OutlinedButton(
                            onPressed: () => controller.loadMoreDossiers(
                              unitId: unit.unitId,
                              status:
                                  _statusFilter == 'ALL' ? null : _statusFilter,
                              query: _searchController.text,
                            ),
                            child: Text(strings.loadMoreButton),
                          ),
                      ],
                    ],
                  ),
                ),
        ),
      ),
    );
  }
}
