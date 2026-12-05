"""Safety layer: action validation, risk classification and parameter checks."""

from __future__ import annotations

import re
from typing import Any

from hub.db.models import Risk

# All valid actions (case-sensitive)
KNOWN_ACTIONS: frozenset[str] = frozenset(
    [
        "lock",
        "unlock",
        "sleep",
        "wake",
        "mute",
        "unmute",
        "volume_up",
        "volume_down",
        "launch_app",
        "kill_app",
        "shutdown",
        "status",
    ]
)

# Risk tiers. HIGH actions can run programs, stop programs, power a device off or unlock it.
_SAFE_ACTIONS: frozenset[str] = frozenset(
    ["status", "wake", "mute", "unmute", "volume_up", "volume_down"]
)
_MEDIUM_ACTIONS: frozenset[str] = frozenset(["lock", "sleep"])
_HIGH_ACTIONS: frozenset[str] = frozenset(["launch_app", "kill_app", "shutdown", "unlock"])

_MAX_APP_LENGTH = 260
_PIN_RE = re.compile(r"^[0-9]{4,16}$")


def get_risk(action: str) -> Risk:
    """Return the Risk tier for a known action. The caller must ensure the action is known."""
    if action in _HIGH_ACTIONS:
        return Risk.high
    if action in _MEDIUM_ACTIONS:
        return Risk.medium
    return Risk.safe


def validate_action(action: str) -> str | None:
    """Return None if the action is valid, or an error code string if not."""
    if action not in KNOWN_ACTIONS:
        return "unknown_action"
    return None


def _valid_app(value: Any) -> bool:
    """An app is any non-blank printable text of up to 260 characters.

    Windows treats it like the Run box (Win+R): program names, paths and links such as
    ms-settings: all work. Android devices apply their own, stricter package-name check.
    """
    return (
        isinstance(value, str)
        and 0 < len(value) <= _MAX_APP_LENGTH
        and value.strip() != ""
        and value.isprintable()
    )


def validate_params(action: str, params: dict[str, Any]) -> str | None:
    """Validate params for the given action. Returns None if valid, else an error code."""
    if action in ("launch_app", "kill_app"):
        if set(params.keys()) != {"app"} or not _valid_app(params.get("app")):
            return "invalid_params"
        return None

    if action == "unlock":
        # Optional numeric PIN (digits only). It is never stored or logged.
        if params == {}:
            return None
        pin = params.get("pin")
        if set(params.keys()) == {"pin"} and isinstance(pin, str) and _PIN_RE.match(pin):
            return None
        return "invalid_params"

    # All other actions: params must be exactly {}
    if params != {}:
        return "invalid_params"
    return None


def redact_params(params: dict[str, Any]) -> dict[str, Any]:
    """Return a copy that is safe to store, log or broadcast (secrets replaced by ***)."""
    return {key: ("***" if key == "pin" else value) for key, value in params.items()}
