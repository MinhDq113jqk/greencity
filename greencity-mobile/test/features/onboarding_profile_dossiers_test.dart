import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:greencity_mobile/core/network/api_client.dart';
import 'package:greencity_mobile/core/network/idempotency_key_store.dart';
import 'package:greencity_mobile/core/security/device_platform.dart';
import 'package:greencity_mobile/features/account_preferences/account_profile_controller.dart';
import 'package:greencity_mobile/features/auth_onboarding/onboarding_controller.dart';
import 'package:greencity_mobile/features/auth_onboarding/onboarding_models.dart';
import 'package:greencity_mobile/features/dossiers_property/dossiers_documents_controller.dart';
import 'package:greencity_mobile/features/dossiers_property/dossiers_models.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

void main() {
  test('ParsedAppLink parses both /app/* Android App Links and legacy hash links', () {
    final register = ParsedAppLink.parse(
      'https://staging.greencity.vn/app/register-resident?code=abc123',
    );
    expect(register?.target, AppLinkTarget.registerResident);
    expect(register?.code, 'abc123');

    final activate = ParsedAppLink.parse(
      'https://staging.greencity.vn/app/resident-activation?registration=reg-1&token=tok-xyz',
    );
    expect(activate?.target, AppLinkTarget.residentActivation);
    expect(activate?.registrationId, 'reg-1');
    expect(activate?.token, 'tok-xyz');

    final legacyPayment = ParsedAppLink.parse(
      'https://staging.greencity.vn/#/resident-payment?intent=pi-99',
    );
    expect(legacyPayment?.target, AppLinkTarget.residentPayment);
    expect(legacyPayment?.paymentIntentId, 'pi-99');
  });

  test('OnboardingController executes owner apartment link, registration, supplement, activation, invitation, and recovery', () async {
    var registrationStatus = 'WAITING_INFO';
    var registrationVersion = 1;
    var ownerConfirmed = false;

    final api = GreenCityApiClient(
      baseUrl: 'http://127.0.0.1:8000/api/v1',
      clientFactory: () => MockClient((request) async {
        if (request.url.path.endsWith('/portal/resident-registrations/owner/apartment-links')) {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'code': 'apt-code-77',
              'expires_at': '2026-07-01T00:00:00Z',
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/portal/resident-registrations/apartment-links/resolve')) {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'site_code': 'GC-WEST',
              'building_code': 'A1',
              'unit_number': 'A1205',
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/portal/resident-registrations') &&
            request.method == 'POST') {
          final body = jsonDecode(request.body) as Map<String, dynamic>;
          expect((body['tracking_code'] as String).length, greaterThanOrEqualTo(32));
          return http.Response(
            jsonEncode(<String, dynamic>{
              'id': 'reg-1',
              'status': registrationStatus,
              'version': registrationVersion,
              'next_action': 'WAITING_INFO',
              'decision_reason': 'Bổ sung ảnh hợp đồng thuê',
            }),
            201,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/portal/resident-registrations/reg-1/supplement')) {
          registrationStatus = 'SUBMITTED';
          registrationVersion = 2;
          return http.Response(
            jsonEncode(<String, dynamic>{
              'id': 'reg-1',
              'status': registrationStatus,
              'version': registrationVersion,
              'next_action': 'CONTACT_OWNER',
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/portal/resident-registrations/owner')) {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'items': <Map<String, dynamic>>[
                <String, dynamic>{
                  'id': 'reg-1',
                  'full_name': 'Phạm Gia Huy',
                  'relationship_type': 'tenant',
                  'owner_confirmed': ownerConfirmed,
                  'version': 2,
                },
              ],
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/portal/resident-registrations/owner/reg-1/confirm')) {
          ownerConfirmed = true;
          return http.Response(
            jsonEncode(<String, dynamic>{'id': 'reg-1', 'owner_confirmed': true}),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/portal/resident-registrations/reg-1/activate')) {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'id': 'reg-1',
              'status': 'ACTIVATED',
              'version': 4,
              'username': 'cudan_demo_01',
              'next_action': 'ACTIVATED',
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/portal/invitations/inv-1/accept')) {
          return http.Response(
            jsonEncode(<String, dynamic>{'message': 'Đã kích hoạt tài khoản mời.'}),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/auth/recovery/request')) {
          return http.Response(
            jsonEncode(<String, dynamic>{'message': 'Yêu cầu khôi phục đã được tiếp nhận.'}),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/auth/recovery/complete')) {
          return http.Response(
            jsonEncode(<String, dynamic>{'message': 'Đã khôi phục tài khoản.'}),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        return http.Response('', 404);
      }),
    )..setAccessToken('tok-owner');

    final controller = OnboardingController(
      apiClient: api,
      portalPublicUrl: 'https://staging.greencity.vn',
    );

    final issued = await controller.issueOwnerApartmentLink('unit-1');
    expect(issued?.shareUrl, 'https://staging.greencity.vn/app/register-resident?code=apt-code-77');

    final resolved = await controller.resolveApartmentLink('apt-code-77');
    expect(resolved?.unitNumber, 'A1205');

    final submitted = await controller.submitRegistration(
      siteCode: 'GC-WEST',
      buildingCode: 'A1',
      unitNumber: 'A1205',
      relationshipType: 'tenant',
      residencyType: 'TEMPORARY',
      fullName: 'Phạm Gia Huy',
      birthDate: '1995-04-12',
      identityType: 'CCCD',
      identityNumber: '079095001234',
      phone: '0901234567',
      email: 'huy@example.com',
    );
    expect(submitted?.needsSupplement, isTrue);

    final supplemented = await controller.supplementRegistration(
      registrationId: submitted!.id,
      trackingCode: submitted.trackingCode!,
      expectedVersion: submitted.version,
      note: 'Đã bổ sung bản sao hợp đồng thuê có chữ ký chủ hộ',
    );
    expect(supplemented?.status, 'SUBMITTED');

    final confirmed = await controller.confirmOwnerRequest(
      registrationId: 'reg-1',
      unitId: 'unit-1',
    );
    expect(confirmed, isTrue);
    expect(controller.ownerRequests.single.ownerConfirmed, isTrue);

    final activated = await controller.activateRegistration(
      registrationId: 'reg-1',
      token: '0123456789abcdef0123456789abcdef01234567',
      password: 'StrongPassword2026!',
    );
    expect(activated?.username, 'cudan_demo_01');

    expect(
      await controller.acceptInvitation(
        invitationId: 'inv-1',
        token: '0123456789abcdef0123456789abcdef01234567',
        password: 'StrongPassword2026!',
      ),
      isTrue,
    );
    expect(await controller.requestRecovery('cudan_demo_01'), isTrue);
    expect(
      await controller.completeRecovery(
        requestId: 'rec-1',
        token: '0123456789abcdef0123456789abcdef01234567',
        newPassword: 'NewStrongPassword2026!',
      ),
      isTrue,
    );
  });

  test('AccountProfileController updates name, preferred language, and revokes all sessions on email confirm', () async {
    String? revokedNotice;
    var version = 1;
    var fullName = 'Trần Thảo Vy';
    var preferredLanguage = 'vi';

    final api = GreenCityApiClient(
      baseUrl: 'http://127.0.0.1:8000/api/v1',
      clientFactory: () => MockClient((request) async {
        if (request.url.path.endsWith('/portal/account-profile') &&
            request.method == 'GET') {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'id': 'acc-1',
              'username': 'resident_demo',
              'full_name': fullName,
              'email': 'old@example.com',
              'profile_version': version,
              'preferred_language': preferredLanguage,
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/portal/account-profile') &&
            request.method == 'POST') {
          final body = jsonDecode(request.body) as Map<String, dynamic>;
          fullName = body['full_name'] as String;
          version += 1;
          return http.Response(
            jsonEncode(<String, dynamic>{
              'id': 'acc-1',
              'username': 'resident_demo',
              'full_name': fullName,
              'email': 'old@example.com',
              'profile_version': version,
              'preferred_language': preferredLanguage,
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/portal/account-profile/language')) {
          final body = jsonDecode(request.body) as Map<String, dynamic>;
          preferredLanguage = body['preferred_language'] as String;
          return http.Response(
            jsonEncode(<String, dynamic>{
              'id': 'acc-1',
              'username': 'resident_demo',
              'full_name': fullName,
              'email': 'old@example.com',
              'profile_version': version,
              'preferred_language': preferredLanguage,
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/portal/account-profile/email/request')) {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'request_id': 'email-req-1',
              'expires_at': '2026-06-01T10:00:00Z',
              'message': 'Đã gửi mã xác minh đến email mới.',
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/portal/account-profile/email/confirm')) {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'message': 'Đã xác minh email và thu hồi các phiên. Hãy đăng nhập lại.',
              'reauthenticate': true,
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        return http.Response('', 404);
      }),
    )..setAccessToken('tok-resident');

    final controller = AccountProfileController(
      apiClient: api,
      onSessionsRevoked: (notice) async {
        revokedNotice = notice;
      },
    );

    await controller.loadProfile();
    expect(controller.profile?.fullName, 'Trần Thảo Vy');

    expect(
      await controller.updateFullName(
        fullName: 'Trần Thảo Vy Mới',
        currentPassword: 'CurrentPassword123!',
      ),
      isTrue,
    );
    expect(controller.profile?.profileVersion, 2);

    expect(await controller.updatePreferredLanguage('en'), isTrue);
    expect(controller.profile?.preferredLanguage, 'en');

    final pending = await controller.requestEmailChange(
      newEmail: 'new@example.com',
      currentPassword: 'CurrentPassword123!',
    );
    expect(pending?.requestId, 'email-req-1');

    expect(
      await controller.confirmEmailChange(
        requestId: 'email-req-1',
        token: '0123456789abcdef0123456789abcdef01234567',
      ),
      isTrue,
    );
    expect(revokedNotice, contains('thu hồi'));
  });

  test('DossiersDocumentsController manages dossiers, replacement document version v2, FileProvider signed download, and ZIP bundle limits', () async {
    var docVersion = 1;
    final bridge = NoopDevicePlatformBridge();
    final pdfBytes = Uint8List.fromList(utf8.encode('%PDF-1.4\n1 0 obj\n%%EOF'));
    final zipBytes = Uint8List.fromList(<int>[80, 75, 3, 4, 0, 0]);

    final api = GreenCityApiClient(
      baseUrl: 'http://127.0.0.1:8000/api/v1',
      clientFactory: () => MockClient((request) async {
        if (request.url.path.endsWith('/portal/dossiers') &&
            request.method == 'POST') {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'id': 'dos-1',
              'unit_id': 'unit-1',
              'kind': 'LIABILITY_CHANGE',
              'status': 'SUBMITTED',
              'title': 'Đổi người chịu phí tháng 7',
              'version': 1,
              'valid_from': '2026-07-01',
              'data': <String, dynamic>{},
              'created_at': '2026-06-01T08:00:00Z',
            }),
            201,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/portal/dossiers') &&
            request.method == 'GET') {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'items': <Map<String, dynamic>>[
                <String, dynamic>{
                  'id': 'dos-1',
                  'unit_id': 'unit-1',
                  'kind': 'LIABILITY_CHANGE',
                  'status': 'SUBMITTED',
                  'title': 'Đổi người chịu phí tháng 7',
                  'version': 1,
                  'valid_from': '2026-07-01',
                  'data': <String, dynamic>{},
                  'created_at': '2026-06-01T08:00:00Z',
                },
              ],
              'has_more': false,
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/portal/documents') &&
            request.method == 'POST') {
          final replacesId = request.url.queryParameters['replaces_id'];
          docVersion = replacesId != null ? 2 : 1;
          return http.Response(
            jsonEncode(<String, dynamic>{
              'id': replacesId != null ? 'doc-2' : 'doc-1',
              'unit_id': 'unit-1',
              'title': 'Hợp đồng thuê',
              'original_name': 'hop-dong.pdf',
              'mime_type': 'application/pdf',
              'size_bytes': pdfBytes.length,
              'content_version': docVersion,
              'replaces_id': replacesId,
              'created_at': '2026-06-01T08:00:00Z',
            }),
            201,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/portal/documents') &&
            request.method == 'GET') {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'items': <Map<String, dynamic>>[
                <String, dynamic>{
                  'id': 'doc-$docVersion',
                  'unit_id': 'unit-1',
                  'title': 'Hợp đồng thuê',
                  'original_name': 'hop-dong.pdf',
                  'mime_type': 'application/pdf',
                  'size_bytes': pdfBytes.length,
                  'content_version': docVersion,
                  'created_at': '2026-06-01T08:00:00Z',
                },
              ],
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/portal/documents/doc-2/signed-link')) {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'url': '/api/v1/portal/documents/doc-2/download',
              'token': 'signed-doc-token',
              'expires_in_seconds': 60,
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/portal/documents/doc-2/download')) {
          expect(request.url.queryParameters['token'], 'signed-doc-token');
          expect(request.headers['authorization'], 'Bearer tok-owner');
          return http.Response.bytes(
            pdfBytes,
            200,
            headers: const <String, String>{'content-type': 'application/pdf'},
          );
        }
        if (request.url.path.endsWith('/portal/control/documents/bundle')) {
          return http.Response.bytes(
            zipBytes,
            200,
            headers: const <String, String>{'content-type': 'application/zip'},
          );
        }
        return http.Response('', 404);
      }),
    )..setAccessToken('tok-owner');

    final controller = DossiersDocumentsController(
      apiClient: api,
      idempotencyKeyStore: IdempotencyKeyStore(),
      platformBridge: bridge,
    );

    final dossier = await controller.createDossier(
      unitId: 'unit-1',
      kind: 'LIABILITY_CHANGE',
      title: 'Đổi người chịu phí tháng 7',
      validFrom: '2026-07-01',
      data: const <String, Object?>{
        'liable_person_id': '00000000-0000-0000-0000-000000000001',
        'evidence_reference': 'BB-2026-07',
      },
    );
    expect(dossier?.kind, 'LIABILITY_CHANGE');

    final docV1 = await controller.uploadDocument(
      unitId: 'unit-1',
      title: 'Hợp đồng thuê',
      file: PickedBinaryFile(
        fileName: 'hop-dong.pdf',
        mimeType: 'application/pdf',
        bytes: pdfBytes,
      ),
    );
    expect(docV1?.contentVersion, 1);

    final docV2 = await controller.uploadDocument(
      unitId: 'unit-1',
      title: 'Hợp đồng thuê',
      replacesId: docV1!.id,
      file: PickedBinaryFile(
        fileName: 'hop-dong.pdf',
        mimeType: 'application/pdf',
        bytes: pdfBytes,
      ),
    );
    expect(docV2?.contentVersion, 2);

    final opened = await controller.downloadAndOpenDocument(
      document: docV2!,
      unitId: 'unit-1',
    );
    expect(opened, isTrue);
    expect(bridge.openedDownloads.first, contains('hop-dong.pdf|application/pdf'));

    final oversizedDoc = ResidentDocumentItem(
      id: 'doc-huge',
      title: 'Tài liệu quá lớn',
      originalName: 'huge.pdf',
      mimeType: 'application/pdf',
      sizeBytes: DossiersDocumentsController.maxZipTotalBytes + 1,
      contentVersion: 1,
      createdAt: DateTime.now().toUtc(),
    );
    expect(
      await controller.exportDocumentsZip(
        unitId: 'unit-1',
        selectedDocuments: <ResidentDocumentItem>[oversizedDoc],
      ),
      isFalse,
    );
    expect(controller.lastError?.status, 413);

    final zipOk = await controller.exportDocumentsZip(
      unitId: 'unit-1',
      selectedDocuments: <ResidentDocumentItem>[docV2],
    );
    expect(zipOk, isTrue);
    expect(
      bridge.openedDownloads.last,
      contains('greencity-documents-bundle.zip|application/zip'),
    );
  });
}
