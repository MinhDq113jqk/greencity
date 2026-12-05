from hashlib import sha256
from io import BytesIO
import os
from uuid import uuid4

from PIL import Image, ImageDraw, ImageFilter
import pytest
from sqlalchemy import select

from app.api import service_requests
from app.models.account import AccountRole
from app.models.building import Building
from app.services.evidence_photo_quality import assess_evidence_photo, photo_issues
from app.services.request_triage_vision import ImageSource
from test_r2_integration import (
    assign_and_start, complete_checklist, create_request, create_work_order, r2_case, submit_work_order, with_key,
)


def detailed_photo():
    image = Image.new("L", (400, 320), 185)
    draw = ImageDraw.Draw(image)
    draw.rectangle((70, 55, 330, 245), fill=30)
    draw.ellipse((135, 90, 265, 210), fill=230)
    draw.line((35, 280, 370, 25), fill=255, width=7)
    return image


def image_bytes(image, image_format="PNG"):
    with BytesIO() as data:
        image.save(data, format=image_format)
        return data.getvalue()


def test_quality_and_reencoded_duplicate(tmp_path):
    assert photo_issues(Image.new("L", (400, 320), 15)) == ["TOO_DARK", "LOW_DETAIL"]
    image = detailed_photo()
    assert photo_issues(image) == []
    assert photo_issues(image.filter(ImageFilter.GaussianBlur(20))) == ["LOW_DETAIL"]

    def save(image, image_format):
        data = image_bytes(image, image_format)
        name = f"{uuid4()}.{image_format.lower()}"
        (tmp_path / name).write_bytes(data)
        return ImageSource(uuid4(), 1, name, f"image/{image_format.lower()}", len(data), sha256(data).hexdigest())

    first = save(image, "PNG")
    duplicate = save(image, "PNG")
    reencoded = save(image.resize((300, 240)), "JPEG")
    different = save(image.transpose(Image.Transpose.FLIP_LEFT_RIGHT), "PNG")
    assert assess_evidence_photo(tmp_path, duplicate, (first,)).issues == ["EXACT_DUPLICATE"]
    result = assess_evidence_photo(tmp_path, reencoded, (first,))
    assert result.issues == ["POSSIBLE_DUPLICATE"] and result.compared_photo_id == first.id
    assert assess_evidence_photo(tmp_path, different, (first,)).issues == []
    (tmp_path / first.storage_key).write_bytes(b"changed")
    assert assess_evidence_photo(tmp_path, first, ()).issues == ["UNREADABLE"]
    assert assess_evidence_photo(tmp_path, duplicate, (first,)).issues == []


@pytest.mark.skipif(os.getenv("GREENCITY_ISOLATED_SECURITY_TESTS") != "1", reason="Disposable PostgreSQL required")
@pytest.mark.parametrize("r2_case", ["independent_sessions"], indirect=True)
def test_photo_check_stays_within_current_order_and_does_not_control_acceptance(r2_case, monkeypatch, tmp_path):
    case = r2_case
    client = case["client"]
    monkeypatch.setattr(case["settings"], "private_storage_path", tmp_path)

    def started(suffix):
        request = create_request(case, suffix)
        return assign_and_start(case, create_work_order(case, request["id"], suffix))

    def upload(order, data, name):
        response = client.post(
            f"/api/v1/work-orders/{order['id']}/evidence", content=data,
            headers=with_key(case, "tech", str(uuid4())) | {"Content-Type": "image/png", "X-File-Name": name},
        )
        assert response.status_code == 201, response.text
        return response.json()["id"]

    order = started("quality-check")
    foreign_order = started("quality-check-other")
    data = image_bytes(Image.new("L", (400, 320), 15))
    other = upload(foreign_order, data, "other.png")
    first = upload(order, data, "first.png")
    second = upload(order, data, "second.png")
    base = f"/api/v1/work-orders/{order['id']}"

    def check(photo_id, *, actor="tech", version=None):
        return client.post(f"{base}/evidence/{photo_id}/quality", headers=case["auth"][actor],
                           json={"expected_version": order["version"] if version is None else version})

    assert client.get(f"{base}/evidence/quality", headers=case["auth"]["tech"]).json() == {"enabled": False}
    assert check(second).status_code == 503
    monkeypatch.setattr(case["settings"], "ai_evidence_photo_check_enabled", True)
    assert client.get(f"{base}/evidence/quality", headers=case["auth"]["tech"]).json() == {"enabled": True}
    assert check(second, version=order["version"] + 1).status_code == 409
    assert check(second, actor="accountant").status_code == 403
    for actor in ("tech_other", "cskh_other", "lead"):
        assert check(second, actor=actor).status_code == 404, actor
    assert check(other).status_code == 404
    first_result = check(first)
    assert first_result.status_code == 200, first_result.text
    assert first_result.json() == {"issues": ["TOO_DARK", "LOW_DETAIL"], "compared_photo_id": None}
    second_result = check(second)
    assert second_result.status_code == 200, second_result.text
    assert second_result.headers["cache-control"] == "private, no-store"
    assert second_result.json() == {
        "issues": ["TOO_DARK", "LOW_DETAIL", "EXACT_DUPLICATE"], "compared_photo_id": first,
    }
    with case["database"].get_session() as session:
        other_building = Building(site_id=case["sites"][0].id, code="AI09-MOVE", name="Synthetic building reassignment")
        session.add(other_building)
        session.commit()

    def move_technician(building_id):
        with case["database"].get_session() as session:
            grant = session.scalars(select(AccountRole).where(
                AccountRole.account_id == case["accounts"]["tech"].id, AccountRole.role == "technician",
            )).one()
            grant.building_id = building_id
            session.commit()

    def move_during_check(*args):
        assessment = assess_evidence_photo(*args)
        move_technician(other_building.id)
        return assessment

    with monkeypatch.context() as patch:
        patch.setattr(service_requests, "assess_evidence_photo", move_during_check)
        assert check(second).status_code == 404
    assert client.get(f"{base}/evidence/quality", headers=case["auth"]["tech"]).json() == {"enabled": False}
    assert check(second).status_code == 404
    move_technician(case["buildings"][0].id)
    assert client.get(base, headers=case["auth"]["tech"]).json()["version"] == order["version"]
    waiting = submit_work_order(case, complete_checklist(case, order))
    assert check(second, actor="lead", version=waiting["version"]).status_code == 200
    assert check(second, actor="cskh", version=waiting["version"]).status_code == 200
    assert check(second, version=waiting["version"]).status_code == 404
    accepted = client.post(f"{base}/accept", headers=case["auth"]["lead"],
                           json={"expected_version": waiting["version"], "mode": "TECHNICAL"})
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["status"] == "COMPLETED"
