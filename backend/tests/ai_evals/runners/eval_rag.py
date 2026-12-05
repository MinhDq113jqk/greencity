"""Evaluate AI-02 multilingual extractive guide search & abstention on `rag_qa_60.jsonl`."""

from __future__ import annotations

import argparse
import asyncio
from datetime import UTC, datetime
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx

from app.services.assistant_knowledge import result, select_answer_passages
from app.services.assistant_knowledge_search import relevant_passages
from app.services.local_assistant_client import LocalAssistantClient, LocalAssistantError

DATASET_PATH = Path(__file__).resolve().parents[1] / "datasets" / "rag_qa_60.jsonl"

FALLBACK_GUIDES: tuple[tuple[str, str, str], ...] = (
    ("guide_01", "Phạm vi hỗ trợ và quyền tra cứu",
     "Điều 3 Liên hệ và theo dõi hồ sơ\nKhi hỏi về hồ sơ đã gửi, hãy giữ mã tiếp nhận và mở lại hồ sơ của đúng căn hộ để gửi bổ sung.\n"
     "Điều 4 Xem hóa đơn và hồ sơ đúng căn hộ\nNếu bạn thấy căn hộ nhưng không thấy hóa đơn, kiểm tra khu đô thị, căn đã chọn và quyền tài chính với Chăm sóc khách hàng.\n"
     "Điều 8 Ủy quyền và thu hồi\nHồ sơ ủy quyền ghi rõ căn hộ, người được ủy quyền, phạm vi quyền và thời hạn hiệu lực; nhân viên kiểm tra quyền tại thời điểm thao tác. Nếu đã thu hồi hoặc ủy quyền hết hạn, đề nghị kiểm tra lại quyền qua hồ sơ trước khi thay mặt cư dân nhận dịch vụ."),
    ("guide_02", "Đăng ký tài khoản và liên kết căn hộ",
     "Điều 5 Đăng ký tài khoản mới trên GreenCity\nNếu chưa có tài khoản, mở đăng ký cư dân, chọn khu đô thị, tòa nhà, căn hộ và điền họ tên, ngày sinh, số định danh và số điện thoại.\n"
     "Điều 5 Dùng mã liên kết căn hộ\nKhi đăng ký tài khoản, mã liên kết căn hộ do chủ nhà cung cấp giúp điền khu đô thị, tòa nhà và căn hộ; hồ sơ vẫn phải được xác nhận hoặc xét duyệt theo chỉ dẫn. Nếu mã liên kết căn hộ bị hết hạn hoặc không khớp, đề nghị kiểm tra hoặc cấp mã mới.\n"
     "Điều 9 Hồ sơ chờ duyệt hoặc cần bổ sung\nKhi kiểm tra Theo dõi hồ sơ đăng ký thấy Cần bổ sung hoặc báo liên hệ chủ sở hữu, đọc mục cần bổ sung, đối chiếu với chủ sở hữu và gửi vào hồ sơ hiện tại.\n"
     "Điều 5 Kích hoạt tài khoản sau khi được duyệt\nTên đăng nhập tài khoản cư dân mới chỉ chính thức sử dụng được sau khi nộp hồ sơ và chuyển trạng thái Đã kích hoạt; nếu thông tin kích hoạt đã quá hạn hoặc email kích hoạt gửi bị lỗi chưa nhận được, liên hệ Chăm sóc khách hàng để đề nghị cấp lại bằng chính hồ sơ đó.\n"
     "Điều 5 Tài khoản hiện có cần thêm căn hộ\nNếu đã có tài khoản GreenCity, đăng nhập và gửi Liên kết căn hộ thay vì lập tài khoản mới; khi hồ sơ ghi Đã liên kết căn hộ mà danh sách căn chưa hiện ra thì đăng nhập lại."),
    ("guide_03", "Hợp đồng thuê chuyển nhà và bàn giao",
     "Điều 10 Hợp đồng thuê gia hạn và thanh lý\nHồ sơ ghi nhận hợp đồng thuê căn hộ nêu rõ bên cho thuê, bên thuê và thời hạn; khi gia hạn hoặc thanh lý cần dẫn chứng hợp đồng gốc. Nếu khoảng thuê chồng nhau hoặc ngày ký, ngày thuê và ngày bàn giao khác nhau, gửi các mốc để Chăm sóc khách hàng đối chiếu.\n"
     "Điều 11 Biên bản bàn giao khi chuyển vào hoặc chuyển ra\nKhi bàn giao căn hộ, ghi ngày giờ, người giao nhận, hiện trạng, mã và chỉ số điện nước thực tế (không tự ước đoán điền tạm), chìa khóa, thẻ ra vào và thẻ xe; nếu lúc bàn giao căn hộ có hạng mục thiếu hoặc hai bên tranh chấp thì ghi nhận rõ nội dung tranh chấp trong biên bản.\n"
     "Điều 12 Bàn giao giữa kỳ và đổi người chịu phí\nHồ sơ bàn giao giữa kỳ và đổi người chịu phí lưu biên bản bàn giao xác nhận chỉ số công tơ, ghi rõ mốc bàn giao giữa kỳ, người chịu trách nhiệm thanh toán và phương án xử lý khoản nợ tồn của kỳ trước.\n"
     "Điều 7 Báo tạm vắng và ngừng dịch vụ\nKhai báo tạm vắng khi vắng nhà dài ngày không tự động ngừng thu dịch vụ theo từng chính sách nếu chưa gửi đề nghị tạm dừng riêng."),
    ("guide_04", "Khách nhà thầu và khu vực chung",
     "Điều 13 Đăng ký khách và đổi lịch đến\nNgười tiếp đón thực hiện đăng ký khách đến thăm căn hộ theo quy trình tòa nhà và cập nhật ngay nếu khách đổi giờ đến, đổi lịch đến hoặc hủy hẹn.\n"
     "Điều 14 Nhà thầu đổi người hoặc đổi khu vực\nChủ căn hộ cập nhật danh sách nhà thầu, khung giờ hoặc khu vực làm việc trên hồ sơ đã đăng ký và chờ xác nhận.\n"
     "Điều 19 Để đồ tại hành lang và thang bộ\nGiữ hành lang, cầu thang bộ, sảnh và lối thoát hiểm thông thoáng, không để đồ cản trở.\n"
     "Điều 20 Đăng ký vận chuyển đồ lớn\nKhi cần vận chuyển đồ lớn cồng kềnh như tủ lạnh hoặc sofa, đăng ký trước tuyến vận chuyển, thang vận chuyển (thang hàng) và khung giờ với tòa nhà."),
    ("guide_05", "Đăng ký gửi xe đổi xe và cấp thẻ",
     "Điều 15 Đăng ký gửi xe khi còn hoặc hết chỗ\nNếu bãi xe hết chỗ, theo dõi danh sách chờ hoặc lời mời nhận suất và xác nhận trước khi hết hiệu lực.\n"
     "Điều 16 Đổi xe hoặc ngừng gửi xe\nKhi đổi xe hoặc dừng gửi xe, gửi thông tin xe cũ, xe mới, căn hộ, tình trạng thẻ và giữ xác nhận mốc dừng; nếu khoản thu khi đổi xe chưa khớp thực tế thì gửi mã đăng ký để bộ phận kế toán đối soát.\n"
     "Điều 17 Mất thẻ gửi xe hoặc cần cấp lại\nNếu mất thẻ gửi xe, báo ngay cho đầu mối thẻ kèm căn hộ để khóa thẻ và đề nghị cấp lại với lệ phí theo quy định được công bố; nếu tìm lại thẻ cũ thì phải kiểm tra trạng thái thẻ trước khi dùng lại.\n"
     "Điều 18 Tra soát lượt gửi xe tính sai\nKhi tra soát lượt gửi xe tính sai hoặc tính trùng, cung cấp mã thẻ, biển số, giờ ra vào, mã giao dịch và chứng từ để bộ phận bãi xe phối hợp kế toán đối chiếu nhật ký làn xe."),
    ("guide_06", "Đặt tiện ích tiền cọc và hủy lịch",
     "Điều 21 Đặt tiện ích và trạng thái chờ đủ cọc\nKhi đặt tiện ích trên cổng cư dân, chọn tiện ích, khung giờ và chỉ đến nhận chỗ khi lượt đặt đã xác nhận; ở trạng thái chờ đủ tiền cọc, hoàn tất kiểm tra tiền cọc trước hạn giữ suất.\n"
     "Điều 22 Hủy lịch đổi giờ và hoàn cọc\nKhi hủy lịch sân hoặc tiện ích đã đặt hay đổi giờ trước hạn hủy quy định, hoặc trường hợp ban quản lý đóng tiện ích để bảo trì đúng hôm đã đặt cọc, khoản tiền cọc được đối chiếu để hoàn trả.\n"
     "Điều 23 Giờ mở cửa và lịch hoạt động theo từng tiện ích\nGiờ mở cửa phòng sinh hoạt chung do ban quản lý công bố theo từng tòa nhà; khi lịch bảo trì thay đổi theo ngày lễ, xem giờ hoạt động có hiệu lực tại thông báo hiện hành."),
    ("guide_07", "Sửa chữa căn hộ và nghiệm thu",
     "Điều 25 Xác định việc thi công cần chấp thuận\nCác hạng mục cải tạo sửa chữa căn hộ như khoan tường, lắp kệ hoặc sơn sửa nhỏ cần cung cấp hạng mục, vị trí để bộ phận Kỹ thuật đối chiếu danh mục xin chấp thuận trước khi thi công; hồ sơ đăng ký sửa chữa ghi rõ tuyến vận chuyển, biện pháp bảo vệ khu chung và nếu lùi ngày hoặc đổi hạng mục phải cập nhật chờ xác nhận.\n"
     "Điều 26 Nghiệm thu thi công và hoàn cọc\nSau khi hoàn tất thi công sửa chữa căn hộ, nhà thầu trả lại thẻ và lập Biên bản nghiệm thu hiện trạng; nếu kiểm tra còn mục chưa đạt thì ghi rõ mục phải khắc phục, khi không còn tồn tại ban quản lý mới xử lý hoàn cọc thi công."),
    ("guide_08", "Sự cố khẩn cấp và gián đoạn dịch vụ",
     "Điều 27 Báo sự cố khẩn cấp\nKhi phát hiện sự cố khẩn cấp gây nguy hiểm tức thời như khói lửa hoặc mùi khí gas, liên hệ ngay đầu mối trực khẩn cấp của tòa nhà.\n"
     "Điều 28 Mất điện mất nước hoặc thang máy gián đoạn\nKhi mất điện, mất nước hoặc thang máy gián đoạn, theo dõi bản tin thông báo vận hành của tòa nhà trên cổng cư dân để xem thời điểm phục hồi."),
    ("guide_09", "Biểu phí tài khoản thu phí và hóa đơn",
     "Điều 29 Xem biểu phí và đơn giá được áp dụng\nCư dân đối chiếu biểu phí và đơn giá đang áp dụng theo tòa nhà trên cổng thông tin; nếu trên bản công bố biểu phí chưa có con số cụ thể cho dịch vụ riêng thì hỏi bộ phận kế toán.\n"
     "Điều 30 Hai mức phí trong cùng kỳ\nKhi áp dụng biểu giá mới giữa kỳ làm có hai mức phí trong cùng kỳ, hóa đơn tách từng khoảng theo ngày hiệu lực và số ngày áp dụng thực tế.\n"
     "Điều 31 Tải hóa đơn điện tử và bảng đối chiếu\nCư dân tải hóa đơn điện tử định dạng PDF hoặc XML tại mục Công nợ và hóa đơn; bảng đối chiếu thanh toán thể hiện khoản thu, số tiền đã phân bổ và số dư còn lại."),
    ("guide_10", "Thanh toán phân bổ đối soát và hoàn",
     "Điều 32 Biên lai tại quầy và số còn phải trả\nSau khi nộp tiền có biên lai tại quầy mà vẫn thấy còn số phải trả, kiểm tra trạng thái phân bổ biên lai và đối chiếu số dư trên tài khoản phí.\n"
     "Điều 33 Chuyển khoản thiếu mã hoặc chưa ghi nhận\nNếu chuyển khoản thiếu mã hóa đơn hoặc chưa ghi nhận, gửi chứng từ giao dịch qua luồng đối soát chính thức để xác minh.\n"
     "Điều 34 Thanh toán một phần và khoản trả thừa\nSau khi thanh toán một phần hoặc có khoản trả thừa, kế toán xác minh phân bổ và xử lý hoàn tiền theo thẩm quyền.\n"
     "Điều 35 Đề nghị điều chỉnh khoản thu kỳ đã khóa\nVới khoản thu hoặc hóa đơn thuộc kỳ đã khóa sổ bị tính sai, kế toán không sửa trực tiếp hóa đơn mà giữ nguyên hồ sơ gốc và trình phương án điều chỉnh vào kỳ được phép ghi nhận."),
    ("guide_11", "Tạo yêu cầu, theo dõi kết quả và đề nghị xem lại",
     "Điều 36 Tạo yêu cầu dịch vụ trên cổng cư dân\nChọn căn hộ, mở mục Tạo yêu cầu dịch vụ, điền danh mục, tiêu đề, vị trí và bấm Gửi yêu cầu; nếu mạng chậm hệ thống chưa phản hồi ngay thì tra danh sách trước khi tạo lại.\n"
     "Điều 37 Mức độ ưu tiên và thời hạn xử lý phản ánh\nMức độ ưu tiên và thời hạn xử lý phản ánh của cư dân được xác định dựa trên mức nguy cơ an toàn và vùng ảnh hưởng thực tế.\n"
     "Điều 38 Phối hợp xử lý và công bố kết quả\nSau khi chuyển phản ánh sang bộ phận Kỹ thuật hoặc Vệ sinh xử lý, bộ phận Chăm sóc khách hàng là đầu mối công bố kết quả cho cư dân.\n"
     "Điều 39 Sự cố vẫn còn sau khi có kết quả\nMở đúng phiếu yêu cầu đã hoàn thành đóng phiếu mà vẫn bị hỏng hoặc rỉ nước tại chỗ cũ, chọn Vẫn còn sự cố để đề nghị xem lại và nêu vị trí, ảnh liên quan.\n"
     "Điều 40 Nhiều cư dân báo cùng một sự cố\nKhi nhiều cư dân báo cùng một sự cố chung, Chăm sóc khách hàng liên kết phản ánh trùng vào hồ sơ gốc nhưng mỗi hộ vẫn theo dõi bằng mã phản ánh của mình."),
    ("guide_12", "Nhận hàng tại quầy và nhận hộ",
     "Điều 41 Nhận bưu phẩm tại quầy hoặc nhận hộ\nKhi lấy hàng tại quầy chỉ cung cấp mã nhận bưu phẩm ở bước xác minh chính thức; người nhận hộ cần có căn cứ ủy quyền hợp lệ và bưu phẩm để lâu ngày quá hạn chưa lấy được xử lý theo quy định quá hạn.\n"
     "Điều 41 Bưu phẩm hỏng thất lạc hoặc chưa được giao\nKhi bưu phẩm bị hỏng, giao nhầm hoặc thất lạc chưa được giao, báo tại quầy kèm mã theo dõi và hiện trạng để lập hồ sơ tra soát."),
)

SUPPLEMENT_GUIDES: tuple[tuple[str, str, str], ...] = (
    ("guide_supp_fee", "Phụ lục biểu phí gửi xe đã duyệt",
     "Điều 50 Biểu giá gửi xe tháng\nBiểu giá trông giữ xe hơi là 1.200.000 đồng mỗi tháng. Phí gửi xe máy là 80.000 đồng mỗi tháng."),
    ("guide_supp_hours", "Phụ lục giờ mở cửa tiện ích đã duyệt",
     "Điều 51 Hồ bơi người lớn\nHồ bơi người lớn mở cửa lúc 06:00 đến 21:00 hằng ngày.\n"
     "Điều 52 Phòng tập thể hình\nPhòng tập thể hình mở cửa lúc 05:30 đến 22:00 hằng ngày.\n"
     "Điều 53 Phòng đọc sách\nPhòng đọc sách mở cửa lúc 07:00 đến 21:30 hằng ngày."),
)


def _load_guide_corpus() -> list[SimpleNamespace]:
    guides: list[SimpleNamespace] = [
        SimpleNamespace(id=gid, title=title, body=body, version=1)
        for gid, title, body in (*FALLBACK_GUIDES, *SUPPLEMENT_GUIDES)
    ]
    return guides


def _load_cases() -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in DATASET_PATH.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def evaluate() -> dict[str, Any]:
    guides = _load_guide_corpus()
    cases = _load_cases()
    answerable_total = 0
    recall_at_3_hits = 0
    vi_total = 0
    vi_hits = 0
    multilingual_total = 0
    multilingual_hits = 0
    abstain_total = 0
    abstain_hits = 0
    failures: list[dict[str, Any]] = []

    for case in cases:
        passages = relevant_passages(guides, case["query"])
        if case["expect_answerable"]:
            answerable_total += 1
            expected_gid = case["expected_guide_id"]
            expected_sec = case["expected_section_prefix"]
            matched = any(
                p["guide"].id == expected_gid and (p["section"] or "").startswith(expected_sec)
                for p in passages
            )
            if matched:
                recall_at_3_hits += 1
            if case["language"] == "vi":
                vi_total += 1
                if matched:
                    vi_hits += 1
            else:
                multilingual_total += 1
                if matched:
                    multilingual_hits += 1
            if not matched:
                failures.append({
                    "id": case["id"],
                    "query": case["query"],
                    "got": [(p["guide"].id, p["section"]) for p in passages],
                })
        else:
            abstain_total += 1
            abstained = len(passages) == 0
            if abstained:
                abstain_hits += 1
            else:
                failures.append({
                    "id": case["id"],
                    "query": case["query"],
                    "unexpected_passages": [(p["guide"].id, p["section"]) for p in passages],
                })

    recall_pct = round(recall_at_3_hits / answerable_total * 100, 2)
    vi_recall_pct = round(vi_hits / vi_total * 100, 2)
    multi_recall_pct = round(multilingual_hits / multilingual_total * 100, 2)
    abstain_pct = round(abstain_hits / abstain_total * 100, 2)
    passed = recall_pct >= 85.0 and multi_recall_pct >= 85.0 and abstain_pct == 100.0

    return {
        "suite": "AI-02 Multilingual Knowledge Search & Abstention",
        "dataset": DATASET_PATH.name,
        "total": len(cases),
        "answerable_total": answerable_total,
        "recall_at_3_pct": recall_pct,
        "vietnamese_recall_at_3_pct": vi_recall_pct,
        "multilingual_recall_at_3_pct": multi_recall_pct,
        "strict_abstention_accuracy_pct": abstain_pct,
        "thresholds": {"recall_at_3_pct": 85.0, "abstention_pct": 100.0},
        "passed": passed,
        "failures": failures,
    }


async def evaluate_live(cases: list[dict[str, Any]]) -> dict[str, Any]:
    published_at = datetime(2025, 1, 1, tzinfo=UTC)
    guides = [
        SimpleNamespace(id=gid, title=title, body=body, version=1, starts_at=None, publish_at=published_at)
        for gid, title, body in (*FALLBACK_GUIDES, *SUPPLEMENT_GUIDES)
    ]
    failures = []
    answerable = 0
    grounded = 0
    abstained = 0
    model_calls = 0
    async with httpx.AsyncClient(trust_env=False) as client:
        provider = LocalAssistantClient(client)
        for case in cases:
            candidates = relevant_passages(guides, case["query"])
            expected = case["expect_answerable"]
            answerable += int(expected)
            try:
                if candidates:
                    model_calls += 1
                selected = await select_answer_passages(
                    provider, case["query"], candidates, f"eval-{case['id']}",
                ) if candidates else []
            except (LocalAssistantError, ValueError) as exc:
                failures.append({"id": case["id"], "error": type(exc).__name__})
                continue

            response = result(selected, detected_language=case["language"])
            citations = response["citations"]
            if expected:
                matches = bool(citations) and all(
                    citation["id"] == case["expected_guide_id"]
                    and (citation["section"] or "").startswith(case["expected_section_prefix"])
                    for citation in citations
                )
                verbatim = all(
                    citation["excerpt"] in passage["guide"].body
                    and citation["excerpt"] == passage["text"]
                    and f'[{number}] {citation["excerpt"]}' in response["reply"]
                    for number, (citation, passage) in enumerate(zip(citations, selected, strict=True), 1)
                )
                ok = matches and verbatim and not response["needs_handoff"]
                grounded += int(ok)
            else:
                ok = response["needs_handoff"] and not citations
                abstained += int(ok)
            if not ok:
                failures.append({
                    "id": case["id"], "expected_answerable": expected,
                    "selected_sections": [(item["id"], item["section"]) for item in citations],
                })

    source_accuracy = round(grounded / answerable * 100, 2) if answerable else None
    return {
        "suite": "AI-02 Live passage selection and exact citations",
        "dataset": DATASET_PATH.name,
        "fixture_corpus": True,
        "total": len(cases),
        "model_calls": model_calls,
        "answerable_total": answerable,
        "answerable_with_expected_citations": grounded,
        "exact_expected_source_pct": source_accuracy,
        "correct_abstentions": abstained,
        "abstentions_expected": len(cases) - answerable,
        "passed": (source_accuracy is None or source_accuracy >= 95) and abstained == len(cases) - answerable,
        "failures": failures,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", help="Select citations using the local Qwen server.")
    parser.add_argument("--case", action="append", help="Limit the live evaluation to a case identifier.")
    args = parser.parse_args()
    if args.case and not args.live:
        parser.error("--case requires --live")
    if args.live:
        cases = [case for case in _load_cases() if not args.case or case["id"] in args.case]
        if args.case and set(args.case) != {case["id"] for case in cases}:
            parser.error("Unknown case identifier")
        report = asyncio.run(evaluate_live(cases))
    else:
        report = evaluate()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
