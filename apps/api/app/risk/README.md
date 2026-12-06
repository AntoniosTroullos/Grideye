# Security & project risk: `risk/`

**Section:** Grid & scenario modelling · **Proposed owner:** Narmin (models) and Mohammed (signals)

Steps 2-5 of the GRIDEYE workflow: tag risk news, rank project delay risk, pick an event, build a disruption scenario and run baseline vs risk on the grid.

## Files

| File | What it does |
|---|---|
| [`taxonomy.py`](taxonomy.py) | `risk-taxonomy-v1`: multilingual risk categories and permit stages |
| [`radar.py`](radar.py) | `risk-radar-v1` project delay radar (risk index 0-100, not a probability) and `siting-v1` corridor screen |
| [`builder.py`](builder.py) | `scenario-builder-v1`: exposure around an event and plain-language scenario parsing |
| [`simulate.py`](simulate.py) | `dcflow-gridkit-v1`: instant baseline vs risk DC load flow on the real grid |
| [`zonal.py`](zonal.py) | `zonal-map-v1`: translate a node-level scenario for the PyPSA zonal model in `apps/sim` |

## API endpoints

`/v1/risk/radar`, `/v1/risk/threats`, `POST /v1/risk/siting`, `/v1/risk/exposure`, `POST /v1/risk/scenario/parse`, `POST /v1/risk/scenario/run`, `POST /v1/risk/scenario/pypsa`, `/v1/risk/scenario/pypsa/{id}` ([`routers/risk.py`](../routers/risk.py)).

## Tests

```bash
cd apps/api && .venv/bin/pytest -q tests/test_risk.py
```

## Notes

Being near an event does not mean an asset fails; scenarios are "what if" options. Money effects of delay belong in [`finance/`](../finance/README.md).

Backend map: [`apps/api/README.md`](../../README.md)
