"""Planned Elia Group grid infrastructure (Belgium and 50Hertz) that GRIDEYE tracks (``grid-projects-v1``).

Public reference only: names, a short public description, the stage as publicly reported and where
to check it. No budgets, dates or progress figures are stated here, because they change and must
come from the source. Coordinates are approximate and only place the project on the map.
"""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..core.clock import utcnow
from ..core.models import Event

VERSION = "grid-projects-v1"
AS_OF = "2026-12-05"

ELIA_PROJECTS = "https://www.elia.be/en/infrastructure-and-projects"
TYNDP = "https://tyndp.entsoe.eu/"
FIFTYHERTZ_PROJECTS = "https://www.50hertz.com/en/"
PCI = "https://energy.ec.europa.eu/topics/infrastructure/projects-common-interest-and-projects-mutual-interest_en"

#: key, name, kind, stage (as publicly reported), description, search terms, lat, lon, references
PROJECTS = [
    {"key": "princess-elisabeth-island", "name": "Princess Elisabeth Island", "kind": "offshore_hub", "stage": "construction",
     "description": "Artificial energy island in the Princess Elisabeth Zone, about 45 km off the Belgian coast, to bundle up to 3.5 GW of new offshore wind "
                    "and serve as the landing point for future hybrid interconnectors. The island is being built; the HVDC part was put under review "
                    "by Elia after cost increases.",
     "terms": ["Princess Elisabeth", "Prinses Elisabeth", "Princesse Elisabeth", "energy island"], "lat": 51.60, "lon": 2.55, "refs": [ELIA_PROJECTS, TYNDP, PCI]},
    {"key": "ventilus", "name": "Ventilus", "kind": "onshore_line", "stage": "permitting",
     "description": "New 380 kV connection through West Flanders to carry offshore wind power from the coast inland. Permits and appeals are the items to watch.",
     "terms": ["Ventilus", "hoogspanningsstation Gezelle", "station Gezelle", "Gezelle substation"], "lat": 51.0, "lon": 3.1, "refs": [ELIA_PROJECTS, TYNDP]},
    {"key": "boucle-du-hainaut", "name": "Boucle du Hainaut", "kind": "onshore_line", "stage": "permitting",
     "description": "New 380 kV line across Hainaut (Avelgem to Courcelles) to close the high-voltage loop in Wallonia and take more renewable power. "
                    "Walloon permit decisions and local opposition are the items to watch.",
     "terms": ["Boucle du Hainaut"], "lat": 50.55, "lon": 3.9, "refs": [ELIA_PROJECTS, TYNDP]},
    {"key": "nautilus", "name": "Nautilus", "kind": "interconnector", "stage": "planning",
     "description": "Proposed second Belgium to Great Britain interconnector with National Grid, planned as a hybrid link that also connects offshore wind via the energy island.",
     "terms": ["Nautilus interconnector", "Nautilus"], "lat": 51.45, "lon": 2.4, "refs": [ELIA_PROJECTS, TYNDP, PCI]},
    {"key": "tritonlink", "name": "TritonLink", "kind": "interconnector", "stage": "planning",
     "description": "Proposed hybrid interconnector between Belgium and Denmark with Energinet, linking the Princess Elisabeth Island to Danish offshore wind.",
     "terms": ["TritonLink", "Triton Link"], "lat": 51.7, "lon": 2.7, "refs": [ELIA_PROJECTS, TYNDP, PCI]},
    {"key": "suedostlink", "name": "SuedOstLink", "kind": "onshore_hvdc", "stage": "construction", "operator": "50Hertz / TenneT",
     "description": "Underground HVDC link from Wolmirstedt (Saxony-Anhalt) to Isar (Bavaria), built by 50Hertz and TenneT to carry northern wind power south. "
                    "Land access, landowner agreements and court cases along the route are the items to watch.",
     "terms": ["SuedOstLink", "SüdOstLink", "Südostlink"], "lat": 51.0, "lon": 12.1, "refs": [FIFTYHERTZ_PROJECTS, TYNDP, PCI]},
]

STAGES = ("planning", "permitting", "procurement", "construction", "commissioning", "operational")


def tracked(db: Session, org_id: int, days: int = 90) -> dict:
    """The tracked projects with the latest market events that mention them."""
    since = utcnow() - timedelta(days=days)
    out = []
    for pr in PROJECTS:
        cond = or_(*[Event.title.ilike(f"%{t}%") for t in pr["terms"]], *[Event.summary.ilike(f"%{t}%") for t in pr["terms"]])
        evs = db.scalars(select(Event).where(Event.org_id == org_id, Event.is_noise.is_(False), Event.first_published_at >= since, cond)
                         .order_by(Event.first_published_at.desc()).limit(25)).unique().all()
        out.append({k: v for k, v in pr.items() if k != "terms"} | {
            "data_origin": "public_reference", "events": len(evs),
            "latest": [{"id": e.id, "title": e.title, "status": e.status, "priority": e.priority, "published_at": e.first_published_at.isoformat() if e.first_published_at else None}
                       for e in evs[:3]]})
    return {"version": VERSION, "as_of": AS_OF, "days": days, "projects": out,
            "definition": f"Planned Belgian grid projects (public reference as of {AS_OF}). 'Events' counts market events in the last {days} days whose title or summary names the project. "
                          "Stage is as publicly reported; check the linked sources for current status.",
            "sources": [{"label": "Elia infrastructure projects", "url": ELIA_PROJECTS}, {"label": "ENTSO-E TYNDP", "url": TYNDP}, {"label": "EU PCI/PMI list", "url": PCI}]}
