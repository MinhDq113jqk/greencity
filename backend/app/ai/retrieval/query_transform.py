from __future__ import annotations

import json
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.ai.agents.prompts import QUERY_REWRITE_INSTRUCTION
"""Rank exact guide passages using Vietnamese terms, equivalent phrases, and multilingual mappings."""

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from math import fsum, log
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.models.resident_portal import PortalContent


HEADING = re.compile(r"^(?:#{1,6}\s+|(?=(?:Điều|Mục|Chương|Khoản)\s+\d+\b))", re.IGNORECASE)
SECTION_NUMBER = re.compile(r"^(?:dieu|muc|chuong|khoan)\s+\d+(?:\.\d+)*\W*")
ARTICLE = re.compile(r"^Điều\s+\d+\b", re.IGNORECASE)
SUBSECTION = re.compile(r"^Khoản\s+\d+\b", re.IGNORECASE)
TOKEN = re.compile(r"[a-z0-9\u0400-\u04ff\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7af]+")
ASCII_TOKEN = re.compile(r"[a-z0-9]+")
NON_LATIN_SCRIPT_RE = re.compile(r"[\u0400-\u04ff\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7af]")
STOP_TERMS = set(
    "ban bang bi cac can cho co con cua da dang day do duoc dau den di "
    "de gi hay hoi khi khong lai lam la mot nao nay neu nhieu nhung nhu "
    "o phai qua ra roi sao se the thi theo toi trong tren tu va vao ve voi".split()
)

VI_ASCII_INDICATORS = frozenset(
    "khong duoc nhung trong ngoai cua thi lai bao nhieu thang ngay gio tien "
    "nuoc dien sua chua kiem tra phi hoa phieu yeu cau phan buu pham xe khoa "
    "nha nguoi xin hoi dang ky thue chuyen khoan xem giup muon nhan quay truoc".split()
)

FOREIGN_STOP_TERMS = frozenset(
    "a about also an and are as at be by can could daily day did do does every for from get got had has have "
    "he her here how i if in into is it its me my need needs of on or our please "
    "should so some tell than that the their them then there these they this to up "
    "us want wants was we were what where which who why will with would you your "
    "au aux avec ce ces comment dans de des du elle elles en est et il ils je la "
    "le les leur ma mes mon ne nos notre nous ou par pas pour que quel quelle "
    "quelles quels qui quoi sans se ses son sur tu un une vos votre vous "
    "в во где для до его ее если за из или их как когда кто мне мои мой мы на "
    "не него нее нет ни но о об от по при про с со так там те то того только у "
    "что чтобы эта эти это этот я".split()
)

EQUIVALENT_PHRASES = (
    ("o to", "xe hoi", "xe oto", "oto"),
    ("xe may", "xe gan may", "mo to", "xe tay ga"),
    ("gui xe", "trong giu xe", "giu xe", "de xe", "dau xe", "do xe"),
    ("bai xe", "bai do xe", "nha xe", "ham gui xe"),
    ("the gui xe", "the giu xe", "the xe"),
    ("ho boi", "be boi"),
    ("phong doc sach", "phong doc", "khu doc sach"),
    ("phong sinh hoat chung", "phong cong dong", "phong sinh hoat cong dong", "phong shcd", "shcd"),
    ("phong tap the hinh", "phong gym", "phong tap gym", "phong the hinh", "gym"),
    ("san cau long",),
    ("san bong da", "san da bong"),
    ("buu pham", "buu kien", "kien hang", "goi hang"),
    ("lien ket can ho", "gan can ho", "them can ho"),
    ("chuyen khoan", "chuyen tien qua ngan hang"),
    ("doi soat", "tra soat"),
    ("de nghi xem lai", "yeu cau xem lai", "phuc tra"),
    ("sua chua can ho", "cai tao can ho", "sua nha", "cai tao noi that", "thi cong hoan thien", "fit out"),
    ("tam vang", "bao vang mat", "khai bao vang mat"),
    ("tien coc", "dat coc", "khoan bao dam", "ky quy", "tien ky quy", "coc thi cong"),
    ("hoa don dien tu", "hoa don online"),
    ("muc phi", "don gia", "bieu gia", "bieu phi"),
    ("quan ly van hanh", "qlvh", "phi dich vu", "phi quan ly", "phi qlvh"),
    ("m2", "1m2", "met vuong"),
    ("the cu dan", "the thang may", "the ra vao", "faceid"),
    ("rac cong kenh", "noi that cu", "phe thai xay dung"),
    ("thang hang", "thang van chuyen", "thang tai hang"),
    ("do cong kenh", "do noi that lon", "van chuyen do lon", "do lon"),
    ("tieng on", "gay on", "hat karaoke", "gio tinh lang", "gio nghi ngoi"),
    ("khoang thue", "thoi gian thue", "ky thue"),
    ("chong lan", "chong nhau", "trung nhau"),
    ("doi lich", "doi ngay", "doi gio", "doi thoi gian"),
    ("thu cung", "vat nuoi", "cho meo", "nuoi cho", "nuoi meo"),
    ("xe dien", "tram sac", "sac xe dien", "sac o to dien", "sac xe may dien", "tru sac", "ev"),
    ("quy bao tri", "kinh phi bao tri"),
    ("ban quan tri", "bqt"),
    ("hoi nghi nha chung cu", "hoi nghi chung cu"),
    ("phong chay chua chay", "pccc", "chua chay", "bao chay"),
    ("phan loai rac", "rac thai sinh hoat", "thu gom rac"),
    ("diet con trung", "phun thuoc muoi", "kiem soat dich hai"),
    ("bao hanh cong trinh", "bao hanh can ho"),
    ("du lieu ca nhan", "bao mat du lieu"),
    ("khu nuong bbq", "choi nuong bbq", "bbq"),
)

LATIN_CYRILLIC_QUERY_PHRASES: tuple[tuple[str, str], ...] = (
    ("commercial fit-out construction deposit", "tien coc thi cong fit out don vi kinh doanh"),
    ("commercial fit out construction deposit", "tien coc thi cong fit out don vi kinh doanh"),
    ("commercial fit-out", "thi cong fit out don vi kinh doanh"),
    ("commercial fit out", "thi cong fit out don vi kinh doanh"),
    ("store tenant", "don vi kinh doanh"),
    ("indoor swimming pool", "ho boi bon mua"),
    ("maintenance schedule", "lich bao tri"),
    ("payment due date", "han thanh toan"),
    ("due date", "han thanh toan"),
    ("service invoices", "hoa don dich vu"),
    ("parking fees", "bieu phi gui xe"),
    ("wall drilling", "khoan tuong"),
    ("replacing", "cap lai"),
    ("motorbikes", "xe may"),
    ("cars", "o to"),
    ("fees", "bieu phi"),
    ("invoices", "hoa don"),
    ("issued", "phat hanh"),
    ("noisy", "gay on"),
    ("weekday", "thu hai den thu sau"),
    ("tower", "toa"),
    ("children s swimming pool", "ho boi tre em"),
    ("childrens swimming pool", "ho boi tre em"),
    ("kids swimming pool", "ho boi tre em"),
    ("kids pool", "ho boi tre em"),
    ("children pool", "ho boi tre em"),
    ("adult swimming pool", "ho boi nguoi lon"),
    ("adults pool", "ho boi nguoi lon"),
    ("swimming pool", "ho boi"),
    ("piscine pour enfants", "ho boi tre em"),
    ("piscine", "ho boi"),
    ("бассейн", "ho boi"),
    ("reading room", "phong doc sach"),
    ("study room", "phong doc sach"),
    ("salle de lecture", "phong doc sach"),
    ("читальный зал", "phong doc sach"),
    ("community room", "phong sinh hoat chung"),
    ("community hall", "phong sinh hoat chung"),
    ("common room", "phong sinh hoat chung"),
    ("salle communautaire", "phong sinh hoat chung"),
    ("fitness room", "phong tap the hinh"),
    ("fitness center", "phong tap the hinh"),
    ("fitness gym", "phong tap the hinh"),
    ("salle de sport", "phong tap the hinh"),
    ("тренажерный зал", "phong tap the hinh"),
    ("спортзал", "phong tap the hinh"),
    ("gym", "phong tap the hinh"),
    ("badminton court", "san cau long"),
    ("badminton", "san cau long"),
    ("football pitch", "san bong da"),
    ("soccer field", "san bong da"),
    ("football field", "san bong da"),
    ("parking card", "the gui xe"),
    ("vehicle card", "the gui xe"),
    ("carte de parking", "the gui xe"),
    ("парковочная карта", "the gui xe"),
    ("access card", "the ra vao"),
    ("key card", "the ra vao"),
    ("parking lot", "bai xe"),
    ("parking garage", "bai xe"),
    ("basement parking", "ham gui xe"),
    ("car parking", "gui xe o to"),
    ("motorbike parking", "gui xe may"),
    ("motorcycle parking", "gui xe may"),
    ("parking spot", "gui xe"),
    ("parking slot", "gui xe"),
    ("parking space", "gui xe"),
    ("stationnement", "gui xe"),
    ("parking", "gui xe"),
    ("парковка", "gui xe"),
    ("парковки", "gui xe"),
    ("motorbike", "xe may"),
    ("motorcycle", "xe may"),
    ("scooter", "xe may"),
    ("moto", "xe may"),
    ("мотоцикл", "xe may"),
    ("automobile", "o to"),
    ("voiture", "o to"),
    ("автомобиль", "o to"),
    ("машина", "o to"),
    ("car", "o to"),
    ("unit link code", "ma lien ket can ho"),
    ("apartment link code", "ma lien ket can ho"),
    ("link code", "ma lien ket can ho"),
    ("link unit", "lien ket can ho"),
    ("add unit", "them can ho"),
    ("add apartment", "them can ho"),
    ("activate account", "kich hoat tai khoan"),
    ("account activation", "kich hoat tai khoan"),
    ("activation code", "ma kich hoat"),
    ("register account", "dang ky tai khoan"),
    ("account registration", "dang ky tai khoan"),
    ("lease contract", "hop dong thue"),
    ("rental contract", "hop dong thue"),
    ("lease agreement", "hop dong thue"),
    ("tenancy agreement", "hop dong thue"),
    ("contrat de bail", "hop dong thue"),
    ("договор аренды", "hop dong thue"),
    ("lease period", "khoang thue"),
    ("rental period", "khoang thue"),
    ("handover minutes", "bien ban ban giao"),
    ("handover checklist", "bien ban ban giao"),
    ("apartment handover", "ban giao can ho"),
    ("move in", "chuyen vao"),
    ("move out", "chuyen ra"),
    ("temporary absence", "tam vang"),
    ("authorize someone", "uy quyen"),
    ("on my behalf", "nhan ho uy quyen"),
    ("power of attorney", "uy quyen"),
    ("delegation", "uy quyen"),
    ("procuration", "uy quyen"),
    ("доверенность", "uy quyen"),
    ("revoke", "thu hoi"),
    ("apartment renovation", "sua chua can ho"),
    ("home renovation", "sua chua can ho"),
    ("remodeling", "cai tao can ho"),
    ("renovation", "sua chua can ho"),
    ("travaux", "sua chua can ho"),
    ("ремонт квартиры", "sua chua can ho"),
    ("bulky furniture", "van chuyen do cong kenh do noi that lon"),
    ("bulky items", "van chuyen do lon"),
    ("large furniture", "van chuyen do lon"),
    ("moving furniture", "van chuyen do lon"),
    ("freight elevator", "thang hang van chuyen"),
    ("cargo elevator", "thang hang van chuyen"),
    ("service elevator", "thang hang van chuyen"),
    ("refrigerator", "tu lanh"),
    ("fridge", "tu lanh"),
    ("washing machine", "may giat"),
    ("transport", "van chuyen"),
    ("in advance", "truoc"),
    ("register", "dang ky"),
    ("fire exit", "loi thoat hiem"),
    ("stairwell", "thang bo"),
    ("corridor", "hanh lang"),
    ("hallway", "hanh lang"),
    ("couloir", "hanh lang"),
    ("коридор", "hanh lang"),
    ("contractor", "nha thau"),
    ("visitor", "khach"),
    ("guest", "khach"),
    ("power outage", "mat dien"),
    ("water outage", "mat nuoc"),
    ("water shutoff", "mat nuoc"),
    ("elevator outage", "thang may gian doan"),
    ("elevator", "thang may"),
    ("ascenseur", "thang may"),
    ("лифт", "thang may"),
    ("emergency", "su co khan cap"),
    ("pet", "thu cung"),
    ("pets", "thu cung"),
    ("dog", "thu cung cho"),
    ("cat", "thu cung meo"),
    ("electric vehicle", "xe dien"),
    ("ev charging", "tram sac xe dien"),
    ("charging station", "tram sac xe dien"),
    ("fire safety", "phong chay chua chay"),
    ("fire drill", "dien tap phong chay chua chay"),
    ("maintenance fund", "quy bao tri"),
    ("waste sorting", "phan loai rac"),
    ("garbage", "thu gom rac"),
    ("pest control", "diet con trung"),
    ("warranty", "bao hanh cong trinh"),
    ("personal data", "du lieu ca nhan"),
    ("shophouse", "shophouse"),
    ("villa", "biet thu thap tang"),
    ("bbq", "khu nuong bbq"),
    ("electronic invoice", "hoa don dien tu"),
    ("e invoice", "hoa don dien tu"),
    ("fee schedule", "bieu phi"),
    ("tariff", "bieu phi"),
    ("unit price", "don gia"),
    ("price list", "bieu gia"),
    ("monthly fee", "muc phi moi thang"),
    ("bank transfer", "chuyen khoan"),
    ("wire transfer", "chuyen khoan"),
    ("virement", "chuyen khoan"),
    ("перевод", "chuyen khoan"),
    ("overpayment", "tra thua"),
    ("paid extra", "tra thua"),
    ("partial payment", "thanh toan mot phan"),
    ("closed period", "ky da khoa"),
    ("locked period", "ky da khoa"),
    ("reconciliation", "doi soat"),
    ("reconciled", "doi soat"),
    ("reconcile", "doi soat"),
    ("transferred", "chuyen khoan"),
    ("without writing", "thieu"),
    ("security deposit", "tien coc"),
    ("deposit", "tien coc"),
    ("caution", "tien coc"),
    ("залог", "tien coc"),
    ("refund", "hoan"),
    ("remboursement", "hoan"),
    ("возврат", "hoan"),
    ("reschedule", "doi lich"),
    ("cancel booking", "huy lich"),
    ("book facility", "dat tien ich"),
    ("amenity booking", "dat tien ich"),
    ("booking", "dat tien ich"),
    ("request recheck", "de nghi xem lai"),
    ("ask for recheck", "de nghi xem lai"),
    ("recheck", "de nghi xem lai"),
    ("still broken", "su co van con"),
    ("still leaking", "su co van con"),
    ("issue persists", "su co van con"),
    ("problem persists", "su co van con"),
    ("same issue", "cung mot su co"),
    ("duplicate request", "phan anh trung"),
    ("service request", "yeu cau dich vu"),
    ("pick up parcel", "nhan buu pham"),
    ("parcel pickup", "nhan buu pham"),
    ("damaged parcel", "buu pham hong"),
    ("lost parcel", "buu pham that lac"),
    ("missing package", "buu pham that lac"),
    ("parcel", "buu pham"),
    ("package", "buu pham"),
    ("colis", "buu pham"),
    ("посылка", "buu pham"),
    ("посылку", "buu pham"),
    ("children", "tre em"),
    ("child", "tre em"),
    ("kids", "tre em"),
    ("adult", "nguoi lon"),
    ("adults", "nguoi lon"),
    ("lost", "mat"),
    ("lose", "mat"),
    ("perdu", "mat"),
    ("replace", "cap lai"),
    ("reissue", "cap lai"),
    ("fee", "muc phi"),
    ("price", "bieu gia"),
    ("cost", "muc phi"),
    ("tarif", "bieu phi"),
    ("цена", "bieu gia"),
    ("стоимость", "muc phi"),
    ("invoice", "hoa don"),
    ("bill", "hoa don"),
    ("facture", "hoa don"),
    ("счет", "hoa don"),
    ("payment", "thanh toan"),
    ("pay", "thanh toan"),
    ("paiement", "thanh toan"),
    ("оплата", "thanh toan"),
    ("month", "thang"),
    ("monthly", "moi thang"),
    ("mois", "thang"),
    ("месяц", "thang"),
    ("cancel", "huy"),
    ("missing", "thieu"),
    ("code", "ma"),
    ("expired", "het han"),
    ("apartment", "can ho"),
    ("unit", "can ho"),
    ("building", "toa nha"),
)

SCRIPT_QUERY_SUBSTRINGS: tuple[tuple[str, str], ...] = tuple(
    sorted(
        (
            ("어린이 수영장", "ho boi tre em"),
            ("유아 수영장", "ho boi tre em"),
            ("성인 수영장", "ho boi nguoi lon"),
            ("수영장", "ho boi"),
            ("독서실", "phong doc sach"),
            ("열람실", "phong doc sach"),
            ("커뮤니티룸", "phong sinh hoat chung"),
            ("주민공동시설", "phong sinh hoat chung"),
            ("헬스장", "phong tap the hinh"),
            ("피트니스", "phong tap the hinh"),
            ("배드민턴장", "san cau long"),
            ("축구장", "san bong da"),
            ("주차 카드", "the gui xe"),
            ("주차카드", "the gui xe"),
            ("출입 카드", "the ra vao"),
            ("월정기 주차 신청", "dang ky gui xe"),
            ("월정기 주차", "dang ky gui xe"),
            ("대기자 명단", "danh sach cho"),
            ("대기자", "danh sach cho"),
            ("만차", "het cho"),
            ("주차장", "bai xe"),
            ("자동차", "o to"),
            ("승용차", "o to"),
            ("오토바이", "xe may"),
            ("주차", "gui xe"),
            ("신청", "dang ky"),
            ("분실", "mat"),
            ("재발급", "cap lai"),
            ("요금", "bieu phi"),
            ("비용", "muc phi"),
            ("얼마", "bao nhieu"),
            ("월", "thang"),
            ("청구서", "hoa don"),
            ("전자세금계산서", "hoa don dien tu"),
            ("계좌이체", "chuyen khoan"),
            ("송금", "chuyen khoan"),
            ("정산", "doi soat"),
            ("보증금", "tien coc"),
            ("환불", "hoan"),
            ("예약", "dat tien ich"),
            ("취소", "huy lich"),
            ("리모델링", "sua chua can ho"),
            ("인테리어", "sua chua can ho"),
            ("공사", "thi cong"),
            ("임대차", "hop dong thue"),
            ("임대 계약", "hop dong thue"),
            ("인수인계", "ban giao can ho"),
            ("위임", "uy quyen"),
            ("대리 수령", "nhan ho"),
            ("대리", "nhan ho"),
            ("택배", "buu pham"),
            ("소포", "buu pham"),
            ("파손", "hong"),
            ("재검토", "de nghi xem lai"),
            ("재점검", "de nghi xem lai"),
            ("민원", "yeu cau dich vu"),
            ("정전", "mat dien"),
            ("단수", "mat nuoc"),
            ("화물 엘리베이터 예약", "dang ky thang hang van chuyen do cong kenh"),
            ("화물용 엘리베이터", "thang hang van chuyen"),
            ("화물 엘리베이터", "thang hang van chuyen"),
            ("대형 냉장고", "tu lanh do lon"),
            ("대형 가구", "do noi that lon do cong kenh"),
            ("냉장고", "tu lanh"),
            ("세탁기", "may giat"),
            ("소파", "sofa"),
            ("등록", "dang ky"),
            ("이삿짐", "chuyen do lon"),
            ("엘리베이터", "thang may"),
            ("비상", "su co khan cap"),
            ("연결 코드", "ma lien ket can ho"),
            ("월간", "hang thang"),
            ("マンション", "can ho"),
            ("室内", "can ho"),
            ("工事", "thi cong"),
            ("子供用プール", "ho boi tre em"),
            ("子ども用プール", "ho boi tre em"),
            ("大人用プール", "ho boi nguoi lon"),
            ("スイミングプール", "ho boi"),
            ("プール", "ho boi"),
            ("読書室", "phong doc sach"),
            ("集会室", "phong sinh hoat chung"),
            ("コミュニティルーム", "phong sinh hoat chung"),
            ("ジム", "phong tap the hinh"),
            ("フィットネス", "phong tap the hinh"),
            ("バドミントン", "san cau long"),
            ("駐車カード", "the gui xe"),
            ("駐車場", "bai xe"),
            ("自動車", "o to"),
            ("車", "o to"),
            ("バイク", "xe may"),
            ("駐車", "gui xe"),
            ("紛失", "mat"),
            ("再発行", "cap lai"),
            ("料金", "bieu phi"),
            ("費用", "muc phi"),
            ("いくら", "bao nhieu"),
            ("毎月", "moi thang"),
            ("請求書", "hoa don"),
            ("電子請求書", "hoa don dien tu"),
            ("銀行振込", "chuyen khoan"),
            ("振込", "chuyen khoan"),
            ("照合", "doi soat"),
            ("保証金", "tien coc"),
            ("デポジット", "tien coc"),
            ("返金", "hoan"),
            ("予約", "dat tien ich"),
            ("キャンセル", "huy lich"),
            ("リフォーム", "sua chua can ho"),
            ("改修工事", "sua chua can ho"),
            ("賃貸契約", "hop dong thue"),
            ("引き渡し", "ban giao can ho"),
            ("委任", "uy quyen"),
            ("代理受取", "nhan ho"),
            ("宅配便", "buu pham"),
            ("荷物", "buu pham"),
            ("破損", "hong"),
            ("再確認", "de nghi xem lai"),
            ("停電", "mat dien"),
            ("断水", "mat nuoc"),
            ("エレベーター", "thang may"),
            ("緊急", "su co khan cap"),
            ("儿童游泳池", "ho boi tre em"),
            ("儿童泳池", "ho boi tre em"),
            ("成人游泳池", "ho boi nguoi lon"),
            ("游泳池", "ho boi"),
            ("泳池", "ho boi"),
            ("阅览室", "phong doc sach"),
            ("读书室", "phong doc sach"),
            ("活动室", "phong sinh hoat chung"),
            ("健身房", "phong tap the hinh"),
            ("羽毛球场", "san cau long"),
            ("足球场", "san bong da"),
            ("停车卡", "the gui xe"),
            ("门禁卡", "the ra vao"),
            ("停车场", "bai xe"),
            ("汽车", "o to"),
            ("轿车", "o to"),
            ("摩托车", "xe may"),
            ("电动车", "xe may"),
            ("停车", "gui xe"),
            ("丢失", "mat"),
            ("补办", "cap lai"),
            ("费用", "muc phi"),
            ("收费标准", "bieu phi"),
            ("多少钱", "bao nhieu"),
            ("每月", "moi thang"),
            ("电子发票", "hoa don dien tu"),
            ("账单", "hoa don"),
            ("发票", "hoa don"),
            ("银行转账", "chuyen khoan"),
            ("转账", "chuyen khoan"),
            ("对账", "doi soat"),
            ("押金", "tien coc"),
            ("退款", "hoan"),
            ("预约", "dat tien ich"),
            ("取消", "huy lich"),
            ("装修", "sua chua can ho"),
            ("钻墙", "sua chua can ho tieng on"),
            ("噪音", "tieng on"),
            ("申请批准", "xin phep chap thuan thi cong"),
            ("租赁合同", "hop dong thue"),
            ("交房", "ban giao can ho"),
            ("委托", "uy quyen"),
            ("代收", "nhan ho"),
            ("快递", "buu pham"),
            ("包裹", "buu pham"),
            ("破损", "hong"),
            ("复查", "de nghi xem lai"),
            ("报修", "yeu cau dich vu"),
            ("停电", "mat dien"),
            ("停水", "mat nuoc"),
            ("电梯", "thang may"),
            ("紧急", "su co khan cap"),
            ("商业店铺", "don vi kinh doanh thuong mai"),
            ("员工出入卡", "the nhan su ra vao"),
            ("员工", "nhan su"),
            ("出入卡", "the ra vao"),
            ("最多", "toi da"),
            ("多少张", "bao nhieu the"),
            ("申请", "dang ky cap"),
        ),
        key=lambda item: -len(item[0]),
    )
)

SCRIPT_CLOCK_MARKERS = re.compile(
    r"(?:몇\s*시(?!간)|언제\s*열|운영\s*시간|오픈\s*시간|개장\s*시간"
    r"|何時(?!間)|営業時間|開館時間|利用時間"
    r"|几点|营业时间|开放时间|开门时间"
    r"|во\s+сколько|часы\s+работы|время\s+работы"
    r"|what\s+time|opening\s+hours?|operating\s+hours?|when\s+does\b.*\b(?:open|close)"
    r"|quelle\s+heure|horaires?\s+d\s*ouverture)",
    re.IGNORECASE,
)

SCRIPT_PARTICLES_NOISE = re.compile(
    r"(?:운영\s*시간|오픈\s*시간|개장\s*시간|몇\s*시|언제|열리나요|여나요|닫나요|어떻게|하나요|인가요|입니까|무엇인가요|무엇|알려주세요|부터|까지|시|은|는|이|가|을|를|의|에|에서"
    r"|営業時間|開館時間|利用時間|何時|どうやって|どう|ですか|ますか|教えて|ください|毎日|から|まで|は|が|の|に|で|を"
    r"|营业时间|开放时间|开门时间|几点|开门|关门|每天|如何|怎么|什么|请问|（|）|是|的|吗|呢|在)",
    re.IGNORECASE,
)

ALIASES = {tuple(phrase.split()): group[0] for group in EQUIVALENT_PHRASES for phrase in group}
MAX_ALIAS_LENGTH = max(map(len, ALIASES))
_ALIAS_TRIE: dict[str, dict] = {}
for _alias_seq, _alias_concept in ALIASES.items():
    _cur = _ALIAS_TRIE
    for _tok in _alias_seq:
        _nxt = _cur.get(_tok)
        if _nxt is None:
            _nxt = {}
            _cur[_tok] = _nxt
        _cur = _nxt
    _cur[""] = _alias_concept
CONCEPTS = {group[0] for group in EQUIVALENT_PHRASES}
FACILITIES = {
    "ho boi", "phong doc sach", "phong sinh hoat chung", "phong tap the hinh",
    "san cau long", "san bong da",
}
NAMED_SUBJECTS = FACILITIES | {"o to", "xe may", "xe dien", "thu cung"}
CLOCK_QUESTION = re.compile(
    r"\b(?:may gio|gio nao|bao gio|khung gio\s+(?:cu the|nao)|"
    r"gio\s+(?:mo|dong|hoat dong)(?!.*\bo dau\b))\b"
)
CLOCK_WHEN = re.compile(r"\bluc nao\b")
CLOCK_ACCESS = re.compile(r"\b(?:mo cua|dong cua|hoat dong)\b")
CLOCK_TERMS = (
    set(
        "bao mo dong cua may gio luc khung cu the bat dau ket thuc hoat dong phong "
        "toa nha sang trua chieu toi dem hang ngay moi fitness "
        "time hour hours open opens opening close closes closing operating schedule "
        "heure horaires ouverture fermeture ouvre ouvrent ferme ferment "
        "время часы работы открывается закрывается сколько".split()
    )
    | {"mo cua", "dong cua", "hoat dong", "gio mo cua", "gio dong cua"}
)
CLOCK_VALUE = re.compile(
    r"\b(?:(?:[01]?\d|2[0-3])\s*(?::\s*[0-5]\d|h(?:\s*[0-5]\d)?|gio)|24\s*:\s*00|"
    r"(?:mot|hai|ba|bon|nam|sau|bay|tam|chin|muoi|lam)\s+gio|"
    r"nua dem|giua trua|24\s*/\s*24|ca ngay dem)\b"
)
DURATION_BEFORE = re.compile(r"\b(?:truoc|sau|trong|toi thieu|toi da|it nhat|khong qua|moi)\s*$")
DURATION_AFTER = re.compile(r"^\s+(?:truoc|sau|ke tu|dong ho|moi luot)\b")

_LATIN_PHRASE_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = tuple(
    (re.compile(rf"\b{re.escape(src)}\b"), dst)
    for src, dst in sorted(LATIN_CYRILLIC_QUERY_PHRASES, key=lambda item: -len(item[0]))
)


def _build_fold_translate_table() -> dict[int, str | None]:
    table: dict[int, str | None] = {ord("đ"): "d", ord("Đ"): "d"}
    for cp in (*range(0x00C0, 0x0250), *range(0x1E00, 0x1F00)):
        ch = chr(cp).lower()
        if ch == "đ":
            table[cp] = "d"
            continue
        decomposed = unicodedata.normalize("NFD", ch)
        stripped = "".join(c for c in decomposed if unicodedata.category(c) != "Mn")
        if stripped != ch:
            table[cp] = stripped
    for cp in range(0x0300, 0x0370):
        table[cp] = None
    return table


_FOLD_TRANSLATE_TABLE = _build_fold_translate_table()


def fold(text: str) -> str:
    return text.lower().translate(_FOLD_TRANSLATE_TABLE)


def _has_vietnamese_diacritics(text: str) -> bool:
    return bool(re.search(r"[ăđơưĂĐƠƯ\u1EA0-\u1EF9áãíìòóõúũýÁÃÍÌÒÓÕÚŨÝ]", text))


def expand_query_for_vietnamese_search(query: str) -> tuple[str, bool]:
    foreign_clock = bool(SCRIPT_CLOCK_MARKERS.search(query))
    has_non_latin = bool(NON_LATIN_SCRIPT_RE.search(query))

    if not has_non_latin and _has_vietnamese_diacritics(query):
        return fold(query), foreign_clock

    working = query
    matched_foreign = has_non_latin or foreign_clock
    script_hit = False

    if has_non_latin:
        for src, dst in SCRIPT_QUERY_SUBSTRINGS:
            if src in working:
                working = working.replace(src, f" \x02{dst}\x03 ")
                script_hit = True
        if foreign_clock or script_hit:
            working = SCRIPT_PARTICLES_NOISE.sub(" ", working)

    folded = fold(working)

    unmarked = re.sub(r"\x02[^\x03]*\x03", " ", folded)
    raw_words = TOKEN.findall(unmarked)
    if not matched_foreign:
        en_fr_hits = sum(1 for w in raw_words if w in FOREIGN_STOP_TERMS)
        vi_hits = sum(1 for w in raw_words if w in STOP_TERMS)
        pure_vi_hits = sum(1 for w in raw_words if w in VI_ASCII_INDICATORS)
        has_phrase_hit = any(pattern.search(unmarked) for pattern, _ in _LATIN_PHRASE_PATTERNS)
        if pure_vi_hits >= 2 and not has_phrase_hit:
            return folded.replace("\x02", " ").replace("\x03", " "), False
        if not (has_phrase_hit and vi_hits == 0) and en_fr_hits == 0:
            return folded.replace("\x02", " ").replace("\x03", " "), False
        matched_foreign = True

    def _sub_outside_protected(text_in: str) -> str:
        segments = re.split(r"(\x02[^\x03]*\x03)", text_in)
        for idx in range(0, len(segments), 2):
            seg = segments[idx]
            for pattern, dst in _LATIN_PHRASE_PATTERNS:
                if pattern.search(seg):
                    seg = pattern.sub(f" \x02{dst}\x03 ", seg)
            segments[idx] = seg
        return "".join(segments)

    folded = _sub_outside_protected(folded)

    if matched_foreign:
        final_tokens: list[str] = []
        for segment in re.split(r"(\x02[^\x03]*\x03)", folded):
            if segment.startswith("\x02") and segment.endswith("\x03"):
                final_tokens.extend(TOKEN.findall(segment[1:-1]))
            else:
                final_tokens.extend(tok for tok in TOKEN.findall(segment) if tok not in FOREIGN_STOP_TERMS)
        folded = " ".join(final_tokens)

    return folded, foreign_clock


def terms_in(folded_text: str) -> list[str]:
    tokens = ASCII_TOKEN.findall(folded_text) if folded_text.isascii() else TOKEN.findall(folded_text)
    terms: list[str] = []
    covered_until = 0
    n_tokens = len(tokens)
    trie_get = _ALIAS_TRIE.get
    named = NAMED_SUBJECTS
    stops = STOP_TERMS
    for offset, token in enumerate(tokens):
        node = trie_get(token)
        if node is not None:
            best_concept: str | None = None
            best_end = offset
            cur = offset
            cur_node = node
            while True:
                end = cur + 1
                concept = cur_node.get("")
                if concept is not None and (offset >= covered_until or (concept in named and end > covered_until)):
                    best_concept = concept
                    best_end = end
                if end >= n_tokens:
                    break
                nxt = cur_node.get(tokens[end])
                if nxt is None:
                    break
                cur = end
                cur_node = nxt
            if best_concept is not None:
                terms.append(best_concept)
                covered_until = best_end
            elif offset >= covered_until and len(token) > 1 and token not in stops:
                terms.append(token)
        elif offset >= covered_until and len(token) > 1 and token not in stops:
            terms.append(token)
    return terms


@dataclass(frozen=True)
class Passage:
    guide: "PortalContent"
    section: str | None
    section_number: int
    text: str
    body_terms: set[str]
    heading_terms: set[str]
    phrases: set[tuple[str, str]]


_PARSED_GUIDE_BODY_CACHE: dict[tuple[object, int, int], tuple[tuple[str | None, int, str, set[str], set[str], set[tuple[str, str]]], ...]] = {}
_MAX_GUIDE_BODY_CACHE = 2048


def _parse_guide_body_rows(body: str):
    if not body:
        return ()
    raw_lines = body.splitlines()
    folded_lines = fold("\n".join(raw_lines)).split("\n")
    rows = []
    section = None
    article = None
    article_tokens: list[str] = []
    section_number = 0
    heading_terms: set[str] = set()
    heading_phrases: set[tuple[str, str]] = set()
    heading_prefixes = ("#", "dieu ", "muc ", "chuong ", "khoan ")
    for line_number, (raw_line, folded_raw) in enumerate(zip(raw_lines, folded_lines)):
        line = raw_line.strip()
        if not line:
            continue
        f_line = folded_raw.strip()
        heading = HEADING.match(line) if f_line.startswith(heading_prefixes) else None
        if heading:
            label = line[heading.end():]
            f_label = SECTION_NUMBER.sub("", fold(label))
            section_number = line_number
            heading_tokens = terms_in(f_label)
            section = label
            if article and SUBSECTION.match(label):
                section = f"{article} · {label}"
                heading_tokens = article_tokens + heading_tokens
            else:
                if ARTICLE.match(label):
                    article = label
                    article_tokens = heading_tokens
                else:
                    article = None
                    article_tokens = []
            heading_terms = set(heading_tokens)
            heading_phrases = set(zip(heading_tokens, heading_tokens[1:]))
        elif 3 <= len(line) <= 750:
            body_tokens = terms_in(f_line)
            rows.append(
                (
                    section,
                    section_number if section is not None else line_number,
                    line,
                    set(body_tokens),
                    heading_terms,
                    heading_phrases | set(zip(body_tokens, body_tokens[1:])),
                )
            )
    return tuple(rows)


def guide_passages(guides):
    for guide in guides:
        body = getattr(guide, "body", "") or ""
        gid = getattr(guide, "id", None)
        ver = getattr(guide, "version", None)
        if gid is not None and isinstance(ver, int):
            cache_key = (gid, ver, hash(body))
            cached_rows = _PARSED_GUIDE_BODY_CACHE.get(cache_key)
            if cached_rows is None:
                if len(_PARSED_GUIDE_BODY_CACHE) >= _MAX_GUIDE_BODY_CACHE:
                    _PARSED_GUIDE_BODY_CACHE.pop(next(iter(_PARSED_GUIDE_BODY_CACHE)))
                cached_rows = _parse_guide_body_rows(body)
                _PARSED_GUIDE_BODY_CACHE[cache_key] = cached_rows
        else:
            cached_rows = _parse_guide_body_rows(body)
        for sec, sec_num, line, b_terms, h_terms, phrs in cached_rows:
            yield Passage(guide, sec, sec_num, line, b_terms, h_terms, phrs)


def rank_passages(passages, query_tokens, topic_terms):
    include_titles = len(passages) > 250
    title_cache: dict[int, tuple[set[str], set[tuple[str, str]]]] = {}
    if include_titles:
        for passage in passages:
            gid = id(passage.guide)
            if gid not in title_cache:
                raw_title = getattr(passage.guide, "title", "") or ""
                t_toks = terms_in(SECTION_NUMBER.sub("", fold(raw_title))) if raw_title else []
                title_cache[gid] = (set(t_toks), set(zip(t_toks, t_toks[1:])))

    counts = Counter(
        term
        for passage in passages
        for term in (
            (passage.body_terms | passage.heading_terms | title_cache[id(passage.guide)][0])
            if include_titles
            else (passage.body_terms | passage.heading_terms)
        )
    )
    weights = {
        term: (1 + log((1 + len(passages)) / (1 + counts[term]))) * (2 if term in CONCEPTS else 1)
        for term in topic_terms
    }
    adjacent = set(zip(query_tokens, query_tokens[1:]))
    ranked = []
    for passage in passages:
        t_terms, t_phrases = title_cache[id(passage.guide)] if include_titles else (set(), set())
        body_matches = topic_terms & passage.body_terms
        sec_head_matches = topic_terms & passage.heading_terms
        title_only_matches = (topic_terms & t_terms) - sec_head_matches
        if body_matches or sec_head_matches or title_only_matches:
            score = (
                2 * fsum(weights[term] for term in body_matches)
                + 2 * fsum(weights[term] for term in sec_head_matches)
                + 0.75 * fsum(weights[term] for term in title_only_matches)
                + fsum(weights[term] for term in body_matches | sec_head_matches | title_only_matches)
                + 3 * len(adjacent & (passage.phrases | t_phrases))
            )
            ranked.append((score, passage))
    return sorted(ranked, key=lambda item: -item[0])


def has_clock_value(text: str) -> bool:
    folded = fold(text)
    return any(
        ":" in match[0]
        or not (
            DURATION_BEFORE.search(folded[:match.start()])
            or DURATION_AFTER.match(folded[match.end():])
        )
        for match in CLOCK_VALUE.finditer(folded)
    )


def _clock_signature(text: str) -> frozenset[str]:
    folded = fold(text)
    tokens: set[str] = set()
    for match in CLOCK_VALUE.finditer(folded):
        raw = match[0]
        if ":" in raw or not (
            DURATION_BEFORE.search(folded[:match.start()])
            or DURATION_AFTER.match(folded[match.end():])
        ):
            norm = re.sub(r"\s+", "", raw).replace("h", ":")
            if norm.endswith(":"):
                norm += "00"
            tokens.add(norm)
    return frozenset(tokens)


CLOCK_POLITE_FILLERS = frozenset({
    "minh", "muon", "nho", "xin", "giup", "biet", "lau", "vui", "long",
    "greenassistant", "greencity", "tro", "ly", "tra", "cuu", "huong", "dan",
    "quy", "dinh", "noi", "hien", "hanh", "chinh", "thuc", "kiem", "dieu", "khoan", "ap", "dung",
    "khung", "phuc", "vu", "cu",
})


def clock_passages(ranked, topic_terms):
    facilities = FACILITIES & topic_terms
    if len(facilities) > 1:
        return []
    required_terms = (topic_terms - CLOCK_POLITE_FILLERS) or topic_terms
    if "ho boi" in facilities:
        required_terms = (required_terms - {"boi", "di"}) or required_terms
    candidates = [
        (score, passage) for score, passage in ranked
        if required_terms <= (
            passage.body_terms
            | passage.heading_terms
            | set(terms_in(fold(passage.section or "")))
            | set(terms_in(SECTION_NUMBER.sub("", fold(getattr(passage.guide, "title", "") or ""))))
        )
    ]
    if not candidates:
        return []
    def _allows_facility_row(p_obj) -> bool:
        extra_facs = (FACILITIES & p_obj.body_terms) - facilities
        if not extra_facs:
            return True
        low_txt = p_obj.text.lower()
        return "hạng mục" in low_txt and "khung giờ chuẩn áp dụng" in low_txt

    valid_clock_candidates = [
        (score, passage)
        for score, passage in candidates
        if _allows_facility_row(passage)
        and has_clock_value(passage.text)
    ]
    pool = valid_clock_candidates if valid_clock_candidates else candidates
    best_score, best = pool[0]
    section = (best.guide.id, best.section_number)
    best_sig = _clock_signature(best.text)
    if any(
        (passage.guide.id, passage.section_number) != section
        and _clock_signature(passage.text) != best_sig
        for score, passage in pool if score == best_score
    ):
        return []
    return [
        (score, passage) for score, passage in pool
        if (passage.guide.id, passage.section_number) == section
        and _allows_facility_row(passage)
        and has_clock_value(passage.text)
    ]


def relevant_passages_lexical(guides, query: str) -> list[dict]:
    folded_query, foreign_clock = expand_query_for_vietnamese_search(query)
    tokens = terms_in(folded_query)
    asks_for_clock_time = foreign_clock or CLOCK_QUESTION.search(folded_query) or (
        CLOCK_WHEN.search(folded_query) and (CLOCK_ACCESS.search(folded_query) or FACILITIES.intersection(tokens))
    )
    if asks_for_clock_time:
        tokens = [term for term in tokens if term not in CLOCK_TERMS]
    topic_terms = set(tokens)
    if not topic_terms:
        return []
    passages = list(guide_passages(guides))
    subjects = topic_terms & NAMED_SUBJECTS
    if subjects:
        passages = [
            passage for passage in passages
            if subjects & ((NAMED_SUBJECTS & passage.body_terms) or passage.heading_terms)
        ]
    ranked = rank_passages(passages, tokens, topic_terms)
    if asks_for_clock_time:
        ranked = clock_passages(ranked, topic_terms)
    return [
        {"guide": passage.guide, "section": passage.section, "text": passage.text}
        for _, passage in ranked[:3]
    ]


def relevant_passages(
    guides,
    query: str,
    *,
    use_hybrid: bool = True,
    limit: int = 5,
    session=None,
    context=None,
    settings=None,
    extra_queries: list[str] | None = None,
    include_parent: bool = True,
) -> list[dict]:
    if not use_hybrid:
        return relevant_passages_lexical(guides, query)[:limit]
    from app.ai.retrieval.hybrid_retriever import hybrid_retrieve_passages

    return hybrid_retrieve_passages(
        guides,
        query,
        limit=limit,
        use_hybrid=True,
        session=session,
        context=context,
        settings=settings,
        extra_queries=extra_queries,
        include_parent=include_parent,
    ).passages


class RewrittenQuerySchema(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    rewritten_query: str = Field(min_length=2, max_length=400)
    sub_queries: list[str] = Field(default_factory=list, max_length=3)


async def rewrite_query_with_local_llm(
    provider: Any,
    query: str,
    *,
    correlation_id: str | UUID | None = None,
) -> tuple[str, list[str]]:
    cleaned = " ".join(query.split())
    if (
        provider is None
        or len(cleaned) < 8
        or (hasattr(provider, "is_known_offline_for_text") and provider.is_known_offline_for_text())
    ):
        return cleaned, []
    try:
        raw = await provider.generate_content(
            json.dumps({"query": cleaned[:600]}, ensure_ascii=False),
            system_instruction=QUERY_REWRITE_INSTRUCTION,
            response_schema=RewrittenQuerySchema.model_json_schema(),
            schema_name="rag_query_rewrite",
            correlation_id=correlation_id,
        )
        parsed = RewrittenQuerySchema.model_validate_json(raw)
        subs = [s.strip() for s in parsed.sub_queries if len(s.strip()) >= 4]
        return parsed.rewritten_query.strip() or cleaned, subs[:3]
    except Exception:
        return cleaned, []
