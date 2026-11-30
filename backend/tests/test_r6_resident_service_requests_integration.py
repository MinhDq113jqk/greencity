"""Resident Service Request acceptance tests for the disposable PostgreSQL cluster."""
from base64 import b64encode
from datetime import UTC, date, datetime
from decimal import Decimal
from hashlib import sha256
import os
import secrets
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.core.database import Database
from app.core.security import hash_password
from app.main import create_app
from app.models.account import Account, AccountRole
from app.models.person import Person, UnitPersonRelationship
from app.models.platform import Attachment, AuditEvent, IdempotencyRecord
from app.models.service import ServiceCategory, ServiceRequest, WorkOrder
from app.models.tenant import Tenant
from app.models.site import Site
from app.models.building import Building
from app.models.unit import Unit
from app.services.private_storage import write_private_bytes
from auth_test_support import mint_session_token


pytestmark = [pytest.mark.integration, pytest.mark.skipif(
    os.getenv("GREENCITY_ISOLATED_SECURITY_TESTS") != "1",
    reason="Run scripts.test_isolated; resident requests require its disposable PostgreSQL cluster",
)]

PNG = (b"\x89PNG\r\n\x1a\n" + b"resident-synthetic-evidence"
       + b"\x00\x00\x00\x00IEND\xaeB\x60\x82")


def _headers(case, resident: str, key: str | None = None) -> dict[str, str]:
    headers = case["auth"][resident].copy()
    if key is not None:
        headers["Idempotency-Key"] = key
    return headers


def _scope_error(response) -> None:
    assert response.status_code == 404, response.text
    assert response.json()["error"]["code"] == "ERR-SCOPE-NOTFOUND"


@pytest.fixture(scope="module")
def resident_request_case():
    """Own fixture keeps resident authorization tests independent of staff tests."""
    settings = Settings()
    assert settings.app_env == "test"
    assert settings.sqlalchemy_url().host == "127.0.0.1"
    database = Database(settings)
    connection = database.engine.connect()
    transaction = connection.begin()
    database.sessions = sessionmaker(
        bind=connection, expire_on_commit=False, join_transaction_mode="create_savepoint",
    )
    password = secrets.token_urlsafe(24)
    with database.get_session() as session:
        tenant = Tenant(name=f"R6 resident requests {uuid4()}")
        session.add(tenant)
        session.flush()
        site = Site(tenant_id=tenant.id, code=f"R6-W-{uuid4().hex[:8]}",
                    name="Resident West", address="Synthetic")
        other_site = Site(tenant_id=tenant.id, code=f"R6-E-{uuid4().hex[:8]}",
                          name="Resident East", address="Synthetic")
        session.add_all((site, other_site))
        session.flush()
        building = Building(site_id=site.id, code="B1", name="Resident West")
        other_building = Building(site_id=other_site.id, code="E1", name="Resident East")
        session.add_all((building, other_building))
        session.flush()
        unit = Unit(building_id=building.id, unit_number="R6-0101", floor=1,
                    area_m2=50, status="occupied")
        other_unit = Unit(building_id=other_building.id, unit_number="R6-E-0101", floor=1,
                          area_m2=50, status="occupied")
        category = ServiceCategory(tenant_id=tenant.id, site_id=site.id, building_id=building.id,
                                   code="R6-TECH", name="Resident technical", sla_minutes=240)
        other_category = ServiceCategory(
            tenant_id=tenant.id, site_id=other_site.id, building_id=other_building.id,
            code="R6-E-TECH", name="Resident east", sla_minutes=240,
        )
        staff = Account(tenant_id=tenant.id, username=f"r6_cskh_{uuid4().hex}",
                        full_name="R6 CSKH", hashed_password=hash_password(password))
        lead = Account(tenant_id=tenant.id, username=f"r6_lead_{uuid4().hex}",
                       full_name="R6 Trưởng kỹ thuật", hashed_password=hash_password(password))
        session.add_all((unit, other_unit, category, other_category, staff, lead))
        session.flush()
        session.add(AccountRole(account_id=staff.id, role="cskh", site_id=site.id,
                                building_id=building.id))
        session.add(AccountRole(account_id=lead.id, role="technical_lead", site_id=site.id,
                                building_id=building.id))
        residents = {}
        for label in ("resident", "housemate", "revoked"):
            person = Person(
                tenant_id=tenant.id,
                full_name=f"R6 {label}", phone_masked="***", email_masked=f"{label}@example.invalid",
            )
            session.add(person)
            session.flush()
            account = Account(
                tenant_id=tenant.id, username=f"r6_{label}_{uuid4().hex}",
                full_name=f"R6 {label}", hashed_password=hash_password(password), person_id=person.id,
            )
            session.add(account)
            session.flush()
            session.add(AccountRole(account_id=account.id, role="resident", site_id=site.id,
                                    building_id=building.id))
            session.add(UnitPersonRelationship(
                tenant_id=tenant.id, site_id=site.id, building_id=building.id,
                unit_id=unit.id, person_id=person.id,
                relationship_type="owner" if label == "resident" else "family_member",
                ownership_ratio=Decimal("1.0000") if label == "resident" else None,
                valid_from=date(2025, 1, 1),
            ))
            residents[label] = (account, person)

        foreign_tenant = Tenant(name=f"R6 foreign {uuid4()}")
        session.add(foreign_tenant)
        session.flush()
        foreign_site = Site(tenant_id=foreign_tenant.id, code=f"R6-{uuid4().hex[:8]}",
                            name="Foreign", address="Synthetic")
        session.add(foreign_site)
        session.flush()
        foreign_building = Building(site_id=foreign_site.id, code="F1", name="Foreign")
        session.add(foreign_building)
        session.flush()
        foreign_unit = Unit(building_id=foreign_building.id, unit_number="F-0101", floor=1,
                            area_m2=50, status="occupied")
        session.add(foreign_unit)
        session.commit()

    with TestClient(create_app(settings, database)) as client:
        auth = {}
        for label, (account, _) in residents.items():
            response = client.post("/api/v1/auth/login", json={
                "username": account.username, "password": password,
            })
            assert response.status_code == 200, response.text
            auth[label] = {"Authorization": "Bearer " + response.json()["access_token"]}
        staff_response = client.post("/api/v1/auth/login", json={
            "username": staff.username, "password": password,
        })
        assert staff_response.status_code == 200, staff_response.text
        auth["cskh"] = {"Authorization": "Bearer " + staff_response.json()["access_token"]}
        lead_response = client.post("/api/v1/auth/login", json={"username": lead.username, "password": password})
        assert lead_response.status_code == 200, lead_response.text
        auth["lead"] = {"Authorization": "Bearer " + lead_response.json()["access_token"]}
        yield {
            "client": client, "database": database, "settings": settings,
            "tenant": tenant, "site": site, "other_site": other_site, "building": building,
            "other_building": other_building, "unit": unit, "other_unit": other_unit,
            "category": category, "other_category": other_category, "staff": staff,
            "residents": residents, "foreign_unit": foreign_unit, "auth": auth,
        }
    transaction.rollback()
    connection.close()
    database.close()


def _create(case, *, key="resident-create-0001", **overrides):
    body = {
        "unit_id": str(case["unit"].id),
        "category_id": str(case["category"].id),
        "title": "Rò rỉ nước tại bếp",
        "description": "Nước rò rỉ liên tục dưới chậu rửa.",
        "priority": "HIGH",
    } | overrides
    response = case["client"].post("/api/v1/resident/service-requests",
                                    headers=_headers(case, "resident", key), json=body)
    return response, body


def test_resident_service_request_options_are_limited_to_effective_units(resident_request_case):
    case = resident_request_case
    response = case["client"].get(
        "/api/v1/resident/service-request-options",
        headers=_headers(case, "resident"),
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert {item["id"] for item in payload["buildings"]} == {str(case["building"].id)}
    assert {item["id"] for item in payload["units"]} == {str(case["unit"].id)}
    assert {item["id"] for item in payload["categories"]} == {str(case["category"].id)}
    assert "tenant_id" not in response.text
    assert case["client"].get(
        "/api/v1/resident/service-request-options", headers=_headers(case, "cskh"),
    ).status_code == 403
    forged_site = mint_session_token(
        case["database"], case["residents"]["resident"][0].id, case["settings"].auth_secret(),
        claims={"tenant_id": str(case["tenant"].id), "roles": ["resident"],
                "active_site_id": str(case["other_site"].id)},
    )
    assert case["client"].get(
        "/api/v1/resident/service-request-options",
        headers={"Authorization": "Bearer " + forged_site},
    ).status_code == 404


def test_resident_create_replay_and_scope_are_server_derived(resident_request_case):
    case = resident_request_case
    created, body = _create(case)
    assert created.status_code == 201, created.text
    request_view = created.json()
    assert request_view["unit_id"] == str(case["unit"].id)
    assert request_view["status"] == "NEW"
    assert "tenant_id" not in request_view and "owner_account_id" not in request_view

    replay, _ = _create(case)
    assert replay.status_code == 201
    assert replay.json()["id"] == request_view["id"]
    conflict, _ = _create(case, title="Nội dung khác")
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "ERR-CONFLICT"

    listing = case["client"].get("/api/v1/resident/service-requests", headers=_headers(case, "resident"))
    assert listing.status_code == 200
    assert listing.json()["total"] == 1
    assert listing.json()["items"][0]["id"] == request_view["id"]
    _scope_error(case["client"].get(
        f"/api/v1/resident/service-requests/{request_view['id']}", headers=_headers(case, "housemate"),
    ))
    assert case["client"].get("/api/v1/resident/service-requests", headers=_headers(case, "housemate")).json()["total"] == 0

    for unit_id, category_id in ((case["other_unit"].id, case["category"].id),
                                 (case["foreign_unit"].id, case["category"].id),
                                 (case["unit"].id, case["other_category"].id)):
        blocked, _ = _create(case, key=f"resident-scope-{uuid4().hex[:12]}",
                             unit_id=str(unit_id), category_id=str(category_id))
        _scope_error(blocked)
    assert case["client"].post("/api/v1/resident/service-requests", headers=_headers(
        case, "cskh", "staff-cannot-create-resident",
    ), json=body).status_code == 403

    with case["database"].get_session() as session:
        assert session.scalar(select(func.count(ServiceRequest.id)).where(
            ServiceRequest.created_by_id == case["residents"]["resident"][0].id,
        )) == 1
        assert session.scalar(select(func.count(IdempotencyRecord.id)).where(
            IdempotencyRecord.operation == "resident-service-request.create",
            IdempotencyRecord.actor_account_id == case["residents"]["resident"][0].id,
        )) == 1


def test_resident_update_is_versioned_and_keeps_staff_reassignment_visible(resident_request_case):
    case = resident_request_case
    original = case["client"].get("/api/v1/resident/service-requests", headers=_headers(case, "resident")).json()["items"][0]
    update_body = {"expected_version": original["version"], "title": "Rò rỉ nước nghiêm trọng"}
    updated = case["client"].patch(
        f"/api/v1/resident/service-requests/{original['id']}",
        headers=_headers(case, "resident", "resident-update-0001"), json=update_body,
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["version"] == original["version"] + 1
    assert updated.json()["title"] == update_body["title"]
    replay = case["client"].patch(
        f"/api/v1/resident/service-requests/{original['id']}",
        headers=_headers(case, "resident", "resident-update-0001"), json=update_body,
    )
    assert replay.status_code == 200
    assert replay.json()["version"] == updated.json()["version"]
    stale = case["client"].patch(
        f"/api/v1/resident/service-requests/{original['id']}",
        headers=_headers(case, "resident", "resident-update-0002"), json=update_body,
    )
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "ERR-CONFLICT"

    with case["database"].get_session() as session:
        record = session.get(ServiceRequest, original["id"])
        record.owner_account_id = case["staff"].id
        record.status = "TRIAGED"
        record.version += 1
        session.commit()
    # Assignment changes the operational owner but does not turn the resident's
    # own request into an inaccessible record.
    visible = case["client"].get(
        f"/api/v1/resident/service-requests/{original['id']}", headers=_headers(case, "resident"),
    )
    assert visible.status_code == 200
    forbidden_state = case["client"].patch(
        f"/api/v1/resident/service-requests/{original['id']}",
        headers=_headers(case, "resident", "resident-update-0003"),
        json={"expected_version": visible.json()["version"], "priority": "LOW"},
    )
    assert forbidden_state.status_code == 409
    assert forbidden_state.json()["error"]["code"] == "ERR-STATE-TRANSITION"


def test_resident_evidence_timeline_download_and_immutable_audit(resident_request_case):
    case = resident_request_case
    request_id = case["client"].get("/api/v1/resident/service-requests", headers=_headers(case, "resident")).json()["items"][0]["id"]
    with case["database"].get_session() as session:
        record = session.get(ServiceRequest, request_id)
        record.status = "WAITING_INFO"
        record.version += 1
        session.commit()

    headers = _headers(case, "resident", "resident-evidence-0001") | {
        "Content-Type": "image/png", "X-File-Name": "kitchen.png",
    }
    uploaded = case["client"].post(
        f"/api/v1/resident/service-requests/{request_id}/evidence", headers=headers, content=PNG,
    )
    assert uploaded.status_code == 201, uploaded.text
    attachment = uploaded.json()
    replay = case["client"].post(
        f"/api/v1/resident/service-requests/{request_id}/evidence", headers=headers, content=PNG,
    )
    assert replay.status_code == 201
    assert replay.json()["id"] == attachment["id"]
    evidence = case["client"].get(
        f"/api/v1/resident/service-requests/{request_id}/evidence", headers=_headers(case, "resident"),
    )
    assert evidence.status_code == 200
    assert [item["id"] for item in evidence.json()["items"]] == [attachment["id"]]
    _scope_error(case["client"].get(
        f"/api/v1/resident/service-requests/{request_id}/evidence", headers=_headers(case, "housemate"),
    ))

    signed = case["client"].get(
        f"/api/v1/resident/service-requests/{request_id}/evidence/{attachment['id']}/signed-link",
        headers=_headers(case, "resident"),
    )
    assert signed.status_code == 200, signed.text
    download = case["client"].get(signed.json()["url"], headers=_headers(case, "resident"))
    assert download.status_code == 200
    assert download.content == PNG
    assert download.headers["cache-control"] == "private, no-store"

    rejected_headers = _headers(case, "resident", "resident-evidence-0002") | {
        "Content-Type": "image/png", "X-File-Name": "../../bad.png",
    }
    rejected = case["client"].post(
        f"/api/v1/resident/service-requests/{request_id}/evidence", headers=rejected_headers,
        content=b"not an image",
    )
    assert rejected.status_code == 422
    assert rejected.json()["error"]["code"] == "ERR-FILE-QUARANTINED"
    assert case["client"].post(
        f"/api/v1/resident/service-requests/{request_id}/evidence", headers=rejected_headers,
        content=b"not an image",
    ).status_code == 422

    timeline = case["client"].get(
        f"/api/v1/resident/service-requests/{request_id}/timeline", headers=_headers(case, "resident"),
    )
    assert timeline.status_code == 200
    assert {event["event_type"] for event in timeline.json()["items"]} >= {
        "ResidentServiceRequestCreated", "ResidentServiceRequestUpdated",
    }
    assert "actor_account_id" not in timeline.text

    with case["database"].get_session() as session:
        attachment_row = session.get(Attachment, attachment["id"])
        assert attachment_row.service_request_id == UUID(request_id)
        assert attachment_row.work_order_id is None
        audit_event = session.scalar(select(AuditEvent).where(
            AuditEvent.resource_type == "ServiceRequest", AuditEvent.resource_id == request_id,
        ).order_by(AuditEvent.created_at).limit(1))
        assert audit_event is not None
        with pytest.raises(DBAPIError):
            with session.begin_nested():
                session.execute(text("UPDATE greencity.audit_events SET action = 'mutated' WHERE id = :id"),
                                {"id": audit_event.id})


def test_resident_opens_followup_and_only_explicitly_shared_result_photo(resident_request_case):
    case = resident_request_case
    client = case['client']
    response, _ = _create(case, key='resident-followup-create-01')
    assert response.status_code == 201, response.text
    ticket = response.json()
    identifier = ticket['id']
    messages = f'/api/v1/portal/requests/{identifier}/messages'
    detail = f'/api/v1/resident/service-requests/{identifier}'
    inbox = '/api/v1/resident/notifications'
    with case['database'].get_session() as session:
        record = session.get(ServiceRequest, UUID(identifier))
        record.owner_account_id = case['staff'].id
        session.commit()

    question = 'Vui lòng bổ sung vị trí và ảnh rò rỉ.'
    request_info = {'action': 'REQUEST_INFO', 'reason': question, 'expected_version': ticket['version'], 'data': {}}
    command_headers = _headers(case, 'cskh', 'request-info-followup-01')
    response = client.post(messages, json=request_info, headers=command_headers)
    assert response.status_code == 200, response.text
    assert client.post(messages, json=request_info, headers=command_headers).json()['id'] == response.json()['id']

    def notices(actor):
        response = client.get(inbox, params={'include_read': True}, headers=_headers(case, actor))
        assert response.status_code == 200, response.text
        return [item for item in response.json()['items'] if item['template_snapshot'].get('service_request_id') == identifier]

    needs_info, = notices('resident')
    assert needs_info['template_code'] == 'RESIDENT_REQUEST_NEEDS_INFO'
    assert needs_info['template_snapshot']['unit_id'] == str(case['unit'].id)
    assert not notices('housemate')
    _scope_error(client.post(f"{inbox}/{needs_info['id']}/read", headers=_headers(case, 'housemate')))
    conversation = client.get(messages, headers=_headers(case, 'resident')).json()
    assert conversation['status'] == 'WAITING_INFO' and conversation['items'][-1]['message'] == question
    response = client.post(messages, json={'action': 'REPLY', 'expected_version': conversation['version'],
        'reason': 'Nước rò ngay dưới van phía trái.', 'data': {}}, headers=_headers(case, 'resident', 'resident-followup-reply-01'))
    assert response.status_code == 200, response.text
    assert client.get(detail, headers=_headers(case, 'resident')).json()['status'] == 'TRIAGED'

    with case['database'].get_session() as session:
        record = session.get(ServiceRequest, UUID(identifier))
        record.status = 'RESOLVED'
        record.resolved_at = datetime.now(UTC)
        record.version += 1
        order = WorkOrder(tenant_id=record.tenant_id, site_id=record.site_id, building_id=record.building_id,
            service_request_id=record.id, code='WO-FOLLOWUP', title='Kiểm tra van', description='Synthetic result', status='COMPLETED',
            created_by_id=case['staff'].id, updated_by_id=case['staff'].id)
        session.add(order)
        session.flush()
        photo_ids = []
        for name in ('ket-qua.png', 'ghi-chu-noi-bo.png'):
            storage_key = f'test-result/{uuid4().hex}.png'
            write_private_bytes(case['settings'].private_storage_path, storage_key, PNG)
            photo = Attachment(tenant_id=record.tenant_id, site_id=record.site_id, building_id=record.building_id,
                work_order_id=order.id, uploaded_by_id=case['staff'].id, original_name=name, storage_key=storage_key,
                mime_type='image/png', size_bytes=len(PNG), sha256=sha256(PNG).hexdigest())
            session.add(photo)
            session.flush()
            photo_ids.append(str(photo.id))
        closed_version = record.version
        session.commit()
    shared, internal = photo_ids
    private_photo = f'{detail}/evidence/{internal}/signed-link'
    shared_photo = f'{detail}/evidence/{shared}/signed-link'
    _scope_error(client.get(shared_photo, headers=_headers(case, 'resident')))
    close_path = f'/api/v1/service-requests/{identifier}/close'
    close_data = {'expected_version': closed_version, 'resident_result': 'Đã thay và kiểm tra van cấp nước.', 'resident_photo_id': shared}
    response = client.post(close_path, json={**close_data, 'resident_photo_id': str(uuid4())}, headers=_headers(case, 'cskh'))
    assert response.status_code == 422
    response = client.post(close_path, json=close_data, headers=_headers(case, 'cskh'))
    assert response.status_code == 200, response.text
    assert [item['template_code'] for item in notices('resident')] == ['RESIDENT_REQUEST_RESULT', 'RESIDENT_REQUEST_NEEDS_INFO']
    result = client.get(detail, headers=_headers(case, 'resident')).json()
    assert result['status'] == 'CLOSED' and result['resolved_at']
    assert result['resident_result'] == {'summary': close_data['resident_result'], 'photo_id': shared}
    _scope_error(client.get(private_photo, headers=_headers(case, 'resident')))
    _scope_error(client.get(shared_photo, headers=_headers(case, 'housemate')))
    signed = client.get(shared_photo, headers=_headers(case, 'resident'))
    assert signed.status_code == 200, signed.text
    download = client.get(signed.json()['url'], headers=_headers(case, 'resident'))
    assert download.status_code == 200 and download.content == PNG

    staff_detail = f'/api/v1/service-requests/{identifier}'
    queue = '/api/v1/staff/overview/queues/request_recheck?role=cskh'
    resident_headers = _headers(case, 'resident')
    staff_headers = _headers(case, 'cskh')
    send = _headers(case, 'resident', 'resident-followup-recheck-01')
    recheck_data = {'expected_version': result['version'], 'reason': 'Vẫn còn rò rỉ.',
                    'photo': {'mime_type': 'image/png', 'content': b64encode(PNG).decode('ascii')}}
    recheck_path = f'{detail}/recheck'
    _scope_error(client.post(recheck_path, json=recheck_data, headers=_headers(case, 'housemate', 'other-resident-recheck-01')))
    response = client.post(recheck_path, json={**recheck_data, 'photo': {'mime_type': 'image/png', 'content': 'AAAA'}},
                           headers=send)
    assert response.status_code == 422, response.text
    response = client.post(recheck_path, json=recheck_data, headers=send)
    assert response.status_code == 201, response.text
    recheck_id = response.json()['id']
    replay = client.post(recheck_path, json=recheck_data, headers=send)
    assert replay.status_code == 201 and replay.json()['id'] == recheck_id
    waiting = client.get(detail, headers=resident_headers).json()
    assert waiting['status'] == 'CLOSED' and waiting['resident_result'] == result['resident_result']
    recheck = waiting['resident_recheck']
    assert recheck['id'] == recheck_id and recheck['state'] == 'PENDING'
    assert recheck['message'] == recheck_data['reason']
    assert client.get(staff_detail, headers=staff_headers).json()['resident_recheck'] == recheck
    assert client.post(recheck_path, json={**recheck_data, 'expected_version': waiting['version']},
                       headers=_headers(case, 'resident', 'resident-followup-duplicate-01')).status_code == 409
    photo_path = f"{staff_detail}/recheck-photo/{recheck['photo_id']}"
    assert client.get(photo_path, headers=staff_headers).content == PNG
    _scope_error(client.get(f'{staff_detail}/recheck-photo/{internal}', headers=staff_headers))
    assert client.get(photo_path, headers=resident_headers).status_code == 403
    resident_photo = client.get(f"{detail}/evidence/{recheck['photo_id']}/signed-link", headers=resident_headers)
    assert resident_photo.status_code == 200
    assert client.get(resident_photo.json()['url'], headers=resident_headers).content == PNG
    queued = client.get(queue, headers=staff_headers)
    assert queued.status_code == 200, queued.text
    assert [item['target_id'] for item in queued.json()['items']] == [identifier]
    overview = client.get('/api/v1/staff/overview?role=cskh', headers=staff_headers)
    assert overview.status_code == 200 and overview.json()['queues']['request_recheck'] == 1
    assert client.post(messages, json={'action': 'REOPEN', 'expected_version': waiting['version'],
        'reason': 'Vẫn còn rò rỉ.'}, headers=_headers(case, 'resident', 'resident-followup-reopen-01')).status_code == 409

    decision = {'action': 'CLOSE_RECHECK', 'expected_version': waiting['version'],
                'reason': 'Đã đối chiếu ảnh và xác nhận đây là nước đọng sau khi vệ sinh.'}
    assert client.post(messages, json=decision, headers=_headers(case, 'resident', 'resident-review-denied-01')).status_code == 403
    review_headers = _headers(case, 'cskh', 'staff-close-recheck-01')
    response = client.post(messages, json=decision, headers=review_headers)
    assert response.status_code == 200, response.text
    assert client.post(messages, json=decision, headers=review_headers).json()['id'] == response.json()['id']
    closed = client.get(detail, headers=resident_headers).json()
    assert closed['status'] == 'CLOSED' and closed['resident_result'] == result['resident_result']
    assert closed['resident_recheck']['state'] == 'CLOSED' and closed['resident_recheck']['review_note'] == decision['reason']
    assert client.get(queue, headers=staff_headers).json()['total'] == 0
    assert notices('resident')[0]['template_code'] == 'RESIDENT_REQUEST_RECHECK_REVIEWED'

    response = client.post(recheck_path, json={**recheck_data, 'expected_version': closed['version'], 'reason': 'Van lại nhỏ nước.'},
                           headers=_headers(case, 'resident', 'resident-followup-recheck-02'))
    assert response.status_code == 201, response.text
    waiting = client.get(detail, headers=resident_headers).json()
    recheck = waiting['resident_recheck']
    response = client.post(messages, json={'action': 'ACCEPT_RECHECK', 'expected_version': waiting['version'],
        'reason': 'Chuyển yêu cầu sang tiếp tục xử lý.'}, headers=_headers(case, 'cskh', 'staff-accept-recheck-01'))
    assert response.status_code == 200, response.text
    resumed = client.get(detail, headers=resident_headers).json()
    assert resumed['id'] == identifier and resumed['code'] == ticket['code']
    assert resumed['status'] == 'IN_PROGRESS' and resumed['resident_result'] is None
    assert resumed['resident_recheck']['state'] == 'ACCEPTED'
    assert resumed['resolved_at'] is None and resumed['closed_at'] is None
    queued = client.get(queue, headers=staff_headers).json()['items']
    assert [(item['target_id'], item['status']) for item in queued] == [(identifier, 'RECHECK_TO_DISPATCH')]
    orders = client.get(f'{staff_detail}/work-orders', headers=staff_headers).json()
    assert [(item['id'], item['status']) for item in orders] == [(str(order.id), 'COMPLETED')]
    history = client.get(messages, headers=resident_headers).json()['items']
    assert [item['action'] for item in history[-4:]] == ['REQUEST_RECHECK', 'CLOSE_RECHECK', 'REQUEST_RECHECK', 'ACCEPT_RECHECK']
    assert [(item['summary'], item['photo_id']) for item in resumed['previous_results']] == [
        (close_data['resident_result'], shared),
    ]
    assert client.get(signed.json()['url'], headers=resident_headers).content == PNG
    _scope_error(client.get(private_photo, headers=resident_headers))

    dispatch_path = f'{staff_detail}/work-orders'
    payload = {'recheck_id': recheck['id'], 'title': 'Kiểm tra lại van cấp nước',
               'description': recheck['message'], 'checklist': [{'label': 'Kiểm tra van', 'required': True}]}
    dispatch_headers = _headers(case, 'cskh', 'dispatch-recheck-01')
    lead_headers = _headers(case, 'lead')
    assert client.post(dispatch_path, json=payload,
                       headers=_headers(case, 'lead', 'unauthorized-recheck-01')).status_code == 403
    stale = client.post(dispatch_path, json={**payload, 'recheck_id': recheck_id}, headers=dispatch_headers)
    assert stale.status_code == 409, stale.text
    dispatched = client.post(dispatch_path, json=payload, headers=dispatch_headers)
    assert dispatched.status_code == 201, dispatched.text
    new_order = dispatched.json()
    assert new_order['service_request_id'] == identifier and new_order['status'] == 'DRAFT'
    assert new_order['assigned_to_id'] is None and new_order['resident_recheck_photo_id'] == recheck['photo_id']
    assert case['unit'].unit_number in new_order['description'] and recheck['message'] in new_order['description']
    assert client.post(dispatch_path, json=payload, headers=dispatch_headers).json()['id'] == new_order['id']
    duplicate = client.post(dispatch_path, json=payload, headers=_headers(case, 'cskh', 'dispatch-recheck-02'))
    assert duplicate.status_code == 409 and duplicate.json()['error']['code'] == 'ERR-RECHECK-ALREADY-DISPATCHED'
    assert client.get(queue, headers=staff_headers).json()['total'] == 0
    lead_queue = client.get('/api/v1/staff/overview/queues/unassigned_orders?role=technical_lead', headers=lead_headers)
    assert lead_queue.status_code == 200 and new_order['id'] in {item['target_id'] for item in lead_queue.json()['items']}
    work_photo = f"/api/v1/work-orders/{new_order['id']}/resident-recheck-photo"
    assert client.get(work_photo, headers=lead_headers).content == PNG
    assert client.get(work_photo, headers=resident_headers).status_code == 403
    progress = client.get(detail, headers=resident_headers).json()
    assert progress['resident_recheck']['work_order_id'] == new_order['id']
    assert progress['technical_stage'] == 'PREPARING'
    orders = client.get(dispatch_path, headers=staff_headers).json()
    assert {item['id']: item['status'] for item in orders} == {str(order.id): 'COMPLETED', new_order['id']: 'DRAFT'}

    cancelled_id = new_order['id']
    cancel = client.post(f'/api/v1/work-orders/{cancelled_id}/cancel',
                         json={'expected_version': new_order['version'], 'reason': 'Điều phối lại ca kỹ thuật.'},
                         headers=lead_headers)
    assert cancel.status_code == 200, cancel.text
    needs_dispatch = client.get(detail, headers=resident_headers).json()
    assert needs_dispatch['status'] == 'IN_PROGRESS'
    assert needs_dispatch['resident_recheck']['state'] == 'REDISPATCH'
    assert needs_dispatch['resident_result'] is None and needs_dispatch['resolved_at'] is None
    assert client.get(queue, headers=staff_headers).json()['items'][0]['status'] == 'RECHECK_REDISPATCH'
    replacement = {**payload, 'replaces_work_order_id': cancelled_id}
    replacement_headers = _headers(case, 'cskh', 'replacement-recheck-01')
    response = client.post(dispatch_path, json=replacement, headers=replacement_headers)
    assert response.status_code == 201, response.text
    new_order = response.json()
    assert new_order['id'] != cancelled_id
    assert new_order['resident_recheck_photo_id'] == recheck['photo_id']
    assert client.get(queue, headers=staff_headers).json()['total'] == 0
    assert client.post(dispatch_path, json=replacement, headers=replacement_headers).json()['id'] == new_order['id']
    assert client.get(f'/api/v1/work-orders/{cancelled_id}', headers=lead_headers).json()['status'] == 'CANCELLED'

    with case['database'].get_session() as session:
        inspection = session.get(WorkOrder, UUID(new_order['id']))
        inspection.status = 'IN_PROGRESS'
        session.commit()
    assert client.get(detail, headers=resident_headers).json()['technical_stage'] == 'PROCESSING'
    with case['database'].get_session() as session:
        inspection = session.get(WorkOrder, UUID(new_order['id']))
        inspection.status = 'WAITING_ACCEPTANCE'
        session.commit()
    accepted = client.post(f"/api/v1/work-orders/{new_order['id']}/accept",
                           json={'mode': 'TECHNICAL', 'expected_version': new_order['version']}, headers=lead_headers)
    assert accepted.status_code == 200, accepted.text
    resolved = client.get(detail, headers=resident_headers).json()
    assert resolved['status'] == 'RESOLVED'
    empty_result = client.post(close_path, json={'expected_version': resolved['version']}, headers=staff_headers)
    assert empty_result.status_code == 422 and empty_result.json()['error']['code'] == 'ERR-RECHECK-RESULT'
    assert client.post(messages, json={'action': 'CONFIRM', 'expected_version': resolved['version'], 'reason': 'Tôi xác nhận.'},
                       headers=_headers(case, 'resident', 'resident-premature-confirm')).status_code == 409
    updated_result = 'Đã kiểm tra lại và siết mối nối.'
    finished = client.post(close_path, json={'expected_version': resolved['version'], 'resident_result': updated_result},
                           headers=staff_headers)
    assert finished.status_code == 200, finished.text
    result_after_recheck = client.get(detail, headers=resident_headers).json()
    assert result_after_recheck['resident_result']['summary'] == updated_result
    assert result_after_recheck['previous_results'][0]['summary'] == close_data['resident_result']
    assert client.post(messages, json={'action': 'COMPLAINT', 'expected_version': result_after_recheck['version'],
        'reason': 'Tôi cần phản ánh về cách tiếp nhận.'}, headers=_headers(case, 'resident', 'resident-complaint-01')).status_code == 200
    complaint = client.get(staff_detail, headers=staff_headers).json()
    assert complaint['status'] == 'CLOSED' and complaint['complaint_open']
    complaints = client.get('/api/v1/staff/overview/queues/request_complaint?role=cskh', headers=staff_headers)
    assert complaints.status_code == 200 and complaints.json()['items'][0]['target_id'] == identifier
    assert client.post(messages, json={'action': 'RESOLVE_COMPLAINT', 'expected_version': complaint['version'],
        'reason': 'Đã xác minh và phản hồi về cách tiếp nhận.'}, headers=_headers(case, 'cskh', 'staff-complaint-01')).status_code == 200
    assert client.get(detail, headers=resident_headers).json()['resident_result']['summary'] == updated_result


def test_resident_scope_is_rechecked_after_relationship_revocation(resident_request_case):
    case = resident_request_case
    request_id = case["client"].get("/api/v1/resident/service-requests", headers=_headers(case, "resident")).json()["items"][0]["id"]
    with case["database"].get_session() as session:
        account, person = case["residents"]["revoked"]
        relationship = session.scalar(select(UnitPersonRelationship).where(
            UnitPersonRelationship.person_id == person.id,
            UnitPersonRelationship.unit_id == case["unit"].id,
        ))
        assert relationship is not None
        session.delete(relationship)
        session.commit()
    _scope_error(case["client"].get(
        f"/api/v1/resident/service-requests/{request_id}", headers=_headers(case, "revoked"),
    ))

    forged = mint_session_token(
        case["database"], case["residents"]["resident"][0].id, case["settings"].auth_secret(),
        claims={"tenant_id": str(uuid4()), "roles": ["admin", "resident"],
                "active_site_id": str(case["other_site"].id)},
    )
    _scope_error(case["client"].get(
        f"/api/v1/resident/service-requests/{request_id}",
        headers={"Authorization": "Bearer " + forged},
    ))
