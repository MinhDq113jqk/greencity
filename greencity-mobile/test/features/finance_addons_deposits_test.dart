import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:greencity_mobile/core/network/api_client.dart';
import 'package:greencity_mobile/core/network/idempotency_key_store.dart';
import 'package:greencity_mobile/core/security/device_platform.dart';
import 'package:greencity_mobile/core/storage/local_stores.dart';
import 'package:greencity_mobile/features/finance/finance_controller.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

class _RecordingDownloadBridge extends NoopDevicePlatformBridge {
  final List<(String fileName, String mimeType, int byteLength)> downloads =
      <(String, String, int)>[];

  @override
  Future<bool> saveAndOpenPrivateDownload({
    required String fileName,
    required String mimeType,
    required Uint8List bytes,
  }) async {
    downloads.add((fileName, mimeType, bytes.length));
    return true;
  }
}

void main() {
  test('FinanceController loads CN-16 overview with timezone as_of, submits disputes/promises, and downloads PDF/XML/DOCX', () async {
    String? receivedAsOf;
    final createdKinds = <String>[];
    final bridge = _RecordingDownloadBridge();

    final api = GreenCityApiClient(
      baseUrl: 'http://127.0.0.1:8000/api/v1',
      clientFactory: () => MockClient((request) async {
        if (request.url.path.endsWith('/resident/billing/summary')) {
          receivedAsOf = request.url.queryParameters['as_of'];
          return http.Response(
            jsonEncode(<String, dynamic>{
              'as_of': receivedAsOf,
              'total_ar_balance_vnd': 1450000,
              'items': <Map<String, dynamic>>[
                <String, dynamic>{'unit_id': 'unit-1', 'ar_balance_vnd': 1450000},
              ],
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/portal/invoices')) {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'items': <Map<String, dynamic>>[
                <String, dynamic>{
                  'id': 'inv-1',
                  'invoice_number': 'INV-2026-12-001',
                  'status': 'ISSUED',
                  'issued_on': '2026-12-01',
                  'due_on': '2026-12-15',
                  'total_vnd': 1450000,
                  'outstanding_vnd': 1450000,
                  'download_available': true,
                  'electronic_invoice_available': true,
                  'document_details': <String, dynamic>{
                    'paid_vnd': 0,
                    'period_start': '2026-12-01',
                    'period_end': '2026-12-31',
                  },
                  'items': <Map<String, dynamic>>[
                    <String, dynamic>{
                      'id': 'line-1',
                      'line_number': 1,
                      'description': 'Phí quản lý tháng 12',
                      'basis': 'AREA_SQM',
                      'basis_quantity': 72.5,
                      'unit_rate_vnd_snapshot': 20000,
                      'amount_vnd': 1450000,
                    },
                  ],
                },
              ],
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/resident/billing/payments')) {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'as_of': request.url.queryParameters['as_of'],
              'items': <Map<String, dynamic>>[
                <String, dynamic>{
                  'id': 'pay-1',
                  'unit_id': 'unit-1',
                  'payment_source': 'COUNTER',
                  'receipt_number': 'PT-2026-1102',
                  'amount_vnd': 1200000,
                  'received_at': '2026-11-12T08:30:00Z',
                  'processing_status': 'ALLOCATED',
                },
              ],
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/portal/finance/ar') &&
            request.method == 'GET') {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'as_of': '2026-12-11',
              'aging': <String, int>{
                'CURRENT': 1450000,
                '1_30': 0,
                '31_60': 0,
                '61_90': 0,
                'OVER_90': 0,
                'NO_DUE_DATE': 0,
              },
              'cases': <Map<String, dynamic>>[
                <String, dynamic>{
                  'id': 'ar-1',
                  'invoice_id': 'inv-1',
                  'invoice_number': 'INV-2026-12-001',
                  'kind': 'DISPUTE',
                  'status': 'OPEN',
                  'amount_vnd': 200000,
                  'reason': 'Kiểm tra lại chỉ số nước',
                  'version': 1,
                },
              ],
              'ledger_balance_vnd': 1450000,
              'total_outstanding_vnd': 1450000,
              'total_disputed_vnd': 200000,
              'open_credits_vnd': 50000,
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/portal/finance/ar') &&
            request.method == 'POST') {
          expect(request.headers['idempotency-key'], isNotEmpty);
          final body = jsonDecode(request.body) as Map<String, dynamic>;
          createdKinds.add(body['kind'] as String);
          return http.Response(
            jsonEncode(<String, dynamic>{'id': 'ar-new', 'status': 'OPEN'}),
            201,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/portal/fee-sources')) {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'items': <Map<String, dynamic>>[
                <String, dynamic>{
                  'id': 'fs-1',
                  'source_kind': 'PARKING',
                  'description': 'Phí gửi xe ô tô 30A-99999',
                  'amount_vnd': 1200000,
                  'status': 'ACTIVE',
                  'recurring': true,
                  'basis': 'PER_VEHICLE',
                  'intervals': <dynamic>[],
                  'postings': <dynamic>[],
                },
              ],
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/portal/adjustments')) {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'items': <Map<String, dynamic>>[
                <String, dynamic>{
                  'id': 'adj-1',
                  'kind': 'CREDIT',
                  'invoice_id': 'inv-1',
                  'amount_vnd': 100000,
                  'status': 'COMPLETED',
                  'reason': 'Điều chỉnh miễn giảm đợt bảo trì',
                },
              ],
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/portal/invoices/inv-1/download')) {
          final format = request.url.queryParameters['file_format'];
          return http.Response.bytes(
            utf8.encode('FILE-$format'),
            200,
            headers: const <String, String>{
              'cache-control': 'private, no-store',
            },
          );
        }
        return http.Response('', 404);
      }),
    );

    final controller = FinanceController(
      apiClient: api,
      idempotencyKeyStore: IdempotencyKeyStore(),
      platformBridge: bridge,
      paymentRecoveryStore: ScopedPaymentRecoveryStore(
        store: InMemoryKeyValueStore(),
      ),
    );

    await controller.loadBillingOverview(
      unitId: 'unit-1',
      asOf: DateTime.utc(2026, 12, 11, 12, 0),
    );
    expect(receivedAsOf, endsWith('Z'));
    expect(controller.totalArBalanceVnd, 1450000);
    expect(controller.invoices.single.items.single.description,
        'Phí quản lý tháng 12');
    expect(controller.receipts.single.receiptNumber, 'PT-2026-1102');
    expect(controller.arOverview?.openCreditsVnd, 50000);
    expect(controller.feeSources.single.amountVnd, 1200000);
    expect(controller.adjustments.single.kind, 'CREDIT');

    expect(
      await controller.submitArCase(
        unitId: 'unit-1',
        invoiceId: 'inv-1',
        kind: 'DISPUTE',
        amountVnd: 200000,
        reason: 'Kiểm tra lại diện tích tính phí',
      ),
      isTrue,
    );
    expect(
      await controller.submitArCase(
        unitId: 'unit-1',
        invoiceId: 'inv-1',
        kind: 'PROMISE',
        amountVnd: 1250000,
        dueOn: '2026-12-20',
        reason: 'Cam kết thanh toán vào ngày nhận lương',
      ),
      isTrue,
    );
    expect(createdKinds, <String>['DISPUTE', 'PROMISE']);

    final invoice = controller.invoices.single;
    expect(
      await controller.downloadInvoiceFile(
        invoice: invoice,
        unitId: 'unit-1',
        format: 'pdf',
      ),
      isTrue,
    );
    expect(
      await controller.downloadInvoiceFile(
        invoice: invoice,
        unitId: 'unit-1',
        format: 'xml',
      ),
      isTrue,
    );
    expect(
      await controller.downloadInvoiceFile(
        invoice: invoice,
        unitId: 'unit-1',
        format: 'docx',
      ),
      isTrue,
    );
    expect(bridge.downloads.length, 3);
    expect(bridge.downloads[0].$2, 'application/pdf');
    expect(bridge.downloads[1].$2, 'application/xml');
    expect(bridge.downloads[2].$2,
        'application/vnd.openxmlformats-officedocument.wordprocessingml.document');
  });

  test('FinanceController loads CN-17 payable invoices, Timo demo QR, and ScopedPaymentRecoveryStore per QD-04', () async {
    final kv = InMemoryKeyValueStore();
    final recoveryStore = ScopedPaymentRecoveryStore(store: kv);
    await recoveryStore.save(
      const PendingPaymentRecovery(
        accountId: 'acc-1',
        siteId: 'site-1',
        unitId: 'unit-1',
        paymentIntentId: 'intent-pending-1',
        createdAtIso: '2026-12-11T10:00:00Z',
      ),
    );

    final api = GreenCityApiClient(
      baseUrl: 'http://127.0.0.1:8000/api/v1',
      clientFactory: () => MockClient((request) async {
        if (request.url.path.endsWith('/portal/payable-invoices')) {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'items': <Map<String, dynamic>>[
                <String, dynamic>{
                  'id': 'inv-1',
                  'invoice_number': 'INV-2026-12-001',
                  'due_on': '2026-12-15',
                  'outstanding_vnd': 1450000,
                  'status': 'ISSUED',
                },
              ],
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/portal/payment-intents') &&
            request.method == 'GET') {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'items': <Map<String, dynamic>>[
                <String, dynamic>{
                  'id': 'intent-pending-1',
                  'invoice_id': 'inv-1',
                  'provider': 'VNPAY',
                  'reference': 'REF-001',
                  'amount_vnd': 1450000,
                  'status': 'PENDING',
                  'expires_at': '2026-12-11T12:15:00Z',
                  'version': 1,
                },
              ],
              'configured': false,
              'vietqr_configured': false,
              'timo_demo_configured': true,
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/portal/payment-demo/inv-1')) {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'amount_vnd': 1450000,
              'reference': 'TIMO-ABC1234567',
              'qr_image':
                  'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=',
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        return http.Response('', 404);
      }),
    );

    final controller = FinanceController(
      apiClient: api,
      idempotencyKeyStore: IdempotencyKeyStore(),
      platformBridge: NoopDevicePlatformBridge(),
      paymentRecoveryStore: recoveryStore,
    );

    await controller.loadPaymentData(
      unitId: 'unit-1',
      accountId: 'acc-1',
      siteId: 'site-1',
      allowedUnitIds: <String>{'unit-1'},
    );
    expect(controller.payableInvoices.single.outstandingVnd, 1450000);
    expect(controller.timoDemoConfigured, isTrue);
    expect(controller.pendingRecovery?.paymentIntentId, 'intent-pending-1');

    final timo = await controller.loadTimoDemoQr(
      invoiceId: 'inv-1',
      unitId: 'unit-1',
    );
    expect(timo?.reference, 'TIMO-ABC1234567');

    await controller.clearPendingRecovery();
    expect(controller.pendingRecovery, isNull);
  });

  test('FinanceController manages CN-18.1 add-on service lifecycle (subscribe, pause, resume, end, 409) and CN-18.2 deposits', () async {
    String enrollmentStatus = 'ACTIVE';
    int enrollmentVersion = 1;
    int pauseAttempts = 0;

    final api = GreenCityApiClient(
      baseUrl: 'http://127.0.0.1:8000/api/v1',
      clientFactory: () => MockClient((request) async {
        if (request.url.path.endsWith('/portal/resources') &&
            request.url.queryParameters['kind'] == 'SERVICE') {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'items': <Map<String, dynamic>>[
                <String, dynamic>{
                  'id': 'svc-1',
                  'name': 'Gói thu gom rác tận cửa',
                  'description': 'Thu gom hằng ngày lúc 19h',
                  'kind': 'SERVICE',
                  'capacity': 500,
                  'fee_vnd': 150000,
                  'deposit_vnd': 0,
                },
              ],
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/portal/enrollments') &&
            request.method == 'GET') {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'items': <Map<String, dynamic>>[
                <String, dynamic>{
                  'id': 'enr-1',
                  'unit_id': 'unit-1',
                  'resource_id': 'svc-1',
                  'status': enrollmentStatus,
                  'version': enrollmentVersion,
                  'policy_snapshot': <String, dynamic>{
                    'fee_vnd': 150000,
                    'recurring': true,
                  },
                },
              ],
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/portal/enrollments') &&
            request.method == 'POST') {
          expect(request.headers['idempotency-key'], isNotEmpty);
          return http.Response(
            jsonEncode(<String, dynamic>{'id': 'enr-2', 'status': 'PENDING'}),
            201,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/portal/enrollments/enr-1/actions')) {
          final body = jsonDecode(request.body) as Map<String, dynamic>;
          final action = body['action'] as String;
          if (action == 'PAUSE') {
            pauseAttempts += 1;
            if (pauseAttempts == 1) {
              enrollmentVersion = 2;
              return http.Response(
                jsonEncode(<String, dynamic>{
                  'error': <String, dynamic>{
                    'code': 'ERR-VERSION-CONFLICT',
                    'message': 'Phiên bản đăng ký dịch vụ đã thay đổi.',
                  },
                }),
                409,
                headers: const <String, String>{
                  'content-type': 'application/json',
                },
              );
            }
            enrollmentStatus = 'PAUSED';
            enrollmentVersion = 3;
          } else if (action == 'RESUME') {
            enrollmentStatus = 'ACTIVE';
            enrollmentVersion += 1;
          } else if (action == 'END') {
            enrollmentStatus = 'ENDED';
            enrollmentVersion += 1;
          }
          return http.Response(
            jsonEncode(<String, dynamic>{
              'id': 'enr-1',
              'status': enrollmentStatus,
              'version': enrollmentVersion,
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/portal/deposits')) {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'items': <Map<String, dynamic>>[
                <String, dynamic>{
                  'id': 'dep-1',
                  'unit_id': 'unit-1',
                  'source_kind': 'RENOVATION',
                  'source_id': 'dos-1',
                  'required_vnd': 10000000,
                  'balance_vnd': 10000000,
                  'refundable_vnd': 2000000,
                  'status': 'HELD',
                  'version': 2,
                  'movements': <Map<String, dynamic>>[
                    <String, dynamic>{
                      'id': 'mv-1',
                      'kind': 'RECEIVE',
                      'amount_vnd': 10000000,
                      'reference': 'COC-2026-01',
                      'reason': 'Thu cọc thi công cải tạo',
                      'created_at': '2026-12-02T09:00:00Z',
                    },
                  ],
                },
              ],
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        return http.Response('', 404);
      }),
    );

    final controller = FinanceController(
      apiClient: api,
      idempotencyKeyStore: IdempotencyKeyStore(),
      platformBridge: NoopDevicePlatformBridge(),
      paymentRecoveryStore: ScopedPaymentRecoveryStore(
        store: InMemoryKeyValueStore(),
      ),
    );

    await controller.loadAddonsAndDeposits('unit-1');
    expect(controller.addonCatalog.single.name, 'Gói thu gom rác tận cửa');
    expect(controller.deposits.single.movements.single.reference, 'COC-2026-01');

    expect(
      await controller.enrollService(unitId: 'unit-1', resourceId: 'svc-1'),
      isTrue,
    );

    final stalePause = await controller.submitEnrollmentAction(
      enrollmentId: 'enr-1',
      unitId: 'unit-1',
      action: 'PAUSE',
      expectedVersion: 1,
      reason: 'Về quê 2 tuần',
      effectiveOn: '2026-12-12',
    );
    expect(stalePause, isFalse);
    expect(controller.lastError?.isConflict, isTrue);
    expect(controller.enrollments.single.version, 2);

    expect(
      await controller.submitEnrollmentAction(
        enrollmentId: 'enr-1',
        unitId: 'unit-1',
        action: 'PAUSE',
        expectedVersion: 2,
        reason: 'Về quê 2 tuần',
        effectiveOn: '2026-12-12',
      ),
      isTrue,
    );
    expect(controller.enrollments.single.status, 'PAUSED');

    expect(
      await controller.submitEnrollmentAction(
        enrollmentId: 'enr-1',
        unitId: 'unit-1',
        action: 'RESUME',
        expectedVersion: 3,
        reason: 'Đã quay lại căn hộ',
        effectiveOn: '2026-12-26',
      ),
      isTrue,
    );
    expect(controller.enrollments.single.status, 'ACTIVE');

    expect(
      await controller.submitEnrollmentAction(
        enrollmentId: 'enr-1',
        unitId: 'unit-1',
        action: 'END',
        expectedVersion: 4,
        reason: 'Không còn nhu cầu sử dụng',
        effectiveOn: '2026-12-31',
      ),
      isTrue,
    );
    expect(controller.enrollments.single.status, 'ENDED');
  });
}
