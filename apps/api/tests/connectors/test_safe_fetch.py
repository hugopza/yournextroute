import asyncio
from collections.abc import AsyncIterator

import httpx
import pytest

from app.modules.connectors.base import ErrorCode
from app.modules.connectors.safe_fetch import (
    USER_AGENT,
    SafeFetcher,
    SafeFetchError,
)

HOST = "boards.example"
IP = "1.1.1.1"


async def public_dns(_: str) -> list[str]:
    return [IP]


def get(fetcher: SafeFetcher, url: str = f"https://{HOST}/jobs") -> None:
    asyncio.run(fetcher.get(url, allowed_hosts={HOST}))


def unexpected_request(_: httpx.Request) -> httpx.Response:
    raise AssertionError("Unsafe destination must not reach the transport")


@pytest.mark.parametrize(
    "url",
    [
        f"http://{HOST}/jobs",
        f"https://{HOST}:8080/jobs",
        f"https://user:pass@{HOST}/jobs",
        "https://127.0.0.1/",
        "https://2130706433/",
        "https://0x7f000001/",
        "https://169.254.169.254/",
        "https://[::1]/",
        "https://boards.example.evil/",
    ],
)
def test_blocks_urls_before_dns(url: str) -> None:
    async def unreachable_dns(host: str) -> list[str]:
        raise AssertionError(f"Unexpected DNS lookup for {host}")

    fetcher = SafeFetcher(
        resolver=unreachable_dns,
        transport=httpx.MockTransport(unexpected_request),
    )
    with pytest.raises(SafeFetchError) as error:
        get(fetcher, url)
    assert error.value.code == ErrorCode.UNSAFE_URL
    assert error.value.requests == 0


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "10.0.0.1",
        "100.64.0.1",
        "169.254.169.254",
        "168.63.129.16",
        "224.1.1.1",
        "0.0.0.0",
        "fe80::1",
        "fc00::1",
        "ff02::1",
        "::ffff:1.1.1.1",
        "64:ff9b::a00:1",
        "2002:a00:1::1",
        "::1",
    ],
)
def test_rejects_mixed_public_and_nonpublic_dns_answers(address: str) -> None:
    async def mixed_dns(_: str) -> list[str]:
        return [IP, address]

    fetcher = SafeFetcher(
        resolver=mixed_dns, transport=httpx.MockTransport(unexpected_request)
    )
    with pytest.raises(SafeFetchError) as error:
        get(fetcher)
    assert error.value.code == ErrorCode.UNSAFE_URL


def test_redirect_checks_dns_again_and_rejects_rebinding() -> None:
    addresses = iter([[IP], ["127.0.0.1"]])
    hits: list[str] = []

    async def changing_dns(_: str) -> list[str]:
        return next(addresses)

    def respond(request: httpx.Request) -> httpx.Response:
        hits.append(str(request.url))
        assert request.url.host == IP
        assert request.headers["host"] == request.extensions["sni_hostname"] == HOST
        return httpx.Response(302, headers={"location": "/another"})

    fetcher = SafeFetcher(resolver=changing_dns, transport=httpx.MockTransport(respond))
    with pytest.raises(SafeFetchError) as error:
        get(fetcher)
    assert error.value.code == ErrorCode.UNSAFE_URL
    assert error.value.requests == 1
    assert len(hits) == 1


@pytest.mark.parametrize(
    "target", ["https://169.254.169.254/latest/meta-data", f"http://{HOST}/"]
)
def test_redirect_to_private_ip_or_insecure_scheme_is_blocked(target: str) -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.host == IP and request.url.path == "/jobs"
        return httpx.Response(307, headers={"location": target})

    fetcher = SafeFetcher(resolver=public_dns, transport=httpx.MockTransport(respond))
    with pytest.raises(SafeFetchError) as error:
        get(fetcher)
    assert error.value.code == ErrorCode.UNSAFE_URL
    assert error.value.requests == 1


def test_valid_redirect_preserves_host_and_drops_cookies() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.host == IP
        assert request.headers["user-agent"] == USER_AGENT
        assert "cookie" not in request.headers
        if request.url.path == "/jobs":
            return httpx.Response(
                302, headers={"location": "/next", "set-cookie": "tracking=yes"}
            )
        assert request.url.path == "/next"
        return httpx.Response(200, json={"jobs": []})

    fetcher = SafeFetcher(resolver=public_dns, transport=httpx.MockTransport(respond))
    result = asyncio.run(fetcher.get(f"https://{HOST}/jobs", allowed_hosts={HOST}))
    assert result.url == f"https://{HOST}/next"
    assert result.requests == 2


def test_pins_public_ipv6() -> None:
    address = "2606:4700:4700::1111"

    async def resolve(_: str) -> list[str]:
        return [address]

    def respond(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == f"https://[{address}]/jobs"
        assert request.headers["host"] == request.extensions["sni_hostname"] == HOST
        return httpx.Response(200, json={"jobs": []})

    get(SafeFetcher(resolver=resolve, transport=httpx.MockTransport(respond)))


def test_limits_redirects() -> None:
    fetcher = SafeFetcher(
        resolver=public_dns,
        transport=httpx.MockTransport(
            lambda _: httpx.Response(302, headers={"location": "/jobs"})
        ),
        max_redirects=1,
    )
    with pytest.raises(SafeFetchError) as error:
        get(fetcher)
    assert error.value.code == ErrorCode.UNSAFE_URL
    assert error.value.requests == 2


class OversizedStream(httpx.AsyncByteStream):
    async def __aiter__(self) -> AsyncIterator[bytes]:
        yield b"1234"
        yield b"5678"
        raise AssertionError("The fetcher must stop reading at the size cap")


@pytest.mark.parametrize("length_header", [{}, {"content-length": "1234"}])
def test_caps_declared_and_streamed_body_sizes(length_header: dict[str, str]) -> None:
    def respond(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            stream=OversizedStream(),
            headers={"content-type": "application/json", **length_header},
        )

    fetcher = SafeFetcher(
        resolver=public_dns,
        transport=httpx.MockTransport(respond),
        max_bytes=6,
    )
    with pytest.raises(SafeFetchError) as error:
        get(fetcher)
    assert error.value.code == ErrorCode.RESPONSE_TOO_LARGE


@pytest.mark.parametrize(
    "headers",
    [
        {"content-type": "text/html"},
        {"content-type": "application/json", "content-encoding": "gzip"},
    ],
)
def test_rejects_unexpected_media_type_or_encoding(headers: dict[str, str]) -> None:
    fetcher = SafeFetcher(
        resolver=public_dns,
        transport=httpx.MockTransport(
            lambda _: httpx.Response(200, stream=OversizedStream(), headers=headers),
        ),
    )
    with pytest.raises(SafeFetchError) as error:
        get(fetcher)
    assert error.value.code == ErrorCode.UNSUPPORTED_RESPONSE


@pytest.mark.parametrize("status", [429, 500, 503])
def test_transient_http_errors_retry_with_a_bound(
    status: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    delays: list[float] = []

    async def record_delay(delay: float) -> None:
        delays.append(delay)

    monkeypatch.setattr("app.modules.connectors.safe_fetch.asyncio.sleep", record_delay)
    fetcher = SafeFetcher(
        resolver=public_dns,
        transport=httpx.MockTransport(
            lambda _: httpx.Response(status, headers={"retry-after": "1"}),
        ),
    )
    result = asyncio.run(fetcher.get(f"https://{HOST}/jobs", allowed_hosts={HOST}))

    assert result.status == status and result.requests == 3
    assert len(delays) == 2 and 1 <= delays[0] <= delays[1]


def test_retry_after_beyond_deadline_prevents_an_early_retry() -> None:
    fetcher = SafeFetcher(
        resolver=public_dns,
        transport=httpx.MockTransport(
            lambda _: httpx.Response(429, headers={"retry-after": "120"}),
        ),
        total_timeout=2,
    )
    result = asyncio.run(fetcher.get(f"https://{HOST}/jobs", allowed_hosts={HOST}))
    assert result.status == 429 and result.requests == 1


def test_request_timeout_is_typed() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("test timeout", request=request)

    fetcher = SafeFetcher(
        resolver=public_dns,
        transport=httpx.MockTransport(respond),
        max_retries=0,
    )
    with pytest.raises(SafeFetchError) as error:
        get(fetcher)
    assert error.value.code == ErrorCode.TIMEOUT
    assert error.value.requests == 1


def test_total_timeout_includes_dns() -> None:
    async def slow_resolve(_: str) -> list[str]:
        await asyncio.sleep(10)
        return [IP]

    fetcher = SafeFetcher(
        resolver=slow_resolve,
        transport=httpx.MockTransport(unexpected_request),
        total_timeout=0.01,
    )
    with pytest.raises(SafeFetchError) as error:
        get(fetcher)
    assert error.value.code == ErrorCode.TIMEOUT
    assert error.value.requests == 0
