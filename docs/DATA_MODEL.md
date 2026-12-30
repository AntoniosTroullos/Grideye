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
| ENTSO-E Transparency Platform (REST API) | `market/entsoe.py` | Planned and forced outages of generation units in BE, NL, FR and DE-LU (A80, A77) and of transmission on Belgium's borders with NL, FR, DE (Amprion) and GB (A78), from 1 day back to 30 days ahead, every 3 hours. The other European bidding zones have A80 for the next days only (`europe-v2`); Great Britain does not publish there. Needs `ENTSOE_API_TOKEN`; without it nothing is fetched or shown. | Attribution to ENTSO-E under the platform's terms. |
| WRI Global Power Plant Database | bundled file | Plant name, fuel, capacity, owner, location | CC BY 4.0 |

Live data is paused on Vercel since 2026-12-28 (see `docs/PROGRESS.md`). When it is on, it is refreshed by an external scheduler (`/v1/internal/ingest`, secret-protected), by admins (Settings → Sources, the market panel's refresh button), or by `GET /v1/internal/refresh`. That endpoint takes no input and runs at most once an hour.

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
| `scoring-v4` | `intel/scoring.py` | evidence, severity, relevance, urgency, priority. v2 (2026-12-06): documents from `social` sources never count as independent publishers, so social posts alone stay *unverified* |. v3 (2026-12-06): risk event types `security_threat` (severity 4), `extreme_weather` (3), `permit_decision` (3) and `publication` (1, reports and studies). v4 (2026-12-24): GridEye serves every European grid operator, so all European countries have the same geographic relevance and every transmission system operator counts as a peer
| `rules-v1` | `intel/implications.py`, `knowledge/extract.py`, `briefings/service.py` | role implications, note extraction, briefs |
| `finance-v1` / `finance-v2` | `finance/engine.py` | NPV, IRR, payback, sensitivity; v2 adds CAPEX equipment-shock breakdown (`capex_breakdown_m_eur`), optional `disruption_cost_m_eur` and multi-scenario comparison (`POST /v1/scenarios/compare`) |
| `delay-v1` / `delay-cost-v1` | `risk/delay.py`, `finance/engine.py` | rule-based signal-to-delay screening (`delay-v1`: permit ladder + risk-radar categories -> base/stressed/severe months & equipment shock bounds with reasons) chained into deterministic Baseline vs Risk vs Mitigated CAPEX/NPV/BCR and explicit user-weight expected exposure (`delay-cost-v1`, never LLM probabilities) |
| `dcpf-synthetic-v1` | `engineering/dcpf.py` | network scenarios |
| `grideye-extractive-v1` | `ai/assistant.py` | offline answer composer |
| `noise-v2` | `ml/noise.py` | news noise classifier: features, weak labels, threshold, guardrails. v2: the weak labels count every country of `geo.EUROPE` as European geography, also when the headline names only a city |
| `europe-v2` | `intel/geo.py::EUROPE`, `ui/events.py::EUROPE_CONTEXT`, `risk/hazards.py::EUROPE_POINTS`, `market/entsoe.py::EUROPE_ZONES` | the web map covers all of Europe. P3 grid incidents, security threats and extreme weather in Europe are on the map as context (grey), and nowhere else as active events. The rules of `grid-hazards-v1` are the same for every country: a forecast is a pop-up from 70 % on, with first actions. Generation outages (A80, next 3 days) of 45 more bidding zones; an outage keeps the country, so a unit in Northern Ireland (zone IE-SEM) has no place. v2 (2026-12-24): no country or operator ranks above another (see `scoring-v4`), and the map draws all grids in one style |
| `grid-layers-v4` | `apps/web/public/grid`, `apps/web/scripts/build_europe_grid.py` | grid of Europe on the web map, static reference data. Central Europe: PyPSA-Eur OSM network. The rest (`src: gridkit`): 220-750 kV lines, stations and HVDC links of the GridKit extract of the ENTSO-E map (2022, CC BY 4.0), indicative routes, no MVA; stations are named by the nearest GeoNames town (CC BY 4.0); plants of 100 MW and more from powerplantmatching (CC BY 4.0). Not in the data: Belarus, Russia, Turkey, Cyprus |
| `pypsa-zonal-v1` / `news-rules-v1` | `apps/sim` | zonal market model and news-to-scenario rules |
| `grid-carbon-v1` | `market/grid.py` | live carbon intensity: IPCC AR5 lifecycle factors, one-step import adjustment, partial-hour rule |
| `dept-insights-v1` | `dashboards/insights.py` | department AI view: events ranked by relevance, the department's focus types, priority and its partner/supplier/competitor companies; "so what" and "next step" are stored role implications; counts against the previous window |
| `outages-v1` | `market/outages.py` | out of service now = nominal minus available block at that moment, summed per zone; forced = A54, planned = A53 |
| `signal-quality-v1` | `intel/quality.py`, `ml/noise.py::score` | newsroom titles cleaned (date taken from the clutter); hidden with a stated reason, never deleted: synthetic replay items (unless `SHOW_SYNTHETIC_EVENTS=true`), aggregator-only items naming no energy/grid term, newsroom section pages; duplicate stories merged (headline Jaccard >= 0.6, or >= 0.3 plus a shared distinctive name and figure, within 7 days; TED notices never merged), weaker event marked superseded by the stronger; source reliability 0-100 = tier 40 + 7-day fetch success 25 + share kept 20 + share corroborated 15, grades A/B/C/D |
| `global-map-v1` | `intel/geo.py`, `intel/quality.py::relocate`, `GET /v1/map/layers` | worldwide gazetteer (~100 countries, ~180 cities, 10 states/islands at `region` precision); words that are also common words or other places are left out; a city in a country the text never names, after another named country, is context and not the place; recent live events with no or country/region location are re-located on every quality pass, only ever to a more precise place; the map returns live events only (synthetic unless `SHOW_SYNTHETIC_EVENTS=true`, superseded never), newest first, with place, time, lead independent source and source count, plus `unlocated_events` |
| `grid-projects-v1` | `reference/grid_projects.py` | public reference list of planned Elia Group grid projects (Belgium and 50Hertz); events counted when title or summary names the project (90 days) |
| `osm-data-centres-v1` | `reference/data_centres.py` | data centres tagged in OpenStreetMap (ODbL) over a Central-Western Europe box (BE, NL, LU, DE, FR, GB and borders) via Overpass; weekly snapshot (`/v1/internal/data-centres` or `/v1/internal/refresh`) stored as a `market_ingest_runs` row (`source = osm-data-centres`); "existing" means mapped as existing, not verified operational; MW only where mapped |
| `large-sites-v1` | `reference/large_sites.py` | curated public reference of large energy-intensive sites in Belgium (refineries, crackers, steel, zinc, chlor-alkali, LNG) and well-known data centres; approximate locations, no site demand (not published); the data centres are the fallback while no OSM snapshot exists |
| `validation-v1` | `market/validation.py` | cross-source agreement (Elia vs ENTSO-E load, wind, solar; verified < 5 %, conflict > 15 % mean difference over 48 h), freshness per feed, physical ranges, duplicate outages/documents; stored as `market_ingest_runs` source `validation`, shown on Live Grid, dashboard tiles and via the assistant tool `get_data_validation` |
| `strategy-profile-v1` | `strategy/profile.py` | competitors, partnership pillars, M&A segments and their keyword/company matching |
| `risk-taxonomy-v1` | `risk/taxonomy.py` | multilingual (EN/NL/FR/DE) risk categories (permits and courts, opposition, environment, sabotage/theft, cyber/hybrid, weather, contractors, cost/schedule) with weights 1-5, and the permit ladder (public inquiry, granted, appeal filed, appeal rejected, suspended, annulled), separate from regulatory legal stages |
| `risk-radar-v1` | `risk/radar.py` | project risk index 0-100 = 100(1 - exp(-W/8)); W = sum over signals of (category weight + permit-stage bonus) x evidence weight (confirmed 1, corroborated 0.8, unverified 0.4, disputed 0.2) x recency (half-life 60 d), plus an undecayed standing term for the latest permit stage (suspended 4, annulled 5, appeal 2) x its evidence weight. Not a probability. Threat list: security-tagged items with nearest project and substation |
| `dcflow-gridkit-v1` | `risk/simulate.py` | baseline vs risk DC load flow on the GridKit 220-380 kV model: plants at typical fuel availability (changed by conditions), demand = national generation (live load for BE/DE/NL/FR when stored) allocated to substations by `load-allocation-v1`, disruptions: line/substation/plant outage, line derate, distributed generation trip checked against the 3,000 MW reference incident; islanded load = unserved MW x hours, valued at the official VoLL where one exists (BE EUR 16,033/MWh, Commission Decision (EU) 2022/639); optional `availability` ({fuel: factor}) overrides the fuel availability, e.g. wind/solar from a weather forecast; results list islanded substations and the net load of lost substations |
| `load-allocation-v1` | `infra/load_allocation.py` | estimated load per substation: a country total (live where stored) is allocated to onshore GridKit substations (lowest voltage level per site); data centres with a mapped MW figure first (MW x 0.5 utilisation x 1.36 PUE), the rest 40% by population and 60% by population^1.15 (economic-activity proxy for NUTS3 GDP, urban scaling) over each substation's catchment (nearest substation in the same country). Population: GeoNames cities1000 (CC BY 4.0, `infra/data/population_points.json`, rebuilt by `scripts/build_population_points.py`). Always sums to the total; `data_origin = model` |
| `zonal-map-v1` | `risk/zonal.py` | node-level disruption to zonal PyPSA changes; what cannot be represented is refused or stated in `mapping_note` |
| `scenario-builder-v1` | `risk/builder.py` | event exposure (assets within a radius, what-if proposals by risk category; exposure is not failure) and rule-based plain-language to scenario parameters, each with its reason |
| `scenario-spec-v2` | `scenarios/spec.py` | the one contract for the 7 scenario types (outage, large_load, price_policy, project_delay, winter_stress, solar_surplus, asset_economics): inputs only, `why` per field, `spec_hash` over the physics inputs (title, why, event left out) |
| `scenario-drafter-v1` | `scenarios/drafter.py` | Claude (tool use, inputs only, external text in `<untrusted_data>`) drafts 3 specs per event or request and edits a spec from a chat follow-up; every draft is validated against the spec and dropped if invalid; rules draft when no key is set |
| `scenario-engine-v1` | `scenarios/engine.py` | result card per spec: PyPSA run of the same spec first (confirmed / precomputed), else instant engines (DC load flow, `surrogate-v1`, `merit-order-rule-v1`); every output has unit, definition and engine, null when no engine produced it |
| `merit-order-rule-v1` | `scenarios/engine.py` | price shock without a surrogate: price change = (CO2 - 75 EUR/t) x 0.37 t/MWh + (gas factor - 1) x 57.25 EUR/MWh, assuming gas sets the price in every hour (an upper bound) |
| `elia-cost-v2` | `scenarios/costs.py` | cost for Elia (v2 adds connection capex = ACER median GIS substation per new large-load site, and for price shocks grid-loss purchases = BE price change x 500 GWh/yr, Elia's 26-70 kV loss purchases, costed per year): redispatch = MW above typical rating on newly overloaded lines x hours x EUR 101/MWh (German 2025 congestion management average, until a Belgian figure is sourced) + unserved MWh x VoLL; reinforcement capex = straight-line km x ACER unit cost per km (one-off, never added to operating cost); tariff effect = annuity(capex, 7.2%, 40 y) / annual Belgian offtake |
| `actions-v1` | `scenarios/actions.py` | up to 3 ranked actions per scenario card (what, owning Elia team, horizon, why, euros at stake). Rules fire on engine outputs (unserved MWh, new overloads, generation trip above the reference incident, reinforcement / connection capex, grid-loss cost, legal stage) plus the triggering event's type (security, weather). Euros are copied from the `elia-cost-v2` breakdown, never estimated. Evidence gate: an unverified or disputed event puts "verify first" at rank 1 and marks the rest conditional. Sorted by horizon, then euros |
| `threat-brief-v1` | `risk/threat_brief.py` | daily threat brief: five analyst sections (far-left/direct action, state/hybrid, Ventilus/Boucle du Hainaut/data centres, war/geopolitics, Middle East travellers) chosen by multilingual rules; severity 0-3 (ENTSO-E scale shape: 1 context, 2 regional security threat or stopped permit, 3 attack on energy infrastructure or within 50 km of an Elia Group site; unconfirmed capped at 2); label confirmed/reported/unconfirmed from evidence status; km from Elia HQ and 50Hertz HQ; status Stay alert / Calm; quiet sections say so |
| `threat-brief-v2` | `risk/threat_brief.py` | v1 plus: Elia Group region per item (`BE` Belgium/Elia, `50HZ` 50Hertz control area = Berlin, Brandenburg, Hamburg, Mecklenburg-Vorpommern, Saxony, Saxony-Anhalt, Thuringia, `OTHER`) from the place (country + approximate box) or place names; `?region=` filter; nearest site also checks approximate public 50Hertz locations (control centre Neuenhagen, Lubmin, Bentwisch, Wolmirstedt, Hamburg, Leipzig); what-it-means / what-to-do / evidence / labels translated to NL and FR |
| `cases-v1` | `risk/cases.py` | security case tracking: status open/monitoring/escalated/closed (closing needs a reason), severity 0-3 (brief scale), assessment, indicators watching/seen/cleared, timeline of attached public events (with evidence label) and every human change; events attach automatically when all words of one case keyword appear in the headline or summary (reason stored); four starter watch cases from public reporting. Tables `security_cases`, `security_case_events` (migration 0008) |
| `demo-forecast-v1` | `risk/demo_forecast.py` | 7-day demonstration agenda: Berlin police assembly list (snapshot every 6 h in `market_ingest_runs` source `berlin-assemblies`, every snapshot kept, no organiser stored, label confirmed = officially notified) plus Brussels protests/strikes announced in public news with a date in the window (news evidence label). Relevance 0-3 screening score: +1 energy/climate topic, +1 near an office (postcode or quarter), +1 blockade/direct-action group or national action; only >0 listed; Dresden assembly overview (50Hertz area, source `dresden-assemblies`, same 6 h snapshots) joins as city Dresden |
| `event-alerts-v1` | `risk/event_alerts.py` | upcoming events for Elia (demo-forecast agenda, activist announcements such as Code Rouge with a date, two labelled synthetic scenario demonstrations) with five separate measures: likelihood, credibility, confirmation label, relevance 0-3, severity 0-3 (tactic and distance to the nearest 220-380 kV substation of the GridKit model); worst-case grid impact = that substation out on `dcflow-gridkit-v1`, re-run with Open-Meteo next-hour / next-day wind and solar capacity factors; affected substations and lines, load, mitigation; report per team (security, grid_ops, finance, management) and a Markdown report paper built by rules |
| `likelihood-v1` | `risk/event_alerts.py` | 1-99 points: source (official list 55, group's own announcement 45, news reported 35, unconfirmed 20) + corroboration (2 sources +10, 3+ +15) + track record of blockade/direct action +15 + mobilisation (3+ related items in 14 days) +10 + timing (<=24 h +10, <=3 d +5, >7 d -5) - disputed 20. Not calibrated (no resolved outcomes yet); 70+ = strong signals |
| `routing-v2` | `risk/event_alerts.py` | replaces routing-v1. Likelihood >= 70: WhatsApp to executives, phone call to operational parties when under 24 h to act (WhatsApp otherwise); below 70: email, except WhatsApp to operational parties when severity >= 2 and under 6 h to act. Actions by time left (<=24 h deploy, 1-3 d prepare, 3-7 d verify, later watch); hazard events get hazard-specific actions. Sandbox only: deliveries are logged as simulated in `market_ingest_runs` source `event-alert-outbox` |
| `grid-hazards-v1` | `risk/hazards.py` | rule-based line hazards per Elia Group region (7 BE, 7 50Hertz) from the Open-Meteo 72 h hourly forecast. Icing: base % by temperature (0..-1: 10, -1..-3: 30, -3..-5: 50, < -5: 35) x humidity (>=95 %: 1.5, 85-95: 1.2, 75-85: 0.8, < 75: off) x wind (>=10 m/s: 1.3, 5-10: 1.1) + 15 with precipitation, on only at <= 0 °C and RH >= 75 %. Storm gusts 20/25/30 m/s -> 30/55/80 %; wildfire weather T >= 28, RH <= 30, wind >= 6; heat 32/35 °C -> 25/45 %; cascade = forced ENTSO-E transmission outages touching BE/DE (+20 each) + blackout news next door (+25 each). >= 25 % becomes an event (likelihood = the hazard %), simulated as the nearest modelled line out |
| `event-cost-v1` | `risk/event_alerts.py` | company cost = security deployment (guards EUR 45/h, patrol vehicle EUR 65/h, technician EUR 90/h, staffing by horizon and tier) + redispatch if the substation is lost (MW above typical ratings x hours x EUR 120/MWh); societal cost = value of lost load from `dcflow-gridkit-v1`. All rates are planning assumptions; company and societal costs are never added; nothing is multiplied by the uncalibrated likelihood |
| `bot-v1` | `alerts/brief_bot.py` | alert bot for analysts: only employees who subscribe themselves (`user_preferences.topics` holds `bot:threat-brief` and `bot-lang:en|nl|fr`, default en) receive messages. Daily brief once a day from 06:00 UTC (calm day with nothing new = one line); alert once per item (7-day dedup) for severity 3, or 2 when confirmed/reported. Follow-ups in NL/FR/EN: N / details N, case N (opens a cases-v1 case), relevant N / noise N (writes `event_feedback`), brief, help. Every message is a `notifications` row (kinds bot_brief, bot_alert, bot_reply, bot_user; own messages and replies are stored read and kept out of the inbox); Teams delivery is `simulated` in sandbox |
| `forecast-v1` | `forecast/model.py`, `forecast/job.py` (GitHub Actions `risk-forecast.yml`) | 1-7 day forecasts per area (Belgium, Germany, 20 km around Elia HQ and 50Hertz HQ) of protest events (GDELT CAMEO 14), violent incidents (CAMEO 18-20) and daily mean/peak load (Energy-Charts, BE/DE). Gradient-boosted trees (scikit-learn HistGradientBoosting, seed 42), one direct model per target with horizon as input, P10/P90 by quantile loss, 'above normal' classifier (above the 80th percentile of the last 90 days). Inputs: calendar and own lags; weather (Open-Meteo); other event kinds and news volume; EU summits and announced Belgian strikes (`forecast/calendar.py`, `calendar-v1`). Rolling-origin backtest over the last 24 months (monthly refits) vs same-weekday-last-week and 28-day-mean baselines; each input group's added skill is reported. Stored as `market_ingest_runs` source `risk-forecast` (`detail[0]` = full result); `GET /v1/risk/forecast` reads it. data_origin `model`. Caveat: backtest uses observed weather for the target day |
| `zonal-map-v2` | `scenarios/zonal.py` | spec -> zonal PyPSA changes: `zone_load_add`, `co2_price`, `fuel_cost`, `load`, `renewables`, `link_capacity`, `plant_outage`; outages reuse `zonal-map-v1` |
| `scenario-library-v1` | `scenarios/library.py`, `apps/sim/grideye_sim/library.py` | nightly library: curated scenarios for the top 3 types + Claude/rules drafts from recent events + a seeded training design, validated against `scenario-spec-v2`, translated by `zonal-map-v2`, solved in `pypsa-zonal-v1` over the latest observed week; per entry the differences vs base normalised to 168 h; `lookup` scales energy, cost and CO2 to the spec's duration (x duration / 168 h, except generation trips that carry their own hours) |
| `surrogate-v1` | `scenarios/surrogate.py` | gradient-boosted depth-3 trees (numpy) per output, trained on the solved library; inputs = Belgian corridor factors, other corridors, extra load per zone (% of base-week load), CO2, gas factor, wind, solar, BE/FR nuclear availability, Belgian offshore wind reaching the grid (coastal substation outages) and MW of other Belgian plants out; 5-fold holdout MAE and naive MAE in the card; refuses (None) outside the training range, beyond the most simultaneous changes seen, or far from every training run |
| `event-type-v1` | `scenarios/classify.py` | multinomial logistic regression on hashed word n-grams and character 4-grams over hand-written seed headlines (EN/NL/FR/DE) for the 7 types; 5-fold accuracy in the card; below p = 0.35 the engine's rules decide |
| `unit-costs-v1` | `reference/unit_costs.py` | ACER UIC 2023 indicators (MEUR/km by voltage and circuits, average and median, sample size) and DEA/PyPSA technology-data per-MW costs; read from search extracts (PDF not opened), ACER's 2026 update likely higher |
| `presets-2030-v1` | `reference/presets_2030.py` | national 2030 targets as a labelled proxy for TYNDP 2024 NT+ (`verified` per value); Distributed Energy and Global Ambition not loaded |
| `land-v1` | `reference/land.py` | Natura 2000 (inside / nearest within 10 km) and CORINE 2018 class at a point, live from EEA map services; `inside = None` when unreachable |
| `siting-v1` | `risk/radar.py` | corridor screen: per waypoint, located risk signals within the radius (no recency decay), same 0-100 shape; Natura 2000 and flood layers not connected yet |
| `social-pulse-v1` | `risk/social.py` | unverified community & institutional social chatter pulse per tracked project: 0-100 = 100(1 - exp(-S/6)) over `SourceDocument(category="social")` with 30 d recency half-life and 1.5x weight on opposition/permit/sabotage/cyber tags; `corroborates = false` (`scoring-v2`), zero personal usernames, optional what-if delay stress prompt (`GET /v1/risk/social-pulse`) |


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

## Scenario library (`scenario_library_runs`, `scenario_library`)

`scenario_library_runs`: one nightly build (status queued -> running -> solved -> success, base week period, `base` = base-case summary, average load per zone and price calibration, `surrogate` = the trained surrogate-v1, `surrogate_card` = holdout errors). `scenario_library`: one row per scenario: `spec` and `spec_hash`, `origin` (standard, event, sample), `drafted_by` (rules, claude, design), `org_id`/`event_id` when drafted from an organization's event (listing is filtered by organization; lookups by hash are physics only), `changes` and `mapping_note`, `features` (surrogate inputs), `inputs_used` (data layers and series behind the run), `result.targets` (weekly differences vs base). `data_origin = model`.

## Saved scenarios (`what_ifs`)

One row per scenario run from the scenario engine: `spec` (scenario-spec-v2), `spec_hash`, `result` (the card), `badge` (estimate, precomputed, confirmed), `parent_id` (a follow-up is a child), `message` (the chat text that made it), `drafted_by` (claude, rules, user), `sim_request_id` (its PyPSA confirmation), `shared_department`. Readable by its author, and by the author's department once shared. `data_origin = model`.
