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
Raw descriptions and provenance are untrusted. Render `description_text` as text.

The fetcher validates every redirect and DNS answer, then connects to a validated IP
while verifying TLS for the original hostname. It accepts identity-encoded JSON
with a 5 MiB cap and a 30-second overall deadline. It retries transient network errors,
HTTP 429 and 5xx up to twice. If Retry-After exceeds the remaining deadline, it
returns the HTTP status immediately. Schedule polling and coordinate rate limits
in the caller.

Deduplication helpers expose source identity, a canonical URL and a company-title-location
key, in that order. Treat lower-confidence keys and similarity matches as candidates.
The initial similarity threshold is 0.92. Keep all source provenance for merged jobs.

From `apps/api` run `uv run pytest tests/connectors -q`. Run the opt-in board check
with `uv run pytest -q -m live tests/connectors`.
