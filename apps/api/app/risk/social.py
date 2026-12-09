"""Community & institutional social listening pulse for grid projects (``social-pulse-v1``).

Measures unverified social/community chatter velocity (Reddit communities, institutional X accounts)
around tracked Elia Group projects and maps each post to ``risk-taxonomy-v1`` categories.

Strict separation from verified evidence (``scoring-v2``):
- Social posts NEVER count as independent publishers, NEVER corroborate, and NEVER confirm facts.
- Social pulse NEVER modifies ``risk-radar-v1`` evidence status or ``risk_index``.
- Only community or institutional publisher names (e.g. ``r/belgium``, ``@Elia_Belgium``) are surfaced;
  personal usernames are never stored or returned.
- When opposition/permit chatter is active or surging, ``social-pulse-v1`` proposes an optional
  what-if delay stress test (e.g. +6 months) for the user to explore in Delay & Budget without
  treating unverified chatter as fact.
"""

from __future__ import annotations

import math
from datetime import timedelta

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..core.clock import utcnow
from ..core.models import Source, SourceDocument
from ..core.settings import get_settings
from ..reference import grid_projects
from . import taxonomy

VERSION = "social-pulse-v1"
SCORING_RULE = "scoring-v2 (social posts never corroborate or confirm facts)"

HALF_LIFE_DAYS = 30.0
PULSE_SCALE = 6.0
LEVELS = ((60.0, "surging"), (30.0, "active"), (1.0, "watch"))
LEAD_CATEGORIES = {"opposition", "permit_legal", "sabotage_physical", "cyber_hybrid"}

DEFINITION = (
    "Community social pulse (0-100, social-pulse-v1): recency-weighted velocity of unverified social "
    "and community posts naming a tracked grid project (30-day half-life; 1.5x weight for opposition, "
    "permit, sabotage or cyber chatter; 100 x (1 - exp(-S / 6))). Strictly separate from verified "
    "evidence (scoring-v2): social posts never corroborate facts and are not a probability of delay."
)

PRIVACY = (
    "Communities and institutional accounts only (e.g. r/<community>, @<institution>). "
    "Personal usernames are never stored or returned."
)

#: Five documented channels through which social media & public chatter affect TSO grid operations and CAPEX.
IMPACT_CHANNELS: list[dict[str, str]] = [
    {
        "key": "local_opposition_permits",
        "label": "Local opposition -> permit delays",
        "horizon": "Months to years (highest CAPEX impact)",
        "mechanism": "Coordinated resident/municipal campaigns around corridors (Ventilus/Gezelle, Boucle du Hainaut, SuedOstLink) mobilize objections and Council of State / RvVb permit appeals.",
        "grideye_link": "Feeds opposition & permit_legal lead indicator -> optional +6 mo what-if stress test in delay-v1 / delay-cost-v1.",
    },
    {
        "key": "copycat_security_threats",
        "label": "Copycat physical & hybrid threats",
        "horizon": "Days to weeks",
        "mechanism": "Viral coverage of substation arson, copper theft, drone overflights or subsea-cable anchor drag triggers copycat risk near nearby assets.",
        "grideye_link": "Cross-checked against sabotage_physical & cyber_hybrid in /risk Threats near assets (site-level only).",
    },
    {
        "key": "early_crowd_detection",
        "label": "Early crowd warning (30-120 min lead)",
        "horizon": "Minutes to hours",
        "mechanism": "Local communities frequently report storm damage, substation smoke or site blockades ahead of national press.",
        "grideye_link": "Surfaced as UNVERIFIED watch context to prompt verification; never triggers automated operational control.",
    },
    {
        "key": "misinformation_der_friction",
        "label": "Misinformation & DER / policy backlash",
        "horizon": "Weeks to months",
        "mechanism": "Viral rumours on blackouts, extreme Dunkelflaute prices or smart-meter control fuel tariff pushback and slow residential flexibility / EV smart-charging uptake.",
        "grideye_link": "Monitored alongside Regulatory & Policy feeds and Fluvius Flemish DER adoption trends.",
    },
    {
        "key": "political_investor_scrutiny",
        "label": "Political & investor scrutiny",
        "horizon": "Weeks to quarters",
        "mechanism": "Amplified media/social debate on HVDC cost overruns (e.g. Princess Elisabeth Island) or supplier M&A accelerates regulatory reviews and financing scrutiny.",
        "grideye_link": "Surfaced in Strategy, M&A & Finance and Executive briefings with strict source attribution.",
    },
]


def _pulse_level(value: float) -> str:
    for floor, label in LEVELS:
        if value >= floor:
            return label
    return "quiet"


def _connector_status(db: Session, org_id: int) -> list[dict]:
    """Honest status of configured social sources (connected vs missing credentials/licence)."""
    s = get_settings()
    sources = list(db.scalars(select(Source).where(Source.org_id == org_id, Source.category == "social").order_by(Source.key)).all())
    out = []
    for src in sources:
        if src.adapter == "reddit":
            connected = bool(s.reddit_client_id and s.reddit_client_secret)
            note = "Connected via official Reddit Data API (communities only, no usernames)." if connected else "Not connected: set REDDIT_CLIENT_ID and REDDIT_CLIENT_SECRET (free Reddit script app)."
        elif src.adapter == "x_api":
            connected = bool(s.x_bearer_token)
            note = "Connected via X API v2 (institution accounts only)." if connected else "Not connected: requires paid X API v2 plan (X_BEARER_TOKEN); institution accounts only."
        else:
            connected = False
            note = src.terms_note or "Connector disabled until licensed."
        out.append({
            "key": src.key,
            "name": src.name,
            "adapter": src.adapter,
            "is_active": src.is_active,
            "connected": connected,
            "item_count": src.item_count,
            "last_fetched_at": src.last_fetched_at.isoformat() if src.last_fetched_at else None,
            "last_error": src.last_error,
            "note": note,
        })
    return out


def _project_social_docs(db: Session, org_id: int, pr: dict, since) -> list[SourceDocument]:
    cond = or_(*[SourceDocument.title.ilike(f"%{t}%") for t in pr["terms"]], *[SourceDocument.summary.ilike(f"%{t}%") for t in pr["terms"]])
    ts_col = SourceDocument.published_at
    return list(
        db.scalars(
            select(SourceDocument)
            .where(
                SourceDocument.org_id == org_id,
                SourceDocument.category == "social",
                or_(ts_col >= since, SourceDocument.detected_at >= since),
                cond,
            )
            .order_by(SourceDocument.published_at.desc().nullslast(), SourceDocument.detected_at.desc())
            .limit(100)
        )
        .unique()
        .all()
    )


def project_social_pulse(db: Session, org_id: int, pr: dict, days: int = 90) -> dict:
    """Compute unverified community social pulse for one tracked grid project."""
    now = utcnow()
    since = now - timedelta(days=days)
    recent_cutoff = now - timedelta(days=14)
    docs = _project_social_docs(db, org_id, pr, since)

    weighted_sum = 0.0
    recent_14d = 0
    communities: set[str] = set()
    cat_counts: dict[str, int] = {}
    recent_posts: list[dict] = []

    for doc in docs:
        pub = doc.published_at or doc.detected_at or now
        age_days = max(0.0, (now - pub).total_seconds() / 86400.0)
        rec = 0.5 ** (age_days / HALF_LIFE_DAYS)
        cats = taxonomy.tag(f"{doc.title}. {doc.summary or ''}")
        stage = taxonomy.permit_stage(f"{doc.title}. {doc.summary or ''}") if "permit_legal" in cats else None
        is_lead = bool(set(cats) & LEAD_CATEGORIES)
        weighted_sum += rec * (1.5 if is_lead else 1.0)
        if pub >= recent_cutoff:
            recent_14d += 1
        if doc.publisher:
            communities.add(doc.publisher)
        for ck in cats:
            cat_counts[ck] = cat_counts.get(ck, 0) + 1
        if len(recent_posts) < 6:
            recent_posts.append({
                "id": doc.id,
                "event_id": doc.event_id,
                "title": doc.title,
                "publisher": doc.publisher,
                "url": doc.url,
                "published_at": pub.isoformat(),
                "categories": list(cats.keys()),
                "permit_stage": stage,
                "status": "unverified",
            })

    pulse_val = round(100.0 * (1.0 - math.exp(-weighted_sum / PULSE_SCALE)), 1) if docs else 0.0
    level = _pulse_level(pulse_val)
    opp_or_permit = cat_counts.get("opposition", 0) + cat_counts.get("permit_legal", 0)

    suggested_stress_test = None
    if opp_or_permit >= 2 or (opp_or_permit >= 1 and level in ("active", "surging")):
        extra_mo = 9 if level == "surging" else 6
        suggested_stress_test = {
            "label": f"Test +{extra_mo} mo permit appeal delay",
            "extra_delay_months": extra_mo,
            "reason": (
                f"{opp_or_permit} unverified community post(s) mention opposition or permitting around {pr['name']}. "
                "Optional what-if stress test if chatter escalates into a formal appeal (not a forecast)."
            ),
        }

    reason = (
        f"{len(docs)} unverified social post(s) in {days} days ({recent_14d} in last 14d) across {len(communities)} community/institutional source(s); "
        f"weighted chatter score {weighted_sum:.2f}."
        if docs
        else f"Quiet: no social posts naming {pr['name']} in the last {days} days."
    )

    return {
        "version": VERSION,
        "data_origin": "social_unverified",
        "corroborates": False,
        "project_key": pr["key"],
        "project_name": pr["name"],
        "operator": pr.get("operator", "Elia"),
        "pulse_index": {"value": pulse_val, "level": level, "unit": "index 0-100 (unverified)", "reason": reason},
        "post_count": len(docs),
        "recent_14d_count": recent_14d,
        "communities": sorted(communities),
        "categories": [
            {"key": k, "label": taxonomy.CATEGORIES[k]["label"], "count": v}
            for k, v in sorted(cat_counts.items(), key=lambda kv: -kv[1])
        ],
        "suggested_stress_test": suggested_stress_test,
        "recent_posts": recent_posts,
        "evidence_note": "Unverified community/institutional chatter only; never corroborates or confirms facts (scoring-v2).",
    }


def social_pulse(db: Session, org_id: int, days: int = 90) -> dict:
    """Portfolio-wide social media & community pulse across tracked Elia Group projects."""
    projects = [project_social_pulse(db, org_id, pr, days) for pr in grid_projects.PROJECTS]
    projects.sort(key=lambda p: (-p["pulse_index"]["value"], -p["post_count"], p["project_name"]))
    all_communities = sorted({c for p in projects for c in p["communities"]})
    connectors = _connector_status(db, org_id)
    return {
        "version": VERSION,
        "scoring_rule": SCORING_RULE,
        "data_origin": "social_unverified",
        "days": days,
        "generated_at": utcnow().isoformat(),
        "definition": DEFINITION,
        "privacy": PRIVACY,
        "impact_channels": IMPACT_CHANNELS,
        "connectors": connectors,
        "totals": {
            "total_posts": sum(p["post_count"] for p in projects),
            "recent_14d_posts": sum(p["recent_14d_count"] for p in projects),
            "distinct_communities": len(all_communities),
            "communities": all_communities,
            "surging_projects": sum(1 for p in projects if p["pulse_index"]["level"] == "surging"),
            "active_projects": sum(1 for p in projects if p["pulse_index"]["level"] == "active"),
            "connected_sources": sum(1 for c in connectors if c["connected"]),
            "configured_sources": len(connectors),
        },
        "projects": projects,
    }
