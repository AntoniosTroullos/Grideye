# GRIDEYE

AI-native **security risk, market, and organizational intelligence** for a transmission system operator. Built for the **Elia Group** challenge at the UltraHack Grid Infrastructure AI Hackathon (Brussels, December 2026).

GRIDEYE turns external signals (multilingual news, official regulatory & TSO publications, EU tenders, community social listening, and live European grid/market feeds) into deduplicated, evidence-scored **events**, links them to Elia Group's grid assets, build projects, suppliers, and partners, quantifies physical and financial risk deterministically, and combines them with human-confirmed **internal knowledge** (meeting notes, colleague expertise, project records) under server-side RBAC.

> **Demo tenant & provenance.** Every record carries an explicit `data_origin` (`live`, `public_reference`, `model`, `user`, `synthetic`). Employees, internal records, demo projects, and replayed news are **synthetic** and labelled so in the UI. Live grid telemetry, official EU/regulator feeds, power plants, transmission topology, and OpenStreetMap data centres appear with their source and licence. GRIDEYE is a decision-support and screening tool, not a replacement for operational SCADA or grid-control systems.

## The web app

| Page | What it shows |
|---|---|
| **Live Grid Map** (`/monitoring/live-grid-map`) | Events with their location precision, current outages, extreme-weather forecast, grid layers, and the result of a calculated scenario with playback |
| **Signals** (`/monitoring/signals`) | Every fetched item, with its source, tier, and the filter rule that kept or hid it |
| **Events** (`/monitoring/events`) | Deduplicated events with evidence status, confidence, action level, sources and linked scenarios |
| **Scenarios** (`/operations/scenarios`) | Scenario Builder: a request in plain language, drafted by rules, calculated by the engine, with follow-ups, saved chats and a PDF report |
| **Settings**, **Logs** (`/administration/...`) | Notification channels (sandboxed), and the log of notifications |

## What works in the platform

The table below describes the API and its models. Page paths in it (`/risk`, `/live-grid`, `/simulation`, ...) belong to the earlier web app: those pages are no longer in `apps/web`, their endpoints are unchanged, and their code is in the git history.

| Area | Status |
|---|---|
| **Project Risk Radar (`/risk`)**: multilingual EN/NL/FR/DE 8-category risk taxonomy + permit ladder (`risk-taxonomy-v1`), per-project 0–100 risk index (`risk-radar-v1`), threats near substations/projects, corridor siting screen (`siting-v1`) | ✅ |
| **Delay & CAPEX Budget Impact (`/risk` → Delay & budget, `/scenarios`)**: signal-to-delay screening (`delay-v1`), deterministic Baseline vs. Unmitigated Risk vs. Mitigated CAPEX/NPV/IRR/BCR (`delay-cost-v1`, `finance-v2`), explicit user-weight expected exposure (never LLM probabilities), and multi-scenario comparison (`POST /v1/scenarios/compare`) | ✅ |
| **Scenario Lab (`/risk` → Scenario lab)**: event proximity exposure, plain-language scenario builder (`scenario-builder-v1`), instant (~0.3 s) 220–380 kV baseline vs. risk DC load flow (`dcflow-gridkit-v1`) with impact map, 3,000 MW inverter-trip check, Belgian VoLL (€16,033/MWh, EU 2022/639), and queued PyPSA zonal confirmation (`zonal-map-v1`, `sim_requests`) | ✅ |
| **Social Media & Community Pulse (`/risk` → Social pulse)**: unverified community/institutional chatter velocity (`social-pulse-v1`: Reddit `r/<community>`, institutional X, Meta gated), strict non-corroboration wall (`scoring-v2`), zero usernames, optional what-if delay prompt | ✅ |
| **Live Grid & Infrastructure Maps (`/live-grid`, `/infrastructure`, `/map`)**: live BE/NL/DE/FR/GB generation, prices, cross-border flows, Elia Open Data, `grid-carbon-v1`, `validation-v1` cross-checks, ENTSO-E outages (`outages-v1`), Open-Meteo weather, JAO Core congestion, ENTSOG gas, Fluvius DER, real 220–380 kV GridKit topology (`ptdf-gridkit-v1`), 1,031 WRI plants, OpenStreetMap data centres (`osm-data-centres-v1`), and rich map hover cards with source badges | ✅ |
| **PyPSA Market Simulation (`/simulation`)**: daily calibrated CWE + GB zonal dispatch (`pypsa-zonal-v1`, `apps/sim` via GitHub Actions) + news-driven scenarios (`news-rules-v1`) | ✅ |
| **Ingestion & Noise Filtering**: RSS, GDELT (EN/NL/FR/DE), EU DG Energy, ACER, national regulators/TSOs, EU TED tenders, Reddit, and 3-stage demo replay; MinHash syndication detection, event clustering, `scoring-v2`, and per-org ML noise filter (`noise-v1`) with user feedback retraining | ✅ |
| **Role Workspaces, Daily Briefs & Strategy Profile**: sign-in, six department workspaces, server-side RBAC + record-level access, department AI briefings (`dept-insights-v1`), Strategy Profile (`/strategy`, `strategy-profile-v1`), and P0–P3 alerts with routing reasons and sandbox email/SMS/push | ✅ |
| **AI Research Assistant**: persistent bottom chat bar expanding to full workspace (`/research`) with **23 permission-gated tools**, strict citation validation, `<untrusted_data>` sandboxing, SSE streaming, memory panel, and knowledge-gap detection | ✅ (offline extractive provider; Anthropic activates with `ANTHROPIC_API_KEY`) |
| **Organizational Memory & Reporting**: meeting notes → extraction → human confirmation; colleague knowledge requests → answerer confirmation → profile update & follower alerts; cited reports (`/reports`) and full audit log | ✅ |
| **Research & Calibration Datasets (`data/`)**: reproducible downloaders for BE + neighbour grid/market/congestion/gas/weather/EU TED tenders, 7-yr ERA5 + 9 historical extreme-weather grid-impact events (`historical_weather_grid_events_summary.csv`), and 5-yr grid-impact commodities & EUR material index (`grid_commodities_summary.csv`) | ✅ |

See [docs/PROGRESS.md](docs/PROGRESS.md) for the full changelog and [docs/CONCEPT_AND_ALIGNMENT.md](docs/CONCEPT_AND_ALIGNMENT.md) for vision, scenario architecture, and team alignment.

## Hackathon Execution Plan (Brussels, Wed–Fri · 9–11 Dec 2026)

Team leads: **Antonis** (alignment, checkpoints, integration & freeze) · **Mohammed** (source map, live data ingestion/processing, security & risk modeling) · **Narmin** (product direction, relevance/filter rules, financial numbers, rehearsals & submission) · **Apostolos** (end-to-end workflows, UI/UX polish & demo video).

| # | Phase | Goal (done when...) | Lead | Everyone does |
|---|---|---|---|---|
| 0 | **Before we arrive** *(Wed <15:00)* | Team intro posted on Slack; everyone has read the Vision and Jury brief tabs | Antonis | Read the Jury brief tab before 15:00 |
| 1 | **Meet and align** | Everyone knows each other, their role and what the jury wants (Jury brief tab walked through) | Antonis | Strengths, ways of working, chat channel, roles agreed |
| 2 | **Checkpoint 1 + mentors** | Problem statement shown; mentor questions (Jury brief tab) answered | Antonis | Opening session; ask the 7 mentor questions |
| 3 | **Problems and what they mean for Elia** | One page: Elia's top problems, what each means for Elia, how we solve it better (4 use cases + grid impact edge) | Antonis | Each person adds 2 problems from their field; vote the top 4 |
| 4 | **Source map** | Sources tab complete: every data layer has a source, access, licence/terms check and owner | Mohammed | Each person fills the sources of their own field |
| — | **Dinner** | — | All | — |
| 5 | **Collect and process data** | Live data from every layer flowing into GridEye, labelled and de-duplicated | Mohammed | Data owners pull and clean their layers; LLM/algorithm owners run extraction, labels, merging |
| 5b | **Product direction and filters** | Relevance and filter rules written (what matters, what stays quiet), checked with mentors | Narmin | Market experience + mentor talks; write filter rules |
| 6 | **Checkpoint 2 + pitch workshop** | Checkpoint passed; pitch lessons noted | Antonis | Two people attend the pitch workshop; others keep building |
| 7 | **Build workflows and channels** | All 4 use cases work end to end once: daily brief, alert bot, cases, demonstration agenda | Apostolos | Each owner builds their use case; integration on the live site |
| — | **Lunch** | — | All | — |
| 8 | **Feature freeze (Checkpoint 3)** *(Thu 17:00)* | Nothing new after 17:00; only fixes | Antonis | Demo the full flow to the mentor |
| 9 | **UI and usefulness** | An analyst gets the situation at a glance and can drill down; inconsistencies flagged | Apostolos | Polish, test with a mentor, fix confusing screens |
| 10 | **Pitch script, deck and demo video** | Deck v1, 3-min script, ~90 s recorded demo | TBD | Narmin numbers, Apostolos video, Mohammed security slide |
| 11 | **Rehearse and buffer** | Two timed rehearsals under 3:00; Q&A bank with one answer per criterion | Narmin | Everyone rehearses their Q&A answers |
| 12 | **Final rehearsal and submit** *(Fri <09:00)* | Deck + video submitted before 09:00 | Narmin | Last run-through; submit |
| 13 | **Pitch and Q&A** *(Fri morning)* | Win | TBD | Presenter to be decided; everyone answers Q&A on their criterion |
| — | **Awards** *(Fri 13:00–14:30)* | 13:00 deliberation, 14:00 awards | All | — |

## Repository layout

**Backend map for reviewers:** [`apps/api/README.md`](apps/api/README.md) groups the backend into sections (finance & economics, data sources, intelligence & AI, grid & scenario modelling, signals & alerts, platform core); every backend folder has its own README.

```
apps/
  api/            FastAPI + SQLAlchemy 2 + Alembic (Python 3.12+)
    app/
      core/       settings, db, auto-migrate, models (~36+ tables)
      auth/       Argon2id sessions, Principal, RBAC permissions, record filters
      risk/       taxonomy, Project Risk Radar, corridor siting, delay-v1, Scenario Lab (dcflow-gridkit-v1), zonal-map-v1, social-pulse-v1
      finance/    deterministic finance-v1 / finance-v2 / delay-cost-v1 engines
      infra/      real 220-380 kV GridKit network, PTDF/LODF screening (ptdf-gridkit-v1), grid AI tools
      engineering/ synthetic 10-bus 15-min DC power flow (dcpf-synthetic-v1)
      market/     Energy-Charts, Elia Open Data, Elexon, ENTSO-E outages, Open-Meteo, JAO, ENTSOG, Fluvius, validation-v1
      reference/  WRI power plants, tracked Elia Group projects, OSM data centres (osm-data-centres-v1)
      intel/      text analytics, geo gazetteer, classification, entity linking, scoring-v2, implications
      ingestion/  adapters (RSS, GDELT, press pages, TED, Reddit/X, replay), pipeline, replay fixture
      ml/         per-org news noise classifier (noise-v1)
      alerts/     P0-P3 routing, escalation, sandbox delivery adapters
      ai/         citation registry, 23 permission-gated tools, gap detection, providers (extractive / Anthropic)
      strategy/, briefings/, dashboards/, knowledge/, demo/, seed/
      routers/    HTTP API under /v1
      ui/         read models and Scenario Builder of the web app (`/v1/ui`)
    engine/       scenario engine: grid model, delay, finance, PDF report
    migrations/   Alembic (0001..0009)
    tests/        pytest (unit, risk, data centres, live parsers, end-to-end demo flow against Postgres)
  sim/            PyPSA 1.4 + HiGHS zonal market simulator (GitHub Actions + Docker worker.py)
  web/            Next.js 16 App Router, React 19, TypeScript, Tailwind v4, shadcn/ui, TanStack Query, MapLibre
    app/api/      route handlers: HttpOnly cookie -> Bearer, then `/v1/ui` through `lib/server/`
data/             reproducible public data downloaders + empirical weather & commodity summary CSVs (`data/raw/` gitignored)
docker/           Postgres init scripts for docker-compose.yml
docs/             concept & alignment, product spec, architecture, data model, plan, demo script, progress
```

## Live demo

https://grideye-web.vercel.app (API: https://grideye-api.vercel.app; synthetic demo tenant accounts below).

## Run with Docker

Requirements: Docker with Compose v2.24 or later. One command starts the whole stack:

```bash
docker compose up --build -d        # first build takes a few minutes (PyPSA is large)
```

Open http://localhost:3100 and pick a demo account (below). The API is on http://localhost:8100 and Postgres on `localhost:5433`.

| Container | Image | What it does |
|---|---|---|
| `db` | `pgvector/pgvector:pg17` | Postgres with pgvector. Data stays in the `pgdata` volume. Also holds `grideye_test` for pytest. |
| `api` | `apps/api/Dockerfile` | Runs `alembic upgrade head`, seeds the demo tenant into an empty database (`SEED_DEMO=true`), then serves FastAPI on port 8000. |
| `web` | `apps/web/Dockerfile` | Next.js standalone server on port 3000; its `/api/*` route handlers call `http://api:8000`. |
| `sim` | `apps/sim/Dockerfile` | `grideye_sim.worker`: does the jobs that GitHub Actions and Vercel Cron do for the hosted deployment. It confirms queued risk scenarios every 30 s, runs the PyPSA simulation daily at 05:30 UTC (and at start when there is no run from the last 24 h), and calls `/v1/internal/ingest` daily at 06:00 UTC. |

* Optional keys (`ANTHROPIC_API_KEY`, `ENTSOE_API_TOKEN`, …) come from the repository-root `.env`. The compose file sets the database and service addresses itself, so a `.env` written for local or Neon use still works.
* The Compose project is `grideye-old` and the default host ports are 3100 (web), 8100 (api) and 5433 (db), so this stack runs next to the new GRIDEYE stack (project `grideye`, ports 3000, 3001, 5432, 6379, 8000, 11435).
* Ports bind to `127.0.0.1` only. If a port is busy, change it: `WEB_PORT=3200 API_PORT=8200 DB_PORT=5434 docker compose up -d`.
* Logs: `docker compose logs -f api sim`. Stop: `docker compose down`. Delete all data too: `docker compose down -v`.
* Reset the demo tenant: `docker compose exec api python -m app.seed.seed --reset`.
* Tests: `docker compose exec api pytest -q -p no:cacheprovider` and `docker compose exec sim python -m pytest -q -p no:cacheprovider`.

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

Follow [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md) for the 14-step organizational intelligence demo, the Live Data Tour (L1–L6), and the Risk Radar / Delay & Budget / Social Pulse walkthrough (R1–R4).

## Checks

```bash
cd apps/api && .venv/bin/ruff check app tests && .venv/bin/pytest -q && .venv/bin/alembic check
cd apps/sim && pytest -q
cd apps/web && npm run lint && npm run typecheck && npm run build
```

`pytest` rebuilds a `grideye_test` database (override with `TEST_DATABASE_URL`).

## Deployment

GRIDEYE is independent of the `energy-investment-platform` repository and its Vercel projects; nothing here touches them.

* **Database:** any managed Postgres with `pgvector` (Neon recommended). Either run `alembic upgrade head` and `python -m app.seed.seed --reset` against it, or open `GET /v1/internal/bootstrap` once on an empty DB (a no-op otherwise). Auto-migrate upgrades schema revisions on first request (`AUTO_MIGRATE=false` to disable).
* **API:** Vercel Python project with root `apps/api` (`api/index.py`, daily cron in `vercel.json`), or any container host using `apps/api/Dockerfile` (migrates on start; set `SEED_DEMO=true` to seed an empty database). Set `DATABASE_URL`, `GRIDEYE_DEMO_PASSWORD`, `CRON_SECRET`, `API_CORS_ORIGINS`, optionally `ANTHROPIC_API_KEY`.
* **Web:** Vercel project with root `apps/web` (`GRIDEYE_API_URL` pointing to the API).
* **PyPSA Simulation:** GitHub Actions workflows (`.github/workflows/simulate.yml` daily, `.github/workflows/risk-requests.yml` on-demand/scheduled) using `GRIDEYE_DATABASE_URL`, or the `sim` container in `docker-compose.yml`.

## Integrations that need credentials

| Integration | Variable | Without it |
|---|---|---|
| LLM (Anthropic Claude) | `ANTHROPIC_API_KEY` | Deterministic extractive answers, still cited and permission-filtered |
| Managed Postgres | `DATABASE_URL` | Local Postgres |
| ENTSO-E Outages (free) | `ENTSOE_API_TOKEN` (or `ENTSOE_API_KEY`) | Outages panel reports *not connected*; nothing invented |
| Reddit Community Listening (free) | `REDDIT_CLIENT_ID`, `REDDIT_CLIENT_SECRET` | Social Pulse reports *not connected* honestly |
| PyPSA Instant Dispatch | `GITHUB_DISPATCH_TOKEN` | Requests queue for next scheduled workflow run |
| Email / SMS / Web Push | `SMTP_URL`, `SMS_PROVIDER_URL`, `VAPID_*` + `NOTIFICATION_MODE=live` | Sandbox: deliveries are recorded as *simulated* |

## Safety and data handling

* Server-side authorization on every endpoint; the browser never sees the session token.
* No LLM arithmetic or invented probabilities: all financial, delay-cost, and power-flow numbers come from deterministic versioned engines.
* Social posts (`category = "social"`) never corroborate events (`scoring-v2`) and never store personal usernames.
* External text is wrapped as `<untrusted_data>` for the LLM; citations are validated against retrieved records.
* Restricted records are filtered in SQL before they reach the AI layer.
* Human confirmation is required before meeting extractions or colleague answers become organizational knowledge.
* No external notification is sent unless `NOTIFICATION_MODE=live` and a provider is configured.
