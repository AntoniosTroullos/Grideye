"""Scenario spec (`scenario-spec-v3`): the one contract between a drafter, the engines and the UI.

Port of the reference project's `scenarios/spec.py` (`scenario-spec-v2`, TASKS.md T5.7).

Each scenario is one `ScenarioSpec`, whoever wrote it (Claude, the rules or a person). The spec
holds inputs only. The engines calculate the numbers of a result. `why` records where each field
came from (the event, the text or a default), so that the UI can show it and a person can
correct it before the run.

Changes against the reference `scenario-spec-v2` (this is why the version is v3):
* `event_id` is the GRIDEYE event ID (a UUID string).
* The type `asset_economics` is not here: it needs the prices of a solved zonal market model.
* The fields that only the zonal market model used are not here (`demand_growth_pct`,
  `tyndp_scenario`, `target_year`, `export_limit_factor`). They come back with TASKS.md T5.6.
* A project delay is at most 6 years, the limit of `delay-cost-v1`.
* A line derate is less than 100 %. A derate of 100 % is a line outage.
"""

from __future__ import annotations

import hashlib
import json
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from engine.grid.dcflow import Conditions

SPEC_VERSION = "scenario-spec-v3"

ScenarioType = Literal[
    "outage", "large_load", "price_policy", "project_delay", "winter_stress", "solar_surplus"
]
TYPE_LABELS: dict[ScenarioType, str] = {
    "outage": "Line, substation or plant outage",
    "large_load": "New large load",
    "price_policy": "Price or policy shock",
    "project_delay": "Project delay",
    "winter_stress": "Winter stress",
    "solar_surplus": "Solar surplus",
}
LegalStage = Literal["draft_proposal", "consultation", "adopted", "in_force"]
OutageDisruption = Literal[
    "line_outage",
    "line_derate",
    "substation_outage",
    "plant_outage",
    "generation_trip",
    "interconnector_outage",
]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --- one parameter block for each type ---------------------------------------------------------


class OutageParams(_Strict):
    """The inputs of one disruption of the DC load flow (`dcflow-gridkit-v5`)."""

    disruption: OutageDisruption
    line_id: int | None = Field(default=None, description="Line ID of the grid model.")
    bus_id: int | None = Field(default=None, description="Bus ID of a substation of the model.")
    plant_name: str | None = Field(default=None, max_length=200)
    capacity_reduction_pct: float | None = Field(
        default=None, ge=0, lt=100, description="For line_derate. 100 % is a line outage."
    )
    country: str | None = Field(default=None, max_length=2, description="For generation_trip.")
    mw: float | None = Field(
        default=None,
        gt=0,
        le=50000,
        description="For generation_trip; for interconnector_outage, the import lost (optional).",
    )
    interconnector: str | None = Field(
        default=None,
        max_length=40,
        description=(
            "For interconnector_outage: BE-GB (Nemo), BE-DE (ALEGrO), NL-GB (BritNed), FR-GB (IFA) "
            "or an AC border (BE-NL, BE-FR, BE-LU, DE-NL, DE-FR, DE-PL, DE-CZ)."
        ),
    )


class LoadSite(_Strict):
    name: str = Field(min_length=1, max_length=200)
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    country: str = Field(min_length=2, max_length=2)
    mw: float = Field(gt=0, le=5000, description="Connected capacity of the site.")


class LargeLoadParams(_Strict):
    kind: Literal["data_centre", "electrolyser", "industry", "other"] = "data_centre"
    sites: list[LoadSite] = Field(min_length=1, max_length=20)
    load_factor: float = Field(
        default=0.9, gt=0, le=1, description="Average share of the connected MW that a site draws."
    )
    online_year: int | None = Field(default=None, ge=2025, le=2050)


class PricePolicyParams(_Strict):
    co2_eur_t: float | None = Field(
        default=None,
        ge=0,
        le=1000,
        description=(
            "EU ETS price. The marginal costs of the market model hold CO2 at 75 EUR/t; the "
            "risk case adds the difference."
        ),
    )
    gas_price_factor: float | None = Field(
        default=None,
        gt=0,
        le=10,
        description=(
            "Multiple of the gas cost of the market model (85 EUR/MWh with CO2 at 75 EUR/t)."
        ),
    )
    legal_stage: LegalStage | None = Field(
        default=None, description="Legal stage of the policy that started the scenario, if any."
    )


class ProjectDelayParams(_Strict):
    project_key: str = Field(min_length=1, max_length=100, description="Tracked project key.")
    delay_years: float = Field(gt=0, le=6)


class WinterStressParams(_Strict):
    plants_out: list[str] = Field(default_factory=list, max_length=20)
    demand_factor: float = Field(default=1.15, gt=0.5, le=1.5, description="x the base load.")
    wind_factor: float = Field(default=0.2, ge=0, le=2, description="x the typical wind output.")


class SolarSurplusParams(_Strict):
    solar_factor: float = Field(
        default=1.5, ge=0, le=5, description="x the solar output of a sunny hour."
    )
    demand_factor: float = Field(default=0.85, gt=0.5, le=1.5, description="x the base load.")


# --- the spec ----------------------------------------------------------------------------------


class _Common(_Strict):
    title: str = Field(min_length=1, max_length=300)
    duration_hours: float = Field(default=24, gt=0, le=24 * 365)
    conditions: Conditions = "normal"
    event_id: str | None = Field(default=None, max_length=64)
    why: dict[str, str] = Field(
        default_factory=dict, description="Field name -> where its value came from."
    )


class OutageSpec(_Common):
    type: Literal["outage"] = "outage"
    params: OutageParams


class LargeLoadSpec(_Common):
    type: Literal["large_load"] = "large_load"
    params: LargeLoadParams


class PricePolicySpec(_Common):
    type: Literal["price_policy"] = "price_policy"
    params: PricePolicyParams


class ProjectDelaySpec(_Common):
    type: Literal["project_delay"] = "project_delay"
    params: ProjectDelayParams


class WinterStressSpec(_Common):
    type: Literal["winter_stress"] = "winter_stress"
    params: WinterStressParams


class SolarSurplusSpec(_Common):
    type: Literal["solar_surplus"] = "solar_surplus"
    params: SolarSurplusParams


ScenarioSpec = Annotated[
    OutageSpec
    | LargeLoadSpec
    | PricePolicySpec
    | ProjectDelaySpec
    | WinterStressSpec
    | SolarSurplusSpec,
    Field(discriminator="type"),
]


class SpecEnvelope(BaseModel):
    spec: ScenarioSpec


def validate_spec(data: object) -> ScenarioSpec:
    """A valid spec, or `pydantic.ValidationError`. A bad draft is rejected: it never runs."""
    return SpecEnvelope.model_validate({"spec": data}).spec


def spec_hash(spec: ScenarioSpec) -> str:
    """Stable SHA-256 of the inputs that change the result. `title`, `why` and `event_id` are
    not part of it, so the same scenario has the same hash, whoever drafted it."""
    data = spec.model_dump(mode="json", exclude={"title", "why", "event_id"})
    text = json.dumps(data, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()
