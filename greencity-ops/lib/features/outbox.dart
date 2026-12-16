import 'package:material_ui/material_ui.dart';

import '../app/session.dart';
import '../app/ui.dart';
import 'evidence.dart' show phaseNames;
import 'reports.dart' show NewReport;

bool isStaleLocalItem(OpsSession s, Object? iso) {
  final saved = DateTime.tryParse(textOf(iso));
  if (saved == null) return false;
  return s.clock().toUtc().difference(saved.toUtc()) >= const Duration(days: 7);
}

class Outbox extends StatelessWidget {
  const Outbox(this.s, {super.key});
  final OpsSession s;

  @override
  Widget build(BuildContext context) {
    final queue = FieldQueue(s);
    return Scaffold(
      appBar: AppBar(title: const Text('Đồng bộ và bản nháp')),
      body: SafeArea(
        child: ListenableBuilder(
          listenable: queue,
          builder: (context, _) {
            final items = queue.photos;
            final drafts = queue.drafts;
            final logs = queue.patrol;
            final sending = queue.syncing || items.any(queue.isSending);
            if (!queue.ready && queue.loadError == null) {
              return const Center(child: CircularProgressIndicator());
            }
            final scheme = Theme.of(context).colorScheme;
            return scroll([
              if (queue.loadError != null) ...[
                empty(queue.loadError!, icon: Icons.lock_outline),
                Act('Đọc lại dữ liệu', queue.start),
              ],
              if (queue.ready) ...[
                District(
                  inset: const EdgeInsets.fromLTRB(18, 16, 18, 16),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        sending
                            ? 'Đang kiểm tra và gửi ảnh'
                            : queue.count == 0
                            ? 'Đã cập nhật'
                            : 'Trên thiết bị này',
                        style: heading.copyWith(color: Colors.white),
                      ),
                      const SizedBox(height: 8),
                      Text(
                        '${items.length} ảnh chờ gửi  ·  ${drafts.length} bản nháp'
                        '${logs.isEmpty ? '' : '  ·  ${logs.length} nhật ký chờ gửi'}',
                        style: TextStyle(
                          color: Colors.white.withValues(alpha: 0.9),
                        ),
                      ),
                    ],
                  ),
                ),
                if (logs.isNotEmpty) ...[
                  section('Nhật ký tuần tra chờ gửi', count: logs.length),
                  for (final log in logs)
                    Panel(
                      accent: isStaleLocalItem(s, log['time'])
                          ? scheme.error
                          : amber,
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          if (isStaleLocalItem(s, log['time'])) ...[
                            const Align(
                              alignment: Alignment.centerLeft,
                              child: Label(
                                'Quá 7 ngày · Cần gửi hoặc xóa',
                                urgent: true,
                              ),
                            ),
                            const SizedBox(height: 8),
                          ],
                          Text(
                            log['body']['event_type'] == 'NOTE'
                                ? 'Ghi chú tuần tra'
                                : 'Xác nhận có mặt',
                            style: title,
                          ),
                          MetaRow(
                            Icons.schedule_rounded,
                            clockText(log['time'], date: true),
                          ),
                          if (log['body']['note'] != null)
                            Padding(
                              padding: const EdgeInsets.only(top: 6),
                              child: Text(log['body']['note']),
                            ),
                          const SizedBox(height: 12),
                          Act(
                            'Gửi lại nhật ký',
                            queue.sendingPatrol(log)
                                ? null
                                : () => queue.retryPatrol(log),
                            icon: Icons.cloud_upload_outlined,
                          ),
                          const SizedBox(height: 8),
                          Act(
                            'Bỏ bản lưu',
                            queue.sendingPatrol(log)
                                ? null
                                : () async {
                                    if (await confirm(
                                      context,
                                      'Bỏ nhật ký trên thiết bị?',
                                      'Bỏ bản lưu',
                                      notice:
                                          'Nhật ký đã gửi thành công vẫn còn trên máy chủ.',
                                    )) {
                                      await queue.discardPatrol(log);
                                    }
                                  },
                            secondary: true,
                            icon: Icons.delete_outline,
                          ),
                        ],
                      ),
                    ),
                ],
                if (drafts.isNotEmpty) ...[
                  section('Bản nháp của tôi', count: drafts.length),
                  const Text(
                    'Chỉ gửi báo cáo khi bạn mở bản nháp và xác nhận.',
                    style: small,
                  ),
                  const SizedBox(height: 12),
                  for (final draft in drafts)
                    Panel(
                      accent: isStaleLocalItem(s, draft['saved'])
                          ? scheme.error
                          : amber,
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          if (isStaleLocalItem(s, draft['saved'])) ...[
                            const Align(
                              alignment: Alignment.centerLeft,
                              child: Label(
                                'Quá 7 ngày · Cần gửi hoặc xóa',
                                urgent: true,
                              ),
                            ),
                            const SizedBox(height: 8),
                          ],
                          Align(
                            alignment: Alignment.centerLeft,
                            child: Label(
                              draft['slot'] == 'violation'
                                  ? 'Biên bản vi phạm'
                                  : 'Báo cáo sự cố',
                              tone: LabelTone.info,
                            ),
                          ),
                          const SizedBox(height: 8),
                          Text(
                            textOf(draft['title'], 'Chưa nhập tiêu đề'),
                            style: title,
                          ),
                          if (draft['point'] != null)
                            MetaRow(Icons.place_outlined, draft['point']),
                          MetaRow(
                            Icons.schedule_rounded,
                            'Đã lưu ${clockText(draft['saved'], date: true)}',
                          ),
                          if (draft['payload'] != null)
                            MetaRow(
                              Icons.warning_amber_rounded,
                              'Đã thử gửi. Kiểm tra kết quả trên máy chủ trước khi sửa nội dung.',
                              color: scheme.error,
                            ),
                          const SizedBox(height: 12),
                          Act('Tiếp tục soạn', () async {
                            await open(
                              context,
                              NewReport(
                                s,
                                window: draft['slot'] == 'violation'
                                    ? null
                                    : {
                                        'id': draft['slot'],
                                        'patrol_point_name': draft['point'],
                                      },
                              ),
                            );
                          }, icon: Icons.edit_outlined),
                          const SizedBox(height: 8),
                          Act(
                            'Xóa bản nháp',
                            () async {
                              if (await confirm(
                                    context,
                                    'Xóa bản nháp trên thiết bị?',
                                    'Xóa bản nháp',
                                    notice:
                                        'Nội dung chưa gửi sẽ mất. Thao tác này không thu hồi báo cáo đã được máy chủ ghi nhận.',
                                  ) &&
                                  context.mounted) {
                                await queue.deleteDraft(
                                  draft['slot'],
                                  draft['key'],
                                );
                              }
                            },
                            icon: Icons.delete_outline,
                            secondary: true,
                          ),
                        ],
                      ),
                    ),
                ],
                section('${items.length} ảnh chưa xác nhận'),
                if (items.isEmpty)
                  empty(
                    'Không có ảnh chờ gửi.',
                    icon: Icons.cloud_done_outlined,
                  )
                else ...[
                  const Text(
                    'Khi ứng dụng đang mở, ảnh sẽ được thử gửi lại nếu kết nối gián đoạn. Ảnh cần kiểm tra sẽ chờ bạn xử lý.',
                    style: small,
                  ),
                  const SizedBox(height: 12),
                  if (items.any((e) => e['blocked'] != true))
                    Act(
                      'Gửi các ảnh đang chờ',
                      sending ? null : () => queue.synchronize(),
                      icon: Icons.cloud_upload_outlined,
                    ),
                  const SizedBox(height: 12),
                ],
                for (final item in items)
                  Panel(
                    accent:
                        item['blocked'] == true ||
                            isStaleLocalItem(s, item['created'])
                        ? scheme.error
                        : amber,
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        Wrap(
                          spacing: 6,
                          runSpacing: 6,
                          children: [
                            Label(
                              queue.isSending(item)
                                  ? 'Đang gửi'
                                  : item['blocked'] == true
                                  ? 'Cần kiểm tra'
                                  : 'Chờ đồng bộ',
                              tone: item['blocked'] == true
                                  ? LabelTone.urgent
                                  : queue.isSending(item)
                                  ? LabelTone.info
                                  : LabelTone.warning,
                            ),
                            if (isStaleLocalItem(s, item['created']))
                              const Label(
                                'Quá 7 ngày · Cần gửi hoặc xóa',
                                urgent: true,
                              ),
                          ],
                        ),
                        const SizedBox(height: 10),
                        Text(
                          item['restricted'] == true
                              ? 'Ảnh hiện trường'
                              : item['label'],
                          style: title,
                        ),
                        MetaRow(
                          Icons.photo_camera_outlined,
                          '${phaseNames[item['stage']] ?? 'Ảnh hiện trường'} · ${clockText(item['created'], date: true)}',
                        ),
                        if (item['message'] != null)
                          MetaRow(
                            Icons.info_outline_rounded,
                            item['message'],
                            color: item['blocked'] == true
                                ? scheme.error
                                : null,
                          ),
                        if (item['next'] != null)
                          MetaRow(
                            Icons.schedule_rounded,
                            'Thử lại từ ${clockText(item['next'], date: true)}',
                          ),
                        const SizedBox(height: 12),
                        Act(
                          'Kiểm tra và gửi lại',
                          sending ? null : () => queue.send(item),
                          secondary: true,
                          icon: Icons.refresh_rounded,
                        ),
                        const SizedBox(height: 8),
                        Act(
                          'Xóa ảnh khỏi thiết bị',
                          sending
                              ? null
                              : () async {
                                  if (await confirm(
                                        context,
                                        'Xóa ảnh chờ gửi khỏi thiết bị?',
                                        'Xóa ảnh',
                                        notice:
                                            'Ảnh chưa gửi sẽ mất. Ảnh máy chủ đã nhận vẫn được giữ lại.',
                                      ) &&
                                      context.mounted) {
                                    await queue.remove(item);
                                  }
                                },
                          secondary: true,
                          icon: Icons.delete_outline,
                        ),
                      ],
                    ),
                  ),
              ],
            ]);
          },
        ),
      ),
    );
  }
}
