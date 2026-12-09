# Synthetic power flow: `engineering/`

**Section:** Grid & scenario modelling · **Proposed owner:** Narmin (with Mohammed)

The original preliminary network scenario on a synthetic 10-bus BE+DE model (`dcpf-synthetic-v1`, 96 × 15 min). Results are model outputs, not Elia measurements.

## Files

| File | What it does |
|---|---|
| [`dcpf.py`](dcpf.py) | Linearised DC load flow, baseline and injection scenarios |

## API endpoints

`/v1/engineering/baseline`, `POST /v1/engineering/scenario` ([`routers/workspace.py`](../routers/workspace.py)).

## Tests

```bash
cd apps/api && .venv/bin/pytest -q tests/test_demo_flow.py
```

Backend map: [`apps/api/README.md`](../../README.md)
