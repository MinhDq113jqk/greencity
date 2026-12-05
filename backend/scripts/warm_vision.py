"""Initialize local image recognition with a generated example parcel label."""

import argparse
import asyncio
from io import BytesIO
from time import perf_counter

import httpx
from PIL import Image, ImageDraw, ImageFont
from pydantic import ValidationError

from app.services.local_assistant_client import LocalAssistantClient, LocalAssistantError
from app.services.parcel_label import read_label
from app.services.request_triage_vision import prepare_image_for_local_model


def sample_image() -> str:
    image = Image.new("RGB", (1440, 960), "white")
    drawing = ImageDraw.Draw(image)
    drawing.multiline_text(
        (80, 120), "SYNTHETIC LABEL\nTracking number: GCWARM001\nRecipient: Sample Recipient\nUnit: B1-0101",
        fill="black", font=ImageFont.load_default(size=60), spacing=35,
    )
    with BytesIO() as output:
        image.save(output, format="JPEG")
        prepared = prepare_image_for_local_model(output.getvalue(), "image/jpeg", max_edge=1440)
    if prepared is None:
        raise ValueError("Could not prepare the built-in sample label")
    return prepared


async def warm_vision(port: int, model: str) -> None:
    async with httpx.AsyncClient(trust_env=False) as http:
        client = LocalAssistantClient(http, vision_port=port, vision_model=model, vision_timeout=90)
        await read_label(client, sample_image())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=9932)
    parser.add_argument("--model", default="greencity-vision")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    start = perf_counter()
    try:
        asyncio.run(warm_vision(args.port, args.model))
    except (LocalAssistantError, ValidationError, ValueError):
        print("VISION_WARMUP=FAIL")
        return 1
    print(f"VISION_WARMUP=PASS seconds={perf_counter() - start:.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
