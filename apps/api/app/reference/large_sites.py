"""Curated public reference: large electricity consumers and well-known data centres in Belgium (``large-sites-v1``).

Why curated: there is no open, site-level list of Belgium's largest electricity users. Elia does not
publish its directly connected grid users, and companies rarely publish a site's electricity use.
Synergrid's statistics give only the total: large industrial clients on the Elia grid used about
27 TWh in 2015 (including self-generation).

So this list names sites that are publicly known as large energy-intensive operations (refineries,
steam crackers, steel, non-ferrous metals, LNG, chlor-alkali, hyperscale data centres) and says
what is and is not known about each:

- ``demand``: always ``None`` here; no figure is invented. The card says "demand not published".
- ``location``: approximate site centre, placed by hand from public maps (about ±2 km).
- ``basis``: why the site is on the list, in one line.

The data-centre rows are also the fallback for the OpenStreetMap layer: they are shown only while
no OSM snapshot exists, so the layer is never empty, and they say they are curated.
"""

from __future__ import annotations

VERSION = "large-sites-v1"
AS_OF = "2026-12-09"
AGGREGATE_NOTE = ("Large industrial clients on the Elia grid used about 27 TWh in 2015, including self-generation "
                  "(Synergrid statistics). Site-level demand is not published.")
SYNERGRID = "https://www.synergrid.be/"

#: name, operator, sector, lat, lon, basis, reference url
CONSUMERS: list[tuple[str, str, str, float, float, str, str]] = [
    ("BASF Antwerp Verbund site", "BASF", "Chemicals (steam cracker)", 51.285, 4.300, "Largest chemical production site in Belgium; steam cracker and integrated chemical units.", "https://www.basf.com/be/en/who-we-are/sites/antwerp"),
    ("ArcelorMittal Gent", "ArcelorMittal", "Steel", 51.170, 3.800, "Integrated steelworks (blast furnaces, hot and cold rolling) in the port of Ghent.", "https://belgium.arcelormittal.com/"),
    ("TotalEnergies Antwerp refinery and petrochemicals", "TotalEnergies", "Refining and petrochemicals", 51.330, 4.290, "Large refinery and petrochemical platform in the port of Antwerp.", "https://totalenergies.be/"),
    ("ExxonMobil Antwerp refinery", "ExxonMobil", "Refining", 51.265, 4.360, "Refinery in the port of Antwerp.", "https://www.exxonmobil.be/"),
    ("INEOS Lillo and Zwijndrecht", "INEOS", "Chemicals", 51.300, 4.290, "Several INEOS chemical plants in the port of Antwerp; Project One cracker under construction nearby.", "https://www.ineos.com/"),
    ("Borealis Kallo / Zandvliet", "Borealis", "Petrochemicals", 51.265, 4.270, "Propane dehydrogenation and polyolefin plants on the left bank of the Scheldt.", "https://www.borealisgroup.com/"),
    ("Evonik Antwerp", "Evonik", "Chemicals", 51.305, 4.305, "Large Evonik production site in the port of Antwerp.", "https://www.evonik.com/"),
    ("Covestro Antwerp", "Covestro", "Chemicals", 51.315, 4.300, "Polyurethane raw materials (MDI) production site.", "https://www.covestro.com/"),
    ("Nyrstar Balen", "Nyrstar", "Non-ferrous metals (zinc electrolysis)", 51.180, 5.160, "Zinc smelter; electrolysis makes it one of the most electricity-intensive sites in Flanders.", "https://www.nyrstar.com/"),
    ("Umicore Hoboken", "Umicore", "Non-ferrous metals (precious metals refining)", 51.170, 4.350, "Precious-metal recycling and refining complex.", "https://www.umicore.com/"),
    ("Aperam Genk", "Aperam", "Stainless steel (electric arc furnace)", 51.000, 5.530, "Stainless steel melt shop with electric arc furnace.", "https://www.aperam.com/"),
    ("Aperam Châtelet", "Aperam", "Stainless steel (electric arc furnace)", 50.405, 4.520, "Stainless steel melt shop with electric arc furnace.", "https://www.aperam.com/"),
    ("Solvay / Inovyn Jemeppe-sur-Sambre", "Inovyn", "Chemicals (chlor-alkali electrolysis)", 50.450, 4.660, "Chlor-alkali electrolysis and PVC site.", "https://www.inovyn.com/"),
    ("Fluxys LNG terminal Zeebrugge", "Fluxys", "LNG terminal", 51.340, 3.210, "LNG import terminal; regasification and boil-off compression.", "https://www.fluxys.com/"),
]

#: name, operator, status, lat, lon, reference url
DATA_CENTRES: list[tuple[str, str, str, float, float, str]] = [
    ("Google St. Ghislain", "Google", "operating", 50.470, 3.870, "https://www.google.com/about/datacenters/locations/st-ghislain/"),
    ("Google Farciennes", "Google", "construction", 50.425, 4.545, "https://www.datacenterdynamics.com/en/news/google-breaks-ground-on-second-belgian-data-center-campus-worth-1bn/"),
    ("LCL Brussels-North (Diegem)", "LCL", "operating", 50.890, 4.440, "https://www.lcl.be/"),
    ("Digital Realty (Interxion) Brussels", "Digital Realty", "operating", 50.880, 4.470, "https://www.digitalrealty.be/"),
]

_COMMON = {"data_origin": "public_reference", "location": "approximate (±2 km)", "demand": None}


def consumers() -> dict:
    feats = [{"type": "Feature", "geometry": {"type": "Point", "coordinates": [lon, lat]},
              "properties": {"id": f"site:{i}", "name": n, "operator": op, "sector": sec, "basis": basis, "url": url, "country": "BE", "source": "Curated (public reference)"} | _COMMON}
             for i, (n, op, sec, lat, lon, basis, url) in enumerate(CONSUMERS)]
    return {"type": "FeatureCollection", "features": feats, "version": VERSION, "as_of": AS_OF, "available": True,
            "source": {"label": "Curated public reference", "url": SYNERGRID, "license": "GRIDEYE curation of public company information"},
            "definition": "Publicly known large energy-intensive sites in Belgium. Inclusion is by sector and public description, not by measured demand: "
                          "site-level electricity use is not published. " + AGGREGATE_NOTE,
            "note": None}


def data_centre_fallback() -> list[dict]:
    return [{"type": "Feature", "geometry": {"type": "Point", "coordinates": [lon, lat]},
             "properties": {"id": f"curated-dc:{i}", "name": n, "operator": op, "country": "BE", "status": st, "mw": None, "url": url,
                            "source": "Curated (public reference)"} | _COMMON}
            for i, (n, op, st, lat, lon, url) in enumerate(DATA_CENTRES)]
