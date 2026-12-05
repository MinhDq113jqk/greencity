"""Measure similarity on synthetic Vietnamese report pairs within the candidate pool."""

import argparse
import json

from app.services.request_duplicates import incident_features, match_incidents


# Each pair contains two report texts, whether they share a unit, and the expected match.
# Both reports are assumed to be open and in the same building, category, and time window.
PAIRS = (
    ("Mất điện hành lang tầng 3 từ sáng", "Cúp điện ở hành lang tầng ba từ sáng", False, True),
    ("Mất nước toàn tòa nhà, mở vòi không ra", "Cả tòa nhà không có nước, vòi không chảy", False, True),
    ("Đèn nhà tắm bị chập, bóng không sáng", "Bóng đèn nhà tắm chập và không sáng", True, True),
    ("Thang máy số 2 bị kẹt ở tầng 5", "Kẹt thang máy số hai ở tầng năm", False, True),
    ("Nước rò từ trần bãi xe tầng hầm B1", "Bãi xe tầng hầm B1 bị rò nước từ trần", False, True),
    ("Kính cửa chính sảnh chính xuất hiện vết nứt", "Kính nứt trên cửa chính ngay sảnh chính", False, True),
    ("Mùi rác nặng gần phòng rác tầng 7", "Phòng rác tầng bảy có mùi rác nặng", False, True),
    ("Van dưới chậu rửa bếp bị rò nước", "Nước rỉ liên tục ở chân van bồn rửa nhà bếp", True, True),
    ("Mất điện tại sảnh chính, đèn và quạt đều tắt", "Sảnh chính cúp điện, quạt và đèn tắt hết", False, True),
    ("Cửa thang máy 1 không khép được ở tầng 2", "Cửa thang máy số 1 ở tầng hai không đóng được", False, True),
    ("Nước dềnh lên từ cống giữa bãi xe hầm B2", "Bãi xe hầm B2 ngập nước do cống trào lên", False, True),
    ("Chuông cửa căn hộ bấm không kêu", "Bấm chuông cửa căn hộ không nghe tiếng", True, True),
    ("Mưa làm thấm nước qua khung cửa sổ phòng ngủ", "Khung cửa sổ phòng ngủ bị thấm nước lúc mưa", True, True),
    ("Cửa tự động lối vào sảnh chính mở liên tục", "Cửa tự động ở lối vào sảnh chính không khép lại", False, True),
    ("Đèn trần hành lang tầng 8 chớp liên tục", "Đèn trần ở hành lang tầng tám liên tục nhấp nháy", False, True),
    ("Ống cấp nước máy giặt bị bung khỏi van", "Vòi nước máy giặt tuột đầu nối với van cấp", True, True),
    ("Nền sảnh chính trơn do nước đọng sau mưa", "Sảnh chính đọng nước mưa, nền rất trơn", False, True),
    ("Cửa cuốn bãi xe hầm B1 bị đứng giữa chừng", "Cửa cuốn tại bãi xe hầm B1 dừng giữa hành trình", False, True),
    ("Tiếng rít từ quạt hút nhà vệ sinh", "Quạt thông gió trong nhà vệ sinh kêu rít", True, True),
    ("Hành lang tầng mười có gạch lát bị bong", "Gạch nền hành lang tầng 10 bong lên", False, True),
    ("Mất điện hành lang tầng 3", "Mất điện hành lang tầng 4", True, False),
    ("Đèn nhà tắm không sáng", "Đèn nhà tắm không sáng", False, False),
    ("Mất nước toàn tòa nhà", "Rò nước đường ống toàn tòa nhà", False, False),
    ("Thang máy số 1 bị kẹt ở tầng 4", "Thang máy số 2 bị kẹt ở tầng 4", True, False),
    ("Hành lang tầng 3 có mùi khét cạnh tủ điện", "Hành lang tầng 3 có mùi khét từ thùng rác", False, False),
    ("Nước ngập bãi xe tầng hầm B1", "Nước ngập bãi xe tầng hầm B2", False, False),
    ("Đèn phòng khách không sáng", "Đèn phòng ngủ không sáng", True, False),
    ("Cửa thang máy số 3 mở chậm ở tầng 5", "Thang máy số 3 phát tiếng kêu ở tầng 5", False, False),
    ("Nhờ kiểm tra giúp", "Báo sự cố, nhờ hỗ trợ giúp", True, False),
    ("Thấm nước qua cửa sổ phòng ngủ sáng nay", "Nước nhỏ từ điều hòa xuống sàn phòng ngủ sáng nay", True, False),
    ("Gạch nền sảnh chính bị vỡ cạnh cửa chính", "Gạch nền sảnh chính bị vỡ cạnh quầy tiếp tân", False, False),
    ("Vòi nước lạnh bếp không chảy", "Vòi nước nóng bếp không chảy", True, False),
    ("Van nhà tắm phát tiếng kêu khi mở", "Van trong bếp phát tiếng kêu khi mở", True, False),
    ("Điều hòa phòng ngủ bị chảy nước", "Điều hòa phòng ngủ bị chảy nước", False, False),
    ("Cửa cuốn hầm B1 không phản hồi điều khiển", "Cửa cuốn hầm B2 không phản hồi điều khiển", False, False),
    ("Sảnh chính có khói từ ổ cắm điện", "Sảnh chính có khói từ chậu cây", False, False),
    ("Quạt hút nhà vệ sinh ngừng quay", "Đèn nhà vệ sinh ngừng sáng", True, False),
    ("Trần hành lang tầng 6 thấm nước từ căn 601", "Trần hành lang tầng 6 thấm nước từ căn 609", False, False),
    ("Chuông cửa căn hộ không hoạt động", "Chuông cửa căn hộ bị kẹt nút", False, False),
    ("Lối vào có nước đọng cạnh bồn hoa", "Lối vào có nước đọng gần cổng bảo vệ", False, False),
)


VALIDATION_PAIRS = (
    ("Đèn hành lang tầng 12 tắt hết sau sự cố điện", "Hành lang tầng mười hai bị cúp điện, đèn không sáng", False, True),
    ("Thang máy 07 kẹt tại tầng 4", "Tầng bốn bị kẹt thang máy số bảy", False, True),
    ("Mở vòi toàn bộ tòa nhà đều không có nước", "Toàn tòa nhà cúp nước, mở vòi không ra", False, True),
    ("Bếp có nước rỉ từ van dưới bồn rửa", "Van dưới chậu rửa nhà bếp bị rò nước", True, True),
    ("Nước đọng phủ nền sảnh chính gần cửa chính", "Cạnh cửa chính trong sảnh chính có vũng nước trên nền", False, True),
    ("Gạch hành lang tầng 6 bong sau mưa", "Hành lang tầng sáu bị bong gạch lát nền", False, True),
    ("Quạt thông gió nhà vệ sinh phát tiếng rít", "Quạt hút nhà vệ sinh kêu rít khi bật", True, True),
    ("Cửa thang máy 4 không đóng được tại tầng 9", "Tầng chín cửa thang máy số bốn không khép được", False, True),
    ("Chuông cửa phòng khách bấm không kêu", "Ấn chuông cửa ở phòng khách mà không nghe tiếng", True, True),
    ("Nước rò từ trần bãi xe hầm 2", "Trần bãi xe tầng hầm B2 rỉ nước", False, True),
    ("Đèn nhà tắm nhấp nháy mỗi khi bật", "Bật đèn phòng tắm thì chớp sáng liên tục", True, True),
    ("Mùi khét ngay cạnh tủ điện ở hành lang tầng 8", "Tủ điện hành lang tầng tám có mùi khét", False, True),
    ("Mưa tạt vào cửa sổ phòng ngủ", "Cửa sổ phòng ngủ bị mưa tạt vào", True, True),
    ("Cửa cuốn bãi xe hầm B3 không phản hồi nút bấm", "Nút bấm cửa cuốn bãi xe tầng hầm 3 không phản hồi", False, True),
    ("Phòng rác tầng 9 bốc mùi rất nặng", "Mùi hôi nặng ở phòng rác tầng chín", False, True),
    ("Vòi nước nóng trong bếp rỉ nước khi đóng", "Nước rò từ vòi nóng nhà bếp dù đã khóa", True, True),
    ("Nền sảnh chính trơn trượt vì nước đọng", "Sảnh chính có vũng nước làm sàn trơn trượt", False, True),
    ("Hành lang tầng 2 có gạch nền nứt gần cửa thang máy số 6", "Gạch lát hành lang tầng hai bị nứt cạnh thang máy 06", False, True),
    ("Dây cấp máy giặt bị tuột ở đầu van nước", "Ống cấp nước máy giặt bung ra ở chỗ nối van", True, True),
    ("Cửa tự động lối vào sảnh chính mở rồi không đóng lại", "Cửa tự động ngay lối vào sảnh chính không khép lại", False, True),
    ("Mất điện hành lang tầng mười một", "Mất điện hành lang tầng mười ba", False, False),
    ("Cửa cuốn bãi xe tầng hầm B2 bị kẹt", "Cửa cuốn bãi xe tầng hầm B3 bị kẹt", False, False),
    ("Mùi khét từ quạt hút nhà vệ sinh", "Mùi khét từ ổ cắm điện nhà vệ sinh", True, False),
    ("Đèn nhà bếp chớp sáng liên tục", "Đèn nhà bếp bị tắt hẳn", True, False),
    ("Nước tràn từ chậu rửa trong bếp", "Nước tràn từ máy giặt trong bếp", True, False),
    ("Cửa thang máy số hai mở rất chậm ở tầng 6", "Cửa thang máy 3 mở rất chậm ở tầng 6", False, False),
    ("Vòi nóng bếp mở không có nước", "Vòi lạnh bếp mở không có nước", True, False),
    ("Hành lang tầng 10 thấm nước từ căn H-1010", "Hành lang tầng 10 thấm nước từ căn H-1011", False, False),
    ("Đèn phòng khách hỏng và không sáng", "Đèn phòng ngủ hỏng và không sáng", True, False),
    ("Nước đọng sảnh chính cạnh cổng bảo vệ", "Nước đọng sảnh chính cạnh bồn hoa", False, False),
    ("Thang máy 2 có tiếng kêu ở tầng 4", "Thang máy 2 bị kẹt ở tầng 4", False, False),
    ("Mất nước cả tòa nhà", "Nước tràn ngập cả tòa nhà", False, False),
    ("Nhà vệ sinh có tiếng rít khi bật quạt hút", "Nhà vệ sinh có tiếng rít khi mở van nước", True, False),
    ("Nước mưa thấm quanh khung cửa sổ phòng ngủ", "Nước rò từ máy lạnh trong phòng ngủ", True, False),
    ("Kính cửa chính ở lối vào sảnh chính bị nứt", "Gạch lát ở lối vào sảnh chính bị nứt", False, False),
    ("Chuông cửa căn hộ bấm không phát tiếng", "Chuông cửa căn hộ bấm không phát tiếng", False, False),
    ("Mùi hôi từ thùng rác ở hành lang tầng 7", "Mùi hôi từ cống ở hành lang tầng 7", False, False),
    ("Van dưới chậu rửa nhà bếp bị rò nước", "Van dưới chậu rửa nhà tắm bị rò nước", True, False),
    ("Đèn hành lang phía đông tầng 5 bị tắt", "Đèn hành lang phía tây tầng 5 bị tắt", False, False),
    ("Quạt hút nhà vệ sinh kêu rít", "Quạt hút nhà vệ sinh ngừng quay", True, False),
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", choices=("baseline", "validation"), default="baseline")
    args = parser.parse_args()
    pairs = VALIDATION_PAIRS if args.dataset == "validation" else PAIRS
    true_positive = false_positive = false_negative = true_negative = 0
    mismatches = []
    for number, (first, second, same_unit, expected) in enumerate(pairs, start=1):
        actual = match_incidents(incident_features(first, ""), incident_features(second, ""), same_unit) is not None
        if actual and expected:
            true_positive += 1
        elif actual:
            false_positive += 1
            mismatches.append({"pair": number, "type": "false_positive"})
        elif expected:
            false_negative += 1
            mismatches.append({"pair": number, "type": "false_negative"})
        else:
            true_negative += 1
    predicted_matches = true_positive + false_positive
    actual_matches = true_positive + false_negative
    precision = true_positive / predicted_matches if predicted_matches else 0
    recall = true_positive / actual_matches if actual_matches else 0
    print(json.dumps({
        "pairs": len(pairs),
        "true_positive": true_positive,
        "false_positive": false_positive,
        "false_negative": false_negative,
        "true_negative": true_negative,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "meets_targets": precision >= 0.85 and recall >= 0.80,
        "mismatches": mismatches,
    }, indent=2))


if __name__ == "__main__":
    main()
