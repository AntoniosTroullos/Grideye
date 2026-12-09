"""``forecast-v1``: features, training and rolling-origin backtest.

Design (after the next-day load model of the energy-investment platform, plus the backtest its thesis lists as missing):

* One direct model per area and target, with the horizon h = 1..7 days as an input (no recursive error build-up).
  Each training row is (origin day t, target day d = t + h); every input is known at t, except the weather of d,
  which comes from the weather forecast in live use and from observed weather in the backtest (stated in the card).
* Target is modelled relative to the recent level: counts as log1p(y_d) minus the 28-day mean of log1p(y) up to t;
  load as y_d / the 28-day mean load up to t. Trees cannot extrapolate levels, so this keeps them honest when
  media volume or demand drifts.
* Model: scikit-learn HistGradientBoostingRegressor (squared error for the median line, quantile loss for P10/P90)
  and HistGradientBoostingClassifier for the "above normal" flag (y_d above the 80th percentile of the 90 days up to t).
  Fixed seed 42, as in the platform's load model.
* Feature groups, added one at a time in the backtest so their value is measured, not assumed:
  ``base`` (horizon, calendar, the target's own lags), ``+weather``, ``+events`` (other event kinds and media
  volume), ``+politics`` (EU summits, announced national strikes).
* Rolling-origin backtest: for each of the last N months, fit on every row whose target day is before the month and
  forecast every origin in the month. Baselines: same weekday last week (``naive7``) and the 28-day mean (``mean28``).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date, timedelta

import numpy as np

from . import calendar as cal
from .data import AREAS, CAPITAL, EVENT_KINDS, WX_VARS

VERSION = "forecast-v1"
HORIZONS = tuple(range(1, 8))
SEED = 42
STAGES = ("base", "weather", "events", "politics")
COUNT_TARGETS = ("protest", "violence")
LOAD_TARGETS = ("load_mean", "load_peak")
#: target -> (label, unit, definition)
TARGETS = {
    "protest": ("Protest activity", "events/day",
                "Distinct protest events (GDELT CAMEO 14) located in the area and reported in the news that day"),
    "violence": ("Violent incidents", "events/day",
                 "Distinct assault, fight and mass-violence events (GDELT CAMEO 18-20) located in the area and reported that day"),
    "load_mean": ("Average load", "GW", "Mean total electricity load over the local day (ENTSO-E via Energy-Charts)"),
    "load_peak": ("Peak load", "GW", "Highest quarter-hour total electricity load of the local day (ENTSO-E via Energy-Charts)"),
}


def area_targets(area: str) -> tuple[str, ...]:
    return COUNT_TARGETS + (LOAD_TARGETS if area in ("BE", "DE") else ())


@dataclass
class Frame:
    """Contiguous daily arrays for one area (NaN where a source has no value)."""

    area: str
    days: list[date]
    s: dict[str, np.ndarray] = field(default_factory=dict)

    def idx(self, d: date) -> int:
        return (d - self.days[0]).days


def build_frame(area: str, start: date, end: date, gdelt: dict[date, dict], load: dict[date, dict] | None,
                weather: dict[date, dict]) -> Frame:
    n = (end - start).days + 1
    days = [start + timedelta(days=i) for i in range(n)]
    f = Frame(area, days)
    for k in EVENT_KINDS:
        f.s[k] = np.array([float(gdelt[d][area][k]) if d in gdelt else np.nan for d in days])
    for k in LOAD_TARGETS:
        f.s[k] = np.array([load[d][k] if load and d in load else np.nan for d in days])
    for v in WX_VARS:
        f.s["wx_" + v] = np.array([weather.get(d, {}).get(v, np.nan) for d in days])
    country = AREAS[area]["country"]
    flags = [cal.flags(country, d) for d in days]
    for k in flags[0]:
        f.s["cal_" + k] = np.array([x[k] for x in flags])
    return f


def extend(f: Frame, until: date, weather: dict[date, dict]) -> Frame:
    """Add future days (targets unknown) with forecast weather and calendar flags, for live forecasting."""
    extra = (until - f.days[-1]).days
    if extra <= 0:
        return f
    new_days = [f.days[-1] + timedelta(days=i) for i in range(1, extra + 1)]
    g = Frame(f.area, f.days + new_days, dict(f.s))
    for k in list(g.s):
        if k.startswith("wx_"):
            add = np.array([weather.get(d, {}).get(k[3:], np.nan) for d in new_days])
        elif k.startswith("cal_"):
            add = np.array([cal.flags(AREAS[f.area]["country"], d)[k[4:]] for d in new_days])
        else:
            add = np.full(extra, np.nan)
        g.s[k] = np.concatenate([g.s[k], add])
    return g


def _tf(target: str, y: np.ndarray) -> np.ndarray:
    return np.log1p(y) if target in COUNT_TARGETS else y


def _rolling_mean(x: np.ndarray, t: int, w: int) -> float:
    lo = max(0, t - w + 1)
    seg = x[lo:t + 1]
    seg = seg[~np.isnan(seg)]
    return float(seg.mean()) if len(seg) >= max(3, w // 2) else float("nan")


@dataclass
class Rows:
    X: np.ndarray
    names: list[str]
    z: np.ndarray  # modelled target (relative)
    base: np.ndarray  # level used to go back to the target's scale
    y: np.ndarray  # actual target (NaN for the future)
    naive7: np.ndarray
    mean28: np.ndarray
    elevated: np.ndarray  # 1/0, NaN if unknown
    thresh: np.ndarray  # 80th percentile of the 90 days up to t (target scale)
    origin: list[date]
    day: list[date]
    h: np.ndarray


def make_rows(f: Frame, target: str, origins: list[int], stage: str = "politics") -> Rows:
    """Feature rows for origins (indices into f.days) x HORIZONS. Only inputs known at the origin are used."""
    count = target in COUNT_TARGETS
    y_raw = f.s[target]
    yt = _tf(target, y_raw)
    groups = STAGES[: STAGES.index(stage) + 1]
    feats, names = [], None
    zs, bases, ys, n7, m28s, elev, thr, org, dd, hs = [], [], [], [], [], [], [], [], [], []
    n = len(f.days)
    for t in origins:
        if t < 90:
            continue
        lvl = _rolling_mean(yt, t, 28)  # level in modelled space
        if math.isnan(lvl) or np.isnan(yt[t]):
            continue
        m28_raw = _rolling_mean(y_raw, t, 28)
        hist90 = y_raw[t - 89:t + 1]
        hist90 = hist90[~np.isnan(hist90)]
        q80 = float(np.quantile(hist90, 0.8)) if len(hist90) >= 30 else float("nan")
        own = {"lvl": lvl, "y_t": yt[t] - lvl if count else yt[t] / lvl, "y_t1": (yt[t - 1] - lvl) if count else yt[t - 1] / lvl,
               "m7": (_rolling_mean(yt, t, 7) - lvl) if count else _rolling_mean(yt, t, 7) / lvl}
        ev = {}
        if "events" in groups:
            for k in EVENT_KINDS:
                if k == target:
                    continue
                ev[f"ev_{k}_m7"] = math.log1p(_rolling_mean(f.s[k], t, 7)) if not math.isnan(_rolling_mean(f.s[k], t, 7)) else np.nan
                ev[f"ev_{k}_t"] = math.log1p(f.s[k][t]) if not np.isnan(f.s[k][t]) else np.nan
            if not count:
                ev["ev_all_m28"] = math.log1p(_rolling_mean(f.s["all"], t, 28))
        for h in HORIZONS:
            d = t + h
            if d >= n:
                continue
            day = f.days[d]
            row = {"h": h, "dow": day.weekday(), "weekend": float(day.weekday() >= 5),
                   "doy_sin": math.sin(2 * math.pi * day.timetuple().tm_yday / 365.25),
                   "doy_cos": math.cos(2 * math.pi * day.timetuple().tm_yday / 365.25),
                   "holiday": f.s["cal_holiday"][d], "xmas": f.s["cal_xmas_break"][d], "bridge": f.s["cal_bridge"][d], **own}
            y7, y14 = yt[d - 7], yt[d - 14]
            row["y_d7"] = (y7 - lvl) if count else y7 / lvl
            row["y_d14"] = (y14 - lvl) if count else y14 / lvl
            if "weather" in groups:
                tm = f.s["wx_temperature_2m_mean"][d]
                row |= {"wx_" + v: f.s["wx_" + v][d] for v in WX_VARS}
                row["wx_hdd"] = max(0.0, 15.5 - tm) if not np.isnan(tm) else np.nan
                row["wx_cdd"] = max(0.0, tm - 22.0) if not np.isnan(tm) else np.nan
            row |= ev
            if "politics" in groups:
                row["pol_eu_summit"] = f.s["cal_eu_summit"][d]
                row["pol_strike"] = f.s["cal_strike_announced"][d]
                near = [f.s["cal_eu_summit"][j] for j in (d - 1, d + 1) if 0 <= j < n]
                row["pol_summit_adjacent"] = float(max(near or [0.0]))
            if names is None:
                names = list(row)
            feats.append([row[k] for k in names])
            yd = yt[d]
            zs.append((yd - lvl) if count else yd / lvl)
            bases.append(lvl)
            ys.append(y_raw[d])
            n7.append(y_raw[d - 7])
            m28s.append(m28_raw)
            thr.append(q80)
            elev.append(float(y_raw[d] > q80) if not (np.isnan(y_raw[d]) or math.isnan(q80)) else np.nan)
            org.append(f.days[t])
            dd.append(day)
            hs.append(h)
    return Rows(np.array(feats, dtype=float) if feats else np.zeros((0, 0)), names or [], np.array(zs), np.array(bases), np.array(ys),
                np.array(n7), np.array(m28s), np.array(elev), np.array(thr), org, dd, np.array(hs))


def back(target: str, z: np.ndarray, base: np.ndarray) -> np.ndarray:
    if target in COUNT_TARGETS:
        return np.maximum(0.0, np.expm1(z + base))
    return z * base


def _reg(loss: str = "squared_error", quantile: float | None = None):
    from sklearn.ensemble import HistGradientBoostingRegressor

    kw = {"quantile": quantile} if quantile is not None else {}
    return HistGradientBoostingRegressor(loss=loss, max_iter=200, learning_rate=0.05, max_depth=5, min_samples_leaf=20,
                                         l2_regularization=1.0, random_state=SEED, early_stopping=False, **kw)


def _clf():
    from sklearn.ensemble import HistGradientBoostingClassifier

    return HistGradientBoostingClassifier(max_iter=150, learning_rate=0.05, max_depth=4, min_samples_leaf=30, random_state=SEED,
                                          early_stopping=False)


CAL_DAYS = 90


def _cqr(X: np.ndarray, z: np.ndarray, fit: np.ndarray, cal_: np.ndarray, Xp: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Conformalized quantile regression: P10/P90 models fitted on ``fit`` rows, then widened (or narrowed) by the
    80% quantile of the conformity scores on the most recent ``cal_`` rows, so the band hits ~80% out of sample."""
    lo_m = _reg("quantile", 0.1).fit(X[fit], z[fit])
    hi_m = _reg("quantile", 0.9).fit(X[fit], z[fit])
    adj = 0.0
    if cal_.sum() >= 50:
        e = np.maximum(lo_m.predict(X[cal_]) - z[cal_], z[cal_] - hi_m.predict(X[cal_]))
        n = len(e)
        adj = float(np.quantile(e, min(1.0, 0.8 * (n + 1) / n)))
    return lo_m.predict(Xp) - adj, hi_m.predict(Xp) + adj


def _mae(a: np.ndarray, b: np.ndarray) -> float:
    m = ~(np.isnan(a) | np.isnan(b))
    return float(np.abs(a[m] - b[m]).mean()) if m.any() else float("nan")


def _mape(a: np.ndarray, b: np.ndarray) -> float:
    m = ~(np.isnan(a) | np.isnan(b)) & (np.abs(b) > 1e-9)
    return float((np.abs(a[m] - b[m]) / np.abs(b[m])).mean() * 100) if m.any() else float("nan")


def _r(x: float, nd: int = 3) -> float | None:
    return None if x is None or (isinstance(x, float) and math.isnan(x)) else round(float(x), nd)


def backtest(f: Frame, target: str, months: int = 24) -> dict:
    """Rolling-origin backtest over the last ``months`` months. Returns the scorecard (all numbers computed here)."""
    last = f.days[-1]
    m0 = date(last.year, last.month, 1)
    starts = []
    for _ in range(months):
        m0 = (m0 - timedelta(days=1)).replace(day=1)
        starts.append(m0)
    starts.sort()
    preds = {s: [] for s in STAGES}
    q10s, q90s, probs, y_all, n7_all, m28_all, elev_all, h_all = [], [], [], [], [], [], [], []
    all_idx = list(range(len(f.days)))
    rows_by_stage = {s: make_rows(f, target, all_idx, s) for s in STAGES}
    ref = rows_by_stage["politics"]
    origin_arr = np.array([o.toordinal() for o in ref.origin])
    day_arr = np.array([d.toordinal() for d in ref.day])
    ok = ~np.isnan(ref.z)
    for i, ms in enumerate(starts):
        me = starts[i + 1] if i + 1 < len(starts) else last + timedelta(days=1)
        tr = ok & (day_arr < ms.toordinal())
        te = ok & (origin_arr >= ms.toordinal()) & (origin_arr < me.toordinal())
        if tr.sum() < 200 or te.sum() == 0:
            continue
        for s in STAGES:
            r = rows_by_stage[s]
            mdl = _reg().fit(r.X[tr], r.z[tr])
            preds[s].append(back(target, mdl.predict(r.X[te]), r.base[te]))
        cal_ = tr & (day_arr >= ms.toordinal() - CAL_DAYS)
        zl, zh = _cqr(ref.X, ref.z, tr & ~cal_, cal_, ref.X[te])
        q10s.append(back(target, zl, ref.base[te]))
        q90s.append(back(target, zh, ref.base[te]))
        el_tr = tr & ~np.isnan(ref.elevated)
        if len(set(ref.elevated[el_tr])) == 2:
            probs.append(_clf().fit(ref.X[el_tr], ref.elevated[el_tr].astype(int)).predict_proba(ref.X[te])[:, 1])
        else:
            probs.append(np.full(te.sum(), float(np.nanmean(ref.elevated[el_tr])) if el_tr.any() else 0.2))
        y_all.append(ref.y[te])
        n7_all.append(ref.naive7[te])
        m28_all.append(ref.mean28[te])
        elev_all.append(ref.elevated[te])
        h_all.append(ref.h[te])
    if not y_all:
        return {"status": "insufficient_history", "months": 0}
    y = np.concatenate(y_all)
    n7 = np.concatenate(n7_all)
    m28 = np.concatenate(m28_all)
    h = np.concatenate(h_all)
    full = np.concatenate(preds["politics"])
    q10, q90 = np.concatenate(q10s), np.concatenate(q90s)
    p = np.concatenate(probs)
    el = np.concatenate(elev_all)
    mae_n7, mae_m28 = _mae(n7, y), _mae(m28, y)
    best_base = min(mae_n7, mae_m28)
    stages = []
    for s in STAGES:
        mae = _mae(np.concatenate(preds[s]), y)
        stages.append({"stage": s, "mae": _r(mae), "skill_vs_best_baseline": _r(1 - mae / best_base) if best_base else None})
    m = ~np.isnan(el)
    brier = float(((p[m] - el[m]) ** 2).mean()) if m.any() else float("nan")
    clim = float(el[m].mean()) if m.any() else float("nan")
    brier_clim = float(((clim - el[m]) ** 2).mean()) if m.any() else float("nan")
    cov_m = ~np.isnan(y)
    coverage = float(((y[cov_m] >= q10[cov_m]) & (y[cov_m] <= q90[cov_m])).mean()) if cov_m.any() else float("nan")
    per_h = []
    for hh in HORIZONS:
        k = h == hh
        per_h.append({"h": hh, "mae": _r(_mae(full[k], y[k])), "mae_naive7": _r(_mae(n7[k], y[k])), "mae_mean28": _r(_mae(m28[k], y[k]))})
    mae_full = _mae(full, y)
    return {
        "status": "ok",
        "period": {"from": starts[0].isoformat(), "to": last.isoformat(), "refits": len(y_all), "forecasts": int((~np.isnan(y)).sum())},
        "mae": _r(mae_full), "mae_naive7": _r(mae_n7), "mae_mean28": _r(mae_m28),
        "skill_vs_naive7": _r(1 - mae_full / mae_n7) if mae_n7 else None,
        "skill_vs_mean28": _r(1 - mae_full / mae_m28) if mae_m28 else None,
        "mape": _r(_mape(full, y), 2) if target in LOAD_TARGETS else None,
        "mape_naive7": _r(_mape(n7, y), 2) if target in LOAD_TARGETS else None,
        "interval_coverage_p10_p90": _r(coverage), "interval_target": 0.8,
        "brier": _r(brier, 4), "brier_climatology": _r(brier_clim, 4),
        "brier_skill": _r(1 - brier / brier_clim) if brier_clim else None, "elevated_rate": _r(clim),
        "stages": stages, "per_horizon": per_h,
        "mean_actual": _r(float(np.nanmean(y))),
    }


def fit_and_forecast(f: Frame, target: str, origin: int) -> list[dict]:
    """Train on all known rows and forecast origin + 1..7."""
    r = make_rows(f, target, list(range(len(f.days))))
    day_arr = np.array([d.toordinal() for d in r.day])
    tr = ~np.isnan(r.z) & (day_arr <= f.days[origin].toordinal())
    live = make_rows(f, target, [origin])
    if tr.sum() < 200 or len(live.h) == 0:
        return []
    med = back(target, _reg().fit(r.X[tr], r.z[tr]).predict(live.X), live.base)
    cal_ = tr & (day_arr > f.days[origin].toordinal() - CAL_DAYS)
    zl, zh = _cqr(r.X, r.z, tr & ~cal_, cal_, live.X)
    q10, q90 = back(target, zl, live.base), back(target, zh, live.base)
    el_tr = tr & ~np.isnan(r.elevated)
    prob = _clf().fit(r.X[el_tr], r.elevated[el_tr].astype(int)).predict_proba(live.X)[:, 1]
    out = []
    country = AREAS[f.area]["country"]
    for i, d in enumerate(live.day):
        lo, hi = sorted((float(q10[i]), float(q90[i])))
        out.append({"date": d.isoformat(), "h": int(live.h[i]), "p50": _r(float(med[i]), 2), "p10": _r(min(lo, float(med[i])), 2),
                    "p90": _r(max(hi, float(med[i])), 2), "normal": _r(float(live.mean28[i]), 2),
                    "above_normal_threshold": _r(float(live.thresh[i]), 2), "p_above_normal": _r(float(prob[i]), 2),
                    "drivers": cal.labels(country, d)})
    return out


def effect_checks(frames: dict[str, Frame]) -> list[dict]:
    """Descriptive links between domains over the whole history (no model): each with its n and method."""
    out = []
    be = frames.get("BE")
    if be is not None:
        y = be.s["load_mean"]
        strike, prev = [], []
        for i, d in enumerate(be.days):
            if be.s["cal_strike_announced"][i] and i >= 7 and not np.isnan(y[i]) and not np.isnan(y[i - 7]) and not be.s["cal_holiday"][i - 7]:
                strike.append(y[i])
                prev.append(y[i - 7])
        if strike:
            diff = (np.array(strike) / np.array(prev) - 1) * 100
            out.append({"key": "strike_load_be", "label": "Belgian load on national strike days vs the same weekday a week earlier",
                        "value": _r(float(diff.mean()), 1), "unit": "%", "n": len(diff),
                        "method": "mean of (load on strike day / load 7 days earlier - 1); announced strike days in calendar-v1"})
    bru = frames.get("BRU")
    if bru is not None:
        p = bru.s["protest"]
        summ = bru.s["cal_eu_summit"] > 0
        wk = np.array([d.weekday() < 5 for d in bru.days])
        a, b = p[summ & wk & ~np.isnan(p)], p[~summ & wk & ~np.isnan(p)]
        if len(a) and len(b):
            out.append({"key": "summit_protest_bru", "label": "Protest events near Elia HQ on EU summit days vs other weekdays",
                        "value": _r(float(a.mean() / max(b.mean(), 1e-9)), 2), "unit": "x", "n": int(len(a)),
                        "method": "mean daily GDELT protest count on summit weekdays / on other weekdays"})
    for area, city in (("BRU", "Brussels"), ("BER", "Berlin")):
        fr = frames.get(area)
        if fr is None:
            continue
        p, rain = fr.s["protest"], fr.s["wx_precipitation_sum"]
        wk = np.array([d.weekday() < 5 for d in fr.days])
        m = ~np.isnan(p) & ~np.isnan(rain) & wk
        wet, dry = p[m & (rain >= 5)], p[m & (rain < 0.5)]
        if len(wet) > 10 and len(dry) > 10:
            out.append({"key": f"rain_protest_{area.lower()}", "label": f"Protest events in {city} on wet weekdays (5 mm or more) vs dry weekdays",
                        "value": _r(float(wet.mean() / max(dry.mean(), 1e-9)), 2), "unit": "x", "n": int(len(wet)),
                        "method": "mean daily GDELT protest count on wet weekdays / on dry weekdays (under 0.5 mm)"})
    for area in ("BE", "DE"):
        fr = frames.get(area)
        if fr is None:
            continue
        y, t = fr.s["load_mean"], fr.s["wx_temperature_2m_mean"]
        wk = np.array([d.weekday() < 5 for d in fr.days]) & (fr.s["cal_holiday"] == 0)
        m = ~np.isnan(y) & ~np.isnan(t) & wk & (t < 15)
        if m.sum() > 50:
            slope = float(np.polyfit(t[m], y[m], 1)[0])
            out.append({"key": f"temp_load_{area.lower()}", "label": f"{AREAS[area]['label']}: load change per 1 °C colder (weekdays below 15 °C)",
                        "value": _r(-slope * 1000, 0), "unit": "MW per °C", "n": int(m.sum()),
                        "method": "least-squares slope of daily mean load on population-weighted mean temperature"})
    return out


def weather_alerts(city_wx: dict[str, dict[str, dict]], start: date, days: int = 7) -> list[dict]:
    """Screening flags from the Open-Meteo forecast (GridEye thresholds, not official KMI/DWD warnings)."""
    out = []
    for country, cities in (("BE", ("Brussels", "Antwerp", "Ghent", "Charleroi", "Liege")),
                            ("DE", ("Berlin", "Hamburg", "Munich", "Cologne", "Frankfurt", "Stuttgart"))):
        for c in cities:
            for i in range(days):
                d = start + timedelta(days=i)
                w = city_wx.get(country, {}).get(c, {}).get(d)
                if not w:
                    continue
                flags = []
                if w.get("wind_gusts_10m_max", 0) >= 75:
                    flags.append(f"gusts {w['wind_gusts_10m_max']:.0f} km/h")
                if w.get("temperature_2m_max", 0) >= 30:
                    flags.append(f"heat {w['temperature_2m_max']:.0f} °C")
                if w.get("temperature_2m_min", 0) <= -7:
                    flags.append(f"frost {w['temperature_2m_min']:.0f} °C")
                if w.get("precipitation_sum", 0) >= 20:
                    flags.append(f"heavy rain {w['precipitation_sum']:.0f} mm")
                if flags:
                    out.append({"country": country, "city": c, "date": d.isoformat(), "flags": flags})
    return out


__all__ = ["AREAS", "CAPITAL", "VERSION", "TARGETS", "build_frame", "backtest", "fit_and_forecast", "effect_checks", "weather_alerts",
           "make_rows", "extend", "area_targets"]
