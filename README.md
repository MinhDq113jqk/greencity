GreenCity – Hệ thống quản lý vận hành khu đô thị
Giới thiệu sản phẩm
GreenCity là ứng dụng web hỗ trợ vận hành khu đô thị, gồm giao diện React/Vite và API FastAPI/PostgreSQL. Hệ thống tập trung vào các tác vụ hằng ngày của ban quản lý, nhân viên vận hành và cư dân, với quyền truy cập được giới hạn theo phiên đăng nhập và phạm vi được máy chủ xác định.

Các phân hệ hiện có trong mã nguồn:

Đăng nhập, đổi mật khẩu, phân quyền và quản lý phạm vi site/tòa nhà.
Yêu cầu dịch vụ, Work Order, bảo trì, vệ sinh và an ninh.
Bưu phẩm, cư dân, hóa đơn/công nợ, thanh toán và thông báo.
Nhập dữ liệu, dashboard điều hành, nhật ký kiểm toán và inbox/outbox.
Kết nối Gemini cho GreenAssistant là tùy chọn, mặc định tắt. Khóa nhà cung cấp chỉ được đặt phía backend.
Dự án được thiết kế và kiểm chứng cho môi trường local với dữ liệu demo hoặc synthetic. Điều đó không tương đương với xác nhận triển khai production hay pilot chính thức.

Hướng dẫn cài đặt
1. Lấy mã nguồn
Bỏ qua bước này nếu bạn đã có checkout:

git clone https://github.com/MinhDq113jqk/greencity.git project
Set-Location .\project
2. Yêu cầu
Windows PowerShell.
Python 3.12 (các lệnh dưới đây dùng py -3.12).
Node.js 22 LTS (Docker build của dự án dùng Node 22.23.3).
PostgreSQL 18 local; các runner kiểm chứng dùng initdb và pg_ctl trực tiếp.
OpenSSL; trên Windows có thể dùng bản đi kèm Git for Windows.
Một PostgreSQL database development trống, có cấu hình TLS phù hợp nếu chạy ứng dụng bằng database development riêng.
3. Tạo cấu hình backend
Từ thư mục gốc repository, tạo file cấu hình local nếu chưa có:

if (-not (Test-Path .\backend\.env)) {
  Copy-Item .\backend\.env.example .\backend\.env
}
Trước khi tiếp tục, tạo một database development và user riêng bằng công cụ PostgreSQL của bạn. Mở backend\.env và thay các giá trị mẫu tối thiểu. DATABASE_URL phải là URI PostgreSQL hợp lệ với sslmode=require, verify-ca hoặc verify-full; SECRET_KEY phải là giá trị riêng có ít nhất 32 byte. Nếu tên đăng nhập hoặc mật khẩu có ký tự đặc biệt, mã hóa chúng theo URL trước khi đặt vào URI. Không commit file này.

DATABASE_URL=postgresql+psycopg://<user>:<password>@<host>:5432/<database>?sslmode=require
SECRET_KEY=<mot-gia-tri-ngau-nhien-rieng-tu-32-byte-tro-len>
APP_ENV=development
CORS_ORIGINS=["http://localhost:3000"]
ASSISTANT_ENABLED=false
ASSISTANT_TRIAGE_ENABLED=false
Giữ kết nối Gemini của GreenAssistant ở trạng thái tắt nếu chưa có phê duyệt quota, ngân sách và retention. Khi bật, chỉ đặt GEMINI_API_KEY trong backend\.env; không đặt khóa hoặc biến VITE_* ở frontend.

Để thử Gợi ý xử lý với hồ sơ giả lập, chạy máy chủ llama.cpp trên cùng máy với backend, lắng nghe tại 127.0.0.1:9931 với tên mô hình qwen3-4b. Đặt ASSISTANT_TRIAGE_ENABLED=true trong backend\.env rồi khởi động lại backend. Đăng nhập bằng tài khoản chăm sóc khách hàng, mở yêu cầu Mới hoặc Đã phân loại và bấm Gợi ý xử lý trong mục Tiếp nhận và phân loại. Backend che số điện thoại và địa chỉ thư điện tử nhận diện được trước khi gửi tiêu đề và mô tả đến mô hình nội bộ. Khi mô hình không phản hồi, nhân viên vẫn có thể phân loại và lưu yêu cầu thủ công.

Để thử Gợi ý tài khoản phí, đặt AI_PAYMENT_MATCH_ENABLED=true trong backend\.env, rồi khởi động lại máy chủ ứng dụng. Mở Khoản thu chờ xác định tài khoản phí trong phân hệ tài chính. Với khoản thu giả lập, đưa mã tài khoản phí, mã căn hộ hoặc mã hóa đơn vào mã tham chiếu và bấm Gợi ý tài khoản phí. Chọn gợi ý để điền ô chọn, sau đó xác nhận bằng nút Gắn tài khoản phí. Chức năng gợi ý đối chiếu bằng quy tắc trên máy chủ và dùng cùng quy trình phân bổ hiện có sau khi nhân viên gắn khoản thu.

Đọc chỉ số công tơ từ ảnh và kiểm tra ảnh nghiệm thu (AI-09)

Để đọc chỉ số từ ảnh, đặt AI_METER_OCR_ENABLED=true trong backend/.env và chạy máy chủ mô hình nhận ảnh có điểm cuối tương thích OpenAI trên 127.0.0.1. Cổng, tên mô hình và thời gian chờ dùng các biến ASSISTANT_VISION_PORT, ASSISTANT_VISION_MODEL và ASSISTANT_VISION_TIMEOUT_SECONDS. Khởi động lại backend sau khi cấu hình. Trong Vận hành và nguồn lực → Chỉ số, chọn công tơ và ngày ghi, tải ảnh JPEG hoặc PNG tối đa 5 MB, rồi chọn Đọc ảnh công tơ. Đối chiếu gợi ý trước khi điền. Lưu hồ sơ và xác minh chỉ số theo nghiệp vụ hiện hành.

Để kiểm tra ảnh trên phiếu kỹ thuật, đặt AI_EVIDENCE_PHOTO_CHECK_ENABLED=true và khởi động lại backend. Mở Bằng chứng ảnh → Xem ảnh → Kiểm tra chất lượng ảnh. Cảnh báo ảnh tối, thiếu chi tiết hoặc lặp hỗ trợ người thực hiện và người nghiệm thu. Bước này xử lý ảnh cục bộ trên bộ xử lý trung tâm.

Để thử Đánh giá mức tiêu thụ, đặt AI_ANOMALY_ENABLED=true trong backend\.env và khởi động lại máy chủ ứng dụng. Vào Dịch vụ cư dân → Vận hành và nguồn lực → Chỉ số rồi lọc theo tòa nhà hoặc căn hộ. Dùng mã công tơ và vị trí lắp trên thẻ chỉ số để chọn đúng bản ghi, sau đó mở Đánh giá mức tiêu thụ. Danh sách có 25 chỉ số mỗi trang. Để thử cảnh báo bằng dữ liệu giả lập, chuẩn bị bảy chỉ số trước đó đã xác minh với sáu khoảng đo tương đương của cùng công tơ, sau đó nhập chỉ số của kỳ mới. Phép tính thống kê chạy trực tiếp trên máy chủ ứng dụng và chỉ đọc dữ liệu. Nhân viên kiểm tra chỉ số và chứng từ qua thao tác xác minh hiện có.

Ngưỡng tăng tuyệt đối mặc định để thử nghiệm là 1 mét khối nước hoặc 10 kilôoát giờ điện cho kỳ 30 ngày. Hệ thống điều chỉnh ngưỡng theo số ngày của kỳ đang xét. Có thể thay đổi bằng AI_ANOMALY_MIN_WATER_M3_PER_30_DAYS và AI_ANOMALY_MIN_ELECTRICITY_KWH_PER_30_DAYS trong cấu hình máy chủ ứng dụng. Với mức tiêu thụ điển hình bằng không, hệ thống xét ngưỡng tuyệt đối và hiển thị lý do cảnh báo. Khi mức điển hình lớn hơn không, mức tăng còn phải đạt ít nhất 25 phần trăm và vượt ngưỡng biến động của các kỳ trước.

Để dùng Cảnh báo tiền điện, nước, áp dụng bản nâng cấp cơ sở dữ liệu 0034_utility_alerts bằng lệnh .\.venv\Scripts\python.exe -m scripts.migrate upgrade head trong thư mục máy chủ ứng dụng. Vào Tài chính và công nợ → Cảnh báo tiền điện, nước, chọn tòa nhà rồi bật cảnh báo, đặt hai ngưỡng cho từng khoản và chọn vai trò nhận thông báo. Giám đốc và quản trị viên có quyền tại tòa có thể lưu thiết lập. Kế toán có quyền tại tòa có thể xem thiết lập và đối chiếu hóa đơn.

Khi chốt kỳ, hệ thống so sánh riêng tiền điện và tiền nước đã phát hành của từng căn hộ với trung vị của ít nhất ba kỳ tương đương đã chốt hoặc đã khóa. Phép so sánh dùng số ngày đo thực tế trên hóa đơn. Khi chốt lại kỳ hoặc hủy hóa đơn qua quy trình tài chính, hệ thống cập nhật cảnh báo hiện có và ẩn cảnh báo hết căn cứ. Người nhận có thể mở thông báo trong ứng dụng rồi đi đến các hóa đơn làm căn cứ. Thiết lập khởi đầu tắt. Ngưỡng thử nghiệm mặc định là tăng ít nhất 25 phần trăm và 100.000 đồng cho điện, hoặc 25 phần trăm và 50.000 đồng cho nước.

Để bật Hỏi nội quy, đặt ASSISTANT_KNOWLEDGE_ENABLED=true trong backend\.env và khởi động lại backend. Trong Cẩm nang & lịch, tạo nội dung loại Cẩm nang và chọn Dùng làm nguồn cho GreenAssistant. Giữ nguyên tiêu đề và nội dung từng điều của tài liệu nội quy đã được phê duyệt, mỗi đoạn trên một dòng riêng, với tiêu đề dạng Điều 5. …, Mục 2. … hoặc tiêu đề Markdown. Dùng đoạn tối đa 750 ký tự để trợ lý có thể trích nguyên văn. Đặt ngày hiệu lực, trình duyệt độc lập và công bố. Dùng Phiên bản & quyết định để tạo bản thay thế và cho bản sửa đi qua cùng quy trình. Quy định bổ sung có thể được công bố dưới dạng cẩm nang riêng. GreenAssistant tự cập nhật theo các cẩm nang có hiệu lực trong phạm vi người hỏi ở mỗi lần hỏi. Câu trả lời hiển thị trong phiên hiện tại và không được lưu vào lịch sử trao đổi. Chế độ này dùng máy chủ llama.cpp nội bộ như Gợi ý xử lý.

4. Cài và chạy backend
Set-Location .\backend
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock.txt
.\.venv\Scripts\python.exe -m scripts.migrate upgrade head
.\.venv\Scripts\python.exe -m uvicorn app.main:create_app --factory --reload --host 127.0.0.1 --port 8000
Kiểm tra API tại http://127.0.0.1:8000/api/v1/health và Swagger tại http://127.0.0.1:8000/docs.

5. Cài và chạy frontend
Mở PowerShell thứ hai từ thư mục gốc repository:

Set-Location .\greencity-app
npm ci
npm run dev
Mở http://localhost:3000. Khi backend chạy cùng máy, frontend mặc định proxy /api/v1 tới http://127.0.0.1:8000, nên không cần file frontend .env. Chỉ tạo greencity-app\.env từ .env.pilot.example khi cần đổi địa chỉ API.

Thanh toán qua VietQR.vn
Để hiển thị thông tin Timo by BVBank trên máy phát triển khi chưa có kênh trực tuyến, đặt TIMO_PAYMENT_DEMO_ENABLED=true trong cấu hình máy chủ phát triển. Cư dân mở Thanh toán và chọn Thanh toán qua Timo trên khoản còn phải trả. Mã QR chứa số tiền và mã tham chiếu. Bấm Đã xem thông tin để kết thúc. Công nợ giữ nguyên.

Cư dân mở Thanh toán, chọn Quét mã VietQR trên hóa đơn và quét bằng ứng dụng ngân hàng. Mã điền số tiền còn phải trả và nội dung chuyển tiền. Sau khi ngân hàng báo có qua VietQR, GreenCity đối chiếu giao dịch, ghi nhận khoản thu và cập nhật hóa đơn. Cư dân có quyền xem hóa đơn có thể tải chứng từ khi khoản thu đã được đối soát và hóa đơn đã tất toán. Cư dân cũng có thể cung cấp mã hóa đơn cho kế toán để thanh toán tại quầy.

Đăng ký dịch vụ thông báo giao dịch VietQR.vn và liên kết tài khoản ngân hàng nhận tiền của đơn vị quản lý. Cấu hình các biến VIETQR_* theo backend/.env.example trong kho lưu trữ bí mật của máy chủ. Tên chủ tài khoản nhập không dấu theo yêu cầu của VietQR. VIETQR_API_USERNAME và VIETQR_API_PASSWORD do VietQR cấp. GreenCity tạo riêng thông tin đăng nhập cho hai địa chỉ nhận thông báo, còn VIETQR_CALLBACK_SIGNING_KEY chỉ lưu tại GreenCity. VIETQR_SERVICE_ACCOUNT_ID cần trỏ đến một tài khoản có quyền kế toán tại các tòa nhà được phục vụ.

Đăng ký địa chỉ HTTPS của máy chủ GreenCity với VietQR, dùng đường dẫn /api/v1/portal/payments/vietqr làm đường dẫn gốc. Hai địa chỉ đầy đủ kết thúc bằng:

/api/v1/portal/payments/vietqr/api/token_generate
/api/v1/portal/payments/vietqr/bank/api/transaction-sync
Dùng VIETQR_ENVIRONMENT=sandbox với cơ sở dữ liệu kiểm thử. Sau khi xác nhận luồng trên môi trường kiểm thử, hệ thống vận hành dùng APP_ENV=production và VIETQR_ENVIRONMENT=production. Cài thư viện theo backend/requirements.lock.txt, áp dụng bản nâng cấp cơ sở dữ liệu rồi bật VIETQR_ENABLED=true.

Kế toán theo dõi giao dịch lệch số tiền hoặc kỳ kế toán ở mục Phí và đối soát thanh toán. Với các khoản VietQR báo có nhưng thiếu mã lệnh, sai tài khoản hoặc có thêm giao dịch khác vào cùng một mã đã được ghi nhận, kế toán đối chiếu trên cổng VietQR hoặc sao kê trước khi ghi nhận khoản thu. Khoản đến sau khi hóa đơn đã tất toán được ghi nhận vào số dư có của căn hộ. Cư dân có thể chọn thanh toán gộp nhiều hóa đơn hoặc thanh toán một phần qua VietQR/VNPay (sau khi áp dụng migration 0043_multi_invoice_payment_intents); hạn thanh toán mặc định của hóa đơn định kỳ cấu hình qua biến PAYMENT_DUE_DAYS (mặc định 15 ngày) trong backend/.env.example.

6. Tạo dữ liệu demo (tùy chọn)
Chỉ chạy bước này trên database development/test tách biệt. Script tạo mười credential ngẫu nhiên ở file riêng ngoài repository và không in mật khẩu ra terminal:

Set-Location .\backend
.\scripts\new_demo_credentials.ps1
$credentialFile = Join-Path $env:LOCALAPPDATA 'GreenCity\demo-credentials.json'
$env:DEMO_SEED_ENABLED = 'true'
$env:DEMO_SEED_CREDENTIALS_JSON = [IO.File]::ReadAllText($credentialFile)
try {
  & .\.venv\Scripts\python.exe -m scripts.seed
  if ($LASTEXITCODE -ne 0) { throw 'Demo seed failed.' }
} finally {
  Remove-Item Env:DEMO_SEED_ENABLED, Env:DEMO_SEED_CREDENTIALS_JSON -ErrorAction SilentlyContinue
}
Dữ liệu demo bị tắt mặc định; chỉ seed vào database development/test tách biệt, không dùng database chung hoặc dữ liệu vận hành thật.

Luồng khôi phục mật khẩu cần máy chủ thư hoạt động và địa chỉ thư điện tử đã được xác minh trên tài khoản. Hệ thống gửi mã dùng một lần đến địa chỉ đó.

Giới hạn GreenAssistant áp dụng tối đa 10 yêu cầu trong 60 giây trên mỗi tài khoản và dùng chung bộ đếm PostgreSQL giữa các tiến trình. Khi triển khai bằng Docker Compose, Caddy chuyển địa chỉ máy khách qua mạng nội bộ dành cho máy chủ ứng dụng. Nếu dải mạng mặc định bị trùng, đặt GREENCITY_PROXY_SUBNET và GREENCITY_PROXY_IP sao cho địa chỉ của Caddy nằm trong dải đã chọn.

Gọi thoại trong Hỗ trợ trực tiếp

Nâng cấp cơ sở dữ liệu tới phiên bản mới nhất, đặt `SUPPORT_CALLS_ENABLED=true` cho máy chủ ứng dụng và khởi động lại. Nút **Gọi thoại** xuất hiện trong cuộc trò chuyện đang có nhân viên phụ trách. Người được mời bấm **Nhận cuộc gọi** để trình duyệt xin quyền micro. Hai bên có thể tắt micro hoặc kết thúc cuộc gọi ngay trong khung nhắn tin. Khi nhân viên kết thúc ca hoặc cuộc trò chuyện được đóng, cuộc gọi chấm dứt và lịch sử tin nhắn vẫn xem được. Máy chủ lưu trạng thái và thời điểm của cuộc gọi. Âm thanh được truyền giữa hai trình duyệt qua WebRTC và hệ thống không ghi âm.

Mở cổng bằng HTTPS hoặc địa chỉ máy cục bộ khi thử. Nếu cần kết nối qua các mạng khác nhau, cấu hình danh sách địa chỉ STUN trong `SUPPORT_CALL_STUN_URLS` và danh sách địa chỉ TURN trong `SUPPORT_CALL_TURN_URLS`. Cả hai biến nhận mảng JSON. Đặt `SUPPORT_CALL_TURN_SECRET` trong cấu hình bí mật của máy chủ ứng dụng và cấu hình cùng giá trị cho chế độ `use-auth-secret` của máy chủ TURN. Ứng dụng cấp thông tin xác thực TURN có thời hạn cho người tham gia cuộc trò chuyện.

Với máy chủ coturn đi kèm dự án, đặt `SUPPORT_CALL_TURN_HOST` bằng tên miền công khai hoặc địa chỉ mạng của máy chủ chuyển tiếp. Chỉ nhập tên máy, không thêm giao thức hay cổng. Đặt cùng một khóa bí mật cho máy chủ ứng dụng và coturn qua `SUPPORT_CALL_TURN_SECRET`. Không ghi khóa vào kho mã nguồn. Khi danh sách địa chỉ để trống, ứng dụng tự tạo địa chỉ kết nối trực tiếp và chuyển tiếp qua cổng 3478. Nếu máy chủ nằm sau thiết bị chuyển đổi địa chỉ mạng, cấu hình thêm `TURN_EXTERNAL_IP` theo địa chỉ công khai thực tế. Máy chủ chuyển tiếp cần nhận lưu lượng qua cổng 3478 theo hai giao thức TCP và UDP, cùng dải cổng UDP từ 49152 đến 49252.

Bật nhóm dịch vụ `voice-turn` trong `deploy/compose.yml` khi triển khai coturn. Chạy `python -m scripts.runtime_check` từ thư mục `backend` trong môi trường của máy chủ ứng dụng. Giá trị `direct_only` nghĩa là chỉ kết nối trực tiếp. Giá trị `stun_only` nghĩa là đã có máy chủ hỗ trợ tìm địa chỉ kết nối nhưng chưa có máy chủ chuyển tiếp. Giá trị `relay_configured` xác nhận ứng dụng đã nhận cấu hình chuyển tiếp. Để xác nhận âm thanh, dùng điện thoại qua mạng di động và trình duyệt nhân viên qua mạng khác, nhận cuộc gọi rồi kiểm tra cả hai chiều.

Để thử riêng đường truyền qua TURN, đóng gói giao diện bằng `npm run build` trong thư mục `greencity-app`. Cung cấp cấu hình TURN của môi trường kiểm thử qua các biến môi trường của tiến trình. Trình kiểm thử sử dụng PostgreSQL tạm và không đọc tệp `.env` của máy chủ phát triển. Không ghi khóa bí mật vào lệnh hoặc nhật ký.

Chạy các lệnh PowerShell sau trong thư mục `backend` với Microsoft Edge đã cài đặt.

```powershell
$env:SUPPORT_CHAT_BROWSER_CHANNEL = 'msedge'
$env:SUPPORT_CHAT_REQUIRE_RELAY = '1'
try {
    .\.venv\Scripts\python.exe .\scripts\test_isolated.py --pg-bin "C:\Program Files\PostgreSQL\18\bin" --openssl "C:\Program Files\Git\usr\bin\openssl.exe" --pytest-only --pytest-target tests/test_support_chat.py::test_support_chat_in_two_real_browser_sessions
} finally {
    Remove-Item Env:SUPPORT_CHAT_REQUIRE_RELAY, Env:SUPPORT_CHAT_BROWSER_CHANNEL -ErrorAction SilentlyContinue
}
```

Phép thử buộc hai phiên trình duyệt của cư dân và nhân viên dùng đường truyền chuyển tiếp. Cả hai phiên phải nhận được gói âm thanh và xác nhận đường truyền đang hoạt động có loại `relay`. Khi dùng máy chủ TURN thử nghiệm chỉ lắng nghe tại `127.0.0.1`, đặt thêm `SUPPORT_CHAT_LOOPBACK_RELAY=1` riêng cho phiên kiểm thử. Phép thử này dùng micro giả lập. Vẫn cần xác minh âm thanh thực tế giữa điện thoại và máy tính trên hai mạng khác nhau.

### Kiểm thử cuộc gọi giữa Android và trình duyệt khi mất kết nối ngắn

Chạy lệnh từ thư mục gốc của dự án bằng PowerShell. Cần có Flutter, bộ công cụ Android, Node.js, Microsoft Edge, môi trường Python của máy chủ và bộ công cụ PostgreSQL như phần thiết lập phía trên. Khởi động một máy giả lập Android riêng có dữ liệu trống, để màn hình mở khóa và ứng dụng dùng tiếng Việt. Dùng `adb devices` để lấy mã máy giả lập và thay giá trị `emulator-5554` bên dưới. Cổng 8000 trên máy giả lập phải còn trống. Bài kiểm thử từ chối ghi đè kết nối chuyển tiếp đang có.

```powershell
$env:SUPPORT_CHAT_ANDROID_EMULATOR = 'emulator-5554'
$env:SUPPORT_CHAT_BROWSER_CHANNEL = 'msedge'
$env:SUPPORT_CHAT_ANDROID_SECONDS = '900'
try {
    npm.cmd ci --prefix greencity-app
    if ($LASTEXITCODE) { throw 'Không cài được thư viện web.' }
    npm.cmd run build --prefix greencity-app
    if ($LASTEXITCODE) { throw 'Không đóng gói được giao diện web.' }
    Push-Location greencity-mobile
    try {
        flutter pub get --enforce-lockfile
        if ($LASTEXITCODE) { throw 'Không khôi phục được thư viện Flutter.' }
        flutter build apk --debug --flavor dev --target lib/main_dev.dart --no-pub
        if ($LASTEXITCODE) { throw 'Không tạo được bản thử nghiệm Android.' }
        adb -s $env:SUPPORT_CHAT_ANDROID_EMULATOR install -g build/app/outputs/flutter-apk/app-dev-debug.apk
        if ($LASTEXITCODE) { throw 'Không cài được ứng dụng trên máy giả lập.' }
    } finally {
        Pop-Location
    }
    .\backend\.venv\Scripts\python.exe .\backend\scripts\test_isolated.py --pg-bin "C:\Program Files\PostgreSQL\18\bin" --openssl "C:\Program Files\Git\usr\bin\openssl.exe" --pytest-only --pytest-target tests/test_support_chat.py::test_android_call_survives_lost_heartbeat_with_real_staff_browser
    if ($LASTEXITCODE) { throw 'Kiểm thử cuộc gọi chưa đạt.' }
} finally {
    Remove-Item Env:SUPPORT_CHAT_ANDROID_EMULATOR, Env:SUPPORT_CHAT_BROWSER_CHANNEL, Env:SUPPORT_CHAT_ANDROID_SECONDS -ErrorAction SilentlyContinue
}
```

Trình kiểm thử tạo tài khoản cư dân và nhân viên trong cơ sở dữ liệu tạm, mở cuộc gọi từ Android, nhận trên trình duyệt và làm lần gửi tín hiệu duy trì đầu tiên gặp lỗi HTTP 503. Bài kiểm thử kiểm tra thời gian gửi lại, thao tác tắt và bật micro, sự gia tăng của gói âm thanh và báo cáo từ bên nhận, thời lượng do máy chủ ghi nhận và trạng thái khi kết thúc. Thời lượng mặc định là 46 giây, có thể đặt từ 46 đến 1200 giây. Giá trị 900 tương ứng với 15 phút. Kết quả dùng máy giả lập và âm thanh mô phỏng chưa xác nhận chất lượng nghe trên điện thoại thật hoặc trên hai mạng khác nhau.

Để kiểm tra trường hợp yêu cầu bị treo, đặt thêm `$env:SUPPORT_CHAT_ANDROID_STALL = '1'` trước khi chạy trên máy giả lập trống. Máy chủ thử nghiệm giữ phản hồi đầu tiên trong 12 giây. Ứng dụng phải hết thời gian chờ sau 6 giây và gửi lại sau 2 giây nữa. Trình kiểm thử đo khoảng cách giữa hai yêu cầu tại máy chủ. Sau lần chạy, dùng `Remove-Item Env:SUPPORT_CHAT_ANDROID_STALL -ErrorAction SilentlyContinue` để trở lại kịch bản trả lỗi ngay.

Kiểm thử từ môi trường sạch
Các lệnh dưới đây dùng bộ dữ liệu nhập tổng hợp được lưu tại backend/tests/fixtures/submission_data/synthetic/.

7. Backend/PostgreSQL regression trên database disposable
Từ backend/:

.\.venv\Scripts\python.exe .\scripts\test_isolated.py `
  --pg-bin "C:\Program Files\PostgreSQL\18\bin" `
  --openssl "C:\Program Files\Git\usr\bin\openssl.exe"
Runner tự tạo PostgreSQL cluster riêng, bật TLS, migrate database trắng đến Alembic head, chạy migration lần hai, synthetic submission rehearsal, seed lần hai, schema-drift check và toàn bộ PostgreSQL regression. Cluster do runner tạo được shutdown sau khi hoàn tất; không trỏ lệnh này vào database cần giữ dữ liệu.

8. Kiểm source, link, frontend regression, build và UX
Từ greencity-app/ sau npm ci:

npm run check:links
npm run check:source
npm test
npm run build
check:source chặn việc đưa lại prototype cũ, debug call, secret literal hoặc URL tuyệt đối hard-code vào source runtime. Đây là source hygiene gate; nó không thay thế secret scan toàn repository trong CI.

Các UX suite cần frontend đang chạy ở http://127.0.0.1:3000/ hoặc URL đặt trong UX_BASE_URL:

npm run test:ux
npm run test:assistant
npm run test:imports
npm run test:golden-flows
test:golden-flows gom các browser suite GF-01..08 cho staff, resident, Work Order, maintenance, cleaning, security, parcel, billing/payment, dashboard/audit và notification. Các suite dùng API fixture ở browser để kiểm UX, error/retry và contract; chúng không thay thế real-backend rehearsal bên dưới.

9. Import synthetic pack + browser Golden Flow trên backend thật
Đây là đường walkthrough đầy đủ để reset → migrate → seed/import → chạy backend/frontend → browser verify → restart → verify lại mà không cần chuẩn bị DB thủ công. Runner chỉ dùng PostgreSQL disposable do chính nó tạo.

Từ repository root, sau khi backend đã có .venv và frontend đã npm ci:

$env:PHASE3_REAL_BROWSER = '1'
try {
  & .\backend\.venv\Scripts\python.exe `
    .\backend\scripts\phase3_real_backend_browser.py `
    --pg-bin "C:\Program Files\PostgreSQL\18\bin" `
    --openssl "C:\Program Files\Git\usr\bin\openssl.exe" `
    --node (Get-Command node).Source `
    --evidence-dir ".\.local\submission-data\real-browser"
  if ($LASTEXITCODE -ne 0) { throw 'Real-backend browser rehearsal failed.' }
} finally {
  Remove-Item Env:PHASE3_REAL_BROWSER -ErrorAction SilentlyContinue
}
PASS cuối phải có REAL_BACKEND_BROWSER_REHEARSAL: PASS. Runner preflight và import synthetic pack, thực hiện GF-01/GF-02 trên browser/backend thật, restart backend rồi verify dữ liệu import/readback GF-03..08. Kết quả kiểm thử được lưu cục bộ trong .local/.

10. Cách reset an toàn
Không có lệnh truncate/reset database dùng chung. Để chạy lại từ trạng thái sạch, hãy bỏ cluster/database disposable của lần trước và chạy lại runner ở mục 7 hoặc 9; mỗi lần runner tạo một cluster mới. Với database development tự quản lý, tạo database trống mới rồi chạy scripts.migrate upgrade head thay vì xóa bảng bằng SQL tay.

11. Cung cấp hóa đơn điện tử cho cư dân
Áp dụng bản nâng cấp cơ sở dữ liệu bằng python -m scripts.migrate upgrade head trong thư mục backend.
Bộ phận kế toán chọn loại hóa đơn và thiết lập mẫu trong hệ thống phát hành. Đối chiếu bố cục với mẫu hóa đơn do đơn vị phát hành cung cấp. Sau khi phát hành, lấy tệp XML gốc và tệp PDF bản thể hiện của cùng một hóa đơn từ hệ thống đó.
Người vận hành kiểm tra trạng thái phát hành, người mua, căn hộ, nội dung hai tệp và mã số thuế người bán. Sau đó chạy lệnh sau tại thư mục backend, với môi trường đã cấu hình cho cơ sở dữ liệu đích.
python -m scripts.issued_invoice ID_KHOAN_PHI MA_KHOAN_PHI register `
  --recipient-person-id ID_NGUOI_NHAN --source TEN_HE_THONG_PHAT_HANH `
  --seller-tax-id MA_SO_THUE_NGUOI_BAN --xml DUONG_DAN_XML --pdf DUONG_DAN_PDF `
  --confirmed-issued-pair
GreenCity đối chiếu mã số thuế và tổng tiền bằng đồng Việt Nam trong XML, lưu nguyên hai tệp và cấp quyền tải cho người nhận đã gắn với khoản phí, cùng nhân viên tài chính có thẩm quyền. Định dạng XML được hỗ trợ có phần tử gốc HDon và dữ liệu hóa đơn trong DLHDon. Người vận hành xác minh chữ ký, điều kiện phát hành và sự tương ứng của hai tệp trên hệ thống phát hành.

Cư dân tải PDF hoặc XML tại Công nợ và hóa đơn, kể cả khi khoản phí còn phải trả. Trường hợp chỉ có dữ liệu thu phí đã tất toán, GreenCity cung cấp bảng đối chiếu thanh toán nội bộ. Để dừng cung cấp một cặp tệp trên cổng cư dân và giữ hồ sơ lưu trữ, chạy python -m scripts.issued_invoice ID_KHOAN_PHI MA_KHOAN_PHI withdraw. Nghiệp vụ điều chỉnh hoặc thay thế hóa đơn thực hiện trong hệ thống phát hành.
