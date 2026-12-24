"""PyPSA zonal market model, solved per request (`zonal-pypsa-v2`, POST /v1/grid/zonal).

One node per country (BE, DE, NL, FR; Great Britain as an external market), the interconnectors
between them, and the 2026 plant fleet of the engine (`fleet-calibration-v3`). PyPSA builds a
linear optimal power flow for each hour of the period and HiGHS solves it: first the baseline,
then the risk case. A 24-hour case solves in a few seconds, so it runs inside the request.

Same assumptions as the nightly PyPSA model of the GridEye app (`apps/sim`, `pypsa-zonal-v2`):
marginal costs (fuel + CO2 at 75 EUR/t), clustered unit commitment (linear relaxation), value of
lost load 3,000 EUR/MWh as the price of the shedding backstop, rounded public interconnector
capacities. The difference: this model gets its load from the request (or a typical average) and
typical hourly profiles, not observed hours, so it answers in seconds.

Results are model output for comparing scenarios, never forecasts of real prices or flows.
"""

from __future__ import annotations

import logging
import time
import warnings
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

import numpy as np
from pydantic import BaseModel, ConfigDict, Field

from engine.grid.dcflow import (
    AVAILABILITY,
    CONDITION_AVAILABILITY,
    CONDITION_DEMAND,
    Conditions,
    battery_assumptions,
)
from engine.grid.network import network, station_buses
from engine.grid.plants import (
    BATTERY_FUEL,
    FLEET_CALIBRATION_VERSION,
    FLEET_SOURCE,
    attached_plants,
    fleet_plants,
)
from engine.models import (
    ILLUSTRATIVE_SCREENING_DEFAULT,
    SOURCE_REQUEST,
    Assumption,
    EngineResponse,
)

#: v2 (engine-0.11.0): the batteries of each zone are a PyPSA storage unit (fleet-calibration-v3).
ZONAL_VERSION = "zonal-pypsa-v2"
#: Efficiency of one battery charge and of one discharge (inverter), so 0.955 x 0.955 = 0.91
#: for a full cycle.
BATTERY_EFFICIENCY = 0.955
BATTERY_EFFICIENCY_SOURCE = (
    "PyPSA technology-data (outputs/costs_2025.csv, 'battery inverter' efficiency 0.955), from the "
    "Danish Energy Agency technology catalogue for energy storage (CC BY 4.0)"
)
ZONES = ("BE", "DE", "NL", "FR")
ZONE_LABEL = {"BE": "Belgium", "DE": "Germany", "NL": "Netherlands", "FR": "France", "GB": "GB"}
#: (key, from, to, MW, kind, label): rounded public capacities (same as apps/sim config).
LINKS: tuple[tuple[str, str, str, float, str, str], ...] = (
    ("BE-NL", "BE", "NL", 2400, "AC", "Belgium-Netherlands AC border"),
    ("BE-FR", "BE", "FR", 2800, "AC", "Belgium-France AC border"),
    ("BE-DE", "BE", "DE", 1000, "HVDC", "ALEGrO (BE-DE HVDC)"),
    ("BE-GB", "BE", "GB", 1000, "HVDC", "Nemo Link (BE-GB HVDC)"),
    ("DE-NL", "DE", "NL", 4000, "AC", "Germany-Netherlands AC border"),
    ("DE-FR", "DE", "FR", 3000, "AC", "Germany-France AC border"),
    ("NL-GB", "NL", "GB", 1000, "HVDC", "BritNed (NL-GB HVDC)"),
    ("FR-GB", "FR", "GB", 4000, "HVDC", "IFA, IFA2 and ElecLink (FR-GB HVDC)"),
)
LINK_ALIASES = {
    "nemo": "BE-GB",
    "nemo link": "BE-GB",
    "alegro": "BE-DE",
    "britned": "NL-GB",
    "ifa": "FR-GB",
    "ifa2": "FR-GB",
    "eleclink": "FR-GB",
}
LINK_SOURCE = "Rounded public interconnector capacities (TSO and project pages), as apps/sim"
#: Typical average load (MW): ENTSO-E annual consumption 2024 / 8,760 h, rounded.
TYPICAL_LOAD_MW = {"BE": 9300.0, "DE": 52000.0, "NL": 13000.0, "FR": 51000.0}
TYPICAL_LOAD_SOURCE = "ENTSO-E statistics 2024: annual consumption / 8,760 h, rounded"
#: Marginal cost (EUR/MWh, fuel + CO2 at about 75 EUR/t), as apps/sim `config.MARGINAL_COST`.
MARGINAL_COST = {
    "nuclear": 12.0,
    "coal": 95.0,
    "gas": 85.0,
    "oil": 160.0,
    "biomass": 60.0,
    "hydro": 5.0,
    "other": 40.0,
}
COST_SOURCE = "Fuel + CO2 at about 75 EUR/t, as the nightly model apps/sim (pypsa-zonal-v2)"
CO2_BASE_EUR_T = 75.0
EMISSIONS_T_PER_MWH = {"coal": 0.95, "gas": 0.37, "oil": 0.75}
UNIT_COMMITMENT = {
    "nuclear": {"p_min_pu": 0.5, "min_up_time": 24, "min_down_time": 24, "start_eur_mw": 150.0},
    "coal": {"p_min_pu": 0.35, "min_up_time": 8, "min_down_time": 8, "start_eur_mw": 90.0},
    "gas": {"p_min_pu": 0.40, "min_up_time": 3, "min_down_time": 2, "start_eur_mw": 50.0},
    "oil": {"p_min_pu": 0.20, "min_up_time": 1, "min_down_time": 1, "start_eur_mw": 20.0},
}
UC_SOURCE = (
    "Schill et al., Nature Energy 2017; DIW Data Documentation 68; clustered unit commitment "
    "(Palmintier & Webster), linear relaxation"
)
UC_BLOCKS = 3
#: Share of a thermal fleet that can run at the same time (planned outages, reserves). It is a
#: value for a fleet of many units: the limit of one unit is its nominal power (dcflow-gridkit-v5).
MAX_OUTPUT_SHARE = 0.9
VOLL_EUR_MWH = 3000.0
GB_PRICE = 85.0
GB_CAPACITY = 20000.0
WRI_TO_MODEL = {
    "Nuclear": "nuclear",
    "Coal": "coal",
    "Gas": "gas",
    "Cogeneration": "gas",
    "Oil": "oil",
    "Biomass": "biomass",
    "Waste": "other",
    "Hydro": "hydro",
    "Wind": "wind",
    "Solar": "solar",
    BATTERY_FUEL: "battery",
}
DISPATCHABLE = ("nuclear", "coal", "gas", "oil")
#: Hourly shape of the load (UTC, winter weekday in Central Europe, mean 1).
LOAD_SHAPE = np.array(
    [
        0.85,
        0.82,
        0.80,
        0.80,
        0.82,
        0.88,
        0.98,
        1.06,
        1.10,
        1.10,
        1.09,
        1.08,
        1.06,
        1.05,
        1.04,
        1.04,
        1.06,
        1.12,
        1.14,
        1.10,
        1.04,
        0.98,
        0.92,
        0.88,
    ]
)
LOAD_SHAPE = LOAD_SHAPE / LOAD_SHAPE.mean()
PROFILE_SOURCE = (
    "Typical hourly shapes: load of a winter weekday (mean 1), solar as a half sine from 06 to "
    "18 UTC (mean = availability), wind flat at its availability"
)
WEATHER_VERSION = "weather-drive-v2"
#: Load change for each degree colder (MW/degC): BE and DE from the GridEye forecast-v1 backtest
#: (24 months, Energy-Charts load against Open-Meteo temperature); FR is RTE's published winter
#: sensitivity (about 2,400 MW/degC); NL is scaled from BE by load (illustrative).
TEMP_SENSITIVITY_MW_PER_C = {"BE": 133.0, "DE": 667.0, "NL": 190.0, "FR": 2400.0}
TEMP_SENSITIVITY_SOURCE = (
    "BE, DE: forecast-v1 backtest of the GridEye app (load vs temperature, 24 months); FR: RTE "
    "winter thermosensitivity (about 2,400 MW/degC); NL: scaled from BE by load (illustrative)"
)
#: Temperature at which the typical load holds (annual mean, about 11 degC in the area).
TYPICAL_TEMP_C = 11.0
#: Wind fleet power curve on the 100 m wind speed (user decision, 2026-12-10): no output below
#: the cut-in speed of 3 m/s, and no output above the shutdown speed of 25 m/s. Between them: a
#: cubic rise to the rated speed, then the rated output, times the fleet loss factor (wakes,
#: availability).
WIND_CUT_IN_MS, WIND_RATED_MS, WIND_CUT_OUT_MS, WIND_FLEET_FACTOR = 3.0, 12.5, 25.0, 0.85
#: Solar (user decision, 2026-12-10): output = clear-sky output x (1 - 0.75 x C^3), where C is
#: the cloud cover as a fraction (0 clear, 1 overcast). The formula of the person has the nominal
#: power in the place of the clear-sky output; that gives the nominal power at night under a
#: clear sky, so the reference here is the output under a clear sky at the height of the sun of
#: the hour. The nominal power of a solar plant is its output at 1,000 W/m2.
SOLAR_CLOUD_FACTOR = 0.75
SOLAR_CLOUD_EXPONENT = 3.0
SOLAR_NOMINAL_WM2 = 1000.0
#: The older rule, for a request with no cloud cover: shortwave radiation / 1000 W/m2 x 0.8.
SOLAR_PERFORMANCE_RATIO = 0.8
#: The point of each zone, when the request gives no point: the points that the web asks the
#: forecast for (`apps/web/lib/server/weather.ts`).
ZONE_POINT: dict[str, tuple[float, float]] = {
    "BE": (50.64, 4.67),
    "DE": (51.1, 10.4),
    "NL": (52.2, 5.5),
    "FR": (46.6, 2.4),
}
WEATHER_RULE_SOURCE = (
    "Wind: generic power curve on the 100 m speed, no output below the cut-in speed of 3 m/s and "
    "above the shutdown speed of 25 m/s (rated at 12.5 m/s, fleet factor 0.85). Solar: nominal "
    "power x the clear-sky share of the hour (Haurwitz clear-sky model at the height of the sun, "
    "1,000 W/m2 = nominal power) x (1 - 0.75 x C^3), C = cloud cover fraction; a request with no "
    "cloud cover uses shortwave radiation / 1000 W/m2 x 0.8. User decision of 2026-12-10"
)


def wind_cf(speed_ms: np.ndarray) -> np.ndarray:
    """Wind output as a share of the nominal power: 0 below 3 m/s and above 25 m/s."""
    v = np.asarray(speed_ms, dtype=np.float64)
    ramp = (v**3 - WIND_CUT_IN_MS**3) / (WIND_RATED_MS**3 - WIND_CUT_IN_MS**3)
    cf = np.where(v < WIND_CUT_IN_MS, 0.0, np.where(v < WIND_RATED_MS, ramp, 1.0))
    cf = np.where(v > WIND_CUT_OUT_MS, 0.0, cf)
    return np.clip(cf * WIND_FLEET_FACTOR, 0.0, 1.0)


def solar_cf(ghi_wm2: np.ndarray) -> np.ndarray:
    """The older solar rule, from the shortwave radiation (a request with no cloud cover)."""
    return np.clip(np.asarray(ghi_wm2, dtype=np.float64) / 1000.0 * SOLAR_PERFORMANCE_RATIO, 0, 1)


def clear_sky_share(hours_utc: list[datetime], lat: float, lon: float) -> np.ndarray:
    """Output of a solar plant under a clear sky, as a share of its nominal power, for each hour
    that starts at `hours_utc` (UTC, the sun at the middle of the hour). Sun position: Spencer
    (1971). Clear-sky global horizontal irradiance: Haurwitz (1945), 1098 x cos(z) x
    exp(-0.057 / cos(z)) W/m2, where z is the zenith angle. 0 when the sun is down, at most 1."""
    t = [h + timedelta(minutes=30) for h in hours_utc]
    day = np.asarray([h.timetuple().tm_yday for h in t], dtype=np.float64)
    hour = np.asarray([h.hour + h.minute / 60.0 for h in t], dtype=np.float64)
    g = 2.0 * np.pi / 365.0 * (day - 1.0 + (hour - 12.0) / 24.0)
    declination = (
        0.006918
        - 0.399912 * np.cos(g)
        + 0.070257 * np.sin(g)
        - 0.006758 * np.cos(2 * g)
        + 0.000907 * np.sin(2 * g)
        - 0.002697 * np.cos(3 * g)
        + 0.00148 * np.sin(3 * g)
    )
    equation_of_time_min = 229.18 * (
        0.000075
        + 0.001868 * np.cos(g)
        - 0.032077 * np.sin(g)
        - 0.014615 * np.cos(2 * g)
        - 0.040849 * np.sin(2 * g)
    )
    hour_angle = np.radians((hour * 60.0 + equation_of_time_min + 4.0 * lon) / 4.0 - 180.0)
    phi = np.radians(lat)
    cos_zenith = np.sin(phi) * np.sin(declination) + np.cos(phi) * np.cos(declination) * np.cos(
        hour_angle
    )
    up = np.clip(cos_zenith, 0.0, None)
    ghi = np.where(up > 0, 1098.0 * up * np.exp(-0.057 / np.maximum(up, 1e-6)), 0.0)
    return np.clip(ghi / SOLAR_NOMINAL_WM2, 0.0, 1.0)


def solar_cf_cloud(cloud_cover_pct: np.ndarray, clear_share: np.ndarray) -> np.ndarray:
    """Solar output as a share of the nominal power: the clear-sky share x (1 - 0.75 x C^3),
    with the cloud cover C as a fraction from 0 (clear) to 1 (overcast)."""
    c = np.clip(np.asarray(cloud_cover_pct, dtype=np.float64) / 100.0, 0.0, 1.0)
    share = np.asarray(clear_share, dtype=np.float64)
    return np.clip(share * (1.0 - SOLAR_CLOUD_FACTOR * c**SOLAR_CLOUD_EXPONENT), 0.0, 1.0)


LIMITATIONS = [
    "One node per country: no internal grid, so internal lines and substations do not limit "
    "flows here. The DC load flow (dcflow-gridkit-v5) covers the internal grid.",
    "Typical hourly profiles and a stated average load, not observed hours. The nightly PyPSA "
    "run of the GridEye app (apps/sim) uses the observed week.",
    "Great Britain is an external market at an assumed price.",
    "Prices are the marginal prices of the model, not forecasts of market prices.",
    "Batteries (zonal-pypsa-v2): one storage unit for each zone, with the same charge at the start "
    "and at the end of the period. ENTSO-E reports no batteries for FR and NL, so these zones have "
    "none. Hydro, pumped storage included, has no energy limit.",
]

logging.getLogger("pypsa").setLevel(logging.WARNING)
logging.getLogger("linopy").setLevel(logging.WARNING)
warnings.filterwarnings("ignore", category=FutureWarning)
warnings.filterwarnings("ignore", category=DeprecationWarning)


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ZonalTrip(_Model):
    country: str = Field(min_length=2, max_length=2)
    mw: float = Field(gt=0, le=50000)
    hours: float = Field(default=24, gt=0, le=168, description="From the start of the period.")


class ZonalLoad(_Model):
    country: str = Field(min_length=2, max_length=2)
    mw: float = Field(gt=0, le=20000, description="Constant extra demand.")


class ZonalCaseInput(_Model):
    """The changes of the risk case against the baseline."""

    plants_out: list[str] = Field(default_factory=list, max_length=50)
    interconnectors_out: list[str] = Field(
        default_factory=list,
        max_length=10,
        description="Link key (BE-GB) or name (Nemo, ALEGrO, BritNed, IFA, ...).",
    )
    generation_trip: ZonalTrip | None = None
    extra_loads: list[ZonalLoad] = Field(default_factory=list, max_length=20)
    demand_factor: float | None = Field(default=None, gt=0.3, le=2)
    availability_factors: dict[str, float] = Field(default_factory=dict)
    conditions: Conditions | None = None
    co2_eur_t: float | None = Field(default=None, ge=0, le=1000)
    gas_price_factor: float | None = Field(default=None, gt=0, le=10)


class ZoneWeather(_Model):
    """Hourly weather forecast of one zone, from the start hour on (one value for each hour)."""

    zone: str = Field(min_length=2, max_length=2)
    temperature_c: list[float] = Field(min_length=1, max_length=168)
    wind_speed_100m_ms: list[float] = Field(min_length=1, max_length=168)
    shortwave_radiation_wm2: list[float] = Field(min_length=1, max_length=168)
    # weather-drive-v2 (additive since engine-0.10.0)
    cloud_cover_pct: list[float] | None = Field(
        default=None,
        min_length=1,
        max_length=168,
        description=(
            "Total cloud cover of each hour in % (0 clear, 100 overcast). When set, the solar "
            "output is the clear-sky output x (1 - 0.75 x C^3). Else the shortwave radiation "
            "gives it."
        ),
    )
    latitude: float | None = Field(
        default=None, ge=-90, le=90, description="The point of the forecast, for the sun height."
    )
    longitude: float | None = Field(default=None, ge=-180, le=180)

    def series_hours(self) -> int:
        """The hours that every series of the zone covers."""
        lengths = [
            len(self.temperature_c),
            len(self.wind_speed_100m_ms),
            len(self.shortwave_radiation_wm2),
        ]
        if self.cloud_cover_pct is not None:
            lengths.append(len(self.cloud_cover_pct))
        return min(lengths)

    def point(self) -> tuple[float, float] | None:
        """Latitude and longitude of the forecast: the request, else the point of the zone."""
        if self.latitude is not None and self.longitude is not None:
            return self.latitude, self.longitude
        return ZONE_POINT.get(self.zone.upper())

    def solar_cf(self, hours_utc: list[datetime]) -> np.ndarray:
        """Solar output of each hour as a share of the nominal power (`weather-drive-v2`)."""
        n = len(hours_utc)
        point = self.point()
        if self.cloud_cover_pct is not None and point is not None:
            clear = clear_sky_share(hours_utc, point[0], point[1])
            return solar_cf_cloud(np.asarray(self.cloud_cover_pct[:n]), clear)
        return solar_cf(np.asarray(self.shortwave_radiation_wm2[:n]))


class WeatherForecast(_Model):
    """A weather forecast that drives load, wind and solar hour by hour (`weather-drive-v2`)."""

    start: datetime = Field(description="UTC time of the first hour.")
    source: str = Field(min_length=1, max_length=300, description="Provider and model run.")
    zones: list[ZoneWeather] = Field(min_length=1, max_length=8)

    def hours_utc(self, hours: int) -> list[datetime]:
        """The first `hours` hours of the forecast, as UTC times with no time zone."""
        start = self.start if self.start.tzinfo is None else self.start.astimezone(UTC)
        first = start.replace(minute=0, second=0, microsecond=0, tzinfo=None)
        return [first + timedelta(hours=h) for h in range(hours)]


class ZonalRequest(_Model):
    """Input of POST /v1/grid/zonal."""

    hours: int = Field(default=24, ge=1, le=168)
    conditions: Conditions = "normal"
    live_load_mw: dict[str, float] = Field(
        default_factory=dict, description="Country -> average load in MW. Else a typical value."
    )
    risk: ZonalCaseInput = Field(default_factory=ZonalCaseInput)
    weather: WeatherForecast | None = Field(
        default=None,
        description=(
            "Hourly forecast. When set, the model runs over its hours: temperature moves the "
            "load, wind speed and sunshine give the wind and solar output. Else typical shapes."
        ),
    )


class ZoneResult(_Model):
    zone: str
    avg_price_eur_mwh: float
    max_price_eur_mwh: float
    load_mwh: float
    generation_mwh: float
    net_import_mwh: float
    unserved_mwh: float
    co2_t: float
    mix_mwh: dict[str, float]
    hourly_price_eur_mwh: list[float]
    hourly_load_mw: list[float] = Field(default_factory=list)
    hourly_unserved_mw: list[float] = Field(default_factory=list)
    hourly_wind_mw: list[float] = Field(default_factory=list)
    hourly_solar_mw: list[float] = Field(default_factory=list)


class LinkResult(_Model):
    key: str
    label: str
    capacity_mw: float
    avg_flow_mw: float
    congested_hours: int
    hourly_flow_mw: list[float]


class ZonalCase(_Model):
    system_cost_eur: float
    co2_t: float
    unserved_mwh: float
    zones: list[ZoneResult]
    links: list[LinkResult]


class ZoneChange(_Model):
    zone: str
    avg_price_change_eur_mwh: float
    unserved_mwh: float
    net_import_change_mwh: float


class ZonalResult(_Model):
    """Baseline against risk case of the zonal PyPSA model (`zonal-pypsa-v2`)."""

    model_version: str = ZONAL_VERSION
    solver: str = "HiGHS via PyPSA (linear optimal power flow, linearised unit commitment)"
    hours: int
    hourly_time: list[datetime] = Field(
        default_factory=list, description="UTC start of each hour of the hourly series."
    )
    weather: str | None = Field(
        default=None,
        description="The forecast that drove load, wind and solar (weather-drive-v2), if any.",
    )
    solve_seconds: float
    applied: list[str]
    baseline: ZonalCase
    risk: ZonalCase
    system_cost_change_eur: float
    co2_change_t: float
    unserved_mwh: float
    changes: list[ZoneChange]
    headline: str
    limitations: list[str] = Field(default_factory=lambda: list(LIMITATIONS))


@dataclass
class _Changes:
    plants_out: set[str] = field(default_factory=set)
    links_out: set[str] = field(default_factory=set)
    trip: ZonalTrip | None = None
    extra: dict[str, float] = field(default_factory=dict)
    demand_factor: float = 1.0
    avail: dict[str, float] = field(default_factory=dict)
    fuel_add: dict[str, float] = field(default_factory=dict)
    gas_factor: float = 1.0


def link_key(name: str) -> str | None:
    low = name.strip().lower()
    keys = {k[0].lower(): k[0] for k in LINKS}
    return keys.get(low) or LINK_ALIASES.get(low)


def _availability(conditions: Conditions, factors: Mapping[str, float]) -> dict[str, float]:
    avail = AVAILABILITY | CONDITION_AVAILABILITY[conditions]
    for fuel, f in factors.items():
        avail[fuel] = min(1.0, avail.get(fuel, 0.3) * f)
    return avail


def _changes(req: ZonalRequest, risk: bool) -> tuple[_Changes, list[str]]:
    base_demand = CONDITION_DEMAND[req.conditions]
    c = _Changes(demand_factor=base_demand, avail=_availability(req.conditions, {}))
    if not risk:
        return c, []
    r = req.risk
    applied: list[str] = []
    names = {p.name for p in attached_plants()}
    unknown = [p for p in r.plants_out if p not in names]
    if unknown:
        msg = f"Unknown plant, or it is not in the plant list of the model: {unknown[0]}"
        raise ValueError(msg)
    c.plants_out = set(r.plants_out)
    if c.plants_out:
        applied.append(f"plants out: {', '.join(sorted(c.plants_out))}")
    for name in r.interconnectors_out:
        key = link_key(name)
        if key is None:
            msg = f"Unknown interconnector: {name}"
            raise ValueError(msg)
        c.links_out.add(key)
    if c.links_out:
        applied.append(f"interconnectors out: {', '.join(sorted(c.links_out))}")
    if r.generation_trip:
        cc = r.generation_trip.country.upper()
        if cc not in ZONES:
            msg = f"The zonal model has no zone {cc}: use one of {', '.join(ZONES)}."
            raise ValueError(msg)
        c.trip = ZonalTrip(country=cc, mw=r.generation_trip.mw, hours=r.generation_trip.hours)
        applied.append(f"{c.trip.mw:,.0f} MW of generation lost in {cc} for {c.trip.hours:g} h")
    for ld in r.extra_loads:
        cc = ld.country.upper()
        if cc in ZONES:
            c.extra[cc] = c.extra.get(cc, 0.0) + ld.mw
    for cc, mw in c.extra.items():
        applied.append(f"{mw:,.0f} MW of new demand in {cc}")
    conditions = r.conditions or req.conditions
    c.avail = _availability(conditions, r.availability_factors)
    c.demand_factor = (
        r.demand_factor if r.demand_factor is not None else CONDITION_DEMAND[conditions]
    )
    if c.demand_factor != base_demand:
        applied.append(f"demand x{c.demand_factor:g}")
    if r.availability_factors or conditions != req.conditions:
        applied.append(
            "availability: "
            + ", ".join(f"{k} {v:.0%}" for k, v in c.avail.items() if k in ("Wind", "Solar"))
        )
    if r.co2_eur_t is not None:
        for fuel, ef in EMISSIONS_T_PER_MWH.items():
            c.fuel_add[fuel] = (r.co2_eur_t - CO2_BASE_EUR_T) * ef
        applied.append(f"CO2 at {r.co2_eur_t:g} EUR/t")
    if r.gas_price_factor is not None:
        c.gas_factor = r.gas_price_factor
        applied.append(f"gas cost x{r.gas_price_factor:g}")
    return c, applied


def _build(req: ZonalRequest, ch: _Changes) -> Any:
    # Heavy imports (about 5 s), and packages that the API image does not need: only on a zonal run.
    import pandas as pd
    import pypsa

    pypsa.options.api.legacy_string_dtype = True  # the PyPSA 1.x behaviour, stated

    wx = {w.zone: w for w in req.weather.zones} if req.weather else {}
    hours = _hours(req)
    times = (
        req.weather.hours_utc(hours)
        if req.weather
        else [datetime(2026, 1, 12) + timedelta(hours=h) for h in range(hours)]
    )
    idx = pd.DatetimeIndex(times)
    hod = np.asarray(idx.hour, dtype=np.int64)
    base_avail = _availability(req.conditions, {})
    shape = LOAD_SHAPE[hod]
    sun = np.clip(np.sin((hod - 6) / 12 * np.pi), 0, None)
    sun_mean = float(np.clip(np.sin((np.arange(24) - 6) / 12 * np.pi), 0, None).mean())
    n = pypsa.Network()
    n.set_snapshots(idx)
    for carrier in (
        "AC",
        "HVDC",
        "shed",
        "external",
        "wind",
        "solar",
        "hydro",
        "biomass",
        "other",
        "battery",
        *DISPATCHABLE,
    ):
        n.add("Carrier", carrier)
    cost = dict(MARGINAL_COST)
    cost["gas"] *= ch.gas_factor
    for fuel, add in ch.fuel_add.items():
        cost[fuel] = max(0.0, cost[fuel] + add)
    fleet: dict[tuple[str, str], list[tuple[str, float]]] = {}
    battery_mwh: dict[str, float] = {}
    # The whole 2026 fleet: the plants of the list at their nominal power or below it, and the
    # units that the list does not name (fleet-calibration-v3).
    for p in fleet_plants():
        if p.country not in ZONES or p.name in ch.plants_out or p.mw <= 0:
            continue
        model_fuel = WRI_TO_MODEL.get(p.fuel)
        if model_fuel:
            fleet.setdefault((p.country, model_fuel), []).append((p.name, p.mw))
        if p.fuel == BATTERY_FUEL:
            battery_mwh[p.country] = battery_mwh.get(p.country, 0.0) + p.energy_mwh
    avail_model = {WRI_TO_MODEL.get(k, k): v for k, v in ch.avail.items()}
    for z in ZONES:
        n.add("Bus", z, carrier="AC")
        live = req.live_load_mw.get(z)
        avg = live or TYPICAL_LOAD_MW[z]
        level = avg * ch.demand_factor * shape
        w = wx.get(z)
        if w is not None:
            temp = np.asarray(w.temperature_c[:hours], dtype=np.float64)
            # A live load already holds today's temperature: only the change against the mean of
            # the forecast moves it. A typical load holds the annual mean temperature.
            ref = float(temp.mean()) if live else TYPICAL_TEMP_C
            level = level + TEMP_SENSITIVITY_MW_PER_C.get(z, 0.0) * (ref - temp)
        load = pd.Series(np.maximum(level, 0.0), index=idx)
        n.add("Load", f"{z} load", bus=z, p_set=load)
        if ch.extra.get(z):
            n.add("Load", f"{z} new load", bus=z, p_set=pd.Series(ch.extra[z], index=idx))
        if ch.trip is not None and ch.trip.country == z:
            lost = np.zeros(hours)
            lost[: max(1, round(ch.trip.hours))] = ch.trip.mw
            n.add("Load", f"{z} lost generation", bus=z, p_set=pd.Series(lost, index=idx))
        n.add(
            "Generator",
            f"{z} load shedding",
            bus=z,
            carrier="shed",
            p_nom=float(load.max()) * 2 + 20000,
            marginal_cost=VOLL_EUR_MWH,
        )
        for fuel in ("wind", "solar", "hydro", "biomass", "other"):
            cap = sum(mw for _, mw in fleet.get((z, fuel), []))
            if cap <= 0:
                continue
            a = avail_model.get(fuel, 0.3)
            prof = np.full(hours, a) if fuel != "solar" else np.clip(sun / sun_mean * a, 0, 1)
            if w is not None and fuel in ("wind", "solar"):
                # The scenario factor (for example wind x0.2) applies on top of the forecast.
                key = fuel.title()
                scale = ch.avail.get(key, 1.0) / max(base_avail.get(key, 1.0), 1e-9)
                raw = (
                    wind_cf(np.asarray(w.wind_speed_100m_ms[:hours]))
                    if fuel == "wind"
                    else w.solar_cf(times)
                )
                prof = np.clip(raw * scale, 0.0, 1.0)
            n.add(
                "Generator",
                f"{z} {fuel}",
                bus=z,
                carrier=fuel,
                p_nom=cap,
                p_max_pu=pd.Series(prof, index=idx),
                marginal_cost=cost.get(fuel, 0.0),
            )
        battery_mw = sum(mw for _, mw in fleet.get((z, "battery"), []))
        if battery_mw > 0 and battery_mwh.get(z, 0.0) > 0:
            # zonal-pypsa-v2: the batteries of the zone charge and discharge where the solve
            # finds it best, with the same charge at the start and at the end of the period.
            n.add(
                "StorageUnit",
                f"{z} battery",
                bus=z,
                carrier="battery",
                p_nom=battery_mw,
                max_hours=battery_mwh[z] / battery_mw,
                efficiency_store=BATTERY_EFFICIENCY,
                efficiency_dispatch=BATTERY_EFFICIENCY,
                cyclic_state_of_charge=True,
                marginal_cost=0.0,
            )
        for fuel in DISPATCHABLE:
            units = sorted(fleet.get((z, fuel), []), key=lambda u: -u[1])
            if not units:
                continue
            uc = UNIT_COMMITMENT[fuel]
            for k in range(UC_BLOCKS):
                blk = units[len(units) * k // UC_BLOCKS : len(units) * (k + 1) // UC_BLOCKS]
                cap = sum(mw for _, mw in blk) * MAX_OUTPUT_SHARE
                if cap <= 0:
                    continue
                mc = cost[fuel] * (0.92 + 0.08 * k)  # older, less efficient blocks cost more
                su = 0.5 * uc["start_eur_mw"] * cap
                n.add(
                    "Generator",
                    f"{z} {fuel} block {k + 1}",
                    bus=z,
                    carrier=fuel,
                    p_nom=cap,
                    marginal_cost=mc,
                    committable=True,
                    p_min_pu=uc["p_min_pu"],
                    min_up_time=uc["min_up_time"],
                    min_down_time=uc["min_down_time"],
                    start_up_cost=su,
                    shut_down_cost=su,
                )
    n.add("Bus", "GB", carrier="AC")
    n.add(
        "Generator",
        "GB market sells",
        bus="GB",
        carrier="external",
        p_nom=GB_CAPACITY,
        marginal_cost=GB_PRICE,
    )
    n.add(
        "Generator",
        "GB market buys",
        bus="GB",
        carrier="external",
        p_nom=GB_CAPACITY,
        p_min_pu=-1,
        p_max_pu=0,
        marginal_cost=GB_PRICE - 2,
    )
    for key, bus0, bus1, mw, kind, _ in LINKS:
        link_cap = 0.0 if key in ch.links_out else mw
        n.add(
            "Link",
            key,
            bus0=bus0,
            bus1=bus1,
            p_nom=max(link_cap, 1e-3),
            p_min_pu=-1.0,
            efficiency=1.0,
            carrier=kind,
            marginal_cost=0.01,
        )
    return n


def _hours(req: ZonalRequest) -> int:
    """The hours of the run: the request, cut to the shortest forecast series."""
    if not req.weather:
        return req.hours
    shortest = min(w.series_hours() for w in req.weather.zones)
    return max(1, min(req.hours, shortest))


def _solve(n: Any) -> None:
    status, condition = n.optimize(
        solver_name="highs",
        solver_options={"output_flag": False, "log_to_console": False},
        progress=False,
        include_objective_constant=False,
        linearized_unit_commitment=True,
    )
    if status != "ok":
        msg = f"The solver did not finish: {status} / {condition}"
        raise RuntimeError(msg)


def _case(n: Any) -> ZonalCase:
    price = n.buses_t.marginal_price
    gen = n.generators_t.p
    carrier = n.generators.carrier
    zones: list[ZoneResult] = []
    co2_total = 0.0
    for z in ZONES:
        cols = n.generators.index[n.generators.bus == z]
        by = gen[cols].T.groupby(carrier[cols]).sum().T.sum()
        stores = n.storage_units.index[n.storage_units.bus == z]
        if len(stores):
            # Net output of the batteries over the period: discharge minus charge (the losses).
            by = by.copy()
            by["battery"] = float(n.storage_units_t.p[stores].to_numpy().sum())
        loads = n.loads.index[n.loads.bus == z]
        load_h = n.loads_t.p_set[loads].sum(axis=1)
        shed = float(by.get("shed", 0.0))
        generated = float(by.drop(labels=["shed"], errors="ignore").sum())
        co2 = sum(float(by.get(f, 0.0)) * ef for f, ef in EMISSIONS_T_PER_MWH.items())
        co2_total += co2
        pz = price[z]
        zones.append(
            ZoneResult(
                zone=z,
                avg_price_eur_mwh=round(float((pz * load_h).sum() / load_h.sum()), 2),
                max_price_eur_mwh=round(float(pz.max()), 1),
                load_mwh=round(float(load_h.sum())),
                generation_mwh=round(generated),
                net_import_mwh=round(float(load_h.sum()) - generated - shed),
                unserved_mwh=round(shed, 1),
                co2_t=round(co2),
                mix_mwh={
                    str(c): round(float(v))
                    for c, v in by.items()
                    if c != "shed" and abs(float(v)) >= 1
                },
                hourly_price_eur_mwh=[round(float(v), 1) for v in pz],
                hourly_load_mw=[round(float(v)) for v in load_h],
                hourly_unserved_mw=[
                    round(float(v))
                    for v in (
                        gen[f"{z} load shedding"] if f"{z} load shedding" in gen else load_h * 0
                    )
                ],
                hourly_wind_mw=[
                    round(float(v))
                    for v in (gen[f"{z} wind"] if f"{z} wind" in gen else load_h * 0)
                ],
                hourly_solar_mw=[
                    round(float(v))
                    for v in (gen[f"{z} solar"] if f"{z} solar" in gen else load_h * 0)
                ],
            )
        )
    links: list[LinkResult] = []
    label = {k[0]: k[5] for k in LINKS}
    cap0 = {k[0]: k[3] for k in LINKS}
    for key in n.links.index:
        f = n.links_t.p0[key]
        cap = float(n.links.at[key, "p_nom"])
        links.append(
            LinkResult(
                key=str(key),
                label=label[str(key)],
                capacity_mw=round(cap if cap > 1 else 0.0),
                avg_flow_mw=round(float(f.mean())),
                congested_hours=int((f.abs() >= 0.99 * cap).sum()) if cap > 1 else len(f),
                hourly_flow_mw=[round(float(v)) for v in f],
            )
        )
    del cap0
    return ZonalCase(
        system_cost_eur=round(float(n.objective)),
        co2_t=round(co2_total),
        unserved_mwh=round(sum(z.unserved_mwh for z in zones), 1),
        zones=zones,
        links=links,
    )


def run(req: ZonalRequest) -> ZonalResult:
    """Solve the baseline and the risk case."""
    t0 = time.perf_counter()
    base_ch, _ = _changes(req, risk=False)
    risk_ch, applied = _changes(req, risk=True)
    nb = _build(req, base_ch)
    _solve(nb)
    base = _case(nb)
    nr = _build(req, risk_ch)
    _solve(nr)
    risk = _case(nr)
    changes = [
        ZoneChange(
            zone=r.zone,
            avg_price_change_eur_mwh=round(r.avg_price_eur_mwh - b.avg_price_eur_mwh, 2),
            unserved_mwh=r.unserved_mwh,
            net_import_change_mwh=round(r.net_import_mwh - b.net_import_mwh),
        )
        for b, r in zip(base.zones, risk.zones, strict=True)
    ]
    d_cost = round(risk.system_cost_eur - base.system_cost_eur)
    top = max(changes, key=lambda c: abs(c.avg_price_change_eur_mwh))
    parts = [
        f"System cost {'+' if d_cost >= 0 else '-'}EUR {abs(d_cost) / 1e6:,.1f} M over "
        f"{len(nb.snapshots)} h against the baseline",
        f"largest price change in {ZONE_LABEL[top.zone]}: "
        f"{top.avg_price_change_eur_mwh:+.1f} EUR/MWh on average",
    ]
    if risk.unserved_mwh > 0:
        parts.append(f"{risk.unserved_mwh:,.0f} MWh of demand cannot be served")
    else:
        parts.append("all demand is served")
    if not applied:
        parts.insert(0, "No change against the baseline")
    return ZonalResult(
        hours=len(nb.snapshots),
        hourly_time=[ts.to_pydatetime().replace(tzinfo=UTC) for ts in nb.snapshots],
        weather=(
            f"{WEATHER_VERSION}: {req.weather.source}, "
            f"{', '.join(w.zone for w in req.weather.zones)}"
            if req.weather
            else None
        ),
        solve_seconds=round(time.perf_counter() - t0, 2),
        applied=applied,
        baseline=base,
        risk=risk,
        system_cost_change_eur=d_cost,
        co2_change_t=round(risk.co2_t - base.co2_t),
        unserved_mwh=risk.unserved_mwh,
        changes=changes,
        headline="; ".join(parts) + ".",
    )


def assumptions(req: ZonalRequest) -> list[Assumption]:
    out = [
        Assumption(name="zonal_model", value=ZONAL_VERSION, source="PyPSA 1.4 + HiGHS"),
        Assumption(name="plant_fleet", value=FLEET_CALIBRATION_VERSION, source=FLEET_SOURCE),
        *[a for a in battery_assumptions() if a.name != "battery_response"],
        Assumption(
            name="battery_efficiency",
            value=BATTERY_EFFICIENCY,
            unit="per charge and per discharge",
            source=BATTERY_EFFICIENCY_SOURCE,
        ),
        Assumption(name="marginal_costs", value="fuel + CO2 at 75 EUR/t", source=COST_SOURCE),
        Assumption(name="unit_commitment", value="clustered, linearised", source=UC_SOURCE),
        Assumption(name="interconnectors", value="rounded public capacities", source=LINK_SOURCE),
        Assumption(name="profiles", value="typical", source=PROFILE_SOURCE),
        Assumption(
            name="load_shedding_price",
            value=VOLL_EUR_MWH,
            unit="EUR/MWh",
            source=f"{ILLUSTRATIVE_SCREENING_DEFAULT}; same backstop as apps/sim",
        ),
        Assumption(
            name="gb_market_price",
            value=GB_PRICE,
            unit="EUR/MWh",
            source=f"{ILLUSTRATIVE_SCREENING_DEFAULT}; same as apps/sim",
        ),
    ]
    if req.weather:
        out += [
            Assumption(name="weather_forecast", value=req.weather.source, source=SOURCE_REQUEST),
            Assumption(
                name="temperature_sensitivity",
                value=", ".join(f"{z} {v:g}" for z, v in TEMP_SENSITIVITY_MW_PER_C.items()),
                unit="MW per degC colder",
                source=TEMP_SENSITIVITY_SOURCE,
            ),
            Assumption(name="weather_to_output", value=WEATHER_VERSION, source=WEATHER_RULE_SOURCE),
        ]
    for z in ZONES:
        live = req.live_load_mw.get(z)
        out.append(
            Assumption(
                name=f"average_load_{z.lower()}",
                value=live or TYPICAL_LOAD_MW[z],
                unit="MW",
                source=SOURCE_REQUEST if live else TYPICAL_LOAD_SOURCE,
            )
        )
    return out


def plants_at(bus_id: int) -> list[str]:
    """Names of the plants attached to the substation site of `bus_id`."""
    site = station_buses(bus_id) & set(network().idx)
    return sorted({p.name for p in attached_plants() if p.bus in site})


class ZonalResponse(EngineResponse):
    """Response of POST /v1/grid/zonal and POST /v1/scenario/zonal (`zonal-pypsa-v2`)."""

    result: ZonalResult | None = Field(
        description="Null when the scenario type has no effect on the zonal market model."
    )
    request: ZonalRequest | None = Field(
        default=None, description="The zonal inputs that the engine derived from the spec."
    )
    note: str | None = None


def respond(req: ZonalRequest) -> ZonalResponse:
    return ZonalResponse(result=run(req), request=req, assumptions=assumptions(req))
