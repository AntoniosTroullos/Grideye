#!/usr/bin/env python3
"""
GRIDEYE Historical Extreme Weather & Grid-Impact Downloader

Downloads real historical meteorological data (Open-Meteo ERA5 Reanalysis, CC BY 4.0)
paired with matching European power-market outcomes (Energy-Charts / ENTSO-E day-ahead
prices & Belgian generation mix) for:

  1. A 7-year daily baseline (2020-01-01 to 2026-12-05) across 6 Elia/CWE hubs to
     derive empirical extreme-weather return thresholds (storms, floods, heatwaves,
     cold snaps, Dunkelflaute).
  2. Nine documented historical grid-impacting weather events in Belgium & CWE
     (2021–2025): hourly ERA5 weather + hourly BE/DE-LU/NL/FR day-ahead prices +
     Belgian generation by fuel.
  3. A deterministic, empirically computed summary table saved to
     `historical_weather_grid_events_summary.csv` (suitable for version control and
     direct use in scenario calibration).

Usage:
  python download_historical_weather_grid_impacts.py --out ./raw/historical_weather_grid_impacts
"""

from __future__ import annotations

import argparse
import csv
import json
import statistics
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

USER_AGENT = "GRIDEYE-WeatherImpactPipeline/1.0"

HUBS: dict[str, tuple[float, float, str]] = {
    "be_brussels_onshore": (50.85, 4.35, "Belgian load center"),
    "be_north_sea_offshore": (51.60, 2.80, "Belgian offshore wind / Princess Elisabeth zone"),
    "be_wallonia_meuse": (50.63, 5.57, "Meuse/Vesdre valley flood & thermal corridor"),
    "de_north_50hertz": (53.55, 9.99, "Northern Germany / 50Hertz-TenneT wind corridor"),
    "nl_north_sea_coast": (52.45, 4.55, "Netherlands wind & BE-NL interconnector zone"),
    "fr_north_meuse_border": (50.09, 4.80, "FR-BE border & Chooz/Meuse nuclear corridor"),
}

EVENTS: list[dict[str, str]] = [
    {
        "event_id": "2021_07_benelux_meuse_floods",
        "name": "Benelux & Meuse/Vesdre Extreme Floods",
        "category": "extreme_rainfall_flood",
        "start_date": "2021-07-11",
        "end_date": "2021-07-19",
        "primary_hub": "be_wallonia_meuse",
        "grid_impact_mechanism": "Substation flooding, HV/MV equipment water damage, access loss and multi-week restoration delays in Wallonia & western Germany",
    },
    {
        "event_id": "2022_02_storms_dudley_eunice_franklin",
        "name": "North Sea Windstorms Dudley, Eunice & Franklin",
        "category": "windstorm",
        "start_date": "2022-02-15",
        "end_date": "2022-02-22",
        "primary_hub": "be_north_sea_offshore",
        "grid_impact_mechanism": "Extreme gusts (>120 km/h), offshore wind high-speed cut-out risk, overhead line faults & storm curtailment across BE/NL/GB/DE",
    },
    {
        "event_id": "2022_07_08_europe_heatwave_drought",
        "name": "European Heatwave & River Drought",
        "category": "heatwave_drought",
        "start_date": "2022-07-15",
        "end_date": "2022-08-20",
        "primary_hub": "fr_north_meuse_border",
        "grid_impact_mechanism": "Thermal/nuclear river-cooling restrictions in France turning FR into net importer from BE/DE, overhead-line thermal derating, extreme summer prices",
    },
    {
        "event_id": "2022_12_cold_snap_low_wind",
        "name": "December 2022 CWE Cold Snap & Low Wind",
        "category": "cold_snap_low_wind",
        "start_date": "2022-12-08",
        "end_date": "2022-12-18",
        "primary_hub": "be_brussels_onshore",
        "grid_impact_mechanism": "Sharp heating-driven peak demand in BE & FR combined with low wind generation, high gas dispatch and tight reserve margins",
    },
    {
        "event_id": "2023_07_storm_poly",
        "name": "Summer Windstorm Poly (NL/BE/DE Coast)",
        "category": "windstorm",
        "start_date": "2023-07-04",
        "end_date": "2023-07-07",
        "primary_hub": "nl_north_sea_coast",
        "grid_impact_mechanism": "Unusual mid-summer gale gusts along North Sea coast causing fast wind ramps and distribution/transmission line trips",
    },
    {
        "event_id": "2023_11_storm_ciaran",
        "name": "Storm Ciaran (Channel, FR, BE, GB)",
        "category": "windstorm",
        "start_date": "2023-10-31",
        "end_date": "2023-11-05",
        "primary_hub": "be_north_sea_offshore",
        "grid_impact_mechanism": "Severe Atlantic cyclone hitting western Europe, widespread overhead-line outages in northern France/GB and high-wind offshore curtailment risk",
    },
    {
        "event_id": "2024_11_dunkelflaute_1",
        "name": "November 2024 CWE Dunkelflaute",
        "category": "dunkelflaute",
        "start_date": "2024-11-03",
        "end_date": "2024-11-10",
        "primary_hub": "be_north_sea_offshore",
        "grid_impact_mechanism": "Persistent fog/cloud and near-zero wind across DE/BE/NL causing steep evening residual load and >800 EUR/MWh DE-LU price spike spilling into BE/NL",
    },
    {
        "event_id": "2024_12_dunkelflaute_2",
        "name": "December 2024 Severe Dunkelflaute",
        "category": "dunkelflaute",
        "start_date": "2024-12-09",
        "end_date": "2024-12-16",
        "primary_hub": "de_north_50hertz",
        "grid_impact_mechanism": "Severe winter wind drought across Germany & Benelux triggering >900 EUR/MWh DE-LU hourly prices, high cross-border import stress and thermal peaking",
    },
    {
        "event_id": "2025_01_dunkelflaute_cold_spell",
        "name": "January 2025 Cold Spell & Low-Wind Episode",
        "category": "cold_snap_dunkelflaute",
        "start_date": "2025-01-13",
        "end_date": "2025-01-23",
        "primary_hub": "be_brussels_onshore",
        "grid_impact_mechanism": "Sustained mid-winter cold temperatures and weak offshore/onshore wind lifting Belgian & CWE residual load, gas burn, and day-ahead electricity prices",
    },
]


def fetch_json(url: str, timeout: int = 60, retries: int = 5) -> dict[str, Any]:
    last_err: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            req = Request(url, headers={"User-Agent": USER_AGENT})
            with urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except HTTPError as e:
            last_err = e
            if 400 <= e.code < 500 and e.code != 429:
                raise
            wait_s = 3.0 * (2 ** (attempt - 1)) if e.code == 429 else 1.5 * attempt
            time.sleep(wait_s)
        except (URLError, TimeoutError) as e:
            last_err = e
            time.sleep(1.5 * attempt)
    assert last_err is not None
    raise last_err


def _read_csv_col(path: Path, col: str) -> list[float]:
    out: list[float] = []
    with path.open("r", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            val = row.get(col, "")
            if val not in ("", None):
                try:
                    out.append(float(val))
                except ValueError:
                    pass
    return out


def _has_rows(path: Path) -> bool:
    if not path.exists() or path.stat().st_size < 40:
        return False
    with path.open("r", encoding="utf-8", errors="replace") as f:
        return sum(1 for _ in f) > 1


def download_multiyear_daily_baseline(
    out_dir: Path, start_date: str, end_date: str
) -> list[dict[str, Any]]:
    """Downloads 7-year daily ERA5 historical weather for all 6 Elia/CWE hubs."""
    daily_dir = out_dir / "daily_baseline_2020_2026"
    daily_dir.mkdir(parents=True, exist_ok=True)
    daily_vars = [
        "temperature_2m_max",
        "temperature_2m_min",
        "temperature_2m_mean",
        "precipitation_sum",
        "rain_sum",
        "snowfall_sum",
        "wind_speed_10m_max",
        "wind_gusts_10m_max",
        "shortwave_radiation_sum",
    ]
    entries = []
    for hub, (lat, lon, desc) in HUBS.items():
        params = urlencode(
            {
                "latitude": lat,
                "longitude": lon,
                "start_date": start_date,
                "end_date": end_date,
                "daily": ",".join(daily_vars),
                "timezone": "UTC",
            }
        )
        url = f"https://archive-api.open-meteo.com/v1/archive?{params}"
        target = daily_dir / f"era5_daily_{hub}_{start_date}_{end_date}.csv"
        if _has_rows(target):
            with target.open("r", encoding="utf-8") as f:
                n_rows = max(0, sum(1 for _ in f) - 1)
            print(f"[Baseline] {hub}: cached {n_rows:,} days -> {target.name}")
            entries.append({"hub": hub, "description": desc, "file": str(target), "rows": n_rows, "status": "ok"})
            continue
        try:
            payload = fetch_json(url)
            daily = payload.get("daily", {})
            times = daily.get("time", [])
            with target.open("w", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                w.writerow(["date_utc"] + daily_vars)
                for i, d in enumerate(times):
                    w.writerow([d] + [daily.get(v, [None] * len(times))[i] for v in daily_vars])
            print(f"[Baseline] {hub}: saved {len(times):,} days -> {target.name}")
            entries.append({"hub": hub, "description": desc, "file": str(target), "rows": len(times), "status": "ok"})
        except Exception as e:
            print(f"[Baseline] WARN {hub}: {e}")
            entries.append({"hub": hub, "description": desc, "file": None, "rows": 0, "status": "error", "note": str(e)})
        time.sleep(1.2)
    return entries


def _safe_stat(vals: list[float], fn) -> float | None:
    clean = [v for v in vals if v is not None]
    return round(float(fn(clean)), 2) if clean else None


def download_event_windows(
    out_dir: Path, summary_csv_path: Path
) -> list[dict[str, Any]]:
    """Downloads hourly weather + CWE day-ahead prices + BE fuel mix for each historical grid-impact event."""
    events_dir = out_dir / "events"
    events_dir.mkdir(parents=True, exist_ok=True)

    hourly_vars = [
        "temperature_2m",
        "wind_speed_100m",
        "wind_gusts_10m",
        "precipitation",
        "shortwave_radiation",
        "cloud_cover",
    ]
    event_hubs = ["be_brussels_onshore", "be_north_sea_offshore", "be_wallonia_meuse", "de_north_50hertz"]

    summary_rows: list[dict[str, Any]] = []

    for ev in EVENTS:
        ev_id = ev["event_id"]
        ev_dir = events_dir / ev_id
        ev_dir.mkdir(parents=True, exist_ok=True)
        start, end = ev["start_date"], ev["end_date"]
        primary_hub = ev["primary_hub"]
        hubs_to_fetch = list(dict.fromkeys([primary_hub] + event_hubs))

        print(f"\n[Event] {ev_id} ({start} .. {end})")

        primary_weather: dict[str, list[float]] = {}
        offshore_wind: list[float] = []

        # 1. Hourly ERA5 weather for key hubs
        for hub in hubs_to_fetch:
            lat, lon, _ = HUBS[hub]
            params = urlencode(
                {
                    "latitude": lat,
                    "longitude": lon,
                    "start_date": start,
                    "end_date": end,
                    "hourly": ",".join(hourly_vars),
                    "timezone": "UTC",
                }
            )
            url = f"https://archive-api.open-meteo.com/v1/archive?{params}"
            target = ev_dir / f"weather_hourly_{hub}.csv"
            if not _has_rows(target):
                try:
                    payload = fetch_json(url)
                    h = payload.get("hourly", {})
                    times = h.get("time", [])
                    with target.open("w", newline="", encoding="utf-8") as f:
                        w = csv.writer(f)
                        w.writerow(["timestamp_utc"] + hourly_vars)
                        for i, t in enumerate(times):
                            w.writerow([t] + [h.get(v, [None] * len(times))[i] for v in hourly_vars])
                    print(f"        weather {hub}: fetched {len(times)} hours")
                except Exception as e:
                    print(f"        WARN weather {hub}: {e}")
                time.sleep(0.8)
            if _has_rows(target):
                if hub == primary_hub:
                    for v in hourly_vars:
                        primary_weather[v] = _read_csv_col(target, v)
                if hub == "be_north_sea_offshore":
                    offshore_wind = _read_csv_col(target, "wind_speed_100m")

        # 2. Matching hourly day-ahead prices (BE, DE-LU, NL, FR) from Energy-Charts
        price_stats: dict[str, tuple[float | None, float | None]] = {}
        for bzn in ("BE", "DE-LU", "NL", "FR"):
            url = f"https://api.energy-charts.info/price?bzn={bzn}&start={start}&end={end}"
            target = ev_dir / f"price_{bzn}.csv"
            if not _has_rows(target):
                try:
                    payload = fetch_json(url)
                    ts_list = payload.get("unix_seconds", [])
                    prices = payload.get("price", [])
                    with target.open("w", newline="", encoding="utf-8") as f:
                        w = csv.writer(f)
                        w.writerow(["timestamp_utc", "price_eur_mwh"])
                        for ts, p in zip(ts_list, prices):
                            if p is not None:
                                w.writerow([datetime.fromtimestamp(ts, tz=timezone.utc).isoformat(), p])
                    print(f"        price {bzn}: fetched {len(ts_list)} pts")
                except Exception as e:
                    print(f"        WARN price {bzn}: {e}")
                time.sleep(1.5)
            if _has_rows(target):
                clean_p = _read_csv_col(target, "price_eur_mwh")
                price_stats[bzn] = (_safe_stat(clean_p, statistics.mean), _safe_stat(clean_p, max))
            else:
                price_stats[bzn] = (None, None)

        # 3. Matching Belgian public power generation & load from Energy-Charts
        be_wind_min_mw: float | None = None
        be_load_max_mw: float | None = None
        target_pp = ev_dir / "be_public_power.csv"
        if not _has_rows(target_pp):
            try:
                url = f"https://api.energy-charts.info/public_power?country=be&start={start}&end={end}"
                payload = fetch_json(url)
                ts_list = payload.get("unix_seconds", [])
                ptypes = payload.get("production_types", [])
                cols = [pt["name"] for pt in ptypes]
                with target_pp.open("w", newline="", encoding="utf-8") as f:
                    w = csv.writer(f)
                    w.writerow(["timestamp_utc"] + cols)
                    for i, ts in enumerate(ts_list):
                        iso = datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()
                        w.writerow([iso] + [pt["data"][i] if i < len(pt["data"]) else "" for pt in ptypes])
                print(f"        BE public_power: fetched {len(ts_list)} pts")
            except Exception as e:
                print(f"        WARN BE public_power: {e}")
            time.sleep(1.5)
        if _has_rows(target_pp):
            with target_pp.open("r", encoding="utf-8") as f:
                rdr = csv.DictReader(f)
                fieldnames = rdr.fieldnames or []
                wind_cols = [c for c in fieldnames if "wind" in c.lower()]
                load_col = next((c for c in fieldnames if c.lower() == "load"), None)
                total_wind: list[float] = []
                loads: list[float] = []
                for r in rdr:
                    w_vals = [float(r[c]) for c in wind_cols if r.get(c) not in ("", None)]
                    if w_vals:
                        total_wind.append(sum(w_vals))
                    if load_col and r.get(load_col) not in ("", None):
                        loads.append(float(r[load_col]))
                be_wind_min_mw = _safe_stat(total_wind, min)
                be_load_max_mw = _safe_stat(loads, max)

        # Compute rolling 24h max rainfall on primary hub
        precip = primary_weather.get("precipitation", [])
        max_24h_rain_mm = None
        if len(precip) >= 24:
            max_24h_rain_mm = round(max(sum(precip[i : i + 24]) for i in range(len(precip) - 23)), 2)

        row = {
            "event_id": ev_id,
            "name": ev["name"],
            "category": ev["category"],
            "start_date": start,
            "end_date": end,
            "primary_hub": primary_hub,
            "primary_temp_min_c": _safe_stat(primary_weather.get("temperature_2m", []), min),
            "primary_temp_max_c": _safe_stat(primary_weather.get("temperature_2m", []), max),
            "primary_wind_gust_max_kmh": _safe_stat(primary_weather.get("wind_gusts_10m", []), max),
            "be_offshore_wind100m_mean_kmh": _safe_stat(offshore_wind, statistics.mean),
            "be_offshore_wind100m_min_kmh": _safe_stat(offshore_wind, min),
            "primary_max_24h_rain_mm": max_24h_rain_mm,
            "be_price_mean_eur_mwh": price_stats.get("BE", (None, None))[0],
            "be_price_max_eur_mwh": price_stats.get("BE", (None, None))[1],
            "delu_price_max_eur_mwh": price_stats.get("DE-LU", (None, None))[1],
            "nl_price_max_eur_mwh": price_stats.get("NL", (None, None))[1],
            "fr_price_max_eur_mwh": price_stats.get("FR", (None, None))[1],
            "be_wind_gen_min_mw": be_wind_min_mw,
            "be_load_max_mw": be_load_max_mw,
            "grid_impact_mechanism": ev["grid_impact_mechanism"],
            "weather_source": "Open-Meteo ERA5 Archive (CC BY 4.0)",
            "market_source": "Energy-Charts / ENTSO-E",
        }
        summary_rows.append(row)

    # Save version-controllable summary CSV
    if summary_rows:
        summary_csv_path.parent.mkdir(parents=True, exist_ok=True)
        with summary_csv_path.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(summary_rows[0].keys()))
            w.writeheader()
            w.writerows(summary_rows)
        print(f"\n[Summary] Saved {len(summary_rows)} empirical grid-impact weather events -> {summary_csv_path}")

    return summary_rows


def main() -> None:
    parser = argparse.ArgumentParser(description="Download historical extreme weather & grid-impact datasets for Belgium & CWE.")
    parser.add_argument("--out", default="./raw/historical_weather_grid_impacts", help="Raw output directory")
    parser.add_argument("--summary", default="./historical_weather_grid_events_summary.csv", help="Summary CSV output path")
    parser.add_argument("--baseline-start", default="2020-01-01", help="Baseline daily weather start YYYY-MM-DD")
    parser.add_argument("--baseline-end", default="2026-12-05", help="Baseline daily weather end YYYY-MM-DD")
    args = parser.parse_args()

    out_dir = Path(args.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    baseline = download_multiyear_daily_baseline(out_dir, args.baseline_start, args.baseline_end)
    events = download_event_windows(out_dir, Path(args.summary).resolve())

    manifest_path = out_dir / "weather_impacts_manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "generated_at_utc": datetime.now(timezone.utc).isoformat(),
                "baseline_window": {"start": args.baseline_start, "end": args.baseline_end},
                "baseline_hubs": baseline,
                "events_count": len(events),
                "events_summary_csv": str(Path(args.summary).resolve()),
                "events": events,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"Done. Weather impact manifest written to {manifest_path}")


if __name__ == "__main__":
    main()
