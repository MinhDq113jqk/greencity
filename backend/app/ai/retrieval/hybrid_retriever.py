from __future__ import annotations

from collections import Counter, OrderedDict, defaultdict
from dataclasses import dataclass, field
import heapq
import math
import re
from typing import TYPE_CHECKING, Any, Callable, Iterable
from uuid import UUID

from app.ai.retrieval.query_transform import (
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

WEAK_GENERIC_TERMS = frozenset(
    "ap ban bao ben biet buoc cach can cao chinh cho chung cong cu cung cuu dan "
    "dieu dinh don du dung gia gio giup greenassistant greencity hai hanh he hien "
    "ho hom hoi huong it khoan khu khong kiem lam loai long ly mai may moi muc "
    "muon nam nay ngay nguoi nha nhieu noi phai phan phi qua quan quy sai sau "
    "thang thap thay theo thi thoi thong thu thuc tien tin tinh toa toi tra trinh "
    "tro trong truoc tu van vi viec vui xem xin xoa".split()
)

DECOMPOSITION_SPLIT_RE = re.compile(
    r"(?:\?\s+|;\s+|\s+(?:và|cùng\s+với|ngoài\s+ra|đồng\s+thời|and|also)\s+|그리고\s+|また\s+)",
    re.IGNORECASE,
)

COLLOQUIAL_PERSPECTIVE_RULES: tuple[tuple[re.Pattern[str], str, str], ...] = (
    (
        re.compile(
            r"(?:khoan\s+tuong|dap\s+tuong|dong\s+dinh|dong\s+ke|lam\s+noi\s+that|tho\s+moc|on\s+ao.*(?:thi\s+cong|sua)|"
            r"sua\s+nha.*xin\s+phep|cai\s+tao.*(?:tieng\s+on|ky\s+thuat)|drill.*wall|noisy.*renovation|renovation\s+approval)"
        ),
        "sua chua can ho cai tao can ho tieng on tac dong ky thuat xin chap thuan thi cong",
        "quy trinh sua chua can ho va xin chap thuan thi cong",
    ),
    (
        re.compile(
            r"(?:sua\s+(?:nha|can\s+ho)\s+xong.*(?:coc|hoan)|lay\s+lai\s+(?:tien\s+)?coc\s+(?:thi\s+cong|sua)|"
            r"nghiem\s+thu.*hoan\s+coc|finish.*renovation.*deposit|renovation\s+deposit\s+refund)"
        ),
        "nghiem thu thi cong sua chua can ho khong con ton tai hoan tien coc thi cong",
        "nghiem thu sau thi cong va hoan tra tien coc",
    ),
    (
        re.compile(
            r"(?:chuyen.*(?:tu\s+lanh|sofa|giuong|tu\s+quan\s+ao|may\s+giat|ban\s+ghe|do\s+nang|noi\s+that)|"
            r"do\s+cong\s+kenh|muon\s+thang\s+hang|dung\s+thang\s+hang|cho\s+do\s+lon|"
            r"move.*(?:sofa|fridge|furniture|appliances)|bulky\s+items|freight\s+elevator)"
        ),
        "van chuyen do lon cong kenh dang ky tuyen van chuyen khung gio thang hang",
        "dang ky van chuyen hang hoa cong kenh va thang hang",
    ),
    (
        re.compile(
            r"(?:de\s+(?:giay|dep|ke\s+giay|xe\s+dap|thung|do\s+dac|rac|chau\s+cay).*(?:hanh\s+lang|truoc\s+cua|cua\s+can\s+ho|thang\s+bo|sanh)|"
            r"(?:bay|chan)\s*(?:o|ngoai)?\s*(?:hanh\s+lang|loi\s+thoat\s+hiem|thang\s+bo)|"
            r"(?:shoes|shoe\s+rack|bicycle|boxes).*(?:hallway|corridor|stairwell|outside\s+door))"
        ),
        "de do tai hanh lang thang bo sanh loi thoat hiem thong thoang khong can tro",
        "quy dinh khu vuc chung hanh lang va loi thoat hiem",
    ),
    (
        re.compile(
            r"(?:di\s+cong\s+tac|ve\s+que|vang\s+nha|khong\s+o\s+nha).*(?:nhieu\s+ngay|thang|mien\s+phi|ngung\s+phi|tinh\s+phi|dong\s+phi|dich\s+vụ|dich\s+vu)|"
            r"(?:khai\s+bao\s+|bao\s+)?tam\s+vang.*(?:ngung|dung|phi|dich\s+vu|tu\s+dong)|temporary\s+absence|"
            r"(?:away|absent|vacant).*(?:months?|long\s+time).*(?:service\s+fee|stop\s+fee|billing)"
        ),
        "bao tam vang va ngung dich vu dung chuc nang bao tam vang ghi ngay bat dau ngay du kien tro lai tung chinh sach doi chieu dieu kien",
        "bao tam vang va ngung dich vu",
    ),
    (
        re.compile(
            r"(?:ban\s+can\s+ho|chuyen\s+nhuong|sang\s+ten|doi\s+chu).*(?:giua\s+thang|giua\s+ky|ai\s+dong\s+phi|chia\s+phi)|"
            r"ban\s+giao\s+giua\s+ky|doi\s+nguoi\s+chiu\s+phi|"
            r"mid\s*-?\s*(?:cycle|month)\s+handover|change\s+fee\s+payer"
        ),
        "ban giao giua ky doi nguoi chiu phi thanh toan moc ban giao",
        "ban giao giua ky va xac dinh nguoi chiu phi",
    ),
    (
        re.compile(
            r"(?:nhan\s+ban\s+giao\s+can\s+ho.*(?:ghi|can|gi)|chot\s+chi\s+so\s+dien\s+nuoc.*(?:chuyen|ban\s+giao)|"
            r"chuyen\s+(?:vao|ra).*(?:chia\s+khoa|chi\s+so|the)|bien\s+ban\s+ban\s+giao|"
            r"(?:move\s+in|move\s+out|handover).*(?:meter|keys|checklist))"
        ),
        "bien ban ban giao chuyen vao chuyen ra chi so dien nuoc chia khoa the ra vao the xe",
        "thu tuc lap bien ban ban giao can ho",
    ),
    (
        re.compile(
            r"(?:trung\s+(?:ngay|thoi\s+gian)\s+thue|hop\s+dong\s+thue.*(?:chong|gia\s+han|thanh\s+ly)|"
            r"ngay\s+ky.*khac\s+ngay\s+(?:thue|ban\s+giao)|overlapping\s+lease|lease.*mismatched\s+dates)"
        ),
        "hop dong thue gia han thanh ly khoang thue chong nhau ngay ky ngay ban giao doi chieu",
        "doi chieu thoi han va gia han hop dong thue",
    ),
    (
        re.compile(
            r"(?:doi\s+tho|them\s+tho|thay\s+nhan\s+cong|nha\s+thau.*(?:doi\s+nguoi|khung\s+gio|khu\s+vuc)|"
            r"contractor.*(?:change\s+worker|replace\s+worker|time\s+slot|zone))"
        ),
        "nha thau doi nguoi doi khu vuc cap nhat danh sach khung gio lam viec",
        "cap nhat danh sach nhan su va khung gio nha thau",
    ),
    (
        re.compile(
            r"(?:khach.*(?:doi\s+gio|doi\s+lich|huy\s+hen)|ban\s+den\s+choi.*doi\s+lich|"
            r"(?:visitor|guest).*(?:reschedule|cancel|change\s+time))"
        ),
        "dang ky khach doi lich den huy cap nhat dang ky",
        "quy trinh dang ky va thay doi lich khach",
    ),
    (
        re.compile(
            r"(?:het\s+(?:cho(?:\s+dau)?|suat\s+gui|slot)|bai\s+xe.*(?:day|kin|het\s+cho|cho)|danh\s+sach\s+cho|"
            r"parking.*(?:full|waitlist|waiting\s+list|invitation))"
        ),
        "dang ky gui xe khi con hoac het cho danh sach cho loi moi nhan suat het hieu luc",
        "dang ky gui xe khi con hoac het cho",
    ),
    (
        re.compile(
            r"(?:mua\s+xe\s+moi.*(?:doi|the)|doi\s+bien\s+so|ban\s+xe.*ngung\s+gui|ngung\s+gui\s+xe|"
            r"(?:change|swap|stop)\s+(?:vehicle|car|motorbike).*parking)"
        ),
        "doi xe ngung gui xe xe cu xe moi tinh trang the thoi diem de nghi",
        "cap nhat doi xe hoac ngung gui xe",
    ),
    (
        re.compile(
            r"(?:(?:roi|mat|that\s+lac)\s+the\s+(?:gui\s+)?xe|khoa\s+the\s+(?:gui\s+)?xe|lam\s+lai\s+the\s+(?:gui\s+)?xe|"
            r"lost\s+(?:my\s+)?parking\s+card|replace\s+parking\s+card)"
        ),
        "mat the gui xe hoac can cap lai bao ngay cho dau moi the loai the khoa hoac thu hoi",
        "mat the gui xe hoac can cap lai",
    ),
    (
        re.compile(
            r"(?:tru\s+sai\s+tien\s+gui\s+xe|tinh\s+(?:nham|sai)\s+phi\s+(?:gui\s+)?xe|cuoc\s+giu\s+xe\s+sai|"
            r"(?:wrong|overcharged)\s+parking\s+fee|parking\s+dispute)"
        ),
        "tra soat luot gui xe tinh sai ma the bien so khung gio ra vao chung tu",
        "tra soat phi luot gui xe",
    ),
    (
        re.compile(
            r"(?:quen\s+ghi\s+ma|chuyen\s+(?:khoan|tien).*(?:khong\s+ghi|thieu|without|sai\s+noi\s+dung|chua\s+(?:tru\s+no|cap\s+nhat|ghi\s+nhan))|"
            r"forgot.*(?:invoice|code).*transfer|transfer.*without.*(?:invoice|code)|missing\s+(?:invoice\s+)?reference)"
        ),
        "chuyen khoan thieu ma hoa don chua ghi nhan chung tu giao dich doi soat",
        "doi soat giao dich chuyen khoan thieu ma",
    ),
    (
        re.compile(
            r"(?:\bdong\s+(?:du|thua|hai\s+lan)\b|chuyen\s+thua\s+tien|\btra\s+thua\b|hoan\s+tien(?:\s+du)?|phieu\s+hoan\s+tien|"
            r"overpaid|paid\s+twice|extra\s+payment\s+refund|refund\s+voucher)"
        ),
        "thanh toan mot phan khoan tra thua ke toan xac minh phan bo hoan tien nguoi co quyen xac nhan",
        "xu ly thanh toan mot phan va khoan tra thua hoan tien",
    ),
    (
        re.compile(
            r"(?:sua\s+hoa\s+don\s+ky\s+da\s+chot|(?:dieu\s+chinh|khoan\s+thu).*ky\s+(?:ke\s+toan\s+|hoa\s+don\s+)?da\s+(?:khoa|chot)|thang\s+cu\s+da\s+(?:khoa|chot)|"
            r"adjust.*(?:closed|locked)\s+period)"
        ),
        "de nghi dieu chinh khoan thu ky da khoa ke toan giu ho so goc trinh phuong an",
        "de nghi dieu chinh khoan thu ky da khoa",
    ),
    (
        re.compile(
            r"(?:tai\s+(?:file\s+)?(?:hoa\s+don|pdf|xml)|hoa\s+don\s+do|xuat\s+xml|e\s*-?\s*invoice\s+(?:pdf|xml)|download\s+invoice)"
        ),
        "tai hoa don dien tu pdf xml muc cong no va hoa don",
        "tai hoa don dien tu dinh dang PDF va XML",
    ),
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
    (
        re.compile(
            r"(?:thay\s+(?:ten\s+)?can\s+ho.*(?:khong\s+thay|chua\s+co)\s+(?:muc\s+)?hoa\s+don|khong\s+xem\s+duoc\s+hoa\s+don|"
            r"see\s+(?:apartment|unit).*cannot\s+see\s+invoice)"
        ),
        "xem hoa don va ho so dung can ho kiem tra khu do thi can da chon quyen tai chinh",
        "kiem tra quyen tai chinh de xem hoa don can ho",
    ),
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
    (
        re.compile(
            r"(?:(?:mo|dang\s+ky|kinh\s+doanh).*(?:phong\s+gym|phong\s+tap|yoga|fitness).*(?:chong\s+rung|cach\s+am|dba|tieng\s+on|san\s+cao\s+su)|"
            r"(?:chong\s+rung|giam\s+chan|55\s*dba).*(?:phong\s+gym|phong\s+tap|shophouse))"
        ),
        "dieu kien doi voi phong gym yoga pilates san giam chan cao su 25mm 50mm 55 dba qcvn 26 2010",
        "quy dinh dang ky cap phep van hanh co so gym fitness chong rung cach am",
    ),
    (
        re.compile(
            r"(?:(?:spa|tham\s+my|phong\s+kham|nha\s+thuoc).*(?:xam\s+lan|laser|chat\s+thai\s+y\s+te|giay\s+phep\s+kham|gpp)|"
            r"spa\s+khong\s+xam\s+lan|rac\s+thai\s+y\s+te.*(?:spa|tham\s+my|phong\s+kham))"
        ),
        "phan tach spa cham soc sac dep khong xam lan phong kham tham my xam lan nha thuoc chat thai y te gpp",
        "quy dinh phan tach spa khong xam lan phong kham tham my va nha thuoc",
    ),
    (
        re.compile(
            r"(?:(?:dang\s+ky|mo\s+tai\s+khoan).*(?:ho\s+kinh\s+doanh|co\s+so\s+kinh\s+doanh|merchant|cua\s+hang).*(?:tai\s+quay|ma\s+moi|kich\s+hoat)|"
            r"ma\s+moi.*(?:merchant|kinh\s+doanh|counter)|doi\s+nguoi\s+dai\s+dien.*(?:co\s+so|kinh\s+doanh|ben\s+thue))"
        ),
        "tiep nhan dang ky truc tiep tai quay cap ma moi merchant counter 72 gio kich hoat doi nguoi dai dien ben thue moi",
        "quy trinh tiep nhan dang ky truc tiep cap ma moi merchant va cap phep hoat dong",
    ),
    (
        re.compile(
            r"(?:the\s+nhan\s+(?:su|vien).*(?:cua\s+hang|co\s+so\s+kinh\s+doanh|shophouse|merchant)|"
            r"han\s+muc\s+the\s+nhan\s+su|ma\s+the\s+msc)"
        ),
        "cap phat gia han thu hoi the nhan su co so kinh doanh msc max staff cards nhac han truoc 7 ngay",
        "quy trinh cap phat gia han va thu hoi the nhan su co so kinh doanh",
    ),
    (
        re.compile(
            r"(?:de\s+xuat\s+mo\s+(?:them\s+)?(?:tien\s+ich|cua\s+hang|sieu\s+thi|nha\s+thuoc)|"
            r"(?:binh\s+chon|ung\s+ho).*moc\s+khao\s+sat|moc\s+khao\s+sat\s+20\s+can\s+ho|"
            r"mot\s+can\s+ho\s+mot\s+phieu.*tien\s+ich)"
        ),
        "tiep nhan de xuat mo tien ich binh chon nhu cau cu dan 01 can ho 01 phieu moc khao sat 20 can ho",
        "quy trinh tiep nhan de xuat mo tien ich va binh chon nhu cau cu dan",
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
    reranker: str = "NONE"
    parent_texts: list[str] = field(default_factory=list)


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
    folded_query, _ = expand_query_for_vietnamese_search(query)
    perspectives, _ = _rule_expansions(folded_query)
    extra: set[str] = set()
    for p in perspectives:
        extra.update(terms_in(p))
        extra.update(TOKEN.findall(p))
    return extra


def decompose_query(query: str, max_subqueries: int = 3) -> list[str]:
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

    non_empty_psets = [pset for *_, pset in substantive if pset]
    if len(non_empty_psets) == len(substantive) and len(set(non_empty_psets)) == 1:
        return [cleaned]

    first_has_subject = bool(substantive[0][2])
    for idx, (part, terms, subs, clk, pset) in enumerate(substantive):
        if idx > 0 and first_has_subject and not subs and (clk or len(part.split()) <= 6) and not DOC_CODE_QUERY_RE.search(part):
            return [cleaned]
        if (
            len(part.split()) <= 5
            and (len(terms - WEAK_GENERIC_TERMS) <= 2 or (idx > 0 and first_has_subject))
            and not (terms & (CONCEPTS | NAMED_SUBJECTS))
            and not pset
            and not DOC_CODE_QUERY_RE.search(part)
        ):
            return [cleaned]

    all_terms_overlap = set.intersection(*(t for _, t, _, _, _ in substantive[:2]))
    union_terms = set.union(*(t for _, t, _, _, _ in substantive[:2]))
    distinct_subjects = len({frozenset(s) for _, _, s, _, _ in substantive if s}) >= 2
    distinct_clock = len({clk for _, _, _, clk, _ in substantive}) >= 2
    low_overlap = len(all_terms_overlap) <= max(1, len(union_terms) // 4)
    if not (distinct_subjects or distinct_clock or low_overlap or len(substantive[0][0].split()) >= 4):
        return [cleaned]

    return [part for part, _, _, _, _ in substantive[:max_subqueries]]


def transform_query_deterministic(query: str) -> QueryTransformResult:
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

    def __init__(self, guides: list["PortalContent"]) -> None:
        self.passages: list[Passage] = list(guide_passages(guides))
        self.large_corpus = len(self.passages) > 250
        self.title_terms_by_guide: dict[Any, set[str]] = {}
        self.title_phrases_by_guide: dict[Any, set[tuple[str, str]]] = {}
        self.doc_code_by_guide: dict[Any, str | None] = {}
        self.subject_mask: list[set[str]] = []
        self.parent_text_by_section: dict[tuple[Any, int], str] = {}
        sec_acc: dict[tuple[Any, int], list[str]] = defaultdict(list)
        sec_head_map: dict[tuple[Any, int], str | None] = {}
        for p in self.passages:
            skey = (getattr(p.guide, "id", id(p.guide)), p.section_number)
            if skey not in sec_head_map:
                sec_head_map[skey] = p.section
            sec_acc[skey].append(p.text)
        for skey, lines in sec_acc.items():
            head = sec_head_map.get(skey)
            joined = "\n".join(lines)
            self.parent_text_by_section[skey] = (f"{head}\n{joined}" if head else joined)[:2200]

        if not self.large_corpus:
            self._init_small_corpus()
        else:
            self._init_large_corpus()

    def parent_text_for(self, passage: Passage) -> str:
        skey = (getattr(passage.guide, "id", id(passage.guide)), passage.section_number)
        return self.parent_text_by_section.get(skey, passage.text)

    def _init_small_corpus(self) -> None:
        bm25_tf: list[dict[str, int]] = []
        bm25_doc_len: list[int] = []
        bm25_df: Counter[str] = Counter()
        raw_dense_tf: list[dict[str, float]] = []
        dense_df: Counter[str] = Counter()
        lex_df: Counter[str] = Counter()

        self.lex_body_postings = defaultdict(list)
        self.lex_head_postings = defaultdict(list)
        self.lex_title_postings = defaultdict(list)
        self.lex_phrase_postings = defaultdict(list)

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
            d_code = self.doc_code_by_guide[gid]

            self.subject_mask.append((NAMED_SUBJECTS & p.body_terms) or p.heading_terms)
            lex_df.update(p.body_terms | p.heading_terms)
            for term in p.body_terms:
                self.lex_body_postings[term].append(idx)
            for term in p.heading_terms:
                self.lex_head_postings[term].append(idx)
            for phr in p.phrases:
                self.lex_phrase_postings[phr].append(idx)

            sparse_bag: dict[str, int] = {}
            for term in p.body_terms:
                sparse_bag[term] = 1
            for term in p.heading_terms:
                sparse_bag[term] = sparse_bag.get(term, 0) + 2
            for term in t_terms:
                sparse_bag[term] = sparse_bag.get(term, 0) + 1
            for a, b in p.phrases:
                pk = f"{a}_{b}"
                sparse_bag[pk] = sparse_bag.get(pk, 0) + 1
            if d_code:
                dk = f"doccode:{d_code}"
                sparse_bag[dk] = sparse_bag.get(dk, 0) + 6
            bm25_tf.append(sparse_bag)
            bm25_doc_len.append(sum(sparse_bag.values()) or 1)
            bm25_df.update(sparse_bag.keys())

            dense_bag: dict[str, float] = {}
            folded_full = fold(f"{getattr(p.guide, 'title', '') or ''} {p.section or ''} {p.text}")
            for gram in _char_ngrams(folded_full):
                dense_bag[gram] = dense_bag.get(gram, 0.0) + 0.6
            for term in p.body_terms | p.heading_terms | t_terms:
                dense_bag[f"tok:{term}"] = 2.0
            if d_code:
                dense_bag[f"code:{d_code}"] = 4.0
            raw_dense_tf.append(dense_bag)
            dense_df.update(dense_bag.keys())

        n_docs = max(len(self.passages), 1)
        avg_doc_len = (sum(bm25_doc_len) / n_docs) if self.passages else 1.0
        self.bm25_idf = {
            term: math.log((n_docs - df + 0.5) / (df + 0.5) + 1.0)
            for term, df in bm25_df.items()
        }
        self.dense_idf = {
            feat: math.log((n_docs + 1.0) / (df + 1.0)) + 1.0
            for feat, df in dense_df.items()
        }
        self.lex_weights = {
            term: (1.0 + math.log((1.0 + n_docs) / (1.0 + df))) * (2.0 if term in CONCEPTS else 1.0)
            for term, df in lex_df.items()
        }

        k1, b = 1.5, 0.75
        self.bm25_postings = defaultdict(list)
        for idx, tf_map in enumerate(bm25_tf):
            norm_k = k1 * (1.0 - b + b * bm25_doc_len[idx] / avg_doc_len)
            for term, tf in tf_map.items():
                w = self.bm25_idf[term] * (tf * 2.5) / (tf + norm_k)
                self.bm25_postings[term].append((idx, w))

        self.dense_postings = defaultdict(list)
        for idx, bag in enumerate(raw_dense_tf):
            vec = {feat: tf * self.dense_idf[feat] for feat, tf in bag.items()}
            norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
            for feat, val in vec.items():
                self.dense_postings[feat].append((idx, val / norm))

    def _init_large_corpus(self) -> None:
        self.guide_spans: dict[Any, list[int]] = defaultdict(list)
        self.passage_gid: list[Any] = []
        self.lex_body_postings: dict[str, list[int]] = defaultdict(list)
        self.lex_head_postings: dict[str, list[int]] = defaultdict(list)
        self.passage_p4_postings: dict[str, list[tuple[int, int]]] = defaultdict(list)
        self.title_guide_postings: dict[str, list[Any]] = defaultdict(list)
        self.title_phrase_guide_postings: dict[tuple[str, str], list[Any]] = defaultdict(list)
        self.title_p4_guide_postings: dict[str, list[tuple[Any, int]]] = defaultdict(list)
        self.code_guide_postings: dict[str, list[Any]] = defaultdict(list)

        term_df: Counter[str] = Counter()
        p4_df: Counter[str] = Counter()
        code_df: Counter[str] = Counter()
        doc_lens: list[int] = [1] * len(self.passages)
        guide_title_p4_counts: dict[Any, Counter[str]] = {}
        passage_extra_terms: list[set[str]] = []
        passage_extra_phr_cnt: list[int] = []
        passage_p4_counts: list[dict[str, int]] = []

        lex_body = self.lex_body_postings
        lex_head = self.lex_head_postings
        p4_post = self.passage_p4_postings
        sub_mask = self.subject_mask
        p_gids = self.passage_gid
        g_spans = self.guide_spans

        seen_guides: set[Any] = set()
        for idx, p in enumerate(self.passages):
            gid = getattr(p.guide, "id", id(p.guide))
            p_gids.append(gid)
            g_spans[gid].append(idx)
            if gid not in seen_guides:
                seen_guides.add(gid)
                raw_title = getattr(p.guide, "title", "") or ""
                folded_title = fold(raw_title)
                t_toks = terms_in(SECTION_NUMBER.sub("", folded_title)) if raw_title else []
                t_set = set(t_toks)
                t_phr = set(zip(t_toks, t_toks[1:]))
                m_code = DOC_CODE_QUERY_RE.search(folded_title)
                d_code = f"{m_code.group(1)}-{m_code.group(2)}" if m_code else None
                self.title_terms_by_guide[gid] = t_set
                self.title_phrases_by_guide[gid] = t_phr
                self.doc_code_by_guide[gid] = d_code
                t_p4_cnt = Counter(t[:4] for t in t_set if len(t) >= 4 and " " not in t)
                guide_title_p4_counts[gid] = t_p4_cnt
                for t in t_set:
                    self.title_guide_postings[t].append(gid)
                for phr in t_phr:
                    self.title_phrase_guide_postings[phr].append(gid)
                for p4, cnt in t_p4_cnt.items():
                    self.title_p4_guide_postings[p4].append((gid, cnt))
                if d_code:
                    self.code_guide_postings[d_code].append(gid)

        for gid, span in g_spans.items():
            m = len(span)
            for t in self.title_terms_by_guide[gid]:
                term_df[t] += m
            for p4 in guide_title_p4_counts[gid]:
                p4_df[p4] += m
            d_code = self.doc_code_by_guide[gid]
            if d_code:
                code_df[d_code] += m

        for idx, p in enumerate(self.passages):
            gid = p_gids[idx]
            t_set = self.title_terms_by_guide[gid]
            t_phr = self.title_phrases_by_guide[gid]
            t_p4_cnt = guide_title_p4_counts[gid]
            d_code = self.doc_code_by_guide[gid]

            b_terms = p.body_terms
            h_terms = p.heading_terms
            p_phr = p.phrases
            sub_mask.append((NAMED_SUBJECTS & b_terms) or h_terms)

            for term in b_terms:
                lex_body[term].append(idx)
            for term in h_terms:
                lex_head[term].append(idx)

            extra_terms = (b_terms | h_terms) - t_set
            passage_extra_terms.append(extra_terms)
            p4_extra_map: dict[str, int] = {}
            if extra_terms:
                term_df.update(extra_terms)
                for t in extra_terms:
                    if len(t) >= 4 and " " not in t:
                        p4 = t[:4]
                        p4_extra_map[p4] = p4_extra_map.get(p4, 0) + 1
                for p4, cnt in p4_extra_map.items():
                    p4_post[p4].append((idx, cnt))
                    if p4 not in t_p4_cnt:
                        p4_df[p4] += 1
            passage_p4_counts.append(p4_extra_map)

            overlap_phr = sum(1 for tp in t_phr if tp in p_phr) if t_phr else 0
            ex_phr_n = len(p_phr) - overlap_phr
            passage_extra_phr_cnt.append(ex_phr_n)

            dl = (
                len(b_terms)
                + 2 * len(h_terms)
                + 2 * len(t_set)
                + len(t_phr)
                + ex_phr_n
                + (6 if d_code else 0)
            )
            doc_lens[idx] = dl or 1

        n_docs = max(len(self.passages), 1)
        self.n_docs = n_docs
        avg_doc_len = (sum(doc_lens) / n_docs) if self.passages else 1.0
        self.bm25_norm_k = [1.5 * (0.25 + 0.75 * dl / avg_doc_len) for dl in doc_lens]
        log_fn = math.log
        sqrt_fn = math.sqrt
        self.term_df = term_df
        self.p4_df = p4_df
        self.code_df = code_df
        self.lex_weights = {
            term: (1.0 + log_fn((1.0 + n_docs) / (1.0 + df))) * (2.0 if term in CONCEPTS else 1.0)
            for term, df in term_df.items()
        }

        tok_idf = {t: log_fn((n_docs + 1.0) / (df + 1.0)) + 1.0 for t, df in term_df.items()}
        p4_idf = {p4: log_fn((n_docs + 1.0) / (df + 1.0)) + 1.0 for p4, df in p4_df.items()}
        code_idf = {c: log_fn((n_docs + 1.0) / (df + 1.0)) + 1.0 for c, df in code_df.items()}
        self.tok_idf = tok_idf
        self.p4_idf = p4_idf
        self.code_idf = code_idf
        self.bg_unit_idf = log_fn((n_docs + 1.0) / 4.0) + 1.0

        tok_sq = {t: (2.2 * v) ** 2 for t, v in tok_idf.items()}
        bg_unit_sq = (1.4 * self.bg_unit_idf) ** 2
        p4_unit_sq = {p4: (0.7 * v) ** 2 for p4, v in p4_idf.items()}
        code_sq = {c: (4.5 * v) ** 2 for c, v in code_idf.items()}

        guide_base_sq: dict[Any, float] = {}
        guide_p4_base_sq: dict[Any, float] = {}
        for gid in seen_guides:
            d_code = self.doc_code_by_guide[gid]
            t_p4_cnt = guide_title_p4_counts[gid]
            guide_p4_base_sq[gid] = sum((cnt * cnt) * p4_unit_sq[p4] for p4, cnt in t_p4_cnt.items())
            guide_base_sq[gid] = (
                sum(tok_sq[t] for t in self.title_terms_by_guide[gid])
                + len(self.title_phrases_by_guide[gid]) * bg_unit_sq
                + (code_sq[d_code] if d_code else 0.0)
            )

        inv_norms: list[float] = [1.0] * len(self.passages)
        for idx in range(len(self.passages)):
            gid = p_gids[idx]
            nsq = guide_base_sq[gid] + passage_extra_phr_cnt[idx] * bg_unit_sq + guide_p4_base_sq[gid]
            ex_t = passage_extra_terms[idx]
            if ex_t:
                nsq += sum(tok_sq[t] for t in ex_t)
            p4_ex = passage_p4_counts[idx]
            if p4_ex:
                t_p4_cnt = guide_title_p4_counts[gid]
                for p4, ex_c in p4_ex.items():
                    base_c = t_p4_cnt.get(p4, 0)
                    tot_c = base_c + ex_c
                    nsq += (tot_c * tot_c - base_c * base_c) * p4_unit_sq[p4]
            inv_norms[idx] = 1.0 / (sqrt_fn(nsq) or 1.0)
        self.dense_inv_norm = inv_norms
        self._bigram_cache: dict[tuple[str, str], frozenset[int]] = {}

    def _passage_bigram_hits(self, phr: tuple[str, str]) -> set[int]:
        cached = getattr(self, "_bigram_cache", None)
        if cached is not None and phr in cached:
            return set(cached[phr])
        a, b = phr
        sa = set(self.lex_body_postings.get(a, ())) | set(self.lex_head_postings.get(a, ()))
        if not sa:
            if cached is not None:
                cached[phr] = frozenset()
            return set()
        sb = set(self.lex_body_postings.get(b, ())) | set(self.lex_head_postings.get(b, ()))
        cands = sa & sb
        if not cands:
            if cached is not None:
                cached[phr] = frozenset()
            return set()
        passages = self.passages
        res = frozenset(idx for idx in cands if phr in passages[idx].phrases)
        if cached is not None:
            cached[phr] = res
        return set(res)

    def _bm25_idf_from_df(self, df: int) -> float:
        return math.log((self.n_docs - df + 0.5) / (df + 0.5) + 1.0)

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
        if not self.large_corpus:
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
            return sorted(acc.items(), key=lambda item: (-item[1], item[0]))[:top_k]

        acc: dict[int, float] = {}
        norm_k = self.bm25_norm_k
        sub_mask = self.subject_mask
        g_spans = self.guide_spans

        tok_q_mult = Counter(query_tokens)
        for tok, q_mult in tok_q_mult.items():
            df = self.term_df.get(tok, 0)
            if not df:
                continue
            idf = self._bm25_idf_from_df(df) * q_mult
            tf_map: dict[int, int] = {}
            for idx in self.lex_body_postings.get(tok, ()):
                tf_map[idx] = 1
            for idx in self.lex_head_postings.get(tok, ()):
                tf_map[idx] = tf_map.get(idx, 0) + 2
            for gid in self.title_guide_postings.get(tok, ()):
                for idx in g_spans[gid]:
                    tf_map[idx] = tf_map.get(idx, 0) + 2
            for idx, tf in tf_map.items():
                if allowed_subjects and not (allowed_subjects & sub_mask[idx]):
                    continue
                acc[idx] = acc.get(idx, 0.0) + idf * (tf * 2.5) / (tf + norm_k[idx])

        phr_q_mult = Counter(zip(query_tokens, query_tokens[1:]))
        for phr, q_mult in phr_q_mult.items():
            hit_set = self._passage_bigram_hits(phr)
            for gid in self.title_phrase_guide_postings.get(phr, ()):
                hit_set.update(g_spans[gid])
            if not hit_set:
                continue
            idf = self._bm25_idf_from_df(len(hit_set)) * q_mult
            for idx in hit_set:
                if allowed_subjects and not (allowed_subjects & sub_mask[idx]):
                    continue
                acc[idx] = acc.get(idx, 0.0) + idf * 2.5 / (1.0 + norm_k[idx])

        for m in DOC_CODE_QUERY_RE.finditer(raw_text):
            c = f"{m.group(1).lower()}-{m.group(2)}"
            df = self.code_df.get(c, 0)
            if not df:
                continue
            idf = self._bm25_idf_from_df(df)
            for gid in self.code_guide_postings.get(c, ()):
                for idx in g_spans[gid]:
                    if allowed_subjects and not (allowed_subjects & sub_mask[idx]):
                        continue
                    acc[idx] = acc.get(idx, 0.0) + idf * 15.0 / (6.0 + norm_k[idx])

        if not acc:
            return []
        return heapq.nsmallest(top_k, acc.items(), key=lambda item: (-item[1], item[0]))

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
        if not self.large_corpus:
            q_bag: Counter[str] = Counter()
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
            acc_s: dict[int, float] = {}
            for feat, w in q_vec.items():
                qn = w / q_norm
                for idx, d_val in self.dense_postings[feat]:
                    if allowed_subjects and not (allowed_subjects & self.subject_mask[idx]):
                        continue
                    acc_s[idx] = acc_s.get(idx, 0.0) + qn * d_val
            scored_small = [(idx, dot) for idx, dot in acc_s.items() if dot >= min_cosine]
            scored_small.sort(key=lambda item: (-item[1], item[0]))
            return scored_small[:top_k]

        q_tok_w: dict[str, float] = {}
        q_p4_w: dict[str, float] = {}
        q_bg_w: dict[tuple[str, str], float] = {}
        q_code_w: dict[str, float] = {}

        for tok in query_tokens:
            if tok in self.tok_idf:
                q_tok_w[tok] = q_tok_w.get(tok, 0.0) + 2.2
            if len(tok) >= 4 and " " not in tok:
                p4 = tok[:4]
                if p4 in self.p4_idf:
                    q_p4_w[p4] = q_p4_w.get(p4, 0.0) + 0.7
        q_bg_hits: dict[tuple[str, str], set[int]] = {}
        for phr in zip(query_tokens, query_tokens[1:]):
            if phr not in q_bg_hits:
                hits = self._passage_bigram_hits(phr)
                for gid in self.title_phrase_guide_postings.get(phr, ()):
                    hits.update(self.guide_spans[gid])
                q_bg_hits[phr] = hits
            if q_bg_hits[phr]:
                q_bg_w[phr] = q_bg_w.get(phr, 0.0) + 1.4
        for m in DOC_CODE_QUERY_RE.finditer(folded_text):
            c = f"{m.group(1).lower()}-{m.group(2)}"
            if c in self.code_idf:
                q_code_w[c] = q_code_w.get(c, 0.0) + 4.5

        bg_idf_val = self.bg_unit_idf
        q_norm_sq = (
            sum((w * self.tok_idf[t]) ** 2 for t, w in q_tok_w.items())
            + sum((w * self.p4_idf[p4]) ** 2 for p4, w in q_p4_w.items())
            + sum((w * bg_idf_val) ** 2 for w in q_bg_w.values())
            + sum((w * self.code_idf[c]) ** 2 for c, w in q_code_w.items())
        )
        if q_norm_sq <= 0.0:
            return []
        inv_q_norm = 1.0 / math.sqrt(q_norm_sq)

        raw_dot: dict[int, float] = {}
        g_spans = self.guide_spans
        for tok, qw in q_tok_w.items():
            idf = self.tok_idf[tok]
            prod = (qw * idf * inv_q_norm) * (2.2 * idf)
            hit_set = set(self.lex_body_postings.get(tok, ()))
            hit_set.update(self.lex_head_postings.get(tok, ()))
            for gid in self.title_guide_postings.get(tok, ()):
                hit_set.update(g_spans[gid])
            for idx in hit_set:
                raw_dot[idx] = raw_dot.get(idx, 0.0) + prod

        for p4, qw in q_p4_w.items():
            idf = self.p4_idf[p4]
            unit_prod = (qw * idf * inv_q_norm) * (0.7 * idf)
            for gid, cnt in self.title_p4_guide_postings.get(p4, ()):
                add_v = unit_prod * cnt
                for idx in g_spans[gid]:
                    raw_dot[idx] = raw_dot.get(idx, 0.0) + add_v
            for idx, cnt in self.passage_p4_postings.get(p4, ()):
                raw_dot[idx] = raw_dot.get(idx, 0.0) + unit_prod * cnt

        for phr, qw in q_bg_w.items():
            prod = (qw * bg_idf_val * inv_q_norm) * (1.4 * bg_idf_val)
            for idx in q_bg_hits[phr]:
                raw_dot[idx] = raw_dot.get(idx, 0.0) + prod

        for c, qw in q_code_w.items():
            idf = self.code_idf[c]
            prod = (qw * idf * inv_q_norm) * (4.5 * idf)
            for gid in self.code_guide_postings.get(c, ()):
                for idx in g_spans[gid]:
                    raw_dot[idx] = raw_dot.get(idx, 0.0) + prod

        inv_d = self.dense_inv_norm
        sub_mask = self.subject_mask
        scored: list[tuple[int, float]] = []
        for idx, val in raw_dot.items():
            if allowed_subjects and not (allowed_subjects & sub_mask[idx]):
                continue
            cos = val * inv_d[idx]
            if cos >= min_cosine:
                scored.append((idx, cos))
        scored = heapq.nsmallest(top_k, scored, key=lambda item: (-item[1], item[0]))
        return scored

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
        g_spans = self.guide_spans if self.large_corpus else None
        for term in topic_terms:
            w = self.lex_weights.get(term, default_w * (2.0 if term in CONCEPTS else 1.0))
            w2 = 2.0 * w
            w3 = 3.0 * w
            head_list = self.lex_head_postings.get(term, ())
            head_lookup = set(head_list) if head_list else ()
            t_scores: dict[int, float] = {}
            for idx in self.lex_body_postings.get(term, ()):
                t_scores[idx] = w3
            for idx in head_list:
                t_scores[idx] = t_scores[idx] + w2 if idx in t_scores else w3
            if self.large_corpus:
                w_title_only = 1.75 * w
                w_title_extra = 0.75 * w
                for gid in self.title_guide_postings.get(term, ()):
                    for idx in g_spans[gid]:
                        if idx not in head_lookup:
                            t_scores[idx] = t_scores[idx] + w_title_extra if idx in t_scores else w_title_only
            for idx, delta in t_scores.items():
                scores[idx] = scores.get(idx, 0.0) + delta

        for phr in set(zip(query_tokens, query_tokens[1:])):
            if not self.large_corpus:
                for idx in self.lex_phrase_postings.get(phr, ()):
                    if idx in scores:
                        scores[idx] += 3.0
            else:
                hit_phr = self._passage_bigram_hits(phr)
                for gid in self.title_phrase_guide_postings.get(phr, ()):
                    hit_phr.update(g_spans[gid])
                for idx in hit_phr:
                    if idx in scores:
                        scores[idx] += 3.0

        ranked_idx = heapq.nsmallest(top_k, scores.items(), key=lambda item: (-item[1], item[0]))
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
    if asks_for_clock_time:
        return False
    if subjects and not (subjects & ((NAMED_SUBJECTS & passage.body_terms) or passage.heading_terms)):
        return False
    if "phong doc sach" in subjects and "phòng độc" in passage.text.lower() and "phòng đọc" not in passage.text.lower():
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
            if orig_substantive >= 5 and len(accented_hits) <= 2:
                q_toks = terms_in(fold(raw_clause))
                q_bigrams = set(zip(q_toks, q_toks[1:]))
                if not (q_bigrams & passage.phrases):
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
        if bool(FACILITIES & orig_topic_terms) or re.search(
            r"\b(?:san\s+truot|ben\s+du\s+thuyen|cap\s+treo|bai\s+dap|rap\s+chieu|chieu\s+phim)\b",
            folded_orig,
        ):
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

        lex_hits = index.search_lexical(variant_tokens, allowed_subjects=subjects or None, top_k=cand_k)
        if lex_hits:
            ranked_lists.append(lex_hits)

    if not ranked_lists:
        return [], [vt for vt, _ in query_variants]

    fused = reciprocal_rank_fusion(ranked_lists, k=RRF_K, key_fn=_passage_key)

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

    if not verified and not strict_clock_crag and not explicit_doc_codes:
        anchor_concepts = sorted(orig_topic_terms & (CONCEPTS | NAMED_SUBJECTS))
        if len(anchor_concepts) >= 2:
            retry_text = " ".join(anchor_concepts)
            retry_lists: list[list[Passage]] = []
            retry_bm25 = index.search_bm25(anchor_concepts, raw_text=retry_text, allowed_subjects=subjects or None, top_k=cand_k * 2)
            if retry_bm25:
                retry_lists.append([index.passages[idx] for idx, _ in retry_bm25])
            retry_dense = index.search_dense(retry_text, anchor_concepts, allowed_subjects=subjects or None, top_k=cand_k * 2)
            if retry_dense:
                retry_lists.append([index.passages[idx] for idx, _ in retry_dense])
            if retry_lists:
                for passage, score in reciprocal_rank_fusion(retry_lists, k=RRF_K, key_fn=_passage_key):
                    gid = getattr(passage.guide, "id", id(passage.guide))
                    t_terms = index.title_terms_by_guide.get(gid, set())
                    if _grade_candidate_crag(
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
                        verified.append((passage, score * 0.92))

    if index.large_corpus and len(verified) > 1:
        verified.sort(key=lambda pair: (-pair[1], repr(_passage_key(pair[0]))))

    return verified, [vt for vt, _ in query_variants]


def _apply_external_hybrid_and_rerank(
    index: _CorpusIndex,
    guides: list["PortalContent"],
    query: str,
    base_candidates: list[dict[str, Any]],
    *,
    limit: int,
    session: Any = None,
    context: Any = None,
    settings: Any = None,
    preserve_interleaved: bool = False,
) -> tuple[list[dict[str, Any]], str, str]:
    from app.ai.clients.embedder import BgeM3EmbeddingClient
    from app.ai.clients.qdrant_store import QdrantVectorStoreClient, deterministic_sparse_bm25_vector
    from app.ai.clients.reranker import BgeRerankerClient, rerank_candidates_cross_feature
    from app.ai.retrieval.pg_bm25 import search_postgresql_bm25_chunks

    strategy_label = "HYBRID_RRF_CRAG"
    fused_external = False
    allowed_map: dict[UUID, "PortalContent"] = {
        g.id: g for g in guides if isinstance(getattr(g, "id", None), UUID)
    }
    folded_q, orig_tokens, orig_topics, asks_clock = _query_info(query)
    query_subjects = orig_topics & NAMED_SUBJECTS

    merged_by_key: OrderedDict[tuple[Any, Any, str], dict[str, Any]] = OrderedDict()
    for rank, item in enumerate(base_candidates):
        key = (getattr(item["guide"], "id", id(item["guide"])), item.get("section"), item["text"])
        entry = dict(item)
        entry["rrf_score"] = float(entry.get("rrf_score", 0.0)) + 1.0 / (rank + RRF_K)
        merged_by_key[key] = entry

    if not asks_clock and allowed_map and session is not None and context is not None:
        pg_hits = search_postgresql_bm25_chunks(session, context, allowed_map, orig_tokens, top_k=max(limit * 3, 8))
        if pg_hits:
            fused_external = True
            for rank, hit in enumerate(pg_hits):
                if query_subjects:
                    raw_hit_str = f"{hit['guide'].title} {hit.get('section') or ''} {hit['text']}"
                    if "phong doc sach" in query_subjects and "phòng độc" in raw_hit_str.lower() and "phòng đọc" not in raw_hit_str.lower():
                        continue
                    hit_terms = set(terms_in(fold(raw_hit_str)))
                    if not (query_subjects & hit_terms):
                        continue
                key = (hit["guide"].id, hit.get("section"), hit["text"])
                if key in merged_by_key:
                    merged_by_key[key]["rrf_score"] += 1.0 / (rank + RRF_K)
                else:
                    entry = dict(hit)
                    entry["rrf_score"] = (0.5 if base_candidates else 1.0) / (rank + RRF_K)
                    merged_by_key[key] = entry

    if not asks_clock and allowed_map and settings is not None and context is not None:
        qdrant_client = QdrantVectorStoreClient(
            getattr(settings, "ai_qdrant_url", None),
            getattr(settings, "ai_qdrant_collection", "greencity_guides"),
        )
        embed_client = BgeM3EmbeddingClient(
            getattr(settings, "ai_embedding_url", None),
            getattr(settings, "ai_embedding_model", "bge-m3"),
        )
        if qdrant_client.configured and embed_client.configured:
            vecs = embed_client.embed_texts_sync([query])
            if vecs and vecs[0]:
                sp_idx, sp_val = deterministic_sparse_bm25_vector(folded_q)
                building_ids = {
                    g.building_id for g in allowed_map.values() if getattr(g, "building_id", None) is not None
                }
                q_filter = build_qdrant_rbac_filter(
                    context.tenant_id,
                    context.active_site_id,
                    building_ids,
                )
                q_payload = build_qdrant_hybrid_query_payload(
                    vecs[0],
                    sp_idx,
                    sp_val,
                    q_filter,
                    prefetch_limit=max(limit * 4, 16),
                    limit=max(limit * 3, 10),
                )
                points = qdrant_client.query_hybrid_sync(q_payload)
                if points:
                    fused_external = True
                    for rank, pt in enumerate(points):
                        pl = pt.get("payload") or {}
                        try:
                            cid = UUID(str(pl.get("content_id", "")))
                        except ValueError:
                            continue
                        guide = allowed_map.get(cid)
                        if guide is None or pl.get("content_version") != guide.version:
                            continue
                        c_text = str(pl.get("child_text") or "").strip()
                        if not c_text:
                            continue
                        sec = pl.get("section")
                        if query_subjects:
                            raw_pt_str = f"{guide.title} {sec or ''} {c_text}"
                            if "phong doc sach" in query_subjects and "phòng độc" in raw_pt_str.lower() and "phòng đọc" not in raw_pt_str.lower():
                                continue
                            pt_terms = set(terms_in(fold(raw_pt_str)))
                            if not (query_subjects & pt_terms):
                                continue
                        key = (guide.id, sec, c_text)
                        if key in merged_by_key:
                            merged_by_key[key]["rrf_score"] += 1.0 / (rank + RRF_K)
                        else:
                            merged_by_key[key] = {
                                "guide": guide,
                                "section": sec,
                                "text": c_text,
                                "parent_text": str(pl.get("parent_text") or c_text),
                                "rrf_score": 1.0 / (rank + RRF_K),
                            }

    rerank_cap = max(limit, 5)
    if preserve_interleaved and not fused_external:
        pool = list(merged_by_key.values())[:rerank_cap]
    else:
        pool = sorted(merged_by_key.values(), key=lambda it: -float(it.get("rrf_score", 0.0)))[:rerank_cap]
    if not pool:
        return [], strategy_label, "NONE"

    reranker_client = (
        BgeRerankerClient(
            getattr(settings, "ai_reranker_url", None),
            getattr(settings, "ai_reranker_model", "bge-reranker-v2-m3"),
        )
        if settings is not None
        else None
    )
    if preserve_interleaved and not fused_external:
        return pool[:limit], strategy_label, "CROSS_FEATURE_V2"

    reranked, reranker_name = rerank_candidates_cross_feature(
        query,
        pool,
        reranker_client=reranker_client if (reranker_client is not None and reranker_client.configured) else None,
    )
    return reranked[:limit], strategy_label, reranker_name


def _format_output_passages(items: list[dict[str, Any]], *, include_parent: bool) -> tuple[list[dict[str, Any]], list[str]]:
    out: list[dict[str, Any]] = []
    parents: list[str] = []
    for item in items:
        p_txt = str(item.get("parent_text") or item["text"])
        parents.append(p_txt)
        row: dict[str, Any] = {
            "guide": item["guide"],
            "section": item.get("section"),
            "text": item["text"],
        }
        if include_parent:
            row["parent_text"] = p_txt
        out.append(row)
    return out, parents


def hybrid_retrieve_passages(
    guides: list["PortalContent"],
    query: str,
    *,
    limit: int = 3,
    use_hybrid: bool = True,
    session: Any = None,
    context: Any = None,
    settings: Any = None,
    extra_queries: list[str] | None = None,
    include_parent: bool = False,
) -> HybridRetrievalResult:
    if not guides or not query or not query.strip():
        return HybridRetrievalResult(passages=[], strategy="HYBRID_RRF_CRAG" if use_hybrid else "LEXICAL")

    if not use_hybrid:
        from app.ai.retrieval.query_transform import relevant_passages_lexical

        return HybridRetrievalResult(
            passages=relevant_passages_lexical(guides, query)[:limit],
            strategy="LEXICAL",
        )

    transform = transform_query_deterministic(query)
    all_transformed = list(transform.all_queries)
    for eq in extra_queries or []:
        cleaned_eq = " ".join(eq.split())
        if cleaned_eq and cleaned_eq not in all_transformed:
            all_transformed.append(cleaned_eq)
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
                transformed_queries=all_transformed,
            )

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
                if len(interleaved) >= max(limit * 2, 6):
                    break
            if len(interleaved) >= max(limit * 2, 6):
                break

        base_cands = [
            {
                "guide": p.guide,
                "section": p.section,
                "text": p.text,
                "parent_text": index.parent_text_for(p),
                "rrf_score": round(score, 6),
            }
            for p, score in interleaved
        ]
        final_passages, strategy_label, reranker_name = _apply_external_hybrid_and_rerank(
            index,
            guides,
            query,
            base_cands,
            limit=limit,
            session=session,
            context=context,
            settings=settings,
            preserve_interleaved=True,
        )
        out_passages, parent_texts = _format_output_passages(final_passages, include_parent=include_parent)
        return HybridRetrievalResult(
            passages=out_passages,
            strategy=strategy_label,
            transformed_queries=all_transformed,
            rrf_scores=[round(float(item.get("rrf_score", 0.0)), 6) for item in final_passages],
            reranker=reranker_name,
            parent_texts=parent_texts,
        )

    single_hits, _ = _retrieve_single_intent(index, query)
    if not single_hits and extra_queries:
        for eq in extra_queries[:2]:
            eq_hits, _ = _retrieve_single_intent(index, eq)
            if eq_hits:
                single_hits = eq_hits
                break
    base_cands = [
        {
            "guide": p.guide,
            "section": p.section,
            "text": p.text,
            "parent_text": index.parent_text_for(p),
            "rrf_score": round(score, 6),
        }
        for p, score in single_hits[: max(limit * 3, 9)]
    ]
    final_passages, strategy_label, reranker_name = _apply_external_hybrid_and_rerank(
        index,
        guides,
        query,
        base_cands,
        limit=limit,
        session=session,
        context=context,
        settings=settings,
    )
    out_passages, parent_texts = _format_output_passages(final_passages, include_parent=include_parent)
    return HybridRetrievalResult(
        passages=out_passages,
        strategy=strategy_label,
        transformed_queries=all_transformed,
        rrf_scores=[round(float(item.get("rrf_score", 0.0)), 6) for item in final_passages],
        reranker=reranker_name,
        parent_texts=parent_texts,
    )


def build_qdrant_rbac_filter(
    tenant_id: UUID | str | None,
    site_id: UUID | str | None,
    building_ids: Iterable[UUID | str] = (),
    unit_id: UUID | str | None = None,
) -> dict[str, Any]:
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


def load_guides_for_warmup(database) -> list["PortalContent"]:
    try:
        from sqlalchemy import or_, select
        from app.models.resident_portal import PortalContent
        from app.services.r2 import utc_now

        now = utc_now()
        with database.get_session() as session:
            all_guides = list(
                session.scalars(
                    select(PortalContent)
                    .where(
                        PortalContent.kind == "GUIDE",
                        PortalContent.unit_id.is_(None),
                        PortalContent.approved_by_id.is_not(None),
                        PortalContent.status == "PUBLISHED",
                        PortalContent.publish_at <= now,
                        or_(PortalContent.starts_at.is_(None), PortalContent.starts_at <= now),
                        or_(PortalContent.ends_at.is_(None), PortalContent.ends_at > now),
                        PortalContent.policy["assistant_knowledge"].as_boolean().is_(True),
                    )
                    .order_by(PortalContent.id)
                    .limit(1000)
                ).all()
            )
            session.expunge_all()
        return all_guides
    except Exception:
        return []


def warm_knowledge_from_guides(all_guides: list["PortalContent"], stop_event=None) -> int:
    try:
        if not all_guides or (stop_event is not None and stop_event.is_set()):
            return 0

        superseded_ids = {g.previous_id for g in all_guides if g.previous_id is not None}
        active_guides = [g for g in all_guides if g.id not in superseded_ids]
        if not active_guides:
            return 0

        import time as _time

        for idx_g, g in enumerate(active_guides):
            if stop_event is not None and stop_event.is_set():
                return 0
            for _ in guide_passages((g,)):
                break
            if idx_g % 40 == 39:
                _time.sleep(0.001)

        by_site: dict[tuple[UUID, UUID], list[PortalContent]] = defaultdict(list)
        for g in active_guides:
            by_site[(g.tenant_id, g.site_id)].append(g)

        roles_to_warm = (
            "resident",
            "merchant",
            "cskh",
            "director",
            "commercial_manager",
            "technical_lead",
            "accountant",
            "security",
            "cleaning",
            "technician",
            "admin",
        )

        def _allows_role(guide: PortalContent, role: str) -> bool:
            pol = getattr(guide, "policy", None)
            if not isinstance(pol, dict):
                return True
            allowed = pol.get("allowed_roles")
            if not allowed or not isinstance(allowed, list):
                return True
            return role in allowed

        warmed_indexes = 0
        for site_guides in by_site.values():
            if stop_event is not None and stop_event.is_set():
                return warmed_indexes
            seen_id_tuples: set[tuple[UUID, ...]] = set()
            building_ids = sorted({g.building_id for g in site_guides if g.building_id is not None}, key=str)

            scope_variants: list[Callable[[PortalContent], bool]] = [
                lambda _g: True,
                lambda g: g.building_id is None,
            ]
            for bid in building_ids:
                scope_variants.append(lambda g, b=bid: g.building_id is None or g.building_id == b)

            for scope_pred in scope_variants:
                scoped = [g for g in site_guides if scope_pred(g)]
                for role in roles_to_warm:
                    if stop_event is not None and stop_event.is_set():
                        return warmed_indexes
                    subset = [g for g in scoped if _allows_role(g, role)]
                    if not subset:
                        continue
                    id_tuple = tuple(g.id for g in subset)
                    if id_tuple in seen_id_tuples:
                        continue
                    seen_id_tuples.add(id_tuple)
                    _get_corpus_index(subset)
                    warmed_indexes += 1
                    _time.sleep(0.001)
        return warmed_indexes
    except Exception:
        return 0


def warm_knowledge_caches(database, stop_event=None) -> int:
    guides = load_guides_for_warmup(database)
    return warm_knowledge_from_guides(guides, stop_event=stop_event)
