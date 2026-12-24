"""Power plants of the grid model (WRI Global Power Plant Database, CC BY 4.0, data to 2021).

Port of the reference project's `reference/plants.py` and of `_plants()` in `risk/simulate.py`
(TASKS.md T5.7). Each plant attaches to the nearest substation of the model in its own country,
when one is within `PLANT_MAX_KM`.

`fleet-calibration-v2` (user decision, 2026-12-10): the upper limit of the output of a plant is its
nominal power, the capacity of the plant list. v1 multiplied each plant of a country and fuel so
that the total matched the 2026 fleet (a Belgian gas plant of 465 MW had 823 MW). v2 keeps each
plant at its nominal power or below it. The part of the 2026 fleet that the list does not name is
an entry of its own (`listed` is False), at the load substations of its country.

`fleet-calibration-v3` (user request, 2026-12-11; `hydro-storage-v1`): the hydro fleet and the
batteries come from ENTSO-E (`data/hydro_storage_2026.json`, made by
`data/scripts/download_hydro_storage_capacity.py`).

- Hydro is one fuel: run-of-river, reservoir and pumped storage together (ENTSO-E B11 + B12 +
  B10), so that no plant is counted twice. The plant list has two entries for Vianden and puts
  Kopswerk I (Austria) in Germany: the second Vianden entry is dropped and Kopswerk I is in AT.
  ENTSO-E gives no stored energy for a hydro plant (user decision: MW only), so hydro has no
  energy limit.
- Batteries (ENTSO-E B25, fuel "Battery") have a stored energy (`energy_mwh`): Vilvoorde from its
  owner, the rest of each country from a published energy-to-power ratio. ENTSO-E reports no
  batteries for FR and NL, so these countries have none in the model.

`fleet-calibration-v4` (2026-12-24): where a plant connects, and one closure.

- `plant-connection-v1`: a site can have a 220 kV and a 380 kV bus at the same place. v3 took the
  first nearest bus whatever its voltage, so that nuclear plants of 3-5 GW fed 220 kV lines. A plant
  above `LARGE_PLANT_MW` now connects to the nearest 380 kV bus when one is within
  `LARGE_PLANT_380_KM` of its nearest bus.
- Fessenheim (nuclear, 1,760 MW) closed in 2020 and leaves the list and the French total.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, cast

from engine.grid.network import DATA_DIR, RATING_MVA, km, network
from engine.grid.physics import LOAD_CAP_SHARE

PLANTS_FILE = DATA_DIR / "power_plants.json"
PLANTS_SOURCE = (
    "WRI Global Power Plant Database v1.3.0 (CC BY 4.0, data to 2021): the nominal power of each "
    "plant is its upper limit; the 2026 fleet that the list does not name is spread over the load "
    "substations of its country (fleet-calibration-v4)"
)
PLANT_MAX_KM = 60.0
PLANT_CONNECTION_VERSION = "plant-connection-v1"
#: A plant above this nominal power (MW) connects at 380 kV: more than a double 220 kV circuit
#: carries at the N-1 margin of the load cap (`LOAD_CAP_SHARE`).
LARGE_PLANT_MW = 2 * RATING_MVA[220] * LOAD_CAP_SHARE
#: Farther than this from the nearest bus of the plant, a 380 kV bus is another site, and the plant
#: keeps its nearest bus (illustrative screening default).
LARGE_PLANT_380_KM = 15.0

FLEET_CALIBRATION_VERSION = "fleet-calibration-v4"
HYDRO_STORAGE_VERSION = "hydro-storage-v1"
HYDRO_STORAGE_FILE = DATA_DIR / "hydro_storage_2026.json"
#: Plant list entries that are a second entry of a plant that the list already has.
DUPLICATE_PLANTS: dict[str, str] = {
    "GEODB0045216": (
        "Vianden pumped storage (LU) is also the entry 'PSW Vianden' (WRI1006007) at the same "
        "site; ENTSO-E counts it once, in DE-LU, because it is connected to the German grid"
    ),
}
#: Plant list entries of a plant that is closed: entry ID -> reason. By ID, because the hydro plant
#: at Fessenheim has the same name and still runs.
CLOSED_PLANTS: dict[str, str] = {
    "WRI1002727": "Fessenheim nuclear plant: both reactors closed in 2020 (EDF)",
}
#: Plant list entries with a wrong country: entry ID -> (country, reason).
COUNTRY_FIXES: dict[str, tuple[str, str]] = {
    "WRI1005872": ("AT", "Kopswerk I is in Vorarlberg, Austria (46.97 N, 10.06 E); WRI gives DE"),
}
#: ENTSO-E counts these DE-LU units in the German total (they are connected to the German grid),
#: but they are in Austria, and the plant list has them in AT. The German hydro total leaves them
#: out, so that they are counted once.
DE_TOTAL_UNITS_IN_AUSTRIA = ("Vorarlberger Illwerke AG", "KW Kühtai")
#: The ENTSO-E production types that make the one hydro fuel.
HYDRO_PSR_TYPES = ("B10", "B11", "B12")
BATTERY_PSR_TYPE = "B25"
BATTERY_FUEL = "Battery"
#: Battery units of the ENTSO-E unit list, with what ENTSO-E does not give: the stored energy and a
#: place. EIC -> (energy MWh, energy source, lat, lon, place source).
BATTERY_UNITS: dict[str, tuple[float, str, float, float, str]] = {
    "22W202312042---S": (
        800.0,
        "Engie: 200 MW / 800 MWh, fully in service since November 2025 (pv magazine, "
        "21 November 2025)",
        50.92814,
        4.42938,
        "The town of Vilvoorde (GeoNames 2784604); ENTSO-E gives no position",
    ),
}
#: Energy-to-power ratio (h) of the batteries of a country that the unit list does not name.
#: BE comes from the Fluvius data in the data file (see `battery_hours`).
BATTERY_HOURS_DE = 27.23 / 17.90
BATTERY_HOURS_DE_SOURCE = (
    "Battery Charts (ISEA, RWTH Aachen) via pv magazine, 16 April 2026: 27.23 GWh and 17.90 GW of "
    "batteries in Germany at the end of March 2026 (home, commercial and large-scale)"
)
BATTERY_HOURS_BE_SOURCE = (
    "Fluvius open data 1_22 (Flanders): the batteries that are not home batteries, at medium "
    "voltage ('Batterij ZHV', MS)"
)
#: Plants whose WRI entry is out of date, with the capacity in service in 2026 (MW). WRI gives
#: one entry for a whole site: "DOEL 4" holds Doel 1-4 (2,910 MW) and "TIHANGE 3" holds Tihange
#: 2 and 3. Doel 1, 2, 3 and Tihange 1, 2 are closed (2022-2025); Doel 4 and Tihange 3 run under
#: the lifetime extension to 2035. The names stay, so that specs that name them still validate.
CAPACITY_OVERRIDES_MW: dict[str, tuple[float, str]] = {
    "DOEL 4": (1038.0, "Doel 4 only; Doel 1-3 closed 2022-2025 (Engie Electrabel, FANC)"),
    "TIHANGE 3": (1038.0, "Tihange 3 only; Tihange 2 closed 2023 (Engie Electrabel, FANC)"),
    "TIHANGE 1N": (0.0, "Tihange 1 closed on 30 September 2025 (Engie Electrabel)"),
    "PSW Vianden": (1294.0, "ENTSO-E 14.1.B unit Vianden (DE-LU), 2026"),
}
#: Installed capacity by country and fuel in 2026 (MW), from powerplantmatching (PyPSA; merged
#: ENTSO-E, OPSD, MaStR, GEM and JRC lists), mapped to the WRI fuels. Hydro and Battery are not
#: here: they come from ENTSO-E (`hydro_battery_mw`). When the WRI plants of a country and fuel
#: have more than this total, each one is scaled down (closures). When they have less, they keep
#: their nominal power and the difference is the entry "Other ... units" of that country and fuel.
#: Zero means the fuel has left the system (German nuclear exit on 15 April 2023, Belgian coal
#: 2016).
_FLEET_PPM_MW: dict[str, dict[str, float]] = {
    "BE": {
        "Nuclear": 2076.0,
        "Coal": 0.0,
        "Gas": 6431.0,
        "Oil": 160.0,
        "Wind": 4476.0,
        "Solar": 944.0,
        "Biomass": 113.0,
    },
    "DE": {
        "Nuclear": 0.0,
        "Coal": 38384.0,
        "Gas": 37121.0,
        "Oil": 6881.0,
        "Wind": 91937.0,
        "Solar": 72016.0,
        "Biomass": 8300.0,
    },
    "NL": {
        "Nuclear": 515.0,
        "Coal": 4706.0,
        "Gas": 15562.0,
        "Oil": 107.0,
        "Wind": 12148.0,
        "Solar": 7365.0,
        "Biomass": 877.0,
    },
    "FR": {
        "Nuclear": 63930.0,  # powerplantmatching 65,690 MW minus Fessenheim (closed, 1,760 MW)
        "Coal": 2362.0,
        "Gas": 9186.0,
        "Oil": 1742.0,
        "Wind": 27017.0,
        "Solar": 12961.0,
        "Biomass": 481.0,
    },
}
FLEET_SOURCE = (
    "powerplantmatching (PyPSA, 2026 build; MIT code, data under the licences of its sources): "
    "installed capacity by country and fuel. Hydro (run-of-river, reservoir and pumped storage as "
    "one fuel) and batteries: ENTSO-E Transparency Platform, installed capacity per production "
    "type 2026 (hydro-storage-v1)."
)


@lru_cache(maxsize=1)
def hydro_storage_data() -> dict[str, Any]:
    """The ENTSO-E and Fluvius data of `hydro-storage-v1`."""
    return cast(dict[str, Any], json.loads(HYDRO_STORAGE_FILE.read_text(encoding="utf-8")))


def battery_hours() -> dict[str, tuple[float, str]]:
    """Energy-to-power ratio (h) and its source for the batteries of each country that the unit
    list does not name."""
    fluvius = [
        r
        for r in hydro_storage_data()["fluvius_storage"]
        if r["voltage_level"] == "MS" and r["technology"] == "Batterij ZHV"
    ]
    kwh = sum(float(r["energy_kwh"]) for r in fluvius)
    kva = sum(float(r["power_kva"]) for r in fluvius)
    be = kwh / kva
    return {
        "BE": (be, f"{BATTERY_HOURS_BE_SOURCE}: {kwh:,.0f} kWh / {kva:,.0f} kVA = {be:.2f} h"),
        "DE": (BATTERY_HOURS_DE, f"{BATTERY_HOURS_DE_SOURCE} = {BATTERY_HOURS_DE:.2f} h"),
    }


def hydro_battery_mw() -> dict[str, dict[str, float]]:
    """`hydro-storage-v1`: the 2026 hydro total (B10 + B11 + B12, one fuel) and the battery total
    (B25) of each country from ENTSO-E 14.1.A. The German hydro total leaves out the units in
    Austria (`DE_TOTAL_UNITS_IN_AUSTRIA`)."""
    data = hydro_storage_data()
    in_austria = sum(
        float(u["mw"])
        for u in data["units"]
        if u["zone"] == "DE-LU"
        and u["psr_type"] == "B10"
        and u["name"] in DE_TOTAL_UNITS_IN_AUSTRIA
    )
    out: dict[str, dict[str, float]] = {}
    for cc, row in data["country_totals_mw"].items():
        hydro = sum(float(row.get(t, 0.0)) for t in HYDRO_PSR_TYPES)
        if cc == "DE":
            hydro -= in_austria
        out[cc] = {"Hydro": round(hydro, 1)}
        if row.get(BATTERY_PSR_TYPE):
            out[cc][BATTERY_FUEL] = round(float(row[BATTERY_PSR_TYPE]), 1)
    return out


def _fleet_2026() -> dict[str, dict[str, float]]:
    extra = hydro_battery_mw()
    return {cc: fuels | extra.get(cc, {}) for cc, fuels in _FLEET_PPM_MW.items()}


#: The 2026 fleet by country and fuel (MW): powerplantmatching, with hydro and batteries from
#: ENTSO-E (since `fleet-calibration-v3`).
FLEET_2026_MW: dict[str, dict[str, float]] = _fleet_2026()
#: The bus of an entry that is not in the plant list: it has no substation of its own.
REST_BUS = -1
#: The smallest difference (MW) between the 2026 fleet and the plant list that becomes an entry.
REST_MIN_MW = 0.05
REST_SOURCE = (
    "The 2026 fleet of a country and fuel (powerplantmatching) minus the nominal power of its "
    "plants in the plant list. The list does not name these units, so they have no place: they are "
    "at the load substations of the country, in proportion to the load (load-allocation-v1)."
)


@dataclass(frozen=True, slots=True)
class Plant:
    id: str
    name: str
    fuel: str
    mw: float
    bus: int
    country: str
    #: The position of the plant in the plant list (WRI), for the map (`flow-field-v2`).
    lat: float = 0.0
    lon: float = 0.0
    #: Nominal power (MW): the capacity of the plant list, or of `CAPACITY_OVERRIDES_MW`. `mw` is
    #: the capacity in service in 2026 and it is never above this value.
    nominal_mw: float = 0.0
    #: False: the units of the 2026 fleet that the plant list does not name. Such an entry has no
    #: substation (`bus` is `REST_BUS`) and no position.
    listed: bool = True
    #: Stored energy (MWh) of a battery entry (`hydro-storage-v1`); 0 for every other fuel.
    energy_mwh: float = 0.0


@lru_cache(maxsize=1)
def attached_plants() -> tuple[Plant, ...]:
    """The plants of the plant list that have a substation of the synchronous model within
    `PLANT_MAX_KM`, each with its capacity in service in 2026 (never above its nominal power)."""
    return tuple(p for p in fleet_plants() if p.listed)


@lru_cache(maxsize=1)
def fleet_plants() -> tuple[Plant, ...]:
    """`attached_plants()`, then one entry for each country and fuel whose 2026 fleet is larger
    than its plants of the list. The dispatch and the market model use this list."""
    net = network()
    data = cast(dict[str, Any], json.loads(PLANTS_FILE.read_text(encoding="utf-8")))
    by_cc: dict[str, list[int]] = {}
    for b in net.bus_ids:
        by_cc.setdefault(net.buses[b]["country"] or "", []).append(b)

    def nearest(
        country: str, lat: float, lon: float, max_km: float = PLANT_MAX_KM, min_kv: int = 0
    ) -> int | None:
        best, best_d = None, max_km
        for b in by_cc.get(country, []):
            bus = net.buses[b]
            if bus["kv"] < min_kv:
                continue
            d = km(lat, lon, bus["lat"], bus["lon"])
            if d < best_d:
                best, best_d = b, d
        return best

    def connection(country: str, lat: float, lon: float, mw: float) -> int | None:
        """`plant-connection-v1`: the nearest bus, at 380 kV for a large plant."""
        best = nearest(country, lat, lon)
        if best is None or mw <= LARGE_PLANT_MW or net.buses[best]["kv"] >= 380:
            return best
        at = net.buses[best]
        high = nearest(country, at["lat"], at["lon"], LARGE_PLANT_380_KM, 380)
        return best if high is None else high

    out: list[Plant] = []
    for p in data["plants"]:
        pid = str(p["id"])
        if pid in DUPLICATE_PLANTS or pid in CLOSED_PLANTS:
            continue
        country = COUNTRY_FIXES[pid][0] if pid in COUNTRY_FIXES else str(p["country"])
        name = str(p["name"])
        mw = CAPACITY_OVERRIDES_MW[name][0] if name in CAPACITY_OVERRIDES_MW else p["capacity_mw"]
        best = connection(country, float(p["lat"]), float(p["lon"]), float(mw))
        if best is not None:
            out.append(
                Plant(
                    id=pid,
                    name=name,
                    fuel=str(p["fuel"]),
                    mw=float(p["capacity_mw"]),
                    bus=best,
                    country=country,
                    lat=float(p["lat"]),
                    lon=float(p["lon"]),
                )
            )
    for u in hydro_storage_data()["units"]:
        if u["psr_type"] != BATTERY_PSR_TYPE or u["eic"] not in BATTERY_UNITS:
            continue
        energy, _, lat, lon, _ = BATTERY_UNITS[u["eic"]]
        country = str(u["zone"])[:2]
        best = nearest(country, lat, lon)
        if best is not None:
            out.append(
                Plant(
                    id=f"entsoe-{u['eic']}",
                    name=str(u["name"]),
                    fuel=BATTERY_FUEL,
                    mw=float(u["mw"]),
                    bus=best,
                    country=country,
                    lat=lat,
                    lon=lon,
                    energy_mwh=energy,
                )
            )
    return _calibrate(out)


def rest_name(country: str, fuel: str) -> str:
    """The name of the entry for the units that the plant list does not name."""
    return f"Other {fuel.lower()} units ({country})"


def _calibrate(plants: list[Plant]) -> tuple[Plant, ...]:
    """`fleet-calibration-v2` and v3: the nominal power of a plant is its list capacity, or its
    named override. For each (country, fuel) of `FLEET_2026_MW`: a list with more capacity than the
    2026 fleet is scaled down (closures); a list with less keeps its nominal power, and the
    difference is one entry that is not in the list (`listed` is False)."""
    fixed = {p.id for p in plants if p.name in CAPACITY_OVERRIDES_MW}
    nominal = {p.id: CAPACITY_OVERRIDES_MW[p.name][0] if p.id in fixed else p.mw for p in plants}
    mw = dict(nominal)
    rest: list[Plant] = []
    hours = battery_hours()
    for cc, fuels in FLEET_2026_MW.items():
        for fuel, total in fuels.items():
            group = [p for p in plants if p.country == cc and p.fuel == fuel]
            free = [p for p in group if p.id not in fixed]
            have = sum(p.mw for p in free)
            target = max(0.0, total - sum(mw[p.id] for p in group if p.id in fixed))
            if have > target:
                for p in free:
                    mw[p.id] = p.mw * target / have
            elif target - have >= REST_MIN_MW:
                rest_mw = round(target - have, 1)
                rest.append(
                    Plant(
                        id=f"rest-{cc}-{fuel}",
                        name=rest_name(cc, fuel),
                        fuel=fuel,
                        mw=rest_mw,
                        bus=REST_BUS,
                        country=cc,
                        nominal_mw=rest_mw,
                        listed=False,
                        energy_mwh=(
                            round(rest_mw * hours[cc][0], 1) if fuel == BATTERY_FUEL else 0.0
                        ),
                    )
                )
    return (
        *(
            Plant(
                id=p.id,
                name=p.name,
                fuel=p.fuel,
                mw=round(mw[p.id], 1),
                bus=p.bus,
                country=p.country,
                lat=p.lat,
                lon=p.lon,
                nominal_mw=round(nominal[p.id], 1),
                # A battery that is scaled down keeps its hours.
                energy_mwh=round(p.energy_mwh * mw[p.id] / p.mw, 1) if p.mw > 0 else 0.0,
            )
            for p in plants
        ),
        *rest,
    )


def plant_names() -> frozenset[str]:
    """The names that a scenario can name: the plants of the list, not the rest of the fleet."""
    return frozenset(p.name for p in attached_plants())
