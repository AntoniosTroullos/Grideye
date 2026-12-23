"""A scenario spec as a case of the zonal PyPSA market model (`zonal-pypsa-v2`).

Two callers use it: the scenario run (`scenario-engine-v3`) solves the case of a price or policy
shock, because its price change and its cost come from the market model; POST /v1/scenario/zonal
solves the case of every type for the scenario panel.

The model solves the duration of the spec, hour by hour, up to `MAX_HOURS`. The person's
duration is the truth: a 4-hour scenario solves 4 hours. A scenario that is longer than
`MAX_HOURS` solves its first `MAX_HOURS`, and the cost rules say how they use the other hours.
"""

from __future__ import annotations

import math

from engine.grid import physics, zonal
from engine.scenario.context import GridContext
from engine.scenario.spec import ScenarioSpec

#: The most hours that the market model solves in one request (one week, about 10 s).
MAX_HOURS = 168

NO_EFFECT = {
    "project_delay": "A project delay changes no plant, load or border in the modelled week.",
    "line_outage": "An internal line has no effect on a model with one node per country.",
    "line_derate": "An internal line has no effect on a model with one node per country.",
}
NO_PRICE_INPUT = (
    "The spec gives no CO2 price and no gas cost factor, so the market model has nothing to change."
)


def solved_hours(duration_hours: float) -> int:
    """The hours that the model solves for a scenario duration: each hour, up to MAX_HOURS."""
    return int(min(MAX_HOURS, max(1, math.ceil(duration_hours))))


def to_request(
    spec: ScenarioSpec,
    grid: GridContext,
    weather: zonal.WeatherForecast | None = None,
) -> tuple[zonal.ZonalRequest | None, str | None]:
    """The zonal inputs of a spec, or (None, reason) when the spec does not change the market."""
    hours = solved_hours(spec.duration_hours)
    live = {k.upper(): v for k, v in grid.live_load_mw.items() if k.upper() in zonal.ZONES}
    risk = zonal.ZonalCaseInput()
    if spec.type == "outage":
        p = spec.params
        if p.disruption in NO_EFFECT:
            return None, NO_EFFECT[p.disruption]
        if p.disruption == "plant_outage" and p.plant_name:
            risk = zonal.ZonalCaseInput(plants_out=[p.plant_name])
        elif p.disruption == "substation_outage" and p.bus_id is not None:
            plants = zonal.plants_at(p.bus_id)
            if not plants:
                return None, (
                    "No plant is connected at this substation, so the market is unchanged. The "
                    "local loss of load is in the DC load flow."
                )
            risk = zonal.ZonalCaseInput(plants_out=plants)
        elif p.disruption == "interconnector_outage" and p.interconnector:
            key = physics.interconnector_key(p.interconnector)
            if key is None or key not in {k[0] for k in zonal.LINKS}:
                return None, (
                    "The zonal model has no link for this interconnector; the DC load flow "
                    "has its effect."
                )
            risk = zonal.ZonalCaseInput(interconnectors_out=[key])
        elif p.disruption == "generation_trip" and p.country and p.mw:
            if p.country.upper() not in zonal.ZONES:
                return None, f"The zonal model has no zone {p.country.upper()}."
            risk = zonal.ZonalCaseInput(
                generation_trip=zonal.ZonalTrip(
                    country=p.country.upper(),
                    mw=p.mw,
                    hours=min(float(MAX_HOURS), spec.duration_hours),
                )
            )
    elif spec.type == "large_load":
        q = spec.params
        risk = zonal.ZonalCaseInput(
            extra_loads=[
                zonal.ZonalLoad(country=s.country.upper(), mw=s.mw * q.load_factor)
                for s in q.sites
                if s.country.upper() in zonal.ZONES
            ]
        )
        if not risk.extra_loads:
            return None, "No site is in a modelled zone (BE, DE, NL, FR)."
    elif spec.type == "winter_stress":
        w = spec.params
        risk = zonal.ZonalCaseInput(
            plants_out=list(w.plants_out),
            demand_factor=w.demand_factor,
            availability_factors={"Wind": w.wind_factor},
        )
    elif spec.type == "solar_surplus":
        s = spec.params
        risk = zonal.ZonalCaseInput(
            conditions="high_solar",
            demand_factor=s.demand_factor,
            availability_factors={"Solar": s.solar_factor},
        )
    elif spec.type == "price_policy":
        pp = spec.params
        if pp.co2_eur_t is None and pp.gas_price_factor is None:
            return None, NO_PRICE_INPUT
        risk = zonal.ZonalCaseInput(co2_eur_t=pp.co2_eur_t, gas_price_factor=pp.gas_price_factor)
    elif spec.type == "project_delay":
        return None, NO_EFFECT["project_delay"]
    return (
        zonal.ZonalRequest(
            hours=hours,
            conditions=spec.conditions,
            live_load_mw=live,
            risk=risk,
            weather=weather,
        ),
        None,
    )
