# -*- coding: utf-8 -*-
"""Generate a comprehensive, beautifully formatted Word document for GreenCity Demo & Account Guide."""

from pathlib import Path

import docx
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_ALIGN_VERTICAL
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import qn, nsdecls

PROJECT_ROOT = Path(__file__).resolve().parents[2]

def create_element(name):
    return OxmlElement(name)

def set_cell_background(cell, fill_hex):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>')
    tcPr.append(shd)

def set_cell_margins(cell, top=120, bottom=120, left=160, right=160):
    tcPr = cell._tc.get_or_add_tcPr()
    tcMar = OxmlElement('w:tcMar')
    for m, val in [('w:top', top), ('w:bottom', bottom), ('w:left', left), ('w:right', right)]:
        node = OxmlElement(m)
        node.set(qn('w:w'), str(val))
        node.set(qn('w:type'), 'dxa')
        tcMar.append(node)
    tcPr.append(tcMar)

def set_table_borders(table, color="D1D5DB", sz="4", val="single"):
    tblPr = table._tbl.tblPr
    borders = parse_xml(
        f'<w:tblBorders {nsdecls("w")}>\n'
        f'  <w:top w:val="{val}" w:sz="{sz}" w:space="0" w:color="{color}"/>\n'
        f'  <w:bottom w:val="{val}" w:sz="{sz}" w:space="0" w:color="{color}"/>\n'
        f'  <w:left w:val="none"/>\n'
        f'  <w:right w:val="none"/>\n'
        f'  <w:insideH w:val="{val}" w:sz="{sz}" w:space="0" w:color="{color}"/>\n'
        f'  <w:insideV w:val="none"/>\n'
        f'</w:tblBorders>'
    )
    tblPr.append(borders)

def add_callout(doc, text_paragraphs, border_color="1B4332", bg_color="F0FDF4", title="LƯU Ý / GHI CHÚ"):
    table = doc.add_table(rows=1, cols=1)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    
    cell = table.cell(0, 0)
    cell.width = Inches(6.5)
    set_cell_background(cell, bg_color)
    set_cell_margins(cell, top=140, bottom=140, left=200, right=180)
    
    tcPr = cell._tc.get_or_add_tcPr()
    borders = parse_xml(
        f'<w:tcBorders {nsdecls("w")}>\n'
        f'  <w:top w:val="none"/>\n'
        f'  <w:left w:val="single" w:sz="24" w:space="0" w:color="{border_color}"/>\n'
        f'  <w:bottom w:val="none"/>\n'
        f'  <w:right w:val="none"/>\n'
        f'</w:tcBorders>'
    )
    tcPr.append(borders)
    
    p = cell.paragraphs[0]
    p.paragraph_format.space_before = Pt(2)
    p.paragraph_format.space_after = Pt(4)
    run_title = p.add_run(f"📌 {title}: ")
    run_title.bold = True
    run_title.font.name = "Arial"
    run_title.font.size = Pt(10)
    run_title.font.color.rgb = RGBColor(0x1B, 0x43, 0x32)
    
    if isinstance(text_paragraphs, str):
        text_paragraphs = [text_paragraphs]
        
    for i, t in enumerate(text_paragraphs):
        if i == 0:
            run_text = p.add_run(t)
            run_text.font.name = "Arial"
            run_text.font.size = Pt(9.5)
            run_text.font.color.rgb = RGBColor(0x1F, 0x29, 0x37)
        else:
            p2 = cell.add_paragraph()
            p2.paragraph_format.space_before = Pt(2)
            p2.paragraph_format.space_after = Pt(2)
            r = p2.add_run(t)
            r.font.name = "Arial"
            r.font.size = Pt(9.5)
            r.font.color.rgb = RGBColor(0x1F, 0x29, 0x37)
            
    doc.add_paragraph().paragraph_format.space_after = Pt(4)

def format_table(table, col_widths, headers, rows_data, header_bg="1B4332"):
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    set_table_borders(table)
    
    # Header row
    hdr_cells = table.rows[0].cells
    for i, title in enumerate(headers):
        hdr_cells[i].width = col_widths[i]
        set_cell_background(hdr_cells[i], header_bg)
        set_cell_margins(hdr_cells[i], top=120, bottom=120, left=140, right=140)
        p = hdr_cells[i].paragraphs[0]
        p.paragraph_format.space_before = Pt(2)
        p.paragraph_format.space_after = Pt(2)
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER if i in (0, 3) else WD_ALIGN_PARAGRAPH.LEFT
        r = p.add_run(title)
        r.bold = True
        r.font.name = "Arial"
        r.font.size = Pt(9.5)
        r.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
        
    # Data rows
    for row_idx, data in enumerate(rows_data):
        row = table.add_row()
        bg = "F9FAFB" if row_idx % 2 == 1 else "FFFFFF"
        for col_idx, text in enumerate(data):
            cell = row.cells[col_idx]
            cell.width = col_widths[col_idx]
            set_cell_background(cell, bg)
            set_cell_margins(cell, top=100, bottom=100, left=140, right=140)
            p = cell.paragraphs[0]
            p.paragraph_format.space_before = Pt(2)
            p.paragraph_format.space_after = Pt(2)
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER if col_idx == 0 else WD_ALIGN_PARAGRAPH.LEFT
            r = p.add_run(str(text))
            r.font.name = "Arial"
            r.font.size = Pt(9)
            if col_idx in (1, 2) and ("_" in text or "qaRd" in text or "hX6Q" in text or "sexP" in text):
                r.font.name = "Consolas"
                r.font.size = Pt(8.5)
            r.font.color.rgb = RGBColor(0x1F, 0x29, 0x37)

def build_document(output_path):
    doc = docx.Document()
    
    # Page setup - Margins
    for section in doc.sections:
        section.top_margin = Inches(0.8)
        section.bottom_margin = Inches(0.8)
        section.left_margin = Inches(0.8)
        section.right_margin = Inches(0.8)
        section.page_width = Inches(8.27)  # A4
        section.page_height = Inches(11.69)
        
    # Header & Title
    title_p = doc.add_paragraph()
    title_p.paragraph_format.space_before = Pt(10)
    title_p.paragraph_format.space_after = Pt(2)
    run_pre = title_p.add_run("HỆ THỐNG QUẢN LÝ VẬN HÀNH KHU ĐÔ THỊ GREENCITY\n")
    run_pre.font.name = "Arial"
    run_pre.font.size = Pt(11)
    run_pre.font.bold = True
    run_pre.font.color.rgb = RGBColor(0x2D, 0x6A, 0x4F)
    
    run_main = title_p.add_run("TÀI LIỆU HƯỚNG DẪN DEMO & DANH MỤC TÀI KHOẢN VẬN HÀNH")
    run_main.font.name = "Arial"
    run_main.font.size = Pt(20)
    run_main.font.bold = True
    run_main.font.color.rgb = RGBColor(0x1B, 0x43, 0x32)
    
    sub_p = doc.add_paragraph()
    sub_p.paragraph_format.space_before = Pt(4)
    sub_p.paragraph_format.space_after = Pt(18)
    sub_run = sub_p.add_run("Tài liệu kỹ thuật tổng hợp: Quy trình khởi động dịch vụ, tra cứu tài khoản phân quyền theo vai trò, hướng dẫn thao tác kịch bản Slide (UC-R1, UC-SRV1, UC-BILL6) và cẩm nang xử lý lỗi hệ thống.")
    sub_run.font.name = "Arial"
    sub_run.font.size = Pt(10)
    sub_run.font.italic = True
    sub_run.font.color.rgb = RGBColor(0x4B, 0x55, 0x63)
    
    # Divider
    div = doc.add_paragraph()
    div.paragraph_format.space_after = Pt(12)
    div_run = div.add_run("—" * 65)
    div_run.font.color.rgb = RGBColor(0x9C, 0xA3, 0xAF)
    
    # SECTION 1
    h1 = doc.add_paragraph()
    h1.paragraph_format.space_before = Pt(12)
    h1.paragraph_format.space_after = Pt(4)
    r_h1 = h1.add_run("I. HƯỚNG DẪN KHỞI ĐỘNG HỆ THỐNG DEMO")
    r_h1.font.name = "Arial"
    r_h1.font.size = Pt(14)
    r_h1.font.bold = True
    r_h1.font.color.rgb = RGBColor(0x1B, 0x43, 0x32)
    
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(6)
    p.add_run("Hệ thống GreenCity gồm 3 thành phần chính hoạt động độc lập và liên kết qua giao thức mạng nội bộ (localhost):").font.name = "Arial"
    
    table_env = doc.add_table(rows=1, cols=4)
    format_table(
        table_env,
        [Inches(1.5), Inches(1.8), Inches(1.2), Inches(2.1)],
        ["Thành phần", "Địa chỉ / Cổng", "Công nghệ", "Mô tả vai trò"],
        [
            ["Database", "127.0.0.1:5432", "PostgreSQL 18", "Lưu trữ dữ liệu nghiệp vụ (schema greencity)"],
            ["Backend API", "http://127.0.0.1:8000", "FastAPI / Python", "Cung cấp REST API, phân quyền và kiểm soát"],
            ["Frontend App", "http://localhost:3000", "React / Vite", "Giao diện Cổng quản trị BQL và Cư dân"]
        ]
    )
    
    doc.add_paragraph().paragraph_format.space_after = Pt(4)
    
    p_step = doc.add_paragraph()
    p_step.paragraph_format.space_after = Pt(4)
    r_s = p_step.add_run("Các bước khởi động khi máy tính bật lại:")
    r_s.bold = True
    r_s.font.name = "Arial"
    
    steps = [
        "Bước 1: Khởi động PostgreSQL. Đảm bảo dịch vụ PostgreSQL đang lắng nghe trên cổng 5432.",
        "Bước 2: Mở PowerShell 1 để chạy Backend API:\n"
        f"   Set-Location -LiteralPath '{PROJECT_ROOT / 'backend'}'\n"
        "   .\\.venv\\Scripts\\python.exe -m uvicorn app.main:create_app --factory --reload --host 127.0.0.1 --port 8000\n"
        "   -> Kiểm tra tại trình duyệt: http://127.0.0.1:8000/api/v1/health (Báo status: ok, database: connected).",
        "Bước 3: Mở PowerShell 2 để chạy Frontend:\n"
        f"   Set-Location -LiteralPath '{PROJECT_ROOT / 'greencity-app'}'\n"
        "   npm run dev\n"
        "   -> Mở trình duyệt truy cập: http://localhost:3000"
    ]
    for st in steps:
        sp = doc.add_paragraph()
        sp.paragraph_format.left_indent = Inches(0.2)
        sp.paragraph_format.space_after = Pt(4)
        run_st = sp.add_run(st)
        run_st.font.name = "Arial"
        run_st.font.size = Pt(9.5)
        
    add_callout(
        doc,
        [
            "Địa chỉ cơ sở dữ liệu bắt buộc đặt là 127.0.0.1 (thay vì localhost) để tránh hiện tượng IPv6 (::1) gây trễ kết nối trên hệ điều hành Windows.",
            "Tập tin backend\\.local\\application.env được ưu tiên đọc ghi đè lên .env; đảm bảo biến DATABASE_URL trỏ đúng port 5432."
        ],
        title="LƯU Ý KỸ THUẬT MÔI TRƯỜNG"
    )

    # SECTION 2
    h2 = doc.add_paragraph()
    h2.paragraph_format.space_before = Pt(14)
    h2.paragraph_format.space_after = Pt(4)
    r_h2 = h2.add_run("II. DANH MỤC TÀI KHOẢN & PHÂN QUYỀN TOÀN HỆ THỐNG")
    r_h2.font.name = "Arial"
    r_h2.font.size = Pt(14)
    r_h2.font.bold = True
    r_h2.font.color.rgb = RGBColor(0x1B, 0x43, 0x32)
    
    p_acc = doc.add_paragraph()
    p_acc.paragraph_format.space_after = Pt(6)
    p_acc.add_run("Dưới đây là bảng tra cứu đầy đủ 100% tài khoản đã được thiết lập sẵn và kiểm thử đăng nhập hợp lệ trên hệ thống:").font.name = "Arial"

    acc_groups = [
        (
            "1. Ban Quản trị & Điều hành cấp cao",
            [
                ["Quản trị hệ thống (Admin)", "admin_gc", "qaRd8MBwuJqxwdKEf1AK2xWxsX3IvKUe", "Toàn hệ thống (West & East)"],
                ["Giám đốc khu West", "director_west", "hX6QTDt7BlhKaVsEZMXaCqzvedQfvcSz", "Toàn phân khu West (W1, W2)"],
                ["Giám đốc khu East", "director_east", "cZ4EbKMTCcst24cdNIBAO2ezncdcUpQN", "Toàn phân khu East (E1, E2)"]
            ]
        ),
        (
            "2. Kế toán & Quản lý Tài chính công nợ",
            [
                ["Kế toán khu West", "accountant_west", "rEtyYUN4xqj4idRTaqFSuAVekMUcwVa_", "Tài chính & công nợ khu West"],
                ["Kế toán khu East", "accountant_east", "Q6bzup11JvrZJ0lFFG3x1AmYPi4QhifQ", "Tài chính & công nợ khu East"]
            ]
        ),
        (
            "3. Chăm sóc khách hàng (CSKH & Lễ tân tiếp dân)",
            [
                ["CSKH Tòa W1", "cskh_west", "gx93YVxoVQsiwJzSKkuAn8LqwS7lb6yU", "Tòa Tháp Ruby W1"],
                ["CSKH Tòa W2", "cskh_w2", "9C0H1zjC1XEL1daFwA_UwwDk7uh5Wp46", "Tòa Tháp Sapphire W2"],
                ["CSKH Tòa E1", "cskh_east", "qAqZpz4YkmC-jT1VpPYbgowUE1uHsEJi", "Tòa Tháp Diamond E1"]
            ]
        ),
        (
            "4. Kỹ thuật, Bảo trì & Sửa chữa công trình",
            [
                ["Trưởng kỹ thuật West", "techlead_west", "FeHa-fFrhxJ1iW7qQsksJGtr7sHInGv1", "Tòa Tháp Ruby W1"],
                ["Trưởng kỹ thuật East", "techlead_east", "USU2VRxs7Mjcr6OulROXwpMNuQoh9WYr", "Tòa Tháp Diamond E1"],
                ["Kỹ thuật viên Tòa W1", "technician_west", "FeHa-fFrhxJ1iW7qQsksJGtr7sHInGv1", "Tòa Tháp Ruby W1"],
                ["Kỹ thuật viên Tòa W2", "technician_w2", "vLL6p1T8ydcxYJIIAcHtnVxCOQj_SZ0S", "Tòa Tháp Sapphire W2"],
                ["Kỹ thuật viên Tòa E1", "technician_east", "UqWqbQ_oqA8UdOdt1di9EXBkbFmHG0yX", "Tòa Tháp Diamond E1"]
            ]
        ),
        (
            "5. An ninh & Tuần tra bảo vệ",
            [
                ["An ninh Tòa W1", "security_west", "fgZSMQ0zMrSM_JpnIVrIGg7HE3g67omG", "Tòa Tháp Ruby W1"],
                ["An ninh Tòa E1", "security_east", "R4pREuAy5ePwrHNKPH7-rPurXvFmgcwd", "Tòa Tháp Diamond E1"]
            ]
        ),
        (
            "6. Vệ sinh môi trường & Cảnh quan",
            [
                ["Vệ sinh Tòa W1", "cleaning_west", "NN7jC4zM-FtLGNV5FvWTEdfLRIUbZkRU", "Tòa Tháp Ruby W1"],
                ["Vệ sinh Tòa W2", "cleaning_w2", "VSpa-YSczb88Ynie21IbdN_voKIeItXa", "Tòa Tháp Sapphire W2"],
                ["Vệ sinh Tòa E1", "cleaning_east", "Pd7jHtimNPvmkIcM5QI2RQ5hCtfBYsxL", "Tòa Tháp Diamond E1"]
            ]
        ),
        (
            "7. Cư dân đại diện các căn hộ (Residents)",
            [
                ["Căn W1-0101 (Dương Minh Quang)", "cudan_cd_0001", "sexP8MOGzro3TS-O10ankwdYCl4UzBin", "Căn W1-0101"],
                ["Căn W1-0102 (Trần Thị Bình)", "cudan_cd_0002", "NZYjnB6qbCf2OS1GWNMc4gerDq8Lg2RS", "Căn W1-0102"],
                ["Căn W1-0103 (Lê Minh Châu)", "cudan_cd_0003", "gW5GhPjE7wjMNEHyPeUQBhhJ4WtzRYaF", "Căn W1-0103"],
                ["Căn W1-0201 (Hoàng Văn Dũng)", "cudan_cd_0005", "Jke7pfxkfeMSN33tGzHfKR7e8btD_8fh", "Căn W1-0201"],
                ["Căn W1-0202 (Vũ Thị Hương)", "cudan_cd_0006", "dbv6eiCE38kGYLUOa36kZiGQho5aWnze", "Căn W1-0202"],
                ["Căn W1-0301 (Đặng Minh Toàn)", "cudan_cd_0007", "oXsaalkiB1SL396UySV2R-UQssuuXSiK", "Căn W1-0301"],
                ["Căn W2-0101 (Bùi Ngọc Diệu)", "cudan_cd_0008", "mMjvlF0fR0xX4-fotp_WLVTGx1NSvVeu", "Căn W2-0101"],
                ["Căn W2-0102 (Đỗ Hữu Kiên)", "cudan_cd_0009", "R88lgHvI5120Gcn4TligXhsTAMp8ogRc", "Căn W2-0102"],
                ["Căn E1-0201 (Phạm Quốc Bình)", "cudan_cd_0004", "MaznFSKMQ9aCUtXiEtYZdMQdjH_wFp4S", "Căn E1-0201"],
                ["Căn E1-0301 (Phan Thanh Lâm)", "cudan_cd_0010", "gxajMWzIZETpX5-0zVV_LuFHoVAqQ8Ho", "Căn E1-0301"],
                ["Căn E2-0101 (Lý Kim Uyên)", "cudan_cd_0012", "cxpp4TD6VcfyriE7JjbiYWd8utsoudcP", "Căn E2-0101"]
            ]
        )
    ]
    
    for grp_title, grp_rows in acc_groups:
        sub_h = doc.add_paragraph()
        sub_h.paragraph_format.space_before = Pt(8)
        sub_h.paragraph_format.space_after = Pt(2)
        r_sh = sub_h.add_run(grp_title)
        r_sh.font.name = "Arial"
        r_sh.font.size = Pt(11)
        r_sh.font.bold = True
        r_sh.font.color.rgb = RGBColor(0x2D, 0x6A, 0x4F)
        
        tbl = doc.add_table(rows=1, cols=4)
        format_table(
            tbl,
            [Inches(2.2), Inches(1.5), Inches(1.8), Inches(1.1)],
            ["Chức danh / Nhân sự", "Tên đăng nhập", "Mật khẩu", "Phạm vi"],
            grp_rows
        )
        doc.add_paragraph().paragraph_format.space_after = Pt(2)

    # SECTION 3
    h3 = doc.add_paragraph()
    h3.paragraph_format.space_before = Pt(14)
    h3.paragraph_format.space_after = Pt(4)
    r_h3 = h3.add_run("III. HƯỚNG DẪN THỰC HÀNH CHI TIẾT TỪNG TÌNH HUỐNG DEMO")
    r_h3.font.name = "Arial"
    r_h3.font.size = Pt(14)
    r_h3.font.bold = True
    r_h3.font.color.rgb = RGBColor(0x1B, 0x43, 0x32)
    
    # Situation 1
    doc.add_paragraph().paragraph_format.space_after = Pt(2)
    s1_t = doc.add_paragraph()
    r_s1t = s1_t.add_run("1. Tình huống 1 (Slide 26): UC-R1 - Lập hồ sơ cá nhân & Tạo căn hộ")
    r_s1t.font.name = "Arial"
    r_s1t.font.size = Pt(12)
    r_s1t.font.bold = True
    r_s1t.font.color.rgb = RGBColor(0x08, 0x1C, 0x15)
    
    s1_content = [
        "Mục tiêu: Nhân viên tra cứu hồ sơ người có sẵn để tránh tạo trùng, tạo hồ sơ mới khi cần, tạo căn hộ trong không gian và lập biên bản bàn giao.",
        "Vai trò thực hiện: director_west hoặc admin_gc.",
        "Quy trình thực hiện chuẩn:",
        "   a) Bước 1: Đăng nhập tài khoản director_west (pass: hX6QTDt7BlhKaVsEZMXaCqzvedQfvcSz).",
        "   b) Bước 2: Vào menu Dịch vụ cư dân -> Tab 'Căn & hợp đồng'.",
        "   c) Bước 3: Tại form 'Tạo hồ sơ người' trên cùng, nhập Họ tên (ví dụ: 'Trần Thị Mai'), SĐT đã che ('098****321'), Email đã che ('mai***@gmail.com') -> Bấm nút 'Tạo hồ sơ người'.",
        "   d) Bước 4: Cuộn xuống mục 'Người nghi trùng cần xác minh' để trình diễn thuật toán chống trùng tên của GreenCity.",
        "   e) Bước 5 (Tạo căn hộ): Cuộn xuống form 'Tạo căn thuộc tầng':\n"
        "      - Tầng: Chọn tầng (ví dụ FL-W1-03 · Tầng 3).\n"
        "      - Mã căn: Nhập mã căn mới chưa có (ví dụ W1-0302 hoặc W1-0105).\n"
        "      - Diện tích quản lý (m²): Nhập 75.5 hoặc 82.0.\n"
        "      - Bấm nút 'Tạo căn'. Căn mới sẽ hiển thị ngay trên cây không gian và ô lọc căn hộ đầu trang.",
        "   f) Bước 6 (Lập biên bản bàn giao căn - HANDOVER):\n"
        "      - Tại form 'Lập hồ sơ bất động sản', chọn nghiệp vụ 'Bàn giao căn'.\n"
        "      - Điền tiêu đề, người đứng hồ sơ, ngày hiệu lực.\n"
        "      - QUY TẮC QUAN TRỌNG: Tất cả các dòng ghi trong 'Điều kiện bàn giao' phải xuất hiện tương ứng trong ô 'Các mục đã nghiệm thu' (ví dụ: cùng ghi 'Cơ sở vật chất', 'Chìa khóa và thẻ từ') thì hệ thống mới cho phép lưu biên bản thành công."
    ]
    for sc in s1_content:
        p = doc.add_paragraph()
        p.paragraph_format.left_indent = Inches(0.15)
        p.paragraph_format.space_after = Pt(2)
        r = p.add_run(sc)
        r.font.name = "Arial"
        r.font.size = Pt(9.5)
        
    # Situation 2
    s2_t = doc.add_paragraph()
    s2_t.paragraph_format.space_before = Pt(8)
    s2_t.paragraph_format.space_after = Pt(2)
    r_s2t = s2_t.add_run("2. Tình huống 2 (Slide 27): UC-SRV1 - Gửi yêu cầu dịch vụ & Xử lý bảo trì")
    r_s2t.font.name = "Arial"
    r_s2t.font.size = Pt(12)
    r_s2t.font.bold = True
    r_s2t.font.color.rgb = RGBColor(0x08, 0x1C, 0x15)
    
    s2_content = [
        "Mục tiêu: Cư dân gửi phản ánh sự cố phát sinh tại căn hộ hoặc khu vực chung, nhân viên tiếp nhận và kỹ thuật viên hoàn thành sửa chữa.",
        "Vai trò phối hợp: cudan_cd_0001 -> cskh_west -> technician_west.",
        "Quy trình thực hiện chuẩn:",
        "   a) Bước 1 (Cư dân gửi yêu cầu): Đăng nhập cudan_cd_0001 (pass: sexP8MOGzro3TS-O10ankwdYCl4UzBin). Vào mục gửi yêu cầu dịch vụ, chọn căn W1-0101, vị trí 'Đèn hành lang gần căn hộ', nhập tiêu đề, mô tả sự cố và mức ưu tiên -> Bấm Gửi yêu cầu.",
        "   b) Bước 2 (CSKH tiếp nhận): Đăng nhập cskh_west (pass: gx93YVxoVQsiwJzSKkuAn8LqwS7lb6yU). Mở danh sách yêu cầu dịch vụ mới tiếp nhận, kiểm tra tính hợp lệ và phân công Work Order cho kỹ thuật viên Đặng Minh Khoa (technician_west).",
        "   c) Bước 3 (Kỹ thuật viên hoàn thành): Đăng nhập technician_west (pass: FeHa-fFrhxJ1iW7qQsksJGtr7sHInGv1). Mở tab công việc được phân công, xác nhận tiếp nhận việc, tiến hành khắc phục và bấm 'Hoàn thành công việc'."
    ]
    for sc in s2_content:
        p = doc.add_paragraph()
        p.paragraph_format.left_indent = Inches(0.15)
        p.paragraph_format.space_after = Pt(2)
        r = p.add_run(sc)
        r.font.name = "Arial"
        r.font.size = Pt(9.5)

    # Situation 3
    s3_t = doc.add_paragraph()
    s3_t.paragraph_format.space_before = Pt(8)
    s3_t.paragraph_format.space_after = Pt(2)
    r_s3t = s3_t.add_run("3. Tình huống 3 (Slide 28): UC-BILL6 - Tính phí, Duyệt và Phát hành hóa đơn")
    r_s3t.font.name = "Arial"
    r_s3t.font.size = Pt(12)
    r_s3t.font.bold = True
    r_s3t.font.color.rgb = RGBColor(0x08, 0x1C, 0x15)
    
    s3_content = [
        "Mục tiêu: Kế toán thực hiện Billing Run tính toán phí dịch vụ định kỳ, Giám đốc duyệt độc lập và phát hành hóa đơn; cư dân xem công nợ tức thì.",
        "Vai trò phối hợp: accountant_west -> director_west -> cudan_cd_0001.",
        "Quy trình thực hiện chuẩn:",
        "   a) Bước 1 (Kế toán tính phí nháp): Đăng nhập accountant_west (pass: rEtyYUN4xqj4idRTaqFSuAVekMUcwVa_). Vào menu 'Tài chính & Công nợ' -> Tab 'Kỳ & Đợt tính phí' -> Chọn kỳ tháng 11/2026 -> Bấm 'Tính nháp' -> Sau khi hệ thống sinh bảng kê, bấm 'Trình duyệt'.",
        "   b) Bước 2 (Giám đốc phê duyệt độc lập): Đăng nhập director_west (pass: hX6QTDt7BlhKaVsEZMXaCqzvedQfvcSz). Vào 'Tài chính & Công nợ' -> Tab 'Kỳ & Đợt tính phí' -> Chọn đợt tính phí ở trạng thái SUBMITTED -> Bấm 'Duyệt độc lập' (Trạng thái chuyển sang APPROVED) -> Bấm tiếp 'Phát hành hóa đơn' (Trạng thái chuyển sang ISSUED).",
        "   c) Bước 3 (Cư dân xem công nợ): Đăng nhập cudan_cd_0001 (pass: sexP8MOGzro3TS-O10ankwdYCl4UzBin). Trên trang chủ Cổng cư dân, mục Công nợ sẽ ngay lập tức ghi nhận khoản phí quản lý mới phát hành (942.000 ₫)."
    ]
    for sc in s3_content:
        p = doc.add_paragraph()
        p.paragraph_format.left_indent = Inches(0.15)
        p.paragraph_format.space_after = Pt(2)
        r = p.add_run(sc)
        r.font.name = "Arial"
        r.font.size = Pt(9.5)

    # SECTION 4
    h4 = doc.add_paragraph()
    h4.paragraph_format.space_before = Pt(14)
    h4.paragraph_format.space_after = Pt(4)
    r_h4 = h4.add_run("IV. CẨM NANG XỬ LÝ LỖI THƯỜNG GẶP (TROUBLESHOOTING)")
    r_h4.font.name = "Arial"
    r_h4.font.size = Pt(14)
    r_h4.font.bold = True
    r_h4.font.color.rgb = RGBColor(0x1B, 0x43, 0x32)
    
    table_err = doc.add_table(rows=1, cols=3)
    format_table(
        table_err,
        [Inches(1.8), Inches(2.2), Inches(2.6)],
        ["Mã lỗi / Hiện tượng", "Nguyên nhân gốc rễ", "Cách xử lý nhanh"],
        [
            ["ERR-RUN-DUPLICATE", "Kỳ tính phí đã có đợt tính trước đó hoặc có bản nháp chưa đóng.", "Tải lại danh sách, chọn bản ghi đợt tính phí hiện hữu để tiếp tục trình duyệt/phát hành, không bấm tạo mới."],
            ["ERR-LIABILITY-MISSING", "Căn hộ chưa có người chịu phí (LiabilityEpisode) hoặc chưa gán chủ hộ 100%.", "Lập hồ sơ 'Thay người chịu phí' cho căn hộ hoặc đảm bảo căn có quan hệ 'owner' tỷ lệ 100%."],
            ["Ô Không gian cha bị trống", "Tòa nhà chưa được gán vào phân khu (ZONE) trong danh mục không gian.", "Đã được fix sẵn cấu trúc ZONE-WEST. Nếu tạo tầng mới, chọn Tòa Tháp Ruby W1, ô Không gian cha sẽ tự hiện ZONE-WEST."],
            ["ERR-PROPERTY-DATA\n(Lỗi biên bản bàn giao)", "Các mục trong 'Điều kiện bàn giao' không trùng khớp với 'Các mục đã nghiệm thu'.", "Đảm bảo toàn bộ các dòng điều kiện đều được ghi lại trong danh sách nghiệm thu đạt chuẩn."],
            ["Cơ sở dữ liệu tạm thời không khả dụng", "PostgreSQL chưa khởi động hoặc kết nối tới localhost bị nghẽn IPv6.", "Chạy lệnh kiểm tra service PostgreSQL, bảo đảm cấu hình kết nối là 127.0.0.1."]
        ]
    )
    
    doc.add_paragraph().paragraph_format.space_after = Pt(12)
    
    # Footer notice
    ft = doc.add_paragraph()
    ft.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    ft_run = ft.add_run("Tài liệu xuất tự động từ hệ thống GreenCity Urban Management — Dự án môn PTTKPM")
    ft_run.font.name = "Arial"
    ft_run.font.size = Pt(8.5)
    ft_run.font.italic = True
    ft_run.font.color.rgb = RGBColor(0x6B, 0x72, 0x80)
    
    doc.save(output_path)
    print(f"Document successfully created at: {output_path}")

if __name__ == "__main__":
    output_file = PROJECT_ROOT.parent / "Huong_Dan_Demo_GreenCity.docx"
    build_document(output_file)
