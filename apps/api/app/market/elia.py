"""Elia Open Data (opendata.elia.be, an Opendatasoft portal): catalog discovery.

The portal's dataset ids, field names and licence are read from its own catalog at run time
and recorded verbatim on an ingest run (``source = "elia-catalog"``), because they could not be
verified from the build environment. Series ingestion is built on what this records.
"""

from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor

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


def fetch_catalog(max_samples: int = 16) -> list[dict]:
    out: list[dict] = []
    with _client() as c:
        offset = 0
        while True:
            r = c.get(f"{BASE_URL}/catalog/datasets", params={"limit": 100, "offset": offset})
            r.raise_for_status()
            body = r.json()
            out += [summarize_dataset(d) for d in body.get("results") or []]
            offset += 100
            if offset >= int(body.get("total_count") or 0) or offset > 1000:
                break
    wanted = [d for d in out if d["title"] and INTEREST.search(d["title"])][:max_samples]

    def sample(d: dict) -> None:
        dt = next((f["name"] for f in d["fields"] if f["type"] == "datetime"), None)
        params = {"limit": 3, **({"order_by": f"{dt} desc"} if dt else {})}
        try:
            with _client() as c:
                r = c.get(f"{BASE_URL}/catalog/datasets/{d['id']}/records", params=params)
                r.raise_for_status()
                d["sample"] = r.json().get("results")
        except Exception as e:  # recorded, not fatal
            d["sample_error"] = f"{type(e).__name__}: {e}"[:200]

    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(sample, wanted))
    return out
