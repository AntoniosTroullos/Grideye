# Market & grid data: `market/`

**Section:** Data sources & pipeline · **Proposed owner:** Mohammed

Fetches public market and grid data (prices, generation mix, flows, outages, weather, capacity auctions), stores it as `MarketSeries` / `MarketObservation` rows, validates it and summarises it for the Live Grid page and dashboards. Charts read the database, never the upstream API.

## Files

| File | What it does |
|---|---|
| [`service.py`](service.py) | Store Energy-Charts observations, `ingest()` refresh, dashboard overview |
| [`energy_charts.py`](energy_charts.py) | Energy-Charts (ENTSO-E re-publication) for BE, DE, NL, FR: generation, load, day-ahead price, cross-border flows |
| [`elexon.py`](elexon.py) | Great Britain generation by fuel and interconnector flows (Elexon BMRS FUELINST, no key) |
| [`entsoe.py`](entsoe.py) | ENTSO-E Transparency outages (A77/A78/A80); needs `ENTSOE_API_TOKEN` |
| [`outages.py`](outages.py) | `outages-v1`: store outages and summarise what is unavailable now and next |
| [`feeds.py`](feeds.py) | Extra feeds on their own intervals: weather, JAO, ENTSOG |
| [`elia.py`](elia.py) | Elia Open Data catalog discovery |
| [`fluvius.py`](fluvius.py) | Fluvius open data: batteries, local generation, EV chargers in Flanders |
| [`grid.py`](grid.py) | `grid-carbon-v1`: hourly mix, carbon intensity, prices and flows per zone |
| [`validation.py`](validation.py) | `validation-v1`: cross-source agreement, freshness, ranges, duplicates |

## API endpoints

`/v1/market/overview`, `/v1/market/validation`, `/v1/market/feeds`, `/v1/market/runs`, `POST /v1/market/ingest`, `/v1/grid/live`, `/v1/grid/context`, `/v1/grid/outages`, `/v1/grid/projects`, `/v1/reference/power-plants` ([`routers/market.py`](../routers/market.py)). Scheduled refresh: `/v1/internal/refresh` ([`routers/admin.py`](../routers/admin.py)).

## Tests

```bash
cd apps/api && .venv/bin/pytest -q tests/test_live_data.py tests/test_feeds.py tests/test_outages.py tests/test_validation.py
```

## Notes

Every source's licence and access notes live in the module docstrings. Keys come from the environment only (`core/settings.py`).

Backend map: [`apps/api/README.md`](../../README.md)
