"""Major places in and around the Elia and 50Hertz area, with approximate public coordinates.

Port of the reference project's `infra/places.py` and of `resolve_place` in `infra/ai_tools.py`
(TASKS.md T5.7). The drafter uses it to put a new load at a place that a text names ("near
Antwerp"). The coordinates only place a load at the nearest substation of the model.
"""

from __future__ import annotations

from typing import NamedTuple

from engine.grid.network import network


class Place(NamedTuple):
    name: str
    lat: float
    lon: float


PLACES: list[tuple[str, float, float]] = [
    ("Brussels", 50.85, 4.35),
    ("Antwerp", 51.22, 4.40),
    ("Ghent", 51.05, 3.72),
    ("Bruges", 51.21, 3.22),
    ("Zeebrugge", 51.33, 3.20),
    ("Liège", 50.63, 5.57),
    ("Charleroi", 50.41, 4.44),
    ("Namur", 50.47, 4.87),
    ("Mons", 50.45, 3.95),
    ("Hasselt", 50.93, 5.34),
    ("Leuven", 50.88, 4.70),
    ("Kortrijk", 50.83, 3.27),
    ("Mechelen", 51.03, 4.48),
    ("Arlon", 49.68, 5.82),
    ("Doel", 51.32, 4.26),
    ("Tihange", 50.53, 5.27),
    ("Luxembourg", 49.61, 6.13),
    ("Amsterdam", 52.37, 4.90),
    ("Rotterdam", 51.92, 4.48),
    ("The Hague", 52.08, 4.30),
    ("Utrecht", 52.09, 5.12),
    ("Eindhoven", 51.44, 5.48),
    ("Groningen", 53.22, 6.57),
    ("Arnhem", 51.98, 5.91),
    ("Maastricht", 50.85, 5.69),
    ("Borssele", 51.43, 3.73),
    ("Eemshaven", 53.44, 6.83),
    ("Zwolle", 52.52, 6.08),
    ("Paris", 48.86, 2.35),
    ("Lille", 50.63, 3.06),
    ("Dunkirk", 51.03, 2.38),
    ("Gravelines", 51.01, 2.13),
    ("Reims", 49.26, 4.03),
    ("Metz", 49.12, 6.18),
    ("Nancy", 48.69, 6.18),
    ("Strasbourg", 48.57, 7.75),
    ("Mulhouse", 47.75, 7.34),
    ("Lyon", 45.76, 4.84),
    ("Marseille", 43.30, 5.37),
    ("Nice", 43.70, 7.27),
    ("Toulouse", 43.60, 1.44),
    ("Bordeaux", 44.84, -0.58),
    ("Nantes", 47.22, -1.55),
    ("Rennes", 48.11, -1.68),
    ("Brest", 48.39, -4.49),
    ("Caen", 49.18, -0.37),
    ("Rouen", 49.44, 1.10),
    ("Le Havre", 49.49, 0.11),
    ("Amiens", 49.89, 2.30),
    ("Orléans", 47.90, 1.91),
    ("Tours", 47.39, 0.69),
    ("Dijon", 47.32, 5.04),
    ("Besançon", 47.24, 6.02),
    ("Grenoble", 45.19, 5.72),
    ("Clermont-Ferrand", 45.78, 3.08),
    ("Limoges", 45.83, 1.26),
    ("Montpellier", 43.61, 3.88),
    ("Avignon", 43.95, 4.81),
    ("Poitiers", 46.58, 0.34),
    ("Le Mans", 48.00, 0.20),
    ("Cattenom", 49.41, 6.24),
    ("Chooz", 50.09, 4.79),
    ("Flamanville", 49.54, -1.88),
    ("Perpignan", 42.70, 2.90),
    ("Berlin", 52.52, 13.40),
    ("Hamburg", 53.55, 10.00),
    ("Munich", 48.14, 11.58),
    ("Cologne", 50.94, 6.96),
    ("Frankfurt", 50.11, 8.68),
    ("Stuttgart", 48.78, 9.18),
    ("Düsseldorf", 51.23, 6.78),
    ("Dortmund", 51.51, 7.47),
    ("Essen", 51.46, 7.01),
    ("Leipzig", 51.34, 12.37),
    ("Dresden", 51.05, 13.74),
    ("Hanover", 52.38, 9.73),
    ("Nuremberg", 49.45, 11.08),
    ("Bremen", 53.08, 8.80),
    ("Rostock", 54.09, 12.10),
    ("Kiel", 54.32, 10.14),
    ("Lübeck", 53.87, 10.69),
    ("Magdeburg", 52.13, 11.63),
    ("Erfurt", 50.98, 11.03),
    ("Kassel", 51.31, 9.48),
    ("Mannheim", 49.49, 8.47),
    ("Karlsruhe", 49.01, 8.40),
    ("Freiburg", 47.99, 7.84),
    ("Augsburg", 48.37, 10.90),
    ("Regensburg", 49.01, 12.10),
    ("Ingolstadt", 48.77, 11.43),
    ("Würzburg", 49.79, 9.95),
    ("Saarbrücken", 49.24, 7.00),
    ("Trier", 49.75, 6.64),
    ("Koblenz", 50.36, 7.59),
    ("Aachen", 50.78, 6.08),
    ("Münster", 51.96, 7.63),
    ("Osnabrück", 52.28, 8.05),
    ("Bielefeld", 52.02, 8.53),
    ("Brunswick", 52.27, 10.52),
    ("Göttingen", 51.54, 9.93),
    ("Halle", 51.48, 11.97),
    ("Chemnitz", 50.83, 12.92),
    ("Cottbus", 51.76, 14.33),
    ("Frankfurt (Oder)", 52.34, 14.55),
    ("Schwerin", 53.63, 11.41),
    ("Stralsund", 54.31, 13.09),
    ("Wilhelmshaven", 53.53, 8.11),
    ("Emden", 53.37, 7.21),
    ("Flensburg", 54.79, 9.44),
    ("Brunsbüttel", 53.90, 9.14),
    ("Ulm", 48.40, 9.99),
    ("Passau", 48.57, 13.43),
    ("Zurich", 47.37, 8.54),
    ("Basel", 47.56, 7.59),
    ("Bern", 46.95, 7.45),
    ("Geneva", 46.20, 6.14),
    ("Lausanne", 46.52, 6.63),
    ("Lucerne", 47.05, 8.31),
    ("Chur", 46.85, 9.53),
    ("Vienna", 48.21, 16.37),
    ("Linz", 48.31, 14.29),
    ("Salzburg", 47.81, 13.06),
    ("Innsbruck", 47.27, 11.40),
    ("Graz", 47.07, 15.44),
    ("Klagenfurt", 46.62, 14.31),
    ("Prague", 50.08, 14.44),
    ("Brno", 49.20, 16.61),
    ("Plzeň", 49.75, 13.38),
    ("Ostrava", 49.82, 18.26),
    ("České Budějovice", 48.97, 14.47),
    ("Ústí nad Labem", 50.66, 14.03),
    ("Copenhagen", 55.68, 12.57),
    ("Aarhus", 56.16, 10.20),
    ("Odense", 55.40, 10.39),
    ("Aalborg", 57.05, 9.92),
    ("Esbjerg", 55.48, 8.45),
    ("Warsaw", 52.23, 21.01),
    ("Poznań", 52.41, 16.93),
    ("Wrocław", 51.11, 17.03),
    ("Szczecin", 53.43, 14.55),
    ("Gdańsk", 54.35, 18.65),
    ("Katowice", 50.26, 19.02),
    ("Łódź", 51.76, 19.46),
    ("Bydgoszcz", 53.12, 18.01),
    ("Zielona Góra", 51.94, 15.51),
    ("Opole", 50.67, 17.93),
    ("London", 51.51, -0.13),
    ("Birmingham", 52.49, -1.89),
    ("Manchester", 53.48, -2.24),
    ("Leeds", 53.80, -1.55),
    ("Bristol", 51.45, -2.59),
    ("Southampton", 50.90, -1.40),
    ("Newcastle", 54.98, -1.61),
    ("Glasgow", 55.86, -4.25),
    ("Edinburgh", 55.95, -3.19),
    ("Norwich", 52.63, 1.30),
    ("Dover", 51.13, 1.31),
    ("Cardiff", 51.48, -3.18),
    ("Plymouth", 50.38, -4.14),
    ("Hull", 53.74, -0.33),
    ("Nottingham", 52.95, -1.15),
    ("Liverpool", 53.41, -2.98),
    ("Sheffield", 53.38, -1.47),
    ("Ipswich", 52.06, 1.16),
    ("Milan", 45.46, 9.19),
    ("Turin", 45.07, 7.69),
    ("Venice", 45.44, 12.32),
    ("Ljubljana", 46.05, 14.51),
]


def resolve_place(text: str) -> Place | None:
    """A known place first, then a substation of the model with this text in its name, then a
    known place that contains the text."""
    query = text.strip().lower()
    if not query:
        return None
    for name, lat, lon in PLACES:
        if name.lower() == query:
            return Place(name, lat, lon)
    net = network()
    for b in net.bus_ids:
        bus = net.buses[b]
        if bus["symbol"] != "joint" and query in bus["name"].lower():
            return Place(bus["name"], bus["lat"], bus["lon"])
    for name, lat, lon in PLACES:
        if query in name.lower():
            return Place(name, lat, lon)
    return None
