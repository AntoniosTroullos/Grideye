# Access control: `auth/`

**Section:** Platform core · **Proposed owner:** Project lead

Sign-in, sessions and server-side authorization: role permissions, clearance and record-level filters.

## Files

| File | What it does |
|---|---|
| [`access.py`](access.py) | `Principal`, role permissions, `record_filter`, `can_read` |
| [`service.py`](service.py) | Argon2id passwords, hashed session tokens, audit log |

## API endpoints

`/v1/auth/login`, `/v1/auth/logout`, `/v1/auth/me`, `/v1/auth/role`, `/v1/auth/demo-users` ([`routers/auth.py`](../routers/auth.py)).

## Tests

```bash
cd apps/api && .venv/bin/pytest -q tests/test_demo_flow.py
```

## Notes

Filter data before it reaches the AI layer.

Backend map: [`apps/api/README.md`](../../README.md)
