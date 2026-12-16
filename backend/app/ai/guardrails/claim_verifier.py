from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Any

from app.ai.retrieval.query_transform import (
    STOP_TERMS,
    _has_vietnamese_diacritics,
    fold,
    terms_in,
)

NUMBER_FACT_RE = re.compile(r"\d[\d.,:/-]*\d|\d")
CITATION_TAG_RE = re.compile(r"\[(\d{1,2})\]")


@dataclass(frozen=True)
class CitationVerificationReport:
    verified: bool
    citation_accuracy_bps: int
    valid_citation_indices: list[int] = field(default_factory=list)
    invalid_citation_indices: list[int] = field(default_factory=list)
    unsupported_numbers: list[str] = field(default_factory=list)
    reason: str = "VERIFIED"


def _normalize_num(raw: str) -> str:
    stripped = raw.strip()
    if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", stripped):
        return re.sub(r"[.,]", "", stripped)
    return stripped


LIST_ENUM_MARKER_RE = re.compile(
    r"(?m)^\s*\d{1,2}[.)]\s+(?=[A-ZÀ-ỸĐa-zà-ỹđ*“\"'(])|\b(?:bước|buoc|step)\s+\d{1,2}(?=[:.)\s]|$)",
    re.IGNORECASE,
)


def extract_normalized_numbers(text: str) -> set[str]:
    without_tags = CITATION_TAG_RE.sub(" ", text or "")
    without_bullets = LIST_ENUM_MARKER_RE.sub(" ", without_tags)
    return {_normalize_num(m) for m in NUMBER_FACT_RE.findall(without_bullets)}


REPLY_FRAMING_TERMS = frozenset(
    {
        "theo",
        "noi",
        "quy",
        "dinh",
        "che",
        "ban",
        "quan",
        "ly",
        "cskh",
        "le",
        "tan",
        "an",
        "ninh",
        "ky",
        "thuat",
        "ho",
        "tro",
        "phan",
        "anh",
        "yeu",
        "cau",
        "phieu",
        "xac",
        "nhan",
        "kiem",
        "tra",
        "gui",
        "bo",
        "ung",
        "dung",
        "lien",
        "he",
        "truc",
        "tiep",
        "vui",
        "long",
        "san",
        "sang",
        "hien",
        "chua",
        "hang",
        "muc",
        "cam",
        "nang",
        "khu",
        "do",
        "thi",
        "greencity",
        "toa",
        "nha",
        "hien",
        "hanh",
        "tai",
        "lieu",
        "muc",
        "dieu",
        "khoan",
        "thong",
        "tin",
        "vui",
        "long",
        "lien",
        "he",
        "bo",
        "phan",
        "ho",
        "tro",
        "can",
        "cu",
        "ghi",
        "nhan",
        "duoc",
        "ap",
        "dung",
        "chi",
        "tiet",
        "nhu",
        "sau",
        "ket",
        "qua",
        "tra",
        "cuu",
    }
)

RANGE_CLOCK_RE = re.compile(
    r"\b(?:tu\s+)?((?:[01]?\d|2[0-3]):[0-5]\d)\s*(?:den|toi|[-–—])\s*((?:[01]?\d|2[0-3]):[0-5]\d)\b"
)

POLARITY_OPPOSITES: dict[str, str] = {
    "OPEN": "CLOSE",
    "CLOSE": "OPEN",
    "MIN": "MAX",
    "MAX": "MIN",
    "INC": "DEC",
    "DEC": "INC",
}

POLARITY_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("OPEN", re.compile(r"\b(?:mo\s+cua|bat\s+dau(?:\s+don|\s+hoat\s+dong|\s+phuc\s+vu)?|don\s+khach|opens?|starts?)\b")),
    ("CLOSE", re.compile(r"\b(?:dong\s+cua|ket\s+thuc|ngung\s+(?:don|phuc\s+vu|hoat\s+dong)|closes?|ends?)\b")),
    ("MIN", re.compile(r"\b(?:toi\s+thieu|it\s+nhat|minimum|at\s+least)\b")),
    ("MAX", re.compile(r"\b(?:toi\s+da|nhieu\s+nhat|khong\s+(?:qua|vuot\s+qua)|maximum|at\s+most)\b")),
    ("INC", re.compile(r"\b(?:tang(?:\s+them|\s+len)?|increased)\b")),
    ("DEC", re.compile(r"\b(?:giam(?:\s+xuong|\s+bot)?|decreased)\b")),
)

HIGH_STAKES_NORMATIVE_GROUPS: tuple[tuple[re.Pattern[str], re.Pattern[str]], ...] = (
    (
        re.compile(r"\b(?:mien\s+phi|khong\s+(?:thu|mat|ton)\s+(?:phi|tien)|free\s+of\s+charge)\b"),
        re.compile(r"\b(?:mien\s+phi|khong\s+(?:thu|mat|ton)\s+(?:phi|tien)|0\s*(?:vnd|dong)|mien\s+giam|free)\b"),
    ),
    (
        re.compile(r"\b(?:khong\s+can\s+(?:dang\s+ky|xin\s+phep|dat\s+coc|phe\s+duyet)|tu\s+do\s+su\s+dung)\b"),
        re.compile(r"\b(?:khong\s+can\s+(?:dang\s+ky|xin\s+phep|dat\s+coc|phe\s+duyet)|mien\s+(?:dang\s+ky|dat\s+coc)|tu\s+do)\b"),
    ),
    (
        re.compile(r"\b(?:cat\s+(?:dien|nuoc)|tich\s+thu|truc\s+xuat)\b"),
        re.compile(r"\b(?:cat\s+(?:dien|nuoc)|ngung\s+cung\s+cap|tich\s+thu|truc\s+xuat)\b"),
    ),
)

SYSTEM_CONVERSATIONAL_PREFIX_RE = re.compile(
    r"^(?:xin\s+chao|rat\s+vui\s+duoc|chua\s+co\s+(?:dieu\s+khoan|du\s+lieu)|"
    r"vui\s+long\s+xac\s+nhan|ban\s+co\s+the\s+(?:mo|bam|lien\s+he)|"
    r"greenassistant\s+chi\s+tra\s+cuu|tai\s+lieu\s+nguon\s+hoac\s+pham\s+vi)"
)


def _extract_value_polarities(text: str) -> dict[str, set[str]]:
    folded = fold(CITATION_TAG_RE.sub(" ", text or ""))
    bindings: dict[str, set[str]] = {}
    for m_range in RANGE_CLOCK_RE.finditer(folded):
        ctx_start = max(0, m_range.start() - 45)
        prefix = folded[ctx_start : m_range.start()]
        if re.search(r"\b(?:mo\s+cua|hoat\s+dong|phuc\s+vu|khung\s+gio|open)\b", prefix) and not re.search(
            r"\b(?:dong\s+cua|tam\s+ngung|nghi)\b", prefix
        ):
            t1 = _normalize_num(m_range.group(1))
            t2 = _normalize_num(m_range.group(2))
            bindings.setdefault(t1, set()).add("OPEN")
            bindings.setdefault(t2, set()).add("CLOSE")

    clauses = re.split(r"[.!?;,\n]+|\b(?:va|nhung|con|hoac|trong\s+khi|and|but|while)\b", folded)
    for clause in clauses:
        clean_c = clause.strip()
        if not clean_c:
            continue
        if RANGE_CLOCK_RE.search(clean_c):
            continue
        for num_match in NUMBER_FACT_RE.finditer(clean_c):
            val = _normalize_num(num_match.group(0))
            win_start = max(0, num_match.start() - 48)
            win_end = min(len(clean_c), num_match.end() + 18)
            local_seg = clean_c[win_start:win_end]
            for tag, pat in POLARITY_PATTERNS:
                if pat.search(local_seg):
                    bindings.setdefault(val, set()).add(tag)
    return bindings


def verify_citations_and_claims(
    reply_text: str,
    *,
    citations: list[Any],
    facts: list[str],
    declared_citation_numbers: list[int] | None = None,
) -> CitationVerificationReport:
    inline_indices = [int(m) for m in CITATION_TAG_RE.findall(reply_text or "")]
    all_indices = list(dict.fromkeys([*(declared_citation_numbers or []), *inline_indices]))
    max_idx = len(citations)
    valid_indices = [idx for idx in all_indices if 1 <= idx <= max_idx]
    invalid_indices = [idx for idx in all_indices if idx < 1 or idx > max_idx]

    source_segments: list[str] = list(facts)
    allowed_numbers: set[str] = set()
    for fact in facts:
        allowed_numbers.update(extract_normalized_numbers(fact))
    for cite in citations:
        title = getattr(cite, "title", None) or (cite.get("title") if isinstance(cite, dict) else "") or ""
        sec = getattr(cite, "section", None) or (cite.get("section") if isinstance(cite, dict) else "") or ""
        exc = getattr(cite, "excerpt", None) or (cite.get("excerpt") if isinstance(cite, dict) else "") or ""
        p_txt = getattr(cite, "parent_excerpt", None) or (cite.get("parent_excerpt") if isinstance(cite, dict) else "") or ""
        combined_cite = f"{title} {sec} {exc} {p_txt}"
        source_segments.append(combined_cite)
        allowed_numbers.update(extract_normalized_numbers(combined_cite))

    for num_tok in list(allowed_numbers):
        if re.fullmatch(r"0\d+", num_tok):
            allowed_numbers.add(str(int(num_tok)))

    reply_numbers = extract_normalized_numbers(reply_text)
    unsupported = sorted(reply_numbers - allowed_numbers)

    if invalid_indices:
        total_refs = max(len(all_indices), 1)
        acc_bps = int(round(10000 * len(valid_indices) / total_refs))
        return CitationVerificationReport(
            verified=False,
            citation_accuracy_bps=acc_bps,
            valid_citation_indices=valid_indices,
            invalid_citation_indices=invalid_indices,
            unsupported_numbers=unsupported,
            reason="OUT_OF_RANGE_CITATION",
        )
    if unsupported:
        total_nums = max(len(reply_numbers), 1)
        acc_bps = int(round(10000 * max(total_nums - len(unsupported), 0) / total_nums))
        return CitationVerificationReport(
            verified=False,
            citation_accuracy_bps=acc_bps,
            valid_citation_indices=valid_indices,
            invalid_citation_indices=[],
            unsupported_numbers=unsupported,
            reason="UNSUPPORTED_NUMERIC_CLAIM",
        )

    full_source_text = "\n".join(s for s in source_segments if s)
    if full_source_text.strip() and (reply_text or "").strip():
        source_polarities = _extract_value_polarities(full_source_text)
        reply_polarities = _extract_value_polarities(reply_text)
        for val, rep_tags in reply_polarities.items():
            src_tags = source_polarities.get(val)
            if not src_tags:
                continue
            for r_tag in rep_tags:
                opp = POLARITY_OPPOSITES.get(r_tag)
                if opp and opp in src_tags and r_tag not in src_tags:
                    return CitationVerificationReport(
                        verified=False,
                        citation_accuracy_bps=0,
                        valid_citation_indices=valid_indices,
                        invalid_citation_indices=[],
                        unsupported_numbers=[val],
                        reason="CONTRADICTORY_VALUE_BINDING",
                    )

        folded_reply = fold(CITATION_TAG_RE.sub(" ", reply_text))
        folded_source = fold(full_source_text)
        for reply_marker_re, source_marker_re in HIGH_STAKES_NORMATIVE_GROUPS:
            if reply_marker_re.search(folded_reply) and not source_marker_re.search(folded_source):
                return CitationVerificationReport(
                    verified=False,
                    citation_accuracy_bps=0,
                    valid_citation_indices=valid_indices,
                    invalid_citation_indices=[],
                    unsupported_numbers=[],
                    reason="UNGROUNDED_POLICY_CLAIM",
                )

        has_non_latin = bool(re.search(r"[\u0400-\u04ff\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7af]", reply_text))
        is_vi_reply = not has_non_latin and (
            _has_vietnamese_diacritics(reply_text)
            or len(set(folded_reply.split()) & STOP_TERMS) >= 2
        )
        if is_vi_reply:
            source_vocab = set(terms_in(folded_source)) | set(re.findall(r"[a-z0-9]+", folded_source))
            clean_reply_body = CITATION_TAG_RE.sub(" ", reply_text)
            sentences = [s.strip() for s in re.split(r"(?<=[.!?\n])\s+", clean_reply_body) if s.strip()]
            for sent in sentences:
                if sent.endswith("?"):
                    continue
                f_sent = fold(sent).lstrip("•-*0123456789. )")
                if SYSTEM_CONVERSATIONAL_PREFIX_RE.search(f_sent):
                    continue
                content_toks = [
                    tok
                    for tok in terms_in(f_sent)
                    if tok not in STOP_TERMS and tok not in REPLY_FRAMING_TERMS and len(tok) >= 2
                ]
                if len(content_toks) >= 4:
                    supported = sum(1 for tok in content_toks if tok in source_vocab)
                    if (supported / len(content_toks)) < 0.45:
                        return CitationVerificationReport(
                            verified=False,
                            citation_accuracy_bps=int(round(10000 * supported / len(content_toks))),
                            valid_citation_indices=valid_indices,
                            invalid_citation_indices=[],
                            unsupported_numbers=[],
                            reason="UNGROUNDED_SEMANTIC_CLAIM",
                        )

    return CitationVerificationReport(
        verified=True,
        citation_accuracy_bps=10000,
        valid_citation_indices=valid_indices,
        invalid_citation_indices=[],
        unsupported_numbers=[],
        reason="VERIFIED",
    )
