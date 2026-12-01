# Progress

_Last updated: 2026-12-01_

## Implemented and verified

- **API** (FastAPI, Postgres + pgvector): ~36-table schema with one Alembic migration; Argon2id login, opaque DB sessions, six roles, permissions, record-level access (clearance + department + participant), audit log.
- **Ingestion**: RSS + replay adapters, canonical URLs, content hashes, MinHash syndication, rule-based classification (12 types, legal stages, deadlines, amounts, capacities), entity linking with acquirer/target roles, geo with precision, clustering, claims with polarity, `scoring-v1`.
- **Alerts**: P0–P3 with routing reasons, idempotent updates when evidence changes, acknowledgment, escalation, per-channel deliveries (in-app delivered; email/SMS/push simulated in sandbox).
- **AI**: 17 permission-gated tools, citation registry (unknown citations stripped), knowledge-gap detection with expert proposal, SSE streaming, persisted history and suggestions. Offline extractive provider by default; Anthropic provider when a key is set.
- **Organizational memory**: meeting notes → extraction → review/edit → confirm; knowledge requests → answer → answerer confirms → profile updated → requester and cleared followers notified.
- **Engines**: `finance-v1` (NPV, IRR, payback, sensitivity, inputs hash), `dcpf-synthetic-v1` (10-bus DC power flow, 96 × 15 min).
- **Web**: Next.js 16 BFF proxy (HttpOnly cookie, SSE pass-through), shell with search, filters, notifications, role selector and assistant drawer; six role dashboards (every KPI has unit + definition); event viewer; map; company profiles; research; knowledge; meetings; alerts; scenarios; infrastructure; regulatory; projects; innovation; team; reports; settings with demo replay.
- **Deployment files**: `apps/api/api/index.py` + `vercel.json` (daily cron to `/v1/internal/ingest`, secret-protected), `apps/api/Dockerfile`, `.env.example`.

## Tests

| Check | Result |
|---|---|
| `pytest -q` (unit + ordered end-to-end demo flow against Postgres) | 19 passed |
| `ruff check app tests` | clean |
| `alembic check` | no drift |
| `npm run lint` / `typecheck` / `build` | clean / clean / passes |
| `node e2e/demo-flow.mjs` (Playwright, steps 1–14 + secondary roles) | passes, no page errors, no console warnings on Home |

## Incomplete / known limitations

- Live RSS feeds are configured but unverified: per-feed terms need review and the API host needs egress.
- Semantic retrieval: `vector(1024)` columns exist, search uses Postgres full text.
- Knowledge-request answers and note extraction are rule-based (`rules-v1`); LLM extraction would be an enhancer only.
- Engineering model is synthetic and coarse; not Elia network data.
- No SSO; demo accounts with a shared password.
- The spec's PDF and UI mockups were never received; the UI follows the written spec.

## Deployment

| Part | Where |
|---|---|
| Web | https://grideye-web.vercel.app (Vercel project `grideye-web`, root `apps/web`) |
| API | https://grideye-api.vercel.app (Vercel project `grideye-api`, root `apps/api`, region fra1, daily cron 06:00 UTC) |
| Database | Neon project `grideye` (Frankfurt, free plan), migrated and seeded via `GET /v1/internal/bootstrap` |
| Code | github.com/AntoniosTroullos/Grideye, pushes to `main` deploy both projects |

Verified on the live stack: health through the web proxy, login page, 401 for unauthenticated API calls, database seeded (7 employees, 20 companies, 8 events). The Playwright demo flow has not yet been run against the live URLs (this build environment cannot reach `*.vercel.app`).

Existing projects `energy-investment-web` / `energy-investment-api` are untouched.

## Credentials needed

| For | Variable |
|---|---|
| LLM answers | `ANTHROPIC_API_KEY` |
| Hosted database | `DATABASE_URL` (Neon) |
| Cron | `CRON_SECRET` |
| Real notifications (only with authorization) | `SMTP_URL`, `SMS_PROVIDER_URL`, `VAPID_*`, `NOTIFICATION_MODE=live` |

## Decisions log

- Independent repository; production Vercel projects untouched.
- Rules-first extraction and scoring; LLM optional and never the authority for facts, scores or arithmetic.
- In-process ingestion, no queue.
- Bundled basemap so the map works offline.
- Synthetic DC power flow instead of PyPSA in the MVP.
