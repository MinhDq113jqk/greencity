from __future__ import annotations

import json
import re
from uuid import UUID

from pydantic import ValidationError

from app.ai.agents import action_graph as stateful_agent_graph
from app.ai.agents import domain_agents as specialized_agents
from app.ai.agents.prompts import ROUTER_INSTRUCTION
from app.ai.clients.llm_client import CONTACT_DETAILS, CONTACT_REDACTION, LocalAssistantError
from app.ai.guardrails.rbac_scope import CROSS_SCOPE_RE
from app.ai.retrieval.hybrid_retriever import (
    WEAK_GENERIC_TERMS,
    decompose_query,
    expand_colloquial_query_terms,
)
from app.ai.retrieval.query_transform import (
    FACILITIES,
    NAMED_SUBJECTS,
    STOP_TERMS,
    expand_query_for_vietnamese_search,
    fold,
    terms_in,
)
from app.core.policy import UserContext
from app.schemas.agentic_workflow import (
    ConversationTurn,
    RouterPlanDraft,
    RouterSubtask,
    WorkflowCheckpoint,
    WorkflowRouteType,
)
from app.services.ai_translation import mask_contacts
from app.services.resident_portal import resident

STAFF_ROLES = (
    "admin",
    "director",
    "commercial_manager",
    "cskh",
    "accountant",
    "technical_lead",
    "technician",
    "security",
    "cleaning",
)

COMPOUND_CLAUSE_SPLIT_RE = re.compile(
    r"(?:[?;]|\s+(?:và|and|đồng\s+thời|ngoài\s+ra|cùng\s+với)\s+)",
    re.IGNORECASE,
)


COMMERCIAL_DIRECTORY_RE = re.compile(
    r"(?:danh\s*bạ\s*(?:cửa\s*hàng|cơ\s*sở|kinh\s*doanh|tiện\s*ích)|cửa\s*hàng\s*(?:nội\s*khu|đang\s*mở|xung\s*quanh)"
    r"|ưu\s*đãi\s*(?:riêng\s*)?(?:cho\s*)?cư\s*dân|\bBIZ-[A-Z0-9-]+\b"
    r"|(?:có|tìm|xem|gợi\s*ý)\s+(?:những\s+|các\s+)?(?:cửa\s*hàng|siêu\s*thị|nhà\s*thuốc|quầy\s*thuốc|spa|quán\s*cà\s*phê|phòng\s*khám)\s*(?:nào|nội\s*khu|ở\s*tòa|đang\s*mở)"
    r"|(?:siêu\s*thị|nhà\s*thuốc|cửa\s*hàng)\s+nào\s+(?:đang\s+mở|ở\s+tòa)"
    r"|what\s+(?:stores|shops|supermarkets|pharmacies)\s+are\s+(?:open|available)|resident\s+perks?)",
    re.IGNORECASE,
)

MERCHANT_WORKSPACE_RE = re.compile(
    r"(?:cơ\s*sở\s*(?:kinh\s*doanh\s*)?của\s*(?:tôi|mình|đơn\s*vị)|giấy\s*phép\s*(?:của\s*(?:tôi|cơ\s*sở)|sắp\s*hết\s*hạn|còn\s*hạn)"
    r"|hợp\s*đồng\s*thuê\s*(?:mặt\s*bằng|shophouse)|sổ\s*công\s*nợ\s*(?:thuê|mặt\s*bằng)|tiền\s*thuê\s*mặt\s*bằng"
    r"|thẻ\s*nhân\s*(?:sự|viên)\s*(?:cửa\s*hàng|kinh\s*doanh|MSC-)|\bMSC-[A-Z0-9-]+\b|\bfit-?out\b|thi\s*công\s*gian\s*hàng"
    r"|my\s+(?:store|business|permits?|licenses?|lease|staff\s+cards?))",
    re.IGNORECASE,
)

BILLING_RE = re.compile(
    r"(?:công\s*nợ|dư\s*nợ|hóa\s*đơn|tiền\s*(?:nhà|nước|điện|phí|dịch\s*vụ)|thanh\s*toán|đóng\s*tiền|nợ\s*phí|còn\s*nợ"
    r"|\b(?:cong\s*no|du\s*no|hoa\s*don|dong\s*tien|no\s*phi)\b"
    r"|billing|invoice|balance|debt|payment|overdue|fee\s*due|청구|미납|請求|未払い|账单|欠费|долг|счет|facture)",
    re.IGNORECASE,
)

PARCEL_RE = re.compile(
    r"(?:bưu\s*phẩm|bưu\s*kiện|kiện\s*hàng|gói\s*hàng|gửi\s*đồ|nhận\s*hàng|shipper"
    r"|\b(?:buu\s*pham|buu\s*kien|kien\s*hang|goi\s*hang|nhan\s*hang)\b"
    r"|parcel|package|delivery|courier|택배|荷物|小包|快递|包裹|посылк|colis)",
    re.IGNORECASE,
)

REQUEST_STATUS_RE = re.compile(
    r"(?:yêu\s*cầu\s*(?:dịch\s*vụ\s*)?của\s*tôi|phản\s*ánh\s*của\s*tôi"
    r"|tiến\s*độ\s*(?:yêu\s*cầu|xử\s*lý|phiếu|phản\s*ánh)"
    r"|trạng\s*thái\s*(?:các\s*)?(?:phiếu|yêu\s*cầu|phản\s*ánh)"
    r"|(?:có\s+)?(?:phiếu\s*)?(?:phản\s*ánh|yêu\s*cầu)\s*(?:dịch\s*vụ\s*)?(?:nào\s*)?đang\s*mở"
    r"|\b(?:trang\s*thai\s*(?:phieu|yeu\s*cau|phan\s*anh)|yeu\s*cau\s*(?:dich\s*vu\s*)?cua\s*toi|tien\s*do\s*(?:yeu\s*cau|xu\s*ly))\b"
    r"|(?:đơn|yêu\s*cầu|phản\s*ánh)\s*đã\s*gửi|\bSR-[A-Z0-9-]+\b"
    r"|my\s*(?:submitted\s*)?(?:service\s*)?requests?|status\s+of\s+my\s+(?:submitted\s+)?(?:service\s+)?requests?"
    r"|request\s*status|complaint\s*status|민원|リクエスト状況)",
    re.IGNORECASE,
)

SHIFT_QUEUE_RE = re.compile(
    r"(?:quá\s*hạn|\bSLA\b|trong\s*ca|việc\s*được\s*giao|công\s*việc\s*của\s*tôi|ưu\s*tiên\s*(?:ca|cao)|lịch\s*trực|làm\s*lại|rework"
    r"|(?:các\s*)?(?:phản\s*ánh|yêu\s*cầu(?:\s*dịch\s*vụ)?)\s*đang\s*mở"
    r"|work\s*order|shift\s*queue|assigned\s*tasks|overdue\s*tasks|hàng\s*đợi)",
    re.IGNORECASE,
)

RESIDENT_OVERDUE_REQUEST_RE = re.compile(
    r"(?:(?:phiếu|yêu\s*cầu|phản\s*ánh|công\s*việc|request|ticket).*\b(?:quá\s*hạn|sla)\b.*\b(?:của\s*tôi)?|\b(?:quá\s*hạn|sla)\b.*(?:phiếu|yêu\s*cầu|phản\s*ánh))",
    re.IGNORECASE,
)

ACTION_PROPOSAL_RE = re.compile(
    r"(?:báo\s*(?:hỏng|sự\s*cố|kỹ\s*thuật|sửa|rò\s*nước|rỉ\s*nước)"
    r"|tạo\s*(?:yêu\s*cầu|phiếu)|gửi\s*(?:phản\s*ánh|yêu\s*cầu)"
    r"|(?:yêu\s*cầu|đề\s*nghị)\s*kiểm\s*tra\s*(?:công\s*tơ|đồng\s*hồ)"
    r"|chuyển\s*(?:tới\s*|đến\s*)?CSKH|bị\s*(?:hỏng|cháy|rò(?:\s*(?:nước|rỉ|mạnh))?|rỉ(?:\s*nước)?|chảy\s*nước|thấm\s*dột|tắc(?:\s*nghẽn)?|nghẹt|kẹt|vỡ|gãy|chập(?:\s*điện)?|mất\s*điện|không\s*hoạt\s*động)"
    r"|rò\s*nước|rỉ\s*nước|đèn\s*(?:trần\s*)?(?:chập\s*chờn|không\s*sáng)"
    r"|\b(?:bao\s*(?:hong|su\s*co|ky\s*thuat)|tao\s*(?:yeu\s*cau|phieu)|gui\s*(?:phan\s*anh|yeu\s*cau)|ro\s*nuoc|bi\s*hong)\b"
    r"|report\s*(?:an?\s*)?(?:issue|leak|broken)|create\s*(?:a\s*)?(?:repair\s*|service\s*)?request|water\s+is\s+leaking|broken|leaking|handoff"
    r"|(?:누수|고장|파손).*(?:수리|접수|요청)|수리\s*(?:요청|신청)"
    r"|(?:水漏れ|故障|破損).*(?:修理|依頼)|修理依頼"
    r"|(?:漏水|故障|损坏).*(?:报修|维修|申请)|报修申请)",
    re.IGNORECASE,
)

POLICY_RAG_RE = re.compile(
    r"(?:nội\s*quy|quy\s*định|quy\s*chế|cẩm\s*nang|biểu\s*phí|biểu\s*giá|mức\s*phí|thủ\s*tục|hướng\s*dẫn"
    r"|giờ\s*mở\s*cửa|đóng\s*cửa|mấy\s*giờ|khung\s*giờ|hồ\s*bơi|bể\s*bơi|phòng\s*đọc"
    r"|gym|bbq|sân\s*(?:tennis|pickleball|cầu\s*lông|bóng\s*rổ)|hủy\s*lịch|đặt\s*tiện\s*ích|gửi\s*xe|thẻ\s*(?:gửi\s*)?xe|sạc\s*xe\s*điện|trạm\s*sạc"
    r"|(?:gửi|đỗ|đậu|giữ|vé\s*tháng)\s+(?:[\wÀ-ỹ]+\s+){0,3}(?:xe\s*(?:máy|tay\s*ga|gắn\s*máy|ô\s*tô|hơi|đạp|điện)|ô\s*tô|mô\s*tô)"
    r"|(?:phí|giá|tiền|tốn\s*bao\s*nhiêu).*(?:xe\s*(?:máy|tay\s*ga|gắn\s*máy|ô\s*tô|hơi|điện)|gửi\s*xe|đỗ\s*xe)"
    r"|thú\s*cưng|vật\s*nuôi|chó\s*mèo|biệt\s*thự|liền\s*kề|shophouse|quỹ\s*bảo\s*trì|ban\s*quản\s*trị|hội\s*nghị\s*nhà\s*chung\s*cư"
    r"|phân\s*loại\s*rác|côn\s*trùng|bảo\s*hành|dữ\s*liệu\s*cá\s*nhân|ransomware|pccc"
    r"|chuyển\s*đồ|sửa\s*chữa|quy\s*trình|phòng\s*cháy|fit[\s-]*out|thi\s*công|điều\s*kiện\s*(?:thi\s*công|cấp\s*phép|đăng\s*ký|gì)"
    r"|\b(?:QD|SOP|PL|FM|BC|CL|HS|WI|QC|HD|TB|CS|INDEX)-\d{4}\b"
    r"|\b(?:noi\s*quy|quy\s*dinh|bieu\s*phi|muc\s*phi|phi\s*gui\s*xe|the\s*gui\s*xe|ho\s*boi|mo\s*cua|may\s*gio|thu\s*cung|sac\s*xe\s*dien|quy\s*bao\s*tri)\b"
    r"|rule|policy|guideline|manual|pool|opening\s*hours|cancel|parking|gym|fee\s*schedule|pet|ev\s*charging|규정|수영장|주차"
    r"|プール|営業時間|规定|游泳池|правил|бассейн|règlement|piscine)",
    re.IGNORECASE,
)

PROCEDURAL_POLICY_RE = re.compile(
    r"(?:tại\s*sao.*không\s*thấy|vì\s*sao|thủ\s*tục|quy\s*định|quy\s*chế|hướng\s*dẫn|các\s*bước"
    r"|ở\s*bước\s*nào|bộ\s*phận\s*nào|căn\s*cứ\s*nào|quy\s*định\s*nào|bấm\s*mục\s*nào|ở\s*đâu"
    r"|cung\s*cấp\s*(?:những\s*)?thông\s*tin\s*gì|lập\s*(?:biên\s*bản\s*|hồ\s*sơ\s*)?tra\s*soát"
    r"|thể\s*hiện\s*(?:những\s*)?thông\s*tin\s*gì|(?:xử\s*lý|đối\s*soát|tính\s*tiền|liên\s*kết\s*hồ\s*sơ|giải\s*quyết|hoàn\s*tiền)\s*(?:ra\s*sao|thế\s*nào|như\s*thế\s*nào|sao)"
    r"|có\s*(?:nên|sửa\s*trực\s*tiếp|được\s*phép|tự\s*động|cần|phải)\b.*\bkhông"
    r"|thì\s*(?:làm\s*sao|phải\s*làm\s*sao|xử\s*lý\s*thế\s*nào|làm\s*thế\s*nào|sao)\b"
    r"|trong\s*(?:vòng\s*)?bao\s*(?:lâu|nhiêu)|bao\s*nhiêu\s*(?:giờ|tiếng|ngày|phút|thẻ)|thời\s*hạn|định\s*mức|báo\s*khóa|thu\s*hồi"
    r"|là\s*sao\s*\?$"
    r"|\b(?:thu\s*tuc|quy\s*dinh|huong\s*dan|xu\s*ly\s*the\s*nao|bao\s*ai\s*de\s*khoa)\b"
    r"|\b(?:how\s+(?:can|do|should|to)|within\s+how\s+many|what\s+should\s+i\s+do|on\s+my\s+behalf|reconciled)\b)",
    re.IGNORECASE,
)

LIVE_BILLING_LOOKUP_RE = re.compile(
    r"(?:(?:kiểm\s*tra|xem|tra\s*cứu|tổng\s*hợp|cho\s*.*\s*xem|mở\s*tra\s*cứu|kiem\s*tra|tra\s*cuu|check|확인|確認|查询).*"
    r"(?:công\s*nợ|dư\s*nợ|hóa\s*đơn|cong\s*no|du\s*no|hoa\s*don|invoice|balance|debt|billing|미납|청구|未払い|請求|账单|欠费)"
    r"|(?:công\s*nợ|dư\s*nợ|còn\s*nợ|cong\s*no|du\s*no).*(?:của\s*(?:tôi|mình|căn)|hiện\s*(?:tại|nay)|tháng\s*này|tòa\s*nhà))",
    re.IGNORECASE,
)

LIVE_PARCEL_LOOKUP_RE = re.compile(
    r"(?:(?:kiểm\s*tra|xem|tra\s*cứu|kiem\s*tra|check).*(?:bưu\s*phẩm|bưu\s*kiện|kiện\s*hàng|đơn\s*hàng|quầy\s*bưu\s*phẩm|buu\s*pham|kien\s*hang|parcel|package)"
    r"|(?:có\s+|co\s+).*(?:bưu\s*phẩm|kiện\s*hàng|đơn\s*hàng|buu\s*pham|kien\s*hang).*(?:nào|không|khong|chờ\s*nhận)"
    r"|quầy\s*lễ\s*tân\s*hiện\s*(?:đang\s*)?có\s*bao\s*nhiêu\s*bưu\s*phẩm"
    r"|(?:do\s+i\s+have|any)\s+(?:parcels?|packages?)|택배가\s*있나요|荷物は届いていますか|快递包裹待取吗)",
    re.IGNORECASE,
)

IMPERATIVE_ACTION_RE = re.compile(
    r"(?:giúp\s*(?:tôi|mình)|giup\s*(?:toi|minh)|ngay\s*!|please\s+(?:create|submit|report)|접수해\s*주세요|作成してください|请帮我提交)",
    re.IGNORECASE,
)

PRIOR_SUBJECT_STRIP_RE = re.compile(
    r"(?:hồ\s*bơi(?:\s*người\s*lớn|\s*trẻ\s*em)?|bể\s*bơi|phòng\s*(?:tập\s*thể\s*hình|tập\s*gym|gym|đọc\s*sách|sinh\s*hoạt\s*chung)"
    r"|sân\s*(?:cầu\s*lông|bóng\s*đá)|(?:xe\s*)?(?:ô\s*tô|hơi|gắn\s*máy|máy)"
    r"|adult\s+swimming\s+pool|swimming\s+pool|fitness\s+(?:gym|room|center)|reading\s+room|motorbike|motorcycle|\bcar\b|\bgym\b)",
    re.IGNORECASE,
)

FOLLOWUP_PREFIX_RE = re.compile(
    r"^(?:còn|thế\s*còn|vậy\s*còn|như\s*vậy|what\s+about|how\s+about|and\s+about|그럼|では|那么|а\s+как|et\s+pour)\b",
    re.IGNORECASE,
)

ASSISTANT_CLOSING_RE = re.compile(
    r"^\s*(?:dạ\s+|vâng\s+|ok\s+|okay\s+|oke\s+)*(?:cảm\s*ơn|cám\s*ơn|cam\s*on|thanks|thank\s+you|tạm\s*biệt|tam\s*biet|bye|good\s*bye|ok|okay|oke|dạ\s*vâng|rõ\s*rồi|đã\s*hiểu|tuyệt\s*vời|고맙습니다|감사합니다|ありがとう(?:ございます)?|谢谢(?:你)?)"
    r"(?:\s+(?:bạn|em|anh|chị|ad|rất|nhiều|nhé|nha|ạ|lắm|trợ\s*lý|greenassistant|very\s+much|so\s+much|a\s+lot))*[!.?,\s]*$",
    re.IGNORECASE,
)

ASSISTANT_GREETING_HELP_RE = re.compile(
    r"(?:^\s*(?:xin\s+chào|chào(?:\s+(?:bạn|em|anh|chị|ad|trợ\s*lý|greenassistant|buổi\s*(?:sáng|trưa|chiều|tối)))?|chao(?:\s+(?:ban|em|ad|tro\s*ly))?|xin\s+chao|hi|hello|hey|alo(?:\s+có\s+ai\s+không)?|good\s+(?:morning|afternoon|evening)|안녕하세요|こんにちは|你好)[!.?,\s]*$"
    r"|(?:bạn|em|trợ\s*lý|greenassistant|chatbot)\s+(?:tên\s+(?:là\s+)?gì|là\s+(?:ai|gì)|khỏe\s+không)"
    r"|(?:bạn|em|trợ\s*lý|greenassistant|chatbot)\s+(?:có\s+thể\s+)?(?:làm|giúp|hỗ\s+trợ)\s+(?:cho\s+)?(?:tôi|mình|em|anh|chị|cư\s+dân|nhân\s+viên)?\s*(?:được\s+)?(?:những\s+)?(?:việc\s+|vấn\s+đề\s+|chức\s+năng\s+)?gì\b"
    r"|có\s+thể\s+(?:giúp|hỗ\s+trợ)\s+(?:cho\s+)?(?:tôi|mình)\s*(?:được\s+)?(?:những\s+)?(?:việc\s+|vấn\s+đề\s+)?gì\b"
    r"|(?:chức\s+năng|khả\s+năng)\s+của\s+(?:bạn|em|trợ\s*lý|greenassistant|chatbot)"
    r"|\b(?:ban\s+(?:ten|la)\s+(?:ai|gi)|ban\s+(?:co\s+the\s+)?(?:lam|giup|ho\s+tro)\s+(?:toi\s+|minh\s+)?(?:duoc\s+)?(?:nhung\s+)?(?:viec\s+)?gi|huong\s+dan\s+su\s+dung\s+(?:tro\s+ly|greenassistant|chatbot))\b"
    r"|hướng\s*dẫn\s*(?:sử\s*dụng|cách\s*dùng)\s+(?:trợ\s*lý|greenassistant|chatbot)(?:\b|$)"
    r"|\b(?:who\s+are\s+you|what\s+is\s+your\s+name|what\s+can\s+you\s+do|how\s+can\s+you\s+help(?:\s+me)?)\b"
    r"|^\s*(?:giúp\s*(?:tôi|mình)(?:\s*với)?|hỗ\s*trợ\s*(?:tôi|mình)(?:\s*với)?|giup\s*(?:toi|minh)(?:\s*voi)?|help(?:\s+me)?)[!.?,\s]*$)",
    re.IGNORECASE,
)

ROLE_DISPLAY_LABELS: dict[str, str] = {
    "admin": "Quản trị viên",
    "director": "Ban giám đốc",
    "commercial_manager": "Quản lý Kinh doanh & Mặt bằng",
    "cskh": "Chăm sóc khách hàng (CSKH)",
    "accountant": "Kế toán",
    "technical_lead": "Trưởng bộ phận kỹ thuật",
    "technician": "Kỹ thuật viên",
    "security": "Nhân viên an ninh",
    "cleaning": "Nhân viên vệ sinh",
    "merchant": "Đơn vị kinh doanh",
    "resident": "Cư dân",
}

WORKSPACE_GUIDE_RULES: tuple[tuple[re.Pattern[str], str, str, str, set[str] | None], ...] = (
    (
        re.compile(r"(?:hướng\s*dẫn\s*xem\s*thông\s*báo|xem\s*thông\s*báo\s*ở\s*đâu|mở\s*(?:mục\s*|phân\s*hệ\s*)?thông\s*báo|huong\s*dan\s*xem\s*thong\s*bao)", re.IGNORECASE),
        "notifications",
        "Hướng dẫn sử dụng mục Thông báo",
        (
            "Hướng dẫn xem và xử lý Thông báo trên GreenCity:\n"
            "• Mở biểu tượng Chuông ở góc phải trên cùng hoặc chọn mục Thông báo ở thanh điều hướng bên trái.\n"
            "• Dùng bộ lọc Chưa đọc / Tất cả để rà soát nhanh cảnh báo vận hành, lịch bảo trì và cập nhật yêu cầu dịch vụ.\n"
            "• Bấm trực tiếp vào thông báo có gắn mã yêu cầu/công việc để mở thẳng hồ sơ chi tiết cần xử lý."
        ),
        {*STAFF_ROLES, "resident"},
    ),
    (
        re.compile(r"(?:hướng\s*dẫn\s*(?:nộp\s*giấy\s*phép|đăng\s*ký\s*thi\s*công\s*fit-?out).*cổng\s*kinh\s*doanh|mở\s*mục\s*giấy\s*phép\s*kinh\s*doanh)", re.IGNORECASE),
        "permits",
        "Hướng dẫn nộp Giấy phép & Hồ sơ Fit-out",
        (
            "Hướng dẫn nộp Giấy phép chuyên ngành và đăng ký Fit-out trên Cổng Đơn vị kinh doanh:\n"
            "• Mở mục Giấy phép trên thanh điều hướng để tải lên bản quét giấy phép kinh doanh, PCCC hoặc an toàn thực phẩm kèm ngày hết hạn.\n"
            "• Mở mục Thi công Fit-out để gửi bản vẽ kỹ thuật MEP/PCCC, theo dõi trạng thái thẩm định liên phòng ban và tiền cọc thi công.\n"
            "• Mở mục Thẻ nhân sự để đăng ký cấp mới hoặc thu hồi thẻ ra vào cho nhân viên gian hàng."
        ),
        {"merchant"},
    ),
    (
        re.compile(r"(?:hướng\s*dẫn\s*mở\s*báo\s*cáo\s*điều\s*hành|mở\s*(?:phân\s*hệ\s*)?báo\s*cáo\s*điều\s*hành)", re.IGNORECASE),
        "executive-report",
        "Hướng dẫn Báo cáo điều hành & Chỉ số KPI",
        (
            "Hướng dẫn theo dõi Báo cáo điều hành trên GreenCity:\n"
            "• Mở mục Báo cáo điều hành để giám sát tỷ lệ hoàn thành SLA, tiến độ bảo trì MEP, an ninh ca trực và tỷ lệ thu phí toàn khu.\n"
            "• Chọn mốc thời gian đối chiếu để so sánh xu hướng vận hành giữa các tòa nhà được phân quyền."
        ),
        {"admin", "director"},
    ),
    (
        re.compile(r"(?:duyệt\s*hồ\s*sơ\s*nhân\s*sự|hồ\s*sơ\s*nhân\s*sự\s*chờ\s*duyệt|cấp\s*(?:phát\s*)?tài\s*khoản\s*nhân\s*(?:sự|viên)|đào\s*tạo\s*và\s*nhận\s*việc)", re.IGNORECASE),
        "workforce",
        "Hướng dẫn duyệt hồ sơ nhân sự & phân quyền",
        (
            "Hướng dẫn quản lý và duyệt Hồ sơ nhân sự (Đào tạo & nhận việc):\n"
            "• Mở phân hệ Đào tạo và nhận việc trên thanh bên (hoặc bấm thẻ Duyệt hồ sơ nhân sự tại màn hình Tổng quan).\n"
            "• Kiểm tra danh sách hồ sơ chờ duyệt, đối chiếu vị trí công việc, phạm vi Khu đô thị / Tòa nhà và chứng chỉ đào tạo.\n"
            "• Thực hiện phê duyệt độc lập (tài khoản phê duyệt phải khác tài khoản người lập hồ sơ)."
        ),
        {"admin", "director"},
    ),
    (
        re.compile(r"(?:nội\s*quy\s*chờ\s*duyệt|duyệt\s*nội\s*quy|đăng\s*(?:tải\s*)?(?:nội\s*quy|cẩm\s*nang|bản\s*tin)|quản\s*lý\s*dịch\s*vụ\s*cư\s*dân)", re.IGNORECASE),
        "portal",
        "Hướng dẫn duyệt & công bố Nội quy / Dịch vụ cư dân",
        (
            "Hướng dẫn duyệt Nội quy chờ duyệt & vận hành Dịch vụ cư dân:\n"
            "• Mở phân hệ Dịch vụ cư dân (hoặc bấm Xem nội quy tại màn hình Tổng quan).\n"
            "• Để tài liệu được GreenAssistant dùng làm căn cứ trả lời, tích chọn Dùng làm nguồn cho GreenAssistant khi tạo bản thảo loại GUIDE.\n"
            "• Thực hiện quy trình kiểm soát 2 bước: Người lập Gửi duyệt (SUBMIT) -> Người có thẩm quyền độc lập Phê duyệt (APPROVE) -> Công bố (PUBLISH)."
        ),
        {"admin", "director", "cskh"},
    ),
    (
        re.compile(r"(?:hướng\s*dẫn\s*quản\s*trị\s*kho\s*tri\s*thức\s*ai|đồng\s*bộ\s*chỉ\s*mục\s*tài\s*liệu)", re.IGNORECASE),
        "assistant",
        "Hướng dẫn Trung tâm Quản trị Tri thức AI",
        (
            "Hướng dẫn vận hành Trung tâm Quản trị Tri thức AI:\n"
            "• Mở phân hệ GreenAssistant trên thanh bên và kéo tới khu vực Trung tâm điều hành AI -> Quản trị kho tri thức.\n"
            "• Tải lên tài liệu Word, PDF, Excel hoặc ảnh quét (hệ thống tự động OCR, kiểm tra trùng lặp và phân đoạn theo điều khoản).\n"
            "• Thực hiện phê duyệt độc lập và bấm Đồng bộ chỉ mục để cập nhật ngay vào tầng tìm kiếm Hybrid RAG."
        ),
        {"admin", "director", "cskh"},
    ),
    (
        re.compile(r"(?:hướng\s*dẫn\s*kiểm\s*tra\s*bảng\s*đánh\s*giá\s*chất\s*lượng\s*ai|câu\s*hỏi\s*chưa\s*có\s*đáp\s*án)", re.IGNORECASE),
        "assistant",
        "Hướng dẫn Đánh giá chất lượng AI & Khoảng trống tri thức",
        (
            "Hướng dẫn giám sát Chất lượng AI và xử lý câu hỏi chưa có tài liệu:\n"
            "• Mở phân hệ GreenAssistant -> Trung tâm điều hành AI -> tab Chất lượng AI hoặc Câu hỏi thiếu nguồn.\n"
            "• Theo dõi tỷ lệ tìm đúng Top-5, độ chính xác trích dẫn, thời gian phản hồi và kiểm thử không rò rỉ phân quyền.\n"
            "• Rà soát danh sách câu hỏi cư dân chưa có tài liệu giải đáp để bổ sung cẩm nang mới kịp thời."
        ),
        {"admin", "director"},
    ),
    (
        re.compile(r"(?:hướng\s*dẫn\s*nhập\s*dữ\s*liệu\s*căn\s*hộ\s*hàng\s*loạt|kiểm\s*tra\s*nhật\s*ký\s*import|mở\s*phân\s*hệ\s*nhập\s*dữ\s*liệu)", re.IGNORECASE),
        "imports",
        "Hướng dẫn Nhập dữ liệu hàng loạt & Nhật ký Import",
        (
            "Hướng dẫn nhập dữ liệu căn hộ/cư dân hàng loạt:\n"
            "• Mở phân hệ Nhập dữ liệu trên thanh điều hướng bên trái.\n"
            "• Chạy bước Kiểm tra trước (Dry-run) để phát hiện dòng lỗi định dạng hoặc trùng mã căn trước khi xác nhận ghi chính thức.\n"
            "• Đối chiếu biên bản kết quả từng lần chạy import để đảm bảo toàn vẹn dữ liệu."
        ),
        {"admin", "director", "cskh"},
    ),
    (
        re.compile(r"(?:tra\s*cứu\s*căn\s*hộ\s*360|mở\s*tra\s*cứu\s*căn\s*hộ|danh\s*mục\s*căn\s*hộ)", re.IGNORECASE),
        "residents",
        "Tra cứu căn hộ 360°",
        (
            "Bạn có thể mở trực tiếp mục Tra cứu căn hộ để tra cứu hồ sơ căn hộ 360°, danh mục căn hộ và thông tin trong phạm vi được phân quyền."
        ),
        {"admin", "director", "accountant", "cskh", "technical_lead", "security"},
    ),
    (
        re.compile(r"(?:hướng\s*dẫn\s*mở\s*hội\s*thoại\s*hỗ\s*trợ\s*trực\s*tuyến|mở\s*(?:phân\s*hệ\s*)?hỗ\s*trợ\s*trực\s*tuyến)", re.IGNORECASE),
        "support-chat",
        "Hướng dẫn Hội thoại hỗ trợ trực tuyến cư dân",
        (
            "Hướng dẫn xử lý Hội thoại hỗ trợ trực tuyến với cư dân:\n"
            "• Mở phân hệ Hỗ trợ trực tuyến trên thanh bên để xem danh sách phiên chat cư dân theo tòa nhà được phân công.\n"
            "• Phản hồi trực tiếp hoặc chuyển đổi nhanh nội dung phản ánh thành phiếu Yêu cầu dịch vụ có theo dõi SLA."
        ),
        {"admin", "director", "cskh"},
    ),
    (
        re.compile(r"(?:hướng\s*dẫn\s*mở\s*danh\s*sách\s*(?:yêu\s*cầu\s*dịch\s*vụ|phiếu\s*công\s*việc\s*kỹ\s*thuật|công\s*việc\s*kỹ\s*thuật))", re.IGNORECASE),
        "tasks",
        "Hướng dẫn xử lý Yêu cầu dịch vụ & Phiếu công việc",
        (
            "Hướng dẫn thao tác trên phân hệ Yêu cầu & Công việc:\n"
            "• Mở phân hệ Yêu cầu dịch vụ để lọc các phiếu theo mức ưu tiên SLA, trạng thái xử lý và tòa nhà phụ trách.\n"
            "• Chọn từng phiếu để phân công nhân sự, cập nhật tiến độ checklist, tải ảnh bằng chứng trước/sau và xác nhận hoàn tất."
        ),
        {"director", "cskh", "technical_lead", "technician"},
    ),
    (
        re.compile(r"(?:hướng\s*dẫn\s*mở\s*phân\s*hệ\s*bảo\s*trì\s*thiết\s*bị|lập\s*lịch\s*bảo\s*trì\s*phòng\s*ngừa)", re.IGNORECASE),
        "maintenance",
        "Hướng dẫn Quản lý Thiết bị & Bảo trì định kỳ",
        (
            "Hướng dẫn vận hành phân hệ Bảo trì thiết bị MEP:\n"
            "• Mở phân hệ Bảo trì để tra cứu danh mục tài sản kỹ thuật, lịch sử hỏng hóc và các kế hoạch bảo trì sắp đến hạn.\n"
            "• Khởi tạo phiếu bảo trì phòng ngừa từ kế hoạch định kỳ và theo dõi biên bản nghiệm thu kỹ thuật."
        ),
        {"director", "technical_lead", "technician"},
    ),
    (
        re.compile(r"(?:hướng\s*dẫn\s*mở\s*lịch\s*trực|xem\s*phân\s*công\s*ca\s*(?:vệ\s*sinh|kỹ\s*thuật|làm\s*việc)\s*trong\s*tuần)", re.IGNORECASE),
        "schedule",
        "Hướng dẫn xem Lịch trực & Ca làm việc",
        (
            "Hướng dẫn tra cứu Lịch trực và phân công ca trên GreenCity:\n"
            "• Mở mục Lịch làm việc trên thanh điều hướng để xem ca trực, khu vực/tòa nhà được giao và các phiếu việc gắn theo ngày.\n"
            "• Bấm vào từng mục trên lịch để xem chi tiết nhiệm vụ và yêu cầu bàn giao ca."
        ),
        {*STAFF_ROLES},
    ),
    (
        re.compile(r"(?:hướng\s*dẫn\s*mở\s*phân\s*hệ\s*ca\s*trực\s*an\s*ninh|điểm\s*danh\s*tuần\s*tra\s*và\s*báo\s*cáo)", re.IGNORECASE),
        "security",
        "Hướng dẫn vận hành Ca trực An ninh & Tuần tra",
        (
            "Hướng dẫn thao tác trên phân hệ An ninh:\n"
            "• Mở phân hệ An ninh để nhận ca trực, thực hiện điểm danh các mốc tuần tra đúng khung giờ quy định.\n"
            "• Ghi nhận biên bản sự cố an ninh/PCCC kèm ảnh hiện trường và cập nhật ghi chú bàn giao cuối ca."
        ),
        {"director", "security"},
    ),
    (
        re.compile(r"(?:hướng\s*dẫn\s*mở\s*phân\s*hệ\s*ca\s*vệ\s*sinh|hoàn\s*thành\s*checklist\s*khu\s*vực)", re.IGNORECASE),
        "cleaning",
        "Hướng dẫn thực hiện Ca vệ sinh & Checklist khu vực",
        (
            "Hướng dẫn thao tác trên phân hệ Vệ sinh:\n"
            "• Mở phân hệ Vệ sinh để xem danh sách khu vực được phân công trong ca và các điểm ưu tiên làm lại.\n"
            "• Tích hoàn thành từng hạng mục trong checklist vệ sinh và đính kèm ảnh bằng chứng trước/sau khi nghiệm thu."
        ),
        {"director", "cleaning"},
    ),
    (
        re.compile(r"(?:mở\s*(?:phân\s*hệ\s*)?tài\s*chính|hướng\s*dẫn\s*(?:mở\s*)?(?:phân\s*hệ\s*)?tài\s*chính)", re.IGNORECASE),
        "finance",
        "Điều hướng nhanh phân hệ nghiệp vụ",
        (
            "Bạn có thể mở trực tiếp phân hệ Tài chính và công nợ để quản lý kỳ kế toán, phát hành hóa đơn, đối soát giao dịch chuyển khoản và xử lý đề nghị hoàn tiền trong phạm vi được phân quyền."
        ),
        {"director", "accountant"},
    ),
    (
        re.compile(r"(?:mở\s*(?:mục\s*|trang\s*)?(?:thanh\s*toán|đóng\s*tiền)|thanh\s*toán\s*hóa\s*đơn(?:\s*trực\s*tuyến)?\s*ở\s*đâu)", re.IGNORECASE),
        "payments",
        "Hướng dẫn thanh toán hóa đơn trực tuyến",
        (
            "Bạn có thể mở trực tiếp mục Thanh toán trên Cổng cư dân để thanh toán trực tuyến hoặc tra cứu mã tham chiếu chuyển khoản của từng hóa đơn."
        ),
        {"resident"},
    ),
    (
        re.compile(r"(?:mở\s*(?:mục\s*|trang\s*)?đặt\s*(?:lịch\s*)?tiện\s*ích|đặt\s*(?:lịch\s*)?(?:tiện\s*ích|sân|bbq)(?:.*)?\s*ở\s*đâu)", re.IGNORECASE),
        "bookings",
        "Hướng dẫn đặt lịch tiện ích nội khu",
        (
            "Bạn có thể mở trực tiếp mục Đặt tiện ích trên Cổng cư dân để chọn khung giờ sân thể thao, phòng sinh hoạt cộng đồng hoặc khu BBQ và theo dõi trạng thái tiền cọc giữ suất."
        ),
        {"resident"},
    ),
    (
        re.compile(r"(?:(?:hướng\s*dẫn\s*)?mở\s*(?:phân\s*hệ\s*)?(?:kinh\s*doanh|mặt\s*bằng\s*thương\s*mại)|cấp\s*mã\s*mời\s*(?:hộ\s*|đơn\s*vị\s*)?kinh\s*doanh\s*ở\s*đâu)", re.IGNORECASE),
        "commercial",
        "Hướng dẫn phân hệ Kinh doanh & Mặt bằng thương mại",
        (
            "Bạn có thể mở phân hệ Kinh doanh & Mặt bằng thương mại để tiếp nhận đăng ký trực tiếp tại quầy, cấp mã mời một lần, hậu kiểm giấy phép chuyên ngành, duyệt fit-out và tổng hợp đề xuất tiện ích của cư dân."
        ),
        {"admin", "director", "commercial_manager", "accountant", "technical_lead", "cskh", "security", "cleaning"},
    ),
    (
        re.compile(r"(?:mở\s*(?:mục\s*|danh\s*bạ\s*)?(?:tiện\s*ích\s*&\s*cửa\s*hàng|cửa\s*hàng\s*nội\s*khu)|bình\s*chọn\s*tiện\s*ích\s*ở\s*đâu)", re.IGNORECASE),
        "commercial",
        "Hướng dẫn Danh bạ cửa hàng & Đề xuất tiện ích",
        (
            "Bạn có thể mở mục Tiện ích & Cửa hàng trên Cổng cư dân để tra cứu cửa hàng đã xác minh giấy phép, xem ưu đãi cư dân và gửi hoặc bình chọn đề xuất tiện ích theo hộ gia đình."
        ),
        {"resident"},
    ),
)


def _sanitize_text(text: str) -> str:
    masked, _ = mask_contacts(text)
    return CONTACT_DETAILS.sub(CONTACT_REDACTION, masked).strip()


def _condense_query_deterministic(query: str, history: list[ConversationTurn]) -> str:
    cleaned = " ".join(query.split())
    if not history:
        return cleaned
    last_assistant = next((t.content for t in reversed(history) if t.role == "assistant"), "")
    if "lịch sử tiêu thụ 6 tháng" in last_assistant.lower() and re.match(
        r"^(?:dạ\s+)?(?:có|vâng|ok|đồng\s*ý)\b", cleaned, re.IGNORECASE
    ):
        commodity_word = "nước" if "tiền nước" in last_assistant.lower() else "điện"
        expanded = re.sub(
            r"^(?:dạ\s+)?(?:có|vâng|ok|đồng\s*ý)\s*[,;.]?\s*(?:(?:và|đồng\s+thời|cùng\s+với)\s+)?",
            f"Hiển thị lịch sử tiêu thụ {commodity_word} 6 tháng gần nhất; ",
            cleaned,
            count=1,
            flags=re.IGNORECASE,
        ).strip(" ;,")
        return expanded[:600]
    if ASSISTANT_CLOSING_RE.search(cleaned) or ASSISTANT_GREETING_HELP_RE.search(cleaned):
        return cleaned
    is_followup = len(cleaned) < 55 and bool(FOLLOWUP_PREFIX_RE.match(cleaned))
    if not is_followup and len(cleaned.split()) > 5:
        return cleaned
    if not is_followup and (
        BILLING_RE.search(cleaned)
        or PARCEL_RE.search(cleaned)
        or REQUEST_STATUS_RE.search(cleaned)
        or SHIFT_QUEUE_RE.search(cleaned)
        or ACTION_PROPOSAL_RE.search(cleaned)
        or specialized_agents.UTILITY_VARIANCE_RE.search(cleaned)
        or any(r.search(cleaned) for r, *_ in WORKSPACE_GUIDE_RULES)
    ):
        return cleaned
    last_user = next((t.content for t in reversed(history) if t.role == "user"), "")
    if not last_user or ASSISTANT_CLOSING_RE.search(last_user) or ASSISTANT_GREETING_HELP_RE.search(last_user):
        return cleaned
    if is_followup or len(cleaned.split()) <= 4:
        new_folded, _ = expand_query_for_vietnamese_search(cleaned)
        new_subjects = set(terms_in(new_folded)) & NAMED_SUBJECTS
        prior_context = PRIOR_SUBJECT_STRIP_RE.sub(" ", last_user[:160]) if new_subjects else last_user[:160]
        prior_context = " ".join(prior_context.split()).rstrip("?.!; ")
        return f"{prior_context} — {cleaned}"[:600]
    return cleaned


def _has_specialized_agent_signal(text: str) -> bool:
    return bool(
        specialized_agents.UTILITY_VARIANCE_RE.search(text)
        or specialized_agents.CSKH_AGENT_RE.search(text)
        or specialized_agents.FINANCE_AGENT_RE.search(text)
        or specialized_agents.TECHNICAL_AGENT_RE.search(text)
        or specialized_agents.SECURITY_AGENT_RE.search(text)
        or specialized_agents.COMMERCIAL_STAFF_AGENT_RE.search(text)
        or specialized_agents.EXECUTIVE_AGENT_RE.search(text)
    )


def _deterministic_routes(
    standalone_query: str,
    *,
    is_resident: bool,
    is_merchant: bool = False,
) -> list[RouterSubtask]:
    if CROSS_SCOPE_RE.search(standalone_query):
        return [RouterSubtask(route="ABSTAIN", focused_query=standalone_query[:500])]

    if ASSISTANT_CLOSING_RE.search(standalone_query):
        return [RouterSubtask(route="ASSISTANT_HELP", focused_query=standalone_query[:500])]

    if (
        ";" not in standalone_query
        and re.match(r"^\s*(?:hướng\s*dẫn|mở\s+(?:mục|trang|phân\s*hệ|tra\s*cứu))\b", standalone_query, re.IGNORECASE)
        and any(r.search(standalone_query) for r, *_ in WORKSPACE_GUIDE_RULES)
    ):
        return [RouterSubtask(route="POLICY_RAG", focused_query=standalone_query[:500])]

    sub_clauses = [c.strip() for c in COMPOUND_CLAUSE_SPLIT_RE.split(standalone_query) if len(c.strip()) >= 2]
    clauses = sub_clauses or [standalone_query]

    want_utility = False
    want_billing = False
    want_parcels = False
    want_requests = False
    want_shift = False
    want_commercial_dir = False
    want_merchant_ws = False
    want_cskh_agent = False
    want_finance_agent = False
    want_tech_agent = False
    want_sec_agent = False
    want_comm_agent = False
    want_exec_agent = False
    want_action = False
    want_policy = False
    is_pure_greeting_or_help = bool(ASSISTANT_GREETING_HELP_RE.search(standalone_query))

    for clause in clauses:
        if ASSISTANT_GREETING_HELP_RE.search(clause):
            continue
        is_proc = bool(PROCEDURAL_POLICY_RE.search(clause))
        has_colloquial_policy = bool(expand_colloquial_query_terms(clause))
        clean_for_action = re.sub(
            r"(?:ủy\s*quyền|uy\s*quyen)\s+báo\s*(?:hỏng|sự\s*cố|hong|su\s*co)",
            "ủy quyền",
            clause,
            flags=re.IGNORECASE,
        )

        if is_merchant and (MERCHANT_WORKSPACE_RE.search(clause) or BILLING_RE.search(clause)):
            if is_proc and not MERCHANT_WORKSPACE_RE.search(clause):
                want_policy = True
            else:
                want_merchant_ws = True
                if is_proc or POLICY_RAG_RE.search(clause) or has_colloquial_policy:
                    want_policy = True
                continue

        if stateful_agent_graph.is_amenity_proposal_intent(clause) and is_resident and not is_proc:
            want_action = True
            continue

        if not is_resident and not is_merchant:
            if specialized_agents.EXECUTIVE_AGENT_RE.search(clause):
                want_exec_agent = True
            if specialized_agents.FINANCE_AGENT_RE.search(clause):
                want_finance_agent = True
            if specialized_agents.TECHNICAL_AGENT_RE.search(clause):
                want_tech_agent = True
            if specialized_agents.SECURITY_AGENT_RE.search(clause):
                want_sec_agent = True
            if specialized_agents.CSKH_AGENT_RE.search(clause):
                want_cskh_agent = True
            if specialized_agents.COMMERCIAL_STAFF_AGENT_RE.search(clause):
                want_comm_agent = True

        matched_utility = False
        if specialized_agents.UTILITY_VARIANCE_RE.search(clause):
            if is_proc and not re.search(
                r"(?:cao|tăng|nhiều|sao\s*thế|lịch\s*sử\s*tiêu\s*thụ|chỉ\s*số\s*(?:công\s*tơ|đồng\s*hồ))",
                clause,
                re.IGNORECASE,
            ):
                want_policy = True
            else:
                want_utility = True
                matched_utility = True

        if COMMERCIAL_DIRECTORY_RE.search(clause):
            if is_proc or re.search(
                r"(?:fit[\s-]*out|thi\s*công|điều\s*kiện|thủ\s*tục|quy\s*định|hồ\s*sơ\s*cấp\s*phép)",
                clause,
                re.IGNORECASE,
            ):
                want_policy = True
            else:
                want_commercial_dir = True

        if BILLING_RE.search(clause):
            if matched_utility and not re.search(
                r"(?:công\s*nợ|dư\s*nợ|hóa\s*đơn|thanh\s*toán|đóng\s*tiền|invoice|balance|debt)",
                clause,
                re.IGNORECASE,
            ):
                pass
            elif not is_resident and not is_merchant and (
                want_finance_agent or specialized_agents.FINANCE_AGENT_RE.search(standalone_query)
            ):
                pass
            elif is_proc and not LIVE_BILLING_LOOKUP_RE.search(clause):
                want_policy = True
            else:
                want_billing = True

        if PARCEL_RE.search(clause):
            if is_proc and not LIVE_PARCEL_LOOKUP_RE.search(clause):
                want_policy = True
            else:
                want_parcels = True

        if REQUEST_STATUS_RE.search(clause):
            if is_resident or re.search(r"(?:\bSR-[A-Z0-9-]+\b|của\s*tôi|my\s+)", clause, re.IGNORECASE):
                want_requests = True
            elif not specialized_agents.CSKH_AGENT_RE.search(clause):
                want_shift = True

        if SHIFT_QUEUE_RE.search(clause):
            is_non_task_overdue = bool(
                re.search(
                    r"(?:hóa\s*đơn|công\s*nợ|dư\s*nợ|giấy\s*phép)\s*(?:[\wÀ-ỹ]+\s+){0,4}quá\s*hạn",
                    clause,
                    re.IGNORECASE,
                )
            )
            if not is_resident and not is_merchant and not is_non_task_overdue:
                if is_proc and not re.search(r"\b(?:hàng\s*đợi|trong\s*ca|lịch\s*trực|SLA|work\s*order)\b", clause, re.IGNORECASE):
                    want_policy = True
                elif not (
                    want_finance_agent
                    or want_comm_agent
                    or specialized_agents.SECURITY_AGENT_RE.search(clause)
                    or specialized_agents.EXECUTIVE_AGENT_RE.search(clause)
                    or specialized_agents.FINANCE_AGENT_RE.search(standalone_query)
                    or specialized_agents.COMMERCIAL_STAFF_AGENT_RE.search(standalone_query)
                ):
                    want_shift = True
            elif is_resident and RESIDENT_OVERDUE_REQUEST_RE.search(clause):
                want_requests = True

        if (
            ACTION_PROPOSAL_RE.search(clean_for_action)
            and not REQUEST_STATUS_RE.search(clause)
            and not stateful_agent_graph.is_cancel_intent(clause)
        ):
            if is_proc and not IMPERATIVE_ACTION_RE.search(clause):
                want_policy = True
            else:
                want_action = True

        if (
            POLICY_RAG_RE.search(clause)
            or (is_proc and not matched_utility)
            or (has_colloquial_policy and not (ACTION_PROPOSAL_RE.search(clean_for_action) and not is_proc))
        ):
            want_policy = True

    subtasks: list[RouterSubtask] = []
    if want_exec_agent:
        subtasks.append(RouterSubtask(route="EXECUTIVE_SUMMARY_AGENT", focused_query=standalone_query[:500]))
    if want_finance_agent:
        subtasks.append(RouterSubtask(route="FINANCE_ANALYSIS_AGENT", focused_query=standalone_query[:500]))
    if want_tech_agent:
        subtasks.append(RouterSubtask(route="TECHNICAL_MAINT_AGENT", focused_query=standalone_query[:500]))
    if want_sec_agent:
        subtasks.append(RouterSubtask(route="SECURITY_SHIFT_AGENT", focused_query=standalone_query[:500]))
    if want_cskh_agent:
        subtasks.append(RouterSubtask(route="CSKH_TRIAGE_AGENT", focused_query=standalone_query[:500]))
    if want_comm_agent:
        subtasks.append(RouterSubtask(route="COMMERCIAL_OPS_AGENT", focused_query=standalone_query[:500]))
    if want_merchant_ws:
        subtasks.append(RouterSubtask(route="MERCHANT_WORKSPACE", focused_query=standalone_query[:500]))
    if want_commercial_dir:
        subtasks.append(RouterSubtask(route="COMMERCIAL_DIRECTORY", focused_query=standalone_query[:500]))
    if want_utility:
        subtasks.append(RouterSubtask(route="UTILITY_CONSUMPTION", focused_query=standalone_query[:500]))
    if want_billing:
        subtasks.append(RouterSubtask(route="UNIT_BILLING", focused_query=standalone_query[:500]))
    if want_parcels:
        subtasks.append(RouterSubtask(route="MY_PARCELS", focused_query=standalone_query[:500]))
    if want_requests:
        subtasks.append(RouterSubtask(route="MY_REQUESTS", focused_query=standalone_query[:500]))
    if want_shift:
        subtasks.append(RouterSubtask(route="SHIFT_QUEUE", focused_query=standalone_query[:500]))
    if want_action:
        subtasks.append(RouterSubtask(route="ACTION_PROPOSAL", focused_query=standalone_query[:500]))
    if want_policy:
        subtasks.append(RouterSubtask(route="POLICY_RAG", focused_query=standalone_query[:500]))

    if not subtasks:
        if is_pure_greeting_or_help:
            subtasks.append(RouterSubtask(route="ASSISTANT_HELP", focused_query=standalone_query[:500]))
        else:
            subtasks.append(RouterSubtask(route="POLICY_RAG", focused_query=standalone_query[:500]))

    seen: set[str] = set()
    unique: list[RouterSubtask] = []
    for item in subtasks:
        if item.route not in seen:
            seen.add(item.route)
            unique.append(item)
        if len(unique) >= 3:
            break
    return unique


async def plan_routes(
    provider,
    query: str,
    history: list[ConversationTurn],
    *,
    is_resident: bool,
    is_merchant: bool = False,
    correlation_id: str | UUID | None,
) -> RouterPlanDraft:
    sanitized_query = _sanitize_text(query)
    sanitized_history = [
        {"role": turn.role, "content": _sanitize_text(turn.content)[:400]}
        for turn in history[-4:]
    ]
    condensed = _condense_query_deterministic(sanitized_query, history)
    det_subtasks = _deterministic_routes(condensed, is_resident=is_resident, is_merchant=is_merchant)

    if det_subtasks[0].route in {"ABSTAIN", "ASSISTANT_HELP"}:
        return RouterPlanDraft(
            reasoning="Deterministic conversational or guard route.",
            standalone_query=condensed,
            subtasks=det_subtasks,
        )

    last_assistant_lower = next((t.content.lower() for t in reversed(history) if t.role == "assistant"), "")
    is_utility_history_confirm = (
        "lịch sử tiêu thụ 6 tháng" in last_assistant_lower
        and bool(re.match(r"^(?:dạ\s+)?(?:có|vâng|ok|đồng\s*ý)\b", sanitized_query, re.IGNORECASE))
    )
    has_clear_deterministic_signal = bool(
        is_utility_history_confirm
        or BILLING_RE.search(sanitized_query)
        or PARCEL_RE.search(sanitized_query)
        or REQUEST_STATUS_RE.search(sanitized_query)
        or SHIFT_QUEUE_RE.search(sanitized_query)
        or COMMERCIAL_DIRECTORY_RE.search(sanitized_query)
        or (is_merchant and MERCHANT_WORKSPACE_RE.search(sanitized_query))
        or _has_specialized_agent_signal(sanitized_query)
        or stateful_agent_graph.is_amenity_proposal_intent(sanitized_query)
        or ACTION_PROPOSAL_RE.search(sanitized_query)
        or POLICY_RAG_RE.search(sanitized_query)
        or PROCEDURAL_POLICY_RE.search(sanitized_query)
        or expand_colloquial_query_terms(sanitized_query)
        or any(r.search(sanitized_query) for r, *_ in WORKSPACE_GUIDE_RULES)
    )
    if provider is not None and not has_clear_deterministic_signal:
        try:
            payload = {
                "is_resident": is_resident,
                "history": sanitized_history,
                "latest_user_message": sanitized_query,
            }
            raw = await provider.generate_content(
                json.dumps(payload, ensure_ascii=False),
                system_instruction=ROUTER_INSTRUCTION,
                response_schema=RouterPlanDraft.model_json_schema(),
                schema_name="workflow_router",
                correlation_id=correlation_id,
            )
            plan = RouterPlanDraft.model_validate_json(raw)
            if CROSS_SCOPE_RE.search(plan.standalone_query) or any(
                CROSS_SCOPE_RE.search(s.focused_query) for s in plan.subtasks
            ):
                return RouterPlanDraft(
                    reasoning="Blocked out-of-scope or prompt-injection request.",
                    standalone_query=plan.standalone_query[:600],
                    subtasks=[RouterSubtask(route="ABSTAIN", focused_query=plan.standalone_query[:500])],
                )
            normalized_subtasks = [
                RouterSubtask(
                    route="MY_REQUESTS" if (is_resident and s.route == "SHIFT_QUEUE") else s.route,
                    focused_query=s.focused_query,
                )
                for s in plan.subtasks
            ]
            latest_explicit = _deterministic_routes(sanitized_query, is_resident=is_resident, is_merchant=is_merchant)
            has_explicit_signal = bool(
                BILLING_RE.search(sanitized_query)
                or PARCEL_RE.search(sanitized_query)
                or REQUEST_STATUS_RE.search(sanitized_query)
                or SHIFT_QUEUE_RE.search(sanitized_query)
                or _has_specialized_agent_signal(sanitized_query)
                or ACTION_PROPOSAL_RE.search(sanitized_query)
                or POLICY_RAG_RE.search(sanitized_query)
                or PROCEDURAL_POLICY_RE.search(sanitized_query)
                or expand_colloquial_query_terms(sanitized_query)
            )
            if has_explicit_signal and latest_explicit[0].route != "ABSTAIN":
                existing_routes = {s.route for s in normalized_subtasks}
                for extra in latest_explicit:
                    if extra.route not in existing_routes and len(normalized_subtasks) < 3:
                        normalized_subtasks.append(extra)
                        existing_routes.add(extra.route)
            plan.subtasks = normalized_subtasks[:3]
            return plan
        except (LocalAssistantError, ValidationError, ValueError):
            pass

    return RouterPlanDraft(
        reasoning="Deterministic keyword & follow-up classification.",
        standalone_query=condensed,
        subtasks=det_subtasks,
    )


def _override_plan_for_checkpoint(
    query: str,
    active_checkpoint: WorkflowCheckpoint | None,
) -> RouterPlanDraft | None:
    if active_checkpoint is None or CROSS_SCOPE_RE.search(query):
        return None
    is_cancel = stateful_agent_graph.is_cancel_intent(query)
    if active_checkpoint.status == "COLLECTING_SLOTS":
        readonly_switch = bool(
            (
                POLICY_RAG_RE.search(query)
                or BILLING_RE.search(query)
                or PARCEL_RE.search(query)
                or REQUEST_STATUS_RE.search(query)
                or _has_specialized_agent_signal(query)
                or expand_colloquial_query_terms(query)
            )
            and not ACTION_PROPOSAL_RE.search(query)
            and not is_cancel
        )
        if readonly_switch:
            return None
        should_resume = True
    elif active_checkpoint.status == "AWAITING_APPROVAL" and is_cancel:
        should_resume = True
    else:
        should_resume = False

    if should_resume:
        clean_q = _sanitize_text(query)
        if len(clean_q) < 2:
            clean_q = "Bổ sung thông tin"
        return RouterPlanDraft(
            reasoning="Resuming stateful langgraph-101 checkpoint.",
            standalone_query=clean_q[:600],
            subtasks=[RouterSubtask(route="ACTION_PROPOSAL", focused_query=query[:500])],
        )
    return None
