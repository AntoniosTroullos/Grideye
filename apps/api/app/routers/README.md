# HTTP API: `routers/`

**Section:** Platform core · **Proposed owner:** Project lead (each router reviewed by its section owner)

Thin FastAPI routers under `/v1`. Each one checks permissions and calls the domain package; logic lives in the packages, not here.

## Files

| File | What it does |
|---|---|
| [`workspace.py`](workspace.py) | Dashboards, search, projects, assistant conversations, briefs, reports, **scenarios and `/finance/calculate`**, engineering |
| [`market.py`](market.py) | Market, Live Grid, outages, validation, reference plants |
| [`risk.py`](risk.py) | Risk radar, threats, siting, scenario builder and runs |
| [`infra.py`](infra.py) | Infrastructure map |
| [`intel.py`](intel.py) | Events, companies, map layers |
| [`knowledge.py`](knowledge.py) | Meetings, notes, knowledge, requests, follow-ups |
| [`alerts.py`](alerts.py) | Alerts, notifications, preferences |
| [`ml.py`](ml.py) | Noise model and feedback |
| [`sim.py`](sim.py) | PyPSA simulation results (`sim_runs`) |
| [`strategy.py`](strategy.py) | Strategy profile |
| [`auth.py`](auth.py) | Sign-in and roles |
| [`admin.py`](admin.py) | Health, sources, ingestion runs, demo replay, audit, bootstrap and cron refresh |
| [`ui.py`](ui.py) | Everything the web app reads, and the Scenario Builder (`/v1/ui`) |
| [`common.py`](common.py) | Shared serialisers |

## Notes

Routers are registered in [`app/main.py`](../main.py).

Backend map: [`apps/api/README.md`](../../README.md)
