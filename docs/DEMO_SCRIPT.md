# Demo script

## Current web app (about 4 minutes)

Sign in as `pieter.claes@grideye.demo` (password `grideye-demo`). These steps are checked by `apps/web/e2e/smoke.mjs`.

| # | Page | Do | Point out |
|---|---|---|---|
| 1 | Live Grid Map | Open an event pin | Location precision, evidence status and the *synthetic* label of replayed items |
| 2 | Signals | Filter by result "skipped" | Every item keeps the rule that hid it |
| 3 | Events | Open an event and its sources | Syndicated copies do not count as corroboration |
| 4 | Scenarios | Ask "Doel substation out for 48 hours", choose a draft | The engine calculates the numbers; the chat only drafts |
| 5 | Scenarios | Change the duration in a follow-up, then open the report | A new version, and the PDF report |
| 6 | Live Grid Map | Show the calculated scenario and press play | Model output, labelled as such |

## Earlier web app

The rest of this document describes the web app before 2026-12-23. Its pages are no longer in `apps/web`; the same steps still run against the API in `apps/api/tests/test_demo_flow.py`.

Duration: about 8 minutes for the main demo, 2 minutes for the secondary demo.

**Before you start:** `python -m app.seed.seed --reset` (tenant at replay stage 1), API on :8000, web on :3000. Open two browser windows: one signed in as `demo.presenter`, one as `pieter.claes`. Password: `grideye-demo` unless `GRIDEYE_DEMO_PASSWORD` is set.

All companies, employees, notes, projects and the network model are **synthetic** and labelled so in the UI. Replayed news items are labelled synthetic too.

## Main demo: one acquisition, from rumour to organizational knowledge

| # | Who | Do | Point out |
|---|---|---|---|
| 1 | Presenter | Settings → Demo replay → **Replay stage 2** | A single trade-press report: "Helion Energy in talks to acquire Voltaris Cables". |
| 2 | Presenter | Open the run in Settings → Sources | The ingestion run records fetched, new, duplicate and syndicated counts. |
| 3 | Presenter | Market Intelligence → the event | Status **unverified**: one non-primary publisher, hedged claims ("in talks"), confidence reduced. |
| 4 | Presenter | Map | The event is placed with its real geo precision (country level is a large, faint circle, not a fake pin). |
| 5 | Pieter | Watch the critical indicator in the top bar | A **P0** alert arrives because Voltaris supplies cables to two of our projects. |
| 6 | Pieter | Open Notifications | Title carries **UNVERIFIED**; the reason says why Pieter got it (follows Voltaris, owns an exposed project). Email/SMS/push show as *simulated* (sandbox). |
| — | Presenter | **Replay stage 3** | Helion's official newsroom announcement plus a syndicated copy on an aggregator. |
| — | Presenter | Open the event | Status **confirmed** (tier-1 primary source). The aggregator copy is listed as a *syndicated copy* and does not count toward corroboration. The alert title updates and Pieter gets an alert update. |
| 7 | Pieter | Companies → Voltaris | Relationship graph, timeline, projects with contract values, and **Knowledge gaps** raised by the acquisition (change-of-control clause, delivery commitments). |
| 8–10 | Pieter | Research: "What does the Helion acquisition of Voltaris mean for our projects?" | The assistant calls tools (events, company profile, internal knowledge, meetings, experts), cites every fact ([E], [K], [P], [M] chips), separates analysis from facts and lists what is missing. |
| 11 | Pieter | **Send request** on the draft knowledge request | The assistant proposed Lukas Weber (procurement, cable contracts) as the expert. Nothing is sent until Pieter confirms. |
| 12 | Lukas | Knowledge → incoming request → answer "Clause 14.2 …" → **Confirm & store** | The answer only becomes organizational knowledge after the answerer confirms it and picks a sensitivity. |
| 13 | Pieter | Voltaris → Internal knowledge | The profile now contains the Clause 14.2 answer; the change-of-control gap is closed. |
| 14 | Marc | Notifications, then Home | Marc (executive, follows Voltaris, cleared) gets "New internal knowledge on Voltaris", and his daily brief includes it. |

## Secondary demo: same event, different departments

As the presenter, switch the **Active role** selector on Home:

- **Grid Engineering, Procurement & Operations:** supplier risk on the cable contracts, projects at risk, synthetic network KPIs.
- **Regulatory & Policy:** consultations, legal stages (draft ≠ consultation ≠ adopted ≠ in force), deadlines.
- **Innovation & Technology:** start-ups, TRL, pilot opportunities.

Each workspace shows different KPIs (each with unit and definition on hover) and different role implications for the same event.

## Live data tour (about 4 minutes, live deployment)

Everything in this part is real public data or a labelled model output. Nothing is synthetic.

| # | Page | Do | Point out |
|---|---|---|---|
| L1 | Live Grid | Open it, then scrub the 48-hour slider or press play | Belgium and its neighbours ranked cleanest first, coloured by carbon intensity, with observed cross-border flows (ENTSO-E via Energy-Charts; Elexon for GB). The page opens on the latest hour every country has reported. |
| L2 | Live Grid → Belgium | Look at the zone panel | Production and import/export bars, then **Elia's own figures**: measured vs forecast wind, solar and load, the imbalance price, and Elia's published CO2 intensity next to ours. |
| L3 | Market Simulation | Pick "Belgian nuclear unavailable", then a news-driven scenario if one exists | PyPSA dispatch run daily on this week's data, calibrated against observed prices. Labelled *model output*. |
| L4 | Market Intelligence | Toggle "hidden as noise · show" | The noise filter (`noise-v1`) hides off-topic headlines and explains each call. Thumbs up/down retrains it. |
| L5 | Regulatory & Policy | Open a European Commission item | Official EU feeds count as primary evidence. Legal stages stay distinct (draft ≠ consultation ≠ adopted ≠ in force). |
| L6 | Strategy Profile | Scroll the three pillars | The organization's own competitor, partner and M&A brief (labelled *org. input*), matched against current events. |

## Risk Radar, Delay & Budget, and Social Pulse tour (about 4 minutes)

| # | Page / Tab | Do | Point out |
|---|---|---|---|
| R1 | Project Risk Radar (`/risk` → Projects) | Inspect Ventilus / Boucle du Hainaut / Princess Elisabeth Island cards | Multilingual risk taxonomy (`risk-taxonomy-v1`), permit ladder, and weighted 0–100 `risk-radar-v1` signal score (explicitly *not a probability*). |
| R2 | `/risk` → **Delay & budget** | Click **Delay & budget** on Ventilus; edit CAPEX or case weights and click **Recalculate** | Deterministic `delay-v1` + `delay-cost-v1` pipeline: CAPEX overrun bar chart (baseline + equipment shock + delay carrying), Baseline vs. Risk vs. Mitigated BCR, and explicit user-weight expected ΔNPV (never LLM arithmetic or invented probabilities). |
| R3 | `/risk` → **Social pulse** | Inspect community chatter index & connector status | `social-pulse-v1` separates unverified community chatter (`r/<community>`, zero usernames, `corroborates = false`) from verified news, and offers a one-click what-if delay stress prompt into **Delay & budget**. |
| R4 | `/risk` → **Scenario lab** & `/infrastructure` | Run *"Zeebrugge substation out for 3 days with low wind"*; hover lines/data centres on Infrastructure | Instant (~0.3 s) 220–380 kV `dcflow-gridkit-v1` impact map + Belgian VoLL (€16,033/MWh) + queued PyPSA confirmation, plus OpenStreetMap data centres (`osm-data-centres-v1`) and source-badged hover cards. |

## Optional extras

- **Scenarios:** run the finance scenario (`finance-v1`: NPV, IRR, payback, sensitivity) and the network scenario (`dcpf-synthetic-v1`, 15-min). Both are deterministic and labelled as model outputs.
- **Access control:** sign in as Amélie (internal clearance): the confidential supplier audit meeting is not visible anywhere, including in AI answers.
- **Meeting notes:** Meetings → add a note → review the extraction → confirm. Follow-ups and knowledge entries appear only after confirmation.

## Reset

Settings → Demo replay → **Reset demo tenant** (signs everyone out), or `python -m app.seed.seed --reset`.
