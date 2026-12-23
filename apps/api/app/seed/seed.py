"""Repeatable seed: ``python -m app.seed.seed [--reset] [--no-replay]``.

Everything internal here is SYNTHETIC demo data for a fictional "Elia Group (synthetic
demo tenant)". Fictional companies carry ``data_origin='synthetic'``. Real public bodies
(Elia, 50Hertz, ENTSO-E, ACER, ...) are included only with basic public reference facts
(``public_reference``) so that live news can be linked to them; no internal records are
attached to real companies.
"""

from __future__ import annotations

import argparse
import os
from datetime import date, timedelta

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from ..auth.access import ALL_ROLE_KEYS, PERMISSION_DESCRIPTIONS, ROLE_PERMISSIONS
from ..auth.service import hash_password
from ..core.clock import utcnow
from ..core.db import Base, get_sessionmaker
from ..core.models import (
    Asset,
    Company,
    CompanyRelationship,
    Contact,
    Employee,
    FollowUpTask,
    InternalDocument,
    Investment,
    KnowledgeEntry,
    Meeting,
    MeetingNote,
    MeetingParticipant,
    Opportunity,
    Organization,
    Permission,
    Project,
    ProjectCompany,
    Role,
    RolePermission,
    Scenario,
    Source,
    UserPreference,
    Watchlist,
    WatchlistItem,
)

DEMO_PASSWORD = os.environ.get("GRIDEYE_DEMO_PASSWORD", "grideye-demo")

ROLES = [
    ("market_intel", "Market Intelligence, Business Development & Partnerships", ["partnership", "market_entry", "acquisition", "contract_award"]),
    ("strategy_finance", "Corporate Strategy, M&A, Investment & Finance", ["acquisition", "investment", "capital_markets"]),
    ("grid_engineering", "Grid Planning, Engineering, Supply Chain & Procurement", ["supply_disruption", "grid_incident", "contract_award", "project_milestone"]),
    ("regulatory", "Regulatory Affairs & Public Policy", ["regulatory"]),
    ("executive", "Executive & Project Management", ["acquisition", "grid_incident", "supply_disruption", "regulatory"]),
    ("innovation", "Innovation & Technology", ["technology", "investment", "partnership"]),
]

EMPLOYEES = [
    # email, name, title, dept, clearance, expertise, admin, extra roles
    ("sophie.laurent@grideye.demo", "Sophie Laurent", "Head of Partnerships & Market Intelligence", "market_intel", "confidential", ["partnerships", "offshore wind", "North Sea market", "HVDC suppliers"], False, []),
    ("pieter.claes@grideye.demo", "Pieter Claes", "M&A and Investment Director", "strategy_finance", "confidential", ["M&A", "valuation", "infrastructure funds", "capital markets"], False, []),
    ("lukas.weber@grideye.demo", "Lukas Weber", "Lead Procurement Engineer, HVDC & Cables", "grid_engineering", "confidential", ["HVDC cables", "procurement", "supplier audits", "Voltaris Cables", "transformers"], False, []),
    ("amelie.dubois@grideye.demo", "Amélie Dubois", "Senior Regulatory Affairs Manager", "regulatory", "internal", ["EU network codes", "tariffs", "CREG", "BNetzA", "consultations"], False, []),
    ("marc.vermeulen@grideye.demo", "Marc Vermeulen", "Chief Strategy Officer (Executive Committee)", "executive", "restricted", ["strategy", "portfolio management", "board reporting"], False, []),
    ("nora.hendriks@grideye.demo", "Nora Hendriks", "Innovation Programme Lead", "innovation", "internal", ["grid-enhancing technologies", "dynamic line rating", "start-up scouting", "battery storage"], False, []),
    ("demo.presenter@grideye.demo", "Demo Presenter", "Hackathon demonstration account (all roles)", "executive", "restricted", ["demonstration"], True, ALL_ROLE_KEYS),
]

# GDELT DOC 2.0 query: grid, interconnector and power-market news naming home-market players.
GDELT_GRID_QUERY = ('("transmission system operator" OR interconnector OR HVDC OR "offshore grid" OR "power grid" OR "grid connection" '
                    'OR Elia OR 50Hertz OR TenneT OR Amprion OR TransnetBW OR "ENTSO-E" OR "National Grid" OR Terna OR Redeia) sourcelang:english')

PUBLIC_COMPANIES = [
    # name, aliases, type, city, country, lat, lon, relationship, description
    ("Elia Group", ["Elia", "Elia Transmission Belgium"], "tso", "Brussels", "BE", 50.86, 4.36, "self", "Belgian transmission system operator group (public reference data only)."),
    ("50Hertz Transmission", ["50Hertz"], "tso", "Berlin", "DE", 52.53, 13.37, "self", "German TSO in the north and east of Germany, part of Elia Group (public reference data only)."),
    # Competitors per the organization's competitive landscape (see COMPETITIVE_LANDSCAPE below).
    ("TenneT", ["TenneT TSO"], "tso", "Arnhem", "NL", 51.98, 5.91, "competitor", "Dutch-German transmission system operator (public reference data only)."),
    ("National Grid", ["National Grid plc", "National Grid Ventures", "National Grid Electricity Transmission"], "tso", "London", "GB", 51.51, -0.12, "competitor", "UK and US electricity transmission owner and interconnector developer (public reference data only)."),
    ("Amprion", [], "tso", "Dortmund", "DE", 51.51, 7.47, "competitor", "German transmission system operator (public reference data only)."),
    ("Terna", ["Terna S.p.A.", "Terna Rete Italia"], "tso", "Rome", "IT", 41.93, 12.47, "competitor", "Italian transmission system operator (public reference data only)."),
    ("RTE", ["Réseau de Transport d'Électricité"], "tso", "Paris", "FR", 48.89, 2.24, "competitor", "French transmission system operator (public reference data only)."),
    ("Redeia", ["Red Eléctrica", "Red Electrica", "Red Eléctrica de España"], "tso", "Alcobendas", "ES", 40.54, -3.64, "competitor", "Spanish transmission system operator group (public reference data only)."),
    ("ENTSO-E", ["European Network of Transmission System Operators for Electricity"], "eu_body", "Brussels", "BE", 50.84, 4.37, "none", "Association of European TSOs (public reference data only)."),
    ("ACER", ["Agency for the Cooperation of Energy Regulators"], "regulator", "Ljubljana", "SI", 46.05, 14.51, "none", "EU agency for energy regulators (public reference data only)."),
    ("European Commission", ["the Commission", "DG ENER"], "eu_body", "Brussels", "BE", 50.84, 4.38, "none", "EU executive (public reference data only)."),
    ("CREG", ["Commission for Electricity and Gas Regulation"], "regulator", "Brussels", "BE", 50.85, 4.36, "none", "Belgian federal energy regulator (public reference data only)."),
    ("BNetzA", ["Bundesnetzagentur"], "regulator", "Bonn", "DE", 50.72, 7.12, "none", "German federal network agency (public reference data only)."),
    # Large generators in the home and neighbouring markets: linked to the public power-plant layer and to live news.
    ("ENGIE", ["Electrabel", "GDF SUEZ", "GDF-SUEZ"], "utility", "Paris", "FR", 48.89, 2.24, "watch", "French utility; owns the Belgian nuclear fleet through Electrabel (public reference data only)."),
    ("RWE", ["RWE Power", "RWE Npower", "RWE AG"], "utility", "Essen", "DE", 51.45, 7.01, "watch", "German utility and offshore wind developer (public reference data only)."),
    ("EDF", ["Électricité de France", "Electricite de France", "British Energy"], "utility", "Paris", "FR", 48.87, 2.30, "watch", "French state-owned utility (public reference data only)."),
    ("Vattenfall", ["Vattenfall Europe"], "utility", "Stockholm", "SE", 59.33, 18.06, "watch", "Swedish state-owned utility with large German and Dutch operations (public reference data only)."),
    ("Ørsted", ["Orsted", "DONG Energy", "Dong Energy"], "developer", "Fredericia", "DK", 55.57, 9.75, "watch", "Danish offshore wind developer (public reference data only)."),
    ("EnBW", ["EnBW Energie Baden-Württemberg"], "utility", "Karlsruhe", "DE", 49.01, 8.40, "watch", "German utility; parent of TransnetBW (public reference data only)."),
    # Group ventures and partners named in the organization's partnership and M&A strategy (Dec 2026).
    ("WindGrid", [], "developer", "Brussels", "BE", 50.86, 4.36, "self", "Elia Group's international growth arm for offshore and interconnector projects (public reference data only)."),
    ("re.alto", ["realto", "re.alto energy"], "startup", "Brussels", "BE", 50.86, 4.36, "self", "Elia Group digital venture: energy data and API marketplace (public reference data only)."),
    ("CPP Investments", ["Canada Pension Plan Investment Board", "CPPIB"], "investor", "Toronto", "CA", 43.65, -79.38, "partner", "Canadian pension investor; co-acquired the Tarchon interconnector project with Elia Group (public reference data only)."),
    ("ATLAS Infrastructure", ["ATLAS Infrastructure Partners"], "investor", "London", "GB", 51.51, -0.13, "partner", "Global listed-infrastructure investor (public reference data only)."),
    ("BlackRock", ["BlackRock Inc", "Global Infrastructure Partners"], "investor", "New York", "US", 40.73, -74.00, "partner", "Asset manager with infrastructure funds (public reference data only)."),
    ("Copenhagen Infrastructure Partners", [], "investor", "Copenhagen", "DK", 55.68, 12.57, "watch", "Infrastructure fund manager; seller of the Tarchon interconnector project (public reference data only)."),
    ("Swissgrid", [], "tso", "Aarau", "CH", 47.39, 8.05, "partner", "Swiss transmission system operator; Grid Innovation Alliance member (public reference data only)."),
    ("SSEN Transmission", ["Scottish and Southern Electricity Networks Transmission", "SSEN"], "tso", "Perth", "GB", 56.40, -3.44, "partner", "Transmission owner in the north of Scotland; HansaLink partner (public reference data only)."),
    ("Elli", ["Volkswagen Group Charging", "Elli Mobility"], "e_mobility", "Berlin", "DE", 52.52, 13.40, "partner", "Volkswagen Group's charging and energy company (public reference data only)."),
    ("energyRe", ["energyRe Giga"], "developer", "New York", "US", 40.75, -73.99, "partner", "US clean energy developer holding offshore transmission rights; Elia Group holds a stake via WindGrid (public reference data only)."),
]

# Competitive landscape supplied by the organization (Dec 2026). Elia Transmission Belgium and 50Hertz are natural
# monopolies at home; competition is for supply-chain capacity (HVDC cables, transformers), institutional capital,
# talent and cross-border offshore projects. The overlap text is the organization's own assessment, not reported fact.
COMPETITIVE_LANDSCAPE = {
    "TenneT": (["NL", "DE"], ["offshore grid", "HVDC", "interconnector"], "Direct rival in North Sea offshore grid expansion, HVDC supply chain procurement, and German transmission territory."),
    "National Grid": (["GB", "US"], ["interconnector", "HVDC", "offshore transmission"], "Competes directly with WindGrid for UK subsea interconnectors and US offshore transmission projects (e.g. New York Bight)."),
    "Amprion": (["DE"], ["transformers", "HVDC", "onshore grid"], "Competes for regulatory talent, capital allocation, and grid equipment within the German market alongside 50Hertz."),
    "Terna": (["IT"], ["HVDC", "interconnector"], "Major European TSO benchmark competing for institutional infrastructure investors and EU grid funding."),
    "RTE": (["FR"], ["interconnector", "balancing"], "Key benchmark for cross-border interconnector capacity and continental grid balancing technologies."),
    "Redeia": (["ES"], ["renewable integration", "interconnector"], "Peer in high-renewable penetration grid management and international infrastructure investment."),
}
COMPETITOR_PROVENANCE = "Company facts: public reference, entered manually; verify before use. Competitive overlap: the organization's own assessment (competitive landscape, Dec 2026)."


def _public_company_fields(name: str, aliases: list[str], ctype: str, city: str, cc: str, lat: float, lon: float, rel: str, desc: str) -> dict:
    f = dict(name=name, aliases=aliases, company_type=ctype, hq_city=city, hq_country=cc, lat=lat, lon=lon, description=desc, org_relationship=rel,
             data_origin="public_reference", provenance="Basic public reference facts entered manually; verify before use.")
    if name in COMPETITIVE_LANDSCAPE:
        countries, tech, overlap = COMPETITIVE_LANDSCAPE[name]
        f.update(countries_active=countries, technologies=tech, description=f"{desc} Competitive overlap: {overlap}", provenance=COMPETITOR_PROVENANCE)
    return f


# GDELT DOC 2.0 query for news on the strategy profile's partner and target segments.
GDELT_STRATEGY_QUERY = ('("Grid Innovation Alliance" OR HansaLink OR Tarchon OR "offshore transmission" OR "multi-purpose interconnector" '
                        'OR DERMS OR "infrastructure fund" OR "subsea cable" OR "demand response" OR WindGrid) sourcelang:english')
# Security Risk Intelligence (risk-taxonomy-v1): threats to grid assets and permit risk on tracked projects, in EN, NL, FR and DE.
GDELT_SECURITY_QUERY = ('(sabotage OR arson OR Brandanschlag OR brandstichting OR "copper theft" OR koperdiefstal OR drones OR cyberattack OR "subsea cable") '
                        '(substation OR pylon OR "power line" OR "power grid" OR Umspannwerk OR Strommast OR Stromnetz OR hoogspanning OR "haute tension") '
                        '(sourcecountry:belgium OR sourcecountry:germany OR sourcecountry:netherlands OR sourcecountry:france)')
GDELT_PERMITS_QUERY = ('(Ventilus OR "Boucle du Hainaut" OR "Princess Elisabeth" OR "Prinses Elisabeth" OR SuedOstLink OR Gezelle OR 50Hertz OR Elia) '
                       '(appeal OR beroep OR recours OR Klage OR protest OR vergunning OR permis OR permit OR Genehmigung OR schorsing)')
# Global Intelligence Map (global-map-v1): grid security and reliability worldwide, not only the home market. English-language
# outlets everywhere; event location comes from the headline (intel/geo.py), never from the outlet's country.
GDELT_GLOBAL_THREATS_QUERY = ('(sabotage OR arson OR attack OR attacked OR cyberattack OR drone OR drones OR explosion OR vandalism OR theft OR missile) '
                              '("power grid" OR substation OR substations OR "power line" OR "power lines" OR "transmission line" OR pylon OR pylons '
                              'OR "power plant" OR "power station" OR "electricity grid" OR "subsea cable" OR "undersea cable" OR interconnector) sourcelang:english')
GDELT_GLOBAL_OUTAGES_QUERY = ('(blackout OR "power outage" OR "power outages" OR "power cut" OR "power cuts" OR "load shedding" OR "grid failure" OR "grid collapse" '
                              'OR "without power" OR "without electricity") sourcelang:english')
GDELT_GLOBAL_WEATHER_QUERY = ('(storm OR hurricane OR typhoon OR cyclone OR wildfire OR heatwave OR flooding OR "ice storm" OR earthquake) '
                              '("power grid" OR "power lines" OR substation OR "without power" OR "power outages" OR "electricity supply" OR utility) sourcelang:english')
# The rest of Europe (europe-v1): the worldwide queries return mostly US news, so the outlets of the other European countries have
# their own two. English only, because the event rules read EN, NL, FR and DE.
_EUROPE_GRID_NEWS = ('(blackout OR "power outage" OR "power cut" OR sabotage OR drone OR cyberattack OR explosion OR storm) '
                     '("power grid" OR substation OR "power line" OR "power plant" OR interconnector OR electricity) sourcelang:english ')
GDELT_EUROPE_NW_QUERY = _EUROPE_GRID_NEWS + ('(sourcecountry:unitedkingdom OR sourcecountry:ireland OR sourcecountry:norway OR sourcecountry:sweden OR sourcecountry:finland '
                                             'OR sourcecountry:denmark OR sourcecountry:estonia OR sourcecountry:latvia OR sourcecountry:lithuania OR sourcecountry:poland)')
GDELT_EUROPE_SE_QUERY = _EUROPE_GRID_NEWS + ('(sourcecountry:spain OR sourcecountry:portugal OR sourcecountry:italy OR sourcecountry:greece OR sourcecountry:romania OR sourcecountry:bulgaria '
                                             'OR sourcecountry:hungary OR sourcecountry:croatia OR sourcecountry:serbia OR sourcecountry:ukraine)')
# Daily threat brief (threat-brief-v2) and the demonstration forecast: one query per analyst section, BE and DE first.
GDELT_DIRECT_ACTION_QUERY = ('(Linksextremisten OR linksextrem OR "far-left" OR anarchist OR anarchists OR Bekennerschreiben OR "claimed responsibility" '
                             'OR Brandanschlag OR sabotage OR "Extinction Rebellion" OR "Code Rouge" OR "Letzte Generation") '
                             '(sourcecountry:belgium OR sourcecountry:germany OR sourcecountry:netherlands)')
GDELT_HYBRID_QUERY = ('(drone OR drones OR "spy ship" OR "shadow fleet" OR "undersea cable" OR "subsea cable" OR cyberattack OR espionage OR "hybrid attack") '
                      '(Belgium OR Germany OR "North Sea" OR Baltic OR Netherlands) sourcelang:english')
GDELT_GEOPOLITICS_QUERY = ('(NATO OR Ukraine OR Russia OR Iran) (Belgium OR Germany OR Europe) (threat OR attack OR missile OR sabotage OR "threat level") '
                           'sourcelang:english')
GDELT_ME_TRAVEL_QUERY = ('(airspace OR flights OR "travel advice" OR evacuation OR embassy OR airport) '
                         '(Israel OR Iran OR Lebanon OR Qatar OR Dubai OR Jordan OR Iraq OR "Middle East") sourcelang:english')
GDELT_PROTESTS_QUERY = ('(protest OR demonstration OR betoging OR manifestation OR Demo OR Kundgebung OR strike OR staking OR "grève") '
                        '(Brussels OR Bruxelles OR Brussel OR Berlin)')
#: The 50Hertz control area (eastern Germany and Hamburg), in German, so the brief covers the whole Elia Group footprint.
GDELT_50HZ_QUERY = ('(Brandanschlag OR Sabotage OR Anschlag OR Stromausfall OR Drohne OR Drohnen OR Blockade OR Linksextremisten) '
                    '(Berlin OR Brandenburg OR Hamburg OR Sachsen OR Thüringen OR Mecklenburg OR "Sachsen-Anhalt" OR Leipzig OR Dresden OR Rostock '
                    'OR Magdeburg OR Lubmin) sourcecountry:germany')
GDELT_TERMS = "GDELT DOC 2.0 API: free and open; cite the GDELT Project. Headlines and links only; each outlet's own terms apply to the article."
#: GDELT rate-limits shared cloud IPs (HTTP 429 seen on 2026-12-05): each query runs every 3 h, one query per refresh.
GDELT_INTERVAL = 180
GDELT_SOURCES = [
    ("gdelt-grid-news", "GDELT: European grid and power news", GDELT_GRID_QUERY),
    ("gdelt-strategy", "GDELT: partner and M&A target segments", GDELT_STRATEGY_QUERY),
    ("gdelt-grid-security", "GDELT: sabotage, theft, drone and cyber threats to grid assets (BE, NL, DE, FR)", GDELT_SECURITY_QUERY),
    ("gdelt-project-permits", "GDELT: permits, appeals and opposition on Elia Group projects (all languages)", GDELT_PERMITS_QUERY),
    ("gdelt-global-grid-threats", "GDELT: attacks, sabotage, drones and cyber incidents on power grids worldwide", GDELT_GLOBAL_THREATS_QUERY),
    ("gdelt-global-outages", "GDELT: blackouts and large power outages worldwide", GDELT_GLOBAL_OUTAGES_QUERY),
    ("gdelt-global-weather", "GDELT: storms, wildfires and other extreme weather hitting power grids worldwide", GDELT_GLOBAL_WEATHER_QUERY),
    ("gdelt-europe-north-west", "GDELT: grid outages, attacks and storms in the British Isles, the Nordics, the Baltics and Poland", GDELT_EUROPE_NW_QUERY),
    ("gdelt-europe-south-east", "GDELT: grid outages, attacks and storms in southern and south-eastern Europe", GDELT_EUROPE_SE_QUERY),
    ("gdelt-brief-direct-action", "GDELT: far-left extremism, sabotage and direct action (BE, DE, NL)", GDELT_DIRECT_ACTION_QUERY),
    ("gdelt-brief-hybrid", "GDELT: drones, spy ships, subsea cables, cyber and espionage around BE and DE", GDELT_HYBRID_QUERY),
    ("gdelt-brief-geopolitics", "GDELT: war and geopolitics affecting security in Belgium and Germany", GDELT_GEOPOLITICS_QUERY),
    ("gdelt-brief-me-travel", "GDELT: Middle East airspace, flights and travel advice", GDELT_ME_TRAVEL_QUERY),
    ("gdelt-protests-bru-ber", "GDELT: protests, demonstrations and strikes in Brussels and Berlin", GDELT_PROTESTS_QUERY),
    ("gdelt-brief-50hertz-area", "GDELT: arson, sabotage, outages, drones and blockades in the 50Hertz area (eastern Germany, Hamburg)", GDELT_50HZ_QUERY),
]

EU_REUSE = ("EU institution website: reuse authorised provided the source is acknowledged (Commission Decision 2011/833/EU). "
            "Headlines and summaries only, linked to the original.")
#: Official regulatory feeds (verified 2026-12-01 to return valid RSS): (key, name, publisher, category, url).
OFFICIAL_FEEDS = [
    ("acer-news", "ACER news", "ACER (EU Agency for the Cooperation of Energy Regulators)", "regulator", "https://www.acer.europa.eu/rss.xml"),
    ("ec-energy-news", "European Commission: Energy news", "European Commission, DG Energy", "eu_institution", "https://energy.ec.europa.eu/node/2/rss_en"),
    ("ec-energy-publications", "European Commission: Energy publications", "European Commission, DG Energy", "eu_institution", "https://energy.ec.europa.eu/node/3/rss_en"),
]

PRESS_TERMS = ("Official newsroom page without a feed: headlines and links only, read at most hourly and only where the site's "
               "robots.txt allows it. The full release stays on the publisher's site.")
#: Official newsrooms with no RSS feed: (key, name, publisher, category, listing url, why inactive or None).
#: Checked live on 2026-12-02: both Elia sites answer automated clients with HTTP 403 (respected, not worked
#: around) and Amprion's list is rendered by script, so all three stay switched off until a feed or API exists.
OFFICIAL_NEWSROOMS = [
    ("elia-group-press", "Elia Group press releases", "Elia Group", "official_company", "https://www.eliagroup.eu/press", "Site refuses automated clients (HTTP 403)."),
    ("elia-press", "Elia (Belgium) press releases", "Elia Transmission Belgium", "tso", "https://www.elia.be/press", "Site refuses automated clients (HTTP 403)."),
    ("amprion-press", "Amprion press releases", "Amprion", "tso", "https://www.amprion.net/Press/Press-Releases/Press-Releases.html", "Headlines are rendered by script; none in the page HTML."),
    # Checked live on 2026-12-05: both answer automated clients with HTTP 403 (respected). GDELT queries cover them.
    ("tennet-news", "TenneT news", "TenneT", "tso", "https://www.tennet.eu/news", "Site refuses automated clients (HTTP 403)."),
    ("nationalgrid-press", "National Grid press releases", "National Grid", "tso", "https://www.nationalgrid.com/media-centre/press-releases", "Site refuses automated clients (HTTP 403)."),
]

TED_TERMS = ("TED (Tenders Electronic Daily), EU Publications Office: public procurement notices, free reuse with acknowledgement "
             "of the source (EU legal notice). Notice title, buyer and link only; the notice stays on TED.")
#: Grid-equipment tenders and awards: power cables, transformers, switchgear and power-line works, buyers in BE, DE, NL, FR.
TED_GRID_QUERY = "classification-cpv IN (31321000 31170000 31214000 45231400) AND organisation-country-buyer IN (BEL DEU NLD FRA)"
#: Further primary sources from the data-source catalogue (Dec 2026): (key, name, publisher, category, adapter, url, trust tier, minutes, terms).
NEWS_TERMS = ("Public news feed published by the outlet for syndication: headline, summary and link only; the article stays on the "
              "outlet's site. Read at most every 30 minutes.")
#: General news feeds for the daily threat brief (threat-brief-v2). GDELT rate-limits cloud IPs, so these carry the
#: security, protest and geopolitics news for Brussels and Berlin directly. The brief's section rules pick what matters.
BRIEF_NEWS_FEEDS = [
    ("brusselstimes-news", "The Brussels Times (Belgium news)", "The Brussels Times", "news", "rss", "https://www.brusselstimes.com/feed", 2, 30, NEWS_TERMS),
    ("politico-europe", "POLITICO Europe", "POLITICO Europe", "news", "rss", "https://www.politico.eu/feed/", 2, 30, NEWS_TERMS),
    ("rbb24-news", "rbb24 (Berlin and Brandenburg news)", "rbb24", "news", "rss", "https://www.rbb24.de/aktuell/index.xml/feed=rss.xml", 2, 30, NEWS_TERMS),
    ("vrt-nws", "VRT NWS (Flemish public broadcaster)", "VRT NWS", "news", "rss", "https://www.vrt.be/vrtnws/nl.rss.articles.xml", 2, 30, NEWS_TERMS),
    ("mdr-news", "MDR (Saxony, Saxony-Anhalt and Thuringia news)", "MDR", "news", "rss", "https://www.mdr.de/nachrichten/index-rss.xml", 2, 30, NEWS_TERMS),
]
CATALOGUE_SOURCES = [
    ("ted-grid-equipment", "EU tenders and awards: grid equipment (TED)", "EU Publications Office (TED)", "procurement", "ted", TED_GRID_QUERY, 1, 360, TED_TERMS),
    ("creg-publications", "CREG publications (federal regulator)", "CREG", "regulator", "press_page", "https://www.creg.be/en/publications", 1, 180, PRESS_TERMS),
    ("vreg-news", "VREG news (Flemish regulator)", "VREG", "regulator", "press_page", "https://www.vreg.be/nl/nieuws", 1, 180, PRESS_TERMS),
    ("cwape-news", "CWaPE news (Walloon regulator)", "CWaPE", "regulator", "rss", "https://www.cwape.be/documents-recents.xml", 1, 180, PRESS_TERMS),
    ("brugel-news", "Brugel news (Brussels regulator)", "Brugel", "regulator", "press_page", "https://www.brugel.brussels/actualites", 1, 180, PRESS_TERMS),
    ("50hertz-news", "50Hertz news", "50Hertz Transmission", "tso", "press_page", "https://www.50hertz.com/en/News", 1, 120, PRESS_TERMS),
    ("neso-news", "NESO news (GB system operator)", "National Energy System Operator", "tso", "press_page", "https://www.neso.energy/news", 1, 120, PRESS_TERMS),
    ("gdelt-belgium", "GDELT: Belgian grid and energy news (all languages)", "GDELT Project (aggregated outlets)", "news", "gdelt",
     '(Elia OR Fluvius OR CREG OR Ventilus OR "Boucle du Hainaut" OR "Princess Elisabeth" OR Nautilus OR TritonLink OR Doel OR Tihange) sourcecountry:belgium', 3, GDELT_INTERVAL, GDELT_TERMS),
]

SOCIAL_TERMS = ("Social listening, institutions and communities only: posts are attributed to the community (r/<name>) or the institution's account, "
                "user names are never stored, and social posts never corroborate an event (scoring-v2).")
#: Social sources (Dec 2026): Reddit live through its official Data API (free, non-commercial, key needed); X and Meta are designed connectors
#: that stay off until a paid licence is added. The X query must name institution accounts (from:...).
SOCIAL_SOURCES = [
    ("reddit-belgium", "Reddit: Belgian communities on grid projects", "Reddit (communities)", "social", "reddit",
     'belgium+belgium2+brussels+Flanders+wallonia+Gent+antwerpen|Elia OR Ventilus OR "Boucle du Hainaut" OR hoogspanning OR "haute tension" OR pylon OR substation OR hoogspanningslijn',
     4, 180, SOCIAL_TERMS),
    ("reddit-germany", "Reddit: German communities on 50Hertz projects", "Reddit (communities)", "social", "reddit",
     "de+germany+berlin+brandenburg|50Hertz OR SuedOstLink OR Stromtrasse OR Strommast OR Umspannwerk OR Stromausfall", 4, 180, SOCIAL_TERMS),
    ("x-institutions", "X: institutions' accounts (paid API)", "X (institution accounts)", "social", "x_api", "", 4, 180,
     SOCIAL_TERMS + " Needs a paid X API plan and a query naming institution accounts (from:...)."),
    ("meta-institutions", "Facebook / Instagram: institutions' pages (Meta)", "Meta (institution pages)", "social", "not_connected", "", 4, 1440,
     "Meta Content Library or Graph API access for public institution pages is required; designed, not connected."),
]
CATALOGUE_SOURCES += SOCIAL_SOURCES

# Relationships stated in the organization's strategy brief (Dec 2026): (from, to, type, description).
STRATEGY_RELATIONSHIPS = [
    ("Elia Group", "WindGrid", "owns", "International growth arm (M&A vehicle)"),
    ("Elia Group", "re.alto", "owns", "Digital venture (energy data marketplace)"),
    ("WindGrid", "energyRe", "invests_in", "Stake in energyRe Giga (US offshore transmission)"),
    ("Elia Group", "CPP Investments", "partner", "Co-investor: joint acquisition of the Tarchon interconnector (DE-UK) from CIP"),
    ("Elia Group", "ATLAS Infrastructure", "partner", "Institutional co-investor in offshore interconnectors"),
    ("Elia Group", "BlackRock", "partner", "Institutional co-investor in offshore interconnectors"),
    *[("Elia Group", n, "partner", "Grid Innovation Alliance (co-opetition)") for n in ("TenneT", "RTE", "Terna", "Amprion", "Swissgrid", "Redeia")],
    ("Elia Group", "SSEN Transmission", "partner", "HansaLink multi-purpose interconnector"),
    ("Elia Group", "Elli", "partner", "E-mobility flexibility integration"),
    *[("Elia Group", n, "competitor", "Competitive landscape: supply chain, capital and offshore projects") for n in ("TenneT", "National Grid", "Amprion", "Terna", "RTE", "Redeia")],
]


def sync_reference(db: Session) -> dict:
    """Idempotently bring every tenant's public reference data up to date without touching demo or user records.

    Creates missing public companies (and refreshes the ones still marked ``public_reference``), the GDELT
    sources, and the relationships from the organization's strategy brief. Safe to run on every bootstrap.
    """
    stats = {"companies_added": 0, "companies_updated": 0, "sources_added": 0, "relationships_added": 0}
    for org in db.scalars(select(Organization)):
        by_name = {c.name: c for c in db.scalars(select(Company).where(Company.org_id == org.id))}
        for row in PUBLIC_COMPANIES:
            fields = _public_company_fields(*row)
            c = by_name.get(row[0])
            if c is None:
                c = Company(org_id=org.id, **fields)
                db.add(c)
                by_name[row[0]] = c
                stats["companies_added"] += 1
            elif c.data_origin == "public_reference" and any(getattr(c, k) != v for k, v in fields.items()):
                for k, v in fields.items():
                    setattr(c, k, v)
                stats["companies_updated"] += 1
        db.flush()
        sources = {s.key: s for s in db.scalars(select(Source).where(Source.org_id == org.id))}
        for key, name, query in GDELT_SOURCES:
            if key in sources:
                sources[key].url, sources[key].fetch_interval_minutes = query, GDELT_INTERVAL
            else:
                db.add(Source(org_id=org.id, key=key, name=name, publisher="GDELT Project (aggregated outlets)", category="news", adapter="gdelt", url=query,
                              trust_tier=3, is_active=True, fetch_interval_minutes=GDELT_INTERVAL, terms_note=GDELT_TERMS, data_origin="live"))
                stats["sources_added"] += 1
        for key, name, pub, cat, url in OFFICIAL_FEEDS:
            if key in sources:
                sources[key].url = url
            else:
                db.add(Source(org_id=org.id, key=key, name=name, publisher=pub, category=cat, adapter="rss", url=url, trust_tier=1, is_active=True,
                              fetch_interval_minutes=60, terms_note=EU_REUSE, data_origin="live"))
                stats["sources_added"] += 1
        for key, name, pub, cat, url, off in OFFICIAL_NEWSROOMS:
            note = PRESS_TERMS + (f" Switched off: {off}" if off else "")
            if key in sources:
                sources[key].url, sources[key].is_active, sources[key].terms_note = url, off is None, note
            else:
                db.add(Source(org_id=org.id, key=key, name=name, publisher=pub, category=cat, adapter="press_page", url=url, trust_tier=1, is_active=off is None,
                              fetch_interval_minutes=60, terms_note=note, data_origin="live"))
                stats["sources_added"] += 1
        for key, name, pub, cat, adapter, url, tier, minutes, terms in CATALOGUE_SOURCES + BRIEF_NEWS_FEEDS:
            if key in sources:
                sources[key].url, sources[key].name, sources[key].adapter = url, name, adapter
                if adapter == "gdelt":
                    sources[key].fetch_interval_minutes = GDELT_INTERVAL
            else:
                db.add(Source(org_id=org.id, key=key, name=name, publisher=pub, category=cat, adapter=adapter, url=url, trust_tier=tier, is_active=True,
                              fetch_interval_minutes=minutes, terms_note=terms, data_origin="live"))
                stats["sources_added"] += 1
        existing = {(r.from_company_id, r.to_company_id, r.relation_type) for r in db.scalars(select(CompanyRelationship).where(CompanyRelationship.org_id == org.id))}
        for a, b, rel, desc in STRATEGY_RELATIONSHIPS:
            if a not in by_name or b not in by_name:
                continue
            k = (by_name[a].id, by_name[b].id, rel)
            if k not in existing:
                db.add(CompanyRelationship(org_id=org.id, from_company_id=k[0], to_company_id=k[1], relation_type=rel, description=f"{desc} (per the organization's strategy brief)",
                                           evidence_status="confirmed", sensitivity="public", data_origin="user"))
                existing.add(k)
                stats["relationships_added"] += 1
    db.flush()
    return stats


SYNTHETIC_COMPANIES = [
    dict(name="Voltaris Cables", aliases=["Voltaris"], company_type="supplier", hq_city="Ghent", hq_country="BE", lat=51.07, lon=3.73,
         description="Manufacturer of HVDC subsea export cables and accessories, with a cable plant in Ghent and a smaller plant in Norway.",
         ownership="Family-owned holding (until announced sale)", technologies=["HVDC", "cables", "offshore wind"], countries_active=["BE", "NO", "DE", "NL", "GB"],
         employees_estimate=2100, revenue_m_eur=640.0, financials_source="Synthetic annual report 2025", org_relationship="supplier", technology_readiness=9,
         trl_evidence="Cables in commercial operation on multiple offshore links (synthetic)."),
    dict(name="Helion Infrastructure Partners", aliases=["Helion"], company_type="investor", hq_city="London", hq_country="GB", lat=51.51, lon=-0.09,
         description="Infrastructure investment manager focused on energy transition supply chains and transmission assets.",
         ownership="Partnership owned by senior management", technologies=["HVDC", "interconnector", "offshore wind"], countries_active=["GB", "DE", "NL", "BE", "DK"],
         org_relationship="watch"),
    dict(name="Nordwind Speicher", aliases=["Nordwind Speicher GmbH", "Nordwind"], company_type="developer", hq_city="Rostock", hq_country="DE", lat=54.09, lon=12.10,
         description="Developer of grid-scale battery storage in northern Germany.", technologies=["battery storage", "flexibility"], countries_active=["DE"],
         org_relationship="partner", technology_readiness=9, trl_evidence="Operating 50 MW reference plant (synthetic)."),
    dict(name="Kronberg Transformatoren", aliases=["Kronberg"], company_type="supplier", hq_city="Leipzig", hq_country="DE", lat=51.34, lon=12.37,
         description="Manufacturer of large power transformers up to 400 kV.", technologies=["transformers", "substations"], countries_active=["DE", "BE", "PL", "AT"],
         revenue_m_eur=910.0, financials_source="Synthetic annual report 2025", org_relationship="supplier"),
    dict(name="GridSense Analytics", aliases=["GridSense"], company_type="startup", hq_city="Ghent", hq_country="BE", lat=51.05, lon=3.72,
         description="Start-up offering dynamic line rating sensors and forecasting software.", technologies=["grid-enhancing technologies", "digital & AI"], countries_active=["BE", "NL"],
         org_relationship="watch", technology_readiness=7, trl_evidence="Pilot on a 150 kV line reported +15-30% usable capacity (synthetic, company-reported)."),
    dict(name="Kestrel Offshore", aliases=["Kestrel"], company_type="developer", hq_city="Copenhagen", hq_country="DK", lat=55.68, lon=12.57,
         description="Offshore wind developer active in the North Sea.", technologies=["offshore wind"], countries_active=["DK", "GB", "BE"], org_relationship="watch"),
    dict(name="Albion Grid Services", aliases=["Albion"], company_type="developer", hq_city="London", hq_country="GB", lat=51.50, lon=-0.12,
         description="Developer of merchant interconnectors and offshore hybrid projects.", technologies=["interconnector", "HVDC"], countries_active=["GB", "BE", "NL"], org_relationship="competitor"),
    dict(name="Fjordkabel AS", aliases=["Fjordkabel"], company_type="supplier", hq_city="Oslo", hq_country="NO", lat=59.91, lon=10.75,
         description="Norwegian manufacturer of high-voltage submarine cables (alternative supplier candidate).", technologies=["HVDC", "cables"], countries_active=["NO", "DK", "DE"],
         org_relationship="none", technology_readiness=9, trl_evidence="Commercial HVAC/HVDC submarine cable deliveries (synthetic)."),
    dict(name="Meridian Cable Works", aliases=["Meridian Cable"], company_type="supplier", hq_city="Milan", hq_country="IT", lat=45.46, lon=9.19,
         description="Cable manufacturer with HVDC extruded cable qualification (alternative supplier candidate).", technologies=["HVDC", "cables"], countries_active=["IT", "FR", "ES", "DE"],
         org_relationship="none", technology_readiness=9),
    dict(name="FlexiGrid Robotics", aliases=["FlexiGrid"], company_type="startup", hq_city="Eindhoven", hq_country="NL", lat=51.44, lon=5.47,
         description="Start-up developing robotic inspection for substations and overhead lines.", technologies=["digital & AI", "substations"], countries_active=["NL", "BE"],
         org_relationship="none", technology_readiness=6, trl_evidence="Field trials only (synthetic)."),
]


def reset(db: Session) -> None:
    # Public market series and simulation runs are shared model/reference data, not demo data: a demo reset keeps them.
    tables = [t.name for t in reversed(Base.metadata.sorted_tables) if not t.name.startswith(("market_", "sim_"))]
    db.execute(text("TRUNCATE " + ", ".join(tables) + " RESTART IDENTITY CASCADE"))
    db.commit()


def seed(db: Session, replay: bool = True) -> None:
    now = utcnow()
    today = now.date()
    org = Organization(name="Elia Group (synthetic demo tenant)", slug="elia-demo")
    db.add(org)
    db.flush()

    for key, desc in PERMISSION_DESCRIPTIONS.items():
        db.add(Permission(key=key, description=desc))
    roles: dict[str, Role] = {}
    for key, name, focus in ROLES:
        roles[key] = Role(key=key, name=name, description=name, focus_event_types=focus)
        db.add(roles[key])
    db.flush()
    for key, perms in ROLE_PERMISSIONS.items():
        for p in perms:
            db.add(RolePermission(role_id=roles[key].id, permission_key=p))

    emp: dict[str, Employee] = {}
    pw = hash_password(DEMO_PASSWORD)
    for email, name, title, dept, clearance, expertise, admin, extra in EMPLOYEES:
        e = Employee(org_id=org.id, email=email, name=name, title=title, department=dept, role_id=roles[dept].id,
                     allowed_role_keys=sorted({dept, *extra}), clearance=clearance, expertise=expertise, location="Brussels" if dept != "grid_engineering" else "Berlin",
                     phone="+32 000 00 00 00 (synthetic)", password_hash=pw, is_admin=admin)
        db.add(e)
        emp[name.split()[0].lower()] = e
    db.flush()
    sophie, pieter, lukas, amelie, marc, nora = (emp[k] for k in ("sophie", "pieter", "lukas", "amélie", "marc", "nora"))
    presenter = emp["demo"]

    comp: dict[str, Company] = {}
    for row in PUBLIC_COMPANIES:
        c = Company(org_id=org.id, **_public_company_fields(*row))
        db.add(c)
        comp[row[0]] = c
    for d in SYNTHETIC_COMPANIES:
        c = Company(org_id=org.id, data_origin="synthetic", provenance="Fictional company for the GRIDEYE demonstration.", **d)
        db.add(c)
        comp[d["name"]] = c
    db.flush()
    V, H, N, K, G, KE, A, F, M = (comp[n] for n in ["Voltaris Cables", "Helion Infrastructure Partners", "Nordwind Speicher", "Kronberg Transformatoren", "GridSense Analytics", "Kestrel Offshore", "Albion Grid Services", "Fjordkabel AS", "Meridian Cable Works"])

    db.add_all([
        Contact(company_id=V.id, name="Ingrid Maes", title="Key Account Director, TSO customers", email="i.maes@voltaris.example", sensitivity="internal"),
        Contact(company_id=V.id, name="Tomas Lind", title="Plant Director, Norway", sensitivity="internal"),
        Contact(company_id=N.id, name="Jana Krüger", title="CEO", sensitivity="internal"),
        Contact(company_id=G.id, name="Bram De Smet", title="Co-founder & CTO", sensitivity="internal"),
    ])
    db.add_all([
        CompanyRelationship(org_id=org.id, from_company_id=A.id, to_company_id=H.id, relation_type="partner", description="North Sea hybrid interconnector study (synthetic)", evidence_status="confirmed"),
        CompanyRelationship(org_id=org.id, from_company_id=V.id, to_company_id=comp["Elia Group"].id, relation_type="supplier", description="HVDC export cable framework agreement (synthetic internal record)", sensitivity="confidential"),
        CompanyRelationship(org_id=org.id, from_company_id=K.id, to_company_id=comp["50Hertz Transmission"].id, relation_type="supplier", description="380 kV transformer framework (synthetic internal record)", sensitivity="internal"),
        CompanyRelationship(org_id=org.id, from_company_id=F.id, to_company_id=V.id, relation_type="competitor", description="Both qualified for HVDC submarine cables (synthetic)", evidence_status="corroborated"),
        CompanyRelationship(org_id=org.id, from_company_id=M.id, to_company_id=V.id, relation_type="competitor", description="Both qualified for HVDC submarine cables (synthetic)", evidence_status="corroborated"),
        CompanyRelationship(org_id=org.id, from_company_id=N.id, to_company_id=comp["50Hertz Transmission"].id, relation_type="partner", description="Grid connection and flexibility cooperation (synthetic)", evidence_status="confirmed"),
    ])

    # --- Synthetic network (approximate coordinates; NOT operational Elia data) ---
    def asset(name, atype, cc, lat, lon, cap=None, kv=None, bus=None, owner=None, status="operational", geom=None, **attrs):
        a = Asset(org_id=org.id, name=name, asset_type=atype, country=cc, lat=lat, lon=lon, capacity_mw=cap, voltage_kv=kv, bus=bus,
                  owner_company_id=owner.id if owner else None, status=status, geometry=geom, attributes=attrs, data_origin="synthetic")
        db.add(a)
        return a

    elia, hz = comp["Elia Group"], comp["50Hertz Transmission"]
    buses = {
        "BE-COAST": ("Coastal 380 kV hub (synthetic)", "BE", 51.30, 3.20),
        "BE-ANTW": ("Antwerp 380 kV (synthetic)", "BE", 51.24, 4.38),
        "BE-BRUX": ("Brussels 380 kV (synthetic)", "BE", 50.86, 4.40),
        "BE-LIEGE": ("Liège 380 kV (synthetic)", "BE", 50.62, 5.55),
        "BE-HAIN": ("Hainaut 380 kV (synthetic)", "BE", 50.45, 4.10),
        "DE-ROST": ("Rostock 380 kV (synthetic)", "DE", 54.05, 12.15),
        "DE-BERL": ("Berlin 380 kV (synthetic)", "DE", 52.45, 13.35),
        "DE-LEIP": ("Leipzig 380 kV (synthetic)", "DE", 51.30, 12.40),
        "DE-HAMB": ("Hamburg 380 kV (synthetic)", "DE", 53.55, 10.05),
        "DE-MAGD": ("Magdeburg 380 kV (synthetic)", "DE", 52.12, 11.62),
    }
    sub = {}
    for b, (n, cc, lat, lon) in buses.items():
        sub[b] = asset(n, "substation", cc, lat, lon, kv=380, bus=b, owner=elia if cc == "BE" else hz)
    lines = [("BE-COAST", "BE-ANTW", 2400), ("BE-COAST", "BE-HAIN", 1800), ("BE-ANTW", "BE-BRUX", 2600), ("BE-BRUX", "BE-LIEGE", 2200), ("BE-BRUX", "BE-HAIN", 2000), ("BE-LIEGE", "BE-HAIN", 1500),
             ("DE-ROST", "DE-HAMB", 2000), ("DE-ROST", "DE-BERL", 2400), ("DE-HAMB", "DE-MAGD", 2600), ("DE-MAGD", "DE-BERL", 2400), ("DE-MAGD", "DE-LEIP", 2200), ("DE-BERL", "DE-LEIP", 2000)]
    for a_, b_, cap in lines:
        A1, B1 = buses[a_], buses[b_]
        asset(f"Line {a_}–{b_} (synthetic)", "line", A1[1], (A1[2] + B1[2]) / 2, (A1[3] + B1[3]) / 2, cap=cap, kv=380, bus=f"{a_}|{b_}",
              owner=elia if A1[1] == "BE" else hz, geom={"type": "LineString", "coordinates": [[A1[3], A1[2]], [B1[3], B1[2]]]}, from_bus=a_, to_bus=b_, reactance_pu=0.01 + 0.00001 * cap / 100)
    gen = [
        ("Offshore wind cluster BE (synthetic)", "wind_offshore", "BE", 51.60, 2.80, 2260, "BE-COAST"),
        ("CCGT Antwerp (synthetic)", "gas", "BE", 51.28, 4.30, 900, "BE-ANTW"),
        ("Nuclear unit Liège region (synthetic)", "nuclear", "BE", 50.53, 5.27, 1000, "BE-LIEGE"),
        ("Solar fleet Hainaut (synthetic)", "solar", "BE", 50.40, 4.00, 800, "BE-HAIN"),
        ("Baltic offshore wind (synthetic)", "wind_offshore", "DE", 54.60, 13.30, 1100, "DE-ROST"),
        ("Onshore wind Brandenburg (synthetic)", "wind_onshore", "DE", 52.70, 13.80, 3000, "DE-BERL"),
        ("Lignite plant Saxony (synthetic)", "coal", "DE", 51.40, 12.60, 1600, "DE-LEIP"),
        ("Solar Saxony-Anhalt (synthetic)", "solar", "DE", 52.00, 11.80, 1400, "DE-MAGD"),
    ]
    for n, t, cc, lat, lon, cap, b in gen:
        asset(n, t, cc, lat, lon, cap=cap, bus=b, owner=None)
    bess = asset("Battery park Rostock (planned, synthetic)", "bess", "DE", 54.07, 12.05, cap=400, bus="DE-ROST", owner=N, status="planned", energy_mwh=800)
    asset("Interconnector BE–GB (public reference, approximate)", "interconnector", "BE", 51.33, 2.60, cap=1000, kv=400, bus="BE-COAST", owner=elia, data_note="Approximate public reference")
    db.flush()

    # --- Projects (synthetic) ---
    def project(code, name, ptype, cc, lat, lon, status, capex, spent, bvar, svar, mile, start, target, risk, owner, irr=None, assets=None, desc=""):
        p = Project(org_id=org.id, code=code, name=name, project_type=ptype, country=cc, lat=lat, lon=lon, status=status, capex_m_eur=capex, spent_m_eur=spent,
                    budget_variance_pct=bvar, schedule_variance_days=svar, milestone_completion_pct=mile, start_date=start, target_date=target, risk_level=risk,
                    owner_employee_id=owner.id, expected_irr_pct=irr, asset_ids=assets or [], description=desc, data_origin="synthetic")
        db.add(p)
        return p

    p_osl = project("NSL-2", "North Sea Offshore Grid Link 2 (synthetic)", "offshore_grid", "BE", 51.45, 2.95, "procurement", 1850, 210, 3.5, 45, 22, date(2025, 3, 1), date(2030, 12, 31), "high", lukas, 6.1, [sub["BE-COAST"].id],
                    "HVDC export link from the offshore hub to the coastal 380 kV substation. Export cables sourced from Voltaris Cables under a framework agreement.")
    p_sub = project("SUB-LEI", "Leipzig 380 kV substation extension (synthetic)", "substation", "DE", 51.30, 12.40, "execution", 140, 61, 7.8, 60, 48, date(2024, 6, 1), date(2027, 9, 30), "medium", lukas, 5.4, [sub["DE-LEIP"].id],
                    "Two new 380/110 kV transformers from Kronberg Transformatoren.")
    p_rost = project("CON-ROS", "Rostock storage grid connection (synthetic)", "grid_connection", "DE", 54.05, 12.15, "planning", 35, 2, 0.0, 0, 8, date(2026, 9, 1), date(2028, 6, 30), "low", lukas, 5.8, [sub["DE-ROST"].id, bess.id])
    p_dlr = project("DLR-PIL", "Dynamic line rating pilot (synthetic)", "innovation", "BE", 51.10, 4.10, "execution", 4.5, 1.9, -2.0, -5, 55, date(2026, 2, 1), date(2027, 3, 31), "low", nora, None)
    p_bru = project("BRU-UPG", "Brussels ring reinforcement (synthetic)", "line_upgrade", "BE", 50.86, 4.40, "permitting", 260, 18, 1.2, 20, 15, date(2025, 9, 1), date(2029, 6, 30), "medium", marc, 5.2)
    p_inter = project("HYB-NS", "North Sea hybrid interconnector study (synthetic)", "interconnector", "BE", 51.70, 3.10, "planning", 2400, 5, 0.0, 0, 5, date(2026, 6, 1), date(2033, 12, 31), "medium", pieter, 7.0)
    db.flush()
    db.add_all([
        ProjectCompany(project_id=p_osl.id, company_id=V.id, relation="supplier", scope="320 kV HVDC export cables, 2 x 75 km", contract_value_m_eur=410, on_time_delivery_pct=92, lead_time_weeks=104),
        ProjectCompany(project_id=p_sub.id, company_id=K.id, relation="supplier", scope="2 x 380/110 kV 400 MVA transformers", contract_value_m_eur=18, on_time_delivery_pct=71, lead_time_weeks=126),
        ProjectCompany(project_id=p_rost.id, company_id=N.id, relation="partner", scope="400 MW BESS grid connection customer"),
        ProjectCompany(project_id=p_dlr.id, company_id=G.id, relation="supplier", scope="DLR sensors and forecasting software (pilot)", contract_value_m_eur=0.8, on_time_delivery_pct=100, lead_time_weeks=10),
        ProjectCompany(project_id=p_bru.id, company_id=K.id, relation="supplier", scope="Phase-shifting transformer option", contract_value_m_eur=9, on_time_delivery_pct=80, lead_time_weeks=110),
    ])
    db.add_all([
        Investment(org_id=org.id, project_id=p_osl.id, title="NSL-2 approved CAPEX", investment_type="capex", amount_m_eur=1850, technology="HVDC", country="BE", stage="pipeline", is_org_portfolio=True),
        Investment(org_id=org.id, project_id=p_sub.id, title="SUB-LEI approved CAPEX", investment_type="capex", amount_m_eur=140, technology="substations", country="DE", stage="pipeline", is_org_portfolio=True),
        Investment(org_id=org.id, project_id=p_rost.id, title="CON-ROS approved CAPEX", investment_type="capex", amount_m_eur=35, technology="battery storage", country="DE", stage="screening", is_org_portfolio=True),
        Investment(org_id=org.id, project_id=p_bru.id, title="BRU-UPG approved CAPEX", investment_type="capex", amount_m_eur=260, technology="lines", country="BE", stage="pipeline", is_org_portfolio=True),
        Investment(org_id=org.id, project_id=p_inter.id, title="HYB-NS development budget", investment_type="capex", amount_m_eur=2400, technology="interconnector", country="BE", stage="screening", is_org_portfolio=True),
        Investment(org_id=org.id, project_id=p_dlr.id, title="DLR pilot budget", investment_type="capex", amount_m_eur=4.5, technology="grid-enhancing technologies", country="BE", stage="completed", is_org_portfolio=True),
    ])

    # --- Meetings, notes and knowledge (synthetic internal records) ---
    def meeting(title, company, start, hours, status, participants, sens="internal", depts=None, project=None, agenda=""):
        m = Meeting(org_id=org.id, title=title, company_id=company.id if company else None, project_id=project.id if project else None, starts_at=start, ends_at=start + timedelta(hours=hours),
                    status=status, sensitivity=sens, allowed_departments=depts or [], agenda=agenda, created_by=participants[0].id, location="Brussels HQ / video")
        m.participants = [MeetingParticipant(employee_id=p.id, role="organizer" if i == 0 else "attendee") for i, p in enumerate(participants)]
        db.add(m)
        return m

    m_v_audit = meeting("Voltaris Cables factory audit – export cable capacity", V, now - timedelta(days=94), 3, "completed", [lukas], sens="confidential", depts=["grid_engineering", "executive", "strategy_finance"], project=p_osl,
                        agenda="Production slot reservation for NSL-2, quality audit, Norway plant ramp-up")
    m_v_qbr = meeting("Voltaris quarterly business review", V, now - timedelta(days=30), 1.5, "completed", [sophie, lukas], sens="internal", project=p_osl)
    m_v_next = meeting("Voltaris – contract continuity call", V, now + timedelta(days=1, hours=2), 1, "scheduled", [sophie, lukas], sens="internal", project=p_osl,
                       agenda="Ownership change, delivery commitments for NSL-2")
    meeting("Nordwind Speicher – connection planning workshop", N, now + timedelta(days=3), 2, "scheduled", [lukas, nora])
    meeting("GridSense pilot steering committee", G, now - timedelta(days=12), 1, "completed", [nora, lukas])
    meeting("GridSense pilot – results review", G, now + timedelta(days=6), 1, "scheduled", [nora])
    meeting("Executive committee – portfolio review", None, now + timedelta(days=2), 2, "scheduled", [marc, pieter], sens="restricted", agenda="NSL-2 risk, CAPEX pipeline")
    m_k = meeting("Kronberg delivery escalation", K, now - timedelta(days=8), 1, "completed", [lukas], project=p_sub)
    meeting("CREG tariff methodology bilateral", comp["CREG"], now + timedelta(days=5), 1, "scheduled", [amelie])
    db.flush()

    db.add(MeetingNote(meeting_id=m_v_audit.id, author_id=lukas.id, status="confirmed", sensitivity="confidential", confirmed_at=now - timedelta(days=93),
                       raw_text="Audit at Ghent plant. Voltaris reserved a production slot for NSL-2 export cables in Q2 2027. Norway plant qualification for 320 kV expected mid-2027. Quality findings minor. Open: Voltaris could not confirm insurance cover for delay liquidated damages above EUR 40 m.",
                       extracted={"company": "Voltaris Cables", "topics": ["production slot", "quality audit", "Norway plant"], "findings": ["Production slot reserved for NSL-2 in Q2 2027", "Norway plant 320 kV qualification expected mid-2027"], "open_questions": ["Insurance cover for delay LDs above EUR 40 m"], "commitments": ["Voltaris to hold Q2 2027 production slot"], "follow_ups": []}))
    db.add(MeetingNote(meeting_id=m_v_qbr.id, author_id=sophie.id, status="confirmed", sensitivity="internal", confirmed_at=now - timedelta(days=29),
                       raw_text="QBR with Voltaris. On-time delivery 92% YTD. Voltaris mentioned the owners are reviewing strategic options. Interest in joint R&D on 525 kV cables.",
                       extracted={"company": "Voltaris Cables", "findings": ["On-time delivery 92% YTD", "Owners reviewing strategic options"], "opportunities": ["Joint R&D on 525 kV cables"]}))
    db.add(MeetingNote(meeting_id=m_k.id, author_id=lukas.id, status="confirmed", sensitivity="internal", confirmed_at=now - timedelta(days=7),
                       raw_text="Kronberg confirms GOES steel shortage. Our two SUB-LEI transformers may slip by 3-6 months.", extracted={"company": "Kronberg Transformatoren", "findings": ["Transformers for SUB-LEI may slip 3-6 months"]}))

    def ke(company, etype, content, author, source_type="meeting_note", sens="internal", depts=None, project=None, tech=None, days_ago=10, resolved=False):
        db.add(KnowledgeEntry(org_id=org.id, company_id=company.id if company else None, project_id=project.id if project else None, technology=tech, entry_type=etype, content=content,
                              author_id=author.id, source_type=source_type, sensitivity=sens, allowed_departments=depts or [], resolved=resolved, created_at=now - timedelta(days=days_ago)))

    ke(V, "commitment", "Voltaris reserved a production slot for NSL-2 export cables in Q2 2027 (factory audit).", lukas, sens="confidential", depts=["grid_engineering", "executive", "strategy_finance", "market_intel"], project=p_osl, tech="HVDC", days_ago=94)
    ke(V, "finding", "Voltaris Norway plant 320 kV qualification expected mid-2027; currently the Ghent plant is the only qualified source.", lukas, sens="internal", project=p_osl, tech="cables", days_ago=94)
    ke(V, "open_question", "Insurance cover for delay liquidated damages above EUR 40 m not confirmed by Voltaris.", lukas, sens="confidential", depts=["grid_engineering", "executive", "strategy_finance"], project=p_osl, days_ago=94)
    ke(V, "finding", "On-time delivery 92% year-to-date (QBR).", sophie, days_ago=30)
    ke(V, "finding", "Voltaris owners were reviewing strategic options (mentioned at QBR).", sophie, days_ago=30)
    ke(V, "opportunity", "Voltaris interested in joint R&D on 525 kV HVDC cables.", sophie, tech="HVDC", days_ago=30)
    ke(K, "risk", "Two SUB-LEI transformers may slip 3-6 months due to electrical steel shortage.", lukas, project=p_sub, tech="transformers", days_ago=8)
    ke(G, "evaluation", "DLR pilot after 6 months: +18% average usable capacity on the pilot line versus static rating; sensor availability 99.1%. Results internal, not yet independently verified.", nora, tech="grid-enhancing technologies", days_ago=12)
    ke(N, "finding", "Nordwind requests 400 MW connection at Rostock 380 kV; studies needed for N-1 on Rostock–Hamburg corridor.", lukas, project=p_rost, tech="battery storage", days_ago=20)
    ke(H, "finding", "Helion previously approached the strategy team about co-investment in offshore grid assets (2025).", pieter, sens="restricted", depts=["strategy_finance", "executive"], days_ago=200)

    db.add(InternalDocument(org_id=org.id, title="Supplier evaluation: Voltaris Cables (2026)", doc_type="evaluation", company_id=V.id, project_id=p_osl.id, author_id=lukas.id, sensitivity="confidential",
                            allowed_departments=["grid_engineering", "executive", "strategy_finance", "market_intel"],
                            content="Synthetic evaluation. Technical capability: strong (320 kV qualified, 525 kV in development). Delivery: 92% on-time. Financial: revenue EUR 640 m, moderate leverage. Single-source risk for NSL-2 export cables. Alternative qualified suppliers: Fjordkabel AS (Norway, lead time ~120 weeks), Meridian Cable Works (Italy, lead time ~130 weeks)."))
    db.add(InternalDocument(org_id=org.id, title="Board memo: NSL-2 investment case", doc_type="board_memo", project_id=p_osl.id, author_id=marc.id, sensitivity="restricted", allowed_departments=["executive", "strategy_finance"],
                            content="Synthetic memo. NSL-2 CAPEX EUR 1,850 m, regulated return assumption 6.1%. Main risks: cable supply concentration (Voltaris), offshore installation vessel availability."))
    db.add(InternalDocument(org_id=org.id, title="Innovation radar note: dynamic line rating", doc_type="research", company_id=G.id, author_id=nora.id, sensitivity="internal",
                            content="Synthetic note. DLR can unlock 10-30% additional capacity on overhead lines depending on weather. GridSense is the most advanced Belgian start-up; competitors exist in NL and DE."))

    db.add_all([
        Opportunity(org_id=org.id, title="Joint R&D on 525 kV HVDC cables with Voltaris", opportunity_type="partnership", company_id=V.id, technology="HVDC", score=72, owner_id=sophie.id, departments=["market_intel", "innovation"],
                    rationale={"drivers": ["Supplier interest stated at QBR", "525 kV needed for future offshore hubs"], "uncertainties": ["Ownership change may alter R&D priorities"]}),
        Opportunity(org_id=org.id, title="Scale dynamic line rating beyond pilot (GridSense)", opportunity_type="technology_pilot", company_id=G.id, technology="grid-enhancing technologies", score=78, owner_id=nora.id, departments=["innovation", "grid_engineering"],
                    rationale={"drivers": ["Internal pilot +18% capacity", "Funding round secures delivery capacity"], "uncertainties": ["Results not independently verified"]}),
        Opportunity(org_id=org.id, title="Qualify Fjordkabel as second HVDC cable source", opportunity_type="supplier", company_id=F.id, technology="cables", score=66, owner_id=lukas.id, departments=["grid_engineering"],
                    rationale={"drivers": ["Reduce single-source risk on NSL-2"], "uncertainties": ["Lead time ~120 weeks"]}),
        Opportunity(org_id=org.id, title="Co-development of North Sea hybrid interconnector", opportunity_type="partnership", company_id=H.id, technology="interconnector", score=58, owner_id=pieter.id, departments=["strategy_finance", "market_intel"],
                    rationale={"drivers": ["Helion active in hybrid interconnector studies"], "uncertainties": ["Helion also partners with competitor Albion"]}),
    ])
    db.add_all([
        FollowUpTask(org_id=org.id, assignee_id=sophie.id, title="Prepare Voltaris contract continuity call", due_date=today + timedelta(days=1), company_id=V.id, meeting_id=m_v_next.id, source="meeting"),
        FollowUpTask(org_id=org.id, assignee_id=lukas.id, title="Confirm revised Kronberg delivery dates for SUB-LEI", due_date=today + timedelta(days=4), company_id=K.id, source="meeting"),
        FollowUpTask(org_id=org.id, assignee_id=amelie.id, title="Draft response to tariff methodology consultation", due_date=today + timedelta(days=30), source="manual"),
        FollowUpTask(org_id=org.id, assignee_id=nora.id, title="Commission independent verification of DLR pilot results", due_date=today + timedelta(days=14), company_id=G.id, source="manual"),
    ])

    db.add(Scenario(org_id=org.id, name="NSL-2: Voltaris cable delivery delayed 9 months", scenario_type="supplier_disruption", created_by=lukas.id,
                    description="What if export cable delivery for NSL-2 slips by 9 months?",
                    baseline={"capex_m_eur": 1850, "commissioning": "2030-12-31", "regulated_return_pct": 6.1},
                    assumptions={"capex_m_eur": 1850, "opex_m_eur_per_year": 22, "annual_revenue_m_eur": 168, "lifetime_years": 30, "discount_rate_pct": 6.1, "construction_years": 4, "delay_months": 9, "delay_cost_m_eur_per_month": 6.5, "revenue_escalation_pct": 0.0},
                    uncertainties=["Delay length depends on new owner's production priorities", "Availability of installation vessels after delay"],
                    alternatives=["Qualify Fjordkabel as second source", "Negotiate slot guarantee with new owner", "Re-sequence offshore installation"]))

    # --- Watchlists & preferences ---
    def wl(e, items):
        w = Watchlist(employee_id=e.id, name="Followed companies")
        db.add(w)
        db.flush()
        for c in items:
            db.add(WatchlistItem(watchlist_id=w.id, item_type="company", item_id=c.id, label=c.name))
        db.add(Watchlist(employee_id=e.id, name="Saved events"))

    wl(sophie, [V, H, A, KE])
    wl(pieter, [H, A])
    wl(lukas, [V, K, F, M])
    wl(amelie, [comp["CREG"], comp["ACER"], comp["European Commission"]])
    wl(marc, [V])
    wl(nora, [G, comp["FlexiGrid Robotics"], N])
    wl(presenter, [V, H])
    for e in emp.values():
        db.add(UserPreference(employee_id=e.id, channels={"P0": ["in_app", "web_push", "email", "sms"], "P1": ["in_app", "email"], "P2": ["in_app"], "P3": []}, min_priority="P2"))

    # --- Sources ---
    live = [
        ("energy-storage-news", "Energy-Storage.news", "Solar Media", "news", "https://www.energy-storage.news/feed/", 2),
        ("pv-magazine", "pv magazine International", "pv magazine", "news", "https://www.pv-magazine.com/feed/", 2),
        ("offshorewind-biz", "offshoreWIND.biz", "Navingo", "news", "https://www.offshorewind.biz/feed/", 2),
        ("clean-energy-wire", "Clean Energy Wire", "Clean Energy Wire", "news", "https://www.cleanenergywire.org/rss.xml", 2),
    ]
    for key, name, pub, cat, url, tier in live:
        db.add(Source(org_id=org.id, key=key, name=name, publisher=pub, category=cat, adapter="rss", url=url, trust_tier=tier, is_active=True,
                      terms_note="Public RSS feed; headlines/summaries only, link back to the original. Feed URL to be verified in the deployment environment.", data_origin="live"))
    for key, name, pub, cat, tier in [
        ("replay-voltaris-newsroom", "Voltaris Cables newsroom (synthetic replay)", "Voltaris Cables (newsroom)", "official_company", 1),
        ("replay-gridwire", "Grid Industry Wire (synthetic replay)", "Grid Industry Wire", "news", 2),
        ("replay-storage-weekly", "Storage & Flex Weekly (synthetic replay)", "Storage & Flex Weekly", "news", 2),
        ("replay-syndicate", "Energy Syndicate Network (synthetic replay)", "Energy Syndicate Network", "news", 3),
        ("replay-eu-bulletin", "EU Energy Policy Bulletin (synthetic replay)", "EU Energy Policy Bulletin", "eu_institution", 1),
    ]:
        db.add(Source(org_id=org.id, key=key, name=name, publisher=pub, category=cat, adapter="replay", url="demo_scenario.json", trust_tier=tier, is_active=True,
                      terms_note="Synthetic demo content replayed from a fixture; clearly labelled in the UI.", data_origin="synthetic"))
    db.flush()
    sync_reference(db)
    db.commit()

    if replay:
        from ..demo.replay import run_replay_stage

        run_replay_stage(db, org.id, 1)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--reset", action="store_true")
    ap.add_argument("--no-replay", action="store_true")
    args = ap.parse_args()
    db = get_sessionmaker()()
    if args.reset:
        reset(db)
    elif db.scalar(select(Organization.id).limit(1)):
        print("Database already seeded; use --reset to rebuild.")
        return
    seed(db, replay=not args.no_replay)
    print("Seeded GRIDEYE demo tenant.")


if __name__ == "__main__":
    main()
