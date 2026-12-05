"""Rule-based understanding of short device commands (free, offline, instant).

It turns text such as 'lock my laptop' or 'open chrome on the phone' into an action,
its parameters and the devices it applies to. Anything it cannot handle can be passed
to an optional language model (see hub/assistant/llm.py).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

_YES = {
    "yes",
    "yeah",
    "yep",
    "yup",
    "confirm",
    "confirmed",
    "sure",
    "proceed",
    "do it",
    "go ahead",
    "yes please",
    "ok do it",
    "okay do it",
}
_NO = {
    "no",
    "nope",
    "cancel",
    "never mind",
    "nevermind",
    "abort",
    "don't",
    "do not",
    "no thanks",
    "stop",
}

# type word -> device types it can mean
_TYPE_WORDS: dict[str, tuple[str, ...]] = {
    "phone": ("phone",),
    "mobile": ("phone",),
    "smartphone": ("phone",),
    "tablet": ("tablet",),
    "ipad": ("tablet",),
    "laptop": ("laptop",),
    "notebook": ("laptop",),
    "pc": ("pc",),
    "desktop": ("pc",),
    "computer": ("pc", "laptop"),
}
_ALL = re.compile(r"\b(all|everything|every device|all devices|all of them)\b")

# Order matters: more specific patterns come first.
_ACTIONS: list[tuple[str, re.Pattern[str]]] = [
    ("unlock", re.compile(r"\bunlock\b")),
    ("lock", re.compile(r"\block\b")),
    (
        "shutdown",
        re.compile(
            r"\b(shut ?down|power off|turn off (the |my )?(laptop|pc|computer|desktop)"
            r"|turn (the |my )?(laptop|pc|computer|desktop) off)\b"
        ),
    ),
    ("sleep", re.compile(r"\b(sleep|hibernate|suspend)\b")),
    ("wake", re.compile(r"\bwake( up)?\b")),
    ("unmute", re.compile(r"\bunmute\b")),
    ("mute", re.compile(r"\b(mute|silence|silent)\b")),
    (
        "volume_up",
        re.compile(r"\b(volume up|louder|turn (it )?up|(increase|raise) (the )?volume)\b"),
    ),
    (
        "volume_down",
        re.compile(
            r"\b(volume down|quieter|softer|turn (it )?down"
            r"|(decrease|lower|reduce) (the )?volume)\b"
        ),
    ),
    ("kill_app", re.compile(r"\b(close|kill|quit|terminate|force close)\s+(?P<app>.+)")),
    ("launch_app", re.compile(r"\b(open|launch|start|run)\s+(?P<app>.+)")),
    ("status", re.compile(r"\b(status|battery|charge)\b")),
]
_PIN = re.compile(r"\b(?:pin|passcode|code)\b(?:\s+(?:is|number))?\s*(?P<pin>\d[\d\s-]{2,20}\d)")
_FILLER_LEAD = re.compile(r"^(the|my|a|an)\s+")
_FILLER_TAIL = re.compile(r"\s+(app|application|program|please|now|for me)$")


@dataclass
class DeviceRef:
    id: str
    name: str
    type: str
    capabilities: frozenset[str] = frozenset()


@dataclass
class Parsed:
    kind: str  # 'command', 'confirm_yes', 'confirm_no' or 'none'
    action: str | None = None
    params: dict[str, Any] = field(default_factory=dict)
    target_ids: list[str] = field(default_factory=list)
    missing: str | None = None  # 'device' or 'app' when the sentence is incomplete


def _normalise(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower().strip().strip(".!?,;: "))


def find_targets(text: str, devices: list[DeviceRef]) -> list[str]:
    """Return the ids of the devices the sentence talks about."""
    if _ALL.search(text):
        return [d.id for d in devices]
    found: list[str] = []
    for device in devices:
        if re.search(r"\b" + re.escape(device.name.lower()) + r"\b", text):
            found.append(device.id)
    if found:
        return found
    wanted_types: set[str] = set()
    for word, types in _TYPE_WORDS.items():
        if re.search(r"\b" + word + r"s?\b", text):
            wanted_types.update(types)
    return [d.id for d in devices if d.type in wanted_types]


def _clean_app(raw: str, devices: list[DeviceRef]) -> str:
    phrase = re.split(r"\s+(?:on|in|from|at)\s+", raw, maxsplit=1)[0]
    for device in devices:
        phrase = re.sub(r"\b" + re.escape(device.name.lower()) + r"\b", " ", phrase)
    for word in _TYPE_WORDS:
        phrase = re.sub(r"\b" + word + r"s?\b", " ", phrase)
    phrase = re.sub(r"\s+", " ", phrase).strip()
    previous = None
    while previous != phrase:
        previous = phrase
        phrase = _FILLER_LEAD.sub("", phrase)
        phrase = _FILLER_TAIL.sub("", phrase).strip()
    return phrase


def parse(text: str, devices: list[DeviceRef]) -> Parsed:
    """Understand one spoken or typed sentence."""
    spoken = _normalise(text)
    if spoken in _YES:
        return Parsed(kind="confirm_yes")
    if spoken in _NO:
        return Parsed(kind="confirm_no")

    for action, pattern in _ACTIONS:
        match = pattern.search(spoken)
        if match is None:
            continue
        params: dict[str, Any] = {}
        if action in ("launch_app", "kill_app"):
            app = _clean_app(match.group("app"), devices)
            if not app:
                return Parsed(kind="command", action=action, missing="app")
            params = {"app": app}
        elif action == "unlock":
            pin_match = _PIN.search(spoken)
            if pin_match:
                params = {"pin": re.sub(r"[\s-]", "", pin_match.group("pin"))}
        targets = find_targets(spoken, devices)
        if action == "status" and not targets:
            targets = [d.id for d in devices]
        if not targets:
            return Parsed(kind="command", action=action, params=params, missing="device")
        return Parsed(kind="command", action=action, params=params, target_ids=targets)
    return Parsed(kind="none")
