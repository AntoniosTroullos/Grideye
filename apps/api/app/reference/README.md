# Public reference data: `reference/`

**Section:** Data sources & pipeline · **Proposed owner:** Mohammed

Hand-checked public reference layers that ship with the code (`data_origin = public_reference`).

## Files

| File | What it does |
|---|---|
| [`grid_projects.py`](grid_projects.py) | `grid-projects-v1`: planned Elia Group / 50Hertz projects GRIDEYE tracks (no budgets or dates) |
| [`plants.py`](plants.py) | Power-plant layer from the WRI Global Power Plant Database (CC BY 4.0, data to 2021) |
| [`power_plants.json`](power_plants.json) | The plant data file, rebuilt with `scripts/build_power_plants.py` |

## API endpoints

`/v1/grid/projects`, `/v1/reference/power-plants`.

Backend map: [`apps/api/README.md`](../../README.md)
