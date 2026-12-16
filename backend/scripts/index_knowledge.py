"""Validate, structure-chunk, and publish GreenAssistant guides (.docx / .txt / .md / .zip).

Defaults to the canonical `MASTER_DOCUMENT_REPOSITORY_KHU_DO_THI` (367 ISO-41001 `.docx` files),
preserving interleaved paragraph/table order, deduplicating merged Word cells, extracting document
codes & metadata headers, and deriving role-based access (`allowed_roles`) per document.

Usage examples (from `project/backend`):
  python -m scripts.index_knowledge --dry-run
  python -m scripts.index_knowledge --site-code GC-WEST --maker-username cskh_west --approver-username director_west --confirm-approved --replace-unlisted
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, date, datetime
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
import unicodedata
import zipfile

MAX_PASSAGE_LEN = 750
MAX_GUIDE_BODY_LEN = 180_000
_MASTER_REPO_CANDIDATES = (
    Path(__file__).resolve().parents[2] / "documents" / "MASTER_DOCUMENT_REPOSITORY_KHU_DO_THI",
    Path(__file__).resolve().parents[3] / "MASTER_DOCUMENT_REPOSITORY_KHU_DO_THI",
)
DEFAULT_MASTER_REPO = next((p for p in _MASTER_REPO_CANDIDATES if p.exists()), _MASTER_REPO_CANDIDATES[0])

HEADING_RE = re.compile(r"^(?:#{1,6}\s+|(?:Điều|Mục|Chương|Khoản)\s+\d+\b)", re.IGNORECASE)
DOC_CODE_RE = re.compile(r"\[([A-Z]+-\d{4})\]")
ISO_BANNER_TITLE_RE = re.compile(
    r"ISO\s*41001\)\s*(.+?)\s*(?:Mã\s*hiệu\s*:|$)",
    re.IGNORECASE,
)
UPPER_NUMBERED_HEADING_RE = re.compile(r"^(\d+)\.\s+([A-ZÀ-ỸĐ0-9][A-ZÀ-ỸĐ0-9\s,&/()—–:-]{4,})$")
SUB_NUMBERED_HEADING_RE = re.compile(r"^(\d+\.\d+(?:\.\d+)?)\.?\s+(.+)$")
PART_HEADING_RE = re.compile(r"^(PHẦN\s+[IVX0-9]+(?:\s*[—–:-]\s*.+)?)$", re.IGNORECASE)
INLINE_ARTICLE_RE = re.compile(r"^((?:Điều|Mục|Khoản)\s+\d+[a-z]?)\.?\s+([^:]{3,110}):\s+(.+)$", re.IGNORECASE)
FOOTER_DATE_RE = re.compile(r"^Ngày\s+\.{2,}\s+tháng\s+\.{2,}", re.IGNORECASE)
SIGNATURE_TABLE_RE = re.compile(r"Ký,\s*ghi\s*rõ\s*họ\s*tên", re.IGNORECASE)
BIBLIOGRAPHY_HEADING_RE = re.compile(r"^TÀI\s+LIỆU\s+VIỆN\s+DẪN\b", re.IGNORECASE)
DRAFT_BANNER_RE = re.compile(r"^#\s*dự\s*thảo\s*chờ\s*phê\s*duyệt\b", re.IGNORECASE)
SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?;])\s+")

ALL_STAFF_ROLES: tuple[str, ...] = (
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
ACRONYMS = frozenset({
    "PCCC", "CNCH", "MEP", "SOP", "SLA", "KPI", "BSC", "QA/QC", "QA", "QC",
    "CSKH", "EV", "BBQ", "SHCD", "BQT", "BQL", "CĐT", "QLVH", "GTGT", "VAT",
    "BMS", "IOC", "SOC", "PMS", "ERP", "LPR", "ETC", "QR", "APP", "ISO",
    "P1", "P2", "P3", "P4", "5S", "3D", "24/7", "WWTP", "F&B", "FNB", "VIP",
    "PDF", "XML", "CCCD", "CMND", "API", "RBAC", "VNĐ", "VND", "KWH", "M2", "M3",
    "ATTP", "GPP", "KBCB", "SOD", "OCR",
})
INTERNAL_ONLY_CODES = frozenset({
    "QD-0302", "SOP-0305", "TB-0303", "WI-0301", "BC-0302",
    "SOP-1008", "SOP-0412", "BC-0401", "CL-0403", "BC-0402",
})
ALWAYS_RESIDENT_CODES = frozenset({
    "QD-0101", "QD-0102", "QD-0103", "QD-0104", "QD-0105", "QD-0106",
    "PL-0301", "TB-0301", "QD-0301", "QD-0303", "QD-0304", "QD-0305", "QD-0306",
    "SOP-0306", "SOP-0307", "SOP-0308", "SOP-0309", "SOP-0310", "SOP-0312", "SOP-0314", "SOP-0317",
    "QD-0402", "SOP-0402", "SOP-0403", "PL-0403", "QD-0409", "QD-0410", "QD-0411", "SOP-0409", "SOP-0411",
    "QD-0412", "PL-0404", "QD-0413", "SOP-0416",
    "PL-0502",
})
MERCHANT_STAFF_ONLY_CODES = frozenset({
    "SOP-0413", "SOP-0414", "FM-0404", "SOP-0415",
})
MERCHANT_ALLOWED_CODES = frozenset({
    "QD-0104", "QD-0305", "QD-0403", "QD-0404", "QD-0405", "QD-0406",
    "QD-0407", "QD-0408", "QD-0412", "QD-0413",
    "PL-0401", "PL-0402", "PL-0404",
    "SOP-0404", "SOP-0405", "SOP-0406", "SOP-0407",
    "SOP-0413", "SOP-0414", "SOP-0415",
    "FM-0404", "HD-0401", "HD-0402", "HD-0403",
})


@dataclass(frozen=True)
class PreparedGuide:
    source_name: str
    title: str
    body: str
    section_count: int
    passage_count: int
    had_draft_banner: bool
    doc_code: str | None = None
    domain_group: str | None = None
    doc_type: str | None = None
    audience: str | None = None
    allowed_roles: tuple[str, ...] = field(default_factory=lambda: ("resident", *ALL_STAFF_ROLES))
    building_scope: str | None = None
    effective_from: str | None = None
    pack_id: str | None = None
    pack_version: str | None = None
    from_canonical_repository: bool = False


def _fold_ascii(text: str) -> str:
    lowered = text.lower().replace("đ", "d")
    return "".join(
        c for c in unicodedata.normalize("NFD", lowered) if unicodedata.category(c) != "Mn"
    )


def _format_banner_title(raw_title: str) -> str:
    words = raw_title.strip().split()
    if not words:
        return raw_title.strip()
    alpha_chars = [c for c in raw_title if c.isalpha()]
    if alpha_chars and sum(1 for c in alpha_chars if c.isupper()) / len(alpha_chars) >= 0.75:
        lowered = raw_title.lower()
        out_words: list[str] = []
        for idx, tok in enumerate(lowered.split()):
            clean_up = tok.strip("(),.:;—–-").upper()
            if clean_up in ACRONYMS:
                out_words.append(tok.upper())
            elif idx == 0:
                out_words.append(tok[:1].upper() + tok[1:])
            else:
                out_words.append(tok)
        return " ".join(out_words)
    return " ".join(words)


def infer_allowed_roles(
    *,
    doc_code: str | None,
    domain_group: str | None,
    doc_type: str | None,
    audience: str,
) -> tuple[str, ...]:
    """Derive deterministic RBAC role list from ISO-41001 document metadata & domain group."""
    roles: set[str] = {"admin", "director"}
    aud = _fold_ascii(audience or "")
    code = (doc_code or "").upper()
    dtype = (doc_type or "").upper()
    grp = domain_group or ""

    resident_cues = (
        "cu dan",
        "chu so huu",
        "chu ho",
        "khach thue",
        "nguoi su dung can ho",
        "chu shophouse",
        "khach tham",
        "cong dong cu dan",
        "khach luu tru",
        "ho gia dinh",
        "resident",
        "foreign",
        "expat",
        "tenant",
        "owner",
        "household",
    )
    is_internal_artifact = dtype in {"BC", "CL", "WI"} or code in INTERNAL_ONLY_CODES
    if code in {"CL-0403", "BC-0402"}:
        roles.update(ALL_STAFF_ROLES)
        return tuple(sorted(roles))

    if code in MERCHANT_STAFF_ONLY_CODES:
        roles.add("merchant")
        roles.update(ALL_STAFF_ROLES)
        return tuple(sorted(roles))

    merchant_cues = ("merchant", "don vi kinh doanh", "ho kinh doanh", "ben thue mat bang")
    if (
        not is_internal_artifact
        and code not in {"INDEX-0000", "SOP-0416"}
        and (code in MERCHANT_ALLOWED_CODES or any(cue in aud for cue in merchant_cues))
    ):
        roles.add("merchant")

    if code in ALWAYS_RESIDENT_CODES or (
        not is_internal_artifact and any(cue in aud for cue in resident_cues)
    ):
        roles.add("resident")
        roles.update(ALL_STAFF_ROLES)
        return tuple(sorted(roles))

    if code == "INDEX-0000" or any(
        cue in aud for cue in ("toan the nhan su", "tat ca bo phan", "cac truong bo phan", "truong 07 khoi")
    ):
        roles.update(ALL_STAFF_ROLES)
        return tuple(sorted(roles))

    if grp in {"01", "02", "03", "04", "05", "10"} or any(
        k in aud for k in ("kinh doanh", "thuong mai", "shophouse", "mat bang", "ban hang", "khai thac")
    ):
        roles.add("commercial_manager")
    if grp in {"01", "02", "03", "04", "10", "11"} or any(
        k in aud for k in ("cskh", "le tan", "tong dai", "cham soc khach hang", "hanh chinh")
    ):
        roles.add("cskh")
    if grp in {"01", "02", "04", "05", "09", "10"} or any(
        k in aud for k in ("ke toan", "tai chinh", "thu ngan", "kiem toan", "mua sam", "cfo")
    ):
        roles.add("accountant")
    if grp in {"01", "06", "07", "09", "10", "11", "12"} or any(
        k in aud for k in ("ky thuat", "mep", "bao tri", "bms", "van hanh", "nha thau")
    ):
        roles.add("technical_lead")
    if grp in {"06", "07", "11"} or any(
        k in aud for k in ("ky thuat", "mep", "bao tri", "sua chua", "dien", "nuoc", "thang may")
    ):
        roles.add("technician")
    if grp in {"01", "07"} or any(
        k in aud for k in ("an ninh", "bao ve", "pccc", "soc", "tuan tra", "bai xe", "kiem soat")
    ):
        roles.add("security")
    if grp in {"01", "08"} or any(
        k in aud for k in ("ve sinh", "canh quan", "moi truong", "cay xanh", "rac", "con trung")
    ):
        roles.add("cleaning")

    return tuple(sorted(roles))


def _split_long_paragraph(text: str, limit: int = MAX_PASSAGE_LEN) -> list[str]:
    cleaned = " ".join(text.split())
    if len(cleaned) <= limit:
        return [cleaned] if len(cleaned) >= 3 else []
    parts: list[str] = []
    current = ""
    for sentence in SENTENCE_SPLIT_RE.split(cleaned):
        sentence = sentence.strip()
        if not sentence:
            continue
        if len(sentence) > limit:
            if current:
                parts.append(current)
                current = ""
            for offset in range(0, len(sentence), limit):
                chunk = sentence[offset : offset + limit].strip()
                if len(chunk) >= 3:
                    parts.append(chunk)
        elif not current:
            current = sentence
        elif len(current) + 1 + len(sentence) <= limit:
            current = f"{current} {sentence}"
        else:
            parts.append(current)
            current = sentence
    if current and len(current) >= 3:
        parts.append(current)
    return parts


def _cap_guide_lines(lines: list[str], limit: int = MAX_GUIDE_BODY_LEN) -> list[str]:
    kept: list[str] = []
    total = 0
    for item in lines:
        addition = len(item) if not kept else len(item) + 1
        if total + addition > limit:
            break
        kept.append(item)
        total += addition
    return kept


def parse_txt_guide(source_name: str, raw_text: str, *, strip_draft_banner: bool) -> PreparedGuide:
    cleaned_raw = raw_text.lstrip("\ufeff")
    lines = [line.strip() for line in cleaned_raw.splitlines() if line.strip()]
    had_draft = False
    filtered: list[str] = []
    title = Path(source_name).stem
    title_taken = False

    for line in lines:
        if DRAFT_BANNER_RE.match(line):
            had_draft = True
            if strip_draft_banner:
                continue
        if line.startswith("#") and not title_taken and not DRAFT_BANNER_RE.match(line):
            title = line.lstrip("#").strip()[:200]
            title_taken = True
            continue
        if HEADING_RE.match(line):
            filtered.append(line)
        else:
            filtered.extend(_split_long_paragraph(line))

    retained = _cap_guide_lines(filtered)
    body = "\n".join(retained)
    sections = sum(1 for item in retained if HEADING_RE.match(item))
    passages = sum(1 for item in retained if not HEADING_RE.match(item))
    return PreparedGuide(
        source_name=source_name,
        title=title,
        body=body,
        section_count=sections,
        passage_count=passages,
        had_draft_banner=had_draft,
    )


def _dedup_row_cells(row) -> list[str]:
    seen_tc: set[int] = set()
    values: list[str] = []
    for cell in row.cells:
        tc_id = id(cell._tc)
        if tc_id not in seen_tc:
            seen_tc.add(tc_id)
            values.append(" ".join(cell.text.split()))
    return values


def parse_docx_guide(path: Path, *, root_dir: Path | None = None) -> PreparedGuide:
    import docx
    from docx.oxml.table import CT_Tbl
    from docx.oxml.text.paragraph import CT_P
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    document = docx.Document(str(path))
    rel_name = path.relative_to(root_dir).as_posix() if root_dir and path.is_relative_to(root_dir) else path.name

    code_match = DOC_CODE_RE.search(path.name)
    doc_code = code_match.group(1) if code_match else None
    domain_group = None
    if root_dir and path.is_relative_to(root_dir):
        top_part = path.relative_to(root_dir).parts[0]
        grp_m = re.match(r"^(\d{2})_", top_part)
        if grp_m:
            domain_group = grp_m.group(1)
    if domain_group is None and doc_code and "-" in doc_code:
        digits = doc_code.split("-", 1)[1][:2]
        if digits.isdigit():
            domain_group = digits
    doc_type = doc_code.split("-", 1)[0] if doc_code and "-" in doc_code else None

    blocks: list[Paragraph | Table] = []
    for child in document.element.body.iterchildren():
        if isinstance(child, CT_P):
            blocks.append(Paragraph(child, document))
        elif isinstance(child, CT_Tbl):
            blocks.append(Table(child, document))

    is_iso_master = False
    banner_title = ""
    meta_pairs: dict[str, str] = {}
    skip_table_indices: set[int] = set()

    table_indices = [idx for idx, b in enumerate(blocks) if isinstance(b, Table)]
    if table_indices:
        t0 = blocks[table_indices[0]]
        t0_text = " ".join(c for r in t0.rows for c in _dedup_row_cells(r) if c)
        if "ISO 41001" in t0_text or "HỆ THỐNG TÀI LIỆU VẬN HÀNH CHUẨN" in t0_text.upper():
            is_iso_master = True
            skip_table_indices.add(table_indices[0])
            m_title = ISO_BANNER_TITLE_RE.search(t0_text)
            if m_title:
                banner_title = _format_banner_title(m_title.group(1))
            if not doc_code:
                cm = DOC_CODE_RE.search(t0_text)
                if cm:
                    doc_code = cm.group(1)
                    doc_type = doc_code.split("-", 1)[0]

        if is_iso_master and len(table_indices) >= 2:
            t1 = blocks[table_indices[1]]
            t1_first = " ".join(_dedup_row_cells(t1.rows[0])) if t1.rows else ""
            if "Mã hiệu tài liệu" in t1_first or "Nhóm nghiệp vụ" in t1_first:
                skip_table_indices.add(table_indices[1])
                for row in t1.rows:
                    cells = [c for c in _dedup_row_cells(row) if c]
                    if len(cells) >= 4:
                        meta_pairs[cells[0]] = cells[1]
                        meta_pairs[cells[2]] = cells[3]
                    elif len(cells) >= 2:
                        meta_pairs[cells[0]] = " — ".join(cells[1:])

    stem_clean = DOC_CODE_RE.sub("", path.stem).strip(" _-")
    title_core = banner_title or stem_clean.replace("_", " ")
    title = f"[{doc_code}] {title_core}" if doc_code else title_core
    title = " ".join(title.split())[:195]

    audience = meta_pairs.get("Đối tượng áp dụng", "")
    legal_basis = meta_pairs.get("Căn cứ pháp lý & Tiêu chuẩn", "")
    purpose = meta_pairs.get("Mục đích sử dụng", "")
    approver_role = meta_pairs.get("Cấp phê duyệt ban hành", "")

    raw_lines: list[str] = []
    if is_iso_master and (audience or purpose or legal_basis):
        raw_lines.append("## Mục 0. Thông tin kiểm soát & Phạm vi áp dụng")
        summary_bits = [f"Tài liệu {title}."]
        if purpose:
            summary_bits.append(f"Mục đích: {purpose}.")
        if audience:
            summary_bits.append(f"Đối tượng áp dụng: {audience}.")
        if approver_role:
            summary_bits.append(f"Cấp phê duyệt: {approver_role}.")
        if legal_basis:
            summary_bits.append(f"Căn cứ pháp lý: {legal_basis}.")
        raw_lines.extend(_split_long_paragraph(" ".join(summary_bits)))

    title_set = bool(is_iso_master)
    para_seen = 0
    in_bibliography = False
    for b_idx, blk in enumerate(blocks):
        if isinstance(blk, Paragraph):
            text = " ".join(blk.text.split()).lstrip("▪•● ").strip()
            if not text or FOOTER_DATE_RE.match(text):
                continue
            if BIBLIOGRAPHY_HEADING_RE.match(text):
                in_bibliography = True
                continue
            style_name = (blk.style.name if blk.style else "").lower()
            if not is_iso_master and para_seen == 0 and not HEADING_RE.match(text):
                title = text[:195]
                title_set = True
                para_seen += 1
                continue
            para_seen += 1
            if not is_iso_master and para_seen == 2 and "bản dự thảo" in text.lower():
                continue

            m_inline_art = INLINE_ARTICLE_RE.match(text)
            m_upper = UPPER_NUMBERED_HEADING_RE.match(text)
            m_sub = SUB_NUMBERED_HEADING_RE.match(text)
            m_part = PART_HEADING_RE.match(text)
            is_new_heading = bool(
                m_inline_art
                or "heading" in style_name
                or HEADING_RE.match(text)
                or m_part
                or (m_upper and len(text) <= 160)
                or (m_sub and len(text) <= 180)
            )
            if in_bibliography:
                if not is_new_heading:
                    continue
                in_bibliography = False

            if m_inline_art:
                art_num, art_head, art_body = m_inline_art.groups()
                raw_lines.append(f"## {art_num} {art_head.strip()}")
                raw_lines.extend(_split_long_paragraph(f"{art_num}. {art_head.strip()}: {art_body.strip()}"))
            elif "heading" in style_name or HEADING_RE.match(text):
                heading_line = text if HEADING_RE.match(text) else f"## {text}"
                if not title_set:
                    title = text.lstrip("#").strip()[:195]
                    title_set = True
                raw_lines.append(heading_line)
            elif m_part:
                raw_lines.append(f"## {m_part.group(1).strip()}")
            elif m_upper and len(text) <= 160:
                sec_no, sec_title = m_upper.groups()
                raw_lines.append(f"## Mục {sec_no}. {_format_banner_title(sec_title)}")
            elif m_sub and len(text) <= 180:
                sub_no, sub_rest = m_sub.groups()
                clean_head = sub_rest.split("(", 1)[0].strip(" :—–-")
                raw_lines.append(f"## Mục {sub_no} {clean_head or sub_rest[:80]}")
                if "(" in sub_rest or ":" in sub_rest:
                    raw_lines.extend(_split_long_paragraph(f"{sub_no}. {sub_rest}"))
            else:
                raw_lines.extend(_split_long_paragraph(text))

        elif isinstance(blk, Table):
            if b_idx in skip_table_indices or not blk.rows:
                continue
            first_row_cells = _dedup_row_cells(blk.rows[0])
            joined_first = " ".join(first_row_cells)
            if SIGNATURE_TABLE_RE.search(joined_first):
                continue
            headers = first_row_cells if len(blk.rows) > 1 else []
            for row in blk.rows[1:] if headers else blk.rows:
                cells = _dedup_row_cells(row)
                if SIGNATURE_TABLE_RE.search(" ".join(cells)):
                    continue
                pairs = [
                    f"{headers[i]}: {cells[i]}" if i < len(headers) and headers[i] and headers[i] != cells[i] else cells[i]
                    for i in range(len(cells))
                    if cells[i]
                ]
                if pairs:
                    row_line = " | ".join(pairs)
                    if doc_code and len(row_line) + len(doc_code) + 4 <= MAX_PASSAGE_LEN:
                        row_line = f"[{doc_code}] {row_line}"
                    raw_lines.extend(_split_long_paragraph(row_line))

    retained = _cap_guide_lines(raw_lines)
    body = "\n".join(retained)
    sections = sum(1 for item in retained if HEADING_RE.match(item))
    passages = sum(1 for item in retained if not HEADING_RE.match(item))
    allowed_roles = (
        infer_allowed_roles(
            doc_code=doc_code,
            domain_group=domain_group,
            doc_type=doc_type,
            audience=audience,
        )
        if is_iso_master
        else ("resident", *ALL_STAFF_ROLES)
    )
    return PreparedGuide(
        source_name=rel_name,
        title=title,
        body=body,
        section_count=sections,
        passage_count=passages,
        had_draft_banner="dự thảo" in "\n".join(p.text.lower() for p in document.paragraphs[:3]),
        doc_code=doc_code,
        domain_group=domain_group,
        doc_type=doc_type,
        audience=audience or None,
        allowed_roles=allowed_roles,
    )


def _parse_effective_from(value: str | None) -> datetime | None:
    if value is None:
        return None
    raw = str(value).strip()
    if not raw:
        return None
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
        d = date.fromisoformat(raw)
        return datetime(d.year, d.month, d.day, tzinfo=UTC)
    m_dmy = re.fullmatch(r"(\d{2})/(\d{2})/(\d{4})", raw)
    if m_dmy:
        return datetime(int(m_dmy.group(3)), int(m_dmy.group(2)), int(m_dmy.group(1)), tzinfo=UTC)
    dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def load_guides_from_source(source: Path, *, strip_draft_banner: bool) -> list[PreparedGuide]:
    guides: list[PreparedGuide] = []
    if source.is_file() and source.suffix.lower() == ".zip":
        zip_pack_id = f"zip:{source.resolve().name}"
        with zipfile.ZipFile(source) as archive:
            for name in sorted(archive.namelist()):
                if name.endswith(".txt") and ("Cam_nang" in name or "/" not in name):
                    raw = archive.read(name).decode("utf-8-sig")
                    guides.append(
                        replace(
                            parse_txt_guide(name, raw, strip_draft_banner=strip_draft_banner),
                            pack_id=zip_pack_id,
                        )
                    )
        return guides

    if source.is_file():
        if source.suffix.lower() == ".docx":
            return [parse_docx_guide(source)]
        return [parse_txt_guide(source.name, source.read_text(encoding="utf-8-sig"), strip_draft_banner=strip_draft_banner)]

    if source.is_dir() and (source / "manifest.json").is_file():
        manifest = json.loads((source / "manifest.json").read_text(encoding="utf-8-sig"))
        if isinstance(manifest, dict) and isinstance(manifest.get("documents"), list):
            manifest_pack_id = manifest.get("pack_id") or f"manifest:{source.resolve().name}"
            for doc_entry in manifest["documents"]:
                rel_file = str(doc_entry["file"])
                file_path = source / rel_file
                if not file_path.is_file():
                    raise FileNotFoundError(f"Manifest guide file not found: {file_path}")
                if file_path.suffix.lower() == ".docx":
                    parsed = parse_docx_guide(file_path, root_dir=source)
                else:
                    parsed = parse_txt_guide(
                        rel_file,
                        file_path.read_text(encoding="utf-8-sig"),
                        strip_draft_banner=strip_draft_banner,
                    )
                doc_code = doc_entry.get("doc_code") or parsed.doc_code
                doc_type = doc_code.split("-", 1)[0] if doc_code and "-" in doc_code else parsed.doc_type
                roles_raw = doc_entry.get("allowed_roles")
                eff_raw = doc_entry.get("effective_from") or manifest.get("effective_from")
                if eff_raw is not None:
                    _parse_effective_from(str(eff_raw))
                guides.append(
                    replace(
                        parsed,
                        title=doc_entry.get("title") or parsed.title,
                        doc_code=doc_code,
                        domain_group=doc_entry.get("domain") or parsed.domain_group,
                        doc_type=doc_type,
                        allowed_roles=tuple(roles_raw) if isinstance(roles_raw, list) and roles_raw else parsed.allowed_roles,
                        building_scope=doc_entry.get("building_scope"),
                        effective_from=eff_raw,
                        pack_id=manifest_pack_id,
                        pack_version=manifest.get("pack_version"),
                    )
                )
            return guides

    resolved_source = source.resolve()
    dir_pack_id = f"dir:{resolved_source.name}"
    from_canonical_repository = any(resolved_source == candidate.resolve() for candidate in _MASTER_REPO_CANDIDATES)
    for file_path in sorted(source.rglob("*")):
        if file_path.name.startswith("~$") or not file_path.is_file():
            continue
        if file_path.suffix.lower() == ".docx":
            guides.append(replace(
                parse_docx_guide(file_path, root_dir=source),
                pack_id=dir_pack_id,
                from_canonical_repository=from_canonical_repository,
            ))
        elif file_path.suffix.lower() in {".txt", ".md"}:
            rel = file_path.relative_to(source).as_posix()
            guides.append(
                replace(
                    parse_txt_guide(rel, file_path.read_text(encoding="utf-8-sig"), strip_draft_banner=strip_draft_banner),
                    pack_id=dir_pack_id,
                    from_canonical_repository=from_canonical_repository,
                )
            )
    return guides


def _pack_guide_key(pack_id: str, building_id, doc_code: str | None, title: str) -> tuple:
    if doc_code:
        return pack_id, building_id, "code", str(doc_code)
    return pack_id, building_id, "title", title


def publish_guides_to_db(
    guides: list[PreparedGuide],
    *,
    site_code: str,
    maker_username: str,
    approver_username: str,
    building_code: str | None = None,
    replace_unlisted: bool = False,
) -> dict[str, int]:
    from sqlalchemy import func, select

    from app.core.config import Settings
    from app.core.database import Database
    from app.models.account import Account
    from app.models.building import Building
    from app.models.resident_portal import PortalContent
    from app.models.site import Site

    database = Database(Settings())
    created = 0
    updated = 0
    retired = 0
    now = datetime.now(UTC)
    try:
        with database.get_session() as session:
            site = session.scalar(select(Site).where(Site.code == site_code))
            if site is None:
                raise RuntimeError(f"Site code '{site_code}' not found")
            maker = session.scalar(
                select(Account).where(Account.tenant_id == site.tenant_id, Account.username == maker_username)
            )
            approver = session.scalar(
                select(Account).where(Account.tenant_id == site.tenant_id, Account.username == approver_username)
            )
            if maker is None or approver is None:
                raise RuntimeError("Both maker and independent approver accounts must exist in the site's tenant")
            if maker.id == approver.id:
                raise RuntimeError("Maker and approver must be distinct accounts (maker-checker invariant)")

            site_buildings = list(session.scalars(select(Building).where(Building.site_id == site.id)).all())
            buildings_by_code = {b.code: b.id for b in site_buildings}

            def _resolve_building_id(code_value: str) -> object:
                if code_value in buildings_by_code:
                    return buildings_by_code[code_value]
                suffix_matches = [b.id for b in site_buildings if b.code.upper().endswith(f"-{code_value.upper()}")]
                if len(suffix_matches) == 1:
                    return suffix_matches[0]
                raise RuntimeError(f"Building code '{code_value}' not found in site '{site_code}'")

            explicit_building_id = _resolve_building_id(building_code) if building_code else None

            lock_material = f"assistant-knowledge:{site.id}".encode()
            lock_key = int.from_bytes(sha256(lock_material).digest()[:8], "big", signed=True)
            session.execute(select(func.pg_advisory_xact_lock(lock_key)))

            pub_stmt = select(PortalContent).where(
                PortalContent.tenant_id == site.tenant_id,
                PortalContent.site_id == site.id,
                PortalContent.unit_id.is_(None),
                PortalContent.kind == "GUIDE",
                PortalContent.status == "PUBLISHED",
            )
            if building_code:
                pub_stmt = pub_stmt.where(PortalContent.building_id.is_not_distinct_from(explicit_building_id))
            published_rows = list(session.scalars(pub_stmt.order_by(PortalContent.created_at, PortalContent.id)).all())
            by_pack_key: dict[tuple, PortalContent] = {}
            legacy_by_source: dict[tuple, list[PortalContent]] = {}
            for row in published_rows:
                pol = row.policy or {}
                if not pol.get("assistant_knowledge"):
                    continue
                if pol.get("pack_id"):
                    key = _pack_guide_key(str(pol["pack_id"]), row.building_id, pol.get("doc_code"), row.title)
                    by_pack_key.setdefault(key, row)
                elif pol.get("source_file"):
                    source_key = (row.building_id, pol["source_file"])
                    legacy_by_source.setdefault(source_key, []).append(row)

            incoming_pack_ids = {str(item.pack_id) for item in guides if item.pack_id}
            active_pack_keys: set[tuple] = set()

            for item in guides:
                if building_code:
                    target_building_id = explicit_building_id
                elif item.building_scope and item.building_scope != "SITE_WIDE":
                    target_building_id = _resolve_building_id(item.building_scope)
                else:
                    target_building_id = None

                pack_key = (
                    _pack_guide_key(str(item.pack_id), target_building_id, item.doc_code, item.title)
                    if item.pack_id else None
                )
                source_key = (target_building_id, item.source_name)
                existing = by_pack_key.get(pack_key) if pack_key is not None else None
                if existing is None and (pack_key is None or item.from_canonical_repository):
                    source_matches = legacy_by_source.get(source_key, [])
                    if len(source_matches) == 1:
                        existing = source_matches[0]
                        if pack_key is not None:
                            legacy_by_source.pop(source_key)

                effective_dt = _parse_effective_from(item.effective_from)
                target_starts_at = effective_dt if effective_dt is not None else now
                target_publish_at = target_starts_at

                new_policy = {
                    "assistant_knowledge": True,
                    "source_file": item.source_name,
                    "doc_code": item.doc_code,
                    "domain_group": item.domain_group,
                    "doc_type": item.doc_type,
                    "allowed_roles": list(item.allowed_roles),
                }
                if item.effective_from:
                    new_policy["effective_from"] = item.effective_from
                if item.pack_id:
                    new_policy["pack_id"] = item.pack_id
                if item.pack_version:
                    new_policy["pack_version"] = item.pack_version

                if existing is not None:
                    merged_policy = {**(existing.policy or {}), **new_policy}
                    starts_changed = effective_dt is not None and existing.starts_at != target_starts_at
                    publish_needs_adjust = effective_dt is not None and existing.publish_at != target_publish_at
                    if (
                        existing.title != item.title
                        or existing.body != item.body
                        or existing.building_id != target_building_id
                        or existing.policy != merged_policy
                        or starts_changed
                        or publish_needs_adjust
                    ):
                        existing.title = item.title
                        existing.body = item.body
                        existing.building_id = target_building_id
                        existing.policy = merged_policy
                        if starts_changed:
                            existing.starts_at = target_starts_at
                        if publish_needs_adjust:
                            existing.publish_at = target_publish_at
                        existing.approved_by_id = approver.id
                        existing.version += 1
                        updated += 1
                else:
                    existing = PortalContent(
                        tenant_id=site.tenant_id,
                        site_id=site.id,
                        building_id=target_building_id,
                        unit_id=None,
                        account_id=maker.id,
                        approved_by_id=approver.id,
                        kind="GUIDE",
                        title=item.title,
                        body=item.body,
                        status="PUBLISHED",
                        publish_at=target_publish_at,
                        starts_at=target_starts_at,
                        policy=new_policy,
                    )
                    session.add(existing)
                    created += 1
                    if pack_key is None:
                        legacy_by_source.setdefault(source_key, []).append(existing)

                if pack_key is not None:
                    by_pack_key[pack_key] = existing
                    active_pack_keys.add(pack_key)

            if replace_unlisted and incoming_pack_ids:
                for row in published_rows:
                    pol = row.policy or {}
                    row_pack_id = pol.get("pack_id")
                    if not row_pack_id or str(row_pack_id) not in incoming_pack_ids:
                        continue
                    key = _pack_guide_key(str(row_pack_id), row.building_id, pol.get("doc_code"), row.title)
                    if key not in active_pack_keys and pol.get("assistant_knowledge"):
                        if row.starts_at is not None and row.starts_at >= now:
                            row.status = "WITHDRAWN"
                            row.ends_at = None
                        else:
                            row.status = "CLOSED"
                            row.ends_at = now
                        row.version += 1
                        retired += 1

            try:
                from app.ai.ingestion.lifecycle import revoke_content_knowledge_index, sync_content_knowledge_index
                settings_obj = Settings()
                for synced_row in by_pack_key.values():
                    if synced_row.status == "PUBLISHED":
                        sync_content_knowledge_index(session, settings_obj, synced_row)
                    elif synced_row.status in {"WITHDRAWN", "CLOSED"}:
                        revoke_content_knowledge_index(session, settings_obj, synced_row.id, status="REVOKED")
            except Exception:
                pass
            session.commit()
            try:
                from app.ai.retrieval import hybrid_retriever as hybrid_rag
                from app.ai.retrieval import query_transform as assistant_knowledge_search

                assistant_knowledge_search._PARSED_GUIDE_BODY_CACHE.clear()
                hybrid_rag._CACHED_INDEXES.clear()
            except Exception:
                pass
    finally:
        database.close()
    return {"created": created, "updated": updated, "retired": retired}


def _export_chunks_jsonl(guides: list[PreparedGuide], out_path: Path) -> int:
    from types import SimpleNamespace
    from app.ai.retrieval.query_transform import CONCEPTS, fold, guide_passages, terms_in

    out_path.parent.mkdir(parents=True, exist_ok=True)
    meta_by_id = {f"guide_{idx:03d}": g for idx, g in enumerate(guides, 1)}
    stub_guides = [
        SimpleNamespace(id=f"guide_{idx:03d}", title=g.title, body=g.body, version=1)
        for idx, g in enumerate(guides, 1)
    ]
    rows: list[str] = []
    for chunk_idx, passage in enumerate(guide_passages(stub_guides), 1):
        g_meta = meta_by_id[passage.guide.id]
        tokens = terms_in(fold(f"{passage.guide.title} {passage.section or ''} {passage.text}"))
        concepts = sorted({t for t in tokens if t in CONCEPTS})
        payload = {
            "chunk_index": chunk_idx,
            "doc_code": g_meta.doc_code,
            "domain_group": g_meta.domain_group,
            "allowed_roles": list(g_meta.allowed_roles),
            "source_name": g_meta.source_name,
            "guide_title": passage.guide.title,
            "section": passage.section,
            "section_number": passage.section_number,
            "text": passage.text,
            "concepts": concepts,
            "bm25_tokens": sorted(set(tokens)),
        }
        rows.append(json.dumps(payload, ensure_ascii=False))
    out_path.write_text("\n".join(rows) + ("\n" if rows else ""), encoding="utf-8")
    return len(rows)


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(description="Validate and ingest GreenAssistant knowledge guides")
    parser.add_argument(
        "--source",
        type=Path,
        default=DEFAULT_MASTER_REPO,
        help="Path to directory, .docx, .txt, or .zip (defaults to MASTER_DOCUMENT_REPOSITORY_KHU_DO_THI)",
    )
    parser.add_argument("--dry-run", action="store_true", help="Parse and validate only without touching PostgreSQL")
    parser.add_argument("--export-json", type=Path, help="Optional path to write parsed guides as JSON")
    parser.add_argument(
        "--export-chunks-jsonl",
        type=Path,
        help="Optional path to write Qdrant-compatible Hybrid RAG chunks as JSONL",
    )
    parser.add_argument("--site-code", help="Target GreenCity site code when publishing to PostgreSQL")
    parser.add_argument("--building-code", help="Optional building code (omit for site-wide guide)")
    parser.add_argument("--maker-username", help="Author staff username")
    parser.add_argument("--approver-username", help="Independent approver username")
    parser.add_argument(
        "--confirm-approved",
        action="store_true",
        help="Confirm the source documents have been approved for GreenAssistant publication",
    )
    parser.add_argument(
        "--replace-unlisted",
        action="store_true",
        help="Close previously published site-wide assistant guides not present in --source",
    )
    parser.add_argument(
        "--sync-vectors",
        action="store_true",
        help="Backfill PostgreSQL chunks and Qdrant BGE-M3 vectors for all currently published guides",
    )
    args = parser.parse_args()

    if args.sync_vectors:
        from app.ai.ingestion.lifecycle import backfill_all_published_guides_index
        from app.core.config import Settings
        from app.core.database import Database

        settings = Settings()
        db = Database(settings)
        try:
            with db.get_session() as session:
                report = backfill_all_published_guides_index(session, settings)
            print(json.dumps({"mode": "sync_vectors", **report}, ensure_ascii=False, indent=2))
            return 0 if report.get("failed_qdrant_guides", 0) == 0 else 1
        finally:
            db.close()

    if not args.source.exists():
        print(f"Source not found: {args.source}", file=sys.stderr)
        return 2

    guides = load_guides_from_source(args.source, strip_draft_banner=args.confirm_approved or args.dry_run)
    if not guides:
        print("No guide documents found.", file=sys.stderr)
        return 2

    resident_visible = sum(1 for g in guides if "resident" in g.allowed_roles)
    summary = {
        "source": str(args.source),
        "guide_count": len(guides),
        "resident_visible_guides": resident_visible,
        "staff_only_guides": len(guides) - resident_visible,
        "total_sections": sum(g.section_count for g in guides),
        "total_passages": sum(g.passage_count for g in guides),
    }

    if args.export_json:
        args.export_json.parent.mkdir(parents=True, exist_ok=True)
        args.export_json.write_text(
            json.dumps([asdict(g) for g in guides], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    if args.export_chunks_jsonl:
        chunk_count = _export_chunks_jsonl(guides, args.export_chunks_jsonl)
        summary["exported_chunks"] = chunk_count

    if args.dry_run or not args.site_code:
        print(json.dumps({"mode": "dry_run", **summary}, ensure_ascii=False, indent=2))
        return 0

    if not (args.confirm_approved and args.maker_username and args.approver_username):
        print(
            "Publishing to PostgreSQL requires --site-code, --maker-username, --approver-username, and --confirm-approved.",
            file=sys.stderr,
        )
        return 2

    db_counts = publish_guides_to_db(
        guides,
        site_code=args.site_code,
        maker_username=args.maker_username,
        approver_username=args.approver_username,
        building_code=args.building_code,
        replace_unlisted=args.replace_unlisted,
    )
    print(json.dumps({"mode": "published", **db_counts, **summary}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
