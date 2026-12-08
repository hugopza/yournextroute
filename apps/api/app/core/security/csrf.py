"""CSRF defence for state-changing requests.

Layers (ADR 0003):
1. The session cookie is ``SameSite=Lax``: browsers do not attach it to
   cross-site POST/PUT/PATCH/DELETE requests.
2. This middleware checks every unsafe request:
   - an ``Origin`` header must be a trusted origin (``CORS_ORIGINS``) or the
     API's own origin, where "own" means ``scheme://Host`` with a Host listed in
     ``ALLOWED_HOSTS`` (so a DNS-rebinding name does not count as own);
   - without ``Origin``, ``Sec-Fetch-Site: cross-site``/``same-site`` is
     rejected;
   - requests that carry the session cookie must prove they come from the app:
     a trusted/own ``Origin``, or (no Origin) ``Sec-Fetch-Site: same-origin``.
     A cookie-authenticated mutation with neither header is rejected.
3. Mutations take JSON bodies; a cross-origin JSON request needs a CORS
   preflight, which only trusted origins pass.

Requests with neither header *and no session cookie* (curl, scripts, the login
form of a non-browser client) are allowed: they carry no browser credentials.
"""

import json
from collections.abc import Iterable
from http.cookies import CookieError, SimpleCookie

from starlette.types import ASGIApp, Receive, Scope, Send

UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def _host_name(host_header: str) -> str:
    host = host_header.strip().lower()
    if host.startswith("["):  # [::1]:8000
        end = host.find("]")
        return host[: end + 1] if end != -1 else host
    return host.rsplit(":", 1)[0] if host.count(":") == 1 else host


def _has_cookie(cookie_header: str | None, name: str) -> bool:
    if not cookie_header:
        return False
    try:
        jar = SimpleCookie()
        jar.load(cookie_header)
    except CookieError:
        return name in cookie_header  # unparsable: be conservative
    return name in jar


class CSRFOriginMiddleware:
    def __init__(
        self,
        app: ASGIApp,
        trusted_origins: Iterable[str],
        allowed_hosts: Iterable[str] = ("localhost", "127.0.0.1", "[::1]"),
        session_cookie_name: str = "ynr_session",
    ) -> None:
        self.app = app
        self.trusted = {o.rstrip("/").lower() for o in trusted_origins}
        self.allowed_hosts = {h.strip().lower() for h in allowed_hosts}
        self.cookie_name = session_cookie_name

    def _is_own_origin(self, origin: str, scope: Scope, host_header: str) -> bool:
        if not host_header:
            return False
        own = f"{scope.get('scheme', 'http')}://{host_header}".lower()
        if origin != own:
            return False
        return (
            "*" in self.allowed_hosts or _host_name(host_header) in self.allowed_hosts
        )

    def is_allowed(self, scope: Scope) -> bool:
        headers = {
            k.decode("latin-1").lower(): v.decode("latin-1")
            for k, v in scope["headers"]
        }
        origin = headers.get("origin")
        fetch_site = headers.get("sec-fetch-site")
        cookie_auth = _has_cookie(headers.get("cookie"), self.cookie_name)

        if origin is not None:
            normalized = origin.rstrip("/").lower()
            return normalized in self.trusted or self._is_own_origin(
                normalized, scope, headers.get("host", "")
            )
        if fetch_site is not None:
            return fetch_site == "same-origin" or (
                fetch_site == "none" and not cookie_auth
            )
        return not cookie_auth

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] != "http"
            or scope["method"] not in UNSAFE_METHODS
            or self.is_allowed(scope)
        ):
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
