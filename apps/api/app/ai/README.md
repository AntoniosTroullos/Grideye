# AI assistant: `ai/`

**Section:** Intelligence, models & AI · **Proposed owner:** Mohammed

The research assistant (floating chat). Tools are permission-checked, read only what the user may see, and register citations. Without `ANTHROPIC_API_KEY` a deterministic extractive provider answers from retrieved records only.

## Files

| File | What it does |
|---|---|
| [`assistant.py`](assistant.py) | Providers (extractive / Anthropic), intent routing, `<untrusted_data>` wrapping of retrieved text |
| [`tools.py`](tools.py) | All assistant tools (events, companies, knowledge, finance, engineering, grid, briefs) and the citation registry |
| [`gaps.py`](gaps.py) | Knowledge-gap detection and who to ask |

## API endpoints

`/v1/research/conversations…` ([`routers/workspace.py`](../routers/workspace.py)).

## Tests

```bash
cd apps/api && .venv/bin/pytest -q tests/test_demo_flow.py
```

## Notes

Numbers in answers come from tools (e.g. `finance/engine.py`), never from the model. Keep the untrusted-data wrapping.

Backend map: [`apps/api/README.md`](../../README.md)
