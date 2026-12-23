"""The weather forecast of the hours of a scenario in the DC load flow (`weather-flow-v2`).

The market model runs hour by hour on the forecast (`weather-drive-v2`, `engine.grid.zonal`). The DC
load flow is one average hour, so this rule gives it the mean of the forecast over the hours of the
scenario, with the rules of the market model:

* wind: the generic fleet power curve on the 100 m wind speed (`zonal.wind_cf`: no output below
  3 m/s and above 25 m/s), then the mean;
* solar: the clear-sky output of each hour x (1 - 0.75 x C^3) with the cloud cover C
  (`ZoneWeather.solar_cf`; v1 used the shortwave radiation, which a request with no cloud cover
  still uses), then the mean;
* load: a country with no live load has the load of its modelled generation, which stands for the
  annual mean temperature (`zonal.TYPICAL_TEMP_C`); each degree colder adds the temperature
  sensitivity of the country (MW/degC). A live load already holds today's temperature: no change.

The scenario run uses it only when the conditions of the spec are "normal": a condition that the
person names is the what-if, and it keeps the table of the conditions (user request, 2026-12-10).
"""

from __future__ import annotations

import math
from collections.abc import Mapping

import numpy as np

from engine.grid import zonal
from engine.grid.dcflow import WEATHER_FLOW_VERSION, FlowWeather
from engine.models import SOURCE_REQUEST, Assumption

WEATHER_FLOW_SOURCE = (
    f"{WEATHER_FLOW_VERSION}: the mean of the hourly forecast over the hours of the scenario, "
    f"with the rules of the market model ({zonal.WEATHER_VERSION})"
)


def _hours(forecast: zonal.WeatherForecast, duration_hours: float) -> int:
    """The hours of the scenario that the forecast covers: at least one."""
    shortest = min(z.series_hours() for z in forecast.zones)
    return max(1, min(math.ceil(duration_hours), shortest))


def flow_weather(
    forecast: zonal.WeatherForecast,
    duration_hours: float,
    live_load_mw: Mapping[str, float],
) -> FlowWeather:
    """The means of the forecast for one load flow. `live_load_mw` has upper-case country codes."""
    hours = _hours(forecast, duration_hours)
    hours_utc = forecast.hours_utc(hours)
    availability: dict[str, dict[str, float]] = {}
    load_change: dict[str, float] = {}
    mean_temp: dict[str, float] = {}
    for zone in forecast.zones:
        cc = zone.zone.upper()
        temp = float(np.mean(zone.temperature_c[:hours]))
        availability[cc] = {
            "Wind": float(zonal.wind_cf(np.asarray(zone.wind_speed_100m_ms[:hours])).mean()),
            "Solar": float(zone.solar_cf(hours_utc).mean()),
        }
        mean_temp[cc] = temp
        live = live_load_mw.get(cc)
        sensitivity = zonal.TEMP_SENSITIVITY_MW_PER_C.get(cc)
        if (live is None or live <= 0) and sensitivity is not None:
            load_change[cc] = sensitivity * (zonal.TYPICAL_TEMP_C - temp)
    start = forecast.start.strftime("%Y-%m-%d %H:%M")
    return FlowWeather(
        source=f"{forecast.source}; {hours} h from {start} UTC",
        hours=hours,
        availability=availability,
        load_change_mw=load_change,
        mean_temperature_c=mean_temp,
    )


def assumptions(weather: FlowWeather) -> list[Assumption]:
    """Each value that the forecast gave the load flow, with its source."""
    out = [
        Assumption(name="weather_forecast", value=weather.source, source=SOURCE_REQUEST),
        Assumption(
            name="weather_to_load_flow", value=WEATHER_FLOW_VERSION, source=WEATHER_FLOW_SOURCE
        ),
    ]
    for cc in sorted(weather.availability):
        for fuel, share in sorted(weather.availability[cc].items()):
            out.append(
                Assumption(
                    name=f"availability_{fuel.lower()}_{cc.lower()}",
                    value=round(share, 4),
                    unit="share of the installed capacity",
                    source=(
                        f"Mean of the forecast over {weather.hours} h; {zonal.WEATHER_RULE_SOURCE}"
                    ),
                )
            )
        out.append(
            Assumption(
                name=f"mean_temperature_{cc.lower()}",
                value=round(weather.mean_temperature_c[cc], 1),
                unit="degC",
                source=f"Mean of the forecast over {weather.hours} h",
            )
        )
        if cc in weather.load_change_mw:
            out.append(
                Assumption(
                    name=f"load_change_temperature_{cc.lower()}",
                    value=round(weather.load_change_mw[cc]),
                    unit="MW",
                    source=(
                        f"{zonal.TEMP_SENSITIVITY_MW_PER_C[cc]:g} MW/degC x "
                        f"({zonal.TYPICAL_TEMP_C:g} degC - the mean temperature); "
                        f"{zonal.TEMP_SENSITIVITY_SOURCE}"
                    ),
                )
            )
    return out
