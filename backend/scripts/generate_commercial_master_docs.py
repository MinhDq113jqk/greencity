"""Generate the 10 ISO-41001 commercial business `.docx` documents in Domain 04.05 and sync [INDEX-0000].

Idempotent and deterministic: clones the exact XML table/banner/signature layout from `[QD-0403]`
so visual styling, Calibri typography, cell borders/shading, and parser compatibility in `index_knowledge.py`
match the canonical `MASTER_DOCUMENT_REPOSITORY_KHU_DO_THI` 100%.
"""

from __future__ import annotations

import copy
from pathlib import Path
import sys
from typing import Any

from docx import Document
from docx.oxml import OxmlElement

REPO_DIR = Path(__file__).resolve().parents[2] / "documents" / "MASTER_DOCUMENT_REPOSITORY_KHU_DO_THI"
DOMAIN_04_DIR = REPO_DIR / "04_KINH_DOANH_BAN_HANG_VA_KHAI_THAC_THUONG_MAI"
TEMPLATE_DOCX = (
    DOMAIN_04_DIR
    / "04.02_Quan_ly_Shophouse_Va_Mat_bang_Thuong_mai"
    / "04.02.01_Quy_dinh_Hoat_dong_Shophouse_Va_Khoi_de"
    / "[QD-0403] Quy_dinh_danh_muc_nganh_nghe_kinh_doanh_duoc_phep_han_che_va_nghiem_cam.docx"
)
INDEX_DOCX = REPO_DIR / "[INDEX-0000] Danh_muc_tong_hop_Master_Document_Repository.docx"

SUBGROUP_0405 = "04.05_Dang_ky_Cap_phep_Va_Van_hanh_Co_so_Kinh_doanh_Noi_khu"
BRANCH_1 = f"{SUBGROUP_0405}/04.05.01_Quy_che_Cap_phep_Chuyen_nganh_Va_Ho_so_Co_so"
BRANCH_2 = f"{SUBGROUP_0405}/04.05.02_Quan_ly_The_Nhan_su_Danh_ba_Va_De_xuat_Cu_dan"

DOC_SPECS: list[dict[str, Any]] = [
    {
        "code": "QD-0412",
        "type_label": "Quy định / Nội quy (Regulation)",
        "branch": BRANCH_1,
        "filename": "[QD-0412] Quy_dinh_dang_ky_cap_phep_va_van_hanh_co_so_Gym_Fitness_Sieu_thi_va_Spa_Tham_my_noi_khu.docx",
        "banner_title": "QUY ĐỊNH ĐĂNG KÝ, CẤP PHÉP VÀ VẬN HÀNH CƠ SỞ GYM/FITNESS, SIÊU THỊ, SPA, THẨM MỸ VÀ Y TẾ NỘI KHU",
        "index_title": "Quy định đăng ký, cấp phép và vận hành cơ sở Gym/Fitness, Siêu thị, Spa, Thẩm mỹ và Y tế nội khu",
        "author_unit": "Phòng Kinh doanh & Khai thác Thương mại phối hợp Phòng Kỹ thuật & Ban Quản lý Khu đô thị",
        "approver": "Giám đốc Vận hành (COO) / Giám đốc Ban Quản lý Khu đô thị",
        "audience": "Chủ sở hữu Shophouse, Đơn vị kinh doanh (Merchant), Toàn thể Cư dân, Phòng Kinh doanh, Kỹ thuật, An ninh và CSKH",
        "legal_basis": (
            "Luật Nhà ở 27/2023/QH15 & Thông tư 05/2024/TT-BXD; Luật Doanh nghiệp 2020 (sửa đổi bởi Luật 76/2025/QH15) & "
            "Nghị định 168/2025/NĐ-CP (sửa đổi bởi Nghị định 296/2026/NĐ-CP); Luật PCCC & CNCH 55/2024/QH15 & Nghị định 105/2025/NĐ-CP; "
            "Luật Khám bệnh, chữa bệnh 15/2023/QH15 & Nghị định 96/2023/NĐ-CP; Luật Dược 2016 (sửa đổi bởi Luật 44/2024/QH15) & Nghị định 163/2025/NĐ-CP; "
            "Luật Thể dục, thể thao & Nghị định 31/2024/NĐ-CP; QCVN 26:2010/BTNMT; ISO 41001:2018 (Điều 6.1, 7.5, 8.1)."
        ),
        "purpose": "Chuẩn hóa điều kiện hoạt động chuyên ngành cho Gym (chống rung/cách âm), Siêu thị (kho lạnh/nhập hàng), Spa không xâm lấn và Phòng khám/Thẩm mỹ xâm lấn/Nhà thuốc",
        "sections": [
            {
                "heading": "1. PHÂN ĐỊNH THẨM QUYỀN PHÁP LÝ NHÀ NƯỚC VÀ CHẤP THUẬN VẬN HÀNH CỦA BAN QUẢN LÝ",
                "intro": "Quy định này thiết lập điều kiện kiểm soát rủi ro vận hành cơ sở vật chất theo ISO 41001:2018 đối với các loại hình dịch vụ thương mại phục vụ đời sống cư dân tại khối đế cao tầng và Shophouse nội khu.",
                "articles": [
                    (
                        "Điều 1. Nguyên tắc tách bạch giấy phép cơ quan có thẩm quyền và chấp thuận nội khu",
                        [
                            "Ban Quản lý Khu đô thị (BQL) không cấp thay giấy phép hành nghề hay giấy chứng nhận chuyên ngành của Cơ quan Nhà nước; Phòng Kinh doanh có trách nhiệm kiểm tra tính hiện hữu, đối chiếu thông tin pháp nhân/hộ kinh doanh, ngày bắt đầu hiệu lực và theo dõi thời hạn hiệu lực trên hệ thống.",
                            "Quyết định cho phép đấu nối kỹ thuật MEP, vận hành thương mại nội khu, niêm yết trên Danh bạ Cư dân và tạm ngừng cung cấp dịch vụ hỗ trợ nội khu khi vi phạm nội quy thuộc thẩm quyền điều hành của Giám đốc BQL trên cơ sở thẩm định độc lập của Phòng Kinh doanh và Trưởng Kỹ thuật.",
                        ],
                    ),
                ],
            },
            {
                "heading": "2. TIÊU CHUẨN VẬN HÀNH CHUYÊN BIỆT THEO HOẠT ĐỘNG THỰC TẾ",
                "intro": "Yêu cầu hồ sơ và kỹ thuật được áp dụng theo đúng hoạt động thực tế khai báo trong hồ sơ cơ sở (operation_profile), không áp đặt cứng nhắc cùng một bộ giấy tờ cho các mô hình khác tính chất rủi ro.",
                "articles": [
                    (
                        "Điều 2. Điều kiện đối với Phòng Gym, Yoga, Pilates và Thể hình",
                        [
                            "Bắt buộc lắp đặt kết cấu sàn giảm chấn cao su chuyên dụng dày tối thiểu 25mm–50mm tại khu vực tạ rời và máy chạy bộ; độ ồn truyền âm kết cấu đo tại căn hộ tầng trên liền kề không vượt quá 55 dBA ban ngày (06:00–21:00) và 45 dBA sau 21:00 theo QCVN 26:2010/BTNMT.",
                            "Khung giờ mở cửa tiêu chuẩn từ 05:30 đến 22:00 hằng ngày; hệ thống cấp gió tươi độc lập đảm bảo lưu lượng tối thiểu 25 m3/giờ/người tập và lối thoát nạn đáp ứng Luật PCCC & CNCH số 55/2024/QH15 cùng Nghị định 105/2025/NĐ-CP.",
                        ],
                    ),
                    (
                        "Điều 3. Điều kiện đối với Siêu thị mini, Cửa hàng thực phẩm và Tiện lợi",
                        [
                            "Cơ sở có sơ chế, chế biến tại chỗ hoặc kinh doanh thực phẩm tươi sống thuộc diện cấp giấy phải có Giấy chứng nhận cơ sở đủ điều kiện ATTP còn hạn; cơ sở chỉ bán thực phẩm đóng gói sẵn hoặc thuộc diện miễn cấp giấy theo Nghị định 15/2018/NĐ-CP nộp Bản cam kết bảo đảm ATTP hoặc chứng nhận HACCP/ISO 22000 còn hiệu lực.",
                            "Hoạt động xuất nhập hàng hóa bắt buộc đi theo luồng sảnh hàng/hầm quy định ngoài khung giờ cao điểm thang máy cư dân (tránh 07:00–08:30 và 17:30–19:00); kho mát/tủ đông phải đấu nối qua tủ điện có bảo vệ chống rò và đồng hồ đo đếm thương mại riêng.",
                        ],
                    ),
                    (
                        "Điều 4. Phân tách Spa chăm sóc sắc đẹp không xâm lấn với Phòng khám, Thẩm mỹ xâm lấn và Nhà thuốc",
                        [
                            "Cơ sở Spa gội đầu, massage thư giãn, chăm sóc da thông thường không sử dụng thuốc gây tê dạng tiêm và không can thiệp xâm lấn hay chiếu tia laser y tế theo Nghị định 96/2023/NĐ-CP không phải nộp Giấy phép hoạt động khám chữa bệnh, nhưng phải đảm bảo thông gió khử mùi tinh dầu/mỹ phẩm và PCCC cơ sở.",
                            "Cơ sở thẩm mỹ có can thiệp xâm lấn/laser y tế hoặc Phòng khám chuyên khoa bắt buộc có Giấy phép hoạt động khám bệnh, chữa bệnh do Sở Y tế/Bộ Y tế cấp và Hợp đồng chuyển giao xử lý chất thải y tế nguy hại còn hiệu lực theo Thông tư 20/2021/TT-BYT và Nghị định 05/2025/NĐ-CP; tuyệt đối nghiêm cấm bỏ kim tiêm, bông băng dính máu chung vào thùng rác sinh hoạt khu đô thị.",
                            "Nhà thuốc/Quầy thuốc nội khu bắt buộc có Giấy chứng nhận đủ điều kiện kinh doanh dược và chứng nhận Thực hành tốt cơ sở bán lẻ thuốc (GPP) còn hạn theo Luật Dược sửa đổi số 44/2024/QH15 và Nghị định 163/2025/NĐ-CP.",
                        ],
                    ),
                ],
            },
        ],
        "table": {
            "headers": ["Mô hình hoạt động thực tế", "Giấy tờ cơ quan có thẩm quyền cấp", "Hạng mục BQL thẩm định nội khu", "Khung giờ chuẩn"],
            "rows": [
                ["Phòng Gym / Yoga / Pilates", "ĐKKD + Giấy CN đủ ĐK thể thao (nếu thuộc diện bắt buộc theo NĐ 31/2024/NĐ-CP) + Hồ sơ PCCC & CNCH", "Đệm sàn chống rung <= 55 dBA, gió tươi, thoát nạn phòng đông người", "05:30 – 22:00"],
                ["Siêu thị / Cửa hàng tiện lợi", "ĐKKD + Giấy CN ATTP hoặc Bản cam kết ATTP (NĐ 15/2018/NĐ-CP) + Hồ sơ PCCC & CNCH", "Tải điện lạnh, phân loại rác hữu cơ, khung giờ nhập hàng", "06:00 – 22:30 (hoặc 24/7 được duyệt)"],
                ["Spa chăm sóc không xâm lấn", "ĐKKD + Hồ sơ quản lý PCCC & CNCH cơ sở theo NĐ 105/2025/NĐ-CP", "Cấp thoát nước, thông gió mùi mỹ phẩm, kiểm soát tiếng ồn", "08:00 – 21:30"],
                ["Phòng khám / Thẩm mỹ xâm lấn / Nhà thuốc", "ĐKKD + Giấy phép KBCB (NĐ 96/2023) & HĐ rác y tế hoặc Giấy CN Dược GPP (NĐ 163/2025)", "Nguồn điện thiết bị y tế, che chắn bức xạ, luồng thu gom chất thải y tế riêng", "07:00 – 21:30"],
            ],
        },
        "callout": "NGHIÊM CẤM VẬN HÀNH VƯỢT PHẠM VI ĐÃ ĐĂNG KÝ // Cơ sở đăng ký loại hình Spa chăm sóc da không xâm lấn nhưng tự ý triển khai tiêm truyền, tiểu phẫu hoặc laser y tế sẽ bị BQL lập biên bản tạm ngừng dịch vụ hỗ trợ nội khu, ẩn ngay khỏi Danh bạ Cư dân và thông báo tới cơ quan quản lý y tế địa phương.",
        "refs": [
            "[QD-0104] Quy định kiểm soát tiếng ồn, khung giờ nghỉ ngơi và văn minh đô thị",
            "[QD-0403] Quy định danh mục ngành nghề kinh doanh được phép, hạn chế và nghiêm cấm",
            "[PL-0404] Danh mục giấy phép pháp lý bắt buộc, định mức thẻ nhân sự và chỉ tiêu kỹ thuật theo hoạt động",
            "[SOP-0413] Quy trình tiếp nhận đăng ký trực tiếp, cấp mã mời Merchant, thẩm định đa phòng ban và cấp phép hoạt động",
        ],
    },
    {
        "code": "PL-0404",
        "type_label": "Phụ lục / Biểu mục chuẩn (Appendix)",
        "branch": BRANCH_1,
        "filename": "[PL-0404] Danh_muc_giay_phep_phap_ly_bat_buoc_dinh_muc_the_nhan_su_va_chi_tieu_ky_thuat_theo_hoat_dong.docx",
        "banner_title": "DANH MỤC GIẤY PHÉP PHÁP LÝ BẮT BUỘC, ĐỊNH MỨC THẺ NHÂN SỰ VÀ CHỈ TIÊU KỸ THUẬT THEO HOẠT ĐỘNG",
        "index_title": "Danh mục giấy phép pháp lý bắt buộc, định mức thẻ nhân sự và chỉ tiêu kỹ thuật theo hoạt động",
        "author_unit": "Phòng Kinh doanh & Khai thác Thương mại phối hợp Trưởng Kỹ thuật",
        "approver": "Giám đốc Ban Quản lý Khu đô thị",
        "audience": "Đơn vị kinh doanh (Merchant), Chủ sở hữu mặt bằng, Toàn thể Cư dân, Phòng Kinh doanh, Kỹ thuật và An ninh",
        "legal_basis": (
            "Nghị định 168/2025/NĐ-CP & Nghị định 296/2026/NĐ-CP; Luật PCCC & CNCH 55/2024/QH15 & Nghị định 105/2025/NĐ-CP; "
            "Nghị định 96/2023/NĐ-CP; Luật Dược sửa đổi 44/2024/QH15 & Nghị định 163/2025/NĐ-CP; Nghị định 125/2024/NĐ-CP; "
            "Nghị định 15/2018/NĐ-CP; Nghị định 31/2024/NĐ-CP; ISO 41001:2018 (Điều 7.5, 8.1)."
        ),
        "purpose": "Quy định bộ mã giấy tờ bắt buộc theo cờ hoạt động thực tế, mốc nhắc gia hạn 30/7 ngày và định mức thẻ nhân sự theo diện tích mặt bằng",
        "sections": [
            {
                "heading": "1. QUY TẮC ÁP DỤNG PHIÊN BẢN CHÍNH SÁCH VÀ THEO DÕI HIỆU LỰC GIẤY PHÉP",
                "intro": "Phụ lục này là bảng tham chiếu chuẩn hóa cho hệ thống kiểm soát tuân thủ thương mại trên nền tảng GreenCity.",
                "articles": [
                    (
                        "Điều 1. Quản lý phiên bản chính sách và thời điểm chốt điều kiện phê duyệt",
                        [
                            "Mỗi chính sách ngành nghề trên hệ thống đều lưu rõ số phiên bản (policy_version), ngày bắt đầu hiệu lực (effective_from), căn cứ pháp lý và người phê duyệt độc lập (Giám đốc BQL).",
                            "Trường hợp hồ sơ nộp trước ngày chính sách mới có hiệu lực nhưng được phê duyệt cuối cùng vào hoặc sau ngày hiệu lực mới, hệ thống đối chiếu theo chính sách đang có hiệu lực tại ngày phê duyệt; nếu phát sinh thêm yêu cầu giấy tờ mới, hồ sơ chuyển sang trạng thái Yêu cầu bổ sung (WAITING_INFO) để đơn vị chỉ nộp bổ sung phần chênh lệch mà không phải xác minh lại các giấy tờ đã đạt.",
                        ],
                    ),
                    (
                        "Điều 2. Mốc nhắc gia hạn tự động 30 ngày, 7 ngày và hiệu lực nối tiếp",
                        [
                            "Hệ thống quét tự động hằng ngày để gửi thông báo nhắc gia hạn sớm trước 30 ngày (tới Đơn vị kinh doanh và Phòng Kinh doanh) và cảnh báo khẩn trước 7 ngày (tới Đơn vị kinh doanh, Phòng Kinh doanh và Giám đốc BQL) nếu chưa có bản gia hạn kế tiếp được xác minh.",
                            "Khi đơn vị nộp hồ sơ gia hạn sớm trong lúc giấy phép kỳ hiện tại vẫn còn hiệu lực, bản ghi mới được lưu thành phiên bản kế tiếp (replaces_license_id) mà không ghi đè bản hiện hành, bảo đảm cơ sở vẫn hiển thị liên tục trên Danh bạ Cư dân cho tới ngày hết hạn của bản cũ.",
                        ],
                    ),
                ],
            },
        ],
        "table": {
            "headers": ["Mã nhóm / Cờ hoạt động", "Mã giấy tờ bắt buộc trên hệ thống", "Thẩm định Kỹ thuật MEP/PCCC", "Định mức thẻ nhân sự chuẩn"],
            "rows": [
                ["GYM (Phòng Gym / Fitness)", "BUSINESS_REGISTRATION + FIRE_SAFETY_DOSSIER (+ FIRE_ACCEPTANCE_DOC nếu cải tạo PCCC; + SPORTS_ELIGIBILITY_CERT nếu thuộc diện bắt buộc)", "Bắt buộc (tải sàn, giảm chấn, gió tươi)", "Tối đa 08 thẻ / 150 m2"],
                ["SUPERMARKET / FNB chế biến nhiệt", "BUSINESS_REGISTRATION + FOOD_SAFETY_CERT + FIRE_SAFETY_DOSSIER (+ FIRE_ACCEPTANCE_DOC nếu cải tạo)", "Bắt buộc (bẫy mỡ, hút khói, điện lạnh)", "Tối đa 10 thẻ / 150 m2"],
                ["SUPERMARKET / RETAIL đóng gói sẵn", "BUSINESS_REGISTRATION + FOOD_SAFETY_COMMITMENT + FIRE_SAFETY_DOSSIER", "Kiểm tra tải điện & luồng nhập hàng", "Tối đa 06 thẻ / 100 m2"],
                ["BEAUTY_SPA không xâm lấn", "BUSINESS_REGISTRATION + FIRE_SAFETY_DOSSIER", "Bắt buộc (cấp thoát nước, thông gió mùi)", "Tối đa 06 thẻ / 100 m2"],
                ["CLINIC / Thẩm mỹ xâm lấn / Nhà thuốc", "BUSINESS_REGISTRATION + (MEDICAL_PRACTICE_LICENSE + MEDICAL_WASTE_CONTRACT) hoặc PHARMACY_ELIGIBILITY_GPP + FIRE_SAFETY_DOSSIER", "Bắt buộc (điện y tế, luồng chất thải y tế)", "Tối đa 08 thẻ / 120 m2"],
                ["EDUCATION (Đào tạo / Ngoại ngữ / Mầm non)", "BUSINESS_REGISTRATION + EDUCATION_OPERATION_PERMIT (NĐ 125/2024/NĐ-CP) + FIRE_SAFETY_DOSSIER", "Bắt buộc (thoát nạn trẻ em, lan can)", "Tối đa 10 thẻ / 150 m2"],
            ],
        },
        "callout": "ĐIỀU KIỆN HIỂN THỊ TRÊN DANH BẠ CƯ DÂN // Chỉ khi toàn bộ giấy tờ bắt buộc của cơ sở đều ở trạng thái VERIFIED, chưa bị thu hồi, đã đến ngày bắt đầu hiệu lực (effective_from), chưa quá ngày hết hạn (expires_on) và tệp chứng từ không bị cách ly thì cơ sở mới được hiển thị trên Danh bạ & Gợi ý Tiện ích của Cư dân.",
        "refs": [
            "[QD-0412] Quy định đăng ký, cấp phép và vận hành cơ sở Gym/Fitness, Siêu thị, Spa, Thẩm mỹ và Y tế nội khu",
            "[SOP-0413] Quy trình tiếp nhận đăng ký trực tiếp, cấp mã mời Merchant và cấp phép hoạt động",
            "[SOP-0415] Quy trình cấp phát, gia hạn và thu hồi thẻ nhân sự cơ sở kinh doanh",
        ],
    },
    {
        "code": "SOP-0413",
        "type_label": "Quy trình chuẩn (Standard Operating Procedure)",
        "branch": BRANCH_1,
        "filename": "[SOP-0413] Quy_trinh_tiep_nhan_dang_ky_truc_tiep_cap_ma_moi_Merchant_tham_dinh_da_phong_ban_va_cap_phep_hoat_dong.docx",
        "banner_title": "QUY TRÌNH TIẾP NHẬN ĐĂNG KÝ TRỰC TIẾP, CẤP MÃ MỜI MERCHANT, THẨM ĐỊNH ĐA PHÒNG BAN VÀ CẤP PHÉP HOẠT ĐỘNG",
        "index_title": "Quy trình tiếp nhận đăng ký trực tiếp, cấp mã mời Merchant, thẩm định đa phòng ban và cấp phép hoạt động",
        "author_unit": "Phòng Kinh doanh & Khai thác Thương mại",
        "approver": "Giám đốc Vận hành (COO) / Giám đốc Ban Quản lý Khu đô thị",
        "audience": "Đơn vị kinh doanh (Merchant), Phòng Kinh doanh, Trưởng Kỹ thuật, Kế toán và Giám đốc Ban Quản lý",
        "legal_basis": (
            "Nghị định 168/2025/NĐ-CP & Nghị định 296/2026/NĐ-CP; Luật PCCC & CNCH 55/2024/QH15 & Nghị định 105/2025/NĐ-CP; "
            "Luật Nhà ở 27/2023/QH15 & Thông tư 05/2024/TT-BXD; ISO 41001:2018 (Điều 7.5, 8.1, 9.1, 10.1)."
        ),
        "purpose": "Chuẩn hóa luồng tiếp nhận tại quầy, cấp mã mời mở tài khoản 1 lần, thẩm định SoD, đổi đại diện/bên thuê và xử lý đình chỉ khi giấy phép hết hạn",
        "sections": [
            {
                "heading": "1. TIẾP NHẬN ĐĂNG KÝ TRỰC TIẾP TẠI QUẦY VÀ CẤP MÃ MỜI MỞ TÀI KHOẢN MERCHANT",
                "intro": "Mọi tài khoản Cổng Đơn vị kinh doanh (MerchantPortalView) chỉ được mở sau khi Phòng Kinh doanh đối chiếu trực tiếp hồ sơ mặt bằng và tư cách pháp lý tại văn phòng BQL.",
                "articles": [
                    (
                        "Điều 1. Trình tự tiếp nhận tại quầy, cấp lại mã mời và kích hoạt nguyên tử",
                        [
                            "Bước 1 (Đối chiếu tại quầy): Chủ hộ kinh doanh hoặc người đại diện pháp nhân xuất trình giấy tờ tùy thân, Giấy chứng nhận ĐKKD và hợp đồng thuê mặt bằng/văn bản chủ sở hữu Shophouse theo mẫu [FM-0404]. Khi gắn hợp đồng thuê (COMMERCIAL_LEASE), hệ thống kiểm tra khớp đồng thời cả mã mặt bằng (property_node_id) và mã số pháp lý của bên thuê (legal_reference).",
                            "Bước 2 (Phát hành Mã mời COUNTER): Chuyên viên Phòng Kinh doanh tạo hồ sơ cơ sở (BIZ-...) và phát hành Mã mời mở tài khoản 1 lần có thời hạn 72 giờ (lưu băm SHA-256 trên máy chủ). Nếu mất phiếu hoặc quá hạn khi chưa kích hoạt, Phòng Kinh doanh thực hiện thu hồi mã cũ và cấp lại mã mới theo thứ tự khóa chống xung đột chuẩn.",
                            "Bước 3 (Kích hoạt tài khoản): Chủ cơ sở mở màn hình Đăng nhập GreenCity, chọn mục Kích hoạt tài khoản kinh doanh, nhập Mã mời và đặt mật khẩu tối thiểu 12 ký tự; hệ thống kích hoạt tài khoản vai trò merchant và gắn tự động owner_account_id vào đúng hồ sơ cơ sở trong cùng một giao dịch cơ sở dữ liệu.",
                        ],
                    ),
                    (
                        "Điều 2. Phân biệt đổi người đại diện của cùng đơn vị và chuyển giao sang bên thuê mới",
                        [
                            "Khi cùng một doanh nghiệp/hộ kinh doanh (giữ nguyên mã số thuế và hợp đồng thuê hiện hành) thay đổi người đại diện quản lý tài khoản: Phòng Kinh doanh lập yêu cầu đổi người đại diện kèm biên bản xác nhận tại quầy trình Giám đốc BQL duyệt độc lập để thu hồi phiên tài khoản cũ và cấp mã mời cho người đại diện kế nhiệm của đơn vị đó.",
                            "Khi mặt bằng chuyển giao sang bên thuê mới (pháp nhân hoặc hộ kinh doanh khác): nghiêm cấm dùng thao tác đổi đại diện trên hồ sơ cũ; bắt buộc đóng hồ sơ cơ sở cũ (CLOSED), hoàn tất thanh lý công nợ hợp đồng cũ, lập hợp đồng thuê mới và tạo hồ sơ cơ sở mới để không làm lộ dữ liệu hợp đồng và sổ công nợ (CommercialLedger.contract_id) của bên thuê trước.",
                        ],
                    ),
                ],
            },
            {
                "heading": "2. THẨM ĐỊNH ĐA PHÒNG BAN, PHÊ DUYỆT ĐỘC LẬP (SOD) VÀ XỬ LÝ QUÁ HẠN GIẤY PHÉP",
                "intro": "Áp dụng nguyên tắc phân tách nhiệm vụ nghiêm ngặt và kiểm soát sự không phù hợp theo Điều 10.1 ISO 41001:2018.",
                "articles": [
                    (
                        "Điều 3. Thẩm định Thương mại, Kỹ thuật và Phê duyệt cấp phép vận hành",
                        [
                            "Sau khi đơn vị tải chứng từ lên kho chứng từ thương mại độc lập (commercial_documents) và chạy công cụ AI kiểm tra sơ bộ độ nét/thông tin giấy phép (hoặc kiểm tra thủ công khi AI ngoại tuyến), Phòng Kinh doanh xác minh từng giấy phép (VERIFY) và chuyển hồ sơ sang UNDER_REVIEW.",
                            "Đối với các hoạt động cần thẩm định kỹ thuật (Gym, Siêu thị, F&B, Spa, Phòng khám, Giáo dục), Trưởng Kỹ thuật tòa nhà thực hiện thẩm định MEP/PCCC (TECH_APPROVE). Cuối cùng, Giám đốc BQL (khác người lập và khác người thẩm định thương mại) phê duyệt độc lập (APPROVE) đưa cơ sở sang trạng thái ACTIVE.",
                        ],
                    ),
                    (
                        "Điều 4. Cơ chế ẩn danh bạ tức thời và Hàng đợi đình chỉ khi giấy phép hết hạn",
                        [
                            "Ngay khi bất kỳ giấy phép bắt buộc nào quá ngày hết hạn, bị thu hồi hoặc chứng từ bị cách ly, bộ lọc thời gian thực tự động ẩn cơ sở khỏi Danh bạ & Gợi ý Tiện ích của Cư dân ngay lập tức mà không chờ tác vụ nền.",
                            "Tác vụ quét hạn hằng ngày gom toàn bộ giấy phép quá hạn của cùng một cơ sở để sinh duy nhất 01 việc xử lý đình chỉ (commercial_compliance_tasks, SLA 24 giờ) trình Giám đốc BQL ra quyết định tạm đình chỉ (SUSPEND). Khi Giám đốc bấm duyệt đình chỉ, hệ thống đối chiếu lại hiệu lực trực tiếp để tránh đình chỉ nhầm nếu hồ sơ gia hạn hợp lệ vừa được xác minh.",
                        ],
                    ),
                ],
            },
        ],
        "table": {
            "headers": ["Bước quy trình", "Trạng thái hệ thống", "Bộ phận thực hiện", "Đầu ra & Kiểm soát SoD"],
            "rows": [
                ["1. Đăng ký tại quầy & Cấp mã mời", "DRAFT (INVITED)", "Phòng Kinh doanh", "Hồ sơ BIZ-... + Phiếu Mã mời COUNTER (hạn 72h)"],
                ["2. Kích hoạt & Nộp đủ giấy phép", "SUBMITTED", "Đơn vị kinh doanh (Merchant)", "Gắn owner_account_id nguyên tử + Chứng từ SHA-256"],
                ["3. Thẩm định Thương mại & Giấy phép", "UNDER_REVIEW / WAITING_INFO", "Phòng Kinh doanh", "Xác minh VERIFIED toàn bộ giấy phép cơ quan nhà nước"],
                ["4. Thẩm định Kỹ thuật MEP/PCCC", "TECH_APPROVED", "Trưởng Kỹ thuật", "Biên bản đạt tải sàn, cách âm, bẫy mỡ, PCCC nội khu"],
                ["5. Phê duyệt vận hành độc lập", "ACTIVE", "Giám đốc BQL", "approved_by_id độc lập + Mở hiển thị Danh bạ Cư dân"],
                ["6. Xử lý hết hạn & Khôi phục", "SUSPENDED -> ACTIVE", "Giám đốc BQL", "1 việc đình chỉ/cơ sở; khôi phục RESUME sau khi gia hạn VERIFIED"],
            ],
        },
        "callout": "NGUYÊN TẮC BẤT KIÊM NHIỆM (SEPARATION OF DUTIES) // Hệ thống tự động chặn thao tác phê duyệt kích hoạt (APPROVE) nếu tài khoản thực hiện trùng với người nộp hồ sơ hoặc người đã thẩm định thương mại, hoặc khi thiếu bất kỳ giấy phép bắt buộc nào theo phiên bản chính sách đang có hiệu lực tại ngày phê duyệt.",
        "refs": [
            "[QD-0412] Quy định đăng ký, cấp phép và vận hành cơ sở kinh doanh nội khu",
            "[PL-0404] Danh mục giấy phép pháp lý bắt buộc và chỉ tiêu kỹ thuật theo hoạt động",
            "[FM-0404] Phiếu đăng ký trực tiếp cơ sở kinh doanh và biên bản bàn giao mã mời",
        ],
    },
    {
        "code": "SOP-0414",
        "type_label": "Quy trình chuẩn (Standard Operating Procedure)",
        "branch": BRANCH_1,
        "filename": "[SOP-0414] Quy_trinh_tham_dinh_ky_thuat_MEP_PCCC_thi_cong_Fit_out_va_lap_dat_bang_hieu_co_so_kinh_doanh.docx",
        "banner_title": "QUY TRÌNH THẨM ĐỊNH KỸ THUẬT MEP, PCCC, THI CÔNG FIT-OUT VÀ LẮP ĐẶT BẢNG HIỆU CƠ SỞ KINH DOANH",
        "index_title": "Quy trình thẩm định kỹ thuật MEP, PCCC, thi công Fit-out và lắp đặt bảng hiệu cơ sở kinh doanh",
        "author_unit": "Phòng Kỹ thuật Tòa nhà phối hợp Phòng Kinh doanh & Phòng Kế toán",
        "approver": "Giám đốc Ban Quản lý Khu đô thị",
        "audience": "Đơn vị kinh doanh (Merchant), Nhà thầu thi công, Phòng Kinh doanh, Trưởng Kỹ thuật, Kế toán, An ninh và Vệ sinh",
        "legal_basis": (
            "Luật Xây dựng (sửa đổi); Luật PCCC & CNCH 55/2024/QH15 & Nghị định 105/2025/NĐ-CP; QCVN 06:2022/BXD (Sửa đổi 1:2023); "
            "Quy chuẩn biển hiệu [QD-0404]; Cẩm nang Fit-out [QD-0305]; ISO 41001:2018 (Điều 6.1, 8.1)."
        ),
        "purpose": "Kiểm soát an toàn kết cấu, MEP, PCCC, mỹ quan bảng hiệu, ký quỹ thi công và nghiệm thu hoàn cọc cho mặt bằng thương mại",
        "sections": [
            {
                "heading": "1. ĐĂNG KÝ HỒ SƠ FIT-OUT, CẢI TẠO VÀ BẢNG HIỆU THƯƠNG MẠI",
                "intro": "Mọi hoạt động thi công hoàn thiện nội thất (FITOUT), lắp đặt/thay đổi bảng hiệu (SIGNAGE), cải tạo nâng cấp (RENOVATION) hoặc tháo dỡ hoàn trả mặt bằng (DISMANTLE) đều phải được phê duyệt trước khi đưa vật tư và nhà thầu vào tòa nhà.",
                "articles": [
                    (
                        "Điều 1. Phân quyền thẩm định 04 bước và kiểm soát tiền cọc thi công",
                        [
                            "Bước 1 (Thẩm định thương mại & mỹ quan): Đơn vị kinh doanh nộp hồ sơ FIT-... kèm bản vẽ trên Cổng Merchant; Phòng Kinh doanh kiểm tra phạm vi thuê, nội dung/kích thước bảng hiệu mặt tiền theo [QD-0404] (COMMERCIAL_REVIEWED).",
                            "Bước 2 (Thẩm định kỹ thuật MEP & PCCC): Trưởng Kỹ thuật tòa nhà kiểm tra bản vẽ cấp thoát nước, phụ tải điện, đầu phun Sprinkler/đầu báo khói, vật liệu ngăn cháy và kết cấu giá đỡ bảng hiệu (TECH_APPROVED).",
                            "Bước 3 (Xác nhận tiền cọc thi công): Phòng Kế toán đối chiếu chứng từ nộp tiền ký quỹ thi công và bấm xác nhận đủ cọc (CONFIRM_DEPOSIT, deposit_paid_vnd >= deposit_required_vnd).",
                            "Bước 4 (Cấp phép khởi công độc lập): Chỉ sau khi đủ cả thẩm định thương mại, thẩm định kỹ thuật và xác nhận tiền cọc của Kế toán, Giám đốc BQL mới phê duyệt cho phép thi công (APPROVED).",
                        ],
                    ),
                    (
                        "Điều 2. Giám sát công trường, khung giờ khoan cắt và nghiệm thu hoàn cọc",
                        [
                            "Bộ phận An ninh tra cứu danh sách lịch thi công đã duyệt để kiểm soát công nhân nhà thầu ra vào cổng hàng hóa; các công việc gây tiếng ồn lớn (khoan bê tông, cắt gạch/kim loại) chỉ được thực hiện trong khung giờ 08:30–11:30 và 14:00–17:00 từ Thứ Hai đến Thứ Bảy.",
                            "Khi hoàn thành thi công, Trưởng Kỹ thuật kiểm tra hiện trường và xác nhận nghiệm thu kỹ thuật (COMPLETED); trên cơ sở đó Phòng Kế toán thực hiện hoàn trả tiền cọc hoặc khấu trừ chi phí khắc phục hư hỏng tài sản chung (DEPOSIT_SETTLED).",
                        ],
                    ),
                ],
            },
        ],
        "table": {
            "headers": ["Loại công việc", "Hồ sơ kỹ thuật bắt buộc", "Khung giờ thi công gây ồn", "Điều kiện hoàn trả tiền cọc"],
            "rows": [
                ["FITOUT (Hoàn thiện mới)", "Bản vẽ kiến trúc, điện 3 pha, cấp thoát nước, PCCC, bẫy mỡ/cách âm", "08:30–11:30 & 14:00–17:00 (T2–T7)", "Biên bản nghiệm thu MEP/PCCC đạt + Không hư hại khu chung"],
                ["SIGNAGE (Lắp đặt bảng hiệu)", "Phối cảnh kích thước, cao độ, kết cấu khung thép, nguồn LED chống nước", "08:30–11:30 & 14:00–17:00 (T2–T7)", "Đúng thiết kế duyệt [QD-0404], an toàn gió bão & điện"],
                ["RENOVATION (Cải tạo nâng cấp)", "Bản vẽ hạng mục thay đổi, biện pháp che chắn bụi & mùi sơn", "08:30–11:30 & 14:00–17:00 (T2–T7)", "Nghiệm thu hoàn công + Vệ sinh sạch hành lang/thang hàng"],
                ["DISMANTLE (Tháo dỡ hoàn trả)", "Phương án tháo dỡ, cô lập nguồn điện/nước, vận chuyển phế thải", "08:30–11:30 & 14:00–17:00 (T2–T7)", "Hoàn trả nguyên trạng mặt bằng gốc & chốt chỉ số đồng hồ"],
            ],
        },
        "callout": "ĐÌNH CHỈ THI CÔNG TỨC THỜI KHI VI PHẠM AN TOÀN CHÁY NỔ // Mọi hành vi hàn cắt kim loại không có giấy phép sinh nhiệt, che khuất đầu báo cháy/Sprinkler hoặc tự ý đục phá dầm cột chịu lực sẽ bị An ninh và Kỹ thuật lập biên bản dừng thi công ngay lập tức.",
        "refs": [
            "[QD-0305] Cẩm nang quy định thiết kế và thi công hoàn thiện (Fit-out Guide)",
            "[QD-0404] Quy chuẩn thiết kế mặt tiền, biển hiệu, mái hiên và ánh sáng Shophouse",
            "[QD-0405] Quy định vận hành khối F&B về xử lý mùi bếp và bẫy tách mỡ",
        ],
    },
    {
        "code": "FM-0404",
        "type_label": "Biểu mẫu vận hành (Operational Form)",
        "branch": BRANCH_1,
        "filename": "[FM-0404] Phieu_dang_ky_truc_tiep_co_so_kinh_doanh_bien_ban_ban_giao_ma_moi_va_danh_sach_nhan_su_cap_the.docx",
        "banner_title": "PHIẾU ĐĂNG KÝ TRỰC TIẾP CƠ SỞ KINH DOANH, BIÊN BẢN BÀN GIAO MÃ MỜI VÀ DANH SÁCH NHÂN SỰ CẤP THẺ",
        "index_title": "Phiếu đăng ký trực tiếp cơ sở kinh doanh, biên bản bàn giao mã mời và danh sách nhân sự cấp thẻ",
        "author_unit": "Phòng Kinh doanh & Khai thác Thương mại phối hợp Bộ phận An ninh",
        "approver": "Giám đốc Ban Quản lý Khu đô thị",
        "audience": "Đơn vị kinh doanh (Merchant), Chủ sở hữu Shophouse, Phòng Kinh doanh và Bộ phận An ninh",
        "legal_basis": (
            "Nghị định 168/2025/NĐ-CP & Nghị định 296/2026/NĐ-CP; Luật Bảo vệ dữ liệu cá nhân & quy định bảo mật định danh trên GreenCity; "
            "ISO 41001:2018 (Điều 4.2, 7.5, 8.1)."
        ),
        "purpose": "Biểu mẫu chuẩn sử dụng tại quầy Phòng Kinh doanh để tiếp nhận thông tin cơ sở, bàn giao Mã mời mở tài khoản 1 lần (COUNTER), ký cam kết vận hành và lập danh sách nhân sự cấp thẻ",
        "sections": [
            {
                "heading": "1. PHẦN A — THÔNG TIN ĐĂNG KÝ CƠ SỞ KINH DOANH VÀ ĐỐI CHIẾU TẠI QUẦY",
                "intro": "Biểu mẫu [FM-0404] được lập thành 02 bản tại quầy giao dịch Phòng Kinh doanh (01 bản lưu hồ sơ kiểm toán BQL, 01 bản số hóa đính kèm vào kho commercial_documents và trao cho đại diện đơn vị kinh doanh).",
                "articles": [
                    (
                        "Điều 1. Nội dung kê khai bắt buộc khi đăng ký trực tiếp",
                        [
                            "Thông tin mặt bằng & hợp đồng: Mã tòa nhà, Mã mặt bằng thương mại (property_node_id), diện tích sử dụng (m2), số Hợp đồng thuê mặt bằng hoặc giấy tờ chứng minh quyền sử dụng Shophouse.",
                            "Thông tin pháp nhân / hộ kinh doanh: Tên thương hiệu bảng hiệu (brand_name), tên đăng ký pháp lý (legal_name), mã số doanh nghiệp/mã số thuế hộ kinh doanh (tax_code), họ tên người đại diện, số điện thoại liên hệ khẩn cấp và email nhận thông báo.",
                            "Kê khai đặc điểm hoạt động thực tế (operation_profile): Có chế biến nhiệt/lửa trần hay chỉ bán đồ đóng gói sẵn; Spa chăm sóc thông thường hay có thủ thuật y tế xâm lấn/nhà thuốc; có máy tập gây rung chấn sàn; có cải tạo vách/hệ thống MEP-PCCC hay không.",
                        ],
                    ),
                ],
            },
            {
                "heading": "2. PHẦN B — BIÊN BẢN BÀN GIAO MÃ MỜI MỞ TÀI KHOẢN MERCHANT (COUNTER) VÀ CAM KẾT",
                "intro": "Xác nhận việc bàn giao thông tin kích hoạt tài khoản Cổng Đơn vị kinh doanh trực tiếp cho đúng người đại diện hợp pháp.",
                "articles": [
                    (
                        "Điều 2. Quy định bảo mật Mã mời kích hoạt một lần và danh sách nhân sự",
                        [
                            "Phiếu bàn giao ghi rõ: Mã hồ sơ cơ sở (BIZ-...), Tên đăng nhập dự kiến (username), Mã phiếu lời mời (invitation_id), Mã kích hoạt một lần (token chỉ in một lần khi phát hành, có hiệu lực trong 72 giờ) và hướng dẫn truy cập mục Kích hoạt tài khoản kinh doanh trên màn hình Đăng nhập GreenCity.",
                            "Khi kê khai danh sách nhân sự đề nghị cấp thẻ ra vào cửa hàng (MSC-...), hệ thống chỉ lưu số điện thoại đã che một phần (phone_masked) và mã băm định danh một chiều (identity_hash), tuyệt đối không lưu trữ bản thô số CCCD trên cơ sở dữ liệu trực tuyến.",
                        ],
                    ),
                ],
            },
        ],
        "table": {
            "headers": ["Mục biểu mẫu trong [FM-0404]", "Trường thông tin chính", "Người ký xác nhận", "Lưu trữ trên hệ thống"],
            "rows": [
                ["Mục I: Tờ khai cơ sở & hoạt động", "Mã mặt bằng, Pháp nhân/MST, Ngành nghề, Cờ operation_profile, Giờ mở cửa", "Đại diện Đơn vị kinh doanh", "Bản ghi commercial_businesses"],
                ["Mục II: Biên bản giao Mã mời COUNTER", "Username, Mã lời mời, Thời điểm hết hạn 72h, Số tham chiếu đối chiếu gốc", "Chuyên viên P. Kinh doanh & Đại diện Đơn vị", "account_invitations (kind='MERCHANT') + COUNTER_MEMO"],
                ["Mục III: Cam kết tuân thủ nội khu", "Cam kết PCCC, tiếng ồn, ATTP, rác thải, thực hiện đúng ưu đãi cư dân", "Đại diện Đơn vị kinh doanh", "Tệp PDF scan trong commercial_documents"],
                ["Mục IV: Danh sách nhân sự cấp thẻ", "Họ tên nhân viên, Vị trí, Khu vực ra vào, Thời hạn thẻ (trong hạn mức)", "Đại diện Đơn vị & Xét duyệt P. Kinh doanh", "commercial_staff_cards (MSC-...)"],
            ],
        },
        "callout": "TRÁCH NHIỆM BẢO MẬT MÃ MỜI TẠI QUẦY // Người đại diện nhận Mã mời trực tiếp có trách nhiệm tự kích hoạt và đổi mật khẩu riêng ngay trong vòng 72 giờ; không chuyển giao Mã mời cho bên thứ ba. Nếu phát hiện lộ mã trước khi kích hoạt, phải báo ngay cho Phòng Kinh doanh để thu hồi (REVOKE) và cấp lại mã mới.",
        "refs": [
            "[SOP-0413] Quy trình tiếp nhận đăng ký trực tiếp, cấp mã mời Merchant và cấp phép hoạt động",
            "[SOP-0415] Quy trình cấp phát, gia hạn, kiểm soát ra vào và thu hồi thẻ nhân sự cơ sở kinh doanh",
        ],
    },
    {
        "code": "SOP-0415",
        "type_label": "Quy trình chuẩn (Standard Operating Procedure)",
        "branch": BRANCH_2,
        "filename": "[SOP-0415] Quy_trinh_cap_phat_gia_han_kiem_soat_ra_vao_va_thu_hoi_the_nhan_su_co_so_kinh_doanh.docx",
        "banner_title": "QUY TRÌNH CẤP PHÁT, GIA HẠN, KIỂM SOÁT RA VÀO VÀ THU HỒI THẺ NHÂN SỰ CƠ SỞ KINH DOANH",
        "index_title": "Quy trình cấp phát, gia hạn, kiểm soát ra vào và thu hồi thẻ nhân sự cơ sở kinh doanh",
        "author_unit": "Phòng Kinh doanh phối hợp Bộ phận An ninh Khu đô thị",
        "approver": "Giám đốc Ban Quản lý Khu đô thị",
        "audience": "Đơn vị kinh doanh (Merchant), Phòng Kinh doanh, Bộ phận An ninh và Giám đốc Ban Quản lý",
        "legal_basis": (
            "Luật Nhà ở 27/2023/QH15 & Thông tư 05/2024/TT-BXD; Quy định kiểm soát an ninh ra vào nội khu [SOP-0701]; "
            "ISO 41001:2018 (Điều 8.1, 9.1)."
        ),
        "purpose": "Quản lý chặt chẽ hạn mức thẻ nhân sự cửa hàng, khu vực được phép đi lại, nhắc gia hạn 7 ngày và thu hồi tức thời khi nhân sự nghỉ việc",
        "sections": [
            {
                "heading": "1. CẤP PHÁT THEO HẠN MỨC MẶT BẰNG VÀ BẢO VỆ DỮ LIỆU CÁ NHÂN",
                "intro": "Thẻ nhân sự cửa hàng (mã hiệu MSC-...) chỉ cấp cho nhân viên làm việc tại các cơ sở kinh doanh đã được phê duyệt hoặc đang trong giai đoạn chuẩn bị vận hành hợp lệ.",
                "articles": [
                    (
                        "Điều 1. Kiểm soát hạn mức thẻ (max_staff_cards) và phạm vi phân vùng ra vào",
                        [
                            "Mỗi cơ sở kinh doanh có hạn mức số thẻ đang hoạt động tối đa (max_staff_cards) theo diện tích và loại hình tại [PL-0404]. Khi xét duyệt cấp mới hoặc khôi phục thẻ, máy chủ khóa bản ghi cơ sở (SELECT ... FOR UPDATE) để đảm bảo tổng số thẻ ACTIVE/SUSPENDED không vượt hạn mức; mọi ngoại lệ vượt hạn mức phải do Giám đốc BQL phê duyệt.",
                            "Thẻ nhân sự cửa hàng chỉ được phân quyền vào sảnh thương mại, khu vệ sinh khối đế, hầm gửi xe khu thương mại và sảnh xuất nhập hàng; nghiêm cấm sử dụng thẻ nhân sự cửa hàng để lên các tầng căn hộ cư dân (trừ trường hợp giao hàng được cư dân xác nhận theo quy trình khách thăm).",
                        ],
                    ),
                    (
                        "Điều 2. Kiểm tra tại chốt An ninh, nhắc hạn trước 7 ngày và thu hồi thẻ",
                        [
                            "Bộ phận An ninh sử dụng chức năng tra cứu thẻ nhân sự cửa hàng trên không gian làm việc để đối chiếu nhanh mã thẻ MSC-..., tên cơ sở, khu vực cho phép và thời hạn hiệu lực.",
                            "Hệ thống gửi thông báo nhắc gia hạn trước 7 ngày trước ngày hết hạn thẻ (valid_to) cho Đơn vị kinh doanh và Phòng Kinh doanh; quá ngày valid_to thẻ tự động chuyển sang EXPIRED. Khi nhân viên nghỉ việc, chủ cơ sở phải bấm báo khóa/thu hồi ngay trên Cổng Merchant trong vòng 24 giờ.",
                        ],
                    ),
                ],
            },
        ],
        "table": {
            "headers": ["Trạng thái thẻ MSC-...", "Ý nghĩa vận hành", "Thẩm quyền thực hiện", "Hiệu lực qua cổng kiểm soát"],
            "rows": [
                ["PENDING", "Chủ cơ sở vừa gửi đề nghị cấp thẻ mới", "Đơn vị kinh doanh (Merchant)", "Chưa được phép ra vào khu nội bộ"],
                ["ACTIVE", "Đã duyệt trong hạn mức & còn trong hạn valid_from..valid_to", "Phòng Kinh doanh / Giám đốc", "Cho phép ra vào đúng access_areas"],
                ["SUSPENDED", "Tạm khóa do mất thẻ hoặc cơ sở bị tạm đình chỉ", "Merchant / Phòng Kinh doanh / An ninh báo cáo", "Chặn qua cổng kiểm soát"],
                ["REVOKED / EXPIRED", "Thu hồi vĩnh viễn khi nghỉ việc hoặc quá ngày valid_to", "Phòng Kinh doanh / Giám đốc / Tác vụ tự động", "Chặn hoàn toàn & thu hồi phôi thẻ"],
            ],
        },
        "callout": "NGHIÊM CẤM CHO MƯỢN THẺ NHÂN SỰ CỬA HÀNG // Trường hợp An ninh phát hiện người ngoài sử dụng thẻ MSC-... của nhân viên cửa hàng để xâm nhập khu vực kỹ thuật hoặc tầng căn hộ, thẻ đó sẽ bị thu hồi vĩnh viễn và cơ sở kinh doanh chịu trách nhiệm liên đới theo nội quy an ninh.",
        "refs": [
            "[PL-0404] Danh mục giấy phép pháp lý bắt buộc và định mức thẻ nhân sự",
            "[SOP-0701] Quy trình kiểm soát khách thăm cư dân và khách vãng lai",
        ],
    },
    {
        "code": "QD-0413",
        "type_label": "Quy định / Nội quy (Regulation)",
        "branch": BRANCH_2,
        "filename": "[QD-0413] Quy_dinh_niem_yet_Danh_ba_Tien_ich_Thuong_mai_uu_dai_cu_dan_va_tiep_nhan_phan_anh_dich_vu.docx",
        "banner_title": "QUY ĐỊNH NIÊM YẾT DANH BẠ TIỆN ÍCH THƯƠNG MẠI, ƯU ĐÃI CƯ DÂN VÀ TIẾP NHẬN PHẢN ÁNH DỊCH VỤ",
        "index_title": "Quy định niêm yết Danh bạ Tiện ích thương mại, ưu đãi cư dân và tiếp nhận phản ánh dịch vụ",
        "author_unit": "Phòng Kinh doanh phối hợp Bộ phận Chăm sóc Khách hàng (CSKH)",
        "approver": "Giám đốc Ban Quản lý Khu đô thị",
        "audience": "Toàn thể Cư dân, Đơn vị kinh doanh (Merchant), Phòng Kinh doanh và Bộ phận CSKH",
        "legal_basis": (
            "Luật Bảo vệ quyền lợi người tiêu dùng 2023; Luật Nhà ở 27/2023/QH15 & Thông tư 05/2024/TT-BXD; "
            "ISO 41001:2018 (Điều 4.2, 8.1, 9.1)."
        ),
        "purpose": "Quy định tiêu chuẩn thông tin hiển thị trên mục Tiện ích đề xuất & Cửa hàng của Cổng Cư dân, bảo vệ dữ liệu riêng tư và kênh cư dân phản ánh dịch vụ",
        "sections": [
            {
                "heading": "1. NGUYÊN TẮC NIÊM YẾT MINH BẠCH TRÊN CỔNG CƯ DÂN VÀ GỢI Ý THEO NGỮ CẢNH",
                "intro": "Mục Tiện ích & Cửa hàng trên Cổng Cư dân giúp cư dân tra cứu nhanh các dịch vụ nội khu đã được BQL kiểm tra điều kiện vận hành an toàn.",
                "articles": [
                    (
                        "Điều 1. Điều kiện hiển thị tự động và bảo mật thông tin pháp lý riêng tư",
                        [
                            "Một cơ sở kinh doanh chỉ xuất hiện trên Danh bạ và dải Tiện ích đề xuất của Cư dân khi đồng thời thỏa mãn: trạng thái hoạt động ACTIVE, cờ hiển thị directory_visible bật, và toàn bộ giấy phép bắt buộc đang ở trạng thái VERIFIED, còn trong khoảng hiệu lực (effective_from..expires_on) với chứng từ không bị cách ly/thu hồi.",
                            "Danh bạ cư dân chỉ công bố thông tin phục vụ trải nghiệm dịch vụ gồm: tên thương hiệu, nhóm ngành, vị trí tòa/tầng, chỉ dẫn lối đi nội khu, lịch mở cửa 7 ngày, hotline liên hệ, chương trình ưu đãi cư dân (resident_perk) và danh sách nhóm giấy phép đã được BQL xác minh; tuyệt đối không hiển thị mã số thuế, tệp giấy phép gốc, hợp đồng thuê hay công nợ mặt bằng của đơn vị kinh doanh.",
                        ],
                    ),
                    (
                        "Điều 2. Cam kết thực hiện ưu đãi cư dân, dịch thuật đa ngôn ngữ và xử lý phản ánh",
                        [
                            "Nội dung mô tả dịch vụ và chương trình ưu đãi dành cho cư dân phải trung thực, ghi rõ điều kiện áp dụng và được Phòng Kinh doanh kiểm duyệt trước khi công bố; hệ thống hỗ trợ dịch tự động sang 07 ngôn ngữ (Việt, Anh, Hàn, Nhật, Trung, Nga, Pháp) với cơ chế bảo toàn nguyên vẹn số tiền, tỷ lệ phần trăm giảm giá, khung giờ mở cửa và mã định danh cơ sở.",
                            "Khi phát hiện cơ sở kinh doanh gây tiếng ồn quá giờ, lấn chiếm hành lang, mất vệ sinh hoặc từ chối áp dụng ưu đãi cư dân đã niêm yết, cư dân có thể bấm nút Phản ánh dịch vụ ngay trên thẻ chi tiết cửa hàng để tạo phiếu Yêu cầu dịch vụ gắn mã [BIZ-...] chuyển trực tiếp tới bộ phận CSKH và Phòng Kinh doanh xác minh xử lý.",
                        ],
                    ),
                ],
            },
        ],
        "table": {
            "headers": ["Nhóm thông tin trên Cổng Cư dân", "Quy tắc hiển thị & Cập nhật", "Cơ chế kiểm soát chất lượng"],
            "rows": [
                ["Dải Đề xuất cho căn hộ của bạn", "Ưu tiên cơ sở cùng tòa căn hộ đang chọn, khớp khung giờ mở cửa thực tế (GMT+7) và có ưu đãi cư dân", "Chỉ xếp hạng trên tập cơ sở đang đủ 100% giấy phép hiệu lực"],
                ["Trạng thái giờ mở cửa trực tiếp", "Hiển thị Đang mở cửa / Sắp đóng cửa (<= 30 phút) / Đang nghỉ theo lịch Thứ 2 – Chủ nhật", "Chủ cơ sở cập nhật trên Cổng Merchant, đồng bộ tức thời"],
                ["Chương trình Ưu đãi cư dân", "Ghi rõ mức giảm giá/quà tặng khi xuất trình Thẻ cư dân hoặc App GreenCity", "Phòng Kinh doanh kiểm duyệt; hỗ trợ dịch 07 ngôn ngữ chuẩn số liệu"],
                ["Kênh Phản ánh gắn mã [BIZ-...]", "Tạo Yêu cầu dịch vụ liên kết trực tiếp mã cơ sở bị phản ánh", "CSKH tiếp nhận theo SLA & Phòng Kinh doanh kiểm tra khắc phục"],
            ],
        },
        "callout": "TỰ ĐỘNG GỠ HIỂN THỊ TỨC THỜI KHI MẤT ĐIỀU KIỆN TUÂN THỦ // Ngay tại thời điểm 00:00 sau ngày hết hạn của bất kỳ giấy phép bắt buộc nào chưa có bản gia hạn VERIFIED nối tiếp, cơ sở tự động ngừng xuất hiện trên Danh bạ và huy hiệu xác minh của cư dân cho tới khi hoàn tất gia hạn hợp lệ.",
        "refs": [
            "[QD-0412] Quy định đăng ký, cấp phép và vận hành cơ sở kinh doanh nội khu",
            "[SOP-0416] Quy trình tiếp nhận đề xuất mở tiện ích, bình chọn nhu cầu cư dân và quy hoạch ngành hàng",
            "[PL-0301] Ma trận phân loại sự cố và quản trị SLA tiếp nhận phản ánh cư dân",
        ],
    },
    {
        "code": "SOP-0416",
        "type_label": "Quy trình chuẩn (Standard Operating Procedure)",
        "branch": BRANCH_2,
        "filename": "[SOP-0416] Quy_trinh_tiep_nhan_de_xuat_mo_tien_ich_binh_chon_nhu_cau_cu_dan_va_quy_hoach_nganh_hang.docx",
        "banner_title": "QUY TRÌNH TIẾP NHẬN ĐỀ XUẤT MỞ TIỆN ÍCH, BÌNH CHỌN NHU CẦU CƯ DÂN VÀ QUY HOẠCH NGÀNH HÀNG",
        "index_title": "Quy trình tiếp nhận đề xuất mở tiện ích, bình chọn nhu cầu cư dân và quy hoạch ngành hàng",
        "author_unit": "Phòng Kinh doanh & Khai thác Thương mại phối hợp Bộ phận CSKH",
        "approver": "Giám đốc Vận hành (COO) / Giám đốc Ban Quản lý Khu đô thị",
        "audience": "Toàn thể Cư dân, Chủ sở hữu căn hộ, Người thuê căn hộ, Phòng Kinh doanh, CSKH và Ban Giám đốc",
        "legal_basis": (
            "Luật Nhà ở 27/2023/QH15 & Thông tư 05/2024/TT-BXD; Tiêu chuẩn ISO 41001:2018 (Điều 4.2 Nhu cầu các bên liên quan & Điều 10.2 Cải tiến liên tục)."
        ),
        "purpose": "Thiết lập kênh chính thức để cư dân đề xuất mở thêm tiện ích còn thiếu tại tòa nhà, bình chọn công bằng 1 căn hộ = 1 phiếu và chuyển hóa thành kế hoạch mời khách thuê",
        "sections": [
            {
                "heading": "1. QUY TẮC GỬI ĐỀ XUẤT VÀ BÌNH CHỌN ĐỒNG THUẬN THEO HỘ CĂN HỘ",
                "intro": "Quy trình này giúp Phòng Kinh doanh nắm bắt chính xác khoảng trống tiện ích (Tenant Mix Gap) tại từng tòa nhà dựa trên dữ liệu thực tế của các hộ gia đình đang sinh sống.",
                "articles": [
                    (
                        "Điều 1. Đối tượng có quyền đề xuất, nguyên tắc 01 Căn hộ = 01 Phiếu và kiểm tra tòa nhà",
                        [
                            "Chủ sở hữu căn hộ (owner), Người thuê căn hộ chính thức đang trong thời hạn cư trú (tenant không bị giới hạn quyền) và Người được ủy quyền hợp lệ có quyền đại diện căn hộ gửi đề xuất mở tiện ích mới hoặc bấm ủng hộ trên Cổng Cư dân.",
                            "Mỗi đề xuất mới khi khởi tạo sẽ ghi nhận đồng thời bản ghi đề xuất (PROP-...) và lá phiếu ủng hộ đầu tiên của chính căn hộ khởi xướng trong cùng một giao dịch; tổng số hộ ủng hộ luôn được tính trực tiếp từ bảng phiếu (commercial_amenity_votes) với ràng buộc duy nhất một căn hộ chỉ tính tối đa 01 phiếu cho mỗi đề xuất.",
                            "Đối với đề xuất gắn riêng cho một tòa nhà cụ thể, chỉ các căn hộ thuộc đúng tòa nhà đó mới được gửi đề xuất hoặc bỏ phiếu ủng hộ; trước khi tạo mới, công cụ AI tự động gợi ý các đề xuất tương tự đang mở cùng tòa để cư dân gộp phiếu ủng hộ thay vì tạo trùng lặp.",
                        ],
                    ),
                    (
                        "Điều 2. Mốc khảo sát 20 căn hộ, tổng hợp ẩn danh và vòng đời phản hồi cho cư dân",
                        [
                            "Trên giao diện Cổng Cư dân hiển thị minh bạch số lượng theo mẫu: 'X căn hộ ủng hộ, mốc khảo sát 20 căn hộ'. Khi đề xuất đạt hoặc vượt mốc khảo sát (mặc định 20 căn hộ ủng hộ tại tòa, hoặc theo ngưỡng cấu hình của tòa), Phòng Kinh doanh đưa vào danh sách khảo sát mặt bằng trống trong vòng 10 ngày làm việc (chuyển trạng thái sang UNDER_STUDY).",
                            "Công cụ AI tổng hợp nhu cầu cho Ban Quản lý chỉ kích hoạt tóm tắt chủ đề khi có tối thiểu từ 03 đề xuất trở lên (MIN_PROPOSALS = 3) và chỉ xuất các nhãn nhu cầu chuẩn hóa, tuyệt đối không trích dẫn nguyên văn câu chữ cá nhân hay thông tin định danh của cư dân.",
                            "Khi tìm được mặt bằng phù hợp và phát hành hồ sơ mời thuê, đề xuất chuyển sang LEASING_OPEN; ngay khi cơ sở kinh doanh mới hoàn tất cấp phép đi vào hoạt động (ACTIVE), Phòng Kinh doanh chuyển đề xuất sang FULFILLED và gắn liên kết trực tiếp tới trang cửa hàng mới để thông báo cho các căn hộ đã ủng hộ.",
                        ],
                    ),
                ],
            },
        ],
        "table": {
            "headers": ["Trạng thái đề xuất PROP-...", "Ý nghĩa trên Cổng Cư dân", "Trách nhiệm xử lý", "SLA / Điều kiện chuyển bước"],
            "rows": [
                ["OPEN (Đang lấy ý kiến)", "Nhận phiếu ủng hộ theo từng căn hộ; cho phép rút phiếu khi còn OPEN", "Cư dân các căn hộ cùng tòa/khu", "Đạt mốc khảo sát chuẩn 20 căn hộ ủng hộ"],
                ["UNDER_STUDY (Đang khảo sát)", "Phòng Kinh doanh rà soát quỹ mặt bằng COMMERCIAL_SPACE & hạ tầng MEP", "Phòng Kinh doanh & Kỹ thuật", "Phản hồi sơ bộ trên hệ thống trong 10 ngày làm việc"],
                ["LEASING_OPEN (Đang mời thuê)", "Đang tiếp xúc, chào thuê các thương hiệu/hộ kinh doanh phù hợp", "Phòng Kinh doanh", "Cập nhật tiến độ định kỳ hằng quý"],
                ["FULFILLED (Đã khai trương)", "Tiện ích đã mở cửa phục vụ; hiển thị nút Xem cửa hàng mới mở", "Phòng Kinh doanh", "Gắn trực tiếp fulfilled_business_id đang ACTIVE"],
                ["ARCHIVED (Lưu trữ / Đã gộp)", "Gộp vào đề xuất trùng hoặc tòa nhà không đủ điều kiện kỹ thuật MEP", "Phòng Kinh doanh", "Bắt buộc ghi rõ lý do phản hồi minh bạch cho cư dân"],
            ],
        },
        "callout": "CÔNG BẰNG DỮ LIỆU KHẢO SÁT CỘNG ĐỒNG // Nhiều tài khoản thành viên trong cùng một căn hộ vẫn xem được tiến độ đề xuất nhưng hệ thống khóa theo mã căn hộ (unit_id) để một hộ gia đình chỉ tương ứng một lá phiếu nhu cầu thực chất.",
        "refs": [
            "[QD-0403] Quy định danh mục ngành nghề kinh doanh được phép, hạn chế và nghiêm cấm",
            "[QD-0413] Quy định niêm yết Danh bạ Tiện ích thương mại và ưu đãi cư dân",
            "[BC-0402] Báo cáo tổng hợp hiện trạng cơ sở kinh doanh và nhu cầu tiện ích cư dân",
        ],
    },
    {
        "code": "CL-0403",
        "type_label": "Bảng kiểm tra nội bộ (Internal Checklist)",
        "branch": BRANCH_2,
        "filename": "[CL-0403] Bang_kiem_tra_dinh_ky_tuan_thu_giay_phep_PCCC_ATTP_tieng_on_va_the_nhan_su_co_so_kinh_doanh.docx",
        "banner_title": "BẢNG KIỂM TRA ĐỊNH KỲ TUÂN THỦ GIẤY PHẾP, PCCC, ATTP, TIẾNG ỒN VÀ THẺ NHÂN SỰ CƠ SỞ KINH DOANH",
        "index_title": "Bảng kiểm tra định kỳ tuân thủ giấy phép, PCCC, ATTP, tiếng ồn và thẻ nhân sự cơ sở kinh doanh",
        "author_unit": "Tổ Kiểm tra Liên ngành Nội khu (Kinh doanh – Kỹ thuật – An ninh – Vệ sinh)",
        "approver": "Giám đốc Ban Quản lý Khu đô thị",
        "audience": "Tài liệu lưu hành nội bộ BQL: Phòng Kinh doanh, Trưởng Kỹ thuật, Bộ phận An ninh và Bộ phận Vệ sinh môi trường",
        "legal_basis": (
            "Luật PCCC & CNCH 55/2024/QH15 & Nghị định 105/2025/NĐ-CP; Nghị định 15/2018/NĐ-CP; Thông tư 20/2021/TT-BYT; "
            "ISO 41001:2018 (Điều 9.1, 9.2, 10.1)."
        ),
        "purpose": "Bảng kiểm chuẩn hóa dành riêng cho đoàn kiểm tra nội bộ BQL đánh giá định kỳ hằng tháng/đột xuất tại hiện trường các cơ sở kinh doanh",
        "sections": [
            {
                "heading": "1. HƯỚNG DẪN SỬ DỤNG BẢNG KIỂM LIÊN NGÀNH NỘI BỘ",
                "intro": "Tài liệu [CL-0403] chỉ lưu hành nội bộ cho nhân sự Ban Quản lý khi đi kiểm tra định kỳ hằng tháng hoặc kiểm tra đột xuất theo phản ánh của cư dân.",
                "articles": [
                    (
                        "Điều 1. Phương pháp chấm điểm tuân thủ và kích hoạt hành động khắc phục",
                        [
                            "Đoàn kiểm tra đối chiếu trực tiếp tại mặt bằng theo 05 nhóm tiêu chí: Hồ sơ giấy phép còn hạn trên hệ thống, An toàn PCCC & lối thoát nạn, Vệ sinh ATTP/chất thải y tế/bẫy tách mỡ, Độ ồn & lấn chiếm mặt tiền, và Thẻ nhân sự cửa hàng MSC-... đang làm việc thực tế.",
                            "Trường hợp phát hiện lỗi nghiêm trọng (giấy phép bắt buộc hết hạn thực tế, khóa lối thoát hiểm, rò rỉ khí đốt, xả rác thải y tế sai quy định), đoàn kiểm tra lập biên bản hiện trường và tạo ngay việc đề xuất đình chỉ trên hàng đợi tuân thủ để Giám đốc BQL xem xét quyết định SUSPEND.",
                        ],
                    ),
                ],
            },
        ],
        "table": {
            "headers": ["Nhóm hạng mục kiểm tra", "Nội dung đối chiếu tại hiện trường", "Chuyên viên phụ trách", "Mức xử lý khi không đạt"],
            "rows": [
                ["1. Pháp lý & Ngành nghề", "Hoạt động đúng operation_profile đăng ký; không phát sinh dịch vụ xâm lấn/chế biến nhiệt trái phép", "Phòng Kinh doanh", "Lập biên bản yêu cầu khắc phục 48h hoặc trình Giám đốc đình chỉ"],
                ["2. PCCC & CNCH cơ sở", "Bình chữa cháy còn áp suất, đầu báo cháy/Sprinkler không bị che chắn, lối thoát nạn thông thoáng >= 1,2m", "Kỹ thuật & An ninh", "Yêu cầu khắc phục tại chỗ; tái phạm chuyển cảnh báo đỏ"],
                ["3. ATTP, Bẫy mỡ & Rác y tế", "Sổ vệ sinh bẫy tách mỡ định kỳ (F&B), nhiệt độ tủ bảo quản (Siêu thị/Nhà thuốc), thùng rác y tế chuyên dụng", "Kỹ thuật & Vệ sinh", "Khắc phục trong 24h; tạm khóa cấp nước thương mại nếu tắc trục thoát"],
                ["4. Tiếng ồn & Bảng hiệu", "Độ ồn <= 55 dBA, đèn bảng hiệu tắt đúng giờ, không bày bàn ghế/biển vẫy ra đường dạo nội khu", "Kinh doanh & An ninh", "Nhắc nhở lần 1; lập biên bản vi phạm nội quy từ lần 2"],
                ["5. Nhân sự & Thẻ MSC-...", "100% nhân viên đang làm việc đeo thẻ MSC-... còn hạn ACTIVE đúng danh sách trên hệ thống", "Bộ phận An ninh", "Thu giữ thẻ hết hạn/cho mượn và khóa thẻ trên hệ thống"],
            ],
        },
        "callout": "LƯU HÀNH NỘI BỘ BAN QUẢN LÝ // Bảng kiểm [CL-0403] là hồ sơ nghiệp vụ kiểm soát nội bộ của BQL Khu đô thị; kết quả kiểm tra được đính kèm vào nhật ký kiểm toán cơ sở kinh doanh.",
        "refs": [
            "[CL-0401] Bảng kiểm tra tuân thu vận hành Shophouse và khối đế thương mại",
            "[SOP-0405] Quy trình kiểm tra định kỳ và xử lý vi phạm của Shophouse, gian hàng",
            "[SOP-0413] Quy trình thẩm định đa phòng ban và xử lý đình chỉ cơ sở kinh doanh",
        ],
    },
    {
        "code": "BC-0402",
        "type_label": "Báo cáo quản trị nội bộ (Management Report)",
        "branch": BRANCH_2,
        "filename": "[BC-0402] Bao_cao_tong_hop_hien_trang_co_so_kinh_doanh_han_giay_phep_va_nhu_cau_tien_ich_cu_dan.docx",
        "banner_title": "BÁO CÁO TỔNG HỢP HIỆN TRẠNG CƠ SỞ KINH DOANH, HẠN GIẤY PHÉP VÀ NHU CẦU TIỆN ÍCH CƯ DÂN",
        "index_title": "Báo cáo tổng hợp hiện trạng cơ sở kinh doanh, hạn giấy phép và nhu cầu tiện ích cư dân",
        "author_unit": "Phòng Kinh doanh & Khai thác Thương mại phối hợp Phòng Kế toán",
        "approver": "Giám đốc Vận hành (COO) / Ban Giám đốc",
        "audience": "Tài liệu quản trị nội bộ: Ban Giám đốc, Trưởng Phòng Kinh doanh và Kế toán trưởng",
        "legal_basis": (
            "Quy chế báo cáo quản trị vận hành Khu đô thị; Tiêu chuẩn ISO 41001:2018 (Điều 9.1 Phân tích đánh giá, Điều 9.3 Xem xét của lãnh đạo & Điều 10.2 Cải tiến liên tục)."
        ),
        "purpose": "Mẫu báo cáo định kỳ hằng tháng đánh giá tỷ lệ lấp đầy mặt bằng, kỷ luật gia hạn giấy phép, thu hồi công nợ thương mại và đề xuất điều chỉnh quy hoạch ngành hàng",
        "sections": [
            {
                "heading": "1. CẤU TRÚC CHỈ SỐ BÁO CÁO ĐIỀU HÀNH KHAI THÁC THƯƠNG MẠI HẰNG THÁNG",
                "intro": "Báo cáo [BC-0402] được chốt số liệu vào ngày 05 hằng tháng từ dữ liệu thực trên phân hệ Kinh doanh & Mặt bằng trình Ban Giám đốc xem xét.",
                "articles": [
                    (
                        "Điều 1. Bốn nhóm chỉ số quản trị cốt lõi (KPIs) và cải tiến liên tục",
                        [
                            "Nhóm 1 — Công suất khai thác mặt bằng & cơ cấu ngành hàng: Tổng số mặt bằng COMMERCIAL_SPACE, tỷ lệ lấp đầy (%), phân bổ số cơ sở ACTIVE theo 08 nhóm ngành tại từng tòa nhà.",
                            "Nhóm 2 — Tuân thủ pháp lý & an toàn kỹ thuật: Số giấy phép sắp hết hạn trong 30 ngày / 7 ngày tới, số việc xử lý đình chỉ phát sinh trong kỳ (commercial_compliance_tasks), tỷ lệ hồ sơ hoàn thành gia hạn đúng hạn trước ngày hết hiệu lực.",
                            "Nhóm 3 — Tài chính hợp đồng & cọc thi công: Tổng phải thu, thực thu, công nợ quá hạn trên sổ công nợ thương mại (CommercialLedger.contract_id) và tình hình thu/hoàn trả tiền cọc các hồ sơ Fit-out.",
                            "Nhóm 4 — Phân tích nhu cầu cư dân & đề xuất cải tiến (Điều 10.2 ISO 41001:2018): Danh sách các đề xuất mở tiện ích vượt mốc khảo sát 20 căn hộ/tòa kèm bản tổng hợp khoảng trống tiện ích bảo toàn riêng tư để trình duyệt phương án mời thầu hoặc cập nhật phiên bản chính sách ngành kỳ tới.",
                        ],
                    ),
                ],
            },
        ],
        "table": {
            "headers": ["Chỉ tiêu báo cáo tháng", "Nguồn trích xuất trên hệ thống", "Ngưỡng mục tiêu KPI", "Hành động điều hành khi lệch ngưỡng"],
            "rows": [
                ["Tỷ lệ cơ sở ACTIVE đủ giấy phép còn hạn", "commercial_businesses & commercial_business_licenses", "100% cơ sở đang hiển thị danh bạ", "Đôn đốc từ mốc 30 ngày; đình chỉ kịp thời trong 24h nếu quá hạn"],
                ["Thời gian trung bình thẩm định hồ sơ mới", "commercial_business_events (SUBMITTED -> ACTIVE)", "<= 05 ngày làm việc (đủ hồ sơ)", "Rà soát điểm nghẽn phối hợp giữa Kinh doanh và Kỹ thuật"],
                ["Tỷ lệ thu đúng hạn công nợ mặt bằng", "commercial_ledgers (contract_id)", ">= 98% trong kỳ thanh toán", "Kế toán & Kinh doanh phát hành thông báo nhắc nợ hợp đồng"],
                ["Tỷ lệ phản hồi đề xuất đạt mốc khảo sát", "commercial_amenity_proposals (>= 20 hộ ủng hộ)", "100% phản hồi trong 10 ngày làm việc", "Khảo sát quỹ mặt bằng trống và mở mời thuê ngành hàng thiếu hụt"],
            ],
        },
        "callout": "BẢO MẬT SỐ LIỆU QUẢN TRỊ NỘI BỘ // Báo cáo [BC-0402] chứa chỉ tiêu doanh thu khai thác thương mại và đánh giá tuân thủ nội bộ, chỉ phân quyền cho Ban Giám đốc và các bộ phận quản lý được chỉ định.",
        "refs": [
            "[BC-0401] Báo cáo công suất sử dụng bãi xe, danh sách Waitlist và doanh thu tháng",
            "[SOP-0413] Quy trình thẩm định đa phòng ban và giám sát hiệu lực giấy phép",
            "[SOP-0416] Quy trình tiếp nhận đề xuất mở tiện ích và quy hoạch ngành hàng",
        ],
    },
]


def _set_cell_text_keep_style(cell, new_text: str) -> None:
    if not cell.paragraphs:
        cell.text = new_text
        return
    p0 = cell.paragraphs[0]
    for extra_p in cell.paragraphs[1:]:
        extra_p._element.getparent().remove(extra_p._element)
    if p0.runs:
        p0.runs[0].text = new_text
        for extra_r in p0.runs[1:]:
            extra_r.text = ""
    else:
        p0.text = new_text


def _set_merged_row_value(row, label: str, value: str) -> None:
    seen: list[Any] = []
    seen_ids: set[int] = set()
    for cell in row.cells:
        cid = id(cell._tc)
        if cid not in seen_ids:
            seen_ids.add(cid)
            seen.append(cell)
    if len(seen) >= 2:
        _set_cell_text_keep_style(seen[0], label)
        for c in seen[1:]:
            _set_cell_text_keep_style(c, value)


def _clone_paragraph_with_text(doc: Document, proto_p, text: str) -> OxmlElement:
    new_el = copy.deepcopy(proto_p._element)
    from docx.text.paragraph import Paragraph

    p = Paragraph(new_el, doc)
    if p.runs:
        p.runs[0].text = text
        for r in p.runs[1:]:
            r.text = ""
    else:
        p.text = text
    return new_el


def _build_domain_table_element(doc: Document, proto_tbl, headers: list[str], rows: list[list[str]]) -> OxmlElement:
    tbl_el = copy.deepcopy(proto_tbl._element)
    from docx.table import Table

    tbl = Table(tbl_el, doc)
    # Adjust column count if needed (proto_tbl in QD-0403 has 4 columns; remove trailing gridCol + tc)
    target_cols = len(headers)
    tbl_grid = tbl._tbl.tblGrid
    if tbl_grid is not None:
        while len(tbl_grid.gridCol_lst) > target_cols:
            tbl_grid.remove(tbl_grid.gridCol_lst[-1])
    for tr in tbl._tbl.tr_lst:
        while len(tr.tc_lst) > target_cols:
            tr.remove(tr.tc_lst[-1])

    for ci, h_text in enumerate(headers):
        _set_cell_text_keep_style(tbl.rows[0].cells[ci], h_text)

    template_data_tr = copy.deepcopy(tbl.rows[1]._tr)
    for existing_row in list(tbl.rows[1:]):
        tbl._tbl.remove(existing_row._tr)

    for row_vals in rows:
        new_tr = copy.deepcopy(template_data_tr)
        tbl._tbl.append(new_tr)
        added_row = tbl.rows[-1]
        for ci, val in enumerate(row_vals):
            _set_cell_text_keep_style(added_row.cells[ci], val)
    return tbl_el


def generate_single_doc(spec: dict[str, Any]) -> Path:
    doc = Document(str(TEMPLATE_DOCX))
    # Template paragraphs in [QD-0403]:
    # P2: "1. NGUYÊN TẮC..." (uppercase section heading)
    # P3: intro normal paragraph
    # P4: "Điều 1. ..." (article heading)
    # P8: "▪  ..." (bullet item)
    # P12: "TÀI LIỆU VIỆN DẪN VÀ LIÊN QUAN TRONG HỆ THỐNG"
    # P19: "Ngày ...... tháng ...... năm 20......"
    proto_sec = doc.paragraphs[2]
    proto_intro = doc.paragraphs[3]
    proto_art = doc.paragraphs[4]
    proto_bullet = doc.paragraphs[8]
    proto_bib = doc.paragraphs[12]
    proto_date = doc.paragraphs[19]

    t0_el = copy.deepcopy(doc.tables[0]._element)
    t1_el = copy.deepcopy(doc.tables[1]._element)
    proto_domain_tbl = doc.tables[2]
    t3_callout_el = copy.deepcopy(doc.tables[3]._element)
    t4_sig_el = copy.deepcopy(doc.tables[4]._element)

    from docx.table import Table

    # Update Banner Table 0
    t0 = Table(t0_el, doc)
    b_paras = t0.rows[0].cells[0].paragraphs
    if len(b_paras) >= 3:
        if b_paras[1].runs:
            b_paras[1].runs[0].text = spec["banner_title"]
            for r in b_paras[1].runs[1:]:
                r.text = ""
        meta_line = f"Mã hiệu: [{spec['code']}]   |   Phân loại: {spec['type_label']}   |   Phiên bản: 1.0"
        if b_paras[2].runs:
            b_paras[2].runs[0].text = meta_line
            for r in b_paras[2].runs[1:]:
                r.text = ""

    # Update Control Metadata Table 1
    t1 = Table(t1_el, doc)
    _set_cell_text_keep_style(t1.rows[0].cells[1], f"[{spec['code']}]")
    _set_cell_text_keep_style(t1.rows[0].cells[3], "v1.0 — Áp dụng chính thức")
    _set_cell_text_keep_style(t1.rows[1].cells[1], "Nhóm 04: Kinh doanh, Bán hàng & Khai thác Thương mại")
    _set_cell_text_keep_style(t1.rows[1].cells[3], spec["branch"].replace("/", " > "))
    _set_cell_text_keep_style(t1.rows[2].cells[1], spec["author_unit"])
    _set_cell_text_keep_style(t1.rows[2].cells[3], spec["approver"])
    _set_cell_text_keep_style(t1.rows[3].cells[1], spec["audience"])
    _set_cell_text_keep_style(t1.rows[3].cells[3], "Khu đô thị Phức hợp (Cao tầng, Thấp tầng, Shophouse)")
    _set_merged_row_value(t1.rows[4], "Căn cứ pháp lý & Tiêu chuẩn", spec["legal_basis"])
    _set_merged_row_value(t1.rows[5], "Mục đích sử dụng", spec["purpose"])

    # Update Callout Table 3
    t3 = Table(t3_callout_el, doc)
    callout_parts = spec["callout"].split(" // ", 1)
    c_paras = t3.rows[0].cells[0].paragraphs
    if len(c_paras) >= 2 and len(callout_parts) == 2:
        if c_paras[0].runs:
            c_paras[0].runs[0].text = callout_parts[0]
            for r in c_paras[0].runs[1:]:
                r.text = ""
        if c_paras[1].runs:
            c_paras[1].runs[0].text = callout_parts[1]
            for r in c_paras[1].runs[1:]:
                r.text = ""
    else:
        _set_cell_text_keep_style(t3.rows[0].cells[0], spec["callout"].replace(" // ", "\n"))

    domain_tbl_el = _build_domain_table_element(
        doc,
        proto_domain_tbl,
        spec["table"]["headers"],
        spec["table"]["rows"],
    )

    # Rebuild body cleanly preserving sectPr
    body = doc.element.body
    sect_pr = body.sectPr
    for child in list(body):
        if child is not sect_pr:
            body.remove(child)

    def append(el: OxmlElement) -> None:
        if sect_pr is not None:
            sect_pr.addprevious(el)
        else:
            body.append(el)

    append(t0_el)
    append(t1_el)
    for s_idx, sec in enumerate(spec["sections"]):
        append(_clone_paragraph_with_text(doc, proto_sec, sec["heading"]))
        append(_clone_paragraph_with_text(doc, proto_intro, sec["intro"]))
        for art_title, bullets in sec["articles"]:
            append(_clone_paragraph_with_text(doc, proto_art, art_title))
            for b_text in bullets:
                append(_clone_paragraph_with_text(doc, proto_bullet, f"▪  {b_text}"))
        if s_idx == 0:
            append(domain_tbl_el)

    append(t3_callout_el)
    append(_clone_paragraph_with_text(doc, proto_bib, "TÀI LIỆU VIỆN DẪN VÀ LIÊN QUAN TRONG HỆ THỐNG"))
    for ref_line in spec["refs"]:
        append(_clone_paragraph_with_text(doc, proto_bullet, f"▪  {ref_line}"))
    append(_clone_paragraph_with_text(doc, proto_date, "Ngày ...... tháng ...... năm 20......"))
    append(t4_sig_el)

    out_path = DOMAIN_04_DIR / spec["branch"] / spec["filename"]
    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out_path))
    return out_path


def sync_master_index() -> None:
    idx_doc = Document(str(INDEX_DOCX))
    # 1. Update summary paragraph count (366 -> 376 domain files; total with INDEX-0000 = 377)
    for p in idx_doc.paragraphs:
        if "366 tài liệu" in p.text:
            new_text = p.text.replace("366 tài liệu", "376 tài liệu")
            if p.runs:
                p.runs[0].text = new_text
                for r in p.runs[1:]:
                    r.text = ""
            else:
                p.text = new_text
        if "NHÓM 04: KINH DOANH, BÁN HÀNG & KHAI THÁC THƯƠNG MẠI (35 TÀI LIỆU)" in p.text:
            new_head = p.text.replace("(35 TÀI LIỆU)", "(45 TÀI LIỆU)")
            if p.runs:
                p.runs[0].text = new_head
                for r in p.runs[1:]:
                    r.text = ""
            else:
                p.text = new_head

    # 2. Update Table 2 (Domain counts summary table)
    t2 = idx_doc.tables[2]
    for row in t2.rows[1:]:
        code_cell = row.cells[0].text.strip()
        if code_cell == "04":
            _set_cell_text_keep_style(row.cells[3], "45")
        elif "TỔNG" in code_cell.upper() or "TỔNG" in row.cells[1].text.upper():
            cur = row.cells[3].text.strip()
            if "366" in cur:
                _set_cell_text_keep_style(row.cells[3], cur.replace("366", "376"))
            elif "367" in cur:
                _set_cell_text_keep_style(row.cells[3], cur.replace("367", "377"))

    # 3. Update Table 7 (Domain 04 detailed file list) idempotently
    t7 = idx_doc.tables[7]
    existing_codes = {row.cells[1].text.strip() for row in t7.rows[1:]}
    proto_tr = copy.deepcopy(t7.rows[-1]._tr)
    next_stt = len(t7.rows)  # Header is row 0, so row 36 gets STT 36
    for spec in DOC_SPECS:
        bracket_code = f"[{spec['code']}]"
        if bracket_code in existing_codes:
            continue
        new_tr = copy.deepcopy(proto_tr)
        t7._tbl.append(new_tr)
        added = t7.rows[-1]
        rel_path = f"{spec['branch']}/{spec['filename']}"
        purpose_and_aud = f"{spec['purpose']}. Đối tượng: {spec['audience']}"
        _set_cell_text_keep_style(added.cells[0], str(next_stt))
        _set_cell_text_keep_style(added.cells[1], bracket_code)
        _set_cell_text_keep_style(added.cells[2], spec["index_title"])
        _set_cell_text_keep_style(added.cells[3], purpose_and_aud)
        _set_cell_text_keep_style(added.cells[4], rel_path)
        next_stt += 1

    idx_doc.save(str(INDEX_DOCX))


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if not TEMPLATE_DOCX.is_file():
        raise FileNotFoundError(f"Template not found: {TEMPLATE_DOCX}")
    created_paths = [generate_single_doc(spec) for spec in DOC_SPECS]
    sync_master_index()
    print(f"Generated {len(created_paths)} ISO-41001 `.docx` files in Domain 04.05 and synced [INDEX-0000]:")
    for p in created_paths:
        print(f"  - {p.relative_to(REPO_DIR).as_posix()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
