# Role dashboards: `dashboards/`

**Section:** Signals, alerts & user-facing integration · **Proposed owner:** Apostolos

KPIs and department AI market intelligence for each role's home page. Every KPI has a unit, a definition and an `as_of`.

## Files

| File | What it does |
|---|---|
| [`service.py`](service.py) | Role dashboards and KPIs (includes the finance-v1 Scenario NPV KPI) |
| [`insights.py`](insights.py) | `dept-insights-v1`: events ranked for a department, with its implications |

## API endpoints

`/v1/dashboards/{role}` ([`routers/workspace.py`](../routers/workspace.py)).

## Tests

```bash
cd apps/api && .venv/bin/pytest -q tests/test_demo_flow.py
```

Backend map: [`apps/api/README.md`](../../README.md)
