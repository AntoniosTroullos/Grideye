"""Signal quality (``signal-quality-v1``): clean titles, hide off-topic and non-news items, merge duplicates,
hide synthetic items, and grade each source's reliability.

Everything here is a rule with a stated reason; nothing is deleted. Hidden items keep ``is_noise = True`` with a
``noise_explanation`` saying which rule hid them, so they can be shown again ("show hidden") and audited.

* **Off-topic**: an item only aggregators (tier 3, such as GDELT) carry whose title and summary name no energy or grid
  term in EN, NL, FR or DE. Catches general-news hits from broad GDELT queries.
* **Section pages**: a headline taken from an official newsroom page that is a short section or document name
  (no date, no news verb), such as "System Operability Framework (SOF)". It is a page, not news.
* **Synthetic**: events from demo replay sources (``data_origin = synthetic``) are hidden from every feed unless
  ``SHOW_SYNTHETIC_EVENTS=true``.
* **Duplicates**: two live events within 7 days are the same story when their headlines overlap
  (token Jaccard >= 0.6), or overlap partly (>= 0.3) and share a distinctive name plus a figure. The event with
  the stronger evidence keeps the story; the other's documents move to it and it is marked superseded by it.
  Procurement notices (TED) are never merged: each notice is its own tender.
* **Source reliability**: a 0-100 score per source from its trust tier, fetch success over 7 days, the share of
  its items kept after filtering, and the share of its events another independent publisher corroborates.
"""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session, defer

from ..core.clock import utcnow
from ..core.models import Event, IngestionRun, Source, SourceDocument
from .text import token_jaccard

VERSION = "signal-quality-v1"

# --- Topic gate ---------------------------------------------------------------------------------------------

DOMAIN = re.compile(
    r"\b(grids?|electric\w*|electricity|power ?(line|grid|plant|station|cable|supply|price|market|cut|outage)s?|energy|energie\w*|énergie\w*|"
    r"transmission|substations?|interconnect\w*|hvdc|cables?|wind\w*|offshore|solar|photovolt\w*|pv|batter(y|ies)|storage|bess|hydrogen|"
    r"waterstof|wasserstoff|hydrog[èe]ne|nuclear|nucl[ée]aire|kernenergie|reactors?|gas|lng|tso|dso|elia|50hertz|fluvius|ores|resa|sibelga|creg|vreg|cwape|"
    r"brugel|acer|entso-?e|tennet|amprion|rte|neso|blackouts?|outages?|megawatt\w*|gigawatt\w*|[mgt]wh?|kv|stroom|elektriciteit|hoogspanning\w*|"
    r"netbeheer\w*|stroomnet|[ée]lectricit[ée]|r[ée]seau|haute tension|[ée]olien\w*|strom\w*|netz\w*|hochspannung\w*|umspannwerk\w*|kraftwerk\w*|"
    r"\d+(?:[.,]\d+)?\s?[kmgt]wh?|switchgear|transformers?|utilit(y|ies)|capacity|balancing|tariffs?|redispatch|congestion|flexibility|ancillary|ercot|decarboni[sz]\w*|renewables?|emissions?|carbon|climate|heat pumps?|charging|ev chargers?|pylons?|kabel\w*|sabotage|cyber\w*)\b",
    re.I,
)


def on_topic(text: str) -> bool:
    return bool(DOMAIN.search(text or ""))


# --- Titles -------------------------------------------------------------------------------------------------

_READ_MARK = re.compile(r"\s*(?:…|\.\.\.)?\s*(\d{1,2}\s+[A-Z][a-z]{2,8}\.?\s+20\d{2})\s*-\s*\d+\s*min(?:ute)?s?\s+read\b.*$")
_PREFIXES = re.compile(r"^(?:(?:Energy Explained|Press release|News|Nieuws|Actualit[ée]|Persbericht|Communiqu[ée] de presse)\s*[:|\-–]?\s*)+", re.I)


def clean_title(title: str) -> tuple[str, str | None]:
    """Strip newsroom listing clutter ("... 8 Oct 2025 - 4 minute read <teaser>", section labels). Returns (title, date text)."""
    t = re.sub(r"\s+", " ", title or "").strip()
    date = None
    m = _READ_MARK.search(t)
    if m:
        date, t = m.group(1), t[: m.start()].rstrip(" ….")
    t2 = _PREFIXES.sub("", t).strip()
    return (t2 if len(t2) >= 12 else t), date


_NEWS_VERB = re.compile(r"\b(publish\w*|launch\w*|sign\w*|award\w*|approv\w*|announc\w*|opens?|opened|starts?|started|joins?|joined|selects?|selected|"
                        r"reach\w*|agree\w*|wins?|won|complet\w*|connects?|connected|invests?|secur\w*|receiv\w*|warns?|welcomes?|says?|said|will|"
                        r"has|have|is|are|was|were|plans?|to (build|connect|invest|buy|sell))\b", re.I)


def is_section_page(title: str) -> bool:
    """A short section or document name from a newsroom page (no date, no figure, no news verb)."""
    words = (title or "").split()
    return len(words) <= 7 and not re.search(r"\d", title) and not _NEWS_VERB.search(title)


# --- Duplicates ---------------------------------------------------------------------------------------------

_COMMON = set("""the a an and of for in on at to with from by eu european europe commission tender germany belgium france netherlands
uk britain british german belgian french dutch new energy grid power market battery storage solar wind offshore project projects""".split())
_FIG = re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:%|m\b|mn\b|bn\b|million|billion|mw|gw|mwh|gwh|kv)", re.I)


def _names(title: str) -> set[str]:
    words = re.findall(r"[A-Za-zÀ-ÿ][\w\-À-ÿ]+", title or "")
    return {w.lower() for w in words if w[0].isupper() and len(w) > 3 and w.lower() not in _COMMON}


def _figures(title: str) -> set[str]:
    return {m.group(1).replace(",", ".") for m in _FIG.finditer(title or "")}


def same_story(a: str, b: str, frequent: set[str] | frozenset = frozenset()) -> tuple[bool, str]:
    """Whether two headlines report the same story, with the reason. ``frequent`` are words too common in the
    current window (more than 3 headlines) to count as a distinctive name."""
    j = token_jaccard(a, b)
    if j >= 0.6:
        return True, f"headline overlap {j:.2f}"
    shared_names = (_names(a) & _names(b)) - frequent
    shared_figs = _figures(a) & _figures(b)
    if j >= 0.3 and shared_names and shared_figs:
        return True, f"headline overlap {j:.2f}, same name ({', '.join(sorted(shared_names)[:2])}) and figure ({', '.join(sorted(shared_figs)[:2])})"
    return False, ""


_STATUS_RANK = {"confirmed": 4, "corroborated": 3, "unverified": 2, "disputed": 1, "superseded": 0}


def merge_duplicates(db: Session, org_id: int, days: int = 45) -> list[dict]:
    """Merge live events that report the same story (see module docstring). Returns what was merged and why."""
    from ..ingestion.pipeline import recompute_event

    since = utcnow() - timedelta(days=days)
    rows = db.execute(select(Event.id, Event.title, Event.first_published_at, Event.status, Event.independent_source_count, Event.document_count)
                      .where(Event.org_id == org_id, Event.data_origin == "live", Event.superseded_by_id.is_(None), Event.status != "superseded",
                             Event.first_published_at >= since).order_by(Event.first_published_at)).all()
    ted = {r[0] for r in db.execute(select(SourceDocument.event_id).join(Source, Source.id == SourceDocument.source_id)
                                    .where(SourceDocument.org_id == org_id, Source.adapter == "ted", SourceDocument.event_id.is_not(None)))}
    rows = [r for r in rows if r.id not in ted]
    df: dict[str, int] = defaultdict(int)
    for r in rows:
        for w in _names(r.title):
            df[w] += 1
    frequent = {w for w, n in df.items() if n > 3}
    merged: list[dict] = []
    gone: set[int] = set()
    for i, a in enumerate(rows):
        if a.id in gone:
            continue
        for b in rows[i + 1:]:
            if b.id in gone:
                continue
            if b.first_published_at and a.first_published_at and (b.first_published_at - a.first_published_at) > timedelta(days=7):
                break
            same, why = same_story(a.title, b.title, frequent)
            if not same:
                continue
            keep, drop = sorted((a, b), key=lambda r: (_STATUS_RANK.get(r.status, 0), r.independent_source_count or 0, r.document_count or 0, -r.id), reverse=True)
            db.execute(SourceDocument.__table__.update().where(SourceDocument.event_id == drop.id).values(event_id=keep.id))
            ev_drop, ev_keep = db.get(Event, drop.id), db.get(Event, keep.id)
            ev_drop.superseded_by_id, ev_drop.status, ev_drop.is_noise = keep.id, "superseded", True
            ev_drop.noise_explanation = {"version": VERSION, "decision": f"merged into #{keep.id}", "reason": why}
            db.flush()
            recompute_event(db, ev_keep)
            gone.add(drop.id)
            merged.append({"kept": keep.id, "merged": drop.id, "reason": why})
            if drop.id == a.id:
                break
    db.flush()
    return merged


# --- Rule gates applied before the noise model ------------------------------------------------------------


def event_context(db: Session, org_id: int) -> dict[int, dict]:
    """Per event: best (lowest) trust tier and the adapters of its documents."""
    out: dict[int, dict] = defaultdict(lambda: {"tier": 9, "adapters": set()})
    for eid, tier, adapter in db.execute(select(SourceDocument.event_id, SourceDocument.trust_tier, Source.adapter)
                                         .join(Source, Source.id == SourceDocument.source_id)
                                         .where(SourceDocument.org_id == org_id, SourceDocument.event_id.is_not(None))):
        c = out[eid]
        c["tier"] = min(c["tier"], tier or 9)
        c["adapters"].add(adapter)
    return out


def rule_gate(e: Event, ctx: dict | None, show_synthetic: bool = False) -> str | None:
    """Why the rules hide this event, or None. User feedback can still overrule (see ml/noise.py)."""
    if e.data_origin == "synthetic" and not show_synthetic:
        return "synthetic demo item (hidden from live feeds)"
    text = f"{e.title}. {e.summary or ''}"
    ctx = ctx or {"tier": 9, "adapters": set()}
    if ctx["tier"] >= 3 and not on_topic(text):
        return "off-topic: names no energy or grid term"
    if ctx["adapters"] == {"press_page"} and is_section_page(e.title):
        return "section or document page, not a news item"
    return None


#: These passes read many events: leave the long explanations in the database (its transfer is limited).
_SHORT = (defer(Event.scoring), defer(Event.implications), defer(Event.noise_explanation))


def tidy_titles(db: Session, org_id: int) -> int:
    """Re-clean stored newsroom headlines and take the item's own date when the clutter held one."""
    from ..ingestion.adapters import _guess_date

    n = 0
    ids = select(SourceDocument.event_id).join(Source, Source.id == SourceDocument.source_id).where(Source.adapter == "press_page", SourceDocument.org_id == org_id)
    for e in db.scalars(select(Event).options(*_SHORT).where(Event.org_id == org_id, Event.id.in_(ids))).unique():
        t, date = clean_title(e.title)
        if t != e.title:
            e.title, n = t[:400], n + 1
        d = _guess_date(date) if date else None
        if d and (e.first_published_at is None or abs((e.first_published_at - d).days) > 2):
            e.first_published_at = e.occurred_at = d
            for doc in db.scalars(select(SourceDocument).where(SourceDocument.event_id == e.id)):
                doc.published_at = d
    db.flush()
    return n


def reclassify_general(db: Session, org_id: int) -> int:
    """Give 'general' events a type when the current rules (incl. the risk types) now recognise one."""
    from ..ingestion.pipeline import recompute_event
    from . import classify as C

    n = 0
    for e in db.scalars(select(Event).options(*_SHORT).where(Event.org_id == org_id, Event.event_type == "general")).unique():
        t, _ = C.classify(f"{e.title}. {e.summary or ''}")
        if t != "general":
            e.event_type, e.topics = t, [t, *(e.technologies or [])]
            recompute_event(db, e)
            n += 1
    db.flush()
    return n


# --- Source reliability -------------------------------------------------------------------------------------

TIER_POINTS = {1: 40, 2: 28, 3: 15}


def source_reliability(db: Session, org_id: int, days: int = 30) -> list[dict]:
    """0-100 reliability per source with its parts (``source-reliability`` part of signal-quality-v1)."""
    now = utcnow()
    since = now - timedelta(days=days)
    runs = defaultdict(lambda: [0, 0])
    for sid, status, cnt in db.execute(select(IngestionRun.source_id, IngestionRun.status, func.count()).where(IngestionRun.started_at >= now - timedelta(days=7))
                                       .group_by(IngestionRun.source_id, IngestionRun.status)):
        runs[sid][0] += cnt
        runs[sid][1] += cnt if status != "failed" else 0
    per = defaultdict(lambda: {"events": set(), "kept": set(), "corroborated": set()})
    for sid, eid, noise, indep in db.execute(select(SourceDocument.source_id, Event.id, Event.is_noise, Event.independent_source_count)
                                             .join(Event, Event.id == SourceDocument.event_id)
                                             .where(SourceDocument.org_id == org_id, SourceDocument.published_at >= since)):
        p = per[sid]
        p["events"].add(eid)
        if not noise:
            p["kept"].add(eid)
        if (indep or 0) >= 2:
            p["corroborated"].add(eid)
    out = []
    for s in db.scalars(select(Source).where(Source.org_id == org_id).order_by(Source.trust_tier, Source.key)):
        total, ok = runs[s.id]
        p = per[s.id]
        n = len(p["events"])
        success = ok / total if total else None
        kept = len(p["kept"]) / n if n else None
        corr = len(p["corroborated"]) / n if n else None
        parts = {
            "tier": {"value": TIER_POINTS.get(s.trust_tier, 10), "max": 40, "reason": f"trust tier {s.trust_tier} ({'official / primary' if s.trust_tier == 1 else 'established trade press' if s.trust_tier == 2 else 'aggregator or other'})"},
            "uptime": {"value": round(25 * success) if success is not None else 12, "max": 25, "reason": f"{ok}/{total} fetches succeeded in 7 days" if total else "no fetch in 7 days (neutral)"},
            "signal": {"value": round(20 * kept) if kept is not None else 10, "max": 20, "reason": f"{len(p['kept'])}/{n} items kept after noise and topic filtering ({days} days)" if n else "no items yet (neutral)"},
            "corroboration": {"value": round(15 * corr) if corr is not None else 0, "max": 15, "reason": f"{len(p['corroborated'])}/{n} items confirmed by another independent publisher" if n else "no items yet"},
        }
        score = sum(v["value"] for v in parts.values())
        if s.data_origin == "synthetic":
            score, grade = 0, "demo"
        else:
            grade = "A" if score >= 70 else "B" if score >= 55 else "C" if score >= 40 else "D"
        out.append({"id": s.id, "key": s.key, "name": s.name, "publisher": s.publisher, "category": s.category, "adapter": s.adapter, "trust_tier": s.trust_tier,
                    "is_active": s.is_active, "data_origin": s.data_origin, "score": score, "grade": grade, "parts": parts,
                    "last_success_at": s.last_success_at.isoformat() if s.last_success_at else None, "last_error": s.last_error})
    return out


RELIABILITY_DEFINITION = ("Source reliability (signal-quality-v1), 0-100: trust tier (40: official 40, trade press 28, aggregator 15) + fetch success over 7 days (25) "
                          "+ share of the source's items kept after noise and topic filtering (20) + share confirmed by another independent publisher (15). "
                          "Grades: A >= 70, B >= 55, C >= 40, else D. Demo (synthetic) sources are graded 'demo' and never count.")


#: Order of location precision, vaguest first (same ranks as ingestion/pipeline.py).
GEO_RANK = {"none": 0, "region": 1, "country": 2, "city": 3, "point": 4}


def relocate(db: Session, org_id: int, days: int = 60) -> int:
    """Re-run the gazetteer (global-map-v1) on recent live events that have no location or only a country/region one,
    so a wider gazetteer places older items too. Only ever makes a location more precise; never invents one."""
    from . import geo

    n = 0
    since = utcnow() - timedelta(days=days)
    for e in db.scalars(select(Event).options(*_SHORT).where(Event.org_id == org_id, Event.data_origin == "live", Event.geo_precision.in_(("none", "region", "country")),
                                            Event.first_published_at >= since)):
        loc = geo.locate(f"{e.title}. {e.summary or ''}")
        if GEO_RANK.get(loc["geo_precision"], 0) > GEO_RANK.get(e.geo_precision or "none", 0) and loc["lat"] is not None:
            e.country, e.region, e.lat, e.lon, e.geo_precision = loc["country"] or e.country, loc["region"], loc["lat"], loc["lon"], loc["geo_precision"]
            n += 1
    db.flush()
    return n


def run(db: Session, org_id: int) -> dict:
    """The full quality pass: tidy titles, re-type 'general' items, merge duplicates, re-locate vague events.
    Hiding happens in ml/noise.py::score."""
    started = datetime.now(UTC)
    out = {"version": VERSION, "titles_cleaned": tidy_titles(db, org_id), "retyped": reclassify_general(db, org_id), "merged": merge_duplicates(db, org_id),
           "relocated": relocate(db, org_id)}
    out["seconds"] = round((datetime.now(UTC) - started).total_seconds(), 2)
    return out
