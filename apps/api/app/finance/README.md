# Finance & economics: `finance/`

**Section:** Finance & economics · **Proposed owner:** Narmin · **Reviewer:** project lead

The deterministic finance engine. Every NPV, IRR, payback and sensitivity number GRIDEYE shows
comes from here, never from the AI assistant (see the "No LLM arithmetic" rule in `CLAUDE.md`).

## Files

| File | What it does |
|---|---|
| [`engine.py`](engine.py) | `finance-v1`: cash flows, NPV, IRR (bisection), payback, sensitivity, delay impact vs baseline |
| `__init__.py` | Empty package marker |

## The model (`finance-v1`)

Unlevered, pre-tax, nominal, annual cash flows, in EUR million.

1. **CAPEX** = `capex_m_eur` + `delay_cost_m_eur_per_month` × `delay_months`, spread evenly over
   `construction_years` (years 0 … n-1).
2. **Delay** inserts `ceil(delay_months / 12)` years with zero cash flow after construction.
3. **Operations** run for `lifetime_years`: `annual_revenue_m_eur` × (1 + `revenue_escalation_pct`)^year − `opex_m_eur_per_year`.
4. **NPV** discounts year t by (1 + `discount_rate_pct`/100)^t, year 0 undiscounted.
5. **Baseline** is the same scenario with the two `delay_*` inputs removed; `delta_vs_baseline` is the NPV cost of the delay.
6. **Sensitivity**: CAPEX, revenue and OPEX at −20 %, −10 %, +10 %, +20 %, and the discount rate ±1 percentage point.

Excluded, and returned with every result as `exclusions`: taxes, debt and financing structure,
terminal value, regulatory true-ups and allowed-revenue mechanics, inflation (except the explicit
revenue escalation).

## Inputs

| Key | Unit | Default |
|---|---|---|
| `capex_m_eur` | EUR m | 0 |
| `construction_years` | years | 1 |
| `annual_revenue_m_eur` | EUR m / year | 0 |
| `opex_m_eur_per_year` | EUR m / year | 0 |
| `lifetime_years` | years | 25 |
| `discount_rate_pct` | % | 7.0 |
| `revenue_escalation_pct` | % / year | 0 |
| `delay_months` | months | 0 |
| `delay_cost_m_eur_per_month` | EUR m / month | 0 |

## Outputs (`evaluate_scenario_assumptions`)

`engine_version`, `inputs_hash` (SHA-256 of the inputs, for audit), `npv_m_eur`, `irr_pct`,
`payback_years` (counted from year 0, the start of construction), `total_capex_m_eur`,
`baseline {npv, irr, payback}`, `delta_vs_baseline.npv_m_eur`, `cash_flows_m_eur[]`,
`sensitivity[]`, `exclusions[]`.

## Where it is used

| Caller | How |
|---|---|
| `POST /v1/finance/calculate` ([`routers/workspace.py`](../routers/workspace.py)) | Ad-hoc calculation, permission `finance:calculate`, only the input keys above are accepted |
| `POST /v1/scenarios/{id}/run` (same router) | Runs a stored `Scenario.assumptions` and saves a `ScenarioResult` row |
| [`ai/tools.py`](../ai/tools.py) `calculate_financial_metrics`, `evaluate_strategic_scenario` | The assistant calls the engine and cites the result as a calculation |
| [`dashboards/service.py`](../dashboards/service.py) | "Scenario NPV" KPI on the Strategy & Finance dashboard |
| Web: `apps/web/src/app/(app)/scenarios/page.tsx` | Scenario page |
| Demo data: [`seed/seed.py`](../seed/seed.py) | NSL-2 interconnector scenario (synthetic) |

## Tests

```bash
cd apps/api && .venv/bin/pytest -q tests/test_units.py -k finance   # npv/irr consistency, determinism, delay hurts NPV
```

The end-to-end flow in `tests/test_demo_flow.py` also runs a scenario.

## Points for review

These are simplifications in `finance-v1` worth a decision before they are relied on:

- **Delay cost timing.** Delay cost is added to CAPEX and spread over the construction years, so it is
  discounted as if paid during construction, not when the delay happens (it is spent later in reality,
  which would make it slightly cheaper in NPV terms).
- **Delay rounding.** Any delay from 1 to 12 months shifts operations by a full year, so 1 month and
  12 months give the same revenue shift. A monthly or fractional-year model would be more precise.
- **No lost-revenue term for TSO assets.** For a regulated TSO the cost of delay is mostly system-side
  (congestion, redispatch, curtailment), not lost project revenue. The planned `delay-cost-v1` model
  (see Narmin's research pack) splits project-side and system-side costs.
- **IRR range.** Bisection between −99 % and +100 %; returns `null` if the cash flows have no sign change
  or no root in that range.
- **Sensitivity** skips any variable whose input is zero or missing.

If you change any formula, bump `ENGINE_VERSION` (e.g. `finance-v2`) and update `docs/DATA_MODEL.md`.

## Related economics code elsewhere

| Where | What | Status |
|---|---|---|
| `procurement/cost_model.py` (`cost-v1`) | Raw material to equipment price model for cables, lines, transformers | Open [PR #1](https://github.com/AntoniosTroullos/grideye/pull/1), not on `main` yet |
| `procurement/forecast.py`, `scenarios.py`, `decision.py` (`forecast-v1`, `scenario-v1`) | Price forecast, scenarios and buy/stock/lock/watch decisions | Open [PR #2](https://github.com/AntoniosTroullos/grideye/pull/2), not on `main` yet |
| [`../../../sim/grideye_sim/config.py`](../../../sim/grideye_sim/config.py) | Marginal cost assumptions (fuel + CO2) of the PyPSA zonal model | On `main` |
| [`../risk/`](../risk/) | Project delay radar; the risk index feeds delay scenarios, not money directly | On `main` |
| Planned: `delay-v1`, `delay-cost-v1` | Delay probability and EUR/month cost-of-delay models | Specified in Narmin's research pack, not built |

Backend map: [`apps/api/README.md`](../../README.md)
