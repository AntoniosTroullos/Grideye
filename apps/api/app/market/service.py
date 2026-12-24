"""Store Energy-Charts observations and summarise them for dashboards.

Charts read the database, never the upstream API, so a page does not depend on a third
party being up and every reader sees the same numbers. All arithmetic here is plain
averaging and summing of stored observations; each KPI carries its definition.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta

from sqlalchemy import delete, func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ..core.clock import utcnow
from ..core.models import MarketIngestRun, MarketObservation, MarketSeries
from ..core.pool import gather
from . import elexon, elia
from . import energy_charts as ec

STALE_AFTER = timedelta(hours=36)
RETENTION = timedelta(days=35)
#: Seconds for all requests of one ingest; what did not answer is recorded as failed and comes with the next run.
FETCH_BUDGET = 15.0
GROUP_ORDER = ["nuclear", "gas", "coal", "oil", "biomass", "hydro", "wind", "wind_onshore", "wind_offshore", "solar", "geothermal", "other", "storage_discharge"]


def _upsert_series(db: Session, sd: ec.SeriesDef, license_note: str | None) -> None:
    values = {"key": sd.key, "country": sd.country, "upstream_name": sd.upstream_name, "label": sd.label, "category": sd.category, "group": sd.group,
              "unit": sd.unit, "source": sd.source, "attribution": sd.attribution, "license_note": license_note}
    stmt = insert(MarketSeries).values(**values)
    update = {k: stmt.excluded[k] for k in ("label", "category", "group", "unit", "attribution")}
    if license_note:
        update["license_note"] = stmt.excluded.license_note
    db.execute(stmt.on_conflict_do_update(index_elements=["key"], set_=update))


def store(db: Session, parsed: ec.Parsed) -> int:
    for sd in parsed.series:
        _upsert_series(db, sd, parsed.license_note)
    rows = [{"series_key": p.series.key, "observed_at": p.observed_at, "value": p.value, "duration_minutes": p.duration_minutes} for p in parsed.points]
    for i in range(0, len(rows), 2000):
        chunk = rows[i:i + 2000]
        stmt = insert(MarketObservation).values(chunk)
        db.execute(stmt.on_conflict_do_update(index_elements=["series_key", "observed_at"], set_={"value": stmt.excluded.value, "duration_minutes": stmt.excluded.duration_minutes}))
    for sd in parsed.series:
        db.execute(text("UPDATE market_series SET last_observed_at = (SELECT max(observed_at) FROM market_observations WHERE series_key = :k), updated_at = now() WHERE key = :k"), {"k": sd.key})
    return len(rows)


def ingest(db: Session, days: int | None = None, *, fetch_power=ec.fetch_public_power, fetch_price=ec.fetch_price,
           fetch_flows=ec.fetch_cbpf, fetch_gb=elexon.fetch_fuelinst, fetch_elia=elia.fetch_dataset) -> MarketIngestRun:
    """Fetch the recent window for every market. Backfills 7 days the first time, else 2 days.

    Requests run in a small thread pool (the refresh must fit a 60 s serverless limit); parsing and
    storing stay sequential on the one session. The start of the run and each endpoint are committed at once:
    a run that is cut off keeps what it stored, and the next refresh goes on with the other sources.
    Observations older than ``RETENTION`` are pruned.
    """
    if days is None:
        days = 2 if db.scalar(select(func.count()).select_from(MarketObservation)) else 7
    end = utcnow()
    start = end - timedelta(days=days)
    run = MarketIngestRun(source=ec.SOURCE)
    db.add(run)
    db.commit()
    jobs = [(country, kind, fetch, parse) for country in ec.MARKETS
            for kind, fetch, parse in (("public_power", fetch_power, ec.parse_public_power), ("price", fetch_price, ec.parse_price), ("cbpf", fetch_flows, ec.parse_cbpf))]
    jobs.append(("GB", "elexon_fuelinst", lambda _c, s, e: fetch_gb(s, e), lambda _c, payload: elexon.parse_fuelinst(payload)))
    for ds, _topic, dim, mapping in elia.DATASETS:
        jobs.append(("BE", f"elia_{ds}", lambda _c, s, e, ds=ds, dim=dim, mapping=mapping: fetch_elia(ds, dim, list(mapping), s, e),
                     lambda _c, payload, ds=ds, dim=dim, mapping=mapping: elia.parse_dataset(ds, dim, mapping, payload)))

    def get(job):
        country, _kind, fetch, _parse = job
        return fetch(country, start, end)

    fetched = gather(get, jobs, workers=6, budget=FETCH_BUDGET)  # one failing endpoint must not lose the others
    detail, failures = [], 0
    for (country, kind, _fetch, parse), (payload, err) in zip(jobs, fetched, strict=True):
        try:
            if err is not None:
                raise err
            with db.begin_nested():
                parsed = parse(country, payload)
                n = store(db, parsed)
            run.points += n
            db.commit()
            detail.append({"country": country, "endpoint": kind, "points": n, "skipped": parsed.skipped})
        except Exception as e:
            failures += 1
            detail.append({"country": country, "endpoint": kind, "error": f"{type(e).__name__}: {e}"[:300]})
    # Long-horizon stock series (Fluvius DER, monthly/yearly) keep their history; everything else is pruned.
    db.execute(delete(MarketObservation).where(MarketObservation.observed_at < end - RETENTION, MarketObservation.series_key.not_like("be.fluvius.%")))
    # Elia observed series cannot have values in the future (an earlier parser stored zeros there).
    db.execute(delete(MarketObservation).where(MarketObservation.observed_at > end, MarketObservation.series_key.like("be.elia.%"),
                                               MarketObservation.series_key.not_like("%.forecast"), MarketObservation.series_key.not_like("%.dayahead"),
                                               MarketObservation.series_key.not_like("%.capacity")))
    run.detail = detail
    run.finished_at = utcnow()
    run.status = "success" if failures == 0 else ("failed" if failures == len(detail) else "partial")
    run.error = None if failures == 0 else f"{failures} of {len(detail)} requests failed"
    db.commit()
    return run


def _kpi(value, unit: str, definition: str) -> dict:
    return {"value": None if value is None else round(value, 1), "unit": unit, "definition": definition}


def overview(db: Session, country: str, days: int = 7) -> dict:
    country = country.upper()
    series = {s.key: s for s in db.scalars(select(MarketSeries).where(MarketSeries.country == country))}
    last = max((s.last_observed_at for s in series.values() if s.last_observed_at), default=None)
    runs = db.scalars(select(MarketIngestRun).where(MarketIngestRun.source == ec.SOURCE).order_by(MarketIngestRun.id.desc()).limit(1)).first()
    base = {"country": country, "data_origin": "live", "source": ec.SOURCE, "attribution": ec.ATTRIBUTION,
            "license_notes": sorted({s.license_note for s in series.values() if s.license_note}),
            "last_observed_at": last.isoformat() if last else None, "stale": bool(last and utcnow() - last > STALE_AFTER),
            "last_run": {"status": runs.status, "finished_at": runs.finished_at.isoformat() if runs.finished_at else None, "error": runs.error} if runs else None}
    if not series or not last:
        return base | {"available": False, "kpis": {}, "hourly": [], "groups": []}

    since = last - timedelta(days=days)
    hour = func.date_trunc("hour", MarketObservation.observed_at)
    rows = db.execute(
        select(MarketObservation.series_key, hour.label("h"), func.avg(MarketObservation.value))
        .where(MarketObservation.series_key.in_(series.keys()), MarketObservation.observed_at > since)
        .group_by(MarketObservation.series_key, "h")
    ).all()
    by_hour: dict[datetime, dict] = defaultdict(lambda: defaultdict(float))
    for key, h, v in rows:
        s = series[key]
        slot = by_hour[h]
        if s.category == "generation" or s.group == "storage_discharge":
            slot[s.group] += float(v)
        elif s.category == "load":
            slot["load"] += float(v)
        elif s.category == "cross_border":
            slot["net_imports"] += float(v)
        elif s.category == "price":
            slot["price"] = float(v)
    hours = sorted(by_hour)
    present = [g for g in GROUP_ORDER if any(by_hour[h].get(g) for h in hours)]
    hourly = [{"t": h.isoformat(), **{k: round(v, 1) for k, v in by_hour[h].items()}} for h in hours]

    day = [by_hour[h] for h in hours if h > last - timedelta(hours=24)]
    prices = [d["price"] for d in day if "price" in d]
    loads = [d["load"] for d in day if "load" in d]
    imports = [d["net_imports"] for d in day if "net_imports" in d]
    gen = sum(d.get(g, 0.0) for d in day for g in GROUP_ORDER if g != "storage_discharge")
    ren = sum(d.get(g, 0.0) for d in day for g in ec.RENEWABLE_GROUPS)
    kpis = {
        "avg_price": _kpi(sum(prices) / len(prices) if prices else None, "EUR/MWh", "Mean of hourly-averaged day-ahead prices over the latest 24 h of stored data."),
        "min_price": _kpi(min(prices) if prices else None, "EUR/MWh", "Lowest hourly-averaged day-ahead price in the latest 24 h."),
        "max_price": _kpi(max(prices) if prices else None, "EUR/MWh", "Highest hourly-averaged day-ahead price in the latest 24 h."),
        "avg_load": _kpi(sum(loads) / len(loads) / 1000 if loads else None, "GW", "Mean hourly load over the latest 24 h."),
        "renewable_share": _kpi(100 * ren / gen if gen else None, "%", "Wind, solar, hydro, biomass and geothermal as a share of total generation over the latest 24 h (storage excluded)."),
        "net_imports": _kpi(sum(imports) / len(imports) / 1000 if imports else None, "GW", "Mean net cross-border position over the latest 24 h; positive = importing."),
    }
    return base | {"available": True, "window_days": days, "kpis": kpis, "hourly": hourly, "groups": present}
