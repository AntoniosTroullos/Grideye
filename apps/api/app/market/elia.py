"""Elia Open Data (opendata.elia.be, an Opendatasoft portal): catalog discovery.

The portal's dataset ids, field names and licence are read from its own catalog at run time
and recorded verbatim on an ingest run (``source = "elia-catalog"``), because they could not be
verified from the build environment. Series ingestion is built on what this records.
"""

from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

import httpx

from ..core.settings import get_settings

BASE_URL = "https://opendata.elia.be/api/explore/v2.1"
SOURCE = "elia-catalog"
ATTRIBUTION = "Elia Open Data (opendata.elia.be)"
#: Titles worth a sample record: Belgian load, wind, solar, imbalance and cross-border data.
INTEREST = re.compile(r"load|wind|photovoltaic|solar|imbalance|cross-border|physical flow|generation|production|co2|carbon", re.I)


def _client() -> httpx.Client:
    return httpx.Client(timeout=30, headers={"User-Agent": get_settings().ingestion_user_agent})


def summarize_dataset(d: dict) -> dict:
    metas = (d.get("metas") or {}).get("default") or {}
    return {
        "id": d.get("dataset_id"), "title": metas.get("title"), "license": metas.get("license"), "license_url": metas.get("license_url"),
        "modified": metas.get("modified"), "records": metas.get("records_count"), "publisher": metas.get("publisher"),
        "fields": [{"name": f.get("name"), "type": f.get("type"), "label": f.get("label")} for f in d.get("fields") or []],
    }


def fetch_catalog(max_samples: int = 16, base_url: str = BASE_URL, interest: re.Pattern = INTEREST) -> list[dict]:
    """Any Opendatasoft portal's catalog (Elia by default; Fluvius uses the same software)."""
    out: list[dict] = []
    with _client() as c:
        offset = 0
        while True:
            r = c.get(f"{base_url}/catalog/datasets", params={"limit": 100, "offset": offset})
            r.raise_for_status()
            body = r.json()
            out += [summarize_dataset(d) for d in body.get("results") or []]
            offset += 100
            if offset >= int(body.get("total_count") or 0) or offset > 1000:
                break
    wanted = [d for d in out if d["title"] and interest.search(d["title"])][:max_samples]

    def sample(d: dict) -> None:
        dt = next((f["name"] for f in d["fields"] if f["type"] == "datetime"), None)
        params = {"limit": 3, **({"order_by": f"{dt} desc"} if dt else {})}
        try:
            with _client() as c:
                r = c.get(f"{base_url}/catalog/datasets/{d['id']}/records", params=params)
                r.raise_for_status()
                d["sample"] = r.json().get("results")
        except Exception as e:  # recorded, not fatal
            d["sample_error"] = f"{type(e).__name__}: {e}"[:200]

    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(sample, wanted))
    return out


# --- Series ingestion (dataset ids and field names as recorded from the live catalog on 2026-12-02) ---

#: Fluvius (Flemish DSO) open data: same Opendatasoft software. Catalog recorded first; series follow from it.
FLUVIUS_URL = "https://opendata.fluvius.be/api/explore/v2.1"
FLUVIUS_SOURCE = "fluvius-catalog"
FLUVIUS_INTEREST = re.compile(r"congest|capaciteit|capacit|aansluit|flexib|wachtrij|piek", re.I)

SERIES_SOURCE = "elia-open-data"
SERIES_ATTRIBUTION = "Elia Open Data (opendata.elia.be)"
LICENSE_NOTE = "Elia Open Data Licence (https://opendata.elia.be/pages/licence), as stated in each dataset's metadata"

#: (dataset id, topic, dimension to collapse or None, {upstream field: (series suffix, label, unit)})
DATASETS = [
    ("ods002", "load", None, {"measured": ("load.measured", "Total load, measured (Elia)", "MW"),
                              "mostrecentforecast": ("load.forecast", "Total load, most recent forecast (Elia)", "MW"),
                              "dayaheadforecast": ("load.dayahead", "Total load, day-ahead forecast (Elia)", "MW")}),
    ("ods086", "wind", "region", {"realtime": ("wind.measured", "Wind output, measured (Elia)", "MW"),
                                  "mostrecentforecast": ("wind.forecast", "Wind output, most recent forecast (Elia)", "MW"),
                                  "dayaheadforecast": ("wind.dayahead", "Wind output, day-ahead forecast (Elia)", "MW"),
                                  "monitoredcapacity": ("wind.capacity", "Monitored wind capacity (Elia)", "MW")}),
    ("ods210", "solar", "region", {"measured": ("solar.measured", "Solar PV output, estimated (Elia)", "MW"),
                                   "mostrecentforecast": ("solar.forecast", "Solar PV, most recent forecast (Elia)", "MW"),
                                   "dayaheadforecast": ("solar.dayahead", "Solar PV, day-ahead forecast (Elia)", "MW"),
                                   "monitoredcapacity": ("solar.capacity", "Monitored PV capacity (Elia)", "MW")}),
    ("ods134", "imbalance", None, {"imbalanceprice": ("imbalance.price", "Imbalance price (Elia)", "EUR/MWh"),
                                   "systemimbalance": ("imbalance.volume", "System imbalance (Elia)", "MW")}),
    ("ods162", "imbalance", None, {"imbalanceprice": ("imbalance.price", "Imbalance price (Elia)", "EUR/MWh"),
                                   "systemimbalance": ("imbalance.volume", "System imbalance (Elia)", "MW")}),
    ("ods192", "co2", None, {"production": ("co2.production", "Production-based CO2 intensity (Elia)", "gCO2eq/kWh"),
                             "consumption": ("co2.consumption", "Consumption-based CO2 intensity (Elia)", "gCO2eq/kWh")}),
]


def fetch_dataset(dataset: str, dim: str | None, fields: list[str], start, end=None) -> list[dict]:
    """Quarter-hour (or hourly) totals per timestamp via the export endpoint, aggregated server-side."""
    dims = [dim, "gridconnectiontype"] if dim else []
    select = ", ".join(["datetime", *(f"sum({f}) as {f}" for f in fields), *dims])
    params = {"select": select, "group_by": ", ".join(["datetime", *dims]), "order_by": "datetime",
              "where": f"datetime >= date'{start:%Y-%m-%d}'"}  # forecasts beyond ``end`` are kept on purpose
    with _client() as c:
        r = c.get(f"{BASE_URL}/catalog/datasets/{dataset}/exports/json", params=params)
        r.raise_for_status()
        return r.json()


TOP_REGIONS = {"flanders", "wallonia", "brussels", "federal"}
TOTAL_CONNECTIONS = {"all", "total", "elia + dso", "elia+dso"}
OBSERVED_FIELDS = {"measured", "realtime", "imbalanceprice", "systemimbalance", "production", "consumption"}


def parse_dataset(dataset: str, dim: str | None, mapping: dict, rows: list[dict], now: datetime | None = None):
    """Hourly means per field. A regional dataset uses its 'Belgium' total rows when present, else the sum of regions."""
    from collections import defaultdict

    from .energy_charts import Parsed, Point, SeriesDef

    levels: list[str] = []
    if dim:
        # Regional datasets mix levels (Belgium total, regions, provinces; and a total next to Elia/DSO
        # connection types): summing all of them double counts, so keep one level of each.
        name = lambda r: str(r.get(dim) or "").strip().lower()  # noqa: E731
        conn = lambda r: str(r.get("gridconnectiontype") or "").strip().lower()  # noqa: E731
        levels = sorted({f"{r.get(dim)}/{r.get('gridconnectiontype')}" for r in rows})
        totals = [r for r in rows if name(r) == "belgium"]
        top = [r for r in rows if name(r) in TOP_REGIONS]
        rows = totals or top or rows
        all_conn = [r for r in rows if conn(r) in TOTAL_CONNECTIONS]
        rows = all_conn or rows
    cutoff = now or datetime.now(UTC)
    per_ts: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    seen: dict[str, set] = defaultdict(set)
    for r in rows:
        ts = r.get("datetime")
        if not ts:
            continue
        future = datetime.fromisoformat(ts.replace("Z", "+00:00")) > cutoff
        for f in mapping:
            v = r.get(f)
            # The export sums an empty measurement to 0 for future timestamps: observed fields stop at "now".
            # A measured total load of exactly 0 is a gap the export filled with 0, not a measurement (seen live 2026-12-03).
            if v is not None and not (future and f in OBSERVED_FIELDS) and not (f == "measured" and dataset == "ods002" and float(v) == 0):
                per_ts[ts][f] += float(v)
                seen[ts].add(f)
    defs = {f: SeriesDef(f"be.elia.{suffix}", "BE", f"{dataset}:{f}", label, "tso", suffix, unit, SERIES_SOURCE, SERIES_ATTRIBUTION)
            for f, (suffix, label, unit) in mapping.items()}
    hourly: dict[tuple[str, datetime], list[float]] = defaultdict(list)
    for ts, vals in per_ts.items():
        t = datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(UTC)
        for f, v in vals.items():
            if f in seen[ts]:
                hourly[(f, t.replace(minute=0, second=0, microsecond=0))].append(v)
    points = [Point(defs[f], h, sum(vs) / len(vs), 60) for (f, h), vs in sorted(hourly.items(), key=lambda kv: (kv[0][0], kv[0][1]))]
    # The region/connection levels seen are reported on the ingest run so the choice above can be checked.
    return Parsed(points, list(defs.values()), [f"levels: {', '.join(levels)[:600]}"] if levels else [], license_note=LICENSE_NOTE)
