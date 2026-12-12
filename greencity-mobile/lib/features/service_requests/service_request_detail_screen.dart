import 'dart:async';

import 'package:intl/intl.dart';
import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../../app/theme/app_theme.dart';
import '../../core/auth/session_controller.dart';
import '../../core/i18n/app_strings.dart';
import '../../core/security/device_platform.dart';
import '../../core/security/private_memory_image.dart';
import '../../core/storage/local_stores.dart';
import '../../core/widgets/brand_widgets.dart';
import '../../core/widgets/status_widgets.dart';
import '../assistant/translation_widgets.dart';
import 'service_request_models.dart';
import 'service_requests_controller.dart';

class ServiceRequestDetailScreen extends StatefulWidget {
  const ServiceRequestDetailScreen({
    super.key,
    required this.requestId,
  });

  final String requestId;

  @override
  State<ServiceRequestDetailScreen> createState() =>
      _ServiceRequestDetailScreenState();
}

class _ServiceRequestDetailScreenState
    extends State<ServiceRequestDetailScreen> {
  final TextEditingController _replyController = TextEditingController();

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) {
        return;
      }
      unawaited(
        context.read<ServiceRequestsController>().loadDetail(widget.requestId),
      );
    });
  }

  @override
  void dispose() {
    _replyController.dispose();
    super.dispose();
  }

  Future<void> _openEditDialog(
    BuildContext context,
    ServiceRequestItem request,
    AppStrings strings,
  ) async {
    final titleController = TextEditingController(text: request.title);
    final descController = TextEditingController(text: request.description);
    var priority = request.priority;
    final formKey = GlobalKey<FormState>();
    final controller = context.read<ServiceRequestsController>();

    await showDialog<void>(
      context: context,
      builder: (dialogContext) {
        return StatefulBuilder(
          builder: (dialogContext, setDialogState) {
            return AlertDialog(
              title: Text(strings.editRequestAction),
              content: Form(
                key: formKey,
                child: SingleChildScrollView(
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    children: <Widget>[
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
                      const SizedBox(height: 12),
                      TextFormField(
                        controller: descController,
                        maxLines: 4,
                        decoration: InputDecoration(
                          labelText: strings.requestDescriptionLabel,
                        ),
                        validator: (value) =>
                            (value == null || value.trim().length < 3)
                                ? strings.requestDescriptionLabel
                                : null,
                      ),
                      const SizedBox(height: 12),
                      DropdownButtonFormField<String>(
                        initialValue: priority,
                        decoration: InputDecoration(
                          labelText: strings.requestPriorityLabel,
                        ),
                        items: const <String>['LOW', 'MEDIUM', 'HIGH', 'URGENT']
                            .map(
                              (item) => DropdownMenuItem<String>(
                                value: item,
                                child: Text(strings.priorityLabel(item)),
                              ),
                            )
                            .toList(growable: false),
                        onChanged: (value) {
                          if (value != null) {
                            setDialogState(() => priority = value);
                          }
                        },
                      ),
                    ],
                  ),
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
                    final ok = await controller.updateRequest(
                      requestId: request.id,
                      expectedVersion: request.version,
                      title: titleController.text,
                      description: descController.text,
                      priority: priority,
                    );
                    if (ok && dialogContext.mounted) {
                      Navigator.of(dialogContext).pop();
                    }
                  },
                  child: Text(strings.requestSaveChangesButton),
                ),
              ],
            );
          },
        );
      },
    );

    titleController.dispose();
    descController.dispose();
  }

  Future<void> _uploadEvidence(
    BuildContext context,
    ServiceRequestItem request,
    AppStrings strings,
  ) async {
    final platform = context.read<DevicePlatformBridge>();
    final controller = context.read<ServiceRequestsController>();
    PickedBinaryFile? file;
    try {
      file = await platform.pickImage(
        maxBytes: ServiceRequestsController.maxImageBytes,
      );
    } on PickedFileTooLargeException {
      if (context.mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text(strings.fileTooLargeError)),
        );
      }
      return;
    }
    if (file == null || !context.mounted) {
      return;
    }
    await controller.uploadEvidence(requestId: request.id, file: file);
  }

  Future<void> _openRescheduleDialog(
    BuildContext context,
    ServiceRequestItem request,
    RepairAppointmentView appointment,
    AppStrings strings,
  ) async {
    final reasonController = TextEditingController();
    final formKey = GlobalKey<FormState>();
    var preferredStart = appointment.startsAt.toLocal().add(const Duration(days: 1));
    var preferredEnd = preferredStart.add(const Duration(hours: 2));
    final fmt = DateFormat('dd/MM/yyyy HH:mm');
    final controller = context.read<ServiceRequestsController>();

    await showDialog<void>(
      context: context,
      builder: (dialogContext) {
        return StatefulBuilder(
          builder: (dialogContext, setDialogState) {
            return AlertDialog(
              title: Text(strings.appointmentRescheduleButton),
              content: Form(
                key: formKey,
                child: SingleChildScrollView(
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: <Widget>[
                      OutlinedButton.icon(
                        onPressed: () async {
                          final pickedDate = await showDatePicker(
                            context: dialogContext,
                            initialDate: preferredStart,
                            firstDate: DateTime.now(),
                            lastDate: DateTime.now().add(const Duration(days: 60)),
                          );
                          if (pickedDate == null || !dialogContext.mounted) {
                            return;
                          }
                          final pickedTime = await showTimePicker(
                            context: dialogContext,
                            initialTime: TimeOfDay.fromDateTime(preferredStart),
                          );
                          if (pickedTime == null) {
                            return;
                          }
                          setDialogState(() {
                            preferredStart = DateTime(
                              pickedDate.year,
                              pickedDate.month,
                              pickedDate.day,
                              pickedTime.hour,
                              pickedTime.minute,
                            );
                            preferredEnd = preferredStart.add(const Duration(hours: 2));
                          });
                        },
                        icon: const Icon(Icons.schedule),
                        label: Text(
                          '${fmt.format(preferredStart)} → ${DateFormat('HH:mm').format(preferredEnd)}',
                        ),
                      ),
                      const SizedBox(height: 12),
                      TextFormField(
                        controller: reasonController,
                        maxLines: 3,
                        decoration: InputDecoration(
                          labelText: strings.appointmentReasonLabel,
                        ),
                        validator: (value) =>
                            (value == null || value.trim().length < 3)
                                ? strings.appointmentReasonLabel
                                : null,
                      ),
                    ],
                  ),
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
                    final ok = await controller.rescheduleAppointment(
                      requestId: request.id,
                      expectedVersion: appointment.version,
                      preferredStartsAt: preferredStart,
                      preferredEndsAt: preferredEnd,
                      reason: reasonController.text,
                    );
                    if (ok && dialogContext.mounted) {
                      Navigator.of(dialogContext).pop();
                    }
                  },
                  child: Text(strings.confirmActionButton),
                ),
              ],
            );
          },
        );
      },
    );

    reasonController.dispose();
  }

  Future<void> _openRecheckDialog(
    BuildContext context,
    ServiceRequestItem request,
    AppStrings strings,
  ) async {
    final reasonController = TextEditingController();
    final formKey = GlobalKey<FormState>();
    PickedBinaryFile? attachedPhoto;
    final platform = context.read<DevicePlatformBridge>();
    final controller = context.read<ServiceRequestsController>();

    await showDialog<void>(
      context: context,
      builder: (dialogContext) {
        return StatefulBuilder(
          builder: (dialogContext, setDialogState) {
            return AlertDialog(
              title: Text(strings.recheckDialogTitle),
              content: Form(
                key: formKey,
                child: SingleChildScrollView(
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: <Widget>[
                      TextFormField(
                        controller: reasonController,
                        maxLines: 4,
                        decoration: InputDecoration(
                          labelText: strings.recheckReasonLabel,
                        ),
                        validator: (value) =>
                            (value == null || value.trim().length < 3)
                                ? strings.recheckReasonLabel
                                : null,
                      ),
                      const SizedBox(height: 12),
                      OutlinedButton.icon(
                        onPressed: () async {
                          try {
                            final picked = await platform.pickImage(
                              maxBytes: ServiceRequestsController.maxImageBytes,
                            );
                            if (picked != null) {
                              setDialogState(() => attachedPhoto = picked);
                            }
                          } on PickedFileTooLargeException {
                            if (dialogContext.mounted) {
                              ScaffoldMessenger.of(dialogContext).showSnackBar(
                                SnackBar(content: Text(strings.fileTooLargeError)),
                              );
                            }
                          }
                        },
                        icon: const Icon(Icons.add_a_photo_outlined),
                        label: Text(
                          attachedPhoto == null
                              ? strings.recheckAttachPhotoButton
                              : attachedPhoto!.fileName,
                        ),
                      ),
                    ],
                  ),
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
                    final ok = await controller.submitRecheck(
                      requestId: request.id,
                      expectedVersion: request.version,
                      reason: reasonController.text,
                      photo: attachedPhoto,
                    );
                    if (ok && dialogContext.mounted) {
                      Navigator.of(dialogContext).pop();
                    }
                  },
                  child: Text(strings.confirmActionButton),
                ),
              ],
            );
          },
        );
      },
    );

    reasonController.dispose();
  }

  Future<void> _openRateDialog(
    BuildContext context,
    ServiceRequestItem request,
    AppStrings strings,
  ) async {
    var score = 5;
    final noteController = TextEditingController();
    final controller = context.read<ServiceRequestsController>();

    await showDialog<void>(
      context: context,
      builder: (dialogContext) {
        return StatefulBuilder(
          builder: (dialogContext, setDialogState) {
            return AlertDialog(
              title: Text(strings.rateRequestButton),
              content: Column(
                mainAxisSize: MainAxisSize.min,
                children: <Widget>[
                  Row(
                    mainAxisAlignment: MainAxisAlignment.center,
                    children: List<Widget>.generate(5, (index) {
                      final star = index + 1;
                      return IconButton(
                        onPressed: () => setDialogState(() => score = star),
                        icon: Icon(
                          star <= score
                              ? Icons.star_rounded
                              : Icons.star_border_rounded,
                        ),
                      );
                    }),
                  ),
                  TextField(
                    controller: noteController,
                    decoration: InputDecoration(
                      labelText: strings.supportCsatCommentLabel,
                    ),
                  ),
                ],
              ),
              actions: <Widget>[
                TextButton(
                  onPressed: () => Navigator.of(dialogContext).pop(),
                  child: Text(strings.dismissButton),
                ),
                FilledButton(
                  onPressed: () async {
                    final note = noteController.text.trim();
                    final ok = await controller.submitPortalAction(
                      requestId: request.id,
                      action: 'RATE',
                      expectedVersion: request.version,
                      reason: note.length >= 3
                          ? note
                          : 'Đánh giá chất lượng xử lý $score/5',
                      data: <String, Object>{'score': score},
                    );
                    if (ok && dialogContext.mounted) {
                      Navigator.of(dialogContext).pop();
                    }
                  },
                  child: Text(strings.supportCsatSubmit),
                ),
              ],
            );
          },
        );
      },
    );

    noteController.dispose();
  }

  Future<void> _openComplaintDialog(
    BuildContext context,
    ServiceRequestItem request,
    AppStrings strings,
  ) async {
    final reasonController = TextEditingController();
    final formKey = GlobalKey<FormState>();
    final controller = context.read<ServiceRequestsController>();

    await showDialog<void>(
      context: context,
      builder: (dialogContext) {
        return AlertDialog(
          title: Text(strings.submitComplaintButton),
          content: Form(
            key: formKey,
            child: TextFormField(
              controller: reasonController,
              maxLines: 4,
              decoration: InputDecoration(
                labelText: strings.complaintReasonLabel,
              ),
              validator: (value) => (value == null || value.trim().length < 3)
                  ? strings.complaintReasonLabel
                  : null,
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
                final ok = await controller.submitPortalAction(
                  requestId: request.id,
                  action: 'COMPLAINT',
                  expectedVersion: request.version,
                  reason: reasonController.text,
                );
                if (ok && dialogContext.mounted) {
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

  @override
  Widget build(BuildContext context) {
    final session = context.watch<SessionController>();
    final controller = context.watch<ServiceRequestsController>();
    final prefs = context.watch<DisplayPreferencesController>();
    final strings = AppStrings(prefs.language);
    final theme = Theme.of(context);
    final dateFmt = DateFormat('dd/MM/yyyy HH:mm');
    final detail = controller.activeDetail?.request.id == widget.requestId
        ? controller.activeDetail
        : null;
    final scopeKey =
        '${session.user?.accountId ?? ''}:${session.scopeRevision}:${session.activeUnit?.unitId ?? ''}';

    return Scaffold(
      appBar: AppBar(
        title: Text(detail?.request.code ?? strings.requestsTitle),
        actions: <Widget>[
          if (detail != null)
            IconButton(
              tooltip: detail.request.canEdit
                  ? strings.editRequestAction
                  : strings.requestEditLockedNotice,
              onPressed: detail.request.canEdit && !controller.submitting
                  ? () => _openEditDialog(context, detail.request, strings)
                  : null,
              icon: const Icon(Icons.edit_outlined),
            ),
        ],
      ),
      body: SafeArea(
        child: controller.loadingDetail && detail == null
            ? const Padding(
                padding: EdgeInsets.all(16),
                child: SkeletonCardList(count: 3),
              )
            : detail == null
                ? Center(
                    child: Padding(
                      padding: const EdgeInsets.all(24),
                      child: controller.detailError != null
                          ? ErrorBannerWithCorrelation(
                              error: controller.detailError!,
                              strings: strings,
                              onRetry: () =>
                                  controller.loadDetail(widget.requestId),
                            )
                          : Text(strings.linkedObjectUnavailable),
                    ),
                  )
                : RefreshIndicator(
                    onRefresh: () => controller.loadDetail(widget.requestId),
                    child: ListView(
                      padding: const EdgeInsets.all(16),
                      children: <Widget>[
                        if (controller.actionError != null) ...<Widget>[
                          ErrorBannerWithCorrelation(
                            error: controller.actionError!,
                            strings: strings,
                            onDismiss: controller.clearActionError,
                          ),
                          const SizedBox(height: 12),
                        ],
                        _buildOverviewCard(context, theme, strings, dateFmt, detail),
                        RecordTranslationStrip(
                          resourceType: 'SERVICE_REQUEST',
                          resourceId: detail.request.id,
                        ),
                        const SizedBox(height: 12),
                        if (detail.request.repairAppointment != null &&
                            detail.request.repairAppointment!.status !=
                                'CANCELLED') ...<Widget>[
                          _buildAppointmentCard(
                            context,
                            theme,
                            strings,
                            dateFmt,
                            detail.request,
                            detail.request.repairAppointment!,
                            controller,
                          ),
                          const SizedBox(height: 12),
                        ],
                        if (detail.request.residentResult != null ||
                            detail.request.previousResults.isNotEmpty ||
                            detail.request.status == 'RESOLVED' ||
                            detail.request.status == 'CLOSED') ...<Widget>[
                          _buildResolutionCard(
                            context,
                            theme,
                            strings,
                            dateFmt,
                            detail,
                            controller,
                            scopeKey,
                          ),
                          const SizedBox(height: 12),
                        ],
                        _buildEvidenceCard(
                          context,
                          theme,
                          strings,
                          detail,
                          controller,
                          scopeKey,
                        ),
                        const SizedBox(height: 12),
                        _buildMessagesCard(
                          context,
                          theme,
                          strings,
                          dateFmt,
                          detail,
                          controller,
                        ),
                        if (detail.timeline.isNotEmpty) ...<Widget>[
                          const SizedBox(height: 12),
                          _buildTimelineCard(context, theme, strings, dateFmt, detail),
                        ],
                      ],
                    ),
                  ),
      ),
    );
  }

  Widget _buildOverviewCard(
    BuildContext context,
    ThemeData theme,
    AppStrings strings,
    DateFormat dateFmt,
    ServiceRequestDetailBundle detail,
  ) {
    final request = detail.request;
    final brand = BrandPalette.of(context);
    return Card(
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
                  label: strings.requestStatusLabel(request.status),
                  tone: StatusPill.toneForCode(request.status),
                  compact: true,
                ),
                StatusPill(
                  label: strings.priorityLabel(request.priority),
                  tone: StatusPill.toneForCode(request.priority),
                  compact: true,
                ),
                StatusPill(
                  label: 'v${request.version}',
                  tone: BrandStatusTone.neutral,
                  compact: true,
                ),
                if (detail.messages.complaintOpen)
                  StatusPill(
                    label: strings.complaintOpenBadge,
                    tone: BrandStatusTone.danger,
                    icon: Icons.gavel_outlined,
                    compact: true,
                  ),
              ],
            ),
            const SizedBox(height: 12),
            Text(
              request.title,
              style: theme.textTheme.titleLarge?.copyWith(
                fontWeight: FontWeight.w800,
              ),
            ),
            const SizedBox(height: 8),
            SelectableText(
              request.description,
              style: theme.textTheme.bodyLarge?.copyWith(height: 1.45),
            ),
            const SizedBox(height: 14),
            Container(
              width: double.infinity,
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(
                color: brand.surfaceSoft,
                borderRadius: BorderRadius.circular(14),
                border: Border.all(color: brand.cardBorder),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Text(
                    strings.isEnglish ? 'Processing progress' : 'Tiến trình xử lý',
                    style: theme.textTheme.labelMedium?.copyWith(
                      fontWeight: FontWeight.w700,
                      color: theme.colorScheme.onSurfaceVariant,
                    ),
                  ),
                  const SizedBox(height: 8),
                  WorkflowStepperTimeline(
                    status: request.status,
                    isEnglish: strings.isEnglish,
                  ),
                ],
              ),
            ),
            const SizedBox(height: 12),
            Row(
              children: <Widget>[
                Icon(
                  Icons.timer_outlined,
                  size: 15,
                  color: theme.colorScheme.onSurfaceVariant,
                ),
                const SizedBox(width: 6),
                Expanded(
                  child: Text(
                    'SLA: ${dateFmt.format(request.slaDeadline.toLocal())}',
                    style: theme.textTheme.bodySmall?.copyWith(
                      color: theme.colorScheme.onSurfaceVariant,
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                ),
              ],
            ),
            if (!request.canEdit) ...<Widget>[
              const SizedBox(height: 8),
              Text(
                strings.requestEditLockedNotice,
                style: theme.textTheme.bodySmall?.copyWith(
                  color: theme.colorScheme.onSurfaceVariant,
                ),
              ),
            ],
          ],
        ),
      ),
    );
  }

  Widget _buildAppointmentCard(
    BuildContext context,
    ThemeData theme,
    AppStrings strings,
    DateFormat dateFmt,
    ServiceRequestItem request,
    RepairAppointmentView appointment,
    ServiceRequestsController controller,
  ) {
    final brand = BrandPalette.of(context);
    return Card(
      color: brand.surfaceSoft,
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            SectionHeaderRow(
              icon: Icons.event_available_outlined,
              title: strings.requestAppointmentTitle,
              tint: brand.riverBlue,
            ),
            const SizedBox(height: 10),
            StatusPill(
              label: strings.appointmentStatusLabel(appointment.status),
              tone: StatusPill.toneForCode(appointment.status),
            ),
            const SizedBox(height: 8),
            Text(
              '${dateFmt.format(appointment.startsAt.toLocal())} → ${DateFormat('HH:mm').format(appointment.endsAt.toLocal())}',
              style: theme.textTheme.titleSmall?.copyWith(
                fontWeight: FontWeight.w700,
              ),
            ),
            if (appointment.assignedStaffName != null) ...<Widget>[
              const SizedBox(height: 4),
              Text(strings.assignedStaffLabel(appointment.assignedStaffName!)),
            ],
            if (appointment.staffNote != null &&
                appointment.staffNote!.isNotEmpty) ...<Widget>[
              const SizedBox(height: 4),
              Text(appointment.staffNote!),
            ],
            if (appointment.canResidentRespond) ...<Widget>[
              const SizedBox(height: 12),
              Wrap(
                spacing: 8,
                runSpacing: 8,
                children: <Widget>[
                  FilledButton(
                    onPressed: controller.submitting
                        ? null
                        : () {
                            BrandHaptics.light();
                            unawaited(
                              controller.confirmAppointment(
                                requestId: request.id,
                                expectedVersion: appointment.version,
                              ),
                            );
                          },
                    child: Text(strings.appointmentConfirmButton),
                  ),
                  OutlinedButton(
                    onPressed: controller.submitting
                        ? null
                        : () => _openRescheduleDialog(
                              context,
                              request,
                              appointment,
                              strings,
                            ),
                    child: Text(strings.appointmentRescheduleButton),
                  ),
                ],
              ),
            ],
          ],
        ),
      ),
    );
  }

  Widget _buildResolutionCard(
    BuildContext context,
    ThemeData theme,
    AppStrings strings,
    DateFormat dateFmt,
    ServiceRequestDetailBundle detail,
    ServiceRequestsController controller,
    String scopeKey,
  ) {
    final request = detail.request;
    final result = request.residentResult;
    final brand = BrandPalette.of(context);
    final canComplain = (request.status == 'RESOLVED' || request.status == 'CLOSED') &&
        !detail.messages.complaintOpen;
    final canRate = request.status == 'CLOSED' && detail.messages.csatScore == null;

    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            SectionHeaderRow(
              icon: Icons.task_alt_rounded,
              title: strings.requestResultTitle,
              tint: brand.emerald,
            ),
            if (result?.summary != null && result!.summary!.isNotEmpty) ...<Widget>[
              const SizedBox(height: 10),
              SelectableText(result.summary!),
            ],
            if (result?.photoId != null) ...<Widget>[
              const SizedBox(height: 10),
              _buildZoomableEvidenceTile(
                context,
                signedLinkApiPath:
                    '/resident/service-requests/${request.id}/evidence/${result!.photoId}/signed-link',
                scopeKey: scopeKey,
                title: strings.requestResultTitle,
              ),
            ],
            if (request.residentRecheck != null) ...<Widget>[
              const SizedBox(height: 10),
              Container(
                width: double.infinity,
                padding: const EdgeInsets.all(12),
                decoration: BoxDecoration(
                  color: brand.sunGold.withValues(alpha: 0.14),
                  borderRadius: BorderRadius.circular(12),
                  border: Border.all(color: brand.sunGold.withValues(alpha: 0.32)),
                ),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    StatusPill(
                      label: strings.recheckStateLabel(request.residentRecheck!.state),
                      tone: BrandStatusTone.warning,
                      compact: true,
                    ),
                    const SizedBox(height: 6),
                    Text(request.residentRecheck!.message),
                    if (request.residentRecheck!.reviewNote != null &&
                        request.residentRecheck!.reviewNote!.isNotEmpty) ...<Widget>[
                      const SizedBox(height: 4),
                      Text(request.residentRecheck!.reviewNote!),
                    ],
                  ],
                ),
              ),
            ],
            const SizedBox(height: 12),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: <Widget>[
                if (detail.messages.canConfirm)
                  FilledButton.icon(
                    onPressed: controller.submitting
                        ? null
                        : () {
                            BrandHaptics.light();
                            unawaited(
                              controller.submitPortalAction(
                                requestId: request.id,
                                action: 'CONFIRM',
                                expectedVersion: request.version,
                                reason: 'Cư dân xác nhận đã hoàn tất xử lý.',
                              ),
                            );
                          },
                    icon: const Icon(Icons.check_circle_outline, size: 18),
                    label: Text(strings.confirmResolutionButton),
                  ),
                if (request.canRequestRecheck)
                  FilledButton.tonalIcon(
                    onPressed: controller.submitting
                        ? null
                        : () => _openRecheckDialog(context, request, strings),
                    icon: const Icon(Icons.report_problem_outlined, size: 18),
                    label: Text(strings.stillHasIssueButton),
                  ),
                if (canRate)
                  OutlinedButton.icon(
                    onPressed: controller.submitting
                        ? null
                        : () => _openRateDialog(context, request, strings),
                    icon: const Icon(Icons.star_outline, size: 18),
                    label: Text(strings.rateRequestButton),
                  ),
                if (canComplain)
                  OutlinedButton.icon(
                    onPressed: controller.submitting
                        ? null
                        : () => _openComplaintDialog(context, request, strings),
                    icon: const Icon(Icons.gavel_outlined, size: 18),
                    label: Text(strings.submitComplaintButton),
                  ),
              ],
            ),
            if (detail.messages.csatScore != null) ...<Widget>[
              const SizedBox(height: 10),
              StatusPill(
                label:
                    '${strings.supportCsatRecorded} (${detail.messages.csatScore}/5)',
                tone: BrandStatusTone.emerald,
                icon: Icons.star_rounded,
              ),
            ],
            if (request.previousResults.isNotEmpty) ...<Widget>[
              const Divider(height: 24),
              ExpansionTile(
                tilePadding: EdgeInsets.zero,
                title: Text(
                  '${strings.requestPreviousResultsTitle} (${request.previousResults.length})',
                  style: theme.textTheme.titleSmall?.copyWith(
                    fontWeight: FontWeight.w700,
                  ),
                ),
                children: <Widget>[
                  for (final previous in request.previousResults) ...<Widget>[
                    Container(
                      width: double.infinity,
                      margin: const EdgeInsets.only(bottom: 10),
                      padding: const EdgeInsets.all(12),
                      decoration: BoxDecoration(
                        color: brand.surfaceSoft,
                        borderRadius: BorderRadius.circular(12),
                        border: Border.all(color: brand.cardBorder),
                      ),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: <Widget>[
                          Text(
                            dateFmt.format(previous.publishedAt.toLocal()),
                            style: theme.textTheme.labelSmall,
                          ),
                          if (previous.summary != null &&
                              previous.summary!.isNotEmpty) ...<Widget>[
                            const SizedBox(height: 4),
                            Text(previous.summary!),
                          ],
                          if (previous.photoId != null) ...<Widget>[
                            const SizedBox(height: 8),
                            _buildZoomableEvidenceTile(
                              context,
                              signedLinkApiPath:
                                  '/resident/service-requests/${request.id}/evidence/${previous.photoId}/signed-link',
                              scopeKey: scopeKey,
                              height: 140,
                              title: strings.requestPreviousResultsTitle,
                            ),
                          ],
                        ],
                      ),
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

  Widget _buildZoomableEvidenceTile(
    BuildContext context, {
    required String signedLinkApiPath,
    required String scopeKey,
    required String title,
    double? width,
    double? height,
    double borderRadius = 12,
  }) {
    return InkWell(
      borderRadius: BorderRadius.circular(borderRadius),
      onTap: () {
        BrandHaptics.selection();
        unawaited(
          FullscreenMemoryImageViewer.open(
            context,
            title: title,
            child: PrivateSignedMemoryImage(
              signedLinkApiPath: signedLinkApiPath,
              scopeKey: scopeKey,
              fit: BoxFit.contain,
              borderRadius: 0,
              semanticLabel: title,
            ),
          ),
        );
      },
      child: Stack(
        children: <Widget>[
          PrivateSignedMemoryImage(
            signedLinkApiPath: signedLinkApiPath,
            scopeKey: scopeKey,
            width: width,
            height: height,
            borderRadius: borderRadius,
            semanticLabel: title,
          ),
          Positioned(
            right: 6,
            bottom: 6,
            child: Container(
              padding: const EdgeInsets.all(4),
              decoration: BoxDecoration(
                color: Colors.black.withValues(alpha: 0.56),
                borderRadius: BorderRadius.circular(8),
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
    );
  }

  Widget _buildEvidenceCard(
    BuildContext context,
    ThemeData theme,
    AppStrings strings,
    ServiceRequestDetailBundle detail,
    ServiceRequestsController controller,
    String scopeKey,
  ) {
    final request = detail.request;
    final brand = BrandPalette.of(context);
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            SectionHeaderRow(
              icon: Icons.photo_library_outlined,
              title: strings.requestEvidenceTitle,
              tint: brand.violetAccent,
            ),
            if (request.canEdit) ...<Widget>[
              const SizedBox(height: 8),
              OutlinedButton.icon(
                onPressed: controller.submitting
                    ? null
                    : () => _uploadEvidence(context, request, strings),
                icon: const Icon(Icons.add_photo_alternate_outlined, size: 18),
                label: Text(strings.uploadEvidenceButton),
              ),
            ],
            if (detail.evidence.isEmpty)
              Padding(
                padding: const EdgeInsets.only(top: 10),
                child: Text(
                  strings.isEnglish
                      ? 'No evidence photos uploaded yet.'
                      : 'Chưa có ảnh hiện trường được đính kèm.',
                  style: theme.textTheme.bodySmall?.copyWith(
                    color: theme.colorScheme.onSurfaceVariant,
                  ),
                ),
              )
            else ...<Widget>[
              const SizedBox(height: 12),
              Wrap(
                spacing: 10,
                runSpacing: 10,
                children: detail.evidence
                    .map(
                      (attachment) => _buildZoomableEvidenceTile(
                        context,
                        signedLinkApiPath:
                            '/resident/service-requests/${request.id}/evidence/${attachment.id}/signed-link',
                        scopeKey: scopeKey,
                        width: 112,
                        height: 88,
                        borderRadius: 12,
                        title: attachment.originalName,
                      ),
                    )
                    .toList(growable: false),
              ),
            ],
          ],
        ),
      ),
    );
  }

  Widget _buildMessagesCard(
    BuildContext context,
    ThemeData theme,
    AppStrings strings,
    DateFormat dateFmt,
    ServiceRequestDetailBundle detail,
    ServiceRequestsController controller,
  ) {
    final request = detail.request;
    final brand = BrandPalette.of(context);
    final canReply =
        request.status != 'CLOSED' && request.status != 'CANCELLED';

    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            SectionHeaderRow(
              icon: Icons.forum_outlined,
              title: strings.requestMessagesTitle,
              tint: brand.canopy,
            ),
            const SizedBox(height: 10),
            for (final msg in detail.messages.items) ...<Widget>[
              Container(
                width: double.infinity,
                margin: const EdgeInsets.only(bottom: 8),
                padding: const EdgeInsets.all(12),
                decoration: BoxDecoration(
                  color: brand.surfaceSoft,
                  borderRadius: BorderRadius.circular(14),
                  border: Border.all(color: brand.cardBorder),
                ),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    Row(
                      children: <Widget>[
                        Expanded(
                          child: Text(
                            strings.portalMessageActionLabel(msg.action),
                            style: theme.textTheme.labelMedium?.copyWith(
                              fontWeight: FontWeight.w700,
                              color: theme.colorScheme.primary,
                            ),
                          ),
                        ),
                        Text(
                          dateFmt.format(msg.createdAt.toLocal()),
                          style: theme.textTheme.labelSmall?.copyWith(
                            color: theme.colorScheme.onSurfaceVariant,
                          ),
                        ),
                      ],
                    ),
                    const SizedBox(height: 4),
                    Text(msg.message),
                    RecordTranslationStrip(
                      resourceType: 'REQUEST_MESSAGE',
                      resourceId: msg.id,
                    ),
                  ],
                ),
              ),
            ],
            if (canReply) ...<Widget>[
              const SizedBox(height: 6),
              Row(
                children: <Widget>[
                  Expanded(
                    child: TextField(
                      controller: _replyController,
                      minLines: 1,
                      maxLines: 3,
                      decoration: InputDecoration(
                        hintText: strings.requestReplyHint,
                        isDense: true,
                      ),
                    ),
                  ),
                  const SizedBox(width: 8),
                  FilledButton(
                    onPressed: controller.submitting
                        ? null
                        : () async {
                            final text = _replyController.text.trim();
                            if (text.length < 3) {
                              return;
                            }
                            BrandHaptics.light();
                            final ok = await controller.submitPortalAction(
                              requestId: request.id,
                              action: 'REPLY',
                              expectedVersion: request.version,
                              reason: text,
                            );
                            if (ok) {
                              _replyController.clear();
                            }
                          },
                    child: Text(strings.sendButton),
                  ),
                ],
              ),
            ],
          ],
        ),
      ),
    );
  }

  Widget _buildTimelineCard(
    BuildContext context,
    ThemeData theme,
    AppStrings strings,
    DateFormat dateFmt,
    ServiceRequestDetailBundle detail,
  ) {
    final brand = BrandPalette.of(context);
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            SectionHeaderRow(
              icon: Icons.timeline_rounded,
              title: strings.requestTimelineTitle,
              tint: brand.riverBlue,
            ),
            const SizedBox(height: 10),
            for (int i = 0; i < detail.timeline.length; i++) ...<Widget>[
              Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Column(
                    children: <Widget>[
                      Container(
                        width: 10,
                        height: 10,
                        margin: const EdgeInsets.only(top: 5),
                        decoration: BoxDecoration(
                          shape: BoxShape.circle,
                          color: i == 0 ? brand.canopy : brand.cardBorder,
                        ),
                      ),
                      if (i < detail.timeline.length - 1)
                        Container(
                          width: 2,
                          height: 30,
                          color: brand.cardBorder,
                        ),
                    ],
                  ),
                  const SizedBox(width: 12),
                  Expanded(
                    child: Padding(
                      padding: const EdgeInsets.only(bottom: 12),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: <Widget>[
                          Text(
                            detail.timeline[i].afterStatus != null
                                ? '${strings.requestStatusLabel(detail.timeline[i].afterStatus!)} (${detail.timeline[i].action})'
                                : detail.timeline[i].eventType,
                            style: theme.textTheme.bodyMedium?.copyWith(
                              fontWeight: FontWeight.w600,
                            ),
                          ),
                          const SizedBox(height: 2),
                          Text(
                            dateFmt.format(detail.timeline[i].createdAt.toLocal()),
                            style: theme.textTheme.labelSmall?.copyWith(
                              color: theme.colorScheme.onSurfaceVariant,
                            ),
                          ),
                        ],
                      ),
                    ),
                  ),
                ],
              ),
            ],
          ],
        ),
      ),
    );
  }
}
