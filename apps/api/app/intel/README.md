# Event intelligence: `intel/`

**Section:** Intelligence, models & AI · **Proposed owner:** Mohammed

Deterministic text analytics that run on every document, with or without an LLM: classification, claims, entity linking, geography, scores and role implications.

## Files

| File | What it does |
|---|---|
| [`text.py`](text.py) | HTML stripping, canonical URLs, content hashes, MinHash near-duplicates |
| [`classify.py`](classify.py) | Event type, technologies, legal stage, polarity, MW / EUR amounts, claims |
| [`entities.py`](entities.py) | Company linking by name and alias |
| [`geo.py`](geo.py) | Small gazetteer with honest precision (country vs city) |
| [`scoring.py`](scoring.py) | `scoring-v1`: severity, evidence status/confidence, relevance, urgency, priority P0-P3, each with an explanation |
| [`implications.py`](implications.py) | `rules-v1`: what an event means for each department (analysis, not fact) |

## API endpoints

`/v1/events`, `/v1/events/{id}`, `/v1/companies`, `/v1/map/layers` ([`routers/intel.py`](../routers/intel.py)).

## Tests

```bash
cd apps/api && .venv/bin/pytest -q tests/test_units.py
```

## Notes

Scoring criteria are copied into `docs/DATA_MODEL.md#scoring`; change both together and bump the version.

Backend map: [`apps/api/README.md`](../../README.md)
