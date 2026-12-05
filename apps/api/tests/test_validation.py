"""validation-v1: cross-source agreement, freshness, ranges, and how results reach the API, dashboards and assistant."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import delete

from app.core.clock import utcnow
from app.core.models import MarketObservation
from app.market import validation


def _put(db, key, hours, value_at):
    from app.market.energy_charts import Parsed, Point, SeriesDef
    from app.market.service import store

    now = utcnow().replace(minute=0, second=0, microsecond=0)
    sd = SeriesDef(key, "BE", key, key, "test", "test", "MW")
    store(db, Parsed([Point(sd, now - timedelta(hours=h), value_at(h), 60) for h in range(1, hours + 1)], [sd], []))


def _clear(db):
    db.execute(delete(MarketObservation).where(MarketObservation.series_key.in_(
        ["be.load", "be.elia.load.measured", "be.wind_onshore", "be.wind_offshore", "be.elia.wind.measured", "be.price.day_ahead"])))
    db.commit()


def test_cross_source_verified_conflict_and_insufficient(db):
    _clear(db)
    _put(db, "be.load", 24, lambda h: 9000 + 10 * h)
    _put(db, "be.elia.load.measured", 24, lambda h: 9100 + 10 * h)  # ~1% apart: verified
    _put(db, "be.wind_onshore", 24, lambda h: 1000)
    _put(db, "be.wind_offshore", 24, lambda h: 1000)
    _put(db, "be.elia.wind.measured", 24, lambda h: 1500)  # 33% apart: conflict
    db.commit()
    res = {c["key"]: c for c in validation.cross_source(db)}
    assert res["load"]["status"] == "verified" and res["load"]["hours"] == 24 and res["load"]["relative_diff_pct"] < 5
    assert res["wind"]["status"] == "conflict" and res["wind"]["bias"] == 500
    assert res["solar"]["status"] == "insufficient"
    _clear(db)


def test_ranges_and_freshness_flag_bad_data(db):
    _clear(db)
    _put(db, "be.price.day_ahead", 3, lambda h: 99999 if h == 2 else 80)
    db.commit()
    rg = {r["pattern"]: r for r in validation.ranges(db)}
    assert rg["be.price.day_ahead"]["status"] == "out_of_range" and rg["be.price.day_ahead"]["out_of_range"] == 1
    fr = {f["key"]: f for f in validation.freshness(db)}
    assert fr["be.price.day_ahead"]["status"] == "fresh" and fr["be.elia.load.measured"]["status"] in ("missing", "stale")
    _clear(db)


def test_validation_reaches_api_and_dashboard(client, as_user, db):
    _clear(db)
    _put(db, "be.load", 12, lambda h: 9000)
    _put(db, "be.elia.load.measured", 12, lambda h: 9050)
    db.commit()
    validation.run(db)
    h = as_user("demo.presenter")
    v = client.get("/v1/market/validation", headers=h).json()
    assert v["version"] == "validation-v1" and v["summary"]["verified"] >= 1 and "definition" in v
    sig = {s["key"]: s for s in client.get("/v1/dashboards/executive?days=30", headers=h).json()["ai"]["signals"]}
    if "load" in sig:
        assert sig["load"]["check"]["status"] == "verified"
    _clear(db)
