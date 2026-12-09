"""Unit investment costs for transmission assets (``unit-costs-v1``), used for reinforcement costs in scenarios.

Primary source: ACER, *Unit Investment Cost Indicators for Energy Infrastructure Categories*, indicator table dated
4 July 2023 (second ACER UIC cycle, prepared with PwC). Values are averages and medians of commissioned EU projects,
in million EUR per km (lines and cables) or per asset (substations), with the number of assets in the sample.

How the figures were checked: read from search-engine extracts of the ACER table on 2026-12-06; the PDF itself could
not be opened from the build environment, so ``checked`` says so and the table link is given for a manual check.
ACER published an updated report on 24 April 2026 saying costs rose above inflation in most categories; these 2023
indicators therefore likely *understate* today's costs. Replace them with the 2026 table when it is read.

Secondary source for per-MW costs (when a capacity, not a length, is known): Danish Energy Agency, *Technology Data
for Energy Transport* (July 2025), as compiled in PyPSA technology-data ``outputs/costs_2030.csv`` (CC BY 4.0).

Licence: ACER publications may be reused with the source acknowledged (ACER legal notice). DEA data via PyPSA
technology-data: CC BY 4.0. Every value returned here carries its source.
"""

from __future__ import annotations

VERSION = "unit-costs-v1"

ACER_TABLE = "https://www.acer.europa.eu/sites/default/files/documents/Publications_annex/ACER_UIC_indicators_table.pdf"
ACER_REPORT = "https://www.acer.europa.eu/sites/default/files/documents/Publications/UIC_report_2023.pdf"
ACER_2026_NEWS = "https://acer.europa.eu/news/acers-updated-unit-investment-indicators-show-rising-energy-infrastructure-costs-call-closer-monitoring"
DEA_SOURCE = "https://github.com/PyPSA/technology-data/blob/master/outputs/costs_2030.csv"
CHECKED = "Search-engine extract of the ACER 2023 table, 2026-12-06 (PDF not opened from the build environment)"
ACER_SOURCE = "ACER UIC indicators table, 4 July 2023"

#: (asset, kv band, circuits) -> average and median in million EUR per km (or per asset), and assets in the sample.
ACER_2023: dict[tuple[str, str, int], dict] = {
    ("overhead_line", "220", 1): {"avg": 0.412, "median": 0.362, "n": 7, "unit": "MEUR/km"},
    ("overhead_line", "220", 2): {"avg": 0.530, "median": 0.503, "n": 21, "unit": "MEUR/km"},
    ("overhead_line", "380-400", 1): {"avg": 0.465, "median": 0.397, "n": 18, "unit": "MEUR/km"},
    ("overhead_line", "380-400", 2): {"avg": 1.261, "median": 1.050, "n": 45, "unit": "MEUR/km"},
    ("underground_cable", "220-225", 2): {"avg": 4.402, "median": 4.387, "n": 4, "unit": "MEUR/km"},
    ("underground_cable", "300-500", 1): {"avg": 1.309, "median": 1.131, "n": 4, "unit": "MEUR/km"},
    ("substation_gis_new", "0-5 bays", 0): {"avg": 10.468, "median": 8.204, "n": 8, "unit": "MEUR/asset"},
}

#: DEA Technology Data for Energy Transport (July 2025) via PyPSA technology-data, investment cost.
DEA_2030 = {
    "hvac_overhead": {"value": 750.0, "unit": "EUR/MW/km", "lifetime_years": 40},
    "hvac_underground": {"value": 4510.0, "unit": "EUR/MW/km", "lifetime_years": 40},
    "hvdc_overhead": {"value": 600.0, "unit": "EUR/MW/km", "lifetime_years": 40},
    "hvdc_underground": {"value": 4070.0, "unit": "EUR/MW/km", "lifetime_years": 40},
    "hvdc_submarine": {"value": 3220.0, "unit": "EUR/MW/km", "lifetime_years": 40},
    "hvdc_converter_pair": {"value": 640_000.0, "unit": "EUR/MW", "lifetime_years": 40},
}


def kv_band(kv: float | int | None) -> str:
    kv = float(kv or 380)
    return "220" if kv < 300 else "380-400"


def line_per_km(kv: float | int | None, circuits: int = 2, *, kind: str = "overhead_line", stat: str = "median") -> dict:
    """ACER unit cost per km for a line of this voltage. Underground cables use their own voltage bands."""
    if kind == "underground_cable":
        key = ("underground_cable", "220-225", 2) if float(kv or 380) < 300 else ("underground_cable", "300-500", 1)
    else:
        key = ("overhead_line", kv_band(kv), 2 if circuits >= 2 else 1)
    row = ACER_2023[key]
    return {"value_meur_per_km": row[stat], "stat": stat, "avg": row["avg"], "median": row["median"], "assets_in_sample": row["n"],
            "category": f"{key[0].replace('_', ' ')} {key[1]} kV, {key[2]} circuit{'s' if key[2] != 1 else ''}",
            "source": ACER_SOURCE, "url": ACER_TABLE, "checked": CHECKED, "version": VERSION,
            "caveat": "2023 indicators from commissioned projects; ACER's April 2026 update reports costs rising above inflation, so these likely understate current costs."}


def line_cost(km: float, kv: float | int | None, circuits: int = 2, *, kind: str = "overhead_line", stat: str = "median") -> dict:
    """Investment cost of building or upgrading ``km`` of line: km x ACER unit cost. Returns the formula with the numbers."""
    u = line_per_km(kv, circuits, kind=kind, stat=stat)
    eur = float(km) * u["value_meur_per_km"] * 1e6
    return {"value": round(eur), "value_eur": round(eur), "unit": "EUR", "formula": f"{km:g} km x {u['value_meur_per_km']} MEUR/km ({u['category']}, ACER {stat})", "inputs": {"km": km, **u}}


def substation_cost(stat: str = "median") -> dict:
    row = ACER_2023[("substation_gis_new", "0-5 bays", 0)]
    return {"value_eur": round(row[stat] * 1e6), "formula": f"1 new GIS substation (0-5 bays), ACER {stat}", "assets_in_sample": row["n"],
            "source": ACER_SOURCE, "url": ACER_TABLE, "checked": CHECKED}


def table() -> dict:
    """Everything, for the reference endpoint and the UI."""
    return {
        "version": VERSION,
        "acer_2023": [{"asset": a, "kv": kv, "circuits": c or None, **v} for (a, kv, c), v in ACER_2023.items()],
        "dea_2030": [{"technology": k, **v} for k, v in DEA_2030.items()],
        "sources": [{"name": ACER_SOURCE, "url": ACER_TABLE, "licence": "ACER legal notice: reuse with acknowledgement of the source", "checked": CHECKED},
                    {"name": "ACER UIC report 2023", "url": ACER_REPORT},
                    {"name": "ACER 2026 update (news)", "url": ACER_2026_NEWS, "note": "Newer figures exist; not yet read into this table."},
                    {"name": "Danish Energy Agency, Technology Data for Energy Transport (July 2025), via PyPSA technology-data", "url": DEA_SOURCE, "licence": "CC BY 4.0"}],
    }
