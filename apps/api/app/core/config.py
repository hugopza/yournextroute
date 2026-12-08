from pathlib import Path
from typing import Annotated, Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

ROOT_ENV = Path(__file__).resolve().parents[4] / ".env"

RegistrationMode = Literal["closed", "open"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ROOT_ENV,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"

    # Owner/migrator connection: used by Alembic only (owns the tables).
    database_url: str | None = None
    # Runtime connection: non-owner role without BYPASSRLS (``ynr_app``).
    # The API refuses to use a connection whose role can bypass RLS.
    app_database_url: str | None = None

    cors_origins: Annotated[list[str], NoDecode] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]

    # Auth
    registration_mode: RegistrationMode = "closed"
    session_cookie_name: str = "ynr_session"
    session_ttl_days: int = 30
    # None = automatic: Secure unless APP_ENV is development or test (plain-HTTP
    # localhost). Set to true whenever the app is reached over HTTPS.
    session_cookie_secure: bool | None = None
    login_max_failures: int = 5
    login_failure_window_seconds: int = 15 * 60

    # Scheduler (ARCHITECTURE §6): off by default; one leader per database.
    scheduler_enabled: bool = False
    scheduler_tick_seconds: int = 60
    # Default polling interval for new source subscriptions.
    default_sync_interval_hours: int = 6
    # Background workers for "sync all my sources".
    sync_workers: int = 2

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: str | list[str]) -> list[str]:
        if isinstance(value, str):
            return [origin for part in value.split(",") if (origin := part.strip())]
        return value

    @property
    def cookie_secure(self) -> bool:
        if self.session_cookie_secure is not None:
            return self.session_cookie_secure
        return self.app_env not in {"development", "test"}
