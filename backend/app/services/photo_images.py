"""Common image formats and normalization for local photo analysis."""

from base64 import b64encode
from collections.abc import Callable
from dataclasses import dataclass
from io import BytesIO
from uuid import UUID

from PIL import Image, ImageOps

IMAGE_FORMATS = {"image/jpeg": "JPEG", "image/png": "PNG"}
MAX_IMAGE_PIXELS = 24_000_000
MAX_IMAGE_EDGE = 1024


@dataclass(frozen=True)
class ImageSource:
    id: UUID
    version: int
    storage_key: str
    mime_type: str
    size_bytes: int
    sha256: str


def prepare_image_for_local_model(data: bytes, mime_type: str, *, max_edge: int = MAX_IMAGE_EDGE,
                                  accept: Callable[[Image.Image], bool] | None = None) -> str | None:
    if mime_type not in IMAGE_FORMATS:
        return None
    try:
        with Image.open(BytesIO(data), formats=[IMAGE_FORMATS[mime_type]]) as image:
            if image.width * image.height > MAX_IMAGE_PIXELS or getattr(image, "is_animated", False):
                return None
            resized = ImageOps.exif_transpose(image).convert("RGB")
            resized.thumbnail((max_edge, max_edge))
            if accept is not None and not accept(resized):
                return None
            output = BytesIO()
            resized.save(output, format="JPEG", quality=88)
        return "data:image/jpeg;base64," + b64encode(output.getvalue()).decode("ascii")
    except (OSError, RuntimeError, ValueError, SyntaxError, Image.DecompressionBombError):
        return None
