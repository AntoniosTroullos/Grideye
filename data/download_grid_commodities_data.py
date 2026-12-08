#!/usr/bin/env python3
"""
GRIDEYE Grid-Impact Commodities & CAPEX Input Price Trends Downloader

Downloads 5 years of daily price trends (Yahoo Finance public chart API — non-commercial
hackathon prototype; swap for a licensed commodity/market-data feed before commercial use)
for the physical commodities and FX rates that directly drive European TSO grid CAPEX,
equipment procurement, and wholesale power dispatch costs:

  Metals / Grid CAPEX Inputs:
    - Copper Futures (HG=F, USD/lb -> also converted to EUR/tonne) — HVDC/HVAC cables & transformer windings
    - Aluminum Futures (ALI=F, USD/mt -> EUR/tonne) — 220-380 kV overhead conductors & busbars
    - HRC Steel Futures (HRC=F, USD/short ton -> EUR/tonne) — pylons, monopiles, substations, transformer cores
    - Lithium & Battery Tech ETF (LIT, USD) — utility-scale BESS storage cost proxy

  Power Generation Fuels & Carbon:
    - Dutch TTF Natural Gas Futures (TTF=F, EUR/MWh) — primary CWE/Belgian marginal electricity price setter
    - Henry Hub Natural Gas Futures (NG=F, USD/MMBtu) — global LNG & Atlantic spread benchmark
    - Brent Crude Oil Futures (BZ=F, USD/bbl) — offshore cable-laying vessels & construction logistics
    - Rotterdam Coal Futures (MTF=F, USD/mt) — European coal/gas thermal switching benchmark
    - European / Global Carbon Allowance ETFs (KEUA, KRBN) — EU ETS carbon dispatch cost proxy
    - Uranium / Nuclear ETF (URA) — BE/FR nuclear fuel supply benchmark

  FX Benchmark:
    - EUR/USD (EURUSD=X) — converts USD commodity quotes into EUR project CAPEX

Also builds:
  - `data/raw/commodities_grid_impact/commodities_eur_panel_5y.csv`: aligned daily EUR panel
    including a deterministic Grid Material Cost Index (Base=100; 50% Copper + 25% Aluminum + 25% Steel).
  - `data/grid_commodities_summary.csv`: lightweight summary table (latest, 30d/1y/3y % change,
    5y min/max, annualized volatility, and grid-impact mechanism).

Usage:
  python download_grid_commodities_data.py --range 5y --out ./raw/commodities_grid_impact
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import statistics
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

USER_AGENT = "Mozilla/5.0 GRIDEYE-CommoditiesPipeline/1.0"

# (key, symbol, name, category, unit, grid_impact_mechanism)
SERIES: list[tuple[str, str, str, str, str, str]] = [
    ("copper_futures", "HG=F", "Copper Futures (COMEX)", "grid_capex_metal", "USD/lb",
     "Primary conductor material in HVDC/HVAC subsea & underground cables and power transformer windings"),
    ("aluminum_futures", "ALI=F", "Aluminum Futures (COMEX)", "grid_capex_metal", "USD/tonne",
     "Primary material in 220-380 kV overhead transmission conductors (ACSR/ACCC) and substation busbars"),
    ("hrc_steel_futures", "HRC=F", "Hot-Rolled Coil Steel Futures", "grid_capex_metal", "USD/short_ton",
     "Transmission towers/pylons, offshore substation topsides & monopiles, electrical steel core proxy"),
    ("ttf_natural_gas", "TTF=F", "Dutch TTF Natural Gas Futures", "power_fuel", "EUR/MWh",
     "Primary marginal electricity price setter in Belgium & CWE; drives wholesale spikes and redispatch costs"),
    ("henry_hub_gas", "NG=F", "Henry Hub Natural Gas Futures", "power_fuel", "USD/MMBtu",
     "Global LNG benchmark setting Atlantic LNG import economics into Zeebrugge terminal"),
    ("brent_crude", "BZ=F", "Brent Crude Oil Futures", "power_fuel", "USD/bbl",
     "Drives offshore cable-laying vessel charter fuel, heavy transport logistics and backup diesel generation"),
    ("rotterdam_coal", "MTF=F", "API2 Rotterdam Coal Futures", "power_fuel", "USD/tonne",
     "European thermal coal benchmark influencing German dispatch merit order and BE-DE cross-border flows"),
    ("global_carbon_krbn", "KRBN", "Global Carbon Strategy ETF (EU ETS heavy)", "carbon", "USD/share",
     "Carbon allowance price proxy directly adding EUR/MWh to fossil-fired dispatch and congestion costs"),
    ("uranium_ura", "URA", "Uranium & Nuclear ETF", "power_fuel", "USD/share",
     "Nuclear fuel cycle benchmark relevant to Belgian (Doel/Tihange) and French nuclear baseload corridor"),
    ("lithium_battery_lit", "LIT", "Lithium & Battery Tech ETF", "storage_capex", "USD/share",
     "Utility-scale battery energy storage (BESS) supply-chain and CAPEX sentiment proxy"),
    ("eur_usd_fx", "EURUSD=X", "EUR/USD Exchange Rate", "fx_macro", "USD per EUR",
     "Converts USD-denominated global metals & fuels into EUR CAPEX for Elia Group projects"),
]


def fetch_yahoo_daily(symbol: str, range_str: str = "5y", retries: int = 3) -> dict[str, Any]:
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range={range_str}&interval=1d"
    last_err: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            req = Request(url, headers={"User-Agent": USER_AGENT})
            with urlopen(req, timeout=20) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except (HTTPError, URLError, TimeoutError) as e:
            last_err = e
            time.sleep(1.5 * attempt)
    assert last_err is not None
    raise last_err


def pct_change(series: list[tuple[str, float]], lookback_days: int) -> float | None:
    if len(series) < 2:
        return None
    end_d, end_v = series[-1]
    end_dt = datetime.fromisoformat(end_d)
    target_ord = end_dt.toordinal() - lookback_days
    # Find closest trading day on or before target_ord
    prev_v = None
    for d, v in series:
        if datetime.fromisoformat(d).toordinal() <= target_ord:
            prev_v = v
        else:
            break
    if prev_v is None or prev_v == 0:
        return None
    return round(((end_v - prev_v) / prev_v) * 100.0, 2)


def annualized_vol_pct(series: list[tuple[str, float]], window: int = 252) -> float | None:
    tail = [v for _, v in series[-window:] if v and v > 0]
    if len(tail) < 20:
        return None
    rets = [math.log(tail[i] / tail[i - 1]) for i in range(1, len(tail))]
    return round(statistics.stdev(rets) * math.sqrt(252) * 100.0, 2)


def main() -> None:
    parser = argparse.ArgumentParser(description="Download 5-year daily grid-impact commodity price trends.")
    parser.add_argument("--range", dest="range_str", default="5y", help="Yahoo Finance range (default: 5y)")
    parser.add_argument("--out", default="./raw/commodities_grid_impact", help="Raw output directory")
    parser.add_argument("--summary", default="./grid_commodities_summary.csv", help="Summary CSV output path")
    args = parser.parse_args()

    out_dir = Path(args.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    daily_closes: dict[str, dict[str, float]] = {}
    summary_rows: list[dict[str, Any]] = []
    manifest_entries: list[dict[str, Any]] = []

    for key, symbol, name, category, unit, mechanism in SERIES:
        target = out_dir / f"{key}_{args.range_str}_daily.csv"
        try:
            payload = fetch_yahoo_daily(symbol, args.range_str)
            res = payload["chart"]["result"][0]
            meta = res.get("meta", {})
            ts_list = res.get("timestamp") or []
            q = (res.get("indicators", {}).get("quote") or [{}])[0]
            opens = q.get("open") or []
            highs = q.get("high") or []
            lows = q.get("low") or []
            closes = q.get("close") or []
            vols = q.get("volume") or []

            clean_series: list[tuple[str, float]] = []
            with target.open("w", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                w.writerow(["date_utc", "open", "high", "low", "close", "volume"])
                seen_dates: set[str] = set()
                for i, ts in enumerate(ts_list):
                    c = closes[i] if i < len(closes) else None
                    if c is None:
                        continue
                    d_str = datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")
                    if d_str in seen_dates:
                        continue
                    seen_dates.add(d_str)
                    o = opens[i] if i < len(opens) else None
                    h = highs[i] if i < len(highs) else None
                    lo = lows[i] if i < len(lows) else None
                    vol = vols[i] if i < len(vols) else None
                    w.writerow([d_str, o, h, lo, round(float(c), 4), vol])
                    clean_series.append((d_str, float(c)))

            if not clean_series:
                target.unlink(missing_ok=True)
                raise ValueError("No valid closing prices returned")

            daily_closes[key] = dict(clean_series)
            vals = [v for _, v in clean_series]
            row = {
                "key": key,
                "symbol": symbol,
                "name": name,
                "category": category,
                "unit": unit,
                "currency": meta.get("currency") or "",
                "start_date": clean_series[0][0],
                "end_date": clean_series[-1][0],
                "trading_days": len(clean_series),
                "latest_close": round(clean_series[-1][1], 4),
                "change_30d_pct": pct_change(clean_series, 30),
                "change_1y_pct": pct_change(clean_series, 365),
                "change_3y_pct": pct_change(clean_series, 365 * 3),
                "min_5y": round(min(vals), 4),
                "max_5y": round(max(vals), 4),
                "vol_1y_ann_pct": annualized_vol_pct(clean_series),
                "grid_impact_mechanism": mechanism,
                "source": "Yahoo Finance (non-commercial hackathon prototype)",
            }
            summary_rows.append(row)
            manifest_entries.append({"key": key, "symbol": symbol, "file": str(target), "rows": len(clean_series), "status": "ok"})
            print(f"[OK] {key:22s} ({symbol:8s}): {len(clean_series):4d} days | last={row['latest_close']} {unit} | 1Y={row['change_1y_pct']}%")
        except Exception as e:
            print(f"[WARN] {key} ({symbol}): {e}")
            manifest_entries.append({"key": key, "symbol": symbol, "file": None, "rows": 0, "status": "error", "note": str(e)})
        time.sleep(0.25)

    # Build aligned EUR-converted daily panel + deterministic Grid Material Cost Index (Base=100)
    # Unit conversions:
    #   Copper HG=F (USD/lb) * 2204.6226 = USD/tonne -> / EURUSD = EUR/tonne
    #   Aluminum ALI=F (USD/tonne) -> / EURUSD = EUR/tonne
    #   Steel HRC=F (USD/short ton) * 1.102311 = USD/tonne -> / EURUSD = EUR/tonne
    fx = daily_closes.get("eur_usd_fx", {})
    cu = daily_closes.get("copper_futures", {})
    al = daily_closes.get("aluminum_futures", {})
    st = daily_closes.get("hrc_steel_futures", {})
    ttf = daily_closes.get("ttf_natural_gas", {})
    brent = daily_closes.get("brent_crude", {})
    coal = daily_closes.get("rotterdam_coal", {})
    krbn = daily_closes.get("global_carbon_krbn", {})

    all_dates = sorted(set(cu) | set(al) | set(st) | set(ttf))
    panel_path = out_dir / f"commodities_eur_panel_{args.range_str}.csv"
    last_fx, last_cu, last_al, last_st, last_ttf, last_br, last_co, last_cr = (None,) * 8
    base_cu, base_al, base_st = None, None, None
    panel_rows = 0

    with panel_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow([
            "date_utc",
            "eur_usd",
            "copper_eur_tonne",
            "aluminum_eur_tonne",
            "steel_eur_tonne",
            "ttf_gas_eur_mwh",
            "brent_eur_bbl",
            "coal_eur_tonne",
            "carbon_krbn_eur",
            "grid_material_cost_index_base100",
        ])
        for d in all_dates:
            if d in fx: last_fx = fx[d]
            if d in cu: last_cu = cu[d]
            if d in al: last_al = al[d]
            if d in st: last_st = st[d]
            if d in ttf: last_ttf = ttf[d]
            if d in brent: last_br = brent[d]
            if d in coal: last_co = coal[d]
            if d in krbn: last_cr = krbn[d]
            if not last_fx:
                continue
            cu_eur = (last_cu * 2204.6226 / last_fx) if last_cu else None
            al_eur = (last_al / last_fx) if last_al else None
            st_eur = (last_st * 1.102311 / last_fx) if last_st else None
            br_eur = (last_br / last_fx) if last_br else None
            co_eur = (last_co / last_fx) if last_co else None
            cr_eur = (last_cr / last_fx) if last_cr else None

            idx_val = None
            if cu_eur and al_eur and st_eur:
                if base_cu is None:
                    base_cu, base_al, base_st = cu_eur, al_eur, st_eur
                # Weighted HV-grid material index: 50% Copper + 25% Aluminum + 25% Steel
                idx_val = round(
                    100.0 * (0.50 * (cu_eur / base_cu) + 0.25 * (al_eur / base_al) + 0.25 * (st_eur / base_st)),
                    2,
                )

            w.writerow([
                d,
                round(last_fx, 4),
                round(cu_eur, 2) if cu_eur else "",
                round(al_eur, 2) if al_eur else "",
                round(st_eur, 2) if st_eur else "",
                round(last_ttf, 2) if last_ttf else "",
                round(br_eur, 2) if br_eur else "",
                round(co_eur, 2) if co_eur else "",
                round(cr_eur, 2) if cr_eur else "",
                idx_val if idx_val is not None else "",
            ])
            panel_rows += 1

    print(f"[OK] Built EUR-converted panel + Grid Material Cost Index -> {panel_path.name} ({panel_rows:,} rows)")

    # Write committed summary CSV
    summary_path = Path(args.summary).resolve()
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    if summary_rows:
        with summary_path.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(summary_rows[0].keys()))
            w.writeheader()
            w.writerows(summary_rows)
        print(f"[Summary] Saved {len(summary_rows)} commodity summaries -> {summary_path}")

    manifest_path = out_dir / "commodities_manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "generated_at_utc": datetime.now(timezone.utc).isoformat(),
                "range": args.range_str,
                "panel_csv": str(panel_path),
                "panel_rows": panel_rows,
                "material_index_formula": "100 * (0.50 * Copper_EUR/t + 0.25 * Aluminum_EUR/t + 0.25 * Steel_EUR/t) normalized to first joint trading day",
                "summary_csv": str(summary_path),
                "series": manifest_entries,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"Done. Manifest written to {manifest_path}")


if __name__ == "__main__":
    main()
