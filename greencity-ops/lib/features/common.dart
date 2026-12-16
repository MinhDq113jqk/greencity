import 'package:material_ui/material_ui.dart';

import '../app/session.dart';
import '../app/ui.dart';
import 'assistant.dart';
import 'outbox.dart';
import 'reports.dart';
import 'security.dart' show GuardBoard;
import 'security_requests.dart';
import 'technician.dart';

class Account extends StatelessWidget {
  const Account(this.s, {super.key});
  final OpsSession s;
  Future<bool> confirmExit(
    BuildContext context,
    String question,
    String action,
  ) async {
    final queue = FieldQueue(s);
    String notice;
    try {
      final count = (await queue.pending()).length;
      final drafts = queue.drafts.length;
      final patrol = queue.patrol.length;
      final parts = [
        if (count > 0) '$count ảnh chờ gửi',
        if (drafts > 0) '$drafts bản nháp',
        if (patrol > 0) '$patrol nhật ký tuần tra chờ gửi',
      ];
      notice = parts.isEmpty
          ? ''
          : 'Còn ${parts.join(', ')} của vai trò này. Dữ liệu được giữ trên thiết bị và chỉ mở lại với đúng tài khoản, khu đô thị và vai trò. Chọn Quay lại để kiểm tra trước.';
    } catch (_) {
      notice = 'Không thể kiểm tra dữ liệu chờ gửi và bản nháp trên thiết bị.';
    }
    if (!context.mounted || s.revision != queue.revision || s.busy) {
      return false;
    }
    final accepted = await confirm(context, question, action, notice: notice);
    return accepted &&
        context.mounted &&
        s.revision == queue.revision &&
        !s.busy;
  }

  @override
  Widget build(BuildContext context) {
    final user = s.user!;
    final roles = fieldRoles(user);
    final scheme = Theme.of(context).colorScheme;
    final displayName = textOf(user.fullName, user.username);
    final initial = displayName.isNotEmpty
        ? displayName.substring(0, 1).toUpperCase()
        : 'G';
    return SingleChildScrollView(
      padding: gutter,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          District(
        inset: const EdgeInsets.fromLTRB(16, 14, 16, 14),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.center,
          children: [
            Container(
              width: 52,
              height: 52,
              alignment: Alignment.center,
              decoration: BoxDecoration(
                color: Colors.white.withValues(alpha: 0.16),
                shape: BoxShape.circle,
                border: Border.all(color: leaf.withValues(alpha: 0.55)),
              ),
              child: Text(
                initial,
                style: heading.copyWith(color: leaf, fontSize: 22),
              ),
            ),
            const SizedBox(width: 14),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    displayName,
                    style: heading.copyWith(color: Colors.white),
                  ),
                  const SizedBox(height: 4),
                  Text(
                    s.role!.label,
                    style: const TextStyle(
                      color: leaf,
                      fontSize: 14,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                  if (user.activeSite != null) ...[
                    const SizedBox(height: 2),
                    Text(
                      user.activeSite!.name,
                      style: small.copyWith(
                        color: Colors.white.withValues(alpha: 0.84),
                      ),
                    ),
                  ],
                ],
              ),
            ),
          ],
        ),
      ),
      section('Khu đô thị', count: user.allowedSites.length),
      for (final site in user.allowedSites)
        Panel(
          padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 11),
          accent: site.id == user.activeSiteId ? scheme.primary : null,
          onTap: s.busy || site.id == user.activeSiteId
              ? null
              : () async {
                  if (await confirmExit(
                    context,
                    'Chuyển sang ${site.name}?',
                    'Chuyển khu đô thị',
                  )) {
                    await s.switchSite(site.id);
                  }
                },
          child: Row(
            children: [
              IconBadge(
                Icons.location_city_rounded,
                color: site.id == user.activeSiteId
                    ? scheme.primary
                    : scheme.onSurfaceVariant,
              ),
              const SizedBox(width: 12),
              Expanded(child: Text(site.name, style: title)),
              Icon(
                site.id == user.activeSiteId
                    ? Icons.check_circle_rounded
                    : Icons.chevron_right_rounded,
                color: site.id == user.activeSiteId
                    ? scheme.primary
                    : scheme.onSurfaceVariant,
              ),
            ],
          ),
        ),
      if (s.message != null)
        Container(
          margin: const EdgeInsets.only(bottom: 10),
          padding: const EdgeInsets.all(12),
          decoration: BoxDecoration(
            color: scheme.errorContainer,
            borderRadius: BorderRadius.circular(12),
          ),
          child: Text(
            s.message!,
            style: small.copyWith(
              color: scheme.onErrorContainer,
              fontWeight: FontWeight.w600,
            ),
          ),
        ),
      if (roles.length > 1) ...[
        section('Chế độ làm việc'),
        for (final role in roles)
          Panel(
            accent: role == s.role ? scheme.primary : null,
            onTap: () => s.changeRole(role),
            child: Row(
              children: [
                IconBadge(
                  role == FieldRole.technician
                      ? Icons.engineering_outlined
                      : Icons.shield_outlined,
                  color: role == s.role
                      ? scheme.primary
                      : scheme.onSurfaceVariant,
                ),
                const SizedBox(width: 12),
                Expanded(child: Text(role.label, style: title)),
                if (role == s.role)
                  Icon(Icons.check_circle_rounded, color: scheme.primary),
              ],
            ),
          ),
      ],
      section('Công việc'),
      Panel(
        padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 11),
        accent: scheme.primary,
        onTap: () => open(context, OpsAssistant(s)),
        child: Row(
          children: [
            IconBadge(
              Icons.auto_awesome_rounded,
              color: scheme.primary,
              size: 36,
            ),
            const SizedBox(width: 12),
            const Expanded(child: Text('Trợ lý AI hiện trường', style: title)),
            Icon(Icons.chevron_right_rounded, color: scheme.onSurfaceVariant),
          ],
        ),
      ),
      if (s.role == FieldRole.security)
        Panel(
          padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 11),
          onTap: () => open(
            context,
            Scaffold(
              appBar: AppBar(title: const Text('Lịch làm việc')),
              body: Schedule(s),
            ),
          ),
          child: Row(
            children: [
              IconBadge(
                Icons.calendar_today_outlined,
                color: scheme.primary,
                size: 36,
              ),
              const SizedBox(width: 12),
              const Expanded(child: Text('Lịch làm việc', style: title)),
              Icon(Icons.chevron_right_rounded, color: scheme.onSurfaceVariant),
            ],
          ),
        ),
      ListenableBuilder(
        listenable: FieldQueue(s),
        builder: (_, _) {
          final pending = FieldQueue(s).count;
          return Panel(
            padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 11),
            accent: pending > 0 ? amber : null,
            onTap: () => open(context, Outbox(s)),
            child: Row(
              children: [
                IconBadge(
                  Icons.cloud_upload_outlined,
                  color: pending > 0 ? amber : scheme.primary,
                  size: 36,
                ),
                const SizedBox(width: 12),
                const Expanded(
                  child: Text('Đồng bộ và bản nháp', style: title),
                ),
                if (pending > 0) ...[
                  Label('$pending chờ', tone: LabelTone.warning),
                  const SizedBox(width: 6),
                ],
                Icon(
                  Icons.chevron_right_rounded,
                  color: scheme.onSurfaceVariant,
                ),
              ],
            ),
          );
        },
      ),
      const SizedBox(height: 6),
      Act(
        'Đăng xuất',
        s.busy
            ? null
            : () async {
                if (await confirmExit(
                  context,
                  'Đăng xuất khỏi GreenCity Ops?',
                  'Đăng xuất',
                )) {
                  await s.logout();
                }
              },
        secondary: true,
        icon: Icons.logout,
      ),
        ],
      ),
    );
  }
}

Widget? securityDestination(OpsSession s, Json data) {
  if (s.role != FieldRole.security) return null;
  String? identifier(Object? value) =>
      value is String && RegExp(r'^[a-zA-Z0-9-]{1,64}$').hasMatch(value)
      ? value
      : null;
  final incident = identifier(
    data['security_incident_id'] ?? data['incident_id'],
  );
  final request = identifier(data['service_request_id'] ?? data['request_id']);
  final violation = identifier(
    data['violation_id'] ??
        (data['kind'] == 'VIOLATION' ? data['record_id'] : null),
  );
  final shift = identifier(
    data['security_shift_id'] ??
        data['shift_id'] ??
        (data['target_type'] == 'SECURITY' ? data['target_id'] : null),
  );
  final assignment = data['target_type'] == 'SECURITY'
      ? identifier(data['assignment_id'])
      : null;
  if (incident != null) return ReportDetail(s, 'incident', incident);
  if (violation != null) return ReportDetail(s, 'violation', violation);
  if (request != null) return SecurityRequestDetail(s, request);
  if (shift != null || assignment != null) {
    return Scaffold(
      appBar: AppBar(title: const Text('Ca trực')),
      body: GuardBoard(
        s,
        shiftId: shift,
        assignmentId: shift == null ? assignment : null,
      ),
    );
  }
  return null;
}

class Inbox extends StatelessWidget {
  const Inbox(this.s, {super.key});
  final OpsSession s;
  @override
  Widget build(BuildContext context) => LoadPane<Json>(
    load: () => s.api.getJson('/notifications'),
    updates: s.hub?.events,
    builder: (data, reload) {
      final items = rows(data['items']);
      return scroll([
        if (items.isEmpty)
          empty('Bạn chưa có thông báo.', icon: Icons.notifications_none),
        for (final item in items)
          Panel(
            onTap: () async {
              try {
                final info = item['template_snapshot'] as Json? ?? {};
                final revision = s.revision;
                if (item['read_at'] == null) {
                  await s.api.postJson('/notifications/${item['id']}/read');
                }
                if (!context.mounted || s.revision != revision) return;
                final destination = securityDestination(s, info);
                if (destination != null) {
                  await open(context, destination);
                } else if (s.role == FieldRole.technician &&
                    info['work_order_id'] is String) {
                  await open(
                    context,
                    WorkDetail(
                      s,
                      info['work_order_id'],
                      offer: item['requires_work'] == true
                          ? info['assignment_id']
                          : null,
                    ),
                  );
                } else {
                  await showDialog<void>(
                    context: context,
                    builder: (ctx) => AlertDialog(
                      title: Text(textOf(info['title'], 'Thông báo')),
                      content: SingleChildScrollView(
                        child: Text(
                          textOf(
                            info['body'],
                            'Vui lòng kiểm tra danh sách công việc.',
                          ),
                        ),
                      ),
                      actions: [
                        TextButton(
                          onPressed: () => Navigator.pop(ctx),
                          child: const Text('Đóng'),
                        ),
                      ],
                    ),
                  );
                }
                if (context.mounted) await reload();
              } catch (e) {
                if (context.mounted) tell(context, failure(e));
              }
            },
            accent: item['read_at'] == null
                ? Theme.of(context).colorScheme.primary
                : null,
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                if (item['read_at'] == null) ...[
                  const Label('Chưa đọc', icon: Icons.circle_notifications),
                  const SizedBox(height: 8),
                ],
                Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Expanded(
                      child: Text(
                        textOf(
                          item['template_snapshot']?['title'],
                          'Thông báo vận hành',
                        ),
                        style: title,
                      ),
                    ),
                    const SizedBox(width: 8),
                    Icon(
                      Icons.chevron_right_rounded,
                      color: Theme.of(context).colorScheme.onSurfaceVariant,
                    ),
                  ],
                ),
                if (textOf(item['template_snapshot']?['body']).isNotEmpty) ...[
                  const SizedBox(height: 4),
                  Text(
                    textOf(item['template_snapshot']?['body']),
                    maxLines: 3,
                    overflow: TextOverflow.ellipsis,
                    style: small.copyWith(
                      color: Theme.of(context).colorScheme.onSurfaceVariant,
                    ),
                  ),
                ],
                MetaRow(
                  Icons.schedule_rounded,
                  clockText(item['created_at'], date: true),
                  top: 8,
                ),
              ],
            ),
          ),
      ]);
    },
  );
}

bool onCalendarDay(Json item, DateTime day) {
  final start = localTime(item['starts_at']);
  if (start == null) return false;
  final midnight = DateTime.utc(day.year, day.month, day.day);
  final end = localTime(item['ends_at']);
  return start.isBefore(midnight.add(const Duration(days: 1))) &&
      (end == null ? !start.isBefore(midnight) : end.isAfter(midnight));
}

class Schedule extends StatefulWidget {
  const Schedule(this.s, {super.key});
  final OpsSession s;
  @override
  State<Schedule> createState() => _ScheduleState();
}

class _ScheduleState extends State<Schedule> {
  DateTime day = localDay();
  @override
  Widget build(BuildContext context) {
    final week = day.subtract(Duration(days: day.weekday - 1));
    return LoadPane<Json>(
      key: ValueKey(dayOf(day)),
      load: () => widget.s.schedule(day),
      builder: (data, reload) {
        final items = rows(data['items'])
            .where((r) => onCalendarDay(r, day))
            .where(
              (r) =>
                  !{'SECURITY', 'CLEANING', 'WORK_ORDER'}.contains(r['kind']) ||
                  r['kind'] ==
                      (widget.s.role == FieldRole.security
                          ? 'SECURITY'
                          : 'WORK_ORDER'),
            )
            .toList();
        final todayKey = dayOf(localDay());
        final theme = Theme.of(context);
        final scheme = theme.colorScheme;
        final dark = theme.brightness == Brightness.dark;
        return scroll([
          Panel(
            padding: const EdgeInsets.fromLTRB(10, 10, 10, 12),
            child: Column(
              children: [
                Row(
                  children: [
                    IconButton(
                      tooltip: 'Tuần trước',
                      onPressed: () {
                        tapHaptic();
                        setState(
                          () => day = day.subtract(const Duration(days: 7)),
                        );
                      },
                      icon: const Icon(Icons.chevron_left_rounded),
                    ),
                    Expanded(
                      child: Text(
                        'Tháng ${day.month}, ${day.year}',
                        textAlign: TextAlign.center,
                        style: title,
                      ),
                    ),
                    IconButton(
                      tooltip: 'Tuần sau',
                      onPressed: () {
                        tapHaptic();
                        setState(() => day = day.add(const Duration(days: 7)));
                      },
                      icon: const Icon(Icons.chevron_right_rounded),
                    ),
                  ],
                ),
                const SizedBox(height: 6),
                SingleChildScrollView(
                  scrollDirection: Axis.horizontal,
                  child: Row(
                    children: [
                      for (int i = 0; i < 7; i++)
                        Builder(
                          builder: (ctx) {
                            final date = week.add(Duration(days: i));
                            final dateKey = dayOf(date);
                            final selected = dayOf(day) == dateKey;
                            final isToday = todayKey == dateKey;
                            final selectedBg = dark ? scheme.primary : forest;
                            final selectedFg = dark
                                ? scheme.onPrimary
                                : Colors.white;
                            return Semantics(
                              selected: selected,
                              child: InkWell(
                                borderRadius: BorderRadius.circular(14),
                                onTap: () {
                                  tapHaptic();
                                  setState(() => day = date);
                                },
                                child: AnimatedContainer(
                                  duration: const Duration(milliseconds: 160),
                                  width: MediaQuery.textScalerOf(
                                    context,
                                  ).scale(48),
                                  margin: const EdgeInsets.symmetric(
                                    horizontal: 2,
                                  ),
                                  alignment: Alignment.center,
                                  padding: const EdgeInsets.symmetric(
                                    vertical: 10,
                                  ),
                                  decoration: BoxDecoration(
                                    color: selected
                                        ? selectedBg
                                        : isToday
                                        ? scheme.primary.withValues(alpha: 0.1)
                                        : Colors.transparent,
                                    borderRadius: BorderRadius.circular(14),
                                    border: isToday && !selected
                                        ? Border.all(
                                            color: scheme.primary.withValues(
                                              alpha: 0.45,
                                            ),
                                          )
                                        : null,
                                  ),
                                  child: Column(
                                    mainAxisSize: MainAxisSize.min,
                                    children: [
                                      Text(
                                        [
                                          'Hai',
                                          'Ba',
                                          'Tư',
                                          'Năm',
                                          'Sáu',
                                          'Bảy',
                                          'CN',
                                        ][i],
                                        style: TextStyle(
                                          fontSize: 12,
                                          fontWeight: FontWeight.w600,
                                          color: selected
                                              ? selectedFg.withValues(
                                                  alpha: 0.85,
                                                )
                                              : scheme.onSurfaceVariant,
                                        ),
                                      ),
                                      const SizedBox(height: 4),
                                      Text(
                                        '${date.day}',
                                        style: TextStyle(
                                          fontSize: 15,
                                          fontWeight: FontWeight.w700,
                                          color: selected
                                              ? selectedFg
                                              : scheme.onSurface,
                                        ),
                                      ),
                                    ],
                                  ),
                                ),
                              ),
                            );
                          },
                        ),
                    ],
                  ),
                ),
                const SizedBox(height: 4),
                TextButton.icon(
                  onPressed: () {
                    tapHaptic();
                    setState(() => day = localDay());
                  },
                  icon: const Icon(Icons.today_rounded, size: 17),
                  label: const Text('Về hôm nay'),
                ),
              ],
            ),
          ),
          section('Lịch ngày ${day.day}/${day.month}', count: items.length),
          if (items.isEmpty)
            empty(
              'Chưa có lịch trong ngày này.',
              icon: Icons.event_available_outlined,
            ),
          for (final item in items)
            Panel(
              accent: item['kind'] == 'PERSONAL' ? sky : scheme.primary,
              onTap: item['kind'] == 'PERSONAL'
                  ? () async {
                      await open(
                        context,
                        PersonalEntry(widget.s, day, item: item),
                      );
                      if (mounted) await reload();
                    }
                  : item['kind'] == 'REPAIR_APPOINTMENT' &&
                        widget.s.role == FieldRole.technician &&
                        item['work_order_id'] is String
                  ? () async {
                      await open(
                        context,
                        WorkDetail(widget.s, item['work_order_id']),
                      );
                      if (mounted) await reload();
                    }
                  : null,
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      Expanded(
                        child: MetaRow(
                          Icons.schedule_rounded,
                          scheduleTime(item),
                          color: scheme.primary,
                          style: small.copyWith(fontWeight: FontWeight.w700),
                          top: 0,
                        ),
                      ),
                      if (item['kind'] == 'PERSONAL' ||
                          (item['kind'] == 'REPAIR_APPOINTMENT' &&
                              widget.s.role == FieldRole.technician &&
                              item['work_order_id'] is String))
                        Icon(
                          Icons.chevron_right_rounded,
                          color: scheme.onSurfaceVariant,
                        ),
                    ],
                  ),
                  const SizedBox(height: 6),
                  Text(item['title'], style: title),
                  if (item['kind'] == 'PERSONAL')
                    const MetaRow(
                      Icons.edit_calendar_outlined,
                      'Lịch cá nhân · Chạm để chỉnh sửa',
                    ),
                  if (item['kind'] == 'REPAIR_APPOINTMENT' &&
                      widget.s.role == FieldRole.technician &&
                      item['work_order_id'] is String)
                    const MetaRow(
                      Icons.build_circle_outlined,
                      'Lịch hẹn sửa chữa · Chạm để mở phiếu',
                    ),
                ],
              ),
            ),
          const SizedBox(height: 4),
          Act('Thêm lịch cá nhân', () async {
            await open(context, PersonalEntry(widget.s, day));
            if (mounted) await reload();
          }, icon: Icons.add),
        ]);
      },
    );
  }
}

String scheduleTime(Json item) {
  final start = localTime(item['starts_at']);
  final end = localTime(item['ends_at']);
  final spansDays = start != null && end != null && dayOf(start) != dayOf(end);
  return [
    clockText(item['starts_at'], date: spansDays),
    if (end != null) clockText(item['ends_at'], date: spansDays),
  ].join(' – ');
}

class PersonalEntry extends StatefulWidget {
  const PersonalEntry(this.s, this.day, {super.key, this.item});
  final OpsSession s;
  final DateTime day;
  final Json? item;
  @override
  State<PersonalEntry> createState() => _PersonalEntryState();
}

class _PersonalEntryState extends State<PersonalEntry> {
  late final name = TextEditingController(text: widget.item?['title']);
  late final start = TextEditingController(
    text: widget.item == null ? '08:00' : clockText(widget.item!['starts_at']),
  );
  late final end = TextEditingController(
    text: widget.item == null ? '09:00' : clockText(widget.item!['ends_at']),
  );
  late final fromDay = localTime(widget.item?['starts_at']) ?? widget.day;
  late final toDay = localTime(widget.item?['ends_at']) ?? fromDay;
  DateTime? parsed(String raw, DateTime day) {
    if (!RegExp(r'^([01][0-9]|2[0-3]):[0-5][0-9]$').hasMatch(raw)) return null;
    return DateTime.parse('${dayOf(day)}T$raw:00+07:00').toUtc();
  }

  @override
  void dispose() {
    name.dispose();
    start.dispose();
    end.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final item = widget.item;
    const path = '/portal/operations/my-schedule/entries';
    return Scaffold(
      appBar: AppBar(title: const Text('Lịch cá nhân')),
      body: scroll([
        Text(
          'Ngày ${fromDay.day}/${fromDay.month}/${fromDay.year}${dayOf(fromDay) == dayOf(toDay) ? '' : ' đến ${toDay.day}/${toDay.month}/${toDay.year}'} · Giờ Việt Nam',
          style: small,
        ),
        const SizedBox(height: 16),
        TextField(
          controller: name,
          decoration: const InputDecoration(labelText: 'Nội dung'),
          maxLength: 200,
        ),
        TextField(
          controller: start,
          decoration: const InputDecoration(
            labelText: 'Bắt đầu',
            hintText: '08:00',
          ),
        ),
        const SizedBox(height: 12),
        TextField(
          controller: end,
          decoration: const InputDecoration(
            labelText: 'Kết thúc',
            hintText: '09:00',
          ),
        ),
        const SizedBox(height: 16),
        Act('Lưu lịch', () async {
          final a = parsed(start.text, fromDay), b = parsed(end.text, toDay);
          if (name.text.trim().isEmpty ||
              a == null ||
              b == null ||
              !b.isAfter(a)) {
            tell(
              context,
              'Nhập nội dung và giờ kết thúc sau giờ bắt đầu, ví dụ 08:00 đến 09:00.',
            );
            return;
          }
          await widget.s.command(
            item == null ? path : '$path/${item['id']}/edit',
            {
              'title': name.text.trim(),
              'starts_at': a.toIso8601String(),
              'ends_at': b.toIso8601String(),
              if (item != null) 'expected_version': item['version'],
            },
            keyed: true,
          );
          if (context.mounted) Navigator.pop(context);
        }),
        if (item != null)
          Act('Hủy lịch', () async {
            if (!await confirm(context, 'Hủy lịch cá nhân này?', 'Hủy lịch')) {
              return;
            }
            await widget.s.command('$path/${item['id']}/cancel', {
              'expected_version': item['version'],
            }, keyed: true);
            if (context.mounted) Navigator.pop(context);
          }, secondary: true),
      ]),
    );
  }
}
