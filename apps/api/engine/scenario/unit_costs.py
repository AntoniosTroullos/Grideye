"""Unit investment costs of transmission assets (`unit-costs-v1`).

Port of the reference project's `reference/unit_costs.py` (TASKS.md T5.7): the two values that
the scenario cost rules use.

Source: ACER, "Unit Investment Cost Indicators for Energy Infrastructure Categories", indicator
table of 4 July 2023. The values are medians of commissioned EU projects, in million EUR for
each km (lines) or for each asset (substations), with the number of assets in the sample.

How the reference project checked the values: from search-engine extracts of the ACER table on
2026-12-06. Nobody opened the PDF itself, so `CHECKED` says so (TASKS.md T10.8 must check them).
ACER published newer values on 24 April 2026 and said that costs increased more than inflation.
These 2023 values are therefore probably too low for today.
"""

from __future__ import annotations

UNIT_COSTS_VERSION = "unit-costs-v1"

ACER_TABLE = (
    "https://www.acer.europa.eu/sites/default/files/documents/Publications_annex/"
    "ACER_UIC_indicators_table.pdf"
)
ACER_SOURCE = "ACER UIC indicators table, 4 July 2023"
CHECKED = "Search-engine extract of the ACER 2023 table, 2026-12-06 (the PDF was not opened)"

#: (asset, kV band, circuits) -> median in million EUR for each km or asset, and the sample size.
ACER_2023_MEDIAN: dict[tuple[str, str, int], tuple[float, int]] = {
    ("overhead_line", "220", 1): (0.362, 7),
    ("overhead_line", "220", 2): (0.503, 21),
    ("overhead_line", "380-400", 1): (0.397, 18),
    ("overhead_line", "380-400", 2): (1.050, 45),
    ("substation_gis_new", "0-5 bays", 0): (8.204, 8),
}


def line_cost_eur(length_km: float, kv: float | None, circuits: int = 1) -> float:
    """Investment cost of `length_km` of overhead line: km x the ACER median for its voltage."""
    band = "220" if (kv or 380) < 300 else "380-400"
    median, _ = ACER_2023_MEDIAN[("overhead_line", band, 2 if circuits >= 2 else 1)]
    return round(length_km * median * 1e6)


def substation_cost_eur() -> float:
    """Investment cost of one new GIS substation with 0 to 5 bays (ACER median)."""
    median, _ = ACER_2023_MEDIAN[("substation_gis_new", "0-5 bays", 0)]
    return round(median * 1e6)
