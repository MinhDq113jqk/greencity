class BillingInvoiceLineItem {
  const BillingInvoiceLineItem({
    required this.id,
    required this.lineNumber,
    required this.description,
    required this.basis,
    required this.basisQuantity,
    required this.unitRateVnd,
    required this.amountVnd,
  });

  final String id;
  final int lineNumber;
  final String description;
  final String basis;
  final double basisQuantity;
  final int unitRateVnd;
  final int amountVnd;

  factory BillingInvoiceLineItem.fromJson(Map<String, dynamic> json) {
    return BillingInvoiceLineItem(
      id: (json['id'] as String?) ?? '',
      lineNumber: (json['line_number'] as num?)?.toInt() ?? 0,
      description: (json['description'] as String?) ?? '',
      basis: (json['basis'] as String?) ?? '',
      basisQuantity: (json['basis_quantity'] as num?)?.toDouble() ?? 0,
      unitRateVnd: (json['unit_rate_vnd_snapshot'] as num?)?.toInt() ?? 0,
      amountVnd: (json['amount_vnd'] as num?)?.toInt() ?? 0,
    );
  }
}

class PortalInvoiceItem {
  const PortalInvoiceItem({
    required this.id,
    required this.invoiceNumber,
    required this.status,
    required this.issuedOn,
    required this.dueOn,
    required this.totalVnd,
    required this.outstandingVnd,
    required this.paidVnd,
    required this.downloadAvailable,
    required this.electronicInvoiceAvailable,
    required this.periodStart,
    required this.periodEnd,
    required this.items,
  });

  final String id;
  final String invoiceNumber;
  final String status;
  final String issuedOn;
  final String dueOn;
  final int totalVnd;
  final int outstandingVnd;
  final int paidVnd;
  final bool downloadAvailable;
  final bool electronicInvoiceAvailable;
  final String periodStart;
  final String periodEnd;
  final List<BillingInvoiceLineItem> items;

  bool get canSubmitArCase =>
      (status == 'ISSUED' || status == 'PARTIALLY_PAID') && outstandingVnd > 0;

  factory PortalInvoiceItem.fromJson(Map<String, dynamic> json) {
    final details = json['document_details'];
    final detailsMap = details is Map<String, dynamic>
        ? details
        : const <String, dynamic>{};
    final rawItems = json['items'];
    return PortalInvoiceItem(
      id: (json['id'] as String?) ?? '',
      invoiceNumber: (json['invoice_number'] as String?) ?? '',
      status: (json['status'] as String?) ?? '',
      issuedOn: (json['issued_on'] as String?) ?? '',
      dueOn: (json['due_on'] as String?) ?? '',
      totalVnd: (json['total_vnd'] as num?)?.toInt() ?? 0,
      outstandingVnd: (json['outstanding_vnd'] as num?)?.toInt() ?? 0,
      paidVnd: (detailsMap['paid_vnd'] as num?)?.toInt() ?? 0,
      downloadAvailable: (json['download_available'] as bool?) ?? false,
      electronicInvoiceAvailable:
          (json['electronic_invoice_available'] as bool?) ?? false,
      periodStart: (detailsMap['period_start'] as String?) ?? '',
      periodEnd: (detailsMap['period_end'] as String?) ?? '',
      items: rawItems is List<dynamic>
          ? rawItems
              .whereType<Map<String, dynamic>>()
              .map(BillingInvoiceLineItem.fromJson)
              .toList(growable: false)
          : const <BillingInvoiceLineItem>[],
    );
  }
}

class ResidentReceiptItem {
  const ResidentReceiptItem({
    required this.id,
    required this.unitId,
    required this.paymentSource,
    required this.receiptNumber,
    required this.amountVnd,
    required this.receivedAt,
    required this.processingStatus,
  });

  final String id;
  final String unitId;
  final String paymentSource;
  final String receiptNumber;
  final int amountVnd;
  final String receivedAt;
  final String processingStatus;

  factory ResidentReceiptItem.fromJson(Map<String, dynamic> json) {
    return ResidentReceiptItem(
      id: (json['id'] as String?) ?? '',
      unitId: (json['unit_id'] as String?) ?? '',
      paymentSource: (json['payment_source'] as String?) ?? '',
      receiptNumber: (json['receipt_number'] as String?) ?? '',
      amountVnd: (json['amount_vnd'] as num?)?.toInt() ?? 0,
      receivedAt: (json['received_at'] as String?) ?? '',
      processingStatus: (json['processing_status'] as String?) ?? '',
    );
  }
}

class ArCaseItem {
  const ArCaseItem({
    required this.id,
    required this.invoiceId,
    required this.invoiceNumber,
    required this.kind,
    required this.status,
    required this.amountVnd,
    required this.dueOn,
    required this.reason,
    required this.version,
    required this.createdAt,
  });

  final String id;
  final String invoiceId;
  final String invoiceNumber;
  final String kind;
  final String status;
  final int amountVnd;
  final String dueOn;
  final String reason;
  final int version;
  final String createdAt;

  factory ArCaseItem.fromJson(Map<String, dynamic> json) {
    return ArCaseItem(
      id: (json['id'] as String?) ?? '',
      invoiceId: (json['invoice_id'] as String?) ?? '',
      invoiceNumber: (json['invoice_number'] as String?) ?? '',
      kind: (json['kind'] as String?) ?? '',
      status: (json['status'] as String?) ?? '',
      amountVnd: (json['amount_vnd'] as num?)?.toInt() ?? 0,
      dueOn: (json['due_on'] as String?) ?? '',
      reason: (json['reason'] as String?) ?? '',
      version: (json['version'] as num?)?.toInt() ?? 1,
      createdAt: (json['created_at'] as String?) ?? '',
    );
  }
}

class ArOverviewSnapshot {
  const ArOverviewSnapshot({
    required this.asOf,
    required this.aging,
    required this.cases,
    required this.ledgerBalanceVnd,
    required this.totalOutstandingVnd,
    required this.totalDisputedVnd,
    required this.openCreditsVnd,
  });

  final String asOf;
  final Map<String, int> aging;
  final List<ArCaseItem> cases;
  final int ledgerBalanceVnd;
  final int totalOutstandingVnd;
  final int totalDisputedVnd;
  final int openCreditsVnd;

  factory ArOverviewSnapshot.fromJson(Map<String, dynamic> json) {
    final rawAging = json['aging'];
    final agingMap = <String, int>{};
    if (rawAging is Map<String, dynamic>) {
      for (final entry in rawAging.entries) {
        agingMap[entry.key] = (entry.value as num?)?.toInt() ?? 0;
      }
    }
    final rawCases = json['cases'];
    return ArOverviewSnapshot(
      asOf: (json['as_of'] as String?) ?? '',
      aging: agingMap,
      cases: rawCases is List<dynamic>
          ? rawCases
              .whereType<Map<String, dynamic>>()
              .map(ArCaseItem.fromJson)
              .toList(growable: false)
          : const <ArCaseItem>[],
      ledgerBalanceVnd: (json['ledger_balance_vnd'] as num?)?.toInt() ?? 0,
      totalOutstandingVnd:
          (json['total_outstanding_vnd'] as num?)?.toInt() ?? 0,
      totalDisputedVnd: (json['total_disputed_vnd'] as num?)?.toInt() ?? 0,
      openCreditsVnd: (json['open_credits_vnd'] as num?)?.toInt() ?? 0,
    );
  }
}

class FeeSourceItem {
  const FeeSourceItem({
    required this.id,
    required this.sourceKind,
    required this.description,
    required this.amountVnd,
    required this.status,
    required this.recurring,
    required this.basis,
    required this.intervalCount,
    required this.postingCount,
  });

  final String id;
  final String sourceKind;
  final String description;
  final int amountVnd;
  final String status;
  final bool recurring;
  final String basis;
  final int intervalCount;
  final int postingCount;

  factory FeeSourceItem.fromJson(Map<String, dynamic> json) {
    final intervals = json['intervals'];
    final postings = json['postings'];
    return FeeSourceItem(
      id: (json['id'] as String?) ?? '',
      sourceKind: (json['source_kind'] as String?) ?? '',
      description: (json['description'] as String?) ?? '',
      amountVnd: (json['amount_vnd'] as num?)?.toInt() ?? 0,
      status: (json['status'] as String?) ?? '',
      recurring: (json['recurring'] as bool?) ?? false,
      basis: (json['basis'] as String?) ?? '',
      intervalCount: intervals is List<dynamic> ? intervals.length : 0,
      postingCount: postings is List<dynamic> ? postings.length : 0,
    );
  }
}

class FinancialAdjustmentItem {
  const FinancialAdjustmentItem({
    required this.id,
    required this.kind,
    required this.invoiceId,
    required this.amountVnd,
    required this.status,
    required this.reason,
    required this.createdAt,
  });

  final String id;
  final String kind;
  final String invoiceId;
  final int amountVnd;
  final String status;
  final String reason;
  final String createdAt;

  factory FinancialAdjustmentItem.fromJson(Map<String, dynamic> json) {
    return FinancialAdjustmentItem(
      id: (json['id'] as String?) ?? '',
      kind: (json['kind'] as String?) ?? '',
      invoiceId: (json['invoice_id'] as String?) ?? '',
      amountVnd: (json['amount_vnd'] as num?)?.toInt() ?? 0,
      status: (json['status'] as String?) ?? '',
      reason: (json['reason'] as String?) ?? '',
      createdAt: (json['created_at'] as String?) ?? '',
    );
  }
}

class PayableInvoiceItem {
  const PayableInvoiceItem({
    required this.id,
    required this.invoiceNumber,
    required this.dueOn,
    required this.outstandingVnd,
    required this.status,
  });

  final String id;
  final String invoiceNumber;
  final String dueOn;
  final int outstandingVnd;
  final String status;

  factory PayableInvoiceItem.fromJson(Map<String, dynamic> json) {
    return PayableInvoiceItem(
      id: (json['id'] as String?) ?? '',
      invoiceNumber: (json['invoice_number'] as String?) ?? '',
      dueOn: (json['due_on'] as String?) ?? '',
      outstandingVnd: (json['outstanding_vnd'] as num?)?.toInt() ?? 0,
      status: (json['status'] as String?) ?? '',
    );
  }
}

class PaymentIntentItem {
  const PaymentIntentItem({
    required this.id,
    required this.invoiceId,
    required this.provider,
    required this.reference,
    required this.amountVnd,
    required this.status,
    required this.expiresAt,
    required this.version,
    required this.createdAt,
  });

  final String id;
  final String invoiceId;
  final String provider;
  final String reference;
  final int amountVnd;
  final String status;
  final String expiresAt;
  final int version;
  final String createdAt;

  factory PaymentIntentItem.fromJson(Map<String, dynamic> json) {
    return PaymentIntentItem(
      id: (json['id'] as String?) ?? '',
      invoiceId: (json['invoice_id'] as String?) ?? '',
      provider: (json['provider'] as String?) ?? '',
      reference: (json['reference'] as String?) ?? '',
      amountVnd: (json['amount_vnd'] as num?)?.toInt() ?? 0,
      status: (json['status'] as String?) ?? '',
      expiresAt: (json['expires_at'] as String?) ?? '',
      version: (json['version'] as num?)?.toInt() ?? 1,
      createdAt: (json['created_at'] as String?) ?? '',
    );
  }
}

class TimoDemoQrData {
  const TimoDemoQrData({
    required this.amountVnd,
    required this.reference,
    required this.qrImageDataUri,
  });

  final int amountVnd;
  final String reference;
  final String qrImageDataUri;

  factory TimoDemoQrData.fromJson(Map<String, dynamic> json) {
    return TimoDemoQrData(
      amountVnd: (json['amount_vnd'] as num?)?.toInt() ?? 0,
      reference: (json['reference'] as String?) ?? '',
      qrImageDataUri: (json['qr_image'] as String?) ?? '',
    );
  }
}

class ServiceEnrollmentItem {
  const ServiceEnrollmentItem({
    required this.id,
    required this.unitId,
    required this.resourceId,
    required this.status,
    required this.version,
    required this.feeVnd,
    required this.recurring,
    required this.createdAt,
  });

  final String id;
  final String unitId;
  final String resourceId;
  final String status;
  final int version;
  final int feeVnd;
  final bool recurring;
  final String createdAt;

  bool get canPause => status == 'ACTIVE' && recurring;
  bool get canResume => status == 'PAUSED' && recurring;
  bool get canEnd =>
      status == 'PENDING' || status == 'ACTIVE' || status == 'PAUSED';

  factory ServiceEnrollmentItem.fromJson(Map<String, dynamic> json) {
    final snapshot = json['policy_snapshot'];
    final policyMap = snapshot is Map<String, dynamic>
        ? snapshot
        : const <String, dynamic>{};
    return ServiceEnrollmentItem(
      id: (json['id'] as String?) ?? '',
      unitId: (json['unit_id'] as String?) ?? '',
      resourceId: (json['resource_id'] as String?) ?? '',
      status: (json['status'] as String?) ?? '',
      version: (json['version'] as num?)?.toInt() ?? 1,
      feeVnd: (policyMap['fee_vnd'] as num?)?.toInt() ?? 0,
      recurring: (policyMap['recurring'] as bool?) ?? false,
      createdAt: (json['created_at'] as String?) ?? '',
    );
  }
}

class DepositMovementItem {
  const DepositMovementItem({
    required this.id,
    required this.kind,
    required this.amountVnd,
    required this.reference,
    required this.reason,
    required this.createdAt,
  });

  final String id;
  final String kind;
  final int amountVnd;
  final String reference;
  final String reason;
  final String createdAt;

  factory DepositMovementItem.fromJson(Map<String, dynamic> json) {
    return DepositMovementItem(
      id: (json['id'] as String?) ?? '',
      kind: (json['kind'] as String?) ?? '',
      amountVnd: (json['amount_vnd'] as num?)?.toInt() ?? 0,
      reference: (json['reference'] as String?) ?? '',
      reason: (json['reason'] as String?) ?? '',
      createdAt: (json['created_at'] as String?) ?? '',
    );
  }
}

class PortalDepositItem {
  const PortalDepositItem({
    required this.id,
    required this.unitId,
    required this.sourceKind,
    required this.sourceId,
    required this.requiredVnd,
    required this.balanceVnd,
    required this.refundableVnd,
    required this.status,
    required this.version,
    required this.createdAt,
    required this.movements,
  });

  final String id;
  final String unitId;
  final String sourceKind;
  final String sourceId;
  final int requiredVnd;
  final int balanceVnd;
  final int refundableVnd;
  final String status;
  final int version;
  final String createdAt;
  final List<DepositMovementItem> movements;

  factory PortalDepositItem.fromJson(Map<String, dynamic> json) {
    final rawMovements = json['movements'];
    return PortalDepositItem(
      id: (json['id'] as String?) ?? '',
      unitId: (json['unit_id'] as String?) ?? '',
      sourceKind: (json['source_kind'] as String?) ?? '',
      sourceId: (json['source_id'] as String?) ?? '',
      requiredVnd: (json['required_vnd'] as num?)?.toInt() ?? 0,
      balanceVnd: (json['balance_vnd'] as num?)?.toInt() ?? 0,
      refundableVnd: (json['refundable_vnd'] as num?)?.toInt() ?? 0,
      status: (json['status'] as String?) ?? '',
      version: (json['version'] as num?)?.toInt() ?? 1,
      createdAt: (json['created_at'] as String?) ?? '',
      movements: rawMovements is List<dynamic>
          ? rawMovements
              .whereType<Map<String, dynamic>>()
              .map(DepositMovementItem.fromJson)
              .toList(growable: false)
          : const <DepositMovementItem>[],
    );
  }
}
