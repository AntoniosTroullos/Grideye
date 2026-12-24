"""News noise filter (``noise-v2``): a small logistic-regression text classifier per organization.

Why a model and not only rules: live feeds bring hundreds of items a day, most of them about other markets.
Rules (``scoring-v1`` relevance) catch the obvious cases; the model learns which words separate what the
organization cares about from what it does not, and keeps learning from people's "relevant" / "noise" clicks.

* Features: hashed word unigrams and bigrams of title + summary (2^18 buckets, L2-normalized).
* Labels, strongest first: user feedback (weight 3); weak labels from rules (weight 1): relevant when an
  event is P0/P1 or names a tracked company, or (unless it only names distant markets) is P2, matches a
  strategy-profile keyword or names a European market; noise when it only names distant markets (Australia,
  US, Asia...) or is a live P3 item with relevance < 20 and no geography. Everything else is unlabelled and left to the model.
* Training: full-batch gradient descent with L2 regularization and class balancing, in numpy, in well under
  a second for thousands of items. A deterministic 20% holdout (event id % 5 == 0) gives the reported metrics.
* Decision: noise when P(noise) >= threshold, except guarded items (P0/P1, tracked companies, or marked
  relevant by someone), which are never hidden. Noise is hidden from feeds by default and never deleted.
"""

from __future__ import annotations

import re
import zlib
from collections import Counter
from collections.abc import Iterable
from datetime import datetime, timedelta

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.orm import Session, defer, selectinload

from ..core.clock import utcnow
from ..core.models import Event, EventFeedback, MlModel
from ..intel.geo import EUROPE
from ..strategy.profile import SECTIONS

VERSION = "noise-v2"  # v2: all of Europe is home geography (europe-v1)
KEY = "noise"
DIM = 1 << 18
THRESHOLD = 0.6
TRACKED = {"self", "partner", "supplier", "competitor", "customer", "target", "watch", "peer"}
STOP = set("""a an and are as at be been but by for from has have in into is it its of on or that the their this to was were will with
after about over than more new says said also can could may not our we you they he she his her them us up out per via vs""".split())
_WORD = re.compile(r"[a-z0-9][a-z0-9\-]+")
STRATEGY_KEYWORDS = sorted({k.strip().lower() for s in SECTIONS for p in s["pillars"] for k in p["keywords"] if len(k.strip()) > 3})


def tokens(text: str) -> list[str]:
    words = [w for w in _WORD.findall(text.lower()) if w not in STOP and not w.isdigit()]
    return words + [f"{a} {b}" for a, b in zip(words, words[1:])]


def _bucket(tok: str) -> int:
    return zlib.crc32(tok.encode()) % DIM


def featurize(text: str) -> tuple[np.ndarray, np.ndarray, dict[int, str]]:
    counts = Counter(_bucket(t) for t in tokens(text))
    names = {_bucket(t): t for t in tokens(text)}
    if not counts:
        return np.zeros(0, dtype=np.int64), np.zeros(0), {}
    idx = np.fromiter(counts.keys(), dtype=np.int64)
    val = np.fromiter(counts.values(), dtype=float)
    return idx, val / np.linalg.norm(val), names


def _text(e: Event) -> str:
    return f"{e.title}. {e.summary or ''}"


def _tracked(e: Event) -> bool:
    return any((ec.company.org_relationship or "none") in TRACKED or ec.company.company_type == "tso" for ec in e.companies)


def _strategy_hit(e: Event) -> bool:
    t = _text(e).lower()
    return any(k in t for k in STRATEGY_KEYWORDS)


_HOME = re.compile(r"\b(belgi\w*|german\w*|netherlands|dutch|france|french|luxembourg\w*|uk|britain|british|england|scotland|north sea|baltic|"
                   r"europe\w*|eu|elia|50hertz|entso-e|acer|brussels|berlin|flanders|wallonia|denmark|danish|norw\w*|nordic\w*|poland|polish|"
                   r"austria\w*|switzerland|swiss|ireland|irish|spain|spanish|ital\w*|portug\w*|sweden|swedish|finland|finnish|czech\w*|"
                   r"greece|greek|romania\w*|bulgaria\w*|hungar\w*|slovak\w*|sloveni\w*|croatia\w*|serbia\w*|bosnia\w*|montenegr\w*|macedonia\w*|"
                   r"albania\w*|kosovo|estonia\w*|latvia\w*|lithuania\w*|ukrain\w*|moldova\w*|iceland\w*|malta|cyprus|balkans?|iberia\w*)\b")
_FAR = re.compile(r"\b(australia\w*|queensland|new south wales|nem|india\w*|china|chinese|japan\w*|philippine\w*|korea\w*|vietnam\w*|indonesia\w*|"
                  r"u\.s\.|usa|america\w*|texas|california\w*|los angeles|new york|maharashtra|ercot|caiso|pjm|canad\w*|chile\w*|brazil\w*|mexic\w*|south africa\w*|"
                  r"saudi|uae|emirates|egypt\w*|kenya\w*|nigeria\w*|pakistan\w*|taiwan\w*|thailand|malaysia\w*|new zealand)\b")


def geography(e: Event) -> str:
    """'home' (names Europe / home markets), 'far' (names only distant markets) or 'none'."""
    t = _text(e).lower()
    if _HOME.search(t):
        return "home"
    if _FAR.search(t):
        return "far"
    return "home" if e.country in EUROPE else "none"  # "Fire at Thessaloniki substation" names a city only


def weak_label(e: Event) -> int | None:
    """Rule label: 1 relevant, 0 noise, None when the rules are not sure (left to the model)."""
    geo = geography(e)
    if e.priority in ("P0", "P1") or _tracked(e):
        return 1
    if geo == "far":
        return 0
    if _strategy_hit(e) or e.priority == "P2" or geo == "home":
        return 1
    if e.data_origin == "live" and e.priority == "P3" and (e.relevance or 0) < 20 and geo == "none":
        return 0
    return None


def _feedback(db: Session, org_id: int) -> dict[int, int]:
    """Majority user label per event (1 relevant, 0 noise); ties count as relevant."""
    votes: dict[int, list[int]] = {}
    for f in db.scalars(select(EventFeedback).where(EventFeedback.org_id == org_id)):
        votes.setdefault(f.event_id, []).append(1 if f.label == "relevant" else 0)
    return {eid: int(sum(v) * 2 >= len(v)) for eid, v in votes.items()}


class Batch:
    def __init__(self, rows: list[tuple[np.ndarray, np.ndarray]]):
        self.indptr = np.cumsum([0] + [len(i) for i, _ in rows])
        self.indices = np.concatenate([i for i, _ in rows]) if rows else np.zeros(0, dtype=np.int64)
        self.data = np.concatenate([v for _, v in rows]) if rows else np.zeros(0)
        self.n = len(rows)
        self.row = np.repeat(np.arange(self.n), np.diff(self.indptr))

    def dot(self, w: np.ndarray) -> np.ndarray:
        return np.bincount(self.row, weights=w[self.indices] * self.data, minlength=self.n)

    def tdot(self, g: np.ndarray) -> np.ndarray:
        return np.bincount(self.indices, weights=self.data * g[self.row], minlength=DIM)


def _sigmoid(z: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.clip(z, -30, 30)))


def fit(X: Batch, y: np.ndarray, sw: np.ndarray, *, l2: float = 1e-3, lr: float = 2.0, epochs: int = 400) -> tuple[np.ndarray, float]:
    w, b = np.zeros(DIM), 0.0
    sw = sw / sw.sum()
    for _ in range(epochs):
        p = _sigmoid(X.dot(w) + b)
        g = (p - y) * sw
        w -= lr * (X.tdot(g) + l2 * w)
        b -= lr * g.sum()
    return w, float(b)


def _metrics(y: np.ndarray, p: np.ndarray) -> dict:
    if not len(y):
        return {"n": 0}
    pred = (p >= 0.5).astype(int)  # p = P(relevant)
    tp, tn = int(((pred == 0) & (y == 0)).sum()), int(((pred == 1) & (y == 1)).sum())
    fp, fn = int(((pred == 0) & (y == 1)).sum()), int(((pred == 1) & (y == 0)).sum())
    return {"n": int(len(y)), "accuracy": round((tp + tn) / len(y), 3),
            "noise_precision": round(tp / (tp + fp), 3) if tp + fp else None, "noise_recall": round(tp / (tp + fn), 3) if tp + fn else None,
            "definition": "Holdout = events with id % 5 == 0. Precision: share of items called noise that were labelled noise. Recall: share of labelled noise that was caught."}


#: The filter reads the events of this window only. Older ones keep their last decision; the pages show 30 days.
WINDOW_DAYS = 60


def _events(db: Session, org_id: int) -> list[Event]:
    """The recent events, without the long explanations that the filter does not use (the database transfer is limited)."""
    seen = func.coalesce(Event.first_published_at, Event.first_detected_at)
    return list(db.scalars(select(Event).options(selectinload(Event.companies), defer(Event.scoring), defer(Event.implications))
                           .where(Event.org_id == org_id, Event.superseded_by_id.is_(None), seen >= utcnow() - timedelta(days=WINDOW_DAYS))))


def train(db: Session, org_id: int) -> MlModel | None:
    """Train (or retrain) the organization's noise model and re-score every event. Returns None if too few labels."""
    events = _events(db, org_id)
    fb = _feedback(db, org_id)
    rows, ys, ws, ids, srcs = [], [], [], [], Counter()
    names: dict[int, str] = {}
    for e in events:
        y, wt, src = (fb[e.id], 3.0, "feedback") if e.id in fb else (weak_label(e), 1.0, "rules")
        if y is None:
            continue
        idx, val, nm = featurize(_text(e))
        if not len(idx):
            continue
        names.update(nm)
        rows.append((idx, val))
        ys.append(y)
        ws.append(wt)
        ids.append(e.id)
        srcs[f"{src}:{'relevant' if y else 'noise'}"] += 1
    y = np.array(ys, dtype=float)
    if (y == 1).sum() < 5 or (y == 0).sum() < 5:
        return None
    ids_a = np.array(ids)
    hold = ids_a % 5 == 0
    sw = np.array(ws)
    # Class balancing so a flood of noise does not drown the relevant class.
    for c in (0, 1):
        sw[y == c] *= len(y) / (2 * max(1, (y == c).sum()))

    def sub(mask):
        return Batch([r for r, m in zip(rows, mask) if m])

    w_tr, b_tr = fit(sub(~hold), y[~hold], sw[~hold]) if (~hold).sum() and len(set(y[~hold])) == 2 else (None, 0.0)
    holdout = _metrics(y[hold].astype(int), _sigmoid(sub(hold).dot(w_tr) + b_tr)) if w_tr is not None and hold.any() else {"n": 0}
    w, b = fit(Batch(rows), y, sw)

    nz = np.flatnonzero(np.abs(w) > 1e-6)
    order = nz[np.argsort(w[nz])]
    top = lambda arr: [{"feature": names.get(int(i), f"#{i}"), "weight": round(float(w[i]), 3)} for i in arr if int(i) in names][:12]  # noqa: E731
    m = db.scalar(_model(org_id))
    if m is None:
        m = MlModel(org_id=org_id, key=KEY, version=VERSION)
        db.add(m)
    m.version, m.trained_at = VERSION, utcnow()
    m.params = {"bias": b, "threshold": THRESHOLD, "weights": {str(int(i)): round(float(w[i]), 5) for i in nz},
                "names": {str(int(i)): names[int(i)] for i in nz if int(i) in names}}
    m.card = {"version": VERSION, "trained_on": len(y), "labels": dict(srcs), "holdout": holdout, "threshold": THRESHOLD,
              "top_noise_features": top(order), "top_relevant_features": top(order[::-1]),
              "method": "Logistic regression on hashed word unigrams and bigrams; weak labels from rules plus user feedback (3x weight)."}
    db.flush()
    score(db, org_id, events, model=m, feedback=fb)
    return m


def _model(org_id: int):
    """The model without its weights: they are large, and a new model does not need the old ones."""
    return select(MlModel).options(defer(MlModel.params)).where(MlModel.org_id == org_id, MlModel.key == KEY)


#: The weights of the last model of each organization, so that a refresh with many sources reads them once.
_weights: dict[int, tuple[datetime, tuple[np.ndarray, float, dict[str, str], float]]] = {}


def _load(m: MlModel) -> tuple[np.ndarray, float, dict[str, str], float]:
    """The weights, the bias, the feature names and the threshold. The caller must not change them."""
    found = _weights.get(m.org_id)
    if found and found[0] == m.trained_at:
        return found[1]
    loaded = _read(m)
    _weights[m.org_id] = (m.trained_at, loaded)
    return loaded


def _read(m: MlModel) -> tuple[np.ndarray, float, dict[str, str], float]:
    w = np.zeros(DIM)
    for k, v in m.params.get("weights", {}).items():
        w[int(k)] = v
    return w, float(m.params.get("bias", 0.0)), m.params.get("names", {}), float(m.params.get("threshold", THRESHOLD))


def score(db: Session, org_id: int, events: Iterable[Event] | None = None, *, model: MlModel | None = None, feedback: dict[int, int] | None = None) -> int:
    """Apply the current model to events (all of the organization's by default). Returns how many are noise."""
    from ..core.settings import get_settings
    from ..intel import quality

    m = model or db.scalar(_model(org_id))
    fb = feedback if feedback is not None else _feedback(db, org_id)
    ctx = quality.event_context(db, org_id)
    show_synthetic = get_settings().show_synthetic_events
    n = 0
    evs = list(events if events is not None else _events(db, org_id))
    # Rule gates (signal-quality-v1): synthetic, off-topic and section-page items are hidden with their reason,
    # unless a person marked the item relevant. The model decides the rest.
    gated = {e.id: why for e in evs if (why := quality.rule_gate(e, ctx.get(e.id), show_synthetic)) and fb.get(e.id) != 1}

    def gate(e: Event) -> None:
        e.is_noise = True
        e.noise_explanation = {"version": quality.VERSION, "p_noise": e.noise_score, "threshold": None, "decision": f"hidden: {gated[e.id]}",
                               "rule": gated[e.id], "towards_noise": [], "towards_relevant": []}

    if m is None:
        for e in evs:
            if e.id in gated:
                gate(e)
            elif (e.noise_explanation or {}).get("version") == quality.VERSION:
                e.is_noise, e.noise_explanation = fb.get(e.id) == 0, None
        db.flush()
        return len(gated)
    w, b, names, thr = _load(m)
    for e in evs:
        idx, val, nm = featurize(_text(e))
        contrib = w[idx] * val if len(idx) else np.zeros(0)
        p_noise = 1.0 - float(_sigmoid(np.array([contrib.sum() + b]))[0])
        guard = "marked relevant by a user" if fb.get(e.id) == 1 else "P0/P1 item" if e.priority in ("P0", "P1") else "names a tracked company" if _tracked(e) else None
        user_noise = fb.get(e.id) == 0
        e.noise_score = round(p_noise, 3)
        e.is_noise = user_noise or (guard is None and p_noise >= thr)
        order = np.argsort(contrib)  # most negative = pushes towards noise
        e.noise_explanation = {
            "version": m.version, "p_noise": round(p_noise, 3), "threshold": thr,
            "decision": "noise (marked by a user)" if user_noise else f"kept: {guard}" if guard else ("noise" if e.is_noise else "relevant"),
            "towards_noise": [nm.get(int(idx[i]), names.get(str(int(idx[i])), "?")) for i in order[:4] if contrib[i] < 0],
            "towards_relevant": [nm.get(int(idx[i]), names.get(str(int(idx[i])), "?")) for i in order[::-1][:4] if contrib[i] > 0],
        }
        if e.id in gated:
            gate(e)
        n += int(e.is_noise)
    db.flush()
    return n
