"""Encryption for API keys stored in the database (Fernet, key from HUB_SECRET_KEY)."""

from __future__ import annotations

from cryptography.fernet import Fernet, InvalidToken

from hub.config import Settings


class SecretKeyError(Exception):
    """HUB_SECRET_KEY is missing or wrong; the message is an error code."""


def generate_key() -> str:
    """Make a new key. Put it in .env as HUB_SECRET_KEY and keep it safe."""
    return Fernet.generate_key().decode()


def _fernet(settings: Settings) -> Fernet:
    if not settings.hub_secret_key:
        raise SecretKeyError("secret_key_missing")
    try:
        return Fernet(settings.hub_secret_key.encode())
    except (ValueError, TypeError) as exc:
        raise SecretKeyError("secret_key_invalid") from exc


def encrypt(settings: Settings, plain: str) -> str:
    return _fernet(settings).encrypt(plain.encode()).decode()


def decrypt(settings: Settings, token: str) -> str:
    try:
        return _fernet(settings).decrypt(token.encode()).decode()
    except InvalidToken as exc:
        raise SecretKeyError("secret_key_invalid") from exc
