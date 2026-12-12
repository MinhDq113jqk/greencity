class CommercialBusinessItem {
  const CommercialBusinessItem({
    required this.id,
    required this.code,
    required this.buildingId,
    required this.buildingCode,
    required this.buildingName,
    required this.spaceCode,
    required this.brandName,
    required this.category,
    required this.description,
    required this.serviceTags,
    required this.openState,
    required this.todayHours,
    required this.minutesUntilClose,
    required this.hotline,
    required this.contactEmail,
    required this.floorLabel,
    required this.wayfindingNote,
    required this.residentPerk,
    required this.verifiedPermitTypes,
    required this.verifiedBadge,
    required this.recommendationScore,
    required this.recommendationReasons,
  });

  final String id;
  final String code;
  final String buildingId;
  final String buildingCode;
  final String buildingName;
  final String spaceCode;
  final String brandName;
  final String category;
  final String description;
  final List<String> serviceTags;
  final String openState;
  final String todayHours;
  final int? minutesUntilClose;
  final String hotline;
  final String contactEmail;
  final String floorLabel;
  final String wayfindingNote;
  final String residentPerk;
  final List<String> verifiedPermitTypes;
  final bool verifiedBadge;
  final double? recommendationScore;
  final List<String> recommendationReasons;

  String get locationLabel {
    final parts = <String>[
      if (buildingCode.isNotEmpty) buildingCode,
      if (floorLabel.isNotEmpty) floorLabel,
      if (spaceCode.isNotEmpty) spaceCode,
    ];
    return parts.join(' · ');
  }

  factory CommercialBusinessItem.fromJson(Map<String, dynamic> json) {
    final rawTags = json['service_tags'];
    final rawPermits = json['verified_permit_types'];
    final rawReasons = json['recommendation_reasons'];
    final rawScore = json['recommendation_score'];
    return CommercialBusinessItem(
      id: (json['id'] as String?) ?? '',
      code: (json['code'] as String?) ?? '',
      buildingId: (json['building_id'] as String?) ?? '',
      buildingCode: (json['building_code'] as String?) ?? '',
      buildingName: (json['building_name'] as String?) ?? '',
      spaceCode: (json['space_code'] as String?) ?? '',
      brandName: (json['brand_name'] as String?) ?? '',
      category: (json['category'] as String?) ?? 'OTHER',
      description: (json['description'] as String?) ?? '',
      serviceTags: rawTags is List<dynamic>
          ? rawTags.map((item) => item.toString()).toList(growable: false)
          : const <String>[],
      openState: (json['open_state'] as String?) ?? '',
      todayHours: (json['today_hours'] as String?) ?? '',
      minutesUntilClose: (json['minutes_until_close'] as num?)?.toInt(),
      hotline: (json['hotline'] as String?) ?? '',
      contactEmail: (json['contact_email'] as String?) ?? '',
      floorLabel: (json['floor_label'] as String?) ?? '',
      wayfindingNote: (json['wayfinding_note'] as String?) ?? '',
      residentPerk: (json['resident_perk'] as String?) ?? '',
      verifiedPermitTypes: rawPermits is List<dynamic>
          ? rawPermits.map((item) => item.toString()).toList(growable: false)
          : const <String>[],
      verifiedBadge: (json['verified_badge'] as bool?) ?? false,
      recommendationScore: rawScore is num ? rawScore.toDouble() : null,
      recommendationReasons: rawReasons is List<dynamic>
          ? rawReasons.map((item) => item.toString()).toList(growable: false)
          : const <String>[],
    );
  }
}

class AmenityProposalItem {
  const AmenityProposalItem({
    required this.id,
    required this.version,
    required this.code,
    required this.category,
    required this.title,
    required this.description,
    required this.preferredHoursNote,
    required this.targetBuildingId,
    required this.targetBuildingCode,
    required this.targetBuildingName,
    required this.supportedUnitsCount,
    required this.surveyThresholdUnits,
    required this.reachedSurveyThreshold,
    required this.progressLabel,
    required this.viewerUnitSupported,
    required this.status,
    required this.staffResponseNote,
    required this.fulfilledBusinessId,
    required this.fulfilledBusinessBrand,
    required this.createdAt,
    required this.similarityScore,
  });

  final String id;
  final int version;
  final String code;
  final String category;
  final String title;
  final String description;
  final String preferredHoursNote;
  final String? targetBuildingId;
  final String targetBuildingCode;
  final String targetBuildingName;
  final int supportedUnitsCount;
  final int surveyThresholdUnits;
  final bool reachedSurveyThreshold;
  final String progressLabel;
  final bool viewerUnitSupported;
  final String status;
  final String staffResponseNote;
  final String? fulfilledBusinessId;
  final String fulfilledBusinessBrand;
  final String createdAt;
  final double? similarityScore;

  bool get canVote =>
      status == 'OPEN' || status == 'UNDER_STUDY' || status == 'LEASING_OPEN';

  factory AmenityProposalItem.fromJson(Map<String, dynamic> json) {
    final rawSimilarity = json['similarity_score'];
    return AmenityProposalItem(
      id: (json['id'] as String?) ?? '',
      version: (json['version'] as num?)?.toInt() ?? 1,
      code: (json['code'] as String?) ?? '',
      category: (json['category'] as String?) ?? 'OTHER',
      title: (json['title'] as String?) ?? '',
      description: (json['description'] as String?) ?? '',
      preferredHoursNote: (json['preferred_hours_note'] as String?) ?? '',
      targetBuildingId: json['target_building_id'] as String?,
      targetBuildingCode: (json['target_building_code'] as String?) ?? '',
      targetBuildingName: (json['target_building_name'] as String?) ?? '',
      supportedUnitsCount:
          (json['supported_units_count'] as num?)?.toInt() ?? 0,
      surveyThresholdUnits:
          (json['survey_threshold_units'] as num?)?.toInt() ?? 1,
      reachedSurveyThreshold:
          (json['reached_survey_threshold'] as bool?) ?? false,
      progressLabel: (json['progress_label'] as String?) ?? '',
      viewerUnitSupported: (json['viewer_unit_supported'] as bool?) ?? false,
      status: (json['status'] as String?) ?? 'OPEN',
      staffResponseNote: (json['staff_response_note'] as String?) ?? '',
      fulfilledBusinessId: json['fulfilled_business_id'] as String?,
      fulfilledBusinessBrand:
          (json['fulfilled_business_brand'] as String?) ?? '',
      createdAt: (json['created_at'] as String?) ?? '',
      similarityScore: rawSimilarity is num ? rawSimilarity.toDouble() : null,
    );
  }
}
