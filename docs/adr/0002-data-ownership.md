# ADR 0002 — Data ownership and tenant isolation

Date: 2026-12-08 · Status: proposed

## Context

One user today, 5–10 beta users later. Private data includes CVs, application history, third-party contact details, email metadata and OAuth tokens. The spec requires ownership checks on the server for every query and mutation, verified by tests with two users. Code is written by several agents, so "remember to filter by user" is not a reliable control.

## Decision

**Shared catalog vs private**

- Shared catalog: `source`, `job`, `job_source`, `company` — public posting data fetched by connectors.
- `job` and `company` have a nullable `owner_user_id`: `NULL` = shared; set = created/imported by one user and visible only to that user.
- Everything else is private and carries `user_id not null`: profile, résumés, files, subscriptions, per-user job/company state, matches, contacts, applications and events, follow-ups, drafts, email connection and messages, AI usage, audit.
- `contact` (third-party personal data) is private per user in the MVP, with provenance.

**Three layers of enforcement**

1. **Schema:** `user_id` on every private table; private-to-private references use composite foreign keys `(user_id, x_id)` so cross-user links are impossible.
2. **Application:** request handlers can only obtain a DB session bound to the authenticated user; repositories always scope by it; another user's resource yields 404.
3. **Database:** PostgreSQL Row-Level Security on every private table, policy `user_id = current_setting('app.user_id')` (fail-closed when unset). The API uses a non-owner DB role; the context is set per transaction with `set_config(..., is_local => true)`. Background jobs iterate users and open one scoped transaction each; no runtime role bypasses RLS.

**Verification:** a two-user isolation suite covering every private resource (read, list, update, delete, file download, export), plus a schema test that fails if a table with `user_id` lacks RLS and a policy.

## Alternatives considered

- **Application-level scoping only:** least machinery, but a single forgotten filter leaks data silently. Rejected as the sole control given the data involved and multi-agent development.
- **RLS only:** strong, but errors surface as empty results rather than clear 404s, and logic would hide in the database. Kept as the second layer, not the first.
- **Schema or database per user:** strongest separation; heavy migrations and operations, pointless at this scale.
- **Fully private catalog (each user has their own jobs/companies):** simplest ownership story, but every user re-syncs the same boards and dedup is per user. Rejected; `owner_user_id` gives per-row privacy where needed.
- **Shared contact directory:** saves research effort across users but pools third-party personal data. Deferred until there is a legal basis and a real need.

## Consequences

- Two DB roles (migrator/owner and app) and a small helper in migrations to apply the standard policy; every new private table must use it (enforced by the schema test).
- Any code path that forgets to set the user context sees no rows — safe failure, occasionally confusing; the session factory makes the context mandatory to limit this.
- Cross-user analytics would need an explicit, audited path later (none exists now, by design).
- Catalog tables are protected by repository scoping only; acceptable because they hold public data, but privately imported jobs/companies must be covered by the isolation suite too.
- Export and account deletion become generic walks over the private-table registry.
