# ADR 0001 — Stack

Date: 2026-12-08 · Status: proposed · Supersedes the "provisional" mark on D-003

## Context

Spec §10 proposes React/TS/Tailwind/shadcn, FastAPI/SQLAlchemy/Alembic, PostgreSQL, Docker Compose, APScheduler "or equivalent", and no Redis/Celery until justified. The product is local and single-user now, must be multi-user-ready, and is built by several agents in parallel.

## Decision

Keep the baseline, with these specifics:

1. **PostgreSQL only** (16+), including tests. SQLite is not supported.
2. **Synchronous SQLAlchemy 2.0 + psycopg 3**, sync FastAPI endpoints.
3. **APScheduler 3.x in-process**, no job store. Due work is decided by SQL on our own tables; a Postgres **session advisory lock** elects the single scheduling process; `SCHEDULER_ENABLED` can turn it off per process.
4. **File storage behind a `FileStorage` protocol**, local-volume implementation now, metadata in `stored_file`, downloads only via an authorising endpoint.
5. **Typed frontend client from OpenAPI:** committed `openapi.json` → `openapi-typescript` + `openapi-fetch`, used through TanStack Query. CI fails on drift.
6. UUIDv7 keys, `timestamptz` UTC everywhere.

## Alternatives considered

- **SQLite (alone or alongside Postgres):** simplest setup, but no RLS, advisory locks or `SKIP LOCKED`, weaker concurrent writes, and dual-engine migrations/tests. Rejected.
- **Async SQLAlchemy:** better for very high concurrency, which we do not have; costs lazy-loading traps and harder per-transaction context. Rejected for now; reversible per module.
- **Celery/RQ + Redis, or Postgres-backed queue (Procrastinate):** real queues with retries and visibility. Not needed for a few periodic ticks; Procrastinate is the planned step up if in-process work becomes a problem.
- **OS cron / separate worker container:** more moving parts for a local app; the env flag already allows a dedicated scheduler container later.
- **APScheduler with a persistent job store:** duplicates state we already keep (`next_run_at`), and makes multi-replica behaviour harder to reason about.
- **`@hey-api/openapi-ts`, `orval`:** generate full SDKs/hooks; more generated surface and generator churn. Reconsider if hand-written hooks become repetitive.
- **Hand-written TS types:** drift between agents is certain. Rejected.

## Consequences

- Docker (Postgres) is required for development and tests; no "zero-dependency" mode.
- Long AI or sync operations run in an in-process thread pool with status rows and UI polling; a process restart interrupts them, so they must be idempotent and resumable (they are, by design of `sync_run` and cache keys).
- Scheduled work only happens while the app runs; the UI must say so.
- Backend agents must keep `operation_id`s and response models stable — they are the frontend's API.
