from __future__ import annotations

import base64
import hashlib
from io import BytesIO
import json
from pathlib import Path
import re
from typing import Any
from uuid import UUID
import zipfile
import zlib

from openpyxl import load_workbook
from pydantic import BaseModel, ConfigDict, Field

from app.ai.agents.prompts import OCR_SYSTEM_INSTRUCTION
from app.ai.clients.llm_client import CONTACT_DETAILS, CONTACT_REDACTION, LocalAssistantError
from app.ai.ingestion.chunker import extract_doc_code, infer_department_for_guide
from app.core.exceptions import AppError
from app.services.ai_translation import mask_contacts
from app.services.r2 import ImageEvidenceError, validate_image_evidence

KNOWLEDGE_ADMIN_ROLES = ("admin", "director", "cskh", "commercial_manager", "technical_lead")
MAX_KNOWLEDGE_UPLOAD_BYTES = 10 * 1024 * 1024
VND_AMOUNT_RE = re.compile(r"\b\d{1,3}(?:\.\d{3})+\b")
CLOCK_TOKEN_RE = re.compile(r"\b(?:[01]?\d|2[0-3]):[0-5]\d\b")
PDF_STREAM_RE = re.compile(rb"stream\r?\n(.*?)\r?\nendstream", re.DOTALL)
PDF_LITERAL_STR_RE = re.compile(rb"\(([^()\\]*(?:\\.[^()\\]*)*)\)\s*(?:Tj|')")
PDF_ARRAY_STR_RE = re.compile(rb"\[(.*?)\]\s*TJ", re.DOTALL)
PDF_INNER_LIT_RE = re.compile(rb"\(([^()\\]*(?:\\.[^()\\]*)*)\)")


class OcrExtractionDraft(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str = Field(min_length=2, max_length=200)
    extracted_text: str = Field(min_length=1, max_length=40000)
    has_unreadable_parts: bool = False


def _sanitize_question(text: str) -> str:
    masked, _ = mask_contacts(text or "")
    return CONTACT_DETAILS.sub(CONTACT_REDACTION, masked).strip()


def _decode_pdf_escaped(raw: bytes) -> str:
    out = bytearray()
    i = 0
    n = len(raw)
    while i < n:
        ch = raw[i]
        if ch == 92 and i + 1 < n:
            nxt = raw[i + 1]
            if nxt in (110, 114, 116):
                out.append(10 if nxt == 110 else (13 if nxt == 114 else 9))
                i += 2
                continue
            if 48 <= nxt <= 55:
                oct_digits = bytes([nxt])
                j = i + 2
                while j < min(i + 4, n) and 48 <= raw[j] <= 55:
                    oct_digits += bytes([raw[j]])
                    j += 1
                out.append(int(oct_digits, 8) & 0xFF)
                i = j
                continue
            out.append(nxt)
            i += 2
        else:
            out.append(ch)
            i += 1
    if out.startswith(b"\xfe\xff"):
        return out[2:].decode("utf-16-be", errors="ignore")
    try:
        return out.decode("utf-8")
    except UnicodeDecodeError:
        return out.decode("latin-1", errors="ignore")


def extract_text_from_pdf_bytes(content: bytes) -> tuple[str, bool]:
    if not content.startswith(b"%PDF-") or any(
        marker in content for marker in (b"/JavaScript", b"/JS", b"/Launch", b"/EmbeddedFile", b"/OpenAction")
    ):
        raise AppError("ERR-FILE-TYPE", "Tệp PDF không hợp lệ hoặc chứa thành phần thực thi bị chặn.", 422)

    extracted_segments: list[str] = []
    for match in PDF_STREAM_RE.finditer(content):
        stream_bytes = match.group(1)
        decoded_stream = stream_bytes
        for wbits in (zlib.MAX_WBITS, -zlib.MAX_WBITS):
            try:
                decoded_stream = zlib.decompress(stream_bytes, wbits)
                break
            except zlib.error:
                continue
        if b"BT" not in decoded_stream and b"Tj" not in decoded_stream and b"TJ" not in decoded_stream:
            continue
        lines: list[str] = []
        for lit in PDF_LITERAL_STR_RE.finditer(decoded_stream):
            piece = _decode_pdf_escaped(lit.group(1)).strip()
            if piece:
                lines.append(piece)
        for arr in PDF_ARRAY_STR_RE.finditer(decoded_stream):
            joined = "".join(_decode_pdf_escaped(m.group(1)) for m in PDF_INNER_LIT_RE.finditer(arr.group(1))).strip()
            if joined:
                lines.append(joined)
        if lines:
            extracted_segments.append("\n".join(lines))

    full_text = "\n".join(seg for seg in extracted_segments if seg.strip()).strip()
    printable_chars = sum(1 for ch in full_text if ch.isalnum())
    is_scanned_pdf = printable_chars < 25
    return full_text, is_scanned_pdf


def _extract_embedded_jpeg_from_pdf(content: bytes) -> bytes | None:
    for match in PDF_STREAM_RE.finditer(content):
        stream_bytes = match.group(1).strip()
        start_idx = stream_bytes.find(b"\xff\xd8\xff")
        if start_idx == -1:
            continue
        end_idx = stream_bytes.rfind(b"\xff\xd9")
        candidate = stream_bytes[start_idx : end_idx + 2] if end_idx != -1 and end_idx > start_idx else stream_bytes[start_idx:]
        try:
            validate_image_evidence(candidate, "image/jpeg")
            return candidate
        except ImageEvidenceError:
            continue
    return None


async def _run_vision_ocr_bytes(
    *,
    clean_name: str,
    stem: str,
    image_bytes: bytes,
    actual_mime: str,
    local_vision_client: Any,
    correlation_id: str | None,
    reserve_ocr_budget_fn: Any = None,
) -> tuple[str, str, str]:
    ocr_text = ""
    ocr_title = stem[:195]
    ocr_status = "OCR_OFFLINE_MANUAL_REVIEW"
    if local_vision_client is None:
        return ocr_title, ocr_text, ocr_status
    if reserve_ocr_budget_fn is not None:
        await reserve_ocr_budget_fn()
    data_url = f"data:{actual_mime};base64,{base64.b64encode(image_bytes).decode('ascii')}"
    try:
        raw_ocr = await local_vision_client.generate_content(
            json.dumps({"filename": clean_name}, ensure_ascii=False),
            system_instruction=OCR_SYSTEM_INSTRUCTION,
            response_schema=OcrExtractionDraft.model_json_schema(),
            schema_name="knowledge_document_ocr",
            correlation_id=correlation_id,
            images=(data_url,),
        )
        draft = OcrExtractionDraft.model_validate_json(raw_ocr)
        from scripts.index_knowledge import parse_txt_guide

        parsed_ocr = parse_txt_guide(clean_name, draft.extracted_text, strip_draft_banner=True)
        ocr_text = parsed_ocr.body or draft.extracted_text
        ocr_title = (draft.title or stem)[:195]
        ocr_status = "OCR_COMPLETED_WITH_WARNINGS" if draft.has_unreadable_parts else "OCR_COMPLETED"
    except (LocalAssistantError, ValueError):
        ocr_status = "OCR_OFFLINE_MANUAL_REVIEW"
    return ocr_title, ocr_text, ocr_status


def extract_text_from_xlsx_bytes(content: bytes) -> str:
    try:
        wb = load_workbook(filename=BytesIO(content), read_only=True, data_only=True)
    except Exception:
        raise AppError("ERR-FILE-TYPE", "Tệp bảng tính Excel (.xlsx) không hợp lệ.", 422) from None

    lines: list[str] = []
    try:
        for sheet in wb.worksheets[:12]:
            sheet_rows: list[list[str]] = []
            for row in sheet.iter_rows(max_row=400, max_col=24, values_only=True):
                cells = [" ".join(str(cell).split()) if cell is not None else "" for cell in row]
                if any(cells):
                    sheet_rows.append(cells)
            if not sheet_rows:
                continue
            lines.append(f"## Mục {len(lines) + 1}. Bảng dữ liệu {sheet.title}")
            headers = sheet_rows[0] if len(sheet_rows) > 1 else []
            data_rows = sheet_rows[1:] if headers else sheet_rows
            for r_cells in data_rows:
                pairs = [
                    f"{headers[idx]}: {val}" if idx < len(headers) and headers[idx] and headers[idx] != val else val
                    for idx, val in enumerate(r_cells)
                    if val
                ]
                if pairs:
                    joined_line = " | ".join(pairs)
                    for offset in range(0, len(joined_line), 700):
                        chunk = joined_line[offset : offset + 700].strip()
                        if len(chunk) >= 3:
                            lines.append(chunk)
    finally:
        wb.close()
    return "\n".join(lines)


def extract_text_from_docx_bytes(filename: str, content: bytes) -> tuple[str, str, dict[str, Any]]:
    import tempfile
    from scripts.index_knowledge import parse_docx_guide

    if not zipfile.is_zipfile(BytesIO(content)):
        raise AppError("ERR-FILE-TYPE", "Tệp Word (.docx) không hợp lệ.", 422)
    safe_suffix = ".docx"
    with tempfile.NamedTemporaryFile(suffix=safe_suffix, delete=False) as tmp:
        tmp.write(content)
        tmp_path = Path(tmp.name)
    try:
        parsed = parse_docx_guide(tmp_path)
    except Exception:
        raise AppError("ERR-FILE-TYPE", "Không đọc được cấu trúc tệp Word (.docx).", 422) from None
    finally:
        tmp_path.unlink(missing_ok=True)

    stem_title = Path(filename).stem.replace("_", " ").strip()
    title = parsed.title if parsed.title and not parsed.title.startswith("tmp") else (stem_title or "Tài liệu tri thức")
    meta = {
        "doc_code": parsed.doc_code,
        "domain_group": parsed.domain_group,
        "doc_type": parsed.doc_type,
        "allowed_roles": list(parsed.allowed_roles),
        "section_count": parsed.section_count,
        "passage_count": parsed.passage_count,
    }
    return title[:195], parsed.body, meta


async def parse_uploaded_knowledge_file(
    *,
    filename: str,
    mime_type: str,
    content: bytes,
    local_vision_client: Any = None,
    correlation_id: str | None = None,
    reserve_ocr_budget_fn: Any = None,
) -> dict[str, Any]:
    if not content:
        raise AppError("ERR-FILE-SIZE", "Tệp tải lên đang trống.", 422)
    if len(content) > MAX_KNOWLEDGE_UPLOAD_BYTES:
        raise AppError("ERR-FILE-SIZE", "Tệp tri thức vượt giới hạn 10 MB.", 413)

    clean_name = Path(filename).name
    ext = Path(clean_name).suffix.lower()
    stem = Path(clean_name).stem.replace("_", " ").strip() or "Tài liệu tri thức"
    sha_hex = hashlib.sha256(content).hexdigest()

    if ext == ".docx" or mime_type == "application/vnd.openxmlformats-officedocument.wordprocessingml.document":
        title, body, meta = extract_text_from_docx_bytes(clean_name, content)
        dept = infer_department_for_guide(
            title=title,
            body=body,
            domain_group=meta.get("domain_group"),
            doc_code=meta.get("doc_code"),
        )
        return {
            "title": title,
            "body": body,
            "file_kind": "DOCX",
            "ocr_status": "NOT_NEEDED",
            "sha256": sha_hex,
            "department": dept,
            **meta,
        }

    if ext == ".xlsx" or mime_type == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet":
        body = extract_text_from_xlsx_bytes(content)
        doc_code = extract_doc_code(stem)
        dept = infer_department_for_guide(title=stem, body=body, doc_code=doc_code)
        return {
            "title": stem[:195],
            "body": body,
            "file_kind": "XLSX",
            "ocr_status": "NOT_NEEDED",
            "sha256": sha_hex,
            "doc_code": doc_code,
            "department": dept,
            "allowed_roles": ["admin", "director", "cskh", "accountant", "technical_lead", "commercial_manager"],
        }

    if ext in {".txt", ".md"} or mime_type.startswith("text/"):
        from scripts.index_knowledge import parse_txt_guide

        try:
            raw_txt = content.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise AppError("ERR-FILE-TYPE", "Tệp văn bản cần mã hóa UTF-8.", 422) from None
        parsed = parse_txt_guide(clean_name, raw_txt, strip_draft_banner=True)
        doc_code = extract_doc_code(parsed.title)
        dept = infer_department_for_guide(title=parsed.title, body=parsed.body, doc_code=doc_code)
        return {
            "title": parsed.title[:195],
            "body": parsed.body,
            "file_kind": "TEXT",
            "ocr_status": "NOT_NEEDED",
            "sha256": sha_hex,
            "doc_code": doc_code,
            "department": dept,
            "allowed_roles": list(parsed.allowed_roles),
        }

    if ext == ".pdf" or mime_type == "application/pdf":
        text_body, is_scanned = extract_text_from_pdf_bytes(content)
        from scripts.index_knowledge import parse_txt_guide

        ocr_status = "OCR_REQUIRED_SCANNED_PDF" if is_scanned else "TEXT_LAYER_EXTRACTED"
        final_title = stem[:195]
        final_body = text_body
        if is_scanned and local_vision_client is not None:
            embedded_jpeg = _extract_embedded_jpeg_from_pdf(content)
            if embedded_jpeg is not None:
                ocr_title, ocr_text, scanned_status = await _run_vision_ocr_bytes(
                    clean_name=clean_name,
                    stem=stem,
                    image_bytes=embedded_jpeg,
                    actual_mime="image/jpeg",
                    local_vision_client=local_vision_client,
                    correlation_id=correlation_id,
                    reserve_ocr_budget_fn=reserve_ocr_budget_fn,
                )
                if ocr_text:
                    final_title = ocr_title
                    final_body = ocr_text
                    ocr_status = scanned_status
        elif text_body:
            parsed = parse_txt_guide(clean_name, text_body, strip_draft_banner=True)
            if parsed and parsed.body:
                final_body = parsed.body
            if parsed and parsed.title:
                final_title = parsed.title[:195]
        doc_code = extract_doc_code(final_title)
        dept = infer_department_for_guide(title=final_title, body=final_body, doc_code=doc_code)
        return {
            "title": final_title,
            "body": final_body,
            "file_kind": "PDF",
            "ocr_status": ocr_status,
            "sha256": sha_hex,
            "doc_code": doc_code,
            "department": dept,
            "allowed_roles": ["resident", "admin", "director", "cskh", "accountant", "technical_lead", "technician", "security", "cleaning", "commercial_manager"],
        }

    if ext in {".png", ".jpg", ".jpeg"} or mime_type in {"image/png", "image/jpeg"}:
        actual_mime = "image/png" if (ext == ".png" or mime_type == "image/png") else "image/jpeg"
        try:
            validate_image_evidence(content, actual_mime)
        except ImageEvidenceError:
            raise AppError("ERR-FILE-TYPE", "Tệp hình ảnh tài liệu quét không hợp lệ.", 422) from None

        ocr_title, ocr_text, ocr_status = await _run_vision_ocr_bytes(
            clean_name=clean_name,
            stem=stem,
            image_bytes=content,
            actual_mime=actual_mime,
            local_vision_client=local_vision_client,
            correlation_id=correlation_id,
            reserve_ocr_budget_fn=reserve_ocr_budget_fn,
        )
        doc_code = extract_doc_code(ocr_title)
        dept = infer_department_for_guide(title=ocr_title, body=ocr_text, doc_code=doc_code)
        return {
            "title": ocr_title,
            "body": ocr_text,
            "file_kind": "IMAGE_SCAN",
            "ocr_status": ocr_status,
            "sha256": sha_hex,
            "doc_code": doc_code,
            "department": dept,
            "allowed_roles": ["admin", "director", "cskh", "technical_lead"],
        }

    raise AppError(
        "ERR-FILE-TYPE",
        "Chỉ hỗ trợ tài liệu Word (.docx), PDF (.pdf), Excel (.xlsx), ảnh quét (.png/.jpg) hoặc văn bản (.txt/.md).",
        422,
    )

