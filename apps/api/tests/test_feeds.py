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


def test_tracked_grid_projects_link_news(client, as_user):
    r = client.get("/v1/grid/projects", headers=as_user("demo.presenter"))
    assert r.status_code == 200
    d = r.json()
    names = {x["name"] for x in d["projects"]}
    assert {"Ventilus", "Boucle du Hainaut", "Princess Elisabeth Island", "Nautilus", "TritonLink"} <= names
    assert all(x["data_origin"] == "public_reference" and x["refs"] for x in d["projects"])


def test_press_page_reads_items_below_the_listing_path():
    from app.ingestion.adapters import parse_press_page

    html = ('<div><span>30-11-2026</span><a href="/en/publications/note-z3300">Note on the price formation on the Belgian day-ahead market</a></div>'
            '<a href="/en/publications/page/2">Next page of all the publications listed</a><a href="/en/about">About the federal regulator CREG and its board</a>')
    items = parse_press_page(html, "https://www.creg.be/en/publications")
    assert [i.url for i in items] == ["https://www.creg.be/en/publications/note-z3300"]


def test_code_rouge_press_page_is_an_activist_source_that_never_corroborates():
    from app.ingestion.adapters import parse_press_page
    from app.seed.seed import CATALOGUE_SOURCES

    row = next(r for r in CATALOGUE_SOURCES if r[0] == "code-rouge-press")
    assert row[3] == "activist" and row[4] == "press_page" and row[6] == 3 and "never corroborates" in row[8]
    html = ('<article><time>2026-12-08</time><a href="/en/press/press-releases/code-rouge-announces-new-mass-action/">'
            'Code Rouge announces a new mass action against fossil infrastructure</a></article>'
            '<a href="/en/press/press-releases/page/2/">Older press releases from the coalition archive</a>'
            '<a href="/en/join/">Join the action and register for the training weekend</a>')
    items = parse_press_page(html, row[5])
    assert [i.url for i in items] == ["https://code-rouge.be/en/press/press-releases/code-rouge-announces-new-mass-action/"]


def test_fluvius_der_series_are_running_totals():
    from app.market import fluvius

    payload = {
        "storage": [{"maand_in_dienst": "2026-10-01", "kwh": 5000.0, "kva": 2500.0, "n": 900}, {"maand_in_dienst": "2026-09-01", "kwh": 4000.0, "kva": 2000.0, "n": 800}],
        "local_production": [{"peildatum": "2026-12-01", "technologie": "Zonne-energie", "kva": 9000000.0, "n": 1}, {"peildatum": "2026-12-01", "technologie": "Wind", "kva": 1000000.0, "n": 1}],
        "ev": [{"jaartal_indienstname": "2025", "kva": 11000.0, "n": 1000}, {"jaartal_indienstname": "2026", "kva": 22000.0, "n": 2000}, {"jaartal_indienstname": None, "n": 5}],
    }
    p = fluvius.parse(payload)
    by: dict = {}
    for pt in p.points:
        by.setdefault(pt.series.key, []).append(pt.value)
    assert by["be.fluvius.storage.energy"] == [4.0, 9.0]  # MWh, cumulative by month
    assert by["be.fluvius.local_production.total"] == [10000.0]  # MVA
    assert by["be.fluvius.ev.count"] == [1000.0, 3000.0]
    assert "FLUVIUS" in p.license_note and not p.skipped


def test_newsroom_that_keeps_timing_out_is_switched_off(db, monkeypatch):
    import httpx

    from app.core.models import Source
    from app.ingestion import adapters, pipeline

    src = db.query(Source).filter(Source.key == "vreg-news").one()
    src.is_active, src.consecutive_failures = True, 0

    def slow(self, log):
        raise httpx.ReadTimeout("timed out")

    monkeypatch.setattr(adapters.PressPageAdapter, "fetch", slow)
    for _ in range(pipeline.AUTO_OFF_AFTER - 1):
        pipeline.run_source(db, src)
    assert src.is_active
    pipeline.run_source(db, src)
    assert not src.is_active and "Switched off automatically" in src.terms_note
    assert adapters.PressPageAdapter.SLOW_PAGES["www.vreg.be"] > adapters.PressPageAdapter.TIMEOUT
