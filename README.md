# GRIDEYE

AI-native market and organizational intelligence for a transmission system operator. Built for the Elia Group *Market Intelligence* challenge at the UltraHack Grid Infrastructure AI Hackathon.

GRIDEYE turns external signals (news, company announcements, regulatory publications) into deduplicated, evidence-scored **events**, links them to the companies, projects and assets the organization depends on, and combines them with **internal knowledge** (meeting notes, colleague expertise, project records) so every employee gets intelligence that is relevant to their role, traceable to its sources, and filtered by what they are allowed to see.

> **Demo tenant.** All employees, internal records, projects, the network model and most companies are **synthetic** and labelled as such in the UI. Public organizations (Elia, 50Hertz, TenneT, ENTSO-E, ACER, …) appear as reference context only. GRIDEYE is not a replacement for operational emergency or grid-control systems.

## What works today

| Area | Status |
|---|---|
| Sign-in, six role workspaces, server-side RBAC, record-level access (clearance + department + participant) | ✅ |
| Ingestion: RSS adapter + controlled replay, canonical URLs, content hashes, MinHash syndication detection, event clustering, claims with polarity, legal stages, quantities | ✅ |
| Evidence statuses (confirmed / corroborated / unverified / disputed / superseded) and documented severity, confidence, relevance, urgency, priority (`scoring-v1`) | ✅ |
| Role dashboards with KPIs computed from stored data (every KPI has a unit and definition) | ✅ |
| Event viewer: sources, syndicated copies, claims, score breakdown, exposure, internal context, role implications, knowledge gaps | ✅ |
| Global map (MapLibre, bundled Natural Earth basemap) with honest geo-precision, companies, relationships, projects, synthetic grid | ✅ |
| Company profiles: relationship graph, timeline, projects, internal knowledge (access-controlled), gaps, brief generation | ✅ |
| AI research assistant: 17 permission-gated tools, citations on every fact, streaming, persistent history, draft knowledge requests | ✅ (offline extractive provider; Anthropic provider activates with `ANTHROPIC_API_KEY`) |
| Organizational memory: meeting note → extraction → employee review/edit → confirm → knowledge + follow-ups | ✅ |
| Knowledge requests: AI-proposed or manual → answer → answerer confirms → profile updated → requester and cleared followers notified | ✅ |
| Personalized daily brief per role | ✅ |
| P0–P3 alerts: routing with reasons, acknowledgment, escalation, delivery status, sandbox email/SMS/push | ✅ |
| Strategic scenarios with deterministic finance (`finance-v1`: NPV, IRR, payback, sensitivity) | ✅ |
| Preliminary network scenario on a synthetic 10-bus DC power-flow model (`dcpf-synthetic-v1`, 15-min) | ✅ |
| Reports (event reports, company briefs) with citations and sharing; audit log | ✅ |

See [docs/PROGRESS.md](docs/PROGRESS.md) for the detailed log, open items and blockers.

## Repository layout

**Backend map for reviewers:** [`apps/api/README.md`](apps/api/README.md) groups the backend into sections (finance & economics, data sources, intelligence & AI, grid & scenario modelling, signals & alerts, platform core); every backend folder has its own README.

```
apps/
  api/            FastAPI + SQLAlchemy + Alembic (Python 3.12+)
    app/
      core/       settings, db, models (~36 tables)
      auth/       sessions, Principal, permissions, record filters
      intel/      text analytics, geo gazetteer, classification, entity linking, scoring, implications
      ingestion/  adapters (RSS, replay), pipeline, replay fixture
      alerts/     routing, delivery adapters (sandbox), notifications
      ai/         citation registry, tools, gap detection, providers (extractive / Anthropic)
      finance/    deterministic finance engine
      engineering/ synthetic DC power flow
      briefings/, dashboards/, knowledge/, demo/, seed/
      routers/    HTTP API under /v1
    migrations/   Alembic
    tests/        pytest (unit + end-to-end demo flow against Postgres)
  web/            Next.js App Router, TypeScript, Tailwind v4, TanStack Query, Recharts, MapLibre
    src/app/api/gx/[...path]/route.ts   backend-for-frontend proxy (HttpOnly session cookie, SSE pass-through)
docs/             product spec, architecture, data model, plan, demo script, progress
```

## Live demo

https://grideye-web.vercel.app (synthetic tenant; demo accounts below).

## Run locally

Requirements: Python 3.12+, Node 20+, PostgreSQL 15+ with the `pgvector` extension.

```bash
# 1. Database
createuser -s grideye && createdb -O grideye grideye   # password: grideye (or set DATABASE_URL)

# 2. API
cd apps/api
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
cp ../../.env.example ../../.env            # edit as needed
alembic upgrade head
python -m app.seed.seed --reset            # synthetic tenant + replay stage 1
uvicorn app.main:app --reload --port 8000

# 3. Web
cd ../web
npm install
GRIDEYE_API_URL=http://127.0.0.1:8000 npm run dev
```

Open http://localhost:3000 and pick a demo account. All demo accounts use the password in `GRIDEYE_DEMO_PASSWORD` (default `grideye-demo`).

| Account | Role workspace | Clearance |
|---|---|---|
| sophie.laurent@grideye.demo | Market Intelligence & Partnerships | confidential |
| pieter.claes@grideye.demo | Strategy, M&A & Finance | confidential |
| lukas.weber@grideye.demo | Grid Engineering, Procurement & Operations | confidential |
| amelie.dubois@grideye.demo | Regulatory & Policy | internal |
| marc.vermeulen@grideye.demo | Executive & Project Management | restricted |
| nora.hendriks@grideye.demo | Innovation & Technology | internal |
| demo.presenter@grideye.demo | All six workspaces + admin (replay, sources, audit) | restricted |

The demo is driven from **Settings → Demo replay** (stages 1–3). Follow [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md).

## Checks

```bash
cd apps/api && .venv/bin/ruff check app tests && .venv/bin/pytest -q && .venv/bin/alembic check
cd apps/web && npm run lint && npm run typecheck && npm run build
```

`pytest` rebuilds a `grideye_test` database (override with `TEST_DATABASE_URL`).

## Deployment

GRIDEYE is independent of the `energy-investment-platform` repository and its Vercel projects; nothing here touches them.

* **Database:** any managed Postgres with `pgvector` (Neon recommended). Either run `alembic upgrade head` and `python -m app.seed.seed --reset` against it, or, after deploying the API, open `GET /v1/internal/bootstrap` once: it applies migrations and seeds the demo tenant only when the database is empty (a no-op otherwise).
* **API:** a separate Vercel project with root directory `apps/api` (`api/index.py` entrypoint, `vercel.json` adds a daily cron for live RSS ingestion), or any container host using `apps/api/Dockerfile`. Set `DATABASE_URL`, `GRIDEYE_DEMO_PASSWORD`, `CRON_SECRET`, `API_CORS_ORIGINS`, optionally `ANTHROPIC_API_KEY`.
* **Web:** a Vercel project with root directory `apps/web`. Set `GRIDEYE_API_URL` to the API's URL.

## Integrations that need credentials

| Integration | Variable | Without it |
|---|---|---|
| LLM (Anthropic Claude) | `ANTHROPIC_API_KEY` | Deterministic extractive answers, still cited and permission-filtered |
| Managed Postgres | `DATABASE_URL` | Local Postgres |
| Email / SMS / Web Push | `SMTP_URL`, `SMS_PROVIDER_URL`, `VAPID_*` + `NOTIFICATION_MODE=live` | Sandbox: deliveries are recorded as *simulated* |
| Live news feeds | network egress from the API host; per-feed terms review | Replay fixture (labelled synthetic) |

## Safety and data handling

* Server-side authorization on every endpoint; the browser never sees the session token.
* External text is treated as untrusted data: it is wrapped as `<untrusted_data>` for the LLM and never executed as instructions; citations are validated against the records actually retrieved.
* Restricted records are filtered in SQL before they reach the AI layer.
* No external notification is sent unless `NOTIFICATION_MODE=live` and a provider is configured.
* Secrets come from environment variables only.
