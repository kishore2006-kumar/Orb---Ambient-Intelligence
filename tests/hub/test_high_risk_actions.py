"""High-risk actions: launch_app, kill_app, shutdown and unlock."""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from hub import clock
from hub.bus.memory_bus import MemoryBus
from hub.db.models import DeviceCapability
from hub.db.session import upgrade_schema
from hub.drivers.adb import RunResult
from hub.services.devices import refresh_fixed_capabilities
from hub.services.safety import KNOWN_ACTIONS, redact_params, validate_params
from tests.conftest import AUTH, FakeAdbRunner

PHONE = {"name": "phone", "type": "phone", "address": "192.168.1.100:5555"}


def _virtual(client: TestClient, name: str = "v") -> str:
    resp = client.post(
        "/devices/virtual", json={"name": name, "type": "laptop", "os": "windows"}, headers=AUTH
    )
    assert resp.status_code == 201
    return resp.json()["id"]  # type: ignore[no-any-return]


def _cmd(
    client: TestClient, device_id: str, action: str, params: dict[str, Any] | None = None
) -> Any:
    body = {"device_id": device_id, "action": action, "params": params or {}, "source": "api"}
    return client.post("/commands", json=body, headers=AUTH)


# ---------- parameter rules ----------


@pytest.mark.parametrize(
    "app",
    ["notepad", "chrome", "start ms-settings:", "ms-settings:", "C:\\Program Files\\a b\\x.exe"],
)
def test_launch_and_kill_accept_any_printable_text(app: str) -> None:
    assert validate_params("launch_app", {"app": app}) is None
    assert validate_params("kill_app", {"app": app}) is None


@pytest.mark.parametrize(
    ("params", "ok"),
    [({}, True), ({"pin": "1234"}, True), ({"pin": "1234567890123456"}, True)]
    + [({"pin": p}, False) for p in ("12", "12ab", "1234567890123456789", "", "12 34")]
    + [({"pin": 1234}, False), ({"password": "1234"}, False), ({"pin": "1234", "x": 1}, False)],
)
def test_unlock_params(params: dict[str, Any], ok: bool) -> None:
    assert (validate_params("unlock", params) is None) is ok


def test_shutdown_takes_no_params() -> None:
    assert validate_params("shutdown", {}) is None
    assert validate_params("shutdown", {"x": 1}) == "invalid_params"


def test_twelve_actions_exist() -> None:
    assert len(KNOWN_ACTIONS) == 12


def test_redact_params_hides_only_the_pin() -> None:
    assert redact_params({"pin": "1234"}) == {"pin": "***"}
    assert redact_params({"app": "chrome"}) == {"app": "chrome"}


# ---------- through the API (virtual device) ----------


def test_high_actions_work_and_are_labelled_high(client: TestClient) -> None:
    dev = _virtual(client)
    for action, params in [
        ("launch_app", {"app": "chrome"}),
        ("kill_app", {"app": "chrome"}),
        ("unlock", {}),
        ("shutdown", {}),
    ]:
        resp = _cmd(client, dev, action, params)
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["status"] == "acked"
        assert body["risk"] == "high"


def test_virtual_state_follows_lock_unlock_and_shutdown(client: TestClient) -> None:
    dev = _virtual(client)
    _cmd(client, dev, "lock")
    assert client.get(f"/devices/{dev}", headers=AUTH).json()["state"]["locked"] is True
    _cmd(client, dev, "unlock")
    assert client.get(f"/devices/{dev}", headers=AUTH).json()["state"]["locked"] is False
    _cmd(client, dev, "shutdown")
    assert client.get(f"/devices/{dev}", headers=AUTH).json()["state"]["powered_off"] is True


def test_bulk_high_action_needs_confirmation(client: TestClient) -> None:
    dev = _virtual(client)
    body = {"device_ids": [dev], "action": "shutdown", "params": {}, "source": "api"}
    refused = client.post("/commands/bulk", json=body, headers=AUTH)
    assert refused.status_code == 409
    assert refused.json()["detail"]["code"] == "confirmation_required"
    allowed = client.post("/commands/bulk", json={**body, "confirm": True}, headers=AUTH)
    assert allowed.status_code == 200


# ---------- unlock on Android (ADB) ----------


@pytest.fixture
def phone(
    client: TestClient, fake_adb: FakeAdbRunner, monkeypatch: pytest.MonkeyPatch
) -> tuple[str, FakeAdbRunner]:
    monkeypatch.setattr("hub.drivers.adb._UNLOCK_STEP_DELAY", 0)
    resp = client.post("/devices/adb", json=PHONE, headers=AUTH)
    assert resp.status_code == 201
    caps = set(resp.json()["capabilities"])
    assert {"unlock", "kill_app", "launch_app"} <= caps
    assert "shutdown" not in caps  # Android cannot be powered off without root
    fake_adb.calls.clear()
    return resp.json()["id"], fake_adb


def test_unlock_without_pin_wakes_and_dismisses_keyguard(
    client: TestClient, phone: tuple[str, FakeAdbRunner]
) -> None:
    dev, fake = phone
    resp = _cmd(client, dev, "unlock")
    assert resp.status_code == 200
    assert resp.json()["status"] == "acked"
    steps = [call[3:] for call in fake.calls]
    assert steps == [
        ["shell", "input", "keyevent", "KEYCODE_WAKEUP"],
        ["shell", "wm", "dismiss-keyguard"],
    ]
    assert client.get(f"/devices/{dev}", headers=AUTH).json()["state"]["locked"] is False


def test_unlock_with_pin_types_it_but_never_stores_or_returns_it(
    client: TestClient, phone: tuple[str, FakeAdbRunner]
) -> None:
    dev, fake = phone
    resp = _cmd(client, dev, "unlock", {"pin": "482913"})
    assert resp.json()["status"] == "acked"
    steps = [call[3:] for call in fake.calls]
    assert ["shell", "input", "text", "482913"] in steps
    assert steps[-1] == ["shell", "input", "keyevent", "KEYCODE_ENTER"]
    # redacted everywhere the hub exposes or stores it
    assert resp.json()["params"] == {"pin": "***"}
    assert "482913" not in resp.text
    history = client.get("/commands", headers=AUTH)
    assert "482913" not in history.text


def test_unlock_failure_does_not_leak_the_pin(
    client: TestClient, phone: tuple[str, FakeAdbRunner]
) -> None:
    dev, fake = phone
    fake.queue_response(RunResult(0, "", ""))  # wake
    fake.queue_response(RunResult(0, "", ""))  # dismiss-keyguard
    fake.queue_response(RunResult(1, "", "bad input 482913"))  # typing fails
    resp = _cmd(client, dev, "unlock", {"pin": "482913"})
    assert resp.json()["status"] == "failed"
    assert resp.json()["error"] == "unlock_failed"
    assert "482913" not in resp.text


def test_unlock_is_limited_to_three_attempts_in_five_minutes(
    client: TestClient, phone: tuple[str, FakeAdbRunner], monkeypatch: pytest.MonkeyPatch
) -> None:
    dev, _ = phone
    for _ in range(3):
        assert _cmd(client, dev, "unlock").status_code == 200
    blocked = _cmd(client, dev, "unlock")
    assert blocked.status_code == 429
    assert blocked.json()["detail"]["code"] == "too_many_attempts"

    later = clock.utcnow()
    monkeypatch.setattr(clock, "utcnow", lambda: later.replace(year=later.year + 1))
    assert _cmd(client, dev, "unlock").status_code == 200


def test_android_launch_and_kill_by_package_name(
    client: TestClient, phone: tuple[str, FakeAdbRunner]
) -> None:
    dev, _ = phone
    assert _cmd(client, dev, "launch_app", {"app": "com.example.game"}).json()["status"] == "acked"
    assert _cmd(client, dev, "kill_app", {"app": "com.example.game"}).json()["status"] == "acked"
    bad = _cmd(client, dev, "launch_app", {"app": "not a package"})
    assert bad.json()["status"] == "failed"
    assert bad.json()["error"] == "invalid_package"


def test_windows_agents_cannot_unlock(client: TestClient, memory_bus: MemoryBus) -> None:
    start = client.post(
        "/devices/pair/start", json={"device_type": "laptop", "os": "windows"}, headers=AUTH
    )
    confirm = client.post(
        "/devices/pair/confirm",
        json={
            "code": start.json()["code"],
            "name": "HP",
            "capabilities": ["lock", "kill_app", "shutdown", "launch_app", "status"],
        },
    )
    dev = confirm.json()["device_id"]
    resp = _cmd(client, dev, "unlock")
    assert resp.status_code == 422
    assert resp.json()["detail"]["code"] == "unsupported_capability"


# ---------- upgrades ----------


def test_agent_heartbeat_updates_its_capabilities(
    client: TestClient, memory_bus: MemoryBus
) -> None:
    start = client.post(
        "/devices/pair/start", json={"device_type": "laptop", "os": "windows"}, headers=AUTH
    )
    confirm = client.post(
        "/devices/pair/confirm",
        json={"code": start.json()["code"], "name": "HP", "capabilities": ["lock", "status"]},
    )
    dev, token = confirm.json()["device_id"], confirm.json()["device_token"]
    memory_bus.publish(
        f"orb/devices/{dev}/state",
        {
            "token": token,
            "online": True,
            "battery": 50,
            "state": {},
            "capabilities": ["lock", "status", "kill_app", "shutdown", "not_an_action"],
        },
    )
    caps = set(client.get(f"/devices/{dev}", headers=AUTH).json()["capabilities"])
    assert caps == {"lock", "status", "kill_app", "shutdown"}


def test_refresh_fixed_capabilities_adds_missing_ones(client: TestClient) -> None:
    dev = _virtual(client)
    factory = client.app.state.session_factory  # type: ignore[attr-defined]
    with factory() as db:
        db.query(DeviceCapability).filter_by(device_id=dev, capability="kill_app").delete()
        db.commit()
        assert refresh_fixed_capabilities(db) == 1
        assert refresh_fixed_capabilities(db) == 0
    caps = client.get(f"/devices/{dev}", headers=AUTH).json()["capabilities"]
    assert "kill_app" in caps


def test_upgrade_schema_alters_the_mysql_risk_column() -> None:
    engine = MagicMock()
    engine.dialect.name = "mysql"
    conn = engine.begin.return_value.__enter__.return_value
    upgrade_schema(engine)
    sql = str(conn.execute.call_args[0][0])
    assert "MODIFY risk ENUM('safe','medium','high')" in sql


def test_upgrade_schema_does_nothing_on_sqlite() -> None:
    engine = MagicMock()
    engine.dialect.name = "sqlite"
    upgrade_schema(engine)
    engine.begin.assert_not_called()
