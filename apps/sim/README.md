# PyPSA scenario simulation: `apps/sim`

**Section:** Grid & scenario modelling · **Proposed owner:** Narmin (PyPSA and cost assumptions) with Mohammed

A separate Python package that solves a zonal PyPSA model (BE, DE, NL, FR, GB as an external market) for a
base case and news-driven or user-built risk scenarios. It is too large for Vercel, so it runs in
GitHub Actions and writes results to the GRIDEYE database (`sim_runs`, `sim_scenarios`, `sim_requests`).
Results are model outputs, never measurements.

## Files

| File | What it does |
|---|---|
| [`grideye_sim/config.py`](grideye_sim/config.py) | Zones, interconnector capacities and **marginal cost assumptions** (fuel + CO2), all model assumptions |
| [`grideye_sim/data.py`](grideye_sim/data.py) | Inputs: hourly load and renewables (Energy-Charts), WRI thermal fleet calibrated to observed output |
| [`grideye_sim/model.py`](grideye_sim/model.py) | Build, solve and summarise the PyPSA network for one scenario |
| [`grideye_sim/news.py`](grideye_sim/news.py) | `news-rules-v1`: turn current events into "what if" scenarios |
| [`grideye_sim/run.py`](grideye_sim/run.py) | Daily run: all scenarios, store results (`python -m grideye_sim.run`) |
| [`grideye_sim/requests.py`](grideye_sim/requests.py) | Process queued risk scenarios from the API (`python -m grideye_sim.requests`) |
| [`tests/test_sim.py`](tests/test_sim.py) | Tests |

## How it runs

- `.github/workflows/simulate.yml`: daily and on demand; needs repo secret `GRIDEYE_DATABASE_URL`.
- `.github/workflows/risk-requests.yml`: queued scenarios from `POST /v1/risk/scenario/pypsa`.
- The API reads results through `/v1/sim/*` (`apps/api/app/routers/sim.py`) and `/v1/risk/scenario/pypsa/{id}`.

## Tests

```bash
cd apps/sim && pip install -r requirements.txt && python -m pytest -q
```

Backend map: [`apps/api/README.md`](../api/README.md)
