"""Turn current news into model scenarios (``news-rules-v1``).

Each rule needs two things in an event's title or summary: what happened (an outage, a strike, a price spike,
a cold spell...) and what it hit (an interconnector, a nuclear plant, gas supply...). The rule then sets a
transparent, rounded change to the base case. A scenario always names the event and the rule that fired, so
it is a "what if this news holds" stress test, not a claim about what will happen.
"""

from __future__ import annotations

import re

from .config import LINK_ALIASES, LINKS

VERSION = "news-rules-v1"
COUNTRY_WORDS = {"BE": r"belgi\w*", "DE": r"german\w*", "NL": r"netherlands|dutch", "FR": r"france|french", "GB": r"britain|british|\buk\b|england|scotland"}
OUTAGE = r"\b(outage|outages|tripped|trip|fault|failure|damaged?|offline|out of service|shut ?down|halted?|unavailable|cut|severed|repair)\b"


def _countries(text: str) -> list[str]:
    return [z for z, rx in COUNTRY_WORDS.items() if re.search(rx, text)]


def _link_for(text: str) -> str | None:
    for alias, key in LINK_ALIASES.items():
        if re.search(rf"\b{alias}\b", text):
            return key
    cs = set(_countries(text))
    for key, a, b, *_ in LINKS:
        if {a, b} <= cs:
            return key
    return None


def _plants_named(text: str, plants: list[dict]) -> list[dict]:
    hits = []
    for p in plants:
        word = re.split(r"[\s\-,(]", p["name"])[0].lower()
        if len(word) >= 5 and re.search(rf"\b{re.escape(word)}\b", text):
            hits.append(p)
    return hits


def scenarios_from_events(events: list[dict], plants: list[dict], limit: int = 5) -> list[dict]:
    """events: dicts with id, title, summary, priority, status, data_origin. Returns scenario dicts."""
    out, seen = [], set()
    nuclear_plants = [p for p in plants if p["fuel"] == "Nuclear"]
    for e in events:
        text = f"{e['title']} {e.get('summary') or ''}".lower()
        found: list[tuple[str, str, list[dict]]] = []
        if re.search(OUTAGE, text) and re.search(r"\b(interconnector|subsea cable|hvdc|cable|link|nemo|alegro|britned|ifa2?|eleclink)\b", text):
            link = _link_for(text)
            if link:
                label = next(lbl for k, *_, lbl in LINKS if k == link)
                found.append(("interconnector_outage", f"{label} unavailable", [{"type": "link_capacity", "link": link, "factor": 0.0}]))
        if re.search(r"\b(nuclear|reactor|doel|tihange)\b", text) and (re.search(OUTAGE, text) or re.search(r"\bstrike", text)):
            named = _plants_named(text, nuclear_plants)
            if named:
                found.append(("nuclear_plant_outage", f"{', '.join(p['name'] for p in named[:3])} offline",
                              [{"type": "plant_outage", "plant_ids": [p["id"] for p in named], "names": [p["name"] for p in named]}]))
            else:
                for z in _countries(text) or []:
                    if z != "GB":
                        found.append(("nuclear_outage", f"{z} nuclear availability -30%", [{"type": "fuel_capacity", "zone": z, "fuel": "nuclear", "factor": 0.7}]))
        if re.search(r"\bgas\b", text) and re.search(r"\b(price|prices|supply|supplies|lng)\b", text) and re.search(r"\b(spike|spikes|surge|surges|soar\w*|jump\w*|disruption|shortage|squeeze|record high)\b", text):
            found.append(("gas_price_spike", "Gas +40%", [{"type": "fuel_cost", "fuel": "gas", "factor": 1.4}]))
        if re.search(r"\b(cold snap|cold spell|freezing|heatwave|heat wave|polar vortex)\b", text):
            zs = [z for z in _countries(text) if z != "GB"] or None
            found.append(("demand_spike", f"Load +8%{' in ' + ', '.join(zs) if zs else ''}", [{"type": "load", "factor": 1.08, "zones": zs}]))
        if re.search(r"\b(dunkelflaute|low wind|wind lull|windless|wind drought)\b", text):
            found.append(("low_wind", "Wind output -50%", [{"type": "renewables", "groups": ["wind_onshore", "wind_offshore"], "factor": 0.5}]))
        for rule, what, changes in found:
            sig = repr(changes)
            if sig in seen:
                continue
            seen.add(sig)
            out.append({"key": f"news-{e['id']}-{rule}", "kind": "news", "title": f"News: {what}",
                        "description": f"If the reported situation holds: {what.lower()}. Triggered by \"{e['title'][:160]}\".",
                        "trigger": {"event_id": e["id"], "title": e["title"], "priority": e.get("priority"), "status": e.get("status"), "data_origin": e.get("data_origin"),
                                    "rule": rule, "rules_version": VERSION},
                        "changes": changes})
            if len(out) >= limit:
                return out
    return out


STANDARD = [
    {"key": "base", "kind": "base", "title": "Base case", "description": "This week's observed load, wind and solar with the calibrated fleet.", "changes": []},
    {"key": "be-nuclear-off", "kind": "standard", "title": "Belgian nuclear unavailable", "description": "All Belgian nuclear units offline (e.g. a fleet-wide inspection).",
     "changes": [{"type": "fuel_capacity", "zone": "BE", "fuel": "nuclear", "factor": 0.0}]},
    {"key": "nemo-alegro-out", "kind": "standard", "title": "Nemo Link and ALEGrO out", "description": "Both Belgian HVDC interconnectors unavailable at once.",
     "changes": [{"type": "link_capacity", "link": "BE-GB", "factor": 0.0}, {"type": "link_capacity", "link": "BE-DE", "factor": 0.0}]},
    {"key": "low-wind", "kind": "standard", "title": "Low-wind week", "description": "Wind output halved in every zone.",
     "changes": [{"type": "renewables", "groups": ["wind_onshore", "wind_offshore"], "factor": 0.5}]},
    {"key": "gas-spike", "kind": "standard", "title": "Gas price +50%", "description": "Gas-fired marginal costs up 50%.", "changes": [{"type": "fuel_cost", "fuel": "gas", "factor": 1.5}]},
]
