"""ORB Hub — FastAPI application factory."""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import sessionmaker

from hub import clock
from hub.api import assistant as assistant_router
from hub.api import commands as commands_router
from hub.api import devices as devices_router
from hub.api import health as health_router
from hub.api import providers as providers_router
from hub.api import room as room_router
from hub.api import voice as voice_router
from hub.api import ws as ws_router
from hub.api.errors import register_error_handlers
from hub.api.ws import make_sync_broadcast
from hub.bus.base import MessageBus
from hub.bus.mqtt_bus import MqttBus
from hub.config import Settings, get_settings
from hub.db.models import Base, Device, Profile
from hub.db.session import make_engine, reset_engine, upgrade_schema
from hub.drivers.registry import init_default_drivers
from hub.services.devices import refresh_fixed_capabilities

logger = logging.getLogger(__name__)


def _sync_capabilities(db: Any, device: Device, reported: Any) -> None:
    """Let an agent update its own capability list (so upgrades need no re-pairing)."""
    from hub.db.models import DeviceCapability
    from hub.services.safety import KNOWN_ACTIONS

    if not isinstance(reported, list) or not reported:
        return
    wanted = {c for c in reported if isinstance(c, str) and c in KNOWN_ACTIONS}
    if not wanted:
        return
    current = {c.capability for c in device.capabilities}
    for capability in current - wanted:
        db.query(DeviceCapability).filter_by(device_id=device.id, capability=capability).delete()
    for capability in wanted - current:
        db.add(DeviceCapability(device_id=device.id, capability=capability))


def _ensure_owner_profile(session_factory: sessionmaker) -> None:  # type: ignore[type-arg]
    """Create the owner profile if it doesn't exist."""
    db = session_factory()
    try:
        from hub import clock

        existing = db.query(Profile).filter_by(name="owner").first()
        if existing is None:
            profile = Profile(name="owner", pin_hash=None, created_at=clock.utcnow())
            db.add(profile)
            db.commit()
            logger.info("Created owner profile")
    finally:
        db.close()


def create_app(
    settings: Settings | None = None,
    bus: MessageBus | None = None,
    adb_runner: Any = None,
) -> FastAPI:
    """Application factory. Pass settings/bus/adb_runner for testing."""
    s = settings or get_settings()

    # Reset engine so each test gets a fresh one
    if settings is not None:
        reset_engine()

    engine = make_engine(s.database_url)

    session_factory: sessionmaker = sessionmaker(  # type: ignore[type-arg]
        autocommit=False, autoflush=False, bind=engine
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
        # Create tables
        Base.metadata.create_all(engine)
        upgrade_schema(engine)
        _ensure_owner_profile(session_factory)
        with session_factory() as upgrade_db:
            refresh_fixed_capabilities(upgrade_db)

        # Message bus: the real MQTT bus unless one is injected (tests pass a MemoryBus).
        actual_bus: MessageBus = bus if bus is not None else MqttBus(s)
        actual_bus.start()
        logger.info("Message bus started (%s)", type(actual_bus).__name__)

        # WebSocket broadcast, drivers, and bus subscriptions
        sync_broadcast = make_sync_broadcast(asyncio.get_event_loop())
        app.state.broadcast = sync_broadcast
        app.state.bus = actual_bus
        init_default_drivers(bus=actual_bus, settings=s, adb_runner=adb_runner)
        _setup_subscriptions(actual_bus, session_factory, sync_broadcast, s)
        _subscribe_room(app, actual_bus, sync_broadcast)

        yield

        actual_bus.stop()
        engine.dispose()

    app = FastAPI(title="ORB Hub", version="0.1.0", lifespan=lifespan)

    # Store state
    app.state.settings = s
    app.state.session_factory = session_factory
    app.state.adb_runner = adb_runner
    app.state.room = {}
    app.state.bus = None

    # CORS
    app.add_middleware(
        CORSMiddleware,
        allow_origins=s.cors_origins_list,
        allow_methods=["GET", "POST", "PUT", "DELETE"],
        allow_headers=["X-Hub-Token", "Content-Type"],
    )

    # Routers
    app.include_router(health_router.router)
    app.include_router(devices_router.router)
    app.include_router(commands_router.router)
    app.include_router(ws_router.router)
    app.include_router(assistant_router.router)
    app.include_router(providers_router.router)
    app.include_router(voice_router.router)
    app.include_router(room_router.router)

    # The web interface (orb, dashboard, voice) is served by the hub itself
    web_dir = Path(__file__).parent / "web"
    if web_dir.is_dir():
        app.mount("/ui", StaticFiles(directory=str(web_dir), html=True), name="ui")

    @app.get("/", include_in_schema=False)
    def root() -> RedirectResponse:
        return RedirectResponse("/ui/")

    # Error handlers
    register_error_handlers(app)

    return app


_ROOM_ID = re.compile(r"^[a-z0-9_-]{1,32}$")


def _subscribe_room(app: FastAPI, bus: MessageBus, broadcast: Any) -> None:
    """Keep the latest sensor readings from ESP32 room nodes."""

    def on_room(topic: str, payload: dict[str, Any]) -> None:
        parts = topic.split("/")
        if len(parts) != 4 or not _ROOM_ID.match(parts[2]):
            return
        clean: dict[str, Any] = {}
        for key in ("temperature", "humidity", "light"):
            value = payload.get(key)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                clean[key] = round(float(value), 1)
        motion = payload.get("motion")
        if isinstance(motion, (bool, int)):
            clean["motion"] = bool(motion)
        relays = payload.get("relays")
        if isinstance(relays, list):
            clean["relays"] = [bool(r) for r in relays[:8]]
        clean["updated"] = clock.utcnow().isoformat()
        app.state.room[parts[2]] = clean
        try:
            broadcast("room_state", {"room": parts[2], **clean})
        except Exception:
            logger.debug("Could not broadcast room state", exc_info=True)

    bus.subscribe("orb/rooms/+/sensors", on_room)


def _setup_subscriptions(
    bus: MessageBus,
    session_factory: Any,
    sync_broadcast: Any,
    settings: Settings,
) -> None:
    """Subscribe to MQTT topics for ack and state messages."""
    import hashlib

    from hub import clock
    from hub.db.models import Device, DeviceStatus, DriverKind
    from hub.drivers.registry import get_driver

    def _sha256(token: str) -> str:
        return hashlib.sha256(token.encode()).hexdigest()

    def on_ack(topic: str, payload: dict[str, Any]) -> None:
        parts = topic.split("/")
        if len(parts) < 4:
            return
        device_id = parts[2]
        token = payload.get("token", "")
        if not isinstance(token, str):
            return

        db = session_factory()
        try:
            device = db.get(Device, device_id)
            if device is None:
                return
            if device.token_hash and _sha256(token) != device.token_hash:
                logger.warning("Ack token mismatch for device %s", device_id)
                return
        finally:
            db.close()

        # Delegate to driver
        try:
            driver = get_driver(DriverKind.windows_agent)
            from hub.drivers.windows_agent import WindowsAgentDriver

            if isinstance(driver, WindowsAgentDriver):
                driver.on_ack(topic, payload)
        except KeyError:
            pass

    def on_state(topic: str, payload: dict[str, Any]) -> None:
        parts = topic.split("/")
        if len(parts) < 4:
            return
        device_id = parts[2]
        token = payload.get("token", "")
        if not isinstance(token, str):
            return

        db = session_factory()
        try:
            device = db.get(Device, device_id)
            if device is None:
                return
            if device.token_hash and _sha256(token) != device.token_hash:
                logger.warning("State token mismatch for device %s", device_id)
                return

            old_state = dict(device.state_json or {})
            new_state_data = payload.get("state", {})
            new_state = dict(old_state)
            if isinstance(new_state_data, dict):
                new_state.update(new_state_data)

            online = payload.get("online", True)
            device.status = DeviceStatus.online if online else DeviceStatus.offline
            battery = payload.get("battery")
            if battery is not None:
                device.battery = battery
            device.state_json = new_state
            device.last_seen = clock.utcnow()
            _sync_capabilities(db, device, payload.get("capabilities"))

            state_changed = new_state != old_state
            if state_changed:
                from hub.services.events import write_event

                write_event(db, device_id=device_id, kind="state_changed", payload=new_state)

            db.commit()
            db.refresh(device)

            if sync_broadcast:
                sync_broadcast("device_state", device)

        except Exception:  # noqa: BLE001
            logger.exception("Error processing state for device %s", device_id)
            db.rollback()
        finally:
            db.close()

    bus.subscribe("orb/devices/+/ack", on_ack)
    bus.subscribe("orb/devices/+/state", on_state)
