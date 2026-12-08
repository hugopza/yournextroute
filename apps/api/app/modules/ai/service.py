"""Single entry point to AI for the rest of the app.

Only the ``none`` provider exists for now (no paid services, PO decision).
A real provider is added by writing ``providers/<name>.py`` implementing
:class:`~app.modules.ai.provider.AIProvider`, extending the
``Settings.ai_provider`` literal and registering it in ``_PROVIDERS``. Budget
checks, prompt versioning, retries and ``ai_usage`` rows belong here when
that happens (ARCHITECTURE §7).
"""

from collections.abc import Callable

from pydantic import BaseModel

from app.core.config import Settings
from app.modules.ai.provider import AIProvider
from app.modules.ai.providers.none import NoneProvider

_PROVIDERS: dict[str, Callable[[], AIProvider]] = {"none": NoneProvider}


def get_provider(settings: Settings) -> AIProvider:
    factory = _PROVIDERS.get(settings.ai_provider)
    if factory is None:  # pragma: no cover - guarded by the Settings literal
        raise ValueError(f"Unknown AI provider {settings.ai_provider!r}")
    return factory()


class AIStatus(BaseModel):
    provider: str
    enabled: bool
    available_providers: list[str]
    note: str


def status(settings: Settings) -> AIStatus:
    provider = get_provider(settings)
    return AIStatus(
        provider=provider.name,
        enabled=provider.enabled,
        available_providers=sorted(_PROVIDERS),
        note=(
            "AI is disabled: CV tailoring and message drafts use deterministic "
            "rules and templates."
            if not provider.enabled
            else "AI provider active."
        ),
    )
