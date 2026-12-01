"""Power-plant reference layer (WRI Global Power Plant Database, CC BY 4.0, data to 2021).

Rebuilt with ``scripts/build_power_plants.py``. Owners are matched to the tenant's companies
by name or alias at read time, so the same file serves every organization.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

from ..core.models import Company

PATH = Path(__file__).parent / "power_plants.json"


@lru_cache(maxsize=1)
def dataset() -> dict:
    return json.loads(PATH.read_text())


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", s.lower().replace("ø", "o").replace("é", "e")).strip()


def owner_matcher(companies: list[Company]):
    """Return f(owner) -> company id, matching whole-word names/aliases of 3+ characters."""
    patterns = []
    for c in companies:
        for name in [c.name, *(c.aliases or [])]:
            n = _norm(name)
            if len(n) >= 3:
                patterns.append((re.compile(rf"\b{re.escape(n)}\b"), c.id, len(n)))
    patterns.sort(key=lambda t: -t[2])  # longest name wins

    def match(owner: str | None) -> int | None:
        if not owner:
            return None
        o = _norm(owner)
        for rx, cid, _ in patterns:
            if rx.search(o):
                return cid
        return None

    return match


def plants(companies: list[Company], countries: set[str] | None = None, fuels: set[str] | None = None, min_mw: float = 0) -> dict:
    d = dataset()
    match = owner_matcher(companies)
    names = {c.id: c.name for c in companies}
    feats = []
    for p in d["plants"]:
        if countries and p["country"] not in countries:
            continue
        if fuels and p["fuel"].lower() not in fuels:
            continue
        if p["capacity_mw"] < min_mw:
            continue
        cid = match(p["owner"])
        feats.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [p["lon"], p["lat"]]},
                      "properties": {**{k: p[k] for k in ("id", "name", "country", "capacity_mw", "fuel", "owner", "commissioning_year")},
                                     "company_id": cid, "company": names.get(cid), "data_origin": "public_reference"}})
    return {"type": "FeatureCollection", "features": feats, "dataset": d["dataset"], "license": d["license"], "attribution": d["attribution"], "as_of": d["as_of"]}
