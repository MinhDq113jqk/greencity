from __future__ import annotations

from typing import Any
from uuid import UUID

from app.core.policy import BUILDING_UNIT_ROLES, UserContext
from app.services.resident_portal import resident

MERCHANT_PROMPTS: tuple[str, ...] = (
    "Kiểm tra hồ sơ pháp lý và giấy phép của cơ sở của tôi",
    "Giấy phép chuyên ngành nào của cơ sở của tôi sắp hết hạn?",
    "Kiểm tra hợp đồng thuê mặt bằng và sổ công nợ thuê của tôi",
    "Tra cứu số lượng thẻ nhân sự cửa hàng đang hiệu lực",
    "Hướng dẫn nộp giấy phép và đăng ký thi công fit-out trên cổng kinh doanh",
    "Quy định và điều kiện thi công fit-out gian hàng thương mại",
    "Quy định cấp mới và thu hồi thẻ nhân sự cơ sở kinh doanh",
    "Quy định khung giờ nhập hàng và vận chuyển tại khu thương mại",
    "Tiêu chuẩn an toàn PCCC và vệ sinh thực phẩm đối với gian hàng",
    "Điều kiện để cửa hàng được hiển thị trên danh bạ ưu đãi cư dân",
)

EXECUTIVE_PROMPTS: tuple[str, ...] = (
    "Tổng hợp tình hình vận hành toàn khu và đề xuất công việc ưu tiên",
    "Xem các yêu cầu dịch vụ đang mở và nguy cơ quá hạn SLA",
    "Phân tích tình hình công nợ tòa nhà và khoản thu chờ đối soát",
    "Tổng hợp lịch sử thiết bị và đề xuất kế hoạch bảo trì định kỳ",
    "Tổng hợp ca trực, tình hình tuần tra và sự cố an ninh trong ca",
    "Phân loại phản ánh cư dân và tìm yêu cầu trùng lặp",
    "Tổng hợp hồ sơ kinh doanh và giấy phép sắp hết hạn",
    "Hướng dẫn mở Báo cáo điều hành và theo dõi chỉ số KPI",
    "Hướng dẫn duyệt hồ sơ nhân sự và kiểm soát phê duyệt độc lập",
    "Hướng dẫn duyệt nội quy chờ duyệt để công bố cho kho tri thức AI",
)

ADMIN_PROMPTS: tuple[str, ...] = (
    "Tổng hợp tình hình vận hành khu đô thị và đề xuất công việc ưu tiên",
    "Hướng dẫn duyệt hồ sơ nhân sự và cấp phát tài khoản nhân viên",
    "Hướng dẫn duyệt nội quy chờ duyệt và công bố nguồn cho AI",
    "Hướng dẫn quản trị kho tri thức AI và đồng bộ chỉ mục tài liệu",
    "Hướng dẫn kiểm tra bảng đánh giá chất lượng AI và câu hỏi chưa có đáp án",
    "Hướng dẫn nhập dữ liệu căn hộ hàng loạt và kiểm tra nhật ký import",
    "Mở tra cứu căn hộ 360 để kiểm tra danh mục căn hộ",
    "Quy định phân quyền RBAC và kiểm soát phê duyệt độc lập 2 bước",
    "Quy định bảo vệ dữ liệu cá nhân và an toàn thông tin hệ thống",
    "Hướng dẫn xem thông báo và cảnh báo vận hành hệ thống",
)

CSKH_PROMPTS: tuple[str, ...] = (
    "Phân loại phản ánh mới, tìm yêu cầu trùng và soạn phản hồi cư dân",
    "Xem các yêu cầu dịch vụ đang mở và cảnh báo quá hạn SLA",
    "Quầy lễ tân hiện đang có bao nhiêu bưu phẩm chờ cư dân nhận?",
    "Mở tra cứu căn hộ 360 để hỗ trợ hồ sơ cư dân",
    "Hướng dẫn mở danh sách yêu cầu dịch vụ để tiếp nhận và điều phối",
    "Hướng dẫn duyệt nội quy chờ duyệt và quản lý dịch vụ cư dân",
    "Hướng dẫn mở hội thoại hỗ trợ trực tuyến với cư dân",
    "Thủ tục đăng ký chuyển đồ lớn và thi công sửa chữa căn hộ",
    "Quy trình tiếp nhận, lưu giữ và bàn giao bưu phẩm tại quầy lễ tân",
    "Biểu phí gửi xe, giờ mở cửa hồ bơi và quy định tiện ích nội khu",
)

FINANCE_PROMPTS: tuple[str, ...] = (
    "Phân tích tình hình công nợ tòa nhà và tổng hợp hóa đơn quá hạn",
    "Kiểm tra các khoản thu bất thường hoặc chuyển khoản chờ đối soát",
    "Hướng dẫn mở phân hệ tài chính để phát hành hóa đơn và đối soát",
    "Mở tra cứu căn hộ 360 để đối chiếu thông tin căn hộ và công nợ",
    "Quy trình đối soát khoản thu chuyển khoản chưa gắn căn hộ",
    "Quy định xử lý khoản trả thừa, bù trừ kỳ sau và hoàn tiền độc lập",
    "Quy định xử lý giao dịch phát sinh thuộc kỳ kế toán đã khóa",
    "Biểu phí quản lý vận hành, phí gửi xe tháng và phụ thu tiện ích",
    "Quy trình nhắc nợ, tạm ngưng dịch vụ và thu hồi công nợ quá hạn",
    "Quy định quản lý tiền cọc thi công fit-out và đặt cọc tiện ích",
)

TECHNICAL_LEAD_PROMPTS: tuple[str, ...] = (
    "Tổng hợp lịch sử thiết bị và đề xuất kế hoạch bảo trì định kỳ",
    "Xem các yêu cầu dịch vụ kỹ thuật đang mở cần ưu tiên SLA",
    "Hướng dẫn mở phân hệ bảo trì thiết bị và lập lịch bảo trì phòng ngừa",
    "Hướng dẫn mở danh sách phiếu công việc kỹ thuật để điều phối nhân sự",
    "Mở tra cứu căn hộ 360 để xem thông tin kỹ thuật căn hộ",
    "Quy trình kiểm tra kỹ thuật hệ thống PCCC, máy phát điện và trạm bơm",
    "Quy trình ứng cứu khẩn cấp sự cố kẹt thang máy và mất điện tòa nhà",
    "Quy định và điều kiện thẩm định kỹ thuật thi công fit-out",
    "Quy trình chốt chỉ số công tơ điện nước và kiểm tra sai lệch bất thường",
    "Quy định an toàn điện, khóa nguồn LOTO và nghiệm thu bằng chứng ảnh",
)

TECHNICIAN_PROMPTS: tuple[str, ...] = (
    "Xem công việc của tôi và các phiếu được giao trong ca trực",
    "Tra cứu lịch sử thiết bị và phiếu bảo trì kỹ thuật được giao",
    "Hướng dẫn mở danh sách công việc kỹ thuật để cập nhật checklist và ảnh",
    "Hướng dẫn mở lịch trực và ca làm việc kỹ thuật được phân công",
    "Quy trình xử lý sự cố rò nước, tắc thoát sàn và khóa van khẩn cấp",
    "Quy trình an toàn điện và khóa nguồn LOTO trước khi sửa chữa",
    "Quy trình ứng phó ban đầu khi có báo cháy hoặc sự cố thang máy",
    "Quy định chụp ảnh bằng chứng trước và sau sửa chữa để nghiệm thu",
    "Quy trình kiểm tra và ghi nhận chỉ số đồng hồ điện nước hiện trường",
    "Quy định tác phong và an toàn khi vào sửa chữa bên trong căn hộ",
)

SECURITY_PROMPTS: tuple[str, ...] = (
    "Tổng hợp ca trực, tình hình tuần tra và sự cố an ninh trong ca",
    "Hỗ trợ soạn nội dung bàn giao ca trực an ninh hiện tại",
    "Xem công việc của tôi và phản ánh an ninh cần xử lý trong ca",
    "Quầy lễ tân hiện đang có bao nhiêu bưu phẩm chờ cư dân nhận?",
    "Hướng dẫn mở phân hệ ca trực an ninh để điểm danh tuần tra và báo cáo",
    "Mở tra cứu căn hộ 360 để xác minh thông tin hỗ trợ an ninh tòa nhà",
    "Quy trình tuần tra điểm chốt và xử lý khi bỏ lỡ khung giờ tuần tra",
    "Quy trình ứng phó khẩn cấp báo cháy, sơ tán và phối hợp PCCC",
    "Quy định kiểm soát nhà thầu thi công, thẻ nhân sự cửa hàng và giao hàng",
    "Biểu phí gửi xe khách vãng lai, xử lý mất thẻ xe và đỗ xe sai quy định",
)

CLEANING_PROMPTS: tuple[str, ...] = (
    "Xem công việc của tôi và danh sách ca vệ sinh được giao trong ca",
    "Kiểm tra công việc quá hạn hoặc khu vực vệ sinh cần làm lại",
    "Hướng dẫn mở phân hệ ca vệ sinh để hoàn thành checklist khu vực",
    "Hướng dẫn mở lịch trực để xem phân công ca vệ sinh trong tuần",
    "Tiêu chuẩn quy trình vệ sinh sảnh chính, thang máy và hành lang tầng",
    "Quy định phân loại rác tại nguồn và khung giờ vận chuyển rác sinh hoạt",
    "Quy định pha chế hóa chất vệ sinh an toàn và đặt biển cảnh báo sàn ướt",
    "Quy định chụp ảnh bằng chứng trước và sau vệ sinh để nghiệm thu",
    "Tiêu chuẩn vệ sinh khu vực hồ bơi, phòng gym, khu BBQ và nhà vệ sinh",
    "Quy trình xử lý sự cố tràn chất lỏng, mảnh vỡ và kiểm soát côn trùng",
)

COMMERCIAL_MANAGER_PROMPTS: tuple[str, ...] = (
    "Tổng hợp hồ sơ kinh doanh đang hoạt động và trạng thái giấy phép",
    "Kiểm tra các giấy phép kinh doanh sắp hết hạn hoặc đã quá hạn",
    "Hướng dẫn mở phân hệ kinh doanh để cấp mã mời và thẩm định hồ sơ",
    "Danh bạ cửa hàng nội khu nào đang mở và đủ điều kiện hiển thị?",
    "Quy trình tiếp nhận đăng ký hộ kinh doanh và hậu kiểm giấy phép chuyên ngành",
    "Quy định hợp đồng thuê mặt bằng shophouse, tiền cọc và bàn giao",
    "Quy định phối hợp thẩm định và giám sát thi công fit-out gian hàng",
    "Quy định định mức cấp mới, gia hạn và thu hồi thẻ nhân sự cửa hàng",
    "Quy chế xét duyệt ưu đãi cư dân và tổng hợp bình chọn đề xuất tiện ích",
    "Hướng dẫn xem thông báo hạn giấy phép và hồ sơ thương mại cần xử lý",
)

STAFF_DOMAIN_CATALOG: tuple[tuple[str, str, str, str, tuple[str, ...]], ...] = (
    ("director", "EXECUTIVE", "Điều hành & Ban giám đốc", "EXECUTIVE_AGENT", EXECUTIVE_PROMPTS),
    ("admin", "ADMIN", "Quản trị hệ thống & Tri thức AI", "EXECUTIVE_AGENT", ADMIN_PROMPTS),
    ("cskh", "CSKH", "Chăm sóc khách hàng & Lễ tân", "CUSTOMER_SERVICE_AGENT", CSKH_PROMPTS),
    ("accountant", "FINANCE", "Kế toán, Tài chính & Công nợ", "FINANCE_AGENT", FINANCE_PROMPTS),
    ("technical_lead", "TECHNICAL_LEAD", "Quản lý Kỹ thuật & Bảo trì MEP", "TECHNICAL_AGENT", TECHNICAL_LEAD_PROMPTS),
    ("technician", "TECHNICIAN", "Kỹ thuật viên hiện trường", "TECHNICAL_AGENT", TECHNICIAN_PROMPTS),
    ("security", "SECURITY", "An ninh, Tuần tra & Kiểm soát", "SECURITY_AGENT", SECURITY_PROMPTS),
    ("cleaning", "CLEANING", "Vệ sinh, Cảnh quan & Môi trường", "KNOWLEDGE_RAG", CLEANING_PROMPTS),
    ("commercial_manager", "COMMERCIAL_MANAGER", "Kinh doanh & Mặt bằng thương mại", "COMMERCIAL_AGENT", COMMERCIAL_MANAGER_PROMPTS),
)

DIRECTOR_SUPERVISED_DOMAIN_CODES: tuple[str, ...] = (
    "FINANCE",
    "CSKH",
    "TECHNICAL_LEAD",
    "SECURITY",
    "COMMERCIAL_MANAGER",
)


def _staff_role_in_scope(context: UserContext, role: str) -> bool:
    if role not in context.roles:
        return False
    if context.active_site_id is None or not context.can_access_site(context.active_site_id):
        return False
    if role in BUILDING_UNIT_ROLES:
        return any(g.role == role and g.building_id is not None for g in context.role_grants)
    return any(g.role == role for g in context.role_grants)


def _build_resident_prompts(context: UserContext, unit_id: UUID | None) -> list[str]:
    finance_units = set(context.resident_units_for("finance"))
    payment_units = set(context.resident_units_for("payment"))
    request_units = set(context.resident_units_for("requests"))
    booking_units = set(context.resident_units_for("booking"))
    document_units = set(context.resident_units_for("documents"))
    amenity_units = set(context.resident_units_for("amenity_proposal"))
    direct_units = set(context.resident_unit_ids)

    def _has(allowed_set: set[UUID]) -> bool:
        return (unit_id in allowed_set) if unit_id is not None else bool(allowed_set)

    has_finance = _has(finance_units)
    has_payment = has_finance or _has(payment_units)
    has_requests = _has(request_units)
    has_booking = _has(booking_units)
    has_documents = _has(document_units) if unit_id is not None else (bool(document_units) or bool(direct_units))
    has_parcels = _has(direct_units)
    has_directory = has_documents or _has(amenity_units)

    candidates: list[tuple[bool, str]] = [
        (has_finance, "Kiểm tra công nợ và hóa đơn căn hộ hiện tại"),
        (has_finance, "Tiền điện tháng này của căn hộ biến động thế nào?"),
        (has_payment, "Mở mục thanh toán hóa đơn trực tuyến ở đâu?"),
        (has_parcels, "Kiểm tra có bưu phẩm nào đang chờ nhận tại quầy không?"),
        (has_requests, "Xem trạng thái các yêu cầu dịch vụ của tôi"),
        (has_requests, "Báo sự cố kỹ thuật trong căn hộ cần kiểm tra"),
        (has_documents, "Giờ mở cửa và quy định sử dụng hồ bơi, phòng gym"),
        (has_documents, "Biểu phí gửi xe máy, ô tô và quy định cấp thẻ xe"),
        (has_booking, "Mở mục đặt lịch tiện ích BBQ và sân thể thao ở đâu?"),
        (has_directory, "Cửa hàng nội khu nào đang mở cửa và có ưu đãi cư dân?"),
        (has_documents, "Thủ tục đăng ký chuyển đồ lớn và sửa chữa căn hộ"),
        (has_documents, "Quy định nuôi thú cưng và phân loại rác sinh hoạt"),
        (has_documents, "Thủ tục ủy quyền nhận bưu phẩm và đăng ký khách đến thăm"),
        (has_documents, "Quy định an toàn PCCC và thoát nạn cho cư dân tòa nhà"),
        (has_requests, "Báo hỏng đèn chiếu sáng khu vực hành lang chung"),
        (True, "Hướng dẫn xem thông báo của ban quản lý khu đô thị"),
    ]

    selected: list[str] = []
    for allowed, prompt in candidates:
        if allowed and prompt not in selected:
            selected.append(prompt)
        if len(selected) >= 10:
            break
    return selected


def build_role_scoped_quick_prompts(
    context: UserContext,
    *,
    unit_id: UUID | None = None,
) -> dict[str, Any]:
    if context.is_merchant():
        prompts = list(MERCHANT_PROMPTS)
        return {
            "active_domain_code": "MERCHANT",
            "prompt_groups": [
                {
                    "code": "MERCHANT",
                    "label": "Đơn vị kinh doanh",
                    "agent_code": "COMMERCIAL_AGENT",
                    "prompts": prompts,
                }
            ],
            "suggested_prompts": prompts,
        }

    if resident(context):
        prompts = _build_resident_prompts(context, unit_id)
        return {
            "active_domain_code": "RESIDENT",
            "prompt_groups": [
                {
                    "code": "RESIDENT",
                    "label": "Cư dân & Căn hộ",
                    "agent_code": "RESIDENT_AGENT",
                    "prompts": prompts,
                }
            ],
            "suggested_prompts": prompts,
        }

    groups: list[dict[str, Any]] = []
    seen_codes: set[str] = set()
    by_code: dict[str, tuple[str, str, tuple[str, ...]]] = {
        code: (label, agent_code, prompts)
        for _, code, label, agent_code, prompts in STAFF_DOMAIN_CATALOG
    }

    for role, code, label, agent_code, prompts in STAFF_DOMAIN_CATALOG:
        if _staff_role_in_scope(context, role) and code not in seen_codes:
            seen_codes.add(code)
            groups.append(
                {
                    "code": code,
                    "label": label,
                    "agent_code": agent_code,
                    "prompts": list(prompts),
                }
            )

    if "EXECUTIVE" in seen_codes:
        for sup_code in DIRECTOR_SUPERVISED_DOMAIN_CODES:
            if sup_code not in seen_codes and sup_code in by_code:
                sup_label, sup_agent, sup_prompts = by_code[sup_code]
                seen_codes.add(sup_code)
                groups.append(
                    {
                        "code": sup_code,
                        "label": sup_label,
                        "agent_code": sup_agent,
                        "prompts": list(sup_prompts),
                    }
                )

    if not groups:
        return {
            "active_domain_code": "NONE",
            "prompt_groups": [],
            "suggested_prompts": [],
        }

    primary = groups[0]
    return {
        "active_domain_code": primary["code"],
        "prompt_groups": groups,
        "suggested_prompts": list(primary["prompts"]),
    }
