import asyncio
from datetime import UTC, datetime, timedelta
import importlib.util
import json
from pathlib import Path
import secrets
import tarfile
from unittest.mock import Mock, patch
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

from app.core.config import Settings
from app.core.database import Database
from app.core.policy import UnitGrant, UserContext
from app.main import create_app
from app.services.realtime_events import RealtimeEvent, RealtimeEventBroker

REPO_ROOT = Path(__file__).resolve().parents[2]


def _load_backup_module():
    spec = importlib.util.spec_from_file_location("greencity_backup_loop", REPO_ROOT / "deploy" / "backup_loop.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_coturn_and_sse_deployment_security_invariants():
    turn_conf = (REPO_ROOT / "deploy" / "coturn" / "turnserver.conf").read_text(encoding="utf-8")
    for required in (
        "use-auth-secret",
        "lt-cred-mech",
        "no-cli",
        "no-multicast-peers",
        "no-loopback-peers",
        "denied-peer-ip=10.0.0.0-10.255.255.255",
        "denied-peer-ip=127.0.0.0-127.255.255.255",
        "denied-peer-ip=169.254.0.0-169.254.255.255",
        "denied-peer-ip=172.16.0.0-172.31.255.255",
        "denied-peer-ip=192.168.0.0-192.168.255.255",
        "denied-peer-ip=224.0.0.0-255.255.255.255",
        "denied-peer-ip=::1",
        "denied-peer-ip=::ffff:0.0.0.0-::ffff:255.255.255.255",
    ):
        assert required in turn_conf

    compose_text = (REPO_ROOT / "deploy" / "compose.yml").read_text(encoding="utf-8")
    assert "coturn:" in compose_text
    assert 'profiles: ["voice-turn"]' in compose_text
    assert "no-new-privileges:true" in compose_text
    assert "--static-auth-secret=" in compose_text
    assert "${SUPPORT_CALL_TURN_SECRET:?" not in compose_text
    assert '[ -n "$$SUPPORT_CALL_TURN_SECRET" ]' in compose_text

    assert '--static-auth-secret="$$SUPPORT_CALL_TURN_SECRET"' in compose_text
    assert '$${TURN_EXTERNAL_IP:+--external-ip="$$TURN_EXTERNAL_IP"}' in compose_text

    caddy_text = (REPO_ROOT / "deploy" / "caddy" / "Caddyfile").read_text(encoding="utf-8")
    assert "handle /api/v1/realtime/*" in caddy_text
    assert "flush_interval -1" in caddy_text


def test_backup_loop_archives_support_chat_evidence_skips_symlinks_and_verifies(tmp_path):
    backup_loop = _load_backup_module()
    backup_root = tmp_path / "backups"
    evidence_root = tmp_path / "private-evidence"
    chat_dir = evidence_root / "support-chat" / "tenant-1" / "site-1"
    chat_dir.mkdir(parents=True)
    photo_a = chat_dir / "photo-a.png"
    photo_a.write_bytes(b"\x89PNG\r\n\x1a\nsample-chat-photo")
    work_dir = evidence_root / "work-orders"
    work_dir.mkdir(parents=True)
    photo_b = work_dir / "wo-1.jpg"
    photo_b.write_bytes(b"\xff\xd8\xff\xe0sample-wo-photo")

    outside = tmp_path / "outside-secret.txt"
    outside.write_text("do-not-archive", encoding="utf-8")
    symlink_path = chat_dir / "escaped.txt"
    symlink_created = False
    try:
        symlink_path.symlink_to(outside)
        symlink_created = True
    except OSError:
        symlink_created = False

    def fake_pg_dump(command, **kwargs):
        file_index = command.index("--file") + 1
        Path(command[file_index]).write_bytes(b"PGDMP-fake-custom-dump")
        return Mock(returncode=0)

    with patch.object(backup_loop.subprocess, "run", side_effect=fake_pg_dump):
        result = backup_loop.create_backup(
            "postgresql://backup_user:secret@db.internal:5432/greencity?sslmode=require",
            backup_root=backup_root,
            evidence_root=evidence_root,
        )

    assert result["status"] == "PASS"
    assert result["evidence_file_count"] == 2
    manifest_path = Path(str(result["manifest"]))
    assert manifest_path.is_file()

    verified = backup_loop.verify_backup(manifest_path)
    assert verified["status"] == "PASS"
    assert verified["evidence_file_count"] == 2

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    evidence_tar = backup_root / manifest["artifacts"]["private_evidence"]["name"]
    with tarfile.open(evidence_tar, "r:gz") as archive:
        names = sorted(archive.getnames())
    assert names == [
        "support-chat/tenant-1/site-1/photo-a.png",
        "work-orders/wo-1.jpg",
    ]
    if symlink_created:
        assert "support-chat/tenant-1/site-1/escaped.txt" not in names

    dump_path = backup_root / manifest["artifacts"]["database_dump"]["name"]
    original_dump = dump_path.read_bytes()
    dump_path.write_bytes(b"tampered-bytes")
    with pytest.raises(ValueError, match="size mismatch|checksum mismatch"):
        backup_loop.verify_backup(manifest_path)
    dump_path.write_bytes(original_dump)
    assert backup_loop.verify_backup(manifest_path)["status"] == "PASS"

    removed = backup_loop.prune_expired_backups(
        backup_root,
        retention_days=7,
        now=datetime.now(UTC) + timedelta(days=10),
    )
    assert removed == 3
    assert not manifest_path.exists()


def test_realtime_broker_enforces_tenant_site_building_and_resident_isolation():
    loop = asyncio.new_event_loop()
    try:
        broker = RealtimeEventBroker(max_connections_per_account=2)
        tenant_id = uuid4()
        site_id = uuid4()
        other_site_id = uuid4()
        b1_id = uuid4()
        b2_id = uuid4()
        unit_a_id = uuid4()
        unit_b_id = uuid4()
        chat_id = uuid4()

        resident_a = UserContext(
            account_id=uuid4(),
            tenant_id=tenant_id,
            username="res_a",
            full_name="Resident A",
            roles=["resident"],
            role_grants=(UnitGrant(role="resident", building_id=None),),
            active_site_id=site_id,
            allowed_site_ids=[site_id],
            resident_person_id=uuid4(),
            resident_unit_ids=(unit_a_id,),
        )
        resident_b = UserContext(
            account_id=uuid4(),
            tenant_id=tenant_id,
            username="res_b",
            full_name="Resident B",
            roles=["resident"],
            role_grants=(UnitGrant(role="resident", building_id=None),),
            active_site_id=site_id,
            allowed_site_ids=[site_id],
            resident_person_id=uuid4(),
            resident_unit_ids=(unit_b_id,),
        )
        cskh_b1 = UserContext(
            account_id=uuid4(),
            tenant_id=tenant_id,
            username="cskh_b1",
            full_name="CSKH B1",
            roles=["cskh"],
            role_grants=(UnitGrant(role="cskh", building_id=b1_id),),
            active_site_id=site_id,
            allowed_site_ids=[site_id],
        )
        cskh_b1_peer = UserContext(
            account_id=uuid4(),
            tenant_id=tenant_id,
            username="cskh_b1_peer",
            full_name="CSKH B1 Peer",
            roles=["cskh"],
            role_grants=(UnitGrant(role="cskh", building_id=b1_id),),
            active_site_id=site_id,
            allowed_site_ids=[site_id],
        )
        director_b1 = UserContext(
            account_id=uuid4(),
            tenant_id=tenant_id,
            username="dir_b1",
            full_name="Director B1",
            roles=["director"],
            role_grants=(UnitGrant(role="director", building_id=b1_id),),
            active_site_id=site_id,
            allowed_site_ids=[site_id],
        )
        cskh_b2 = UserContext(
            account_id=uuid4(),
            tenant_id=tenant_id,
            username="cskh_b2",
            full_name="CSKH B2",
            roles=["cskh"],
            role_grants=(UnitGrant(role="cskh", building_id=b2_id),),
            active_site_id=site_id,
            allowed_site_ids=[site_id],
        )
        other_site_director = UserContext(
            account_id=uuid4(),
            tenant_id=tenant_id,
            username="dir_other",
            full_name="Other Site Director",
            roles=["director"],
            role_grants=(UnitGrant(role="director", building_id=None),),
            active_site_id=other_site_id,
            allowed_site_ids=[other_site_id],
        )

        sid_a = uuid4()
        sub_res_a = broker.subscribe(resident_a, loop, auth_session_id=sid_a)
        sub_res_b = broker.subscribe(resident_b, loop)
        sub_cskh_b1 = broker.subscribe(cskh_b1, loop)
        sub_cskh_b1_peer = broker.subscribe(cskh_b1_peer, loop)
        sub_director_b1 = broker.subscribe(director_b1, loop)
        sub_cskh_b2 = broker.subscribe(cskh_b2, loop)
        sub_other_site = broker.subscribe(other_site_director, loop)

        delivered = broker.publish(
            RealtimeEvent(
                kind="support_chat",
                tenant_id=tenant_id,
                site_id=site_id,
                action="message",
                actor_side="resident",
                building_id=b1_id,
                unit_id=unit_a_id,
                chat_id=chat_id,
                resident_account_id=resident_a.account_id,
                staff_account_id=cskh_b1.account_id,
                supervisor_building_id=b1_id,
            )
        )
        loop.run_until_complete(asyncio.sleep(0))
        assert delivered == 3
        assert sub_res_a.queue.qsize() == 1
        assert sub_cskh_b1.queue.qsize() == 1
        assert sub_director_b1.queue.qsize() == 1
        assert sub_cskh_b1_peer.queue.empty()
        assert sub_res_b.queue.empty()
        assert sub_cskh_b2.queue.empty()
        assert sub_other_site.queue.empty()

        payload = sub_res_a.queue.get_nowait()
        assert payload["kind"] == "support_chat"
        assert payload["action"] == "message"
        assert payload["actor_side"] == "resident"
        assert payload["chat_id"] == str(chat_id)
        assert "body" not in payload
        assert sub_cskh_b1.queue.get_nowait()["chat_id"] == str(chat_id)
        assert sub_director_b1.queue.get_nowait()["chat_id"] == str(chat_id)

        notif_delivered = broker.publish(
            RealtimeEvent(
                kind="notification",
                tenant_id=tenant_id,
                site_id=site_id,
                recipient_account_id=resident_b.account_id,
                action="REPAIR_APPOINTMENT_REMINDER",
            )
        )
        loop.run_until_complete(asyncio.sleep(0))
        assert notif_delivered == 1
        assert sub_res_b.queue.qsize() == 1
        assert sub_res_a.queue.empty()
        assert sub_cskh_b1.queue.empty()

        sid_a2 = uuid4()
        sub_res_a_second = broker.subscribe(resident_a, loop, auth_session_id=sid_a2)
        assert broker.disconnect_session(resident_a.account_id, sid_a) == 1
        loop.run_until_complete(asyncio.sleep(0))
        assert sub_res_a.queue.get_nowait() is None
        assert sub_res_a_second.queue.empty()

        assert broker.disconnect_account(resident_a.account_id) == 1
        loop.run_until_complete(asyncio.sleep(0))
        assert sub_res_a_second.queue.get_nowait() is None

        broker.unsubscribe(sub_res_b)
        broker.unsubscribe(sub_cskh_b1)
        broker.unsubscribe(sub_cskh_b1_peer)
        broker.unsubscribe(sub_director_b1)
        broker.unsubscribe(sub_cskh_b2)
        broker.unsubscribe(sub_other_site)
        assert broker.active_count() == 0
    finally:
        loop.close()


def test_realtime_events_endpoint_requires_bearer_auth():
    config = Settings(
        _env_file=None,
        app_env="test",
        database_url="postgresql://fixture@db.invalid/fixture",
        secret_key=secrets.token_urlsafe(32),
    )
    app = create_app(config, Mock(spec=Database))
    with TestClient(app) as client:
        response = client.get("/api/v1/realtime/events")
        assert response.status_code == 401
