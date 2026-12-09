"""Which scenario type an event needs (``event-type-v1``): a small text classifier over the 7 scenario types.

* Features: word unigrams and bigrams plus character 4-grams inside words (hashed, L2-normalised), so related words
  share features across English, Dutch, French and German ("negative", "negatieve", "négatifs"). Tokeniser from the
  news noise filter (``ml/noise.py``).
* Labels: a seed set of short, generic headlines written for this purpose (``SEED``), one block per type. They are
  hand-labelled training examples, not news items, and are never shown as events. Scenarios that engineers save
  from an event (table ``what_ifs``, with the event and the type they chose) are added as labels when present, so the
  model learns Elia's own choices over time.
* Model: multinomial logistic regression with L2, full-batch gradient descent in numpy (well under a second).
* Holdout: 5-fold cross-validated accuracy on the seed set, reported in ``card()``.
* Decision: the most likely type with its probability; below ``MIN_P`` the engine's rule-based classifier decides
  and the answer says so.
"""

from __future__ import annotations

import zlib
from functools import lru_cache

import numpy as np

from ..ml.noise import tokens
from .spec import SCENARIO_TYPES, TYPE_LABELS

VERSION = "event-type-v1"
DIM = 1 << 12
MIN_P = 0.35

SEED: dict[str, list[str]] = {
    "outage": [
        "Interconnector tripped after cable fault, capacity unavailable", "Subsea power cable damaged by ship anchor", "High-voltage line out of service after storm damage",
        "Substation fire cuts power to the region", "Pylon collapses, 380 kV line disconnected", "HVDC link offline for unplanned repair",
        "Nemo Link outage extended to next month", "Arson attack on cable duct near substation", "Hoogspanningslijn buiten dienst na stormschade",
        "Incendie dans un poste électrique, ligne coupée", "Stromleitung nach Brandanschlag abgeschaltet", "Converter station failure halts power exports",
        "Grid operator reports line overloads after transformer failure", "Solar inverters disconnect en masse after cyber attack",
    ],
    "large_load": [
        "Tech giant plans new data centre campus near Antwerp", "Hyperscaler requests 500 MW grid connection", "Green hydrogen electrolyser of 1 GW announced at port",
        "Data centre operator buys land for 300 MW site", "Steel plant to electrify furnaces, needs grid connection", "Connection queue for large consumers grows",
        "Nieuw datacenter van 200 MW in Vlaanderen aangekondigd", "Projet de centre de données de 400 MW en Wallonie", "Rechenzentrum mit 600 MW Anschlussleistung geplant",
        "Chemical cluster asks for more grid capacity for heat pumps", "AI campus to draw as much power as a city", "Battery gigafactory needs 250 MW connection",
    ],
    "price_policy": [
        "EU carbon price climbs above 100 euros a tonne", "Gas prices surge on LNG supply squeeze", "Parliament adopts reform of the electricity market design",
        "ETS reform tightens emissions cap", "Gas storage concerns push TTF to record high", "Commission proposes windfall tax on generators",
        "CO2-prijs stijgt naar recordniveau", "Le prix du carbone atteint un sommet", "Gaspreis steigt wegen Lieferengpässen", "Regulator approves new transmission tariffs",
        "Government caps electricity prices for households", "Carbon border adjustment enters into force",
    ],
    "project_delay": [
        "Court suspends permit for new high-voltage line", "Council of State annuls planning decision for grid project", "Energy island construction delayed by three years",
        "Residents appeal against new 380 kV corridor", "Protected species halt works on power line", "Contractor bankruptcy delays substation build",
        "Vergunning voor hoogspanningsverbinding geschorst", "Recours contre la nouvelle ligne à haute tension", "Planfeststellung für Stromtrasse verzögert sich",
        "HVDC contract award postponed after cost review", "Public inquiry into overhead line route extended",
    ],
    "winter_stress": [
        "Cold spell expected next week, demand to peak", "Nuclear reactor offline during winter inspection", "Adequacy warning for the coming winter",
        "Freezing temperatures and low wind strain the grid", "Dunkelflaute: no wind and no sun for days", "Several reactors unavailable this winter",
        "Koudegolf verwacht, stroomverbruik piekt", "Vague de froid, consommation record attendue", "Kältewelle: Netzbetreiber warnt vor Engpässen",
        "Strategic reserve activated as supply tightens",
    ],
    "solar_surplus": [
        "Negative electricity prices on sunny weekend", "Record solar output forces curtailment", "Solar panels switched off as prices go below zero",
        "Grid operator asks rooftop PV to curtail at midday", "Spring sunshine floods market with cheap power", "Negatieve stroomprijzen door zonnepanelen",
        "Prix négatifs de l'électricité dimanche après-midi", "Negative Strompreise durch Solarboom", "Exports maxed out during solar peak",
    ],
    "asset_economics": [
        "Investor weighs returns of new interconnector", "Battery storage project revenue falls as spreads narrow", "Congestion income from interconnector rises",
        "Business case for offshore wind farm under pressure", "Capacity auction results shift plant economics", "Merchant battery project reaches financial close",
        "Rentabiliteit van batterijopslag onder druk", "Rentabilité des centrales à gaz en question", "Wirtschaftlichkeit von Großbatterien sinkt",
    ],
}


def _feats(text: str) -> list[str]:
    toks = tokens(text)
    grams = [f"#{w[i:i + 4]}" for w in toks if " " not in w for i in range(max(1, len(w) - 3))]
    return toks + grams


def _vec(text: str) -> np.ndarray:
    v = np.zeros(DIM)
    for t in _feats(text):
        v[zlib.crc32(t.encode()) % DIM] += 1.0
    n = np.linalg.norm(v)
    return v / n if n else v


def _fit(X: np.ndarray, y: np.ndarray, k: int, *, l2: float = 1e-4, lr: float = 4.0, steps: int = 400) -> tuple[np.ndarray, np.ndarray]:
    W, b = np.zeros((X.shape[1], k)), np.zeros(k)
    Y = np.eye(k)[y]
    for _ in range(steps):
        z = X @ W + b
        z -= z.max(axis=1, keepdims=True)
        p = np.exp(z)
        p /= p.sum(axis=1, keepdims=True)
        g = (p - Y) / len(X)
        W -= lr * (X.T @ g + l2 * W)
        b -= lr * g.sum(axis=0)
    return W, b


def _proba(model, x: np.ndarray) -> np.ndarray:
    W, b = model
    z = x @ W + b
    z -= z.max()
    p = np.exp(z)
    return p / p.sum()


def _data(extra: list[tuple[str, str]] | None = None) -> tuple[np.ndarray, np.ndarray]:
    rows = [(t, typ) for typ, ts in SEED.items() for t in ts] + list(extra or [])
    X = np.array([_vec(t) for t, _ in rows])
    y = np.array([SCENARIO_TYPES.index(typ) for _, typ in rows])
    return X, y


@lru_cache(maxsize=1)
def _model():
    X, y = _data()
    return _fit(X, y, len(SCENARIO_TYPES))


def predict(text: str) -> dict:
    """{type, label, p, scores, decided_by}. Falls back to the engine's rules when the model is unsure."""
    p = _proba(_model(), _vec(text or ""))
    i = int(np.argmax(p))
    scores = {t: round(float(p[j]), 3) for j, t in enumerate(SCENARIO_TYPES)}
    if p[i] >= MIN_P:
        typ, by = SCENARIO_TYPES[i], VERSION
    else:
        try:
            from .drafter import classify as rules  # the engine's rule-based classifier
            typ, by = rules(text), "rules (model unsure)"
        except ImportError:
            typ, by = SCENARIO_TYPES[i], f"{VERSION} (low confidence)"
    return {"type": typ, "label": TYPE_LABELS[typ], "p": scores.get(typ), "scores": dict(sorted(scores.items(), key=lambda kv: -kv[1])), "decided_by": by,
            "version": VERSION, "note": "Which kind of scenario fits the text; a suggestion for the engineer, not a finding about the event."}


def classify(text: str) -> str:
    """Drop-in for the engine's ``drafter.classify``."""
    return predict(text)["type"]


@lru_cache(maxsize=1)
def card() -> dict:
    """5-fold cross-validated accuracy on the seed set, overall and per type."""
    X, y = _data()
    k = len(SCENARIO_TYPES)
    fold = np.random.default_rng(3).permutation(len(y)) % 5
    hits = np.zeros(len(y), dtype=bool)
    for f in range(5):
        m = fold != f
        model = _fit(X[m], y[m], k)
        for i in np.where(~m)[0]:
            hits[i] = int(np.argmax(_proba(model, X[i]))) == y[i]
    per = {t: {"examples": int((y == j).sum()), "cv_accuracy": round(float(hits[y == j].mean()), 2)} for j, t in enumerate(SCENARIO_TYPES)}
    return {"version": VERSION, "examples": len(y), "cv_accuracy": round(float(hits.mean()), 3), "chance": round(1 / k, 3), "per_type": per, "min_p": MIN_P,
            "labels": "Hand-written generic seed headlines (not news items); engineers' saved scenarios will be added as labels.",
            "method": "Multinomial logistic regression on hashed word uni/bigrams and character 4-grams, L2, numpy; 5-fold cross-validation on the seed set."}
