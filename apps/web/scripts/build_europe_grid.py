"""Extend the static grid layers of the map from Central Europe to all of Europe (``grid-layers-v4``).

``public/grid/*.geojson`` holds the Central Europe layers made from the PyPSA-Eur OpenStreetMap network
(grid-osm-v1) and powerplantmatching (fleet-ppm-v1). This script keeps those features and adds:

* the 220-750 kV grid of the rest of Europe, and the 220 kV grid of France, Poland, Czechia, Austria, Switzerland and
  Denmark (the OpenStreetMap extract has only 330 kV and more there), from the GridKit extract of the ENTSO-E map of
  March 2022 (CC BY 4.0). Its routes are indicative: the ENTSO-E map favours a clear topology over exact places;
* the HVDC links outside the first area, with public nominal capacities;
* plants of 100 MW and more from powerplantmatching (CC BY 4.0);
* the TYNDP 2020 projects of all of Europe.

Added features carry ``"src": "gridkit"`` (or ``"ppm"``, ``"tyndp"``), so a second run replaces them and gives the same files.

Usage, from apps/web (Python standard library only)::

    git clone --depth 1 https://github.com/PyPSA/pypsa-eur
    git clone --depth 1 https://github.com/PyPSA/powerplantmatching
    npm pack all-the-cities@3.1.0 && tar xzf all-the-cities-3.1.0.tgz      # GeoNames cities1000, for station names
    python scripts/build_europe_grid.py pypsa-eur powerplantmatching/powerplants.csv package/cities.pbf
"""

from __future__ import annotations

import csv
import json
import math
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "public" / "grid"
VERSION = "grid-layers-v4"
AS_OF_YEAR = 2026
MIN_KV = 220
MIN_PLANT_MW = 100.0
TOLERANCE_DEG = 0.003

#: Drawn from OpenStreetMap already: complete from 220 kV, or from 330 kV only.
CORE = {"BE", "NL", "LU", "DE"}
RING = {"AT", "CH", "CZ", "DK", "FR", "PL"}
#: Added here: name in powerplantmatching, transmission system operator.
NEW = {
    "GB": ("United Kingdom", "NESO / National Grid / SSEN / SP Energy Networks"), "IE": ("Ireland", "EirGrid"),
    "NO": ("Norway", "Statnett"), "SE": ("Sweden", "Svenska kraftnät"), "FI": ("Finland", "Fingrid"), "IS": ("Iceland", "Landsnet"),
    "EE": ("Estonia", "Elering"), "LV": ("Latvia", "AST"), "LT": ("Lithuania", "Litgrid"),
    "ES": ("Spain", "Red Eléctrica"), "PT": ("Portugal", "REN"), "IT": ("Italy", "Terna"), "MT": ("Malta", "Enemalta"),
    "SI": ("Slovenia", "ELES"), "HR": ("Croatia", "HOPS"), "HU": ("Hungary", "MAVIR"), "SK": ("Slovakia", "SEPS"),
    "RO": ("Romania", "Transelectrica"), "BG": ("Bulgaria", "ESO EAD"), "GR": ("Greece", "IPTO (ADMIE)"),
    "RS": ("Serbia", "EMS"), "BA": ("Bosnia and Herzegovina", "NOSBiH"), "ME": ("Montenegro", "CGES"),
    "MK": ("North Macedonia", "MEPSO"), "AL": ("Albania", "OST"), "XK": ("Kosovo", "KOSTT"),
    "MD": ("Moldova", "Moldelectrica"), "UA": ("Ukraine", "Ukrenergo"),
}
RING_TSO = {"FR": "RTE", "DK": "Energinet", "PL": "PSE", "CZ": "ČEPS", "AT": "APG", "CH": "Swissgrid", "DE": "DE TSO (TenneT / Amprion / TransnetBW)",
            "NL": "TenneT NL", "BE": "Elia (Elia Group)", "LU": "Creos"}
ALIAS = {"UK": "GB"}

#: HVDC links outside the first area: GridKit link IDs (the route) -> name, operators, nominal MW, under construction.
HVDC = {
    (5581,): ("Moyle (GB–Northern Ireland)", "Mutual Energy", 500),
    (14815,): ("East–West Interconnector (IE–GB)", "EirGrid", 500),
    (8009,): ("Western Link (Scotland–Wales)", "National Grid / SP Energy Networks", 2250),
    (8706, 8708): ("Caithness–Moray (GB)", "SSEN Transmission", 1200),
    (14804, 8394): ("North Sea Link (NO–GB)", "Statnett / National Grid", 1400),
    (14817,): ("Fenno-Skan 1 (FI–SE)", "Fingrid / Svenska kraftnät", 400),
    (14818,): ("Fenno-Skan 2 (FI–SE)", "Fingrid / Svenska kraftnät", 800),
    (14807,): ("Estlink 1 (EE–FI)", "Elering / Fingrid", 350),
    (14816,): ("Estlink 2 (EE–FI)", "Elering / Fingrid", 650),
    (14820,): ("NordBalt (SE–LT)", "Svenska kraftnät / Litgrid", 700),
    (14806,): ("South-West Link (SE)", "Svenska kraftnät", 1200),
    (5635,): ("Gotland (SE)", "Vattenfall / Svenska kraftnät", 320),
    (13588, 13589, 5587): None,  # SACOI and Sardinia pieces: SACOI is in the first area
    (14668,): ("Piedmont–Savoy (FR–IT)", "RTE / Terna", 1200),
    (14802,): ("MONITA (IT–ME)", "Terna / CGES", 600),
    (14811,): ("GRITA (GR–IT)", "IPTO / Terna", 500),
    (5640,): ("Rómulo (ES–Balearic Islands)", "Red Eléctrica", 400),
}
#: Links with no route in GridKit: straight between the converter stations (coordinates of pypsa-eur data/links_p_nom.csv).
HVDC_BY_NAME = {"SAPEI": ("SAPEI (Italy–Sardinia)", "Terna", 1000)}

FUEL = {"Nuclear": "nuclear", "Hard Coal": "coal", "Lignite": "coal", "Natural Gas": "gas", "Oil": "oil", "Solid Biomass": "biomass", "Biogas": "biomass"}


def km(lat1, lon1, lat2, lon2):
    p = math.pi / 180
    a = 0.5 - math.cos((lat2 - lat1) * p) / 2 + math.cos(lat1 * p) * math.cos(lat2 * p) * (1 - math.cos((lon2 - lon1) * p)) / 2
    return 12742 * math.asin(math.sqrt(a))


# --- GeoNames places (cities.pbf of the all-the-cities package, read as data) -----------------------


def _varint(b, i):
    r = s = 0
    while True:
        x = b[i]
        i += 1
        r |= (x & 0x7F) << s
        s += 7
        if x < 0x80:
            return r, i


def places(path):
    """[(name, country, population, lon, lat)]: 2 name, 3 country, 9 population, 10/11 delta-coded lon/lat x 1e5."""
    b = Path(path).read_bytes()
    zig = lambda n: (n >> 1) ^ -(n & 1)
    i, lon, lat, out = 0, 0, 0, []
    while i < len(b):
        n, i = _varint(b, i)
        end, name, cc, pop = i + n, "", "", 0
        while i < end:
            key, i = _varint(b, i)
            tag, wire = key >> 3, key & 7
            if wire == 0:
                v, i = _varint(b, i)
                if tag == 9:
                    pop = v
                elif tag == 10:
                    lon += zig(v)
                elif tag == 11:
                    lat += zig(v)
            elif wire == 2:
                ln, i = _varint(b, i)
                if tag == 2:
                    name = b[i:i + ln].decode("utf-8", "replace")
                elif tag == 3:
                    cc = b[i:i + ln].decode("utf-8", "replace")
                i += ln
            else:
                raise ValueError(f"unexpected wire type {wire}")
        out.append((name, cc, pop, lon / 1e5, lat / 1e5))
    return out


class Namer:
    """The nearest town of 5,000 people or more: a station has no name in the source."""

    def __init__(self, rows):
        self.cells = defaultdict(list)
        for name, cc, pop, lon, lat in rows:
            if pop >= 5000 and -30 < lon < 45 and 33 < lat < 72:
                self.cells[(math.floor(lon), math.floor(lat))].append((name, lat, lon, cc))

    def country(self, lat, lon):
        return self._nearest(lat, lon)[0][3]

    def near(self, lat, lon):
        best, best_d = self._nearest(lat, lon)
        return None if best is None else best[0] if best_d < 6 else f"near {best[0]} ({best_d:.0f} km)"

    def _nearest(self, lat, lon):
        best, best_d = None, 1e9
        for reach in (1, 3, 6):
            for x in range(math.floor(lon) - reach, math.floor(lon) + reach + 1):
                for y in range(math.floor(lat) - reach, math.floor(lat) + reach + 1):
                    for place in self.cells.get((x, y), ()):
                        d = km(lat, lon, place[1], place[2])
                        if d < best_d:
                            best, best_d = place, d
            if best:
                break
        return best, best_d


# --- GridKit -----------------------------------------------------------------------------------------


def rows(path):
    with Path(path).open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh, quotechar="'"))


def tags(s):
    return dict(re.findall(r'"([^"]+)"=>"([^"]*)"', s or ""))


def coords(wkt):
    out = []
    for x, y in re.findall(r"(-?\d+\.?\d*) (-?\d+\.?\d*)", wkt or ""):
        out.append((float(x), float(y)))
    return out


def simplify(pts):
    """Douglas-Peucker at about 300 m, rounded to 100 m: below the accuracy of the source."""
    keep, stack = {0, len(pts) - 1}, [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop()
        (ax, ay), (bx, by) = pts[a], pts[b]
        dx, dy = bx - ax, by - ay
        length = math.hypot(dx, dy)
        far, idx = 0.0, None
        for i in range(a + 1, b):
            px, py = pts[i]
            d = abs(dy * (px - ax) - dx * (py - ay)) / length if length else math.hypot(px - ax, py - ay)
            if d > far:
                far, idx = d, i
        if idx is not None and far > TOLERANCE_DEG:
            keep.add(idx)
            stack += [(a, idx), (idx, b)]
    out = []
    for i in sorted(keep):
        p = [round(pts[i][0], 3), round(pts[i][1], 3)]
        if not out or out[-1] != p:
            out.append(p)
    return out


def feature(kind, pts, props):
    return {"type": "Feature", "geometry": {"type": kind, "coordinates": pts}, "properties": props}


def load(name):
    data = json.loads((OUT / name).read_text(encoding="utf-8"))
    return [f for f in data["features"] if "src" not in f["properties"]]


def tso(cc):
    return NEW[cc][1] if cc in NEW else RING_TSO.get(cc)


def grid(eur, namer):
    g = eur / "data" / "entsoegridkit"
    buses, raw_lines = {}, rows(g / "lines.csv")
    for b in rows(g / "buses.csv"):
        t = tags(b["tags"])
        cc = t.get("country")
        cc = ALIAS.get(cc, cc)
        buses[b["bus_id"]] = {"id": int(b["bus_id"]), "station": b["station_id"], "kv": int(b["voltage"] or 0), "dc": b["dc"] == "t", "symbol": b["symbol"],
                              "uc": b["under_construction"] == "t", "lon": float(b["x"]), "lat": float(b["y"]), "cc": None if cc in (None, "None", "") else cc}
    # A joint has no country in the source: it takes the country of a neighbour.
    for _ in range(12):
        changed = 0
        for ln in raw_lines:
            a, b = buses[ln["bus0"]], buses[ln["bus1"]]
            for p, q in ((a, b), (b, a)):
                if p["cc"] is None and q["cc"]:
                    p["cc"], changed = q["cc"], changed + 1
        if not changed:
            break

    # The source gives the stations of Kosovo to Serbia or Albania. GeoNames has Kosovo as a country of its own.
    for b in buses.values():
        if b["cc"] in ("RS", "AL", "MK", "ME") and 41.8 < b["lat"] < 43.3 and 20.0 < b["lon"] < 21.8 and namer.country(b["lat"], b["lon"]) == "XK":
            b["cc"] = "XK"

    def wanted(a, b, kv):
        cs = {a["cc"], b["cc"]}
        if None in cs or not cs <= CORE | RING | NEW.keys():
            return False
        # The first area keeps its own lines. Its ring has no 220 kV there, so those are added.
        return bool(cs & NEW.keys()) or (kv == 220 and cs <= RING)

    names, lines, used = {}, [], {}
    named = lambda b: names.setdefault(b["station"], namer.near(b["lat"], b["lon"]))
    for ln in raw_lines:
        a, b, kv = buses[ln["bus0"]], buses[ln["bus1"]], int(ln["voltage"] or 0)
        if kv < MIN_KV or not wanted(a, b, kv):
            continue
        pts = simplify(coords(ln["geometry"]))
        if len(pts) < 2:
            continue
        used[a["id"]], used[b["id"]] = a, b
        cs = list(dict.fromkeys([a["cc"], b["cc"]]))
        circuits = max(1, int(float(ln["circuits"] or 1)))
        lines.append(feature("LineString", pts, {
            "id": f"gk-{ln['line_id']}", "kv": kv, "circuits": circuits, "km": round(float(ln["length"]) / 1000, 1), "mva": None,
            "underground": ln["underground"] in ("t", "True"), "uc": ln["under_construction"] in ("t", "True"), "tie": len(cs) > 1,
            "elia_group": False, "fifty_hertz": False, "tso": " / ".join(filter(None, map(tso, cs))), "from": named(a), "to": named(b),
            "countries": "-".join(cs), "src": "gridkit"}))

    old = load("substations.geojson")
    old_cells = defaultdict(list)
    for f in old:
        x, y = f["geometry"]["coordinates"]
        old_cells[(math.floor(x * 5), math.floor(y * 5))].append((x, y))
    stations = {}
    for b in used.values():
        if b["dc"] or b["symbol"] == "joint" or b["cc"] in CORE:
            continue
        if b["station"] not in stations or b["kv"] > stations[b["station"]]["kv"]:
            stations[b["station"]] = b
    subs = []
    for b in stations.values():
        cx, cy = math.floor(b["lon"] * 5), math.floor(b["lat"] * 5)
        near = (p for i in (-1, 0, 1) for j in (-1, 0, 1) for p in old_cells.get((cx + i, cy + j), ()))
        # The same station of the first area, drawn already: the two maps can be 3 km apart.
        if b["cc"] in RING and any(km(b["lat"], b["lon"], y, x) < 3 for x, y in near):
            continue
        subs.append(feature("Point", [round(b["lon"], 3), round(b["lat"], 3)], {
            "id": f"gk-{b['id']}", "name": named(b), "kv": b["kv"], "country": b["cc"], "tso": tso(b["cc"]), "fifty_hertz": False, "uc": b["uc"], "src": "gridkit"}))

    links = {int(r["link_id"]): r for r in rows(g / "links.csv")}
    hvdc = []
    for ids, spec in HVDC.items():
        if spec is None:
            continue
        name, operators, mw = spec
        for i in ids:
            r = links[i]
            hvdc.append(feature("LineString", simplify(coords(r["geometry"])), {
                "id": f"gk-{i}", "name": name, "operators": operators, "elia_group": False, "mw": mw, "km": round(float(r["length"]) / 1000, 1), "uc": False, "src": "gridkit"}))
    with (eur / "data" / "links_p_nom.csv").open(newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if r["Name"] in HVDC_BY_NAME:
                name, operators, mw = HVDC_BY_NAME[r["Name"]]
                pts = [[round(float(r["x1"]), 3), round(float(r["y1"]), 3)], [round(float(r["x2"]), 3), round(float(r["y2"]), 3)]]
                hvdc.append(feature("LineString", pts, {"id": f"ln-{r['Name']}", "name": name, "operators": operators, "elia_group": False, "mw": mw,
                                                        "km": round(km(pts[0][1], pts[0][0], pts[1][1], pts[1][0]), 1), "uc": False, "src": "gridkit"}))
    return lines, subs, hvdc


def fuel(row):
    tech = (row["Technology"] or "").lower()
    if row["Fueltype"] == "Hydro":
        return "storage" if "pumped" in tech else "hydro"
    if row["Fueltype"] == "Battery":
        return "storage"
    if row["Fueltype"] == "Wind":
        return "wind_offshore" if "offshore" in tech else None
    return FUEL.get(row["Fueltype"])


def plants(path):
    code = {name: cc for cc, (name, _) in NEW.items()}
    out = []
    with Path(path).open(newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            cc, f = code.get(r["Country"]), fuel(r)
            if not cc or not f or not r["Capacity"] or not r["lat"] or not r["lon"] or float(r["Capacity"]) < MIN_PLANT_MW:
                continue
            if (r["DateOut"] and float(r["DateOut"]) <= AS_OF_YEAR) or (r["DateIn"] and float(r["DateIn"]) > AS_OF_YEAR):
                continue
            out.append(feature("Point", [round(float(r["lon"]), 3), round(float(r["lat"]), 3)], {
                "name": r["Name"].strip(), "fuel": f, "mw": round(float(r["Capacity"])), "country": cc, "tso": NEW[cc][1], "fifty_hertz": False, "src": "ppm"}))
    return out


def projects(eur, known):
    out = []
    for fname, kind in (("new_lines", "new_line"), ("new_links", "new_hvdc"), ("upgraded_lines", "upgrade_line"), ("upgraded_links", "upgrade_hvdc")):
        with (eur / "data" / "transmission_projects" / "tyndp2020" / f"{fname}.csv").open(newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                if r[""] in known:
                    continue
                pts = [[round(float(r["x0"]), 3), round(float(r["y0"]), 3)], [round(float(r["x1"]), 3), round(float(r["y1"]), 3)]]
                out.append(feature("LineString", pts, {"id": r[""], "kind": kind, "status": r["project_status"], "kv": r.get("v_nom") or None,
                                                       "year": r.get("build_year"), "url": tags(r.get("tags")).get("url"), "src": "tyndp"}))
    return out


def main(eur_dir, plants_csv, cities_pbf):
    eur = Path(eur_dir)
    lines, subs, hvdc = grid(eur, Namer(places(cities_pbf)))
    old_projects = load("projects.geojson")
    added = {"lines": lines, "substations": subs, "hvdc": hvdc, "plants": plants(plants_csv), "projects": projects(eur, {f["properties"]["id"] for f in old_projects})}
    counts = {}
    for name, new in added.items():
        feats = load(f"{name}.geojson") + new
        if name == "plants":
            feats.sort(key=lambda f: -f["properties"]["mw"])
        text = json.dumps({"type": "FeatureCollection", "features": feats}, ensure_ascii=False, separators=(",", ":"))
        (OUT / f"{name}.geojson").write_text(text, encoding="utf-8")
        counts[name] = len(feats)
        print(f"{name}: {len(feats)} features (+{len(new)}), {len(text) / 1e6:.2f} MB")
    for name in ("lines", "substations", "plants"):
        key = "countries" if name == "lines" else "country"
        print(name, sorted(Counter(f["properties"][key] for f in added[name] if "-" not in f["properties"][key]).items()))
    meta = json.loads((OUT / "meta.json").read_text(encoding="utf-8"))
    meta["version"] = VERSION
    meta["counts"] |= counts
    meta["area"] |= {"europe": sorted(NEW), "europe_min_kv": MIN_KV}
    meta["license"]["europe_grid"] = ("CC BY 4.0. Unofficial extract of the ENTSO-E interactive map (March 2022) processed by GridKit, redistributed by the PyPSA-Eur "
                                      "authors. Routes are indicative. Not approved or endorsed by ENTSO-E.")
    meta["license"]["europe_plants"] = "powerplantmatching powerplants.csv, CC BY 4.0"
    meta["license"]["place_names"] = "GeoNames cities1000, CC BY 4.0"
    (OUT / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


if __name__ == "__main__":
    main(*sys.argv[1:4])
