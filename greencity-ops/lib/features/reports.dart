import 'dart:async';
import 'dart:convert';

import 'package:greencity_core/network/api_error.dart';
import 'package:material_ui/material_ui.dart';

import '../app/session.dart';
import '../app/ui.dart';
import 'evidence.dart';

const records = '/portal/operations/records';
List<Json> ownShifts(OpsSession s, Json data) => rows(data['shifts'])
    .where(
      (v) =>
          v['assigned_to_id'] == s.user!.accountId &&
          v['status'] == 'IN_PROGRESS',
    )
    .toList();

List<Json> guardIncidents(OpsSession s, Json dash) {
  final windows = rows(dash['shifts'])
      .where((shift) => shift['assigned_to_id'] == s.user!.accountId)
      .expand((shift) => rows(shift['patrol_windows']))
      .map((w) => w['id'])
      .whereType<String>()
      .toSet();
  return rows(dash['incidents'])
      .where(
        (i) =>
            i['reported_by_id'] == s.user!.accountId ||
            windows.contains(i['patrol_window_id']),
      )
      .toList();
}

class Incidents extends StatelessWidget {
  const Incidents(this.s, {super.key});
  final OpsSession s;
  Future<Json> load() async {
    final (dash, violations) = await (
      s.api.getJson('/security/dashboard'),
      s.api.getJson(records, queryParameters: {'kind': 'VIOLATION'}),
    ).wait;
    final windows = ownShifts(
      s,
      dash,
    ).expand((v) => rows(v['patrol_windows'])).toList();
    return {
      'incidents': guardIncidents(s, dash),
      'violations': rows(violations['items'])
          .where((i) => i['account_id'] == s.user!.accountId)
          .toList(),
      'windows': windows,
    };
  }

  @override
  Widget build(BuildContext context) => LoadPane<Json>(
    load: load,
    updates: s.hub?.events,
    builder: (data, reload) {
      final windows = rows(data['windows']);
      final incidents = rows(data['incidents']),
          violations = rows(data['violations']);
      Future<void> create(bool violation) async {
        Json? window;
        if (!violation) {
          window = await showModalBottomSheet<Json>(
            context: context,
            builder: (c) => SafeArea(
              child: scroll([
                section('Chọn điểm xảy ra sự cố'),
                for (final w in windows)
                  ListTile(
                    title: Text(w['patrol_point_name']),
                    subtitle: Text(clockText(w['window_start_at'], date: true)),
                    onTap: () => Navigator.pop(c, w),
                  ),
              ]),
            ),
          );
          if (window == null || !context.mounted) return;
        }
        await open(context, NewReport(s, window: window));
        if (context.mounted) await reload();
      }

      final scheme = Theme.of(context).colorScheme;
      return scroll([
        Act(
          'Báo sự cố',
          windows.isEmpty ? null : () => create(false),
          icon: Icons.report_outlined,
        ),
        if (windows.isEmpty)
          Container(
            margin: const EdgeInsets.only(top: 10),
            padding: const EdgeInsets.all(12),
            decoration: BoxDecoration(
              color: scheme.surfaceContainerHighest,
              borderRadius: BorderRadius.circular(12),
            ),
            child: const MetaRow(
              Icons.info_outline_rounded,
              'Cần có điểm tuần tra trong ca đang trực để báo sự cố.',
              top: 0,
            ),
          ),
        const SizedBox(height: 10),
        Act(
          'Lập biên bản vi phạm',
          () => create(true),
          secondary: true,
          icon: Icons.post_add_rounded,
        ),
        for (final (label, items, kind) in [
          ('Sự cố', incidents, 'incident'),
          ('Biên bản của tôi', violations, 'violation'),
        ]) ...[
          section(label, count: items.length),
          if (items.isEmpty)
            empty(
              kind == 'incident'
                  ? 'Chưa ghi nhận sự cố.'
                  : 'Bạn chưa lập biên bản nào.',
            ),
          for (final item in items)
            Panel(
              accent:
                  {'CRITICAL', 'HIGH'}.contains(item['severity']) ||
                      item['status'] == 'REJECTED'
                  ? scheme.error
                  : {'RESOLVED', 'CLOSED', 'DECIDED', 'APPROVED'}
                        .contains(item['status'])
                  ? scheme.primary
                  : amber,
              onTap: () async {
                await open(context, ReportDetail(s, kind, item['id']));
                if (context.mounted) await reload();
              },
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Wrap(
                    spacing: 6,
                    runSpacing: 6,
                    children: [
                      Label(
                        statusText(item['status']),
                        tone: item['status'] == 'REJECTED'
                            ? LabelTone.urgent
                            : {'RESOLVED', 'CLOSED', 'DECIDED', 'APPROVED'}
                                  .contains(item['status'])
                            ? LabelTone.normal
                            : {'IN_PROGRESS', 'TRIAGED', 'SUBMITTED'}
                                  .contains(item['status'])
                            ? LabelTone.info
                            : LabelTone.warning,
                      ),
                      if (item['severity'] != null)
                        Label(
                          statusText(item['severity']),
                          tone: {'CRITICAL', 'HIGH'}.contains(item['severity'])
                              ? LabelTone.urgent
                              : LabelTone.neutral,
                        ),
                    ],
                  ),
                  const SizedBox(height: 10),
                  Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Expanded(child: Text(item['title'], style: title)),
                      const SizedBox(width: 8),
                      Icon(
                        Icons.chevron_right_rounded,
                        color: scheme.onSurfaceVariant,
                      ),
                    ],
                  ),
                  MetaRow(
                    Icons.schedule_rounded,
                    clockText(
                      item['occurred_at'] ?? item['created_at'],
                      date: true,
                    ),
                    top: 6,
                  ),
                ],
              ),
            ),
        ],
      ]);
    },
  );
}

Future<void> openIncidentFromContext(
  BuildContext context,
  OpsSession s,
  String contextNote,
) async {
  try {
    final dash = await s.api.getJson('/security/dashboard');
    if (!context.mounted) return;
    final windows = ownShifts(
      s,
      dash,
    ).expand((v) => rows(v['patrol_windows'])).toList();
    if (windows.isEmpty) {
      tell(context, 'Cần có điểm tuần tra trong ca đang trực để báo sự cố.');
      return;
    }
    final picked = windows.length == 1
        ? windows.single
        : await showModalBottomSheet<Json>(
            context: context,
            builder: (c) => SafeArea(
              child: scroll([
                section('Chọn điểm xảy ra sự cố'),
                for (final w in windows)
                  ListTile(
                    title: Text(w['patrol_point_name']),
                    subtitle: Text(clockText(w['window_start_at'], date: true)),
                    onTap: () => Navigator.pop(c, w),
                  ),
              ]),
            ),
          );
    if (picked == null || !context.mounted) return;
    await open(
      context,
      NewReport(s, window: picked, initialDescription: contextNote),
    );
  } catch (e) {
    if (context.mounted) tell(context, failure(e));
  }
}

class NewReport extends StatefulWidget {
  const NewReport(
    this.s, {
    super.key,
    this.window,
    this.initialUnitCode,
    this.initialDescription,
  });
  final OpsSession s;
  final Json? window;
  final String? initialUnitCode;
  final String? initialDescription;
  @override
  State<NewReport> createState() => _NewReportState();
}

class _NewReportState extends State<NewReport> with WidgetsBindingObserver {
  final name = TextEditingController(),
      description = TextEditingController(),
      unitCode = TextEditingController(),
      reference = TextEditingController();
  OpsSession get s => widget.s;
  bool get violation => widget.window == null;
  late final revision = s.revision;
  late final queue = FieldQueue(s);
  String get slot => widget.window?['id'] ?? 'violation';
  late String key = s.newKey();
  String severity = 'MEDIUM', category = 'SECURITY';
  String? ruleId, unitId, buildingId;
  String occurred = DateTime.now().toUtc().toIso8601String();
  bool ready = false, sending = false;
  String? error, previous;
  List<Json> matches = [], rules = [];
  int attempt = 0;
  int editNumber = 0;
  bool dirty = false, savedLocally = false, leaving = false;
  Timer? debounce;
  String? saveError;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    initialize();
  }

  Future<void> initialize() async {
    try {
      final saved = await queue.readDraft(slot);
      s.check(revision);
      if (saved != null && mounted) {
        savedLocally = true;
        key = saved['key'];
        previous = saved['payload'];
        name.text = saved['title'];
        description.text = saved['description'];
        occurred = saved['occurred'];
        severity = saved['severity'];
        category = saved['category'];
        unitCode.text = saved['code'];
        reference.text = saved['reference'];
        ruleId = saved['rule'];
        unitId = saved['unit'];
        buildingId = saved['building'];
      } else if (mounted) {
        if (textOf(widget.initialUnitCode).isNotEmpty) {
          unitCode.text = textOf(widget.initialUnitCode);
        }
        if (textOf(widget.initialDescription).isNotEmpty) {
          description.text = textOf(widget.initialDescription);
        }
      }
      if (mounted) setState(() => ready = true);
      if (mounted && violation && unitCode.text.isNotEmpty) {
        try {
          await search();
        } catch (_) {
          if (mounted && matches.isEmpty) {
            setState(() {
              error = 'Đã mở bản nháp. Khi có kết nối, hãy tìm lại căn hộ để kiểm tra nội quy trước khi gửi.';
            });
          }
        }
      }
    } catch (e) {
      if (mounted) setState(() => error = failure(e));
    }
  }

  Future<void> search() async {
    final value = unitCode.text.trim();
    if (value.isEmpty) return;
    final number = ++attempt;
    final (found, available) = await (
      s.api.getJson(
        '/units/search',
        queryParameters: {'code': value, 'page_size': '50'},
      ),
      s.api.getJson(records, queryParameters: {'kind': 'RULE'}),
    ).wait;
    if (!mounted || number != attempt) return;
    setState(() {
      matches = rows(found['items']);
      rules = rows(available['items']);
      if (!matches.any((e) => e['id'] == unitId)) {
        unitId = matches.length == 1 ? matches.first['id'] : null;
      }
      buildingId = matches
          .where((e) => e['id'] == unitId)
          .firstOrNull?['building_id'];
      if (!rules.any(
        (e) => e['id'] == ruleId && e['building_id'] == buildingId,
      )) {
        ruleId = null;
      }
      error = matches.isEmpty
          ? 'Không tìm thấy căn hộ trong phạm vi của bạn.'
          : null;
    });
  }

  void edit([VoidCallback? change]) {
    setState(() {
      change?.call();
      dirty = true;
      editNumber++;
    });
    debounce?.cancel();
    debounce = Timer(const Duration(milliseconds: 800), () => saveLocal());
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.paused && dirty && !sending) {
      unawaited(saveLocal());
    }
  }

  Future<bool> saveLocal() async {
    try {
      await save();
      return true;
    } catch (_) {
      if (mounted) {
        setState(
          () => saveError = 'Chưa lưu được bản nháp. Hãy kiểm tra dung lượng và vùng lưu trữ riêng của thiết bị.',
        );
      }
      return false;
    }
  }

  Future<void> leave() async {
    if (leaving || sending || !mounted) return;
    leaving = true;
    final result = await saveLocal();
    if (!mounted) return;
    if (result && !dirty) {
      Navigator.pop(context);
    } else if (!result &&
        await confirm(
          context,
          'Chưa lưu được bản nháp',
          'Bỏ thay đổi',
          notice: 'Quay lại để tiếp tục soạn hoặc chọn Bỏ thay đổi để rời biểu mẫu. Phần chưa lưu sẽ mất.',
        ) &&
        mounted) {
      Navigator.pop(context);
    }
    leaving = false;
  }

  Future<void> save() async {
    debounce?.cancel();
    final current = editNumber;
    s.check(revision);
    await queue.saveDraft(slot, {
      'key': key,
      'payload': previous,
      'title': name.text,
      'description': description.text,
      'occurred': occurred,
      'code': unitCode.text,
      'unit': unitId,
      'building': buildingId,
      'rule': ruleId,
      'severity': severity,
      'category': category,
      'reference': reference.text,
      'point': widget.window?['patrol_point_name'],
    });
    if (mounted && current == editNumber) {
      setState(() {
        dirty = false;
        savedLocally = true;
        saveError = null;
      });
    }
  }

  Future<void> submit() async {
    if (sending) return;
    if (name.text.trim().length < 3 || description.text.trim().length < 3) {
      tell(context, 'Nhập tiêu đề và mô tả, mỗi phần ít nhất 3 ký tự.');
      return;
    }
    if (violation &&
        (ruleId == null ||
            unitId == null ||
            buildingId == null ||
            !matches.any(
              (v) => v['id'] == unitId && v['building_id'] == buildingId,
            ) ||
            !rules.any(
              (v) => v['id'] == ruleId && v['building_id'] == buildingId,
            ))) {
      tell(context, 'Chọn căn hộ và nội quy áp dụng.');
      return;
    }
    if (violation &&
        reference.text.trim().isNotEmpty &&
        reference.text.trim().length < 3) {
      tell(context, 'Mã bằng chứng cần ít nhất 3 ký tự.');
      return;
    }
    final body = <String, dynamic>{
      'title': name.text.trim(),
      if (violation) ...{
        'kind': 'VIOLATION',
        'building_id': buildingId,
        'unit_id': unitId,
        'data': {
          'description': description.text.trim(),
          'rule_id': ruleId,
          'occurred_on': dayOf(localTime(occurred)!),
          if (reference.text.trim().isNotEmpty)
            'evidence_reference': reference.text.trim(),
        },
      } else ...{
        'description': description.text.trim(),
        'incident_type': category,
        'severity': severity,
        'occurred_at': occurred,
        'patrol_window_id': widget.window!['id'],
      },
    };
    final payload = jsonEncode(body);
    if (previous != null && payload != previous) {
      if (!await confirm(
            context,
            'Đã kiểm tra báo cáo gửi trước đó?',
            'Gửi nội dung mới',
            notice: 'Nội dung đã thay đổi. Chỉ gửi khi đã kiểm tra và xác nhận máy chủ chưa có hồ sơ cho sự việc này.',
          ) ||
          !mounted) {
        return;
      }
      key = s.newKey();
    }
    previous = payload;
    setState(() {
      sending = true;
      error = null;
    });
    try {
      if (!await saveLocal()) return;
      s.check(revision);
      final row = await s.command(
        violation ? records : '/security/incidents',
        body,
        key: key,
      );
      s.check(revision);
      if (textOf(row['id']).isEmpty) {
        throw StateError('Không nhận được mã hồ sơ.');
      }
      await queue.deleteDraft(slot, key);
      if (!mounted) return;
      Navigator.pushReplacement(
        context,
        MaterialPageRoute(
          builder: (_) =>
              ReportDetail(s, violation ? 'violation' : 'incident', row['id']),
        ),
      );
    } catch (e) {
      if (mounted) setState(() => error = failure(e));
    } finally {
      if (mounted) setState(() => sending = false);
    }
  }

  @override
  void dispose() {
    debounce?.cancel();
    WidgetsBinding.instance.removeObserver(this);
    name.dispose();
    description.dispose();
    reference.dispose();
    unitCode.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final scopedRules = rules.where((e) => e['building_id'] == buildingId);
    return PopScope(
      canPop: !dirty && !sending,
      onPopInvokedWithResult: (didPop, result) {
        if (!didPop && !sending && dirty) unawaited(leave());
      },
      child: Scaffold(
        appBar: AppBar(
          title: Text(violation ? 'Biên bản vi phạm' : 'Báo sự cố'),
        ),
        body: SafeArea(
          child: AbsorbPointer(
            absorbing: sending,
            child: scroll([
              if (!ready && error == null) const LinearProgressIndicator(),
              if (error != null)
                Container(
                  margin: const EdgeInsets.only(bottom: 10),
                  padding: const EdgeInsets.all(12),
                  decoration: BoxDecoration(
                    color: Theme.of(context).colorScheme.errorContainer,
                    borderRadius: BorderRadius.circular(12),
                  ),
                  child: MetaRow(
                    Icons.error_outline_rounded,
                    error!,
                    color: Theme.of(context).colorScheme.onErrorContainer,
                    style: small.copyWith(fontWeight: FontWeight.w600),
                    top: 0,
                  ),
                ),
              if (saveError != null)
                Container(
                  margin: const EdgeInsets.only(bottom: 10),
                  padding: const EdgeInsets.all(12),
                  decoration: BoxDecoration(
                    color: Theme.of(context).colorScheme.errorContainer,
                    borderRadius: BorderRadius.circular(12),
                  ),
                  child: MetaRow(
                    Icons.save_outlined,
                    saveError!,
                    color: Theme.of(context).colorScheme.onErrorContainer,
                    style: small.copyWith(fontWeight: FontWeight.w600),
                    top: 0,
                  ),
                ),
              if (ready) ...[
                if (savedLocally && !dirty && !sending) ...[
                  const Align(
                    alignment: Alignment.centerLeft,
                    child: Label(
                      'Đã lưu nháp trên thiết bị',
                      tone: LabelTone.normal,
                      icon: Icons.cloud_done_outlined,
                    ),
                  ),
                  const SizedBox(height: 8),
                ],
                MetaRow(
                  Icons.schedule_rounded,
                  'Ghi nhận lúc ${clockText(occurred, date: true)}',
                  top: 0,
                ),
                const SizedBox(height: 14),
                if (violation) ...[
                  TextField(
                    controller: unitCode,
                    decoration: const InputDecoration(labelText: 'Số căn hộ'),
                    onChanged: (_) => edit(() {
                      attempt++;
                      matches = [];
                      rules = [];
                      unitId = null;
                      buildingId = null;
                      ruleId = null;
                    }),
                  ),
                  const SizedBox(height: 8),
                  Act('Tìm căn hộ', search, secondary: true),
                  for (final item in matches)
                    ListTile(
                      leading: Icon(
                        item['id'] == unitId
                            ? Icons.check_circle
                            : Icons.circle_outlined,
                        color: Theme.of(context).colorScheme.primary,
                      ),
                      title: Text(
                        '${item['building_name']} · ${item['unit_number']}',
                      ),
                      onTap: () => edit(() {
                        unitId = item['id'];
                        buildingId = item['building_id'];
                        ruleId = null;
                      }),
                    ),
                  if (matches.isNotEmpty &&
                      unitId != null &&
                      scopedRules.isEmpty)
                    const Text('Chưa có nội quy còn hiệu lực tại tòa nhà này.'),
                  if (scopedRules.isNotEmpty)
                    DropdownButtonFormField<String>(
                      key: ValueKey(buildingId),
                      isExpanded: true,
                      initialValue: ruleId,
                      decoration: const InputDecoration(
                        labelText: 'Nội quy áp dụng',
                      ),
                      items: [
                        for (final r in scopedRules)
                          DropdownMenuItem<String>(
                            value: r['id'],
                            child: Text(
                              r['title'],
                              overflow: TextOverflow.ellipsis,
                            ),
                          ),
                      ],
                      onChanged: (v) => edit(() => ruleId = v),
                    ),
                  const SizedBox(height: 14),
                  TextField(
                    controller: reference,
                    onChanged: (_) => edit(),
                    maxLength: 300,
                    decoration: const InputDecoration(
                      labelText: 'Mã bằng chứng (nếu có)',
                    ),
                  ),
                ] else ...[
                  Text(
                    textOf(
                      widget.window?['patrol_point_name'],
                      'Điểm tuần tra',
                    ),
                    style: heading,
                  ),
                  const SizedBox(height: 14),
                  DropdownButtonFormField<String>(
                    initialValue: category,
                    decoration: const InputDecoration(labelText: 'Loại sự cố'),
                    items: const [
                      DropdownMenuItem(
                        value: 'SECURITY',
                        child: Text('An ninh'),
                      ),
                      DropdownMenuItem(value: 'FIRE', child: Text('Cháy')),
                    ],
                    onChanged: (v) => edit(() => category = v!),
                  ),
                  const SizedBox(height: 12),
                  DropdownButtonFormField<String>(
                    initialValue: severity,
                    decoration: const InputDecoration(labelText: 'Mức độ'),
                    items: [
                      for (final v in ['LOW', 'MEDIUM', 'HIGH', 'CRITICAL'])
                        DropdownMenuItem(value: v, child: Text(statusText(v))),
                    ],
                    onChanged: (v) => edit(() => severity = v!),
                  ),
                  if (severity == 'CRITICAL' || category == 'FIRE')
                    Container(
                      margin: const EdgeInsets.only(top: 12),
                      padding: const EdgeInsets.all(12),
                      decoration: BoxDecoration(
                        color: Theme.of(context).colorScheme.errorContainer,
                        borderRadius: BorderRadius.circular(12),
                      ),
                      child: MetaRow(
                        Icons.warning_amber_rounded,
                        'Liên hệ ngay với bộ phận trực ban theo quy trình khẩn cấp. Bản nháp trên máy chưa được gửi.',
                        color: Theme.of(context).colorScheme.onErrorContainer,
                        style: small.copyWith(fontWeight: FontWeight.w600),
                        top: 0,
                      ),
                    ),
                ],
                const SizedBox(height: 14),
                TextField(
                  controller: name,
                  onChanged: (_) => edit(),
                  maxLength: 200,
                  decoration: const InputDecoration(labelText: 'Tiêu đề'),
                ),
                TextField(
                  controller: description,
                  onChanged: (_) => edit(),
                  minLines: 3,
                  maxLines: 7,
                  maxLength: 4000,
                  decoration: const InputDecoration(
                    labelText: 'Mô tả tại hiện trường',
                    alignLabelWithHint: true,
                  ),
                ),
                const Text(
                  'Có thể bổ sung ảnh sau khi máy chủ xác nhận.',
                  style: small,
                ),
                const SizedBox(height: 14),
                Act(
                  violation ? 'Tạo bản nháp trên máy chủ' : 'Gửi báo cáo sự cố',
                  submit,
                ),
                const SizedBox(height: 10),
                Act('Lưu nháp trên thiết bị', () async {
                  if (await saveLocal() && context.mounted) {
                    tell(
                      context,
                      'Đã lưu trên thiết bị. Mở Đồng bộ và bản nháp để tiếp tục.',
                    );
                  }
                }, secondary: true),
              ],
            ]),
          ),
        ),
      ),
    );
  }
}

const _incidentSteps = {
  'NEW': ('TRIAGED', 'Xác nhận phân loại'),
  'TRIAGED': ('IN_PROGRESS', 'Bắt đầu xử lý'),
  'IN_PROGRESS': ('RESOLVED', 'Ghi nhận kết quả'),
};

class ReportDetail extends StatelessWidget {
  const ReportDetail(this.s, this.kind, this.id, {super.key});
  final OpsSession s;
  final String kind, id;
  bool get violation => kind == 'violation';
  Future<Json> load() async {
    if (violation) {
      final (response, photos) = await (
        s.api.getJson(
          records,
          queryParameters: {'kind': 'VIOLATION', 'identifier': id},
        ),
        s.api.getJson('$records/$id/evidence'),
      ).wait;
      final record = rows(response['items'])
          .where((r) => r['id'] == id && r['account_id'] == s.user!.accountId)
          .firstOrNull;
      if (record == null) {
        throw const ApiError(
          message: 'Biên bản không còn trong phạm vi phụ trách. Hãy quay lại danh sách.',
        );
      }
      return {...record, 'photos': rows(photos['items'])};
    }
    final dashboard = await s.api.getJson('/security/dashboard');
    final row = guardIncidents(
      s,
      dashboard,
    ).where((v) => v['id'] == id).firstOrNull;
    if (row == null) {
      throw const ApiError(
        message:
            'Sự cố không còn trong phạm vi phụ trách. Hãy quay lại danh sách.',
      );
    }
    return {
      ...row,
      'photos': rows(row['evidence'])
          .where((e) => e['attachment_id'] != null)
          .toList(),
    };
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(
      title: Text(violation ? 'Chi tiết biên bản' : 'Chi tiết sự cố'),
    ),
    body: LoadPane<Json>(
      load: load,
      builder: (row, reload) {
        final editable = violation
            ? {'DRAFT', 'REJECTED'}.contains(row['status'])
            : row['status'] != 'CLOSED';
        final photos = rows(row['photos']);
        final next = _incidentSteps[row['status']];
        final evidence =
            photos.isNotEmpty ||
            textOf(row['data']?['evidence_reference']).isNotEmpty;
        final scheme = Theme.of(context).colorScheme;
        final accent =
            {'CRITICAL', 'HIGH'}.contains(row['severity']) ||
                row['status'] == 'REJECTED'
            ? scheme.error
            : {'RESOLVED', 'CLOSED', 'DECIDED', 'APPROVED'}
                  .contains(row['status'])
            ? scheme.primary
            : amber;
        return scroll([
          Panel(
            accent: accent,
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Wrap(
                  spacing: 6,
                  runSpacing: 6,
                  children: [
                    Label(
                      statusText(row['status']),
                      tone: row['status'] == 'REJECTED'
                          ? LabelTone.urgent
                          : {'RESOLVED', 'CLOSED', 'DECIDED', 'APPROVED'}
                                .contains(row['status'])
                          ? LabelTone.normal
                          : {'IN_PROGRESS', 'TRIAGED', 'SUBMITTED'}
                                .contains(row['status'])
                          ? LabelTone.info
                          : LabelTone.warning,
                    ),
                    if (row['severity'] != null)
                      Label(
                        statusText(row['severity']),
                        tone: {'CRITICAL', 'HIGH'}.contains(row['severity'])
                            ? LabelTone.urgent
                            : LabelTone.neutral,
                      ),
                  ],
                ),
                const SizedBox(height: 10),
                Text(row['title'], style: heading),
                const Padding(
                  padding: EdgeInsets.symmetric(vertical: 12),
                  child: Divider(height: 1),
                ),
                Text(
                  textOf(
                    violation ? row['data']['description'] : row['description'],
                  ),
                  style: const TextStyle(fontSize: 15, height: 1.5),
                ),
              ],
            ),
          ),
          if (!violation) ...[
            for (final escalation in rows(row['escalations']))
              if (escalation['target_role'] == 'security')
                if (escalation['acknowledgement'] != null)
                  Panel(
                    accent: scheme.primary,
                    child: MetaRow(
                      Icons.verified_outlined,
                      'Bảo vệ đã xác nhận tiếp nhận.',
                      color: scheme.primary,
                      style: small.copyWith(fontWeight: FontWeight.w600),
                      top: 0,
                    ),
                  )
                else if (editable) ...[
                  Act(
                    'Tiếp nhận chuyển cấp',
                    () async {
                      if (!await confirm(
                            context,
                            'Xác nhận đã tiếp nhận sự cố này?',
                            'Tiếp nhận',
                          ) ||
                          !context.mounted) {
                        return;
                      }
                      await s.command(
                        '/security/incidents/$id/escalations/${escalation['id']}/acknowledgements',
                        {'note': 'Bảo vệ đã tiếp nhận sự cố.'},
                        keyed: true,
                      );
                      if (context.mounted) await reload();
                    },
                    secondary: true,
                    icon: Icons.notifications_active_outlined,
                  ),
                  const SizedBox(height: 10),
                ],
            if (row['conclusion'] != null)
              Panel(
                accent: scheme.primary,
                child: MetaRow(
                  Icons.task_alt_rounded,
                  'Kết quả · ${row['conclusion']}',
                  color: scheme.onSurface,
                  style: small.copyWith(fontWeight: FontWeight.w600),
                  top: 0,
                ),
              ),
            if (next != null) ...[
              Act(next.$2, () async {
                String? conclusion;
                if (next.$1 == 'RESOLVED') {
                  conclusion = await askText(
                    context,
                    'Kết quả xử lý sự cố',
                    'Gửi kết quả',
                    max: 10000,
                  );
                  if (conclusion == null) return;
                } else if (!await confirm(
                  context,
                  '${next.$2} sự cố này?',
                  'Xác nhận',
                )) {
                  return;
                }
                if (!context.mounted) return;
                await s.command('/security/incidents/$id/transition', {
                  'expected_version': row['version'],
                  'status': next.$1,
                  'conclusion': ?conclusion,
                });
                if (context.mounted) await reload();
              }, icon: Icons.check_circle_outline),
              const SizedBox(height: 8),
            ],
            if (row['status'] == 'RESOLVED')
              Container(
                margin: const EdgeInsets.only(top: 6),
                padding: const EdgeInsets.all(12),
                decoration: BoxDecoration(
                  color: scheme.surfaceContainerHighest,
                  borderRadius: BorderRadius.circular(12),
                ),
                child: const MetaRow(
                  Icons.hourglass_top_rounded,
                  'Chờ người quản lý kiểm tra và đóng sự cố.',
                  top: 0,
                ),
              ),
          ],
          section('Ảnh hiện trường', count: photos.length),
          for (final photo in photos)
            Padding(
              padding: const EdgeInsets.only(bottom: 8),
              child: Act(
                'Xem ảnh · ${clockText(photo['created_at'], date: true)}',
                () => showPhoto(
                  context,
                  s,
                  violation
                      ? '$records/$id/evidence/${photo['id']}/content'
                      : '/security/incidents/$id/evidence/${photo['id']}/content',
                ),
                secondary: true,
                icon: Icons.image_outlined,
              ),
            ),
          if (photos.isEmpty)
            const Padding(
              padding: EdgeInsets.only(bottom: 8),
              child: Text('Chưa có ảnh được xác nhận.', style: small),
            ),
          if (editable)
            Act(
              'Chụp ảnh hiện trường',
              () async {
                await snap(context, s, kind, id, row['title']);
                if (context.mounted) await reload();
              },
              icon: Icons.photo_camera_outlined,
              secondary: true,
            ),
          if (violation && editable) ...[
            const SizedBox(height: 16),
            if (!evidence)
              Container(
                margin: const EdgeInsets.only(bottom: 10),
                padding: const EdgeInsets.all(12),
                decoration: BoxDecoration(
                  color: scheme.surfaceContainerHighest,
                  borderRadius: BorderRadius.circular(12),
                ),
                child: const MetaRow(
                  Icons.info_outline_rounded,
                  'Cần ảnh đã gửi hoặc mã bằng chứng trước khi gửi xác minh.',
                  top: 0,
                ),
              ),
            Act(
              'Gửi xác minh',
              !evidence
                  ? null
                  : () async {
                      if ((await FieldQueue(s).pending()).any(
                        (p) => p['kind'] == kind && p['id'] == id,
                      )) {
                        if (context.mounted) {
                          tell(
                            context,
                            'Hãy xử lý ảnh chờ gửi của biên bản này trước.',
                          );
                        }
                        return;
                      }
                      if (!context.mounted ||
                          !await confirm(
                            context,
                            'Gửi biên bản để xác minh?',
                            'Gửi xác minh',
                          )) {
                        return;
                      }
                      await s.command('$records/$id/actions', {
                        'expected_version': row['version'],
                        'reason': 'Gửi biên bản hiện trường để xác minh.',
                        'action': 'SUBMIT',
                      }, keyed: true);
                      if (context.mounted) await reload();
                    },
              icon: Icons.send_outlined,
            ),
            const SizedBox(height: 8),
            Act(
              'Sửa mô tả',
              () async {
                final result = await askText(
                  context,
                  'Mô tả hiện trường',
                  'Lưu thay đổi',
                  initial: row['data']['description'],
                  max: 4000,
                );
                if (result == null) return;
                final data = row['data'] as Json;
                await s.command('$records/$id/actions', {
                  'expected_version': row['version'],
                  'reason': 'Cập nhật mô tả hiện trường.',
                  'action': 'EDIT',
                  'data': {
                    for (final field in [
                      'rule_id',
                      'occurred_on',
                      'evidence_reference',
                    ])
                      field: data[field],
                    'description': result,
                  },
                }, keyed: true);
                if (context.mounted) await reload();
              },
              secondary: true,
              icon: Icons.edit_outlined,
            ),
            const SizedBox(height: 6),
            TextButton(
              onPressed: () async {
                final reason = await askText(
                  context,
                  'Lý do hủy biên bản',
                  'Hủy biên bản',
                );
                if (reason == null) return;
                try {
                  await s.command('$records/$id/actions', {
                    'expected_version': row['version'],
                    'reason': reason,
                    'action': 'CANCEL',
                  }, keyed: true);
                  if (context.mounted) await reload();
                } catch (e) {
                  if (context.mounted) tell(context, failure(e));
                }
              },
              child: const Text('Hủy biên bản'),
            ),
          ],
        ]);
      },
    ),
  );
}
