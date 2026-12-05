"""Text to speech through ElevenLabs (optional; the browser voice is the free default)."""

from __future__ import annotations

from dataclasses import dataclass

import httpx

DEFAULT_TTS_MODEL = "eleven_multilingual_v2"


class TtsError(Exception):
    """Speech could not be produced; the message is an error code."""


@dataclass
class TtsConfig:
    provider: str
    model: str
    voice: str | None
    api_key: str | None


def synthesize(config: TtsConfig, text: str) -> tuple[bytes, str]:
    """Return (audio bytes, media type) for the text."""
    if config.provider != "elevenlabs":
        raise TtsError("tts_not_configured")
    if not config.api_key or not config.voice:
        raise TtsError("tts_incomplete")
    try:
        response = httpx.post(
            f"https://api.elevenlabs.io/v1/text-to-speech/{config.voice}",
            headers={"xi-api-key": config.api_key, "Accept": "audio/mpeg"},
            json={"text": text[:500], "model_id": config.model},
            timeout=30,
        )
        response.raise_for_status()
    except httpx.HTTPError as exc:
        raise TtsError(f"tts_failed: {type(exc).__name__}") from exc
    return response.content, "audio/mpeg"
