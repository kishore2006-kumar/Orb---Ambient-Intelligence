"""Optional language model support (Gemini free tier or a local Ollama server).

The model only PROPOSES commands as JSON. Every proposal is validated against the same
safety rules as any other command before the hub runs it.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

import httpx

from hub.assistant.emotion import EMOTIONS
from hub.assistant.nlu import DeviceRef
from hub.services.safety import KNOWN_ACTIONS, validate_params

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
DEFAULT_MODELS = {"gemini": "gemini-flash-latest", "ollama": "llama3.2"}
DEFAULT_OLLAMA = "http://127.0.0.1:11434"
_MAX_COMMANDS = 5


class LlmError(Exception):
    """The language model could not be used."""


@dataclass
class LlmConfig:
    provider: str
    model: str
    endpoint: str | None = None
    api_key: str | None = None


@dataclass
class LlmPlan:
    reply: str
    emotion: str | None
    commands: list[tuple[str, str, dict[str, Any]]] = field(default_factory=list)


def _system_prompt(devices: list[DeviceRef]) -> str:
    listing = (
        "\n".join(
            f"- name: {d.name}; type: {d.type}; can: {', '.join(sorted(d.capabilities))}"
            for d in devices
        )
        or "- (no devices yet)"
    )
    return (
        "You are ORB, a voice assistant that controls the user's devices in one room.\n"
        "Answer with ONE JSON object and nothing else, shaped like:\n"
        '{"reply": "<short spoken reply>", "emotion": "<joy|anger|sadness|calm|love|surprise|'
        'fear|confusion|curiosity or null>", "commands": [{"device": "<exact device name>", '
        '"action": "<action>", "params": {}}]}\n'
        "Rules:\n"
        f"- Allowed actions: {', '.join(sorted(KNOWN_ACTIONS))}.\n"
        '- launch_app and kill_app need params {"app": "<name>"}. All other actions use {}.\n'
        "- Use only the devices listed below, and only actions that device can do.\n"
        "- If the user is only chatting or the request is unclear, return an empty commands "
        "list and a short helpful reply.\n"
        "- Never invent devices or actions.\n"
        f"Devices:\n{listing}"
    )


def redact_numbers(text: str) -> str:
    """Never send PINs or other long numbers to an outside service."""
    return re.sub(r"\d{4,}", "[number]", text)


def complete_json(config: LlmConfig, system: str, user: str) -> dict[str, Any]:
    """Call the configured provider and return the JSON object it produced."""
    try:
        if config.provider == "gemini":
            if not config.api_key:
                raise LlmError("api_key_missing")
            response = httpx.post(
                GEMINI_URL.format(model=config.model),
                headers={"x-goog-api-key": config.api_key},
                json={
                    "systemInstruction": {"parts": [{"text": system}]},
                    "contents": [{"role": "user", "parts": [{"text": user}]}],
                    "generationConfig": {
                        "responseMimeType": "application/json",
                        "temperature": 0.1,
                    },
                },
                timeout=25,
            )
            response.raise_for_status()
            text = response.json()["candidates"][0]["content"]["parts"][0]["text"]
        elif config.provider == "ollama":
            base = (config.endpoint or DEFAULT_OLLAMA).rstrip("/")
            response = httpx.post(
                f"{base}/api/chat",
                json={
                    "model": config.model,
                    "messages": [
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ],
                    "stream": False,
                    "format": "json",
                },
                timeout=60,
            )
            response.raise_for_status()
            text = response.json()["message"]["content"]
        else:
            raise LlmError("unsupported_provider")
        data = json.loads(text)
    except LlmError:
        raise
    except (httpx.HTTPError, KeyError, IndexError, ValueError, TypeError) as exc:
        raise LlmError(f"llm_failed: {type(exc).__name__}") from exc
    if not isinstance(data, dict):
        raise LlmError("llm_bad_output")
    return data


def interpret(config: LlmConfig, text: str, devices: list[DeviceRef]) -> LlmPlan:
    """Ask the model what to do, then keep only the parts that are valid and safe."""
    data = complete_json(config, _system_prompt(devices), redact_numbers(text))
    reply = data.get("reply")
    emotion = data.get("emotion")
    plan = LlmPlan(
        reply=reply.strip()[:300] if isinstance(reply, str) else "",
        emotion=emotion if isinstance(emotion, str) and emotion in EMOTIONS else None,
    )
    by_name = {d.name.lower(): d for d in devices}
    commands = data.get("commands")
    if not isinstance(commands, list):
        return plan
    for item in commands[:_MAX_COMMANDS]:
        if not isinstance(item, dict):
            continue
        device = by_name.get(str(item.get("device", "")).lower())
        action = item.get("action")
        raw_params = item.get("params")
        params: dict[str, Any] = raw_params if isinstance(raw_params, dict) else {}
        if device is None or not isinstance(action, str) or action not in KNOWN_ACTIONS:
            continue
        if action not in device.capabilities or validate_params(action, params) is not None:
            continue
        plan.commands.append((device.id, action, params))
    return plan
