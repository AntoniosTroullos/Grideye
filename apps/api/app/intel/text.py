"""Text normalisation, canonical URLs, content hashes and MinHash near-duplicate detection."""

from __future__ import annotations

import hashlib
import html
import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

_TAG = re.compile(r"<[^>]+>")
_WS = re.compile(r"\s+")
_WORD = re.compile(r"[a-z0-9€$£%.]+")
_TRACKING = {"utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content", "fbclid", "gclid", "mc_cid", "mc_eid", "ref"}

NUM_PERM = 64
_MERSENNE = (1 << 61) - 1
_PERMS = [((i * 0x9E3779B97F4A7C15 + 1) % _MERSENNE | 1, (i * 0xBF58476D1CE4E5B9 + 7) % _MERSENNE) for i in range(1, NUM_PERM + 1)]


def strip_html(text: str | None) -> str:
    if not text:
        return ""
    text = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", text)
    text = _TAG.sub(" ", text)
    return _WS.sub(" ", html.unescape(text)).strip()


def canonical_url(url: str) -> str:
    parts = urlsplit(url.strip())
    query = urlencode(sorted((k, v) for k, v in parse_qsl(parts.query) if k.lower() not in _TRACKING))
    path = parts.path.rstrip("/") or "/"
    return urlunsplit((parts.scheme.lower() or "https", parts.netloc.lower().removeprefix("www."), path, query, ""))


def normalise_for_hash(text: str) -> str:
    return " ".join(_WORD.findall(text.lower()))


def content_hash(title: str, body: str) -> str:
    return hashlib.sha256(normalise_for_hash(f"{title} {body}").encode()).hexdigest()


def _shingles(text: str, k: int = 4) -> set[int]:
    words = _WORD.findall(text.lower())
    if len(words) < k:
        words = words + [""] * (k - len(words))
    return {int.from_bytes(hashlib.blake2b(" ".join(words[i : i + k]).encode(), digest_size=8).digest(), "big") for i in range(len(words) - k + 1)}


def minhash(text: str) -> list[int]:
    sh = _shingles(text)
    sig = []
    for a, b in _PERMS:
        sig.append(min(((a * s + b) % _MERSENNE) for s in sh))
    # Postgres BIGINT is signed 64-bit; values are < 2^61 so they fit.
    return sig


def minhash_similarity(a: list[int] | None, b: list[int] | None) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    return sum(1 for x, y in zip(a, b) if x == y) / len(a)


def words(text: str) -> set[str]:
    return set(_WORD.findall(text.lower()))


def token_jaccard(a: str, b: str) -> float:
    sa, sb = words(a), words(b)
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"'“])", text)
    return [p.strip() for p in parts if len(p.strip()) > 20]
