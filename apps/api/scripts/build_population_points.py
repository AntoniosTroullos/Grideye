"""Build the bundled population points used by the load allocation (``load-allocation-v1``).

Source: GeoNames ``cities1000`` (every populated place with at least 1,000 inhabitants), CC BY 4.0,
https://download.geonames.org/export/dump/ . It is read from the ``all-the-cities`` npm package
(MIT, a compact protobuf copy of cities1000) because that mirror is reachable from build sandboxes
where geonames.org is not. The package's ``cities.pbf`` is decoded here as data; no package code runs.

Usage: python scripts/build_population_points.py  (writes app/infra/data/population_points.json)
Keeps the countries of the bundled grid model. Rows are ``[country, population, lon, lat]``.
"""

from __future__ import annotations

import io
import json
import tarfile
import urllib.request
from pathlib import Path

URL = "https://registry.npmjs.org/all-the-cities/-/all-the-cities-3.1.0.tgz"
COUNTRIES = {"BE", "NL", "LU", "DE", "FR", "GB", "DK", "PL", "CZ", "AT", "CH"}
OUT = Path(__file__).resolve().parents[1] / "app" / "infra" / "data" / "population_points.json"


def _varint(b: bytes, i: int) -> tuple[int, int]:
    r = s = 0
    while True:
        x = b[i]
        i += 1
        r |= (x & 0x7F) << s
        s += 7
        if x < 0x80:
            return r, i


def _zigzag(n: int) -> int:
    return (n >> 1) ^ -(n & 1)


def decode(b: bytes) -> list[list]:
    """Length-delimited city messages: 2 name, 3 country, 7 feature code, 9 population, 10/11 delta-coded lon/lat x 1e5."""
    i, lon, lat, out = 0, 0, 0, []
    while i < len(b):
        n, i = _varint(b, i)
        end, cc, pop, x, y = i + n, "", 0, 0.0, 0.0
        while i < end:
            key, i = _varint(b, i)
            tag, wire = key >> 3, key & 7
            if wire == 0:
                v, i = _varint(b, i)
                if tag == 9:
                    pop = v
                elif tag == 10:
                    lon += _zigzag(v)
                    x = lon / 1e5
                elif tag == 11:
                    lat += _zigzag(v)
                    y = lat / 1e5
            elif wire == 2:
                ln, i = _varint(b, i)
                if tag == 3:
                    cc = b[i:i + ln].decode("utf-8", "replace")
                i += ln
            else:
                raise ValueError(f"unexpected wire type {wire}")
        if cc in COUNTRIES and pop > 0:
            out.append([cc, pop, round(x, 3), round(y, 3)])
    return out


def main() -> None:
    blob = urllib.request.urlopen(URL, timeout=120).read()
    with tarfile.open(fileobj=io.BytesIO(blob), mode="r:gz") as tar:
        member = tar.extractfile("package/cities.pbf")
        assert member is not None
        rows = decode(member.read())
    doc = {"dataset": "GeoNames cities1000 (populated places with at least 1,000 inhabitants)", "license": "CC BY 4.0",
           "attribution": "Population: GeoNames (geonames.org), CC BY 4.0, via the all-the-cities package", "url": "https://download.geonames.org/export/dump/",
           "columns": ["country", "population", "lon", "lat"], "points": rows}
    OUT.write_text(json.dumps(doc, separators=(",", ":")))
    print(f"{len(rows)} places -> {OUT}")


if __name__ == "__main__":
    main()
