import asyncio
import hashlib
import json
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest

from app.modules.connectors import AshbyConnector, Connector, GreenhouseConnector
from app.modules.connectors.base import BoardConfig, ConfigError, ErrorCode, FetchResult
from app.modules.connectors.normalize import description_text
from app.modules.connectors.safe_fetch import USER_AGENT, SafeFetcher

FIXTURES = Path(__file__).parent / "fixtures"


async def resolve(_: str) -> list[str]:
    return ["1.1.1.1"]


def fixture_fetcher(filename: str, host: str, path: str) -> SafeFetcher:
    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "1.1.1.1"
        assert request.url.raw_path == path.encode()
        assert request.headers["host"] == request.extensions["sni_hostname"] == host
        assert request.headers["user-agent"] == USER_AGENT
        return httpx.Response(
            200,
            content=(FIXTURES / filename).read_bytes(),
            headers={"content-type": "application/json"},
        )

    return SafeFetcher(resolver=resolve, transport=httpx.MockTransport(respond))


def test_greenhouse_fixture() -> None:
    connector: Connector = GreenhouseConnector(
        fixture_fetcher(
            "greenhouse_flipdish.json",
            "boards-api.greenhouse.io",
            "/v1/boards/flipdish/jobs?content=true",
        )
    )
    result = asyncio.run(connector.fetch(BoardConfig(board_token="flipdish")))

    assert result.complete and not result.errors
    assert result.stats.received == result.stats.normalized == 2
    assert result.stats.requests == 1
    assert result.next_cursor is None
    dublin, karachi = result.jobs
    assert (dublin.company_name, dublin.city, dublin.country, dublin.workplace) == (
        "Flipdish",
        "Dublin",
        "Ireland",
        "hybrid",
    )
    assert (karachi.city, karachi.country, karachi.workplace) == (
        "Karachi",
        "Pakistan",
        "onsite",
    )
    assert dublin.employment_type is None
    assert dublin.updated_at is not None
    assert dublin.posted_at is not None
    assert dublin.external_id == str(dublin.provenance.raw["id"])
    payload_bytes = json.dumps(
        dublin.provenance.raw,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("ascii")
    assert dublin.provenance.payload_hash == hashlib.sha256(payload_bytes).hexdigest()


def test_ashby_fixture() -> None:
    connector: Connector = AshbyConnector(
        fixture_fetcher(
            "ashby_wayflyer.json",
            "api.ashbyhq.com",
            "/posting-api/job-board/wayflyer?includeCompensation=true",
        )
    )
    assert (
        not connector.capabilities.incremental and not connector.capabilities.paginated
    )
    result = asyncio.run(
        connector.fetch({"board_token": "wayflyer", "company_name": "Wayflyer"})
    )

    assert result.complete and not result.errors
    assert result.stats.normalized == 2
    remote, graduate = result.jobs
    assert remote.workplace == "remote"
    assert remote.city is remote.country is None
    assert graduate.company_name == "Wayflyer"
    assert (graduate.city, graduate.country, graduate.workplace) == (
        "Dublin",
        "Ireland",
        "hybrid",
    )
    assert graduate.seniority_hint is not None
    assert graduate.seniority_hint.evidence == "Graduate"
    assert graduate.employment_type and graduate.department and graduate.apply_url
    assert graduate.posted_at is not None
    assert graduate.updated_at is None


def synthetic_response(
    response: httpx.Response, *, ashby: bool = False, retries: int = 0
) -> FetchResult:
    fetcher = SafeFetcher(
        resolver=resolve,
        transport=httpx.MockTransport(lambda _: response),
        max_retries=retries,
    )
    connector: Connector = (
        AshbyConnector(fetcher) if ashby else GreenhouseConnector(fetcher)
    )
    return asyncio.run(connector.fetch({"board_token": "fictional-example"}))


@pytest.mark.parametrize(
    "token", ["..", "../name", "a%2fb", "https://a.com", "a\n", "a?b", ""]
)
def test_invalid_config_never_requests(token: str) -> None:
    resolver = AsyncMock(
        side_effect=AssertionError("Invalid config must never resolve")
    )
    connector = GreenhouseConnector(SafeFetcher(resolver=resolver))
    result = asyncio.run(connector.fetch({"board_token": token}))
    assert isinstance(result.errors[0], ConfigError)
    assert result.errors[0].code == ErrorCode.INVALID_CONFIG
    assert not result.complete and not result.stats.requests


def test_cursor_is_explicitly_unsupported() -> None:
    result = asyncio.run(
        AshbyConnector().fetch({"board_token": "fictional"}, "old-cursor")
    )
    assert isinstance(result.errors[0], ConfigError)
    assert result.errors[0].code == ErrorCode.INVALID_CURSOR
    assert not result.stats.requests


@pytest.mark.parametrize("ashby", [False, True])
def test_unknown_board_is_typed_config_error(ashby: bool) -> None:
    result = synthetic_response(httpx.Response(404), ashby=ashby, retries=2)
    assert isinstance(result.errors[0], ConfigError)
    assert result.errors[0].code == ErrorCode.UNKNOWN_BOARD
    assert result.errors[0].http_status == 404
    assert not result.complete and result.stats.requests == 1


@pytest.mark.parametrize("body", [b"{", b'{"jobs":null}', b"[]", b'{"jobs":[NaN]}'])
def test_malformed_payload(body: bytes) -> None:
    result = synthetic_response(
        httpx.Response(
            200,
            content=body,
            headers={
                "content-type": "application/json",
            },
        )
    )
    assert result.errors[0].code == ErrorCode.MALFORMED_PAYLOAD
    assert not result.complete and not result.jobs


def test_partial_results_sanitize_html_and_leave_missing_fields_unset() -> None:
    html = (
        "&lt;p&gt;One &amp;amp; two&lt;/p&gt;&lt;script&gt;evil()&lt;/script&gt;"
        "&lt;div&gt;Three&lt;/div&gt;"
    )
    job = {
        "id": 123,
        "title": "Engineer",
        "absolute_url": "https://fictional.example/job#apply",
        "location": {"name": "Dublin or Berlin"},
        "content": html,
    }
    result = synthetic_response(
        httpx.Response(
            200,
            json={
                "jobs": [
                    {"id": True},
                    None,
                    job,
                    job,
                    {**job, "id": 124, "absolute_url": "javascript:alert(1)"},
                ]
            },
        )
    )

    assert not result.complete
    assert result.stats.received == 5 and result.stats.skipped == 4
    assert [error.item_index for error in result.errors] == [0, 1, 3, 4]
    assert all(error.code == ErrorCode.MALFORMED_JOB for error in result.errors)
    (normalized,) = result.jobs
    assert normalized.description_html == (
        "<p>One &amp; two</p><script>evil()</script><div>Three</div>"
    )
    assert normalized.provenance.raw["content"] == html
    assert normalized.description_text == "One & two Three"
    assert normalized.canonical_url == "https://fictional.example/job"
    assert normalized.location_raw == "Dublin or Berlin"
    assert normalized.city is normalized.country is normalized.company_name is None
    assert normalized.posted_at is normalized.updated_at is None
    assert normalized.seniority_hint is None
    assert normalized.workplace == "unknown"


@pytest.mark.parametrize("html", [None, "<p>Fallback description</p>"])
def test_ashby_omits_unlisted_and_false_is_remote_does_not_infer_onsite(
    html: str | None,
) -> None:
    job = {
        "id": "fictional",
        "title": "Engineer",
        "jobUrl": "https://fictional.example/job",
        "location": "Dublin",
        "isRemote": False,
        "descriptionPlain": "  A fictional role.\n pay < 50k & bonus <3 <b>literal</b> ",
        "descriptionHtml": html,
    }
    result = synthetic_response(
        httpx.Response(
            200,
            json={
                "jobs": [
                    {**job, "isListed": False},
                    job,
                ]
            },
        ),
        ashby=True,
    )
    assert result.complete and result.stats.skipped == 1
    (normalized,) = result.jobs
    assert normalized.workplace == "unknown"
    assert normalized.city == "Dublin"
    assert normalized.country is None
    assert normalized.description_html == html
    assert (
        normalized.description_text
        == "A fictional role. pay < 50k & bonus <3 <b>literal</b>"
    )


@pytest.mark.parametrize(
    "html",
    [
        "<p>Before</p><style>body{display:none}<p>After</p>",
        '<p>Before</p><script>const text = "hidden";<p>After</p>',
        "<p>Before</p><svg><title>hidden</title><p>After</p>",
        "<p>Before</p><svg><template>hidden</svg><p>After</p>",
        "<p>Before</p><svg><style>hidden</svg>After",
        "<p>Before</p><svg><p>hidden</p><style>hidden</svg>After",
        "<p>Before</p><svg>hidden</template>After",
        "<div>Before<svg><title>hidden</title></div>After",
        "<p>Before</p><script>const html = '<p>hidden</p>';</script><p>After</p>",
        "<p>Before</p><template><p>hidden</p></template><p>After</p>",
    ],
)
def test_html_description_recovers_visible_text_past_hidden_markup(html: str) -> None:
    assert description_text(html) == "Before After"


def test_empty_board_is_complete() -> None:
    result = synthetic_response(httpx.Response(200, json={"jobs": []}))
    assert result.complete and not result.jobs and not result.errors


@pytest.mark.live
def test_live_greenhouse_flipdish(pytestconfig: pytest.Config) -> None:
    result = asyncio.run(GreenhouseConnector().fetch({"board_token": "flipdish"}))
    assert result.complete, result.errors
    assert result.jobs
    summary = f"Greenhouse flipdish: {len(result.jobs)} jobs normalized."
    reporter = pytestconfig.pluginmanager.getplugin("terminalreporter")
    if reporter is not None:
        reporter.write_line(summary)
