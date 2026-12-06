# Demo replay: `demo/`

**Section:** Platform core · **Proposed owner:** Project lead

Releases the synthetic demo story in stages (unverified report, then confirmation).

## Files

| File | What it does |
|---|---|
| [`replay.py`](replay.py) | `run_replay_stage` |

## API endpoints

`/v1/demo/state`, `POST /v1/demo/replay/{stage}`, `POST /v1/demo/reset`.

Backend map: [`apps/api/README.md`](../../README.md)
