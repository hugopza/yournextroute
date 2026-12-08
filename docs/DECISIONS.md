# Decision log

Format: `D-NNN · date · decision · why · alternatives · status`. Long ADRs live in `docs/adr/`.

- **D-001 · 2026-12-08 · Local git repo on `main` in the existing folder.** Folder was empty, no parent repo. No remote: `gh` CLI is not installed — PO action needed to create a private GitHub repo. · accepted
- **D-002 · 2026-12-08 · Orchestration: Claude Code main session + background Claude subagents + Codex CLI (`codex exec`, logged in via ChatGPT, default model `gpt-6.2-sol`).** Models chosen per task: Fable for architecture/hard decisions, Sonnet for research/implementation, Haiku for trivial tasks; Codex for well-scoped implementation and independent review. · accepted
- **D-003 · 2026-12-08 · Baseline stack per spec §10 (React/TS/Tailwind/shadcn, FastAPI/SQLAlchemy/Alembic, PostgreSQL, Compose).** Used for the skeleton (T-006); T-003 may revise with justification. · provisional
- **D-004 · 2026-12-08 · Public GitHub repo `hugopza/yournextroute` (PO decision).** Personal data moved to gitignored `private/PERSONAL_CONTEXT.md`; local history rewritten before first push; commits use the GitHub noreply email. · accepted
- **D-005 · 2026-12-08 · No paid services for now (PO decision).** Matching starts rule-based; local LLM (Ollama) may be evaluated later; any paid API needs explicit approval. · accepted
- **D-006 · 2026-12-08 · "Startups in Ireland" section (PO request).** Startups are Companies with a startup flag, own nav entry/filtered view; contact persons stored only locally/in DB (not in the public repo), only published emails, never inferred. · accepted
