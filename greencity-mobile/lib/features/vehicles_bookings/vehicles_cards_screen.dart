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
import 'vehicles_bookings_controller.dart';

class VehiclesCardsScreen extends StatefulWidget {
  const VehiclesCardsScreen({super.key});

  @override
  State<VehiclesCardsScreen> createState() => _VehiclesCardsScreenState();
}

class _VehiclesCardsScreenState extends State<VehiclesCardsScreen>
    with SingleTickerProviderStateMixin {
  late final TabController _tabController;

  @override
  void initState() {
    super.initState();
    _tabController = TabController(length: 2, vsync: this);
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) {
        return;
      }
      final unit = context.read<SessionController>().activeUnit;
      if (unit != null && unit.permissions.contains('parking')) {
        unawaited(
          context.read<VehiclesBookingsController>().loadParkingData(unit.unitId),
        );
      }
    });
  }

  @override
  void dispose() {
    _tabController.dispose();
    super.dispose();
  }

  Future<void> _openRegisterVehicleDialog(
    BuildContext context,
    String unitId,
    VehiclesBookingsController controller,
    AppStrings strings,
  ) async {
    final openLots = controller.parkingLots
        .where((lot) => lot.status == 'OPEN')
        .toList(growable: false);
    if (openLots.isEmpty) {
      return;
    }
    var selectedLotId = openLots.first.id;
    var selectedVehicleType = openLots.first.allowedVehicleTypes.first;
    final plateController = TextEditingController();

    await showDialog<void>(
      context: context,
      builder: (dialogContext) {
        return StatefulBuilder(
          builder: (dialogContext, setDialogState) {
            final currentLot = openLots.firstWhere(
              (lot) => lot.id == selectedLotId,
              orElse: () => openLots.first,
            );
            final types = currentLot.allowedVehicleTypes;
            if (!types.contains(selectedVehicleType)) {
              selectedVehicleType = types.first;
            }
            return AlertDialog(
              title: Text(strings.registerVehicleButton),
              content: SingleChildScrollView(
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: <Widget>[
                    DropdownButtonFormField<String>(
                      initialValue: selectedLotId,
                      decoration: InputDecoration(labelText: strings.parkingLotLabel),
                      items: openLots
                          .map(
                            (lot) => DropdownMenuItem<String>(
                              value: lot.id,
                              child: Text(lot.name),
                            ),
                          )
                          .toList(growable: false),
                      onChanged: (value) {
                        if (value != null) {
                          setDialogState(() => selectedLotId = value);
                        }
                      },
                    ),
                    const SizedBox(height: 10),
                    DropdownButtonFormField<String>(
                      initialValue: selectedVehicleType,
                      decoration: InputDecoration(labelText: strings.vehicleTypeLabel),
                      items: types
                          .map(
                            (type) => DropdownMenuItem<String>(
                              value: type,
                              child: Text(type),
                            ),
                          )
                          .toList(growable: false),
                      onChanged: (value) {
                        if (value != null) {
                          setDialogState(() => selectedVehicleType = value);
                        }
                      },
                    ),
                    const SizedBox(height: 10),
                    TextField(
                      controller: plateController,
                      decoration: InputDecoration(labelText: strings.licensePlateLabel),
                    ),
                  ],
                ),
              ),
              actions: <Widget>[
                TextButton(
                  onPressed: () => Navigator.of(dialogContext).pop(),
                  child: Text(strings.dismissButton),
                ),
                FilledButton(
                  onPressed: () async {
                    if (plateController.text.trim().length < 3) {
                      return;
                    }
                    final created = await controller.registerVehicle(
                      unitId: unitId,
                      resourceId: selectedLotId,
                      plate: plateController.text,
                      vehicleType: selectedVehicleType,
                    );
                    if (created != null && dialogContext.mounted) {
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
      },
    );

    plateController.dispose();
  }

  Future<void> _promptReasonAndRun(
    BuildContext context, {
    required String title,
    required AppStrings strings,
    required Future<bool> Function(String reason) onSubmit,
  }) async {
    final reasonController = TextEditingController();
    await showDialog<void>(
      context: context,
      builder: (dialogContext) {
        return AlertDialog(
          title: Text(title),
          content: TextField(
            controller: reasonController,
            maxLines: 3,
            decoration: InputDecoration(labelText: strings.actionReasonLabel),
          ),
          actions: <Widget>[
            TextButton(
              onPressed: () => Navigator.of(dialogContext).pop(),
              child: Text(strings.dismissButton),
            ),
            FilledButton(
              onPressed: () async {
                final reason = reasonController.text.trim().length >= 3
                    ? reasonController.text.trim()
                    : title;
                final ok = await onSubmit(reason);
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

  IconData _vehicleIcon(String type) {
    final upper = type.trim().toUpperCase();
    if (upper.contains('MOTO') || upper.contains('MOTOR')) {
      return Icons.two_wheeler_outlined;
    }
    if (upper.contains('BIKE') || upper.contains('BICYCLE')) {
      return Icons.pedal_bike_outlined;
    }
    if (upper.contains('CAR') || upper.contains('AUTO') || upper.contains('Ô TÔ')) {
      return Icons.directions_car_filled_outlined;
    }
    return Icons.local_parking_outlined;
  }

  @override
  Widget build(BuildContext context) {
    final session = context.watch<SessionController>();
    final controller = context.watch<VehiclesBookingsController>();
    final prefs = context.watch<DisplayPreferencesController>();
    final strings = AppStrings(prefs.language);
    final theme = Theme.of(context);
    final brand = BrandPalette.of(context);
    final unit = session.activeUnit;
    final canParking = unit?.permissions.contains('parking') ?? false;

    return Scaffold(
      appBar: AppBar(
        title: Text(strings.servicesVehiclesTitle),
        bottom: TabBar(
          controller: _tabController,
          tabs: <Tab>[
            Tab(text: strings.vehiclesTabTitle),
            Tab(text: strings.accessCardsTabTitle),
          ],
        ),
      ),
      floatingActionButton: unit != null && canParking && controller.parkingLots.isNotEmpty
          ? FloatingActionButton.extended(
              onPressed: controller.submitting
                  ? null
                  : () => _openRegisterVehicleDialog(
                        context,
                        unit.unitId,
                        controller,
                        strings,
                      ),
              icon: const Icon(Icons.directions_car_outlined),
              label: Text(strings.registerVehicleButton),
            )
          : null,
      body: SafeArea(
        child: unit == null || !canParking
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
                        RefreshIndicator(
                          onRefresh: () => controller.loadParkingData(unit.unitId),
                          child: ListView(
                            padding: const EdgeInsets.fromLTRB(16, 12, 16, 88),
                            children: <Widget>[
                              if (controller.loadingParking &&
                                  controller.vehicles.isEmpty)
                                const SkeletonCardList(count: 3)
                              else if (controller.vehicles.isEmpty)
                                Card(
                                  child: IllustratedEmptyState(
                                    imageAsset: BrandAssets.emptyBookings,
                                    message: strings.isEnglish
                                        ? 'No registered vehicles yet'
                                        : 'Chưa có phương tiện nào được đăng ký',
                                    subtitle: strings.isEnglish
                                        ? 'Use the register button below to request a parking slot.'
                                        : 'Nhấn nút đăng ký bên dưới để gửi yêu cầu giữ xe cho căn hộ.',
                                    imageSize: 132,
                                  ),
                                )
                              else ...<Widget>[
                                SectionHeaderRow(
                                  icon: Icons.directions_car_outlined,
                                  title: strings.vehiclesTabTitle,
                                  tint: brand.canopy,
                                ),
                                const SizedBox(height: 10),
                                for (final vehicle in controller.vehicles) ...<Widget>[
                                  Card(
                                    child: Padding(
                                      padding: const EdgeInsets.all(16),
                                      child: Column(
                                        crossAxisAlignment: CrossAxisAlignment.start,
                                        children: <Widget>[
                                          Row(
                                            crossAxisAlignment: CrossAxisAlignment.start,
                                            children: <Widget>[
                                              FeatureIconBadge(
                                                icon: _vehicleIcon(vehicle.vehicleType),
                                                tint: brand.canopy,
                                              ),
                                              const SizedBox(width: 12),
                                              Expanded(
                                                child: Column(
                                                  crossAxisAlignment:
                                                      CrossAxisAlignment.start,
                                                  children: <Widget>[
                                                    Container(
                                                      padding: const EdgeInsets.symmetric(
                                                        horizontal: 10,
                                                        vertical: 4,
                                                      ),
                                                      decoration: BoxDecoration(
                                                        color: brand.surfaceSoft,
                                                        borderRadius:
                                                            BorderRadius.circular(8),
                                                        border: Border.all(
                                                          color: brand.cardBorder,
                                                          width: 1.4,
                                                        ),
                                                      ),
                                                      child: Text(
                                                        vehicle.plate,
                                                        style: theme.textTheme.titleMedium
                                                            ?.copyWith(
                                                          fontWeight: FontWeight.w800,
                                                          letterSpacing: 0.8,
                                                        ),
                                                      ),
                                                    ),
                                                    const SizedBox(height: 6),
                                                    Wrap(
                                                      spacing: 6,
                                                      runSpacing: 6,
                                                      crossAxisAlignment:
                                                          WrapCrossAlignment.center,
                                                      children: <Widget>[
                                                        StatusPill(
                                                          label: vehicle.status,
                                                          tone: StatusPill.toneForCode(
                                                            vehicle.status,
                                                          ),
                                                          compact: true,
                                                        ),
                                                        StatusPill(
                                                          label: vehicle.vehicleType,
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
                                          if (vehicle.canConfirmOffer ||
                                              vehicle.canPause ||
                                              vehicle.canResume ||
                                              vehicle.canCancel) ...<Widget>[
                                            const SizedBox(height: 12),
                                            Wrap(
                                              spacing: 8,
                                              runSpacing: 8,
                                              children: <Widget>[
                                                if (vehicle.canConfirmOffer)
                                                  FilledButton(
                                                    onPressed: controller.submitting
                                                        ? null
                                                        : () => _promptReasonAndRun(
                                                              context,
                                                              title:
                                                                  strings.confirmSlotAction,
                                                              strings: strings,
                                                              onSubmit: (reason) =>
                                                                  controller
                                                                      .submitVehicleAction(
                                                                vehicleId: vehicle.id,
                                                                unitId: unit.unitId,
                                                                action: 'CONFIRM',
                                                                expectedVersion:
                                                                    vehicle.version,
                                                                reason: reason,
                                                              ),
                                                            ),
                                                    child: Text(strings.confirmSlotAction),
                                                  ),
                                                if (vehicle.canPause)
                                                  OutlinedButton(
                                                    onPressed: controller.submitting
                                                        ? null
                                                        : () => _promptReasonAndRun(
                                                              context,
                                                              title:
                                                                  strings.pauseVehicleAction,
                                                              strings: strings,
                                                              onSubmit: (reason) =>
                                                                  controller
                                                                      .submitVehicleAction(
                                                                vehicleId: vehicle.id,
                                                                unitId: unit.unitId,
                                                                action: 'PAUSE',
                                                                expectedVersion:
                                                                    vehicle.version,
                                                                reason: reason,
                                                              ),
                                                            ),
                                                    child: Text(strings.pauseVehicleAction),
                                                  ),
                                                if (vehicle.canResume)
                                                  FilledButton.tonal(
                                                    onPressed: controller.submitting
                                                        ? null
                                                        : () => _promptReasonAndRun(
                                                              context,
                                                              title: strings
                                                                  .resumeVehicleAction,
                                                              strings: strings,
                                                              onSubmit: (reason) =>
                                                                  controller
                                                                      .submitVehicleAction(
                                                                vehicleId: vehicle.id,
                                                                unitId: unit.unitId,
                                                                action: 'RESUME',
                                                                expectedVersion:
                                                                    vehicle.version,
                                                                reason: reason,
                                                              ),
                                                            ),
                                                    child:
                                                        Text(strings.resumeVehicleAction),
                                                  ),
                                                if (vehicle.canCancel)
                                                  TextButton(
                                                    onPressed: controller.submitting
                                                        ? null
                                                        : () => _promptReasonAndRun(
                                                              context,
                                                              title: strings
                                                                  .cancelVehicleAction,
                                                              strings: strings,
                                                              onSubmit: (reason) =>
                                                                  controller
                                                                      .submitVehicleAction(
                                                                vehicleId: vehicle.id,
                                                                unitId: unit.unitId,
                                                                action: 'CANCEL',
                                                                expectedVersion:
                                                                    vehicle.version,
                                                                reason: reason,
                                                              ),
                                                            ),
                                                    child:
                                                        Text(strings.cancelVehicleAction),
                                                  ),
                                              ],
                                            ),
                                          ],
                                        ],
                                      ),
                                    ),
                                  ),
                                  const SizedBox(height: 10),
                                ],
                              ],
                            ],
                          ),
                        ),
                        RefreshIndicator(
                          onRefresh: () => controller.loadParkingData(unit.unitId),
                          child: ListView(
                            padding: const EdgeInsets.all(16),
                            children: <Widget>[
                              if (controller.loadingParking &&
                                  controller.credentials.isEmpty)
                                const SkeletonCardList(count: 2)
                              else if (controller.credentials.isEmpty)
                                Card(
                                  child: IllustratedEmptyState(
                                    imageAsset: BrandAssets.emptyBookings,
                                    message: strings.isEnglish
                                        ? 'No access cards issued yet'
                                        : 'Chưa có thẻ cư dân hoặc thẻ thang máy',
                                    imageSize: 132,
                                  ),
                                )
                              else ...<Widget>[
                                SectionHeaderRow(
                                  icon: Icons.badge_outlined,
                                  title: strings.accessCardsTabTitle,
                                  tint: brand.riverBlue,
                                ),
                                const SizedBox(height: 10),
                                for (final card in controller.credentials) ...<Widget>[
                                  Card(
                                    child: Padding(
                                      padding: const EdgeInsets.all(16),
                                      child: Column(
                                        crossAxisAlignment: CrossAxisAlignment.start,
                                        children: <Widget>[
                                          Row(
                                            children: <Widget>[
                                              FeatureIconBadge(
                                                icon: Icons.credit_card_rounded,
                                                tint: brand.riverBlue,
                                              ),
                                              const SizedBox(width: 12),
                                              Expanded(
                                                child: Column(
                                                  crossAxisAlignment:
                                                      CrossAxisAlignment.start,
                                                  children: <Widget>[
                                                    Text(
                                                      card.code,
                                                      style: theme.textTheme.titleMedium
                                                          ?.copyWith(
                                                        fontWeight: FontWeight.w800,
                                                        letterSpacing: 0.5,
                                                      ),
                                                    ),
                                                    const SizedBox(height: 4),
                                                    Wrap(
                                                      spacing: 6,
                                                      runSpacing: 4,
                                                      crossAxisAlignment:
                                                          WrapCrossAlignment.center,
                                                      children: <Widget>[
                                                        StatusPill(
                                                          label: card.status,
                                                          tone: StatusPill.toneForCode(
                                                            card.status,
                                                          ),
                                                          compact: true,
                                                        ),
                                                        if (card.validTo != null)
                                                          Text(
                                                            '${strings.isEnglish ? 'Valid to' : 'Hạn thẻ'}: ${card.validTo}',
                                                            style: theme.textTheme.bodySmall
                                                                ?.copyWith(
                                                              color: theme.colorScheme
                                                                  .onSurfaceVariant,
                                                            ),
                                                          ),
                                                      ],
                                                    ),
                                                  ],
                                                ),
                                              ),
                                            ],
                                          ),
                                          if (card.canReportLost) ...<Widget>[
                                            const SizedBox(height: 12),
                                            Align(
                                              alignment: Alignment.centerRight,
                                              child: FilledButton.tonalIcon(
                                                onPressed: controller.submitting
                                                    ? null
                                                    : () => _promptReasonAndRun(
                                                          context,
                                                          title: strings
                                                              .reportLostCardAction,
                                                          strings: strings,
                                                          onSubmit: (reason) => controller
                                                              .reportLostCredential(
                                                            credentialId: card.id,
                                                            unitId: unit.unitId,
                                                            expectedVersion: card.version,
                                                            reason: reason,
                                                          ),
                                                        ),
                                                icon: const Icon(
                                                  Icons.report_gmailerrorred_outlined,
                                                  size: 18,
                                                ),
                                                label:
                                                    Text(strings.reportLostCardAction),
                                              ),
                                            ),
                                          ],
                                        ],
                                      ),
                                    ),
                                  ),
                                  const SizedBox(height: 10),
                                ],
                              ],
                            ],
                          ),
                        ),
                      ],
                    ),
                  ),
                ],
              ),
      ),
    );
  }
}
