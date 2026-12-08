# YourNextRoute — Architecture

Status: proposed (T-003, 2026-12-08). Decision-oriented; ADRs in `docs/adr/`. Product reference: `docs/PRODUCT_SPEC.md`.
Library facts marked *(verify)* were not re-checked against upstream docs in this pass and must be confirmed when pinning versions.

## 1. Guiding constraints

- One real user now, run locally with Docker Compose; private beta (5–10 users) and cloud later. Multi-user isolation is designed in from the first migration; nothing else "platform" is built early.
- Semi-automatic product: the system prepares and suggests, the user decides and sends. No outbound actions (email, LinkedIn, purchases).
- Several AI agents implement in parallel, so boundaries must be mechanical (contracts, generated types, tests that fail when isolation is forgotten), not conventions that live in someone's head.
- No Redis, Celery, microservices, or second database until a measured need exists.

## 2. Stack decisions

| Area | Decision | Why / notes |
|---|---|---|
| Repo | Monorepo: `apps/api`, `apps/web`, `docs`, `scripts` | As spec §10. |
| Backend | Python ≥ 3.12, FastAPI, Pydantic v2, SQLAlchemy 2.0, Alembic, `uv` | Baseline confirmed. |
| DB access style | **Synchronous** SQLAlchemy sessions + psycopg 3; plain `def` endpoints (FastAPI thread pool) | Deviation in style, not in stack. Removes async lazy-load/session pitfalls, makes per-transaction RLS context trivial, and the load (a handful of users) never needs async DB. Outbound HTTP uses `httpx` sync clients inside worker threads. Revisit only if profiling says so. |
| Database | **PostgreSQL only** (16+). No SQLite, not even for tests | We rely on RLS, advisory locks, partial unique indexes, `JSONB`, `pg_trgm`, `FOR UPDATE SKIP LOCKED`, `timestamptz`. Supporting two engines would double migration and test work for no user value. Tests run against a real Postgres (compose service or throwaway database per test session). |
| Scheduler | **APScheduler 3.x in-process** (BackgroundScheduler), no job store; schedule state lives in our tables; **leader election via Postgres session advisory lock**; `SCHEDULER_ENABLED` env switch | See §6. APScheduler only fires a few fixed ticks; what is due is decided by SQL (`next_run_at <= now()`), so restarts and multiple replicas are safe. APScheduler 4.x was pre-release when last checked *(verify)*; do not adopt it. |
| Long-running work | In-process bounded thread pool; status stored on the target row (`sync_run.status`, `job_match.status`, …); UI polls | Upgrade path if needed: a Postgres-backed queue (e.g. Procrastinate) — still no Redis. |
| File storage | `FileStorage` protocol + `LocalFileStorage` (volume `DATA_DIR/files`); metadata in `stored_file` table; all downloads go through an authorising API endpoint | §3.3. S3-compatible implementation later without touching callers. |
| Auth | **Own minimal implementation**: `user` + server-side `session` tables, opaque session cookie, Argon2id. No JWT, no fastapi-users | ADR 0003. |
| Tenancy | `user_id` on every private row + repository scoping + **Postgres RLS as a second layer** + two-user tests | ADR 0002. |
| Frontend | React + TypeScript + Vite + Tailwind + shadcn/ui, TanStack Query, React Router | Baseline confirmed. |
| Typed API client | FastAPI OpenAPI → committed `apps/api/openapi.json` → **`openapi-typescript` (types) + `openapi-fetch` (tiny typed client)**, wrapped by TanStack Query hooks | Types-only generation, almost no runtime, small blast radius on upgrades. `@hey-api/openapi-ts` and `orval` generate more (SDK + hooks) but add generator churn; reconsider if hand-written hooks become a burden. CI fails if the committed spec or generated types drift. |
| Tests | Pytest (API, against Postgres), Vitest (web), Playwright (E2E) | Baseline confirmed. |
| IDs / time | UUIDv7 primary keys generated app-side; all timestamps `timestamptz` in UTC; original source dates kept as received; display in the user's time zone (`user.timezone`) | Stable, sortable, non-enumerable identifiers. |

API conventions: prefix `/api/v1`; explicit `operation_id` on every route (they become client function names); every route declares a response model; errors as RFC 9457 problem JSON; cursor pagination (`?cursor=&limit=`); a resource owned by someone else returns **404**, never 403.

Contract-first rule for parallel agents: the Pydantic schemas + route signatures of a module are merged (returning 501) before UI and service implementation start; the web agent codes against the generated types.

## 3. Module boundaries

### 3.1 Backend layout

The package name follows whatever the skeleton (T-006) created; shown here as `app/`.

```text
apps/api/
  app/
    main.py            # app factory, routers, middleware, lifespan (scheduler start/stop)
    config.py          # pydantic-settings; SecretStr for secrets
    core/
      db.py            # engine, session factory, user-scoped session (sets RLS context)
      security/        # passwords, sessions, CSRF, crypto (token encryption)
      http/            # safe_fetch.py (SSRF-safe client), rate limiting
      storage/         # FileStorage protocol, LocalFileStorage
      sanitize.py      # HTML sanitising, text extraction
      logging.py       # structured logs + redaction
      errors.py, ids.py, clock.py
    modules/
      identity/        # user, session, settings, export/delete account
      profile/         # user_profile, profile_version, resume, resume_version
      sources/         # source, source_subscription, sync_run, source_suggestion
        connectors/    # base.py (contract), registry.py, one file per connector
      jobs/            # job, job_source, user_job, normalize.py, dedup.py
      companies/       # company, user_company, contact
      applications/    # application, application_contact, application_event,
                       # follow_up_task, transitions.py, projection.py, metrics.py
      matching/        # rules.py, engine.py, job_match
      ai/              # provider.py (protocol), service.py, prompts/, providers/, ai_usage
      documents/       # resume rendering (PDF), draft_message
      email/           # email_connection, email_message, gmail client, sync, classify, correlate
      scheduler/       # runner.py, locks.py, ticks.py
      audit/           # audit_log
    migrations/        # Alembic
  tests/               # mirrors modules/; tests/isolation/ holds the two-user suite
```

Each module has `models.py`, `schemas.py`, `repo.py`, `service.py`, `router.py` (only what it needs).

### 3.2 Dependency rules

- `router → service → repo → models`. Routers hold no business logic; repos hold no HTTP.
- A module calls another module only through that module's `service` functions, never its repo or models' internals. Cross-module foreign keys are allowed.
- `sources/connectors/*` and `ai/providers/*` are pure integration code: **no DB access, no imports from other modules**. They receive a context object and return data.
- `core/` imports nothing from `modules/`.
- `scheduler/` only orchestrates: it calls services (`sources.sync`, `email.sync`, `applications.followups`, `matching.refresh`).
- Enforced by an import-linter contract in CI (cheap; worth it with several agents).

### 3.3 File storage

```python
class FileStorage(Protocol):
    def put(self, key: str, data: BinaryIO, *, content_type: str) -> None: ...
    def open(self, key: str) -> BinaryIO: ...
    def delete(self, key: str) -> None: ...
    def exists(self, key: str) -> bool: ...
```

Keys are server-generated: `u/{user_id}/{kind}/{uuid}` — never derived from user file names. `stored_file` keeps owner, kind, original name, detected MIME type, size, SHA-256. Files are served only by `GET /api/v1/files/{id}` after an ownership check, with `Content-Disposition: attachment` and `X-Content-Type-Options: nosniff`.

## 4. Data model

Conventions: every table has `id uuid pk`, `created_at`, `updated_at`. **P** = private (has `user_id not null`, RLS enabled). **C** = shared catalog. Private tables referencing other private tables use **composite foreign keys** `(user_id, x_id) → x(user_id, id)` so a row can never point at another user's row, even through a bug.

### 4.1 Catalog vs private

- **Catalog (shared, public-posting data only):** `source`, `job`, `job_source`, `company`.
- `job` and `company` carry `owner_user_id uuid null`. `NULL` = shared catalog row (came from a connector). Non-null = created manually/imported by that user and visible only to them (their notes or a pasted description must not leak to others). Repositories always filter `owner_user_id IS NULL OR owner_user_id = :me`.
- **Everything else is private**, including `contact` (third-party personal data: kept per user, with provenance, never pooled across users in the MVP).
- Catalog rows never store per-user state. Saved/dismissed/notes live in `user_job` / `user_company`.

### 4.2 Entities

**Identity**

| Table | Key fields | Constraints / indexes |
|---|---|---|
| `user` | email (citext), password_hash, display_name, timezone, role (`owner`/`member`), status, last_login_at | unique(email) |
| `session` | user_id, token_hash (SHA-256 of cookie value), created_at, last_seen_at, expires_at, user_agent | unique(token_hash); idx(user_id) |
| `user_settings` **P** | theme, followup_days (default 7), sync_interval_hours (default 6), matching_config jsonb (weights, hard rules), matching_config_hash, ai_monthly_budget_microusd, ai_enabled, tone_prefs jsonb, retention prefs | unique(user_id) |
| `stored_file` **P** | kind, storage_key, original_name, mime, size_bytes, sha256 | unique(storage_key); idx(user_id, sha256) |

**Profile and résumés**

| Table | Key fields | Constraints / indexes |
|---|---|---|
| `user_profile` **P** | facts jsonb (experience, education, projects, languages, skills — each item has `confirmed: bool`), preferences jsonb (locations, roles, seniority, company types, work mode, work authorisation if provided), current_version_id | unique(user_id) |
| `profile_version` **P** | version_no, facts jsonb, preferences jsonb, content_hash, origin (`manual`/`import`/`ai_extract_confirmed`) | unique(user_id, version_no); immutable rows |
| `resume` **P** | title, kind (`original_upload`/`structured`), original_file_id (immutable upload), template_key, is_default, archived_at | idx(user_id) |
| `resume_version` **P** | resume_id, version_no, content jsonb (structured résumé schema), content_hash, parent_version_id, origin (`import`/`manual`/`ai`), job_id?, company_id?, application_id?, change_notes jsonb (per-change justification, accepted/rejected), pdf_file_id?, locked_at | unique(resume_id, version_no); immutable once `locked_at` is set (set when recorded as sent) |

**Sources and sync**

| Table | Key fields | Constraints / indexes |
|---|---|---|
| `source` **C** | connector_key, connector_version, name, base_url, config jsonb (no secrets), config_hash, health (`ok`/`degraded`/`failing`/`unsupported`), cursor text, next_run_at, last_success_at, consecutive_failures | unique(connector_key, config_hash); idx(next_run_at) |
| `source_subscription` **P** | source_id, status (`pending_approval`/`active`/`paused`/`removed`), frequency_hours, filters jsonb, approved_at | unique(user_id, source_id) |
| `sync_run` **C** (visible to subscribers) | source_id, trigger (`schedule`/`manual`), triggered_by_user_id?, status, started_at, finished_at, heartbeat_at, cursor_before, cursor_after, is_full_listing, counts (fetched/created/updated/unchanged/item_errors), error_class, error_message (redacted) | **partial unique(source_id) where status = 'running'**; idx(source_id, started_at desc) |
| `source_suggestion` **P** | url, suggested_connector_key?, evidence jsonb, country, sector, expected_value, status (`pending`/`approved`/`rejected`), resulting_source_id? | unique(user_id, url_hash) |

A source runs once regardless of how many users subscribe. Removing a source for a user sets the subscription to `removed`; the catalog rows, jobs and any applications stay intact.

**Jobs**

| Table | Key fields | Constraints / indexes |
|---|---|---|
| `job` **C** | owner_user_id?, company_id, title, title_norm, location_raw, location_norm, country, work_mode?, seniority?, employment_type?, description_raw, description_html_safe, description_text, tech_tags text[], canonical_url, canonical_url_hash, posted_at?, first_seen_at, last_seen_at, status (`open`/`expired`/`unknown`), expired_at?, expiry_evidence?, content_hash, fingerprint, merged_into_id?, possible_duplicate_of_id? | partial unique(canonical_url_hash) where owner_user_id is null and merged_into_id is null; unique(owner_user_id, canonical_url_hash) where owner_user_id is not null; idx(fingerprint); idx(company_id); idx(status, first_seen_at desc); GIN full-text on title+description_text; GIN `pg_trgm` on title_norm |
| `job_source` **C** | job_id, source_id, external_id?, source_url, raw_hash, first_seen_at, last_seen_at, missing_runs (int), gone_at? | unique(source_id, external_id) where external_id is not null; unique(source_id, source_url_hash); idx(job_id) |
| `user_job` **P** | job_id, state (`new`/`seen`/`saved`/`dismissed`), state_changed_at, notes, feedback jsonb | unique(user_id, job_id); idx(user_id, state) |
| `job_match` **P** | job_id, status (`pending`/`ready`/`failed`), engine (`rules`/`rules+ai`), score 0–100, confidence, breakdown jsonb (per-weight scores), strengths, gaps, unconfirmed_hard_requirements, evidence jsonb (verbatim quotes with offsets), job_content_hash, profile_hash, criteria_hash, engine_version, prompt_version?, model?, cache_key, is_current | unique(user_id, job_id, cache_key); partial unique(user_id, job_id) where is_current; idx(user_id, score desc) where is_current |

**Companies and contacts**

| Table | Key fields | Constraints / indexes |
|---|---|---|
| `company` **C** | owner_user_id?, name, name_norm, primary_domain?, website_url, careers_url, linkedin_url, description, sector, size_range, hq_country, hq_city, tech_tags, stage, provenance jsonb (field → source URL + verified_at), merged_into_id? | partial unique(primary_domain) where owner_user_id is null and primary_domain is not null; idx(name_norm) trigram |
| `user_company` **P** | company_id, state (`suggested`/`interested`/`contacted`/`dismissed`), fit_reason, notes, origin (`manual`/`discovery`/`job`) | unique(user_id, company_id) |
| `contact` **P** | company_id, full_name, title, role_type (`ceo`/`cto`/`founder`/`recruiter`/`hiring_manager`/`other`), profile_url, email?, email_status (`published`/`inferred`/`user_provided`), source_url, verified_at, confidence, notes | unique(user_id, company_id, lower(email)) where email is not null; idx(user_id, company_id). `inferred` addresses are always labelled in the UI and never auto-used |

**Applications (CRM)**

| Table | Key fields | Constraints / indexes |
|---|---|---|
| `application` **P** | company_id (required), job_id? (null = spontaneous), kind (`posted`/`spontaneous`), status (projection), title_snapshot, primary_channel, first_sent_at?, last_activity_at, last_human_reply_at?, notes, archived_at | partial unique(user_id, job_id) where job_id is not null and status not in ('rejected','withdrawn','closed'); idx(user_id, status); idx(user_id, company_id). Several applications per company are allowed |
| `application_contact` **P** | application_id, contact_id, channel (`email`/`linkedin`/`web`/`other`), role | unique(application_id, contact_id, channel) |
| `application_event` **P** | application_id, type, origin (`manual`/`gmail`/`ai`/`system`), occurred_at (real-world time), recorded_at, from_status?, to_status?, channel?, payload jsonb, confidence?, explanation?, email_message_id?, draft_message_id?, resume_version_id?, idempotency_key, reverts_event_id?, reverted_at?, reverted_by_event_id? | unique(user_id, idempotency_key); idx(application_id, occurred_at); append-only |
| `follow_up_task` **P** | application_id, due_at, status (`pending`/`done`/`cancelled`/`snoozed`), origin, reason, cancel_reason?, completed_at | partial unique(application_id) where status = 'pending'; idx(user_id, status, due_at) |
| `draft_message` **P** | application_id?, company_id, job_id?, contact_id?, channel (`email`/`linkedin_invite`/`linkedin_message`/`cover_letter`/`follow_up`), subject?, body, status (`draft`/`approved`/`marked_sent`/`discarded`), origin (`ai`/`manual`), parent_id?, context_hash, prompt_version?, model?, missing_info jsonb, attached_resume_version_id?, marked_sent_at? | idx(user_id, application_id) |

**Email (optional integration)**

| Table | Key fields | Constraints / indexes |
|---|---|---|
| `email_connection` **P** | provider (`gmail`), provider_account_id (Google `sub`), email_address, scopes, refresh_token_enc, key_id, status (`active`/`expired`/`revoked`/`error`), history_id, sync_window_days, query_config jsonb, last_sync_at, last_error | unique(user_id, provider, provider_account_id) |
| `email_message` **P** (the spec's *EmailEvent*) | connection_id, provider_message_id, provider_thread_id, rfc822_message_id, in_reply_to, from_addr, from_domain, to_addrs, subject, snippet (≤ 200 chars), sent_at, direction (`sent`/`received`), classification, class_confidence, classifier (`rules`/`ai` + version), application_id?, link_status (`auto_linked`/`suggested`/`needs_review`/`confirmed`/`rejected`/`unrelated`), link_confidence, explanation | unique(connection_id, provider_message_id); idx(user_id, provider_thread_id); idx(user_id, link_status). **No full bodies stored** (see `docs/research/GMAIL.md`) |

**AI and audit**

| Table | Key fields | Constraints / indexes |
|---|---|---|
| `ai_usage` **P** | task, provider, model, prompt_id, prompt_version, input_tokens, output_tokens, cost_microusd (estimate), status (`ok`/`invalid_output`/`timeout`/`error`/`blocked_budget`), latency_ms, entity_type, entity_id, request_hash | idx(user_id, created_at) |
| `audit_log` **P** (user_id nullable for system rows) | actor (`user`/`system`/`scheduler`), action, entity_type, entity_id, origin, metadata jsonb (redacted), ip? | idx(user_id, created_at desc) |

Not separate tables in the MVP: interviews (an `application_event` of type `interview_scheduled` with `payload.scheduled_at`), the Overview "pending actions" list (derived by query from follow-ups due, `email_message.link_status = 'needs_review'`, pending source suggestions, drafts in `draft`), prompt versions (files in the repo).

### 4.3 Ownership enforcement (ADR 0002)

1. **Schema:** `user_id not null` + composite FKs on every private table.
2. **Application:** the only way to get a DB session inside a request is `get_user_session()`, which is bound to the authenticated user. Repositories take that session and always filter by `user_id`; there is no repository method that accepts an arbitrary `user_id` from request data.
3. **Database (RLS):** every private table has `ENABLE ROW LEVEL SECURITY` and a policy `user_id = nullif(current_setting('app.user_id', true), '')::uuid` (fail-closed: no context → no rows). The API connects as a non-owner role (`ynr_app`); migrations run as the owner role (`ynr_migrator`). The session factory runs `select set_config('app.user_id', :uid, true)` at the start of each transaction (transaction-local, so pooled connections cannot leak context).
4. **Background work:** the scheduler lists users from `user` (not RLS-protected, repository-scoped) and opens one user-scoped transaction per user. No `BYPASSRLS` role exists at runtime.
5. **Tests:** `tests/isolation/` creates users A and B and, for every private resource type, asserts B gets 404 on read/update/delete and never sees A's rows in lists, files or exports. A schema test asserts every table with a `user_id` column has RLS enabled and a policy — a new table without it fails CI.

Catalog tables (`job`, `company` with `owner_user_id`) are scoped at the repository layer only; they hold public posting data, so the second layer is not justified there.

### 4.4 Application status and events

Statuses: `saved`, `preparing`, `sent`, `replied`, `interview`, `offer`, `rejected`, `withdrawn`, `closed`. Terminal: `rejected`, `withdrawn`, `closed` (`offer` is not terminal).

- **Manual changes:** any status → any other status (the user can always correct). Recorded as an event with `from_status`/`to_status`.
- **Automatic changes (`gmail`/`ai`):** only this forward table, and only above the confidence threshold; anything else goes to the review queue.

| From | Allowed automatic targets |
|---|---|
| `saved`, `preparing` | `sent` (evidence: a sent email linked with high confidence) |
| `sent` | `replied`, `interview`, `rejected` |
| `replied` | `interview`, `rejected`, `offer` |
| `interview` | `offer`, `rejected` |
| `offer`, terminal states | none |

Never automatic: `withdrawn`, `closed`, any backwards move, anything triggered by an auto-acknowledgement, a bounce, or silence. An auto-acknowledgement records an event without changing status; a bounce records an event and raises a pending action.

**Event sourcing-lite:** `application_event` is append-only and is the source of truth for history; `application.status` and the date columns are a **projection** recomputed by one function (`projection.rebuild(application)`) from non-reverted events in `occurred_at` order. Event types: `created`, `status_changed`, `message_sent`, `email_received`, `auto_ack_received`, `bounce_received`, `interview_scheduled`, `note_added`, `contact_added`, `resume_attached`, `followup_scheduled`, `followup_done`, `followup_cancelled`, `field_changed`, `reverted`.

**Undo:** append a `reverted` event pointing at the target (`reverts_event_id`), stamp the target's `reverted_at`, rebuild the projection, and re-evaluate follow-ups. Nothing is deleted, so origin and explanation stay auditable.

**Idempotency:** `idempotency_key` is unique per user — `gmail:{message_id}:{type}` for email-derived events, a client-generated UUID for UI actions — so re-syncs and double-clicks cannot duplicate history.

**Follow-ups:** when an application reaches `sent` (or a new outbound message is logged) a `follow_up_task` is created at `occurred_at + user_settings.followup_days`. At most one pending task per application. It is cancelled automatically (with `cancel_reason`) on a human reply, interview, offer or terminal status; undoing that event restores it. A due follow-up is an action on Overview, not a status.

**Metrics (Overview):** *applications sent* = applications with a `sent` transition in the period; *human replies* = applications with `last_human_reply_at` in the period (auto-acknowledgements excluded by event type); *interviews* = `interview_scheduled` events or transitions to `interview`; *new opportunities* = `user_job.state = 'new'` with a current match above the user's threshold. Companies contacted is a separate count (distinct `company_id` with a `message_sent` event).

### 4.5 Job deduplication and expiry

Layered, cheapest first, inside the visibility scope (shared rows ∪ the user's own rows):

1. **External id:** `(source_id, external_id)` → same `job_source`, update in place.
2. **Canonical URL:** normalised (lower-case host, tracking parameters and fragment removed, trailing slash rules) → `canonical_url_hash`.
3. **Fingerprint:** `sha256(company_id | title_norm | location_norm)`. A fingerprint hit merges automatically **only if** description similarity is above a threshold and posting dates are within a window; this stops two genuinely different openings with the same title from collapsing.
4. **Similarity:** trigram similarity on title within the same company → not merged; flagged via `possible_duplicate_of_id` for the user to confirm.

A merge repoints `job_source` rows to the surviving job and leaves a tombstone (`merged_into_id`) so existing links, `user_job` rows and applications keep resolving. All provenances are kept.

Expiry: a job becomes `expired` only with evidence — the source explicitly reports it closed, the canonical URL returns 404/410, or it was absent from **two consecutive successful full-listing runs** of every source that carried it (`job_source.missing_runs`). Failed or partial runs never increment `missing_runs`. `expiry_evidence` records which rule fired.

### 4.6 Versioning and cache keys

| Thing | Hash input | Used for |
|---|---|---|
| `job.content_hash` | normalised title, description text, location, mode, seniority | detect real changes on re-sync; match cache |
| `profile_version.content_hash` | canonical JSON of facts + preferences | match cache; résumé/message context |
| `user_settings.matching_config_hash` | weights + hard rules | match cache |
| `job_match.cache_key` | job hash + profile hash + criteria hash + engine version + prompt version + model | reuse or recompute a match |
| `resume_version.content_hash` | canonical résumé JSON | dedupe versions; PDF render cache |
| `draft_message.context_hash` | profile hash + job hash + company facts + contact + channel + prompt version | avoid regenerating identical drafts |

A change to any input makes the current match stale (`is_current` flips when the replacement is ready); old rows are kept for explanation history. Rules always run; the AI stage runs only for jobs that pass the rules threshold and only within budget.

## 5. Connector contract and sync

```python
class ConnectorCapabilities(BaseModel):
    incremental: bool            # supports a cursor
    full_listing: bool           # a run can enumerate everything currently open
    stable_external_id: bool
    provides_posted_at: bool

class RawItem(BaseModel):
    external_id: str | None
    url: str
    payload: dict                # untouched source data

class FetchPage(BaseModel):
    items: list[RawItem]
    next_cursor: str | None
    is_last: bool

class NormalizedJob(BaseModel):  # absent fields stay None — never invented
    external_id: str | None; url: str; title: str; company_name: str
    company_domain: str | None; location_raw: str | None; description_html: str | None
    posted_at: datetime | None; work_mode: str | None; seniority: str | None
    employment_type: str | None; tech_tags: list[str] = []

class Connector(Protocol):
    key: ClassVar[str]
    version: ClassVar[int]
    capabilities: ClassVar[ConnectorCapabilities]
    config_model: ClassVar[type[BaseModel]]

    def validate_config(self, config: BaseModel) -> list[ConfigIssue]: ...   # pure, no network
    def probe(self, config: BaseModel, ctx: FetchContext) -> ProbeResult: ... # one light request
    def fetch(self, config: BaseModel, cursor: str | None,
              ctx: FetchContext) -> Iterator[FetchPage]: ...
    def normalize(self, item: RawItem, config: BaseModel) -> NormalizedJob: ...
```

`FetchContext` supplies the SSRF-safe HTTP client, a per-host rate limiter, a deadline, a page/item budget and a logger. Connectors never open their own HTTP clients and never touch the database. A connector is added by writing one file and registering it; fixtures of recorded responses back its tests, with live checks kept in a separate, opt-in test marker.

**Sync run lifecycle:** `queued → running → succeeded | partial | failed | cancelled`.

1. A tick (every 60 s) selects due sources (`next_run_at <= now()` with at least one active subscription) using `FOR UPDATE SKIP LOCKED`; a manual "Sync now" inserts a `queued` run directly.
2. Starting a run inserts/updates the row to `running`; the partial unique index guarantees one running run per source. A `heartbeat_at` is updated per page; on startup, `running` rows with a stale heartbeat are marked `failed (stale)`.
3. For each page: normalise items individually (an item that fails is counted and skipped), upsert `job_source`/`job`/`company` through the dedup layers, and **commit the page together with the new cursor**. Re-running a page is a no-op by construction.
4. Finish: `succeeded` (no errors), `partial` (some item errors, or deadline hit — cursor keeps progress), `failed` (nothing usable). Only `succeeded` runs with `is_full_listing` take part in expiry counting.
5. Failure handling: retries with exponential backoff and jitter inside a run for transient errors (bounded); across runs, `consecutive_failures` pushes `next_run_at` back exponentially and flips `source.health` to `failing` after a threshold, which the Sources screen and Overview surface. One source failing never blocks others (separate run, separate transaction, exception boundary in the runner).

Because the app is local, nothing syncs while it is stopped; the UI shows "last synced" and catches up on start (overdue sources run once, not once per missed interval).

## 6. Scheduler

- One process-wide `BackgroundScheduler` started in the FastAPI lifespan when `SCHEDULER_ENABLED=true`.
- **Leader lock:** on start the scheduler takes `pg_try_advisory_lock(<constant>)` on a dedicated connection held for the process lifetime. If it fails, this replica does not schedule (it retries periodically, so a standby takes over when the leader dies). With several API replicas, exactly one schedules; alternatively run one dedicated container with the flag on and the rest off.
- **Ticks (fixed, in code):** `sources.sync_due` (60 s), `email.sync_due` (15 min), `applications.followups_due` (15 min), `matching.refresh_stale` (5 min), `maintenance.cleanup` (daily: expired sessions, stale runs, retention).
- Ticks only enqueue/trigger; the work is idempotent and guarded by row-level locks, so a duplicated tick is harmless.

## 7. AI provider abstraction (interfaces only)

```python
class AITask(StrEnum):
    EXTRACT_PROFILE; MATCH_JOB; CLASSIFY_EMAIL; RESEARCH_COMPANY; TAILOR_RESUME; DRAFT_MESSAGE

class AIRequest(BaseModel, Generic[T]):
    task: AITask
    prompt_id: str; prompt_version: int
    instructions: str                    # trusted, from the prompt registry
    trusted_context: dict                # e.g. confirmed profile facts
    untrusted_documents: list[Document]  # job text, email text, web pages — clearly delimited
    output_schema: type[T]               # Pydantic model
    tier: Literal["small", "standard", "strong"]
    max_output_tokens: int; timeout_s: float

class AIResult(BaseModel, Generic[T]):
    output: T
    model: str; input_tokens: int; output_tokens: int
    cost_microusd: int; latency_ms: int; provider_request_id: str | None

class AIProvider(Protocol):
    name: str
    def generate_structured(self, request: AIRequest[T]) -> AIResult[T]: ...
```

`AIService` is the only entry point for the rest of the app and adds what providers must not each reimplement:

- **Model routing:** `(task, tier) → provider + model` from configuration, so classification, matching and writing can use different models.
- **Prompt versioning:** prompts are files `ai/prompts/{prompt_id}/v{n}.md`; id + version (+ file hash) go into `ai_usage` and into cache keys. Changing a prompt means a new version file.
- **Budget:** before each call, estimated cost is checked against the user's monthly budget; over budget → `BudgetExceeded`, recorded as `blocked_budget`, and the caller uses its deterministic fallback.
- **Validation and retries:** output parsed into the Pydantic schema; at most two retries (transient error or invalid output); then a clear typed error.
- **Usage:** one `ai_usage` row per attempt, with estimated cost.
- **Providers shipped:** `NullProvider` (AI disabled — every feature keeps a manual/deterministic path) and `FakeProvider` (tests). Real providers are chosen from `docs/research/AI_MATCHING_CV.md` (T-005).
- The model has **no tools and takes no actions**; it returns data. Post-checks are deterministic: evidence quotes must be substrings of the source text, and a tailored résumé may only contain employers, titles, dates, skills, degrees and metrics present in the confirmed profile facts — violations are rejected or flagged, not shown as accepted.

## 8. Security

### 8.1 SSRF-safe fetcher (`core/http/safe_fetch.py`)

The single outbound HTTP path for user-supplied URLs and connectors:

- Schemes `http`/`https` only; ports 80/443 unless a connector allow-lists another; no credentials in URLs.
- Resolve DNS first; **every** resolved address must be globally routable (reject loopback, private, link-local incl. `169.254.169.254`, CGNAT, multicast, reserved, IPv6 ULA/link-local, IPv4-mapped IPv6). Then **connect to the validated IP** (pinned) while keeping the original Host header and TLS server name, which closes the DNS-rebinding gap between check and use.
- Redirects are followed manually (max 5) and each hop is validated again; cross-scheme downgrade to `http` is refused for `https` origins.
- Timeouts (connect 5 s, read 15 s, total 30 s), streamed body with a hard size cap (5 MB default), content-type allow-list, decompression cap.
- No cookies, no ambient proxy/env settings (`trust_env=False`), an honest User-Agent, per-host rate limit, `robots.txt` respected for the generic HTML path.
- Compose-internal hostnames (e.g. `db`) fail the public-address rule by construction. Covered by a table-driven test of malicious URLs (decimal/hex IPs, redirects to metadata, rebinding stub, oversized bodies).

### 8.2 Untrusted content

Job descriptions, web pages, emails, uploaded CVs **and model output** are untrusted data.

- **XSS:** HTML is sanitised server-side on ingest with an allow-list sanitiser (`nh3`) into `description_html_safe`; the raw value is kept for re-processing but never served as HTML. The frontend renders text by default; the one `SafeHtml` component sanitises again (DOMPurify) and is the only place allowed to set inner HTML (lint rule). External links: `http(s)` only, `rel="noopener noreferrer"`. A strict Content-Security-Policy (no inline script) is set by the API/reverse proxy.
- **Files:** size limit, MIME detection from content (not extension), PDF/DOCX parsing with time and size limits (DOCX is a zip — cap decompressed size), stored under random keys, never served inline.
- **Prompt injection:** untrusted text is passed in delimited document blocks with a fixed instruction that it is data; the model has no tools, no secrets in context, and can only return schema-validated suggestions. Anything that changes state passes deterministic gates (allowed transition table, confidence threshold, review queue, undo). Email and profile data sent to a provider is minimised (only the candidate message, truncated; never the mailbox).

### 8.3 Secrets, tokens, logs

- Secrets only in environment/`.env` (git-ignored), loaded as `SecretStr`: `APP_SECRET_KEY`, `TOKEN_ENCRYPTION_KEYS`, provider keys, Google OAuth client secret. Never sent to the browser; never placed in prompts.
- **OAuth tokens:** refresh tokens encrypted at application level (`cryptography` Fernet via `MultiFernet` for key rotation; `key_id` stored beside the ciphertext). Access tokens are kept in memory only. Disconnect revokes at the provider and deletes the row and imported email data.
- **Passwords:** Argon2id. **Sessions:** only a hash of the token is stored.
- **Logs:** structured logging with a redaction processor (authorisation headers, cookies, tokens, passwords, email addresses and subjects, file names); request/response bodies are never logged; a test scans captured logs for seeded secret values. The "technical logs" in Settings read `sync_run` and `audit_log`, not raw log files.
- **Network exposure:** compose binds API, web and Postgres to `127.0.0.1` only. Exposing the app is an explicit, documented step (TLS, `Secure` cookies, closed registration).

### 8.4 Backups

`scripts/backup` produces `pg_dump --format=custom` plus an archive of the files volume into a git-ignored `backups/` folder with a timestamp; `scripts/restore` reverses it; the restore path is exercised by a test/CI job against the seed data. `TOKEN_ENCRYPTION_KEYS` is **not** inside the backup: losing it only means reconnecting Gmail. Backups contain personal data and are the user's to protect (documented).

### 8.5 Privacy hooks (built now, cheap)

Because every private table has `user_id`, **export** (JSON + files zip) and **account deletion** (cascade + file removal) are generic walks over a registry of private tables. Third-party contact data keeps `source_url` and `verified_at` so its origin can always be shown and removed.

## 9. First vertical slice (Phases 1–3)

Goal: within the first slices the Product Owner can track his real job search, before any connector or AI exists.

| Slice | Delivers | Proves |
|---|---|---|
| **S1 — Foundations** | Migrations; `user`/`session`; first-run "create owner account"; login; user-scoped session + RLS; two-user isolation harness; app shell (sidebar, light/dark); `user_settings`; generated TS client wired in CI | Auth, tenancy and the contract pipeline end to end |
| **S2 — Manual jobs and companies** | Add a job by hand or **import from URL** (safe fetcher + schema.org `JobPosting` JSON-LD when present, manual completion otherwise); company created/linked; Jobs table with save/dismiss; job detail with sanitised description | Catalog/private split, SSRF fetcher, sanitising |
| **S3 — Applications CRM** | "Log application" in a few clicks from a job, or spontaneous from a company (no job); kanban + table; status changes as events; undo; notes; automatic 7-day follow-up; Overview with the four counters and pending actions | Event model, projection, follow-ups, metrics |
| **S4 — Profile** | Editable profile facts and preferences with versions; upload and keep the original CV file (no extraction yet) | Versioning, file storage |
| **S5 — First real connector** | Sources screen, subscriptions, scheduler + advisory lock, sync runs, dedup layers 1–3, one ATS connector chosen from `docs/research/SOURCES.md`; then the second | Connector contract, idempotent sync |

S1→S3 is the thinnest path with daily value ("where did I apply, who answered, what is due"). S4 and S5 can run in parallel with S3 once S1 is merged. Matching, CV tailoring, messages and Gmail (Phases 4–5) plug into tables that already exist.

## 10. Open points

- Package/import name and exact Postgres image version: take from the skeleton (T-006) and record here.
- APScheduler major version and `nh3`/Argon2 library choices: pin and confirm at implementation time.
- Similarity thresholds for dedup and auto-apply confidence for email: start conservative, tune with real data.
- Whether catalog data may be shared between users for every source depends on each source's terms (`docs/research/SOURCES.md`); the `owner_user_id` column lets a source be marked private-only without schema change.

## 11. Implementation notes: deviations in S1 foundations (T-101)

- **Layout:** DB code lives in `app/db/` (`session.py` for the engine and RLS context, `rls.py` for policy helpers, `models.py` as the model registry), as the skeleton created it, not in `app/core/db.py`. Config stays in `app/core/config.py`. Argon2 library: `argon2-cffi` 25.x.
- **DB roles locally:** migrations run as the compose superuser from `DATABASE_URL` instead of a dedicated `ynr_migrator`. The API uses `ynr_app` from a new `APP_DATABASE_URL`. Migration 0002 creates `ynr_app` NOLOGIN; `alembic/env.py` sets its LOGIN password from `APP_DATABASE_URL` after each upgrade. The API refuses connections whose role is superuser, `BYPASSRLS` or a table owner. A real non-superuser `ynr_migrator` is a deployment concern for later.
- **`session` is RLS-protected** (§4.2 lists it as non-private). Policy: `user_id = app_current_user_id() OR token_hash = app_current_session_token_hash()`, so a lookup only finds the presented token and the schema test needs no exemption. `user` has no `user_id` column and no RLS (login must find it first); it is accessed only through the identity repository.
- **Endpoints:** `GET /api/v1/me` (not `/auth/me`), plus `GET /api/v1/auth/status` (setup required, registration open) and `POST /api/v1/auth/register` (only when `REGISTRATION_MODE=open`). `POST /api/v1/auth/password` was added in T-108. `/api/health` stays unversioned.
- **Profile versions:** a `PUT /api/v1/profile` whose content hash equals the current version's does not create a new version, because versions represent real changes (this matches the cache-key role of `content_hash`). `profile_version` is append-only: `ynr_app` has no UPDATE or DELETE grant, and a `BEFORE UPDATE` trigger blocks updates.
- **CSRF:** an Origin / `Sec-Fetch-Site` middleware as in ADR 0003. Requests with neither header (non-browser clients) are allowed only when they carry no session cookie (tightened in T-108).
- **Login rate limit:** in memory, per process (email and IP buckets). Running several replicas needs a shared Postgres-backed limiter first.

### Deviations in jobs backend (T-107)

- **Layout:** `sources/` (source, source_subscription, sync_run, `sync.py`, `locks.py`), `jobs/` (job, job_source, user_job, `ingest.py` for dedup/expiry), `companies/` (company, user_company, contact), `scheduler/runner.py`, `app/scripts/import_companies.py`. Connectors stay in `modules/connectors/` (T-104/T-105), not `sources/connectors/`. HTML sanitising is `app/core/sanitize.py` (nh3, MIT).
- **Connector contract:** the async `BoardConnector.fetch()` snapshot API from T-104 is used (one request, `FetchResult.complete`), called with `asyncio.run` from worker threads; no pages/cursors. `sync_run` therefore commits once per run, with a savepoint per item.
- **Catalog RLS:** `company` and `job` also get an RLS policy (`owner_user_id IS NULL OR owner_user_id = app_current_user_id()`), stronger than §4.3 (repository-only). Sync runs without a user context and can only see/write shared rows. `ynr_app` has no DELETE on catalog tables.
- **Job status values:** `open` / `closed_evidence` / `unknown` (not `expired`), with `closed_at` + `closed_evidence` jsonb. Closing needs **one** successful full listing without the job from every source that carried it (`MISSING_RUNS_TO_CLOSE = 1`, per the T-107 brief), not two as in §4.5. A partial run (connector incomplete or any item failing to persist) never counts.
- **Dedup:** fingerprint matches are never merged automatically, even when the connector's `fingerprint_decision` returns `merge`; the new job gets `possible_duplicate_of_id`. Canonical-URL merges are refused when the existing job already has a provenance from the same source (distinct external ids of one board never collapse). No merge/tombstone (`merged_into_id`) yet.
- **Sync lifecycle:** no `queued` state and no heartbeat. Concurrency is a per-source session advisory lock (`pg_try_advisory_lock(class, hashtext(source_id))`) plus the partial unique index on running runs; a `running` row found while holding the lock is marked `failed (stale)`. Single-source "sync now" is synchronous (returns the finished run, 409 if locked); "sync all" runs in a small in-process thread pool (202).
- **Scheduling:** no `source.next_run_at`. Due = `last_attempt_at + min(active subscriber interval) × 2^min(consecutive_failures, 3)`. Subscriptions are private, so the scheduler reads them per user in user-scoped transactions (§4.3 rule 4). Only the `sources.sync_due` tick exists.
- **Subscriptions:** statuses `active` / `paused` / `removed` (no `pending_approval`), `interval_hours` per subscription. The import script subscribes the user to imported verified boards (`--no-subscribe` to skip).
- **Companies:** fields follow the research import (`is_startup`, `city`, `country`, `ats_type/token/verified`, `tech_tags`, `provenance.sources`); no `merged_into_id`, `size_range`, trigram index yet. Shared-company matching is by domain, then normalised name. `user_company` has `watching` + `notes` + `fit_reason` instead of the §4.2 state enum.
- **Contacts:** `kind` (`generic_email`/`person`), nullable name and email (one required), `verification` (`verified`/`unverified`/`inferred`), `confidence` (`high`/`medium`/`low`), `source_url`, `verified_at`. No `role_type` enum (free-text `role`).
- **Pagination:** opaque cursors encode an offset (small lists); can switch to keyset without an API change.

### Auth hardening after the R-101 security review (T-108)

- **First-run setup token:** `POST /api/v1/auth/setup` requires `setup_token`, a one-time secret printed to the API console at startup while no account exists (random per process unless `SETUP_TOKEN` is set). Alternative: `uv run python -m app.scripts.create_owner`. Setup stays impossible once any account exists (409).
- **`user` least privilege (migration 0007):** RLS on `user` (`id = app_current_user_id()`); `ynr_app` gets column grants only (SELECT without `password_hash`; UPDATE on `display_name`, `timezone`, `last_login_at`, `updated_at`; no INSERT/DELETE). Pre-context auth uses SECURITY DEFINER functions with a fixed `search_path`, EXECUTE revoked from PUBLIC: `auth_users_exist`, `auth_lookup_user(email)` (id, hash, status), `auth_create_user` (owner only on an empty installation, Argon2id hashes only), `auth_set_password_hash` (current context user only), `app_active_user_ids` (background jobs). This supersedes the earlier note that `user` has no RLS.
- **Residual risk, accepted:** RLS identity is set by the application (`set_config('app.user_id', ...)`). Anyone holding the `ynr_app` credential can set any user id, then read/write that user's private rows, insert a session for them, change their password via `auth_set_password_hash`, and fetch a password hash per known email via `auth_lookup_user`. This is inherent to app-side RLS context while password verification (Argon2id) happens in the application and background jobs act per user without a session. What T-108 removes is the *bulk* path (dumping all emails/hashes, rewriting roles). Mitigations: the credential lives only in the API's environment (`.env`, never in git), the DB listens on 127.0.0.1, the runtime role cannot bypass RLS or own tables (checked on every connection, including transitive membership), and RLS still stops bugs in application queries. Before a remote multi-user deployment: secrets manager for the credential, network isolation of the DB, and consider DB-verified session context (e.g. `app_current_user_id()` derived from a session-token lookup in a SECURITY DEFINER function) for request paths.
- **Runtime role check:** also rejects (transitive) membership in a superuser/`BYPASSRLS` role or in the owner of any relation in `public` (`pg_has_role(..., 'MEMBER')`).
- **Runtime role password:** provisioned as a client-side SCRAM-SHA-256 verifier (stdlib, `app/core/security/scram.py`); plaintext never appears in SQL. Printable-ASCII passwords only.
- **Password change:** `POST /api/v1/auth/password` (`current_password`, `new_password`) → 204; revokes all sessions of the user and issues a fresh cookie to the caller; 400 on a wrong current password; rate-limited per user.
- **Rate limits:** atomic reservation before Argon2 (concurrent bursts cannot exceed the limit), LRU-bounded memory with periodic purge of expired entries. Login: 5 failures per email+IP, 20 per email and 20 per IP; registration: 10 attempts per IP. Still per process.
- **Registration enumeration:** not redesigned; `REGISTRATION_MODE=open` is refused unless `APP_ENV` is development/test. Invitations or email verification are needed before a remote beta.
- **Config guards:** `SESSION_COOKIE_SECURE=false` refused outside development/test. `ALLOWED_HOSTS` limits which Host counts as the API's own origin for CSRF (DNS rebinding).
- **CSRF:** a cookie-authenticated mutation needs a trusted/own `Origin` or, without `Origin`, `Sec-Fetch-Site: same-origin`; with neither it is rejected. Requests without a session cookie keep the old behaviour.
- **Logs:** `hide_parameters=True` on engines; database errors are returned as a generic 500 and logged as class, SQLSTATE and table/constraint names, without driver messages (also for `log.exception` in background jobs). Dummy Argon2 hash precomputed at startup.
- **Tests:** test DB name is unique per run and dropped afterwards (or pinned with a validated, quoted `TEST_DATABASE_NAME`).

### Applications backend (T-111)

- **Layout:** `modules/applications/` (`models.py`, `projection.py` pure status rules, `repo.py`, `service.py`, `export.py`, `router.py`) and `modules/overview/`. Migration `0008` is additive (four new private tables with standard owner RLS and composite same-user FKs).
- **Endpoints (`/api/v1`):** `GET /applications` (filters `status` (repeatable), `kind`, `company_id`, `channel`, `has_open_follow_up`, `q`; `sort`; cursor), `GET /applications/board`, `GET /applications/export.csv`, `POST /applications`, `POST /applications/log-sent`, `GET|PATCH /applications/{id}`, `POST /applications/{id}/status`, `POST /applications/{id}/events`, `POST /applications/{id}/events/{event_id}/undo`, `POST /applications/{id}/contacts`, `DELETE /applications/{id}/contacts/{contact_id}`, `GET /follow-ups` (`status`, `due=overdue|due|upcoming|all`), `POST /follow-ups/{id}/complete|snooze|cancel`, `GET /overview?period=7d|30d|90d|all`. Status changes use `POST .../status`, not `PATCH` (UX §3.4 suggested `PATCH {status}`); undo is nested under the application.
- **Events are fully immutable:** no `reverted_at` / `reverted_by_event_id` stamp on the target (§4.2). An event is reverted iff a `reverted` event points at it (`reverts_event_id`, partial unique so at most once); the API derives `reverted_by_event_id`. A `reverted` event and `created` cannot be undone (no redo); contact attach/detach is not undoable (detach instead). `ynr_app` has SELECT/INSERT only on `application_event`, plus the `reject_row_update()` trigger.
- **Event types** differ from §4.4: `created`, `status_changed`, `sent`, `reply_human`, `reply_auto`, `bounce`, `interview_scheduled`, `note`, `follow_up_due`, `contact_added`, `contact_removed`, `reverted`. Offer, rejection, withdrawal and closing are `status_changed` events. Follow-up lifecycle is not mirrored as events (the task row keeps status, reason and the cancelling event id).
- **Projection:** rebuilt from non-reverted events ordered by `(occurred_at, created first, recorded_at, id)`. `sent` / `reply_human` / `interview_scheduled` imply a forward move (to sent / replied / interview) only from a lower, non-terminal status; automatic origins must also satisfy the §4.4 table. The table is re-checked during every rebuild, so an automatic event invalidated by an undo is ignored instead of moving backwards. `status_origin` (origin of the event that set the status) is stored for the "Origin" column. Nothing is time-based: silence never changes the status.
- **Application columns:** `title` (job title snapshot or spontaneous target role), `channels varchar[]` (user-editable; log-sent adds its channel), `cv_label` (free-text placeholder until résumé versions exist), `applied_at` (first sent), `last_human_reply_at`, `last_activity_at`, `status_origin`. No `archived_at`, `primary_channel`, `first_sent_at` (= `applied_at`). `application_contact` has `role` (role in the process) and no `channel`; unique per (user, application, contact). Company and job FKs are `NO ACTION` (catalog rows cannot be deleted by `ynr_app`).
- **Idempotency:** client keys are stored as `client:<key>`, server-generated as `server:<uuid>`, undo as `undo:<event id>`. A repeated key returns the original result (`replayed: true`, HTTP 200); a key reused for another action is 409. Races are caught on the unique index and answered with the winner's result.
- **Log sent** resolves `application_id`, else the active application for `job_id`, else the latest unsent (saved/preparing) spontaneous application at `company_id`, else creates one; then appends `sent` (payload: contact ids, CV label, optional message text), links contacts, adds the channel and schedules the follow-up, in one savepoint.
- **Follow-ups:** statuses `open` / `done` / `cancelled` (no `snoozed`; snooze moves `due_at`, `original_due_at` is kept). One open task per application, for the latest non-reverted `sent` event, due at `occurred_at + user_settings.followup_days` (7 if no settings row). Open while status is `sent` (or `replied` with the reply before the latest message and nothing after). Otherwise cancelled with a reason (`reply_received`, `interview`, `offer`, `rejected`, `withdrawn`, `closed`, `sent_reverted`, `superseded`, `status_<x>`) and `cancelled_by_event_id`; restored when the cause is undone unless the user cancelled (`user`) or completed it.
- **Overview metrics** (event-derived, non-reverted events only, rolling window `[now − N days, now)` compared with the preceding window; `all` has no comparison): *new opportunities* = visible jobs with `first_seen_at` in the period, excluding dismissed and possible duplicates (no match threshold yet, unlike §4.4); *applications sent* = applications whose first sent signal (`sent` event or `status_changed` → `sent`) is in the period, once per application; *human replies* = applications whose first `reply_human` event or `status_changed` → `replied` is in the period (`reply_auto`/`bounce` never count); *interviews* = first `interview_scheduled` or `status_changed` → `interview`; *companies contacted* = distinct companies with any sent signal in the period. Pipeline is the current status snapshot; pending actions = open follow-ups overdue or due within 24 h plus `preparing` applications; sync = latest attempt/success over subscribed sources and those with health `failing`/`degraded`. Periods are rolling windows, so the user's timezone does not affect them yet.
- **CSV export:** cells starting with `=`, `+`, `-`, `@`, tab or CR are prefixed with `'`; at most 10 000 rows; same filters as the list.

### Applications hardening after review R-111 (T-113)

- **Idempotency reservation (migration 0009, `idempotency_request`, private + owner RLS):** a client key is reserved with `INSERT .. ON CONFLICT DO NOTHING` before any work, together with a SHA-256 fingerprint of the action scope (`create`, `log_sent`, `status:<application>`, `event:<application>`) and the canonical body. A concurrent request with the same key blocks on the unique index until the first commits, then replays its stored result (200, `replayed: true`); a reused key with a different body or action is **422**. The reservation shares the request's savepoint, so a failed request releases the key. Concurrent *unkeyed* log-sent calls for a new job also converge: the loser of the active-application index reloads and logs on the winner's application.
- **Projection:** the `created` event initialises the projection whatever its position, so a backdated event recorded later (created today, sent yesterday) applies on top of it. The projection now returns *signals* (event index + sent/reply/interview) for `sent`/`reply_human`/`interview_scheduled` events and **effective** transitions into Sent/Replied/Interview. `applied_at`, follow-ups and Overview all use them, so an effective manual move to Sent schedules the follow-up, and a status change the projection ignores (e.g. an automatic Replied invalidated by undoing Sent) never counts.
- **Overview** computes these signals in Python with the same projection over the user's events (one query) instead of SQL on raw event types; *companies contacted* uses the same sent signal. To be materialised if event volumes grow.
- **Locking:** application row first, then its follow-up rows, both `FOR UPDATE` with `populate_existing` (re-read after locking). Follow-up complete/snooze/cancel lock the application first too, so they serialise with replies. Reconciliation only cancels *open* tasks and only restores tasks it cancelled itself (reason in `AUTO_CANCEL`); done or user-cancelled tasks are never touched. Log-sent locks the candidate application and re-checks eligibility after the lock. A default `occurred_at`/`sent_at` (now) is taken under the lock, so concurrent changes are ordered as they are applied.
- **DB guards (0009, additive):** composite FKs `(user_id, application_id, reverts_event_id|source_event_id|cancelled_by_event_id) → application_event(user_id, application_id, id)` keep undo and follow-up references inside one application (the older same-user FKs stay). The `application_catalog_visibility` trigger (BEFORE INSERT/UPDATE OF company_id, job_id, user_id) rejects companies/jobs that are neither shared nor owned by the application's user. Job/company consistency (job.company_id = application.company_id) is enforced by the service only.
- **Input:** NUL characters are rejected (422) in application text fields; `occurred_at`, `sent_at`, `scheduled_at` and snooze `until` must carry a timezone (`AwareDatetime`). CSV export also escapes a leading LF and checks the prefix after NFKC normalisation and leading spaces, keeping the original text.
- **Undo scope of log-sent:** undoing the `sent` event reverts what derives from events (status, `applied_at`, follow-up). The channel, CV label and contact links it added stay; they are editable descriptive fields.
- **Cursors:** every sort ends with `id` as a tiebreak. Cursors are unsigned offsets; forging one only moves within the caller's own (RLS-scoped) rows, which is accepted.
