class AssistantOptions {
  const AssistantOptions({
    required this.knowledgeEnabled,
    required this.translationEnabled,
    required this.workflowEnabled,
    required this.statefulGraphEnabled,
    required this.streamingEnabled,
    required this.hybridRagEnabled,
    required this.categories,
  });

  final bool knowledgeEnabled;
  final bool translationEnabled;
  final bool workflowEnabled;
  final bool statefulGraphEnabled;
  final bool streamingEnabled;
  final bool hybridRagEnabled;
  final List<AssistantCategoryOption> categories;

  factory AssistantOptions.fromJson(Map<String, dynamic> json) {
    final rawCategories = json['categories'];
    return AssistantOptions(
      knowledgeEnabled: (json['knowledge_enabled'] as bool?) ?? false,
      translationEnabled: (json['translation_enabled'] as bool?) ?? false,
      workflowEnabled: (json['workflow_enabled'] as bool?) ?? false,
      statefulGraphEnabled: (json['stateful_graph_enabled'] as bool?) ?? false,
      streamingEnabled: (json['streaming_enabled'] as bool?) ?? false,
      hybridRagEnabled: (json['hybrid_rag_enabled'] as bool?) ?? false,
      categories: rawCategories is List<dynamic>
          ? rawCategories
              .whereType<Map<String, dynamic>>()
              .map(AssistantCategoryOption.fromJson)
              .toList(growable: false)
          : const <AssistantCategoryOption>[],
    );
  }
}

class AssistantCategoryOption {
  const AssistantCategoryOption({
    required this.id,
    required this.label,
    required this.buildingId,
  });

  final String id;
  final String label;
  final String? buildingId;

  factory AssistantCategoryOption.fromJson(Map<String, dynamic> json) {
    return AssistantCategoryOption(
      id: (json['id'] as String?) ?? '',
      label: (json['label'] as String?) ?? '',
      buildingId: json['building_id'] as String?,
    );
  }
}

class WorkflowCitation {
  const WorkflowCitation({
    required this.source,
    required this.id,
    required this.title,
    required this.version,
    required this.section,
    required this.excerpt,
  });

  final String source;
  final String id;
  final String title;
  final int version;
  final String section;
  final String excerpt;

  Map<String, dynamic> toJson() => <String, dynamic>{
        'source': source,
        'id': id,
        'title': title,
        'version': version,
        'section': section,
        'excerpt': excerpt,
      };

  factory WorkflowCitation.fromJson(Map<String, dynamic> json) {
    return WorkflowCitation(
      source: (json['source'] as String?) ?? '',
      id: (json['id'] as String?) ?? '',
      title: (json['title'] as String?) ?? '',
      version: (json['version'] as num?)?.toInt() ?? 1,
      section: (json['section'] as String?) ?? '',
      excerpt: (json['excerpt'] as String?) ?? '',
    );
  }
}

class WorkflowStepItem {
  const WorkflowStepItem({
    required this.step,
    required this.label,
    required this.status,
  });

  final String step;
  final String label;
  final String status;

  factory WorkflowStepItem.fromJson(Map<String, dynamic> json) {
    return WorkflowStepItem(
      step: (json['step'] as String?) ?? '',
      label: (json['label'] as String?) ?? '',
      status: (json['status'] as String?) ?? 'running',
    );
  }
}

class WorkflowToolCardItem {
  const WorkflowToolCardItem({
    required this.toolName,
    required this.title,
    required this.state,
    required this.summary,
  });

  final String toolName;
  final String title;
  final String state;
  final String summary;

  factory WorkflowToolCardItem.fromJson(Map<String, dynamic> json) {
    return WorkflowToolCardItem(
      toolName: (json['tool_name'] as String?) ?? '',
      title: (json['title'] as String?) ?? '',
      state: (json['state'] as String?) ?? 'output-available',
      summary: (json['summary'] as String?) ?? '',
    );
  }
}

class ProposedAssistantAction {
  const ProposedAssistantAction({
    required this.kind,
    required this.title,
    required this.description,
    required this.priority,
    required this.unitId,
    required this.categoryId,
    required this.commercialCategory,
  });

  final String kind;
  final String title;
  final String description;
  final String? priority;
  final String? unitId;
  final String? categoryId;
  final String? commercialCategory;

  Map<String, dynamic> toJson() => <String, dynamic>{
        'kind': kind,
        'title': title,
        'description': description,
        if (priority != null) 'priority': priority,
        if (unitId != null) 'unit_id': unitId,
        if (categoryId != null) 'category_id': categoryId,
        if (commercialCategory != null)
          'commercial_category': commercialCategory,
      };

  factory ProposedAssistantAction.fromJson(Map<String, dynamic> json) {
    return ProposedAssistantAction(
      kind: (json['kind'] as String?) ?? '',
      title: (json['title'] as String?) ?? '',
      description: (json['description'] as String?) ?? '',
      priority: json['priority'] as String?,
      unitId: json['unit_id'] as String?,
      categoryId: json['category_id'] as String?,
      commercialCategory: json['commercial_category'] as String?,
    );
  }
}

class WorkflowCheckpointItem {
  const WorkflowCheckpointItem({
    required this.checkpointId,
    required this.node,
    required this.status,
    required this.actionKind,
    required this.collectedSlots,
    required this.createdRequestId,
    required this.createdRequestCode,
    required this.createdProposalId,
    required this.createdProposalCode,
  });

  final String checkpointId;
  final String node;
  final String status;
  final String actionKind;
  final Map<String, dynamic> collectedSlots;
  final String? createdRequestId;
  final String? createdRequestCode;
  final String? createdProposalId;
  final String? createdProposalCode;

  bool get isAwaitingApproval => status == 'AWAITING_APPROVAL';

  factory WorkflowCheckpointItem.fromJson(Map<String, dynamic> json) {
    final slots = json['collected_slots'];
    return WorkflowCheckpointItem(
      checkpointId: (json['checkpoint_id'] as String?) ?? '',
      node: (json['node'] as String?) ?? '',
      status: (json['status'] as String?) ?? 'IDLE',
      actionKind: (json['action_kind'] as String?) ?? '',
      collectedSlots: slots is Map<String, dynamic>
          ? slots
          : const <String, dynamic>{},
      createdRequestId: json['created_request_id'] as String?,
      createdRequestCode: json['created_request_code'] as String?,
      createdProposalId: json['created_proposal_id'] as String?,
      createdProposalCode: json['created_proposal_code'] as String?,
    );
  }
}

class AssistantChatTurn {
  const AssistantChatTurn({
    required this.role,
    required this.content,
    this.citations = const <WorkflowCitation>[],
    this.proposedAction,
    this.toolCards = const <WorkflowToolCardItem>[],
    this.isStreaming = false,
  });

  final String role;
  final String content;
  final List<WorkflowCitation> citations;
  final ProposedAssistantAction? proposedAction;
  final List<WorkflowToolCardItem> toolCards;
  final bool isStreaming;

  AssistantChatTurn copyWith({
    String? content,
    List<WorkflowCitation>? citations,
    ProposedAssistantAction? proposedAction,
    List<WorkflowToolCardItem>? toolCards,
    bool? isStreaming,
  }) {
    return AssistantChatTurn(
      role: role,
      content: content ?? this.content,
      citations: citations ?? this.citations,
      proposedAction: proposedAction ?? this.proposedAction,
      toolCards: toolCards ?? this.toolCards,
      isStreaming: isStreaming ?? this.isStreaming,
    );
  }

  Map<String, dynamic> toStorageJson() => <String, dynamic>{
        'role': role,
        'content': content,
        'citations': citations.map((c) => c.toJson()).toList(growable: false),
        if (proposedAction != null)
          'proposed_action': proposedAction!.toJson(),
      };

  factory AssistantChatTurn.fromStorageJson(Map<String, dynamic> json) {
    final rawCitations = json['citations'];
    final rawAction = json['proposed_action'];
    return AssistantChatTurn(
      role: (json['role'] as String?) ?? 'assistant',
      content: (json['content'] as String?) ?? '',
      citations: rawCitations is List<dynamic>
          ? rawCitations
              .whereType<Map<String, dynamic>>()
              .map(WorkflowCitation.fromJson)
              .toList(growable: false)
          : const <WorkflowCitation>[],
      proposedAction: rawAction is Map<String, dynamic>
          ? ProposedAssistantAction.fromJson(rawAction)
          : null,
    );
  }
}

class KnowledgeAnswerResult {
  const KnowledgeAnswerResult({
    required this.reply,
    required this.citations,
    required this.needsHandoff,
    required this.detectedLanguage,
  });

  final String reply;
  final List<WorkflowCitation> citations;
  final bool needsHandoff;
  final String detectedLanguage;

  factory KnowledgeAnswerResult.fromJson(Map<String, dynamic> json) {
    final rawCitations = json['citations'];
    return KnowledgeAnswerResult(
      reply: (json['reply'] as String?) ?? '',
      citations: rawCitations is List<dynamic>
          ? rawCitations
              .whereType<Map<String, dynamic>>()
              .map(WorkflowCitation.fromJson)
              .toList(growable: false)
          : const <WorkflowCitation>[],
      needsHandoff: (json['needs_handoff'] as bool?) ?? false,
      detectedLanguage: (json['detected_language'] as String?) ?? 'vi',
    );
  }
}

class CitationSourceDetail {
  const CitationSourceDetail({
    required this.title,
    required this.body,
    required this.citedVersion,
    required this.currentVersion,
  });

  final String title;
  final String body;
  final int citedVersion;
  final int? currentVersion;

  bool get versionChanged =>
      currentVersion != null && currentVersion != citedVersion;
}
