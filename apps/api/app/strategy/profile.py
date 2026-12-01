"""The organization's strategy profile: competitive landscape, partnership strategy and M&A target segments.

Supplied by the organization itself (December 2026), so it carries ``data_origin = "user"``. It is the
organization's own assessment, not reported fact. Each pillar is matched against current events by linked
company and by keyword, so the Strategy page shows which live and synthetic news touches which segment.
Matching is plain substring/company matching; nothing is scored or ranked by a model.
"""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..core.clock import utcnow
from ..core.models import Company, Event

VERSION = "strategy-profile-v1"
UPDATED = "2026-12-01"

CONTEXT = ("Elia Transmission Belgium and 50Hertz hold natural monopolies in their territories. Competition is for supply-chain capacity "
           "(HVDC cables, transformers), institutional capital, talent and cross-border offshore projects. Regulated TSOs rarely merge across "
           "borders, so M&A runs mainly through WindGrid (international growth) and the digital ventures (re.alto).")

# Each pillar: key, title, description, linked company names (must exist as companies), keywords (case-insensitive substrings).
SECTIONS: list[dict] = [
    {"key": "competitors", "title": "Competitive landscape",
     "intro": "Peers we compete with for supply-chain capacity, capital, talent and offshore projects. Several are also alliance partners (co-opetition).",
     "pillars": [
         {"key": "tennet", "title": "TenneT", "geography": "Netherlands, Germany", "companies": ["TenneT"], "keywords": ["TenneT"],
          "description": "Direct rival in North Sea offshore grid expansion, HVDC supply chain procurement, and German transmission territory."},
         {"key": "national_grid", "title": "National Grid", "geography": "UK, US", "companies": ["National Grid"], "keywords": ["National Grid"],
          "description": "Competes directly with WindGrid for UK subsea interconnectors and US offshore transmission projects (e.g. New York Bight)."},
         {"key": "amprion", "title": "Amprion", "geography": "Germany", "companies": ["Amprion"], "keywords": ["Amprion"],
          "description": "Competes for regulatory talent, capital allocation, and grid equipment within the German market alongside 50Hertz."},
         {"key": "terna", "title": "Terna", "geography": "Italy", "companies": ["Terna"], "keywords": ["Terna "],
          "description": "Major European TSO benchmark competing for institutional infrastructure investors and EU grid funding."},
         {"key": "rte", "title": "RTE", "geography": "France", "companies": ["RTE"], "keywords": ["Réseau de Transport"],
          "description": "Key benchmark for cross-border interconnector capacity and continental grid balancing technologies."},
         {"key": "redeia", "title": "Red Eléctrica (Redeia)", "geography": "Spain", "companies": ["Redeia"], "keywords": ["Redeia", "Red Eléctrica", "Red Electrica"],
          "description": "Peer in high-renewable penetration grid management and international infrastructure investment."},
     ]},
    {"key": "partnerships", "title": "Partnership strategy",
     "intro": "De-risk large CAPEX, secure scarce offshore equipment and accelerate grid digitalization.",
     "pillars": [
         {"key": "co_investors", "title": "Institutional co-investors", "companies": ["CPP Investments", "ATLAS Infrastructure", "BlackRock"],
          "keywords": ["infrastructure fund", "co-invest", "pension fund", "CPP Investments", "ATLAS Infrastructure", "BlackRock", "minority stake"],
          "description": "Long-term infrastructure funds co-fund capital-intensive offshore interconnectors without over-leveraging the regulated balance sheet."},
         {"key": "peer_tsos", "title": "Peer TSOs (co-opetition)", "companies": ["TenneT", "RTE", "Terna", "Amprion", "Swissgrid", "Redeia", "SSEN Transmission"],
          "keywords": ["Grid Innovation Alliance", "multi-purpose interconnector", "HansaLink", "cable repair", "repair vessel", "weather resilience", "weather-resilien"],
          "description": "Grid Innovation Alliance and the Offshore TSO Collaboration: weather-resilience tech, shared subsea cable repair vessels, multi-purpose interconnectors (e.g. HansaLink with SSEN Transmission)."},
         {"key": "emobility_flex", "title": "E-mobility & flexibility providers", "companies": ["Elli"],
          "keywords": ["EV charging", "electric vehicle charging", "demand response", "demand-response", "aggregator", "smart thermostat", "vehicle-to-grid", "V2G", "consumer flexibility"],
          "description": "Building on the work with Volkswagen Group's Elli: EV charging networks, smart thermostat aggregators and industrial demand response, integrated via APIs."},
         {"key": "deeptech", "title": "Deep-tech & grid-enhancing start-ups", "companies": [],
          "keywords": ["digital twin", "grid forecasting", "AI forecasting", "drone inspection", "robotic inspection", "substation inspection", "grid-enhancing", "dynamic line rating", "advanced sensor"],
          "description": "Scouted via Elia Group Innovation: AI grid forecasting, digital twins, autonomous drone and robotic substation inspection, advanced sensors."},
     ]},
    {"key": "m_and_a", "title": "M&A profile & target segments",
     "intro": "Executed mainly through WindGrid and the digital ventures, because regulated TSOs rarely merge across borders.",
     "pillars": [
         {"key": "subsea_interconnectors", "title": "Late-stage subsea interconnector projects", "companies": ["Copenhagen Infrastructure Partners", "CPP Investments"],
          "keywords": ["interconnector", "Tarchon", "HVDC link", "subsea cable", "merchant interconnector"],
          "description": "Permitted or mid-development cross-border HVDC projects linking high-wind regions to demand centres, e.g. the joint acquisition of Tarchon (Germany-UK) from CIP alongside CPP Investments."},
         {"key": "offshore_tx_developers", "title": "Offshore wind transmission developers", "companies": ["energyRe"],
          "keywords": ["offshore transmission", "offshore wind transmission", "transmission rights", "New York Bight", "energyRe"],
          "description": "Strategic minority or joint-venture stakes in developers holding offshore transmission rights in growth markets such as the US East Coast (as with energyRe Giga)."},
         {"key": "grid_edge_saas", "title": "Grid-edge & energy data SaaS", "companies": ["re.alto"],
          "keywords": ["DERMS", "distributed energy resource management", "energy data", "data marketplace", "cybersecurity", "cyber attack", "cyberattack"],
          "description": "Bolt-ons to scale re.alto: B2B energy data marketplaces, DERMS, and cybersecurity firms focused on critical energy infrastructure."},
         {"key": "offshore_om", "title": "Specialized offshore engineering & O&M", "companies": [],
          "keywords": ["subsea survey", "cable monitoring", "predictive maintenance", "Princess Elisabeth", "O&M", "operations and maintenance"],
          "description": "Niche subsea survey, cable-monitoring and predictive-maintenance firms that internalize supply-chain bottlenecks as offshore assets such as Princess Elisabeth Island scale."},
     ]},
]

PRIORITY_ORDER = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}


def _matches(e: Event, company_ids: set[int], keywords: list[str]) -> list[str]:
    """Reasons an event matches a pillar (empty list = no match)."""
    reasons = [f"company: {ec.company.name}" for ec in e.companies if ec.company_id in company_ids]
    text = f"{e.title} {e.summary}".lower()
    reasons += [f"keyword: {k.strip()}" for k in keywords if k.lower() in text]
    return reasons


def build(db: Session, org_id: int, days: int, summarize) -> dict:
    """Profile with linked companies and matching events per pillar (``summarize`` turns an Event into a dict)."""
    companies = {c.name: c for c in db.scalars(select(Company).where(Company.org_id == org_id))}
    since = utcnow() - timedelta(days=days)
    q = (select(Event).options(selectinload(Event.companies))
         .where(Event.org_id == org_id, Event.is_noise.is_(False), Event.superseded_by_id.is_(None), Event.first_published_at >= since))
    events = list(db.scalars(q))
    sections = []
    for s in SECTIONS:
        pillars = []
        for pl in s["pillars"]:
            linked = [companies[n] for n in pl["companies"] if n in companies]
            ids = {c.id for c in linked}
            hits = []
            for e in events:
                why = _matches(e, ids, pl["keywords"])
                if why:
                    hits.append((e, why))
            hits.sort(key=lambda h: (PRIORITY_ORDER.get(h[0].priority, 9), -h[0].relevance))
            pillars.append({**{k: v for k, v in pl.items() if k != "companies"},
                            "companies": [{"id": c.id, "name": c.name, "relationship": c.org_relationship, "data_origin": c.data_origin} for c in linked],
                            "match_count": len(hits),
                            "events": [{**summarize(e), "match_reasons": why} for e, why in hits[:5]]})
        sections.append({"key": s["key"], "title": s["title"], "intro": s["intro"], "pillars": pillars})
    return {"version": VERSION, "updated": UPDATED, "data_origin": "user", "provided_by": "The organization (strategy brief, Dec 2026)",
            "context": CONTEXT, "window_days": days, "events_considered": len(events),
            "matching_note": "An event matches a pillar when it names a linked company or contains one of the pillar's keywords in its title or summary.",
            "sections": sections}
