"""Build the Infrastructure Map grid layer from the GridKit ENTSO-E map extract.

Source: PyPSA-Eur ``data/entsoegridkit`` (unofficial extract of the ENTSO-E interactive map,
March 2022, processed by GridKit; redistributed by the PyPSA-Eur authors under CC BY 4.0).
Coordinates follow the ENTSO-E map, which favours topological clarity over geographic
accuracy, so routes are indicative.

Usage::

    python scripts/build_infra_grid.py /path/to/pypsa-eur/data/entsoegridkit [/path/to/pypsa-eur/data/transmission_projects]

Writes ``app/infra/data/grid.json``.
"""

from __future__ import annotations

import csv
import json
import math
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.infra.places import PLACES  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "app" / "infra" / "data" / "grid.json"

# Continental core around Elia's two control areas (Elia BE, 50Hertz DE) plus GB for the map.
COUNTRIES = {"BE", "NL", "LU", "FR", "DE", "CH", "AT", "CZ", "DK", "PL", "UK"}
BBOX = (-6.5, 42.2, 19.5, 57.8)  # lon_min, lat_min, lon_max, lat_max
MIN_KV = 220



class _Dialect(csv.excel):
    quotechar = "'"


def _tags(s: str | None) -> dict:
    return dict(re.findall(r'"([^"]+)"=>"([^"]*)"', s or ""))


def _rows(path: Path) -> list[dict]:
    with path.open(newline="") as fh:
        return list(csv.DictReader(fh, dialect=_Dialect))


def _km(lat1, lon1, lat2, lon2) -> float:
    p = math.pi / 180
    a = 0.5 - math.cos((lat2 - lat1) * p) / 2 + math.cos(lat1 * p) * math.cos(lat2 * p) * (1 - math.cos((lon2 - lon1) * p)) / 2
    return 12742 * math.asin(math.sqrt(a))


def _in_bbox(lon: float, lat: float) -> bool:
    return BBOX[0] <= lon <= BBOX[2] and BBOX[1] <= lat <= BBOX[3]


def _coords(wkt: str) -> list[list[float]]:
    pts = re.findall(r"(-?\d+\.?\d*) (-?\d+\.?\d*)", wkt or "")
    out: list[list[float]] = []
    for x, y in pts:
        pt = [round(float(x), 3), round(float(y), 3)]
        if not out or out[-1] != pt:
            out.append(pt)
    return out


def _country_of(lon: float, lat: float, hint: str | None) -> str | None:
    if hint:
        return "GB" if hint == "UK" else hint
    return None


def main(grid_dir: str, projects_dir: str | None = None) -> None:
    g = Path(grid_dir)
    buses = _rows(g / "buses.csv")
    lines = _rows(g / "lines.csv")
    links = _rows(g / "links.csv")
    trafos = _rows(g / "transformers.csv")
    gens = _rows(g / "generators.csv")

    keep: dict[str, dict] = {}
    for b in buses:
        lon, lat = float(b["x"]), float(b["y"])
        t = _tags(b["tags"])
        c = t.get("country")
        if not _in_bbox(lon, lat):
            continue
        if c and c not in COUNTRIES:
            continue
        keep[b["bus_id"]] = {"id": int(b["bus_id"]), "station": int(b["station_id"]), "kv": int(b["voltage"] or 0), "dc": b["dc"] == "t", "symbol": b["symbol"],
                             "uc": b["under_construction"] == "t", "lon": round(lon, 4), "lat": round(lat, 4), "country": _country_of(lon, lat, c)}

    # Joints have no country: borrow it from a connected bus.
    for _ in range(3):
        for ln in lines:
            a, b = keep.get(ln["bus0"]), keep.get(ln["bus1"])
            if a and b:
                if not a["country"] and b["country"]:
                    a["country"] = b["country"]
                if not b["country"] and a["country"]:
                    b["country"] = a["country"]

    # Names: a named generator at the same station, otherwise the nearest place.
    gen_names: dict[str, str] = {}
    for gn in gens:
        n = _tags(gn["tags"]).get("name")
        if n and gn["bus_id"] in keep:
            gen_names.setdefault(gn["bus_id"], n.strip())
    station_name: dict[int, str] = {}
    for bid, b in keep.items():
        if bid in gen_names:
            station_name.setdefault(b["station"], gen_names[bid])
    for b in keep.values():
        if b["station"] in station_name:
            b["name"] = station_name[b["station"]]
        else:
            name, lat, lon = min(PLACES, key=lambda p: _km(b["lat"], b["lon"], p[1], p[2]))
            d = _km(b["lat"], b["lon"], lat, lon)
            b["name"] = f"{name}" if d < 6 else f"near {name} ({d:.0f} km)"

    out_lines = []
    for ln in lines:
        if ln["bus0"] not in keep or ln["bus1"] not in keep:
            continue
        kv = int(ln["voltage"])
        if kv < MIN_KV:
            continue
        t = _tags(ln["tags"])
        out_lines.append({"id": int(ln["line_id"]), "b0": int(ln["bus0"]), "b1": int(ln["bus1"]), "kv": kv, "circuits": max(1, int(float(ln["circuits"] or 1))),
                          "km": round(float(ln["length"]) / 1000, 1), "underground": ln["underground"] in ("t", "True"), "uc": ln["under_construction"] in ("t", "True"),
                          "tie": t.get("tie_line") == "1", "coords": _coords(ln["geometry"])})
    out_links = []
    for lk in links:
        if lk["bus0"] not in keep and lk["bus1"] not in keep:
            continue
        coords = _coords(lk["geometry"])
        if not coords:
            continue
        t = _tags(lk["tags"])
        mw = t.get("MW")
        out_links.append({"id": int(lk["link_id"]), "b0": int(lk["bus0"]), "b1": int(lk["bus1"]), "km": round(float(lk["length"]) / 1000, 1),
                          "uc": lk["under_construction"] in ("t", "True"), "mw": float(mw) if mw and mw.replace(".", "", 1).isdigit() else None,
                          "name": (t.get("text_") or "").strip() or None, "coords": coords})
    used = {ln["b0"] for ln in out_lines} | {ln["b1"] for ln in out_lines} | {lk["b0"] for lk in out_links} | {lk["b1"] for lk in out_links}
    out_trafos = [{"id": int(t["transformer_id"]), "b0": int(t["bus0"]), "b1": int(t["bus1"])} for t in trafos if int(t["bus0"]) in used and int(t["bus1"]) in used]
    out_buses = [b for b in keep.values() if b["id"] in used]

    projects = []
    if projects_dir:
        p = Path(projects_dir) / "tyndp2020"
        for fname, kind in (("new_lines.csv", "new_line"), ("new_links.csv", "new_hvdc"), ("upgraded_lines.csv", "upgrade_line"), ("upgraded_links.csv", "upgrade_hvdc")):
            f = p / fname
            if not f.exists():
                continue
            with f.open(newline="") as fh:
                for r in csv.DictReader(fh):
                    try:
                        x0, y0, x1, y1 = (float(r[k]) for k in ("x0", "y0", "x1", "y1"))
                    except (KeyError, ValueError):
                        continue
                    if not (_in_bbox(x0, y0) or _in_bbox(x1, y1)):
                        continue
                    t = _tags(r.get("tags"))
                    projects.append({"id": r.get("") or r.get("name") or f"{kind}-{len(projects)}", "kind": kind, "status": r.get("project_status"), "build_year": r.get("build_year"),
                                     "kv": r.get("v_nom") or None, "km": r.get("length"), "url": t.get("url"), "tyndp_id": t.get("tyndp2020_proj_id"),
                                     "coords": [[round(x0, 3), round(y0, 3)], [round(x1, 3), round(y1, 3)]]})

    data = {
        "dataset": "GridKit extract of the ENTSO-E interactive map (March 2022), via PyPSA-Eur",
        "license": "CC BY 4.0",
        "attribution": "Unofficial ENTSO-E map extract processed by GridKit, redistributed by the PyPSA-Eur authors (CC BY 4.0). Not approved or endorsed by ENTSO-E.",
        "projects_attribution": "TYNDP 2020 transmission projects as compiled by the PyPSA-Eur authors (CC BY 4.0).",
        "as_of": "2022-03",
        "min_kv": MIN_KV,
        "buses": out_buses, "lines": out_lines, "links": out_links, "transformers": out_trafos, "projects": projects,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, separators=(",", ":"), ensure_ascii=False))
    print(f"buses {len(out_buses)} lines {len(out_lines)} links {len(out_links)} transformers {len(out_trafos)} projects {len(projects)} -> {OUT} ({OUT.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)
