"""Saving and loading which outside services ORB uses. Keys are stored encrypted."""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy.orm import Session

from hub import clock
from hub.assistant.llm import DEFAULT_MODELS, LlmConfig
from hub.config import Settings
from hub.db.models import ProviderSetting
from hub.providers import crypto
from hub.providers.tts import DEFAULT_TTS_MODEL, TtsConfig

PURPOSES: dict[str, set[str]] = {"llm": {"gemini", "ollama"}, "tts": {"browser", "elevenlabs"}}
NEEDS_KEY = {"gemini", "elevenlabs"}
_VOICE_RE = re.compile(r"^[A-Za-z0-9]{10,40}$")


def get(db: Session, purpose: str) -> ProviderSetting | None:
    return db.get(ProviderSetting, purpose)


def public_view(row: ProviderSetting) -> dict[str, Any]:
    """What may be shown to the UI. The key itself is never returned."""
    return {
        "purpose": row.purpose,
        "provider": row.provider,
        "model": row.model,
        "voice": row.voice,
        "endpoint": row.endpoint,
        "has_key": bool(row.encrypted_key),
        "updated_at": row.updated_at.isoformat(),
    }


def list_public(db: Session) -> list[dict[str, Any]]:
    return [public_view(r) for r in db.query(ProviderSetting).order_by(ProviderSetting.purpose)]


def upsert(
    db: Session,
    settings: Settings,
    purpose: str,
    provider: str,
    model: str | None,
    voice: str | None,
    endpoint: str | None,
    api_key: str | None,
) -> ProviderSetting:
    """Create or update a provider setting. Raises ValueError(code) for bad input."""
    if provider not in PURPOSES.get(purpose, set()):
        raise ValueError("provider_not_supported")
    if endpoint and not re.match(r"^https?://", endpoint):
        raise ValueError("invalid_endpoint")
    if voice and not _VOICE_RE.match(voice):
        raise ValueError("invalid_voice")

    row = get(db, purpose)
    encrypted = row.encrypted_key if row else None
    if provider in NEEDS_KEY:
        if api_key:
            encrypted = crypto.encrypt(settings, api_key.strip())
        if not encrypted:
            raise ValueError("api_key_required")
    else:
        encrypted = None
    default_model = DEFAULT_MODELS.get(provider) or (
        DEFAULT_TTS_MODEL if provider == "elevenlabs" else None
    )
    if row is None:
        row = ProviderSetting(purpose=purpose)
        db.add(row)
    row.provider = provider
    row.model = model or default_model
    row.voice = voice
    row.endpoint = endpoint
    row.encrypted_key = encrypted
    row.updated_at = clock.utcnow()
    db.commit()
    return row


def delete(db: Session, purpose: str) -> bool:
    row = get(db, purpose)
    if row is None:
        return False
    db.delete(row)
    db.commit()
    return True


def load_llm_config(db: Session, settings: Settings) -> LlmConfig | None:
    row = get(db, "llm")
    if row is None:
        return None
    key = crypto.decrypt(settings, row.encrypted_key) if row.encrypted_key else None
    return LlmConfig(
        provider=row.provider,
        model=row.model or DEFAULT_MODELS.get(row.provider, ""),
        endpoint=row.endpoint,
        api_key=key,
    )


def load_tts_config(db: Session, settings: Settings) -> TtsConfig | None:
    row = get(db, "tts")
    if row is None:
        return None
    key = crypto.decrypt(settings, row.encrypted_key) if row.encrypted_key else None
    return TtsConfig(
        provider=row.provider,
        model=row.model or DEFAULT_TTS_MODEL,
        voice=row.voice,
        api_key=key,
    )
