"""Room sensors and relays (ESP32 room node over MQTT)."""

from __future__ import annotations

import re
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from hub.api.deps import require_hub_token

router = APIRouter()
_ROOM_ID = re.compile(r"^[a-z0-9_-]{1,32}$")
MAX_RELAYS = 8


class RelayIn(BaseModel):
    on: bool


@router.get("/room", dependencies=[Depends(require_hub_token)])
def room_state(request: Request) -> dict[str, Any]:
    """Latest readings from every room node: temperature, humidity, motion, light, relays."""
    return dict(request.app.state.room)


@router.post("/room/{room_id}/relays/{channel}", dependencies=[Depends(require_hub_token)])
def set_relay(request: Request, room_id: str, channel: int, body: RelayIn) -> dict[str, Any]:
    if not _ROOM_ID.match(room_id) or not 0 <= channel < MAX_RELAYS:
        raise HTTPException(422, {"code": "invalid_params", "message": "Bad room or relay."})
    bus = getattr(request.app.state, "bus", None)
    if bus is None:
        raise HTTPException(503, {"code": "bus_unavailable", "message": "No message bus."})
    bus.publish(f"orb/rooms/{room_id}/relay/{channel}/set", {"on": body.on})
    return {"ok": True, "room": room_id, "channel": channel, "on": body.on}
