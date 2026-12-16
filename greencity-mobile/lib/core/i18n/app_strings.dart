class AppStrings {
  const AppStrings(this.language);

  final String language;

  bool get isEnglish => language == 'en';

  String get appTitle => 'GreenCity';
  String get residentPortalSubtitle =>
      isEnglish ? 'Resident Portal for Android' : 'Cổng cư dân trên Android';
  String get usernameLabel => isEnglish ? 'Username' : 'Tên đăng nhập';
  String get passwordLabel => isEnglish ? 'Password' : 'Mật khẩu';
  String get usernameRequiredError =>
      isEnglish ? 'Enter your username.' : 'Vui lòng nhập tên đăng nhập.';
  String get passwordRequiredError =>
      isEnglish ? 'Enter your password.' : 'Vui lòng nhập mật khẩu.';
  String get showPasswordAction =>
      isEnglish ? 'Show password' : 'Hiện mật khẩu';
  String get hidePasswordAction =>
      isEnglish ? 'Hide password' : 'Ẩn mật khẩu';
  String get signInButton => isEnglish ? 'Sign in' : 'Đăng nhập';
  String get signingInLabel => isEnglish ? 'Signing in' : 'Đang đăng nhập';
  String get retryButton => isEnglish ? 'Try again' : 'Thử lại';
  String get dismissButton => isEnglish ? 'Close' : 'Đóng';

  String get navHome => isEnglish ? 'Home' : 'Trang chủ';
  String get navServices => isEnglish ? 'Services' : 'Dịch vụ';
  String get navSupport => isEnglish ? 'Support' : 'Hỗ trợ';
  String get navNotifications => isEnglish ? 'Inbox' : 'Thông báo';
  String get navAccount => isEnglish ? 'Account' : 'Tài khoản';

  String get mandatoryPasswordTitle =>
      isEnglish ? 'Password change required' : 'Bắt buộc đổi mật khẩu';
  String get mandatoryPasswordSubtitle => isEnglish
      ? 'Your account requires a new password of at least 12 characters before entering the resident portal.'
      : 'Tài khoản yêu cầu đặt mật khẩu mới tối thiểu 12 ký tự trước khi vào cổng cư dân.';
  String get currentPasswordLabel =>
      isEnglish ? 'Current password' : 'Mật khẩu hiện tại';
  String get newPasswordLabel =>
      isEnglish ? 'New password (minimum 12 characters)' : 'Mật khẩu mới (tối thiểu 12 ký tự)';
  String get confirmPasswordLabel =>
      isEnglish ? 'Confirm new password' : 'Xác nhận mật khẩu mới';
  String get passwordMismatchError =>
      isEnglish ? 'Password confirmation does not match.' : 'Mật khẩu xác nhận chưa trùng khớp.';
  String get passwordTooShortError => isEnglish
      ? 'New password must contain at least 12 characters.'
      : 'Mật khẩu mới cần tối thiểu 12 ký tự.';
  String get updatePasswordButton =>
      isEnglish ? 'Update password' : 'Cập nhật mật khẩu';

  String get blockedPortalTitle =>
      isEnglish ? 'Use the GreenCity Web Portal' : 'Tài khoản ngoài phạm vi ứng dụng cư dân';
  String get backToSignInButton =>
      isEnglish ? 'Back to sign in' : 'Quay về đăng nhập';

  String get activeSiteLabel => isEnglish ? 'Urban area' : 'Khu đô thị';
  String get activeUnitLabel => isEnglish ? 'Apartment' : 'Căn hộ';
  String get noUnitsAssigned => isEnglish
      ? 'No apartment is linked in this urban area.'
      : 'Chưa có căn hộ được liên kết tại khu đô thị này.';

  String get realtimeConnected => isEnglish ? 'Live updates on' : 'Kết nối thời gian thực';
  String get realtimeConnecting => isEnglish ? 'Connecting' : 'Đang kết nối';
  String get realtimeDisconnected => isEnglish ? 'Reconnecting' : 'Mất kết nối tạm thời';

  String get profileSectionTitle =>
      isEnglish ? 'Resident profile' : 'Hồ sơ cư dân';
  String get permissionsSectionTitle =>
      isEnglish ? 'Current apartment permissions' : 'Quyền hiện hành theo căn hộ';
  String get displaySettingsTitle =>
      isEnglish ? 'Display settings' : 'Cài đặt hiển thị';
  String get languageLabel => isEnglish ? 'Language' : 'Ngôn ngữ';
  String get appearanceLabel => isEnglish ? 'Appearance' : 'Chế độ hiển thị';
  String get themeLight => isEnglish ? 'Light' : 'Sáng';
  String get themeDark => isEnglish ? 'Dark' : 'Tối';
  String get themeSystem => isEnglish ? 'Follow device' : 'Theo thiết bị';
  String get themeScheduled => isEnglish ? 'Scheduled' : 'Theo giờ';
  String get securitySectionTitle =>
      isEnglish ? 'Account security' : 'Bảo mật tài khoản';
  String get changePasswordAction =>
      isEnglish ? 'Change password' : 'Đổi mật khẩu';
  String get signOutCurrentDevice =>
      isEnglish ? 'Sign out this device' : 'Đăng xuất thiết bị này';
  String get signOutAllDevices =>
      isEnglish ? 'Sign out all devices' : 'Đăng xuất tất cả thiết bị';

  String get supportStaffTitle =>
      isEnglish ? 'Chat with staff' : 'Nhắn với nhân viên';
  String get supportStaffSubtitle => isEnglish
      ? 'Direct support queue, image evidence, shift handover and voice call when staff is online.'
      : 'Nhắn tin trực tiếp, gửi ảnh, bàn giao ca và gọi thoại khi có nhân viên trực.';
  String get supportAssistantTitle => 'GreenAssistant';
  String get supportAssistantSubtitle => isEnglish
      ? 'Quick Q&A streaming, community guide lookup and multi-step resident assistant.'
      : 'Hỏi nhanh phản hồi theo dòng, tra cứu nội quy và trợ lý đa bước cho cư dân.';

  String get servicesRequestsTitle =>
      isEnglish ? 'Requests & appointments' : 'Yêu cầu và lịch hẹn';
  String get servicesFinanceTitle =>
      isEnglish ? 'Finance & billing' : 'Tài chính và công nợ';
  String get servicesVehiclesTitle =>
      isEnglish ? 'Vehicles & access cards' : 'Xe và thẻ ra vào';
  String get servicesBookingsTitle =>
      isEnglish ? 'Facility bookings' : 'Đặt tiện ích';
  String get servicesAmenitiesTitle =>
      isEnglish ? 'Shops & amenity proposals' : 'Cửa hàng và đề xuất tiện ích';

  String get homeAlertsTitle =>
      isEnglish ? 'Active alerts & maintenance' : 'Cảnh báo và lịch gián đoạn';
  String get homeNewsTitle =>
      isEnglish ? 'Resident newsfeed' : 'Bản tin cư dân';
  String get homeInboxPreviewTitle =>
      isEnglish ? 'Your notifications' : 'Thông báo của bạn';
  String get homeActionStripTitle =>
      isEnglish ? 'Items needing attention' : 'Việc cần xử lý';
  String get homeQuickGuideTitle =>
      isEnglish ? 'Quick start guide (4 steps)' : 'Hướng dẫn dùng nhanh 4 bước';
  String get openCommunityHubButton =>
      isEnglish ? 'Guides, calendar & community' : 'Cẩm nang, lịch và cộng đồng';
  String get openResidentRecordsButton =>
      isEnglish ? 'Visitors & violation records' : 'Khách đến và biên bản vi phạm';
  String get openInboxButton =>
      isEnglish ? 'Open notification inbox' : 'Mở hộp thư thông báo';
  String get viewAllButton => isEnglish ? 'View all' : 'Xem tất cả';
  String get noNewsForScope => isEnglish
      ? 'No published news for the selected apartment yet.'
      : 'Chưa có bản tin cho căn hộ đang xem.';
  String get inboxCaughtUp => isEnglish
      ? 'You have read all recent notifications.'
      : 'Bạn đã xem hết thông báo mới.';
  String get inboxTitle => isEnglish ? 'Notification inbox' : 'Hộp thư thông báo';
  String get filterUnread => isEnglish ? 'Unread' : 'Chưa đọc';
  String get filterAll => isEnglish ? 'All' : 'Tất cả';
  String get loadMoreButton => isEnglish ? 'Load more' : 'Tải thêm';
  String get markReadAction => isEnglish ? 'Mark as read' : 'Đánh dấu đã đọc';
  String get mandatoryAckBadge =>
      isEnglish ? 'Confirmation required' : 'Cần xác nhận bắt buộc';
  String get acknowledgedBadge =>
      isEnglish ? 'Confirmed' : 'Đã xác nhận';
  String get readBadge => isEnglish ? 'Read' : 'Đã đọc';
  String get confirmAckButton =>
      isEnglish ? 'Confirm notification' : 'Xác nhận thông báo';
  String get notificationDetailTitle =>
      isEnglish ? 'Notification details' : 'Chi tiết thông báo';
  String get openLinkedRecordAction =>
      isEnglish ? 'Open linked record' : 'Mở hồ sơ liên kết';
  String get backToInboxAction =>
      isEnglish ? 'Back to inbox' : 'Quay về hộp thư';
  String get linkedObjectUnavailable => isEnglish
      ? 'The linked record is no longer available or outside your current apartment scope. You can safely return to your inbox.'
      : 'Đối tượng liên kết không còn khả dụng hoặc nằm ngoài phạm vi căn hộ hiện tại. Bạn có thể quay về hộp thư an toàn.';
  String get versionChainTitle =>
      isEnglish ? 'Version history' : 'Chuỗi phiên bản';
  String get meetingMinutesTitle =>
      isEnglish ? 'Meeting minutes & decisions' : 'Biên bản và quyết định cuộc họp';
  String get communityResponseTitle =>
      isEnglish ? 'Community participation' : 'Tham gia cộng đồng';
  String get submitResponseButton =>
      isEnglish ? 'Submit response' : 'Gửi phản hồi';
  String get responseRecordedNotice => isEnglish
      ? 'Your apartment response has been recorded.'
      : 'Đã ghi nhận phản hồi của căn hộ.';
  String get voteOwnerOnlyNotice => isEnglish
      ? 'Only apartment owners can cast votes when voting rules are confirmed.'
      : 'Chỉ chủ sở hữu căn hộ mới có quyền biểu quyết khi quy trình biểu quyết đã được xác nhận.';
  String get surveyCommentLabel =>
      isEnglish ? 'Additional comments (optional)' : 'Ý kiến bổ sung (tùy chọn)';
  String get eventQuantityLabel =>
      isEnglish ? 'Number of participants' : 'Số người tham gia';
  String get communityHubTitle =>
      isEnglish ? 'Guides & community' : 'Cẩm nang và cộng đồng';
  String get communityTabPublications =>
      isEnglish ? 'Guides & calendar' : 'Cẩm nang và lịch';
  String get communityTabRecords =>
      isEnglish ? 'Visitors & violations' : 'Khách đến và vi phạm';
  String get noResidentRecords => isEnglish
      ? 'No visitor, contractor, or violation records for this apartment.'
      : 'Chưa có hồ sơ khách đến, nhà thầu hoặc biên bản vi phạm cho căn hộ này.';
  String get hostConfirmAction =>
      isEnglish ? 'Confirm reception' : 'Xác nhận tiếp đón';
  String get explainViolationAction =>
      isEnglish ? 'Submit explanation' : 'Gửi giải trình';
  String get appealViolationAction =>
      isEnglish ? 'Request review' : 'Đề nghị xem xét lại';
  String get actionReasonLabel =>
      isEnglish ? 'Reason or note (minimum 3 characters)' : 'Nội dung ghi nhận (tối thiểu 3 ký tự)';
  String get confirmActionButton => isEnglish ? 'Confirm' : 'Xác nhận';
  String get filterGuides => isEnglish ? 'Guides' : 'Cẩm nang';
  String get filterMeetings => isEnglish ? 'Meetings' : 'Biên bản họp';
  String get filterInteractive =>
      isEnglish ? 'Events & polls' : 'Sự kiện và khảo sát';
  String get filterAlerts => isEnglish ? 'Alerts' : 'Cảnh báo';
  String get paymentDueBannerTitle =>
      isEnglish ? 'Outstanding balance' : 'Nhắc công nợ đến hạn';

  String get supportChatEmptyTitle => isEnglish
      ? 'Start a conversation with support staff'
      : 'Bắt đầu trò chuyện với nhân viên hỗ trợ';
  String get supportChatEmptyBody => isEnglish
      ? 'Send a message or attach a photo below to connect directly without filling out a form.'
      : 'Nhập tin nhắn hoặc gửi ảnh bên dưới để kết nối trực tiếp mà không cần điền biểu mẫu.';
  String get supportStaffOnlineBanner =>
      isEnglish ? 'Support staff on duty' : 'Có nhân viên hỗ trợ đang trực';
  String get supportStaffOfflineBanner => isEnglish
      ? 'No staff currently on duty; your message will be queued.'
      : 'Hiện chưa có nhân viên trực; tin nhắn sẽ vào hàng chờ.';
  String get supportStatusQueued => isEnglish ? 'In queue' : 'Đang chờ tiếp nhận';
  String get supportStatusAssigned => isEnglish ? 'In progress' : 'Đang hỗ trợ';
  String get supportStatusClosed => isEnglish ? 'Ended' : 'Đã kết thúc';
  String get supportComposerHint =>
      isEnglish ? 'Write a message to support staff' : 'Nhập tin nhắn gửi nhân viên hỗ trợ';
  String get supportSendImageTooltip =>
      isEnglish ? 'Send photo (PNG/JPEG, max 10 MB)' : 'Gửi ảnh (PNG/JPEG, tối đa 10 MB)';
  String get supportImageCaptionLabel =>
      isEnglish ? 'Photo caption (optional)' : 'Chú thích ảnh (tùy chọn)';
  String get supportLoadOlderMessages =>
      isEnglish ? 'Load older messages' : 'Tải tin nhắn cũ hơn';
  String get supportClosePrompt => isEnglish
      ? 'End this conversation? You will need to start a new one to send more messages.'
      : 'Kết thúc hội thoại này? Bạn sẽ cần mở hội thoại mới nếu muốn nhắn tiếp.';
  String get supportKeepChat => isEnglish ? 'Keep chatting' : 'Tiếp tục trò chuyện';
  String get supportLatest => isEnglish ? 'Latest message' : 'Tin mới nhất';
  String get supportStartToCall => isEnglish
      ? 'Send a message first. You can call once a staff member accepts the conversation.'
      : 'Hãy gửi tin nhắn trước. Bạn có thể gọi khi nhân viên tiếp nhận hội thoại.';
  String get requestNoMatches => isEnglish
      ? 'No matching requests. Try a different search or filter.'
      : 'Không có yêu cầu phù hợp. Hãy đổi từ khóa hoặc bộ lọc.';
  String get requestClearFilters => isEnglish ? 'Clear filters' : 'Xóa bộ lọc';
  String get requestMissingCategories => isEnglish
      ? 'No request types are available for this building. Try again or contact support.'
      : 'Chưa có loại yêu cầu cho tòa nhà này. Hãy thử lại hoặc liên hệ nhân viên hỗ trợ.';
  String get requestSending => isEnglish ? 'Sending…' : 'Đang gửi…';
  String get requestTooShort => isEnglish ? 'Enter at least 3 characters.' : 'Vui lòng nhập ít nhất 3 ký tự.';
  String get supportCloseConversation =>
      isEnglish ? 'End conversation' : 'Kết thúc hội thoại';
  String get supportStartNewConversation =>
      isEnglish ? 'Start new conversation' : 'Mở hội thoại mới';
  String get supportConversationsHistory =>
      isEnglish ? 'Conversations' : 'Danh sách hội thoại';
  String get supportLinkedRequestTitle =>
      isEnglish ? 'Linked service request' : 'Yêu cầu dịch vụ liên kết';
  String get supportCsatTitle =>
      isEnglish ? 'Rate this support session' : 'Đánh giá mức độ hài lòng';
  String get supportCsatCommentLabel =>
      isEnglish ? 'Comment (optional)' : 'Nhận xét bổ sung (tùy chọn)';
  String get supportCsatSubmit =>
      isEnglish ? 'Submit rating' : 'Gửi đánh giá';
  String get supportCsatRecorded =>
      isEnglish ? 'Thank you for your feedback.' : 'Cảm ơn bạn đã gửi đánh giá.';
  String get supportRetryFailedMessage =>
      isEnglish ? 'Failed to send. Tap to retry.' : 'Gửi chưa thành công. Bấm để thử lại.';
  String get fileTooLargeError => isEnglish
      ? 'The selected image exceeds the 10 MB limit.'
      : 'Ảnh đã chọn vượt quá giới hạn dung lượng 10 MB.';

  String get requestsTitle =>
      isEnglish ? 'Service requests' : 'Yêu cầu dịch vụ';
  String get createRequestAction =>
      isEnglish ? 'New request' : 'Tạo yêu cầu mới';
  String get editRequestAction =>
      isEnglish ? 'Edit request' : 'Chỉnh sửa yêu cầu';
  String get requestEditLockedNotice => isEnglish
      ? 'Editing is locked once staff starts processing this request.'
      : 'Đã khóa chỉnh sửa khi yêu cầu đã chuyển sang bước xử lý.';
  String get requestSearchHint =>
      isEnglish ? 'Search by code or title' : 'Tìm theo mã hoặc tiêu đề';
  String get requestCategoryLabel => isEnglish ? 'Category' : 'Danh mục dịch vụ';
  String get requestTitleLabel => isEnglish ? 'Title' : 'Tiêu đề';
  String get requestDescriptionLabel => isEnglish ? 'Description' : 'Mô tả chi tiết';
  String get requestPriorityLabel => isEnglish ? 'Priority' : 'Mức độ ưu tiên';
  String get requestSubmitButton => isEnglish ? 'Submit request' : 'Gửi yêu cầu';
  String get requestSaveChangesButton =>
      isEnglish ? 'Save changes' : 'Lưu thay đổi';
  String get requestEmptyNotice => isEnglish
      ? 'No service requests found for this apartment.'
      : 'Chưa có yêu cầu dịch vụ nào cho căn hộ này.';
  String get requestEvidenceTitle =>
      isEnglish ? 'Evidence photos' : 'Ảnh bằng chứng hiện trạng';
  String get uploadEvidenceButton =>
      isEnglish ? 'Add evidence photo' : 'Tải ảnh bằng chứng';
  String get requestAppointmentTitle =>
      isEnglish ? 'Repair appointment' : 'Lịch hẹn sửa chữa';
  String get appointmentConfirmButton =>
      isEnglish ? 'Confirm appointment' : 'Xác nhận lịch hẹn';
  String get appointmentRescheduleButton =>
      isEnglish ? 'Request reschedule' : 'Đề nghị đổi lịch';
  String get appointmentReasonLabel =>
      isEnglish ? 'Reason for reschedule' : 'Lý do đổi lịch (tối thiểu 3 ký tự)';
  String get appointmentNoteLabel =>
      isEnglish ? 'Note (optional)' : 'Ghi chú cho kỹ thuật (tùy chọn)';
  String get requestResultTitle =>
      isEnglish ? 'Published resolution result' : 'Kết quả xử lý hiện tại';
  String get requestPreviousResultsTitle =>
      isEnglish ? 'Previous resolution rounds' : 'Lịch sử các kết quả xử lý trước';
  String get confirmResolutionButton =>
      isEnglish ? 'Confirm resolved' : 'Xác nhận kết quả';
  String get stillHasIssueButton =>
      isEnglish ? 'Still has issue' : 'Vẫn còn sự cố';
  String get recheckDialogTitle =>
      isEnglish ? 'Request re-inspection' : 'Yêu cầu kiểm tra lại';
  String get recheckReasonLabel =>
      isEnglish ? 'Describe remaining issue' : 'Mô tả sự cố còn tồn tại (tối thiểu 3 ký tự)';
  String get recheckAttachPhotoButton =>
      isEnglish ? 'Attach photo (optional)' : 'Đính kèm ảnh hiện trạng (tùy chọn)';
  String get rateRequestButton =>
      isEnglish ? 'Rate service quality' : 'Đánh giá chất lượng xử lý';
  String get submitComplaintButton =>
      isEnglish ? 'Service complaint' : 'Khiếu nại cách phục vụ';
  String get complaintOpenBadge => isEnglish
      ? 'Service complaint under review'
      : 'Khiếu nại phục vụ đang được xem xét';
  String get complaintReasonLabel => isEnglish
      ? 'Describe service quality complaint'
      : 'Nội dung khiếu nại về cách phục vụ (tối thiểu 3 ký tự)';
  String get requestMessagesTitle =>
      isEnglish ? 'Conversation & updates' : 'Trao đổi bổ sung';
  String get requestReplyHint =>
      isEnglish ? 'Add supplemental note' : 'Nhập nội dung trao đổi bổ sung';
  String get requestTimelineTitle =>
      isEnglish ? 'Processing timeline' : 'Dòng thời gian xử lý';
  String get sendButton => isEnglish ? 'Send' : 'Gửi';
  String get noRequestsPermission => isEnglish
      ? 'This apartment does not include service request permissions.'
      : 'Căn hộ hiện tại không có quyền gửi yêu cầu dịch vụ.';

  String get preLoginEntryButton => isEnglish
      ? 'Register, activate or recover account'
      : 'Đăng ký cư dân, kích hoạt hoặc khôi phục tài khoản';
  String get preLoginTitle => isEnglish
      ? 'Resident onboarding & recovery'
      : 'Đăng ký, kích hoạt và khôi phục';
  String get preLoginTabRegister => isEnglish ? 'Register' : 'Đăng ký';
  String get preLoginTabTrack => isEnglish ? 'Track' : 'Tra cứu';
  String get preLoginTabActivate => isEnglish ? 'Activate' : 'Kích hoạt';
  String get preLoginTabRecover => isEnglish ? 'Recover' : 'Khôi phục';
  String get apartmentLinkCodeLabel =>
      isEnglish ? 'Apartment link code (optional)' : 'Mã liên kết căn hộ (tùy chọn)';
  String get resolveLinkButton =>
      isEnglish ? 'Apply link code' : 'Áp dụng mã liên kết';
  String get siteCodeLabel => isEnglish ? 'Urban area code' : 'Mã khu đô thị';
  String get buildingCodeLabel => isEnglish ? 'Building code' : 'Mã tòa nhà';
  String get unitNumberLabel => isEnglish ? 'Apartment number' : 'Số căn hộ';
  String get fullNameLabel => isEnglish ? 'Full name' : 'Họ và tên';
  String get birthDateLabel =>
      isEnglish ? 'Date of birth (YYYY-MM-DD)' : 'Ngày sinh (YYYY-MM-DD)';
  String get identityTypeLabel =>
      isEnglish ? 'Identity document type' : 'Loại giấy tờ định danh';
  String get identityNumberLabel =>
      isEnglish ? 'Identity number' : 'Số giấy tờ định danh';
  String get phoneLabel => isEnglish ? 'Phone number' : 'Số điện thoại';
  String get emailLabel => isEnglish ? 'Email address' : 'Địa chỉ thư điện tử';
  String get relationshipTypeLabel =>
      isEnglish ? 'Relationship' : 'Quan hệ cư trú';
  String get residencyTypeLabel =>
      isEnglish ? 'Residency status' : 'Loại hình cư trú';
  String get registrationIdLabel =>
      isEnglish ? 'Registration ID' : 'Mã hồ sơ đăng ký';
  String get trackingCodeLabel =>
      isEnglish ? 'Private tracking code' : 'Mã tra cứu riêng';
  String get registrationSubmittedTitle => isEnglish
      ? 'Registration submitted. Save both codes below carefully.'
      : 'Đã gửi hồ sơ đăng ký. Hãy lưu kỹ hai mã dưới đây.';
  String get trackRegistrationButton =>
      isEnglish ? 'Check status' : 'Tra cứu trạng thái';
  String get supplementNoteLabel =>
      isEnglish ? 'Supplemental information' : 'Nội dung bổ sung hồ sơ';
  String get sendSupplementButton =>
      isEnglish ? 'Submit supplement' : 'Gửi bổ sung hồ sơ';
  String get activationTokenLabel =>
      isEnglish ? 'Activation token' : 'Mã kích hoạt';
  String get activateAccountButton =>
      isEnglish ? 'Activate resident account' : 'Kích hoạt tài khoản cư dân';
  String get invitationSectionTitle =>
      isEnglish ? 'Accept account invitation' : 'Kích hoạt tài khoản theo lời mời';
  String get invitationIdLabel => isEnglish ? 'Invitation ID' : 'Mã lời mời';
  String get acceptInvitationButton =>
      isEnglish ? 'Accept invitation' : 'Chấp nhận lời mời';
  String get recoveryRequestTitle =>
      isEnglish ? 'Step 1: Request recovery' : 'Bước 1: Gửi yêu cầu khôi phục';
  String get recoveryCompleteTitle => isEnglish
      ? 'Step 2: Complete recovery with OTP'
      : 'Bước 2: Hoàn tất khôi phục bằng mã xác minh';
  String get recoveryRequestIdLabel =>
      isEnglish ? 'Recovery request ID' : 'Mã yêu cầu khôi phục';
  String get recoveryTokenLabel =>
      isEnglish ? 'Verification token' : 'Mã xác minh nhận qua thư';
  String get submitRecoveryRequestButton =>
      isEnglish ? 'Send recovery request' : 'Gửi yêu cầu khôi phục';
  String get completeRecoveryButton =>
      isEnglish ? 'Reset password' : 'Đặt lại mật khẩu';

  String get ownerApartmentLinksTitle =>
      isEnglish ? 'Apartment links & approvals' : 'Liên kết căn hộ và phê duyệt';
  String get generateApartmentLinkButton =>
      isEnglish ? 'Generate shareable apartment link' : 'Tạo liên kết chia sẻ căn hộ';
  String get copyLinkButton => isEnglish ? 'Copy link' : 'Sao chép liên kết';
  String get copiedNotice => isEnglish ? 'Copied to clipboard.' : 'Đã sao chép.';
  String get ownerPendingLinksTitle => isEnglish
      ? 'Pending resident link requests'
      : 'Yêu cầu liên kết căn hộ chờ chủ sở hữu duyệt';
  String get ownerConfirmButton =>
      isEnglish ? 'Approve link' : 'Xác nhận liên kết';
  String get ownerConfirmedBadge =>
      isEnglish ? 'Owner confirmed' : 'Chủ sở hữu đã xác nhận';
  String get linkAnotherUnitTitle =>
      isEnglish ? 'Link another apartment' : 'Đề nghị liên kết thêm căn hộ';

  String get editFullNameAction =>
      isEnglish ? 'Change full name' : 'Đổi họ và tên';
  String get changeEmailAction =>
      isEnglish ? 'Change verified email' : 'Đổi thư điện tử xác minh';
  String get preferredTranslationLanguageLabel =>
      isEnglish ? 'Preferred translation language' : 'Ngôn ngữ dịch tự động ưu tiên';
  String get requestEmailOtpButton =>
      isEnglish ? 'Send verification code' : 'Gửi mã xác minh tới thư mới';
  String get confirmEmailOtpButton =>
      isEnglish ? 'Verify email and sign out' : 'Xác minh thư mới và đăng xuất';
  String get newEmailLabel =>
      isEnglish ? 'New email address' : 'Địa chỉ thư điện tử mới';

  String get servicesDossiersTitle =>
      isEnglish ? 'Resident & property dossiers' : 'Hồ sơ cư dân và bất động sản';
  String get servicesPropertyDocsTitle =>
      isEnglish ? 'Leases, history & documents' : 'Hợp đồng, lịch sử và tài liệu';
  String get createDossierAction =>
      isEnglish ? 'New dossier' : 'Lập hồ sơ mới';
  String get dossierKindLabel => isEnglish ? 'Dossier type' : 'Loại hồ sơ';
  String get dossierTitleLabel => isEnglish ? 'Dossier title' : 'Tiêu đề hồ sơ';
  String get validFromLabel =>
      isEnglish ? 'Effective from (YYYY-MM-DD)' : 'Hiệu lực từ ngày (YYYY-MM-DD)';
  String get validToLabel =>
      isEnglish ? 'Effective until (YYYY-MM-DD)' : 'Hiệu lực đến ngày (YYYY-MM-DD)';
  String get cancelDossierAction => isEnglish ? 'Cancel dossier' : 'Hủy hồ sơ';
  String get attachProofDocumentAction =>
      isEnglish ? 'Attach proof document' : 'Bổ sung tài liệu minh chứng';
  String get leasesTabTitle => isEnglish ? 'Leases' : 'Hợp đồng thuê';
  String get unitHistoryTabTitle => isEnglish ? 'Unit history' : 'Lịch sử căn hộ';
  String get documentsTabTitle => isEnglish ? 'Documents & ZIP' : 'Tài liệu và ZIP';
  String get uploadDocumentButton =>
      isEnglish ? 'Upload document (PDF/PNG/JPEG)' : 'Tải lên tài liệu (PDF/PNG/JPEG)';
  String get replaceDocumentButton =>
      isEnglish ? 'Upload new version' : 'Tải phiên bản thay thế';
  String get openDocumentButton =>
      isEnglish ? 'Download and open' : 'Tải xuống và mở';
  String get exportZipButton =>
      isEnglish ? 'Export selected ZIP' : 'Xuất bộ nén ZIP đã chọn';
  String get zipLimitNotice => isEnglish
      ? 'Select 1 to 20 documents (maximum 20 MB total).'
      : 'Chọn từ 1 đến 20 tài liệu (tổng dung lượng tối đa 20 MB).';

  String get vehiclesTabTitle => isEnglish ? 'Vehicles' : 'Phương tiện';
  String get accessCardsTabTitle => isEnglish ? 'Access cards' : 'Thẻ ra vào';
  String get registerVehicleButton =>
      isEnglish ? 'Register vehicle' : 'Đăng ký phương tiện';
  String get parkingLotLabel => isEnglish ? 'Parking lot' : 'Bãi đỗ xe';
  String get licensePlateLabel => isEnglish ? 'License plate' : 'Biển số xe';
  String get vehicleTypeLabel => isEnglish ? 'Vehicle type' : 'Loại xe';
  String get confirmSlotAction =>
      isEnglish ? 'Confirm offered slot' : 'Xác nhận suất đỗ';
  String get pauseVehicleAction => isEnglish ? 'Pause' : 'Tạm dừng';
  String get resumeVehicleAction => isEnglish ? 'Resume' : 'Tiếp tục';
  String get cancelVehicleAction => isEnglish ? 'Cancel' : 'Hủy đăng ký';
  String get reportLostCardAction =>
      isEnglish ? 'Report lost / emergency lock' : 'Báo mất hoặc khóa khẩn cấp';

  String get bookingsTabFacilities =>
      isEnglish ? 'Facilities' : 'Tiện ích khả dụng';
  String get bookingsTabMyBookings =>
      isEnglish ? 'My bookings' : 'Lượt đặt của tôi';
  String get checkAvailabilityButton =>
      isEnglish ? 'Check availability' : 'Kiểm tra chỗ trống';
  String get bookFacilityButton =>
      isEnglish ? 'Reserve slot' : 'Đặt tiện ích';
  String get confirmBookingDepositButton =>
      isEnglish ? 'Confirm deposit' : 'Xác nhận cọc';
  String get cancelBookingButton =>
      isEnglish ? 'Cancel booking' : 'Hủy lượt đặt';
  String get closuresTitle =>
      isEnglish ? 'Scheduled closures' : 'Lịch đóng cửa và bảo trì';

  String get commercialTitle =>
      isEnglish ? 'Shops & amenity proposals' : 'Cửa hàng và đề xuất tiện ích';
  String get shopsDirectoryTab =>
      isEnglish ? 'Shops & perks' : 'Cửa hàng và ưu đãi';
  String get amenityProposalsTab =>
      isEnglish ? 'Amenity proposals' : 'Đề xuất tiện ích';
  String get recommendedShopsTitle =>
      isEnglish ? 'Recommended for your apartment' : 'Gợi ý phù hợp cho bạn';
  String get reportShopAction =>
      isEnglish ? 'Report shop issue' : 'Phản ánh cửa hàng';
  String get verifiedBusinessBadge =>
      isEnglish ? 'Verified permit' : 'Đã xác minh giấy phép';
  String get createProposalButton =>
      isEnglish ? 'New proposal' : 'Tạo đề xuất tiện ích';
  String get checkSimilarButton =>
      isEnglish ? 'Check similar proposals' : 'Kiểm tra đề xuất tương tự';
  String get voteProposalButton => isEnglish ? 'Support' : 'Ủng hộ';
  String get withdrawVoteButton => isEnglish ? 'Withdraw vote' : 'Rút phiếu';

  String get notificationPrefsTitle =>
      isEnglish ? 'Notification preferences' : 'Tùy chọn nhận thông báo';
  String get mandatoryCategoryLockedNote => isEnglish
      ? 'Mandatory for safety and billing (cannot be disabled).'
      : 'Bắt buộc cho tài chính và an toàn (không thể tắt).';
  String get scheduledLightFromLabel =>
      isEnglish ? 'Light theme starts' : 'Giờ chuyển giao diện sáng';
  String get scheduledDarkFromLabel =>
      isEnglish ? 'Dark theme starts' : 'Giờ chuyển giao diện tối';

  String get financeTabOverview =>
      isEnglish ? 'Billing & AR' : 'Công nợ và hóa đơn';
  String get financeTabPayments =>
      isEnglish ? 'Payments' : 'Thanh toán';
  String get financeTabAddons =>
      isEnglish ? 'Add-on services' : 'Dịch vụ bổ sung';
  String get financeTabDeposits =>
      isEnglish ? 'Deposits' : 'Hồ sơ cọc';
  String get totalArBalanceLabel =>
      isEnglish ? 'Current AR balance' : 'Tổng số dư công nợ';
  String get totalOutstandingLabel =>
      isEnglish ? 'Total outstanding' : 'Tổng còn phải trả';
  String get totalDisputedLabel =>
      isEnglish ? 'Under dispute' : 'Đang tranh chấp';
  String get openCreditsLabel =>
      isEnglish ? 'Unapplied credit' : 'Tiền thừa chưa bù trừ';
  String get agingBreakdownTitle =>
      isEnglish ? 'Receivables aging' : 'Phân nhóm tuổi nợ';
  String get invoicesSectionTitle =>
      isEnglish ? 'Invoices' : 'Danh sách hóa đơn';
  String get receiptsSectionTitle =>
      isEnglish ? 'Payment receipts' : 'Biên lai đã thu';
  String get arCasesSectionTitle =>
      isEnglish ? 'Disputes & commitments' : 'Tranh chấp và cam kết thanh toán';
  String get feeSourcesSectionTitle =>
      isEnglish ? 'Recurring fee sources' : 'Nguồn phí định kỳ';
  String get adjustmentsSectionTitle =>
      isEnglish ? 'Financial adjustments' : 'Điều chỉnh tài chính';
  String get createDisputeAction =>
      isEnglish ? 'Dispute' : 'Gửi tranh chấp';
  String get createPromiseAction =>
      isEnglish ? 'Payment commitment' : 'Cam kết thanh toán';
  String get downloadPdfAction => 'PDF';
  String get downloadXmlAction => 'XML';
  String get downloadDocxAction =>
      isEnglish ? 'Statement DOCX' : 'Bảng đối chiếu DOCX';
  String get amountVndLabel =>
      isEnglish ? 'Amount (VND)' : 'Số tiền (VND)';
  String get commitmentDateLabel =>
      isEnglish ? 'Commitment date (YYYY-MM-DD)' : 'Ngày cam kết trả (YYYY-MM-DD)';
  String get payableInvoicesTitle =>
      isEnglish ? 'Payable invoices' : 'Khoản phí có thể thanh toán';
  String get counterPaymentTitle =>
      isEnglish ? 'Pay at counter' : 'Thanh toán tại quầy';
  String get copyCounterCodeAction =>
      isEnglish ? 'Copy payment code' : 'Sao chép mã nộp quầy';
  String get timoDemoButton =>
      isEnglish ? 'Open Timo demo QR' : 'Mở mã QR Timo thử nghiệm';
  String get onlineGatewaysDeferredNotice => isEnglish
      ? 'Online VietQR and VNPay gateway calls are temporarily skipped per Wave 0 decision (QD-04). Scoped payment recovery storage remains ready for activation.'
      : 'Tích hợp cổng thanh toán trực tuyến VietQR và VNPay đang tạm hoãn theo quyết định Đợt 0 (QD-04). Hạ tầng phục hồi giao dịch theo phạm vi đã sẵn sàng để kích hoạt sau.';
  String get paymentIntentsHistoryTitle =>
      isEnglish ? 'Payment intent history' : 'Lịch sử lệnh thanh toán';
  String get pendingRecoveryBannerTitle =>
      isEnglish ? 'Pending payment context detected' : 'Phát hiện ngữ cảnh thanh toán đang chờ';
  String get availableAddonsTitle =>
      isEnglish ? 'Available add-on services' : 'Dịch vụ bổ sung khả dụng';
  String get myAddonsTitle =>
      isEnglish ? 'My subscribed services' : 'Dịch vụ đang đăng ký';
  String get enrollAddonButton =>
      isEnglish ? 'Subscribe' : 'Đăng ký dịch vụ';
  String get pauseAddonAction => isEnglish ? 'Pause' : 'Tạm dừng';
  String get resumeAddonAction => isEnglish ? 'Resume' : 'Tiếp tục';
  String get endAddonAction => isEnglish ? 'Terminate' : 'Chấm dứt';
  String get effectiveDateLabel =>
      isEnglish ? 'Effective date (YYYY-MM-DD)' : 'Ngày hiệu lực (YYYY-MM-DD)';
  String get depositRequiredLabel =>
      isEnglish ? 'Required' : 'Yêu cầu';
  String get depositHeldLabel =>
      isEnglish ? 'Currently held' : 'Đang giữ';
  String get depositRefundableLabel =>
      isEnglish ? 'Refundable' : 'Được hoàn';
  String get depositMovementsTitle =>
      isEnglish ? 'Deposit movements' : 'Lịch sử biến động cọc';

  String get assistantTabChat =>
      isEnglish ? 'Assistant' : 'Trợ lý hội thoại';
  String get assistantTabKnowledge =>
      isEnglish ? 'Rules Q&A' : 'Hỏi nội quy';
  String get assistantTabTranslate =>
      isEnglish ? 'Draft translate' : 'Dịch bản nháp';
  String get assistantInputHint => isEnglish
      ? 'Ask GreenAssistant about billing, rules, requests or shops'
      : 'Hỏi GreenAssistant về công nợ, nội quy, yêu cầu hoặc cửa hàng';
  String get assistantKnowledgeHint => isEnglish
      ? 'Ask about building regulations or resident guides'
      : 'Đặt câu hỏi về nội quy, cẩm nang cư dân';
  String get assistantNewConversation =>
      isEnglish ? 'New conversation' : 'Cuộc trò chuyện mới';
  String get assistantStreamingLabel =>
      isEnglish ? 'GreenAssistant is responding' : 'GreenAssistant đang phản hồi';
  String get assistantCitationsTitle =>
      isEnglish ? 'Cited sources' : 'Nguồn trích dẫn';
  String get assistantCitationVersionChanged => isEnglish
      ? 'Warning: this source document has been updated since it was cited.'
      : 'Cảnh báo: tài liệu nguồn đã thay đổi phiên bản kể từ thời điểm trích dẫn.';
  String get assistantCheckpointTitle =>
      isEnglish ? 'Confirmation required' : 'Điểm dừng xác nhận thao tác';
  String get assistantApproveAction =>
      isEnglish ? 'Approve & execute' : 'Xác nhận thực hiện';
  String get assistantCancelAction =>
      isEnglish ? 'Cancel action' : 'Hủy thao tác';
  String get assistantApplyDraftButton =>
      isEnglish ? 'Open pre-filled form' : 'Mở biểu mẫu điền sẵn';
  String get assistantHandoffButton =>
      isEnglish ? 'Transfer to support staff' : 'Chuyển nhân viên hỗ trợ';
  String get assistantKnowledgeDisabled => isEnglish
      ? 'Rules Q&A is currently disabled on this server.'
      : 'Tính năng Hỏi nội quy hiện chưa được bật trên máy chủ này.';
  String get translationDisabledNotice => isEnglish
      ? 'Automatic translation is currently disabled on this server.'
      : 'Tính năng dịch tự động hiện chưa được bật trên máy chủ này.';
  String get translateRecordButton =>
      isEnglish ? 'Translate' : 'Dịch tự động';
  String get showOriginalButton =>
      isEnglish ? 'Show original' : 'Xem bản gốc';
  String get showTranslationButton =>
      isEnglish ? 'Show translation' : 'Xem bản dịch';
  String get translateDraftButton =>
      isEnglish ? 'Preview translation' : 'Dịch xem trước';
  String get targetLanguageLabel =>
      isEnglish ? 'Target language' : 'Ngôn ngữ đích';
  String get draftTextLabel =>
      isEnglish ? 'Draft message (max 4,000 characters)' : 'Nội dung bản nháp (tối đa 4.000 ký tự)';

  String get callStartTooltip =>
      isEnglish ? 'Voice call with staff' : 'Gọi thoại với nhân viên';
  String get callUnsupportedNotice => isEnglish
      ? 'Voice calls are unavailable in this version. You can still message staff.'
      : 'Phiên bản này chưa hỗ trợ gọi thoại. Bạn vẫn có thể nhắn tin cho nhân viên.';
  String get callUnavailableTooltip => isEnglish
      ? 'Voice call requires an assigned staff member on duty.'
      : 'Gọi thoại khả dụng khi đã có nhân viên tiếp nhận hội thoại.';
  String get callIncomingTitle =>
      isEnglish ? 'Incoming voice call from support staff' : 'Cuộc gọi thoại đến từ nhân viên hỗ trợ';
  String get callOutgoingTitle =>
      isEnglish ? 'Calling support staff' : 'Đang đổ chuông tới nhân viên';
  String get callConnectingTitle =>
      isEnglish ? 'Connecting audio…' : 'Đang kết nối âm thanh…';
  String get callReconnectingTitle =>
      isEnglish ? 'Reconnecting audio…' : 'Đang kết nối lại âm thanh…';
  String get callElsewhereTitle => isEnglish
      ? 'This call is open in another session.'
      : 'Cuộc gọi đang mở ở phiên khác.';
  String get callConnectedTitle =>
      isEnglish ? 'Voice call connected' : 'Đang trong cuộc gọi thoại';
  String get callAcceptAction => isEnglish ? 'Accept' : 'Nghe máy';
  String get callDeclineAction => isEnglish ? 'Decline' : 'Từ chối';
  String get callMuteRingtoneAction => isEnglish ? 'Silence ringtone' : 'Tắt chuông';
  String get callOpenToAnswerAction => isEnglish ? 'Open to answer' : 'Mở để nghe máy';
  String get callHangupAction => isEnglish ? 'End call' : 'Kết thúc';
  String get callMuteAction => isEnglish ? 'Mute' : 'Tắt micro';
  String get callUnmuteAction => isEnglish ? 'Unmute' : 'Bật micro';
  String get callRouteEarpiece => isEnglish ? 'Earpiece' : 'Loa trong';
  String get callRouteSpeaker => isEnglish ? 'Speaker' : 'Loa ngoài';
  String get callRouteBluetooth => 'Bluetooth';
  String get callMicPermissionDenied => isEnglish
      ? 'Microphone permission is required for voice calls.'
      : 'Cần cấp quyền micro để thực hiện cuộc gọi thoại.';
  String get callGsmInterruptedNotice => isEnglish
      ? 'Voice call paused or ended due to a cellular call interruption. Text chat remains available.'
      : 'Cuộc gọi thoại đã tạm dừng hoặc kết thúc do cuộc gọi di động chen vào. Kênh nhắn tin vẫn hoạt động bình thường.';

  String callEndReasonLabel(String reason) {
    switch (reason) {
      case 'ended':
        return isEnglish ? 'Call ended' : 'Cuộc gọi đã kết thúc';
      case 'declined':
        return isEnglish ? 'Call declined' : 'Cuộc gọi bị từ chối';
      case 'missed':
        return isEnglish ? 'Call timed out (missed)' : 'Không trả lời (nhỡ cuộc gọi)';
      case 'interrupted':
        return isEnglish ? 'Call interrupted' : 'Cuộc gọi bị gián đoạn';
      default:
        return reason;
    }
  }

  String agingBucketLabel(String bucket) {
    switch (bucket) {
      case 'CURRENT':
        return isEnglish ? 'Current' : 'Chưa quá hạn';
      case '1_30':
        return isEnglish ? '1–30 days overdue' : 'Quá hạn 1–30 ngày';
      case '31_60':
        return isEnglish ? '31–60 days overdue' : 'Quá hạn 31–60 ngày';
      case '61_90':
        return isEnglish ? '61–90 days overdue' : 'Quá hạn 61–90 ngày';
      case 'OVER_90':
        return isEnglish ? 'Over 90 days overdue' : 'Quá hạn trên 90 ngày';
      case 'NO_DUE_DATE':
        return isEnglish ? 'No due date' : 'Chưa có hạn thanh toán';
      default:
        return bucket;
    }
  }

  String invoiceStatusLabel(String status) {
    switch (status) {
      case 'ISSUED':
        return isEnglish ? 'Issued' : 'Đã phát hành';
      case 'PARTIALLY_PAID':
        return isEnglish ? 'Partially paid' : 'Đã trả một phần';
      case 'PAID':
        return isEnglish ? 'Paid' : 'Đã tất toán';
      case 'VOID':
        return isEnglish ? 'Void' : 'Đã hủy';
      default:
        return status;
    }
  }

  String notificationCategoryLabel(String category) {
    switch (category) {
      case 'COMMUNITY':
        return isEnglish ? 'Community & news' : 'Cộng đồng và bảng tin';
      case 'SERVICE':
        return isEnglish ? 'Service requests' : 'Dịch vụ và yêu cầu';
      case 'BILLING':
        return isEnglish ? 'Billing & payments' : 'Tài chính và công nợ';
      case 'SECURITY':
        return isEnglish ? 'Security & safety' : 'An ninh và an toàn';
      default:
        return category;
    }
  }

  String commercialCategoryLabel(String category) {
    switch (category) {
      case 'GYM':
        return 'Gym & Fitness';
      case 'SUPERMARKET':
        return isEnglish ? 'Supermarket' : 'Siêu thị';
      case 'BEAUTY_SPA':
        return isEnglish ? 'Beauty & Spa' : 'Làm đẹp và Spa';
      case 'FNB':
        return isEnglish ? 'Food & Beverage' : 'Ẩm thực và cà phê';
      case 'CLINIC':
        return isEnglish ? 'Clinic & Pharmacy' : 'Phòng khám và nhà thuốc';
      case 'EDUCATION':
        return isEnglish ? 'Education' : 'Giáo dục';
      case 'RETAIL':
        return isEnglish ? 'Retail' : 'Bán lẻ';
      default:
        return isEnglish ? 'Other' : 'Khác';
    }
  }

  String dossierKindDisplay(String kind) {
    switch (kind) {
      case 'PROFILE_CHANGE':
        return isEnglish ? 'Profile update' : 'Cập nhật thông tin cá nhân';
      case 'MOVE_IN':
        return isEnglish ? 'Move-in registration' : 'Đăng ký chuyển vào';
      case 'MOVE_OUT':
        return isEnglish ? 'Move-out registration' : 'Đăng ký chuyển đi';
      case 'ABSENCE':
        return isEnglish ? 'Temporary absence' : 'Khai báo tạm vắng';
      case 'RETURN':
        return isEnglish ? 'Return notice' : 'Thông báo trở về';
      case 'LEASE':
        return isEnglish ? 'New lease contract' : 'Đăng ký hợp đồng thuê mới';
      case 'DELEGATION':
        return isEnglish ? 'Resident delegation' : 'Ủy quyền cư dân';
      case 'TRANSFER':
        return isEnglish ? 'Ownership transfer' : 'Chuyển nhượng sở hữu';
      case 'RENOVATION':
        return isEnglish ? 'Renovation permit' : 'Đăng ký thi công cải tạo';
      case 'LEASE_RENEW':
        return isEnglish ? 'Lease renewal' : 'Gia hạn hợp đồng thuê';
      case 'LEASE_AMEND':
        return isEnglish ? 'Lease addendum' : 'Phụ lục hợp đồng thuê';
      case 'LEASE_TERMINATE':
        return isEnglish ? 'Lease termination' : 'Thanh lý hợp đồng thuê';
      case 'LIABILITY_CHANGE':
        return isEnglish ? 'Fee payer change' : 'Thay đổi người chịu phí';
      case 'UNIT_PROFILE':
        return isEnglish ? 'Unit profile update' : 'Điều chỉnh hồ sơ căn hộ';
      case 'UNIT_STATUS':
        return isEnglish ? 'Unit operating status' : 'Cập nhật trạng thái căn hộ';
      default:
        return kind;
    }
  }

  String dossierStatusDisplay(String status) {
    switch (status) {
      case 'SUBMITTED':
        return isEnglish ? 'Submitted' : 'Đã tiếp nhận';
      case 'WAITING_INFO':
        return isEnglish ? 'Waiting info' : 'Chờ bổ sung';
      case 'APPROVED':
        return isEnglish ? 'Approved' : 'Đã phê duyệt';
      case 'IN_PROGRESS':
        return isEnglish ? 'In progress' : 'Đang thi công';
      case 'COMPLETED':
        return isEnglish ? 'Completed' : 'Hoàn tất';
      case 'REJECTED':
        return isEnglish ? 'Rejected' : 'Từ chối';
      case 'CANCELLED':
        return isEnglish ? 'Cancelled' : 'Đã hủy';
      case 'REVOKED':
        return isEnglish ? 'Revoked' : 'Đã thu hồi';
      default:
        return status;
    }
  }

  String queuePositionLabel(int position) => isEnglish
      ? 'Queue position #$position'
      : 'Vị trí hàng chờ #$position';

  String assignedStaffLabel(String staffName) => isEnglish
      ? 'Assigned staff: $staffName'
      : 'Nhân viên phụ trách: $staffName';

  String priorityLabel(String priority) {
    switch (priority) {
      case 'LOW':
        return isEnglish ? 'Low' : 'Thấp';
      case 'MEDIUM':
        return isEnglish ? 'Medium' : 'Trung bình';
      case 'HIGH':
        return isEnglish ? 'High' : 'Cao';
      case 'URGENT':
        return isEnglish ? 'Urgent' : 'Khẩn cấp';
      default:
        return priority;
    }
  }

  String requestStatusLabel(String status) {
    switch (status) {
      case 'NEW':
        return isEnglish ? 'New' : 'Mới tiếp nhận';
      case 'TRIAGED':
        return isEnglish ? 'Triaged' : 'Đã phân loại';
      case 'WAITING_INFO':
        return isEnglish ? 'Waiting info' : 'Chờ bổ sung';
      case 'IN_PROGRESS':
        return isEnglish ? 'In progress' : 'Đang xử lý';
      case 'RESOLVED':
        return isEnglish ? 'Resolved' : 'Đã có kết quả';
      case 'CLOSED':
        return isEnglish ? 'Closed' : 'Đã đóng';
      case 'CANCELLED':
        return isEnglish ? 'Cancelled' : 'Đã hủy';
      default:
        return status;
    }
  }

  String appointmentStatusLabel(String status) {
    switch (status) {
      case 'PROPOSED':
        return isEnglish ? 'Proposed' : 'Chờ cư dân xác nhận';
      case 'RESCHEDULE_REQUESTED':
        return isEnglish ? 'Reschedule requested' : 'Đã đề nghị đổi lịch';
      case 'CONFIRMED':
        return isEnglish ? 'Confirmed' : 'Đã xác nhận';
      case 'CANCELLED':
        return isEnglish ? 'Cancelled' : 'Đã hủy';
      default:
        return status;
    }
  }

  String recheckStateLabel(String state) {
    switch (state) {
      case 'PENDING':
        return isEnglish ? 'Pending review' : 'Đang chờ xem xét kiểm tra lại';
      case 'ACCEPTED':
        return isEnglish ? 'Accepted for rework' : 'Đã tiếp nhận kiểm tra lại';
      case 'REDISPATCH':
        return isEnglish ? 'Redispatched' : 'Đã phân công kiểm tra lại';
      case 'CLOSED':
        return isEnglish ? 'Recheck completed' : 'Đã hoàn tất kiểm tra lại';
      default:
        return state;
    }
  }

  String portalMessageActionLabel(String action) {
    switch (action) {
      case 'REPLY':
        return isEnglish ? 'Message' : 'Trao đổi';
      case 'REQUEST_INFO':
        return isEnglish ? 'Info requested' : 'Yêu cầu bổ sung';
      case 'CONFIRM':
        return isEnglish ? 'Resolution confirmed' : 'Xác nhận kết quả';
      case 'REQUEST_RECHECK':
        return isEnglish ? 'Recheck requested' : 'Yêu cầu kiểm tra lại';
      case 'COMPLAINT':
        return isEnglish ? 'Service complaint' : 'Khiếu nại phục vụ';
      case 'RESOLVE_COMPLAINT':
        return isEnglish ? 'Complaint resolved' : 'Đã giải quyết khiếu nại';
      case 'RATE':
        return isEnglish ? 'Quality rating' : 'Đánh giá chất lượng';
      default:
        return action;
    }
  }

  String unreadCountLabel(int count) => isEnglish
      ? '$count unread notifications'
      : '$count thông báo chưa đọc';

  String contentKindLabel(String kind) {
    switch (kind) {
      case 'OUTAGE':
        return isEnglish ? 'Service outage' : 'Gián đoạn dịch vụ';
      case 'MAINTENANCE':
        return isEnglish ? 'Maintenance' : 'Lịch bảo trì';
      case 'NOTICE':
        return isEnglish ? 'General notice' : 'Thông báo chung';
      case 'EVENT':
        return isEnglish ? 'Community event' : 'Hoạt động cộng đồng';
      case 'SURVEY':
        return isEnglish ? 'Survey' : 'Khảo sát';
      case 'VOTE':
        return isEnglish ? 'Vote' : 'Biểu quyết';
      case 'MEETING':
        return isEnglish ? 'Resident meeting' : 'Họp cư dân';
      case 'GUIDE':
        return isEnglish ? 'Resident guide' : 'Cẩm nang cư dân';
      default:
        return kind;
    }
  }

  String contentStatusLabel(String status) {
    switch (status) {
      case 'PUBLISHED':
        return isEnglish ? 'Published' : 'Đang hiệu lực';
      case 'CLOSED':
        return isEnglish ? 'Closed' : 'Đã kết thúc';
      case 'WITHDRAWN':
        return isEnglish ? 'Withdrawn' : 'Đã thu hồi';
      default:
        return status;
    }
  }

  String operationRecordKindLabel(String kind) {
    switch (kind) {
      case 'VISITOR':
        return isEnglish ? 'Visitor' : 'Khách đến';
      case 'CONTRACTOR':
        return isEnglish ? 'Contractor' : 'Nhà thầu';
      case 'VIOLATION':
        return isEnglish ? 'Violation notice' : 'Biên bản vi phạm';
      default:
        return kind;
    }
  }

  String operationRecordStatusLabel(String status) {
    switch (status) {
      case 'APPROVED':
        return isEnglish ? 'Awaiting response' : 'Chờ phản hồi';
      case 'HOST_CONFIRMED':
        return isEnglish ? 'Reception confirmed' : 'Đã xác nhận tiếp đón';
      case 'EXPLAINED':
        return isEnglish ? 'Explained' : 'Đã gửi giải trình';
      case 'APPEALED':
        return isEnglish ? 'Under appeal' : 'Đề nghị xem xét lại';
      case 'DECIDED':
        return isEnglish ? 'Decided' : 'Đã có quyết định';
      case 'IN_PROGRESS':
        return isEnglish ? 'In progress' : 'Đang thực hiện';
      case 'COMPLETED':
        return isEnglish ? 'Completed' : 'Đã hoàn tất';
      default:
        return status;
    }
  }

  String waitSecondsLabel(int seconds) =>
      isEnglish ? 'Wait ${seconds}s' : 'Đợi $seconds giây';

  String correlationLabel(String correlationId) =>
      isEnglish ? 'Reference ID: $correlationId' : 'Mã đối chiếu: $correlationId';

  String relationshipLabel(String relationship) {
    switch (relationship) {
      case 'owner':
        return isEnglish ? 'Owner' : 'Chủ sở hữu';
      case 'tenant':
        return isEnglish ? 'Tenant' : 'Người thuê';
      case 'family_member':
        return isEnglish ? 'Resident member' : 'Người ở cùng';
      default:
        return relationship;
    }
  }
}
