"""Summarize survey feedback from an allowlisted vocabulary without sharing free text."""

from collections import Counter
import json
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.services.assistant_knowledge_search import fold
from app.services.local_assistant_client import LocalAssistantError


Topic = Literal["CLEANING", "PARKING", "ELEVATOR", "SERVICE", "SECURITY", "UTILITIES", "OTHER"]
Tone = Literal["POSITIVE", "NEUTRAL", "NEGATIVE"]
TOPICS = {
    "CLEANING": ("ve sinh", "rac", "don dep", "mui hoi"),
    "PARKING": ("bai xe", "gui xe", "do xe", "ham xe"),
    "ELEVATOR": ("thang may", "ket thang"),
    "SERVICE": ("nhan vien", "cham soc khach hang", "thai do", "phan hoi"),
    "SECURITY": ("an ninh", "bao ve", "tuan tra"),
    "UTILITIES": ("dien", "nuoc", "cong to", "hoa don"),
}
SIGNALS = {
    "POSITIVE": ("hai long", "rat tot", "nhiet tinh", "sach se", "nhanh chong"),
    "NEGATIVE": ("khong hai long", "chua hai long", "qua cham", "qua ban", "thuong xuyen hong", "te", "mui hoi"),
    "NEUTRAL": ("de nghi", "mong", "gop y", "can them"),
}
NEGATED_POSITIVE = re.compile(
    r"\b(?:khong(?: he| con)?|chua) (?:" + "|".join(map(re.escape, SIGNALS["POSITIVE"])) + r")\b"
)
TOPIC_LABELS = dict(zip(TOPICS, ("vệ sinh", "bãi xe", "thang máy", "chất lượng phục vụ", "an ninh", "điện và nước")))
MIN_COMMENTS = 3
MODEL_LIMIT = 16


class OpinionLabel(BaseModel):
    model_config = ConfigDict(extra="forbid")
    index: int = Field(ge=1)
    topic: Topic
    tone: Tone


class ModelLabels(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[OpinionLabel] = Field(min_length=1, max_length=MODEL_LIMIT)


def comment_signals(comment: str) -> tuple[list[str], list[str]]:
    words = " " + re.sub(r"[^a-z]+", " ", fold(comment)) + " "
    topics = [topic for topic, phrases in TOPICS.items() if any(f" {phrase} " in words for phrase in phrases)]
    # Keep explicit negation from also contributing a positive signal.
    positive_words, negated = NEGATED_POSITIVE.subn(" ", words)
    tones = [tone for tone, phrases in SIGNALS.items()
             if (tone == "NEGATIVE" and negated)
             or any(f" {phrase} " in (positive_words if tone == "POSITIVE" else words) for phrase in phrases)]
    return topics, tones


async def summarize_comments(client, comments, correlation_id):
    if len(comments) < MIN_COMMENTS:
        return {"mode": "INSUFFICIENT", "topics": [], "tones": {}, "representatives": []}
    profiles = Counter((tuple(topics), tuple(tones)) for topics, tones in map(comment_signals, comments))
    signals = sorted(profiles, key=lambda key: (-profiles[key], key))
    labels = [OpinionLabel(index=index, topic=topics[0] if len(topics) == 1 else "OTHER",
                           tone=tones[0] if len(tones) == 1 else "NEUTRAL")
              for index, (topics, tones) in enumerate(signals, 1)]
    mode = "RULES"
    model_signals = signals[:MODEL_LIMIT]
    if client is not None and any(topics or tones for topics, tones in model_signals):
        payload = [{"index": index, "topics": topics, "tones": tones} for index, (topics, tones) in enumerate(model_signals, 1)]
        try:
            raw = await client.generate_content(json.dumps(payload), schema_name="community_survey_labels",
                response_schema=ModelLabels.model_json_schema(), correlation_id=correlation_id,
                system_instruction=("Gán một topic và một tone cho từng index. Chỉ chọn trong mã được cung cấp. "
                                    "Dùng OTHER khi không có chủ đề, NEUTRAL khi không rõ sắc thái. "
                                    "Giữ đủ index và không tạo văn bản tự do."))
            proposed = sorted(ModelLabels.model_validate_json(raw).items, key=lambda item: item.index)
            if [item.index for item in proposed] == list(range(1, len(model_signals) + 1)) and all(
                item.topic in (*topics, "OTHER") and item.tone in (*tones, "NEUTRAL")
                for item, (topics, tones) in zip(proposed, model_signals)
            ):
                labels[:len(proposed)] = proposed
                mode = "MODEL"
        except (LocalAssistantError, ValidationError):
            pass

    counts, tones, views = Counter(), Counter(), Counter()
    for label, signal in zip(labels, signals):
        count = profiles[signal]
        counts[label.topic] += count
        tones[label.tone] += count
        views[label.topic, label.tone] += count
    groups = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    audience = {"POSITIVE": "đánh giá tích cực về", "NEGATIVE": "phản ánh điểm chưa hài lòng về"}
    representatives = [f"Có {count} ý kiến {audience[tone]} {TOPIC_LABELS[topic]}."
                       for (topic, tone), count in views.most_common()
                       if topic in TOPIC_LABELS and tone in audience and count >= 2 and len(comments) >= 5][:3]
    return {"mode": mode, "topics": [{"topic": topic, "count": count} for topic, count in groups],
            "tones": {tone: tones[tone] for tone in SIGNALS}, "representatives": representatives}
