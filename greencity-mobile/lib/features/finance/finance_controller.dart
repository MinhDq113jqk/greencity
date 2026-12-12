import 'package:flutter/foundation.dart';

import '../../core/network/api_client.dart';
import '../../core/network/api_error.dart';
import '../../core/network/idempotency_key_store.dart';
import '../../core/security/device_platform.dart';
import '../../core/storage/local_stores.dart';
import '../vehicles_bookings/vehicles_bookings_models.dart';
import 'finance_models.dart';

class FinanceController extends ChangeNotifier {
  FinanceController({
    required this.apiClient,
    required this.idempotencyKeyStore,
    required this.platformBridge,
    required this.paymentRecoveryStore,
  });

  final GreenCityApiClient apiClient;
  final IdempotencyKeyStore idempotencyKeyStore;
  final DevicePlatformBridge platformBridge;
  final ScopedPaymentRecoveryStore paymentRecoveryStore;

  int _totalArBalanceVnd = 0;
  String _summaryAsOf = '';
  List<PortalInvoiceItem> _invoices = const <PortalInvoiceItem>[];
  List<ResidentReceiptItem> _receipts = const <ResidentReceiptItem>[];
  ArOverviewSnapshot? _arOverview;
  List<FeeSourceItem> _feeSources = const <FeeSourceItem>[];
  List<FinancialAdjustmentItem> _adjustments =
      const <FinancialAdjustmentItem>[];
  List<PayableInvoiceItem> _payableInvoices = const <PayableInvoiceItem>[];
  List<PaymentIntentItem> _paymentIntents = const <PaymentIntentItem>[];
  bool _vnpayConfigured = false;
  bool _vietqrConfigured = false;
  bool _timoDemoConfigured = false;
  PendingPaymentRecovery? _pendingRecovery;
  List<PortalResourceItem> _addonCatalog = const <PortalResourceItem>[];
  List<ServiceEnrollmentItem> _enrollments = const <ServiceEnrollmentItem>[];
  List<PortalDepositItem> _deposits = const <PortalDepositItem>[];

  bool _loadingOverview = false;
  bool _loadingPayments = false;
  bool _loadingAddonsDeposits = false;
  bool _submitting = false;
  ApiError? _lastError;
  String? _statusMessage;
  bool _disposed = false;

  int get totalArBalanceVnd => _totalArBalanceVnd;
  String get summaryAsOf => _summaryAsOf;
  List<PortalInvoiceItem> get invoices => _invoices;
  List<ResidentReceiptItem> get receipts => _receipts;
  ArOverviewSnapshot? get arOverview => _arOverview;
  List<FeeSourceItem> get feeSources => _feeSources;
  List<FinancialAdjustmentItem> get adjustments => _adjustments;
  List<PayableInvoiceItem> get payableInvoices => _payableInvoices;
  List<PaymentIntentItem> get paymentIntents => _paymentIntents;
  bool get vnpayConfigured => _vnpayConfigured;
  bool get vietqrConfigured => _vietqrConfigured;
  bool get timoDemoConfigured => _timoDemoConfigured;
  PendingPaymentRecovery? get pendingRecovery => _pendingRecovery;
  List<PortalResourceItem> get addonCatalog => _addonCatalog;
  List<ServiceEnrollmentItem> get enrollments => _enrollments;
  List<PortalDepositItem> get deposits => _deposits;
  bool get loadingOverview => _loadingOverview;
  bool get loadingPayments => _loadingPayments;
  bool get loadingAddonsDeposits => _loadingAddonsDeposits;
  bool get submitting => _submitting;
  ApiError? get lastError => _lastError;
  String? get statusMessage => _statusMessage;

  void clearFeedback() {
    _lastError = null;
    _statusMessage = null;
    _safeNotify();
  }

  void resetForScopeChange() {
    _totalArBalanceVnd = 0;
    _summaryAsOf = '';
    _invoices = const <PortalInvoiceItem>[];
    _receipts = const <ResidentReceiptItem>[];
    _arOverview = null;
    _feeSources = const <FeeSourceItem>[];
    _adjustments = const <FinancialAdjustmentItem>[];
    _payableInvoices = const <PayableInvoiceItem>[];
    _paymentIntents = const <PaymentIntentItem>[];
    _vnpayConfigured = false;
    _vietqrConfigured = false;
    _timoDemoConfigured = false;
    _pendingRecovery = null;
    _addonCatalog = const <PortalResourceItem>[];
    _enrollments = const <ServiceEnrollmentItem>[];
    _deposits = const <PortalDepositItem>[];
    _loadingOverview = false;
    _loadingPayments = false;
    _loadingAddonsDeposits = false;
    _submitting = false;
    _lastError = null;
    _statusMessage = null;
    _safeNotify();
  }

  Future<void> loadBillingOverview({
    required String unitId,
    DateTime? asOf,
  }) async {
    _loadingOverview = true;
    _lastError = null;
    _safeNotify();
    final cutoffIso = (asOf ?? DateTime.now()).toUtc().toIso8601String();
    try {
      final results = await Future.wait<Map<String, dynamic>>(
        <Future<Map<String, dynamic>>>[
          apiClient.getJson(
            '/resident/billing/summary',
            queryParameters: <String, String?>{
              'unit_id': unitId,
              'as_of': cutoffIso,
            },
          ),
          apiClient.getJson(
            '/portal/invoices',
            queryParameters: <String, String?>{'unit_id': unitId},
          ),
          apiClient.getJson(
            '/resident/billing/payments',
            queryParameters: <String, String?>{
              'unit_id': unitId,
              'as_of': cutoffIso,
            },
          ),
          apiClient.getJson(
            '/portal/finance/ar',
            queryParameters: <String, String?>{'unit_id': unitId},
          ),
          apiClient.getJson(
            '/portal/fee-sources',
            queryParameters: <String, String?>{'unit_id': unitId},
          ),
          apiClient.getJson(
            '/portal/adjustments',
            queryParameters: <String, String?>{'unit_id': unitId},
          ),
        ],
      );
      _totalArBalanceVnd =
          (results[0]['total_ar_balance_vnd'] as num?)?.toInt() ?? 0;
      _summaryAsOf = (results[0]['as_of'] as String?) ?? cutoffIso;
      _invoices = _parseList(results[1], PortalInvoiceItem.fromJson);
      _receipts = _parseList(results[2], ResidentReceiptItem.fromJson);
      _arOverview = ArOverviewSnapshot.fromJson(results[3]);
      _feeSources = _parseList(results[4], FeeSourceItem.fromJson);
      _adjustments = _parseList(results[5], FinancialAdjustmentItem.fromJson);
    } on ScopeCancelledException {
      return;
    } on ApiError catch (error) {
      _lastError = error;
    } finally {
      _loadingOverview = false;
      _safeNotify();
    }
  }

  Future<bool> submitArCase({
    required String unitId,
    required String invoiceId,
    required String kind,
    required int amountVnd,
    required String reason,
    String? dueOn,
    String? invoiceItemId,
  }) async {
    final payload = <String, Object?>{
      'invoice_id': invoiceId,
      'kind': kind,
      'amount_vnd': amountVnd,
      'reason': reason.trim(),
      if (dueOn != null && dueOn.trim().isNotEmpty) 'due_on': dueOn.trim(),
      if (invoiceItemId != null && invoiceItemId.isNotEmpty)
        'invoice_item_id': invoiceItemId,
    };
    final opName = 'finance.ar.create.$invoiceId.$kind';
    final key = idempotencyKeyStore.keyFor(
      operation: opName,
      payload: payload,
    );
    _submitting = true;
    _lastError = null;
    _statusMessage = null;
    _safeNotify();
    try {
      await apiClient.postJson(
        '/portal/finance/ar',
        body: payload,
        idempotencyKey: key,
      );
      idempotencyKeyStore.clearOperation(opName);
      _statusMessage = kind == 'DISPUTE'
          ? 'Đã gửi yêu cầu tranh chấp công nợ.'
          : 'Đã ghi nhận cam kết thanh toán.';
      await loadBillingOverview(unitId: unitId);
      return true;
    } on ScopeCancelledException {
      return false;
    } on ApiError catch (error) {
      if (error.isConflict) {
        await loadBillingOverview(unitId: unitId);
      }
      _lastError = error;
      return false;
    } finally {
      _submitting = false;
      _safeNotify();
    }
  }

  Future<bool> downloadInvoiceFile({
    required PortalInvoiceItem invoice,
    required String unitId,
    required String format,
  }) async {
    _submitting = true;
    _lastError = null;
    _statusMessage = null;
    _safeNotify();
    try {
      final bytes = await apiClient.getBinary(
        '/portal/invoices/${invoice.id}/download',
        queryParameters: <String, String?>{
          'unit_id': unitId,
          'file_format': format,
        },
      );
      final mimeType = switch (format) {
        'pdf' => 'application/pdf',
        'xml' => 'application/xml',
        _ =>
          'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
      };
      final safeNumber = invoice.invoiceNumber.replaceAll(RegExp(r'[^A-Za-z0-9._-]'), '_');
      final fileName = 'HoaDon-$safeNumber.$format';
      final opened = await platformBridge.saveAndOpenPrivateDownload(
        fileName: fileName,
        mimeType: mimeType,
        bytes: bytes,
      );
      _statusMessage = opened
          ? 'Đã mở tệp $fileName.'
          : 'Đã lưu tạm tệp $fileName trong bộ nhớ riêng.';
      return opened;
    } on ScopeCancelledException {
      return false;
    } on ApiError catch (error) {
      _lastError = error;
      return false;
    } finally {
      _submitting = false;
      _safeNotify();
    }
  }

  Future<void> loadPaymentData({
    required String unitId,
    required String accountId,
    required String siteId,
    required Set<String> allowedUnitIds,
  }) async {
    _loadingPayments = true;
    _lastError = null;
    _safeNotify();
    try {
      _pendingRecovery = await paymentRecoveryStore.resolveForScope(
        accountId: accountId,
        siteId: siteId,
        allowedUnitIds: allowedUnitIds,
      );
      final results = await Future.wait<Map<String, dynamic>>(
        <Future<Map<String, dynamic>>>[
          apiClient.getJson(
            '/portal/payable-invoices',
            queryParameters: <String, String?>{'unit_id': unitId},
          ),
          apiClient.getJson(
            '/portal/payment-intents',
            queryParameters: <String, String?>{'unit_id': unitId},
          ),
        ],
      );
      _payableInvoices = _parseList(results[0], PayableInvoiceItem.fromJson);
      _paymentIntents = _parseList(results[1], PaymentIntentItem.fromJson);
      _vnpayConfigured = (results[1]['configured'] as bool?) ?? false;
      _vietqrConfigured = (results[1]['vietqr_configured'] as bool?) ?? false;
      _timoDemoConfigured =
          (results[1]['timo_demo_configured'] as bool?) ?? false;
    } on ScopeCancelledException {
      return;
    } on ApiError catch (error) {
      _lastError = error;
    } finally {
      _loadingPayments = false;
      _safeNotify();
    }
  }

  Future<TimoDemoQrData?> loadTimoDemoQr({
    required String invoiceId,
    required String unitId,
  }) async {
    _submitting = true;
    _lastError = null;
    _safeNotify();
    try {
      final raw = await apiClient.getJson(
        '/portal/payment-demo/$invoiceId',
        queryParameters: <String, String?>{'unit_id': unitId},
      );
      return TimoDemoQrData.fromJson(raw);
    } on ScopeCancelledException {
      return null;
    } on ApiError catch (error) {
      _lastError = error;
      return null;
    } finally {
      _submitting = false;
      _safeNotify();
    }
  }

  Future<void> clearPendingRecovery() async {
    await paymentRecoveryStore.clear();
    _pendingRecovery = null;
    _safeNotify();
  }

  Future<void> loadAddonsAndDeposits(String unitId) async {
    _loadingAddonsDeposits = true;
    _lastError = null;
    _safeNotify();
    try {
      final results = await Future.wait<Map<String, dynamic>>(
        <Future<Map<String, dynamic>>>[
          apiClient.getJson(
            '/portal/resources',
            queryParameters: <String, String?>{
              'kind': 'SERVICE',
              'unit_id': unitId,
            },
          ),
          apiClient.getJson(
            '/portal/enrollments',
            queryParameters: <String, String?>{'unit_id': unitId},
          ),
          apiClient.getJson(
            '/portal/deposits',
            queryParameters: <String, String?>{'unit_id': unitId},
          ),
        ],
      );
      _addonCatalog = _parseList(results[0], PortalResourceItem.fromJson);
      _enrollments = _parseList(results[1], ServiceEnrollmentItem.fromJson);
      _deposits = _parseList(results[2], PortalDepositItem.fromJson);
    } on ScopeCancelledException {
      return;
    } on ApiError catch (error) {
      _lastError = error;
    } finally {
      _loadingAddonsDeposits = false;
      _safeNotify();
    }
  }

  Future<bool> enrollService({
    required String unitId,
    required String resourceId,
  }) async {
    final payload = <String, Object>{
      'unit_id': unitId,
      'resource_id': resourceId,
    };
    final opName = 'portal.enrollment.create.$resourceId';
    final key = idempotencyKeyStore.keyFor(
      operation: opName,
      payload: payload,
    );
    _submitting = true;
    _lastError = null;
    _statusMessage = null;
    _safeNotify();
    try {
      await apiClient.postJson(
        '/portal/enrollments',
        body: payload,
        idempotencyKey: key,
      );
      idempotencyKeyStore.clearOperation(opName);
      _statusMessage = 'Đã gửi đăng ký dịch vụ bổ sung.';
      await loadAddonsAndDeposits(unitId);
      return true;
    } on ScopeCancelledException {
      return false;
    } on ApiError catch (error) {
      if (error.isConflict) {
        await loadAddonsAndDeposits(unitId);
      }
      _lastError = error;
      return false;
    } finally {
      _submitting = false;
      _safeNotify();
    }
  }

  Future<bool> submitEnrollmentAction({
    required String enrollmentId,
    required String unitId,
    required String action,
    required int expectedVersion,
    required String reason,
    String? effectiveOn,
  }) async {
    final data = <String, Object>{
      if (effectiveOn != null && effectiveOn.trim().isNotEmpty)
        'effective_on': effectiveOn.trim(),
    };
    final payload = <String, Object>{
      'action': action,
      'expected_version': expectedVersion,
      'reason': reason.trim(),
      'data': data,
    };
    final opName = 'portal.enrollment.action.$enrollmentId.$action';
    final key = idempotencyKeyStore.keyFor(
      operation: opName,
      payload: payload,
    );
    _submitting = true;
    _lastError = null;
    _statusMessage = null;
    _safeNotify();
    try {
      await apiClient.postJson(
        '/portal/enrollments/$enrollmentId/actions',
        body: payload,
        idempotencyKey: key,
      );
      idempotencyKeyStore.clearOperation(opName);
      await loadAddonsAndDeposits(unitId);
      return true;
    } on ScopeCancelledException {
      return false;
    } on ApiError catch (error) {
      if (error.isConflict) {
        await loadAddonsAndDeposits(unitId);
      }
      _lastError = error;
      return false;
    } finally {
      _submitting = false;
      _safeNotify();
    }
  }

  List<T> _parseList<T>(
    Map<String, dynamic> body,
    T Function(Map<String, dynamic>) parser,
  ) {
    final raw = body['items'];
    if (raw is! List<dynamic>) {
      return const [];
    }
    return raw
        .whereType<Map<String, dynamic>>()
        .map(parser)
        .toList(growable: false);
  }

  void _safeNotify() {
    if (!_disposed) {
      notifyListeners();
    }
  }

  @override
  void dispose() {
    _disposed = true;
    super.dispose();
  }
}
