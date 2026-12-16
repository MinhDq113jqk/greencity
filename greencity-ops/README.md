# GreenCity Ops cho Android

Bản phát triển `0.1.2` dành cho Kỹ thuật viên và Bảo vệ. Ứng dụng dùng máy chủ GreenCity và [gói Flutter dùng chung](../packages/greencity_core/pubspec.yaml). Tài khoản cư dân tiếp tục sử dụng ứng dụng cư dân. Đơn vị kinh doanh sử dụng cổng riêng.

Ứng dụng sử dụng giao diện sáng hoặc tối theo cài đặt của điện thoại. Lịch làm việc hiển thị các mục thuộc ngày đang chọn theo giờ Việt Nam. Khi chỉnh sửa một lịch cá nhân kéo dài qua nửa đêm, ứng dụng giữ cả ngày bắt đầu và ngày kết thúc của mục gốc.

## Khởi chạy bản phát triển

Dùng Flutter với Dart thỏa mãn [cấu hình gói](pubspec.yaml), bộ công cụ Android 36, Java 17 và điện thoại hoặc máy giả lập từ Android 10. Chuẩn bị máy chủ theo [hướng dẫn của dự án](../README.md). Máy chủ dành cho thử nghiệm cần có [phiên bản lược đồ 0053](../backend/alembic/versions/0053_field_ops_contracts.py) và trả về mã 200 tại `/api/v1/readiness`. Kiểm tra đúng cơ sở dữ liệu trước khi nâng cấp. Không chạy kiểm thử cô lập trên cơ sở dữ liệu đang sử dụng.

Các lệnh PowerShell dưới đây bắt đầu tại thư mục `greencity-ops`. Với một thiết bị đã kết nối và cho phép gỡ lỗi, chuyển tiếp cổng để ứng dụng gọi máy chủ của máy tính tại `http://127.0.0.1:8000/api/v1`. Kiểm tra cổng trên thiết bị còn trống trước khi tạo kết nối.

```powershell
flutter pub get --enforce-lockfile
adb devices
adb reverse --list
adb reverse --no-rebind tcp:8000 tcp:8000
flutter run --flavor dev --target lib/main_dev.dart --no-pub
```

Nếu dùng máy giả lập Android mặc định và chưa tạo kết nối chuyển tiếp, có thể dùng lệnh sau để truy cập máy chủ trên máy tính.

```powershell
flutter run --flavor dev --target lib/main_dev.dart --no-pub --dart-define=API_BASE_URL=http://10.0.2.2:8000/api/v1
```

Đăng nhập bằng tài khoản thử nghiệm có quyền `technician` hoặc `security` tại khu đô thị đang hoạt động. Phân công phiếu hoặc ca trực trên máy chủ để kiểm tra dữ liệu tương ứng. Ứng dụng không tự cấp vai trò. Khi kết thúc, chỉ gỡ kết nối chuyển tiếp do phiên thử nghiệm này tạo bằng `adb reverse --remove tcp:8000`.

## Kiểm tra và đóng gói

```powershell
flutter analyze --no-pub --fatal-infos --fatal-warnings
flutter test --no-pub
flutter build apk --debug --flavor dev --target lib/main_dev.dart --no-pub
```

Bản cài phát triển nằm tại `build/app/outputs/flutter-apk/app-dev-debug.apk`, có mã `vn.greencity.ops.dev` và dùng chữ ký gỡ lỗi. Có thể cài trên thiết bị đã kết nối bằng `adb install -r build/app/outputs/flutter-apk/app-dev-debug.apk`. Biến thể `staging` dùng `lib/main_staging.dart` và biến thể `prod` dùng `lib/main_prod.dart`. Cả hai yêu cầu địa chỉ HTTPS. Xác nhận máy chủ đích và cấu hình ký phát hành riêng trước khi phân phối.

Khi sửa gói dùng chung, chạy khôi phục thư viện, phân tích tĩnh và kiểm thử trong cả `packages/greencity_core`, `greencity-mobile` và `greencity-ops`.

## Cấu hình chữ ký phát hành

Các biến thể phát hành đọc bốn biến môi trường từ hệ thống quản lý bí mật của nơi đóng gói. `OPS_KEYSTORE_PATH` là đường dẫn tuyệt đối đến kho khóa của ứng dụng nhân sự. `OPS_KEYSTORE_PASSWORD` là mật khẩu kho khóa. `OPS_KEY_ALIAS` là tên khóa và `OPS_KEY_PASSWORD` là mật khẩu khóa. Không đưa kho khóa hoặc giá trị bí mật vào kho mã nguồn. [Cấu hình Android](android/app/build.gradle.kts) dừng quá trình đóng gói phát hành khi thiếu cấu hình. Bản phát triển tiếp tục dùng chữ ký gỡ lỗi riêng.

## Kiểm thử với máy chủ thật trên dữ liệu giả lập

Sau khi khôi phục thư viện Flutter, dùng môi trường Python của máy chủ và PostgreSQL cô lập theo hướng dẫn của dự án. Chạy từ `greencity-ops` trên Windows. Điều chỉnh vị trí PostgreSQL và OpenSSL theo máy đang sử dụng.

```powershell
Push-Location ..\backend
$previous = $env:GREENCITY_OPS_FLUTTER_TEST
try {
    $env:GREENCITY_OPS_FLUTTER_TEST = '1'
    .\.venv\Scripts\python.exe .\scripts\test_isolated.py --pg-bin "C:\Program Files\PostgreSQL\18\bin" --openssl "C:\Program Files\Git\usr\bin\openssl.exe" --pytest-only --pytest-target tests/test_greencity_ops_client.py
    if ($LASTEXITCODE) { throw 'Kiểm thử liên thông không đạt.' }
} finally {
    $env:GREENCITY_OPS_FLUTTER_TEST = $previous
    Pop-Location
}
```

[Bài kiểm thử phía máy chủ](../backend/tests/test_greencity_ops_client.py) khởi động FastAPI trên cổng tạm của máy tính và gọi [mã kiểm thử Flutter](test/backend_contract.dart). Kịch bản dùng tài khoản, phiếu, ca trực và ảnh giả lập. Kết quả kiểm tra việc chuyển trạng thái và lưu bằng chứng trên máy chủ. Kịch bản cố ý bỏ phản hồi sau khi máy chủ nhận ảnh trước xử lý. Ứng dụng gửi lại cùng tệp với khóa cũ và kiểm tra số ảnh trên máy chủ vẫn bằng một trước khi gửi ảnh sau xử lý. Cần thử riêng máy ảnh, kho khóa Android, chuyển ứng dụng, khóa màn hình và kết nối gián đoạn trên thiết bị.

## Phiếu kỹ thuật và biên bản

- Trên phiếu kỹ thuật, đối chiếu tòa nhà, căn hộ, mức ưu tiên và lịch hẹn do máy chủ cung cấp. Phân biệt lịch đề xuất và lịch đã xác nhận. Ảnh được nhóm theo giai đoạn xử lý và hiển thị thời điểm máy chủ ghi nhận.
- Với biên bản do Bảo vệ lập, nhân sự có quyền xác minh trên Web chọn cư dân trong căn hộ liên quan và ghi kết quả xác minh. Người có quyền quản lý ảnh có thể công bố, ngừng công bố hoặc thu hồi từng ảnh. Việc công bố không thay thế bước duyệt độc lập. Sau khi biên bản được duyệt, cư dân liên quan mở mục hồ sơ trên Web hoặc ứng dụng cư dân để xem ảnh đang được công bố.

## Ca trực và yêu cầu cư dân

1. Trong “Ca trực”, chọn “Yêu cầu cư dân chuyển đến” để xem các yêu cầu chuyển sang An ninh. Mở chi tiết, kiểm tra phân công, chọn “Tiếp nhận xử lý” rồi gửi kết quả cho bộ phận Chăm sóc khách hàng kiểm tra.
2. Tại điểm tuần tra, xác nhận có mặt trước khi ghi chú và hoàn tất. Nếu bỏ lỡ một khung chưa điểm danh, ghi rõ lý do và xác nhận. Khi có sự cố chuyển cấp, Bảo vệ tiếp nhận phần việc của mình, phân loại, xử lý và ghi kết quả. Người quản lý kiểm tra điều kiện đóng sự cố trên máy chủ.
3. Khi bàn giao, chọn người nhận trong danh sách được phép. Nếu máy chủ bật chức năng gợi ý, chọn “Tạo gợi ý bàn giao”, kiểm tra các bản ghi nguồn rồi chọn “Dùng gợi ý” khi ô nội dung đang trống. Có thể sửa nội dung hoặc nhập tay ngay cả khi tính năng gợi ý tạm ngừng. Kiểm tra lại người nhận và nội dung trong hộp xác nhận trước khi gửi.
4. Khi thông báo có mã ca trực, sự cố, biên bản hoặc yêu cầu phù hợp, ứng dụng tải lại dữ liệu từ máy chủ trước khi hiển thị. Thông báo thiếu thông tin điều hướng vẫn mở được nội dung văn bản.

## Ghi nhận xe vãng lai

Máy chủ cần chạy mã hỗ trợ giá trị `SERVER_NOW` cho `entered_at` và `exited_at`. Kiểm tra cả [hợp đồng đầu vào](../backend/app/schemas/portal_control.py) và [nghiệp vụ bãi xe](../backend/app/api/portal_control.py) khi nâng cấp. Phiên bản lược đồ cơ sở dữ liệu không đủ để xác nhận máy chủ đã hỗ trợ hai trường này. Máy chủ ghi thời điểm khi xử lý lần đầu và trả lại kết quả cũ khi nhận lại cùng yêu cầu có cùng khóa chống ghi trùng.

Khi chỉ biết một phần biển số hoặc mã thẻ, chọn “Tìm theo ít nhất 4 ký tự cuối”. Ứng dụng hiển thị tối đa 30 kết quả trong phạm vi được phép. Với xe vãng lai, chọn đúng biển số để tra cứu lại đầy đủ trước khi thực hiện thao tác. Khi ghi lượt mới, luôn nhập đầy đủ biển số.

1. Với vai trò Bảo vệ, mở “Tra cứu”, chọn “Xe vãng lai”, nhập biển số rồi chọn “Tra cứu”. Kiểm tra bãi và thời điểm của các lượt tìm được.
2. Khi xe chưa có lượt vào đang mở, chọn “Ghi xe vào bãi”. Chọn bãi đang hoạt động, loại xe và nhập mức thu mỗi giờ theo quy định tại bãi. Kiểm tra lại biển số và mức thu trước khi xác nhận. Mức thu bằng 0 có nghĩa là miễn phí.
3. Khi xe ra, chọn đúng lượt và xác nhận “Ghi xe ra”. Máy chủ tính phí và trả về số tiền. Với lượt có phí, nhập mã chứng từ thu đã có và xác nhận số tiền trước khi ghi nhận. Thao tác này ghi nhận chứng từ, không thực hiện chuyển tiền.
4. Kiểm tra chứng từ và chọn “Đối chiếu lượt gửi” khi đã đủ căn cứ. Nếu kết nối bị gián đoạn, kiểm tra kết quả tra cứu mới nhất trước khi thao tác tiếp. Máy chủ kiểm tra phiên bản của lượt gửi và chặn ghi trùng một biển số đang ở trong cùng bãi.

## Khi chưa gửi được dữ liệu

- Mở “Đồng bộ và bản nháp” bằng biểu tượng đám mây có mũi tên trên thanh tiêu đề hoặc qua “Tài khoản”. Con số trên biểu tượng gồm ảnh chờ gửi, nhật ký tuần tra chờ gửi và bản nháp của vai trò đang chọn. Muốn đọc lại dữ liệu sau khi khởi động ứng dụng, cần kết nối để xác thực đúng phiên.
- Ứng dụng lưu nội dung điểm danh và ghi chú tuần tra vào kho mã hóa trước khi gửi. Nếu mất phản hồi, mở lại đúng tài khoản, khu đô thị và vai trò rồi chọn “Gửi lại nhật ký”. Thao tác này giữ nguyên thời điểm, khung tuần tra, nội dung và khóa chống ghi trùng. Bỏ bản lưu trên thiết bị không xóa nhật ký đã ghi nhận trên máy chủ.
- Ứng dụng tự lưu nội dung sự cố và biên bản sau khi ngừng nhập khoảng 0,8 giây, khi rời biểu mẫu và khi ứng dụng chuyển sang trạng thái tạm dừng. Có thể chọn “Lưu nháp trên thiết bị” để lưu ngay. Chỉ rời màn hình khi thấy thông báo đã lưu. Nếu thiết bị không lưu được, quay lại để kiểm tra dung lượng và giữ phần đang soạn.
- Có một bản nháp biên bản và một bản nháp sự cố cho mỗi khung tuần tra trong phạm vi hiện tại. Chọn “Tiếp tục soạn” để mở lại. Khi kết nối trở lại, tìm lại căn hộ và nội quy nếu cần. Chỉ gửi khi người lập xác nhận. Bản nháp cục bộ chưa được chuyển đến người phụ trách. Khi có sự cố khẩn cấp, liên hệ trực ban theo quy trình vận hành.
- Sau khi chọn “Gửi ảnh”, nếu kết nối gián đoạn, ứng dụng lưu ảnh đã mã hóa và thử lại tối đa ba lần, lần lượt sau 10, 30 và 120 giây hoặc lâu hơn nếu máy chủ yêu cầu. Ứng dụng chỉ bắt đầu lần thử mới khi đang mở. Sau khi đăng nhập lại đúng môi trường, máy chủ, tài khoản, đơn vị quản lý, khu đô thị và vai trò, ứng dụng tiếp tục kiểm tra các ảnh còn chờ. Có thể chủ động chọn “Gửi các ảnh đang chờ”.
- Với mục “Cần kiểm tra”, đối chiếu quyền, phân công và trạng thái hồ sơ rồi chọn “Kiểm tra và gửi lại”. Ứng dụng giữ nguyên khóa chống ghi trùng khi thử lại cùng ảnh. Hãy kiểm tra hồ sơ trên máy chủ trước khi xóa ảnh hoặc bản nháp. Xóa trên thiết bị không thu hồi dữ liệu máy chủ đã nhận.
- Khi mất phản hồi, tải lại hồ sơ để kiểm tra kết quả. Không tạo báo cáo khác cho cùng sự việc khi chưa xác minh. Bản phát triển chưa tự đồng bộ mọi thao tác khi chạy nền. Không xóa dữ liệu ứng dụng hoặc gỡ cài đặt trước khi xử lý các mục chưa gửi.
