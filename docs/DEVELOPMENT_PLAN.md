# Development plan

Strategy: build the 14-step demo as a working vertical slice first (real database, real API, real UI, no mocks), then expand into real European grid data, Security Risk Intelligence, deterministic delay/financial impact modeling, and community listening. Each phase ends with tests, lint, typecheck, `alembic check`, docs updates, and verification.

| Phase | Scope | Status |
|---|---|---|
| 0 | Repo audit, independent repo (no changes to `energy-investment-platform` or its Vercel projects) | ✅ |
| 1 | Unified data model, migration, auth (Argon2id, opaque sessions), RBAC + record-level access | ✅ |
| 2 | Ingestion pipeline: adapters, normalization, syndication, classification, entity linking, geo, clustering, claims, `scoring-v1`/`v2`, alerts; synthetic seed + 3-stage replay | ✅ |
| 3 | API routers: intel, companies, knowledge loop, meetings, alerts, dashboards, briefs, finance, engineering, reports, admin; AI assistant with 23 tools and citations | ✅ |
| 4 | Web app: shell, six role workspaces, event viewer, map, company profiles, research, knowledge, meetings, alerts, scenarios, infrastructure, regulatory, projects, innovation, team, reports, settings | ✅ |
| 5 | End-to-end demo automation (pytest API flow + Playwright browser flow), docs | ✅ |
| 6 | Live deployment: GitHub push, Neon Postgres (`pgvector`), Vercel projects (`grideye-web` + `grideye-api`) | ✅ |
| 7 | Live public data & physics: Energy-Charts, Elia Open Data, Elexon, ENTSO-E outages, Open-Meteo, JAO Core, ENTSOG, Fluvius, EU DG Energy/ACER/TED, WRI plants, real 220–380 kV GridKit (`ptdf-gridkit-v1`), OSM data centres (`osm-data-centres-v1`), `noise-v1`, `validation-v1`, PyPSA (`apps/sim`) | ✅ |
| 8 | Security Risk Intelligence & Wave 1: Project Risk Radar (`/risk`), Scenario Lab (`dcflow-gridkit-v1` + Belgian VoLL + PyPSA confirmation queue), Wave 1 Delay & CAPEX Budget (`delay-v1`, `delay-cost-v1`, `finance-v2`, multi-scenario compare), Social Pulse (`social-pulse-v1`), and offline calibration pipelines (`data/`: grid, ERA5 historical weather, 5-yr grid commodities) | ✅ |
| 9 | Wave 2 & Hardening: wire historical weather presets + Narmin's Cost of Disruption layer into Scenario Lab, court/permit-council feeds, Natura 2000 & flood siting layers, semantic pgvector embeddings, live `NOTIFICATION_MODE=live`, SSO | ⏳ next |

## Next milestone

Wire Wave 2 (historical extreme-weather stress presets + unified Cost of Disruption summary on Scenario Lab) and verify full live credentials (`ANTHROPIC_API_KEY`, `ENTSOE_API_TOKEN`, `REDDIT_CLIENT_ID`/`SECRET`) ahead of final presentation.
