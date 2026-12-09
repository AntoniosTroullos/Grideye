"""Source adapters. Each returns normalised RawItems; nothing here touches the database.

* RssAdapter fetches a permitted public RSS/Atom feed (polite UA, timeouts, retries).
* ReplayAdapter reads recorded/fixture items from ``replay/*.json`` so the demo keeps
  working when a source is unavailable. Replayed items keep ``data_origin='replay'``
  (or ``synthetic`` when the fixture says so) and are labelled in the UI.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import feedparser
import httpx

from ..core.settings import get_settings
from ..intel.text import strip_html

REPLAY_DIR = Path(__file__).parent / "replay"


@dataclass
class RawItem:
    url: str
    title: str
    summary: str = ""
    content: str = ""
    published_at: datetime | None = None
    author: str | None = None
    publisher: str | None = None
    language: str = "en"
    data_origin: str = "live"
    extra: dict = field(default_factory=dict)


class FetchError(Exception):
    pass


MAX_FEED_ITEMS = 50
_DRUPAL_DATE = re.compile(r"(\d{2})/(\d{2})/(\d{4}) - (\d{2}):(\d{2})")


def _parse_time(entry) -> datetime | None:
    for key in ("published_parsed", "updated_parsed"):
        t = entry.get(key)
        if t:
            return datetime(*t[:6], tzinfo=UTC)
    # Some EU agency feeds (e.g. ACER) publish Drupal-style "Wed, 10/21/2026 - 08:50", Brussels local time.
    m = _DRUPAL_DATE.search(entry.get("published") or entry.get("updated") or "")
    if m:
        mo, d, y, hh, mm = map(int, m.groups())
        return datetime(y, mo, d, hh, mm, tzinfo=ZoneInfo("Europe/Brussels")).astimezone(UTC)
    return None


def parse_feed(payload: bytes | str) -> list[RawItem]:
    feed = feedparser.parse(payload)
    if feed.bozo and not feed.entries:
        raise FetchError(f"Unparseable feed: {feed.bozo_exception}")
    items = []
    for e in feed.entries:
        link = e.get("link")
        title = strip_html(e.get("title", ""))
        if not link or not title:
            continue
        content = ""
        if e.get("content"):
            content = strip_html(" ".join(c.get("value", "") for c in e.content))
        summary = strip_html(e.get("summary", ""))
        items.append(RawItem(url=link, title=title, summary=summary[:2000], content=content[:20000] or summary, published_at=_parse_time(e), author=e.get("author")))
    # Some feeds return hundreds of entries; only the newest matter for an hourly refresh.
    return items[:MAX_FEED_ITEMS]


class RssAdapter:
    #: Per-request timeout cap: one unreachable feed must not use up the whole refresh.
    TIMEOUT = 12

    def __init__(self, url: str, attempts: int = 2, backoff: float = 1.5):
        self.url = url
        self.attempts = attempts
        self.backoff = backoff

    def fetch(self, log: list) -> list[RawItem]:
        s = get_settings()
        last: Exception | None = None
        for attempt in range(1, self.attempts + 1):
            try:
                with httpx.Client(timeout=min(s.ingestion_timeout_seconds, self.TIMEOUT), follow_redirects=True, headers={"User-Agent": s.ingestion_user_agent, "Accept": "application/rss+xml, application/atom+xml, application/xml;q=0.9, */*;q=0.5"}) as client:
                    r = client.get(self.url)
                if r.status_code == 429:
                    # Rate-limited: retrying straight away is impolite and wastes the refresh budget.
                    log.append({"attempt": attempt, "error": "HTTP 429 (not retried)"})
                    raise FetchError("HTTP 429 (not retried)")
                if r.status_code in (500, 502, 503, 504):
                    raise FetchError(f"HTTP {r.status_code}")
                if r.status_code >= 400:
                    # Client errors (403/404) will not fix themselves; do not retry.
                    log.append({"attempt": attempt, "error": f"HTTP {r.status_code}"})
                    raise FetchError(f"HTTP {r.status_code} (not retried)")
                items = parse_feed(r.content)
                log.append({"attempt": attempt, "ok": True, "items": len(items)})
                return items
            except FetchError as e:
                last = e
                if "not retried" in str(e):
                    break
                log.append({"attempt": attempt, "error": str(e)})
            except httpx.TimeoutException as e:
                # A host that does not answer once will not answer a second later either.
                last = e
                log.append({"attempt": attempt, "error": f"{type(e).__name__}: {e}"})
                break
            except httpx.HTTPError as e:
                last = e
                log.append({"attempt": attempt, "error": f"{type(e).__name__}: {e}"})
            if attempt < self.attempts:
                time.sleep(self.backoff ** attempt)
        raise FetchError(str(last))


def _replay_time(it: dict) -> datetime | None:
    # Fixtures use offsets relative to replay time so the demo is always "current".
    if "published_offset_hours" in it:
        from datetime import timedelta

        from ..core.clock import utcnow

        return utcnow() - timedelta(hours=float(it["published_offset_hours"]))
    return datetime.fromisoformat(it["published_at"]) if it.get("published_at") else None


class ReplayAdapter:
    """Replays a fixture file. ``stage`` limits which items are released (demo steps)."""

    def __init__(self, fixture: str, max_stage: int | None = None, source_key: str | None = None):
        self.path = REPLAY_DIR / fixture
        self.max_stage = max_stage
        self.source_key = source_key

    def fetch(self, log: list) -> list[RawItem]:
        data = json.loads(self.path.read_text())
        items = []
        for it in data["items"]:
            if self.max_stage is not None and it.get("stage", 1) > self.max_stage:
                continue
            if self.source_key and it.get("source_key") not in (None, self.source_key):
                continue
            items.append(
                RawItem(
                    url=it["url"],
                    title=it["title"],
                    summary=it.get("summary", ""),
                    content=it.get("content", it.get("summary", "")),
                    published_at=_replay_time(it),
                    author=it.get("author"),
                    publisher=it.get("publisher"),
                    data_origin=data.get("data_origin", "replay"),
                    extra={"stage": it.get("stage", 1), "source_key": it.get("source_key")},
                )
            )
        log.append({"replay": self.path.name, "items": len(items)})
        return items


GDELT_DOC_API = "https://api.gdeltproject.org/api/v2/doc/doc"


#: Languages kept from GDELT: English plus Belgium's and Germany's languages (risk-taxonomy-v1 reads NL, FR and DE).
GDELT_LANGS = {"english": "en", "en": "en", "dutch": "nl", "french": "fr", "german": "de"}


def parse_gdelt(payload: dict) -> list[RawItem]:
    """GDELT DOC 2.0 ``artlist`` JSON -> RawItems. GDELT gives headlines, not article bodies,
    so classification works on the title; each article keeps its own domain as publisher so
    independent outlets count separately and syndicated copies are still caught by MinHash."""
    items = []
    for a in payload.get("articles") or []:
        url, title = a.get("url"), strip_html(a.get("title") or "").strip()
        if not url or not title:
            continue
        lang = GDELT_LANGS.get((a.get("language") or "English").lower())
        if lang is None:
            continue
        published = None
        seen = a.get("seendate")
        if seen:
            try:
                published = datetime.strptime(seen, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
            except ValueError:
                published = None
        items.append(RawItem(url=url, title=title, summary=title, content=title, published_at=published, publisher=a.get("domain") or None, language=lang,
                             extra={"gdelt_country": a.get("sourcecountry"), "via": "GDELT"}))
    return items


class GdeltAdapter:
    """Queries the GDELT DOC 2.0 API (free, attribution to the GDELT Project). ``url`` holds the query string."""

    #: Each query runs every few hours at best (one GDELT call per refresh, rotating), so look back 3 days; URLs already
    #: stored are skipped by the pipeline, so the overlap costs nothing.
    #: Articles per query; the GitHub Actions job lowers it to keep its runs short.
    MAX_RECORDS = 75

    def __init__(self, query: str, timespan: str = "3d", max_records: int | None = None):
        self.query, self.timespan, self.max_records = query, timespan, max_records or self.MAX_RECORDS

    #: GDELT asks for at most one request every 5 seconds; consecutive sources wait their turn.
    MIN_GAP = 5.5
    _last_call = 0.0
    #: Extra tries after an HTTP 429, with a growing wait (seconds). Off on Vercel (one call per refresh);
    #: the GitHub Actions job (gdelt_job.py) turns it on.
    RETRY_WAITS: tuple[float, ...] = ()

    def fetch(self, log: list) -> list[RawItem]:
        wait = GdeltAdapter._last_call + self.MIN_GAP - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        GdeltAdapter._last_call = time.monotonic()
        s = get_settings()
        params = {"query": self.query, "mode": "artlist", "format": "json", "maxrecords": str(self.max_records), "timespan": self.timespan, "sort": "datedesc"}
        try:
            with httpx.Client(timeout=s.ingestion_timeout_seconds, headers={"User-Agent": s.ingestion_user_agent}) as client:
                r = client.get(GDELT_DOC_API, params=params)
                for pause in self.RETRY_WAITS:
                    if r.status_code != 429:
                        break
                    time.sleep(pause)
                    r = client.get(GDELT_DOC_API, params=params)
                GdeltAdapter._last_call = time.monotonic()
        except httpx.HTTPError as e:
            raise FetchError(f"{type(e).__name__}: {e}") from e
        if r.status_code == 429:
            raise FetchError("HTTP 429 (GDELT rate limit; this query waits for its next slot)")
        if r.status_code >= 400:
            raise FetchError(f"HTTP {r.status_code}")
        try:
            payload = r.json()
        except ValueError as e:
            # GDELT answers malformed queries with a plain-text message.
            raise FetchError(f"Not JSON: {r.text[:200]}") from e
        items = parse_gdelt(payload)
        log.append({"ok": True, "items": len(items)})
        return items


# --- Official newsrooms without a feed: headline lists from the press page itself ---

_DATE_PATTERNS = (
    (re.compile(r"(20\d{2})(\d{2})(\d{2})[_-]"), lambda m: (int(m[1]), int(m[2]), int(m[3]))),  # 20250326_pressrelease
    (re.compile(r"(\d{1,2})[./](\d{1,2})[./](20\d{2})"), lambda m: (int(m[3]), int(m[2]), int(m[1]))),  # 26.03.2025 / 26/03/2025
    (re.compile(r"(20\d{2})-(\d{2})-(\d{2})"), lambda m: (int(m[1]), int(m[2]), int(m[3]))),
)
_MONTHS = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"], 1)}
_MONTHS |= {m[:3]: i for m, i in list(_MONTHS.items())} | {"sept": 9}
_TEXT_DATE = re.compile(r"(\d{1,2})\s+(" + "|".join(sorted(_MONTHS, key=len, reverse=True)) + r")\.?\s+(20\d{2})", re.I)


def _guess_date(*texts: str) -> datetime | None:
    for t in texts:
        for rx, parts in _DATE_PATTERNS:
            m = rx.search(t)
            if m:
                try:
                    return datetime(*parts(m), tzinfo=UTC)
                except ValueError:
                    continue
        m = _TEXT_DATE.search(t)
        if m:
            try:
                return datetime(int(m[3]), _MONTHS[m[2].lower()], int(m[1]), tzinfo=UTC)
            except ValueError:
                continue
    return None


#: Path words that mark an item page on a newsroom (EN, NL, FR, DE). Items below the listing path always count.
PRESS_PATH_WORDS = ("press", "news", "pers", "presse", "media", "nieuws", "actualite", "publication", "publicatie")


def parse_press_page(html: str, page_url: str, max_items: int = 30) -> list[RawItem]:
    """Headline links on a press-release listing page: same site, deeper than the listing, readable text."""
    from html.parser import HTMLParser
    from urllib.parse import urljoin, urlparse

    class Links(HTMLParser):
        def __init__(self):
            super().__init__()
            self.stack: list[dict] = []
            self.links: list[tuple[str, str, str]] = []  # href, text, surrounding text
            self.recent = ""

        def handle_starttag(self, tag, attrs):
            if tag == "a":
                self.stack.append({"href": dict(attrs).get("href") or "", "text": ""})

        def handle_endtag(self, tag):
            if tag == "a" and self.stack:
                a = self.stack.pop()
                self.links.append((a["href"], " ".join(a["text"].split()), self.recent[-120:]))

        def handle_data(self, data):
            if self.stack:
                self.stack[-1]["text"] += " " + data
            self.recent = (self.recent + " " + data)[-300:]

    p = Links()
    p.feed(html)
    base = urlparse(page_url)
    listing = base.path.rstrip("/")
    out: list[RawItem] = []
    seen: set[str] = set()
    for href, text, around in p.links:
        url = urljoin(page_url, href)
        u = urlparse(url)
        if u.netloc.removeprefix("www.") != base.netloc.removeprefix("www.") or url in seen or not (25 <= len(text) <= 220):
            continue
        path = u.path.lower()
        under_listing = bool(listing) and path.startswith(listing.lower() + "/") and "/page/" not in path
        if u.path.rstrip("/") == listing or "/page/" in path or not (under_listing or any(k in path for k in PRESS_PATH_WORDS) or path.endswith(".pdf")):
            continue
        seen.add(url)
        from ..intel.quality import clean_title

        title, _ = clean_title(strip_html(text))
        out.append(RawItem(url=url, title=title, summary=strip_html(text), content=strip_html(text), published_at=_guess_date(url, text, around)))
        if len(out) >= max_items:
            break
    return out


class PressPageAdapter:
    """Reads an official newsroom's listing page when it publishes no feed. Honours robots.txt."""

    #: Default per-request timeout; slow newsrooms get a longer one per source (``SLOW_PAGES``).
    TIMEOUT = 12
    #: Newsrooms that answer slowly (seen timing out at 12 s on 2026-12-05).
    SLOW_PAGES = {"www.vreg.be": 25}

    def __init__(self, url: str):
        self.url = url

    def fetch(self, log: list) -> list[RawItem]:
        from urllib.parse import urlparse
        from urllib.robotparser import RobotFileParser

        s = get_settings()
        u = urlparse(self.url)
        timeout = self.SLOW_PAGES.get(u.netloc) or min(s.ingestion_timeout_seconds, self.TIMEOUT)
        with httpx.Client(timeout=timeout, follow_redirects=True, headers={"User-Agent": s.ingestion_user_agent}) as client:
            robots = client.get(f"{u.scheme}://{u.netloc}/robots.txt")
            if robots.status_code == 200:
                rp = RobotFileParser()
                rp.parse(robots.text.splitlines())
                if not rp.can_fetch(s.ingestion_user_agent, self.url):
                    log.append({"error": "robots.txt disallows this page"})
                    raise FetchError("robots.txt disallows this page (not retried)")
            r = client.get(self.url)
        if r.status_code >= 400:
            raise FetchError(f"HTTP {r.status_code}")
        items = parse_press_page(r.text, str(r.url))
        log.append({"ok": True, "items": len(items)})
        if not items:
            raise FetchError("No headlines recognised on the page (layout may have changed)")
        return items


# --- EU public procurement: TED Search API (v3) ---

TED_SEARCH = "https://api.ted.europa.eu/v3/notices/search"
TED_FIELDS = ["publication-number", "notice-title", "buyer-name", "organisation-country-buyer", "publication-date", "notice-type", "classification-cpv", "links"]
_TED_LANGS = ("eng", "fra", "nld", "deu")


def _ted_text(v) -> str:
    """TED returns multilingual fields as {"eng": "..."} or {"eng": ["..."]}, plain fields as lists."""
    if isinstance(v, dict):
        for lang in (*_TED_LANGS, *v.keys()):
            if lang in v:
                return _ted_text(v[lang])
        return ""
    if isinstance(v, list):
        return "; ".join(dict.fromkeys(_ted_text(x) for x in v if x))
    return str(v or "")


def parse_ted(payload: dict) -> list[RawItem]:
    items = []
    for n in payload.get("notices") or []:
        pub = _ted_text(n.get("publication-number"))
        title = _ted_text(n.get("notice-title"))
        if not pub or not title:
            continue
        buyer, country = _ted_text(n.get("buyer-name")), _ted_text(n.get("organisation-country-buyer"))
        ntype = _ted_text(n.get("notice-type")).replace("-", " ")
        date = _ted_text(n.get("publication-date"))[:10]
        published = None
        try:
            published = datetime.fromisoformat(date).replace(tzinfo=UTC) if date else None
        except ValueError:
            pass
        kind = "Contract award" if "can" in ntype.lower() or "award" in ntype.lower() else "Tender"
        summary = f"{kind} notice ({ntype}) published on TED by {buyer or 'a contracting authority'} ({country}). CPV: {_ted_text(n.get('classification-cpv'))[:120]}."
        items.append(RawItem(url=f"https://ted.europa.eu/en/notice/-/detail/{pub}", title=f"{kind}: {title}"[:400], summary=summary, published_at=published,
                             publisher=buyer or "TED (EU Tenders Electronic Daily)", extra={"via": "TED", "publication_number": pub, "notice_type": ntype}))
    return items


class TedAdapter:
    """Recent TED notices matching an expert-search query (``url`` holds the query). Public API, no key."""

    def __init__(self, query: str, limit: int = 50):
        self.query, self.limit = query, limit

    def fetch(self, log: list) -> list[RawItem]:
        s = get_settings()
        since = (datetime.now(UTC) - timedelta(days=21)).strftime("%Y%m%d")
        body = {"query": f"({self.query}) AND publication-date>={since} SORT BY publication-date DESC", "fields": TED_FIELDS, "limit": self.limit, "page": 1}
        try:
            with httpx.Client(timeout=s.ingestion_timeout_seconds, headers={"User-Agent": s.ingestion_user_agent}) as client:
                r = client.post(TED_SEARCH, json=body)
        except httpx.HTTPError as e:
            raise FetchError(f"{type(e).__name__}: {e}") from e
        if r.status_code >= 400:
            raise FetchError(f"HTTP {r.status_code}: {r.text[:200]}")
        items = parse_ted(r.json())
        log.append({"ok": True, "items": len(items)})
        return items


# --- Social listening: communities and institutions, never individuals ---

REDDIT_TOKEN = "https://www.reddit.com/api/v1/access_token"
REDDIT_API = "https://oauth.reddit.com"
X_SEARCH = "https://api.x.com/2/tweets/search/recent"


def parse_reddit(payload: dict) -> list[RawItem]:
    """Reddit listing JSON -> RawItems. Only the community (r/<name>) is kept as publisher; user names are never stored."""
    items = []
    for child in (payload.get("data") or {}).get("children") or []:
        d = child.get("data") or {}
        title, link = strip_html(d.get("title") or "").strip(), d.get("permalink")
        if not title or not link or d.get("over_18"):
            continue
        created = d.get("created_utc")
        items.append(RawItem(url=f"https://www.reddit.com{link}", title=title, summary=strip_html(d.get("selftext") or "")[:600], content=title,
                             published_at=datetime.fromtimestamp(created, UTC) if created else None, author=None, publisher=f"r/{d.get('subreddit') or 'unknown'}",
                             language="en", extra={"via": "Reddit", "community": d.get("subreddit"), "score": d.get("score"), "comments": d.get("num_comments")}))
    return items


class RedditAdapter:
    """Reddit's official Data API (application-only OAuth). ``url`` = ``<sub+sub+...>|<search query>``.

    Without REDDIT_CLIENT_ID / REDDIT_CLIENT_SECRET it returns nothing and says it is not connected.
    """

    def __init__(self, spec: str, limit: int = 50):
        subs, _, query = (spec or "").partition("|")
        self.subs, self.query, self.limit = subs.strip(), query.strip(), limit

    def fetch(self, log: list) -> list[RawItem]:
        s = get_settings()
        if not (s.reddit_client_id and s.reddit_client_secret):
            log.append({"ok": True, "items": 0, "note": "Not connected: set REDDIT_CLIENT_ID and REDDIT_CLIENT_SECRET (free Reddit script app)."})
            return []
        headers = {"User-Agent": s.ingestion_user_agent}
        try:
            with httpx.Client(timeout=s.ingestion_timeout_seconds, headers=headers) as client:
                t = client.post(REDDIT_TOKEN, data={"grant_type": "client_credentials"}, auth=(s.reddit_client_id, s.reddit_client_secret))
                if t.status_code >= 400:
                    raise FetchError(f"Reddit token: HTTP {t.status_code}")
                token = t.json().get("access_token")
                r = client.get(f"{REDDIT_API}/r/{self.subs}/search", params={"q": self.query, "restrict_sr": "1", "sort": "new", "t": "month", "limit": str(self.limit)},
                               headers={"Authorization": f"Bearer {token}", **headers})
        except httpx.HTTPError as e:
            raise FetchError(f"{type(e).__name__}: {e}") from e
        if r.status_code >= 400:
            raise FetchError(f"HTTP {r.status_code}")
        items = parse_reddit(r.json())
        log.append({"ok": True, "items": len(items)})
        return items


def parse_x(payload: dict) -> list[RawItem]:
    """X API v2 recent-search JSON -> RawItems, attributed to the institution's account only."""
    users = {u["id"]: u for u in (payload.get("includes") or {}).get("users") or []}
    items = []
    for t in payload.get("data") or []:
        u = users.get(t.get("author_id")) or {}
        handle = u.get("username")
        if not handle:
            continue
        created = t.get("created_at")
        items.append(RawItem(url=f"https://x.com/{handle}/status/{t['id']}", title=strip_html(t.get("text") or "")[:280], summary="", content=t.get("text") or "",
                             published_at=datetime.fromisoformat(created.replace("Z", "+00:00")) if created else None, publisher=f"@{handle}", language=t.get("lang") or "en",
                             extra={"via": "X API v2"}))
    return items


class XAdapter:
    """X API v2 recent search (paid plan). ``url`` holds a query that must name institution accounts (``from:...``)."""

    def __init__(self, query: str):
        self.query = query

    def fetch(self, log: list) -> list[RawItem]:
        s = get_settings()
        if not s.x_bearer_token:
            log.append({"ok": True, "items": 0, "note": "Not connected: the X API needs a paid plan (X_BEARER_TOKEN)."})
            return []
        if "from:" not in self.query:
            log.append({"ok": True, "items": 0, "note": "Not run: the query must name institution accounts (from:...); individuals are not followed."})
            return []
        try:
            with httpx.Client(timeout=s.ingestion_timeout_seconds, headers={"Authorization": f"Bearer {s.x_bearer_token}", "User-Agent": s.ingestion_user_agent}) as client:
                r = client.get(X_SEARCH, params={"query": self.query, "max_results": "50", "tweet.fields": "created_at,lang,author_id", "expansions": "author_id", "user.fields": "username"})
        except httpx.HTTPError as e:
            raise FetchError(f"{type(e).__name__}: {e}") from e
        if r.status_code >= 400:
            raise FetchError(f"HTTP {r.status_code}")
        items = parse_x(r.json())
        log.append({"ok": True, "items": len(items)})
        return items


class NotConnectedAdapter:
    """A designed connector without a licence yet (e.g. Meta): fetches nothing and says why."""

    def __init__(self, why: str):
        self.why = why

    def fetch(self, log: list) -> list[RawItem]:
        log.append({"ok": True, "items": 0, "note": f"Not connected: {self.why}"})
        return []
