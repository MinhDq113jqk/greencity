import 'dart:async';

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../../app/theme/app_theme.dart';
import '../../core/auth/session_controller.dart';
import '../../core/i18n/app_strings.dart';
import '../../core/storage/local_stores.dart';
import '../../core/widgets/brand_widgets.dart';
import '../../core/widgets/status_widgets.dart';
import '../commercial/commercial_controller.dart';
import '../commercial/commercial_screen.dart';
import '../service_requests/service_requests_screen.dart';
import '../support_chat/support_chat_screen.dart';
import 'assistant_controller.dart';
import 'assistant_models.dart';
import 'translation_controller.dart';

class GreenAssistantScreen extends StatefulWidget {
  const GreenAssistantScreen({
    super.key,
    required this.onOpenLinkedServiceRequest,
  });

  final ValueChanged<String> onOpenLinkedServiceRequest;

  @override
  State<GreenAssistantScreen> createState() => _GreenAssistantScreenState();
}

class _GreenAssistantScreenState extends State<GreenAssistantScreen>
    with SingleTickerProviderStateMixin {
  late final TabController _tabController;
  final TextEditingController _chatInput = TextEditingController();
  final TextEditingController _knowledgeInput = TextEditingController();
  final TextEditingController _draftInput = TextEditingController();
  String _previewTargetLang = 'en';
  bool _showDraftOriginal = false;
  bool _isTyping = false;
  bool _wasBusy = false;
  int _welcomeSignal = 0;
  int _celebrateSignal = 0;

  @override
  void initState() {
    super.initState();
    _tabController = TabController(length: 3, vsync: this);
    _chatInput.addListener(_onChatDraftChanged);
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) {
        return;
      }
      final unit = context.read<SessionController>().activeUnit;
      unawaited(
        context.read<AssistantController>().initialize(unitId: unit?.unitId),
      );
      unawaited(context.read<TranslationController>().loadOptions());
    });
  }

  void _onChatDraftChanged() {
    final typingNow = _chatInput.text.trim().isNotEmpty;
    if (typingNow != _isTyping && mounted) {
      setState(() => _isTyping = typingNow);
    }
  }

  @override
  void dispose() {
    _chatInput.removeListener(_onChatDraftChanged);
    _tabController.dispose();
    _chatInput.dispose();
    _knowledgeInput.dispose();
    _draftInput.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final session = context.watch<SessionController>();
    final assistant = context.watch<AssistantController>();
    final translation = context.watch<TranslationController>();
    final prefs = context.watch<DisplayPreferencesController>();
    final strings = AppStrings(prefs.language);
    final unit = session.activeUnit;
    final busyNow = assistant.sending || assistant.resumingCheckpoint;
    if (_wasBusy && !busyNow && assistant.lastError == null && assistant.turns.isNotEmpty) {
      _celebrateSignal += 1;
    }
    _wasBusy = busyNow;

    return Scaffold(
      appBar: AppBar(
        title: Row(
          children: <Widget>[
            GreenMascotView(
              thinking: busyNow,
              listening: _isTyping,
              playWelcome: true,
              welcomeSignal: _welcomeSignal,
              celebrateSignal: _celebrateSignal,
              size: 36,
              isEnglish: strings.isEnglish,
            ),
            const SizedBox(width: 10),
            Expanded(
              child: Text(
                strings.supportAssistantTitle,
                overflow: TextOverflow.ellipsis,
              ),
            ),
          ],
        ),
        actions: <Widget>[
          IconButton(
            tooltip: strings.assistantNewConversation,
            onPressed: assistant.sending
                ? null
                : () {
                    BrandHaptics.selection();
                    setState(() => _welcomeSignal += 1);
                    assistant.startNewConversation();
                  },
            icon: const Icon(Icons.add_comment_outlined),
          ),
        ],
        bottom: TabBar(
          controller: _tabController,
          tabs: <Tab>[
            Tab(text: strings.assistantTabChat),
            Tab(text: strings.assistantTabKnowledge),
            Tab(text: strings.assistantTabTranslate),
          ],
        ),
      ),
      body: Column(
        children: <Widget>[
          if (assistant.lastError != null)
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 12, 16, 0),
              child: ErrorBannerWithCorrelation(
                error: assistant.lastError!,
                strings: strings,
                onDismiss: assistant.clearError,
              ),
            ),
          if (translation.lastError != null)
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 12, 16, 0),
              child: ErrorBannerWithCorrelation(
                error: translation.lastError!,
                strings: strings,
                onDismiss: translation.clearError,
              ),
            ),
          Expanded(
            child: TabBarView(
              controller: _tabController,
              children: <Widget>[
                _buildChatTab(
                  context,
                  assistant,
                  strings,
                  unit?.unitId,
                ),
                _buildKnowledgeTab(
                  context,
                  assistant,
                  strings,
                  unit?.unitId,
                ),
                _buildDraftTranslateTab(
                  context,
                  translation,
                  strings,
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildChatTab(
    BuildContext context,
    AssistantController assistant,
    AppStrings strings,
    String? unitId,
  ) {
    final theme = Theme.of(context);
    final brand = BrandPalette.of(context);
    final checkpoint = assistant.activeCheckpoint;
    final busyNow = assistant.sending || assistant.resumingCheckpoint;
    final suggestions = strings.isEnglish
        ? const <String>[
            'Check my utility balance',
            'Report a hallway light issue',
            'Pool hours & building rules',
          ]
        : const <String>[
            'Kiểm tra công nợ căn hộ',
            'Báo sự cố đèn hành lang',
            'Giờ mở cửa hồ bơi & nội quy',
          ];

    return Column(
      children: <Widget>[
        if (assistant.loadingOptions) const LinearProgressIndicator(),
        if (assistant.activeSteps.isNotEmpty)
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 10, 16, 0),
            child: Wrap(
              spacing: 6,
              runSpacing: 6,
              children: assistant.activeSteps
                  .map(
                    (step) => Chip(
                      avatar: step.status == 'completed'
                          ? Icon(
                              Icons.check_circle_outline,
                              size: 16,
                              color: brand.canopy,
                            )
                          : const SizedBox(
                              width: 14,
                              height: 14,
                              child: CircularProgressIndicator(strokeWidth: 2),
                            ),
                      label: Text(step.label),
                      visualDensity: VisualDensity.compact,
                    ),
                  )
                  .toList(growable: false),
            ),
          ),
        Expanded(
          child: assistant.turns.isEmpty
              ? ListView(
                  padding: const EdgeInsets.fromLTRB(20, 24, 20, 20),
                  children: <Widget>[
                    Center(
                      child: GreenMascotView(
                        thinking: busyNow,
                        listening: _isTyping,
                        playWelcome: true,
                        welcomeSignal: _welcomeSignal,
                        celebrateSignal: _celebrateSignal,
                        size: 132,
                        showStatusChip: true,
                        isEnglish: strings.isEnglish,
                      ),
                    ),
                    const SizedBox(height: 14),
                    Text(
                      strings.supportAssistantTitle,
                      textAlign: TextAlign.center,
                      style: theme.textTheme.titleLarge?.copyWith(
                        fontWeight: FontWeight.w800,
                      ),
                    ),
                    const SizedBox(height: 6),
                    Text(
                      strings.supportAssistantSubtitle,
                      textAlign: TextAlign.center,
                      style: theme.textTheme.bodyMedium?.copyWith(
                        color: theme.colorScheme.onSurfaceVariant,
                      ),
                    ),
                    const SizedBox(height: 18),
                    Wrap(
                      alignment: WrapAlignment.center,
                      spacing: 8,
                      runSpacing: 8,
                      children: suggestions
                          .map(
                            (prompt) => ActionChip(
                              avatar: Icon(
                                Icons.auto_awesome,
                                size: 16,
                                color: brand.emerald,
                              ),
                              label: Text(prompt),
                              onPressed: assistant.sending
                                  ? null
                                  : () {
                                      _chatInput.text = prompt;
                                      _submitChat(assistant, unitId);
                                    },
                            ),
                          )
                          .toList(growable: false),
                    ),
                  ],
                )
              : ListView.builder(
                  padding: const EdgeInsets.all(16),
                  itemCount: assistant.turns.length +
                      (checkpoint != null && checkpoint.isAwaitingApproval
                          ? 1
                          : 0),
                  itemBuilder: (context, index) {
                    if (index == assistant.turns.length && checkpoint != null) {
                      return _CheckpointApprovalCard(
                        checkpoint: checkpoint,
                        assistant: assistant,
                        strings: strings,
                        defaultUnitId: unitId,
                      );
                    }
                    final turn = assistant.turns[index];
                    final isUser = turn.role == 'user';
                    return Align(
                      alignment: isUser
                          ? Alignment.centerRight
                          : Alignment.centerLeft,
                      child: Container(
                        margin: const EdgeInsets.only(bottom: 12),
                        padding: const EdgeInsets.all(14),
                        constraints: const BoxConstraints(maxWidth: 340),
                        decoration: BoxDecoration(
                          color: isUser
                              ? theme.colorScheme.primaryContainer
                              : brand.surfaceElevated,
                          border: isUser
                              ? null
                              : Border.all(color: brand.cardBorder),
                          borderRadius: BorderRadius.only(
                            topLeft: const Radius.circular(18),
                            topRight: const Radius.circular(18),
                            bottomLeft: Radius.circular(isUser ? 18 : 4),
                            bottomRight: Radius.circular(isUser ? 4 : 18),
                          ),
                          boxShadow: <BoxShadow>[
                            BoxShadow(
                              color: brand.subtleShadow,
                              blurRadius: 8,
                              offset: const Offset(0, 2),
                            ),
                          ],
                        ),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: <Widget>[
                            if (turn.content.isNotEmpty)
                              SelectableText(turn.content)
                            else if (turn.isStreaming)
                              Text(strings.assistantStreamingLabel),
                            if (turn.toolCards.isNotEmpty) ...<Widget>[
                              const SizedBox(height: 8),
                              ...turn.toolCards.map(
                                (card) => Container(
                                  width: double.infinity,
                                  margin: const EdgeInsets.only(bottom: 6),
                                  padding: const EdgeInsets.all(8),
                                  decoration: BoxDecoration(
                                    color: theme.colorScheme.surface,
                                    borderRadius: BorderRadius.circular(8),
                                  ),
                                  child: Column(
                                    crossAxisAlignment:
                                        CrossAxisAlignment.start,
                                    children: <Widget>[
                                      Text(
                                        card.title,
                                        style: theme.textTheme.labelLarge,
                                      ),
                                      Text(
                                        card.summary,
                                        style: theme.textTheme.bodySmall,
                                      ),
                                    ],
                                  ),
                                ),
                              ),
                            ],
                            if (turn.citations.isNotEmpty) ...<Widget>[
                              const SizedBox(height: 8),
                              Text(
                                strings.assistantCitationsTitle,
                                style: theme.textTheme.labelMedium,
                              ),
                              const SizedBox(height: 4),
                              Wrap(
                                spacing: 6,
                                runSpacing: 6,
                                children: turn.citations
                                    .map(
                                      (cite) => ActionChip(
                                        label: Text(cite.title),
                                        onPressed: () => _openCitationDialog(
                                          context,
                                          assistant,
                                          cite,
                                          unitId,
                                          strings,
                                        ),
                                      ),
                                    )
                                    .toList(growable: false),
                              ),
                            ],
                            if (turn.proposedAction != null) ...<Widget>[
                              const SizedBox(height: 8),
                              FilledButton.tonalIcon(
                                onPressed: () => _applyProposedAction(
                                  context,
                                  turn.proposedAction!,
                                ),
                                icon: const Icon(Icons.open_in_new, size: 16),
                                label: Text(
                                  turn.proposedAction!.kind ==
                                          'HANDOFF_TO_CSKH'
                                      ? strings.assistantHandoffButton
                                      : strings.assistantApplyDraftButton,
                                ),
                              ),
                            ],
                          ],
                        ),
                      ),
                    );
                  },
                ),
        ),
        SafeArea(
          top: false,
          child: Padding(
            padding: const EdgeInsets.fromLTRB(12, 8, 12, 12),
            child: Row(
              children: <Widget>[
                Expanded(
                  child: TextField(
                    controller: _chatInput,
                    maxLines: 3,
                    minLines: 1,
                    decoration: InputDecoration(
                      hintText: strings.assistantInputHint,
                    ),
                    onSubmitted: (_) => _submitChat(assistant, unitId),
                  ),
                ),
                const SizedBox(width: 8),
                IconButton.filled(
                  onPressed: assistant.sending
                      ? null
                      : () => _submitChat(assistant, unitId),
                  icon: assistant.sending
                      ? const SizedBox(
                          width: 18,
                          height: 18,
                          child: CircularProgressIndicator(strokeWidth: 2),
                        )
                      : const Icon(Icons.send),
                ),
              ],
            ),
          ),
        ),
      ],
    );
  }

  void _submitChat(AssistantController assistant, String? unitId) {
    final text = _chatInput.text.trim();
    if (text.isEmpty) {
      return;
    }
    BrandHaptics.light();
    _chatInput.clear();
    unawaited(assistant.sendMessage(query: text, unitId: unitId));
  }

  void _applyProposedAction(
    BuildContext context,
    ProposedAssistantAction action,
  ) {
    if (action.kind == 'CREATE_SERVICE_REQUEST') {
      Navigator.of(context).push(
        MaterialPageRoute<void>(
          builder: (_) => ServiceRequestsScreen(
            initialCreateTitle: action.title,
            initialCreateDescription: action.description,
          ),
        ),
      );
    } else if (action.kind == 'CREATE_AMENITY_PROPOSAL') {
      Navigator.of(context).push(
        MaterialPageRoute<void>(
          builder: (_) => const CommercialScreen(),
        ),
      );
    } else if (action.kind == 'HANDOFF_TO_CSKH') {
      Navigator.of(context).push(
        MaterialPageRoute<void>(
          builder: (_) => SupportChatScreen(
            onOpenLinkedServiceRequest: widget.onOpenLinkedServiceRequest,
          ),
        ),
      );
    }
  }

  Widget _buildKnowledgeTab(
    BuildContext context,
    AssistantController assistant,
    AppStrings strings,
    String? unitId,
  ) {
    final opts = assistant.options;
    final enabled = opts == null || opts.knowledgeEnabled;
    final result = assistant.knowledgeResult;
    final theme = Theme.of(context);

    return ListView(
      padding: const EdgeInsets.all(16),
      children: <Widget>[
        if (!enabled)
          Card(
            color: theme.colorScheme.surfaceContainerHighest,
            child: Padding(
              padding: const EdgeInsets.all(14),
              child: Text(strings.assistantKnowledgeDisabled),
            ),
          )
        else ...<Widget>[
          TextField(
            controller: _knowledgeInput,
            maxLines: 3,
            minLines: 1,
            decoration: InputDecoration(
              labelText: strings.assistantKnowledgeHint,
            ),
          ),
          const SizedBox(height: 10),
          FilledButton.icon(
            onPressed: assistant.askingKnowledge
                ? null
                : () {
                    unawaited(
                      assistant.askKnowledge(
                        query: _knowledgeInput.text,
                        unitId: unitId,
                      ),
                    );
                  },
            icon: const Icon(Icons.menu_book_outlined),
            label: Text(strings.assistantTabKnowledge),
          ),
          if (assistant.askingKnowledge)
            const Padding(
              padding: EdgeInsets.only(top: 12),
              child: SkeletonCardList(count: 2),
            ),
          if (result != null) ...<Widget>[
            const SizedBox(height: 16),
            Card(
              child: Padding(
                padding: const EdgeInsets.all(14),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    SelectableText(result.reply),
                    if (result.citations.isNotEmpty) ...<Widget>[
                      const Divider(height: 20),
                      Text(
                        strings.assistantCitationsTitle,
                        style: theme.textTheme.labelLarge,
                      ),
                      const SizedBox(height: 6),
                      Wrap(
                        spacing: 6,
                        runSpacing: 6,
                        children: result.citations
                            .map(
                              (cite) => ActionChip(
                                label: Text(
                                  '${cite.title}${cite.section.isNotEmpty ? ' · ${cite.section}' : ''}',
                                ),
                                onPressed: () => _openCitationDialog(
                                  context,
                                  assistant,
                                  cite,
                                  unitId,
                                  strings,
                                ),
                              ),
                            )
                            .toList(growable: false),
                      ),
                    ],
                    if (result.needsHandoff) ...<Widget>[
                      const SizedBox(height: 12),
                      OutlinedButton.icon(
                        onPressed: () {
                          Navigator.of(context).push(
                            MaterialPageRoute<void>(
                              builder: (_) => SupportChatScreen(
                                onOpenLinkedServiceRequest:
                                    widget.onOpenLinkedServiceRequest,
                              ),
                            ),
                          );
                        },
                        icon: const Icon(Icons.support_agent_outlined),
                        label: Text(strings.assistantHandoffButton),
                      ),
                    ],
                  ],
                ),
              ),
            ),
          ],
        ],
      ],
    );
  }

  Widget _buildDraftTranslateTab(
    BuildContext context,
    TranslationController translation,
    AppStrings strings,
  ) {
    final theme = Theme.of(context);
    final preview = translation.lastPreview;
    return ListView(
      padding: const EdgeInsets.all(16),
      children: <Widget>[
        if (!translation.enabled)
          Card(
            color: theme.colorScheme.surfaceContainerHighest,
            child: Padding(
              padding: const EdgeInsets.all(14),
              child: Text(strings.translationDisabledNotice),
            ),
          )
        else ...<Widget>[
          DropdownButtonFormField<String>(
            initialValue: _previewTargetLang,
            decoration: InputDecoration(
              labelText: strings.targetLanguageLabel,
            ),
            items: translation.languages
                .map(
                  (lang) => DropdownMenuItem<String>(
                    value: lang.code,
                    child: Text('${lang.label} (${lang.code.toUpperCase()})'),
                  ),
                )
                .toList(growable: false),
            onChanged: (value) {
              if (value != null) {
                setState(() => _previewTargetLang = value);
              }
            },
          ),
          const SizedBox(height: 12),
          TextField(
            controller: _draftInput,
            maxLines: 5,
            maxLength: 4000,
            decoration: InputDecoration(
              labelText: strings.draftTextLabel,
            ),
          ),
          const SizedBox(height: 10),
          FilledButton.icon(
            onPressed: translation.previewing
                ? null
                : () async {
                    setState(() => _showDraftOriginal = false);
                    await translation.previewDraft(
                      text: _draftInput.text,
                      targetLanguage: _previewTargetLang,
                    );
                  },
            icon: const Icon(Icons.translate),
            label: Text(strings.translateDraftButton),
          ),
          if (preview != null) ...<Widget>[
            const SizedBox(height: 16),
            Card(
              child: Padding(
                padding: const EdgeInsets.all(14),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    Row(
                      children: <Widget>[
                        Expanded(
                          child: Text(
                            '${preview.detectedLanguage.toUpperCase()} → ${preview.targetLanguage.toUpperCase()}',
                            style: theme.textTheme.labelLarge,
                          ),
                        ),
                        TextButton(
                          onPressed: () {
                            setState(
                              () => _showDraftOriginal = !_showDraftOriginal,
                            );
                          },
                          child: Text(
                            _showDraftOriginal
                                ? strings.showTranslationButton
                                : strings.showOriginalButton,
                          ),
                        ),
                      ],
                    ),
                    const SizedBox(height: 8),
                    SelectableText(
                      _showDraftOriginal
                          ? _draftInput.text
                          : preview.translatedText,
                    ),
                    if (preview.disclaimer.isNotEmpty) ...<Widget>[
                      const SizedBox(height: 8),
                      Text(
                        preview.disclaimer,
                        style: theme.textTheme.bodySmall?.copyWith(
                          color: theme.colorScheme.onSurfaceVariant,
                        ),
                      ),
                    ],
                    const SizedBox(height: 8),
                    Align(
                      alignment: Alignment.centerRight,
                      child: OutlinedButton.icon(
                        onPressed: () async {
                          await Clipboard.setData(
                            ClipboardData(text: preview.translatedText),
                          );
                          if (!context.mounted) {
                            return;
                          }
                          ScaffoldMessenger.of(context).showSnackBar(
                            SnackBar(content: Text(strings.copiedNotice)),
                          );
                        },
                        icon: const Icon(Icons.copy, size: 16),
                        label: Text(strings.copyLinkButton),
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ],
        ],
      ],
    );
  }

  Future<void> _openCitationDialog(
    BuildContext context,
    AssistantController assistant,
    WorkflowCitation citation,
    String? unitId,
    AppStrings strings,
  ) async {
    final detail = await assistant.loadCitationSource(
      citation,
      unitId: unitId,
    );
    if (detail == null || !context.mounted) {
      return;
    }
    await showDialog<void>(
      context: context,
      builder: (dialogContext) {
        final theme = Theme.of(dialogContext);
        return AlertDialog(
          title: Text(detail.title),
          content: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                if (detail.versionChanged) ...<Widget>[
                  Container(
                    width: double.infinity,
                    padding: const EdgeInsets.all(10),
                    margin: const EdgeInsets.only(bottom: 10),
                    decoration: BoxDecoration(
                      color: theme.colorScheme.errorContainer,
                      borderRadius: BorderRadius.circular(10),
                    ),
                    child: Text(strings.assistantCitationVersionChanged),
                  ),
                ],
                SelectableText(detail.body),
              ],
            ),
          ),
          actions: <Widget>[
            FilledButton(
              onPressed: () => Navigator.of(dialogContext).pop(),
              child: Text(strings.dismissButton),
            ),
          ],
        );
      },
    );
  }
}

class _CheckpointApprovalCard extends StatefulWidget {
  const _CheckpointApprovalCard({
    required this.checkpoint,
    required this.assistant,
    required this.strings,
    required this.defaultUnitId,
  });

  final WorkflowCheckpointItem checkpoint;
  final AssistantController assistant;
  final AppStrings strings;
  final String? defaultUnitId;

  @override
  State<_CheckpointApprovalCard> createState() =>
      _CheckpointApprovalCardState();
}

class _CheckpointApprovalCardState extends State<_CheckpointApprovalCard> {
  late final TextEditingController _titleController;
  late final TextEditingController _descController;
  String _priority = 'MEDIUM';
  String _commercialCategory = 'OTHER';

  @override
  void initState() {
    super.initState();
    final slots = widget.checkpoint.collectedSlots;
    _titleController = TextEditingController(
      text: (slots['title'] as String?) ?? '',
    );
    _descController = TextEditingController(
      text: (slots['description'] as String?) ?? '',
    );
    final p = slots['priority'];
    if (p is String && const <String>{'LOW', 'MEDIUM', 'HIGH', 'URGENT'}.contains(p)) {
      _priority = p;
    }
    final cat = slots['commercial_category'];
    if (cat is String && CommercialController.categories.contains(cat)) {
      _commercialCategory = cat;
    }
  }

  @override
  void dispose() {
    _titleController.dispose();
    _descController.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final cp = widget.checkpoint;
    final strings = widget.strings;
    final busy = widget.assistant.resumingCheckpoint;

    return Card(
      color: theme.colorScheme.tertiaryContainer,
      margin: const EdgeInsets.only(bottom: 12),
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: <Widget>[
            Text(
              '${strings.assistantCheckpointTitle}: ${cp.actionKind}',
              style: theme.textTheme.titleSmall?.copyWith(
                fontWeight: FontWeight.w700,
              ),
            ),
            const SizedBox(height: 10),
            TextField(
              controller: _titleController,
              decoration: InputDecoration(
                labelText: strings.requestTitleLabel,
              ),
            ),
            const SizedBox(height: 8),
            TextField(
              controller: _descController,
              maxLines: 3,
              decoration: InputDecoration(
                labelText: strings.requestDescriptionLabel,
              ),
            ),
            if (cp.actionKind == 'CREATE_SERVICE_REQUEST') ...<Widget>[
              const SizedBox(height: 8),
              DropdownButtonFormField<String>(
                initialValue: _priority,
                decoration: InputDecoration(
                  labelText: strings.requestPriorityLabel,
                ),
                items: const <String>['LOW', 'MEDIUM', 'HIGH', 'URGENT']
                    .map(
                      (p) => DropdownMenuItem<String>(
                        value: p,
                        child: Text(strings.priorityLabel(p)),
                      ),
                    )
                    .toList(growable: false),
                onChanged: (value) {
                  if (value != null) {
                    setState(() => _priority = value);
                  }
                },
              ),
            ],
            if (cp.actionKind == 'CREATE_AMENITY_PROPOSAL') ...<Widget>[
              const SizedBox(height: 8),
              DropdownButtonFormField<String>(
                initialValue: _commercialCategory,
                items: CommercialController.categories
                    .map(
                      (c) => DropdownMenuItem<String>(
                        value: c,
                        child: Text(strings.commercialCategoryLabel(c)),
                      ),
                    )
                    .toList(growable: false),
                onChanged: (value) {
                  if (value != null) {
                    setState(() => _commercialCategory = value);
                  }
                },
              ),
            ],
            const SizedBox(height: 12),
            Row(
              children: <Widget>[
                Expanded(
                  child: OutlinedButton(
                    onPressed: busy
                        ? null
                        : () {
                            BrandHaptics.light();
                            unawaited(
                              widget.assistant.resumeCheckpoint(
                                decision: 'CANCEL',
                              ),
                            );
                          },
                    child: Text(strings.assistantCancelAction),
                  ),
                ),
                const SizedBox(width: 8),
                Expanded(
                  child: FilledButton(
                    onPressed: busy
                        ? null
                        : () {
                            BrandHaptics.light();
                            unawaited(
                              widget.assistant.resumeCheckpoint(
                                decision: 'APPROVE',
                                title: _titleController.text,
                                description: _descController.text,
                                priority: cp.actionKind == 'CREATE_SERVICE_REQUEST'
                                    ? _priority
                                    : null,
                                unitId: widget.defaultUnitId,
                                commercialCategory:
                                    cp.actionKind == 'CREATE_AMENITY_PROPOSAL'
                                        ? _commercialCategory
                                        : null,
                              ),
                            );
                          },
                    child: Text(strings.assistantApproveAction),
                  ),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}
