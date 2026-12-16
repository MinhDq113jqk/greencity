from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid5

from app.ai.retrieval.query_transform import HEADING, TOKEN, fold, terms_in

SENTENCE_BOUNDARY_RE = re.compile(r"(?<=[.!?;])\s+")
CLAUSE_HEADER_RE = re.compile(r"^(?:#{1,6}\s+|(?:Điều|Mục|Chương|Khoản|Phần)\s+[0-9IVX]+)", re.IGNORECASE)
DOC_CODE_EXTRACT_RE = re.compile(r"\b([A-Z]{2,5}-\d{4})\b", re.IGNORECASE)

DEPARTMENT_BY_DOMAIN_GROUP: dict[str, str] = {
    "01": "LEGAL",
    "02": "LEGAL",
    "03": "CSKH",
    "04": "COMMERCIAL",
    "05": "FINANCE",
    "06": "TECHNICAL",
    "07": "SECURITY",
    "08": "CLEANING",
    "09": "TECHNICAL",
    "10": "MANAGEMENT",
    "11": "TECHNICAL",
    "12": "MANAGEMENT",
}


@dataclass(frozen=True)
class SemanticChunkRecord:
    parent_index: int
    child_index: int
    section_heading: str | None
    parent_text: str
    child_text: str
    folded_search_text: str
    token_count: int
    vector_point_id: str


def infer_department_for_guide(
    *,
    title: str,
    body: str = "",
    domain_group: str | None = None,
    doc_code: str | None = None,
    explicit_department: str | None = None,
) -> str:
    valid = {"MANAGEMENT", "CSKH", "FINANCE", "TECHNICAL", "SECURITY", "CLEANING", "COMMERCIAL", "LEGAL"}
    if explicit_department and explicit_department.upper() in valid:
        return explicit_department.upper()
    if domain_group and domain_group in DEPARTMENT_BY_DOMAIN_GROUP:
        return DEPARTMENT_BY_DOMAIN_GROUP[domain_group]
    if doc_code and "-" in doc_code:
        digits = doc_code.split("-", 1)[1][:2]
        if digits in DEPARTMENT_BY_DOMAIN_GROUP:
            return DEPARTMENT_BY_DOMAIN_GROUP[digits]
    folded = fold(f"{title} {body[:600]}")
    if any(k in folded for k in ("hoa don", "cong no", "ke toan", "hoan tien", "thanh toan", "vietqr", "phi dich vu")):
        return "FINANCE"
    if any(k in folded for k in ("mep", "bao tri", "thang may", "may phat", "ky thuat", "cong to", "dien nuoc")):
        return "TECHNICAL"
    if any(k in folded for k in ("an ninh", "bao ve", "tuan tra", "pccc", "bai xe", "the xe", "ra vao")):
        return "SECURITY"
    if any(k in folded for k in ("ve sinh", "rac thai", "canh quan", "con trung", "cay xanh")):
        return "CLEANING"
    if any(k in folded for k in ("shophouse", "kinh doanh", "merchant", "fit out", "mat bang", "giay phep")):
        return "COMMERCIAL"
    if any(k in folded for k in ("ban quan tri", "hoi nghi nha chung cu", "phap ly", "uy quyen")):
        return "LEGAL"
    if any(k in folded for k in ("cu dan", "cskh", "buu pham", "tien ich", "ho boi", "phan anh")):
        return "CSKH"
    return "MANAGEMENT"


def extract_doc_code(title: str, policy: dict[str, Any] | None = None) -> str | None:
    if isinstance(policy, dict) and isinstance(policy.get("doc_code"), str) and policy["doc_code"].strip():
        return policy["doc_code"].strip().upper()
    match = DOC_CODE_EXTRACT_RE.search(title or "")
    return match.group(1).upper() if match else None


def _semantic_sentence_groups(lines: list[str], *, max_child_chars: int = 520, max_hard_chars: int = 740) -> list[str]:
    sentences: list[str] = []
    for raw_line in lines:
        cleaned = " ".join(raw_line.split())
        if not cleaned:
            continue
        if len(cleaned) <= max_child_chars:
            sentences.append(cleaned)
        else:
            for part in SENTENCE_BOUNDARY_RE.split(cleaned):
                piece = part.strip()
                if not piece:
                    continue
                if len(piece) <= max_hard_chars:
                    sentences.append(piece)
                else:
                    for offset in range(0, len(piece), max_child_chars):
                        seg = piece[offset : offset + max_child_chars].strip()
                        if len(seg) >= 3:
                            sentences.append(seg)

    if not sentences:
        return []

    chunks: list[str] = []
    current = sentences[0]
    continuation_prefixes = (
        "trừ trường hợp",
        "ngoại trừ",
        "lưu ý",
        "điều kiện",
        "trong trường hợp",
        "nếu ",
        "tuy nhiên",
        "đồng thời",
    )
    for next_sent in sentences[1:]:
        cur_terms = set(terms_in(fold(current)))
        nxt_terms = set(terms_in(fold(next_sent)))
        shared_ratio = len(cur_terms & nxt_terms) / max(min(len(cur_terms), len(nxt_terms)), 1)
        is_continuation = next_sent.lower().startswith(continuation_prefixes) or current.rstrip().endswith(":")
        limit = max_hard_chars if is_continuation else max_child_chars
        if len(current) + 1 + len(next_sent) <= limit and (is_continuation or shared_ratio >= 0.15 or len(current) < 220):
            current = f"{current} {next_sent}"
        else:
            if len(current) >= 3:
                chunks.append(current)
            current = next_sent
    if len(current) >= 3:
        chunks.append(current)
    return chunks


def build_semantic_parent_child_chunks(
    *,
    content_id: UUID | str,
    content_version: int,
    title: str,
    body: str,
    max_parent_chars: int = 2200,
) -> list[SemanticChunkRecord]:
    if not body or not body.strip():
        return []
    raw_lines = [line.strip() for line in body.splitlines() if line.strip()]
    sections: list[tuple[str | None, list[str]]] = []
    current_heading: str | None = None
    article_prefix: str | None = None
    current_lines: list[str] = []

    for line in raw_lines:
        folded_line = fold(line)
        is_heading = bool(
            CLAUSE_HEADER_RE.match(line)
            or (folded_line.startswith(("#", "dieu ", "muc ", "chuong ", "khoan ", "phan ")) and HEADING.match(line))
        )
        if is_heading:
            if current_lines:
                sections.append((current_heading, current_lines))
                current_lines = []
            clean_heading = re.sub(r"^#{1,6}\s+", "", line).strip()
            if re.match(r"^Điều\s+\d+\b", clean_heading, re.IGNORECASE):
                article_prefix = clean_heading
                current_heading = clean_heading
            elif article_prefix and re.match(r"^Khoản\s+\d+\b", clean_heading, re.IGNORECASE):
                current_heading = f"{article_prefix} · {clean_heading}"
            else:
                if not re.match(r"^Khoản\s+\d+\b", clean_heading, re.IGNORECASE):
                    article_prefix = None
                current_heading = clean_heading
        else:
            current_lines.append(line)

    if current_lines:
        sections.append((current_heading, current_lines))

    records: list[SemanticChunkRecord] = []
    for parent_idx, (sec_heading, sec_lines) in enumerate(sections):
        full_sec_text = "\n".join(sec_lines)
        if sec_heading:
            parent_text = f"{sec_heading}\n{full_sec_text}"[:max_parent_chars]
        else:
            parent_text = full_sec_text[:max_parent_chars]
        child_texts = _semantic_sentence_groups(sec_lines)
        for child_idx, child_text in enumerate(child_texts):
            combined_for_search = fold(f"{title} {sec_heading or ''} {child_text}")
            toks = TOKEN.findall(combined_for_search)
            point_uuid = uuid5(
                NAMESPACE_URL,
                f"greencity:{content_id}:v{content_version}:p{parent_idx}:c{child_idx}",
            )
            records.append(
                SemanticChunkRecord(
                    parent_index=parent_idx,
                    child_index=child_idx,
                    section_heading=sec_heading[:240] if sec_heading else None,
                    parent_text=parent_text,
                    child_text=child_text,
                    folded_search_text=" ".join(toks) if toks else combined_for_search,
                    token_count=max(len(toks), 1),
                    vector_point_id=str(point_uuid),
                )
            )
    return records
