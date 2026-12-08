# Status

_Last update: 2026-12-08_

## Current phase: 0 done → starting Phase 1 (foundations)

### Works (verified)
- Public repo https://github.com/hugopza/yournextroute (no personal data in history).
- Skeleton: FastAPI `/api/health`, Alembic 0001 applied on Postgres 17 (Docker), React shell with 7 routes + light/dark theme. pytest, ruff, vitest, build pass locally.
- Research: COMPETITORS, SOURCES, UX, AI_MATCHING_CV, GMAIL; ARCHITECTURE + ADR 0001-0003.

### Blockers / needs PO
- Open architecture questions (docs/ARCHITECTURE.md): login session, contacts private per user, one active application per job, Gmail project — to be asked one at a time.
- PO CV (PDF/DOCX) to seed the real profile locally (never committed).

### Tests
- Local: api 1 passed; web 1 passed; build ok. CI: first run on GitHub pending.
