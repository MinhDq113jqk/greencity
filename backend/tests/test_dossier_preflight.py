"""Check lease date comparison and staff-only document selection."""

from datetime import date
from io import BytesIO
import json
import os
from uuid import UUID, uuid4

from PIL import Image, ImageDraw
from pydantic import ValidationError
import pytest

from app.core.exceptions import AppError
from app.models.resident_portal import PortalDossier, ResidentDocument
from app.services.dossier_preflight import LeaseObservation, compare_lease_dates
from app.services.local_assistant_client import LocalAssistantError
from test_r6_resident_service_requests_integration import resident_request_case


def observation(start="01/12/2026", end="30/11/2027", is_lease=True):
    return {"is_lease": is_lease, "date_lines": [f"Ngày bắt đầu thuê: {start}", f"Ngày kết thúc thuê: {end}"]}


def test_lease_comparison_only_uses_validated_observations():
    declared = (date(2026, 12, 1), date(2027, 12, 1))
    data = observation()
    checks, reason = compare_lease_dates(*declared, LeaseObservation.model_validate_json(json.dumps(data)))
    assert [check.status for check in checks] == ["MATCH", "MISMATCH"] and reason is None
    data["date_lines"] = ["Ngày bắt đầu thuê: 30/02/2026", "Ngày ký hợp đồng: 20/12/2026"]
    checks, _ = compare_lease_dates(*declared, LeaseObservation.model_validate_json(json.dumps(data)))
    assert [check.status for check in checks] == ["UNREADABLE", "MISSING"]
    for data, expected in ((observation(is_lease=False), "DOCUMENT_NOT_CONFIRMED"),
                           (observation(end="2026-11-30"), "INVALID_DATES")):
        checks, reason = compare_lease_dates(*declared, LeaseObservation.model_validate_json(json.dumps(data)))
        assert reason == expected and all(check.observed is None for check in checks)
    for invalid in (observation() | {"is_lease": "true"},
                    observation() | {"person_name": "Synthetic person"},
                    observation() | {"date_lines": ["A" * 161]}):
        with pytest.raises(ValidationError):
            LeaseObservation.model_validate_json(json.dumps(invalid))
    for line in ("Thời hạn thuê: từ ngày 01/12/2026 đến ngày 01/12/2027.",
                 "Thời hạn thuê: từ 01-12-2026 đến 01-12-2027",
                 "Thời hạn thuê: từ 2026-12-01 đến ngày 01-12-2027"):
        period = LeaseObservation(is_lease=True, date_lines=[line])
        checks, reason = compare_lease_dates(*declared, period)
        assert [check.status for check in checks] == ["MATCH", "MATCH"] and reason is None
    ambiguous_start = LeaseObservation(is_lease=True, date_lines=observation()["date_lines"] + ["Ngày bắt đầu thuê: 02/12/2026"])
    assert compare_lease_dates(*declared, ambiguous_start)[0][0].status == "UNREADABLE"


def lease_image(*, blank=False):
    image = Image.new("RGB", (720, 920), "white")
    if not blank:
        draw = ImageDraw.Draw(image)
        for position in range(80, 790, 34):
            draw.text((65, position), "SYNTHETIC LEASE TERM   01/12/2026 - 30/11/2027", fill="black", font_size=24)
    with BytesIO() as stream:
        image.save(stream, "PNG")
        return stream.getvalue()


@pytest.mark.skipif(os.getenv("GREENCITY_ISOLATED_SECURITY_TESTS") != "1", reason="Disposable PostgreSQL required")
def test_staff_checks_current_lease_attachment_without_changing_dossier(resident_request_case, monkeypatch, tmp_path):
    case = resident_request_case
    client = case["client"]
    resident_headers = case["auth"]["resident"]
    staff = case["auth"]["cskh"]
    monkeypatch.setattr(case["settings"], "private_storage_path", tmp_path)

    def create_dossier():
        response = client.post("/api/v1/portal/dossiers", headers=resident_headers | {"Idempotency-Key": str(uuid4())},
                               json={"unit_id": str(case["unit"].id), "kind": "LEASE", "title": "Synthetic lease",
                                     "valid_from": "2026-12-01", "valid_to": "2027-12-01",
                                     "data": {"contract_reference": "SYN-LEASE",
                                              "target_person_id": str(case["residents"]["housemate"][1].id)}})
        assert response.status_code == 201, response.text
        return response.json()

    dossier = create_dossier()
    path = f"/api/v1/ai/dossiers/{dossier['id']}/preflight-check"

    def upload(data, title, *, parent=dossier, mime="image/png", replaces=None):
        params = {"unit_id": str(case["unit"].id), "dossier_id": parent["id"], "title": title}
        if replaces:
            params["replaces_id"] = replaces
        response = client.post("/api/v1/portal/documents", params=params, content=data,
                               headers=resident_headers | {"Idempotency-Key": str(uuid4()), "X-File-Name": title,
                                                          "Content-Type": mime})
        assert response.status_code == 201, response.text
        return response.json()["id"]

    def run(document_id, *, headers=staff, version=dossier["version"]):
        return client.post(path, headers=headers, json={"document_id": document_id, "expected_dossier_version": version})

    old = upload(lease_image(), "old.png")
    chosen = upload(lease_image(), "lease.png", replaces=old)
    blank = upload(lease_image(blank=True), "blank.png")
    pdf = upload(b"%PDF-1.7\nsynthetic attachment\n%%EOF", "lease.pdf", mime="application/pdf")
    unrelated = upload(lease_image(), "unrelated.png", parent=create_dossier())
    assert client.get(path, headers=staff).json() == {"enabled": False, "documents": []}
    assert run(chosen).status_code == 503
    monkeypatch.setattr(case["settings"], "ai_dossier_ocr_enabled", True)
    assert client.get(path, headers=resident_headers).status_code == 403
    assert run(chosen, headers=resident_headers).status_code == 403
    assert run(chosen, headers=case["auth"]["lead"]).status_code == 403
    assert run(old).status_code == 404
    assert run(unrelated).status_code == 404
    assert run(pdf).status_code == 415
    assert run(chosen, version=dossier["version"] + 1).status_code == 409

    class VisionDouble:
        calls = 0
        unavailable = False
        archive_on_read = False

        async def generate_content(self, prompt, *, images, schema_name, **kwargs):
            self.calls += 1
            assert schema_name == "lease_dates" and len(images) == 1
            assert images[0].startswith("data:image/jpeg;base64,")
            assert "SYN-LEASE" not in prompt and "2026-12-01" not in prompt
            if self.unavailable:
                raise LocalAssistantError("simulated")
            if self.archive_on_read:
                with case["database"].get_session() as session:
                    session.get(ResidentDocument, UUID(chosen)).quarantined = True
                    session.commit()
            return json.dumps(observation())

    vision = VisionDouble()
    monkeypatch.setattr(client.app.state, "local_assistant_client", vision, raising=False)
    options = client.get(path, headers=staff)
    assert options.headers["cache-control"] == "private, no-store"
    assert {row["id"] for row in options.json()["documents"]} == {chosen, blank}
    assert all(set(row) == {"id", "title", "content_version"} for row in options.json()["documents"])

    skipped = run(blank)
    assert skipped.status_code == 200 and skipped.json()["reason"] == "IMAGE_UNREADABLE" and vision.calls == 0
    result = run(chosen)
    assert result.status_code == 200, result.text
    assert result.headers["cache-control"] == "private, no-store"
    assert result.json()["checks"] == [
        {"field": "valid_from", "status": "MATCH", "declared": "2026-12-01", "observed": "2026-12-01"},
        {"field": "valid_to", "status": "MISMATCH", "declared": "2027-12-01", "observed": "2027-11-30"},
    ]
    with case["database"].get_session() as session:
        row = session.get(PortalDossier, UUID(dossier["id"]))
        assert row.status == "SUBMITTED" and row.version == dossier["version"]

    vision.unavailable = True
    failed = run(chosen)
    assert failed.status_code == 503 and failed.json()["error"]["code"] == "ERR-LEASE-CHECK-UNAVAILABLE"
    vision.unavailable = False

    def expired_session(*_):
        raise AppError("ERR-UNAUTHORIZED", "Phiên đăng nhập đã hết hạn.", 401)

    with monkeypatch.context() as changes:
        changes.setattr("app.api.dossier_preflight.get_current_user_context", expired_session)
        expired = run(chosen)
    assert expired.status_code == 401 and "checks" not in expired.json()

    vision.archive_on_read = True
    assert run(chosen).status_code == 404
