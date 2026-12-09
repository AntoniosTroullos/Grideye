"""Event alerts (event-alerts-v1): likelihood factors, routing by threshold, actions by time left, grid impact, team reports, sandbox dispatch."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select

from app.core.clock import utcnow
from app.core.models import Event, Organization
from app.risk import demo_forecast as df
from app.risk import event_alerts as ea
from app.risk import hazards as hz

WX = {"hourly": {"time": [(utcnow() + timedelta(hours=h)).strftime("%Y-%m-%dT%H:00") for h in range(48)],
                 "wind_speed_100m": [4 + (h % 24) * 0.5 for h in range(48)], "shortwave_radiation": [max(0, 500 - abs(h % 24 - 12) * 80) for h in range(48)]}}


def test_likelihood_factors_and_band():
    lk = ea.likelihood("activist_announcement", independent_sources=2, disruptive_group=True, momentum=4, hours_to_event=10)
    assert lk["value"] == 45 + 10 + 15 + 10 + 10 and lk["band"] == "high" and lk["calibrated"] is False
    assert {f["factor"] for f in lk["factors"]} == {"source", "corroboration", "track record", "mobilisation", "timing"}
    low = ea.likelihood("news_unconfirmed", hours_to_event=200, disputed=True)
    assert low["value"] == 1 and low["band"] == "low"


def test_routing_threshold_message_call_email():
    hi = ea.routing(80, 3, 10)
    ch = {d["key"]: d["channel"] for d in hi["deliveries"]}
    assert ch["executives"] == "whatsapp" and ch["control_room"] == "call" and ch["police_liaison"] == "call" and hi["mode"] == "sandbox"
    assert {d["channel"] for d in ea.routing(80, 3, 60)["deliveries"]} == {"whatsapp"}
    lo = ea.routing(40, 1, 60)
    assert {d["channel"] for d in lo["deliveries"]} == {"email"} and "police_liaison" not in {d["key"] for d in lo["deliveries"]}
    urgent = {d["key"]: d["channel"] for d in ea.routing(40, 2, 3)["deliveries"]}
    assert urgent["control_room"] == "whatsapp" and urgent["executives"] == "email"


def test_actions_depend_on_time_left():
    now = ea.actions(10, 80, 3, "Kallo")
    assert now[0]["do"].startswith("Treat substation Kallo") and any("police presence" in a["do"] for a in now)
    assert any(a["do"].startswith("Prepare to request police") for a in ea.actions(10, 40, 1, "Kallo"))
    assert len(ea.actions(24 * 10, 80, 1, "Kallo")) == 1


def test_capacity_factors():
    assert ea.wind_cf(2) == 0 and ea.wind_cf(12) == 0.9 and 0 < ea.wind_cf(8) < 0.9 and ea.wind_cf(30) == 0
    assert ea.solar_cf(1000) == 0.8 and ea.solar_cf(0) == 0


def test_board_scores_demo_and_live_items(db, client, as_user, monkeypatch):
    monkeypatch.setattr(hz, "fetch_forecast", lambda timeout=8.0: [{} for _ in hz.REGIONS])
    org = db.scalar(select(Organization).order_by(Organization.id))
    d = utcnow().date() + timedelta(days=2)
    month = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"][d.month - 1]
    db.add(Event(org_id=org.id, title=f"Code Rouge calls mass action to block fossil gas terminal in Zeebrugge on {d.day} {month}", summary="", event_type="general",
                 status="corroborated", priority="P2", data_origin="live", first_published_at=utcnow() - timedelta(hours=2), independent_source_count=2))
    db.commit()
    raw = [{"Datum": d.strftime("%d.%m.%Y"), "Von": "12:00", "Bis": "15:00", "Thema": "Ende Gelände: Kohleausstieg jetzt", "PLZ": "10557",
            "Versammlungsort": "Invalidenpark", "Aufzugsstrecke": ""}]
    df.refresh_berlin(db, fetcher=lambda: df.berlin_rows(raw))
    b = client.get("/v1/risk/event-alerts?days=7", headers=as_user("pieter.claes")).json()
    assert b["version"] == "event-alerts-v1" and b["calibration"]["status"] == "not calibrated"
    ids = {a["id"]: a for a in b["alerts"]}
    demo = ids["demo-antwerp-blockade"]
    assert demo["data_origin"] == "synthetic" and demo["likelihood"]["value"] >= 70 and demo["routing"]["tier"] == "call+whatsapp"
    assert ids["demo-lubmin-march"]["routing"]["tier"] == "email"
    cr = next(a for a in b["alerts"] if "Code Rouge" in a["title"])
    assert cr["source"] == "activist announcement" and cr["substation"] and cr["country"] == "BE" and cr["severity"]["value"] >= 2
    berlin = next(a for a in b["alerts"] if "Ende Gel" in a["title"])
    assert berlin["likelihood"]["factors"][0]["points"] == 55 and berlin["confirmation"] == "confirmed"
    nodemo = client.get("/v1/risk/event-alerts?days=7&demo=false", headers=as_user("pieter.claes")).json()
    assert not any(a["data_origin"] == "synthetic" for a in nodemo["alerts"])


def test_report_grid_teams_paper_and_dispatch(db, client, as_user, monkeypatch):
    monkeypatch.setattr(ea, "fetch_weather", lambda lat, lon, timeout=6.0: WX)
    monkeypatch.setattr(hz, "fetch_forecast", lambda timeout=8.0: [{} for _ in hz.REGIONS])
    alert = ea.find(db, 1, "demo-antwerp-blockade")
    rep = ea.report(alert, "all", db, weather_fetcher=lambda lat, lon: WX)
    ops = rep["teams"]["grid_ops"]["grid"]
    assert ops["available"] and ops["affected_substations"][0]["role"].startswith("out of service")
    assert ops["load"]["substation_load_mw"] >= 0 and ops["affected_lines"] and len(ops["renewable_outlook"]) == 3
    assert rep["teams"]["finance"]["costs"]["company"][0]["eur"] > 0
    assert "SCENARIO DEMONSTRATION" in rep["paper"] and "Transmission lines affected" in rep["paper"] and "Actions by team" in rep["paper"]
    r = client.get("/v1/risk/event-alerts/demo-antwerp-blockade/report?team=finance", headers=as_user("pieter.claes")).json()
    assert list(r["teams"]) == ["finance"]
    assert client.get("/v1/risk/event-alerts/nope/report", headers=as_user("pieter.claes")).status_code == 404
    dsp = client.post("/v1/risk/event-alerts/demo-antwerp-blockade/dispatch", headers=as_user("pieter.claes")).json()
    assert dsp["mode"] == "sandbox" and all(x["status"] == "simulated" for x in dsp["deliveries"])
    assert {x["channel"] for x in dsp["deliveries"]} == {"whatsapp", "call"}
    box = client.get("/v1/risk/event-alerts/outbox", headers=as_user("pieter.claes")).json()
    assert len(box["deliveries"]) >= len(dsp["deliveries"])


def test_weather_failure_keeps_base_case(db, monkeypatch):
    monkeypatch.setattr(hz, "fetch_forecast", lambda timeout=8.0: [{} for _ in hz.REGIONS])
    alert = ea.find(db, 1, "demo-lubmin-march")

    def boom(lat, lon):
        raise TimeoutError("x")

    g = ea.grid_impact(alert, db, weather_fetcher=boom)
    assert g["available"] and g["renewable_outlook"] == [] and "unavailable" in g["weather_note"]


def _wx(rows):
    """Open-Meteo-shaped forecast: the same hourly rows for every region."""
    t0 = utcnow().replace(minute=0, second=0, microsecond=0)
    keys = ["temperature_2m", "relative_humidity_2m", "wind_speed_10m", "wind_gusts_10m", "precipitation", "snowfall"]
    h = {"time": [(t0 + timedelta(hours=i + 2)).strftime("%Y-%m-%dT%H:00") for i in range(len(rows))]}
    for j, k in enumerate(keys):
        h[k] = [r[j] for r in rows]
    return [{"hourly": h} for _ in hz.REGIONS]


def test_icing_table_bands_humidity_wind():
    assert hz.icing(1.0, 99, 5, 0) is None and hz.icing(-2, 70, 5, 0) is None  # switched off: too warm or too dry
    assert hz.icing(-2, 90, 3, 0)["pct"] == round(30 * 1.2 * 1.0)
    assert hz.icing(-4, 90, 3, 0)["pct"] == round(50 * 1.2)  # colder band is higher
    assert hz.icing(-4, 97, 12, 0.5)["pct"] == min(95, round(50 * 1.5 * 1.3 + 15))
    assert hz.icing(-0.5, 80, 3, 0)["pct"] == 8
    assert hz.storm(26)["pct"] == 55 and hz.storm(15) is None
    assert hz.wildfire(34, 18, 11)["pct"] == 65 and hz.wildfire(25, 18, 11) is None
    assert hz.heat(36)["pct"] == 45


def test_hazards_become_events_with_line_scenario(db, monkeypatch):
    monkeypatch.setattr(hz, "fetch_forecast", lambda timeout=8.0: _wx([(-3.5, 96, 9, 25, 0.4, 0.2)] * 6 + [(2, 70, 3, 5, 0, 0)] * 10))
    b = ea.board(db, 1, 7, include_demo=True)
    ice = [a for a in b["alerts"] if a["hazard"] and a["hazard"]["kind"] == "icing" and a["data_origin"] == "model"]
    assert len(ice) == len(hz.REGIONS) and ice[0]["likelihood"]["value"] == min(95, round(50 * 1.5 * 1.1 + 15))
    assert ice[0]["severity"]["value"] == 3 and ice[0]["routing"]["tier"] == "call+whatsapp" and ice[0]["hazard"]["line"]
    assert any("de-icing" in a["do"] for a in ice[0]["actions"])
    demo = next(a for a in b["alerts"] if a["id"] == "demo-icing-ardennes")
    assert demo["data_origin"] == "synthetic" and demo["likelihood"]["value"] >= 70
    g = ea.grid_impact(demo, db, weather_fetcher=lambda lat, lon: WX)
    assert g["available"] and g["scenario"].startswith("Line icing: line") and g["affected_lines"][0]["status"] == "out of service"
    assert b["hazards"]["tables"]["icing"]["switch_on"].startswith("temperature <= 0")
    assert any(c["status"] == "proposed" for c in b["hazards"]["tables"]["coverage"])
