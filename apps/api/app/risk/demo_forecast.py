"""7-day demonstration forecast near the Brussels and Berlin offices (``demo-forecast-v1``).

Berlin: the police publish every notified assembly and march (Berlin assembly law, notice at least 48 hours before
the call to attend), updated about twice a day. GridEye takes a snapshot every 6 hours and keeps every snapshot, so
its own history builds up. Each row keeps date, time, topic, postcode, place and route: never an organiser's name.
These rows are labelled *confirmed* (official list), which means "notified to the police", not "will happen as stated".

Brussels: no public police list exists (the mayor authorises demonstrations), so the Brussels agenda comes from
public news that announces a protest, strike or march in Brussels with a date in the next 7 days. Those rows keep the
news item's own evidence label (reported or unconfirmed).

Relevance for Elia (0-3, a screening score, not a probability):
    +1 topic touches energy, climate, grid or infrastructure (Klima, Energie, Kohle, Netz, 50Hertz, Elia...)
    +1 near an office: same or neighbouring postcode as 50Hertz HQ, or the European/government quarter in Brussels
    +1 a group or tactic known for blockades or direct action (Ende Gelände, Letzte Generation, Extinction Rebellion,
       Blockade...) or a large national strike/march
Rows at 0 are kept in the count but not listed, so the agenda stays short.
"""

from __future__ import annotations

import hashlib
import html
import re
from datetime import date, timedelta

import httpx
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from ..core.clock import utcnow
from ..core.models import Event, MarketIngestRun
from ..core.settings import get_settings
from .threat_brief import LABELS, OFFICES

VERSION = "demo-forecast-v1"
BERLIN_SOURCE = "berlin-assemblies"
BERLIN_PAGE = "https://www.berlin.de/polizei/service/versammlungsbehoerde/versammlungen-aufzuege/index.php"
#: berlin.de list pages offer a JSON export of the whole table next to the HTML page.
BERLIN_JSON = BERLIN_PAGE + "/index/all.json?q="
BERLIN_TERMS = ("Public list of notified assemblies published by the Berlin police (Versammlungsbehörde) under the Berlin assembly law. "
                "Date, time, topic, postcode, place and route only; organisers are not published and not stored.")
#: Dresden publishes the assemblies notified for the next three months (updated daily by 08:00). Saxony is in the 50Hertz area.
DRESDEN_SOURCE = "dresden-assemblies"
DRESDEN_PAGE = "https://www.dresden.de/de/rathaus/dienstleistungen/versammlungsuebersicht.php"
EVERY = timedelta(hours=6)
RETRY = timedelta(minutes=30)

#: Postcodes of and around 50Hertz HQ (Heidestrasse 2, 10557) and the government quarter.
BERLIN_NEAR_OFFICE = {"10557": "same postcode as 50Hertz HQ", "10559": "next to 50Hertz HQ (Moabit)", "10115": "next to 50Hertz HQ (Mitte north)",
                      "10117": "government quarter, 2-3 km from 50Hertz HQ", "10555": "Tiergarten/Hansaviertel, near 50Hertz HQ"}
BRUSSELS_NEAR_OFFICE = re.compile(r"schuman|luxemb(o|ou)rg|european quarter|quartier europ[ée]en|europese wijk|bd de l.empereur|keizerslaan|"
                                  r"mont des arts|kunstberg|gare centrale|centraal station|central station|place de l.albertine|albertina", re.I)

ENERGY = re.compile(r"klima|climat|climate|energie|energy|[ée]nergie|strom|stroom|[ée]lectricit|electricit|kohle|coal|charbon|steenkool|atom|nuclear|"
                    r"nucl[ée]aire|kernenergie|\bnetz|grid|\br[ée]seau|\bgas\b|\blng\b|wind|solar|photovolt|50hertz|vattenfall|\belia\b|engie|"
                    r"rechenzentr|data ?cent|ventilus|hochspannung|hoogspanning|pipeline|fossil|fossiel|fossile", re.I)
DISRUPTIVE = re.compile(r"ende gel[äa]nde|letzte generation|extinction rebellion|\bxr\b|code rouge|antifa|blockade|blokkade|blocage|besetz|bezetting|"
                        r"occupation|direct action|action directe|sabot|generalstreik|general strike|grève générale|algemene staking|"
                        r"nationale (betoging|staking)|manifestation nationale|national (demonstration|strike|march)", re.I)
PROTEST = re.compile(r"\bprotest|demonstrat|\bbetoging|manifestation|\bmanif\b|\bstrike\b|\bstaking|\bgr[èe]ve|\bmarch\b|\bmars\b|kundgebung|\bdemo\b|"
                     r"blockade|blokkade|rally|optocht|cort[èe]ge", re.I)
BRUSSELS = re.compile(r"brussels|bruxelles|brussel\b", re.I)

MONTHS = {}
for i, names in enumerate([("january", "januari", "janvier", "januar", "jan"), ("february", "februari", "février", "fevrier", "februar", "feb"),
                           ("march", "maart", "mars", "märz", "maerz", "mar"), ("april", "avril", "apr"), ("may", "mei", "mai"),
                           ("june", "juni", "juin", "jun"), ("july", "juli", "juillet", "jul"), ("august", "augustus", "août", "aout", "aug"),
                           ("september", "septembre", "sept", "sep"), ("october", "oktober", "octobre", "oct", "okt"),
                           ("november", "novembre", "nov"), ("december", "décembre", "decembre", "dezember", "dec", "dez")], 1):
    for n in names:
        MONTHS[n] = i
_DAY_MONTH = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th|er|e)?\.?\s+(" + "|".join(sorted(map(re.escape, MONTHS), key=len, reverse=True)) + r")\b\.?", re.I)
_MONTH_DAY = re.compile(r"\b(" + "|".join(sorted(map(re.escape, MONTHS), key=len, reverse=True)) + r")\.?\s+(\d{1,2})(?:st|nd|rd|th)?\b", re.I)
_DOTTED = re.compile(r"\b(\d{1,2})\.(\d{1,2})\.(\d{2,4})?")


def dates_in(text: str, today: date) -> list[date]:
    """Calendar dates written in the text (EN/NL/FR/DE), resolved to the next occurrence from ``today``."""
    out = set()

    def add(d: int, m: int, y: int | None = None) -> None:
        for year in ([y] if y else [today.year, today.year + 1]):
            try:
                v = date(year, m, d)
            except ValueError:
                continue
            if y or v >= today - timedelta(days=1):
                out.add(v)
                break

    for m in _DAY_MONTH.finditer(text):
        add(int(m.group(1)), MONTHS[m.group(2).lower().rstrip(".")])
    for m in _MONTH_DAY.finditer(text):
        add(int(m.group(2)), MONTHS[m.group(1).lower().rstrip(".")])
    for m in _DOTTED.finditer(text):
        y = int(m.group(3)) if m.group(3) else None
        if y is not None and y < 100:
            y += 2000
        if 1 <= int(m.group(2)) <= 12:
            add(int(m.group(1)), int(m.group(2)), y)
    return sorted(out)


def relevance(topic: str, near: str | None, extra: str = "") -> tuple[int, list[str]]:
    text = f"{topic} {extra}"
    why, n = [], 0
    if m := ENERGY.search(text):
        n += 1
        why.append(f"energy/climate topic ('{m.group(0).lower()}')")
    if near:
        n += 1
        why.append(near)
    if m := DISRUPTIVE.search(text):
        n += 1
        why.append(f"blockade/direct-action or national action ('{m.group(0).lower()}')")
    return min(n, 3), why


# ----------------------------------------------------------------------------------------------- Berlin


def _clean(s) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", str(s or "")))).strip()


def _pick(row: dict, *keys: str) -> str:
    """Value of the first matching column: exact name first, then a name that starts with the key (never a substring
    anywhere, so 'date' does not pick 'last_update')."""
    low = {str(k).lower().strip(): v for k, v in row.items()}
    for k in keys:
        if k in low:
            return _clean(low[k])
    for k in keys:
        for name, v in low.items():
            if name.startswith(k):
                return _clean(v)
    return ""


def _parse_day(s: str) -> date | None:
    m = re.search(r"(\d{1,2})\.(\d{1,2})\.(\d{4})", s) or None
    if m:
        return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", s)
    return date(int(m.group(1)), int(m.group(2)), int(m.group(3))) if m else None


def berlin_rows(raw: list[dict]) -> list[dict]:
    """Rows of the police list -> compact, organiser-free records. The first row also keeps the list's column names
    (``_columns``) so a layout change can be seen in the stored snapshot."""
    out = []
    for r in raw:
        day = _parse_day(_pick(r, "datum", "date", "tag"))
        if not day:
            continue
        topic = _pick(r, "thema", "topic")
        plz = _pick(r, "plz", "postleitzahl")[:5]
        place = _pick(r, "versammlungsort", "strasse_nr", "strasse", "ort", "place")
        route = _pick(r, "aufzugsstrecke", "strecke", "route")
        key = hashlib.sha1(f"{day}|{topic}|{plz}|{place}".encode()).hexdigest()[:16]
        out.append({"id": key, "date": day.isoformat(), "from": _pick(r, "von", "beginn", "start")[:5], "to": _pick(r, "bis", "ende", "end")[:5],
                    "topic": topic[:400], "postcode": plz, "place": place[:300], "route": route[:600]})
    if out and raw:
        out[0]["_columns"] = sorted(str(k) for k in raw[0])[:20]
    return out


def _html_rows(text: str) -> list[dict]:
    """Fallback: the HTML table (Datum, Von, Bis, Thema, PLZ, Versammlungsort, Aufzugsstrecke)."""
    table = re.search(r"<table.*?</table>", text, re.S | re.I)
    if not table:
        return []
    heads = [_clean(h).lower() for h in re.findall(r"<th[^>]*>(.*?)</th>", table.group(0), re.S | re.I)]
    trs = re.findall(r"<tr[^>]*>(.*?)</tr>", table.group(0), re.S | re.I)
    if not heads and trs:  # header row written with <td> (Dresden)
        heads = [_clean(c).lower() for c in re.findall(r"<td[^>]*>(.*?)</td>", trs[0], re.S | re.I)]
        trs = trs[1:]
    rows = []
    for tr in trs:
        cells = re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S | re.I)
        if cells and len(cells) == len(heads):
            rows.append(dict(zip(heads, cells, strict=True)))
    return rows


def fetch_berlin(timeout: float = 20) -> list[dict]:
    s = get_settings()
    with httpx.Client(timeout=timeout, headers={"User-Agent": s.ingestion_user_agent}, follow_redirects=True) as c:
        r = c.get(BERLIN_JSON)
        if r.status_code == 200 and "json" in r.headers.get("content-type", ""):
            body = r.json()
            raw = body.get("index", body.get("results", body)) if isinstance(body, dict) else body
            if isinstance(raw, list) and raw:
                return berlin_rows(raw)
        r = c.get(BERLIN_PAGE)
        r.raise_for_status()
        rows = berlin_rows(_html_rows(r.text))
        if not rows:
            raise ValueError("No assemblies recognised on the police page (layout may have changed)")
        return rows


def fetch_dresden(timeout: float = 20) -> list[dict]:
    """Dresden's public assembly overview (HTML). Same compact, organiser-free records as Berlin; if the layout is not recognised the
    error names the columns found, so the parser can be fixed from the stored run."""
    s = get_settings()
    with httpx.Client(timeout=timeout, headers={"User-Agent": s.ingestion_user_agent}, follow_redirects=True) as c:
        r = c.get(DRESDEN_PAGE)
        r.raise_for_status()
    raw = _html_rows(r.text)
    rows = berlin_rows(raw)
    if not rows:
        heads = [_clean(h)[:40] for h in re.findall(r"<th[^>]*>(.*?)</th>", r.text, re.S | re.I)][:15]
        tables = len(re.findall(r"<table", r.text, re.I))
        t = re.search(r"<table.*?</table>", r.text, re.S | re.I)
        first = [_clean(c)[:40] for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", t.group(0) if t else "", re.S | re.I)][:12]
        raise ValueError(f"No assemblies recognised on the Dresden page: {tables} table(s), headers {heads}, {len(raw)} raw row(s), "
                         f"first cells {first}, raw keys {sorted(raw[0])[:10] if raw else []}")
    return rows


def berlin_due(db: Session, source: str = BERLIN_SOURCE) -> bool:
    last = db.scalars(select(MarketIngestRun).where(MarketIngestRun.source == source).order_by(desc(MarketIngestRun.id)).limit(1)).first()
    if not last or not last.started_at:
        return True
    return utcnow() - last.started_at >= (EVERY if last.status == "success" else RETRY) - timedelta(minutes=5)


def refresh_berlin(db: Session, fetcher=fetch_berlin, source: str = BERLIN_SOURCE) -> MarketIngestRun:
    """Take a snapshot of an official assembly list. Every snapshot is kept; a failure keeps the previous one in use."""
    run = MarketIngestRun(source=source)
    db.add(run)
    db.flush()
    try:
        rows = fetcher()
        run.detail, run.points, run.status = rows, len(rows), "success"
    except Exception as e:  # recorded, never fatal
        run.status, run.error, run.detail = "failed", f"{type(e).__name__}: {e}"[:500], []
    run.finished_at = utcnow()
    db.commit()
    return run


def refresh_dresden(db: Session, fetcher=fetch_dresden) -> MarketIngestRun:
    return refresh_berlin(db, fetcher, DRESDEN_SOURCE)


def dresden_due(db: Session) -> bool:
    return berlin_due(db, DRESDEN_SOURCE)


def _berlin_snapshot(db: Session, source: str = BERLIN_SOURCE) -> MarketIngestRun | None:
    return db.scalars(select(MarketIngestRun).where(MarketIngestRun.source == source, MarketIngestRun.status == "success")
                      .order_by(desc(MarketIngestRun.id)).limit(1)).first()


# ----------------------------------------------------------------------------------------------- Brussels (news)


def brussels_from_news(db: Session, org_id: int, today: date, days: int = 7) -> list[dict]:
    since = utcnow() - timedelta(days=21)
    rows, seen = [], set()
    for e in db.scalars(select(Event).where(Event.org_id == org_id, Event.status != "superseded", Event.data_origin != "synthetic",
                                            Event.first_published_at >= since).order_by(desc(Event.first_published_at)).limit(3000)).unique():
        text = f"{e.title}. {e.summary or ''}"
        if not (PROTEST.search(text) and BRUSSELS.search(text)):
            continue
        for d in dates_in(text, today):
            if today <= d <= today + timedelta(days=days) and (e.id, d) not in seen:
                seen.add((e.id, d))
                near = "European or central quarter, near Elia HQ" if BRUSSELS_NEAR_OFFICE.search(text) else None
                rows.append({"id": f"ev{e.id}-{d.isoformat()}", "date": d.isoformat(), "from": "", "to": "", "topic": e.title[:400], "postcode": "",
                             "place": "Brussels", "route": "", "event_id": e.id, "label": LABELS.get(e.status, "unconfirmed"),
                             "source": "news announcement", "near": near})
    return rows


# ----------------------------------------------------------------------------------------------- forecast


def forecast(db: Session, org_id: int, days: int = 7, today: date | None = None) -> dict:
    today = today or utcnow().date()
    end = today + timedelta(days=days)
    snap = _berlin_snapshot(db)
    berlin_all = [r for r in (snap.detail if snap else []) if today.isoformat() <= r["date"] <= end.isoformat()]
    agenda = []
    for r in berlin_all:
        near = BERLIN_NEAR_OFFICE.get(r.get("postcode") or "")
        score, why = relevance(r["topic"], near, f"{r.get('place', '')} {r.get('route', '')}")
        agenda.append(r | {"city": "Berlin", "office": "50Hertz HQ, Berlin", "label": "confirmed", "source": "Berlin police assembly list",
                           "source_url": BERLIN_PAGE, "relevance": score, "why": why})
    dsnap = _berlin_snapshot(db, DRESDEN_SOURCE)
    dresden_all = [r for r in (dsnap.detail if dsnap else []) if today.isoformat() <= r["date"] <= end.isoformat()]
    for r in dresden_all:
        score, why = relevance(r["topic"], None, f"{r.get('place', '')} {r.get('route', '')}")
        agenda.append(r | {"city": "Dresden", "office": "50Hertz area (Saxony)", "label": "confirmed", "source": "Dresden assembly overview",
                           "source_url": DRESDEN_PAGE, "relevance": score, "why": why})
    for r in brussels_from_news(db, org_id, today, days):
        score, why = relevance(r["topic"], r.pop("near"))
        agenda.append(r | {"city": "Brussels", "office": "Elia HQ, Brussels", "source_url": None, "relevance": score, "why": why})
    shown = [a for a in agenda if a["relevance"] > 0]
    shown.sort(key=lambda a: (a["date"], -a["relevance"], a.get("from") or ""))
    per_day = []
    for i in range(days + 1):
        d = (today + timedelta(days=i)).isoformat()
        rows = [a for a in agenda if a["date"] == d]
        per_day.append({"date": d, "berlin": sum(1 for a in rows if a["city"] == "Berlin"), "brussels": sum(1 for a in rows if a["city"] == "Brussels"),
                        "dresden": sum(1 for a in rows if a["city"] == "Dresden"),
                        "relevant": sum(1 for a in rows if a["relevance"] > 0), "max_relevance": max((a["relevance"] for a in rows), default=0)})
    return {
        "version": VERSION, "generated_at": utcnow().isoformat(), "from": today.isoformat(), "to": end.isoformat(), "offices": OFFICES,
        "agenda": shown[:80], "per_day": per_day,
        "counts": {"berlin_notified": len(berlin_all), "dresden_notified": len(dresden_all), "brussels_announced": sum(1 for a in agenda if a["city"] == "Brussels"), "relevant": len(shown)},
        "sources": {
            "berlin": {"label": "Berlin police assembly list", "url": BERLIN_PAGE, "terms": BERLIN_TERMS,
                       "snapshot_at": snap.finished_at.isoformat() if snap and snap.finished_at else None,
                       "snapshots_kept": db.scalar(select(func.count()).select_from(MarketIngestRun)
                                                   .where(MarketIngestRun.source == BERLIN_SOURCE, MarketIngestRun.status == "success")) or 0,
                       "note": None if snap else "No snapshot yet: the list is read every 6 hours by the refresh."},
            "dresden": {"label": "Dresden assembly overview (50Hertz area)", "url": DRESDEN_PAGE,
                        "snapshot_at": dsnap.finished_at.isoformat() if dsnap and dsnap.finished_at else None,
                        "note": None if dsnap else "No snapshot yet: read every 6 hours by the refresh (layout checked on the first live read)."},
            "brussels": {"label": "News announcements (no public police list exists for Brussels)",
                         "note": "Protests, strikes or marches in Brussels announced in public news with a date in the window; each keeps its evidence label."},
        },
        "definition": "Relevance 0-3 is a screening score, not a probability: +1 energy or climate topic, +1 near an office (postcode or quarter), "
                      "+1 blockade/direct-action group or national action. Only rows above 0 are listed. Berlin rows are notified to the police "
                      "(label confirmed = officially notified, not a promise it happens as stated).",
        "privacy": "Date, time, topic and place only. Organisers and participants are never stored.",
    }


__all__ = ["VERSION", "forecast", "refresh_berlin", "berlin_due", "refresh_dresden", "dresden_due", "dates_in", "relevance", "berlin_rows"]
