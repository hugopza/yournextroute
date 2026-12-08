# Tasks — backlog & agent log

Status: `todo` · `running` · `review` · `done` · `blocked`. Owner = agent + model. Files = exclusive write scope.

## Phase 0 — Bootstrap & research

| ID | Task | Owner (model) | Files (exclusive) | Depends | Status |
|---|---|---|---|---|---|
| T-000 | Repo bootstrap, agent docs, registers | Secretary (Opus 5.5) | root files, docs/{TASKS,DECISIONS,STATUS}.md | — | done |
| T-001 | Competitor + reusable OSS research | Claude subagent (Sonnet) | docs/research/COMPETITORS.md | — | running |
| T-002 | Job & company sources (Ireland), ATS APIs, legal limits | Claude subagent (Sonnet) | docs/research/SOURCES.md | — | running |
| T-003 | Architecture, multi-user data model, privacy, Gmail | Claude subagent (Fable) | docs/ARCHITECTURE.md, docs/adr/*, docs/research/GMAIL.md | — | running |
| T-004 | UX: minimalist screens + end-to-end application flow | Claude subagent (Sonnet) | docs/research/UX.md | — | running |
| T-005 | Matching engine, CV tailoring/PDF, AI providers & costs | Claude subagent (Sonnet) | docs/research/AI_MATCHING_CV.md | — | running |
| T-006 | Monorepo skeleton: FastAPI health + React/Vite/Tailwind shell, compose, scripts | Codex (gpt-6.2-sol, medium) | apps/**, compose.yaml, scripts/**, package.json, pyproject files | — | running |

Acceptance (research tasks): sources cited with access date, verified vs. marketing claims separated, concrete MVP recommendations, risks. No fabricated facts.
Acceptance (T-006): `uv run pytest` and `npm run build`/`npm test` pass in apps; `/api/health` returns 200; README commands documented; no secrets.

## Phase 1+ — to be refined after Phase 0 consolidation
- T-1xx Foundations: DB + migrations, auth (local single-user + multi-user ready), profile CRUD, nav shell, dual theme, fictional seed.
- T-2xx Jobs & companies: manual import, ≥2 legit connectors, dedup, sources screen, companies/contacts with evidence.
- T-3xx CRM: applications (posted + spontaneous), kanban/table, events, follow-ups, Overview metrics.
- T-4xx Matching & preparation. T-5xx Gmail read-only. T-6xx Validation.
