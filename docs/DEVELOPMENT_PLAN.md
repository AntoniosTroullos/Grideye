# Development plan

Strategy: build the 14-step demo as a working vertical slice first (real database, real API, real UI, no mocks), then widen each workspace. Each phase ends with tests, lint, typecheck, `alembic check`, a browser run, a PROGRESS.md update and a commit.

| Phase | Scope | Status |
|---|---|---|
| 0 | Repo audit, independent repo (no changes to `energy-investment-platform` or its Vercel projects) | ✅ |
| 1 | Unified data model, migration, auth (Argon2id, opaque sessions), RBAC + record-level access | ✅ |
| 2 | Ingestion pipeline: adapters, normalization, syndication, classification, entity linking, geo, clustering, claims, `scoring-v1`, alerts; synthetic seed + 3-stage replay | ✅ |
| 3 | API routers: intel, companies, knowledge loop, meetings, alerts, dashboards, briefs, finance, engineering, reports, admin; AI assistant with tools and citations | ✅ |
| 4 | Web app: shell, six role workspaces, event viewer, map, company profiles, research, knowledge, meetings, alerts, scenarios, settings, reports | ✅ |
| 5 | End-to-end demo automation (pytest API flow + Playwright browser flow), docs | ✅ |
| 6 | Deployment: GitHub push, Neon database, Vercel projects for web and API | ⏳ needs GitHub access and approval for Neon/Vercel |
| 7 | Live data: verify feed terms, enable RSS sources and the daily cron; Anthropic provider with a key | ⏳ needs credentials |
| 8 | Hardening: semantic retrieval (pgvector embeddings), PyPSA solver behind the engineering API, real notification providers behind `NOTIFICATION_MODE=live`, SSO | later |

## Next milestone

Deploy the current build (phase 6) and run the E2E demo against the deployed URLs.
