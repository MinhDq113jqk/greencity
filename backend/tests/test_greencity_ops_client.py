import os
import secrets
import shutil
import socket
import subprocess
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import uvicorn
from PIL import Image

from app.core.security import hash_password
from app.main import create_app
from app.models.account import Account
from app.models.operations import PatrolWindow, SecurityShift
from app.models.resident_portal import PortalResource
from sad_assignment_support import prepare_worker
from test_r2_integration import create_request, create_work_order, r2_case
from test_r3_security_integration import security_case


@pytest.mark.integration
@pytest.mark.skipif(os.getenv("GREENCITY_ISOLATED_SECURITY_TESTS") != "1"
                    or os.getenv("GREENCITY_OPS_FLUTTER_TEST") != "1", reason="Opt-in Flutter with isolated PostgreSQL")
@pytest.mark.parametrize("r2_case", ["independent_sessions"], indirect=True, scope="module")
def test_flutter_field_contract(security_case, tmp_path):
    case = security_case
    repo = Path(__file__).resolve().parents[2]
    tech, guard = case["accounts"]["tech"], case["guards"]["guard_a"]
    order = create_work_order(case, create_request(case, "ops-mobile")["id"], "ops-mobile")
    prepare_worker(case, tech, order["building_id"], "repair")
    assigned = case["client"].post(f"/api/v1/work-orders/{order['id']}/assign",
        headers=case["auth"]["lead"], json={"assignee_id": str(tech.id), "expected_version": order["version"]})
    assert assigned.status_code == 200
    now = datetime.now(UTC)
    scope = dict(tenant_id=case["tenant"].id, site_id=case["sites"][0].id, building_id=case["buildings"][0].id)
    password = secrets.token_urlsafe(24)
    with case["database"].get_session() as session:
        for actor in (tech, guard):
            session.get(Account, actor.id).hashed_password = hash_password(password)
        session.add(PortalResource(**scope, account_id=guard.id, kind="PARKING", name="Synthetic parking",
            capacity=10, fee_vnd=0, deposit_vnd=0,
            policy={"quota_per_unit": 1, "offer_minutes": 10, "credential_days": 30}))
        shift = SecurityShift(**scope, assigned_to_id=guard.id, scheduled_start_at=now - timedelta(hours=1),
            scheduled_end_at=now + timedelta(hours=2), status="IN_PROGRESS")
        session.add(shift)
        session.flush()
        session.add(PatrolWindow(**scope, security_shift_id=shift.id, patrol_point_id=case["points"][0].id,
            window_start_at=now - timedelta(minutes=10), window_end_at=now + timedelta(minutes=30), status="SCHEDULED"))
        session.commit()
    image = tmp_path / "field.jpg"
    Image.new("RGB", (96, 96), "green").save(image)
    flutter = shutil.which("flutter")
    assert flutter
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(create_app(case["settings"], case["database"]),
            log_level="error", access_log=False, lifespan="on"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(300):
                if server.started:
                    break
                time.sleep(.05)
            assert server.started
            environment = {k: v for k, v in os.environ.items() if k not in {
                "DATABASE_URL", "SECRET_KEY", "DEMO_SEED_CREDENTIALS_JSON", "ROTATED_DEMO_CREDENTIALS_JSON"}}
            environment.update(OPS_TECH=tech.username, OPS_GUARD=guard.username, OPS_LOGIN=password,
                               OPS_IMAGE=str(image), OPS_WORK=order["id"])
            result = subprocess.run([flutter, "test", "--no-pub", "--reporter", "expanded",
                f"--dart-define=API_BASE_URL=http://127.0.0.1:{port}/api/v1", "test/backend_contract.dart"],
                env=environment, cwd=repo / "greencity-ops", capture_output=True, text=True,
                errors="replace", encoding="utf-8", timeout=210)
            if result.returncode:
                safe = (result.stdout + result.stderr).replace(password, "[REDACTED]")
                pytest.fail(safe[-3000:], pytrace=False)
        finally:
            server.should_exit = True
            thread.join(15)
