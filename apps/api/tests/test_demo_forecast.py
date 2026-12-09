"""7-day demonstration forecast (demo-forecast-v1): Berlin police list rows, Brussels news announcements, relevance."""

from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import select

from app.core.clock import utcnow
from app.core.models import Event, Organization
from app.risk import demo_forecast as df


def test_dates_in_four_languages():
    today = date(2026, 12, 9)
    assert date(2026, 12, 16) in df.dates_in("National demonstration in Brussels on 16 December", today)
    assert date(2026, 12, 12) in df.dates_in("Betoging in Brussel op 12 december", today)
    assert date(2026, 12, 14) in df.dates_in("Manifestation le 14 décembre à Bruxelles", today)
    assert date(2027, 1, 5) in df.dates_in("Kundgebung am 5. Januar", today)
    assert date(2026, 12, 11) in df.dates_in("Demo am 11.12.2026", today)


def test_relevance_scores_and_berlin_rows():
    s, why = df.relevance("Klimaschutz jetzt: Blockade gegen Kohlekraft", "same postcode as 50Hertz HQ")
    assert s == 3 and len(why) == 3
    assert df.relevance("Solidarität mit Kurdistan", None)[0] == 0
    rows = df.berlin_rows([{"Datum": "12.12.2026", "Von": "14:00", "Bis": "16:00", "Thema": "Ende Gelände: Kohleausstieg sofort", "PLZ": "10557",
                            "Versammlungsort": "Invalidenpark", "Aufzugsstrecke": "Invalidenstr. - Heidestr.", "Veranstalter": "never stored"}])
    assert df.berlin_rows([{"last_update": "08.12.2026", "datum": "2026-12-13", "thema": "x"}])[0]["date"] == "2026-12-13"
    assert rows[0]["date"] == "2026-12-12" and rows[0]["postcode"] == "10557" and "never stored" not in str(rows[0])


def test_forecast_endpoint_berlin_snapshot_and_brussels_news(db, client, as_user):
    today = utcnow().date()
    d = today + timedelta(days=2)
    raw = [{"Datum": d.strftime("%d.%m.%Y"), "Von": "12:00", "Bis": "15:00", "Thema": "Klimastreik vor dem Hauptbahnhof", "PLZ": "10557",
            "Versammlungsort": "Washingtonplatz", "Aufzugsstrecke": ""},
           {"Datum": d.strftime("%d.%m.%Y"), "Von": "10:00", "Bis": "11:00", "Thema": "Gegen Mieterhöhungen", "PLZ": "12043", "Versammlungsort": "Neukölln", "Aufzugsstrecke": ""}]
    run = df.refresh_berlin(db, fetcher=lambda: df.berlin_rows(raw))
    assert run.status == "success" and run.points == 2
    org = db.scalar(select(Organization).order_by(Organization.id))
    month = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"][d.month - 1]
    db.add(Event(org_id=org.id, title=f"Unions call national strike and march in Brussels on {d.day} {month} against energy prices", summary="", event_type="general",
                 status="corroborated", priority="P2", data_origin="live", first_published_at=utcnow() - timedelta(hours=3), independent_source_count=2))
    db.commit()
    b = client.get("/v1/risk/demo-forecast?days=7", headers=as_user("pieter.claes")).json()
    assert b["version"] == "demo-forecast-v1" and b["counts"]["berlin_notified"] >= 2
    berlin = [a for a in b["agenda"] if a["city"] == "Berlin"]
    assert any("Klimastreik" in a["topic"] and a["relevance"] == 2 and a["label"] == "confirmed" for a in berlin)
    assert not any("Mieterhöhungen" in a["topic"] for a in berlin)
    bru = [a for a in b["agenda"] if a["city"] == "Brussels"]
    assert bru and bru[0]["label"] == "reported" and bru[0]["relevance"] >= 2
    assert b["sources"]["berlin"]["snapshots_kept"] >= 1


def test_dresden_list_joins_the_forecast_as_50hertz_area(db, client, as_user):
    day = (utcnow().date() + timedelta(days=2)).strftime("%d.%m.%Y")
    page = ("<table><tr><th>Datum</th><th>Von</th><th>Thema</th><th>Ort</th></tr>"
            f"<tr><td>{day}</td><td>10:00</td><td>Klimablockade gegen Kohlekraftwerke</td><td>Altmarkt</td></tr></table>")
    run = df.refresh_dresden(db, fetcher=lambda: df.berlin_rows(df._html_rows(page)))
    assert run.status == "success" and run.points == 1 and run.source == df.DRESDEN_SOURCE
    f = client.get("/v1/risk/demo-forecast", headers=as_user("pieter.claes")).json()
    row = next(a for a in f["agenda"] if a["city"] == "Dresden")
    assert row["relevance"] >= 2 and row["office"].startswith("50Hertz area") and f["counts"]["dresden_notified"] == 1
    assert "Veranstalter" not in str(row)


def test_html_rows_accepts_a_td_header_row():
    page = "<table><tr><td>Datum</td><td>Thema</td></tr><tr><td>12.12.2026</td><td>Demo</td></tr></table>"
    assert df._html_rows(page) == [{"datum": "12.12.2026", "thema": "Demo"}]
