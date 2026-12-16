import 'package:material_ui/material_ui.dart';

import '../app/session.dart';
import '../app/ui.dart';

class SecurityHandoff extends StatefulWidget {
  const SecurityHandoff(
    this.session,
    this.shift,
    this.receiver, {
    super.key,
    required this.draftsEnabled,
  });
  final OpsSession session;
  final Json shift, receiver;
  final bool draftsEnabled;

  @override
  State<SecurityHandoff> createState() => _SecurityHandoffState();
}

class _SecurityHandoffState extends State<SecurityHandoff> {
  final summary = TextEditingController();
  late final revision = widget.session.revision;
  bool generating = false, sending = false;
  Json? draft;
  String? error;

  @override
  void dispose() {
    summary.dispose();
    super.dispose();
  }

  Future<void> suggest() async {
    if (generating || sending) return;
    final shift = widget.shift;
    setState(() {
      generating = true;
      error = null;
      draft = null;
    });
    try {
      widget.session.check(revision);
      final result = await widget.session.command(
        '/ai/security/shift-handoff-summary',
        {'shift_id': shift['id'], 'expected_version': shift['version']},
      );
      if (!mounted) return;
      widget.session.check(revision);
      final text = textOf(result['summary']);
      if (result['shift_id'] != shift['id'] ||
          result['shift_version'] != shift['version'] ||
          text.length < 3 ||
          text.length > 4000) {
        setState(
          () => error = 'Gợi ý không khớp với ca hiện tại. Hãy tải lại ca hoặc tự nhập nội dung.',
        );
        return;
      }
      setState(() => draft = result);
    } catch (e) {
      if (mounted) {
        setState(
          () =>
              error = '${failure(e)} Bạn vẫn có thể tự nhập nội dung bàn giao.',
        );
      }
    } finally {
      if (mounted) setState(() => generating = false);
    }
  }

  Future<void> send() async {
    final text = summary.text.trim();
    if (sending || generating || text.length < 3 || text.length > 4000) return;
    if (!await confirm(
          context,
          'Gửi bàn giao cho ${widget.receiver['full_name']}?',
          'Xác nhận gửi',
          notice: text,
        ) ||
        !mounted) {
      return;
    }
    setState(() => sending = true);
    try {
      widget.session.check(revision);
      await widget.session.command(
        '/security/shifts/${widget.shift['id']}/handoffs',
        {'received_by_id': widget.receiver['id'], 'summary': text},
        keyed: true,
      );
      widget.session.check(revision);
      if (mounted) Navigator.pop(context, true);
    } finally {
      if (mounted) setState(() => sending = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    const groups = {
      'patrol': 'Lượt tuần tra',
      'visitor': 'Lượt khách',
      'incident': 'Sự cố chưa đóng',
    };
    final scheme = Theme.of(context).colorScheme;
    return PopScope(
      canPop: !sending,
      child: Scaffold(
        appBar: AppBar(title: const Text('Bàn giao ca')),
        body: SafeArea(
          child: Column(
            children: [
              Expanded(
                child: scroll([
                  Panel(
                    accent: scheme.primary,
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          'Người nhận · ${widget.receiver['full_name']}',
                          style: heading,
                        ),
                        MetaRow(
                          Icons.schedule_rounded,
                          '${clockText(widget.shift['scheduled_start_at'], date: true)} – ${clockText(widget.shift['scheduled_end_at'], date: true)}',
                        ),
                      ],
                    ),
                  ),
                  const SizedBox(height: 6),
                  if (widget.draftsEnabled) ...[
                    Act(
                      generating
                          ? 'Đang tổng hợp ca trực'
                          : 'Tạo gợi ý bàn giao',
                      generating || sending ? null : suggest,
                      icon: Icons.auto_awesome_outlined,
                      secondary: true,
                    ),
                    if (error != null)
                      Container(
                        margin: const EdgeInsets.only(top: 10),
                        padding: const EdgeInsets.all(12),
                        decoration: BoxDecoration(
                          color: scheme.errorContainer,
                          borderRadius: BorderRadius.circular(12),
                        ),
                        child: MetaRow(
                          Icons.error_outline_rounded,
                          error!,
                          color: scheme.onErrorContainer,
                          top: 0,
                        ),
                      ),
                    if (draft != null) ...[
                      const SizedBox(height: 12),
                      Panel(
                        accent: scheme.primary,
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.stretch,
                          children: [
                            Text(
                              'Gợi ý lúc ${clockText(draft!['as_of'], date: true)}',
                              style: title,
                            ),
                            if (draft!['mode'] == 'RULES')
                              const Text('Tổng hợp theo mẫu', style: small),
                            const SizedBox(height: 8),
                            Text(draft!['summary']),
                            for (final group in rows(draft!['sources']))
                              if (groups.containsKey(group['kind']) &&
                                  (group['count'] as int) > 0)
                                ExpansionTile(
                                  tilePadding: EdgeInsets.zero,
                                  title: Text(
                                    '${groups[group['kind']]} · ${group['count']}',
                                  ),
                                  children: [
                                    for (final source in rows(group['items']))
                                      ListTile(
                                        contentPadding: EdgeInsets.zero,
                                        title: Text(source['reference']),
                                        subtitle: Text(
                                          clockText(
                                            source['occurred_at'],
                                            date: true,
                                          ),
                                        ),
                                      ),
                                    if (rows(group['items']).length <
                                        group['count'])
                                      const Text(
                                        'Chỉ hiển thị một phần bản ghi nguồn.',
                                        style: small,
                                      ),
                                  ],
                                ),
                            const SizedBox(height: 10),
                            Act(
                              'Dùng gợi ý',
                              sending || summary.text.isNotEmpty
                                  ? null
                                  : () async {
                                      setState(
                                        () => summary.text = draft!['summary'],
                                      );
                                    },
                              secondary: true,
                              icon: Icons.content_paste_go_rounded,
                            ),
                            if (summary.text.isNotEmpty)
                              const Padding(
                                padding: EdgeInsets.only(top: 8),
                                child: Text(
                                  'Để giữ nội dung đang soạn, chỉ chèn gợi ý khi ô bàn giao trống.',
                                  style: small,
                                ),
                              ),
                          ],
                        ),
                      ),
                    ],
                    const SizedBox(height: 14),
                  ],
                  TextField(
                    controller: summary,
                    minLines: 4,
                    maxLines: 10,
                    maxLength: 4000,
                    readOnly: sending,
                    decoration: const InputDecoration(
                      labelText: 'Nội dung bàn giao',
                      alignLabelWithHint: true,
                    ),
                    onChanged: (_) => setState(() {}),
                  ),
                ]),
              ),
              StickyActionBar(
                child: Act(
                  'Gửi bàn giao',
                  sending || generating || summary.text.trim().length < 3
                      ? null
                      : send,
                  icon: Icons.send_outlined,
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
