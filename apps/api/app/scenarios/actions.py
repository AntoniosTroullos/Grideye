"""Recommended actions for a scenario result (``actions-v1``). Deterministic rules; no LLM picks or ranks them.

Each action says what to do, which Elia team owns it, how soon, why (the engine numbers that triggered it) and the
euros at stake. Euros are only ever copied from the ``elia-cost-v2`` breakdown of the same result; an action with no
engine figure shows ``None`` and says so, it never gets an invented number.

Rules, in order:

1. **Evidence gate.** When the triggering event is ``unverified`` or ``disputed``, the first action is always to verify
   it, and every other action is marked ``conditional`` (prepare, do not execute).
2. **Type rules.** Each scenario type has its own rules that fire on engine outputs (unserved energy, new overloads,
   a generation trip above the reference incident, reinforcement or connection capex, price change, legal stage...).
3. **Threat context.** Security and weather events add a protect / pre-position action for the asset.
4. **Ranking.** Actions due now come first, then by euros at stake (largest first). At most ``MAX_ACTIONS`` are returned
   after the evidence gate. When no rule fires, a single "monitor" action explains why nothing else is needed.
"""

from __future__ import annotations

VERSION = "actions-v1"
MAX_ACTIONS = 3
HORIZONS = {"now": 0, "24h": 1, "weeks": 2, "months": 3}
HORIZON_LABELS = {"now": "Now (within the hour)", "24h": "Within 24 h", "weeks": "Within weeks", "months": "Within months"}
SECURITY_TYPES = ("security", "threat", "sabotage", "attack", "cyber", "arson", "theft")
WEATHER_TYPES = ("weather", "storm", "flood", "heat", "wildfire", "ice")
WEAK_EVIDENCE = ("unverified", "disputed")

DEFINITION = ("Ranked actions from fixed rules (actions-v1) on the engine outputs of this scenario. Euros at stake are copied from the "
              "elia-cost-v2 breakdown; an action without an engine figure shows none. Model-based screening advice, not an operating instruction.")


def _item(result: dict, prefix: str) -> dict | None:
    for it in result.get("outputs", {}).get("elia_cost_eur", {}).get("breakdown", []) or []:
        if str(it.get("item", "")).startswith(prefix):
            return it
    return None


def _eur(result: dict, prefix: str) -> tuple[float | None, str | None]:
    it = _item(result, prefix)
    if not it or it.get("value") in (None, 0):
        return None, None
    return float(it["value"]), f"{it['item']}: {it.get('formula', '')}".strip()


def _a(action: str, owner: str, horizon: str, why: list[str], eur: tuple[float | None, str | None] = (None, None), kind: str = "operate") -> dict:
    return {"action": action, "owner": owner, "horizon": horizon, "horizon_label": HORIZON_LABELS[horizon], "why": why, "kind": kind,
            "eur_at_stake": round(eur[0]) if eur[0] is not None else None, "eur_basis": eur[1] or "No engine figure for this action."}


def _names(rows: list[dict], n: int = 2) -> str:
    out = [f"{r.get('name')} ({r.get('kv')} kV, {r.get('loading_pct', r.get('risk_loading_pct', 0)):.0f}%)" for r in rows[:n]]
    return ", ".join(out) + (f" and {len(rows) - n} more" if len(rows) > n else "")


def _outage(spec: dict, r: dict, extra: dict) -> list[dict]:
    acts: list[dict] = []
    o = r.get("outputs", {})
    unserved = o.get("unserved_mwh", {}).get("value") or 0
    over = o.get("overloaded_lines", {}).get("value") or []
    trip = extra.get("generation_trip")
    if unserved > 0:
        acts.append(_a("Prepare restoration and load relief for the cut-off area; alert the distribution operators concerned.",
                       "National Control Centre", "now", [f"{unserved:,.0f} MWh of load is cut off in the model"], _eur(r, "Unserved energy")))
    if over:
        acts.append(_a(f"Pre-arrange redispatch or a topology change to relieve {_names(over)}.", "National Control Centre", "now",
                       [f"{len(over)} line{'s' if len(over) != 1 else ''} newly above typical rating"], _eur(r, "Redispatch")))
    if trip and trip.get("exceeds_reference_incident"):
        acts.append(_a("Raise the loss with ENTSO-E Regional Group Continental Europe and review frequency-reserve sizing for this event type.",
                       "System Operations", "24h", [trip.get("reason", "Generation loss above the reference incident")]))
    if spec.get("params", {}).get("disruption") in ("line_outage", "substation_outage", "line_derate") and (over or unserved > 0):
        acts.append(_a("Check spare parts and repair crew availability for the affected asset and agree a return-to-service date.",
                       "Asset Management", "24h", ["The outage changes flows; its duration drives the cost"]))
    return acts


def _large_load(spec: dict, r: dict, extra: dict) -> list[dict]:
    acts: list[dict] = []
    over = r.get("outputs", {}).get("overloaded_lines", {}).get("value") or []
    if over:
        acts.append(_a(f"Flag reinforcement in the connection study and offer a flexible (curtailable) connection until it is built; lines: {_names(over)}.",
                       "Grid Development", "weeks", [f"{len(over)} line{'s' if len(over) != 1 else ''} newly above typical rating"], _eur(r, "Reinforcement"), kind="plan"))
    conn = _eur(r, "Grid connection")
    if conn[0]:
        acts.append(_a("Reserve substation bays and start the connection agreement for the new site(s).", "Customer Connections", "weeks",
                       ["New GIS substation per site"], conn, kind="plan"))
    for s in extra.get("sites", []) or []:
        land = s.get("land") or {}
        if land.get("inside") or land.get("status") == "inside":
            acts.append(_a(f"Screen permitting risk early: {s['name']} lies in or next to a Natura 2000 area.", "Permitting", "weeks",
                           ["Protected-area overlap raises appeal risk"], kind="plan"))
    return acts


def _price_policy(spec: dict, r: dict, extra: dict) -> list[dict]:
    acts: list[dict] = []
    loss = _eur(r, "Grid-loss purchases")
    if loss[0]:
        acts.append(_a("Review the hedge on grid-loss energy purchases for the coming year.", "Energy Procurement", "weeks",
                       ["Wholesale price change applied to about 500 GWh/yr of loss purchases"], loss, kind="plan"))
    stage = spec.get("params", {}).get("legal_stage")
    if stage in ("draft_proposal", "consultation"):
        acts.append(_a("Prepare Elia's consultation response before the deadline.", "Regulatory Affairs", "weeks",
                       [f"Legal stage: {stage.replace('_', ' ')} (not yet adopted)"], kind="plan"))
    elif stage in ("adopted", "in_force"):
        acts.append(_a("Update tariff and investment-plan assumptions to the adopted rule.", "Regulatory Affairs", "months",
                       [f"Legal stage: {stage.replace('_', ' ')}"], kind="plan"))
    return acts


def _project_delay(spec: dict, r: dict, extra: dict) -> list[dict]:
    yrs = spec.get("params", {}).get("delay_years")
    return [
        _a("Escalate to the project steering committee with a recovery plan and a revised milestone date.", "Project Management", "24h",
           [f"Modelled delay of {yrs:g} year{'s' if yrs != 1 else ''}" if yrs else "Delay signal on the project"], kind="plan"),
        _a("Prepare the legal response to the appeal or suspension and check the protected-species file.", "Permitting & Legal", "weeks",
           ["Permit and court risk drives the delay"], kind="plan"),
        _a("Meet the municipalities and residents' groups concerned before the next decision date.", "Stakeholder Management", "weeks",
           ["Local opposition raises appeal risk"], kind="plan"),
    ]


def _winter(spec: dict, r: dict, extra: dict) -> list[dict]:
    acts = _outage(spec, r, extra)
    acts.append(_a("Check adequacy margins with neighbouring TSOs and prepare the strategic-reserve call procedure.", "System Operations", "weeks",
                   ["Winter stress case: high demand, low wind, units out"], kind="plan"))
    return acts


def _solar(spec: dict, r: dict, extra: dict) -> list[dict]:
    acts = _outage(spec, r, extra)
    cur = r.get("outputs", {}).get("curtailment_mwh", {}).get("value")
    acts.append(_a("Prepare curtailment and export instructions for midday hours with negative prices.", "National Control Centre", "24h",
                   [f"{cur:,.0f} MWh curtailment in the model" if cur else "High solar output vs low demand"], kind="operate"))
    return acts


RULES = {"outage": _outage, "large_load": _large_load, "price_policy": _price_policy, "project_delay": _project_delay,
         "winter_stress": _winter, "solar_surplus": _solar}


def recommend(spec: dict, result: dict, event: dict | None = None, dc_extra: dict | None = None) -> dict:
    """``spec``: the scenario spec (dict); ``result``: scenario-engine-v1 result; ``event``: {status, event_type, title} of the
    triggering event if any; ``dc_extra``: {generation_trip} from the load flow."""
    extra = {**(result.get("extra") or {}), **(dc_extra or {})}
    acts = RULES.get(spec.get("type"), lambda *a: [])(spec, result, extra)
    etype = str((event or {}).get("event_type") or "").lower()
    title = str((event or {}).get("title") or "").lower()
    if any(t in etype or t in title for t in SECURITY_TYPES):
        acts.append(_a("Raise physical security at the asset and at similar sites nearby; share the incident with the authorities.",
                       "Corporate Security", "now", ["The triggering event is a security incident"]))
    elif any(t in etype or t in title for t in WEATHER_TYPES):
        acts.append(_a("Pre-position repair crews and spares near the exposed assets for the weather window.", "Asset Management", "24h",
                       ["The triggering event is a weather hazard"]))
    acts.sort(key=lambda a: (HORIZONS[a["horizon"]], -(a["eur_at_stake"] or 0)))
    acts = acts[:MAX_ACTIONS]
    if not acts:
        acts = [_a("Keep watching: no modelled overload, cut-off load or cost for this case.", "Risk Analyst", "weeks",
                   ["No rule fired on the engine outputs"], kind="monitor")]
    status = (event or {}).get("status")
    gated = status in WEAK_EVIDENCE
    if gated:
        for a in acts:
            a["conditional"] = True
            a["action"] = "Prepare (do not execute yet): " + a["action"][0].lower() + a["action"][1:]
        acts.insert(0, _a(f"Verify the event first: it is {status.upper()}. Get a second independent source or a field check from the asset owner.",
                          "Corporate Security", "now", [f"Evidence status: {status}"], kind="verify"))
    for i, a in enumerate(acts, 1):
        a["rank"] = i
        a.setdefault("conditional", False)
    total = sum(a["eur_at_stake"] or 0 for a in acts)
    return {"version": VERSION, "definition": DEFINITION, "evidence_status": status, "gated": gated, "actions": acts,
            "eur_at_stake_total": total or None, "data_origin": "model"}
