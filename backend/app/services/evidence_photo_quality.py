"""Local image checks that leave acceptance to the reviewer."""

from hashlib import sha256
from io import BytesIO
from pathlib import Path
from typing import Literal
from uuid import UUID

from PIL import Image, ImageChops, ImageFilter, ImageOps, ImageStat
from pydantic import BaseModel
from sqlalchemy import tuple_

from app.core.policy import scope_not_found
from app.models.platform import Attachment
from app.services.private_storage import private_storage_target
from app.services.r2 import MAX_EVIDENCE_BYTES
from app.services.request_triage_vision import IMAGE_FORMATS, MAX_IMAGE_PIXELS, ImageSource


PhotoIssue = Literal["UNREADABLE", "TOO_DARK", "LOW_DETAIL", "EXACT_DUPLICATE", "POSSIBLE_DUPLICATE"]
NEAR_DUPLICATE_LOOKBACK = 6


class PhotoAssessment(BaseModel):
    issues: list[PhotoIssue]
    compared_photo_id: UUID | None = None


def evidence_photo_snapshot(session, query, attachment_id: UUID):
    """Load the selected photo and bounded, earlier candidates from one parent."""
    attachment = session.scalar(query.where(Attachment.id == attachment_id))
    if attachment is None:
        raise scope_not_found()
    previous = session.scalars(query.where(
        tuple_(Attachment.created_at, Attachment.id) < (attachment.created_at, attachment.id),
    ).order_by(
        (Attachment.sha256 == attachment.sha256).desc(), Attachment.created_at.desc(), Attachment.id.desc(),
    ).limit(NEAR_DUPLICATE_LOOKBACK)).all()

    def source(row):
        return ImageSource(row.id, row.version, row.storage_key, row.mime_type, row.size_bytes, row.sha256)

    return source(attachment), tuple(map(source, previous))


def can_decode_evidence_photo(data: bytes, mime_type: str) -> bool:
    try:
        with Image.open(BytesIO(data), formats=[IMAGE_FORMATS[mime_type]]) as image:
            if image.width * image.height > MAX_IMAGE_PIXELS or getattr(image, "is_animated", False):
                return False
            image.load()
    except (KeyError, OSError, RuntimeError, ValueError, SyntaxError, Image.DecompressionBombError):
        return False
    return True


def read_gray_photo(root: Path, source: ImageSource) -> Image.Image | None:
    if source.mime_type not in IMAGE_FORMATS or not 0 < source.size_bytes <= MAX_EVIDENCE_BYTES:
        return None
    try:
        target = private_storage_target(root, source.storage_key)
        with target.open("rb") as file:
            data = file.read(source.size_bytes + 1)
        if len(data) != source.size_bytes or sha256(data).hexdigest() != source.sha256:
            return None
        with Image.open(BytesIO(data), formats=[IMAGE_FORMATS[source.mime_type]]) as image:
            if image.width * image.height > MAX_IMAGE_PIXELS or getattr(image, "is_animated", False):
                return None
            # JPEG can shrink during decode. PNG is still bounded by the pixel limit.
            image.draft("L", (640, 640))
            corrected = ImageOps.exif_transpose(image)
            corrected.thumbnail((400, 400))
            gray = corrected.convert("L")
            if "A" in corrected.getbands() or "transparency" in corrected.info:
                gray = Image.composite(gray, Image.new("L", gray.size, 255), corrected.convert("RGBA").getchannel("A"))
            return gray
    except (OSError, RuntimeError, ValueError, SyntaxError, Image.DecompressionBombError):
        return None


def photo_issues(gray: Image.Image) -> list[PhotoIssue]:
    issues: list[PhotoIssue] = []
    # Check the bright end of the histogram so a naturally dark background alone
    # does not flag an illuminated subject that still occupies part of the frame.
    if sum(gray.histogram()[:50]) >= gray.width * gray.height * 0.90:
        issues.append("TOO_DARK")
    if min(gray.size) < 100:
        return [*issues, "LOW_DETAIL"]
    edges = gray.filter(ImageFilter.FIND_EDGES).crop((2, 2, gray.width - 2, gray.height - 2))
    if ImageStat.Stat(edges).stddev[0] < 8:
        issues.append("LOW_DETAIL")
    return issues


def perceptual_signature(gray: Image.Image) -> tuple[Image.Image, float]:
    return gray.resize((24, 24), Image.Resampling.LANCZOS), gray.width / gray.height


def photos_look_alike(left: tuple[Image.Image, float], right: tuple[Image.Image, float]) -> bool:
    pixels, aspect = left
    candidate_pixels, candidate_aspect = right
    if max(aspect, candidate_aspect) > 1.05 * min(aspect, candidate_aspect):
        return False
    difference = ImageChops.difference(pixels, candidate_pixels)
    return ImageStat.Stat(difference).rms[0] <= 8


def assess_evidence_photo(root: Path, source: ImageSource, previous: tuple[ImageSource, ...]) -> PhotoAssessment:
    gray = read_gray_photo(root, source)
    if gray is None:
        return PhotoAssessment(issues=["UNREADABLE"])
    issues = photo_issues(gray)
    signature = None if issues else perceptual_signature(gray)
    for older in previous:
        exact = older.sha256 == source.sha256
        if not exact and signature is None:
            continue
        candidate = read_gray_photo(root, older)
        if candidate is None:
            continue
        if exact:
            return PhotoAssessment(issues=[*issues, "EXACT_DUPLICATE"], compared_photo_id=older.id)
        if signature is not None and not photo_issues(candidate) and photos_look_alike(
            signature, perceptual_signature(candidate),
        ):
            return PhotoAssessment(issues=["POSSIBLE_DUPLICATE"], compared_photo_id=older.id)
    return PhotoAssessment(issues=issues)
