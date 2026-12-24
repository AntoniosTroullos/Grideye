"""The read models and the Scenario Builder of the web app (/v1/ui)."""

from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.auth.access import Principal
from app.core.clock import utcnow
from app.core.db import get_sessionmaker
from app.core.models import Employee, EngineRun, Event, GridOutage, SourceDocument
from app.risk import hazards as hz
from app.ui import events, ids, monitoring, shared

OTHER = "amelie.dubois"
OUTAGE = "Doel substation out for 48 hours"


@pytest.fixture()
def pieter(as_user):
    return as_user("pieter.claes")


def _get(client, path, headers, code=200):
    r = client.get(f"/v1/ui/{path}", headers=headers)
    assert r.status_code == code, r.text
    return r.json()


def _post(client, path, body, headers, code=200):
    r = client.post(f"/v1/ui/{path}", json=body, headers=headers)
    assert r.status_code == code, r.text
    return r.json()


@pytest.fixture(scope="module")
def run(client, as_user):
    h = as_user("pieter.claes")
    draft = _post(client, "scenarios/draft", {"text": OUTAGE}, h)
    return _post(client, "scenarios/run", {"spec": draft["draft"]["proposals"][0]["spec"]}, h)


def test_ids_keep_their_type():
    assert ids.decode("event", ids.encode("event", 42)) == 42
    assert ids.decode("event", ids.encode("document", 42)) is None
    assert ids.decode("event", "nonsense") is None and ids.decode("event", None) is None


def test_every_endpoint_needs_a_login(client):
    from app.routers.ui import router

    for route in router.routes:
        for method in route.methods:
            r = client.request(method, "/v1" + route.path.replace("{event_id}", "x").replace("{run_id}", "x").replace("{chat_id}", "x"), json={})
            assert r.status_code == 401, (method, route.path, r.status_code)


def test_event_list_pages_do_not_repeat_and_keep_the_level_order(client, pieter):
    seen, cursor = [], None
    while True:
        page = _get(client, "events?view=all&limit=2" + (f"&cursor={cursor.replace('+', '%2B').replace('|', '%7C')}" if cursor else ""), pieter)
        seen += page["items"]
        cursor = page["nextCursor"]
        if not cursor:
            break
    assert len({e["id"] for e in seen}) == len(seen) == page["totals"]["events"] > 2
    assert [e["relevance"] for e in seen] == sorted((e["relevance"] for e in seen), reverse=True)
    assert _get(client, "events?cursor=wrong", pieter, 400)


def test_replayed_items_are_synthetic_and_a_hidden_event_is_not_to_act_on(client, pieter, db):
    page = _get(client, "events?view=all&limit=100", pieter)
    # Other tests of the suite add live events, so each item is compared with its own row.
    origins = {e["id"]: db.get(Event, ids.decode("event", e["id"])).data_origin for e in page["items"]}
    assert "synthetic" in origins.values()
    assert all((e["dataOrigin"] == "live") == (origins[e["id"]] == "live") for e in page["items"])
    assert all(e["dataOrigin"] == "synthetic" for e in page["items"] if origins[e["id"]] == "synthetic")
    e = db.get(Event, ids.decode("event", page["items"][0]["id"]))
    before, e.is_noise = e.is_noise, True
    db.commit()
    try:
        assert ids.encode("event", e.id) not in {x["id"] for x in _get(client, "events?limit=100", pieter)["items"]}
        hidden = next(x for x in _get(client, "events?view=all&limit=100", pieter)["items"] if x["id"] == ids.encode("event", e.id))
        assert hidden["status"] == "dismissed"
        assert ids.encode("event", e.id) not in {x["id"] for x in _get(client, "events/map", pieter)["items"]}
    finally:
        e.is_noise = before
        db.commit()


def test_filters_agree_with_the_items(client, pieter):
    page = _get(client, "events?view=all&limit=100", pieter)
    for kind in page["options"]["kinds"]:
        items = _get(client, f"events?view=all&limit=100&kind={kind}", pieter)["items"]
        assert items and {e["kind"] for e in items} == {kind}
    category = next(c for e in page["items"] for c in e["categories"])
    assert {e["id"] for e in _get(client, f"events?view=all&limit=100&category={category}", pieter)["items"]} == {e["id"] for e in page["items"] if category in e["categories"]}
    placed = _get(client, "events/map", pieter)
    active = _get(client, "status", pieter)["actNowEvents"]
    assert sum(e["relevance"] == 3 for e in placed["items"]) <= active


def test_articles(client, pieter, db):
    page = _get(client, "articles?pageSize=25", pieter)
    assert page["total"] == page["all"] >= len(page["items"]) > 0
    org_id = db.get(SourceDocument, ids.decode("document", page["items"][0]["id"])).org_id
    assert page["live"] == db.query(SourceDocument).filter(SourceDocument.org_id == org_id, SourceDocument.data_origin == "live").count()
    assert all(a["dataOrigin"] == "synthetic" for a in page["items"] if a["url"].startswith("https://replay.grideye.local/"))
    assert all(a["url"].startswith("http") for a in page["items"])
    source = page["options"]["sources"][0]["id"]
    assert 0 < _get(client, f"articles?sourceId={source}", pieter)["total"] <= page["total"]
    skipped = _get(client, "articles?result=skipped&pageSize=100", pieter)["items"]
    assert {a["stage"] for a in skipped} <= {"skipped"}
    assert _get(client, "articles?rule=off_topic", pieter)["total"] == sum(a["prefilterRule"] == "off_topic" for a in skipped)


def test_only_http_links_reach_the_page():
    from app.ui.events import web_url

    assert web_url("https://example.org/a") and web_url("javascript:alert(1)") is None and web_url(None) is None


def test_outages_of_now_only(client, pieter, db):
    now = utcnow()
    common = {"revision": 1, "kind": "generation", "document_type": "A80", "outage_type": "forced", "zone": "BE", "asset_name": "DOEL 4", "nominal_mw": 1000, "min_available_mw": 0}
    db.add_all([GridOutage(key="ui-now", status="active", start_at=now - timedelta(hours=1), end_at=now + timedelta(hours=1), **common),
                GridOutage(key="ui-gone", status="cancelled", start_at=now - timedelta(hours=1), end_at=now + timedelta(hours=1), **common),
                GridOutage(key="ui-past", status="active", start_at=now - timedelta(hours=3), end_at=now - timedelta(hours=2), **common)])
    db.commit()
    try:
        assert len([r for r in _get(client, "outages", pieter)["rows"] if r["assetName"] == "DOEL 4"]) == 1
    finally:
        db.query(GridOutage).filter(GridOutage.key.like("ui-%")).delete()
        db.commit()


def test_weather_is_a_model_and_a_failed_forecast_is_said(db):
    hour = f"{utcnow():%Y-%m-%dT%H:00}"
    calm = {"time": [hour], "temperature_2m": [10], "relative_humidity_2m": [60], "wind_speed_10m": [3], "wind_gusts_10m": [5], "precipitation": [0], "snowfall": [0]}
    fc = [{"hourly": dict(calm)} for _ in hz.REGIONS]
    fc[0]["hourly"]["wind_gusts_10m"], fc[1]["hourly"]["wind_gusts_10m"] = [31], [21]
    out = monitoring.weather(db, lambda: fc, list)
    assert out["dataOrigin"] == "model" and [(i["kind"], i["show"], i["pct"]) for i in out["items"]] == [("storm", "popup", 80), ("storm", "map", 30)]

    def fail():
        raise RuntimeError("no network")

    assert monitoring.weather(db, fail)["status"] == "not_run"

    # Every European country has the same rules: the levels, the pop-up and the first actions.
    europe = [{"hourly": dict(calm)} for _ in hz.EUROPE_POINTS]
    europe[0]["hourly"]["wind_gusts_10m"], europe[1]["hourly"]["wind_gusts_10m"] = [31], [26]
    out = monitoring.weather(db, lambda: fc, lambda: europe)
    rest = [i for i in out["items"] if i["place"] in {p["name"] for p in hz.EUROPE_POINTS}]
    assert len(out["items"]) == 4 and [(i["show"], i["pct"], i["sop"]["level"], bool(i["sop"]["firstActions"])) for i in rest] == [("popup", 80, "Act", True), ("map", 55, "Prepare", True)]
    # Without the second forecast the other warnings stay, and the answer says what is missing.
    out = monitoring.weather(db, lambda: fc, fail)
    assert out["status"] == "ok" and len(out["items"]) == 2 and any("Rest of Europe" in s for s in out["sources"])


def test_map_shows_european_grid_incidents_as_context(client, pieter, db):
    org = db.scalar(select(Event.org_id).limit(1))
    base = {"org_id": org, "summary": "", "data_origin": "live", "first_published_at": utcnow(), "priority": "P3", "is_noise": False, "geo_precision": "city"}
    spain = Event(title="Fire at Madrid substation", event_type="grid_incident", country="ES", lat=40.42, lon=-3.70, **base)
    texas = Event(title="Texas grid fails", event_type="grid_incident", country="US", lat=31.0, lon=-99.0, **base)
    tariff = Event(title="Spanish tariff paper", event_type="regulatory", country="ES", lat=40.42, lon=-3.70, **base)
    db.add_all([spain, texas, tariff])
    db.commit()
    try:
        shown = {x["id"]: x for x in _get(client, "events/map", pieter)["items"]}
        assert ids.encode("event", spain.id) in shown and shown[ids.encode("event", spain.id)]["relevance"] == 1
        assert not {ids.encode("event", texas.id), ids.encode("event", tariff.id)} & set(shown)
        # The map covers Spain, the load flow does not: the draft says so.
        r = client.post("/v1/ui/scenarios/draft", json={"eventId": ids.encode("event", spain.id)}, headers=pieter)
        assert r.status_code == 200, r.text
        assert r.json()["draft"]["proposals"] == [] and r.json()["draft"]["note"].startswith("Spain is outside the grid model")
    finally:
        for e in (spain, texas, tariff):
            db.delete(e)
        db.commit()


def test_channel_switch_and_log_are_personal(client, pieter, as_user):
    r = client.patch("/v1/ui/notification-channels", json={"channel": "email", "enabled": False}, headers=pieter)
    assert {c["id"]: c["enabled"] for c in r.json()["channels"]} == {"web_push": True, "email": False, "sms": True}
    r = client.patch("/v1/ui/notification-channels", json={"channel": "email", "enabled": True}, headers=pieter)
    assert all(c["enabled"] for c in r.json()["channels"])
    assert client.patch("/v1/ui/notification-channels", json={"channel": "in_app", "enabled": False}, headers=pieter).status_code == 422
    log = _get(client, "notifications", pieter)
    assert log["total"] >= len(log["items"]) and not any(i["status"] == "sent" and i["channel"] != "in_app" for i in log["items"])


def test_run_flows_report_and_privacy(client, pieter, as_user, run):
    assert run["result"]["data_origin"] == "model" and run["result"]["load_flow"]
    path = f"scenarios/runs/{run['runId']}"
    assert _get(client, path, pieter)["result"]["title"] == run["result"]["title"]
    field = _get(client, f"{path}/flows", pieter)["field"]
    assert len(field["lines"]["id"]) == len(field["lines"]["state"]) > 1000
    assert _get(client, f"{path}/report", pieter) == {"report": None}
    report = _post(client, f"{path}/report", {}, pieter)["report"]
    assert report["pages"] >= 1 and _post(client, f"{path}/report", {}, pieter)["report"]["id"] == report["id"]
    pdf = client.get(f"/v1/ui/{path}/report/pdf", headers=pieter)
    assert pdf.content.startswith(b"%PDF") and len(pdf.content) == report["byteSize"]
    assert run["runId"] in {i["runId"] for i in _get(client, "scenarios/map", pieter)["items"]}
    assert _get(client, "scenarios/runs?q=doel", pieter)["items"] and not _get(client, "scenarios/runs?q=100%25zz", pieter)["items"]
    other = as_user(OTHER)
    for sub in ("", "/flows", "/report/pdf"):
        _get(client, path + sub, other, 404)
    assert _get(client, f"{path}/zonal", other)["status"] == "none"
    assert run["runId"] not in {i["runId"] for i in _get(client, "scenarios/map", other)["items"]}


def test_a_scenario_from_an_event_shows_on_the_event(client, pieter):
    event = _get(client, "events?view=all&limit=1", pieter)["items"][0]
    draft = _post(client, "scenarios/draft", {"eventId": event["id"]}, pieter)
    assert draft["inputs"]["event"]["id"] == event["id"] and draft["drafter"]["by"] == "rules"
    spec = next(x["spec"] for x in draft["draft"]["proposals"] if x["type"] != "price_policy") if any(x["type"] != "price_policy" for x in draft["draft"]["proposals"]) else None
    if spec is None:
        pytest.skip("the rules draft only price shocks for this event")
    made = _post(client, "scenarios/run", {"spec": spec}, pieter)
    again = _get(client, "events?view=all&limit=1", pieter)["items"][0]
    assert again["scenarios"][0]["runId"] == made["runId"]
    _post(client, "scenarios/draft", {"eventId": ids.encode("event", 999_999)}, pieter, 404)


def test_bad_scenarios_get_a_reason(client, pieter):
    assert "Give a request" in _post(client, "scenarios/draft", {}, pieter, 422)["detail"][0]["msg"]
    bad = {"type": "outage", "title": "X", "params": {"disruption": "line_out", "line_id": 999999999}}
    assert _post(client, "scenarios/check", {"spec": bad}, pieter, 422)["detail"]
    assert _post(client, "scenarios/run", {"spec": {"type": "meteor"}}, pieter, 422)["detail"]


def test_price_shock_without_the_market_model_is_refused_honestly(client, pieter):
    spec = {"type": "price_policy", "title": "CO2 at 130", "params": {"co2_eur_t": 130}}
    try:
        import pypsa  # noqa: F401
    except ImportError:
        assert "not installed" in _post(client, "scenarios/run", {"spec": spec}, pieter, 422)["detail"]
    else:
        run = _post(client, "scenarios/run", {"spec": spec}, pieter)
        assert _get(client, f"scenarios/runs/{run['runId']}/zonal", pieter)["status"] == "succeeded"


def _turn(run=None, message="Doel out"):
    events = [{"type": "scenario", "id": "1", "action": "created", "version": 1, "inputs": [], "answer": run}] if run else [{"type": "text", "text": "Hello"}]
    return {"message": message, "eventHeading": None, "answers": False, "stopped": False, "at": "2026-12-22T10:00:00Z", "events": events}


def test_chats_are_private_and_a_shared_run_survives_the_delete(client, pieter, as_user):
    draft = _post(client, "scenarios/draft", {"text": OUTAGE}, pieter)
    run = _post(client, "scenarios/run", {"spec": draft["draft"]["proposals"][0]["spec"]}, pieter)
    a, b = str(uuid4()), str(uuid4())
    _post(client, f"scenario-chats/{a}/turns", {"turn": _turn(run)}, pieter)
    _post(client, f"scenario-chats/{a}/turns", {"turn": _turn(message="again")}, pieter)
    _post(client, f"scenario-chats/{b}/turns", {"turn": _turn(run)}, pieter)
    item = next(x for x in _get(client, "scenario-chats", pieter)["items"] if x["id"] == a)
    assert item["scenarios"] == 1 and item["title"] == "Doel out"
    assert len(_get(client, f"scenario-chats/{a}", pieter)["turns"]) == 2
    other = as_user(OTHER)
    _get(client, f"scenario-chats/{a}", other, 404)
    _post(client, f"scenario-chats/{a}/turns", {"turn": _turn()}, other, 404)
    assert client.delete(f"/v1/ui/scenario-chats/{a}", headers=other).status_code == 404
    assert client.delete(f"/v1/ui/scenario-chats/{a}", headers=pieter).json() == {"runs": 0}
    assert client.delete(f"/v1/ui/scenario-chats/{b}", headers=pieter).json() == {"runs": 1}
    _get(client, f"scenarios/runs/{run['runId']}", pieter, 404)
    _post(client, "scenario-chats/not-a-uuid/turns", {"turn": _turn()}, pieter, 404)


def test_a_request_that_names_only_a_place_gets_drafts_near_it(client, pieter):
    h = pieter
    for text in ("What if a storm hits Antwerp?", "Storm at the coast on 24 Dec: 72 % rule-based chance. Place 51.22° N, 4.40° E."):
        drafts = _post(client, "scenarios/draft", {"text": text}, h)["draft"]["proposals"]
        assert drafts and {x["type"] for x in drafts} == {"outage"}
        assert all(x["spec"]["event_id"] is None for x in drafts)
    assert _post(client, "scenarios/draft", {"text": "Hello, how are you?"}, h)["draft"]["proposals"] == []


def test_a_duration_in_words_counts(client, pieter):
    drafts = _post(client, "scenarios/draft", {"text": "Nemo Link is out for three days"}, pieter)["draft"]["proposals"]
    spec = drafts[0]["spec"]
    assert spec["duration_hours"] == 72
    changed = _post(client, "scenarios/followup", {"spec": spec, "message": "make it two weeks"}, pieter)["proposal"]["spec"]
    assert changed["duration_hours"] == 336


def test_event_pages_do_not_load_the_article_text(client, pieter):
    """The database plan has a monthly transfer limit, and these requests repeat while a page is open."""
    from sqlalchemy import event

    from app.core.db import get_engine

    shared.clear()
    seen: list[str] = []

    def record(conn, cursor, statement, *_):
        seen.append(statement)

    event.listen(get_engine(), "before_cursor_execute", record)
    try:
        for path in ("events?limit=100", "events/map", "articles?pageSize=100"):
            _get(client, path, pieter)
    finally:
        event.remove(get_engine(), "before_cursor_execute", record)
    loaded = [s.split(" \nFROM ")[0] for s in seen if "source_documents" in s]
    assert loaded
    for column in ("content", "search", "embedding", "shingles"):
        assert not [s for s in loaded if f"source_documents.{column} " in f"{s.replace(',', ' ')} "]


@pytest.fixture()
def builds(monkeypatch):
    """How often the events were read from the database for the list and the map."""
    count: list[int] = []
    real = events._items
    monkeypatch.setattr(events, "_items", lambda db, p, rows: count.append(len(rows)) or real(db, p, rows))
    shared.clear()
    return count


def test_visitors_share_one_copy_and_new_data_shows_at_once(client, pieter, db, builds):
    first = _get(client, "events/map", pieter)
    assert _get(client, "events/map", pieter) == first and len(builds) == 1
    e = db.get(Event, ids.decode("event", first["items"][0]["id"]))
    title = e.title
    try:
        e.title = "A changed title"
        db.commit()
        assert _get(client, "events/map", pieter)["items"][0]["title"] == "A changed title" and len(builds) == 2
    finally:
        e.title = title
        db.commit()
    assert _get(client, "events/map", pieter) == first
    # An event that leaves the time window writes no row, but the copy must change.
    p = SimpleNamespace(org_id=e.org_id)
    later = utcnow() + timedelta(days=events.WINDOW_DAYS + 1)
    assert shared.fingerprint(db, e.org_id, events.scope(p)) != shared.fingerprint(db, e.org_id, events.scope(p, later))


def test_a_filter_or_a_role_has_its_own_copy(client, pieter, builds):
    _get(client, "events?limit=5", pieter)
    _get(client, "events?limit=5&view=all", pieter)
    assert len(builds) == 2
    people = [Principal(employee_id=0, org_id=org, name="", email="", department="", clearance="", active_role=role) for org, role in
              ((1, "executive"), (1, "legal"), (999_999, "executive"))]
    with get_sessionmaker()() as db:
        maps = [events.map_events(db, p) for p in people]
    assert len(builds) == 5 and maps[0]["items"] and maps[2] == {"items": [], "unplacedEvents": 0}


def test_the_shared_copy_never_shows_the_scenarios_of_another_person(client, pieter, as_user, db):
    """Two people of the same organization and role get the same copy."""
    shared.clear()
    p = db.scalar(select(Employee).where(Employee.email == "pieter.claes@grideye.demo"))
    event = db.get(Event, ids.decode("event", _get(client, "events/map", pieter)["items"][0]["id"]))
    run = EngineRun(id=str(uuid4()), org_id=p.org_id, author_id=p.id, event_id=event.id, kind="scenario_run", status="succeeded", inputs={}, outputs={"title": "Mine"})
    db.add(run)
    db.commit()
    try:
        me = Principal(employee_id=p.id, org_id=p.org_id, name="", email="", department="", clearance="", active_role="executive")
        colleague = Principal(**{**vars(me), "employee_id": 0})
        for read in (lambda who: events.map_events(db, who)["items"],
                     lambda who: events.list_events(db, who, limit=100, cursor=None, category=None, evidence=None, kind=None, country=None, min_confidence=None, view="all")["items"]):
            mine = next(i for i in read(me) if i["id"] == ids.encode("event", event.id))
            theirs = next(i for i in read(colleague) if i["id"] == ids.encode("event", event.id))
            assert "Mine" in [s["title"] for s in mine["scenarios"]]
            assert theirs["scenarios"] == [] and theirs["scenarioCount"] == 0
    finally:
        db.delete(run)
        db.commit()
