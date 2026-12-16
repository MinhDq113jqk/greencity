import 'dart:convert';
import 'dart:typed_data';

import 'package:crypto/crypto.dart';
import 'package:greencity_ops/app/session.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

class TestVault extends OpsVault {
  final entries = <String, Uint8List>{};
  final notifications = <({String title, String body, String? tag})>[];
  int notificationPermissionRequests = 0;
  bool full = false;
  @override
  Future<void> write(String scope, Uint8List data) async {
    if (full) throw StateError('Synthetic storage failure');
    entries[scope] = data;
  }

  @override
  Future<void> delete(String scope) async {
    entries.remove(scope);
  }

  @override
  Future<Uint8List?> read(String scope) async => entries[scope];

  @override
  Future<bool> requestNotificationPermission() async {
    notificationPermissionRequests += 1;
    return true;
  }

  @override
  Future<void> showNotification({
    required String title,
    required String body,
    String? tag,
  }) async {
    notifications.add((title: title, body: body, tag: tag));
  }
}

Json person(List<String> roles, {String site = 'a'}) => {
  'tenant_id': 'tenant',
  'account_id': 'member',
  'full_name': 'Nhân sự thử nghiệm',
  'active_site_id': site,
  'roles': roles,
  'allowed_sites': [
    {'id': 'a', 'name': 'GreenCity Riverside'},
    {'id': 'b', 'name': 'GreenCity Garden'},
  ],
};
http.Response reply(Object data, [int code = 200]) => http.Response.bytes(
  utf8.encode(jsonEncode(data)),
  code,
  headers: {'content-type': 'application/json; charset=utf-8'},
);

class Fixture {
  Fixture(
    this.roles, {
    TestVault? vault,
    this.autoUpload = false,
    this.clock = DateTime.now,
  }) : store = vault ?? TestVault();
  final List<String> roles;
  final TestVault store;
  final bool autoUpload;
  final DateTime Function() clock;
  final requests = <http.Request>[];
  String site = 'a';
  String orderState = 'ASSIGNED';
  int orderVersion = 5;
  bool completed = false;
  bool failPhoto = false;
  bool corruptReceipt = false;
  bool revoked = false;
  String shiftStatus = 'PLANNED';
  bool visited = false;
  bool submitted = false;
  bool failSwitch = false;
  bool failUnits = false;
  bool expired = false;
  bool dropLogResponse = false;
  bool dropParkingResponse = false;
  bool dropExitResponse = false;
  bool missed = false;
  bool handoffDraftEnabled = false;
  bool handoffDraftUnavailable = false;
  bool staleHandoffDraft = false;
  bool photoCheckEnabled = false;
  List<String> photoIssues = ['TOO_DARK'];
  List<Json> workEvidence = [];
  List<Json> costLines = [];
  List<Json> portalBuildings = [];
  List<Json> scheduleItems = [];
  List<Json> notifications = [];
  List<Json> incidents = [];
  Json request = {
    'id': 'r1',
    'title': 'Kiểm tra lối đi',
    'code': 'YC-01',
    'status': 'TRIAGED',
    'version': 2,
    'routing_department': 'SECURITY',
    'routing_status': 'ROUTED',
    'building_name': 'Tòa A',
    'priority': 'HIGH',
  };
  Json? visit;
  late final session = OpsSession(
    Environment.dev,
    vault: store,
    live: false,
    automaticUploads: autoUpload,
    clock: clock,
    factory: () => MockClient(handle),
  );
  Future<http.Response> handle(http.Request r) async {
    requests.add(r);
    final path = r.url.path.substring('/api/v1'.length);
    switch (path) {
      case '/auth/logout':
        return http.Response('', 204);
      case '/auth/switch-site':
        if (failSwitch) return reply({}, 403);
        site = jsonDecode(r.body)['site_id'];
        return reply({
          'access_token': 'synthetic-$site',
          'user': person(roles, site: site),
        });
      case '/auth/login':
        return reply({
          'access_token': 'synthetic',
          'user': person(roles, site: site),
        });
      case '/auth/me':
        if (expired) return reply({}, 401);
        return reply(person(roles, site: site));
      case '/portal/operations/my-schedule':
        return reply({
          'items': scheduleItems,
          'unscheduled': [
            {
              'id': 'w1',
              'kind': 'WORK_ORDER',
              'title': 'Kiểm tra máy bơm nước',
              'status': orderState,
              'due_at': '2025-05-10T06:00:00Z',
              'building_name': 'Tòa A',
              'unit_number': '1205',
              'priority': 'HIGH',
              'needs_rework': orderState == 'IN_PROGRESS',
            },
            {
              'id': 'w2',
              'kind': 'WORK_ORDER',
              'title': 'Thay đèn hành lang tầng 8',
              'status': 'IN_PROGRESS',
              'building_name': 'Tòa B',
              'priority': 'LOW',
            },
            {
              'id': 'w3',
              'kind': 'WORK_ORDER',
              'title': 'Bảo trì hệ thống thông gió',
              'status': 'WAITING_ACCEPTANCE',
              'building_name': 'Tòa A',
              'is_maintenance': true,
            },
          ],
        });
      case '/portal/operations/my-schedule/entries/entry/edit':
        return reply({});
      case '/portal/operations/my-work':
        return reply({'items': []});
      case '/work-orders/w1/start':
        orderState = 'IN_PROGRESS';
        orderVersion++;
        return reply({});
      case '/work-orders/w1/checklist/c1':
        completed = (jsonDecode(r.body) as Json)['is_completed'] == true;
        orderVersion++;
        return reply({});
      case '/work-orders/w1/submit':
        orderState = 'WAITING_ACCEPTANCE';
        return reply({});
      case '/work-orders/w1':
        return reply({
          'id': 'w1',
          'code': 'WO-032',
          'building_name': 'Tòa A',
          'unit_number': '1205',
          'priority': 'HIGH',
          'repair_appointment_status': 'CONFIRMED',
          'repair_appointment_starts_at': '2026-12-13T02:00:00Z',
          'repair_appointment_ends_at': '2026-12-13T03:00:00Z',
          'title': 'Kiểm tra máy bơm nước',
          'description': 'Kiểm tra áp suất tại phòng bơm tầng hầm.',
          'assigned_to_id': revoked ? 'other' : 'member',
          'version': orderVersion,
          'status': orderState,
          'checklist': [
            {
              'id': 'c1',
              'label': 'Đo áp suất',
              'is_required': true,
              'is_completed': completed,
              'version': 2,
            },
          ],
        });
      case '/work-orders/w1/evidence':
        if (r.method == 'GET') return reply(workEvidence);
        return failPhoto
            ? reply({}, 503)
            : reply({
                'id': 'photo',
                'work_order_id': corruptReceipt ? 'other' : 'w1',
                'evidence_stage': r.headers['X-Evidence-Stage'],
                'sha256': sha256.convert(r.bodyBytes).toString(),
              }, 201);
      case '/work-orders/w1/evidence/quality':
        return reply({'enabled': photoCheckEnabled});
      case '/work-orders/w1/evidence/p1/quality':
        return reply({'issues': photoIssues});
      case '/work-orders/w1/cost-lines':
        if (r.method == 'GET') return reply(costLines);
        final body = jsonDecode(r.body) as Json;
        if (body['cost_bearer'] == 'RESIDENT' &&
            body['evidence_attachment_id'] == null) {
          return reply({
            'error': {
              'code': 'ERR-CHECKLIST-INCOMPLETE',
              'message': 'Chi phí cư dân cần bằng chứng.',
            },
          }, 422);
        }
        final created = {'id': 'cl-${costLines.length + 1}', ...body};
        costLines.add(created);
        return reply(created, 201);
      case '/security/assignees':
        return reply([
          {'id': 'member', 'full_name': 'Người đang trực'},
          {'id': 'receiver', 'full_name': 'Người nhận ca'},
        ]);
      case '/ai/security/shift-handoff-summary':
        if (handoffDraftUnavailable) return reply({}, 503);
        return reply({
          'shift_id': 's',
          'shift_version': staleHandoffDraft ? 1 : 2,
          'mode': 'RULES',
          'summary': 'Cần kiểm tra lại sảnh chính.',
          'as_of': '2026-12-13T01:00:00Z',
          'sources': [
            {
              'kind': 'patrol',
              'count': 1,
              'items': [
                {
                  'id': 'point',
                  'reference': 'Sảnh chính tòa A',
                  'occurred_at': '2026-12-13T00:40:00Z',
                },
              ],
            },
          ],
        });
      case '/security/shifts/s/handoffs':
        return reply({'id': 's'}, 201);
      case '/security/dashboard':
        return reply({
          'handoff_draft_enabled': handoffDraftEnabled,
          'shifts': [
            {
              'id': 's',
              'assigned_to_id': 'member',
              'status': shiftStatus,
              'scheduled_start_at': '2026-12-13T00:00:00Z',
              'scheduled_end_at': '2026-12-13T08:00:00Z',
              'building_id': 'b1',
              'version': 2,
              'patrol_windows': [
                {
                  'id': 'point',
                  'version': 1,
                  'patrol_point_name': 'Sảnh chính tòa A',
                  'window_start_at': '2026-12-13T00:00:00Z',
                  'window_end_at': '2026-12-13T01:00:00Z',
                  'status': missed ? 'MISSED' : 'SCHEDULED',
                  if (missed) 'missed_reason': 'Hỗ trợ cư dân',
                  'logs': visited
                      ? [
                          {'event_type': 'CHECK_IN'},
                        ]
                      : [],
                },
              ],
            },
          ],
          'incidents': incidents,
        });
      case '/security/patrol-windows/point/missed':
        missed = true;
        return reply({});
      case '/security/incidents/i1/escalations/e1/acknowledgements':
        incidents.single['escalations'][0]['acknowledgement'] = {'id': 'a1'};
        return reply(incidents.single, 201);
      case '/security/incidents/i1/transition':
        final update = jsonDecode(r.body) as Json;
        incidents.single.addAll({
          'status': update['status'],
          'conclusion': update['conclusion'],
          'version': incidents.single['version'] + 1,
        });
        return reply(incidents.single);
      case '/service-requests':
        return reply({
          'items': [request],
          'total': 1,
        });
      case '/service-requests/r1':
        return reply(request);
      case '/service-requests/r1/department-action':
        final action = jsonDecode(r.body) as Json;
        final next = action['action'] == 'START' ? 'IN_PROGRESS' : 'RESOLVED';
        request.addAll({
          'status': next,
          'routing_status': next,
          'version': request['version'] + 1,
          'routing_result_summary': action['result_summary'],
        });
        return reply(request);
      case '/security/shifts/s/start':
        shiftStatus = 'IN_PROGRESS';
        return reply({});
      case '/security/patrol-windows/point/logs':
        visited = true;
        if (dropLogResponse) throw http.ClientException('Connection closed');
        return reply({}, 201);
      case '/portal/resources':
        return reply({
          'items': [
            {
              'id': 'p1',
              'kind': 'PARKING',
              'status': 'OPEN',
              'name': 'Bãi xe tòa A',
            },
            {
              'id': 'p2',
              'kind': 'PARKING',
              'status': 'CLOSED',
              'name': 'Bãi xe đã đóng',
            },
          ],
        });
      case '/portal/control/visitor-parking':
        if (r.method == 'GET') {
          return reply({
            'items': [?visit],
          });
        }
        visit = <String, dynamic>{
          ...jsonDecode(r.body) as Json,
          'id': 'v',
          'entered_at': '2026-12-13T08:00:00Z',
          'status': 'ENTERED',
          'version': 1,
          'fee_vnd': 0,
          'paid_vnd': 0,
        };
        if (dropParkingResponse) {
          throw http.ClientException('Connection closed');
        }
        return reply(visit!, 201);
      case '/portal/control/visitor-parking/v/actions':
        if (dropExitResponse) throw http.ClientException('Connection closed');
        final command = jsonDecode(r.body) as Json;
        if (visit!['version'] != command['expected_version']) {
          return reply({}, 409);
        }
        switch (command['action']) {
          case 'EXIT':
            visit!.addAll({
              'status': 'EXITED',
              'exited_at': '2026-12-13T08:15:00Z',
              'fee_vnd': visit!['rate_vnd'],
            });
          case 'RECEIPT':
            visit!.addAll({
              'status': 'PAID',
              'paid_vnd': visit!['fee_vnd'],
              'receipt_reference': command['data']['reference'],
            });
          case 'RECONCILE':
            visit!['status'] = 'RECONCILED';
        }
        visit!['version']++;
        return reply(visit!);
      case '/portal/vehicles':
        return reply({
          'items': [
            {'plate': '30A-12345', 'status': 'ACTIVE'},
          ],
        });
      case '/notifications':
        return reply({'items': notifications});
      case '/notifications/n1/read':
        notifications.single['read_at'] = '2026-12-13T00:01:00Z';
        return reply({});
      case '/portal/options':
        return reply({'buildings': portalBuildings, 'units': []});
      case '/units/unit/360':
        return reply({
          'id': 'unit',
          'unit_number': '1205',
          'floor': 12,
          'area_m2': 75.5,
          'status': 'OCCUPIED',
          'building_id': 'b1',
          'building_name': 'Tòa A',
          'residents_visible': false,
          'residents': <Json>[],
          'operations_summary': {
            'active_vehicles_count': 2,
            'active_credentials_count': 3,
            'active_meters_count': 1,
            'open_service_requests_count': 1,
          },
        });
      case '/units/search':
        if (failUnits) return reply({}, 503);
        return reply({
          'items': [
            {
              'id': 'unit',
              'unit_number': '1205',
              'floor': 12,
              'building_id': 'b1',
              'building_name': 'Tòa A',
            },
          ],
        });
      case '/portal/assistant/options':
        return reply({
          'workflow_enabled': true,
          'knowledge_enabled': true,
          'streaming_enabled': true,
          'active_agent_code': roles.contains('technician')
              ? 'TECHNICAL_AGENT'
              : 'SECURITY_AGENT',
          'prompt_groups': [
            {
              'code': 'TECHNICIAN',
              'label': 'Kỹ thuật viên hiện trường',
              'agent_code': 'TECHNICAL_AGENT',
              'prompts': [
                'Xem công việc của tôi và các phiếu được giao trong ca trực',
                'Quy trình an toàn điện và khóa nguồn LOTO trước khi sửa chữa',
              ],
            },
            {
              'code': 'SECURITY',
              'label': 'An ninh, Tuần tra & Kiểm soát',
              'agent_code': 'SECURITY_AGENT',
              'prompts': [
                'Tổng hợp ca trực, tình hình tuần tra và sự cố an ninh trong ca',
                'Hỗ trợ soạn nội dung bàn giao ca trực an ninh hiện tại',
              ],
            },
          ],
          'suggested_prompts': [
            'Xem công việc của tôi và các phiếu được giao trong ca trực',
          ],
        });
      case '/portal/assistant/workflow':
        final body = jsonDecode(r.body) as Json;
        return reply({
          'reply': 'Bạn đang có 1 phiếu kỹ thuật ưu tiên: ${body['query']}.',
          'detected_language': 'vi',
          'standalone_query': body['query'],
          'routes': ['SHIFT_QUEUE'],
          'agent_code': roles.contains('technician')
              ? 'TECHNICAL_AGENT'
              : 'SECURITY_AGENT',
          'conversation_id': 'conv-1',
          'conversation_version': 1,
          'evaluation': {
            'status': 'PASS',
            'iterations': 1,
            'verified_facts': true,
          },
          'tool_cards': [
            {
              'tool_name': 'shift_queue',
              'title': 'Danh sách phiếu trong ca',
              'state': 'output-available',
              'summary': '1 phiếu đang mở trong phạm vi phụ trách.',
              'items': [
                {'code': 'WO-101', 'title': 'Kiểm tra bơm nước', 'status': 'IN_PROGRESS'},
              ],
            },
          ],
          'citations': [
            {
              'source': 'guides',
              'id': 'g1',
              'title': 'Quy trình an toàn kỹ thuật',
              'version': 1,
              'section': 'Mục 2.1',
              'excerpt': 'Ngắt cầu dao và treo biển khóa nguồn trước khi thao tác.',
            },
          ],
          'steps': [],
        });
      case '/portal/assistant/knowledge':
        return reply({
          'reply': 'Luôn khóa nguồn LOTO và chụp ảnh trước sau khi xử lý.',
          'citations': [
            {
              'source': 'guides',
              'id': 'g1',
              'title': 'Sổ tay vận hành hiện trường',
              'version': 1,
              'section': 'An toàn điện',
              'excerpt': 'Áp dụng quy trình khóa nguồn LOTO bắt buộc.',
            },
          ],
          'used_fallback': false,
        });
      case '/portal/operations/records':
        if (r.method == 'POST') return reply({'id': 'v1'}, 201);
        return reply({
          'items': r.url.queryParameters['kind'] == 'RULE'
              ? [
                  {
                    'id': 'rule',
                    'title': 'Nội quy khu vực chung',
                    'building_id': 'b1',
                  },
                ]
              : [
                  {
                    'id': 'v1',
                    'account_id': 'member',
                    'title': 'Để xe sai vị trí',
                    'data': {
                      'description': 'Xe đỗ tại lối đi',
                      'evidence_reference': 'SYN-1',
                    },
                    'status': submitted ? 'SUBMITTED' : 'DRAFT',
                    'version': 3,
                  },
                ],
        });
      case '/portal/operations/records/v1/evidence':
        return reply({'items': []});
      case '/portal/operations/records/v1/actions':
        submitted = true;
        return reply({});
    }
    return reply({}, 404);
  }

  Future<void> login() => session.login('synthetic', 'test-only');
}
