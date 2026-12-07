#!/usr/bin/env python3
"""
GRIDEYE Cross-Border Grid, Market, Weather, Congestion, Gas & Equipment-Tender Downloader

Downloads real, publicly available datasets for Belgium and its electrical neighbours
(FR, DE, NL, GB) to support GRIDEYE risk calibration, scenario modeling (delay-v1,
delay-cost-v1, disruption economics), and PyPSA/finance validation.

Sources (all public, zero API key required except optional ENTSO-E XML):
  1. Belgium — Elia Open Data (Explore API v2.1): validated/realtime load, border flows,
     wind, solar, generation by fuel, imbalance prices, CO2 intensity.
  2. France — RTE ODRÉ Open Data (Explore API v2.1): eCO2mix national load, generation mix,
     and cross-border exchanges (incl. Belgium).
  3. Germany — SMARD / Bundesnetzagentur REST API: load, residual load, solar, wind
     onshore/offshore, gas, lignite, hard coal, hydro, DE-LU day-ahead price.
  4. CWE Harmonized (BE, NL, DE-LU, FR) — Energy-Charts (Fraunhofer ISE / ENTSO-E):
     day-ahead prices, public power generation by fuel, cross-border physical flows (cbpf).
     Provides complete Netherlands coverage without requiring an ENTSO-E token.
  5. United Kingdom — NESO Historic Demand & Interconnectors CSV (incl. NEMO_FLOW to BE)
     + Elexon BMRS FUELINST (recent GB generation & interconnector mix).
  6. Netherlands (optional XML) — ENTSO-E Transparency API (if ENTSOE_API_TOKEN is set).
  7. Flow-Based Congestion — JAO Core Publication Tool: maxNetPos & Elia/Core shadowPrices.
  8. Gas Supply — ENTSOG Transparency API: Fluxys Belgium (BE-TSO-0001) daily physical flows.
  9. Weather — Open-Meteo Archive API (CC BY 4.0): hourly temperature, 100 m wind,
     shortwave solar radiation, and cloud cover for BE onshore, BE North Sea offshore,
     NL, DE, FR, and GB.
 10. EU Grid Equipment Tenders — TED Search API v3: 2026 notices for cables (31321000),
     transformers (31170000), switchgear (31214000), and power lines (45231400) in
     BEL, DEU, NLD, and FRA (for CAPEX / equipment-price and supplier risk analysis).

Usage:
  python download_belgium_neighbors_grid_data.py --start 2026-09-01 --end 2026-12-06 --out ./raw
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

USER_AGENT = "GRIDEYE-DataPipeline/1.1"


def fetch_url(
    url: str,
    *,
    data: bytes | None = None,
    headers: dict[str, str] | None = None,
    timeout: int = 60,
    retries: int = 3,
) -> bytes:
    req_headers = {"User-Agent": USER_AGENT}
    if headers:
        req_headers.update(headers)
    last_err: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            req = Request(url, data=data, headers=req_headers)
            with urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except HTTPError as e:
            last_err = e
            if 400 <= e.code < 500 and e.code != 429:
                raise
            time.sleep(1.5 * attempt)
        except (URLError, TimeoutError) as e:
            last_err = e
            time.sleep(1.5 * attempt)
    assert last_err is not None
    raise last_err


def count_csv_rows(path: Path) -> int:
    try:
        with path.open("r", encoding="utf-8", errors="replace") as f:
            return max(0, sum(1 for _ in f) - 1)
    except OSError:
        return 0


def record_entry(
    manifest: list[dict[str, Any]],
    *,
    source: str,
    dataset: str,
    path: Path | None,
    status: str,
    licence: str,
    rows: int | None = None,
    note: str = "",
) -> None:
    manifest.append(
        {
            "source": source,
            "dataset": dataset,
            "file": str(path) if path else None,
            "bytes": path.stat().st_size if path and path.exists() else 0,
            "rows": rows,
            "status": status,
            "licence": licence,
            "note": note,
        }
    )


def download_elia_belgium(
    out_dir: Path, start_date: str, end_date: str, manifest: list[dict[str, Any]]
) -> None:
    """Downloads Belgian load, border flows, wind, solar, fuel mix, imbalance prices, and CO2 intensity."""
    be_dir = out_dir / "belgium_elia"
    be_dir.mkdir(parents=True, exist_ok=True)
    lic = "Elia Open Data Licence (opendata.elia.be)"

    datasets = {
        "ods001_total_load_validated": True,
        "ods002_total_load_realtime": False,
        "ods026_physical_flows_by_border_validated": True,
        "ods160_physical_flows_by_border_realtime": False,
        "ods086_wind_power_forecast_and_measured": False,
        "ods210_solar_power_forecast_and_measured": True,
        "ods134_imbalance_prices_validated": True,
        "ods162_imbalance_prices_realtime": False,
        "ods192_co2_intensity": True,
        "ods201_generation_by_fuel": True,
    }

    for key, use_range in datasets.items():
        dataset_id = key.split("_")[0]
        params_dict: dict[str, str] = {"timezone": "UTC"}
        if use_range:
            params_dict["where"] = f"datetime >= '{start_date}' AND datetime <= '{end_date}'"
        url = (
            f"https://opendata.elia.be/api/explore/v2.1/catalog/datasets/"
            f"{dataset_id}/exports/csv?{urlencode(params_dict)}"
        )
        suffix = f"_{start_date}_{end_date}" if use_range else "_latest"
        target = be_dir / f"{key}{suffix}.csv"
        try:
            print(f"[BE/Elia] Downloading {dataset_id} -> {target.name}")
            raw = fetch_url(url, timeout=90)
            target.write_bytes(raw)
            rows = count_csv_rows(target)
            print(f"          saved {rows:,} rows ({len(raw):,} bytes)")
            record_entry(manifest, source="Elia Open Data", dataset=key, path=target, status="ok", licence=lic, rows=rows)
        except Exception as e:
            print(f"[BE/Elia] WARN {dataset_id}: {e}")
            record_entry(manifest, source="Elia Open Data", dataset=key, path=None, status="error", licence=lic, note=str(e))
        time.sleep(0.4)


def download_rte_france(
    out_dir: Path, start_date: str, end_date: str, manifest: list[dict[str, Any]]
) -> None:
    """Downloads French eCO2mix national load, generation mix, and cross-border exchanges (incl. BE)."""
    fr_dir = out_dir / "france_rte"
    fr_dir.mkdir(parents=True, exist_ok=True)
    lic = "Licence Ouverte / Open Licence v2.0 (RTE ODRÉ)"

    datasets = [
        ("eco2mix-national-tr", start_date, end_date),
        # Consolidated definitive series lags ~3 months (through 2026-08-31); fetch preceding quarter if range starts later
        (
            "eco2mix-national-cons-def",
            "2026-06-01" if start_date > "2026-08-31" else start_date,
            min(end_date, "2026-08-31"),
        ),
    ]

    for dataset_id, ds_start, ds_end in datasets:
        where_clause = f"date_heure >= '{ds_start}' AND date_heure <= '{ds_end}'"
        params = urlencode({"where": where_clause, "timezone": "UTC"})
        url = f"https://odre.opendatasoft.com/api/explore/v2.1/catalog/datasets/{dataset_id}/exports/csv?{params}"
        target = fr_dir / f"{dataset_id}_{ds_start}_{ds_end}.csv"
        try:
            print(f"[FR/RTE] Downloading {dataset_id} -> {target.name}")
            raw = fetch_url(url, timeout=90)
            target.write_bytes(raw)
            rows = count_csv_rows(target)
            print(f"         saved {rows:,} rows ({len(raw):,} bytes)")
            record_entry(manifest, source="RTE ODRÉ", dataset=dataset_id, path=target, status="ok", licence=lic, rows=rows)
        except Exception as e:
            print(f"[FR/RTE] WARN {dataset_id}: {e}")
            record_entry(manifest, source="RTE ODRÉ", dataset=dataset_id, path=None, status="error", licence=lic, note=str(e))
        time.sleep(0.4)


def download_smard_germany(
    out_dir: Path,
    start_date: str,
    end_date: str,
    resolution: str,
    manifest: list[dict[str, Any]],
) -> None:
    """Downloads German (DE / DE-LU) load, residual load, generation by fuel, and day-ahead price from SMARD."""
    de_dir = out_dir / "germany_smard"
    de_dir.mkdir(parents=True, exist_ok=True)
    lic = "CC BY 4.0 (Bundesnetzagentur | SMARD.de)"

    start_ms = int(datetime.fromisoformat(start_date).replace(tzinfo=timezone.utc).timestamp() * 1000)
    end_ms = int((datetime.fromisoformat(end_date).replace(tzinfo=timezone.utc) + timedelta(days=1)).timestamp() * 1000) - 1

    filters = {
        "410_total_grid_load": ("410", "DE"),
        "4359_residual_load": ("4359", "DE"),
        "4068_solar": ("4068", "DE"),
        "4067_wind_onshore": ("4067", "DE"),
        "1225_wind_offshore": ("1225", "DE"),
        "4071_natural_gas": ("4071", "DE"),
        "1223_lignite": ("1223", "DE"),
        "4069_hard_coal": ("4069", "DE"),
        "1226_hydro": ("1226", "DE"),
        "4169_day_ahead_price_DELU": ("4169", "DE-LU"),
    }

    for name, (fid, region) in filters.items():
        try:
            idx_url = f"https://www.smard.de/app/chart_data/{fid}/{region}/index_{resolution}.json"
            idx_data = json.loads(fetch_url(idx_url).decode("utf-8"))
            timestamps = [
                ts
                for ts in idx_data.get("timestamps", [])
                if (start_ms - 7 * 86400 * 1000) <= ts <= end_ms
            ]

            records: dict[str, Any] = {}
            for ts in timestamps:
                ts_url = f"https://www.smard.de/app/chart_data/{fid}/{region}/{fid}_{region}_{resolution}_{ts}.json"
                chunk = json.loads(fetch_url(ts_url).decode("utf-8"))
                for row_ts, val in chunk.get("series", []):
                    if start_ms <= row_ts <= end_ms and val is not None:
                        iso_ts = datetime.fromtimestamp(row_ts / 1000, tz=timezone.utc).isoformat()
                        records[iso_ts] = val
                time.sleep(0.15)

            target = de_dir / f"smard_{name}_{region}_{resolution}_{start_date}_{end_date}.csv"
            lines = ["timestamp_utc,value"] + [f"{k},{records[k]}" for k in sorted(records)]
            target.write_text("\n".join(lines) + "\n", encoding="utf-8")
            print(f"[DE/SMARD] Saved {len(records):,} rows -> {target.name}")
            record_entry(manifest, source="SMARD / Bundesnetzagentur", dataset=name, path=target, status="ok", licence=lic, rows=len(records))
        except Exception as e:
            print(f"[DE/SMARD] WARN {name}: {e}")
            record_entry(manifest, source="SMARD / Bundesnetzagentur", dataset=name, path=None, status="error", licence=lic, note=str(e))


def download_energy_charts_cwe(
    out_dir: Path, start_date: str, end_date: str, manifest: list[dict[str, Any]]
) -> None:
    """Downloads harmonized Energy-Charts (Fraunhofer ISE / ENTSO-E) price, public_power, and cbpf for BE, NL, DE, FR."""
    ec_dir = out_dir / "cwe_energy_charts"
    ec_dir.mkdir(parents=True, exist_ok=True)

    zones = [("be", "BE"), ("nl", "NL"), ("de", "DE-LU"), ("fr", "FR")]

    for cc, bzn in zones:
        # 1. Day-ahead price
        try:
            url = f"https://api.energy-charts.info/price?bzn={bzn}&start={start_date}&end={end_date}"
            payload = json.loads(fetch_url(url).decode("utf-8"))
            lic = payload.get("license_info", "Energy-Charts / ENTSO-E")
            ts_list = payload.get("unix_seconds", [])
            prices = payload.get("price", [])
            target = ec_dir / f"ec_price_{bzn}_{start_date}_{end_date}.csv"
            with target.open("w", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                w.writerow(["timestamp_utc", "price_eur_mwh"])
                for ts, p in zip(ts_list, prices):
                    if p is not None:
                        w.writerow([datetime.fromtimestamp(ts, tz=timezone.utc).isoformat(), p])
            rows = count_csv_rows(target)
            print(f"[CWE/EC] Saved {rows:,} rows -> {target.name}")
            record_entry(manifest, source="Energy-Charts", dataset=f"price_{bzn}", path=target, status="ok", licence=lic, rows=rows)
        except Exception as e:
            print(f"[CWE/EC] WARN price {bzn}: {e}")
            record_entry(manifest, source="Energy-Charts", dataset=f"price_{bzn}", path=None, status="error", licence="Energy-Charts", note=str(e))
        time.sleep(0.3)

        # 2. Public power (generation by fuel + load + cross-border)
        try:
            url = f"https://api.energy-charts.info/public_power?country={cc}&start={start_date}&end={end_date}"
            payload = json.loads(fetch_url(url).decode("utf-8"))
            ts_list = payload.get("unix_seconds", [])
            ptypes = payload.get("production_types", [])
            cols = [pt["name"] for pt in ptypes]
            target = ec_dir / f"ec_public_power_{cc}_{start_date}_{end_date}.csv"
            with target.open("w", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                w.writerow(["timestamp_utc"] + cols)
                for i, ts in enumerate(ts_list):
                    iso = datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()
                    row = [pt["data"][i] if i < len(pt["data"]) else "" for pt in ptypes]
                    w.writerow([iso] + row)
            rows = count_csv_rows(target)
            print(f"[CWE/EC] Saved {rows:,} rows ({len(cols)} series) -> {target.name}")
            record_entry(manifest, source="Energy-Charts", dataset=f"public_power_{cc}", path=target, status="ok", licence="Energy-Charts / ENTSO-E", rows=rows)
        except Exception as e:
            print(f"[CWE/EC] WARN public_power {cc}: {e}")
            record_entry(manifest, source="Energy-Charts", dataset=f"public_power_{cc}", path=None, status="error", licence="Energy-Charts", note=str(e))
        time.sleep(0.3)

        # 3. Cross-border physical flows (cbpf)
        try:
            url = f"https://api.energy-charts.info/cbpf?country={cc}&start={start_date}&end={end_date}"
            payload = json.loads(fetch_url(url).decode("utf-8"))
            ts_list = payload.get("unix_seconds", [])
            countries = payload.get("countries", [])
            cols = [c["name"] for c in countries]
            target = ec_dir / f"ec_cbpf_{cc}_{start_date}_{end_date}.csv"
            with target.open("w", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                w.writerow(["timestamp_utc"] + cols)
                for i, ts in enumerate(ts_list):
                    iso = datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()
                    row = [c["data"][i] if i < len(c["data"]) else "" for c in countries]
                    w.writerow([iso] + row)
            rows = count_csv_rows(target)
            print(f"[CWE/EC] Saved {rows:,} rows ({len(cols)} borders) -> {target.name}")
            record_entry(manifest, source="Energy-Charts", dataset=f"cbpf_{cc}", path=target, status="ok", licence="Energy-Charts / ENTSO-E", rows=rows)
        except Exception as e:
            print(f"[CWE/EC] WARN cbpf {cc}: {e}")
            record_entry(manifest, source="Energy-Charts", dataset=f"cbpf_{cc}", path=None, status="error", licence="Energy-Charts", note=str(e))
        time.sleep(0.3)


def download_neso_and_elexon_uk(
    out_dir: Path, end_date: str, manifest: list[dict[str, Any]]
) -> None:
    """Downloads GB historic demand & interconnectors (incl. NEMO_FLOW to Belgium) + recent Elexon FUELINST."""
    uk_dir = out_dir / "uk_neso_elexon"
    uk_dir.mkdir(parents=True, exist_ok=True)

    # 1. NESO 2026 Historic Demand & Interconnectors CSV
    neso_url = "https://api.neso.energy/dataset/8f2fe0af-871c-488d-8bad-960426f24601/resource/8a4a771c-3929-4e56-93ad-cdf13219dea5/download/demanddataupdate_2026.csv"
    target = uk_dir / "neso_historic_demand_and_interconnectors_2026.csv"
    try:
        print(f"[UK/NESO] Downloading {target.name}")
        raw = fetch_url(neso_url, timeout=90)
        target.write_bytes(raw)
        rows = count_csv_rows(target)
        print(f"          saved {rows:,} rows ({len(raw):,} bytes)")
        record_entry(manifest, source="NESO Open Data", dataset="historic_demand_2026", path=target, status="ok", licence="NESO Open Data Licence", rows=rows)
    except Exception as e:
        print(f"[UK/NESO] WARN: {e}")
        record_entry(manifest, source="NESO Open Data", dataset="historic_demand_2026", path=None, status="error", licence="NESO Open Data Licence", note=str(e))

    # 2. Elexon BMRS FUELINST (last 7 days up to end_date)
    try:
        end_dt = date.fromisoformat(end_date)
        start_dt = end_dt - timedelta(days=6)
        url = (
            f"https://data.elexon.co.uk/bmrs/api/v1/datasets/FUELINST?"
            f"publishDateTimeFrom={start_dt.isoformat()}T00:00:00Z&"
            f"publishDateTimeTo={end_dt.isoformat()}T23:59:59Z&format=json"
        )
        print(f"[UK/Elexon] Downloading FUELINST {start_dt}..{end_dt}")
        payload = json.loads(fetch_url(url, timeout=90).decode("utf-8"))
        items = payload.get("data", [])
        target_elx = uk_dir / f"elexon_fuelinst_{start_dt}_{end_dt}.csv"
        with target_elx.open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["startTime", "settlementDate", "settlementPeriod", "fuelType", "generation_mw"])
            for it in items:
                w.writerow([it.get("startTime"), it.get("settlementDate"), it.get("settlementPeriod"), it.get("fuelType"), it.get("generation")])
        print(f"            saved {len(items):,} rows -> {target_elx.name}")
        record_entry(manifest, source="Elexon BMRS", dataset="fuelinst_7d", path=target_elx, status="ok", licence="Elexon BMRS Open Data", rows=len(items))
    except Exception as e:
        print(f"[UK/Elexon] WARN: {e}")
        record_entry(manifest, source="Elexon BMRS", dataset="fuelinst_7d", path=None, status="error", licence="Elexon BMRS Open Data", note=str(e))


def download_jao_congestion(
    out_dir: Path, end_date: str, days: int, manifest: list[dict[str, Any]]
) -> None:
    """Downloads JAO Core flow-based maxNetPos and shadowPrices for the last `days` days."""
    jao_dir = out_dir / "congestion_jao"
    jao_dir.mkdir(parents=True, exist_ok=True)
    lic = "JAO Core Flow-Based Publication Tool (public operational transparency)"

    end_dt = date.fromisoformat(end_date)
    start_dt = end_dt - timedelta(days=days - 1)

    max_net_rows: list[dict[str, Any]] = []
    shadow_rows: list[dict[str, Any]] = []

    print(f"[Core/JAO] Downloading {days} days ({start_dt}..{end_dt}) of maxNetPos & shadowPrices")
    cur = start_dt
    while cur <= end_dt:
        nxt = cur + timedelta(days=1)
        f_utc = f"{cur.isoformat()}T00:00:00Z"
        t_utc = f"{nxt.isoformat()}T00:00:00Z"
        try:
            b1 = fetch_url(f"https://publicationtool.jao.eu/core/api/data/maxNetPos?FromUtc={f_utc}&ToUtc={t_utc}", timeout=30)
            max_net_rows.extend(json.loads(b1.decode("utf-8")).get("data", []))
        except Exception as e:
            print(f"[Core/JAO] WARN maxNetPos {cur}: {e}")
        try:
            b2 = fetch_url(f"https://publicationtool.jao.eu/core/api/data/shadowPrices?FromUtc={f_utc}&ToUtc={t_utc}&Take=5000", timeout=30)
            shadow_rows.extend(json.loads(b2.decode("utf-8")).get("data", []))
        except Exception as e:
            print(f"[Core/JAO] WARN shadowPrices {cur}: {e}")
        cur = nxt
        time.sleep(0.15)

    # Save maxNetPos CSV
    if max_net_rows:
        target1 = jao_dir / f"jao_core_maxNetPos_{start_dt}_{end_dt}.csv"
        keys1 = sorted({k for r in max_net_rows for k in r.keys()})
        with target1.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=keys1)
            w.writeheader()
            w.writerows(max_net_rows)
        print(f"[Core/JAO] Saved {len(max_net_rows):,} rows -> {target1.name}")
        record_entry(manifest, source="JAO Core", dataset="maxNetPos", path=target1, status="ok", licence=lic, rows=len(max_net_rows))

    # Save shadowPrices CSV (all Core + filtered Elia view)
    if shadow_rows:
        target2 = jao_dir / f"jao_core_shadowPrices_{start_dt}_{end_dt}.csv"
        keys2 = sorted({k for r in shadow_rows for k in r.keys()})
        with target2.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=keys2)
            w.writeheader()
            w.writerows(shadow_rows)
        print(f"[Core/JAO] Saved {len(shadow_rows):,} rows -> {target2.name}")
        record_entry(manifest, source="JAO Core", dataset="shadowPrices", path=target2, status="ok", licence=lic, rows=len(shadow_rows))


def download_entsog_gas(
    out_dir: Path, start_date: str, end_date: str, manifest: list[dict[str, Any]]
) -> None:
    """Downloads Fluxys Belgium (BE-TSO-0001) daily physical gas flows (entry, exit, Zeebrugge LNG)."""
    gas_dir = out_dir / "gas_entsog"
    gas_dir.mkdir(parents=True, exist_ok=True)
    lic = "ENTSOG Transparency Platform (public operational data)"

    try:
        params = urlencode(
            {
                "operatorKey": "BE-TSO-0001",
                "indicator": "Physical Flow",
                "periodType": "day",
                "from": start_date,
                "to": end_date,
                "limit": -1,
            }
        )
        url = f"https://transparency.entsog.eu/api/v1/operationalData?{params}"
        print(f"[BE/ENTSOG] Downloading Fluxys BE daily physical gas flows ({start_date}..{end_date})")
        payload = json.loads(fetch_url(url, timeout=90).decode("utf-8"))
        rows_data = payload.get("operationalData") or payload.get("operationaldata") or []
        target = gas_dir / f"entsog_fluxys_be_physical_flow_{start_date}_{end_date}.csv"
        fields = [
            "periodFrom",
            "periodTo",
            "pointKey",
            "pointLabel",
            "directionKey",
            "value",
            "unit",
            "flowStatus",
            "lastUpdateDateTime",
        ]
        with target.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
            w.writeheader()
            w.writerows(rows_data)
        print(f"            saved {len(rows_data):,} rows -> {target.name}")
        record_entry(manifest, source="ENTSOG", dataset="fluxys_be_physical_flow", path=target, status="ok", licence=lic, rows=len(rows_data))
    except Exception as e:
        print(f"[BE/ENTSOG] WARN: {e}")
        record_entry(manifest, source="ENTSOG", dataset="fluxys_be_physical_flow", path=None, status="error", licence=lic, note=str(e))


def download_open_meteo_weather(
    out_dir: Path, start_date: str, end_date: str, manifest: list[dict[str, Any]]
) -> None:
    """Downloads hourly wind (100 m), solar radiation, temperature, and cloud cover for BE + neighbours."""
    wx_dir = out_dir / "weather_open_meteo"
    wx_dir.mkdir(parents=True, exist_ok=True)
    lic = "Open-Meteo Archive API (CC BY 4.0, non-commercial hackathon prototype)"

    # Archive API lags by ~1-2 days, cap end_date cleanly
    wx_end = min(date.fromisoformat(end_date), date.fromisoformat("2026-12-05")).isoformat()

    points = {
        "be_onshore_brussels": (50.85, 4.35),
        "be_offshore_north_sea": (51.60, 2.80),
        "nl_central": (52.10, 5.12),
        "de_north_wind": (53.55, 9.99),
        "fr_north": (49.89, 2.30),
        "gb_southeast": (51.51, 0.13),
    }

    for name, (lat, lon) in points.items():
        try:
            params = urlencode(
                {
                    "latitude": lat,
                    "longitude": lon,
                    "start_date": start_date,
                    "end_date": wx_end,
                    "hourly": "temperature_2m,wind_speed_100m,wind_direction_100m,shortwave_radiation,cloud_cover",
                    "timezone": "UTC",
                }
            )
            url = f"https://archive-api.open-meteo.com/v1/archive?{params}"
            payload = json.loads(fetch_url(url, timeout=60).decode("utf-8"))
            hourly = payload.get("hourly", {})
            times = hourly.get("time", [])
            vars_list = ["temperature_2m", "wind_speed_100m", "wind_direction_100m", "shortwave_radiation", "cloud_cover"]
            target = wx_dir / f"open_meteo_{name}_{start_date}_{wx_end}.csv"
            with target.open("w", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                w.writerow(["timestamp_utc"] + vars_list)
                for i, t in enumerate(times):
                    w.writerow([t] + [hourly.get(v, [None] * len(times))[i] for v in vars_list])
            print(f"[Weather/OM] Saved {len(times):,} rows -> {target.name}")
            record_entry(manifest, source="Open-Meteo", dataset=name, path=target, status="ok", licence=lic, rows=len(times))
        except Exception as e:
            print(f"[Weather/OM] WARN {name}: {e}")
            record_entry(manifest, source="Open-Meteo", dataset=name, path=None, status="error", licence=lic, note=str(e))
        time.sleep(0.25)


def _pick_lang(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, str):
        return val
    if isinstance(val, list):
        return "; ".join(_pick_lang(x) for x in val if x)
    if isinstance(val, dict):
        for lang in ("eng", "en", "fra", "fr", "nld", "nl", "deu", "de"):
            if lang in val:
                return _pick_lang(val[lang])
        for v in val.values():
            s = _pick_lang(v)
            if s:
                return s
    return str(val)


def download_ted_equipment_tenders(
    out_dir: Path, start_year: int, max_pages: int, manifest: list[dict[str, Any]]
) -> None:
    """Downloads EU TED v3 notices for HV cables, transformers, switchgear & power lines in BE/DE/NL/FR."""
    ted_dir = out_dir / "tenders_eu_ted"
    ted_dir.mkdir(parents=True, exist_ok=True)
    lic = "EU TED Open Data (Commission Decision 2011/833/EU)"

    query = (
        f"classification-cpv IN (31321000 31170000 31214000 45231400) "
        f"AND buyer-country IN (BEL DEU NLD FRA) "
        f"AND publication-date >= {start_year}0101"
    )
    fields = [
        "publication-number",
        "publication-date",
        "notice-type",
        "notice-title",
        "buyer-name",
        "buyer-country",
        "classification-cpv",
        "total-value",
        "total-value-cur",
    ]

    all_notices: list[dict[str, Any]] = []
    total_reported = 0
    try:
        for page in range(1, max_pages + 1):
            payload = json.dumps({"query": query, "fields": fields, "limit": 100, "page": page}).encode("utf-8")
            resp = json.loads(
                fetch_url(
                    "https://api.ted.europa.eu/v3/notices/search",
                    data=payload,
                    headers={"Content-Type": "application/json"},
                    timeout=60,
                ).decode("utf-8")
            )
            total_reported = resp.get("totalNoticeCount", total_reported)
            batch = resp.get("notices", [])
            if not batch:
                break
            all_notices.extend(batch)
            print(f"[EU/TED] Page {page}: fetched {len(batch)} notices (total so far {len(all_notices)}/{total_reported})")
            if len(all_notices) >= total_reported:
                break
            time.sleep(0.35)

        json_path = ted_dir / f"ted_grid_equipment_notices_{start_year}.json"
        json_path.write_text(json.dumps({"totalNoticeCount": total_reported, "notices": all_notices}, indent=2), encoding="utf-8")

        csv_path = ted_dir / f"ted_grid_equipment_notices_{start_year}.csv"
        with csv_path.open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(
                [
                    "publication_number",
                    "publication_date",
                    "notice_type",
                    "buyer_country",
                    "buyer_name",
                    "title",
                    "cpv_codes",
                    "total_value",
                    "currency",
                    "ted_url",
                ]
            )
            for n in all_notices:
                pub_no = n.get("publication-number", "")
                cpvs = n.get("classification-cpv") or []
                countries = n.get("buyer-country") or []
                w.writerow(
                    [
                        pub_no,
                        n.get("publication-date", ""),
                        n.get("notice-type", ""),
                        ";".join(countries) if isinstance(countries, list) else str(countries),
                        _pick_lang(n.get("buyer-name")),
                        _pick_lang(n.get("notice-title")),
                        ";".join(sorted(set(cpvs))) if isinstance(cpvs, list) else str(cpvs),
                        n.get("total-value", ""),
                        n.get("total-value-cur", ""),
                        f"https://ted.europa.eu/en/notice/-/detail/{pub_no}" if pub_no else "",
                    ]
                )
        print(f"[EU/TED] Saved {len(all_notices):,} notices -> {csv_path.name}")
        record_entry(manifest, source="EU TED v3", dataset=f"grid_equipment_tenders_{start_year}", path=csv_path, status="ok", licence=lic, rows=len(all_notices), note=f"totalNoticeCount={total_reported}")
    except Exception as e:
        print(f"[EU/TED] WARN: {e}")
        record_entry(manifest, source="EU TED v3", dataset=f"grid_equipment_tenders_{start_year}", path=None, status="error", licence=lic, note=str(e))


def download_netherlands_entsoe(
    out_dir: Path, start_date: str, end_date: str, manifest: list[dict[str, Any]]
) -> None:
    """Optional ENTSO-E XML fetch for NL + BE/NL/FR/DE outages if ENTSOE_API_TOKEN is set."""
    token = (os.environ.get("ENTSOE_API_TOKEN") or os.environ.get("ENTSOE_API_KEY") or "").strip()
    if not token:
        print("[NL/ENTSO-E] Skipping direct XML fetch (ENTSOE_API_TOKEN not set; NL is covered via Energy-Charts).")
        record_entry(
            manifest,
            source="ENTSO-E Transparency API",
            dataset="nl_xml_optional",
            path=None,
            status="skipped_no_token",
            licence="ENTSO-E Transparency Platform",
            note="Set ENTSOE_API_TOKEN to fetch direct XML & outages; NL prices/generation/cbpf are downloaded via Energy-Charts.",
        )
        return

    nl_dir = out_dir / "netherlands_entsoe_tennet"
    nl_dir.mkdir(parents=True, exist_ok=True)
    p_start = start_date.replace("-", "") + "0000"
    p_end = end_date.replace("-", "") + "2300"
    nl_eic = "10YNL----------L"
    be_eic = "10YBE----------2"

    queries = {
        "nl_actual_total_load": {"documentType": "A65", "processType": "A16", "outBiddingZone_Domain": nl_eic},
        "nl_actual_generation_per_type": {"documentType": "A75", "processType": "A16", "in_Domain": nl_eic},
        "physical_flow_NL_to_BE": {"documentType": "A11", "in_Domain": be_eic, "out_Domain": nl_eic},
        "physical_flow_BE_to_NL": {"documentType": "A11", "in_Domain": nl_eic, "out_Domain": be_eic},
    }

    for name, q in queries.items():
        params = urlencode({"securityToken": token, "periodStart": p_start, "periodEnd": p_end, **q})
        url = f"https://web-api.tp.entsoe.eu/api?{params}"
        target = nl_dir / f"{name}_{start_date}_{end_date}.xml"
        try:
            print(f"[NL/ENTSO-E] Downloading {name} -> {target.name}")
            target.write_bytes(fetch_url(url, timeout=90))
            record_entry(manifest, source="ENTSO-E Transparency API", dataset=name, path=target, status="ok", licence="ENTSO-E Transparency Platform")
        except Exception as e:
            print(f"[NL/ENTSO-E] WARN {name}: {e}")
            record_entry(manifest, source="ENTSO-E Transparency API", dataset=name, path=None, status="error", licence="ENTSO-E Transparency Platform", note=str(e))
        time.sleep(0.5)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Download real public grid, market, congestion, gas, weather & EU tender datasets for GRIDEYE."
    )
    parser.add_argument("--start", default="2026-09-01", help="Start date YYYY-MM-DD (default: 2026-09-01)")
    parser.add_argument("--end", default="2026-12-06", help="End date YYYY-MM-DD (default: 2026-12-06)")
    parser.add_argument("--out", default="./raw", help="Output directory (default: ./raw)")
    parser.add_argument("--smard-resolution", choices=["hour", "quarterhour"], default="hour", help="SMARD resolution (default: hour)")
    parser.add_argument("--jao-days", type=int, default=30, help="Days of JAO Core congestion data (default: 30)")
    parser.add_argument("--ted-year", type=int, default=2026, help="Start year for EU TED equipment tenders (default: 2026)")
    parser.add_argument("--ted-max-pages", type=int, default=10, help="Max 100-notice pages from TED API (default: 10)")
    args = parser.parse_args()

    out_dir = Path(args.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    # Prevent accidental commits of bulk downloaded datasets
    gi = out_dir / ".gitignore"
    if not gi.exists():
        gi.write_text("# Ignore bulk downloaded raw datasets\n*\n!.gitignore\n", encoding="utf-8")

    manifest: list[dict[str, Any]] = []
    started = datetime.now(timezone.utc).isoformat()

    download_elia_belgium(out_dir, args.start, args.end, manifest)
    download_rte_france(out_dir, args.start, args.end, manifest)
    download_smard_germany(out_dir, args.start, args.end, args.smard_resolution, manifest)
    download_energy_charts_cwe(out_dir, args.start, args.end, manifest)
    download_neso_and_elexon_uk(out_dir, args.end, manifest)
    download_jao_congestion(out_dir, args.end, args.jao_days, manifest)
    download_entsog_gas(out_dir, args.start, args.end, manifest)
    download_open_meteo_weather(out_dir, args.start, args.end, manifest)
    download_ted_equipment_tenders(out_dir, args.ted_year, args.ted_max_pages, manifest)
    download_netherlands_entsoe(out_dir, args.start, args.end, manifest)

    manifest_path = out_dir / "manifest.json"
    summary = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "started_at_utc": started,
        "window": {"start": args.start, "end": args.end},
        "counts": {
            "ok": sum(1 for m in manifest if m["status"] == "ok"),
            "skipped": sum(1 for m in manifest if m["status"].startswith("skipped")),
            "error": sum(1 for m in manifest if m["status"] == "error"),
        },
        "datasets": manifest,
    }
    manifest_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"\nDone. Manifest written to {manifest_path}")
    print(f"Summary: {summary['counts']}")


if __name__ == "__main__":
    main()
