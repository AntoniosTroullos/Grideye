"""Data-centre reference layer from OpenStreetMap (``osm-data-centres-v1``).

Data centres are large, fast-growing grid loads, so the infrastructure map shows where they are.
The source is OpenStreetMap (© OpenStreetMap contributors, ODbL 1.0), queried through the public
Overpass API over a box around Central-Western Europe (BE, NL, LU, DE, FR, GB and their borders). A
box with a tag filter answers in seconds; per-country area lookups took longer than a 60 s function. Each weekly snapshot is stored as one
``MarketIngestRun`` (``source = "osm-data-centres"``) whose ``detail`` holds the compact rows, so
the map reads the database and never waits for Overpass.

What the data does and does not say:

- A plain ``telecom=data_center`` or ``building=data_center`` tag means a mapper recorded an
  existing site; it is shown as *existing (mapped)*, not as verified operational.
- ``construction:*`` and ``planned:*`` lifecycle tags are shown as *under construction* / *planned*.
- OSM rarely carries power demand, so no MW figure is invented; only a mapped ``capacity`` /
  ``power`` tag in MW is passed through.

PeeringDB is deliberately not used: its acceptable-use policy forbids redistribution.
"""

from __future__ import annotations

import re
import time
from datetime import timedelta

import httpx
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from ..core.clock import utcnow
from ..core.models import MarketIngestRun
from ..core.settings import get_settings

VERSION = "osm-data-centres-v1"
SOURCE = "osm-data-centres"
#: south, west, north, east
BBOX = (41.3, -10.7, 61.0, 16.0)
EVERY = timedelta(days=7)
RETRY = timedelta(minutes=30)
ATTRIBUTION = "Data centres: © OpenStreetMap contributors (ODbL 1.0), via the Overpass API"
LICENSE = "ODbL 1.0"
#: Public Overpass instances, tried in order.
ENDPOINTS = ("https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter", "https://overpass.private.coffee/api/interpreter",
             "https://maps.mail.ru/osm/tools/overpass/api/interpreter")

#: Only the telecom family: ``building=data_center`` over a box this size scans the huge ``building`` key index and
#: made Overpass give up (HTML error page instead of JSON). OSM's wiki tags data centres with ``telecom=data_center``.
_KEYS = ("telecom", "construction:telecom", "planned:telecom", "proposed:telecom")


def query(bbox: tuple[float, float, float, float] = BBOX) -> str:
    """One Overpass request over the box: every lifecycle tag for data centres, with centres for ways and relations."""
    b = ",".join(str(x) for x in bbox)
    sel = "".join(f'nwr["{k}"="data_center"]({b});' for k in _KEYS)
    return f"[out:json][timeout:40];({sel});out center tags;"


def _status(tags: dict) -> str:
    if any(tags.get(k) == "data_center" for k in ("construction:telecom", "construction:building")) or tags.get("building") == "construction":
        return "construction"
    if any(tags.get(k) == "data_center" for k in ("planned:telecom", "proposed:telecom")):
        return "planned"
    return "existing"


def _mw(tags: dict) -> float | None:
    for k in ("power:capacity", "capacity:power", "power"):
        m = re.fullmatch(r"\s*([\d.]+)\s*MW\s*", str(tags.get(k) or ""), re.I)
        if m:
            return float(m.group(1))
    return None


def parse(body: dict) -> list[dict]:
    """Overpass JSON -> compact rows (deduplicated: a site mapped as both a node and a building keeps one row)."""
    rows, seen = [], set()
    for el in body.get("elements", []):
        tags = el.get("tags") or {}
        cc = (tags.get("addr:country") or "").upper()[:2] or None  # only when mapped; never guessed from position
        lat = el.get("lat", (el.get("center") or {}).get("lat"))
        lon = el.get("lon", (el.get("center") or {}).get("lon"))
        if lat is None or lon is None:
            continue
        osm_id = f"{el['type']}/{el['id']}"
        name = tags.get("name") or tags.get("operator") or tags.get("brand")
        # Same name within ~300 m is the same site mapped twice (e.g. a node inside the building outline).
        key = ((name or "").lower(), round(lat, 3), round(lon, 3))
        if osm_id in seen or (name and key in seen):
            continue
        seen.update({osm_id, key})
        rows.append({"id": f"osm:{osm_id}", "name": name, "operator": tags.get("operator"), "country": cc, "status": _status(tags), "mw": _mw(tags),
                     "lat": round(lat, 5), "lon": round(lon, 5), "url": f"https://www.openstreetmap.org/{osm_id}"})
    return rows


def _error_text(text: str) -> str:
    """The useful part of an Overpass answer that is not JSON: its error/remark lines, else the start of the text."""
    plain = re.sub(r"<[^>]+>", " ", text)
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in plain.splitlines()]
    errs = [ln for ln in lines if re.search(r"error|remark|timed out|out of memory|rate", ln, re.I)]
    return " | ".join(errs)[:240] if errs else re.sub(r"\s+", " ", plain).strip()[:160]


def fetch(budget: float = 50, endpoints: tuple[str, ...] = ENDPOINTS, timeout: float | None = None) -> dict:
    """POST the query to each Overpass instance in turn within one shared time budget (the function stops at 60 s).

    An instance is skipped when less than 5 s is left. A JSON reply with a ``remark`` (Overpass's error) and no
    elements counts as a failure. The error names what every instance answered.
    """
    end = time.monotonic() + (timeout if timeout is not None else budget)
    tried: list[str] = []
    headers = {"User-Agent": get_settings().ingestion_user_agent, "Accept": "application/json"}
    with httpx.Client(headers=headers, follow_redirects=True) as c:
        for url in endpoints:
            host = url.split("/")[2]
            left = end - time.monotonic()
            if left < 5:
                tried.append(f"{host}: skipped (time budget)")
                continue
            try:
                r = c.post(url, data={"data": query()}, timeout=left)
            except Exception as e:
                tried.append(f"{host}: {type(e).__name__}")
                continue
            if r.status_code == 200:
                try:
                    body = r.json()
                except ValueError:
                    body = None
                if isinstance(body, dict) and (body.get("elements") or not body.get("remark")):
                    return body
                if isinstance(body, dict):
                    tried.append(f"{host}: Overpass remark: {str(body.get('remark'))[:120]}")
                    continue
            snippet = _error_text(r.text)
            tried.append(f"{host}: HTTP {r.status_code} {r.headers.get('content-type', '')} {snippet}")
    raise RuntimeError("; ".join(tried) or "no Overpass endpoint")

def last_run(db: Session, ok_only: bool = False) -> MarketIngestRun | None:
    q = select(MarketIngestRun).where(MarketIngestRun.source == SOURCE)
    if ok_only:
        q = q.where(MarketIngestRun.status == "success")
    return db.scalars(q.order_by(desc(MarketIngestRun.id)).limit(1)).first()


def due(db: Session) -> bool:
    last = last_run(db)
    if not last or not last.started_at:
        return True
    return utcnow() - last.started_at >= (EVERY if last.status == "success" else RETRY) - timedelta(minutes=5)


def refresh(db: Session, fetcher=fetch) -> MarketIngestRun:
    """Take a new snapshot. A failure is recorded and the previous successful snapshot stays in use."""
    r = MarketIngestRun(source=SOURCE)
    db.add(r)
    db.flush()
    try:
        rows = parse(fetcher())
        if not rows:
            raise ValueError("Overpass returned no data centres")
        r.detail, r.points, r.status = rows, len(rows), "success"
    except Exception as e:  # recorded, never fatal to the refresh
        r.status, r.error, r.detail = "failed", f"{type(e).__name__}: {e}"[:300], []
    r.finished_at = utcnow()
    db.commit()
    return r


def layer(db: Session, countries: set[str] | None = None) -> dict:
    """The latest successful snapshot as a GeoJSON FeatureCollection with its source and licence.

    ``countries`` filters on the mapped ``addr:country`` only. While no snapshot exists, a short curated list of
    well-known Belgian data centres (``large_sites``) is returned instead, marked as such, so the layer is never empty.
    """
    from . import large_sites

    snap = last_run(db, ok_only=True)
    rows = [r for r in (snap.detail if snap else []) if not countries or r.get("country") in countries]
    feats = [{"type": "Feature", "geometry": {"type": "Point", "coordinates": [r["lon"], r["lat"]]},
              "properties": {k: r.get(k) for k in ("id", "name", "operator", "country", "status", "mw", "url")} | {"data_origin": "public_reference", "source": "OpenStreetMap"}}
             for r in rows]
    fallback = snap is None
    if fallback:
        feats = [f for f in large_sites.data_centre_fallback() if not countries or f["properties"]["country"] in countries]
    return {"type": "FeatureCollection", "features": feats, "version": VERSION, "available": snap is not None, "fallback": fallback,
            "as_of": snap.finished_at.isoformat() if snap and snap.finished_at else large_sites.AS_OF,
            "source": {"label": "OpenStreetMap", "url": "https://www.openstreetmap.org/copyright", "license": LICENSE, "attribution": ATTRIBUTION},
            "definition": "Sites tagged as data centres in OpenStreetMap (telecom=data_center, with construction/planned prefixes). 'Existing' means mapped "
                          "as existing, not verified operational. Coverage depends on volunteer mapping and is incomplete; MW only where mapped.",
            "note": "No OpenStreetMap snapshot yet: showing a short curated list of well-known Belgian data centres (approximate locations) until the weekly refresh runs."
                    if fallback else None}


def main(argv: list[str] | None = None) -> int:
    """Take the snapshot from outside Vercel (GitHub Actions): Overpass refuses or errors for Vercel's shared IPs.

    ``--if-due`` skips the run while the last snapshot is fresh. Exit code 1 when the snapshot failed.
    """
    import argparse

    from ..core.db import get_sessionmaker

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--if-due", action="store_true")
    ap.add_argument("--budget", type=float, default=240)
    args = ap.parse_args(argv)
    with get_sessionmaker()() as db:
        if args.if_due and not due(db):
            print("Snapshot is fresh; nothing to do.")
            return 0
        r = refresh(db, fetcher=lambda: fetch(budget=args.budget))
        print(f"{SOURCE}: {r.status}, {r.points} sites" + (f" ({r.error})" if r.error else ""))
        return 0 if r.status == "success" else 1


if __name__ == "__main__":
    raise SystemExit(main())
