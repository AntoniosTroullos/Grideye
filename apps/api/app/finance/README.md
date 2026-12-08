# GRIDEYE — Financial & economic risk analysis

**Challenge 2: Security Risk Intelligence · Financial workstream: Narmin · Prototype handover, 8 December 2026**

The module translates a risk scenario into conditional financial and economic consequences for grid assets and investment projects. It does not predict whether a news event will occur. The AI retrieves evidence, proposes a structured scenario, identifies missing assumptions and explains results; deterministic Python functions perform the calculations. All amounts are EUR million unless explicitly named EUR/MWh or MWh. Percent inputs use 6 for 6%, except the low-level `npv` and `irr` rates (0.06 for 6%).

## Files and ownership

All paths relative to repository root.

| File | Purpose |
|---|---|
| `apps/api/app/finance/engine.py` | finance-v4: timed cash flows, full-project or forward-looking NPV/IRR/payback, budget exposure, escalation, operating projections and sensitivity. |
| `apps/api/app/finance/macro_data.py` | ECB observations and forecasts; Eurostat construction-price proxy; explicit macro-adjusted valuation and persistent ECB cache. |
| `apps/api/app/finance/impact.py` | Simulation cost and unserved-energy impacts; PV of deferred infrastructure benefits. |
| `apps/api/app/finance/financing.py` | Additional funding needs, fixed/floating/new debt interest exposure; optional ECB borrowing benchmark. |
| `apps/api/app/finance/risk.py` | Loss range, expected loss if probabilities are provided, mitigation comparison and break-even probability. |
| `apps/api/app/finance/interface.py` | Stable public imports for other Python modules (23 functions). |
| `apps/api/app/finance/__init__.py` | Existing package marker, unchanged. |
| `apps/api/app/routers/workspace.py` | Existing `/v1/finance/calculate` handler expanded for finance-v4. |
| `apps/api/app/routers/finance.py` | Whitelisted analysis endpoint, 15 operations, existing `finance:calculate` permission. |
| `apps/api/app/main.py` | Registers new router alongside existing routes. |
| `apps/api/requirements.txt`, `apps/api/pyproject.toml` | Added certifi dependency for TLS certificate validation. |
| `apps/api/tests/test_finance_risk.py` | Ten deterministic regression tests; no live data or DB needed with `--noconftest`. |

## Integration flow and responsibilities (proposed)

1. Antonis / existing ingestion: supply event ID, source evidence, date, location, affected infrastructure, uncertainties and relevant project data.
2. Muhammad / scenario builder: map event to conditional scenario (asset, outage or capacity loss, duration, construction delay, incremental costs, scope); run matched PyPSA baseline and disrupted scenarios where relevant. Obtain project inputs from verified records or ask the user. AI confidence is not event probability.
3. Finance: call the relevant functions below, using explicit units and price basis; keep the project, financing, power-system and societal perspectives separate. Return JSON with assumptions, provenance, uncertainties and model version. An event does not require every calculator.
4. Apostolos / frontend: render the returned JSON, inputs, source metadata, missing assumptions and comparisons. Do not recalculate financial values in JavaScript. Chart transformations such as grouping, unit display and plotting are fine.

## HTTP and Python interfaces

Existing valuation: `POST /v1/finance/calculate` with a flat JSON object of assumptions. No automatic live data calls. All additional operations: `POST /v1/finance/analysis/{operation}` with a JSON object of named function arguments. Use existing authenticated API client and `finance:calculate` permission. Unknown operation: 404; invalid input: 422; unavailable upstream data: 503. These ad hoc endpoints do not persist new results. Full app authentication, DB and deployment are not yet tested. From the API runtime import `from app.finance import interface as financial`; from repository-root scripts use `from apps.api.app.finance import interface as financial`.

### Function / operation dictionary

| Python public function | HTTP operation suffix | Arguments (named) |
|---|---|---|
| `evaluate_scenario_assumptions(a)` | Existing `/v1/finance/calculate` | Flat project inputs below. |
| `calculate_capex_exposure` | `capex` | `approved_capex_m_eur` (positive or null), `actual_capex_m_eur`, `remaining_capex_m_eur`, `incremental_capex_m_eur` |
| `project_operating_amounts` | `operating-projection` | `baseline_m_eur_per_year`, `incremental_m_eur_per_year`, `lifetime_years`, optional `escalation_pct`, `first_operating_time_years`, `price_basis` |
| `evaluate_with_macro_data` | `macro-valuation` | `assumptions` (object), optional `country`, `use_hicp_opex_proxy` |
| `get_current_inflation` | `inflation` | optional `country` |
| `get_inflation_forecast` | `inflation-forecast` | optional `horizon` (`one_year`, `two_years`, or `long_term`) |
| `get_ecb_interest_rate` | `policy-rate` | `{}` |
| `get_corporate_borrowing_rate` | `borrowing-rate` | optional `country` |
| `get_construction_inflation` | `construction-inflation` | optional `country` |
| `calculate_system_impact` | `system-impact` | `baseline`, `scenario` (objects, each containing `hours`, `system_cost_meur`, `shed_mwh`), `model_penalty_eur_mwh`, optional `voll_eur_mwh` |
| `calculate_deferred_benefits` | `deferred-benefits` | `annual_benefit_m_eur`, `lifetime_years`, `delay_months`, `discount_rate_pct`, optional `planned_commissioning_years` |
| `calculate_funding_requirements` | `funding` | `additional_expenditure_m_eur`, `debt_funding_pct` |
| `calculate_interest_exposure` | `interest-exposure` | `existing_fixed_debt_m_eur`, `existing_fixed_rate_pct`, `existing_floating_debt_m_eur`, `baseline_floating_rate_pct`, `scenario_floating_rate_pct`, `baseline_new_debt_m_eur`, `baseline_new_rate_pct`, `scenario_new_debt_m_eur`, `scenario_new_rate_pct`, optional `exposure_months` |
| `evaluate_financing_with_macro_data` | `macro-financing` | `assumptions` (object), optional `country`, `new_borrowing_shock_pp`, `floating_rate_shock_pp` |
| `calculate_risk_exposure` | `risk-exposure` | `scenarios` (list of `{name, loss_m_eur, probability_pct?}`), `loss_basis` |
| `compare_mitigation` | `mitigation` | `unmitigated_loss_m_eur`, `residual_loss_m_eur`, `mitigation_cost_m_eur`, `loss_basis`, optional `probability_pct` |

Remaining public Python helpers: `npv(rate, flows, times=None)`, `irr(flows, lo=-0.99, hi=1.0, iters=200, times=None)`, `payback_year(flows, times=None)`, `escalate_amount(amount, annual_rate_pct, years)`, `cash_flows(a)`, `cash_flow_schedule(a)`, `sensitivity(a, deltas=(-0.2,-0.1,0.1,0.2))`. These are not separate HTTP operations.

## Project valuation inputs

| Group | Input keys and interpretation |
|---|---|
| Perspective | `valuation_perspective`: `full_project` (default) or `forward_looking` (exclude sunk actual CAPEX from future cash flows). |
| Full project | `capex_m_eur`, `construction_years` (whole years). |
| Forward looking | `actual_capex_m_eur`, `remaining_capex_m_eur`, `remaining_construction_years` (whole years; can be zero). |
| Budget | `approved_capex_m_eur` optional; absent/null means variance unavailable. Comparable scope and nominal outturn price basis required. |
| Operating | `annual_revenue_m_eur`, `opex_m_eur_per_year`, `lifetime_years` (default 25), `discount_rate_pct` (default 7, illustrative, not Elia WACC). |
| Risk | `incremental_capex_m_eur`, `incremental_revenue_m_eur_per_year`, `incremental_opex_m_eur_per_year` (default zero incremental changes). |
| Delay | `delay_months` default 0; `delay_cost_m_eur_per_month` required for positive delay, even if confirmed zero; `capitalised_delay_cost_fraction` 0–1 default 1; `deferred_capex_fraction` 0–1 default 0. |
| Escalation | `capex_escalation_pct`, `opex_escalation_pct`, `revenue_escalation_pct` default 0. |
| Price basis | `capex_price_basis`: `nominal` (default, no extra escalation) or `valuation_date` (apply escalation to payment dates); `operating_price_basis`: `first_operating_year` (default) or `valuation_date`. |

Do not treat an unknown required cost as zero. Incremental defaults mean no incremental change is being modelled, not evidence that the actual risk is costless. Existing CAPEX is paid in equal instalments; explicit deferred fraction shifts part of spend. Delay costs are paid monthly during delay and split between capitalised and expensed amounts. Operating receipts follow the inherited annual timing convention (first receipt at construction completion, or at year one if already operating). Delay moves the receipt schedule by the exact fractional year; full operating lifetime retained. NPV uses exact dates; annual reporting cash flows are presentation buckets. Payback is undiscounted/interpolated; IRR is null for ambiguous or unsupported roots. This is a pre-tax, unlevered nominal DCF, not a regulated revenue model.

## Example: conditional construction delay and cost increase

Synthetic demonstration, not actual Elia figures. POST to `/v1/finance/calculate`:

```json
{
  "valuation_perspective": "forward_looking",
  "approved_capex_m_eur": 1000,
  "actual_capex_m_eur": 400,
  "remaining_capex_m_eur": 700,
  "incremental_capex_m_eur": 200,
  "remaining_construction_years": 2,
  "annual_revenue_m_eur": 120,
  "opex_m_eur_per_year": 20,
  "lifetime_years": 30,
  "discount_rate_pct": 6,
  "delay_months": 6,
  "delay_cost_m_eur_per_month": 2
}
```

Expected verified results: baseline forecast CAPEX 1,100; scenario CAPEX 1,312; existing overrun 100; incremental risk CAPEX 212 (200 + 12 delay); total budget variance 312 or 31.2%. Baseline NPV 618.4; scenario NPV 376.3; delta -242.1. Do not add incremental CAPEX to NPV loss: the latter already includes the project cash-flow effects. Budget variance and forward-looking NPV answer different questions.

## Frontend integration and chart data dictionary

Existing scenario page: `apps/web/src/app/(app)/scenarios/page.tsx`. Original page has NPV/IRR/payback cards, baseline comparison, cash flow chart, sensitivity table and form. Extend its `FinRes` type and render new sections conditionally (older stored results won't have new fields). Preserve categorical strings instead of the current blanket `Number(v)` conversion in both live calculation and scenario creation; omit optional blanks, preserve confirmed zero and null semantics. Change “baseline (no delay)” to “baseline (without assessed risk changes)”.

| Visual | Exact JSON fields / construction |
|---|---|
| Valuation cards | `npv_m_eur`, `irr_pct`, `payback_years`; corresponding `baseline` keys; `delta_vs_baseline.npv_m_eur`. Null = unavailable, not zero. |
| Budget grouped bar | `budget_exposure.approved_capex_m_eur`, `.baseline_total_capex_m_eur`, `.scenario_total_capex_m_eur`; variance card `.scenario_budget_variance_pct`. |
| Budget waterfall | Start approved budget; add `.baseline_budget_variance_m_eur`; add `.incremental_risk_capex_m_eur`; end `.scenario_total_capex_m_eur`. If approved null, start baseline and add risk only. |
| NPV comparison | `baseline.npv_m_eur` vs `npv_m_eur`; signed `delta_vs_baseline.npv_m_eur` is the change. Rounding may differ by 0.1. |
| Annual cash flows | `baseline_cash_flows_m_eur` and `cash_flows_m_eur`, indexed by year from valuation date; pad outside each completed series with zero only for plotting. Exact scenario timing available in `cash_flow_schedule.times_years` and `.flows_m_eur`. |
| Sensitivity | `sensitivity[]`: `variable`, `change_pct` OR `change_pct_points`, `npv_m_eur`. Tornado chart: endpoints for each variable minus scenario NPV; distinguish % vs percentage points, note missing/invalid scenarios. |
| CAPEX breakdown | `capex_breakdown.actual_capex_m_eur`, `.baseline_future_nominal_capex_m_eur`, `.scenario_future_nominal_capex_m_eur`, `.incremental_nominal_capex_m_eur`, `.delay_expenditure_m_eur`, `.expensed_delay_m_eur`. Do not add delay cost again to total CAPEX. |
| Operating forecast | `operating_projection.revenue.annual_projection_m_eur` and `.opex.annual_projection_m_eur`; index by operating year, not construction year. |
| Simulation impact | `incremental_model_cost_m_eur`, `incremental_unserved_energy_mwh`, `embedded_penalty_m_eur`, `incremental_non_shedding_cost_m_eur`, `incremental_societal_loss_m_eur`, `adjusted_economic_cost_m_eur`; show MWh separately from EUR m. |
| Deferred benefits | `baseline_benefits_pv_m_eur`, `delayed_benefits_pv_m_eur`, `deferred_benefit_cost_m_eur`. Separate welfare/project basis. |
| Funding stacked bar | `additional_debt_m_eur`, `additional_non_debt_funding_m_eur`; total `additional_expenditure_m_eur`. Debt is funding, not additional expense. |
| Interest exposure | `baseline.total_interest_m_eur`, `scenario.total_interest_m_eur`, `incremental_interest_m_eur`, `interest_cost_drivers.additional_borrowing_m_eur`, `.new_borrowing_rate_change_m_eur`, `.floating_rate_change_m_eur` (these drivers are interest-cost effects, not principal amounts). |
| Risk range | `scenarios[].name`, `.loss_m_eur`, `.probability_pct`, `.weighted_loss_m_eur`; `minimum_loss_m_eur`, `maximum_loss_m_eur`, `expected_loss_m_eur` (nullable). |
| Mitigation | `unmitigated_loss_m_eur`, `residual_loss_m_eur`, `mitigation_cost_m_eur`, `conditional_net_benefit_m_eur`, `break_even_probability_pct`, `expected_loss_without_mitigation_m_eur`, `expected_cost_with_mitigation_m_eur`, `expected_net_benefit_m_eur`. Expected metrics null without probability. |
| Macro assumptions | `macro_data`, `resolved_inputs`, `macro_warnings`; per-observation `value_pct`, `source`, `source_url`, `retrieved_at`, period and cache metadata where available. Do not depict latest observation as a historical series. |

Prioritise budget comparison, NPV and sensitivity for project risks; system impact for asset outages; mitigation comparison when alternatives have defensible inputs. Not every risk should display every chart.

## Simulation / AI integration contract

Original `apps/sim/grideye_sim/model.py` emits `system_cost_meur` (objective / 1e6), `shed_mwh`, `hours`. Original `config.py` has `VOLL = 3000.0` EUR/MWh as a model load-shedding penalty, not a verified Belgian societal value. Use the penalty from the actual simulation run and matched horizon, load, topology, scope and units. If model penalty is already included, remove its incremental contribution before substituting a separate approved VoLL. Original summary rounds costs and energy, so calculated impact inherits rounding. Example baseline 10m / 100 MWh, scenario 14m / 500 MWh, both 168h, penalty 3,000, illustrative external VoLL 10,000: model delta 4m; remove 1.2m embedded; add 4m societal loss; adjusted cost 6.8m. Without external VoLL return unknown adjusted loss, not zero. This is modelled system cost, not Elia's actual redispatch invoice.

Muhammad can import the interface now. Original `ai/tools.py` already calls `evaluate_scenario_assumptions` via `calculate_financial_metrics` and `evaluate_strategic_scenario`. Its narrow argument schema and literal `finance-v1` citation title must be updated (use returned `engine_version`). New functions are not automatically registered with the LLM: add explicit tool schemas, permission checks, dispatch, citations, error handling and source metadata. Do not permit arbitrary method names, fabricated inputs, or AI arithmetic. Resolve project inputs from approved records or explicit user assumptions; return missing-data questions rather than invent values. Ensure synthetic scenarios remain labelled as synthetic. For alternative scenarios, keep time, scope, price basis and loss definition consistent; probabilities must be mutually exclusive and exhaustive and sum to 100 if supplied. Evidence confidence is not a probability.

## Data availability and provenance

| Source | Status / use |
|---|---|
| ECB Data Portal | Implemented and locally tested: HICP (observed), SPF forecasts (euro-area proxy), deposit facility rate (context), country corporate borrowing rate (benchmark, not project debt rate). ECB responses cached with observation and retrieval metadata. |
| Eurostat `sts_copi_q` | Implemented and locally tested: residential construction producer-price YoY proxy; NOT grid-specific input, automatically applied inflation, or construction forecast. |
| Energy-Charts, ENTSO-E Transparency, JAO Core, ENTSOG | Team-reported existing integration: generation, load, price, flows, outages and cross-border capacity/constraints. Use team outputs; not independently retested in this workstream. |
| Elia Open Data, Ember, netztransparenz.de | Team-reported candidate data sources for balancing, redispatch and emissions; integration not confirmed. |
| World Bank Pink Sheet | Candidate copper/aluminium benchmark; no material-price API or procurement model added. |
| Elia investor relations, CREG, TYNDP, ACER | Candidate sources for approved project costs, debt terms, regulatory methodology, project benefit estimates and congestion benchmarks. Actual project-level inputs and regulatory revenue mechanics not yet integrated. |

ECB cache path defaults to `~/.cache/grideye/ecb`; override via `GRIDEYE_MACRO_CACHE_DIR`. Fresh cache 6h for FM, 24h other ECB series; limited fallback on temporary failures (48h FM, 168h others) with warning. Do not commit cache or secrets. Transfer cache privately if useful for laptop demo, or use explicit, labelled assumptions if APIs are unavailable. Eurostat currently does not use this cache. Explicit user-provided rates take precedence; long-term SPF may fill missing OPEX escalation as a constant proxy, not a grid-project inflation curve. ECB policy rate is not a borrowing rate or discount rate. Nominal cash flows require a compatible nominal discount rate.

## Tests, limitations and remaining work

Local Python 3.12 virtual environment, requirements installed. From repository root (Git Bash on Windows):

```bash
source apps/api/.venv/Scripts/activate
cd apps/api
python -m pytest -q --noconftest tests/test_finance_risk.py
cd ../..
```

Reported 10 passed in 0.19s; isolated funding API returned 200, invalid percentage 422 and unknown operation 404. Both finance routes verified in actual app route registry. Earlier local smoke tests covered other calculators and ECB/Eurostat retrieval. This does not constitute end-to-end testing or full regression coverage; full original test suite, macro failure cases, real permissions, persistence and deployed frontend remain to verify.

Important boundaries: no tax, debt cash flow or terminal value in unlevered NPV; no project-specific allowed revenue, regulatory true-ups, recovery timing, tariff allocation or actual shareholder loss calculation. Interest exposure uses simplified constant balances; not a debt-service schedule. Mitigation economics are conditional; security and regulatory duties remain independent. Do not aggregate project NPV loss, budget overrun, system cost, financing expense and societal impact without reconciling overlapping cash flows and perspectives. `create_scenario` still strips only delay fields for its stored baseline, `run_scenario` needs improved validation and engineering-scenario routing review; engine's own calculated baseline removes incremental risk changes. Do not overwrite historical finance-v1 results or label them v4. Update version references in `docs/DATA_MODEL.md` and calculation citation titles; coordinate shared-file changes with teammates. Handover is based on the 6 December repository snapshot plus subsequent user-reported code changes and test outputs, not the latest remote branch or deployed application.
