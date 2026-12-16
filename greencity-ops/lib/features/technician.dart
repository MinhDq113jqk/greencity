import 'package:greencity_core/network/api_error.dart';
import 'package:material_ui/material_ui.dart';

import '../app/session.dart';
import '../app/ui.dart';
import 'assistant.dart';
import 'evidence.dart';
import 'parking.dart' show feeText;

bool overdue(Json row) =>
    localTime(row['due_at'])?.isBefore(localDay()) == true &&
    row['status'] != 'WAITING_ACCEPTANCE';
List<Json> workItems(Json schedule, List<Json> offers) {
  final items = {
    for (final item in rows(schedule['unscheduled']))
      if (item['kind'] == 'WORK_ORDER') item['id']: {...item},
  };
  for (final offer in offers) {
    final id = offer['data']['target_id'];
    items[id] = {
      'title': offer['title'],
      ...?items[id],
      'id': id,
      'status': 'WAITING_ACK',
      'offer_id': offer['id'],
    };
  }
  int priority(Json row) => overdue(row)
      ? 0
      : row['status'] == 'WAITING_ACK'
      ? 1
      : row['status'] == 'IN_PROGRESS'
      ? 2
      : 3;
  return items.values.toList()..sort((a, b) {
    final order = priority(a).compareTo(priority(b));
    return order == 0
        ? textOf(a['due_at'], 'z').compareTo(textOf(b['due_at'], 'z'))
        : order;
  });
}

LabelTone _workStatusTone(dynamic status) => switch (status) {
  'WAITING_ACK' || 'WAITING_ACCEPTANCE' => LabelTone.warning,
  'IN_PROGRESS' => LabelTone.info,
  'ACCEPTED' || 'COMPLETED' || 'CLOSED' => LabelTone.normal,
  _ => LabelTone.neutral,
};

Color _workAccent(Json row, ColorScheme scheme) {
  if (overdue(row) || row['needs_rework'] == true) return scheme.error;
  if (row['status'] == 'WAITING_ACK' ||
      {'CRITICAL', 'HIGH'}.contains(row['priority'])) {
    return amber;
  }
  if (row['status'] == 'IN_PROGRESS') return scheme.primary;
  return scheme.outlineVariant;
}

class WorkBoard extends StatefulWidget {
  const WorkBoard(this.s, {super.key});
  final OpsSession s;
  @override
  State<WorkBoard> createState() => _WorkBoardState();
}

class _WorkBoardState extends State<WorkBoard> {
  String filter = 'Tất cả';
  String? buildingFilter;
  String? priorityFilter;
  OpsSession get s => widget.s;
  Future<List<Json>> load() async {
    final (calendar, offers) = await (
      s.schedule(localDay()),
      s.assignments('WORK_ORDER'),
    ).wait;
    return workItems(calendar, offers);
  }

  @override
  Widget build(BuildContext context) => LoadPane<List<Json>>(
    load: load,
    updates: s.hub?.events,
    builder: (all, reload) {
      final theme = Theme.of(context);
      final scheme = theme.colorScheme;
      final dark = theme.brightness == Brightness.dark;
      final doing = all.where((r) => r['status'] == 'IN_PROGRESS').length;
      final late = all.where(overdue).length;
      final buildings = <String>{
        for (final r in all)
          if (textOf(r['building_name']).isNotEmpty) textOf(r['building_name']),
      }.toList()..sort();
      final activeBuilding = buildings.contains(buildingFilter)
          ? buildingFilter
          : null;
      final priorities = [
        for (final code in ['CRITICAL', 'HIGH', 'MEDIUM', 'LOW'])
          if (all.any((r) => r['priority'] == code)) code,
      ];
      final activePriority = priorities.contains(priorityFilter)
          ? priorityFilter
          : null;
      final hasExtraFilter = activeBuilding != null || activePriority != null;
      final filtered = all
          .where(
            (r) => switch (filter) {
              'Chờ nhận' => r['status'] == 'WAITING_ACK',
              'Đang làm' => r['status'] == 'IN_PROGRESS',
              'Quá hạn' => overdue(r),
              'Bảo trì' => r['is_maintenance'] == true,
              'Chờ nghiệm thu' => r['status'] == 'WAITING_ACCEPTANCE',
              _ => true,
            },
          )
          .where(
            (r) =>
                activeBuilding == null ||
                textOf(r['building_name']) == activeBuilding,
          )
          .where(
            (r) => activePriority == null || r['priority'] == activePriority,
          )
          .toList();
      final selectedChipBg = dark ? scheme.primary : forest;
      final selectedChipFg = dark ? scheme.onPrimary : Colors.white;
      return scroll([
        District(
          image: opsTechnicianBackdrop,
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
                    const Text(
                      'KỸ THUẬT VIÊN',
                      style: TextStyle(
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
              const SizedBox(height: 8),
              Text(
                '${all.length} phiếu',
                style: const TextStyle(
                  color: Colors.white,
                  fontWeight: FontWeight.w700,
                  fontSize: 30,
                  height: 1.15,
                ),
              ),
              const SizedBox(height: 8),
              Container(
                padding: const EdgeInsets.symmetric(
                  horizontal: 10,
                  vertical: 5,
                ),
                decoration: BoxDecoration(
                  color: Colors.white.withValues(alpha: 0.14),
                  borderRadius: BorderRadius.circular(999),
                ),
                child: Text(
                  '$doing đang làm  ·  $late quá hạn',
                  style: const TextStyle(
                    color: Colors.white,
                    fontSize: 13,
                    fontWeight: FontWeight.w600,
                  ),
                ),
              ),
            ],
          ),
        ),
        const SizedBox(height: 14),
        Wrap(
          spacing: 8,
          runSpacing: 6,
          children: [
            for (final name in [
              'Tất cả',
              'Chờ nhận',
              'Đang làm',
              'Quá hạn',
              if (all.any((r) => r['is_maintenance'] == true)) 'Bảo trì',
              'Chờ nghiệm thu',
            ])
              OpsChip(
                label: name,
                selected: filter == name,
                onSelected: (_) => setState(() => filter = name),
              ),
            if (buildings.length > 1 || priorities.length > 1)
              ActionChip(
                avatar: Icon(
                  Icons.tune_rounded,
                  size: 18,
                  color: hasExtraFilter ? selectedChipFg : scheme.primary,
                ),
                backgroundColor: hasExtraFilter
                    ? selectedChipBg
                    : scheme.surface,
                side: BorderSide(
                  color: hasExtraFilter
                      ? selectedChipBg
                      : scheme.outlineVariant,
                ),
                labelStyle: TextStyle(
                  color: hasExtraFilter ? selectedChipFg : scheme.onSurface,
                  fontWeight: hasExtraFilter
                      ? FontWeight.w700
                      : FontWeight.w600,
                  fontSize: 13,
                ),
                label: Text(
                  [
                        ?activeBuilding,
                        if (activePriority != null)
                          'Ưu tiên ${priorityText(activePriority).toLowerCase()}',
                      ].isEmpty
                      ? 'Lọc tòa · ưu tiên'
                      : [
                          ?activeBuilding,
                          if (activePriority != null)
                            priorityText(activePriority),
                        ].join(' · '),
                ),
                onPressed: () async {
                  tapHaptic();
                  final picked = await showModalBottomSheet<(String?, String?)>(
                    context: context,
                    builder: (c) {
                      var b = activeBuilding;
                      var p = activePriority;
                      return StatefulBuilder(
                        builder: (c, update) => SafeArea(
                          child: scroll([
                            if (buildings.length > 1) ...[
                              section('Tòa nhà'),
                              Wrap(
                                spacing: 8,
                                runSpacing: 6,
                                children: [
                                  OpsChip(
                                    label: 'Mọi tòa nhà',
                                    selected: b == null,
                                    onSelected: (_) => update(() => b = null),
                                  ),
                                  for (final name in buildings)
                                    OpsChip(
                                      label: name,
                                      selected: b == name,
                                      onSelected: (_) => update(() => b = name),
                                    ),
                                ],
                              ),
                            ],
                            if (priorities.length > 1) ...[
                              section('Mức ưu tiên'),
                              Wrap(
                                spacing: 8,
                                runSpacing: 6,
                                children: [
                                  OpsChip(
                                    label: 'Mọi mức ưu tiên',
                                    selected: p == null,
                                    onSelected: (_) => update(() => p = null),
                                  ),
                                  for (final code in priorities)
                                    OpsChip(
                                      label:
                                          'Ưu tiên ${priorityText(code).toLowerCase()}',
                                      selected: p == code,
                                      onSelected: (_) => update(() => p = code),
                                    ),
                                ],
                              ),
                            ],
                            const SizedBox(height: 18),
                            Act(
                              'Áp dụng bộ lọc',
                              () async => Navigator.pop(c, (b, p)),
                              icon: Icons.check_rounded,
                            ),
                          ]),
                        ),
                      );
                    },
                  );
                  if (picked != null && mounted) {
                    setState(() {
                      buildingFilter = picked.$1;
                      priorityFilter = picked.$2;
                    });
                  }
                },
              ),
          ],
        ),
        section(
          filter == 'Tất cả' ? 'Công việc ưu tiên' : filter,
          count: filtered.length,
        ),
        if (filtered.isEmpty)
          empty(
            all.isEmpty
                ? 'Bạn chưa có phiếu được giao. Kéo xuống để cập nhật.'
                : 'Không có phiếu trong nhóm này.',
          ),
        for (final row in filtered)
          Panel(
            accent: _workAccent(row, scheme),
            onTap: () async {
              await open(
                context,
                WorkDetail(s, row['id'], offer: row['offer_id']),
              );
              if (mounted) await reload();
            },
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Wrap(
                  spacing: 6,
                  runSpacing: 6,
                  children: [
                    Label(
                      statusText(row['status']),
                      tone: _workStatusTone(row['status']),
                    ),
                    if (overdue(row))
                      const Label(
                        'Quá hạn',
                        tone: LabelTone.urgent,
                        icon: Icons.schedule_rounded,
                      ),
                    if (row['needs_rework'] == true)
                      const Label(
                        'Cần làm lại',
                        tone: LabelTone.urgent,
                        icon: Icons.replay_rounded,
                      ),
                    if (row['is_maintenance'] == true)
                      const Label('Bảo trì định kỳ', tone: LabelTone.info),
                    if (row['priority'] != null)
                      Label(
                        priorityText(row['priority']),
                        tone: {'CRITICAL', 'HIGH'}.contains(row['priority'])
                            ? LabelTone.urgent
                            : LabelTone.neutral,
                      ),
                  ],
                ),
                const SizedBox(height: 10),
                Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Expanded(child: Text(row['title'], style: title)),
                    const SizedBox(width: 8),
                    Icon(
                      Icons.chevron_right_rounded,
                      color: scheme.onSurfaceVariant,
                    ),
                  ],
                ),
                if (row['building_name'] != null || row['unit_number'] != null)
                  MetaRow(
                    Icons.apartment_rounded,
                    [
                      if (row['building_name'] != null) row['building_name'],
                      if (row['unit_number'] != null)
                        'Căn ${row['unit_number']}',
                    ].join(' · '),
                    color: scheme.onSurface,
                    style: small.copyWith(fontWeight: FontWeight.w600),
                  ),
                if (row['due_at'] != null)
                  MetaRow(
                    Icons.schedule_rounded,
                    'Hạn xử lý · ${clockText(row['due_at'], date: true)}',
                    color: overdue(row) ? scheme.error : null,
                  ),
              ],
            ),
          ),
      ]);
    },
  );
}

class WorkDetail extends StatefulWidget {
  const WorkDetail(this.s, this.id, {super.key, this.offer});
  final OpsSession s;
  final String id;
  final String? offer;
  @override
  State<WorkDetail> createState() => _WorkDetailState();
}

const _photoIssueLabels = {
  'UNREADABLE': 'Không đọc được ảnh',
  'TOO_DARK': 'Ảnh quá tối',
  'LOW_DETAIL': 'Ảnh mờ hoặc thiếu chi tiết',
  'EXACT_DUPLICATE': 'Ảnh trùng với ảnh đã tải lên trước đó',
  'POSSIBLE_DUPLICATE': 'Ảnh gần giống ảnh đã tải lên trước đó',
};

class _WorkDetailState extends State<WorkDetail> {
  late String? offer = widget.offer;
  OpsSession get s => widget.s;
  String get path => '/work-orders/${widget.id}';
  bool locked = false;
  final photoChecks = <String, String>{};
  Future<Json> load() async {
    if (offer != null) return s.api.getJson('$path/offers/$offer');
    final rev = s.revision;
    final order = await s.api.getJson(path);
    s.check(rev);
    if (order['assigned_to_id'] != s.user!.accountId) {
      throw const ApiError(
        status: 403,
        message: 'Bạn không còn được giao phiếu này.',
      );
    }
    final images = await s.api.getList('$path/evidence');
    bool qualityEnabled = false;
    try {
      final quality = await s.api.getJson('$path/evidence/quality');
      qualityEnabled = quality['enabled'] == true;
    } catch (_) {
      qualityEnabled = false;
    }
    s.check(rev);
    return {...order, 'photos': images, 'photo_check_enabled': qualityEnabled};
  }

  Future<void> perform(
    Future<void> Function() action,
    Future<void> Function() reload,
  ) async {
    if (locked) return;
    setState(() => locked = true);
    try {
      await action();
    } on ApiError catch (e) {
      if (e.status == 0 && mounted) {
        tell(
          context,
          'Chưa xác nhận được kết quả. Đang tải lại phiếu để đối chiếu.',
        );
      }
      rethrow;
    } finally {
      if (mounted) {
        await reload();
        if (mounted) setState(() => locked = false);
      }
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(
      title: Text(offer == null ? 'Chi tiết phiếu' : 'Đề nghị nhận việc'),
    ),
    body: SafeArea(
      child: LoadPane<Json>(
        load: load,
        builder: (row, reload) {
          final working = row['status'] == 'IN_PROGRESS';
          final list = rows(row['checklist']);
          final photos = rows(row['photos']);
          final remaining = list
              .where(
                (i) => i['is_required'] == true && i['is_completed'] != true,
              )
              .length;
          final missingPair = [
            'BEFORE',
            'AFTER',
          ].where((phase) => !photos.any((v) => v['evidence_stage'] == phase));
          final version = {'expected_version': row['version']};
          Widget? action;
          if (offer != null) {
            action = Act(
              'Nhận phiếu',
              () => perform(() async {
                await s.acknowledge(row);
                offer = null;
              }, reload),
              icon: Icons.assignment_turned_in_outlined,
            );
          } else if ({'ASSIGNED', 'ON_HOLD'}.contains(row['status'])) {
            action = Act(
              'Bắt đầu xử lý',
              () => perform(() async {
                await s.command('$path/start', version);
              }, reload),
              icon: Icons.play_arrow_rounded,
            );
          } else if (working) {
            action = Act(
              'Gửi nghiệm thu',
              remaining > 0
                  ? null
                  : () async {
                      if ((await FieldQueue(s).pending()).any(
                        (p) => p['kind'] == 'work' && p['id'] == widget.id,
                      )) {
                        if (context.mounted) {
                          tell(
                            context,
                            'Hãy xử lý ảnh chờ gửi của phiếu này trước khi gửi nghiệm thu.',
                          );
                        }
                        return;
                      }
                      if (!context.mounted) return;
                      final result = await askText(
                        context,
                        'Kết quả công việc',
                        'Gửi nghiệm thu',
                        max: 4000,
                      );
                      if (result != null && mounted) {
                        await perform(() async {
                          await s.command('$path/submit', {
                            ...version,
                            'result_summary': result,
                          });
                        }, reload);
                      }
                    },
              icon: Icons.task_alt,
            );
          }
          final scheme = Theme.of(context).colorScheme;
          final completedCount = list
              .where((i) => i['is_completed'] == true)
              .length;
          return AbsorbPointer(
            absorbing: locked,
            child: Column(
              children: [
                Expanded(
                  child: scroll([
                    Panel(
                      accent: _workAccent(row, scheme),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Wrap(
                            spacing: 8,
                            runSpacing: 6,
                            crossAxisAlignment: WrapCrossAlignment.center,
                            children: [
                              Label(
                                offer != null
                                    ? 'Chờ nhận'
                                    : statusText(row['status']),
                                tone: offer != null
                                    ? LabelTone.warning
                                    : _workStatusTone(row['status']),
                              ),
                              if (textOf(row['code']).isNotEmpty)
                                Text(
                                  textOf(row['code']),
                                  style: small.copyWith(
                                    color: scheme.onSurfaceVariant,
                                    fontWeight: FontWeight.w600,
                                  ),
                                ),
                            ],
                          ),
                          const SizedBox(height: 10),
                          Text(row['title'], style: heading),
                          if (row['building_name'] != null ||
                              row['unit_number'] != null)
                            MetaRow(
                              Icons.apartment_rounded,
                              [
                                if (row['building_name'] != null)
                                  row['building_name'],
                                if (row['unit_number'] != null)
                                  'Căn ${row['unit_number']}',
                              ].join(' · '),
                              color: scheme.onSurface,
                              style: title,
                              top: 8,
                            ),
                          if (row['priority'] != null)
                            MetaRow(
                              Icons.flag_outlined,
                              'Ưu tiên · ${priorityText(row['priority'])}',
                              color:
                                  {'CRITICAL', 'HIGH'}.contains(row['priority'])
                                  ? scheme.error
                                  : null,
                            ),
                          if (row['repair_appointment_starts_at'] != null)
                            Container(
                              margin: const EdgeInsets.only(top: 10),
                              padding: const EdgeInsets.all(10),
                              decoration: BoxDecoration(
                                color: scheme.primaryContainer.withValues(
                                  alpha: 0.45,
                                ),
                                borderRadius: BorderRadius.circular(12),
                              ),
                              child: MetaRow(
                                Icons.event_available_rounded,
                                '${row['repair_appointment_status'] == 'CONFIRMED' ? 'Lịch hẹn đã xác nhận' : 'Lịch hẹn đề xuất'} · '
                                '${clockText(row['repair_appointment_starts_at'], date: true)} – '
                                '${clockText(row['repair_appointment_ends_at'], date: localTime(row['repair_appointment_starts_at'])?.day != localTime(row['repair_appointment_ends_at'])?.day)}',
                                color: scheme.onPrimaryContainer,
                                style: small.copyWith(
                                  fontWeight: FontWeight.w600,
                                ),
                                top: 0,
                              ),
                            ),
                          if (row['shift_ends_at'] != null)
                            MetaRow(
                              Icons.access_time_rounded,
                              'Kết thúc ca · ${clockText(row['shift_ends_at'], date: true)}',
                            ),
                          const Padding(
                            padding: EdgeInsets.symmetric(vertical: 12),
                            child: Divider(height: 1),
                          ),
                          Text(
                            textOf(row['description'], 'Chưa có mô tả.'),
                            style: const TextStyle(fontSize: 15, height: 1.5),
                          ),
                        ],
                      ),
                    ),
                    if (row['rework_reason'] != null)
                      Panel(
                        accent: scheme.error,
                        child: MetaRow(
                          Icons.warning_amber_rounded,
                          'Yêu cầu làm lại · ${row['rework_reason']}',
                          color: scheme.error,
                          style: small.copyWith(fontWeight: FontWeight.w600),
                          top: 0,
                        ),
                      ),
                    if (row['resident_recheck_photo_id'] != null) ...[
                      Act(
                        'Xem ảnh yêu cầu kiểm tra lại',
                        () => showPhoto(
                          context,
                          s,
                          '$path/resident-recheck-photo',
                        ),
                        secondary: true,
                        icon: Icons.photo_library_outlined,
                      ),
                      const SizedBox(height: 8),
                    ],
                    if (row['service_request_id'] != null) ...[
                      Act(
                        'Ảnh yêu cầu ban đầu',
                        () => open<void>(
                          context,
                          SourcePhotos(s, row['service_request_id']),
                        ),
                        secondary: true,
                        icon: Icons.collections_outlined,
                      ),
                      const SizedBox(height: 8),
                    ],
                    if (list.isNotEmpty) ...[
                      section('Danh mục kiểm tra', count: list.length),
                      Padding(
                        padding: const EdgeInsets.only(bottom: 12),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              '$completedCount/${list.length} mục đã hoàn thành',
                              style: small.copyWith(
                                color: scheme.onSurfaceVariant,
                                fontWeight: FontWeight.w600,
                              ),
                            ),
                            const SizedBox(height: 6),
                            LinearProgressIndicator(
                              value: completedCount / list.length,
                              minHeight: 6,
                              borderRadius: BorderRadius.circular(999),
                            ),
                          ],
                        ),
                      ),
                      for (final item in list)
                        Panel(
                          accent: item['is_completed'] == true
                              ? scheme.primary
                              : item['is_required'] == true
                              ? amber
                              : null,
                          child: Row(
                            children: [
                              Icon(
                                item['is_completed'] == true
                                    ? Icons.check_circle_rounded
                                    : Icons.radio_button_unchecked_rounded,
                                color: item['is_completed'] == true
                                    ? scheme.primary
                                    : scheme.onSurfaceVariant,
                              ),
                              const SizedBox(width: 12),
                              Expanded(
                                child: Column(
                                  crossAxisAlignment: CrossAxisAlignment.start,
                                  children: [
                                    Text(item['label'], style: title),
                                    const SizedBox(height: 2),
                                    Text(
                                      textOf(
                                        item['result'],
                                        item['is_required'] == true
                                            ? 'Bắt buộc'
                                            : 'Không bắt buộc',
                                      ),
                                      style: small.copyWith(
                                        color: scheme.onSurfaceVariant,
                                      ),
                                    ),
                                  ],
                                ),
                              ),
                              if (working) ...[
                                IconButton(
                                  tooltip: 'Ghi kết quả',
                                  icon: const Icon(Icons.edit_outlined),
                                  onPressed: () async {
                                    final result = await askText(
                                      context,
                                      'Kết quả kiểm tra',
                                      'Lưu kết quả',
                                      min: 1,
                                      initial: textOf(item['result']),
                                    );
                                    if (result == null || !mounted) return;
                                    try {
                                      await perform(() async {
                                        await s.command(
                                          '$path/checklist/${item['id']}',
                                          {
                                            'expected_version': item['version'],
                                            'is_completed': true,
                                            'result': result,
                                          },
                                          patch: true,
                                        );
                                      }, reload);
                                    } catch (e) {
                                      if (context.mounted) {
                                        tell(context, failure(e));
                                      }
                                    }
                                  },
                                ),
                                if (item['is_completed'] == true)
                                  IconButton(
                                    tooltip: 'Bỏ đánh dấu hoàn thành',
                                    icon: const Icon(Icons.undo_rounded),
                                    onPressed: () async {
                                      if (!await confirm(
                                            context,
                                            'Đánh dấu mục này chưa hoàn thành?',
                                            'Bỏ đánh dấu',
                                          ) ||
                                          !mounted) {
                                        return;
                                      }
                                      try {
                                        await perform(() async {
                                          await s.command(
                                            '$path/checklist/${item['id']}',
                                            {
                                              'expected_version':
                                                  item['version'],
                                              'is_completed': false,
                                              'result': null,
                                            },
                                            patch: true,
                                          );
                                        }, reload);
                                      } catch (e) {
                                        if (context.mounted) {
                                          tell(context, failure(e));
                                        }
                                      }
                                    },
                                  ),
                              ],
                            ],
                          ),
                        ),
                    ],
                    if (offer == null) ...[
                      section('Ảnh hiện trường', count: photos.length),
                      if (working && missingPair.isNotEmpty)
                        Container(
                          margin: const EdgeInsets.only(bottom: 12),
                          padding: const EdgeInsets.all(12),
                          decoration: BoxDecoration(
                            color: scheme.surfaceContainerHighest,
                            borderRadius: BorderRadius.circular(12),
                          ),
                          child: MetaRow(
                            Icons.info_outline_rounded,
                            'Còn thiếu ảnh ${missingPair.map((e) => phaseNames[e]!.toLowerCase()).join(' và ')}.',
                            top: 0,
                          ),
                        ),
                      for (final phase in phaseNames.keys)
                        if (working ||
                            photos.any((p) => p['evidence_stage'] == phase))
                          Builder(
                            builder: (_) {
                              final stagePhotos = photos
                                  .where((p) => p['evidence_stage'] == phase)
                                  .toList();
                              return Panel(
                                accent: stagePhotos.isNotEmpty
                                    ? scheme.primary
                                    : null,
                                child: Column(
                                  crossAxisAlignment:
                                      CrossAxisAlignment.stretch,
                                  children: [
                                    Row(
                                      children: [
                                        Expanded(
                                          child: Text(
                                            phaseNames[phase]!,
                                            style: title,
                                          ),
                                        ),
                                        Label(
                                          '${stagePhotos.length} ảnh',
                                          tone: stagePhotos.isNotEmpty
                                              ? LabelTone.normal
                                              : LabelTone.neutral,
                                        ),
                                      ],
                                    ),
                                    for (final p in stagePhotos) ...[
                                      const SizedBox(height: 10),
                                      Act(
                                        'Xem ảnh · ${clockText(p['created_at'], date: true)}',
                                        () => showPhoto(
                                          context,
                                          s,
                                          '',
                                          attachment: p['id'],
                                        ),
                                        secondary: true,
                                        icon: Icons.image_outlined,
                                      ),
                                      if (row['photo_check_enabled'] ==
                                          true) ...[
                                        const SizedBox(height: 8),
                                        Act(
                                          'Kiểm tra chất lượng ảnh',
                                          () async {
                                            final result = await s.command(
                                              '$path/evidence/${p['id']}/quality',
                                              {
                                                'expected_version':
                                                    row['version'],
                                              },
                                            );
                                            final issues =
                                                (result['issues'] as List? ??
                                                        [])
                                                    .whereType<String>()
                                                    .map(
                                                      (code) =>
                                                          _photoIssueLabels[code] ??
                                                          code,
                                                    )
                                                    .toList();
                                            final summary = issues.isEmpty
                                                ? 'Ảnh đạt kiểm tra cơ bản.'
                                                : 'Cảnh báo: ${issues.join(' · ')}.';
                                            if (mounted) {
                                              setState(
                                                () => photoChecks[p['id']] =
                                                    summary,
                                              );
                                            }
                                            if (context.mounted) {
                                              tell(context, summary);
                                            }
                                          },
                                          secondary: true,
                                          icon: Icons.fact_check_outlined,
                                        ),
                                      ],
                                      if (photoChecks[p['id']] != null)
                                        MetaRow(
                                          Icons.verified_outlined,
                                          photoChecks[p['id']]!,
                                          top: 8,
                                        ),
                                    ],
                                    if (working) ...[
                                      const SizedBox(height: 10),
                                      Act(
                                        'Chụp ảnh',
                                        () => perform(
                                          () => snap(
                                            context,
                                            s,
                                            'work',
                                            widget.id,
                                            row['title'],
                                            stage: phase,
                                          ),
                                          reload,
                                        ),
                                        secondary: true,
                                        icon: Icons.photo_camera_outlined,
                                      ),
                                    ],
                                  ],
                                ),
                              );
                            },
                          ),
                      if (photos.isEmpty && !working)
                        empty(
                          'Chưa có ảnh.',
                          icon: Icons.photo_library_outlined,
                        ),
                      if (working) ...[
                        const SizedBox(height: 4),
                        Act(
                          'Ghi chi phí vật tư',
                          () => open<void>(context, Costs(s, path)),
                          secondary: true,
                          icon: Icons.receipt_long_outlined,
                        ),
                      ],
                      if (row['result_summary'] != null) ...[
                        section('Kết quả đã gửi'),
                        Panel(
                          accent: scheme.primary,
                          child: Text(
                            row['result_summary'],
                            style: const TextStyle(fontSize: 15, height: 1.5),
                          ),
                        ),
                      ],
                    ],
                  ]),
                ),
                if (action != null)
                  StickyActionBar(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        if (working && remaining > 0)
                          Padding(
                            padding: const EdgeInsets.only(bottom: 10),
                            child: MetaRow(
                              Icons.checklist_rounded,
                              'Còn $remaining mục bắt buộc cần ghi kết quả.',
                              color: amber,
                              style: small.copyWith(
                                fontWeight: FontWeight.w600,
                              ),
                              top: 0,
                            ),
                          ),
                        action,
                      ],
                    ),
                  ),
              ],
            ),
          );
        },
      ),
    ),
  );
}

class SourcePhotos extends StatelessWidget {
  const SourcePhotos(this.s, this.id, {super.key});
  final OpsSession s;
  final String id;
  @override
  Widget build(BuildContext context) {
    final path = '/service-requests/$id/evidence';
    return Scaffold(
      appBar: AppBar(title: const Text('Ảnh yêu cầu ban đầu')),
      body: LoadPane<List<Json>>(
        load: () => s.api.getList(path),
        builder: (items, _) => scroll([
          if (items.isEmpty) empty('Yêu cầu chưa có ảnh.'),
          for (final item in items)
            Padding(
              padding: const EdgeInsets.only(bottom: 10),
              child: Act(
                'Xem ảnh · ${clockText(item['created_at'], date: true)}',
                () => showPhoto(context, s, '$path/${item['id']}/content'),
                secondary: true,
                icon: Icons.image_outlined,
              ),
            ),
        ]),
      ),
    );
  }
}

class Costs extends StatefulWidget {
  const Costs(this.s, this.path, {super.key});
  final OpsSession s;
  final String path;
  @override
  State<Costs> createState() => _CostsState();
}

class _CostsState extends State<Costs> {
  final description = TextEditingController(), amount = TextEditingController();
  String bearer = 'MANAGEMENT';
  String? evidenceId;
  @override
  void dispose() {
    description.dispose();
    amount.dispose();
    super.dispose();
  }

  Future<Json> load() async {
    final (lines, photos) = await (
      widget.s.api.getList('${widget.path}/cost-lines'),
      widget.s.api.getList('${widget.path}/evidence'),
    ).wait;
    return {'lines': lines, 'photos': photos};
  }

  @override
  Widget build(BuildContext context) {
    final path = '${widget.path}/cost-lines';
    return Scaffold(
      appBar: AppBar(title: const Text('Chi phí vật tư')),
      body: LoadPane<Json>(
        load: load,
        builder: (data, reload) {
          final items = rows(data['lines']);
          final photos = rows(data['photos']);
          final selectedEvidence = photos.any((p) => p['id'] == evidenceId)
              ? evidenceId
              : null;
          final scheme = Theme.of(context).colorScheme;
          return scroll([
            Panel(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  TextField(
                    controller: description,
                    decoration: const InputDecoration(
                      labelText: 'Tên vật tư và nội dung',
                    ),
                    maxLength: 300,
                  ),
                  const SizedBox(height: 8),
                  TextField(
                    controller: amount,
                    decoration: const InputDecoration(
                      labelText: 'Số tiền (đồng)',
                    ),
                    keyboardType: TextInputType.number,
                  ),
                  const SizedBox(height: 14),
                  DropdownButtonFormField<String>(
                    initialValue: bearer,
                    decoration: const InputDecoration(
                      labelText: 'Bên chịu chi phí',
                    ),
                    items: const [
                      DropdownMenuItem(
                        value: 'MANAGEMENT',
                        child: Text('Ban quản lý'),
                      ),
                      DropdownMenuItem(
                        value: 'RESIDENT',
                        child: Text('Cư dân'),
                      ),
                    ],
                    onChanged: (v) => setState(() => bearer = v!),
                  ),
                  const SizedBox(height: 14),
                  DropdownButtonFormField<String?>(
                    key: ValueKey((bearer, photos.length)),
                    isExpanded: true,
                    initialValue: selectedEvidence,
                    decoration: InputDecoration(
                      labelText: bearer == 'RESIDENT'
                          ? 'Ảnh bằng chứng (bắt buộc)'
                          : 'Ảnh bằng chứng (tùy chọn)',
                    ),
                    items: [
                      if (bearer == 'MANAGEMENT')
                        const DropdownMenuItem<String?>(
                          value: null,
                          child: Text('Không đính kèm ảnh'),
                        ),
                      for (final p in photos)
                        DropdownMenuItem<String?>(
                          value: p['id'] as String,
                          child: Text(
                            '${phaseNames[p['evidence_stage']] ?? 'Ảnh'} · ${clockText(p['created_at'], date: true)}',
                            overflow: TextOverflow.ellipsis,
                          ),
                        ),
                    ],
                    onChanged: (v) => setState(() => evidenceId = v),
                  ),
                  if (bearer == 'RESIDENT' && photos.isEmpty)
                    Container(
                      margin: const EdgeInsets.only(top: 10),
                      padding: const EdgeInsets.all(10),
                      decoration: BoxDecoration(
                        color: scheme.errorContainer,
                        borderRadius: BorderRadius.circular(12),
                      ),
                      child: MetaRow(
                        Icons.photo_camera_outlined,
                        'Cần chụp và tải lên ít nhất 1 ảnh trên phiếu trước khi ghi chi phí cư dân.',
                        color: scheme.onErrorContainer,
                        top: 0,
                      ),
                    ),
                  const SizedBox(height: 16),
                  Act('Ghi chi phí', () async {
                    final money = int.tryParse(amount.text.trim()) ?? 0;
                    if (money < 1 ||
                        money > 2000000000 ||
                        description.text.trim().length < 2) {
                      tell(context, 'Nhập nội dung và số tiền hợp lệ.');
                      return;
                    }
                    if (bearer == 'RESIDENT' && selectedEvidence == null) {
                      tell(
                        context,
                        'Chọn ảnh bằng chứng cho khoản chi phí cư dân.',
                      );
                      return;
                    }
                    await widget.s.command(path, {
                      'description': description.text.trim(),
                      'amount_vnd': money,
                      'cost_bearer': bearer,
                      'evidence_attachment_id': ?selectedEvidence,
                    }, keyed: true);
                    if (!mounted) return;
                    description.clear();
                    amount.clear();
                    setState(() => evidenceId = null);
                    await reload();
                  }, icon: Icons.add_rounded),
                ],
              ),
            ),
            section('Các khoản đã ghi', count: items.length),
            for (final row in items)
              Panel(
                accent: row['cost_bearer'] == 'RESIDENT'
                    ? amber
                    : scheme.primary,
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(row['description'], style: title),
                    MetaRow(
                      Icons.payments_outlined,
                      '${row['amount_vnd'] is int ? feeText(row['amount_vnd']) : '${row['amount_vnd']} đồng'} · '
                      '${row['cost_bearer'] == 'RESIDENT' ? 'Cư dân' : 'Ban quản lý'}',
                      color: scheme.onSurface,
                      style: small.copyWith(fontWeight: FontWeight.w600),
                    ),
                    if (row['evidence_attachment_id'] != null)
                      MetaRow(
                        Icons.verified_outlined,
                        'Đã đính kèm ảnh bằng chứng',
                        color: scheme.primary,
                      ),
                  ],
                ),
              ),
            if (items.isEmpty) empty('Chưa ghi chi phí.'),
          ]);
        },
      ),
    );
  }
}
