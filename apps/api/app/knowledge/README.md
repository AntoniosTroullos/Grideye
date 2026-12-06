# Organizational memory: `knowledge/`

**Section:** Intelligence, models & AI · **Proposed owner:** Mohammed

Structured extraction from meeting notes and colleague answers. A person always reviews and confirms before anything becomes a `KnowledgeEntry`.

## Files

| File | What it does |
|---|---|
| [`extract.py`](extract.py) | Rule-based extraction (LLM optional) into commitments, findings, open questions |

## API endpoints

`/v1/meetings…`, `/v1/notes/{id}/confirm`, `/v1/knowledge`, `/v1/knowledge-requests…`, `/v1/experts`, `/v1/follow-ups` ([`routers/knowledge.py`](../routers/knowledge.py)).

## Tests

```bash
cd apps/api && .venv/bin/pytest -q tests/test_demo_flow.py
```

Backend map: [`apps/api/README.md`](../../README.md)
