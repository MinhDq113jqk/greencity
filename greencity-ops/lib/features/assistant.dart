import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../app/session.dart';
import '../app/ui.dart';

const _defaultTechPrompts = [
  'Xem công việc của tôi và các phiếu được giao trong ca trực',
  'Quy trình xử lý sự cố rò nước, tắc thoát sàn và khóa van khẩn cấp',
  'Quy trình an toàn điện và khóa nguồn LOTO trước khi sửa chữa',
  'Quy định chụp ảnh bằng chứng trước và sau sửa chữa để nghiệm thu',
];

const _defaultSecurityPrompts = [
  'Tổng hợp ca trực, tình hình tuần tra và sự cố an ninh trong ca',
  'Hỗ trợ soạn nội dung bàn giao ca trực an ninh hiện tại',
  'Quy trình tuần tra điểm chốt và xử lý khi bỏ lỡ khung giờ tuần tra',
  'Quy trình ứng phó khẩn cấp báo cháy, sơ tán và phối hợp PCCC',
];

String _agentLabel(String? code, bool knowledgeMode) {
  if (knowledgeMode) return 'Kho tri thức & nội quy';
  return switch (code) {
    'TECHNICAL_AGENT' => 'Trợ lý Kỹ thuật',
    'SECURITY_AGENT' => 'Trợ lý An ninh',
    'KNOWLEDGE_RAG' => 'Kho tri thức & nội quy',
    'CUSTOMER_SERVICE_AGENT' => 'Trợ lý Chăm sóc khách hàng',
    'EXECUTIVE_AGENT' => 'Trợ lý Điều hành',
    _ => 'GreenAssistant',
  };
}

class OpsAssistantTrigger extends StatelessWidget {
  const OpsAssistantTrigger(this.s, {super.key});
  final OpsSession s;
  @override
  Widget build(BuildContext context) => Material(
    color: Colors.white.withValues(alpha: 0.16),
    shape: RoundedRectangleBorder(
      borderRadius: BorderRadius.circular(999),
      side: BorderSide(color: leaf.withValues(alpha: 0.55)),
    ),
    clipBehavior: Clip.antiAlias,
    child: InkWell(
      onTap: () {
        tapHaptic();
        open(context, OpsAssistant(s));
      },
      child: const Padding(
        padding: EdgeInsets.symmetric(horizontal: 11, vertical: 6),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            ExcludeSemantics(
              child: Icon(Icons.auto_awesome_rounded, size: 15, color: leaf),
            ),
            SizedBox(width: 5),
            Text(
              'Trợ lý AI',
              style: TextStyle(
                color: Colors.white,
                fontSize: 12,
                fontWeight: FontWeight.w700,
              ),
            ),
          ],
        ),
      ),
    ),
  );
}

class _AssistantTurn {
  const _AssistantTurn({
    required this.isUser,
    required this.text,
    this.agentLabel,
    this.citations = const [],
    this.toolCards = const [],
    this.fallback = false,
  });
  final bool isUser;
  final String text;
  final String? agentLabel;
  final List<Json> citations;
  final List<Json> toolCards;
  final bool fallback;
}

class OpsAssistant extends StatefulWidget {
  const OpsAssistant(this.s, {super.key});
  final OpsSession s;
  @override
  State<OpsAssistant> createState() => _OpsAssistantState();
}

class _OpsAssistantState extends State<OpsAssistant> {
  final input = TextEditingController();
  final scroller = ScrollController();
  final turns = <_AssistantTurn>[];
  String mode = 'workflow';
  List<String> prompts = const [];
  bool loadingOptions = true;
  bool workflowEnabled = true;
  bool knowledgeEnabled = true;
  bool sending = false;
  String? error;
  String? conversationId;
  int? conversationVersion;
  OpsSession get s => widget.s;
  bool get isTech => s.role == FieldRole.technician;

  @override
  void initState() {
    super.initState();
    prompts = isTech ? _defaultTechPrompts : _defaultSecurityPrompts;
    unawaited(_loadOptions());
  }

  @override
  void dispose() {
    input.dispose();
    scroller.dispose();
    super.dispose();
  }

  Future<void> _loadOptions() async {
    final rev = s.revision;
    try {
      final data = await s.api.getJson('/portal/assistant/options');
      if (!mounted || s.revision != rev) return;
      final wf = data['workflow_enabled'] != false;
      final kn = data['knowledge_enabled'] != false;
      final domain = isTech ? 'TECHNICIAN' : 'SECURITY';
      final groups = rows(data['prompt_groups']);
      List<String> loaded = const [];
      for (final g in groups) {
        if (g['code'] == domain) {
          loaded = (g['prompts'] as List? ?? [])
              .whereType<String>()
              .take(6)
              .toList();
          break;
        }
      }
      if (loaded.isEmpty) {
        loaded = (data['suggested_prompts'] as List? ?? [])
            .whereType<String>()
            .take(6)
            .toList();
      }
      setState(() {
        workflowEnabled = wf;
        knowledgeEnabled = kn;
        if (!wf && kn) mode = 'knowledge';
        if (loaded.isNotEmpty) prompts = loaded;
        loadingOptions = false;
      });
    } catch (_) {
      if (mounted && s.revision == rev) {
        setState(() => loadingOptions = false);
      }
    }
  }

  void _resetConversation() {
    tapHaptic();
    setState(() {
      turns.clear();
      conversationId = null;
      conversationVersion = null;
      error = null;
    });
  }

  void _scrollToEnd() {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || !scroller.hasClients) return;
      scroller.animateTo(
        scroller.position.maxScrollExtent,
        duration: const Duration(milliseconds: 220),
        curve: Curves.easeOut,
      );
    });
  }

  Future<void> _send([String? preset]) async {
    final query = (preset ?? input.text).trim();
    if (query.isEmpty || sending) return;
    if (mode == 'knowledge' && query.length < 3) {
      tell(context, 'Nhập ít nhất 3 ký tự để tra cứu nội quy.');
      return;
    }
    if (preset == null) input.clear();
    FocusScope.of(context).unfocus();
    tapHaptic();
    final rev = s.revision;
    final history = turns
        .map(
          (t) => <String, dynamic>{
            'role': t.isUser ? 'user' : 'assistant',
            'content': t.text.length > 1800
                ? t.text.substring(0, 1800)
                : t.text,
          },
        )
        .toList();
    final trimmedHistory = history.length > 8
        ? history.sublist(history.length - 8)
        : history;
    setState(() {
      error = null;
      sending = true;
      turns.add(_AssistantTurn(isUser: true, text: query));
    });
    _scrollToEnd();
    try {
      if (mode == 'knowledge') {
        final data = await s.api.postJson(
          '/portal/assistant/knowledge',
          body: {'query': query},
          timeout: const Duration(seconds: 45),
        );
        if (!mounted || s.revision != rev) return;
        setState(() {
          turns.add(
            _AssistantTurn(
              isUser: false,
              text: textOf(
                data['reply'],
                'Chưa tìm thấy nội dung phù hợp trong kho tri thức.',
              ),
              agentLabel: _agentLabel(null, true),
              citations: rows(data['citations']),
              fallback: data['used_fallback'] == true,
            ),
          );
        });
      } else {
        final payload = <String, dynamic>{
          'query': query,
          'history': trimmedHistory,
          if (conversationId != null) 'conversation_id': conversationId,
          if (conversationId != null && conversationVersion != null)
            'expected_version': conversationVersion,
        };
        final data = await s.api.postJson(
          '/portal/assistant/workflow',
          body: payload,
          timeout: const Duration(seconds: 45),
        );
        if (!mounted || s.revision != rev) return;
        final eval = data['evaluation'] as Json?;
        setState(() {
          if (data['conversation_id'] is String) {
            conversationId = data['conversation_id'] as String;
          }
          if (data['conversation_version'] is int) {
            conversationVersion = data['conversation_version'] as int;
          }
          turns.add(
            _AssistantTurn(
              isUser: false,
              text: textOf(
                data['reply'],
                'Trợ lý chưa tạo được phản hồi cho yêu cầu này.',
              ),
              agentLabel: _agentLabel(data['agent_code'] as String?, false),
              citations: rows(data['citations']),
              toolCards: rows(data['tool_cards']),
              fallback: eval?['status'] == 'DETERMINISTIC_FALLBACK',
            ),
          );
        });
      }
      _scrollToEnd();
    } catch (e) {
      if (!mounted || s.revision != rev) return;
      setState(() => error = failure(e));
      _scrollToEnd();
    } finally {
      if (mounted && s.revision == rev) {
        setState(() => sending = false);
      }
    }
  }

  void _showCitation(Json citation) {
    final titleText = textOf(citation['title'], 'Tài liệu tham chiếu');
    final sectionText = textOf(citation['section']);
    final excerpt = textOf(
      citation['excerpt'] ?? citation['parent_excerpt'],
      'Không có trích đoạn chi tiết.',
    );
    showDialog<void>(
      context: context,
      builder: (c) => AlertDialog(
        title: Text(titleText),
        content: SingleChildScrollView(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            mainAxisSize: MainAxisSize.min,
            children: [
              if (sectionText.isNotEmpty) ...[
                Label(sectionText, tone: LabelTone.info),
                const SizedBox(height: 10),
              ],
              Text(excerpt, style: const TextStyle(height: 1.5)),
            ],
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(c),
            child: const Text('Đóng'),
          ),
        ],
      ),
    );
  }

  Widget _mascotBadge({double size = 34, bool thinking = false}) {
    final disableAnim = MediaQuery.disableAnimationsOf(context);
    final asset = thinking && !disableAnim ? opsMascotThinking : opsMascotStill;
    return Container(
      width: size,
      height: size,
      padding: const EdgeInsets.all(3),
      decoration: BoxDecoration(
        color: Colors.white,
        shape: BoxShape.circle,
        border: Border.all(color: leaf.withValues(alpha: 0.7), width: 1.5),
      ),
      child: ClipOval(
        child: Image.asset(
          asset,
          fit: BoxFit.cover,
          excludeFromSemantics: true,
          errorBuilder: (_, _, _) =>
              Icon(Icons.auto_awesome_rounded, size: size * 0.56, color: pine),
        ),
      ),
    );
  }

  Widget _buildTurn(_AssistantTurn turn) {
    final scheme = Theme.of(context).colorScheme;
    if (turn.isUser) {
      return Align(
        alignment: Alignment.centerRight,
        child: Container(
          constraints: const BoxConstraints(maxWidth: 320),
          margin: const EdgeInsets.only(bottom: 12, left: 32),
          padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 11),
          decoration: BoxDecoration(
            color: scheme.primary,
            borderRadius: const BorderRadius.only(
              topLeft: Radius.circular(18),
              topRight: Radius.circular(18),
              bottomLeft: Radius.circular(18),
              bottomRight: Radius.circular(6),
            ),
          ),
          child: Text(
            turn.text,
            style: TextStyle(
              color: scheme.onPrimary,
              fontSize: 15,
              height: 1.42,
              fontWeight: FontWeight.w500,
            ),
          ),
        ),
      );
    }
    return Panel(
      accent: scheme.primary,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              _mascotBadge(size: 30),
              const SizedBox(width: 8),
              Expanded(
                child: Text(
                  turn.agentLabel ?? 'GreenAssistant',
                  style: small.copyWith(
                    fontWeight: FontWeight.w700,
                    color: scheme.primary,
                  ),
                ),
              ),
              if (turn.fallback)
                const Label('Tổng hợp quy tắc', tone: LabelTone.neutral),
            ],
          ),
          const SizedBox(height: 10),
          Text(turn.text, style: const TextStyle(fontSize: 15, height: 1.5)),
          for (final card in turn.toolCards) ...[
            const SizedBox(height: 10),
            Container(
              width: double.infinity,
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(
                color: scheme.surfaceContainerHighest.withValues(alpha: 0.7),
                borderRadius: BorderRadius.circular(12),
                border: Border.all(color: scheme.outlineVariant),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    textOf(card['title'], 'Dữ liệu tra cứu'),
                    style: small.copyWith(
                      fontWeight: FontWeight.w700,
                      color: scheme.onSurface,
                    ),
                  ),
                  if (textOf(card['summary']).isNotEmpty) ...[
                    const SizedBox(height: 4),
                    Text(
                      textOf(card['summary']),
                      style: small.copyWith(color: scheme.onSurfaceVariant),
                    ),
                  ],
                  for (final item in rows(card['items']).take(5))
                    Padding(
                      padding: const EdgeInsets.only(top: 5),
                      child: MetaRow(
                        Icons.subdirectory_arrow_right_rounded,
                        [
                          if (textOf(item['code']).isNotEmpty)
                            textOf(item['code']),
                          if (textOf(
                            item['title'] ?? item['name'] ?? item['label'],
                          ).isNotEmpty)
                            textOf(
                              item['title'] ?? item['name'] ?? item['label'],
                            ),
                          if (textOf(item['status']).isNotEmpty)
                            statusText(item['status']),
                        ].join(' · '),
                        top: 0,
                      ),
                    ),
                ],
              ),
            ),
          ],
          if (turn.citations.isNotEmpty) ...[
            const SizedBox(height: 10),
            Wrap(
              spacing: 6,
              runSpacing: 6,
              children: [
                for (final c in turn.citations)
                  ActionChip(
                    avatar: Icon(
                      Icons.menu_book_outlined,
                      size: 16,
                      color: scheme.primary,
                    ),
                    label: Text(
                      textOf(c['title'], 'Nguồn tham khảo'),
                      overflow: TextOverflow.ellipsis,
                    ),
                    onPressed: () {
                      tapHaptic();
                      _showCitation(c);
                    },
                  ),
              ],
            ),
          ],
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Scaffold(
      appBar: AppBar(
        title: const Text('Trợ lý AI hiện trường'),
        actions: [
          if (turns.isNotEmpty)
            IconButton(
              tooltip: 'Cuộc trò chuyện mới',
              onPressed: sending ? null : _resetConversation,
              icon: const Icon(Icons.refresh_rounded),
            ),
        ],
      ),
      body: Column(
        children: [
          if (workflowEnabled || knowledgeEnabled)
            Container(
              width: double.infinity,
              padding: const EdgeInsets.fromLTRB(16, 4, 16, 10),
              decoration: BoxDecoration(
                color: Theme.of(context).scaffoldBackgroundColor,
                border: Border(
                  bottom: BorderSide(color: scheme.outlineVariant),
                ),
              ),
              child: Wrap(
                spacing: 8,
                runSpacing: 6,
                children: [
                  if (workflowEnabled)
                    OpsChip(
                      label: 'Trợ lý đa bước',
                      selected: mode == 'workflow',
                      onSelected: sending
                          ? null
                          : (_) => setState(() => mode = 'workflow'),
                    ),
                  if (knowledgeEnabled)
                    OpsChip(
                      label: 'Hỏi nội quy',
                      selected: mode == 'knowledge',
                      onSelected: sending
                          ? null
                          : (_) => setState(() => mode = 'knowledge'),
                    ),
                ],
              ),
            ),
          Expanded(
            child: ListView(
              controller: scroller,
              padding: gutter,
              children: [
                District(
                  image: isTech ? opsTechnicianBackdrop : opsSecurityBackdrop,
                  inset: const EdgeInsets.fromLTRB(18, 16, 18, 16),
                  child: Row(
                    crossAxisAlignment: CrossAxisAlignment.center,
                    children: [
                      _mascotBadge(size: 52),
                      const SizedBox(width: 14),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              isTech ? 'TRỢ LÝ KỸ THUẬT' : 'TRỢ LÝ AN NINH',
                              style: const TextStyle(
                                color: leaf,
                                fontSize: 12,
                                fontWeight: FontWeight.w700,
                                letterSpacing: 1.3,
                              ),
                            ),
                            const SizedBox(height: 4),
                            Text(
                              'GreenAssistant',
                              style: heading.copyWith(
                                color: Colors.white,
                                fontSize: 22,
                              ),
                            ),
                            const SizedBox(height: 4),
                            Text(
                              isTech
                                  ? 'Hỏi phiếu công việc, thiết bị, an toàn kỹ thuật và quy trình.'
                                  : 'Hỏi ca trực, tuần tra, gợi ý bàn giao ca và quy trình an ninh.',
                              style: small.copyWith(
                                color: Colors.white.withValues(alpha: 0.9),
                              ),
                            ),
                          ],
                        ),
                      ),
                    ],
                  ),
                ),
                if (turns.isEmpty) ...[
                  section('Gợi ý câu hỏi nhanh', count: prompts.length),
                  if (loadingOptions)
                    const Padding(
                      padding: EdgeInsets.only(bottom: 10),
                      child: LinearProgressIndicator(),
                    ),
                  for (final prompt in prompts)
                    Panel(
                      onTap: sending ? null : () => _send(prompt),
                      padding: const EdgeInsets.symmetric(
                        horizontal: 14,
                        vertical: 12,
                      ),
                      child: Row(
                        children: [
                          IconBadge(
                            Icons.auto_awesome_outlined,
                            color: scheme.primary,
                            size: 36,
                          ),
                          const SizedBox(width: 12),
                          Expanded(
                            child: Text(
                              prompt,
                              style: small.copyWith(
                                fontSize: 14,
                                fontWeight: FontWeight.w600,
                                color: scheme.onSurface,
                              ),
                            ),
                          ),
                          const SizedBox(width: 6),
                          Icon(
                            Icons.north_east_rounded,
                            size: 18,
                            color: scheme.primary,
                          ),
                        ],
                      ),
                    ),
                ] else ...[
                  const SizedBox(height: 14),
                  for (final turn in turns) _buildTurn(turn),
                ],
                if (sending)
                  Panel(
                    accent: scheme.primary,
                    child: Row(
                      children: [
                        _mascotBadge(size: 38, thinking: true),
                        const SizedBox(width: 12),
                        Expanded(
                          child: Text(
                            mode == 'knowledge'
                                ? 'Đang tra cứu quy trình và nội quy...'
                                : 'Đang phân tích dữ liệu hiện trường...',
                            style: small.copyWith(
                              color: scheme.onSurfaceVariant,
                              fontWeight: FontWeight.w600,
                            ),
                          ),
                        ),
                      ],
                    ),
                  ),
                if (error != null)
                  Container(
                    margin: const EdgeInsets.only(bottom: 12),
                    padding: const EdgeInsets.all(12),
                    decoration: BoxDecoration(
                      color: scheme.errorContainer,
                      borderRadius: BorderRadius.circular(12),
                    ),
                    child: MetaRow(
                      Icons.error_outline_rounded,
                      error!,
                      color: scheme.onErrorContainer,
                      style: small.copyWith(fontWeight: FontWeight.w600),
                      top: 0,
                    ),
                  ),
              ],
            ),
          ),
          StickyActionBar(
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.end,
              children: [
                Expanded(
                  child: TextField(
                    controller: input,
                    minLines: 1,
                    maxLines: 4,
                    maxLength: mode == 'knowledge' ? 1000 : 2000,
                    readOnly: sending,
                    textInputAction: TextInputAction.send,
                    onSubmitted: (_) => _send(),
                    onChanged: (_) => setState(() {}),
                    decoration: InputDecoration(
                      hintText: mode == 'knowledge'
                          ? 'Hỏi quy trình, nội quy tòa nhà...'
                          : 'Nhập câu hỏi hiện trường...',
                      counterText: '',
                    ),
                  ),
                ),
                const SizedBox(width: 8),
                SizedBox(
                  width: 52,
                  height: 52,
                  child: FilledButton(
                    style: FilledButton.styleFrom(padding: EdgeInsets.zero),
                    onPressed: sending || input.text.trim().isEmpty
                        ? null
                        : _send,
                    child: const Icon(Icons.send_rounded),
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}
