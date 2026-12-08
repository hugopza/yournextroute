# yourNextRoute

**Find your next opportunity.** — a personal operations hub for job searching:
job aggregator, company discovery, application CRM and AI assistant for tailored CVs and messages.

> Status: **Phase 0 — bootstrap & research.** Nothing runnable yet. See `docs/STATUS.md`.

## Principles
- Semi-automatic: the system prepares and suggests; the user decides and sends. No mass applying, no spam.
- Never invent CV facts, contacts or emails. Inferred data is labelled.
- Local-first, multi-user ready (per-user data isolation from day one).

## Planned stack (revisable — see `docs/DECISIONS.md`)
React + TypeScript + Tailwind + shadcn/ui · FastAPI + SQLAlchemy + Alembic · PostgreSQL · Docker Compose · Pytest / Vitest / Playwright.

## Requirements (dev machine)
Git, Node 24+, Python 3.12+, `uv`, Docker Desktop.

## Setup
Coming in Phase 1. Copy `.env.example` to `.env` (never commit `.env`).

## Docs
- `docs/PRODUCT_SPEC.md` — product requirements
- `docs/ARCHITECTURE.md` — architecture & data model
- `docs/DECISIONS.md` — decision log
- `docs/TASKS.md` — backlog & agent assignments
- `docs/STATUS.md` — real progress
- `docs/research/` — competitors, sources, AI, UX

## Limitations
Local app: scheduled syncs only run while it is running. No data is published anywhere.
