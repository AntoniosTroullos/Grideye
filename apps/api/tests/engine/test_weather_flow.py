"""The weather forecast of the hours of a scenario in the DC load flow (`weather-flow-v2`)."""

from collections.abc import Mapping
from datetime import UTC, datetime

import pytest

from engine.grid import dcflow, weather_flow, zonal
from engine.scenario import run as scenario_run

TRIP = {"disruption": "generation_trip", "country": "BE", "mw": 1000}


def _forecast(
    temp: float, wind: float, radiation: float = 0.0, hours: int = 24
) -> zonal.WeatherForecast:
    return zonal.WeatherForecast(
        start=datetime(2026, 12, 10, 0, tzinfo=UTC),
        source="test forecast",
        zones=[
            zonal.ZoneWeather(
                zone=z,
                temperature_c=[temp] * hours,
                wind_speed_100m_ms=[wind] * hours,
                shortwave_radiation_wm2=[radiation] * hours,
            )
            for z in zonal.ZONES
        ],
    )


def _demand(result: dcflow.LoadFlowResult, cc: str) -> float:
    return next(c.demand_mw for c in result.countries if c.country == cc)


def _run(
    conditions: str, weather: zonal.WeatherForecast | None, **kwargs: object
) -> scenario_run.ScenarioRunResponse:
    spec: Mapping[str, object] = {
        "type": "outage",
        "title": "Trip in Belgium",
        "duration_hours": 24,
        "conditions": conditions,
        "params": TRIP,
    }
    return scenario_run.run(
        scenario_run.ScenarioRunRequest.model_validate({"spec": spec, "weather": weather, **kwargs})
    )


def test_the_means_follow_the_rules_of_the_market_model() -> None:
    # 12.5 m/s is the rated speed: 0.85 (fleet factor). 500 W/m2 x 0.8 / 1000 = 0.4.
    fw = weather_flow.flow_weather(
        _forecast(temp=1.0, wind=12.5, radiation=500.0, hours=24), 48.0, {"DE": 60000.0}
    )
    assert fw.hours == 24  # the forecast covers 24 of the 48 hours
    assert fw.availability["BE"]["Wind"] == pytest.approx(0.85)
    assert fw.availability["BE"]["Solar"] == pytest.approx(0.4)
    assert fw.mean_temperature_c["BE"] == pytest.approx(1.0)
    # No live load in BE: 133 MW/degC x (11 - 1) degC. DE has a live load: no change.
    assert fw.load_change_mw["BE"] == pytest.approx(1330.0)
    assert "DE" not in fw.load_change_mw
    names = {a.name for a in weather_flow.assumptions(fw)}
    assert {"availability_wind_be", "mean_temperature_be", "load_change_temperature_be"} <= names
    assert "load_change_temperature_de" not in names


def test_the_solar_mean_follows_the_cloud_cover_when_the_forecast_has_it() -> None:
    """`weather-flow-v2`: the mean of the clear-sky output x (1 - 0.75 x C^3) over the hours."""

    def cloudy(cloud: float) -> zonal.WeatherForecast:
        forecast = _forecast(temp=5.0, wind=8.0, radiation=500.0, hours=24)
        return forecast.model_copy(
            update={
                "zones": [
                    z.model_copy(update={"cloud_cover_pct": [cloud] * 24}) for z in forecast.zones
                ]
            }
        )

    clear = weather_flow.flow_weather(cloudy(0.0), 24.0, {})
    overcast = weather_flow.flow_weather(cloudy(100.0), 24.0, {})
    hours_utc = cloudy(0.0).hours_utc(24)
    expected = float(zonal.clear_sky_share(hours_utc, *zonal.ZONE_POINT["BE"]).mean())

    # 10 December in Belgium: a short day with a low sun, far below the 0.4 of the older rule.
    assert clear.availability["BE"]["Solar"] == pytest.approx(expected)
    assert 0.02 < expected < 0.10
    assert overcast.availability["BE"]["Solar"] == pytest.approx(0.25 * expected)
    assert clear.availability["BE"]["Wind"] == overcast.availability["BE"]["Wind"]


def test_the_forecast_sets_wind_and_solar_but_not_the_load() -> None:
    table = dcflow.run(dcflow.FlowCase())
    calm = dcflow.run(
        dcflow.FlowCase(weather=weather_flow.flow_weather(_forecast(11.0, wind=0.0), 24, {}))
    )
    # At the annual mean temperature, the load of a country with no live load is the same as
    # with the table: no wind does not lower the load (v3 balanced the load to the generation).
    assert _demand(calm, "BE") == _demand(table, "BE")
    assert calm.weather is not None
    assert dcflow.WEATHER_FLOW_LIMITATION in calm.limitations
    assert table.weather is None
    assert dcflow.WEATHER_FLOW_LIMITATION not in table.limitations


def test_a_cold_forecast_raises_the_load_by_the_temperature_rule() -> None:
    table = dcflow.run(dcflow.FlowCase())
    cold = dcflow.run(
        dcflow.FlowCase(weather=weather_flow.flow_weather(_forecast(1.0, wind=8.0), 24, {}))
    )
    assert _demand(cold, "BE") == pytest.approx(_demand(table, "BE") + 1330, abs=1)


def test_the_run_uses_the_forecast_only_with_normal_conditions() -> None:
    forecast = _forecast(temp=1.0, wind=3.0)

    normal = _run("normal", forecast)
    assert normal.engines[:2] == [dcflow.DCFLOW_VERSION, dcflow.WEATHER_FLOW_VERSION]
    assert normal.load_flow is not None
    assert normal.load_flow.weather is not None
    names = {a.name for a in normal.assumptions}
    assert {"weather_forecast", "availability_wind_be", "load_change_temperature_be"} <= names
    assert not any("weather forecast drives only" in n for n in normal.notes)

    named = _run("high_wind", forecast)
    assert dcflow.WEATHER_FLOW_VERSION not in named.engines
    assert named.load_flow is not None
    assert named.load_flow.weather is None
    assert any("weather forecast drives only the market model" in n for n in named.notes)

    none = _run("normal", None)
    assert dcflow.WEATHER_FLOW_VERSION not in none.engines
    assert none.load_flow is not None
    assert none.load_flow.weather is None
