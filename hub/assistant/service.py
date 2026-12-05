"""The assistant brain: one sentence in, actions and a spoken reply out."""

from __future__ import annotations

import logging
import threading
import time
import uuid
from collections.abc import Callable
from typing import Any

from sqlalchemy.orm import Session

from hub.assistant import llm as llm_mod
from hub.assistant.emotion import detect_emotion
from hub.assistant.nlu import DeviceRef, parse
from hub.config import Settings
from hub.db.models import CommandSource
from hub.providers import store
from hub.services import commands as commands_svc
from hub.services import devices as devices_svc

logger = logging.getLogger(__name__)

Plan = list[tuple[str, str, dict[str, Any]]]  # (device id, action, params)

_CONFIRM_TTL_SECONDS = 30.0
_pending: dict[str, tuple[Plan, float]] = {}
_pending_lock = threading.Lock()

_VERBS = {
    "lock": "Locking",
    "unlock": "Unlocking",
    "sleep": "Putting to sleep",
    "wake": "Waking",
    "mute": "Muting",
    "unmute": "Unmuting",
    "volume_up": "Raising the volume on",
    "volume_down": "Lowering the volume on",
    "shutdown": "Shutting down",
    "status": "Checking",
    "launch_app": "Opening {app} on",
    "kill_app": "Closing {app} on",
}
_LABELS = {
    "lock": "lock",
    "unlock": "unlock",
    "sleep": "put to sleep",
    "wake": "wake",
    "mute": "mute",
    "unmute": "unmute",
    "volume_up": "raise the volume of",
    "volume_down": "lower the volume of",
    "shutdown": "shut down",
    "status": "check",
    "launch_app": "open {app} on",
    "kill_app": "close {app} on",
}
_REASONS = {
    "device_offline": "it is offline",
    "timeout": "it did not answer in time",
    "unsupported_capability": "it cannot do that",
    "adb_not_found": "adb is not installed on the hub",
    "unlock_failed": "the unlock did not work",
    "invalid_package": "that is not a valid Android app name",
    "process_not_found": "that program is not running",
    "protected_process": "that program is protected",
    "too_many_attempts": "there were too many unlock attempts, so wait a few minutes",
    "invalid_params": "the request was not valid",
}


def _refs(db: Session) -> list[DeviceRef]:
    return [
        DeviceRef(
            id=d.id,
            name=d.name,
            type=str(d.type),
            capabilities=frozenset(devices_svc.get_device_capabilities(d)),
        )
        for d in devices_svc.list_devices(db)
    ]


def _fill(template: str, params: dict[str, Any]) -> str:
    return template.format(app=params.get("app", "")) if "{app}" in template else template


def _join(names: list[str]) -> str:
    names = [f"the {n}" for n in names]
    if len(names) <= 1:
        return "".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]


def _describe(plan: Plan, by_id: dict[str, DeviceRef]) -> str:
    groups: dict[tuple[str, str], list[str]] = {}
    for device_id, action, params in plan:
        name = by_id[device_id].name if device_id in by_id else device_id
        groups.setdefault((action, str(params.get("app", ""))), []).append(name)
    sentences = []
    for (action, app), names in groups.items():
        sentences.append(f"{_fill(_VERBS[action], {'app': app})} {_join(names)}.")
    return " ".join(sentences)


def _store_pending(session_id: str, plan: Plan) -> None:
    with _pending_lock:
        _pending[session_id] = (plan, time.monotonic() + _CONFIRM_TTL_SECONDS)


def _pop_pending(session_id: str) -> Plan | None:
    with _pending_lock:
        item = _pending.pop(session_id, None)
    if item is None or item[1] < time.monotonic():
        return None
    return item[0]


def _execute(
    db: Session,
    plan: Plan,
    by_id: dict[str, DeviceRef],
    broadcast: Callable[[str, Any], None] | None,
) -> list[dict[str, Any]]:
    bulk_id = str(uuid.uuid4()) if len(plan) > 1 else None
    results: list[dict[str, Any]] = []
    for device_id, action, params in plan:
        ref = by_id.get(device_id)
        name = ref.name if ref else device_id
        entry = {
            "device_id": device_id,
            "device": name,
            "action": action,
            "params": {k: v for k, v in params.items() if k != "pin"},
        }
        if ref is not None and action not in ref.capabilities:
            results.append({**entry, "status": "failed", "error": "unsupported_capability"})
            continue
        try:
            command = commands_svc.submit(
                db, device_id, action, params, CommandSource.voice, bulk_id, broadcast
            )
            results.append({**entry, "status": str(command.status), "error": command.error})
        except Exception as exc:
            logger.warning("Voice command %s on %s failed: %s", action, name, exc)
            results.append({**entry, "status": "failed", "error": str(exc) or "internal_error"})
    return results


def _status_sentence(db: Session, device_id: str) -> str:
    device = devices_svc.get_device(db, device_id)
    if device is None:
        return ""
    battery = f" with {device.battery}% battery" if device.battery is not None else ""
    return f"The {device.name} is {device.status}{battery}."


def _compose(db: Session, results: list[dict[str, Any]]) -> str:
    sentences: list[str] = []
    ok_groups: dict[tuple[str, str], list[str]] = {}
    for r in results:
        if r["status"] == "acked":
            if r["action"] == "status":
                sentences.append(_status_sentence(db, r["device_id"]))
            else:
                key = (r["action"], str(r["params"].get("app", "")))
                ok_groups.setdefault(key, []).append(r["device"])
    for (action, app), names in ok_groups.items():
        sentences.append(f"{_fill(_VERBS[action], {'app': app})} {_join(names)}.")
    for r in results:
        if r["status"] != "acked":
            reason = _REASONS.get(
                r["error"] or "", (r["error"] or "something went wrong").replace("_", " ")
            )
            label = _fill(_LABELS[r["action"]], r["params"])
            sentences.append(f"I could not {label} the {r['device']}: {reason}.")
    return " ".join(s for s in sentences if s)


def _run_plan(
    db: Session,
    plan: Plan,
    by_id: dict[str, DeviceRef],
    broadcast: Callable[[str, Any], None] | None,
    base: dict[str, Any],
    detected: str | None,
) -> dict[str, Any]:
    results = _execute(db, plan, by_id, broadcast)
    all_ok = all(r["status"] == "acked" for r in results)
    return {
        **base,
        "reply": _compose(db, results),
        "results": [{k: v for k, v in r.items() if k != "device_id"} for r in results],
        "orb_emotion": (detected or "joy") if all_ok else "confusion",
    }


def _ask_llm(
    db: Session, settings: Settings, text: str, refs: list[DeviceRef]
) -> llm_mod.LlmPlan | None:
    try:
        config = store.load_llm_config(db, settings)
        if config is None:
            return None
        return llm_mod.interpret(config, text, refs)
    except Exception as exc:
        logger.warning("Language model unavailable: %s", exc)
        return None


def handle_utterance(
    db: Session,
    settings: Settings,
    text: str,
    session_id: str,
    broadcast: Callable[[str, Any], None] | None = None,
) -> dict[str, Any]:
    """Understand one sentence, run any commands in it and build the reply."""
    detected, confidence = detect_emotion(text)
    refs = _refs(db)
    by_id = {r.id: r for r in refs}
    base: dict[str, Any] = {
        "detected_emotion": detected,
        "confidence": confidence,
        "results": [],
        "needs_confirmation": False,
        "understood": True,
    }

    def say(reply: str, emotion: str, understood: bool = True) -> dict[str, Any]:
        return {**base, "reply": reply, "orb_emotion": emotion, "understood": understood}

    parsed = parse(text, refs)
    if parsed.kind in ("confirm_yes", "confirm_no"):
        waiting = _pop_pending(session_id)
        if waiting is None:
            return say("There is nothing waiting for your confirmation.", "calm", False)
        if parsed.kind == "confirm_no":
            return say("Okay, cancelled.", "calm")
        return _run_plan(db, waiting, by_id, broadcast, base, detected)

    plan: Plan | None = None
    if parsed.kind == "command":
        if parsed.missing == "device":
            names = ", ".join(r.name for r in refs) or "none yet"
            return say(f"Which device? You have: {names}.", "curiosity", False)
        if parsed.missing == "app":
            return say("Which app do you mean?", "curiosity", False)
        if parsed.action is None:
            return say("I did not understand that.", "confusion", False)
        plan = [(tid, parsed.action, dict(parsed.params)) for tid in parsed.target_ids]
    else:
        suggestion = _ask_llm(db, settings, text, refs)
        if suggestion is not None:
            if not suggestion.commands:
                reply = suggestion.reply or "I am not sure how to help with that."
                return say(
                    reply, suggestion.emotion or detected or "curiosity", bool(suggestion.reply)
                )
            plan = suggestion.commands
    if plan is None:
        return say(
            "I did not understand that. Try: lock my laptop, mute the phone, or open chrome.",
            "confusion",
            False,
        )

    if any(action in settings.confirm_actions_set for _, action, _ in plan):
        _store_pending(session_id, plan)
        question = f"Please confirm: {_describe(plan, by_id)} Say yes to continue or no to cancel."
        return {**say(question, "curiosity"), "needs_confirmation": True}
    return _run_plan(db, plan, by_id, broadcast, base, detected)
