"""Small gazetteer: honest geographic precision.

An event mentioning only a country is placed at the country centroid with
``geo_precision='country'``; the map renders those as country-level markers, never as
a precise point. City matches give ``city`` precision. Coordinates are approximate
public reference values.
"""

from __future__ import annotations

import re

COUNTRIES: dict[str, tuple[str, float, float, list[str]]] = {
    # code: (name, lat, lon, aliases)
    "BE": ("Belgium", 50.64, 4.67, ["belgian"]),
    "DE": ("Germany", 51.10, 10.40, ["german"]),
    "NL": ("Netherlands", 52.20, 5.50, ["dutch", "the netherlands"]),
    "FR": ("France", 46.60, 2.40, ["french"]),
    "LU": ("Luxembourg", 49.80, 6.10, []),
    "GB": ("United Kingdom", 54.00, -2.50, ["uk", "britain", "british", "great britain", "england", "scotland"]),
    "DK": ("Denmark", 56.00, 9.50, ["danish"]),
    "NO": ("Norway", 61.00, 9.00, ["norwegian"]),
    "SE": ("Sweden", 62.00, 15.00, ["swedish"]),
    "PL": ("Poland", 52.00, 19.40, ["polish"]),
    "CZ": ("Czechia", 49.80, 15.50, ["czech republic", "czech"]),
    "AT": ("Austria", 47.50, 14.50, ["austrian"]),
    "CH": ("Switzerland", 46.80, 8.20, ["swiss"]),
    "IT": ("Italy", 42.80, 12.50, ["italian"]),
    "ES": ("Spain", 40.20, -3.70, ["spanish"]),
    "PT": ("Portugal", 39.60, -8.00, ["portuguese"]),
    "IE": ("Ireland", 53.20, -8.00, ["irish"]),
    "GR": ("Greece", 39.10, 22.40, ["greek"]),
    "FI": ("Finland", 64.00, 26.00, ["finnish"]),
    "EE": ("Estonia", 58.70, 25.50, []),
    "LT": ("Lithuania", 55.30, 23.90, []),
    "LV": ("Latvia", 56.90, 24.60, []),
    "US": ("United States", 39.80, -98.60, ["u.s.", "usa", "american"]),
    "CN": ("China", 35.00, 103.00, ["chinese"]),
    "JP": ("Japan", 36.20, 138.30, ["japanese"]),
    "KR": ("South Korea", 36.50, 127.90, ["korean"]),
    "IN": ("India", 21.00, 78.00, ["indian"]),
    "AU": ("Australia", -25.00, 134.00, ["australian"]),
    "BR": ("Brazil", -10.00, -52.00, ["brazilian"]),
}

REGIONS: dict[str, tuple[float, float]] = {
    "north sea": (55.5, 3.5),
    "baltic sea": (56.5, 18.5),
    "europe": (50.5, 10.0),
}

CITIES: dict[str, tuple[str, float, float]] = {
    "brussels": ("BE", 50.85, 4.35),
    "antwerp": ("BE", 51.22, 4.40),
    "ghent": ("BE", 51.05, 3.72),
    "zeebrugge": ("BE", 51.33, 3.20),
    "liège": ("BE", 50.63, 5.57),
    "liege": ("BE", 50.63, 5.57),
    "charleroi": ("BE", 50.41, 4.44),
    "berlin": ("DE", 52.52, 13.40),
    "hamburg": ("DE", 53.55, 10.00),
    "munich": ("DE", 48.14, 11.58),
    "rostock": ("DE", 54.09, 12.10),
    "leipzig": ("DE", 51.34, 12.37),
    "dortmund": ("DE", 51.51, 7.47),
    "stuttgart": ("DE", 48.78, 9.18),
    "amsterdam": ("NL", 52.37, 4.90),
    "rotterdam": ("NL", 51.92, 4.48),
    "arnhem": ("NL", 51.98, 5.91),
    "paris": ("FR", 48.86, 2.35),
    "lille": ("FR", 50.63, 3.06),
    "london": ("GB", 51.51, -0.13),
    "copenhagen": ("DK", 55.68, 12.57),
    "oslo": ("NO", 59.91, 10.75),
    "stockholm": ("SE", 59.33, 18.07),
    "milan": ("IT", 45.46, 9.19),
    "madrid": ("ES", 40.42, -3.70),
    "zurich": ("CH", 47.37, 8.54),
    "vienna": ("AT", 48.21, 16.37),
    "warsaw": ("PL", 52.23, 21.01),
    "ljubljana": ("SI", 46.05, 14.51),
    "luxembourg city": ("LU", 49.61, 6.13),
}


def _find(term: str, text: str) -> int:
    m = re.search(r"(?<![a-z])" + re.escape(term) + r"(?![a-z])", text)
    return m.start() if m else -1


def locate(text: str, fallback_country: str | None = None) -> dict:
    """Return the best location with honest precision."""
    low = text.lower()
    best_city = None
    for city, (cc, lat, lon) in CITIES.items():
        pos = _find(city, low)
        if pos >= 0 and (best_city is None or pos < best_city[0]):
            best_city = (pos, city, cc, lat, lon)
    countries: list[tuple[int, str]] = []
    for cc, (name, _lat, _lon, aliases) in COUNTRIES.items():
        positions = [p for p in (_find(t, low) for t in [name.lower(), *aliases]) if p >= 0]
        if positions:
            countries.append((min(positions), cc))
    countries.sort()
    mentioned = [cc for _, cc in countries]
    if best_city:
        _, city, cc, lat, lon = best_city
        return {"country": cc, "region": city.title(), "lat": lat, "lon": lon, "geo_precision": "city", "countries": sorted(set(mentioned) | {cc})}
    if mentioned:
        cc = mentioned[0]
        _, lat, lon, _ = COUNTRIES[cc]
        return {"country": cc, "region": None, "lat": lat, "lon": lon, "geo_precision": "country", "countries": mentioned}
    for region, (lat, lon) in REGIONS.items():
        if _find(region, low) >= 0 and region != "europe":
            return {"country": None, "region": region.title(), "lat": lat, "lon": lon, "geo_precision": "region", "countries": []}
    if fallback_country and fallback_country in COUNTRIES:
        _, lat, lon, _ = COUNTRIES[fallback_country]
        return {"country": fallback_country, "region": None, "lat": lat, "lon": lon, "geo_precision": "country", "countries": [fallback_country]}
    return {"country": None, "region": None, "lat": None, "lon": None, "geo_precision": "none", "countries": []}
