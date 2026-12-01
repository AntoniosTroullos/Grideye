"""Inputs: hourly load and renewable output (Energy-Charts, live), and the thermal fleet (WRI plants, calibrated).

Calibration of the 2021 WRI fleet against this week's observed output: a fuel that produced (almost) nothing
in a zone is treated as retired there (e.g. German nuclear since 2023). Nuclear runs whenever it is available,
so its capacity is this week's peak + 5%. Other thermal fuels get 85% of the WRI figure (availability), but
not below 60% of it and never below the observed peak + 25% (WRI omits units under 50 MW and newer plants),
so a low-wind scenario can call on plants a windy week did not need. Each real plant keeps its share.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pandas as pd

from .config import WRI_FUEL, ZONES

BASE_URL = "https://api.energy-charts.info"
PLANTS_FILE = Path(__file__).resolve().parents[2] / "api" / "app" / "reference" / "power_plants.json"


def classify(upstream: str) -> str | None:
    n = upstream.lower()
    if n == "load":
        return "load"
    if "cross border" in n or "consumption" in n or "residual" in n or "share" in n:
        return None
    if "battery" in n or "pumped" in n:
        return None  # storage is not modelled in v1
    for needle, group in (("nuclear", "nuclear"), ("lignite", "coal"), ("hard coal", "coal"), ("coal-derived", "gas"), ("gas", "gas"), ("oil", "oil"),
                          ("wind offshore", "wind_offshore"), ("wind onshore", "wind_onshore"), ("solar", "solar"), ("hydro", "hydro"),
                          ("biomass", "biomass"), ("geothermal", "other"), ("waste", "other")):
        if needle in n:
            return group
    return "other"


def hourly_frame(payload: dict) -> pd.DataFrame:
    """Energy-Charts public_power payload -> hourly mean MW by group (UTC index). Nulls stay gaps."""
    secs = payload.get("unix_seconds") or []
    cols: dict[str, pd.Series] = {}
    idx = pd.to_datetime(secs, unit="s", utc=True)
    for pt in payload.get("production_types") or []:
        g = classify(pt.get("name", ""))
        if g is None:
            continue
        s = pd.Series(pd.to_numeric(pd.Series(pt.get("data") or [], dtype="float64"), errors="coerce").values, index=idx[: len(pt.get("data") or [])])
        cols[g] = cols[g].add(s, fill_value=0) if g in cols else s
    if not cols:
        return pd.DataFrame()
    return pd.DataFrame(cols).resample("1h").mean()


def hourly_price(payload: dict) -> pd.Series:
    idx = pd.to_datetime(payload.get("unix_seconds") or [], unit="s", utc=True)
    return pd.Series(payload.get("price") or [], index=idx, dtype="float64").resample("1h").mean()


def _get(client: httpx.Client, path: str, params: dict) -> dict:
    for attempt in range(4):
        r = client.get(f"{BASE_URL}{path}", params=params)
        if r.status_code == 429 and attempt < 3:
            time.sleep(5 * (attempt + 1))
            continue
        r.raise_for_status()
        return r.json()
    raise RuntimeError("unreachable")


@dataclass
class Inputs:
    start: datetime
    end: datetime
    series: dict[str, pd.DataFrame]  # zone -> hourly MW by group (incl. load)
    prices: dict[str, pd.Series]  # zone -> observed day-ahead EUR/MWh
    plants: list[dict]  # WRI plants in modelled zones
    notes: list[str] = field(default_factory=list)


def fetch(days: int = 7, now: datetime | None = None) -> Inputs:
    end = (now or datetime.now(UTC)).replace(minute=0, second=0, microsecond=0)
    start = end - timedelta(days=days)
    series, prices, notes = {}, {}, []
    with httpx.Client(timeout=60, headers={"User-Agent": "GRIDEYE-sim/1.0"}) as c:
        for z, (_, code, bzn, _, _) in ZONES.items():
            if not code:
                continue
            try:
                series[z] = hourly_frame(_get(c, "/public_power", {"country": code, "start": start.isoformat(), "end": end.isoformat()}))
            except Exception as e:  # noqa: BLE001 - a zone without data is dropped and reported, the run continues
                notes.append(f"{z}: generation/load fetch failed ({type(e).__name__}); zone left out")
                continue
            try:
                prices[z] = hourly_price(_get(c, "/price", {"bzn": bzn, "start": start.isoformat(), "end": end.isoformat()}))
            except Exception as e:  # noqa: BLE001
                notes.append(f"{z}: price fetch failed ({type(e).__name__}); no calibration check for this zone")
    return Inputs(start, end, series, prices, load_plants(), notes)


def load_plants(path: Path = PLANTS_FILE) -> list[dict]:
    data = json.loads(path.read_text())
    return [p for p in data["plants"] if p["country"] in ZONES and p["fuel"] in WRI_FUEL]


def calibrate_fleet(plants: list[dict], observed: pd.DataFrame | None, zone: str) -> tuple[list[dict], dict]:
    """Scale a zone's WRI plants per fuel to what this week's data shows. Returns plants (with p_nom) and a report."""
    out, report = [], {}
    by_fuel: dict[str, list[dict]] = {}
    for p in plants:
        if p["country"] == zone:
            by_fuel.setdefault(WRI_FUEL[p["fuel"]], []).append(p)
    for fuel, ps in by_fuel.items():
        wri = sum(p["capacity_mw"] for p in ps)
        if observed is None or observed.empty or fuel not in ("nuclear", "coal", "gas", "oil"):
            factor, why = 1.0, "WRI capacity (no observed series used)"
        else:
            peak = float(observed[fuel].max()) if fuel in observed and observed[fuel].notna().any() else 0.0
            if peak < 0.02 * wri:
                factor, why = 0.0, f"no output this week (peak {peak:.0f} MW): treated as retired/unavailable"
            else:
                if fuel == "nuclear":  # runs whenever available, so this week's peak is the available fleet
                    cap, rule = 1.05 * peak, "nuclear runs when available: observed peak + 5%"
                else:
                    cap, rule = max(1.25 * peak, min(0.85 * wri, max(1.25 * peak, 0.6 * wri))), "85% of WRI, at least 60% of WRI and at least the observed peak + 25%"
                factor, why = cap / wri, f"observed peak {peak:.0f} MW, WRI lists {wri:.0f} MW; model {cap:.0f} MW ({rule})"
        report[fuel] = {"wri_mw": round(wri), "model_mw": round(wri * factor), "reason": why}
        out += [{**p, "fuel_model": fuel, "p_nom": p["capacity_mw"] * factor} for p in ps if factor > 0]
    return out, report
