"""Build, backtest and store ``forecast-v1`` (``python -m app.forecast.job``). Runs in GitHub Actions.

1. Data: GDELT daily counts, Energy-Charts load and Open-Meteo weather from ``--since`` to yesterday (cached).
2. Backtest: rolling origin, monthly refits over the last ``--months`` months, per area and target.
3. Forecast: fit on all history and forecast the next 7 days with the weather forecast and the known calendar.
4. Store: one ``market_ingest_runs`` row (source ``risk-forecast``) whose ``detail`` holds the full result,
   read by ``GET /v1/risk/forecast``. ``--out`` also writes it to a JSON file.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import numpy as np

from . import calendar as cal
from . import data, model

SOURCE = "risk-forecast"


def run(since: date, months: int, cache: Path, gdelt_budget_s: float, areas: list[str]) -> dict:
    t0 = time.monotonic()
    today = datetime.now(UTC).date()
    end = today - timedelta(days=1)
    log: list[str] = []
    gdelt, errs = data.gdelt_history(since, end, cache / "gdelt", budget_s=gdelt_budget_s)
    log += errs[:20]
    if len(errs) > 20:
        log.append(f"... {len(errs) - 20} more GDELT gaps")
    print(f"gdelt: {len(gdelt)} days, {len(errs)} gaps ({time.monotonic() - t0:.0f} s)", flush=True)
    load, wx, city_wx = {}, {}, {}
    for c in ("BE", "DE"):
        load[c], e = data.load_history(c, since, end, cache / "load")
        log += e[:10] + ([f"... {len(e) - 10} more load gaps for {c}"] if len(e) > 10 else [])
        wx[c], city_wx[c], e = data.weather_history(c, since, end)
        log += e
        print(f"{c}: load {len(load[c])} days, weather {len(wx[c])} days", flush=True)
    frames: dict[str, model.Frame] = {}
    for a in areas:
        country = data.AREAS[a]["country"]
        w = wx[country] if a in ("BE", "DE") else city_wx[country].get(data.CAPITAL[a][1], {})
        frames[a] = model.build_frame(a, since, end, gdelt, load[country] if a in ("BE", "DE") else None, w)
    result: dict = {
        "version": model.VERSION, "generated_at": datetime.now(UTC).isoformat(timespec="seconds"), "data_origin": "model",
        "history": {"from": since.isoformat(), "to": end.isoformat()},
        "sources": [
            {"key": "gdelt", "label": "GDELT 1.0 daily event export", "url": "https://www.gdeltproject.org/data.html",
             "days": len(gdelt), "note": "Counts of events found in the news (media-reported), not verified incidents"},
            {"key": "energy-charts", "label": "Energy-Charts public_power (ENTSO-E data, Fraunhofer ISE)", "url": "https://api.energy-charts.info/",
             "days": {c: len(load[c]) for c in load}},
            {"key": "open-meteo", "label": "Open-Meteo historical archive (ERA5) and forecast", "url": "https://open-meteo.com/",
             "days": {c: len(wx[c]) for c in wx}},
            {"key": "eu-summits", "label": cal.EU_SUMMIT_SOURCE, "days": len(cal.EU_SUMMITS)},
            {"key": "be-strikes", "label": cal.BE_STRIKE_SOURCE, "days": len(cal.BE_STRIKES)},
        ],
        "method": {
            "model": "Gradient-boosted trees (scikit-learn HistGradientBoosting, seed 42): median, P10 and P90 (quantile loss) "
                     "with the band calibrated on the last 90 days (conformalized quantile regression), and a classifier for 'above normal' (above the 80th percentile of the last 90 days)",
            "horizon": "1-7 days, one direct model per area and target with the horizon as an input",
            "backtest": f"Rolling origin: each of the last {months} months is forecast by a model fitted only on earlier data",
            "baselines": {"naive7": "same weekday last week", "mean28": "mean of the last 28 days"},
            "caveat": "The backtest uses observed weather for the target day in place of the weather forecast issued at the time, "
                      "so weather-driven skill is somewhat optimistic; live forecasts use the Open-Meteo forecast.",
            "feature_groups": {"base": "horizon, weekday, season, holidays, the target's own recent values",
                               "weather": "temperature, heating/cooling degree days, rain, wind gusts, solar radiation on the target day",
                               "events": "recent counts of the other event kinds (protest, riot, violence, strike) and news volume",
                               "politics": "European Council summit days, announced Belgian national strike days"},
        },
        "areas": {}, "effects": [], "weather_alerts": [], "log": log,
    }
    for a, f in frames.items():
        out = {"label": data.AREAS[a]["label"], "country": data.AREAS[a]["country"], "targets": {}}
        for tgt in model.area_targets(a):
            label, unit, definition = model.TARGETS[tgt]
            known = np.where(~np.isnan(f.s[tgt]))[0]
            if len(known) < 400:
                out["targets"][tgt] = {"label": label, "unit": unit, "definition": definition, "status": "insufficient_history",
                                       "days_known": len(known)}
                continue
            t1 = time.monotonic()
            bt = model.backtest(f, tgt, months=months)
            origin = int(known[-1])
            ext = model.extend(f, f.days[origin] + timedelta(days=7), wx[f.area] if a in ("BE", "DE") else
                               city_wx[data.AREAS[a]["country"]].get(data.CAPITAL[a][1], {}))
            fc = model.fit_and_forecast(ext, tgt, origin)
            recent = [{"date": f.days[i].isoformat(), "value": round(float(f.s[tgt][i]), 2)} for i in range(max(0, origin - 41), origin + 1)
                      if not np.isnan(f.s[tgt][i])]
            out["targets"][tgt] = {"label": label, "unit": unit, "definition": definition, "status": "ok",
                                   "origin": f.days[origin].isoformat(), "forecast": fc, "recent": recent, "backtest": bt}
            print(f"{a}/{tgt}: MAE {bt.get('mae')} vs naive7 {bt.get('mae_naive7')} mean28 {bt.get('mae_mean28')} "
                  f"skill {bt.get('skill_vs_naive7')}/{bt.get('skill_vs_mean28')} cov {bt.get('interval_coverage_p10_p90')} "
                  f"bss {bt.get('brier_skill')} ({time.monotonic() - t1:.0f} s)", flush=True)
        result["areas"][a] = out
    result["effects"] = model.effect_checks(frames)
    result["weather_alerts"] = model.weather_alerts(city_wx, today)
    result["runtime_s"] = round(time.monotonic() - t0)
    return result


def store(result: dict, status: str = "success", error: str | None = None) -> int:
    from ..core.db import get_sessionmaker
    from ..core.models import MarketIngestRun

    with get_sessionmaker()() as db:
        n = sum(len(t.get("forecast", [])) for a in result.get("areas", {}).values() for t in a.get("targets", {}).values())
        run = MarketIngestRun(source=SOURCE, status=status, points=n, detail=[result], error=error, finished_at=datetime.now(UTC))
        db.add(run)
        db.commit()
        return run.id


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m app.forecast.job")
    ap.add_argument("--since", default="2022-01-01")
    ap.add_argument("--months", type=int, default=24)
    ap.add_argument("--cache", default=str(Path.home() / ".cache" / "grideye-forecast"))
    ap.add_argument("--gdelt-budget-min", type=float, default=40)
    ap.add_argument("--areas", default="BE,DE,BRU,BER")
    ap.add_argument("--out", default="")
    ap.add_argument("--store", action="store_true", help="write the result to the database (DATABASE_URL)")
    a = ap.parse_args(argv)
    try:
        result = run(date.fromisoformat(a.since), a.months, Path(a.cache), a.gdelt_budget_min * 60, a.areas.split(","))
    except Exception as e:
        import traceback

        tb = traceback.format_exc()
        print(tb, file=sys.stderr)
        if a.store:
            store({"version": model.VERSION, "generated_at": datetime.now(UTC).isoformat(timespec="seconds")}, "failed", f"{type(e).__name__}: {e}\n{tb[-3000:]}")
        return 1
    if a.out:
        Path(a.out).write_text(json.dumps(result, indent=1))
    if a.store:
        print(f"stored run {store(result)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
