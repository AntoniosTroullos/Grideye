"""Cost for Elia of a scenario (``elia-cost-v1``). Deterministic; no LLM produces these numbers.

Items, each returned with its formula, inputs and source:

* **Redispatch**: for every line the scenario newly overloads, the MW above its typical rating x scenario hours =
  energy that must be re-dispatched, valued at an average redispatch cost per MWh. Until a Belgian figure is sourced,
  the German 2025 average is used (congestion management EUR 3,071m / 30,319 GWh, Bundesnetzagentur).
* **Unserved energy**: unserved MWh x the official value of lost load (Belgium only; from the Scenario lab).
* **Reinforcement** (one-off capex): straight-line length of each newly overloaded line x a unit cost per km for its
  voltage, from workstream C's ACER unit investment cost data (``app.reference.unit_costs``). Left out, with the reason,
  when that data is not available. Never guessed.
* **Tariff effect**: annuity of the reinforcement capex at the regulated return over the asset life / annual Belgian
  offtake (from stored live load).

``elia_cost_eur`` = redispatch + unserved energy over the scenario duration; the reinforcement capex is shown next to it
as a one-off and only enters through the tariff effect, so operating and capital costs are never added together.
"""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.models import MarketObservation
from ..infra.network import _km, network

VERSION = "elia-cost-v1"

REDISPATCH_EUR_MWH = 3_071_000_000 / 30_319_000  # about 101 EUR/MWh
REDISPATCH_SOURCE = ("German congestion management 2025: EUR 3,071m for 30,319 GWh (Bundesnetzagentur, provisional), used until a Belgian figure is sourced",
                     "https://www.renewable-energy-industry.com/news/world/article-7332-grid-congestion-management-2025-power-grid-stable-costs-slightly-up-amid-strong-renewable-expansion")
#: Regulated return and asset life used for the tariff annuity (assumptions, shown with the result).
RETURN_RATE = 0.072
RETURN_SOURCE = "About 7.2%: CREG-allowed return on equity used as a proxy for the regulated return (assumption)"
ASSET_LIFE_YEARS = 40


def _unit_costs():
    try:
        from ..reference import unit_costs  # workstream C (ACER 2023 unit investment cost indicators)
    except ImportError:
        return None
    return unit_costs


def _be_offtake_mwh(db: Session | None) -> tuple[float | None, str]:
    if db is None:
        return None, "no database"
    avg = db.scalar(select(func.avg(MarketObservation.value)).where(MarketObservation.series_key == "be.load", MarketObservation.value > 0))
    if not avg:
        return None, "no stored Belgian load"
    return float(avg) * 8760, f"average stored Belgian load {float(avg):,.0f} MW x 8,760 h"


def annuity(capex: float, rate: float = RETURN_RATE, years: int = ASSET_LIFE_YEARS) -> float:
    return capex * rate / (1 - (1 + rate) ** -years)


def compute(dc: dict | None, hours: float, db: Session | None = None) -> dict:
    """``dc`` is a dcflow-gridkit-v1 result (risk.simulate.run) or None when no load flow ran."""
    net = network()
    items: list[dict] = []
    redispatch_mwh = 0.0
    lines = (dc or {}).get("impact", {}).get("new_overloads", [])
    for ln in lines:
        loading = abs(ln.get("risk_loading_pct") or 0) / 100
        if loading <= 1:
            continue
        rating = abs(ln["risk_mw"]) / loading
        redispatch_mwh += (abs(ln["risk_mw"]) - rating) * hours
    if dc is not None:
        items.append({"item": "Redispatch", "kind": "operating", "value": round(redispatch_mwh * REDISPATCH_EUR_MWH),
                      "formula": f"{redispatch_mwh:,.0f} MWh above typical ratings ({len(lines)} newly overloaded lines x {hours:g} h) x {REDISPATCH_EUR_MWH:,.0f} EUR/MWh",
                      "source": REDISPATCH_SOURCE[0], "url": REDISPATCH_SOURCE[1]})
        for v in dc.get("risk", {}).get("value_of_lost_load", []):
            items.append({"item": f"Unserved energy ({v['country']})", "kind": "operating", "value": v["eur"],
                          "formula": f"{v['unserved_mwh']:,.0f} MWh x {v['voll_eur_mwh']:,.0f} EUR/MWh VoLL", "source": v["source"], "url": v["url"]})

    capex, capex_note, km_total = None, None, 0.0
    uc = _unit_costs()
    if lines:
        if uc is None:
            capex_note = "Reinforcement cost left out: unit costs per km (ACER data) are not loaded yet."
        else:
            capex = 0.0
            for ln in lines:
                a, b = net.buses.get(ln.get("from_bus")), net.buses.get(ln.get("to_bus"))
                if a is None or b is None:
                    continue
                km = _km(a["lat"], a["lon"], b["lat"], b["lon"])
                km_total += km
                c = uc.line_cost(km, ln["kv"], 1)
                capex += float(c["value"] if isinstance(c, dict) else c)
            items.append({"item": "Reinforcement (one-off capex)", "kind": "capex", "value": round(capex),
                          "formula": f"{km_total:,.0f} km of newly overloaded lines (straight-line) x unit cost per km by voltage", "source": "ACER unit investment cost indicators (workstream C)"})

    tariff = None
    if capex:
        offtake, how = _be_offtake_mwh(db)
        if offtake:
            yearly = annuity(capex)
            tariff = yearly / offtake
            items.append({"item": "Tariff effect", "kind": "tariff", "value": round(tariff, 3), "unit": "EUR/MWh",
                          "formula": f"annuity {yearly:,.0f} EUR/yr ({RETURN_RATE:.1%}, {ASSET_LIFE_YEARS} y) / {offtake / 1e6:,.1f} TWh ({how})", "source": RETURN_SOURCE})
    total = sum(i["value"] for i in items if i["kind"] == "operating") if dc is not None else None
    return {"version": VERSION, "elia_cost_eur": total, "reinforcement_capex_eur": capex, "tariff_eur_mwh": tariff, "breakdown": items,
            "notes": [n for n in [capex_note] if n] + ["Model estimate for comparing scenarios, not a forecast of Elia's accounts."]}
