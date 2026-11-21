# Thuật ngữ và nội dung giao diện GreenCity

Đối chiếu mục thuật ngữ, cấu trúc khu đô thị và quản lý con người trong tài liệu phân tích và thiết kế phần mềm của Nhóm 3. Các thuật ngữ dưới đây được chọn theo ngữ cảnh trên màn hình. Tên riêng, mã nghiệp vụ và nội dung do người dùng nhập được giữ ở dạng nguồn.

| Vị trí hoặc ngữ cảnh | Tiếng Việt | Tiếng Anh | Cách dùng |
| --- | --- | --- | --- |
| Nhóm hồ sơ cá nhân | Hồ sơ cá nhân | Personal records | Quản lý thông tin cá nhân. Phân biệt với tài khoản đăng nhập và quan hệ cư trú. |
| Trang danh sách | Danh sách hồ sơ cá nhân | Personal records | Màn hình tìm và xem nhiều hồ sơ. |
| Nút và biểu mẫu thêm | Thêm hồ sơ cá nhân | Add personal record | Người có quyền tại đơn vị quản lý có thể thêm hồ sơ. |
| Trang thông tin của chủ tài khoản | Thông tin cá nhân | Personal information | Cổng cư dân. |
| Đối tượng thuộc khu đô thị | Tòa nhà | Building | Cấp tòa nhà trong cấu trúc khu đô thị. |
| Cấu trúc trong tòa nhà | Tầng, khu vực chung, mặt bằng thương mại | Floor, common area, commercial premises | Dùng đúng loại đối tượng trong biểu mẫu. |
| Nút thêm khu vực | Thêm tầng, thêm khu vực chung, thêm mặt bằng thương mại | Add floor, add common area, add commercial premises | Đổi theo loại đang chọn. |
| Chọn khu đô thị | Khu đô thị | Urban area | Dùng trong thanh điều hướng của nhân viên và cổng cư dân. |
| Danh sách đối tượng quản lý riêng | Hồ sơ căn hộ | Apartment records | Dùng cho dữ liệu căn hộ. |
| Tìm thông tin theo mã căn hộ | Tra cứu căn hộ | Apartment lookup | Dùng từ thống nhất tại mục tra cứu và tiêu đề. |
| Hồ sơ ghi người được giao và việc phải làm | Phiếu giao việc | Work order | Dùng cho nghiệp vụ kỹ thuật. |
| Thao tác giao việc | Lập phiếu giao việc | Create work order | Không đổi tiền tố trong mã phiếu. |
| Các mục kỹ thuật cần kiểm tra | Danh sách kiểm tra | Checklist | Dùng khi sửa chữa hoặc nghiệm thu. |
| Cột thời hạn | Hạn xử lý | Resolution deadline | Mốc phải hoàn thành xử lý. |
| Thiết lập thời hạn phục vụ | Thời hạn phản hồi và xử lý | Response and resolution times | Phân biệt thời điểm phản hồi, xử lý và chuyển cấp. |
| Tên bộ phận | Chăm sóc khách hàng | Customer support | Viết đầy đủ trên giao diện. |
| Trường liên hệ | Địa chỉ thư điện tử | Email address | Giữ nguyên địa chỉ trong hồ sơ. |
| Căn cứ tính phí | Số liệu tại thời điểm tính phí | Data used for billing | Phân biệt với số liệu hiện hành. |
| Danh sách tính phí | Đợt tính phí | Billing run | Nút thao tác dùng “Tính phí” khi phù hợp. |

## Các vị trí đã đối chiếu trong mã giao diện

Bảng ghi các nhãn và câu tiếng Việt đã được điều chỉnh. Danh mục nội dung giao diện trong thư mục mã nguồn bao gồm cả những mục giữ nguyên tiếng Việt và bổ sung tiếng Anh. Số dòng được ghi theo phiên bản tại thời điểm rà soát.

| Tệp và dòng | Nội dung trước đây | Tiếng Việt sau điều chỉnh | Tiếng Anh |
| --- | --- | --- | --- |
| `src/App.jsx:197` | Căn {0} | Căn hộ {0} | Apartment {0} |
| `src/App.jsx:319` | Đang mở không gian bảo trì… | Đang mở bảo trì… | Opening maintenance… |
| `src/App.jsx:336` | Về không gian của tôi | Về trang tổng quan | Go to overview |
| `src/components/AccountControlPanels.jsx:27` | Email đã xác minh: | Thư điện tử đã xác minh: | Confirmed email: |
| `src/components/AccountControlPanels.jsx:27` | Đăng ký hoặc thay email xác thực | Đăng ký hoặc thay thư điện tử xác thực | Register or replace authentication email |
| `src/components/AccountControlPanels.jsx:27` | Email mới | Thư điện tử mới | _Other Organiser |
| `src/components/AccountControlPanels.jsx:27` | Gửi mã xác minh qua email | Gửi mã xác minh qua thư điện tử | Send IDs via email |
| `src/components/AccountControlPanels.jsx:27` | Mã yêu cầu xác minh email | Mã yêu cầu xác minh thư điện tử | Cannot initialise Evolution's mail component |
| `src/components/AccountControlPanels.jsx:27` | Mã xác minh trong email | Mã xác minh trong thư điện tử | Confirm code in email |
| `src/components/AccountControlPanels.jsx:27` | Xác nhận email | Xác nhận thư điện tử | Confirm email |
| `src/components/assistant/GreenAssistant.jsx:310` | Lịch sử được lưu riêng theo site trên thiết bị này. Bạn có thể xóa lịch sử site hiện tại tại đây. | Lịch sử được lưu riêng theo khu đô thị trên thiết bị này. Bạn có thể xóa lịch sử khu đô thị hiện tại tại đây. | History is kept separately according to Urban Area on this device. You can delete the current Urban Area history. |
| `src/components/assistant/GreenAssistant.jsx:346` | Câu hỏi được gửi qua backend đã đăng nhập; API key không nằm trong trình duyệt. Lịch sử chỉ lưu trên máy này, riêng theo site; nút Xóa trong Lịch sử xóa site hiện tại và đăng xuất sẽ thử xóa lịch sử của tài khoản. Không nhập mật khẩu, OTP hay dữ liệu cư dân thật. | Câu hỏi được gửi qua máy chủ đã đăng nhập; API key không nằm trong trình duyệt. Lịch sử chỉ lưu trên máy này, riêng theo khu đô thị; nút Xóa trong Lịch sử xóa khu đô thị hiện tại và đăng xuất sẽ thử xóa lịch sử của tài khoản. Không nhập mật khẩu, OTP hay dữ liệu cư dân thật. | The question sent via Server has been logged in; API Key is not in the browser. The history is only on this computer, separately according to Urban Area; the deletion button in the current Urban Area History and logout will try to erase the account's history. Do not enter the password, OTP or the actual residential data. |
| `src/components/BillingDesktopView.jsx:118` | Tài chính & công nợ | Tài chính và công nợ | Finance and receivables |
| `src/components/BillingDesktopView.jsx:118` | {0} · Backend là nguồn sự thật cho VND nguyên, scope, ledger và thứ tự phân bổ. | {0} · Máy chủ là nguồn sự thật cho VND nguyên, scope, ledger và thứ tự phân bổ. | {0} · Server is the source of the truth for the original VND, Memory, Iedger and the order of the distribution. |
| `src/components/BillingDesktopView.jsx:122` | Cần có Billing Account do backend cấp trước khi cấu hình phí hoặc nhận payment. | Cần có Billing Account do máy chủ cấp trước khi cấu hình phí hoặc nhận payment. | Billing Accunt is required by Server level before configuring fee or receiving payment. |
| `src/components/BillingDesktopView.jsx:125` | Lưu bản nháp. Xem tác động và công bố độc lập tại Dịch vụ cư dân → Vận hành & nguồn lực. | Lưu bản nháp. Xem tác động và công bố độc lập tại Dịch vụ cư dân → Vận hành và nguồn lực. | Save Draft. See impact and Publishing Independent at the People's Services ("Dure and Resources". |
| `src/components/BillingDesktopView.jsx:126` | Cutoff | Thời điểm chốt | Cutoff |
| `src/components/BillingDesktopView.jsx:130` | Billing Account | Tài khoản phí | Billing account |
| `src/components/BillingDesktopView.jsx:130` | Gateway | Cổng thanh toán | Payment gateway |
| `src/components/BillingDesktopView.jsx:130` | Source/reference | Nguồn và mã tham chiếu | Source and reference |
| `src/components/BillingDesktopView.jsx:131` | Payment | Khoản thanh toán | Payment |
| `src/components/BillingDesktopView.jsx:131` | payment | khoản thanh toán | payment |
| `src/components/BillingDesktopView.jsx:132` | Match Billing Account | Đối chiếu tài khoản phí | Match billing account |
| `src/components/BillingDesktopView.jsx:132` | Match | Đối chiếu | Match |
| `src/components/BillingDesktopView.jsx:133` | Overpayment Credit | Khoản thanh toán thừa | Overpayment credit |
| `src/components/BillingDesktopView.jsx:133` | credit | khoản thanh toán thừa | credit |
| `src/components/BillingDesktopView.jsx:134` | Billing Run gần đây | đợt tính phí gần đây | Billing Run recently |
| `src/components/BillingDesktopView.jsx:134` | Billing Run | Đợt tính phí | Billing run |
| `src/components/BillingDesktopView.jsx:134` | Run key | Mã đợt tính phí | Billing run identifier |
| `src/components/BillingDesktopView.jsx:134` | Retry | Thử lại | Retry |
| `src/components/BillingDesktopView.jsx:135` | Chọn từ kết quả backend; số tiền và dòng snapshot chỉ đọc. | Chọn từ kết quả máy chủ; số tiền và dòng số liệu đã lưu chỉ đọc. | Select from Server Results; the money and line Snapshot read-only. |
| `src/components/BillingDesktopView.jsx:135` | Dòng snapshot | Dòng số liệu đã lưu | Line Snapshot |
| `src/components/CleaningDesktopView.jsx:134` | task | công việc | task |
| `src/components/CleaningDesktopView.jsx:137` | Checklist được snapshot theo từng khu vực khi tạo ca. | danh sách kiểm tra được số liệu đã lưu theo từng khu vực khi tạo ca. | Checklist was Snapshot in each of the areas when making the cassies. |
| `src/components/CleaningDesktopView.jsx:165` | Checklist bắt buộc | danh sách kiểm tra bắt buộc | Force Checklist |
| `src/components/CleaningDesktopView.jsx:165` | Chọn Đạt hoặc Không đạt cho từng mục. Kết quả Không đạt sẽ tạo Work Order và Case làm lại khi nộp. | Chọn Đạt hoặc Không đạt cho từng mục. Kết quả Không đạt sẽ tạo phiếu giao việc và hồ sơ xử lý làm lại khi nộp. | Select The Dao or Not to reach each item. Unreachable results will create Works Order and Case Redeployed when submitted. |
| `src/components/CleaningDesktopView.jsx:165` | Kết quả checklist là lịch sử của ca này và chỉ đọc sau khi task đã được nộp hoặc đóng. | Kết quả danh sách kiểm tra là lịch sử của ca này và chỉ đọc sau khi task đã được nộp hoặc đóng. | Checklist results are the history of the case and only read after the task has been submitted or closed. |
| `src/components/CleaningDesktopView.jsx:170` | Đã tạo Work Order và Case làm lại; checklist lỗi của ca này được giữ nguyên. | Đã tạo phiếu giao việc và hồ sơ xử lý làm lại; danh sách kiểm tra lỗi của ca này được giữ nguyên. | The work Order and Case remaked; Checklist's error was retained. |
| `src/components/CleaningDesktopView.jsx:170` | Work Order | phiếu giao việc | Work Order |
| `src/components/CleaningDesktopView.jsx:170` | Case | Hồ sơ xử lý | Service case |
| `src/components/ExecutiveDashboardView.jsx:338` | Không thể xác nhận KPI mới từ máy chủ. Dữ liệu cũ không được hiển thị như một snapshot hiện tại. | Không thể xác nhận KPI mới từ máy chủ. Dữ liệu cũ không được hiển thị như một số liệu đã lưu hiện tại. | Unable to verify new KPI from Server. The old data is not shown as a current Snapshot. |
| `src/components/ExecutiveDashboardView.jsx:549` | Audit | Nhật ký hoạt động | Activity log |
| `src/components/ExecutiveDashboardView.jsx:588` | DÒNG THỜI GIAN & ĐỐI SOÁT GIAO DỊCH | DÒNG THỜI GIAN và ĐỐI SOÁT GIAO DỊCH | PORTUGE AND PORTUGUESE |
| `src/components/ExecutiveDashboardView.jsx:668` | ID: | Mã hồ sơ: | Record reference: |
| `src/components/ExecutiveDashboardView.jsx:670` | Actor: | Người thực hiện: | Performed by: |
| `src/components/ExecutiveDashboardView.jsx:675` | Correlation ID: | Mã đối chiếu: | Reference code: |
| `src/components/FeeVersionDrafts.jsx:11` | Lưu nháp rồi xem tác động và duyệt công bố tại Vận hành & nguồn lực. | Lưu nháp rồi xem tác động và duyệt công bố tại Vận hành và nguồn lực. | Saves and sees effects and releases at Operations and Resources. |
| `src/components/FinancialControlPanel.jsx:22` | Lập bản tính định kỳ ở phần Tính phí; phí dịch vụ được lập từ mục Phí & VNPay. Bản nháp chưa ghi nợ. | Lập bản tính định kỳ ở phần Tính phí; phí dịch vụ được lập từ mục Phí và VNPay. Bản nháp chưa ghi nợ. | Sets the regular edition in the Computing Section; service fees are set up from the Cost and VNPay section. The unregistered draft. |
| `src/components/FinancialControlPanel.jsx:43` | Phạm vi mở kỳ & phát sinh | Phạm vi mở kỳ và phát sinh | The Open Range and Development |
| `src/components/FinancialControlPanel.jsx:79` | Chọn hóa đơn & số tiền phân bổ | Chọn hóa đơn và số tiền phân bổ | Select the bills and the distribution money |
| `src/components/FinancialControlPanel.jsx:88` | Công nợ & theo dõi thanh toán | Công nợ và theo dõi thanh toán | Paybacks and Tracks |
| `src/components/Header.jsx:8` | Không gian điều hành | Quản lý khu đô thị | Urban area management |
| `src/components/ImportRunsView.jsx:219` | Nhập mã tòa trong site đang hoạt động. Không nhập tenant, site ID hoặc role. | Nhập mã tòa trong khu đô thị đang hoạt động. Không nhập tenant, khu đô thị ID hoặc role. | Enter court code in Urban Area active. Do not enter tenant, Urban Area ID or role. |
| `src/components/MaintenanceDesktopView.jsx:213` | Chỉ hiển thị Work Order bảo trì được máy chủ giao cho phiên hiện tại. | Chỉ hiển thị phiếu giao việc bảo trì được máy chủ giao cho phiên hiện tại. | Only display of the maintainer's Work Order is given to the current session. |
| `src/components/MaintenanceDesktopView.jsx:214` | Đang tải Work Order bảo trì… | Đang tải phiếu giao việc bảo trì… | Downloading Service Order maintain... |
| `src/components/MaintenanceDesktopView.jsx:216` | Chưa có Work Order bảo trì được giao | Chưa có phiếu giao việc bảo trì được giao | No such job Orders are assigned |
| `src/components/MaintenanceDesktopView.jsx:219` | Mở Work Order | Mở phiếu giao việc | Open work order |
| `src/components/MaintenanceDesktopView.jsx:227` | Kỹ thuật & Bảo trì | Kỹ thuật và bảo trì | Engineering and maintenance |
| `src/components/MaintenanceDesktopView.jsx:227` | Tạo kế hoạch bảo trì, sinh Work Order và theo dõi lịch sử nghiệm thu theo tòa nhà được cấp. | Tạo kế hoạch bảo trì, sinh phiếu giao việc và theo dõi lịch sử nghiệm thu theo tòa nhà được cấp. | Create maintenance planning, breed Work Order and track the record of the recording of the building under the rank. |
| `src/components/MaintenanceDesktopView.jsx:228` | Site hiện tại · {0} | Khu đô thị hiện tại · {0} | Site Present · {0} |
| `src/components/MaintenanceDesktopView.jsx:229` | Đang tải Asset, kế hoạch và occurrence… | Đang tải tài sản, kế hoạch và occurrence… | Downloading Asset, planning and ccurerence... |
| `src/components/MaintenanceDesktopView.jsx:235` | Chưa có Asset. Tạo thiết bị để bắt đầu lập kế hoạch. | Chưa có tài sản. Tạo thiết bị để bắt đầu lập kế hoạch. | No Asset. Creates equipment to start planning. |
| `src/components/MaintenanceDesktopView.jsx:236` | Tạo Asset | Tạo tài sản | Create Asset |
| `src/components/MaintenanceDesktopView.jsx:240` | Maintenance Plan | Kế hoạch bảo trì | Maintenance plan |
| `src/components/MaintenanceDesktopView.jsx:240` | Chọn Asset để xem hoặc tạo kế hoạch. | Chọn tài sản để xem hoặc tạo kế hoạch. | Select Asset to View or Create Plans. |
| `src/components/MaintenanceDesktopView.jsx:242` | Checklist, mỗi dòng một mục | danh sách kiểm tra, mỗi dòng một mục | Checklist, Each Line One Entry |
| `src/components/MaintenanceDesktopView.jsx:246` | Occurrence & Work Order | Lịch bảo trì và phiếu giao việc | Maintenance schedule and work orders |
| `src/components/MaintenanceDesktopView.jsx:248` | Occurrence | Lịch bảo trì | Maintenance occurrence |
| `src/components/MaintenanceDesktopView.jsx:248` | · Asset | · Tài sản | · Asset |
| `src/components/MaintenanceDesktopView.jsx:257` | Lịch sử Asset | Lịch sử tài sản | Asset history |
| `src/components/MaintenanceDesktopView.jsx:257` | Chưa có lịch sử nghiệm thu cho Asset này. | Chưa có lịch sử nghiệm thu cho tài sản này. | There's no record of recording for this Asset. |
| `src/components/MaintenanceDesktopView.jsx:257` | WO | phiếu giao việc | WO |
| `src/components/NotificationsDesktopView.jsx:344` | Hộp thư & Điều hành thông báo | Hộp thư và Điều hành thông báo | Mailbox & Executive Announced |
| `src/components/NotificationsDesktopView.jsx:347` | {0} thông báo chưa đọc · Trạng thái giao nhận được đồng bộ trực tiếp từ backend R5. | {0} thông báo chưa đọc · Trạng thái giao nhận được đồng bộ trực tiếp từ máy chủ R5. | {0} unreaded notices · Status of intersection received synchronization from Server R5. |
| `src/components/NotificationsDesktopView.jsx:417` | Hàng đợi Outbox & Kênh gửi | Hàng đợi Outbox và Kênh gửi | Sendbox and Channel queues |
| `src/components/NotificationsDesktopView.jsx:567` | Chưa có thông báo nào được ghi nhận cho tài khoản trong site này. | Chưa có thông báo nào được ghi nhận cho tài khoản trong khu đô thị này. | No announcement has been recorded for this Urban Area account. |
| `src/components/NotificationsDesktopView.jsx:649` | Corr: | Mã đối chiếu: | Reference code: |
| `src/components/OperationalWorkspacePanel.jsx:42` | Phiên truy cập & lịch sử quyền | Phiên truy cập và lịch sử quyền | Access and History Session Rights |
| `src/components/OperationalWorkspacePanel.jsx:55` | Đối chiếu đầu nguồn & nhánh | Đối chiếu đầu nguồn và nhánh | Cross source and branch header |
| `src/components/OperationalWorkspacePanel.jsx:60` | Còn bảo hành: cần ghi quyết định trách nhiệm NCC trước chi phí. | Còn bảo hành: cần ghi quyết định trách nhiệm nhà cung cấp trước chi phí. | Preservation: Needs to write down the NCC responsibility in front of the cost. |
| `src/components/OperationalWorkspacePanel.jsx:60` | {0} giờ · {1} VND · WO {2} | {0} giờ · {1} VND · phiếu giao việc {2} | {0} hours ·{1} VND ·WO {2} |
| `src/components/OperationalWorkspacePanel.jsx:126` | Chi tiết nghiệp vụ & các liên kết | Chi tiết và hồ sơ liên quan | Details and related records |
| `src/components/OperationalWorkspacePanel.jsx:141` | Mã lời mời trong email | Mã lời mời trong thư điện tử | Invitation code in email |
| `src/components/OperationalWorkspacePanel.jsx:152` | Điền mẫu & lập thông báo | Điền mẫu và lập thông báo | Fill Templates and Create Announcement |
| `src/components/OperationalWorkspacePanel.jsx:157` | Khách đến & hồ sơ cần phản hồi | Khách đến và hồ sơ cần phản hồi | Guests and Profiles to Respond |
| `src/components/OperationalWorkspacePanel.jsx:163` | Đổi xe & phạm vi thẻ | Đổi xe và phạm vi thẻ | Change the car and the card range |
| `src/components/OperationalWorkspacePanel.jsx:170` | Email đã xác minh | Thư điện tử đã xác minh | Confirmed Email |
| `src/components/OperationalWorkspacePanel.jsx:170` | Kênh email cần địa chỉ đã xác minh và SMTP được cấu hình. Thông báo tài chính/an toàn luôn được giữ trong hộp thư ứng dụng. | Kênh thư điện tử cần địa chỉ đã xác minh và SMTP được cấu hình. Thông báo tài chính/an toàn luôn được giữ trong hộp thư ứng dụng. | The email channel needs the confirmed address and SMTP configuration. Financial/safe notification is always kept in the application mailbox. |
| `src/components/OperationalWorkspacePanel.jsx:175` | Báo cáo & lịch sử xuất | Báo cáo và lịch sử xuất | Reports and History Exports |
| `src/components/ParcelDeskView.jsx:355` | Snapshot người nhận được lưu tại thời điểm nhận; không nhập tenant hoặc site vào request. | Thông tin người nhận được lưu theo thời điểm tiếp nhận bưu phẩm. | Recipient information is saved as it was when the parcel arrived. |
| `src/components/ParcelDeskView.jsx:357` | Phạm vi do máy chủ cấp | Phạm vi được cấp quyền | Authorized access |
| `src/components/ParcelDeskView.jsx:358` | Building ID | Mã tòa nhà | Building identifier |
| `src/components/ParcelDeskView.jsx:358` | Dùng Building ID đã được cấp trong site hiện tại. | Nhập mã tòa nhà trong khu đô thị đang chọn. | Enter a building identifier from the selected urban area. |
| `src/components/ParcelDeskView.jsx:359` | Unit ID | Mã căn hộ | Apartment identifier |
| `src/components/ParcelDeskView.jsx:359` | Cặp Building/Unit sẽ được backend kiểm tra cùng scope. | Mã căn hộ phải thuộc tòa nhà đã chọn. | The apartment must belong to the selected building. |
| `src/components/ParcelDeskView.jsx:360` | Recipient Person ID | Mã hồ sơ cá nhân của người nhận | Recipient record number |
| `src/components/ParcelDeskView.jsx:360` | Bỏ trống nếu chỉ có snapshot người nhận. | Có thể để trống nếu chỉ ghi nhận thông tin người nhận lúc tiếp nhận. | Leave blank if you are only recording the recipient’s details at intake. |
| `src/components/ParcelDeskView.jsx:368` | Snapshot người nhận và PIN | số liệu đã lưu người nhận và PIN | Snapshot receiver and PIN |
| `src/components/ParcelDeskView.jsx:370` | Liên hệ snapshot | Liên hệ số liệu đã lưu | Contact Snapshot |
| `src/components/ParcelDeskView.jsx:371` | PIN không hiển thị lại sau khi lưu và chỉ được hash ở backend. | PIN không hiển thị lại sau khi lưu và chỉ được hash ở máy chủ. | PIN does not re-show after saving and is only hash at Server. |
| `src/components/ParcelDeskView.jsx:379` | Chọn một bưu phẩm để xem version, snapshot và hành động kế tiếp. | Chọn một bưu phẩm để xem version, số liệu đã lưu và hành động kế tiếp. | Select a package to view version, Snapshot and next action. |
| `src/components/ParcelDeskView.jsx:388` | Thông tin snapshot và các bước xử lý sẽ hiển thị ở đây. | Thông tin số liệu đã lưu và các bước xử lý sẽ hiển thị ở đây. | Snapshot information and processing steps will be shown here. |
| `src/components/ParcelDeskView.jsx:389` | Snapshot lịch sử không đổi sau khi bàn giao. PIN attempts hiện tại: | số liệu đã lưu lịch sử không đổi sau khi bàn giao. PIN attempts hiện tại: | Snapshot history unchanged after handover. PIN Attempts current: |
| `src/components/ParcelDeskView.jsx:398` | Case, incident và bằng chứng | hồ sơ xử lý, incident và bằng chứng | Case, Incident and Evidence |
| `src/components/ParcelDeskView.jsx:402` | Case dùng chung | hồ sơ xử lý dùng chung | General Case |
| `src/components/ParcelDeskView.jsx:403` | Case | Hồ sơ xử lý | Service case |
| `src/components/ParcelDeskView.jsx:403` | · version | · phiên bản | · version |
| `src/components/ParcelDeskView.jsx:403` | Lý do mở Case | Lý do mở hồ sơ xử lý | Case Open Reason |
| `src/components/ParcelDeskView.jsx:403` | Mở Case | Mở hồ sơ xử lý | Open Case |
| `src/components/ParcelDeskView.jsx:403` | Case chỉ mở sau khi bàn giao hoặc khi đã ghi nhận ngoại lệ. | hồ sơ xử lý chỉ mở sau khi bàn giao hoặc khi đã ghi nhận ngoại lệ. | Case is only open after the handover or when the exception is noted. |
| `src/components/ParcelDeskView.jsx:406` | Security incident | Sự cố an ninh | Security incident |
| `src/components/ParcelDeskView.jsx:407` | Incident ID | Mã sự cố | Incident reference |
| `src/components/ParcelDeskView.jsx:417` | Timeline audit | Lịch sử xử lý | Activity log |
| `src/components/ParcelDeskView.jsx:417` | · correlation | · mã đối chiếu | · reference code |
| `src/components/PortalAdjustmentPanel.jsx:8` | Điều chỉnh & hoàn tiền | Điều chỉnh và hoàn tiền | Adjust and repayment |
| `src/components/PortalExtraPanels.jsx:47` | Phí & đối soát VNPay | Phí và đối soát VNPay | The fee and opposite VNPay |
| `src/components/PortalExtraPanels.jsx:93` | Xác minh & thời hạn | Xác minh và thời hạn | Confirmation & Timeout |
| `src/components/PortalExtraPanels.jsx:101` | Cẩm nang & lịch | Cẩm nang và lịch | Synchronising folder |
| `src/components/PortalExtraPanels.jsx:120` | Email đã xác minh với chủ tài khoản (khi dùng SMTP) | Thư điện tử đã xác minh với chủ tài khoản (khi dùng SMTP) | Emailed with account holders (when using SMTP) |
| `src/components/PortalExtraPanels.jsx:120` | Mật khẩu BQL xác thực lại | Mật khẩu Ban quản lý xác thực lại | Could not close temporary folder: %s |
| `src/components/PortalManagementView.jsx:33` | Hệ thống hủy các lượt chưa sử dụng trùng lịch và lập đề nghị điều chỉnh cho phí đã xuất hóa đơn. Lượt đang sử dụng cần BQL xử lý. | Hệ thống hủy các lượt chưa sử dụng trùng lịch và lập đề nghị điều chỉnh cho phí đã xuất hóa đơn. Lượt đang sử dụng cần Ban quản lý xử lý. | The system cancels unscheduled turns and sets the recommendation to adjust the bill's output fee. The pass is using the Management Office to handle it. |
| `src/components/PortalManagementView.jsx:38` | Công bố mức phí, quota và điều kiện sử dụng theo tòa nhà. | Công bố mức phí, hạn mức và điều kiện sử dụng theo tòa nhà. | Publishing costs, ivya and the conditions used by the building. |
| `src/components/PortalPanels.jsx:104` | Hồ sơ của tôi | Thông tin cá nhân | Personal information |
| `src/components/PortalPanels.jsx:105` | Email | Địa chỉ thư điện tử | Email address |
| `src/components/PortalPanels.jsx:106` | Theo hồ sơ đã được BQL duyệt | Theo hồ sơ đã được Ban quản lý duyệt | According to records approved by Management Office |
| `src/components/PortalPanels.jsx:131` | Email đề nghị | Thư điện tử đề nghị | Suggested email |
| `src/components/PortalPanels.jsx:154` | Nghiệp vụ BQL cho phép khi thi công | Nghiệp vụ Ban quản lý cho phép khi thi công | Business Management Office allows for construction |
| `src/components/PortalPanels.jsx:175` | Xe & thẻ | Xe và thẻ | Cars & Tags |
| `src/components/PortalPanels.jsx:211` | Trao đổi & phản hồi | Trao đổi và phản hồi | Exchange and Respond |
| `src/components/PropertyWorkflowPanel.jsx:47` | Hợp đồng & lịch sử căn | Hợp đồng và lịch sử căn hộ | Apartment leases and history |
| `src/components/PropertyWorkflowPanel.jsx:71` | Điện thoại đã che | Số điện thoại đã ẩn một phần | Masked phone number |
| `src/components/PropertyWorkflowPanel.jsx:72` | Email đã che | Địa chỉ thư điện tử đã ẩn một phần | Masked email address |
| `src/components/PropertyWorkflowPanel.jsx:81` | Căn {0} · {1} | Căn hộ {0} · {1} | Apartment {0} · {1} |
| `src/components/PropertyWorkflowPanel.jsx:83` | Cây phân khu – tòa – tầng – không gian/căn | Cấu trúc khu đô thị | Urban area structure |
| `src/components/PropertyWorkflowPanel.jsx:83` | Thiết lập tòa và hồ sơ đơn vị tại Vận hành & nguồn lực. Mã đã cấp được giữ ổn định. | Thiết lập tòa và hồ sơ đơn vị tại Vận hành và nguồn lực. Mã đã cấp được giữ ổn định. | Sets court and unit records at Operations and Resources. The code has been granted to hold steady. |
| `src/components/ResidentPortalView.jsx:99` | Chọn căn hộ từ danh sách máy chủ trả về. Không nhập tenant, site hoặc quyền vào biểu mẫu. | Chọn căn hộ từ danh sách máy chủ trả về. Không nhập tenant, khu đô thị hoặc quyền vào biểu mẫu. | Select the apartment from the returned server list. Do not enter tenant, Urban Area or access to the template. |
| `src/components/ResidentPortalView.jsx:116` | Hạn SLA | Hạn xử lý | Resolution deadline |
| `src/components/ResidentPortalView.jsx:142` | Công nợ & hóa đơn | Công nợ và hóa đơn | Balances and invoices |
| `src/components/ResidentPortalView.jsx:142` | Số liệu chỉ đọc từ AR ledger và snapshot hóa đơn tại một mốc xem cố định. | Số liệu chỉ đọc từ AR ledger và số liệu đã lưu hóa đơn tại một mốc xem cố định. | The data reads only from the ARIedger and Snapshot bill at a fixed view. |
| `src/components/ResidentPortalView.jsx:142` | As of | Tính đến | As of |
| `src/components/ResidentPortalView.jsx:148` | Payment hiển thị sau khi backend xác nhận. | Payment hiển thị sau khi máy chủ xác nhận. | Payment displays after Server confirmation. |
| `src/components/ResidentPortalView.jsx:149` | Toàn bộ dòng phí giữ nguyên snapshot lịch sử. | Toàn bộ dòng phí giữ nguyên số liệu đã lưu lịch sử. | The entire line of fees kept Snapshot history. |
| `src/components/ResidentPortalView.jsx:156` | Thông tin gửi tới đúng tài khoản và site hiện hành; mã đối chiếu giúp tra cứu khi cần hỗ trợ. | Thông tin gửi tới đúng tài khoản và khu đô thị hiện hành; mã đối chiếu giúp tra cứu khi cần hỗ trợ. | The information sent to the right account and Urban Area currently; the cross-reference code helps with research when there is a need for assistance. |
| `src/components/ResidentPortalView.jsx:332` | Liên hệ Ban quản lý để kiểm tra quan hệ cư trú hoặc quyền được ủy quyền. Bạn vẫn có thể mở Trợ lý & CSKH để xem hướng dẫn. | Liên hệ Ban quản lý để kiểm tra quan hệ cư trú hoặc quyền được ủy quyền. Bạn vẫn có thể mở Trợ lý và chăm sóc khách hàng để xem hướng dẫn. | Contact Management Office to test residential or proxy relations. You can still open Assistant and Customer Support for instruction. |
| `src/components/ResidentPortalView.jsx:333` | Mở Trợ lý & CSKH | Mở trợ lý nghiệp vụ | Open operations assistant |
| `src/components/ResidentPortalView.jsx:337` | Site hiện hành | Khu đô thị | Urban area |
| `src/components/ResidentPortalView.jsx:339` | Không gian cá nhân | Cổng cư dân | Resident portal |
| `src/components/ResidentPortalView.jsx:339` | Danh tính và căn hộ được đối chiếu ở máy chủ cho mỗi request. | Bạn chỉ xem được thông tin của căn hộ đã được xác nhận quyền truy cập. | You can only view apartments you have permission to access. |
| `src/components/ResidentPortalView.jsx:340` | Scope: | Phạm vi: | Scope: |
| `src/components/SadCompletionPanels.jsx:16` | Phiên bản & quyết định | Phiên bản và quyết định | Version and Decision |
| `src/components/SadCompletionPanels.jsx:32` | Hủy theo quyết định BQL | Hủy theo quyết định Ban quản lý | Cancel by Management Office Decision |
| `src/components/SadCompletionPanels.jsx:43` | Hạn SLA: | Hạn thời hạn xử lý: | SLA deadline: |
| `src/components/SadCompletionPanels.jsx:44` | Tiếp tục tính SLA | Tiếp tục tính thời hạn xử lý | Continue to calculate SLA |
| `src/components/SadCompletionPanels.jsx:56` | SLA, bàn giao & chất lượng dịch vụ | thời hạn xử lý, bàn giao và chất lượng dịch vụ | SLA, console and service quality |
| `src/components/SadCompletionPanels.jsx:56` | Chính sách được chụp lúc tạo yêu cầu; WAITING_INFO không tự dừng SLA. | Chính sách được chụp lúc tạo yêu cầu; WAITING_INFO không tự dừng thời hạn xử lý. | The policy was taken at the time of creation; WAICK_INFO did not stop SLA on its own. |
| `src/components/SadCompletionPanels.jsx:57` | Tạo phiên bản chính sách SLA | Tạo phiên bản chính sách thời hạn xử lý | Create SLA Policy Version |
| `src/components/SadCompletionPanels.jsx:60` | Nhóm nguyên nhân & CSAT | Nhóm nguyên nhân và CSAT | Group of Causes and CSAT |
| `src/components/SadCompletionPanels.jsx:89` | Đối chiếu & xác nhận | Đối chiếu và xác nhận | Cross-reference and Confirmation |
| `src/components/SadCompletionPanels.jsx:98` | Mở hồ sơ nguồn & căn cứ | Mở hồ sơ nguồn và căn cứ | Open source and base records |
| `src/components/SadCompletionPanels.jsx:98` | Nguồn hiện tại đã khác snapshot | Nguồn hiện tại đã khác số liệu đã lưu | Current source is different |
| `src/components/SadExtensionPanels.jsx:12` | Tiến độ, nghĩa vụ & nguồn kết quả | Tiến độ, nghĩa vụ và nguồn kết quả | Progress, Obligation, and Source of Results |
| `src/components/SadExtensionPanels.jsx:29` | Thiết lập & trao đổi dữ liệu | Thiết lập và trao đổi dữ liệu | Set and swap data |
| `src/components/SadExtensionPanels.jsx:50` | Mở gói dữ liệu & mã đối chiếu | Mở gói dữ liệu và mã đối chiếu | Open data packages and cross-reference codes |
| `src/components/SadExtensionPanels.jsx:64` | Trợ lý & CSKH | GreenAssistant | GreenAssistant |
| `src/components/SadExtensionPanels.jsx:82` | Trợ lý & hỗ trợ trực tiếp | Trợ lý và hỗ trợ trực tiếp | Direct Assistant & Support |
| `src/components/SadExtensionPanels.jsx:82` | Tra cứu nguồn được công bố, xem hồ sơ và chuyển nội dung tới CSKH. | Tra cứu nguồn được công bố, xem hồ sơ và chuyển nội dung tới chăm sóc khách hàng. | The source research was released, see the profile and transfer the content to Customer Support. |
| `src/components/SadExtensionPanels.jsx:100` | Chuyển đến CSKH | Chuyển đến chăm sóc khách hàng | Move to Customer Support |
| `src/components/SadExtensionPanels.jsx:101` | Chọn căn hộ để chuyển yêu cầu đến CSKH. | Chọn căn hộ để chuyển yêu cầu đến chăm sóc khách hàng. | Select the apartment to move the request to Customer Support. |
| `src/components/SadReportsPanel.jsx:21` | Snapshot | số liệu đã lưu | Snapshot |
| `src/components/SadReportsPanel.jsx:21` | Tải snapshot và chỉ tiêu | Tải số liệu đã lưu và chỉ tiêu | Download Snapshot and quota |
| `src/components/SadReportsPanel.jsx:31` | KPI, chi tiết & chứng từ | Chỉ tiêu, số liệu chi tiết và chứng từ | Performance indicators, details and supporting documents |
| `src/components/SadReportsPanel.jsx:31` | Tạo snapshot theo tòa | Tạo số liệu đã lưu theo tòa | Create Snapshot in Court |
| `src/components/SadReportsPanel.jsx:31` | Xem chỉ tiêu & chi tiết | Xem chỉ tiêu và chi tiết | View quotas and details |
| `src/components/SadWorkDetails.jsx:20` | So sánh ngân sách & chứng từ | So sánh ngân sách và chứng từ | Compare budgets and certificates from |
| `src/components/SadWorkDetails.jsx:27` | Đào tạo, tiếp nhận & bàn giao của tôi | Đào tạo, tiếp nhận và bàn giao của tôi | Train, take and hand me |
| `src/components/SecurityDesktopView.jsx:117` | {0} · Danh sách ca và ngoại lệ được backend lọc theo phiên. | {0} · Danh sách ca và ngoại lệ được máy chủ lọc theo phiên. | {0} · List of songs and exceptions filtered by Server. |
| `src/components/SecurityDesktopView.jsx:144` | Chờ nhân viên tiếp nhận tại Đào tạo & Nhận việc; đầu mối điều phối vẫn chịu trách nhiệm. | Chờ nhân viên tiếp nhận tại Đào tạo và Nhận việc; đầu mối điều phối vẫn chịu trách nhiệm. | Wait for the staff to receive training and take the job; the coordinator lead remains in charge. |
| `src/components/SecurityDesktopView.jsx:145` | Nhân viên được phân công cần tiếp nhận tại Đào tạo & Nhận việc và tự bắt đầu ca trực. | Nhân viên được phân công cần tiếp nhận tại Đào tạo và Nhận việc và tự bắt đầu ca trực. | The assigned staff needed to receive at the Training and Get the Work and start the shift on their own. |
| `src/components/SecurityDesktopView.jsx:153` | Check-in | Ghi nhận vào ca | Check in |
| `src/components/SecurityDesktopView.jsx:155` | PCCC | Phòng cháy và chữa cháy | Fire safety |
| `src/components/SecurityDesktopView.jsx:165` | Escalation: | Chuyển cấp xử lý: | Escalation: |
| `src/components/Sidebar.jsx:19` | Site đang hoạt động | Khu đô thị | Urban area |
| `src/components/Sidebar.jsx:23` | Chưa có site | Chưa có khu đô thị | No urban areas available |
| `src/components/Sidebar.jsx:26` | Phạm vi do máy chủ cấp | Phạm vi được cấp quyền | Authorized access |
| `src/components/staff/CreateServiceRequestForm.jsx:141` | Phiên CSKH hiện tại chưa có grant tòa nhà phù hợp. Liên hệ quản trị viên để được cấp quyền. | Phiên chăm sóc khách hàng hiện tại chưa có grant tòa nhà phù hợp. Liên hệ quản trị viên để được cấp quyền. | The current version of Customer Support does not have a match building. The administrator's connection to be licensed. |
| `src/components/staff/SessionDashboard.jsx:21` | Không gian {0} | {0} | {0} |
| `src/components/staff/SessionDashboard.jsx:25` | Dữ liệu từ trang yêu cầu hiện tại, sắp theo hạn SLA. | Danh sách được sắp xếp theo hạn xử lý. | Requests are sorted by their resolution deadline. |
| `src/components/staff/SessionDashboard.jsx:28` | Phiên đã xác thực, nhưng backend hiện chưa cấp endpoint công việc phù hợp. Frontend không gọi Service Request thay cho một module khác. | Vai trò hiện tại chưa có danh sách công việc. Bạn có thể mở các mục được cấp quyền trong thanh điều hướng. | Your role does not have a work list. Use the navigation menu to open the sections you can access. |
| `src/components/staff/SessionDashboard.jsx:29` | Giới hạn phiên | Quyền truy cập | Access permissions |
| `src/components/staff/StaffLogin.jsx:28` | Dành cho cư dân, nhân viên & Ban quản lý · Vai trò do máy chủ xác minh | Dành cho cư dân, nhân viên và Ban quản lý · Vai trò do máy chủ xác minh | For residents, employees, and Management Office · Role confirmed by Server |
| `src/components/TasksDesktopView.jsx:62` | Khi có yêu cầu thuộc site hoặc tòa nhà được cấp, danh sách sẽ xuất hiện tại đây. | Khi có yêu cầu thuộc khu đô thị hoặc tòa nhà được cấp, danh sách sẽ xuất hiện tại đây. | When requests are made in Urban Area or the building is granted, the list will appear here. |
| `src/components/TasksDesktopView.jsx:66` | SLA / Hạn xử lý | Hạn xử lý | Resolution deadline |
| `src/components/Unit360View.jsx:85` | Hồ sơ không gian | Thông tin căn hộ | Apartment information |
| `src/components/Unit360View.jsx:85` | Tra cứu Căn hộ 360° | Tra cứu căn hộ | Apartment lookup |
| `src/components/Unit360View.jsx:85` | {0} · Máy chủ tự áp dụng tenant, site, tòa nhà và projection theo phiên. | {0} · Máy chủ tự áp dụng tenant, khu đô thị, tòa nhà và projection theo phiên. | {0} · Server self-imposed tenant, Urban Area, building and projection in session. |
| `src/components/Unit360View.jsx:89` | Unit ID | Mã căn hộ | Apartment identifier |
| `src/components/Unit360View.jsx:94` | Chỉ Unit ID được gửi lên API. Giao diện không gửi tenant, role, site hay building scope. | Sử dụng mã căn hộ để tra cứu. | Enter the apartment reference to search. |
| `src/components/Unit360View.jsx:105` | Căn {0} | Căn hộ {0} | Apartment {0} |
| `src/components/Unit360View.jsx:112` | Building ID | Mã tòa nhà | Building identifier |
| `src/components/Unit360View.jsx:114` | Thông tin hiển thị là projection do backend quyết định cho đúng record và quyền phiên. | Thông tin hiển thị theo quyền truy cập của bạn. | You can see the information your account has access to. |
| `src/components/Unit360View.jsx:119` | Điều này không có nghĩa căn hộ đang trống. Backend không trả quan hệ cư dân cho vai trò hiện tại. | Điều này không có nghĩa căn hộ đang trống. Máy chủ không trả quan hệ cư dân cho vai trò hiện tại. | This does not mean the apartment is empty. Server does not pay residential relations for the current role. |
| `src/components/Unit360View.jsx:120` | Hồ sơ căn hộ hợp lệ nhưng API không trả quan hệ cư dân đang hoạt động trong projection hiện tại. | Chưa có thông tin cư trú đang có hiệu lực. | No current occupancy records. |
| `src/components/WorkOrderWorkspace.jsx:116` | Đang tải hồ sơ và Work Order từ máy chủ… | Đang tải hồ sơ yêu cầu và phiếu giao việc… | Loading the service request and work orders… |
| `src/components/WorkOrderWorkspace.jsx:122` | Hạn SLA | Hạn xử lý | Resolution deadline |
| `src/components/WorkOrderWorkspace.jsx:135` | Tạo Work Order | Lập phiếu giao việc | Create work order |
| `src/components/WorkOrderWorkspace.jsx:135` | Mỗi dòng trong checklist trở thành một mục cần ghi nhận kết quả. | Mỗi dòng trong danh sách kiểm tra trở thành một mục cần ghi nhận kết quả. | Each line in Checklist becomes an item to record the results. |
| `src/components/WorkOrderWorkspace.jsx:139` | Checklist | Danh sách kiểm tra | Checklist |
| `src/components/WorkOrderWorkspace.jsx:145` | Work Orders | Các phiếu giao việc | Work orders |
| `src/components/WorkOrderWorkspace.jsx:146` | Chưa có Work Order. Khi được phân loại, yêu cầu có thể được chuyển thành công việc xử lý. | Chưa có phiếu giao việc. Khi được phân loại, yêu cầu có thể được chuyển thành công việc xử lý. | No Work Order yet. When classified, the request can be converted into processing work. |
| `src/components/WorkOrderWorkspace.jsx:284` | Đóng Work Order | Đóng phiếu giao việc | Close work order |
| `src/components/WorkOrderWorkspace.jsx:286` | Hủy Work Order | Hủy phiếu giao việc | Cancel work order |
