class ServiceCategoryOption {
  const ServiceCategoryOption({
    required this.id,
    required this.code,
    required this.name,
    this.buildingId,
  });

  final String id;
  final String code;
  final String name;
  final String? buildingId;

  factory ServiceCategoryOption.fromJson(Map<String, dynamic> json) {
    return ServiceCategoryOption(
      id: (json['id'] as String?) ?? '',
      code: (json['code'] as String?) ?? '',
      name: (json['name'] as String?) ?? '',
      buildingId: json['building_id'] as String?,
    );
  }
}

class ServiceRequestFormOptions {
  const ServiceRequestFormOptions({
    required this.categories,
  });

  static const ServiceRequestFormOptions empty = ServiceRequestFormOptions(
    categories: <ServiceCategoryOption>[],
  );

  final List<ServiceCategoryOption> categories;

  List<ServiceCategoryOption> categoriesForBuilding(String? buildingId) {
    return categories
        .where(
          (category) =>
              category.buildingId == null ||
              buildingId == null ||
              category.buildingId == buildingId,
        )
        .toList(growable: false);
  }

  factory ServiceRequestFormOptions.fromJson(Map<String, dynamic> json) {
    final categories =
        (json['categories'] as List<dynamic>? ?? const <dynamic>[])
            .whereType<Map<String, dynamic>>()
            .map(ServiceCategoryOption.fromJson)
            .toList(growable: false);
    return ServiceRequestFormOptions(categories: categories);
  }
}

class RepairAppointmentView {
  const RepairAppointmentView({
    required this.id,
    required this.serviceRequestId,
    required this.unitId,
    required this.buildingId,
    required this.startsAt,
    required this.endsAt,
    required this.status,
    required this.version,
    this.assignedStaffName,
    this.proposedByName,
    this.staffNote,
    this.residentRequestedStartsAt,
    this.residentRequestedEndsAt,
    this.residentNote,
    this.confirmedByName,
    this.confirmedAt,
    this.cancelledAt,
    this.cancelReason,
  });

  final String id;
  final String serviceRequestId;
  final String unitId;
  final String buildingId;
  final DateTime startsAt;
  final DateTime endsAt;
  final String status;
  final int version;
  final String? assignedStaffName;
  final String? proposedByName;
  final String? staffNote;
  final DateTime? residentRequestedStartsAt;
  final DateTime? residentRequestedEndsAt;
  final String? residentNote;
  final String? confirmedByName;
  final String? confirmedAt;
  final String? cancelledAt;
  final String? cancelReason;

  bool get canResidentRespond =>
      status == 'PROPOSED' || status == 'RESCHEDULE_REQUESTED';

  factory RepairAppointmentView.fromJson(Map<String, dynamic> json) {
    return RepairAppointmentView(
      id: (json['id'] as String?) ?? '',
      serviceRequestId: (json['service_request_id'] as String?) ?? '',
      unitId: (json['unit_id'] as String?) ?? '',
      buildingId: (json['building_id'] as String?) ?? '',
      startsAt: _parseDateTime(json['starts_at']) ?? DateTime.now().toUtc(),
      endsAt: _parseDateTime(json['ends_at']) ?? DateTime.now().toUtc(),
      status: (json['status'] as String?) ?? 'PROPOSED',
      version: (json['version'] as int?) ?? 1,
      assignedStaffName: json['assigned_staff_name'] as String?,
      proposedByName: json['proposed_by_name'] as String?,
      staffNote: json['staff_note'] as String?,
      residentRequestedStartsAt:
          _parseDateTime(json['resident_requested_starts_at']),
      residentRequestedEndsAt:
          _parseDateTime(json['resident_requested_ends_at']),
      residentNote: json['resident_note'] as String?,
      confirmedByName: json['confirmed_by_name'] as String?,
      confirmedAt: json['confirmed_at'] as String?,
      cancelledAt: json['cancelled_at'] as String?,
      cancelReason: json['cancel_reason'] as String?,
    );
  }
}

class ResidentRequestResult {
  const ResidentRequestResult({
    this.summary,
    this.photoId,
  });

  final String? summary;
  final String? photoId;

  factory ResidentRequestResult.fromJson(Map<String, dynamic> json) {
    return ResidentRequestResult(
      summary: json['summary'] as String?,
      photoId: json['photo_id'] as String?,
    );
  }
}

class PreviousRequestResult {
  const PreviousRequestResult({
    required this.id,
    required this.publishedAt,
    this.summary,
    this.photoId,
  });

  final String id;
  final DateTime publishedAt;
  final String? summary;
  final String? photoId;

  factory PreviousRequestResult.fromJson(Map<String, dynamic> json) {
    return PreviousRequestResult(
      id: (json['id'] as String?) ?? '',
      publishedAt:
          _parseDateTime(json['published_at']) ?? DateTime.now().toUtc(),
      summary: json['summary'] as String?,
      photoId: json['photo_id'] as String?,
    );
  }
}

class ResidentRecheckView {
  const ResidentRecheckView({
    required this.id,
    required this.state,
    required this.message,
    required this.requestedAt,
    this.photoId,
    this.reviewNote,
    this.workOrderId,
  });

  final String id;
  final String state;
  final String message;
  final DateTime requestedAt;
  final String? photoId;
  final String? reviewNote;
  final String? workOrderId;

  factory ResidentRecheckView.fromJson(Map<String, dynamic> json) {
    return ResidentRecheckView(
      id: (json['id'] as String?) ?? '',
      state: (json['state'] as String?) ?? 'PENDING',
      message: (json['message'] as String?) ?? '',
      requestedAt:
          _parseDateTime(json['requested_at']) ?? DateTime.now().toUtc(),
      photoId: json['photo_id'] as String?,
      reviewNote: json['review_note'] as String?,
      workOrderId: json['work_order_id'] as String?,
    );
  }
}

class ServiceRequestItem {
  const ServiceRequestItem({
    required this.id,
    required this.code,
    required this.unitId,
    required this.categoryId,
    required this.title,
    required this.description,
    required this.priority,
    required this.status,
    required this.version,
    required this.createdAt,
    required this.updatedAt,
    required this.slaDeadline,
    this.technicalStage,
    this.residentResult,
    this.previousResults = const <PreviousRequestResult>[],
    this.residentRecheck,
    this.repairAppointment,
    this.slaBreachedAt,
    this.resolvedAt,
    this.closedAt,
  });

  final String id;
  final String code;
  final String unitId;
  final String categoryId;
  final String title;
  final String description;
  final String priority;
  final String status;
  final int version;
  final DateTime createdAt;
  final DateTime updatedAt;
  final DateTime slaDeadline;
  final String? technicalStage;
  final ResidentRequestResult? residentResult;
  final List<PreviousRequestResult> previousResults;
  final ResidentRecheckView? residentRecheck;
  final RepairAppointmentView? repairAppointment;
  final DateTime? slaBreachedAt;
  final DateTime? resolvedAt;
  final DateTime? closedAt;

  bool get canEdit => status == 'NEW' || status == 'WAITING_INFO';

  bool get canRequestRecheck {
    if (status != 'RESOLVED' && status != 'CLOSED') {
      return false;
    }
    if (residentRecheck != null && residentRecheck!.state == 'PENDING') {
      return false;
    }
    if (status == 'RESOLVED' &&
        residentRecheck != null &&
        residentRecheck!.state != 'CLOSED') {
      return false;
    }
    return true;
  }

  factory ServiceRequestItem.fromJson(Map<String, dynamic> json) {
    final result = json['resident_result'];
    final recheck = json['resident_recheck'];
    final appointment = json['repair_appointment'];
    final previous = (json['previous_results'] as List<dynamic>? ?? const <dynamic>[])
        .whereType<Map<String, dynamic>>()
        .map(PreviousRequestResult.fromJson)
        .toList(growable: false);
    return ServiceRequestItem(
      id: (json['id'] as String?) ?? '',
      code: (json['code'] as String?) ?? '',
      unitId: (json['unit_id'] as String?) ?? '',
      categoryId: (json['category_id'] as String?) ?? '',
      title: (json['title'] as String?) ?? '',
      description: (json['description'] as String?) ?? '',
      priority: (json['priority'] as String?) ?? 'MEDIUM',
      status: (json['status'] as String?) ?? 'NEW',
      version: (json['version'] as int?) ?? 1,
      createdAt: _parseDateTime(json['created_at']) ?? DateTime.now().toUtc(),
      updatedAt: _parseDateTime(json['updated_at']) ?? DateTime.now().toUtc(),
      slaDeadline: _parseDateTime(json['sla_deadline']) ?? DateTime.now().toUtc(),
      technicalStage: json['technical_stage'] as String?,
      residentResult: result is Map<String, dynamic>
          ? ResidentRequestResult.fromJson(result)
          : null,
      previousResults: previous,
      residentRecheck: recheck is Map<String, dynamic>
          ? ResidentRecheckView.fromJson(recheck)
          : null,
      repairAppointment: appointment is Map<String, dynamic>
          ? RepairAppointmentView.fromJson(appointment)
          : null,
      slaBreachedAt: _parseDateTime(json['sla_breached_at']),
      resolvedAt: _parseDateTime(json['resolved_at']),
      closedAt: _parseDateTime(json['closed_at']),
    );
  }
}

class ServiceRequestAttachment {
  const ServiceRequestAttachment({
    required this.id,
    required this.originalName,
    required this.mimeType,
    required this.sizeBytes,
    required this.createdAt,
  });

  final String id;
  final String originalName;
  final String mimeType;
  final int sizeBytes;
  final DateTime createdAt;

  factory ServiceRequestAttachment.fromJson(Map<String, dynamic> json) {
    return ServiceRequestAttachment(
      id: (json['id'] as String?) ?? '',
      originalName: (json['original_name'] as String?) ?? '',
      mimeType: (json['mime_type'] as String?) ?? 'image/jpeg',
      sizeBytes: (json['size_bytes'] as int?) ?? 0,
      createdAt: _parseDateTime(json['created_at']) ?? DateTime.now().toUtc(),
    );
  }
}

class ServiceRequestTimelineEvent {
  const ServiceRequestTimelineEvent({
    required this.id,
    required this.eventType,
    required this.action,
    required this.createdAt,
    this.beforeStatus,
    this.afterStatus,
    this.beforePriority,
    this.afterPriority,
  });

  final String id;
  final String eventType;
  final String action;
  final String? beforeStatus;
  final String? afterStatus;
  final String? beforePriority;
  final String? afterPriority;
  final DateTime createdAt;

  factory ServiceRequestTimelineEvent.fromJson(Map<String, dynamic> json) {
    return ServiceRequestTimelineEvent(
      id: (json['id'] as String?) ?? '',
      eventType: (json['event_type'] as String?) ?? '',
      action: (json['action'] as String?) ?? '',
      beforeStatus: json['before_status'] as String?,
      afterStatus: json['after_status'] as String?,
      beforePriority: json['before_priority'] as String?,
      afterPriority: json['after_priority'] as String?,
      createdAt: _parseDateTime(json['created_at']) ?? DateTime.now().toUtc(),
    );
  }
}

class PortalRequestMessageItem {
  const PortalRequestMessageItem({
    required this.id,
    required this.action,
    required this.message,
    required this.createdAt,
    this.actorId,
  });

  final String id;
  final String action;
  final String message;
  final DateTime createdAt;
  final String? actorId;

  factory PortalRequestMessageItem.fromJson(Map<String, dynamic> json) {
    return PortalRequestMessageItem(
      id: (json['id'] as String?) ?? '',
      action: (json['action'] as String?) ?? 'REPLY',
      message: (json['message'] as String?) ?? '',
      createdAt: _parseDateTime(json['created_at']) ?? DateTime.now().toUtc(),
      actorId: json['actor_id'] as String?,
    );
  }
}

class RequestMessagesBundle {
  const RequestMessagesBundle({
    required this.items,
    required this.version,
    required this.status,
    required this.complaintOpen,
    required this.canConfirm,
    this.csatScore,
  });

  static const RequestMessagesBundle empty = RequestMessagesBundle(
    items: <PortalRequestMessageItem>[],
    version: 1,
    status: 'NEW',
    complaintOpen: false,
    canConfirm: false,
  );

  final List<PortalRequestMessageItem> items;
  final int version;
  final String status;
  final int? csatScore;
  final bool complaintOpen;
  final bool canConfirm;

  factory RequestMessagesBundle.fromJson(Map<String, dynamic> json) {
    final items = (json['items'] as List<dynamic>? ?? const <dynamic>[])
        .whereType<Map<String, dynamic>>()
        .map(PortalRequestMessageItem.fromJson)
        .toList(growable: false);
    return RequestMessagesBundle(
      items: items,
      version: (json['version'] as int?) ?? 1,
      status: (json['status'] as String?) ?? 'NEW',
      csatScore: json['csat_score'] as int?,
      complaintOpen: json['complaint_open'] == true,
      canConfirm: json['can_confirm'] == true,
    );
  }
}

class ServiceRequestDetailBundle {
  const ServiceRequestDetailBundle({
    required this.request,
    required this.timeline,
    required this.evidence,
    required this.messages,
  });

  final ServiceRequestItem request;
  final List<ServiceRequestTimelineEvent> timeline;
  final List<ServiceRequestAttachment> evidence;
  final RequestMessagesBundle messages;
}

DateTime? _parseDateTime(Object? raw) {
  if (raw is String && raw.isNotEmpty) {
    return DateTime.tryParse(raw);
  }
  return null;
}
