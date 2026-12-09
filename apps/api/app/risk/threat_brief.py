"""Daily threat brief for Elia Group security analysts (``threat-brief-v2``: v1 plus Elia Group region per item and translated texts).

The brief answers three questions for each item: what happened, what it means for Elia, and what to do or watch.
It is built from the same public events as the rest of GridEye, so every item keeps its sources and its evidence label.

Sections (the analysts' own structure, from the challenge brief):
    far_left      Far-left extremism and direct action (sabotage, arson, claims of responsibility, blockades)
    state_hybrid  State and hybrid threats (cyber, drones, espionage, subsea cables, disinformation)
    projects      Ventilus, Boucle du Hainaut, other Elia Group build projects and data centres
    geopolitics   War and geopolitics that change the threat posture
    travel        Middle East: what travelling staff need to know

Severity is a 0-3 scale, the same shape as the ENTSO-E Incident Classification Scale (0 = no effect, 3 = severe),
but scored here from public text, not from grid measurements:
    1  context worth knowing (geopolitics, travel advice, project news)
    2  a security threat in the region, or a permit stopped on a tracked project
    3  a physical or cyber attack on energy infrastructure, or a threat within 50 km of an Elia Group site
An item that is not confirmed or reported by more than one independent publisher is capped at 2 and says so.

Status: "stay_alert" when any confirmed or reported item is at 2 or more, or any item is at 3; otherwise "calm".
Sections with nothing above 0 say they are quiet. Nothing is predicted and no probability is given.

Labels (per claim): confirmed = an official or primary source reports it; reported = two or more independent
publishers report it; unconfirmed = one publisher, or the sources disagree. Syndicated copies never count.
"""

from __future__ import annotations

import re
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.clock import utcnow
from ..core.models import Event, SourceDocument
from ..core.settings import get_settings
from ..infra.network import _km
from ..reference import grid_projects
from . import taxonomy

VERSION = "threat-brief-v2"

#: Offices the brief measures distance from. Approximate building coordinates from the public street address.
OFFICES = [
    {"key": "elia-hq", "name": "Elia HQ, Brussels", "address": "Boulevard de l'Empereur 20, 1000 Brussels", "lat": 50.8423, "lon": 4.3573},
    {"key": "50hertz-hq", "name": "50Hertz HQ, Berlin", "address": "Heidestrasse 2, 10557 Berlin", "lat": 52.5317, "lon": 13.3685},
]
#: Other public Elia Group locations used for "nearest site" (city-level coordinates from public addresses and project pages, approximate).
GROUP_SITES = [
    {"name": "50Hertz control centre, Neuenhagen", "lat": 52.53, "lon": 13.69},
    {"name": "Lubmin offshore grid connection hub", "lat": 54.14, "lon": 13.64},
    {"name": "Bentwisch substation (Rostock)", "lat": 54.11, "lon": 12.21},
    {"name": "Wolmirstedt substation (SuedOstLink)", "lat": 52.25, "lon": 11.63},
    {"name": "Hamburg area (50Hertz control area)", "lat": 53.55, "lon": 10.00},
    {"name": "Leipzig area (50Hertz control area)", "lat": 51.34, "lon": 12.37},
]
NEAR_SITE_KM = 50.0
#: Elia Group regions: Belgium (Elia) and the 50Hertz control area (Berlin, Brandenburg, Hamburg, Mecklenburg-Vorpommern,
#: Saxony, Saxony-Anhalt, Thuringia). Text first, then the event's country and an approximate bounding box.
REGION_50HZ_TEXT = re.compile(r"\bberlin|brandenburg|\bhamburg|mecklenburg|vorpommern|\brostock|\bschwerin|\bsachsen|saxony|\bsaxe\b|"
                              r"th[üu]ringen|thuringia|\bleipzig|\bdresden|\bchemnitz|\bmagdeburg|\berfurt|\bjena\b|\bpotsdam|"
                              r"\bcottbus|lausitz|\blubmin|\bgreifswald|50hertz", re.I)
REGION_BE_TEXT = re.compile(r"\bbelgi|\bbelgique|\bbrussel|\bbruxelles|\bflanders|vlaanderen|wallon|\bantwerp|\bgent\b|\bghent\b|"
                            r"\bli[eè]ge|\bcharleroi|\bnamur|\bmons\b|\bzeebrugge|\bostend|\boostende|\bleuven|\bhainaut|henegouwen", re.I)


def region(text: str, country: str | None, lat: float | None, lon: float | None) -> str:
    """BE, 50HZ or OTHER: which Elia Group region an item is about."""
    c = (country or "").upper()
    if lat is not None and lon is not None:
        if c == "BE" or (not c and 49.45 <= lat <= 51.55 and 2.5 <= lon <= 6.45):
            return "BE"
        if c in ("DE", "") and 50.15 <= lat <= 54.75 and 9.7 <= lon <= 15.05:
            return "50HZ"
    if c == "BE" or REGION_BE_TEXT.search(text):
        return "BE"
    if REGION_50HZ_TEXT.search(text):
        return "50HZ"
    return "OTHER"

LABELS = {"confirmed": "confirmed", "corroborated": "reported", "unverified": "unconfirmed", "disputed": "unconfirmed"}


def _rx(*parts: str) -> re.Pattern:
    return re.compile("|".join(parts), re.I)


FAR_LEFT = _rx(r"linksextrem", r"left-wing extrem", r"far-left", r"extr[êe]me gauche", r"extreem-?links", r"\banarchis", r"\bantifa\b",
               r"vulkangruppe", r"direct action", r"action directe", r"extinction rebellion", r"letzte generation", r"code rouge",
               r"klimaaktivist", r"climate activists?", r"activistes? (du )?climat", r"klimaatactivist", r"bekennerschreiben",
               r"claim(ed|s)? (of )?responsibility", r"revendiqu", r"\bblockade", r"\bblokkade", r"\bblocage")
STATE_ACTOR = _rx(r"\brussia", r"\brussian", r"\brusland", r"\brusse?s?\b", r"\brussisch", r"\bkremlin", r"\bchina\b", r"\bchinese", r"\bchinees",
                  r"\bchinois", r"\biran(ian)?\b", r"north korea", r"\bgru\b", r"\bfsb\b", r"state-sponsored", r"state-backed", r"pro-russian")
STATE_ACT = _rx(r"sabota", r"espionage", r"spionage", r"espionnage", r"\bspy\b", r"\bspies\b", r"\bcyber", r"\bhack", r"\bdrones?\b", r"drohne",
                r"disinformation", r"desinformatie", r"d[ée]sinformation", r"desinformation", r"subsea|undersea|onderzee", r"\bcables?\b",
                r"\bjamming", r"\battack")
GEOPOLITICS = _rx(r"\bwar\b", r"\boorlog", r"\bguerre\b", r"\bkrieg", r"ukrain", r"oekra[iï]ne", r"\bnato\b", r"\bnavo\b", r"\botan\b",
                  r"\bmissiles?\b", r"\braket", r"mobili[sz]ation", r"ceasefire", r"wapenstilstand", r"cessez-le-feu", r"\bsanction",
                  r"\binvasion", r"escalat", r"\bgaza\b", r"hezbollah", r"houthi", r"red sea", r"rode zee", r"mer rouge", r"\btaiwan\b",
                  r"threat level", r"dreigingsniveau", r"niveau de la menace", r"\bocam\b", r"\bocad\b", r"\bcuta\b")
MIDDLE_EAST = _rx(r"\bisrael", r"\blebanon", r"\bliban", r"\blibanon", r"\biran\b", r"\biraq", r"\birak", r"\bsyria", r"\bsyri[ëe]", r"\bsyrie",
                  r"\bjordan", r"\bjordani", r"\bjordanie", r"\begypt", r"[ée]gypte", r"\bqatar", r"\bdoha\b", r"\bdubai", r"\buae\b",
                  r"emirates", r"\bsaudi", r"\byemen", r"\bjemen", r"\boman\b", r"\bbahrain", r"\bkuwait", r"middle east", r"midden-oosten",
                  r"moyen-orient", r"nahost", r"naher osten", r"\bgulf\b")
TRAVEL = _rx(r"\btravel", r"\btravellers?", r"reisadvies", r"\breizigers", r"\bvoyage", r"\breise", r"\bflights?\b", r"\bvlucht", r"\bvols?\b",
             r"\bflug", r"airspace", r"luchtruim", r"espace a[ée]rien", r"luftraum", r"evacuat", r"[ée]vacu", r"\bembass", r"ambassade",
             r"botschaft", r"advisory", r"travel warning", r"reisewarnung", r"airport", r"luchthaven", r"a[ée]roport", r"flughafen",
             r"kidnap", r"\bterror")
#: Drones as a work tool, not a threat (inspection, imagery, delivery).
BENIGN_DRONE = _rx(r"drones? (imagery|inspection|inspections|survey|surveys|footage|delivery|deliveries|mapping|photos?)", r"drone-based",
                   r"(inspect|survey|monitor|map)\w* (with|using|by) drones?", r"drones? (for|to) (inspect|survey|monitor|map)")
#: Home region for data-centre news (other markets' data centres are not this brief's business).
HOME = _rx(r"\bbelgi", r"\bbelgique", r"\bgerman", r"\bdeutschland", r"\bduitsland", r"\ballemagne", r"\bnetherlands", r"\bnederland",
           r"\bdutch\b", r"\bluxemb", r"\bbrussel", r"\bbruxelles", r"\bberlin", r"\bflanders", r"\bvlaanderen", r"\bwallon", r"\bantwerp",
           r"\bantwerpen", r"\bghent\b", r"\bgent\b", r"\bli[eè]ge", r"\bmons\b", r"\bcharleroi", r"\bbrandenburg", r"\bhamburg", r"\beurope",
           r"\bsachsen", r"\bsaxony", r"th[üu]ringen", r"mecklenburg", r"\bleipzig", r"\bdresden", r"\bmagdeburg", r"\brostock")
DATA_CENTRES = _rx(r"data ?cent(er|re)s?", r"datacenter", r"rechenzentr", r"centres? de donn[ée]es")
ENERGY_ASSET = _rx(r"substation", r"umspannwerk", r"\bpylons?\b", r"strommast", r"hoogspanning", r"haute[- ]tension", r"power lines?",
                   r"transmission line", r"\bpower grid", r"stromnetz", r"electricity grid", r"elektriciteitsnet", r"r[ée]seau [ée]lectrique",
                   r"power (plant|station)", r"kraftwerk", r"centrale", r"\bcables?\b", r"\belia\b", r"50hertz", r"\bamprion", r"\btennet",
                   r"\benergy infrastructure", r"energie-?infrastru", r"\bblackout", r"stromausfall", r"stroomstoring", r"panne de courant", r"\bpipeline")

SECTIONS = [
    {"key": "far_left", "title": {"en": "Far-left extremism and direct action", "nl": "Extreemlinks en directe actie", "fr": "Extrême gauche et action directe"},
     "means": {"en": "Direct-action groups have attacked grid assets before (for example the arson attack on grid cables in Berlin on 3 January 2026). "
                     "A similar act near an Elia Group site can cut local supply and puts field crews at risk.",
               "nl": "Groepen die directe actie voeren, hebben al eerder netinfrastructuur aangevallen (bijvoorbeeld de brandstichting aan netkabels in Berlijn "
                     "op 3 januari 2026). Een gelijkaardige daad bij een site van Elia Group kan de lokale stroomvoorziening onderbreken en brengt "
                     "veldploegen in gevaar.",
               "fr": "Des groupes d'action directe ont déjà attaqué des infrastructures de réseau (par exemple l'incendie criminel de câbles à Berlin "
                     "le 3 janvier 2026). Un acte similaire près d'un site d'Elia Group peut couper l'alimentation locale et met les équipes de terrain en danger."},
     "do": {"en": "Corporate Security: check site security and patrols at the nearest sites; watch for claims of responsibility and copycat incidents.",
            "nl": "Corporate Security: controleer de beveiliging en patrouilles op de dichtstbijzijnde sites; volg opeisingen en navolgingsacties op.",
            "fr": "Sûreté d'entreprise : vérifier la sécurité et les rondes sur les sites les plus proches ; surveiller les revendications et les actes d'imitation."}},
    {"key": "state_hybrid", "title": {"en": "State and hybrid threats", "nl": "Statelijke en hybride dreigingen", "fr": "Menaces étatiques et hybrides"},
     "means": {"en": "State-linked actors probe control systems, offshore assets and subsea cables; incidents elsewhere in Europe show the methods "
                     "that can be used against Elia Group.",
               "nl": "Actoren met banden met een staat verkennen controlesystemen, offshore-installaties en onderzeese kabels; incidenten elders in Europa "
                     "tonen welke methoden tegen Elia Group kunnen worden ingezet.",
               "fr": "Des acteurs liés à des États sondent les systèmes de contrôle, les installations en mer et les câbles sous-marins ; les incidents "
                     "ailleurs en Europe montrent les méthodes qui peuvent être utilisées contre Elia Group."},
     "do": {"en": "ICT security / CERT liaison: check for the same indicators in Elia systems; watch for drone sightings near coastal and offshore sites.",
            "nl": "ICT-security / CERT-contactpunt: zoek dezelfde indicatoren in de systemen van Elia; volg dronewaarnemingen bij kust- en offshoresites op.",
            "fr": "Sécurité ICT / liaison CERT : rechercher les mêmes indicateurs dans les systèmes d'Elia ; surveiller les observations de drones près "
                  "des sites côtiers et en mer."}},
    {"key": "projects", "title": {"en": "Ventilus, Boucle du Hainaut and data centres", "nl": "Ventilus, Boucle du Hainaut en datacenters",
                                  "fr": "Ventilus, Boucle du Hainaut et centres de données"},
     "means": {"en": "Opposition, court decisions or incidents on build projects can delay them, and each month of delay has a cost (see the Project Risk Radar). "
                     "New data centres change where load and security attention are needed.",
               "nl": "Verzet, rechterlijke beslissingen of incidenten bij bouwprojecten kunnen ze vertragen, en elke maand vertraging kost geld (zie de "
                     "Project Risk Radar). Nieuwe datacenters veranderen waar belasting en beveiligingsaandacht nodig zijn.",
               "fr": "L'opposition, les décisions de justice ou les incidents sur les chantiers peuvent les retarder, et chaque mois de retard a un coût "
                     "(voir le Project Risk Radar). Les nouveaux centres de données changent les endroits où la charge et l'attention sécuritaire sont nécessaires."},
     "do": {"en": "Permitting and stakeholder teams: confirm with the source and update the project's case; watch for the next decision date or protest call.",
            "nl": "Vergunnings- en stakeholderteams: bevestig bij de bron en werk het dossier van het project bij; volg de volgende beslissingsdatum of "
                  "protestoproep op.",
            "fr": "Équipes permis et parties prenantes : confirmer auprès de la source et mettre à jour le dossier du projet ; surveiller la prochaine "
                  "date de décision ou le prochain appel à manifester."}},
    {"key": "geopolitics", "title": {"en": "War and geopolitics", "nl": "Oorlog en geopolitiek", "fr": "Guerre et géopolitique"},
     "means": {"en": "Raises the threat level for critical infrastructure in Belgium and Germany and can move gas and power prices.",
               "nl": "Verhoogt het dreigingsniveau voor kritieke infrastructuur in België en Duitsland en kan de gas- en stroomprijzen doen bewegen.",
               "fr": "Relève le niveau de menace pour les infrastructures critiques en Belgique et en Allemagne et peut faire bouger les prix du gaz et "
                     "de l'électricité."},
     "do": {"en": "Watch for changes in the national threat level (OCAM/CUTA in Belgium, BSI and BfV in Germany) and for EU or NATO decisions that "
                  "affect energy security.",
            "nl": "Volg wijzigingen van het nationale dreigingsniveau (OCAD in België, BSI en BfV in Duitsland) en EU- of NAVO-beslissingen die de "
                  "energiezekerheid raken.",
            "fr": "Surveiller les changements du niveau de menace national (OCAM en Belgique, BSI et BfV en Allemagne) et les décisions de l'UE ou de "
                  "l'OTAN qui touchent la sécurité énergétique."}},
    {"key": "travel", "title": {"en": "Middle East: travellers", "nl": "Midden-Oosten: reizigers", "fr": "Moyen-Orient : voyageurs"},
     "means": {"en": "Staff travelling to or through the region may face airspace closures, evacuations or a changed security situation.",
               "nl": "Medewerkers die naar of via de regio reizen, kunnen te maken krijgen met gesloten luchtruim, evacuaties of een gewijzigde "
                     "veiligheidssituatie.",
               "fr": "Le personnel qui se rend dans la région ou y transite peut faire face à des fermetures d'espace aérien, des évacuations ou une "
                     "situation sécuritaire modifiée."},
     "do": {"en": "HR travel desk: check planned trips against the official travel advice (Belgian and German foreign ministries) and inform travellers.",
            "nl": "HR-reisdienst: toets geplande reizen aan het officiële reisadvies (Belgische en Duitse ministeries van Buitenlandse Zaken) en "
                  "informeer de reizigers.",
            "fr": "Service voyages RH : vérifier les déplacements prévus au regard des conseils officiels aux voyageurs (ministères belge et allemand "
                  "des Affaires étrangères) et informer les voyageurs."}},
]
SECTION_BY_KEY = {s["key"]: s for s in SECTIONS}

UI = {
    "en": {"stay_alert": "Stay alert", "calm": "Calm", "quiet": "Quiet: nothing that matters for Elia in this window.",
           "alert_line": "{n} item(s) need attention. Top: {top}.", "calm_line": "Nothing confirmed or reported threatens Elia Group sites in the last {h} hours.",
           "watch": " {m} item(s) to watch below.", "nearest": " Nearest Elia Group site: {site} ({km} km).", "concerns": "Concerns {name}. ",
           "evidence": "{docs} article(s), {ind} independent publisher(s); copies of the same story count once.", "from": "{km} km from {site}",
           "labels": {"confirmed": "confirmed", "reported": "reported", "unconfirmed": "unconfirmed"},
           "regions": {"BE": "Belgium (Elia)", "50HZ": "Eastern Germany and Hamburg (50Hertz)", "OTHER": "Outside the Elia Group regions"}},
    "nl": {"stay_alert": "Blijf alert", "calm": "Rustig", "quiet": "Rustig: niets dat ertoe doet voor Elia in deze periode.",
           "alert_line": "{n} item(s) vragen aandacht. Belangrijkste: {top}.", "calm_line": "Niets bevestigd of gemeld bedreigt sites van Elia Group in de laatste {h} uur.",
           "watch": " {m} item(s) om op te volgen hieronder.", "nearest": " Dichtstbijzijnde site van Elia Group: {site} ({km} km).",
           "concerns": "Betreft {name}. ", "evidence": "{docs} artikel(s), {ind} onafhankelijke uitgever(s); kopieën van hetzelfde verhaal tellen één keer.",
           "from": "{km} km van {site}", "labels": {"confirmed": "bevestigd", "reported": "gemeld", "unconfirmed": "niet bevestigd"},
           "regions": {"BE": "België (Elia)", "50HZ": "Oost-Duitsland en Hamburg (50Hertz)", "OTHER": "Buiten de regio's van Elia Group"}},
    "fr": {"stay_alert": "Restez vigilants", "calm": "Calme", "quiet": "Calme : rien d'important pour Elia sur cette période.",
           "alert_line": "{n} élément(s) demandent de l'attention. Principal : {top}.",
           "calm_line": "Rien de confirmé ou rapporté ne menace les sites d'Elia Group ces {h} dernières heures.", "watch": " {m} élément(s) à suivre ci-dessous.",
           "nearest": " Site d'Elia Group le plus proche : {site} ({km} km).", "concerns": "Concerne {name}. ",
           "evidence": "{docs} article(s), {ind} éditeur(s) indépendant(s) ; les copies d'un même article ne comptent qu'une fois.",
           "from": "à {km} km de {site}", "labels": {"confirmed": "confirmé", "reported": "rapporté", "unconfirmed": "non confirmé"},
           "regions": {"BE": "Belgique (Elia)", "50HZ": "Allemagne de l'Est et Hambourg (50Hertz)", "OTHER": "Hors des régions d'Elia Group"}},
}


def _text(e: Event) -> str:
    return f"{e.title}. {e.summary or ''}"


def _project(text: str) -> dict | None:
    low = text.lower()
    for pr in grid_projects.PROJECTS:
        if any(t.lower() in low for t in pr["terms"]):
            return pr
    return None


def classify(text: str, country: str | None = None) -> tuple[str | None, list[str]]:
    """The one section an item belongs to (strongest first) and the words that put it there."""
    cats = taxonomy.tag(text)
    if "cyber_hybrid" in cats and BENIGN_DRONE.search(text) and not hits_any(text, (r"\bcyber", r"ransomware", r"\bhack", r"espionage", r"sabota")):
        cats.pop("cyber_hybrid")

    def hits(rx: re.Pattern) -> list[str]:
        return sorted({m.group(0).lower() for m in rx.finditer(text)})[:4]

    pr = _project(text)
    if hits(FAR_LEFT) or ("sabotage_physical" in cats and not hits(STATE_ACTOR)):
        return "far_left", hits(FAR_LEFT) or cats.get("sabotage_physical", [])
    if "cyber_hybrid" in cats or (hits(STATE_ACTOR) and hits(STATE_ACT)):
        return "state_hybrid", (hits(STATE_ACTOR) + cats.get("cyber_hybrid", hits(STATE_ACT)))[:4]
    home = (country or "").upper() in ("BE", "DE", "NL", "LU", "FR") or bool(HOME.search(text))
    if pr or (hits(DATA_CENTRES) and home):
        return "projects", [pr["name"]] if pr else hits(DATA_CENTRES)
    if hits(MIDDLE_EAST) and hits(TRAVEL):
        return "travel", (hits(MIDDLE_EAST) + hits(TRAVEL))[:4]
    if hits(GEOPOLITICS):
        return "geopolitics", hits(GEOPOLITICS)
    return None, []


def hits_any(text: str, patterns: tuple[str, ...]) -> bool:
    return any(re.search(p, text, re.I) for p in patterns)


def _nearest_site(lat: float, lon: float) -> dict:
    """Nearest office, tracked project or substation, with its distance (straight line)."""
    from .radar import _substations

    sites = [{"name": o["name"], "kind": "office", "lat": o["lat"], "lon": o["lon"]} for o in OFFICES]
    sites += [{"name": g["name"], "kind": "site", "lat": g["lat"], "lon": g["lon"]} for g in GROUP_SITES]
    sites += [{"name": p["name"], "kind": "project", "lat": p["lat"], "lon": p["lon"]} for p in grid_projects.PROJECTS]
    sites += [{"name": b["name"], "kind": "substation", "lat": b["lat"], "lon": b["lon"]} for b in _substations()]
    best = min(sites, key=lambda s: _km(lat, lon, s["lat"], s["lon"]))
    return {"name": best["name"], "kind": best["kind"], "distance_km": round(_km(lat, lon, best["lat"], best["lon"]), 1)}


def severity(section: str, text: str, label: str, near_km: float | None, cats: dict) -> tuple[int, list[str]]:
    """0-3 with the reason for every step."""
    why: list[str] = []
    level = {"far_left": 2, "state_hybrid": 2}.get(section, 1)
    why.append(f"{SECTION_BY_KEY[section]['title']['en']}: base {level}")
    asset = ENERGY_ASSET.search(text)
    if section in ("far_left", "state_hybrid") and asset:
        level += 1
        why.append(f"names energy infrastructure ('{asset.group(0).lower()}'): +1")
    if section == "projects":
        stage = taxonomy.permit_stage(text) if "permit_legal" in cats else None
        if stage in ("suspended", "annulled"):
            level = 2
            why.append(f"permit {stage} on a tracked project: 2")
        elif "sabotage_physical" in cats or "opposition" in cats:
            level = 2
            why.append("protest or physical threat on a tracked project: 2")
    if near_km is not None and near_km <= NEAR_SITE_KM and level < 3 and section in ("far_left", "state_hybrid", "projects"):
        level += 1
        why.append(f"within {NEAR_SITE_KM:g} km of an Elia Group site ({near_km} km): +1")
    level = min(level, 3)
    if label == "unconfirmed" and level > 2:
        level = 2
        why.append("unconfirmed: capped at 2 until a second independent source or an official one reports it")
    return level, why


def _sources(docs: list[SourceDocument], limit: int = 3) -> list[dict]:
    docs = sorted([d for d in docs if d.is_independent], key=lambda d: (d.trust_tier, -(d.published_at.timestamp() if d.published_at else 0)))
    out, seen = [], set()
    for d in docs:
        if d.publisher.lower() in seen:
            continue
        seen.add(d.publisher.lower())
        out.append({"publisher": d.publisher, "url": d.url, "title": d.title, "published_at": d.published_at.isoformat() if d.published_at else None,
                    "trust_tier": d.trust_tier, "category": d.category})
        if len(out) >= limit:
            break
    return out


def _first_sentence(s: str, n: int = 260) -> str:
    s = re.sub(r"\s+", " ", s or "").strip()
    m = re.match(r"(.{40,}?[.!?])\s", s + " ")
    return (m.group(1) if m else s)[:n]


def build(db: Session, org_id: int, hours: int = 48, lang: str = "en", now=None, region_filter: str | None = None) -> dict:
    now = now or utcnow()
    lang = lang if lang in UI else "en"
    t = UI[lang]
    since = now - timedelta(hours=hours)
    show_synthetic = get_settings().show_synthetic_events
    q = (select(Event).where(Event.org_id == org_id, Event.status != "superseded", Event.first_published_at >= since)
         .order_by(Event.first_published_at.desc()).limit(3000))
    # The section rules are this brief's relevance filter, so items the general news filter hid are read too
    # (that filter is trained on market news and hides security items); synthetic items stay out.
    events = [e for e in db.scalars(q).unique().all() if show_synthetic or e.data_origin != "synthetic"]

    picked = []
    for e in events:
        section, matched = classify(_text(e), e.country)
        if section:
            picked.append((e, section, matched))
    docs_by_event: dict[int, list[SourceDocument]] = {}
    if picked:
        for d in db.scalars(select(SourceDocument).where(SourceDocument.event_id.in_([e.id for e, _, _ in picked]))):
            docs_by_event.setdefault(d.event_id, []).append(d)

    items, seen_titles = [], set()
    for e, section, matched in picked:
        text = _text(e)
        key = re.sub(r"\W+", " ", e.title.lower())[:70]
        if key in seen_titles:
            continue
        seen_titles.add(key)
        label = LABELS.get(e.status, "unconfirmed")
        located = e.lat is not None and e.lon is not None and e.geo_precision in ("point", "city")
        near = _nearest_site(e.lat, e.lon) if located else None
        dist = {o["key"]: round(_km(e.lat, e.lon, o["lat"], o["lon"]), 1) for o in OFFICES} if located else None
        cats = taxonomy.tag(text)
        level, why = severity(section, text, label, near["distance_km"] if near else None, cats)
        sec = SECTION_BY_KEY[section]
        pr = _project(text)
        means = sec["means"][lang] + (t["nearest"].format(site=near["name"], km=near["distance_km"]) if near else "")
        if pr:
            means = t["concerns"].format(name=pr["name"]) + means
        reg = region(text, e.country, e.lat if located else None, e.lon if located else None)
        if region_filter and reg != region_filter:
            continue
        n_ind = e.independent_source_count or 0
        items.append({
            "event_id": e.id, "section": section, "severity": level, "severity_reason": why, "label": label, "status": e.status,
            "what_happened": {"headline": e.title, "summary": _first_sentence(e.summary or "") if (e.summary or "") != e.title else ""},
            "what_it_means": means, "what_to_do": sec["do"][lang], "region": reg, "region_label": t["regions"][reg],
            "matched": matched, "sources": _sources(docs_by_event.get(e.id, [])), "source_count": e.document_count, "independent_sources": n_ind,
            "evidence_note": t["evidence"].format(docs=e.document_count, ind=n_ind),
            "published_at": e.first_published_at.isoformat() if e.first_published_at else None,
            "new": bool(e.first_detected_at and e.first_detected_at >= now - timedelta(hours=24)),
            "developing": bool(e.last_updated_at and e.first_detected_at and e.last_updated_at - e.first_detected_at > timedelta(hours=2)),
            "place": {"country": e.country, "region": e.region, "lat": e.lat, "lon": e.lon, "precision": e.geo_precision} if located else None,
            "km_from": dist, "nearest_site": near, "data_origin": e.data_origin,
        })

    items.sort(key=lambda i: (-i["severity"], {"confirmed": 0, "reported": 1, "unconfirmed": 2}[i["label"]], i["published_at"] or ""), reverse=False)
    sections = []
    for s in SECTIONS:
        rows = [i for i in items if i["section"] == s["key"]][:6]
        sections.append({"key": s["key"], "title": s["title"].get(lang, s["title"]["en"]), "items": rows, "quiet": not rows,
                         "quiet_text": t["quiet"] if not rows else None, "max_severity": max((r["severity"] for r in rows), default=0)})
    shown = [i for s in sections for i in s["items"]]
    attention = [i for i in shown if i["severity"] >= 3 or (i["severity"] >= 2 and i["label"] in ("confirmed", "reported"))]
    status = "stay_alert" if attention else "calm"
    if attention:
        top = attention[0]
        where = ", " + t["from"].format(km=top["nearest_site"]["distance_km"], site=top["nearest_site"]["name"]) if top["nearest_site"] else ""
        line = t["alert_line"].format(n=len(attention), top=f"{top['what_happened']['headline']} ({t['labels'][top['label']]}{where})")
    else:
        line = t["calm_line"].format(h=hours)
    watch = [i for i in shown if i not in attention]
    if watch:
        line += t["watch"].format(m=len(watch))
    points = [{"event_id": i["event_id"], "lat": i["place"]["lat"], "lon": i["place"]["lon"], "section": i["section"], "severity": i["severity"],
               "label": i["label"], "title": i["what_happened"]["headline"], "km_from_elia_hq": i["km_from"]["elia-hq"]} for i in shown if i["place"]]
    return {
        "version": VERSION, "taxonomy_version": taxonomy.VERSION, "generated_at": now.isoformat(), "window_hours": hours, "lang": lang,
        "status": {"value": status, "label": t[status],
                   "reason": (f"{len(attention)} confirmed or reported item(s) at severity 2+, or any item at 3" if attention
                              else "no confirmed or reported item at severity 2 or more, and none at 3")},
        "bottom_line": line,
        "counts": {"items": len(shown), "attention": len(attention), "new": sum(1 for i in shown if i["new"]),
                   "by_label": {k: sum(1 for i in shown if i["label"] == k) for k in ("confirmed", "reported", "unconfirmed")},
                   "by_region": {k: sum(1 for i in shown if i["region"] == k) for k in ("BE", "50HZ", "OTHER")}},
        "regions": [{"key": k, "label": v} for k, v in t["regions"].items()], "region_filter": region_filter,
        "sections": sections,
        "map": {"offices": OFFICES, "sites": GROUP_SITES, "points": points},
        "definition": {
            "severity": "0-3, the shape of the ENTSO-E incident scale: 1 context, 2 a security threat in the region or a stopped permit on a tracked project, "
                        "3 an attack on energy infrastructure or a threat within 50 km of an Elia Group site. Scored from public text, not measured; "
                        "unconfirmed items are capped at 2.",
            "labels": "confirmed = official or primary source; reported = two or more independent publishers; unconfirmed = one publisher or sources disagree. "
                      "Syndicated copies never count.",
            "distance": "Straight-line km from the place named in the text (city level) to Elia HQ (Brussels), 50Hertz HQ (Berlin) and the nearest "
                        "Elia Group site, tracked project or substation (approximate public locations).",
            "region": "BE = Belgium (Elia); 50HZ = the 50Hertz control area (Berlin, Brandenburg, Hamburg, Mecklenburg-Vorpommern, Saxony, "
                      "Saxony-Anhalt, Thuringia); OTHER = elsewhere (context, e.g. methods seen abroad). From the place in the text, else place names.",
            "status": "Stay alert when any confirmed or reported item is at severity 2 or more, or any item is at 3; otherwise Calm.",
        },
        "privacy": "Public sources only. Headlines, places and publishers; no personal data and no profiles of individuals are stored or shown.",
    }


def to_text(brief: dict) -> str:
    """Plain-text version for messaging (alert bot) and copy-paste: bottom line first, then one line per item."""
    t = UI.get(brief.get("lang", "en"), UI["en"])
    lines = [f"GridEye ({brief['status']['label']}): {brief['bottom_line']}"]
    for s in brief["sections"]:
        lines.append(f"\n{s['title']}")
        if s["quiet"]:
            lines.append(f"  {s['quiet_text']}")
        for i in s["items"]:
            src = i["sources"][0]["publisher"] if i["sources"] else "-"
            km = ", " + t["from"].format(km=i["km_from"]["elia-hq"], site="Elia HQ") if i["km_from"] else ""
            lines.append(f"  [{i['severity']}] {i['what_happened']['headline']} ({t['labels'][i['label']].upper()}, {src}{km})")
    return "\n".join(lines)


__all__ = ["VERSION", "OFFICES", "GROUP_SITES", "SECTIONS", "build", "classify", "region", "severity", "to_text"]
