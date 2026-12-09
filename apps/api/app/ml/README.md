# Machine learning: `ml/`

**Section:** Intelligence, models & AI · **Proposed owner:** Mohammed

Small trained models. Today: the news noise filter.

## Files

| File | What it does |
|---|---|
| [`noise.py`](noise.py) | `noise-v1`: per-organization logistic regression that separates relevant news from noise and learns from user feedback |

## API endpoints

`/v1/ml/noise`, `POST /v1/ml/noise/train`, `POST /v1/events/{id}/feedback` ([`routers/ml.py`](../routers/ml.py)).

## Tests

```bash
cd apps/api && .venv/bin/pytest -q tests/test_noise.py
```

Backend map: [`apps/api/README.md`](../../README.md)
