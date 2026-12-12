import 'dart:async';

import 'package:intl/intl.dart';
import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../../app/theme/app_theme.dart';
import '../../core/auth/session_controller.dart';
import '../../core/i18n/app_strings.dart';
import '../../core/security/device_platform.dart';
import '../../core/security/private_memory_image.dart';
import '../../core/storage/local_stores.dart';
import '../../core/theme/brand_assets.dart';
import '../../core/widgets/brand_widgets.dart';
import '../../core/widgets/status_widgets.dart';
import '../support_call/support_call_banner.dart';
import '../support_call/support_call_controller.dart';
import 'support_chat_controller.dart';
import 'support_chat_models.dart';

class SupportChatScreen extends StatefulWidget {
  const SupportChatScreen({super.key, this.onOpenLinkedServiceRequest});

  final ValueChanged<String>? onOpenLinkedServiceRequest;

  @override
  State<SupportChatScreen> createState() => _SupportChatScreenState();
}

class _SupportChatScreenState extends State<SupportChatScreen> {
  final TextEditingController _messageController = TextEditingController();
  final TextEditingController _csatCommentController = TextEditingController();
  final ScrollController _messagesScroll = ScrollController();
  bool _showLatest = false;
  (String, bool, String?)? _assignment;
  int _selectedCsatScore = 5;
  SupportChatController? _controller;
  SupportCallController? _callController;

  @override
  void initState() {
    super.initState();
    _messagesScroll.addListener(() {
      if (!mounted || _messagesScroll.positions.length != 1) return;
      final show = _messagesScroll.offset > 120;
      if (show != _showLatest) setState(() => _showLatest = show);
    });
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) {
        return;
      }
      final session = context.read<SessionController>();
      final controller = context.read<SupportChatController>();
      _controller = controller;
      _callController = context.read<SupportCallController>();
      controller.setScreenVisible(true);
      final unitId = session.activeUnit?.unitId;
      if (unitId != null && unitId.isNotEmpty) {
        unawaited(controller.loadInbox(unitId, openActiveConversation: true));
      }
    });
  }

  @override
  void dispose() {
    _controller?.setScreenVisible(false);
    final calls = _callController;
    if (calls != null) {
      unawaited(Future<void>.microtask(calls.leaveChat));
    }
    _messagesScroll.dispose();
    _messageController.dispose();
    _csatCommentController.dispose();
    super.dispose();
  }

  Future<void> _confirmClose(
    SupportChatController controller,
    String chatId,
    AppStrings strings,
  ) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: Text(strings.supportCloseConversation),
        content: Text(strings.supportClosePrompt),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(dialogContext, false),
            child: Text(strings.supportKeepChat),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(dialogContext, true),
            child: Text(strings.supportCloseConversation),
          ),
        ],
      ),
    );
    if (!mounted ||
        confirmed != true ||
        controller.activeChat?.id != chatId ||
        controller.activeChat?.isClosed != false ||
        controller.submittingAction ||
        _callController?.hasActiveOrRingingCall == true) {
      return;
    }
    await controller.closeConversation(chatId);
  }

  Future<void> _sendText(String unitId) async {
    final text = _messageController.text.trim();
    if (text.isEmpty) {
      return;
    }
    BrandHaptics.light();
    _messageController.clear();
    final controller = context.read<SupportChatController>();
    await controller.sendText(unitId: unitId, body: text);
  }

  Future<void> _pickAndSendImage(String unitId, AppStrings strings) async {
    final platform = context.read<DevicePlatformBridge>();
    final controller = context.read<SupportChatController>();
    PickedBinaryFile? picked;
    try {
      picked = await platform.pickImage(maxBytes: SupportChatController.maxImageBytes);
    } on PickedFileTooLargeException {
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text(strings.fileTooLargeError)));
      }
      return;
    }
    if (picked == null || !mounted) {
      return;
    }
    final captionController = TextEditingController();
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialogContext) {
        return AlertDialog(
          title: Text(picked!.fileName),
          content: TextField(
            controller: captionController,
            maxLines: 3,
            decoration: InputDecoration(labelText: strings.supportImageCaptionLabel),
          ),
          actions: <Widget>[
            TextButton(
              onPressed: () => Navigator.of(dialogContext).pop(false),
              child: Text(strings.dismissButton),
            ),
            FilledButton(
              onPressed: () => Navigator.of(dialogContext).pop(true),
              child: Text(strings.sendButton),
            ),
          ],
        );
      },
    );
    final caption = captionController.text;
    captionController.dispose();
    if (confirmed == true && mounted) {
      BrandHaptics.light();
      await controller.sendImage(unitId: unitId, file: picked, caption: caption);
    }
  }

  void _openConversationSelector(
    BuildContext context,
    SupportChatController controller,
    AppStrings strings,
    DateFormat dateFmt,
  ) {
    showModalBottomSheet<void>(
      context: context,
      showDragHandle: true,
      builder: (sheetContext) {
        return SafeArea(
          child: ListView(
            shrinkWrap: true,
            padding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
            children: <Widget>[
              ListTile(
                leading: const Icon(Icons.add_comment_outlined),
                title: Text(strings.supportStartNewConversation),
                onTap: () {
                  controller.startNewConversationDraft();
                  Navigator.of(sheetContext).pop();
                },
              ),
              const Divider(),
              for (final chat in controller.inbox.chats)
                ListTile(
                  leading: Icon(chat.isClosed ? Icons.check_circle_outline : Icons.forum_outlined),
                  title: Text(
                    chat.lastMessagePreview?.isNotEmpty == true
                        ? chat.lastMessagePreview!
                        : _chatStatusLabel(chat, strings),
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                  ),
                  subtitle: Text(
                    '${_chatStatusLabel(chat, strings)}${chat.updatedAt != null ? ' · ${dateFmt.format(chat.updatedAt!.toLocal())}' : ''}',
                  ),
                  trailing: chat.unreadCount > 0 ? Badge.count(count: chat.unreadCount) : null,
                  onTap: () {
                    Navigator.of(sheetContext).pop();
                    unawaited(controller.openConversation(chat.id));
                  },
                ),
            ],
          ),
        );
      },
    );
  }

  @override
  Widget build(BuildContext context) {
    final session = context.watch<SessionController>();
    final controller = context.watch<SupportChatController>();
    final callController = context.watch<SupportCallController>();
    final prefs = context.watch<DisplayPreferencesController>();
    final strings = AppStrings(prefs.language);
    final theme = Theme.of(context);
    final dateFmt = DateFormat('dd/MM HH:mm');
    final unit = session.activeUnit;
    final unitId = unit?.unitId ?? '';
    final canUseRequests = unit?.permissions.contains('requests') ?? false;
    final scopeKey = '${session.user?.accountId ?? ''}:${session.scopeRevision}:$unitId';
    final activeChat = controller.activeChat;
    final canCompose =
        unit != null && canUseRequests && (activeChat == null || !activeChat.isClosed);

    final targetCallChatId = (activeChat != null && !activeChat.isClosed) ? activeChat.id : null;
    final assignment = activeChat == null
        ? null
        : (activeChat.id, activeChat.isAssigned, activeChat.assignedStaffName);
    final changed = _assignment != assignment;
    _assignment = assignment;
    final canCall =
        activeChat?.isAssigned == true &&
        callController.available &&
        callController.boundChatId == targetCallChatId;
    if (changed ||
        callController.boundChatId != targetCallChatId ||
        callController.voiceEnabled != controller.inbox.voiceEnabled) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (!mounted || _assignment != assignment) return;
        if (callController.boundChatId != targetCallChatId ||
            callController.voiceEnabled != controller.inbox.voiceEnabled) {
          unawaited(
            callController.bindChat(
              chatId: targetCallChatId,
              voiceEnabled: controller.inbox.voiceEnabled,
            ),
          );
        } else if (changed && targetCallChatId != null) {
          unawaited(callController.refreshCallState());
        }
      });
    }

    return Scaffold(
      appBar: AppBar(
        title: Row(
          children: <Widget>[
            Container(
              width: 34,
              height: 34,
              padding: const EdgeInsets.all(3),
              decoration: BoxDecoration(
                color: BrandPalette.of(context).surfaceSoft,
                shape: BoxShape.circle,
                border: Border.all(
                  color: BrandPalette.of(context).canopy.withValues(alpha: 0.35),
                ),
              ),
              child: Image.asset(
                BrandAssets.supportMessenger,
                fit: BoxFit.contain,
                excludeFromSemantics: true,
              ),
            ),
            const SizedBox(width: 10),
            Expanded(
              child: Text(
                strings.supportStaffTitle,
                overflow: TextOverflow.ellipsis,
              ),
            ),
          ],
        ),
        actions: <Widget>[
          if (controller.inbox.voiceEnabled &&
              callController.isVoiceSupported &&
              targetCallChatId != null)
            IconButton(
              tooltip: canCall ? strings.callStartTooltip : strings.callUnavailableTooltip,
              onPressed: (canCall && !callController.hasActiveOrRingingCall && !callController.busy)
                  ? () => unawaited(callController.startCall())
                  : null,
              icon: const Icon(Icons.call_outlined),
            ),
          if (controller.inbox.chats.isNotEmpty)
            IconButton(
              tooltip: strings.supportConversationsHistory,
              onPressed: () => _openConversationSelector(context, controller, strings, dateFmt),
              icon: const Icon(Icons.history),
            ),
          if (activeChat != null && !activeChat.isClosed && !callController.hasActiveOrRingingCall)
            PopupMenuButton<String>(
              enabled: !controller.submittingAction,
              onSelected: (_) => _confirmClose(controller, activeChat.id, strings),
              itemBuilder: (_) => [
                PopupMenuItem(value: 'close', child: Text(strings.supportCloseConversation)),
              ],
            ),
        ],
      ),
      body: SafeArea(
        child: unit == null || !canUseRequests
            ? Center(
                child: Padding(
                  padding: const EdgeInsets.all(24),
                  child: Text(
                    unit == null ? strings.noUnitsAssigned : strings.noRequestsPermission,
                    textAlign: TextAlign.center,
                  ),
                ),
              )
            : Column(
                children: <Widget>[
                  _buildStatusHeader(theme, strings, controller, activeChat),
                  if (controller.inbox.voiceEnabled &&
                      callController.isVoiceSupported &&
                      activeChat?.isQueued == true)
                    Padding(
                      padding: const EdgeInsets.fromLTRB(14, 6, 14, 0),
                      child: Text(strings.callUnavailableTooltip, style: theme.textTheme.bodySmall),
                    ),
                  if (controller.inbox.voiceEnabled)
                    if (callController.isVoiceSupported)
                      SupportCallBanner(controller: callController, strings: strings)
                    else if (targetCallChatId != null)
                      Padding(
                        padding: const EdgeInsets.fromLTRB(16, 8, 16, 8),
                        child: Text(strings.callUnsupportedNotice),
                      ),
                  if (controller.lastError != null)
                    Padding(
                      padding: const EdgeInsets.fromLTRB(12, 8, 12, 0),
                      child: ErrorBannerWithCorrelation(
                        error: controller.lastError!,
                        strings: strings,
                        onRetry: controller.resyncAfterRealtimeOrResume,
                        onDismiss: controller.clearError,
                      ),
                    ),
                  if (activeChat?.linkedServiceRequest != null)
                    Padding(
                      padding: const EdgeInsets.fromLTRB(12, 8, 12, 0),
                      child: Card(
                        color: theme.colorScheme.secondaryContainer,
                        child: ListTile(
                          leading: const Icon(Icons.handyman_outlined),
                          title: Text(
                            '${strings.supportLinkedRequestTitle}: ${activeChat!.linkedServiceRequest!.code}',
                            style: const TextStyle(fontWeight: FontWeight.w700),
                          ),
                          subtitle: Text(
                            '${activeChat.linkedServiceRequest!.title} · ${strings.requestStatusLabel(activeChat.linkedServiceRequest!.status)}',
                          ),
                          trailing: const Icon(Icons.chevron_right),
                          onTap: widget.onOpenLinkedServiceRequest == null
                              ? null
                              : () => widget.onOpenLinkedServiceRequest!(
                                  activeChat.linkedServiceRequest!.id,
                                ),
                        ),
                      ),
                    ),
                  Expanded(
                    child: RefreshIndicator(
                      onRefresh: () async {
                        final previous = controller.activeChat;
                        await controller.resyncAfterRealtimeOrResume();
                        if (!mounted) return;
                        final next = controller.activeChat;
                        if (previous?.id == next?.id &&
                            previous?.status == next?.status &&
                            previous?.assignedStaffName == next?.assignedStaffName) {
                          await callController.refreshCallState();
                        }
                      },
                      child: controller.loadingMessages && controller.messages.isEmpty
                          ? const Padding(
                              padding: EdgeInsets.all(16),
                              child: SkeletonCardList(count: 3),
                            )
                          : controller.messages.isEmpty && controller.pendingOutgoing.isEmpty
                          ? ListView(
                              physics: const AlwaysScrollableScrollPhysics(),
                              padding: const EdgeInsets.all(24),
                              children: <Widget>[
                                const SizedBox(height: 20),
                                Center(
                                  child: Container(
                                    width: 96,
                                    height: 96,
                                    padding: const EdgeInsets.all(10),
                                    decoration: BoxDecoration(
                                      color: BrandPalette.of(context).surfaceSoft,
                                      shape: BoxShape.circle,
                                      border: Border.all(
                                        color: BrandPalette.of(context)
                                            .canopy
                                            .withValues(alpha: 0.35),
                                        width: 1.5,
                                      ),
                                    ),
                                    child: Image.asset(
                                      BrandAssets.supportMessenger,
                                      fit: BoxFit.contain,
                                      excludeFromSemantics: true,
                                    ),
                                  ),
                                ),
                                const SizedBox(height: 16),
                                Text(
                                  strings.supportChatEmptyTitle,
                                  textAlign: TextAlign.center,
                                  style: theme.textTheme.titleMedium?.copyWith(
                                    fontWeight: FontWeight.w700,
                                  ),
                                ),
                                const SizedBox(height: 8),
                                Text(
                                  controller.inbox.voiceEnabled &&
                                          callController.isVoiceSupported &&
                                          activeChat == null
                                      ? strings.supportStartToCall
                                      : strings.supportChatEmptyBody,
                                  textAlign: TextAlign.center,
                                  style: theme.textTheme.bodyMedium?.copyWith(
                                    color: theme.colorScheme.onSurfaceVariant,
                                  ),
                                ),
                              ],
                            )
                          : ListView(
                              key: ValueKey(activeChat?.id),
                              controller: _messagesScroll,
                              reverse: true,
                              physics: const AlwaysScrollableScrollPhysics(),
                              padding: const EdgeInsets.fromLTRB(12, 12, 12, 16),
                              children: <Widget>[
                                for (final pending in controller.pendingOutgoing.reversed)
                                  _PendingMessageBubble(
                                    pending: pending,
                                    strings: strings,
                                    onRetry: () =>
                                        controller.retryPendingMessage(pending.clientMessageId),
                                  ),
                                ..._buildGroupedMessages(
                                  messages: controller.messages,
                                  chatId: activeChat?.id ?? '',
                                  scopeKey: scopeKey,
                                  dateFmt: dateFmt,
                                  isEnglish: strings.isEnglish,
                                ),
                                if (controller.hasMoreOlder)
                                  Center(
                                    child: TextButton(
                                      onPressed: controller.loadingOlder
                                          ? null
                                          : controller.loadOlderMessages,
                                      child: Text(strings.supportLoadOlderMessages),
                                    ),
                                  ),
                              ],
                            ),
                    ),
                  ),
                  if (_showLatest && controller.messages.isNotEmpty)
                    Padding(
                      padding: const EdgeInsets.symmetric(vertical: 6),
                      child: FilledButton.tonalIcon(
                        style: FilledButton.styleFrom(
                          shape: const StadiumBorder(),
                          visualDensity: VisualDensity.compact,
                        ),
                        onPressed: () {
                          BrandHaptics.selection();
                          unawaited(
                            _messagesScroll.animateTo(
                              0,
                              duration: const Duration(milliseconds: 220),
                              curve: Curves.easeOut,
                            ),
                          );
                        },
                        icon: const Icon(Icons.arrow_downward_rounded, size: 16),
                        label: Text(strings.supportLatest),
                      ),
                    ),
                  if (activeChat != null && activeChat.isClosed)
                    _buildClosedFooter(theme, strings, controller, activeChat),
                  if (canCompose)
                    Container(
                      padding: const EdgeInsets.fromLTRB(8, 8, 8, 12),
                      decoration: BoxDecoration(
                        color: theme.colorScheme.surface,
                        border: Border(top: BorderSide(color: theme.colorScheme.outlineVariant)),
                      ),
                      child: Row(
                        children: <Widget>[
                          IconButton(
                            tooltip: strings.supportSendImageTooltip,
                            onPressed: controller.sending
                                ? null
                                : () => _pickAndSendImage(unitId, strings),
                            icon: const Icon(Icons.photo_outlined),
                          ),
                          Expanded(
                            child: TextField(
                              controller: _messageController,
                              minLines: 1,
                              maxLines: 4,
                              textInputAction: TextInputAction.send,
                              onSubmitted: (_) => _sendText(unitId),
                              decoration: InputDecoration(
                                hintText: strings.supportComposerHint,
                                isDense: true,
                              ),
                            ),
                          ),
                          const SizedBox(width: 6),
                          IconButton.filled(
                            onPressed: controller.sending ? null : () => _sendText(unitId),
                            icon: const Icon(Icons.send),
                          ),
                        ],
                      ),
                    ),
                ],
              ),
      ),
    );
  }

  bool _isSameCalendarDay(DateTime a, DateTime b) {
    final la = a.toLocal();
    final lb = b.toLocal();
    return la.year == lb.year && la.month == lb.month && la.day == lb.day;
  }

  List<Widget> _buildGroupedMessages({
    required List<SupportChatMessageItem> messages,
    required String chatId,
    required String scopeKey,
    required DateFormat dateFmt,
    required bool isEnglish,
  }) {
    final widgets = <Widget>[];
    for (int i = messages.length - 1; i >= 0; i--) {
      final current = messages[i];
      final previous = i > 0 ? messages[i - 1] : null;
      final sameDayAsPrevious =
          previous != null && _isSameCalendarDay(previous.createdAt, current.createdAt);
      final groupedWithPrevious = sameDayAsPrevious &&
          !previous.isSystem &&
          !current.isSystem &&
          previous.isOwn == current.isOwn &&
          previous.senderName == current.senderName &&
          current.createdAt.difference(previous.createdAt).inMinutes.abs() <= 5;
      widgets.add(
        _ChatMessageBubble(
          message: current,
          chatId: chatId,
          scopeKey: scopeKey,
          dateFmt: dateFmt,
          groupedWithPrevious: groupedWithPrevious,
        ),
      );
      if (previous == null || !sameDayAsPrevious) {
        widgets.add(
          DateSeparatorPill(
            date: current.createdAt,
            isEnglish: isEnglish,
          ),
        );
      }
    }
    return widgets;
  }

  Widget _buildStatusHeader(
    ThemeData theme,
    AppStrings strings,
    SupportChatController controller,
    SupportChatSummary? chat,
  ) {
    final brand = BrandPalette.of(context);
    final onlineText = controller.inbox.hasStaffOnDuty
        ? '${strings.supportStaffOnlineBanner} (${controller.inbox.staffOnDutyCount})'
        : strings.supportStaffOfflineBanner;
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
      decoration: BoxDecoration(
        color: brand.surfaceSoft,
        border: Border(bottom: BorderSide(color: brand.cardBorder)),
      ),
      child: Wrap(
        spacing: 8,
        runSpacing: 6,
        crossAxisAlignment: WrapCrossAlignment.center,
        children: <Widget>[
          Row(
            mainAxisSize: MainAxisSize.min,
            children: <Widget>[
              Container(
                width: 8,
                height: 8,
                decoration: BoxDecoration(
                  shape: BoxShape.circle,
                  color: controller.inbox.hasStaffOnDuty
                      ? brand.emerald
                      : theme.colorScheme.outline,
                ),
              ),
              const SizedBox(width: 6),
              Flexible(
                child: Text(
                  onlineText,
                  style: theme.textTheme.bodySmall?.copyWith(fontWeight: FontWeight.w700),
                ),
              ),
            ],
          ),
          if (chat != null) ...<Widget>[
            StatusPill(
              label: _chatStatusLabel(chat, strings),
              tone: chat.isAssigned
                  ? BrandStatusTone.emerald
                  : chat.isClosed
                      ? BrandStatusTone.neutral
                      : BrandStatusTone.warning,
              compact: true,
            ),
            if (chat.isQueued && chat.queuePosition != null)
              StatusPill(
                label: strings.queuePositionLabel(chat.queuePosition!),
                tone: BrandStatusTone.info,
                compact: true,
              ),
            if (chat.isAssigned && chat.assignedStaffName != null)
              StatusPill(
                label: strings.assignedStaffLabel(chat.assignedStaffName!),
                tone: BrandStatusTone.info,
                icon: Icons.support_agent_outlined,
                compact: true,
              ),
          ],
        ],
      ),
    );
  }

  Widget _buildClosedFooter(
    ThemeData theme,
    AppStrings strings,
    SupportChatController controller,
    SupportChatSummary chat,
  ) {
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: theme.colorScheme.surfaceContainerLow,
        border: Border(top: BorderSide(color: theme.colorScheme.outlineVariant)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          if (chat.canSubmitCsat) ...<Widget>[
            Text(
              strings.supportCsatTitle,
              style: theme.textTheme.titleSmall?.copyWith(fontWeight: FontWeight.w700),
            ),
            const SizedBox(height: 6),
            Row(
              mainAxisAlignment: MainAxisAlignment.center,
              children: List<Widget>.generate(5, (index) {
                final score = index + 1;
                return IconButton(
                  onPressed: () {
                    BrandHaptics.selection();
                    setState(() => _selectedCsatScore = score);
                  },
                  icon: Icon(
                    score <= _selectedCsatScore ? Icons.star_rounded : Icons.star_border_rounded,
                    color: theme.colorScheme.primary,
                  ),
                );
              }),
            ),
            TextField(
              controller: _csatCommentController,
              decoration: InputDecoration(
                labelText: strings.supportCsatCommentLabel,
                isDense: true,
              ),
            ),
            const SizedBox(height: 8),
            FilledButton(
              onPressed: controller.submittingAction
                  ? null
                  : () async {
                      final ok = await controller.submitCsat(
                        chatId: chat.id,
                        score: _selectedCsatScore,
                        comment: _csatCommentController.text,
                      );
                      if (ok && mounted) {
                        BrandHaptics.light();
                        _csatCommentController.clear();
                      }
                    },
              child: Text(strings.supportCsatSubmit),
            ),
            const SizedBox(height: 8),
          ] else if (chat.csatScore != null) ...<Widget>[
            Text(
              '${strings.supportCsatRecorded} (${chat.csatScore}/5)',
              style: theme.textTheme.bodyMedium?.copyWith(fontWeight: FontWeight.w600),
            ),
            const SizedBox(height: 8),
          ],
          OutlinedButton.icon(
            onPressed: controller.startNewConversationDraft,
            icon: const Icon(Icons.add_comment_outlined),
            label: Text(strings.supportStartNewConversation),
          ),
        ],
      ),
    );
  }

  String _chatStatusLabel(SupportChatSummary chat, AppStrings strings) {
    switch (chat.status) {
      case 'assigned':
        return strings.supportStatusAssigned;
      case 'closed':
        return strings.supportStatusClosed;
      default:
        return strings.supportStatusQueued;
    }
  }
}

class _ChatMessageBubble extends StatelessWidget {
  const _ChatMessageBubble({
    required this.message,
    required this.chatId,
    required this.scopeKey,
    required this.dateFmt,
    this.groupedWithPrevious = false,
  });

  final SupportChatMessageItem message;
  final String chatId;
  final String scopeKey;
  final DateFormat dateFmt;
  final bool groupedWithPrevious;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final brand = BrandPalette.of(context);
    if (message.isSystem) {
      return Padding(
        padding: const EdgeInsets.symmetric(vertical: 6),
        child: Center(
          child: Container(
            padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
            decoration: BoxDecoration(
              color: brand.surfaceSoft,
              borderRadius: BorderRadius.circular(999),
              border: Border.all(color: brand.cardBorder),
            ),
            child: Text(
              message.body,
              textAlign: TextAlign.center,
              style: theme.textTheme.bodySmall?.copyWith(
                color: theme.colorScheme.onSurfaceVariant,
              ),
            ),
          ),
        ),
      );
    }

    final align = message.isOwn ? CrossAxisAlignment.end : CrossAxisAlignment.start;
    final bubbleColor =
        message.isOwn ? theme.colorScheme.primaryContainer : brand.surfaceElevated;
    final attachmentPath =
        '/support-chat/resident/conversations/$chatId/messages/${message.sequence}/attachment';

    return Padding(
      padding: EdgeInsets.only(top: groupedWithPrevious ? 2 : 8, bottom: 2),
      child: Column(
        crossAxisAlignment: align,
        children: <Widget>[
          if (!groupedWithPrevious) ...<Widget>[
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 4),
              child: Text(
                '${message.senderName} · ${dateFmt.format(message.createdAt.toLocal())}',
                style: theme.textTheme.labelSmall?.copyWith(
                  color: theme.colorScheme.onSurfaceVariant,
                  fontWeight: FontWeight.w600,
                ),
              ),
            ),
            const SizedBox(height: 4),
          ],
          ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 300),
            child: Container(
              padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
              decoration: BoxDecoration(
                color: bubbleColor,
                border: message.isOwn ? null : Border.all(color: brand.cardBorder),
                borderRadius: BorderRadius.only(
                  topLeft: Radius.circular(!message.isOwn && groupedWithPrevious ? 8 : 18),
                  topRight: Radius.circular(message.isOwn && groupedWithPrevious ? 8 : 18),
                  bottomLeft: Radius.circular(message.isOwn ? 18 : 4),
                  bottomRight: Radius.circular(message.isOwn ? 4 : 18),
                ),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  if (message.isImage && chatId.isNotEmpty) ...<Widget>[
                    InkWell(
                      borderRadius: BorderRadius.circular(10),
                      onTap: () {
                        BrandHaptics.selection();
                        unawaited(
                          FullscreenMemoryImageViewer.open(
                            context,
                            title: message.attachment?.originalName ?? message.senderName,
                            child: PrivateMemoryImage(
                              apiPath: attachmentPath,
                              scopeKey: scopeKey,
                              fit: BoxFit.contain,
                              borderRadius: 0,
                              semanticLabel: message.attachment?.originalName ?? message.body,
                            ),
                          ),
                        );
                      },
                      child: Stack(
                        children: <Widget>[
                          PrivateMemoryImage(
                            apiPath: attachmentPath,
                            scopeKey: scopeKey,
                            width: 240,
                            height: 170,
                            borderRadius: 10,
                            semanticLabel: message.attachment?.originalName ?? message.body,
                          ),
                          Positioned(
                            right: 6,
                            bottom: 6,
                            child: Container(
                              padding: const EdgeInsets.all(4),
                              decoration: BoxDecoration(
                                color: Colors.black.withValues(alpha: 0.56),
                                borderRadius: BorderRadius.circular(8),
                              ),
                              child: const Icon(
                                Icons.zoom_in_rounded,
                                size: 15,
                                color: Colors.white,
                              ),
                            ),
                          ),
                        ],
                      ),
                    ),
                    if (message.body.isNotEmpty) const SizedBox(height: 6),
                  ],
                  if (message.body.isNotEmpty)
                    SelectableText(message.body, style: theme.textTheme.bodyMedium),
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class _PendingMessageBubble extends StatelessWidget {
  const _PendingMessageBubble({
    required this.pending,
    required this.strings,
    required this.onRetry,
  });

  final PendingOutgoingChatMessage pending;
  final AppStrings strings;
  final VoidCallback onRetry;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 4),
      child: Align(
        alignment: Alignment.centerRight,
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 300),
          child: InkWell(
            onTap: pending.failed ? onRetry : null,
            borderRadius: BorderRadius.circular(14),
            child: Container(
              padding: const EdgeInsets.all(10),
              decoration: BoxDecoration(
                color: pending.failed
                    ? theme.colorScheme.errorContainer
                    : theme.colorScheme.primaryContainer.withValues(alpha: 0.65),
                borderRadius: BorderRadius.circular(14),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Text(
                    pending.isImage
                        ? (pending.body.isNotEmpty
                              ? '${pending.fileName ?? ''}: ${pending.body}'
                              : (pending.fileName ?? ''))
                        : pending.body,
                    style: theme.textTheme.bodyMedium,
                  ),
                  const SizedBox(height: 4),
                  Text(
                    pending.failed ? strings.supportRetryFailedMessage : strings.sendButton,
                    style: theme.textTheme.labelSmall?.copyWith(
                      color: pending.failed
                          ? theme.colorScheme.onErrorContainer
                          : theme.colorScheme.onSurfaceVariant,
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}
