# Status

_Last update: 2026-12-08_

## Current phase: 1 done (backend) → Phase 2 UI in progress

### Works (verified)
- Public repo, CI green (api with Postgres service + web).
- Auth (owner account created for the PO; password in gitignored private/CREDENTIALS.md), profile + versions, settings, RLS two-user isolation.
- Web: shell, theme toggle, cmd palette, setup/login, My Profile, Settings.
- Catalog: companies/jobs/sources/contacts with RLS; Greenhouse + Ashby connectors; scheduler (SCHEDULER_ENABLED=true, tick 60s, 6h interval).
- Startups import: 49 companies, 65 private contacts, 14 sources (11 syncable). First sync: 11/11 succeeded, 239 jobs, 80 in Ireland.

### In progress
- T-109 Jobs/Companies/Startups/Sources UI. T-108 auth hardening (setup token, role privileges, password change).

### Known gaps
- Lever connector missing (3 sources not syncable). Few junior-titled roles (2) — outreach matters.
- Local only: sync runs only while the API is running.

### Run locally
- `docker compose up -d db`; api: `cd apps/api && SCHEDULER_ENABLED=true uv run uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000 --env-file ../../.env`; web: `cd apps/web && npm run dev`.
