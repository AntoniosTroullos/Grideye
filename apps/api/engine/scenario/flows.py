"""Every line of the grid model for one scenario (POST /v1/scenario/flows, `flow-field-v2`).

The same body as POST /v1/scenario/run, so a caller can ask for the flow field of the scenario
that it ran: the map plays a stored run and needs the flow of each line, not only the rows of the
run result. The load-flow case is the case of the run (`engine.scenario.run._flow_case`), so the
field agrees with a run of the same engine version and the same request. The field itself is in
`engine.grid.flow_field`.

A price or policy shock and a project delay have no load flow: the endpoint refuses them.
"""

from __future__ import annotations

from pydantic import Field

from engine.grid import dcflow, flow_field, physics
from engine.models import EngineResponse
from engine.scenario.run import ScenarioRunRequest, _flow_case
from engine.scenario.spec import TYPE_LABELS, spec_hash


class ScenarioFlowsRequest(ScenarioRunRequest):
    """Input of POST /v1/scenario/flows: the body of /v1/scenario/run."""


class ScenarioFlowFieldResponse(EngineResponse):
    """Response of POST /v1/scenario/flows (`flow-field-v2`): the baseline against the risk
    case on every line of the grid model, with the substations and the plants that change."""

    model_version: str = flow_field.FLOW_FIELD_VERSION
    load_flow_version: str = dcflow.DCFLOW_VERSION
    spec_hash: str
    watch_pct: float = Field(
        default=physics.N1_WATCH_PCT,
        description="Loading from which a line is on the N-1 watch list (grid-risk-v1).",
    )
    overload_pct: float = Field(
        default=dcflow.OVERLOAD_PCT, description="Loading above which a line is overloaded."
    )
    lines: flow_field.FlowLines
    cut_off: list[flow_field.CutOffSubstation] = Field(
        description="Substations cut off from the grid, the largest cut-off load first."
    )
    backfeed: list[flow_field.BackfeedSubstation] = Field(
        description="Live substations that take over cut-off load (backfeed-v1)."
    )
    plants: list[flow_field.PlantChange] = Field(
        description=(
            f"Plants whose output changes by {flow_field.PLANT_MIN_DELTA_MW:g} MW or more, the "
            f"largest change first, at most {flow_field.PLANT_LIMIT}. Lost plants are always in "
            "the list."
        )
    )
    countries: list[flow_field.CountryDispatch] = Field(
        description="The answer of the plants of each country. Only countries with a change."
    )
    lost_link: flow_field.LostLink | None = Field(
        description="The link or border of an interconnector outage. Null for the other cases."
    )
    summary: flow_field.FlowFieldSummary
    weather: str | None = Field(
        default=None,
        description=(
            "The weather forecast that set wind, solar and the temperature effect on the load "
            "(weather-flow-v2), or null: the annual table and the conditions. A run that an "
            "engine before engine-0.8.0 stored did not use the forecast: its rows then differ "
            "from this field."
        ),
    )
    limitations: list[str]


def run(body: ScenarioFlowsRequest) -> ScenarioFlowFieldResponse:
    """The flow field of one spec. `ValueError` when the spec has no load flow, or names an
    asset that is not in the grid model."""
    spec = body.spec
    case, _sites = _flow_case(spec, body.grid, body.weather)
    if case is None:
        msg = (
            f"A scenario of the type '{TYPE_LABELS[spec.type]}' has no load flow, so it has no "
            "line flows. Only an outage, a large load, a winter stress and a solar surplus do."
        )
        raise ValueError(msg)
    field = flow_field.build(case)
    return ScenarioFlowFieldResponse(
        spec_hash=spec_hash(spec),
        assumptions=dcflow.assumptions(case),
        lines=field.lines,
        cut_off=field.cut_off,
        backfeed=field.backfeed,
        plants=field.plants,
        countries=field.countries,
        lost_link=field.lost_link,
        summary=field.summary,
        weather=field.result.weather,
        limitations=field.result.limitations,
    )
