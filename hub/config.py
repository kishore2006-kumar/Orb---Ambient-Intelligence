"""Hub settings loaded from environment / .env file."""

from __future__ import annotations

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Friendly names for common Android apps. Any valid package name also works.
ANDROID_APP_ALIASES: dict[str, str] = {
    "chrome": "com.android.chrome",
    "youtube": "com.google.android.youtube",
    "settings": "com.android.settings",
}


class Settings(BaseSettings):
    """All configuration comes from environment variables (or .env)."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    hub_api_token: str = Field(default="", validate_default=True)
    database_url: str = "sqlite://"
    mqtt_host: str = "127.0.0.1"
    mqtt_port: int = 1883
    mqtt_username: str = "orb_hub"
    mqtt_password: str = ""
    command_timeout_seconds: float = 10.0
    pairing_code_ttl_seconds: int = 300
    adb_path: str = "adb"
    cors_origins: str = "http://localhost:5500,http://127.0.0.1:5500"
    # Key used to encrypt API keys stored for outside services (a Fernet key; see README)
    hub_secret_key: str = ""
    # Spoken commands that need a spoken "yes" first. Empty means no confirmation at all.
    confirm_actions: str = "shutdown,kill_app,unlock"
    # Hours to add to UTC when grouping commands by time of day (330 = India)
    local_utc_offset_minutes: int = 330

    @field_validator("hub_api_token")
    @classmethod
    def _token_must_be_set(cls, value: str) -> str:
        if not value or value.startswith("CHANGE_ME"):
            raise ValueError("Set HUB_API_TOKEN in .env to a long random string")
        return value

    @property
    def confirm_actions_set(self) -> frozenset[str]:
        return frozenset(a.strip() for a in self.confirm_actions.split(",") if a.strip())

    @property
    def cors_origins_list(self) -> list[str]:
        """Return CORS origins as a list."""
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


_settings: Settings | None = None


def get_settings() -> Settings:
    """Return the cached Settings singleton."""
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings


def reset_settings() -> None:
    """Reset cached settings (used in tests)."""
    global _settings
    _settings = None
