# News & signal ingestion: `ingestion/`

**Section:** Data sources & pipeline (social adapters: Apostolos) · **Proposed owner:** Mohammed

Turns external text (RSS, GDELT, newsroom pages, TED tenders, Reddit, X) into stored documents and events: fetch, normalise, dedupe, link companies, classify, extract claims, cluster into events, score evidence, store, evaluate alerts.

## Files

| File | What it does |
|---|---|
| [`adapters.py`](adapters.py) | Source adapters returning normalised `RawItem`s: RSS, replay, GDELT, press pages, TED, Reddit, X (no database access here) |
| [`pipeline.py`](pipeline.py) | The ingestion workflow: `run_source`, `ingest_item`, `recompute_event` |
| [`replay/demo_scenario.json`](replay/demo_scenario.json) | Recorded fixture for the demo replay (synthetic, labelled) |

## API endpoints

Source admin and runs: `/v1/sources`, `/v1/sources/{id}/run`, `/v1/ingestion/runs` ([`routers/admin.py`](../routers/admin.py)).

## Tests

```bash
cd apps/api && .venv/bin/pytest -q tests/test_demo_flow.py
```

## Notes

Syndicated copies (`is_independent = False`) never corroborate an event. Social sources: institutions and official roles only, never private persons.

Backend map: [`apps/api/README.md`](../../README.md)
