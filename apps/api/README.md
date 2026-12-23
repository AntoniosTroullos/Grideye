# GRIDEYE backend map

The backend is a FastAPI app (`apps/api`) plus a PyPSA simulation package (`apps/sim`). The code is grouped
into **six sections**. Each folder has its own `README.md`: what it does, its files, its API endpoints, how to
test it and who owns it. Owners are proposed and can be changed; to make GitHub request their reviews
automatically, fill in [`.github/CODEOWNERS`](../../.github/CODEOWNERS).

Start with the section you review, open its folder, and GitHub shows the README under the file list.

## 1. Finance & economics · Narmin

| Folder | What | Version tags |
|---|---|---|
| [`app/finance/`](app/finance/) | Deterministic NPV, IRR, payback, sensitivity and delay impact | `finance-v1` |
| `app/procurement/` | Raw-material cost model, price forecast, stock decisions | `cost-v1` ([PR #1](https://github.com/AntoniosTroullos/grideye/pull/1)), `forecast-v1` ([PR #2](https://github.com/AntoniosTroullos/grideye/pull/2)), both open, not on `main` yet |
| [`../sim/grideye_sim/config.py`](../sim/grideye_sim/config.py) | Marginal cost assumptions of the PyPSA model | |

## 2. Data sources & pipeline · Mohammed

| Folder | What |
|---|---|
| [`app/market/`](app/market/) | Prices, generation, flows, outages, weather, JAO, ENTSOG, Elia, Fluvius; validation |
| [`app/ingestion/`](app/ingestion/) | News and signal adapters (RSS, GDELT, newsrooms, TED, Reddit, X) and the ingestion pipeline |
| [`app/reference/`](app/reference/) | Public reference layers: tracked grid projects, power plants |

## 3. Intelligence, models & AI · Mohammed

| Folder | What |
|---|---|
| [`app/intel/`](app/intel/) | Classification, claims, entity linking, geography, evidence and scores (`scoring-v1`), implications (`rules-v1`) |
| [`app/ml/`](app/ml/) | News noise filter (`noise-v1`) |
| [`app/ai/`](app/ai/) | Research assistant, its tools and citations |
| [`app/knowledge/`](app/knowledge/) | Meeting-note and answer extraction (human-confirmed) |

## 4. Grid & scenario modelling · Narmin and Mohammed

| Folder | What |
|---|---|
| [`app/risk/`](app/risk/) | Risk taxonomy, project delay radar, scenario builder, baseline vs risk load flow |
| [`app/infra/`](app/infra/) | Real 220-380 kV grid, PTDF screening, hosting capacity |
| [`app/engineering/`](app/engineering/) | Synthetic 10-bus DC power flow (original demo) |
| [`../sim/`](../sim/) | PyPSA zonal model, run in GitHub Actions |

## 5. Signals, alerts & user-facing integration · Apostolos

| Folder | What |
|---|---|
| [`app/alerts/`](app/alerts/) | P0/P1 routing and sandboxed notifications |
| [`app/briefings/`](app/briefings/) | Daily brief per role |
| [`app/dashboards/`](app/dashboards/) | Role dashboards and department insights |
| [`app/strategy/`](app/strategy/) | Strategy profile matched to events |
| Social adapters in [`app/ingestion/adapters.py`](app/ingestion/adapters.py) | Reddit live, X production path |
| [`app/ui/`](app/ui/) | Read models and Scenario Builder of the web app (`/v1/ui`) |
| [`engine/`](engine/) | Scenario engine: grid, delay, finance, PDF report |
| [`../web/`](../web/) | Next.js front end that calls `/v1/ui` from its route handlers |

## 6. Platform core · project lead

| Folder | What |
|---|---|
| [`app/core/`](app/core/) | Settings, database, data model, auto-migration |
| [`app/auth/`](app/auth/) | Sign-in, permissions, record-level access |
| [`app/routers/`](app/routers/) | All HTTP endpoints under `/v1` (thin; logic stays in the sections above) |
| [`app/seed/`](app/seed/), [`app/demo/`](app/demo/) | Synthetic demo tenant and replay |
| [`app/main.py`](app/main.py), [`migrations/`](migrations/), [`tests/`](tests/) | App entry point, Alembic migrations, tests |

## Rules every section follows

From [`CLAUDE.md`](../../CLAUDE.md), in short: label synthetic and model data (`data_origin`), no LLM arithmetic,
evidence before claims, access control on the server, external text is untrusted, notifications sandboxed,
human confirmation before knowledge is stored, and bump the version tag when a score or model changes.

## Run and test

```bash
service postgresql start
cd apps/api
.venv/bin/ruff check app tests
.venv/bin/pytest -q
.venv/bin/alembic check
```

More: [`docs/ARCHITECTURE.md`](../../docs/ARCHITECTURE.md), [`docs/DATA_MODEL.md`](../../docs/DATA_MODEL.md).
