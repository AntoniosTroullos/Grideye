"""Fast estimates between PyPSA runs (``surrogate-v1``): gradient-boosted trees trained on the scenario library.

Why: a zonal PyPSA solve takes seconds to minutes on a GitHub runner, too slow for a chat answer. Every night the
scenario library solves a designed set of scenarios (see ``library.py``); this model learns, per output, how the
zonal changes map to the result, so an engineer's new what-if gets an instant estimate. It is always labelled
*estimate* and shown with its holdout error; PyPSA can still confirm it.

* Inputs (``FEATURES``): what the zonal model actually changes: Belgian interconnector capacity factors, extra load
  per zone (% of the base week's average), CO2 price, gas cost factor, wind and solar output factors, Belgian and
  French nuclear availability. Features are computed from the *zonal changes* of a scenario, so anything the engine
  can translate into the zonal model can be estimated.
* Model: least-squares gradient boosting of depth-3 regression trees (numpy only, no extra dependency), one model
  per output. Trained in about a second on a few hundred library runs.
* Holdout: 5-fold cross-validation; mean absolute error per output next to the error of always predicting the
  average (so the skill is visible).
* Range: an estimate is refused (``None``) when a feature is outside the training range, when the scenario changes
  more features at once than any training run did, or when it is far from every training run. The DC load flow
  answers and PyPSA can be queued instead.
* Outputs are for the modelled week (168 h) with the change applied all week; energy and cost outputs are scaled
  to the scenario duration (linear: duration / 168 h). Price changes are averages over the affected hours.
"""

from __future__ import annotations

import numpy as np

VERSION = "surrogate-v1"
WEEK_H = 168.0
BE_LINKS = ("BE-GB", "BE-DE", "BE-NL", "BE-FR")
ZONES = ("BE", "NL", "DE", "FR")
#: name -> (default, unit, definition)
FEATURES: dict[str, tuple[float, str, str]] = {
    **{f"link_{k}": (1.0, "x capacity", f"Share of the {k} interconnector corridor's capacity in service") for k in BE_LINKS},
    "link_other": (1.0, "x capacity", "Share of the other corridors' capacity in service (DE-NL, DE-FR and the GB links; lowest if they differ)"),
    **{f"load_{z}_pct": (0.0, "%", f"Extra demand in {z}, % of the base week's average load") for z in ZONES},
    "co2_eur_t": (75.0, "EUR/t", "EU ETS CO2 price (the zonal base assumes 75)"),
    "gas_factor": (1.0, "x", "Gas-fired marginal cost factor vs the calibrated base"),
    "wind_factor": (1.0, "x", "Wind output factor, all zones"),
    "solar_factor": (1.0, "x", "Solar output factor, all zones"),
    "nuclear_BE": (1.0, "x capacity", "Share of Belgian nuclear capacity available"),
    "nuclear_FR": (1.0, "x capacity", "Share of French nuclear capacity available"),
    "wind_offshore_BE": (1.0, "x", "Share of Belgian offshore wind able to reach the grid (cut when a coastal substation is out)"),
    "plants_out_BE_mw": (0.0, "MW", "Installed capacity of other (non-nuclear) Belgian plants out of service"),
}
FEATURE_NAMES = list(FEATURES)
#: name -> (unit, definition, scale with duration?)
TARGETS: dict[str, tuple[str, str, bool]] = {
    **{f"price_change_{z}": ("EUR/MWh", f"Change in {z}'s load-weighted average zonal price vs the base case", False) for z in ZONES},
    "curtailment_mwh": ("MWh", "Change in curtailed renewable energy vs the base case", True),
    "unserved_mwh": ("MWh", "Change in unserved energy (load shedding) vs the base case", True),
    "co2_t": ("t CO2", "Change in CO2 from power generation vs the base case", True),
    "system_cost_eur": ("EUR", "Change in total dispatch cost of the zonal model vs the base case (not a cost for Elia)", True),
}
TARGET_NAMES = list(TARGETS)
GAS_EF = 0.37


class Unsupported(ValueError):
    """The scenario's changes cannot be expressed in surrogate-v1's inputs."""


# --------------------------------------------------------------------------- features from zonal changes


def features_from_changes(changes: list[dict], avg_load_mw: dict[str, float], nuclear_mw: dict[str, dict[str, float]] | None = None) -> dict[str, float]:
    """Zonal changes (the list the PyPSA model applies) -> feature values. Raises Unsupported for anything else.

    avg_load_mw: the library base week's average load per zone (needed to express added MW as % of load).
    nuclear_mw: zone -> {plant id: MW} for nuclear plants, to turn a plant outage into an availability share;
    key "BE_other" holds the other Belgian plants, whose outages count as MW out."""
    f = {k: v[0] for k, v in FEATURES.items()}
    nuclear_mw = nuclear_mw or {}
    all_zones = list(ZONES)
    for c in changes or []:
        t = c.get("type")
        if t == "link_capacity":
            key = c.get("link")
            if f"link_{key}" in f:
                f[f"link_{key}"] *= float(c["factor"])
            else:
                f["link_other"] = min(f["link_other"], float(c["factor"]))
        elif t in ("zone_load_add", "zone_generation_loss"):
            z = c.get("zone")
            if z not in ZONES or not avg_load_mw.get(z):
                raise Unsupported(f"No base load for zone {z}.")
            f[f"load_{z}_pct"] += 100.0 * float(c["mw"]) / avg_load_mw[z]
        elif t == "load":
            for z in c.get("zones") or all_zones:
                if z in ZONES:
                    f[f"load_{z}_pct"] = (100.0 + f[f"load_{z}_pct"]) * float(c["factor"]) - 100.0
        elif t == "co2_price":
            f["co2_eur_t"] = float(c["eur_t"])
        elif t == "fuel_cost":
            if c.get("fuel") != "gas":
                raise Unsupported(f"Fuel cost change for {c.get('fuel')} is outside surrogate-v1 (gas only).")
            f["gas_factor"] *= float(c["factor"])
        elif t == "renewables":
            zs = c.get("zones")
            groups = set(c.get("groups") or [])
            if zs and set(zs) == {"BE"} and groups == {"wind_offshore"}:
                f["wind_offshore_BE"] *= float(c["factor"])
                continue
            if zs and set(zs) != set(ZONES):
                raise Unsupported("Renewable output changed in some zones only.")
            if groups & {"wind_onshore", "wind_offshore"}:
                f["wind_factor"] *= float(c["factor"])
            if "solar" in groups:
                f["solar_factor"] *= float(c["factor"])
            if groups - {"wind_onshore", "wind_offshore", "solar"}:
                raise Unsupported("Renewable groups other than wind and solar.")
        elif t == "fuel_capacity":
            z, fuel = c.get("zone"), c.get("fuel")
            if fuel != "nuclear" or z not in ("BE", "FR"):
                raise Unsupported(f"{fuel} capacity change in {z} is outside surrogate-v1.")
            f[f"nuclear_{z}"] *= float(c["factor"])
        elif t == "plant_outage":
            ids = set(c.get("plant_ids") or [])
            for z in ("BE", "FR"):
                fleet = nuclear_mw.get(z) or {}
                hit = ids & set(fleet)
                if hit:
                    f[f"nuclear_{z}"] *= 1.0 - sum(fleet[i] for i in hit) / sum(fleet.values())
                    ids -= hit
            other = nuclear_mw.get("BE_other") or {}
            hit = ids & set(other)
            f["plants_out_BE_mw"] += sum(other[i] for i in hit)
            ids -= hit
            if ids:
                raise Unsupported("Plant outage of a non-nuclear plant outside Belgium (surrogate-v1 learns BE/FR nuclear and BE plant MW out).")
        else:
            raise Unsupported(f"Change type {t} is outside surrogate-v1.")
    return {k: round(v, 4) for k, v in f.items()}


def vector(feats: dict[str, float]) -> np.ndarray:
    return np.array([float(feats.get(k, FEATURES[k][0])) for k in FEATURE_NAMES])


def n_changed(x: np.ndarray) -> int:
    d = np.array([FEATURES[k][0] for k in FEATURE_NAMES])
    return int((np.abs(x - d) > 1e-6).sum())


# --------------------------------------------------------------------------- gradient boosting (numpy)


def _fit_tree(X: np.ndarray, r: np.ndarray, depth: int, min_leaf: int) -> list:
    """Regression tree on residuals r. Nodes: [feature, threshold, left, right, value]; leaves have feature -1."""
    nodes: list = []

    def grow(idx: np.ndarray, d: int) -> int:
        me = len(nodes)
        nodes.append([-1, 0.0, -1, -1, float(r[idx].mean())])
        if d >= depth or len(idx) < 2 * min_leaf:
            return me
        best = None
        y = r[idx]
        tot, n = y.sum(), len(idx)
        for j in range(X.shape[1]):
            xs = X[idx, j]
            order = np.argsort(xs, kind="stable")
            xs, ys = xs[order], y[order]
            cs = np.cumsum(ys)[:-1]
            nl = np.arange(1, n)
            ok = (nl >= min_leaf) & (n - nl >= min_leaf) & (xs[1:] > xs[:-1] + 1e-12)
            if not ok.any():
                continue
            gain = cs ** 2 / nl + (tot - cs) ** 2 / (n - nl)
            gain[~ok] = -np.inf
            i = int(np.argmax(gain))
            if best is None or gain[i] > best[0]:
                best = (gain[i], j, (xs[i] + xs[i + 1]) / 2)
        if best is None or best[0] <= tot ** 2 / n + 1e-9:
            return me
        _, j, thr = best
        left, right = idx[X[idx, j] <= thr], idx[X[idx, j] > thr]
        nodes[me][0], nodes[me][1] = j, float(thr)
        nodes[me][2] = grow(left, d + 1)
        nodes[me][3] = grow(right, d + 1)
        return me

    grow(np.arange(len(r)), 0)
    return nodes


def _tree_predict(nodes: list, X: np.ndarray) -> np.ndarray:
    out = np.empty(len(X))
    for i, x in enumerate(X):
        k = 0
        while nodes[k][0] >= 0:
            k = nodes[k][2] if x[nodes[k][0]] <= nodes[k][1] else nodes[k][3]
        out[i] = nodes[k][4]
    return out


def fit_gbm(X: np.ndarray, y: np.ndarray, *, rounds: int = 200, lr: float = 0.08, depth: int = 3, min_leaf: int = 3) -> dict:
    base = float(y.mean())
    pred = np.full(len(y), base)
    trees = []
    for _ in range(rounds):
        t = _fit_tree(X, y - pred, depth, min_leaf)
        if len(t) == 1:  # nothing left to split
            break
        pred += lr * _tree_predict(t, X)
        trees.append(t)
    return {"base": base, "lr": lr, "trees": trees}


def predict_gbm(model: dict, X: np.ndarray) -> np.ndarray:
    out = np.full(len(X), model["base"])
    for t in model["trees"]:
        out += model["lr"] * _tree_predict(t, X)
    return out


# --------------------------------------------------------------------------- training and the model card


def train(rows: list[tuple[dict, dict]], *, folds: int = 5, seed: int = 7) -> tuple[dict, dict]:
    """rows: (features, targets) from solved library entries. Returns (model, card)."""
    rows = [(f, t) for f, t in rows if all(t.get(k) is not None for k in TARGET_NAMES)]
    if len(rows) < 20:
        raise ValueError(f"Need at least 20 solved library scenarios to train {VERSION}; have {len(rows)}.")
    X = np.array([vector(f) for f, _ in rows])
    Y = {k: np.array([float(t[k]) for _, t in rows]) for k in TARGET_NAMES}
    rng = np.random.default_rng(seed)
    fold = rng.permutation(len(rows)) % folds
    holdout = {}
    for k, y in Y.items():
        err, naive = [], []
        for f in range(folds):
            tr, te = fold != f, fold == f
            m = fit_gbm(X[tr], y[tr])
            err.append(np.abs(predict_gbm(m, X[te]) - y[te]))
            naive.append(np.abs(y[tr].mean() - y[te]))
        e, nv = np.concatenate(err), np.concatenate(naive)
        ss = float(((y - y.mean()) ** 2).sum())
        holdout[k] = {"mae": round(float(e.mean()), 2), "naive_mae": round(float(nv.mean()), 2), "unit": TARGETS[k][0],
                      "skill": round(1 - float(e.mean()) / float(nv.mean()), 2) if nv.mean() > 0 else None,
                      "r2_cv": round(1 - float((e ** 2).sum()) / ss, 2) if ss > 0 else None}
    model = {k: fit_gbm(X, y) for k, y in Y.items()}
    lo, hi = X.min(axis=0), X.max(axis=0)
    span = np.where(hi - lo > 1e-9, hi - lo, 1.0)
    Z = (X - lo) / span
    nn = []
    for i in range(len(Z)):
        d = np.sqrt(((Z - Z[i]) ** 2).sum(axis=1))
        d[i] = np.inf
        nn.append(d.min())
    radius = float(np.quantile(nn, 0.95)) * 1.5 + 1e-6
    packed = {"version": VERSION, "features": FEATURE_NAMES, "targets": TARGET_NAMES, "models": model,
              "range": {"lo": lo.tolist(), "hi": hi.tolist(), "max_changed": max(n_changed(x) for x in X), "radius": radius},
              "train_X": np.round(Z, 4).tolist()}
    card = {"version": VERSION, "samples": len(rows), "folds": folds, "holdout": holdout,
            "features": [{"name": k, "default": v[0], "unit": v[1], "definition": v[2], "min": round(float(lo[i]), 3), "max": round(float(hi[i]), 3)}
                         for i, (k, v) in enumerate(FEATURES.items())],
            "targets": [{"name": k, "unit": v[0], "definition": v[1]} for k, v in TARGETS.items()],
            "method": "Gradient-boosted depth-3 regression trees per output (200 rounds, learning rate 0.08), numpy. Holdout: 5-fold cross-validation; "
                      "naive_mae is the error of always predicting the training average.",
            "data_origin": "model"}
    return packed, card


def in_range(packed: dict, x: np.ndarray) -> tuple[bool, str]:
    rg = packed["range"]
    lo, hi = np.array(rg["lo"]), np.array(rg["hi"])
    out = [FEATURE_NAMES[i] for i in range(len(x)) if x[i] < lo[i] - 1e-9 or x[i] > hi[i] + 1e-9]
    if out:
        return False, f"Outside the training range for {', '.join(out)}."
    if n_changed(x) > rg["max_changed"]:
        return False, f"Changes {n_changed(x)} inputs at once; training runs changed at most {rg['max_changed']}."
    span = np.where(hi - lo > 1e-9, hi - lo, 1.0)
    z = (x - lo) / span
    d = float(np.sqrt(((np.array(packed["train_X"]) - z) ** 2).sum(axis=1)).min())
    if d > rg["radius"]:
        return False, "Too far from every scenario in the library."
    return True, ""


def estimate(packed: dict, card: dict, feats: dict[str, float], duration_hours: float) -> dict:
    """Prediction for one feature vector, scaled to the duration. Includes in_range; outputs are None when out of range."""
    x = vector(feats)
    ok, why = in_range(packed, x)
    scale = float(duration_hours) / WEEK_H
    outputs: dict = {"price_change_eur_mwh": {}, "curtailment_mwh": None, "unserved_mwh": None, "co2_t": None, "system_cost_eur": None}
    if ok:
        raw = {k: float(predict_gbm(packed["models"][k], x[None, :])[0]) for k in TARGET_NAMES}
        for z in ZONES:
            outputs["price_change_eur_mwh"][z] = round(raw[f"price_change_{z}"], 2)
        outputs["curtailment_mwh"] = round(raw["curtailment_mwh"] * scale)
        outputs["unserved_mwh"] = round(max(raw["unserved_mwh"], 0.0) * scale)
        outputs["co2_t"] = round(raw["co2_t"] * scale)
        outputs["system_cost_eur"] = round(raw["system_cost_eur"] * scale)
    err = {}
    for k, h in (card.get("holdout") or {}).items():
        s = scale if TARGETS[k][2] else 1.0
        err[k] = {"mae": None if h["mae"] is None else round(h["mae"] * s, 2), "unit": h["unit"], "skill": h.get("skill")}
    return {"version": VERSION, "in_range": ok, "reason": why or None, "outputs": outputs if ok else None, "holdout_error": err, "features": feats,
            "duration_hours": duration_hours, "scaling": f"energy and cost outputs x {duration_hours:g} h / 168 h; price changes are averages over the affected hours",
            "badge": "estimate", "data_origin": "model"}


# --------------------------------------------------------------------------- the interface the engine calls

_cache: dict = {}


def clear_cache() -> None:
    _cache.clear()


def _current(db) -> tuple[dict, dict, dict] | None:
    """(model, card, base) of the current library run, cached per run id."""
    from .library import latest_run

    run = latest_run(db)
    if run is None or not run.surrogate:
        return None
    if _cache.get("run_id") != run.id:
        _cache.update(run_id=run.id, model=run.surrogate, card=run.surrogate_card, base=run.base or {})
    return _cache["model"], _cache["card"], _cache["base"]


def explain(spec, db=None) -> dict:
    """Like ``predict`` but always returns a dict, with ``reason`` when there is no estimate."""
    from .library import nuclear_fleet, to_changes

    def go(s):
        cur = _current(s)
        if cur is None:
            return {"version": VERSION, "in_range": False, "outputs": None, "reason": "No trained surrogate yet: the nightly scenario library has not run."}
        model, card, base = cur
        try:
            changes, _ = to_changes(spec)
            feats = features_from_changes(changes, base.get("avg_load_mw") or {}, nuclear_fleet())
        except (Unsupported, ValueError) as e:
            return {"version": VERSION, "in_range": False, "outputs": None, "reason": str(e)}
        return estimate(model, card, feats, spec.duration_hours) | {"library_run_id": _cache.get("run_id")}

    if db is not None:
        return go(db)
    from ..core.db import get_sessionmaker

    with get_sessionmaker()() as s:
        return go(s)


def predict(spec, db=None) -> dict | None:
    """Instant estimate for a scenario spec, or None when the spec is outside what surrogate-v1 learned.

    Shape: {outputs: {price_change_eur_mwh: {BE, NL, DE, FR}, curtailment_mwh, unserved_mwh, co2_t, system_cost_eur},
    holdout_error: {...}, in_range: True, version: "surrogate-v1", badge: "estimate", ...}."""
    r = explain(spec, db)
    return r if r.get("in_range") else None
