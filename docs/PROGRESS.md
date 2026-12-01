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

## Milestone 2: real public data (2026-12-01)

- Live Belgian and German market data (Energy-Charts, from ENTSO-E): load, generation by fuel, net imports and day-ahead price. It is stored hourly and shown in a market panel on the Infrastructure page and on the Grid Engineering, Executive and Strategy home dashboards, each KPI with its definition. The source's licence text is shown as published, and stale data is flagged.
- Real power-plant layer on the map: 1,031 plants of 50 MW or more from the WRI Global Power Plant Database (CC BY 4.0, data to 2021). Colour shows fuel and size shows capacity. Owners link to company profiles, and six large generators (ENGIE, RWE, EDF, Vattenfall, Ørsted, EnBW) were added as public-reference companies.
- GDELT as a live news source, covering grid, interconnector and TSO topics. Each outlet counts as its own publisher, so corroboration and syndication rules apply unchanged.
- Map: events cluster when zoomed out (red cluster = contains a P0, click to zoom), and event size reflects severity.
- A live ticker of the newest events sits under the top bar. It pauses on hover and stays still for reduced-motion users.
- Still to do: Elia Open Data (opendata.elia.be). The portal was overloaded when checked, and its API was not reachable from the build environment, so dataset IDs and licence terms are unverified. GEM trackers need a licence check before import.

## Strategy profile (2026-12-01)

- New **Strategy Profile** page (`/strategy`, API `GET /v1/strategy/profile?days=`) built from the organization's own strategy brief: competitive landscape (TenneT, National Grid, Amprion, Terna, RTE, Redeia), partnership strategy (co-investors, peer-TSO alliances, e-mobility and flexibility, deep-tech start-ups) and M&A target segments (subsea interconnectors, offshore transmission developers, grid-edge SaaS, offshore engineering and O&M).
- Each pillar lists its linked companies and the current events that name one of them or contain one of its keywords, with the match reason shown. The brief is labelled *org. input* (`data_origin = user`, `strategy-profile-v1`): the organization's own assessment, not reported fact.
- New public-reference companies: National Grid, Terna, Redeia, Swissgrid, SSEN Transmission, CPP Investments, ATLAS Infrastructure, BlackRock, Copenhagen Infrastructure Partners, Elli, energyRe, plus WindGrid and re.alto as group ventures. TenneT, Amprion and RTE moved from *peer* to *competitor*; competitors carry the overlap text and countries. Relationships from the brief (alliances, co-investors, ownership, energyRe stake) are stored with `data_origin = user`.
- A second GDELT source (`gdelt-strategy`) follows the partner and target-segment topics.
- While someone has the app open, it asks the API for a public-data refresh (market series and live news) at most every 20 minutes per tab; the API runs it at most hourly. The daily cron still covers quiet periods.
- `seed.sync_reference()` adds missing public companies, GDELT sources and brief relationships to an existing tenant without touching demo or user records. `/v1/internal/bootstrap` runs it, so the live site picks these up without a reset.

## Tests

| Check | Result |
|---|---|
| `pytest -q` (unit + ordered end-to-end demo flow against Postgres, live-data parsers on recorded payload shapes) | 30 passed |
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
