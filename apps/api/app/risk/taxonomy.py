"""Security and project risk taxonomy (``risk-taxonomy-v1``).

Rule-based, multilingual (EN, NL, FR, DE) patterns that tag a news item with the risk categories that can
affect grid assets, construction projects or future infrastructure planning. A tag says *what the text talks
about*; it is not a probability and not a finding. Every tag keeps the matched words as its reason.

Permit stages are their own ladder (``permit_stage``), separate from the EU legal stages used for regulation
(``draft_proposal`` / ``consultation`` / ``adopted`` / ``in_force``).
"""

from __future__ import annotations

import re

VERSION = "risk-taxonomy-v1"

#: key -> label, weight (1-5: how directly it can stop or damage a project or asset), definition, patterns.
CATEGORIES: dict[str, dict] = {
    "permit_legal": {
        "label": "Permits and courts", "weight": 4,
        "definition": "Permit decisions, appeals, suspensions or annulments by councils and courts.",
        "patterns": [r"\bappeals?\b", r"\bberoep", r"\brecours\b", r"\bschors", r"\bgeschorst", r"\bsuspen(d|sion)", r"\bannul", r"\bvernietig",
                     r"council of state", r"raad van state", r"conseil d.[ée]tat", r"vergunningsbetwisting", r"\brvvb\b", r"\bklage\b", r"verwaltungsgericht",
                     r"planfeststellung", r"\bpermits?\b", r"\bvergunning", r"\bpermis\b", r"public inquiry", r"enqu[êe]te publique", r"openbaar onderzoek", r"\bgrup\b"],
    },
    "opposition": {
        "label": "Local opposition", "weight": 2,
        "definition": "Protests, petitions, residents' or municipalities' objections.",
        "patterns": [r"\bprotest", r"\bpetiti", r"\bp[ée]tition", r"\briverains\b", r"\bomwonenden", r"\bbuurtbewoners", r"b[üu]rgerinitiative", r"\bactiegroep",
                     r"action group", r"\bopposition\b", r"\btegenstand", r"\bbezwa(ar|ren)", r"\bobjections?\b", r"\bmanifestation", r"\bbetoging", r"\bmayors?\b.*\b(against|oppose)",
                     r"burgemeesters?\b", r"bourgmestres?\b"],
    },
    "environment": {
        "label": "Nature and environment", "weight": 3,
        "definition": "Protected species and habitats, Natura 2000, archaeology, nitrogen rules that can stop works.",
        "patterns": [r"protected species", r"beschermde soorten", r"esp[èe]ces prot[ée]g[ée]es", r"natura ?2000", r"\bhabitats?\b", r"\bbats?\b", r"vleermuis", r"grassland",
                     r"grasland", r"arch(a)?eolog", r"\bnitrogen\b", r"stikstof", r"\bwetlands?\b", r"breeding birds", r"\bnest(ing)?\b"],
    },
    "sabotage_physical": {
        "label": "Sabotage, theft and physical attacks", "weight": 5,
        "definition": "Sabotage, arson, explosives, vandalism, intrusion or metal theft at grid sites.",
        "patterns": [r"\bsabot", r"\barson\b", r"brandstichting", r"incendie criminel", r"brandanschlag", r"\banschlag", r"\bvandal", r"\bexplosive", r"incendiary",
                     r"\brockets?\b", r"copper theft", r"cable theft", r"koperdiefstal", r"kabeldiefstal", r"vol de c[âa]bles?", r"vol de cuivre", r"metal theft",
                     r"\bkupferdiebstahl", r"\bbreak-?in\b", r"\bintrusion\b", r"\bstolen\b.*\b(cable|copper)"],
    },
    "cyber_hybrid": {
        "label": "Cyber and hybrid threats", "weight": 4,
        "definition": "Cyber attacks, drones over sites, espionage, damage to subsea cables, GPS jamming.",
        "patterns": [r"\bcyber", r"ransomware", r"\bhack(ed|ers?|ing)?\b", r"\bdrones?\b", r"\bdrohnen?\b", r"hybrid (threat|attack|warfare)", r"espionage", r"spionage",
                     r"spy ship", r"shadow fleet", r"schaduwvloot", r"anchor drag", r"(sub ?sea|undersea|onderzee|seabed) (cable|infrastructure)", r"gps jamming"],
    },
    "weather_climate": {
        "label": "Extreme weather", "weight": 3,
        "definition": "Storms, floods, heat, lightning, ice and wildfire that damage assets or stop works.",
        "patterns": [r"\bstorms?\b", r"temp[êe]te", r"\bsturm", r"\bfloods?\b", r"flooding", r"overstroming", r"inondation", r"hochwasser", r"heat ?wave", r"hittegolf",
                     r"canicule", r"lightning", r"bliksem", r"ice load", r"wildfire", r"\bdrought\b"],
    },
    "contractor_supply": {
        "label": "Contractors and supply", "weight": 3,
        "definition": "Contractor insolvency, strikes, equipment shortages or late deliveries on projects.",
        "patterns": [r"insolven", r"bankrupt", r"faillite", r"faillissement", r"\bcontractors?\b", r"\baannemer", r"\bstrikes?\b", r"\bstaking", r"\bgr[èe]ve",
                     r"\bstreik", r"shortage", r"\btekort", r"p[ée]nurie", r"lead times?", r"delivery delay"],
    },
    "cost_schedule": {
        "label": "Cost and schedule slip", "weight": 3,
        "definition": "Reported cost overruns, delays or postponements.",
        "patterns": [r"cost overrun", r"over budget", r"meerkost", r"surco[ûu]t", r"mehrkosten", r"costs? (rose|rising|increase|quadrupl|doubl|soar|spiral)",
                     r"\bdelay(s|ed)?\b", r"vertraging", r"\bretard", r"verz[öo]gerung", r"postpone", r"uitgesteld", r"report[ée]", r"\bhalt(s|ed)?\b", r"stilgelegd"],
    },
}

#: Permit ladder, strongest first: the first stage whose pattern matches is the stage of the item.
PERMIT_STAGES: list[tuple[str, str, list[str]]] = [
    ("annulled", "Permit annulled", [r"\bannul", r"\bvernietigd", r"\bcass[ée]", r"aufgehoben"]),
    ("suspended", "Permit suspended / works halted", [r"\bschors", r"\bgeschorst", r"\bsuspen(d|sion)", r"\bhalt(s|ed)?\b", r"stilgelegd", r"\bbaustopp", r"travaux (arr[êe]t|suspendu)"]),
    ("appeal_filed", "Appeal filed", [r"\bappeals?\b", r"in beroep", r"\bberoepen\b", r"\brecours\b", r"\bklage\b", r"\bklagt\b"]),
    ("appeal_rejected", "Appeal rejected", [r"(appeals?|objections?) (were |was )?(rejected|dismissed)", r"\bverworpen", r"\brejet", r"\babgewiesen"]),
    ("permit_granted", "Permit granted", [r"permits? (granted|approved|issued)", r"vergunning(en)? (is |zijn |werd |werden )?(toegekend|verleend)", r"permis (a [ée]t[ée] |est )?(octroy|d[ée]livr|accord)", r"\bgenehmigt", r"planfeststellungsbeschluss"]),
    ("public_inquiry", "Public inquiry / consultation", [r"public inquiry", r"enqu[êe]te publique", r"openbaar onderzoek", r"\bconsultation\b"]),
]
PERMIT_STAGE_LABELS = {k: label for k, label, _ in PERMIT_STAGES}
#: Extra weight of a permit stage on top of the category weight (a suspension stops works, a grant removes risk).
PERMIT_STAGE_WEIGHT = {"annulled": 2.0, "suspended": 1.5, "appeal_filed": 1.0, "appeal_rejected": 0.3, "permit_granted": 0.2, "public_inquiry": 0.5}

SECURITY_CATEGORIES = ("sabotage_physical", "cyber_hybrid")

_COMPILED = {k: [re.compile(p) for p in c["patterns"]] for k, c in CATEGORIES.items()}
_STAGES = [(k, [re.compile(p) for p in pats]) for k, _, pats in PERMIT_STAGES]


def tag(text: str) -> dict[str, list[str]]:
    """Risk categories the text talks about, each with the words that matched (its reason)."""
    low = (text or "").lower()
    out: dict[str, list[str]] = {}
    for key, pats in _COMPILED.items():
        hits = []
        for p in pats:
            m = p.search(low)
            if m:
                hits.append(m.group(0).strip())
        if hits:
            out[key] = sorted(set(hits))[:5]
    return out


def permit_stage(text: str) -> str | None:
    """Strongest permit stage the text reports, or None. Only meaningful when the text is about a permit."""
    low = (text or "").lower()
    for key, pats in _STAGES:
        if any(p.search(low) for p in pats):
            return key
    return None
