from types import SimpleNamespace

import pytest

from app.services.assistant_knowledge_search import relevant_passages


def guide(id, body):
    return SimpleNamespace(id=id, body=body)


@pytest.mark.parametrize("query", [
    "Gửi ô tô mất bao nhiêu mỗi tháng?",
    "Gui xe hoi mat bao nhieu moi thang?",
])
def test_vehicle_synonyms_rank_the_correct_price_section(query):
    excerpt = "Biểu giá trông giữ xe hơi là 800.000 đồng mỗi tháng."
    source = guide("garage", (
        "Điều 2 Gửi xe máy\nPhí gửi xe máy là 70.000 đồng mỗi tháng.\n"
        "Điều 3 Gửi ô tô\nKhoản 1 Biểu giá\n" + excerpt
    ))

    assert relevant_passages([source], query) == [{
        "guide": source, "section": "Điều 3 Gửi ô tô · Khoản 1 Biểu giá", "text": excerpt,
    }]


def test_complete_phrase_connects_recheck_to_the_correct_procedure():
    result = relevant_passages([
        guide("deposit", "Điều 22 Hoàn cọc\nKiểm tra chứng từ hoàn tiền sau khi xử lý xong."),
        guide("requests", (
            "Điều 39 Sự cố vẫn còn sau khi có kết quả\n"
            "Mở đúng yêu cầu đã giải quyết và gửi đề nghị xem lại."
        )),
    ], "Phuc tra khi xu ly xong ma su co van con?")

    assert result[0]["guide"].id == "requests"


@pytest.mark.parametrize("query", [
    "Hồ bơi mở cửa mấy giờ?",
    "Be boi mo cua may gio",
    "Gio mo cua be boi",
    "Bể bơi mở lúc nào?",
    "Giờ mở cửa?",
])
def test_opening_hours_require_a_time_for_the_requested_facility(query):
    source = guide("amenities", (
        "Điều 1 Hồ bơi\nGiờ mở cửa bể bơi do ban quản lý công bố.\n"
        "Đăng ký trước 2 giờ.\n"
        "Có thể tra giờ mở cửa phòng đọc lúc 07:00 tại điều bên dưới.\n"
        "Điều 2 Phòng đọc\nPhòng đọc mở cửa lúc 07:00 mỗi ngày.\n"
        "Điều 3 Phòng tập thể hình\nPhòng tập thể hình mở cửa lúc 06:30 mỗi ngày."
    ))

    assert relevant_passages([source], query) == []


def test_opening_hours_resolve_a_facility_alias():
    source = guide("gym", "Điều 3 Phòng tập thể hình\nPhòng tập thể hình mở cửa lúc 06:30.")
    assert relevant_passages([source], "phong gym mo cua may gio")[0]["section"] == "Điều 3 Phòng tập thể hình"


def test_opening_hours_abstain_when_authorized_sections_disagree():
    first = guide("site", "Điều 1 Hồ bơi\nHồ bơi mở cửa lúc 06:30 mỗi ngày.")
    second = guide("building", "Điều 2 Hồ bơi\nHồ bơi mở cửa lúc 08:00 mỗi ngày.")

    assert relevant_passages([first, second], "Giờ mở cửa bể bơi?") == []


def test_opening_hours_retain_a_facility_qualifier():
    source = guide("adult-pool", "Điều 1 Hồ bơi người lớn\nHồ bơi người lớn mở cửa lúc 08:00.")
    assert relevant_passages([source], "Hồ bơi trẻ em mở cửa mấy giờ?") == []


@pytest.mark.parametrize("query", [
    "How much does car parking cost per month?",
    "자동차 주차 요금은 월 얼마인가요?",
    "自動車の駐車料金は毎月いくらですか？",
    "汽车每月停车费用是多少？",
    "Quel est le tarif mensuel de stationnement voiture ?",
    "Какова стоимость парковки автомобиля в месяц?",
])
def test_multilingual_queries_rank_vietnamese_parking_fee_clause(query):
    excerpt = "Biểu giá trông giữ xe hơi là 800.000 đồng mỗi tháng."
    source = guide("garage", (
        "Điều 2 Gửi xe máy\nPhí gửi xe máy là 70.000 đồng mỗi tháng.\n"
        "Điều 3 Gửi ô tô\nKhoản 1 Biểu giá\n" + excerpt
    ))

    results = relevant_passages([source], query)
    assert len(results) >= 1
    assert results[0]["text"] == excerpt


@pytest.mark.parametrize("query", [
    "What time does the swimming pool open?",
    "수영장 운영 시간은 몇 시인가요?",
    "プールの営業時間は何時ですか？",
    "游泳池几点开门？",
    "À quelle heure ouvre la piscine ?",
    "Во сколько открывается бассейн?",
])
def test_multilingual_clock_questions_retrieve_exact_pool_hours(query):
    source = guide("amenities", (
        "Điều 1 Hồ bơi\nHồ bơi mở cửa lúc 06:30 hằng ngày.\n"
        "Điều 2 Phòng đọc\nPhòng đọc mở cửa lúc 07:00 hằng ngày."
    ))

    results = relevant_passages([source], query)
    assert len(results) == 1
    assert results[0]["section"] == "Điều 1 Hồ bơi"


@pytest.mark.parametrize("query", [
    "What time does the children's swimming pool open?",
    "어린이 수영장 운영 시간은 몇 시인가요?",
    "子供用プールの営業時間は何時ですか？",
    "儿童游泳池几点开门？",
    "What time does the sauna open?",
    "사우나 운영 시간은 몇 시인가요?",
])
def test_multilingual_clock_questions_preserve_qualifier_and_unknown_facility_abstention(query):
    source = guide("adult-pool", "Điều 1 Hồ bơi người lớn\nHồ bơi người lớn mở cửa lúc 08:00.")
    assert relevant_passages([source], query) == []
