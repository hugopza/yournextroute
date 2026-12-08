"""CSRF defence for cookie-authenticated, state-changing requests.

Layers (ADR 0003):
1. The session cookie is ``SameSite=Lax``: browsers do not attach it to
   cross-site POST/PUT/PATCH/DELETE requests.
2. This middleware rejects unsafe requests whose ``Origin`` is neither the API's
   own origin nor a configured trusted origin (``CORS_ORIGINS``), and requests
   that browsers label ``Sec-Fetch-Site: cross-site`` without a trusted Origin.
3. Mutations take JSON bodies; a cross-origin JSON request needs a CORS
   preflight, which only trusted origins pass.

Requests with neither header (curl, scripts, tests) are allowed: they cannot
carry a victim's browser cookies.
"""

import json
from collections.abc import Iterable

from starlette.types import ASGIApp, Receive, Scope, Send

UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


class CSRFOriginMiddleware:
    def __init__(self, app: ASGIApp, trusted_origins: Iterable[str]) -> None:
        self.app = app
        self.trusted = {o.rstrip("/").lower() for o in trusted_origins}

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] not in UNSAFE_METHODS:
            await self.app(scope, receive, send)
            return

        headers = {
            k.decode("latin-1").lower(): v.decode("latin-1")
            for k, v in scope["headers"]
        }
        origin = headers.get("origin")
        fetch_site = headers.get("sec-fetch-site")

        allowed = True
        if origin is not None:
            normalized = origin.rstrip("/").lower()
            own = f"{scope.get('scheme', 'http')}://{headers.get('host', '')}".lower()
            allowed = normalized == own or normalized in self.trusted
        elif fetch_site == "cross-site":
            allowed = False

        if allowed:
            await self.app(scope, receive, send)
            return

        body = json.dumps(
            {
                "type": "about:blank",
                "title": "Forbidden",
                "status": 403,
                "detail": "Cross-site request rejected.",
            }
        ).encode()
        await send(
            {
                "type": "http.response.start",
                "status": 403,
                "headers": [
                    (b"content-type", b"application/problem+json"),
                    (b"content-length", str(len(body)).encode()),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})
