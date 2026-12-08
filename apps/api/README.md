# yourNextRoute API

FastAPI + sync SQLAlchemy 2 + psycopg 3 + Alembic, PostgreSQL only. All commands
run from `apps/api` unless stated otherwise. Configuration is read from the
repository-root `.env` (copy `.env.example`; never commit `.env`).

## Database roles

| Variable | Role | Used by | Notes |
|---|---|---|---|
| `DATABASE_URL` | owner/migrator (locally the compose superuser `ynr`) | Alembic, test harness setup | Owns the tables; bypasses RLS. Never used by the running API. |
| `APP_DATABASE_URL` | `ynr_app` | the API at runtime | Not an owner, no `BYPASSRLS`, least-privilege grants. The API refuses to connect with a role that is superuser, `BYPASSRLS` or owns relations in `public`, directly or through (transitive) role membership. |

Add to your `.env` (dev-only password, pick your own):

```
APP_DATABASE_URL=postgresql+psycopg://ynr_app:ynr_app_dev_password@localhost:5432/yournextroute
```

Migration `0002` creates `ynr_app` as `NOLOGIN`; every `alembic upgrade` then
sets `LOGIN` and the password from `APP_DATABASE_URL`. The password is sent only
as a SCRAM-SHA-256 verifier computed client-side (never in plain text in the
`ALTER ROLE` statement), and nothing is altered when the stored verifier already
matches. The password must be printable ASCII. The role is cluster-wide and is
not dropped on downgrade.

`user` (migration `0007`): `ynr_app` sees only the current user's row (RLS
`id = app_current_user_id()`), cannot read `password_hash`, can update only
`display_name`, `timezone`, `last_login_at`, and has no INSERT/DELETE.
Pre-login needs go through SECURITY DEFINER functions (`auth_users_exist`,
`auth_lookup_user`, `auth_create_user`, `auth_set_password_hash`,
`app_active_user_ids`), executable only by `ynr_app`.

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
uv run python -m app.scripts.create_owner --email <email> [--timezone Europe/Madrid]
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

## First run

`GET /api/v1/auth/status` reports `setup_required: true`. While no account
exists, the API prints a one-time **setup token** to its console at startup
(random per process, or `SETUP_TOKEN` from the environment).
`POST /api/v1/auth/setup` needs it in `setup_token` (403 if wrong), creates the
owner account and signs in. Alternatively, create the owner from a shell with
`uv run python -m app.scripts.create_owner --email <email>` (password prompted).
Once any account exists, setup returns 409 and the CLI refuses.

Self-registration is closed (`REGISTRATION_MODE=closed`, default). `open`
enables `POST /api/v1/auth/register` but is refused at startup unless `APP_ENV`
is `development` or `test`: its responses differ for existing and new emails
(account enumeration) until invitations or email verification exist.

## Tests

`uv run pytest` creates and migrates a separate database on the same server
(`<dev db>_test_<random>`, unique per run and dropped afterwards; or
`TEST_DATABASE_NAME`, a lower-case identifier, dropped at start and kept), using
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
- Concurrent runs on one server are safe by default (unique DB names). When
  pinning `TEST_DATABASE_NAME`, give each checkout a different one.
- Tests act as the SPA: `tests.helpers.browser(app)` sends `Origin` (CSRF).

## Auth and security notes

- Passwords: Argon2id (argon2-cffi defaults, RFC 9106 low-memory profile).
- Passwords: the dummy hash for unknown-email logins is precomputed at startup.
- Sessions: 256-bit opaque token in cookie `ynr_session` (`HttpOnly`,
  `SameSite=Lax`, `Path=/`, `Secure` unless `APP_ENV` is `development`/`test`).
  `SESSION_COOKIE_SECURE=false` is refused outside development/test. Only the
  SHA-256 is stored. 30-day sliding expiry (refreshed at most every 5 minutes);
  logout deletes the row.
- Password change: `POST /api/v1/auth/password`
  `{current_password, new_password}` → 204; revokes every session of the user
  and sets a fresh cookie for the current browser; 400 if the current password
  is wrong (5 failures per user per window → 429).
- CSRF (`app/core/security/csrf.py`), on every POST/PUT/PATCH/DELETE: an
  `Origin` must be one of `CORS_ORIGINS` or the API's own origin with a Host in
  `ALLOWED_HOSTS` (default `localhost,127.0.0.1,[::1]`; DNS-rebinding names do
  not count as own). Without `Origin`, `Sec-Fetch-Site` other than
  `same-origin` is rejected, and a request carrying the session cookie with
  neither header is rejected. Requests without a session cookie and without
  either header (curl, scripts) are allowed. Mutations take JSON bodies.
- Rate limits (in memory, per process, atomic reservation *before* hashing,
  bounded to `RATE_LIMIT_MAX_KEYS` keys per bucket with periodic purge):
  login 5 failures per email+IP and 20 per email / per IP in 15 minutes
  (`LOGIN_MAX_FAILURES`, `LOGIN_FAILURE_WINDOW_SECONDS`); registration
  `REGISTER_MAX_ATTEMPTS` (10) per IP; → 429 + `Retry-After`.
- Errors are RFC 9457 `application/problem+json`; validation errors never echo
  submitted values. Engines use `hide_parameters=True`; database errors return a
  generic 500 and are logged as class + SQLSTATE + table/constraint names only
  (driver messages, which may quote row values, are dropped, also from
  `log.exception` in background jobs).
