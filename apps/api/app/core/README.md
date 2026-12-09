# Core: `core/`

**Section:** Platform core · **Proposed owner:** Project lead

Settings, database, the data model and automatic schema upgrades.

## Files

| File | What it does |
|---|---|
| [`models.py`](models.py) | All SQLAlchemy tables (one source of truth; `data_origin` and `sensitivity` conventions in the docstring) |
| [`settings.py`](settings.py) | Runtime configuration from environment variables |
| [`db.py`](db.py) | Engine, sessions, `get_db` dependency |
| [`migrate.py`](migrate.py) | Upgrade to the Alembic head on the first request after a deploy |
| [`clock.py`](clock.py) | `utcnow()` |

## Tests

```bash
cd apps/api && .venv/bin/alembic check
```

## Notes

Every schema change needs an Alembic migration in `apps/api/migrations/` (`alembic revision --autogenerate`, then review).

Backend map: [`apps/api/README.md`](../../README.md)
