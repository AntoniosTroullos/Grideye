# Alerts & notifications: `alerts/`

**Section:** Signals, alerts & user-facing integration · **Proposed owner:** Apostolos

Routes P0/P1 events to the right people (department focus, watchlists, owned projects, upcoming meetings, preferences). External channels are sandboxed unless `NOTIFICATION_MODE=live`.

## Files

| File | What it does |
|---|---|
| [`engine.py`](engine.py) | Alert evaluation, routing reasons, delivery (sandbox email/SMS/push) |

## API endpoints

`/v1/alerts`, `/v1/alerts/{id}/escalate`, `/v1/notifications…`, `/v1/preferences` ([`routers/alerts.py`](../routers/alerts.py)).

## Tests

```bash
cd apps/api && .venv/bin/pytest -q tests/test_demo_flow.py
```

## Notes

Unverified items must be labelled *UNVERIFIED* wherever they alert.

Backend map: [`apps/api/README.md`](../../README.md)
