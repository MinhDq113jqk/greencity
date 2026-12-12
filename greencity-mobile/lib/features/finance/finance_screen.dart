import 'dart:async';
import 'dart:convert';

import 'package:flutter/services.dart';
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
import 'finance_controller.dart';
import 'finance_models.dart';

class FinanceScreen extends StatefulWidget {
  const FinanceScreen({super.key});

  @override
  State<FinanceScreen> createState() => _FinanceScreenState();
}

class _FinanceScreenState extends State<FinanceScreen>
    with SingleTickerProviderStateMixin {
  late final TabController _tabController;
  final NumberFormat _vndFormat = NumberFormat.decimalPattern('vi_VN');

  @override
  void initState() {
    super.initState();
    final session = context.read<SessionController>();
    final unit = session.activeUnit;
    final canFinance = unit?.permissions.contains('finance') ?? false;
    final canPayment = unit?.permissions.contains('payment') ?? false;
    _tabController = TabController(
      length: 4,
      initialIndex: (!canFinance && canPayment) ? 1 : 0,
      vsync: this,
    );
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) {
        return;
      }
      _loadAll();
    });
  }

  @override
  void dispose() {
    _tabController.dispose();
    super.dispose();
  }

  void _loadAll() {
    final session = context.read<SessionController>();
    final unit = session.activeUnit;
    final user = session.user;
    if (unit == null) {
      return;
    }
    final controller = context.read<FinanceController>();
    if (unit.permissions.contains('finance')) {
      unawaited(controller.loadBillingOverview(unitId: unit.unitId));
      unawaited(controller.loadAddonsAndDeposits(unit.unitId));
    }
    if (unit.permissions.contains('payment') && user != null) {
      final allowedIds = (session.portalProfile?.units ?? const [])
          .where((u) => u.permissions.contains('payment'))
          .map((u) => u.unitId)
          .toSet();
      unawaited(
        controller.loadPaymentData(
          unitId: unit.unitId,
          accountId: user.accountId,
          siteId: user.activeSiteId ?? '',
          allowedUnitIds: allowedIds,
        ),
      );
    }
  }

  String _formatVnd(int amount) => '${_vndFormat.format(amount)} ₫';

  @override
  Widget build(BuildContext context) {
    final session = context.watch<SessionController>();
    final controller = context.watch<FinanceController>();
    final prefs = context.watch<DisplayPreferencesController>();
    final strings = AppStrings(prefs.language);
    final unit = session.activeUnit;
    final canFinance = unit?.permissions.contains('finance') ?? false;
    final canPayment = unit?.permissions.contains('payment') ?? false;

    return Scaffold(
      appBar: AppBar(
        title: Text(strings.servicesFinanceTitle),
        bottom: TabBar(
          controller: _tabController,
          labelPadding: const EdgeInsets.symmetric(horizontal: 6),
          isScrollable: MediaQuery.textScalerOf(context).scale(1) > 1.25,
          tabAlignment: MediaQuery.textScalerOf(context).scale(1) > 1.25
              ? TabAlignment.start
              : TabAlignment.fill,
          tabs: <Tab>[
            Tab(text: strings.isEnglish ? 'Billing' : 'Công nợ'),
            Tab(text: strings.financeTabPayments),
            Tab(text: strings.isEnglish ? 'Add-ons' : 'Dịch vụ'),
            Tab(text: strings.isEnglish ? 'Deposits' : 'Tiền cọc'),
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
                      canFinance
                          ? _buildOverviewTab(
                              context,
                              controller,
                              strings,
                              unit.unitId,
                            )
                          : _permissionDenied(strings),
                      canPayment
                          ? SecureScreenScope(
                              child: _buildPaymentsTab(
                                context,
                                session,
                                controller,
                                strings,
                                unit.unitId,
                                unit.displayLabel,
                              ),
                            )
                          : _permissionDenied(strings),
                      canFinance
                          ? _buildAddonsTab(
                              context,
                              controller,
                              strings,
                              unit.unitId,
                            )
                          : _permissionDenied(strings),
                      canFinance
                          ? _buildDepositsTab(
                              context,
                              controller,
                              strings,
                              unit.unitId,
                            )
                          : _permissionDenied(strings),
                    ],
                  ),
                ),
              ],
            ),
    );
  }

  Widget _permissionDenied(AppStrings strings) {
    return Center(
      child: Padding(
        padding: const EdgeInsets.all(24),
        child: Text(
          strings.isEnglish
              ? 'This apartment does not grant permission for this finance section.'
              : 'Căn hộ hiện tại không có quyền truy cập mục tài chính này.',
          textAlign: TextAlign.center,
        ),
      ),
    );
  }

  Widget _buildOverviewTab(
    BuildContext context,
    FinanceController controller,
    AppStrings strings,
    String unitId,
  ) {
    final theme = Theme.of(context);
    final ar = controller.arOverview;
    return RefreshIndicator(
      onRefresh: () => controller.loadBillingOverview(unitId: unitId),
      child: ListView(
        padding: const EdgeInsets.all(16),
        children: <Widget>[
          if (controller.loadingOverview)
            const SkeletonCardList(count: 3)
          else ...<Widget>[
            EditorialHeroBanner(
              imageAsset: BrandAssets.financeBanner,
              minHeight: 158,
              borderRadius: 22,
              padding: const EdgeInsets.all(18),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Row(
                    children: <Widget>[
                      Expanded(
                        child: Text(
                          strings.totalArBalanceLabel,
                          style: theme.textTheme.labelLarge?.copyWith(
                            color: Colors.white.withValues(alpha: 0.9),
                            fontWeight: FontWeight.w600,
                          ),
                        ),
                      ),
                      const GreenCityLogoMark(
                        size: 34,
                        padding: 4,
                        borderRadius: 10,
                        elevated: false,
                      ),
                    ],
                  ),
                  const SizedBox(height: 6),
                  Text(
                    _formatVnd(controller.totalArBalanceVnd),
                    style: BrandTypography.tabular(
                      theme.textTheme.headlineSmall?.copyWith(
                        color: Colors.white,
                        fontWeight: FontWeight.w800,
                        letterSpacing: -0.3,
                      ),
                    ),
                  ),
                  if (ar != null) ...<Widget>[
                    const SizedBox(height: 14),
                    Container(
                      width: double.infinity,
                      padding: const EdgeInsets.all(12),
                      decoration: BoxDecoration(
                        color: Colors.black.withValues(alpha: 0.28),
                        borderRadius: BorderRadius.circular(14),
                        border: Border.all(
                          color: Colors.white.withValues(alpha: 0.18),
                        ),
                      ),
                      child: Column(
                        children: <Widget>[
                          _heroMetricRow(
                            strings.totalOutstandingLabel,
                            _formatVnd(ar.totalOutstandingVnd),
                          ),
                          _heroMetricRow(
                            strings.totalDisputedLabel,
                            _formatVnd(ar.totalDisputedVnd),
                          ),
                          _heroMetricRow(
                            strings.openCreditsLabel,
                            _formatVnd(ar.openCreditsVnd),
                          ),
                        ],
                      ),
                    ),
                  ],
                ],
              ),
            ),
            if (ar != null && ar.aging.isNotEmpty) ...<Widget>[
              const SizedBox(height: 12),
              Card(
                child: Padding(
                  padding: const EdgeInsets.all(14),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: <Widget>[
                      Text(
                        strings.agingBreakdownTitle,
                        style: theme.textTheme.titleSmall?.copyWith(
                          fontWeight: FontWeight.w700,
                        ),
                      ),
                      const SizedBox(height: 8),
                      ...ar.aging.entries.map(
                        (entry) => _metricRow(
                          strings.agingBucketLabel(entry.key),
                          _formatVnd(entry.value),
                        ),
                      ),
                    ],
                  ),
                ),
              ),
            ],
            const SizedBox(height: 16),
            SectionHeaderRow(
              icon: Icons.receipt_long_outlined,
              tint: BrandPalette.of(context).emerald,
              title: strings.invoicesSectionTitle,
            ),
            const SizedBox(height: 10),
            if (controller.invoices.isEmpty)
              Card(
                child: IllustratedEmptyState(
                  imageAsset: BrandAssets.emptyFinance,
                  imageSize: 128,
                  message: strings.isEnglish
                      ? 'No invoices issued yet.'
                      : 'Chưa có hóa đơn phát hành.',
                ),
              )
            else
              ...controller.invoices.map(
                (invoice) => _buildInvoiceCard(
                  context,
                  controller,
                  invoice,
                  strings,
                  unitId,
                ),
              ),
            const SizedBox(height: 16),
            SectionHeaderRow(
              icon: Icons.verified_outlined,
              tint: BrandPalette.of(context).riverBlue,
              title: strings.receiptsSectionTitle,
            ),
            const SizedBox(height: 10),
            if (controller.receipts.isEmpty)
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 8),
                child: Text(
                  strings.isEnglish
                      ? 'No payment receipts recorded.'
                      : 'Chưa có biên lai thanh toán.',
                  style: theme.textTheme.bodyMedium?.copyWith(
                    color: theme.colorScheme.onSurfaceVariant,
                  ),
                ),
              )
            else
              ...controller.receipts.map(
                (receipt) => Card(
                  margin: const EdgeInsets.only(bottom: 8),
                  child: ListTile(
                    leading: FeatureIconBadge(
                      icon: Icons.receipt_outlined,
                      tint: BrandPalette.of(context).canopy,
                      size: 40,
                      iconSize: 20,
                      borderRadius: 11,
                    ),
                    title: Text(receipt.receiptNumber),
                    subtitle: Text(
                      '${receipt.paymentSource} · ${receipt.receivedAt}',
                    ),
                    trailing: Text(
                      _formatVnd(receipt.amountVnd),
                      style: BrandTypography.tabular(
                        theme.textTheme.titleSmall?.copyWith(
                          fontWeight: FontWeight.w700,
                        ),
                      ),
                    ),
                  ),
                ),
              ),
            if (ar != null && ar.cases.isNotEmpty) ...<Widget>[
              const SizedBox(height: 16),
              Text(
                strings.arCasesSectionTitle,
                style: theme.textTheme.titleMedium?.copyWith(
                  fontWeight: FontWeight.w700,
                ),
              ),
              const SizedBox(height: 8),
              ...ar.cases.map(
                (item) => Card(
                  margin: const EdgeInsets.only(bottom: 8),
                  child: ListTile(
                    title: Text('${item.kind} · ${item.invoiceNumber}'),
                    subtitle: Text(
                      '${_formatVnd(item.amountVnd)} · ${item.reason}'
                      '${item.dueOn.isNotEmpty ? ' · ${item.dueOn}' : ''}',
                    ),
                    trailing: Chip(
                      label: Text(item.status),
                      visualDensity: VisualDensity.compact,
                    ),
                  ),
                ),
              ),
            ],
            if (controller.feeSources.isNotEmpty) ...<Widget>[
              const SizedBox(height: 16),
              Text(
                strings.feeSourcesSectionTitle,
                style: theme.textTheme.titleMedium?.copyWith(
                  fontWeight: FontWeight.w700,
                ),
              ),
              const SizedBox(height: 8),
              ...controller.feeSources.map(
                (source) => Card(
                  margin: const EdgeInsets.only(bottom: 8),
                  child: ListTile(
                    title: Text(source.description),
                    subtitle: Text('${source.sourceKind} · ${source.status}'),
                    trailing: Text(_formatVnd(source.amountVnd)),
                  ),
                ),
              ),
            ],
            if (controller.adjustments.isNotEmpty) ...<Widget>[
              const SizedBox(height: 16),
              Text(
                strings.adjustmentsSectionTitle,
                style: theme.textTheme.titleMedium?.copyWith(
                  fontWeight: FontWeight.w700,
                ),
              ),
              const SizedBox(height: 8),
              ...controller.adjustments.map(
                (adj) => Card(
                  margin: const EdgeInsets.only(bottom: 8),
                  child: ListTile(
                    title: Text('${adj.kind} · ${_formatVnd(adj.amountVnd)}'),
                    subtitle: Text(adj.reason),
                    trailing: Chip(
                      label: Text(adj.status),
                      visualDensity: VisualDensity.compact,
                    ),
                  ),
                ),
              ),
            ],
          ],
        ],
      ),
    );
  }

  Widget _buildInvoiceCard(
    BuildContext context,
    FinanceController controller,
    PortalInvoiceItem invoice,
    AppStrings strings,
    String unitId,
  ) {
    final theme = Theme.of(context);
    return Card(
      margin: const EdgeInsets.only(bottom: 12),
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Row(
              children: <Widget>[
                Expanded(
                  child: Text(
                    invoice.invoiceNumber,
                    style: theme.textTheme.titleMedium?.copyWith(
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                ),
                StatusPill(
                  label: strings.invoiceStatusLabel(invoice.status),
                  tone: StatusPill.toneForCode(invoice.status),
                  compact: true,
                ),
              ],
            ),
            if (invoice.issuedOn.isNotEmpty || invoice.dueOn.isNotEmpty)
              Text(
                '${invoice.issuedOn}${invoice.dueOn.isNotEmpty ? ' → ${invoice.dueOn}' : ''}',
                style: theme.textTheme.bodySmall?.copyWith(
                  color: theme.colorScheme.onSurfaceVariant,
                ),
              ),
            const SizedBox(height: 8),
            _metricRow(
              strings.isEnglish ? 'Total' : 'Tổng hóa đơn',
              _formatVnd(invoice.totalVnd),
            ),
            _metricRow(
              strings.isEnglish ? 'Outstanding' : 'Còn phải trả',
              _formatVnd(invoice.outstandingVnd),
            ),
            if (invoice.items.isNotEmpty) ...<Widget>[
              const Divider(height: 16),
              ...invoice.items.map(
                (line) => Padding(
                  padding: const EdgeInsets.symmetric(vertical: 2),
                  child: Row(
                    children: <Widget>[
                      Expanded(
                        child: Text(
                          '${line.lineNumber}. ${line.description}',
                          style: theme.textTheme.bodySmall,
                        ),
                      ),
                      Text(
                        _formatVnd(line.amountVnd),
                        style: theme.textTheme.bodySmall?.copyWith(
                          fontWeight: FontWeight.w600,
                        ),
                      ),
                    ],
                  ),
                ),
              ),
            ],
            const SizedBox(height: 10),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: <Widget>[
                if (invoice.electronicInvoiceAvailable) ...<Widget>[
                  OutlinedButton.icon(
                    onPressed: controller.submitting
                        ? null
                        : () => controller.downloadInvoiceFile(
                              invoice: invoice,
                              unitId: unitId,
                              format: 'pdf',
                            ),
                    icon: const Icon(Icons.picture_as_pdf_outlined, size: 18),
                    label: Text(strings.downloadPdfAction),
                  ),
                  OutlinedButton.icon(
                    onPressed: controller.submitting
                        ? null
                        : () => controller.downloadInvoiceFile(
                              invoice: invoice,
                              unitId: unitId,
                              format: 'xml',
                            ),
                    icon: const Icon(Icons.code, size: 18),
                    label: Text(strings.downloadXmlAction),
                  ),
                ],
                if (invoice.downloadAvailable)
                  OutlinedButton.icon(
                    onPressed: controller.submitting
                        ? null
                        : () => controller.downloadInvoiceFile(
                              invoice: invoice,
                              unitId: unitId,
                              format: 'docx',
                            ),
                    icon: const Icon(Icons.description_outlined, size: 18),
                    label: Text(strings.downloadDocxAction),
                  ),
                if (invoice.canSubmitArCase) ...<Widget>[
                  FilledButton.tonal(
                    onPressed: controller.submitting
                        ? null
                        : () => _openArCaseDialog(
                              context,
                              controller,
                              invoice,
                              kind: 'DISPUTE',
                              unitId: unitId,
                              strings: strings,
                            ),
                    child: Text(strings.createDisputeAction),
                  ),
                  FilledButton.tonal(
                    onPressed: controller.submitting
                        ? null
                        : () => _openArCaseDialog(
                              context,
                              controller,
                              invoice,
                              kind: 'PROMISE',
                              unitId: unitId,
                              strings: strings,
                            ),
                    child: Text(strings.createPromiseAction),
                  ),
                ],
              ],
            ),
          ],
        ),
      ),
    );
  }

  Widget _buildPaymentsTab(
    BuildContext context,
    SessionController session,
    FinanceController controller,
    AppStrings strings,
    String unitId,
    String unitLabel,
  ) {
    final theme = Theme.of(context);
    return RefreshIndicator(
      onRefresh: () async {
        final user = session.user;
        if (user == null) {
          return;
        }
        final allowedIds = (session.portalProfile?.units ?? const [])
            .where((u) => u.permissions.contains('payment'))
            .map((u) => u.unitId)
            .toSet();
        await controller.loadPaymentData(
          unitId: unitId,
          accountId: user.accountId,
          siteId: user.activeSiteId ?? '',
          allowedUnitIds: allowedIds,
        );
      },
      child: ListView(
        padding: const EdgeInsets.all(16),
        children: <Widget>[
          Card(
            color: theme.colorScheme.surfaceContainerHighest,
            child: Padding(
              padding: const EdgeInsets.all(12),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  const Icon(Icons.info_outline),
                  const SizedBox(width: 10),
                  Expanded(child: Text(strings.onlineGatewaysDeferredNotice)),
                ],
              ),
            ),
          ),
          if (controller.pendingRecovery != null) ...<Widget>[
            const SizedBox(height: 12),
            Card(
              color: theme.colorScheme.tertiaryContainer,
              child: ListTile(
                title: Text(strings.pendingRecoveryBannerTitle),
                subtitle: Text(controller.pendingRecovery!.paymentIntentId),
                trailing: TextButton(
                  onPressed: controller.clearPendingRecovery,
                  child: Text(strings.dismissButton),
                ),
              ),
            ),
          ],
          const SizedBox(height: 14),
          Text(
            strings.payableInvoicesTitle,
            style: theme.textTheme.titleMedium?.copyWith(
              fontWeight: FontWeight.w700,
            ),
          ),
          const SizedBox(height: 8),
          if (controller.loadingPayments)
            const SkeletonCardList(count: 3)
          else if (controller.payableInvoices.isEmpty)
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 12),
              child: Text(
                strings.isEnglish
                    ? 'No outstanding invoices to pay.'
                    : 'Không còn hóa đơn nào cần thanh toán.',
              ),
            )
          else
            ...controller.payableInvoices.map((payable) {
              final counterCode = '${payable.invoiceNumber} - $unitLabel';
              return Card(
                margin: const EdgeInsets.only(bottom: 12),
                child: Padding(
                  padding: const EdgeInsets.all(14),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: <Widget>[
                      Row(
                        children: <Widget>[
                          Expanded(
                            child: Text(
                              payable.invoiceNumber,
                              style: theme.textTheme.titleMedium?.copyWith(
                                fontWeight: FontWeight.w700,
                              ),
                            ),
                          ),
                          Text(
                            _formatVnd(payable.outstandingVnd),
                            style: theme.textTheme.titleSmall?.copyWith(
                              fontWeight: FontWeight.w700,
                              color: theme.colorScheme.primary,
                            ),
                          ),
                        ],
                      ),
                      if (payable.dueOn.isNotEmpty) ...<Widget>[
                        const SizedBox(height: 4),
                        Text(
                          payable.dueOn,
                          style: theme.textTheme.bodySmall,
                        ),
                      ],
                      const SizedBox(height: 8),
                      Text(
                        '${strings.counterPaymentTitle}: $counterCode',
                        style: theme.textTheme.bodySmall,
                      ),
                      const SizedBox(height: 10),
                      Wrap(
                        spacing: 8,
                        runSpacing: 8,
                        children: <Widget>[
                          OutlinedButton.icon(
                            onPressed: () async {
                              await Clipboard.setData(
                                ClipboardData(text: counterCode),
                              );
                              if (!context.mounted) {
                                return;
                              }
                              ScaffoldMessenger.of(context).showSnackBar(
                                SnackBar(content: Text(strings.copiedNotice)),
                              );
                            },
                            icon: const Icon(Icons.copy, size: 18),
                            label: Text(strings.copyCounterCodeAction),
                          ),
                          if (controller.timoDemoConfigured)
                            FilledButton.tonalIcon(
                              onPressed: controller.submitting
                                  ? null
                                  : () => _openTimoDemoDialog(
                                        context,
                                        controller,
                                        payable,
                                        unitId,
                                        strings,
                                      ),
                              icon: const Icon(Icons.qr_code_2, size: 18),
                              label: Text(strings.timoDemoButton),
                            ),
                        ],
                      ),
                    ],
                  ),
                ),
              );
            }),
          const SizedBox(height: 14),
          Text(
            strings.paymentIntentsHistoryTitle,
            style: theme.textTheme.titleMedium?.copyWith(
              fontWeight: FontWeight.w700,
            ),
          ),
          const SizedBox(height: 8),
          if (controller.paymentIntents.isEmpty)
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 8),
              child: Text(
                strings.isEnglish
                    ? 'No payment intents yet.'
                    : 'Chưa có lịch sử lệnh thanh toán.',
              ),
            )
          else
            ...controller.paymentIntents.map(
              (intent) => Card(
                margin: const EdgeInsets.only(bottom: 8),
                child: ListTile(
                  title: Text('${intent.provider} · ${intent.reference}'),
                  subtitle: Text(
                    '${_formatVnd(intent.amountVnd)} · ${intent.createdAt}',
                  ),
                  trailing: Chip(
                    label: Text(intent.status),
                    visualDensity: VisualDensity.compact,
                  ),
                ),
              ),
            ),
        ],
      ),
    );
  }

  Widget _buildAddonsTab(
    BuildContext context,
    FinanceController controller,
    AppStrings strings,
    String unitId,
  ) {
    final theme = Theme.of(context);
    final nameById = <String, String>{
      for (final res in controller.addonCatalog) res.id: res.name,
    };
    return RefreshIndicator(
      onRefresh: () => controller.loadAddonsAndDeposits(unitId),
      child: ListView(
        padding: const EdgeInsets.all(16),
        children: <Widget>[
          if (controller.loadingAddonsDeposits)
            const SkeletonCardList(count: 3)
          else ...<Widget>[
            Text(
              strings.availableAddonsTitle,
              style: theme.textTheme.titleMedium?.copyWith(
                fontWeight: FontWeight.w700,
              ),
            ),
            const SizedBox(height: 8),
            if (controller.addonCatalog.isEmpty)
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 8),
                child: Text(
                  strings.isEnglish
                      ? 'No add-on services available.'
                      : 'Chưa có dịch vụ bổ sung khả dụng.',
                ),
              )
            else
              ...controller.addonCatalog.map(
                (service) => Card(
                  margin: const EdgeInsets.only(bottom: 10),
                  child: ListTile(
                    title: Text(service.name),
                    subtitle: Text(
                      '${_formatVnd(service.feeVnd)}'
                      '${service.description.isNotEmpty ? ' · ${service.description}' : ''}',
                    ),
                    trailing: FilledButton.tonal(
                      onPressed: controller.submitting
                          ? null
                          : () => controller.enrollService(
                                unitId: unitId,
                                resourceId: service.id,
                              ),
                      child: Text(strings.enrollAddonButton),
                    ),
                  ),
                ),
              ),
            const SizedBox(height: 16),
            Text(
              strings.myAddonsTitle,
              style: theme.textTheme.titleMedium?.copyWith(
                fontWeight: FontWeight.w700,
              ),
            ),
            const SizedBox(height: 8),
            if (controller.enrollments.isEmpty)
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 8),
                child: Text(
                  strings.isEnglish
                      ? 'No subscribed add-on services.'
                      : 'Chưa đăng ký dịch vụ bổ sung nào.',
                ),
              )
            else
              ...controller.enrollments.map(
                (enrollment) => Card(
                  margin: const EdgeInsets.only(bottom: 10),
                  child: Padding(
                    padding: const EdgeInsets.all(14),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: <Widget>[
                        Row(
                          children: <Widget>[
                            Expanded(
                              child: Text(
                                nameById[enrollment.resourceId] ??
                                    enrollment.resourceId,
                                style: theme.textTheme.titleMedium?.copyWith(
                                  fontWeight: FontWeight.w700,
                                ),
                              ),
                            ),
                            Chip(
                              label: Text(enrollment.status),
                              visualDensity: VisualDensity.compact,
                            ),
                          ],
                        ),
                        const SizedBox(height: 4),
                        Text(_formatVnd(enrollment.feeVnd)),
                        const SizedBox(height: 10),
                        Wrap(
                          spacing: 8,
                          runSpacing: 8,
                          children: <Widget>[
                            if (enrollment.canPause)
                              OutlinedButton(
                                onPressed: controller.submitting
                                    ? null
                                    : () => _openEnrollmentActionDialog(
                                          context,
                                          controller,
                                          enrollment,
                                          action: 'PAUSE',
                                          title: strings.pauseAddonAction,
                                          unitId: unitId,
                                          strings: strings,
                                        ),
                                child: Text(strings.pauseAddonAction),
                              ),
                            if (enrollment.canResume)
                              FilledButton.tonal(
                                onPressed: controller.submitting
                                    ? null
                                    : () => _openEnrollmentActionDialog(
                                          context,
                                          controller,
                                          enrollment,
                                          action: 'RESUME',
                                          title: strings.resumeAddonAction,
                                          unitId: unitId,
                                          strings: strings,
                                        ),
                                child: Text(strings.resumeAddonAction),
                              ),
                            if (enrollment.canEnd)
                              OutlinedButton(
                                onPressed: controller.submitting
                                    ? null
                                    : () => _openEnrollmentActionDialog(
                                          context,
                                          controller,
                                          enrollment,
                                          action: 'END',
                                          title: strings.endAddonAction,
                                          unitId: unitId,
                                          strings: strings,
                                        ),
                                child: Text(strings.endAddonAction),
                              ),
                          ],
                        ),
                      ],
                    ),
                  ),
                ),
              ),
          ],
        ],
      ),
    );
  }

  Widget _buildDepositsTab(
    BuildContext context,
    FinanceController controller,
    AppStrings strings,
    String unitId,
  ) {
    final theme = Theme.of(context);
    return RefreshIndicator(
      onRefresh: () => controller.loadAddonsAndDeposits(unitId),
      child: ListView(
        padding: const EdgeInsets.all(16),
        children: <Widget>[
          if (controller.loadingAddonsDeposits)
            const SkeletonCardList(count: 3)
          else if (controller.deposits.isEmpty)
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 24),
              child: Center(
                child: Text(
                  strings.isEnglish
                      ? 'No deposit records for this apartment.'
                      : 'Chưa có hồ sơ tiền cọc cho căn hộ này.',
                ),
              ),
            )
          else
            ...controller.deposits.map(
              (deposit) => Card(
                margin: const EdgeInsets.only(bottom: 12),
                child: Padding(
                  padding: const EdgeInsets.all(14),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: <Widget>[
                      Row(
                        children: <Widget>[
                          Expanded(
                            child: Text(
                              deposit.sourceKind,
                              style: theme.textTheme.titleMedium?.copyWith(
                                fontWeight: FontWeight.w700,
                              ),
                            ),
                          ),
                          Chip(
                            label: Text(deposit.status),
                            visualDensity: VisualDensity.compact,
                          ),
                        ],
                      ),
                      const SizedBox(height: 8),
                      _metricRow(
                        strings.depositRequiredLabel,
                        _formatVnd(deposit.requiredVnd),
                      ),
                      _metricRow(
                        strings.depositHeldLabel,
                        _formatVnd(deposit.balanceVnd),
                      ),
                      _metricRow(
                        strings.depositRefundableLabel,
                        _formatVnd(deposit.refundableVnd),
                      ),
                      if (deposit.movements.isNotEmpty) ...<Widget>[
                        const Divider(height: 18),
                        Text(
                          strings.depositMovementsTitle,
                          style: theme.textTheme.labelLarge,
                        ),
                        const SizedBox(height: 6),
                        ...deposit.movements.map(
                          (move) => Padding(
                            padding: const EdgeInsets.symmetric(vertical: 4),
                            child: Row(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: <Widget>[
                                Expanded(
                                  child: Column(
                                    crossAxisAlignment:
                                        CrossAxisAlignment.start,
                                    children: <Widget>[
                                      Text(
                                        '${move.kind} · ${move.reference}',
                                        style: theme.textTheme.bodySmall
                                            ?.copyWith(
                                          fontWeight: FontWeight.w600,
                                        ),
                                      ),
                                      Text(
                                        move.reason,
                                        style: theme.textTheme.bodySmall,
                                      ),
                                    ],
                                  ),
                                ),
                                Text(
                                  _formatVnd(move.amountVnd),
                                  style: theme.textTheme.bodySmall?.copyWith(
                                    fontWeight: FontWeight.w700,
                                  ),
                                ),
                              ],
                            ),
                          ),
                        ),
                      ],
                    ],
                  ),
                ),
              ),
            ),
        ],
      ),
    );
  }

  Widget _metricRow(String label, String value) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 3),
      child: SizedBox(
        width: double.infinity,
        child: Wrap(
          alignment: WrapAlignment.spaceBetween,
          crossAxisAlignment: WrapCrossAlignment.center,
          spacing: 8,
          runSpacing: 2,
          children: <Widget>[
            Text(label),
            Text(
              value,
              style: BrandTypography.tabular(
                const TextStyle(fontWeight: FontWeight.w600),
              ),
            ),
          ],
        ),
      ),
    );
  }

  Future<void> _openArCaseDialog(
    BuildContext context,
    FinanceController controller,
    PortalInvoiceItem invoice, {
    required String kind,
    required String unitId,
    required AppStrings strings,
  }) async {
    final amountController = TextEditingController(
      text: invoice.outstandingVnd.toString(),
    );
    final reasonController = TextEditingController();
    final today = DateFormat('yyyy-MM-dd').format(DateTime.now());
    final dueController = TextEditingController(text: today);
    final formKey = GlobalKey<FormState>();

    await showDialog<void>(
      context: context,
      builder: (dialogContext) {
        return AlertDialog(
          title: Text(
            kind == 'DISPUTE'
                ? strings.createDisputeAction
                : strings.createPromiseAction,
          ),
          content: Form(
            key: formKey,
            child: SingleChildScrollView(
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: <Widget>[
                  TextFormField(
                    controller: amountController,
                    keyboardType: TextInputType.number,
                    decoration: InputDecoration(
                      labelText: strings.amountVndLabel,
                    ),
                    validator: (value) {
                      final parsed = int.tryParse((value ?? '').trim());
                      if (parsed == null ||
                          parsed <= 0 ||
                          parsed > invoice.outstandingVnd) {
                        return strings.amountVndLabel;
                      }
                      return null;
                    },
                  ),
                  if (kind == 'PROMISE') ...<Widget>[
                    const SizedBox(height: 10),
                    TextFormField(
                      controller: dueController,
                      decoration: InputDecoration(
                        labelText: strings.commitmentDateLabel,
                      ),
                      validator: (value) =>
                          (value == null || value.trim().length != 10)
                              ? strings.commitmentDateLabel
                              : null,
                    ),
                  ],
                  const SizedBox(height: 10),
                  TextFormField(
                    controller: reasonController,
                    maxLines: 3,
                    decoration: InputDecoration(
                      labelText: strings.actionReasonLabel,
                    ),
                    validator: (value) =>
                        (value == null || value.trim().length < 3)
                            ? strings.actionReasonLabel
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
                final ok = await controller.submitArCase(
                  unitId: unitId,
                  invoiceId: invoice.id,
                  kind: kind,
                  amountVnd: int.parse(amountController.text.trim()),
                  reason: reasonController.text,
                  dueOn: kind == 'PROMISE' ? dueController.text : null,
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

    amountController.dispose();
    reasonController.dispose();
    dueController.dispose();
  }

  Future<void> _openTimoDemoDialog(
    BuildContext context,
    FinanceController controller,
    PayableInvoiceItem payable,
    String unitId,
    AppStrings strings,
  ) async {
    final demo = await controller.loadTimoDemoQr(
      invoiceId: payable.id,
      unitId: unitId,
    );
    if (demo == null || !context.mounted) {
      return;
    }
    final Uint8List? qrBytes = _decodeDataUriPng(demo.qrImageDataUri);
    await showDialog<void>(
      context: context,
      builder: (dialogContext) {
        return SecureScreenScope(
          child: AlertDialog(
            title: Text(strings.timoDemoButton),
            content: Column(
              mainAxisSize: MainAxisSize.min,
              children: <Widget>[
                if (qrBytes != null)
                  Image.memory(
                    qrBytes,
                    width: 220,
                    height: 220,
                    fit: BoxFit.contain,
                  ),
                const SizedBox(height: 12),
                Text(
                  _formatVnd(demo.amountVnd),
                  style: Theme.of(dialogContext)
                      .textTheme
                      .titleMedium
                      ?.copyWith(fontWeight: FontWeight.w700),
                ),
                const SizedBox(height: 4),
                SelectableText(demo.reference),
              ],
            ),
            actions: <Widget>[
              TextButton(
                onPressed: () async {
                  await Clipboard.setData(ClipboardData(text: demo.reference));
                  if (dialogContext.mounted) {
                    Navigator.of(dialogContext).pop();
                  }
                },
                child: Text(strings.copyLinkButton),
              ),
              FilledButton(
                onPressed: () => Navigator.of(dialogContext).pop(),
                child: Text(strings.dismissButton),
              ),
            ],
          ),
        );
      },
    );
  }

  Uint8List? _decodeDataUriPng(String dataUri) {
    final marker = dataUri.indexOf('base64,');
    if (marker < 0) {
      return null;
    }
    try {
      return base64Decode(dataUri.substring(marker + 7));
    } catch (_) {
      return null;
    }
  }

  Future<void> _openEnrollmentActionDialog(
    BuildContext context,
    FinanceController controller,
    ServiceEnrollmentItem enrollment, {
    required String action,
    required String title,
    required String unitId,
    required AppStrings strings,
  }) async {
    final reasonController = TextEditingController();
    final today = DateFormat('yyyy-MM-dd').format(DateTime.now());
    final dateController = TextEditingController(text: today);
    final formKey = GlobalKey<FormState>();

    await showDialog<void>(
      context: context,
      builder: (dialogContext) {
        return AlertDialog(
          title: Text(title),
          content: Form(
            key: formKey,
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: <Widget>[
                TextFormField(
                  controller: dateController,
                  decoration: InputDecoration(
                    labelText: strings.effectiveDateLabel,
                  ),
                  validator: (value) =>
                      (value == null || value.trim().length != 10)
                          ? strings.effectiveDateLabel
                          : null,
                ),
                const SizedBox(height: 10),
                TextFormField(
                  controller: reasonController,
                  decoration: InputDecoration(
                    labelText: strings.actionReasonLabel,
                  ),
                  validator: (value) =>
                      (value == null || value.trim().length < 3)
                          ? strings.actionReasonLabel
                          : null,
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
                if (!formKey.currentState!.validate()) {
                  return;
                }
                final ok = await controller.submitEnrollmentAction(
                  enrollmentId: enrollment.id,
                  unitId: unitId,
                  action: action,
                  expectedVersion: enrollment.version,
                  reason: reasonController.text,
                  effectiveOn: dateController.text,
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
    dateController.dispose();
  }

  Widget _heroMetricRow(String label, String value) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 3),
      child: SizedBox(
        width: double.infinity,
        child: Wrap(
          alignment: WrapAlignment.spaceBetween,
          crossAxisAlignment: WrapCrossAlignment.center,
          spacing: 8,
          runSpacing: 2,
          children: <Widget>[
            Text(
              label,
              style: TextStyle(
                color: Colors.white.withValues(alpha: 0.88),
                fontSize: 13,
              ),
            ),
            Text(
              value,
              style: BrandTypography.tabular(
                const TextStyle(
                  color: Colors.white,
                  fontWeight: FontWeight.w700,
                  fontSize: 13,
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
