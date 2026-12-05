"""Habit suggestions: repeated commands at the same time of day become routine ideas."""

from __future__ import annotations

import json
from datetime import timedelta
from typing import Any

from sqlalchemy.orm import Session

from hub import clock
from hub.config import Settings
from hub.db.models import Command, CommandStatus, Device


def suggest_routines(
    db: Session, settings: Settings, days: int = 30, min_days: int = 3, limit: int = 5
) -> list[dict[str, Any]]:
    """Find actions done at about the same hour on at least `min_days` different days."""
    cutoff = clock.utcnow() - timedelta(days=days)
    offset = timedelta(minutes=settings.local_utc_offset_minutes)
    rows = (
        db.query(Command)
        .filter(
            Command.status == CommandStatus.acked,
            Command.created_at >= cutoff,
            Command.device_id.isnot(None),
            Command.action != "status",
        )
        .limit(5000)
        .all()
    )
    seen: dict[tuple[str, str, str, int], set[str]] = {}
    for row in rows:
        local = row.created_at + offset
        key = (str(row.device_id), row.action, json.dumps(row.params, sort_keys=True), local.hour)
        seen.setdefault(key, set()).add(local.date().isoformat())

    suggestions: list[dict[str, Any]] = []
    for (device_id, action, params_json, hour), dates in seen.items():
        if len(dates) < min_days:
            continue
        device = db.get(Device, device_id)
        if device is None:
            continue
        suggestions.append(
            {
                "device": device.name,
                "action": action,
                "params": json.loads(params_json),
                "hour": hour,
                "days": len(dates),
                "text": (
                    f"You often run {action.replace('_', ' ')} on the {device.name} "
                    f"around {hour:02d}:00 ({len(dates)} days). Make it a routine?"
                ),
            }
        )
    suggestions.sort(key=lambda s: int(s["days"]), reverse=True)
    return suggestions[:limit]
