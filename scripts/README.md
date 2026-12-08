# Local development

Run the following command blocks in separate terminals from the repository root.
Use Python 3.12 with uv and Node.js 24 with npm.

## API

```sh
cd apps/api
uv sync --locked
uv run uvicorn app.main:create_app --factory --reload --host 127.0.0.1 --port 8000
```

Open <http://127.0.0.1:8000/api/health> to check that the API is running.
The endpoint works without PostgreSQL. The API reads settings from the root
`.env` file when present. Environment variables take precedence, and
`CORS_ORIGINS` accepts a comma-separated list.

## Web

```sh
cd apps/web
npm ci
npm run dev
```

Open <http://localhost:5173>. Vite forwards `/api` requests to
`http://127.0.0.1:8000`. The sidebar reports whether the API responded.

## PostgreSQL and migrations

Start Docker Desktop. Copy `.env.example` to `.env` at the repository root
if it does not exist. Use `Copy-Item .env.example .env` in PowerShell or
`cp .env.example .env` in Git Bash. Keep `DATABASE_URL` consistent with the
PostgreSQL values in `.env`. From the repository root, run:

```sh
docker compose up -d --wait db
cd apps/api
uv run alembic upgrade head
```

## Checks

From `apps/api`:

```sh
uv run ruff check .
uv run mypy
uv run pytest
```

From `apps/web`:

```sh
npm run lint
npm run typecheck
npm test -- --run
npm run build
```
