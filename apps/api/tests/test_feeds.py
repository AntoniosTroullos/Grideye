"""Extra public feeds (Open-Meteo, JAO Core, ENTSOG) and the TED adapter, on payloads shaped like the providers' responses."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.core.models import MarketIngestRun, MarketSeries
from app.ingestion.adapters import parse_ted
from app.market import feeds

T0 = int(datetime(2026, 12, 5, tzinfo=UTC).timestamp())


def test_weather_parses_every_point_and_skips_gaps():
    loc = {"hourly": {"time": [T0, T0 + 3600], "temperature_2m": [4.5, None], "wind_speed_100m": [30.0, 35.0], "shortwave_radiation": [0, 12.0], "cloud_cover": [90, 80]}}
    p = feeds.parse_weather([loc] * len(feeds.WX_POINTS))
    keys = {s.key for s in p.series}
    assert {"wx.be.temperature", "wx.be_offshore.wind100", "wx.gb.solar_radiation"} <= keys
    assert len(p.points) == len(feeds.WX_POINTS) * 7  # one null temperature per point skipped
    assert all(s.category == "weather" for s in p.series) and "CC BY 4.0" in p.license_note


def test_jao_net_positions_and_binding_constraints():
    payload = {
        "maxNetPos": [{"dateTimeUtc": "2026-12-05T10:00:00Z", "minBE": -3200, "maxBE": 4100, "minDE": -9000}],
        "shadowPrices": [{"dateTimeUtc": "2026-12-05T10:00:00Z", "tso": "ELIA", "shadowPrice": 12.5, "cnecName": "Avelgem-Horta"},
                         {"dateTimeUtc": "2026-12-05T10:00:00Z", "tso": "TENNET_NL", "shadowPrice": 30.0}],
    }
    p = feeds.parse_jao(payload)
    v = {pt.series.key: pt.value for pt in p.points}
    assert v == {"be.jao.min_net_pos": -3200, "be.jao.max_net_pos": 4100, "be.jao.binding_cnecs": 2, "be.jao.binding_cnecs_elia": 1, "be.jao.max_shadow_price": 30.0}
    assert feeds.parse_jao({"maxNetPos": [{"foo": 1}]}).skipped  # unknown shape is reported, not guessed


def test_entsog_daily_entry_exit_and_lng():
    rows = [
        {"periodFrom": "2026-12-04T06:00:00+01:00", "directionKey": "entry", "value": 500_000_000, "unit": "kWh/d", "pointLabel": "Zeebrugge LNG Terminal"},
        {"periodFrom": "2026-12-04T06:00:00+01:00", "directionKey": "entry", "value": 300_000_000, "unit": "kWh/d", "pointLabel": "'s-Gravenvoeren"},
        {"periodFrom": "2026-12-04T06:00:00+01:00", "directionKey": "exit", "value": 200_000_000, "unit": "kWh/d", "pointLabel": "Blaregnies"},
        {"periodFrom": "2026-12-04T06:00:00+01:00", "directionKey": "exit", "value": None, "unit": "kWh/d"},
    ]
    v = {pt.series.key: pt.value for pt in feeds.parse_entsog(rows).points}
    assert v == {"be.gas.entry": 800.0, "be.gas.exit": 200.0, "be.gas.lng_zeebrugge": 500.0}


def test_ted_notices_become_items():
    payload = {"notices": [{"publication-number": "712345-2026", "notice-title": {"eng": "Belgium-Brussels: Power cables"}, "buyer-name": {"eng": ["Elia Transmission Belgium"]},
                            "organisation-country-buyer": ["BEL"], "publication-date": "2026-12-03+01:00", "notice-type": "can-standard", "classification-cpv": ["31321000"]},
                           {"publication-number": "", "notice-title": {}}]}
    (it,) = parse_ted(payload)
    assert it.title.startswith("Contract award: Belgium-Brussels: Power cables")
    assert it.publisher == "Elia Transmission Belgium" and it.url.endswith("712345-2026") and it.published_at.date().isoformat() == "2026-12-03"


def test_feed_run_stores_and_is_not_due_again(db, monkeypatch):
    loc = {"hourly": {"time": [T0], "temperature_2m": [4.5], "wind_speed_100m": [30.0], "shortwave_radiation": [0], "cloud_cover": [90]}}
    f = feeds.Feed("test-wx", "test", timedelta(hours=3), lambda: [loc] * len(feeds.WX_POINTS), feeds.parse_weather)
    r = feeds.run(db, f)
    assert r.status == "success" and r.points == 4 * len(feeds.WX_POINTS)
    assert db.get(MarketSeries, "wx.be.wind100").unit == "km/h"
    assert feeds.due(db, f) is False
    bad = feeds.Feed("test-bad", "bad", timedelta(hours=3), lambda: (_ for _ in ()).throw(RuntimeError("down")), feeds.parse_weather)
    assert feeds.run(db, bad).status == "failed"
    db.query(MarketIngestRun).filter(MarketIngestRun.source.in_(("test-wx", "test-bad"))).delete()
    db.commit()


def test_department_signals_from_feeds(db):
    from app.auth.access import Principal
    from app.core.clock import utcnow
    from app.dashboards.insights import signals
    from app.market.service import store

    now = utcnow().replace(minute=0, second=0, microsecond=0)
    hrs = [int((now + timedelta(hours=h)).timestamp()) for h in range(1, 6)]
    loc = {"hourly": {"time": hrs, "temperature_2m": [2, 1, -1, 0, 3], "wind_speed_100m": [40, 50, 60, 50, 40], "shortwave_radiation": [0, 100, 300, 50, 0], "cloud_cover": [1] * 5}}
    store(db, feeds.parse_weather([loc] * len(feeds.WX_POINTS)))
    t = (now - timedelta(hours=2)).isoformat()
    store(db, feeds.parse_jao({"maxNetPos": [], "shadowPrices": [{"dateTimeUtc": t, "tso": "ELIA", "shadowPrice": 5}, {"dateTimeUtc": t, "tso": "RTE", "shadowPrice": 9}]}))
    store(db, feeds.parse_entsog([{"periodFrom": (now - timedelta(days=1)).isoformat(), "directionKey": "entry", "value": 400_000_000, "unit": "kWh/d", "pointLabel": "Zeebrugge LNG"}]))
    db.commit()
    p = Principal(1, 1, "x", "x", "x", "restricted", "grid_engineering")
    got = {s["key"]: s for s in signals(db, p, "grid_engineering")}
    assert got["wind"]["value"] == 48 and "peak 60" in got["wind"]["detail"]
    assert got["congestion"]["value"] == 2.0 and "1 of 1 hours" in got["congestion"]["detail"]
    assert got["temperature"]["value"] == -1
    fin = [s["key"] for s in signals(db, p, "strategy_finance")]
    assert "gas" in fin and fin.index("gas") < fin.index("wind")
    from app.core.models import MarketSeries

    db.query(MarketSeries).filter(MarketSeries.key.like("wx.%") | MarketSeries.key.like("be.jao.%") | MarketSeries.key.like("be.gas.%")).delete(synchronize_session=False)
    db.commit()


def test_elia_picks_datasets_by_title_and_keeps_national_totals():
    catalog = [{"id": "ods001", "title": "Measured and forecasted total load on the Belgian grid (Historical data)"},
               {"id": "ods003", "title": "Measured and forecasted total load on the Belgian grid (Near-real-time)"},
               {"id": "ods086", "title": "Wind power production estimation and forecast on Belgian grid (Near real-time)"}]
    assert feeds._elia_pick(catalog, ("total load", "near")) == "ods003"
    assert feeds._elia_pick(catalog, ("photovoltaic", "near")) is None
    payload = {
        "be.elia.total_load": {"dataset": "ods003", "records": [{"datetime": "2026-12-05T10:15:00+00:00", "totalload": 9800.5}, {"datetime": "2026-12-05T10:00:00+00:00", "totalload": 9700.0}]},
        "be.elia.wind": {"dataset": "ods086", "records": [{"datetime": "2026-12-05T10:00:00+00:00", "region": "Federal", "measured": 2100.0},
                                                          {"datetime": "2026-12-05T10:00:00+00:00", "region": "Flanders", "measured": 300.0}]},
        "be.elia.solar": {"dataset": None, "records": []},
        "be.elia.imbalance_price": {"dataset": "ods162", "records": [{"datetime": "2026-12-05T10:00:00+00:00", "other": 1}]},
    }
    p = feeds.parse_elia(payload)
    by = {}
    for pt in p.points:
        by.setdefault(pt.series.key, []).append(pt)
    assert [x.value for x in by["be.elia.total_load"]] == [9700.0, 9800.5] and by["be.elia.total_load"][0].duration_minutes == 15
    assert [x.value for x in by["be.elia.wind"]] == [2100.0]  # the Federal total, not Federal + Flanders
    assert any("be.elia.solar" in s for s in p.skipped) and any("ods162" in s for s in p.skipped)
    assert "Elia" in p.license_note


def test_tracked_grid_projects_link_news(client, as_user):
    r = client.get("/v1/grid/projects", headers=as_user("demo.presenter"))
    assert r.status_code == 200
    d = r.json()
    names = {x["name"] for x in d["projects"]}
    assert {"Ventilus", "Boucle du Hainaut", "Princess Elisabeth Island", "Nautilus", "TritonLink"} <= names
    assert all(x["data_origin"] == "public_reference" and x["refs"] for x in d["projects"])
