import re
import uuid
from datetime import datetime
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, SecretStr

from app.core.security.passwords import MAX_PASSWORD_LENGTH, MIN_PASSWORD_LENGTH

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _normalize_email(value: str) -> str:
    value = value.strip()
    if not _EMAIL_RE.match(value):
        raise ValueError("Enter a valid email address.")
    return value.lower()


def _check_password(value: SecretStr) -> SecretStr:
    length = len(value.get_secret_value())
    if length < MIN_PASSWORD_LENGTH:
        raise ValueError(f"Password must be at least {MIN_PASSWORD_LENGTH} characters.")
    if length > MAX_PASSWORD_LENGTH:
        raise ValueError(f"Password must be at most {MAX_PASSWORD_LENGTH} characters.")
    return value


def _check_timezone(value: str) -> str:
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError("Unknown IANA time zone.") from exc
    return value


Email = Annotated[str, Field(max_length=320), AfterValidator(_normalize_email)]
NewPassword = Annotated[SecretStr, AfterValidator(_check_password)]
TimeZoneName = Annotated[str, Field(max_length=64), AfterValidator(_check_timezone)]


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NewAccount(_Input):
    email: Email
    password: NewPassword
    display_name: Annotated[str, Field(min_length=1, max_length=200)] | None = None
    timezone: TimeZoneName = "UTC"


class SetupRequest(NewAccount):
    # One-time token printed to the server console at first start.
    setup_token: Annotated[SecretStr, Field(min_length=1, max_length=256)]


class RegisterRequest(NewAccount):
    pass


class PasswordChangeRequest(_Input):
    current_password: Annotated[SecretStr, Field(max_length=MAX_PASSWORD_LENGTH)]
    new_password: NewPassword


class LoginRequest(_Input):
    email: Annotated[str, Field(max_length=320)]
    password: Annotated[SecretStr, Field(max_length=MAX_PASSWORD_LENGTH)]


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    display_name: str | None
    timezone: str
    role: Literal["owner", "member"]
    created_at: datetime


class AuthStatus(BaseModel):
    setup_required: bool
    registration_open: bool


Theme = Literal["system", "light", "dark"]


class SettingsOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    theme: Theme
    followup_days: int
    sync_interval_hours: int
    ai_enabled: bool
    ai_monthly_budget_microusd: int
    updated_at: datetime


class SettingsUpdate(_Input):
    """Partial update: omitted fields are left unchanged."""

    theme: Theme | None = None
    followup_days: Annotated[int, Field(ge=1, le=90)] | None = None
    sync_interval_hours: Annotated[int, Field(ge=1, le=168)] | None = None
    ai_enabled: bool | None = None
    ai_monthly_budget_microusd: Annotated[int, Field(ge=0)] | None = None
