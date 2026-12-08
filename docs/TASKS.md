# Tasks — backlog & agent log

Status: `todo` · `running` · `review` · `done` · `blocked`. Owner = agent + model. Files = exclusive write scope.

## Phase 0 — Bootstrap & research

| ID | Task | Owner (model) | Files (exclusive) | Depends | Status |
|---|---|---|---|---|---|
| T-000 | Repo bootstrap, agent docs, registers | Secretary (Opus 5.5) | root files, docs/{TASKS,DECISIONS,STATUS}.md | — | done |
| T-001 | Competitor + reusable OSS research | Claude subagent (Sonnet) | docs/research/COMPETITORS.md | — | done |
| T-002 | Job & company sources (Ireland), ATS APIs, legal limits | Claude subagent (Sonnet) | docs/research/SOURCES.md | — | done |
| T-003 | Architecture, multi-user data model, privacy, Gmail | Claude subagent (Fable) | docs/ARCHITECTURE.md, docs/adr/*, docs/research/GMAIL.md | — | done |
| T-004 | UX: minimalist screens + end-to-end application flow | Claude subagent (Sonnet) | docs/research/UX.md | — | done |
| T-005 | Matching engine, CV tailoring/PDF, AI providers & costs | Claude subagent (Sonnet) | docs/research/AI_MATCHING_CV.md | — | done |
| T-006 | Monorepo skeleton: FastAPI health + React/Vite/Tailwind shell, compose, scripts | Codex (gpt-6.2-sol, medium) | apps/**, compose.yaml, scripts/**, package.json, pyproject files | — | done |

Acceptance (research tasks): sources cited with access date, verified vs. marketing claims separated, concrete MVP recommendations, risks. No fabricated facts.
Acceptance (T-006): `uv run pytest` and `npm run build`/`npm test` pass in apps; `/api/health` returns 200; README commands documented; no secrets.

## Phase 1 — Foundations (round 1, parallel, separate worktrees/branches)

| ID | Task | Owner (model) | Files (exclusive) | Branch | Status |
|---|---|---|---|---|---|
| T-101 | Backend foundations: identity (user, session, Argon2id, cookie auth, first-run owner), user_settings, profile + profile_version CRUD, RLS + two-user isolation tests, openapi.json | Claude subagent (Opus) | apps/api/** except app/modules/connectors/** and tests/connectors/** | feat/foundations | review |
| T-102 | ATS connectors: contract, Greenhouse + Ashby adapters, normalization, dedup keys, safe HTTP fetcher; pure module, no DB | Codex (gpt-6.2-sol, medium) | apps/api/app/modules/connectors/**, apps/api/tests/connectors/** | feat/connectors | done |
| T-103 | Web design system + shell per UX.md: tokens, sidebar, cmd palette, toasts, local-mode indicator, shared table/pill/badge/empty-state components | Claude subagent (Sonnet) | apps/web/** | feat/web-shell | done |
| T-104 | Irish startups dataset (verified info, ATS, published contacts) for a "Startups" section | Claude subagent (Sonnet) | private/startups_ie.json (local only), docs/research/STARTUPS_IE.md | main | done |
| T-105 | Fix connectors review findings (dedup false merges, Ashby plain text, hidden-tag recovery, raw HTML, URL canonicalization, transport reuse, graduate hint, real TLS test) | Codex (gpt-6.2-sol, medium); reviewed by Claude Opus | apps/api/app/modules/connectors/**, tests/connectors/** | fix/connectors-review | done |
| T-106 | Web: typed API client, setup/login, My Profile + Settings | Claude subagent (Sonnet) | apps/web/** | feat/web-auth-profile | done |
| T-107 | Backend: companies/jobs/sources/contacts schema + RLS, sync service, scheduler, API, startups import | Claude subagent (Opus) | apps/api/** except connectors | feat/jobs-backend | done |
| T-108 | Fix R-101 security review (setup token, app-role privileges on user table, hide SQL params, Secure cookie enforcement, atomic rate limit, unique test DB name) | Claude subagent (Opus) | apps/api identity/core/db | — | done |
| T-109 | Web: Jobs, Companies, Startups, Sources pages | Claude subagent (Sonnet) | apps/web/** | feat/web-jobs-companies | done |
| T-111 | Backend: applications, events (append-only, undo), follow-ups, overview metrics, CSV export | Claude subagent (Opus); review R-111 by Codex | apps/api/** | feat/applications-backend | done |
| T-112 | Web: Applications kanban/table/drawer, Log sent dialog, Overview | Claude subagent (Sonnet) | apps/web/** | feat/web-applications | done |
| T-113 | Fix R-111 findings (idempotency, backdated sent, follow-up races, DB guards, CSV) | Claude subagent (Opus) | apps/api/** | fix/applications-review | done |
| T-114 | Backend: CV import + review, resume versions (immutable, locked when sent), deterministic tailoring patches + validator, Typst PDF, message templates; AI provider `none` | Claude subagent (Opus) | apps/api/** | feat/cv-messages-backend | done |
| T-115 | Rule-based job matching (score, reasons, Recommended/Low) backend + web | Claude subagent (Sonnet) | apps/api matching + jobs, apps/web | feat/job-matching | done |
| T-116 | Web: CV import/review, versions, tailoring diff, PDF, message drafts | Claude subagent (Sonnet) | apps/web | feat/web-cv-messages | done |

Integration (secretary): merge branches, resolve pyproject/lock conflicts, generate TS client from openapi.json, independent review of T-101 (security) by a different agent.

## Phase 1+ — next rounds
- T-1xx Foundations: DB + migrations, auth (local single-user + multi-user ready), profile CRUD, nav shell, dual theme, fictional seed.
- T-2xx Jobs & companies: manual import, ≥2 legit connectors, dedup, sources screen, companies/contacts with evidence.
- T-3xx CRM: applications (posted + spontaneous), kanban/table, events, follow-ups, Overview metrics.
- T-4xx Matching & preparation. T-5xx Gmail read-only. T-6xx Validation.
