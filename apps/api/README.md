# yourNextRoute API

FastAPI + sync SQLAlchemy 2 + psycopg 3 + Alembic, PostgreSQL only. All commands
run from `apps/api` unless stated otherwise. Configuration is read from the
repository-root `.env` (copy `.env.example`; never commit `.env`).

## Database roles

| Variable | Role | Used by | Notes |
|---|---|---|---|
| `DATABASE_URL` | owner/migrator (locally the compose superuser `ynr`) | Alembic, test harness setup | Owns the tables; bypasses RLS. Never used by the running API. |
| `APP_DATABASE_URL` | `ynr_app` | the API at runtime | Not an owner, no `BYPASSRLS`, least-privilege grants. The API refuses to connect with a role that is superuser, `BYPASSRLS` or owns tables. |

Add to your `.env` (dev-only password, pick your own):

```
APP_DATABASE_URL=postgresql+psycopg://ynr_app:ynr_app_dev_password@localhost:5432/yournextroute
```

Migration `0002` creates `ynr_app` as `NOLOGIN`; every `alembic upgrade` then
sets `LOGIN` and the password from `APP_DATABASE_URL`. The role is cluster-wide
and is not dropped on downgrade.

Every request runs in one transaction that starts with
`set_config('app.user_id', <uuid>, true)` (transaction-local). Private tables
have RLS policies `user_id = app_current_user_id()`; without a context no rows
are visible (fail-closed).

## Commands

```bash
docker compose up -d db                 # from the repo root
uv sync                                 # install dependencies
uv run alembic upgrade head             # migrate the dev DB (+ sync ynr_app login)
uv run uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000 --reload
uv run pytest                           # tests (see below)
uv run ruff check .                     # lint
uv run ruff format .                    # format
uv run mypy                             # strict type check
uv run python -m app.openapi_export     # regenerate openapi.json (commit it)
uv run python -m app.openapi_export --check   # fail if openapi.json is stale
uv run python -m app.scripts.import_companies <file.json> --user-email <email> [--dry-run]
```

## Jobs, sources and companies (T-107)

- `POST /api/v1/sources` subscribes the user to a public Greenhouse/Ashby/Lever
  board (the `source` row is shared; the subscription is private). Lever has no
  connector yet (`syncable: false`).
- `POST /api/v1/sources/{id}/sync` fetches now and returns the finished run;
  `POST /api/v1/sources/sync` queues all active subscriptions (202).
- Scheduler: `SCHEDULER_ENABLED=true` starts APScheduler in-process; a tick
  (`SCHEDULER_TICK_SECONDS`, default 60) syncs sources whose shortest
  subscriber interval (default 6 h) elapsed. One leader per database
  (advisory lock); one sync per source (advisory lock).
- Jobs close (`closed_evidence`) only when a successful full listing of every
  source carrying them no longer lists them; failed or partial fetches never
  close anything. Raw description HTML is stored but only the nh3-sanitised
  `description_html_safe` is returned.
- The import script puts company facts in the shared catalog
  (`is_startup=true`), contacts and `why_relevant` in the given user's private
  tables, and creates sources only for verified ATS endpoints. Idempotent.

First run: `GET /api/v1/auth/status` reports `setup_required: true`;
`POST /api/v1/auth/setup` creates the owner account and signs in. Afterwards
setup returns 409 and self-registration is closed (`REGISTRATION_MODE=closed`,
default; `open` enables `POST /api/v1/auth/register`).

## Tests

`uv run pytest` drops, recreates and migrates a separate database
(`<dev db>_test`, override with `TEST_DATABASE_NAME`) on the same server, using
`DATABASE_URL` for setup and `APP_DATABASE_URL` (pointed at the test DB) for the
API, so RLS is exercised as in production. The dev database is not touched.
Without `DATABASE_URL`/`APP_DATABASE_URL` the database tests are skipped; set
`REQUIRE_DB_TESTS=1` to turn that into an error (recommended for CI).

- `tests/isolation/` — two-user suite: API returns 404/own data only; RLS blocks
  unfiltered or cross-user queries at the DB level.
- `tests/test_schema.py` — fails if any table with `user_id` lacks RLS or a
  policy scoped by `app_current_user_id()`, or if `ynr_app` could bypass RLS.
- `tests/test_openapi.py` — fails if `openapi.json` is stale.
- `tests/test_sync.py`, `tests/test_*_api.py` — sync, dedup and expiry against
  fictional boards served by `httpx.MockTransport` (`tests/boards.py`, no network).
- If another checkout runs tests on the same server at the same time, give each
  a different `TEST_DATABASE_NAME` (the test DB is dropped at session start).

## Auth and security notes

- Passwords: Argon2id (argon2-cffi defaults, RFC 9106 low-memory profile).
- Sessions: 256-bit opaque token in cookie `ynr_session` (`HttpOnly`,
  `SameSite=Lax`, `Path=/`, `Secure` unless `APP_ENV` is `development`/`test`
  or `SESSION_COOKIE_SECURE` overrides it). Only the SHA-256 is stored. 30-day
  sliding expiry (refreshed at most every 5 minutes); logout deletes the row.
- CSRF: `SameSite=Lax` + an Origin / `Sec-Fetch-Site` check on every
  POST/PUT/PATCH/DELETE (`app/core/security/csrf.py`): the Origin must be the
  API's own origin or one of `CORS_ORIGINS`; `Sec-Fetch-Site: cross-site`
  without a trusted Origin is rejected. Mutations take JSON bodies.
- Login rate limit: in-memory, 5 failures per email / 20 per IP in 15 minutes
  (`LOGIN_MAX_FAILURES`, `LOGIN_FAILURE_WINDOW_SECONDS`) → 429 + `Retry-After`.
  Per process only.
- Errors are RFC 9457 `application/problem+json`; validation errors never echo
  submitted values.
