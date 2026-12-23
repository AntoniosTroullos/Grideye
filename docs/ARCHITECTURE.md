# Architecture

GRIDEYE is two deployable units and one database. No microservices, no queue: ingestion runs inside the API (triggered by an admin, the demo replay, or a cron call), which is enough for hackathon volumes and keeps the system easy to operate.

```
 Browser ──► Next.js (apps/web)                         FastAPI (apps/api)                    PostgreSQL + pgvector
            ├─ App Router pages (client components)     ├─ /v1 routers (auth, intel, risk,     ├─ ~36+ tables (see DATA_MODEL.md)
            └─ /api/gx/[...path]  BFF proxy ──Bearer──►  │   infra, market, knowledge, alerts, ├─ generated tsvector + GIN for search
               (HttpOnly cookie → Bearer, SSE passthru)  │   workspace, admin)                 ├─ sim_runs / sim_scenarios / sim_requests
                                                         ├─ ingestion ◄── RSS/GDELT/EU/TED/    └─ vector(1024) columns reserved for
                                                         │   Reddit/replay + noise-v1              semantic retrieval
                                                         ├─ intel & risk: scoring-v2, radar,
                                                         │   delay-v1, social-pulse-v1, siting
                                                         ├─ ai: 23 RBAC tools, citations ─────► Anthropic API (optional)
                                                         ├─ engines: finance-v1/v2, delay-cost-v1,
                                                         │   dcflow-gridkit-v1, ptdf-gridkit-v1,
                                                         │   dcpf-synthetic-v1
                                                         └─ apps/sim (PyPSA + HiGHS via GH Actions)
```

## Request path and security

1. The user signs in at `/login`. The proxy forwards to `POST /v1/auth/login`; the API verifies the Argon2id hash and returns an opaque token. The proxy stores it in an HttpOnly, SameSite=Lax cookie and strips it from the response body.
2. Every later call goes to `/api/gx/<path>`. The proxy validates path segments, blocks `internal/*`, and forwards with `Authorization: Bearer <token>`. SSE (`text/event-stream`) is streamed through unchanged.
3. `get_principal` resolves the token (stored only as a SHA-256 hash in `auth_sessions`) to a `Principal`: employee, org, department, clearance, active role and that role's permissions.
4. Routers call `principal.require("<permission>")` and filter sensitive tables with `record_filter(principal, Model)`. Rules: a record is readable if the principal authored it, participated (meetings), or the record's `sensitivity` ≤ the principal's clearance **and** (`allowed_departments` is empty or contains the principal's department). Every query is scoped by `org_id`.
5. Mutations write an `audit_logs` row.

Role switching (`POST /v1/auth/role`) is limited to the employee's `allowed_role_keys` and changes permissions, dashboards and implications; it never raises clearance.

## Ingestion pipeline (`app/ingestion/pipeline.py`)

For each source run an `IngestionRun` row records fetched/new/duplicate/syndicated counts, events created/updated, alerts and errors. Each item is processed in a savepoint so one bad item cannot fail the run.

1. **Fetch** — `RssAdapter` (feedparser, 3 attempts with back-off, no retry on 4xx, polite User-Agent), `GdeltAdapter` (GDELT DOC 2.0 article list; one publisher per outlet domain) or `ReplayAdapter` (fixture, stage-limited, timestamps relative to now).
2. **Normalize** — strip HTML, canonical URL (drops tracking parameters and fragments), SHA-256 content hash. Exact duplicates (same canonical URL or hash) are counted and skipped.
3. **Syndication** — 64-permutation MinHash over 4-word shingles; similarity ≥ 0.55 to an earlier document marks the newcomer as a non-independent copy of the origin. If the newcomer is a better source (lower trust tier, or earlier), the roles flip.
4. **Classify** — rule-based event type (12 types), technologies, legal stage, deadlines, amounts (EUR m), capacities (MW).
5. **Link entities** — gazetteer of company names and aliases (acronym-aware), with acquirer/target role detection including passive phrasing.
6. **Locate** — country/region/city gazetteer; `geo_precision` records how precise the location really is.
7. **Cluster** — match to an existing event within 10 days by shared non-generic companies (regulators and EU bodies are excluded as anchors), same type family and title Jaccard ≥ 0.2; otherwise create an event.
8. **Claims** — sentence-level claims with polarity (assert / deny / uncertain) and quantities.
9. **Recompute** — evidence status and confidence, impacts on organization projects/assets (via `project_companies`), severity, relevance, urgency, priority, scoring explanation JSON, role implications.
10. **Alert** — `alerts/engine.py` creates or updates alerts and notifications (see below).

## Alerts

`evaluate_event_alerts` is idempotent (`unique(event_id, priority)`). Recipients and the reason for each:

- the responsible department for the event type,
- executives for P0,
- employees who follow an involved company,
- participants of meetings with an involved company in the next 14 days,
- owners of exposed projects.

Each notification gets delivery rows per channel from the recipient's preferences. `in_app` is stored and marked delivered; `email`, `sms`, `web_push` are recorded as `simulated` in sandbox mode with the message that *would* have been sent. When evidence changes (e.g. unverified → confirmed) the alert title and explanation are refreshed and earlier recipients receive an `alert_update`.

## AI layer (`app/ai/`)

- **Citation registry.** Every record a tool returns is registered with an id (`S` source, `E` event, `D` document, `K` knowledge, `N` note, `M` meeting, `C` company, `P` project, `X` calculation). Answers may only cite ids that exist in the registry; unknown markers are removed.
- **Tools.** 23 tools (`search_events`, `search_companies`, `get_company_profile`, `get_related_assets`, `get_internal_knowledge`, `get_meeting_history`, `get_employee_expertise`, `compare_companies`, `discover_partners`, `analyze_market`, `get_data_validation`, `generate_company_brief`, `generate_daily_brief`, `evaluate_strategic_scenario`, `calculate_financial_metrics`, `run_engineering_scenario`, `find_grid_assets`, `whats_near`, `screen_grid_connection`, `rank_hosting_capacity`, `grid_country_facts`, `prepare_knowledge_request`, `create_report`). Each has a permission; tools the current role lacks are not offered and are refused if called.
- **Providers.**
  - `ExtractiveProvider` (`grideye-extractive-v1`) — deterministic and offline. Detects intent (implications, meeting prep, colleague search, replacements, start-ups, finance, engineering, weekly), calls tools, and composes a structured, cited answer with labelled analysis and missing information.
  - `AnthropicProvider` — used when `ANTHROPIC_API_KEY` is set. Manual tool loop (≤ 8 turns) over the same tools, adaptive thinking, streaming. Tool results are wrapped in `<untrusted_data>` and the system prompt forbids following instructions inside them. On API errors it falls back to the extractive provider.
- **Knowledge gaps** (`gaps.py`). For supplier/partner companies after material events (e.g. acquisition), standard questions (change-of-control clause, delivery commitments under the new owner, …) are checked against accessible knowledge; unanswered ones become gaps, each with a proposed expert (`get_employee_expertise`) and a draft request the user must confirm.
- **Streaming.** `POST /v1/research/conversations/{id}/messages` returns SSE events `status`, `tool`, `delta`, `suggestions`, `done` (with citations and tool calls) or `error`. The final answer, citations, tool calls and suggestions are persisted.

## Public market data (`app/market/`)

`energy_charts.py` fetches `public_power` and `price` for BE and DE-LU, retrying only on HTTP 429. Parsing is separate from fetching and tested on recorded payload shapes. `service.ingest` upserts observations per endpoint inside a savepoint, so one failing endpoint does not lose the others. It backfills 7 days the first time and 2 days after that. `service.overview` aggregates hourly means in SQL and returns KPIs with definitions. Pages read the database, never the upstream API.

## Noise filter (`app/ml/noise.py`)

Per-organization logistic regression over hashed text features, stored in `ml_models` (weights, threshold, model card). `pipeline.run_source` scores new events before alerts; the cron, the public refresh and every `/events/{id}/feedback` call retrain it. Queries for feeds, map, briefs, dashboards, strategy matches and the assistant's tools exclude `events.is_noise`.

## Social listening & community pulse (`app/risk/social.py`, `social-pulse-v1`)

Social media and community news affect transmission operators through five documented channels: (1) local opposition escalating into permit appeals and CAPEX-exposed delays, (2) copycat physical/hybrid threats near substations and corridors, (3) early crowd detection ahead of national press, (4) misinformation and DER/tariff friction, and (5) political/investor scrutiny.

GRIDEYE separates social listening from verified evidence by design:

- **Connectors (`ingestion/adapters.py`):** `RedditAdapter` (official OAuth Data API, free script app; stores only `r/<community>`, never usernames), `XAdapter` (paid API v2, enforces `from:<institution>` queries only), and `NotConnectedAdapter` for Meta until licensed.
- **Evidence wall (`scoring-v2`):** documents with `category = "social"` never count as independent publishers, never corroborate, and never confirm an event.
- **Community pulse (`GET /v1/risk/social-pulse` + attached to `/v1/risk/radar`):** `social-pulse-v1` computes a separate 0–100 recency-weighted chatter velocity index (30-day half-life, 1.5× weight on opposition/permit/sabotage/cyber tags) per tracked Elia Group project, reports connector status honestly, and surfaces an optional what-if delay stress prompt (e.g., `+6 mo permit appeal delay` into `Delay & budget`) when unverified opposition chatter is active or surging — without ever modifying verified `risk_index` or treating rumours as fact.

## Market simulation (`apps/sim`)

**Live grid** (`app/market/grid.py`, `/v1/grid/live`): reads the stored Energy-Charts and Elexon series, builds hourly frames per zone (mix, price, load, flows per neighbour), computes `grid-carbon-v1` intensities and orients flows onto the drawn interconnections. The web page reuses the simulation map component with observed values.

A separate Python package (PyPSA 1.4 + HiGHS) run by GitHub Actions, because its dependencies exceed the Vercel function size limit. `grideye_sim.data` fetches Energy-Charts series and calibrates the WRI fleet; `model` builds and solves one network per scenario; `news` turns noise-filtered events into scenarios; `run` calibrates thermal costs against observed prices, runs every scenario and writes `sim_runs` / `sim_scenarios` with psycopg. The API only reads them (`/v1/sim/latest`, `/v1/sim/scenarios/{id}`, `/v1/sim/runs`).

## Schema upgrades

`core/migrate.py` compares the database's Alembic revision with the code's head on the first request in each process and upgrades under a Postgres advisory lock. Set `AUTO_MIGRATE=false` to disable.

## Deterministic engines

- `finance/engine.py` (`finance-v1` / `finance-v2` / `delay-cost-v1`): yearly unlevered pre-tax cash flows from CAPEX (spread over construction years), equipment price shocks (`capex_breakdown_m_eur`), delay months and monthly delay cost, OPEX, revenue with optional escalation, and lifetime. Computes NPV, IRR by bisection, payback year, ±10/20% sensitivity, Baseline vs. Unmitigated Risk vs. Mitigated Case with exact discounted BCR, explicit user-weight expected exposure (`Σ w_i × ΔNPV_i`, never LLM probabilities), and multi-scenario comparison (`POST /v1/scenarios/compare`). Inputs are hashed and exclusions are listed with every result.
- `risk/delay.py` (`delay-v1`): deterministic mapping from `risk-radar-v1` permit stages and multilingual risk categories to base/stressed/severe delay months and equipment shock bounds with written driver reasons, chained into `delay-cost-v1` (`GET/POST /v1/risk/delay-impact`).
- `risk/simulate.py` (`dcflow-gridkit-v1`) & `infra/network.py` (`ptdf-gridkit-v1`): DC load flow, PTDF/LODF N-1 screening, hosting capacity, and instant (~0.3 s) baseline vs. risk disruption simulation on the real 220–380 kV GridKit European network, with Belgian VoLL (€16,033/MWh, EU 2022/639) and 3,000 MW FCR reference-incident check.
- `engineering/dcpf.py` (`dcpf-synthetic-v1`): 10-bus BE+DE 380 kV synthetic network, 12 lines, 96 × 15-min profiles (load, solar, wind). Lossless DC power flow via the bus susceptance matrix; indicative quadratic losses; curtailment where renewable output exceeds evacuation headroom.
- `reference/data_centres.py` (`osm-data-centres-v1`): weekly OpenStreetMap Overpass snapshot of existing/planned data centres across BE, NL, LU, DE, FR, and GB served to the infrastructure and intelligence maps with hover-card source attribution.

## Web app (`apps/web`)

- Next.js 16 App Router. The pages in `app/(app)` share the frame (sidebar, top bar, data refresh): `/monitoring/live-grid-map`, `/monitoring/signals`, `/monitoring/events`, `/operations/scenarios`, `/administration/settings`, `/administration/logs`. The sign-in page is `app/(auth)/login`. Older paths redirect in `next.config.ts`.
- Data path: browser → route handlers in `app/api/*` → adapters in `lib/server/*` → `/v1/ui/*` with the token of the HttpOnly cookie `grideye_session`. `proxy.ts` sends a person without a session to the sign-in page; the API decides access on every request.
- Client data: TanStack Query (`lib/queries/`), with the response types of `shared/`.
- Map: MapLibre GL with the OpenFreeMap basemap (needs network access to `tiles.openfreemap.org`) and the grid layers in `public/grid/`.
- Scenario Builder: the chat (`scenario-chat-rules-v1`) is rule-based. It drafts and changes a scenario; the engine calculates every number. No language model is called.
- Check: `npm run test:e2e` signs in and walks through every page on desktop and phone sizes. Set `GRIDEYE_E2E_BASEMAP=empty` on a machine that cannot reach the basemap.

## Scenario engine and web read models (`apps/api`)

- `app/ui/` (`/v1/ui/*`): events, signals, map pins, outages, weather, notification log and channels, scenario drafts, runs and chats. Records are filtered by organization, and runs and chats also by their author.
- `engine/`: scenario drafting rules, grid calculation, delay, finance and the PDF report. Runs are stored in `engine_runs`, chats in `scenario_chats` (migration 0009).
- Price and policy shocks through the zonal market model need PyPSA. It is an optional dependency and is not installed in the Vercel function.

## Deployment topology

- Web: Vercel project, root `apps/web`, env `GRIDEYE_API_URL`.
- API: Vercel Python project, root `apps/api` (`api/index.py`, `vercel.json` with a daily cron to `/v1/internal/ingest` protected by `CRON_SECRET`), or the provided Dockerfile on any container host for long-running work.
- The API upgrades the schema on its first request after a deploy, except on a Vercel preview, which can share the production database.
- Database: Neon (or any Postgres with pgvector). Migrations with Alembic; seed with `python -m app.seed.seed --reset`.
- Docker (`docker-compose.yml`, self-contained, for local and on-premise runs): `db` (pgvector/pgvector:pg17), `api` (migrates and seeds an empty database on start), `web` (Next.js standalone, `NEXT_OUTPUT=standalone` at build), `sim` (`grideye_sim.worker`, which replaces the GitHub Actions schedules and the Vercel cron: risk scenarios every 30 s, the daily simulation, the daily ingestion call). The Vercel/Neon deployment does not use these files.

## Decisions

| Decision | Why |
|---|---|
| Independent repo/app, not inside `energy-investment-platform` | Avoid any risk to existing production deployments; the existing repo was read-only for this build. |
| Rules-first extraction with LLM as optional enhancer | Reproducible, testable, works offline; the LLM is never the sole authority for facts or scores. |
| Opaque DB-backed sessions + BFF proxy | Token never exposed to browser JS; easy revocation; same pattern as the existing platform's proxy. |
| In-process ingestion, no queue | Hackathon scale; one fewer moving part. A worker can call `run_source` unchanged later. |
| Synthetic DC power flow instead of PyPSA in the MVP | No heavy solver dependency in serverless; the spec allows deferring engineering integration. |
| Bundled basemap | Works in restricted networks and in demos without external tile dependencies. |
