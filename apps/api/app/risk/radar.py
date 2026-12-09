"""Project delay radar (``risk-radar-v1``) and corridor siting screen (``siting-v1``).

For every tracked build project, the radar collects the live (non-noise) events that name it, tags each with the
risk categories of ``risk-taxonomy-v1`` and the permit stage it reports, and adds them up into a **risk index**
(0-100). The index is a weighted signal score, *not a probability*: it says how much credible, recent,
project-specific risk news there is, and every point is explained by the signals behind it.

Signal weight = category weight (1-5, the strongest category of the item)
              x evidence weight (confirmed 1.0, corroborated 0.8, unverified 0.4, disputed 0.2)
              x recency (half-life 60 days)
              + a permit-stage bonus (suspended / annulled weigh most).
The latest reported permit stage also counts as a standing term (suspended 4, annulled 5, appeal 2) x its evidence
weight, without decay, because a suspended permit stays suspended until a later item says otherwise.
Risk index = 100 x (1 - exp(-(sum of weights + standing term) / 8)), so a handful of strong, confirmed, recent signals reach "high".

The threat list gathers sabotage, theft, drone and cyber items located in the region and names the nearest tracked
project and transmission substation, so security teams can see copycat patterns near Elia Group assets. Items are
shown at site level only (no personal data, no attack details beyond the headline).
"""

from __future__ import annotations

import math
from datetime import timedelta

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..core.clock import utcnow
from ..core.models import Event
from ..infra.network import _km, dataset
from ..reference import grid_projects
from . import social, taxonomy

VERSION = "risk-radar-v1"
SITING_VERSION = "siting-v1"

EVIDENCE_WEIGHT = {"confirmed": 1.0, "corroborated": 0.8, "unverified": 0.4, "disputed": 0.2}
HALF_LIFE_DAYS = 60.0
#: A permit stage is a state, not news: the latest reported stage keeps counting, undecayed, until a later signal changes it.
STANDING_STAGE_WEIGHT = {"annulled": 5.0, "suspended": 4.0, "appeal_filed": 2.0, "public_inquiry": 0.5}
INDEX_SCALE = 8.0
LEVELS = ((60, "high"), (30, "elevated"), (1, "low"))
#: Region for the threat list: Belgium, the Netherlands, Germany, northern France and the southern North Sea.
REGION = {"lat": (47.0, 56.5), "lon": (-1.5, 15.5)}

DEFINITION = ("Risk index (0-100, risk-radar-v1): weighted score of the recent public signals that name the project. Each signal counts by its "
              "strongest risk category (1-5), its evidence status (confirmed 1.0 to disputed 0.2), its age (half-life 60 days) and the permit stage "
              "it reports; the latest permit stage adds a standing term that does not fade (suspended 4, annulled 5, appeal 2). 100 x (1 - exp(-sum / 8)). It is not a probability of delay.")


def _level(index: float) -> str:
    for floor, name in LEVELS:
        if index >= floor:
            return name
    return "quiet"


def _text(e: Event) -> str:
    return f"{e.title}. {e.summary or ''}"


def assess(e: Event, now=None) -> dict:
    """Risk reading of one event: categories with matched words, permit stage, and its weight with the reason."""
    now = now or utcnow()
    text = _text(e)
    cats = taxonomy.tag(text)
    stage = taxonomy.permit_stage(text) if "permit_legal" in cats else None
    if not cats:
        return {"categories": {}, "permit_stage": None, "weight": 0.0, "reason": "No risk category matched."}
    top = max(cats, key=lambda k: taxonomy.CATEGORIES[k]["weight"])
    cw = taxonomy.CATEGORIES[top]["weight"]
    ev = EVIDENCE_WEIGHT.get(e.status, 0.0)
    published = e.first_published_at or e.first_detected_at or now
    age = max(0.0, (now - published).total_seconds() / 86400)
    rec = 0.5 ** (age / HALF_LIFE_DAYS)
    bonus = taxonomy.PERMIT_STAGE_WEIGHT.get(stage, 0.0) if stage else 0.0
    w = round((cw + bonus) * ev * rec, 3)
    reason = (f"{taxonomy.CATEGORIES[top]['label']} ({cw})" + (f" + {taxonomy.PERMIT_STAGE_LABELS[stage].lower()} ({bonus})" if stage else "")
              + f" x evidence {e.status} ({ev}) x recency {rec:.2f} ({age:.0f} days old)")
    return {"categories": cats, "top_category": top, "permit_stage": stage, "weight": w, "reason": reason}


def _signal(e: Event, a: dict) -> dict:
    return {"id": e.id, "title": e.title, "status": e.status, "priority": e.priority, "data_origin": e.data_origin,
            "published_at": e.first_published_at.isoformat() if e.first_published_at else None,
            "independent_sources": e.independent_source_count, "categories": a["categories"], "top_category": a.get("top_category"),
            "permit_stage": a["permit_stage"], "permit_stage_label": taxonomy.PERMIT_STAGE_LABELS.get(a["permit_stage"]) if a["permit_stage"] else None,
            "weight": a["weight"], "reason": a["reason"], "lat": e.lat, "lon": e.lon, "geo_precision": e.geo_precision}


def _project_events(db: Session, org_id: int, pr: dict, since) -> list[Event]:
    cond = or_(*[Event.title.ilike(f"%{t}%") for t in pr["terms"]], *[Event.summary.ilike(f"%{t}%") for t in pr["terms"]])
    return list(db.scalars(select(Event).where(Event.org_id == org_id, Event.is_noise.is_(False), Event.status != "superseded",
                                               Event.first_published_at >= since, cond).order_by(Event.first_published_at.desc()).limit(200)).unique().all())


def project_risk(db: Session, org_id: int, pr: dict, days: int = 180) -> dict:
    now = utcnow()
    signals = []
    for e in _project_events(db, org_id, pr, now - timedelta(days=days)):
        a = assess(e, now)
        if a["weight"] > 0:
            signals.append(_signal(e, a))
    signals.sort(key=lambda s: -s["weight"])
    total = sum(s["weight"] for s in signals)
    # Latest permit stage = the stage of the most recent signal that reports one (not the strongest ever seen).
    staged = sorted([s for s in signals if s["permit_stage"]], key=lambda s: s["published_at"] or "", reverse=True)
    stage = staged[0] if staged else None
    standing = round(STANDING_STAGE_WEIGHT.get(stage["permit_stage"], 0.0) * EVIDENCE_WEIGHT.get(stage["status"], 0.0), 3) if stage else 0.0
    index = round(100 * (1 - math.exp(-(total + standing) / INDEX_SCALE)), 1)
    by_cat: dict[str, float] = {}
    for s in signals:
        by_cat[s["top_category"]] = by_cat.get(s["top_category"], 0.0) + s["weight"]
    return {
        "key": pr["key"], "name": pr["name"], "kind": pr["kind"], "stage": pr["stage"], "operator": pr.get("operator", "Elia"),
        "description": pr["description"], "lat": pr["lat"], "lon": pr["lon"], "refs": pr["refs"], "data_origin": "public_reference",
        "risk_index": {"value": index, "level": _level(index), "unit": "index 0-100",
                       "reason": f"{len(signals)} risk signals in {days} days, summed weight {total:.2f}"
                       + (f", plus {standing:.2f} standing for the latest permit stage ({stage['permit_stage_label'].lower()})" if standing else "") + (f"; strongest: {signals[0]['reason']}" if signals else "")},
        "categories": [{"key": k, "label": taxonomy.CATEGORIES[k]["label"], "weight": round(v, 2), "share": round(v / total, 2) if total else 0}
                       for k, v in sorted(by_cat.items(), key=lambda kv: -kv[1])],
        "permit_stage": {"value": stage["permit_stage"], "label": stage["permit_stage_label"], "as_reported_by": stage["id"], "published_at": stage["published_at"],
                         "status": stage["status"]} if stage else None,
        "signals": signals[:12],
        "signal_count": len(signals),
        "social_pulse": social.project_social_pulse(db, org_id, pr, min(days, 180)),
    }


def radar(db: Session, org_id: int, days: int = 180) -> dict:
    projects = [project_risk(db, org_id, pr, days) for pr in grid_projects.PROJECTS]
    projects.sort(key=lambda p: -p["risk_index"]["value"])
    return {"version": VERSION, "taxonomy_version": taxonomy.VERSION, "days": days, "generated_at": utcnow().isoformat(), "definition": DEFINITION,
            "categories": [{"key": k, "label": c["label"], "weight": c["weight"], "definition": c["definition"]} for k, c in taxonomy.CATEGORIES.items()],
            "permit_stages": [{"key": k, "label": label} for k, label, _ in taxonomy.PERMIT_STAGES],
            "projects": projects,
            "note": "Signals come from public news and official sources; each keeps its evidence status (confirmed, corroborated, unverified). "
                    "The index ranks where to look first; it does not predict a delay."}


def _substations() -> list[dict]:
    return [b for b in dataset()["buses"] if b.get("symbol") != "joint"]


def _nearest(lat: float, lon: float, items: list[dict], name_key: str = "name") -> dict | None:
    best = min(items, key=lambda b: _km(lat, lon, b["lat"], b["lon"]), default=None)
    if best is None:
        return None
    return {"name": best[name_key], "distance_km": round(_km(lat, lon, best["lat"], best["lon"]), 1), **({"kv": best["kv"]} if "kv" in best else {}),
            **({"key": best["key"]} if "key" in best else {})}


def threats(db: Session, org_id: int, days: int = 120) -> dict:
    """Sabotage, theft, drone and cyber items in the region, each with the nearest tracked project and substation."""
    now = utcnow()
    evs = db.scalars(select(Event).where(Event.org_id == org_id, Event.is_noise.is_(False), Event.status != "superseded",
                                         Event.first_published_at >= now - timedelta(days=days)).order_by(Event.first_published_at.desc()).limit(2000)).unique().all()
    subs = _substations()
    out = []
    for e in evs:
        a = assess(e, now)
        sec = [c for c in a["categories"] if c in taxonomy.SECURITY_CATEGORIES]
        if not sec:
            continue
        located = e.lat is not None and e.lon is not None and REGION["lat"][0] <= e.lat <= REGION["lat"][1] and REGION["lon"][0] <= e.lon <= REGION["lon"][1]
        if e.lat is not None and not located:
            continue
        row = _signal(e, a) | {"security_categories": sec, "near_project": None, "near_substation": None}
        if located and e.geo_precision in ("point", "city"):
            row["near_project"] = _nearest(e.lat, e.lon, grid_projects.PROJECTS)
            row["near_substation"] = _nearest(e.lat, e.lon, subs)
        out.append(row)
    counts: dict[str, int] = {}
    for r in out:
        for c in r["security_categories"]:
            counts[c] = counts.get(c, 0) + 1
    return {"version": VERSION, "days": days, "threats": out[:60], "counts": counts,
            "definition": "Public items about sabotage, theft, physical attacks, drones, cyber and subsea-cable threats in BE, NL, DE, northern France and the "
                          "southern North Sea (or not located). Nearest project and substation are straight-line distances from the item's place, "
                          "which is a city or point named in the text, not the exact site.",
            "privacy": "Headlines and places only. No personal data is stored and no attack method beyond the published headline is shown."}


def siting(db: Session, org_id: int, route: list[tuple[float, float]], radius_km: float = 10.0, days: int = 730) -> dict:
    """Screen a candidate corridor: the permit, opposition, environment and security history along its waypoints.

    For each waypoint, the located events within ``radius_km`` in the last ``days`` are tagged and weighted as in the
    radar (recency half-life is not applied: history is the point). The segment score uses the same 0-100 shape.
    """
    radius_km = max(2.0, min(radius_km, 50.0))
    now = utcnow()
    evs = db.scalars(select(Event).where(Event.org_id == org_id, Event.is_noise.is_(False), Event.status != "superseded", Event.lat.is_not(None),
                                         Event.geo_precision.in_(["point", "city"]), Event.first_published_at >= now - timedelta(days=days))).unique().all()
    readings = {e.id: (e, assess(e, now)) for e in evs}
    points, total = [], 0.0
    for i, (lat, lon) in enumerate(route):
        near = []
        for e, a in readings.values():
            if not a["categories"]:
                continue
            d = _km(lat, lon, e.lat, e.lon)
            if d <= radius_km:
                top = a["top_category"]
                w = (taxonomy.CATEGORIES[top]["weight"] + (taxonomy.PERMIT_STAGE_WEIGHT.get(a["permit_stage"], 0.0) if a["permit_stage"] else 0.0)) * EVIDENCE_WEIGHT.get(e.status, 0.0)
                near.append({"id": e.id, "title": e.title, "status": e.status, "distance_km": round(d, 1), "top_category": top, "permit_stage": a["permit_stage"], "weight": round(w, 2)})
        near.sort(key=lambda r: -r["weight"])
        s = sum(r["weight"] for r in near)
        total += s
        idx = round(100 * (1 - math.exp(-s / INDEX_SCALE)), 1)
        points.append({"i": i, "lat": lat, "lon": lon, "score": {"value": idx, "level": _level(idx), "reason": f"{len(near)} past risk signals within {radius_km:g} km"},
                       "signals": near[:8], "nearest_substation": _nearest(lat, lon, _substations()),
                       "nearest_project": _nearest(lat, lon, grid_projects.PROJECTS)})
    overall = round(100 * (1 - math.exp(-total / (INDEX_SCALE * max(1, len(route))))), 1)
    return {"version": SITING_VERSION, "radius_km": radius_km, "days": days, "points": points,
            "score": {"value": overall, "level": _level(overall), "unit": "index 0-100", "reason": f"Mean signal weight per waypoint over {len(route)} waypoints"},
            "layers": {"natura2000": "not connected yet", "flood_zones": "not connected yet"},
            "definition": "Siting screen (siting-v1): how much permit, opposition, environment and security history the public record holds near each waypoint "
                          "of a candidate corridor. Places come from the news text (city level), so this is a screening aid, not a route assessment."}
