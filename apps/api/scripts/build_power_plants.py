"""Build the bundled power-plant reference layer from the WRI Global Power Plant Database.

Source: World Resources Institute, Global Power Plant Database v1.3.0 (CC BY 4.0).
https://datasets.wri.org/dataset/globalpowerplantdatabase — data as reported up to 2021.

Usage: python scripts/build_power_plants.py  (writes app/reference/power_plants.json)
Keeps plants >= MIN_MW in the home market and interconnected neighbours.
"""

from __future__ import annotations

import csv
import io
import json
import urllib.request
from pathlib import Path

URL = "https://raw.githubusercontent.com/wri/global-power-plant-database/master/output_database/global_power_plant_database.csv"
COUNTRIES = {"BEL": "BE", "DEU": "DE", "NLD": "NL", "FRA": "FR", "LUX": "LU", "GBR": "GB", "DNK": "DK", "NOR": "NO", "POL": "PL", "CZE": "CZ", "AUT": "AT", "CHE": "CH"}
MIN_MW = 50.0
OUT = Path(__file__).resolve().parents[1] / "app" / "reference" / "power_plants.json"


def main() -> None:
    text = urllib.request.urlopen(URL, timeout=120).read().decode("utf-8")
    plants = []
    for row in csv.DictReader(io.StringIO(text)):
        cc = COUNTRIES.get(row["country"])
        if not cc:
            continue
        try:
            mw = float(row["capacity_mw"])
            lat, lon = round(float(row["latitude"]), 4), round(float(row["longitude"]), 4)
        except ValueError:
            continue
        if mw < MIN_MW:
            continue
        year = row.get("commissioning_year") or ""
        plants.append({
            "id": row["gppd_idnr"], "name": row["name"], "country": cc, "capacity_mw": round(mw, 1), "fuel": row["primary_fuel"],
            "owner": row["owner"] or None, "commissioning_year": int(float(year)) if year else None, "lat": lat, "lon": lon,
        })
    plants.sort(key=lambda p: (-p["capacity_mw"], p["id"]))
    OUT.write_text(json.dumps({
        "dataset": "WRI Global Power Plant Database v1.3.0",
        "license": "CC BY 4.0",
        "attribution": "Global Power Plant Database (World Resources Institute, 2021), CC BY 4.0",
        "as_of": "2021",
        "min_mw": MIN_MW,
        "plants": plants,
    }, separators=(",", ":")))
    print(f"{len(plants)} plants -> {OUT}")


if __name__ == "__main__":
    main()
