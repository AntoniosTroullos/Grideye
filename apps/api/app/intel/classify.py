"""Deterministic event classification and claim extraction.

These rules run on every document, with or without an LLM. An LLM may later enrich
summaries and implications, but classification, evidence status and scores never
depend on it alone.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .text import sentences

EVENT_TYPES: dict[str, dict] = {
    # Risk types first (scoring-v3, 2026-12-06): security, weather and permit signals for the risk radar.
    "security_threat": {"label": "Security threat (sabotage, theft, cyber, drones)", "patterns": [
        r"\bsabot", r"\barson\b", r"brandstichting", r"incendie criminel", r"brandanschlag", r"\banschlag", r"\bvandal", r"\bexplosives?\b",
        r"copper theft", r"cable theft", r"koperdiefstal", r"kabeldiefstal", r"vol de c[âa]bles?", r"vol de cuivre", r"metal theft", r"\bkupferdiebstahl",
        r"\bcyber", r"ransomware", r"\bhack(ed|ers?|ing)?\b", r"\bdrones? (over|above|sighted|spotted)", r"\bdrohnen?\b", r"hybrid (threat|attack|warfare)",
        r"espionage", r"spionage", r"spy ship", r"shadow fleet", r"schaduwvloot", r"anchor drag", r"(sub ?sea|undersea|onderzee|seabed) (cable|infrastructure)"]},
    "extreme_weather": {"label": "Extreme weather", "patterns": [
        r"\bstorms?\b", r"temp[êe]te", r"\bsturm", r"\bfloods?\b", r"flooding", r"overstroming", r"inondation", r"hochwasser", r"heat ?wave",
        r"hittegolf", r"canicule", r"lightning", r"bliksem", r"\bice load", r"wildfire", r"\bdrought\b", r"weather warning", r"code (orange|red|rood|rouge)"]},
    "permit_decision": {"label": "Permit or court decision", "patterns": [
        r"council of state", r"raad van state", r"conseil d.[ée]tat", r"vergunningsbetwisting", r"permits? (granted|approved|issued|refused|annulled|suspended)",
        r"\bvergunning", r"\bpermis (unique|d.environnement|d.urbanisme)", r"public inquiry", r"enqu[êe]te publique", r"openbaar onderzoek", r"planfeststellung",
        r"\bappeals? (against|filed|lodged|rejected)", r"\bberoep\b", r"\brecours\b", r"\bschorsing", r"\bannul(led|ment)\b"]},
    "grid_incident": {"label": "Grid incident", "patterns": [r"\boutage", r"\bblackout", r"\bgrid fault", r"\btripped\b", r"\bcyber ?attack", r"\bincident\b", r"\bfire at\b", r"\bdamaged?\b.*\bcable"]},
    "supply_disruption": {"label": "Supply-chain disruption", "patterns": [r"\bshortage", r"\bdelay(s|ed)?\b", r"\bdisruption", r"\binsolven", r"\bbankrupt", r"\bforce majeure", r"\blead times?\b", r"\bstrike\b", r"\bfactory (fire|closure)"]},
    "acquisition": {"label": "Acquisition / M&A", "patterns": [r"\bacquir", r"\bacquisition", r"\btakeover", r"\bmerger\b", r"\bto buy\b", r"\bbuys\b", r"\bstake in\b", r"\bdivest"]},
    "capital_markets": {"label": "Capital markets / IPO", "patterns": [r"\bipo\b", r"\binitial public offering", r"\blisting\b", r"\bgreen bond", r"\bbond issue", r"\bshare offering", r"\bcapital increase"]},
    "regulatory": {"label": "Regulatory / policy", "patterns": [r"\bregulation\b", r"\bdirective\b", r"\bconsultation", r"\bnetwork code", r"\bacer\b", r"\bcreg\b", r"\bbnetza\b", r"\btariff", r"\bdelegated act", r"\bimplementing act", r"\bthe commission (adopted|proposed|published)", r"\bregulator\b", r"\blegislat"]},
    "investment": {"label": "Investment", "patterns": [r"\binvest", r"\bfunding\b", r"\braises?\b", r"\bfinancing", r"\bfinal investment decision", r"\bfid\b", r"\bcapex\b", r"\bgrant\b"]},
    "contract_award": {"label": "Contract award", "patterns": [r"\bawarded?\b", r"\bcontract\b", r"\bframework agreement", r"\bselected\b", r"\border(ed)? for\b", r"\bpreferred supplier", r"\btender"]},
    "partnership": {"label": "Partnership", "patterns": [r"\bpartnership", r"\bpartners? with\b", r"\bjoint venture", r"\bmemorandum of understanding", r"\bmou\b", r"\bcollaborat", r"\balliance\b", r"\bcooperation agreement"]},
    "market_entry": {"label": "Market entry / exit", "patterns": [r"\bexit\b", r"\bwithdraw", r"\bpull(s|ed)? out\b", r"\benters? the\b.*\bmarket", r"\bexpands? into\b", r"\bmarket entry", r"\bnew market\b", r"\bopens? .* office in\b"]},
    "project_milestone": {"label": "Project milestone", "patterns": [r"\bcommission(ed|ing)\b", r"\benergi[sz]ed\b", r"\binaugurat", r"\bconstruction (start|begins|started)", r"\bgrid connection\b", r"\bcompleted\b", r"\bfirst power\b", r"\bpermit (granted|approved)"]},
    "technology": {"label": "Technology development", "patterns": [r"\bbreakthrough", r"\bpilot\b", r"\bdemonstrat", r"\bprototype", r"\bworld first", r"\brecord\b", r"\bunveil", r"\blaunch(es|ed)?\b", r"\btrial\b"]},
    "leadership": {"label": "Leadership change", "patterns": [r"\bappoint", r"\bnew ceo\b", r"\bsteps? down\b", r"\bresign"]},
    "publication": {"label": "Report or study", "patterns": [
        r"\bstud(y|ies)\b", r"\breport\b", r"\boutlook\b", r"\bten year statement\b", r"\bmonitoring\b", r"\broadmap\b", r"\bwhite paper\b",
        r"\bstudie\b", r"\brapport\b", r"\bpublication\b", r"\bscenarios\b", r"\bnewsletter\b", r"\bexplained\b", r"\bcomparison\b"]},
}

TYPE_ORDER = [
    "security_threat", "grid_incident", "extreme_weather", "permit_decision", "supply_disruption", "acquisition", "capital_markets", "regulatory", "investment",
    "contract_award", "partnership", "market_entry", "project_milestone", "technology", "leadership", "publication",
]

TECHNOLOGIES: dict[str, list[str]] = {
    "offshore wind": [r"offshore wind"],
    "onshore wind": [r"onshore wind"],
    "solar PV": [r"\bsolar\b", r"\bphotovoltaic", r"\bpv\b"],
    "battery storage": [r"\bbatter(y|ies)\b", r"\bbess\b", r"energy storage"],
    "HVDC": [r"\bhvdc\b", r"direct current"],
    "interconnector": [r"interconnector", r"cross-border (line|link|capacity)"],
    "hydrogen": [r"hydrogen", r"electroly[sz]er"],
    "grid-enhancing technologies": [r"dynamic line rating", r"\bdlr\b", r"grid-enhancing", r"power flow control", r"advanced conductor", r"topology optimi"],
    "transformers": [r"transformer"],
    "cables": [r"\bcables?\b", r"subsea cable", r"export cable"],
    "substations": [r"substation"],
    "flexibility": [r"\bflexibility\b", r"demand response", r"\bvpp\b", r"virtual power plant"],
    "digital & AI": [r"digital twin", r"artificial intelligence", r"\bai\b", r"machine learning"],
    "nuclear / SMR": [r"\bnuclear\b", r"small modular reactor", r"\bsmr\b"],
    "heat pumps": [r"heat pump"],
}

LEGAL_STAGES = [
    ("in_force", [r"(?<!will )enters? into force", r"entered into force", r"applies from", r"now in force", r"takes effect"]),
    ("adopted", [r"\badopted\b", r"\bapproved\b", r"\bpublished in the official journal", r"\bfinal decision"]),
    ("consultation", [r"\bconsultation\b", r"\bcall for evidence", r"\bstakeholders? (are )?invited"]),
    ("draft_proposal", [r"\bproposal\b", r"\bproposed\b", r"\bdraft\b"]),
]

DENY = [r"\bden(y|ies|ied)\b", r"\bnot true\b", r"\brejects? (the )?reports?", r"\bno plans?\b", r"\bdismiss(es|ed) (the )?(reports?|speculation)", r"\bcategorically\b"]
UNCERTAIN = [r"\breportedly\b", r"\bsources (say|said|familiar)", r"\brumou?r", r"\bconsidering\b", r"\bin talks\b", r"\bcould\b", r"\bmay\b", r"\bexploring\b", r"\bunconfirmed\b", r"\baccording to people"]

_MW = re.compile(r"(\d+(?:[.,]\d+)?)\s*(GW|MW|MWh|GWh)\b", re.I)
_EUR = re.compile(r"(?:€|EUR\s?)(\d+(?:[.,]\d+)?)\s*(bn|billion|m|million|mn)?|(\d+(?:[.,]\d+)?)\s*(bn|billion|m|million)\s*(?:euros?|EUR)", re.I)
_DATE = re.compile(r"\b(?:by|until|before|deadline(?: of)?|closes on)\s+(\d{1,2}\s+(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{4})", re.I)


def _any(patterns: list[str], text: str) -> bool:
    return any(re.search(p, text) for p in patterns)


def classify(text: str) -> tuple[str, dict[str, int]]:
    low = text.lower()
    hits = {t: sum(1 for p in EVENT_TYPES[t]["patterns"] if re.search(p, low)) for t in TYPE_ORDER}
    hits = {t: n for t, n in hits.items() if n}
    if not hits:
        return "general", {}
    best = max(hits.values())
    # Ties resolve by TYPE_ORDER (most consequential first); a single weak hit on a
    # high-order type does not beat several hits on another.
    for t in TYPE_ORDER:
        if hits.get(t, 0) == best:
            return t, hits
    return "general", hits


def technologies(text: str) -> list[str]:
    low = text.lower()
    return [name for name, pats in TECHNOLOGIES.items() if _any(pats, low)]


def legal_stage(text: str) -> str | None:
    low = text.lower()
    for stage, pats in LEGAL_STAGES:
        if _any(pats, low):
            return stage
    return None


def polarity(sentence: str) -> str:
    low = sentence.lower()
    if _any(DENY, low):
        return "deny"
    if _any(UNCERTAIN, low):
        return "uncertain"
    return "assert"


def capacity_mw(text: str) -> float | None:
    best = None
    for num, unit in _MW.findall(text):
        v = float(num.replace(",", "."))
        unit = unit.upper()
        if unit in ("GW", "GWH"):
            v *= 1000
        if unit in ("MW", "GW"):
            best = max(best or 0, v)
    return best


def amount_m_eur(text: str) -> float | None:
    best = None
    for m in _EUR.finditer(text):
        num = m.group(1) or m.group(3)
        unit = (m.group(2) or m.group(4) or "").lower()
        v = float(num.replace(",", ""))
        if unit in ("bn", "billion"):
            v *= 1000
        elif unit in ("m", "million", "mn"):
            pass
        else:
            v = v / 1_000_000  # bare euros
        best = max(best or 0, v)
    return best


def deadline_text(text: str) -> str | None:
    m = _DATE.search(text)
    return m.group(1) if m else None


@dataclass
class ExtractedClaim:
    text: str
    claim_type: str
    polarity: str
    company_names: list[str] = field(default_factory=list)
    quantity: float | None = None
    unit: str | None = None


def extract_claims(text: str, event_type: str, company_names: list[str]) -> list[ExtractedClaim]:
    """Keep factual-looking sentences that mention a known company, a quantity or the event's trigger words."""
    out: list[ExtractedClaim] = []
    pats = EVENT_TYPES.get(event_type, {}).get("patterns", [])
    for s in sentences(text)[:25]:
        low = s.lower()
        mentioned = [n for n in company_names if re.search(r"(?<![A-Za-z])" + re.escape(n.lower()) + r"(?![a-z])", low)]
        has_trigger = _any(pats, low)
        mw = capacity_mw(s)
        eur = amount_m_eur(s)
        if not (has_trigger or (mentioned and (mw or eur))):
            continue
        qty, unit = (mw, "MW") if mw else ((eur, "EUR m") if eur else (None, None))
        out.append(ExtractedClaim(text=s[:600], claim_type=event_type, polarity=polarity(s), company_names=mentioned, quantity=qty, unit=unit))
        if len(out) >= 6:
            break
    return out
