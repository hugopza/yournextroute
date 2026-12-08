# Public ATS connectors

Instantiate `GreenhouseConnector` or `AshbyConnector` and await
`connector.fetch(BoardConfig(board_token="example"))`. `validate_config` validates the
shape locally. `fetch` checks the board over HTTPS and reports unknown boards as
`ConfigError` with code `unknown_board`. Set `company_name` to a verified display name
if the board omits it. Board tokens are identifiers and are never used as company names.

Both feeds return a full listing in one request. Their next cursor is always null.
Use `result.complete` to distinguish a successful snapshot, including an empty one,
from a failed or partial fetch. Explicitly unlisted Ashby entries count as skipped
and are excluded from the snapshot. The module has no persistence or expiry logic.
`description_html` contains raw untrusted HTML. Sanitize it before rendering HTML.
Render `description_text` as text and treat source provenance as untrusted data.

The fetcher validates every redirect and DNS answer, then connects to a validated IP
while verifying TLS for the original hostname. It accepts identity-encoded JSON
with a 5 MiB cap and a 30-second overall deadline. It retries transient network errors,
HTTP 429 and 5xx up to twice. If Retry-After exceeds the remaining deadline, it
returns the HTTP status immediately. Schedule polling and coordinate rate limits
in the caller. The caller owns any injected transport. Use a transport that does
not reuse a connection across different TLS hostnames sharing a pinned IP.

Deduplication helpers expose source identity, a canonical URL and a company-title-location
key, in that order. Distinct external IDs on the same board veto duplicate matches.
After source identity and URL checks, use `fingerprint_decision` for the lower-confidence
layers. A matching fingerprint can merge when both posting dates are within seven
days and the Jaccard similarity of description word trigrams exceeds 0.90. A fingerprint
without that evidence, or a nearby title with a score of at least 0.92, yields
`possible_duplicate` for review. Keep all source provenance for merged jobs.

From `apps/api` run `uv run pytest tests/connectors -q`. Run the opt-in board check
with `uv run pytest -q -m live tests/connectors`.
The local TLS check requires `trustme`. Run it with
`uv run --with trustme pytest tests/connectors/test_safe_fetch.py -k tls`.
