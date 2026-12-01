# Demo script

Duration: about 8 minutes for the main demo, 2 minutes for the secondary demo. Every step below is automated in `apps/web/e2e/demo-flow.mjs`, which takes one screenshot per step.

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

## Optional extras

- **Scenarios:** run the finance scenario (`finance-v1`: NPV, IRR, payback, sensitivity) and the network scenario (`dcpf-synthetic-v1`, 15-min). Both are deterministic and labelled as model outputs.
- **Access control:** sign in as Amélie (internal clearance): the confidential supplier audit meeting is not visible anywhere, including in AI answers.
- **Meeting notes:** Meetings → add a note → review the extraction → confirm. Follow-ups and knowledge entries appear only after confirmation.

## Reset

Settings → Demo replay → **Reset demo tenant** (signs everyone out), or `python -m app.seed.seed --reset`.
