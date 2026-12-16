import 'package:material_ui/material_ui.dart';

import '../app/session.dart';
import '../app/ui.dart';

class SecurityRequests extends StatefulWidget {
  const SecurityRequests(this.s, {super.key});
  final OpsSession s;
  @override
  State<SecurityRequests> createState() => _SecurityRequestsState();
}

class _SecurityRequestsState extends State<SecurityRequests> {
  int page = 1;
  static const count = 20;
  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Yêu cầu cư dân')),
    body: LoadPane<Json>(
      key: ValueKey(page),
      updates: widget.s.hub?.events,
      load: () => widget.s.api.getJson(
        '/service-requests',
        queryParameters: {
          'department': 'SECURITY',
          'work_first': 'true',
          'page': '$page',
          'page_size': '$count',
        },
      ),
      builder: (data, reload) {
        final items = rows(data['items'])
            .where((item) => item['routing_department'] == 'SECURITY')
            .toList();
        final scheme = Theme.of(context).colorScheme;
        final more = page * count < (data['total'] as int? ?? 0);
        return scroll([
          section('Chuyển đến An ninh', count: items.length),
          if (items.isEmpty) empty('Chưa có yêu cầu nào trong trang này.'),
          for (final item in items)
            Panel(
              accent: item['routing_status'] == 'REWORK'
                  ? scheme.error
                  : item['status'] == 'IN_PROGRESS'
                  ? scheme.primary
                  : amber,
              onTap: () async {
                await open(
                  context,
                  SecurityRequestDetail(widget.s, item['id']),
                );
                if (context.mounted) await reload();
              },
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Label(
                    item['routing_status'] == 'REWORK'
                        ? 'Cần xử lý lại'
                        : statusText(item['status']),
                    tone: item['routing_status'] == 'REWORK'
                        ? LabelTone.urgent
                        : item['status'] == 'IN_PROGRESS'
                        ? LabelTone.info
                        : LabelTone.warning,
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
                  if (requestPlace(item).isNotEmpty)
                    MetaRow(
                      Icons.apartment_rounded,
                      requestPlace(item),
                      color: scheme.onSurface,
                      style: small.copyWith(fontWeight: FontWeight.w600),
                    ),
                  MetaRow(
                    Icons.flag_outlined,
                    '${item['code']} · Ưu tiên ${priorityText(item['priority']).toLowerCase()}',
                  ),
                ],
              ),
            ),
          if (page > 1 || more)
            Wrap(
              alignment: WrapAlignment.spaceBetween,
              children: [
                TextButton(
                  onPressed: page == 1 ? null : () => setState(() => page--),
                  child: const Text('Trang trước'),
                ),
                TextButton(
                  onPressed: !more ? null : () => setState(() => page++),
                  child: const Text('Trang sau'),
                ),
              ],
            ),
        ]);
      },
    ),
  );
}

String requestPlace(Json row) => [
  if (row['building_name'] != null) row['building_name'],
  if (row['unit_number'] != null) 'Căn ${row['unit_number']}',
].join(' · ');

class SecurityRequestDetail extends StatelessWidget {
  const SecurityRequestDetail(this.s, this.id, {super.key});
  final OpsSession s;
  final String id;

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Yêu cầu cư dân')),
    body: LoadPane<Json>(
      updates: s.hub?.events,
      load: () => s.api.getJson('/service-requests/$id'),
      builder: (row, reload) {
        if (row['id'] != id || row['routing_department'] != 'SECURITY') {
          return empty('Yêu cầu không còn thuộc bộ phận An ninh.');
        }
        final mine =
            row['routing_assignee_id'] == null ||
            row['routing_assignee_id'] == s.user!.accountId;
        final active = {
          'TRIAGED',
          'IN_PROGRESS',
          'WAITING_INFO',
        }.contains(row['status']);
        final start =
            row['status'] != 'WAITING_INFO' &&
            {null, 'ROUTED', 'REWORK'}.contains(row['routing_status']);
        final scheme = Theme.of(context).colorScheme;
        return scroll([
          Panel(
            accent: row['routing_status'] == 'REWORK'
                ? scheme.error
                : scheme.primary,
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Label(
                  statusText(row['status']),
                  tone: row['routing_status'] == 'REWORK'
                      ? LabelTone.urgent
                      : LabelTone.info,
                ),
                const SizedBox(height: 10),
                Text(row['title'], style: heading),
                if (requestPlace(row).isNotEmpty)
                  MetaRow(
                    Icons.apartment_rounded,
                    requestPlace(row),
                    color: scheme.onSurface,
                    style: title,
                    top: 8,
                  ),
                MetaRow(
                  Icons.flag_outlined,
                  'Ưu tiên · ${priorityText(row['priority'])}',
                ),
                if (row['sla_deadline'] != null)
                  MetaRow(
                    Icons.schedule_rounded,
                    'Hạn xử lý · ${clockText(row['sla_deadline'], date: true)}',
                  ),
                const Padding(
                  padding: EdgeInsets.symmetric(vertical: 12),
                  child: Divider(height: 1),
                ),
                Text(
                  textOf(row['description']),
                  style: const TextStyle(fontSize: 15, height: 1.5),
                ),
              ],
            ),
          ),
          for (final field in const {
            'routing_note': 'Nội dung điều phối',
            'routing_rework_reason': 'Lý do cần làm lại',
            'routing_result_summary': 'Kết quả đã gửi',
          }.entries)
            if (textOf(row[field.key]).isNotEmpty) ...[
              section(field.value),
              Panel(
                accent: field.key == 'routing_rework_reason'
                    ? scheme.error
                    : null,
                child: Text(row[field.key]),
              ),
            ],
          const SizedBox(height: 12),
          if (!mine && active)
            const Text('Yêu cầu đã được giao cho nhân sự khác.', style: small)
          else if (active && row['link_type'] != 'DUPLICATE')
            Act(start ? 'Tiếp nhận xử lý' : 'Gửi kết quả xử lý', () async {
              String? result;
              if (start) {
                if (!await confirm(
                  context,
                  'Tiếp nhận yêu cầu này?',
                  'Tiếp nhận',
                )) {
                  return;
                }
              } else {
                result = await askText(
                  context,
                  'Kết quả kiểm tra tại hiện trường',
                  'Gửi kết quả',
                );
                if (result == null) return;
              }
              if (!context.mounted) return;
              await s.command('/service-requests/$id/department-action', {
                'action': start ? 'START' : 'RESOLVE',
                'expected_version': row['version'],
                'result_summary': ?result,
              });
              if (context.mounted) await reload();
            }),
          if (row['status'] == 'RESOLVED')
            const Text(
              'Đã gửi kết quả cho bộ phận Chăm sóc khách hàng kiểm tra.',
              style: small,
            ),
        ]);
      },
    ),
  );
}
