"""Hybrid RAG engine for GreenCity adapted from langchain-ai/rag-from-scratch & qdrant/examples.

Combines:
1. Query Transformation (Parts 5-8 of rag-from-scratch): Multi-Query colloquial
   expansion, Sub-Query Decomposition for compound questions, and Step-Back topics.
2. Dual-Encoder Hybrid Retrieval (Qdrant Hybrid Prefetch): Okapi BM25 sparse
   lexical index + L2-normalized Character n-gram & Concept TF-IDF dense index.
3. Reciprocal Rank Fusion (RRF, k=60) across transformed queries and retrievers.
4. Corrective RAG (CRAG, Part 16): Strict clock-time, subject isolation,
   qualifier fidelity, and lexical evidence verification with safe abstention.
5. Qdrant Universal Query API payload builder with fail-closed RBAC filters.
"""

from __future__ import annotations

from collections import Counter, OrderedDict
from dataclasses import dataclass, field
import math
import re
from typing import TYPE_CHECKING, Any, Callable, Iterable
from uuid import UUID

from app.services.assistant_knowledge_search import (
    CONCEPTS,
    FACILITIES,
    NAMED_SUBJECTS,
    SECTION_NUMBER,
    Passage,
    TOKEN,
    clock_passages,
    expand_query_for_vietnamese_search,
    fold,
    guide_passages,
    rank_passages,
    terms_in,
    CLOCK_ACCESS,
    CLOCK_QUESTION,
    CLOCK_TERMS,
    CLOCK_WHEN,
    _has_vietnamese_diacritics,
)

if TYPE_CHECKING:
    from app.models.resident_portal import PortalContent

RRF_K = 60
MAX_CACHED_CORPUS = 256

# Polysemous or structural Vietnamese filler tokens that should not satisfy CRAG by themselves
# when none of the query's actual subject/topic tokens or colloquial rules match.
WEAK_GENERIC_TERMS = frozenset(
    "ban bao ben biet buoc cach can cao cho chung cong cu cung dan dinh don du "
    "dung gia gio giup greencity hai he ho hom hoi huong it khu khong lam loai "
    "ly mai may moi muc muon nam nay ngay nguoi nha nhieu noi phai phan phi "
    "qua quan quy sai sau thang thap thay theo thi thoi thong thuc tien tin "
    "tinh toa toi trinh trong truoc tu van vi viec xem xin xoa".split()
)

DECOMPOSITION_SPLIT_RE = re.compile(
    r"(?:\?\s+|;\s+|\s+(?:và|cùng\s+với|ngoài\s+ra|đồng\s+thời|and|also)\s+|그리고\s+|また\s+)",
    re.IGNORECASE,
)

# Mapped from everyday resident/staff phrasings (VI & EN/multilingual) to canonical GreenCity SOP terms
# (Step-Back topic + target Điều keywords) based on rag-from-scratch Parts 5 & 8.
COLLOQUIAL_PERSPECTIVE_RULES: tuple[tuple[re.Pattern[str], str, str], ...] = (
    # Điều 25: Sửa chữa căn hộ / tiếng ồn / khoan đục
    (
        re.compile(
            r"(?:khoan\s+tuong|dap\s+tuong|dong\s+dinh|dong\s+ke|lam\s+noi\s+that|tho\s+moc|on\s+ao.*(?:thi\s+cong|sua)|"
            r"sua\s+nha.*xin\s+phep|cai\s+tao.*(?:tieng\s+on|ky\s+thuat)|drill.*wall|noisy.*renovation|renovation\s+approval)"
        ),
        "sua chua can ho cai tao can ho tieng on tac dong ky thuat xin chap thuan thi cong",
        "quy trinh sua chua can ho va xin chap thuan thi cong",
    ),
    # Điều 26: Nghiệm thu thi công và hoàn tiền cọc
    (
        re.compile(
            r"(?:sua\s+(?:nha|can\s+ho)\s+xong.*(?:coc|hoan)|lay\s+lai\s+(?:tien\s+)?coc\s+(?:thi\s+cong|sua)|"
            r"nghiem\s+thu.*hoan\s+coc|finish.*renovation.*deposit|renovation\s+deposit\s+refund)"
        ),
        "nghiem thu thi cong sua chua can ho khong con ton tai hoan tien coc thi cong",
        "nghiem thu sau thi cong va hoan tra tien coc",
    ),
    # Điều 20: Vận chuyển đồ cồng kềnh / thang hàng
    (
        re.compile(
            r"(?:chuyen.*(?:tu\s+lanh|sofa|giuong|tu\s+quan\s+ao|may\s+giat|ban\s+ghe|do\s+nang|noi\s+that)|"
            r"do\s+cong\s+kenh|muon\s+thang\s+hang|dung\s+thang\s+hang|cho\s+do\s+lon|"
            r"move.*(?:sofa|fridge|furniture|appliances)|bulky\s+items|freight\s+elevator)"
        ),
        "van chuyen do lon cong kenh dang ky tuyen van chuyen khung gio thang hang",
        "dang ky van chuyen hang hoa cong kenh va thang hang",
    ),
    # Điều 19: Để đồ ngoài hành lang / cầu thang bộ / lối thoát hiểm
    (
        re.compile(
            r"(?:de\s+(?:giay|dep|ke\s+giay|xe\s+dap|thung|do\s+dac|rac|chau\s+cay).*(?:hanh\s+lang|truoc\s+cua|cua\s+can\s+ho|thang\s+bo|sanh)|"
            r"(?:bay|chan)\s*(?:o|ngoai)?\s*(?:hanh\s+lang|loi\s+thoat\s+hiem|thang\s+bo)|"
            r"(?:shoes|shoe\s+rack|bicycle|boxes).*(?:hallway|corridor|stairwell|outside\s+door))"
        ),
        "de do tai hanh lang thang bo sanh loi thoat hiem thong thoang khong can tro",
        "quy dinh khu vuc chung hanh lang va loi thoat hiem",
    ),
    # Điều 7: Tạm vắng có được miễn/ngừng phí dịch vụ không
    (
        re.compile(
            r"(?:di\s+cong\s+tac|ve\s+que|vang\s+nha|khong\s+o\s+nha).*(?:nhieu\s+ngay|thang|mien\s+phi|ngung\s+phi|tinh\s+phi|dong\s+phi|dich\s+vụ|dich\s+vu)|"
            r"(?:khai\s+bao\s+|bao\s+)?tam\s+vang.*(?:ngung|dung|phi|dich\s+vu|tu\s+dong)|temporary\s+absence|"
            r"(?:away|absent|vacant).*(?:months?|long\s+time).*(?:service\s+fee|stop\s+fee|billing)"
        ),
        "bao tam vang va ngung dich vu dung chuc nang bao tam vang ghi ngay bat dau ngay du kien tro lai tung chinh sach doi chieu dieu kien",
        "bao tam vang va ngung dich vu",
    ),
    # Điều 12: Bàn giao giữa kỳ / đổi chủ / đổi người chịu phí
    (
        re.compile(
            r"(?:ban\s+can\s+ho|chuyen\s+nhuong|sang\s+ten|doi\s+chu).*(?:giua\s+thang|giua\s+ky|ai\s+dong\s+phi|chia\s+phi)|"
            r"ban\s+giao\s+giua\s+ky|doi\s+nguoi\s+chiu\s+phi|"
            r"mid\s*-?\s*(?:cycle|month)\s+handover|change\s+fee\s+payer"
        ),
        "ban giao giua ky doi nguoi chiu phi thanh toan moc ban giao",
        "ban giao giua ky va xac dinh nguoi chiu phi",
    ),
    # Điều 11: Biên bản bàn giao khi nhận nhà / chuyển ra (chỉ số, chìa khóa, thẻ)
    (
        re.compile(
            r"(?:nhan\s+ban\s+giao\s+can\s+ho.*(?:ghi|can|gi)|chot\s+chi\s+so\s+dien\s+nuoc.*(?:chuyen|ban\s+giao)|"
            r"chuyen\s+(?:vao|ra).*(?:chia\s+khoa|chi\s+so|the)|bien\s+ban\s+ban\s+giao|"
            r"(?:move\s+in|move\s+out|handover).*(?:meter|keys|checklist))"
        ),
        "bien ban ban giao chuyen vao chuyen ra chi so dien nuoc chia khoa the ra vao the xe",
        "thu tuc lap bien ban ban giao can ho",
    ),
    # Điều 10: Hợp đồng thuê chồng nhau / sai ngày ký & bàn giao
    (
        re.compile(
            r"(?:trung\s+(?:ngay|thoi\s+gian)\s+thue|hop\s+dong\s+thue.*(?:chong|gia\s+han|thanh\s+ly)|"
            r"ngay\s+ky.*khac\s+ngay\s+(?:thue|ban\s+giao)|overlapping\s+lease|lease.*mismatched\s+dates)"
        ),
        "hop dong thue gia han thanh ly khoang thue chong nhau ngay ky ngay ban giao doi chieu",
        "doi chieu thoi han va gia han hop dong thue",
    ),
    # Điều 14: Nhà thầu đổi người / thêm thợ / đổi khung giờ
    (
        re.compile(
            r"(?:doi\s+tho|them\s+tho|thay\s+nhan\s+cong|nha\s+thau.*(?:doi\s+nguoi|khung\s+gio|khu\s+vuc)|"
            r"contractor.*(?:change\s+worker|replace\s+worker|time\s+slot|zone))"
        ),
        "nha thau doi nguoi doi khu vuc cap nhat danh sach khung gio lam viec",
        "cap nhat danh sach nhan su va khung gio nha thau",
    ),
    # Điều 13: Khách đến chơi đổi giờ hoặc hủy
    (
        re.compile(
            r"(?:khach.*(?:doi\s+gio|doi\s+lich|huy\s+hen)|ban\s+den\s+choi.*doi\s+lich|"
            r"(?:visitor|guest).*(?:reschedule|cancel|change\s+time))"
        ),
        "dang ky khach doi lich den huy cap nhat dang ky",
        "quy trinh dang ky va thay doi lich khach",
    ),
    # Điều 15: Bãi xe hết chỗ / danh sách chờ
    (
        re.compile(
            r"(?:het\s+(?:cho(?:\s+dau)?|suat\s+gui|slot)|bai\s+xe.*(?:day|kin|het\s+cho|cho)|danh\s+sach\s+cho|"
            r"parking.*(?:full|waitlist|waiting\s+list|invitation))"
        ),
        "dang ky gui xe khi con hoac het cho danh sach cho loi moi nhan suat het hieu luc",
        "dang ky gui xe khi con hoac het cho",
    ),
    # Điều 16: Đổi xe / đổi biển số / ngừng gửi xe
    (
        re.compile(
            r"(?:mua\s+xe\s+moi.*(?:doi|the)|doi\s+bien\s+so|ban\s+xe.*ngung\s+gui|ngung\s+gui\s+xe|"
            r"(?:change|swap|stop)\s+(?:vehicle|car|motorbike).*parking)"
        ),
        "doi xe ngung gui xe xe cu xe moi tinh trang the thoi diem de nghi",
        "cap nhat doi xe hoac ngung gui xe",
    ),
    # Điều 17: Mất thẻ xe / cấp lại thẻ xe
    (
        re.compile(
            r"(?:(?:roi|mat|that\s+lac)\s+the\s+(?:gui\s+)?xe|khoa\s+the\s+(?:gui\s+)?xe|lam\s+lai\s+the\s+(?:gui\s+)?xe|"
            r"lost\s+(?:my\s+)?parking\s+card|replace\s+parking\s+card)"
        ),
        "mat the gui xe hoac can cap lai bao ngay cho dau moi the loai the khoa hoac thu hoi",
        "mat the gui xe hoac can cap lai",
    ),
    # Điều 18: Tra soát lượt gửi xe tính sai phí
    (
        re.compile(
            r"(?:tru\s+sai\s+tien\s+gui\s+xe|tinh\s+(?:nham|sai)\s+phi\s+(?:gui\s+)?xe|cuoc\s+giu\s+xe\s+sai|"
            r"(?:wrong|overcharged)\s+parking\s+fee|parking\s+dispute)"
        ),
        "tra soat luot gui xe tinh sai ma the bien so khung gio ra vao chung tu",
        "tra soat phi luot gui xe",
    ),
    # Điều 33: Chuyển khoản quên ghi mã / sai nội dung chuyển khoản
    (
        re.compile(
            r"(?:quen\s+ghi\s+ma|chuyen\s+(?:khoan|tien).*(?:khong\s+ghi|thieu|without|sai\s+noi\s+dung|chua\s+(?:tru\s+no|cap\s+nhat|ghi\s+nhan))|"
            r"forgot.*(?:invoice|code).*transfer|transfer.*without.*(?:invoice|code)|missing\s+(?:invoice\s+)?reference)"
        ),
        "chuyen khoan thieu ma hoa don chua ghi nhan chung tu giao dich doi soat",
        "doi soat giao dich chuyen khoan thieu ma",
    ),
    # Điều 34: Thanh toán dư / đóng thừa / trả thừa / đóng hai lần / phiếu hoàn tiền
    (
        re.compile(
            r"(?:\bdong\s+(?:du|thua|hai\s+lan)\b|chuyen\s+thua\s+tien|\btra\s+thua\b|hoan\s+tien(?:\s+du)?|phieu\s+hoan\s+tien|"
            r"overpaid|paid\s+twice|extra\s+payment\s+refund|refund\s+voucher)"
        ),
        "thanh toan mot phan khoan tra thua ke toan xac minh phan bo hoan tien nguoi co quyen xac nhan",
        "xu ly thanh toan mot phan va khoan tra thua hoan tien",
    ),
    # Điều 35: Điều chỉnh hóa đơn kỳ đã khóa
    (
        re.compile(
            r"(?:sua\s+hoa\s+don\s+ky\s+da\s+chot|(?:dieu\s+chinh|khoan\s+thu).*ky\s+(?:ke\s+toan\s+|hoa\s+don\s+)?da\s+(?:khoa|chot)|thang\s+cu\s+da\s+(?:khoa|chot)|"
            r"adjust.*(?:closed|locked)\s+period)"
        ),
        "de nghi dieu chinh khoan thu ky da khoa ke toan giu ho so goc trinh phuong an",
        "de nghi dieu chinh khoan thu ky da khoa",
    ),
    # Điều 31: Tải hóa đơn điện tử PDF / XML
    (
        re.compile(
            r"(?:tai\s+(?:file\s+)?(?:hoa\s+don|pdf|xml)|hoa\s+don\s+do|xuat\s+xml|e\s*-?\s*invoice\s+(?:pdf|xml)|download\s+invoice)"
        ),
        "tai hoa don dien tu pdf xml muc cong no va hoa don",
        "tai hoa don dien tu dinh dang PDF va XML",
    ),
    # Điều 30: Hai mức phí trong cùng một kỳ hóa đơn
    (
        re.compile(
            r"(?:(?:doi|ap\s+dung)\s+(?:don\s+gia|muc\s+phi|bieu\s+gia)(?:\s+moi)?.*giua\s+(?:thang|ky)|"
            r"giua\s+(?:thang|ky).*(?:doi|ap\s+dung).*(?:don\s+gia|muc\s+phi|bieu\s+gia)|"
            r"hai\s+(?:muc|don)\s+(?:phi|gia).*(?:cung|mot)\s+(?:ky|thang)|"
            r"(?:mot|trong)\s+ky.*hai\s+(?:muc|don)\s+(?:phi|gia)|"
            r"two\s+(?:fee\s+)?rates.*same\s+(?:month|period))"
        ),
        "hai muc phi trong cung ky ngay hieu luc quy tac chia theo thoi gian tach tung khoang hieu luc giu ma hoa don",
        "hai muc phi trong cung ky hoa don",
    ),
    # Điều 21 & Điều 22: Đặt tiện ích chờ cọc / hủy lịch / hoàn cọc tiện ích
    (
        re.compile(
            r"(?:cho\s+du\s+(?:tien\s+)?coc|het\s+han\s+giu\s+suat|chua\s+du\s+coc.*dat\s+(?:san|tien\s+ich)|"
            r"booking.*deposit\s+hold)"
        ),
        "dat tien ich trang thai cho du tien coc kiem tra tien coc het han giu suat",
        "dat tien ich va thoi han nop tien coc giu suat",
    ),
    (
        re.compile(
            r"(?:huy\s+(?:san|dat\s+cho|lich\s+dat)|doi\s+gio\s+dat\s+san|hoan\s+coc\s+(?:dat\s+san|tien\s+ich)|"
            r"cancel.*amenity.*refund)"
        ),
        "huy lich doi gio dat tien ich dung han doi chieu hoan tra tien coc",
        "huy lich doi gio va hoan coc tien ich",
    ),
    # Điều 27 & Điều 28: Khẩn cấp & mất điện nước thang máy
    (
        re.compile(
            r"(?:chay\s+no|khoi\s+lua|ro\s+(?:ri\s+)?khi\s+gas|nguy\s+hiem\s+tuc\s+thoi|"
            r"fire|gas\s+leak|immediate\s+danger|emergency\s+contact)"
        ),
        "bao su co khan cap nguy hiem tuc thoi lien he dau moi truc khan cap",
        "xu ly su co khan cap nguy hiem tuc thoi",
    ),
    (
        re.compile(
            r"(?:cup\s+dien|cup\s+nuoc|mat\s+dien|mat\s+nuoc|thang\s+may\s+(?:hong|dung|gian\s+doan)).*(?:xem|thong\s+bao|o\s+dau)?|"
            r"(?:power|water)\s+(?:outage|cut)|elevator\s+outage"
        ),
        "mat dien mat nuoc thang may gian doan ban tin thong bao van hanh cong cu dan",
        "theo doi thong bao mat dien nuoc va thang may",
    ),
    # Điều 5 & Điều 9: Thêm căn hộ thứ 2 / mã kích hoạt hết hạn / hồ sơ cần bổ sung
    (
        re.compile(
            r"(?:mua\s+them\s+can|can\s+(?:ho\s+)?thu\s+hai|them\s+can\s+ho\s+vao\s+tai\s+khoan|"
            r"add\s+(?:another|second)\s+(?:unit|apartment))"
        ),
        "tai khoan hien co can them can ho dang nhap gui lien ket can ho khong lap tai khoan moi",
        "lien ket them can ho vao tai khoan hien co",
    ),
    (
        re.compile(
            r"(?:het\s+han\s+kich\s+hoat|ma\s+kich\s+hoat\s+(?:qua\s+han|het\s+han)|link\s+kich\s+hoat\s+hong|"
            r"expired\s+activation)"
        ),
        "kich hoat tai khoan sau khi duoc duyet qua han de nghi cap lai chinh ho so do",
        "cap lai thong tin kich hoat tai khoan het han",
    ),
    (
        re.compile(
            r"(?:ho\s+so.*(?:can\s+bo\s+sung|nop\s+them\s+giay\s+to)|bo\s+sung\s+ho\s+so\s+cho\s+duyet|"
            r"dossier.*supplement|needs\s+supplement)"
        ),
        "ho so cho duyet can bo sung doc muc can bo sung gui vao ho so hien tai",
        "bo sung tai lieu cho ho so dang cho duyet",
    ),
    # Điều 4 & Điều 8: Thấy căn hộ nhưng không thấy hóa đơn / thu hồi ủy quyền
    (
        re.compile(
            r"(?:thay\s+(?:ten\s+)?can\s+ho.*(?:khong\s+thay|chua\s+co)\s+(?:muc\s+)?hoa\s+don|khong\s+xem\s+duoc\s+hoa\s+don|"
            r"see\s+(?:apartment|unit).*cannot\s+see\s+invoice)"
        ),
        "xem hoa don va ho so dung can ho kiem tra khu do thi can da chon quyen tai chinh",
        "kiem tra quyen tai chinh de xem hoa don can ho",
    ),
    # Điều 39 & Điều 40: Sự cố vẫn còn sau khi đóng / nhiều cư dân báo trùng
    (
        re.compile(
            r"(?:sua\s+xong\s+van\s+(?:hong|ro|chua\s+het)|(?:dong\s+phieu|hoan\s+thanh).*van\s+(?:bi|hong|con|ro|ri)|phuc\s+tra|"
            r"(?:still\s+broken|issue\s+persists).*(?:closed|resolved)|request\s+recheck)"
        ),
        "su co van con sau khi co ket qua mo dung yeu cau da giai quyet hoac da dong van con su co tinh trang con ton tai",
        "su co van con sau khi co ket qua de nghi xem lai",
    ),
    (
        re.compile(
            r"(?:nhieu\s+(?:nha|nguoi|cu\s+dan)\s+(?:cung\s+)?(?:bao|gui\s+phan\s+anh).*(?:su\s+co|chung)|phan\s+anh\s+trung|"
            r"multiple\s+residents\s+report.*same\s+issue|duplicate\s+report)"
        ),
        "nhieu cu dan bao cung mot su co chung lien ket phan anh trung ho so goc ma rieng",
        "xu ly khi nhieu cu dan bao cung mot su co",
    ),
    # Điều 41: Bưu phẩm nhờ nhận hộ & bưu phẩm hỏng/thất lạc
    (
        re.compile(
            r"(?:nho\s+(?:nguoi\s+nha|ban|hang\s+xom)\s+(?:lay|nhan)\s+(?:do|hang|buu\s+pham)|nhan\s+ho\s+buu\s+pham|"
            r"(?:someone|friend)\s+pick\s+up.*parcel)"
        ),
        "nhan buu pham tai quay nhan ho can cu uy quyen hop le con hieu luc",
        "uy quyen nhan ho buu pham tai quay le tan",
    ),
    (
        re.compile(
            r"(?:\bbuu\s+pham|\bkien\s+hang|\bgoi\s+hang)\b.*\b(?:mop|vo|hong|rach|that\s+lac|bi\s+mat|chua\s+(?:duoc\s+)?giao)\b|"
            r"\b(?:damaged|crushed|lost|missing)\s+(?:parcel|package)\b"
        ),
        "buu pham hong that lac chua duoc giao bao tai quay ma theo doi lap ho so tra soat",
        "tra soat buu pham bi hong hoac that lac",
    ),
)

_CACHED_INDEXES: OrderedDict[tuple[Any, ...], "_CorpusIndex"] = OrderedDict()


@dataclass(frozen=True)
class QueryTransformResult:
    original_query: str
    sub_queries: list[str]
    perspectives: list[str]
    step_back_queries: list[str]

    @property
    def all_queries(self) -> list[str]:
        seen: set[str] = set()
        out: list[str] = []
        for item in [self.original_query, *self.sub_queries, *self.perspectives, *self.step_back_queries]:
            cleaned = " ".join(item.split())
            if cleaned and cleaned not in seen:
                seen.add(cleaned)
                out.append(cleaned)
        return out


@dataclass(frozen=True)
class HybridRetrievalResult:
    passages: list[dict[str, Any]]
    strategy: str
    transformed_queries: list[str] = field(default_factory=list)
    rrf_scores: list[float] = field(default_factory=list)


def _char_ngrams(text: str, ns: tuple[int, ...] = (3, 4)) -> list[str]:
    compact = re.sub(r"\s+", " ", text.strip())
    if not compact:
        return []
    grams: list[str] = []
    padded = f" {compact} "
    for n in ns:
        if len(padded) < n:
            continue
        for i in range(len(padded) - n + 1):
            grams.append(f"c{n}:{padded[i : i + n]}")
    return grams


def _passage_key(passage: Passage) -> tuple[Any, int]:
    return (getattr(passage.guide, "id", id(passage.guide)), passage.section_number, passage.text)


def _passage_terms(passage: Passage, title_terms: set[str]) -> set[str]:
    return passage.body_terms | passage.heading_terms | title_terms


def _query_info(query: str) -> tuple[str, list[str], set[str], bool]:
    folded_query, foreign_clock = expand_query_for_vietnamese_search(query)
    tokens = terms_in(folded_query)
    asks_for_clock_time = bool(
        foreign_clock
        or CLOCK_QUESTION.search(folded_query)
        or (CLOCK_WHEN.search(folded_query) and (CLOCK_ACCESS.search(folded_query) or FACILITIES.intersection(tokens)))
    )
    if asks_for_clock_time:
        tokens = [tok for tok in tokens if tok not in CLOCK_TERMS]
    return folded_query, tokens, set(tokens), asks_for_clock_time


def _rule_expansions(folded_query: str) -> tuple[list[str], list[str]]:
    perspectives: list[str] = []
    step_backs: list[str] = []
    for pattern, perspective_text, step_back_text in COLLOQUIAL_PERSPECTIVE_RULES:
        if pattern.search(folded_query):
            perspectives.append(perspective_text)
            step_backs.append(step_back_text)
    return perspectives, step_backs


def expand_colloquial_query_terms(query: str) -> set[str]:
    """Return canonical folded domain tokens for colloquial GreenCity queries (used by SEARCH & Hybrid RAG)."""
    folded_query, _ = expand_query_for_vietnamese_search(query)
    perspectives, _ = _rule_expansions(folded_query)
    extra: set[str] = set()
    for p in perspectives:
        extra.update(terms_in(p))
        extra.update(TOKEN.findall(p))
    return extra


def decompose_query(query: str, max_subqueries: int = 3) -> list[str]:
    """Sub-query decomposition adapted from rag-from-scratch Part 7.

    Only decomposes compound questions when at least 2 clauses represent distinct substantive intents
    (to preserve phrase coherence for single-topic questions such as 'Sửa chữa và nghiệm thu?').
    """
    cleaned = " ".join(query.split())
    if not cleaned:
        return []
    raw_parts = [part.strip(" ,;?.!") for part in DECOMPOSITION_SPLIT_RE.split(cleaned)]
    raw_parts = [part for part in raw_parts if part]
    if len(raw_parts) < 2:
        return [cleaned]

    clause_signals: list[tuple[str, set[str], set[str], bool, frozenset[str]]] = []
    for part in raw_parts:
        folded, _, topic_terms, is_clock = _query_info(part)
        persp, _ = _rule_expansions(folded)
        enriched = set(topic_terms)
        for p in persp:
            enriched.update(terms_in(p))
        clause_signals.append((part, enriched, enriched & NAMED_SUBJECTS, is_clock, frozenset(persp)))

    substantive = [
        (part, terms, subs, clk, pset)
        for part, terms, subs, clk, pset in clause_signals
        if len(terms) >= 3 or (subs and (clk or len(terms) >= 2))
    ]
    if len(substantive) < 2:
        return [cleaned]

    # Do not split multi-sentence questions whose clauses all map to the exact same rule perspective
    non_empty_psets = [pset for *_, pset in substantive if pset]
    if len(non_empty_psets) == len(substantive) and len(set(non_empty_psets)) == 1:
        return [cleaned]

    # Never split off a short attribute fragment (<= 5 words, e.g. 'nặng bao nhiêu kg', 'quy định an toàn ra sao')
    # that lacks its own domain concept/subject when <= 2 non-generic tokens or when clause 0 names a subject.
    first_has_subject = bool(substantive[0][2])
    for idx, (part, terms, _, _, pset) in enumerate(substantive):
        if (
            len(part.split()) <= 5
            and (len(terms - WEAK_GENERIC_TERMS) <= 2 or (idx > 0 and first_has_subject))
            and not (terms & (CONCEPTS | NAMED_SUBJECTS))
            and not pset
            and not DOC_CODE_QUERY_RE.search(part)
        ):
            return [cleaned]

    # Avoid splitting if two tiny fragments don't introduce distinct concepts/subjects/clock intents
    all_terms_overlap = set.intersection(*(t for _, t, _, _, _ in substantive[:2]))
    union_terms = set.union(*(t for _, t, _, _, _ in substantive[:2]))
    distinct_subjects = len({frozenset(s) for _, _, s, _, _ in substantive if s}) >= 2
    distinct_clock = len({clk for _, _, _, clk, _ in substantive}) >= 2
    low_overlap = len(all_terms_overlap) <= max(1, len(union_terms) // 4)
    if not (distinct_subjects or distinct_clock or low_overlap or len(substantive[0][0].split()) >= 4):
        return [cleaned]

    return [part for part, _, _, _, _ in substantive[:max_subqueries]]


def transform_query_deterministic(query: str) -> QueryTransformResult:
    """Multi-Query + Decomposition + Step-Back deterministic transformer (zero extra LLM latency)."""
    sub_queries = decompose_query(query)
    perspectives: list[str] = []
    step_backs: list[str] = []
    for candidate in [query, *sub_queries]:
        folded, _ = expand_query_for_vietnamese_search(candidate)
        p_list, sb_list = _rule_expansions(folded)
        for p in p_list:
            if p not in perspectives:
                perspectives.append(p)
        for sb in sb_list:
            if sb not in step_backs:
                step_backs.append(sb)
    return QueryTransformResult(
        original_query=query,
        sub_queries=sub_queries,
        perspectives=perspectives[:4],
        step_back_queries=step_backs[:3],
    )


def reciprocal_rank_fusion(
    ranked_lists: Iterable[list[Any]],
    *,
    k: int = RRF_K,
    key_fn: Callable[[Any], Any] = lambda item: item,
) -> list[tuple[Any, float]]:
    """Reciprocal Rank Fusion exact port of rag-from-scratch Cell 15 & qdrant/examples RRF(k=60)."""
    fused_scores: dict[Any, float] = {}
    exemplars: dict[Any, Any] = {}
    for docs in ranked_lists:
        for rank, doc in enumerate(docs):
            doc_key = key_fn(doc)
            if doc_key not in fused_scores:
                fused_scores[doc_key] = 0.0
                exemplars[doc_key] = doc
            fused_scores[doc_key] += 1.0 / (rank + k)
    return [
        (exemplars[doc_key], score)
        for doc_key, score in sorted(fused_scores.items(), key=lambda pair: (-pair[1], repr(pair[0])))
    ]


DOC_CODE_QUERY_RE = re.compile(r"\b([a-z]{2,5})\s*[-_]\s*(\d{4})\b", re.IGNORECASE)
MASTER_DOC_PREFIXES = frozenset(
    {"qd", "sop", "pl", "fm", "bc", "cl", "hs", "wi", "qc", "hd", "tb", "cs", "index"}
)
FORM_TEMPLATE_QUERY_RE = re.compile(
    r"\b(?:mau|bieu\s+mau|bien\s+ban|checklist|bang\s+kiem|so\s+theo\s+doi|bao\s+cao|ho\s+so)\b"
)
VND_FIGURE_RE = re.compile(r"\b\d{1,3}(?:\.\d{3})+\b")


class _CorpusIndex:
    """In-memory dual Hybrid Index: Inverted Okapi BM25 sparse + L2-normalized Dense TF-IDF + Lexical."""

    def __init__(self, guides: list["PortalContent"]) -> None:
        self.passages: list[Passage] = list(guide_passages(guides))
        self.large_corpus = len(self.passages) > 250
        self.title_terms_by_guide: dict[Any, set[str]] = {}
        self.title_phrases_by_guide: dict[Any, set[tuple[str, str]]] = {}
        self.doc_code_by_guide: dict[Any, str | None] = {}
        self.subject_mask: list[set[str]] = []

        bm25_tf: list[Counter[str]] = []
        bm25_doc_len: list[int] = []
        bm25_df: Counter[str] = Counter()

        raw_dense_tf: list[Counter[str]] = []
        dense_df: Counter[str] = Counter()

        lex_df: Counter[str] = Counter()
        self.lex_body_postings: dict[str, list[int]] = {}
        self.lex_head_postings: dict[str, list[int]] = {}
        self.lex_title_postings: dict[str, list[int]] = {}
        self.lex_phrase_postings: dict[tuple[str, str], list[int]] = {}

        for idx, p in enumerate(self.passages):
            gid = getattr(p.guide, "id", id(p.guide))
            if gid not in self.title_terms_by_guide:
                raw_title = getattr(p.guide, "title", "") or ""
                folded_title = fold(raw_title)
                t_toks = terms_in(SECTION_NUMBER.sub("", folded_title)) if raw_title else []
                self.title_terms_by_guide[gid] = set(t_toks)
                self.title_phrases_by_guide[gid] = set(zip(t_toks, t_toks[1:]))
                m_code = DOC_CODE_QUERY_RE.search(folded_title)
                self.doc_code_by_guide[gid] = f"{m_code.group(1)}-{m_code.group(2)}" if m_code else None
            t_terms = self.title_terms_by_guide[gid]
            t_phrases = self.title_phrases_by_guide[gid]
            d_code = self.doc_code_by_guide[gid]

            self.subject_mask.append((NAMED_SUBJECTS & p.body_terms) or p.heading_terms)

            lex_terms_union = (
                (p.body_terms | p.heading_terms | t_terms)
                if self.large_corpus
                else (p.body_terms | p.heading_terms)
            )
            for term in lex_terms_union:
                lex_df[term] += 1
            for term in p.body_terms:
                self.lex_body_postings.setdefault(term, []).append(idx)
            for term in p.heading_terms:
                self.lex_head_postings.setdefault(term, []).append(idx)
            if self.large_corpus:
                for term in t_terms - p.heading_terms:
                    self.lex_title_postings.setdefault(term, []).append(idx)
            for phr in (p.phrases | t_phrases) if self.large_corpus else p.phrases:
                self.lex_phrase_postings.setdefault(phr, []).append(idx)

            # Sparse BM25 document bag (weighted: heading x2, title x1..2, body x1)
            sparse_bag: Counter[str] = Counter()
            for term in p.body_terms:
                sparse_bag[term] += 1
            for term in p.heading_terms:
                sparse_bag[term] += 2
            for term in t_terms:
                sparse_bag[term] += 2 if self.large_corpus else 1
            for phrase in (p.phrases | t_phrases) if self.large_corpus else p.phrases:
                sparse_bag[f"{phrase[0]}_{phrase[1]}"] += 1
            if d_code:
                sparse_bag[f"doccode:{d_code}"] += 6
            bm25_tf.append(sparse_bag)
            doc_len = sum(sparse_bag.values()) or 1
            bm25_doc_len.append(doc_len)
            for term in sparse_bag:
                bm25_df[term] += 1

            # Dense Concept + Subword/Bigram vector components
            dense_terms = p.body_terms | p.heading_terms | t_terms
            dense_bag: Counter[str] = Counter()
            if self.large_corpus:
                for term in dense_terms:
                    dense_bag[f"tok:{term}"] += 2.2
                    if len(term) >= 4 and " " not in term:
                        dense_bag[f"p4:{term[:4]}"] += 0.7
                for a, b in p.phrases | t_phrases:
                    dense_bag[f"bg:{a}_{b}"] += 1.4
                if d_code:
                    dense_bag[f"code:{d_code}"] += 4.5
            else:
                folded_full = fold(
                    f"{getattr(p.guide, 'title', '') or ''} {p.section or ''} {p.text}"
                )
                for gram in _char_ngrams(folded_full):
                    dense_bag[gram] += 0.6
                for term in dense_terms:
                    dense_bag[f"tok:{term}"] += 2.0
                if d_code:
                    dense_bag[f"code:{d_code}"] += 4.0
            raw_dense_tf.append(dense_bag)
            for feat in dense_bag:
                dense_df[feat] += 1

        n_docs = max(len(self.passages), 1)
        avg_doc_len = (sum(bm25_doc_len) / n_docs) if self.passages else 1.0
        self.bm25_idf: dict[str, float] = {
            term: math.log((n_docs - df + 0.5) / (df + 0.5) + 1.0)
            for term, df in bm25_df.items()
        }
        self.dense_idf: dict[str, float] = {
            feat: math.log((n_docs + 1.0) / (df + 1.0)) + 1.0
            for feat, df in dense_df.items()
        }
        self.lex_weights: dict[str, float] = {
            term: (1.0 + math.log((1.0 + n_docs) / (1.0 + df))) * (2.0 if term in CONCEPTS else 1.0)
            for term, df in lex_df.items()
        }

        k1, b = 1.5, 0.75
        self.bm25_postings: dict[str, list[tuple[int, float]]] = {}
        for idx, tf_map in enumerate(bm25_tf):
            dl = bm25_doc_len[idx]
            norm_k = k1 * (1.0 - b + b * dl / avg_doc_len)
            for term, tf in tf_map.items():
                w = self.bm25_idf[term] * (tf * (k1 + 1.0)) / (tf + norm_k)
                self.bm25_postings.setdefault(term, []).append((idx, w))

        self.dense_postings: dict[str, list[tuple[int, float]]] = {}
        for idx, bag in enumerate(raw_dense_tf):
            vec = {feat: tf * self.dense_idf[feat] for feat, tf in bag.items()}
            norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
            for feat, val in vec.items():
                self.dense_postings.setdefault(feat, []).append((idx, val / norm))

    def search_bm25(
        self,
        query_tokens: list[str],
        *,
        raw_text: str = "",
        allowed_subjects: set[str] | None = None,
        top_k: int = 12,
    ) -> list[tuple[int, float]]:
        if not self.passages or not query_tokens:
            return []
        q_terms = list(query_tokens)
        q_terms.extend(f"{a}_{b}" for a, b in zip(query_tokens, query_tokens[1:]))
        for m in DOC_CODE_QUERY_RE.finditer(raw_text):
            q_terms.append(f"doccode:{m.group(1).lower()}-{m.group(2)}")

        acc: dict[int, float] = {}
        for term in q_terms:
            for idx, weight in self.bm25_postings.get(term, ()):
                if allowed_subjects and not (allowed_subjects & self.subject_mask[idx]):
                    continue
                acc[idx] = acc.get(idx, 0.0) + weight
        if not acc:
            return []
        scored = sorted(acc.items(), key=lambda item: (-item[1], item[0]))
        return scored[:top_k]

    def search_dense(
        self,
        folded_text: str,
        query_tokens: list[str],
        *,
        allowed_subjects: set[str] | None = None,
        top_k: int = 12,
        min_cosine: float = 0.08,
    ) -> list[tuple[int, float]]:
        if not self.passages:
            return []
        q_bag: Counter[str] = Counter()
        if self.large_corpus:
            for tok in query_tokens:
                q_bag[f"tok:{tok}"] += 2.2
                if len(tok) >= 4 and " " not in tok:
                    q_bag[f"p4:{tok[:4]}"] += 0.7
            for a, b in zip(query_tokens, query_tokens[1:]):
                q_bag[f"bg:{a}_{b}"] += 1.4
        else:
            for gram in _char_ngrams(folded_text):
                q_bag[gram] += 0.6
            for tok in query_tokens:
                q_bag[f"tok:{tok}"] += 2.0
        for m in DOC_CODE_QUERY_RE.finditer(folded_text):
            q_bag[f"code:{m.group(1).lower()}-{m.group(2)}"] += 4.5

        q_vec = {feat: weight * self.dense_idf.get(feat, 1.0) for feat, weight in q_bag.items() if feat in self.dense_postings}
        q_norm = math.sqrt(sum(v * v for v in q_vec.values()))
        if q_norm <= 0.0:
            return []

        acc: dict[int, float] = {}
        for feat, w in q_vec.items():
            qn = w / q_norm
            for idx, d_val in self.dense_postings[feat]:
                if allowed_subjects and not (allowed_subjects & self.subject_mask[idx]):
                    continue
                acc[idx] = acc.get(idx, 0.0) + qn * d_val

        scored = [(idx, dot) for idx, dot in acc.items() if dot >= min_cosine]
        scored.sort(key=lambda item: (-item[1], item[0]))
        return scored[:top_k]

    def search_lexical(
        self,
        query_tokens: list[str],
        *,
        allowed_subjects: set[str] | None = None,
        top_k: int = 10,
    ) -> list[Passage]:
        if not self.passages or not query_tokens:
            return []
        topic_terms = set(query_tokens)
        if allowed_subjects:
            pool = [
                p for idx, p in enumerate(self.passages)
                if allowed_subjects & self.subject_mask[idx]
            ]
            return [p for _, p in rank_passages(pool, query_tokens, topic_terms)[:top_k]]

        n_docs = len(self.passages)
        default_w = 1.0 + math.log(1.0 + n_docs)
        scores: dict[int, float] = {}
        seen_union: dict[int, set[str]] = {}
        for term in topic_terms:
            w = self.lex_weights.get(term, default_w * (2.0 if term in CONCEPTS else 1.0))
            for idx in self.lex_body_postings.get(term, ()):
                scores[idx] = scores.get(idx, 0.0) + 2.0 * w
                seen_union.setdefault(idx, set()).add(term)
            for idx in self.lex_head_postings.get(term, ()):
                scores[idx] = scores.get(idx, 0.0) + 2.0 * w
                seen_union.setdefault(idx, set()).add(term)
            if self.large_corpus:
                for idx in self.lex_title_postings.get(term, ()):
                    scores[idx] = scores.get(idx, 0.0) + 0.75 * w
                    seen_union.setdefault(idx, set()).add(term)

        for idx, matched_terms in seen_union.items():
            scores[idx] += sum(
                self.lex_weights.get(t, default_w * (2.0 if t in CONCEPTS else 1.0))
                for t in matched_terms
            )

        for phr in set(zip(query_tokens, query_tokens[1:])):
            for idx in self.lex_phrase_postings.get(phr, ()):
                if idx in scores:
                    scores[idx] += 3.0

        ranked_idx = sorted(scores.items(), key=lambda item: (-item[1], item[0]))[:top_k]
        return [self.passages[idx] for idx, _ in ranked_idx]


def _get_corpus_index(guides: list["PortalContent"]) -> _CorpusIndex:
    key = tuple(
        (
            gid,
            getattr(g, "version", 1),
            len(getattr(g, "body", "") or "") if isinstance(gid, UUID) else hash((getattr(g, "title", "") or "", getattr(g, "body", "") or "")),
        )
        for g in guides
        for gid in (getattr(g, "id", id(g)),)
    )
    cached = _CACHED_INDEXES.get(key)
    if cached is not None:
        _CACHED_INDEXES.move_to_end(key)
        return cached
    index = _CorpusIndex(guides)
    _CACHED_INDEXES[key] = index
    if len(_CACHED_INDEXES) > MAX_CACHED_CORPUS:
        _CACHED_INDEXES.popitem(last=False)
    return index


def _grade_candidate_crag(
    passage: Passage,
    title_terms: set[str],
    allowed_evidence_terms: set[str],
    orig_evidence: set[str],
    *,
    raw_clause: str,
    asks_for_clock_time: bool,
    subjects: set[str],
    has_perspective_match: bool,
    orig_topic_count: int,
) -> bool:
    """Corrective RAG (rag-from-scratch Part 16): reject off-subject or zero-evidence noise."""
    if asks_for_clock_time:
        # Clock questions are strictly handled by clock_passages; never leak non-clock passages
        return False
    if subjects and not (subjects & ((NAMED_SUBJECTS & passage.body_terms) or passage.heading_terms)):
        return False
    all_terms = _passage_terms(passage, title_terms)
    matched = allowed_evidence_terms & all_terms
    if not matched:
        return False
    if not has_perspective_match:
        substantive_hits = matched - WEAK_GENERIC_TERMS
        if "dien" in substantive_hits and not ({"tu", "thoai"} & allowed_evidence_terms):
            raw_p_full = f"{getattr(passage.guide, 'title', '') or ''} {passage.section or ''} {passage.text}".lower()
            if "điện" in raw_clause.lower():
                if not re.search(r"\bđiện(?!\s+(?:tử|thoại)\b)\b", raw_p_full):
                    substantive_hits = substantive_hits - {"dien"}
            elif not re.search(r"\bdien(?!\s+(?:tu|thoai)\b)\b", fold(raw_p_full)):
                substantive_hits = substantive_hits - {"dien"}
        if not substantive_hits:
            return False
    if not has_perspective_match and orig_topic_count >= 2:
        has_concept = bool(substantive_hits & (CONCEPTS | NAMED_SUBJECTS))
        orig_substantive = len((allowed_evidence_terms & orig_evidence) - WEAK_GENERIC_TERMS)
        if not has_concept and _has_vietnamese_diacritics(raw_clause):
            raw_words = re.findall(r"[0-9a-zA-ZÀ-ỹđĐ]+", raw_clause.lower())
            raw_substantive = [w for w in raw_words if fold(w) in substantive_hits]
            raw_passage = f"{getattr(passage.guide, 'title', '') or ''} {passage.section or ''} {passage.text}".lower()
            raw_passage_words = set(re.findall(r"[0-9a-zA-ZÀ-ỹđĐ]+", raw_passage))
            accented_hits = [w for w in raw_substantive if w in raw_passage_words]
            if not accented_hits:
                return False
            if orig_substantive >= 3 and len(accented_hits) == 1 and len(raw_words) >= 5:
                return False
        elif (
            orig_substantive >= 3
            and len(substantive_hits) == 1
            and not has_concept
            and not (substantive_hits & passage.heading_terms)
        ):
            return False
    return True


def _retrieve_single_intent(
    index: _CorpusIndex,
    raw_clause: str,
) -> tuple[list[tuple[Passage, float]], list[str]]:
    """Run Query Transformation + Hybrid BM25/Dense RRF + CRAG for a single clause."""
    folded_orig, orig_tokens, orig_topic_terms, asks_for_clock_time = _query_info(raw_clause)
    if not orig_topic_terms:
        return [], []

    explicit_doc_codes = {
        f"{m.group(1).lower()}-{m.group(2)}"
        for m in DOC_CODE_QUERY_RE.finditer(raw_clause)
        if m.group(1).lower() in MASTER_DOC_PREFIXES
    }
    if explicit_doc_codes:
        visible_codes = {c for c in index.doc_code_by_guide.values() if c}
        if visible_codes and not (explicit_doc_codes & visible_codes):
            return [], [folded_orig]

    asks_fee_rate = bool(
        re.search(
            r"\b(?:bao\s+nhieu|bieu\s+gia|bieu\s+phi|muc\s+phi|don\s+gia|dat\s+coc|tien\s+coc|ky\s+quy|tinh\s+phi|phi\s+cap\s+lai)\b",
            folded_orig,
        )
        or {"muc phi", "tien coc"} & orig_topic_terms
    )
    asks_form_template = bool(FORM_TEMPLATE_QUERY_RE.search(folded_orig))
    subjects = orig_topic_terms & (NAMED_SUBJECTS if (asks_for_clock_time or asks_fee_rate) else FACILITIES)
    strict_clock_crag = asks_for_clock_time
    # Strictly preserve clock_passages semantics (multi-facility abstention, qualifiers, conflicting hours)
    if asks_for_clock_time:
        filtered = index.passages
        if subjects:
            filtered = [
                p for p in filtered
                if subjects & ((NAMED_SUBJECTS & p.body_terms) or p.heading_terms)
            ]
        ranked = rank_passages(filtered, orig_tokens, orig_topic_terms)
        clock_hits = clock_passages(ranked, orig_topic_terms)
        if clock_hits:
            return [(p, float(score)) for score, p in clock_hits[:3]], [folded_orig]
        if not index.large_corpus or bool(FACILITIES & orig_topic_terms):
            return [], [folded_orig]
        strict_clock_crag = False

    perspectives, step_backs = _rule_expansions(folded_orig)
    query_variants: list[tuple[str, list[str]]] = [(folded_orig, orig_tokens)]
    evidence_terms = set(orig_topic_terms)
    for variant in (*perspectives, *step_backs):
        v_tokens = terms_in(variant)
        if v_tokens:
            query_variants.append((variant, v_tokens))
            evidence_terms.update(v_tokens)

    cand_k = 10 if index.large_corpus else 5
    ranked_lists: list[list[Passage]] = []
    for variant_text, variant_tokens in query_variants:
        bm25_hits = index.search_bm25(
            variant_tokens,
            raw_text=variant_text,
            allowed_subjects=subjects or None,
            top_k=cand_k,
        )
        if bm25_hits:
            ranked_lists.append([index.passages[idx] for idx, _ in bm25_hits])
        dense_hits = index.search_dense(variant_text, variant_tokens, allowed_subjects=subjects or None, top_k=cand_k)
        if dense_hits:
            ranked_lists.append([index.passages[idx] for idx, _ in dense_hits])

        # Include exact section-aware lexical ranker from GreenCity baseline inside RRF
        lex_hits = index.search_lexical(variant_tokens, allowed_subjects=subjects or None, top_k=cand_k)
        if lex_hits:
            ranked_lists.append(lex_hits)

    if not ranked_lists:
        return [], [vt for vt, _ in query_variants]

    fused = reciprocal_rank_fusion(ranked_lists, k=RRF_K, key_fn=_passage_key)

    # CRAG filtering + strict qualifier check (e.g. tre em vs nguoi lon)
    verified: list[tuple[Passage, float]] = []
    for passage, score in fused:
        gid = getattr(passage.guide, "id", id(passage.guide))
        t_terms = index.title_terms_by_guide.get(gid, set())
        if not _grade_candidate_crag(
            passage,
            t_terms,
            evidence_terms,
            orig_topic_terms,
            raw_clause=raw_clause,
            asks_for_clock_time=strict_clock_crag,
            subjects=subjects,
            has_perspective_match=bool(perspectives),
            orig_topic_count=len(orig_topic_terms),
        ):
            continue
        adj_score = score
        if index.large_corpus:
            sec_str = (passage.section or "").strip()
            if sec_str.startswith("Mục 0."):
                adj_score *= 0.75
            d_code = index.doc_code_by_guide.get(gid) or ""
            prefix = d_code.split("-", 1)[0] if "-" in d_code else ""
            if prefix in {"fm", "bc", "cl", "hs"} and not asks_form_template and d_code not in explicit_doc_codes:
                adj_score *= 0.80
            elif prefix in {"qd", "qc", "pl", "sop", "cs"} and not asks_form_template:
                adj_score *= 1.08
            if asks_fee_rate:
                if d_code in {"pl-1101", "pl-0302", "pl-0602"} or "triệu vnđ" in passage.text.lower():
                    adj_score *= 0.72
                elif VND_FIGURE_RE.search(passage.text):
                    adj_score *= 1.25
            query_nums = {t for t in orig_topic_terms if t.isdigit()}
            if query_nums and (query_nums <= (passage.body_terms | passage.heading_terms)):
                adj_score *= 1.30
            direct_cov = len(orig_topic_terms & (passage.body_terms | passage.heading_terms)) / max(
                len(orig_topic_terms), 1
            )
            adj_score *= 1.0 + 0.25 * direct_cov
        verified.append((passage, adj_score))

    if index.large_corpus and len(verified) > 1:
        verified.sort(key=lambda pair: (-pair[1], repr(_passage_key(pair[0]))))

    return verified, [vt for vt, _ in query_variants]


def hybrid_retrieve_passages(
    guides: list["PortalContent"],
    query: str,
    *,
    limit: int = 3,
    use_hybrid: bool = True,
) -> HybridRetrievalResult:
    """Execute Hybrid RAG (Query Transform -> BM25 + Dense Prefetch -> RRF -> CRAG)."""
    if not guides or not query or not query.strip():
        return HybridRetrievalResult(passages=[], strategy="HYBRID_RRF_CRAG" if use_hybrid else "LEXICAL")

    if not use_hybrid:
        from app.services.assistant_knowledge_search import relevant_passages_lexical

        return HybridRetrievalResult(
            passages=relevant_passages_lexical(guides, query)[:limit],
            strategy="LEXICAL",
        )

    transform = transform_query_deterministic(query)
    index = _get_corpus_index(guides)

    if len(transform.sub_queries) > 1:
        sub_results: list[list[tuple[Passage, float]]] = []
        variants_log: list[str] = []
        for sub_q in transform.sub_queries:
            hits, variants = _retrieve_single_intent(index, sub_q)
            variants_log.extend(variants)
            if hits:
                sub_results.append(hits)

        if not sub_results:
            return HybridRetrievalResult(
                passages=[],
                strategy="HYBRID_RRF_CRAG",
                transformed_queries=transform.all_queries,
            )

        # Interleave top passage(s) from each sub-query so multi-clause questions always cover every intent
        interleaved: list[tuple[Passage, float]] = []
        seen_keys: set[tuple[Any, ...]] = set()
        max_depth = max(len(r) for r in sub_results)
        for depth in range(max_depth):
            for bucket in sub_results:
                if depth < len(bucket):
                    p, score = bucket[depth]
                    pkey = _passage_key(p)
                    if pkey not in seen_keys:
                        seen_keys.add(pkey)
                        interleaved.append((p, score))
                if len(interleaved) >= limit:
                    break
            if len(interleaved) >= limit:
                break

        return HybridRetrievalResult(
            passages=[
                {"guide": p.guide, "section": p.section, "text": p.text}
                for p, _ in interleaved[:limit]
            ],
            strategy="HYBRID_RRF_CRAG",
            transformed_queries=transform.all_queries,
            rrf_scores=[round(score, 6) for _, score in interleaved[:limit]],
        )

    single_hits, _ = _retrieve_single_intent(index, query)
    top_hits = single_hits[:limit]
    return HybridRetrievalResult(
        passages=[
            {"guide": p.guide, "section": p.section, "text": p.text}
            for p, _ in top_hits
        ],
        strategy="HYBRID_RRF_CRAG",
        transformed_queries=transform.all_queries,
        rrf_scores=[round(score, 6) for _, score in top_hits],
    )


def build_qdrant_rbac_filter(
    tenant_id: UUID | str | None,
    site_id: UUID | str | None,
    building_ids: Iterable[UUID | str] = (),
    unit_id: UUID | str | None = None,
) -> dict[str, Any]:
    """Fail-closed Qdrant Filter propagating GreenCity tenant/site/building/unit RBAC (qdrant/examples)."""
    if not tenant_id or not site_id:
        raise ValueError("tenant_id and site_id are required for Qdrant RBAC filter")

    must: list[dict[str, Any]] = [
        {"key": "tenant_id", "match": {"value": str(tenant_id)}},
        {"key": "site_id", "match": {"value": str(site_id)}},
        {"key": "status", "match": {"value": "PUBLISHED"}},
        {"key": "assistant_knowledge", "match": {"value": True}},
    ]

    clean_buildings = sorted({str(b) for b in building_ids if b})
    if clean_buildings:
        must.append(
            {
                "should": [
                    {"is_null": {"key": "building_id"}},
                    {"key": "building_id", "match": {"any": clean_buildings}},
                ]
            }
        )
    else:
        must.append({"is_null": {"key": "building_id"}})

    if unit_id:
        must.append(
            {
                "should": [
                    {"is_null": {"key": "unit_id"}},
                    {"key": "unit_id", "match": {"value": str(unit_id)}},
                ]
            }
        )
    else:
        must.append({"is_null": {"key": "unit_id"}})

    return {"must": must}


def build_qdrant_hybrid_query_payload(
    dense_vector: list[float],
    sparse_indices: list[int],
    sparse_values: list[float],
    rbac_filter: dict[str, Any],
    *,
    prefetch_limit: int = 20,
    limit: int = 5,
    rrf_k: int = RRF_K,
) -> dict[str, Any]:
    """Build Qdrant Universal Query API (/points/query) Hybrid RRF request with top-level filter propagation."""
    return {
        "prefetch": [
            {"query": list(dense_vector), "using": "dense", "limit": prefetch_limit},
            {
                "query": {"indices": list(sparse_indices), "values": list(sparse_values)},
                "using": "sparse_bm25",
                "limit": prefetch_limit,
            },
        ],
        "query": {"fusion": "rrf", "rrf": {"k": rrf_k}},
        "filter": rbac_filter,
        "limit": limit,
        "with_payload": True,
    }
