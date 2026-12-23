"""Request and response models of the scenario endpoints (TASKS.md T5.7).

* POST /v1/scenario/draft: rule drafts for an event or a request, with the trusted context that
  a Claude draft needs.
* POST /v1/scenario/followup: one scenario with the change that a follow-up message asks for.
* POST /v1/scenario/check: the drafts of another drafter (Claude, TASKS.md T6.6) as proposals. A
  draft that is not a valid spec, or that names an asset that the grid model does not have, is
  refused with its reason.
* POST /v1/scenario/run: the result of one spec (`engine.scenario.run`).
* POST /v1/scenario/zonal: the zonal market model of one spec (`engine.scenario.zonal`).
* POST /v1/scenario/flows (since engine-0.9.0; `flow-field-v2` since engine-0.10.0): every line
  of the grid model for one spec, for a map that plays the scenario (`engine.scenario.flows`,
  `engine.grid.flow_field`). The body is the body of /v1/scenario/run. The answer has, from the
  same two load flows as the run (`dcflow-gridkit-v5`):
  - `lines`: columns with one position for each line of the synchronous model: `id`, `from_bus`,
    `to_bus`, `base_mw` and `risk_mw` (positive from the first bus to the second),
    `base_loading_pct`, `risk_loading_pct` and `state` (out, overload by `materiality-v1`, watch
    by `grid-risk-v1`, derated, none). No geometry: the caller joins `data/grid.json` by line ID
    and bus pair, because the line ID 5392 is there two times (Stuttgart and Zeebrugge);
  - `cut_off`: the substations cut off from the grid, with the load cut off, the load that
    `backfeed-v1` moves and the load that stays unserved; `backfeed`: the substations that take
    over that load;
  - `plants`: the plants whose output changes by 1 MW or more (at most 60, lost plants always),
    and `countries`: the rise, the fall, the lost output and the extra import of each country;
  - `lost_link`: the two ends of an HVDC link that an interconnector outage takes out;
  - `summary`, which agrees with the run: lines out, new overloads, unserved MW.
  A price or policy shock and a project delay have no load flow: HTTP 422.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from engine.grid import dcflow
from engine.grid.network import FREE_HEADROOM_PCT
from engine.models import ILLUSTRATIVE_SCREENING_DEFAULT, Assumption, EngineResponse
from engine.scenario import builder, drafter
from engine.scenario.context import EventContext, TrackedProject
from engine.scenario.spec import (
    SPEC_VERSION,
    ScenarioSpec,
    ScenarioType,
    spec_hash,
    validate_spec,
)


class ScenarioDraftRequest(BaseModel):
    """Input of POST /v1/scenario/draft: an event, a request text, or the two together."""

    model_config = ConfigDict(extra="forbid")

    text: str | None = Field(default=None, max_length=2000, description="Plain-language request.")
    event: EventContext | None = None
    projects: list[TrackedProject] = Field(default_factory=list, max_length=100)
    limit: int = Field(default=3, ge=1, le=6, description="Largest number of drafts.")

    @model_validator(mode="after")
    def _needs_input(self) -> ScenarioDraftRequest:
        if self.event is None and not (self.text or "").strip():
            msg = "Give an event or a text."
            raise ValueError(msg)
        return self


class ScenarioDraftResponse(EngineResponse):
    """Response of POST /v1/scenario/draft (`scenario-drafter-v1`). Drafts are inputs only."""

    model_version: str = drafter.DRAFTER_VERSION
    spec_version: str = SPEC_VERSION
    drafted_by: str
    classified_as: ScenarioType
    proposals: list[drafter.Proposal]
    exposure: builder.Exposure | None = Field(
        description="What the grid model has near the event. Null: the event has no precise point."
    )
    context: drafter.DraftContext
    note: str


class ScenarioFollowupRequest(BaseModel):
    """Input of POST /v1/scenario/followup."""

    model_config = ConfigDict(extra="forbid")

    spec: ScenarioSpec
    message: str = Field(min_length=2, max_length=2000)


class ScenarioFollowupResponse(EngineResponse):
    """Response of POST /v1/scenario/followup (`scenario-drafter-v1`)."""

    model_version: str = drafter.DRAFTER_VERSION
    spec_version: str = SPEC_VERSION
    drafted_by: str = "rules"
    proposal: drafter.Proposal


class ScenarioCheckRequest(BaseModel):
    """Input of POST /v1/scenario/check: drafts that the rules of this engine did not write."""

    model_config = ConfigDict(extra="forbid")

    specs: list[dict[str, Any]] = Field(
        min_length=1, max_length=6, description="Draft specs. Each one is checked on its own."
    )
    projects: list[TrackedProject] = Field(default_factory=list, max_length=100)


class RefusedDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    index: int = Field(description="Position of the draft in `specs`, from 0.")
    reason: str


class ScenarioCheckResponse(EngineResponse):
    """Response of POST /v1/scenario/check. A refused draft never becomes a proposal."""

    spec_version: str = SPEC_VERSION
    proposals: list[drafter.Proposal]
    refused: list[RefusedDraft]


def _draft_assumptions() -> list[Assumption]:
    return [
        Assumption(
            name="default_site_load",
            value=drafter.DEFAULT_SITE_MW,
            unit="MW",
            source=ILLUSTRATIVE_SCREENING_DEFAULT,
        ),
        Assumption(
            name="default_load_factor",
            value=drafter.DEFAULT_LOAD_FACTOR,
            unit="share of the connected MW",
            source=ILLUSTRATIVE_SCREENING_DEFAULT,
        ),
        Assumption(
            name="free_headroom_of_each_line",
            value=FREE_HEADROOM_PCT,
            unit="% of the thermal rating",
            source=ILLUSTRATIVE_SCREENING_DEFAULT,
        ),
        Assumption(
            name="co2_price_presets",
            value=" / ".join(f"{v:g}" for v in drafter.CO2_PRESETS_EUR_T),
            unit="EUR/t",
            source=ILLUSTRATIVE_SCREENING_DEFAULT,
        ),
    ]


def draft(req: ScenarioDraftRequest) -> ScenarioDraftResponse:
    result = drafter.propose(req.text, req.event, req.projects, req.limit)
    return ScenarioDraftResponse(
        assumptions=_draft_assumptions(),
        drafted_by=result.drafted_by,
        classified_as=result.classified_as,
        proposals=result.proposals,
        exposure=result.exposure,
        context=result.context,
        note=result.note,
    )


def follow_up(req: ScenarioFollowupRequest) -> ScenarioFollowupResponse:
    spec = drafter.followup(req.spec, req.message)
    return ScenarioFollowupResponse(assumptions=_draft_assumptions(), proposal=drafter.card(spec))


def _refuse_unknown_assets(spec: ScenarioSpec, project_keys: set[str]) -> None:
    """`ValueError` when the spec names a line, a substation, a plant or a project that the
    grid model or the request does not have. A drafter must not invent an asset."""
    if spec.type == "outage":
        p = spec.params
        dcflow.check_targets(
            dcflow.FlowCase(
                disruption=p.disruption,
                line_id=p.line_id,
                bus_id=p.bus_id,
                plant_name=p.plant_name,
                capacity_reduction_pct=(
                    p.capacity_reduction_pct if p.capacity_reduction_pct is not None else 50.0
                ),
                country=p.country,
                mw=p.mw,
                interconnector=p.interconnector,
            )
        )
    elif spec.type == "winter_stress":
        dcflow.check_targets(dcflow.FlowCase(lost_plant_names=tuple(spec.params.plants_out)))
    elif spec.type == "project_delay" and spec.params.project_key not in project_keys:
        msg = f"Not a tracked project: {spec.params.project_key}"
        raise ValueError(msg)


def check(req: ScenarioCheckRequest) -> ScenarioCheckResponse:
    project_keys = {project.key for project in req.projects}
    proposals: list[drafter.Proposal] = []
    refused: list[RefusedDraft] = []
    seen: set[str] = set()
    for index, data in enumerate(req.specs):
        try:
            spec = validate_spec(data)
            _refuse_unknown_assets(spec, project_keys)
        except ValidationError as error:
            first = error.errors()[0]
            field = ".".join(str(part) for part in first["loc"] if part != "spec")
            refused.append(RefusedDraft(index=index, reason=f"{field}: {first['msg']}"[:300]))
            continue
        except ValueError as error:
            refused.append(RefusedDraft(index=index, reason=str(error)[:300]))
            continue
        digest = spec_hash(spec)
        if digest in seen:
            refused.append(RefusedDraft(index=index, reason="The same inputs as an earlier draft."))
            continue
        seen.add(digest)
        proposals.append(drafter.card(spec))
    return ScenarioCheckResponse(
        assumptions=_draft_assumptions(), proposals=proposals, refused=refused
    )
