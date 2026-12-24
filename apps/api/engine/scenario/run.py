"""Run a scenario spec on the engines and make its result (`scenario-engine-v3`).

Port of the reference project's `scenarios/engine.py` (`scenario-engine-v1`, TASKS.md T5.7).

The source of each output:
1. the DC load flow on the grid model (`dcflow-gridkit-v5`) for the types that it can express;
   since engine-0.8.0 an outage or a large load with the conditions "normal" takes the wind, the
   sun and the temperature from the weather forecast of its hours (`weather-flow-v2`);
2. the zonal PyPSA market model (`zonal-pypsa-v2`) for the price change of a price or policy
   shock, solved hour by hour over the duration of the scenario (at most one week);
3. the delay finance model (`delay-cost-v1`) for a project delay;
4. if no engine gives an output, its value is null and a note says why.

The costs come from `elia-cost-v3`. Each output has its unit, its definition and the engine
that made it. The inputs of the person are the truth: each cost is for the duration of the
spec.

Changes against the reference (v2):
* A winter stress and a solar surplus use their own demand, wind and solar factors in the load
  flow. In the reference, three drafts with different factors gave the same load-flow result.
* A project delay gets the cost of the delay from `delay-cost-v1` (illustrative defaults).
* The engine reads no database: the caller sends the event, the stored load and the projects.

Changes against v2 (this is why the version is v3):
* A price shock gets its price change from the market model, not from the rule of thumb
  `merit-order-rule-v1` ((CO2 - 75) x 0.37, the same change in each zone). The response holds
  the market model (`market`), so the caller can show the same solve and need not solve again.
* The cost of a price shock is for the duration of the spec, not always for one year.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from engine.delay import ProjectKind
from engine.finance import FINANCE_MODEL_VERSION, FinanceCompareRequest, compare_finance
from engine.grid import dcflow, weather_flow, zonal
from engine.grid.network import network
from engine.models import (
    ILLUSTRATIVE_SCREENING_DEFAULT,
    SOURCE_REQUEST,
    Assumption,
    EngineResponse,
)
from engine.scenario import actions, costs, market
from engine.scenario.context import EventContext, GridContext, TrackedProject
from engine.scenario.spec import (
    SPEC_VERSION,
    TYPE_LABELS,
    ScenarioSpec,
    ScenarioType,
    spec_hash,
)

SCENARIO_ENGINE_VERSION = "scenario-engine-v3"
PRICE_NOTE = (
    "Redispatch at the new price is left out until the yearly redispatch volume of Elia has a "
    "source."
)

DEFINITIONS: dict[str, tuple[str, str]] = {
    "elia_cost_eur": (
        "EUR",
        "Operating cost for Elia from elia-cost-v3: redispatch + unserved energy at the value of "
        "lost load + grid-loss purchases, over the scenario duration. One-off capex "
        "(reinforcement, new connections) is shown next to it and is never added to it. Each "
        "item has its formula and its source.",
    ),
    "overloaded_lines": (
        "lines",
        "Lines above 100 % of their typical thermal rating in the scenario that were not "
        "overloaded in the baseline (DC load flow).",
    ),
    "unserved_mwh": ("MWh", "Demand that the modelled grid cannot supply over the duration."),
    "price_change_eur_mwh": (
        "EUR/MWh",
        "Change of the average day-ahead price of a zone against the base case, from the zonal "
        "market model (zonal-pypsa-v2) over the solved hours of the scenario. Model output, not "
        "a forecast.",
    ),
    "tariff_eur_mwh": (
        "EUR/MWh",
        "Effect on the Belgian transmission tariffs: annuity of the one-off capex (reinforcement "
        "and new connections) / Belgian offtake of one year (elia-cost-v3).",
    ),
}


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NumberOutput(_Model):
    value: float | None
    unit: str
    definition: str
    engine: str | None = Field(description="The engine that made the value. Null: no value.")


class EliaCostOutput(NumberOutput):
    breakdown: list[costs.CostItem]
    one_off_capex_eur: float | None
    period_hours: float


class OverloadedLine(_Model):
    id: int
    name: str
    kv: int | None
    loading_pct: float
    base_loading_pct: float
    coords: list[list[float]]


class OverloadedLinesOutput(_Model):
    value: list[OverloadedLine] | None
    unit: str
    definition: str
    engine: str | None


class PriceChangeOutput(_Model):
    value: dict[str, float] | None = Field(description="Zone -> change in EUR/MWh.")
    unit: str
    definition: str
    engine: str | None
    formula: str | None


class ScenarioOutputs(_Model):
    elia_cost_eur: EliaCostOutput
    overloaded_lines: OverloadedLinesOutput
    unserved_mwh: NumberOutput
    price_change_eur_mwh: PriceChangeOutput
    tariff_eur_mwh: NumberOutput


class SiteResult(_Model):
    """One new load with the substation of the model that it connects to."""

    name: str
    country: str
    mw: float
    drawn_mw: float
    substation: str
    kv: int
    lat: float
    lon: float


class DelayFinance(_Model):
    """Cost of a project delay from `delay-cost-v1`, with illustrative defaults for the project
    budget. These are not budgets of Elia Group."""

    model_version: str = FINANCE_MODEL_VERSION
    origin: str = ILLUSTRATIVE_SCREENING_DEFAULT
    project_key: str
    project_name: str | None
    project_kind: ProjectKind
    delay_months: float
    baseline_npv_m_eur: float
    unmitigated_npv_m_eur: float
    mitigated_npv_m_eur: float
    npv_loss_m_eur: float
    capex_overrun_m_eur: float
    delay_carrying_m_eur: float
    mitigation_benefit_cost_ratio: float | None


class ScenarioRunRequest(_Model):
    """Input of POST /v1/scenario/run."""

    spec: ScenarioSpec
    event: EventContext | None = Field(
        default=None, description="The event that started the scenario, if any."
    )
    grid: GridContext = Field(default_factory=GridContext)
    projects: list[TrackedProject] = Field(default_factory=list, max_length=100)
    weather: zonal.WeatherForecast | None = Field(
        default=None,
        description=(
            "Hourly weather forecast for the hours of the scenario (weather-drive-v2). The market "
            "model uses it: in the run for a price or policy shock, and on POST /v1/scenario/zonal."
            " Since engine-0.8.0 the DC load flow of an outage or a large load with the conditions "
            "'normal' also uses it: the mean over the hours (weather-flow-v2)."
        ),
    )


class ScenarioRunResponse(EngineResponse):
    """Response of POST /v1/scenario/run (`scenario-engine-v3`)."""

    model_version: str = SCENARIO_ENGINE_VERSION
    spec_version: str = SPEC_VERSION
    type: ScenarioType
    type_label: str
    title: str
    spec: ScenarioSpec
    spec_hash: str
    engines: list[str]
    headline: str
    outputs: ScenarioOutputs
    sites: list[SiteResult]
    load_flow: dcflow.LoadFlowResult | None
    delay_finance: DelayFinance | None
    actions: actions.ScenarioActions
    notes: list[str]
    market: zonal.ZonalResponse | None = Field(
        default=None,
        description=(
            "The zonal market model that gave the price change of a price or policy shock "
            "(zonal-pypsa-v2). Null for the other types: POST /v1/scenario/zonal solves them."
        ),
    )


def _flow_case(
    spec: ScenarioSpec, grid: GridContext, weather: zonal.WeatherForecast | None = None
) -> tuple[dcflow.FlowCase | None, list[SiteResult]]:
    """The load-flow case of the types that the load flow can express. An outage or a large load
    with the conditions "normal" takes the weather forecast of its hours (`weather-flow-v2`); a
    condition that the person names is the what-if and keeps the table."""
    live = {cc.upper(): mw for cc, mw in grid.live_load_mw.items()}
    flow_weather = (
        weather_flow.flow_weather(weather, spec.duration_hours, live)
        if weather is not None and spec.conditions == "normal"
        else None
    )
    if spec.type == "outage":
        p = spec.params
        return (
            dcflow.FlowCase(
                disruption=p.disruption,
                duration_hours=spec.duration_hours,
                conditions=spec.conditions,
                line_id=p.line_id,
                bus_id=p.bus_id,
                plant_name=p.plant_name,
                capacity_reduction_pct=(
                    p.capacity_reduction_pct if p.capacity_reduction_pct is not None else 50.0
                ),
                country=p.country,
                mw=p.mw,
                interconnector=p.interconnector,
                live_load_mw=live,
                weather=flow_weather,
            ),
            [],
        )
    if spec.type == "large_load":
        net = network()
        loads: list[tuple[int, float]] = []
        sites: list[SiteResult] = []
        for site in spec.params.sites:
            b = net.nearest_bus(site.lat, site.lon, min_kv=220)
            if b is None:
                continue
            drawn = site.mw * spec.params.load_factor
            loads.append((b, drawn))
            sites.append(
                SiteResult(
                    name=site.name,
                    country=site.country,
                    mw=site.mw,
                    drawn_mw=round(drawn, 1),
                    substation=net.buses[b]["name"],
                    kv=net.buses[b]["kv"],
                    lat=site.lat,
                    lon=site.lon,
                )
            )
        return (
            dcflow.FlowCase(
                duration_hours=spec.duration_hours,
                conditions=spec.conditions,
                extra_loads=tuple(loads),
                live_load_mw=live,
                weather=flow_weather,
            ),
            sites,
        )
    if spec.type == "winter_stress":
        return (
            dcflow.FlowCase(
                duration_hours=spec.duration_hours,
                lost_plant_names=tuple(spec.params.plants_out),
                demand_factor=spec.params.demand_factor,
                availability_factors={"Wind": spec.params.wind_factor},
                live_load_mw=live,
                season="winter",
            ),
            [],
        )
    if spec.type == "solar_surplus":
        return (
            dcflow.FlowCase(
                duration_hours=spec.duration_hours,
                conditions="high_solar",
                demand_factor=spec.params.demand_factor,
                availability_factors={"Solar": spec.params.solar_factor},
                live_load_mw=live,
            ),
            [],
        )
    return None, []


def _market_price(
    req: ScenarioRunRequest,
) -> tuple[zonal.ZonalResponse | None, str | None]:
    """The market model of a price or policy shock, or (None, reason) when the spec gives no
    price input."""
    if req.spec.type != "price_policy":
        return None, None
    zreq, reason = market.to_request(req.spec, req.grid, req.weather)
    if zreq is None:
        return None, reason
    return zonal.respond(zreq), None


def _hourly_change(result: zonal.ZonalResult, zone: str) -> list[float]:
    """Risk-case price minus baseline price of a zone, for each solved hour."""
    base = next(z for z in result.baseline.zones if z.zone == zone)
    risk = next(z for z in result.risk.zones if z.zone == zone)
    return [
        r - b for r, b in zip(risk.hourly_price_eur_mwh, base.hourly_price_eur_mwh, strict=True)
    ]


def _delay_finance(
    spec: ScenarioSpec, projects: list[TrackedProject]
) -> tuple[DelayFinance | None, list[Assumption]]:
    if spec.type != "project_delay":
        return None, []
    project = next((p for p in projects if p.key == spec.params.project_key), None)
    kind: ProjectKind = project.kind if project is not None else "onshore_line"
    months = spec.params.delay_years * 12
    result = compare_finance(FinanceCompareRequest(project_kind=kind, delay_months=months))
    delta = result.delta_unmitigated_vs_baseline
    finance = DelayFinance(
        project_key=spec.params.project_key,
        project_name=project.name if project is not None else None,
        project_kind=kind,
        delay_months=months,
        baseline_npv_m_eur=result.baseline.npv_m_eur,
        unmitigated_npv_m_eur=result.unmitigated.npv_m_eur,
        mitigated_npv_m_eur=result.mitigated.npv_m_eur,
        npv_loss_m_eur=delta.npv_loss_m_eur,
        capex_overrun_m_eur=delta.capex_overrun_m_eur,
        delay_carrying_m_eur=delta.delay_carrying_m_eur,
        mitigation_benefit_cost_ratio=result.mitigation_analysis.benefit_cost_ratio,
    )
    return finance, result.assumptions


def _eur_text(value: float) -> str:
    """A cost in a headline: `EUR 10.2m`, `EUR 160,000`, `EUR 420`. A small cost is still shown."""
    if abs(value) >= 1e6:
        return f"EUR {value / 1e6:,.1f}m"
    if abs(value) >= 1e3:
        return f"EUR {round(value, -3):,.0f}"
    return f"EUR {value:,.0f}"


def _headline(
    spec: ScenarioSpec,
    lines: list[OverloadedLine] | None,
    cost: costs.CostResult,
    price: dict[str, float] | None,
    unserved: float | None,
    finance: DelayFinance | None,
) -> str:
    parts: list[str] = []
    if lines is not None:
        parts.append(f"{len(lines)} line{'s' if len(lines) != 1 else ''} newly overloaded")
    if cost.elia_cost_eur is not None:
        period = "a year" if cost.period_hours == 8760 else f"{cost.period_hours:g} h"
        if cost.elia_cost_eur == 0:
            parts.append("no operating cost for the grid operator")
        else:
            parts.append(f"about {_eur_text(cost.elia_cost_eur)} for the grid operator over {period}")
    if cost.one_off_capex_eur:
        parts.append(f"EUR {cost.one_off_capex_eur / 1e6:,.0f}m one-off grid capex")
    if price:
        top = max(price, key=lambda zone: abs(price[zone]))
        parts.append(
            f"largest price change in {zonal.ZONE_LABEL.get(top, top)}: {price[top]:+.1f} EUR/MWh"
        )
    if unserved:
        parts.append(f"{unserved:,.0f} MWh unserved")
    if finance is not None:
        parts.append(
            f"NPV loss of about EUR {finance.npv_loss_m_eur:,.0f}m with illustrative project "
            "defaults"
        )
    if not parts:
        return f"{TYPE_LABELS[spec.type]}: no engine gives a result for these inputs."
    return f"{spec.title}: {', '.join(parts)}."


def run(req: ScenarioRunRequest) -> ScenarioRunResponse:
    """The result of one spec. `ValueError` when the spec names an asset that is not in the
    grid model."""
    spec = req.spec
    engines: list[str] = []
    notes: list[str] = []
    assumptions: list[Assumption] = []

    case, sites = _flow_case(spec, req.grid, req.weather)
    flow = dcflow.run(case) if case is not None else None
    if case is not None:
        engines.append(dcflow.DCFLOW_VERSION)
        assumptions += dcflow.assumptions(case)
        if case.weather is not None:
            engines.append(dcflow.WEATHER_FLOW_VERSION)
            assumptions += weather_flow.assumptions(case.weather)
        elif req.weather is not None and spec.type in ("outage", "large_load"):
            notes.append(
                f"The conditions '{spec.conditions}' of the spec set the wind, the solar output "
                "and the demand of the load flow. The weather forecast drives only the market "
                "model."
            )
    if spec.type in ("winter_stress", "solar_surplus"):
        notes.append(
            "This scenario type sets its own demand, wind and solar factors. The 'conditions' "
            "field is not used."
        )

    market_response, no_market = _market_price(req)
    market_result = market_response.result if market_response is not None else None
    price: dict[str, float] | None = None
    price_formula: str | None = None
    loss_price: costs.LossPriceChange | None = None
    if no_market:
        notes.append(no_market)
    if market_response is not None and market_result is not None:
        engines.append(zonal.ZONAL_VERSION)
        price = {
            c.zone: round(c.avg_price_change_eur_mwh, 1)
            for c in market_result.changes
            if c.zone in zonal.ZONES
        }
        price_formula = (
            f"Average day-ahead price of the risk case minus the baseline, in the zonal market "
            f"model ({zonal.ZONAL_VERSION}) over {market_result.hours} h: "
            + "; ".join(market_result.applied)
        )
        loss_price = costs.LossPriceChange(
            hourly_eur_mwh=_hourly_change(market_result, "BE"), model=zonal.ZONAL_VERSION
        )
        notes.append(PRICE_NOTE)
        notes += market_result.limitations
        assumptions += market_response.assumptions

    cost = costs.compute(
        flow,
        spec.duration_hours,
        connections=len(sites),
        loss_price=loss_price,
        be_average_load_mw=req.grid.be_average_load_mw,
    )
    engines.append(costs.COST_VERSION)
    notes += cost.notes
    assumptions += costs.assumptions(cost, req.grid.be_average_load_mw)

    finance, finance_assumptions = _delay_finance(spec, req.projects)
    if finance is not None:
        engines.append(FINANCE_MODEL_VERSION)
        assumptions += finance_assumptions
        notes.append(
            "The cost of the delay uses illustrative defaults for the budget, the revenue and "
            "the discount rate of the project kind. They are not budgets of a grid operator. The "
            "grid model does not contain planned lines, so the delay gives no load-flow result."
        )
    assumptions.append(
        Assumption(name="duration", value=spec.duration_hours, unit="h", source=SOURCE_REQUEST)
    )

    lines = (
        [
            OverloadedLine(
                id=r.id,
                name=r.name,
                kv=r.kv,
                loading_pct=r.risk_loading_pct,
                base_loading_pct=r.base_loading_pct,
                coords=r.coords,
            )
            for r in flow.new_overloads
        ]
        if flow is not None
        else None
    )
    unserved = flow.unserved_mwh if flow is not None else None

    def out(key: str, value: float | None, engine: str) -> NumberOutput:
        unit, definition = DEFINITIONS[key]
        return NumberOutput(
            value=value,
            unit=unit,
            definition=definition,
            engine=engine if value is not None else None,
        )

    outputs = ScenarioOutputs(
        elia_cost_eur=EliaCostOutput(
            **out("elia_cost_eur", cost.elia_cost_eur, costs.COST_VERSION).model_dump(),
            breakdown=cost.breakdown,
            one_off_capex_eur=cost.one_off_capex_eur,
            period_hours=cost.period_hours,
        ),
        overloaded_lines=OverloadedLinesOutput(
            value=lines,
            unit=DEFINITIONS["overloaded_lines"][0],
            definition=DEFINITIONS["overloaded_lines"][1],
            engine=dcflow.DCFLOW_VERSION if lines is not None else None,
        ),
        unserved_mwh=out("unserved_mwh", unserved, dcflow.DCFLOW_VERSION),
        price_change_eur_mwh=PriceChangeOutput(
            value=price,
            unit=DEFINITIONS["price_change_eur_mwh"][0],
            definition=DEFINITIONS["price_change_eur_mwh"][1],
            engine=zonal.ZONAL_VERSION if price is not None else None,
            formula=price_formula,
        ),
        tariff_eur_mwh=out("tariff_eur_mwh", cost.tariff_eur_mwh, costs.COST_VERSION),
    )
    recommended = actions.recommend(
        spec,
        actions.ActionInputs(
            breakdown=cost.breakdown,
            overloads=[
                actions.OverloadName(name=r.name, kv=r.kv, loading_pct=r.loading_pct)
                for r in lines or []
            ],
            unserved_mwh=unserved or 0.0,
            trip=flow.generation_trip if flow is not None else None,
        ),
        req.event,
    )
    engines.append(actions.ACTIONS_VERSION)
    return ScenarioRunResponse(
        assumptions=assumptions,
        type=spec.type,
        type_label=TYPE_LABELS[spec.type],
        title=spec.title,
        spec=spec,
        spec_hash=spec_hash(spec),
        engines=list(dict.fromkeys(engines)),
        headline=_headline(spec, lines, cost, price, unserved, finance),
        outputs=outputs,
        sites=sites,
        load_flow=flow,
        delay_finance=finance,
        actions=recommended,
        notes=list(dict.fromkeys(notes)),
        market=market_response,
    )
