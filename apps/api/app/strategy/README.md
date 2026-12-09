# Strategy profile: `strategy/`

**Section:** Signals, alerts & user-facing integration · **Proposed owner:** Apostolos

The organization's own strategy profile (competitors, partners, M&A segments, `data_origin = user`) matched against current events.

## Files

| File | What it does |
|---|---|
| [`profile.py`](profile.py) | Profile data and event matching per pillar |

## API endpoints

`/v1/strategy/profile` ([`routers/strategy.py`](../routers/strategy.py)).

## Tests

```bash
cd apps/api && .venv/bin/pytest -q tests/test_strategy.py
```

Backend map: [`apps/api/README.md`](../../README.md)
