import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:greencity_mobile/core/network/api_client.dart';
import 'package:greencity_mobile/core/network/idempotency_key_store.dart';
import 'package:greencity_mobile/core/realtime/realtime_hub.dart';
import 'package:greencity_mobile/core/security/device_platform.dart';
import 'package:greencity_mobile/core/security/private_memory_image.dart';
import 'package:greencity_mobile/features/service_requests/service_requests_controller.dart';
import 'package:greencity_mobile/features/support_chat/support_chat_controller.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

final Uint8List _validPng = base64Decode(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=',
);

void main() {
  test('SupportChatController reuses client_message_id on retry and uploads raw binary image with headers', () async {
    final sentClientIds = <String>[];
    var textAttempts = 0;
    String? imageIdempotencyKey;
    String? imageFileNameHeader;
    String? imageCaptionHeader;
    String? imageClientMsgQuery;
    Uint8List? uploadedBytes;

    final api = GreenCityApiClient(
      baseUrl: 'http://127.0.0.1:8000/api/v1',
      clientFactory: () => MockClient((request) async {
        if (request.url.path.endsWith('/support-chat/resident/messages')) {
          textAttempts += 1;
          final payload = jsonDecode(request.body) as Map<String, dynamic>;
          sentClientIds.add(payload['client_message_id'] as String);
          if (textAttempts == 1) {
            return http.Response(
              jsonEncode(<String, dynamic>{
                'code': 'ERR-TEMPORARY',
                'message': 'Mất kết nối tạm thời.',
              }),
              503,
              headers: const <String, String>{'content-type': 'application/json'},
            );
          }
          return http.Response(
            jsonEncode(<String, dynamic>{'chat_id': 'chat-1', 'sequence': 1}),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/support-chat/resident/attachments')) {
          imageIdempotencyKey = request.headers['idempotency-key'];
          imageFileNameHeader = request.headers['x-file-name'];
          imageCaptionHeader = request.headers['x-message-caption'];
          imageClientMsgQuery = request.url.queryParameters['client_message_id'];
          uploadedBytes = request.bodyBytes;
          return http.Response(
            jsonEncode(<String, dynamic>{'chat_id': 'chat-1', 'sequence': 2}),
            201,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/support-chat/resident/unit-1')) {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'voice_enabled': false,
              'staff_on_duty_count': 1,
              'has_staff_on_duty': true,
              'unread_total': 0,
              'chats': <Map<String, dynamic>>[
                <String, dynamic>{
                  'id': 'chat-1',
                  'unit_id': 'unit-1',
                  'unit_number': 'A101',
                  'building_id': 'b-1',
                  'building_code': 'A1',
                  'building_name': 'Tòa A1',
                  'status': 'queued',
                  'queue_position': 1,
                  'unread_count': 0,
                  'last_sequence': textAttempts >= 2 ? 2 : 1,
                  'read_sequence': 1,
                  'incoming_call': false,
                  'active_call': false,
                },
              ],
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/support-chat/resident/conversations/chat-1/messages')) {
          final after = int.tryParse(request.url.queryParameters['after'] ?? '');
          final all = <Map<String, dynamic>>[
            <String, dynamic>{
              'sequence': 1,
              'sender': 'resident',
              'sender_name': 'Trần Thảo Vy',
              'is_own': true,
              'message_kind': 'text',
              'body': 'Nhờ hỗ trợ kiểm tra áp lực nước',
              'created_at': '2026-06-01T08:00:00Z',
            },
            if (imageIdempotencyKey != null)
              <String, dynamic>{
                'sequence': 2,
                'sender': 'resident',
                'sender_name': 'Trần Thảo Vy',
                'is_own': true,
                'message_kind': 'image',
                'body': 'Ảnh đồng hồ nước',
                'attachment': <String, dynamic>{
                  'original_name': 'anh-dong-ho.png',
                  'mime_type': 'image/png',
                  'size_bytes': _validPng.length,
                },
                'created_at': '2026-06-01T08:01:00Z',
              },
          ];
          final items = after == null
              ? all
              : all.where((m) => (m['sequence'] as int) > after).toList();
          return http.Response(
            jsonEncode(<String, dynamic>{
              'items': items,
              'before': null,
              'has_more_after': false,
              'last_sequence': all.length,
              'read_sequence': all.length,
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        return http.Response('', 404);
      }),
    )..setAccessToken('tok-resident');

    final realtime = RealtimeHub(apiClient: api, onResyncRequired: () async {});
    final controller = SupportChatController(apiClient: api, realtimeHub: realtime);

    final firstOk = await controller.sendText(
      unitId: 'unit-1',
      body: 'Nhờ hỗ trợ kiểm tra áp lực nước',
    );
    expect(firstOk, isFalse);
    expect(controller.pendingOutgoing.length, 1);
    expect(controller.pendingOutgoing.single.failed, isTrue);

    final retryClientId = controller.pendingOutgoing.single.clientMessageId;
    final retryOk = await controller.retryPendingMessage(retryClientId);
    expect(retryOk, isTrue);
    expect(sentClientIds.length, 2);
    expect(sentClientIds[0], sentClientIds[1]);
    expect(controller.pendingOutgoing, isEmpty);
    expect(controller.messages.length, 1);

    final tooLarge = PickedBinaryFile(
      fileName: 'huge.png',
      mimeType: 'image/png',
      bytes: Uint8List(SupportChatController.maxImageBytes + 1),
    );
    final hugeOk = await controller.sendImage(unitId: 'unit-1', file: tooLarge);
    expect(hugeOk, isFalse);
    expect(controller.lastError?.status, 413);

    final imageOk = await controller.sendImage(
      unitId: 'unit-1',
      file: PickedBinaryFile(
        fileName: 'anh-dong-ho.png',
        mimeType: 'image/png',
        bytes: _validPng,
      ),
      caption: 'Ảnh đồng hồ nước',
    );
    expect(imageOk, isTrue);
    expect(imageIdempotencyKey, isNotNull);
    expect(imageFileNameHeader, 'anh-dong-ho.png');
    expect(Uri.decodeComponent(imageCaptionHeader ?? ''), 'Ảnh đồng hồ nước');
    expect(imageClientMsgQuery, isNotNull);
    expect(uploadedBytes, _validPng);
    expect(controller.messages.length, 2);

    controller.dispose();
    realtime.dispose();
  });

  test('SupportChatController catches up missed messages after Doze, tracks shift handover, closes and submits CSAT', () async {
    var phase = 'before_doze';
    var closed = false;
    int? submittedScore;
    String? submittedComment;

    final api = GreenCityApiClient(
      baseUrl: 'http://127.0.0.1:8000/api/v1',
      clientFactory: () => MockClient((request) async {
        if (request.url.path.endsWith('/support-chat/resident/unit-1')) {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'voice_enabled': false,
              'staff_on_duty_count': 2,
              'has_staff_on_duty': true,
              'unread_total': phase == 'after_doze' && !closed ? 3 : 0,
              'chats': <Map<String, dynamic>>[
                <String, dynamic>{
                  'id': 'chat-1',
                  'unit_id': 'unit-1',
                  'unit_number': 'A101',
                  'building_id': 'b-1',
                  'building_code': 'A1',
                  'building_name': 'Tòa A1',
                  'status': closed ? 'closed' : 'assigned',
                  'assigned_staff_name': phase == 'before_doze'
                      ? 'Nguyễn Minh Anh'
                      : 'Lê Hải Đăng',
                  'unread_count': phase == 'after_doze' && !closed ? 3 : 0,
                  'last_sequence': phase == 'before_doze' ? 2 : 5,
                  'read_sequence': 2,
                  'incoming_call': false,
                  'active_call': false,
                  'csat_score': submittedScore,
                  'csat_comment': submittedComment,
                },
              ],
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/support-chat/resident/conversations/chat-1/messages')) {
          final after = int.tryParse(request.url.queryParameters['after'] ?? '');
          if (after == null) {
            return http.Response(
              jsonEncode(<String, dynamic>{
                'items': <Map<String, dynamic>>[
                  <String, dynamic>{
                    'sequence': 1,
                    'sender': 'resident',
                    'sender_name': 'Trần Thảo Vy',
                    'is_own': true,
                    'message_kind': 'text',
                    'body': 'Xin chào',
                    'created_at': '2026-06-01T08:00:00Z',
                  },
                  <String, dynamic>{
                    'sequence': 2,
                    'sender': 'staff',
                    'sender_name': 'Nguyễn Minh Anh',
                    'is_own': false,
                    'message_kind': 'text',
                    'body': 'Em đang kiểm tra giúp chị ạ',
                    'created_at': '2026-06-01T08:01:00Z',
                  },
                ],
                'before': null,
                'has_more_after': false,
                'last_sequence': 2,
                'read_sequence': 2,
              }),
              200,
              headers: const <String, String>{'content-type': 'application/json'},
            );
          }
          if (after == 2) {
            return http.Response(
              jsonEncode(<String, dynamic>{
                'items': <Map<String, dynamic>>[
                  <String, dynamic>{
                    'sequence': 3,
                    'sender': 'staff',
                    'sender_name': 'Lê Hải Đăng',
                    'is_own': false,
                    'message_kind': 'system',
                    'body': 'Đã bàn giao ca sang Lê Hải Đăng',
                    'created_at': '2026-06-01T08:10:00Z',
                  },
                  <String, dynamic>{
                    'sequence': 4,
                    'sender': 'staff',
                    'sender_name': 'Lê Hải Đăng',
                    'is_own': false,
                    'message_kind': 'text',
                    'body': 'Em tiếp nhận ca hỗ trợ tiếp theo ạ',
                    'created_at': '2026-06-01T08:11:00Z',
                  },
                ],
                'before': null,
                'has_more_after': true,
                'last_sequence': 5,
                'read_sequence': 2,
              }),
              200,
              headers: const <String, String>{'content-type': 'application/json'},
            );
          }
          if (after == 4) {
            return http.Response(
              jsonEncode(<String, dynamic>{
                'items': <Map<String, dynamic>>[
                  <String, dynamic>{
                    'sequence': 5,
                    'sender': 'staff',
                    'sender_name': 'Lê Hải Đăng',
                    'is_own': false,
                    'message_kind': 'text',
                    'body': 'Kỹ thuật đã xác nhận xử lý xong ạ',
                    'created_at': '2026-06-01T08:12:00Z',
                  },
                ],
                'before': null,
                'has_more_after': false,
                'last_sequence': 5,
                'read_sequence': 2,
              }),
              200,
              headers: const <String, String>{'content-type': 'application/json'},
            );
          }
          return http.Response(
            jsonEncode(<String, dynamic>{
              'items': <dynamic>[],
              'before': null,
              'has_more_after': false,
              'last_sequence': 5,
              'read_sequence': 5,
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/support-chat/resident/conversations/chat-1/read')) {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'chat_id': 'chat-1',
              'read_sequence': 5,
              'last_sequence': 5,
              'unread_count': 0,
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/support-chat/resident/conversations/chat-1/close')) {
          closed = true;
          return http.Response(
            jsonEncode(<String, dynamic>{'chat_id': 'chat-1'}),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/support-chat/resident/conversations/chat-1/csat')) {
          final payload = jsonDecode(request.body) as Map<String, dynamic>;
          submittedScore = payload['score'] as int;
          submittedComment = payload['comment'] as String?;
          return http.Response(
            jsonEncode(<String, dynamic>{
              'chat_id': 'chat-1',
              'csat_score': submittedScore,
              'csat_comment': submittedComment,
              'csat_submitted_at': '2026-06-01T08:15:00Z',
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        return http.Response('', 404);
      }),
    )..setAccessToken('tok-resident');

    final realtime = RealtimeHub(apiClient: api, onResyncRequired: () async {});
    final controller = SupportChatController(apiClient: api, realtimeHub: realtime);

    await controller.loadInbox('unit-1', openActiveConversation: true);
    expect(controller.activeChat?.assignedStaffName, 'Nguyễn Minh Anh');
    expect(controller.messages.map((m) => m.sequence).toList(), <int>[1, 2]);

    phase = 'after_doze';
    await controller.resyncAfterRealtimeOrResume();
    expect(controller.activeChat?.assignedStaffName, 'Lê Hải Đăng');
    expect(controller.messages.map((m) => m.sequence).toList(), <int>[1, 2, 3, 4, 5]);

    final closeOk = await controller.closeConversation('chat-1');
    expect(closeOk, isTrue);
    expect(controller.activeChat?.isClosed, isTrue);
    expect(controller.activeChat?.canSubmitCsat, isTrue);

    final csatOk = await controller.submitCsat(
      chatId: 'chat-1',
      score: 5,
      comment: 'Hỗ trợ nhanh và tận tình',
    );
    expect(csatOk, isTrue);
    expect(controller.activeChat?.csatScore, 5);

    controller.dispose();
    realtime.dispose();
  });

  test('ServiceRequestsController handles 409 version conflict reload, appointments, base64 recheck, confirm, rate, and complaint', () async {
    var reqVersion = 1;
    var reqStatus = 'NEW';
    var apptVersion = 1;
    var apptStatus = 'PROPOSED';
    Map<String, dynamic>? recheckPayload;
    final portalActions = <String>[];

    final api = GreenCityApiClient(
      baseUrl: 'http://127.0.0.1:8000/api/v1',
      clientFactory: () => MockClient((request) async {
        if (request.url.path.endsWith('/resident/service-requests') &&
            request.method == 'GET') {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'items': <Map<String, dynamic>>[],
              'page': 1,
              'page_size': 20,
              'total': 0,
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/resident/service-requests/sr-1') &&
            request.method == 'GET') {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'id': 'sr-1',
              'code': 'SR-001',
              'unit_id': 'unit-1',
              'category_id': 'cat-1',
              'title': 'Rò rỉ nước bếp',
              'description': 'Đường ống dưới chậu rửa bị rỉ nhẹ',
              'priority': 'HIGH',
              'status': reqStatus,
              'version': reqVersion,
              'sla_deadline': '2026-06-02T08:00:00Z',
              'created_at': '2026-06-01T08:00:00Z',
              'updated_at': '2026-06-01T08:05:00Z',
              'resident_result': reqStatus == 'RESOLVED' || reqStatus == 'CLOSED'
                  ? <String, dynamic>{
                      'summary': 'Đã thay gioăng ống nước lần 2',
                      'photo_id': 'att-round-2',
                    }
                  : null,
              'previous_results': reqStatus == 'RESOLVED' || reqStatus == 'CLOSED'
                  ? <Map<String, dynamic>>[
                      <String, dynamic>{
                        'id': 'prev-1',
                        'summary': 'Đã siết lại khớp nối lần 1',
                        'photo_id': 'att-round-1',
                        'published_at': '2026-06-01T12:00:00Z',
                      },
                    ]
                  : <dynamic>[],
              'repair_appointment': <String, dynamic>{
                'id': 'appt-1',
                'service_request_id': 'sr-1',
                'unit_id': 'unit-1',
                'building_id': 'b-1',
                'assigned_staff_name': 'Kỹ thuật Hùng',
                'starts_at': '2026-06-02T09:00:00Z',
                'ends_at': '2026-06-02T11:00:00Z',
                'status': apptStatus,
                'version': apptVersion,
              },
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/resident/service-requests/sr-1') &&
            request.method == 'PATCH') {
          reqVersion = 2;
          reqStatus = 'IN_PROGRESS';
          return http.Response(
            jsonEncode(<String, dynamic>{
              'code': 'ERR-CONFLICT',
              'message': 'Phiên bản yêu cầu đã thay đổi.',
            }),
            409,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/resident/service-requests/sr-1/appointment/reschedule')) {
          apptVersion = 2;
          apptStatus = 'RESCHEDULE_REQUESTED';
          return http.Response(
            jsonEncode(<String, dynamic>{'id': 'appt-1', 'status': apptStatus, 'version': apptVersion}),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/resident/service-requests/sr-1/appointment/confirm')) {
          apptVersion = 3;
          apptStatus = 'CONFIRMED';
          return http.Response(
            jsonEncode(<String, dynamic>{'id': 'appt-1', 'status': apptStatus, 'version': apptVersion}),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/resident/service-requests/sr-1/recheck')) {
          recheckPayload = jsonDecode(request.body) as Map<String, dynamic>;
          reqVersion += 1;
          return http.Response(
            jsonEncode(<String, dynamic>{'id': 'msg-recheck'}),
            201,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/resident/service-requests/sr-1/timeline')) {
          return http.Response(
            jsonEncode(<String, dynamic>{'items': <dynamic>[]}),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/resident/service-requests/sr-1/evidence')) {
          return http.Response(
            jsonEncode(<String, dynamic>{'items': <dynamic>[]}),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/portal/requests/sr-1/messages') &&
            request.method == 'GET') {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'items': <dynamic>[],
              'version': reqVersion,
              'status': reqStatus,
              'csat_score': portalActions.contains('RATE') ? 5 : null,
              'complaint_open': portalActions.contains('COMPLAINT'),
              'can_confirm': reqStatus == 'RESOLVED',
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/portal/requests/sr-1/messages') &&
            request.method == 'POST') {
          final payload = jsonDecode(request.body) as Map<String, dynamic>;
          final action = payload['action'] as String;
          portalActions.add(action);
          reqVersion += 1;
          if (action == 'CONFIRM') {
            reqStatus = 'CLOSED';
          }
          return http.Response(
            jsonEncode(<String, dynamic>{'id': 'msg-$action'}),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        return http.Response('', 404);
      }),
    )..setAccessToken('tok-resident');

    final controller = ServiceRequestsController(
      apiClient: api,
      idempotencyKeyStore: IdempotencyKeyStore(),
    );

    await controller.loadDetail('sr-1');
    expect(controller.activeDetail?.request.canEdit, isTrue);

    final conflictOk = await controller.updateRequest(
      requestId: 'sr-1',
      expectedVersion: 1,
      title: 'Tiêu đề sửa muộn',
    );
    expect(conflictOk, isFalse);
    expect(controller.actionError?.isConflict, isTrue);
    expect(controller.activeDetail?.request.version, 2);
    expect(controller.activeDetail?.request.canEdit, isFalse);

    final rescheduleOk = await controller.rescheduleAppointment(
      requestId: 'sr-1',
      expectedVersion: 1,
      preferredStartsAt: DateTime.utc(2026, 6, 3, 9, 0),
      preferredEndsAt: DateTime.utc(2026, 6, 3, 11, 0),
      reason: 'Gia đình đi làm buổi sáng hôm trước',
    );
    expect(rescheduleOk, isTrue);
    expect(controller.activeDetail?.request.repairAppointment?.status, 'RESCHEDULE_REQUESTED');

    final confirmApptOk = await controller.confirmAppointment(
      requestId: 'sr-1',
      expectedVersion: 2,
    );
    expect(confirmApptOk, isTrue);
    expect(controller.activeDetail?.request.repairAppointment?.status, 'CONFIRMED');

    reqStatus = 'RESOLVED';
    await controller.loadDetail('sr-1');
    expect(controller.activeDetail?.request.residentResult?.summary, contains('lần 2'));
    expect(controller.activeDetail?.request.previousResults.single.summary, contains('lần 1'));

    final recheckOk = await controller.submitRecheck(
      requestId: 'sr-1',
      expectedVersion: reqVersion,
      reason: 'Vẫn còn rỉ nước dưới chậu',
      photo: PickedBinaryFile(
        fileName: 'recheck.png',
        mimeType: 'image/png',
        bytes: _validPng,
      ),
    );
    expect(recheckOk, isTrue);
    expect((recheckPayload?['photo'] as Map<String, dynamic>?)?['content'], base64Encode(_validPng));

    final confirmOk = await controller.submitPortalAction(
      requestId: 'sr-1',
      action: 'CONFIRM',
      expectedVersion: reqVersion,
      reason: 'Đã hết rò rỉ nước',
    );
    expect(confirmOk, isTrue);
    expect(controller.activeDetail?.request.status, 'CLOSED');

    final rateOk = await controller.submitPortalAction(
      requestId: 'sr-1',
      action: 'RATE',
      expectedVersion: reqVersion,
      reason: 'Xử lý rất tốt',
      data: const <String, Object>{'score': 5},
    );
    expect(rateOk, isTrue);
    expect(controller.activeDetail?.messages.csatScore, 5);

    final complaintOk = await controller.submitPortalAction(
      requestId: 'sr-1',
      action: 'COMPLAINT',
      expectedVersion: reqVersion,
      reason: 'Thời gian hẹn đầu tiên chưa được báo trước',
    );
    expect(complaintOk, isTrue);
    expect(controller.activeDetail?.messages.complaintOpen, isTrue);
  });

  testWidgets('PrivateSignedMemoryImage exchanges signed-link and renders binary image in RAM only', (
    tester,
  ) async {
    String? receivedSignedToken;
    String? receivedAuth;
    final api = GreenCityApiClient(
      baseUrl: 'http://127.0.0.1:8000/api/v1',
      clientFactory: () => MockClient((request) async {
        if (request.url.path.endsWith('/signed-link')) {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'url': '/api/v1/resident/service-requests/sr-1/evidence/att-1/content?signed_token=sig-123',
              'expires_at': '2026-06-01T09:00:00Z',
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path.endsWith('/content')) {
          receivedSignedToken = request.url.queryParameters['signed_token'];
          receivedAuth = request.headers['authorization'];
          return http.Response.bytes(
            _validPng,
            200,
            headers: const <String, String>{
              'content-type': 'image/png',
              'cache-control': 'private, no-store',
            },
          );
        }
        return http.Response('', 404);
      }),
    )..setAccessToken('tok-signed-image');

    final vault = PrivateImageMemoryVault();
    await tester.pumpWidget(
      MultiProvider(
        providers: <InheritedProvider<dynamic>>[
          Provider<GreenCityApiClient>.value(value: api),
          Provider<PrivateImageMemoryVault>.value(value: vault),
        ],
        child: const MaterialApp(
          home: Scaffold(
            body: PrivateSignedMemoryImage(
              signedLinkApiPath: '/resident/service-requests/sr-1/evidence/att-1/signed-link',
              scopeKey: 'acc-1:0:unit-1',
              width: 100,
              height: 80,
            ),
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(receivedSignedToken, 'sig-123');
    expect(receivedAuth, 'Bearer tok-signed-image');
    expect(find.byType(Image), findsOneWidget);
    expect(vault.length, 1);
  });
}
