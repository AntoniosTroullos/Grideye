"""Data validation (``validation-v1``): cross-source agreement, freshness, plausible ranges and duplicates.

Deterministic SQL checks over the stored observations, run after every public refresh and stored as a
``MarketIngestRun`` with ``source = "validation"``. Nothing is corrected silently: a check only labels
the data (verified, minor difference, conflict, stale, out of range) and says why.
"""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import desc, select, text
from sqlalchemy.orm import Session

from ..core.clock import utcnow
from ..core.models import MarketIngestRun

VERSION = "validation-v1"
SOURCE = "validation"
WINDOW = timedelta(hours=48)
#: Relative difference (mean absolute difference / mean level) below which two sources agree, or conflict above.
VERIFIED_BELOW, CONFLICT_ABOVE = 0.05, 0.15
MIN_HOURS = 6

#: Minimum level for the relative difference, so a few MW apart at night or in calm weather is not a "conflict".
LEVEL_FLOOR = {"load": 0.0, "wind": 300.0, "solar": 300.0}
#: The same quantity published by two independent sources: key, label, unit, side A (summed), side B, note.
CROSS_SOURCE = [
    ("load", "Belgian total load", "MW", ["be.load"], ["be.elia.load.measured"],
     "ENTSO-E (via Energy-Charts) against Elia's own measurement. Definitions differ slightly (grid losses, embedded generation), so a few percent is normal."),
    ("wind", "Belgian wind generation", "MW", ["be.wind_onshore", "be.wind_offshore"], ["be.elia.wind.measured"],
     "ENTSO-E onshore + offshore against Elia's measured wind output."),
    ("solar", "Belgian solar generation", "MW", ["be.solar"], ["be.elia.solar.measured"],
     "ENTSO-E against Elia's solar estimate. Only daylight hours (both above 50 MW) are compared."),
]
SOURCE_LABELS = {"be.load": "ENTSO-E", "be.wind_onshore": "ENTSO-E", "be.wind_offshore": "ENTSO-E", "be.solar": "ENTSO-E",
                 "be.elia.load.measured": "Elia", "be.elia.wind.measured": "Elia", "be.elia.solar.measured": "Elia"}

#: Plausible physical ranges: series key pattern (SQL LIKE), minimum, maximum, unit.
RANGES = [
    ("be.load", 3000, 20000, "MW"), ("be.elia.load.measured", 3000, 20000, "MW"),
    ("be.price.day_ahead", -500, 5000, "EUR/MWh"), ("be.elia.imbalance.price", -10000, 15000, "EUR/MWh"),
    ("be.wind_%", -50, 8000, "MW"), ("be.elia.wind.measured", -50, 8000, "MW"), ("be.solar", -50, 12000, "MW"), ("be.elia.solar.measured", -50, 12000, "MW"),
    ("be.nuclear", -50, 6500, "MW"), ("be.gas.%", 0, 5000, "GWh/d"), ("wx.%.temperature", -40, 50, "°C"), ("wx.%.wind100", 0, 250, "km/h"),
    ("be.fluvius.storage.%", 0, 1e7, ""), ("be.jao.binding_cnecs%", 0, 500, "count"),
]

#: Freshness: series key pattern, label, maximum age of the newest observed value. Forecast series are judged by their
#: newest value as well, which lies in the future when fresh.
FRESHNESS = [
    ("be.load", "ENTSO-E load and generation (Energy-Charts)", timedelta(hours=8)),
    ("be.price.day_ahead", "Day-ahead price (Energy-Charts)", timedelta(hours=8)),
    ("be.elia.load.measured", "Elia measured load", timedelta(hours=3)),
    ("be.elia.imbalance.price", "Elia imbalance price", timedelta(hours=3)),
    ("wx.be.temperature", "Weather forecast (Open-Meteo)", timedelta(hours=6)),
    ("be.jao.max_net_pos", "Core flow-based net position (JAO)", timedelta(hours=48)),
    ("be.gas.entry", "Belgian gas flows (ENTSOG)", timedelta(days=3)),
    ("be.fluvius.storage.energy", "Fluvius batteries (monthly)", timedelta(days=75)),
]


def _hourly(db: Session, keys: list[str], start, end) -> dict:
    rows = db.execute(text("SELECT series_key, date_trunc('hour', observed_at) h, avg(value) v FROM market_observations "
                           "WHERE series_key = ANY(:k) AND observed_at >= :s AND observed_at < :e GROUP BY 1, 2"), {"k": keys, "s": start, "e": end}).all()
    out: dict = {}
    for k, h, v in rows:
        out.setdefault(h, {})[k] = float(v)
    return out


def cross_source(db: Session, now=None) -> list[dict]:
    now = now or utcnow()
    start, end = now - WINDOW, now.replace(minute=0, second=0, microsecond=0)  # complete hours only
    out = []
    for key, label, unit, a_keys, b_keys, note in CROSS_SOURCE:
        hours = _hourly(db, a_keys + b_keys, start, end)
        pairs = []
        excluded = 0
        for h, vals in sorted(hours.items()):
            if all(k in vals for k in a_keys + b_keys):
                if not all(plausible(k, vals[k]) for k in a_keys + b_keys):
                    excluded += 1  # an implausible value (e.g. a gap stored as 0) is flagged by the range check, not compared
                    continue
                a, b = sum(vals[k] for k in a_keys), sum(vals[k] for k in b_keys)
                if key == "solar" and (a < 50 or b < 50):
                    continue
                pairs.append((h, a, b))
        res = {"key": key, "label": label, "unit": unit, "note": note, "hours": len(pairs), "excluded_implausible_hours": excluded,
               "sources": [", ".join(sorted({SOURCE_LABELS.get(k, k) for k in a_keys})), ", ".join(sorted({SOURCE_LABELS.get(k, k) for k in b_keys}))]}
        if len(pairs) < MIN_HOURS:
            out.append(res | {"status": "insufficient", "reason": f"only {len(pairs)} overlapping hours in the last 48 h (needs {MIN_HOURS})"})
            continue
        diffs = [a - b for _, a, b in pairs]
        level = max(sum(abs(b) for _, _, b in pairs) / len(pairs), LEVEL_FLOOR.get(key, 0.0))
        rel = (sum(abs(d) for d in diffs) / len(diffs)) / level if level else 0.0
        worst = max(pairs, key=lambda p: abs(p[1] - p[2]))
        status = "verified" if rel < VERIFIED_BELOW else "conflict" if rel > CONFLICT_ABOVE else "minor_difference"
        out.append(res | {"status": status, "mean_abs_diff": round(sum(abs(d) for d in diffs) / len(diffs), 1), "relative_diff_pct": round(100 * rel, 1),
                          "bias": round(sum(diffs) / len(diffs), 1), "worst_hour": worst[0].isoformat(), "worst_diff": round(worst[1] - worst[2], 1),
                          "reason": f"{label}: the two sources differ by {round(100 * rel, 1)}% on average over {len(pairs)} hours "
                                    f"({'within' if status == 'verified' else 'above'} the {int(100 * (VERIFIED_BELOW if status == 'verified' else CONFLICT_ABOVE if status == 'conflict' else VERIFIED_BELOW))}% threshold)."})
    return out


def plausible(key: str, value: float) -> bool:
    import fnmatch

    for pattern, lo, hi, _ in RANGES:
        if fnmatch.fnmatchcase(key, pattern.replace("%", "*")):
            return lo <= value <= hi
    return True


def ranges(db: Session, now=None) -> list[dict]:
    now = now or utcnow()
    out = []
    for pattern, lo, hi, unit in RANGES:
        row = db.execute(text("SELECT count(*), count(*) FILTER (WHERE value < :lo OR value > :hi), min(value), max(value), "
                              "(array_agg(series_key ORDER BY abs(value) DESC) FILTER (WHERE value < :lo OR value > :hi))[1] "
                              "FROM market_observations WHERE series_key LIKE :p AND observed_at >= :s"), {"p": pattern, "lo": lo, "hi": hi, "s": now - WINDOW * 7}).one()
        n, bad, mn, mx, worst = row
        if not n:
            continue
        out.append({"pattern": pattern, "unit": unit, "points": n, "out_of_range": bad, "min": mn, "max": mx, "allowed": [lo, hi], "worst_series": worst,
                    "status": "ok" if not bad else "out_of_range"})
    return out


def freshness(db: Session, now=None) -> list[dict]:
    now = now or utcnow()
    out = []
    for key, label, max_age in FRESHNESS:
        last = db.execute(text("SELECT max(observed_at) FROM market_observations WHERE series_key = :k AND observed_at <= :n"), {"k": key, "n": now + timedelta(days=30)}).scalar()
        if last is None:
            out.append({"key": key, "label": label, "status": "missing", "last": None, "max_age_hours": max_age.total_seconds() / 3600})
            continue
        age = now - last
        out.append({"key": key, "label": label, "last": last.isoformat(), "age_hours": round(age.total_seconds() / 3600, 1), "max_age_hours": max_age.total_seconds() / 3600,
                    "status": "fresh" if age <= max_age else "stale"})
    return out


def duplicates(db: Session) -> list[dict]:
    """Records that should be unique but appear more than once."""
    out = []
    n = db.execute(text("SELECT count(*) FROM (SELECT asset_eic, asset_name, kind, start_at, end_at FROM grid_outages WHERE status = 'active' AND asset_eic IS NOT NULL "
                        "GROUP BY 1, 2, 3, 4, 5 HAVING count(*) > 1) d")).scalar() or 0
    out.append({"check": "ENTSO-E outages: the same unit and period reported in more than one document", "duplicates": n, "status": "ok" if not n else "resolved",
                "note": "Overlaps between documents (e.g. an A77 and an A80 for the same unit). They are counted once in every total (outages.dedupe)."})
    n = db.execute(text("SELECT count(*) FROM (SELECT org_id, url FROM source_documents GROUP BY org_id, url HAVING count(*) > 1) d")).scalar() or 0
    out.append({"check": "News and tender documents: one row per URL", "duplicates": n, "status": "ok" if not n else "duplicates"})
    return out


def run(db: Session) -> MarketIngestRun:
    now = utcnow()
    r = MarketIngestRun(source=SOURCE)
    db.add(r)
    try:
        cs, rg, fr = cross_source(db, now), ranges(db, now), freshness(db, now)
        try:
            dup = duplicates(db)
        except Exception as e:  # a missing table must not hide the other checks
            db.rollback()
            dup = [{"check": "duplicates", "status": "error", "error": f"{type(e).__name__}: {e}"[:200]}]
        summary = {"verified": sum(c["status"] == "verified" for c in cs), "minor_difference": sum(c["status"] == "minor_difference" for c in cs),
                   "conflict": sum(c["status"] == "conflict" for c in cs), "stale": sum(f["status"] in ("stale", "missing") for f in fr),
                   "out_of_range": sum(x["status"] == "out_of_range" for x in rg), "duplicates": sum(d.get("duplicates", 0) for d in dup if d["status"] == "duplicates"),
                   "duplicates_resolved": sum(d.get("duplicates", 0) for d in dup if d["status"] == "resolved")}
        r.detail = [{"version": VERSION, "as_of": now.isoformat(), "summary": summary, "cross_source": cs, "ranges": rg, "freshness": fr, "duplicates": dup}]
        r.points = len(cs) + len(rg) + len(fr) + len(dup)
        r.status = "success"
    except Exception as e:
        db.rollback()
        db.add(r)
        r.status, r.error, r.detail = "failed", f"{type(e).__name__}: {e}"[:300], []
    r.finished_at = utcnow()
    db.commit()
    return r


def latest(db: Session) -> dict | None:
    r = db.scalars(select(MarketIngestRun).where(MarketIngestRun.source == SOURCE, MarketIngestRun.status == "success").order_by(desc(MarketIngestRun.id)).limit(1)).first()
    return (r.detail or [None])[0] if r else None


DEFINITION = (f"{VERSION}: figures published by two independent sources are compared hour by hour over the last 48 hours. "
              f"Verified: mean difference under {int(VERIFIED_BELOW * 100)}% of the level; conflict: over {int(CONFLICT_ABOVE * 100)}%. "
              "Freshness compares the newest value with how often the source publishes; ranges flag physically implausible values; "
              "duplicates count records that should be unique (resolved ones are counted once in totals). Values outside the physical range are left out of "
              "the cross-source comparison and flagged. Data is labelled, never silently corrected.")
