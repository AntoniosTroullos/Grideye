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
    # Wider Europe and its neighbours (global-map-v1).
    "UA": ("Ukraine", 49.00, 31.40, ["ukrainian"]),
    "RU": ("Russia", 61.50, 90.00, ["russian", "russian federation"]),
    "BY": ("Belarus", 53.70, 28.00, ["belarusian"]),
    "MD": ("Moldova", 47.20, 28.50, ["moldovan"]),
    "RO": ("Romania", 45.90, 24.90, ["romanian"]),
    "BG": ("Bulgaria", 42.70, 25.30, ["bulgarian"]),
    "HU": ("Hungary", 47.20, 19.50, ["hungarian"]),
    "SK": ("Slovakia", 48.70, 19.70, ["slovak"]),
    "SI": ("Slovenia", 46.10, 14.80, ["slovenian"]),
    "HR": ("Croatia", 45.10, 15.20, ["croatian"]),
    "RS": ("Serbia", 44.00, 20.90, ["serbian"]),
    "BA": ("Bosnia and Herzegovina", 43.90, 17.70, ["bosnia"]),
    "AL": ("Albania", 41.10, 20.00, ["albanian"]),
    "XK": ("Kosovo", 42.60, 20.90, []),
    "ME": ("Montenegro", 42.80, 19.20, ["montenegrin"]),
    "MK": ("North Macedonia", 41.60, 21.70, []),
    "IS": ("Iceland", 64.90, -18.60, ["icelandic"]),
    "MT": ("Malta", 35.90, 14.40, ["maltese"]),
    "CY": ("Cyprus", 35.10, 33.40, ["cypriot"]),
    "TR": ("Türkiye", 39.00, 35.20, ["turkey", "turkish", "turkiye"]),
    # Middle East and Africa.
    "IL": ("Israel", 31.00, 34.90, ["israeli"]),
    "IR": ("Iran", 32.40, 53.70, ["iranian"]),
    "IQ": ("Iraq", 33.20, 43.70, ["iraqi"]),
    "SY": ("Syria", 34.80, 39.00, ["syrian"]),
    "LB": ("Lebanon", 33.90, 35.90, ["lebanese"]),
    "PS": ("Palestinian territories", 31.90, 35.20, ["gaza", "west bank", "palestinian"]),
    "SA": ("Saudi Arabia", 23.90, 45.10, ["saudi"]),
    "AE": ("United Arab Emirates", 23.40, 53.80, ["uae", "emirati"]),
    "QA": ("Qatar", 25.30, 51.20, ["qatari"]),
    "EG": ("Egypt", 26.80, 30.80, ["egyptian"]),
    "LY": ("Libya", 26.30, 17.20, ["libyan"]),
    "DZ": ("Algeria", 28.00, 1.70, ["algerian"]),
    "MA": ("Morocco", 31.80, -7.10, ["moroccan"]),
    "TN": ("Tunisia", 33.90, 9.50, ["tunisian"]),
    "NG": ("Nigeria", 9.10, 8.70, ["nigerian"]),
    "GH": ("Ghana", 7.90, -1.00, ["ghanaian"]),
    "KE": ("Kenya", -0.20, 37.90, ["kenyan"]),
    "ET": ("Ethiopia", 9.10, 40.50, ["ethiopian"]),
    "ZA": ("South Africa", -30.60, 22.90, ["south african", "eskom"]),
    "ZW": ("Zimbabwe", -19.00, 29.20, ["zimbabwean"]),
    "ZM": ("Zambia", -13.10, 27.80, ["zambian"]),
    # Americas.
    "CA": ("Canada", 56.10, -106.30, ["canadian"]),
    "MX": ("Mexico", 23.60, -102.50, ["mexican"]),
    "CU": ("Cuba", 21.50, -77.80, ["cuban"]),
    "PR": ("Puerto Rico", 18.20, -66.50, ["puerto rican"]),
    "VE": ("Venezuela", 6.40, -66.60, ["venezuelan"]),
    "CO": ("Colombia", 4.60, -74.30, ["colombian"]),
    "EC": ("Ecuador", -1.80, -78.20, ["ecuadorian"]),
    "PE": ("Peru", -9.20, -75.00, ["peruvian"]),
    "CL": ("Chile", -35.70, -71.50, ["chilean"]),
    "AR": ("Argentina", -38.40, -63.60, ["argentine", "argentinian"]),
    "UY": ("Uruguay", -32.50, -55.80, ["uruguayan"]),
    "CR": ("Costa Rica", 9.90, -84.10, ["costa rican"]),
    "PA": ("Panama", 8.50, -80.00, ["panamanian"]),
    "DO": ("Dominican Republic", 18.90, -70.40, []),
    "JM": ("Jamaica", 18.10, -77.30, ["jamaican"]),
    "BO": ("Bolivia", -16.30, -63.60, ["bolivian"]),
    "PY": ("Paraguay", -23.40, -58.40, ["paraguayan"]),
    # Asia and Oceania.
    "PK": ("Pakistan", 30.40, 69.30, ["pakistani"]),
    "BD": ("Bangladesh", 23.70, 90.40, ["bangladeshi"]),
    "LK": ("Sri Lanka", 7.90, 80.80, ["sri lankan"]),
    "KZ": ("Kazakhstan", 48.00, 66.90, ["kazakh"]),
    "UZ": ("Uzbekistan", 41.40, 64.60, ["uzbek"]),
    "TW": ("Taiwan", 23.70, 121.00, ["taiwanese"]),
    "VN": ("Vietnam", 14.10, 108.30, ["vietnamese", "viet nam"]),
    "TH": ("Thailand", 15.90, 100.90, ["thai"]),
    "MY": ("Malaysia", 4.20, 102.00, ["malaysian"]),
    "SG": ("Singapore", 1.35, 103.82, ["singaporean"]),
    "ID": ("Indonesia", -0.80, 113.90, ["indonesian"]),
    "PH": ("Philippines", 12.90, 121.80, ["philippine", "filipino"]),
    "NZ": ("New Zealand", -40.90, 174.90, []),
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
    # Wider Europe (global-map-v1). Ambiguous names (Nice, Reading, Santiago, Georgia, Jordan, Perth, Essen, Doel, Chernobyl as a metaphor) are left out on purpose:
    # they are also common words or other places, and a wrong city is worse than an honest country-level marker.
    "bruges": ("BE", 51.21, 3.22), "mechelen": ("BE", 51.03, 4.48), "leuven": ("BE", 50.88, 4.70), "namur": ("BE", 50.47, 4.87), "mons": ("BE", 50.45, 3.95),
    "tihange": ("BE", 50.53, 5.27), "frankfurt": ("DE", 50.11, 8.68), "cologne": ("DE", 50.94, 6.96), "köln": ("DE", 50.94, 6.96),
    "düsseldorf": ("DE", 51.23, 6.78), "bremen": ("DE", 53.08, 8.80), "hanover": ("DE", 52.38, 9.73), "hannover": ("DE", 52.38, 9.73), "kiel": ("DE", 54.32, 10.14),
    "dresden": ("DE", 51.05, 13.74), "nuremberg": ("DE", 49.45, 11.08), "the hague": ("NL", 52.08, 4.30), "utrecht": ("NL", 52.09, 5.12),
    "groningen": ("NL", 53.22, 6.57), "eemshaven": ("NL", 53.44, 6.83), "lyon": ("FR", 45.76, 4.84), "marseille": ("FR", 43.30, 5.37), "bordeaux": ("FR", 44.84, -0.58),
    "toulouse": ("FR", 43.60, 1.44), "strasbourg": ("FR", 48.57, 7.75), "dunkirk": ("FR", 51.03, 2.38), "edinburgh": ("GB", 55.95, -3.19), "glasgow": ("GB", 55.86, -4.25),
    "manchester": ("GB", 53.48, -2.24), "birmingham": ("GB", 52.49, -1.89), "aberdeen": ("GB", 57.15, -2.09), "belfast": ("GB", 54.60, -5.93), "dublin": ("IE", 53.35, -6.26),
    "bergen": ("NO", 60.39, 5.32), "gothenburg": ("SE", 57.71, 11.97), "malmö": ("SE", 55.60, 13.00), "malmo": ("SE", 55.60, 13.00), "aarhus": ("DK", 56.16, 10.20),
    "esbjerg": ("DK", 55.47, 8.45), "helsinki": ("FI", 60.17, 24.94), "tallinn": ("EE", 59.44, 24.75), "riga": ("LV", 56.95, 24.11),
    "vilnius": ("LT", 54.69, 25.28), "gdansk": ("PL", 54.35, 18.65), "krakow": ("PL", 50.06, 19.94), "prague": ("CZ", 50.08, 14.44), "bratislava": ("SK", 48.15, 17.11),
    "budapest": ("HU", 47.50, 19.04), "bucharest": ("RO", 44.43, 26.10), "sofia": ("BG", 42.70, 23.32), "belgrade": ("RS", 44.79, 20.45), "zagreb": ("HR", 45.81, 15.98),
    "rome": ("IT", 41.90, 12.50), "naples": ("IT", 40.85, 14.27), "turin": ("IT", 45.07, 7.69),
    "barcelona": ("ES", 41.39, 2.17), "valencia": ("ES", 39.47, -0.38), "seville": ("ES", 37.39, -5.98), "bilbao": ("ES", 43.26, -2.93), "lisbon": ("PT", 38.72, -9.14),
    "porto": ("PT", 41.15, -8.61), "athens": ("GR", 37.98, 23.73), "nicosia": ("CY", 35.17, 33.36), "geneva": ("CH", 46.20, 6.14),
    "kyiv": ("UA", 50.45, 30.52), "kiev": ("UA", 50.45, 30.52), "kharkiv": ("UA", 49.99, 36.23), "odesa": ("UA", 46.48, 30.72), "odessa": ("UA", 46.48, 30.72),
    "lviv": ("UA", 49.84, 24.03), "dnipro": ("UA", 48.46, 35.05), "zaporizhzhia": ("UA", 47.84, 35.14), "moscow": ("RU", 55.76, 37.62),
    "st petersburg": ("RU", 59.93, 30.34), "kaliningrad": ("RU", 54.71, 20.51), "minsk": ("BY", 53.90, 27.56), "chisinau": ("MD", 47.01, 28.86), "istanbul": ("TR", 41.01, 28.98),
    "ankara": ("TR", 39.93, 32.86),
    # All of Europe (europe-v1): the other capitals, and cities and grid sites that power news names. The same rule holds:
    # a name that is also a common word or another place (Split, Bar, Cork, Bath, Vigo, Most, Varna, Brest, Derby) stays out.
    "reykjavik": ("IS", 64.15, -21.94), "valletta": ("MT", 35.90, 14.51), "sarajevo": ("BA", 43.86, 18.41), "banja luka": ("BA", 44.77, 17.19),
    "podgorica": ("ME", 42.44, 19.26), "skopje": ("MK", 42.00, 21.43), "tirana": ("AL", 41.33, 19.82), "pristina": ("XK", 42.66, 21.17), "bern": ("CH", 46.95, 7.45),
    "lausanne": ("CH", 46.52, 6.63), "basel": ("CH", 47.56, 7.59), "graz": ("AT", 47.07, 15.44), "innsbruck": ("AT", 47.27, 11.39), "salzburg": ("AT", 47.80, 13.04),
    "brno": ("CZ", 49.20, 16.61), "ostrava": ("CZ", 49.83, 18.28), "temelin": ("CZ", 49.18, 14.38), "dukovany": ("CZ", 49.09, 16.15), "kosice": ("SK", 48.72, 21.26),
    "wroclaw": ("PL", 51.11, 17.04), "poznan": ("PL", 52.41, 16.93), "katowice": ("PL", 50.26, 19.02), "szczecin": ("PL", 53.43, 14.55), "belchatow": ("PL", 51.27, 19.33),
    "debrecen": ("HU", 47.53, 21.63), "maribor": ("SI", 46.56, 15.65), "rijeka": ("HR", 45.33, 14.44), "dubrovnik": ("HR", 42.65, 18.09), "novi sad": ("RS", 45.25, 19.85),
    "cluj": ("RO", 46.77, 23.60), "timisoara": ("RO", 45.75, 21.23), "constanta": ("RO", 44.18, 28.63), "cernavoda": ("RO", 44.32, 28.06), "plovdiv": ("BG", 42.14, 24.75),
    "kozloduy": ("BG", 43.75, 23.77), "thessaloniki": ("GR", 40.64, 22.94), "heraklion": ("GR", 35.34, 25.14), "limassol": ("CY", 34.68, 33.04),
    "bologna": ("IT", 44.49, 11.34), "genoa": ("IT", 44.41, 8.93), "palermo": ("IT", 38.12, 13.36), "catania": ("IT", 37.50, 15.09), "trieste": ("IT", 45.65, 13.78),
    "cagliari": ("IT", 39.22, 9.12), "malaga": ("ES", 36.72, -4.42), "zaragoza": ("ES", 41.65, -0.89), "coimbra": ("PT", 40.21, -8.43),
    "nantes": ("FR", 47.22, -1.55), "rennes": ("FR", 48.11, -1.68), "grenoble": ("FR", 45.19, 5.72), "montpellier": ("FR", 43.61, 3.88), "flamanville": ("FR", 49.54, -1.88),
    "gravelines": ("FR", 50.99, 2.13), "cardiff": ("GB", 51.48, -3.18), "liverpool": ("GB", 53.41, -2.99), "sheffield": ("GB", 53.38, -1.47),
    "sizewell": ("GB", 52.21, 1.62), "hinkley point": ("GB", 51.21, -3.13), "galway": ("IE", 53.27, -9.05), "limerick": ("IE", 52.66, -8.63),
    "trondheim": ("NO", 63.43, 10.40), "stavanger": ("NO", 58.97, 5.73), "kristiansand": ("NO", 58.15, 8.00), "tromso": ("NO", 69.65, 18.96), "tromsø": ("NO", 69.65, 18.96),
    "uppsala": ("SE", 59.86, 17.64), "umea": ("SE", 63.83, 20.26), "umeå": ("SE", 63.83, 20.26), "lulea": ("SE", 65.58, 22.15), "luleå": ("SE", 65.58, 22.15),
    "forsmark": ("SE", 60.40, 18.17), "ringhals": ("SE", 57.26, 12.11), "oskarshamn": ("SE", 57.26, 16.45), "odense": ("DK", 55.40, 10.39), "aalborg": ("DK", 57.05, 9.92),
    "tampere": ("FI", 61.50, 23.79), "turku": ("FI", 60.45, 22.27), "oulu": ("FI", 65.01, 25.47), "olkiluoto": ("FI", 61.24, 21.44), "loviisa": ("FI", 60.46, 26.22),
    "tartu": ("EE", 58.38, 26.72), "narva": ("EE", 59.38, 28.19), "daugavpils": ("LV", 55.87, 26.54), "kaunas": ("LT", 54.90, 23.90), "klaipeda": ("LT", 55.71, 21.13),
    "chernihiv": ("UA", 51.49, 31.29), "sumy": ("UA", 50.91, 34.80), "poltava": ("UA", 49.59, 34.55), "kherson": ("UA", 46.64, 32.62), "mykolaiv": ("UA", 46.97, 31.99),
    "vinnytsia": ("UA", 49.23, 28.47),
    # Rest of the world: capitals and grid hubs that recur in power news.
    "tel aviv": ("IL", 32.09, 34.78), "jerusalem": ("IL", 31.77, 35.21), "tehran": ("IR", 35.69, 51.39), "baghdad": ("IQ", 33.31, 44.36), "beirut": ("LB", 33.89, 35.50),
    "damascus": ("SY", 33.51, 36.28), "riyadh": ("SA", 24.71, 46.68), "dubai": ("AE", 25.20, 55.27), "abu dhabi": ("AE", 24.45, 54.38), "doha": ("QA", 25.29, 51.53),
    "cairo": ("EG", 30.04, 31.24), "tripoli": ("LY", 32.89, 13.19), "algiers": ("DZ", 36.75, 3.06), "casablanca": ("MA", 33.57, -7.59), "lagos": ("NG", 6.52, 3.38),
    "abuja": ("NG", 9.08, 7.40), "accra": ("GH", 5.60, -0.19), "nairobi": ("KE", -1.29, 36.82), "addis ababa": ("ET", 8.98, 38.76), "johannesburg": ("ZA", -26.20, 28.05),
    "cape town": ("ZA", -33.92, 18.42), "pretoria": ("ZA", -25.75, 28.19), "harare": ("ZW", -17.83, 31.05), "new york": ("US", 40.71, -74.01), "washington": ("US", 38.90, -77.04),
    "houston": ("US", 29.76, -95.37), "los angeles": ("US", 34.05, -118.24), "san francisco": ("US", 37.77, -122.42),
    "chicago": ("US", 41.88, -87.63), "boston": ("US", 42.36, -71.06), "toronto": ("CA", 43.65, -79.38),
    "montreal": ("CA", 45.50, -73.57), "vancouver": ("CA", 49.28, -123.12), "mexico city": ("MX", 19.43, -99.13),
    "havana": ("CU", 23.11, -82.37), "san juan": ("PR", 18.47, -66.11), "caracas": ("VE", 10.48, -66.90), "bogota": ("CO", 4.71, -74.07), "quito": ("EC", -0.18, -78.47),
    "lima": ("PE", -12.05, -77.04), "buenos aires": ("AR", -34.60, -58.38), "são paulo": ("BR", -23.55, -46.63), "sao paulo": ("BR", -23.55, -46.63), "rio de janeiro": ("BR", -22.91, -43.17),
    "brasilia": ("BR", -15.79, -47.88), "karachi": ("PK", 24.86, 67.01), "lahore": ("PK", 31.55, 74.34), "islamabad": ("PK", 33.68, 73.05), "new delhi": ("IN", 28.61, 77.21),
    "delhi": ("IN", 28.70, 77.10), "mumbai": ("IN", 19.08, 72.88), "bengaluru": ("IN", 12.97, 77.59), "chennai": ("IN", 13.08, 80.27), "dhaka": ("BD", 23.81, 90.41),
    "colombo": ("LK", 6.93, 79.85), "beijing": ("CN", 39.90, 116.40), "shanghai": ("CN", 31.23, 121.47), "shenzhen": ("CN", 22.54, 114.06), "hong kong": ("CN", 22.32, 114.17),
    "taipei": ("TW", 25.03, 121.57), "tokyo": ("JP", 35.68, 139.69), "osaka": ("JP", 34.69, 135.50), "fukushima": ("JP", 37.42, 141.03), "seoul": ("KR", 37.57, 126.98),
    "hanoi": ("VN", 21.03, 105.85), "ho chi minh city": ("VN", 10.82, 106.63), "bangkok": ("TH", 13.76, 100.50), "kuala lumpur": ("MY", 3.14, 101.69), "jakarta": ("ID", -6.21, 106.85),
    "manila": ("PH", 14.60, 120.98), "sydney": ("AU", -33.87, 151.21), "melbourne": ("AU", -37.81, 144.96), "brisbane": ("AU", -27.47, 153.03),
    "adelaide": ("AU", -34.93, 138.60), "auckland": ("NZ", -36.85, 174.76), "wellington": ("NZ", -41.29, 174.78),
}

#: States, provinces and islands: placed at their centre with ``region`` precision (a wide marker), never as a city.
SUBNATIONAL: dict[str, tuple[str, float, float]] = {
    "texas": ("US", 31.00, -99.90),
    "california": ("US", 36.80, -119.40),
    "florida": ("US", 27.80, -81.70),
    "north carolina": ("US", 35.60, -79.40),
    "ontario": ("CA", 50.00, -85.00),
    "quebec": ("CA", 52.90, -73.50),
    "sicily": ("IT", 37.60, 14.02),
    "sardinia": ("IT", 40.12, 9.01),
    "crete": ("GR", 35.24, 24.81),
    "bornholm": ("DK", 55.10, 14.92),
}


#: The countries of the European map (europe-v1): the ENTSO-E area with Great Britain, Ukraine and Moldova.
EUROPE = frozenset({
    "AL", "AT", "BA", "BE", "BG", "CH", "CY", "CZ", "DE", "DK", "EE", "ES", "FI", "FR", "GB", "GR", "HR", "HU", "IE", "IS", "IT", "LT", "LU", "LV",
    "MD", "ME", "MK", "MT", "NL", "NO", "PL", "PT", "RO", "RS", "SE", "SI", "SK", "UA", "XK",
})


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
    # A city counts unless another country is named before it and the city's own country is never named
    # ("Costa Rica study ... Barcelona workshop"): then the city is context, not the subject.
    if best_city and countries and countries[0][0] < best_city[0] and best_city[2] not in mentioned:
        best_city = None
    if best_city:
        _, city, cc, lat, lon = best_city
        return {"country": cc, "region": city.title(), "lat": lat, "lon": lon, "geo_precision": "city", "countries": sorted(set(mentioned) | {cc})}
    sub = min(((p, n) for n in SUBNATIONAL if (p := _find(n, low)) >= 0), default=None)
    if sub:
        cc, lat, lon = SUBNATIONAL[sub[1]]
        return {"country": cc, "region": sub[1].title(), "lat": lat, "lon": lon, "geo_precision": "region", "countries": sorted(set(mentioned) | {cc})}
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
