"""2030 demand and capacity presets per zone for price and policy scenarios (``presets-2030-v1``).

What this is, honestly: ENTSO-E's TYNDP 2024 *National Trends+* (NT+) scenario is built from national energy and
climate plans and TSO data. The NT+ dataset itself (ENTSO-E/ENTSOG scenario download) could not be opened from the
build environment, so the ``national_trends`` preset here is a **proxy**: the national 2030 targets and TSO forecasts
that NT+ starts from, each with its own source. It is labelled ``national_targets_proxy`` everywhere it is shown.
The *Distributed Energy* and *Global Ambition* presets are not available until the dataset is read; asking for them
returns ``None`` with the reason, never invented numbers.

Each value has ``verified``: True when the figure was read in an official source, False when it comes from a
secondary source and must be checked before it goes on a slide.
"""

from __future__ import annotations

VERSION = "presets-2030-v1"
TYNDP_SCENARIOS = "https://2024.entsos-tyndp-scenarios.eu/scenario-results/"

ELIA_ADEQ = "https://www.elia.be/press/2025/06/20250627-key-priorities-from-belgium-adequacy-and-flexibility-study-2026-2036"
ELIA_DEMAND = "https://www.enerdata.net/publications/daily-energy-news/belgiums-power-demand-forecast-increase-60-over-2022-2035.html"
EEG_2023 = "https://www.gesetze-im-internet.de/eeg_2014/__4.html"
WINDSEEG = "https://www.gesetze-im-internet.de/windseeg/__1.html"
NL_NECP = "https://cdn.climatepolicyradar.org/navigator/NLD/2024/netherlands-updated-final-national-energy-and-climate-plan-necp-2021-2030_3144ee52a800cc44e50ce8923afb1da4.pdf"
BE_OFFSHORE = "https://www.oedigital.com/news/522422-belgian-energy-island-faces-three-year-delay-as-elia-postpones-hvdc-contracts"


def _v(value, unit, source, url, verified, note=""):
    return {"value": value, "unit": unit, "source": source, "url": url, "verified": verified, "note": note}


#: zone -> item -> value with source. Items: demand_twh, solar_gw, wind_onshore_gw, wind_offshore_gw.
NATIONAL_TARGETS_2030: dict[str, dict[str, dict]] = {
    "BE": {
        "demand_twh": _v(110.9, "TWh", "Elia demand forecast: 82.9 TWh (2022) to 132.9 TWh (2035), +3.7%/year; 2030 value interpolated as 82.9 x 1.037^8", ELIA_DEMAND, False,
                         "Derived by GRIDEYE from Elia's growth rate, reported via Enerdata; not an Elia 2030 figure."),
        "solar_gw": _v(16.5, "GW", "Elia adequacy and flexibility study 2026-2036: regional targets of 16.5 GW by 2030", ELIA_ADEQ, True),
        "wind_offshore_gw": _v(5.8, "GW", "Belgian federal target 5.4-5.8 GW (upper end)", BE_OFFSHORE, False,
                               "The Princess Elisabeth Zone HVDC delay makes this unlikely by 2030; treat as a policy target, not a forecast."),
    },
    "DE": {
        "solar_gw": _v(215.0, "GW", "EEG 2023, section 4: solar expansion path, 215 GW in 2030", EEG_2023, True),
        "wind_onshore_gw": _v(115.0, "GW", "EEG 2023, section 4: onshore wind expansion path, 115 GW in 2030", EEG_2023, True),
        "wind_offshore_gw": _v(30.0, "GW", "WindSeeG, section 1: at least 30 GW offshore wind by 2030", WINDSEEG, True),
        "demand_twh": _v(750.0, "TWh", "Gross electricity consumption assumed behind the EEG 2023 80% renewables target", EEG_2023, False,
                         "Widely reported planning assumption; check against the TYNDP NT+ figure."),
    },
    "NL": {
        "wind_offshore_gw": _v(21.0, "GW", "Updated NECP 2024: about 21 GW offshore wind around 2030", NL_NECP, True, "Government wording is 'around 2030' (roadmap to about 2032)."),
    },
    "FR": {},
}

PRESETS = {
    "national_trends": {"label": "National targets 2030 (proxy for TYNDP 2024 National Trends+)", "kind": "national_targets_proxy", "data": NATIONAL_TARGETS_2030},
}
UNAVAILABLE = {
    "distributed_energy": "TYNDP 2024 Distributed Energy per-country figures are not loaded yet (ENTSO-E scenario download not reachable from the build environment).",
    "global_ambition": "TYNDP 2024 Global Ambition per-country figures are not loaded yet (ENTSO-E scenario download not reachable from the build environment).",
}


def preset(name: str) -> dict | None:
    """The preset with per-zone values and sources, or None when it is not available (see ``UNAVAILABLE``)."""
    p = PRESETS.get(name)
    if p is None:
        return None
    return {"name": name, "version": VERSION, "year": 2030, **p, "tyndp_reference": TYNDP_SCENARIOS,
            "note": "Proxy built from national 2030 targets and TSO forecasts that NT+ starts from; not ENTSO-E's NT+ dataset."}


def demand_growth_pct(name: str, today_twh: dict[str, float] | None = None) -> dict[str, dict]:
    """2030 demand vs a stated 'today' per zone, for spec.params.demand_growth_pct. Only zones with a sourced 2030 demand
    *and* a known today figure are returned. Belgium's 'today' defaults to Elia's 2022 figure (82.9 TWh)."""
    p = PRESETS.get(name)
    if p is None:
        return {}
    today = {"BE": 82.9} | (today_twh or {})
    out = {}
    for z, items in p["data"].items():
        d = items.get("demand_twh")
        if d and z in today:
            out[z] = {"pct": round(100 * (d["value"] / today[z] - 1), 1), "formula": f"{d['value']} TWh (2030) / {today[z]} TWh (today) - 1", "verified": d["verified"]}
    return out


def overview() -> dict:
    return {"version": VERSION, "available": {k: preset(k) for k in PRESETS}, "unavailable": UNAVAILABLE}
