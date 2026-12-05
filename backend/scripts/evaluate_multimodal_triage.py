"""Measure the AI-05 assistant endpoint using local models and synthetic evidence."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from math import ceil
from pathlib import Path
from random import Random
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch
from uuid import NAMESPACE_URL, uuid4, uuid5

from fastapi.testclient import TestClient
import httpx
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

from app.api import assistant
from app.core.config import Settings
from app.core.policy import UserContext, get_current_user_context
from app.main import create_app
from app.services.request_triage_vision import ImageSource, VisionTriageSource


FIXTURE = Path(__file__).with_name("ai05_triage_cases.json")
THRESHOLDS = {"category_accuracy": 0.88, "priority_accuracy": 0.85, "urgent_recall": 0.95}


def render_scene(path: Path, scene: str, seed: str, variant: str = "clear") -> None:
    """Draw varied, unlabelled illustrations. No photographs or resident data are used."""
    random = Random(seed)
    image = Image.new("RGB", (480, 320), random.choice(("#c6c5bd", "#d7cbb8", "#9eaaa8")))
    draw = ImageDraw.Draw(image)
    x = random.randint(110, 228)
    draw.polygon([(0, 228), (480, 207), (480, 320), (0, 320)], fill="#b0ab9c")
    draw.line((0, 228, 480, 207), fill="#726e62", width=3)

    if scene == "electrical":
        draw.rounded_rectangle((x, 78, x + 122, 180), 9, fill="#e1dfd4", outline="#8a8981", width=3)
        for offset in (33, 75):
            draw.ellipse((x + offset, 116, x + offset + 12, 136), fill="#302928")
        draw.arc((x + 44, 129, x + 195, 280), 170, 280, fill="#252729", width=11)
        draw.line((x + 66, 238, x + 103, 259), fill="#905632", width=4)
    elif scene == "water":
        draw.line((x, 38, x, 160, x + 107, 160, x + 107, 197), fill="#555e61", width=25, joint="curve")
        draw.line((x + 4, 40, x + 4, 151, x + 110, 151), fill="#9ca8ae", width=5)
        for y in (202, 219, 238):
            draw.ellipse((x + 100, y, x + 112, y + 15), fill="#669ac0")
        draw.ellipse((x + 12, 265, x + 194, 294), fill="#79a7bd", outline="#56777d", width=2)
    elif scene == "elevator":
        draw.rectangle((x - 42, 28, x + 174, 227), fill="#454b50")
        draw.rectangle((x - 27, 37, x + 54, 220), fill="#acb0b3")
        draw.rectangle((x + 70, 37, x + 159, 220), fill="#c5cace")
        draw.rounded_rectangle((x + 183, 110, x + 209, 159), 4, fill="#555957")
        draw.ellipse((x + 189, 119, x + 202, 133), fill="#e3ded0")
    elif scene == "cleaning":
        draw.rectangle((x - 5, 98, x + 87, 223), fill="#42504a")
        draw.rounded_rectangle((x - 16, 85, x + 100, 106), 6, fill="#2f3b35")
        for dx, dy, color in ((-65, 125, "#4c565c"), (66, 147, "#6c5447"), (13, 146, "#a0886d")):
            draw.polygon([(x + dx, 109 + dy), (x + dx + 23, 78 + dy), (x + dx + 42, 120 + dy),
                          (x + dx + 62, 126 + dy), (x + dx + 51, 146 + dy), (x + dx - 9, 144 + dy)], fill=color)
    elif scene == "access":
        draw.rectangle((x - 62, 62, x + 162, 225), outline="#343b3d", width=8)
        for dx in range(-53, 161, 23):
            draw.line((x + dx, 65, x + dx, 221), fill="#4d5759", width=6)
        draw.rectangle((x + 4, 124, x + 49, 158), fill="#62696c", outline="#3c4040", width=3)
        draw.ellipse((x + 24, 137, x + 33, 147), fill="#bca782")
    elif scene == "structure":
        draw.rectangle((x - 50, 27, x + 174, 224), fill="#d0c5ae", outline="#9b8c77", width=3)
        draw.line([(x + 46, 28), (x + 54, 83), (x + 29, 128), (x + 42, 170), (x + 23, 224)], fill="#524839", width=5)
        draw.line([(x + 29, 128), (x + 76, 112), (x + 98, 86)], fill="#6d5d4a", width=3)
    elif scene == "fire":
        draw.rectangle((x, 67, x + 148, 203), fill="#854c45", outline="#693741", width=5)
        draw.rectangle((x + 14, 79, x + 132, 188), fill="#b49c92", outline="#643a36", width=2)
        draw.rounded_rectangle((x + 50, 113, x + 102, 174), 13, fill="#8a302a")
        draw.line((x + 76, 115, x + 76, 97, x + 106, 102), fill="#343435", width=6)
    else:
        raise ValueError(f"Unknown scene: {scene}")

    if random.randrange(2):
        image = image.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    image = ImageEnhance.Brightness(image).enhance(random.uniform(0.76, 1.02))
    if variant == "blurred":
        image = image.filter(ImageFilter.GaussianBlur(13))
    image.save(path, format="JPEG", quality=89)


def build_source(root: Path, case: dict, categories: tuple, split: str) -> VisionTriageSource:
    images = []
    for index, scene in enumerate(case["scenes"], 1):
        name = f"{case['id']}-{index}.jpg"
        path = root / name
        if scene == "corrupt":
            path.write_bytes(b"synthetic invalid JPEG")
        else:
            render_scene(path, scene, f"{split}-{name}", case.get("variant", "clear"))
        data = path.read_bytes()
        images.append(ImageSource(uuid4(), 1, name, "image/jpeg", len(data), sha256(data).hexdigest()))
    return VisionTriageSource(tuple(images), categories if images else (), ())


def make_client(root: Path, *, vision_port: int):
    tenant, site, account = uuid4(), uuid4(), uuid4()
    context = UserContext(account_id=account, tenant_id=tenant, username="triage-evaluation", full_name="Evaluation",
                          roles=["cskh"], active_site_id=site, allowed_site_ids=[site], unit_grants=(), role_grants=())
    settings = Settings(_env_file=None, app_env="test", database_url="postgresql://fixture@db.invalid/fixture",
                        secret_key="synthetic-test-secret-key-for-triage-evaluation", private_storage_path=root,
                        assistant_triage_enabled=True, ai_multimodal_triage_enabled=True, assistant_vision_port=vision_port)
    # Replace only authentication and source reads. Requests still use the endpoint, image preparation,
    # response validation, fallback and actual localhost model transport used by the product.
    app = create_app(settings, database=object())
    app.dependency_overrides[get_current_user_context] = lambda: context
    return TestClient(app)


def measure_case(client: TestClient, case: dict, source: VisionTriageSource, categories_by_id: dict) -> dict:
    with patch.object(assistant, "_triage_source", return_value=(case["title"], case["description"], source)):
        started = perf_counter()
        response = client.post(f"/api/v1/assistant/service-requests/{uuid4()}/triage-suggestion", json={"expected_version": 1})
        elapsed = perf_counter() - started
    result = response.json()
    choice = result.get("suggested_category") or {}
    return {
        "id": case["id"], "expected_category": case["category"],
        "category": categories_by_id.get(choice.get("id")), "expected_priority": case["priority"],
        "priority": result.get("priority"), "expected_status": case.get("visual_status"),
        "visual_status": result.get("visual_status"), "seconds": round(elapsed, 3), "status": response.status_code,
        "error_code": (result.get("error") or {}).get("code"),
        "findings": len(result.get("visual_findings", [])),
    }


def scores(rows: list[dict]) -> dict:
    # Keep abstentions and transport errors in the denominator. Check null labels separately.
    category_rows = [row for row in rows if row["expected_category"] is not None]
    priority_rows = [row for row in rows if row["expected_priority"] is not None]
    urgent_rows = [row for row in priority_rows if row["expected_priority"] == "URGENT"]
    metric_groups = {
        "category_accuracy": (category_rows, "category", "expected_category"),
        "priority_accuracy": (priority_rows, "priority", "expected_priority"),
        "urgent_recall": (urgent_rows, "priority", "expected_priority"),
    }
    report = {}
    for metric, (eligible, observed, expected) in metric_groups.items():
        correct = sum(row["status"] == 200 and row[observed] == row[expected] for row in eligible)
        rate = correct / len(eligible) if eligible else None
        report[metric] = {"correct": correct, "total": len(eligible), "rate": rate,
                          "target": THRESHOLDS[metric], "passed": rate is not None and rate >= THRESHOLDS[metric]}
    timings = sorted(row["seconds"] for row in rows)
    no_priority = [row for row in rows if row["expected_priority"] is None]
    no_category = [row for row in rows if row["expected_category"] is None and row["expected_status"] is None]
    return {**report, "p50_seconds": median(timings), "p95_seconds": timings[ceil(len(timings) * 0.95) - 1],
            "false_urgent": sum(row["priority"] == "URGENT" and row["expected_priority"] != "URGENT" for row in rows),
            "priority_abstentions_correct": sum(row["status"] == 200 and row["priority"] is None for row in no_priority),
            "priority_abstentions_expected": len(no_priority),
            "category_abstentions_correct": sum(row["status"] == 200 and row["category"] is None for row in no_category),
            "category_abstentions_expected": len(no_category),
            "visual_statuses": dict(Counter(row["visual_status"] or "missing" for row in rows))}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("development", "validation", "structural", "fallback"), required=True)
    parser.add_argument("--vision-port", type=int, default=9932)
    parser.add_argument("--case", action="append", help="Run only the given case identifiers")
    parser.add_argument("--output", type=Path, help="Write the complete JSON report to this path")
    args = parser.parse_args()
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    cases = [case for case in data[args.split] if not args.case or case["id"] in args.case]
    if not cases or (args.case and {case["id"] for case in cases} != set(args.case)):
        parser.error("The selected case identifiers must exist in this split")
    try:
        if args.split == "fallback":
            httpx.get("http://127.0.0.1:9931/health", timeout=3, trust_env=False).raise_for_status()
        else:
            httpx.get(f"http://127.0.0.1:{args.vision_port}/health", timeout=3, trust_env=False).raise_for_status()
    except httpx.HTTPError:
        parser.error("The required localhost model is unavailable")

    categories = {uuid5(NAMESPACE_URL, f"greencity/ai05/{key}"): key for key in data["categories"]}
    names = tuple(sorted(((identifier, data["categories"][key]) for identifier, key in categories.items()), key=lambda entry: entry[1]))
    categories_by_id = {str(identifier): key for identifier, key in categories.items()}
    rows = []
    with TemporaryDirectory(prefix="green-city-ai05-") as directory:
        root = Path(directory)
        with make_client(root, vision_port=args.vision_port) as client:
            for case in cases:
                row = measure_case(client, case, build_source(root, case, names, args.split),
                                   categories_by_id)
                rows.append(row)
                print(f"{row['id']}: {row['status']} {row['visual_status']} "
                      f"{row['category']}/{row['expected_category']} {row['priority']}/{row['expected_priority']} "
                      f"{row['seconds']:.2f}s", flush=True)

    report = {"split": args.split, "synthetic": True, "scores": scores(rows), "cases": rows}
    summary = report["scores"]
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if args.output:
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.case:
        return 0 if all(row["status"] == 200 for row in rows) else 1
    if args.split == "fallback":
        return 0 if all(row["status"] == 200 and row["visual_status"] == row["expected_status"]
                        and row["priority"] == row["expected_priority"] for row in rows) else 1
    return 0 if all(summary[metric]["passed"] for metric in THRESHOLDS) and all(row["status"] == 200 for row in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
