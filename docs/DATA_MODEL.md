# Data model

One PostgreSQL schema (`apps/api/app/core/models.py`, migration `0001_unified_intelligence_schema`). Every business table carries `org_id` for tenant isolation; tables that hold internal information carry `sensitivity` (+ optional `allowed_departments`) for record-level access; most carry `data_origin`.

## Tables by domain

| Domain | Tables | Notes |
|---|---|---|
| Organization & access | `organizations`, `roles`, `permissions`, `role_permissions`, `employees`, `auth_sessions`, `audit_logs` | Employees have `department`, `allowed_role_keys`, `clearance`, `expertise[]`. Sessions store a SHA-256 of the token and the active role. |
| Market entities | `companies`, `contacts`, `company_relationships`, `investments` | `companies.org_relationship` (self, supplier, partner, customer, competitor, watch, none), aliases, technologies, TRL + evidence, generated full-text `search`. |
| Infrastructure & portfolio | `assets`, `projects`, `project_companies` | Assets have `bus`, GeoJSON `geometry`, capacity, voltage. `project_companies` holds supplier scope, contract value, on-time delivery %, lead time. |
| Intelligence | `sources`, `ingestion_runs`, `source_documents`, `events`, `claims`, `event_companies`, `event_impacts` | Documents: canonical URL, content hash (unique per org), MinHash `shingles`, `origin_document_id`, `is_independent`, trust tier. Events: status, scores, geo precision, legal stage, deadline, amounts, scoring JSON, implications JSON. |
| Organizational memory | `meetings`, `meeting_participants`, `meeting_notes`, `internal_documents`, `knowledge_entries`, `knowledge_requests`, `follow_up_tasks` | Notes are `pending_review` until the author confirms. Knowledge entries record `source_type` (meeting_note, knowledge_request, document) and `source_id`. |
| Strategy | `opportunities`, `scenarios`, `scenario_results` | Results store engine, engine version and an inputs hash. |
| Alerts | `alerts`, `notifications`, `notification_deliveries`, `user_preferences` | `alerts` unique on (event, priority). Deliveries per channel with `status` (delivered, simulated, failed) and `mode` (live, sandbox). |
| Personal workspace | `watchlists`, `watchlist_items`, `reports`, `briefings`, `research_conversations`, `research_messages` | Messages persist citations, tool calls and suggestions. |

| Grid outages | `grid_outages` | Shared public data, no `org_id`. One row per ENTSO-E outage time series (`<document mRID>:<series mRID>`), latest revision only (an older revision never overwrites a newer one). `kind` generation (A77/A80) or transmission (A78), `outage_type` planned (A53) / forced (A54), `status` active / cancelled / withdrawn, nominal MW, available-capacity blocks in `periods`, reason. For transmission, `zone` → `zone_to` is the direction affected. Pruned 35 days after the outage ends. |
| Public market data | `market_series`, `market_observations`, `market_ingest_runs` | Shared reference data with no `org_id`, kept on demo reset. One row per upstream series (e.g. `be.solar`, `de.price.day_ahead`) with source, attribution and the licence text the source sends, stored verbatim. Observations are keyed by (series, timestamp) and upserted, so re-fetching is idempotent. |

The power-plant layer is a bundled file, not a table: `app/reference/power_plants.json` holds 1,031 plants of 50 MW or more in BE, DE and 10 neighbouring countries, from the WRI Global Power Plant Database v1.3.0 (CC BY 4.0, data to 2021). It is rebuilt with `scripts/build_power_plants.py`. Owners are matched to the tenant's companies by whole-word name or alias when the layer is read.

`vector(1024)` columns exist on `source_documents` and `knowledge_entries` for semantic retrieval once an embedding provider is configured; current search uses Postgres full text (`websearch_to_tsquery`) plus `ILIKE`.

## Live and reference sources

| Source | Adapter | What it provides | Terms |
|---|---|---|---|
| Energy-Charts (Fraunhofer ISE) | `market/energy_charts.py` | BE and DE (DE-LU bidding zone): generation by fuel, load, net cross-border trade, day-ahead price. Republished ENTSO-E Transparency data. | Each payload's licence text is stored and shown with the chart. |
| GDELT DOC 2.0 | `GdeltAdapter` (`adapter = "gdelt"`) | English headlines about grid, interconnector and TSO topics, with each outlet's domain as its publisher. Trust tier 3. | Free and open; cite the GDELT Project. The article belongs to its outlet, so only headline and link are stored. |
| RSS feeds | `RssAdapter` | Trade press (pv magazine, offshoreWIND.biz, Energy Storage News, Clean Energy Wire) | Headlines and summaries, linked back to the source |
| ENTSO-E Transparency Platform (REST API) | `market/entsoe.py` | Planned and forced outages of generation units in BE, NL, FR and DE-LU (A80, A77) and of transmission on Belgium's borders with NL, FR, DE (Amprion) and GB (A78), from 1 day back to 30 days ahead, every 3 hours. Needs `ENTSOE_API_TOKEN`; without it nothing is fetched or shown. | Attribution to ENTSO-E under the platform's terms. |
| WRI Global Power Plant Database | bundled file | Plant name, fuel, capacity, owner, location | CC BY 4.0 |

Live data is refreshed by the daily cron (`/v1/internal/ingest`, secret-protected), by admins (Settings → Sources, the market panel's refresh button), or by `GET /v1/internal/refresh`. That endpoint takes no input and runs at most once an hour.

**Market KPIs** (each shown with its definition): the 24 h mean day-ahead price, price range and mean load cover the latest 24 h of stored data. Renewable share = wind + solar + hydro + biomass + geothermal over total generation, with storage excluded. Net imports = mean net cross-border position, with imports positive. Derived upstream series (residual load, renewable shares) are not stored, and null values are gaps, never zero.

## Data origin labels

| Value | Meaning | Shown as |
|---|---|---|
| `live` | Retrieved from a live external source | green *live* |
| `synthetic` | Fictional demo data (companies, employees, notes, projects, network, replayed news) | dashed *synthetic* |
| `public_reference` | Real, publicly known organization used only as context; no non-public data | dashed *public ref.* |
| `user` | Entered by the organization: created by a signed-in user, or taken from its strategy brief (`strategy/profile.py`) | dashed *org. input* |

## Evidence status (`scoring-v1`)

Rules, first match wins (`intel/scoring.py::evidence`):

| Status | Rule |
|---|---|
| superseded | A newer event replaces it |
| disputed | At least one denying claim and at least one asserting or hedged claim |
| confirmed | An independent primary source reports it: tier-1 source in an official category (company newsroom, TSO, regulator, EU institution) or the subject company itself |
| corroborated | Two or more independent publishers |
| unverified | Otherwise (single non-primary publisher) |

Syndicated copies (MinHash similarity ≥ 0.55 to an earlier document) are stored but `is_independent = false`; they never count toward corroboration. Several documents from the same publisher count once.

**Confidence** (0.05–0.98): base by best independent tier (tier 1 = 0.75, tier 2 = 0.50, tier 3 = 0.30), +0.1 per additional independent publisher (max +0.2), −0.25 if disputed, −0.15 if most claims are hedged ("reportedly", "in talks", "could").

## Scores

All scores are stored with a factor-by-factor explanation in `events.scoring` and shown in the event viewer.

**Severity (1–5)** = base by type + modifiers, capped at 5.

| Type | Base | | Type | Base |
|---|---|---|---|---|
| grid_incident | 4 | | capital_markets | 2 |
| acquisition | 3 | | investment, contract_award, partnership, project_milestone, technology, market_entry, supply_disruption | 2 |
| regulatory | 3 | | leadership, general | 1 |

Modifiers: +1 regulatory requirement in force; +1 amount ≥ EUR 500 m or capacity ≥ 1,000 MW; +1 affects an organization project or asset.

**Relevance (0–100)** = sum, capped at 100:

| Factor | Points |
|---|---|
| Companies involved | partner/supplier 30, competitor/target 25, watch 20, peer 15; +10 if internal knowledge exists; max 35 |
| Geography | home market (BE, DE) 25; neighbouring/interconnected market 15; North/Baltic Sea 15; other 5 |
| Event type importance to a TSO | regulatory/incident/supply disruption 15, acquisition 12, investment 10, others 8, leadership 3 |
| Exposure | 25 if linked to an organization project or asset |
| Priority technology | 5 (HVDC, offshore wind, storage, GETs, cables, transformers, interconnectors, substations) |

**Urgency**: *immediate* for incidents/supply disruptions that affect our projects; *high* if severity ≥ 4 or a deadline within 14 days; *low* for leadership/general; otherwise *normal*.

**Priority**

| Priority | Rule | Escalation after |
|---|---|---|
| P0 critical | severity ≥ 4, relevance ≥ 70 and urgency high/immediate | 30 min |
| P1 material | (severity ≥ 3 and relevance ≥ 55) or relevance ≥ 80 | 240 min |
| P2 relevant | relevance ≥ 35 | — |
| P3 general | otherwise | — |

Alerts are raised for P0 and P1. Unverified or disputed events alert with an **UNVERIFIED** label.

## Legal stages

`draft_proposal` (not law), `consultation` (open for responses), `adopted` (agreed, may not yet apply), `in_force` (legal requirement). Detection avoids future tense (e.g. "will enter into force" is not `in_force`).

## IPO and capital-market activity index

`IPO_INDEX_WEIGHTS` in `apps/api/app/dashboards/service.py`:

```
index = Σ weight(status) over capital_markets events in the dashboard window
weight: confirmed 1.0 · corroborated 0.8 · unverified 0.4 · disputed 0.2 · superseded 0.0
```

It is a count of capital-market events (IPOs, listings, green bonds, share offerings, capital increases) discounted by evidence strength. Change the weights in that constant; the KPI definition shown in the UI states the current weights.

## KPI definitions (by workspace)

Every KPI tile shows its unit and this definition on hover. Window = the global time filter.

**Market Intelligence & Partnerships** — Top market opportunities (open opportunities scored ≥ 60) · Unique market events (deduplicated events) · Events relevant to Elia (relevance ≥ 50) · High-priority events (P0/P1) · Verified events (confirmed or corroborated) · Partner updates (events involving partners/suppliers) · New partner candidates (partnership/supplier/pilot opportunities) · Pending follow-ups (your open tasks).

**Strategy, M&A & Finance** — Investment opportunities & signals (investment, M&A, capital-market events) · Announced capital (sum of disclosed amounts, excl. disputed; not deduplicated across deal stages) · Competitor strategic moves · Strategic targets (acquisition/partnership opportunities) · Investment portfolio value (approved CAPEX, synthetic) · CAPEX pipeline (pipeline/screening investments) · Portfolio IRR (CAPEX-weighted expected project IRR from records) · Scenario NPV (`finance-v1`) · IPO & capital-market activity index (above).

**Grid Engineering, Procurement & Operations** — Peak load, generation, average line headroom (ATC proxy), losses (indicative), curtailment: all from the synthetic model, one representative day at 15-min resolution, *not* operational data · Projects at risk · On-time delivery (mean across supply contracts) · Procurement spend (contracted) · Supplier risk signals · Potentially affected projects.

**Regulatory & Policy** — New publications · High-impact developments (severity ≥ 4 or relevance ≥ 60) · Open consultations · Potentially affected projects (coarse country screen) · Upcoming deadlines · Source traceability (% of regulatory events with a stored source).

**Executive & Project Management** — Critical alerts (open/escalated P0) · Strategic developments (P0/P1) · Active projects · Projects at risk (high/critical risk or > 30 days late) · Portfolio value · Decisions pending (upcoming committee meetings + unacknowledged alerts) · Milestone completion · Schedule/budget variance.

**Innovation & Technology** — Emerging technologies identified · Start-ups discovered · Companies requiring investigation (TRL < 8 or unverified claims) · Technologies matching internal challenges · Significant breakthroughs (technology events, severity ≥ 3) · Verified commercial deployments · Active technology evaluations · Potential pilot opportunities.

## Opportunity scores

`opportunities.score` (0–100) is set in the seed with a rationale (`drivers`, `uncertainties`) shown next to it. Production scoring should be strategic fit × evidence strength × timing; it is not generated by the LLM.

## Versioned rule sets

| Name | Where | Purpose |
|---|---|---|
| `scoring-v1` | `intel/scoring.py` | evidence, severity, relevance, urgency, priority |
| `rules-v1` | `intel/implications.py`, `knowledge/extract.py`, `briefings/service.py` | role implications, note extraction, briefs |
| `finance-v1` | `finance/engine.py` | NPV, IRR, payback, sensitivity |
| `dcpf-synthetic-v1` | `engineering/dcpf.py` | network scenarios |
| `grideye-extractive-v1` | `ai/assistant.py` | offline answer composer |
| `noise-v1` | `ml/noise.py` | news noise classifier: features, weak labels, threshold, guardrails |
| `pypsa-zonal-v1` / `news-rules-v1` | `apps/sim` | zonal market model and news-to-scenario rules |
| `grid-carbon-v1` | `market/grid.py` | live carbon intensity: IPCC AR5 lifecycle factors, one-step import adjustment, partial-hour rule |
| `dept-insights-v1` | `dashboards/insights.py` | department AI view: events ranked by relevance, the department's focus types, priority and its partner/supplier/competitor companies; "so what" and "next step" are stored role implications; counts against the previous window |
| `outages-v1` | `market/outages.py` | out of service now = nominal minus available block at that moment, summed per zone; forced = A54, planned = A53 |
| `grid-projects-v1` | `reference/grid_projects.py` | public reference list of planned Belgian grid projects; events counted when title or summary names the project (90 days) |
| `validation-v1` | `market/validation.py` | cross-source agreement (Elia vs ENTSO-E load, wind, solar; verified < 5 %, conflict > 15 % mean difference over 48 h), freshness per feed, physical ranges, duplicate outages/documents; stored as `market_ingest_runs` source `validation`, shown on Live Grid, dashboard tiles and via the assistant tool `get_data_validation` |
| `strategy-profile-v1` | `strategy/profile.py` | competitors, partnership pillars, M&A segments and their keyword/company matching |
| `cost-v1` | `procurement/cost_model.py` | raw material to equipment price: bill of materials per product, should-cost, scarcity margin, metal and index price clauses, ECM pass-through estimator |
| `forecast-v1` | `procurement/forecast.py` | deterministic material price fans (joint bootstrap, fixed seed, zero drift), equipment price bands via cost-v1, lead-time paths, backlog cover, rolling backtest |
| `scenario-v1` | `procurement/scenarios.py` | tender and timeline scenarios (lead-time factor, tender markup, re-tender, project delay, material views), demo projects, order-by formula |
| `procure-rules-v1` | `procurement/decision.py` | STOCK / LOCK / BUY / WATCH per project item from cost of buying now vs waiting; stock location; supplier proxy ranking |


## Procurement cost model (`cost-v1`)

Stateless; no tables. `C = sum_i q_i (1+loss_i) p_i / FX + E p_el + conversion`; `P_Elia = C (1 + m0 + kappa max(0, LT/LT0 - 1))`, transport excluded (logistics model). Conductor metal from physics: `n A rho k_lay / 1000` t/km (Cu 8.96, Al 2.70, Pb 11.34, steel 7.85 g/cm3, k_lay 1.02). Elasticity of price to a material = its share of cost. Bills of materials, conversion costs, m0 and kappa are engineering assumptions (`data_origin = assumption`) to be calibrated on awards. Metal prices: IMF monthly averages of LME prices via FRED CSV (`live`), else a dated Pink Sheet snapshot (`public_reference`); EUR/USD from the ECB. GOES, XLPE, oil, paper, SF6 have no free price and stay `assumption`. A result is `live` only if at least one material price was fetched on this run, otherwise `synthetic`. Default lead time = today's quoted lead time where public (transformer 30 months, 525 kV cable 42, GIS 27). Calibration (2026-12, market research PDF): transformer conversion 3.26 MEUR and kappa 0.215 reproduce ACER UIC 2026 (6.43 MEUR, 400/220 kV) and +77 % since 2019; HVDC cable conversion 254 kEUR/cable-km gives 70 % of Prysmian's 2023 Lot2 award at 2023 prices. `benchmark_check` compares model supply prices with ACER installed costs (supply share 25-50 % for land cable, 20-45 % OHL, 80-100 % transformers). API: `GET /v1/procurement/materials|products|should-cost/{key}`, `POST /v1/procurement/should-cost/{key}/sensitivity`, `POST /v1/procurement/metal-clause`, `GET /v1/procurement/benchmarks`.

## Procurement forecast, scenarios and decisions (`forecast-v1`, `scenario-v1`, `procure-rules-v1`)

Stateless; no tables. Spec: https://claude.ai/artifact/UX9XdvevdvKpGJPQ6js5jY

- **Prices.** `ln p_k,t+h = ln p_k,t + sum e_j`, `e_j` = whole historical months of log returns (2010 onwards, demeaned) drawn jointly with a fixed seed, so correlation between metals and EUR/USD is kept and the same inputs always give the same fan. Short term = 1, 3, 6 months; long term = 12, 24, 36. Views (`{"copper": 20}`) ramp linearly in logs over 12 months and are labelled as the caller's. Materials without free history (steel, GOES, XLPE, oil, paper, SF6) are held at the cost-v1 snapshot with no band. History: FRED (IMF) and ECB monthly, else `procurement/data/price_history.csv` if present, else no forecast (`status = no_history`). Backtest: rolling origin over 5 years, P10–P90 coverage (target 0.80) and P50 MAPE against the naive forecast.
- **Equipment.** Sampled paths are priced through `cost_model.should_cost` → P10/P25/P50/P90 per product and horizon.
- **Supply chain.** Lead time moves from today's quoted level towards the normal level at a scenario relief rate (relief 6, base 2, tight −3 months per year; assumptions); the cost-v1 scarcity term turns it into a price. Backlog cover = backlog / annualised segment sales (Prysmian 17 / (0.882 × 4) ≈ 4.8 years; user report).
- **Scenarios.** Dials: lead-time factor, tender markup (award / should-cost), extra tender months, project delay, material views. Presets base, tight_market, project_delay, failed_tender, copper_spike are assumptions. No probabilities: optional weights come from the caller and are reported as such.
- **Timeline.** `T_order-by = T_need − LT − T_tender (9) − T_transport (2) − buffer (3)` months, with the planner's base lead time.
- **Decision.** `C_now = P_now q (1 + h hold/12) + S q hold + late D`; `C_wait` the same with the expected price at the order-by date and arrival under the scenario. LOCK if order-by ≤ 3 months away or passed; STOCK if `C_now < 0.95 C_wait`; BUY if `P_now ≤ P25` at the order-by date; else WATCH. Per item: majority across scenarios (ties → the more protective decision), `robust` when all agree. h default 7.2 %/yr (proxy, user report). Demo projects (Ventilus, Boucle du Hainaut, Princess Elisabeth HVAC, a 150 kV data-centre connection), quantities, need dates, hubs, storage and delay costs are illustrative assumptions until the team supplies them. Suppliers: proxy rank from `procurement/data/suppliers.csv` (evidence level, Elia Group link, framework).
- API: `GET /v1/procurement/forecast/materials?horizon=&backtest=`, `GET /v1/procurement/forecast/products/{key}`, `GET /v1/procurement/forecast/supply-chain`, `GET /v1/procurement/scenarios`, `POST /v1/procurement/plan`.

## Live grid series

`market_series` / `market_observations` also hold, without schema changes: `{cc}.flow.{neighbour}` (category `flow`, group = neighbour code, MW, positive = import into `cc`) from Energy-Charts `cbpf` for BE, NL, DE and FR, and `gb.*` series from Elexon FUELINST (`source = elexon-bmrs`, hourly means; `gb.flow.*` sums the interconnectors per neighbour). Observations older than 35 days are pruned on each ingest.

## Noise filter and simulation tables

| Table | Purpose |
|---|---|
| `events.noise_score`, `is_noise`, `noise_explanation` | P(noise) from `noise-v1`, the decision (guardrails applied) and the words behind it |
| `event_feedback` | One relevant / noise label per person per event; strongest training signal |
| `ml_models` | Trained model per organization and key (`noise`): sparse weights, threshold, model card (labels, holdout metrics, top features) |
| `sim_runs` | One PyPSA run: model version, runner, period, inputs (zones, links, fleet calibration, cost calibration, assumptions, sources), status |
| `sim_scenarios` | Per scenario: kind (base / standard / news), triggering event and rule, changes, summary KPIs, hourly prices, dispatch, flows, unserved load |

Simulation KPIs: *average price* = load-weighted mean of the zone's hourly marginal price (EUR/MWh, model output); *system cost* = optimizer objective incl. unserved energy at 3,000 EUR/MWh (M EUR); *CO2* = coal 0.95, gas 0.37, oil 0.75 t/MWh × modelled output (kt); *carbon intensity* = hourly CO2 / generation (gCO2/kWh); *unserved energy* = load the model could not serve (MWh); *congested hours* = hours with flow ≥ 99% of capacity.
