# AGENTS.md — Quy tắc làm việc trong dự án GreenCity

## 1. Phạm vi áp dụng

Tệp này hướng dẫn trợ lý lập trình khi thực hiện công việc trong toàn bộ kho mã nguồn GreenCity. Các quy tắc dưới đây bắt buộc áp dụng khi lập trình, chỉnh sửa mã nguồn, tạo hoặc di chuyển tệp, tạo hoặc chỉnh sửa tài liệu, và kiểm tra các thay đổi thuộc dự án. Giao tiếp, giải thích và báo cáo kết quả cho người dùng bằng tiếng Việt. Yêu cầu cụ thể do người dùng đưa ra cho công việc hiện tại được ưu tiên khi khác với hướng dẫn chung trong tệp này.

GreenCity là hệ thống quản lý vận hành khu đô thị với ba cổng truy cập riêng biệt dành cho nhân sự vận hành nội bộ, cư dân và đơn vị kinh doanh. Máy chủ FastAPI và PostgreSQL kiểm soát mười một vai trò. Web sử dụng React và Vite. Hai ứng dụng Android sử dụng Flutter và Dart. Ứng dụng cư dân nằm trong `greencity-mobile/`, ứng dụng tác nghiệp nhân sự trong `greencity-ops/` và gói dùng chung trong `packages/greencity_core/`. Theo quyết định ngày 13 tháng 12 năm 2026, triển khai trực tiếp GreenCity Ops trên Android, bỏ qua đợt phát triển Web di động dành cho nhân sự. Duy trì các luồng Web hiện có.

Mọi đường dẫn trong tệp này tính từ thư mục chứa `AGENTS.md` và [README.md](README.md). Khi mở thư mục cha `btl/`, chuyển vào `project/` trước khi dùng các đường dẫn này. Đọc hướng dẫn thiết lập và kiểm thử trong `README.md`, sau đó đối chiếu mã nguồn, cấu hình và quy trình kiểm tra tự động của phần đang sửa.

## 2. Quy tắc viết mã nguồn và chốt chặn bảo mật bắt buộc

### Không thêm chú thích vào mã nguồn

- Tuyệt đối không thêm chú thích mới khi tạo tệp mã nguồn hoặc chỉnh sửa mã hiện có. Quy tắc áp dụng cho chú thích một dòng như `//`, `#` và `--`, chú thích nhiều dòng như `/* */`, chú thích HTML như `<!-- -->`, chú thích trong JSX như `{/* */}`, chuỗi mô tả trong mã nguồn như `""" """` hoặc docstring, và ghi chú `TODO` hoặc `FIXME`. Quy tắc này áp dụng cả khi dùng chú thích để vô hiệu hóa một đoạn mã.
- Không tự ý xóa chú thích đã có sẵn ở những đoạn mã không liên quan đến thay đổi hiện tại.
- Ngoại lệ kỹ thuật bắt buộc đối với quy tắc không viết chú thích gồm các trường hợp sau.
  - Giữ nguyên phần đầu tệp và cấu trúc tiêu chuẩn do Alembic tự động sinh trong `backend/alembic/versions/` (bao gồm chuỗi mô tả phiên bản và dòng `# revision identifiers`) để tránh lỗi công cụ nâng cấp cơ sở dữ liệu.
  - Giữ nguyên dòng khai báo trình thông dịch (`shebang` như `#!/bin/sh`, `#!/usr/bin/env bash` hoặc `#!/usr/bin/env python3`) ở đầu các tệp kịch bản thực thi trong thư mục `backend/scripts/`, `greencity-app/scripts/` và `deploy/`.
  - Khi trình kiểm tra mã nguồn hoặc kiểm tra kiểu dữ liệu báo cảnh báo, ưu tiên sửa mã nguồn để hết cảnh báo. Chỉ sử dụng chỉ thị bỏ qua cảnh báo bắt buộc (như `# type: ignore` hoặc `// eslint-disable-next-line`) khi không thể xử lý bằng cách sửa mã, và không viết kèm lời giải thích phía sau chỉ thị đó.
- Khi cần giải thích lý do thay đổi hoặc cách xử lý nghiệp vụ, trình bày trong khung chat. Không đưa phần giải thích đó vào tệp mã nguồn.

### Quy ước mã nguồn

- Viết mã tự giải thích. Đặt tên biến, hàm, lớp và tệp rõ ràng, nhất quán với thuật ngữ của dự án và đủ cụ thể để người đọc hiểu chức năng mà không cần chú thích.
- Dùng lại các thành phần, hàm và dịch vụ hiện có nếu chúng đáp ứng đúng yêu cầu. Giữ hành vi mà những nơi đang sử dụng mã nguồn phụ thuộc vào, trừ phần hành vi được yêu cầu thay đổi. Chỉ sửa các tệp liên quan và giữ nguyên các chỉnh sửa khác của người dùng.

### Chốt chặn bảo mật bất biến của GreenCity

- Phân quyền luôn do máy chủ quyết định theo cơ chế đóng an toàn. Không bao giờ tin vào tham số vai trò, mã khu đô thị hoặc mã tòa nhà do trình khách tự gửi lên để mở rộng quyền.
- Với tài nguyên theo tòa nhà, áp dụng điều kiện về đơn vị quản lý (`tenant_id`), khu đô thị đang hoạt động (`site_id`) và phạm vi tòa được phép ngay trong truy vấn SQL. Với nhân sự, kết hợp `context.scope_conditions` với tập tòa từ `context.building_ids_for` hoặc điều kiện `staff_conditions`. Tập tòa được cấp quyền rỗng phải đóng an toàn (trả kết quả rỗng hoặc từ chối bằng `scope_not_found` tùy hợp đồng điểm cuối, tuyệt đối không mở rộng sang toàn khu đô thị). Dùng `context.assert_building_role` để xác nhận quyền khi thao tác cần quyền nhân sự trên một tòa cụ thể. Với cư dân và đơn vị kinh doanh, đối chiếu quyền chức năng và quan hệ với căn hộ hoặc hồ sơ tương ứng.
- Dùng `context.assert_site_wide_role` cho nghiệp vụ yêu cầu quyền toàn khu đô thị, chẳng hạn quản lý cấu hình dùng chung. Khi đọc nội dung đã công bố cho cư dân hoặc đơn vị kinh doanh, áp dụng chính sách xem của tài nguyên theo khu đô thị đang hoạt động, đối tượng được xem, trạng thái công bố và quan hệ với căn hộ hoặc hồ sơ khi có yêu cầu.
- Vai trò đơn vị kinh doanh (`merchant`) luôn độc lập hoàn toàn (`person_id is None`), không bao giờ trộn chung với vai trò nhân sự nội bộ hoặc vai trò cư dân (`resident`).
- Mọi điểm cuối ghi dữ liệu có hỗ trợ `Idempotency-Key` phải kiểm tra quyền hiện tại trên đúng tài nguyên và phạm vi gắn với yêu cầu đã lưu trước khi trả phản hồi khi phát lại. Dùng cơ chế hậu kiểm của phân hệ tương ứng, chẳng hạn tham số `authorize_replay` của phân hệ kinh doanh hoặc bước kiểm tra trong hàm `command` của cổng cư dân.
- Mọi điểm cuối gọi mô hình ngôn ngữ lớn hoặc thị giác máy tính phải tiêu thụ hạn mức tương ứng qua `consume_request_budget` hoặc `consume_workflow_budget` trước khi gọi mô hình. Cung cấp phương án dự phòng tất định (`RULES` hoặc hướng dẫn đối chiếu thủ công) khi mô hình không khả dụng.
- Sau khi mô hình xử lý, nạp lại ngữ cảnh phiên và phân quyền hiện hành từ cơ sở dữ liệu (qua `reload_current_user_context` hoặc `get_current_user_context`), đồng thời kiểm tra lại phiên bản và trạng thái công bố, cách ly hoặc thu hồi của nguồn trước khi trả dữ liệu cần phân quyền, kể cả ở điểm cuối chỉ đọc.
- Khi cần ghi dữ liệu sau lời gọi mô hình qua `await`, nạp lại ngữ cảnh phiên hiện hành rồi mở giao dịch ghi và khóa các hàng cần cập nhật sau khi lời gọi hoàn tất. Trong giao dịch đó, kiểm tra lại quyền hiện hành, phiên bản bản ghi và trạng thái cách ly hoặc thu hồi của chứng từ trước khi ghi.

### Phiên đăng nhập, dữ liệu di động và đồng bộ

- Ứng dụng cư dân kiểm tra `isResidentPortalEligible` trong `greencity-mobile/lib/core/auth/auth_models.dart` và xử lý phiên trong `session_controller.dart` cùng thư mục. Giữ điều kiện có vai trò `resident` và định danh cư dân hợp lệ. Tách màn hình tác nghiệp nhân sự khỏi ứng dụng cư dân. Kiểm tra quyền trên máy chủ đối với từng hành động ngay cả khi giao diện đã ẩn nút.
- Khi đổi khu đô thị qua `POST /api/v1/auth/switch-site`, dùng `active_site_id` và phạm vi máy chủ trả về. Khi đổi tài khoản, đổi khu đô thị, hết phiên hoặc đăng xuất, dừng luồng sự kiện cũ và ngăn phản hồi đến muộn hiển thị dữ liệu của phiên trước. Kiểm tra lại quyền trước khi mở đối tượng từ thông báo.
- Chỉ lưu tài nguyên công khai trong bộ nhớ đệm của `greencity-app/public/sw.js`. Giữ ảnh riêng tư ngoài thư viện ảnh chung và nhật ký. Phân biệt ảnh xem lại trong bộ nhớ với ảnh chụp đang chờ gửi. Trong hàng đợi ngoại tuyến của GreenCity Ops, mã hóa bản nháp và tệp chờ gửi, tách theo môi trường, địa chỉ máy chủ, đơn vị quản lý, tài khoản, khu đô thị và vai trò. Xác minh lại quyền và phân công trước khi tiếp tục gửi.
- Đối chiếu từng thao tác với hợp đồng máy chủ. Chỉ dùng lại `Idempotency-Key` cho cùng nội dung tại điểm cuối hỗ trợ khóa này. Khi có `expected_version`, gửi phiên bản đúng của đối tượng hoặc mục đang sửa. Nếu mất phản hồi, kiểm tra kết quả trên máy chủ trước khi gửi lại. Phân biệt đã lưu nháp, đã đồng bộ, chờ nghiệm thu và đã hoàn thành.

## 3. Cấu trúc thư mục

Trước khi tạo hoặc di chuyển tệp, kiểm tra cây thư mục ở khu vực liên quan và xem các tệp cùng chức năng để xác định vị trí, tên tệp và cách tổ chức. Đặt tệp theo chức năng trong cấu trúc hiện có. Không tự ý thay đổi kiến trúc, tạo thư mục cấp cao, đổi tên thư mục gốc hoặc phá vỡ quy ước đặt tên tệp và thư mục.

Nếu công việc bắt buộc phải tạo thư mục mới ngoài cấu trúc hiện có và người dùng chưa xác nhận việc đó, trình bày vị trí dự kiến, chức năng và lý do cần tạo, rồi chờ người dùng xác nhận trước khi tạo. Khi người dùng đã phê duyệt đúng phạm vi này, tiếp tục thực hiện theo quyết định đã có.

### Giao diện Web trên máy tính và điện thoại

- `greencity-app/src/main.jsx` khởi tạo giao diện. `greencity-app/src/App.jsx` và `greencity-app/src/index.css` quản lý khung ứng dụng và bố cục chung. Đối chiếu vai trò và điều hướng tại `greencity-app/src/data/authSession.js` và `greencity-app/src/data/navigation.js`.

- `greencity-app/src/components/` chứa các thành phần giao diện.
- `greencity-app/src/services/` chứa mã giao tiếp với máy chủ và các dịch vụ dùng ở giao diện.
- `greencity-app/src/data/` chứa dữ liệu, hằng số và hàm biến đổi trạng thái dùng ở giao diện.
- `greencity-app/src/preferences/` chứa mã xử lý tùy chọn hiển thị và bộ từ điển đa ngôn ngữ của người dùng.
- `greencity-app/public/` chứa tài nguyên tĩnh công khai (hình ảnh, biểu tượng và tệp cấu hình ứng dụng web).
- `greencity-app/tests/` chứa các bài kiểm tra giao diện. `greencity-app/scripts/` chứa các chương trình hỗ trợ và kiểm tra mã nguồn giao diện.
- Khi tối ưu cho nhân sự hiện trường, kiểm tra thành phần nghiệp vụ đang dùng trên máy tính trước khi tách giao diện theo kích thước màn hình. Tái sử dụng dịch vụ, dữ liệu và quy tắc trạng thái. Giữ luồng điều phối, hội thoại và cuộc gọi của Chăm sóc khách hàng trên máy tính.

### Ứng dụng Android cư dân hiện có

- `greencity-mobile/pubspec.yaml` khai báo thư viện và tài nguyên. `pubspec.lock` trong cùng thư mục ghi phiên bản đã khóa. Giữ nguyên phiên bản phụ thuộc khi công việc không yêu cầu thay đổi.
- `greencity-mobile/lib/app/` chứa cấu hình môi trường, khung ứng dụng trong `shell/` và giao diện chung trong `theme/`. Đối chiếu `app_config.dart` với [cấu hình Android](greencity-mobile/android/app/build.gradle.kts). Ghép đúng biến thể `dev`, `staging` và `prod` với `lib/main_dev.dart`, `lib/main_staging.dart` và `lib/main_prod.dart` tương ứng. `lib/main.dart` hiện khởi động môi trường phát triển.
- `greencity-mobile/lib/core/` chứa xác thực (`auth/`), ngôn ngữ (`i18n/`), giao tiếp máy chủ (`network/`), sự kiện thời gian thực (`realtime/`), bảo mật (`security/`), lưu trữ (`storage/`), nhận diện (`theme/`) và thành phần giao diện dùng lại (`widgets/`).
- `greencity-mobile/lib/features/` tổ chức theo nghiệp vụ. Đặt màn hình, bộ điều khiển và mô hình vào phân hệ tương ứng, chẳng hạn `service_requests/` cho yêu cầu dịch vụ, `finance/` cho tài chính, `support_chat/` và `support_call/` cho hỗ trợ cư dân. Xem các tệp cùng phân hệ trước khi thêm tệp mới.
- `greencity-mobile/assets/` chứa tài nguyên thương hiệu, trợ lý và hình minh họa. `greencity-mobile/android/app/src/` chứa phần Android dùng chung và cấu hình riêng theo biến thể. Đặt kiểm thử trong `greencity-mobile/test/core/`, `greencity-mobile/test/features/` hoặc tệp kiểm thử giao diện tương ứng. Không sửa trực tiếp đầu ra sinh tự động trong `.dart_tool/` hoặc `build/`.

### GreenCity Ops và gói Flutter dùng chung

- [GreenCity Ops](greencity-ops/README.md) là ứng dụng Android nhân sự với mã `vn.greencity.ops`, tách khỏi `vn.greencity.resident`. Bản phát triển đầu tiên dành cho Kỹ thuật viên và Bảo vệ. Nhân viên vệ sinh và Tổ trưởng kỹ thuật thuộc kế hoạch phiên bản 1.1. Đối chiếu phiên bản thực tế và quyền máy chủ trước khi mở chức năng. Đơn vị kinh doanh tiếp tục dùng cổng riêng.
- `greencity-ops/lib/app/` chứa khung ứng dụng, cấu hình môi trường, phiên, kiểm tra vai trò và thành phần giao diện. Ghép các tệp `lib/main_dev.dart`, `lib/main_staging.dart`, `lib/main_prod.dart` với đúng biến thể trong [cấu hình Android nhân sự](greencity-ops/android/app/build.gradle.kts). Phần kết nối máy ảnh, kho khóa Android và lưu trữ riêng nằm trong `greencity-ops/android/app/src/main/`.
- `greencity-ops/lib/features/` chứa lịch, thông báo và tài khoản trong `common.dart`, phiếu kỹ thuật trong `technician.dart`, ca trực và tra cứu trong `security.dart`, lượt gửi xe vãng lai trong `parking.dart`, sự cố và biên bản trong `reports.dart`, chụp và xem ảnh riêng tư trong `evidence.dart`, màn hình đồng bộ và bản nháp trong `outbox.dart`. [Hàng đợi tác nghiệp](greencity-ops/lib/app/field_queue.dart) thuộc phiên trong `lib/app/session.dart`. Giữ nguyên nội dung và khóa chống ghi trùng của ảnh khi thử lại. Chỉ tự động thử lại ảnh người dùng đã yêu cầu gửi khi ứng dụng đang mở. Việc gửi báo cáo hoặc tạo biên bản trên máy chủ cần thao tác xác nhận. Khi sửa hàng đợi, chạy cả [kiểm thử hàng đợi](greencity-ops/test/field_queue_test.dart) và kiểm thử liên thông. Khi đổi phiên, kiểm tra cả dữ liệu đang hiển thị và dữ liệu còn trên thiết bị. Không gửi ảnh chờ lên hồ sơ khác.
- `packages/greencity_core/lib/` chứa các mô hình xác thực chung trong `auth/`, giao tiếp máy chủ, xử lý lỗi và khóa chống ghi trùng trong `network/`, kết nối sự kiện trong `realtime/`. Hai ứng dụng tham chiếu gói cục bộ bằng `path`. Khi tách tiếp phần dùng chung, chuyển từng nhóm chức năng và kiểm tra cả nơi gọi cũ lẫn mới. Giữ chính sách vai trò, phiên, điều hướng, thanh toán cư dân, ảnh và hàng đợi nghiệp vụ ở ứng dụng tương ứng.

- [Yêu cầu cư dân chuyển sang An ninh](greencity-ops/lib/features/security_requests.dart) và [bàn giao ca](greencity-ops/lib/features/security_handoff.dart) dùng quyền của ca trực và phân công do máy chủ xác nhận. Chỉ lấy gợi ý bàn giao khi máy chủ bật tính năng và người dùng yêu cầu. Giữ nguyên nội dung người dùng đã nhập và cho phép bàn giao thủ công. Khi gửi lại nhật ký tuần tra trong kho mã hóa, giữ nguyên thời điểm, nội dung, khung tuần tra và khóa chống ghi trùng.
- Khi sửa ảnh sự cố hoặc biên bản, đối chiếu [điểm cuối bằng chứng](backend/app/api/field_evidence.py), [giao diện Web](greencity-app/src/components/FieldEvidence.jsx) và [ứng dụng cư dân](greencity-mobile/lib/features/home_content/community_hub_screen.dart). Chạy `npm run test:field-evidence` trong `greencity-app/` để kiểm tra luồng xác minh, công bố và thu hồi ảnh bằng dữ liệu giả lập. Các thao tác công bố dùng phiên bản của từng ảnh. Kiểm tra lại quyền xem khi đổi tài khoản, đổi khu đô thị hoặc mở lại ảnh.
- Khi sửa giờ bãi xe, đối chiếu giá trị `SERVER_NOW` ở cả ứng dụng và máy chủ. Chạy [kiểm thử hồi quy hiện trường](greencity-ops/test/field_regressions_test.dart) và [kiểm thử liên thông](greencity-ops/test/backend_contract.dart). Chữ ký phát hành của ứng dụng nhân sự được cấp qua môi trường đóng gói theo [hướng dẫn cấu hình](greencity-ops/README.md). Không đưa kho khóa hoặc mật khẩu vào kho mã nguồn.

### Máy chủ ứng dụng và cơ sở dữ liệu

- `backend/app/api/` chứa các điểm cuối của API. `backend/app/services/` chứa phần xử lý nghiệp vụ.
- `backend/app/models/` chứa mô hình dữ liệu. `backend/app/schemas/` chứa định nghĩa dữ liệu đầu vào và đầu ra.
- `backend/app/core/` chứa các thành phần nền tảng của máy chủ ứng dụng. `backend/app/middleware/` chứa phần xử lý trung gian cho yêu cầu và phản hồi HTTP.
- `backend/alembic/versions/` chứa các bản nâng cấp lược đồ cơ sở dữ liệu.
- `backend/demo_knowledge_pack/` chứa bộ dữ liệu tri thức mẫu dùng cho thử nghiệm trợ lý ảo.
- `backend/tests/` chứa các bài kiểm tra máy chủ. `backend/scripts/` chứa các chương trình hỗ trợ quản lý, vận hành và kiểm tra.

### Tài liệu, triển khai và kiểm tra tự động

- `documents/` chứa tài liệu của dự án. Kiểm tra cách sắp xếp tài liệu cùng chủ đề trước khi chọn vị trí lưu.
- Khi làm việc với Android, tra cứu `documents/Ke_hoach_phat_trien_ung_dung_Android_GreenCity.md` cho ứng dụng cư dân và `documents/Ke_hoach_trien_khai_greencity_ops.md` cho nhân sự. Đối chiếu đặc tả máy chủ, sổ tay kiểm thử và nhật ký quyết định cùng thư mục nếu có. Một số tệp Markdown trong `documents/` chỉ được lưu tại máy theo `.gitignore`. Phân biệt các đề xuất trong tài liệu với chức năng đã có trong mã nguồn và kết quả đã kiểm thử.
- `deploy/` chứa cấu hình và chương trình triển khai container và cổng đảo ngược.
- `.github/workflows/` chứa các quy trình kiểm tra và tự động hóa trên GitHub. Đối chiếu lệnh kiểm tra với [quy trình chất lượng và bảo mật](.github/workflows/quality-security.yml) và bằng chứng phát hành với [quy trình phát hành](.github/workflows/release-evidence.yml).

## 4. Quy tắc thiết kế và soạn thảo tài liệu

Áp dụng các quy tắc sau cho mọi tài liệu chính thức, báo cáo và tệp tài liệu được tạo hoặc chỉnh sửa trong dự án, bao gồm Markdown, HTML, PDF, DOCX, hướng dẫn kỹ thuật, bảng biểu và sơ đồ.

- **Viết đầy đủ từ ngữ.** Không tự ý viết tắt từ, thuật ngữ hoặc cụm từ tiếng Việt. Giữ nguyên tên riêng, các định danh kỹ thuật bắt buộc như `API`, `HTTP`, `HTTPS`, `SQL`, `JSON`, `URL`, `ID`, `UUID`, `JWT`, `HTML`, `CSS`, `PDF`, `CSV`, `XLSX`, `DOCX`, `SHA-256`, `HMAC`, `RBAC`, `TLS`, `CORS`, `AI`, `OCR`, `RAG`, `SLA`, hoặc cách viết tắt mà người dùng yêu cầu rõ ràng.
- **Giữ đầy đủ nội dung.** Trình bày toàn bộ ý, lập luận, bước thực hiện và chi tiết người dùng cung cấp hoặc yêu cầu. Không lược bỏ ý, tự tóm tắt cho ngắn hoặc dùng các cụm thay thế như dấu ba chấm, “vân vân”, “tương tự như trên” để bỏ qua nội dung.
- **Dùng chữ đen trên nền trắng.** Đặt màu chữ `#000000` và màu nền `#FFFFFF` cho văn bản, tiêu đề, bảng biểu, hộp thông tin và sơ đồ. Khi xuất tài liệu, không dùng chế độ tối, màu nền làm nổi bật hoặc màu chữ trang trí. Với Markdown hiển thị trong ứng dụng, màu do trình đọc điều khiển. Khi xuất bản có định dạng từ Markdown, chọn cấu hình chữ đen và nền trắng rồi kiểm tra bản xuất.
- **Trình bày bảng trên nền trắng đồng nhất.** Hàng tiêu đề và tất cả các hàng dữ liệu đều dùng chữ đen, nền trắng. Không tô màu hàng tiêu đề hoặc tô màu xen kẽ giữa các hàng. Chỉ dùng đường viền mảnh màu đen hoặc xám đậm.
- **Kiểm tra bản cuối.** Đối chiếu nội dung với yêu cầu và nguồn được cung cấp. Nếu có bản xuất, kiểm tra nền, màu chữ, bảng, sơ đồ và cách ngắt trang để bảo đảm nội dung hiển thị đầy đủ.

## 5. Kiểm tra thay đổi trước khi hoàn tất

1. Đọc yêu cầu, kiểm tra các tệp đang thay đổi và lần theo luồng người dùng hoặc nơi gọi mã có liên quan trước khi chỉnh sửa.
2. Khi thay đổi quyền truy cập, kiểm tra ở máy chủ theo vai trò và phạm vi khu đô thị, tòa nhà hoặc hồ sơ tương ứng. Dùng dữ liệu giả lập trong môi trường kiểm tra tách biệt. Không đưa mật khẩu, khóa truy cập hoặc dữ liệu cá nhân thật vào mã nguồn, tài liệu, đầu ra kiểm tra hoặc lịch sử Git.
3. Khi chỉnh sửa giao diện Web, chọn các lệnh phù hợp từ `greencity-app/`. Dùng `npm run check:source` để phát hiện một số mẫu bị chặn trong mã nguồn giao diện, gồm mã nguyên mẫu cũ, lệnh gỡ lỗi, chuỗi giống khóa truy cập và địa chỉ web tuyệt đối viết cố định. Đối chiếu quy tắc về chú thích trên phần mã nguồn thay đổi. Dùng `npm test` để chạy các bài kiểm tra tự động và `npm run build` để kiểm tra quá trình đóng gói. Với thay đổi ảnh hưởng đến thao tác người dùng, kiểm tra luồng liên quan trên trình duyệt theo `README.md`. Khi thay đổi tác nghiệp hiện trường, chọn kịch bản liên quan trong `greencity-app/package.json`, gồm `npm run test:work-orders`, `npm run test:maintenance`, `npm run test:security`, `npm run test:cleaning`, `npm run test:parcel` và `npm run test:staff`. Kiểm tra cả điện thoại và máy tính nếu dùng chung thành phần.
4. Khi chỉnh sửa máy chủ, chạy các bài kiểm tra liên quan trong `backend/tests/`. Nếu thay đổi ảnh hưởng đến lược đồ, phân quyền hoặc cách đọc và ghi dữ liệu, chạy kiểm thử trên cụm PostgreSQL cô lập tạm thời bằng `backend/scripts/test_isolated.py` theo hướng dẫn tại `README.md` (tuyệt đối không chạy kiểm thử phá hủy trên cơ sở dữ liệu phát triển cục bộ trong `backend/.local/postgres/`).
5. Khi chỉnh sửa ứng dụng cư dân, chạy trong `greencity-mobile/` theo quy trình kiểm tra tự động của dự án. Dùng `flutter pub get --enforce-lockfile` để khôi phục thư viện theo phiên bản đã khóa, `flutter analyze --no-pub --fatal-infos --fatal-warnings` để phân tích tĩnh và `flutter test --no-pub` để kiểm thử. Kiểm tra bản cài phát triển bằng `flutter build apk --debug --flavor dev --target lib/main_dev.dart --no-pub`. Với thay đổi giao diện, kiểm tra luồng liên quan trên thiết bị hoặc máy giả lập và ghi rõ môi trường đã dùng.
6. Khi sửa GreenCity Ops, chạy các lệnh Flutter tại bước 5 trong `greencity-ops/` và đối chiếu [hướng dẫn kiểm thử liên thông](greencity-ops/README.md). Khi thay đổi hợp đồng máy chủ hoặc gói Flutter dùng chung, chạy phân tích tĩnh và kiểm thử trong `packages/greencity_core/` và từng ứng dụng bị ảnh hưởng. Chỉ đóng gói các ứng dụng. Kiểm thử liên thông tại `backend/tests/test_greencity_ops_client.py` cần bật `GREENCITY_OPS_FLUTTER_TEST=1` khi chạy bằng trình kiểm thử PostgreSQL cô lập. Khi thay đổi đồng bộ hoặc phiên, thử mất mạng, mất phản hồi sau khi máy chủ đã ghi, đổi tài khoản, chuyển khu đô thị và thu hồi quyền. Với cuộc gọi giữa Android và Web, dùng kịch bản kiểm thử liên thông trong `README.md`.
7. Khi chỉ chỉnh sửa tài liệu, kiểm tra cấu trúc tiêu đề, đường dẫn, nội dung và định dạng của tài liệu. Chạy `npm run check:links` trong `greencity-app/` khi thay đổi liên kết nội bộ trong tệp Markdown.
8. Kiểm tra lại các tệp đã sửa. Trong khung chat, ghi rõ kết quả đã xác minh, phần còn chưa kiểm tra và lý do nếu có. Nêu rõ môi trường và loại dữ liệu đã dùng khi những yếu tố đó ảnh hưởng đến kết luận.

