"""Land constraints at a point: Natura 2000 and CORINE land cover (``land-v1``).

The same two layers PyPSA-Eur uses for land eligibility. Looked up live from the European Environment Agency's public
map services, so nothing large is bundled with the API:

* Natura 2000 (EEA, Natura 2000 end-2024 release, CC BY 4.0): is the point inside a site, which one, and how far is
  the nearest site within 10 km.
* CORINE Land Cover 2018 (Copernicus Land Monitoring Service, free and open with attribution): land-cover class.

When EEA cannot be reached, the answer says ``status: "unavailable"`` and ``inside: None``: it never guesses.
Results are cached per ~100 m cell for a day.
"""

from __future__ import annotations

import math
import time

import httpx

from ..core.settings import get_settings

VERSION = "land-v1"
NATURA_SERVICE = "https://bio.discomap.eea.europa.eu/arcgis/rest/services/ProtectedSites/Natura2000Sites/MapServer"
CORINE_SERVICE = "https://image.discomap.eea.europa.eu/arcgis/rest/services/Corine/CLC2018_WM/MapServer"
NATURA_SOURCE = {"name": "Natura 2000 (EEA)", "url": "https://www.eea.europa.eu/en/datahub/datahubitem-view/6fc8ad2d-195d-40f4-bdec-576e7d1268e4",
                 "licence": "CC BY 4.0, (c) European Environment Agency"}
CORINE_SOURCE = {"name": "CORINE Land Cover 2018 (Copernicus Land Monitoring Service)", "url": "https://land.copernicus.eu/en/products/corine-land-cover/clc2018",
                 "licence": "Copernicus full, free and open data policy; attribution required"}
NEAR_KM = 10.0
TTL = 24 * 3600

#: CORINE level-3 nomenclature (44 classes).
CLC = {
    "111": "Continuous urban fabric", "112": "Discontinuous urban fabric", "121": "Industrial or commercial units", "122": "Road and rail networks",
    "123": "Port areas", "124": "Airports", "131": "Mineral extraction sites", "132": "Dump sites", "133": "Construction sites", "141": "Green urban areas",
    "142": "Sport and leisure facilities", "211": "Non-irrigated arable land", "212": "Permanently irrigated land", "213": "Rice fields", "221": "Vineyards",
    "222": "Fruit trees and berry plantations", "223": "Olive groves", "231": "Pastures", "241": "Annual crops with permanent crops", "242": "Complex cultivation patterns",
    "243": "Agriculture with significant natural vegetation", "244": "Agro-forestry areas", "311": "Broad-leaved forest", "312": "Coniferous forest", "313": "Mixed forest",
    "321": "Natural grasslands", "322": "Moors and heathland", "323": "Sclerophyllous vegetation", "324": "Transitional woodland-shrub", "331": "Beaches, dunes, sands",
    "332": "Bare rocks", "333": "Sparsely vegetated areas", "334": "Burnt areas", "335": "Glaciers and perpetual snow", "411": "Inland marshes", "412": "Peat bogs",
    "421": "Salt marshes", "422": "Salines", "423": "Intertidal flats", "511": "Water courses", "512": "Water bodies", "521": "Coastal lagoons", "522": "Estuaries", "523": "Sea and ocean",
}
#: Land-cover groups that make a site hard to build on for a large load or a substation (screening rule, not a legal test).
HARD = {"311", "312", "313", "321", "322", "331", "411", "412", "421", "423", "511", "512", "521", "522", "523"}

_cache: dict[tuple, tuple[float, dict]] = {}


def _client() -> httpx.Client:
    return httpx.Client(timeout=8, headers={"User-Agent": get_settings().ingestion_user_agent}, follow_redirects=True)


def _cached(key: tuple, fn):
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < TTL:
        return hit[1]
    val = fn()
    if val.get("status") == "ok":
        _cache[key] = (time.time(), val)
    return val


def _km(lat1, lon1, lat2, lon2) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def _seg_km(lat, lon, a, b) -> float:
    """Distance from a point to segment a-b (lon, lat pairs), on a local equirectangular projection (fine below ~50 km)."""
    kx = 111.32 * math.cos(math.radians(lat))
    ky = 110.57
    ax, ay = (a[0] - lon) * kx, (a[1] - lat) * ky
    bx, by = (b[0] - lon) * kx, (b[1] - lat) * ky
    dx, dy = bx - ax, by - ay
    t = 0.0 if dx == dy == 0 else max(0.0, min(1.0, -(ax * dx + ay * dy) / (dx * dx + dy * dy)))
    return math.hypot(ax + t * dx, ay + t * dy)


def _inside(lat, lon, rings: list) -> bool:
    """Even-odd rule over all rings (holes included)."""
    c = False
    for ring in rings:
        for i in range(len(ring)):
            x1, y1 = ring[i - 1][:2]
            x2, y2 = ring[i][:2]
            if (y1 > lat) != (y2 > lat) and lon < (x2 - x1) * (lat - y1) / (y2 - y1) + x1:
                c = not c
    return c


def _attr(attrs: dict, *needles: str):
    for k, v in attrs.items():
        if any(n in k.upper() for n in needles):
            return v
    return None


def nearest_site(lat: float, lon: float, features: list[dict]) -> dict:
    """Pure geometry part (tested offline): features with esri ``geometry.rings`` (lon, lat) and ``attributes``."""
    best = None
    for f in features:
        rings = (f.get("geometry") or {}).get("rings") or []
        if not rings:
            continue
        attrs = f.get("attributes") or {}
        if _inside(lat, lon, rings):
            d = 0.0
        else:
            d = min(_seg_km(lat, lon, r[i - 1], r[i]) for r in rings for i in range(1, len(r)))
        if best is None or d < best[0]:
            best = (d, attrs)
    if best is None:
        return {"inside": False, "site_name": None, "site_code": None, "site_type": None, "distance_km": None}
    d, attrs = best
    return {"inside": d == 0.0, "site_name": _attr(attrs, "SITENAME", "NAME"), "site_code": _attr(attrs, "SITECODE", "CODE"),
            "site_type": _attr(attrs, "SITETYPE", "TYPE"), "distance_km": round(d, 2)}


def _natura_layers(c: httpx.Client) -> list[int]:
    meta = c.get(NATURA_SERVICE, params={"f": "json"}).json()
    layers = [ly for ly in meta.get("layers") or [] if not ly.get("subLayerIds")]
    named = [ly["id"] for ly in layers if "natura" in (ly.get("name") or "").lower() or "site" in (ly.get("name") or "").lower()]
    return named or [ly["id"] for ly in layers][:3]


def natura(lat: float, lon: float) -> dict:
    """Is (lat, lon) inside a Natura 2000 site; else the nearest site within 10 km. ``inside`` is None when unknown."""
    def run():
        base = {"version": VERSION, "lat": lat, "lon": lon, "search_km": NEAR_KM, "source": NATURA_SOURCE, "data_origin": "public_reference"}
        try:
            with _client() as c:
                feats = []
                for layer in _natura_layers(c):
                    r = c.get(f"{NATURA_SERVICE}/{layer}/query", params={
                        "geometry": f"{lon},{lat}", "geometryType": "esriGeometryPoint", "inSR": 4326, "spatialRel": "esriSpatialRelIntersects",
                        "distance": NEAR_KM * 1000, "units": "esriSRUnit_Meter", "outFields": "*", "returnGeometry": "true", "outSR": 4326,
                        "maxAllowableOffset": 0.0005, "resultRecordCount": 25, "f": "json"})
                    body = r.json()
                    if "error" in body:
                        continue
                    feats += body.get("features") or []
            return base | {"status": "ok"} | nearest_site(lat, lon, feats)
        except (httpx.HTTPError, ValueError, KeyError) as e:
            return base | {"status": "unavailable", "inside": None, "site_name": None, "site_code": None, "distance_km": None, "error": type(e).__name__}
    return _cached(("natura", round(lat, 3), round(lon, 3)), run)


def land_cover(lat: float, lon: float) -> dict:
    """CORINE 2018 class at the point (identify on the EEA map service)."""
    def run():
        base = {"version": VERSION, "lat": lat, "lon": lon, "source": CORINE_SOURCE, "data_origin": "public_reference"}
        d = 0.001
        try:
            with _client() as c:
                body = c.get(f"{CORINE_SERVICE}/identify", params={
                    "geometry": f"{lon},{lat}", "geometryType": "esriGeometryPoint", "sr": 4326, "layers": "all", "tolerance": 1,
                    "mapExtent": f"{lon - d},{lat - d},{lon + d},{lat + d}", "imageDisplay": "100,100,96", "returnGeometry": "false", "f": "json"}).json()
            for res in body.get("results") or []:
                attrs = res.get("attributes") or {}
                code = None
                for k, v in attrs.items():
                    s = str(v).strip()
                    if ("CODE" in k.upper() or "VALUE" in k.upper()) and s[:3] in CLC:
                        code = s[:3]
                        break
                if code:
                    return base | {"status": "ok", "code": code, "label": CLC[code], "hard_to_build": code in HARD}
            return base | {"status": "ok", "code": None, "label": None, "hard_to_build": None}
        except (httpx.HTTPError, ValueError, KeyError) as e:
            return base | {"status": "unavailable", "code": None, "label": None, "hard_to_build": None, "error": type(e).__name__}
    return _cached(("clc", round(lat, 3), round(lon, 3)), run)


def check_site(lat: float, lon: float) -> dict:
    """Both layers plus a plain-language flag for a scenario card."""
    n, lc = natura(lat, lon), land_cover(lat, lon)
    if n["inside"] is None:
        flag = "Natura 2000 status unknown (EEA service unreachable)."
    elif n["inside"]:
        flag = f"Inside Natura 2000 site {n['site_name']} ({n['site_code']}): a new connection here would need an appropriate assessment and is likely to be refused or delayed."
    elif n["distance_km"] is not None:
        flag = f"Outside Natura 2000; nearest site {n['site_name']} is {n['distance_km']} km away."
    else:
        flag = f"No Natura 2000 site within {NEAR_KM:g} km."
    return {"version": VERSION, "natura2000": n, "land_cover": lc, "flag": flag,
            "note": "Screening only, not a legal assessment: national and regional rules (Flemish and Walloon permits) also apply."}
