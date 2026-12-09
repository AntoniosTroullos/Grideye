# Infrastructure map: `infra/`

**Section:** Grid & scenario modelling · **Proposed owner:** Narmin (with Mohammed)

Real European 220-380 kV topology (GridKit extract) and the `ptdf-gridkit-v1` screening engine: how a new load or an outage moves power, and where hosting capacity is.

## Files

| File | What it does |
|---|---|
| [`network.py`](network.py) | PTDF/LODF network model, connection and outage scenarios, hosting ranking |
| [`service.py`](service.py) | Map layers, country summaries, substation search, what is nearby |
| [`ai_tools.py`](ai_tools.py) | Assistant tools for the map (find assets, screen a connection, rank hosting) |
| [`places.py`](places.py) | Approximate coordinates of major places, used to label substations |
| [`data/grid.json`](data/grid.json) | The grid data file (public reference) |

## API endpoints

`/v1/infra/grid`, `/v1/infra/summary`, `/v1/infra/substations`, `/v1/infra/nearby`, `/v1/infra/hosting`, `POST /v1/infra/scenario/connection`, `POST /v1/infra/scenario/outage` ([`routers/infra.py`](../routers/infra.py)).

## Tests

```bash
cd apps/api && .venv/bin/pytest -q tests/test_infra.py
```

Backend map: [`apps/api/README.md`](../../README.md)
