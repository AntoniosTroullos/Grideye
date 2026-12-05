"""Deterministic price and supply-chain forecasts for grid procurement (forecast-v1).

Prices (raw materials):

    ln p_k,t+h = ln p_k,t + mu_k h + sum_{j<=h} e_j,   e_j = whole historical months drawn with a fixed seed

Joint bootstrap of whole months keeps the copper / aluminium / EUR-USD correlation without estimating it.
Drift mu_k is zero unless the caller sets a view (``shocks_pct``), labelled ``user``. A fixed seed makes every
run reproducible: the same history and inputs always give the same fan, so the numbers are deterministic code,
never an LLM guess. Horizons are reported as short term (1-6 months) and long term (12-36 months).

Equipment: each sampled price path goes through cost-v1 ``should_cost`` to give a P10/P50/P90 equipment price.

Supply chain: lead time per product drifts from today's quoted level towards the normal level as announced
capacity comes online (``capacity_relief_months_per_year``), and a backlog cover (backlog / annual sales, years)
indicator is shown next to it. Both are scenario dials with stated sources, not fitted statistics.
"""

from __future__ import annotations

import csv
import math
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import numpy as np

from . import cost_model as cm

MODEL_VERSION = "forecast-v1"
DEFAULT_SEED = 20261205
DEFAULT_PATHS = 1000
SHORT_TERM = (1, 3, 6)
LONG_TERM = (12, 24, 36)
HISTORY_START = "2010-01"
HISTORY_CSV = Path(__file__).with_name("data") / "price_history.csv"
FX_KEY = "eurusd"
ECB_EURUSD_MONTHLY = "https://data-api.ecb.europa.eu/service/data/EXR/M.USD.EUR.SP00.A?format=csvdata&startPeriod=2010-01"


# --- History ---------------------------------------------------------------------------------------------------

def _monthly(obs: Iterable[tuple[str, float]]) -> dict[str, float]:
    return {d[:7]: v for d, v in obs if d[:7] >= HISTORY_START and v > 0}


def parse_ecb_monthly(text: str) -> list[tuple[str, float]]:
    lines = text.strip().splitlines()
    if len(lines) < 2:
        return []
    header = lines[0].split(",")
    i_t, i_v = header.index("TIME_PERIOD"), header.index("OBS_VALUE")
    out = []
    for line in lines[1:]:
        row = line.split(",")
        if len(row) > max(i_t, i_v) and row[i_v]:
            out.append((row[i_t], float(row[i_v])))
    return out


def load_history_csv(path: Path = HISTORY_CSV) -> dict[str, dict[str, float]]:
    """CSV with columns month (YYYY-MM), series, value, source. Used when live sources are unreachable."""
    if not path.exists():
        return {}
    out: dict[str, dict[str, float]] = {}
    with path.open(newline="") as f:
        for row in csv.DictReader(f):
            out.setdefault(row["series"], {})[row["month"][:7]] = float(row["value"])
    return out


_HISTORY_CACHE: dict[str, object] = {}


def load_history(fetch: Callable[[str], str] | None = None, use_cache: bool = True) -> dict:
    """Monthly history per material (USD/t, IMF via FRED) and EUR/USD (ECB). Falls back to the CSV snapshot.

    Returns {"series": {key: {month: value}}, "origin": {key: ...}, "errors": {...}}.
    """
    cacheable = use_cache and fetch is None
    if cacheable and "h" in _HISTORY_CACHE:
        return _HISTORY_CACHE["h"]  # type: ignore[return-value]
    if fetch is None:
        import httpx

        def fetch(url: str) -> str:
            r = httpx.get(url, timeout=20, follow_redirects=True)
            r.raise_for_status()
            return r.text

    series: dict[str, dict[str, float]] = {}
    origin: dict[str, dict] = {}
    errors: dict[str, str] = {}
    for m in cm.MATERIALS.values():
        if not m.fred_series:
            continue
        try:
            s = _monthly(cm.parse_fred_csv(fetch(cm.FRED_CSV.format(series=m.fred_series))))
            if s:
                series[m.key] = s
                origin[m.key] = {"data_origin": "live", "source": f"IMF Primary Commodity Prices via FRED {m.fred_series}"}
        except Exception as e:  # noqa: BLE001 - one failed series must not hide the others
            errors[m.key] = str(e)[:120]
    try:
        s = _monthly(parse_ecb_monthly(fetch(ECB_EURUSD_MONTHLY)))
        if s:
            series[FX_KEY] = s
            origin[FX_KEY] = {"data_origin": "live", "source": "ECB euro reference rate, monthly average"}
    except Exception as e:  # noqa: BLE001
        errors[FX_KEY] = str(e)[:120]
    for key, s in load_history_csv().items():
        if key not in series:
            series[key] = s
            origin[key] = {"data_origin": "public_reference", "source": f"Snapshot {HISTORY_CSV.name}"}
    result = {"series": series, "origin": origin, "errors": errors}
    if cacheable:
        _HISTORY_CACHE["h"] = result
    return result


def aligned(series: dict[str, dict[str, float]], keys: list[str]) -> tuple[list[str], np.ndarray]:
    """Months common to all ``keys`` and a (months x keys) matrix of levels."""
    months = sorted(set.intersection(*(set(series[k]) for k in keys))) if keys else []
    return months, np.array([[series[k][m] for k in keys] for m in months], dtype=float)


# --- Forecasters -----------------------------------------------------------------------------------------------

class Forecaster(Protocol):
    """Extension point: anything that turns aligned history into price paths (levels), deterministically."""

    name: str

    def paths(self, levels: np.ndarray, horizon: int, n: int, seed: int) -> np.ndarray:  # (n, horizon, k)
        ...


@dataclass
class BootstrapForecaster:
    """Joint bootstrap of whole historical months of log returns; zero drift. Deterministic for a given seed."""

    name: str = "bootstrap-joint"

    def paths(self, levels: np.ndarray, horizon: int, n: int, seed: int) -> np.ndarray:
        r = np.diff(np.log(levels), axis=0)
        r = r - r.mean(axis=0)  # zero drift: today's price is the median forecast
        rng = np.random.default_rng(seed)
        idx = rng.integers(0, len(r), size=(n, horizon))
        cum = np.cumsum(r[idx], axis=1)
        return levels[-1] * np.exp(cum)


@dataclass
class NaiveForecaster:
    """Today's price for every month, no band. The benchmark any model must beat."""

    name: str = "naive"

    def paths(self, levels: np.ndarray, horizon: int, n: int, seed: int) -> np.ndarray:
        return np.broadcast_to(levels[-1], (1, horizon, levels.shape[1])).copy()


FORECASTERS: dict[str, Forecaster] = {f.name: f for f in (BootstrapForecaster(), NaiveForecaster())}
DEFAULT_FORECASTER = "bootstrap-joint"


def apply_views(paths: np.ndarray, keys: list[str], shocks_pct: dict[str, float] | None, ramp_months: int = 12) -> np.ndarray:
    """User view: ``{'copper': 15}`` = +15 % reached linearly (in logs) over ``ramp_months`` and held after."""
    if not shocks_pct:
        return paths
    out = paths.copy()
    h = paths.shape[1]
    ramp = np.minimum(np.arange(1, h + 1) / max(ramp_months, 1), 1.0)
    for j, k in enumerate(keys):
        if k in shocks_pct:
            out[:, :, j] *= np.exp(math.log(1 + shocks_pct[k] / 100) * ramp)[None, :]
    return out


def _bands(x: np.ndarray) -> dict:
    p10, p50, p90 = np.percentile(x, [10, 50, 90])
    return {"p10": round(float(p10), 1), "p50": round(float(p50), 1), "p90": round(float(p90), 1)}


def material_paths(history: dict, horizon: int = 36, n: int = DEFAULT_PATHS, seed: int = DEFAULT_SEED,
                   shocks_pct: dict[str, float] | None = None, forecaster: str = DEFAULT_FORECASTER) -> dict:
    """Joint paths for every material that has history, plus EUR/USD when available."""
    series = history["series"]
    keys = [k for k in [*cm.MATERIALS, FX_KEY] if k in series]
    if not keys:
        return {"keys": [], "months": [], "paths": np.zeros((0, horizon, 0)), "last_month": None}
    months, levels = aligned(series, keys)
    if len(months) < 25:
        raise ValueError("need at least 25 common months of history")
    p = FORECASTERS[forecaster].paths(levels, horizon, n, seed)
    return {"keys": keys, "months": months, "paths": apply_views(p, keys, shocks_pct), "last_month": months[-1], "last": dict(zip(keys, levels[-1]))}


def add_months(ym: str, k: int) -> str:
    y, m = int(ym[:4]), int(ym[5:7]) - 1 + k
    return f"{y + m // 12:04d}-{m % 12 + 1:02d}"


def months_between(a: str, b: str) -> int:
    return (int(b[:4]) - int(a[:4])) * 12 + int(b[5:7]) - int(a[5:7])


def material_forecast(history: dict, horizon: int = 36, n: int = DEFAULT_PATHS, seed: int = DEFAULT_SEED,
                      shocks_pct: dict[str, float] | None = None, forecaster: str = DEFAULT_FORECASTER) -> dict:
    mp = material_paths(history, horizon, n, seed, shocks_pct, forecaster)
    out = []
    for j, k in enumerate(mp["keys"]):
        fan = [{"month": add_months(mp["last_month"], h + 1), **_bands(mp["paths"][:, h, j])} for h in range(horizon)]
        pick = {h: fan[h - 1] for h in (*SHORT_TERM, *LONG_TERM) if h <= horizon}
        label = cm.MATERIALS[k].label if k in cm.MATERIALS else "EUR/USD"
        unit = f"{cm.MATERIALS[k].currency}/t" if k in cm.MATERIALS else "USD per EUR"
        out.append({
            "key": k, "label": label, "unit": unit, "last": {"month": mp["last_month"], "value": round(float(mp["last"][k]), 2)},
            "fan": fan,
            "short_term": {f"{h}m": pick[h] for h in SHORT_TERM if h in pick},
            "long_term": {f"{h}m": pick[h] for h in LONG_TERM if h in pick},
            "view_pct": (shocks_pct or {}).get(k),
            **history["origin"].get(k, {}),
        })
    no_history = [{"key": m.key, "label": m.label, "value": m.price, "data_origin": m.data_origin,
                   "reason": "No free monthly history; held at the cost-v1 snapshot, no band"} for m in cm.MATERIALS.values() if m.key not in mp["keys"]]
    return {
        "model_version": MODEL_VERSION, "forecaster": forecaster, "seed": seed, "paths": n, "horizon_months": horizon,
        "history_months": len(mp["months"]), "history_from": mp["months"][0] if mp["months"] else None,
        "materials": out, "held_flat": no_history, "errors": history.get("errors", {}),
        "method": "Joint bootstrap of whole historical months of log returns, zero drift, fixed seed (same inputs give the same numbers).",
        "data_origin": "synthetic",
    }


# --- Backtest --------------------------------------------------------------------------------------------------

def backtest(history: dict, horizons: tuple[int, ...] = (3, 6, 12), years: int = 5, n: int = 500, seed: int = DEFAULT_SEED,
             forecaster: str = DEFAULT_FORECASTER) -> dict:
    """Rolling origin over the last ``years``: P10-P90 coverage (target 80 %) and P50 error vs the naive forecast."""
    series = history["series"]
    keys = [k for k in [*cm.MATERIALS, FX_KEY] if k in series]
    months, levels = aligned(series, keys)
    if len(months) < 24 + years * 12:
        return {"model_version": MODEL_VERSION, "status": "insufficient_history", "history_months": len(months)}
    f = FORECASTERS[forecaster]
    res = {k: {h: {"hit": 0, "n": 0, "ae": 0.0, "ae_naive": 0.0} for h in horizons} for k in keys}
    hmax = max(horizons)
    first = len(months) - years * 12
    for o in range(first, len(months) - min(horizons)):
        p = f.paths(levels[: o + 1], hmax, n, seed + o)
        for h in horizons:
            if o + h >= len(months):
                continue
            actual = levels[o + h]
            lo, mid, hi = np.percentile(p[:, h - 1, :], [10, 50, 90], axis=0)
            for j, k in enumerate(keys):
                r = res[k][h]
                r["n"] += 1
                r["hit"] += int(lo[j] <= actual[j] <= hi[j])
                r["ae"] += abs(mid[j] / actual[j] - 1)
                r["ae_naive"] += abs(levels[o, j] / actual[j] - 1)
    rows = []
    for k in keys:
        for h in horizons:
            r = res[k][h]
            if r["n"]:
                rows.append({"key": k, "horizon_months": h, "origins": r["n"],
                             "coverage_p10_p90": {"value": round(r["hit"] / r["n"], 3), "reason": "share of months where the outcome fell inside P10-P90; target 0.80"},
                             "mape_p50": round(100 * r["ae"] / r["n"], 2), "mape_naive": round(100 * r["ae_naive"] / r["n"], 2)})
    return {"model_version": MODEL_VERSION, "forecaster": forecaster, "status": "ok", "window_years": years, "rows": rows,
            "note": "A forecaster becomes the default only if its coverage is near 0.80 and its P50 error is not worse than naive."}


# --- Equipment prices ------------------------------------------------------------------------------------------

def product_price_at(product_key: str, mp: dict, h: int, sample: int = 300, lead_time_months: float | None = None,
                     markup: float = 1.0) -> dict:
    """Equipment price distribution ``h`` months ahead: sampled material paths through cost-v1, times a tender markup."""
    keys, paths = mp["keys"], mp["paths"]
    if h <= 0 or not keys:
        last = mp.get("last") or {}
        quotes = {k: {"price": float(v), "data_origin": "synthetic"} for k, v in last.items() if k in cm.MATERIALS}
        fx = float(last[FX_KEY]) if FX_KEY in last else None
        base = cm.should_cost(product_key, prices=quotes, fx_usd_per_eur=fx, lead_time_months=lead_time_months)["price_eur"] * markup
        return {"p10": round(base), "p25": round(base), "p50": round(base), "p90": round(base), "mean": round(base)}
    step = max(1, paths.shape[0] // sample)
    hi = min(h, paths.shape[1]) - 1
    prices = []
    for row in paths[::step, hi, :]:
        vals = dict(zip(keys, row))
        quotes = {k: {"price": float(v), "data_origin": "synthetic"} for k, v in vals.items() if k in cm.MATERIALS}
        fx = float(vals[FX_KEY]) if FX_KEY in vals else None
        prices.append(cm.should_cost(product_key, prices=quotes, fx_usd_per_eur=fx, lead_time_months=lead_time_months)["price_eur"] * markup)
    arr = np.asarray(prices)
    b = np.percentile(arr, [10, 25, 50, 90])
    return {"p10": round(float(b[0])), "p25": round(float(b[1])), "p50": round(float(b[2])), "p90": round(float(b[3])), "mean": round(float(arr.mean()))}


def product_forecast(product_key: str, history: dict, horizon: int = 36, shocks_pct: dict[str, float] | None = None,
                     seed: int = DEFAULT_SEED, lead_time_months: float | None = None) -> dict:
    if product_key not in cm.PRODUCTS:
        raise KeyError(product_key)
    mp = material_paths(history, horizon, DEFAULT_PATHS, seed, shocks_pct)
    today = cm.should_cost(product_key, lead_time_months=lead_time_months)
    points = {f"{h}m": {"month": add_months(mp["last_month"], h) if mp["last_month"] else None,
                        **product_price_at(product_key, mp, h, lead_time_months=lead_time_months)}
              for h in (*SHORT_TERM, *LONG_TERM) if h <= horizon}
    return {"model_version": MODEL_VERSION, "cost_model": cm.MODEL_VERSION, "product": today["product"],
            "today_eur": today["price_eur"], "main_driver": today["main_driver"],
            "short_term": {k: v for k, v in points.items() if int(k[:-1]) in SHORT_TERM},
            "long_term": {k: v for k, v in points.items() if int(k[:-1]) in LONG_TERM},
            "view_pct": shocks_pct or {}, "data_origin": "synthetic",
            "reason": "Material price paths from forecast-v1 priced through cost-v1; lead time held at the stated level."}


# --- Supply chain ----------------------------------------------------------------------------------------------

# Backlog cover = order backlog / annual segment sales, in years. Figures from the user's market report (Dec 2026)
# and suppliers.csv; data_origin user / public_reference. Prysmian: EUR 17bn backlog vs Q2 2026 transmission sales EUR 882m.
BACKLOG: list[dict] = [
    {"supplier": "Prysmian", "segment": "transmission cables", "backlog_eur_bn": 17.0, "annual_sales_eur_bn": 0.882 * 4,
     "as_of": "2026-06-30", "data_origin": "user", "source": "Market research PDF (Dec 2026); suppliers.csv"},
]

# Lead-time relief: months of lead time removed per year as announced capacity starts (scenario dial, assumption).
SUPPLY_SCENARIOS = {
    "relief": {"capacity_relief_months_per_year": 6.0, "reason": "New lines and vessels announced for 2027-28 start on time (assumption)"},
    "base": {"capacity_relief_months_per_year": 2.0, "reason": "Slow easing as frameworks absorb new capacity (assumption)"},
    "tight": {"capacity_relief_months_per_year": -3.0, "reason": "Demand keeps outrunning capacity; lead times stretch further (assumption)"},
}


def lead_time_path(product_key: str, scenario: str = "base", years: int = 5, start_lead_time: float | None = None) -> list[dict]:
    p = cm.PRODUCTS[product_key]
    lt0 = start_lead_time if start_lead_time is not None else (p.current_lead_time_months or p.lead_time_months)
    rate = SUPPLY_SCENARIOS[scenario]["capacity_relief_months_per_year"]
    out = []
    for y in range(years + 1):
        lt = max(p.lead_time_months, lt0 - rate * y)
        out.append({"year_offset": y, "lead_time_months": round(lt, 1),
                    "price_eur": cm.should_cost(product_key, lead_time_months=lt)["price_eur"]})
    return out


def supply_chain_forecast(years: int = 5) -> dict:
    products = []
    for p in cm.PRODUCTS.values():
        now = p.current_lead_time_months or p.lead_time_months
        products.append({
            "key": p.key, "label": p.label, "normal_lead_time_months": p.lead_time_months, "lead_time_now_months": now,
            "lead_time_source": p.lead_time_source or "cost-v1 normal lead time (assumption)",
            "scenarios": {s: lead_time_path(p.key, s, years) for s in SUPPLY_SCENARIOS},
        })
    cover = [{**b, "cover_years": {"value": round(b["backlog_eur_bn"] / b["annual_sales_eur_bn"], 1),
                                   "reason": "backlog / annualised segment sales: years of factory output already sold"}} for b in BACKLOG]
    return {"model_version": MODEL_VERSION, "scenarios": SUPPLY_SCENARIOS, "products": products, "backlog_cover": cover,
            "method": "Lead time moves from today's quoted level towards the normal level at the scenario's relief rate; "
                      "the cost-v1 scarcity term turns each lead time into a price.", "data_origin": "synthetic"}
