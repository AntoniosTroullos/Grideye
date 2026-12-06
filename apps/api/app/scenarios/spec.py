"""Scenario spec (``scenario-spec-v2``): the one contract between the scenario drafter, the engines and the UI.

Every scenario, whether Claude drafted it, the rules drafted it, or a person typed it, is one ``ScenarioSpec``. The
spec holds *inputs only*. Numbers that come out of a scenario are produced by the engines (``dcflow-gridkit-v1``,
``pypsa-zonal-v1``, ``surrogate-v1``, ``elia-cost-v2``) and returned in a ``ScenarioResult``; Claude never fills them.

Seven types, one parameter block each. ``why`` records where each field came from (the event, the text, a default),
so the UI can show it and the user can correct it before running.

Shared with workstreams B (chat and result cards) and C (scenario library and surrogate): change it only by adding
optional fields, and bump ``VERSION`` when a field changes meaning.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

VERSION = "scenario-spec-v2"

ScenarioType = Literal["outage", "large_load", "price_policy", "project_delay", "winter_stress", "solar_surplus", "asset_economics"]
SCENARIO_TYPES: tuple[str, ...] = ScenarioType.__args__  # type: ignore[attr-defined]
TYPE_LABELS = {
    "outage": "Line or interconnector outage",
    "large_load": "New large load",
    "price_policy": "Price or policy shock",
    "project_delay": "Project delay",
    "winter_stress": "Winter stress",
    "solar_surplus": "Solar surplus",
    "asset_economics": "Asset economics",
}
Conditions = Literal["normal", "low_wind", "high_wind", "high_solar", "high_demand", "low_demand"]
Zone = Literal["BE", "DE", "NL", "FR"]
LegalStage = Literal["draft_proposal", "consultation", "adopted", "in_force"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --------------------------------------------------------------------------- parameter blocks, one per type


class OutageParams(_Strict):
    """Same fields as the Scenario lab's ``risk.simulate.run`` (dcflow-gridkit-v1) takes."""

    disruption: Literal["line_outage", "line_derate", "substation_outage", "plant_outage", "generation_trip"]
    line_id: int | None = None
    bus_id: int | None = None
    plant_name: str | None = Field(default=None, max_length=200)
    capacity_reduction_pct: float | None = Field(default=None, ge=0, le=100)
    country: str | None = Field(default=None, max_length=2)
    mw: float | None = Field(default=None, gt=0, le=50000)


class LoadSite(_Strict):
    name: str = Field(max_length=200)
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    country: str = Field(max_length=2)
    mw: float = Field(gt=0, le=5000)


class LargeLoadParams(_Strict):
    kind: Literal["data_centre", "electrolyser", "industry", "other"] = "data_centre"
    sites: list[LoadSite] = Field(min_length=1, max_length=20)
    load_factor: float = Field(default=0.9, gt=0, le=1)  # average share of the connected MW actually drawn
    online_year: int | None = Field(default=None, ge=2025, le=2050)


class PricePolicyParams(_Strict):
    co2_eur_t: float | None = Field(default=None, ge=0, le=1000)  # EU ETS price; the zonal base assumes about 75
    gas_price_factor: float | None = Field(default=None, gt=0, le=10)  # x today's gas cost
    demand_growth_pct: dict[str, float] = Field(default_factory=dict)  # zone -> % change of demand vs today
    tyndp_scenario: Literal["national_trends", "distributed_energy", "global_ambition"] | None = None  # presets from workstream C
    target_year: int | None = Field(default=None, ge=2025, le=2050)
    legal_stage: LegalStage | None = None  # of the policy that triggered it, when there is one


class ProjectDelayParams(_Strict):
    project_key: str = Field(max_length=100)  # reference.grid_projects key
    delay_years: float = Field(gt=0, le=15)


class WinterStressParams(_Strict):
    plants_out: list[str] = Field(default_factory=list, max_length=20)  # plant names, e.g. nuclear units
    demand_factor: float = Field(default=1.15, gt=0.5, le=1.5)
    wind_factor: float = Field(default=0.2, ge=0, le=2)


class SolarSurplusParams(_Strict):
    solar_factor: float = Field(default=1.5, ge=0, le=5)
    demand_factor: float = Field(default=0.85, gt=0.5, le=1.5)
    export_limit_factor: float = Field(default=1.0, ge=0, le=2)  # x interconnector capacity


class AssetEconomicsParams(_Strict):
    asset_kind: Literal["interconnector", "battery", "plant", "line"]
    asset_ref: str = Field(max_length=200)  # link key (BE-GB), plant name, or line id
    base_scenario_id: int | None = None  # a saved scenario whose prices to use; none = today
    capex_eur: float | None = Field(default=None, ge=0)
    lifetime_years: int = Field(default=25, ge=1, le=80)


class _Common(_Strict):
    title: str = Field(max_length=300)
    duration_hours: float = Field(default=24, gt=0, le=24 * 365)
    conditions: Conditions = "normal"
    event_id: int | None = None
    why: dict[str, str] = Field(default_factory=dict)  # field -> where its value came from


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


class AssetEconomicsSpec(_Common):
    type: Literal["asset_economics"] = "asset_economics"
    params: AssetEconomicsParams


ScenarioSpec = Annotated[
    OutageSpec | LargeLoadSpec | PricePolicySpec | ProjectDelaySpec | WinterStressSpec | SolarSurplusSpec | AssetEconomicsSpec,
    Field(discriminator="type"),
]


class SpecEnvelope(BaseModel):
    spec: ScenarioSpec


def validate_spec(data: dict) -> ScenarioSpec:
    """Raises pydantic.ValidationError for anything that is not a valid spec (a bad LLM draft is rejected, not run)."""
    return SpecEnvelope.model_validate({"spec": data}).spec


def json_schema() -> dict:
    """The spec as JSON Schema: given to Claude as the tool input schema, and served to the UI."""
    return SpecEnvelope.model_json_schema()


# --------------------------------------------------------------------------- results (documentation of the shape)

Badge = Literal["estimate", "precomputed", "confirmed"]
#: Badge meaning, shown in the UI.
BADGES = {
    "estimate": "Instant estimate: DC load flow on the GridKit grid and/or the surrogate model trained on PyPSA runs.",
    "precomputed": "Taken from a PyPSA run of the same scenario in the nightly scenario library.",
    "confirmed": "Confirmed by a PyPSA run of this exact scenario.",
}

#: Every headline output: unit and definition. Values are null when no engine produced them for that scenario.
OUTPUTS = {
    "elia_cost_eur": ("EUR", "Operating cost for Elia from elia-cost-v2: redispatch + unserved energy at VoLL + grid-loss purchases, over the scenario duration (per year for price shocks). One-off capex (reinforcement, new connections) is shown next to it, never added. Each item has its formula and source."),
    "overloaded_lines": ("lines", "Lines above 100% of their typical thermal rating in the scenario that were not overloaded in the baseline (DC load flow)."),
    "curtailment_mwh": ("MWh", "Renewable energy that could not be used, over the scenario duration (zonal PyPSA or surrogate)."),
    "price_change_eur_mwh": ("EUR/MWh", "Change in the average zonal day-ahead price vs the base case (zonal PyPSA or surrogate). Model output, not a forecast."),
    "unserved_mwh": ("MWh", "Demand that cannot be supplied over the scenario duration."),
    "co2_t": ("t CO2", "Change in CO2 emissions from power generation vs the base case."),
    "tariff_eur_mwh": ("EUR/MWh", "Effect on Belgian transmission tariffs: annuity of one-off capex (reinforcement and new connections) / annual Belgian offtake (elia-cost-v2)."),
}


def spec_hash(spec: ScenarioSpec) -> str:
    """Stable SHA-256 of the inputs that change physics (title, why and event are left out), so the same scenario finds its
    precomputed library run whoever drafted it."""
    import hashlib
    import json

    d = spec.model_dump(mode="json", exclude={"title", "why", "event_id"})
    return hashlib.sha256(json.dumps(d, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
