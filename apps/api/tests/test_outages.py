"""ENTSO-E outages: parsing recorded document shapes, revision handling, storage and the summary."""

from __future__ import annotations

import io
import time
import zipfile
from datetime import UTC, datetime, timedelta

from app.core.models import GridOutage, MarketIngestRun
from app.market import entsoe, outages

NS = "urn:iec62325.351:tc57wg16:451-6:outagedocument:3:0"
NOW = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)


def _d(t: datetime) -> tuple[str, str]:
    return t.strftime("%Y-%m-%d"), t.strftime("%H:%M:%SZ")


def gen_doc(mrid="DOC-GEN-1", revision=1, business="A54", status="A05", name="DOEL 4", nominal=1039, available=(0.0,), start=None, end=None, psr="B14"):
    start, end = start or NOW - timedelta(hours=6), end or NOW + timedelta(days=2)
    (sd, st), (ed, et) = _d(start), _d(end)
    points = "".join(f"<Point><position>{i + 1}</position><quantity>{q}</quantity></Point>" for i, q in enumerate(available))
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<Unavailability_MarketDocument xmlns="{NS}">
  <mRID>{mrid}</mRID><revisionNumber>{revision}</revisionNumber><type>A80</type>
  <docStatus><value>{status}</value></docStatus>
  <TimeSeries>
    <mRID>1</mRID><businessType>{business}</businessType>
    <biddingZone_Domain.mRID codingScheme="A01">10YBE----------2</biddingZone_Domain.mRID>
    <start_DateAndOrTime.date>{sd}</start_DateAndOrTime.date><start_DateAndOrTime.time>{st}</start_DateAndOrTime.time>
    <end_DateAndOrTime.date>{ed}</end_DateAndOrTime.date><end_DateAndOrTime.time>{et}</end_DateAndOrTime.time>
    <quantity_Measure_Unit.name>MAW</quantity_Measure_Unit.name><curveType>A03</curveType>
    <production_RegisteredResource.mRID codingScheme="A01">22WDOEL4X</production_RegisteredResource.mRID>
    <production_RegisteredResource.name>{name}</production_RegisteredResource.name>
    <production_RegisteredResource.location.name>Doel</production_RegisteredResource.location.name>
    <production_RegisteredResource.pSRType.psrType>{psr}</production_RegisteredResource.pSRType.psrType>
    <production_RegisteredResource.pSRType.powerSystemResources.mRID codingScheme="A01">22WDOEL4U</production_RegisteredResource.pSRType.powerSystemResources.mRID>
    <production_RegisteredResource.pSRType.powerSystemResources.name>{name}</production_RegisteredResource.pSRType.powerSystemResources.name>
    <production_RegisteredResource.pSRType.powerSystemResources.nominalP unit="MAW">{nominal}</production_RegisteredResource.pSRType.powerSystemResources.nominalP>
    <Available_Period>
      <timeInterval><start>{start:%Y-%m-%dT%H:%MZ}</start><end>{end:%Y-%m-%dT%H:%MZ}</end></timeInterval>
      <resolution>PT60M</resolution>{points}
    </Available_Period>
  </TimeSeries>
  <Reason><code>B18</code><text>Turbine trip</text></Reason>
</Unavailability_MarketDocument>"""


def link_doc():
    start, end = NOW - timedelta(hours=1), NOW + timedelta(hours=10)
    (sd, st), (ed, et) = _d(start), _d(end)
    return f"""<Unavailability_MarketDocument xmlns="{NS}">
  <mRID>DOC-LINK-1</mRID><revisionNumber>2</revisionNumber><type>A78</type>
  <TimeSeries>
    <mRID>1</mRID><businessType>A53</businessType>
    <in_Domain.mRID codingScheme="A01">10YGB----------A</in_Domain.mRID>
    <out_Domain.mRID codingScheme="A01">10YBE----------2</out_Domain.mRID>
    <start_DateAndOrTime.date>{sd}</start_DateAndOrTime.date><start_DateAndOrTime.time>{st}</start_DateAndOrTime.time>
    <end_DateAndOrTime.date>{ed}</end_DateAndOrTime.date><end_DateAndOrTime.time>{et}</end_DateAndOrTime.time>
    <Asset_RegisteredResource><mRID codingScheme="A01">10TNEMO</mRID><name>Nemo Link</name><asset_PSRType.psrType>B22</asset_PSRType.psrType></Asset_RegisteredResource>
    <Available_Period><timeInterval><start>{start:%Y-%m-%dT%H:%MZ}</start><end>{end:%Y-%m-%dT%H:%MZ}</end></timeInterval>
      <resolution>PT60M</resolution><Point><position>1</position><quantity>500</quantity></Point></Available_Period>
  </TimeSeries>
</Unavailability_MarketDocument>"""


ACK = """<Acknowledgement_MarketDocument xmlns="urn:iec62325.351:tc57wg16:451-1:acknowledgementdocument:7:0">
  <mRID>x</mRID><Reason><code>999</code><text>No matching data found for Data item ...</text></Reason></Acknowledgement_MarketDocument>"""


def zipped(*docs: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for i, d in enumerate(docs):
            z.writestr(f"doc{i}.xml", d)
    return buf.getvalue()


def test_parse_generation_curve_and_planned_forced():
    # 1039 MW unit, available 0 MW for 3 h, then 500 MW until the end (curve A03: a point holds until the next one).
    o = entsoe.parse_document(gen_doc(available=(0.0, 0.0, 0.0, 500.0)))[0]
    assert (o.kind, o.zone, o.outage_type, o.fuel, o.nominal_mw, o.asset_name) == ("generation", "BE", "forced", "nuclear", 1039.0, "DOEL 4")
    assert o.reason_code == "B18" and o.reason_text == "Turbine trip"
    assert entsoe.unavailable_at(o, NOW - timedelta(hours=5)) == 1039.0
    assert entsoe.unavailable_at(o, NOW - timedelta(hours=1)) == 539.0
    assert o.periods[-1]["end"] == (NOW + timedelta(days=2)).isoformat()
    assert entsoe.parse_document(gen_doc(business="A53"))[0].outage_type == "planned"


def test_parse_transmission_zip_and_acknowledgement():
    got = entsoe.parse_payload(zipped(gen_doc(), link_doc()))
    link = next(o for o in got if o.kind == "transmission")
    assert (link.zone, link.zone_to, link.asset_name, link.fuel, link.min_available_mw) == ("BE", "GB", "Nemo Link", "link", 500.0)
    assert entsoe.parse_payload(ACK.encode()) == []
    assert "No matching data" in entsoe.acknowledgement_reason(ACK.encode())


def test_rejects_entity_declarations():
    import pytest

    with pytest.raises(ValueError):
        entsoe.parse_document('<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaa">]><x>&a;</x>')


def test_latest_revision_wins():
    docs = entsoe.parse_document(gen_doc(revision=1, available=(0.0,))) + entsoe.parse_document(gen_doc(revision=3, available=(800.0,)))
    (o,) = entsoe.latest_revisions(docs)
    assert o.revision == 3 and o.min_available_mw == 800.0


def test_queries_cover_zones_and_be_borders():
    labels = {q.label for q in entsoe.queries(NOW, NOW + timedelta(days=1))}
    assert {"A80:BE", "A77:DE", "A78:BE>GB", "A78:NL>BE"} <= labels
    q = next(q for q in entsoe.queries(NOW, NOW + timedelta(days=1)) if q.label == "A78:BE>GB")
    assert q.params["Out_Domain"] == "10YBE----------2" and q.params["In_Domain"] == "10YGB----------A"


def test_queries_cover_the_rest_of_europe_for_the_next_days_only():
    qs = {q.label: q for q in entsoe.queries(NOW, NOW + timedelta(days=30))}
    assert len({eic for _, eic in entsoe.EUROPE_ZONES}) == len(entsoe.EUROPE_ZONES)
    assert not {eic for _, eic in entsoe.EUROPE_ZONES} & set(entsoe.BIDDING_ZONES.values())
    spain = qs["A80:ES:10YES-REE------0"]
    assert spain.params["periodEnd"] == f"{NOW + timedelta(days=3):%Y%m%d%H%M}"
    assert qs["A80:BE"].params["periodEnd"] == f"{NOW + timedelta(days=30):%Y%m%d%H%M}"  # the home zones keep the whole period
    # The zones of one country give the same country code: it is the key to the plants of the map.
    assert {entsoe.EIC_TO_ZONE[eic] for cc, eic in entsoe.EUROPE_ZONES if cc == "NO"} == {"NO"}


def test_fetch_all_needs_a_token(monkeypatch):
    import pytest

    monkeypatch.setattr(entsoe.get_settings(), "entsoe_api_token", None)
    with pytest.raises(entsoe.NotConfigured):
        entsoe.fetch_all()


def test_fetch_all_hides_token_in_errors():
    def fetch(q, token):
        if q.label == "A80:BE":
            return entsoe.parse_document(gen_doc()), {"query": q.label, "documents": 1}
        raise RuntimeError(f"boom with {token}")

    got, log = entsoe.fetch_all(token="SECRET-TOKEN", fetch=fetch)
    assert len(got) == 1
    assert all("SECRET-TOKEN" not in str(e) for e in log)


def test_ingest_and_summary(db):
    docs = (entsoe.parse_document(gen_doc(available=(0.0,)))
            + entsoe.parse_document(gen_doc(mrid="DOC-GEN-2", business="A53", name="COO 1", nominal=230, available=(30.0,), psr="B10"))
            + entsoe.parse_document(gen_doc(mrid="DOC-GEN-3", status="A09", name="CANCELLED UNIT"))
            + entsoe.parse_document(gen_doc(mrid="DOC-GEN-4", name="LATER UNIT", start=NOW + timedelta(days=3), end=NOW + timedelta(days=4)))
            + entsoe.parse_document(link_doc()))
    run = outages.ingest(db, fetch=lambda: (docs, [{"query": "stub", "documents": len(docs)}]))
    assert run.status == "success" and run.points == 5
    s = outages.summary(db, at=NOW)
    be = s["zones"]["BE"]
    assert (be["unavailable_mw"], be["forced_mw"], be["planned_mw"], be["units"]) == (1239, 1039, 200, 2)
    assert be["by_fuel"] == {"nuclear": 1039, "storage_discharge": 200}
    assert [r["asset"] for r in s["ongoing"]] == ["DOEL 4", "COO 1"]  # forced first
    assert [r["asset"] for r in s["upcoming"]] == ["LATER UNIT"]
    assert s["interconnectors"][0]["asset"] == "Nemo Link"
    assert all(r["asset"] != "CANCELLED UNIT" for r in s["ongoing"] + s["upcoming"])
    # An older revision never overwrites a newer one.
    old = entsoe.parse_document(gen_doc(revision=0, available=(900.0,)))
    outages.ingest(db, fetch=lambda: (old, []))
    assert db.get(GridOutage, old[0].key).min_available_mw == 0.0
    db.query(GridOutage).delete()
    db.commit()


def test_not_configured_run_and_api(client, as_user, db, monkeypatch):
    monkeypatch.setattr(outages.get_settings(), "entsoe_api_token", None)
    assert outages.due(db) is False
    r = client.get("/v1/grid/outages", headers=as_user("pieter.claes"))
    assert r.status_code == 200
    body = r.json()
    assert body["configured"] is False and body["available"] is False and body["version"] == "outages-v1"


def test_failed_run_waits_before_the_next_try(db, monkeypatch):
    monkeypatch.setattr(outages.get_settings(), "entsoe_api_token", "SECRET-TOKEN")
    db.query(MarketIngestRun).filter(MarketIngestRun.source == entsoe.SOURCE).delete()
    db.commit()
    assert outages.due(db) is True
    run = outages.ingest(db, fetch=lambda: ([], [{"query": "stub", "error": "HTTP 599"}]))
    assert run.status == "failed" and outages.due(db) is False
    run.started_at = datetime.now(UTC) - outages.RETRY_AFTER - timedelta(minutes=1)
    db.commit()
    assert outages.due(db) is True
    db.delete(run)
    db.commit()


def test_slow_source_goes_round_all_zones(db, monkeypatch):
    monkeypatch.setattr(entsoe, "FETCH_BUDGET", 0.3)
    monkeypatch.setattr(outages.get_settings(), "entsoe_api_token", "SECRET-TOKEN")
    total = {q.label for q in entsoe.queries(NOW, NOW + timedelta(days=30))}
    asked: set[str] = set()
    log = None
    for _ in range(12):
        def slow(q, token):
            asked.add(q.label)
            time.sleep(0.2)
            return [], {"query": q.label, "documents": 0}

        _, log = entsoe.fetch_all(token="SECRET-TOKEN", fetch=slow, previous=log)
        time.sleep(0.2)  # the requests that still run end before the next refresh
        if asked == total:
            break
    assert asked == total

    # A run that did not get to all zones goes on sooner than a complete one.
    run = outages.ingest(db, fetch=lambda: ([], [{"query": "A80:ES", "error": "NotStarted", "not_started": True}, {"query": "A80:BE", "documents": 0}]))
    run.status, run.started_at = "partial", datetime.now(UTC) - outages.CONTINUE_AFTER - timedelta(minutes=1)
    db.commit()
    assert outages.due(db) is True
    run.detail = [{"query": "A80:ES", "documents": 0}]
    db.commit()
    assert outages.due(db) is False
    db.delete(run)
    db.commit()


def test_oversized_queries_are_split_by_period():
    from app.market import entsoe

    calls = []

    def fake(q, token):
        calls.append((q.label, q.params["periodStart"], q.params["periodEnd"]))
        if q.label == "A80:DE" and len([c for c in calls if c[0] == "A80:DE"]) == 1:
            return [], {"query": q.label, "documents": 0, "note": "The number of instances (270) exceeds the allowed maximum (200) for data item X."}
        return [], {"query": q.label, "documents": 3}

    _, log = entsoe.fetch_all(token="t", fetch=fake)
    de = next(e for e in log if e["query"] == "A80:DE")
    assert de["split"] == 2 and de["documents"] == 6 and "note" not in de
    assert len([c for c in calls if c[0] == "A80:DE"]) == 3
