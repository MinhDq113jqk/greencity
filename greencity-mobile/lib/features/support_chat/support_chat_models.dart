import 'dart:typed_data';

class LinkedServiceRequestSummary {
  const LinkedServiceRequestSummary({
    required this.id,
    required this.code,
    required this.title,
    required this.status,
    required this.priority,
    this.appointmentStatus,
    this.appointmentStartsAt,
    this.appointmentEndsAt,
  });

  final String id;
  final String code;
  final String title;
  final String status;
  final String priority;
  final String? appointmentStatus;
  final DateTime? appointmentStartsAt;
  final DateTime? appointmentEndsAt;

  factory LinkedServiceRequestSummary.fromJson(Map<String, dynamic> json) {
    return LinkedServiceRequestSummary(
      id: (json['id'] as String?) ?? '',
      code: (json['code'] as String?) ?? '',
      title: (json['title'] as String?) ?? '',
      status: (json['status'] as String?) ?? '',
      priority: (json['priority'] as String?) ?? '',
      appointmentStatus: json['appointment_status'] as String?,
      appointmentStartsAt: _parseDateTime(json['appointment_starts_at']),
      appointmentEndsAt: _parseDateTime(json['appointment_ends_at']),
    );
  }
}

class SupportChatSummary {
  const SupportChatSummary({
    required this.id,
    required this.unitId,
    required this.unitNumber,
    required this.buildingId,
    required this.buildingCode,
    required this.buildingName,
    required this.status,
    required this.unreadCount,
    required this.lastSequence,
    required this.readSequence,
    required this.incomingCall,
    required this.activeCall,
    this.assignedStaffName,
    this.queuePosition,
    this.lastMessagePreview,
    this.lastMessageAt,
    this.lastSender,
    this.createdAt,
    this.updatedAt,
    this.linkedServiceRequest,
    this.csatScore,
    this.csatComment,
    this.csatSubmittedAt,
  });

  final String id;
  final String unitId;
  final String unitNumber;
  final String buildingId;
  final String buildingCode;
  final String buildingName;
  final String status;
  final String? assignedStaffName;
  final int? queuePosition;
  final int unreadCount;
  final int lastSequence;
  final int readSequence;
  final String? lastMessagePreview;
  final DateTime? lastMessageAt;
  final String? lastSender;
  final DateTime? createdAt;
  final DateTime? updatedAt;
  final bool incomingCall;
  final bool activeCall;
  final LinkedServiceRequestSummary? linkedServiceRequest;
  final int? csatScore;
  final String? csatComment;
  final DateTime? csatSubmittedAt;

  bool get isClosed => status == 'closed';
  bool get isQueued => status == 'queued';
  bool get isAssigned => status == 'assigned';
  bool get canSubmitCsat => isClosed && csatScore == null;

  factory SupportChatSummary.fromJson(Map<String, dynamic> json) {
    final linked = json['linked_service_request'];
    return SupportChatSummary(
      id: (json['id'] as String?) ?? '',
      unitId: (json['unit_id'] as String?) ?? '',
      unitNumber: (json['unit_number'] as String?) ?? '',
      buildingId: (json['building_id'] as String?) ?? '',
      buildingCode: (json['building_code'] as String?) ?? '',
      buildingName: (json['building_name'] as String?) ?? '',
      status: (json['status'] as String?) ?? 'queued',
      assignedStaffName: json['assigned_staff_name'] as String?,
      queuePosition: json['queue_position'] as int?,
      unreadCount: (json['unread_count'] as int?) ?? 0,
      lastSequence: (json['last_sequence'] as int?) ?? 0,
      readSequence: (json['read_sequence'] as int?) ?? 0,
      lastMessagePreview: json['last_message_preview'] as String?,
      lastMessageAt: _parseDateTime(json['last_message_at']),
      lastSender: json['last_sender'] as String?,
      createdAt: _parseDateTime(json['created_at']),
      updatedAt: _parseDateTime(json['updated_at']),
      incomingCall: json['incoming_call'] == true,
      activeCall: json['active_call'] == true,
      linkedServiceRequest: linked is Map<String, dynamic>
          ? LinkedServiceRequestSummary.fromJson(linked)
          : null,
      csatScore: json['csat_score'] as int?,
      csatComment: json['csat_comment'] as String?,
      csatSubmittedAt: _parseDateTime(json['csat_submitted_at']),
    );
  }
}

class SupportInboxState {
  const SupportInboxState({
    required this.voiceEnabled,
    required this.staffOnDutyCount,
    required this.hasStaffOnDuty,
    required this.unreadTotal,
    required this.chats,
  });

  static const SupportInboxState empty = SupportInboxState(
    voiceEnabled: false,
    staffOnDutyCount: 0,
    hasStaffOnDuty: false,
    unreadTotal: 0,
    chats: <SupportChatSummary>[],
  );

  final bool voiceEnabled;
  final int staffOnDutyCount;
  final bool hasStaffOnDuty;
  final int unreadTotal;
  final List<SupportChatSummary> chats;

  factory SupportInboxState.fromJson(Map<String, dynamic> json) {
    final rawChats = (json['chats'] as List<dynamic>? ?? const <dynamic>[])
        .whereType<Map<String, dynamic>>()
        .map(SupportChatSummary.fromJson)
        .toList(growable: false);
    return SupportInboxState(
      voiceEnabled: json['voice_enabled'] == true,
      staffOnDutyCount: (json['staff_on_duty_count'] as int?) ?? 0,
      hasStaffOnDuty: json['has_staff_on_duty'] == true,
      unreadTotal: (json['unread_total'] as int?) ?? 0,
      chats: rawChats,
    );
  }
}

class SupportChatAttachmentMeta {
  const SupportChatAttachmentMeta({
    required this.originalName,
    required this.mimeType,
    required this.sizeBytes,
  });

  final String originalName;
  final String mimeType;
  final int sizeBytes;

  factory SupportChatAttachmentMeta.fromJson(Map<String, dynamic> json) {
    return SupportChatAttachmentMeta(
      originalName: (json['original_name'] as String?) ?? '',
      mimeType: (json['mime_type'] as String?) ?? 'image/jpeg',
      sizeBytes: (json['size_bytes'] as int?) ?? 0,
    );
  }
}

class SupportChatMessageItem {
  const SupportChatMessageItem({
    required this.sequence,
    required this.sender,
    required this.senderName,
    required this.isOwn,
    required this.messageKind,
    required this.body,
    required this.createdAt,
    this.attachment,
  });

  final int sequence;
  final String sender;
  final String senderName;
  final bool isOwn;
  final String messageKind;
  final String body;
  final SupportChatAttachmentMeta? attachment;
  final DateTime createdAt;

  bool get isImage => messageKind == 'image';
  bool get isSystem => messageKind == 'system';

  factory SupportChatMessageItem.fromJson(Map<String, dynamic> json) {
    final rawAttachment = json['attachment'];
    return SupportChatMessageItem(
      sequence: (json['sequence'] as int?) ?? 0,
      sender: (json['sender'] as String?) ?? 'resident',
      senderName: (json['sender_name'] as String?) ?? '',
      isOwn: json['is_own'] == true,
      messageKind: (json['message_kind'] as String?) ?? 'text',
      body: (json['body'] as String?) ?? '',
      attachment: rawAttachment is Map<String, dynamic>
          ? SupportChatAttachmentMeta.fromJson(rawAttachment)
          : null,
      createdAt: _parseDateTime(json['created_at']) ?? DateTime.now().toUtc(),
    );
  }
}

class PendingOutgoingChatMessage {
  const PendingOutgoingChatMessage({
    required this.clientMessageId,
    required this.unitId,
    required this.isImage,
    required this.body,
    required this.failed,
    required this.createdAt,
    this.chatId,
    this.idempotencyKey,
    this.fileName,
    this.mimeType,
    this.bytes,
  });

  final String clientMessageId;
  final String unitId;
  final String? chatId;
  final bool isImage;
  final String body;
  final bool failed;
  final DateTime createdAt;
  final String? idempotencyKey;
  final String? fileName;
  final String? mimeType;
  final Uint8List? bytes;

  PendingOutgoingChatMessage copyWith({
    bool? failed,
    String? chatId,
  }) {
    return PendingOutgoingChatMessage(
      clientMessageId: clientMessageId,
      unitId: unitId,
      chatId: chatId ?? this.chatId,
      isImage: isImage,
      body: body,
      failed: failed ?? this.failed,
      createdAt: createdAt,
      idempotencyKey: idempotencyKey,
      fileName: fileName,
      mimeType: mimeType,
      bytes: bytes,
    );
  }
}

DateTime? _parseDateTime(Object? raw) {
  if (raw is String && raw.isNotEmpty) {
    return DateTime.tryParse(raw);
  }
  return null;
}
