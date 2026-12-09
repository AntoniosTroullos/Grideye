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
RETRY = timedelta(hours=6)
ATTRIBUTION = "Data centres: © OpenStreetMap contributors (ODbL 1.0), via the Overpass API"
LICENSE = "ODbL 1.0"
#: Public Overpass instances, tried in order.
ENDPOINTS = (
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
)

_KEYS = ("telecom", "building", "construction:telecom", "construction:building", "planned:telecom", "proposed:telecom")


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


def _reply(url: str, r: httpx.Response) -> dict:
    """Overpass answers busy/limit errors as HTML, sometimes with status 200: say what came back instead of a bare JSON error."""
    host = httpx.URL(url).host
    ctype = r.headers.get("content-type", "")
    if r.status_code != 200 or "json" not in ctype:
        snippet = re.sub(r"<[^>]+>|\s+", " ", r.text[:400]).strip()[:120]
        raise RuntimeError(f"{host}: HTTP {r.status_code} {ctype or 'no content-type'}: {snippet}")
    body = r.json()
    if not body.get("elements") and body.get("remark"):
        raise RuntimeError(f"{host}: {body['remark'][:120]}")
    return body


def fetch(budget: float = 50, endpoints: tuple[str, ...] = ENDPOINTS) -> dict:
    """Try each public instance in turn within ``budget`` seconds (the Vercel function stops at 60 s)."""
    errors: list[str] = []
    end = time.monotonic() + budget
    with httpx.Client(headers={"User-Agent": get_settings().ingestion_user_agent, "Accept": "application/json"},
                      follow_redirects=True) as c:
        for url in endpoints:
            left = end - time.monotonic()
            if left < 5:
                errors.append(f"{httpx.URL(url).host}: skipped, out of time")
                break
            try:
                return _reply(url, c.post(url, data={"data": query()}, timeout=left))
            except Exception as e:  # try the next instance, keep every reason
                errors.append(str(e) if isinstance(e, RuntimeError) else f"{httpx.URL(url).host}: {type(e).__name__}: {e}")
    raise RuntimeError(" | ".join(errors) or "no Overpass endpoint")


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
        r.status, r.error, r.detail = "failed", f"{type(e).__name__}: {e}"[:1000], []
    r.finished_at = utcnow()
    db.commit()
    return r


def layer(db: Session, countries: set[str] | None = None) -> dict:
    """``countries`` filters on the mapped ``addr:country`` only, so sites without it drop out of a filtered view."""
    """The latest successful snapshot as a GeoJSON FeatureCollection with its source and licence."""
    snap = last_run(db, ok_only=True)
    rows = [r for r in (snap.detail if snap else []) if not countries or r.get("country") in countries]
    feats = [{"type": "Feature", "geometry": {"type": "Point", "coordinates": [r["lon"], r["lat"]]},
              "properties": {k: r.get(k) for k in ("id", "name", "operator", "country", "status", "mw", "url")} | {"data_origin": "public_reference", "source": "OpenStreetMap"}}
             for r in rows]
    return {"type": "FeatureCollection", "features": feats, "version": VERSION, "available": snap is not None,
            "as_of": snap.finished_at.isoformat() if snap and snap.finished_at else None,
            "source": {"label": "OpenStreetMap", "url": "https://www.openstreetmap.org/copyright", "license": LICENSE, "attribution": ATTRIBUTION},
            "definition": "Sites tagged as data centres in OpenStreetMap (telecom=data_center or building=data_center, with lifecycle prefixes). 'Existing' means mapped "
                          "as existing, not verified operational. Coverage depends on volunteer mapping and is incomplete; MW only where mapped.",
            "note": None if snap else "No snapshot yet: the weekly refresh fetches it from OpenStreetMap on its next run."}
