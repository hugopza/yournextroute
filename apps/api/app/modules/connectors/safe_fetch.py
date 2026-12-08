"""Bounded HTTPS GETs for explicitly allowlisted hosts."""

import asyncio
import ipaddress
import random
import socket
from collections.abc import Awaitable, Callable, Collection, Sequence
from contextlib import nullcontext
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from time import monotonic

import httpx

from .base import ErrorCode

USER_AGENT = "yourNextRoute/0.1 (+https://github.com/hugopza/yournextroute)"
_REDIRECTS = {301, 302, 303, 307, 308}
_BLOCKED_V6 = tuple(
    ipaddress.IPv6Network(network)
    for network in ("::ffff:0:0/96", "64:ff9b::/96", "64:ff9b:1::/48", "2002::/16")
)
type Resolver = Callable[[str], Awaitable[Sequence[str]]]


class SafeFetchError(Exception):
    def __init__(
        self,
        code: ErrorCode,
        message: str,
        *,
        requests: int = 0,
        status: int | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.requests = requests
        self.status = status


@dataclass(frozen=True)
class SafeResponse:
    url: str
    status: int
    body: bytes
    requests: int
    retry_after: str | None = None


@dataclass
class _RequestCount:
    value: int = 0


async def _resolve(host: str) -> Sequence[str]:
    records = await asyncio.get_running_loop().getaddrinfo(
        host, 443, type=socket.SOCK_STREAM
    )
    return list(dict.fromkeys(str(record[4][0]) for record in records))


def _public_ip(value: str) -> bool:
    address = ipaddress.ip_address(value)
    if not address.is_global or address.is_multicast or address.is_reserved:
        return False
    if isinstance(address, ipaddress.IPv6Address):
        return (
            address.scope_id is None
            and not address.is_site_local
            and not any(address in net for net in _BLOCKED_V6)
        )
    return address != ipaddress.IPv4Address(
        "168.63.129.16"
    )  # Azure platform virtual address.


def _retry_delay(attempt: int, header: str | None) -> float:
    backoff: float = 0.5 * (2**attempt) + random.uniform(0, 0.25)
    if header is None:
        return backoff
    try:
        retry_after = (
            int(header)
            if header.isascii() and header.isdecimal()
            else (
                parsedate_to_datetime(header).astimezone(UTC) - datetime.now(UTC)
            ).total_seconds()
        )
    except (ValueError, TypeError, OverflowError):
        return backoff
    return max(backoff, retry_after)


class SafeFetcher:
    def __init__(
        self,
        *,
        resolver: Resolver = _resolve,
        transport: httpx.AsyncBaseTransport | None = None,
        max_bytes: int = 5 * 1024 * 1024,
        total_timeout: float = 30,
        request_timeout: httpx.Timeout | None = None,
        max_retries: int = 2,
        max_redirects: int = 5,
    ) -> None:
        if max_bytes <= 0 or total_timeout <= 0 or max_retries < 0 or max_redirects < 0:
            raise ValueError("Invalid fetch limits.")
        self._resolver = resolver
        self._transport = transport
        self._max_bytes = max_bytes
        self._total_timeout = total_timeout
        self._request_timeout = request_timeout or httpx.Timeout(15, connect=5)
        self._max_retries = max_retries
        self._max_redirects = max_redirects

    async def get(self, url: str, *, allowed_hosts: Collection[str]) -> SafeResponse:
        """Resolve again for every hop and pin the validated destination for each request."""
        requests = _RequestCount()
        deadline = monotonic() + self._total_timeout
        transport = self._transport
        if transport is None:
            transport = httpx.AsyncHTTPTransport(
                trust_env=False, limits=httpx.Limits(max_keepalive_connections=0)
            )
        transport_context = transport if self._transport is None else nullcontext()
        try:
            async with asyncio.timeout(self._total_timeout), transport_context:
                origin = self._parse_url(url)
                for attempt in range(self._max_retries + 1):
                    try:
                        result = await self._follow_redirects(
                            transport, origin, allowed_hosts, attempt, requests
                        )
                    except (httpx.TransportError, OSError) as exc:
                        code = (
                            ErrorCode.TIMEOUT
                            if isinstance(exc, (httpx.TimeoutException, TimeoutError))
                            else ErrorCode.NETWORK_ERROR
                        )
                        delay = _retry_delay(attempt, None)
                        if (
                            attempt == self._max_retries
                            or delay >= deadline - monotonic()
                        ):
                            raise SafeFetchError(
                                code, "Job board request failed."
                            ) from exc
                    else:
                        if result.status != 429 and not 500 <= result.status <= 599:
                            return result
                        delay = _retry_delay(attempt, result.retry_after)
                        if (
                            attempt == self._max_retries
                            or delay >= deadline - monotonic()
                        ):
                            return result
                    await asyncio.sleep(delay)
        except SafeFetchError as exc:
            exc.requests = requests.value
            raise
        except TimeoutError as exc:
            raise SafeFetchError(
                ErrorCode.TIMEOUT,
                "Job board fetch deadline exceeded.",
                requests=requests.value,
            ) from exc
        raise AssertionError("Retry loop exceeded its limit.")

    async def _follow_redirects(
        self,
        transport: httpx.AsyncBaseTransport,
        current: httpx.URL,
        allowed_hosts: Collection[str],
        attempt: int,
        requests: _RequestCount,
    ) -> SafeResponse:
        for redirect in range(self._max_redirects + 1):
            pinned = await self._pinned_url(current, allowed_hosts, attempt)
            request = httpx.Request(
                "GET",
                pinned,
                headers={
                    "Host": current.host,
                    "User-Agent": USER_AGENT,
                    "Accept": "application/json",
                    "Accept-Encoding": "identity",
                },
                extensions={
                    "sni_hostname": current.host,
                    "timeout": self._request_timeout.as_dict(),
                },
            )
            requests.value += 1
            response = await transport.handle_async_request(request)
            response.request = request
            try:
                if response.status_code not in _REDIRECTS:
                    body = (
                        await self._read_json(response)
                        if response.status_code == 200
                        else b""
                    )
                    return SafeResponse(
                        str(current),
                        response.status_code,
                        body,
                        requests.value,
                        response.headers.get("retry-after"),
                    )
                target = response.headers.get("location")
                if not target or redirect == self._max_redirects:
                    raise SafeFetchError(
                        ErrorCode.UNSAFE_URL,
                        "Invalid redirect or redirect limit reached.",
                    )
                current = self._parse_url(target, base=current)
            finally:
                await response.aclose()
        raise AssertionError("Redirect loop exceeded its limit.")

    @staticmethod
    def _parse_url(value: str, *, base: httpx.URL | None = None) -> httpx.URL:
        try:
            return httpx.URL(value) if base is None else base.join(value)
        except (httpx.InvalidURL, ValueError) as exc:
            raise SafeFetchError(ErrorCode.UNSAFE_URL, "Invalid board URL.") from exc

    async def _pinned_url(
        self, url: httpx.URL, allowed_hosts: Collection[str], attempt: int
    ) -> httpx.URL:
        if (
            url.scheme != "https"
            or url.host not in allowed_hosts
            or url.userinfo
            or url.port not in (443, None)
        ):
            raise SafeFetchError(
                ErrorCode.UNSAFE_URL, "Board URL is outside the HTTPS allowlist."
            )
        addresses = await self._resolver(url.host)
        try:
            if not addresses or not all(_public_ip(address) for address in addresses):
                raise ValueError("Non-public address")
        except ValueError as exc:
            raise SafeFetchError(
                ErrorCode.UNSAFE_URL, "Board DNS returned a non-public address."
            ) from exc
        # The pool connects by IP. The request keeps the original virtual host and TLS identity.
        return url.copy_with(host=addresses[attempt % len(addresses)])

    async def _read_json(self, response: httpx.Response) -> bytes:
        media_type = (
            response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
        )
        encoding = response.headers.get("content-encoding", "identity").strip().lower()
        if (
            media_type != "application/json" and not media_type.endswith("+json")
        ) or encoding != "identity":
            raise SafeFetchError(
                ErrorCode.UNSUPPORTED_RESPONSE,
                "Expected uncompressed JSON.",
                status=200,
            )
        length = response.headers.get("content-length")
        if length is not None:
            try:
                declared = int(length)
            except ValueError as exc:
                raise SafeFetchError(
                    ErrorCode.UNSUPPORTED_RESPONSE,
                    "Invalid response length.",
                    status=200,
                ) from exc
            if declared > self._max_bytes:
                raise SafeFetchError(
                    ErrorCode.RESPONSE_TOO_LARGE, "Response is too large.", status=200
                )
        body = bytearray()
        async for chunk in response.aiter_bytes():
            if len(body) + len(chunk) > self._max_bytes:
                raise SafeFetchError(
                    ErrorCode.RESPONSE_TOO_LARGE, "Response is too large.", status=200
                )
            body.extend(chunk)
        return bytes(body)
