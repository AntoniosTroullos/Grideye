"""Zones, interconnectors and cost assumptions for the zonal model.

Everything here is a MODEL ASSUMPTION, not measured data, and is published with every run so the UI can
show it. Interconnector capacities are rounded public figures for the main corridors (net transfer
capacities vary hour by hour in reality). Marginal costs are round fuel-plus-CO2 figures, not market prices.
"""

from __future__ import annotations

# zone -> (label, Energy-Charts public_power code or None, price bidding zone or None, lat, lon)
ZONES: dict[str, tuple[str, str | None, str | None, float, float]] = {
    "BE": ("Belgium", "be", "BE", 50.64, 4.67),
    "DE": ("Germany", "de", "DE-LU", 51.10, 10.40),
    "NL": ("Netherlands", "nl", "NL", 52.20, 5.50),
    "FR": ("France", "fr", "FR", 46.60, 2.40),
    # Great Britain has no ENTSO-E data after 2021, so it is an external market: it sells and buys at an assumed price.
    "GB": ("Great Britain (external market)", None, None, 52.80, -1.50),
}

# (key, from, to, capacity MW, kind, label) — transport model, flows in either direction up to capacity.
LINKS: list[tuple[str, str, str, float, str, str]] = [
    ("BE-NL", "BE", "NL", 2400, "AC", "Belgium-Netherlands AC border"),
    ("BE-FR", "BE", "FR", 2800, "AC", "Belgium-France AC border"),
    ("BE-DE", "BE", "DE", 1000, "HVDC", "ALEGrO (BE-DE HVDC)"),
    ("BE-GB", "BE", "GB", 1000, "HVDC", "Nemo Link (BE-GB HVDC)"),
    ("DE-NL", "DE", "NL", 4000, "AC", "Germany-Netherlands AC border"),
    ("DE-FR", "DE", "FR", 3000, "AC", "Germany-France AC border"),
    ("NL-GB", "NL", "GB", 1000, "HVDC", "BritNed (NL-GB HVDC)"),
    ("FR-GB", "FR", "GB", 4000, "HVDC", "IFA, IFA2 and ElecLink (FR-GB HVDC)"),
]
LINK_ALIASES = {"nemo": "BE-GB", "alegro": "BE-DE", "britned": "NL-GB", "ifa": "FR-GB", "ifa2": "FR-GB", "eleclink": "FR-GB"}

# Marginal cost assumptions, EUR/MWh (fuel + CO2 at roughly 70-80 EUR/t). Plants of one fuel get a +/-8% spread by size.
MARGINAL_COST = {"nuclear": 12.0, "coal": 95.0, "gas": 85.0, "oil": 160.0, "biomass": 60.0, "hydro": 5.0, "other": 40.0}
CO2_BASE_EUR_T = 75.0  # CO2 price folded into MARGINAL_COST (middle of the 70-80 EUR/t range above)
EMISSIONS_T_PER_MWH = {"coal": 0.95, "gas": 0.37, "oil": 0.75}
DISPATCHABLE = ("nuclear", "coal", "gas", "oil")
VARIABLE = ("wind_onshore", "wind_offshore", "solar", "hydro", "biomass", "other")  # actual output used as availability
VOLL = 3000.0  # value of lost load, EUR/MWh: price of the load-shedding backstop
GB_PRICE = 85.0  # assumed GB wholesale price, EUR/MWh
GB_CAPACITY = 20000.0

# WRI fuel names -> model fuel
WRI_FUEL = {"Nuclear": "nuclear", "Coal": "coal", "Gas": "gas", "Oil": "oil", "Cogeneration": "gas", "Biomass": "biomass", "Hydro": "hydro", "Waste": "other"}

ASSUMPTIONS_NOTE = ("Zonal transport model (one node per country, no internal grid). Interconnector capacities are rounded public figures, "
                    "marginal costs are fuel-plus-CO2 assumptions scaled to match this week's observed prices, and Great Britain is an external market at an assumed price. "
                    "Results are model output for comparing scenarios, not forecasts of real prices or flows.")
