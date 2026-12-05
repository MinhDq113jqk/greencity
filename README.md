# GreenCity – Hệ thống quản lý vận hành khu đô thị

## Giới thiệu sản phẩm

GreenCity là ứng dụng web hỗ trợ vận hành khu đô thị, gồm giao diện React/Vite
và API FastAPI/PostgreSQL. Hệ thống tập trung vào các tác vụ hằng ngày của ban
quản lý, nhân viên vận hành và cư dân, với quyền truy cập được giới hạn theo
phiên đăng nhập và phạm vi được máy chủ xác định.

Các phân hệ hiện có trong mã nguồn:

- Đăng nhập, đổi mật khẩu, phân quyền và quản lý phạm vi site/tòa nhà.
- Yêu cầu dịch vụ, Work Order, bảo trì, vệ sinh và an ninh.
- Bưu phẩm, cư dân, hóa đơn/công nợ, thanh toán và thông báo.
- Nhập dữ liệu, dashboard điều hành, nhật ký kiểm toán và inbox/outbox.
- Kết nối Gemini cho GreenAssistant là tùy chọn, mặc định tắt. Khóa nhà cung
  cấp chỉ được đặt phía backend.

Dự án được thiết kế và kiểm chứng cho môi trường local với dữ liệu demo hoặc
synthetic. Điều đó không tương đương với xác nhận triển khai production hay
pilot chính thức.

## Hướng dẫn cài đặt

### 1. Lấy mã nguồn

Bỏ qua bước này nếu bạn đã có checkout:

~~~powershell
git clone https://github.com/MinhDq113jqk/btl_pttkpm.git project
Set-Location .\project
~~~

### 2. Yêu cầu

- Windows PowerShell.
- Python 3.12 (các lệnh dưới đây dùng `py -3.12`).
- Node.js 22 LTS (Docker build của dự án dùng Node 22.23.3).
- PostgreSQL 18 local; các runner kiểm chứng dùng `initdb` và `pg_ctl` trực tiếp.
- OpenSSL; trên Windows có thể dùng bản đi kèm Git for Windows.
- Một PostgreSQL database development trống, có cấu hình TLS phù hợp nếu chạy
  ứng dụng bằng database development riêng.

### 3. Tạo cấu hình backend

Từ thư mục gốc repository, tạo file cấu hình local nếu chưa có:

~~~powershell
if (-not (Test-Path .\backend\.env)) {
  Copy-Item .\backend\.env.example .\backend\.env
}
~~~

Trước khi tiếp tục, tạo một database development và user riêng bằng công cụ
PostgreSQL của bạn. Mở `backend\.env` và thay các giá trị mẫu tối thiểu.
`DATABASE_URL` phải là URI PostgreSQL hợp lệ với `sslmode=require`,
`verify-ca` hoặc `verify-full`; `SECRET_KEY` phải là giá trị riêng có ít nhất
32 byte. Nếu tên đăng nhập hoặc mật khẩu có ký tự đặc biệt, mã hóa chúng theo
URL trước khi đặt vào URI. Không commit file này.

~~~text
DATABASE_URL=postgresql+psycopg://<user>:<password>@<host>:5432/<database>?sslmode=require
SECRET_KEY=<mot-gia-tri-ngau-nhien-rieng-tu-32-byte-tro-len>
APP_ENV=development
CORS_ORIGINS=["http://localhost:3000"]
ASSISTANT_ENABLED=false
ASSISTANT_TRIAGE_ENABLED=false
~~~

Giữ kết nối Gemini của GreenAssistant ở trạng thái tắt nếu chưa có phê duyệt quota, ngân sách và
retention. Khi bật, chỉ đặt `GEMINI_API_KEY` trong `backend\.env`; không đặt
khóa hoặc biến `VITE_*` ở frontend.

Để thử **Gợi ý xử lý** với hồ sơ giả lập, chạy máy chủ llama.cpp trên cùng máy
với backend, lắng nghe tại `127.0.0.1:9931` với tên mô hình `qwen3-4b`.
Đặt `ASSISTANT_TRIAGE_ENABLED=true` trong `backend\.env` rồi khởi động lại
backend. Đăng nhập bằng tài khoản chăm sóc
khách hàng, mở yêu cầu **Mới** hoặc **Đã phân loại** và bấm **Gợi ý xử lý** trong
mục **Tiếp nhận và phân loại**. Backend che số điện thoại và địa chỉ thư điện tử
nhận diện được trước khi gửi tiêu đề và mô tả đến mô hình nội bộ. Khi mô hình
không phản hồi, nhân viên vẫn có thể phân loại và lưu yêu cầu thủ công.

Để thử **Phân loại từ ảnh**, cài lại phụ thuộc từ `backend\requirements.lock.txt`
và đặt thêm `AI_MULTIMODAL_TRIAGE_ENABLED=true` cùng với
`ASSISTANT_TRIAGE_ENABLED=true`. Khởi động máy chủ nhận ảnh trên cùng máy với
backend. Ví dụ chạy bằng tệp mô hình và tệp chiếu ảnh tương thích đã lưu trên máy.

~~~powershell
.\llama-server.exe -m '<tep-mo-hinh.gguf>' --mmproj '<tep-chieu-anh.gguf>' --host 127.0.0.1 --port 9932 --alias greencity-vision -c 8192
~~~

Trên Windows, nếu đã có hai tệp Qwen nhận ảnh trong
`.local\ai05-vision-model`, chạy từ thư mục gốc dự án.

~~~powershell
.\backend\scripts\start_ai05_vision.ps1
~~~

Tập lệnh dùng `llama-server.exe` có trong đường dẫn thực thi hoặc tiến trình
llama.cpp đang chạy. Nếu cần, truyền `-LlamaServerPath` để chỉ rõ tệp thực thi.
Tập lệnh làm nóng mô hình bằng một tem giả lập rồi báo **Máy chủ nhận ảnh đã
sẵn sàng**. Chờ thông báo này trước khi đọc tem. Giữ cửa sổ PowerShell mở
trong khi dùng mô hình và nhấn `Ctrl+C` để dừng.

Nếu tự khởi động `llama-server.exe`, chạy thêm lệnh sau từ thư mục `backend`
sau khi máy chủ nhận ảnh báo đã nạp mô hình. Truyền `--port` và `--model` nếu
dùng cổng hoặc tên mô hình khác cấu hình mặc định.

~~~powershell
.\.venv\Scripts\python.exe -m scripts.warm_vision
~~~

Dùng `ASSISTANT_VISION_PORT` và `ASSISTANT_VISION_MODEL` nếu cổng hoặc tên
mô hình cục bộ khác ví dụ. `ASSISTANT_VISION_TIMEOUT_SECONDS` mặc định là
35 giây trước khi chuyển sang mô hình văn bản. Khởi động lại backend rồi mở hồ sơ giả lập có ảnh
đính kèm. Khi nhân viên bấm **Gợi ý xử lý**, máy chủ ứng dụng kiểm tra và thu
nhỏ tối đa hai ảnh, bỏ thông tin kèm theo khi mã hóa lại rồi gửi ảnh đến
Qwen2-VL cục bộ để ghi nhận dấu hiệu nhìn thấy. Khởi động thêm Qwen3 cục bộ
trên cổng `9931` để đề xuất loại sự cố, mức ưu tiên và các bước kiểm tra.
Mức ưu tiên dựa trên đoạn mô tả của cư dân, được máy chủ trích lại theo số
đoạn. Với mô tả xác nhận vật liệu hoặc kết cấu đang rơi hay sập, máy chủ có
thể nâng gợi ý lên mức khẩn cấp và hiển thị đoạn làm căn cứ.

Hồ sơ thiếu ảnh hợp lệ hoặc máy chủ nhận ảnh gián đoạn sẽ được phân loại
bằng mô tả. Khi chỉ Qwen2-VL hoạt động, giao diện vẫn có thể hiển thị quan
sát từ ảnh để nhân viên tự phân loại. Loại sự cố chỉ đổi khi nhân viên
chọn và bấm **Lưu phân loại**. Các bước kiểm tra chỉ điền vào bản nháp phiếu
giao việc. Vật tư hiển thị để nhân viên đối chiếu trong danh mục tòa nhà.

Để chạy lại bộ đánh giá AI-05 sau khi hai mô hình cục bộ sẵn sàng, chạy từ
thư mục `backend`. Tập lệnh tự tạo ảnh minh họa và dùng phản ánh giả lập.

~~~powershell
.\.venv\Scripts\python.exe -m scripts.evaluate_multimodal_triage --split validation
.\.venv\Scripts\python.exe -m scripts.evaluate_multimodal_triage --split structural
~~~

Để kiểm tra chuyển sang phân loại bằng văn bản, dừng máy chủ nhận ảnh
trong phiên thử nghiệm, giữ Qwen3 đang chạy và thực hiện lệnh sau.

~~~powershell
.\.venv\Scripts\python.exe -m scripts.evaluate_multimodal_triage --split fallback
~~~

Để thử **Đọc tem bưu phẩm từ ảnh**, dùng cùng máy chủ nhận ảnh và đặt
`AI_PARCEL_OCR_ENABLED=true` trong `backend\.env`, rồi khởi động lại backend.
Trong biểu mẫu **Tiếp nhận bưu phẩm mới**, nhân viên chăm sóc khách hàng hoặc
nhân viên an ninh chọn tòa nhà được cấp quyền, chọn ảnh tem JPEG hoặc PNG tối đa
5 MB và bấm **Đọc tem**. Kiểm tra các trường nhận dạng và chọn căn hộ nếu hệ
thống có gợi ý. Các giá trị nhập tay được giữ lại khi điền thông tin tem vào ô
trống. Khi đổi ảnh hoặc tòa nhà, biểu mẫu xóa dữ liệu lấy từ lần đọc trước.
Nếu số điện thoại trên tem mâu thuẫn với hồ sơ, hệ thống chỉ gợi ý căn hộ khi
số căn hộ khớp duy nhất. Nhân viên nhập mã bàn giao và bấm **Lưu bưu phẩm** để
tạo phiếu. Ảnh dùng để nhận dạng được xử lý trong bộ nhớ
của backend và máy chủ nhận ảnh cục bộ.

Để thử **Gợi ý tài khoản phí**, đặt `AI_PAYMENT_MATCH_ENABLED=true` trong
`backend\.env`, rồi khởi động lại máy chủ ứng dụng. Mở **Khoản thu chờ xác định
tài khoản phí** trong phân hệ tài chính. Với khoản thu giả lập, đưa mã tài khoản
phí, mã căn hộ hoặc mã hóa đơn vào mã tham chiếu và bấm **Gợi ý tài khoản phí**.
Chọn gợi ý để điền ô chọn, sau đó xác nhận bằng nút **Gắn tài khoản phí**. Chức
năng gợi ý đối chiếu bằng quy tắc trên máy chủ và dùng cùng quy trình phân bổ
hiện có sau khi nhân viên gắn khoản thu.

**Đối chiếu thời hạn hợp đồng thuê (AI-08)**

Đặt `AI_DOSSIER_OCR_ENABLED=true` trong `backend/.env`, khởi động máy chủ
nhận ảnh cục bộ theo hướng dẫn phía trên rồi khởi động lại máy chủ ứng dụng.
Đăng nhập bằng tài khoản chăm sóc khách hàng, giám đốc hoặc quản trị viên
có quyền tại tòa nhà. Vào **Dịch vụ cư dân → Hồ sơ → Chi tiết hồ sơ** của
một hồ sơ đăng ký thuê đang tiếp nhận hoặc cần bổ sung.

Đính kèm ảnh JPEG hoặc PNG của trang ghi thời hạn thuê, tối đa 10 MB.
Trong **Đối chiếu thời hạn hợp đồng thuê**, chọn ảnh và bấm **Kiểm tra ảnh
hợp đồng**. Bảng hiển thị ngày đã khai, ngày đọc từ ảnh và kết quả đối
chiếu theo từng ngày. Tệp PDF mở theo luồng kiểm tra thủ công. Nếu ảnh
không rõ hoặc mô hình gián đoạn, mở tệp gốc để kiểm tra và tiếp tục dùng
quy trình phê duyệt hiện có.

Ứng dụng gửi ảnh đã kiểm tra tính toàn vẹn đến máy chủ nhận ảnh trên cùng
máy. Máy chủ ứng dụng lọc các dòng thời hạn trước khi so sánh hai ngày
đã khai. Kết quả hiển thị trên hồ sơ đang xem trong phiên làm việc.

**Đọc chỉ số công tơ từ ảnh (AI-09)**

Tính năng mặc định tắt. Đặt `AI_METER_OCR_ENABLED=true` trong `backend\.env`,
khởi động máy chủ nhận ảnh cục bộ theo hướng dẫn phía trên, rồi khởi động lại
máy chủ ứng dụng. Dùng cùng cổng và tên mô hình nhận ảnh đã cấu hình cho luồng
đọc tem bưu phẩm. AI-09 dùng dữ liệu công tơ hiện có.

Đăng nhập bằng tài khoản có quyền nhập chỉ số, vào **Dịch vụ cư dân →
Vận hành và nguồn lực → Chỉ số**, chọn tòa nhà, công tơ và ngày ghi chỉ số.
Khi chọn căn hộ, danh sách chỉ hiện công tơ đang hoạt động của căn hộ đó.
Có thể tìm theo mã công tơ hoặc số sê-ri và chuyển trang trong danh sách.
Trong mục **Đọc chỉ số công tơ từ ảnh**, chọn ảnh JPEG hoặc PNG tối đa 5 MB,
rồi bấm **Đọc ảnh công tơ**. Đối chiếu ảnh, mã công tơ, số sê-ri, giá trị gợi
ý và chỉ số gần nhất. Khi đọc được đơn vị đo hoặc số sê-ri trên ảnh, máy chủ
yêu cầu kiểm tra lại nếu thông tin đó khác hồ sơ công tơ. Nếu công tơ chưa có
lần ghi, hệ thống hiển thị chỉ số ban đầu làm mốc đối chiếu. Kết quả đủ điều
kiện có nút **Điền chỉ số vào
biểu mẫu**. Sau đó, kiểm tra số đã điền, nhập căn cứ và bấm **Lưu hồ sơ**.
Chỉ số đã lưu tiếp tục qua bước xác minh độc lập.

Khi đổi công tơ, biểu mẫu xóa chỉ số và căn cứ cũ, kể cả chỉ số gợi ý đã
được chỉnh tay. Khi đổi ảnh hoặc đổi ngày ghi, biểu mẫu xóa chỉ số lấy từ
ảnh trước đó cùng căn cứ đã nhập cho chỉ số ấy. Nếu đọc lại cùng một ảnh,
chỉ số và căn cứ đang nhập được giữ cho đến khi nhân viên chọn gợi ý mới.

Nếu thông tin gắn công tơ thay đổi trong lúc nhập, bấm **Tải lại danh sách
và chọn lại công tơ** rồi nhập lại chỉ số và căn cứ. Khi ảnh công tơ nước
cho ra một dãy số mà thiếu căn cứ về phần thập phân, đối chiếu mặt số và
chụp lại hoặc nhập tay.

Nếu ảnh khó đọc, giá trị thấp hơn mốc đối chiếu hoặc ngày ghi có vấn đề,
hãy kiểm tra ảnh và công tơ đã chọn. Biểu mẫu vẫn có thể nhập tay khi mô
hình tạm thời gián đoạn. Ảnh được xử lý trong bộ nhớ của các máy chủ cục bộ.
Căn cứ lưu cùng hồ sơ vẫn do nhân viên cung cấp.

**Kiểm tra ảnh nghiệm thu phiếu kỹ thuật (AI-09)**

Đặt `AI_EVIDENCE_PHOTO_CHECK_ENABLED=true` trong `backend\.env` và khởi
động lại máy chủ ứng dụng. Mở phiếu kỹ thuật ở trạng thái đang xử lý
hoặc chờ nghiệm thu bằng tài khoản có quyền tương ứng. Trong **Bằng
chứng ảnh**, chọn **Xem ảnh → Kiểm tra chất lượng ảnh**. Máy chủ phân
tích ảnh đã lưu trên cùng máy và ghi nhận kết quả kiểm tra trên màn
hình. Nhân viên dùng cảnh báo để đối chiếu ảnh, rồi tự thực hiện thao
tác gửi hoặc nghiệm thu theo quyền. Tính năng dùng bộ xử lý trung tâm
và hoạt động khi máy chủ mô hình nhận ảnh đang tắt.
Nếu ảnh xem trước gặp lỗi, có thể chạy kiểm tra trên máy chủ sau khi chọn
ảnh. Khi cần xem trực tiếp, đóng rồi mở lại ảnh để tải lại bản xem trước.

**Ảnh bằng chứng công việc Vệ sinh theo ca (AI-09)**

Trong thư mục `backend`, nâng cấp cơ sở dữ liệu đến phiên bản mới nhất
bằng lệnh `.\.venv\Scripts\python.exe -m scripts.migrate upgrade head`.
Phần lưu ảnh Vệ sinh cần bản nâng cấp `0039`.

Nhân viên được giao mở công việc đang thực hiện trong **Vệ sinh môi
trường → Ảnh bằng chứng** để tải ảnh JPEG hoặc PNG, tối đa 10 MB mỗi
ảnh. Người quản lý có quyền tại tòa mở cùng mục khi nghiệm thu. Ảnh là
tùy chọn và được lưu theo từng công việc. Khi bật
`AI_EVIDENCE_PHOTO_CHECK_ENABLED=true`, người được giao và người quản lý
ở bước tương ứng có thể chọn **Kiểm tra chất lượng ảnh** để xem cảnh báo.
Điều kiện nộp và nghiệm thu vẫn dựa trên danh sách kiểm tra.

**Ảnh bằng chứng cho phản ánh chuyển sang Vệ sinh (AI-09)**

Nâng cấp cơ sở dữ liệu đến phiên bản `0040` bằng lệnh trên. Nhân viên được
giao mở **Vệ sinh môi trường → Yêu cầu cư dân chuyển sang Vệ sinh**, bắt đầu
xử lý và mở **Ảnh bằng chứng**. Mỗi ảnh JPEG hoặc PNG có dung lượng tối đa
10 MB. Có thể gửi kết quả dù không đính kèm ảnh. Công tắc
`AI_EVIDENCE_PHOTO_CHECK_ENABLED` bật cảnh báo chất lượng ảnh.

Chăm sóc khách hàng xem kết quả và ảnh nội bộ trong chi tiết phản ánh. Nếu
yêu cầu làm lại, ảnh của lượt trước được giữ để đối chiếu. Khi đóng phản
ánh, mặc định hệ thống không chia sẻ ảnh. Chăm sóc khách hàng có thể xem
trước và chọn một ảnh từ lượt xử lý hiện tại để công bố cho cư dân.

Để thử **Đánh giá mức tiêu thụ**, đặt `AI_ANOMALY_ENABLED=true` trong
`backend\.env` và khởi động lại máy chủ ứng dụng. Vào **Dịch vụ cư dân →
Vận hành và nguồn lực → Chỉ số** rồi lọc theo tòa nhà hoặc căn hộ. Dùng mã công
tơ và vị trí lắp trên thẻ chỉ số để chọn đúng bản ghi, sau đó mở **Đánh giá mức
tiêu thụ**. Danh sách có 25 chỉ số mỗi trang. Để thử cảnh báo bằng dữ liệu giả
lập, chuẩn bị bảy chỉ số trước đó đã xác minh với sáu khoảng đo tương đương
của cùng công tơ, sau đó nhập chỉ số của kỳ mới. Phép tính thống kê chạy trực
tiếp trên máy chủ ứng dụng và chỉ đọc dữ liệu. Nhân viên kiểm tra chỉ số và
chứng từ qua thao tác xác minh hiện có.

Ngưỡng tăng tuyệt đối mặc định để thử nghiệm là 1 mét khối nước hoặc 10
kilôoát giờ điện cho kỳ 30 ngày. Hệ thống điều chỉnh ngưỡng theo số ngày của
kỳ đang xét. Có thể thay đổi bằng `AI_ANOMALY_MIN_WATER_M3_PER_30_DAYS` và
`AI_ANOMALY_MIN_ELECTRICITY_KWH_PER_30_DAYS` trong cấu hình máy chủ ứng dụng.
Với mức tiêu thụ điển hình bằng không, hệ thống xét ngưỡng tuyệt đối và hiển
thị lý do cảnh báo. Khi mức điển hình lớn hơn không, mức tăng còn phải đạt ít
nhất 25 phần trăm và vượt ngưỡng biến động của các kỳ trước.

Để dùng **Cảnh báo tiền điện, nước**, nâng cấp cơ sở dữ liệu đến phiên bản
mới nhất bằng lệnh `.\.venv\Scripts\python.exe -m scripts.migrate upgrade head`
trong thư mục máy chủ ứng dụng. Vào **Tài chính và công nợ → Cảnh báo tiền điện,
nước**, chọn tòa nhà rồi bật cảnh báo, đặt hai ngưỡng cho từng khoản và chọn
vai trò nhận thông báo. Giám đốc và quản trị viên có quyền tại tòa có thể lưu
thiết lập. Kế toán có quyền tại tòa có thể xem thiết lập và đối chiếu hóa đơn.

Khi chốt kỳ, hệ thống so sánh riêng tiền điện và tiền nước đã phát hành của
từng căn hộ với trung vị của ít nhất ba kỳ tương đương đã chốt hoặc đã khóa.
Phép so sánh dùng số ngày đo thực tế trên hóa đơn. Khi chốt lại kỳ hoặc hủy
hóa đơn qua quy trình tài chính, hệ thống cập nhật cảnh báo hiện có và ẩn
cảnh báo hết căn cứ. Người nhận có thể mở thông báo trong ứng dụng rồi đi
đến các hóa đơn làm căn cứ. Thiết
lập khởi đầu tắt. Ngưỡng thử nghiệm mặc định là tăng ít nhất 25 phần trăm và
100.000 đồng cho điện, hoặc 25 phần trăm và 50.000 đồng cho nước.

**Bản tin điều hành tuần (AI-12)**

Tính năng mặc định tắt. Đặt `AI_EXECUTIVE_BRIEF_ENABLED=true` trong
`backend/.env` rồi khởi động lại máy chủ ứng dụng. Đăng nhập bằng tài khoản
giám đốc hoặc quản trị viên, mở **Xem báo cáo điều hành**, chọn tòa nhà
được cấp quyền và ngày thứ Hai bắt đầu tuần, rồi bấm **Tạo bản tin tuần**.

Bản tin so sánh số phản ánh quá hạn, hạng mục bảo trì đến hạn chưa hoàn
thành, sự cố an ninh đang mở và dư nợ theo sổ công nợ với cùng mốc của tuần
trước. Nút **Xem nguồn** mở các bản ghi thuộc tòa nhà tại mốc của tuần đang
xem và hiển thị tình trạng khiến bản ghi được tính tại mốc đó.

Hai chỉ số Vệ sinh đếm riêng công việc theo ca có kết quả cần làm lại và
phản ánh cư dân mà Chăm sóc khách hàng đã yêu cầu Vệ sinh xử lý lại. Mỗi
hồ sơ được tính một lần từ đầu tuần đến mốc tương ứng, kể cả khi phản ánh
đã được chuyển sang bộ phận khác sau lần yêu cầu làm lại.

Bốn chỉ số còn lại mở nguồn của cả **Tuần đã chọn** và **Tuần trước** trong
cột **Bản ghi nguồn**.

- **Tỷ lệ phản ánh quá hạn** lấy số phản ánh đang mở đã quá hạn chia cho
  tổng số phản ánh đang mở tại mốc báo cáo.
- **Nhóm phản ánh tăng nhiều nhất** chọn nhóm có mức tăng dương lớn nhất
  về số phản ánh tiếp nhận từ đầu tuần. Hai cột dùng cùng một nhóm để
  so sánh. Khi không có nhóm tăng, bản tin hiển thị trạng thái tương ứng.
- **Tỷ lệ thu hồi công nợ** lấy tổng tiền thực thu ghi sổ chia cho tổng
  công nợ cần thu. Tính theo từng tài khoản phí, công nợ cần thu bằng phần
  dương của số dư đầu tuần cộng khoản phát hành và trừ khoản hủy hóa đơn
  trong tuần, tối thiểu bằng không. Tiền thực thu đã trừ giao dịch đảo và
  được tính từ không đến số công nợ cần thu của chính tài khoản đó.
- **Sự cố an ninh mức cao hoặc khẩn cấp** đếm các sự cố xảy ra từ đầu tuần
  đến mốc và đã được ghi nhận tại mốc, kể cả sự cố đã đóng.

Hai tỷ lệ hiển thị dấu `—` khi mẫu số bằng không. Bảng nguồn hiển thị cả
tử số và mẫu số để đối chiếu.

Nếu không tải được thiết lập, bấm **Thử lại** trong khung bản tin hoặc **Làm mới**
trên bảng điều hành. Mô hình văn bản cục bộ nhận số liệu tổng hợp và trả
thứ tự chỉ số cần ưu tiên. Khi mô hình gián đoạn, máy chủ dùng thứ tự
theo quy tắc vận hành và vẫn hiển thị số liệu cùng nguồn đối chiếu.

**Tổng hợp khảo sát cư dân (AI-12)**

Nâng cấp cơ sở dữ liệu đến bản `0041` bằng lệnh
`.\.venv\Scripts\python.exe -m scripts.migrate upgrade head` từ thư mục
`backend`. Cư dân vào **Cẩm nang và lịch**, chọn một phương án của khảo sát
đang nhận phản hồi và có thể nhập tối đa 1.000 ký tự ở ô **Ý kiến bổ sung
(tùy chọn)**. Mỗi căn hộ gửi một phản hồi cho mỗi khảo sát.

Đặt `AI_COMMUNITY_SUMMARY_ENABLED=true` trong `backend/.env` và khởi động
lại máy chủ ứng dụng để mở phần tổng hợp. Giám đốc, quản trị viên và nhân
viên Chăm sóc khách hàng mở **Dịch vụ cư dân** → **Nội dung**, chọn tòa nhà
trong phạm vi được giao rồi bấm **Tổng hợp ý kiến** trên khảo sát đã công
bố hoặc kết thúc. Số phản hồi và tỷ lệ theo phương án lấy từ cơ sở dữ
liệu. Cần ít nhất ba ý kiến bổ sung để phân nhóm chủ đề và sắc thái.

Máy chủ chuyển ý kiến thành mã tín hiệu trước khi gọi Qwen3. Bản tổng hợp
chỉ hiển thị kết quả đã tổng hợp và câu diễn giải theo mẫu khi đủ số ý
kiến cùng nhóm. Khi Qwen3 gián đoạn, hệ thống vẫn trả số liệu và dùng quy
tắc để tổng hợp chủ đề và sắc thái.

**Bản nháp bàn giao ca An ninh (AI-12)**

Đặt `AI_SECURITY_HANDOFF_ENABLED=true` trong `backend/.env`, rồi khởi động
lại máy chủ ứng dụng. Nhân viên trực được giao ca, giám đốc và quản trị
viên đúng phạm vi có thể mở **An ninh và tuần tra**, chọn ca và bấm **Tạo
bản nháp bàn giao**. Các nhóm nguồn cho biết số lượt tuần tra, lượt khách
đã ghi nhận trong thời gian ca và sự cố chưa đóng. Mở nhóm nguồn để kiểm
tra dữ liệu đã dùng. Bản nháp có thể chèn vào ô tóm tắt đang trống, chỉnh
sửa, chọn người nhận và lưu bằng nút **Bàn giao**.

Máy chủ tính số liệu và soạn nội dung theo mẫu. Qwen3 cục bộ chỉ nhận số
đếm và mã nhóm để sắp thứ tự các mục. Khi mô hình gián đoạn, thứ tự mặc
định là sự cố, tuần tra, lượt khách.

**Cảnh báo sự cố lặp lại và hỗ trợ bảo trì phòng ngừa (AI-06)**

Tính năng mặc định tắt. Để bật, đặt `AI_PREDICTIVE_MAINT_ENABLED=true` và
`AI_MAINTENANCE_REPEAT_MIN_INCIDENTS=3` trong `backend\.env`, rồi khởi động
lại máy chủ ứng dụng. Có thể chọn ngưỡng từ 2 đến 50 sự cố. Máy chủ tính
trực tiếp từ hồ sơ hiện có trong PostgreSQL.

Đăng nhập bằng tài khoản trưởng kỹ thuật, vào **Kỹ thuật và bảo trì** và
chọn tòa nhà được cấp quyền. Bảng **Thiết bị cần kiểm tra sớm** được tính khi
mở trang hoặc đổi tòa nhà. Nút **Cập nhật cảnh báo bảo trì** tính lại theo
dữ liệu mới. Nếu trang đang xem vượt quá số trang còn lại, bảng chuyển về
trang hợp lệ cuối cùng. Nếu tải thất bại, chọn **Thử lại**. Mở **Xem phiếu
làm căn cứ** để xem mã phản ánh, thời điểm tiếp nhận và nguyên nhân đã ghi
nhận, rồi mở phiếu công việc tương ứng.

Mỗi phản ánh độc lập được tính một lần trên mỗi thiết bị hoạt động nếu có
phiếu công việc đủ điều kiện trong phạm vi tòa nhà và ngày tiếp nhận nằm
trong 90 ngày gần nhất. Hệ thống bỏ qua phản ánh đã hủy hoặc đã liên kết
với phản ánh khác, phiếu nháp, phiếu đã hủy và phiếu bảo trì định kỳ. Bảng
hiển thị lần bảo trì đã nghiệm thu gần nhất và mốc đến hạn sớm nhất trong
các kế hoạch còn hoạt động. Trưởng kỹ thuật xem căn cứ và xử lý kế hoạch
qua quy trình bảo trì hiện có. Với sự cố mới, dùng nghiệp vụ **Liên kết
tài sản & công việc** và hoàn tất bước phê duyệt khi phiếu còn ở trạng
thái nháp, trước khi phân công.

Tại lần kiểm kê dữ liệu phát triển ngày 03/12/2026, có 6 thiết bị hoạt động,
0 thiết bị có sự cố đủ điều kiện gắn thiết bị và 5 phản ánh có phiếu công
việc nhưng chưa gắn thiết bị. Các ca kiểm thử có cảnh báo dùng dữ liệu giả
lập riêng.

Để bật **Hỏi nội quy (AI-02 — hỗ trợ đa ngôn ngữ)**, đặt `ASSISTANT_KNOWLEDGE_ENABLED=true` trong
`backend\.env` và khởi động lại backend. Trong **Cẩm nang & lịch**, tạo
nội dung loại **Cẩm nang** và chọn **Dùng làm nguồn cho GreenAssistant**.
Giữ nguyên tiêu đề và nội dung từng điều của tài liệu nội quy đã được phê duyệt,
mỗi đoạn trên một dòng riêng, với tiêu đề dạng `Điều 5. …`, `Mục 2. …` hoặc
tiêu đề Markdown. Dùng đoạn tối đa 750 ký tự để trợ lý có thể trích nguyên văn.
Đặt ngày hiệu lực, trình duyệt độc lập và công bố. Dùng **Phiên bản & quyết định**
để tạo bản thay thế và cho bản sửa đi qua cùng quy trình. Quy định bổ sung có
thể được công bố dưới dạng cẩm nang riêng. Cư dân và nhân viên có thể đặt câu hỏi
bằng tiếng Việt, Anh, Hàn, Nhật, Trung, Nga hoặc Pháp; hệ thống ánh xạ thuật ngữ
đa ngôn ngữ về đúng điều khoản tiếng Việt được phép xem, giữ nguyên đoạn trích gốc
và cho phép dịch nội dung trả lời khi bật `AI_TRANSLATION_ENABLED=true`.
Có thể kiểm tra cấu trúc hoặc nạp cẩm nang đã phê duyệt bằng tập lệnh:

~~~powershell
.\.venv\Scripts\python.exe -m scripts.index_knowledge --source "..\..\Bo_tai_lieu_van_hanh_GreenCity" --dry-run
~~~

Để thử **Tạo bản nháp phản hồi (AI-03 — CSKH Co-pilot)**, đặt `ASSISTANT_COPILOT_ENABLED=true` trong
`backend\.env` và khởi động lại máy chủ GreenCity. Với tài khoản chăm sóc
khách hàng, mở phản ánh đang xử lý trong **Công việc và yêu cầu dịch vụ**,
rồi mở **Trao đổi với cư dân**. Hệ thống hiển thị sắc thái cư dân, mức rủi ro leo
thang kèm tín hiệu căn cứ (quá hạn SLA, khiếu nại mở, đề nghị xem lại), tóm tắt
diễn biến, bản nháp tiếng Việt và nguồn tham chiếu. Nhân viên có thể xem trước
bản dịch sang ngôn ngữ cư dân, chèn vào ô trả lời trống, chỉnh sửa rồi bấm
**Gửi trao đổi**. Phần soạn nháp dùng máy chủ llama.cpp cục bộ.

**Phát hiện ngôn ngữ và dịch tức thì 2 chiều (AI-01)**

Nâng cấp cơ sở dữ liệu đến phiên bản `0042` bằng `.\.venv\Scripts\python.exe -m scripts.migrate upgrade head`,
đặt `AI_TRANSLATION_ENABLED=true` trong `backend\.env`, bảo đảm máy chủ văn bản
cục bộ `qwen3-4b` đang chạy trên `127.0.0.1:9931` rồi khởi động lại backend.

- Trong **Cài đặt tài khoản**, cư dân hoặc nhân viên chọn **Ngôn ngữ dịch nội dung tự động**
  (`Tiếng Việt`, `English`, `한국어`, `日本語`, `中文`, `Русский`, `Français`).
- Trên thông báo tòa nhà, chi tiết phản ánh, phiếu kỹ thuật và luồng trao đổi yêu cầu,
  bấm **Dịch tự động** / **Xem bản gốc** để chuyển đổi nội dung theo quyền truy cập.
  Bản dịch được lưu cache theo phiên bản nguồn trên PostgreSQL; số điện thoại và thư điện tử
  được che bằng placeholder trước khi gửi tới mô hình cục bộ và bảo toàn 100% mã căn hộ,
  mã phản ánh, mã hóa đơn.
- Khi đang soạn phản hồi hoặc trao đổi, dùng thanh **Dịch trước khi gửi** để xem trước,
  thay thế hoặc chèn song ngữ trước khi gửi.

**Trợ lý tác nhân đa bước có hậu kiểm (Agentic Workflow – `anthropics/claude-cookbooks`)**

Tính năng mặc định tắt. Đặt `AI_WORKFLOW_AGENT_ENABLED=true` trong `backend\.env`
rồi khởi động lại backend để bật điểm cuối `POST /api/v1/portal/assistant/workflow`
(khai báo qua `workflow_enabled` trong `GET /api/v1/portal/assistant/options`).
Quy trình áp dụng 4 mẫu kiến trúc từ `anthropics/claude-cookbooks` bị giới hạn
chặt bởi `UserContext` RBAC:

- **Prompt-Chaining:** Che SĐT/email/CCCD và rút gọn câu hỏi nối tiếp đa lượt (`history`).
- **Routing & Orchestrator-Workers:** Điều phối tối đa 3 tác nhân chỉ đọc theo quyền
  (`UNIT_BILLING`, `MY_PARCELS`, `MY_REQUESTS`, `SHIFT_QUEUE`, `POLICY_RAG`,
  `ACTION_PROPOSAL`) hoặc từ chối (`ABSTAIN`) khi phát hiện truy vấn ngoài phạm vi.
- **Evaluator-Optimizer & Citations Guard:** Hậu kiểm toàn bộ số liệu, trích dẫn `[n]`,
  ngôn ngữ và PII; tối đa 1 vòng chỉnh sửa hoặc tự động chuyển sang bản tổng hợp
  xác định từ dữ liệu thật khi mô hình cục bộ không phản hồi.
- **Human-in-the-Loop:** Trên `GreenAssistant` (Cổng cư dân & Nhân viên) và
  `GroundedAssistantPanel` (chế độ `WORKFLOW`), đề xuất tạo phản ánh hoặc chuyển
  tiếp CSKH luôn dừng ở bước xác nhận thủ công trước khi ghi dữ liệu.

**Tìm kiếm nội quy Hybrid RAG (`langchain-ai/rag-from-scratch` + `qdrant/examples`)**

Mặc định bật qua `AI_HYBRID_RAG_ENABLED=true` trong `backend\.env`. Nâng cấp lõi
tìm kiếm cho `/api/v1/portal/assistant/knowledge`, `/workflow` và `SEARCH`:

- **Query Transformation:** Mở rộng cách hỏi đời thường (khoan tường, chuyển đồ cồng
  kềnh, báo tạm vắng, quên mã chuyển khoản, nhận hộ bưu phẩm...) sang thuật ngữ quy
  chế chuẩn và tự động phân rã câu hỏi ghép nhiều ý.
- **Hybrid BM25 + Dense Char/Concept RRF (`k=60`):** Kết hợp truy xuất từ khóa chính
  xác (Okapi BM25) và véc-tơ ký tự/khái niệm, kèm bộ lọc Qdrant RBAC fail-closed và
  lệnh xuất chunk `python -m scripts.index_knowledge --export-chunks-jsonl`.
- **Corrective RAG (CRAG):** Kiểm tra bằng chứng từ vựng, chủ thể và khung giờ trước
  khi trích dẫn; từ chối an toàn khi câu hỏi nằm ngoài quy chế đã công bố.

**Đồ thị trạng thái HITL & SSE Data Stream (`langchain-ai/langgraph-101` + `vercel/chatbot`)**

Mặc định bật qua `AI_STATEFUL_GRAPH_ENABLED=true` và `AI_CHAT_STREAMING_ENABLED=true`
trong `backend\.env` khi dùng cùng `AI_WORKFLOW_AGENT_ENABLED=true`:

- **Stateful Graph & Checkpointing (`langgraph-101`):** Lưu trạng thái hội thoại có khóa
  phiên bản (`expected_version`) trong bảng `assistant_conversations`; tự động hỏi bổ sung
  `unit_id` / `issue_detail` qua nhiều lượt (`COLLECTING_SLOTS`), tạm dừng chờ duyệt
  (`AWAITING_APPROVAL`), và chỉ tạo `ServiceRequest` thật có `Idempotency-Key` + khóa tư vấn
  PostgreSQL khi người dùng bấm xác nhận qua `POST /api/v1/portal/assistant/workflow/resume`
  (`APPROVE` hoặc `CANCEL`).
- **SSE Data Stream & Tool Cards (`vercel/chatbot`):** Điểm cuối
  `POST /api/v1/portal/assistant/workflow/stream` phát trực tiếp tiến trình từng bước (`step`),
  thẻ dữ liệu cấu trúc (`tool`), luồng văn bản đã qua hậu kiểm (`text-delta`) và gói kết quả
  cuối (`finish`) lên `GreenAssistant`.

**Kiểm tra sẵn sàng hạ tầng AI cục bộ và chạy bộ đánh giá AI (AI Evals)**

Từ thư mục `backend`, kiểm tra trạng thái cổng mô hình `9931`/`9932` cùng các công tắc AI,
hoặc chạy toàn bộ 340 ca đánh giá chất lượng, bảo mật Red-Team, Agentic Workflow, Hybrid RAG
và Stateful Graph + SSE Streaming:

~~~powershell
powershell -ExecutionPolicy Bypass -File .\scripts\start_local_ai.ps1 -Mode Check
.\.venv\Scripts\python.exe -m tests.ai_evals.runners.run_all_evals
~~~

### 4. Cài và chạy backend

~~~powershell
Set-Location .\backend
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock.txt
.\.venv\Scripts\python.exe -m scripts.migrate upgrade head
.\.venv\Scripts\python.exe -m uvicorn app.main:create_app --factory --reload --host 127.0.0.1 --port 8000
~~~

Kiểm tra API tại `http://127.0.0.1:8000/api/v1/health` và Swagger tại
`http://127.0.0.1:8000/docs`.

### 5. Cài và chạy frontend

Mở PowerShell thứ hai từ thư mục gốc repository:

~~~powershell
Set-Location .\greencity-app
npm ci
npm run dev
~~~

Mở `http://localhost:3000`. Khi backend chạy cùng máy, frontend mặc định proxy
`/api/v1` tới `http://127.0.0.1:8000`, nên không cần file frontend `.env`.
Chỉ tạo `greencity-app\.env` từ `.env.pilot.example` khi cần đổi địa chỉ API.

### Thanh toán qua VietQR.vn

Để hiển thị thông tin **Timo by BVBank** trên máy phát triển khi chưa có kênh trực tuyến, đặt `TIMO_PAYMENT_DEMO_ENABLED=true` trong cấu hình máy chủ phát triển. Cư dân mở **Thanh toán** và chọn **Thanh toán qua Timo** trên khoản còn phải trả. Mã QR chứa số tiền và mã tham chiếu. Bấm **Đã xem thông tin** để kết thúc. Công nợ giữ nguyên.

Cư dân mở **Thanh toán**, chọn **Quét mã VietQR** trên hóa đơn và quét bằng ứng dụng ngân hàng. Mã điền số tiền còn phải trả và nội dung chuyển tiền. Sau khi ngân hàng báo có qua VietQR, GreenCity đối chiếu giao dịch, ghi nhận khoản thu và cập nhật hóa đơn. Cư dân có quyền xem hóa đơn có thể tải chứng từ khi khoản thu đã được đối soát và hóa đơn đã tất toán. Cư dân cũng có thể cung cấp mã hóa đơn cho kế toán để thanh toán tại quầy.

Đăng ký [dịch vụ thông báo giao dịch VietQR.vn](https://api-v2.vietqr.vn/api-vietqr-callback) và liên kết tài khoản ngân hàng nhận tiền của đơn vị quản lý. Cấu hình các biến `VIETQR_*` theo `backend/.env.example` trong kho lưu trữ bí mật của máy chủ. Tên chủ tài khoản nhập không dấu theo yêu cầu của VietQR. `VIETQR_API_USERNAME` và `VIETQR_API_PASSWORD` do VietQR cấp. GreenCity tạo riêng thông tin đăng nhập cho hai địa chỉ nhận thông báo, còn `VIETQR_CALLBACK_SIGNING_KEY` chỉ lưu tại GreenCity. `VIETQR_SERVICE_ACCOUNT_ID` cần trỏ đến một tài khoản có quyền kế toán tại các tòa nhà được phục vụ.

Đăng ký địa chỉ HTTPS của máy chủ GreenCity với VietQR, dùng đường dẫn `/api/v1/portal/payments/vietqr` làm đường dẫn gốc. Hai địa chỉ đầy đủ kết thúc bằng:

- `/api/v1/portal/payments/vietqr/api/token_generate`
- `/api/v1/portal/payments/vietqr/bank/api/transaction-sync`

Dùng `VIETQR_ENVIRONMENT=sandbox` với cơ sở dữ liệu kiểm thử. Sau khi xác nhận luồng trên môi trường kiểm thử, hệ thống vận hành dùng `APP_ENV=production` và `VIETQR_ENVIRONMENT=production`. Cài thư viện theo `backend/requirements.lock.txt`, áp dụng bản nâng cấp cơ sở dữ liệu rồi bật `VIETQR_ENABLED=true`.

Kế toán theo dõi giao dịch lệch số tiền hoặc kỳ kế toán ở mục **Phí và đối soát thanh toán**. Với các khoản VietQR báo có nhưng thiếu mã lệnh, sai tài khoản hoặc có thêm giao dịch khác vào cùng một mã đã được ghi nhận, kế toán đối chiếu trên cổng VietQR hoặc sao kê trước khi ghi nhận khoản thu. Khoản đến sau khi hóa đơn đã tất toán được ghi nhận vào số dư có của căn hộ.

### 6. Tạo dữ liệu demo (tùy chọn)

Chỉ chạy bước này trên database development/test tách biệt. Script tạo mười
credential ngẫu nhiên ở file riêng ngoài repository và không in mật khẩu ra
terminal:

~~~powershell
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
~~~

Dữ liệu demo bị tắt mặc định; chỉ seed vào database development/test tách biệt,
không dùng database chung hoặc dữ liệu vận hành thật.

Luồng khôi phục mật khẩu cần máy chủ thư hoạt động và địa chỉ thư điện tử đã
được xác minh trên tài khoản. Hệ thống gửi mã dùng một lần đến địa chỉ đó.

Giới hạn GreenAssistant áp dụng tối đa 10 yêu cầu trong 60 giây trên mỗi tài khoản
và dùng chung bộ đếm PostgreSQL giữa các tiến trình. Khi triển khai bằng Docker
Compose, Caddy chuyển địa chỉ máy khách qua mạng nội bộ dành cho máy chủ ứng dụng.
Nếu dải mạng mặc định bị trùng, đặt `GREENCITY_PROXY_SUBNET` và `GREENCITY_PROXY_IP`
sao cho địa chỉ của Caddy nằm trong dải đã chọn.

## Kiểm thử từ môi trường sạch

Các lệnh dưới đây dùng bộ dữ liệu nhập tổng hợp được lưu tại
`backend/tests/fixtures/submission_data/synthetic/`.

### 7. Backend/PostgreSQL regression trên database disposable

Từ `backend/`:

~~~powershell
.\.venv\Scripts\python.exe .\scripts\test_isolated.py `
  --pg-bin "C:\Program Files\PostgreSQL\18\bin" `
  --openssl "C:\Program Files\Git\usr\bin\openssl.exe"
~~~

Runner tự tạo PostgreSQL cluster riêng, bật TLS, migrate database trắng đến
Alembic head, chạy migration lần hai, synthetic submission rehearsal,
seed lần hai, schema-drift check và toàn bộ PostgreSQL regression. Cluster do
runner tạo được shutdown sau khi hoàn tất; không trỏ lệnh này vào database cần
giữ dữ liệu.

### 8. Kiểm source, link, frontend regression, build và UX

Từ `greencity-app/` sau `npm ci`:

~~~powershell
npm run check:links
npm run check:source
npm test
npm run build
~~~

`check:source` chặn việc đưa lại prototype cũ, debug call, secret literal hoặc
URL tuyệt đối hard-code vào source runtime. Đây là source hygiene gate; nó không
thay thế secret scan toàn repository trong CI.

Các UX suite cần frontend đang chạy ở `http://127.0.0.1:3000/` hoặc URL đặt
trong `UX_BASE_URL`:

~~~powershell
npm run test:ux
npm run test:assistant
npm run test:imports
npm run test:golden-flows
~~~

`test:golden-flows` gom các browser suite GF-01..08 cho staff, resident,
Work Order, maintenance, cleaning, security, parcel, billing/payment,
dashboard/audit và notification. Các suite dùng API fixture ở browser để kiểm
UX, error/retry và contract; chúng không thay thế real-backend rehearsal bên
dưới.

### 9. Import synthetic pack + browser Golden Flow trên backend thật

Đây là đường walkthrough đầy đủ để **reset → migrate → seed/import → chạy
backend/frontend → browser verify → restart → verify lại** mà không cần chuẩn bị
DB thủ công. Runner chỉ dùng PostgreSQL disposable do chính nó tạo.

Từ repository root, sau khi backend đã có `.venv` và frontend đã `npm ci`:

~~~powershell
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
~~~

PASS cuối phải có `REAL_BACKEND_BROWSER_REHEARSAL: PASS`. Runner preflight và
import synthetic pack, thực hiện GF-01/GF-02 trên browser/backend thật, restart
backend rồi verify dữ liệu import/readback GF-03..08. Kết quả kiểm thử được lưu
cục bộ trong `.local/`.

### 10. Cách reset an toàn

Không có lệnh truncate/reset database dùng chung. Để chạy lại từ trạng thái
sạch, hãy bỏ cluster/database disposable của lần trước và chạy lại runner ở mục
7 hoặc 9; mỗi lần runner tạo một cluster mới. Với database development tự quản
lý, tạo database trống mới rồi chạy `scripts.migrate upgrade head` thay vì xóa
bảng bằng SQL tay.

### 11. Cung cấp hóa đơn điện tử cho cư dân

1. Áp dụng bản nâng cấp cơ sở dữ liệu bằng `python -m scripts.migrate upgrade head` trong thư mục `backend`.
2. Bộ phận kế toán chọn loại hóa đơn và thiết lập mẫu trong hệ thống phát hành. Dùng [phân hệ tài liệu tài chính – kế toán](documents/MASTER_DOCUMENT_REPOSITORY_KHU_DO_THI/05_TAI_CHINH_KE_TOAN_VA_THUE/) làm tài liệu đối chiếu bố cục. Sau khi phát hành, lấy tệp XML gốc và tệp PDF bản thể hiện của cùng một hóa đơn từ hệ thống đó.
3. Người vận hành kiểm tra trạng thái phát hành, người mua, căn hộ, nội dung hai tệp và mã số thuế người bán. Sau đó chạy lệnh sau tại thư mục `backend`, với môi trường đã cấu hình cho cơ sở dữ liệu đích.

~~~powershell
python -m scripts.issued_invoice ID_KHOAN_PHI MA_KHOAN_PHI register `
  --recipient-person-id ID_NGUOI_NHAN --source TEN_HE_THONG_PHAT_HANH `
  --seller-tax-id MA_SO_THUE_NGUOI_BAN --xml DUONG_DAN_XML --pdf DUONG_DAN_PDF `
  --confirmed-issued-pair
~~~

GreenCity đối chiếu mã số thuế và tổng tiền bằng đồng Việt Nam trong XML, lưu nguyên hai tệp và cấp quyền tải cho người nhận đã gắn với khoản phí, cùng nhân viên tài chính có thẩm quyền. Định dạng XML được hỗ trợ có phần tử gốc `HDon` và dữ liệu hóa đơn trong `DLHDon`. Người vận hành xác minh chữ ký, điều kiện phát hành và sự tương ứng của hai tệp trên hệ thống phát hành.

Cư dân tải PDF hoặc XML tại **Công nợ và hóa đơn**, kể cả khi khoản phí còn phải trả. Trường hợp chỉ có dữ liệu thu phí đã tất toán, GreenCity cung cấp bảng đối chiếu thanh toán nội bộ. Để dừng cung cấp một cặp tệp trên cổng cư dân và giữ hồ sơ lưu trữ, chạy `python -m scripts.issued_invoice ID_KHOAN_PHI MA_KHOAN_PHI withdraw`. Nghiệp vụ điều chỉnh hoặc thay thế hóa đơn thực hiện trong hệ thống phát hành.
