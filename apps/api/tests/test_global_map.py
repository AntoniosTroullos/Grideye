"""Global Intelligence Map (global-map-v1): worldwide gazetteer, re-locating vague events, real-only map events with an
event list (lead source, place, time), and the worldwide GDELT queries."""

from __future__ import annotations

import re

from sqlalchemy import select

from app.core.clock import utcnow
from app.core.models import Event, Organization
from app.core.settings import get_settings
from app.intel import geo
from app.intel import quality as Q


def test_gazetteer_places_events_worldwide_with_honest_precision():
    assert geo.locate("Blackout hits Kyiv after strikes on substations")["country"] == "UA"
    assert geo.locate("Blackout hits Kyiv after strikes")["geo_precision"] == "city"
    assert geo.locate("Eskom load shedding returns")["country"] == "ZA"
    tx = geo.locate("Texas grid strained by winter storm")
    assert (tx["country"], tx["geo_precision"], tx["region"]) == ("US", "region", "Texas")  # a state is never a city
    assert geo.locate("Puerto Rico suffers island-wide blackout")["country"] == "PR"
    # Ambiguous words are not places: no wrong city is better than a confident wrong one.
    assert geo.locate("SSEN board meets in Perth")["geo_precision"] == "none"
    assert geo.locate("Wir essen zusammen")["geo_precision"] == "none"


def test_relocate_only_makes_locations_more_precise(db):
    org = db.scalar(select(Organization.id))
    vague = Event(org_id=org, title="Substation fire leaves Johannesburg without power", summary="", event_type="security", data_origin="live",
                  geo_precision="none", first_published_at=utcnow())
    countried = Event(org_id=org, title="Grid operator reports outage", summary="", event_type="security", data_origin="live", country="DE",
                      lat=51.1, lon=10.4, geo_precision="country", first_published_at=utcnow())
    synthetic = Event(org_id=org, title="Fire at Berlin substation", summary="", event_type="security", data_origin="synthetic",
                      geo_precision="none", first_published_at=utcnow())
    db.add_all([vague, countried, synthetic])
    db.flush()
    assert Q.relocate(db, org) >= 1
    assert (vague.country, vague.region, vague.geo_precision) == ("ZA", "Johannesburg", "city")
    assert (countried.country, countried.geo_precision) == ("DE", "country")  # nothing better in the text: unchanged
    assert synthetic.geo_precision == "none"  # only live events are touched
    db.rollback()


def test_map_shows_real_events_only_with_list_fields(client, as_user, monkeypatch):
    h = as_user("sophie.laurent")
    monkeypatch.setattr(get_settings(), "show_synthetic_events", False)
    r = client.get("/v1/map/layers?layers=events&days=3650", headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    feats = body["events"]["features"] + [{"properties": u} for u in body["unlocated_events"]]
    assert all(f["properties"]["data_origin"] != "synthetic" for f in feats)
    monkeypatch.setattr(get_settings(), "show_synthetic_events", True)
    body = client.get("/v1/map/layers?layers=events&days=3650", headers=h).json()
    f = body["events"]["features"][0]["properties"]
    assert {"published_at", "place", "country", "publisher", "url", "sources"} <= f.keys()
    times = [x["properties"]["published_at"] for x in body["events"]["features"]]
    assert times == sorted(times, reverse=True)  # newest first, ready for the list
    assert all(x["properties"]["status"] != "superseded" for x in body["events"]["features"])


def test_worldwide_gdelt_queries_exist_and_have_no_country_filter():
    from app.seed.seed import GDELT_SOURCES

    by = {k: q for k, _n, q in GDELT_SOURCES}
    for key in ("gdelt-global-grid-threats", "gdelt-global-outages", "gdelt-global-weather"):
        assert "sourcecountry" not in by[key]
        assert not re.search(r"\b\w{1,2}\b(?![^\"]*\")", re.sub(r'"[^"]*"|\bOR\b|sourcelang:english', "", by[key])), "GDELT rejects words under 3 letters"


def test_a_city_in_another_unnamed_country_is_context_not_the_place():
    assert geo.locate("Russian airstrikes in Ukraine: Zaporizhzhia substation hit")["region"] == "Zaporizhzhia"
    cr = geo.locate("Costa Rica study on energy communities, presented in Barcelona")
    assert (cr["country"], cr["geo_precision"]) == ("CR", "country")


def test_every_country_of_the_european_map_is_in_the_gazetteer():
    assert geo.EUROPE <= set(geo.COUNTRIES)
    for text, cc in (("Storm cuts power in Montenegro", "ME"), ("Fire at Thessaloniki substation", "GR"), ("Outage in Skopje", "MK"), ("Narva power line cut", "EE")):
        assert geo.locate(text)["country"] == cc


def test_news_from_the_rest_of_europe_is_not_distant_news():
    from app.ml import noise

    for word in ("Greece", "Romanian", "Hungary", "Serbia", "Ukraine", "Lithuanian", "Croatia"):
        assert noise._HOME.search(word.lower()), word
    assert noise.geography(Event(title="Fire at Thessaloniki substation", summary="", country="GR")) == "home"
    assert noise.geography(Event(title="Fire at Lagos substation", summary="", country="NG")) != "home"


def test_every_european_country_and_operator_counts_the_same():
    from app.core.settings import Settings
    from app.intel import scoring

    home = Settings(_env_file=None).home_country_set
    assert home == geo.EUROPE

    def points(cc):
        return scoring.relevance(event_type="grid_incident", countries=[cc], region=None, company_relationships=["peer"], has_internal_knowledge=False,
                                 affects_org_asset=False, techs=[], home=home, neighbours=set())[0]

    assert points("BE") == points("ES") == points("FI") > points("US")
