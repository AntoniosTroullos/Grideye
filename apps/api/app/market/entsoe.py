"""Planned and forced outages from the ENTSO-E Transparency Platform (REST API, free token).

Three document types are read:

* ``A80`` unavailability of generation units and ``A77`` of production units, per bidding zone;
* ``A78`` unavailability of transmission infrastructure (interconnectors), per pair of control areas.

Belgium, the Netherlands, France and Germany have all three. The other bidding zones of Europe have ``A80`` for the next two days
only (outages-europe-v1): that is what the map shows, and it keeps the daily run inside the time limit of the function.

The token is read from ``ENTSOE_API_TOKEN`` and never stored or logged. Without it nothing is
fetched and the API says outages are not configured, so no outage is ever invented.

Each document's ``businessType`` says whether an outage is planned (``A53`` planned maintenance)
or forced (``A54`` unplanned). Revisions replace earlier ones; cancelled or withdrawn documents
are kept but hidden. Available capacity comes as a curve of blocks (``Available_Period``); the
unavailable MW at a moment is the unit's nominal power minus the block that covers it.
"""

from __future__ import annotations

import io
import re
import time
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

import httpx

from ..core.pool import NotStarted, gather
from ..core.settings import get_settings

URL = "https://web-api.tp.entsoe.eu/api"
#: Seconds for all queries of one refresh (the function stops at 60 s); a query without an answer is an error in the log.
FETCH_BUDGET = 25.0
SOURCE = "entsoe-outages"
ATTRIBUTION = "ENTSO-E Transparency Platform (transparency.entsoe.eu)"
LICENSE_NOTE = "ENTSO-E Transparency Platform data, reused under its Terms and Conditions (attribution to ENTSO-E required)"

#: Bidding zones for generation outages (A77/A80). GB left the platform in 2021.
BIDDING_ZONES = {"BE": "10YBE----------2", "NL": "10YNL----------L", "FR": "10YFR-RTE------C", "DE": "10Y1001A1001A82H"}
#: The other bidding zones of Europe: (country, EIC). Great Britain left the platform in 2021. Norway, Sweden, Denmark and Italy
#: have several zones. An outage keeps the country, not the zone. EIC codes from the ENTSO-E area list (as in entsoe-py).
EUROPE_ZONES = [
    ("AT", "10YAT-APG------L"), ("CH", "10YCH-SWISSGRIDZ"), ("CZ", "10YCZ-CEPS-----N"), ("PL", "10YPL-AREA-----S"), ("SK", "10YSK-SEPS-----K"),
    ("HU", "10YHU-MAVIR----U"), ("SI", "10YSI-ELES-----O"), ("HR", "10YHR-HEP------M"), ("BA", "10YBA-JPCC-----D"), ("RS", "10YCS-SERBIATSOV"),
    ("ME", "10YCS-CG-TSO---S"), ("MK", "10YMK-MEPSO----8"), ("AL", "10YAL-KESH-----5"), ("XK", "10Y1001C--00100H"), ("BG", "10YCA-BULGARIA-R"),
    ("RO", "10YRO-TEL------P"), ("GR", "10YGR-HTSO-----Y"), ("CY", "10YCY-1001A0003J"), ("MD", "10Y1001A1001A990"), ("UA", "10Y1001C--00003F"),
    ("ES", "10YES-REE------0"), ("PT", "10YPT-REN------W"), ("IE", "10Y1001A1001A59C"),
    ("EE", "10Y1001A1001A39I"), ("LV", "10YLV-1001A00074"), ("LT", "10YLT-1001A0008Q"), ("FI", "10YFI-1--------U"),
    ("DK", "10YDK-1--------W"), ("DK", "10YDK-2--------M"),
    ("SE", "10Y1001A1001A44P"), ("SE", "10Y1001A1001A45N"), ("SE", "10Y1001A1001A46L"), ("SE", "10Y1001A1001A47J"),
    ("NO", "10YNO-1--------2"), ("NO", "10YNO-2--------T"), ("NO", "10YNO-3--------J"), ("NO", "10YNO-4--------9"), ("NO", "10Y1001A1001A48H"),
    ("IT", "10Y1001A1001A73I"), ("IT", "10Y1001A1001A70O"), ("IT", "10Y1001A1001A71M"), ("IT", "10Y1001A1001A788"), ("IT", "10Y1001C--00096J"),
    ("IT", "10Y1001A1001A75E"), ("IT", "10Y1001A1001A74G"),
]
#: Control areas for transmission outages (A78) on Belgium's borders.
CONTROL_AREAS = {"BE": "10YBE----------2", "NL": "10YNL----------L", "FR": "10YFR-RTE------C", "DE": "10YDE-RWENET---I", "GB": "10YGB----------A"}
EIC_TO_ZONE = {eic: cc for cc, eic in EUROPE_ZONES} | {v: k for k, v in BIDDING_ZONES.items()} | {v: k for k, v in CONTROL_AREAS.items()}
BE_BORDERS = ["NL", "FR", "DE", "GB"]

BUSINESS = {"A53": "planned", "A54": "forced"}
STATUS = {"A05": "active", "A09": "cancelled", "A13": "withdrawn"}
#: ENTSO-E PSR types -> the fuel groups used on the Live Grid page.
PSR = {
    "B01": ("biomass", "Biomass"), "B02": ("coal", "Lignite"), "B03": ("gas", "Coal-derived gas"), "B04": ("gas", "Fossil gas"),
    "B05": ("coal", "Hard coal"), "B06": ("oil", "Oil"), "B07": ("oil", "Oil shale"), "B08": ("other", "Peat"), "B09": ("geothermal", "Geothermal"),
    "B10": ("storage_discharge", "Hydro pumped storage"), "B11": ("hydro", "Hydro run-of-river"), "B12": ("hydro", "Hydro reservoir"),
    "B13": ("other", "Marine"), "B14": ("nuclear", "Nuclear"), "B15": ("other", "Other renewable"), "B16": ("solar", "Solar"),
    "B17": ("biomass", "Waste"), "B18": ("wind_offshore", "Wind offshore"), "B19": ("wind_onshore", "Wind onshore"), "B20": ("other", "Other"),
    "B21": ("link", "AC link"), "B22": ("link", "DC link"), "B23": ("link", "Substation"), "B24": ("link", "Transformer"), "B25": ("storage_discharge", "Energy storage"),
}
REASONS = {"A95": "Complementary information", "B16": "Tie line capacity", "B18": "Failure", "B19": "Foreseen maintenance", "B20": "Shutdown"}


class NotConfigured(RuntimeError):
    pass


@dataclass
class Outage:
    key: str
    revision: int
    kind: str  # generation | transmission
    document_type: str
    status: str
    outage_type: str  # planned | forced | other
    zone: str | None
    zone_to: str | None  # transmission only: zone is the "from" side, zone_to the "to" side
    asset_name: str
    asset_eic: str | None
    psr_type: str | None
    fuel: str | None
    location: str | None
    nominal_mw: float | None
    start_at: datetime
    end_at: datetime
    periods: list[dict] = field(default_factory=list)  # [{"start", "end", "available_mw"}]
    reason_code: str | None = None
    reason_text: str | None = None

    @property
    def min_available_mw(self) -> float | None:
        vals = [p["available_mw"] for p in self.periods if p["available_mw"] is not None]
        return min(vals) if vals else None


# --- parsing -----------------------------------------------------------------------


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _children(el: ET.Element, name: str) -> list[ET.Element]:
    return [c for c in el if _local(c.tag) == name]


def _text(el: ET.Element | None, name: str) -> str | None:
    if el is None:
        return None
    for c in el:
        if _local(c.tag) == name:
            return (c.text or "").strip() or None
    return None


def _time(value: str | None) -> datetime | None:
    if not value:
        return None
    v = value.strip().replace("Z", "+00:00")
    if re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d\+00:00", v):
        v = v.replace("+00:00", ":00+00:00")
    return datetime.fromisoformat(v).astimezone(UTC)


def _resolution(value: str | None) -> timedelta | None:
    m = re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?)?", value or "")
    if not m or not any(m.groups()):
        return None  # P1M, P1Y: months and years have no fixed length
    d, h, mi = (int(x or 0) for x in m.groups())
    return timedelta(days=d, hours=h, minutes=mi)


def _periods(ts: ET.Element) -> list[dict]:
    """Available-capacity blocks. Each point holds from its position until the next point (curve A03) or the interval end."""
    out: list[dict] = []
    for period in _children(ts, "Available_Period"):
        interval = next(iter(_children(period, "timeInterval")), None)
        start, end = _time(_text(interval, "start")), _time(_text(interval, "end"))
        if not start or not end:
            continue
        res = _resolution(_text(period, "resolution"))
        points = sorted(((int(_text(p, "position") or 1), _text(p, "quantity")) for p in _children(period, "Point")), key=lambda x: x[0])
        for i, (pos, qty) in enumerate(points):
            p_start = start + res * (pos - 1) if res else start
            nxt = points[i + 1][0] if i + 1 < len(points) else None
            p_end = min(end, start + res * (nxt - 1)) if (res and nxt) else end
            if p_start >= end or p_end <= p_start:
                continue
            out.append({"start": p_start.isoformat(), "end": p_end.isoformat(), "available_mw": float(qty) if qty is not None else None})
    return out


def parse_document(xml: bytes | str) -> list[Outage]:
    """One Unavailability_MarketDocument -> one Outage per TimeSeries. Acknowledgements return []."""
    raw = xml.encode() if isinstance(xml, str) else xml
    if b"<!DOCTYPE" in raw[:2000] or b"<!ENTITY" in raw:
        raise ValueError("Refusing XML with a DOCTYPE or entity declarations")
    root = ET.fromstring(raw)
    if _local(root.tag) != "Unavailability_MarketDocument":
        return []
    doc_id = _text(root, "mRID") or ""
    revision = int(_text(root, "revisionNumber") or 1)
    doc_type = _text(root, "type") or ""
    status = STATUS.get(_text(next(iter(_children(root, "docStatus")), None), "value") or "A05", "active")
    reason = next(iter(_children(root, "Reason")), None)
    reason_code, reason_text = _text(reason, "code"), _text(reason, "text")
    out: list[Outage] = []
    for ts in _children(root, "TimeSeries"):
        get = lambda name: _text(ts, name)  # noqa: E731
        start = _time(f"{get('start_DateAndOrTime.date')}T{get('start_DateAndOrTime.time') or '00:00:00Z'}")
        end = _time(f"{get('end_DateAndOrTime.date')}T{get('end_DateAndOrTime.time') or '00:00:00Z'}")
        periods = _periods(ts)
        if periods:
            start = start or _time(periods[0]["start"])
            end = end or _time(periods[-1]["end"])
        if not start or not end:
            continue
        ts_reason = next(iter(_children(ts, "Reason")), None)
        if doc_type == "A78":
            kind = "transmission"
            # Direction of the affected capacity: out_Domain (from) -> in_Domain (to).
            zone, zone_to = EIC_TO_ZONE.get(get("out_Domain.mRID") or ""), EIC_TO_ZONE.get(get("in_Domain.mRID") or "")
            asset = next(iter(_children(ts, "Asset_RegisteredResource")), None)
            name, eic, psr = _text(asset, "name"), _text(asset, "mRID"), _text(asset, "asset_PSRType.psrType")
            location, nominal = _text(asset, "location.name"), None
        else:
            kind = "generation"
            zone, zone_to = EIC_TO_ZONE.get(get("biddingZone_Domain.mRID") or ""), None
            psr = get("production_RegisteredResource.pSRType.psrType")
            name = get("production_RegisteredResource.pSRType.powerSystemResources.name") or get("production_RegisteredResource.name")
            eic = get("production_RegisteredResource.pSRType.powerSystemResources.mRID") or get("production_RegisteredResource.mRID")
            location = get("production_RegisteredResource.location.name")
            nominal_s = get("production_RegisteredResource.pSRType.powerSystemResources.nominalP")
            nominal = float(nominal_s) if nominal_s else None
        out.append(Outage(
            key=f"{doc_id}:{get('mRID') or '1'}", revision=revision, kind=kind, document_type=doc_type, status=status,
            outage_type=BUSINESS.get(get("businessType") or "", "other"), zone=zone, zone_to=zone_to,
            asset_name=name or eic or "Unnamed asset", asset_eic=eic, psr_type=psr, fuel=PSR.get(psr or "", (None,))[0], location=location,
            nominal_mw=nominal, start_at=start, end_at=end, periods=periods,
            reason_code=_text(ts_reason, "code") or reason_code, reason_text=_text(ts_reason, "text") or reason_text,
        ))
    return out


def acknowledgement_reason(xml: bytes) -> str | None:
    """The reason text of an Acknowledgement_MarketDocument (sent for 'no data' and for errors)."""
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return None
    if _local(root.tag) != "Acknowledgement_MarketDocument":
        return None
    return _text(next(iter(_children(root, "Reason")), None), "text") or "acknowledgement without reason"


def parse_payload(content: bytes) -> list[Outage]:
    """A response body: a ZIP of XML documents, a single document, or an acknowledgement."""
    if content[:2] == b"PK":
        out: list[Outage] = []
        with zipfile.ZipFile(io.BytesIO(content)) as z:
            for name in z.namelist():
                if name.lower().endswith(".xml"):
                    out += parse_document(z.read(name))
        return out
    return parse_document(content)


def latest_revisions(outages: list[Outage]) -> list[Outage]:
    best: dict[str, Outage] = {}
    for o in outages:
        if o.key not in best or o.revision >= best[o.key].revision:
            best[o.key] = o
    return list(best.values())


# --- fetching ----------------------------------------------------------------------


@dataclass
class Query:
    label: str
    params: dict


def queries(start: datetime, end: datetime) -> list[Query]:
    period = {"periodStart": f"{start:%Y%m%d%H%M}", "periodEnd": f"{end:%Y%m%d%H%M}"}
    out = [Query(f"{doc}:{zone}", {"documentType": doc, "biddingZone_Domain": eic, **period})
           for zone, eic in BIDDING_ZONES.items() for doc in ("A80", "A77")]
    for nb in BE_BORDERS:
        for a, b in (("BE", nb), (nb, "BE")):
            out.append(Query(f"A78:{a}>{b}", {"documentType": "A78", "In_Domain": CONTROL_AREAS[b], "Out_Domain": CONTROL_AREAS[a], **period}))
    # The map needs the outages of now: a short period keeps the answers of the other zones small.
    near = {**period, "periodEnd": f"{min(end, start + timedelta(days=3)):%Y%m%d%H%M}"}
    out += [Query(f"A80:{cc}:{eic}", {"documentType": "A80", "biddingZone_Domain": eic, **near}) for cc, eic in EUROPE_ZONES]
    return out


def fetch_query(q: Query, token: str, max_pages: int = 2, sleep=time.sleep) -> tuple[list[Outage], dict]:
    """One query, paged by ``offset`` (200 documents per page). Returns outages and a log entry without the token."""
    outages: list[Outage] = []
    entry: dict = {"query": q.label, "documents": 0}
    with httpx.Client(timeout=25, headers={"User-Agent": get_settings().ingestion_user_agent}) as client:
        for page in range(max_pages):
            params = {**q.params, "securityToken": token, **({"offset": page * 200} if page else {})}
            for attempt in range(2):
                r = client.get(URL, params=params)
                if r.status_code == 429 and attempt == 0:
                    sleep(3)
                    continue
                break
            if r.status_code == 401:
                raise PermissionError("ENTSO-E refused the token (HTTP 401). Check ENTSOE_API_TOKEN and that API access was granted.")
            ack = acknowledgement_reason(r.content) if r.content[:2] != b"PK" else None
            if ack is not None:
                if "no matching data" not in ack.lower():
                    entry["note"] = ack[:200]
                break
            r.raise_for_status()
            got = parse_payload(r.content)
            outages += got
            entry["documents"] += len(got)
            if len(got) < 200:
                break
        else:
            entry["note"] = f"stopped after {max_pages} pages"
    return outages, entry


def fetch_all(days_back: int = 1, days_ahead: int = 30, token: str | None = None, fetch=fetch_query,
              previous: list[dict] | None = None) -> tuple[list[Outage], list[dict]]:
    """All queries within ``FETCH_BUDGET``. ``previous`` is the log of the last run: its queries that had no turn go first."""
    token = token or get_settings().entsoe_api_token
    if not token:
        raise NotConfigured("ENTSOE_API_TOKEN is not set")
    now = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    qs = queries(now - timedelta(days=days_back), now + timedelta(days=days_ahead))
    # The log is in the order of the last run, so when ENTSO-E is slow the runs go round all the zones.
    turn = {e["query"]: (not e.get("not_started"), i) for i, e in enumerate(previous or [])}
    qs.sort(key=lambda q: turn.get(q.label, (False, -1)))

    def run(q: Query, depth: int = 0):
        try:
            got, entry = fetch(q, token)
        except PermissionError:
            raise
        except Exception as e:  # one failing query must not lose the others
            return [], {"query": q.label, "error": f"{type(e).__name__}: {e}".replace(token, "***")[:200]}
        if "exceeds the allowed maximum" in str(entry.get("note", "")) and depth < 3:
            # Too many outage documents for one request (busy zones such as DE-LU): split the period in two.
            a = datetime.strptime(q.params["periodStart"], "%Y%m%d%H%M")
            b = datetime.strptime(q.params["periodEnd"], "%Y%m%d%H%M")
            mid = a + (b - a) / 2
            halves = [run(Query(q.label, {**q.params, "periodStart": f"{x:%Y%m%d%H%M}", "periodEnd": f"{y:%Y%m%d%H%M}"}), depth + 1) for x, y in ((a, mid), (mid, b))]
            merged = {"query": q.label, "documents": sum(e.get("documents", 0) for _, e in halves), "split": 2 ** (depth + 1)}
            notes = [e.get("note") or e.get("error") for _, e in halves if e.get("note") or e.get("error")]
            if notes:
                merged["note"] = str(notes[0])[:200]
            return [o for got_, _ in halves for o in got_], merged
        return got, entry

    results = []
    for q, (result, error) in zip(qs, gather(run, qs, workers=12, budget=FETCH_BUDGET), strict=True):
        if isinstance(error, PermissionError):
            raise error
        if error is not None:
            result = ([], {"query": q.label, "error": f"{type(error).__name__}: {error}".replace(token, "***")[:200],
                           **({"not_started": True} if isinstance(error, NotStarted) else {})})
        results.append(result)
    outages = latest_revisions([o for got, _ in results for o in got])
    return outages, [entry for _, entry in results]


def unavailable_at(o, at: datetime) -> float | None:
    """MW unavailable at ``at``: nominal minus the available block covering it (generation only)."""
    nominal = o.nominal_mw
    if nominal is None:
        return None
    for p in o.periods or []:
        if datetime.fromisoformat(p["start"]) <= at < datetime.fromisoformat(p["end"]) and p["available_mw"] is not None:
            return max(0.0, nominal - p["available_mw"])
    return None
