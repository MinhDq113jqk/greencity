"""Scope cleaning result photos to the request and its handling round."""

from datetime import datetime

from sqlalchemy import select

from app.models.platform import Attachment
from app.services.r2 import MAX_EVIDENCE_BYTES
from app.services.request_routing import extract_routing
from app.services.request_triage_vision import IMAGE_FORMATS


def cleaning_request_round(record):
    routing = extract_routing(record)
    if (routing["routing_department"] != "CLEANING" or record.link_type == "DUPLICATE"
            or routing["routing_status"] not in {"IN_PROGRESS", "RESOLVED"}):
        return None
    started_at = routing["routing_started_at"]
    try:
        started = datetime.fromisoformat(started_at)
    except (TypeError, ValueError):
        return None
    return started if started.tzinfo is not None else None


def cleaning_request_photos(record):
    return select(Attachment).where(
        Attachment.cleaning_request_id == record.id,
        Attachment.tenant_id == record.tenant_id, Attachment.site_id == record.site_id,
        Attachment.building_id == record.building_id, Attachment.is_quarantined.is_(False),
        Attachment.mime_type.in_(tuple(IMAGE_FORMATS)), Attachment.size_bytes.between(1, MAX_EVIDENCE_BYTES),
    )


def cleaning_result_photo(session, record, attachment_id, *, current_only):
    query = cleaning_request_photos(record).where(Attachment.id == attachment_id)
    if current_only:
        current = cleaning_request_round(record)
        if current is None or record.status != "RESOLVED":
            return None
        query = query.where(Attachment.cleaning_request_started_at == current)
    return session.scalar(query)
