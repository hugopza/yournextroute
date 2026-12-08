"""One-time first-run setup token.

Without it, any client that reaches a fresh instance before its owner could
claim the owner account. The token is ``SETUP_TOKEN`` when configured,
otherwise 192 random bits generated per process. While no user exists it is
printed to the server console at startup; ``POST /api/v1/auth/setup`` requires
it. Once an account exists setup is impossible anyway (409), token or not.

Alternative without the web flow: ``uv run python -m app.scripts.create_owner``.
"""

import hmac
import logging
import secrets
import sys

from pydantic import SecretStr

log = logging.getLogger(__name__)


class SetupToken:
    def __init__(self, configured: SecretStr | None = None) -> None:
        value = configured.get_secret_value() if configured is not None else ""
        self.configured = bool(value)
        self._value = value or secrets.token_urlsafe(24)

    def matches(self, candidate: str) -> bool:
        return hmac.compare_digest(
            candidate.encode("utf-8"), self._value.encode("utf-8")
        )

    def announce(self) -> None:
        """Print the token (or where it comes from) to the server console."""
        if self.configured:
            message = (
                "First-run setup required: no account exists yet. Use the "
                "SETUP_TOKEN configured in the environment on the setup screen."
            )
        else:
            message = (
                "First-run setup required: no account exists yet.\n"
                f"    Setup token: {self._value}\n"
                "    Enter it on the setup screen, or create the owner with\n"
                "    `uv run python -m app.scripts.create_owner --email <email>`.\n"
                "    The token changes on every restart until setup is done."
            )
        banner = "=" * 72
        print(f"\n{banner}\n{message}\n{banner}\n", file=sys.stderr, flush=True)
        log.info("first-run setup token issued")
