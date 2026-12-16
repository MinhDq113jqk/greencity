import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../app/session.dart';
import '../app/ui.dart';
import 'assistant.dart';
import 'parking.dart';
import 'reports.dart';
import 'security_handoff.dart';
import 'security_requests.dart';
export 'reports.dart' show Incidents;

class GuardBoard extends StatelessWidget {
  const GuardBoard(this.s, {super.key, this.shiftId, this.assignmentId});
  final OpsSession s;
  final String? shiftId, assignmentId;
  Future<Json> load() async {
    final (data, offers) = await (
      s.api.getJson('/security/dashboard'),
      s.assignments('SECURITY'),
    ).wait;
    return {...data, 'offers': offers};
  }

  @override
  Widget build(BuildContext context) => LoadPane<Json>(
    load: load,
    updates: s.hub?.events,
    builder: (data, reload) {
      final offers = rows(data['offers'])
          .where(
            (offer) =>
                (assignmentId == null || offer['id'] == assignmentId) &&
                (shiftId == null || offer['data']?['target_id'] == shiftId),
          )
          .toList();
      final shifts =
          rows(data['shifts'])
              .where(
                (v) =>
                    v['assigned_to_id'] == s.user!.accountId &&
                    (shiftId == null || shiftId == v['id']) &&
                    (assignmentId == null ||
                        offers.any(
                          (o) => o['data']?['target_id'] == v['id'],
                        )) &&
                    {'IN_PROGRESS', 'PLANNED'}.contains(v['status']),
              )
              .toList()
            ..sort((a, b) {
              if (a['status'] != b['status']) {
                return a['status'] == 'IN_PROGRESS' ? -1 : 1;
              }
              return textOf(a['scheduled_start_at'])
                  .compareTo(textOf(b['scheduled_start_at']));
            });
      return scroll([
        if (shiftId == null && assignmentId == null) ...[
          Act(
            'Yêu cầu cư dân chuyển đến',
            () => open(context, SecurityRequests(s)),
            secondary: true,
            icon: Icons.forum_outlined,
          ),
          const SizedBox(height: 14),
        ],
        for (final offer in offers)
          Panel(
            accent: amber,
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                const Align(
                  alignment: Alignment.centerLeft,
                  child: Label(
                    'Chờ nhận ca',
                    tone: LabelTone.warning,
                    icon: Icons.notifications_active_outlined,
                  ),
                ),
                const SizedBox(height: 10),
                Text(offer['title'], style: title),
                const SizedBox(height: 12),
                Act(
                  'Xác nhận nhận ca',
                  () async {
                    final ref = await askText(
                      context,
                      'Căn cứ nhận ca',
                      'Nhận ca',
                    );
                    if (ref == null) return;
                    await s.acknowledge(offer, evidence: ref);
                    if (context.mounted) await reload();
                  },
                  icon: Icons.how_to_reg_outlined,
                ),
              ],
            ),
          ),
        if (shifts.isEmpty && offers.isEmpty)
          empty(
            shiftId == null && assignmentId == null
                ? 'Bạn chưa có ca trực đang làm hoặc sắp tới.'
                : 'Ca trực đã kết thúc hoặc không còn được giao cho bạn.',
            icon: Icons.shield_outlined,
          ),
        for (final shift in shifts)
          ShiftPanel(
            s,
            shift,
            reload,
            draftsEnabled: data['handoff_draft_enabled'] == true,
          ),
      ]);
    },
  );
}

class ShiftPanel extends StatelessWidget {
  const ShiftPanel(
    this.s,
    this.shift,
    this.reload, {
    super.key,
    required this.draftsEnabled,
  });
  final OpsSession s;
  final Json shift;
  final bool draftsEnabled;
  final Future<void> Function() reload;
  String get path => '/security/shifts/${shift['id']}';
  Future<void> handoff(BuildContext context) async {
    final candidates = await s.api.getList(
      '/security/assignees',
      queryParameters: {
        'shift_id': shift['id'],
        'building_id': shift['building_id'],
      },
    );
    if (!context.mounted) return;
    final recipients = candidates
        .where((v) => v['id'] != s.user!.accountId)
        .toList();
    if (recipients.isEmpty) {
      tell(context, 'Chưa có người nhận bàn giao trong tòa nhà.');
      return;
    }
    final receiver = await showModalBottomSheet<Json>(
      context: context,
      builder: (c) => SafeArea(
        child: scroll([
          section('Người nhận bàn giao'),
          for (final person in recipients)
            ListTile(
              title: Text(person['full_name']),
              onTap: () => Navigator.pop(c, person),
            ),
        ]),
      ),
    );
    if (receiver == null || !context.mounted) return;
    final sent = await open<bool>(
      context,
      SecurityHandoff(s, shift, receiver, draftsEnabled: draftsEnabled),
    );
    if (context.mounted && sent == true) {
      tell(context, 'Đã ghi nhận bàn giao.');
      await reload();
    }
  }

  Future<void> visitor(BuildContext context) async {
    final name = await askText(
      context,
      'Họ tên khách',
      'Tiếp tục',
      min: 2,
      max: 200,
    );
    if (name == null || !context.mounted) return;
    final purpose = await askText(context, 'Mục đích đến', 'Ghi nhận khách');
    if (purpose == null) return;
    await s.recordEvent('$path/visitors', {
      'visitor_name': name,
      'visit_purpose': purpose,
    }, 'checked_in_at');
    if (context.mounted) {
      tell(context, 'Đã ghi nhận khách đến.');
      await reload();
    }
  }

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final active = shift['status'] == 'IN_PROGRESS';
    final windows = rows(shift['patrol_windows']);
    final done = windows.where((w) => w['status'] == 'COMPLETED').length;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        District(
          image: opsSecurityBackdrop,
          inset: const EdgeInsets.fromLTRB(18, 16, 18, 16),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              SizedBox(
                width: double.infinity,
                child: Wrap(
                  alignment: WrapAlignment.spaceBetween,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  spacing: 8,
                  runSpacing: 6,
                  children: [
                    Text(
                      active ? 'ĐANG TRỰC' : 'CA SẮP TỚI',
                      style: const TextStyle(
                        color: leaf,
                        fontSize: 12,
                        fontWeight: FontWeight.w700,
                        letterSpacing: 1.4,
                      ),
                    ),
                    OpsAssistantTrigger(s),
                  ],
                ),
              ),
              const SizedBox(height: 10),
              Text(
                '${clockText(shift['scheduled_start_at'])} – ${clockText(shift['scheduled_end_at'])}',
                style: heading.copyWith(color: Colors.white, fontSize: 27),
              ),
              const SizedBox(height: 6),
              Text(
                'Ngày ${clockText(shift['scheduled_start_at'], date: true).split(' · ').first}  ·  $done/${windows.length} điểm',
                style: TextStyle(
                  color: Colors.white.withValues(alpha: 0.9),
                  fontSize: 14,
                  fontWeight: FontWeight.w500,
                ),
              ),
              if (windows.isNotEmpty) ...[
                const SizedBox(height: 14),
                LinearProgressIndicator(
                  value: done / windows.length,
                  color: leaf,
                  backgroundColor: Colors.white24,
                  minHeight: 7,
                  borderRadius: BorderRadius.circular(10),
                ),
              ],
            ],
          ),
        ),
        const SizedBox(height: 12),
        if (!active)
          Act('Bắt đầu ca trực', () async {
            await s.command('$path/start', {
              'expected_version': shift['version'],
            });
            if (context.mounted) await reload();
          }, icon: Icons.play_arrow_rounded)
        else
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              Act(
                'Ghi nhận khách',
                () => visitor(context),
                secondary: true,
                icon: Icons.person_add_alt_1_outlined,
              ),
              Act(
                'Bàn giao ca',
                () => handoff(context),
                secondary: true,
                icon: Icons.swap_horiz_rounded,
              ),
            ],
          ),
        section('Điểm tuần tra', count: windows.length),
        if (windows.isEmpty) empty('Ca trực chưa có điểm tuần tra.'),
        for (final w in windows)
          Builder(
            builder: (_) {
              final logs = rows(w['logs']);
              final checkedIn = logs.any((log) => log['event_type'] == 'CHECK_IN');
              final status = w['status'];
              final cardAccent = status == 'MISSED'
                  ? scheme.error
                  : status == 'COMPLETED'
                  ? scheme.primary
                  : checkedIn
                  ? amber
                  : null;
              final labelTone = status == 'MISSED'
                  ? LabelTone.urgent
                  : status == 'COMPLETED'
                  ? LabelTone.normal
                  : checkedIn
                  ? LabelTone.warning
                  : LabelTone.info;
              return Panel(
                accent: cardAccent,
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Row(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Expanded(
                          child: Text(w['patrol_point_name'], style: title),
                        ),
                        const SizedBox(width: 8),
                        Flexible(
                          child: Label(statusText(status), tone: labelTone),
                        ),
                      ],
                    ),
                    MetaRow(
                      Icons.schedule_rounded,
                      '${clockText(w['window_start_at'])} – ${clockText(w['window_end_at'])}',
                    ),
                    if (status == 'MISSED')
                      MetaRow(
                        Icons.error_outline_rounded,
                        textOf(w['missed_reason'], 'Đã ghi nhận bỏ lỡ.'),
                        color: scheme.error,
                      ),
                    for (final log in logs)
                      if (log['event_type'] == 'CHECK_IN' &&
                          log['occurred_at'] != null)
                        MetaRow(
                          Icons.check_circle_outline_rounded,
                          'Đã có mặt lúc ${clockText(log['occurred_at'])}',
                          color: scheme.primary,
                        )
                      else if (log['event_type'] == 'NOTE')
                        MetaRow(
                          Icons.sticky_note_2_outlined,
                          '${clockText(log['occurred_at'])} · ${textOf(log['note'])}',
                        ),
                    if (active && status == 'SCHEDULED') ...[
                      const SizedBox(height: 12),
                      if (!checkedIn) ...[
                        Act('Xác nhận có mặt', () async {
                          await s.recordEvent(
                            '/security/patrol-windows/${w['id']}/logs',
                            {'event_type': 'CHECK_IN'},
                            'occurred_at',
                          );
                          if (context.mounted) await reload();
                        }, icon: Icons.place_outlined),
                        const SizedBox(height: 8),
                        Act(
                          'Ghi nhận bỏ lỡ',
                          () async {
                            final reason = await askText(
                              context,
                              'Lý do bỏ lỡ khung tuần tra',
                              'Xác nhận bỏ lỡ',
                            );
                            if (!context.mounted || reason == null) return;
                            await s.command(
                              '/security/patrol-windows/${w['id']}/missed',
                              {
                                'expected_version': w['version'],
                                'reason': reason,
                              },
                            );
                            if (context.mounted) await reload();
                          },
                          secondary: true,
                          icon: Icons.timer_off_outlined,
                        ),
                      ] else ...[
                        Act(
                          'Thêm ghi chú',
                          () async {
                            final note = await askText(
                              context,
                              'Ghi chú tuần tra',
                              'Lưu ghi chú',
                            );
                            if (note == null || !context.mounted) return;
                            await s.recordEvent(
                              '/security/patrol-windows/${w['id']}/logs',
                              {'event_type': 'NOTE', 'note': note},
                              'occurred_at',
                            );
                            if (context.mounted) await reload();
                          },
                          secondary: true,
                          icon: Icons.edit_note,
                        ),
                        const SizedBox(height: 8),
                        Act('Hoàn tất điểm tuần tra', () async {
                          final note = await askText(
                            context,
                            'Kết quả tuần tra',
                            'Xác nhận',
                          );
                          if (note == null) return;
                          await s.command(
                            '/security/patrol-windows/${w['id']}/complete',
                            {'expected_version': w['version'], 'note': note},
                          );
                          if (context.mounted) await reload();
                        }, icon: Icons.check),
                      ],
                    ],
                    if (active) ...[
                      const SizedBox(height: 6),
                      TextButton.icon(
                        onPressed: () async {
                          await open(context, NewReport(s, window: w));
                          if (context.mounted) await reload();
                        },
                        icon: const Icon(Icons.report_outlined),
                        label: const Text('Báo sự cố tại đây'),
                      ),
                    ],
                  ],
                ),
              );
            },
          ),
        const SizedBox(height: 12),
      ],
    );
  }
}

const lookupPaths = <String, String>{
  'Xe cư dân': '/portal/vehicles',
  'Thẻ xe': '/portal/credentials',
  'Thẻ ra vào': '/portal/control/access-cards',
  'Xe vãng lai': parkingPath,
  'Căn hộ': '/units/search',
};
Future<List<Json>> findFieldItems(
  OpsSession s,
  String type,
  String input, {
  bool suffix = false,
  String? buildingId,
}) async {
  final query = input.trim();
  if (query.isEmpty) return [];
  final result = await s.api.getJson(
    lookupPaths[type]!,
    queryParameters: type == 'Căn hộ'
        ? {'code': query, 'page_size': '30', 'building_id': ?buildingId}
        : {
            'q': query,
            'limit': '30',
            if (suffix) 'suffix': 'true',
            if (type == 'Thẻ xe') 'vehicle_only': 'true',
            'building_id': ?buildingId,
          },
  );
  final found = rows(result['items']);
  if (type == 'Xe vãng lai' &&
      !suffix &&
      found.any((row) => row['status'] == 'ENTERED')) {
    s.keys.clearOperation(parkingOperation(query));
  }
  return found
      .where((v) => type != 'Thẻ xe' || v['vehicle_id'] != null)
      .toList();
}

class Lookup extends StatefulWidget {
  const Lookup(this.s, {super.key});
  final OpsSession s;
  @override
  State<Lookup> createState() => _LookupState();
}

class _LookupState extends State<Lookup> {
  final query = TextEditingController();
  String type = lookupPaths.keys.first;
  List<Json>? results;
  List<Json> lots = [];
  List<Json> buildings = [];
  String? buildingId;
  bool writing = false;
  bool suffix = false;
  bool get visitor => type == 'Xe vãng lai';
  String? checkedAt;
  int generation = 0;
  bool loading = false;
  String? error;
  @override
  void initState() {
    super.initState();
    unawaited(loadBuildings());
  }

  Future<void> loadBuildings() async {
    final rev = widget.s.revision;
    try {
      final data = await widget.s.api.getJson(
        '/portal/options',
        queryParameters: {'include_units': 'false'},
      );
      if (!mounted || widget.s.revision != rev) return;
      setState(() => buildings = rows(data['buildings']));
    } catch (_) {}
  }

  @override
  void dispose() {
    query.dispose();
    super.dispose();
  }

  void reset() {
    generation++;
    loading = false;
    results = null;
    lots = [];
    error = null;
  }

  Future<void> writeVisit(Future<Json> Function() send) async {
    if (writing || loading) return;
    final scope = widget.s.revision;
    final current = generation;
    setState(() => writing = true);
    String message;
    try {
      final visit = await send();
      message = '${visit['plate']} · ${statusText(visit['status'])}';
    } catch (e) {
      message =
          '${failure(e)} Kiểm tra lại kết quả tra cứu trước khi tiếp tục.';
    } finally {
      if (mounted) setState(() => writing = false);
    }
    if (!mounted || widget.s.revision != scope || generation != current) return;
    await search();
    if (mounted && widget.s.revision == scope && generation == current + 1) {
      tell(context, message);
    }
  }

  Future<void> enter() async {
    final plate = query.text.trim().toUpperCase();
    if (plate.length < 3 || plate.length > 30) {
      tell(context, 'Biển số cần từ 3 đến 30 ký tự.');
      return;
    }
    final open = lots.where((v) => v['status'] == 'OPEN').toList();
    final details = await showDialog<Json>(
      context: context,
      builder: (_) => ParkingEntry(plate, open),
    );
    if (details == null || !mounted) return;
    await writeVisit(() => enterParking(widget.s, plate, details));
  }

  Future<void> search() async {
    if (query.text.trim().isEmpty || loading || writing) return;
    if (suffix &&
        query.text.replaceAll(RegExp(r'[^a-zA-Z0-9]'), '').length < 4) {
      setState(() => error = 'Nhập ít nhất 4 chữ hoặc số cuối để tra cứu.');
      return;
    }
    FocusScope.of(context).unfocus();
    final current = ++generation;
    setState(() {
      loading = true;
      error = null;
      results = null;
    });
    try {
      final responses = await Future.wait([
        findFieldItems(
          widget.s,
          type,
          query.text,
          suffix: suffix,
          buildingId: buildingId,
        ),
        if (visitor) parkingLots(widget.s),
      ]);
      if (mounted && generation == current) {
        setState(() {
          results = responses.first;
          lots = visitor ? responses.last : [];
          checkedAt = clockText(
            DateTime.now().toUtc().toIso8601String(),
            date: true,
          );
        });
      }
    } catch (e) {
      if (mounted && generation == current) {
        setState(() => error = failure(e));
      }
    } finally {
      if (mounted && generation == current) setState(() => loading = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return scroll([
      Wrap(
        spacing: 8,
        runSpacing: 6,
        children: [
          for (final name in lookupPaths.keys)
            OpsChip(
              label: name,
              selected: type == name,
              onSelected: writing
                  ? null
                  : (_) => setState(() {
                      type = name;
                      suffix = false;
                      reset();
                    }),
            ),
        ],
      ),
      if (buildings.length > 1) ...[
        const SizedBox(height: 10),
        Wrap(
          spacing: 8,
          runSpacing: 6,
          children: [
            OpsChip(
              label: 'Mọi tòa nhà',
              selected: buildingId == null,
              onSelected: writing
                  ? null
                  : (_) => setState(() {
                      buildingId = null;
                      reset();
                    }),
            ),
            for (final b in buildings)
              OpsChip(
                label: textOf(b['name'], textOf(b['code'], 'Tòa nhà')),
                selected: buildingId == b['id'],
                onSelected: writing
                    ? null
                    : (_) => setState(() {
                        buildingId = b['id'] as String?;
                        reset();
                      }),
              ),
          ],
        ),
      ],
      const SizedBox(height: 14),
      Panel(
        padding: const EdgeInsets.all(14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            TextField(
              controller: query,
              readOnly: writing,
              maxLength: type == 'Căn hộ' ? 50 : 100,
              textInputAction: TextInputAction.search,
              onChanged: (_) => setState(reset),
              onSubmitted: (_) => search(),
              decoration: InputDecoration(
                prefixIcon: const Icon(Icons.search_rounded),
                suffixIcon: query.text.isNotEmpty && !writing
                    ? IconButton(
                        tooltip: 'Xóa nội dung tìm kiếm',
                        icon: const Icon(Icons.close_rounded),
                        onPressed: () => setState(() {
                          query.clear();
                          reset();
                        }),
                      )
                    : null,
                labelText: type == 'Căn hộ'
                    ? 'Số căn hộ'
                    : type.startsWith('Thẻ')
                    ? 'Mã thẻ'
                    : 'Biển số xe',
                counterText: '',
              ),
            ),
            if (type != 'Căn hộ') ...[
              const SizedBox(height: 6),
              CheckboxListTile(
                contentPadding: EdgeInsets.zero,
                controlAffinity: ListTileControlAffinity.leading,
                value: suffix,
                title: const Text('Tìm theo ít nhất 4 ký tự cuối'),
                onChanged: writing
                    ? null
                    : (value) => setState(() {
                        suffix = value ?? false;
                        reset();
                      }),
              ),
            ] else
              const SizedBox(height: 12),
            Act(
              'Tra cứu',
              loading || writing || query.text.trim().isEmpty ? null : search,
              icon: Icons.manage_search,
            ),
          ],
        ),
      ),
      if (error != null) empty(error!, icon: Icons.cloud_off_outlined),
      if (results != null) ...[
        section('Kết quả tra cứu', count: results!.length),
        if (suffix && results!.length >= 30)
          Container(
            margin: const EdgeInsets.only(bottom: 10),
            padding: const EdgeInsets.all(10),
            decoration: BoxDecoration(
              color: scheme.surfaceContainerHighest,
              borderRadius: BorderRadius.circular(12),
            ),
            child: const MetaRow(
              Icons.info_outline_rounded,
              'Đang hiển thị 30 kết quả đầu tiên. Nhập thêm ký tự để thu hẹp danh sách.',
              top: 0,
            ),
          ),
        MetaRow(Icons.schedule_rounded, 'Đã tra cứu lúc $checkedAt', top: 0),
        const SizedBox(height: 12),
        if (visitor &&
            !suffix &&
            !results!.any((v) => v['status'] == 'ENTERED')) ...[
          if (lots.any((v) => v['status'] == 'OPEN'))
            Act(
              'Ghi xe vào bãi',
              writing ? null : enter,
              secondary: results!.isNotEmpty,
              icon: Icons.local_parking,
            )
          else
            empty('Chưa có bãi xe đang mở trong phạm vi phụ trách.'),
          const SizedBox(height: 12),
        ],
        if (results!.isEmpty)
          empty(
            visitor
                ? 'Chưa có lượt gửi xe nào cho biển số này.'
                : 'Không tìm thấy kết quả trong phạm vi phụ trách.',
            icon: Icons.search_off,
          ),
        if (visitor && suffix && results!.isNotEmpty)
          const Padding(
            padding: EdgeInsets.only(bottom: 10),
            child: Text(
              'Chọn đúng biển số để kiểm tra lượt gửi và thực hiện thao tác.',
              style: small,
            ),
          ),
        if (visitor && !suffix)
          for (final visit in results!)
            AbsorbPointer(
              absorbing: writing,
              child: VisitPanel(
                visit,
                lots
                    .where((v) => v['id'] == visit['resource_id'])
                    .firstOrNull?['name'],
                (action, reference) => writeVisit(
                  () => updateVisit(
                    widget.s,
                    visit,
                    action,
                    reference: reference,
                  ),
                ),
              ),
            )
        else
          for (final row in results!)
            Builder(
              builder: (_) {
                final urgentStatus = {
                  'LOST',
                  'REVOKED',
                  'LOCKED',
                  'EXPIRED',
                }.contains(row['status']);
                final tappable =
                    (visitor && suffix) ||
                    (type == 'Căn hộ' && row['id'] is String);
                return Panel(
                  accent: urgentStatus
                      ? scheme.error
                      : type == 'Căn hộ' || row['status'] == 'ACTIVE'
                      ? scheme.primary
                      : null,
                  onTap: visitor && suffix
                      ? () {
                          setState(() {
                            suffix = false;
                            query.text = row['plate'];
                            reset();
                          });
                          search();
                        }
                      : type == 'Căn hộ' && row['id'] is String
                      ? () => open(context, UnitDetail(widget.s, row['id']))
                      : null,
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Row(
                        children: [
                          Expanded(
                            child: Text(
                              textOf(
                                row['plate'] ??
                                    row['code'] ??
                                    row['unit_number'],
                              ),
                              style: heading,
                            ),
                          ),
                          if (tappable)
                            Icon(
                              Icons.chevron_right_rounded,
                              color: scheme.onSurfaceVariant,
                            ),
                        ],
                      ),
                      const SizedBox(height: 8),
                      if (type == 'Căn hộ') ...[
                        MetaRow(
                          Icons.apartment_rounded,
                          '${row['building_name']} · Tầng ${row['floor']}',
                          color: scheme.onSurface,
                          style: small.copyWith(fontWeight: FontWeight.w600),
                          top: 0,
                        ),
                        MetaRow(
                          Icons.open_in_new_rounded,
                          'Chạm để xem Hồ sơ Căn hộ 360 độ',
                          color: scheme.primary,
                        ),
                      ] else
                        Label(
                          statusText(row['status']),
                          tone: urgentStatus
                              ? LabelTone.urgent
                              : row['status'] == 'ACTIVE'
                              ? LabelTone.normal
                              : LabelTone.neutral,
                        ),
                      if (row['valid_to'] != null)
                        MetaRow(
                          Icons.event_outlined,
                          'Ngày hết hạn · ${row['valid_to']}',
                        ),
                      if (row['entered_at'] != null)
                        MetaRow(
                          Icons.login_rounded,
                          'Vào lúc ${clockText(row['entered_at'], date: true)}',
                        ),
                      if (type != 'Căn hộ' && !(visitor && suffix)) ...[
                        const SizedBox(height: 4),
                        TextButton.icon(
                          onPressed: () => openIncidentFromContext(
                            context,
                            widget.s,
                            'Liên quan ${type.toLowerCase()} ${textOf(row['plate'] ?? row['code'])}.',
                          ),
                          icon: const Icon(Icons.report_outlined),
                          label: const Text('Báo sự cố liên quan'),
                        ),
                      ],
                    ],
                  ),
                );
              },
            ),
      ],
    ]);
  }
}

class UnitDetail extends StatelessWidget {
  const UnitDetail(this.s, this.unitId, {super.key});
  final OpsSession s;
  final String unitId;

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Hồ sơ Căn hộ 360 độ')),
    body: LoadPane<Json>(
      load: () => s.api.getJson('/units/$unitId/360'),
      builder: (row, _) {
        final ops = row['operations_summary'] as Json?;
        return scroll([
          District(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  textOf(row['building_name'], 'Tòa nhà'),
                  style: const TextStyle(
                    color: leaf,
                    fontWeight: FontWeight.bold,
                  ),
                ),
                const SizedBox(height: 8),
                Text(
                  'Căn ${textOf(row['unit_number'])}',
                  style: heading.copyWith(color: Colors.white, fontSize: 28),
                ),
                Text(
                  'Tầng ${row['floor']}'
                  '${row['area_m2'] != null ? ' · ${row['area_m2']} m²' : ''}',
                  style: const TextStyle(color: Colors.white),
                ),
              ],
            ),
          ),
          const SizedBox(height: 14),
          if (row['status'] != null)
            Panel(
              accent: Theme.of(context).colorScheme.primary,
              child: Text(
                'Trạng thái căn hộ · ${statusText(row['status'])}',
                style: title,
              ),
            ),
          if (ops != null)
            Panel(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Text('Tổng hợp vận hành', style: title),
                  const SizedBox(height: 6),
                  MetaRow(
                    Icons.directions_car_outlined,
                    'Xe đang hoạt động · ${ops['active_vehicles_count'] ?? 0}',
                  ),
                  MetaRow(
                    Icons.badge_outlined,
                    'Thẻ đang hoạt động · ${ops['active_credentials_count'] ?? 0}',
                  ),
                  MetaRow(
                    Icons.speed_outlined,
                    'Công tơ · ${ops['active_meters_count'] ?? 0}',
                  ),
                  MetaRow(
                    Icons.support_agent_outlined,
                    'Yêu cầu đang mở · ${ops['open_service_requests_count'] ?? 0}',
                  ),
                ],
              ),
            ),
          if (row['residents_visible'] == false)
            Container(
              margin: const EdgeInsets.only(bottom: 12),
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(
                color: Theme.of(context).colorScheme.surfaceContainerHighest,
                borderRadius: BorderRadius.circular(12),
              ),
              child: const MetaRow(
                Icons.privacy_tip_outlined,
                'Thông tin cá nhân cư dân được ẩn theo phân quyền bảo vệ.',
                top: 0,
              ),
            ),
          Act(
            'Lập biên bản vi phạm',
            () => open(
              context,
              NewReport(s, initialUnitCode: textOf(row['unit_number'])),
            ),
            icon: Icons.post_add_rounded,
          ),
          const SizedBox(height: 10),
          Act(
            'Báo sự cố liên quan',
            () => openIncidentFromContext(
              context,
              s,
              'Liên quan ${textOf(row['building_name'])} · Căn ${textOf(row['unit_number'])}.',
            ),
            secondary: true,
            icon: Icons.report_outlined,
          ),
        ]);
      },
    ),
  );
}
