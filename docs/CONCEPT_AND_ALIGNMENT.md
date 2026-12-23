# GRIDEYE — Concept, Vision & Project Alignment

> **Web pages since 2026-12-23.** The web app has six pages: Live Grid Map, Signals, Events, Scenarios, Settings and Logs (see [ARCHITECTURE.md](./ARCHITECTURE.md), "Web app"). The older page paths in this document (for example `/risk`, `/live-grid`, `/companies`) are no longer in the web app. The API endpoints behind them are unchanged, and the old pages are in the git history.

_Companion document to [PRODUCT_SPEC.md](./PRODUCT_SPEC.md), [ARCHITECTURE.md](./ARCHITECTURE.md), [DATA_MODEL.md](./DATA_MODEL.md), [DEMO_SCRIPT.md](./DEMO_SCRIPT.md), [DEVELOPMENT_PLAN.md](./DEVELOPMENT_PLAN.md), and [PROGRESS.md](./PROGRESS.md)._
_Aligned with `main` through PR #11 (`dace761`: Map hover cards & OSM data centres), Wave 1 (`delay-v1`, `delay-cost-v1`, `finance-v2`), `social-pulse-v1`, and research data pipelines on `https://github.com/AntoniosTroullos/Grideye`._

This document translates our hackathon concept draft for the **Elia Group Grid Infrastructure AI Hackathon** (UltraHack, 9–11 Dec 2026, Brussels) into a shared team reference aligned directly with the live `Grideye` codebase, its non-negotiable engineering rules ([CLAUDE.md](../CLAUDE.md)), our datasets and reasoning design, each team member's deliverables, and our contribution workflow.

---

## 1. The Idea in Brief

### The Problem
Energy infrastructure operators (TSOs such as Elia Group) operate in rapidly shifting markets and physical/security environments where the intelligence needed for strategic, engineering, procurement, regulatory, and investment decisions is fragmented across:
- Public news, multilingual local/trade press, and power-market telemetry
- Regulatory publications, EU/national consultations, and permit/court proceedings
- Company announcements, supplier health, M&A moves, and physical/cyber/hybrid security threats near assets
- Internal documents, CRM/project records, meeting notes, and institutional employee knowledge

Employees spend disproportionate time searching, validating, and connecting these signals. Emerging risks are spotted late, institutional knowledge stays trapped in people's heads, and capital/infrastructure decisions are slower and less resilient than they should be.

### Our Solution
**GRIDEYE** is an AI-native **market, security-risk, and organizational intelligence platform** that continuously monitors global and European developments and connects them with an organization's internal knowledge, grid assets, construction projects, partners, suppliers, and strategic interests. It transforms fragmented external and internal signals into **verified, role-personalized, source-cited, and access-controlled intelligence** — anchored around two tightly linked workflows:
1. **Security Risk Intelligence & Project Risk Radar (`/risk` + Scenario Lab):** Turning public signals (multilingual news, permit/court activity, physical/cyber threats, social listening) into per-project risk indices, proximity exposure, instant 220–380 kV DC load-flow disruption simulations, PyPSA market confirmations, and economic impact assessments.
2. **Market & Organizational Intelligence (`/market`, `/companies`, `/meetings`, `/knowledge`, `/research`):** Turning supplier, M&A, regulatory, and technology signals into verified events, P0–P3 alerts, AI-cited briefings, and human-confirmed organizational memory across all six Elia departments.

### Core Objectives
1. **Gather and analyze publicly available information** (multilingual news, official regulatory/TSO feeds, social communities, live grid & power-market series, outages, weather, congestion, gas, and EU tenders).
2. **Identify emerging external risks** (permits & courts, local opposition, environmental constraints, sabotage/theft, cyber/hybrid threats, extreme weather, contractor/supply-chain disruption, M&A/change-of-control, and cost/schedule shocks).
3. **Connect those risks to grid assets, construction projects, and future infrastructure planning** (Elia Group's Belgian & 50Hertz corridors; tracked projects — Princess Elisabeth Island, Ventilus incl. Gezelle substation, Boucle du Hainaut, Nautilus, TritonLink, and SuedOstLink; plus the real 220–380 kV GridKit topology and corridor siting).
4. **Strengthen risk assessments** through evidence verification (`scoring-v2`), cross-source validation (`validation-v1`), deterministic physics/market/financial modeling, and human-confirmed organizational memory.
5. **Improve future grid investment decisions** with scenario comparisons, delay and CAPEX/disruption exposure modeling, and transparent cost-benefit trade-offs.

### How It Works
GRIDEYE bridges two information environments through a hybrid **deterministic + AI intelligence engine**:
- **External Environment:** Authorized public feeds, regulatory bodies, market/grid APIs, security/permit news, and institutional social channels → deduplicated, noise-filtered, evidence-scored, risk-categorized, geo-located, and linked to companies, substations, corridors, and projects.
- **Internal Environment:** Organizational memory built from internal documents, project/supplier contracts, meeting notes, colleague expertise, and employee-to-employee knowledge requests — always gated by server-side RBAC and human confirmation.

---

## 2. Core Capabilities → Current Codebase Alignment (`origin/main`)

| Concept Capability | What Exists Today in `code/Grideye` (`origin/main`) | Code / Route Location |
|---|---|---|
| **Security Risk Intelligence & Project Risk Radar** | Multilingual (`EN/NL/FR/DE`) 8-category risk taxonomy + permit ladder (`risk-taxonomy-v1`), per-project 0–100 Risk Radar (`risk-radar-v1`) covering Ventilus/Gezelle, Boucle du Hainaut, Princess Elisabeth Island, Nautilus, TritonLink, and SuedOstLink; threats near substations/projects; corridor siting screen (`siting-v1`); social listening (`reddit` adapter; `x_api`/Meta gated until licensed; social never corroborates in `scoring-v2`) + unverified Community Social Pulse (`social-pulse-v1`, `GET /v1/risk/social-pulse`, 5 TSO social-impact channels, optional what-if delay stress prompt). | `apps/api/app/risk/`, `app/routers/risk.py`; `/risk` |
| **Scenario Lab (Event → Grid → Market Impact)** | Event proximity exposure (`GET /v1/risk/exposure`), plain-language scenario parser (`scenario-builder-v1`), instant (~0.3 s) baseline vs. risk 220–380 kV DC load flow (`dcflow-gridkit-v1`) with impact map, inverter-trip check vs. 3,000 MW reference incident, Belgian VoLL valuation (€16,033/MWh, EU 2022/639), plus async PyPSA zonal confirmation (`zonal-map-v1`, `sim_requests` migration `0005`, `.github/workflows/risk-requests.yml`). | `apps/api/app/risk/builder.py`, `simulate.py`, `zonal.py`, `apps/sim/grideye_sim/requests.py`; `/risk` (Scenario lab tab) |
| **Global Market Intelligence** | Live RSS, GDELT (general, strategy, BE, security, project-permits in EN/NL/FR/DE), EU DG Energy, ACER, national regulator/TSO press feeds, EU TED tenders, MinHash syndication detection, event clustering, `noise-v1` ML filter, `scoring-v2`, MapLibre maps with honest geo-precision. | `apps/api/app/ingestion/`, `app/intel/`, `app/ml/noise.py`; `/market`, `/events/[id]`, `/map` |
| **Critical Early Warning** | Idempotent P0–P3 alert engine with routing reasons (department, executive P0, watchlist followers, upcoming meeting participants, exposed project owners), UNVERIFIED labels on unconfirmed rumours, escalation timers, and sandboxed multi-channel delivery (in-app, email, SMS, push). | `apps/api/app/alerts/engine.py`; `/alerts` |
| **Company & Partner Intelligence** | Dynamic profiles uniting external timeline, relationship graph, exposed projects & contract metrics, access-controlled internal knowledge, knowledge-gap detection, strategy-pillar matching (`strategy-profile-v1`), and partner/supplier discovery. | `apps/api/app/strategy/`, `app/routers/`; `/companies/[id]`, `/strategy` |
| **Organizational Memory** | Post-meeting note submission → structured extraction → mandatory employee review/edit → confirmation into `KnowledgeEntry` + follow-up tasks; AI-proposed or manual colleague knowledge requests with answerer confirmation and follower notifications. | `apps/api/app/knowledge/`; `/meetings`, `/knowledge`, `/team` |
| **Personalized Intelligence** | Six department workspaces with role-specific KPIs, AI department briefing (`dept-insights-v1`), personalized daily brief, live department signals, and a persistent context-aware chat bar lifting into a full assistant view with 23 permission-gated tools. | `apps/api/app/briefings/`, `app/dashboards/`, `app/ai/`; `/`, `/research` |
| **Delay & CAPEX Budget Impact (Wave 1)** | Signal-to-delay screening (`delay-v1`) turning live Risk Radar permit stages & categories into base/stressed/severe schedule-slip months & equipment shocks, chained into deterministic Baseline vs. Risk vs. Mitigated CAPEX/NPV/BCR (`delay-cost-v1`, `finance-v2`), explicit user-weight expected exposure, and multi-scenario compare (`POST /v1/scenarios/compare`). | `apps/api/app/risk/delay.py`, `app/finance/engine.py`; `/risk` (Delay & budget tab), `/scenarios` |
| **Social Media & Community Pulse** | Unverified community & institutional chatter velocity index (`social-pulse-v1`, 0–100, 30-day half-life, Reddit `r/<community>`, institutional X, zero personal usernames), strict non-corroboration wall (`scoring-v2`), and optional what-if delay stress prompt into Wave 1. | `apps/api/app/risk/social.py`; `/risk` (Social pulse tab) |
| **Strategic Decision Intelligence** | Deterministic financial scenario engine (`finance-v1` / `finance-v2`: NPV, IRR, payback, CAPEX breakdown, delay cost, sensitivity, multi-scenario compare), citation-enforced AI research reports, and competitive/M&A tracking. | `apps/api/app/finance/engine.py`; `/scenarios`, `/reports`, `/strategy` |
| **Energy Infrastructure Intelligence** | Live European grid view (`grid-carbon-v1`, Elia Open Data, Energy-Charts, Elexon, ENTSO-E outages, Open-Meteo, JAO Core congestion, ENTSOG gas, Fluvius DER, `validation-v1`), real 220–380 kV GridKit topology with DC-PTDF & N-1 LODF screening (`ptdf-gridkit-v1`), OpenStreetMap data centres (`osm-data-centres-v1`) + map hover cards with source badges, 10-bus 15-min synthetic network (`dcpf-synthetic-v1`), and daily PyPSA zonal market dispatch (`pypsa-zonal-v1` + `news-rules-v1`). | `apps/api/app/market/`, `app/infra/`, `app/reference/data_centres.py`, `apps/sim/`; `/live-grid`, `/infrastructure`, `/simulation` |

---

## 3. Hackathon MVP Workflow → Verified Demo Alignment

The 5-step conceptual MVP story maps directly onto our verified **14-step main demo** (tested against the API in `apps/api/tests/test_demo_flow.py` and documented in [DEMO_SCRIPT.md](./DEMO_SCRIPT.md)), complemented by the **6-step Live Data Tour** and the new **Project Risk Radar & Scenario Lab** workflow:

| Workflow Track | Steps & What It Proves |
|---|---|
| **Track A — Organizational & Market Intelligence (14-step Demo)** | 1. **Replay Stage 2 → Stage 3:** Rumour (*"Helion Energy in talks to acquire Voltaris Cables"*) triggers an **UNVERIFIED P0 alert** to Pieter → official primary release upgrades to **confirmed** while rejecting syndicated copies.<br>2. **Company Profile (`/companies/[voltaris]`):** Relationship graph, contract exposure, previous internal notes, and flagged **Knowledge Gaps**.<br>3. **AI Research:** 23 permission-gated tools return strictly cited analysis (`[E]`, `[K]`, `[P]`, `[M]`), separating facts from reasoning.<br>4. **Human-Confirmed Memory:** Pieter sends a colleague request to Lukas Weber; Lukas answers (*"Clause 14.2 …"*) and clicks **Confirm & store** (same confirmation gate for `/meetings`).<br>5. **Immediate Reuse + RBAC:** Profile updates and closes the gap; Marc (Executive, cleared) sees it in notifications & daily brief while Amélie (lower clearance) stays blocked at SQL level. |
| **Track B — Security Risk Intelligence & Scenario Lab (`/risk`)** | 1. **Project Risk Radar:** Live 0–100 risk index, permit ladder stage, and multilingual signals for Ventilus/Gezelle, Boucle du Hainaut, Princess Elisabeth Island, Nautilus, TritonLink, and SuedOstLink.<br>2. **Threats & Corridor Siting:** Security/sabotage/cyber threats matched to nearest substations/projects; candidate corridor risk screening.<br>3. **Event → Scenario Lab:** Pick a live risk event → inspect exposed assets → parse plain-language disruption → instant 220–380 kV DC load-flow baseline vs. risk comparison + impact map + Belgian VoLL (€16,033/MWh) → queued PyPSA zonal confirmation.<br>4. **Next (Our Team Contribution):** Delay & cost-of-delay models (`delay-v1`, `delay-cost-v1`), cost of disruption, CAPEX overrun breakdown, alternative scenario comparison, and executive decision step. |
| **Track C — Live Grid & Market Proof (Live Data Tour L1–L6)** | Live Grid 48 h scrubber + Elia Open Data cross-check (`validation-v1`) → PyPSA news-driven dispatch → `noise-v1` filter with feedback → EU DG Energy official regulatory feed → Strategy Profile pillar matching. |

---

## 4. Non-Negotiable Alignment Guardrails (Draft vs. Repo Rules)

To keep pitches, new PRs, and modeling work consistent with [CLAUDE.md](../CLAUDE.md), [PRODUCT_SPEC.md](./PRODUCT_SPEC.md), and `origin/main`:

| Topic in Concept Draft | Alignment Rule in `code/Grideye` |
|---|---|
| **"Reuse components of `energy-investment-platform`"** | `Grideye` is an **independent repository** (`github.com/AntoniosTroullos/Grideye`, deployed on separate Vercel projects `grideye-web` / `grideye-api` + Neon Postgres). We reuse architectural patterns (BFF cookie proxy, FastAPI + Next.js, infrastructure/finance modeling concepts), **never** modifying `energy-investment-platform`. |
| **"Risk probabilities (if available?) → Expected financial exposure"** | **No LLM arithmetic and no invented probabilities.** `risk-radar-v1` explicitly states *"the index is a weighted signal score, not a probability."* All financial calculations (`NPV`, `IRR`, `delay-cost-v1`, `VoLL`, `expected exposure`) must run in deterministic Python (`apps/api/app/finance/` or `apps/api/app/risk/`). Any probability/weight used for expected exposure must be an **explicit user-entered scenario weight** or a **documented empirical base rate** — never fabricated by an LLM. |
| **Real vs. Synthetic / Model Data** | Every record and KPI carries `data_origin` (`live`, `synthetic`, `public_reference`, `user`, `model`). Never present synthetic demo companies/projects, `dcpf-synthetic-v1`, `ptdf-gridkit-v1`, `dcflow-gridkit-v1`, or `pypsa-zonal-v1` outputs as real Elia operational measurements. |
| **Verification, Social Listening & Legal Stages** | Evidence status comes strictly from `scoring-v2` (`confirmed`, `corroborated`, `unverified`, `disputed`, `superseded`). Syndicated copies (`is_independent = false`) and `social` sources never corroborate. Keep regulatory legal stages (`draft_proposal` ≠ `consultation` ≠ `adopted` ≠ `in_force`) separate from project permit stages (`public inquiry` → `granted` → `appeal filed` → `appeal rejected` → `suspended` → `annulled`). |
| **Access Control & Prompt Safety** | RBAC (`Principal.require`) and record-level clearance/department filters (`record_filter`) run in SQL **before** data reaches the AI layer. External text is wrapped in `<untrusted_data>` and never alters permissions or tool access. |
| **Human Confirmation & Safe Alerts** | No meeting extraction or colleague answer becomes `KnowledgeEntry` without human confirmation. External notifications remain sandboxed unless `NOTIFICATION_MODE=live`. GRIDEYE never replaces operational emergency or SCADA/grid-control systems. |
| **Versioned Rule Sets & Schema Discipline** | Any new or changed scoring/model logic must carry a version tag (e.g. `delay-v1`, `delay-cost-v1`, `finance-v2`), return factor-by-factor reasons/exclusions, and update `docs/DATA_MODEL.md` and `docs/PROGRESS.md`. Any DB schema change requires an Alembic migration passing `alembic check`. |

---

## 5. Roles, Workspaces & KPI Alignment

All six role groups from the concept draft are implemented as dedicated workspaces (`password: grideye-demo`):

| Role Group (Draft) | Demo Persona & Clearance | KPIs Implemented (`DATA_MODEL.md` / `dashboards/service.py`) | Alignment Notes & Remaining Polish |
|---|---|---|---|
| **1. Market Intelligence, Business Development & Partnerships** | `sophie.laurent@grideye.demo` (`confidential`) | Top market opportunities (≥ 60), Unique market events, Events relevant to Elia (≥ 50), High-priority events (P0/P1), Verified events, Partner updates, New partner candidates, Pending follow-ups. | Aligned + live `dept-insights-v1` view and `/strategy` partner pillars. |
| **2. Corporate Strategy, M&A, Investment & Finance** | `pieter.claes@grideye.demo` (`confidential`) | Investment opportunities & signals, Announced capital, Competitor strategic moves, Strategic targets, Investment portfolio value, CAPEX pipeline, Portfolio IRR, Scenario NPV (`finance-v1`), IPO & capital-market activity index (`IPO_INDEX_WEIGHTS`). | Aligned. Extend with `delay-cost-v1`, CAPEX breakdown, cost-of-disruption, and explicit-weight expected exposure (see §8.2). |
| **3. Grid Planning, Engineering, Supply Chain & Procurement** | `lukas.weber@grideye.demo` (`confidential`) | *Engineering:* 15-min `dcpf-synthetic-v1` load/generation/ATC headroom/losses/curtailment + real 220–380 kV `ptdf-gridkit-v1` & `dcflow-gridkit-v1` + live Elia/ENTSO-E/Open-Meteo/JAO/outage signals. *Supply Chain:* Projects at risk, On-time delivery %, Procurement spend, Supplier risk signals, Potentially affected projects. | Strong foundation. Draft mentions **hover plant power output** (WRI layer on `/map` & `/infrastructure`), **AI supplier alternatives + pricing** (`discover_partners` exists; add structured unit-price shock inputs), and **Project Delay Scenario** (`delay-v1` + `finance-v1`). |
| **4. Regulatory Affairs & Public Policy** | `amelie.dubois@grideye.demo` (`internal`) | New publications, High-impact developments, Open consultations, Potentially affected projects, Upcoming deadlines, Source traceability (%) + live EU DG Energy / ACER / CREG / VREG / CWaPE / Brugel feeds + permit ladder (`risk-taxonomy-v1`). | Well aligned. Next: connect court/permit-council sources and enrich Compliance & Actions Timeline UI. |
| **5. Executive & Project Management** | `marc.vermeulen@grideye.demo` (`restricted`) | Critical alerts (P0), Strategic developments (P0/P1), Active projects, Projects at risk, Portfolio value, Decisions pending (upcoming meetings + unacked alerts), Milestone completion, Schedule/budget variance + Project Risk Radar & AI executive briefing. | Fully aligned across Home, `/risk`, `/projects`, `/meetings`, and `/alerts`. Next: wire Project Risk Radar summary into Executive daily brief & map. |
| **6. Innovation & Technology** | `nora.hendriks@grideye.demo` (`internal`) | Emerging technologies identified, Start-ups discovered, Companies requiring investigation (TRL < 8 or unverified), Technologies matching internal challenges, Significant breakthroughs, Verified commercial deployments, Active evaluations, Pilot opportunities. | Fully aligned on `/innovation` and Innovation workspace. |

---

## 6. Feature Status: Built vs. Partial vs. Stretch (`?` Items)

| Draft Feature | Status | Where It Lives / Gap Analysis |
|---|---|---|
| **Dashboard Map** (partners grid, connections, rival tracking, company profile) | **Built** | `/map` (geo-precision events, clustered P0 pins, companies, relationships, 1,031 WRI plants), `/infrastructure` (real 220–380 kV GridKit grid, Elia/50Hertz layers, tracked projects, TYNDP), `/live-grid` (live cross-border flows & carbon), `/risk` (impact map + corridor siting). *Next:* integrate risk-radar overlays into main `/map`. |
| **Daily Brief** (role- & user-personalized developments, actions, partner updates) | **Built** | Home dashboard (`briefings/service.py` + `dept-insights-v1`) + `generate_daily_brief` AI tool. *Next:* include top Project Risk Radar shifts in the daily brief. |
| **Critical Alert / Notification** (in-app + email/SMS/push) | **Built (sandboxed external)** | `/alerts` + top-bar critical badge + P0/P1 escalation; email/SMS/push recorded as `simulated` unless `NOTIFICATION_MODE=live`. |
| **AI Chat** (role-gated tools) | **Built** | Bottom persistent chat bar lifting into full workspace (`/research`) with **23 permission-gated tools**, SSE streaming, citation validation, memory panel, offline extractive provider + optional Anthropic Claude (`ANTHROPIC_API_KEY`). Voice button is visual-only. |
| **Interactive News Viewer** | **Built** | `/market` (filterable feed + `noise-v1` hidden-noise toggle & thumbs-up/down retraining) and `/events/[id]` (sources, syndicated copies, claims, score breakdown, exposure, role implications, knowledge gaps). |
| **Team & Resources Management** | **Built** | `/team` (colleague directory & expertise) and `/knowledge` (incoming/outgoing knowledge requests & follow-ups). |
| **`(?)` Calendar Link** (in-meeting prompts, transcript/summary, key events) | **Partial / Stretch** | `/meetings` supports schedules, upcoming-decision KPIs, and post-meeting note → extraction → confirmation. Live Outlook/Google Calendar OAuth sync & real-time in-meeting transcription remain **post-MVP stretch**. |
| **`(?)` Document Creation & Sharing** (interactive team pages) | **Built (Markdown reports)** | `/reports` & `/reports/[id]` + `create_report` AI tool support cited reports, sharing, and audit logging. |
| **`(?)` Dedicated Page for Metrics & Market Values** | **Built** | `/live-grid`, `/simulation`, `/infrastructure` (Data tab), `/scenarios`, `/risk`, and `/strategy`. |

---

## 7. Datasets, Models & Reasoning Design ("Designing Their Thinking")

### 7.1 Dataset Inventory

| Layer | Sources & Status | Used For |
|---|---|---|
| **Live Grid & Power Markets** | **Energy-Charts / ENTSO-E** (BE, DE-LU, NL, FR load, fuel mix, day-ahead price, cross-border flows), **Elia Open Data** (`ods002`, `ods086`, `ods210`, `ods134/162`, `ods192`), **Elexon BMRS** (GB FUELINST), **ENTSO-E Transparency Outages** (A77/A78/A80 — needs `ENTSOE_API_TOKEN`), **Open-Meteo** (weather + 100 m wind + solar), **JAO Core** (net positions & shadow prices), **ENTSOG** (Fluxys BE gas & Zeebrugge LNG), **Fluvius** (Flemish DER). | Live Grid KPIs, `validation-v1` cross-checks, PyPSA calibration, department live signals, operational disruption baselines. |
| **Cross-Border, Weather & Commodities Calibration (`data/`)** | `data/download_belgium_neighbors_grid_data.py` (Elia, RTE, SMARD, Energy-Charts, NESO, Elexon, JAO, ENTSOG, Open-Meteo, EU TED 2026 tenders), `data/download_historical_weather_grid_impacts.py` + `historical_weather_grid_events_summary.csv` (7-yr ERA5 + 9 grid-impact events 2021–2025), `data/download_grid_commodities_data.py` + `grid_commodities_summary.csv` (5-yr copper, aluminum, steel, LNG/TTF & EUR grid-material index). | Offline risk calibration, historical extreme-weather stress tests, CAPEX commodity shock bounds, and scenario parameter grounding (Muhammad & Narmin). |
| **Static Infrastructure & Spatial Reference** | **GridKit ENTSO-E Extract** (220–380 kV: 3,097 lines, 42 HVDC links, 2,088 substations, 148 TYNDP projects), **WRI Global Power Plant DB v1.3.0** (1,031 plants ≥ 50 MW across 12 countries), **Tracked Elia Group Grid Projects** (`grid-projects-v1`: Princess Elisabeth Island, Ventilus/Gezelle, Boucle du Hainaut, Nautilus, TritonLink, SuedOstLink). *Planned:* Natura 2000 & flood layers for `siting-v1`. | Spatial exposure mapping, PTDF/LODF & baseline-vs-risk DC load flow, plant-to-company ownership links, PyPSA fleet calibration, corridor siting. |
| **External News, Security, Permits & Tenders** | **GDELT DOC 2.0** (general, strategy, BE, `gdelt-grid-security`, `gdelt-project-permits`, multilingual EN/NL/FR/DE), **EU DG Energy**, **ACER**, **CREG / VREG / CWaPE / Brugel**, **50Hertz / NESO** newsrooms, **TED EU Tenders API v3** (cables, transformers, switchgear, lines), **Reddit Data API** (`reddit`, needs free credentials; X/Meta off until licensed), **Trade Press RSS**, plus **3-stage synthetic replay fixture**. *Planned:* court & permit-council feeds. | Project Risk Radar, early security/permit/M&A/supplier warnings, regulatory stage tracking, procurement & CAPEX price intelligence. |
| **Internal Organizational Memory** | Synthetic demo tenant (`companies`, `projects`, `project_companies`, `meetings`, `meeting_notes`, `knowledge_entries`, `knowledge_requests`, `strategy-profile-v1`). | Contract/project exposure linking, knowledge-gap detection, RBAC-filtered AI context. |

### 7.2 How GRIDEYE "Thinks" (5-Stage Reasoning Architecture)

GRIDEYE strictly separates **statistical filtering**, **rule-based verification & risk tagging**, **deterministic physics/market/finance math**, **LLM orchestration**, and **human judgment**:

```mermaid
flowchart LR
    S1["1. Ingest & Denoise\nNews, GDELT (EN/NL/FR/DE), EU/TSO,\nTED, Social, Market APIs\nDeduplicate + MinHash + noise-v1"]
    S2["2. Verify, Tag & Score\nscoring-v2 + validation-v1\nrisk-taxonomy-v1 + risk-radar-v1\nEntities, Geo, Permits, Exposure"]
    S3["3. Deterministic Models\ndcflow-gridkit-v1 · ptdf-gridkit-v1\npypsa-zonal-v1 · finance-v1\n(+ upcoming delay-v1 / delay-cost-v1)"]
    S4["4. Grounded AI Reasoning\n23 RBAC Tools + Citation Registry\nscenario-builder-v1 + Gap Detection\nUntrusted-Data Sandbox"]
    S5["5. Human Memory & Decision\nP0–P3 Alerts · Risk Radar · Briefs\nConfirmed Notes, Colleague Answers\n& Investment Decision Comparison"]

    S1 --> S2 --> S3 --> S4 --> S5
    S5 -. "Feedback & confirmed knowledge" .-> S1
    S5 -. "Closes gaps & updates context" .-> S2
```

1. **Perceive & Filter (`ingestion/` + `ml/noise.py`):** Normalize URLs/hashes, flag syndicated copies (MinHash ≥ 0.55), and run per-org `noise-v1` logistic regression retrained from user feedback (P0/P1 and tracked-company items are never hidden).
2. **Verify, Classify & Score (`intel/` + `risk/taxonomy.py` + `risk/radar.py` + `market/validation.py`):** Assign `scoring-v2` evidence status (social sources never corroborate), multilingual 8-category risk tags + permit ladder (`risk-taxonomy-v1`), 0–100 per-project risk indices (`risk-radar-v1`), cross-source telemetry checks (`validation-v1`), and asset/project exposure (`GET /v1/risk/exposure`).
3. **Quantify Deterministically (`risk/simulate.py`, `infra/`, `apps/sim/`, `finance/`):** Never ask the LLM for arithmetic or invented probabilities:
   - **Instant grid disruption:** `dcflow-gridkit-v1` (~0.3 s baseline vs. risk DC load flow on 220–380 kV GridKit, islanded MWh, Belgian VoLL €16,033/MWh, 3,000 MW inverter-trip check) & `ptdf-gridkit-v1` (PTDF/N-1 hosting capacity).
   - **Market & dispatch confirmation:** `zonal-map-v1` → `sim_requests` → `pypsa-zonal-v1` (weekly zonal system cost, congestion, prices, CO2, unserved energy).
   - **Project & portfolio economics:** `finance-v1` (CAPEX, delay months/costs, OPEX, revenue, NPV, IRR, payback, sensitivity) — to be extended with `delay-v1`, `delay-cost-v1`, and disruption/mitigation comparisons.
4. **Reason & Cite (`ai/assistant.py` + `ai/tools.py` + `risk/builder.py`):** Parse plain-language scenarios (`scenario-builder-v1`), run SQL-authorized tools with strict citation validation (`[E]`, `[K]`, `[P]`, `[M]`, `[X]`), wrap external text in `<untrusted_data>`, and draft colleague knowledge requests when internal facts are missing.
5. **Confirm & Decide (`knowledge/` + `alerts/` + `/risk` + `/scenarios`):** Route actionable P0–P3 alerts and briefs; enforce human confirmation before writing organizational memory; present auditable mitigation and investment comparisons.

---

## 8. Team Ownership & Cross-Functional Impact Pipeline

### 8.1 Team Responsibilities

| Team Member | Primary Responsibility | Core Deliverables & Repo Focus |
|---|---|---|
| **Muhammad** | **AI & Intelligence Engineering** | LLM prompting/tool reasoning (`apps/api/app/ai/`), risk assessment & delay/scenario parameter modeling (`app/risk/`, `delay-v1`, `apps/sim/grideye_sim/news.py`), datasets & empirical calibration (`data/download_belgium_neighbors_grid_data.py`, `app/market/`), scenario generation. |
| **Narmin** | **Economic & Financial Intelligence** | Financial & economic modeling (`apps/api/app/finance/engine.py`, `delay-cost-v1`, cost of disruption, CAPEX over/under-run, mitigation cost-benefit, explicit-weight expected financial exposure), business & investment implications. |
| **Apostolos** | **Frontend & UI/UX** | Role dashboards, `/risk` Scenario Lab & `/scenarios` financial impact views, budget/cost-breakdown charts, side-by-side scenario comparison, map integration, and polished executive decision UI (`apps/web/src/app/(app)/`). |
| **Antonis** | **Technical Integration & Coordination** | System architecture, API contracts & DB migrations (`apps/api/app/routers/`, `migrations/`), PR reviews & integration across tracks, Vercel/Neon/GitHub Actions deployment, E2E checks. |

### 8.2 End-to-End Risk → Finance → UI Handoff Matrix

This matrix directly connects the team's 5 impact deliverables with the exact open items listed in `PROGRESS.md` (`delay-v1`, `delay-cost-v1`, Narmin's cost-of-disruption models, and the decision step):

| # | Impact Dimension | Muhammad (Modeling & Datasets) | Narmin (Financial / Economic) | Apostolos (UI / UX Display) | Current Repo Support (`origin/main`) → Next Build |
|---|---|---|---|---|---|
| **1** | **Project Delay** | **`delay-v1`:** Estimated project delay (months: base / stressed / severe) driven by `risk-radar-v1` signals, permit ladder stage (e.g. appeal filed / suspended / annulled), and supplier exposure — with explicit rationale per driver. | **`delay-cost-v1`:** Additional project expenditure (monthly carrying/IDC cost, contractor standby, deferred revenue, NPV/IRR delta vs. baseline). | **Budget impact** summary card & schedule-shift visual on `/risk` & `/scenarios`. | `finance-v1` already takes `delay_months` & `delay_cost_m_eur_per_month` and computes `delta_vs_baseline.npv_m_eur`. **Build:** `delay-v1` → `delay-cost-v1` module wired into `/v1/risk/` & `/v1/scenarios/`. |
| **2** | **Equipment Pricing** | **Equipment pricing changes:** Structured % shock scenarios for HVDC cables, transformers, and switchgear grounded in TED tenders, supplier signals, and market news. | **CAPEX over/under-run:** Component-level CAPEX escalation vs. baseline budget and sensitivity impact on IRR/payback. | **Cost breakdown** waterfall / stacked bar (baseline CAPEX vs. equipment price shock vs. delay cost). | `finance-v1` already runs ±10/20% CAPEX sensitivity. **Build:** optional CAPEX line-item breakdown (cables, transformers, civil/offshore, contingency) in `finance-v2`. |
| **3** | **Infrastructure Disruption** | **Infrastructure disruption:** `dcflow-gridkit-v1` (instant 220–380 kV baseline vs. risk) + `pypsa-zonal-v1` (weekly zonal confirmation) + neighbor-grid calibration (`data/download_belgium_neighbors_grid_data.py`). | **Operational & economic costs:** Unserved energy valued at official Belgian VoLL (€16,033/MWh, EU 2022/639), zonal system cost delta, congestion & redispatch/imbalance exposure. | **Impact dashboard** pairing the `/risk` impact map with €/MWh and M€ operational-cost cards. | `dcflow-gridkit-v1` already computes Belgian VoLL on unserved MWh; PyPSA already computes `system_cost`, `avg_price`, `congested_hours`, `unserved_energy`. **Build:** Narmin's unified cost-of-disruption summary block on Scenario Lab. |
| **4** | **Alternative Scenarios** | **Alternative scenarios:** Mitigation options (switch supplier via `discover_partners`, reroute/reinforce corridor via `siting-v1`, accelerate permitting/buffer stock). | **Cost-benefit comparison:** Mitigation cost vs. avoided delay/disruption loss, net NPV gain, benefit-to-cost ratio, and mitigation payback. | **Scenario comparison** side-by-side table & delta chart (Baseline vs. Risk Case vs. Mitigated Case) + **Decision step** UI. | `/simulation` already has a scenario comparison table; `/scenarios` runs single scenarios. **Build:** multi-scenario side-by-side comparison & executive decision card bridging `/risk` and `/scenarios`. |
| **5** | **Risk Exposure** | **Scenario weights / empirical base rates:** Strictly transparent — either empirically calibrated historical frequencies (from historical outage/grid/permit datasets) or explicit user-adjustable weights (never LLM-invented). | **Expected financial exposure:** Deterministic `Σ weight_i × ΔNPV_i` plus downside range (Base / Stressed / Severe) with explicit assumptions & exclusions. | **Financial risk indicators** (expected exposure KPI, downside range bar, editable scenario weight sliders with clear assumption badge). | **Build:** deterministic multi-case wrapper in `apps/api/app/finance/` (`finance-v2`), documented in `DATA_MODEL.md` and `PROGRESS.md`. |

---

## 9. Contributing to `AntoniosTroullos/Grideye`

To collaborate cleanly across Muhammad, Narmin, Apostolos, and Antonis without breaking the live Vercel/Neon deployment:

1. **Branching & PRs:** Always pull latest `origin/main` first, create a focused feature branch (e.g. `feat/delay-cost-model`, `feat/disruption-economics`, `feat/scenario-comparison-ui`), and open a PR into `main` (pushes to `main` auto-deploy `grideye-web` and `grideye-api` on Vercel).
2. **Required Pre-PR Checks (from `CLAUDE.md`):**
   ```bash
   # Backend (apps/api)
   .venv/bin/ruff check app tests
   .venv/bin/pytest -q
   .venv/bin/alembic check

   # Simulation (apps/sim, if touched)
   pytest -q

   # Frontend (apps/web)
   npm run lint && npm run typecheck && npm run build
   ```
3. **Documentation & Versioning Hygiene:**
   - Bump/name every new deterministic model or rule set (`delay-v1`, `delay-cost-v1`, `finance-v2`, etc.) and document its formula, assumptions, and exclusions in [DATA_MODEL.md](./DATA_MODEL.md).
   - Add a concise entry to [PROGRESS.md](./PROGRESS.md) when a feature lands.
   - Keep `data/` scratch downloads out of Git (add raw CSV/ZIP outputs to `.gitignore`; commit only lightweight scripts or small documented reference extracts).
4. **Windows + Google Drive Git Note:** If working inside a Google Drive virtual drive (`I:\My Drive\...`), Google Drive can report a placeholder `16384`-byte stat size for tracked files > 16 KB, causing `git status` to flag unmodified files and blocking `git pull`. If you hit this, either clone `Grideye` to a local disk folder (e.g. `C:\dev\Grideye`) for daily Git work, or verify `git diff --name-only` is empty before syncing.
