# Product specification (condensed)

> **Web pages since 2026-12-23.** The web app has six pages: Live Grid Map, Signals, Events, Scenarios, Settings and Logs (see [ARCHITECTURE.md](./ARCHITECTURE.md), "Web app"). The older page paths in this document (for example `/risk`, `/live-grid`, `/companies`) are no longer in the web app. The API endpoints behind them are unchanged, and the old pages are in the git history.

Source: "GRIDEYE — Master Product Specification" supplied for the Elia Group *Market Intelligence* challenge (UltraHack Grid Infrastructure AI Hackathon). The referenced PDF and UI mockups were not received; this build follows the written specification. This file condenses it into what the product must do and how this build maps to it.

## Problem

A transmission system operator depends on suppliers, partners, regulators and markets it does not control. Signals about them arrive scattered (news, company announcements, regulatory publications), duplicated, and with unclear reliability. What the organization already knows about those companies sits in meeting notes and in people's heads. Employees in different roles need different consequences of the same event.

## Product promise

Turn external signals into deduplicated, evidence-scored events; link them to the companies, projects and assets the organization depends on; combine them with internal knowledge; and deliver role-relevant, cited, access-controlled intelligence, including asking the right colleague when knowledge is missing.

## Users and workspaces

| Workspace | Primary questions |
|---|---|
| Market Intelligence & Partnerships | What is happening in our market, which partners and candidates matter? |
| Strategy, M&A & Finance | What do deals and capital moves mean for us; what is a scenario worth? |
| Grid Engineering, Procurement & Operations | Which suppliers and projects are at risk; what does a scenario do to the grid? |
| Regulatory & Policy | What is proposed, consulted, adopted or in force, and by when? |
| Executive & Project Management | What is critical, which projects are at risk, what needs a decision? |
| Innovation & Technology | Which technologies and start-ups are worth a pilot? |

## Capabilities (requirement → where it lives)

| Requirement | Implementation |
|---|---|
| Ingest news, announcements, regulatory publications, tenders, social | RSS, GDELT (EN/NL/FR/DE), EU/TSO press, EU TED, Reddit/X + replay (`ingestion/`) |
| Deduplicate and detect syndicated copies | Canonical URL, content hash, MinHash ≥ 0.55; ML noise filter (`noise-v1`) |
| Evidence status and confidence | `scoring-v2` evidence rules (social posts never corroborate; see DATA_MODEL.md) |
| Severity, relevance, urgency, priority with explanations | `scoring-v2`, explanation JSON shown in the event viewer |
| Project Risk Radar, threats, corridor siting & Social Pulse | `/risk` (`risk-taxonomy-v1`, `risk-radar-v1`, `siting-v1`, `social-pulse-v1`) |
| Delay & CAPEX budget impact, mitigation BCR & explicit-weight exposure | `/risk` (Delay & budget), `/scenarios` (`delay-v1`, `delay-cost-v1`, `finance-v2`) |
| Scenario Lab (event → instant 220–380 kV load flow → PyPSA confirmation) | `/risk` (Scenario lab: `scenario-builder-v1`, `dcflow-gridkit-v1`, Belgian VoLL, `zonal-map-v1`) |
| Map with honest location precision, hover cards & data centres | MapLibre (`/map`, `/infrastructure`, `/live-grid`), real 220–380 kV GridKit, 1,031 WRI plants, `osm-data-centres-v1` |
| Company profiles with relationships, timeline, internal knowledge, gaps | `/companies/[id]`, `/strategy` (`strategy-profile-v1`) |
| AI research with citations, tools, history | `ai/` (23 permission-gated tools, citation registry, SSE, memory panel) |
| Organizational memory with human confirmation | Meeting notes, knowledge requests (`knowledge/`) |
| Personalized daily brief & department AI view | `briefings/service.py`, `dept-insights-v1` |
| P0–P3 alerts with routing reasons, escalation, multi-channel delivery | `alerts/engine.py`; external channels sandboxed |
| Strategic and financial scenarios & comparison | `finance-v1` / `finance-v2` (deterministic, `POST /v1/scenarios/compare`) |
| Engineering & market simulation | `ptdf-gridkit-v1` (220–380 kV), `dcpf-synthetic-v1` (10-bus, 15-min), `pypsa-zonal-v1` (`apps/sim`) |
| Role-based and record-level access | `Principal`, `record_filter` (clearance + department + participant) |
| Reports and sharing; audit | `/reports`, `audit_logs` |
| Demo replay | Settings → Demo replay, stages 1–3 |

## Non-negotiables

- Synthetic and model data are labelled; nothing is presented as real Elia data.
- No arithmetic or probabilities from the LLM; deterministic engines only.
- Unverified items alert with an UNVERIFIED label; syndicated copies never corroborate.
- Legal stages are kept distinct.
- Access control is enforced server-side before data reaches the AI layer.
- Retrieved text is untrusted data, never instructions.
- No real external notifications without explicit configuration and authorization.
- Human confirmation before anything becomes organizational knowledge.
- Not a replacement for operational emergency or grid-control systems.
