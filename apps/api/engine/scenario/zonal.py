"""A scenario spec as a zonal PyPSA case (POST /v1/scenario/zonal, `zonal-pypsa-v2`).

The same body as POST /v1/scenario/run, so a caller can ask for the zonal market model of the
scenario that it just ran with the DC load flow. The mapping of a spec to a zonal case is in
`engine.scenario.market`. A price or policy shock gets its market model in the scenario run
already (`ScenarioRunResponse.market`).
"""

from __future__ import annotations

from engine.grid import zonal
from engine.scenario import market
from engine.scenario.run import ScenarioRunRequest


class ScenarioZonalRequest(ScenarioRunRequest):
    """Input of POST /v1/scenario/zonal: the body of /v1/scenario/run, with its optional
    hourly weather forecast (`weather-drive-v2`)."""


def to_request(
    body: ScenarioRunRequest,
) -> tuple[zonal.ZonalRequest | None, str | None]:
    """The zonal inputs of a spec, or (None, reason) when the spec does not change the market."""
    return market.to_request(body.spec, body.grid, body.weather)


def run(body: ScenarioZonalRequest) -> zonal.ZonalResponse:
    req, reason = to_request(body)
    if req is None:
        return zonal.ZonalResponse(result=None, assumptions=[], note=reason)
    return zonal.respond(req)
