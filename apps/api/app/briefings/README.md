# Daily brief: `briefings/`

**Section:** Signals, alerts & user-facing integration · **Proposed owner:** Apostolos

Personalised daily brief: the same events, with the implications for the reader's active role.

## Files

| File | What it does |
|---|---|
| [`service.py`](service.py) | Build the brief for a principal and role |

## API endpoints

`/v1/briefings/today` ([`routers/workspace.py`](../routers/workspace.py)).

## Tests

```bash
cd apps/api && .venv/bin/pytest -q tests/test_demo_flow.py
```

Backend map: [`apps/api/README.md`](../../README.md)
