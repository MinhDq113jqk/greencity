import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from io import BytesIO
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
from threading import Thread
from time import monotonic, sleep
from urllib.parse import quote
from uuid import uuid4

from fastapi.staticfiles import StaticFiles
from fastapi.testclient import TestClient
from PIL import Image
import pytest
from sqlalchemy import func, select, update
import uvicorn

from app.core.config import Settings
from app.core.database import Database
from app.core.security import hash_password
from app.main import create_app
from app.models.account import Account, AccountRole
from app.models.building import Building
from app.models.person import Person, UnitPersonRelationship
from app.models.platform import Attachment, AuditEvent
from app.models.service import ServiceCategory, ServiceRequest
from app.models.site import Site
from app.models.support_call import SupportCall
from app.models.support_chat import SupportChatDuty
from app.models.tenant import Tenant
from app.models.unit import Unit
from auth_test_support import mint_session_token


pytestmark = [pytest.mark.integration, pytest.mark.skipif(
    os.getenv("GREENCITY_ISOLATED_SECURITY_TESTS") != "1",
    reason="Run the disposable PostgreSQL test runner",
)]
BASE = "/api/v1/support-chat"
AUDIO_SDP = "v=0\r\nm=audio 9 UDP/TLS/RTP/SAVPF 111\r\na=fingerprint:sha-256 00:11\r\n"


@pytest.fixture
def support_case(tmp_path):
    settings = Settings(support_calls_enabled=True, private_storage_path=tmp_path / "private-storage")
    assert settings.app_env == "test"
    assert settings.sqlalchemy_url().host == "127.0.0.1"
    database = Database(settings)
    password = secrets.token_urlsafe(25)
    hashed_password = hash_password(password)
    suffix = uuid4().hex[:8]
    with database.get_session() as session:
        tenant = Tenant(name=f"Support chat {suffix}")
        session.add(tenant)
        session.flush()
        site = Site(tenant_id=tenant.id, code=f"SUP-{suffix}", name="Khu kiểm thử", address="Giả lập")
        session.add(site)
        session.flush()
        buildings = {code: Building(site_id=site.id, code=code, name=f"Tòa {code}") for code in ("A", "B")}
        session.add_all(buildings.values())
        session.flush()
        accounts = {}
        units = {}
        for name, building_code in (
            ("resident_a", "A"), ("resident_a2", "A"), ("resident_b", "B"),
            ("staff_a", "A"), ("staff_a2", "A"), ("staff_b", "B"),
        ):
            building = buildings[building_code]
            is_resident = name.startswith("resident")
            person = Person(
                tenant_id=tenant.id, full_name=f"Tài khoản thử {name}",
                phone_masked="***", email_masked=f"{name}@example.invalid",
            ) if is_resident else None
            if person is not None:
                unit = Unit(building_id=building.id, unit_number=name.upper(), floor=1,
                            area_m2=60, status="occupied")
                session.add_all((unit, person))
                session.flush()
                session.add(UnitPersonRelationship(
                    tenant_id=tenant.id, site_id=site.id, unit_id=unit.id, person_id=person.id,
                    relationship_type="owner", valid_from=date.today() - timedelta(days=1),
                ))
                units[name] = str(unit.id)
            account = Account(
                tenant_id=tenant.id, username=f"{name}_{suffix}", full_name=f"Tài khoản thử {name}",
                hashed_password=hashed_password, person_id=person.id if person is not None else None,
            )
            session.add(account)
            session.flush()
            session.add(AccountRole(
                account_id=account.id, role="resident" if is_resident else "cskh",
                site_id=site.id, building_id=building.id,
            ))
            accounts[name] = (account.id, account.username)
        for sup_name, b_code in (("director_a", "A"), ("director_b", "B"), ("director_site", None)):
            sup_acc = Account(
                tenant_id=tenant.id, username=f"{sup_name}_{suffix}", full_name=f"Quản lý {sup_name}",
                hashed_password=hashed_password, person_id=None,
            )
            session.add(sup_acc)
            session.flush()
            session.add(AccountRole(
                account_id=sup_acc.id, role="director",
                site_id=site.id, building_id=buildings[b_code].id if b_code else None,
            ))
            accounts[sup_name] = (sup_acc.id, sup_acc.username)
        tech_acc = Account(
            tenant_id=tenant.id, username=f"tech_a_{suffix}", full_name="Kỹ thuật viên A",
            hashed_password=hashed_password, person_id=None,
        )
        session.add(tech_acc)
        session.flush()
        session.add(AccountRole(
            account_id=tech_acc.id, role="technician",
            site_id=site.id, building_id=buildings["A"].id,
        ))
        accounts["tech_a"] = (tech_acc.id, tech_acc.username)
        category = ServiceCategory(
            tenant_id=tenant.id, site_id=site.id, building_id=None,
            code=f"TECH-{suffix[:4].upper()}", name="Kỹ thuật điện nước",
            sla_minutes=240, is_active=True,
        )
        session.add(category)
        session.flush()
        site_id = str(site.id)
        tenant_id = tenant.id
        session.commit()
    try:
        yield settings, database, tenant_id, site_id, accounts, units, password
    finally:
        database.engine.dispose()


@pytest.fixture
def support_api(support_case):
    settings, database, tenant_id, site_id, accounts, units, _ = support_case
    headers = {
        name: {"Authorization": f"Bearer {mint_session_token(database, account_id, settings.auth_secret(), claims={'active_site_id': site_id})}"}
        for name, (account_id, _) in accounts.items()
    }
    with TestClient(create_app(settings=settings, database=database)) as client:
        yield client, headers, units, database, tenant_id, accounts


def message(text):
    return {"client_message_id": str(uuid4()), "body": text}


def send_first(client, headers, unit, text):
    values = {**message(text), "unit_id": unit}
    response = client.post(f"{BASE}/resident/messages", headers=headers, json=values)
    assert response.status_code == 200
    return response.json()["chat_id"], values


def test_migration_0048_reversible_and_zero_schema_drift():
    backend_root = Path(__file__).resolve().parents[1]
    for args in (
        ["check"],
        ["downgrade", "0046"],
        ["upgrade", "head"],
        ["check"],
    ):
        proc = subprocess.run(
            [sys.executable, "-m", "scripts.migrate", *args],
            cwd=backend_root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        assert proc.returncode == 0, f"migrate {args} failed: {proc.stdout}\n{proc.stderr}"


def test_first_message_waits_for_staff_then_replies_and_retains_history(support_api):
    client, actors, units, database, tenant_id, _ = support_api
    resident = actors["resident_a"]
    staff = actors["staff_a"]
    unit = units["resident_a"]
    chat_id, initial = send_first(client, resident, unit, "Tôi cần hướng dẫn xem hóa đơn.")
    resident_messages = f"{BASE}/resident/conversations/{chat_id}/messages"
    staff_messages = f"{BASE}/staff/conversations/{chat_id}/messages"
    assert client.get(f"{BASE}/resident/{unit}", headers=resident).json()["chats"][0]["status"] == "queued"
    assert client.get(staff_messages, headers=staff).status_code == 404
    assert client.get(resident_messages, headers=actors["resident_a2"]).status_code == 404
    assert client.post(f"{BASE}/staff/claim", headers=staff).status_code == 409
    assert client.post(f"{BASE}/staff/duty/start", headers=actors["staff_b"]).status_code == 200
    assert client.get(f"{BASE}/staff/inbox", headers=actors["staff_b"]).json()["waiting"] == 0
    assert client.post(f"{BASE}/staff/claim", headers=actors["staff_b"]).json()["chat_id"] is None
    assert client.post(f"{BASE}/staff/duty/start", headers=staff).json()["on_duty"] is True
    assert client.post(f"{BASE}/staff/claim", headers=staff).json()["chat_id"] == chat_id
    assert client.get(f"{BASE}/resident/{unit}", headers=resident).json()["chats"][0]["status"] == "assigned"
    reply = message("Bạn mở Công nợ và hóa đơn.")
    assert client.post(staff_messages, headers=staff, json=reply).json()["sequence"] == 2
    assert client.post(staff_messages, headers=staff, json=reply).json()["sequence"] == 2
    assert client.post(f"{BASE}/resident/messages", headers=resident, json=initial).json()["chat_id"] == chat_id
    history = client.get(resident_messages, headers=resident).json()["items"]
    assert [(row["sender"], row["body"]) for row in history] == [
        ("resident", initial["body"]), ("staff", reply["body"]),
    ]
    assert client.post(f"{BASE}/staff/conversations/{chat_id}/close", headers=staff).status_code == 200
    assert client.post(staff_messages, headers=staff, json=message("Thử gửi khi đã kết thúc.")).status_code == 409
    assert client.get(f"{BASE}/resident/{unit}", headers=resident).json()["chats"][0]["status"] == "closed"
    assert client.get(resident_messages, headers=resident).json()["items"] == history
    next_chat, _ = send_first(client, resident, unit, "Tôi có câu hỏi khác.")
    assert next_chat != chat_id
    assert client.post(f"{BASE}/resident/messages", headers=resident, json=initial).json()["chat_id"] == chat_id
    with database.get_session() as session:
        request_count = session.scalar(select(func.count()).select_from(ServiceRequest).where(ServiceRequest.tenant_id == tenant_id))
        assert request_count == 0


def test_fifo_single_claim_and_expired_shift_returns_chat_to_queue(support_api):
    client, actors, units, database, _, accounts = support_api
    first, _ = send_first(client, actors["resident_a"], units["resident_a"], "Tin vào hàng trước.")
    for name in ("staff_a", "staff_a2"):
        assert client.post(f"{BASE}/staff/duty/start", headers=actors[name]).status_code == 200
    with ThreadPoolExecutor(max_workers=2) as pool:
        claims = list(pool.map(
            lambda name: client.post(f"{BASE}/staff/claim", headers=actors[name]).json()["chat_id"],
            ("staff_a", "staff_a2"),
        ))
    assert claims.count(first) == claims.count(None) == 1
    winner = "staff_a" if claims[0] == first else "staff_a2"
    colleague = "staff_a2" if winner == "staff_a" else "staff_a"
    second, _ = send_first(client, actors["resident_a2"], units["resident_a2"], "Tin vào hàng sau.")
    with database.get_session() as session:
        session.execute(update(SupportChatDuty).where(SupportChatDuty.account_id == accounts[winner][0])
                        .values(available_until=datetime.now(UTC) - timedelta(seconds=1)))
        session.commit()
    assert client.get(f"{BASE}/resident/{units['resident_a']}", headers=actors["resident_a"]).json()["chats"][0]["status"] == "queued"
    assert client.post(f"{BASE}/staff/duty/heartbeat", headers=actors[winner]).json()["on_duty"] is False
    assert client.post(f"{BASE}/staff/claim", headers=actors[colleague]).json()["chat_id"] == first
    assert client.get(f"{BASE}/staff/conversations/{first}/messages", headers=actors[winner]).status_code == 404
    assert client.post(f"{BASE}/staff/claim", headers=actors[colleague]).json()["chat_id"] == second
    assert client.post(f"{BASE}/staff/claim", headers=actors[colleague]).status_code == 409
    assert client.post(f"{BASE}/staff/duty/stop", headers=actors[colleague]).json()["on_duty"] is False
    assert client.get(f"{BASE}/staff/inbox", headers=actors[colleague]).json()["waiting"] == 2


def test_voice_call_scopes_acceptance_signals_and_shift_release(support_api):
    client, actors, units, database, _, _ = support_api
    resident, staff = actors["resident_a"], actors["staff_a"]
    chat_id, _ = send_first(client, resident, units["resident_a"], "Cần gọi tư vấn.")
    resident_call = f"{BASE}/resident/conversations/{chat_id}/call"
    staff_call = f"{BASE}/staff/conversations/{chat_id}/call"
    invite = {"call_id": str(uuid4()), "sdp": AUDIO_SDP}
    assert client.post(resident_call, headers=resident, json=invite).status_code == 409
    assert client.post(f"{BASE}/staff/duty/start", headers=staff).status_code == 200
    assert client.post(f"{BASE}/staff/claim", headers=staff).json()["chat_id"] == chat_id
    assert client.get(staff_call, headers=actors["staff_a2"]).status_code == 404
    assert client.get(f"{staff_call}/ice", headers=actors["staff_b"]).status_code == 404
    assert client.get(resident_call, headers=actors["resident_a2"]).status_code == 404
    invalid = {**invite, "sdp": AUDIO_SDP.replace("m=audio", "m=video")}
    assert client.post(resident_call, headers=resident, json=invalid).status_code == 422
    opened = client.post(resident_call, headers=resident, json=invite).json()["call"]
    assert (opened["state"], opened["offer"]) == ("ringing", None)
    assert client.post(resident_call, headers=resident, json=invite).json()["call"]["id"] == invite["call_id"]
    assert client.get(staff_call, headers=staff).json()["call"]["offer"] == AUDIO_SDP
    assert client.get(f"{BASE}/staff/inbox", headers=staff).json()["chats"][0]["incoming_call"] is True
    assert client.post(staff_call, headers=staff, json={"call_id": str(uuid4()), "sdp": AUDIO_SDP}).status_code == 409
    resident_action = f"{resident_call}/{invite['call_id']}/actions"
    staff_action = f"{staff_call}/{invite['call_id']}/actions"
    assert client.post(resident_action, headers=resident, json={"action": "accept", "sdp": AUDIO_SDP}).status_code == 409
    accepted = client.post(staff_action, headers=staff, json={"action": "accept", "sdp": AUDIO_SDP}).json()["call"]
    assert (accepted["state"], accepted["offer"], accepted["answer"]) == ("accepted", None, None)
    assert client.get(resident_call, headers=resident).json()["call"]["answer"] == AUDIO_SDP
    assert client.post(resident_action, headers=resident, json={"action": "heartbeat"}).json()["call"]["answer"] is None
    assert client.post(f"{BASE}/staff/duty/stop", headers=staff).status_code == 200
    ended = client.get(resident_call, headers=resident).json()
    assert ended["available"] is False
    assert ended["call"]["reason"] == "interrupted"
    with database.get_session() as session:
        call = session.scalar(select(SupportCall).where(SupportCall.chat_id == chat_id))
        assert call.offer is None and call.answer is None and call.ended_at is not None
    reply = client.post(f"{BASE}/resident/messages", headers=resident, json={
        **message("Tôi nhắn tiếp."), "chat_id": chat_id, "unit_id": units["resident_a"],
    })
    assert reply.status_code == 200


def test_voice_relay_issues_temporary_credentials_only_after_claim(support_api, monkeypatch):
    client, actors, units, _, _, _ = support_api
    resident, staff = actors["resident_a"], actors["staff_a"]
    secret = secrets.token_urlsafe(32)
    settings = Settings(support_calls_enabled=True, support_call_turn_host="voice.example.invalid",
                        support_call_turn_secret=secret)
    monkeypatch.setattr(client.app.state, "settings", settings)
    chat, _ = send_first(client, resident, units["resident_a"], "Kiểm tra kết nối thoại.")
    path = f"{BASE}/resident/conversations/{chat}/call/ice"
    assert client.get(path, headers=resident).status_code == 409
    assert client.post(f"{BASE}/staff/duty/start", headers=staff).status_code == 200
    assert client.post(f"{BASE}/staff/claim", headers=staff).json()["chat_id"] == chat
    response = client.get(path, headers=resident)
    assert response.status_code == 200 and secret not in response.text
    stun, relay = response.json()["ice_servers"]
    assert stun == {"urls": settings.support_call_stun_urls}
    assert relay["urls"] == settings.support_call_turn_urls
    assert relay["credential"] and int(relay["username"].split(":")[0]) > datetime.now(UTC).timestamp()
    assert client.get(path, headers=actors["resident_b"]).status_code == 404
    assert client.post(f"{BASE}/staff/duty/stop", headers=staff).status_code == 200
    assert client.get(path, headers=resident).status_code == 409


def test_retried_heartbeat_only_renews_sender_and_cannot_revive_expired_peer(support_api):
    client, actors, units, database, _, _ = support_api
    resident, staff = actors["resident_a"], actors["staff_a"]
    chat, _ = send_first(client, resident, units["resident_a"], "Kiểm tra khôi phục cuộc gọi.")
    assert client.post(f"{BASE}/staff/duty/start", headers=staff).status_code == 200
    assert client.post(f"{BASE}/staff/claim", headers=staff).json()["chat_id"] == chat
    path = f"{BASE}/resident/conversations/{chat}/call"
    peer = f"{BASE}/staff/conversations/{chat}/call"
    call_id = uuid4()
    assert client.post(path, headers=resident, json={"call_id": str(call_id), "sdp": AUDIO_SDP}).status_code == 200
    accepted = client.post(f"{peer}/{call_id}/actions", headers=staff, json={"action": "accept", "sdp": AUDIO_SDP})
    assert accepted.json()["call"]["state"] == "accepted"
    now = datetime.now(UTC)
    peer_deadline = now + timedelta(seconds=25)
    with database.get_session() as session:
        session.execute(update(SupportCall).where(SupportCall.id == call_id).values(
            resident_until=now + timedelta(seconds=12), staff_until=peer_deadline,
        ))
        session.commit()
    endpoint = f"{path}/{call_id}/actions"
    heartbeat = {"action": "heartbeat"}
    assert client.post(endpoint, headers=actors["resident_a2"], json=heartbeat).status_code == 404
    for _ in range(2):
        renewed = client.post(endpoint, headers=resident, json=heartbeat).json()["call"]
        assert renewed["state"] == "accepted" and renewed["id"] == str(call_id)
    with database.get_session() as session:
        call = session.get(SupportCall, call_id)
        assert call.resident_until >= now + timedelta(seconds=42)
        assert call.staff_until == peer_deadline
        call.staff_until = datetime.now(UTC)
        session.commit()
    for _ in range(2):
        ended = client.post(endpoint, headers=resident, json=heartbeat).json()["call"]
        assert ended["state"] == "ended" and ended["reason"] == "interrupted"
    messages = client.get(f"{BASE}/staff/conversations/{chat}/messages", headers=staff).json()["items"]
    assert sum(item["message_kind"] == "call_event" for item in messages) == 1


def test_voice_call_delayed_cleanup_uses_first_expired_lease(support_api):
    client, actors, units, database, _, _ = support_api
    resident, staff = actors["resident_a"], actors["staff_a"]
    chat, _ = send_first(client, resident, units["resident_a"], "Kiểm tra cuộc gọi bị ngắt.")
    assert client.post(f"{BASE}/staff/duty/start", headers=staff).status_code == 200
    assert client.post(f"{BASE}/staff/claim", headers=staff).json()["chat_id"] == chat
    path = f"{BASE}/resident/conversations/{chat}/call"
    peer = f"{BASE}/staff/conversations/{chat}/call"
    call_id = str(uuid4())
    invite = {"call_id": call_id, "sdp": AUDIO_SDP}
    assert client.post(path, headers=resident, json=invite).status_code == 200
    accepted = client.post(f"{peer}/{call_id}/actions", headers=staff, json={"action": "accept", "sdp": AUDIO_SDP})
    assert accepted.json()["call"]["state"] == "accepted"
    start = datetime.now(UTC) - timedelta(minutes=10)
    cutoff = start + timedelta(seconds=42)
    with database.get_session() as session:
        session.execute(update(SupportCall).where(SupportCall.id == call_id).values(
            created_at=start - timedelta(seconds=2), accepted_at=start, resident_until=cutoff,
            staff_until=start + timedelta(seconds=60), expires_at=start + timedelta(minutes=50),
        ))
        session.commit()
    for url, headers in ((path, resident), (peer, staff)):
        ended = client.get(url, headers=headers).json()["call"]
        assert ended["reason"] == "interrupted" and ended["duration_seconds"] == 42
    with database.get_session() as session:
        assert session.scalar(select(SupportCall.ended_at).where(SupportCall.id == call_id)) == cutoff
    messages = client.get(f"{BASE}/staff/conversations/{chat}/messages", headers=staff).json()["items"]
    assert [item["body"] for item in messages if item["message_kind"] == "call_event"] == [
        "Cuộc gọi thoại bị gián đoạn (00:42).",
    ]


def test_voice_call_decline_and_expired_invitation(support_api):
    client, actors, units, database, _, _ = support_api
    resident, staff = actors["resident_a"], actors["staff_a"]
    chat_id, _ = send_first(client, resident, units["resident_a"], "Thử lời mời gọi.")
    assert client.post(f"{BASE}/staff/duty/start", headers=staff).status_code == 200
    assert client.post(f"{BASE}/staff/claim", headers=staff).json()["chat_id"] == chat_id
    resident_call = f"{BASE}/resident/conversations/{chat_id}/call"
    staff_call = f"{BASE}/staff/conversations/{chat_id}/call"
    first_id = str(uuid4())
    assert client.post(staff_call, headers=staff, json={"call_id": first_id, "sdp": AUDIO_SDP}).status_code == 200
    declined = client.post(f"{resident_call}/{first_id}/actions", headers=resident, json={"action": "decline"})
    assert declined.json()["call"]["reason"] == "declined"
    second_id = str(uuid4())
    assert client.post(resident_call, headers=resident, json={"call_id": second_id, "sdp": AUDIO_SDP}).status_code == 200
    with database.get_session() as session:
        session.execute(update(SupportCall).where(SupportCall.id == second_id)
                        .values(expires_at=datetime.now(UTC) - timedelta(seconds=1)))
        session.commit()
    expired = client.get(staff_call, headers=staff).json()["call"]
    assert (expired["state"], expired["reason"], expired["offer"]) == ("ended", "missed", None)
    with database.get_session() as session:
        persisted = session.scalar(select(SupportCall).where(SupportCall.id == second_id))
        assert persisted.ended_at is not None and persisted.end_reason == "missed" and persisted.offer is None
    timeline = client.get(f"{BASE}/staff/conversations/{chat_id}/messages", headers=staff).json()["items"]
    call_events = [item for item in timeline if item["message_kind"] == "call_event"]
    assert [item["body"] for item in call_events] == [
        "Lời mời gọi thoại đã bị từ chối.",
        "Cuộc gọi thoại nhỡ.",
    ]
    next_id = str(uuid4())
    assert client.post(staff_call, headers=staff, json={"call_id": next_id, "sdp": AUDIO_SDP}).status_code == 200


def test_inbox_enrichment_read_receipts_incremental_after_and_handover_identity(support_api):
    client, actors, units, _, _, _ = support_api
    resident = actors["resident_a"]
    staff_1 = actors["staff_a"]
    staff_2 = actors["staff_a2"]
    unit = units["resident_a"]

    chat_id, _ = send_first(client, resident, unit, "Cần kiểm tra tiền nước tháng này.")
    res_inbox = client.get(f"{BASE}/resident/{unit}", headers=resident).json()
    assert res_inbox["staff_on_duty_count"] == 0
    assert res_inbox["has_staff_on_duty"] is False
    assert res_inbox["unread_total"] == 0
    assert res_inbox["chats"][0]["queue_position"] == 1
    assert res_inbox["chats"][0]["building_code"] == "A"

    assert client.post(f"{BASE}/staff/duty/start", headers=staff_1).status_code == 200
    res_inbox_online = client.get(f"{BASE}/resident/{unit}", headers=resident).json()
    assert res_inbox_online["staff_on_duty_count"] == 1
    assert res_inbox_online["has_staff_on_duty"] is True

    assert client.post(f"{BASE}/staff/claim", headers=staff_1).json()["chat_id"] == chat_id
    staff_inbox = client.get(f"{BASE}/staff/inbox", headers=staff_1, params={"status": "open", "q": "RESIDENT_A"}).json()
    assert staff_inbox["active_assigned_count"] == 1
    assert staff_inbox["unread_total"] == 1
    summary = staff_inbox["chats"][0]
    assert summary["resident_name"] == "Tài khoản thử resident_a"
    assert summary["building_code"] == "A"
    assert summary["unread_count"] == 1
    assert summary["last_message_preview"] == "Cần kiểm tra tiền nước tháng này."

    read_res = client.post(f"{BASE}/staff/conversations/{chat_id}/read", headers=staff_1).json()
    assert read_res["unread_count"] == 0
    assert client.get(f"{BASE}/staff/inbox", headers=staff_1).json()["unread_total"] == 0

    staff_reply = message("Em đang kiểm tra chỉ số công tơ giúp anh.")
    assert client.post(f"{BASE}/staff/conversations/{chat_id}/messages", headers=staff_1, json=staff_reply).status_code == 200

    res_after_reply = client.get(f"{BASE}/resident/{unit}", headers=resident).json()
    assert res_after_reply["unread_total"] == 1
    assert res_after_reply["chats"][0]["assigned_staff_name"] == "Tài khoản thử staff_a"

    assert client.get(
        f"{BASE}/resident/conversations/{chat_id}/messages",
        headers=resident,
        params={"before": 2, "after": 0},
    ).status_code == 422

    incremental = client.get(
        f"{BASE}/resident/conversations/{chat_id}/messages",
        headers=resident,
        params={"after": 1},
    ).json()
    assert [row["sequence"] for row in incremental["items"]] == [2]
    assert incremental["items"][0]["sender_name"] == "Tài khoản thử staff_a"
    assert incremental["items"][0]["is_own"] is False

    assert client.post(f"{BASE}/resident/conversations/{chat_id}/read", headers=resident).json()["unread_count"] == 0
    assert client.get(f"{BASE}/resident/{unit}", headers=resident).json()["unread_total"] == 0

    assert client.post(
        f"{BASE}/staff/conversations/{chat_id}/release",
        headers=staff_1,
        json={"reason": "Chuyển ca bàn giao"},
    ).status_code == 200
    assert client.post(f"{BASE}/staff/duty/start", headers=staff_2).status_code == 200
    assert client.post(f"{BASE}/staff/claim", headers=staff_2).json()["chat_id"] == chat_id
    colleague_view = client.get(f"{BASE}/staff/conversations/{chat_id}/messages", headers=staff_2).json()["items"]
    staff_1_msg = next(item for item in colleague_view if item["sequence"] == 2)
    assert staff_1_msg["sender"] == "staff"
    assert staff_1_msg["sender_name"] == "Tài khoản thử staff_a"
    assert staff_1_msg["is_own"] is False
    system_msg = next(item for item in colleague_view if item["message_kind"] == "system")
    assert "hàng chờ" in system_msg["body"]


def test_release_preserves_other_chat_claim_idempotency_post_auth_and_audit(support_api):
    client, actors, units, database, tenant_id, accounts = support_api
    staff_1 = actors["staff_a"]
    staff_2 = actors["staff_a2"]
    chat_1, _ = send_first(client, actors["resident_a"], units["resident_a"], "Hỗ trợ căn A1.")
    chat_2, _ = send_first(client, actors["resident_a2"], units["resident_a2"], "Hỗ trợ căn A2.")

    assert client.post(f"{BASE}/staff/duty/start", headers=staff_1).status_code == 200
    assert client.post(f"{BASE}/staff/claim", headers=staff_1).json()["chat_id"] == chat_1
    assert client.post(f"{BASE}/staff/claim", headers=staff_1).json()["chat_id"] == chat_2

    call_id = str(uuid4())
    assert client.post(
        f"{BASE}/staff/conversations/{chat_1}/call",
        headers=staff_1,
        json={"call_id": call_id, "sdp": AUDIO_SDP},
    ).status_code == 200

    released = client.post(f"{BASE}/staff/conversations/{chat_1}/release", headers=staff_1).json()
    assert released == {"chat_id": chat_1, "status": "queued"}
    inbox_1 = client.get(f"{BASE}/staff/inbox", headers=staff_1, params={"status": "open"}).json()
    assert [c["id"] for c in inbox_1["chats"]] == [chat_2]

    with database.get_session() as session:
        call_row = session.get(SupportCall, call_id)
        assert call_row.ended_at is not None and call_row.end_reason == "interrupted" and call_row.offer is None

    assert client.post(f"{BASE}/staff/duty/start", headers=staff_2).status_code == 200
    idem_headers = {**staff_2, "Idempotency-Key": f"claim-key-{uuid4().hex[:12]}"}
    first_claim = client.post(f"{BASE}/staff/claim", headers=idem_headers)
    assert first_claim.status_code == 200 and first_claim.json()["chat_id"] == chat_1
    replay_claim = client.post(f"{BASE}/staff/claim", headers=idem_headers)
    assert replay_claim.status_code == 200 and replay_claim.json()["chat_id"] == chat_1

    assert client.post(f"{BASE}/staff/conversations/{chat_1}/close", headers=staff_2).status_code == 200
    unit_history = client.get(
        f"{BASE}/staff/inbox",
        headers=staff_1,
        params={"scope": "unit", "unit_id": units["resident_a"]},
    )
    assert unit_history.status_code == 200
    assert [c["id"] for c in unit_history.json()["chats"]] == [chat_1]
    assert client.get(f"{BASE}/staff/conversations/{chat_1}/messages", headers=staff_1).status_code == 200
    assert client.get(
        f"{BASE}/staff/inbox",
        headers=actors["staff_b"],
        params={"scope": "unit", "unit_id": units["resident_a"]},
    ).status_code == 404

    with database.get_session() as session:
        session.query(AccountRole).filter(AccountRole.account_id == accounts["staff_a2"][0]).delete()
        session.commit()
    assert client.post(f"{BASE}/staff/claim", headers=idem_headers).status_code in (403, 404)

    with database.get_session() as session:
        event_types = set(session.scalars(
            select(AuditEvent.event_type).where(AuditEvent.tenant_id == tenant_id)
        ).all())
    assert {
        "SupportDutyStarted",
        "SupportChatClaimed",
        "SupportCallStarted",
        "SupportChatReleased",
        "SupportChatClosed",
    }.issubset(event_types)


def test_director_supervision_scope_and_message_rate_limit(support_api):
    client, actors, units, _, _, _ = support_api
    chat_a, first_payload = send_first(client, actors["resident_a"], units["resident_a"], "Phản ánh tòa A.")
    chat_b, _ = send_first(client, actors["resident_b"], units["resident_b"], "Phản ánh tòa B.")

    assert client.get(f"{BASE}/staff/inbox", headers=actors["staff_a"], params={"scope": "supervision"}).status_code == 403

    dir_a_inbox = client.get(f"{BASE}/staff/inbox", headers=actors["director_a"]).json()
    assert dir_a_inbox["is_supervisor"] is True
    assert dir_a_inbox["can_handle_chats"] is False
    assert [c["id"] for c in dir_a_inbox["chats"]] == [chat_a]
    assert client.get(f"{BASE}/staff/conversations/{chat_a}/messages", headers=actors["director_a"]).status_code == 200
    assert client.get(f"{BASE}/staff/conversations/{chat_b}/messages", headers=actors["director_a"]).status_code == 404
    assert client.post(f"{BASE}/staff/duty/start", headers=actors["director_a"]).status_code == 403
    assert client.post(f"{BASE}/staff/claim", headers=actors["director_a"]).status_code == 403
    assert client.post(f"{BASE}/staff/conversations/{chat_a}/close", headers=actors["director_a"]).status_code == 403

    assert client.post(f"{BASE}/staff/conversations/{chat_a}/read", headers=actors["director_a"]).status_code == 200
    assert client.post(f"{BASE}/staff/duty/start", headers=actors["staff_a"]).status_code == 200
    assert client.post(f"{BASE}/staff/claim", headers=actors["staff_a"]).json()["chat_id"] == chat_a
    assert client.get(f"{BASE}/staff/inbox", headers=actors["staff_a"]).json()["chats"][0]["unread_count"] == 1

    dir_site_ids = {c["id"] for c in client.get(f"{BASE}/staff/inbox", headers=actors["director_site"]).json()["chats"]}
    assert {chat_a, chat_b}.issubset(dir_site_ids)

    for idx in range(19):
        resp = client.post(
            f"{BASE}/resident/messages",
            headers=actors["resident_a"],
            json={**message(f"Tin nhắn nhanh {idx}"), "unit_id": units["resident_a"], "chat_id": chat_a},
        )
        assert resp.status_code == 200
    retry_resp = client.post(f"{BASE}/resident/messages", headers=actors["resident_a"], json=first_payload)
    assert retry_resp.status_code == 200
    throttled = client.post(
        f"{BASE}/resident/messages",
        headers=actors["resident_a"],
        json={**message("Vượt ngưỡng tần suất"), "unit_id": units["resident_a"], "chat_id": chat_a},
    )
    assert throttled.status_code == 429
    assert throttled.json()["error"]["code"] == "ERR-SUPPORT-RATE-LIMIT"
    assert int(throttled.headers["Retry-After"]) >= 1


def test_concurrent_call_heartbeats_reads_and_messages_across_conversations(support_api):
    client, actors, units, _, _, _ = support_api
    chat_a, _ = send_first(client, actors["resident_a"], units["resident_a"], "Cuộc gọi đồng thời A.")
    chat_b, _ = send_first(client, actors["resident_b"], units["resident_b"], "Cuộc gọi đồng thời B.")

    assert client.post(f"{BASE}/staff/duty/start", headers=actors["staff_a"]).status_code == 200
    assert client.post(f"{BASE}/staff/duty/start", headers=actors["staff_b"]).status_code == 200
    assert client.post(f"{BASE}/staff/claim", headers=actors["staff_a"]).json()["chat_id"] == chat_a
    assert client.post(f"{BASE}/staff/claim", headers=actors["staff_b"]).json()["chat_id"] == chat_b

    call_a = str(uuid4())
    call_b = str(uuid4())
    assert client.post(
        f"{BASE}/resident/conversations/{chat_a}/call",
        headers=actors["resident_a"],
        json={"call_id": call_a, "sdp": AUDIO_SDP},
    ).status_code == 200
    assert client.post(
        f"{BASE}/resident/conversations/{chat_b}/call",
        headers=actors["resident_b"],
        json={"call_id": call_b, "sdp": AUDIO_SDP},
    ).status_code == 200
    assert client.post(
        f"{BASE}/staff/conversations/{chat_a}/call/{call_a}/actions",
        headers=actors["staff_a"],
        json={"action": "accept", "sdp": AUDIO_SDP},
    ).status_code == 200
    assert client.post(
        f"{BASE}/staff/conversations/{chat_b}/call/{call_b}/actions",
        headers=actors["staff_b"],
        json={"action": "accept", "sdp": AUDIO_SDP},
    ).status_code == 200

    tasks = [
        lambda: client.post(
            f"{BASE}/resident/conversations/{chat_a}/call/{call_a}/actions",
            headers=actors["resident_a"],
            json={"action": "heartbeat"},
        ),
        lambda: client.post(
            f"{BASE}/staff/conversations/{chat_b}/call/{call_b}/actions",
            headers=actors["staff_b"],
            json={"action": "heartbeat"},
        ),
        lambda: client.post(
            f"{BASE}/staff/conversations/{chat_a}/read",
            headers=actors["staff_a"],
        ),
        lambda: client.post(
            f"{BASE}/staff/conversations/{chat_b}/messages",
            headers=actors["staff_b"],
            json=message("Đang trao đổi trong cuộc gọi B."),
        ),
        lambda: client.get(
            f"{BASE}/staff/conversations/{chat_a}/call",
            headers=actors["staff_a"],
        ),
        lambda: client.get(
            f"{BASE}/resident/conversations/{chat_b}/call",
            headers=actors["resident_b"],
        ),
    ]
    with ThreadPoolExecutor(max_workers=6) as pool:
        responses = list(pool.map(lambda fn: fn(), tasks))
    assert [resp.status_code for resp in responses] == [200, 200, 200, 200, 200, 200]
    assert responses[0].json()["call"]["state"] == "accepted"
    assert responses[1].json()["call"]["state"] == "accepted"


def make_test_png(color=(15, 118, 110)) -> bytes:
    buffer = BytesIO()
    Image.new("RGB", (24, 24), color).save(buffer, format="PNG")
    return buffer.getvalue()


def test_support_chat_private_image_upload_replay_scope_and_supervision(support_api):
    client, actors, units, database, tenant_id, accounts = support_api
    resident = actors["resident_a"]
    staff_a = actors["staff_a"]
    unit_a = units["resident_a"]
    png_bytes = make_test_png((15, 118, 110))
    staff_png_bytes = make_test_png((30, 64, 175))

    bad_mime = client.post(
        f"{BASE}/resident/attachments",
        params={"unit_id": unit_a, "client_message_id": str(uuid4())},
        headers={
            **resident,
            "Idempotency-Key": f"bad-mime-{uuid4().hex[:12]}",
            "Content-Type": "text/plain",
            "X-File-Name": "note.txt",
        },
        content=b"not-an-image",
    )
    assert bad_mime.status_code == 415

    bad_name = client.post(
        f"{BASE}/resident/attachments",
        params={"unit_id": unit_a, "client_message_id": str(uuid4())},
        headers={
            **resident,
            "Idempotency-Key": f"bad-name-{uuid4().hex[:12]}",
            "Content-Type": "image/png",
            "X-File-Name": quote("../escape.png"),
        },
        content=png_bytes,
    )
    assert bad_name.status_code == 422

    forged_png = client.post(
        f"{BASE}/resident/attachments",
        params={"unit_id": unit_a, "client_message_id": str(uuid4())},
        headers={
            **resident,
            "Idempotency-Key": f"forged-{uuid4().hex[:12]}",
            "Content-Type": "image/png",
            "X-File-Name": "forged.png",
        },
        content=b"\x89PNG\r\n\x1a\ncorrupted\x00\x00\x00\x00IEND\xaeB\x60\x82",
    )
    assert forged_png.status_code == 422

    first_msg_id = str(uuid4())
    res_idem = f"res-img-{uuid4().hex[:12]}"
    upload_headers = {
        **resident,
        "Idempotency-Key": res_idem,
        "Content-Type": "image/png",
        "X-File-Name": quote("ro-nuoc-bon-rua.png"),
        "X-Message-Caption": quote("Ống nước dưới bồn rửa bị rò."),
    }
    created = client.post(
        f"{BASE}/resident/attachments",
        params={"unit_id": unit_a, "client_message_id": first_msg_id},
        headers=upload_headers,
        content=png_bytes,
    )
    assert created.status_code == 201
    created_body = created.json()
    chat_id = created_body["chat_id"]
    assert created_body["sequence"] == 1
    assert created_body["attachment"] == {
        "original_name": "ro-nuoc-bon-rua.png",
        "mime_type": "image/png",
        "size_bytes": len(png_bytes),
    }
    assert "storage_key" not in str(created_body)

    replayed = client.post(
        f"{BASE}/resident/attachments",
        params={"unit_id": unit_a, "client_message_id": first_msg_id},
        headers=upload_headers,
        content=png_bytes,
    )
    assert replayed.status_code == 201
    assert replayed.json() == created_body

    res_messages = client.get(f"{BASE}/resident/conversations/{chat_id}/messages", headers=resident).json()["items"]
    assert len(res_messages) == 1
    assert res_messages[0]["message_kind"] == "image"
    assert res_messages[0]["body"] == "Ống nước dưới bồn rửa bị rò."
    assert res_messages[0]["attachment"]["original_name"] == "ro-nuoc-bon-rua.png"
    assert "storage_key" not in str(res_messages)

    res_download = client.get(f"{BASE}/resident/conversations/{chat_id}/messages/1/attachment", headers=resident)
    assert res_download.status_code == 200
    assert res_download.content == png_bytes
    assert res_download.headers["cache-control"] == "private, no-store"

    assert client.get(
        f"{BASE}/resident/conversations/{chat_id}/messages/1/attachment",
        headers=actors["resident_a2"],
    ).status_code == 404
    assert client.get(
        f"{BASE}/staff/conversations/{chat_id}/messages/1/attachment",
        headers=staff_a,
    ).status_code == 404
    assert client.get(
        f"{BASE}/staff/conversations/{chat_id}/messages/1/attachment",
        headers=actors["staff_b"],
    ).status_code == 404

    sup_download = client.get(
        f"{BASE}/staff/conversations/{chat_id}/messages/1/attachment",
        headers=actors["director_a"],
    )
    assert sup_download.status_code == 200
    assert sup_download.content == png_bytes

    assert client.post(f"{BASE}/staff/duty/start", headers=staff_a).status_code == 200
    assert client.post(f"{BASE}/staff/claim", headers=staff_a).json()["chat_id"] == chat_id

    staff_view_img = client.get(f"{BASE}/staff/conversations/{chat_id}/messages/1/attachment", headers=staff_a)
    assert staff_view_img.status_code == 200
    assert staff_view_img.content == png_bytes

    staff_idem = f"staff-img-{uuid4().hex[:12]}"
    staff_msg_id = str(uuid4())
    staff_upload_headers = {
        **staff_a,
        "Idempotency-Key": staff_idem,
        "Content-Type": "image/png",
        "X-File-Name": quote("huong-dan-khoa-van.png"),
    }
    staff_uploaded = client.post(
        f"{BASE}/staff/conversations/{chat_id}/attachments",
        params={"client_message_id": staff_msg_id},
        headers=staff_upload_headers,
        content=staff_png_bytes,
    )
    assert staff_uploaded.status_code == 201
    assert staff_uploaded.json()["sequence"] == 2

    res_receive_staff_img = client.get(
        f"{BASE}/resident/conversations/{chat_id}/messages/2/attachment",
        headers=resident,
    )
    assert res_receive_staff_img.status_code == 200
    assert res_receive_staff_img.content == staff_png_bytes

    assert client.post(f"{BASE}/staff/duty/stop", headers=staff_a).status_code == 200
    replay_after_offduty = client.post(
        f"{BASE}/staff/conversations/{chat_id}/attachments",
        params={"client_message_id": staff_msg_id},
        headers=staff_upload_headers,
        content=staff_png_bytes,
    )
    assert replay_after_offduty.status_code in (404, 409)

    with database.get_session() as session:
        audit_events = set(session.scalars(
            select(AuditEvent.event_type).where(AuditEvent.tenant_id == tenant_id)
        ).all())
    assert "SupportChatImageUploaded" in audit_events


def test_same_conversation_concurrent_resident_staff_messages_images_and_call_end(support_api):
    client, actors, units, _, _, _ = support_api
    resident = actors["resident_a"]
    staff = actors["staff_a"]
    unit = units["resident_a"]
    png_bytes = make_test_png((20, 120, 90))

    chat_id, _ = send_first(client, resident, unit, "Mở hội thoại kiểm tra đồng thời.")
    assert client.post(f"{BASE}/staff/duty/start", headers=staff).status_code == 200
    assert client.post(f"{BASE}/staff/claim", headers=staff).json()["chat_id"] == chat_id

    call_id = str(uuid4())
    assert client.post(
        f"{BASE}/resident/conversations/{chat_id}/call",
        headers=resident,
        json={"call_id": call_id, "sdp": AUDIO_SDP},
    ).status_code == 200
    assert client.post(
        f"{BASE}/staff/conversations/{chat_id}/call/{call_id}/actions",
        headers=staff,
        json={"action": "accept", "sdp": AUDIO_SDP},
    ).status_code == 200

    operations = [
        lambda: client.post(
            f"{BASE}/resident/messages",
            headers=resident,
            json={**message("Tin đồng thời cư dân 1"), "unit_id": unit, "chat_id": chat_id},
        ),
        lambda: client.post(
            f"{BASE}/staff/conversations/{chat_id}/messages",
            headers=staff,
            json=message("Tin đồng thời nhân viên 1"),
        ),
        lambda: client.post(
            f"{BASE}/resident/attachments",
            params={"unit_id": unit, "chat_id": chat_id, "client_message_id": str(uuid4())},
            headers={
                **resident,
                "Idempotency-Key": f"conc-res-img-{uuid4().hex[:12]}",
                "Content-Type": "image/png",
                "X-File-Name": "conc-res.png",
            },
            content=png_bytes,
        ),
        lambda: client.post(
            f"{BASE}/staff/conversations/{chat_id}/attachments",
            params={"client_message_id": str(uuid4())},
            headers={
                **staff,
                "Idempotency-Key": f"conc-stf-img-{uuid4().hex[:12]}",
                "Content-Type": "image/png",
                "X-File-Name": "conc-staff.png",
            },
            content=png_bytes,
        ),
        lambda: client.post(
            f"{BASE}/staff/conversations/{chat_id}/call/{call_id}/actions",
            headers=staff,
            json={"action": "hangup"},
        ),
        lambda: client.post(
            f"{BASE}/resident/messages",
            headers=resident,
            json={**message("Tin đồng thời cư dân 2"), "unit_id": unit, "chat_id": chat_id},
        ),
    ]
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(lambda fn: fn(), operations))
    assert [resp.status_code for resp in results] == [200, 200, 201, 201, 200, 200]

    timeline = client.get(f"{BASE}/staff/conversations/{chat_id}/messages", headers=staff).json()
    sequences = [item["sequence"] for item in timeline["items"]]
    assert sequences == [1, 2, 3, 4, 5, 6, 7]
    assert timeline["last_sequence"] == 7


def test_support_chat_closed_loop_image_transfer_resident_visibility_csat_and_executive_kpi(support_api):
    client, actors, units, database, tenant_id, accounts = support_api
    resident = actors["resident_a"]
    other_resident = actors["resident_a2"]
    staff = actors["staff_a"]
    unit_a = units["resident_a"]
    unit_a2 = units["resident_a2"]
    png_bytes = make_test_png((12, 110, 95))

    uploaded = client.post(
        f"{BASE}/resident/attachments",
        params={"unit_id": unit_a, "client_message_id": str(uuid4())},
        headers={
            **resident,
            "Idempotency-Key": f"loop-img-{uuid4().hex[:12]}",
            "Content-Type": "image/png",
            "X-File-Name": quote("ro-nuoc-bep.png"),
            "X-Message-Caption": quote("Ống nước dưới chậu rửa bị rò."),
        },
        content=png_bytes,
    )
    assert uploaded.status_code == 201
    chat_id = uploaded.json()["chat_id"]

    assert client.post(f"{BASE}/staff/duty/start", headers=staff).status_code == 200
    assert client.post(f"{BASE}/staff/claim", headers=staff).json()["chat_id"] == chat_id
    assert client.post(
        f"{BASE}/staff/conversations/{chat_id}/messages",
        headers=staff,
        json=message("Em đã xem ảnh và sẽ tạo yêu cầu kỹ thuật cho căn hộ ngay."),
    ).status_code == 200

    with database.get_session() as session:
        unit_row = session.get(Unit, unit_a)
        building_a_id = str(unit_row.building_id)
        category_id = str(session.scalar(select(ServiceCategory.id).where(ServiceCategory.tenant_id == tenant_id)))

    sr_resp = client.post(
        "/api/v1/service-requests",
        headers={**staff, "Idempotency-Key": f"sr-create-{uuid4().hex[:12]}"},
        json={
            "category_id": category_id,
            "building_id": building_a_id,
            "unit_id": unit_a,
            "title": "Rò rỉ ống nước dưới chậu rửa",
            "description": "Chuyển từ trò chuyện hỗ trợ trực tiếp.",
            "priority": "HIGH",
        },
    )
    assert sr_resp.status_code == 201
    sr_id = sr_resp.json()["id"]
    sr_code = sr_resp.json()["code"]

    other_sr_resp = client.post(
        "/api/v1/service-requests",
        headers={**staff, "Idempotency-Key": f"sr-other-{uuid4().hex[:12]}"},
        json={
            "category_id": category_id,
            "building_id": building_a_id,
            "unit_id": unit_a2,
            "title": "Yêu cầu của căn hộ khác",
            "description": "Không thuộc cuộc trò chuyện này.",
            "priority": "LOW",
        },
    )
    assert other_sr_resp.status_code == 201
    other_sr_id = other_sr_resp.json()["id"]

    assert client.post(
        f"{BASE}/staff/conversations/{chat_id}/link-service-request",
        headers={**staff, "Idempotency-Key": f"link-cross-{uuid4().hex[:12]}"},
        json={"service_request_id": other_sr_id, "image_sequences": [1]},
    ).status_code == 404

    link_headers = {**staff, "Idempotency-Key": f"link-ok-{uuid4().hex[:12]}"}
    linked = client.post(
        f"{BASE}/staff/conversations/{chat_id}/link-service-request",
        headers=link_headers,
        json={"service_request_id": sr_id, "image_sequences": [1]},
    )
    assert linked.status_code == 200
    linked_body = linked.json()
    assert linked_body["service_request_id"] == sr_id
    assert linked_body["service_request_code"] == sr_code
    assert linked_body["transferred_count"] == 1
    assert len(linked_body["attachment_ids"]) == 1
    assert "storage_key" not in str(linked_body)

    replayed = client.post(
        f"{BASE}/staff/conversations/{chat_id}/link-service-request",
        headers=link_headers,
        json={"service_request_id": sr_id, "image_sequences": [1]},
    )
    assert replayed.status_code == 200
    assert replayed.json() == linked_body

    staff_evidence = client.get(f"/api/v1/service-requests/{sr_id}/evidence", headers=staff)
    assert staff_evidence.status_code == 200
    assert len(staff_evidence.json()) == 1
    att_id = staff_evidence.json()[0]["id"]
    staff_photo = client.get(f"/api/v1/service-requests/{sr_id}/evidence/{att_id}/content", headers=staff)
    assert staff_photo.status_code == 200
    assert staff_photo.content == png_bytes

    resident_sr = client.get(f"/api/v1/resident/service-requests/{sr_id}", headers=resident)
    assert resident_sr.status_code == 200
    assert resident_sr.json()["code"] == sr_code
    assert client.get(f"/api/v1/resident/service-requests/{sr_id}", headers=other_resident).status_code == 404
    resident_evidence = client.get(f"/api/v1/resident/service-requests/{sr_id}/evidence", headers=resident)
    assert resident_evidence.status_code == 200
    assert [row["id"] for row in resident_evidence.json()["items"]] == [att_id]

    starts_at = (datetime.now(UTC) + timedelta(days=1)).replace(minute=0, second=0, microsecond=0)
    ends_at = starts_at + timedelta(hours=1)
    appt_resp = client.post(
        f"/api/v1/service-requests/{sr_id}/appointment",
        headers={**staff, "Idempotency-Key": f"appt-prop-{uuid4().hex[:12]}"},
        json={
            "assigned_staff_id": str(accounts["tech_a"][0]),
            "starts_at": starts_at.isoformat(),
            "ends_at": ends_at.isoformat(),
            "note": "Kỹ thuật sẽ kiểm tra ống nước.",
        },
    )
    assert appt_resp.status_code == 200
    appt_version = appt_resp.json()["version"]

    res_chat_before_confirm = client.get(f"{BASE}/resident/{unit_a}", headers=resident).json()["chats"][0]
    assert res_chat_before_confirm["linked_service_request"]["code"] == sr_code
    assert res_chat_before_confirm["linked_service_request"]["appointment_status"] == "PROPOSED"

    confirm_resp = client.post(
        f"/api/v1/resident/service-requests/{sr_id}/appointment/confirm",
        headers={**resident, "Idempotency-Key": f"appt-conf-{uuid4().hex[:12]}"},
        json={"expected_version": appt_version},
    )
    assert confirm_resp.status_code == 200

    staff_chat_after_confirm = client.get(f"{BASE}/staff/inbox", headers=staff).json()["chats"][0]
    assert staff_chat_after_confirm["linked_service_request"]["appointment_status"] == "CONFIRMED"

    assert client.post(
        f"{BASE}/resident/conversations/{chat_id}/csat",
        headers=resident,
        json={"score": 5, "comment": "Quá sớm"},
    ).status_code == 409

    assert client.post(f"{BASE}/resident/conversations/{chat_id}/close", headers=resident).status_code == 200

    csat_resp = client.post(
        f"{BASE}/resident/conversations/{chat_id}/csat",
        headers=resident,
        json={"score": 5, "comment": "Hỗ trợ nhanh và rất chu đáo"},
    )
    assert csat_resp.status_code == 200
    assert csat_resp.json()["csat_score"] == 5

    assert client.post(
        f"{BASE}/resident/conversations/{chat_id}/csat",
        headers=resident,
        json={"score": 5, "comment": "Hỗ trợ nhanh và rất chu đáo"},
    ).status_code == 200
    assert client.post(
        f"{BASE}/resident/conversations/{chat_id}/csat",
        headers=resident,
        json={"score": 3},
    ).status_code == 409
    assert client.post(
        f"{BASE}/resident/conversations/{chat_id}/csat",
        headers=other_resident,
        json={"score": 5},
    ).status_code == 404

    as_of = (datetime.now(UTC) + timedelta(minutes=1)).isoformat()
    basic_dash = client.get("/api/v1/dashboard", params={"as_of": as_of}, headers=actors["director_a"]).json()
    assert "support_care" not in basic_dash

    dash_a = client.get(
        "/api/v1/dashboard",
        params={"as_of": as_of, "include_context": "true"},
        headers=actors["director_a"],
    ).json()
    care_a = dash_a["support_care"]
    assert care_a["total_chats"] == 1
    assert care_a["open_chats"] == 0
    assert care_a["closed_chats"] == 1
    assert care_a["avg_first_response_minutes"] is not None
    assert care_a["converted_request_count"] == 1
    assert care_a["conversion_rate_pct"] == 100.0
    assert care_a["csat_count"] == 1
    assert care_a["avg_csat_score"] == 5.0
    assert care_a["confirmed_appointments_count"] == 1
    assert care_a["pending_appointments_count"] == 0

    dash_b = client.get(
        "/api/v1/dashboard",
        params={"as_of": as_of, "include_context": "true"},
        headers=actors["director_b"],
    ).json()
    assert dash_b["support_care"]["total_chats"] == 0
    assert dash_b["support_care"]["confirmed_appointments_count"] == 0

    with database.get_session() as session:
        att_count = session.scalar(select(func.count(Attachment.id)).where(Attachment.service_request_id == sr_id))
        assert att_count == 1
        event_types = set(session.scalars(
            select(AuditEvent.event_type).where(AuditEvent.tenant_id == tenant_id)
        ).all())
    assert {"SupportChatServiceRequestLinked", "SupportChatCsatSubmitted"}.issubset(event_types)


def test_realtime_sse_stream_delivers_scoped_support_chat_events_only(support_case):
    import httpx
    import json

    settings, database, _, site_id, accounts, units, _ = support_case
    app = create_app(settings=settings, database=database)
    app.state.realtime_keepalive_seconds = 1.0
    app.state.realtime_stream_max_seconds = 6.0
    actors = {
        name: {"Authorization": f"Bearer {mint_session_token(database, account_id, settings.auth_secret(), claims={'active_site_id': site_id})}"}
        for name, (account_id, _) in accounts.items()
    }
    server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False))
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        base_url = f"http://127.0.0.1:{listener.getsockname()[1]}"
        thread = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            deadline = monotonic() + 10
            while thread.is_alive() and not server.started and monotonic() < deadline:
                sleep(.05)
            assert server.started

            staff_a_events = []
            staff_b_events = []
            staff_a_ready = []
            staff_b_ready = []

            def listen_stream(headers, ready_list, events_list):
                with httpx.Client(timeout=10.0, trust_env=False) as stream_client:
                    with stream_client.stream("GET", f"{base_url}/api/v1/realtime/events", headers=headers) as resp:
                        assert resp.status_code == 200, f"unexpected SSE status {resp.status_code}"
                        current_event = None
                        for raw_line in resp.iter_lines():
                            if raw_line.startswith("event:"):
                                current_event = raw_line.split(":", 1)[1].strip()
                            elif raw_line.startswith("data:"):
                                data = json.loads(raw_line.split(":", 1)[1].strip())
                                if current_event == "ready":
                                    ready_list.append(data)
                                elif current_event == "update":
                                    events_list.append(data)
                                    if len(events_list) >= 1:
                                        return

            t_a = Thread(target=listen_stream, args=(actors["staff_a"], staff_a_ready, staff_a_events), daemon=True)
            t_b = Thread(target=listen_stream, args=(actors["staff_b"], staff_b_ready, staff_b_events), daemon=True)
            t_a.start()
            t_b.start()
            ready_deadline = monotonic() + 5
            while (not staff_a_ready or not staff_b_ready) and monotonic() < ready_deadline:
                sleep(.05)
            assert staff_a_ready and staff_b_ready

            with httpx.Client(timeout=10.0, trust_env=False) as api_client:
                sent = api_client.post(
                    f"{base_url}{BASE}/resident/messages",
                    headers=actors["resident_a"],
                    json={
                        "unit_id": str(units["resident_a"]),
                        "body": "Kiểm tra thông báo thời gian thực SSE",
                        "client_message_id": str(uuid4()),
                    },
                )
                assert sent.status_code == 200, sent.text
                chat_id = sent.json()["chat_id"]

            t_a.join(timeout=5)
            assert len(staff_a_events) == 1
            assert staff_a_events[0]["kind"] == "support_chat"
            assert staff_a_events[0]["action"] == "message"
            assert staff_a_events[0]["chat_id"] == chat_id
            assert "body" not in staff_a_events[0]

            sleep(0.4)
            assert staff_b_events == []
        finally:
            server.should_exit = True
            thread.join(timeout=10)


@pytest.mark.skipif(
    os.getenv("SUPPORT_CHAT_REAL_BROWSER") != "1" and os.getenv("SUPPORT_CHAT_REQUIRE_RELAY") != "1",
    reason="Set SUPPORT_CHAT_REAL_BROWSER after building the frontend",
)
def test_support_chat_in_two_real_browser_sessions(support_case):
    run_voice_browser_case(support_case)


@pytest.mark.skipif(not os.getenv("SUPPORT_CHAT_ANDROID_EMULATOR"), reason="Requires a disposable Android emulator")
def test_android_call_survives_lost_heartbeat_with_real_staff_browser(support_case, support_api):
    client, actors, units, _, _, _ = support_api
    send_first(client, actors["resident_a"], units["resident_a"], "Kiểm tra kết nối Android")
    run_voice_browser_case(support_case, android=True)


def run_voice_browser_case(support_case, *, android=False):
    settings, database, _, _, accounts, _, password = support_case
    duration = int(os.getenv("SUPPORT_CHAT_ANDROID_SECONDS", "46")) if android else 0
    stall = os.getenv("SUPPORT_CHAT_ANDROID_STALL") == "1"
    if android:
        assert 46 <= duration <= 1200
    require_relay = os.getenv("SUPPORT_CHAT_REQUIRE_RELAY") == "1"
    if require_relay and not settings.support_call_turn_urls:
        pytest.fail("The relay-only voice test requires a configured TURN server")
    frontend = Path(__file__).resolve().parents[2] / "greencity-app"
    assert (frontend / "dist/index.html").is_file()
    app = create_app(settings=settings, database=database)
    beats = []
    if android:
        from fastapi.responses import JSONResponse

        @app.middleware("http")
        async def drop_first_heartbeat(request, call_next):
            if (request.method == "POST" and request.url.path.startswith(f"{BASE}/resident/conversations/")
                    and request.url.path.endswith("/actions") and "/call/" in request.url.path
                    and (await request.json()).get("action") == "heartbeat"):
                beats.append(monotonic())
                if len(beats) == 1:
                    if stall:
                        await asyncio.sleep(12)
                    return JSONResponse({}, status_code=503)
            return await call_next(request)

    app.mount("/", StaticFiles(directory=frontend / "dist", html=True))
    server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False))
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        base_url = f"http://127.0.0.1:{listener.getsockname()[1]}"
        thread = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            deadline = monotonic() + 10
            while thread.is_alive() and not server.started and monotonic() < deadline:
                sleep(.05)
            assert server.started
            browser_env = {key: value for key, value in os.environ.items()
                           if key.upper() not in {"SUPPORT_CALL_TURN_SECRET", "DATABASE_URL", "SECRET_KEY",
                                                  "DEMO_SEED_CREDENTIALS_JSON", "ROTATED_DEMO_CREDENTIALS_JSON"}}
            result = subprocess.run(
                ["node", "tests/support-chat-ux.cjs"], cwd=frontend, capture_output=True,
                encoding="utf-8", timeout=duration + 195 if android else 105, check=False,
                env={**browser_env, "SUPPORT_CHAT_BASE_URL": base_url,
                     "SUPPORT_CHAT_ANDROID_SECONDS": str(duration),
                     "SUPPORT_CHAT_ANDROID_EMULATOR": os.environ["SUPPORT_CHAT_ANDROID_EMULATOR"] if android else "",
                     "SUPPORT_CHAT_RESIDENT": accounts["resident_a"][1],
                     "SUPPORT_CHAT_STAFF": accounts["staff_a"][1],
                     "SUPPORT_CHAT_TEST_PASSWORD": password},
            )
            diagnosis = (result.stdout + result.stderr).replace(password, "[REDACTED]")
            assert result.returncode == 0, diagnosis
            if android:
                assert "ANDROID_VOICE=PASS" in result.stdout
                assert len(beats) >= max(3, duration // 18)
                retry_delay = beats[1] - beats[0]
                if stall:
                    assert 7 < retry_delay < 11
                else:
                    assert 1 < retry_delay < 6
                with database.get_session() as session:
                    call = session.scalar(select(SupportCall).where(SupportCall.resident_id == accounts["resident_a"][0]))
                    assert call.end_reason == "ended" and call.duration_seconds >= duration - 1
            if require_relay and not android:
                assert "VOICE_RELAY=PASS endpoints=2 inbound_audio=2" in result.stdout
        finally:
            server.should_exit = True
            thread.join(timeout=10)
