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
import 'vehicles_bookings_controller.dart';
import 'vehicles_bookings_models.dart';

class BookingsScreen extends StatefulWidget {
  const BookingsScreen({super.key});

  @override
  State<BookingsScreen> createState() => _BookingsScreenState();
}

class _BookingsScreenState extends State<BookingsScreen>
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
      if (unit != null && unit.permissions.contains('booking')) {
        unawaited(
          context.read<VehiclesBookingsController>().loadBookingData(unit.unitId),
        );
      }
    });
  }

  @override
  void dispose() {
    _tabController.dispose();
    super.dispose();
  }

  Future<void> _openFacilityBookingSheet(
    BuildContext context, {
    required PortalResourceItem facility,
    required String unitId,
    required VehiclesBookingsController controller,
    required AppStrings strings,
  }) async {
    await controller.loadClosures(resourceId: facility.id, unitId: unitId);
    if (!context.mounted) {
      return;
    }
    var start = DateTime.now().add(const Duration(days: 1));
    start = DateTime(start.year, start.month, start.day, 9, 0);
    var end = start.add(const Duration(hours: 2));
    var quantity = 1;
    final fmt = DateFormat('dd/MM/yyyy HH:mm');
    const quickHours = <int>[7, 9, 11, 14, 16, 18];

    bool slotOverlapsClosure(DateTime slotStart, DateTime slotEnd) {
      for (final closure in controller.closures) {
        final cStart = closure.startsAt.toLocal();
        final cEnd = closure.endsAt.toLocal();
        if (slotStart.isBefore(cEnd) && slotEnd.isAfter(cStart)) {
          return true;
        }
      }
      return false;
    }

    await showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      showDragHandle: true,
      builder: (sheetContext) {
        return StatefulBuilder(
          builder: (sheetContext, setSheetState) {
            final avail = controller.availability;
            final sheetTheme = Theme.of(sheetContext);
            final sheetBrand = BrandPalette.of(sheetContext);
            return SafeArea(
              child: Padding(
                padding: const EdgeInsets.fromLTRB(20, 4, 20, 24),
                child: SingleChildScrollView(
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: <Widget>[
                      SectionHeaderRow(
                        icon: Icons.deck_outlined,
                        title: facility.name,
                        tint: sheetBrand.canopy,
                      ),
                      const SizedBox(height: 12),
                      OutlinedButton.icon(
                        onPressed: () async {
                          final date = await showDatePicker(
                            context: sheetContext,
                            initialDate: start,
                            firstDate: DateTime.now(),
                            lastDate: DateTime.now().add(const Duration(days: 90)),
                          );
                          if (date == null || !sheetContext.mounted) {
                            return;
                          }
                          final time = await showTimePicker(
                            context: sheetContext,
                            initialTime: TimeOfDay.fromDateTime(start),
                          );
                          if (time == null) {
                            return;
                          }
                          BrandHaptics.selection();
                          setSheetState(() {
                            start = DateTime(
                              date.year,
                              date.month,
                              date.day,
                              time.hour,
                              time.minute,
                            );
                            end = start.add(const Duration(hours: 2));
                          });
                        },
                        icon: const Icon(Icons.schedule),
                        label: Text(
                          '${fmt.format(start)} → ${DateFormat('HH:mm').format(end)}',
                        ),
                      ),
                      const SizedBox(height: 12),
                      Text(
                        strings.isEnglish ? 'Quick time slots' : 'Khung giờ nhanh',
                        style: sheetTheme.textTheme.labelMedium?.copyWith(
                          fontWeight: FontWeight.w700,
                          color: sheetTheme.colorScheme.onSurfaceVariant,
                        ),
                      ),
                      const SizedBox(height: 8),
                      Wrap(
                        spacing: 8,
                        runSpacing: 8,
                        children: quickHours.map((hour) {
                          final slotStart = DateTime(
                            start.year,
                            start.month,
                            start.day,
                            hour,
                            0,
                          );
                          final slotEnd = slotStart.add(const Duration(hours: 2));
                          final closed = slotOverlapsClosure(slotStart, slotEnd);
                          final selected =
                              start.hour == hour && start.minute == 0 && end.hour == hour + 2;
                          final label =
                              '${hour.toString().padLeft(2, '0')}:00–${(hour + 2).toString().padLeft(2, '0')}:00';
                          return ChoiceChip(
                            label: Text(label),
                            avatar: closed
                                ? Icon(
                                    Icons.block_outlined,
                                    size: 15,
                                    color: sheetBrand.coralAlert,
                                  )
                                : null,
                            selected: selected,
                            onSelected: closed
                                ? null
                                : (_) {
                                    BrandHaptics.selection();
                                    setSheetState(() {
                                      start = slotStart;
                                      end = slotEnd;
                                    });
                                  },
                          );
                        }).toList(growable: false),
                      ),
                      const SizedBox(height: 12),
                      Row(
                        children: <Widget>[
                          Expanded(child: Text(strings.eventQuantityLabel)),
                          IconButton(
                            onPressed: quantity > 1
                                ? () {
                                    BrandHaptics.selection();
                                    setSheetState(() => quantity -= 1);
                                  }
                                : null,
                            icon: const Icon(Icons.remove_circle_outline),
                          ),
                          Text(
                            '$quantity',
                            style: BrandTypography.tabular(
                              sheetTheme.textTheme.titleMedium?.copyWith(
                                fontWeight: FontWeight.w700,
                              ),
                            ),
                          ),
                          IconButton(
                            onPressed: () {
                              BrandHaptics.selection();
                              setSheetState(() => quantity += 1);
                            },
                            icon: const Icon(Icons.add_circle_outline),
                          ),
                        ],
                      ),
                      OutlinedButton.icon(
                        onPressed: () async {
                          BrandHaptics.selection();
                          await controller.checkAvailability(
                            resourceId: facility.id,
                            unitId: unitId,
                            startsAt: start,
                            endsAt: end,
                          );
                          if (sheetContext.mounted) {
                            setSheetState(() {});
                          }
                        },
                        icon: const Icon(Icons.event_available_outlined, size: 18),
                        label: Text(strings.checkAvailabilityButton),
                      ),
                      if (avail != null) ...<Widget>[
                        const SizedBox(height: 10),
                        Align(
                          alignment: Alignment.centerLeft,
                          child: StatusPill(
                            label: avail.blocked
                                ? strings.closuresTitle
                                : '${avail.available} / ${avail.capacity} ${strings.isEnglish ? 'slots left' : 'chỗ trống'}',
                            tone: avail.blocked
                                ? BrandStatusTone.danger
                                : BrandStatusTone.emerald,
                            icon: avail.blocked
                                ? Icons.block_outlined
                                : Icons.check_circle_outline,
                          ),
                        ),
                      ],
                      if (controller.closures.isNotEmpty) ...<Widget>[
                        const SizedBox(height: 12),
                        Container(
                          padding: const EdgeInsets.all(12),
                          decoration: BoxDecoration(
                            color: sheetBrand.surfaceSoft,
                            borderRadius: BorderRadius.circular(12),
                            border: Border.all(color: sheetBrand.cardBorder),
                          ),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: <Widget>[
                              Text(
                                strings.closuresTitle,
                                style: sheetTheme.textTheme.labelLarge?.copyWith(
                                  fontWeight: FontWeight.w700,
                                ),
                              ),
                              const SizedBox(height: 4),
                              for (final closure in controller.closures.take(3))
                                Text(
                                  '${fmt.format(closure.startsAt.toLocal())} → ${fmt.format(closure.endsAt.toLocal())}: ${closure.reason}',
                                  style: sheetTheme.textTheme.bodySmall,
                                ),
                            ],
                          ),
                        ),
                      ],
                      const SizedBox(height: 14),
                      FilledButton(
                        onPressed: controller.submitting
                            ? null
                            : () async {
                                final created = await controller.createBooking(
                                  unitId: unitId,
                                  resourceId: facility.id,
                                  startsAt: start,
                                  endsAt: end,
                                  quantity: quantity,
                                );
                                if (created != null && sheetContext.mounted) {
                                  BrandHaptics.light();
                                  Navigator.of(sheetContext).pop();
                                }
                              },
                        child: Text(strings.bookFacilityButton),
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
    final canBook = unit?.permissions.contains('booking') ?? false;
    final fmt = DateFormat('dd/MM/yyyy HH:mm');
    final currency = NumberFormat.decimalPattern('vi_VN');

    return Scaffold(
      appBar: AppBar(
        title: Text(strings.bookingsTabFacilities),
        bottom: TabBar(
          controller: _tabController,
          tabs: <Tab>[
            Tab(text: strings.bookingsTabFacilities),
            Tab(text: strings.bookingsTabMyBookings),
          ],
        ),
      ),
      body: SafeArea(
        child: unit == null || !canBook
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
                          onRefresh: () => controller.loadBookingData(unit.unitId),
                          child: ListView(
                            padding: const EdgeInsets.all(16),
                            children: <Widget>[
                              if (controller.loadingBookings &&
                                  controller.facilities.isEmpty)
                                const SkeletonCardList(count: 3)
                              else if (controller.facilities.isEmpty)
                                Card(
                                  child: IllustratedEmptyState(
                                    imageAsset: BrandAssets.emptyBookings,
                                    message: strings.isEnglish
                                        ? 'No shared facilities available yet'
                                        : 'Chưa có tiện ích nội khu khả dụng',
                                    imageSize: 132,
                                  ),
                                )
                              else ...<Widget>[
                                SectionHeaderRow(
                                  icon: Icons.deck_outlined,
                                  title: strings.bookingsTabFacilities,
                                  tint: brand.canopy,
                                ),
                                const SizedBox(height: 10),
                                for (final facility in controller.facilities) ...<Widget>[
                                  Card(
                                    child: InkWell(
                                      borderRadius: BorderRadius.circular(18),
                                      onTap: () => _openFacilityBookingSheet(
                                        context,
                                        facility: facility,
                                        unitId: unit.unitId,
                                        controller: controller,
                                        strings: strings,
                                      ),
                                      child: Padding(
                                        padding: const EdgeInsets.all(14),
                                        child: Row(
                                          children: <Widget>[
                                            FeatureIconBadge(
                                              icon: Icons.deck_outlined,
                                              tint: brand.canopy,
                                            ),
                                            const SizedBox(width: 12),
                                            Expanded(
                                              child: Column(
                                                crossAxisAlignment:
                                                    CrossAxisAlignment.start,
                                                children: <Widget>[
                                                  Row(
                                                    children: <Widget>[
                                                      Expanded(
                                                        child: Text(
                                                          facility.name,
                                                          style: theme.textTheme.titleSmall
                                                              ?.copyWith(
                                                            fontWeight: FontWeight.w700,
                                                          ),
                                                        ),
                                                      ),
                                                      const SizedBox(width: 6),
                                                      StatusPill(
                                                        label: facility.status,
                                                        tone: StatusPill.toneForCode(
                                                          facility.status,
                                                        ),
                                                        compact: true,
                                                      ),
                                                    ],
                                                  ),
                                                  const SizedBox(height: 6),
                                                  Text(
                                                    '${currency.format(facility.feeVnd)} VND · ${strings.isEnglish ? 'Deposit' : 'Cọc'} ${currency.format(facility.depositVnd)} VND',
                                                    style: BrandTypography.tabular(
                                                      theme.textTheme.bodySmall?.copyWith(
                                                        color: theme.colorScheme
                                                            .onSurfaceVariant,
                                                        fontWeight: FontWeight.w600,
                                                      ),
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
                            ],
                          ),
                        ),
                        RefreshIndicator(
                          onRefresh: () => controller.loadBookingData(unit.unitId),
                          child: ListView(
                            padding: const EdgeInsets.all(16),
                            children: <Widget>[
                              if (controller.loadingBookings &&
                                  controller.bookings.isEmpty)
                                const SkeletonCardList(count: 2)
                              else if (controller.bookings.isEmpty)
                                Card(
                                  child: IllustratedEmptyState(
                                    imageAsset: BrandAssets.emptyBookings,
                                    message: strings.isEnglish
                                        ? 'No facility bookings yet'
                                        : 'Bạn chưa có lượt đặt tiện ích nào',
                                    subtitle: strings.isEnglish
                                        ? 'Switch to Facilities to choose a time slot.'
                                        : 'Chuyển sang tab Tiện ích để chọn khung giờ phù hợp.',
                                    imageSize: 132,
                                  ),
                                )
                              else ...<Widget>[
                                SectionHeaderRow(
                                  icon: Icons.event_available_rounded,
                                  title: strings.bookingsTabMyBookings,
                                  tint: brand.riverBlue,
                                ),
                                const SizedBox(height: 10),
                                for (final booking in controller.bookings) ...<Widget>[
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
                                                icon: Icons.event_available_rounded,
                                                tint: brand.riverBlue,
                                                size: 40,
                                                iconSize: 20,
                                                borderRadius: 12,
                                              ),
                                              const SizedBox(width: 12),
                                              Expanded(
                                                child: Column(
                                                  crossAxisAlignment:
                                                      CrossAxisAlignment.start,
                                                  children: <Widget>[
                                                    Text(
                                                      '${fmt.format(booking.startsAt.toLocal())} → ${DateFormat('HH:mm').format(booking.endsAt.toLocal())}',
                                                      style: BrandTypography.tabular(
                                                        theme.textTheme.titleSmall?.copyWith(
                                                          fontWeight: FontWeight.w700,
                                                        ),
                                                      ),
                                                    ),
                                                    const SizedBox(height: 6),
                                                    StatusPill(
                                                      label: booking.status,
                                                      tone: StatusPill.toneForCode(
                                                        booking.status,
                                                      ),
                                                      compact: true,
                                                    ),
                                                  ],
                                                ),
                                              ),
                                            ],
                                          ),
                                          if (booking.canConfirmDeposit ||
                                              booking.canCancel) ...<Widget>[
                                            const SizedBox(height: 12),
                                            Wrap(
                                              spacing: 8,
                                              runSpacing: 8,
                                              children: <Widget>[
                                                if (booking.canConfirmDeposit)
                                                  FilledButton(
                                                    onPressed: controller.submitting
                                                        ? null
                                                        : () {
                                                            BrandHaptics.light();
                                                            unawaited(
                                                              controller.submitBookingAction(
                                                                bookingId: booking.id,
                                                                unitId: unit.unitId,
                                                                action: 'CONFIRM',
                                                                expectedVersion:
                                                                    booking.version,
                                                                reason:
                                                                    'Xác nhận cọc đặt tiện ích.',
                                                              ),
                                                            );
                                                          },
                                                    child: Text(
                                                      strings.confirmBookingDepositButton,
                                                    ),
                                                  ),
                                                if (booking.canCancel)
                                                  OutlinedButton(
                                                    onPressed: controller.submitting
                                                        ? null
                                                        : () {
                                                            BrandHaptics.light();
                                                            unawaited(
                                                              controller.submitBookingAction(
                                                                bookingId: booking.id,
                                                                unitId: unit.unitId,
                                                                action: 'CANCEL',
                                                                expectedVersion:
                                                                    booking.version,
                                                                reason:
                                                                    'Cư dân hủy lượt đặt tiện ích.',
                                                              ),
                                                            );
                                                          },
                                                    child:
                                                        Text(strings.cancelBookingButton),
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
                      ],
                    ),
                  ),
                ],
              ),
      ),
    );
  }
}
