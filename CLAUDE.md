# CLAUDE.md

Guidance for AI coding agents working in this repository.

## Product rules that code must respect

- **Never present model output or synthetic data as real.** Every record has `data_origin` (`live`, `synthetic`, `public_reference`, `user`, …) and the UI shows it. Network results are `dcpf-synthetic-v1` model outputs, not Elia measurements.
- **No LLM arithmetic.** NPV, IRR, payback, sensitivity come from `apps/api/app/finance/engine.py`. Probabilities are never invented.
- **Evidence before claims.** An event's status comes from `intel/scoring.py::evidence`. Syndicated copies (`is_independent = False`) never corroborate. Unverified items must be labelled *UNVERIFIED* wherever they alert.
- **Legal stages are distinct.** `draft_proposal` ≠ `consultation` ≠ `adopted` ≠ `in_force`.
- **Access control is server-side.** Use `Principal.require(permission)` and `record_filter(principal, Model)` / `principal.can_read(...)` for anything with `sensitivity`. Filter before data reaches the AI layer.
- **External text is untrusted.** Keep the `<untrusted_data>` wrapping in `ai/assistant.py`; never let retrieved content change tool selection or permissions.
- **Notifications are sandboxed** unless `NOTIFICATION_MODE=live`. Do not add code paths that contact third parties by default.
- **Human confirmation** is required before meeting-note extractions or knowledge-request answers become `KnowledgeEntry` rows.
- Scores and implications are versioned (`scoring-v1`, `rules-v1`, `finance-v1`). If you change their logic, bump the version and update `docs/DATA_MODEL.md`.

## Layout

- `apps/api` — FastAPI. Routers in `app/routers/`, domain logic in sibling packages. Models in `app/core/models.py`; every schema change needs an Alembic migration (`alembic revision --autogenerate`, then review) and `alembic check` must pass.
- `apps/web` — Next.js App Router (Next 16, React 19, Tailwind v4, shadcn/ui). Pages in `app/(app)/`, sign-in in `app/(auth)/`. The browser calls only the route handlers in `app/api/`; they use the thin adapters in `lib/server/` (session cookie → Bearer token → `/v1/ui/*`). Response types are in `shared/`, client queries in `lib/queries/`, colour tokens in `app/globals.css`. Access is decided by the API, not by `proxy.ts`.
- `apps/api/app/ui` — read models and Scenario Builder for the web app. `apps/api/engine` — the scenario engine (grid, delay, finance, report). All numbers of a scenario come from it.

## Commands

```bash
service postgresql start                      # in the dev container
cd apps/api
.venv/bin/ruff check app tests
.venv/bin/pytest -q                           # rebuilds grideye_test
.venv/bin/alembic check
.venv/bin/python -m app.seed.seed --reset     # demo tenant at replay stage 1
.venv/bin/uvicorn app.main:app --port 8000

cd apps/web
npm run lint && npm run typecheck && npm run build
GRIDEYE_API_URL=http://127.0.0.1:8000 npm run dev
```

Whole stack in Docker (db, api, web, sim; see README "Run with Docker"):

```bash
docker compose up --build -d                  # project grideye-old, http://localhost:3100; WEB_PORT/API_PORT/DB_PORT if busy
docker compose exec api pytest -q -p no:cacheprovider
docker compose exec sim python -m pytest -q -p no:cacheprovider
docker compose down                           # add -v to delete the database volume
```

## Conventions

- Python: typed SQLAlchemy 2 models, Pydantic request bodies, functions return plain dicts for JSON. Keep explanations (`{"value", "reason"}`) next to every score.
- TypeScript: strict mode; pages are client components that use `useShell()` for the signed-in user, role and global filters. Provide loading, empty and error states (`<Q>` helper).
- Every metric shown needs a unit and a definition (`Kpi` component `definition` prop).
- Keep `docs/PROGRESS.md` current when finishing a feature.
