# Progress

_Last updated: 2026-12-28_

## Automatic data collection paused (2026-12-28)

- GridEye shares one free Vercel plan with other apps, so its automatic data collection is off. The site stays online with the data it already has; news, market, outage and data-centre data no longer update by themselves. The weather forecast on the map still loads when a page is opened.
- **In the code:** the daily cron (`/v1/internal/ingest`, 06:00 UTC) is removed from `apps/api/vercel.json`.
- **In Vercel:** the firewall rule "Pause scraping" on `grideye-api` and `grideye-web` blocks the refresh endpoints before a function starts, and preview deployments are off for both projects.
- **In GitHub Actions:** the scheduled workflows are disabled (data centres, GDELT, risk forecast, scenario library, market simulation).
- **To turn it on again:** disable the two firewall rules, enable the workflows, and add the cron back.

## For every grid operator (2026-12-24)

- GridEye is no longer built around Elia Group. The name, logo and highlighted grid are gone from the map, menus, texts and the PDF report. The map opens on Europe, and all grids have one style.
- `scoring-v4` and `europe-v2`: every European country and transmission system operator has the same relevance, and the weather rules are the same everywhere. This replaces the ranking by relevance for Elia described in the older sections.
- **No country in the centre of the map:** the "Belgium" view and the Belgium-only layer are gone. Lines of 50 to 199 kV now show for every country (OpenInfraMap tiles, from zoom 7), and Belgian lines, planned lines and plants follow the same zoom levels, style and 100 MW limit as the rest. A scenario shows the price change of each modelled country, and its headline names the country with the largest change.
- **Scenario model:** a loss of generation without a named country still defaults to Belgium, and the market model still covers BE, DE, FR and NL.
- **Still specific to Elia:** Elia stays as the factual operator of the Belgian lines and as a data source (Elia Open Data). The demo tenant keeps its name in the database. Scenario costs still use Elia's figures (`elia-cost-v3`), and scenarios still cover the same model area. Several news queries still follow Elia.
- **First data load of an empty database:** the market and outage requests of `/v1/internal/refresh` stop at a time budget (`core/pool.py`), and the market step commits after each endpoint. Before, the first load ran past the 60 s function limit, stored nothing and started again from zero on each call.
- **Outages while ENTSO-E is slow:** one refresh gets answers for only some zones. The next run, 15 minutes later, starts with the zones that had no turn, so all of Europe fills up over several runs.

## New web app (2026-12-23)

- `apps/web` is replaced by the white, minimal GridEye dashboard: Live Grid Map, Signals, Events, Scenarios (Scenario Builder), Settings and Logs, with a new sign-in page.
- **API:** new `/v1/ui/*` endpoints (`app/ui/`), the scenario engine in `apps/api/engine/`, tables `engine_runs` and `scenario_chats` (migration 0009).
- **Removed from the web app:** all earlier pages. Their API endpoints are unchanged and their code is in the git history. Old links redirect where a new page covers the same subject.
- The scenario chat is rule-based (`scenario-chat-rules-v1`). The assistant bubble on the map is a visual only and is not connected.
- `e2e/smoke.mjs` replaces `e2e/demo-flow.mjs`. The API side of the 14-step demo is still tested in `apps/api/tests/test_demo_flow.py`.
- **Not verified yet:** the basemap and the Open-Meteo forecast against the live services, and the zonal market model on Vercel (PyPSA is not installed there).

The sections below are the history of the earlier web app; page paths in them may no longer exist.

## Implemented and verified

- **API** (FastAPI, Postgres + pgvector): ~36-table schema with one Alembic migration; Argon2id login, opaque DB sessions, six roles, permissions, record-level access (clearance + department + participant), audit log.
- **Ingestion**: RSS + replay adapters, canonical URLs, content hashes, MinHash syndication, rule-based classification (12 types, legal stages, deadlines, amounts, capacities), entity linking with acquirer/target roles, geo with precision, clustering, claims with polarity, `scoring-v1`.
- **Alerts**: P0–P3 with routing reasons, idempotent updates when evidence changes, acknowledgment, escalation, per-channel deliveries (in-app delivered; email/SMS/push simulated in sandbox).
- **AI**: 17 permission-gated tools, citation registry (unknown citations stripped), knowledge-gap detection with expert proposal, SSE streaming, persisted history and suggestions. Offline extractive provider by default; Anthropic provider when a key is set.
- **Organizational memory**: meeting notes → extraction → review/edit → confirm; knowledge requests → answer → answerer confirms → profile updated → requester and cleared followers notified.
- **Engines**: `finance-v1` (NPV, IRR, payback, sensitivity, inputs hash), `dcpf-synthetic-v1` (10-bus DC power flow, 96 × 15 min).
- **Web**: Next.js 16 BFF proxy (HttpOnly cookie, SSE pass-through), shell with search, filters, notifications, role selector and assistant drawer; six role dashboards (every KPI has unit + definition); event viewer; map; company profiles; research; knowledge; meetings; alerts; scenarios; infrastructure; regulatory; projects; innovation; team; reports; settings with demo replay.
- **Deployment files**: `apps/api/api/index.py` + `vercel.json` (daily cron to `/v1/internal/ingest`, secret-protected), `apps/api/Dockerfile`, `.env.example`.
- **Docker stack (2026-12-09)**: `docker-compose.yml` runs `db` (pgvector/pgvector:pg17), `api`, `web` and `sim` with one command. The API image migrates and seeds an empty database on start; the web image is the Next.js standalone server (`NEXT_OUTPUT=standalone`, Vercel builds unchanged); `COOKIE_SECURE=false` allows the session cookie over plain HTTP. The sim image runs `grideye_sim.worker`, which does the GitHub Actions and Vercel cron jobs locally (risk scenarios every 30 s, daily simulation, daily ingestion call). Verified on arm64: all four containers healthy, demo login and an authenticated call through the web proxy, a PyPSA risk scenario queued from the web proxy and confirmed by the worker, `pytest` in the api (80 passed) and sim (6 passed, one of them new for the worker) containers.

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

## Noise filter and market simulation (2026-12-01)

- **News noise filter** (`app/ml/noise.py`, `noise-v1`): logistic regression on hashed word unigrams and bigrams, trained per organization in numpy. Labels come from people's relevant / noise clicks (3x weight) plus weak rule labels (P0-P2, tracked companies, strategy keywords and European geography = relevant; items naming only distant markets or live P3 items with low relevance = noise). It retrains after every live ingestion and every click, re-scores all events, and explains each call with the words that pushed it either way. Noise is hidden from feeds, map, briefs, strategy matches and the assistant, never deleted: Market Intelligence has a "hidden as noise · show" toggle, and P0/P1 items, tracked companies and items someone marked relevant are never hidden. On the 319 live headlines it reached 81% accuracy on a 20% holdout; the live model card is in Settings > Sources.
- **PyPSA market simulation** (`apps/sim`, `pypsa-zonal-v1`): zonal dispatch model of BE, DE, NL and FR with GB as an external market and the main interconnectors (Nemo, ALEGrO, BritNed, IFA). Inputs: this week's hourly load, wind, solar, hydro and fleet output from Energy-Charts, and the WRI plant list calibrated against observed output (idle fuels treated as retired). Thermal costs are scaled to best match observed day-ahead prices, and the calibration check (mean absolute error, correlation) is shown. Scenarios: base, Belgian nuclear off, Nemo + ALEGrO out, low wind, gas +50%, plus up to five scenarios generated from current non-noise news (`news-rules-v1`: interconnector outages, named nuclear plant outages, gas price spikes, cold spells, low wind), each linked to its triggering event.
- Runs daily at 07:30 Athens time in GitHub Actions (`.github/workflows/simulate.yml`; PyPSA is too large for the Vercel function) and writes to `sim_runs` / `sim_scenarios`. It needs the repository secret `GRIDEYE_DATABASE_URL`; without it the run still uploads its results as a workflow artifact.
- **Market Simulation page** (`/simulation`): countries coloured by model price or carbon intensity per hour, animated interconnector flow arrows with GW labels, play / scrub through the week, per-zone dispatch and price chart, calibration chart against observed prices, scenario comparison table, interconnector table, and all assumptions, sources and fleet calibration notes. Everything is labelled *model output*.
- **Reliability:** the API upgrades the database schema on its first request after a deploy (under an advisory lock), so new code can no longer reach production ahead of its migration (this caused the 500s on 2026-12-01). The web client reports a non-JSON error response as a plain "server error (HTTP n)" message.

## Live grid map (2026-12-01)

- **Sources**, the open upstream families Electricity Maps' own parsers use for this region (no Electricity Maps data or assets are used): ENTSO-E Transparency Platform series via Energy-Charts for BE, NL, DE and FR (generation by type, load, day-ahead price, and physical cross-border flows per neighbour from `cbpf`), and Elexon BMRS FUELINST for GB (generation by fuel and interconnector flows; transmission-metered only, so embedded solar and wind are missing, and no price). Refreshed hourly with the other market series, fetched in parallel to stay inside the 60 s function limit; observations older than 35 days are pruned. Nord Pool prices were skipped as commercial.
- **Carbon intensity** (`market/grid.py`, `grid-carbon-v1`): production intensity from IPCC AR5 lifecycle medians (oil and "other" are labelled assumptions), then a one-step import adjustment at the exporting zone's intensity. Imports from zones outside the map count at the importer's own intensity and the MW affected are shown. Hours where a zone's generation is under 70% of its window median are flagged as partial; the page opens on the latest hour where the most zones are complete.
- **Live Grid page** (`/live-grid`, `GET /v1/grid/live?hours=48`): zones ranked cleanest first, the map coloured by carbon intensity or price with observed flow arrows, a zone panel (carbon intensity, low-carbon and renewable rings, price, load, production and import/export bars), a 48-hour scrubber with play, a 48-hour mix and intensity chart, and the method, factors and attributions. Everything is labelled *live*.

## Official sources and Elia Open Data (2026-12-02)

- **Regulatory feeds** as primary (tier 1) sources: ACER news (`regulator`), European Commission DG Energy news and publications (`eu_institution`), reused under Commission Decision 2011/833/EU with links back. ACER's non-standard dates ("Wed, 10/21/2026 - 08:50") are read as Brussels time.
- **Elia Open Data**: the live server records Elia's catalogue daily (110 datasets, all under the "Elia Open Data Licence", linked as stated in the metadata; its full text was not reviewed from the build environment). Ingested hourly: total load measured and forecast (ods002), wind measured and forecast (ods086), solar measured and forecast (ods210, Belgium total), imbalance price and system imbalance (ods134/ods162), and Elia's own production- and consumption-based CO2 intensity (ods192). Live Grid shows these under "Elia's own figures" for Belgium and compares Elia's published intensity with `grid-carbon-v1`.
- **Official newsrooms without feeds**: a `press_page` adapter reads headline links from a press listing page, only where robots.txt allows it. Tried live on 2026-12-02 for Elia Group, Elia and Amprion: both Elia sites answer automated clients with HTTP 403 (respected, not worked around) and Amprion renders its list by script, so these three sources are switched off with the reason shown in Settings > Sources.
- First live run of the EU feeds: DG Energy news and publications gave 60 items and 54 events (all *confirmed*, official tier 1), one tagged `draft_proposal`. ACER's feed timed out from the API host (works from elsewhere), so it is retried hourly and ordered last while failing.
- **Refresh budget**: the public refresh now runs news sources least-recently-fetched first within a 38 s budget and defers the rest to the next run; RSS feeds are capped at their newest 50 items; HTTP 429 is not retried; GDELT calls are spaced 5.5 s apart.

## Demo readiness (2026-12-02)

- Full 14-step demo (`e2e/demo-flow.mjs`) passes on a fresh tenant with the latest code; every page renders without page errors.
- Fixed: the hourly client refresh was blocked by the web proxy (it rejects every `internal/*` path), so live data only updated through the daily cron. The proxy now passes `GET internal/refresh` only.
- Market panel now covers NL and FR as well as BE and DE. Demo script has a "Live data tour" section.

## Real grid outages (ENTSO-E, 2026-12-02)

- `market/entsoe.py` reads the ENTSO-E Transparency Platform REST API with a free token (`ENTSOE_API_TOKEN`, from the environment only; it is masked in any stored error). Generation and production unit unavailability (A80, A77) for BE, NL, FR and DE-LU, and transmission unavailability (A78) both ways on Belgium's borders with NL, FR, DE and GB. It handles ZIP and single-XML responses, acknowledgements ("no matching data", errors), paging, revisions and cancellations, and rejects XML with entity declarations.
- Stored in `grid_outages` (migration 0004) every 3 hours by the public refresh (when the market step leaves room within the 60 s limit) and by the daily cron.
- `GET /v1/grid/outages` (`outages-v1`): MW out of service now per zone, split forced and planned and by fuel, ongoing and next-7-day outages, and interconnector outages. Shown on Live Grid under "Outages: power plants and interconnectors", following the selected zone.
- Without a token the page says outage data is not connected; nothing is invented. **Status: waiting for the token**, so it has only been tested on ENTSO-E-shaped sample documents.

## Department AI views and floating assistant (2026-12-05)

- GRIDEYE is for internal use by every Elia department. Each department's Home now opens with **AI market intelligence for <department>** (`dept-insights-v1`, rule-based, no LLM): a plain-language headline of what changed for that team against the previous period, its focus themes with trend, the four developments that matter most to it with "so what" and "next step" (stored role implications, labelled as analysis) and why it reached this team, plus three suggested questions that open the assistant.
- Every department keeps the whole market intelligence: a row of links (market feed, global map, companies, live grid, regulation, technology) on Home, and the power-market panel is now shown for every department.
- The assistant is now a **floating "Ask GRIDEYE" bubble** at the bottom right of every page, with a Chat / Voice switch and a microphone button next to the text box. Text chat uses the existing assistant (offline extractive provider; Anthropic only if a key is set). **Voice is visual only**: it can show the microphone level, but nothing is transcribed, stored or sent, and the panel says so. The header button was removed.

## Catalogue sources, wave 1 (2026-12-05)

GRIDEYE is a non-commercial hackathon prototype (presented Tuesday 8 Dec 2026), so free non-commercial APIs are acceptable for now; each one is labelled and swapped before any commercial use.

- **Feed framework** (`market/feeds.py`): each feed has its own interval, runs inside the public refresh's time budget and records a `MarketIngestRun` (`source` = feed key); keyed feeds stay off until their key is set. Status at `GET /v1/market/feeds`. The browser now asks for a refresh every 10 minutes while a tab is open, so calls between the hourly market refresh run the news sources and feeds (before, the market step used the whole budget and news only ran in the daily cron).
- **Weather** (Open-Meteo, CC BY 4.0, free API non-commercial): hourly temperature, wind at 100 m, solar radiation, cloud cover for central BE, NL, DE, FR, GB and the Belgian offshore zone; 2 days back, 4 ahead; every 3 h. Series `wx.<point>.<var>`, category `weather`.
- **Flow-based congestion** (JAO Core publication tool, `/core/api/data/maxNetPos` and `/shadowPrices`): Belgian min/max net position, binding constraints per hour (all and Elia's) and the highest shadow price; every 6 h. The tool's API documentation renders only in a browser, so field names are read defensively and an unrecognised shape is reported in the run, never guessed.
- **Gas** (ENTSOG Transparency, Fluxys Belgium `BE-TSO-0001`, physical flow, daily): entry, exit and Zeebrugge LNG send-out in GWh/d; every 12 h.
- **EU tenders** (TED Search API v3): cable, transformer, switchgear and power-line notices (CPV 31321000, 31170000, 31214000, 45231400) from buyers in BE, DE, NL, FR become events through the normal pipeline (usually *contract award*).
- **More primary sources** as press-page sources (robots.txt respected): CREG, VREG, CWaPE, Brugel, TenneT, 50Hertz, NESO; and a GDELT query for Belgian grid news in all languages. Added on the next `GET /v1/internal/bootstrap`.
- **Source reliability (2026-12-05)**: GDELT queries run every 3 h and at most one per refresh, because GDELT rate-limits shared cloud IPs (HTTP 429). Slow newsrooms (VREG) get a 25 s timeout and run first in a refresh; a press page that times out 4 times in a row switches itself off and says so in its terms note.
- **Signal quality (2026-12-06, `signal-quality-v1`)**: duplicate stories across sources are merged; synthetic replay events, off-topic aggregator hits and newsroom section pages are hidden with a reason (show via "hidden" filter); newsroom titles are cleaned; new risk event types (security threat, extreme weather, permit/court decision, report); every source gets a reliability grade A-D on Settings > Sources (`GET /v1/sources/reliability`). Runs on every refresh before the noise model.
- **Where it shows**: each department's AI view has a row of live signals picked for that team (wind, temperature, congestion, outages, tenders for Grid Engineering; price, gas, tenders for Strategy & Finance; and so on); Live Grid has "What drives the grid" (weather forecast chart, Core congestion chart, gas days).
- **Not automated**: Elia's own site (hosting capacity, CRM results, project pages) refuses automated clients; Global Energy Monitor is behind a download form; REMIT UMMs, GIE AGSI and Ember need free keys; commercial feeds stay out.
- **Status: unverified live** until deployed: this build environment has no outbound network, so all four APIs are tested on payloads shaped like their documentation and must be checked on the first live refresh.

## Alert bot (use case 2, 2026-12-09)

- `bot-v1` (`app/alerts/brief_bot.py`, router `app/routers/bot.py`, page `/bot` "Alert Bot"): analysts subscribe themselves and pick Dutch, French or English. The daily threat brief arrives once a day from 06:00 UTC (one line on a calm day), alerts arrive once per new attention item, and the analyst follows up in the same chat (`2`, `details 2`, `case 2`/`dossier 2`, `relevant 2`, `noise 2`/`ruis 2`/`bruit 2`, `brief`, `help`).
- Endpoints: `GET /v1/bot/status`, `POST /v1/bot/subscribe`, `POST /v1/bot/brief-now`, `GET /v1/bot/conversation`, `POST /v1/bot/reply`, `GET /v1/internal/bot-run` (sends only what is due; also runs inside `/v1/internal/refresh`).
- Never messages anyone who did not subscribe; Teams posts are simulated (SANDBOX) unless `NOTIFICATION_MODE=live`, and no live Teams adapter is built yet.
- Starter cases are now created once per organisation even if an analyst opened a case first (e.g. from the bot).

## Team answers applied (2026-12-09)

- Scope = all Elia Group regions: the brief tags every item Belgium / 50Hertz area / elsewhere (`threat-brief-v2`, `?region=BE|50HZ|OTHER`, filter on `/threat-brief`), nearest-site checks include public 50Hertz locations, a German GDELT query covers the 50Hertz area (`gdelt-brief-50hertz-area`), MDR news feed added, and Dresden's public assembly overview joins the demonstration forecast (layout confirmed on the first live read; the run error names the columns if it differs).
- Alert bot default language is English; Dutch and French stay available, and the brief's explanation texts are now translated too.

## Tests

| Check | Result |
|---|---|
| `pytest -q` (unit + ordered end-to-end demo flow against Postgres, live-data parsers on recorded payload shapes, grid carbon method, Elia parsing, official feeds, press pages, ENTSO-E outages, department insights, feeds, TED) | 56 passed |
| `apps/sim`: `pytest -q` (Energy-Charts parsing, fleet calibration, news rules, end-to-end PyPSA solve with price calibration) | 4 passed |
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
| Self-contained | `docker compose up --build -d`: own Postgres, API, web and sim worker; independent of Vercel, Neon and GitHub Actions |

Verified on the live stack: health through the web proxy, login page, 401 for unauthenticated API calls, database seeded (7 employees, 20 companies, 8 events). The Playwright demo flow has not yet been run against the live URLs (this build environment cannot reach `*.vercel.app`).

Existing projects `energy-investment-web` / `energy-investment-api` are untouched.

## Credentials needed

| For | Variable |
|---|---|
| LLM answers | `ANTHROPIC_API_KEY` |
| Real outages (free) | `ENTSOE_API_TOKEN` |
| Hosted database | `DATABASE_URL` (Neon) |
| Cron | `CRON_SECRET` |
| Real notifications (only with authorization) | `SMTP_URL`, `SMS_PROVIDER_URL`, `VAPID_*`, `NOTIFICATION_MODE=live` |

## Decisions log

- Independent repository; production Vercel projects untouched.
- Rules-first extraction and scoring; LLM optional and never the authority for facts, scores or arithmetic.
- In-process ingestion, no queue.
- Bundled basemap so the map works offline.
- Synthetic DC power flow instead of PyPSA in the MVP.

## 2026-12-05: research-doc data steps

- **Elia Open Data signals:** department dashboards now show Belgian grid load and imbalance price from the existing Elia Open Data ingestion (`market/elia.py`).
- **Tracked Belgian grid projects** (`grid-projects-v1`, `GET /v1/grid/projects`, Projects page): Princess Elisabeth Island, Ventilus, Boucle du Hainaut, Nautilus, TritonLink, as public reference (stage and description only, no figures), with the market events that name them. GDELT Belgium now also searches Nautilus and TritonLink.
- **National Grid press releases** added as a newsroom source. Elia, Elia Group and Amprion newsrooms stay off (HTTP 403 and script-rendered, see `OFFICIAL_NEWSROOMS`).
- **Skipped:** Fluvius open data (its robots.txt disallows automated access) and court rulings for permit appeals (no stable public page); GDELT Belgium covers Ventilus and Boucle du Hainaut news.
- ENTSO-E token now read from `ENTSOE_API_TOKEN` or `ENTSOE_API_KEY`.
- **Fluvius open data** (`fluvius` feed, daily; user approved 2026-12-05 despite the portal's default robots.txt `/api/` rule): Fluvius publishes no congestion dataset, so GRIDEYE reads the DER build-up on the Flemish distribution grid instead: batteries (MWh/MVA in service, monthly), local generation per technology (MVA), private EV chargers (yearly). Shown as department signals; these series are exempt from the 35-day pruning.
- **Fresher data and validation (validation-v1)**: market data every 25 min, outages every 90 min, Open-Meteo hourly, JAO every 2 h, ENTSOG every 4 h, Fluvius every 6 h (the live tab triggers refreshes every 10 min). After each refresh, `market/validation.py` cross-checks figures that two sources publish (Elia vs ENTSO-E load, wind, solar), checks freshness, physical ranges and duplicates, and labels the data. Shown as a Data validation panel on Live Grid, as verified/stale badges on dashboard tiles (`check`), at `GET /v1/market/validation`, and to the assistant (`get_data_validation`, also in the offline assistant).

## Infrastructure & Grid intelligence and the new assistant (2026-12-05)

- **Real grid**: `/infrastructure` now opens on a map of the real 220–380 kV transmission grid of BE, NL, LU, FR, DE, CH, AT, CZ, DK, PL and GB (3,097 lines, 42 HVDC links, 2,088 substations, 148 TYNDP 2020 projects) from the GridKit ENTSO-E map extract bundled with PyPSA-Eur (CC BY 4.0, unofficial, as of 2022-03), plus WRI plants, tracked Belgian projects, located events and the day-ahead price by zone. Rebuild with `scripts/build_infra_grid.py`.
- **Physics engine `ptdf-gridkit-v1`** (`app/infra/network.py`): DC load flow on that topology, PTDF for a new load or generator at any substation, N-1 via LODF for the most affected lines, hosting capacity under an explicit free-headroom assumption, line outage redistribution and a per-country hosting ranking. Incremental flows only, no 150 kV; every result is labelled model screening (`data_origin = model`).
- **API**: `GET /v1/infra/grid|summary|substations|nearby|hosting`, `POST /v1/infra/scenario/connection|outage` (audited).
- **Tabs**: Map (layers, substation click → nearby assets, physics screening, outage, ask GRIDEYE), Data (per-country circuit km, substations, interconnections, plant capacity by fuel), Scenarios (connection screening with verdict, affected lines and mini-map, hosting ranking; deep links `?tab=scenarios&bus=&mw=&kind=`), Synthetic model (the previous 10-bus page).
- **AI tools**: `find_grid_assets`, `whats_near`, `screen_grid_connection`, `rank_hosting_capacity`, `grid_country_facts`; answers cite the engine run as a calculation and link to the scenario on the map.
- **Assistant UX**: the floating bubble is replaced by a chat bar at the bottom of every page. Asking (Enter or microphone) lifts it into a full ChatGPT-style page: past conversations grouped by day with search, a *Memory* panel (`GET /v1/research/memory`: profile, followed companies, questions asked, prompts tied to the newest relevant events), greeting with data-linked starters. *Minimise* (or Esc, or following an in-app link from an answer) drops it back to the bar and keeps the conversation. Voice stays visual-only.
- **Map layers (2026-12-05, evening)**: Elia Group assets (Elia = Belgium, 50Hertz = control-area outline, by location) and Elia Group projects (tracked projects + TYNDP lines ending there) are their own layers; *Partners & relationships* shows companies by relationship and their links; plants are split into technology layers (nuclear, gas, coal, oil, hydro, storage, wind, solar, bioenergy, other). Each layer shows 2–3 grid-engineering numbers (circuit km, 380 kV share, cross-border lines, largest site as infeed-loss proxy, price spread, …) with definitions on hover. Chat greeting: "What would you like to know about …?" following the page it was opened from.

## Security Risk Intelligence: project delay radar (2026-12-06)

The hackathon challenge is Security Risk Intelligence: situational awareness from public information on what can affect grid assets, construction projects and future planning. GridEye's core is now the **Project Risk Radar** (`/risk`).

- **Risk taxonomy** (`risk/taxonomy.py`, `risk-taxonomy-v1`): rule-based EN/NL/FR/DE patterns for eight risk categories and a permit ladder (inquiry, granted, appeal filed, appeal rejected, suspended, annulled). Every tag keeps the matched words as its reason.
- **Radar** (`GET /v1/risk/radar`, `risk-radar-v1`): each tracked project (Ventilus incl. the Gezelle substation, Boucle du Hainaut, Princess Elisabeth Island, Nautilus, TritonLink, and 50Hertz/TenneT SuedOstLink) gets a risk index 0-100 with its reason, the latest reported permit stage with its source and evidence status, the share of each risk category, and the signals behind it. The index is a weighted signal score, not a probability; unverified items are labelled UNVERIFIED.
- **Threats near assets** (`GET /v1/risk/threats`): sabotage, theft, drone, cyber and subsea-cable items in BE, NL, DE, northern France and the southern North Sea, with the nearest tracked project and transmission substation. Headlines and places only, no personal data.
- **Corridor siting** (`POST /v1/risk/siting`, `siting-v1`): compares candidate corridors (waypoints) against the located permit, opposition, environment and security record within 10 km. Natura 2000 and flood layers are not connected yet.
- **New sources:** GDELT queries `gdelt-grid-security` (sabotage/theft/drones/cyber near grid assets, BE/DE/NL/FR outlets) and `gdelt-project-permits` (permits, appeals, protests on Elia Group projects, all languages), added to live tenants by `sync_reference`.
- **Social listening (institutions and communities only):** `reddit` adapter on Reddit's official Data API (needs free `REDDIT_CLIENT_ID` / `REDDIT_CLIENT_SECRET`; until then it reports *not connected*), keeping only the community (r/<name>) as publisher and never user names. X (`x_api`, paid plan, query must name institution accounts with `from:`) and Meta (`not_connected`) are designed connectors that stay off until licensed. `scoring-v2`: social posts never corroborate. GDELT now keeps Dutch, French and German articles as well as English.
- Still to do (team plan): court and permit-council sources, Natura 2000 and flood layers, delay and cost-of-delay models (`delay-v1`, `delay-cost-v1`), map integration and daily brief.

## Scenario lab: event to grid impact (2026-12-06)

Steps 3 to 6 of the GRIDEYE workflow (event picker, AI scenario builder, simulation, GIS impact), on the Project Risk Radar page, tab **Scenario lab**.

- `GET /v1/risk/exposure` (event or hypothetical point): modelled substations, lines, plants and tracked projects within a radius, plus what-if disruptions that fit the event's risk category. Exposure is proximity, not failure, and the page says so.
- `POST /v1/risk/scenario/parse`: plain language (EN with NL/FR/DE keywords) to parameters (disruption, asset, duration, conditions, MW and country for an inverter trip), each with the reason it was chosen and what is missing.
- `POST /v1/risk/scenario/run` (`dcflow-gridkit-v1`): two DC load flows on the real 220-380 kV grid, baseline and risk, in about 0.3 s. Unserved load and MWh, islanded substations, new overloads, largest flow changes with map geometry, and for a coordinated inverter-based generation trip the check against the 3,000 MW reference incident. Assumptions and limitations (steady state only, stylised base case, WRI 2021 plant list) come with every result.
- Impact map: amber more flow, cyan less, dashed out of service, red over typical rating.
- **PyPSA confirmation behind the instant result:** `POST /v1/risk/scenario/pypsa` translates the node-level disruption to the zonal model (`zonal-map-v1`: cross-border line -> corridor capacity, substation -> its attached plants, plant -> plant, inverter trip -> `zone_generation_loss` for the stated hours; internal lines are refused with the reason) and queues it in `sim_requests` (migration 0005). `apps/sim/grideye_sim/requests.py` solves base and risk over the latest week and stores the difference (system cost, load shed, CO2, prices). It runs from `.github/workflows/risk-requests.yml` (dispatched by the API when `GITHUB_DISPATCH_TOKEN` is set, every 15 min on 7-8 Dec, and after the daily run). The Scenario lab polls and shows the result.
- Next: cost of disruption (Narmin's models), decision step.

## Event-driven scenario engine (2026-12-06)

- **Spec** `scenario-spec-v2` for 7 scenario types; `GET /v1/scenarios/spec` serves types, output units and definitions, badges and the JSON Schema.
- **Drafting** `POST /v1/scenarios/propose {event_id?, text?}`: three draft scenarios. Claude drafts inputs when `ANTHROPIC_API_KEY` is set; rules otherwise (e.g. "5 new datacenters in France and Germany" places 5 sites at the substations with the most spare capacity in FR and DE).
- **Running** `POST /v1/scenarios/run {spec}` saves and returns the result card: Elia cost with formula and source per item (`elia-cost-v2`), newly overloaded lines (DC load flow), price change, curtailment, unserved energy, CO2, tariff effect, each with unit, definition and engine. Badge: estimate, precomputed (nightly library), confirmed (PyPSA run of this spec).
- **Follow-ups** `POST /v1/scenarios/{id}/followup {message}` create a child scenario ("make it 5 data centres", "200 EUR/t for 2 weeks").
- **Memory** `GET /v1/scenarios/history`, `GET /v1/scenarios/{id}`, `POST /v1/scenarios/{id}/share` (department).
- **Confirmation** `POST /v1/scenarios/{id}/confirm` queues the zonal PyPSA run (max 5 per person per day) through the existing `sim_requests` queue; the zonal model now takes new large loads, a CO2 price and reports curtailment.
- Library lookups and the surrogate (`app/scenarios/library.py`, `surrogate.py`) and reference data (`reference/unit_costs.py`, `land.py`, `presets_2030.py`) come from the scenario-library workstream; until they are present the engine leaves those outputs null and says why.

## Scenario library, surrogate and reference data (2026-12-06)

- **Nightly library** (`.github/workflows/scenario-library.yml`, 01:30 UTC and 12:00 UTC on 7-8 Dec): `python -m app.scenarios.library draft` queues curated scenarios for line/interconnector outages, new large loads and price/policy shocks (plus winter stress and solar surplus drafts), scenarios drafted from the most important recent events (Claude through the engine's drafter when `ANTHROPIC_API_KEY` is a repo secret, rules otherwise) and 160 seeded training scenarios; `python -m grideye_sim.library` solves them in the zonal PyPSA model over the latest week (about 4 s each); `python -m app.scenarios.library train` fits `surrogate-v1`. Needs the existing `GRIDEYE_DATABASE_URL` secret; `ANTHROPIC_API_KEY` is optional.
- **Fast answers**: `POST /v1/scenario-library/predict {spec}` returns the precomputed PyPSA result for that exact spec (badge precomputed), else the surrogate estimate with holdout error (badge estimate), else the reason there is none. The engine calls `library.lookup` and `surrogate.predict` directly. `GET /v1/scenario-library`, `GET /v1/scenario-library/surrogate` (model card).
- **Classifier**: `POST /v1/scenario-library/classify {text | event_id}` (`event-type-v1`), card at `GET /v1/scenario-library/classifier`.
- **Reference data**: `GET /v1/reference/unit-costs` (ACER 2023), `/presets` (2030 national targets, labelled proxy for TYNDP NT+), `/land?lat&lon` (Natura 2000 + CORINE via EEA), `/layers` (Natura 2000, CORINE, GEBCO tile templates; NUTS 2 GeoJSON proxied at `/layers/nuts2.geojson`), `/weather?zone&kind=forecast|era5&var=wind_100m|solar_ghi|temp_2m` (Open-Meteo), `/forecasts?zone` (stored Elia load/wind/solar forecasts).
- **Not yet**: TYNDP 2024 NT+/DE/GA datasets and the ACER 2026 table (hosts not reachable from the build environment); the first real library run happens on the first nightly run after merge, so surrogate quality on real data is unknown until then.
## Scenario Builder: chat and result cards (2026-12-06, in progress)

- New page **Scenario Builder** (old /what-if links redirect) (`/scenario-builder`): a chat on the left and the result on the right. Type a what-if or pick an event; three drafted scenarios appear as cards, each parameter with where it came from; **Run** shows the result card (cost for Elia, overloaded lines, curtailment, price change per zone, unserved energy, CO2, plus tariff effect when produced), each with unit, definition and engine, a badge (*instant estimate*, *precomputed PyPSA*, *PyPSA confirmed*), the overloaded lines on the grid map and a cost breakdown (`elia-cost-v1`). Follow-ups in the chat create child scenarios, shown as a tree under *Your scenarios*.
- **Build scenario** on the event page, in event lists and in the map's event popup opens `/scenario-builder?event=<id>`; `/scenario-builder?q=<text>` starts from a question.
- Client in `apps/web/src/lib/scenarios.ts` follows the `scenario-spec-v2` contract (`/v1/scenarios/propose|run|{id}/followup|history|{id}/share|{id}/confirm`). Until those endpoints are deployed it falls back to the Scenario lab endpoints (outages only, rule-based drafts, history kept in the browser) and says so in the UI. Large loads and price or policy shocks need the scenario engine.
- **Data and forecasts** tab next to the result: the model inputs on a map (Natura 2000, CORINE, NUTS 2, GEBCO, each switched on by the user and loaded from its public map service with its licence), weather (ERA5 reanalysis vs forecast per zone and variable) and system forecasts (load, wind, solar). Reads `/v1/reference/layers|weather|forecasts` from the scenario-library workstream; until those are deployed each card says the data is not served yet. Result cards list the reference inputs a run used (`inputs_used`).
- Wired to the scenario engine (`/v1/scenarios/*`, PR 7) and tested locally on the three demo stories: large-load results list each site with its substation, MW drawn and land check, and show the sites on the map; price shocks show the price change per zone and its formula, with the grid map hidden because no line flow is computed; engine notes, assumptions and the PyPSA confirmation status appear on the card.
- Never computes a result in the browser: all numbers come from the engines; values not produced by a run show "—" with the reason.
- Result card reads elia-cost-v2: one-off grid capex (connection substations for large loads), yearly cost for price shocks (period_hours 8760); empty curtailment/price/CO2 boxes say "Confirm with PyPSA to get this" or why the zonal model cannot answer.
## Global Intelligence Map: real, worldwide events with an event list (2026-12-06)

First pass on the map so it shows real events from around the world, listed as well as plotted. Handoff notes for the data and integration owner are in `docs/GLOBAL_MAP.md`.

- **Real only:** `GET /v1/map/layers` leaves out synthetic demo events (unless `SHOW_SYNTHETIC_EVENTS=true`) and merged duplicates; the model grid assets, model lines and demo projects layers start switched off.
- **Event list:** a panel beside the map with one row per event, newest first: priority, evidence, type, headline, place (with "(country)" when only the country is known), age and the lead source's publisher linked to the article. A click flies the map to the event and rings it. "Only events in the current map view" filters the list to the map; events naming no place are listed underneath, not dropped.
- **Global view:** the map opens on the whole world, with World / Europe / Belgium buttons and an event-type filter. Events sharing a country centre are fanned out around it so each can be clicked (the note says their spot inside the country means nothing).
- **Worldwide places (`global-map-v1`):** the gazetteer grew from 29 countries and 30 cities to about 100 and 180 (Ukraine, Middle East, Africa, Americas, Asia), plus US states and islands at region precision. Every quality pass re-locates recent vague events with it, only ever more precisely.
- **Worldwide sources:** three GDELT queries without a country filter: attacks/sabotage/drones/cyber on grids, blackouts and large outages, and extreme weather hitting grids. GDELT now looks back 3 days per call because queries rotate one per refresh. Live tenants get the new sources from `GET /v1/internal/bootstrap` (`sync_reference`).
## Map hover cards and data centres (2026-12-07)

- **Hover cards** on the Infrastructure map and the Global Intelligence Map (`components/map-hover.ts`): hovering shows a dark card with the item's name, its value (kV or MW), status and source badges, then up to three other items in the same spot with their own value, source and status, and "+N more". Clicks still open the side panel. Event cards spell out *UNVERIFIED* and show the data origin; clusters show their P0/P1 counts.
- **Source on every item**: grid lines, links and substations (ENTSO-E map via GridKit), plants (WRI GPPD, listed as operating in 2021), Elia Group projects (Elia project pages, stage as publicly reported), TYNDP lines (ENTSO-E TYNDP 2020), companies and events (their `data_origin`), data centres (OpenStreetMap).
- **Data centres layer** (`GET /v1/reference/data-centres`, `osm-data-centres-v1`): sites tagged `telecom=data_center` / `building=data_center` (with construction/planned prefixes) in OpenStreetMap for BE, NL, LU, DE, FR and GB, ODbL with attribution. `/v1/internal/refresh` takes a weekly snapshot from Overpass when the refresh has time left; the map reads the stored snapshot. PeeringDB is not used (no redistribution). OSM rarely has MW, so none is invented.
## Backend organised into reviewable sections (2026-12-06)

Documentation only, no code moved. [`apps/api/README.md`](../apps/api/README.md) is the backend map: six sections (finance & economics, data sources & pipeline, intelligence & AI, grid & scenario modelling, signals & alerts, platform core) with proposed owners. Every backend package and `apps/sim` has a `README.md` (purpose, files, endpoints, tests, owner); `app/finance/README.md` also lists review points on `finance-v1`. `.github/CODEOWNERS` is a commented template until teammates are collaborators and their GitHub usernames are filled in.
## Estimated load per substation (2026-12-08)

Scenarios no longer spread each country's demand equally over its substations.

- **`load-allocation-v1`** (`app/infra/load_allocation.py`): hybrid top-down downscaling after PyPSA-Eur. The country total (live measured load where stored) goes first to known large loads (data centres with a mapped MW figure: MW x 0.5 utilisation x 1.36 PUE), then 40% by population and 60% by an economic-activity proxy (population^1.15) over each substation's catchment. It always sums to the total. In Belgium the Brussels substation (Drogenbos) now carries about 16% of demand instead of an equal 1/57.
- **Population** from GeoNames cities1000 (CC BY 4.0), bundled as `app/infra/data/population_points.json` (30,000 places in the 11 modelled countries) and rebuilt with `scripts/build_population_points.py`.
- **Scenario runs** (`dcflow-gridkit-v1`) use it for every country; results carry `load_model` (version, definition, point loads) and per-country `load_allocation`. A substation outage now cuts off the load that substation really serves in the model, so Brussels-area outages are larger and coastal ones smaller than before. The stylised baseline has more overloaded lines in France (Paris load now concentrated); Belgium's baseline overloads went from 2 to 1.
- **API**: `GET /v1/infra/load?country=BE[&total_mw=]` returns the estimated MW, share, population served and point loads per substation, with definition, assumptions and limitations.
- Not yet: NUTS3 GDP (Eurostat is not reachable from the build sandbox), industrial sites as point loads, hourly sector profiles, calibration against Fluvius and DemandRegio, and the synthetic 10-bus model (`dcpf-synthetic-v1`) keeps its fixed shares. Research and plan: the "Estimating regional electricity load for GRIDEYE" doc.

## Recommended actions (actions-v1, 2026-12-08)

- Every scenario result card now opens with **What to do**: up to 3 ranked actions, each with the owning Elia team (National Control Centre, System Operations, Asset Management, Corporate Security, Grid Development, Regulatory Affairs, ...), a horizon (now, 24 h, weeks, months), the engine numbers that triggered it and the euros at stake, copied from the `elia-cost-v2` breakdown.
- **Evidence gate:** when the triggering event is unverified or disputed, rank 1 is "verify the event first" and every other action reads "Prepare (do not execute yet)".
- Security and weather events add a protect or pre-position action for the asset. When no rule fires, a single "keep watching" action says why.
- Tests: `tests/test_actions.py` (5).
- **Impact now (one click):** alerts and event pages have an "Impact now" button (`/scenario-builder?event=<id>&run=1`). It drafts the scenarios for the event, runs the first one on the grid and opens the result card with its actions, showing "Event to impact in N s" (measured in the browser from opening the event to the result). Locally a seeded event took 0.6 s.

## Wave 1: Project Delay, CAPEX Budget Impact & Research Data Pipelines (`delay-v1`, `delay-cost-v1`, `finance-v2`) (2026-12-08)

- **`delay-v1` (`apps/api/app/risk/delay.py`):** deterministic, rule-based mapping from each tracked project's live `risk-radar-v1` signals (permit ladder stage + multilingual risk categories) to transparent base / stressed / severe schedule-slip ranges (months) and equipment price-shock bounds, each with an explicit written driver reason. Illustrative asset-class financial defaults are explicitly labelled `illustrative_screening_default` (not official Elia Group budgets).
- **`delay-cost-v1` & `finance-v2` (`apps/api/app/finance/engine.py`):** backward-compatible extension of `finance-v1` adding CAPEX component breakdown (baseline + equipment price shock + monthly delay carrying cost), Baseline vs Unmitigated Risk vs Mitigated Case comparison with exact discounted benefit-to-cost ratio (BCR), explicit user-weight expected exposure (`Σ w_i × ΔNPV_i`, rejecting weight sums ≠ 1.0 and never inventing LLM probabilities), and multi-scenario comparison (`POST /v1/scenarios/compare`).
- **API:** `GET /v1/risk/delay-impact/{project_key}`, `POST /v1/risk/delay-impact`, extended `POST /v1/finance/calculate`, and `POST /v1/scenarios/compare`.
- **Web UI:** new **Delay & budget** tab on `/risk` (`apps/web/src/components/delay-budget.tsx`) with direct links from every Project Risk Radar card, CAPEX overrun bar chart, editable what-if & scenario-weight inputs, Baseline vs Risk vs Mitigated comparison table, and equipment-shock CAPEX breakdown on `/scenarios`.
- **Research & calibration pipelines (`data/`):** reproducible public downloaders for BE + neighbour grid/market/congestion/gas/weather/EU TED tenders (`download_belgium_neighbors_grid_data.py`), 7-year ERA5 + 9 documented historical extreme-weather grid-impact events (`download_historical_weather_grid_impacts.py`, `historical_weather_grid_events_summary.csv`), and 5-year grid-impact commodities & EUR material index (`download_grid_commodities_data.py`, `grid_commodities_summary.csv`), plus team alignment reference (`docs/CONCEPT_AND_ALIGNMENT.md`).

## Social Media & Community Pulse (`social-pulse-v1`) (2026-12-09)

- **`social-pulse-v1` (`apps/api/app/risk/social.py`):** tracks unverified community and institutional social chatter (`SourceDocument.category == "social"`, e.g. Reddit `r/<community>` and institutional X accounts — zero personal usernames) per tracked Elia Group project with a 0–100 recency-weighted velocity index (30-day half-life, 1.5× weight on `opposition`, `permit_legal`, `sabotage_physical`, `cyber_hybrid`). Strictly separated from `scoring-v2` (`corroborates = false`; never modifies verified `risk_index` or event confirmation).
- **What-if bridge to Wave 1:** when opposition or permitting chatter is active/surging around a project, proposes an optional what-if stress test (`+6 mo` / `+9 mo` permit appeal delay) opening **Delay & budget** without treating unverified social posts as fact.
- **API & UI:** `GET /v1/risk/social-pulse?days=90`, compact unverified `social_pulse` attached to each project in `GET /v1/risk/radar`, new **Social pulse** tab on `/risk` (KPIs, honest connector status for Reddit/X/Meta, per-project community pulse cards, and the 5 TSO social-media grid-impact channels), plus unit/API test coverage in `tests/test_risk.py`.
- **Data centres layer** (`GET /v1/reference/data-centres`, `osm-data-centres-v1`): sites tagged `telecom=data_center` / `building=data_center` (with construction/planned prefixes) in OpenStreetMap over a box around BE, NL, LU, DE, FR and GB, ODbL with attribution. `/v1/internal/data-centres` takes the weekly snapshot from Overpass with the whole function time (`/v1/internal/refresh` also tries when it has room); country only where mapped; the map reads the stored snapshot. PeeringDB is not used (no redistribution). OSM rarely has MW, so none is invented.
- **Data centres snapshot from GitHub Actions** (`.github/workflows/data-centres.yml`): Overpass mirrors refuse or error for Vercel's IPs, so the snapshot is taken by `python -m app.reference.data_centres` in Actions (every 6 h with `--if-due`, on push and on demand) and written to the database via the `GRIDEYE_DATABASE_URL` secret. The curated fallback stays until a snapshot succeeds.

## Daily threat brief (2026-12-09)

- `GET /v1/risk/threat-brief?hours=48&lang=en|nl|fr` (`threat-brief-v1`) and page `/threat-brief`: bottom line, Stay alert / Calm, five analyst sections, what happened / what it means / what to do per item, sources with confirmed/reported/unconfirmed, km from Elia HQ and 50Hertz HQ, map, copy-as-text for messaging.
- GDELT answers Vercel with HTTP 429, so the security queries were empty. `.github/workflows/gdelt-pull.yml` runs `python -m app.ingestion.gdelt_job` (hourly 9-11 Dec, then every 3 h) and adds five brief queries (direct action, hybrid, geopolitics, Middle East travel, Brussels/Berlin protests). Needs repo secret `GRIDEYE_DATABASE_URL` (already used by the scenario library).

## Mobile layout (2026-12-09)

- Phones (< 768 px): side navigation becomes a drawer from a menu button in the top bar; the drawer also holds the time window, geography, role and sign-out. Search and notifications stay in the top bar.
- Global Intelligence Map and Infrastructure map: map on top (about 60 % of the screen), filters, layers and the event list below; the selected-item panel opens as a bottom sheet.
- Map hover cards (`map-hover.ts`): on touch screens a tap opens the same card; pan, zoom or a tap on empty map closes it.
- Full chat: the chat list and memory are a drawer; the AI Research page uses a conversation picker. Scenario Builder scrolls to the result card when a run finishes below the xl breakpoint and hides the global chat bar on phones (it has its own composer).
- Global CSS: grid children can shrink, wide tables scroll inside their card, tab bars scroll sideways, fields are 16 px on touch screens so iOS does not zoom.
- Verified at 390 x 844: every page in the nav fits the screen width (was 1087 px). Desktop layout unchanged.

## Largest generators, large consumers, layer fallbacks (2026-12-09)

- **Largest generators (≥ 1 GW)**: every WRI plant of 1 GW or more, ringed in its fuel colour, independent of the fuel filter.
- **Large consumers** (`GET /v1/reference/large-consumers`, `large-sites-v1`): 14 publicly known energy-intensive sites in Belgium with sector, operator, why they are listed and a company link. Site-level demand is not published (Elia does not publish directly connected users), so no MW is shown; the aggregate is about 27 TWh for large industry on the Elia grid (Synergrid 2015). Locations approximate.
- **Data centres fallback**: until the first OpenStreetMap snapshot exists, the layer shows four well-known Belgian data centres from the same curated list, labelled *Curated public ref.*, so it is never empty.
- Hover cards cover the new layers; Overpass failures now name what each instance answered.

## Case tracking (2026-12-09)

- `/v1/cases` (list, auto-attach by keyword), `/v1/cases/{id}` (timeline), `POST /v1/cases`, `PATCH /v1/cases/{id}`, `POST /v1/cases/{id}/events`; page `/cases` ("Case Tracking"), and "Open case" on every threat-brief item. Migration 0008 adds `security_cases` and `security_case_events`. Four starter watch cases (Ventilus, Boucle du Hainaut, attacks on grid assets in Germany, drones near Belgian energy sites) are created on first view.

## Demonstration forecast (2026-12-09)

- `GET /v1/risk/demo-forecast?days=7` and page `/demonstrations` ("Demonstration Forecast"): per-day strip and agenda near Elia HQ and 50Hertz HQ. Berlin from the police assembly list (JSON export, HTML table fallback; snapshot every 6 h from `/v1/internal/refresh` or `/v1/internal/berlin-assemblies`), Brussels from news announcements with dates (EN/NL/FR/DE date parsing).

## Risk forecast, forecast-v1 (2026-12-09)

- `GET /v1/risk/forecast` and page `/forecast` ("Risk Forecast"): 1-7 day forecasts of protest events, violent incidents (GDELT, news-reported) and daily mean/peak load (Energy-Charts) for Belgium, Germany and 20 km around Elia HQ and 50Hertz HQ, with a calibrated P10-P90 band, drivers per day (EU summit, announced strike, holiday) and the backtest next to every number.
- Built in GitHub Actions (`risk-forecast.yml`, daily 04:40 UTC): data 2022-01 to yesterday, cached; result in `market_ingest_runs` source `risk-forecast`. No schema change.
- First real rolling-origin backtest (24 months, 23 monthly refits, run 291 on 9 Dec 2026): load MAPE 2.4 % (BE and DE) vs 4.2 % for same-weekday-last-week; protest and violence MAE 22-29 % below the naive baseline and 5-11 % below the 28-day mean (German protests: no better than the 28-day mean); P10-P90 bands hit 78-81 %. The "above normal" flag has skill for load only, so the page hides it for event targets.
- Measured links: weather adds the most to load skill (30 % to 41 % vs the best baseline); EU summit days bring 2.4x the protest events near Elia HQ (43 days); Belgium +133 MW and Germany +667 MW per 1 °C colder.

## Event alerts, likelihood, routing and incident reports (2026-12-09)

- `GET /v1/risk/event-alerts?days=7&demo=true` and page `/event-alerts` ("Event Alerts"): every upcoming event relevant for Elia (Berlin/Dresden police lists, Brussels news, activist announcements such as Code Rouge) with likelihood 0-100 (`likelihood-v1`, every factor shown, not calibrated), credibility, confirmation label, relevance 0-3 and severity 0-3 kept separate.
- Routing (`routing-v1`): 70+ = automated message to executives and automated call to security operations, control centre, site team and police liaison; below 70 = email. Actions depend on the time left (within 24 h: police, patrols, people on site, secure the substation, switching plan). `POST /v1/risk/event-alerts/{id}/dispatch` logs deliveries as simulated (sandbox); `GET /v1/risk/event-alerts/outbox` lists them. No live call or email adapter exists.
- `GET /v1/risk/event-alerts/{id}/report?team=all|security|grid_ops|finance|management`: worst case = nearest 220-380 kV substation out (zero flow) on `dcflow-gridkit-v1`; load and consumption, affected substations and lines, re-runs with next-hour and next-day wind/solar from Open-Meteo at the site, mitigation, costs (`event-cost-v1`, company vs societal kept apart), map points and lines, and a rule-built Markdown report paper (download or print from the page).
- Two synthetic scenario demonstrations (Antwerp port blockade within 24 h, Lubmin rumour in 5 days) show both routes; they carry `data_origin = synthetic` and can be hidden.

## Focus on the event-to-report workflow (2026-12-09)

- The web app now follows one workflow: signals (Daily Threat Brief, Demonstration Forecast, Risk Forecast, Signals Feed, Global Intelligence Map) -> Event Alerts (likelihood, grid impact, team reports, routing) -> Scenario Builder / Infrastructure / Live Grid -> Case Tracking and Alert Bot -> Notifications and Reports.
- Home is rebuilt as the workflow page: six steps, threat-brief status, upcoming events by likelihood, open cases and the routing outbox.
- Removed pages: Companies & Partners, Strategy Profile, AI Research, Strategic Scenarios, Market Simulation, Regulatory & Policy, Projects & Portfolio, Innovation & Technology, Organizational Knowledge, Meetings & Calendar, Team & Resources, Project Risk Radar, plus the components only they used. Links to them became plain text; AI citations that point to them render as text.
- The API is unchanged: the noise filter, AI assistant tools, seed and tests still use the company, knowledge, meeting and finance packages.

## Weather and grid hazards, channels and pop-up (2026-12-09)

- `risk/hazards.py` (`grid-hazards-v1`): rule-based icing table (temperature band x humidity x wind + precipitation) plus storm gusts, wildfire weather, heat sag and neighbouring-blackout cascade per Elia Group region, from the Open-Meteo 72 h forecast and ENTSO-E forced outages. Each hazard at 25 % or more joins `/v1/risk/event-alerts` as an event, is simulated as the nearest line out, and gets hazard-specific actions. The page shows the tables and which failure causes are covered, simulated or only proposed (lightning, flooding, geomagnetic).
- `routing-v2`: phone call, WhatsApp or email by likelihood, severity and time left (sandbox only).
- Pop-up (`components/alert-popup.tsx`): a new event with likelihood 70+ (or severity 2+ within 24 h) opens a card that runs its grid scenario and proposes the first actions and the channel; dismissals are remembered per browser.
- A synthetic icing demonstration (Ardennes, -2.5 °C, RH 97 %, 11 m/s, freezing rain) shows the chain when the real forecast is calm.

## All of Europe (2026-12-23)

- The Live Grid Map shows the grid of all of Europe (`grid-layers-v4`): about 7,700 lines, 4,300 stations, 40 HVDC links, 1,400 plants and 180 planned projects, with a new "Europe" view next to "Central Europe". Outside Central Europe the routes are indicative and the line ratings are not given.
- Outages: generation units of the other European bidding zones (ENTSO-E A80) get their place from the plant layer. Transmission outages stay on Belgium and its borders, because only Elia publishes the station places. Great Britain is not on the ENTSO-E platform.
- Events: P3 grid incidents, security threats and extreme weather in Europe are on the map as grey context. Alerts, priorities and the event list still rank by the relevance for Elia. The gazetteer has every European country and about 85 more cities and grid sites; two GDELT queries cover the outlets of northern and southern Europe (run `/v1/internal/bootstrap` once to add them).
- Weather: about 65 more points, strong warnings only (70 % or more), never a pop-up.
- Scenarios stay on the calibrated grid model (BE, DE, NL, LU, FR, CH, AT, CZ, western PL and DK). A request for a place outside it now gets a clear answer. A load flow elsewhere needs a separate regional grid with its own fleet, load and frequency data.

## Less database traffic (2026-12-24)

- The free database plan sends at most 5 GB a month. The map and the event list now reload every 5 minutes (was 1 minute), and the pages, the noise filter and the tidy step read only the columns and the rows they use.
- All visitors of one organization and role share one copy of the map and of the event list (`ui/shared.py`). The rows are read again only when a fingerprint of the data changes, so new data shows at the next reload. The copy is in the memory of each server process and never holds the scenarios of a person.
- A new article is compared with the stored ones inside the database, which then sends one row and not all of them (4.9 to 0.12 MB per new article with 3,000 events, measured locally). The full tidy and retrain pass runs every 12 hours; in between each new item is still matched, typed and scored when it comes in.
