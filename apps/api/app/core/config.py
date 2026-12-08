from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

ROOT_ENV = Path(__file__).resolve().parents[4] / ".env"

RegistrationMode = Literal["closed", "open"]

# Environments that run on plain-HTTP localhost with throwaway data.
LOCAL_ENVS = frozenset({"development", "test"})


def _split_csv(value: str | list[str]) -> list[str]:
    if isinstance(value, str):
        return [item for part in value.split(",") if (item := part.strip())]
    return value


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
    # Host names (without port) under which the API itself is served. A request
    # whose Origin equals scheme://Host only counts as same-origin when the host
    # is listed here (defends against DNS rebinding). ``*`` allows any host.
    allowed_hosts: Annotated[list[str], NoDecode] = [
        "localhost",
        "127.0.0.1",
        "[::1]",
    ]

    # Auth
    # Only "closed" outside development/test: "open" answers differently for
    # existing and new emails (account enumeration) until invitations or email
    # verification exist.
    registration_mode: RegistrationMode = "closed"
    # One-time first-run setup token. Unset = random, generated at startup and
    # printed to the server console while no user exists.
    setup_token: SecretStr | None = None
    session_cookie_name: str = "ynr_session"
    session_ttl_days: int = 30
    # None = automatic: Secure unless APP_ENV is development or test (plain-HTTP
    # localhost). ``false`` is refused outside development/test.
    session_cookie_secure: bool | None = None
    login_max_failures: int = 5
    login_failure_window_seconds: int = 15 * 60
    # Registration attempts per client IP per window (successful or not).
    register_max_attempts: int = 10
    # Upper bound of tracked keys per rate-limit bucket (memory bound).
    rate_limit_max_keys: int = 10_000

    # Scheduler (ARCHITECTURE §6): off by default; one leader per database.
    scheduler_enabled: bool = False
    scheduler_tick_seconds: int = 60
    # Default polling interval for new source subscriptions.
    default_sync_interval_hours: int = 6
    # Background workers for "sync all my sources".
    sync_workers: int = 2

    # Private files (uploaded CVs, exported PDFs). The default ``<repo>/data``
    # is ignored by the root .gitignore (``data/``). Files are served only by
    # the authorised download endpoint.
    data_dir: Path = ROOT_ENV.parent / "data"
    cv_upload_max_bytes: int = 5 * 1024 * 1024
    cv_upload_max_pages: int = 10

    # AI provider (ARCHITECTURE §7). Only "none" exists: every feature has a
    # deterministic path and no paid service is called (PO decision, T-114).
    ai_provider: Literal["none"] = "none"

    @field_validator("cors_origins", "allowed_hosts", mode="before")
    @classmethod
    def parse_csv(cls, value: str | list[str]) -> list[str]:
        return _split_csv(value)

    @model_validator(mode="after")
    def refuse_unsafe_settings_outside_local(self) -> Self:
        if self.is_local:
            return self
        if self.session_cookie_secure is False:
            raise ValueError(
                "SESSION_COOKIE_SECURE=false is only allowed when APP_ENV is "
                "development or test."
            )
        if self.registration_mode == "open":
            raise ValueError(
                "REGISTRATION_MODE=open is only allowed when APP_ENV is development "
                "or test (it allows account enumeration)."
            )
        return self

    @property
    def is_local(self) -> bool:
        return self.app_env in LOCAL_ENVS

    @property
    def cookie_secure(self) -> bool:
        if self.session_cookie_secure is not None:
            return self.session_cookie_secure
        return not self.is_local
